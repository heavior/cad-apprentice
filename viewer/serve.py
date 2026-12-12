#!/usr/bin/env python3
"""The viewer's server: shows a project's parts in the browser and saves the person's notes.

    python3 serve.py PROJECT_DIR [--port 8770]
    python3 serve.py PROJECT_DIR --launch-json FOLDER [--attach URL]
    python3 serve.py PROJECT_DIR --watch [--wait 10]
    python3 serve.py PROJECT_DIR --next-note [--wait 60]
    python3 serve.py [FOLDER] --unread
    python3 serve.py [FOLDER] --remember-in FILE
    python3 serve.py --add-3d-mouse

Serves the viewer page, the parts list (PROJECT_DIR/view.json, or the STL and STEP files in
PROJECT_DIR/stl/), the model files, and whether a 3D mouse is plugged in (/mouse.json), so the page says nothing about
3D mice to someone who has none. Saves each picture the person takes into PROJECT_DIR/notes/ as a PNG, an SVG of
the marks and a JSON, and prints the JSON's path. Keeps which messages the page has opened by
itself in notes/.told.json (/told.json, POST /told), so each opens once per project, not on every visit.

The Customizer (customize.py): /customize.json lists the design's parameters and the state of the
preview; POST /customize sends the person's values, /customize/cancel stops a render, /customize/tell
writes the values note now, /customize/save writes values into the design file (with {"check": true},
what it would write: 409 when the file moved since). While the values differ from the built ones, /scene.json lists the
preview's files (PROJECT_DIR/out/preview/<n>/) in place of the saved parts.

--watch starts no server: it is how the agent hears from the viewer. It prints one line for each note
it hasn't had yet, as the note comes ("note notes/NAME.json (KIND): SUMMARY", KIND being picture,
customizer or rebuild), and runs while a viewer server for PROJECT_DIR runs: each server writes
notes/.server-<pid> with its port, and --watch asks it /alive every few seconds. When the last one
stops it prints "stopped: no viewer server runs for this project" and exits with 0; with none up,
it waits --wait minutes (default 10) for one, then exits with 1. An agent runs it under a tool that turns each output line
into a message (Claude Code's Monitor). An agent that is only woken by a finished shell uses
--next-note instead.

--next-note starts no server: it waits for notes the agent hasn't had yet, prints their paths and
exits, so an agent that runs it in the background is woken by each new note. The first time, the
notes already there count as had. It exits with 1 if none comes within --wait minutes.

--unread starts no server: it prints a line for each note the agent hasn't had, hands them out and
exits at once, for an agent that can't keep --watch running. Given a folder that isn't a project
(or none: the current folder), it lists the projects in it where a viewer has run (they have
notes/.had), up to 4 folders down, each with how many notes wait and the command that hands them out.
With one project it hands that project's notes out under a `project PATH:` line; with several it
hands none out.

--remember-in FILE writes a short block into FILE (the project's AGENTS.md, GEMINI.md or the like,
which the agent reads each turn) that tells the agent to run --unread at the start of each turn, so
the habit outlives a long chat. It replaces the block if FILE has one, and keeps the rest of FILE.

--launch-json declares the viewer for an agent app's own browser panel that starts servers from
FOLDER/.claude/launch.json (the Claude desktop app's preview pane): it adds or replaces an entry
named "cad-apprentice viewer" that runs this server for PROJECT_DIR, and keeps the other entries.
With --attach URL the entry only points at a server already running at URL.

--add-3d-mouse installs 3Dconnexion's library for the 3D mouse, which can't ship with the kit: it
downloads the pinned version from npm, checks it against npm's checksum and unpacks it into this
computer's folder for it (--lib-folder). Run it only on the person's yes: it comes under
3Dconnexion's license. When a 3D mouse is plugged in and the library is missing, the server says so
when it starts, once per project, for the agent to ask.

Listens on 127.0.0.1 only. Reads only .stl, .step and .stp files from the project. Writes into
notes/, and the Customizer's previews into out/preview/; the saved parts are never written. The
design file (and, for OpenSCAD, view.json's "customize.built_with") is written only by the
Customizer's Save, on the person's yes in its dialog (save_values.py).
Stops after an hour with no request (--idle). Python's standard library only.
"""
import argparse
import base64
import contextlib
import binascii
import hashlib
import io
import json
import math
import shlex
import os
import platform
import plistlib
import posixpath
import re
import shutil
import signal
import stat
import subprocess
import sys
import tarfile
import urllib.error
import urllib.request
import threading
import time
try:
    import fcntl                      # locks notes/.had
except ImportError:
    fcntl = None
try:
    import msvcrt                     # locks notes/.had on Windows, where fcntl is missing
except ImportError:
    msvcrt = None
from datetime import datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import customize                      # noqa: E402  (beside this file)
import save_values                    # noqa: E402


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


# 3Dconnexion's library: there first, then viewer/vendor/ for someone working on the viewer.
LIBS = (data_folder() / 'vendor', HERE / 'vendor')
LIB_FILE = '3dconnexionjs/build/3dconnexion.module.min.js'
# The version --add-3d-mouse installs, and the checksum npm published for it ("integrity").
LIB_VERSION = '0.8.1'
LIB_URL = 'https://registry.npmjs.org/@3dconnexion/3dconnexionjs/-/3dconnexionjs-%s.tgz' % LIB_VERSION
LIB_SHA512 = 'cQ3eCbIH9u1V9sFA+y+2ZmQzYddMC5oSOUKkWqETqfFFbFXtsesazTZ92tkWxJVndhMTumkGvMW7IyWJ1op59g=='
MAX_NOTE = 40 * 1024 * 1024          # one note, PNG included
MAX_TOLD = 4096                      # one POST /told
MAX_VALUES = 64 * 1024               # one POST /customize
PNG_START = 'data:image/png;base64,'
BIG_STL = 50 * 1024 * 1024           # in the stl/ fallback, a file this big starts hidden
MODELS = {'.stl': ('stl', 'model/stl'), '.step': ('step', 'model/step'), '.stp': ('step', 'model/step')}
PAGE = {'/': 'index.html', '/index.html': 'index.html', **{'/' + n: n for n in (
    'app.js', 'view3d.js', 'parts.js', 'cube.js', 'annotate.js', 'spacemouse.js', 'step-worker.js', 'customize.js',
    'keys.js', 'words.js', 'measure.js', 'measure-core.js',
    'three/three.module.min.js', 'three/addons/loaders/STLLoader.js',
    'occt/occt-import-js.js', 'occt/occt-import-js.wasm')}}


