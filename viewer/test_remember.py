"""Browser tests for what the page remembers across a reload (app.js "what the page remembers"): the
parts list and each part, the camera and Keep Z up, Measure and its picks, commenting with its marks
not saved yet, and a broken or old entry.

Run from this folder (needs uv):

    uv run -q --no-project --with playwright==1.61.0 python -m unittest test_remember

The Customizer's values not sent yet are in test_customize_page.py (test_unsent_values_survive_a_reload).
"""
import json
import unittest

import test_viewer as tv
from test_viewer import LOADED, HELPERS, PLATE, POST, BAR, HOOK, WIDE, step_view
from test_measure import Tool


def setUpModule():
    tv.setUpModule()


def tearDownModule():
    tv.tearDownModule()


# The model point at a spot of the picture, and the spot of a model point on the picture now.
WORLD_AT = '''([x, y]) => { const n = viewer.notes, c = viewer.view.camera; c.updateMatrixWorld();
  return new T.V((x / n.W) * 2 - 1, -(y / n.H) * 2 + 1, 0).unproject(c).toArray(); }'''
SCREEN_OF = '''([p]) => { const n = viewer.notes, c = viewer.view.camera; c.updateMatrixWorld();
  const q = new T.V(...p).project(c); return [(q.x + 1) / 2 * n.W, (1 - q.y) / 2 * n.H]; }'''
KEPT = '''() => { const k = Object.keys(localStorage).find((k) => k.startsWith('view:')); return k ? JSON.parse(localStorage.getItem(k)) : null; }'''


