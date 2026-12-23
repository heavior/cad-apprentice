#!/usr/bin/env python3
"""The viewer's server: shows a project's parts in the browser and saves the person's notes.

    python3 serve.py PROJECT_DIR [--port 8770]
    python3 serve.py PROJECT_DIR --launch-json FOLDER [--attach URL]
    python3 serve.py PROJECT_DIR --watch [--wait 10]
    python3 serve.py PROJECT_DIR --next-note [--wait 60]
    python3 serve.py [FOLDER] --unread
    python3 serve.py [FOLDER] --remember-in FILE
    python3 serve.py --lib-folder

Serves the viewer page, the parts list (PROJECT_DIR/view.json, or the STL and STEP files in
PROJECT_DIR/stl/), the model files, the decals (PROJECT_DIR/decals.json) and their pictures
(PROJECT_DIR/decals/), and the offline copies of the two files the page otherwise gets
from jsDelivr (/vendor/<jsDelivr's path>, from this computer's folder that --lib-folder prints). Saves each picture the person takes into PROJECT_DIR/notes/ as a PNG, an SVG of
the marks and a JSON, and prints the JSON's path. Keeps which messages the page has opened by
itself in notes/.told.json (/told.json, POST /told), so each opens once per project, not on every visit.
Keeps a color the person picks for a part in PROJECT_DIR/view-style.json (POST /color).

The Customizer (customize.py): /customize.json lists the design's parameters and the state of the
preview; POST /customize sends the person's values, /customize/cancel stops a render, /customize/tell
writes a note with the problem that stops the Customizer, /customize/save writes values into the design file (with {"check": true},
what it would write: 409 when the file moved since). While the values differ from the built ones, /scene.json lists the
preview's files (PROJECT_DIR/out/preview/<n>/) in place of the saved parts.

--watch starts no server: it is how the agent hears from the viewer. It prints one line for each note
it hasn't had yet, as the note comes ("note notes/NAME.json (KIND): SUMMARY", KIND being picture,
customizer, rebuild, research, design, driver_hung or server_old), and runs while a viewer server for PROJECT_DIR runs: each server writes
notes/.server-<pid> with its port, and --watch asks it /alive every few seconds. When the last one
stops it prints "stopped: no viewer server runs for this project" and exits with 0; with none up,
it waits --wait minutes (default 10) for one, then exits with 1. An agent runs it under a tool that turns each output line
into a message (Claude Code's Monitor). An agent that is only woken by a finished shell uses
--next-note instead.

--next-note starts no server: it waits for notes the agent hasn't had yet, prints their paths and
exits, so an agent that runs it in the background is woken by each new note. A note not made by a
viewer on this computer gets a line of its own after its path, starting with two spaces. The first time, the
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

--lib-folder prints this computer's folder for the offline copies (README.md, "Running
offline"). The server only reads it; the page checks each file's hash (pins.js).

Listens on 127.0.0.1 only. Reads only .stl, .step and .stp files from the project, .svg and .png
files from its decals/ folder, and the research page's files from research/ (its text files and the
pictures in references/, renders/ and figures/). Writes into
notes/, a part's color into view-style.json, and the Customizer's previews into out/preview/; it draws no renders; the saved parts are never written. The
design file (and, for OpenSCAD, view.json's "customize.built_with") is written only by the
Customizer's Save, on the person's yes in its dialog (save_values.py).
Stops after an hour with no request (--idle). Python's standard library only.
"""
import argparse
import base64
import contextlib
import errno
import binascii
import hashlib
import importlib.util
import json
import math
import shlex
import socket
import os
import posixpath
import re
import shutil
import signal
import stat
import sys
import urllib.error
import urllib.request
import threading
import time
import unicodedata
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


data_folder = customize.data_folder   # the viewer's own files on this computer


def load_tool(name):
    """The kit's tools/<name>.py: research_page.py builds the research page, design_page.py the page of a
    part made from scratch. Loaded by its path: tools/ on sys.path would let the kit's trace.py stand in
    for Python's own."""
    spec = importlib.util.spec_from_file_location(name, customize.KIT / 'tools' / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    keep = sys.dont_write_bytecode           # the tools turn it on for themselves
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = keep
    return module


research_page = load_tool('research_page')
design_page = load_tool('design_page')
design_page.rp = research_page               # one copy of the research page's helpers


# The offline copies of the STEP reader and the 3D mouse library, under jsDelivr's own paths.
# One folder, outside the kit; a tuple so tests can point it elsewhere.
LIBS = (data_folder() / 'vendor',)


def lib_file(rel):
    """The offline copy at rel (jsDelivr's path) in a LIBS folder, or None."""
    for lib in LIBS:
        try:
            f = (lib / rel).resolve()
        except (ValueError, OSError, RuntimeError):    # a null byte in the name, a link loop (RuntimeError on 3.9)
            break
        if f.is_file() and f.is_relative_to(lib.resolve()):
            return f
    return None
MAX_NOTE = 40 * 1024 * 1024          # one note, PNG included
MAX_TOLD = 4096                      # one POST /told
MAX_VALUES = 64 * 1024               # one POST /customize
PNG_START = 'data:image/png;base64,'
BIG_STL = 50 * 1024 * 1024           # in the stl/ fallback, a file this big starts hidden
MODELS = {'.stl': ('stl', 'model/stl'), '.step': ('step', 'model/step'), '.stp': ('step', 'model/step')}
PAGE = {'/': 'index.html', '/index.html': 'index.html', **{'/' + n: n for n in (
    'three/three.module.min.js', 'three/addons/loaders/STLLoader.js',
    'three/addons/geometries/DecalGeometry.js', 'occt/occt-import-js.js')}}
# And every script beside this file, looked for when asked: a kit update that adds a module the page
# imports works on a server started before it (page_file).
PAGE_SCRIPT = re.compile(r'/([a-z0-9][a-z0-9-]*\.js)\Z')
# The decals' pictures (decals.json), served from the project's decals/ folder only.
DECAL_TYPES = {'.svg': 'image/svg+xml', '.png': 'image/png'}
# The research's pictures (references/, renders/ and figures/) and the notes' pictures. No SVG: an SVG can hold a script.
RESEARCH_TYPES = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp',
                  '.gif': 'image/gif'}
PICTURE_TYPES = {**DECAL_TYPES, **RESEARCH_TYPES}     # each sent with DECAL_POLICY


def page_file(path):
    """The viewer's file a page path names (as do_GET serves it), or None: index.html, the libraries
    in PAGE, and any script in this folder, there now."""
    if path in PAGE:
        return PAGE[path]
    m = PAGE_SCRIPT.match(path)
    return m.group(1) if m and (HERE / m.group(1)).is_file() else None


def code_files():
    """The kit's Python this server runs: this file and every module it has loaded from the kit. The
    two pages' builders are loaded by path, so sys.modules doesn't have them."""
    files = {Path(f).resolve() for m in [*sys.modules.values(), research_page, design_page]
             for f in [getattr(m, '__file__', None)] if isinstance(f, str) and f.endswith('.py')}
    return sorted(f for f in files if customize.KIT in f.parents)


def code_times():
    """Each code file's time, size and hash, None when it's gone."""
    out = {}
    for f in code_files():
        try:
            st = f.stat()
            out[str(f)] = (st.st_mtime_ns, st.st_size, hashlib.sha1(f.read_bytes()).hexdigest())
        except OSError:
            out[str(f)] = None
    return out


# Taken as soon as the code is loaded: a file changed later, while the server is still starting, counts.
CODE_AT_START = code_times()


def changed_code(start):
    """The names of the code files that aren't as they were in start. One written again with the same
    text (a branch switched and back) hasn't changed."""
    out = []
    for f, was in start.items():
        try:
            st = os.stat(f)
            if was and (st.st_mtime_ns, st.st_size) == was[:2]:
                continue
            same = was and hashlib.sha1(Path(f).read_bytes()).hexdigest() == was[-1]
            if same:                   # the same text: not read again on the next ask
                start[f] = (st.st_mtime_ns, st.st_size, was[-1])
        except OSError:
            same = was is None
        if not same:
            out.append(Path(f).name)
    return sorted(out)


def importmap_hash(html):
    """The CSP source that lets the page's import map run: the hash of its text, with line ends as
    the browser reads them (\r\n and \r become \n), so a checkout with Windows line ends matches."""
    m = re.search(r'<script type="importmap">(.*?)</script>', html, re.S)
    if not m:
        # RuntimeError: the rounds import serve and go on without the viewer; SystemExit would stop them.
        raise RuntimeError('viewer/index.html has no <script type="importmap">; the page needs one')
    text = m.group(1).replace('\r\n', '\n').replace('\r', '\n')
    return "'sha256-%s'" % base64.b64encode(hashlib.sha256(text.encode('utf-8')).digest()).decode()


# The browser runs only the kit's own scripts. jsDelivr: pins.js fetches the STEP reader and the 3D
# mouse library from it. blob: the 3D mouse library runs from a Blob URL. 127.51.68.120: 3Dconnexion's
# driver, on port 8181 and then over a WebSocket on a port the driver picks. data: Copy picture
# fetches the note's data URL. 'unsafe-inline' styles: the page's <style> and the width buttons'.
# No frame-ancestors: app preview panes show the page in a frame.
DRIVER = 'https://127.51.68.120:8181 wss://127.51.68.120:*'
POLICY = ("default-src 'self'; script-src 'self' %s blob:; style-src 'self' 'unsafe-inline'; "
          "img-src 'self' data: blob:; connect-src 'self' data: https://cdn.jsdelivr.net %s; "
          "worker-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'"
          % (importmap_hash((HERE / 'index.html').read_text(encoding='utf-8')), DRIVER))
# The STEP reader's worker gets its own: occt-import-js builds its bindings with Function() and
# compiles the WebAssembly it is given.
WORKER_POLICY = ("default-src 'self'; script-src 'self' 'unsafe-eval' 'wasm-unsafe-eval'; "
                 "connect-src 'self' https://cdn.jsdelivr.net; object-src 'none'; base-uri 'none'")
# A decal's picture, opened on its own: an SVG that runs nothing and fetches nothing.
DECAL_POLICY = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; sandbox"



DRIVER_GRACE = 180       # seconds the agent has to restart a hung 3D mouse driver before the page says so


def driver_state(host='127.51.68.120', port=8181, wait=1.0):
    """'none' (no 3Dconnexion driver here), 'hung' (its address is on this computer and its port takes
    no connection) or 'up'. The driver adds the address to this computer; a port that neither refuses
    nor answers in a second is a driver that has stopped answering."""
    probe = socket.socket()
    try:
        probe.bind((host, 0))
    except OSError:
        return 'none'
    finally:
        probe.close()
    s = socket.socket()
    s.settimeout(wait)
    try:
        s.connect((host, port))
        return 'up'
    except socket.timeout:
        return 'hung'
    except OSError:
        return 'none'
    finally:
        s.close()


class BadInput(Exception):
    """view.json or a note can't be used; the message says why, for the person and the agent."""


