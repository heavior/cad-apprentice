"""Browser tests for the viewer: every feature the person can see or use, run in a real browser.

Run from this folder (needs uv):

    uv run -q --no-project --with playwright==1.61.0 python -m unittest test_viewer.py

The first run also needs the browser: uv run -q --no-project --with playwright==1.61.0 playwright install chromium

Each test class gets a copy of sample/ (without notes/) and its own server. Headless Chromium draws
WebGL in software (SwiftShader), so the pictures are real. The 3D mouse driver's address is blocked,
so the tests never talk to a 3D mouse; its moves are made through the same navModel the library
uses. A browser error on any page fails the test it happened in.

No test goes to the network from the browser. Every context answers cdn.jsdelivr.net from a cache
in viewer/.test-cache/ (git-ignored), filled once from jsDelivr and checked against the
hashes in pins.js, and the server's offline folder (serve.LIBS) is an empty temporary one. With no
cache and no network, the tests that read STEP files skip and say why.
"""
import base64
import functools
import hashlib
import json
import os
import re
import shutil
import struct
import sys
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import serve  # noqa: E402
import testkey  # noqa: E402,F401  (the notes key in a temporary home)
import make_sample  # noqa: E402

SAMPLE = HERE / 'sample'
DRIVER = 'https://127.51.68.120:8181/**'
ARGS = ['--enable-unsafe-swiftshader', '--use-angle=swiftshader']
WIDE = {'width': 1280, 'height': 800}
PLATE, POST, BAR, HOOK = 'Plate 80 × 50 × 6', 'Post Ø16', 'Bar', 'Hook'
ISO = (0.57735, -0.57735, 0.57735)

JSDELIVR = 'https://cdn.jsdelivr.net/**'
CACHE = HERE / '.test-cache'                      # git-ignored; kept between runs, gone with the kit
PINS_JS = (HERE / 'pins.js').read_text()
# pins.js's files: name → (jsDelivr path, integrity)
PINS = {m[0]: (m[1], m[2]) for m in re.findall(r"(\w+): \{\s*name: '[^']*',\s*path: '([^']+)',\s*integrity: '([^']+)'", PINS_JS)}
assert set(PINS) == {'step', 'mouse'}, PINS
ACAO = {'Access-Control-Allow-Origin': '*'}       # as jsDelivr sends; without it the browser refuses the file
# What the page says after naming a file it can't get.
ASK = "Ask your agent to set up cad-apprentice for offline use, or follow 'Running offline' in viewer/README.md."
NO_STEP_READER = ("the STEP reader isn't in the test cache (%s) and jsDelivr can't be reached to fill it"
                  % (CACHE / PINS['step'][0]))

PW = BROWSER = None
_LIBS = None


def setUpModule():
    global PW, BROWSER, _LIBS
    PW = sync_playwright().start()
    BROWSER = PW.chromium.launch(args=ARGS)
    # Never this computer's own offline copies: an empty folder, which a test may fill.
    _LIBS = (serve.LIBS, tempfile.TemporaryDirectory())
    serve.LIBS = (Path(_LIBS[1].name).resolve() / 'vendor',)
    for name in PINS:                        # fill the test cache now, not inside a page's request
        if _PINNED.get(name, b'') is None:
            del _PINNED[name]                # a miss in an earlier module: try once more
        pinned(name)


def tearDownModule():
    BROWSER.close()
    PW.stop()
    serve.LIBS = _LIBS[0]
    _LIBS[1].cleanup()
    testkey.tearDownModule()   # no test touched the person's own key


def sri(data, integrity):
    """data's hash in the form integrity has (sha256-..., sha384-...)."""
    algo = integrity.split('-')[0]
    return '%s-%s' % (algo, base64.b64encode(hashlib.new(algo, data).digest()).decode())


_PINNED = {}


def pinned(name):
    """The bytes of pins.js's file, from the test cache, filled once from jsDelivr; None when neither
    has them. Only bytes that match the pin are kept or used. setUpModule asks first, so a route
    handler never waits on a download. A miss is kept too, so only the next setUpModule tries again."""
    if name in _PINNED:
        return _PINNED[name]
    path, integrity = PINS[name]
    f = CACHE / path
    data = f.read_bytes() if f.is_file() else b''
    if data and sri(data, integrity) == integrity:
        _PINNED[name] = data
        return data
    url = 'https://cdn.jsdelivr.net/npm/' + path
    try:
        with urllib.request.urlopen(url, timeout=120) as r:
            data = r.read()
    except OSError:
        # A Python with no certificates of its own: curl uses the system's. The hash checks either way.
        try:
            data = subprocess.run(['curl', '-fsSL', '--max-time', '180', url], capture_output=True, timeout=200).stdout
        except (OSError, subprocess.SubprocessError):
            data = b''
    if sri(data, integrity) != integrity:
        _PINNED[name] = None
        return None
    f.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=f.parent, prefix=f.name, suffix='.part', delete=False) as part:
        part.write(data)                     # its own name, so two runs filling the cache don't clash
    os.replace(part.name, f)
    _PINNED[name] = data
    return data


def from_cache(route):
    """jsDelivr, as the tests see it: pins.js's files from the test cache, a 404 for anything else."""
    path = urlsplit(route.request.url).path
    data = next((pinned(n) for n, (p, _) in PINS.items() if path == '/npm/' + p), None)
    if data is None:
        return route.fulfill(status=404, headers=ACAO, body='')
    kind = 'application/wasm' if path.endswith('.wasm') else 'application/javascript'
    route.fulfill(status=200, headers=ACAO, content_type=kind, body=data)


# The browser only logs what the Content-Security-Policy blocks; this throws it, so each test's
# pageerror check fails on it. (The STEP worker's own policy is checked by reading a STEP file.)
CSP_THROWS = """document.addEventListener('securitypolicyviolation', (e) => setTimeout(() => {
  throw new Error(`Content-Security-Policy blocked ${e.blockedURI || 'inline'} (${e.effectiveDirective})`);
}));"""


def routed(ctx):
    """The 3D mouse driver blocked and jsDelivr from the cache."""
    ctx.route(DRIVER, lambda r: r.abort())
    ctx.route(JSDELIVR, from_cache)


def new_context(**kw):
    """A browser context as every test needs it: the 3D mouse driver blocked, jsDelivr from the cache,
    and the page's policy violations thrown."""
    ctx = BROWSER.new_context(**kw)
    routed(ctx)
    ctx.add_init_script(CSP_THROWS)
    # Each new page starts with nothing remembered from the last test; a reload keeps it. A sandboxed
    # page (a picture opened on its own) has no storage to clear, and reading it there throws.
    ctx.add_init_script("try { if (!sessionStorage.fresh) { for (const k of Object.keys(localStorage)) if (k.startsWith('view:')) "
                        "localStorage.removeItem(k); sessionStorage.fresh = 1; } } catch (e) {}")
    return ctx


def pins_with(**hashes):
    """pins.js with other hashes, such as a fake 3D mouse library's: pins_with(mouse=b'...')."""
    text = PINS_JS
    for name, data in hashes.items():
        text = text.replace(PINS[name][1], sri(data, PINS[name][1]))
    return lambda route: route.fulfill(status=200, content_type='text/javascript', body=text)


def stl_box(x0, y0, z0, x1, y1, z1):
    """A binary STL of a box."""
    p = lambda i: (x1 if i & 1 else x0, y1 if i & 2 else y0, z1 if i & 4 else z0)
    quads = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    tris = [t for q in quads for t in ((p(q[0]), p(q[1]), p(q[2])), (p(q[0]), p(q[2]), p(q[3])))]
    out = b'test'.ljust(80, b' ') + struct.pack('<I', len(tris))
    for a, b, c in tris:
        out += struct.pack('<12fH', 0, 0, 0, *a, *b, *c, 0)
    return out


def png_size(path):
    data = Path(path).read_bytes()
    assert data[:8] == b'\x89PNG\r\n\x1a\n'
    return struct.unpack('>II', data[16:24])


class Project:
    """A copy of the sample project with the viewer's server on it."""

    def __init__(self, source=SAMPLE):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name).resolve() / 'sample'
        shutil.copytree(source, self.dir, ignore=shutil.ignore_patterns('notes', '*.scad'))
        self.port = 0
        self.start()

    def start(self):
        self.srv = serve.make_server(self.dir, self.port)
        self.port = self.srv.server_address[1]
        self.url = 'http://127.0.0.1:%d/' % self.port
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def stop(self):
        self.srv.shutdown()
        self.srv.server_close()

    def close(self):
        self.stop()
        self.tmp.cleanup()

    def notes(self):
        return sorted((self.dir / 'notes').glob('*.json'))

    def touch(self, rel, data):
        """Writes a file and moves its time on, so the server sees a new version, even one written
        twice in a row with the same size."""
        f = self.dir / rel
        old = f.stat().st_mtime if f.exists() else 0
        f.write_bytes(data) if isinstance(data, bytes) else f.write_text(data)
        t = max(time.time() + 5, old + 1)
        os.utime(f, (t, t))


# Done loading: every part that isn't hidden has its mesh or its error, and the view fitted them.
LOADED = '''() => window.viewer && window.T === undefined && viewer.parts.leaves.size > 0 && !viewer.view.bounds.isEmpty()
  && [...viewer.parts.leaves.values()].every((l) => !l.loading && (l.obj || l.state === 'hidden' || l.error))'''

# Helpers the tests call in the page, as T.<name>.
HELPERS = r'''() => {
  const v = viewer.view, V = v.target.constructor, M = v.camera.matrixWorld.constructor;
  const draw = () => v.frame(performance.now(), true);
  const leaf = (name) => [...viewer.parts.leaves.values()].find((l) => l.name === name);
  const onPage = (q, el) => { const r = el.getBoundingClientRect(); return [r.left + (q.x + 1) / 2 * r.width, r.top + (1 - q.y) / 2 * r.height]; };
  window.T = {
    V, M, draw, leaf, Box: v.bounds.constructor,
    screen(p) { draw(); return onPage(new V(...p).project(v.camera), v.canvas); },     // page px of a world point
    ndc(p) { draw(); return new V(...p).project(v.camera).toArray(); },
    cubeSpot(p) { viewer.cube.frame(true); return onPage(new V(...p).project(viewer.cube.camera), viewer.cube.canvas); },
    hitAt(x, y) { const r = v.canvas.getBoundingClientRect(); const h = v.hit(x - r.left, y - r.top); return h && { path: h.leaf.path, point: h.point.toArray() }; },
    state() { return { q: v.camera.quaternion.toArray(), target: v.target.toArray(), half: v.half, back: v.back().toArray(),
      right: v.right().toArray(), up: v.up().toArray(), far: v.camera.far }; },
    rows() {
      return [...document.querySelectorAll('#parts .row')].map((r) => ({
        name: r.querySelector('.name').textContent, eye: r.querySelector('.eye').classList[1],
        eyeTitle: r.querySelector('.eye').title, nameClass: r.querySelector('.name').className,
        pad: r.style.paddingLeft, kids: [...r.children].map((c) => c.className.split(' ')[0]),
        fold: r.querySelector('.fold')?.textContent ?? null,
        swatch: r.querySelector('.swatch') ? getComputedStyle(r.querySelector('.swatch')).backgroundColor : null,
        bad: r.querySelector('.bad')?.title ?? null }));
    },
    // The color on screen at a world point.
    pixel(p) {
      const [x, y] = this.screen(p), r = v.canvas.getBoundingClientRect(), k = v.canvas.width / r.width;
      const c = document.createElement('canvas');
      c.width = c.height = 1;
      const g = c.getContext('2d');
      g.drawImage(v.canvas, (x - r.left) * k, (y - r.top) * k, 1, 1, 0, 0, 1, 1);
      return [...g.getImageData(0, 0, 1, 1).data].slice(0, 3);
    },
    snap() {
      draw();
      const c = document.createElement('canvas');
      c.width = v.canvas.width; c.height = v.canvas.height;
      const g = c.getContext('2d');
      g.drawImage(v.canvas, 0, 0);
      return g.getImageData(0, 0, c.width, c.height).data;
    },
    // Pixels on the parts that change when the grid is taken away: none when the parts hide it.
    gridThrough() {
      const all = this.snap();
      v.grid.visible = false; const noGrid = this.snap(); v.grid.visible = true;
      v.model.visible = false; const noParts = this.snap(); v.model.visible = true;
      v.dirty = true;
      const differ = (a, b, i) => Math.abs(a[i] - b[i]) + Math.abs(a[i + 1] - b[i + 1]) + Math.abs(a[i + 2] - b[i + 2]) > 30;
      let parts = 0, through = 0, grid = 0;
      for (let i = 0; i < all.length; i += 4) {
        if (noParts[i] < 250) grid++;
        if (!differ(all, noParts, i)) continue;
        parts++;
        if (differ(all, noGrid, i)) through++;
      }
      return { parts, through, grid };
    },
  };
}'''


class Base(unittest.TestCase):
    """One project and browser context per class; a new page per test."""
    fresh_project = False         # a project of its own for each test, for tests that change files
    source = SAMPLE               # the project folder the tests copy
    reads_step = False            # skips when the STEP reader can't be had (no cache, no network)

    @classmethod
    def setUpClass(cls):
        if cls.reads_step and pinned('step') is None:
            raise unittest.SkipTest(NO_STEP_READER)
        cls.ctx = new_context(viewport=WIDE)
        cls.shared = None if cls.fresh_project else Project(cls.source)

    @classmethod
    def tearDownClass(cls):
        cls.ctx.close()
        if cls.shared:
            cls.shared.close()

    def setUp(self):
        self.project = self.shared or Project(self.source)
        self.errors = []
        self.page = None

    def tearDown(self):
        if self.page:
            self.page.close()
        if not self.shared:
            self.project.close()
        self.assertEqual(self.errors, [], 'errors in the page')

    def open(self, routes=(), viewport=WIDE, sockets=None):
        """routes: (pattern, handler) pairs for this page; they win over the context's."""
        self.page = page = self.ctx.new_page()
        page.set_viewport_size(viewport)
        page.on('pageerror', lambda e: self.errors.append(str(e)))
        for pattern, handler in routes:
            page.route(pattern, handler)
        if sockets:                                         # a handler for the 3D mouse driver's WebSocket
            page.route_web_socket(re.compile(r'wss?://127\.51\.68\.120:.*'), sockets)
        page.goto(self.project.url)
        page.wait_for_function(LOADED, timeout=30000)
        page.evaluate(HELPERS)
        return page

    def ev(self, js, arg=None):
        return self.page.evaluate(js, arg)

    def until(self, js, arg=None, timeout=15000):
        self.page.wait_for_function(js, arg=arg, timeout=timeout)

    def drag(self, a, b, button='left', steps=8):
        m = self.page.mouse
        m.move(*a)
        m.down(button=button)
        m.move(*b, steps=steps)
        m.up(button=button)

    def state(self):
        return self.ev('() => T.state()')

    def rows(self):
        return self.ev('() => T.rows()')

    def row(self, name):
        return self.page.locator('#parts .row').filter(has=self.page.locator('.name', has_text=name)).first

    def unfold(self, name):
        fold = self.row(name).locator('.fold')
        if fold.text_content() == '▸':
            fold.click()
            self.page.mouse.move(1000, 30)          # off the list: a row under the mouse fades the other parts

    def wait_for(self, check, timeout=15):
        """Waits on something only the test sees, such as a request it holds."""
        end = time.time() + timeout
        while not check():
            self.assertLess(time.time(), end, 'waited too long')
            self.page.wait_for_timeout(50)

    def assertNear(self, a, b, tol, msg=None):
        a, b = (a, b) if isinstance(a, (list, tuple)) else ([a], [b])
        self.assertEqual(len(a), len(b), msg)
        for x, y in zip(a, b):
            self.assertLessEqual(abs(x - y), tol, msg or '%s vs %s' % (a, b))

    def wait_look(self):
        self.until('() => !viewer.view.look')


