"""Browser tests for the Customizer panel (customize.js) on a real server, with a fast fake worker in
place of OpenSCAD or Fusion. Every test runs at four window sizes: 1400 and 800 wide (the side panel),
and 390 × 844 and 320 × 568 (the sheet over the bottom of a phone).

Run from this folder (needs uv):

    uv run -q --no-project --with playwright==1.61.0 python -m unittest test_customize_page

The fake worker builds two boxes, Body and Lid, Body as wide as the "width" value. "delay" makes it
slow, "fail" makes it fail. The server's Customizer is the real one, so the chips, notes and files
are the ones a person gets.
"""
import contextlib
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest
import urllib.request
from pathlib import Path

import customize
import serve
import testkey  # noqa: E402,F401  (the notes key in a temporary home)
import test_viewer as tv
from test_viewer import LOADED, HELPERS, stl_box


def setUpModule():
    tv.setUpModule()


def tearDownModule():
    tv.tearDownModule()


PARAMS = [
    {'name': 'width', 'label': 'Width', 'kind': 'number', 'value': 40, 'low': 10, 'high': 100, 'step': 1,
     'unit': 'mm', 'tab': 'Size', 'help': 'how wide the body is'},
    {'name': 'depth', 'label': 'Depth', 'kind': 'number', 'value': 20, 'low': 10, 'high': 60, 'step': 5,
     'unit': 'mm', 'tab': 'Size'},
    {'name': 'shape', 'label': 'Shape', 'kind': 'choice', 'value': 'round', 'tab': 'Look',
     'options': [{'value': 'round', 'label': 'Round'}, {'value': 'square', 'label': 'Square'}]},
    {'name': 'holes', 'label': 'Holes', 'kind': 'choice', 'value': 'no', 'tab': 'Look', 'switch': True,
     'options': [{'value': 'yes', 'label': 'yes'}, {'value': 'no', 'label': 'no'}]},
    {'name': 'label', 'label': 'Label', 'kind': 'text', 'value': 'hi', 'maxlength': 5, 'tab': 'Look'},
    {'name': 'size', 'label': 'Size', 'kind': 'vector', 'value': [1, 2, 3], 'low': 0, 'high': 10, 'tab': 'Look'},
    {'name': 'count', 'label': 'Count', 'kind': 'number', 'value': 3, 'step': 1, 'tab': 'Look'},
    {'name': 'tint', 'label': 'Tint', 'kind': 'color', 'value': '#ff8800', 'tab': 'Look'},
    {'name': 'delay', 'label': 'Delay', 'kind': 'number', 'value': 0, 'low': 0, 'high': 30, 'step': 0.1, 'tab': 'Test'},
    {'name': 'fail', 'label': 'Fail', 'kind': 'bool', 'value': False, 'tab': 'Test'},
    {'name': 'wall', 'label': 'Wall', 'kind': 'number', 'value': 2, 'low': 1, 'high': 4, 'step': 0.5,
     'more': True, 'help': 'the wall of the lid'},
]
BASE = {p['name']: p['value'] for p in PARAMS}

WORKER = textwrap.dedent('''
    import json, os, struct, sys, time
    if sys.argv[2] == '--params':
        params = %s
        mine = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'file_values.json')
        if os.path.exists(mine):                       # the design file's own values, for a test
            have = json.load(open(mine))
            params = [dict(p, value=have.get(p['name'], p['value'])) for p in params]
        more = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'more_params.json')
        if os.path.exists(more):                       # more parameters, for a test
            params += json.load(open(more))
        print(json.dumps({'params': params}))
        sys.exit(0)
    out, values = sys.argv[2], json.loads(sys.argv[4])
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'renders.log'), 'a') as f:
        f.write(json.dumps(values) + '\\n')          # every render, for the tests to count
    time.sleep(values.get('delay', 0))
    def box(x0, y0, z0, x1, y1, z1):
        p = lambda i: (x1 if i & 1 else x0, y1 if i & 2 else y0, z1 if i & 4 else z0)
        quads = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
        tris = [t for q in quads for t in ((p(q[0]), p(q[1]), p(q[2])), (p(q[0]), p(q[2]), p(q[3])))]
        b = b'fake'.ljust(80, b' ') + struct.pack('<I', len(tris))
        for a, c, d in tris:
            b += struct.pack('<12fH', 0, 0, 0, *a, *c, *d, 0)
        return b
    if values.get('fail'):
        r = {'ok': False, 'short': 'Body failed with these values', 'you': True, 'error': 'ERROR: assert failed: the body broke at width %%s' %% values['width']}
    elif values['width'] == 77:            # a problem only the agent can fix
        r = {'ok': False, 'short': 'Add a preview mode', 'error': 'the build script never calls cad_apprentice.preview()'}
    else:
        w = values['width']
        open(os.path.join(out, 'body.stl'), 'wb').write(box(0, 0, 0, w, values['depth'], 10))
        open(os.path.join(out, 'lid.stl'), 'wb').write(box(0, 0, 10, w, values['depth'], 12))
        r = {'ok': True, 'files': [{'stl': os.path.join(out, n + '.stl'), 'part': n, 'color': None}
                                   for n in ('body', 'lid')], 'seconds': 0.2}
        if w == 66:                        # a Fusion step over its time limit: the preview still builds
            r['slow'] = ['Hanger web: took 9.0 s, over its time limit of 2 s']
    open(os.path.join(out, 'result.json'), 'w').write(json.dumps(r))
''') % repr(PARAMS)

WIDTHS = {'wide': {'width': 1400, 'height': 900}, 'medium': {'width': 800, 'height': 700},
          'narrow': {'width': 390, 'height': 844}, 'small phone': {'width': 320, 'height': 568}}


