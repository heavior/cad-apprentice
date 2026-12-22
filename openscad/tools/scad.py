"""The core of the OpenSCAD tools: find the program, run it once, and read what it said.

Plain Python, no numpy. Every other tool in this folder calls run() here, so every call to OpenSCAD
gets the same checks (rule SCAD-10): it never trusts the exit code alone. A run fails on any WARNING
or ERROR line, a failed assert(), a non-zero exit, a missing output file, an empty model or a run
that takes longer than its time limit.
"""
import argparse, json, math, os, re, shutil, signal, stat, subprocess, sys, tempfile, threading, time
from pathlib import Path

KIT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
APP = '/Applications/OpenSCAD.app/Contents/MacOS/OpenSCAD'
NOCRASH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'nocrash.py')
# The selectors every design has in its Hidden tab (rule SCAD-4). They are never tried as parameters.
SELECTORS = ('part', 'parts', 'colors', 'pieces', 'groups', '$color_only', '$part_only')
TIMEOUT = 600  # seconds one render may take before it counts as failed; every tool's default

# The Fusion side's range checks are plain Python; both sides use the same ones.
# Appended, not put first: that folder has a thin.py of its own, and openscad/tools/thin.py must win.
sys.path.append(os.path.join(KIT, 'fusion', 'lib', 'cad_apprentice'))
import ranges  # noqa: E402


def plain_folders(*folders, files=()):
    """Stops the run when a folder it writes into, or anything in one, is a link, a FIFO or another
    file that isn't plain, and the same for each of files. A project from elsewhere can ship one, and
    writing or deleting through a link reaches outside the project; reading a FIFO can wait forever.
    A FIFO is a file another program writes into as it's read. What doesn't exist yet is fine."""
    def check(p, ok):
        try:
            m = os.lstat(p).st_mode
        except FileNotFoundError:
            return False
        if not ok(m):
            raise SystemExit("%s is a link, a FIFO or another file that isn't plain, so this doesn't use it. "
                             "Move it away and run this again" % p)
        return True
    for f in files:
        check(f, stat.S_ISREG)
    for d in folders:
        if check(d, stat.S_ISDIR):
            for name in os.listdir(d):
                check(os.path.join(d, name), lambda m: stat.S_ISREG(m) or stat.S_ISDIR(m))


def binary():
    # OPENSCAD (a path, or a command on PATH such as openscad-nightly) wins, then openscad on PATH, then the
    # Mac app. A wrong OPENSCAD stops here, so another version never runs in its place without a word.
    env = os.environ.get('OPENSCAD')
    if env and not os.path.exists(env):
        found = shutil.which(env)
        if not found:
            raise SystemExit('OPENSCAD=%s: no such file or command. Fix it or unset OPENSCAD' % env)
        env = found
    for p in (env, shutil.which('openscad'), APP):
        if p and os.path.exists(p):
            return p
    raise SystemExit('OpenSCAD not found. Install it (skills/cad-apprentice-setup) or set OPENSCAD=/path/to/openscad')


_WRAPPER = []


def wrapper_python():
    """A Python that can run nocrash.py: this one, unless it is Apple's own, else a python3 on PATH that
    isn't. None if there is none (OpenSCAD then runs as it is, and a crash puts up the Mac's box)."""
    if not _WRAPPER:
        import nocrash
        found = None if nocrash.apple_python() else sys.executable
        for name in () if found else ('python3', 'python3.13', 'python3.12', 'python3.11', 'python3.10'):
            for d in os.environ.get('PATH', '').split(os.pathsep):
                exe = os.path.join(d, name)
                if os.access(exe, os.X_OK) and not nocrash.apple_python(exe):
                    found = exe
                    break
            if found:
                break
        _WRAPPER.append(found)
    return _WRAPPER[0]


# The process groups call() is waiting on, so stop_all() can end them. A worker that is told to stop
# (the viewer's Customizer cancels a render) calls it; then call() starts nothing new.
_LIVE = set()
_live_lock = threading.Lock()
_STOPPED = []
_SUMMARIES = set()       # the summary files of the runs in flight, so stop_all() can delete them