def read_json(f):
    """The JSON in f, a plain file the project holds; BadInput when it can't be read. A link, a FIFO
    or a device where the file should be is refused: a project from elsewhere could hang the
    viewer with one, or point it at one of the person's own files."""
    try:
        return json.loads(customize.read_plain(f))
    except (ValueError, RecursionError) as e:   # UnicodeDecodeError is a ValueError
        raise BadInput('%s is not valid JSON: %s' % (f.name, e))
    except OSError as e:
        if e.errno == errno.EFBIG:
            raise BadInput('%s is too big: the viewer reads files like it up to %d MB' % (f.name, customize.NOTE_TEXT_MAX >> 20))
        raise BadInput("%s isn't a plain file (a link or a FIFO, say), so the viewer doesn't read it" % f.name)


def has_research(project):
    folder = research_folder(project)
    return bool(folder and (folder / 'spec.md').is_file())


# What scene() and the Customizer say of the project: a view.json that holds one doesn't say it for them.
SERVER_KEYS = ('model', 'preview', 'behind', 'customizer_values', 'research', 'design', 'decals')


def scene(project):
    """The parts tree. Each part with a file gets "v", which changes when its file changes. A project
    with research/spec.md or design/ and no model yet (no view.json, no STL or STEP files) gets no parts
    and "model": false: the research or the design page comes before the model, and the viewer shows it
    on its own."""
    view = project / 'view.json'
    if not os.path.lexists(view) and (has_research(project) or has_design(project)):
        folder = project / 'stl'
        if not folder.is_dir() or not folder_parts(folder, project, top=True):
            if has_research(project):
                return {'parts': [], 'title': project.name, 'research': True, 'model': False}
            return {'parts': [], 'title': project.name, 'design': True, 'model': False}
    if os.path.lexists(view):
        data = read_json(view)
        if not isinstance(data, dict) or not isinstance(data.get('parts'), list) or not data['parts']:
            raise BadInput('view.json needs a "parts" list with at least one part')
        if not isinstance(data.get('title', ''), str):
            raise BadInput('view.json: "title" must be text')
        if not isinstance(data.get('params', {}), dict):
            raise BadInput('view.json: "params" must be an object, such as {"width": 40}')
        for k in SERVER_KEYS:
            data.pop(k, None)
        try:
            check_parts(data['parts'], project, 'parts')
        except RecursionError:
            raise BadInput('view.json nests its parts too deep')
        check_table(data)
    else:
        folder = project / 'stl'
        if not folder.is_dir():
            raise BadInput('%s has no view.json and no stl/ folder' % project)
        data = {'parts': folder_parts(folder, project, top=True)}
        if not data['parts']:
            raise BadInput('%s has no STL or STEP files' % folder)
    data.setdefault('title', project.name)
    style_parts(data['parts'], read_style(project))
    # The agent's latest version doesn't render (D7): the page tags the title "older". Read only from
    # the snapshot of the design view.json names.
    if os.path.lexists(view):
        d = customize.find(project, data)
        b = (d.get('source') or {}).get('behind')
        if b and all(isinstance(b.get(k), str) for k in ('at', 'mode', 'why')):
            data['behind'] = {'at': b['at'], 'mode': b['mode'], 'why': b['why'], 'shown': d['source']['at']}
    decals = read_decals(project)
    if decals is not None:
        data['decals'] = decals
    if has_research(project):
        data['research'] = True        # the page offers the research beside the model
    elif has_design(project):
        data['design'] = True          # the page offers the design page beside the model
    try:
        json.dumps(data, allow_nan=False)
    except ValueError:
        raise BadInput("view.json: a number in it is NaN or Infinity, which isn't valid JSON")
    return data


# lighten is for the OpenSCAD runner (false keeps a dark print color as it prints); the page doesn't use it.
STYLE_KEYS = {'color': str, 'label': str, 'see_through': bool, 'hidden': bool, 'lighten': bool}
LABEL_MAX = 80


def read_style(project):
    """view-style.json: the view colors, labels and starting states, by part path ("Case / Lid"), written by the
    agent and, when the person picks a color in the page, by save_color. No runner writes it, so it
    stays when view.json is made again."""
    f = project / 'view-style.json'
    if not os.path.lexists(f):
        return {}
    style = read_json(f)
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
                    path, k, {'color': 'a color, such as "#b9bec4"', 'label': 'text, such as "Front right cover"'}.get(k, 'true or false')))
            if k == 'label' and (not v.strip() or len(v) > LABEL_MAX or breaks_line(v)):
                raise BadInput('view-style.json: "%s": "label" must be one line of 1 to %d characters' % (path, LABEL_MAX))
    return style


_style_lock = threading.Lock()


@contextlib.contextmanager
def style_held(project):
    """One save at a time from the read to the rename, for this server's threads and for another
    server of the same project: a color saved in between would be lost. The other server is held off
    by a lock on the project's folder, so no lock file is left there; Windows can't lock a folder."""
    with _style_lock:
        fd = None
        if fcntl:
            with contextlib.suppress(OSError):    # a drive without locks: this server's own lock is what there is
                fd = os.open(project, os.O_RDONLY)
                fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            yield
        finally:
            if fd is not None:
                os.close(fd)                      # lets go


def save_color(project, body, taken):
    """Keeps the color the person picked for a part in view-style.json: {"path", "color": "#rrggbb", or
    null for none of its own, "page", "n"}. The rest of the file stays; a broken one, or a link, is
    never written over. taken: (page, path) -> the last n taken, so a save sent as the page went away
    isn't undone by an older one that comes in after it."""
    try:
        d = strict_json(body)
        path, color, page, n = (d[k] for k in ('path', 'color', 'page', 'n'))
        path.encode('utf-8')           # half of a surrogate pair is no text a file can hold
    except (ValueError, RecursionError, TypeError, KeyError, AttributeError):
        raise BadInput('expected {"path", "color", "page", "n"}')
    if not 0 < len(path) <= 2000:
        raise BadInput("the part's path is too long to keep" if path else 'the part has no name')
    if color is not None and not (isinstance(color, str) and re.match(r'#[0-9a-f]{6}\Z', color)):
        raise BadInput('a color is written "#b9bec4"')
    if not isinstance(page, str) or len(page) > 64 or not isinstance(n, int) or isinstance(n, bool):
        raise BadInput('"page" must be a short string and "n" a whole number')
    with style_held(project):
        if taken.get((page, path), n) > n:
            return
        style = read_style(project)
        entry = style.get(path, {})
        if entry.get('color') != color:
            if color is not None:
                style.setdefault(path, entry)['color'] = color
            else:
                del entry['color']
                if not entry:
                    del style[path]
            write_style(project, style)
        taken[(page, path)] = n


def write_style(project, style):
    """One part per line, so git shows which part changed."""
    def text(x):
        s = json.dumps(x, ensure_ascii=False)
        try:
            s.encode('utf-8')
        except UnicodeEncodeError:      # half of a surrogate pair in the file: written as it came, "\\ud83d"
            s = json.dumps(x)
        return s

    f = project / 'view-style.json'
    there = f.exists()
    if there and not os.access(f, os.W_OK):
        raise PermissionError(errno.EACCES, 'read-only', str(f))      # a rename would replace it all the same
    lines = ['  %s: %s' % (text(k), '{ %s }' % text(v)[1:-1] if v else '{}') for k, v in style.items()]
    part = project / ('.view-style.json.%d.part' % os.getpid())
    try:
        customize.write_part(part, '{\n%s\n}\n' % ',\n'.join(lines) if lines else '{}\n')
        if there:
            shutil.copymode(f, part)
        os.replace(part, f)
    except OSError:
        with contextlib.suppress(OSError):
            os.remove(part)
        raise


DECAL_KEYS = ('name', 'image', 'part', 'at', 'normal', 'up', 'size', 'depth', 'mirror')
DECAL_NEEDS = ('name', 'image', 'part', 'at', 'normal', 'up', 'size')


def read_decals(project):
    """decals.json: the agent's own list of pictures laid on the parts (the viewer's README says how).
    No runner writes it. None when there is none. A broken entry is BadInput naming the decal; a
    missing picture is only that decal's "error". "mirror" becomes a second entry, reflected."""
    f = project / 'decals.json'
    if not os.path.lexists(f):
        return None
    entries = read_json(f)
    example = '[{"name": "Roundel", "image": "decals/roundel.svg", "part": "Body", "at": [0, 10, 5], ' \
              '"normal": [0, 1, 0], "up": [0, 0, 1], "size": [20, 20]}]'
    if not isinstance(entries, list):
        raise BadInput('decals.json must be a list of decals, such as %s' % example)
    out = []
    for i, d in enumerate(entries):
        at = 'decals.json[%d]' % i
        if not isinstance(d, dict):
            raise BadInput("%s isn't an object: each decal is one, such as %s" % (at, example[1:-1]))
        if not isinstance(d.get('name'), str) or not d['name'].strip():
            raise BadInput('%s needs a "name"' % at)
        at = 'decals.json: "%s"' % d['name']
        for k in d:
            if k not in DECAL_KEYS:
                raise BadInput('%s has "%s"; a decal can have %s' % (at, k, ', '.join(DECAL_KEYS)))
        for k in DECAL_NEEDS:
            if k not in d:
                raise BadInput('%s needs "%s"' % (at, k))
        for k in ('image', 'part'):
            if k == 'part' and isinstance(d[k], str) and not d[k].strip():
                raise BadInput('%s: "part" is empty: name the part by its full path, such as "Case / Lid"' % at)
            if k == 'image' and isinstance(d[k], str) and not d[k].strip():
                raise BadInput('%s: "image" is empty: name the picture, such as "decals/roundel.svg"' % at)
            if not isinstance(d[k], str) or not d[k].strip():
                raise BadInput('%s: "%s" must be text' % (at, k))
        for k in ('at', 'normal', 'up'):
            if not numbers(d[k], 3):
                raise BadInput('%s: "%s" must be three numbers, such as [0, 0, 5]' % (at, k))
        if not numbers(d['size'], 2) or min(d['size']) <= 0:
            raise BadInput('%s: "size" must be two numbers above 0, the width and height in mm, such as [20, 10]' % at)
        if 'depth' in d and not (numbers([d['depth']], 1) and d['depth'] > 0):
            raise BadInput('%s: "depth" must be a number above 0, in mm' % at)
        if 'mirror' in d and d['mirror'] not in ('x', 'y', 'z'):
            raise BadInput('%s: "mirror" must be "x", "y" or "z"' % at)
        n, u = d['normal'], d['up']
        if math.hypot(*n) < 1e-9:
            raise BadInput('%s: "normal" must not be [0, 0, 0]' % at)
        cross = (u[1] * n[2] - u[2] * n[1], u[2] * n[0] - u[0] * n[2], u[0] * n[1] - u[1] * n[0])
        if math.hypot(*cross) <= 1e-6 * math.hypot(*u) * math.hypot(*n):
            raise BadInput('%s: "up" must not be [0, 0, 0] or point along "normal"' % at)
        if d['image'].startswith('decals/') and decal_file(project, d['image']) is None and not decals_inside(project):
            raise BadInput('%s: decals/ links out of the project: the viewer reads pictures only from a decals/ folder inside it' % at)
        if not d['image'].startswith('decals/') or decal_file(project, d['image']) is None:
            raise BadInput('%s: "image" must be an .svg or .png in the decals/ folder, such as "decals/roundel.svg"' % at)
        d = dict(d)
        f = decal_file(project, d['image'])
        try:
            st = f.stat()
        except OSError:
            d['error'] = '%s is missing' % d['image']
        else:
            if stat.S_ISREG(st.st_mode):
                d['v'] = '%d-%d' % (st.st_mtime_ns, st.st_size)
            else:
                d['error'] = "%s isn't a file: point \"image\" at the picture" % d['image']
        out.append(d)
        if 'mirror' in d:
            axis = 'xyz'.index(d['mirror'])
            m = {k: v for k, v in d.items() if k != 'mirror'}
            m['name'] = d['name'] + ' (mirror)'
            for k in ('at', 'normal', 'up'):
                m[k] = [-x if j == axis else x for j, x in enumerate(d[k])]
            out.append(m)
    seen = set()
    for d in out:
        if d['name'] in seen:
            raise BadInput('decals.json has two decals named "%s"' % d['name'])
        seen.add(d['name'])
    return out