class Project:
    """A project with one .scad design, its two saved parts, and the viewer's server on it."""

    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name).resolve() / 'box'
        (self.dir / 'stl').mkdir(parents=True)
        (self.dir / 'stl' / 'body.stl').write_bytes(stl_box(0, 0, 0, 40, 20, 10))
        (self.dir / 'stl' / 'lid.stl').write_bytes(stl_box(0, 0, 10, 40, 20, 12))
        (self.dir / 'box.scad').write_text('width = 40;\n')
        (self.dir / 'view.json').write_text(json.dumps({'title': 'Box', 'parts': [
            {'name': 'Body', 'stl': 'stl/body.stl', 'color': '#6f8fb3'},
            {'name': 'Lid', 'stl': 'stl/lid.stl', 'color': '#d9a441'}]}))
        self.worker = Path(self.tmp.name) / 'fake_worker.py'
        self.worker.write_text(WORKER)
        # The rebuild after a Save: a quick stand-in for scad_run's round, so no real build outlives a test.
        self.rebuilder = Path(self.tmp.name) / 'fake_round.py'
        self.rebuilder.write_text('import time\ntime.sleep(0.3)\nprint("round done")\n')
        self.srv = serve.make_server(self.dir, 0)
        h = self.srv.RequestHandlerClass
        h.customizer.close()
        h.customizer = self.c = customize.Customizer(
            self.dir, lambda: json.loads((self.dir / 'view.json').read_text()),
            workers={'openscad': self.worker, 'fusion': self.worker},
            rebuilders={'openscad': self.rebuilder, 'fusion': self.rebuilder})
        self.url = 'http://127.0.0.1:%d/' % self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.c.close()
        self.tmp.cleanup()

    def renders(self):
        """The values of every render the worker was asked for so far."""
        f = self.worker.parent / 'renders.log'
        return [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []

    def notes(self):
        d = self.dir / 'notes'
        return [json.loads(f.read_text()) for f in sorted(d.glob('*.json'))] if d.is_dir() else []

    def idle(self, limit=15):
        end = time.time() + limit
        while not (self.c.state == 'idle' and self.c.handled == self.c.asked):
            assert time.time() < end, 'the render never ended'
            time.sleep(0.05)


class Panel(unittest.TestCase):
    """One project and server for the class; every test opens a fresh page at each width."""

    @classmethod
    def setUpClass(cls):
        cls.project = Project()
        cls.ctx = tv.new_context(viewport=WIDTHS['wide'])

    @classmethod
    def tearDownClass(cls):
        cls.ctx.close()
        cls.project.close()

    def setUp(self):
        self.page = None
        self.errors = []

    def tearDown(self):
        if self.page:
            self.page.close()
        self.assertEqual(self.errors, [], 'errors in the page')

    def open(self, size):
        """A fresh page at this size, with the values back at the built ones and no old notes."""
        p = self.project
        end = time.time() + 15
        while p.c.rebuild_thread and p.c.rebuild_thread.is_alive():   # the last test's Save: its rebuild ends first
            assert time.time() < end, 'the rebuild never ended'
            time.sleep(0.05)
        with p.c.cv:
            p.c.rebuild = None         # no "Parts rebuilt" chip from the last test
        p.c.stop_render()
        p.idle()
        p.c.set_values(BASE)
        p.idle()
        shutil.rmtree(p.dir / 'notes', ignore_errors=True)
        if self.page:
            self.page.close()
        self.page = page = self.ctx.new_page()
        page.set_viewport_size(WIDTHS[size])
        page.on('pageerror', lambda e: self.errors.append(str(e)))
        page.add_init_script("if (!sessionStorage.t) { localStorage.clear(); sessionStorage.t = 1; }")   # once per page, not per reload
        page.goto(p.url)
        page.wait_for_function(LOADED, timeout=30000)
        page.evaluate(HELPERS)
        self.chip_is('Saved design')
        return page

    @contextlib.contextmanager
    def at(self, size):
        """The test's body at one width, as a subtest on a fresh page."""
        with self.subTest(size=size):
            self.narrow = WIDTHS[size]['width'] < 700
            self.open(size)
            yield

    # ----- reading the panel -----
    def ev(self, js, arg=None):
        return self.page.evaluate(js, arg)

    def chip(self):
        return self.page.inner_text('#cz-head .chip')

    def chip_is(self, text, timeout=15000):
        self.page.wait_for_function('(t) => document.querySelector("#cz-head .chip").textContent.startsWith(t)',
                                    arg=text, timeout=timeout)

    def until(self, ok, msg, timeout=10):
        end = time.time() + timeout
        while not ok():
            if time.time() > end:
                self.fail(msg)
            time.sleep(0.05)

    def says(self):
        return self.page.inner_text('#cz-status') if self.page.is_visible('#cz-status') else ''

    def row(self, name):
        return self.page.locator('.cz-row').filter(has=self.page.locator('#czp-' + name))

    def body_width(self):
        """How wide the Body part on screen is, in mm."""
        return self.ev('''() => { const l = T.leaf('Body'); if (!l || !l.obj) return null;
          const b = new T.Box().setFromObject(l.obj); return +(b.max.x - b.min.x).toFixed(3); }''')

    def wait_body(self, w):
        self.page.wait_for_function('''(w) => { const l = [...viewer.parts.leaves.values()].find((l) => l.name === 'Body');
          if (!l || !l.obj || l.loading) return false; l.obj.updateMatrixWorld(true);
          const p = l.obj.geometry ?? l.obj.children[0]?.geometry; if (!p) return false;
          p.computeBoundingBox(); return Math.abs(p.boundingBox.max.x - p.boundingBox.min.x - w) < 0.01; }''',
                                    arg=w, timeout=15000)

    def tab(self, name):
        """Opens a group if it's folded."""
        if not self.ev('(n) => document.querySelector(`.cz-group[data-group="${n}"]`).open', name):
            self.page.click('.cz-group[data-group="%s"] > summary' % name)

    def set_number(self, name, text, enter=True):
        box = self.page.locator('#czp-' + name)
        box.fill(text)
        if enter:
            box.press('Enter')

    # ----- the tests -----
    def test_layout(self):
        for size in WIDTHS:
            with self.at(size):
                pg = self.page
                box = pg.locator('#cz').bounding_box()
                stage = pg.locator('#stage').bounding_box()
                vw, vh = WIDTHS[size]['width'], WIDTHS[size]['height']
                self.assertEqual(self.ev('() => document.documentElement.scrollWidth'), vw, 'the page scrolls sideways')
                self.assertLessEqual(self.ev('() => document.getElementById("cz").scrollWidth - document.getElementById("cz").clientWidth'), 0,
                                     'the panel scrolls sideways')
                if self.narrow:
                    self.assertFalse(self.ev('() => document.body.classList.contains("cz-wide")'))
                    self.assertEqual((box['x'], box['width']), (0, vw), 'the sheet is as wide as the window')
                    self.assertAlmostEqual(box['y'] + box['height'], vh, delta=1)
                    self.assertLessEqual(box["height"], min(vh * 0.58, vh - 300) + 1)
                    self.assertGreaterEqual(stage["height"], 299, "the model has room")
                    self.assertAlmostEqual(stage['y'] + stage['height'], box['y'], delta=1, msg='the model is not under the sheet')
                else:
                    self.assertTrue(self.ev('() => document.body.classList.contains("cz-wide")'))
                    self.assertEqual(box['width'], 340)
                    self.assertAlmostEqual(box['x'] + box['width'], vw, delta=1)
                    self.assertAlmostEqual(stage['width'], vw - 340, delta=1, msg='the model is not under the panel')
                # The tool bar: bottom left over the scale, in the model's room (D32); Section is always there.
                tools, scale = pg.locator('#tools').bounding_box(), pg.locator('#scale').bounding_box()
                self.assertLessEqual(tools['y'] + tools['height'], scale['y'] + 1)
                self.assertLessEqual(tools['y'] + tools['height'], stage['y'] + stage['height'])
                self.assertLess(tools['x'], 40)
                self.assertTrue(pg.is_visible('#t-section'))
                self.assertEqual((pg.get_attribute('#t-custom', 'aria-pressed'), pg.get_attribute('#t-custom', 'class')),
                                 ('true', 'tb on'))
                # The Customize tool closes it, the whole of it (no folded sheet, D19): the model gets the room.
                pg.click('#t-custom')
                pg.wait_for_selector('#cz', state='hidden')
                self.assertEqual(pg.get_attribute('#t-custom', 'aria-pressed'), 'false')
                pg.wait_for_function('([w, h]) => { const r = document.getElementById("stage").getBoundingClientRect(); return r.width === w && r.height === h; }',
                                     arg=[vw, vh])
                # It stays closed across a reload, since the person closed it.
                pg.reload()
                pg.wait_for_function(LOADED, timeout=30000)
                pg.wait_for_selector('#t-custom', state='visible')
                self.assertFalse(pg.is_visible('#cz'))
                pg.click('#t-custom')
                pg.wait_for_selector('#cz', state='visible')
                # Every control is big enough to hit with a finger on the phone.
                if self.narrow:
                    small = self.ev('''() => [...document.querySelectorAll('#cz input:not([type=range]), #cz select, #cz button')]
                      .filter((e) => e.offsetParent).map((e) => [e.id || e.className || e.textContent,
                        (e.type === 'checkbox' && e.closest('label') || e).getBoundingClientRect().height])
                      .filter(([, h]) => h < 24)''')
                    self.assertEqual(small, [], 'controls too small to tap')

    def test_resize(self):
        """The person drags the panel's left edge (wide) or the sheet's top (phone); the model gets the room."""
        for size in ('wide', 'narrow'):
            with self.at(size):
                pg = self.page
                grip = pg.locator('#cz-grip').bounding_box()
                x, y = grip['x'] + grip['width'] / 2, grip['y'] + grip['height'] / 2
                before = pg.locator('#cz').bounding_box()
                pg.mouse.move(x, y)
                pg.mouse.down()
                if self.narrow:
                    pg.mouse.move(x, y + 150, steps=5)
                else:
                    pg.mouse.move(x + 60, y, steps=5)
                pg.mouse.up()
                box = pg.locator('#cz').bounding_box()
                stage = pg.locator('#stage').bounding_box()
                vw, vh = WIDTHS[size]['width'], WIDTHS[size]['height']
                if self.narrow:
                    self.assertAlmostEqual(box['height'], before['height'] - 150, delta=2)
                    self.assertAlmostEqual(stage['y'] + stage['height'], box['y'], delta=1, msg='the model is not under the sheet')
                    key, want = 'cz-height', box['height']
                else:
                    self.assertAlmostEqual(box['width'], before['width'] - 60, delta=2)
                    self.assertAlmostEqual(stage['width'], vw - box['width'], delta=1, msg='the model is not under the panel')
                    key, want = 'cz-width', box['width']
                    # It can't get narrower than 260 px.
                    pg.focus('#cz-grip')
                    for _ in range(10):
                        pg.keyboard.press('ArrowRight')
                    self.assertEqual(pg.locator('#cz').bounding_box()['width'], 260)
                    want = 260
                # The size stays across a reload.
                pg.reload()
                pg.wait_for_function(LOADED, timeout=30000)
                box = pg.locator('#cz').bounding_box()
                self.assertAlmostEqual(box['height' if self.narrow else 'width'], want, delta=2)
                self.assertTrue(self.ev('(k) => !!localStorage.getItem(k)', key))
                # A double-click puts the usual size back.
                pg.dblclick('#cz-grip')
                if self.narrow:
                    self.assertAlmostEqual(pg.locator('#cz').bounding_box()['height'], before['height'], delta=2)
                else:
                    self.assertEqual(pg.locator('#cz').bounding_box()['width'], 340)

    def test_measure_stacks_on_top(self):
        """Measure shares the side panel: on top of Customize, a bar between them; alone it keeps the panel's
        place and width, so nothing jumps when Customize opens (viewer README § Measure)."""
        for size in ('wide', 'medium', 'narrow'):
            with self.at(size):
                pg = self.page
                vw, vh = WIDTHS[size]['width'], WIDTHS[size]['height']
                before = pg.locator('#cz').bounding_box()
                pg.click('#t-measure')
                pg.wait_for_selector('#measure', state='visible')
                box, m, head = (pg.locator(s).bounding_box() for s in ('#cz', '#measure', '#cz-head'))
                self.assertEqual((box['x'], box['width']), (before['x'], before['width']), 'Customize stays where it was')
                self.assertAlmostEqual(m['x'], box['x'], delta=2)
                self.assertLessEqual(m['y'] + m['height'], head['y'] + 1, 'Measure sits over Customize')
                self.assertTrue(self.ev('() => document.getElementById("cz").contains(document.getElementById("measure"))'))
                # The bar between them takes no room of its own; dragging it sets Measure's share, kept in the browser.
                self.assertEqual(pg.locator('#m-split').bounding_box()['height'], 0)
                pg.mouse.move(m['x'] + m['width'] / 2, m['y'] + m['height'])
                pg.mouse.down()
                pg.mouse.move(m['x'] + m['width'] / 2, m['y'] + m['height'] + 80, steps=4)
                pg.mouse.up()
                self.assertTrue(self.ev('() => !!localStorage.getItem("measure-height")'), 'the bar was dragged')
                # Its few rows fit already: dragging lower leaves no empty space under them.
                self.assertAlmostEqual(pg.locator('#measure').bounding_box()['height'], m['height'], delta=1)
                pg.dblclick('#m-split', position={'x': 20, 'y': 0}, force=True)
                self.assertIsNone(self.ev('() => localStorage.getItem("measure-height")'))
                # Customize closes: Measure stays, at the same place and width; on a wide window the model gets its room back.
                m = pg.locator('#measure').bounding_box()
                pg.click('#t-custom')
                pg.wait_for_selector('#cz-head', state='hidden')
                self.assertTrue(pg.is_visible('#measure'))
                alone = pg.locator('#measure').bounding_box()
                stage = pg.locator('#stage').bounding_box()
                if self.narrow:
                    cz = pg.locator('#cz').bounding_box()
                    self.assertAlmostEqual(cz['y'] + cz['height'], vh, delta=1)
                    self.assertAlmostEqual(stage['y'] + stage['height'], cz['y'], delta=1, msg='the model is not under the sheet')
                else:
                    self.assertEqual((alone['x'], alone['y'], alone['width']), (m['x'], m['y'], m['width']), 'Measure did not move')
                    self.assertEqual(stage['width'], vw, 'the model has the whole width')
                    self.assertLess(alone['height'], vh / 2, 'as tall as its rows')
                # Both closed: the panel goes.
                pg.click('#t-measure')
                pg.wait_for_selector('#cz', state='hidden')

    def test_measure_never_pushes_customize_off(self):
        """Dragging Measure's bar as far as it goes keeps Customize's head and a few rows on the screen; a shorter
        sheet takes its height from Measure first, then from Customize (viewer README § Measure)."""
        for size in ('wide', 'narrow'):
            with self.at(size):
                pg = self.page
                vh = WIDTHS[size]['height']
                pg.click('#t-measure')
                pg.wait_for_selector('#measure', state='visible')
                self.ev("() => { viewer.measure.note = 'A long line. '.repeat(120); viewer.measure.show(); }")   # rows to spare
                m = pg.locator('#measure').bounding_box()
                pg.mouse.move(m['x'] + m['width'] / 2, m['y'] + m['height'])
                pg.mouse.down()
                pg.mouse.move(m['x'] + m['width'] / 2, vh + 200, steps=6)
                pg.mouse.up()
                head, body = pg.locator('#cz-head').bounding_box(), pg.locator('#cz-body').bounding_box()
                self.assertLessEqual(body['y'] + body['height'], vh + 1, 'Customize ends on the screen')
                self.assertGreaterEqual(body['height'], 90, 'Customize keeps a few rows')
                self.assertGreater(pg.locator('#measure').bounding_box()['height'], m['height'] + 40, 'Measure grew')
                if not self.narrow:
                    continue
                # The sheet's own grip: 100 px less comes out of Measure; Customize keeps its height.
                m, body = pg.locator('#measure').bounding_box(), pg.locator('#cz-body').bounding_box()
                g = pg.locator('#cz-grip').bounding_box()
                pg.mouse.move(g['x'] + g['width'] / 2, g['y'] + g['height'] / 2)
                pg.mouse.down()
                pg.mouse.move(g['x'] + g['width'] / 2, g['y'] + g['height'] / 2 + 100, steps=4)
                pg.mouse.up()
                self.assertAlmostEqual(pg.locator('#measure').bounding_box()['height'], m['height'] - 100, delta=3)
                self.assertAlmostEqual(pg.locator('#cz-body').bounding_box()['height'], body['height'], delta=2)
                # Down to the bottom: Measure keeps its head and a row, Customize its head and a few rows.
                g = pg.locator('#cz-grip').bounding_box()
                pg.mouse.move(g['x'] + g['width'] / 2, g['y'] + g['height'] / 2)
                pg.mouse.down()
                pg.mouse.move(g['x'] + g['width'] / 2, vh, steps=6)
                pg.mouse.up()
                self.assertGreaterEqual(pg.locator('#measure').bounding_box()['height'], 60)
                self.assertGreaterEqual(pg.locator('#cz-body').bounding_box()['height'], 90)
                self.assertTrue(pg.is_visible('#cz-head .exit button'))

    def test_groups_more_and_controls(self):
        for size in WIDTHS:
            with self.at(size):
                pg = self.page
                # One long list of groups that fold, in file order, then More; all open but More.
                self.assertEqual(self.ev('() => [...document.querySelectorAll(".cz-group")].map((g) => [g.dataset.group, g.open])'),
                                 [['Size', True], ['Look', True], ['Test', True], ['More', False]])
                visible = lambda: [n for n in ('width', 'depth', 'shape', 'holes', 'label', 'size', 'delay', 'fail')
                                   if self.ev('(n) => !!document.getElementById("czp-" + n)?.closest("details[open]")', n)]
                self.assertEqual(visible(), ['width', 'depth', 'shape', 'holes', 'label', 'size', 'delay', 'fail'])
                # Folding a group hides its values, keeps the rest, and is kept for the next visit.
                pg.click('.cz-group[data-group="Look"] > summary')
                self.assertEqual(visible(), ['width', 'depth', 'delay', 'fail'])
                fold = '() => localStorage.getItem(`cz:${viewer.custom.status.project}:fold:Look`)'
                self.assertEqual(self.ev(fold), 'shut')
                self.tab('Look')
                pg.wait_for_function(fold + ' === "open"')    # toggle fires a moment later
                self.assertEqual(pg.locator('#czp-shape option').all_inner_texts(), ['Round', 'Square'])
                self.assertEqual(pg.get_attribute('#czp-holes', 'role'), 'switch')
                self.assertEqual(pg.get_attribute('#czp-label', 'maxlength'), '5')
                self.assertEqual(pg.locator('.cz-vec').count(), 3)
                # More: folded at first, holds the rest, with their own help.
                self.assertEqual(pg.inner_text('#cz-more summary'), 'More')
                self.assertFalse(pg.is_visible('#czp-wall'))
                pg.click('#cz-more summary')
                self.assertTrue(pg.is_visible('#czp-wall'))
                self.assertIn('the wall of the lid', self.row('wall').inner_text())
                self.assertEqual(pg.inner_text('#cz .cz-design'), 'OpenSCAD · box.scad')
                # The label's tooltip has the name and help; the unit is shown.
                self.tab('Size')
                # No tooltip on the label: the name in the design file sits grey after it (31).
                self.assertIsNone(pg.get_attribute('label[for="czp-width"]', 'title'))
                self.assertEqual(self.row('width').locator('.cz-top').inner_text().strip(), 'Width (width)')
                self.assertEqual(pg.inner_text('label[for="czp-width"] .cz-pname'), ' (width)')
                # The unit sits right of the box, and the boxes line up whether a row has a unit or not.
                edge = lambda sel: self.ev('(s) => { const r = document.querySelector(s).getBoundingClientRect(); return [r.left, r.right]; }', sel)
                box, unit = edge('#czp-width'), edge('#czp-width ~ .cz-unit')
                self.assertEqual(pg.inner_text('#czp-width ~ .cz-unit'), 'mm')
                self.assertLess(box[1], unit[0])
                self.assertLess(unit[0] - box[1], 8, 'the unit is close to its box')
                self.assertEqual(edge('#czp-depth')[1], box[1])
                self.tab('Look')
                self.assertEqual(edge('#czp-count')[1], box[1], 'a box with − and + lines up with the others')
                self.assertEqual(edge('#czp-size-2')[1], box[1])
                self.tab('Test')
                self.assertEqual(edge('#czp-delay')[1], box[1], 'a box with no unit lines up too')
                self.tab('Size')
                self.assertIn('how wide the body is', self.row('width').inner_text())

    def test_a_value_renders_and_reset_goes_back(self):
        for size in WIDTHS:
            with self.at(size):
                pg = self.page
                self.set_number('width', '60')
                self.chip_is('Preview')
                self.wait_body(60)
                self.assertRegex(self.chip(), r'^Preview · [\d.]+ s$', 'the chip says how long it took')
                self.assertEqual(self.says(), '', 'no sentence under it')
                self.assertTrue(pg.is_visible('#title .preview-tag'))
                self.assertIn('changed', self.row('width').get_attribute('class'))
                self.assertTrue(self.row('width').locator('.cz-reset1').is_visible())
                self.assertTrue(pg.is_visible('.cz-line #cz-reset'), 'Reset sits after "1 changed"')
                # The slider moved with the box.
                self.assertEqual(self.row('width').locator('input[type=range]').input_value(), '60')
                # ↺ puts it back, and the saved parts come back with no render.
                renders = len(self.project.renders())
                self.row('width').locator('.cz-reset1').click()
                self.chip_is('Saved design')
                self.wait_body(40)
                self.assertFalse(pg.is_visible('#title .preview-tag'))
                self.assertFalse(pg.is_visible('#cz-reset'), 'nothing changed: no Reset')
                self.project.idle()
                self.assertEqual(self.project.c.status()['last'], None)
                self.assertEqual(len(self.project.renders()), renders, 'going back rendered again')

    def test_slider_and_arrow_keys(self):
        for size in WIDTHS:
            with self.at(size):
                pg = self.page
                slider = self.row('width').locator('input[type=range]')
                slider.fill('70')               # moves it and fires input, like a drag that ends at 70
                self.assertEqual(pg.input_value('#czp-width'), '70')
                self.chip_is('Not updated yet', 2000)
                self.chip_is('Preview')
                self.wait_body(70)
                pg.focus('#czp-width')
                pg.keyboard.press('ArrowUp')
                pg.keyboard.press('Shift+ArrowUp')
                self.assertEqual(pg.input_value('#czp-width'), '81')
                self.chip_is('Preview')
                self.wait_body(81)
                # Arrows stop at the ends.
                for _ in range(3):
                    pg.keyboard.press('Shift+ArrowUp')
                self.assertEqual(pg.input_value('#czp-width'), '100')

    def test_typing_waits_then_renders(self):
        for size in WIDTHS:
            with self.at(size):
                pg = self.page
                renders = len(self.project.renders())
                pg.fill('#czp-width', '')
                pg.type('#czp-width', '55', delay=50)
                self.chip_is('Not updated yet', 2000)
                self.chip_is('Preview', 15000)
                self.wait_body(55)
                self.project.idle()
                self.assertEqual([v['width'] for v in self.project.renders()[renders:]], [55],
                                 'typing "55" rendered more than once (or rendered 5)')
                # Leaving the box sends at once.
                pg.fill('#czp-width', '57')
                pg.focus('#czp-depth')
                self.chip_is('Preview')
                self.wait_body(57)

    def test_wrong_values_turn_red_and_nothing_renders(self):
        for size in WIDTHS:
            with self.at(size):
                pg = self.page
                asked = self.project.c.asked
                self.set_number('width', '12abc')
                row = self.row('width')
                self.assertIn('wrong', row.get_attribute('class'))
                self.assertEqual(row.locator('.cz-err').inner_text(), 'Must be a number.')
                self.assertNotIn('soft', row.locator('.cz-err').get_attribute('class'))
                self.assertEqual(pg.get_attribute('#czp-width', 'aria-invalid'), 'true')
                self.assertTrue(self.chip().startswith('Not updated yet'))
                self.assertIn('Fix incorrect parameters (red) to update the view.', self.says())
                self.assertEqual(pg.input_value('#czp-width'), '12abc', 'the value was changed for the person')
                # A second wrong value, and Enter in it: a wrong kind is never asked about. (Text over its
                # length can't be typed: the box stops at it.)
                self.set_number('depth', 'deep')
                self.assertEqual(self.row('depth').locator('.cz-err').inner_text(), 'Must be a number.')
                self.assertFalse(pg.is_visible('#cz-outside'), 'a wrong value is never asked about')
                self.tab('Look')
                pg.fill('#czp-label', 'toolong')
                self.assertEqual(pg.input_value('#czp-label'), 'toolo')
                self.tab('Size')
                self.set_number('depth', '20')
                pg.wait_for_timeout(1000)
                self.assertEqual(self.project.c.asked, asked, 'a wrong value was sent')
                # Fixed, it renders.
                self.tab('Look')
                pg.fill('#czp-label', 'hi')
                pg.press('#czp-label', 'Enter')
                self.tab('Size')
                self.set_number('width', '30')
                self.chip_is('Preview')
                self.wait_body(30)
                self.assertEqual(self.project.c.status()['shown']['label'], 'hi')

    def test_outside_values_build_after_a_yes(self):
        for size in WIDTHS:
            with self.at(size):
                pg = self.page
                asked = self.project.c.asked
                w = 5 + list(WIDTHS).index(size)          # under the design's 10
                self.set_number('width', str(w))
                row = self.row('width')
                self.assertIn('outside', row.get_attribute('class'))
                self.assertNotIn('wrong', row.get_attribute('class'))
                err = row.locator('.cz-err')
                self.assertEqual(err.inner_text(), 'Outside its limits: the design wants at least 10.')
                self.assertIn('soft', err.get_attribute('class'))
                self.assertEqual(pg.get_attribute('#czp-width', 'aria-invalid'), 'false')
                # Enter asks first. Go back: nothing is sent, and the head says how to build it.
                pg.wait_for_selector('#cz-outside', state='visible')
                self.assertEqual(pg.inner_text('#cz-outside h2'), "Build outside the design's limits?")
                self.assertEqual(pg.inner_text('#cz-outside li'), 'Width: %d mm (the design wants at least 10)' % w)
                self.assertEqual(self.ev('() => document.activeElement.textContent'), 'Build anyway')
                pg.click('#cz-outside button:text-is("Go back")')
                pg.wait_for_selector('#cz-outside', state='hidden')
                self.assertTrue(self.chip().startswith('Not updated yet'))
                self.assertIn("A parameter is outside the design's limits. Press Enter in its box to build with it.",
                              self.says())
                # Live on: the question never comes back by itself (the panel looks every 2 s).
                pg.locator('#czp-width').blur()
                pg.wait_for_timeout(4500)
                self.assertFalse(pg.is_visible('#cz-outside'), 'the question came back on its own')
                self.assertEqual(self.project.c.asked, asked, 'sent without a yes')
                # Typing a value outside, with no Enter, doesn't ask either.
                self.set_number('width', str(w), enter=False)
                pg.wait_for_timeout(2500)
                self.assertFalse(pg.is_visible('#cz-outside'), 'asked while typing')
                # Esc is a no too.
                pg.press('#czp-width', 'Enter')
                pg.wait_for_selector('#cz-outside', state='visible')
                pg.keyboard.press('Escape')
                pg.wait_for_selector('#cz-outside', state='hidden')
                pg.wait_for_timeout(500)
                self.assertEqual(self.project.c.asked, asked, 'sent after Esc')
                self.assertIn("A parameter is outside the design's limits.", self.says())
                # Build anyway: it builds with the value.
                pg.press('#czp-width', 'Enter')
                pg.click('#cz-outside button:text-is("Build anyway")')
                self.chip_is('Preview')
                self.wait_body(w)
                self.assertEqual(self.project.renders()[-1]['width'], w)
                # The yes holds for that value: another change builds without asking.
                before = self.project.c.asked
                self.set_number('depth', '25')
                self.until(lambda: self.project.c.asked > before, 'the change never went out')
                self.project.idle()
                self.assertFalse(pg.is_visible('#cz-outside'))
                self.assertEqual(self.project.c.status()['shown']['depth'], 25)
                # So does a reload: the server holds the yes.
                pg.reload()
                pg.wait_for_function(LOADED, timeout=30000)
                self.chip_is('Preview')
                self.assertIn('outside', row.get_attribute('class'))
                self.assertEqual(pg.input_value('#czp-width'), str(w))
                self.assertEqual(row.locator('.cz-err').inner_text(), 'Outside its limits: the design wants at least 10.')
                before = self.project.c.asked
                self.set_number('depth', '30')
                self.until(lambda: self.project.c.asked > before, 'the change never went out')
                self.project.idle()
                self.assertFalse(pg.is_visible('#cz-outside'))
                self.assertEqual(self.project.c.status()['shown']['depth'], 30)
                # A new value outside asks again.
                self.set_number('width', '200')
                pg.wait_for_selector('#cz-outside', state='visible')
                self.assertEqual(pg.inner_text('#cz-outside li'), 'Width: 200 mm (the design wants at most 100)')
                pg.click('#cz-outside button:text-is("Go back")')
                # Reset goes back to the design file's value with no question.
                row.locator('.cz-reset1').click()
                self.assertNotIn('outside', row.get_attribute('class'))
                self.assertFalse(pg.is_visible('#cz-outside'))
                pg.click('#cz-reset')
                self.chip_is('Saved design')

    def test_f5_updates_when_it_may(self):
        # OpenSCAD's Preview key: it sends what waits, never a red value or past an open question, and
        # with the panel closed it's the browser's own reload.
        pg = self.open('wide')
        # A headless browser never reloads on F5: kept() says whether the page took the key from it.
        self.ev('() => addEventListener("keydown", (e) => { if (e.key === "F5") window.f5Kept = e.defaultPrevented; })')
        def kept():
            k = self.ev('() => window.f5Kept')
            self.ev('() => { window.f5Kept = null; }')
            return k
        pg.click('.cz-liverow label')                       # Update live off: changes wait for F5
        self.set_number('width', '70', enter=False)
        pg.locator('#czp-width').blur()
        self.chip_is('Not updated yet')
        pg.keyboard.press('F5')
        self.chip_is('Preview')
        self.wait_body(70)
        self.assertIs(kept(), True, 'F5 would reload the page')
        # Still typing in the box: F5 takes what's there.
        self.set_number('width', '76', enter=False)
        pg.press('#czp-width', 'F5')
        self.wait_body(76)
        self.assertIs(kept(), True)
        # A red value: nothing goes out.
        asked = self.project.c.asked
        self.set_number('width', '12abc', enter=False)
        pg.locator('#czp-width').blur()
        self.assertTrue(pg.is_disabled('.cz-liverow button:text-is("Update")'))
        self.assertEqual(pg.get_attribute('.cz-liverow button:text-is("Update")', 'title'),
                         'Fix incorrect parameters (red) to update the view')
        pg.keyboard.press('F5')
        pg.wait_for_timeout(800)
        self.assertEqual(self.project.c.asked, asked, 'F5 sent a red value')
        self.assertIs(kept(), True)
        # A value outside the limits: F5 asks first, and with the question open F5 doesn't answer it
        # (nor reload the page under it).
        self.set_number('width', '5', enter=False)
        pg.locator('#czp-width').blur()
        pg.keyboard.press('F5')
        pg.wait_for_selector('#cz-outside', state='visible')
        self.assertIs(kept(), True)
        pg.keyboard.press('F5')
        pg.wait_for_timeout(800)
        self.assertEqual(self.project.c.asked, asked, 'F5 went past the question')
        self.assertTrue(pg.is_visible('#cz-outside'))
        self.assertIs(kept(), True, 'F5 with the question open would reload the page')
        pg.click('#cz-outside button:text-is("Go back")')
        # Update asks too.
        pg.click('.cz-liverow button:text-is("Update")')
        pg.wait_for_selector('#cz-outside', state='visible')
        pg.click('#cz-outside button:text-is("Go back")')
        self.assertEqual(self.project.c.asked, asked, 'Update went past the question')
        self.set_number('width', '40', enter=False)
        # The panel closed: the browser has F5 back. (A headless browser never reloads on F5, so this
        # checks the page leaves the key alone.)
        pg.click('#t-custom')
        self.assertTrue(pg.is_hidden('#cz'))
        asked = self.project.c.asked
        pg.keyboard.press('F5')
        pg.wait_for_timeout(800)
        self.assertIs(kept(), False, 'the closed panel kept F5 from the browser')
        self.assertEqual(self.project.c.asked, asked, 'F5 with the panel closed sent the values')

    def test_esc_on_the_question_leaves_the_render_running(self):
        pg = self.open('wide')
        self.tab('Test')
        self.set_number('delay', '20')
        self.chip_is('Rendering')
        self.tab('Size')
        self.set_number('width', '5')
        pg.wait_for_selector('#cz-outside', state='visible')
        pg.keyboard.press('Escape')
        pg.wait_for_selector('#cz-outside', state='hidden')
        pg.wait_for_timeout(600)
        self.assertEqual(self.project.c.state, 'rendering', 'Esc on the question stopped the render')
        self.assertTrue(self.chip().startswith('Rendering'))
        # The next Esc, with no question open, stops it. The chip then says the held width waits.
        pg.locator('#czp-width').blur()
        pg.keyboard.press('Escape')
        self.chip_is('Not updated yet', 5000)
        self.assertNotEqual(self.project.c.state, 'rendering')
        self.assertIn("A parameter is outside the design's limits.", self.says())

    def test_a_pc_reads_its_own_keys(self):
        pc = tv.new_context(viewport=WIDTHS['wide'])
        pc.add_init_script('''Object.defineProperty(Navigator.prototype, "platform", { get: () => "Win32" });
          Object.defineProperty(Navigator.prototype, "userAgentData", { get: () => undefined });''')
        self.ctx = pc                                       # open() makes its page here
        self.addCleanup(pc.close)
        pg = self.open('wide')
        pg.click('.cz-liverow label')
        self.assertEqual(pg.get_attribute('.cz-liverow button:text-is("Update")', 'title'), 'Update the view (F5)')
        self.assertEqual(pg.get_attribute('#fit', 'title'), 'Fit all visible parts in view (Ctrl+Shift+V)')
        self.tab('Test')
        self.set_number('delay', '20')
        self.chip_is('Rendering')
        self.assertEqual(pg.get_attribute('#cz-status button:text-is("Stop")', 'title'), 'Stop rendering (Esc)')
        pg.press('#czp-delay', 'Escape')                    # from inside its box, as F5
        self.chip_is('Stopped', 5000)
        self.page.close()
        self.page = None

    def test_choice_switch_text_and_reset_all(self):
        for size in WIDTHS:
            with self.at(size):
                pg = self.page
                self.tab('Look')
                pg.select_option('#czp-shape', label='Square')
                self.row('holes').locator('label.cz-switchbox').click()
                self.assertEqual(self.row('holes').locator('.cz-onoff').inner_text(), 'On')
                pg.fill('#czp-label', 'hey')
                pg.press('#czp-label', 'Enter')
                self.chip_is('Preview')
                self.project.idle()
                shown = self.project.c.status()['shown']
                self.assertEqual((shown['shape'], shown['holes'], shown['label']), ('square', 'yes', 'hey'))
                self.assertEqual(pg.locator('.cz-row.changed').count(), 3, 'a dot on each changed value')
                pg.click('#cz-reset')
                self.chip_is('Saved design')
                self.assertEqual(pg.input_value('#czp-label'), 'hi')
                self.assertEqual(self.row('holes').locator('.cz-onoff').inner_text(), 'Off')
                self.assertEqual(self.ev('() => document.querySelectorAll(".cz-row.changed").length'), 0)

    def test_update_live_off(self):
        for size in WIDTHS:
            with self.at(size):
                pg = self.page
                self.assertTrue(pg.is_hidden('.cz-liverow button:text-is("Update")'))
                pg.click('.cz-liverow label')
                self.assertFalse(pg.is_checked('#cz-live'))
                self.assertTrue(pg.is_visible('.cz-liverow button:text-is("Update")'))
                before = len(self.project.renders())
                self.set_number('width', '70', enter=False)
                pg.locator('#czp-width').blur()
                self.chip_is('Not updated yet')
                self.assertIn('Press Update to update the view.', self.says())
                self.assertIn('primary', pg.get_attribute('.cz-liverow button:text-is("Update")', 'class'))
                time.sleep(1.2)
                self.assertEqual(len(self.project.renders()), before, 'rendered with live off')
                pg.click('.cz-liverow button:text-is("Update")')
                self.chip_is('Preview')
                self.wait_body(70)
                # Enter in a box still renders at once; the choice stays after a reload.
                self.set_number('width', '72')
                self.chip_is('Preview')
                self.wait_body(72)
                pg.reload()
                pg.wait_for_function(LOADED, timeout=30000)
                self.chip_is('Preview')
                self.assertFalse(pg.is_checked('#cz-live'))
                # Turning it back on sends what's waiting.
                self.set_number('width', '74', enter=False)
                pg.locator('#czp-width').blur()
                self.chip_is('Not updated yet')
                pg.click('.cz-liverow label')
                self.chip_is('Preview')
                self.wait_body(74)
                self.assertTrue(pg.is_hidden('.cz-liverow button:text-is("Update")'))

    def test_unsent_values_survive_a_reload(self):
        # With Update live off, values changed and not sent yet come back after a reload, still unsent.
        pg = self.open('wide')
        pg.click('.cz-liverow label')
        self.set_number('width', '70', enter=False)
        pg.locator('#czp-width').blur()
        self.chip_is('Not updated yet')
        before = len(self.project.renders())
        pg.wait_for_timeout(700)
        pg.reload()
        pg.wait_for_function(LOADED, timeout=30000)
        self.chip_is('Not updated yet')
        self.assertEqual(pg.input_value('#czp-width'), '70')
        self.assertEqual(len(self.project.renders()), before, 'sent on its own after the reload')
        pg.click('.cz-liverow button:text-is("Update")')
        self.chip_is('Preview')
        self.wait_body(70)
        # Once sent, a reload shows the server's values: nothing waits any more.
        pg.wait_for_timeout(700)
        pg.reload()
        pg.wait_for_function(LOADED, timeout=30000)
        self.chip_is('Preview')
        self.assertEqual(pg.input_value('#czp-width'), '70')

    def test_update_live_starts_by_engine_and_is_kept_per_project(self):
        # On for OpenSCAD, off for Fusion (each build holds Fusion for seconds); the person's choice is
        # kept per project, since every project is served on the same port and shares the store.
        pg = self.open('wide')
        self.assertTrue(pg.is_checked('#cz-live'))
        def as_fusion(route):
            s = route.fetch().json()
            s.update(kind='fusion', project='another')
            route.fulfill(status=200, content_type='application/json', body=json.dumps(s))
        def load():
            pg.reload()
            pg.wait_for_function(LOADED, timeout=30000)
            pg.wait_for_function('() => viewer.custom.status')
        pg.route('**/customize.json*', as_fusion)
        load()
        self.assertFalse(pg.is_checked('#cz-live'))
        self.assertTrue(pg.is_visible('.cz-liverow button:text-is("Update")'))
        pg.click('.cz-liverow label')
        self.assertEqual(self.ev('() => localStorage.getItem("cz:another:live")'), 'on')
        pg.unroute('**/customize.json*')
        load()
        self.assertTrue(pg.is_checked('#cz-live'))
        pg.click('.cz-liverow label')                       # off here; the other project keeps its on
        self.assertFalse(pg.is_checked('#cz-live'))
        pg.route('**/customize.json*', as_fusion)
        load()
        self.assertTrue(pg.is_checked('#cz-live'))
        pg.unroute('**/customize.json*')
        load()
        self.assertFalse(pg.is_checked('#cz-live'))
        pg.click('.cz-liverow label')

    def test_fusion_render_says_where_it_is(self):
        # A Fusion render shows the stage the server reads: in the runner's queue (and, after a while,
        # the likely cause), or building with the build log's step.
        pg = self.open('wide')
        stage, extra = None, {}
        def rendering(route):
            s = route.fetch().json()
            s.update({'kind': 'fusion', 'state': 'rendering', 'elapsed': 3.0, 'stage': dict(stage) if stage else None, **extra})
            route.fulfill(status=200, content_type='application/json', body=json.dumps(s))
        pg.route('**/customize.json*', rendering)
        self.chip_is('Sending to Fusion', 5000)              # the worker hasn't queued it yet: never "Rendering"
        stage = {'step': 'queued', 'for': 3.0, 'now': ''}
        self.chip_is('Waiting for Fusion', 5000)
        self.assertNotIn('CadApprenticeRunner', pg.inner_text('#cz-status'))
        stage['for'] = 20.0
        pg.wait_for_function('() => document.querySelector("#cz-status").textContent.includes("CadApprenticeRunner")', timeout=5000)
        stage.update(step='building', now='make Tower front')
        self.chip_is('Building in Fusion', 5000)
        pg.wait_for_function('() => document.querySelector("#cz-status").textContent.includes("Now: make Tower front")', timeout=5000)
        self.assertNotIn('CadApprenticeRunner', pg.inner_text('#cz-status'))
        # A newer value while Fusion builds: it can't stop halfway, so the panel says it finishes first,
        # still with the step Fusion is on.
        extra.update(state='stopping', busy_why='finishing the last Fusion build first')
        stage.update(now='export tower_1.stl')
        self.chip_is('Stopping', 5000)
        pg.wait_for_function('() => /Finishing the last Fusion build first[.] Now: export tower_1[.]stl/.test(document.querySelector("#cz-status").textContent)', timeout=5000)
        pg.unroute('**/customize.json*')
        self.chip_is('Saved design', 5000)

    def test_server_stopped_and_back(self):
        # The server stops: the panel says so instead of the browser's "Failed to fetch", keeps the
        # value changed meanwhile, and sends it once the server answers again.
        pg = self.open('wide')
        asked = self.project.c.asked
        for path in ('**/customize.json*', '**/customize', '**/scene.json*'):
            pg.route(path, lambda r: r.abort())
        self.chip_is('Viewer stopped', 10000)
        pg.fill('#czp-width', '52')
        pg.focus('#czp-depth')
        pg.wait_for_function("() => document.querySelector('#cz-status').textContent.includes(\"Your changes go out once it's back.\")", timeout=5000)
        self.assertNotIn('Failed to fetch', self.says())
        self.assertEqual(self.chip(), 'Viewer stopped')
        self.assertEqual(self.project.c.asked, asked, 'a value reached the server while it was down')
        for path in ('**/customize.json*', '**/customize', '**/scene.json*'):
            pg.unroute(path)
        self.chip_is('Preview', 15000)
        self.wait_body(52)
        self.project.idle()
        self.assertEqual(self.project.renders()[-1]['width'], 52)

    def test_steppers_and_color(self):
        for size in WIDTHS:
            with self.at(size):
                pg = self.page
                self.tab('Look')
                # A number with no range: − and + beside the box, no slider.
                self.assertEqual(self.row('count').locator('input[type=range]').count(), 0)
                self.row('count').locator('button.cz-step:text-is("+")').click()
                self.assertEqual(pg.input_value('#czp-count'), '4')
                self.chip_is('Preview')
                self.project.idle()
                self.assertEqual(self.project.renders()[-1]['count'], 4)
                self.row('count').locator('button.cz-step:text-is("−")').click()
                self.row('count').locator('button.cz-step:text-is("−")').click()
                self.assertEqual(pg.input_value('#czp-count'), '2')
                # A color: the swatch shows the hex, picking one fills the box and renders.
                self.assertEqual(pg.input_value('#czp-tint + input[type=color]'), '#ff8800')
                pg.locator('#czp-tint + input[type=color]').evaluate(
                    '(e) => { e.value = "#00aa44"; e.dispatchEvent(new Event("input", { bubbles: true })); }')
                self.assertEqual(pg.input_value('#czp-tint'), '#00aa44')
                self.chip_is('Preview')
                self.project.idle()
                last = self.project.renders()[-1]
                self.assertEqual((last['count'], last['tint']), (2, '#00aa44'))
                pg.fill('#czp-tint', 'red')        # a name: the swatch can't show it, the box keeps it
                self.assertIn('none', pg.get_attribute('#czp-tint + input[type=color]', 'class'))

    def test_labels_help_and_errors_are_tied(self):
        for size in WIDTHS:
            with self.at(size):
                pg = self.page
                about = pg.get_attribute('#czp-width', 'aria-describedby').split()
                self.assertEqual(about, ["czp-width-help", "czp-width-err"])
                self.assertEqual(pg.inner_text('#czp-width-help'), 'how wide the body is')
                self.assertFalse(self.row('width').locator('.cz-dot').is_visible())
                self.set_number('width', '5x')
                self.assertEqual(pg.get_attribute('#czp-width', 'aria-invalid'), 'true')
                self.assertEqual(pg.inner_text('#czp-width-err'), 'Must be a number.')
                # Outside the limits isn't invalid: it may build, after a yes.
                self.set_number('width', '5', enter=False)
                self.assertEqual(pg.get_attribute('#czp-width', 'aria-invalid'), 'false')
                self.assertEqual(pg.inner_text('#czp-width-err'), 'Outside its limits: the design wants at least 10.')
                self.set_number('width', '50')
                self.assertEqual(pg.get_attribute('#czp-width', 'aria-invalid'), 'false')
                dot = self.row('width').locator('.cz-dot')
                self.assertTrue(dot.is_visible())
                self.assertEqual(dot.get_attribute('aria-label'), 'changed')
                self.assertIn('Changed', dot.get_attribute('title'))
                self.chip_is('Preview')

    def test_cancel_and_escape(self):
        for size in WIDTHS:
            with self.at(size):
                pg = self.page
                self.tab('Test')
                # Just after a slow-paced look, so the next one is 2 s away: the chip must not wait for it.
                with pg.expect_response(lambda r: 'customize.json' in r.url, timeout=5000):
                    pass
                t0 = time.time()
                self.set_number('delay', '20')
                self.chip_is('Rendering')
                self.assertLess(time.time() - t0, 1.5, 'the chip lagged behind the render')
                self.assertTrue(pg.is_visible('#cz .cz-progress'))
                pg.click('#cz-status button:text-is("Stop")')
                self.chip_is('Stopped', 5000)
                self.assertIn('Rendering stopped. The model shows the last parameters that worked.', self.says())
                self.assertFalse(pg.is_visible('#cz .cz-progress'))
                # Esc does the same.
                self.set_number('delay', '19')
                self.chip_is('Rendering')
                pg.locator('#czp-delay').blur()
                pg.keyboard.press('Escape')
                self.chip_is('Stopped', 5000)
                self.wait_body(40)

    def test_newest_values_win(self):
        for size in WIDTHS:
            with self.at(size):
                self.tab('Test')
                self.set_number('delay', '25')
                self.chip_is('Rendering')
                t0 = time.time()
                self.set_number('delay', '0')
                self.tab('Size')
                self.set_number('width', '66')
                self.chip_is('Preview', 15000)
                self.assertLess(time.time() - t0, 15, 'the slow render was not stopped')
                self.wait_body(66)
                self.project.idle()
                last = self.project.renders()[-1]
                self.assertEqual((last['width'], last['delay']), (66, 0), 'the newest values rendered last')

    def test_error_keeps_the_last_model_and_writes_no_note(self):
        for size in WIDTHS:
            with self.at(size):
                pg = self.page
                w = 50 + list(WIDTHS).index(size)
                self.set_number('width', str(w))
                self.chip_is('Preview')
                self.wait_body(w)
                self.tab('Test')
                pg.locator('#czp-fail').check()
                # The chip says what went wrong in a few words, and hovering it gives the detail.
                self.chip_is('Body failed with these values')
                self.assertIn('the body broke at width %d' % w, pg.get_attribute('#cz-head .chip', 'title'))
                self.assertEqual(pg.inner_text('#cz-status .cz-error strong').strip(), 'Body failed with these values.')
                self.assertIn('the body broke at width %d' % w, pg.inner_text('#cz-status .cz-error'))
                self.assertIn('The model shows the last parameters that worked.', self.says())
                self.wait_body(w)
                # Other values fix it, so it stays between the person and the panel.
                self.assertEqual(self.project.notes(), [], 'a failed preview was noted for the agent')
                self.assertEqual(pg.locator('#cz button:text-is("Tell my agent")').count(), 0)
                # The error box fits inside the panel, however long the message.
                ok = self.ev('''() => { const e = document.querySelector('#cz-status .cz-error'), p = document.getElementById('cz');
                  return e.getBoundingClientRect().right <= p.getBoundingClientRect().right; }''')
                self.assertTrue(ok)
                pg.locator('#czp-fail').uncheck()
                self.chip_is('Preview')

    def test_save_writes_the_design_file(self):
        """Save (D37): a dialog lists each changed value, the file's then yours, ticked; the ticked ones
        go into the design file, one the panel can't write goes to the agent, and nothing renders again."""
        scad, view = self.project.dir / 'box.scad', self.project.dir / 'view.json'
        keep = scad.read_text(), view.read_text()
        self.addCleanup(lambda: (scad.write_text(keep[0]), view.write_text(keep[1])))
        for size in ('wide', 'narrow'):
            with self.at(size):
                pg = self.page
                scad.write_text(keep[0])
                view.write_text(keep[1])
                self.assertTrue(pg.is_disabled('#cz-head .exit button:text-is("Save")'), 'nothing to save yet')
                self.assertEqual(pg.locator('#cz button:text-is("Tell my agent")').count(), 0, 'only in the error box')
                self.set_number('width', '45')
                self.chip_is('Preview')
                pg.fill('#czp-label', 'hey')
                pg.press('#czp-label', 'Enter')
                self.chip_is('Preview')
                self.project.idle()
                self.assertEqual(pg.inner_text('.cz-changed'), '2 changed')
                self.assertEqual(pg.get_attribute('#t-custom', 'data-state'), 'changed')
                self.assertIn('primary', pg.get_attribute('#cz-head .exit button:text-is("Save")', 'class'))
                renders = len(self.project.renders())
                pg.click('#cz-head .exit button:text-is("Save")')
                pg.wait_for_selector('.cz-save-row')
                rows = self.ev('''() => [...document.querySelectorAll('.cz-save-row')].map((r) => [
                  r.querySelector('.cz-save-name').textContent, r.querySelector('.cz-save-vals').textContent,
                  r.querySelector('input').checked, !!r.querySelector('.cz-save-why')])''')
                self.assertEqual(rows, [['Width', '40 → 45 mm', True, False], ['Label', '"hi" → "hey"', True, True]])
                self.assertTrue(pg.inner_text('.cz-save-why').startswith("Can't save here: "), pg.inner_text('.cz-save-why'))
                self.assertTrue(pg.inner_text('.cz-save-why').endswith('. Saving sends it to your agent as a note.'))
                self.assertEqual(pg.inner_text('.cz-save-foot .primary'), 'Save 2 parameters')
                if self.narrow:          # the person keeps the label out
                    pg.locator('.cz-save-row input[data-name=label]').uncheck()
                    self.assertEqual(pg.inner_text('.cz-save-foot .primary'), 'Save 1 parameter')
                pg.click('.cz-save-foot .primary')
                pg.wait_for_selector('#cz-save', state='hidden')
                pg.wait_for_selector('#toast', state='visible')
                toast = pg.inner_text('#toast')
                # Wide leaves the label to the agent, so its round builds; narrow saved all it ticked.
                self.assertIn('Saved 1 parameter to box.scad. ' +
                              ('Rebuilding the parts…' if self.narrow else 'Your agent rebuilds the parts next.'), toast)
                self.assertEqual('went to your agent' in toast, not self.narrow)
                self.assertIn('width = 45;', scad.read_text())
                self.assertNotIn('label', scad.read_text())
                pg.wait_for_selector('#cz', state='hidden')          # done, like the comments' Save
                notes = [n for n in self.project.notes() if n.get('kind') == 'save' or 'saved' in n]
                self.assertEqual(len(notes), 1, self.project.notes())
                time.sleep(0.8)
                self.assertEqual(len(self.project.renders()), renders, 'the Save rendered again')

    def test_save_when_the_file_changed(self):
        """The file moves while the dialog is open: Save shows its values now instead of writing."""
        scad, view = self.project.dir / 'box.scad', self.project.dir / 'view.json'
        keep = scad.read_text(), view.read_text()
        self.addCleanup(lambda: (scad.write_text(keep[0]), view.write_text(keep[1])))
        with self.at('wide'):
            pg = self.page
            self.set_number('width', '45')
            self.chip_is('Preview')
            pg.click('#cz-head .exit button:text-is("Save")')
            pg.wait_for_selector('.cz-save-row')
            scad.write_text('width = 50;\n')
            pg.click('.cz-save-foot .primary')
            pg.wait_for_function("() => document.querySelector('.cz-save-vals')?.textContent === '50 → 45 mm'")
            self.assertIn('The design file changed. These are its new parameters.', pg.inner_text('.cz-save-warn'))
            self.assertEqual(scad.read_text(), 'width = 50;\n', 'wrote over the new file')
            pg.click('.cz-save-foot .primary')
            pg.wait_for_selector('#cz-save', state='hidden')
            self.assertIn('width = 45;', scad.read_text())

    def test_the_design_files_own_values_never_ask(self):
        """A value outside its limits that the design file itself holds: the row says so, nothing asks."""
        scad, view = self.project.dir / 'box.scad', self.project.dir / 'view.json'
        keep = scad.read_text(), view.read_text()
        mine = self.project.worker.parent / 'file_values.json'
        def file_width(w):
            self.until(lambda: (self.project.c.status().get('baseline') or {}).get('width') == w,
                       f"the server never read the file's width {w}")
        self.addCleanup(lambda: (mine.unlink(missing_ok=True), scad.write_text(keep[0]), view.write_text(keep[1]),
                                 file_width(40)))
        with self.at('wide'):
            pg = self.page
            row = self.row('width')
            mine.write_text(json.dumps({'width': 5}))
            scad.write_text('width = 5;\n')
            file_width(5)
            pg.wait_for_function("() => document.querySelector('#czp-width-problem')?.textContent.length > 0", timeout=10000)
            if row.locator('.cz-reset1').is_visible():
                row.locator('.cz-reset1').click()         # ↺ brings the file's 5 back, as it is
            pg.wait_for_function("() => document.querySelector('#czp-width').value === '5'")
            self.project.idle()
            self.assertEqual(pg.inner_text('#czp-width-problem'),
                             "The design file's own value, 5, is outside its limits: the design wants at least 10.")
            self.assertNotIn('outside', row.get_attribute('class'))
            before = self.project.c.asked
            self.set_number('depth', '25')
            self.until(lambda: self.project.c.asked > before, 'the change never went out')
            self.assertFalse(pg.is_visible('#cz-outside'), "asked about the design file's own value")
            self.project.idle()
            self.assertEqual(self.project.c.status()['shown']['width'], 5)

    def test_the_other_kinds_send_their_own_values(self):
        """A font, a dropdown of numbers and a vector of 4: each sends a value of its own kind."""
        more = self.project.worker.parent / 'more_params.json'
        scad, keep = self.project.dir / 'box.scad', (self.project.dir / 'box.scad').read_text()
        def params_with(name, there):
            self.until(lambda: any(p['name'] == name for p in self.project.c.status().get('params') or []) == there,
                       'the server never read the parameters again')
        self.addCleanup(lambda: (more.unlink(missing_ok=True), scad.write_text(keep), params_with('face', False)))
        more.write_text(json.dumps([
            {'name': 'face', 'label': 'Face', 'kind': 'font', 'value': 'Liberation Sans', 'tab': 'Extra'},
            {'name': 'teeth', 'label': 'Teeth', 'kind': 'choice', 'value': 12, 'tab': 'Extra',
             'options': [{'value': 8, 'label': '8'}, {'value': 12, 'label': '12'}, {'value': 16, 'label': '16'}]},
            {'name': 'quad', 'label': 'Quad', 'kind': 'vector', 'value': [1, 2, 3, 4], 'low': 0, 'high': 10, 'tab': 'Extra'}]))
        scad.write_text(keep + '// more\n')
        params_with('face', True)
        with self.at('wide'):
            pg = self.page
            self.tab('Extra')
            self.assertEqual(pg.get_attribute('#czp-face', 'type'), 'text')
            self.assertEqual(pg.input_value('#czp-face'), 'Liberation Sans')
            pg.fill('#czp-face', 'Liberation Mono')
            pg.press('#czp-face', 'Enter')
            pg.select_option('#czp-teeth', label='16')
            for i, v in enumerate(['4', '3', '2', '1']):
                pg.fill('#czp-quad' + (f'-{i}' if i else ''), v)
            pg.press('#czp-quad-3', 'Enter')
            self.until(lambda: (self.project.renders() or [{}])[-1].get('quad') == [4, 3, 2, 1], 'the vector never went out')
            self.project.idle()
            last = self.project.renders()[-1]
            self.assertEqual((last['face'], last['teeth'], last['quad']), ('Liberation Mono', 16, [4, 3, 2, 1]))
            self.assertIsInstance(last['teeth'], int, 'a dropdown of numbers sends a number')

    def test_save_a_value_outside_its_limits(self):
        """Save writes a value the person built outside the limits, and the dialog says it's outside."""
        scad, view = self.project.dir / 'box.scad', self.project.dir / 'view.json'
        keep = scad.read_text(), view.read_text()
        self.addCleanup(lambda: (scad.write_text(keep[0]), view.write_text(keep[1])))
        with self.at('wide'):
            pg = self.page
            self.set_number('width', '7')
            pg.click('#cz-outside button:text-is("Build anyway")')
            self.chip_is('Preview')
            save = '#cz-head .exit button:text-is("Save")'
            self.assertTrue(pg.is_enabled(save), 'amber values can be saved')
            self.assertEqual(pg.get_attribute(save, 'title'), 'Save parameters to the design file')
            pg.click(save)
            pg.wait_for_selector('.cz-save-row')
            self.assertEqual(pg.inner_text('.cz-save-row:has(input[data-name=width]) .cz-save-why'), 'Outside its limits: the design wants at least 10.')
            self.assertTrue(pg.is_enabled('#cz-save .cz-save-foot .primary'))
            for b in pg.locator('.cz-save-row input').all():
                b.uncheck()
            self.assertTrue(pg.is_disabled('#cz-save .cz-save-foot .primary'))
            self.assertEqual(pg.get_attribute('#cz-save .cz-save-foot .primary', 'title'), 'Pick at least one parameter to save')
            pg.locator('.cz-save-row input[data-name=width]').check()
            pg.click('#cz-save .cz-save-foot .primary')
            pg.wait_for_selector('#cz-save', state='hidden')
            self.assertIn('width = 7;', scad.read_text())

    def test_greyed_out_save_says_why(self):
        with self.at('wide'):
            pg = self.page
            save = '#cz-head .exit button:text-is("Save")'
            self.assertTrue(pg.is_disabled(save))
            self.assertEqual(pg.get_attribute(save, 'title'), 'No changes to save')
            self.set_number('width', '45')
            self.chip_is('Preview')
            self.set_number('depth', 'x')
            self.assertTrue(pg.is_disabled(save))
            self.assertEqual(pg.get_attribute(save, 'title'), 'Fix incorrect parameters (red) to save')
            self.set_number('depth', '20')
            pg.route('**/customize.json*', lambda r: r.abort())
            self.chip_is('Viewer stopped', 10000)
            self.assertTrue(pg.is_disabled(save))
            self.assertEqual(pg.get_attribute(save, 'title'), "Can't save: the viewer stopped")
            pg.unroute('**/customize.json*')

    def test_discard_and_reset(self):
        """Reset puts the values back and leaves the panel open; Discard does that and closes it (D35, D36)."""
        with self.at('wide'):
            pg = self.page
            self.set_number('width', '45')
            self.chip_is('Preview')
            pg.click('#cz-reset')
            self.chip_is('Saved design')
            self.assertTrue(pg.is_visible('#cz'))
            self.assertEqual(pg.get_attribute('#t-custom', 'data-state') or '', '')
            self.set_number('width', '46')
            self.chip_is('Preview')
            pg.click('#cz-head .exit button:text-is("Discard")')
            pg.wait_for_selector('#cz', state='hidden')
            self.chip_is('Saved design')
            self.assertEqual(pg.input_value('#czp-width'), '40')

    def test_a_problem_only_the_agent_can_fix(self):
        # The person isn't sent to fix files by hand: the box says what to tell the agent, and its
        # button leaves the agent a note with the whole error.
        for size in WIDTHS:
            with self.at(size):
                pg = self.page
                self.set_number('width', '77')
                self.chip_is('Needs your agent')
                box = '#cz-status .cz-error.agent'
                self.assertTrue(pg.inner_text(box + ' span').strip().startswith('Add a preview mode. '))
                self.assertIn('never calls cad_apprentice.preview()', pg.get_attribute(box, 'title'))
                self.assertIn('never calls cad_apprentice.preview()', pg.get_attribute('#cz-head .chip', 'title'))
                self.assertNotIn('Change a parameter', self.says())
                pg.click(box + ' button')
                pg.wait_for_selector('#toast', state='visible')
                self.assertEqual(pg.inner_text('#toast'), 'Sent to your agent.')
                fixes = [n for n in self.project.notes() if n.get('fix')]
                self.assertEqual(len(fixes), 1)
                self.assertEqual((fixes[0]['fix'], fixes[0]['asked']), ('Add a preview mode', True))
                self.assertEqual(fixes[0]['all_values']['width'], 77)
                self.assertEqual(len(self.project.notes()), 1, 'the failed preview wrote a note of its own')
                self.assertIn('never calls cad_apprentice.preview()', fixes[0]['text'])

    def test_a_slow_step_shows_the_model_and_asks_for_the_agent(self):
        # A step over its time limit doesn't stop a preview: the model is on screen, and the box offers
        # to send the slow step to the agent, with the values that made it slow.
        for size in WIDTHS:
            with self.at(size):
                pg = self.page
                self.set_number('width', '66')
                self.chip_is('Preview')
                box = '#cz-status .cz-error.agent'
                pg.wait_for_selector(box)
                self.assertTrue(pg.inner_text(box + ' span').strip().startswith('A step is slow in Fusion. '))
                self.assertIn('Hanger web: took 9.0 s', pg.get_attribute(box, 'title'))
                self.assertNotIn('Change a parameter', self.says())
                pg.click(box + ' button')
                pg.wait_for_selector('#toast', state='visible')
                fixes = [n for n in self.project.notes() if n.get('fix')]
                self.assertEqual(len(fixes), 1)
                self.assertEqual((fixes[0]['fix'], fixes[0]['all_values']['width']), ('A step is slow in Fusion', 66))
                self.set_number('width', '45')
                self.chip_is('Preview')
                pg.wait_for_selector(box, state='detached')

    def test_commenting_locks_the_values_at_the_first_mark(self):
        for size in WIDTHS:
            with self.at(size):
                pg = self.page
                titles = lambda: self.ev('''() => Object.fromEntries(['#czp-width', 'label[for=czp-width]', '#cz-live',
                  '#cz-reset', '#fit', '#iso', '#cube'].map((q) => [q, document.querySelector(q).title]))''')
                before = titles()
                self.assertEqual(before['#fit'], 'Fit all visible parts in view (⇧⌘V)')
                self.assertEqual(before['#iso'], 'Corner view: front, right, top (⌘0)')
                pg.click('#t-comment')
                pg.wait_for_selector('#annotate', state='visible')
                # Until the first mark the values still change and render, like the view still moves.
                self.assertFalse(self.ev('() => document.getElementById("cz-set").disabled'))
                self.set_number('width', '65')
                self.chip_is('Preview')
                self.wait_body(65)
                if self.narrow:
                    pg.click('#t-custom')      # close the sheet to draw on the model
                # A mark locks them: grey, and a press says why, by the pointer and under the bar.
                pg.click('#annotate button.tool[data-tool=arrow]')
                box = pg.locator('.astage').bounding_box()
                x, y = box['x'] + box['width'] / 2, box['y'] + box['height'] / 2      # the corners hold the tool rows
                pg.mouse.move(x, y)
                pg.mouse.down()
                pg.mouse.move(x + 50, y + 30, steps=4)
                pg.mouse.up()
                if self.narrow:
                    pg.click('#t-custom')
                self.assertTrue(self.ev('() => document.getElementById("cz-set").disabled'))
                self.assertTrue(pg.is_disabled('#czp-width'))
                self.assertTrue(pg.is_disabled('#cz-reset'))
                if not self.narrow:
                    self.assertEqual(self.says(), 'Save or discard your marks to customize the model.')
                r = pg.locator('#czp-width').bounding_box()
                pg.mouse.click(r['x'] + r['width'] / 2, r['y'] + r['height'] / 2)
                self.assertTrue(pg.is_visible('.abubble'))
                self.assertEqual(pg.inner_text('.abubble'), 'Save or discard your marks to customize the model')
                self.assertEqual(pg.inner_text('#annotate .amsg'), 'Save or discard your marks to customize the model')
                self.assertIn('glow', pg.get_attribute('#annotate .exit', 'class'))
                # The panel's own Discard and Save wait too.
                self.assertTrue(pg.is_disabled('#cz-head .exit button:text-is("Discard")'))
                self.assertTrue(pg.is_disabled('#cz-head .exit button:text-is("Save")'))
                # Each greyed-out control says why, the fieldset's own boxes and labels too, and the view's.
                locked = titles()
                for q in ('#czp-width', 'label[for=czp-width]', '#cz-live', '#cz-reset'):
                    self.assertEqual(locked[q], 'Save or discard your marks to customize the model', q)
                for q in ('#fit', '#iso', '#cube'):
                    self.assertEqual(locked[q], 'Save or discard your marks to move the view', q)
                for b in ('Discard', 'Save'):
                    self.assertEqual(pg.get_attribute('#cz-head .exit button:text-is("%s")' % b, 'title'),
                                     'Save or discard your marks to customize the model', b)
                pg.click('#annotate button.plain:text-is("Discard")')
                pg.wait_for_selector('#annotate', state='hidden')
                self.assertFalse(pg.is_disabled('#czp-width'))
                self.assertEqual(titles(), before, 'the titles came back after the marks went')

    def test_reload_keeps_the_values(self):
        for size in WIDTHS:
            with self.at(size):
                pg = self.page
                self.set_number('width', '72')
                self.chip_is('Preview')
                pg.reload()
                pg.wait_for_function(LOADED, timeout=30000)
                pg.evaluate(HELPERS)
                self.chip_is('Preview')
                self.assertEqual(pg.input_value('#czp-width'), '72')
                self.wait_body(72)

    def test_waits_for_the_agents_round(self):
        for size in WIDTHS:
            with self.at(size):
                pg = self.page
                running = self.project.dir / 'out' / 'running'
                running.parent.mkdir(exist_ok=True)
                running.write_text('%d\n' % os.getpid())
                self.addCleanup(running.unlink, missing_ok=True)
                since = time.time() - 185              # the agent's round started 3 min ago
                os.utime(running, (since, since))
                self.set_number('width', '44')
                self.chip_is('Waiting')
                # It says what for and since when (D9), on the page's own clock, whatever its time zone.
                clock = pg.evaluate('(s) => { const t = new Date(s * 1000); return String(t.getHours()).padStart(2, "0")'
                                    ' + ":" + String(t.getMinutes()).padStart(2, "0"); }', since)
                says = self.says()
                self.assertTrue(any("Waiting for your agent's build to finish, since %s (%d min). Then the preview starts."
                                    % (clock, m) in says for m in (3, 4)), says)
                self.assertTrue(pg.is_visible('#cz-status button:text-is("Stop")'))
                running.unlink()
                self.chip_is('Preview', 10000)
                self.wait_body(44)

    def test_the_foot_says_when_the_file_changed_since_the_build(self):
        """D8: with a snapshot, the panel's foot names the design as built while the file differs from it,
        and previews go on."""
        d = self.project.dir
        scad, view = d / 'box.scad', d / 'view.json'
        keep = scad.read_text(), view.read_text()

        def back():
            scad.write_text(keep[0])
            view.write_text(keep[1])
            for n in ('shown.scad', 'shown.json'):
                (d / 'out' / n).unlink(missing_ok=True)
        self.addCleanup(back)
        (d / 'out').mkdir(exist_ok=True)
        (d / 'out' / 'shown.scad').write_text(keep[0])
        (d / 'out' / 'shown.json').write_text(json.dumps({'design': 'box.scad', 'at': '2026-12-17T14:32:05',
                                                          'mode': 'round', 'sha1': hashlib.sha1(keep[0].encode()).hexdigest()}))
        view.write_text(json.dumps({**json.loads(keep[1]), 'customize': {'openscad': 'box.scad'}}))
        foot = '() => document.querySelector("#cz .cz-design").textContent'
        for size in WIDTHS:
            with self.at(size):
                pg = self.page
                scad.write_text(keep[0])
                pg.wait_for_function(foot + ' === "OpenSCAD · box.scad"')
                self.assertIn(pg.get_attribute('#cz .cz-design', 'title'), ('', None))
                scad.write_text(keep[0] + '// the agent changed it\n')
                pg.wait_for_function(foot + ' === "OpenSCAD · box.scad as built at 14:32"')
                self.assertEqual(pg.get_attribute('#cz .cz-design', 'title'),
                                 'The design file changed after the parts on screen were built. Previews use the '
                                 'design as it was then, until the parts are built again.')
                self.set_number('width', '44')
                self.chip_is('Preview')
                self.wait_body(44)
                scad.write_text(keep[0])
                pg.wait_for_function(foot + ' === "OpenSCAD · box.scad"')

    def test_a_save_during_the_agents_round_says_when_the_parts_rebuild(self):
        """D10: a Save while the agent's round runs goes ahead; its rebuild waits for the round, and the
        chip says so in place of "Rebuilding the parts… N s". With a snapshot, the dialog says the round
        won't use the Save (D2)."""
        d = self.project.dir
        scad = d / 'box.scad'
        keep = scad.read_text()
        self.addCleanup(scad.write_text, keep)
        running = d / 'out' / 'running'
        running.parent.mkdir(exist_ok=True)
        self.addCleanup(running.unlink, missing_ok=True)
        for n in ('shown.scad', 'shown.json'):
            self.addCleanup((d / 'out' / n).unlink, missing_ok=True)
        view = d / 'view.json'
        self.addCleanup(view.write_text, view.read_text())
        # A round that waits while out/running is there, as scad_run's mark_running does.
        waits = self.project.worker.parent / 'fake_waiting_round.py'
        waits.write_text("import os, time\nwhile os.path.exists(os.path.join('out', 'running')):\n"
                         "    time.sleep(0.05)\nprint('round done')\n")
        c = self.project.c
        self.addCleanup(setattr, c, 'rebuilders', c.rebuilders)
        c.rebuilders = {'openscad': waits, 'fusion': waits}
        with self.at('wide'):
            pg = self.page
            self.set_number('width', '45')
            self.chip_is('Preview')
            self.project.idle()
            running.write_text('%d\n' % os.getpid())       # the agent's round starts
            pg.click('#cz-head .exit button:text-is("Save")')
            pg.wait_for_selector('.cz-save-row')
            # No snapshot: the round may read the file the Save writes.
            self.assertIn('Your agent is building right now. Saving changes the file mid-build.', pg.inner_text('.cz-save-warn'))
            pg.keyboard.press('Escape')
            pg.wait_for_selector('#cz-save', state='hidden')
            (d / 'out' / 'shown.scad').write_text(keep)
            (d / 'out' / 'shown.json').write_text(json.dumps({'design': 'box.scad', 'at': '2026-12-17T14:32:05',
                                                              'mode': 'round', 'sha1': hashlib.sha1(keep.encode()).hexdigest()}))
            view.write_text(json.dumps({**json.loads(view.read_text()), 'customize': {'openscad': 'box.scad'}}))
            pg.click('#cz-head .exit button:text-is("Save")')
            pg.wait_for_selector('.cz-save-row')
            self.assertIn("Your agent is building right now. Its build won't use your save; the parts rebuild after it ends.",
                          pg.inner_text('.cz-save-warn'))
            pg.click('.cz-save-foot .primary')
            pg.wait_for_selector('#cz', state='hidden')
            self.assertIn('width = 45;', scad.read_text(), 'the Save went ahead')
            self.assertIn("Saved 1 parameter to box.scad. The parts rebuild when your agent's build ends.", pg.inner_text('#toast'))
            self.until(lambda: (self.project.c.status()['rebuild'] or {}).get('state') == 'waiting', 'the rebuild to wait')
            pg.wait_for_function('() => document.querySelector("#t-custom").title.includes("Saved. The parts rebuild once your agent\'s build ends")')
            pg.click('#t-custom')
            self.chip_is("Saved. The parts rebuild once your agent's build ends")
            # Without a snapshot a new value's preview waits for the rebuild too (D6), and the panel says so.
            for n in ('shown.scad', 'shown.json'):
                (d / 'out' / n).unlink()
            self.set_number('width', '46')
            self.until(lambda: "Your new values wait until your agent's build ends and the parts rebuild from the "
                       "saved values. Then the preview starts." in self.says(), 'the panel to say what the values wait for')
            self.chip_is("Saved. The parts rebuild once your agent's build ends")
            running.unlink()                              # the round ends: the rebuild goes
            self.until(lambda: not self.project.c.rebuilding, 'the rebuild to end')

    def test_off_when_the_design_cannot_run(self):
        view = self.project.dir / 'view.json'
        good = view.read_text()
        self.addCleanup(view.write_text, good)
        for size in WIDTHS:
            with self.at(size):
                pg = self.page
                view.write_text(json.dumps({**json.loads(good), 'customize': {'openscad': 'nope.scad'}}))
                self.chip_is('Needs your agent', 10000)
                self.assertIn('Fix view.json. ', self.says())
                self.assertIn('nope.scad', pg.get_attribute('#cz-status .cz-error', 'title'))
                self.assertFalse(pg.is_visible('#cz-set'))
                view.write_text(good)
                self.chip_is('Saved design', 10000)
                self.assertTrue(pg.is_visible('#czp-width'))


KIT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KIT / 'openscad' / 'tools'))
import scad          # noqa: E402  (the kit's OpenSCAD lookup)
import scad_parts    # noqa: E402  (the kit's own pose of a part, which the page's must match)

