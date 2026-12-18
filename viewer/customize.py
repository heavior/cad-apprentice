"""The viewer's Customizer: the design's parameters in a panel, and a preview of the model built with
the person's values (viewer/README.md, Customize).

serve.py makes one Customizer per project. The page sends the values; one thread renders them with a
worker, a program that takes the design, an out folder and the values:

  OpenSCAD: openscad/tools/scad_preview.py design.scad   (renders with -D, the file is never changed)
  Fusion:   fusion/tools/fusion_preview.py <script folder>  (a run in an unsaved tab, through the runner)

  worker TARGET --params                     prints {"params": [...], "built_with": {...}}
  worker TARGET OUTDIR --values '{json}'     writes OUTDIR/result.json:
                                             {"ok": true, "files": [{"stl", "part", "color"}], "seconds"}
                                             or {"ok": false, "error", "busy"?}

The newest values win: a change while a render runs stops the worker (SIGTERM, then SIGKILL after
3 s) and the next one starts. Previews go to PROJECT/out/preview/<n>/; the last two are kept. The
values live in this process only; the notes it writes to notes/ (kind "customizer") keep them for the
agent. The design is written only by Save, on the person's yes in its dialog (save_values.py): the
values they tick become the design file's defaults, and OpenSCAD's view.json keeps the values the saved
parts were built with ("customize.built_with") until the agent's next round builds them again.
"""
import hashlib, hmac, json, math, os, platform, re, shutil, signal, stat, subprocess, sys, tempfile, threading, time
import unicodedata
from pathlib import Path

import save_values
import scad_params                    # noqa: E402  (save_values put openscad/tools on the path)

KIT = Path(__file__).resolve().parent.parent
WORKERS = {'openscad': KIT / 'openscad' / 'tools' / 'scad_preview.py',
           'fusion': KIT / 'fusion' / 'tools' / 'fusion_preview.py'}
NOTE_AFTER = 30          # seconds the values rest after a good render before the note is written
KILL_AFTER = 3           # seconds from SIGTERM to SIGKILL
PREVIEW_ID = 'preview.'  # how the viewer's own Fusion runs start their id (fusion_outputs.PREVIEW)
FUSION_GIVE_UP = 600     # seconds the panel waits for a Fusion preview (rule D22 of the plan)
PARAMS_TIMEOUT = 60      # seconds to read the parameter list
# The tools that build the saved parts again after a Save (#8): the agent's own round.
REBUILDERS = {'openscad': KIT / 'openscad' / 'tools' / 'scad_run.py',
              'fusion': KIT / 'fusion' / 'tools' / 'fusion_outputs.py'}
REBUILD_WAIT = 30 * 60   # seconds a Fusion rebuild retries while the agent's own run holds the design
REBUILD_RETRY = 5        # seconds between those tries
LOG_TAIL = 40            # lines of the build's log a failed rebuild note carries


def data_folder(system=None, env=None):
    """This computer's folder for the viewer's own files, outside the kit (an update replaces the
    kit's folder): macOS ~/Library/Application Support, Linux $XDG_DATA_HOME or ~/.local/share,
    Windows %LOCALAPPDATA%."""
    system, env = system or platform.system(), os.environ if env is None else env
    if system == 'Darwin':
        base = Path.home() / 'Library' / 'Application Support'
    elif system == 'Windows':
        base = Path(env.get('LOCALAPPDATA') or Path.home() / 'AppData' / 'Local')
    else:
        base = Path(env.get('XDG_DATA_HOME') or Path.home() / '.local' / 'share')
    return base / 'cad-apprentice' / 'viewer'


# Every note the viewer writes carries a mark made with a key only this computer's user has, so the
# agent can tell the person's notes from ones that came with a project from someone else
# (made_here). A tuple, so tests can point it elsewhere.
KEY_FILE = (data_folder() / 'notes.key',)
MARK = 'viewer_mark'
PICTURE_MAX = 64 << 20   # bytes: a bigger picture or SVG beside a note means it wasn't made here
BUSY_EVERY = 2           # seconds between looks at a round that holds the design
MAX_TEXT = 1000          # characters in a text value with no max length of its own
KEEP = 2                 # preview folders kept
TABLE_KEYS = ('joints', 'moving', 'drivers', 'not_together')   # a joint table's keys (scad_parts.TABLE_KEYS)
SLOW_SHORT = 'A step is slow in Fusion'  # a preview that built, with steps over their time limit
NAME = re.compile(r'^[A-Za-z_$][A-Za-z0-9_]*$')
SCRIPT = re.compile(r'^[A-Za-z][A-Za-z0-9_]*$')
FUSION_MARK = 'cad_apprentice.preview('


# Why a preview waits while the agent's own build runs (the panel adds the period).
WAIT_AGENT = "waiting for your agent's build to finish. Then the preview starts"
WAIT_REBUILD = 'waiting for the parts to rebuild from the saved values. Then the preview starts'


class BadValues(Exception):
    """The values sent can't be used; the message says which and why."""


class FileChanged(Exception):
    """Save: the design file changed since the dialog read it; rows are its values now."""
    def __init__(self, rows):
        super().__init__('the design file changed since you opened Save; look at its values again')
        self.rows = rows


def fusion_folder(d):
    # True for a Fusion script folder (scripts/fusion/NAME) when neither it, scripts/fusion/ nor
    # scripts/ is a link: one a project brings could aim the preview, and Save, at another of the
    # person's designs.
    return not any(p.is_symlink() for p in (d, d.parent, d.parent.parent)) and d.is_dir()


def fusion_code(d):
    # The build code in a Fusion script folder: the .py beside the entry file (NAME.py) that has a
    # preview mode, such as build.py or build_bridge.py. None when there is none, or the folder is
    # linked (fusion_folder).
    if not fusion_folder(d):
        return None
    code = sorted(f for f in d.glob('*.py') if f.name != d.name + '.py' and f.is_file())
    return next((f for f in code if FUSION_MARK in read(f)), None)


def slow_detail(slow):
    # The steps a preview went on past (fusion/rules.md § Speed), as one sentence for the agent.
    return ('the preview built, but %s took longer than %s time limit with these values: %s. Make %s faster, '
            'or give %s more time with b.allow(seconds, why) (fusion/rules.md § Speed)'
            % (('a step', 'its', slow[0], 'it', 'it') if len(slow) == 1 else
               ('%d steps' % len(slow), 'their', '; '.join(slow), 'them', 'them')))


def find(project, view=None):
    """Which design this project's Customizer renders: {"kind", "target", "design", "built_with"},
    or {"why"} when there is none. view is view.json's data, if the project has one. An OpenSCAD
    design view.json names gets "source", its snapshot (shown_of), when there is one: previews
    render that text (D5)."""
    project = Path(project).resolve()
    if view is not None and not isinstance(view, dict):
        return {'short': 'Fix view.json', 'why': 'view.json must be an object ({...}), not %s' % type(view).__name__}
    c = (view or {}).get('customize')
    if c is not None:
        if not isinstance(c, dict):
            return {'short': 'Fix view.json', 'why': 'view.json: "customize" must be an object, such as {"openscad": "design.scad"}'}
        built = c.get('built_with', {})
        if not isinstance(built, dict):
            return {'short': 'Fix view.json', 'why': 'view.json: "customize.built_with" must be an object of values'}
        if isinstance(c.get('openscad'), str):
            f = inside(project, c['openscad'])
            if f is None or f.suffix.lower() != '.scad' or not f.is_file():
                return {'short': 'Fix view.json', 'why': 'view.json: "customize.openscad" (%s) is not a .scad file in the project' % c['openscad']}
            d = {'kind': 'openscad', 'target': f, 'design': f.relative_to(project).as_posix(), 'built_with': built}
            source = shown_of(f)
            if source:
                d['source'] = source
            return d
        if isinstance(c.get('fusion'), str):
            name = c['fusion']
            d = project / 'scripts' / 'fusion' / name
            code = fusion_code(d) if SCRIPT.match(name) else None
            if code is None:
                return {'short': 'Fix view.json', 'why': 'view.json: "customize.fusion" (%s) has no build code with a preview mode '
                        'in scripts/fusion/%s/' % (name, name)}
            return {'kind': 'fusion', 'target': d, 'design': code.relative_to(project).as_posix(), 'code': code, 'built_with': None}
        return {'short': 'Fix view.json', 'why': 'view.json: "customize" needs "openscad" or "fusion"'}
    scads = sorted(f for f in project.glob('*.scad') if f.is_file() and not f.is_symlink())
    fusion = [(d, fusion_code(d)) for d in sorted(project.glob('scripts/fusion/*')) if SCRIPT.match(d.name)]
    fusion = [(d, f) for d, f in fusion if f is not None]
    if len(scads) + len(fusion) == 1:
        if scads:
            return {'kind': 'openscad', 'target': scads[0], 'design': scads[0].name, 'built_with': {}}
        d, code = fusion[0]
        return {'kind': 'fusion', 'target': d, 'design': code.relative_to(project).as_posix(), 'code': code, 'built_with': None}
    if not scads and not fusion:
        # A Fusion script with no preview mode yet: the agent adds one (fusion/template/build.py).
        bare = [d.name for d in sorted(project.glob('scripts/fusion/*'))
                if SCRIPT.match(d.name) and fusion_folder(d) and any(f.name != d.name + '.py' for f in d.glob('*.py'))]
        if len(bare) == 1:
            return {'short': 'Add a preview mode', 'why': 'the Fusion script scripts/fusion/%s has no preview mode: add one as '
                    'fusion/template/build.py has it (cad_apprentice.preview(...)), then run a normal round' % bare[0]}
    if scads or fusion:
        return {'short': 'Name the design in view.json', 'why': 'more than one design here (%s); name one in view.json\'s "customize"'
                % ', '.join([f.name for f in scads] + [d.name for d, _ in fusion])}
    return {'why': 'no design to customize: no .scad file and no Fusion script with a preview mode',
            'none': True}