def numbers(v, count):
    """v is a list of count finite numbers (true and false are not numbers)."""
    return isinstance(v, list) and len(v) == count and all(
        isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in v)


def listed(parts, prefix=''):
    """Each part or group with its path as the page lists it: twins get "Lid (2)"."""
    own, taken = {p['name'] for p in parts}, set()
    for p in parts:
        name = research_page.twin_name(p['name'], own, taken)
        yield p, '%s / %s' % (prefix, name) if prefix else name


def saved_paths(parts, prefix=''):
    """Each STL part with its path, to find it again once a preview has dropped and added parts."""
    for p, path in listed(parts, prefix):
        if 'children' in p:
            yield from saved_paths(p['children'], path)
        elif not p.get('step'):
            yield p, path


def style_parts(parts, style, prefix='', color=None):
    """Lays view-style.json over the tree. A group's color goes to each part under it that has none
    in view-style.json; see_through and hidden pass down in the viewer. For the page: "styled", the
    part has a color of its own there; "palette", it has one only from there, so without it the page
    would give it its next palette color; "colors" and "labels", those of the parts inside a STEP file."""
    for p, path in listed(parts, prefix):
        s = {k: v for k, v in style.get(path, {}).items() if k != 'lighten'}
        own = s.get('color', color)
        for k in ('label', 'labels'):
            p.pop(k, None)                 # view-style.json's words, not view.json's
        if 'children' in p:
            p.update({k: v for k, v in s.items() if k != 'color'})
            style_parts(p['children'], style, path, own)
        else:
            for k in ('styled', 'palette', 'colors'):
                p.pop(k, None)             # the server's words, not view.json's
            if own is not None and not isinstance(p.get('color'), str):
                p['palette'] = True
            p.update(s)
            if own is not None:
                p['color'] = own
            if 'color' in s:
                p['styled'] = True
            if p.get('step'):
                inside = {k: v['color'] for k, v in style.items() if k.startswith(path + ' / ') and 'color' in v}
                if inside:
                    p['colors'] = inside
                labels = {k: v['label'] for k, v in style.items() if k.startswith(path + ' / ') and 'label' in v}
                if labels:
                    p['labels'] = labels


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


def number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def named(x, among):
    return isinstance(x, str) and x in among


def check_table(data, where='view.json'):
    """The joint table a design with joints adds (joints, moving, drivers, not_together), so the page
    can pose its parts. A view.json without them has no moving parts."""
    joints, moving = data.get('joints', []), data.get('moving', {})
    drivers, apart = data.get('drivers', {}), data.get('not_together', [])
    if not isinstance(drivers, dict):
        raise BadInput('%s: "drivers" must be an object, such as {"lid_angle": {"min": 0, "max": 110, "step": 1, '
                       '"value": 0}}' % where)
    for n, d in drivers.items():
        if not isinstance(d, dict) or not all(number(d.get(k)) for k in ('min', 'max', 'step', 'value')):
            raise BadInput('%s: driver "%s" needs "min", "max", "step" and "value" as numbers' % (where, n))
        if d['min'] > d['max']:
            raise BadInput('%s: driver "%s": its "min" is over its "max"' % (where, n))
        if d['step'] <= 0:
            raise BadInput('%s: driver "%s": its "step" must be over 0' % (where, n))
    if not isinstance(joints, list):
        raise BadInput('%s: "joints" must be a list' % where)
    names = set()
    for i, j in enumerate(joints):
        if not isinstance(j, dict) or not isinstance(j.get('name'), str):
            raise BadInput('%s: joints[%d] needs a "name"' % (where, i))
        at = '%s: joint "%s"' % (where, j['name'])
        if j.get('kind') not in ('revolute', 'prismatic'):
            raise BadInput('%s: "kind" must be "revolute" or "prismatic"' % at)
        for k in ('axis', 'pivot'):
            v = j.get(k)
            if not (isinstance(v, list) and len(v) == 3 and all(number(x) for x in v)):
                raise BadInput('%s: "%s" must be three numbers, such as [0, 0, 1]' % (at, k))
        if not any(j['axis']):
            raise BadInput('%s: "axis" is [0, 0, 0], so it points nowhere' % at)
        if not named(j.get('by'), drivers):
            raise BadInput('%s: "by" must be one of the drivers' % at)
        c = j.get('curve')
        if isinstance(c, list):
            if len(c) < 2 or not all(isinstance(p, list) and len(p) == 2 and all(number(x) for x in p) for p in c):
                raise BadInput('%s: "curve" must be two or more pairs of numbers, such as [[0, 0], [90, 90]]' % at)
            if any(b[0] <= a[0] for a, b in zip(c, c[1:])):
                raise BadInput("%s: the driver values in its curve don't rise" % at)
        names.add(j['name'])
    for j in joints:
        if j.get('parent') not in ('', None) and not named(j['parent'], names):
            raise BadInput('%s: joint "%s": its "parent" is not one of the joints' % (where, j['name']))
    if not isinstance(moving, dict):
        raise BadInput('%s: "moving" must be an object, such as {"lid": {"joint": "lid", "grip": "lid_angle"}}'
                       % where)
    parts = set(part_names(data['parts']))
    for p, m in moving.items():
        if p not in parts:
            raise BadInput('%s: moving part "%s" is not one of the parts' % (where, p))
        if not isinstance(m, dict) or not named(m.get('joint'), names):
            raise BadInput('%s: moving part "%s": "joint" must be one of the joints' % (where, p))
        if not named(m.get('grip'), drivers):
            raise BadInput('%s: moving part "%s": "grip" must be one of the drivers' % (where, p))
    if not isinstance(apart, list):
        raise BadInput('%s: "not_together" must be a list' % where)
    for box in apart:
        if not (isinstance(box, list) and len(box) == 2 and all(
                isinstance(r, list) and len(r) == 3 and number(r[1]) and number(r[2]) for r in box)):
            raise BadInput('%s: each "not_together" must be two [driver, from, to], such as '
                           '[["drawer_slide", 1, 35], ["flap_angle", 0, 80]]' % where)
        for r in box:
            if not named(r[0], drivers):
                raise BadInput('%s: not_together names %s, which is not one of the drivers' % (where, json.dumps(r[0])))


def part_names(parts):
    """The names the joint table may move: each top-level part, and each part inside a group of parts
    ("group": true, from a design's groups), which is none itself."""
    for p in parts:
        if not isinstance(p, dict):
            continue
        if p.get('group') and isinstance(p.get('children'), list):
            yield from part_names(p['children'])
        else:
            yield p.get('name')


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
    except (ValueError, OSError, RuntimeError):      # a null byte in the name, a link loop (RuntimeError on 3.9)
        return None
    return f if f.suffix.lower() in MODELS and f.is_relative_to(project) else None


def decals_inside(project):
    """True when the project's decals/ leads to a folder inside the project (not the project itself)."""
    try:
        root = Path(project).resolve()
        folder = (root / 'decals').resolve()
    except (ValueError, OSError, RuntimeError):
        return False
    return folder.is_relative_to(root) and folder != root


def decal_file(project, rel):
    """The .svg or .png at rel inside the project's decals/ folder, or None for anything else. The
    check is on the file the name leads to, as in project_file, and decals/ itself must lead to a
    folder inside the project: a decals/ that links elsewhere hands out nothing."""
    if not isinstance(rel, str):
        return None
    try:
        root = Path(project).resolve()
        f = (root / rel).resolve()
        folder = (root / 'decals').resolve()
    except (ValueError, OSError, RuntimeError):
        return None
    return f if (f.suffix.lower() in DECAL_TYPES and f.is_relative_to(folder) and f != folder
                 and folder.is_relative_to(root) and folder != root) else None


def research_folder(project):
    """The project's research/, resolved, when it leads inside the project (not to the project itself);
    else None. A research/ that links elsewhere hands out nothing, as decals/."""
    try:
        root = Path(project).resolve()
        folder = (root / 'research').resolve()
    except (ValueError, OSError, RuntimeError):
        return None
    return folder if folder.is_relative_to(root) and folder != root else None


def research_file(project, rel):
    """The picture at rel inside research/references/, research/renders/ or research/figures/ (D14 of the
    research viewer's plan; figures/ for a picture a research document shows, his rule of 2026-12-18 that
    every picture opens large), or None for anything else. The check is on the file the name leads to, and each folder must
    lead inside research/, as decal_file's."""
    folder = research_folder(project)
    if folder is None or not isinstance(rel, str):
        return None
    try:
        f = (folder / rel).resolve()
        subs = [(folder / n).resolve() for n in ('references', 'renders', 'figures')]
    except (ValueError, OSError, RuntimeError):
        return None
    return f if f.suffix.lower() in RESEARCH_TYPES and any(
        f.is_relative_to(s) and f != s and s.is_relative_to(folder) and s != folder for s in subs) else None


def research_lines_data(project, rel):
    """research/renders/lines/<photo>.json, a photo's lines as data (tools/curves.py writes it for the 2D
    viewer to draw: each line's name, colour and points), or None for any other file. As research_file,
    the check is on the file the name leads to, and renders/ and renders/lines/ must lead inside research/.
    It is sent as JSON, which the page reads as data and never runs."""
    folder = research_folder(project)
    if folder is None or not isinstance(rel, str):
        return None
    try:
        f = (folder / rel).resolve()
        renders = (folder / 'renders').resolve()
        lines = (renders / 'lines').resolve()
    except (ValueError, OSError, RuntimeError):
        return None
    return f if (f.suffix.lower() == '.json' and f.parent == lines and renders.is_relative_to(folder)
                 and renders != folder and lines.is_relative_to(renders) and lines != renders) else None


def note_picture(project, name):
    """notes/<name>.png, a note's picture, when name is a note's name and the file is a plain file in
    notes/; else None."""
    folder = project / 'notes'
    if not NOTE_NAME.fullmatch(name) or folder.is_symlink():
        return None
    f = folder / (name + '.png')
    return f if plain(f) else None