# Where a part's own points are on screen in the model's coordinates: its place and its pose.
WHERE = '''([name, pts]) => { const l = T.leaf(name);
  return pts.map((p) => new T.V(...p).applyMatrix4(l.obj.matrix).toArray()); }'''

# Moves a slider as a drag does and reads where the points went at once, in the same turn of the
# page's loop: before any answer from the server can come in.
SLIDE = '''([name, v, part, pts]) => {
  const s = document.getElementById('czp-' + name).closest('.cz-row').querySelector('input[type=range]');
  s.value = v; s.dispatchEvent(new Event('input'));
  const l = T.leaf(part);
  return pts.map((p) => new T.V(...p).applyMatrix4(l.obj.matrix).toArray()); }'''


def kit_pose(table, part, values, pts):
    """Where the kit's scad_parts.part_pose() puts a part's own points at these driver values: what the
    page must show for a part with no place of its own."""
    m = scad_parts.part_pose(table, part, values) or scad_parts.IDENTITY
    return [[sum(m[i][j] * x for j, x in enumerate([*p, 1])) for i in range(3)] for p in pts]


class Near:
    """Points compared to 1e-3 mm: the page's floats, not rounded."""

    def assertNear(self, got, want, tol=1e-3, msg=None):
        self.assertEqual(len(got), len(want), msg)
        for g, w in zip(got, want):
            self.assertEqual(len(g), len(w), msg)
            for a, b in zip(g, w):
                self.assertAlmostEqual(a, b, delta=tol, msg=f'{msg or ""} {got} != {want}')