# ---------------------------------------------------------------------------------------------
class PanelTest(Base):
    """The parts panel: title, tree, eyes, folding, hover."""

    def test_page_asks_nothing_from_the_internet(self):
        asked = []
        seen = lambda r: asked.append(r.url)
        self.ctx.on('request', seen)
        self.addCleanup(self.ctx.remove_listener, 'request', seen)
        self.open()
        self.wait_look()
        outside = [u for u in asked if not re.match(r'(https?|wss?)://127\.(0\.0\.1|51\.68\.120)[:/]', u)]
        self.assertEqual(outside, [], 'three.js ships with the viewer; only this computer is asked')
        self.assertTrue(any(u.endswith('/three/three.module.min.js') for u in asked))

    def test_title_and_tree(self):
        self.open()
        self.assertEqual(self.page.title(), 'Sample: a plate with a post and an arm · viewer')
        self.assertEqual(self.page.inner_text('#title'), 'Sample: a plate with a post and an arm')
        rows = self.rows()
        self.assertEqual([r['name'] for r in rows], [PLATE, POST, 'Arm (2)', BAR, HOOK])
        self.assertEqual([r['pad'] for r in rows], ['0px', '0px', '0px', '16px', '16px'])
        self.assertEqual([r['swatch'] for r in rows],
                         ['rgb(185, 190, 196)', 'rgb(111, 143, 179)', None, 'rgb(217, 164, 65)', 'rgb(127, 166, 106)'])
        # No empty column on the left: each row starts with its eye; a group's fold comes after its name.
        self.assertEqual([r['kids'] for r in rows], [['eye', 'swatch', 'name']] * 2 + [['eye', 'name', 'fold']]
                         + [['eye', 'swatch', 'name']] * 2)
        self.assertTrue(all(r['eye'] == 'shown' for r in rows))

    def test_eye_cycles_shown_ghost_hidden(self):
        self.open()
        mat = '() => { const l = T.leaf("%s"); const m = l.obj.children[0].material; return [l.state, l.obj.visible, m.transparent, m.opacity]; }' % PLATE
        self.assertEqual(self.ev(mat), ['shown', True, False, 1])
        self.assertEqual(self.rows()[0]['eyeTitle'], 'Shown. Click: see-through.')
        self.row(PLATE).locator('.eye').click()
        self.page.mouse.move(1000, 30)                       # off the row: a hovered see-through part shows stronger
        self.assertEqual(self.ev(mat), ['ghost', True, True, 0.2])
        self.row(PLATE).hover()
        self.assertEqual(self.ev(mat)[3], 0.45)
        r = self.rows()[0]
        self.assertEqual((r['eye'], r['nameClass'], r['eyeTitle']), ('ghost', 'name ghost', 'See-through. Click: hidden.'))
        self.row(PLATE).locator('.eye').click()
        self.assertEqual(self.ev(mat)[:2], ['hidden', False])
        self.assertEqual(self.rows()[0]['eyeTitle'], 'Hidden. Click: shown.')
        self.row(PLATE).locator('.eye').click()
        self.assertEqual(self.ev(mat), ['shown', True, False, 1])

    def test_group_eye_and_mixed(self):
        self.open()
        self.row(BAR).locator('.eye').click()
        self.assertEqual(self.rows()[2]['eye'], 'mixed')
        self.assertEqual(self.rows()[2]['eyeTitle'], 'Some shown. Click: shown.')
        self.row('Arm').locator('.eye').click()
        self.assertEqual([r['eye'] for r in self.rows()[2:]], ['shown'] * 3)
        self.row('Arm').locator('.eye').click()
        self.assertEqual([r['eye'] for r in self.rows()[2:]], ['ghost'] * 3)
        self.assertEqual(self.ev('() => [T.leaf("Bar").state, T.leaf("Hook").state]'), ['ghost', 'ghost'])

    def test_hidden_part_not_hit_and_fit_skips_it(self):
        self.open()
        self.row('Arm').locator('.eye').click()
        self.row('Arm').locator('.eye').click()          # the arm hidden
        self.page.click('#fit')
        self.wait_look()
        b = self.ev('() => { const b = viewer.view.visibleBox(); return [...b.min.toArray(), ...b.max.toArray()]; }')
        self.assertNear(b, [-40, -25, 0, 40, 25, 50], 0.01)

    def test_fold_group_and_list(self):
        self.open()
        self.row('Arm').locator('.fold').click()
        self.assertEqual([r['name'] for r in self.rows()], [PLATE, POST, 'Arm (2)'])
        self.assertEqual(self.rows()[2]['fold'], '▸')
        self.row('Arm').locator('.fold').click()
        self.assertEqual(len(self.rows()), 5)
        self.page.click('#fold-all')
        self.assertFalse(self.page.is_visible('#parts'))
        self.assertEqual(self.page.inner_text('#fold-all'), '▸')
        self.assertEqual(self.page.get_attribute('#fold-all', 'title'), 'Open the list')
        self.page.click('#fold-all')
        self.assertTrue(self.page.is_visible('#parts'))
        self.assertEqual(self.page.inner_text('#fold-all'), '▾')

    def test_row_hover_fades_the_other_parts(self):
        self.open()
        look = '''(n) => { const [m, e] = T.leaf(n).obj.children;
                    return [m.material.color.getHex(), m.material.opacity, m.material.transparent, e.material.opacity]; }'''
        before = {n: self.ev(look, n) for n in (PLATE, POST)}
        self.assertEqual(before[POST][1:], [1, False, 0.55])
        self.row(POST).hover()
        self.assertEqual(self.ev(look, POST), before[POST], 'the hovered part keeps its own look')
        self.assertEqual(self.ev(look, PLATE), [before[PLATE][0], 0.25, True, 0.15], 'the rest fades')
        self.page.mouse.move(1000, 30)
        self.assertEqual({n: self.ev(look, n) for n in (PLATE, POST)}, before)
        self.row('Arm').hover()
        self.assertEqual([self.ev(look, n)[1] for n in (BAR, HOOK, PLATE, POST)], [1, 1, 0.25, 0.25])

    def test_hover_lasts_while_the_list_is_drawn_again(self):
        """The list is drawn again under a still mouse when a file loads or a group folds. The new row
        never hears the mouse come in, so the hover is carried over, or dropped once the mouse left."""
        self.open()
        fade = '(n) => T.leaf(n).obj.children[0].material.opacity'
        self.row(POST).hover()
        self.assertEqual(self.ev('''(p) => { viewer.parts.draw();
          return [viewer.parts.hotRow, [...viewer.parts.hotSet], T.leaf(p).obj.children[0].material.opacity]; }''', PLATE),
                         [POST, [POST], 0.25], 'read before the browser could tell the new row anything')
        self.row('Arm').hover()
        self.ev('() => viewer.parts.trace("Arm / Bar")')       # as if the mouse were on the bar in the view
        folded = self.ev('''(p) => { document.querySelector('#parts .row[data-path="Arm"] .fold').click();
          const arm = document.querySelector('#parts .row[data-path="Arm"]');
          return [arm.querySelector('.fold').textContent, viewer.parts.hotRow, arm.classList.contains('traced'),
                  T.leaf("Bar").obj.children[0].material.opacity, T.leaf(p).obj.children[0].material.opacity]; }''', PLATE)
        self.assertEqual(folded, ['▸', 'Arm', True, 1, 0.25], 'folded under the mouse: still hovered, still traced')
        # Read in the same step: the browser may tell the new row under its still mouse it came in.
        self.assertEqual(self.ev('''(p) => { viewer.parts.mouse = null; viewer.parts.draw();
          return [viewer.parts.hotSet, T.leaf(p).obj.children[0].material.opacity]; }''', PLATE), [None, 1],
                         'the mouse is gone: the hover goes')
        self.row(POST).hover()
        self.ev('() => document.documentElement.dispatchEvent(new MouseEvent("mouseleave"))')
        self.assertEqual([self.ev('() => viewer.parts.hotSet'), self.ev(fade, PLATE)], [None, 1], 'the mouse left the page')

    def test_a_faded_part_lets_what_is_behind_it_through(self):
        """three.js has to build a see-through shader for a part that fades, so this checks pixels,
        not only the material's settings."""
        self.open()
        spot = [30, -20, 6]                             # on the plate's top, clear of the post and the arm
        before = self.ev('(p) => T.pixel(p)', spot)
        self.row(POST).hover()
        faded = self.ev('(p) => T.pixel(p)', spot)
        self.assertGreater(sum(abs(a - b) for a, b in zip(before, faded)), 30, (before, faded))
        self.page.mouse.move(1000, 30)
        self.assertEqual(self.ev('(p) => T.pixel(p)', spot), before)

    def test_hovering_a_hidden_part_shows_it_see_through(self):
        self.open()
        self.row('Arm').locator('.eye').click()
        self.row('Arm').locator('.eye').click()          # the arm hidden
        self.page.mouse.move(1000, 30)
        look = '() => { const o = T.leaf("Bar").obj; return [o.visible, o.children[0].material.opacity]; }'
        self.assertFalse(self.ev(look)[0])
        self.row('Arm').hover()
        self.assertEqual(self.ev(look), [True, 0.4])
        self.page.mouse.move(1000, 30)
        self.assertFalse(self.ev(look)[0])
        self.row('Arm').hover()
        self.row('Arm').locator('.eye').click()                       # shown, then hidden again with the mouse still there
        self.row('Arm').locator('.eye').click()
        self.row('Arm').locator('.eye').click()
        self.assertEqual(self.ev('() => T.leaf("Bar").state'), 'hidden')
        self.assertFalse(self.ev(look)[0], 'just hidden: gone at once')
        self.assertEqual(self.ev('() => T.leaf("Bar").state'), 'hidden', 'hovering changes nothing for good')

    def test_double_click_a_row_or_a_part_fills_the_view_with_it(self):
        self.open()
        center = '''(names) => { const b = new T.Box(); for (const n of names) b.expandByObject(T.leaf(n).obj);
                     return b.getCenter(new T.V()).toArray(); }'''
        start = self.state()
        self.row(POST).locator('.name').dblclick()
        self.wait_look()
        s = self.state()
        self.assertNear(s['target'], self.ev(center, [POST]), 0.01)
        self.assertLess(s['half'], start['half'] * 0.9, 'zoomed in on the post')
        self.page.click('#fit')
        self.wait_look()
        x, y = self.ev('() => T.screen([-20, 0, 50])')                    # the top of the post
        self.assertEqual(self.ev('([x, y]) => T.hitAt(x, y).path', [x, y]), POST)
        self.page.mouse.dblclick(x, y)
        self.wait_look()
        self.assertNear(self.state()['target'], self.ev(center, [POST]), 0.01)
        self.page.click('#fit')
        self.wait_look()
        self.row('Arm').locator('.name').dblclick()                        # a group: all its parts
        self.wait_look()
        self.assertNear(self.state()['target'], self.ev(center, [BAR, HOOK]), 0.01)