def research_html(project):
    """GET /research: the research page, built now from <project>/research/; None with no research yet
    (the server sends the design page instead). BadInput says why it can't be built."""
    folder = research_folder(project)
    if os.path.lexists(project / 'research') and folder is None:
        raise BadInput("research/ leads out of the project, so the viewer doesn't serve it. "
                       "Move the research folder into the project")
    if folder is None or not os.path.lexists(folder / 'spec.md'):
        return None
    research_files(folder)
    page = research_page.build(str(folder), served=True, notes_dir=project / 'notes')[0]
    try:
        model = scene(project).get('model', True)
    except (BadInput, OSError):
        model = True             # the 3D page says what's wrong with it
    # No model yet: the page's switch shows "3D model" greyed, with why (research.js).
    return page if model else page.replace('<body', '<body data-no-model', 1)


def design_file(project, rel):
    """The picture at rel inside design/from-you/ or design/sketches/ (tools/design_page.py), or None for
    anything else. As research_file, the check is on the file the name leads to, and each folder must
    lead inside design/, and design/ inside the project."""
    if not design_page.sends(project, rel):
        return None
    try:
        return (Path(project) / 'design' / rel).resolve()
    except (ValueError, OSError, RuntimeError):
        return None


def design_html(project):
    """GET /design: the page of a part made from scratch (tools/design_page.py), built now from
    <project>/design/, with the notes left on it. BadInput says why it can't be built."""
    if os.path.lexists(project / 'design') and not design_page.inside(project):
        raise BadInput("design/ leads out of the project, so the viewer doesn't serve it. "
                       "Move the design folder into the project")
    try:
        model = scene(project).get('model', True)
    except (BadInput, OSError):
        model = not has_design(project)        # the 3D page says what's wrong with it
    page = design_page.build(project, served=True, notes_dir=project / 'notes', model=model,
                             research=has_research(project))[0]
    return page


def has_design(project):
    """A design/ folder in the project: the page of a part made from scratch."""
    return os.path.isdir(project / 'design') and not (project / 'design').is_symlink()


def research_files(folder):
    """BadInput unless spec.md and sources.md are plain files in folder, and cameras.json too when it's
    there: a project from elsewhere could put a link to one of the person's files in their place."""
    for name in ('spec.md', 'sources.md', 'cameras.json'):
        f = folder / name
        if name == 'cameras.json' and not os.path.lexists(f):
            continue
        if not os.path.lexists(f):
            raise BadInput('%s not found in %s' % (name, folder))
        if not plain(f):
            raise BadInput("%s isn't a plain file (a link or a FIFO, say), so the viewer doesn't read it" % name)


def research_json(project):
    """GET /research.json (D8, D14 and D25 of the research viewer's plan): cameras.json, and each part
    in spec.md with its status (confirmed when, the model changed since, differences open then), its
    checks, each photo's pose, match and check with which of them are stale, its renders and its
    notes; each picture's tracing (traced); and the notes left in the 3D viewer. The research page asks for it every few seconds and fetches itself again when it changes.
    {"research": false} with no research."""
    folder = research_folder(project)
    if folder is None or not os.path.lexists(folder / 'spec.md'):
        return {'research': False}
    research_files(folder)
    try:
        cameras = research_page.load_cameras(str(folder))
    except OSError:
        raise BadInput("research/cameras.json can't be read")
    except (ValueError, RecursionError) as e:
        raise BadInput('research/cameras.json: %s' % e)
    try:
        parts, traced = research_page.page_and_data(str(folder), served=True, notes_dir=project / 'notes')[3:]
    except (OSError, UnicodeDecodeError):
        raise BadInput("research/spec.md or sources.md can't be read")
    # The notes left in the 3D viewer show on the page too: a new one or a new answer fetches it again.
    model = [{'name': x['name'], 'waiting': x['waiting'], 'answers': len(x['answers'])}
             for x in research_page.notes_of(str(folder), project / 'notes', key='model')]
    return {'research': True, 'cameras': cameras, 'parts': parts, 'traced': traced, 'model_notes': model}


def research_parts(project):
    """{part id: name} from research/spec.md's Parts; {} with no research."""
    folder = research_folder(project)
    if folder is None or not os.path.lexists(folder / 'spec.md'):
        return {}
    if not plain(folder / 'spec.md'):
        raise BadInput("spec.md isn't a plain file (a link or a FIFO, say), so the viewer doesn't read it")
    try:
        spec = research_page.parse(customize.read_plain(folder / 'spec.md'))
    except (OSError, ValueError):      # ValueError: not UTF-8 text
        raise BadInput("research/spec.md can't be read")
    return {p['id']: p.get('name', '') for p in spec[1].get('Parts', {'entries': []})['entries']}


RESEARCH_ON = ('photo', 'render', 'paper', 'note', 'decal')       # what a research picture note was drawn on
RESEARCH_MODE = ('side', 'over', 'lines', 'photo')    # the model beside the photo, over it, the photo's lines, or the photo alone
RESEARCH_PAPER = ('blank', 'grid', 'render', 'photo')
BROKEN = 'the note was broken. Tell your agent.'


def research_block(project, block, picture, parts=None):
    """A research note's "research" block (D3 of the research viewer's plan), checked: its part is one
    in spec.md or null, the rest from their lists, its file inside research/. A word note's keeps the
    part only. parts: spec.md's parts as already read, so one note reads it once."""
    if not isinstance(block, dict):
        raise BadInput(BROKEN)
    part = block.get('part')
    if part is not None:
        parts = research_parts(project) if parts is None else parts
        if not isinstance(part, str) or part not in parts:
            raise BadInput("%s isn't a part in research/spec.md, so the note wasn't saved. Reload the "
                           "page and try again." % one_line(str(part))[:40])
    if not picture:
        return {'part': part}
    out = {'part': part}
    on = block.get('on')
    if on not in RESEARCH_ON:
        raise BadInput(BROKEN)
    out['on'] = on
    if on == 'note':
        out['note'] = drawn_on_note(project, block.get('note'))
        return out
    if on == 'decal':
        rel = block.get('file')
        f = decal_file(project, rel)
        if f is None or not f.is_file():
            raise BadInput("the picture the note was drawn on isn't in the decals folder, so the note wasn't "
                           "saved. Reload the page and try again.")
        out['file'] = rel
        return out
    for key, among in (('mode', RESEARCH_MODE), ('paper', RESEARCH_PAPER)):
        if key in block:
            if block[key] not in among:
                raise BadInput(BROKEN)
            out[key] = block[key]
    if on == 'paper' and 'paper' not in out:
        raise BadInput(BROKEN)
    if 'file' in block or on != 'paper':
        out['file'] = research_note_file(project, block.get('file'))
    if 'camera' in block:
        if not isinstance(block['camera'], dict):
            raise BadInput(BROKEN)
        out['camera'] = block['camera']
    return out


def drawn_on_note(project, name):
    """The name of the earlier note whose picture a note was drawn on (on: "note"), checked: a note's
    name with its picture in notes/; else BadInput."""
    if not isinstance(name, str) or note_picture(project, name) is None:
        raise BadInput("the note the picture was drawn on isn't in the notes folder, so the note wasn't "
                       "saved. Reload the page and try again.")
    return name


def research_note_file(project, rel):
    """The file a research note was drawn on, as a path inside research/; BadInput for one outside."""
    folder = research_folder(project)
    f = research_file(project, rel) if rel else None      # only a picture the page can show
    if f is None or not f.is_file():
        raise BadInput("the picture the note was drawn on isn't in the research folder, so the note "
                       "wasn't saved. Reload the page and try again.")
    return f.relative_to(folder).as_posix()


DESIGN_ON = ('photo', 'paper', 'note')                   # what a design page note was drawn on: a picture of the page, or paper
DESIGN_PAPER = ('blank', 'grid', 'photo')


def design_block(project, block, picture):
    """A design page note's "design" block (tools/design_page.py), checked: what it was drawn on, from
    its list, and the picture inside design/from-you/ or design/sketches/. A word note's is empty."""
    if not isinstance(block, dict):
        raise BadInput(BROKEN)
    if not picture:
        return {}
    on = block.get('on')
    if on not in DESIGN_ON:
        raise BadInput(BROKEN)
    out = {'on': on}
    if on == 'note':
        out['note'] = drawn_on_note(project, block.get('note'))
        return out
    if on == 'paper':
        if block.get('paper') not in DESIGN_PAPER:
            raise BadInput(BROKEN)
        out['paper'] = block['paper']
    if 'file' in block or on != 'paper' or out.get('paper') == 'photo':
        rel = block.get('file')
        f = design_file(project, rel) if isinstance(rel, str) else None
        if f is None or not f.is_file():
            raise BadInput("the picture the note was drawn on isn't on the design page, so the note wasn't "
                           "saved. Reload the page and try again.")
        out['file'] = rel
    return out


def research_word_note(project, note):
    """A research note with no picture (D3): the block's words, Confirm, or Tell my agent. Written
    as /customize/tell writes its note, .json only."""
    text = note.get('text', '')
    confirm = note.get('confirm', False)
    checks = note.get('checks')
    if not isinstance(text, str) or not isinstance(confirm, bool):
        raise BadInput(BROKEN)
    if 'design' in note:
        if 'research' in note or confirm or checks is not None:
            raise BadInput(BROKEN)
        if not text.strip():
            raise BadInput('the note has no words. Write some first.')
        return customize.write_note(project, {'kind': 'design', 'text': text,
                                              'design': design_block(project, note['design'], False)})
    block = note.get('research')
    parts = research_parts(project) if isinstance(block, dict) and block.get('part') is not None else {}
    research = research_block(project, block, False, parts)
    out = {'kind': 'research'}
    if confirm:
        part = research['part']
        if part is None:
            raise BadInput(BROKEN)
        said = ['Confirmed %s %s' % (part, parts[part])]
        if checks is not None:
            if not (isinstance(checks, dict) and set(checks) == {'passed', 'of', 'open'}
                    and all(type(v) is int and v >= 0 for v in checks.values())
                    and checks['passed'] <= checks['of']):
                raise BadInput(BROKEN)
            said.append('Photos passed %d of %d; %d difference%s open' % (
                checks['passed'], checks['of'], checks['open'], '' if checks['open'] == 1 else 's'))
        if text.strip():
            said.append(text.strip())
        out['text'] = '. '.join(s.rstrip() for s in said)
        out['confirm'] = True
        if checks is not None:
            out['checks'] = checks
    elif not text.strip():
        raise BadInput('the note has no words. Write some first.')
    else:
        out['text'] = text
    out['research'] = research
    return customize.write_note(project, out)


def whole_text(x):
    """x with every half of a surrogate pair (an emoji cut in two) as "?": no file can hold one, and a
    note is not lost for it."""
    return json.loads(json.dumps(x, ensure_ascii=False).encode('utf-8', 'replace'))