def shown_of(target):
    """The snapshot of an OpenSCAD design (D5): the text the parts on screen were built from, which a
    round or live writes into out/shown.scad, named by out/shown.json. {"text", "sha1", "at", "behind"}
    when shown.json names this design and the text's SHA-1 is the one it names; None otherwise (no
    snapshot yet, another design's, or a run stopped between the two writes). Read as plain files only
    (read_plain), and not through a linked out/."""
    out = Path(target).parent / 'out'
    try:
        if out.is_symlink():
            return None
        text = read_plain(out / 'shown.scad')
        info = json.loads(read_plain(out / 'shown.json', 1 << 20))
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(info, dict) or not isinstance(info.get('design'), str) or not isinstance(info.get('at'), str):
        return None
    sha1 = hashlib.sha1(text.encode('utf-8')).hexdigest()
    if info.get('sha1') != sha1:
        return None
    try:
        if (out.parent / info['design']).resolve() != Path(target).resolve():
            return None
    except (OSError, ValueError, RuntimeError):
        return None
    behind = info.get('behind')
    return {'text': text, 'sha1': sha1, 'at': info['at'], 'behind': behind if isinstance(behind, dict) else None}


def read(f):
    # A link or a FIFO reads as nothing: a project from elsewhere could aim one at the person's files,
    # or hold the viewer with one.
    try:
        return read_plain(f, errors='replace')
    except OSError:
        return ''


def inside(project, rel):
    try:
        f = (project / rel).resolve()
    except (ValueError, OSError, RuntimeError):     # RuntimeError: a link loop, on Python 3.9
        return None
    return f if f.is_relative_to(project) else None


def number(v):
    try:
        return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
    except OverflowError:          # an int too big for a float: no design takes it
        return False


def check(params, values, base=None, also=None, allow=()):
    """The values with each one checked against its parameter; raises BadValues naming the first
    one that's wrong. Only names from the list are taken: OpenSCAD reads a -D name as code. A value
    equal to its built one (base) or the design file's (also) passes unchecked: the design's own
    default is the agent's to fix, and must never stop the person changing another value.
    allow: the names whose value may sit outside the design's limits, because the person said yes
    to that in the panel (True: every name; the Save dialog is that yes). The kind is still checked."""
    if not isinstance(values, dict):
        raise BadValues('expected {"name": value}')
    by = {p['name']: p for p in params}
    out = {}
    for k, v in values.items():
        p = by.get(k)
        if p is None:
            raise BadValues('%s: no such parameter' % k)
        if p['kind'] == 'problem':
            raise BadValues('%s: can\'t be set here: %s' % (p.get('label') or k, p.get('problem') or 'the design must fix it'))
        known = next((b[k] for b in (base, also) if b and k in b and same(v, b[k]) and type(v) is type(b[k])), None)
        if known is not None:
            out[k] = known
            continue
        # A kind the panel doesn't know (a newer worker): its built value passes above, a change doesn't.
        if p['kind'] not in KINDS:
            raise BadValues("%s: the panel can't change this kind of parameter. Ask your agent to change it" % (p.get('label') or k))
        why = wrong(p, v, ranges=not (allow is True or k in allow))
        if why:
            raise BadValues('%s must be %s' % (p['label'], why))
        if p['kind'] == 'choice':           # the option's own value: 1.0, not the page's 1
            v = next(o['value'] for o in p['options'] if same(v, o['value']))
        out[k] = v
    return out


KINDS = ('number', 'bool', 'choice', 'text', 'font', 'color', 'vector', 'problem')   # the panel's kinds


def wrong(p, v, ranges=True):
    """Why v can't be p's value, or None. The page shows the same words under the box.
    ranges=False: only the kind of value counts, not the design's limits."""
    kind = p['kind']
    if kind == 'number':
        if not number(v):
            return 'a number'
        lo, hi = (p.get('low'), p.get('high')) if ranges else (None, None)
        if number(lo) and v < lo:
            return 'at least %s' % show(lo)
        if number(hi) and v > hi:
            return 'at most %s' % show(hi)
        return None
    if kind == 'bool':
        return None if isinstance(v, bool) else 'true or false'
    if kind == 'choice':
        return None if any(same(v, o['value']) for o in p['options']) else 'one of the choices'
    if kind in ('text', 'font', 'color'):
        if not isinstance(v, str):
            return 'text'
        most = p.get('maxlength') or MAX_TEXT
        if len(v) > most:
            return 'at most %d characters' % most
        if any(ord(ch) < 32 for ch in v):
            return 'one line of text'
        return None
    if kind == 'vector':
        n = len(p['value']) if isinstance(p.get('value'), list) else 0
        if not isinstance(v, list) or len(v) != n or not all(number(x) for x in v):
            return '%s numbers' % n
        lo, hi = (p.get('low'), p.get('high')) if ranges else (None, None)
        for x in v:
            if number(lo) and x < lo:
                return 'each at least %s' % show(lo)
            if number(hi) and x > hi:
                return 'each at most %s' % show(hi)
        return None
    return "the panel can't change this kind of parameter. Ask your agent to change it"


def outside(p, v):
    """The design's limit v breaks ('at most 200'), or None: a value of the right kind outside its
    range, which the panel lets the person build with once they say yes."""
    return None if wrong(p, v, ranges=False) else wrong(p, v)


def same(a, b):
    """a == b, where 1 and 1.0 match (the page's JSON can't tell them apart) but true and 1 don't."""
    if number(a) and number(b):
        return a == b
    return type(a) is type(b) and a == b


def show(x):
    return ('%d' % x) if float(x).is_integer() else ('%g' % x)


NOTE_TEXT_MAX = 8 << 20   # bytes: a note's JSON, its picture left out (that is a file of its own)


def read_plain(path, limit=NOTE_TEXT_MAX, errors='strict'):
    """The text of path when it is a plain file of at most limit bytes, read without following a
    link; OSError otherwise. A project from elsewhere can put a link, a FIFO or a device where a
    note should be, and reading one of those could hang or read one of the person's own files."""
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
                 | getattr(os, 'O_BINARY', 0))
    with os.fdopen(fd, 'rb') as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_size > limit:
            raise OSError('%s is not a plain file, or is too big' % path)
        data = f.read(limit + 1)
    if len(data) > limit:
        raise OSError('%s is too big' % path)
    return data.decode('utf-8', errors)


def write_new(path, data):
    """Writes data (text or bytes) to path, which must not be there yet. With O_EXCL the system
    never follows a link at path, so a link a project brought into notes/ can't aim the write at
    one of the person's files."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0), 0o666)
    with os.fdopen(fd, 'wb') as f:
        f.write(data.encode('utf-8') if isinstance(data, str) else data)


def write_part(path, data):
    """write_new for a file written whole and then renamed: one left over, or brought by a project,
    is removed first. Removing a link removes the link, not the file it points at."""
    try:
        os.remove(path)
    except FileNotFoundError:
        pass
    write_new(path, data)


def make_notes(folder):
    """Makes notes/ when it isn't there. Made now, it was deleted while the viewer ran, and its list of
    read notes with it: start the list empty, so the next note counts as unread for whatever agent
    asks first. Everything that writes into notes/ makes it through here."""
    if folder.is_symlink():     # a project from elsewhere could aim notes/ at one of the person's folders
        raise OSError("%s is a link, so the viewer doesn't write notes there. Move it away and run this "
                      "again" % folder)
    if folder.is_dir():
        return
    folder.mkdir(exist_ok=True)
    for name in ('.had', '.read'):
        try:
            with open(folder / name, 'x', encoding='utf-8'):
                pass
        except FileExistsError:
            pass


def claim(folder, base=None):
    """A free note name in folder, <date>_<time>[_n], held by a .claim file until done() lets it go:
    two notes in the same second, from the page and from the Customizer, never share a name. Nor
    does a note take a name notes/.had lists as handed out: a project can come with a .had that
    lists names still to come, and the agent would never get those notes."""
    make_notes(folder)
    base = base or time.strftime('%Y-%m-%d_%H%M%S')
    name, n = base, 1
    try:
        had = set(read_plain(folder / '.had').split())
    except (OSError, ValueError):       # none yet, or one hand_out will refuse
        had = set()
    while True:
        try:
            with open(folder / (name + '.claim'), 'x'):
                pass
            if (name + '.json' not in had
                    and not any(os.path.lexists(folder / (name + ext)) for ext in ('.json', '.png', '.svg'))):
                return name
            os.remove(folder / (name + '.claim'))
        except FileExistsError:
            pass
        n += 1
        name = '%s_%d' % (base, n)


def private(folder):
    """Takes a folder away from other users; the user's own rights stay. Skipped where that fails."""
    try:
        os.chmod(folder, os.stat(folder).st_mode & 0o700)
    except OSError:
        pass


def note_key(make=False):
    """The key that marks this computer's notes, as bytes; made on first use when make. None when
    there's none and it can't be made (a read-only home, say): then no note counts as made here."""
    f = KEY_FILE[0]
    try:
        return bytes.fromhex(f.read_text(encoding='ascii').strip()) or None
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        return None
    if not make:
        return None
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        private(f.parent.parent)                  # the kit's data folder
        private(f.parent)
        # Written whole beside it, then linked in: a second process never reads half a key, and
        # two that make one at once both end up with the winner's.
        part = f.with_name('.%s.part-%d-%d' % (f.name, os.getpid(), threading.get_ident()))
        fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w', encoding='ascii') as h:
            h.write(os.urandom(32).hex() + '\n')
        try:
            os.link(part, f)
        except FileExistsError:
            pass
        except OSError:                           # no hard links on this disk
            try:
                os.rename(part, f) if not f.exists() else None
            except OSError:
                pass
        finally:
            try:
                part.unlink()
            except OSError:
                pass
        return bytes.fromhex(f.read_text(encoding='ascii').strip()) or None
    except (OSError, ValueError):
        return None