# ---------------------------------------------------------------------------------------------
class ViewTest(Base):
    """The 3D view: mouse, keys, buttons, the cube, Keep Z up, the scale bar, the hover tip."""

    def empty_spot(self):
        for x, y in ((1150, 150), (1100, 400), (700, 60)):
            if self.ev('([x, y]) => T.hitAt(x, y)', [x, y]) is None:
                return x, y
        self.fail('no empty spot found')

    def test_starts_fitted(self):
        self.open()
        b = self.ev('''() => { const b = viewer.view.bounds; const out = [];
          for (let i = 0; i < 8; i++) out.push(T.ndc([i & 1 ? b.max.x : b.min.x, i & 2 ? b.max.y : b.min.y, i & 4 ? b.max.z : b.min.z]));
          return out; }''')
        big = max(max(abs(p[0]), abs(p[1])) for p in b)
        self.assertNear(big, 1 / 1.15, 0.01, 'the parts fill the view with a margin')

    def test_hover_tip_names_the_part(self):
        self.open()
        post = self.ev('() => T.screen([-20, 0, 50])')
        self.assertEqual(self.ev('([x, y]) => T.hitAt(x, y).path', post), POST)
        self.page.mouse.move(*post)
        self.until('() => !document.getElementById("tip").hidden')
        self.assertEqual(self.page.inner_text('#tip'), POST)
        bar = self.ev('() => T.screen([10, -5, 42])')
        self.page.mouse.move(*bar)
        self.until('() => document.getElementById("tip").textContent === "Arm / Bar"')
        traced = '() => [...document.querySelectorAll("#parts .row.traced")].map((r) => r.dataset.path)'
        self.assertEqual(self.ev(traced), ['Arm', 'Arm / Bar'], 'its row and its group get the dotted underline')
        style = self.ev('() => getComputedStyle(document.querySelector("#parts .row.traced .name")).textDecorationStyle')
        self.assertEqual(style, 'dotted')
        self.page.click('#parts .row[data-path="Arm"] .fold')    # a redraw keeps it; folded, the group is as far as it goes
        self.page.mouse.move(*bar)
        self.until('() => document.querySelectorAll("#parts .row.traced").length === 1')
        self.assertEqual(self.ev(traced), ['Arm'])
        self.page.mouse.move(*self.empty_spot())
        self.until('() => document.getElementById("tip").hidden')
        self.assertEqual(self.ev(traced), [], 'off the parts, nothing is underlined')

    def test_a_long_name_tip_stays_in_a_narrow_window(self):
        # At 375 px a name wider than the window wraps inside it, 8 px from each side.
        name = 'Post Ø16 with a name much longer than a phone is wide, ' * 2

        def rename(route):
            data = route.fetch().json()
            for p in data['parts']:
                if p['name'] == POST:
                    p['name'] = name.strip()
            route.fulfill(json=data)

        self.open(routes=[('**/scene.json*', rename)], viewport={'width': 375, 'height': 800})
        self.page.mouse.move(*self.ev('() => T.screen([-20, 0, 50])'))
        self.until('() => !document.getElementById("tip").hidden')
        t = self.ev('''() => { const r = document.getElementById('tip').getBoundingClientRect();
          return { text: document.getElementById('tip').textContent, left: r.left, right: r.right }; }''')
        self.assertEqual(t['text'], name.strip())
        self.assertTrue(8 <= t['left'] and t['right'] <= 375 - 8, t)

    def test_drag_turns_about_the_point_under_the_mouse(self):
        self.open()
        p = [20, -15, 6]
        s = self.ev('(p) => T.screen(p)', p)
        before = self.state()
        self.drag(s, (s[0] + 80, s[1] + 40))
        self.assertNotEqual(self.state()['q'], before['q'])
        self.assertNear(self.ev('(p) => T.screen(p)', p), s, 1.5)

    def test_right_and_shift_drag_move_the_view(self):
        self.open()
        p = [0, 0, 6]
        for how in ('right', 'shift'):
            s = self.ev('(p) => T.screen(p)', p)
            q = self.state()['q']
            if how == 'shift':
                self.page.keyboard.down('Shift')
                self.drag(s, (s[0] + 50, s[1] + 30))
                self.page.keyboard.up('Shift')
            else:
                self.drag(s, (s[0] + 50, s[1] + 30), button='right')
            self.assertNear(self.ev('(p) => T.screen(p)', p), [s[0] + 50, s[1] + 30], 1, how)
            self.assertEqual(self.state()['q'], q, '%s-drag only moves' % how)

    def test_wheel_zooms_about_the_mouse(self):
        self.open()
        p = [30, 0, 46]
        s = self.ev('(p) => T.screen(p)', p)
        half = self.state()['half']
        self.page.mouse.move(*s)
        self.page.mouse.wheel(0, -200)
        self.until('(h) => viewer.view.half < h * 0.9', half)
        self.assertNear(self.ev('(p) => T.screen(p)', p), s, 1)
        h2 = self.state()['half']
        self.page.mouse.wheel(0, 400)
        self.until('(h) => viewer.view.half > h * 1.2', h2)

    def test_fit_button_and_f_key(self):
        self.open()
        start = self.state()
        for how in ('button', 'key'):
            self.ev('() => { viewer.view.target.x += 300; viewer.view.half *= 3; }')
            self.page.mouse.move(640, 790)
            if how == 'button':
                self.page.click('#fit')
            else:
                self.page.keyboard.press('Meta+Shift+V')
            self.wait_look()
            s = self.state()
            self.assertNear(s['target'], start['target'], 0.01, how)
            self.assertNear(s['half'], start['half'], 0.01, how)

    def test_iso_button_and_i_key(self):
        self.open()
        for how in ('button', 'key'):
            self.ev('() => viewer.view.setLook(new T.V(0, -1, 0), false)')
            self.page.click('#iso') if how == 'button' else self.page.keyboard.press('Meta+0')
            self.wait_look()
            self.assertNear(self.state()['back'], ISO, 1e-4, how)
            self.assertNear(self.state()['right'][2], 0, 1e-6)

    def test_keys_need_their_exact_modifiers_and_work_after_ticking_keep_z_up(self):
        self.open()
        self.ev('() => viewer.view.setLook(new T.V(0, -1, 0), false)')
        before = self.state()
        for k in ('i', 'f', '0', 'Control+0', 'Meta+Alt+0', 'Shift+V', 'Meta+V'):   # a Mac: Ctrl isn't ⌘
            self.page.keyboard.press(k)
        self.page.wait_for_timeout(400)
        self.assertEqual(self.state()['q'], before['q'])
        self.page.click('#zup')                             # the checkbox keeps the focus
        self.page.keyboard.press('Meta+0')
        self.wait_look()
        self.assertNear(self.state()['back'], ISO, 1e-4)

    def test_openscad_view_keys(self):
        # OpenSCAD's: ⌘4 top, ⌘5 bottom, ⌘6 left, ⌘7 right, ⌘8 front, ⌘9 back (Z up, the front from -Y).
        self.open()
        for key, back in (('Meta+4', (0, 0, 1)), ('Meta+5', (0, 0, -1)), ('Meta+6', (-1, 0, 0)),
                          ('Meta+7', (1, 0, 0)), ('Meta+8', (0, -1, 0)), ('Meta+Numpad9', (0, 1, 0))):
            self.ev('() => viewer.view.setLook(new T.V(1, -1, 1), false)')
            self.page.keyboard.press(key)
            self.wait_look()
            self.assertNear(self.state()['back'], back, 1e-4, key)
        self.ev('() => viewer.view.setLook(new T.V(0, 0, 1), false)')
        self.page.locator('#parts').evaluate('(e) => e.focus()')
        self.page.keyboard.press('Meta+8')
        self.wait_look()
        self.assertNear(self.state()['back'], (0, -1, 0), 1e-4, 'from anywhere but a box')

    def test_tooltips_end_with_the_key_as_a_mac_writes_it(self):
        self.open()
        titles = self.ev('() => ["fit", "iso", "cube"].map((i) => document.getElementById(i).title)')
        self.assertEqual(titles[:2], ['Fit all visible parts in view (⇧⌘V)', 'Corner view: front, right, top (⌘0)'])
        self.assertIn('top ⌘4, bottom ⌘5, left ⌘6, right ⌘7, front ⌘8, back ⌘9', titles[2])

    def test_a_pc_gets_ctrl_keys_and_ctrl_tooltips(self):
        pc = new_context(viewport=WIDE)                    # its own context: the fake platform stays in it
        pc.add_init_script('''Object.defineProperty(Navigator.prototype, "platform", { get: () => "Win32" });
          Object.defineProperty(Navigator.prototype, "userAgentData", { get: () => undefined });''')
        self.ctx = pc
        self.addCleanup(pc.close)
        self.open()
        self.assertEqual(self.page.get_attribute('#fit', 'title'), 'Fit all visible parts in view (Ctrl+Shift+V)')
        self.assertIn('front Ctrl+8', self.page.get_attribute('#cube', 'title'))
        self.ev('() => viewer.view.setLook(new T.V(0, -1, 0), false)')
        before = self.state()
        self.page.keyboard.press('Meta+0')                  # the Windows key isn't Ctrl
        self.page.wait_for_timeout(400)
        self.assertEqual(self.state()['q'], before['q'])
        self.page.keyboard.press('Control+0')
        self.wait_look()
        self.assertNear(self.state()['back'], ISO, 1e-4)

    def test_cube_faces_edges_and_corners(self):
        self.open()
        for at, want in (([0, 0, 1], (0, 0, 1)), ([0, -1, 0], (0, -1, 0)), ([1, 0, 0], (1, 0, 0)),
                         ([0.95, -0.95, 0], (0.7071, -0.7071, 0)), ([0.95, -0.95, 0.95], ISO)):
            self.ev('() => viewer.view.setLook(new T.V(1, -1.2, 0.9), false)')
            spot = self.ev('(p) => T.cubeSpot(p)', at)
            self.page.mouse.move(*spot)
            self.assertEqual(self.ev('() => viewer.cube.canvas.style.cursor'), 'pointer')
            self.page.mouse.click(*spot)
            self.wait_look()
            self.assertNear(self.state()['back'], want, 1e-3, 'cube at %s' % at)
            lit, under = self.ev('''(p) => { const d = viewer.cube.pick({ clientX: p[0], clientY: p[1] });
              return [viewer.cube.lit, d ? d.toArray().join() : '']; }''', spot)
            self.assertEqual(lit, under, 'the cube turned under the mouse at %s: what is lit is what is under it' % at)
        r = self.page.locator('#cube').bounding_box()
        self.page.mouse.move(r['x'] + 3, r['y'] + 3)
        self.assertEqual(self.ev('() => viewer.cube.canvas.style.cursor'), 'default')

    def test_keep_z_up(self):
        self.open()
        mid = (640, 400)
        for i in range(3):
            self.drag(mid, (mid[0] + 60, mid[1] + 70))
        self.assertGreater(abs(self.state()['right'][2]), 0.01, 'a free turn tips the view')
        self.page.click('#zup')
        self.page.click('#iso')
        self.wait_look()
        for i in range(4):
            self.drag(mid, (mid[0] + 60, mid[1] + 70))
        s = self.state()
        self.assertNear(s['right'][2], 0, 1e-6)
        self.assertGreaterEqual(s['up'][2], 0)
        self.drag(mid, (mid[0], mid[1] + 500), steps=20)     # far over the top: stops there
        self.assertGreaterEqual(self.state()['up'][2], -1e-6)
        self.assertNear(self.state()['right'][2], 0, 1e-6)

    def test_scale_bar_and_grid(self):
        self.open()

        def bar():
            return self.ev('''() => { const t = document.getElementById('bar-len');
              return [t.firstChild.textContent, t.querySelector('span').textContent,
                      parseFloat(document.getElementById('bar').style.width), viewer.view.mmPerPx(), viewer.view.gridStep]; }''')

        units = {'mm': 1, 'm': 1e3, 'km': 1e6}

        def said(v):                  # what the bar should say for v mm
            unit = 'km' if v >= 1e6 else 'm' if v >= 1e3 else 'mm'
            return '%g %s' % (v / units[unit], unit)

        def check():
            text, grid, px, mm_px, step = bar()
            self.assertRegex(text, r'^[\d.]+ (mm|m|km)$')
            n = float(text.split()[0]) * units[text.split()[1]]
            self.assertEqual(text, said(n))
            self.assertIn(round(n / 10 ** int(f'{n:e}'.split('e')[1]), 6), (1, 2, 5))
            self.assertNear(px * mm_px, n, n * 0.001)
            self.assertGreaterEqual(px, 80)
            self.assertEqual(grid, ' · grid ' + said(step))
            self.assertGreaterEqual(step / mm_px, 30, 'grid squares at least 30 px')
            return n, step

        n1, s1 = check()
        self.page.mouse.move(640, 400)
        for _ in range(4):
            self.page.mouse.wheel(0, -400)
        self.until('(n) => !document.getElementById("bar-len").firstChild.textContent.startsWith(n + " ")', '%g' % n1)
        self.page.wait_for_timeout(100)
        n2, s2 = check()
        self.assertLess(n2, n1)
        self.assertLess(s2, s1)

        # Far out, the bar and the grid go to meters, then kilometers; the wheel gets there too.
        for half, unit in ((5e3, ' m'), (5e6, ' km')):
            self.ev('(h) => { viewer.view.half = h; }', half)
            self.until('(u) => document.getElementById("bar-len").firstChild.textContent.endsWith(u)', unit)
            check()
        for _ in range(30):
            self.page.mouse.wheel(0, 400)
        self.page.wait_for_timeout(200)
        self.assertGreater(self.ev('() => viewer.view.half'), 9e6, 'the wheel zooms out to km')
        self.assertTrue(bar()[0].endswith(' km'))
        check()

    def test_parts_hide_the_grid(self):
        self.open()
        self.page.click('#iso')
        self.wait_look()
        g = self.ev('() => T.gridThrough()')
        self.assertGreater(g['grid'], 1000, 'the grid is drawn')
        self.assertGreater(g['parts'], 20000, 'the parts are drawn')
        self.assertLess(g['through'] / g['parts'], 0.005, g)


# ---------------------------------------------------------------------------------------------
class SpaceMouseTest(Base):
    """The 3D mouse: the dot and its note, and the view moved the way 3Dconnexion's library moves it."""

    DOT = '() => document.getElementById("mouse-dot").className'
    NO_LIB = "Couldn't get the 3D mouse library (3dconnexion.module.min.js) from jsDelivr. " + ASK

    def setUp(self):
        super().setUp()
        self.told().unlink(missing_ok=True)                  # each test starts with nothing told
        self.cdn = []

    def told(self):
        return self.project.dir / 'notes' / '.told.json'

    def driver(self, version, cdn=None):
        """The driver answers with this version; its WebSocket never does. cdn: how jsDelivr answers
        (the test cache, by default); each request is noted in self.cdn."""
        answer = lambda r: r.fulfill(status=200, content_type='application/json', headers=ACAO,
                                     body=json.dumps({'port': 8182, 'version': version}))
        return dict(routes=[(DRIVER, answer), self.jsdelivr(cdn)], sockets=lambda ws: None)

    def jsdelivr(self, answer=None):
        return (JSDELIVR, lambda r: (self.cdn.append(r.request.url), (answer or from_cache)(r)))

    def real_library(self):
        if pinned('mouse') is None:
            self.skipTest("3Dconnexion's library isn't in the test cache and jsDelivr can't be reached")

    def test_no_driver_no_word_about_a_3d_mouse(self):
        self.open(routes=[self.jsdelivr()])
        self.page.wait_for_timeout(1500)
        self.assertFalse(self.page.is_visible('#mouse'))
        self.assertEqual(self.cdn, [], 'no library without a driver')
        asked = self.page.evaluate("performance.getEntriesByType('resource').map(e => e.name)")
        self.assertEqual([u for u in asked if '/vendor/' in u], [], 'nor an offline copy')

    def test_library_out_of_reach_says_what_to_do(self):
        self.open(**self.driver('1.5.1', cdn=lambda r: r.abort()))
        self.until(f'() => ({self.DOT})() === "dot bad"')
        self.assertEqual(self.page.get_attribute('#mouse', 'title'), self.NO_LIB)
        self.assertEqual(set(self.cdn), {'https://cdn.jsdelivr.net/npm/' + PINS['mouse'][0]})
        self.page.wait_for_timeout(500)
        self.assertFalse(self.page.is_visible('#mouse-pop'), 'opens only when asked')
        self.page.click('#mouse', position={'x': 40, 'y': 8})   # the label opens it
        self.assertTrue(self.page.is_visible('#mouse-pop'))
        pop = self.page.inner_text('#mouse-pop')
        self.assertEqual(pop, self.NO_LIB)
        self.assertNotIn('1992', pop, "3Dconnexion's credit is in the kit's README, not the page")
        self.page.click('#mouse-pop')                       # a click inside keeps it open
        self.assertTrue(self.page.is_visible('#mouse-pop'))
        self.page.mouse.click(640, 60)                      # a click elsewhere closes it
        self.assertFalse(self.page.is_visible('#mouse-pop'))
        self.page.click('#mouse-dot')
        self.page.click('#mouse-dot')                       # the dot itself opens and closes it
        self.assertFalse(self.page.is_visible('#mouse-pop'))
        self.assertEqual(len(self.rows()), 5, 'the rest of the page works')
        self.assertFalse(self.told().exists(), 'nothing to keep told')

    def test_no_connection_stays_on_show(self):
        # The driver answers, but its WebSocket never does. The 10 s give-up and the 5 s re-check used to
        # land together, so the warning lasted a few ms and the dot said "connecting" forever.
        self.real_library()
        self.open(**self.driver('1.5.1.BUILD_DATECODE'))
        self.until(f'() => ({self.DOT})() === "dot wait" && document.getElementById("mouse-pop").textContent.includes("Connecting")')
        self.until(f'() => ({self.DOT})() === "dot warn"', timeout=20000)
        self.assertFalse(self.page.is_visible('#mouse-pop'), 'opens only when asked')
        self.page.wait_for_timeout(6000)                    # past the next re-check, which tries again
        self.assertEqual(self.ev(self.DOT), 'dot warn')
        self.assertTrue(self.page.text_content('#mouse-pop').startswith('Restart your computer.'))
        self.assertEqual(self.cdn, ['https://cdn.jsdelivr.net/npm/' + PINS['mouse'][0]], 'the library once')

    def test_old_driver_says_so_unasked_once(self):
        self.real_library()
        self.open(**self.driver('1.4.4.19984'))
        self.until('() => !document.getElementById("mouse-pop").hidden', timeout=20000)
        self.assertEqual(self.ev(self.DOT), 'dot warn')
        self.assertTrue(self.page.inner_text('#mouse-pop').startswith('Your 3Dconnexion driver is out of date.'))
        self.page.mouse.click(640, 60)
        self.page.close()
        self.open(**self.driver('1.4.4.19984'))   # the next time it waits to be asked
        self.until(f'() => ({self.DOT})() === "dot warn"', timeout=20000)
        self.page.wait_for_timeout(500)
        self.assertFalse(self.page.is_visible('#mouse-pop'))
        self.assertEqual(json.loads(self.told().read_text())['3dmouse-old'], '1.4.4.19984', 'kept in the project')
        self.page.close()
        self.open(**self.driver('1.4.5.20000'))   # another old version says so again
        self.until('() => !document.getElementById("mouse-pop").hidden', timeout=20000)

    def test_view_matrix_round_trip(self):
        self.open()
        before = self.state()
        self.ev('() => viewer.nav.setViewMatrix(viewer.nav.getViewMatrix())')
        after = self.state()
        self.assertNear(after['q'], before['q'], 1e-9)
        self.assertNear(after['target'], before['target'], 1e-6)

    def test_pushes_along_the_line_of_sight_change_nothing(self):
        # The library moves the camera toward the model when the cap is pushed in. In a flat view that
        # moves nothing on screen; it used to pile up until the grid drew through the parts.
        self.open()
        self.page.click('#iso')
        self.wait_look()
        centre = [0, 0, 25]
        s, far = self.ev('(p) => T.screen(p)', centre), self.state()['far']
        r = self.ev('''() => {
          const v = viewer.view, nav = viewer.nav;
          for (let i = 0; i < 200; i++) {
            const m = nav.getViewMatrix(), b = v.back();
            m[12] -= 50 * b.x; m[13] -= 50 * b.y; m[14] -= 50 * b.z;
            nav.setViewMatrix(m);
            T.draw();
          }
          const c = v.visibleBox().getCenter(new T.V());
          return { depth: v.target.clone().sub(c).dot(v.back()), log: nav.log.length };
        }''')
        self.assertNear(r['depth'], 0, 1e-6, 'the middle of the view stays level with the model')
        self.assertEqual(r['log'], 200)
        self.assertLess(self.state()['far'], far * 1.5)
        self.assertNear(self.ev('(p) => T.screen(p)', centre), s, 0.5)
        g = self.ev('() => T.gridThrough()')
        self.assertLess(g['through'] / g['parts'], 0.005, g)

    def test_turn_about_the_pivot(self):
        self.open()
        pivot = [-20, 0, 50]
        s = self.ev('(p) => T.screen(p)', pivot)
        self.ev('''(p) => {
          const nav = viewer.nav, axis = new T.V(0.3, 0.2, 1).normalize();
          for (let i = 0; i < 100; i++) {
            const turn = new T.M().makeTranslation(...p).multiply(new T.M().makeRotationAxis(axis, 0.01))
              .multiply(new T.M().makeTranslation(-p[0], -p[1], -p[2]));
            nav.setViewMatrix(turn.multiply(new T.M().fromArray(nav.getViewMatrix())).elements);
            T.draw();
          }
        }''', pivot)
        self.assertNear(self.ev('(p) => T.screen(p)', pivot), s, 0.5)
        self.assertNear(self.ev('() => T.ndc([0, 0, 25])')[:2], [0, 0], 1, 'the model stays in view')

    def test_keep_z_up_with_the_3d_mouse(self):
        self.open()
        self.page.click('#zup')
        self.ev('''() => {
          const nav = viewer.nav, turn = new T.M().makeRotationAxis(new T.V(1, 0.4, 0).normalize(), 0.3);
          nav.setViewMatrix(turn.multiply(new T.M().fromArray(nav.getViewMatrix())).elements);
        }''')
        self.assertNear(self.state()['right'][2], 0, 1e-6)

    # The library reads the view once, when a move starts, then sends where it has taken that view
    # each frame until the move ends. A 3D mouse that drifts never ends its move.
    DRIFT = '''() => {
      const nav = viewer.nav, base = new T.M().fromArray(nav.getViewMatrix()), ext = nav.getViewExtents();
      let k = 0;
      window.drift = { on: true };
      const step = () => {
        if (!drift.on) return;
        k++;
        const m = base.clone(); m.elements[12] += 0.01 * k;          // 0.01 mm a frame, sideways
        nav.setViewMatrix(m.elements);
        nav.setViewExtents(ext);                                   // and the size it read at the start
        requestAnimationFrame(step);
      };
      step();
    }'''

    def fit_while_drifting(self, fit):
        self.open()
        self.ev(self.DRIFT)
        self.page.wait_for_timeout(200)
        fit()
        self.wait_look()
        fitted = self.state()
        self.page.wait_for_timeout(800)                    # many frames of the 3D mouse after the fit
        after = self.state()
        self.ev('() => { drift.on = false; }')
        return fitted, after

    def test_a_fit_from_the_list_stays_while_the_3d_mouse_moves(self):
        # Double-clicking a row while the 3D mouse moved used to frame the part and then jump back
        # to the view the library had read when its move started.
        center = '''(names) => { const b = new T.Box(); for (const n of names) b.expandByObject(T.leaf(n).obj);
                     return b.getCenter(new T.V()).toArray(); }'''
        fitted, after = self.fit_while_drifting(lambda: self.row('Arm').locator('.name').dblclick())
        self.assertNear(after['half'], fitted['half'], 1e-6, 'the size stays')
        self.assertNear(self.ev('(p) => T.ndc(p)', self.ev(center, [BAR, HOOK]))[:2], [0, 0], 0.05, 'the arm stays in the middle')
        self.assertNear(after['q'], fitted['q'], 1e-6)

    def test_a_fit_from_a_key_or_button_stays_while_the_3d_mouse_moves(self):
        for fit in (lambda: self.page.keyboard.press('Meta+0'), lambda: self.page.click('#fit'),
                    lambda: self.row(POST).locator('.name').dblclick()):
            fitted, after = self.fit_while_drifting(fit)
            self.assertNear(after['half'], fitted['half'], 1e-6)
            self.assertNear(after['q'], fitted['q'], 1e-6)
            self.assertNear(self.ev('(p) => T.ndc(p)', fitted['target'])[:2], [0, 0], 0.05, 'what the fit put in the middle stays there')
            self.page.close()

    def test_3d_mouse_steps_add_to_the_view(self):
        # Each matrix it sends counts as a step from the one before it, so the steps add up the same
        # whether or not the viewer moved the view in between. Measured across the screen (right,
        # up): along the line of sight nothing shows.
        self.open()
        r = self.ev('''() => {
          const v = viewer.view, nav = viewer.nav, flat = (t) => [t.dot(v.right()), t.dot(v.up())];
          const base = new T.M().fromArray(nav.getViewMatrix());
          const t0 = flat(v.target.clone());
          const one = base.clone(); one.elements[12] += 5;
          nav.setViewMatrix(one.elements);
          const t1 = flat(v.target.clone());
          v.target.y += 30;                                  // the viewer moves the view itself
          const t2 = flat(v.target.clone());
          const two = one.clone(); two.elements[12] += 5;
          nav.setViewMatrix(two.elements);
          const t3 = flat(v.target.clone()), step = flat(new T.V(5, 0, 0));
          return { first: [t1[0] - t0[0], t1[1] - t0[1]], second: [t3[0] - t2[0], t3[1] - t2[1]], step };
        }''')
        self.assertNear(r['first'], r['step'], 1e-6)
        self.assertNear(r['second'], r['step'], 1e-6, 'the second step moves on from where the viewer put it')

    def test_zoom_pivot_and_hit_test(self):
        self.open()
        nav = 'viewer.nav'
        half = self.state()['half']
        self.ev('() => { const e = viewer.nav.getViewExtents(); viewer.nav.setViewExtents(e.map((x) => x / 2)); }')
        self.assertNear(self.state()['half'], half / 2, 1e-9)
        ext = self.ev('() => viewer.nav.getModelExtents()')
        self.assertNear(ext, [-40, -25, 0, 40, 25, 50], 0.01)
        self.ev('() => viewer.nav.setPivotPosition([1, 2, 3])')
        self.assertEqual(self.ev('() => viewer.nav.getPivotPosition()'), [1, 2, 3])
        look = '() => { %s.setLookFrom([-25, 0, 200]); %s.setLookDirection([0, 0, -1]); return %s.getLookAt(); }' % (nav, nav, nav)
        self.assertNear(self.ev(look), [-25, 0, 50], 1e-3)
        self.row(POST).locator('.eye').click()             # see-through parts aren't hit
        self.assertNear(self.ev(look), [-25, 0, 6], 1e-3)