# The panel's looks at the server.
POLL = lambda r: r.request.method == 'GET' and r.url.split('?')[0].endswith('/customize.json')


def polls(page, n=2):
    """Waits for n more of the panel's looks at the server to come back: whatever a change still had to
    send has gone by then, so a check that nothing happened can't pass only by being early."""
    for _ in range(n):
        with page.expect_response(POLL, timeout=10000):
            pass


def build(design, mode, change=None):
    """A copy of one of the kit's test designs, built with scad_run.py as an agent builds it.
    change: a function from the design's text to the text to build instead."""
    tmp = tempfile.TemporaryDirectory()
    d = Path(tmp.name).resolve() / 'box'
    d.mkdir()
    shutil.copy(KIT / 'openscad' / 'tests' / design, d / design)
    if change:
        (d / design).write_text(change((d / design).read_text()))
    r = subprocess.run([sys.executable, str(KIT / 'openscad' / 'tools' / 'scad_run.py'), str(d / design), *mode],
                       capture_output=True, text=True, timeout=300)
    if r.returncode:
        try:
            scad.binary()
        except SystemExit:           # only no OpenSCAD at all skips; any other failure fails
            tmp.cleanup()
            raise unittest.SkipTest('OpenSCAD not found')
    assert r.returncode == 0, r.stdout + r.stderr
    return tmp, d