def signed_text(folder, name, note):
    """What a note's mark is made from: the notes folder, the note's name, the note without its mark
    and the hashes of its picture and SVG. None when it can't be: a picture that isn't the note's
    own plain file beside it, or a note JSON can't write as it reads."""
    files = {}
    for key, ext in (('picture', '.png'), ('marks_svg', '.svg')):
        if key not in note:
            continue
        if note[key] != name + ext:
            return None
        p = folder / (name + ext)
        try:
            st = os.lstat(p)
            if not stat.S_ISREG(st.st_mode) or st.st_size > PICTURE_MAX:
                return None
            files[key] = hashlib.sha256(p.read_bytes()).hexdigest()
        except OSError:
            return None
    try:
        body = json.loads(json.dumps({k: v for k, v in note.items() if k != MARK}))
        return json.dumps({'folder': folder_id(folder), 'name': name, 'note': body, 'files': files},
                          sort_keys=True)
    except (TypeError, ValueError, RecursionError):
        return None


def folder_id(folder):
    """The notes folder as the mark names it. On macOS and Windows a folder answers to its name in
    any case and in either Unicode spelling, so the person's own notes stay theirs however the
    project's path was typed."""
    s = str(Path(folder).resolve())
    return unicodedata.normalize('NFC', s).casefold() if sys.platform in ('darwin', 'win32') else s


def mark(key, text):
    return hmac.new(key, text.encode('utf-8'), hashlib.sha256).hexdigest()


def made_here(path):
    """True when the note at path was written by a viewer on this computer, for this user and this
    project folder, and nothing in it or its picture changed since."""
    try:
        raw = read_plain(path)
        note = json.loads(raw)
    except (OSError, ValueError, RecursionError):
        return False
    if not isinstance(note, dict) or not isinstance(note.get(MARK), str):
        return False
    # The file must be exactly what finish_note wrote. JSON readers differ on odd files (a key
    # twice: Python keeps the last, a person reading it sees both), so the mark covers the text.
    if raw != note_text(note):
        return False
    key = note_key()
    text = key and signed_text(Path(path).parent, Path(path).stem, note)
    # As bytes: compare_digest raises on a str with other than ASCII in it, and a note can hold any.
    return bool(text) and hmac.compare_digest(note[MARK].encode('utf-8', 'replace'), mark(key, text).encode())


def note_text(note):
    """A note's file as the viewer writes it."""
    return json.dumps(note, indent=1, ensure_ascii=False) + '\n'


def finish_note(folder, name, note):
    """Writes the note's JSON last, under another name and then renamed, so whoever sees it
    (--next-note) sees it whole; then lets the name's claim go. Marks it as made here (made_here).
    Returns the JSON's path."""
    part = folder / (name + '.json.part')
    note = {k: v for k, v in note.items() if k != MARK}     # one the page sent isn't the viewer's
    key = note_key(make=True)
    text = key and signed_text(folder, name, note)
    if text:
        note[MARK] = mark(key, text)
    try:
        write_part(part, note_text(note))
        os.replace(part, folder / (name + '.json'))
    finally:
        try:
            os.remove(folder / (name + '.claim'))
        except OSError:
            pass
    return folder / (name + '.json')


def write_note(project, note):
    """A note with no picture (the Customizer's), as notes/<time>.json; returns its path."""
    folder = project / 'notes'
    return finish_note(folder, claim(folder), note)


def fusion_scripts():
    # Fusion's Scripts folder, where each script's run.lock is (fusion/tools/fusion_outputs.py).
    return Path.home() / 'Library' / 'Application Support' / 'Autodesk' / 'Autodesk Fusion 360' / 'API' / 'Scripts'


def fusion_running():
    # Fusion is open (fusion_outputs.fusion_up). Elsewhere than macOS, the run itself says if it isn't.
    if sys.platform != 'darwin':
        return True
    return subprocess.run(['pgrep', '-x', 'Autodesk Fusion'], capture_output=True).returncode == 0


