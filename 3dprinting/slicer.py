"""Which slicer opens the kit's .3mf: finds the slicers on this Mac, keeps the person's pick, and
opens, checks and quits it.

  python3 <kit>/3dprinting/slicer.py                      the slicers found, the saved one, what runs
  python3 <kit>/3dprinting/slicer.py --use <app>          save the pick: a path, or a name from the list
  python3 <kit>/3dprinting/slicer.py --open FILE [--app <app>]   open the .3mf in the slicer
  python3 <kit>/3dprinting/slicer.py --quit               quit the slicers that run, after the person's yes

The kit writes Bambu Studio's project format. Bambu Studio and OrcaSlicer open all of it; Orca's
forks likely do too; PrusaSlicer 2.7.3 and UltiMaker Cura 5.11.0 and later open the shapes only
(no plates, no filament per part, no settings); older ones don't open it.

It looks in /Applications (and one folder deeper) and ~/Applications. Any other slicer is given by
its path once, with --use. The pick is the app's path, kept as "slicer" in
~/Library/Application Support/cad-apprentice/preferences.json (tools/preferences.py).

--open FILE uses --app, else the saved pick, else the one compatible slicer found. With several and
none saved it lists them and exits 2: ask the person. It refuses while any known slicer, or the
saved one, runs (opening again starts another window); when it can't tell, it opens with a note.
--quit asks each running slicer to quit, by its bundle id, then checks again. Run it only after the
person's yes. Off a Mac, --open and --quit say what to ask the person instead, and the running
check can't tell.
Plain Python, standard library only. Writes nothing but preferences.json, and only with --use.
"""
import argparse, collections, os, plistlib, re, shlex, subprocess, sys, time, unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(KIT, 'tools'))
import preferences  # noqa: E402
sys.path.pop(0)

MAC = sys.platform == 'darwin'
APP_DIRS = ['/Applications', os.path.expanduser('~/Applications')]
QUIT_WAIT = 10  # seconds to wait for a slicer to go after its quit
COMPATIBLE, LIKELY, SHAPES, OLD, UNKNOWN = ('compatible', 'likely compatible (not tried)',
                                            'shapes only: no plates, no filament per part, no settings',
                                            'too old to open it', 'unknown whether it opens it')

# (name, app folder name without .app, rule). Folder names match ignoring case, spaces, - and _,
# so "UltiMaker Cura" and the older "Ultimaker Cura" are one. The Creality Print and Anycubic
# names are not checked on a real install.
KNOWN = [
    ('Bambu Studio', 'BambuStudio', COMPATIBLE),
    ('OrcaSlicer', 'OrcaSlicer', COMPATIBLE),
    ('ElegooSlicer', 'ElegooSlicer', LIKELY),
    ('Snapmaker Orca', 'Snapmaker Orca', LIKELY),
    ('Creality Print', 'CrealityPrint', LIKELY),
    ('Anycubic Slicer Next', 'AnycubicSlicerNext', LIKELY),
    ('PrusaSlicer', 'PrusaSlicer', (2, 7, 3)),     # Bambu files open as shapes from 2.7.3
    ('UltiMaker Cura', 'UltiMaker Cura', (5, 11, 0)),  # and from Cura 5.11.0
    ('SuperSlicer', 'SuperSlicer', OLD),            # a PrusaSlicer 2.5 fork
]
Slicer = collections.namedtuple('Slicer', 'path name version bundle_id verdict')
Running = collections.namedtuple('Running', 'pid name app')


class CannotCheck(Exception):
    """The process list or the saved pick can't be read (as under an agent's command limits), or it's not a Mac.
    FIX says what to do."""
    def __init__(self, why, fix=None):
        Exception.__init__(self, why)
        self.fix = fix


def key(name):
    return re.sub(r'[\s_-]', '', name).lower()


KNOWN_BY_KEY = {key(folder): (name, rule) for name, folder, rule in KNOWN}


def version_tuple(v):
    """'02.09.02.62' -> (2, 9, 2, 62); '5.11.0-beta.1' -> (5, 11, 0). None when it has no number."""
    m = re.match(r'\s*(\d+(?:\.\d+)*)', v or '')
    return tuple(int(x) for x in m.group(1).split('.')) if m else None


def pad(t, n):
    return tuple(t) + (0,) * (n - len(t))