def serve_project(d):
    """The viewer's server on a project, with the real Customizer and a quick stand-in for the
    rebuild after a Save."""
    srv = serve.make_server(d, 0)
    h = srv.RequestHandlerClass
    h.customizer.close()
    fake = d.parent / 'fake_round.py'
    fake.write_text('import time\ntime.sleep(0.3)\nprint("round done")\n')
    h.customizer = customize.Customizer(d, lambda: json.loads((d / 'view.json').read_text()),
                                        rebuilders={'openscad': fake, 'fusion': fake})
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, 'http://127.0.0.1:%d/' % srv.server_address[1]


class Joints(Near, unittest.TestCase):
    """The kit's hinged box, built with scad_run.py live: the page poses its moving parts at once,
    and a driver alone builds nothing."""

    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.dir = build('hinged_box.scad', ['live'])
        cls.srv, cls.url = serve_project(cls.dir)
        cls.c = cls.srv.RequestHandlerClass.customizer
        cls.ctx = tv.new_context(viewport=WIDTHS['wide'])
        cls.view = json.loads((cls.dir / 'view.json').read_text())
        cls.base = {**cls.view['params']}
        cls.scad = (cls.dir / 'hinged_box.scad').read_text()

    @classmethod
    def tearDownClass(cls):
        cls.ctx.close()
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.c.close()
        cls.tmp.cleanup()

    def setUp(self):
        self.errors = []
        end = time.time() + 15
        while self.c.rebuild_thread and self.c.rebuild_thread.is_alive():   # the last test's Save
            assert time.time() < end, 'the rebuild never ended'
            time.sleep(0.05)
        (self.dir / 'hinged_box.scad').write_text(self.scad)
        with self.c.cv:
            self.c.rebuild = None
        self.c.stop_render()
        self.idle()
        self.c.set_values(self.base)
        self.idle()
        shutil.rmtree(self.dir / 'notes', ignore_errors=True)
        self.page = pg = self.ctx.new_page()
        pg.on('pageerror', lambda e: self.errors.append(str(e)))
        pg.add_init_script("if (!sessionStorage.t) { localStorage.clear(); sessionStorage.t = 1; }")
        pg.goto(self.url)
        pg.wait_for_function(LOADED, timeout=30000)
        pg.evaluate(HELPERS)
        self.chip_is('Saved design')

    def tearDown(self):
        self.page.close()
        self.assertEqual(self.errors, [], 'errors in the page')

    def idle(self, limit=60):
        end = time.time() + limit
        while not (self.c.state == 'idle' and self.c.handled == self.c.asked):
            assert time.time() < end, 'the render never ended'
            time.sleep(0.05)

    def ev(self, js, arg=None):
        return self.page.evaluate(js, arg)

    def chip_is(self, text, timeout=15000):
        self.page.wait_for_function('(t) => document.querySelector("#cz-head .chip").textContent.startsWith(t)',
                                    arg=text, timeout=timeout)

    def slide(self, name, v, part='lid', pts=()):
        return self.ev(SLIDE, [name, v, part, list(pts)])

    def where(self, part, pts):
        return self.ev(WHERE, [part, pts])

    def notes(self):
        d = self.dir / 'notes'
        return [json.loads(f.read_text()) for f in sorted(d.glob('*.json'))] if d.is_dir() else []

    def test_the_lid_turns_with_its_slider_at_once(self):
        # The lid turns about its hinge at the back of the box's top (0, 20, 32): the hinge stays, the
        # lid's front edge 10 mm before it goes 10 mm up at 90 degrees; the knob on the lid goes with it.
        asked = self.c.asked
        self.assertNear(self.slide('lid_angle', 90, 'lid', [[0, 20, 32], [0, 10, 32]]), [[0, 20, 32], [0, 20, 42]])
        self.assertNear(self.where('knob', [[0, -10, 32]]), [[0, 20, 62]])
        self.assertNear(self.where('box', [[0, 10, 32]]), [[0, 10, 32]], msg='the box moved')
        # The drawer slides out toward the front (-y), the left door turns out about its own hinge.
        self.assertNear(self.slide('drawer_slide', 20, 'drawer', [[0, 0, 0]]), [[0, -20, 0]])
        self.assertNear(self.where('handle', [[0, 0, 0]]), [[0, -20, 0]])
        self.assertNear(self.slide('flap_angle', 90, 'door_l', [[-20.5, -25.75, 0], [-10.5, -25.75, 0]]),
                        [[-20.5, -25.75, 0], [-20.5, -35.75, 0]])
        want = {'lid_angle': 90, 'drawer_slide': 20, 'flap_angle': 90}
        end = time.time() + 5
        while {k: self.c.current(self.base)[k] for k in want} != want:      # the values reached the server
            self.assertLess(time.time(), end, 'the values never reached the server')
            time.sleep(0.05)
        polls(self.page)
        self.assertEqual(self.c.asked, asked, 'a driver built a preview')

    def test_the_knob_on_the_open_lid(self):
        # The knob turns on the lid: both off zero, its pose is the lid's then the knob's, as the kit's.
        self.slide('lid_angle', 80)
        pts = [[0, -10, 32], [3, -10, 35], [-2, -7, 40]]
        self.assertNear(self.slide('knob_angle', 60, 'knob', pts),
                        kit_pose(self.view, 'knob', {'lid_angle': 80, 'knob_angle': 60}, pts), 1e-6)

    def test_a_driver_builds_nothing_while_the_agent_builds(self):
        running = self.dir / 'out' / 'running'
        running.write_text('%d\n' % os.getpid())
        self.addCleanup(running.unlink)
        asked = self.c.asked
        for v in (30, 60, 75):
            self.slide('lid_angle', v)
            time.sleep(0.3)
        end = time.time() + 5
        while self.c.current(self.base)['lid_angle'] != 75:      # the values still go to the server
            self.assertLess(time.time(), end, 'the value never reached the server')
            time.sleep(0.05)
        polls(self.page)
        self.assertEqual((self.c.asked, self.c.state), (asked, 'idle'), 'a driver built a preview')
        s = self.c.status()
        self.assertFalse(s['stale'])
        self.assertEqual(s['poses'], ['drawer_slide', 'flap_angle', 'knob_angle', 'lid_angle'])
        self.assertFalse(self.page.is_visible('#cz-status') and 'agent' in self.page.inner_text('#cz-status'),
                         'the panel waits for the agent')
        self.assertFalse(self.ev('() => document.querySelector("#cz-head .chip").textContent.startsWith("Not updated")'))
        # A size renders the snapshot at once, the agent's round or not (D6).
        self.page.fill('#czp-depth', '50')
        self.page.press('#czp-depth', 'Enter')
        end = time.time() + 5
        while True:                               # asked goes up before the worker could wait: look till it's done
            s = self.c.status()
            self.assertNotEqual(s['state'], 'busy', 'the size waited for the agent')
            if self.c.asked > asked and self.c.handled == self.c.asked and s['state'] == 'idle':
                break
            self.assertLess(time.time(), end, 'the size never built a preview')
            time.sleep(0.05)
        self.assertTrue(s['last']['ok'], s['last'])

    def test_the_driver_value_stays_and_is_saved(self):
        pg = self.page
        self.slide('lid_angle', 60)
        lid = lambda: self.where('lid', [[0, 10, 32]])[0]
        posed = lid()
        self.assertNotEqual(posed, [0, 10, 32])
        polls(pg, 3)                             # looks at the server after the value went out
        self.assertEqual(pg.input_value('#czp-lid_angle'), '60')
        self.assertNear([lid()], [posed], msg='a look at the server moved the lid')
        self.assertEqual(self.notes(), [], 'a value only tried was noted for the agent')
        # A reload: the server's values, posed.
        pg.reload()
        pg.wait_for_function(LOADED, timeout=30000)
        pg.evaluate(HELPERS)
        pg.wait_for_function('() => document.getElementById("czp-lid_angle").value === "60"')
        self.assertNear([lid()], [posed])
        # Save writes it into the design file, and nothing renders.
        asked = self.c.asked
        pg.click('#cz-head .exit button:text-is("Save")')
        pg.wait_for_selector('.cz-save-row')
        self.assertEqual(self.ev('() => [...document.querySelectorAll(".cz-save-row .cz-save-vals")].map((e) => e.textContent)'),
                         ['0 → 60 °'])
        pg.click('.cz-save-foot .primary')
        pg.wait_for_selector('#cz-save', state='hidden')
        self.assertIn('lid_angle = 60;', (self.dir / 'hinged_box.scad').read_text())
        self.assertEqual(self.c.asked, asked, 'the Save rendered')

    def test_a_comment_notes_the_pose(self):
        pg = self.page
        self.slide('drawer_slide', 12, 'drawer')
        end = time.time() + 5
        while self.c.current(self.base)['drawer_slide'] != 12:
            self.assertLess(time.time(), end, 'the value never reached the server')
            time.sleep(0.05)
        pg.click('#t-comment')
        pg.wait_for_selector('#annotate', state='visible')
        pg.click('#annotate button.tool[data-tool=arrow]')
        box = pg.locator('.astage').bounding_box()
        x, y = box['x'] + box['width'] / 2, box['y'] + box['height'] / 2
        pg.mouse.move(x, y)
        pg.mouse.down()
        pg.mouse.move(x + 50, y + 30, steps=4)
        pg.mouse.up()
        pg.click('#annotate button.primary')
        pg.wait_for_selector('#annotate', state='hidden')
        end = time.time() + 10
        while not [n for n in self.notes() if 'customizer_values' in n]:
            self.assertLess(time.time(), end, 'no picture note with the values')
            time.sleep(0.1)
        note = [n for n in self.notes() if 'customizer_values' in n][-1]
        self.assertEqual(note['customizer_values'], {**self.c.design()['baseline'], 'drawer_slide': 12})

    def test_a_preview_keeps_the_pose_and_moves_the_pivot(self):
        pg = self.page
        self.slide('lid_angle', 90)
        pg.fill('#czp-depth', '50')
        pg.press('#czp-depth', 'Enter')
        self.chip_is('Preview', 60000)
        self.idle()
        # The preview built the lid shut (the drivers stay out of it) ...
        pg.wait_for_function('''() => { const l = T.leaf('lid'); if (!l?.obj || l.loading) return false;
          const g = l.obj.children.find((o) => o.userData.solid)?.geometry; if (!g) return false;
          g.computeBoundingBox(); return Math.abs(g.boundingBox.max.y - g.boundingBox.min.y - 50) < 3; }''', timeout=15000)
        self.assertLess(self.ev('''() => { const g = T.leaf('lid').obj.children.find((o) => o.userData.solid).geometry;
          return g.boundingBox.max.z - g.boundingBox.min.z; }'''), 15)
        # ... and the page turns it at 90 about the hinge now at the back of the deeper box (y = 25).
        self.assertEqual(pg.input_value('#czp-lid_angle'), '90')
        self.assertNear(self.where('lid', [[0, 25, 32], [0, 15, 32]]), [[0, 25, 32], [0, 25, 42]])
        self.assertEqual(json.loads(urllib.request.urlopen(self.url + 'scene.json').read())['joints'][0]['pivot'],
                         [0, 25, 32])
        # With a preview on screen, a driver moved after it is what the server says is shown, and the
        # preview is not out of date for it.
        self.slide('lid_angle', 30)
        end = time.time() + 5
        while self.c.status()['shown'].get('lid_angle') != 30:
            self.assertLess(time.time(), end, 'the server never took the driver as shown')
            time.sleep(0.05)
        self.assertFalse(self.c.status()['stale'])

    def test_measure_picks_go_when_the_part_moves(self):
        pg = self.page
        pg.click('#t-measure')
        picks = lambda: self.ev('() => viewer.measure.state().picks.length')
        frames = lambda: self.ev('() => new Promise((ok) => requestAnimationFrame(() => requestAnimationFrame(ok)))')
        # A face of the box's right side, then a pose of the drawer: the box didn't move, the pick stays.
        spot = self.ev('(p) => T.screen(p)', [30, 10, 15])
        self.assertEqual(self.ev('([x, y]) => T.hitAt(x, y)?.path', spot), 'box')
        pg.mouse.click(*spot)
        self.assertEqual(picks(), 1)
        self.slide('drawer_slide', 10, 'drawer')
        frames()
        self.assertEqual(picks(), 1, 'a pose of another part dropped the pick')
        # The lid's top, then a pose of the lid: the picks go, and the panel says why.
        spot = self.ev('(p) => T.screen(p)', [0, 15, 32])
        self.assertEqual(self.ev('([x, y]) => T.hitAt(x, y)?.path', spot), 'lid')
        pg.mouse.click(*spot)
        self.assertEqual(picks(), 2)
        self.slide('lid_angle', 20)
        frames()
        self.assertEqual(picks(), 0)
        self.assertEqual(self.ev('() => viewer.measure.note'), 'The part changed. Pick again.')

    def test_the_not_together_line(self):
        pg = self.page
        line = lambda: pg.inner_text('#cz-apart') if pg.is_visible('#cz-apart') else ''
        self.assertEqual(line(), '')
        self.slide('drawer_slide', 10, 'drawer')          # the drawer out, the doors shut
        self.assertEqual(line(), 'Drawer slide and Flap angle never sit like this together on the object.')
        self.slide('flap_angle', 85, 'door_l')            # the doors open: fine
        self.assertEqual(line(), '')
        self.slide('flap_angle', 80, 'door_l')            # the box's ends count
        self.assertNotEqual(line(), '')
        self.slide('drawer_slide', 0, 'drawer')
        self.assertEqual(line(), '')