def alive(pid):
    if not 0 < pid < 2 ** 31:      # 0 and -1 name process groups; a huge one overflows os.kill
        return False
    if os.name == 'nt':            # os.kill(pid, 0) would end the process there
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)          # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        try:
            return bool(k.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259   # STILL_ACTIVE
        finally:
            k.CloseHandle(h)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def poses(view, base):
    """The drivers the page poses without a build, as their parts only move (rule SCAD-34): those of
    view.json's joint table that aren't marked rebuild, among the parameters."""
    drivers = view.get('drivers') if isinstance(view, dict) else None
    if not isinstance(drivers, dict):
        return []
    return sorted(k for k, x in drivers.items() if k in base and not (isinstance(x, dict) and x.get('rebuild')))


def unposed(d, values):
    """The values without the drivers the page poses: what a preview builds, and what tells whether
    the model on screen is still the one built."""
    return {k: v for k, v in values.items() if k not in d.get('poses', ())} if values is not None else None


class Customizer:
    def __init__(self, project, view_reader, workers=None, python=sys.executable, rebuilders=None, fusion_up=None,
                 table_check=None):
        self.project = Path(project).resolve()
        # (data, where) -> raises with the reason when a joint table can't pose the parts; serve.py's
        # check_table. A preview whose table fails it fails, and the last good model stays.
        self.table_check = table_check
        # Names this project to the page, which keeps the person's choices (Update live, folded
        # groups) per project: every project is served on the same port, so they share a browser store.
        self.key = hashlib.sha1(str(self.project).encode()).hexdigest()[:12]
        self.view_reader = view_reader      # () -> view.json's data or None; serve.py's reader
        self.workers = workers or WORKERS
        self.python = python
        self.rebuilders = rebuilders or REBUILDERS
        self.fusion_up = fusion_up or fusion_running
        self.rebuild = None        # the last rebuild after a Save: {state: running|done|failed, seconds, error, ended}
        self.rebuilding = False    # a rebuild thread runs
        self.rebuild_design = None # the design the running rebuild builds
        self.rebuild_interrupted = False  # close() wrote its note: the thread writes none
        self.rebuild_thread = None
        self.rebuild_pid = None    # the pid of the rebuild's tool while it runs: its out/running isn't the agent's
        self.built_later = {}      # {name: built value} a Save during a round leaves for keep_built, after it
        self.cv = threading.Condition()
        self.cache = {}            # (kind, target, stamp) -> the worker's --params answer
        self.stamp = None          # the last design stamp seen
        self.want = None           # the person's values that differ from the built ones, None until the
                                   # first change; the rest follow the design, so a new default shows (D17)
        self.allow = set()         # names whose value may break the design's limits: the person said yes
        self.asked = 0             # goes up with each change the page sends
        self.handled = 0           # the last change the thread finished with
        self.state = 'idle'        # idle, rendering, stopping, busy
        self.busy_why = ''
        self.started = None
        self.proc = None
        self.out = None            # the running render's folder, for its stage (Fusion)
        self.cancel = 0            # the last change a Cancel stopped: that one and the ones before it
        self.closer = None         # the worker closing the Fusion preview tab, while it runs
        self.tab_open = False      # a Fusion preview tab may be open: set when a Fusion worker starts,
                                   # cleared only when a close worker ends well. A Cancel or a give-up
                                   # leaves no files on screen, but may leave the tab.
        self.dirty = False         # the person sent values no values note has told about yet: a render
                                   # the design's own change starts (D17) writes no note of its own
        self.params_lock = threading.Lock()
        self.seq = 0               # goes up whenever what the scene shows, or the status, changes
        self.shown = None          # the values the preview files on screen were built with
        self.files = None          # those files: [{"stl": absolute path, "part", "color"}]
        self.table = {}            # their joint table (joints, moving, drivers, not_together), when the design has one
        self.last = None           # the last render's outcome: {ok, error, seconds, cancelled}
        self.noted = None          # the values of the last values note
        self.note_due = None       # (time, values) for the next values note
        self.errors_noted = set()
        self.closed = False
        self.thread = None
        self.n = self.first_folder()

    # ---- what the page reads

    def design(self):
        """find() for this project, with its parameters: adds "params" and "baseline", or "why"."""
        try:
            view = self.view_reader()
        except Exception:          # a broken view.json: the scene says why; the panel still tries
            view = None
        d = find(self.project, view)
        if 'why' in d:
            return d
        try:
            answer = self.params(d)
        except RuntimeError as e:
            return {**d, 'why': str(e)}
        params = answer.get('params') or []
        if not params:
            return {**d, 'why': answer.get('error') or 'the design has no parameters for the Customizer', 'short': answer.get('short')}
        built = d['built_with'] if d['built_with'] is not None else answer.get('built_with') or {}
        # A row the panel shows only to say why it can't be set (kind "problem") has no value to send.
        vals = {p['name']: p['value'] for p in params if p['kind'] != 'problem'}
        # The values the saved parts were built with: the scene shows them at these (D7).
        base = dict(vals)
        base.update({k: v for k, v in built.items() if k in base})
        # The design file's own values: what Reset goes back to and what "changed" means on the page
        # (D6). They differ from the built ones after a Save, until the agent's next round.
        defaults = dict(vals)
        now = answer.get('file_values') or {}
        if d.get('source'):
            # The parameters are the snapshot's; the file may be newer (D5): its values, for the names both have.
            try:
                now = save_values.file_values('openscad', d['target'], list(vals), self.project)[0]
            except (OSError, ValueError):
                now = {}
        defaults.update({k: v for k, v in now.items() if k in vals and v is not None})
        drivers = view.get('drivers') if isinstance(view, dict) else None
        return {**d, 'params': params, 'baseline': base, 'defaults': defaults, 'poses': poses(view, base),
                'drivers': sorted(k for k in drivers if k in base) if isinstance(drivers, dict) else []}

    def file_of(self, d):
        # The file Save writes: the .scad, or the Fusion build code with PARAMS.
        return d['code'] if d['kind'] == 'fusion' else d['target']

    def key_of(self, d):
        # The design's stamp: its file, and for Fusion the parameters its last round wrote. With a
        # snapshot, the snapshot's SHA-1 in place of the file (D5): the agent's edits to the design file
        # start no render; a round or live that moves the snapshot does. The files it includes have no
        # snapshot: they are stamped as they are, so an edit to an included part starts a render.
        stamps = []
        source = d.get('source')
        more = [self.project / 'stl' / 'params.json'] if d['kind'] == 'fusion' else []
        if d['kind'] == 'openscad':           # the files of its own it includes: their parameters show too
            try:
                more = [Path(g) for g in scad_params.includes(self.file_of(d), source['text'] if source else None,
                                                             top=self.project)]
            except (OSError, UnicodeDecodeError):
                more = []
        if source:
            stamps.append(('sha1', source['sha1']))
        for g in ([] if source else [self.file_of(d)]) + more:
            try:
                st = g.stat()
                stamps.append((st.st_mtime_ns, st.st_size))
            except OSError:
                stamps.append(None)
        return (d['kind'], str(d['target']), tuple(stamps))

    def params(self, d):
        """The worker's --params answer, read again only when the design file changes."""
        with self.cv:
            # The stamp is read under the lock: a Save writes the file and takes its new stamp under
            # it too, so its own change never starts a render.
            key = self.key_of(d)
            if key in self.cache:
                return self.answer(self.cache[key])
            # The design changed while the panel was open (D17): render the person's values again on
            # the new design; values back to the new built ones show the saved parts. Once per change,
            # though the page and the render thread both ask.
            if self.stamp is not None and self.stamp != key and self.want is not None:
                self.asked += 1
                self.note_due = None
                self.start()
                self.cv.notify_all()
            self.stamp = key
        # One read at a time, and a failed read is kept like a good one, so a broken design file
        # doesn't start a worker on every look from every page.
        with self.params_lock:
            if key not in self.cache:
                self.cache = {key: self.read_params(d)}
            return self.answer(self.cache[key])

    @staticmethod
    def answer(a):
        if isinstance(a, RuntimeError):
            raise a
        return a

    def read_params(self, d):
        """The worker's --params answer, or the RuntimeError that says why there is none. With a
        snapshot, the snapshot's parameters, from a copy: a round that moves it meanwhile can't
        change what the worker reads."""
        cmd = [self.python, str(self.workers[d['kind']]), str(d['target']), '--params']
        copy = None
        try:
            if d.get('source'):
                fd, copy = tempfile.mkstemp(prefix='shown.', suffix='.scad')
                with os.fdopen(fd, 'wb') as f:
                    f.write(d['source']['text'].encode('utf-8'))
                cmd += ['--from', copy]
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=PARAMS_TIMEOUT, cwd=str(self.project))
        except subprocess.TimeoutExpired:
            return RuntimeError('reading the parameters took over %d s' % PARAMS_TIMEOUT)
        except OSError as e:
            return RuntimeError("couldn't start the worker: %s" % e)
        finally:
            if copy:
                try:
                    os.remove(copy)
                except OSError:
                    pass
        try:
            answer = json.loads(p.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            err = (p.stderr.strip().splitlines() or ['no answer'])[-1]
            return RuntimeError("couldn't read the parameters: %s" % err)
        if not isinstance(answer, dict):
            return RuntimeError("couldn't read the parameters: not an object")
        if d['kind'] == 'fusion' and answer.get('params'):
            # params.json has the values of the last round; the build script's PARAMS may be newer.
            try:
                answer['file_values'] = save_values.file_values('fusion', d['code'], [p['name'] for p in answer['params']])[0]
            except OSError:
                pass
        return answer

    def status(self):
        """What /customize.json answers: the panel's whole state."""
        d = self.design()
        with self.cv:
            base = d.get('baseline')
            values = self.current(base)
            if (base is not None and self.files is not None and unposed(d, values) == unposed(d, base)
                    and self.state == 'idle' and self.asked == self.handled):
                # The agent's round built the values on screen (after a Save): the saved parts again.
                self.asked += 1
                self.start()
                self.cv.notify_all()
            # A Save with values left for the agent starts no rebuild: the agent's round it waited for ended.
            if self.built_later and not self.rebuilding and 'why' not in d and not self.agent_running(d):
                self.keep_built_later(d)
            out = {'available': 'why' not in d, 'why': d.get('why'), 'short': d.get('short'), 'none': d.get('none', False),
                   'kind': d.get('kind'), 'project': self.key,
                   'design': d.get('design'), 'params': d.get('params'), 'baseline': base,
                   'defaults': d.get('defaults'), 'poses': d.get('poses', []),
                   'values': values, 'allow': sorted(self.allow), 'seq': self.seq, 'state': self.state, 'busy_why': self.busy_why,
                   'elapsed': round(time.time() - self.started, 1) if self.started else None,
                   'last': self.last, 'shown': self.shown if self.files is not None else base,
                   # A change taken but not started yet: the page says it is on its way.
                   'queued': self.asked != self.handled and self.state == 'idle',
                   'previewing': self.files is not None,
                   'stage': self.stage(d) if self.state in ('rendering', 'stopping') else None,
                   'rebuild': self.rebuild_status(), 'busy_since': None}
            # What a preview waits for, and since when (D9): the agent's build, before the worker starts
            # (busy) or, for Fusion, while the worker waits for Fusion (queued).
            if 'why' not in d and (self.state == 'busy' and self.busy_why == WAIT_AGENT or
                                   (out['stage'] or {}).get('step') == 'queued'):
                out['busy_since'] = self.agent_hold(d)[1]
            # The design file changed since the parts on screen were built: previews use the snapshot,
            # and the panel's foot says when it was built (D8).
            out['built_at'] = None
            if d.get('source'):
                try:
                    now = hashlib.sha1(read_plain(d['target']).encode('utf-8')).hexdigest()
                except (OSError, ValueError):
                    now = None
                if now != d['source']['sha1']:
                    out['built_at'] = d['source']['at']
            # Values changed since the model on screen was built; the drivers the page poses don't count,
            # as the page moves the parts for them.
            out['stale'] = values is not None and out['shown'] is not None and unposed(d, values) != unposed(d, out['shown'])
            return out

    def current(self, base):
        """The values the panel shows: the person's, kept for the names that still exist; the rest
        from the baseline."""
        if base is None:
            return None
        return self.current_from(self.want or {}, base)

    @staticmethod
    def current_from(want, base):
        return {k: want.get(k, v) for k, v in base.items()}

    def shown_values(self):
        """The values of the model on screen, for a picture note (D18), or None when the saved parts show."""
        with self.cv:
            return dict(self.shown) if self.files is not None else None

    # ---- what the page sends

    def set_values(self, values, allow=()):
        """Takes the person's values (all of them, or only the changed ones) and starts a render.
        allow: the names the person said yes to building outside the design's limits."""
        d = self.design()
        if 'why' in d:
            raise BadValues(d['why'])
        if not isinstance(values, dict):
            raise BadValues('expected {"name": value}')
        if not isinstance(allow, (list, tuple)) or not all(isinstance(k, str) for k in allow):
            raise BadValues('expected {"outside": ["name", ...]}')
        # A driver stays inside its range: the joint table poses it only there, and a value outside
        # fails the round (rule SCAD-34). The design's range is the one to widen.
        allow = set(allow) - set(d.get('drivers', ()))
        new = check(d['params'], values, d['baseline'], d['defaults'], allow)
        with self.cv:
            # A POST of only the changed names keeps the yes for a held value it doesn't touch.
            self.allow = allow | {k for k in self.allow if k not in values}
            before = self.current(d['baseline'])
            merged = {**before, **new}
            self.want = {k: v for k, v in merged.items() if v != d['baseline'][k]}
            self.dirty = True
            if unposed(d, merged) == unposed(d, before):
                # Only drivers the page poses: nothing to build, and nothing waits for the agent's round.
                # The model on screen is now at these values; the note waits for them to rest.
                if self.files is not None:
                    self.shown.update({k: merged[k] for k in d['poses']})
                if self.asked == self.handled:
                    self.note_due = self.note_after(d, merged)
                self.cv.notify_all()
                return self.status()
            self.asked += 1
            self.note_due = None       # the note waits for these values to rest
            self.start()
            self.cv.notify_all()
        return self.status()

    def note_after(self, d, values):
        # Under the lock: the values note once these values rest. One back at the built values only
        # says so after a note told of others.
        if self.dirty and values != self.noted and (values != d['baseline'] or self.noted is not None):
            return (time.time() + NOTE_AFTER, dict(values))
        return None

    def posed(self, d, values):
        # Under the lock: values with the drivers the page poses at the person's values now, which a
        # driver moved since these values were taken may have changed.
        now = self.current(d['baseline'])
        return {**values, **{k: now[k] for k in d.get('poses', ()) if k in now}}

    def stop_render(self):
        """Cancel: stops the render running now; the panel keeps its values, marked not updated."""
        with self.cv:
            # Whatever the state: a change not started yet is stopped too.
            if self.asked != self.handled or self.state in ('rendering', 'busy', 'stopping'):
                self.cancel = self.asked
                self.cv.notify_all()
        return self.status()

    def problem(self, d):
        # What stops the Customizer that only the agent can fix, as (what to do, the detail), or None.
        if 'why' in d and not d.get('none'):
            return d.get('short') or 'Customizer can\'t start', d['why']
        last = self.last
        if last and not last.get('ok') and not last.get('you') and not last.get('cancelled') and last.get('error'):
            return last.get('short') or 'Preview failed', last['error']
        if last and last.get('ok') and last.get('slow'):
            return SLOW_SHORT, slow_detail(last['slow'])
        return None

    def tell(self):
        """Tell my agent: the problem to fix, when one stops the Customizer; else the values note, now."""
        d = self.design()
        with self.cv:
            problem = self.problem(d)
        if not problem and 'why' in d:     # nothing to tell: no design here
            raise BadValues(d['why'])
        if problem:
            with self.cv:
                shown = dict(self.shown) if self.shown and self.last and self.last.get('slow') else None
            return self.fix_note(d, *problem, values=shown)
        with self.cv:
            values = self.current(d['baseline'])
            self.note_due = None
        f = self.values_note(d, values, asked=True)
        return f

    # ---- Save (D37)

    def save_rows(self, d=None, values=None):
        """What Save would change: each value the person set that differs from the design file now,
        as {name, label, unit, file, yours, why}; why says what stops the panel writing it (the agent
        does those). Also busy (the agent's round runs), snapshot (the round renders the text it read at its
        start, D2) and unbuilt (the values aren't previewed).
        values: the page's own values, when it holds some not sent yet (Update live off)."""
        d = d or self.design()
        if 'why' in d:
            raise BadValues(d['why'])
        if values is not None:
            if not isinstance(values, dict):
                raise BadValues('expected {"values": {"name": value}}')
            values = check(d['params'], values, d['baseline'], d['defaults'], True)
        names = list(d['defaults'])
        try:
            now, why = save_values.file_values(d['kind'], self.file_of(d), names, self.project)
        except OSError as e:
            raise BadValues("can't read %s: %s" % (d['design'], e))
        s = self.status()
        mine = {**s['values'], **(values or {})}
        rows = []
        for p in d['params']:
            k = p['name']
            if k not in mine:
                continue
            file = now.get(k) if now.get(k) is not None else d['defaults'][k]
            if same(mine[k], file) and type(mine[k]) is type(file):
                continue
            rows.append({'name': k, 'label': p.get('label') or k, 'unit': p.get('unit') or '',
                         'file': file, 'yours': mine[k], 'why': why.get(k), 'outside': outside(p, mine[k])})
        with self.cv:
            rebuilding = self.rebuilding
        # The rebuild's own round isn't the agent's (agent_hold): the dialog warns only of the agent's (D10).
        return {'rows': rows, 'design': d['design'], 'into': self.into(d, [r['name'] for r in rows]), 'busy': self.agent_running(d),
                'rebuilding': rebuilding, 'snapshot': bool(d.get('source')),
                'unbuilt': bool(s['stale'] or s['queued'] or s['state'] != 'idle' or
                                any(not same(mine[k], s['values'].get(k)) for k in mine) or
                                (s['last'] and not s['last'].get('ok')))}

    def into(self, d, names, path=False):
        # The names of the files Save writes these values into: the design's, or a file it includes
        # that sets one (a fit scene's part). The design's own first.
        try:
            files = {Path(f).resolve() for f in save_values.owners(d['kind'], self.file_of(d), names, self.project).values()}
        except OSError:
            files = set()
        mine = Path(self.file_of(d)).resolve()
        # path: each as a path from the project (../part.scad), for the agent's note; else its name.
        say = (lambda f: os.path.relpath(f, self.project.resolve())) if path else (lambda f: f.name)
        return [d['design'] if path else Path(d['design']).name] * (not files or mine in files) + \
            sorted(say(f) for f in files if f != mine)

    def save(self, values, expect):
        """Writes the values the person ticked into the design file. expect {name: the file's value
        the dialog showed}: FileChanged, with the new rows, when the file moved since. Values the panel
        can't write go to the agent in the save note. Returns the status, with "saved" and "note"."""
        d = self.design()
        if 'why' in d:
            raise BadValues(d['why'])
        if not isinstance(values, dict) or not values:
            raise BadValues('expected {"values": {"name": value}} with at least one value')
        if not isinstance(expect, dict):
            raise BadValues('expected {"expect": {"name": value}}')
        values = check(d['params'], values, d['baseline'], d['defaults'], True)
        f = self.file_of(d)
        with self.cv:
            try:
                skipped = save_values.write(d['kind'], f, values, {k: v for k, v in expect.items() if k in values},
                                            self.project)
            except save_values.Changed:
                changed = True
            except OSError as e:
                raise BadValues("can't write %s: %s" % (d['design'], e.strerror or e))
            else:
                changed = False
                written = {k: v for k, v in values.items() if k not in skipped}
                # Values left for the agent: its round builds everything, so no second build races it.
                rebuild = bool(written) and not skipped
                # With a snapshot, the panel's built values come from it (D5): view.json needs none.
                if written and d['kind'] == 'openscad' and not d.get('source'):
                    built = {k: d['baseline'][k] for k in written}
                    if self.rebuilding or self.agent_running(d):
                        # A round runs and writes view.json at its end: keep_built waits for that
                        # round to end, so the two never write it at once (D3).
                        self.built_later = {**built, **self.built_later}
                    else:
                        self.keep_built(d, built)
                # The design's new stamp, so the Save's own change starts no render: the screen stays
                # the preview, now of the design's own values, until the agent's round builds them.
                self.stamp = self.key_of(d)
                current = self.current(d['baseline'])
                self.noted, self.note_due, self.dirty = dict(current), None, False
                self.seq += 1
                spawn = self.start_rebuild(d, spawn=False) if rebuild else False
        if changed:
            raise FileChanged(self.save_rows()['rows'])
        try:
            note = self.save_note(d, {k: {'from': d['defaults'].get(k), 'to': v} for k, v in written.items()},
                                  {k: {'from': d['defaults'].get(k), 'to': values[k], 'why': w} for k, w in skipped.items()},
                                  rebuild)
        finally:
            # After the save note: a rebuild that fails at once must not get its note out first.
            if spawn:
                self.spawn_rebuild(d)
        out = self.status()
        out['saved'] = sorted(written)
        out['into'] = self.into(d, sorted(written))
        out['agent'] = sorted(skipped)
        out['note'] = note.relative_to(self.project).as_posix() if note else None
        out['rebuilding'] = rebuild
        return out

    def keep_built_later(self, d):
        # Under the lock, once no round runs: the built values a Save during a round left (built_later).
        later, self.built_later = self.built_later, {}
        # The parts on screen keep their built values in view.json, unless a snapshot now names what
        # they were built from (D5), or this round built them.
        if later and d['kind'] == 'openscad' and shown_of(d['target']) is None:
            try:
                self.keep_built(d, later)
            except OSError as e:
                print('view.json not written: %s' % e, flush=True)

    def keep_built(self, d, built_now):
        # OpenSCAD reads its built values from view.json (scad_run writes "customize.built_with" each
        # round): a saved name keeps the value the parts on screen were built with, until the next round.
        # built_now: {name: that value}. Written whole under another name and renamed (save_values.put).
        f = self.project / 'view.json'
        try:
            view = json.loads(read_plain(f))
        except (OSError, ValueError, RecursionError):    # RecursionError: nested too deep to read
            return
        if not isinstance(view, dict):
            return
        c = view.get('customize')
        if not isinstance(c, dict):
            c = view['customize'] = {'openscad': d['design']}
        built = c.get('built_with')
        if not isinstance(built, dict):
            built = c['built_with'] = {}
        for k, v in built_now.items():
            built.setdefault(k, v)
        save_values.put(f, json.dumps(view, indent=1, ensure_ascii=False))

    def save_note(self, d, saved, agent, rebuild=False):
        words = lambda rows: ', '.join('%s %s -> %s' % (k, json.dumps(r['from']), json.dumps(r['to'])) for k, r in rows.items())
        into = ' and '.join(self.into(d, list(saved), path=True))    # a fit scene's part values go to the part's file
        note = {'kind': 'customizer', 'design': d['design'], 'engine': d['kind'], 'asked': True,
                'saved': saved, **({'not_written': agent} if agent else {}),
                'text': ('The person saved values from the viewer\'s Customizer into %s: %s.' % (into, words(saved))
                         if saved else 'The person asked to save values from the viewer\'s Customizer into %s.' % d['design']) +
                        (' The panel could not write these, so they are yours to change: %s.' % words(agent) if agent else ''),
                'what_to_do': ('The viewer is rebuilding the parts from the saved values: wait for its "rebuild" note '
                               'before running a round of your own. Record the change in decisions.md with the '
                               'person\'s words.' if rebuild else
                               'Run a normal round so the saved parts and pictures match the design file, and record '
                               'the change in decisions.md with the person\'s words. ' +
                               ('Change the values in not_written in the design yourself first (each says why the panel '
                                'could not), then run the round.' if agent else ''))}
        if rebuild:
            note['rebuilding'] = True
        note['what_to_do'] = note['what_to_do'].strip()
        try:
            f = write_note(self.project, note)
        except OSError as e:
            print('customizer note not written: %s' % e, flush=True)
            return None
        print('note saved: %s' % f, flush=True)
        return f

    # ---- the rebuild after a Save (#8)

    def start_rebuild(self, d, spawn=True):
        """Under the lock: builds the saved parts again, as the agent's round would, in a thread. A
        rebuild is never stopped (a stopped round leaves stl/ half empty, and Fusion finishes a build
        it started anyway): when the design file changed during one, it runs once more after. With
        spawn=False the caller starts the thread (spawn_rebuild) once out of the lock; returns whether
        one is needed."""
        if self.rebuilding:
            return False               # the running one sees the file changed and builds again
        self.rebuilding = True
        self.rebuild_design = d
        self.rebuild = {'state': 'running', 'seconds': None, 'error': None, 'started': time.time(), 'ended': None}
        self.seq += 1
        if spawn:
            self.spawn_rebuild(d)
        return not spawn

    def spawn_rebuild(self, d):
        # Kept so a caller can wait for its end: the note is written after `rebuilding` goes False.
        self.rebuild_thread = threading.Thread(target=self.rebuild_loop, args=(d,), daemon=True, name='rebuild')
        self.rebuild_thread.start()

    def rebuild_status(self):
        # Under the lock: what /customize.json says of the rebuild; "ago" is seconds since it ended.
        r = self.rebuild
        if not r:
            return None
        now = time.time()
        state = r['state']
        if state == 'running' and self.rebuilding and (self.rebuild_design or {}).get('kind') == 'openscad' \
                and self.agent_running(self.rebuild_design):
            state = 'waiting'          # its round waits for the agent's to end (D10)
        return {'state': state, 'error': r['error'],
                'seconds': r['seconds'] if r['seconds'] is not None else round(now - r['started']),
                'ago': round(now - r['ended'], 1) if r['ended'] else None}

    def file_text(self, d):
        try:
            return self.file_of(d).read_bytes()
        except OSError:
            return None

    def rebuild_loop(self, d):
        t0 = time.time()
        while True:
            before = self.file_text(d)
            try:
                ok, error, tail = self.rebuild_once(d)
            except Exception as e:     # the panel must not say "Rebuilding" forever
                ok, error, tail = False, 'the rebuild crashed: %s: %s' % (type(e).__name__, e), ''
            with self.cv:
                # A Save, or the agent, changed the design during the build: the parts are behind it.
                again = not self.closed and self.file_text(d) != before
                if self.closed and self.rebuild_interrupted:
                    self.rebuilding = False
                    return             # close() already wrote the note
                if not again:
                    self.keep_built_later(d)
                    seconds = round(time.time() - t0)
                    self.rebuild = {'state': 'done' if ok else 'failed', 'seconds': seconds, 'error': error,
                                    'started': t0, 'ended': time.time()}
                    self.rebuilding = False
                    self.seq += 1
                    self.cv.notify_all()
            if not again:
                break
        try:
            self.rebuild_note(d, ok, seconds, error, tail)
        except Exception as e:
            print('rebuild note not written: %s: %s' % (type(e).__name__, e), flush=True)

    def rebuild_once(self, d):
        """One build of the saved parts: (ok, the error in a sentence, the log's last lines)."""
        tool = str(self.rebuilders[d['kind']])
        if d['kind'] == 'openscad':
            return self.run_tool([tool, str(d['target']), 'round', '--quiet'], d['target'].parent / 'out' / 'run.log')
        name = d['target'].name
        if not self.fusion_up():
            return False, "Fusion isn't running. Open it, and your agent's next round builds the parts.", ''
        end = time.time() + REBUILD_WAIT
        while True:
            ok, error, tail = self.run_tool([tool, 'run', name, '--mode', 'saved'])
            # The agent's own run holds the design: wait for it, then build the saved values.
            if ok or 'is already running' not in error or time.time() > end or self.closed:
                break
            time.sleep(REBUILD_RETRY)
        if not ok:
            return ok, error, tail
        # No --prune: deleting a part the new values dropped is the agent's call (fusion/rules.md).
        ok, error, more = self.run_tool([tool, 'collect', name, str(self.project)])
        return ok, error, '\n'.join((tail + '\n' + more).strip().splitlines()[-LOG_TAIL:])

    def run_tool(self, args, log=None):
        # Runs a kit tool to its end, never killed; (ok, the error in a sentence, the last lines). Its
        # pid is kept while it runs: the out/running it writes is the rebuild's own, not the agent's (D10).
        p = subprocess.Popen([self.python] + args, cwd=str(self.project), stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
        with self.cv:
            self.rebuild_pid = p.pid
        try:
            stdout = p.communicate()[0]
        finally:
            with self.cv:
                self.rebuild_pid = None
        text = stdout.decode('utf-8', 'replace')
        if log is not None:
            try:
                text = read_plain(log, errors='replace') + '\n' + text
            except OSError:
                pass
        lines = [l.rstrip() for l in text.splitlines() if l.strip()]
        if p.returncode == 0:
            return True, None, '\n'.join(lines[-LOG_TAIL:])
        ends = ('CHECK FAILED', 'STOPPED', 'DONE')
        said = [re.sub(r'^\d\d:\d\d:\d\d\s+', '', l).strip() for l in lines]
        error = next((l for l in reversed(said) if l and l not in ends), 'the build stopped (exit %s)' % p.returncode)
        return False, error[:300], '\n'.join(lines[-LOG_TAIL:])

    def rebuild_note(self, d, ok, seconds, error, tail):
        note = {'kind': 'rebuild', 'design': d['design'], 'engine': d['kind'], 'ok': ok, 'seconds': seconds}
        missed = [re.sub(r'^\d\d:\d\d:\d\d\s+', '', l).strip() for l in (tail or '').splitlines()
                  if 'pictures:' in l and 'not drawn' in l]
        if ok and missed:
            note['pictures_not_drawn'] = missed
        if ok:
            note['text'] = 'The viewer rebuilt the parts from the saved values in %d s.' % seconds
            note['what_to_do'] = (('Nothing to build: the parts and view.json match the design file, but the '
                                   'pictures were not drawn (pictures_not_drawn says why), so this design has '
                                   'none yet.' if missed else
                                   'Nothing to build: the parts, pictures and view.json match the design file. Look at '
                                   'the pictures if the change could break something.') +
                                  (' collect ran without --prune: the files of a part the new values dropped stay '
                                   'until your next round\'s collect --prune.' if d['kind'] == 'fusion' else ''))
        else:
            note['text'] = 'The viewer\'s rebuild after the Save FAILED: %s' % error
            note['log_tail'] = tail
            note['what_to_do'] = ('Read log_tail and tell the person what broke, in plain words. Change nothing '
                                  'unasked; after a fix, run a normal round.')
        f = write_note(self.project, note)
        print('note saved: %s' % f, flush=True)
        return f

    def rebuild_stopped_note(self, d):
        r = self.rebuild or {}
        seconds = round(time.time() - r.get('started', time.time()))
        note = {'kind': 'rebuild', 'design': d['design'], 'engine': d['kind'], 'ok': False, 'seconds': seconds,
                'interrupted': True,
                'text': 'The viewer stopped %d s into its rebuild after the Save; its build may still be '
                        'running, but no note will say how it ended.' % seconds,
                'what_to_do': 'Run a normal round so the parts and pictures match the design file. An '
                              'OpenSCAD round waits for a build still running; a Fusion run that says the design '
                              'is already running needs a minute more.'}
        f = write_note(self.project, note)
        print('note saved: %s' % f, flush=True)
        return f

    # ---- the render thread

    def start(self):
        if self.thread is None or not self.thread.is_alive():
            self.thread = threading.Thread(target=self.loop, daemon=True, name='customizer')
            self.thread.start()

    def close(self):
        """The server is stopping: end any worker, so none is left running."""
        with self.cv:
            if self.closed:            # the idle timer and the shutdown both call it
                return
            self.closed = True
            self.cv.notify_all()
            proc = self.proc
            interrupted = self.rebuild_design if self.rebuilding else None
            self.rebuild_interrupted = bool(interrupted)
        if interrupted:
            # The rebuild's tool runs on to its end, but no note would come from this server: say so.
            try:
                self.rebuild_stopped_note(interrupted)
            except Exception as e:
                print('rebuild note not written: %s: %s' % (type(e).__name__, e), flush=True)
        with self.cv:
            shown = self.files is not None or self.tab_open
            closer = self.closer
        if proc:
            self.kill(proc)
        # Let a render or a rebuild that just ended finish writing its note before the server goes.
        if self.thread and self.thread is not threading.current_thread():
            self.thread.join(5)
        rb = getattr(self, 'rebuild_thread', None)
        if not interrupted and rb and rb is not threading.current_thread() and rb.is_alive():
            rb.join(5)
        # A tab close already under way is left to finish: killing it would take its request back
        # and leave the tab open.
        if closer and closer.poll() is None:
            return
        # A Fusion preview tab left open would sit unsaved in Fusion after the viewer is gone.
        if shown or proc:
            try:
                view = self.view_reader()
            except Exception:
                view = None
            d = find(self.project, view)
            if d.get('kind') == 'fusion':
                self.close_fusion_tab(d)

    def loop(self):
        while True:
            with self.cv:
                while self.asked == self.handled and not self.closed:
                    due = self.note_due
                    if due and time.time() >= due[0]:
                        break
                    self.cv.wait(max(0.05, due[0] - time.time()) if due else None)
                if self.closed:
                    return
                if self.asked == self.handled:
                    due, self.note_due = self.note_due, None
                    values = None
                else:
                    due = None
                    n, values, allow = self.asked, dict(self.want), set(self.allow)
            if due:
                try:
                    d = self.design()
                    if 'why' not in d:
                        self.values_note(d, due[1])
                except Exception as e:     # a lost note, but the thread lives on
                    print('customizer note not written: %s: %s' % (type(e).__name__, e), flush=True)
                continue
            try:
                self.handle(n, values, allow)
            except Exception as e:     # never let the thread die: the panel would wait forever
                with self.cv:
                    self.last = {'ok': False, 'short': 'Preview crashed', 'error': 'the Customizer failed: %s: %s' % (type(e).__name__, e)}
                    self.state, self.started = 'idle', None
                    self.handled = max(self.handled, n)
                    self.seq += 1

    def newer(self, n):
        return self.asked != n or self.closed or self.cancel >= n

    def handle(self, n, values, allow=frozenset()):
        """Builds request n. allow: the names said yes to with it, copied under the lock with its values."""
        d = self.design()
        if 'why' in d:
            with self.cv:
                self.last = {'ok': False, 'short': d.get('short'), 'error': d['why']}
                self.handled, self.seq = n, self.seq + 1
            return
        # Every name the design has now, and no other: a parameter renamed or removed since the
        # person set it is dropped, a new one gets its built value.
        values = self.current_from(values, d['baseline'])
        try:
            values = {**values, **check(d['params'], values, d['baseline'], d['defaults'], allow)}
        except BadValues as e:
            # A range or a list of choices changed under a value the person set.
            with self.cv:
                self.last = {'ok': False, 'short': 'Design changed', 'you': True, 'error': 'the design changed: %s. Change it to try again.' % e}
                self.state, self.started, self.handled = 'idle', None, n
                self.seq += 1
            return
        with self.cv:
            values = self.posed(d, values)
            if self.asked == n:          # forget names the design no longer has
                self.want = {k: v for k, v in values.items() if v != d['baseline'][k]}
        if unposed(d, values) == unposed(d, d['baseline']):
            # All back to the built values, but for drivers the page poses: the saved parts again, no
            # render (D7); the page poses those drivers.
            with self.cv:
                values = self.posed(d, values)
                had = self.files is not None or self.tab_open
                self.files = self.shown = None
                self.table = {}
                self.last = None
                self.handled, self.seq = n, self.seq + 1
                self.note_due = self.note_after(d, values)
            if had and d['kind'] == 'fusion':
                self.close_fusion_tab(d)
            return
        # Wait for the agent's own round to end: the two would fight over the design. An OpenSCAD
        # design with a snapshot never waits (D6).
        while True:
            why = self.preview_wait(d)
            with self.cv:
                if self.newer(n):
                    return self.give_up(n)
                if not why:
                    break
                if self.state != 'busy' or self.busy_why != why:
                    self.state, self.busy_why = 'busy', why
                    self.started = self.started or time.time()
                    self.seq += 1
                self.cv.wait(BUSY_EVERY)
        # Built without the drivers the page poses: their STLs are drawn at the zero pose anyway.
        try:
            out = self.folder()
            cmd = [self.python, str(self.workers[d['kind']]), str(d['target']), str(out),
                   '--values', json.dumps(unposed(d, values))]
            if d.get('source'):
                # The snapshot, copied into the preview's folder: a round that moves it meanwhile can't
                # change what the worker reads (D4).
                copy = out / 'shown.scad'
                copy.write_bytes(d['source']['text'].encode('utf-8'))
                cmd += ['--from', str(copy)]
        except OSError as e:
            with self.cv:
                self.last = {'ok': False, 'short': 'Preview failed', 'error': str(e)}
                self.state, self.started, self.handled = 'idle', None, n
                self.seq += 1
            return
        with self.cv:
            closer, self.closer = self.closer, None
        if closer and closer.poll() is None:
            self.kill(closer)              # a tab close still waiting would close this new preview
        with self.cv:
            # Closed, cancelled or changed while the folder was made: checked under the same lock as
            # the start, so a Cancel can't land between the two.
            gone = self.newer(n)
            if gone:
                self.give_up(n)
            else:
                self.start_worker(n, d, cmd, out)
            proc = self.proc
        if gone:
            shutil.rmtree(out, ignore_errors=True)
            return
        if proc is None:               # it didn't start; start_worker said why
            return
        self.watch(n, d, values, out, proc)

    def start_worker(self, n, d, cmd, out):
        # Under the lock: the worker for values n.
        self.state, self.busy_why, self.started = 'rendering', '', time.time()
        self.out = out
        self.seq += 1
        try:
            self.proc = subprocess.Popen(cmd, cwd=str(self.project), stdin=subprocess.DEVNULL,
                                         stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                         start_new_session=True)
        except OSError as e:
            self.proc, self.out = None, None
            self.last = {'ok': False, 'short': "Renderer didn't start", 'error': "couldn't start the worker: %s" % e}
            self.state, self.started, self.handled = 'idle', None, n
            self.seq += 1
            return
        if d['kind'] == 'fusion':
            self.tab_open = True

    def watch(self, n, d, values, out, proc):
        # Waits for the worker, stops it for newer values or a Cancel, and takes its result.
        give_up = time.time() + (FUSION_GIVE_UP if d['kind'] == 'fusion' else 10 ** 9)
        err = []
        reader = threading.Thread(target=lambda: err.append(proc.stderr.read()), daemon=True)
        reader.start()
        stopped = None
        while proc.poll() is None:
            with self.cv:
                if self.newer(n):
                    stopped = 'newer' if self.asked != n else 'cancelled'
                    self.state = 'stopping'
                    # Fusion can't stop a build halfway: one it started finishes first (D11).
                    patient = d['kind'] == 'fusion' and not self.closed
                    self.busy_why = 'finishing the last Fusion build first' if patient else ''
                    self.seq += 1
                elif time.time() > give_up:
                    # Fusion may still build it: the worker lets go of run.lock only once Fusion is
                    # done, so it is left to end on its own (the next preview waits for it).
                    stopped, patient = 'slow', True
                else:
                    self.cv.wait(0.1)
                    continue
            self.kill(proc, max(KILL_AFTER, give_up - time.time()) if patient else KILL_AFTER, hard=not patient)
            break
        reader.join(1)
        if not reader.is_alive():
            proc.stderr.close()
        trash = []                     # folders to delete once the lock is let go
        try:
            with self.cv:
                error = self.finish(n, d, values, out, proc, stopped, err, trash)
        finally:
            for f in trash:
                shutil.rmtree(f, ignore_errors=True)
        if error and error not in self.errors_noted:
            self.errors_noted.add(error)
            self.error_note(d, values, error)

    def stage(self, d):
        # Where a Fusion render is, from its worker's OUTDIR/stage and the build's log (fusion_preview.py):
        # {"step": "queued" or "building", "for": seconds in it, "now": the log's last line}. None for
        # OpenSCAD, or before the worker has queued the request.
        if d.get('kind') != 'fusion' or self.out is None:
            return None
        try:
            what, since = (self.out / 'stage').read_text().split()
            since = float(since)
        except (OSError, ValueError):
            return None
        now = ''
        try:
            with open(self.out / (d['target'].name + '.log'), 'rb') as f:
                f.seek(max(0, f.seek(0, 2) - 4000))
                lines = [l.strip() for l in f.read().decode('utf-8', 'replace').splitlines() if l.strip()]
            if lines:
                now = re.sub(r'^\d\d:\d\d:\d\d\s+', '', lines[-1])[:120]
        except OSError:
            pass
        return {'step': what, 'for': round(max(0.0, time.time() - since), 1), 'now': now}

    def finish(self, n, d, values, out, proc, stopped, err, trash):
        # Under the lock: the worker ended; what the panel and the scene show now. Returns an error to note.
        self.proc = None
        self.out = None
        self.busy_why = ''
        if stopped == 'newer' or self.closed:
            self.state, self.started = 'idle', None
            self.seq += 1
            trash.append(out)
            return None                # the loop takes the newer values next
        if stopped == 'cancelled':
            self.last = {'ok': False, 'cancelled': True,
                         'error': 'stopped; the model on screen is from the last values that rendered'}
            self.state, self.started, self.handled = 'idle', None, n
            self.seq += 1
            trash.append(out)
            return None
        if stopped == 'slow':
            r = {'ok': False, 'short': 'Fusion took too long', 'error': 'Fusion hasn\'t finished after %d minutes. The viewer stopped waiting; '
                 'Fusion may still be working on it.' % (FUSION_GIVE_UP // 60)}
        else:
            r = self.result(out, proc.returncode, b''.join(x or b'' for x in err))
        seconds = round(time.time() - self.started, 1)
        self.state, self.started, self.handled = 'idle', None, n
        if r.get('ok'):
            files = self.check_files(r.get('files'), out)
            if files is None:
                r = {'ok': False, 'short': 'Preview failed', 'error': 'the worker named files outside its folder'}
        if r.get('ok') and self.table_check and any(k in r for k in TABLE_KEYS):
            try:
                self.table_check({'parts': [{'name': f['part']} for f in files],
                                  **{k: r[k] for k in TABLE_KEYS if k in r}}, 'the preview')
            except Exception as e:
                r = {'ok': False, 'short': 'Joint table problem', 'error': str(e)}
        if r.get('ok'):
            values = self.posed(d, values)
            self.files, self.shown = files, dict(values)
            self.table = {k: r[k] for k in TABLE_KEYS if k in r}
            self.last = {'ok': True, 'seconds': r.get('seconds', seconds)}
            slow = [str(x) for x in r.get('slow') or []][:10]
            if slow:
                self.last['slow'] = slow
            self.note_due = (time.time() + NOTE_AFTER, dict(values)) if self.dirty and values != self.noted else None
            trash.extend(self.old_folders(out))
        else:
            self.last = {'ok': False, 'short': r.get('short'), 'you': bool(r.get('you')), 'error': str(r.get('error') or 'the render failed'), 'seconds': seconds}
            if r.get('busy'):
                self.last['busy'] = True
            trash.append(out)
        self.seq += 1
        self.cv.notify_all()
        return None if r.get('ok') or r.get('busy') else self.last['error']

    def give_up(self, n):
        # Called under the lock: a newer change or a cancel came while waiting for the agent's round.
        if self.cancel >= n:
            self.last = {'ok': False, 'cancelled': True, 'error': 'stopped before it started'}
            self.handled = n
        self.state, self.busy_why, self.started = 'idle', '', None
        self.seq += 1

    def preview_wait(self, d):
        """Why a preview must wait now, or ''. An OpenSCAD design with a snapshot never waits (D6): its
        preview renders the snapshot, not the file a round is building. Else the agent's own build
        (agent_running), and the viewer's own rebuild after a Save, which says so in its own words."""
        if d.get('source'):
            return ''
        with self.cv:
            if self.rebuilding:
                return WAIT_REBUILD
        return self.agent_running(d)

    def agent_running(self, d):
        """WAIT_AGENT while the agent's own build runs, else '': the Save dialog warns of it."""
        return self.agent_hold(d)[0]

    def agent_hold(self, d):
        """(WAIT_AGENT, when it started, in epoch seconds) while the agent's own build runs, else ('', None).
        OpenSCAD: the agent's round writes out/running. Fusion: the agent's run holds run.lock, or waits
        for it (run.waiting). The viewer's own rebuild (rebuild_pid) isn't the agent's."""
        own = self.rebuild_pid
        if d['kind'] == 'openscad':
            f = d['target'].parent / 'out' / 'running'
            try:
                pid = int(read_plain(f, 100).split()[0])   # a project could ship a FIFO there
                since = os.stat(f).st_mtime
            except (OSError, ValueError, IndexError):
                return '', None
            return (WAIT_AGENT, since) if alive(pid) and pid != own else ('', None)
        # Fusion: the worker waits for run.lock itself; this only tells the panel why it waits.
        d_run = fusion_scripts() / d['target'].name
        for f in ('run.lock', 'run.waiting'):        # building now, or about to
            try:
                text = (d_run / f).read_text().split()
                pid, rid = int(text[0]), (text[1] if len(text) > 1 else '')
                since = os.stat(d_run / f).st_mtime
            except (OSError, ValueError, IndexError):
                continue
            if alive(pid) and not rid.startswith(PREVIEW_ID) and pid != own:
                return WAIT_AGENT, since
        return '', None

    def result(self, out, code, err):
        try:
            r = json.loads((out / 'result.json').read_text(encoding='utf-8'))
            if isinstance(r, dict):
                return r
        except (OSError, ValueError):
            pass
        lines = err.decode('utf-8', 'replace').strip().splitlines()
        return {'ok': False, 'short': 'Preview crashed', 'error': 'the worker stopped (exit %s) without a result%s'
                % (code, ': ' + lines[-1] if lines else '')}

    def check_files(self, files, out):
        if not isinstance(files, list) or not files:
            return None
        good = []
        for f in files:
            if not isinstance(f, dict) or not isinstance(f.get('stl'), str):
                return None
            p = inside(self.project, f['stl'])
            if p is None or not p.is_relative_to(out.resolve()) or not p.is_file():
                return None
            good.append({'stl': str(p), 'part': str(f.get('part') or p.stem),
                         'color': f.get('color') if isinstance(f.get('color'), str) else None})
        return good

    def kill(self, proc, patience=KILL_AFTER, hard=True):
        """SIGTERM, then SIGKILL after `patience` s, to the worker and anything it started in its group.
        hard=False: no SIGKILL; a worker still going after `patience` s is left to end on its own. A
        Fusion worker whose build Fusion took must not die before it: it holds the design's run.lock."""
        for sig in (signal.SIGTERM, getattr(signal, 'SIGKILL', signal.SIGTERM)):
            try:
                if hasattr(os, 'killpg'):
                    os.killpg(proc.pid, sig)
                elif sig == signal.SIGTERM:
                    proc.terminate()
                else:
                    proc.kill()
            except (ProcessLookupError, PermissionError, OSError):
                try:
                    proc.send_signal(sig)
                except (ProcessLookupError, OSError):
                    return
            try:
                proc.wait(patience if sig == signal.SIGTERM else KILL_AFTER)
                return
            except subprocess.TimeoutExpired:
                if not hard:
                    threading.Thread(target=proc.wait, daemon=True).start()     # reaped when it ends
                    return

    def close_fusion_tab(self, d):
        """Values back to the built ones: the preview tab in Fusion closes (D12). Best effort."""
        try:
            p = subprocess.Popen([self.python, str(self.workers['fusion']), str(d['target']), '--close'],
                                 cwd=str(self.project), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            return
        def reap():
            ok = p.wait() == 0
            with self.cv:
                if ok and self.proc is None and self.closer in (p, None):
                    self.tab_open = False
        threading.Thread(target=reap, daemon=True).start()
        with self.cv:
            if self.closed:
                return                 # the server is going: this one is left to finish on its own
            old, self.closer = self.closer, p
        if old and old.poll() is None:
            self.kill(old)

    # ---- preview folders

    def preview_top(self):
        """out/preview, or OSError when out/ or out/preview is a link. A project from elsewhere
        could aim one at another folder, where the old previews would then be deleted."""
        top = self.project / 'out' / 'preview'
        for f in (top.parent, top):
            if f.is_symlink():
                raise OSError("%s is a link, so the Customizer doesn't put previews there. Delete the "
                              "link and try again" % f)
        return top

    def first_folder(self):
        try:
            top = self.preview_top()
        except OSError:
            return 0
        ns = [int(p.name) for p in top.glob('*') if p.name.isdigit()] if top.is_dir() else []
        return max(ns, default=0)

    def folder(self):
        self.n += 1
        f = self.preview_top() / str(self.n)
        shutil.rmtree(f, ignore_errors=True)
        f.mkdir(parents=True)
        return f

    def old_folders(self, keep):
        """The preview folders past the newest KEEP (`keep` among them), to delete."""
        try:
            top = self.preview_top()
        except OSError:
            return []
        old = sorted((p for p in top.glob('*') if p.name.isdigit() and p != keep), key=lambda p: int(p.name))
        return old[:max(0, len(old) - (KEEP - 1))]

    # ---- the scene

    def swap(self, data):
        """view.json's tree with the preview files in place of the saved parts (D7): each part whose
        file has the name of a preview file gets that file; a part with none is dropped; a preview
        file no part names is added at the end. Called by scene(); changes data in place."""
        with self.cv:
            files = list(self.files) if self.files is not None else None
            shown = dict(self.shown) if files is not None else None
            table = dict(self.table)
        if files is None:
            return data
        # The preview's own joint table: a size can move a pivot (rule SCAD-34). Which drivers need a
        # rebuild only the agent's round finds, so that stays view.json's.
        if table.get('drivers'):
            old = data.get('drivers') if isinstance(data.get('drivers'), dict) else {}
            table['drivers'] = {k: {**x, 'rebuild': bool(isinstance(old.get(k), dict) and old[k].get('rebuild'))}
                                if isinstance(x, dict) else x for k, x in table['drivers'].items()}
        data.update(table)
        # The page sends these back with a picture note: the values of the scene it shows, which a
        # locked view keeps while newer previews come in (D18).
        data['customizer_values'] = shown
        by = {Path(f['stl']).name: f for f in files}
        used = set()

        def walk(parts):
            kept = []
            for p in parts:
                if 'children' in p:
                    p['children'] = walk(p['children'])
                    if p['children']:
                        kept.append(p)
                    continue
                name = Path(p.get('stl') or p.get('step') or '').name
                f = by.get(name) or by.get(Path(name).stem + '.stl')
                if f is None:
                    continue
                used.add(Path(f['stl']).name)
                p.pop('step', None)
                kept.append(self.point(p, f))
            return kept

        data['parts'] = walk(data.get('parts') or [])
        for name, f in by.items():
            if name not in used:
                data['parts'].append(self.point({'name': f['part'] + (' (%s)' % f['color'] if f['color'] else '')}, f))
        data['preview'] = True
        return data

    def point(self, part, f):
        # The part now shows the preview file: its path, and a version and size from that file, so
        # the page loads it again (parts.js reloads a part whose "v" changes).
        part['stl'] = Path(f['stl']).relative_to(self.project).as_posix()
        part['preview'] = True
        try:
            st = os.stat(f['stl'])
            part['v'], part['size'] = '%d-%d' % (st.st_mtime_ns, st.st_size), st.st_size
        except OSError:
            part.pop('v', None)
            part.pop('size', None)
        return part

    # ---- notes

    def changed(self, d, values):
        # Changed from the design file's values (D6).
        return {k: v for k, v in values.items() if d['defaults'].get(k) != v}

    def values_note(self, d, values, asked=False):
        changed = self.changed(d, values)
        by = {p['name']: p for p in d['params']}
        # Values the person chose to try outside the design's limits: the agent may widen them.
        out = {k: outside(by[k], v) for k, v in changed.items() if k in by and outside(by[k], v)}
        note = {'kind': 'customizer', 'design': d['design'], 'engine': d['kind'],
                'values': changed, 'all_values': values, 'outside': out,
                'rendered': self.shown_values() == values,
                'asked': asked,
                'text': ('The person asked to tell you these values. ' if asked else
                         'The person set these values in the viewer\'s Customizer and left them for %d s. '
                         % NOTE_AFTER) +
                ("All values are back to the design file's." if not changed else
                 "Changed from the design file's values: %s." % ', '.join('%s = %s' % (k, json.dumps(v)) for k, v in changed.items())) +
                ('' if not out else " Outside the design's limits, by the person's choice: %s." %
                 ', '.join('%s (the design wants %s)' % (k, w) for k, w in out.items())),
                'what_to_do': 'See the cad-apprentice-viewer skill: take these notes quietly until the '
                              'person speaks. Saving is theirs: the panel has a Save button.'}
        try:
            f = write_note(self.project, note)
        except OSError as e:
            print('customizer note not written: %s' % e, flush=True)
            return None
        with self.cv:
            self.noted = dict(values)
            self.dirty = False
        print('note saved: %s' % f, flush=True)
        return f

    def fix_note(self, d, short, detail, values=None):
        note = {'kind': 'customizer', 'design': d.get('design'), 'engine': d.get('kind'), 'asked': True,
                'fix': short, 'error': detail, **({'all_values': values} if values else {}),
                'text': "The person asked you to fix what stops the viewer's Customizer: %s. %s%s" % (
                    short, detail[:1].upper() + detail[1:], '' if detail.endswith('.') else '.'),
                'what_to_do': 'Fix it (the error says how), check that a preview renders, and tell the person '
                              'to change a value in the Customizer again.'}
        try:
            f = write_note(self.project, note)
        except OSError as e:
            raise BadValues('the note could not be written: %s' % e)
        print('note saved: %s' % f, flush=True)
        return f

    def error_note(self, d, values, error):
        note = {'kind': 'customizer', 'design': d['design'], 'engine': d['kind'], 'error': error,
                'values': self.changed(d, values), 'all_values': values,
                'text': 'A preview in the viewer\'s Customizer failed with these values: %s' % error,
                'what_to_do': 'Look at whether the design should handle these values (a range too wide, a '
                              'missing check) and tell the person what you found; change nothing unasked.'}
        try:
            f = write_note(self.project, note)
        except OSError as e:
            print('customizer note not written: %s' % e, flush=True)
            return
        print('note saved: %s' % f, flush=True)