# A 3D mouse: 3Dconnexion's own vendor ID, or a name from the years they sold under Logitech's (046d).
MOUSE_VENDOR = 0x256f
MOUSE_NAME = re.compile(r'3dconnexion|space ?(mouse|navigator|pilot|explorer|ball|traveller|traveler)', re.I)
_mouse = {'at': -10.0, 'found': None}


def is_mouse(vendor, name):
    """The driver adds devices of its own ("3Dconnexion Virtual Mouse") even with no 3D mouse in,
    and 3Dconnexion's CadMouse is a plain 2D mouse under the same vendor ID."""
    low = name.lower()
    return 'virtual' not in low and 'cadmouse' not in low and (vendor == MOUSE_VENDOR or bool(MOUSE_NAME.search(name)))


def find_mouse():
    """True when a 3D mouse (or its wireless receiver) is plugged in, False when none is, None when
    this computer can't tell (Windows, or the look failed)."""
    try:
        if platform.system() == 'Darwin':
            out = subprocess.run(['ioreg', '-r', '-c', 'IOHIDDevice', '-a'], capture_output=True, timeout=5).stdout
            # Only real ones have a Transport (USB, Bluetooth); the driver's own devices have none.
            return any(d.get('Transport') and is_mouse(d.get('VendorID'), str(d.get('Product', '')))
                       for d in (plistlib.loads(out) if out.strip() else []))
        if platform.system() == 'Linux':
            text = Path('/proc/bus/input/devices').read_text()
            return any(is_mouse(int(m.group(1), 16), m.group(2))
                       for m in re.finditer(r'Vendor=([0-9a-f]{4}).*\nN: Name="([^"]*)"', text))
    except (OSError, ValueError, subprocess.SubprocessError, plistlib.InvalidFileException):
        pass
    return None


def lib_installed():
    return any((lib / LIB_FILE).is_file() for lib in LIBS)


def download(url):
    try:
        with urllib.request.urlopen(url, timeout=60) as r:
            return r.read()
    except OSError as e:
        # python.org's Python on macOS may have no certificates until its "Install Certificates"
        # runs; curl uses the system's. The checksum checks the file either way.
        if shutil.which('curl') is None:
            raise
        out = subprocess.run(['curl', '-fsSL', '--max-time', '120', url], capture_output=True)
        if out.returncode:
            raise OSError('could not download %s: %s' % (url, e)) from None
        return out.stdout


def add_mouse_lib(folder=None, fetch=download):
    """Installs 3Dconnexion's library into folder (this computer's, LIBS[0], by default) and
    returns where it went. Nothing is installed unless the download matches LIB_SHA512."""
    dest = Path(folder or LIBS[0]) / '3dconnexionjs'
    data = fetch(LIB_URL)
    if base64.b64encode(hashlib.sha512(data).digest()).decode() != LIB_SHA512:
        raise BadInput("the download doesn't match npm's checksum for 3DconnexionJS %s; nothing installed" % LIB_VERSION)
    part = dest.with_name('3dconnexionjs.part')
    shutil.rmtree(part, ignore_errors=True)
    with tarfile.open(fileobj=io.BytesIO(data), mode='r:gz') as tar:
        for m in tar.getmembers():            # only plain files under package/, never ../ or links
            parts = m.name.split('/')
            if not m.isfile() or parts[0] != 'package' or len(parts) < 2 or any(p in ('', '.', '..') for p in parts[1:]):
                continue
            out = part.joinpath(*parts[1:])
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(tar.extractfile(m).read())
    if not (part / LIB_FILE.split('/', 1)[1]).is_file():
        shutil.rmtree(part, ignore_errors=True)
        raise BadInput('the package has no %s; nothing installed' % LIB_FILE)
    shutil.rmtree(dest, ignore_errors=True)
    part.rename(dest)
    return dest


def mouse_hint(project):
    """The line the server prints when it starts if a 3D mouse is plugged in but the library is
    missing: once per project (notes/.told.json), so the agent asks the person once."""
    if lib_installed() or mouse_found() is not True or read_told(project).get('agent-3dmouse-library'):
        return None
    try:
        add_told(project, b'{"agent-3dmouse-library": "yes"}')
    except (BadInput, OSError):
        pass             # a full or unwritable .told.json: the hint shows again next time, the server still starts
    return ("3D mouse: one is plugged in, but the viewer can't use it without 3Dconnexion's library. "
            "Ask the person whether to install it; on their yes, run: python3 %s --add-3d-mouse" % Path(__file__).resolve())


def mouse_found():
    """find_mouse(), asked at most once every 2 s: the page asks every 5 s, and from each tab."""
    if time.monotonic() - _mouse['at'] > 2:
        _mouse.update(at=time.monotonic(), found=find_mouse())
    return _mouse['found']


class BadInput(Exception):
    """view.json or a note can't be used; the message says why, for the person and the agent."""


def scene(project):
    """The parts tree. Each part with a file gets "v", which changes when its file changes."""
    view = project / 'view.json'
    if view.exists():
        try:
            data = json.loads(view.read_text(encoding='utf-8'))
        except ValueError as e:
            raise BadInput('view.json is not valid JSON: %s' % e)
        if not isinstance(data, dict) or not isinstance(data.get('parts'), list) or not data['parts']:
            raise BadInput('view.json needs a "parts" list with at least one part')
        if not isinstance(data.get('title', ''), str):
            raise BadInput('view.json: "title" must be text')
        if not isinstance(data.get('params', {}), dict):
            raise BadInput('view.json: "params" must be an object, such as {"width": 40}')
        check_parts(data['parts'], project, 'parts')
    else:
        folder = project / 'stl'
        if not folder.is_dir():
            raise BadInput('%s has no view.json and no stl/ folder' % project)
        data = {'parts': folder_parts(folder, project, top=True)}
        if not data['parts']:
            raise BadInput('%s has no STL or STEP files' % folder)
    data.setdefault('title', project.name)
    style_parts(data['parts'], read_style(project))
    return data


# lighten is for the OpenSCAD runner (false keeps a dark print color as it prints); the page doesn't use it.
STYLE_KEYS = {'color': str, 'see_through': bool, 'hidden': bool, 'lighten': bool}