class Remember(Tool):
    def setUp(self):
        super().setUp()
        self.open()

    def kept(self):
        return self.ev(KEPT)

    def reload(self, viewport=None):
        """Waits for the page to write what changed, then reloads, at another size if asked."""
        self.page.wait_for_timeout(700)
        if viewport:
            self.page.set_viewport_size(viewport)
            self.until('(w) => innerWidth === w', viewport['width'])
        self.page.reload()
        self.page.wait_for_function(LOADED, timeout=30000)
        self.page.evaluate(HELPERS)
        self.page.wait_for_timeout(200)

    # ----- the parts list -----
    def test_parts_list(self):
        pg = self.page
        self.ev('() => viewer.parts.set([T.leaf(%s)], "hidden")' % json.dumps(POST))
        self.row('Arm').locator('.fold').click()               # folded
        self.page.mouse.move(1000, 30)
        want = [(r['name'], r['eye'], r['fold']) for r in self.rows()]
        self.assertIn((POST, 'hidden', None), want)
        self.assertIn(('Arm (2)', 'shown', '▸'), want)
        self.reload()
        self.assertEqual([(r['name'], r['eye'], r['fold']) for r in self.rows()], want)
        self.assertEqual(self.ev('() => T.leaf(%s).state' % json.dumps(POST)), 'hidden')
        self.assertIsNone(self.ev('() => T.leaf(%s).obj' % json.dumps(POST)), 'a hidden part is not loaded')
        # The whole list folded.
        pg.click('#fold-all')
        self.assertTrue(pg.is_hidden('#parts'))
        self.reload()
        self.assertTrue(pg.is_hidden('#parts'))
        self.assertEqual(pg.inner_text('#fold-all'), '▸')
        self.assertEqual(pg.get_attribute('#fold-all', 'title'), 'Open the list')
        pg.click('#fold-all')
        self.assertTrue(pg.is_visible('#parts'))

    def test_a_ghost_comes_back_ghosted(self):
        self.ev('() => viewer.parts.set([T.leaf(%s)], "ghost")' % json.dumps(BAR))
        self.reload()
        self.assertEqual(self.ev('() => T.leaf(%s).state' % json.dumps(BAR)), 'ghost')
        self.assertEqual(self.ev('() => T.leaf(%s).state' % json.dumps(HOOK)), 'shown')

    # ----- the camera -----
    def test_camera_and_keep_z_up(self):
        pg = self.page
        self.ev('() => { viewer.view.setLook(new T.V(1, -2, 0.5), false); viewer.view.half *= 0.6; viewer.view.target.x += 7; viewer.view.dirty = true; }')
        pg.click('#zup')
        before = self.state()
        zup = pg.is_checked('#zup')
        self.reload()
        after = self.state()
        self.assertNear(after['q'], before['q'], 1e-6)
        self.assertNear(after['target'], before['target'], 1e-6)
        self.assertNear(after['half'], before['half'], 1e-6)
        self.assertEqual(pg.is_checked('#zup'), zup)
        self.assertEqual(self.ev('() => viewer.view.keepZUp'), zup)
        # Another window height: the same middle, and as much of the model up and down.
        mm = self.ev('() => viewer.view.mmPerPx() * viewer.view.height')
        self.reload({'width': 900, 'height': 600})
        self.assertNear(self.state()['target'], before['target'], 1e-6)
        self.assertNear(self.ev('() => viewer.view.mmPerPx() * viewer.view.height'), mm, 1e-6)
        pg.set_viewport_size(WIDE)

    def test_fit_still_works_with_nothing_kept(self):
        fitted = self.state()
        self.ev('() => localStorage.clear()')
        self.page.reload()
        self.page.wait_for_function(LOADED, timeout=30000)
        self.page.evaluate(HELPERS)
        self.assertNear(self.state()['half'], fitted['half'], 1e-6)

    def test_a_kept_camera_that_shows_nothing_is_fitted(self):
        """The parts moved out of the kept view since (or it was never on them): the page fits them."""
        fitted = self.state()
        self.ev('() => viewer.view.target.set(1e5, 1e5, 1e5)')
        self.reload()
        self.until('() => !viewer.view.look')
        self.assertNear(self.state()['target'], fitted['target'], 1e-6)
        self.assertNear(self.state()['half'], fitted['half'], 1e-6)

    def test_leaving_writes_this_tabs_state(self):
        """Another tab of the same project wrote last: a reload of this one still gets its own."""
        self.page.wait_for_timeout(700)
        key = self.ev('() => Object.keys(localStorage).find((k) => k.startsWith("view:"))')
        self.ev('(k) => { const m = JSON.parse(localStorage.getItem(k)); m.listOpen = false; localStorage.setItem(k, JSON.stringify(m)); }', key)
        self.reload()
        self.assertTrue(self.page.is_visible('#parts'))

    def test_a_full_storage_drops_the_oldest_project(self):
        self.page.wait_for_timeout(700)
        key = self.ev('() => Object.keys(localStorage).find((k) => k.startsWith("view:"))')
        # Other projects' entries until the browser's storage is full, with no room for this one's.
        n = self.ev('''(k) => { localStorage.removeItem(k); let i = 0;
          for (const size of [500000, 20000, 500, 10]) {
            const pad = 'x'.repeat(size);
            try { for (; i < 400; i++) localStorage.setItem('view:old' + i, JSON.stringify({ v: 1, at: 1000 + i, pad })); } catch {}
          }
          return i; }''', key)
        self.assertLess(n, 400, 'the storage filled up')
        self.page.click('#fold-all')
        self.page.wait_for_timeout(700)
        self.assertFalse(self.ev('(k) => JSON.parse(localStorage.getItem(k)).listOpen', key), 'written')
        self.assertIsNone(self.ev('() => localStorage.getItem("view:old0")'), 'the oldest went')
        self.assertIsNotNone(self.ev('(n) => localStorage.getItem("view:old" + (n - 1))', n), 'the newest stayed')
        self.ev('() => { for (const k of Object.keys(localStorage)) if (k.startsWith("view:old")) localStorage.removeItem(k); }')

    # ----- Measure -----
    def test_measure_and_its_picks(self):
        self.on()
        self.pick([0, 0, 6], PLATE)                            # the plate's top
        self.pick([-20, -8, 30], POST)                         # the post's side
        before = self.picks()
        text = self.page.inner_text('#measure')
        self.reload()
        self.until('() => viewer.measure.on && viewer.measure.state().picks.length === 2')
        self.assertEqual(self.picks(), before)
        self.assertEqual(self.page.inner_text('#measure'), text)
        # Off is kept as off.
        self.page.click('#t-measure')
        self.reload()
        self.assertFalse(self.ev('() => viewer.measure.on'))

    def test_picks_on_a_changed_part_are_dropped(self):
        self.on()
        self.pick([0, 0, 6], PLATE)
        self.page.wait_for_timeout(700)
        self.project.touch('stl/plate.stl', (self.project.dir / 'stl/plate.stl').read_bytes())
        self.reload()
        self.until('() => viewer.measure.on && !viewer.measure.waiting')
        self.assertEqual(self.picks(), [])

    # ----- comments -----
    def comment(self):
        pg = self.page
        pg.click('#t-comment')
        pg.locator('#annotate').wait_for(state='visible')
        self.ev("() => { const n = viewer.notes; n.setTool('box'); n.setColor('#1971c2'); n.setWidth(8); }")

    def box(self, a, b):
        r = self.ev('() => { const r = viewer.notes.svg.getBoundingClientRect(); return [r.left, r.top, viewer.notes.k]; }')
        at = lambda p: (r[0] + p[0] / r[2], r[1] + p[1] / r[2])
        self.drag(at(a), at(b))

    def test_comments_with_marks_come_back_on_the_same_spots(self):
        pg = self.page
        self.comment()
        W, H = self.ev('() => [viewer.notes.W, viewer.notes.H]')
        self.box((W * 0.3, H * 0.3), (W * 0.6, H * 0.7))
        self.assertTrue(self.ev('() => viewer.view.locked'))
        marks = self.ev('() => viewer.notes.marks')
        self.assertEqual(len(marks), 1)
        cam = self.state()
        # The world point under the box's middle.
        mid = [(marks[0]['from'][i] + marks[0]['to'][i]) / 2 for i in (0, 1)]
        self.reload()
        self.until('() => viewer.notes.isOpen && viewer.view.locked')
        self.assertEqual(pg.get_attribute('#t-comment', 'aria-pressed'), 'true')
        self.assertEqual(self.ev('() => viewer.notes.marks'), marks)
        self.assertEqual(self.ev('() => [viewer.notes.tool, viewer.notes.color, viewer.notes.width]'), ['box', '#1971c2', 8])
        self.assertNear(self.state()['q'], cam['q'], 1e-6)
        self.assertNear(self.state()['target'], cam['target'], 1e-6)
        self.assertEqual(self.ev('() => viewer.parts.leaves.size'), 4)
        self.assertTrue(self.ev('() => [...viewer.parts.leaves.values()].every((l) => l.obj)'), 'the parts load under the marks')
        # A narrower, shorter window: the marks scale with the height and stay centred across, so
        # the box's middle is on the same spot of the model.
        spot = lambda m: self.ev('''([x, y]) => { const n = viewer.notes, r = n.svg.getBoundingClientRect();
          return T.hitAt(r.left + x / n.k, r.top + y / n.k)?.path ?? null; }''', m)
        under = spot(mid)
        self.assertIsNotNone(under, 'the box is over a part')
        world = self.ev(WORLD_AT, marks[0]['from'])
        self.reload({'width': 900, 'height': 600})
        self.until('() => viewer.notes.isOpen && viewer.view.locked')
        W2, H2 = self.ev('() => [viewer.notes.W, viewer.notes.H]')
        k = H2 / H
        got = self.ev('() => viewer.notes.marks')[0]
        self.assertNear(got['from'], [marks[0]['from'][0] * k + (W2 - W * k) / 2, marks[0]['from'][1] * k], 1e-6)
        self.assertNear(got['width'], marks[0]['width'] * k, 1e-9)
        mid2 = [(got['from'][i] + got['to'][i]) / 2 for i in (0, 1)]
        self.assertEqual(spot(mid2), under)
        # The model point under the box's corner is still under it, to the pixel.
        self.assertNear(self.ev(SCREEN_OF, [world]), got['from'], 1.0)
        pg.set_viewport_size(WIDE)

    def test_a_crop_stays_inside_a_narrower_picture(self):
        self.comment()
        # Most of the picture's width: a narrower window, keeping the height, cuts both sides.
        self.ev('() => { const n = viewer.notes; n.crop = { x: n.W * 0.1, y: 4, w: n.W * 0.8, h: 200 }; n.draw(); }')
        # Away from the page before the window narrows: an open page would follow the new width with
        # its picture and crop, and might write that before the reload.
        url = self.page.url
        self.page.wait_for_timeout(700)
        self.page.goto('about:blank')
        self.page.set_viewport_size({'width': 400, 'height': 700})
        self.page.goto(url)
        self.page.wait_for_function(LOADED, timeout=30000)
        self.page.evaluate(HELPERS)
        self.until('() => viewer.notes.isOpen')
        c, W = self.ev('() => [viewer.notes.crop, viewer.notes.W]')
        self.assertIsNotNone(c)
        self.assertEqual(c['x'], 0)
        self.assertEqual(c['x'] + c['w'], W)
        self.page.set_viewport_size(WIDE)

    def test_words_being_typed_are_kept(self):
        self.comment()
        self.page.click('#annotate button.tool[data-tool=text]')
        r = self.ev('() => { viewer.notes.lastPress = null; const r = viewer.notes.svg.getBoundingClientRect(); return [r.left + r.width * 0.6, r.top + r.height * 0.4]; }')
        self.page.mouse.click(*r)
        self.page.keyboard.type('too thin')
        self.assertEqual(self.ev('() => viewer.notes.memory().marks.map((m) => m.text)'), ['too thin'])
        self.reload()
        self.until('() => viewer.notes.isOpen && viewer.notes.marks.length === 1')
        self.assertEqual(self.ev('() => viewer.notes.marks[0].text'), 'too thin')

    def test_closed_comments_stay_closed(self):
        self.comment()
        self.page.click('#t-comment')
        self.reload()
        self.assertFalse(self.ev('() => viewer.notes.isOpen'))
        self.assertFalse(self.ev('() => viewer.view.locked'))

    # ----- what the page does with a bad entry -----
    def test_a_broken_or_old_entry_is_ignored(self):
        key = self.ev('() => Object.keys(localStorage).find((k) => k.startsWith("view:"))')
        for bad in ['{', '{"v": 99, "listOpen": false}', json.dumps({'v': 1, 'listOpen': False, 'camera': {'target': ['x'], 'quaternion': [], 'half': -1},
                    'parts': {'states': {POST: 'gone'}, 'folded': 'no'}, 'notes': {'marks': [{'type': 'pen', 'points': 'x'}, None], 'W': 0},
                    'measure': {'on': 1, 'picks': [{'path': PLATE, 'kind': 'face', 'id': 1e9}]}, 'scroll': 'x'})]:
            with self.subTest(bad=bad[:30]):
                self.ev('([k, t]) => localStorage.setItem(k, t)', [key, bad])
                self.page.reload()
                self.page.wait_for_function(LOADED, timeout=30000)
                self.page.evaluate(HELPERS)
                self.assertEqual(self.ev('() => T.leaf(%s).state' % json.dumps(POST)), 'shown')
                self.assertFalse(self.ev('() => viewer.view.locked'))
                self.assertEqual(self.errors, [])
                self.page.wait_for_timeout(700)

    def test_each_project_its_own(self):
        """Two projects on two servers: one's folded list doesn't fold the other's."""
        self.page.click('#fold-all')
        self.page.wait_for_timeout(700)
        other = tv.Project()
        try:
            pg = self.ctx.new_page()
            pg.goto(other.url)
            pg.wait_for_function(LOADED, timeout=30000)
            self.assertTrue(pg.is_visible('#parts'))
            pg.close()
        finally:
            other.close()