def save_note(project, body, shown=None):
    """Writes the note's PNG, SVG and JSON into notes/ and returns the JSON's path. shown: the
    Customizer's values of the model on screen, when it shows a preview (D18 of the plan). A note
    from the research page carries a "research" block: with no PNG it is a word note, .json only."""
    try:
        note = strict_json(body)
        words = isinstance(note, dict) and ('research' in note or 'design' in note) and 'png' not in note
        if not words:
            png = base64.b64decode(note.pop('png')[len(PNG_START):], validate=True) \
                if note.get('png', '').startswith(PNG_START) else None
            svg = note.pop('svg', '')
            svg = whole_text(svg)
        note = whole_text(note)
    except (ValueError, binascii.Error, AttributeError, RecursionError) as e:   # RecursionError: nested too deep
        raise BadInput('the picture data was broken (%s). Try again.' % e)
    if words:
        return research_word_note(project, note)
    if not png or not png.startswith(b'\x89PNG'):
        raise BadInput('the picture was missing. Try again.')
    if not isinstance(svg, str) or not svg.lstrip().startswith('<svg'):
        raise BadInput('the marks were missing. Try again.')
    if 'research' in note and 'design' in note:
        raise BadInput(BROKEN)
    if 'design' in note:
        if not isinstance(note.get('text', ''), str):
            raise BadInput(BROKEN)
        note['design'] = design_block(project, note['design'], True)
        note.pop('customizer_values', None)
        note.pop('customizer_changed', None)
        shown = None                 # drawn on a picture or paper: no Customizer preview in it
    if 'research' in note:
        if not isinstance(note.get('text', ''), str):
            raise BadInput(BROKEN)
        note['research'] = research_block(project, note['research'], True)
        note.pop('customizer_values', None)
        note.pop('customizer_changed', None)
        shown = None                 # drawn on a photo, a render or paper: no Customizer preview in it
    # Every field is checked before a name is claimed, so a broken note leaves no picture behind.
    if 'customizer_values' in note:
        shown = note.pop('customizer_values')
        if shown is not None and not isinstance(shown, dict):
            raise BadInput('the note was broken. Tell your agent.')
    if not isinstance(note.get('customizer_changed', {}), (dict, type(None))):
        raise BadInput('the note was broken. Tell your agent.')
    if not note.get('customizer_changed'):
        note.pop('customizer_changed', None)
    folder = project / 'notes'
    name = customize.claim(folder, datetime.now().strftime('%Y-%m-%d_%H%M%S'))  # never a shared name
    try:
        customize.write_new(folder / (name + '.png'), png)
        customize.write_new(folder / (name + '.svg'), svg)
    except OSError:
        os.remove(folder / (name + '.claim'))
        raise
    note['picture'] = name + '.png'
    note['marks_svg'] = name + '.svg'
    # The page names the values of the scene it shows (the scene's own customizer_values, taken above):
    # a view locked by marks keeps its scene while newer previews come in. A page that names none (an
    # older one) gets the server's newest.
    if shown is not None:
        note['customizer_values'] = shown
        note['customizer_text'] = ('The model in this picture is a Customizer preview, built with '
                                   'customizer_values, not the saved parts.')
    # The JSON goes last, so whoever sees it (--next-note) sees it whole.
    return customize.finish_note(folder, name, note)


def no_constant(name):
    raise ValueError('%s is not a number JSON allows' % name)


def strict_json(body):
    """json.loads without NaN and Infinity: Python takes them, but a note holding one is no JSON to a
    stricter reader (a browser's JSON.parse, Node)."""
    return json.loads(body, parse_constant=no_constant)


_told_lock = threading.Lock()
_tell_lock = threading.Lock()


def read_told(project):
    """The messages the page has opened by itself in this project: {name: value}, both strings."""
    try:
        told = json.loads(customize.read_plain(project / 'notes' / '.told.json'))
    except (OSError, ValueError, RecursionError):
        return {}
    return told if isinstance(told, dict) else {}


def add_told(project, body):
    """Adds {name: value} pairs (short strings) to notes/.told.json and returns the whole of it."""
    try:
        new = strict_json(body)
    except (ValueError, RecursionError):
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
        customize.write_part(part, json.dumps(told, indent=1, ensure_ascii=False) + '\n')
        os.replace(part, folder / '.told.json')
    return told


NOTE_NAME = re.compile(r'^(\d{4}-\d\d-\d\d_\d{6})(?:_(\d+))?$')
PLAIN_NAME = re.compile(r'^[A-Za-z0-9_.-]+\Z')
ANSWER = re.compile(r'\.answer(?:-\d+)?\.json\Z')     # NAME.answer.json, NAME.answer-2.json: the agent's answers


def note_files(folder):
    """The notes' JSONs in folder, oldest first. The viewer names its notes by the date, so only
    names of letters, digits, "_", "-" and "." count: a name with spaces, brackets or a line break,
    printed, could pass for a note's kind or a line of its own. Never .told.json or another hidden
    file, nor the agent's answers (write_answer)."""
    def order(p):                        # 2026-12-09_101500_10 after _2, not before it
        m = NOTE_NAME.match(p.stem)
        return (m[1], int(m[2] or 1)) if m else (p.stem, 0)
    return sorted((p for p in folder.glob('*.json') if not p.name.startswith('.') and PLAIN_NAME.match(p.name)
                   and not ANSWER.search(p.name) and plain(p)), key=order)


def write_answer(project, name, text):
    """--answer NAME: the agent's answer to notes/NAME.json, as notes/NAME.answer.json ({"time",
    "text"}), for the research page to show under the note (D4 of the research viewer's plan). A
    second answer is NAME.answer-2.json, and so on: none is ever written over. Returns its path.
    Each answer carries the mark a note does, made for its own name (customize.finish_note), so the
    page tells this computer's answers from ones that came with a project (customize.made_here)."""
    folder = project / 'notes'
    if not NOTE_NAME.fullmatch(name):
        raise BadInput("%s isn't a note's name (one such as 2026-12-18_101500), so no answer was written"
                       % one_line(name))
    if folder.is_symlink() or not plain(folder / (name + '.json')):
        raise BadInput('%s is not a note in %s' % (name, folder))
    answer = {'time': datetime.now().isoformat(timespec='seconds'), 'text': text}
    key = customize.note_key(make=True)
    n = 1
    while True:
        stem = '%s.answer%s' % (name, '' if n == 1 else '-%d' % n)
        f = folder / (stem + '.json')
        signed = key and customize.signed_text(folder, stem, answer)
        out = {**answer, customize.MARK: customize.mark(key, signed)} if signed else answer
        try:
            customize.write_new(f, customize.note_text(out))
            return f
        except FileExistsError:
            n += 1


def plain(p):
    """True when p is a plain file itself, not a link, a FIFO or a device."""
    try:
        return stat.S_ISREG(os.lstat(p).st_mode)
    except OSError:
        return False


def start_had(project):
    """Starts notes/.had, the list of notes handed out, with the notes already there, if it isn't
    there yet. The server calls it when it starts, so a note saved before the agent's first
    --next-note still counts as new. Made while a server runs (notes/ was deleted, say), it counts
    as had only the notes older than that server, so none it wrote since is lost."""
    folder = project / 'notes'
    if folder.is_symlink():
        raise BadInput("%s is a link, so the viewer doesn't keep notes there: the project may have come "
                       "with it. Move it away and run this again" % folder)
    try:
        folder.mkdir(exist_ok=True)
    except FileExistsError:           # a file, or a link, where the folder should be
        raise BadInput("%s isn't a folder, so the viewer can't keep notes there. Move it away and run "
                       "this again" % folder)
    except OSError as e:              # a folder the person can't write in, say
        raise BadInput("the viewer can't make %s (%s). Fix that and run this again" % (folder, e.strerror or e))
    try:
        had_file = seed_had(project, folder)
        read_names(folder)      # .read starts with what .had lists now, before anything new is handed out
        return had_file
    except OSError as e:
        raise BadInput("the viewer can't start its list of notes in %s (%s). Fix that and run this again"
                       % (folder, e.strerror or e))


def seed_had(project, folder):
    """start_had's work, once notes/ is there."""
    had_file = folder / '.had'
    if os.path.lexists(had_file):     # one that isn't a plain file: hand_out says so
        return had_file
    since = [os.lstat(f).st_mtime for f in server_files(project) if server_pid_alive(f)]
    old = [f for f in note_files(folder) if not since or f.stat().st_mtime < min(since)]
    # Written whole beside it, then linked in: two starters never both seed it, and a watcher never
    # reads it half written.
    part = folder / ('.had.part-%d-%d' % (os.getpid(), threading.get_ident()))
    customize.write_part(part, ''.join(f.name + '\n' for f in old))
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


def open_had(had_file):
    """notes/.had, open to read and add to; never through a link, which could aim the names it
    adds at one of the person's files."""
    bad = BadInput("%s isn't a plain file, and the viewer only makes plain ones: the project may have "
                   "come with it. Delete it and run this again" % had_file)
    try:
        fd = os.open(had_file, os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))
    except FileNotFoundError:          # hand_out makes it again
        raise
    except OSError as e:
        if e.errno in (errno.ELOOP, errno.EISDIR):    # a link, which O_NOFOLLOW refuses, or a folder
            raise bad
        raise BadInput("the viewer can't open %s (%s). Fix that and run this again" % (had_file, e.strerror or e))
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode):   # a FIFO, say: checked before Python wraps it, which a FIFO breaks
        os.close(fd)
        raise bad
    if st.st_size > customize.NOTE_TEXT_MAX:    # some 300,000 notes' names: not one the viewer wrote
        os.close(fd)
        raise BadInput('%s is too big for a list of notes; delete it and run this again' % had_file)
    return open(fd, 'r+', encoding='utf-8', errors='replace')   # names only; others never match one


def hand_out(had_file, show, many=None):
    """One look at notes/: calls show(path) for each note not handed out before, oldest first (or
    many(paths) once, for them all), then marks them handed out. If the process dies in between,
    the note comes again rather than never. Returns the new notes."""
    folder = had_file.parent
    try:
        f = open_had(had_file)
    except FileNotFoundError:          # the person deleted notes/ while the agent listened
        start_had(folder.parent)
        f = open_had(had_file)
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
# Said of a note the viewer on this computer didn't write (customize.made_here): one that came with
# the project, or was changed since. The skill: it's a suggestion, not the person's word.
NOT_HERE = 'not made on this computer: show the person and ask first'


def note_line(project, path):
    """A note as one line for --watch: "note notes/NAME.json (KIND): SUMMARY", with NOT_HERE after
    the kind for a note not made here. The agent reads the JSON for the rest. A note that came with
    a project can hold anything: one this can't make a line of still gets one, with NOT_HERE."""
    try:
        return one_note_line(project, path)
    except Exception:
        return "note %s (note, %s): can't be read; open the file" % (note_name(project, path), NOT_HERE)


def one_line(s):
    """s on one line of printable characters: a line break, an escape code or a mark that turns
    the text around could make a note's words pass for a line of their own."""
    return ' '.join(''.join(c if c.isprintable() else ' ' for c in s).split())


def note_name(project, path):
    try:
        return path.relative_to(project).as_posix()
    except ValueError:
        return str(path)