# A part being dragged: where the grabbed point is on the page now, and where it goes with the
# grabbed part at each of some poses (4x4 matrices, row by row): its group's matrix, its place, then
# the pose, the page's camera only.
GRABBED = '''() => { const g = viewer.move.grab; if (!g) return null; g.leaf.obj.updateMatrixWorld(true);
  return T.screen(g.local.clone().applyMatrix4(g.leaf.obj.matrixWorld).toArray()); }'''
PATH = '''(poses) => { const g = viewer.move.grab, o = g.leaf.obj;
  const outer = o.parent.matrixWorld.clone().multiply(g.leaf.place ?? new T.M());
  return poses.map((m) => T.screen(g.local.clone().applyMatrix4(outer.clone().multiply(new T.M().set(...m.flat()))).toArray())); }'''
# Where the tip is, and how many lines it takes.
TIP = '''() => { const t = document.getElementById('tip'), r = t.getBoundingClientRect();
  return { hidden: t.hidden, text: t.textContent, left: r.left, right: r.right, top: r.top, bottom: r.bottom,
    lines: Math.round(r.height / parseFloat(getComputedStyle(t).lineHeight)), w: innerWidth, h: innerHeight }; }'''
# The parts lit up, by name.
GLOW = '''() => [...viewer.parts.leaves.values()].filter((l) => l.obj.children[0].material.emissive.getHex() > 0)
  .map((l) => l.name).sort()'''


class GroupedParts(Near, unittest.TestCase):
    """The kit's hinged box with its parts in the design's groups: the parts list shows them under
    each group's name, and each part still moves on its own joint and keeps its fit."""
    GROUPS = 'groups = [["top", ["lid", "knob"]], ["front", ["drawer", "handle", "door_l", "door_r"]]];'

    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.dir = build('hinged_box.scad', ['live'], lambda t: t.replace('\nparts = ', '\n%s\nparts = ' % cls.GROUPS, 1))
        cls.srv, cls.url = serve_project(cls.dir)
        cls.c = cls.srv.RequestHandlerClass.customizer
        cls.ctx = tv.new_context(viewport=WIDTHS['wide'])

    @classmethod
    def tearDownClass(cls):
        cls.ctx.close()
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.c.close()
        cls.tmp.cleanup()

    def test_each_part_in_a_group_moves_and_the_group_hides_as_one(self):
        errors = []
        pg = self.ctx.new_page()
        self.addCleanup(pg.close)
        pg.on('pageerror', lambda e: errors.append(str(e)))
        pg.goto(self.url)
        pg.wait_for_function(LOADED, timeout=30000)
        pg.evaluate(HELPERS)
        view = json.loads((self.dir / 'view.json').read_text())
        self.assertEqual([p['name'] for p in view['parts']], ['box', 'top', 'stay', 'front'])
        names = [r['name'] for r in pg.evaluate('() => T.rows()')]
        self.assertIn('Top (2)', names)
        self.assertIn('Front (4)', names)
        self.assertEqual(pg.evaluate('() => T.leaf("drawer").path'), 'front / drawer')
        # The mouse moves one by its own joint, and what moves with it lights up.
        x, y = pg.evaluate('(p) => T.screen(p)', [15, 5, 32])
        self.assertEqual(pg.evaluate('([x, y]) => T.hitAt(x, y)?.path', [x, y]), 'top / lid')
        was = float(pg.input_value('#czp-lid_angle'))
        pg.mouse.move(x, y)
        self.assertEqual(pg.evaluate(GLOW), ['knob', 'lid', 'stay'])
        pg.mouse.down()
        pg.mouse.move(x, y - 60, steps=8)
        pg.mouse.up()
        self.assertGreater(float(pg.input_value('#czp-lid_angle')), was + 5)
        # Each part poses by its own joint, as it would at the top of the list.
        self.assertNear(pg.evaluate(SLIDE, ['drawer_slide', 20, 'drawer', [[0, 0, 0]]]), [[0, -20, 0]])
        self.assertNear(pg.evaluate(WHERE, ['handle', [[0, 0, 0]]]), [[0, -20, 0]])
        self.assertNear(pg.evaluate(WHERE, ['door_l', [[0, 0, 0]]]), [[0, 0, 0]], msg='the door moved with the drawer')
        self.assertNear(pg.evaluate(SLIDE, ['lid_angle', 90, 'lid', [[0, 20, 32], [0, 10, 32]]]), [[0, 20, 32], [0, 20, 42]])
        self.assertNear(pg.evaluate(WHERE, ['knob', [[0, -10, 32]]]), [[0, 20, 62]])
        # The fit shows on the lid's own row, inside its group, and not on the group's.
        notes = pg.evaluate('''() => Object.fromEntries([...document.querySelectorAll('#parts .row')].map((r) =>
          [r.dataset.path, [...r.querySelectorAll('.note')].map((n) => n.textContent)]))''')
        self.assertEqual((notes['top / lid'], notes['box'], notes['top']), (['fits Box'], ['fits Lid'], []))
        # The group's eye turns every part in it see-through, then hidden, and only those.
        front = {'front / drawer', 'front / handle', 'front / door_l', 'front / door_r'}
        for want in ('ghost', 'hidden'):
            pg.click('#parts .row[data-path="front"] .eye')
            states = pg.evaluate('() => Object.fromEntries([...viewer.parts.leaves].map(([p, l]) => [p, l.state]))')
            self.assertEqual({p for p, s in states.items() if s == want}, front, want)
            self.assertEqual({s for p, s in states.items() if p not in front}, {'shown'}, want)
        self.assertEqual(errors, [], 'errors in the page')