def read_style(project):
    """view-style.json: the agent's own view colors and starting states, by part path ("Case / Lid").
    No runner writes it, so it stays when view.json is made again."""
    f = project / 'view-style.json'
    if not f.exists():
        return {}
    try:
        style = json.loads(f.read_text(encoding='utf-8'))
    except ValueError as e:
        raise BadInput('view-style.json is not valid JSON: %s' % e)
    if not isinstance(style, dict):
        raise BadInput('view-style.json must be an object of part paths, such as {"Case / Lid": {"color": "#b9bec4"}}')
    for path, s in style.items():
        if not isinstance(s, dict):
            raise BadInput('view-style.json: "%s" must be an object, such as {"color": "#b9bec4"}' % path)
        for k, v in s.items():
            if k not in STYLE_KEYS:
                raise BadInput('view-style.json: "%s" has "%s"; it can have %s' % (path, k, ', '.join(STYLE_KEYS)))
            if not isinstance(v, STYLE_KEYS[k]):
                raise BadInput('view-style.json: "%s": "%s" must be %s' % (
                    path, k, 'a color, such as "#b9bec4"' if k == 'color' else 'true or false'))
    return style


def style_parts(parts, style, prefix='', color=None):
    """Lays view-style.json over the tree. A group's color goes to each part under it that has none
    in view-style.json; see_through and hidden pass down in the viewer."""
    for p in parts:
        path = '%s / %s' % (prefix, p['name']) if prefix else p['name']
        s = {k: v for k, v in style.get(path, {}).items() if k != 'lighten'}
        own = s.get('color', color)
        if 'children' in p:
            p.update({k: v for k, v in s.items() if k != 'color'})
            style_parts(p['children'], style, path, own)
        else:
            p.update(s)
            if own is not None:
                p['color'] = own


def stamp(part, f):
    """Adds the file's version and size to the part; a missing file, or a folder with a part's
    name, gets neither, so the page says the file is missing."""
    try:
        st = f.stat()
    except OSError:
        return part
    if not stat.S_ISREG(st.st_mode):
        return part
    part['v'] = '%d-%d' % (st.st_mtime_ns, st.st_size)
    part['size'] = st.st_size
    return part


def check_parts(parts, project, where):
    for i, p in enumerate(parts):
        at = '%s[%d]' % (where, i)
        if not isinstance(p, dict) or not isinstance(p.get('name'), str):
            raise BadInput('%s needs a "name"' % at)
        if sum(k in p for k in ('stl', 'step', 'children')) != 1:
            raise BadInput('%s ("%s") needs one of "stl", "step" or "children"' % (at, p['name']))
        for k in ('at', 'turn'):
            v = p.get(k)
            if v is not None and not (isinstance(v, list) and len(v) == 3 and all(
                    isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in v)):
                raise BadInput('%s ("%s"): "%s" must be three numbers, such as [0, 0, 5]' % (at, p['name'], k))
        if 'children' in p:
            if not isinstance(p['children'], list) or not p['children']:
                raise BadInput('%s ("%s"): "children" must be a list with at least one part' % (at, p['name']))
            check_parts(p['children'], project, at + '.children')
        else:
            kind = 'stl' if 'stl' in p else 'step'
            f = project_file(project, p[kind])
            if f is None or MODELS[f.suffix.lower()][0] != kind:
                raise BadInput('%s ("%s"): "%s" is not an .%s inside the project' % (
                    at, p['name'], p[kind], 'stl' if kind == 'stl' else 'step or .stp'))
            stamp(p, f)


def folder_parts(folder, project, top=False, seen=None):
    """stl/ as a parts tree, sorted by name. The files at the top are the model and start shown.
    A subfolder is often other sizes of the same parts, sitting in the same spot, so each one is a
    group that starts hidden; so does a file too big to load without asking."""
    seen = (seen or set()) | {folder.resolve()}   # a link back up would list the same files forever
    parts = []
    for f in sorted(folder.iterdir(), key=lambda f: f.name.lower()):
        if f.name.startswith('.'):
            continue
        if f.is_dir():
            real = f.resolve()
            if real in seen or not real.is_relative_to(project):
                continue
            children = folder_parts(f, project, seen=seen)
            if children:
                parts.append({'name': f.name, 'children': children, 'hidden': True})
        elif f.suffix.lower() in MODELS:
            if project_file(project, f.relative_to(project).as_posix()) is None:
                continue                     # a link to a file outside the project, never served
            part = stamp({'name': f.stem, MODELS[f.suffix.lower()][0]: f.relative_to(project).as_posix()}, f)
            if top and part.get('size', 0) > BIG_STL:
                part['hidden'] = True
            parts.append(part)
    return parts


def project_file(project, rel):
    """The .stl, .step or .stp file at rel inside the project, or None for anything else. The check
    is on the file the name leads to, so a link named .stl can't hand out another file."""
    if not isinstance(rel, str):
        return None
    try:
        f = (project / rel).resolve()
    except (ValueError, OSError):      # a null byte in the name, a link loop
        return None
    return f if f.suffix.lower() in MODELS and f.is_relative_to(project) else None


def save_note(project, body, shown=None):
    """Writes the note's PNG, SVG and JSON into notes/ and returns the JSON's path. shown: the
    Customizer's values of the model on screen, when it shows a preview (D18 of the plan)."""
    try:
        note = json.loads(body)
        png = base64.b64decode(note.pop('png')[len(PNG_START):], validate=True) \
            if note.get('png', '').startswith(PNG_START) else None
        svg = note.pop('svg', '')
    except (ValueError, binascii.Error, AttributeError, RecursionError) as e:   # RecursionError: nested too deep
        raise BadInput('the picture data was broken (%s). Try again.' % e)
    if not png or not png.startswith(b'\x89PNG'):
        raise BadInput('the picture was missing. Try again.')
    if not isinstance(svg, str) or not svg.lstrip().startswith('<svg'):
        raise BadInput('the marks were missing. Try again.')
    folder = project / 'notes'
    name = customize.claim(folder, datetime.now().strftime('%Y-%m-%d_%H%M%S'))  # never a shared name
    try:
        (folder / (name + '.png')).write_bytes(png)
        (folder / (name + '.svg')).write_text(svg, encoding='utf-8')
    except OSError:
        os.remove(folder / (name + '.claim'))
        raise
    note['picture'] = name + '.png'
    note['marks_svg'] = name + '.svg'
    # The page names the values of the scene it shows (the scene's own customizer_values): a view
    # locked by marks keeps its scene while newer previews come in. A page that names none (an older
    # one) gets the server's newest.
    if 'customizer_values' in note:
        shown = note.pop('customizer_values')
        if shown is not None and not isinstance(shown, dict):
            raise BadInput('the note was broken. Tell your agent.')
    if shown is not None:
        note['customizer_values'] = shown
        note['customizer_text'] = ('The model in this picture is a Customizer preview, built with '
                                   'customizer_values, not the saved parts.')
    # The JSON goes last, so whoever sees it (--next-note) sees it whole.
    return customize.finish_note(folder, name, note)