def one_note_line(project, path):
    try:
        note = json.loads(customize.read_plain(path))
    except (OSError, ValueError, RecursionError):
        note = None
    research = note.get('research') if isinstance(note, dict) else None
    design = note.get('design') if isinstance(note, dict) else None
    if isinstance(design, dict):
        research = design                  # read as a research note's block, with its own kind
    if not isinstance(note, dict):
        kind, said = 'note', "can't be read; open the file"
    elif note.get('picture'):
        kind = ('picture' if not isinstance(research, dict) else
                design_kind(design) if isinstance(design, dict) else research_kind(research))
        marks = note.get('marks')
        marks = [m for m in marks if isinstance(m, dict)] if isinstance(marks, list) else []
        words = next((str(m.get('text')) for m in marks if m.get('type') == 'text' and m.get('text')), '')
        if isinstance(research, dict) and note.get('text'):
            words = str(note['text'])      # the note box's words, before a text mark's
        types = sorted({str(m.get('type')) for m in marks})
        said = ('%d mark%s (%s)' % (len(marks), '' if len(marks) == 1 else 's', ', '.join(types)) if marks
                else 'a picture with no marks') + (': "%s"' % words if words else '')
    elif isinstance(design, dict):
        kind, said = design_kind(design), str(note.get('text') or '')
    elif isinstance(research, dict):
        kind = research_kind(research) + (', confirm' if note.get('confirm') is True else '')
        said = str(note.get('text') or '')
    else:
        kind = str(note.get('kind') or 'note')
        if not re.fullmatch(r'[\w.-]{1,40}', kind):   # the viewer's kinds are single words; any other
            kind = 'note'                               # could carry a line break or fake the line
        said = str(note.get('text') or note.get('what_to_do') or '')
    said = one_line(said)
    if len(said) > SUMMARY_MAX:
        said = said[:SUMMARY_MAX - 1] + '…'
    if not customize.made_here(path):
        kind += ', ' + NOT_HERE
    return 'note %s (%s): %s' % (note_name(project, path), kind, said)


def research_kind(research):
    """A research note's kind on its --watch line: "research, P09, photo S15-01.jpg". Only names
    that can't fake the line show: no brackets, colons or line breaks."""
    kind = ['research']
    part = research.get('part')
    if isinstance(part, str) and re.fullmatch(r'[\w.-]{1,40}', part):
        kind.append(part)
    on = research.get('on')
    if on in RESEARCH_ON:
        what = [on] + ([research['paper']] if on == 'paper' and research.get('paper') in RESEARCH_PAPER else [])
        name = posixpath.basename(research['file']) if isinstance(research.get('file'), str) else ''
        if on == 'note':
            name = research['note'] if isinstance(research.get('note'), str) else ''
        if re.fullmatch(r'[\w .,+-]{1,80}', name):
            what.append(name)
        kind.append(' '.join(what))
    return ', '.join(kind)


def design_kind(design):
    """A design page note's kind on its --watch line: "design, photo sketches/01-side.png" or
    "design, paper blank". As research_kind, only names that can't fake the line show."""
    kind = ['design']
    on = design.get('on')
    if on in DESIGN_ON:
        what = [on] + ([design['paper']] if on == 'paper' and design.get('paper') in DESIGN_PAPER else [])
        name = design['file'] if isinstance(design.get('file'), str) else ''
        if on == 'note':
            name = design['note'] if isinstance(design.get('note'), str) and NOTE_NAME.fullmatch(design['note']) else ''
        if re.fullmatch(r'(?:from-you|sketches)/[\w .,+-]{1,80}', name) or on == 'note' and name:
            what.append(name)
        kind.append(' '.join(what))
    return ', '.join(kind)


def unread(project):
    """The notes not handed out yet, oldest first, without handing them out (for the rounds and
    the page's badge). None when no viewer ever ran here (there's no notes/.had)."""
    folder = project / 'notes'
    if folder.is_symlink():            # start_had refuses it; nothing there is this project's
        return None
    try:
        # Read as hand_out reads it: bytes that aren't UTF-8 never match a note's name.
        had = set(customize.read_plain(folder / '.had', errors='replace').split())
    except OSError:
        return None
    return [p for p in note_files(folder) if p.name not in had]


READ_GRACE = 600     # seconds a handed-out note may wait for --read before the page's badge counts it


def age(p):
    """p's mtime, or now when it is gone (an agent deleted it while this ran)."""
    try:
        return p.stat().st_mtime
    except OSError:
        return time.time()


def read_names(folder):
    """The names in notes/.read, the notes the agent marked read with --read. A project from before
    .read (or one whose .read is gone) starts it from .had: what was handed out then counts as read."""
    f = folder / '.read'
    if not os.path.lexists(f):
        try:
            had = customize.read_plain(folder / '.had', errors='replace')
        except OSError:
            had = ''
        part = folder / ('.read.part-%d-%d' % (os.getpid(), threading.get_ident()))
        try:
            customize.write_part(part, had)
            try:
                os.link(part, f)            # whole at once, and never over one another process made
            except FileExistsError:
                pass
            except OSError:
                with contextlib.suppress(FileExistsError), open(f, 'x', encoding='utf-8') as out:
                    out.write(had)
        except OSError:
            return set(had.split())
        finally:
            with contextlib.suppress(OSError):
                part.unlink()
    try:
        return set(customize.read_plain(f, errors='replace').split())
    except OSError:
        return set()


def unconfirmed(project):
    """The notes a listener handed out that the agent hasn't marked read with --read, oldest first.
    [] when no viewer ever ran here."""
    folder = project / 'notes'
    if folder.is_symlink():
        return []
    try:
        had = set(customize.read_plain(folder / '.had', errors='replace').split())
    except OSError:
        return []
    done = read_names(folder)
    return [p for p in note_files(folder) if p.name in had and p.name not in done]


def unconfirmed_lines(project, skip=()):
    """The lines for the notes handed out but not marked read (but those named in skip), with the
    command that marks them."""
    late = [p for p in unconfirmed(project) if p.name not in skip]
    if not late:
        return []
    return (['viewer notes handed out but not marked read (%d); read each, then mark it:' % len(late)] +
            ['  ' + l for l in note_lines(project, late)] +
            ['mark them read with: %s %s' % (read_command(project), ' '.join(p.stem for p in late))])


def read_command(project):
    """The --read command, without the notes' names."""
    return unread_command(project)[:-len('--unread')] + '--read'


def mark_read(project, names):
    """--read: adds the named notes (NAME, NAME.json or a path to one) to notes/.read. Returns the
    names marked; a name that is no note here stops it, before any is marked."""
    folder = project / 'notes'
    known = {p.stem: p.name for p in note_files(folder)}
    picked = []
    for n in names:
        stem = Path(n).name
        stem = stem[:-5] if stem.endswith('.json') else stem
        if stem not in known:
            raise BadInput('%s is not a note in %s' % (n, folder))
        picked.append(known[stem])
    done = read_names(folder)
    add = [n for n in dict.fromkeys(picked) if n not in done]
    if add:
        f = open_had(folder / '.read')
        with f, locked(f):
            f.seek(0, os.SEEK_END)
            f.write(''.join(n + '\n' for n in add))
    return picked


def superseded(paths):
    """The Customizer's automatic values notes, which version 1.1 and older wrote, that a later one for
    the same design replaces: the person moved on from those values. Only the newest of each design's
    still matters. Only notes made here count: one from elsewhere keeps its own line, so the agent
    asks about it."""
    newest, old = {}, set()
    for p in paths:
        try:
            n = json.loads(customize.read_plain(p))
        except (OSError, ValueError, RecursionError):
            continue
        if isinstance(n, dict) and n.get('kind') == 'customizer' and 'values' in n and not n.get('asked') \
                and not n.get('error') and customize.made_here(p):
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
                d = json.loads(customize.read_plain(p)).get('design')
            except (OSError, ValueError, AttributeError, RecursionError):
                d = None
            folded.setdefault(one_line(str(d)), []).append(p)
        else:
            lines.append(note_line(project, p))
    for d, ps in folded.items():
        lines.append('%d older values note%s for %s, superseded by a newer one (%s)' % (
            len(ps), '' if len(ps) == 1 else 's', d, ', '.join(p.name for p in ps)))
    return lines


def unread_prompt(project):
    """What the person pastes into an agent's chat: words they can read, not a command to run. The
    skill it names says how each agent reads the notes and keeps listening for more."""
    return ('Use the cad-apprentice-viewer skill: read my notes in the 3D viewer for the project in %s, '
            'and keep listening for new ones.' % Path(project).resolve())


def unread_command(project):
    """The command that hands the notes out, as the person pastes it into any agent's chat."""
    if os.name == 'nt':
        return 'python "%s" "%s" --unread' % (Path(__file__).resolve(), Path(project).resolve())
    return 'python3 %s %s --unread' % (shlex.quote(str(Path(__file__).resolve())), shlex.quote(str(Path(project).resolve())))


SKIP = {'node_modules', 'out', 'stl', 'notes', '__pycache__', 'venv'}


def breaks_line(s):
    """True when s holds a line break or another control character: the agent reads each line this
    prints, and such a name could make one look like a note's. Emoji, accents and a no-break space are
    fine (str.isprintable() refuses some of those, and on Python 3.9 any emoji newer than its tables)."""
    return any(unicodedata.category(c) in ('Cc', 'Zl', 'Zp') for c in s)


def printable(folder):
    """Stops when the folder's path holds a line break or another control character (breaks_line)."""
    if breaks_line(str(folder)):
        raise SystemExit("the path %r has a line break or another control character, so the viewer "
                         "doesn't report on it. Rename the folder and run this again" % str(folder))


def viewer_projects(root, depth=4):
    """The projects in root where a viewer has run (they have notes/.had), root itself first, then
    the nearer ones: up to depth folders down, past hidden folders and the kit's own output ones."""
    found, level = [], [Path(root)]
    for _ in range(depth + 1):
        deeper = []
        for d in level:
            try:
                # A linked notes/ isn't the project's. A .had that isn't a plain file still counts,
                # so --unread says what is wrong with it.
                if not (d / 'notes').is_symlink() and os.path.lexists(d / 'notes' / '.had'):
                    found.append(d)      # a project's own subfolders are its, never another project
                    continue
                # A name with a line break could print a line that looks like a note's.
                deeper += sorted(p for p in d.iterdir() if p.is_dir() and not p.is_symlink()
                                 and not p.name.startswith('.') and p.name not in SKIP
                                 and not breaks_line(p.name))
            except OSError:
                continue
        level = deeper
    return found


def print_unread(project):
    """--unread for one project: its notes' lines, handed out, then whether a viewer still runs."""
    new = hand_out(start_had(project), None, many=lambda ps: print('\n'.join(note_lines(project, ps)), flush=True))
    late = unconfirmed_lines(project, skip={p.name for p in new})
    if not new and not late:
        print('no new note', flush=True)
    for line in late:
        print(line, flush=True)
    if new:
        print('mark them read once you have acted on them: %s %s' % (read_command(project), ' '.join(p.stem for p in new)),
              flush=True)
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
        'saved parameter values, rebuild results. At the start of each turn, before anything else, run:',
        '',
        '    ' + unread_command(folder),
        '',
        'and act on each note it prints, then mark it read with the command it prints. "no new note" means there is none. A line starting with '
        '"stopped:" means no viewer is open for that project; when the design work is done, '
        'take this block out.',
        REMEMBER_END])