def info(path):
    """An app's Info.plist as a dict; empty when it has none or it can't be read."""
    try:
        with open(os.path.join(path, 'Contents', 'Info.plist'), 'rb') as f:
            d = plistlib.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def describe(path):
    """The slicer at PATH: its name, version, bundle id and verdict, from its folder name and
    Info.plist."""
    path = os.path.abspath(os.path.expanduser(path)).rstrip('/')
    folder = os.path.basename(path)
    folder = folder[:-4] if folder.lower().endswith('.app') else folder
    d = info(path)
    version = d.get('CFBundleShortVersionString') or d.get('CFBundleVersion')
    version = str(version) if version is not None else None
    bundle_id = d.get('CFBundleIdentifier') if isinstance(d.get('CFBundleIdentifier'), str) else None
    known = KNOWN_BY_KEY.get(key(folder))
    if not known:
        return Slicer(path, str(d.get('CFBundleName') or folder), version, bundle_id, UNKNOWN)
    name, rule = known
    if isinstance(rule, tuple):
        v = version_tuple(version)
        n = max(len(v or ()), len(rule))  # 5.11 is 5.11.0
        rule = UNKNOWN + ' (version unknown)' if v is None else SHAPES if pad(v, n) >= pad(rule, n) else OLD
    return Slicer(path, name, version, bundle_id, rule)


def find():
    """The known slicers in the two app folders, and one folder deeper in /Applications."""
    if not MAC:
        return []
    found, seen = [], set()
    for top in APP_DIRS:
        try:
            names = sorted(os.listdir(top))
        except OSError:
            continue
        for n in names:
            p = os.path.join(top, n)
            if n.lower().endswith('.app'):
                candidates = [p]
            elif os.path.isdir(p) and not n.startswith('.') and top == APP_DIRS[0]:
                try:
                    candidates = [os.path.join(p, c) for c in sorted(os.listdir(p)) if c.lower().endswith('.app')]
                except OSError:
                    candidates = []
            else:
                continue
            for c in candidates:
                if key(os.path.basename(c)[:-4]) in KNOWN_BY_KEY and os.path.isdir(c) and os.path.realpath(c) not in seen:
                    seen.add(os.path.realpath(c))
                    found.append(describe(c))
    return found


def saved():
    """(path, problem): the saved pick, or None and why not (None when nothing is saved)."""
    values, problem = preferences.load()
    if problem:
        return None, problem
    p = values.get('slicer')
    if p is None:
        return None, None
    if not isinstance(p, str) or not p.strip():
        return None, '"slicer" in %s is not an app path' % preferences.FILE
    p = os.path.expanduser(p)              # a path written by hand may start with ~
    if MAC and not p.rstrip('/').lower().endswith('.app'):
        return None, '"slicer" in %s is not an app path' % preferences.FILE
    return p, None


def ps_lines():
    """(pid, program path) of every process. Raises CannotCheck when the list can't be read."""
    why = []
    try:
        r = subprocess.run(['ps', '-axwwo', 'pid=,comm='], capture_output=True, text=True, timeout=30)
        lines = [tuple(l.strip().split(None, 1)) for l in r.stdout.splitlines() if len(l.split(None, 1)) == 2]
        # A list that can see every process has launchd, pid 1, by its full path. One that only
        # sees some (an agent's command limits may hide the others), or shows bare names, could miss a slicer.
        if r.returncode == 0 and ('1', '/sbin/launchd') in lines:
            return lines
        why.append('ps: %s' % ((r.stderr.strip().splitlines() or ['exit %d' % r.returncode]) if r.returncode
                               else ['printed no /sbin/launchd (pid 1), so the list may be partial'])[-1])
    except (OSError, subprocess.TimeoutExpired) as e:
        why.append('ps: %s' % e)
    # pgrep reads the list another way; it prints whole command lines, so it is only the fallback.
    # Under Claude Code's command limits both are refused (checked 2026-12-12). A logged-in Mac always
    # runs loginwindow and the Dock, so a list without them may be partial.
    try:
        r = subprocess.run(['pgrep', '-lif', r'\.app/Contents/MacOS/'], capture_output=True, text=True, timeout=30)
        lines = [tuple(l.strip().split(None, 1)) for l in r.stdout.splitlines() if len(l.split(None, 1)) == 2]
        if r.returncode == 0 and any(re.search(r'/(loginwindow|Dock)\.app/Contents/MacOS/', c) for _, c in lines):
            return lines
        why.append('pgrep: %s' % ((r.stderr.strip().splitlines() or ['exit %d' % r.returncode]) if r.returncode not in (0, 1)
                                  else ['found no loginwindow or Dock, so the list may be partial'])[-1])
    except (OSError, subprocess.TimeoutExpired) as e:
        why.append('pgrep: %s' % e)
    raise CannotCheck('; '.join(why))