_told_lock = threading.Lock()


def read_told(project):
    """The messages the page has opened by itself in this project: {name: value}, both strings."""
    try:
        told = json.loads((project / 'notes' / '.told.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return told if isinstance(told, dict) else {}


def add_told(project, body):
    """Adds {name: value} pairs (short strings) to notes/.told.json and returns the whole of it."""
    try:
        new = json.loads(body)
    except ValueError:
        raise BadInput('not JSON')
    if not isinstance(new, dict) or not all(isinstance(k, str) and isinstance(v, str) and 0 < len(k) <= 64
                                            and len(v) <= 64 for k, v in new.items()):
        raise BadInput('expected {"name": "value"}, short strings')
    with _told_lock:
        told = read_told(project)
        told.update(new)
        if len(told) > 100:
            raise BadInput('too many')
        folder = project / 'notes'
        customize.make_notes(folder)  # with its empty .had, as claim() makes it
        part = folder / '.told.json.part'
        part.write_text(json.dumps(told, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
        os.replace(part, folder / '.told.json')
    return told


NOTE_NAME = re.compile(r'^(\d{4}-\d\d-\d\d_\d{6})(?:_(\d+))?$')


def note_files(folder):
    """The notes' JSONs in folder, oldest first; never .told.json or another hidden file."""
    def order(p):                        # 2026-12-09_101500_10 after _2, not before it
        m = NOTE_NAME.match(p.stem)
        return (m[1], int(m[2] or 1)) if m else (p.stem, 0)
    return sorted((p for p in folder.glob('*.json') if not p.name.startswith('.')), key=order)


def start_had(project):
    """Starts notes/.had, the list of notes handed out, with the notes already there, if it isn't
    there yet. The server calls it when it starts, so a note saved before the agent's first
    --next-note still counts as new. Made while a server runs (notes/ was deleted, say), it counts
    as had only the notes older than that server, so none it wrote since is lost."""
    folder = project / 'notes'
    folder.mkdir(exist_ok=True)
    had_file = folder / '.had'
    if had_file.exists():
        return had_file
    since = [f.stat().st_mtime for f in server_files(project) if server_pid_alive(f)]
    old = [f for f in note_files(folder) if not since or f.stat().st_mtime < min(since)]
    # Written whole beside it, then linked in: two starters never both seed it, and a watcher never
    # reads it half written.
    part = folder / ('.had.part-%d-%d' % (os.getpid(), threading.get_ident()))
    part.write_text(''.join(f.name + '\n' for f in old), encoding='utf-8')
    try:
        os.link(part, had_file)
    except FileExistsError:
        pass
    except OSError:                     # no hard links on this disk: create it only if still missing
        try:
            with open(had_file, 'x', encoding='utf-8') as f:
                f.write(part.read_text(encoding='utf-8'))
        except FileExistsError:
            pass
    finally:
        try:
            part.unlink()
        except OSError:
            pass
    return had_file


def server_pid_alive(f):
    try:
        return customize.alive(int(f.name.rsplit('-', 1)[1]))
    except (ValueError, IndexError):
        return False


@contextlib.contextmanager
def locked(f):
    """Holds an exclusive lock on the open file f, so two watchers never hand out the same note."""
    if fcntl:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield
        return                          # closing the file lets go
    if not msvcrt:
        yield
        return
    f.seek(0)
    while True:
        try:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            break
        except OSError:
            time.sleep(0.05)
    try:
        yield
    finally:
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def hand_out(had_file, show, many=None):
    """One look at notes/: calls show(path) for each note not handed out before, oldest first (or
    many(paths) once, for them all), then marks them handed out. If the process dies in between,
    the note comes again rather than never. Returns the new notes."""
    folder = had_file.parent
    try:
        f = open(had_file, 'r+', encoding='utf-8')
    except FileNotFoundError:          # the person deleted notes/ while the agent listened
        start_had(folder.parent)
        f = open(had_file, 'r+', encoding='utf-8')
    with f:
        with locked(f):
            f.seek(0)
            had = set(f.read().split())
            new = [p for p in note_files(folder) if p.name not in had]
            if new and many:
                many(new)
            for p in new if not many else ():
                show(p)
            if new:
                f.seek(0, os.SEEK_END)
                f.write(''.join(p.name + '\n' for p in new))
                f.flush()
    return new


def next_notes(project, wait_minutes, every=1.0, show=lambda path: None):
    """The notes in notes/ not handed out before, oldest first, waiting up to wait_minutes for
    one. Calls show(path) for each before marking it handed out. Returns [] if none came."""
    had_file = start_had(project)
    end = time.monotonic() + wait_minutes * 60
    while True:
        new = hand_out(had_file, show)
        if new:
            return new
        if time.monotonic() >= end:
            return []
        time.sleep(every)


SUMMARY_MAX = 200     # characters of a note's summary on its --watch line


def note_line(project, path):
    """A note as one line for --watch: "note notes/NAME.json (KIND): SUMMARY". The agent reads the
    JSON for the rest."""
    try:
        note = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        note = None
    if not isinstance(note, dict):
        kind, said = 'note', "can't be read; open the file"
    elif note.get('picture'):
        kind = 'picture'
        marks = [m for m in note.get('marks') or [] if isinstance(m, dict)]
        words = next((str(m.get('text')) for m in marks if m.get('type') == 'text' and m.get('text')), '')
        types = sorted({str(m.get('type')) for m in marks})
        said = ('%d mark%s (%s)' % (len(marks), '' if len(marks) == 1 else 's', ', '.join(types)) if marks
                else 'a picture with no marks') + (': "%s"' % words if words else '')
    else:
        kind = str(note.get('kind') or 'note')
        said = str(note.get('text') or note.get('what_to_do') or '')
    said = ' '.join(said.split())
    if len(said) > SUMMARY_MAX:
        said = said[:SUMMARY_MAX - 1] + '…'
    try:
        name = path.relative_to(project).as_posix()
    except ValueError:
        name = str(path)
    return 'note %s (%s): %s' % (name, kind, said)


def unread(project):
    """The notes not handed out yet, oldest first, without handing them out (for the rounds and
    the page's badge). None when no viewer ever ran here (there's no notes/.had)."""
    folder = project / 'notes'
    try:
        had = set((folder / '.had').read_text(encoding='utf-8').split())
    except OSError:
        return None
    return [p for p in note_files(folder) if p.name not in had]


def superseded(paths):
    """The Customizer's automatic values notes that a later one for the same design replaces: the
    person moved on from those values. Only the newest of each design's still matters."""
    newest, old = {}, set()
    for p in paths:
        try:
            n = json.loads(p.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if isinstance(n, dict) and n.get('kind') == 'customizer' and 'values' in n and not n.get('asked') \
                and not n.get('error'):
            d = str(n.get('design'))
            if d in newest:
                old.add(newest[d])
            newest[d] = p
    return old


def note_lines(project, paths):
    """The --watch lines of paths, with the superseded values notes folded into one line a design."""
    old = superseded(paths)
    lines, folded = [], {}
    for p in paths:
        if p in old:
            try:
                d = json.loads(p.read_text(encoding='utf-8')).get('design')
            except (OSError, ValueError, AttributeError):
                d = None
            folded.setdefault(str(d), []).append(p)
        else:
            lines.append(note_line(project, p))
    for d, ps in folded.items():
        lines.append('%d older values note%s for %s, superseded by a newer one (%s)' % (
            len(ps), '' if len(ps) == 1 else 's', d, ', '.join(p.name for p in ps)))
    return lines


def unread_prompt(project):
    """What the person pastes into an agent's chat: words they can read, not a command to run. The
    skill it names says how each agent reads the notes and keeps listening for more."""
    return ('Use the cad-apprentice skill: read my notes in the 3D viewer for the project in %s, '
            'and keep listening for new ones.' % Path(project).resolve())


def unread_command(project):
    """The command that hands the notes out, as the person pastes it into any agent's chat."""
    if os.name == 'nt':
        return 'python "%s" "%s" --unread' % (Path(__file__).resolve(), Path(project).resolve())
    return 'python3 %s %s --unread' % (shlex.quote(str(Path(__file__).resolve())), shlex.quote(str(Path(project).resolve())))


SKIP = {'node_modules', 'out', 'stl', 'notes', '__pycache__', 'venv'}


def viewer_projects(root, depth=4):
    """The projects in root where a viewer has run (they have notes/.had), root itself first, then
    the nearer ones: up to depth folders down, past hidden folders and the kit's own output ones."""
    found, level = [], [Path(root)]
    for _ in range(depth + 1):
        deeper = []
        for d in level:
            try:
                if (d / 'notes' / '.had').is_file():
                    found.append(d)      # a project's own subfolders are its, never another project
                    continue
                deeper += sorted(p for p in d.iterdir() if p.is_dir() and not p.is_symlink()
                                 and not p.name.startswith('.') and p.name not in SKIP)
            except OSError:
                continue
        level = deeper
    return found


def print_unread(project):
    """--unread for one project: its notes' lines, handed out, then whether a viewer still runs."""
    new = hand_out(start_had(project), None, many=lambda ps: print('\n'.join(note_lines(project, ps)), flush=True))
    if not new:
        print('no new note', flush=True)
    if not live_servers(project, timeout=1):
        print(STOPPED, flush=True)


REMEMBER = '<!-- cad-apprentice viewer notes -->'
REMEMBER_END = '<!-- /cad-apprentice viewer notes -->'


def remember_block(folder):
    return '\n'.join([
        REMEMBER,
        '## cad-apprentice viewer notes',
        '',
        'The person may leave notes for you in the cad-apprentice 3D viewer: pictures with marks, '
        'parameter values, rebuild results. At the start of each turn, before anything else, run:',
        '',
        '    ' + unread_command(folder),
        '',
        'and act on each note it prints. "no new note" means there is none. A line starting with '
        '"stopped:" means no viewer is open for that project; when the design work is done, '
        'take this block out.',
        REMEMBER_END])


def remember_in(file, folder):
    """Writes the --unread reminder into file (made if missing), in place of an old one; the rest of
    the file stays as it was: its line endings and its permissions too. Returns the file's path."""
    f = Path(file).expanduser().resolve()
    try:
        with open(f, encoding='utf-8', newline='') as fh:
            text = fh.read()
    except FileNotFoundError:
        text = ''
    except UnicodeDecodeError:
        raise OSError('%s is not UTF-8 text' % f)
    nl = '\r\n' if '\r\n' in text else '\n'
    block = remember_block(folder).replace('\n', nl)
    b = text.rfind(REMEMBER_END)             # the last block: an end quoted earlier in the file is the person's
    a = text.rfind(REMEMBER, 0, b) if b >= 0 else -1   # the start nearest the end: a lone start is the person's
    if a >= 0:
        text = text[:a] + block + text[b + len(REMEMBER_END):]
    else:
        text = text.rstrip('\r\n') + (nl * 2 if text.strip() else '') + block + nl
    f.parent.mkdir(parents=True, exist_ok=True)
    part = f.with_name(f.name + '.part')
    with open(part, 'w', encoding='utf-8', newline='') as fh:
        fh.write(text)
    if f.exists():
        shutil.copymode(f, part)
    os.replace(part, f)
    return f


def round_report(project):
    """For a round's last lines: the notes the agent hasn't had, listed but not handed out (the
    viewer runs rounds itself, and their log isn't the agent's). [] when there are none."""
    try:
        new = unread(Path(project))
        if not new:
            return []
        return (['viewer notes your agent hasn\'t had (%d):' % len(new)] +
                ['  ' + l for l in note_lines(Path(project), new)] +
                ['take them with: %s' % unread_command(project)])
    except Exception as e:  # noqa: BLE001 - never fails a round
        return ['viewer notes not checked: %s' % e]


def server_files(project):
    return sorted((project / 'notes').glob('.server-*'))


def project_key(project):
    """A short name for the project's folder, which /alive answers with."""
    return hashlib.sha1(str(Path(project).resolve()).encode()).hexdigest()[:12]


# /alive is asked of 127.0.0.1 directly: an http_proxy setting would send it to the proxy.
LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def live_servers(project, timeout=2.0):
    """The viewer servers running for project, as their notes/.server-<pid> files. A file is left
    behind, and deleted, when its process is gone, when its port refuses (a killed server whose pid
    came back as another program) or when another process answers there. A slow or odd answer from
    a running pid keeps the file: a server mustn't drop out of --watch over one bad check."""
    live = []
    for f in server_files(project):
        try:
            pid = int(f.name.rsplit('-', 1)[1])
            port = int(f.read_text(encoding='utf-8').split()[0])
        except (OSError, ValueError, IndexError):
            pid = port = None
        ok = False
        if pid and port and customize.alive(pid):
            try:
                with LOCAL.open('http://127.0.0.1:%d/alive' % port, timeout=timeout) as r:
                    ok = json.loads(r.read()).get('pid') == pid
            except ConnectionRefusedError:
                ok = False
            except urllib.error.HTTPError:
                ok = False             # some other server took the port: not a viewer
            except urllib.error.URLError as e:
                ok = not isinstance(e.reason, ConnectionRefusedError)
            except Exception:
                ok = True              # a timeout or a garbled answer: the pid runs, so count it
        if ok:
            live.append(f)
        else:
            try:
                f.unlink()
            except OSError:
                pass
    return live


STOPPED = 'stopped: no viewer server runs for this project'


def watch(project, wait_minutes, every=1.0, check_every=5.0, out=None):
    """--watch: prints a line for each note not handed out yet, as it comes, and never ends while a
    viewer server runs for project. Returns 0 when the last server stops, 1 when none started within
    wait_minutes."""
    out = out or (lambda line: print(line, flush=True))
    had_file = start_had(project)
    give_up = time.monotonic() + wait_minutes * 60
    seen = False
    missed = 0                               # a deleted notes/ takes the server's file with it for a moment
    next_check = 0.0
    while True:
        # Servers first, then notes: a server seen here counts even if it stops right after its note.
        now = time.monotonic()
        if now >= next_check:
            next_check = now + check_every
            if live_servers(project):
                seen, missed = True, 0
            elif seen and missed < 2:
                missed += 1
            elif seen or now >= give_up:
                hand_out(had_file, lambda p: out(note_line(project, p)))   # a note the last moments wrote
                out(STOPPED)
                return 0 if seen else 1
        hand_out(had_file, lambda p: out(note_line(project, p)))
        time.sleep(every)


def mark_server(project, port):
    """notes/.server-<pid>: this server runs, on port. --watch reads it."""
    f = project / 'notes' / ('.server-%d' % os.getpid())
    f.write_text('%d\n' % port, encoding='utf-8')
    return f


class Handler(SimpleHTTPRequestHandler):
    project = None      # set by make_server
    customizer = None   # set by make_server
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, '.js': 'text/javascript', '.wasm': 'application/wasm'}

    timeout = 30        # a request that stops sending mid-body gives up its thread, not hold it forever

    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(HERE), **kw)

    def ours(self):
        """Only pages on this server may use it: a site that renames itself to 127.0.0.1 (DNS
        rebinding) sends its own Host, and another site's request sends its own Origin."""
        port = self.server.server_address[1]
        mine = {'127.0.0.1:%d' % port, 'localhost:%d' % port}
        origin = self.headers.get('Origin')
        if self.headers.get('Host') not in mine or (origin and urlsplit(origin).netloc not in mine):
            self.send_json(403, {'error': 'only pages on this server may use it'})
            return False
        return True

    def setup(self):
        super().setup()
        self.before = self.server.last_request
        self.server.last_request = time.monotonic()

    def list_directory(self, path):
        self.send_error(404)     # no folder listings, in vendor/ either

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        super().end_headers()

    def send_json(self, code, data):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        if code >= 400:            # as send_error does: a body we didn't read may still be coming
            self.send_header('Connection', 'close')
            self.close_connection = True
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self.ours():
            return
        path = posixpath.normpath(unquote(urlsplit(self.path).path))   # /vendor/../x is /x
        if path == '/alive':
            # --watch asks it every few seconds: that is no page open, so the idle stop still comes.
            self.server.last_request = self.before
            return self.send_json(200, {'project': project_key(self.project), 'pid': os.getpid()})
        if path == '/scene.json':
            try:
                data = scene(self.project)
            except BadInput as e:
                return self.send_json(500, {'error': str(e)})
            except OSError as e:         # the path is for the log; the page gets the words
                print("can't read the project: %s" % e, file=sys.stderr, flush=True)
                return self.send_json(500, {'error': "a project file can't be read (the viewer's log says which)"})
            if self.customizer:
                self.customizer.swap(data)
            return self.send_json(200, data)
        if path == '/customize.json':
            # Reading it can start the worker (--params): only this server's own pages may.
            if self.headers.get('Sec-Fetch-Site', 'same-origin') not in ('same-origin', 'none'):
                return self.send_json(403, {'error': "only this viewer's own pages may do that"})
            if not self.customizer:
                return self.send_json(200, {'available': False, 'why': 'no Customizer on this server'})
            return self.send_json(200, self.customizer.status())
        if path == '/mouse.json':
            return self.send_json(200, {'found': mouse_found(), 'lib': lib_installed()})
        if path == '/told.json':
            return self.send_json(200, read_told(self.project))
        if path == '/notes-status':
            # The page's badge: notes no agent has taken yet.
            new = unread(self.project) or []
            count = len(new)
            times = []
            for p in new:                    # a note an agent takes away while this runs is just skipped
                with contextlib.suppress(OSError):
                    times.append(p.stat().st_mtime)
            oldest = min(times, default=None)
            return self.send_json(200, {'unseen': count,
                                        'oldest_s': None if oldest is None else round(time.time() - oldest, 1),
                                        'prompt': unread_prompt(self.project),
                                        'command': unread_command(self.project)})
        if path.startswith('/project/'):
            f = project_file(self.project, path[len('/project/'):])
            if f is None or not f.is_file():
                return self.send_error(404)
            data = f.read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', MODELS[f.suffix.lower()][1])
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        # The page's own files and the 3D mouse library; nothing else in this folder.
        if path.startswith('/vendor/'):
            return self.send_lib(path[len('/vendor/'):])
        if path not in PAGE:
            return self.send_error(404)
        self.path = '/' + PAGE[path]
        super().do_GET()

    def send_lib(self, rel):
        for lib in LIBS:
            try:
                f = (lib / rel).resolve()
            except (ValueError, OSError):    # a null byte in the name, a link loop
                break
            if f.is_file() and f.is_relative_to(lib.resolve()):
                data = f.read_bytes()
                self.send_response(200)
                self.send_header('Content-Type', self.guess_type(str(f)))
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
        self.send_error(404)

    def do_HEAD(self):
        self.send_error(405)     # the page never needs it, and the parent's would skip ours()

    def do_POST(self):
        if not self.ours():
            return
        path = urlsplit(self.path).path
        if path not in ('/notes', '/told', '/customize', '/customize/cancel', '/customize/tell', '/customize/save'):
            return self.send_error(404)
        if self.headers.get('Sec-Fetch-Site', 'same-origin') != 'same-origin':
            return self.send_json(403, {'error': "only this viewer's own pages may do that"})
        # A plain form from another site can't send JSON without asking first, and this server
        # never answers that question.
        if self.headers.get('Content-Type', '').split(';')[0].strip() != 'application/json':
            return self.send_json(415, {'error': 'the page sent the wrong kind of data'})
        try:
            size = int(self.headers.get('Content-Length') or 0)
        except ValueError:
            size = 0
        if not 0 < size <= {'/notes': MAX_NOTE, '/told': MAX_TOLD}.get(path, MAX_VALUES):
            return self.send_json(413, {'error': 'the note is too big to save (the picture, most likely)' if path == '/notes' else 'too big to send'})
        try:
            body = self.rfile.read(size)
        except OSError as e:             # the body stopped coming (TimeoutError after self.timeout)
            print('%s: the upload stopped partway (%s)' % (path, e), file=sys.stderr, flush=True)
            return self.send_json(408, {'error': 'the upload stopped partway. Try again'})
        try:
            if path == '/told':
                return self.send_json(200, add_told(self.project, body))
            if path.startswith('/customize'):
                return self.send_json(200, self.customize_post(path, body))
            f = save_note(self.project, body, self.customizer.shown_values() if self.customizer else None)
        except (BadInput, customize.BadValues) as e:
            return self.send_json(400, {'error': str(e)})
        except customize.FileChanged as e:   # Save: the design moved under the dialog; here it is now
            return self.send_json(409, {'error': str(e), 'rows': e.rows})
        except save_values.SaveFailed as e:   # the file is back as it was; the words are the person's
            print('could not save: %s' % e, file=sys.stderr, flush=True)
            return self.send_json(500, {'error': str(e)})
        except OSError as e:             # the disk, not the request: notes/ is a file, or can't be written
            what = "can't write the design file" if path == '/customize/save' else "can't write to the notes folder"
            print('%s: %s' % (what, e), file=sys.stderr, flush=True)
            return self.send_json(500, {'error': what})
        rel = f.relative_to(self.project).as_posix()
        print('note saved: %s' % f, flush=True)
        self.send_json(200, {'saved': rel})

    def customize_post(self, path, body):
        if not self.customizer:
            raise BadInput('no Customizer on this server')
        try:
            data = json.loads(body)
        except (ValueError, RecursionError):
            raise BadInput('not JSON')
        if not isinstance(data, dict):
            raise BadInput('expected an object')
        if path == '/customize/cancel':
            return self.customizer.stop_render()
        if path == '/customize/tell':
            f = self.customizer.tell()
            if f is None:
                raise OSError("couldn't write the note to notes/")
            return {'saved': f.relative_to(self.project).as_posix()}
        if path == '/customize/save':
            # {"check": true, "values"}: what Save would write, for its dialog; {"values", "expect"}: write them.
            if data.get('check'):
                return self.customizer.save_rows(values=data.get('values'))
            return self.customizer.save(data.get('values'), data.get('expect', {}))
        if 'values' not in data:
            raise BadInput('expected {"values": {"name": value}}')
        return self.customizer.set_values(data['values'], data.get('outside', []))

    def log_message(self, fmt, *args):
        pass             # the page asks for the scene every 2 s; logging each would bury the notes


LAUNCH_NAME = 'cad-apprentice viewer'


def add_launch_entry(folder, project, attach=None):
    """Adds or replaces the viewer's entry in FOLDER/.claude/launch.json and returns the file.
    A file that isn't valid JSON is left alone."""
    f = Path(folder).resolve() / '.claude' / 'launch.json'
    try:
        doc = json.loads(f.read_text(encoding='utf-8')) if f.exists() else {}
    except ValueError as e:
        raise BadInput('%s is not valid JSON (%s); fix it, or add the entry by hand' % (f, e))
    if not isinstance(doc, dict) or not isinstance(doc.get('configurations', []), list):
        raise BadInput('%s has no list of configurations; add the entry by hand' % f)
    if attach:
        u = urlsplit(attach)
        try:
            port = u.port                    # raises on :99999 or :abc
        except ValueError:
            port = None
        if u.scheme != 'http' or u.hostname not in ('127.0.0.1', 'localhost') or not port:
            raise BadInput('--attach needs the address the server printed, like http://127.0.0.1:8770/')
        entry = {'name': LAUNCH_NAME, 'url': 'http://%s:%d' % (u.hostname, port), 'port': port}
    else:
        # The command by name, not this computer's path to it, so the entry says nothing about
        # where Python lives here. The kit's own path has to stay: it's outside the project.
        python = 'python' if os.name == 'nt' else 'python3'
        entry = {'name': LAUNCH_NAME, 'runtimeExecutable': python,
                 'runtimeArgs': [str(Path(__file__).resolve()), str(Path(project).resolve()),
                                 '--port', '8770'],
                 'port': 8770, 'autoPort': True}
    confs = [c for c in doc.get('configurations', []) if not (isinstance(c, dict) and c.get('name') == LAUNCH_NAME)]
    doc = {'version': doc.get('version', '0.0.1'), **doc, 'configurations': confs + [entry]}
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(doc, indent=2) + '\n', encoding='utf-8')
    return f


def make_server(project, port):
    """The server for project on 127.0.0.1:port, the next free port up to port + 20."""
    project = Path(project).resolve()

    def view():
        f = project / 'view.json'
        return json.loads(f.read_text(encoding='utf-8')) if f.exists() else None

    handler = type('ProjectHandler', (Handler,), {'project': project,
                                                  'customizer': customize.Customizer(project, view)})
    for p in range(port, port + 21) if port else [0]:
        try:
            srv = ThreadingHTTPServer(('127.0.0.1', p), handler)
        except OSError:
            continue
        srv.last_request = time.monotonic()
        return srv
    raise SystemExit('No free port from %d to %d' % (port, port + 20))


def close_customizer(srv):
    """Ends the Customizer's worker, if one runs, so none outlives the server."""
    c = getattr(getattr(srv, 'RequestHandlerClass', None), 'customizer', None)
    if c:
        c.close()


def stop_when_idle(srv, minutes, marker=None, port=None):
    """Stops the server once no page has asked for anything in that many minutes, so servers
    left behind don't pile up. An open viewer asks every few seconds. With marker, it also writes
    the server's notes/.server-<pid> again if something deleted it."""
    while time.monotonic() - srv.last_request < minutes * 60:
        time.sleep(min(5, minutes * 60))     # often: --watch would take a gone file for a stopped server
        if marker is not None and not marker.exists():
            try:
                customize.make_notes(marker.parent)   # notes/ itself may have gone; its read list starts empty
                marker.write_text('%d\n' % port, encoding='utf-8')
            except OSError:
                pass
    print('no page open for %g minutes; stopped' % minutes, flush=True)
    close_customizer(srv)
    srv.shutdown()


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('project', nargs='?', help="the project's folder")
    ap.add_argument('--port', type=int, default=None,
                    help='first port to try (default: $PORT if an app set it, else 8770)')
    ap.add_argument('--idle', type=float, default=60, help='minutes with no page open before it stops')
    ap.add_argument('--watch', action='store_true',
                    help="start no server: print a line for each new note while the project's viewer runs")
    ap.add_argument('--next-note', action='store_true',
                    help="start no server: wait for notes the agent hasn't had, print their paths, exit")
    ap.add_argument('--unread', action='store_true',
                    help="start no server: print a line for each note the agent hasn't had, hand them out, exit at once; "
                         "in a folder that isn't a project (default: the current one), list the projects in it with notes waiting")
    ap.add_argument('--remember-in', metavar='FILE',
                    help="write a block into FILE (the project's AGENTS.md, GEMINI.md...) telling the agent to run "
                         "--unread each turn, and exit")
    ap.add_argument('--wait', type=float, default=None,
                    help='minutes to wait: with --next-note for a note (default 60), with --watch for a server (default 10)')
    ap.add_argument('--lib-folder', action='store_true',
                    help="print the folder 3Dconnexion's library goes in, on this computer, and exit")
    ap.add_argument('--launch-json', metavar='FOLDER',
                    help="declare the viewer in FOLDER/.claude/launch.json for an app's preview pane, and exit")
    ap.add_argument('--attach', metavar='URL', help='with --launch-json: point at a server already running at URL')
    ap.add_argument('--add-3d-mouse', action='store_true',
                    help="install 3Dconnexion's library for the 3D mouse (only on the person's yes) and exit")
    a = ap.parse_args()
    if a.lib_folder:
        print(LIBS[0])
        return 0
    if a.add_3d_mouse:
        try:
            dest = add_mouse_lib()
        except (OSError, EOFError, BadInput, tarfile.TarError) as e:   # EOFError: a cut-off download
            print('3D mouse library not installed: %s' % e, file=sys.stderr)
            return 1
        print('3DconnexionJS %s installed in %s' % (LIB_VERSION, dest))
        print("It comes under 3Dconnexion's SDK license: %s" % (dest / 'LicenseAgreementSDK.txt'))
        print('An open viewer picks it up within a few seconds; no reload needed.')
        return 0
    if a.unread or a.remember_in:
        root = Path(a.project or os.getcwd()).resolve()
        if not root.is_dir():
            raise SystemExit('%s is not a folder' % root)
        try:
            sys.stdout.reconfigure(errors='replace')   # a note's words never stop it
        except AttributeError:
            pass
        if a.remember_in:
            try:
                f = remember_in(a.remember_in, root)
            except OSError as e:
                print('not written: %s' % e, file=sys.stderr)
                return 1
            print('wrote the viewer notes reminder into %s' % f)
            return 0
        projects = viewer_projects(root)
        if not projects:
            print('no new note', flush=True)
            print('stopped: no viewer has run in %s or the folders under it' % root, flush=True)
            return 0
        if len(projects) > 1:
            # Several projects: hand none out, since another agent may be working on one of them.
            print('viewer notes in %d projects; take your project\'s with its own command:' % len(projects))
            for p in projects:
                print('  %s: %d new' % (p, len(unread(p))))
                print('    ' + unread_command(p))
            return 0
        if projects[0] != root:
            print('project %s:' % projects[0], flush=True)
        print_unread(projects[0])
        return 0
    if not a.project:
        ap.error('the project folder is missing')
    project = Path(a.project).resolve()
    if not project.is_dir():
        raise SystemExit('%s is not a folder' % project)
    if a.launch_json:
        try:
            f = add_launch_entry(a.launch_json, project, a.attach)
        except BadInput as e:
            print('launch.json not changed: %s' % e, file=sys.stderr)
            return 1
        print('declared "%s" in %s' % (LAUNCH_NAME, f))
        hint = mouse_hint(project)
        if hint:
            print(hint)
        return 0
    if a.watch:
        try:
            sys.stdout.reconfigure(errors='replace')   # a note's words never stop the watch
        except AttributeError:
            pass
        try:
            return watch(project, 10 if a.wait is None else a.wait)
        except KeyboardInterrupt:
            return 0
    if a.next_note:
        wait = 60 if a.wait is None else a.wait
        found = next_notes(project, wait, show=lambda p: print(p, flush=True))
        if not found:
            print('no new note in %g minutes' % wait, flush=True)
        return 0 if found else 1
    try:
        scene(project)
    except BadInput as e:
        raise SystemExit(str(e))
    start_had(project)
    port = a.port if a.port is not None else int(os.environ.get('PORT') or 8770)
    srv = make_server(project, port)
    marker = mark_server(project, srv.server_address[1])
    print('viewer: http://127.0.0.1:%d/' % srv.server_address[1], flush=True)
    print('notes go to: %s' % (project / 'notes'), flush=True)
    hint = mouse_hint(project)
    if hint:
        print(hint, flush=True)
    threading.Thread(target=stop_when_idle, args=(srv, a.idle, marker, srv.server_address[1]), daemon=True).start()
    # A launcher stops the server with SIGTERM: end the Customizer's worker then too.
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        # The Customizer first: its last notes are written before --watch can see the server gone.
        close_customizer(srv)
        try:
            marker.unlink()
        except OSError:
            pass


if __name__ == '__main__':
    sys.exit(main())