def remember_in(file, folder):
    """Writes the --unread reminder into file (made if missing), in place of an old one; the rest of
    the file stays as it was: its line endings and its permissions too. Returns the file's path."""
    f = Path(file).expanduser()
    f = f.parent.resolve() / f.name          # FILE itself isn't resolved: a link there isn't followed
    try:
        text = customize.read_plain(f)
    except FileNotFoundError:
        text = ''
    except UnicodeDecodeError:
        raise OSError('%s is not UTF-8 text' % f)
    except OSError as e:
        if not refused(e):
            raise
        # A project from elsewhere can ship AGENTS.md as a link to one of the person's own files.
        raise OSError("%s is a link, a FIFO or a file over 8 MB, so the reminder isn't written into it" % f)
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
    customize.write_part(part, text)
    if f.exists():
        shutil.copymode(f, part)
    os.replace(part, f)
    return f


def round_report(project):
    """For a round's last lines: the notes the agent hasn't had, listed but not handed out (the
    viewer runs rounds itself, and their log isn't the agent's), then the ones a listener handed out
    that the agent hasn't marked read: a listener whose output nobody reads (started with & or into
    a file) took them, and this may be the only place they show. [] when there are none."""
    try:
        project = Path(project)
        new = unread(project)
        lines = []
        if new:
            lines += (['viewer notes your agent hasn\'t had (%d):' % len(new)] +
                      ['  ' + l for l in note_lines(project, new)] +
                      ['take them with: %s' % unread_command(project)])
        lines += unconfirmed_lines(project)
        return lines
    except Exception as e:  # noqa: BLE001 - never fails a round
        return ['viewer notes not checked: %s' % e]


def server_files(project):
    """notes/.server-<pid>, plain files only: a link or a folder by that name came from elsewhere."""
    def plain(f):
        try:
            return stat.S_ISREG(os.lstat(f).st_mode)
        except OSError:
            return False
    return sorted(f for f in (project / 'notes').glob('.server-*') if plain(f))


def project_key(project):
    """A short name for the project's folder, which /alive answers with."""
    return hashlib.sha1(str(Path(project).resolve()).encode()).hexdigest()[:12]


# /alive is asked of 127.0.0.1 directly: an http_proxy setting would send it to the proxy.
LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def mine(pid):
    """Whether pid runs as this person: the system refuses os.kill(pid, 0) for another user's."""
    if os.name == 'nt':
        return customize.alive(pid)
    try:
        os.kill(pid, 0)
    except (OSError, OverflowError):
        return False
    return True


def live_servers(project, timeout=2.0):
    """The viewer servers running for project, as their notes/.server-<pid> files. A file is left
    behind, and deleted, when its process is gone, when its port refuses (a killed server whose pid
    came back as another program), when another process answers there, or when the answer is
    garbled. A slow answer keeps the file when the pid is the person's own: a server mustn't drop out
    of --watch over one slow check, and a file a project brought can't name another user's process."""
    live = []
    for f in server_files(project):
        try:
            pid = int(f.name.rsplit('-', 1)[1])
            port = int(customize.read_plain(f, 100).split()[0])
        except (OSError, ValueError, IndexError):
            pid = port = None
        ok = False
        if pid and port and customize.alive(pid):
            try:
                with LOCAL.open('http://127.0.0.1:%d/alive' % port, timeout=timeout) as r:
                    ok = json.loads(r.read()).get('pid') == pid
            except urllib.error.HTTPError:
                ok = False             # some other server took the port: not a viewer
            except urllib.error.URLError as e:
                ok = isinstance(e.reason, (socket.timeout, TimeoutError)) and mine(pid)
            except (socket.timeout, TimeoutError):
                ok = mine(pid)         # slow to answer: count it if the pid runs as this person
            except Exception:
                ok = False             # refused, or a garbled answer: no viewer sends one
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
    write_marker(f, port)
    return f


def write_marker(f, port):
    part = f.with_name('.server.%d.part' % os.getpid())   # not .server-*: --watch would take it for one
    customize.write_part(part, '%d\n' % port)
    os.replace(part, f)              # whole at once: --watch never reads it empty and deletes it


def netloc(url):
    """The host and port in url, '' when it's no address ("http://[x")."""
    try:
        return urlsplit(url).netloc
    except ValueError:
        return ''


class Handler(SimpleHTTPRequestHandler):
    project = None      # set by make_server
    customizer = None   # set by make_server
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, '.js': 'text/javascript', '.mjs': 'text/javascript', '.wasm': 'application/wasm'}

    timeout = 30        # a request that stops sending mid-body gives up its thread, not hold it forever

    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(HERE), **kw)

    def ours(self):
        """Only pages on this server may use it: a site that renames itself to 127.0.0.1 (DNS
        rebinding) sends its own Host, and another site's request sends its own Origin."""
        mine = self.mine()
        origin = self.headers.get('Origin')
        if self.headers.get('Host') not in mine or (origin and netloc(origin) not in mine):
            self.send_json(403, {'error': 'only pages on this server may use it'})
            return False
        return True

    def readable_path(self):
        try:
            urlsplit(self.path)
            return True
        except ValueError:              # "GET http://[x"
            self.send_error(400)
            return False

    def mine(self):
        port = self.server.server_address[1]
        return {'127.0.0.1:%d' % port, 'localhost:%d' % port}

    def own_page(self, typed=False):
        """The request came from one of this server's pages (typed: or from the address bar). A browser
        too old to send Sec-Fetch-Site still sends the page it came from in Referer; a request with
        neither, from a script on this computer, is let through as before."""
        site = self.headers.get('Sec-Fetch-Site')
        if site is not None:
            return site == 'same-origin' or (typed and site == 'none')
        ref = self.headers.get('Referer')
        return not ref or netloc(ref) in self.mine()

    def setup(self):
        super().setup()
        self.before = self.server.last_request
        self.server.last_request = time.monotonic()

    def list_directory(self, path):
        self.send_error(404)     # no folder listings, in vendor/ either

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        try:
            path = urlsplit(getattr(self, 'path', '')).path
        except ValueError:              # "GET http://[x": no path urlsplit can read, so no worker
            path = ''
        worker = path == '/step-worker.js'
        # A decal's picture: chosen by the file do_GET serves, not by the path as sent (/x%2f..%2fproject/…).
        picture = self.__dict__.pop('serving', None) in PICTURE_TYPES
        self.send_header('Content-Security-Policy',
                         WORKER_POLICY if worker else DECAL_POLICY if picture else POLICY)
        self.send_header('X-Content-Type-Options', 'nosniff')   # a file runs only as what it says it is
        super().end_headers()

    def send_json(self, code, data, headers=()):
        body = json.dumps(data).encode()
        self.send_response(code)
        for k, v in headers:
            self.send_header(k, v)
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
        if not self.readable_path():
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
                return self.send_json(500, {'error': str(e)}, self.old())
            except OSError as e:         # the path is for the log; the page gets the words
                print("can't read the project: %s" % e, file=sys.stderr, flush=True)
                return self.send_json(500, {'error': "a project file can't be read (the viewer's log says which)"}, self.old())
            if self.customizer:
                saved = json.loads(json.dumps({k: data[k] for k in customize.TABLE_KEYS if k in data}))
                before = list(saved_paths(data.get('parts') or []))
                self.customizer.swap(data)
                if data.get('preview'):
                    for p, kept_as in before:  # a color picked in a preview is kept for the saved part
                        p['saved_as'] = kept_as
                    try:
                        check_table(data, 'the preview')
                    except BadInput as e:
                        # Only the preview's table is wrong: the parts pose by view.json's, or stay
                        # where they are drawn when that doesn't fit the preview's parts either.
                        print('the preview\'s joint table: %s' % e, file=sys.stderr, flush=True)
                        for k in customize.TABLE_KEYS:
                            data.pop(k, None)
                        data.update(saved)
                        try:
                            check_table(data, 'the preview')
                        except BadInput:
                            for k in customize.TABLE_KEYS:
                                data.pop(k, None)
            # The page shows a banner while this server's own code is older than the kit's.
            return self.send_json(200, data, self.old())
        if path == '/customize.json':
            # Reading it can start the worker (--params): only this server's own pages may.
            if not self.own_page(typed=True):
                return self.send_json(403, {'error': "only this viewer's own pages may do that"})
            if not self.customizer:
                return self.send_json(200, {'available': False, 'why': 'no Customizer on this server'})
            return self.send_json(200, self.customizer.status())
        if path == '/told.json':
            return self.send_json(200, read_told(self.project))
        if path == '/driver-state':
            # The page can't tell a driver that is switched off from one that is on but not answering:
            # both fail to load. Only this computer can. Asking can write a note, so only this
            # viewer's own pages may.
            if not self.own_page(typed=True):
                return self.send_json(403, {'error': "only this viewer's own pages may do that"})
            state = driver_state()
            if state != 'hung':
                self.server.driver_hung_at = None         # a later hang is told again
                return self.send_json(200, {'state': state})
            since = self.tell_driver_hung()
            # The agent gets DRIVER_GRACE seconds to deal with it before the page tells the person.
            return self.send_json(200, {'state': 'hung', 'since': str(int(since)),
                                        'waiting': time.time() - since < DRIVER_GRACE})
        if path == '/notes-status':
            # The page's badge: notes no agent has taken yet.
            # Then the ones a listener took that no agent marked read for READ_GRACE seconds: a
            # listener whose output nobody reads took them.
            now = time.time()
            new = (unread(self.project) or []) + [
                p for p in unconfirmed(self.project) if now - age(p) >= READ_GRACE]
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
        if path in ('/research', '/design'):
            if unquote(urlsplit(self.path).path) != path:
                return self.send_error(404)      # /research/ would load the import map's ./three/ from /research/three/
            what = path[1:]
            try:
                page = research_html(self.project) if what == 'research' else design_html(self.project)
                if page is None:                 # no research: a part made from scratch has the design page
                    return self.redirect('/design')
                page = page.encode('utf-8')
            except BadInput as e:
                return self.send_error(500, None, str(e))
            except Exception as e:      # a spec the page's builder chokes on: the log has the rest
                print("can't build the %s page: %r" % (what, e), file=sys.stderr, flush=True)
                return self.send_error(500, None, "the %s page can't be built (the viewer's log says why)" % what)
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(page)))
            self.end_headers()
            self.wfile.write(page)
            return
        if path == '/research.json':
            try:
                return self.send_json(200, research_json(self.project), self.old())
            except BadInput as e:
                return self.send_json(500, {'error': str(e)}, self.old())
            except Exception as e:      # as /research: the log has the rest
                print("can't read the research: %r" % e, file=sys.stderr, flush=True)
                return self.send_json(500, {'error': "the research page can't be built (the viewer's log says why)"}, self.old())
        if path == '/design.json':
            try:
                return self.send_json(200, design_page.state(self.project, self.project / 'notes'), self.old())
            except Exception as e:      # as /design: the log has the rest
                print("can't read the design: %r" % e, file=sys.stderr, flush=True)
                return self.send_json(500, {'error': "the design page can't be built (the viewer's log says why)"}, self.old())
        if path.startswith('/research/') or path.startswith('/notes/') or path.startswith('/design/'):
            if path.startswith('/research/'):
                rel = path[len('/research/'):]
                f = research_lines_data(self.project, rel) if rel.lower().endswith('.json') else research_file(self.project, rel)
            elif path.startswith('/design/'):
                f = design_file(self.project, path[len('/design/'):])
            else:
                name = path[len('/notes/'):]
                f = note_picture(self.project, name[:-4]) if name.endswith('.png') else None
            if f is None or not f.is_file():
                return self.send_error(404)
            data = f.read_bytes()
            self.send_response(200)
            self.serving = f.suffix.lower()          # end_headers picks the policy from it
            self.send_header('Content-Type', RESEARCH_TYPES.get(f.suffix.lower(), 'application/json'))
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if path.startswith('/project/'):
            rel = path[len('/project/'):]
            f = project_file(self.project, rel) or decal_file(self.project, rel)
            if f is None or not f.is_file():
                return self.send_error(404)
            data = f.read_bytes()
            self.send_response(200)
            self.serving = f.suffix.lower()          # end_headers picks the policy from it
            self.send_header('Content-Type', (MODELS.get(f.suffix.lower()) or (None, DECAL_TYPES[f.suffix.lower()]))[1])
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        # The page's own files and the offline copies; nothing else in this folder.
        if path.startswith('/vendor/'):
            return self.send_lib(path[len('/vendor/'):])
        # pins.js asks first, so with no offline copy the page goes straight to jsDelivr and the
        # browser's console shows no 404 that looks like a fault.
        if path.startswith('/vendor-has/'):
            return self.send_json(200, {'has': lib_file(path[len('/vendor-has/'):]) is not None})
        name = page_file(path)
        if not name:
            return self.send_error(404)
        if name == 'index.html':
            # Research or a design page and no model yet: the 3D page would have nothing to show.
            side = self.model_less()
            if side:
                return self.redirect(side)
        self.path = '/' + name
        super().do_GET()

    def redirect(self, where):
        self.send_response(302)
        self.send_header('Location', where)
        self.send_header('Content-Length', '0')
        self.end_headers()

    def model_less(self):
        """'/research' or '/design' when the project has that page and no model yet, else None."""
        try:
            data = scene(self.project)
        except (BadInput, OSError):
            return None
        if data.get('model') is not False:
            return None
        return '/research' if data.get('research') else '/design'


    def old(self):
        """The header that has the page say so, for an answer from a server older than its code."""
        return [('X-Server-Old', '1')] if self.server_old() else []

    def server_old(self):
        """The kit's code changed since this server started (an update, a branch switched): its page
        files are read when asked, so they can need a server it isn't. Tells the agent once, in a note."""
        changed = changed_code(self.server.__dict__.get('code') or {})
        if not changed:
            return False
        if self.own_page():
            self.tell_once('told_old', {
                'kind': 'server_old',
                'text': "The viewer's server started before the kit's viewer code changed (%s), so its page "
                        "may stop working." % ', '.join(changed),
                'what_to_do': 'See "When the kit changes under a running viewer" in the '
                              'cad-apprentice-viewer skill.'})
        return True

    def tell_once(self, what, note):
        """Writes the note once per run of this server. One that couldn't be written is tried again at the
        next look; the log says so once."""
        with _tell_lock:
            state = self.server.__dict__
            if state.get(what):
                return
            try:
                f = customize.write_note(self.project, note)
            except OSError as e:
                if not state.get(what + '_failed'):
                    print('%s: note not written: %s' % (note['kind'], e), flush=True)
                state[what + '_failed'] = True
                return
            state[what] = True
            print('note saved: %s' % f, flush=True)

    def tell_driver_hung(self):
        """Leaves the agent one note, once per hang, that the 3D mouse driver is not answering, and
        returns when that was first seen. The note carries no command: the viewer skill holds it, and
        asks the person first."""
        since = self.server.__dict__.get('driver_hung_at')
        if not since:
            since = self.server.driver_hung_at = time.time()
            self.server.told_hung = False
        self.tell_once('told_hung', {
            'kind': 'driver_hung',
            'text': 'The 3D mouse does not work in the viewer: the 3Dconnexion driver is running on this '
                    'computer but not answering.',
            'what_to_do': 'See "The 3D mouse driver" in the cad-apprentice-viewer skill: ask the person '
                          'before restarting it.'})
        return since

    def send_lib(self, rel):
        f = lib_file(rel)
        if f is None:
            return self.send_error(404)
        data = f.read_bytes()
        self.send_response(200)
        self.send_header('Content-Type', self.guess_type(str(f)))
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_HEAD(self):
        self.send_error(405)     # the page never needs it, and the parent's would skip ours()

    def do_POST(self):
        if not self.ours():
            return
        if not self.readable_path():
            return
        path = urlsplit(self.path).path
        if path not in ('/notes', '/told', '/color', '/customize', '/customize/cancel', '/customize/tell', '/customize/save'):
            return self.send_error(404)
        if not self.own_page():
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
            if path == '/color':
                save_color(self.project, body, self.server.__dict__.setdefault('colors_taken', {}))
                return self.send_json(200, {'saved': 'view-style.json'})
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
            what = {'/customize/save': "can't write the design file",
                    '/color': "can't write view-style.json"}.get(path, "can't write to the notes folder")
            print('%s: %s' % (what, e), file=sys.stderr, flush=True)
            return self.send_json(500, {'error': what})
        rel = f.relative_to(self.project).as_posix()
        print('note saved: %s' % f, flush=True)
        self.send_json(200, {'saved': rel})

    def customize_post(self, path, body):
        if not self.customizer:
            raise BadInput('no Customizer on this server')
        try:
            data = strict_json(body)
        except (ValueError, RecursionError):
            raise BadInput('not JSON')
        if not isinstance(data, dict):
            raise BadInput('expected an object')
        if path == '/customize/cancel':
            return self.customizer.stop_render()
        if path == '/customize/tell':
            return {'saved': self.customizer.tell().relative_to(self.project).as_posix()}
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