def same(path):
    """PATH as a Mac's disk compares it: case and accent forms ignored."""
    return unicodedata.normalize('NFC', os.path.realpath(path).rstrip('/')).lower()


def running(extra=()):
    """The known slicers that run now, and any app in EXTRA or the saved pick: a list of Running.
    Matches <Name>.app/Contents/MacOS/ in each program's path, so no program name is needed.
    Raises CannotCheck when the process list can't be read, off a Mac, or when the saved pick can't
    be read and no known slicer runs: the 3MF tools and --open go on with a note then, --quit stops."""
    if not MAC:
        raise CannotCheck('the check works on a Mac only')
    mine, problem = saved()
    apps = {same(os.path.expanduser(p)) for p in list(extra) + [mine] if p}
    out = []
    for pid, prog in ps_lines():
        for m in re.finditer(r'([^/]+\.app)/Contents/MacOS/', prog, flags=re.I):
            app = prog[:m.end(1)]
            known = KNOWN_BY_KEY.get(key(m.group(1)[:-4]))
            if known or same(app) in apps:
                out.append(Running(pid, known[0] if known else describe(app).name, app))
                break
    if problem and not out:
        # The saved slicer may be one the kit doesn't know; without it the check could miss it.
        raise CannotCheck('the saved slicer is unknown: %s' % problem,
                          'with the person\'s OK, run it without your command limits; if it still '
                          'can\'t read it, ask the person to fix or delete %s' % preferences.FILE
                          if problem.startswith(preferences.CANT_READ)
                          else 'ask the person to fix or delete %s' % preferences.FILE)
    return out


def line(s):
    return '%s%s, %s, %s' % (s.name, ' ' + s.version if s.version else '', s.verdict, s.path)


def command(*args):
    return ['python3', os.path.abspath(__file__)] + list(args)


def resolve(word, found):
    """The app path for --use or --app: a path, or a name from the list. Exits with a message when
    there is no such app, or when the name fits more than one."""
    if '/' not in word:
        name = word[:-4] if word.lower().endswith('.app') else word
        hits = [s for s in found if key(name) in (key(s.name), key(os.path.basename(s.path)[:-4]))]
        if len(hits) == 1:
            return hits[0].path
        if hits:
            for s in hits:
                print('found: ' + line(s))
            print('several apps are called %s: give the path of the one to use' % word)
            sys.exit(2)
        if not os.path.exists(word):
            sys.exit('no slicer called %s found%s; give its path instead'
                     % (word, ' in ' + ' or '.join(APP_DIRS) if MAC else ''))
    p = os.path.abspath(os.path.expanduser(word)).rstrip('/')
    if not os.path.exists(p):
        sys.exit('no app at %s' % p)
    # Only an app: the pick is what --quit quits and what stops the 3MF updates.
    if MAC and not (os.path.isdir(p) and p.lower().endswith('.app')):
        sys.exit('%s is not an app (a folder ending in .app)' % p)
    return p


def check_running(extra=()):
    """The running slicers, or exit 1 when that can't be told."""
    try:
        return running(extra)
    except CannotCheck as e:
        print("can't tell whether a slicer is running (%s)" % e)
        print(e.fix or "ask the person's OK to run it without your command limits")
        sys.exit(1)


def show_running(busy):
    return ', '.join('%s (pid %s)' % (r.name, r.pid) for r in busy) or 'none'


def cmd_list():
    found = find()
    if not MAC:
        print('found: finding slicers works on a Mac only; save yours with --use <path>')
    for s in found:
        print('found: ' + line(s))
    if MAC and not found:
        print('found: none in %s' % ' or '.join(APP_DIRS))
    p, problem = saved()
    if problem:
        print('saved: not set (%s)' % problem)
    elif not p:
        print('saved: not set')
    elif not os.path.exists(p):
        print('saved: %s, moved or removed; pick again from the list' % p)
    else:
        print('saved: ' + line(describe(p)))
    try:
        print('running: ' + show_running(running()))
    except CannotCheck as e:
        print("running: can't tell (%s)" % e)


def cmd_use(word):
    found = find()
    p = resolve(word, found)
    s = describe(p)
    was = saved()[0]
    preferences.save_or_explain('slicer', p, command('--use', p))
    print('saved: %s (was %s), in %s' % (line(s), was or 'not set', preferences.FILE))
    if s.verdict == UNKNOWN:
        print('note: %s is not a slicer the kit knows; --quit quits it too, and the 3MF tools wait '
              'while it runs' % s.name)