# ---------------------------------------------------------------------------------------------
class ProjectChangesTest(Base):
    """The page follows the project on disk."""
    fresh_project = True

    def test_changed_stl_reloads(self):
        self.open()
        v0 = self.ev('() => T.leaf("%s").meshV' % PLATE)
        self.project.touch('stl/plate.stl', stl_box(-60, -25, 0, 60, 25, 6))
        self.until('(v) => T.leaf("%s").meshV !== v' % PLATE, v0)
        self.assertNear(self.ev('() => viewer.view.bounds.max.x'), 60, 1e-3)

    def test_view_json_change_keeps_each_parts_state(self):
        self.open()
        self.row(PLATE).locator('.eye').click()             # see-through
        data = json.loads((self.project.dir / 'view.json').read_text())
        data['parts'][2]['children'].pop()                   # Hook goes
        data['parts'].append({'name': 'Second post', 'stl': 'stl/post.stl', 'color': '#ff0000'})
        self.project.touch('view.json', json.dumps(data))
        self.until('() => T.rows().some((r) => r.name === "Second post") && !T.rows().some((r) => r.name === "%s")' % HOOK)
        self.assertEqual([r['name'] for r in self.rows()], [PLATE, POST, 'Arm (1)', BAR, 'Second post'])
        self.assertEqual(self.rows()[0]['eye'], 'ghost')
        self.until('() => T.leaf("Second post").obj !== null')
        self.assertEqual(self.ev('() => viewer.view.model.children.length'), 4)

    def test_bad_view_json_shows_a_banner_and_keeps_the_parts(self):
        self.open()
        good = (self.project.dir / 'view.json').read_text()
        self.project.touch('view.json', '{"parts": [')
        self.until('() => !document.getElementById("banner").hidden')
        self.assertIn("Can't load the project: view.json is not valid JSON", self.page.inner_text('#banner'))
        self.assertEqual(len(self.rows()), 5)
        self.project.touch('view.json', good)
        self.until('() => document.getElementById("banner").hidden')

    def test_older_tag_when_the_agents_latest_version_does_not_render(self):
        """D7: a failed run writes behind into out/shown.json; the title gets "older", made like the
        preview tag, with the times and the first failed line in its tooltip, and the parts stay."""
        self.open()
        d = self.project.dir
        text = 'width = 40;\n'
        (d / 'plate.scad').write_text(text)
        (d / 'out').mkdir()
        (d / 'out' / 'shown.scad').write_text(text)
        info = {'design': 'plate.scad', 'at': '2026-12-17T14:32:05', 'mode': 'round',
                'sha1': hashlib.sha1(text.encode()).hexdigest()}
        why = 'FAILED: plate: ERROR: Parser error in file plate.scad, line 3'
        late = {**info, 'behind': {'at': '2026-12-17T14:40:11', 'mode': 'live', 'why': why}}
        self.project.touch('out/shown.json', json.dumps(late))
        # A scene is taken on its second same read: three reads after the touch, the page has it.
        for _ in range(3):
            with self.page.expect_response(lambda r: r.url.split('?')[0].endswith('/scene.json'), timeout=10000):
                pass
        self.assertEqual(self.page.locator('#title .older').count(), 0, 'view.json names no design yet')
        data = json.loads((d / 'view.json').read_text())
        self.project.touch('view.json', json.dumps({**data, 'customize': {'openscad': 'plate.scad'}}))
        self.until('() => !!document.querySelector("#title .older")')
        tag = self.page.locator('#title .older')
        self.assertEqual(tag.inner_text(), 'older')
        self.assertEqual(tag.get_attribute('class'), 'preview-tag older')
        self.assertEqual(tag.get_attribute('title'),
                         'The latest version failed at 14:40, so this is the version from 14:32. Why: ' + why)
        self.assertEqual(len(self.rows()), 5, 'the parts stay')
        # Another design's snapshot says nothing of this one.
        self.project.touch('out/shown.json', json.dumps({**late, 'design': 'other.scad'}))
        self.until('() => !document.querySelector("#title .older")')
        self.project.touch('out/shown.json', json.dumps(late))
        self.until('() => !!document.querySelector("#title .older")')
        # The next snapshot clears it.
        self.project.touch('out/shown.json', json.dumps({**info, 'at': '2026-12-17T14:45:00'}))
        self.until('() => !document.querySelector("#title .older")')
        self.assertEqual(self.page.inner_text('#title'), 'Sample: a plate with a post and an arm')

    def test_stopped_server_shows_a_banner(self):
        self.open()
        self.project.stop()
        self.until('() => document.getElementById("banner").textContent.includes("The viewer stopped")')
        self.project.start()
        self.until('() => document.getElementById("banner").hidden')

    def test_a_server_older_than_its_code_shows_a_banner(self):
        self.open()
        start = self.project.srv.code
        self.project.srv.code = {**start, next(f for f in start if f.endswith('serve.py')): (0, 0, '')}     # as if it changed since
        self.until('() => document.getElementById("banner").textContent.includes("updated while it ran")')
        self.assertIn('restart it, then reload this page', self.page.inner_text('#banner'))
        self.project.srv.code = start
        self.until('() => document.getElementById("banner").hidden')

    def test_a_file_with_no_directions_isnt_black(self):
        self.project.touch('stl/plate.stl', stl_box(-40, -25, 0, 40, 25, 6))       # its triangles' directions are 0 0 0
        self.open()
        n = self.ev("""() => { const g = T.leaf("%s").obj.children[0]?.geometry ?? T.leaf("%s").obj.geometry, n = g.attributes.normal; const out = [];
          for (let i = 0; i < n.count; i++) out.push(Math.hypot(n.getX(i), n.getY(i), n.getZ(i))); return out; }""" % (PLATE, PLATE))
        self.assertEqual(len(n), 36)
        for x in n:
            self.assertAlmostEqual(x, 1, places=5)

    def test_part_that_wont_load_gets_a_mark(self):
        self.open()
        mesh = self.ev('() => T.leaf("%s").obj.uuid' % PLATE)
        cases = ((b'', 'the file is empty'), (b'solid empty\nendsolid empty\n', 'not a valid STL file'),
                 (b'x' * 80 + struct.pack('<I', 0), 'no shapes in the file'))
        for data, why in cases:
            self.project.touch('stl/plate.stl', data)
            self.until('(w) => (T.rows()[0].bad ?? "").includes(w)', why)
            bad = self.rows()[0]['bad']
            self.assertTrue(bad.startswith("Can't open stl/plate.stl: " + why), bad)
            self.assertTrue(bad.endswith('Showing the last version.'), bad)
            self.assertEqual(self.ev('() => T.leaf("%s").obj.uuid' % PLATE), mesh, 'the old mesh stays')
        self.project.touch('stl/plate.stl', stl_box(-40, -25, 0, 40, 25, 6))
        self.until('() => T.rows()[0].bad === null')

    def test_file_changed_again_while_loading_loads_the_newest(self):
        self.open()
        held = []
        self.page.route('**/stl/plate.stl*', lambda r: held.append(r) if not held else r.continue_())
        self.project.touch('stl/plate.stl', stl_box(-50, -25, 0, 50, 25, 6))
        self.wait_for(lambda: held)
        v1 = self.ev('() => T.leaf("%s").v' % PLATE)
        self.project.touch('stl/plate.stl', stl_box(-60, -25, 0, 60, 25, 6))
        self.until('(v) => T.leaf("%s").v !== v' % PLATE, v1)
        held[0].fulfill(status=200, body=stl_box(-50, -25, 0, 50, 25, 6))      # the first change lands late
        self.until('() => { const l = T.leaf("%s"); return !l.loading && l.meshV === l.v; }' % PLATE)
        self.assertNear(self.ev('() => viewer.view.bounds.max.x'), 60, 1e-3)

    def test_file_deleted_while_open_gets_a_mark(self):
        self.open()
        post = self.project.dir / 'stl/post.stl'
        data = post.read_bytes()
        post.unlink()
        self.until('() => T.rows()[1].bad === "File not found"')
        self.project.touch('stl/post.stl', data)
        self.until('() => T.rows()[1].bad === null')

    def test_hidden_part_too_big_to_peek_shows_its_size(self):
        with open(self.project.dir / 'stl/huge.stl', 'wb') as f:
            f.truncate(60 * 2 ** 20)                    # 60 MiB of nothing, written in no time
        data = json.loads((self.project.dir / 'view.json').read_text())
        data['parts'].append({'name': 'Huge', 'stl': 'stl/huge.stl', 'hidden': True})
        self.project.touch('view.json', json.dumps(data))
        asked = []
        self.open(routes=[('**/stl/huge.stl*', lambda r: (asked.append(r.request.url), r.continue_()))])
        self.assertIn('63 MB', self.row('Huge').inner_text())
        self.row('Huge').hover()
        self.page.wait_for_timeout(700)
        self.assertEqual((asked, self.ev('() => T.leaf("Huge").obj')), ([], None), 'hovering it loads nothing')

    def test_missing_file_gets_a_mark(self):
        data = json.loads((self.project.dir / 'view.json').read_text())
        data['parts'].append({'name': 'Ghost file', 'stl': 'stl/nothing.stl'})
        self.project.touch('view.json', json.dumps(data))
        self.open()
        self.assertEqual(self.rows()[-1]['bad'], 'File not found')