def stop_all():
    """Kill every OpenSCAD this process is running, and refuse to start more."""
    with _live_lock:
        _STOPPED.append(True)
        groups = list(_LIVE)
    for pid in groups:
        try:
            os.killpg(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    # A caller that exits at once (os._exit) never reaches run()'s own clean-up.
    with _live_lock:
        files = list(_SUMMARIES)
    for f in files:
        try:
            os.remove(f)
        except OSError:
            pass


def call(args, timeout=None, cwd=None, input=None):
    """Run OpenSCAD (args[0] is binary()) and capture what it prints, like subprocess.run. input: text
    for its stdin (a design read with "-"), or None for no stdin.

    On a Mac it runs inside nocrash.py (under wrapper_python(), never Apple's own python3), so a crash
    never puts up macOS's "quit unexpectedly" box; the return code is still minus the signal, as
    subprocess.run gives it. On a timeout or Ctrl-C both
    processes are stopped (they get a process group of their own) and the error is raised again.
    """
    wrapped = sys.platform == 'darwin' and os.path.exists(NOCRASH) and wrapper_python()
    full = [wrapper_python(), '-I', NOCRASH] + list(args) if wrapped else list(args)
    with _live_lock:
        if _STOPPED:
            raise RuntimeError('stopped')
        p = subprocess.Popen(full, stdin=None if input is None else subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, encoding=None if input is None else 'utf8',
                             cwd=cwd, start_new_session=True)
        _LIVE.add(p.pid)
    try:
        out, err = p.communicate(input=input, timeout=timeout)
    except BaseException as e:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        out, err = p.communicate()
        if isinstance(e, subprocess.TimeoutExpired):
            raise subprocess.TimeoutExpired(args, timeout, output=out, stderr=err) from None
        raise
    finally:
        with _live_lock:
            _LIVE.discard(p.pid)
    code = p.returncode
    if wrapped and code > 128 and 'nocrash: ' in (err or ''):
        code = 128 - code
    return subprocess.CompletedProcess(args, code, out, err)


_MANIFOLD = None


def manifold():
    # True when this OpenSCAD has the Manifold backend: about a hundred times quicker than CGAL on
    # rounded shapes (0.5 s against 48 s on a rounded cube with 21 spheres cut out).
    global _MANIFOLD
    if _MANIFOLD is None:
        out = call([binary(), '--help'])
        _MANIFOLD = 'manifold' in (out.stdout + out.stderr).lower()
    return _MANIFOLD


# The versions the kit was tested with; openscad/README.md § What you need says where to get them.
TESTED_OPENSCAD = '2026.10.11'
TESTED_BOSL2 = '2.0.791'

# The Pillow versions pip may install: the kit was tested with these. One already installed passes
# from PILLOW_MIN up, newer ones too, so updating it later is fine.
PILLOW_MIN = '10'
PILLOW_PIP = 'python3 -m pip install "pillow>=%s,<13"' % PILLOW_MIN


def pillow_install(prefix=None, stdlib=None, venv=None):
    """The command that installs Pillow for this python3. Homebrew's Python (and other Pythons marked
    EXTERNALLY-MANAGED) refuse a plain pip install for the whole computer, so they get their own. A
    virtual environment takes pip, whatever Python it was made from."""
    import sysconfig
    if venv is None:
        venv = prefix is None and sys.prefix != sys.base_prefix
    if venv:
        return PILLOW_PIP
    prefix = os.path.realpath(prefix or sys.prefix)
    stdlib = stdlib or sysconfig.get_path('stdlib')
    if not os.path.exists(os.path.join(stdlib, 'EXTERNALLY-MANAGED')):
        return PILLOW_PIP
    if prefix.startswith(('/opt/homebrew/', '/usr/local/Cellar/', '/usr/local/opt/', '/home/linuxbrew/')):
        return 'brew install pillow'
    return "your system's package (on Debian or Ubuntu: sudo apt install python3-pil)"


def pillow_line(version):
    """The Pillow line scad.py prints, given PIL.__version__, or None when Pillow isn't installed."""
    if version is None:
        return 'Pillow: not found. The pictures need it: %s' % pillow_install()
    if pillow_too_old(version):
        return 'Pillow: %s, too old. The pictures need %s or newer: %s' % (version, PILLOW_MIN, pillow_update(pillow_install()))
    return 'Pillow: %s' % version


def pillow_update(install):
    """How to replace a Pillow older than PILLOW_MIN, given how it was installed (pillow_install).
    Installing again leaves Homebrew's old one in place, and a system's package may be the old one."""
    if install.startswith('brew '):
        return 'brew upgrade pillow'
    if install == PILLOW_PIP:
        return install
    return ('the system\'s package is older, so install one for your user only: '
            'python3 -m pip install --user --break-system-packages "pillow>=%s,<13"' % PILLOW_MIN)


def pillow_too_old(found):
    """True for a Pillow version below PILLOW_MIN."""
    import re
    m = re.match(r'(\d+)', found or '')
    return bool(m) and int(m.group(1)) < int(PILLOW_MIN)


def untested(found, tested):
    # A note to print after a version older than the tested one. The tested version and newer ones
    # print plain: the kit installs the tested version, and updating later is fine.
    import re
    nums = lambda s: tuple(int(n) for n in re.findall(r'\d+', s or ''))
    if not nums(found) or nums(found) >= nums(tested):
        return ''
    return ' (older than %s, the version the kit was tested with; see openscad/README.md)' % tested


def version():
    out = call([binary(), '--version'])
    m = re.search(r'version\s+(\S+)', out.stdout + out.stderr)
    return m.group(1) if m else 'unknown'


def library_dirs():
    # OpenSCAD's own list of library folders, from --info.
    out = call([binary(), '--info']).stdout
    dirs, on = [], False
    for line in out.splitlines():
        if line.startswith('OpenSCAD library path:'):
            on = True
            continue
        if on:
            if not line.startswith('  '):
                break
            dirs.append(line.strip())
    return dirs


def bosl2_version():
    # BOSL2's version as text, or None when OpenSCAD can't find it.
    for d in library_dirs():
        p = os.path.join(d, 'BOSL2', 'version.scad')
        if os.path.exists(p):
            m = re.search(r'BOSL_VERSION\s*=\s*\[(\d+),\s*(\d+),\s*(\d+)\]', Path(p).read_text(encoding='utf8'))
            if m:
                return '.'.join(m.groups())
    return None


NAME = re.compile(r'^\$?[A-Za-z_][A-Za-z0-9_]*$')     # a name -D can set


def readable(v):
    """True when v is a value OpenSCAD reads back as given: a number (never NaN, infinite or too big for
    OpenSCAD's numbers), text, true/false, undef, or a list of those."""
    if v is None or isinstance(v, (bool, str)):
        return True
    if isinstance(v, (int, float)):
        try:
            return math.isfinite(float(v))
        except OverflowError:
            return False
    if isinstance(v, (list, tuple)):
        return all(readable(x) for x in v)
    return False


def seconds(text):
    """An argparse type: a time limit in seconds, a number above 0."""
    try:
        v = float(text)
    except ValueError:
        v = None
    if v is None or not math.isfinite(v) or v <= 0:
        raise argparse.ArgumentTypeError('%s is not a time in seconds: give a number above 0' % text)
    return v


def jobs(text):
    """An argparse type: how many OpenSCAD runs at once, 1 or more (0: one per processor)."""
    try:
        v = int(text)
    except ValueError:
        v = -1
    if v < 0:
        raise argparse.ArgumentTypeError('%s is not a number of runs: give 1 or more, or 0 for one per processor'
                                         % text)
    return v


def literal(v):
    # A Python value as OpenSCAD text, for -D. Strings get quotes; True becomes true.
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if v is None:
        return 'undef'
    if isinstance(v, (int, float)):
        return ('%.10g' % v) if isinstance(v, float) else str(v)
    if isinstance(v, (list, tuple)):
        return '[' + ', '.join(literal(x) for x in v) + ']'
    # Characters past the basic set stay as they are: OpenSCAD reads a \ud83d\ude00 pair as two junk ones.
    return json.dumps(str(v), ensure_ascii=False)


def parse_value(text):
    # OpenSCAD value text (a number, string, bool, undef or list of those) as a Python value.
    # Raises ValueError when it isn't one.
    t = text.strip()
    if t == 'undef':
        return None
    # undef outside strings only: "undef" as a string value stays a string.
    j = re.sub(r'"(?:\\.|[^"\\])*"|\bundef\b', lambda m: m.group(0) if m.group(0)[0] == '"' else 'null', t)
    try:
        return json.loads(j)
    except json.JSONDecodeError:
        raise ValueError('%s is not an OpenSCAD value' % (t or '(nothing)'))


def parse_defines(items):
    """-D NAME=VALUE flags as (name, value) pairs. A bad one stops the tool with a line saying how to write it."""
    out = []
    for d in items:
        k, sep, v = d.partition('=')
        try:
            if not sep or not k.strip():
                raise ValueError('no "="')
            value = parse_value(v)
        except ValueError:
            raise SystemExit('-D %s: not a value. Write -D name=value; quote text: -D \'%s="text"\''
                             % (d, k.strip() or 'name'))
        if not NAME.match(k.strip()):
            raise SystemExit('-D %s: %s is not a name OpenSCAD reads: letters, digits and _, not starting with '
                             'a digit' % (d, k.strip()))
        if not readable(value):
            raise SystemExit('-D %s: OpenSCAD can\'t read this number (not a number, infinite or too big). '
                             'Write a plain number' % d)
        out.append((k.strip(), value))
    return out


class Result:
    """What one OpenSCAD call did. ok is False when any check failed; why() says which."""

    def __init__(self):
        self.code = None
        self.seconds = 0.0
        self.log = ''
        self.warnings = []   # WARNING / ERROR / DEPRECATED lines, as OpenSCAD wrote them
        self.echoes = []     # each echo() as a list of values
        self.empty = False   # "Current top level object is empty."
        self.timed_out = False
        self.out = None      # the output file, when it was written
        self.summary = {}
        self.ok = False

    def why(self):
        if self.timed_out:
            return 'took over its time limit, %.0f s' % self.seconds
        if self.warnings:
            return self.warnings[0]
        if self.empty:
            return 'the model is empty: nothing to render'
        if self.code and self.code < 0:   # timeouts are caught above by their own flag
            return ('OpenSCAD crashed (signal %d) twice in a row, not a design error the log can name '
                    '(rule SCAD-11)' % -self.code)
        if self.code:
            last = [x for x in self.log.splitlines() if x.strip()]
            return 'OpenSCAD exited with %s: %s' % (self.code, last[-1] if last else 'no message')
        if not self.out:
            return 'no output file was written'
        return ''

    def box(self):
        # The bounding box from the summary, as (min, max, size), or None.
        g = self.summary.get('geometry', {}).get('bounding_box')
        return (g['min'], g['max'], g['size']) if g else None


ECHO = re.compile(r'^ECHO:\s*(.*)$')
BAD = re.compile(r'^(WARNING|ERROR|DEPRECATED|TRACE):')


def read_echo(text):
    # 'ECHO: "WALL", "wall", 2' -> ['WALL', 'wall', 2]. Unreadable values stay as text.
    try:
        return parse_value('[' + text + ']')
    except ValueError:
        return [text]


# OpenSCAD crashes that passed on a retry, for the run's log: each is 'design.scad -D ...: signal N'.
# Trials run in threads, so the list has a lock.
CRASHES = []
_crash_lock = threading.Lock()


def run(scad, out, defines=(), render=True, timeout=None, extra=(), cwd=None, text=None, name=None):
    """Run OpenSCAD once on scad, writing out (.stl, .png, .echo, .param, .ast, .3mf ...).

    defines: (name, python value) pairs, passed with -D only (never -p/-P, which win over -D).
    render: for a .png, a full render instead of the preview (no colors without Manifold).
    timeout: seconds (TIMEOUT when None); the call is stopped and fails when it runs longer.
    text: the design's text, read through stdin in place of the file scad, from scad's folder (cwd when
    None), so its includes and imports resolve as for the file. The log names it name (scad's file
    name when None), never <stdin>.
    """
    r = Result()
    if os.path.exists(out):
        os.remove(out)
    fd, summary = tempfile.mkstemp(suffix='.json', prefix='scad-summary-')
    os.close(fd)
    with _live_lock:
        _SUMMARIES.add(summary)
    try:
        if text is not None and cwd is None:
            cwd = os.path.dirname(os.path.abspath(scad))
        return _run(r, scad, out, defines, extra, TIMEOUT if timeout is None else timeout, cwd, render, summary,
                    text, name or os.path.basename(scad))
    finally:   # even on Ctrl-C, so no empty summary files pile up in the temp folder
        with _live_lock:
            _SUMMARIES.discard(summary)
        if os.path.exists(summary):
            os.remove(summary)


def _run(r, scad, out, defines, extra, timeout, cwd, render, summary, text=None, name=None):
    # Every -D any tool passes, checked once here: a bad name or a value OpenSCAD can't read back
    # (NaN, infinite, too big) would draw something other than what was asked.
    for k, value in defines:
        if not isinstance(k, str) or not NAME.match(k) or not readable(value):
            r.warnings.append('-D %s: %s, so OpenSCAD was not run' % (
                k, 'not a name OpenSCAD reads' if not isinstance(k, str) or not NAME.match(k)
                else 'not a value OpenSCAD can read (not a number, infinite or too big)'))
            return r
    args = [binary(), '--hardwarnings', '-o', out] + (['--backend=manifold'] if manifold() else [])
    if out.endswith(('.stl', '.png', '.3mf', '.off')):
        args += ['--summary', 'all', '--summary-file', summary]
    if out.endswith('.png') and render:
        args.append('--render')
    for k, value in defines:
        args += ['-D', '%s=%s' % (k, literal(value))]
    args += list(extra) + [scad if text is None else '-']
    t0 = time.time()
    try:
        p = call(args, timeout=timeout, cwd=cwd, input=text)
        if p.returncode < 0:
            # Killed by a signal (a segfault is -11): OpenSCAD itself crashed. In tests it happened once
            # in about 300 trials (each renders every part) and the same call then passed six times out
            # of six; 1250 more runs of those calls, alone and ten at a time, never crashed. Rare and not
            # tied to running in parallel, so try once more before calling it a failure, and keep a note.
            first = p.returncode
            p = call(args, timeout=timeout, cwd=cwd, input=text)
            if p.returncode >= 0:
                with _crash_lock:
                    CRASHES.append('%s%s: signal %d' % (os.path.basename(scad), ''.join(
                        ' -D %s=%s' % (n, literal(v)) for n, v in defines), -first))
        r.code = p.returncode
        r.log = (p.stdout or '') + (p.stderr or '')
    except subprocess.TimeoutExpired as e:
        r.timed_out = True
        r.code = -1
        r.log = ((e.stdout or b'').decode('utf8', 'replace') if isinstance(e.stdout, bytes) else (e.stdout or '')) + \
                ((e.stderr or b'').decode('utf8', 'replace') if isinstance(e.stderr, bytes) else (e.stderr or ''))
    r.seconds = time.time() - t0
    if text is not None:
        r.log = r.log.replace('<stdin>', name)
    for line in r.log.splitlines():
        m = ECHO.match(line)
        if m:
            r.echoes.append(read_echo(m.group(1)))
        elif BAD.match(line) and 'stop on first warning' not in line:
            r.warnings.append(line.strip())
        elif 'Current top level object is empty' in line:
            r.empty = True
    if out.endswith('.echo') and os.path.exists(out):
        # An .echo export writes the echo lines to the file, not the log. Each one already read from
        # the log is matched off once, so the same echo three times stays three times.
        from_log = list(r.echoes)
        lines = Path(out).read_text(encoding='utf8', errors='replace')
        if text is not None:
            lines = lines.replace('<stdin>', name)
        for line in lines.splitlines():
            m = ECHO.match(line.strip())
            if m:
                e = read_echo(m.group(1))
                if e in from_log:
                    from_log.remove(e)
                else:
                    r.echoes.append(e)
            elif BAD.match(line.strip()) and line.strip() not in r.warnings:
                r.warnings.append(line.strip())
    if os.path.exists(summary):
        try:
            r.summary = json.loads(Path(summary).read_text(encoding='utf8'))
        except ValueError:
            pass
    if os.path.exists(out):
        r.out = out
    r.ok = not r.timed_out and not r.warnings and not r.empty and r.code == 0 and r.out is not None
    return r


def read_depfile(path, cwd=None):
    """The files a run read, from the depfile OpenSCAD wrote with -d (Make's form: "out: \\ file \\ file"),
    as absolute paths; None when the depfile is missing or has no files. A space in a path comes as "\\ "; a
    path it reads wrong only misses the cache (its file can't be read, so nothing is kept)."""
    try:
        text = Path(path).read_text(encoding='utf8', errors='surrogateescape')
    except OSError:
        return None
    text = text.replace('\\\r\n', ' ').replace('\\\n', ' ')
    m = re.search(r':(\s|$)', text)
    if not m:
        return None
    files, word, i, rest = [], '', 0, text[m.end():]
    while i < len(rest):
        c = rest[i]
        if c == '\\' and rest[i + 1:i + 2] == ' ':
            word += ' '
            i += 2
            continue
        if c.isspace():
            if word:
                files.append(word)
            word = ''
        else:
            word += c
        i += 1
    if word:
        files.append(word)
    return [os.path.abspath(os.path.join(cwd or os.getcwd(), f)) for f in files] or None


def echoes(result, tag):
    # The echo lines that start with tag, without the tag: echo("WALL", "rim", 1.2) -> ["rim", 1.2].
    return [e[1:] for e in result.echoes if e and e[0] == tag]


class Log:
    """The run's log, written as it grows so a person or agent can watch it (tail -f).

    The last line says how the run ended: DONE, CHECK FAILED, TRIAL FAILED or STOPPED, the same words
    as the Fusion side.
    """

    def __init__(self, path, quiet=False):
        self.path = path
        self.quiet = quiet
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.f = open(path, 'w', encoding='utf8')
        self.t0 = time.time()

    def __call__(self, *parts):
        line = ' '.join(str(p) for p in parts)
        self.f.write(line + '\n')
        self.f.flush()
        if not self.quiet:
            print(line, flush=True)

    def close(self):
        self.f.close()


NOT_UTF8 = "%s isn't UTF-8 text: save it as UTF-8 (the editor's encoding setting) and run again"


def read_design(path):
    """A design's text as a run reads it once, at its start, and renders throughout: UTF-8, its line ends
    as in the file, so sha12() of the text is sha12() of the file. A file that isn't UTF-8 stops the run
    with words, before it renders anything."""
    try:
        return Path(path).read_bytes().decode('utf8')
    except UnicodeDecodeError:
        raise SystemExit(NOT_UTF8 % path)


def shown(out):
    """The snapshot a round or live left in out: (out/shown.scad's text, out/shown.json as a dict), or
    None when there is none or the text's SHA-1 isn't the one shown.json names (a run stopped between
    the two writes). The viewer's previews render this text, the design the parts on screen came from."""
    import hashlib
    try:
        data = Path(out, 'shown.scad').read_bytes()
        with open(os.path.join(out, 'shown.json'), encoding='utf8') as f:
            info = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(info, dict) or info.get('sha1') != hashlib.sha1(data).hexdigest():
        return None
    return data.decode('utf8', 'replace'), info


def sha12(path, text=None):
    # The record's stamp of a design: of its text when given (what the run rendered), else of the file.
    import hashlib
    data = Path(path).read_bytes() if text is None else text.encode('utf8')
    return hashlib.sha256(data).hexdigest()[:12]


if __name__ == '__main__':
    # What the tools will use: OpenSCAD, its version, the backend and BOSL2.
    print('OpenSCAD: %s' % binary())
    v = version()
    print('version: %s' % (v + untested(v, TESTED_OPENSCAD)))
    print('backend: %s' % ('Manifold' if manifold() else 'CGAL only: every render is slow. Install a development snapshot of OpenSCAD'))
    try:
        import PIL
        print(pillow_line(PIL.__version__))
    except ImportError:
        print(pillow_line(None))
    b = bosl2_version()
    if b:
        b += untested(b, TESTED_BOSL2)
    print('BOSL2: %s' % (b or 'not found in %s. Needed only by a design that includes it: then put the BOSL2 '
                             'folder in one of them' % ', '.join(library_dirs())))