def pick_for_open(app):
    """The app --open uses: --app, the saved pick, or the one compatible slicer found."""
    found = find()
    if app:
        return describe(resolve(app, found))
    p, problem = saved()
    if problem:
        print('note: %s' % problem)
    if p and os.path.exists(p):
        return describe(p)
    if p:
        print('note: the saved slicer %s was moved or removed' % p)
    ok = [s for s in found if s.verdict == COMPATIBLE]
    if len(ok) == 1:
        print('using: %s, the one compatible slicer found' % line(ok[0]))
        return ok[0]
    for s in found:
        print('found: ' + line(s))
    if found:
        print('pick: ask the person which slicer, then save it with --use <app> (or pass --app <app>)')
    elif MAC:
        print('found: no slicer in %s. Bambu Studio and OrcaSlicer are free and open all of it; '
              'or give a slicer with --app <path>' % ' or '.join(APP_DIRS))
    else:
        print('found: finding slicers works on a Mac only; give one with --app <path>')
    sys.exit(2)


def cmd_open(path, app):
    path = os.path.abspath(os.path.expanduser(path))
    if not os.path.isfile(path):
        sys.exit('no file at %s' % path)
    s = pick_for_open(app)
    plain = ['open', '-a', s.path, path]
    if not MAC:
        print('not opened: this opens apps on a Mac only. Ask the person to open %s in %s' % (path, s.path))
        sys.exit(1)
    try:
        busy = running([s.path])
    except CannotCheck as e:
        print("note: can't tell whether a slicer is running (%s), so it may open a second window" % e)
        busy = []
    if busy:
        print('not opened: already running: %s. Opening again starts another window. Ask the person '
              'whether to quit it (slicer.py --quit after their yes), or let them open the file themselves.' % show_running(busy))
        sys.exit(1)
    if s.verdict != COMPATIBLE:
        print('note: %s is %s' % (s.name, s.verdict))
    r = subprocess.run(plain, capture_output=True, text=True)
    if r.returncode != 0:
        print('not opened: %s' % ((r.stderr.strip().splitlines() or ['open exit %d' % r.returncode])[-1]))
        print('run this in Terminal, or let your agent run it with your OK: %s' % shlex.join(plain))
        sys.exit(1)
    print('opened: %s in %s' % (path, line(s)))


def cmd_quit():
    if not MAC:
        print('not quit: this quits apps on a Mac only. Ask the person to quit the slicer.')
        sys.exit(1)
    busy = check_running()
    if not busy:
        print('running: none')
        return
    failed = []
    for app in sorted({r.app for r in busy}):
        s = describe(app)
        if not s.bundle_id:
            failed.append('%s has no bundle id to quit it by; ask the person to quit it' % app)
            continue
        cmd = ['osascript', '-e', 'with timeout of 10 seconds', '-e', 'quit app id "%s"' % s.bundle_id.replace('"', ''),
               '-e', 'end timeout']
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            if r.returncode != 0:
                failed.append('%s: %s' % (s.name, (r.stderr.strip().splitlines() or ['exit %d' % r.returncode])[-1]))
        except subprocess.TimeoutExpired:
            failed.append('%s: the quit timed out' % s.name)
    end = time.time() + QUIT_WAIT
    left = check_running()
    while left and time.time() < end:
        time.sleep(0.5)
        left = check_running()
    for f in failed:
        print('note: ' + f)
    if left:
        print('still running: %s. Something may be waiting on the person, like a save prompt: look '
              'with a screenshot and tell them what is on screen; never click it.' % show_running(left))
        sys.exit(1)
    print('quit: %s' % show_running(busy))
    print('running: none')


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = ap.add_mutually_exclusive_group()
    g.add_argument('--use', metavar='APP', help='save the pick: an app path, or a name from the list')
    g.add_argument('--open', metavar='FILE', help='open the .3mf in the slicer')
    g.add_argument('--quit', action='store_true', help="quit the slicers that run, after the person's yes")
    ap.add_argument('--app', help='with --open: this slicer, not the saved one')
    a = ap.parse_args()
    if a.app and not a.open:
        ap.error('--app goes with --open')
    for v in (a.use, a.open, a.app):
        if v is not None and not v.strip():
            ap.error('an empty name or path')
    if a.use:
        cmd_use(a.use)
    elif a.open:
        cmd_open(a.open, a.app)
    elif a.quit:
        cmd_quit()
    else:
        cmd_list()


if __name__ == '__main__':
    main()