class RememberStep(Tool):
    """A STEP file with all its parts hidden comes back hidden and is not read again."""
    reads_step = True

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        step_view(cls.shared.dir)

    def test_a_hidden_step_file_stays_unread(self):
        self.open()
        self.until('() => viewer.parts.leaves.has("Board / PCB")')
        self.ev('() => viewer.parts.set([...viewer.parts.leaves.values()].filter((l) => l.path.startsWith("Board / ")), "hidden")')
        self.page.wait_for_timeout(700)
        self.page.reload()
        self.page.wait_for_function(LOADED, timeout=30000)
        self.page.wait_for_timeout(500)
        self.assertTrue(self.ev('() => viewer.parts.leaves.get("Board")?.step === "board.step"'), 'Board is not read')
        self.assertEqual(self.ev('() => viewer.parts.leaves.get("Board").state'), 'hidden')
        # Shown again, it's read and its parts are shown, not the hidden ones from before.
        self.ev('() => viewer.parts.set([viewer.parts.leaves.get("Board")], "shown")')
        self.until('() => viewer.parts.leaves.has("Board / PCB")')
        self.assertEqual(self.ev('() => viewer.parts.leaves.get("Board / PCB").state'), 'shown')

    def test_a_read_file_comes_back_read(self):
        """A STEP file read with a part shown is kept as shown, so it's read again whatever the project says."""
        self.open()
        self.until('() => viewer.parts.leaves.has("Board / PCB")')
        self.assertEqual(self.ev('() => viewer.parts.memory().states.Board'), 'shown')

    def test_inner_parts_states_survive(self):
        self.open()
        self.until('() => viewer.parts.leaves.has("Board / PCB")')
        self.ev('() => viewer.parts.set([viewer.parts.leaves.get("Board / PCB")], "ghost")')
        self.page.wait_for_timeout(700)
        self.page.reload()
        self.page.wait_for_function(LOADED, timeout=30000)
        self.until('() => viewer.parts.leaves.get("Board / PCB")?.state === "ghost"')


if __name__ == '__main__':
    unittest.main()