class MoveParts(Near, unittest.TestCase):
    """Dragging a part that moves turns or slides it, its grip driver following
    the mouse. The kit's hinged box, built with scad_run.py live, its handle moved with at and turn
    to beside the box, where it slides to the right."""

    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.dir = build('hinged_box.scad', ['live'])
        view = json.loads((cls.dir / 'view.json').read_text())
        for p in view['parts']:
            if p['name'] == 'handle':
                p.update({'at': [20, 0, 0], 'turn': [0, 0, 90]})
        (cls.dir / 'view.json').write_text(json.dumps(view))
        cls.srv, cls.url = serve_project(cls.dir)
        cls.c = cls.srv.RequestHandlerClass.customizer
        cls.ctx = tv.new_context(viewport=WIDTHS['wide'])
        cls.base = {**view['params']}
        cls.table = view

    @classmethod
    def tearDownClass(cls):
        cls.ctx.close()
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.c.close()
        cls.tmp.cleanup()

    def setUp(self):
        self.errors = []
        self.c.stop_render()
        self.idle()
        self.c.set_values(self.base)
        self.idle()
        self.page = pg = self.ctx.new_page()
        pg.on('pageerror', lambda e: self.errors.append(str(e)))
        pg.add_init_script("if (!sessionStorage.t) { localStorage.clear(); sessionStorage.t = 1; }")
        pg.goto(self.url)
        pg.wait_for_function(LOADED, timeout=30000)
        pg.evaluate(HELPERS)
        pg.wait_for_function('() => document.querySelector("#cz-head .chip").textContent.startsWith("Saved design")',
                             timeout=15000)

    def tearDown(self):
        self.page.close()
        self.assertEqual(self.errors, [], 'errors in the page')

    def idle(self, limit=60):
        end = time.time() + limit
        while not (self.c.state == 'idle' and self.c.handled == self.c.asked):
            assert time.time() < end, 'the render never ended'
            time.sleep(0.05)

    def ev(self, js, arg=None):
        return self.page.evaluate(js, arg)

    def value(self, driver):
        return float(self.page.input_value('#czp-' + driver))

    def values(self):
        return {k: self.value(k) for k in ('lid_angle', 'knob_angle', 'drawer_slide', 'flap_angle')}

    def where(self, part, pts):
        return self.ev(WHERE, [part, pts])

    def press(self, part, p, alt=False, key='Alt'):
        """Presses the mouse on a point of a part (in the model's coordinates, as it sits now)."""
        x, y = self.ev('(p) => T.screen(p)', p)
        self.assertEqual(self.ev('([x, y]) => T.hitAt(x, y)?.path', [x, y]), part)
        self.page.mouse.move(x, y)
        if alt:
            self.page.keyboard.down(key)
        self.page.mouse.down()
        return x, y

    def path(self, driver, vals):
        """Where the grabbed point should be on the page with the grip driver at each value, the others as
        the page has them: posed by the kit's scad_parts.part_pose(), not the page's own pose."""
        now = self.ev('() => viewer.parts.values')
        part = self.ev('() => viewer.move.grab.leaf.part')
        return self.ev(PATH, [scad_parts.part_pose(self.table, part, {**now, driver: v}) or scad_parts.IDENTITY
                              for v in vals])

    def follow(self, driver, vals):
        """Moves the mouse through where the grabbed point goes at each value: the point stays within
        3 px of the mouse all the way, and the driver's box shows each value."""
        self.assertIsNotNone(self.ev(GRABBED), 'the press grabbed nothing')
        for v, (x, y) in zip(vals, self.path(driver, vals)):
            self.page.mouse.move(x, y, steps=6)
            gx, gy = self.ev(GRABBED)
            self.assertLess(math.hypot(gx - x, gy - y), 3, f'{driver} {v}: the point left the mouse')
            self.assertAlmostEqual(self.value(driver), v, delta=1.01)
        return x, y

    def test_no_tool_to_turn_on(self):
        # A part that moves can always be dragged: no button, no key.
        pg = self.page
        self.assertEqual(pg.eval_on_selector_all('#tools button', 'bs => bs.filter((b) => !b.hidden).map((b) => b.textContent)'),
                         ['Comment', 'Measure', 'Customize', 'Section'])
        pg.keyboard.press('m')
        self.press('lid', [15, 5, 32])
        self.assertIsNotNone(self.ev(GRABBED))
        pg.mouse.up()
        # And again after a comment.
        pg.click('#t-comment')
        pg.wait_for_selector('#annotate', state='visible')
        pg.click('#annotate button.plain:text-is("Discard")')
        pg.wait_for_selector('#annotate', state='hidden')
        self.press('lid', [15, 5, 32])
        self.follow('lid_angle', [20, 40])
        pg.mouse.up()
        self.assertAlmostEqual(self.value('lid_angle'), 40, delta=1.01)

    def test_a_click_moves_nothing(self):
        # A click with a shaky hand, under 4 px, leaves the part and the view as they are; a double-click
        # fits the part in the view.
        pg = self.page
        q = self.ev('() => T.state().q')
        x, y = self.press('lid', [15, 5, 32])
        for dx, dy in ((1, 1), (3, 2), (-2, -3)):
            pg.mouse.move(x + dx, y + dy)
        pg.mouse.up()
        self.assertEqual(self.values(), {'lid_angle': 0, 'knob_angle': 0, 'drawer_slide': 0, 'flap_angle': 0})
        self.assertEqual(self.ev('() => T.state().q'), q)
        x, y = self.press('lid', [15, 5, 32])
        pg.mouse.move(x, y - 5)
        self.assertEqual(self.ev('() => viewer.view.canvas.style.cursor'), 'grabbing', '5 px is a drag')
        pg.keyboard.press('Escape')
        pg.mouse.up()
        half = self.ev('() => viewer.view.half')
        pg.mouse.dblclick(x, y)
        pg.wait_for_function('() => !viewer.view.look')
        self.assertNotEqual(self.ev('() => viewer.view.half'), half)
        self.assertEqual(self.value('lid_angle'), 0)

    def test_the_hover_and_the_glow(self):
        """The mouse over a part that moves shows a hand and the slider's value, and every part that
        would move with it lights up, while it is dragged too."""
        pg = self.page
        cursor = '() => viewer.view.canvas.style.cursor'
        for p, text, want, lit in (([15, 5, 32], 'Lid · Lid angle: 0\u00a0°', 'grab', ['knob', 'lid', 'stay']),
                                   ([5, -26.5, 8], 'Right door · Flap angle: 0\u00a0°', 'grab', ['door_l', 'door_r']),
                                   ([30, 10, 20], 'Box', '', [])):
            x, y = self.ev('(p) => T.screen(p)', p)
            pg.mouse.move(x, y)
            pg.wait_for_function('(t) => !document.getElementById("tip").hidden && document.getElementById("tip").textContent === t', arg=text)
            self.assertEqual(self.ev(cursor), want, text)
            self.assertEqual(self.ev(GLOW), lit, text)
        self.assertIsNone(self.ev('() => viewer.parts.hotSet'))
        for part, p, lit in (('lid', [15, 5, 32], ['knob', 'lid', 'stay']), ('door_r', [5, -26.5, 8], ['door_l', 'door_r'])):
            x, y = self.press(part, p)
            pg.mouse.move(x, y - 12, steps=3)
            self.ev('() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))')
            self.assertEqual(self.ev(GLOW), lit)
            self.assertEqual(self.ev(cursor), 'grabbing')
            pg.keyboard.press('Escape')
            pg.mouse.up()
            self.assertEqual(self.ev(GLOW), lit, 'still under the mouse')
            self.assertEqual(self.ev(cursor), 'grab')
        # Turning the view from there, a menu's click aside, puts the light and the hand away; so does leaving the view.
        pg.keyboard.down('Alt')
        pg.mouse.down()
        pg.mouse.move(x + 20, y + 10, steps=3)
        self.assertEqual((self.ev(GLOW), self.ev(cursor)), ([], ''))
        pg.mouse.up()
        pg.keyboard.up('Alt')
        self.ev('() => viewer.view.fit(false)')
        x, y = self.ev('(p) => T.screen(p)', [15, 5, 32])
        dark = '() => viewer.view.canvas.style.cursor === "" && !(%s)().length' % GLOW
        lit = '() => viewer.view.canvas.style.cursor === "grab"'
        pg.mouse.move(x, y)
        pg.wait_for_function(lit)
        self.assertEqual(self.ev(GLOW), ['knob', 'lid', 'stay'])
        pg.hover('#t-measure')
        pg.wait_for_function(dark)
        pg.mouse.move(x, y)
        pg.wait_for_function(lit)
        pg.click('#t-measure')
        self.assertEqual((self.ev(GLOW), self.ev(cursor)), ([], ''))
        pg.click('#t-measure')
        # A menu: nothing under it moves until it's closed.
        pg.mouse.move(x, y)
        pg.wait_for_function('() => viewer.view.canvas.style.cursor === "grab"')
        pg.mouse.click(x, y, button='right')
        pg.wait_for_selector('[role=menuitem]')
        self.assertEqual((self.ev(GLOW), self.ev(cursor)), ([], ''))
        pg.mouse.move(x - 1, y)
        self.ev('() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))')
        self.assertEqual((self.ev(GLOW), self.ev(cursor)), ([], ''))
        pg.keyboard.press('Escape')

    def test_dragging_the_lid(self):
        pg = self.page
        asked = self.c.asked
        self.press('lid', [15, 5, 32])
        self.follow('lid_angle', [10, 30, 50, 70, 90])
        self.assertRegex(pg.inner_text('#tip'), r'^Lid angle: (89|90|91)\u00a0°$')
        # The ends: the lid stops there, and so do the slider and its box.
        p100, p110, p0, p10 = self.path('lid_angle', [100, 110, 0, 10])
        pg.mouse.move(p110[0] + 4 * (p110[0] - p100[0]), p110[1] + 4 * (p110[1] - p100[1]), steps=8)
        self.assertEqual(pg.input_value('#czp-lid_angle'), '110')
        self.assertEqual(self.ev('() => document.querySelector("#czp-lid_angle").closest(".cz-row").querySelector("input[type=range]").value'), '110')
        pg.mouse.move(p0[0] + 4 * (p0[0] - p10[0]), p0[1] + 4 * (p0[1] - p10[1]), steps=12)
        self.assertEqual(pg.input_value('#czp-lid_angle'), '0')
        self.follow('lid_angle', [20, 40, 60])
        pg.mouse.up()
        self.assertIsNone(self.ev('() => viewer.move.grab'))
        # It rests on the value shown, and the stay arm follows it (100 degrees at 110).
        a = self.value('lid_angle')
        self.assertAlmostEqual(a, 60, delta=1.01)
        t = math.radians(a)
        self.assertNear(self.where('lid', [[0, 20, 32]]), [[0, 20, 32]])
        got = self.where('stay', [[31.5, 0, 24]])[0]
        b = math.radians(a * 100 / 110)
        for g, w in zip(got, [31.5, 14 - 14 * math.cos(b), 24 + 14 * math.sin(b)]):
            self.assertAlmostEqual(g, w, delta=0.01)
        got = self.where('lid', [[0, 10, 32]])[0]
        for g, w in zip(got, [0, 20 - 10 * math.cos(t), 32 + 10 * math.sin(t)]):
            self.assertAlmostEqual(g, w, delta=0.01)
        # The value goes to the server as a slider's does, and builds nothing.
        end = time.time() + 5
        while self.c.current(self.base)['lid_angle'] != a:
            self.assertLess(time.time(), end, 'the value never reached the server')
            time.sleep(0.05)
        polls(pg)
        self.assertEqual(self.c.asked, asked, 'the drag built a preview')

    def test_dragging_the_stay_arm_moves_the_lid(self):
        self.press('stay', [32.5, 0, 24])
        self.follow('lid_angle', [15, 40, 70])
        self.page.mouse.up()
        self.assertAlmostEqual(self.value('lid_angle'), 70, delta=1.01)
        self.assertEqual(self.value('knob_angle'), 0)

    def test_dragging_the_knob_opens_the_lid(self):
        self.press('knob', [3, -10, 35])
        self.follow('lid_angle', [10, 35, 60])
        self.page.mouse.up()
        v = self.values()
        self.assertAlmostEqual(v.pop('lid_angle'), 60, delta=1.01)
        self.assertEqual(v, {'knob_angle': 0, 'drawer_slide': 0, 'flap_angle': 0})

    def test_dragging_the_drawer(self):
        pg = self.page
        self.ev(SLIDE, ['flap_angle', 90, 'door_l', []])        # the doors open, out of the way
        x0, y0 = self.press('drawer', [-12, -20, 6])
        x, y = self.follow('drawer_slide', [5, 15, 25])
        # Along its rail by the mouse's travel: the mouse off to the side of the rail moves it no further.
        dx, dy = x - x0, y - y0
        n = math.hypot(dx, dy)
        pg.mouse.move(x - 40 * dy / n, y + 40 * dx / n, steps=6)
        self.assertAlmostEqual(self.value('drawer_slide'), 25, delta=1.01)
        pg.mouse.up()
        d = self.value('drawer_slide')
        self.assertNear(self.where('drawer', [[0, 0, 0]]), [[0, -d, 0]])

    def test_dragging_either_door_moves_both(self):
        pg = self.page
        self.press('door_r', [5, -26.5, 8])
        self.follow('flap_angle', [20, 45, 70])
        pg.mouse.up()
        a = self.value('flap_angle')
        self.assertAlmostEqual(a, 70, delta=1.01)
        # The left door turned the other way about its own hinge, as far.
        t = math.radians(a)
        got = self.where('door_l', [[-10.5, -25.75, 0]])[0]
        for g, w in zip(got, [-20.5 + 10 * math.cos(t), -25.75 - 10 * math.sin(t), 0]):
            self.assertAlmostEqual(g, w, delta=0.01)
        # The left door works too, and so does closing them.
        x, y = self.ev('(p) => T.screen(p)', [-20.5 + 14 * math.cos(t), -25.75 - 14 * math.sin(t), 8])
        pg.mouse.move(x, y)
        self.assertEqual(self.ev('([x, y]) => T.hitAt(x, y)?.path', [x, y]), 'door_l')
        pg.mouse.down()
        self.follow('flap_angle', [50, 20])
        pg.mouse.up()
        self.assertAlmostEqual(self.value('flap_angle'), 20, delta=1.01)

    def test_a_part_moved_with_at_and_turn(self):
        # The handle sits beside the box (at, turn), so the drawer's slide moves it to the right.
        self.press('handle', [42, 0, 9.5])
        self.follow('drawer_slide', [5, 15, 30])
        self.page.mouse.up()
        d = self.value('drawer_slide')
        self.assertAlmostEqual(d, 30, delta=1.01)
        self.assertNear(self.where('handle', [[0, -22, 8.5]]), [[42 + d, 0, 8.5]])
        self.assertNear(self.where('drawer', [[0, 0, 0]]), [[0, -d, 0]])

    def test_what_turns_the_view_over_a_part_that_moves(self):
        # An Option-drag does, and any drag while measuring, so what is picked stays picked.
        pg = self.page
        for alt, measuring in ((True, False), (False, True), (True, True)):
            if measuring and not self.ev('() => viewer.measure.on'):
                pg.click('#t-measure')
            q = self.ev('() => T.state().q')
            x, y = self.press('lid', [15, 5, 32], alt=alt)
            self.assertIsNone(self.ev('() => viewer.move.grab'))
            if measuring:
                self.assertEqual(self.ev('() => viewer.view.canvas.style.cursor'), '')
            pg.mouse.move(x + 20, y - 15, steps=5)
            pg.mouse.up()
            pg.keyboard.up('Alt')
            self.assertEqual(self.value('lid_angle'), 0)
            self.assertNotEqual(self.ev('() => T.state().q'), q, f'alt={alt}, measuring={measuring}')
        # Measure off, a drag moves the part again.
        pg.click('#t-measure')
        self.press('lid', [15, 5, 32])
        self.follow('lid_angle', [20, 45])
        pg.mouse.up()
        self.assertAlmostEqual(self.value('lid_angle'), 45, delta=1.01)

    def test_shift_moves_the_view_over_a_part_that_moves(self):
        pg = self.page
        x, y = self.press('lid', [15, 5, 32], alt=True, key='Shift')
        s = self.ev('() => T.state()')
        self.assertIsNone(self.ev('() => viewer.move.grab'))
        pg.mouse.move(x + 20, y - 15, steps=5)
        pg.mouse.up()
        pg.keyboard.up('Shift')
        now = self.ev('() => T.state()')
        self.assertEqual((now['q'], self.value('lid_angle')), (s['q'], 0))
        self.assertNotEqual(now['target'], s['target'])

    def test_a_held_key_takes_the_hand_away(self):
        pg = self.page
        x, y = self.ev('(p) => T.screen(p)', [15, 5, 32])
        pg.mouse.move(x, y)
        cursor = '(c) => viewer.view.canvas.style.cursor === c'
        pg.wait_for_function(cursor, arg='grab')
        for key in ('Alt', 'Shift', 'Control', 'Meta'):
            pg.keyboard.down(key)
            pg.wait_for_function(cursor, arg='')
            self.assertEqual(self.ev(GLOW), [], key)
            pg.keyboard.up(key)
            pg.wait_for_function(cursor, arg='grab')
        self.assertEqual(self.ev(GLOW), ['knob', 'lid', 'stay'])

    def test_the_hand_goes_when_the_view_moves_from_under_the_mouse(self):
        pg = self.page
        x, y = self.ev('(p) => T.screen(p)', [15, 5, 32])
        pg.mouse.move(x, y)
        cursor = '(c) => viewer.view.canvas.style.cursor === c'
        pg.wait_for_function(cursor, arg='grab')
        self.ev('() => { viewer.view.target.x += 500; viewer.view.dirty = true; }')
        pg.wait_for_function(cursor, arg='')
        self.assertEqual(self.ev(GLOW), [])
        self.assertTrue(pg.is_hidden('#tip'))

    def test_measure_by_its_key_ends_a_drag(self):
        pg = self.page
        x, y = self.press('lid', [15, 5, 32])
        self.follow('lid_angle', [20, 40])
        a = self.value('lid_angle')
        pg.keyboard.press('d')
        self.assertTrue(self.ev('() => viewer.measure.on'))
        self.assertIsNone(self.ev('() => viewer.move.grab'))
        pg.mouse.move(x + 60, y - 60, steps=5)
        pg.mouse.up()
        self.assertEqual(self.value('lid_angle'), a)

    def test_a_second_finger_moves_nothing(self):
        x, y = self.press('lid', [15, 5, 32])
        self.follow('lid_angle', [20, 40])
        a = self.value('lid_angle')
        for kind in ('pointerdown', 'pointermove', 'pointerup'):
            self.ev('''([kind, x, y]) => viewer.view.canvas.dispatchEvent(new PointerEvent(kind, { pointerId: 77, pointerType: 'touch',
              isPrimary: false, clientX: x, clientY: y, button: kind === 'pointermove' ? -1 : 0, buttons: 1, bubbles: true }))''', [kind, x + 90, y + 90])
            self.assertEqual((self.value('lid_angle'), self.ev('() => !!viewer.move.grab')), (a, True), kind)
        self.follow('lid_angle', [60])
        self.page.mouse.up()
        self.assertAlmostEqual(self.value('lid_angle'), 60, delta=1.01)

    def test_a_drag_goes_on_in_a_new_range(self):
        # The table changed under a drag: the driver's new end holds; a driver gone ends the drag.
        pg = self.page
        self.press('lid', [15, 5, 32])
        self.follow('lid_angle', [20, 40])
        self.ev('() => { const m = viewer.move, g = m.gripOf.bind(m); m.gripOf = (l) => { const r = g(l); return r && { ...r, max: 50 }; }; m.tableChanged(); }')
        self.assertEqual(self.ev('() => viewer.move.grab?.grip.max'), 50)
        self.ev('() => { viewer.move.gripOf = () => null; viewer.move.tableChanged(); }')
        self.assertIsNone(self.ev('() => viewer.move.grab'))
        pg.mouse.up()

    def test_a_fine_step_still_moves_edge_on(self):
        # With a slider step of a hundredth of a degree, 16 px of travel is still about 4 hundredths of the range.
        pg = self.page
        self.ev('() => { const m = viewer.move, g = m.gripOf.bind(m); m.gripOf = (l) => { const r = g(l); return r && { ...r, step: 0.01 }; }; }')
        pg.keyboard.press('Meta+4')
        pg.wait_for_function('() => !viewer.view.look')
        x, y = self.press('lid', [15, 5, 32])
        for i in range(1, 9):
            pg.mouse.move(x, y - 2 * i)
        self.assertAlmostEqual(self.value('lid_angle'), 4.4, delta=1.2)
        pg.mouse.up()

    def test_esc_puts_the_value_back(self):
        pg = self.page
        # The agent's round running, and a size waiting for it: with no snapshot, as a preview of the
        # snapshot never waits (D6).
        running = self.dir / 'out' / 'running'
        running.write_text('%d\n' % os.getpid())
        self.addCleanup(running.unlink)
        shown = self.dir / 'out' / 'shown.json'
        self.addCleanup(shown.write_bytes, shown.read_bytes())
        shown.unlink()
        pg.fill('#czp-depth', '45')
        pg.press('#czp-depth', 'Enter')
        end = time.time() + 5
        while self.c.status()['state'] != 'busy':
            self.assertLess(time.time(), end, 'the size did not wait for the agent')
            time.sleep(0.05)
        pg.wait_for_function('() => viewer.custom.status?.state === "busy"')
        self.press('lid', [15, 5, 32])
        self.follow('lid_angle', [20, 40])
        pg.keyboard.press('Escape')
        self.assertIsNone(self.ev('() => viewer.move.grab'))
        self.assertEqual(pg.input_value('#czp-lid_angle'), '0')
        self.assertNear(self.where('lid', [[0, 10, 32]]), [[0, 10, 32]])
        # The mouse over the part still shows it can be grabbed.
        self.assertEqual(self.ev('() => viewer.view.canvas.style.cursor'), 'grab')
        pg.mouse.move(400, 300, steps=4)           # the rest of the drag moves nothing
        pg.mouse.up()
        self.assertEqual(pg.input_value('#czp-lid_angle'), '0')
        # The round still runs: the Esc was the drag's.
        polls(pg)
        self.assertEqual(self.c.status()['state'], 'busy')
        self.assertEqual(self.ev('() => viewer.custom.status.state'), 'busy')
        self.assertEqual(self.c.current(self.base)['lid_angle'], 0)

    def test_a_right_click_on_a_part_opens_isolate_with_the_customizer_open(self):
        """R22: a part that moves and the Customizer leave the right-click to Isolate; it grabs nothing, not even a
        moving part, and a right-drag on one moves the view, not the part."""
        pg = self.page
        self.assertTrue(pg.is_visible('#cz'))
        menu = '() => [...document.querySelectorAll(".menu button")].map((b) => b.textContent)'
        x, y = self.ev('(p) => T.screen(p)', [0, 10, 32])
        self.assertEqual(self.ev('([x, y]) => T.hitAt(x, y)?.path', [x, y]), 'lid')
        was = self.ev('() => viewer.view.target.toArray()')
        pg.mouse.move(x, y)
        pg.mouse.down(button='right')
        self.assertIsNone(self.ev('() => viewer.move.grab'), 'a right-press grabs nothing')
        pg.mouse.move(x, y - 40, steps=5)
        self.assertIsNone(self.ev('() => viewer.move.grab'))
        pg.mouse.up(button='right')
        self.assertEqual(self.ev(menu), [], 'a right-drag opens no menu')
        self.assertNotEqual(self.ev('() => viewer.view.target.toArray()'), was)
        x, y = self.ev('(p) => T.screen(p)', [0, 10, 32])
        self.assertEqual(self.ev('([x, y]) => T.hitAt(x, y)?.path', [x, y]), 'lid')
        pg.mouse.click(x, y, button='right')
        self.assertEqual(self.ev(menu), ['Isolate', 'Hide', 'See Through'])
        pg.get_by_role('menuitem', name='Isolate', exact=True).click()
        self.assertEqual(self.ev('() => viewer.parts.isolation.targets'), ['lid'])
        self.assertEqual(self.values(), {'lid_angle': 0, 'knob_angle': 0, 'drawer_slide': 0, 'flap_angle': 0})

    def test_a_drag_elsewhere_turns_the_view(self):
        pg = self.page
        for part, p in (('box', [30, 10, 20]), (None, None)):
            q = self.ev('() => T.state().q')
            if part:
                x, y = self.press(part, p)
            else:
                x, y = self.ev('() => { const r = viewer.view.canvas.getBoundingClientRect(); return [r.left + 40, r.top + r.height / 2]; }')
                self.assertTrue(self.ev('([x, y]) => document.elementFromPoint(x, y) === viewer.view.canvas', [x, y]))
                self.assertIsNone(self.ev('([x, y]) => T.hitAt(x, y)', [x, y]))
                pg.mouse.move(x, y)
                pg.mouse.down()
            self.assertIsNone(self.ev('() => viewer.move.grab'))
            pg.mouse.move(x + 40, y + 20, steps=5)
            pg.mouse.up()
            self.assertNotEqual(self.ev('() => T.state().q'), q, part)
        self.assertEqual(self.values(), {'lid_angle': 0, 'knob_angle': 0, 'drawer_slide': 0, 'flap_angle': 0})

    def test_the_lid_seen_edge_on(self):
        # From the top, the shut lid's points go straight at the eye as it opens: the drag goes by the
        # mouse's travel, up opening it.
        pg = self.page
        pg.keyboard.press('Meta+4')
        pg.wait_for_function('() => !viewer.view.look')
        x, y = self.press('lid', [15, 5, 32])
        for i in range(1, 9):
            pg.mouse.move(x, y - 2 * i)
        # One step per 4 px of travel: 16 px up is 4 steps of 1 degree, give or take one.
        self.assertAlmostEqual(self.value('lid_angle'), 4, delta=1)
        for i in range(7, -1, -1):
            pg.mouse.move(x, y - 2 * i)
        self.assertEqual(self.value('lid_angle'), 0)
        pg.mouse.up()
        self.assertEqual(self.value('lid_angle'), 0)

    def test_the_point_stays_under_the_mouse_between_steps(self):
        # Halfway between two steps the part follows the mouse there, not to the nearest step: the
        # slider and its box show the step, the drag its exact value.
        self.press('lid', [15, -5, 32])
        for v, (x, y) in zip([10.5, 30.5, 50.5], self.path('lid_angle', [10.5, 30.5, 50.5])):
            self.page.mouse.move(x, y, steps=6)
            gx, gy = self.ev(GRABBED)
            self.assertLess(math.hypot(gx - x, gy - y), 1, f'lid_angle {v}: the point left the mouse')
            self.assertAlmostEqual(self.ev('() => viewer.move.grab.value'), v, delta=0.25)
        self.page.mouse.up()
        self.assertIn(self.value('lid_angle'), (50, 51))

    def test_a_lost_pointer_keeps_the_value(self):
        # The browser takes the pointer mid-drag (a touch turned scroll): the drag ends where it is,
        # as a let-go does, and the next moves move nothing.
        pg = self.page
        self.press('lid', [15, 5, 32])
        self.follow('lid_angle', [20, 40])
        a = self.value('lid_angle')
        self.ev('() => viewer.view.canvas.dispatchEvent(new PointerEvent("pointercancel", { pointerId: 1 }))')
        self.assertIsNone(self.ev('() => viewer.move.grab'))
        self.assertTrue(self.ev('() => document.getElementById("tip").hidden'))
        end = time.time() + 5
        while self.c.current(self.base)['lid_angle'] != a:
            self.assertLess(time.time(), end, 'the value never reached the server')
            time.sleep(0.05)
        pg.mouse.move(400, 300, steps=4)
        pg.mouse.up()
        self.assertEqual(self.value('lid_angle'), a)
        self.assertNear(self.where('lid', [[0, 10, 32]]), kit_pose(self.table, 'lid', {'lid_angle': a}, [[0, 10, 32]]))

    def test_esc_puts_back_a_value_between_steps(self):
        # A value typed between the slider's steps comes back as it was, not rounded.
        pg = self.page
        pg.fill('#czp-lid_angle', '12.5')
        pg.press('#czp-lid_angle', 'Enter')
        end = time.time() + 5
        while self.c.current(self.base)['lid_angle'] != 12.5:
            self.assertLess(time.time(), end, 'the value never reached the server')
            time.sleep(0.05)
        self.press('lid', self.where('lid', [[15, 5, 32]])[0])
        self.follow('lid_angle', [30, 50])
        pg.keyboard.press('Escape')
        self.assertIsNone(self.ev('() => viewer.move.grab'))
        pg.mouse.up()
        self.assertEqual(pg.input_value('#czp-lid_angle'), '12.5')
        self.assertNear(self.where('lid', [[0, 10, 32]]), kit_pose(self.table, 'lid', {'lid_angle': 12.5}, [[0, 10, 32]]))
        end = time.time() + 5
        while self.c.current(self.base)['lid_angle'] != 12.5:
            self.assertLess(time.time(), end, 'the server kept the dragged value')
            time.sleep(0.05)

    def test_a_driver_typed_past_its_end_stops_there(self):
        # The lid has no pose past 110: typed 150, it stops at 110 and the row says why. Nothing asks
        # to build outside the limits, and nothing builds.
        pg = self.page
        asked = self.c.asked
        pg.fill('#czp-lid_angle', '150')
        pg.press('#czp-lid_angle', 'Enter')
        self.assertEqual(pg.inner_text('#czp-lid_angle-err'),
                         'Outside its limits: the design wants at most 110, so the parts stop at 110.')
        self.assertEqual(pg.input_value('#czp-lid_angle'), '110')
        self.assertIn('soft', pg.get_attribute('#czp-lid_angle-err', 'class').split())
        end = time.time() + 5
        while self.c.current(self.base)['lid_angle'] != 110:
            self.assertLess(time.time(), end, 'the value never reached the server')
            time.sleep(0.05)
        polls(pg)
        self.assertFalse(pg.is_visible('#cz-outside-title'), 'it asked to build outside the limits')
        self.assertEqual(self.c.asked, asked, 'a driver built a preview')
        self.assertNear(self.where('lid', [[0, 10, 32]]), kit_pose(self.table, 'lid', {'lid_angle': 110}, [[0, 10, 32]]))
        # Leaving the box keeps 110; the slider takes the line away.
        pg.click('#t-measure')
        pg.click('#t-measure')
        self.assertEqual(pg.input_value('#czp-lid_angle'), '110')
        self.ev(SLIDE, ['lid_angle', 50, 'lid', []])
        self.assertFalse(pg.is_visible('#czp-lid_angle-err'))

    def test_the_tips_stay_in_the_window(self):
        # On a narrow window, the hover's tip by a part at the right edge and the drag's tip with the
        # mouse past the edge stay inside it, on one line, the value and its unit together.
        pg = self.page
        for w in (600, 400):
            pg.set_viewport_size({'width': w, 'height': 800})
            pg.wait_for_function('(w) => viewer.view.width <= w', arg=w)
            pg.mouse.move(5, 400)
            # The lid's rightmost point on screen, along the row through its middle, panned to the edge.
            edge = '''(p) => { const [, y] = T.screen(p);
              for (let x = innerWidth - 1; x > 0; x--) if (T.hitAt(x, y)?.path === 'lid') return [x - 2, y]; }'''
            x, y = self.ev(edge, [15, 5, 32])
            self.ev('''(dx) => new Promise((done) => { viewer.view.pan(dx, 0);
              requestAnimationFrame(() => requestAnimationFrame(done)); })''', w - 20 - x)
            x, y = self.ev(edge, [15, 5, 32])
            pg.mouse.move(x, y)
            pg.wait_for_function('() => document.getElementById("tip").textContent.startsWith("Lid ·")')
            t = self.ev(TIP)
            self.assertEqual(t['text'], 'Lid · Lid angle: 0 °')
            self.assertGreater(x + 14 + (t['right'] - t['left']), w - 8, f'{w}: the test needs the lid at the edge')
            self.assertTrue(8 <= t['left'] and t['right'] <= w - 8 and 8 <= t['top'] and t['bottom'] <= t['h'] - 8, f'{w}: {t}')
            self.assertEqual(t['lines'], 1, f'{w}: {t}')
            # The drag, the mouse past the window's right and bottom edges.
            pg.mouse.down()
            self.assertIsNotNone(self.ev(GRABBED))
            for mx, my in ((w + 60, y - 120), (w - 2, 799), (-40, 900)):
                pg.mouse.move(mx, my, steps=4)
                t = self.ev(TIP)
                self.assertRegex(t['text'], r'^Lid angle: \d+ °$')
                self.assertTrue(8 <= t['left'] and t['right'] <= w - 8 and 8 <= t['top'] and t['bottom'] <= t['h'] - 8,
                                f'{w}, mouse at {mx}, {my}: {t}')
                self.assertEqual(t['lines'], 1, f'{w}: {t}')
            pg.keyboard.press('Escape')
            pg.mouse.up()

    def test_the_parts_list_keeps_its_rows_beside_the_sheet(self):
        # A narrow window with the Customizer's sheet open: the tools leave the parts list room for
        # some rows, above them.
        pg = self.page
        for w, h in ((400, 800), (600, 900)):
            pg.set_viewport_size({'width': w, 'height': h})
            if pg.get_attribute('#t-custom', 'aria-pressed') != 'true':
                pg.click('#t-custom')
            pg.wait_for_function('() => !document.getElementById("cz").hidden')
            pg.wait_for_timeout(400)            # the sheet's slide
            r = self.ev('''() => { const box = (id) => document.getElementById(id).getBoundingClientRect();
              const p = box('panel'), rows = [...document.querySelectorAll('#parts .row')].map((e) => e.getBoundingClientRect());
              return { panel: p.bottom, corner: box('corner').top, rows: rows.filter((q) => q.top >= p.top && q.bottom <= p.bottom + 0.5).length }; }''')
            self.assertLessEqual(r['panel'], r['corner'], f'{w}: {r}')
            self.assertGreaterEqual(r['rows'], 2, f'{w}: {r}')

    def test_a_comment_started_mid_drag_puts_the_value_back(self):
        pg = self.page
        self.press('lid', [15, 5, 32])
        self.follow('lid_angle', [20, 40])
        self.ev('() => document.getElementById("t-comment").click()')     # the mouse still down
        pg.wait_for_selector('#annotate', state='visible')
        self.assertIsNone(self.ev('() => viewer.move.grab'))
        self.assertEqual(pg.input_value('#czp-lid_angle'), '0')
        self.assertNear(self.where('lid', [[0, 10, 32]]), [[0, 10, 32]])
        pg.mouse.up()
        end = time.time() + 5
        while self.c.current(self.base)['lid_angle'] != 0:
            self.assertLess(time.time(), end, 'the server kept the dragged value')
            time.sleep(0.05)

    def test_nothing_moves_under_a_comment(self):
        # With a comment open its snapshot covers the view, so the mouse can't reach the parts; and a
        # press that comes to the view anyway, with Option or without, grabs nothing and moves nothing.
        pg = self.page
        pg.click('#t-comment')
        pg.wait_for_selector('#annotate', state='visible')
        x, y = self.ev('(p) => T.screen(p)', [15, 5, 32])
        self.assertEqual(self.ev('([x, y]) => T.hitAt(x, y)?.path', [x, y]), 'lid')
        self.assertFalse(self.ev('([x, y]) => viewer.view.canvas.contains(document.elementFromPoint(x, y))', [x, y]))
        for alt in (False, True):
            self.ev('''([x, y, alt]) => { const c = viewer.view.canvas;
              const at = (type, dx, dy, buttons) => c.dispatchEvent(new PointerEvent(type, { pointerId: 1, pointerType: 'mouse',
                bubbles: true, cancelable: true, clientX: x + dx, clientY: y + dy, button: 0, buttons, altKey: alt }));
              at('pointerdown', 0, 0, 1);
              window.__grabbed = viewer.move.grab;
              for (let i = 1; i <= 5; i++) at('pointermove', 6 * i, -8 * i, 1);
              at('pointerup', 30, -40, 0); }''', [x, y, alt])
            self.assertIsNone(self.ev('() => window.__grabbed'), f'alt={alt}: a press grabbed the lid')
            self.assertEqual(pg.input_value('#czp-lid_angle'), '0', f'alt={alt}')
            self.assertEqual(self.value('lid_angle'), 0)
            self.assertNear(self.where('lid', [[0, 10, 32]]), [[0, 10, 32]])
        self.assertEqual(self.ev('() => viewer.view.canvas.style.cursor'), '')