# ---------------------------------------------------------------------------------------------
BOARD = make_sample.sample_board()       # 40 × 30 board, 1.6 thick, top at z = 0; U1, R1–R3, D1 on it
WORLD_BOX = '''(path) => { const l = viewer.parts.leaves.get(path); l.obj.updateMatrixWorld(true);
  const b = new viewer.view.bounds.constructor().setFromObject(l.obj.children[0], true); return [...b.min.toArray(), ...b.max.toArray()]; }'''


def step_view(dir, **board):
    (dir / 'board.step').write_text(BOARD)
    (dir / 'view.json').write_text(json.dumps({'title': 'Board on a plate', 'parts': [
        {'name': PLATE, 'stl': 'stl/plate.stl', 'color': '#b9bec4'},
        dict({'name': 'Board', 'step': 'board.step', 'at': [-20, -15, 7.6]}, **board),
        {'name': 'Red board', 'step': 'board.step', 'color': '#ff0000', 'hidden': True},
        {'name': 'Arm', 'at': [0, 0, 10], 'turn': [0, 0, 90], 'children': [{'name': BAR, 'stl': 'stl/arm/bar.stl'}]}]}))


class StepTest(Base):
    """STEP parts: read in a worker into the parts inside, with the file's colors; "at" and "turn"."""
    reads_step = True

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        step_view(cls.shared.dir)

    def test_parts_inside_named_by_ref(self):
        self.open()
        self.until('() => viewer.parts.leaves.has("Board / PCB")')
        self.assertEqual([(r['name'], r['fold']) for r in self.rows()],
                         [(PLATE, None), ('Board (6)', '▸'), ('Red board', None), ('Arm (1)', '▾'), (BAR, None)],
                         'a read STEP file starts folded: a board has hundreds of parts')
        self.unfold('Board')
        self.assertEqual([r['name'] for r in self.rows()],
                         [PLATE, 'Board (6)', 'D1 · LED_5050', 'PCB', 'R 0603 (3)', 'U1 · SOIC-8', 'Red board', 'Arm (1)', BAR])
        self.assertEqual(self.rows()[4]['fold'], '▸', 'parts placed more than once start folded')
        self.row('R 0603').locator('.fold').click()
        self.assertEqual([r['name'] for r in self.rows()[4:8]], ['R 0603 (3)', 'R1', 'R2', 'R3'])
        self.assertEqual(self.ev('() => [...viewer.parts.leaves.keys()].filter((k) => k.startsWith("Board"))'),
                         ['Board / D1 · LED_5050', 'Board / PCB', 'Board / R_0603 / R1', 'Board / R_0603 / R2',
                          'Board / R_0603 / R3', 'Board / U1 · SOIC-8'])
        self.assertEqual([r['eye'] for r in self.rows() if r['name'] == 'Red board'], ['hidden'])

    def sweep(self, *rows):
        """The mouse 50 ms on each of these rows, then away. The page's own clock times it, so however
        slow the computer, the mouse leaves before the wait for a read ends."""
        self.ev('''async (paths) => { for (const p of paths) {
            const r = [...document.querySelectorAll('#parts .row')].find((r) => r.dataset.path === p);
            r.dispatchEvent(new MouseEvent('mouseenter'));
            if (viewer.parts.hotRow !== p) throw new Error('not hovered: ' + p);
            await new Promise((ok) => { setTimeout(ok, 50); });
            r.dispatchEvent(new MouseEvent('mouseleave')); } }''', list(rows))

    def test_hovering_a_hidden_step_file_reads_it_and_shows_it_see_through(self):
        self.open()
        read = '() => viewer.parts.files.get("Red board")'
        self.sweep('Red board')                             # gone before the wait: a sweep down the list reads nothing
        self.page.wait_for_timeout(700)
        self.assertIsNone(self.ev(read))
        self.row('Red board').hover()
        pcb = '() => viewer.parts.leaves.get("Red board / PCB")?.obj?.visible === true'
        self.until(pcb, timeout=30000)
        look = '(p) => { const o = viewer.parts.leaves.get(p).obj; return [o.visible, o.children[0].material.opacity]; }'
        self.assertEqual(self.ev(look, 'Red board / PCB'), [True, 0.4], 'read, then shown see-through')
        self.assertEqual(self.ev(look, PLATE), [True, 0.25], "the list drawn again after the read kept the hover")
        self.page.mouse.move(1000, 30)
        self.assertFalse(self.ev(look, 'Red board / PCB')[0])
        self.assertEqual(self.ev(look, PLATE), [True, 1])
        self.assertEqual(self.ev('() => viewer.parts.leaves.get("Red board / PCB").state'), 'hidden')

    def test_moving_on_to_another_row_before_the_wait_reads_nothing(self):
        self.open()
        self.sweep('Red board', PLATE)
        self.page.wait_for_timeout(700)
        self.assertIsNone(self.ev('() => viewer.parts.files.get("Red board")'))

    def test_read_errors_say_why(self):
        for status, why in ((500, 'error 500'), (200, 'the file is empty')):
            self.open(routes=[('**/board.step*', functools.partial(lambda s, r: r.fulfill(status=s, body=b''), status))])
            self.assertEqual([r['bad'] for r in self.rows() if r['name'] == 'Board'], ["Can't open board.step: " + why])
            self.page.close()
            self.page = None

    def test_a_reader_that_stops_says_so_and_the_next_file_still_reads(self):
        first = [True]

        def worker(r):
            if first[0]:
                first[0] = False
                r.fulfill(status=200, content_type='text/javascript', body='throw new Error("out of memory")')
            else:
                r.continue_()
        self.open(routes=[('**/step-worker.js', worker)])
        bad = [r['bad'] for r in self.rows() if r['name'] == 'Board'][0]
        self.assertTrue(bad.startswith("Can't open board.step: ") and 'out of memory' in bad, bad)
        self.row('Red board').hover()
        self.until('() => viewer.parts.leaves.get("Red board / PCB")?.obj?.visible === true', timeout=30000)

    def test_colors_from_the_file(self):
        self.open()
        self.until('() => viewer.parts.leaves.has("Board / PCB")')
        self.unfold('Board')
        rows = {r['name']: r for r in self.rows()}
        self.assertEqual(rows['PCB']['swatch'], 'rgb(26, 102, 51)')           # COLOUR_RGB 0.1, 0.4, 0.2
        self.assertEqual(rows['D1 · LED_5050']['swatch'], 'rgb(242, 242, 230)')
        m = self.ev('''() => { const m = viewer.parts.leaves.get("Board / R_0603 / R1").obj.children[0];
          const c = m.geometry.attributes.color; const seen = new Set();
          for (let i = 0; i < c.count; i++) seen.add([c.getX(i), c.getY(i), c.getZ(i)].map((x) => x.toFixed(3)).join());
          return { vc: m.material.vertexColors, color: m.material.color.getHex(), colors: [...seen].sort() }; }''')
        self.assertEqual((m['vc'], m['color']), (True, 0xffffff))
        self.assertEqual(m['colors'], ['0.010,0.010,0.010', '0.604,0.604,0.604'], 'black body, tin ends (linear)')
        lines = self.ev('() => viewer.parts.leaves.get("Board / PCB").obj.children[1].geometry.attributes.position.count')
        self.assertEqual(lines, 24, "a box's 12 edges, not its face diagonals")

    def test_at_and_turn(self):
        self.open()
        self.assertNear(self.ev(WORLD_BOX, 'Board / PCB'), [-20, -15, 6, 20, 15, 7.6], 1e-4)
        self.assertNear(self.ev(WORLD_BOX, 'Board / D1 · LED_5050'), [9.5, -2.5, 7.6, 14.5, 2.5, 9.2], 1e-4)
        # The bar, box(-20, -5, 38, 30, 5, 46), turned 90° about z, then up 10.
        self.assertNear(self.ev(WORLD_BOX, 'Arm / ' + BAR), [-5, -20, 48, 5, 30, 56], 1e-4)
        self.assertNear(self.ev('() => viewer.view.bounds.max.z'), 56, 1e-3)

    def test_hover_keeps_a_part_insides_colors_and_fades_its_neighbors(self):
        self.open()
        self.until('() => viewer.parts.leaves.get("Board / PCB")?.obj')
        look = '(p) => { const m = viewer.parts.leaves.get(p).obj.children[0].material; return [m.vertexColors, m.color.getHex(), m.opacity]; }'
        self.unfold('Board')
        self.row('PCB').hover()
        self.assertEqual(self.ev(look, 'Board / PCB'), [True, 0xffffff, 1], "the file's own colors")
        self.assertEqual(self.ev(look, 'Board / D1 · LED_5050')[2], 0.25)
        self.page.mouse.move(1000, 30)
        self.assertEqual(self.ev(look, 'Board / D1 · LED_5050')[2], 1)

    def test_hit_and_hover_name_a_part_inside(self):
        self.open()
        x, y = self.ev('() => T.screen([12, 0, 9.2])')                       # the top of D1
        self.assertEqual(self.ev('([x, y]) => T.hitAt(x, y).path', [x, y]), 'Board / D1 · LED_5050')

    def test_color_in_view_json_wins(self):
        self.open()
        self.row('Red board').locator('.eye').click()
        self.until('() => viewer.parts.leaves.has("Red board / PCB") && viewer.parts.leaves.get("Red board / PCB").obj')
        self.unfold('Board')
        self.unfold('Red board')
        rows = [r for r in self.rows() if r['name'] in ('PCB', 'D1 · LED_5050')]
        self.assertEqual([r['swatch'] for r in rows], ['rgb(242, 242, 230)', 'rgb(26, 102, 51)', 'rgb(255, 0, 0)', 'rgb(255, 0, 0)'])
        self.assertEqual(self.ev('() => { const m = viewer.parts.leaves.get("Red board / PCB").obj.children[0].material; return [m.vertexColors, m.color.getHex()]; }'),
                         [False, 0xff0000])
        self.assertTrue(all(r['eye'] == 'shown' for r in self.rows() if r['name'] in ('PCB', 'D1 · LED_5050')))


NO_READER = "Can't open board.step: couldn't get the STEP reader (occt-import-js.wasm) from jsDelivr. " + ASK
BAD_COPY = ("Can't open board.step: the offline copy of the STEP reader (occt-import-js.wasm) doesn't match "
            "the kit's hash. " + ASK)


class StepReaderTest(Base):
    """The STEP reader's wasm: this computer's offline copy if there is one, else jsDelivr, both
    checked against pins.js; when neither works, the file's row says so and the rest still shows."""
    reads_step = True

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        step_view(cls.shared.dir)

    def setUp(self):
        super().setUp()
        self.cdn = []                                  # what the page asked jsDelivr for

    def offline(self, data):
        f = serve.LIBS[0] / PINS['step'][0]
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)
        self.addCleanup(shutil.rmtree, serve.LIBS[0])

    def jsdelivr(self, answer):
        """A route for jsDelivr that notes each request, then answers with answer(route)."""
        return (JSDELIVR, lambda r: (self.cdn.append(r.request.url), answer(r)))

    def board(self):
        return next(r for r in self.rows() if r['name'].startswith('Board'))

    def test_the_offline_copy_and_nothing_from_jsdelivr(self):
        self.offline(pinned('step'))
        self.open(routes=[self.jsdelivr(lambda r: r.abort())])
        self.assertEqual((self.board()['name'], self.board()['bad']), ('Board (6)', None))
        self.assertEqual(self.cdn, [])

    def test_from_jsdelivr_with_no_offline_copy(self):
        self.open(routes=[self.jsdelivr(from_cache)])
        self.assertEqual((self.board()['name'], self.board()['bad']), ('Board (6)', None))
        self.assertEqual(self.cdn, ['https://cdn.jsdelivr.net/npm/' + PINS['step'][0]])

    def test_the_policy_is_on_and_the_reader_runs_under_it(self):
        self.open(routes=[self.jsdelivr(from_cache)])
        self.assertEqual((self.board()['name'], self.board()['bad']), ('Board (6)', None))
        got = self.ev("""async () => Promise.all(['./', 'step-worker.js'].map(async (u) =>
          (await fetch(u)).headers.get('content-security-policy')))""")
        self.assertEqual(got, [serve.POLICY, serve.WORKER_POLICY])

    def test_what_the_policy_blocks_fails_the_test(self):
        self.open()
        self.ev("""() => {
          new Image().src = 'https://example.invalid/x.png';
          document.head.append(Object.assign(document.createElement('script'), { textContent: 'window.ran = 1' }));
        }""")
        self.page.wait_for_timeout(300)
        self.assertIsNone(self.ev('() => window.ran ?? null'), 'an injected inline script doesn\'t run')
        self.assertEqual(sorted(self.errors), ['Content-Security-Policy blocked https://example.invalid/x.png (img-src)',
                                               'Content-Security-Policy blocked inline (script-src-elem)'])
        self.errors.clear()

    def test_jsdelivr_out_of_reach_says_what_to_do(self):
        for answer in (lambda r: r.abort(), lambda r: r.fulfill(status=404, headers=ACAO, body='')):
            self.open(routes=[self.jsdelivr(answer)])
            self.assertEqual(self.board()['bad'], NO_READER)
            self.assertEqual([r['bad'] for r in self.rows() if r['name'] == PLATE], [None], 'the rest still shows')
            self.assertTrue(self.ev('(p) => !!viewer.parts.leaves.get(p).obj', PLATE))
            self.page.close()
            self.page = None

    def test_other_bytes_from_jsdelivr_are_refused(self):
        bad = bytearray(pinned('step'))
        bad[1000] ^= 1
        self.open(routes=[self.jsdelivr(lambda r: r.fulfill(status=200, headers=ACAO, content_type='application/wasm',
                                                            body=bytes(bad)))])
        self.assertEqual(self.board()['bad'], NO_READER)

    def test_an_offline_copy_with_other_bytes_is_refused_not_passed_over(self):
        self.offline(pinned('step')[:-1])
        self.open(routes=[self.jsdelivr(from_cache)])
        self.assertEqual(self.board()['bad'], BAD_COPY)
        self.assertEqual(self.cdn, [], "whoever put the copy there wants it: no quiet download")


class CadTreeTest(Base):
    """A STEP file from a CAD program keeps its component tree, every level of it, in its order."""
    reads_step = True

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        (cls.shared.dir / 'machine.step').write_text(make_sample.sample_machine())
        (cls.shared.dir / 'view.json').write_text(json.dumps({'title': 'Machine', 'parts': [
            {'name': PLATE, 'stl': 'stl/plate.stl'}, {'name': 'Machine', 'step': 'machine.step'}]}))

    def test_tree_as_the_cad_program_has_it(self):
        self.open()
        self.until('() => viewer.parts.leaves.has("Machine / Frame:1")')
        self.unfold('Machine')
        self.assertEqual([r['name'] for r in self.rows()],
                         [PLATE, 'Machine (8)', 'Frame:1', 'Front axle:1 (2)', 'Wheel:1', 'Wheel:2', 'Rear axle:1 (2)',
                          'Wheel:1', 'Wheel:2', 'Cab:1', 'Bolt:1', 'Bolt:2'],
                         "the program's order and names, sub-assemblies kept, no groups made up")

    def test_parts_in_a_sub_assembly_each_in_place(self):
        self.open()
        self.until('() => viewer.parts.leaves.get("Machine / Rear axle:1 / Wheel:2")?.obj')
        box = lambda path: self.ev('(f) => (%s)("Machine / %s")' % (WORLD_BOX, path))
        for path, (x, y) in [('Front axle:1 / Wheel:1', (10, -8)), ('Rear axle:1 / Wheel:2', (50, 38)), ('Bolt:2', (5, 25))]:
            b = box(path)
            self.assertNear(((b[0] + b[3]) / 2, (b[1] + b[4]) / 2), (x, y), 0.01, path)
        self.unfold('Machine')
        self.assertEqual({r['name']: r['swatch'] for r in self.rows()}['Cab:1'], 'rgb(179, 51, 51)')   # COLOUR_RGB 0.7, 0.2, 0.2