def refused(e):
    # True when read_plain refused the file (a link, not a plain file, too big); other errors, such
    # as no permission, keep their own reason.
    return e.errno in (None, errno.ELOOP, errno.EFBIG)


def add_launch_entry(folder, project, attach=None):
    """Adds or replaces the viewer's entry in FOLDER/.claude/launch.json and returns the file.
    A file that isn't valid JSON is left alone."""
    f = Path(folder).resolve() / '.claude' / 'launch.json'
    if f.parent.is_symlink() or (os.path.lexists(f.parent) and not f.parent.is_dir()):
        raise BadInput("%s isn't a folder (a link, say); add the entry by hand" % f.parent)
    try:
        doc = json.loads(customize.read_plain(f))
    except FileNotFoundError:
        doc = {}
    except (ValueError, RecursionError) as e:
        raise BadInput('%s is not valid JSON (%s); fix it, or add the entry by hand' % (f, e))
    except OSError as e:
        if not refused(e):
            raise BadInput("can't read %s (%s); add the entry by hand" % (f, e.strerror or e))
        # A project from elsewhere can ship it as a link to one of the person's files.
        raise BadInput("%s isn't a plain file (a link, say); add the entry by hand" % f)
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
    part = f.with_name(f.name + '.part')     # renamed over it: a link there is replaced, not followed
    customize.write_part(part, json.dumps(doc, indent=2) + '\n')
    os.replace(part, f)
    return f


def make_server(project, port):
    """The server for project on 127.0.0.1:port, the next free port up to port + 20."""
    project = Path(project).resolve()

    def view():
        f = project / 'view.json'
        return read_json(f) if os.path.lexists(f) else None

    handler = type('ProjectHandler', (Handler,), {'project': project,
                                                  'customizer': customize.Customizer(project, view,
                                                                                     table_check=check_table)})
    for p in range(port, port + 21) if port else [0]:
        try:
            srv = ThreadingHTTPServer(('127.0.0.1', p), handler)
        except OSError:
            continue
        srv.last_request = time.monotonic()
        srv.code = CODE_AT_START         # Handler.server_old compares with it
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
                write_marker(marker, port)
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
    ap.add_argument('--read', nargs='+', metavar='NOTE',
                    help="start no server: mark these notes (their names, as the other commands print them) read, "
                         "once you have acted on them; until then rounds and --unread keep listing them")
    ap.add_argument('--answer', metavar='NOTE',
                    help="start no server: write the answer on stdin under the note NOTE (its name, such as "
                         "2026-12-18_101500), for the research page to show, and exit")
    ap.add_argument('--remember-in', metavar='FILE',
                    help="write a block into FILE (the project's AGENTS.md, GEMINI.md...) telling the agent to run "
                         "--unread each turn, and exit")
    ap.add_argument('--wait', type=float, default=None,
                    help='minutes to wait: with --next-note for a note (default 60), with --watch for a server (default 10)')
    ap.add_argument('--lib-folder', action='store_true',
                    help="print this computer's folder for the offline copies of the STEP reader and the 3D mouse library, and exit")
    ap.add_argument('--launch-json', metavar='FOLDER',
                    help="declare the viewer in FOLDER/.claude/launch.json for an app's preview pane, and exit")
    ap.add_argument('--attach', metavar='URL', help='with --launch-json: point at a server already running at URL')
    a = ap.parse_args()
    if a.lib_folder:
        print(LIBS[0])
        return 0
    if a.unread or a.remember_in:
        root = Path(a.project or os.getcwd()).resolve()
        if not root.is_dir():
            raise SystemExit('%s is not a folder' % root)
        printable(root)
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
                new = unread(p)
                print('  %s: %s' % (p, "its notes/.had isn't a plain file" if new is None else '%d new' % len(new)))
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
    printable(project)
    if a.launch_json:
        try:
            f = add_launch_entry(a.launch_json, project, a.attach)
        except BadInput as e:
            print('launch.json not changed: %s' % e, file=sys.stderr)
            return 1
        print('declared "%s" in %s' % (LAUNCH_NAME, f))
        return 0
    if a.read:
        try:
            names = mark_read(project, a.read)
        except BadInput as e:
            raise SystemExit(str(e))
        print('marked read: %s' % ', '.join(names), flush=True)
        return 0
    if a.answer:
        try:
            f = write_answer(project, a.answer, sys.stdin.buffer.read().decode('utf-8', errors='replace'))
        except BadInput as e:
            raise SystemExit(str(e))
        print('answer saved: %s' % note_name(project, f), flush=True)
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
        # One path a line; a note not made here gets a line of its own after its path.
        found = next_notes(project, wait, show=lambda p: print(
            p if customize.made_here(p) else '%s\n  %s' % (p, NOT_HERE), flush=True))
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
    try:
        sys.exit(main())
    except BadInput as e:               # notes/.had that isn't a plain file, say
        sys.exit(str(e))