class PoseMath(Near, unittest.TestCase):
    """The page's pose of a moving part is the kit's (scad_parts.part_pose), on a joint table no test
    design reaches: a follower driven past both ends of its curve, a hinge on a slanted axis with a
    joint on it, and slides along axes that aren't one unit long."""

    TABLE = {
        'drivers': {'a': {'min': 0, 'max': 90, 'step': 1, 'value': 0},
                    'b': {'min': -10, 'max': 50, 'step': 1, 'value': 0},
                    's': {'min': 0, 'max': 30, 'step': 1, 'value': 0}},
        'joints': [
            {'name': 'arm', 'kind': 'revolute', 'parent': '', 'axis': [1, 1, 1], 'pivot': [5, 0, 0], 'by': 'a',
             'driving': True, 'curve': [[0, 0], [90, 90]]},
            {'name': 'tip', 'kind': 'revolute', 'parent': 'arm', 'axis': [0, 1, 0], 'pivot': [10, 0, 5], 'by': 'b',
             'driving': True, 'curve': [[-10, -10], [50, 50]]},
            {'name': 'follow', 'kind': 'revolute', 'parent': '', 'axis': [0, 0, 3], 'pivot': [0, 10, 0], 'by': 'a',
             'driving': False, 'curve': [[20, 0], [40, 30], [60, 40]]},
            {'name': 'rail', 'kind': 'prismatic', 'parent': '', 'axis': [0, 2, 0], 'pivot': [0, 0, 0], 'by': 's',
             'driving': True, 'curve': [[0, 0], [30, 30]]},
            {'name': 'ramp', 'kind': 'prismatic', 'parent': '', 'axis': [1, 2, 2], 'pivot': [0, 0, 0], 'by': 's',
             'driving': False, 'curve': [[0, 0], [30, 15]]}],
        'moving': {'arm': {'joint': 'arm', 'grip': 'a'}, 'tip': {'joint': 'tip', 'grip': 'a'},
                   'follow': {'joint': 'follow', 'grip': 'a'}, 'rail': {'joint': 'rail', 'grip': 's'},
                   'ramp': {'joint': 'ramp', 'grip': 's'}},
        'not_together': []}
    POINTS = [[0, 0, 0], [12, 3, 4], [-6, 15, 9]]

    def test_poses_as_the_kit(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name).resolve()
        (d / 'stl').mkdir()
        parts = []
        for i, name in enumerate(['base', 'arm', 'tip', 'follow', 'rail', 'ramp']):
            (d / 'stl' / f'{name}.stl').write_bytes(stl_box(20 * i, 0, 0, 20 * i + 10, 10, 10))
            parts.append({'name': name, 'stl': f'stl/{name}.stl'})
        (d / 'view.json').write_text(json.dumps({'title': 'Joints', 'parts': parts, **self.TABLE}))
        srv = serve.make_server(d, 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.addCleanup(serve.close_customizer, srv)
        ctx = tv.new_context(viewport=WIDTHS['wide'])
        self.addCleanup(ctx.close)
        pg = ctx.new_page()
        errors = []
        pg.on('pageerror', lambda e: errors.append(str(e)))
        pg.goto('http://127.0.0.1:%d/' % srv.server_address[1])
        pg.wait_for_function(LOADED, timeout=30000)
        pg.evaluate(HELPERS)
        # a past both ends of the follower's curve (below 20, above 60) and between its points; b and s
        # anywhere in their ranges, the arm's joint and the tip's both off zero.
        for vals in ({'a': 0, 'b': 0, 's': 0}, {'a': 10, 'b': 35, 's': 12}, {'a': 33, 'b': -7, 's': 30},
                     {'a': 75, 'b': 50, 's': 4.5}, {'a': 90, 'b': 20, 's': 0}):
            pg.evaluate('(v) => viewer.parts.pose(v)', vals)
            for part in ('base', 'arm', 'tip', 'follow', 'rail', 'ramp'):
                self.assertNear(pg.evaluate(WHERE, [part, self.POINTS]), kit_pose(self.TABLE, part, vals, self.POINTS),
                                1e-6, f'{part} at {vals}')
        self.assertEqual(errors, [], 'errors in the page')


class RebuildDriver(Near, unittest.TestCase):
    """hinged_box_rebuild: its handle widens as the drawer slides out, so the agent's round marks
    drawer_slide rebuild; the page still poses the drawer at once, and the value builds a preview."""

    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.dir = build('hinged_box_rebuild.scad', ['round', '--no-pictures'])
        cls.srv, cls.url = serve_project(cls.dir)
        cls.c = cls.srv.RequestHandlerClass.customizer
        cls.ctx = tv.new_context(viewport=WIDTHS['wide'])

    @classmethod
    def tearDownClass(cls):
        cls.ctx.close()
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.c.close()
        cls.tmp.cleanup()

    def test_a_part_that_changes_shape_moves_on_its_slider_only(self):
        # A drag can't move the drawer: its hover says why, and a drag on it turns the view.
        errors = []
        pg = self.ctx.new_page()
        self.addCleanup(pg.close)
        pg.on('pageerror', lambda e: errors.append(str(e)))
        pg.goto(self.url)
        pg.wait_for_function(LOADED, timeout=30000)
        pg.evaluate(HELPERS)
        pg.evaluate(SLIDE, ['flap_angle', 90, 'door_l', []])          # the doors open, out of the way
        self.addCleanup(self.c.set_values, {'flap_angle': 0})
        x, y = pg.evaluate('(p) => T.screen(p)', [-12, -20, 6])
        self.assertEqual(pg.evaluate('([x, y]) => T.hitAt(x, y)?.path', [x, y]), 'drawer')
        pg.mouse.move(x, y)
        pg.wait_for_function('() => document.getElementById("tip").textContent.startsWith("Drawer ")')
        self.assertEqual(pg.inner_text('#tip'), 'Drawer changes shape with Drawer slide, so it moves on the slider only')
        self.assertEqual((pg.evaluate('() => viewer.view.canvas.style.cursor'), pg.evaluate(GLOW)), ('', []))
        q = pg.evaluate('() => T.state().q')
        pg.mouse.down()
        self.assertIsNone(pg.evaluate('() => viewer.move.grab'))
        pg.mouse.move(x - 40, y + 20, steps=5)
        pg.mouse.up()
        self.assertNotEqual(pg.evaluate('() => T.state().q'), q)
        self.assertEqual(pg.input_value('#czp-drawer_slide'), '0')
        self.assertEqual(errors, [], 'errors in the page')

    def test_the_driver_builds(self):
        self.assertTrue(json.loads((self.dir / 'view.json').read_text())['drivers']['drawer_slide']['rebuild'])
        errors = []
        pg = self.ctx.new_page()
        self.addCleanup(pg.close)
        pg.on('pageerror', lambda e: errors.append(str(e)))
        pg.goto(self.url)
        pg.wait_for_function(LOADED, timeout=30000)
        pg.evaluate(HELPERS)
        asked = self.c.asked
        self.assertNear(pg.evaluate(SLIDE, ['drawer_slide', 20, 'drawer', [[0, 0, 0]]]), [[0, -20, 0]])
        pg.wait_for_function('() => document.querySelector("#cz-head .chip").textContent.startsWith("Preview")',
                             timeout=60000)
        self.assertEqual(self.c.asked, asked + 1)
        self.assertEqual(self.c.status()['poses'], ['flap_angle', 'knob_angle', 'lid_angle'])
        # The preview's handle is wider, and stays where the drawer is.
        pg.wait_for_function('''() => { const l = T.leaf('handle'); if (!l?.obj || l.loading) return false;
          const g = l.obj.children.find((o) => o.userData.solid)?.geometry; if (!g) return false;
          g.computeBoundingBox(); return Math.abs(g.boundingBox.max.x - g.boundingBox.min.x - 16) < 0.1; }''', timeout=15000)
        self.assertNear(pg.evaluate(WHERE, ['handle', [[0, 0, 0]]]), [[0, -20, 0]])
        self.assertEqual(errors, [], 'errors in the page')

    def test_the_drawer_still_changes_shape_after_a_preview(self):
        # A preview of a size keeps the agent's round's word that the drawer changes shape: the preview
        # itself never checks that, so the page's table must not drop it.
        errors = []
        pg = self.ctx.new_page()
        self.addCleanup(pg.close)
        pg.on('pageerror', lambda e: errors.append(str(e)))
        pg.goto(self.url)
        pg.wait_for_function(LOADED, timeout=30000)
        pg.evaluate(HELPERS)
        idle = lambda: self.c.state == 'idle' and self.c.handled == self.c.asked
        end = time.time() + 60
        while not idle():
            self.assertLess(time.time(), end, 'the last render never ended')
            time.sleep(0.05)
        asked = self.c.asked
        pg.fill('#czp-depth', str(self.c.current(self.c.design()['baseline'])['depth'] + 5))
        pg.press('#czp-depth', 'Enter')
        end = time.time() + 120
        while not (self.c.asked > asked and idle()):
            self.assertLess(time.time(), end, 'the preview never ended')
            time.sleep(0.05)
        self.assertTrue(self.c.status()['last']['ok'], self.c.status()['last'])
        self.assertNotIn('drawer_slide', self.c.status()['poses'])
        pg.wait_for_function('() => document.querySelector("#cz-head .chip").textContent.startsWith("Preview")',
                             timeout=30000)
        pg.wait_for_function('() => [...viewer.parts.leaves.values()].every((l) => !l.loading && l.obj)', timeout=30000)
        self.assertTrue(pg.evaluate('() => viewer.parts.table.drivers.drawer_slide.rebuild'))
        # A drag still can't move it: the front of the drawer beside its handle, the doors open.
        pg.evaluate(SLIDE, ['flap_angle', 90, 'door_l', []])
        self.addCleanup(self.c.set_values, {'flap_angle': 0})
        x, y = pg.evaluate('''() => { const b = new T.Box().setFromObject(T.leaf('drawer').obj), c = b.getCenter(new T.V());
          return T.screen([b.min.x + 0.15 * (b.max.x - b.min.x), b.min.y, c.z]); }''')
        self.assertEqual(pg.evaluate('([x, y]) => T.hitAt(x, y)?.path', [x, y]), 'drawer')
        pg.mouse.move(x, y)
        pg.wait_for_function('() => document.getElementById("tip").textContent.startsWith("Drawer ")')
        self.assertEqual(pg.inner_text('#tip'), 'Drawer changes shape with Drawer slide, so it moves on the slider only')
        pg.mouse.down()
        self.assertIsNone(pg.evaluate('() => viewer.move.grab'))
        pg.mouse.up()
        # And its slider builds.
        asked = self.c.asked
        now = float(pg.input_value('#czp-drawer_slide'))
        pg.evaluate(SLIDE, ['drawer_slide', now - 5 if now >= 5 else now + 5, 'drawer', []])
        end = time.time() + 10
        while self.c.asked == asked:
            self.assertLess(time.time(), end, 'the drawer built nothing after the preview')
            time.sleep(0.05)
        self.assertEqual(errors, [], 'errors in the page')


class NoDesign(unittest.TestCase):
    """A project with nothing to customize shows no panel and no button."""

    def test_no_panel(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name).resolve()
        (d / 'stl').mkdir()
        (d / 'stl' / 'a.stl').write_bytes(stl_box(0, 0, 0, 10, 10, 10))
        srv = serve.make_server(d, 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.addCleanup(serve.close_customizer, srv)
        ctx = tv.new_context(viewport=WIDTHS['wide'])
        self.addCleanup(ctx.close)
        pg = ctx.new_page()
        pg.goto('http://127.0.0.1:%d/' % srv.server_address[1])
        pg.wait_for_function(LOADED, timeout=30000)
        pg.wait_for_timeout(500)
        self.assertFalse(pg.is_visible('#cz'))
        self.assertFalse(pg.is_visible('#t-custom'))
        self.assertEqual(pg.locator('#stage').bounding_box()['width'], 1400)


if __name__ == '__main__':
    unittest.main()