class BoardFileTest(Base):
    """A file whose parts are named like a board's (R10, U1) is listed as a board, even where a
    footprint has parts of its own, whichever program wrote it. The same file with its copies named
    as a CAD program names them ("R10:1") keeps its tree, in the file's order."""
    reads_step = True

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        (cls.shared.dir / 'a.step').write_text(make_sample.sample_module_board())
        (cls.shared.dir / 'b.step').write_text(make_sample.sample_module_board(cad_names=True))
        (cls.shared.dir / 'view.json').write_text(json.dumps({'title': 'Boards', 'parts': [
            {'name': 'First', 'step': 'a.step'}, {'name': 'Second', 'step': 'b.step', 'at': [50, 0, 0]}]}))

    def test_board_list_by_part_names(self):
        self.open()
        self.until('() => viewer.parts.leaves.has("First / PCB") && viewer.parts.leaves.has("Second / PCB:1")')
        self.unfold('First')
        self.unfold('R 0603')
        self.unfold('Second')
        self.assertEqual([r['name'] for r in self.rows()],
                         ['First (6)', 'Logo', 'PCB', 'R 0603 (2)', 'R2', 'R10', 'U1 · ESP32_module (2)', 'Chip', 'Shield',
                          'Second (6)', 'PCB:1', 'R10:1', 'R2:1', 'U1:1 (2)', 'Chip', 'Shield', 'Logo'],
                         'a board: sorted, R2 before R10, a label is no name, the empty footprint left out; '
                         'CAD names: the tree in the file\'s order')
        self.assertNear(self.ev(WORLD_BOX, 'First / U1 · ESP32_module / Shield'), [6, 11, 1, 14, 19, 2], 1e-4)


class StepChangesTest(Base):
    """A STEP part follows its file and view.json."""
    reads_step = True
    fresh_project = True

    def setUp(self):
        super().setUp()
        step_view(self.project.dir)

    def test_moving_it_in_view_json_reads_nothing_again(self):
        self.open()
        self.ev('() => { viewer.parts.files.get("Board").tree.seen = true; }')
        data = json.loads((self.project.dir / 'view.json').read_text())
        data['parts'][1].update(at=[0, 0, 7.6], turn=[0, 0, 90])
        self.project.touch('view.json', json.dumps(data))
        self.until('() => viewer.parts.leaves.get("Board / PCB").place.elements[12] === 0')
        self.assertEqual([r['fold'] for r in self.rows() if r['name'].startswith('Board')], ['▸'], 'still folded')
        self.assertNear(self.ev(WORLD_BOX, 'Board / PCB'), [-30, 0, 6, 0, 40, 7.6], 1e-4)
        self.assertTrue(self.ev('() => viewer.parts.files.get("Board").tree.seen'), 'the file was not read again')

    def test_changed_file_read_again_keeping_each_parts_state(self):
        self.open()
        self.until('() => viewer.parts.leaves.has("Board / PCB")')
        self.unfold('Board')
        self.row('R 0603').locator('.fold').click()                     # a group inside, opened
        self.row('U1').locator('.eye').click()
        self.row('U1').locator('.eye').click()                          # U1 hidden
        spot = "CARTESIAN_POINT('',(32.,15.,0.))"
        self.assertEqual(BOARD.count(spot), 1)
        self.project.touch('board.step', BOARD.replace(spot, "CARTESIAN_POINT('',(36.,15.,0.))"))
        self.until('(f) => (%s)("Board / D1 · LED_5050")[0] > 13' % WORLD_BOX)
        self.assertEqual(self.ev('() => viewer.parts.leaves.get("Board / U1 · SOIC-8").state'), 'hidden')
        self.assertEqual([r['fold'] for r in self.rows() if r['name'].startswith(('Board', 'R 0603'))], ['▾', '▾'],
                         'opened stays open, the group inside too')
        self.assertFalse(self.ev('() => viewer.parts.leaves.get("Board / U1 · SOIC-8").obj?.visible ?? false'))

    def test_bad_file_gets_a_mark_and_keeps_the_last_good_one(self):
        self.open()
        mesh = self.ev('() => viewer.parts.leaves.get("Board / PCB").obj.uuid')
        self.project.touch('board.step', 'not a step file')
        self.until('() => (T.rows().find((r) => r.name.startsWith("Board")).bad ?? "").includes("t open board.step")')
        bad = [r for r in self.rows() if r['name'].startswith('Board')][0]['bad']
        self.assertEqual(bad, "Can't open board.step: not a readable STEP file. Showing the last version.")
        self.assertEqual(self.ev('() => viewer.parts.leaves.get("Board / PCB").obj.uuid'), mesh)
        self.project.touch('board.step', BOARD)
        self.until('() => T.rows().find((r) => r.name.startsWith("Board")).bad === null')

    def test_unreadable_file_first_time(self):
        (self.project.dir / 'board.step').write_text('not a step file')
        self.open()
        self.assertEqual([r['bad'] for r in self.rows() if r['name'] == 'Board'],
                         ["Can't open board.step: not a readable STEP file"])


# ---------------------------------------------------------------------------------------------
class NotesTest(Base):
    """The picture with marks: tools, editing, undo, crop, zoom, saving."""

    def picture(self, viewport=WIDE):
        self.open(viewport=viewport)
        self.page.click('#t-comment')
        self.page.locator('#annotate').wait_for(state='visible')
        self.box = self.ev('() => { const r = viewer.notes.svg.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }')
        self.k = self.ev('() => viewer.notes.k')

    def at(self, fx, fy):
        """A page spot at fractions of the middle half of the picture on screen, clear of the parts
        list and the view box, which sit over the picture."""
        l, t, w, h = self.box
        return (l + (0.25 + 0.5 * fx) * w, t + (0.25 + 0.5 * fy) * h)

    def raw(self, fx, fy):
        """A page spot at fractions of the whole picture on screen."""
        l, t, w, h = self.box
        return (l + fx * w, t + fy * h)

    def pic(self, spot):
        """Picture px of a page spot."""
        return [(spot[0] - self.box[0]) * self.k, (spot[1] - self.box[1]) * self.k]

    def screen_of(self, p):
        return (self.box[0] + p[0] / self.k, self.box[1] + p[1] / self.k)

    def tool(self, name):
        self.page.click('#annotate button.tool[data-tool=%s]' % name)

    def marks(self):
        return self.ev('() => viewer.notes.marks')

    def notes(self):
        return self.ev('() => ({ sel: viewer.notes.sel, crop: viewer.notes.crop, zoom: viewer.notes.zoom, ox: viewer.notes.ox })')

    def done(self):
        return self.page.locator('#annotate button.primary')

    def test_opens_with_the_view(self):
        self.picture()
        self.assertFalse(self.page.is_visible('.afit'))
        on = self.ev('() => [...document.querySelectorAll("#annotate .on")].map((b) => b.dataset.tool ?? b.dataset.color ?? b.dataset.width)')
        self.assertEqual(on, ['pen', '#e03131', '4'])
        self.assertEqual(self.page.locator('#annotate .ahint').count(), 0, 'no help line: it cluttered the bar')
        self.assertEqual(self.page.locator('#annotate button:text-is("Undo")').count(), 0, 'undo is the keys only')
        self.assertEqual(self.ev('() => getComputedStyle(document.querySelector("#annotate .abar")).backgroundColor'), 'rgb(27, 42, 74)')
        size = self.ev('() => [viewer.notes.W, viewer.notes.H, viewer.view.width, viewer.view.height]')
        self.assertNear(size[0] / size[1], size[2] / size[3], 0.01)

    def test_view_moves_until_the_first_mark(self):
        self.picture()
        half = lambda: self.ev('() => viewer.view.half')
        locked = lambda: self.ev('() => [viewer.notes.locked, viewer.view.locked, document.getElementById("cubebox").classList.contains("locked")]')
        mid = self.at(0.5, 0.5)
        self.page.mouse.move(*mid)
        h = half(); self.page.mouse.wheel(0, -300); self.until('() => viewer.view.half < %r' % h)
        pos = self.ev('() => viewer.view.camera.position.toArray()')
        self.drag(self.at(0.5, 0.5), self.at(0.6, 0.55), button='right')
        self.assertNotEqual(self.ev('() => viewer.view.camera.position.toArray()'), pos, 'a right drag moves the view')
        self.tool('crop')
        self.drag(self.at(0.2, 0.2), self.at(0.8, 0.8))
        self.assertEqual(locked(), [False, False, False], 'a crop leaves the view free')
        h = half(); self.page.mouse.move(*mid); self.page.mouse.wheel(0, 300); self.until('() => viewer.view.half > %r' % h)
        self.tool('pen')
        self.drag(self.at(0.4, 0.4), self.at(0.5, 0.45))
        self.assertEqual(locked(), [True, True, True], 'the first mark locks it')
        h, zoom, q = half(), self.notes()['zoom'], self.state()['q']
        self.page.mouse.move(*mid); self.page.mouse.wheel(0, -300)
        self.until('() => viewer.notes.zoom > %r' % zoom)
        self.page.keyboard.press('Meta+0')
        self.assertTrue(self.ev('() => document.querySelector("#annotate .exit").classList.contains("glow")'))
        self.assertEqual(self.page.inner_text('#annotate .amsg'), 'Save or discard your marks to move the view')
        msg = self.ev('''() => { const m = document.querySelector("#annotate .amsg"), b = document.querySelector("#annotate .abar").getBoundingClientRect(),
          r = m.getBoundingClientRect(); return [r.top >= b.bottom, r.right <= innerWidth, r.left >= 0, m.scrollWidth <= m.clientWidth]; }''')
        self.assertEqual(msg, [True, True, True, True], 'the message hangs under the bar, all of it on screen')
        self.assertTrue(self.ev('() => viewer.notes.bubble.hidden'), 'a key has no spot for a bubble')
        self.page.click('#fit')
        self.assertFalse(self.ev('() => viewer.notes.bubble.hidden'), 'Fit, in the grey box, gets one')
        self.assertEqual(half(), h, 'the wheel, Fit and ⌘0 leave the view put')
        self.assertEqual(self.state()['q'], q, 'and its turn')
        shown = self.ev('() => viewer.parts.states()')
        self.page.locator('#parts .eye').nth(1).click()
        self.assertNotEqual(self.ev('() => viewer.parts.states()'), shown, 'parts still hide')
        self.page.keyboard.press('Meta+z')
        self.assertEqual(locked(), [False, False, False], 'undoing the last mark frees it again')
        h = half(); self.page.mouse.move(*mid); self.page.mouse.wheel(0, -300); self.until('() => viewer.view.half < %r' % h)

    def test_a_mark_being_drawn_holds_the_view(self):
        self.picture()
        q = self.state()['q']
        self.page.mouse.move(*self.at(0.4, 0.4))
        self.page.mouse.down()
        self.page.mouse.move(*self.at(0.45, 0.42))
        self.assertTrue(self.ev('() => viewer.view.locked'), 'locked from the press, before the mark is done')
        self.page.keyboard.press('Meta+0')
        self.page.mouse.move(*self.at(0.5, 0.45))
        self.page.mouse.up()
        self.assertEqual(self.state()['q'], q, '⌘0 mid-stroke left the view put')
        self.assertEqual(len(self.marks()), 1)
        self.page.keyboard.press('Meta+z')
        self.page.mouse.click(*self.at(0.4, 0.4))             # a pen click draws nothing
        self.assertEqual(self.ev('() => [viewer.notes.marks.length, viewer.view.locked]'), [0, False])

    def test_undo_brings_no_mark_back_onto_a_moved_view(self):
        self.picture()
        self.drag(self.at(0.4, 0.4), self.at(0.5, 0.45))
        self.tool('select')
        pick = self.at(0.45, 0.425)
        self.page.mouse.click(*pick)
        self.page.keyboard.press('Delete')
        self.assertFalse(self.ev('() => viewer.view.locked'))
        self.page.keyboard.press('Meta+z')
        self.assertEqual(len(self.marks()), 1, 'with the view where it was, undo brings it back')
        self.page.mouse.click(*pick)
        self.page.keyboard.press('Delete')
        h = self.ev('() => viewer.view.half')
        self.page.mouse.move(*self.at(0.5, 0.5)); self.page.mouse.wheel(0, -300)
        self.until('() => viewer.view.half < %r' % h)
        self.page.wait_for_timeout(100)
        self.page.keyboard.press('Meta+z')
        self.assertEqual(self.ev('() => [viewer.notes.marks.length, viewer.view.locked]'), [0, False],
                         'after the view moved, the old mark would point at the wrong spot')

    def test_a_3d_mouse_push_glows_after_a_moment(self):
        self.picture()
        self.drag(self.at(0.4, 0.4), self.at(0.5, 0.45))
        glows = '() => document.querySelector("#annotate .exit").classList.contains("glow")'
        self.ev('() => viewer.view.free(true)')
        self.assertFalse(self.ev(glows), 'one nudge from the 3D mouse is not yet a push')
        self.ev('() => new Promise((ok) => { const t0 = performance.now(); const id = setInterval(() => { viewer.view.free(true); if (performance.now() - t0 > 400) { clearInterval(id); ok(); } }, 16); })')
        self.assertTrue(self.ev(glows))
        self.assertTrue(self.ev('() => viewer.notes.bubble.hidden'), 'the 3D mouse has no spot for a bubble')

    def test_a_click_on_the_locked_view_says_what_to_do(self):
        self.picture()
        self.drag(self.at(0.4, 0.4), self.at(0.5, 0.45))
        glows = '() => document.querySelector("#annotate .exit").classList.contains("glow")'
        bubble = '() => { const b = viewer.notes.bubble; return b.hidden ? null : [b.innerText, b.getBoundingClientRect().toJSON()]; }'
        box = self.page.locator('#cubebox').bounding_box()
        x, y = box['x'] + 4, box['y'] + 40                     # the box's own edge, not a button
        self.page.mouse.click(x, y)
        self.assertTrue(self.ev(glows), 'a click in the grey view box glows')
        text, r = self.ev(bubble)
        self.assertEqual(text, 'Save or discard your marks to move the view')
        self.assertLessEqual(r['bottom'], y, 'the bubble sits over the click')
        self.assertTrue(r['left'] - 1 <= x <= r['right'] + 1 or r['right'] <= self.ev('() => innerWidth'))
        self.until('() => viewer.notes.bubble.hidden', timeout=3000)
        self.assertFalse(self.ev(glows), 'it goes out by itself')
        self.tool('select')
        self.page.mouse.click(*self.at(0.8, 0.8))
        self.assertTrue(self.ev(glows), 'Select on empty space would turn the view')
        self.assertIsNotNone(self.ev(bubble))
        self.ev('() => viewer.notes.unglow()')
        self.page.mouse.click(*self.at(0.45, 0.425))         # picks the mark
        self.assertEqual(self.notes()['sel'], 0)
        self.page.mouse.click(*self.at(0.8, 0.8))
        self.assertFalse(self.ev(glows), 'a click that only drops the pick is not a try')
        self.page.mouse.click(*self.at(0.45, 0.425))
        self.drag(self.at(0.8, 0.8), self.at(0.85, 0.7))
        self.assertTrue(self.ev(glows), 'a drag on empty space is')
        self.ev('() => viewer.notes.unglow()')
        self.page.mouse.click(x, y)
        self.page.keyboard.press('Meta+z')
        self.page.mouse.click(x, y)
        self.assertIsNone(self.ev(bubble), 'unlocked, the box says nothing')

    def test_each_tool_draws_its_mark(self):
        self.picture()
        spots = {'pen': (0.05, 0.1), 'line': (0.25, 0.1), 'arrow': (0.45, 0.1), 'box': (0.65, 0.1), 'ellipse': (0.05, 0.5)}
        for name, (x, y) in spots.items():
            self.tool(name)
            self.drag(self.at(x, y), self.at(x + 0.12, y + 0.2))
            m = self.marks()[-1]
            self.assertEqual(m['type'], name)
            self.assertEqual(m['color'], '#e03131')
        line = self.marks()[1]
        self.assertNear(line['from'], self.pic(self.at(0.25, 0.1)), 1.5 * self.k)
        self.assertNear(line['to'], self.pic(self.at(0.37, 0.3)), 1.5 * self.k)
        self.assertGreater(len(self.marks()[0]['points']), 3)
        self.tool('text')
        self.page.mouse.click(*self.at(0.3, 0.6))
        self.page.keyboard.type('hello')
        self.page.keyboard.press('Enter')
        self.assertEqual(self.marks()[-1]['text'], 'hello')
        self.assertEqual(len(self.marks()), 6)
        self.assertEqual(self.ev('() => viewer.notes.svg.querySelectorAll("path, rect, ellipse, text").length') >= 6, True)
        self.tool('crop')
        self.drag(self.at(0.5, 0.5), self.at(0.9, 0.9))
        c = self.notes()['crop']
        self.assertNear([c['x'], c['y']], self.pic(self.at(0.5, 0.5)), 2 * self.k)
        self.assertNear([c['x'] + c['w'], c['y'] + c['h']], self.pic(self.at(0.9, 0.9)), 2 * self.k)

    def test_pick_move_resize_delete(self):
        self.picture()
        self.tool('box')
        self.drag(self.at(0.2, 0.2), self.at(0.4, 0.5))
        m0 = self.marks()[0]
        self.page.mouse.click(*self.at(0.3, 0.35))           # whatever the tool, the inside of a box is free
        self.assertEqual(self.notes()['sel'], None)
        self.page.mouse.click(*self.at(0.2, 0.35))           # its edge picks it
        self.assertEqual(self.notes()['sel'], 0)
        self.tool('select')
        self.page.mouse.click(*self.at(0.3, 0.35))
        self.assertEqual(self.notes()['sel'], None, 'Select too')
        self.drag(self.at(0.2, 0.3), (self.at(0.2, 0.3)[0] + 40, self.at(0.2, 0.3)[1] + 20))   # by its edge, off the handles
        m1 = self.marks()[0]
        self.assertNear([m1['from'][0] - m0['from'][0], m1['from'][1] - m0['from'][1]], [40 * self.k, 20 * self.k], 1.5 * self.k)
        se = self.screen_of([max(m1['from'][0], m1['to'][0]), max(m1['from'][1], m1['to'][1])])
        self.drag(se, (se[0] + 30, se[1] + 25))
        m2 = self.marks()[0]
        self.assertNear(abs(m2['to'][0] - m2['from'][0]) - abs(m1['to'][0] - m1['from'][0]), 30 * self.k, 1.5 * self.k)
        self.assertNear(abs(m2['to'][1] - m2['from'][1]) - abs(m1['to'][1] - m1['from'][1]), 25 * self.k, 1.5 * self.k)
        self.page.keyboard.press('Delete')
        self.assertEqual(self.marks(), [])
        self.tool('line')
        self.drag(self.at(0.2, 0.2), self.at(0.4, 0.2))
        self.tool('select')
        self.page.mouse.click(*self.at(0.3, 0.2))
        self.page.keyboard.press('Backspace')
        self.assertEqual(self.marks(), [])

    def test_drawing_tools_change_marks_too(self):
        """Like the Mac's Markup: any tool grabs a mark by its stroke; a double-click lets go."""
        self.picture()
        self.tool('box')
        self.drag(self.at(0.2, 0.2), self.at(0.4, 0.5))
        m0 = self.marks()[0]
        self.drag(self.at(0.3, 0.3), self.at(0.33, 0.4))    # inside the box a second box is drawn
        self.tool('pen')
        self.drag(self.at(0.25, 0.25), self.at(0.27, 0.45))  # and so is a pen line
        self.assertEqual([m['type'] for m in self.marks()], ['box', 'box', 'pen'])
        self.page.keyboard.press('ControlOrMeta+z')
        self.page.keyboard.press('ControlOrMeta+z')
        self.tool('arrow')
        edge = self.at(0.2, 0.35)
        self.drag(edge, (edge[0] + 40, edge[1] + 20))       # the arrow tool moves the box by its edge
        self.assertEqual(len(self.marks()), 1)
        m1 = self.marks()[0]
        self.assertNear([m1['from'][0] - m0['from'][0], m1['from'][1] - m0['from'][1]], [40 * self.k, 20 * self.k], 1.5 * self.k)
        self.assertEqual(self.notes()['sel'], 0)
        self.assertEqual(self.ev('() => viewer.notes.tool'), 'arrow')
        self.page.mouse.dblclick(*self.at(0.7, 0.8))         # a double-click lets go
        self.assertIsNone(self.notes()['sel'])
        self.assertEqual(len(self.marks()), 1)
        self.assertEqual(self.ev('() => viewer.notes.tool'), 'arrow')

    def test_arrow_head_is_sharp(self):
        self.picture()
        self.tool('arrow')
        self.drag(self.at(0.2, 0.2), self.at(0.5, 0.4))
        head = self.ev("""() => [...viewer.notes.svg.querySelectorAll('path')].filter((p) => p.getAttribute('fill') === '#e03131')
            .map((p) => [p.getAttribute('d'), p.getAttribute('stroke'), p.getAttribute('stroke-linejoin')])""")
        self.assertEqual(len(head), 1)
        d, stroke, join = head[0]
        self.assertTrue(d.endswith('Z'), d)
        self.assertEqual((stroke, join), (None, None), 'no stroke, so the tip stays a point')
        tip = [float(v) for v in d[1:].split('L')[0].split()]
        self.assertNear(tip, self.pic(self.at(0.5, 0.4)), 1.5 * self.k)

    def test_crop_looks_like_the_macs(self):
        self.picture()
        look = """() => { const s = viewer.notes.svg; return {
            corners: s.querySelectorAll('path[stroke="#fff"]').length,
            grid: s.querySelectorAll('path[stroke="rgba(255,255,255,.85)"]').length,
            dashed: s.querySelectorAll('[stroke-dasharray]').length }; }"""
        self.tool('crop')
        self.drag(self.at(0.2, 0.2), self.at(0.6, 0.7))
        self.assertEqual(self.ev(look), {'corners': 1, 'grid': 0, 'dashed': 0})
        c = self.notes()['crop']
        se = self.screen_of([c['x'] + c['w'], c['y'] + c['h']])
        m = self.page.mouse
        m.move(*se)
        m.down()
        m.move(se[0] + 20, se[1] + 20, steps=5)
        self.assertEqual(self.ev(look)['grid'], 1, 'a 3 x 3 grid while resizing')
        m.up()
        self.assertEqual(self.ev(look)['grid'], 0)
        mid = self.at(0.4, 0.45)
        m.move(*mid)
        m.down()
        m.move(mid[0] + 10, mid[1], steps=3)
        self.assertEqual(self.ev(look)['grid'], 1, 'and while moving')
        m.up()
        crop = self.notes()['crop']
        self.page.mouse.dblclick(*self.at(0.42, 0.45))       # a double-click ends the crop
        self.assertEqual(self.ev('() => viewer.notes.tool'), 'pen', 'back to the tool before Crop')
        self.assertEqual(self.notes()['crop'], crop)
        self.assertEqual(self.ev(look), {'corners': 0, 'grid': 0, 'dashed': 0})

    def test_line_ends_drag(self):
        self.picture()
        self.tool('arrow')
        self.drag(self.at(0.2, 0.2), self.at(0.4, 0.4))
        self.page.mouse.click(*self.at(0.3, 0.3))
        tip = self.at(0.4, 0.4)
        self.drag(tip, (tip[0] + 50, tip[1]))
        self.assertNear(self.marks()[0]['to'], self.pic((tip[0] + 50, tip[1])), 1.5 * self.k)
        self.assertNear(self.marks()[0]['from'], self.pic(self.at(0.2, 0.2)), 1.5 * self.k)

    def test_colors_and_widths(self):
        self.picture()
        k0 = self.ev('() => viewer.notes.k0')
        self.page.click('#annotate button.color[data-color="#2f9e44"]')
        self.page.click('#annotate button.width[data-width="2"]')
        self.tool('line')
        self.drag(self.at(0.2, 0.2), self.at(0.4, 0.2))
        m = self.marks()[0]
        self.assertEqual((m['color'], m['width']), ('#2f9e44', 2 * k0))
        self.page.mouse.click(*self.at(0.3, 0.2))            # pick it: color and width go to it
        self.page.click('#annotate button.color[data-color="#1971c2"]')
        self.page.click('#annotate button.width[data-width="8"]')
        m = self.marks()[0]
        self.assertEqual((m['color'], m['width']), ('#1971c2', 8 * k0))
        self.ev('() => { const p = viewer.notes.picker; p.value = "#123456"; p.dispatchEvent(new Event("change")); }')
        self.assertEqual(self.marks()[0]['color'], '#123456')
        self.assertTrue(self.ev('() => viewer.notes.custom.classList.contains("on")'))
        self.assertFalse(self.ev('() => [...document.querySelectorAll("#annotate .color:not(.custom)")].some((b) => b.classList.contains("on"))'))
        self.assertIn('Other color', self.page.get_attribute('#annotate .color.custom', 'title'))

    def test_text_write_edit_drop(self):
        self.picture()
        self.tool('text')
        spot = self.at(0.3, 0.3)
        self.page.mouse.click(*spot)
        self.page.keyboard.type('gone')
        self.page.keyboard.press('Escape')                   # Esc drops the words, and the picture stays
        self.assertEqual(self.marks(), [])
        self.assertTrue(self.page.is_visible('#annotate'))
        self.page.mouse.click(*spot)
        self.page.keyboard.type('one')
        self.page.keyboard.press('Enter')
        self.assertEqual(self.marks()[0]['text'], 'one')
        self.tool('select')
        inside = (spot[0] + 6, spot[1] + 6)
        self.page.mouse.dblclick(*inside)                    # a double press edits
        self.assertEqual(self.page.input_value('.atext'), 'one')
        self.page.keyboard.press('ControlOrMeta+a')          # it opens with the caret, not the words picked
        self.page.keyboard.type('two')
        self.page.keyboard.press('Enter')
        self.assertEqual([m['text'] for m in self.marks()], ['two'])
        self.tool('text')
        self.page.mouse.click(*inside)                       # with Text, one click edits
        self.page.keyboard.press('ControlOrMeta+a')
        self.page.keyboard.press('Backspace')
        self.page.keyboard.press('Enter')
        self.assertEqual(self.marks(), [], 'empty words remove the text')
        self.page.mouse.click(*spot)
        self.page.keyboard.type('kept')
        self.tool('box')                                     # clicking away keeps the words
        self.assertEqual([m['text'] for m in self.marks()], ['kept'])

    def test_text_size_handle(self):
        self.picture()
        self.tool('text')
        self.page.mouse.click(*self.at(0.3, 0.3))
        self.page.keyboard.type('big')
        self.page.keyboard.press('Enter')
        size = self.marks()[0]['size']
        self.tool('select')
        self.page.mouse.click(self.at(0.3, 0.3)[0] + 5, self.at(0.3, 0.3)[1] + 5)
        h = self.ev('() => { const m = viewer.notes.marks[0]; const b = [...viewer.notes.svg.querySelectorAll("rect")].slice(-2).map((e) => e.getBBox()).sort((a, c) => c.y - a.y); const r = b[0]; return [r.x + r.width / 2, r.y + r.height / 2]; }')   # the corner one, below the side one
        hs = self.screen_of(h)
        self.drag(hs, (hs[0] + 40, hs[1] + 20))
        self.assertGreater(self.marks()[0]['size'], size * 1.5)

    def test_undo_keys(self):
        self.picture()
        self.tool('line')
        self.drag(self.at(0.2, 0.2), self.at(0.4, 0.2))
        self.drag(self.at(0.2, 0.4), self.at(0.4, 0.4))
        self.page.keyboard.press('ControlOrMeta+z')
        self.assertEqual(len(self.marks()), 1)
        self.page.keyboard.press('ControlOrMeta+z')
        self.assertEqual(len(self.marks()), 0)
        self.drag(self.at(0.2, 0.2), self.at(0.4, 0.2))
        self.tool('select')
        self.drag(self.at(0.3, 0.2), self.at(0.3, 0.5))      # a move is undone too
        self.page.keyboard.press('ControlOrMeta+z')
        self.assertNear(self.marks()[0]['from'], self.pic(self.at(0.2, 0.2)), 1.5 * self.k)

    def test_crop_move_resize_delete(self):
        self.picture()
        self.tool('crop')
        self.drag(self.at(0.2, 0.2), self.at(0.6, 0.7))
        c0 = self.notes()['crop']
        inside = self.at(0.4, 0.45)
        self.drag(inside, (inside[0] + 30, inside[1] + 10))
        c1 = self.notes()['crop']
        self.assertNear([c1['x'] - c0['x'], c1['y'] - c0['y']], [30 * self.k, 10 * self.k], 1.5 * self.k)
        self.assertEqual((c1['w'], c1['h']), (c0['w'], c0['h']))
        se = self.screen_of([c1['x'] + c1['w'], c1['y'] + c1['h']])
        self.drag(se, (se[0] + 20, se[1] + 20))
        c2 = self.notes()['crop']
        self.assertNear([c2['w'] - c1['w'], c2['h'] - c1['h']], [20 * self.k, 20 * self.k], 1.5 * self.k)
        self.page.keyboard.press('Delete')
        self.assertIsNone(self.notes()['crop'])
        self.page.keyboard.press('ControlOrMeta+z')
        self.assertEqual(self.notes()['crop'], c2)

    def test_zoom_and_pan_the_picture(self):
        self.picture()
        self.drag(self.at(0.1, 0.1), self.at(0.2, 0.15))       # the wheel zooms the picture once there's a mark
        mid = self.at(0.5, 0.5)
        self.page.mouse.move(*mid)
        self.page.mouse.wheel(0, -300)
        self.until('() => viewer.notes.zoom > 1')
        self.assertTrue(self.page.is_visible('.afit'))
        self.page.keyboard.press('Meta+Shift+V')
        self.assertEqual(self.notes()['zoom'], 1)
        self.assertFalse(self.page.is_visible('.afit'))
        ox = self.notes()['ox']
        self.drag(mid, (mid[0] + 50, mid[1]), button='right')
        self.assertNear(self.notes()['ox'], ox + 50, 0.5)
        self.page.click('.afit')
        self.assertNear(self.notes()['ox'], ox, 0.5)
        self.page.mouse.wheel(0, -300)                       # marks drawn while zoomed land where the mouse is
        self.until('() => viewer.notes.zoom > 1')
        self.box = self.ev('() => { const r = viewer.notes.svg.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }')
        self.k = self.ev('() => viewer.notes.k')
        self.tool('line')
        a, b = (mid[0] - 40, mid[1] - 30), (mid[0] + 40, mid[1] - 30)
        self.drag(a, b)
        self.assertNear(self.marks()[-1]['from'], self.pic(a), 1.5 * self.k)

    def test_cancel_closes_and_esc_asks(self):
        # The question is asked on the page (#ask), never with the browser's confirm(): a browser built
        # into an app answers that one by itself, with Cancel.
        self.picture()
        native = []
        self.page.on('dialog', lambda d: (native.append(d.message), d.dismiss()))
        ask = lambda: self.page.locator('#ask[open] p').text_content() if self.page.locator('#ask[open]').count() else None
        self.tool('line')
        self.drag(self.at(0.2, 0.2), self.at(0.4, 0.2))
        self.page.click('#annotate button.plain:text-is("Discard")')   # the button never asks
        self.assertFalse(self.page.is_visible('#annotate'))
        self.assertIsNone(ask())
        self.page.click('#t-comment')
        self.page.keyboard.press('Escape')                   # nothing drawn: Esc closes at once
        self.assertFalse(self.page.is_visible('#annotate'))
        self.assertIsNone(ask())
        self.page.click('#t-comment')
        self.tool('line')
        self.drag(self.at(0.2, 0.2), self.at(0.4, 0.2))
        self.page.mouse.click(*self.at(0.3, 0.2))            # picked
        self.page.keyboard.press('Escape')                   # Esc first lets go of it
        self.assertIsNone(self.notes()['sel'])
        self.page.keyboard.press('Escape')                   # then asks
        self.assertEqual(ask(), 'Discard your marks?')
        self.page.keyboard.press('Escape')                   # Esc on the question keeps the picture
        self.assertIsNone(ask())
        self.assertTrue(self.page.is_visible('#annotate'))
        self.assertEqual(self.ev('() => viewer.notes.marks.length'), 1)
        self.page.keyboard.press('Escape')
        self.page.click('#ask button:text-is("Keep")')       # Keep keeps it too
        self.assertTrue(self.page.is_visible('#annotate'))
        self.page.keyboard.press('Escape')
        self.page.click('#ask button:text-is("Discard")')
        self.assertFalse(self.page.is_visible('#annotate'))
        # The Comment tool turns it off too: at once with nothing drawn, after the same question with marks.
        self.page.click('#t-comment')
        self.assertEqual(self.page.get_attribute('#t-comment', 'aria-pressed'), 'true')
        self.page.click('#t-comment')
        self.assertFalse(self.page.is_visible('#annotate'))
        self.assertEqual(self.page.get_attribute('#t-comment', 'aria-pressed'), 'false')
        self.assertIsNone(ask())
        self.page.click('#t-comment')
        self.tool('line')
        self.drag(self.at(0.2, 0.2), self.at(0.4, 0.2))
        self.page.click('#t-comment')
        self.assertEqual(ask(), 'Discard your marks?')
        self.page.click('#ask button:text-is("Discard")')
        self.assertFalse(self.page.is_visible('#annotate'))
        self.assertEqual(self.project.notes(), [])
        self.assertEqual(native, [], 'a native browser dialog')

    def test_done_saves_the_note(self):
        self.open()
        self.page.click('#iso')
        self.wait_look()
        self.row(HOOK).locator('.eye').click()               # see-through
        self.row(BAR).locator('.eye').click()
        self.row(BAR).locator('.eye').click()                # hidden
        post = self.ev('() => T.screen([-14.3, -5.66, 30])')
        self.assertEqual(self.ev('([x, y]) => T.hitAt(x, y).path', post), POST)
        self.page.click('#t-comment')
        self.page.locator('#annotate').wait_for(state='visible')
        self.box = self.ev('() => { const r = viewer.notes.svg.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }')
        self.k = self.ev('() => viewer.notes.k')
        tip = tuple(post)                                    # the view stays where it was on screen
        self.page.wait_for_timeout(100)
        self.assertNear(self.ev('() => T.screen([-14.3, -5.66, 30])'), post, 1, 'opening the bar moves nothing on screen')
        self.tool('arrow')
        self.drag((tip[0] - 120, tip[1] - 80), tip)
        self.tool('box')
        self.drag(self.raw(0.85, 0.05), self.raw(0.95, 0.15))  # on nothing
        self.tool('text')
        self.page.mouse.click(*self.raw(0.3, 0.05))
        self.page.keyboard.type('post too short')
        self.page.keyboard.press('Enter')
        before = len(self.project.notes())
        self.page.context.grant_permissions(['clipboard-read', 'clipboard-write'])
        self.addCleanup(self.page.context.clear_permissions)
        self.done().click()
        self.page.locator('#toast').wait_for(state='visible')
        self.assertFalse(self.page.is_visible('#annotate'))
        files = self.project.notes()
        self.assertEqual(len(files), before + 1)
        f = files[-1]
        self.assertRegex(self.page.inner_text('#toast'),
                         r'^Note saved for your agent\. The picture is on the clipboard too\.$')
        clip = self.ev('''async () => { const [item] = await navigator.clipboard.read();
            const b = await createImageBitmap(await item.getType('image/png')); return [item.types, b.width, b.height]; }''')
        self.assertEqual(clip, [['image/png'], *png_size(f.with_suffix('.png'))], 'the saved picture is on the clipboard')
        note = json.loads(f.read_text())
        self.assertEqual(set(note), {'time', 'title', 'image', 'crop', 'camera', 'parts', 'params', 'geometry', 'marks', 'picture',
                                     'marks_svg', 'viewer_mark'})
        self.assertTrue(testkey.customize.made_here(f), 'the viewer marks the note it saves as made here')
        self.assertEqual(note['title'], 'Sample: a plate with a post and an arm')
        self.assertEqual(note['params'], {'post_height': 44, 'arm_length': 50})
        self.assertIsNone(note['crop'])
        self.assertEqual(note['parts'], {'shown': [PLATE, POST], 'see_through': ['Arm / Hook'], 'hidden': ['Arm / Bar']})
        self.assertEqual(set(note['geometry']), {'stl/plate.stl', 'stl/post.stl', 'stl/arm/bar.stl', 'stl/arm/hook.stl'})
        cam = note['camera']
        self.assertEqual(cam['looking'], 'from front-right, above')
        self.assertNear(cam['up'], [-0.408, 0.408, 0.816], 0.002)
        w, h = png_size(f.with_suffix('.png'))
        self.assertEqual([note['image']['width'], note['image']['height']], [w, h])
        self.assertNear(note['image']['mm_per_px'], cam['view_height_mm'] / h, 1e-4)
        self.assertTrue(f.with_suffix('.svg').read_text().startswith('<svg'))
        self.assertEqual((note['picture'], note['marks_svg']), (f.stem + '.png', f.stem + '.svg'))
        arrow, box, text = note['marks']
        self.assertEqual(arrow['type'], 'arrow')
        self.assertEqual(arrow['on']['part'], POST)
        self.assertNear(arrow['on']['point'], [-14.3, -5.66, 30], 1.5)
        self.assertNear(arrow['px'], self.pic(tip), 1.5 * self.k)
        self.assertIsNone(box['on'])
        self.assertEqual(len(box['box']), 4)
        self.assertEqual(text['text'], 'post too short')

    def test_the_note_is_what_done_saw(self):
        self.picture()
        self.drag(self.at(0.4, 0.4), self.at(0.5, 0.45))
        sent = []
        self.page.on('request', lambda r: r.url.endswith('/notes') and sent.append(json.loads(r.post_data)))
        shown = self.ev('() => viewer.parts.states()')
        self.done().click()
        self.page.locator('#parts .eye').nth(1).click()       # while the picture is being made
        self.page.locator('#toast').wait_for(state='visible')
        self.assertEqual(sent[0]['parts'], shown, 'a part hidden after Save is not in the note')

    def test_resize_after_the_first_mark_keeps_the_saved_picture(self):
        self.picture()
        self.drag(self.at(0.4, 0.4), self.at(0.5, 0.45))
        png = '() => viewer.notes.result().then((r) => r.png)'
        before = self.ev(png)
        self.page.set_viewport_size({'width': 900, 'height': 800})
        self.until('() => innerWidth === 900')
        self.page.wait_for_timeout(200)
        self.assertTrue(self.ev(png) == before, 'the scale bar and the cube stay as they were at the first mark')

    def test_double_click_on_done_saves_one_note(self):
        self.picture()
        self.tool('line')
        self.drag(self.at(0.2, 0.2), self.at(0.4, 0.2))
        before = len(self.project.notes())
        self.done().dblclick()
        self.page.locator('#toast').wait_for(state='visible')
        self.assertEqual(self.page.inner_text('#toast'), 'Note saved for your agent.', 'no clipboard rights: saved anyway, and it says nothing of the picture')
        self.page.wait_for_timeout(500)
        self.assertEqual(len(self.project.notes()), before + 1)

    def test_crop_goes_into_the_note(self):
        self.picture()
        self.tool('crop')
        self.drag(self.at(0.3, 0.3), self.at(0.6, 0.6))
        crop = self.notes()['crop']
        self.tool('line')
        self.drag(self.at(0.5, 0.45), self.at(0.95, 0.45))  # its middle is outside the crop
        self.tool('box')
        self.drag(self.at(0.05, 0.05), self.at(0.15, 0.15))  # wholly outside: left out
        self.tool('arrow')
        self.drag(self.at(0.35, 0.35), self.at(0.45, 0.5))
        before = len(self.project.notes())
        self.done().click()
        self.page.locator('#toast').wait_for(state='visible')
        f = self.project.notes()[before]
        note = json.loads(f.read_text())
        full = self.ev('() => [viewer.notes.W, viewer.notes.H]')
        self.assertEqual(note['crop'], {'x': crop['x'], 'y': crop['y'], 'width': crop['w'], 'height': crop['h'],
                                        'full_width': full[0], 'full_height': full[1]})
        self.assertEqual(png_size(f.with_suffix('.png')), (crop['w'], crop['h']))
        self.assertEqual([note['image']['width'], note['image']['height']], [crop['w'], crop['h']])
        self.assertEqual([m['type'] for m in note['marks']], ['line', 'arrow'])
        self.assertTrue(note['marks'][0]['clipped'])
        self.assertNotIn('clipped', note['marks'][1])
        tip = self.pic(self.at(0.45, 0.5))
        self.assertNear(note['marks'][1]['px'], [tip[0] - crop['x'], tip[1] - crop['y']], 1.5 * self.k)

    def test_failed_save_says_why_and_keeps_the_picture(self):
        self.picture()
        self.page.route('**/notes', lambda r: r.fulfill(status=500, content_type='application/json', body='{"error": "disk full"}'))
        self.tool('line')
        self.drag(self.at(0.2, 0.2), self.at(0.4, 0.2))
        self.done().click()
        self.until('() => document.querySelector("#annotate .amsg").textContent.startsWith("Not saved")')
        self.assertEqual(self.page.inner_text('#annotate .amsg'), 'Not saved: disk full')
        self.assertTrue(self.page.is_visible('#annotate'))
        self.assertTrue(self.done().is_enabled())
        self.assertEqual(len(self.marks()), 1)
        self.assertFalse(self.page.is_visible('#toast'))

    def test_a_glow_does_not_wipe_a_failed_save(self):
        self.picture()
        self.page.route('**/notes', lambda r: r.fulfill(status=500, content_type='application/json', body='{"error": "disk full"}'))
        self.drag(self.at(0.2, 0.2), self.at(0.4, 0.2))
        self.page.keyboard.press('Meta+0')                        # glows, with its own words in the bar
        self.done().click()
        self.until('() => document.querySelector("#annotate .amsg").textContent.startsWith("Not saved")')
        self.page.wait_for_timeout(2200)                     # past the glow's own end
        self.assertEqual(self.page.inner_text('#annotate .amsg'), 'Not saved: disk full')
        self.page.keyboard.press('Meta+0')
        self.assertEqual(self.page.inner_text('#annotate .amsg'), 'Not saved: disk full', 'a new glow leaves it too')

    def test_view_waits_while_the_picture_is_open(self):
        self.open()
        asks = []
        self.page.on('request', lambda r: 'scene.json' in r.url and asks.append(r.url))
        self.ev('() => viewer.view.setLook(new T.V(0, -1, 0), false)')
        q = self.state()['q']
        self.page.click('#t-comment')
        self.page.wait_for_timeout(300)
        asks.clear()
        self.page.keyboard.press('Meta+0')                        # nothing drawn yet: the keys still turn it
        self.page.wait_for_timeout(4500)
        self.assertGreater(len(asks), 0, 'until the first mark the model can still change, so it is still read')
        turned = self.state()['q']
        self.assertNotEqual(turned, q)
        self.page.keyboard.press('Escape')                   # nothing drawn: closes
        self.assertFalse(self.page.is_visible('#annotate'))
        self.assertEqual(self.state()['q'], turned, 'closing leaves the view where it was turned')
        self.page.click('#t-comment')                             # a mark locks the view: no more reads
        self.page.wait_for_timeout(300)
        self.tool('line')
        self.box = self.ev('() => { const r = viewer.notes.svg.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }')
        self.drag(self.at(0.2, 0.2), self.at(0.4, 0.2))
        self.page.wait_for_timeout(300)
        asks.clear()
        self.page.wait_for_timeout(4500)
        self.assertEqual(asks, [], 'no polling once a mark is drawn')

    def test_narrow_window(self):
        self.picture(viewport={'width': 800, 'height': 700})
        shown = '() => [getComputedStyle(document.querySelector("#annotate .tool span")).display, document.querySelector("#annotate .abar").scrollWidth <= innerWidth]'
        self.assertEqual(self.ev(shown), ['none', True])
        self.page.set_viewport_size(WIDE)
        self.until('() => innerWidth === 1280')
        self.assertNotEqual(self.ev(shown)[0], 'none')
        self.assertEqual(self.ev(shown)[1], True)
        self.tool('line')                                     # the picture still takes marks after the resize
        self.box = self.ev('() => { const r = viewer.notes.svg.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }')
        self.k = self.ev('() => viewer.notes.k')
        self.drag(self.at(0.2, 0.2), self.at(0.4, 0.2))
        self.assertNear(self.marks()[0]['from'], self.pic(self.at(0.2, 0.2)), 1.5 * self.k)



class UnseenTest(Base):
    """The badge for notes no agent has taken yet, which tells the person how any agent takes them."""

    def test_badge_shows_late_gives_the_words_and_goes_once_taken(self):
        self.ctx.grant_permissions(['clipboard-read', 'clipboard-write'])
        cmd = 'Use the cad-apprentice-viewer skill: read my notes in the 3D viewer for the project in /my project, and keep listening for new ones.'
        now = {'unseen': 2, 'oldest_s': 3, 'prompt': cmd, 'command': 'python3 /kit/viewer/serve.py "/my project" --unread'}
        page = self.open(routes=[('**/notes-status', lambda r: r.fulfill(
            status=200, content_type='application/json', body=json.dumps(now)))])
        page.wait_for_timeout(2500)
        self.assertFalse(page.is_visible('#unseen'), 'a note just saved gets a moment first')
        now['oldest_s'] = 9
        self.until('() => !document.querySelector("#unseen").hidden', timeout=5000)
        self.assertEqual(page.inner_text('#unseen-btn'), "2 notes your agent hasn't seen")
        self.assertFalse(page.is_visible('#unseen-pop'))
        page.click('#unseen-btn')
        self.assertTrue(page.is_visible('#unseen-pop'))
        self.assertEqual(page.inner_text('#unseen-cmd'), cmd)
        page.click('#unseen-copy')
        self.until('() => document.querySelector("#unseen-copy").textContent === "Copied"')
        self.assertEqual(self.ev('() => navigator.clipboard.readText()'), cmd)
        now.update(unseen=1)
        self.until('() => document.querySelector("#unseen-btn").textContent === "1 note your agent hasn\'t seen"', timeout=5000)
        now.update(unseen=0, oldest_s=None)
        self.until('() => document.querySelector("#unseen-btn").textContent === "Your agent has them"', timeout=5000)
        self.assertFalse(page.is_visible('#unseen-pop'))
        self.until('() => document.querySelector("#unseen").hidden', timeout=6000)

    def test_a_real_note_left_untaken_gets_the_badge(self):
        serve.start_had(self.project.dir)          # what the server does when it starts
        page = self.open()
        page.evaluate("""async () => { await fetch('notes', { method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ comment: 'hello', svg: '<svg/>',
            png: 'data:image/png;base64,' + btoa('\\x89PNG\\r\\n\\x1a\\n' + '0'.repeat(20)) }) }); }""")
        self.until('() => !document.querySelector("#unseen").hidden', timeout=20000)
        self.assertNotIn('--unread', page.inner_text('#unseen-cmd'))
        self.assertIn(str(self.project.dir.resolve()), page.inner_text('#unseen-cmd'))


if __name__ == '__main__':
    unittest.main()
