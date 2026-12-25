"""Browser tests for Section view (section.js, section-bar.js, and their places in view3d.js, measure.js,
spacemouse.js, customize.js and app.js): the plane and its states, the filled cut faces, picking and notes
with a cut, what a reload brings back, and the bar in every window.

Run from this folder (needs uv):

    uv run -q --no-project --with playwright==1.61.0 python -m unittest test_section
"""
import json
import math
import struct
import tempfile
import unittest
from pathlib import Path

import test_viewer as tv
from test_viewer import Base, LOADED, HELPERS, WIDE, BOARD, stl_box
import test_customize_page as tc
import test_parts_list as tl
from test_parts_list import DecalsBase


def setUpModule():
    tv.setUpModule()


def tearDownModule():
    tv.tearDownModule()


LOCKED_WORDS = 'Save or discard your marks to change the cut'
RED, GREEN, BLUE, GREY = '#d03030', '#2f9e44', '#3060d0', '#b9bec4'

# What the tests ask of the page, as S.<name>.
HELP = r'''() => {
  const v = viewer.view, s = viewer.section, V = T.V;
  const at = (q) => { const r = v.canvas.getBoundingClientRect(); return [q[0] - r.left, q[1] - r.top]; };
  window.S = {
    plane() { T.draw(); return { mode: s.mode, asking: s.asking, saved: !!s.saved, normal: s.normal.toArray(), distance: s.distance, depth: s.depth,
      lo: s.lo, hi: s.hi, over: s.normal.dot(v.target) - s.distance, back: v.back().toArray() }; },
    // n x n screen pixels around a point of the model. The plane is left out: it tints what's under it.
    patch(p, n = 9, plain = true) {
      const was = s.sheet.visible;
      if (plain) s.sheet.visible = s.frame.visible = false;
      const [x, y] = at(T.screen(p)), all = T.snap(), W = v.canvas.width, k = W / v.canvas.clientWidth, h = (n - 1) / 2, out = [];
      for (let j = -h; j <= h; j++) for (let i = -h; i <= h; i++) {
        const o = 4 * ((Math.round(y * k) + j) * W + Math.round(x * k) + i);
        out.push([all[o], all[o + 1], all[o + 2]]);
      }
      s.sheet.visible = s.frame.visible = was;
      v.dirty = true;
      return out;
    },
    // The whole picture without the plane, as a string.
    picture(sheet = false) { const was = s.sheet.visible; s.sheet.visible = s.frame.visible = sheet && was; T.draw(); const u = v.canvas.toDataURL(); s.sheet.visible = s.frame.visible = was; v.dirty = true; return u; },
    // What the plane's puddle adds to the picture at each [point of the model, px to the right, px down]: 0 where it isn't.
    puddle(spots, what) { const [on, off, W] = this.both(what), k = W / v.canvas.clientWidth;
      return spots.map(([p, dx, dy]) => { const [x, y] = at(T.screen(p)), o = 4 * (Math.round((y + dy) * k) * W + Math.round((x + dx) * k));
        return Math.abs(on[o] - off[o]) + Math.abs(on[o + 1] - off[o + 1]) + Math.abs(on[o + 2] - off[o + 2]); }); },
    both(what = s.sheet) { const on = T.snap(); what.visible = false; const off = T.snap(); what.visible = true; v.dirty = true; return [on, off, v.canvas.width, v.canvas.height]; },
    // Its bounds on the screen, px from the view's left and top; null when it isn't there.
    pool(what) { const [on, off, W, H] = this.both(what), k = W / v.canvas.clientWidth; let l = W, r = -1, t = H, b = -1;
      for (let y = 0, o = 0; y < H; y++) for (let x = 0; x < W; x++, o += 4) if (Math.abs(on[o] - off[o]) + Math.abs(on[o + 1] - off[o + 1]) + Math.abs(on[o + 2] - off[o + 2]) > 6) {
        l = Math.min(l, x); r = Math.max(r, x); t = Math.min(t, y); b = Math.max(b, y); }
      return r < 0 ? null : [l / k, t / k, r / k, b / k]; },
    // How many things the section draws: for its plane and the cuts, and for the half taken away.
    things() { const all = s.group.children, gone = all.filter((o) => o.renderOrder === 4).length; return [all.length - gone, gone]; },
    // The part drawn at a point of the model, as a comment's marks read it, or null.
    drawn(p) { const [x, y] = at(T.screen(p)), w = v.width, h = v.height, m = v.partMap(w, h);
      return m.leaves[m.id[Math.round(y) * w + Math.round(x)]]?.path ?? null; },
    hit(p) { const [x, y] = at(T.screen(p)), h = v.hit(x, y); return h && { path: h.leaf.path, point: h.point.toArray(), tri: h.tri ?? null }; },
    look(...d) { v.setLook(new V(...d), false); T.draw(); },
    // The plane across an axis, locked, for the tests of what a cut shows.
    cut(n, d) { s.start(true); s.put(new v.camera.quaternion.constructor().setFromUnitVectors(new V(0, 0, 1), new V(...n).normalize()), d); s.lock(); T.draw(); },
    normal(m) { return new V(0, 0, 1).applyQuaternion(v.camera.quaternion.clone().fromArray(m.turn)).toArray(); },
    saved() { return [...this.normal(s.saved), s.saved.distance]; },
    key: '',                       // this project's entry in the store
    kept() { const k = localStorage.getItem(this.key) && this.key; return JSON.stringify(k ? JSON.parse(localStorage.getItem(k)).section ?? null : null); },
    memory() { const k = localStorage.getItem(this.key) && this.key, m = k ? JSON.parse(localStorage.getItem(k)).section ?? null : null;
      if (m?.saved) m.saved.normal = this.normal(m.saved);
      return m; },
    rect(q) { const e = typeof q === 'string' ? document.querySelector(q) : q; if (!e || e.hidden || !e.getClientRects().length) return null;
      const r = e.getBoundingClientRect(); return { left: r.left, top: r.top, right: r.right, bottom: r.bottom }; },
  };
  return fetch('alive').then((r) => r.json()).then((a) => { S.key = `view:${a.project}`; });
}'''


class Made(tv.Project):
    """A project of files a test writes: {'a.stl': bytes} and the parts of its view.json."""

    def __init__(self, files, parts, **view):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name).resolve() / 'made'
        self.dir.mkdir()
        for name, data in files.items():
            f = self.dir / name
            f.write_bytes(data) if isinstance(data, bytes) else f.write_text(data)
        (self.dir / 'view.json').write_text(json.dumps(dict({'title': 'Made', 'parts': parts}, **view)))
        self.port = 0
        self.start()


def boxes(*items):
    """A project of boxes: (name, (x0, y0, z0, x1, y1, z1), color, {more})."""
    files, parts = {}, []
    for i, (name, box, color, *more) in enumerate(items):
        files['p%d.stl' % i] = stl_box(*box)
        parts.append(dict({'name': name, 'stl': 'p%d.stl' % i, 'color': color}, **(more[0] if more else {})))
    return Made(files, parts)


def less(stl, *gone):
    """The STL without these triangles."""
    tris = [stl[84 + 50 * i:134 + 50 * i] for i in range((len(stl) - 84) // 50)]
    kept = [t for i, t in enumerate(tris) if i not in gone]
    return stl[:80] + struct.pack('<I', len(kept)) + b''.join(kept)


def rgb(color):
    return [int(color[i:i + 2], 16) for i in (1, 3, 5)]


def near(a, b, tol=30):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


class Cut(Base):
    """A page with Section view's helpers. make(): the test's own project, or None for the sample."""
    fresh_project = True

    def make(self):
        return None

    def setUp(self):
        self.errors, self.page = [], None
        self.project = self.make() or tv.Project(self.source)

    def open(self, **kw):
        page = super().open(**kw)
        page.on('console', lambda m: self.errors.append(m.text) if (m.type == 'error' and 'ERR_FAILED' not in m.text) or 'WebGL' in m.text else None)
        self.ev(HELP)
        self.until('() => !document.getElementById("t-section").disabled')
        return page

    def reload(self, viewport=None):
        self.page.wait_for_timeout(700)
        if viewport:
            self.page.set_viewport_size(viewport)
        self.page.reload()
        self.page.wait_for_function(LOADED, timeout=30000)
        self.ev(HELPERS)
        self.ev(HELP)
        self.page.wait_for_timeout(200)

    def show(self, project):
        """Another project at the address of this one, so with the same store in the browser."""
        port = self.project.port
        self.page.goto('about:blank')
        self.project.stop()
        project.stop()
        project.port = port
        project.start()
        self.project = project
        self.page.goto(project.url)
        self.page.wait_for_function(LOADED, timeout=30000)
        self.ev(HELPERS)
        self.ev(HELP)

    def with_parts(self, project):
        if self.page:
            self.page.close()                 # or it would ask the closed server for more
        self.project.close()
        self.project = project
        self.open()

    def plane(self):
        return self.ev('() => S.plane()')

    def rest(self):
        """Waits until a move of the view or the plane has ended."""
        self.until('() => { T.draw(); return !viewer.view.look && viewer.section.movedAt === 0; }')

    def memory(self):
        """What the page remembers of the cut, once it wrote it."""
        self.rest()
        self.until('() => S.kept() === JSON.stringify(viewer.section.memory(viewer.notes.isOpen) ?? null)')
        return self.ev('() => S.memory()')

    def look(self, *d):
        self.ev('(d) => S.look(...d)', list(d))

    def cut(self, normal, distance):
        self.ev('([n, d]) => S.cut(n, d)', [list(normal), distance])

    def picture(self, sheet=False):
        return self.ev('(s) => S.picture(s)', sheet)

    def patch(self, p, n=9):
        return self.ev('([p, n]) => S.patch(p, n)', [list(p), n])

    def share(self, p, color, n=9, tol=30):
        """How much of the patch at a point of the model has this color."""
        px = self.patch(p, n)
        return sum(near(x, rgb(color), tol) for x in px) / len(px)

    def turn(self, dx=80, dy=30):
        """A drag's turn: of the plane while it's unlocked, else of the view, about a point under the pointer, so its middle moves too."""
        self.ev('([dx, dy]) => { const v = viewer.view; v.pivot = v.target.clone().add(new T.V(7, -5, 9)); v.orbit(dx, dy); T.draw(); }', [dx, dy])

    def tilt(self):
        """The unlocked plane at a slant to the screen."""
        self.ev('() => { viewer.view.orbit(60, 90); T.draw(); }')
        self.rest()
        p = self.plane()
        self.assertGreater(math.dist(p['normal'], p['back']), 0.3)

    def tap(self, id):
        self.page.click('#' + id)

    def on(self):
        """A new plane, through the middle of what's in sight."""
        self.ev('() => { viewer.section.start(true); T.draw(); }')
        self.assertEqual(self.plane()['mode'], 'unlocked')

    def square_on(self):
        """The same with the view square to an origin plane, so the plane faces the person exactly."""
        self.look(0, -1, 0)
        self.ev('() => { const s = viewer.section; s.on ? s.reset(true) : s.start(true); T.draw(); }')
        p = self.plane()
        self.assertNear(p['normal'], p['back'], 1e-6)

    def same_plane(self, a, b, tol=1e-4, msg=None):
        self.assertNear(a['normal'] + [a['distance']], b['normal'] + [b['distance']], tol, msg)

    def facing(self, p):
        """It's parallel to the origin plane most parallel to the screen, with the half nearer the person taken away."""
        i = max(range(3), key=lambda j: abs(p['back'][j]))
        self.assertNear(p['normal'], [math.copysign(1, p['back'][i]) if j == i else 0 for j in range(3)], 1e-6, 'the origin plane that faces the person most')

    def toast(self):
        return self.page.inner_text('#toast')

    # ----- comments -----
    def comment(self, mark=True, at=(0.86, 0.06, 0.94, 0.14)):
        self.page.click('#t-comment')
        self.page.locator('#annotate').wait_for(state='visible')
        if mark:
            self.mark(at)

    def mark(self, at):
        l, t, w, h = self.ev('() => { const r = viewer.notes.svg.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }')
        self.page.click('#annotate button.tool[data-tool=box]')
        self.drag((l + at[0] * w, t + at[1] * h), (l + at[2] * w, t + at[3] * h))

    def mark_at(self, p, half=12):
        """A box drawn around a point of the model."""
        self.page.click('#annotate button.tool[data-tool=box]')
        x, y = self.ev('(p) => T.screen(p)', list(p))
        self.drag((x - half, y - half), (x + half, y + half))

    def save(self):
        before = len(self.project.notes())
        self.ev('() => { document.querySelector("#toast").hidden = true; }')
        self.page.locator('#annotate button.primary').click()
        self.wait_for(lambda: len(self.project.notes()) == before + 1)
        self.page.locator('#annotate').wait_for(state='hidden')
        return json.loads(self.project.notes()[-1].read_text())


# ---------------------------------------------------------------------------------------------
class StatesTest(Cut):
    """Off, unlocked and locked, and what is saved in each."""

    def setUp(self):
        super().setUp()
        self.open()

    def test_a_first_plane(self):
        plain = self.picture()
        self.on()
        p = self.plane()
        self.facing(p)
        self.assertNear(p['distance'], (p['lo'] + p['hi']) / 2, 1e-4)
        self.assertFalse(p['saved'])
        self.assertNotEqual(self.picture(), plain)
        self.assertIsNone(self.memory()['saved'])
        self.assertNear(float(self.page.input_value('#sec-depth')), p['depth'], 0.01)
        self.assertEqual(self.page.input_value('#sec-slider'), '500')

    def test_off_unsaved_is_forgotten(self):
        plain = self.picture()
        self.on()
        self.tap('t-section')
        self.assertEqual(self.plane()['mode'], 'off')
        self.assertEqual(self.picture(), plain, 'the parts are whole again')
        self.assertIsNone(self.memory())
        self.turn()
        self.on()
        p = self.plane()
        self.facing(p)
        self.assertNear(p['distance'], (p['lo'] + p['hi']) / 2, 1e-4)
        self.assertFalse(p['saved'])

    def test_lock_keeps_the_plane_in_the_model(self):
        self.on()
        self.turn()
        a, shot = self.plane(), self.picture()
        self.tap('sec-lock')
        b = self.plane()
        self.assertEqual((b['mode'], b['saved']), ('locked', True))
        self.assertIn('on', self.page.get_attribute('#sec-lock', 'class'))
        self.assertEqual(self.page.inner_text('#sec-lock').strip(), 'Locked')
        self.assertEqual(self.toast(), 'Plane saved')
        self.same_plane(a, b)
        self.assertEqual(self.picture(), shot, 'nothing moved')
        m = self.memory()
        self.assertTrue(m['on'])
        self.same_plane(m['saved'], b)
        for js in ('v.pan(50, 20)', 'v.zoomAt(100, 100, 0.7)'):
            self.ev('() => { const v = viewer.view; %s; T.draw(); }' % js)
            self.same_plane(self.plane(), b)
        self.turn()
        self.same_plane(self.plane(), b)
        self.assertEqual(self.memory(), m)

    def test_off_in_the_middle_of_a_turn_saves_where_the_plane_got(self):
        self.on()
        self.tap('sec-lock')
        for drawn in (False, True):
            with self.subTest(drawn=drawn):
                self.tap('sec-lock')
                got, saved = self.ev('''(drawn) => { const v = viewer.view, s = viewer.section; v.orbit(40, 25); if (drawn) T.draw();
                  const at = [...s.normal.toArray(), s.distance]; s.off(); return [at, S.saved()]; }''', drawn)
                self.assertNear(saved, got, 1e-6)
                self.tap('t-section')
                p = self.plane()
                self.assertEqual(p['mode'], 'locked')
                self.assertNear(p['normal'] + [p['distance']], got, 1e-6)

    def test_unlock_and_turn_moves_the_saved_plane(self):
        self.on()
        self.tap('sec-lock')
        a, shot = self.plane(), self.picture()
        self.tap('sec-lock')
        self.assertEqual((self.plane()['mode'], self.plane()['saved']), ('unlocked', True))
        self.assertEqual(self.picture(), shot)
        self.same_plane(self.memory()['saved'], a)
        self.turn()
        b = self.plane()
        self.assertGreater(math.dist(a['normal'], b['normal']), 0.1)
        self.same_plane(self.memory()['saved'], b)
        self.turn(-30, 50)
        c = self.plane()
        self.same_plane(self.memory()['saved'], c)
        self.tap('sec-lock')
        self.same_plane(self.plane(), c)
        self.same_plane(self.memory()['saved'], c)

    def test_a_move_is_saved_once_after_it_ends(self):
        self.on()
        self.tap('sec-lock')
        self.tap('sec-lock')
        n, last, saved = self.ev('''() => { const s = viewer.section, v = viewer.view; let n = 0, now = performance.now(); const store = s.store;
          s.store = function () { n++; return store.call(this); };
          for (let i = 0; i < 10; i++) { v.orbit(6, 2); v.frame(now += 16); }
          const during = n;
          v.frame(now += 1000);
          v.frame(now += 1000);
          s.store = store;
          return [[during, n], [...s.normal.toArray(), s.distance], S.saved()]; }''')
        self.assertEqual(n, [0, 1])
        self.assertNear(saved, last, 1e-6)

    def test_off_and_on_brings_the_saved_plane_back_locked(self):
        self.on()
        self.tap('sec-lock')
        self.tap('sec-lock')
        self.turn()
        a = self.plane()
        self.page.keyboard.press('s')              # at once, before the move came to rest
        self.assertEqual(self.plane()['mode'], 'off')
        m = self.memory()
        self.assertFalse(m['on'])
        self.same_plane(m['saved'], a)
        self.turn(120, -40)
        self.tap('t-section')
        b = self.plane()
        self.assertEqual(b['mode'], 'locked')
        self.same_plane(b, a, msg='where it was in the model')
        self.assertEqual(self.toast(), 'Saved plane back')

    def test_unlocked_from_another_side_the_plane_stays(self):
        self.on()
        self.tap('sec-lock')
        a = self.plane()
        self.turn(150, 40)
        self.tap('sec-lock')
        b = self.plane()
        self.assertEqual(b['mode'], 'unlocked')
        self.same_plane(b, a)
        self.assertGreater(math.dist(b['normal'], b['back']), 0.1)

    def test_the_bar_says_the_depth_after_a_turn(self):
        self.on()
        self.ev('() => { viewer.section.setSlider(0.2); T.draw(); }')
        was = self.page.input_value('#sec-depth')
        self.turn(200, -60)
        self.until('(was) => document.getElementById("sec-depth").value !== was', arg=was)
        self.rest()
        self.assertNear(float(self.page.input_value('#sec-depth')), self.plane()['depth'], 0.01)
        self.assertNear(float(self.page.input_value('#sec-slider')), self.ev('() => viewer.section.slider * 1000'), 1)

    def test_reset(self):
        """It forgets the plane, a saved one too, and starts again."""
        plain = self.picture()
        self.on()
        self.tap('sec-lock')
        self.turn()
        self.tap('sec-reset')
        p = self.plane()
        self.assertEqual((p['mode'], p['asking'], p['saved']), ('off', True, False))
        self.assertIsNone(self.memory())
        self.assertNotEqual(self.picture(), plain, 'the view stays turned')
        self.page.keyboard.press('Escape')
        self.assertEqual((self.plane()['mode'], self.plane()['asking']), ('off', False))
        self.on()
        self.tap('sec-lock')
        self.turn()
        self.ev('() => viewer.section.reset(true)')
        q = self.plane()
        self.assertEqual((q['mode'], q['asking'], q['saved']), ('unlocked', False, False))
        self.facing(q)
        self.assertNear(q['distance'], (q['lo'] + q['hi']) / 2, 1e-4)
        self.assertIsNone(self.memory()['saved'])

    def test_flip(self):
        for lock in (False, True):
            with self.subTest(locked=lock):
                if lock:
                    self.tap('sec-lock')
                else:
                    self.on()
                    self.ev('() => { viewer.section.setSlider(0.3); T.draw(); }')
                a, shot = self.plane(), self.picture()
                self.tap('sec-flip')
                b = self.plane()
                self.assertNear(b['normal'] + [b['distance']], [-x for x in a['normal']] + [-a['distance']], 1e-4)
                self.assertNear(b['depth'], a['hi'] - a['lo'] - a['depth'], 1e-3)
                self.assertNotEqual(self.picture(), shot)
                self.assertEqual(b['mode'], a['mode'])
                saved = self.memory()['saved']
                if lock:
                    self.same_plane(saved, b)
                else:
                    self.assertIsNone(saved)
                self.tap('sec-flip')

    def test_the_slider_and_the_number(self):
        self.on()
        self.ev('() => { const e = document.getElementById("sec-slider"); e.value = 250; e.dispatchEvent(new Event("input", { bubbles: true })); T.draw(); }')
        a = self.plane()
        span = a['hi'] - a['lo']
        self.assertNear(a['depth'], (-0.02 + 1.04 * 0.25) * span, 0.02)
        self.assertIsNone(self.memory()['saved'], 'not saved: the slider saves nothing')
        self.assertNear(float(self.page.input_value('#sec-depth')), a['depth'], 0.01)
        self.page.fill('#sec-depth', '10')
        self.assertNear(self.plane()['depth'], a['depth'], 1e-6, 'while typing nothing moves')
        self.page.keyboard.press('Enter')
        self.assertNear(self.plane()['depth'], 10, 1e-4)
        self.assertNear(float(self.page.input_value('#sec-slider')), 1000 * (10 / span + 0.02) / 1.04, 1)
        for mode in ('locked', 'unlocked'):
            with self.subTest(mode=mode):
                self.tap('sec-lock')
                self.assertEqual(self.plane()['mode'], mode)
                self.page.fill('#sec-depth', '12' if mode == 'locked' else '15')
                self.page.keyboard.press('Enter')
                p = self.plane()
                self.assertNear(p['depth'], 12 if mode == 'locked' else 15, 1e-4)
                self.same_plane(self.memory()['saved'], p)
        was = self.plane()['depth']
        self.page.fill('#sec-depth', '3')
        self.page.keyboard.press('Escape')
        self.assertNear(float(self.page.input_value('#sec-depth')), was, 0.01, 'Esc puts its number back')
        self.page.locator('#sec-depth').blur()
        self.assertNear(self.plane()['depth'], was, 1e-6)
        near, far = self.ev('() => { const s = viewer.section, [lo, hi] = s.travel(); return [s.hi - hi, s.hi - lo]; }')
        self.assertTrue(near < -0.02 * span and far > 1.02 * span, 'at least as far as the slider goes')
        for typed, want in (('99999', far), ('-99999', near), ('-1', -1), ('', None)):
            with self.subTest(typed=typed):
                was = self.plane()['depth']
                self.page.fill('#sec-depth', typed)
                self.page.keyboard.press('Enter')
                self.page.locator('#sec-depth').blur()
                self.assertNear(self.plane()['depth'], was if want is None else want, 1e-3)
                self.assertNear(float(self.page.input_value('#sec-depth')), self.plane()['depth'], 0.01)

    def test_the_slider_reaches_just_past_both_ends(self):
        self.on()
        for v in (0, 1000):
            self.ev('(v) => { const e = document.getElementById("sec-slider"); e.value = v; e.dispatchEvent(new Event("input", { bubbles: true })); T.draw(); }', v)
            p = self.plane()
            self.assertNear(p['distance'], (p['hi'] if v == 0 else p['lo']) + (1 if v == 0 else -1) * 0.02 * (p['hi'] - p['lo']), 1e-3)

    def test_the_key(self):
        pg = self.page
        tool = pg.locator('#t-section')
        lit = lambda: ('on' in (tool.get_attribute('class') or '').split(), tool.get_attribute('aria-pressed'))
        self.assertTrue(tool.get_attribute('title').endswith('(S)'))
        pg.keyboard.press('s')
        self.assertEqual((self.plane()['mode'], self.plane()['asking'], lit()), ('off', True, (True, 'true')))
        pg.keyboard.press('s')
        self.assertEqual((self.plane()['mode'], self.plane()['asking'], lit()), ('off', False, (False, 'false')))
        self.on()
        self.assertEqual(lit(), (True, 'true'))
        pg.focus('#sec-depth')
        pg.keyboard.press('s')
        self.assertEqual(self.plane()['mode'], 'unlocked', 'typed into the number')
        pg.focus('#sec-slider')
        pg.keyboard.press('s')
        self.assertEqual(self.plane()['mode'], 'off', 'a slider takes no letters')
        self.assertEqual(lit(), (False, 'false'))
        for held in ('Meta', 'Control', 'Alt'):
            pg.keyboard.press(held + '+s')
            self.assertEqual((self.plane()['mode'], self.plane()['asking']), ('off', False), held)

    def test_plane_saved_is_said_once(self):
        self.on()
        self.tap('sec-lock')
        self.assertEqual(self.toast(), 'Plane saved')
        self.tap('sec-lock')
        self.ev('() => { document.getElementById("toast").textContent = ""; }')
        self.tap('sec-lock')
        self.assertEqual(self.toast(), '')

    def test_plane_saved_is_said_only_when_it_is(self):
        for kept, words in (('true', 'Plane saved'), ('false', "Plane locked. This browser won't keep it after a reload"),
                            ('undefined', "Plane locked. It isn't saved yet: the viewer's server doesn't answer")):
            with self.subTest(kept):
                self.ev('() => { const s = viewer.section; s.off(); s.saved = null; s.write = () => %s; s.toggle(true); s.lock(); }' % kept)
                self.assertEqual(self.toast(), words)
                self.tap('sec-lock')
                self.ev('() => { document.getElementById("toast").textContent = ""; }')
                self.tap('sec-lock')
                self.assertEqual(self.toast(), '' if kept == 'true' else words, 'said again as long as it is not saved')

    def test_a_viewer_that_does_not_know_its_project_saves_nothing(self):
        self.page.close()
        self.open(routes=[('**/alive', lambda r: r.fulfill(json={}))])
        self.on()
        self.tap('sec-lock')
        self.assertIn("It isn't saved yet", self.toast())

    def test_the_key_held_down_and_while_commenting(self):
        self.ev("""() => { for (const repeat of [false, true, true, true]) document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 's', code: 'KeyS', repeat, bubbles: true })); }""")
        self.assertTrue(self.plane()['asking'], 'held down, it works once')
        self.comment(mark=False)
        self.assertFalse(self.plane()['asking'], "a comment's layer takes the clicks")
        self.page.keyboard.press('s')
        p = self.plane()
        self.assertEqual((p['mode'], p['asking']), ('unlocked', False), 'so a plane comes without asking')
        self.assertNear(p['distance'], (p['lo'] + p['hi']) / 2, 1e-4)
        self.page.keyboard.press('s')
        self.assertEqual(self.plane()['mode'], 'off')

    def test_the_key_in_a_text_field_and_with_a_question_open(self):
        self.comment(mark=False)
        self.page.click('#annotate button.tool[data-tool=text]')
        l, t, w, h = self.ev('() => { const r = viewer.notes.svg.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }')
        self.page.mouse.click(l + 0.9 * w, t + 0.3 * h)
        self.page.keyboard.press('s')
        self.assertEqual([self.plane()['mode'], self.plane()['asking'], self.page.input_value('.atext')], ['off', False, 's'])
        self.ev('() => viewer.notes.close()')
        self.ev("""() => { const i = document.createElement('input'); i.id = 'typed'; document.body.append(i); i.focus(); }""")
        self.page.keyboard.press('s')
        self.assertEqual([self.plane()['mode'], self.plane()['asking'], self.page.input_value('#typed')], ['off', False, 's'])
        self.ev("""() => { document.getElementById('typed').remove(); const d = document.createElement('dialog'); d.id = 'asks'; document.body.append(d); d.showModal(); }""")
        self.page.keyboard.press('s')
        self.assertFalse(self.plane()['asking'], 'a question is open')
        self.ev("""() => document.getElementById('asks').remove()""")
        self.page.keyboard.press('s')
        self.assertTrue(self.plane()['asking'])

    def test_each_control_draws_the_picture_itself(self):
        self.on()
        self.tap('sec-lock')
        shown = """() => new Promise((ok) => requestAnimationFrame(() => requestAnimationFrame(() => ok(viewer.view.renderer.info.render.frame))))"""
        depth = lambda: self.ev('() => { const e = document.getElementById("sec-slider"); e.value = 250; e.dispatchEvent(new Event("input", { bubbles: true })); }')
        for name, do in (('flip', lambda: self.tap('sec-flip')), ('lock', lambda: self.tap('sec-lock')), ('slider', depth), ('reset', lambda: self.tap('sec-reset'))):
            with self.subTest(name):
                self.rest()
                was = self.ev(shown)
                self.assertEqual(self.ev(shown), was, 'at rest nothing is drawn')
                do()
                self.assertGreater(self.ev(shown), was)

    def test_no_part_yet(self):
        pg, held = self.page, []
        pg.route('**/*.stl*', lambda r: held.append(r) if held is not None else r.continue_())
        pg.reload()
        pg.wait_for_function('() => window.viewer?.parts?.leaves.size > 0')
        self.assertTrue(pg.is_disabled('#t-section'))
        self.assertEqual(pg.get_attribute('#t-section', 'title'), 'Nothing to cut yet: no part has loaded')
        pg.keyboard.press('s')
        self.assertEqual(self.ev('() => viewer.section.mode'), 'off')
        late, held = held, None
        for r in late:
            r.continue_()
        self.until('() => !document.getElementById("t-section").disabled')
        self.assertTrue(pg.get_attribute('#t-section', 'title').endswith('(S)'))

    def test_each_project_has_its_own_plane(self):
        self.on()
        self.tap('sec-lock')
        a = self.plane()
        self.memory()
        first, other = self.project, boxes(('X', (0, 0, 0, 5, 5, 5), RED))
        try:
            self.show(other)
            p = self.plane()
            self.assertEqual((p['mode'], p['saved']), ('off', False))
            self.on()
            self.tap('sec-lock')
            self.memory()
            self.show(first)
            p = self.plane()
            self.assertEqual((p['mode'], p['saved']), ('locked', True))
            self.same_plane(p, a)
        finally:
            self.project = first
            other.close()

    def test_fit_after_a_turn_about_a_far_point(self):
        """The view's middle is then nearer or farther than the parts, which shows nowhere; Fit takes it back."""
        self.ev('() => { const v = viewer.view; v.pivot = v.target.clone().addScaledVector(v.right(), 40); v.orbit(90, 0); v.pivot = null; T.draw(); }')
        self.page.wait_for_timeout(400)
        self.on()
        a = self.plane()
        gap = self.ev('() => { const v = viewer.view; return v.bounds.getCenter(new T.V()).sub(v.target).dot(v.back()); }')
        self.assertGreater(abs(gap), 5)
        self.tap('fit')
        self.wait_look()
        self.same_plane(self.plane(), a, 1e-3)

    def test_fit_frames_the_same_view_with_a_cut(self):
        views = []
        for cut in (False, True):
            if cut:
                self.on()
                self.tap('sec-lock')
            self.ev('() => { viewer.view.pan(200, 90); viewer.view.zoomAt(300, 300, 3); }')
            self.tap('fit')
            self.wait_look()
            s = self.state()
            views.append(s)
        a, b = views
        self.assertNear(a['half'], b['half'], 1e-6)
        self.assertNear(a['q'], b['q'], 1e-6)
        self.assertNear(self.ev('(a) => { const v = viewer.view, d = v.target.clone().sub(new T.V(...a)); return [d.dot(v.right()), d.dot(v.up())]; }', a['target']), [0, 0], 1e-4)

    def test_a_comment_opened_or_closed_leaves_the_plane(self):
        self.on()
        for tilted in (False, True):
            with self.subTest(tilted=tilted):
                if tilted:
                    self.tilt()
                a = self.plane()
                self.comment(mark=False)
                self.same_plane(self.plane(), a, 1e-3)
                self.page.keyboard.press('Escape')
                self.page.locator('#annotate').wait_for(state='hidden')
                self.same_plane(self.plane(), a, 1e-3)


class MoveTest(Cut):
    """Unlocked, a turn is the plane's, and the view stays."""

    def setUp(self):
        super().setUp()
        self.open()
        self.on()

    def still(self, cam):
        """The view is where it was."""
        s = self.state()
        for k in ('q', 'target'):
            self.assertNear(s[k], cam[k], 1e-9, 'the view stays: ' + k)
        self.assertNear(s['half'], cam['half'], 1e-9, 'the view stays: its size')

    PIVOT = '() => viewer.section.level(viewer.section.about).toArray()'

    def test_a_drag_turns_the_plane_about_the_middle_of_the_part(self):
        self.square_on()
        a, cam = self.plane(), self.state()
        mid = self.ev(self.PIVOT)
        self.drag((800, 400), (880, 400))
        b = self.plane()
        self.still(cam)
        dot = sum(x * y for x, y in zip(a['normal'], b['normal']))
        want = self.ev('() => { const v = viewer.view, q = v.camera.quaternion.clone(), t = v.target.clone(); v.cut = null; v.orbit(80, 0); const a = v.camera.quaternion.angleTo(q); v.camera.quaternion.copy(q); v.target.copy(t); v.cut = viewer.section; return a; }')
        self.assertNear(math.acos(max(-1, min(1, dot))), want, 1e-3)
        self.assertNear(b['distance'], sum(x * y for x, y in zip(b['normal'], mid)), 1e-3, 'about the middle of the part')
        right = self.state()['right']
        self.assertGreater(sum(x * y for x, y in zip(b['normal'], right)), 0.05, 'the plane follows the hand')
        self.assertIsNone(self.memory()['saved'])

    def test_a_drag_down_tips_the_top_of_the_plane_to_the_person(self):
        self.square_on()
        self.drag((800, 400), (800, 460))
        n, s = self.plane()['normal'], self.state()
        dot = lambda d: sum(x * y for x, y in zip(n, d))
        self.assertNear([dot(s['up']), dot(s['right'])], [-math.sin(60 * 0.008), 0], 1e-3)

    def test_a_pause_in_a_drag_keeps_the_point_it_turns_about(self):
        self.ev('() => viewer.section.setSlider(0.2)')
        mid = self.ev(self.PIVOT)
        m = self.page.mouse
        m.move(800, 400)
        m.down()
        m.move(840, 400, steps=4)
        self.rest()
        m.move(890, 400, steps=4)
        b = self.plane()
        m.up()
        self.assertNear(b['distance'], sum(x * y for x, y in zip(b['normal'], mid)), 1e-3)

    def test_the_next_drag_turns_it_about_the_middle_as_it_is_then(self):
        self.ev('() => viewer.section.setSlider(0.1)')
        self.drag((800, 400), (890, 400))
        self.rest()
        first = self.ev(self.PIVOT)
        self.drag((800, 400), (800, 470))
        b = self.plane()
        self.assertNear(b['distance'], sum(x * y for x, y in zip(b['normal'], first)), 1e-3)

    def test_a_zoom_and_a_pan_of_the_fingers_stay_the_views(self):
        """The wheel, a pinch and a right drag move the view, and the plane stays in the model, at a slant too."""
        pinch = "() => viewer.view.canvas.dispatchEvent(new WheelEvent('wheel', { clientX: 700, clientY: 300, deltaY: -12, ctrlKey: true, bubbles: true, cancelable: true }))"
        for tilted in (False, True):
            if tilted:
                self.tilt()
            a = self.plane()
            for name, go, what in (('wheel', lambda: (self.page.mouse.move(700, 300), self.page.mouse.wheel(0, -200)), 'half'),
                                   ('pinch', lambda: self.ev(pinch), 'half'),
                                   ('right drag', lambda: self.drag((800, 400), (850, 430), button='right'), 'target')):
                with self.subTest(name, tilted=tilted):
                    was = self.state()
                    go()
                    self.until('([k, was]) => JSON.stringify(T.state()[k]) !== JSON.stringify(was)', arg=[what, was[what]])
                    now = self.state()
                    self.assertNear(now['q'], was['q'], 1e-9)
                    if what == 'half':
                        self.assertLess(now['half'], was['half'], 'in is in')
                    self.same_plane(self.plane(), a)

    def test_a_push_goes_clear_of_the_model_both_ways_and_stops(self):
        """However the plane is turned, past everything in sight, and it stays where it was left."""
        for turned in (False, True):
            if turned:
                self.drag((800, 400), (900, 450))
            for step, gone in ((0.4, False), (-0.4, True)):
                with self.subTest(turned=turned, step=step):
                    self.ev('(v) => { for (let i = 0; i < 60; i++) viewer.section.zoom(v); T.draw(); }', step)
                    left = self.plane()
                    self.rest()
                    p = self.plane()
                    self.assertNear(p['distance'], left['distance'], 1e-9, 'no jump back')
                    lo, hi = self.ev('() => viewer.section.travel()')
                    self.assertTrue(lo < p['lo'] and hi > p['hi'], (lo, hi, p))
                    self.assertNear(p['distance'], lo if gone else hi, 1e-6)
                    self.assertEqual(self.ev('() => viewer.section.cuts().cuts'), [])
                    self.assertNear(float(self.page.input_value('#sec-depth')), p['depth'], 0.06, 'and the bar says it')

    def test_a_push_while_the_plane_turns_never_jumps_back(self):
        """A 3D mouse turns a little with every push: the model's ends that way aren't measured then."""
        self.ev("""() => { const s = viewer.section, Q = viewer.view.camera.quaternion.constructor;
          for (let i = 0; i < 80; i++) { s.turn(new Q().setFromAxisAngle(new T.V(0, 1, 0), 0.002)); s.zoom(0.1); T.draw(); } }""")
        left = self.plane()['distance']
        self.rest()
        p = self.plane()
        self.assertNear(p['distance'], left, 1e-9)
        self.assertGreater(p['distance'], p['hi'])

    def test_picked_through_one_part_it_moves_through_all_in_sight(self):
        self.with_parts(boxes(('Small', (0, 0, 0, 10, 10, 10), BLUE), ('Tall', (30, 0, -40, 50, 20, 80), RED)))
        self.look(0, 0, 1)
        self.ev('() => { const s = viewer.section; s.ask(); s.through([T.leaf("Small")]); T.draw(); }')
        self.assertNear(self.plane()['distance'], 5, 1e-3)
        for step in (0.4, -0.4):
            self.ev('(v) => { for (let i = 0; i < 60; i++) viewer.section.zoom(v); T.draw(); }', step)
            self.rest()
            d = self.plane()['distance']
            self.assertTrue(d > 80 if step > 0 else d < -40, d)

    def test_zoomed_in_a_push_takes_finer_steps(self):
        step = lambda: self.ev('() => { const s = viewer.section, d = s.distance; s.zoom(0.1); const m = s.distance - d; s.setSlider(0.5); return m; }')
        whole = step()
        self.ev('() => { viewer.view.half = viewer.section.size / 40; T.draw(); }')
        self.assertNear(step() / whole, 0.05, 0.01)

    def test_off_and_locked_the_mouse_has_the_view(self):
        for mode in ('locked', 'off'):
            with self.subTest(mode):
                self.tap('sec-lock' if mode == 'locked' else 't-section')
                a = self.plane()
                self.assertEqual(a['mode'], mode)
                for name, go, what in (('wheel', lambda: (self.page.mouse.move(800, 400), self.page.mouse.wheel(0, -200)), 'half'),
                                       ('drag', lambda: self.drag((800, 400), (880, 430)), 'q'),
                                       ('right drag', lambda: self.drag((800, 400), (850, 430), button='right'), 'target')):
                    was = self.state()
                    go()
                    self.until('([k, was]) => JSON.stringify(T.state()[k]) !== JSON.stringify(was)', arg=[what, was[what]])
                    self.same_plane(self.plane(), a, msg=name)

    def test_iso_the_cube_fit_and_the_view_keys_move_the_view_only(self):
        self.drag((800, 400), (860, 430))
        for mode in ('unlocked', 'locked'):
            if mode == 'locked':
                self.tap('sec-lock')
            a = self.plane()
            self.assertEqual(a['mode'], mode)
            for name, go in (('iso', lambda: self.tap('iso')), ('cube', lambda: self.page.mouse.click(*self.ev('(p) => T.cubeSpot(p)', [0, 0, 1]))),
                             ('key', lambda: self.page.keyboard.press('ControlOrMeta+9')), ('fit', lambda: self.tap('fit'))):
                with self.subTest(name + ', ' + mode):
                    self.look(1, -0.4, 0.3)
                    self.ev('() => { viewer.view.half *= 2; T.draw(); }')
                    was = self.state()
                    go()
                    self.wait_look()
                    self.rest()
                    now = self.state()
                    self.assertGreater(abs(now['half'] - was['half']) if name == 'fit' else math.dist(now['q'], was['q']), 0.05)
                    self.same_plane(self.plane(), a)

    def test_keep_z_up_levels_the_view_and_leaves_the_plane(self):
        self.ev('() => { const v = viewer.view, q = v.camera.quaternion; q.premultiply(q.clone().setFromAxisAngle(v.back(), 0.5)); T.draw(); }')
        a = self.plane()
        self.page.check('#zup')
        self.until('() => { T.draw(); return Math.abs(viewer.view.right().z) < 1e-6; }')
        self.same_plane(self.plane(), a)
        cam = self.state()
        self.drag((800, 400), (860, 430))
        self.still(cam)
        self.assertGreater(math.dist(self.plane()['normal'], a['normal']), 0.1)

    def test_locked_a_drag_turns_the_view_and_unlocked_the_plane_again(self):
        self.tap('sec-lock')
        a, cam = self.plane(), self.state()
        self.drag((800, 400), (880, 430))
        self.same_plane(self.plane(), a)
        self.assertGreater(math.dist(self.state()['q'], cam['q']), 0.05)
        self.tap('sec-lock')
        self.assertIn('Drag turns the plane', self.toast(), 'it says what the mouse does now')
        self.drag((800, 400), (880, 430))
        b = self.plane()
        self.assertGreater(math.dist(a['normal'], b['normal']), 0.1)
        self.same_plane(self.memory()['saved'], b)

    def test_marks_hold_the_plane_and_the_view(self):
        self.comment()
        a, cam = self.plane(), self.state()
        self.ev('() => { const v = viewer.view; v.orbit(60, 20); v.pan(40, 40); T.draw(); }')
        self.page.mouse.move(800, 400)
        self.page.mouse.wheel(0, -300)
        self.page.wait_for_timeout(200)
        self.same_plane(self.plane(), a, 1e-9)
        self.still(cam)

    def test_the_grid_moves_with_the_plane(self):
        """Lines across the sheet, clear to see, so a plane that fills the window still shows that it moves."""
        self.square_on()
        lines = """() => { const s = viewer.section, v = viewer.view; const on = T.snap(); s.grid.visible = false; const off = T.snap(); s.grid.visible = true; v.dirty = true;
          const W = v.canvas.width, H = v.canvas.height, out = []; let n = 0;
          for (let i = 0; i < on.length; i += 4) { const d = Math.abs(on[i] - off[i]) + Math.abs(on[i + 1] - off[i + 1]) + Math.abs(on[i + 2] - off[i + 2]) > 12; if (d) n++; out.push(d); }
          const cols = []; for (let x = 0; x < W; x++) { let c = 0; for (let y = 0; y < H; y++) if (out[y * W + x]) c++; if (c > H / 2) cols.push(x); }
          return { n, cols }; }"""
        self.ev('''() => { const s = viewer.section, post = s.known.get([...viewer.parts.leaves.values()].find((l) => l.name.startsWith('Post')));
          viewer.parts.set([...viewer.parts.leaves.values()], 'ghost');       // or its filled cut hides the lines
          const c = post.box.getCenter(new T.V()); viewer.view.target.copy(c.addScaledVector(s.normal, s.distance - s.normal.dot(c))); viewer.view.half /= 3; T.draw(); }''')
        g = self.ev(lines)
        self.assertGreater(len(g['cols']), 4, 'the sheet has its lines')
        gaps, step = [b - a for a, b in zip(g['cols'], g['cols'][1:]) if b - a > 2], self.ev('() => viewer.section.step / viewer.view.mmPerPx()')
        for gap in gaps:
            self.assertAlmostEqual(gap, step, delta=2.1)
        self.ev('() => { viewer.view.orbit(60, 0); T.draw(); }')
        self.assertNotEqual(self.ev(lines)['cols'], g['cols'])
        self.ev('() => { viewer.section.put(viewer.view.camera.quaternion.clone().multiply(viewer.view.camera.quaternion.clone().setFromAxisAngle(new T.V(0, 1, 0), 1.565)), viewer.section.distance); T.draw(); }')
        self.assertLess(self.ev(lines)['n'], 1000, 'so steep that they would run together, they fade')


class AskTest(Cut):
    """Section with no plane yet asks for the part to look inside, and a click on one gives the plane."""

    def make(self):
        two = stl_box(0, 0, 0, 10, 10, 10)
        far = stl_box(0, 60, 0, 10, 70, 10)
        n = (len(two) - 84) // 50 + (len(far) - 84) // 50
        return Made({'a.stl': stl_box(40, 0, 0, 60, 20, 20), 'pair.stl': two[:80] + struct.pack('<I', n) + two[84:] + far[84:]},
                    [{'name': 'A', 'stl': 'a.stl', 'color': RED}, {'name': 'Pair', 'stl': 'pair.stl', 'color': GREEN}])

    def setUp(self):
        super().setUp()
        self.open()
        self.look(0.3, -1, 0.4)

    def asking(self):
        return self.ev('() => [viewer.section.mode, viewer.section.asking, !document.getElementById("secbar").hidden && !!document.getElementById("sec-ask").getClientRects().length, document.getElementById("t-section").getAttribute("aria-pressed")]')

    ASKS, QUIET = ['off', True, True, 'true'], ['off', False, False, 'false']

    def click(self, p, **kw):
        self.page.mouse.click(*self.ev('(p) => T.screen(p)', list(p)), **kw)

    def test_a_click_on_a_part_puts_the_plane_through_it(self):
        plain = self.picture()
        self.tap('t-section')
        self.assertEqual(self.asking(), self.ASKS)
        self.assertEqual(self.page.inner_text('#sec-ask'), 'Click the part you want to look inside')
        self.assertEqual(self.ev('() => getComputedStyle(document.getElementById("secbar")).backgroundColor'), 'rgb(25, 113, 194)', 'hard to miss')
        self.page.wait_for_timeout(6000)
        self.assertEqual(self.asking(), self.ASKS, 'it stays until the click')
        self.assertFalse(self.ev('() => ["sec-lock", "sec-depth-l", "sec-flip", "sec-reset", "sec-slider", "sec-depth"].some((i) => document.getElementById(i).getClientRects().length)'), 'nothing else to press yet')
        self.assertEqual(self.picture(), plain, 'nothing is cut yet')
        self.assertIsNone(self.memory())
        self.click((50, 0, 10))
        p = self.plane()
        self.assertEqual((p['mode'], p['asking'], p['saved']), ('unlocked', False, False))
        self.facing(p)
        self.assertNear(p['distance'], sum(x * y for x, y in zip(p['normal'], (50, 10, 10))), 1e-3, 'through the middle of what was clicked')
        self.assertIn('A', self.ev('() => viewer.section.cuts().cuts'))
        self.assertIn('Drag turns the plane', self.toast())
        self.assertNotEqual(self.picture(), plain)
        self.assertFalse(self.ev('() => !!document.getElementById("sec-ask").getClientRects().length'))

    ABOUT = '() => viewer.section.about.toArray()'

    def test_the_plane_starts_on_the_origin_plane_that_faces_the_person_most(self):
        """Through the part's middle, whatever the view; seen from a corner, where all three are as near, it's upright."""
        for look, n in (((0.3, -1, 0.4), (0, -1, 0)), ((-0.6, 1, 0.7), (0, 1, 0)), ((1, 0.2, 0.3), (1, 0, 0)), ((-1, 0.8, -0.7), (-1, 0, 0)), ((0.2, 0.5, 1), (0, 0, 1)),
                        ((0.2, 0.3, -1), (0, 0, -1)), ((0, 0, 1), (0, 0, 1)), ((1, 1, 1), (0, 1, 0)), ((1, -1, 1), (0, -1, 0)), ((-1, -1.0002, -1), (0, -1, 0))):
            with self.subTest(look):
                self.look(*look)
                self.tap('t-section')
                self.assertTrue(self.ev('() => viewer.section.through([T.leaf("A")])'))
                p = self.plane()
                self.assertNear(p['normal'], n, 1e-6)
                self.assertNear(self.ev(self.ABOUT), (50, 10, 10), 1e-3)
                self.assertNear(p['distance'], sum(a * b for a, b in zip(n, (50, 10, 10))), 1e-3)
                self.assertGreater(self.ev('() => new T.V(0, 1, 0).applyQuaternion(viewer.section.turned).dot(viewer.view.up())'), 0.5, 'its up is the view\'s, as near as an axis is')
                self.tap('t-section')

    def test_it_turns_about_the_middle_of_the_part(self):
        """Also after a push, a flip, a lock and a reload: about the point of the plane nearest to it. A new plane has its own."""
        def turns(x, y):
            at = self.ev('() => viewer.section.level(viewer.section.about).toArray()')
            was = self.plane()['normal']
            self.drag((800, 400), (800 + x, 400 + y))
            p = self.plane()
            self.assertGreater(math.dist(p['normal'], was), 0.1)
            self.assertNear(p['distance'], sum(a * b for a, b in zip(p['normal'], at)), 1e-3)
            self.rest()
            return at
        self.tap('t-section')
        self.click((50, 0, 10))
        self.assertNear(turns(70, 0), (50, 10, 10), 1e-3)
        self.assertNear(turns(-30, 60), (50, 10, 10), 1e-3, 'a second turn too')
        self.ev('() => { const s = viewer.section; s.setDepth(s.depth + 4); }')
        self.assertNear(math.dist(turns(40, 10), (50, 10, 10)), 4, 1e-3, 'pushed 4 mm, it turns about the point next to it')
        self.tap('sec-flip')
        turns(20, 40)
        self.assertNear(self.ev(self.ABOUT), (50, 10, 10), 1e-3)
        self.tap('sec-lock')
        self.reload()
        self.assertNear(self.ev(self.ABOUT), (50, 10, 10), 1e-3)
        self.tap('sec-lock')
        turns(40, 0)
        self.tap('sec-reset')
        self.ev('() => viewer.section.through([T.leaf("Pair")], new T.V(5, 60, 5))')
        self.assertNear(turns(50, 0), (5, 65, 5), 1e-3)

    def test_a_kept_middle_that_is_no_point_is_left_out(self):
        self.ev('() => viewer.section.recall({ on: true, live: { turn: [0, 0, 0, 1], distance: 10, about: [1, "2", 3] } })')
        self.assertEqual(self.ev('() => [viewer.section.mode, viewer.section.about]'), ['unlocked', None])
        self.drag((800, 400), (880, 400))
        self.assertGreater(math.dist(self.plane()['normal'], (0, 0, 1)), 0.1, 'it turns all the same, about the middle of the model')

    def test_a_part_in_pieces_is_cut_where_it_was_clicked(self):
        """Its middle is in the air, so the plane goes through the piece; from the parts list, through the one nearer the person."""
        for y in (0, 60):
            with self.subTest(y):
                self.tap('t-section')
                self.click((5, y, 5))
                p = self.plane()
                self.assertEqual(p['mode'], 'unlocked')
                self.assertNear(self.ev(self.ABOUT), (5, y + 5, 5), 1e-3)
                self.assertNear(p['distance'], -(y + 5), 1e-3)
                self.assertEqual(self.ev('() => viewer.section.cuts().cuts.includes("Pair")'), True)
                self.tap('t-section')
        for side, y in ((-1, 5), (1, 65)):
            with self.subTest(side=side):
                self.look(0.3, side, 0.4)
                self.tap('t-section')
                self.row('Pair').locator('.name').click()
                self.assertNear(self.ev(self.ABOUT), (5, y, 5), 1e-3)
                self.tap('t-section')

    def test_the_part_under_the_pointer_is_lit(self):
        """While it asks, and only then: the part a click would choose is blue."""
        lit = '() => viewer.parts.lit?.path ?? null'
        front = (50, 0, 10)
        spot = self.ev('(p) => T.screen(p)', list(front))
        blue = lambda: (lambda c: c[2] > c[0] + 40)(self.ev('(p) => S.patch(p, 1)', list(front))[0])
        clear = lambda why: (self.until('() => !viewer.parts.lit', timeout=3000), self.assertFalse(blue(), why))
        self.page.mouse.move(*spot)
        self.until('() => !document.getElementById("tip").hidden')
        self.assertIsNone(self.ev(lit), 'not while nothing is asked')
        self.page.keyboard.press('s')
        self.until('() => viewer.parts.lit?.path === "A"')
        self.assertTrue(blue(), 'with the pointer already there')
        self.page.mouse.move(*self.ev('() => T.screen([5, 0, 5])'))
        self.until('() => viewer.parts.lit?.path === "Pair"')
        self.assertFalse(blue(), 'one at a time')
        self.page.mouse.move(*spot)
        self.until('() => viewer.parts.lit?.path === "A"')
        self.ev('() => { viewer.parts.set([T.leaf("A")], "ghost"); T.draw(); }')
        self.until('() => viewer.parts.lit?.path === "A"')
        self.assertGreater(self.ev('() => T.leaf("A").obj.children[0].material.opacity'), 0.4, 'a see-through part shows it too')
        self.ev('() => { viewer.parts.set([T.leaf("A")], "shown"); T.draw(); }')
        self.page.mouse.move(10, 890)
        clear('off the part')
        self.page.mouse.move(*spot)
        self.until('() => viewer.parts.lit?.path === "A"')
        self.page.mouse.down()
        self.page.mouse.move(spot[0] + 30, spot[1], steps=3)
        self.until('() => !viewer.parts.lit')
        self.page.mouse.up()
        self.look(0.3, -1, 0.4)
        self.page.mouse.move(*self.ev('(p) => T.screen(p)', list(front)))
        self.until('() => viewer.parts.lit?.path === "A"')
        self.page.keyboard.press('Escape')
        clear('nothing is asked any more')
        self.page.keyboard.press('s')
        self.until('() => viewer.parts.lit?.path === "A"')
        self.page.mouse.down()
        self.page.mouse.up()
        self.assertEqual(self.plane()['mode'], 'unlocked')
        self.assertIsNone(self.ev(lit), 'chosen')
        self.assertEqual(self.ev('() => T.leaf("A").obj.children[0].material.emissive.getHex()'), 0)

    def test_a_row_of_the_parts_list_answers_too(self):
        self.tap('t-section')
        self.row('A').locator('.name').click()
        p = self.plane()
        self.assertEqual(p['mode'], 'unlocked')
        k = self.ev('() => { const k = viewer.section.known.get(T.leaf("A")); return [k.lo, k.hi]; }')
        self.assertNear(p['distance'], sum(k) / 2, 1e-4, 'through its middle')

    def test_a_hidden_part_answers_nothing(self):
        self.tap('t-section')
        self.ev('() => viewer.parts.set([T.leaf("A"), T.leaf("Pair")], "hidden")')
        self.assertFalse(self.ev('() => viewer.section.through([T.leaf("A")])'))
        self.assertEqual(self.asking(), self.ASKS)

    def test_a_see_through_part_answers_when_nothing_solid_is_there(self):
        self.tap('t-section')
        self.ev('() => { viewer.parts.set([T.leaf("A")], "ghost"); T.draw(); }')
        self.page.mouse.move(*self.ev('() => T.screen([50, 0, 10])'))
        self.until('() => !document.getElementById("tip").hidden')
        self.assertEqual(self.ev('() => [document.getElementById("tip").textContent, viewer.view.canvas.style.cursor]'), ['A', 'pointer'])
        self.click((50, 0, 10))
        p = self.plane()
        self.assertEqual(p['mode'], 'unlocked')
        self.assertNear(p['distance'], sum(x * y for x, y in zip(p['normal'], (50, 10, 10))), 1e-3, 'through the middle of what was clicked')

    def test_the_last_part_in_sight_is_the_answer(self):
        """With one part left there's nothing to ask, as when Section is turned on with only one."""
        self.tap('t-section')
        self.ev('() => viewer.parts.set([T.leaf("A"), T.leaf("Pair")], "hidden")')
        self.assertEqual(self.asking(), self.ASKS, 'nothing to cut: it waits')
        self.ev('() => viewer.parts.set([T.leaf("Pair")], "shown")')
        self.assertEqual(self.asking()[:2], ['unlocked', False])
        self.assertEqual(self.ev('() => viewer.section.cuts().cuts'), ['Pair'])

    def test_a_group_shown_at_once_is_not_one_part(self):
        """A STEP part is drawn, and the page told, while its group is still being shown."""
        self.tap('t-section')
        self.ev('''() => { const p = viewer.parts, all = [T.leaf("A"), T.leaf("Pair")], load = p.load;
          p.set(all, "hidden"); p.load = () => p.changed(); try { p.set(all, "shown"); } finally { p.load = load; } }''')
        self.assertEqual(self.asking(), self.ASKS)

    def test_a_part_that_cannot_be_opened_is_not_counted(self):
        for missing in ({'c.stl': b'no part'}, {}):
            with self.subTest(missing):
                p = self.make()
                files = {f.name: f.read_bytes() for f in p.dir.glob('*.stl')}
                p.close()
                self.with_parts(Made({**files, **missing}, [{'name': 'A', 'stl': 'a.stl'}, {'name': 'Pair', 'stl': 'pair.stl'}, {'name': 'C', 'stl': 'c.stl'}]))
                self.until('() => T.leaf("C").error')
                self.tap('t-section')
                self.assertEqual(self.asking(), self.ASKS)
                self.ev('() => viewer.parts.set([T.leaf("Pair")], "hidden")')
                self.assertEqual(self.ev('() => [viewer.section.asking, viewer.section.cuts().cuts]'), [False, ['A']])
                self.tap('t-section')
                self.tap('t-section')
                self.assertEqual(self.plane()['mode'], 'unlocked', 'nor when Section is turned on')

    def test_the_only_part_in_sight_still_loads(self):
        """The plane waits for it, and doesn't go through the hidden part."""
        pg, held = self.page, []
        pg.route('**/pair.stl*', lambda r: held.append(r) if held is not None else r.continue_())
        pg.reload()
        self.until('() => [...(window.viewer?.parts?.leaves.values() ?? [])].some((l) => l.obj)')
        self.ev(HELPERS)
        self.ev(HELP)
        self.ev('() => viewer.parts.set([T.leaf("A")], "hidden")')
        self.tap('t-section')
        self.assertEqual(self.asking(), self.ASKS)
        late, held = held, None
        for r in late:
            r.continue_()
        self.until('() => !viewer.section.asking')
        self.assertEqual(self.ev('() => viewer.section.cuts().cuts'), ['Pair'])

    def test_a_part_gone_from_the_list_leaves_one(self):
        self.tap('t-section')
        view = self.project.dir / 'view.json'
        d = json.loads(view.read_text())
        view.write_text(json.dumps(dict(d, parts=d['parts'][:1])))
        self.until('() => !viewer.section.asking')
        self.assertEqual(self.ev('() => viewer.section.cuts().cuts'), ['A'])

    def test_measure_turned_on_while_it_asks_keeps_the_name(self):
        self.tap('t-section')
        self.page.mouse.move(*self.ev('() => T.screen([50, 0, 10])'))
        named = '() => !document.getElementById("tip").hidden && viewer.view.canvas.style.cursor === "pointer"'
        self.until(named)
        for on in (True, False):
            self.page.keyboard.press('d')
            self.page.wait_for_timeout(300)
            self.assertEqual(self.ev('() => viewer.measure.on'), on)
            self.assertTrue(self.ev(named), on)

    def test_ways_to_change_your_mind(self):
        for name, go in (('the button', lambda: self.tap('t-section')), ('S', lambda: self.page.keyboard.press('s')), ('Esc', lambda: self.page.keyboard.press('Escape')),
                         ('the cross', lambda: self.tap('sec-close')), ('a comment', lambda: self.tap('t-comment'))):
            with self.subTest(name):
                self.tap('t-section')
                self.assertEqual(self.asking(), self.ASKS)
                go()
                self.assertEqual(self.asking(), self.QUIET)
        self.page.keyboard.press('Escape')
        self.click((50, 0, 10))
        self.assertEqual(self.asking(), self.QUIET, 'a click on a part is only a click again')

    def test_a_click_beside_the_parts_and_a_drag_answer_nothing(self):
        self.tap('t-section')
        self.click((30, 30, 60))
        self.assertEqual(self.asking(), self.ASKS)
        cam = self.state()
        x, y = self.ev('() => T.screen([50, 0, 10])')
        self.drag((x, y), (x + 60, y + 20))
        self.assertEqual(self.asking(), self.ASKS)
        self.assertGreater(math.dist(self.state()['q'], cam['q']), 0.05, 'the drag turned the view')
        self.click((50, 0, 10), button='right')
        self.assertEqual(self.asking(), self.ASKS)

    def test_a_double_click_answers_and_leaves_the_view(self):
        self.tap('t-section')
        cam = self.state()
        x, y = self.ev('() => T.screen([50, 0, 10])')
        self.page.mouse.dblclick(x, y)
        self.page.wait_for_timeout(500)
        self.assertEqual(self.plane()['mode'], 'unlocked')
        self.assertNear(self.state()['target'] + [self.state()['half']], cam['target'] + [cam['half']], 1e-9)
        self.tap('t-section')
        self.tap('t-section')
        self.row('A').locator('.name').dblclick()
        self.page.wait_for_timeout(500)
        self.assertEqual(self.plane()['mode'], 'unlocked')
        self.assertNear(self.state()['target'] + [self.state()['half']], cam['target'] + [cam['half']], 1e-9, 'nor in the parts list')

    def test_a_double_click_right_after_the_answer_still_fits(self):
        """Only the click that answered is left out, not every double-click for a while."""
        at = lambda: self.state()['target'][0]
        for name, answer, twice in (('the view', lambda: self.click((45, 5, 10)), lambda: self.page.mouse.dblclick(*self.ev('() => T.screen([57, 17, 10])'))),
                                    ('the list', lambda: self.row('A').locator('.name').click(), lambda: self.row('Pair').locator('.name').dblclick())):
            with self.subTest(name):
                self.look(0, 0, 1)
                self.tap('fit')
                self.wait_look()
                self.tap('t-section')
                before = at()
                answer()
                twice()
                self.wait_look()
                self.assertGreater(abs(at() - before), 5, 'the view is around the part')
                self.tap('t-section')

    def test_with_measure_on(self):
        self.tap('t-measure')
        self.tap('t-section')
        self.page.mouse.move(*self.ev('() => T.screen([50, 0, 10])'))
        self.until('() => !document.getElementById("tip").hidden')
        self.assertEqual(self.ev('() => [document.getElementById("tip").textContent, viewer.view.canvas.style.cursor, !!viewer.measure.hover]'), ['A', 'pointer', False],
                         'the part to click is named, and Measure points at nothing')
        self.click((50, 0, 10))
        self.assertEqual(self.plane()['mode'], 'unlocked')
        self.page.mouse.move(*self.ev('() => T.screen([50, 18, 20])'))        # its top, behind the plane
        self.until('() => viewer.measure.hover')
        self.assertEqual(self.ev('() => [document.getElementById("tip").hidden, viewer.view.canvas.style.cursor]'), [True, ''], 'and Measure is back')
        self.assertEqual(self.ev('() => viewer.measure.picks.length'), 0, 'the click was for the plane')

    def test_a_saved_plane_comes_back_without_asking(self):
        self.on()
        self.tap('sec-lock')
        self.tap('t-section')
        self.tap('t-section')
        self.assertEqual((self.plane()['mode'], self.plane()['asking']), ('locked', False))
        self.tap('sec-reset')
        self.assertEqual(self.asking(), self.ASKS)
        self.click((50, 0, 10))
        self.assertEqual((self.plane()['mode'], self.plane()['saved']), ('unlocked', False))

    def test_one_part_in_sight_is_not_asked_about(self):
        self.ev('() => viewer.parts.set([T.leaf("Pair")], "hidden")')
        self.tap('t-section')
        p = self.plane()
        self.assertEqual((p['mode'], p['asking']), ('unlocked', False))
        self.assertNear(p['distance'], (p['lo'] + p['hi']) / 2, 1e-4)

    def test_from_the_keyboard_the_plane_comes_at_once(self):
        """A hand on the keyboard has no way to click a part."""
        for id in ('t-section', 'sec-reset'):
            for key in ('Enter', 'Space'):
                with self.subTest(id + ', ' + key):
                    if id == 'sec-reset':
                        self.on()
                    self.page.focus('#' + id)
                    self.page.keyboard.press(key)
                    p = self.plane()
                    self.assertEqual((p['mode'], p['asking']), ('unlocked', False))
                    self.tap('t-section')

    def test_a_reload_forgets_the_question(self):
        self.tap('t-section')
        self.reload()
        self.assertEqual(self.asking(), self.QUIET)


class RodsTest(Cut):
    """Three rods along the axes seen from a corner: their box is far deeper than they are."""

    def make(self):
        return boxes(('X', (0, -1, -1, 100, 1, 1), RED), ('Y', (-1, 0, -1, 1, 100, 1), GREEN), ('Z', (-1, -1, 0, 1, 1, 100), BLUE))

    def test_the_first_plane_goes_through_the_rods(self):
        self.open()
        self.look(1, 1, 1)
        self.on()
        self.assertEqual(self.ev('() => viewer.section.cuts().cuts'), ['Y'])
        self.tap('t-section')

    def test_a_plane_across_the_corner_goes_through_the_rods(self):
        self.open()
        self.cut((1, 1, 1), 50 / math.sqrt(3))
        p = self.plane()
        self.assertNear([p['lo'], p['hi']], [-2 / math.sqrt(3), 102 / math.sqrt(3)], 1e-3)
        self.assertEqual(self.ev('() => viewer.section.cuts().cuts'), ['X', 'Y', 'Z'])


class BoxesTest(Cut):
    """What a cut shows: filled faces, open parts, edge lines, notes. All seen from above (Z)."""

    def make(self):
        return boxes(('A', (0, 0, 80, 20, 20, 100), RED), ('B', (0, 0, 30, 30, 30, 70), GREEN), ('C', (0, 0, 0, 40, 40, 20), BLUE),
                     ('D', (60, 0, 30, 80, 20, 70), GREY, {'hidden': True}), ('E', (60, 40, 30, 80, 60, 70), GREY, {'see_through': True}))

    def setUp(self):
        super().setUp()
        self.open()
        self.look(0, 0, 1)
        self.cut((0, 0, 1), 50)

    def test_the_canvas_has_what_a_cut_is_filled_with(self):
        self.assertTrue(self.ev('() => viewer.view.renderer.getContext().getContextAttributes().stencil'))

    def test_the_cut_face_has_the_parts_color(self):
        self.assertEqual(self.ev('() => [...viewer.section.caps]'), [['B', 'cap']])
        self.assertGreaterEqual(self.share((15, 15, 50), GREEN), 0.6)
        self.assertEqual(self.share((15, 15, 50), '#ffffff'), 0, 'no holes')
        self.assertGreaterEqual(self.share((36, 36, 20), BLUE), 0.6, 'C under it')
        self.assertLess(self.share((5, 25, 50), GREEN), 1, 'the lines show it is a cut')

    def test_the_lines_are_a_screen_pixel_wide_on_a_sharp_screen_too(self):
        runs = """(k) => { const v = viewer.view, g = document.createElement('canvas').getContext('2d'); v.renderer.setPixelRatio(k);
          v.renderer.setSize(v.canvas.clientWidth, v.canvas.clientHeight, false); const [x, y] = T.screen([15, 15, 50]), r = v.canvas.getBoundingClientRect(), n = 60 * k;
          g.canvas.width = n; g.canvas.height = 1; v.dirty = true; T.draw(); g.drawImage(v.canvas, Math.round((x - r.left) * k), Math.round((y - r.top) * k), n, 1, 0, 0, n, 1);
          const d = [...g.getImageData(0, 0, n, 1).data].filter((_, i) => i % 4 === 1), face = d.toSorted((a, b) => a - b)[n >> 1];
          return d.map((c) => c === face ? ' ' : 'x').join('').trim().split(/ +/).slice(1, -1).map((w) => w.length); }"""
        for k in (1, 2):
            with self.subTest(k):
                got = self.ev(runs, k)
                self.assertGreater(len(got), 3)
                self.assertEqual(set(got), {k})

    def test_the_sheet_leaves_the_cut_faces_their_color(self):
        a = self.ev('() => S.patch([15, 15, 50], 9)')
        self.assertEqual(self.ev('() => S.patch([15, 15, 50], 9, false)'), a)

    def test_the_note(self):
        self.comment()
        note = self.save()
        s = note['section']
        self.assertEqual(s, {'normal': [0, 0, 1], 'distance_mm': 50, 'removed': 'the side the normal points to', 'locked': True,
                             'saved': True, 'cuts': ['B', 'E'], 'cut_away': ['A']})
        self.assertEqual(note['parts'], {'shown': ['A', 'B', 'C'], 'see_through': ['E'], 'hidden': ['D']}, 'the states are the list\'s, cut or not')
        self.ev('() => viewer.parts.set([T.leaf("A"), T.leaf("B")], "hidden")')
        self.assertEqual(self.ev('() => viewer.section.cuts()'), {'cuts': ['E'], 'removed': []}, 'no hidden part')
        self.tap('t-section')
        self.comment()
        self.assertNotIn('section', {k for k, v in self.save().items() if v})

    def test_a_note_with_an_unsaved_plane(self):
        self.ev('() => viewer.section.reset(true)')
        self.comment()
        s = self.save()['section']
        self.assertEqual(sorted(s), ['cut_away', 'cuts', 'distance_mm', 'locked', 'normal', 'removed', 'saved'])
        self.assertEqual((s['locked'], s['saved']), (False, False))
        self.assertNear(s['normal'], [0, 0, 1], 1e-4)
        self.assertNear(s['distance_mm'], 50, 0.01)

    def around(self, box, z, off):
        """How strongly the puddle shows this many px outside the middle of each side of a box cut at z."""
        x0, y0, x1, y1 = box
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        return self.ev('(p) => S.puddle(p)', [[[x0, my, z], -off, 0], [[x1, my, z], off, 0], [[mx, y1, z], 0, -off], [[mx, y0, z], 0, off]])

    def test_the_plane_is_a_puddle_around_its_cuts(self):
        """Around each part it cuts, see-through ones too, and nowhere else; it changes as the plane moves."""
        A, B, C, E = (0, 0, 20, 20), (0, 0, 30, 30), (0, 0, 40, 40), (60, 40, 80, 60)
        self.ev('() => { viewer.view.half *= 1.2; T.draw(); }')
        for z, cut, not_cut in ((50, (B, E), ()), (10, (C,), (E,)), (90, (A,), (C, E)), (50, (B, E), ())):
            with self.subTest(z):
                self.ev('(z) => { viewer.section.setDepth(100 - z); T.draw(); }', z)
                for box in cut:
                    self.assertGreater(min(self.around(box, z, 15)), 6, box)
                    self.assertEqual(max(self.around(box, z, 40)), 0, box)
                for box in not_cut:
                    self.assertEqual(max(self.around(box, z, 15)[1:3]), 0, box)
        self.ev('() => viewer.parts.set([T.leaf("E")], "hidden")')
        self.assertEqual(max(self.around(E, 50, 15)), 0, 'not around a hidden part')
        self.assertGreater(min(self.around(B, 50, 15)), 6)

    def test_the_plane_has_a_square_edge_and_a_grid(self):
        """Around the whole model at every depth, the puddle inside it; the lines go on from the puddle's."""
        frame = '() => S.pool(viewer.section.frame)'
        self.look(0, 0, 1)
        self.tap('fit')
        self.wait_look()
        self.ev('() => { viewer.view.half *= 1.2; T.draw(); }')
        was = None
        for z in (50, 10, 90):
            with self.subTest(z):
                self.ev('(z) => { viewer.section.setDepth(100 - z); T.draw(); }', z)
                f, p = self.ev(frame), self.ev('() => S.pool()')
                self.assertTrue(f[0] < p[0] and f[1] < p[1] and f[2] > p[2] and f[3] > p[3], (f, p))
                corners = self.ev("""() => { const m = viewer.section.frame.matrix; return [[-0.5, -0.5], [0.5, 0.5]].map(([x, y]) => new T.V(x, y, 0).applyMatrix4(m).toArray().slice(0, 2)); }""")
                for a, b in zip(was or corners, corners):
                    self.assertNear(a, b, 1e-3, 'the edge keeps its place as the plane moves')
                was = corners
        same = self.ev("""() => { const s = viewer.section, p = new T.V(10, 20, s.distance), a = p.clone().applyMatrix4(s.grid.parent.matrix.clone().invert()), b = p.clone().applyMatrix4(s.frame.matrix.clone().invert());
          const u = s.shape, e = s.edge; return [a.x * u.squares.value + u.from.value.x - b.x * e.squares.value.x - e.from.value.x, a.y * u.squares.value + u.from.value.y - b.y * e.squares.value.y - e.from.value.y]; }""")
        self.assertNear([d - round(d) for d in same], [0, 0], 1e-3, 'one grid')
        self.ev('() => { viewer.section.setDepth(-10); T.draw(); }')
        corners = self.ev("""() => { const m = viewer.section.frame.matrix; return [[-0.5, -0.5], [0.5, 0.5]].map(([x, y]) => new T.V(x, y, 0).applyMatrix4(m).toArray().slice(0, 2)); }""")
        for a, b in zip(was, corners):
            self.assertNear(a, b, 1e-3, 'off the model too')
        self.assertIsNotNone(self.ev(frame))

    # The square edge on the screen: its sides, how much of each is in the view between the panels, and the sides of all of it, as shares of
    # that view; how much of what the view shows of the plane is in it; its place on the plane, whether it's within all of it, and whether it's the same.
    EDGE_SEEN = """() => { T.draw(); const s = viewer.section, c = s.covered, w = viewer.view.width, h = viewer.view.height;
      const one = Math.sqrt((w - c.left - c.right) * (h - c.top - c.bottom)) * viewer.view.mmPerPx(), at = s.sheetMatrix(s.mark, 1), b = s.held.edge, p = s.paper, N = 80;
      const inside = (x, y) => { const q = new T.V(x, y, 0).applyMatrix4(at).project(viewer.view.camera), X = (q.x + 1) / 2 * w, Y = (1 - q.y) / 2 * h; return X > c.left && X < w - c.right && Y > c.top && Y < h - c.bottom; };
      const seen = (e) => { const xs = [], ys = []; let n = 0;
        for (let i = 0; i <= N; i++) for (let j = 0; j <= N; j++) { const x = e.min.x + (e.max.x - e.min.x) * i / N, y = e.min.y + (e.max.y - e.min.y) * j / N; if (inside(x, y)) { n++; xs.push(x); ys.push(y); } }
        return { n, size: n ? [Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys)].map((v) => v / one) : [0, 0] }; };
      const long = (e) => [(e.max.x - e.min.x) / one, (e.max.y - e.min.y) / one], area = (e) => (e.max.x - e.min.x) * (e.max.y - e.min.y);
      const mine = seen(b), all = seen(p);
      return { size: long(b), shown: mine.size, all: long(p), seen: all.n, share: all.n ? mine.n * area(b) / (all.n * area(p)) : 1, is: [b.min.x, b.min.y, b.max.x, b.max.y],
        within: b.min.x >= p.min.x - 1e-6 && b.min.y >= p.min.y - 1e-6 && b.max.x <= p.max.x + 1e-6 && b.max.y <= p.max.y + 1e-6, whole: b.equals(p) }; }"""
    LEAST, MOST = 0.6, 1.5

    def test_the_square_edge_is_neither_small_nor_large_in_the_view(self):
        """At any zoom, in any place and from any side: all of the plane around the model, or halfway between the least and the most, and in the view."""
        full = self.ev(EDGE_AT)
        for d in ((0, 0, 1), (1, -1.2, 0.9), (0.2, -1, 2), (0, -1, 0.2)):
            self.look(*d)
            self.tap('fit')
            self.wait_look()
            self.ev('() => { viewer.view.half *= 2; T.draw(); }')
            self.assertTrue(self.ev(self.EDGE_SEEN)['whole'], 'all of it when it fits')
            for zoom in (2, 4, 10, 50):
                for pan in ((0, 0), (200, -90), (3000, 0)):
                    with self.subTest(d, zoom=zoom, pan=pan):
                        self.ev('([z, p]) => { const v = viewer.view; v.save = [v.target.clone(), v.half]; v.half /= z; v.pan(...p); T.draw(); }', [zoom, pan])
                        got = self.ev(self.EDGE_SEEN)
                        self.ev('() => { const v = viewer.view; v.target.copy(v.save[0]); v.half = v.save[1]; T.draw(); }')
                        self.assertTrue(got['within'], got)
                        if not got['seen']:
                            continue                     # the model is out of the view
                        for side, all_ in zip(got['size'], got['all']):
                            self.assertLess(side, self.MOST + 1e-6, got)
                            self.assertGreater(side, min(all_, self.LEAST) - 1e-6, got)
                        self.assertGreater(min(got['shown']), 0, got)
                        if zoom == 50 and not any(pan):
                            self.assertNear(got['size'], [(self.LEAST + self.MOST) / 2] * 2, 1e-6)
                            self.assertTrue(got['share'] > 0.5 or min(got['shown']) > 0.95 * self.LEAST, got)       # steep: long and thin in the view
        self.assertNear(self.ev(EDGE_AT), full, 1e-6, 'the plane itself is as it was')

    # The steps of a run at which the square edge changed. The pictures in between are left out: they take most of the time.
    MOVES = """([move, n]) => { const s = viewer.section, v = viewer.view, act = { orbit: (a, b) => v.orbit(a, b), pan: (a, b) => v.pan(a, b), zoom: (k) => { v.half /= k; } };
      const out = [], at = () => { s.pour(s.normal, s.distance); const b = s.held.edge; return [b.min.x, b.min.y, b.max.x, b.max.y]; };
      T.draw(); s.puddle.draw = () => {}; let was = at();
      for (let i = 0; i < n; i++) { act[move[0]](...move.slice(1)); const now = at(); if (now.some((c, j) => Math.abs(c - was[j]) > 1e-9)) out.push(i); was = now; }
      delete s.puddle.draw; T.draw(); return out; }"""

    def test_the_square_edge_stays_while_the_view_moves(self):
        """Like an object's: with corners out of the view too, through a turn, a pan or a little zoom."""
        for zoom in (1, 6):
            self.look(0.3, -0.5, 1)
            self.tap('fit')
            self.wait_look()
            self.ev('(z) => { viewer.view.target.set(20, 20, 50); viewer.view.half /= z; T.draw(); }', zoom)
            self.assertEqual(self.ev(self.EDGE_SEEN)['whole'], zoom == 1)
            for name, move in (('a turn', ['orbit', 4, 1]), ('a turn back', ['orbit', -4, -1]), ('a pan', ['pan', 2, -1]), ('a pan back', ['pan', -2, 1]),
                               ('a zoom', ['zoom', 1.01]), ('a zoom back', ['zoom', 1 / 1.01])):
                with self.subTest(name, zoom=zoom):
                    self.assertEqual(self.ev(self.MOVES, [move, 20]), [])

    def test_the_square_edge_changes_now_and_then_in_a_long_zoom(self):
        """In: at the most it goes to halfway. Out: at the least it goes to halfway, and in the end it's whole."""
        self.look(0, 0, 1)
        self.tap('fit')
        self.wait_look()
        self.ev('() => { viewer.view.target.set(20, 20, 50); viewer.view.half *= 1.3; T.draw(); }')
        self.assertTrue(self.ev(self.EDGE_SEEN)['whole'])
        steps = self.ev(self.MOVES, [['zoom', 1.01], 400])        # 53 times
        self.assertTrue(5 <= len(steps) <= 12, steps)
        self.assertGreater(min(b - a for a, b in zip(steps[1:], steps[2:])), 25, steps)
        self.assertFalse(self.ev(self.EDGE_SEEN)['whole'])
        steps = self.ev(self.MOVES, [['zoom', 1 / 1.01], 470])        # past where it began: until then it may stay a part
        self.assertTrue(4 <= len(steps) <= 12, steps)
        self.assertTrue(self.ev(self.EDGE_SEEN)['whole'])

    def test_the_square_edge_comes_along_when_little_of_it_is_left_in_the_view(self):
        self.look(0, 0, 1)
        self.ev('() => { viewer.view.target.set(20, 20, 50); viewer.view.half = 8; T.draw(); }')
        was = self.ev(self.EDGE_SEEN)
        self.ev('() => { viewer.view.target.set(70, 50, 50); T.draw(); }')
        now = self.ev(self.EDGE_SEEN)
        self.assertNotEqual(now['is'], was['is'])
        self.assertGreater(min(now['shown']), 0.5, now)

    def test_the_square_edge_stays_in_the_hand(self):
        """While the plane is moved it changes neither its size nor its place on the plane; it's put right when the move ends."""
        self.look(1, -1.2, 0.9)
        self.ev('() => { viewer.view.target.set(20, 20, 50); viewer.view.half = 8; viewer.section.unlock(); T.draw(); }')
        self.rest()
        got = self.ev("""() => { const s = viewer.section, out = [], at = () => { T.draw(); const b = s.held.edge; out.push([b.min.x, b.min.y, b.max.x, b.max.y].map((v) => v.toFixed(6)).join()); };
          at(); for (let i = 0; i < 20; i++) { s.push(0.5); at(); } s.turn(viewer.view.camera.quaternion.clone().setFromAxisAngle(new T.V(1, 0, 0), 0.2)); at(); return [new Set(out).size, s.loose]; }""")
        self.assertEqual(got, [1, True])

    def test_a_label_a_little_wider_leaves_the_edge(self):
        """The scale's label changes its width with the zoom."""
        self.look(0, 0, 1)
        self.ev('() => { viewer.view.half /= 6; T.draw(); }')
        a = self.ev(self.EDGE_SEEN)['is']
        self.ev('() => { viewer.section.covered.left += 6; }')
        self.assertEqual(self.ev(self.EDGE_SEEN)['is'], a)

    def test_the_plane_never_spins_about_its_own_normal(self):
        """It would cut the same: only its edge and its lines would swing round."""
        spin, tilt = self.ev("""() => { const s = viewer.section, Q = viewer.view.camera.quaternion.constructor, n = s.normal; s.unlock();
          const x = () => new T.V(1, 0, 0).applyQuaternion(s.turned), was = [x(), s.mark];
          s.turn(new Q().setFromAxisAngle(n, 0.7)); const spin = [x().distanceTo(was[0]), s.mark.distanceTo(was[1]), s.normal.distanceTo(n)];
          const q = new Q().setFromAxisAngle(new T.V(0.6, 0.5, 0.6).normalize(), 0.4), to = n.clone().applyQuaternion(q), axis = n.clone().cross(to).normalize(), a = axis.clone();
          a.applyQuaternion(s.turned.invert()); s.turn(q); return [spin, [s.normal.distanceTo(to), a.applyQuaternion(s.turned).distanceTo(axis)]]; }""")
        self.assertNear(spin, [0, 0, 0], 1e-6)
        self.assertNear(tilt, [0, 0], 1e-6, 'a turn goes where it was sent, without the spin in it')

    def test_the_cut_away_half_shows_faintly(self):
        """What the plane takes away is still there to see, barely, and not to click."""
        self.look(0, 0, 1)
        gone = self.ev('() => [...viewer.section.known.values()].filter((k) => k.gone?.some((o) => o.visible)).length')
        self.assertGreater(gone, 0)
        self.look(0, -1, 0.05)
        now = self.ev('(p) => S.patch(p, 5)', [15, 0, 90])       # A, 80 to 100, is above the plane at 50
        for c in now:
            self.assertTrue(200 < min(c) < 253 and c[0] >= c[1], c)
        self.assertIsNone(self.ev('() => { const [x, y] = T.screen([15, 0, 90]), r = viewer.view.canvas.getBoundingClientRect(); return viewer.view.hit(x - r.left, y - r.top)?.leaf.name ?? null; }'))
        self.ev('() => { viewer.section.off(); T.draw(); }')
        self.assertEqual(self.ev('() => { let n = 0; viewer.view.scene.traverse((o) => { if (o.renderOrder === 4) n++; }); return n; }'), 0, 'and leaves with the plane')

    def test_every_cut_in_the_view_is_highlighted(self):
        """Past the square edge too."""
        self.look(0, 0, 1)
        self.tap('fit')
        self.wait_look()
        box = (60, 40, 80, 60)
        before = self.around(box, 50, 15)
        self.assertGreater(min(before), 6)
        self.ev("""() => { const s = viewer.section; const e = s.held.edge, c = e.getCenter(e.min.clone()); e.min.copy(c).subScalar(2); e.max.copy(c).addScalar(2); s.key = null; s.part = () => e; T.draw(); }""")
        self.assertGreater(min(self.around(box, 50, 15)), 6)

    def test_the_grid_has_one_step(self):
        """Chosen when the plane is made, and a line goes through the plane's own point: no zoom, turn, push or reload changes the lines."""
        lines = """() => { T.draw(); const s = viewer.section, to = s.frame.matrix.clone().invert(), e = s.edge;
          const at = (x, y) => { const l = new T.V(x, y, 0).applyMatrix4(s.sheetMatrix(s.mark, 1)).applyMatrix4(to); return [l.x * e.squares.value.x + e.from.value.x, l.y * e.squares.value.y + e.from.value.y]; };
          const o = at(0, 0), u = at(s.step, 0), v = at(0, s.step); return [s.step, o[0] - Math.round(o[0]), o[1] - Math.round(o[1]), u[0] - o[0], v[1] - o[1], s.shape.squares.value * s.step / s.puddle.across]; }"""
        first = self.ev(lines)
        self.assertNear(first[1:], [0, 0, 1, 1, 1], 1e-6)
        for name, move in (('zoomed in', 'viewer.view.half /= 7'), ('zoomed out', 'viewer.view.half *= 30'), ('the view turned', 'viewer.view.orbit(80, 40)'),
                           ('unlocked', 'viewer.section.unlock()'), ('pushed', 'viewer.section.push(9)'), ('flipped', 'viewer.section.flip()'),
                           ('the plane turned', 'viewer.section.turn(viewer.view.camera.quaternion.clone().setFromAxisAngle(new T.V(0.6, 0.8, 0), 0.4))')):
            with self.subTest(name):
                self.ev('() => { %s; }' % move)
                self.assertNear(self.ev(lines), first, 1e-5)

    def test_the_grid_and_the_edge_are_fixed_to_the_plane(self):
        """A spot of the plane keeps its place among the lines, however the plane moves, and its edge stays as it is."""
        self.ev("""() => { const s = viewer.section; s.unlock();
          S.count = (p) => { const l = p.clone().applyMatrix4(s.frame.matrix.clone().invert()), e = s.edge; return [l.x * e.squares.value.x + e.from.value.x, l.y * e.squares.value.y + e.from.value.y]; };
          T.draw(); }""")
        turn, push = self.ev("""() => { const s = viewer.section, v = viewer.view, p = s.sheetMiddle().add(new T.V(7, 3, 0)), was = S.count(p), out = [];
          p.copy(s.sheetMiddle()); const pin = S.count(p);
          s.turn(v.camera.quaternion.clone().setFromAxisAngle(new T.V(1, 0.4, 0).normalize(), 0.5)); T.draw(); out.push(was && [pin, S.count(p)]);
          const q = s.mark.addScaledVector(new T.V(1, 0, 0).applyQuaternion(s.turned), 9), a = S.count(q), n = s.normal, d = s.distance;
          s.push(11); T.draw(); out.push([a, S.count(q.addScaledVector(n, s.distance - d))]);
          s.turn(v.camera.quaternion.clone().setFromAxisAngle(new T.V(0, 1, 0), -0.7)); T.draw();
          return out; }""")
        for what, (was, now) in (('what the plane turns about stays where it is on it', turn), ('pushed', push)):
            self.assertNear([n - b - round(n - b) for n, b in zip(now, was)], [0, 0], 1e-6, what)
        self.ev('() => { viewer.section.refresh(); T.draw(); }')
        edge, mark = self.ev(EDGE_AT), self.ev('() => viewer.section.mark.toArray()')
        self.assertNear(self.ev('() => { viewer.section.lock(); T.draw(); return viewer.section.mark.toArray(); }'), mark, 1e-9, 'locked where it was')
        spot = '() => S.count(viewer.section.mark.addScaledVector(new T.V(0, 1, 0).applyQuaternion(viewer.section.turned), 5))'
        a = self.ev(spot)
        for name, move in (('turned', 'orbit(70, 30)'), ('panned', 'pan(60, -40)'), ('turned back', 'orbit(-120, 20)')):
            self.ev('() => { viewer.view.%s; T.draw(); }' % move)
            off = [n - b for n, b in zip(self.ev(spot), a)]      # whole squares look the same
            self.assertNear([d - round(d) for d in off], [0, 0], 1e-6, f'the view {name}: the plane and its lines stay in the model')
        self.assertEqual(self.ev(EDGE_AT), edge, 'one edge all along')

    def test_the_edge_takes_in_a_cut_that_comes_out_of_it(self):
        small = """() => { const s = viewer.section; s.unlock(); s.paper.min.set(-1, -1); s.paper.max.set(1, 1); viewer.view.dirty = true; T.draw(); return s.paper.max.x - s.paper.min.x; }"""
        self.assertGreater(self.ev(small), 10)

    def test_the_bar_follows_a_moving_plane(self):
        """In the same frame, not when the plane rests; a model too large to measure in each frame waits for that."""
        turn = """(slow) => { const s = viewer.section, d = document.getElementById('sec-depth'), was = d.value; if (slow) s.took = 1000;
          s.turn(viewer.view.camera.quaternion.clone().setFromAxisAngle(new T.V(0.6, 0.8, 0), 0.3)); T.draw(); return [was, d.value, s.loose]; }"""
        was, now, moving = self.ev(turn, False)
        self.assertTrue(moving)
        self.assertNotEqual(now, was)
        self.assertAlmostEqual(float(now), self.ev('() => viewer.section.depth'), 1)
        self.rest()
        self.assertEqual(self.page.input_value('#sec-depth'), now, 'nothing to put right at rest')
        was, now, _ = self.ev(turn, True)
        self.assertEqual(now, was)
        self.rest()
        self.assertNotEqual(self.page.input_value('#sec-depth'), was)

    def test_the_border_is_whole_and_wider_when_locked(self):
        got = {}
        for mode in ('locked', 'unlocked'):
            if mode == 'unlocked':
                self.tap('sec-lock')
            self.assertEqual(self.plane()['mode'], mode)
            got[mode] = self.ev("""() => { let line = 0; const n = 100, rows = [];
              for (let dx = 22; dx < 34; dx++) rows.push(S.puddle(Array.from({ length: n }, (_, i) => [[80, 42 + 16 * i / n, 50], dx, 0])));      // E's right side, with nothing under it
              const wide = [];
              for (let i = 0; i < n; i++) { const on = rows.filter((q) => q[i] > 200).length; if (on) { line++; wide.push(on); } }
              return [line / n, Math.max(...wide), rows.reduce((a, q) => a + q.reduce((b, v) => b + v, 0), 0)]; }""")
        self.assertGreater(got['locked'][0], 0.95)
        self.assertGreater(got['unlocked'][0], 0.95, 'no breaks')
        self.assertTrue(got['locked'][1] <= 2 and got['unlocked'][1] <= 2, got)
        self.assertGreater(got['locked'][2], 1.15 * got['unlocked'][2], got)

    def test_the_border_is_smooth(self):
        """Its outer side fades out, and it goes round a dent in the cut instead of into its corner."""
        for mode in ('locked', 'unlocked'):
            if mode == 'unlocked':
                self.tap('sec-lock')
            fades = self.ev("""() => { let sum = 0, most = 0; const n = 60;      // round E's corner, the way out
              for (let i = 0; i < n; i++) { const a = Math.PI / 2 * i / n, row = S.puddle(Array.from({ length: 60 }, (_, j) => [[80, 60, 50], (20 + j / 4) * Math.cos(a), -(20 + j / 4) * Math.sin(a)]));
                sum += row.filter((q) => q > 0).at(-1); most = Math.max(most, ...row); }
              return sum / n / most; }""")
            self.assertLess(fades, 0.5, mode)
        self.with_parts(boxes(('Slab', (0, 0, 0, 100, 20, 100), RED), ('Post', (0, 0, 0, 20, 100, 100), BLUE)))
        self.look(0, 0, 1)
        self.on()
        self.ev('() => { viewer.section.setDepth(50); T.draw(); }')
        near, far = self.ev('() => S.puddle([[[20, 20, 50], 31, -31], [[20, 20, 50], 38, -38]])')
        self.assertTrue(near > 6 and far == 0, (near, far))

    def test_the_puddle_fills_the_view_inside_a_cut(self):
        """Zoomed in, panned or turned, the grid is there and stays on the model."""
        self.ev('() => viewer.parts.set([...viewer.parts.leaves.values()], "ghost")')
        for d in ((0, 0, 1), (1, -1.2, 0.9), (0.2, -1, 2)):
            for zoom in (1, 5, 40):
                for dx in (0, 150):
                    with self.subTest(d, zoom=zoom, dx=dx):
                        self.look(*d)
                        self.tap('fit')
                        self.wait_look()
                        self.ev("""([z, dx]) => { const v = viewer.view; v.target.set(15, 15, 50); v.half /= z; v.pan(dx, 0); viewer.section.held = null; T.draw(); }""", [zoom, dx])
                        if zoom == 40:
                            p, f = self.ev('() => S.pool()'), self.ev('() => S.pool(viewer.section.frame)')
                            self.assertTrue(p[0] < f[0] + 3 and p[1] < f[1] + 3 and p[2] > f[2] - 3 and p[3] > f[3] - 3, (p, f))
        self.look(0, 0, 1)
        grid = """() => { T.draw(); const s = viewer.section, u = s.shape, at = new T.V(10, 20, s.distance).applyMatrix4(s.sheet.matrix.clone().invert());
          return [at.x * u.squares.value + u.from.value.x, at.y * u.squares.value + u.from.value.y]; }"""
        self.ev('() => { viewer.view.target.set(15, 15, 50); viewer.view.half = 20; T.draw(); }')
        a = self.ev(grid)
        self.ev('() => { viewer.view.pan(170, 90); T.draw(); }')
        self.assertNear([d - round(d) for d in (x - y for x, y in zip(self.ev(grid), a))], [0, 0], 1e-3, 'a pan moves the puddle, not its lines')
        for x in (4e5, -4e5):            # the graphics card's numbers have seven digits
            self.ev('(x) => { const s = viewer.section; s.put(s.turned, s.distance, new T.V(x, x, s.distance)); s.refresh(); T.draw(); }', x)
            got = self.ev('() => [viewer.section.shape, viewer.section.edge].flatMap((u) => u.from.value.toArray())')
            self.assertTrue(all(0 <= v < 1 for v in got), got)

    def test_every_move_of_the_view_draws_the_plane_for_it(self):
        """A pan or a turn that changes nothing else in the scene still puts the edge and the puddle where they belong now."""
        self.look(0.3, -1, 0.8)
        self.ev('() => { viewer.view.half /= 6; T.draw(); }')
        where = '() => { const s = viewer.section; return [...s.frame.matrix.elements, ...s.sheet.matrix.elements]; }'
        frames = '() => new Promise((ok) => requestAnimationFrame(() => requestAnimationFrame(() => requestAnimationFrame(ok))))'
        for lock in (False, True):
            if lock:
                self.tap('sec-lock')
            for name, move in (('a pan', 'pan(37, 23)'), ('a small pan', 'pan(3, 2)'), ('a turn', 'orbit(9, 4)')):
                with self.subTest(name, locked=lock):
                    self.rest()
                    self.ev(frames)
                    before = self.ev(where)
                    self.ev('() => { viewer.view.%s; }' % move)
                    self.ev(frames)
                    got = self.ev(where)
                    self.assertNotEqual(got, before)
                    self.ev('() => { viewer.view.dirty = true; T.draw(); }')
                    self.assertNear(got, self.ev(where), 1e-9)

    def test_a_plane_that_cuts_nothing_highlights_nothing(self):
        """Its edge and its grid still show where it is."""
        self.ev('() => { viewer.view.half *= 1.2; viewer.section.unlock(); }')
        for depth in (-10, 110):         # over A's top, under C
            with self.subTest(depth):
                self.ev('(d) => { viewer.section.setDepth(d); T.draw(); }', depth)
                self.assertIsNone(self.ev('() => S.pool()'))
                self.assertEqual(self.ev('() => { const p = viewer.section.puddle, was = p.key; viewer.section.setDepth(viewer.section.depth + 1); T.draw(); return p.key === was; }'), True, 'nothing is worked out for it')
                self.assertIsNotNone(self.ev('() => S.pool(viewer.section.frame)'))

    def test_the_puddle_leaves_the_views_drawing_as_it_was(self):
        got = self.ev("""() => { const r = viewer.view.renderer, c = new r.getClearColor.constructor(); void c;
          const color = viewer.section.shape.color.value.clone(), was = [r.getRenderTarget(), r.getClearColor(color).getHex(), r.getClearAlpha()].join();
          viewer.section.setDepth(33); T.draw(); return [was, [r.getRenderTarget(), r.getClearColor(color).getHex(), r.getClearAlpha()].join()]; }""")
        self.assertEqual(got[0], got[1])

    def test_the_thinnest_wall_has_its_puddle(self):
        """Thinner than a pixel, wherever the plane cuts it, and as wide around it as around any other."""
        self.with_parts(boxes(('Pin', (50, 50, 0, 50.01, 50.01, 100), RED), ('Base', (0, 0, -10, 100, 100, 0), BLUE)))
        self.look(0, 0, 1)
        self.on()
        for z in range(5, 95, 9):
            with self.subTest(z):
                self.ev('(z) => { viewer.section.setDepth(100 - z - 0.123); T.draw(); }', z)
                l, t, r, b = self.ev('() => S.pool()')
                self.assertTrue(48 < r - l < 66 and 48 < b - t < 66, (l, t, r, b))

    def test_nothing_new_is_drawn_for_a_plane_that_stays(self):
        """The puddle is made once for each place of the plane, and anew when a part changes."""
        got = self.ev("""() => { const p = viewer.section.puddle, keys = []; const take = () => { viewer.view.dirty = true; T.draw(); keys.push(p.key); };
          take(); take(); viewer.section.setDepth(33); take(); viewer.parts.set([T.leaf('E')], 'hidden'); take(); return keys; }""")
        self.assertEqual([got[0] == got[1], got[1] == got[2], got[2] == got[3]], [True, False, False])

    def test_hidden_parts_dont_count_and_see_through_ones_do(self):
        self.assertNear([self.plane()['lo'], self.plane()['hi']], [0, 100], 1e-4)
        self.ev('() => viewer.parts.set([T.leaf("A"), T.leaf("B")], "hidden")')
        self.until('() => { T.draw(); return Math.abs(viewer.section.hi - 70) < 1e-4; }')      # E, see-through, is the tallest left
        self.assertEqual(self.ev('() => viewer.section.cuts()'), {'cuts': ['E'], 'removed': []})
        self.assertNear(float(self.page.input_value('#sec-depth')), 20, 0.01, 'the bar counts from there')
        self.ev('() => viewer.parts.set([T.leaf("E")], "hidden")')
        self.until('() => { T.draw(); return Math.abs(viewer.section.hi - 20) < 1e-4; }')
        self.assertEqual(self.ev('() => viewer.section.cuts()'), {'cuts': [], 'removed': []})

    def test_hide_show_and_color(self):
        a = self.plane()
        self.ev('() => viewer.parts.set([T.leaf("B")], "hidden")')
        self.assertEqual(self.ev('() => { T.draw(); return [...viewer.section.caps.keys()]; }'), [])
        self.assertGreaterEqual(self.share((15, 15, 20), BLUE), 0.6, 'C shows where B was')
        self.ev('() => viewer.parts.set([T.leaf("B")], "shown")')
        self.assertGreaterEqual(self.share((15, 15, 50), GREEN), 0.6)
        self.same_plane(self.plane(), a)
        view = json.loads((self.project.dir / 'view.json').read_text())
        view['parts'][1]['color'] = BLUE
        self.project.touch('view.json', json.dumps(view))
        self.until('() => T.leaf("B").color === 0x3060d0')
        self.assertGreaterEqual(self.share((15, 15, 50), BLUE), 0.6, 'the cut face takes the new color')

    def test_a_part_shown_after_the_cut_is_cut(self):
        self.ev('() => viewer.parts.set([T.leaf("D")], "shown")')
        self.until('() => T.leaf("D").obj')
        self.assertGreaterEqual(self.share((70, 10, 50), GREY), 0.6)
        self.assertEqual(self.ev('() => viewer.section.cuts()'), {'cuts': ['B', 'D', 'E'], 'removed': ['A']})

    def test_a_new_version_of_a_part_is_cut(self):
        a = self.plane()
        old, had = self.ev('() => { T.draw(); return [T.leaf("B").obj.uuid, S.things()]; }')
        self.assertEqual(had[0], 6)
        self.project.touch('p1.stl', stl_box(0, 0, 30, 50, 30, 60))
        self.until('(u) => T.leaf("B").obj && T.leaf("B").obj.uuid !== u', old)
        self.assertGreaterEqual(self.share((45, 15, 50), GREEN), 0.6)
        self.assertEqual(self.ev('() => { T.draw(); return S.things(); }'), had, 'the old one left nothing behind')
        self.same_plane(self.plane(), a)
        self.assertNear(self.memory()['saved']['distance'], 50, 1e-6)

    def test_a_part_that_is_gone_leaves_nothing_behind(self):
        """A is the tallest one; without it the model ends at 70."""
        self.cut((0, 0, 1), 90)
        self.assertEqual(self.ev('() => S.things()[0]'), 10, 'the plane and its square edge, and four for each part cut so far')
        view = json.loads((self.project.dir / 'view.json').read_text())
        view['parts'].pop(0)
        self.project.touch('view.json', json.dumps(view))
        self.until('() => !viewer.parts.leaves.has("A")')
        self.until('() => { T.draw(); return Math.abs(viewer.section.hi - 70) < 1e-4; }')
        self.assertEqual(self.ev('() => [S.things()[0], [...viewer.section.known.keys()].map((l) => l.name)]'), [6, ['B', 'C', 'E']])
        self.assertEqual(self.ev('() => S.things()[1] === [...viewer.section.known.values()].filter((k) => k.gone).length * 2'), True, 'and nothing of what the plane took of it')

    def test_a_pick_leaves_the_parts_materials_as_they_were(self):
        sides = '() => viewer.view.solids().map((s) => s.material.side)'
        a = self.ev(sides)
        self.assertEqual(self.ev('() => S.hit([15, 15, 50])')['path'], 'B')
        self.assertEqual(self.ev(sides), a)

    def test_a_see_through_part_is_cut_and_not_filled(self):
        self.assertNotIn('E', self.ev('() => [...viewer.section.caps.keys()]'))
        self.assertIn('E', self.ev('() => viewer.section.cuts().cuts'))
        self.assertIsNotNone(self.ev('() => T.leaf("E").obj.children[0].material.clippingPlanes'))
        self.assertLess(self.share((70, 50, 50), GREY), 0.1, 'no filled face, only its see-through skin')
        self.ev('() => { viewer.parts.set([T.leaf("B")], "ghost"); T.draw(); }')
        self.assertEqual(self.ev('() => [...viewer.section.caps.keys()]'), [])

    def test_every_part_hidden(self):
        a = self.plane()
        self.ev('() => viewer.parts.set([...viewer.parts.leaves.values()], "hidden")')
        self.until('() => document.getElementById("sec-slider").disabled')
        self.assertTrue(self.page.is_disabled('#sec-depth'))
        self.assertEqual(self.page.get_attribute('#sec-slider', 'title'), 'Every part is hidden')
        self.ev('() => viewer.parts.set([T.leaf("B")], "shown")')
        self.until('() => !document.getElementById("sec-slider").disabled')
        self.same_plane(self.plane(), a)
        self.ev('() => viewer.parts.set([...viewer.parts.leaves.values()], "hidden")')
        self.look(1, 0, 0)
        self.tap('sec-reset')
        p = self.plane()
        self.assertNear(p['normal'] + [p['lo'], p['hi'], p['distance']], [1, 0, 0, 0, 80, 70], 1e-3, 'nothing is at the middle, 40: a new plane goes through the middle of the piece nearer the person')

    def test_everything_cut_away(self):
        a = self.plane()
        self.ev('() => viewer.parts.set([T.leaf("B"), T.leaf("C"), T.leaf("E")], "hidden")')
        self.rest()
        self.assertEqual(self.ev('() => viewer.section.cuts()'), {'cuts': [], 'removed': ['A']})
        self.same_plane(self.plane(), a, msg='the plane stays where it is')

    def test_picking_on_a_cut(self):
        h = self.ev('() => S.hit([15, 15, 50])')
        self.assertEqual((h['path'], h['tri']), ('B', None))
        self.assertNear(h['point'], [15, 15, 50], 0.2)
        self.assertEqual(self.ev('() => S.hit([35, 35, 20])')['path'], 'C')
        self.assertIsNone(self.ev('() => S.hit([100, 100, 0])'))
        self.assertEqual(self.ev('() => S.drawn([10, 10, 50])'), 'B', 'A was over it')
        self.assertEqual(self.ev('() => S.drawn([35, 35, 20])'), 'C')
        self.assertIsNone(self.ev('() => S.drawn([100, 100, 0])'))
        self.ev('() => viewer.section.off()')
        self.assertEqual([self.ev('() => S.hit([10, 10, 100])')['path'], self.ev('() => S.drawn([10, 10, 100])')], ['A', 'A'])

    def test_picking_from_the_side_and_below(self):
        self.look(0.4, -1, 0.5)
        self.assertEqual(self.ev('() => S.hit([15, 0, 40])')['path'], 'B')
        self.assertEqual(self.ev('() => S.hit([15, 15, 50])')['path'], 'B')
        self.assertIsNotNone(self.ev('() => S.hit([15, 0, 40])')['tri'])
        self.look(0, 0, -1)
        self.assertEqual(self.ev('() => S.hit([10, 10, 0])')['path'], 'C')
        self.ev('() => viewer.parts.set([T.leaf("C")], "hidden")')
        self.assertNear(self.ev('() => S.hit([10, 10, 30])')['point'], [10, 10, 30], 0.3)

    def test_a_mark_on_a_cut_names_the_cut_part(self):
        self.comment(mark=False)
        self.mark_at((10, 10, 50))
        note = self.save()
        words = json.dumps(note['marks'])
        self.assertIn('"B"', words)
        self.assertNotIn('"A"', words, 'the removed part is on no mark')

    def test_the_mouse_on_a_cut(self):
        pg = self.page
        x, y = self.ev('() => T.screen([10, 10, 50])')
        pg.mouse.move(x, y)
        pg.mouse.move(x + 1, y)
        self.until('() => document.getElementById("tip") && !document.getElementById("tip").hidden')
        self.assertIn('B', pg.inner_text('#tip'))
        pg.mouse.click(x, y, button='right')
        self.assertIn('Hide', self.ev('() => [...document.querySelectorAll(".menu button")].map((b) => b.textContent)'))
        pg.get_by_role('menuitem', name='Isolate', exact=True).click()
        self.assertEqual(self.ev('() => ["A", "B", "C"].map((n) => T.leaf(n).state)'), ['hidden', 'shown', 'hidden'])
        self.assertGreaterEqual(self.share((15, 15, 50), GREEN), 0.6)

    def test_the_tip_of_a_mouse_at_rest_follows_the_cut(self):
        pg = self.page
        x, y = self.ev('() => T.screen([10, 10, 50])')
        pg.mouse.move(x, y)
        pg.mouse.move(x + 1, y)
        says = '(n) => { const e = document.getElementById("tip"); return !e.hidden && e.textContent.includes(n); }'
        self.until(says, arg='B')
        for do in ('flip', 'flip', 'off', 'start'):
            with self.subTest(do=do):
                self.ev('(f) => { viewer.section[f](true); T.draw(); }', do)
                path = self.ev('([x, y]) => { const r = viewer.view.canvas.getBoundingClientRect(); return viewer.view.hit(x - r.left, y - r.top)?.leaf.path ?? null; }', [x + 1, y])
                if path:
                    self.until(says, arg=path)
                else:
                    self.until('() => document.getElementById("tip").hidden')

    def test_a_double_click_on_a_cut_fits_that_part(self):
        x, y = self.ev('() => T.screen([10, 10, 50])')
        self.page.mouse.dblclick(x, y)
        self.until('() => Math.abs(viewer.view.target.x - 15) < 1 && !viewer.view.look')
        self.assertNear(self.ev('() => viewer.view.target.toArray()'), [15, 15, 50], 1, 'the whole of B, not A that was over it')
        self.assertEqual(self.plane()['mode'], 'locked')

    def test_a_cut_change_drops_undone_marks(self):
        """Undo brings marks back only onto the picture they were drawn on."""
        self.ev('() => { window.moves = 0; const n = viewer.notes, f = n.viewMoved; n.viewMoved = function () { window.moves++; return f.call(this); }; }')
        self.comment(mark=False)
        for name, js in (('flip', 'flip()'), ('depth', 'setDepth(20)'), ('off', 'toggle()'), ('on', 'toggle()'), ('reset', 'reset()')):
            with self.subTest(name):
                self.assertGreater(self.ev('() => { const m = window.moves; viewer.section.%s; return window.moves - m; }' % js), 0)
        n = self.ev('() => { viewer.section.unlock(); T.draw(); const m = window.moves; viewer.view.orbit(40, 10); T.draw(); return window.moves - m; }')
        self.assertGreater(n, 0, 'the plane turned and the view stayed')

    def test_a_deleted_mark_comes_back_only_on_its_own_picture(self):
        pg = self.page
        count = '() => viewer.notes.marks.length'
        self.rest()
        self.comment(mark=False)
        steps = (('nothing changed', '() => {}', 1), ('flip', '() => { viewer.section.flip(); }', 0),
                 ('a part hidden', '() => { viewer.parts.set([T.leaf("C")], "hidden"); }', 0),
                 ('the plane turned', '() => { const s = viewer.section; s.unlock(); viewer.view.orbit(30, 10); T.draw(); }', 0))
        for name, js, want in steps:
            with self.subTest(name):
                self.mark((0.86, 0.3, 0.94, 0.4))
                l, t, w, h = self.ev('() => { const r = viewer.notes.svg.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }')
                pg.mouse.click(l + 0.86 * w, t + 0.35 * h)          # on its edge: picked
                pg.keyboard.press('Delete')
                self.assertEqual(self.ev(count), 0)
                self.assertFalse(self.ev('() => viewer.view.locked'))
                self.ev(js)
                self.ev('() => T.draw()')
                pg.keyboard.press('ControlOrMeta+z')
                self.assertEqual(self.ev(count), want)
                if want:
                    self.mark((0.86, 0.5, 0.94, 0.6))      # leaves one mark picked, to start the next step clean
                    self.ev('() => { const n = viewer.notes; n.marks = []; n.history = []; n.sel = null; n.draw(); }')

    def test_marks_lock_each_control(self):
        pg = self.page
        self.tap('sec-lock')                       # unlocked: the mouse has the plane
        self.comment()
        a, m = self.plane(), self.ev('() => JSON.stringify(viewer.section.memory(true))')
        said = lambda: self.ev('(w) => [...document.querySelectorAll("body *")].some((e) => !e.children.length && e.getClientRects().length && e.textContent.includes(w))', LOCKED_WORDS)
        for id in ('t-section', 'sec-lock', 'sec-flip', 'sec-reset', 'sec-slider', 'sec-depth'):
            with self.subTest(id):
                self.ev('() => { const n = viewer.notes; n.unglow(); n.msg.textContent = ""; for (const e of document.querySelectorAll(".bubble, #tip")) e.hidden = true; }')
                x, y = self.ev('(id) => { const r = document.getElementById(id).getBoundingClientRect(); return [r.left + r.width * 0.3, r.top + r.height / 2]; }', id)
                pg.mouse.click(x, y)
                self.assertTrue(said(), 'it says why')
                self.assertEqual(self.plane(), a)
                self.assertEqual(self.ev('() => JSON.stringify(viewer.section.memory(true))'), m)
        for id, value in (('sec-slider', '900'), ('sec-depth', '3')):
            with self.subTest(id + ' set'):
                self.ev("([id, v]) => { const e = document.getElementById(id); e.value = v; for (const t of ['input', 'change']) e.dispatchEvent(new Event(t, { bubbles: true })); }", [id, value])
                self.assertEqual(self.plane(), a)
        self.assertNear(float(pg.input_value('#sec-depth')), a['depth'], 0.01)
        self.assertNear(float(pg.input_value('#sec-slider')), self.ev('() => viewer.section.slider * 1000'), 1)
        self.ev('() => { const v = viewer.view; v.orbit(60, 20); v.pan(20, 20); v.wheel(new WheelEvent("wheel", { deltaY: 200, clientX: 800, clientY: 400 })); }')
        self.assertEqual(self.plane(), a, 'a hand on the plane neither')

    def test_marks_lock_the_cut(self):
        pg = self.page
        self.comment(mark=False)
        self.tap('sec-lock')
        self.assertEqual(self.plane()['mode'], 'unlocked', 'before the first mark the cut works')
        self.tap('sec-lock')
        self.mark((0.86, 0.3, 0.94, 0.4))
        a, m = self.plane(), self.ev('() => JSON.stringify(viewer.section.memory(true))')
        for q in ('#t-section', '#secbar'):
            self.assertIn('locked', pg.get_attribute(q, 'class').split())
            self.assertLess(float(self.ev('(q) => getComputedStyle(document.querySelector(q)).opacity', q)), 0.5, 'and looks it')
        for id in ('t-section', 'sec-lock', 'sec-flip', 'sec-reset'):
            with self.subTest(id):
                self.ev('() => { const n = viewer.notes; n.unglow(); n.msg.textContent = ""; }')
                self.assertNotIn(LOCKED_WORDS, pg.inner_text('body'))
                pg.click('#' + id, force=True)
                self.assertEqual(self.plane(), a)
                self.assertIn(LOCKED_WORDS, pg.inner_text('body'))
                self.assertEqual(pg.get_attribute('#' + id, 'title'), LOCKED_WORDS)
        self.ev('''() => { const e = document.getElementById('sec-slider'); e.value = 900; e.dispatchEvent(new Event('input', { bubbles: true }));
          const d = document.getElementById('sec-depth'); d.value = 3; d.dispatchEvent(new Event('input')); d.dispatchEvent(new Event('change')); }''')
        self.ev('() => { const n = viewer.notes; n.unglow(); n.msg.textContent = ""; }')
        pg.keyboard.press('s')
        self.assertIn(LOCKED_WORDS, pg.inner_text('#annotate'), 'S says why nothing happens')
        self.assertEqual(self.plane(), a)
        self.assertEqual(self.ev('() => JSON.stringify(viewer.section.memory(true))'), m)
        self.assertNear(float(pg.input_value('#sec-depth')), a['depth'], 0.01)
        self.ev('() => { const n = viewer.notes; n.unglow(); n.msg.textContent = ""; }')
        pg.focus('#sec-lock')
        pg.keyboard.press('Enter')
        self.assertEqual(self.plane(), a)
        self.assertIn(LOCKED_WORDS, pg.inner_text('#annotate'), 'a key on a control says why nothing happens')

    def test_turning_it_on_and_off_leaves_nothing_behind(self):
        for _ in range(4):
            self.ev('() => { viewer.section.toggle(true); T.draw(); }')
        self.ev('() => { viewer.section.off(); T.draw(); }')
        self.assertEqual(self.ev('() => [viewer.section.known.size, viewer.section.group.children.length, viewer.section.group.visible]'), [0, 2, False])
        self.assertEqual(self.ev('() => [...viewer.parts.leaves.values()].flatMap((l) => l.obj?.children ?? []).filter((o) => o.material.clippingPlanes).length'), 0)
        held = '() => viewer.view.renderer.info.memory.geometries'
        a = self.ev(held)
        for _ in range(3):
            self.ev('() => { viewer.section.start(true); T.draw(); viewer.section.off(); T.draw(); }')
        self.assertEqual(self.ev(held), a, "nor in the graphics card's memory")

    def test_a_change_taken_before_the_frame_is_not_lost(self):
        """A part hidden, and the plane's rest asked for before the next frame: the frame still tells the bar."""
        self.ev('() => { viewer.section.unlock(); T.draw(); }')
        self.rest()
        got = self.ev('''() => { const s = viewer.section, all = [...viewer.parts.leaves.values()], show = s.onShow; let told = 0;
          s.onShow = () => { told++; show?.(); };
          all[0].state = 'hidden'; s.look(); s.look(); told = 0; T.draw(); s.onShow = show; return told; }''')
        self.assertGreater(got, 0)


class MovingTest(Cut):
    """A part on a joint, cut: it moves through a plane that stays."""

    def make(self):
        return Made({'box.stl': stl_box(0, 0, 0, 40, 40, 10), 'lift.stl': stl_box(0, 0, 0, 20, 20, 30)},
                    [{'name': 'Box', 'stl': 'box.stl', 'color': BLUE}, {'name': 'Lift', 'stl': 'lift.stl', 'color': GREEN}],
                    joints=[{'name': 'lift', 'kind': 'prismatic', 'parent': '', 'axis': [0, 0, 1], 'pivot': [0, 0, 0], 'by': 'up', 'driving': True,
                             'curve': [[0, 0], [60, 60]]}],
                    moving={'Lift': {'joint': 'lift', 'grip': 'up'}},
                    drivers={'up': {'min': 0, 'max': 60, 'step': 1, 'value': 0, 'joint': 'lift', 'rebuild': False}})

    def setUp(self):
        super().setUp()
        self.open()
        self.look(0.3, -1, 0.9)
        self.cut((0, 0, 1), 25)

    def test_the_cut_follows_the_pose(self):
        a = self.plane()
        self.assertEqual(self.ev('() => viewer.section.cuts()'), {'cuts': ['Lift'], 'removed': []})
        self.assertGreaterEqual(self.share((10, 10, 25), GREEN, n=5), 0.6)
        self.ev('() => viewer.custom.slide("up", 40, true)')
        self.until('() => { T.draw(); return viewer.section.cuts().removed.length === 1; }')
        self.assertEqual(self.ev('() => [...viewer.section.caps.keys()]'), [])
        self.same_plane(self.plane(), a)
        self.until('() => Math.abs(viewer.section.hi - 70) < 0.01')
        box = self.ev('() => { const b = viewer.view.visibleBox(), c = b.getCenter(new T.V()); return [...c.toArray(), 1.1 * b.getSize(new T.V()).length()]; }')
        self.assertNear(self.ev('() => [...viewer.section.middle.toArray(), viewer.section.size]'), box, 0.01, 'the outline is around the parts as they are now')
        self.ev('() => viewer.custom.slide("up", 10, true)')
        self.until('() => { T.draw(); return viewer.section.cuts().cuts.length === 1; }')
        self.assertGreaterEqual(self.share((10, 10, 25), GREEN, n=5), 0.6)

    def test_a_part_moves_by_hand_while_the_mouse_has_no_plane(self):
        (x, y), (x2, y2) = self.ev('() => [T.screen([10, 0, 18]), T.screen([10, 0, 26])]')
        up = lambda: self.ev('() => viewer.parts.values.up || 0')
        self.ev('() => viewer.section.unlock()')
        self.drag((x, y), (x2, y2))
        self.assertEqual(up(), 0, 'the drag turned the plane')
        self.cut((0, 0, 1), 25)
        self.assertEqual(self.plane()['mode'], 'locked')
        self.drag((x, y), (x2, y2))
        self.assertGreater(up(), 5)

    def test_a_dragged_part_stays_where_it_was_left(self):
        """This project has nothing to customize, so no slider holds the value: the page does."""
        x, y = self.ev('() => T.screen([10, 0, 18])')
        x2, y2 = self.ev('() => T.screen([10, 0, 26])')
        self.drag((x, y), (x2, y2))
        up = self.ev('() => viewer.parts.values.up')
        self.assertGreater(up, 5)
        polls = self.ev('() => { const c = viewer.custom, f = c.posed; window.polls = 0; c.posed = function () { window.polls++; return f.call(this); }; return window.polls; }')
        self.ev('() => viewer.custom.take({ ...viewer.custom.status })')
        self.assertGreater(self.ev('() => window.polls'), polls)
        self.assertEqual(self.ev('() => viewer.parts.values.up'), up, 'after news from the server')
        view = self.project.dir / 'view.json'
        self.project.touch('view.json', view.read_text().replace('"Made"', '"Named again"').encode())
        self.until('() => document.title.includes("Named again")')
        self.assertEqual(self.ev('() => viewer.parts.values.up'), up, 'the project was built again and moves the same way')
        got = self.ev("""() => { const c = viewer.custom, s = c.status, one = { up: 10 };
          c.take({ ...s, params: [{ name: 'up', label: 'Up', kind: 'number', value: 10, low: 0, high: 60, step: 1 }], values: one, defaults: one, baseline: one });
          const v = viewer.parts.values.up; c.take(s); return v; }""")
        self.assertEqual(got, 10, 'the design has a slider for it now: the slider says')
        self.ev('() => viewer.custom.slide("up", 25, true)')
        self.comment()
        note = self.save()
        self.assertEqual((note['customizer_values'], note['customizer_changed']), ({'up': 25}, {'up': 25}), 'the note says where it was left')
        self.ev('() => viewer.custom.slide("up", 0, true)')
        self.comment()
        self.assertNotIn('customizer_values', self.save(), 'and nothing once it is back where it was built')
        self.ev('() => viewer.custom.slide("up", 25, true)')
        self.reload()
        self.assertEqual(self.ev('() => viewer.parts.values.up'), 25, 'after a reload too')
        self.reload()
        self.assertEqual(self.ev('() => viewer.parts.values.up'), 25)
        self.project.touch('view.json', view.read_text().replace('"max": 60', '"max": 50').encode())
        self.until('() => viewer.custom.table?.drivers.up.max === 50')
        self.until('() => viewer.parts.values.up === undefined')
        self.comment()
        self.assertNotIn('customizer_values', self.save())
        self.ev('() => viewer.custom.slide("up", 25, true)')
        self.page.wait_for_timeout(700)
        self.page.goto('about:blank')
        self.project.touch('view.json', view.read_text().replace('"max": 50', '"max": 20').encode())
        self.page.goto(self.project.url)
        self.page.wait_for_function(LOADED, timeout=30000)
        self.assertIsNone(self.ev('() => viewer.parts.values.up ?? null'), 'the design moves another way since: as built')

    def test_a_dragged_part_stays_when_the_joints_are_gone_for_a_moment(self):
        self.ev('() => viewer.custom.slide("up", 25, true)')
        got = self.ev("""() => { const c = viewer.custom, t = c.table, all = [];
          c.joints(null); all.push(c.loose.up ?? null, c.memory()?.loose?.values.up ?? null);
          c.joints(t); all.push(c.loose.up ?? null);
          c.joints(null); c.joints({ ...t, drivers: { up: { ...t.drivers.up, max: 50 } } }); all.push(c.loose.up ?? null);
          c.joints(t); all.push(c.loose.up ?? null);
          c.slide('up', 25, true); c.joints({ ...t, drivers: { up: { ...t.drivers.up, max: 50 } } }); all.push(c.memory()?.loose ?? null);
          c.joints(t); all.push(c.loose.up ?? null); return all; }""")
        self.assertEqual(got, [None, 25, 25, None, None, None, None], 'and once the design moved another way, it is as built')

    def test_a_part_is_not_dragged_while_the_mouse_has_the_plane(self):
        """Unlocked, and while it asks for a part: the drag goes to the plane, or turns the view."""
        x, y = self.ev('() => T.screen([10, 0, 18])')
        now = lambda: self.ev('() => [viewer.parts.values.up ?? 0, viewer.section.normal.toArray(), viewer.view.camera.quaternion.toArray()]')
        self.tap('sec-lock')
        a = now()
        self.drag((x, y), (x, y - 40))
        b = now()
        self.assertEqual((b[0], b[2]), (0, a[2]))
        self.assertGreater(math.dist(a[1], b[1]), 0.1)
        self.tap('sec-reset')
        self.assertTrue(self.ev('() => viewer.section.asking'))
        self.drag((x, y), (x, y - 40))
        c = now()
        self.assertEqual(c[0], 0)
        self.assertGreater(math.dist(c[2], a[2]), 0.05)
        self.assertTrue(self.ev('() => viewer.section.asking'), 'a drag is no answer')

    def test_a_part_that_moves_brings_no_plane_back(self):
        """Only a turn does: not Lock, right after a part moved and left the plane past the model."""
        self.ev('() => viewer.custom.slide("up", 40, true)')
        self.until('() => { T.draw(); return Math.abs(viewer.section.hi - 70) < 0.01; }')
        self.cut((0, 0, 1), 65)
        self.ev('() => viewer.section.unlock()')
        got = self.ev('() => { const s = viewer.section; viewer.custom.slide("up", 0, true); T.draw(); const was = s.stale; s.lock(); return [was, s.distance, s.hi]; }')
        self.assertTrue(got[0], 'the parts moved a moment ago')
        self.assertNear(got[1:], [65, 30], 1e-3)

    def test_a_part_is_dragged_by_what_is_left_of_it(self):
        x, y = self.ev('() => T.screen([10, 0, 18])')
        x2, y2 = self.ev('() => T.screen([10, 0, 26])')
        self.drag((x, y), (x2, y2))
        self.assertNear(self.ev('() => viewer.parts.values.up'), 8, 1.5)
        self.assertNear(self.plane()['distance'], 25, 1e-6)
        # Where it was cut away there is nothing to hold: the drag turns the view.
        was = self.ev('() => [viewer.parts.values.up, viewer.view.camera.quaternion.toArray()]')
        x, y = self.ev('() => T.screen([10, 20, 38])')
        self.drag((x, y), (x + 30, y))
        now = self.ev('() => [viewer.parts.values.up, viewer.view.camera.quaternion.toArray()]')
        self.assertEqual(now[0], was[0])
        self.assertNotEqual(now[1], was[1])


class ShapesTest(Cut):
    """Open parts, parts placed and turned, colored corners, edge lines, a part inside another."""

    def make(self):
        shell = stl_box(0, 0, 0, 40, 40, 40)
        files = {'open.stl': less(shell, 2, 3), 'box.stl': stl_box(0, 0, 0, 20, 10, 30), 'small.stl': stl_box(100, 0, 40, 104, 4, 44),
                 'in.stl': stl_box(10, 60, 10, 20, 70, 30), 'out.stl': _ring()}
        return Made(files, [{'name': 'Open', 'stl': 'open.stl', 'color': '#40a0e0'},
                            {'name': 'Placed', 'stl': 'box.stl', 'color': RED, 'at': [80, 40, 5], 'turn': [0, 0, 90]},
                            {'name': 'Small', 'stl': 'small.stl', 'color': GREEN},
                            {'name': 'Inner', 'stl': 'in.stl', 'color': BLUE}, {'name': 'Outer', 'stl': 'out.stl', 'color': GREY}])

    def setUp(self):
        super().setUp()
        self.open()

    def test_an_open_part(self):
        self.look(0, 0, 1)
        self.cut((0, 0, 1), 20)
        self.assertEqual(self.ev('() => viewer.section.caps.get("Open")'), 'open')
        dark = self.patch((20, 20, 0))
        self.assertTrue(all(near(p, (49, 127, 178), 3) for p in dark), (dark[:3], 'the inside is the color, darker'))
        # 3 px outside the outline: nothing.
        k = self.ev('() => viewer.view.mmPerPx()') * 3
        for p in ((-k, -k), (-k, 20), (40 + k, 20), (20, 40 + k), (40 + k, 40 + k), (20, -k)):
            with self.subTest(p):
                self.assertTrue(all(max(x) - min(x) < 12 and min(x) > 200 for x in self.patch((p[0], p[1], 20), 1)), 'a fill outside the part')
        self.assertEqual(self.ev('() => S.hit([20, 20, 0])')['path'], 'Open', 'its inside can be picked')
        self.look(0, -1, 0.7)
        self.assertTrue(all(near(p, (49, 127, 178), 3) for p in self.patch((20, 40, 15))), 'the inside of the far wall')
        self.assertFalse(any(near(p, (49, 127, 178), 30) for p in self.patch((20, 40, 30))), 'which ends at the plane')
        self.look(0, 0, 1)
        self.assertEqual(self.ev('() => S.drawn([20, 20, 0])'), 'Open')

    def test_through_the_hole_of_an_open_part_the_plane_misses(self):
        """Its inside isn't drawn there, so a click goes to what is in sight behind it."""
        self.ev('() => viewer.parts.set([...viewer.parts.leaves.values()].filter((l) => l.name !== "Open"), "hidden")')
        self.look(0, 0, 1)
        self.cut((1, 0, 0), 39)
        self.assertEqual(self.ev('() => S.hit([20, 20, 0])')['path'], 'Open')
        self.cut((1, 0, 0), 41)
        self.assertEqual(self.ev('() => viewer.section.caps.size'), 0)
        self.assertEqual(self.ev('() => [S.hit([20, 20, 0]), S.drawn([20, 20, 0])]'), [None, None])

    def test_a_placed_part_is_filled_where_it_is(self):
        self.look(0, 0, 1)
        self.cut((0, 0, 1), 20)
        self.assertEqual(self.ev('() => viewer.section.caps.get("Placed")'), 'cap')
        self.assertGreaterEqual(self.share((75, 50, 20), RED), 0.6)
        self.assertEqual(self.ev('() => S.hit([75, 50, 20])')['path'], 'Placed')
        self.assertEqual(self.ev('() => S.drawn([75, 50, 20])'), 'Placed')

    def test_a_part_turned_over_is_picked_and_drawn_where_it_is(self):
        over = {'at': [80, 40, 35], 'turn': [180, 0, 0]}          # upside down: its own Z points the other way
        self.with_parts(boxes(('Over', (0, 0, 0, 20, 10, 30), RED, over)))
        for look, p in (((0, 0, 1), [90, 35, 20]), ((0.3, -1, 0.4), [90, 35, 20]), ((0.3, -1, 0.4), [90, 30, 12])):
            with self.subTest(look=look, at=p):
                self.look(*look)
                self.cut((0, 0, 1), 20)
                h = self.ev('(p) => S.hit(p)', p)
                self.assertEqual((h['path'], h['tri'] is None), ('Over', p[2] == 20))
                self.assertNear(h['point'], p, 1)
                self.assertEqual(self.ev('(p) => S.drawn(p)', p), 'Over')

    def test_a_part_inside_another(self):
        self.look(0, 0, 1)
        self.cut((0, 0, 1), 20)
        self.assertEqual(self.ev('() => [...viewer.section.caps]'), [['Open', 'open'], ['Placed', 'cap'], ['Inner', 'cap'], ['Outer', 'cap']])
        self.assertGreaterEqual(self.share((15, 65, 20), BLUE), 0.6)
        self.assertGreaterEqual(self.share((3, 65, 20), GREY, 5), 0.6)
        self.assertEqual([self.ev('(p) => S.hit(p).path', p) for p in ([15, 65, 20], [3, 65, 20])], ['Inner', 'Outer'])
        self.assertEqual([self.ev('(p) => S.drawn(p)', p) for p in ([15, 65, 20], [3, 65, 20])], ['Inner', 'Outer'])
        # The gap between them isn't filled: the floor of the hollow shows, 15 mm down.
        h = self.ev('() => S.hit([8, 65, 20])')
        self.assertEqual((h['path'], h['tri'] is None), ('Outer', False))
        self.assertNear(h['point'][2], 5, 1e-3)

    def test_edge_lines_go_with_the_removed_half(self):
        self.look(0, 0, 1)
        dark = '() => S.patch([100, 2, 44], 5).filter((c) => Math.min(...c) < 200).length'
        self.assertGreater(self.ev(dark), 0)
        self.cut((0, 0, 1), 20)
        self.assertEqual(self.ev(dark), 0)
        self.look(1, -1, 1)
        self.cut((0, 0, 1), 42)                # through the small box: its lower half keeps its lines
        line = lambda z: self.ev('(z) => S.patch([104, 0, z], 5).filter((c) => Math.max(...c) < 105).length', z)      # its faces are 114 and up
        self.assertGreater(line(41), 0)
        self.assertEqual(line(43.5), 0)

    def test_colored_corners(self):
        self.look(0, 0, 1)
        self.ev('''() => { const l = T.leaf('Placed'), g = l.obj.children[0].geometry, n = g.attributes.position.count;
          g.setAttribute('color', new g.attributes.position.constructor(new Float32Array(3 * n).fill(0.2), 3)); l.vcol = true; viewer.parts.paint(l); }''')
        self.cut((0, 0, 1), 20)
        self.assertGreaterEqual(self.share((75, 50, 20), RED), 0.6, "the part's own color, not its corners'")

    def test_a_tilted_plane(self):
        self.look(1, -1, 1)
        self.cut((1, -1, 1), 25)
        cuts = self.ev('() => viewer.section.cuts()')
        self.assertIn('Placed', cuts['cuts'])
        n = [1 / math.sqrt(3), -1 / math.sqrt(3), 1 / math.sqrt(3)]
        c = [75, 50, 20]
        k = (25 - sum(a * b for a, b in zip(n, c)))
        p = [c[i] + k * n[i] for i in range(3)]
        self.assertTrue(70 < p[0] < 80 and 40 < p[1] < 60 and 5 < p[2] < 35, p)
        self.assertGreaterEqual(self.share(p, RED, 5), 0.6)


def _ring():
    """A box with a box-shaped hollow inside: two closed skins, the inner one turned in."""
    outer, inner = stl_box(0, 50, 0, 30, 80, 40), stl_box(6, 56, 5, 24, 74, 35)
    tris = [outer[84 + 50 * i:134 + 50 * i] for i in range(12)]
    for i in range(12):
        t = inner[84 + 50 * i:134 + 50 * i]
        tris.append(t[:12] + t[12:24] + t[36:48] + t[24:36] + t[48:])
    return b'ring'.ljust(80, b' ') + struct.pack('<I', len(tris)) + b''.join(tris)


class MeshCheckTest(Cut):
    """Which meshes count as closed."""

    def make(self):
        box = stl_box(0, 0, 0, 10, 10, 10)
        far = stl_box(5000, 5000, 5000, 5010, 5010, 5010)
        spare = box[84:134]                   # a triangle with two corners in one place
        spare = spare[:24] + spare[12:24] + spare[36:]
        slit = bytearray(box)                 # one corner of one triangle 0.3 mm off
        struct.pack_into('<f', slit, 84 + 12, struct.unpack_from('<f', slit, 84 + 12)[0] - 0.3)
        hair = bytearray(box)                 # and one off by less than files differ by
        struct.pack_into('<f', hair, 84 + 12, struct.unpack_from('<f', hair, 84 + 12)[0] - 0.00003)
        fin = _joined(box, bytes(84) + box[84:134][:36] + struct.pack('<3f', 5, 5, -9) + bytes(2))     # a third triangle on an edge
        files = {'fin.stl': fin, 'thin.stl': _joined(box, bytes(84) + spare), 'slit.stl': bytes(slit), 'hair.stl': bytes(hair), 'closed.stl': box, 'less.stl': less(box, 5), 'far.stl': far, 'two.stl': _joined(box, stl_box(10, 0, 0, 20, 10, 10)),
                 'turned.stl': _turned(box, 4), 'pair.stl': _turned(box, 6, 9), 'inside out.stl': _turned(box, *range(12))}
        return Made(files, [{'name': n[:-4], 'stl': n} for n in files])

    def test_closed_open_and_touching(self):
        self.open()
        kinds = self.ev('''() => { const s = viewer.section; s.start(true); T.draw();
          return Object.fromEntries([...s.known].map(([l, k]) => [l.name, s.kindOf(k)])); }''')
        self.assertEqual(kinds, {'fin': 'open', 'thin': 'cap', 'slit': 'open', 'hair': 'cap', 'closed': 'cap', 'less': 'open', 'far': 'cap', 'two': 'cap',
                                 'turned': 'open', 'pair': 'open', 'inside out': 'cap'})

    def test_a_big_mesh_is_checked_in_slices(self):
        self.open()
        steps, closed = self.ev('''() => { const s = viewer.section; s.start(true); T.draw();
          const k = [...s.known.values()][0], C = s.checks.get(k.mesh.geometry)?.constructor ?? (s.kindOf(k), s.checks.get(k.mesh.geometry).constructor);
          const n = 200, pos = [], P = (i, j) => { const a = 2 * Math.PI * (i % n) / n, b = 2 * Math.PI * (j % n) / n; return [(30 + 10 * Math.cos(b)) * Math.cos(a), (30 + 10 * Math.cos(b)) * Math.sin(a), 10 * Math.sin(b)]; };
          for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) for (const [a, b] of [[0, 0], [1, 0], [1, 1], [0, 0], [1, 1], [0, 1]]) pos.push(...P(i + a, j + b));
          const g = new k.mesh.geometry.constructor(); g.setAttribute('position', new k.mesh.geometry.attributes.position.constructor(new Float32Array(pos), 3));
          const now = performance.now; let t = 0; performance.now = () => (t += 30);          // each look at the clock is 30 ms later
          try { const c = new C(g); let m = 0; while (c.closed === null && m < 1e5) { c.step(1); m++; } return [m, c.closed]; } finally { performance.now = now; } }''')
        self.assertTrue(closed)
        self.assertGreater(steps, 50)

    def test_a_mesh_with_a_corner_too_many_and_one_with_too_many_open_edges(self):
        self.open()
        got = self.ev("""() => { const s = viewer.section; s.start(true); T.draw();
          const k = [...s.known].find(([l]) => l.name === 'closed')[1], g = k.mesh.geometry, C = (s.kindOf(k), s.checks.get(g).constructor), A = g.attributes.position.constructor;
          const check = (pos, more) => { const m = new g.constructor(); m.setAttribute('position', new A(new Float32Array(pos), 3)); const c = new C(m); more?.(c); c.step(Infinity); return c.closed; };
          const box = [...g.attributes.position.array];
          return [check([...box, 1, 2, 3]), check([...box, 1, 2, 3, 4, 5, 6]), check([]), check([1, 2, 3])]; }""")
        self.assertEqual(got, [True, True, False, False])
        got = self.ev("""() => { const s = viewer.section, k = [...s.known].find(([l]) => l.name === 'closed')[1], g = k.mesh.geometry, C = s.checks.get(g).constructor, A = g.attributes.position.constructor;
          const m = new g.constructor(); m.setAttribute('position', new A(Float32Array.from({ length: 9 * 9000 }, (_, i) => i), 3));
          const c = new C(m); c.odd = { size: 0, get() {}, set() { this.size = 2 ** 23 + 1; }, delete() {} };       // as after millions of triangles
          c.step(Infinity); return [c.closed, c.t < c.n]; }""")
        self.assertEqual(got, [False, True], 'it stops counting: a Map has an end')


def _torus(n):
    """A closed ring of 2 n x n triangles, its axis along Z."""
    def p(i, j):
        a, b = 2 * math.pi * (i % n) / n, 2 * math.pi * (j % n) / n
        return ((30 + 10 * math.cos(b)) * math.cos(a), (30 + 10 * math.cos(b)) * math.sin(a), 10 * math.sin(b))
    out = [b'torus'.ljust(80, b' ') + struct.pack('<I', 2 * n * n)]
    for i in range(n):
        for j in range(n):
            a, b, c, d = p(i, j), p(i + 1, j), p(i + 1, j + 1), p(i, j + 1)
            out += [struct.pack('<12fH', 0, 0, 0, *a, *b, *c, 0), struct.pack('<12fH', 0, 0, 0, *a, *c, *d, 0)]
    return b''.join(out)


def _turned(stl, *which):
    """The STL with these triangles facing the other way."""
    out = bytearray(stl)
    for i in which:
        at = 84 + 50 * i
        out[at + 24:at + 48] = stl[at + 36:at + 48] + stl[at + 24:at + 36]
    return bytes(out)


def _joined(a, b):
    tris = a[84:] + b[84:]
    return b'two'.ljust(80, b' ') + struct.pack('<I', len(tris) // 50) + tris


class LimitsTest(Cut):
    """Faces exactly on the plane, parts in the same place, and models that are tiny, flat, broken or many."""

    def seen_from(self, *dirs):
        """Looks each way in turn, and gives it."""
        for d in dirs:
            self.look(*d)
            yield d

    def test_many_cuts_paint_only_where_the_parts_are(self):
        """The sheet that fills a cut is as big as the model: a part's takes only the part's place on the
        screen, or hundreds of parts would be hundreds of screens to paint. The picture is the same."""
        self.with_parts(boxes(*[('P%d' % i, (12 * (i % 8), 12 * (i // 8), 0, 12 * (i % 8) + 10, 12 * (i // 8) + 10, 10 + i % 7),
                                 (RED, GREEN, BLUE)[i % 3]) for i in range(48)]))
        self.ev("""() => { const v = viewer.view, gl = v.renderer.getContext(), draw = gl.drawElements;
          window.screens = 0;
          gl.drawElements = function (mode, count, ...more) {
            if (count === 6 && gl.getParameter(gl.STENCIL_FUNC) === gl.NOTEQUAL) {
              const p = gl.getParameter(gl.VIEWPORT), b = gl.isEnabled(gl.SCISSOR_TEST) ? gl.getParameter(gl.SCISSOR_BOX) : p;
              window.screens += b[2] * b[3] / (p[2] * p[3]);
            }
            return draw.call(this, mode, count, ...more);
          };
          window.map = () => { const m = v.partMap(v.width, v.height); return Array.from(m.id).map((i) => m.leaves[i]?.path ?? '').join(); };
          window.whole = (f) => { const all = viewer.section.known.values(), was = [];
            for (const k of all) { const c = k.pieces?.[2]; if (c) { was.push([c, c.onBeforeRender]); c.onBeforeRender = () => {}; } }
            const got = f(); for (const [c, g] of was) c.onBeforeRender = g; return got; }; }""")
        for look in ((0.3, -1, 0.8), (0, 0, 1), (-1, 0.2, 0.3)):
            self.look(*look)
            self.cut((0, 0.1, 1), 7)
            for zoom in (1, 6):
                with self.subTest(look=look, zoom=zoom):
                    self.ev('(z) => { viewer.view.half /= z; T.draw(); }', zoom)
                    got = self.ev('() => { screens = 0; T.draw(); const main = screens; screens = 0; map(); return [main, screens]; }')
                    self.assertGreater(min(got), 0)
                    self.assertLess(max(got), 10, 'and not one for each of the 48')
                    self.assertTrue(self.ev('() => S.picture() === whole(() => S.picture())'), 'the same picture')
            self.ev('() => viewer.view.fit()')

    def test_a_plane_on_the_seam_between_two_parts(self):
        """The part above is gone whole and the one below is whole: its face is its own, not a cut."""
        low, up = ('Low', (0, 0, 0, 33.3, 33.3, 10.1), BLUE), ('Up', (0, 0, 10.1, 33.3, 33.3, 25.7), RED)
        for order in ((low, up), (up, low)):
            self.with_parts(boxes(*order))
            self.look(0, 0, 1)
            self.cut((0, 0, 1), 10.1)
            self.assertEqual(self.ev('() => viewer.section.cuts()'), {'cuts': [], 'removed': ['Up']})
            self.assertEqual(self.ev('() => viewer.section.caps.size'), 0)
            for d in self.seen_from((0, 0, 1), (0.3, -1, 0.7), (1, 0.4, 0.2)):
                with self.subTest(first=order[0][0], look=d):
                    h = self.ev('() => S.hit([12, 15, 10.1])')
                    self.assertEqual((h['path'], h['tri'] is None), ('Low', False))
                    self.assertEqual(self.ev('() => S.drawn([12, 15, 10.1])'), 'Low')
                    px = self.patch((12, 15, 10.1), 15)
                    self.assertTrue(all(near(x, px[0], 6) for x in px), 'one even face')
                    self.assertGreater(px[0][2], px[0][0] + 40, 'blue')

    def test_a_step_level_with_the_plane_has_no_holes(self):
        """A cut part with a face of its own on the plane: all of it reads as cut, from every side."""
        step = _joined(stl_box(0, 0, 0, 20, 30, 7.3), stl_box(20, 0, 0, 40, 30, 19.9))
        self.with_parts(Made({'s.stl': step}, [{'name': 'Step', 'stl': 's.stl', 'color': GREEN}]))
        self.look(0, 0, 1)
        self.cut((0, 0, 1), 7.3)
        for d in self.seen_from((0, 0, 1), (0.3, -1, 0.7), (-1, 0.4, 0.4)):
            for p in ((10, 15, 7.3), (30, 15, 7.3)):
                with self.subTest(look=d, at=p):
                    self.assertEqual(self.ev('(p) => S.hit(p).path', list(p)), 'Step')
                    self.assertEqual(self.ev('(p) => S.drawn(p)', list(p)), 'Step')
                    self.assertGreaterEqual(self.share(p, GREEN, 15), 0.6)
                    self.assertEqual(self.share(p, '#ffffff', 15, 60), 0)

    def test_overlapping_parts_dont_flicker(self):
        """Where two cut faces are in one place, one of them shows, the same all over and to a click."""
        self.with_parts(boxes(('Small', (12.3, 11.1, 3, 24.7, 23.9, 19), RED), ('Big', (0, 0, 0, 71.3, 52.9, 22), BLUE)))
        self.look(0, 0, 1)
        self.cut((0.2, -0.1, 1), 11.37)
        n = [x / math.sqrt(1.05) for x in (0.2, -0.1, 1)]
        for first in ('Small', 'Big'):            # whichever file finished loading first
            self.ev('(p) => { const all = viewer.view.model.children; all.sort((a, b) => (b.userData.leaf?.path === p) - (a.userData.leaf?.path === p)); }', first)
            self.assertEqual(self.ev('() => viewer.view.solids()[0].parent.userData.leaf.path'), first)
            for d in self.seen_from((0, 0, 1), (0.3, -1, 0.7), (1, 0.4, 0.5)):
                for x, y in ((18, 17), (15, 21)):
                    p = [x, y, (11.37 - n[0] * x - n[1] * y) / n[2]]
                    with self.subTest(first=first, look=d, at=(x, y)):
                        self.assertEqual(self.share(p, RED, 15, 60), 0)
                        self.assertGreaterEqual(self.share(p, BLUE, 15), 0.6)
                        self.assertEqual([self.ev('(p) => S.hit(p).path', p), self.ev('(p) => S.drawn(p)', p)], ['Big', 'Big'])

    # A long part cut askew near one end, and the plane turned about its own middle until it's square to the part's side: past it.
    PAST = '''(saved) => { const s = viewer.section, Q = viewer.view.camera.quaternion.constructor;
      s.off(); s.saved = null; s.start(true);
      s.put(new Q().setFromUnitVectors(new T.V(0, 0, 1), new T.V(1, 1, 0).normalize()), 0); s.refresh(); s.setDepth(2);
      if (saved) { s.lock(); s.unlock(); }
      s.turn(new Q().setFromAxisAngle(new T.V(0, 0, 1), Math.PI / 4)); return s.distance; }'''

    def test_a_turn_that_takes_the_plane_past_the_model_leaves_it_there(self):
        self.with_parts(boxes(('Long', (0, 0, 0, 200, 10, 10), BLUE)))
        for saved in (False, True):
            with self.subTest(saved=saved):
                d = self.ev(self.PAST, saved)
                self.assertGreater(d, 40, 'past the end at 10')
                self.rest()
                p = self.plane()
                self.assertNear(p['normal'] + [p['lo'], p['hi']], [0, 1, 0, 0, 10], 1e-3)
                self.assertNear(p['distance'], d, 1e-6, 'it never jumps by itself')
                self.assertEqual(self.ev('() => viewer.section.cuts()'), {'cuts': [], 'removed': []})
                self.assertNear(float(self.page.input_value('#sec-depth')), p['depth'], 0.06)
                self.assertLess(p['depth'], 0)
                if saved:
                    self.assertNear(self.ev('() => viewer.section.saved.distance'), p['distance'], 1e-6)

    def test_a_drag_held_still_moves_no_plane(self):
        """Not under the hand, and not once it lets go, past the model's end or not."""
        self.with_parts(boxes(('Long', (0, 0, 0, 200, 10, 10), BLUE)))
        self.look(0, 0, 1)
        self.ev(self.PAST.replace('Math.PI / 4', '0'), False)
        self.rest()
        m = self.page.mouse
        m.move(700, 300)
        m.down()
        m.move(504, 300, steps=6)
        self.rest()
        self.page.wait_for_timeout(300)
        p = self.plane()
        self.assertLess(p['depth'], 0)
        m.up()
        self.page.wait_for_timeout(400)
        self.same_plane(self.plane(), p)

    def test_what_is_done_before_the_plane_rests_counts_from_the_model(self):
        """The same, with Lock, Off, Flip or a new depth right after the turn."""
        self.with_parts(boxes(('Long', (0, 0, 0, 200, 10, 10), BLUE)))
        for what, v, depth in (('lock', None, None), ('toggle', None, None), ('flip', None, None), ('setSlider', 0.25, (-0.02 + 1.04 * 0.25) * 10), ('setDepth', 4, 4)):
            for frames in (0, 3):
                with self.subTest(what, frames=frames):
                    d = self.ev(self.PAST, True)
                    now = self.ev('''async ([what, v, frames]) => { const s = viewer.section;
                      for (let i = 0; i < frames; i++) await new Promise(requestAnimationFrame);
                      s[what](v ?? undefined); return S.saved(); }''', [what, v, frames])
                    if what == 'toggle':
                        self.tap('t-section')
                    self.rest()
                    p = self.plane()
                    way = -1 if what == 'flip' else 1
                    self.assertNear(p['normal'] + [p['distance']], [0, way, 0, way * d if depth is None else 10 - depth], 1e-3)
                    self.assertNear(now, p['normal'] + [p['distance']], 1e-6, 'what was saved is what shows')

    def test_a_new_depth_measures_no_part_again(self):
        self.with_parts(boxes(('Long', (0, 0, 0, 200, 10, 10), BLUE)))
        self.look(1, -1, 1)
        self.on()
        self.page.wait_for_timeout(300)
        # Turned a little each time: at some of these the plane's direction changes in its last digit with a step.
        self.assertEqual(self.ev('''() => { const s = viewer.section; let again = 0;
          for (let j = 0; j < 30; j++) { viewer.view.orbit(13, 7); s.rest(); const was = [...s.known.values()].map((k) => k.along);
            for (let i = 1; i < 10; i++) s.setSlider(i / 10);
            if ([...s.known.values()].some((k, i) => k.along !== was[i])) again++; }
          return again; }'''), 0)

    def test_a_locked_plane_past_what_is_shown_stays(self):
        self.with_parts(boxes(('A', (0, 0, 0, 20, 20, 20), BLUE), ('B', (30, 0, 0, 50, 20, 80), RED)))
        self.look(0, 0, 1)
        self.cut((0, 0, 1), 60)
        self.ev('() => viewer.parts.set([T.leaf("B")], "hidden")')
        self.page.wait_for_timeout(400)
        self.assertNear(self.plane()['distance'], 60, 1e-6)
        for what, d in (('unlock', 60), ('flip', -60)):
            with self.subTest(what):
                self.ev('(what) => viewer.section[what]()', what)
                self.page.wait_for_timeout(400)
                self.assertNear(self.plane()['distance'], d, 1e-6)

    def test_leaving_the_page_under_a_mark_moves_no_plane(self):
        """The comment's picture shows it where it is, past the model's end too."""
        self.with_parts(boxes(('Long', (0, 0, 0, 200, 10, 10), BLUE)))
        self.on()
        self.comment(mark=False)
        self.ev(self.PAST, False)
        got = self.ev('''() => { const s = viewer.section, v = viewer.view, was = v.locked; T.draw();
          const d = s.distance; v.locked = true; dispatchEvent(new Event('pagehide')); const end = [d, s.distance]; v.locked = was; return end; }''')
        self.assertNear(got[0], got[1], 1e-9)

    def test_a_round_part_the_plane_misses_is_not_cut(self):
        """At a slant a part ends before its box does."""
        self.with_parts(Made({'ring.stl': _torus(24)}, [{'name': 'Ring', 'stl': 'ring.stl', 'color': BLUE}]))
        put = lambda n, d: (self.cut(n, 0), self.ev('(d) => { const s = viewer.section; s.put(s.turned, d); s.refresh(); T.draw(); }', d))
        # Along this way the ring ends at 31.2, its box at 35.4.
        for d, want in ((33, {'cuts': [], 'removed': []}), (30, {'cuts': ['Ring'], 'removed': []}), (-33, {'cuts': [], 'removed': ['Ring']})):
            with self.subTest(d):
                put((1, 0, 1), d)
                self.assertEqual(self.ev('() => viewer.section.cuts()'), want)
                self.assertEqual(self.ev('() => viewer.section.caps.size'), len(want['cuts']))
        self.assertNear(self.plane()['hi'], 31.2, 0.2)
        put((1, 0, 0.2), 0)
        self.assertNear(self.plane()['hi'], 39.4, 0.3, 'and is measured again a little turned')

    def test_the_model_is_drawn_to_just_short_of_the_plane(self):
        """And the marks on it to just past it: what lies on the plane is on the right side for any graphics card."""
        self.with_parts(boxes(('A', (0, 0, 0, 40, 40, 40), BLUE)))
        self.cut((0, 0, 1), 20)
        less, more = self.ev('() => { const s = viewer.section; return [s.distance - s.clip.constant, s.over.constant - s.distance]; }')
        for gap in (less, more):
            self.assertGreater(gap, 1e-6)
            self.assertLess(gap, 0.01)

    def test_the_time_for_checks_is_each_frames_own(self):
        self.with_parts(boxes(('A', (0, 0, 0, 40, 40, 40), BLUE)))
        self.on()
        self.assertLess(self.ev('() => { const s = viewer.section; s.spent = 1000; T.draw(); return s.spent; }'), 1000)

    def test_an_edge_on_the_seam_shows_all_its_width(self):
        """A part that ends at the plane, beside one that is cut there: the cut face doesn't cover its edge line."""
        self.with_parts(boxes(('Low', (0, 0, 0, 20, 40, 20), GREY), ('High', (20, 0, 0, 40, 40, 40), GREY)))
        for d in ((1, -0.4, 0.5), (-1, 0.3, 0.4), (-0.3, -1, 0.7)):
            with self.subTest(d):
                self.look(*d)
                self.cut((0, 0, 1), 20)
                dark = [sum(sum(p) < 330 for p in self.patch((20, y, 20), 9)) for y in range(4, 40, 4)]
                self.assertGreaterEqual(sum(dark), 20, dark)      # about half of it when the cut face lies over the line

    def test_turned_on_while_the_view_still_moves(self):
        """The new plane faces the way the view ends up, through the middle, at once."""
        self.with_parts(boxes(('Long', (0, 0, 0, 200, 10, 40), BLUE)))
        for how in ('toggle', 'reset'):
            with self.subTest(how):
                self.look(1, 0, 0)
                self.assertTrue(self.ev('''(how) => { const s = viewer.section, v = viewer.view;
                  if (how === 'reset' && !s.on) s.start(true);
                  v.target.z += 30;                          // the view was panned: it moves to the model's middle too
                  v.setLook(new T.V(0, 0, 1)); v.lookStep(0.3); const moving = !!v.look; s[how](true); return moving; }''', how))
                self.page.wait_for_timeout(700)
                p = self.plane()
                self.assertNear(p['normal'], [0, 0, 1], 1e-6)
                self.assertNear(p['distance'], 20, 1e-3)
                self.assertNear(self.ev('() => viewer.view.target.toArray()'), [100, 5, 20], 20, 'the view got where it was going')

    def test_a_plane_unlocked_while_the_view_moves_stays_in_place(self):
        self.with_parts(boxes(('Long', (0, 0, 0, 200, 10, 40), BLUE)))
        self.look(1, 0, 0)
        self.cut((1, 0, 0), 150)
        self.assertTrue(self.ev('''() => { const v = viewer.view; v.setLook(new T.V(0, 0, 1)); v.lookStep(0.3);
          const moving = !!v.look; viewer.section.unlock(); return moving; }'''))
        self.page.wait_for_timeout(700)
        p = self.plane()
        self.assertNear(p['normal'] + [p['distance']], [1, 0, 0, 150], 1e-3)

    def test_a_flat_sheet_square_on(self):
        self.with_parts(boxes(('Sheet', (0, 0, 5, 40, 30, 5), BLUE)))
        self.look(0, 0, 1)
        self.on()
        self.assertEqual(self.ev('() => viewer.section.cuts()'), {'cuts': [], 'removed': []})
        self.assertEqual(self.ev('() => S.drawn([12, 10, 5])'), 'Sheet')
        self.assertTrue(self.page.is_disabled('#sec-slider') and self.page.is_disabled('#sec-depth'))
        self.assertIn('flat', self.page.get_attribute('#sec-slider', 'title'))
        self.ev('() => viewer.view.orbit(60, 90)')
        self.until('() => !document.getElementById("sec-slider").disabled')

    def test_a_tiny_model(self):
        self.with_parts(boxes(('Dot', (0, 0, 0, 0.004, 0.004, 0.004), BLUE)))
        self.look(0, 0, 1)
        self.on()
        self.assertNear(float(self.page.input_value('#sec-depth')), 0.002, 1e-5)
        self.page.focus('#sec-depth')
        self.page.keyboard.press('ArrowUp')
        self.page.keyboard.press('Enter')
        self.assertTrue(0.002 < self.plane()['depth'] < 0.0024, self.plane())
        self.assertNear(self.ev('() => viewer.section.note().distance_mm'), self.plane()['distance'], 1e-5)

    def test_the_note_is_exact_at_a_slant(self):
        """A point on the plane, far out, is still on the plane the note gives."""
        self.with_parts(boxes(('Far', (900, 900, 0, 1100, 1100, 50), BLUE)))
        self.look(0.3, -1, 0.7)
        self.on()
        note = self.ev('() => viewer.section.note()')
        p = self.ev('() => viewer.section.sheetMiddle().toArray()')
        self.assertNear(sum(a * b for a, b in zip(note['normal'], p)), note['distance_mm'], 0.01)
        self.assertNear(math.hypot(*note['normal']), 1, 1e-6)
        self.assertEqual([round(x, 7) for x in note['normal']] + [round(note['distance_mm'], 2)], note['normal'] + [note['distance_mm']], 'and has no tail of digits')

    def test_a_broken_corner(self):
        """A mesh with a corner that is no number: the page still draws, and the rest is cut."""
        bad = bytearray(stl_box(0, 0, 0, 10, 10, 10))
        bad[84 + 12:84 + 16] = struct.pack('<f', math.nan)
        worse = bytearray(bad)
        for i in range(12):
            worse[84 + 50 * i + 12:84 + 50 * i + 16] = struct.pack('<f', math.nan)
        files = {'bad.stl': bytes(bad), 'good.stl': stl_box(20, 0, 0, 40, 20, 20), 'worse.stl': bytes(worse)}
        self.with_parts(Made(files, [{'name': n[:-4], 'stl': n} for n in files]))
        self.look(0, 0, 1)
        self.cut((0, 0, 1), 5)
        self.page.wait_for_timeout(300)
        self.assertEqual(self.ev('() => [...viewer.section.caps]'), [['bad', 'open'], ['good', 'cap']])
        self.assertEqual(self.ev('() => S.hit([30, 10, 5])')['path'], 'good')
        self.assertGreaterEqual(self.share((30, 10, 5), '#6f8fb3'), 0.6, 'and it is drawn')
        self.assertIn('not numbers', self.ev('() => T.leaf("worse").error'), 'with no good corner at all, the row says so')

    def test_a_direction_that_is_no_number(self):
        for bad in ((math.nan, 0, 1), (0, 0, 0)):
            with self.subTest(bad):
                stl = bytearray(stl_box(0, 0, 0, 10, 10, 10))
                for i in range(12):
                    struct.pack_into('<3f', stl, 84 + 50 * i, *bad)
                self.with_parts(Made({'a.stl': bytes(stl)}, [{'name': 'A', 'stl': 'a.stl', 'color': BLUE}]))
                self.assertEqual(self.ev('() => { const n = T.leaf("A").obj.children[0].geometry.attributes.normal; return [...Array(n.count).keys()].filter((i) => !(Math.abs(Math.hypot(n.getX(i), n.getY(i), n.getZ(i)) - 1) < 0.01)).length; }'), 0)

    def test_many_parts_are_checked_over_several_frames(self):
        self.with_parts(boxes(*[('P%d' % i, (15 * i, 0, 0, 15 * i + 10, 10, 10), BLUE) for i in range(6)]))
        self.look(0, 0, 1)
        first, then = self.ev('''async () => { const s = viewer.section, now = performance.now.bind(performance);
          let t = 0; performance.now = () => (t += 30);          // each look at the clock is 30 ms later
          try { s.start(true); s.draw(); var first = [...s.known.values()].filter((k) => s.checks.get(k.mesh.geometry)?.closed != null).length; }
          finally { performance.now = now; }
          for (let i = 0; i < 20; i++) { viewer.view.dirty = true; await new Promise(requestAnimationFrame); }
          return [first, [...s.caps.values()]]; }''')
        self.assertTrue(1 <= first < 6, first)
        self.assertEqual(then, ['cap'] * 6)

    def test_a_big_part_is_checked_between_the_frames(self):
        """More than 60,000 corners: the page isn't held up, and the cut is filled once it's known."""
        self.with_parts(Made({'big.stl': _torus(110)}, [{'name': 'Big', 'stl': 'big.stl', 'color': BLUE}]))
        self.look(0, 0, 1)
        first = self.ev('''() => { const s = viewer.section; s.start(true); T.draw(); const k = [...s.known.values()][0];
          return [s.checks.get(k.mesh.geometry).points, s.kindOf(k)]; }''')
        self.assertGreater(first[0], 60000)
        self.assertEqual(first[1], 'checking')
        self.until('() => viewer.section.caps.get("Big") === "cap"')
        self.page.wait_for_timeout(100)
        self.assertGreaterEqual(self.share((30, 0, 0), BLUE), 0.6)
        self.assertEqual(self.ev('() => viewer.section.waiting.length'), 0)

    def test_a_big_part_built_again_stays_filled_while_it_is_checked(self):
        self.with_parts(Made({'big.stl': _torus(110)}, [{'name': 'Big', 'stl': 'big.stl', 'color': BLUE}]))
        self.look(0, 0, 1)
        self.cut((0, 0, 1), 0)
        self.until('() => viewer.section.caps.get("Big") === "cap"')
        old = self.ev('() => { viewer.section.check = () => {}; return T.leaf("Big").obj.uuid; }')        # the new one's check doesn't end
        self.project.touch('big.stl', b'again'.ljust(80, b' ') + _torus(110)[80:])
        self.until('(u) => T.leaf("Big").obj && T.leaf("Big").obj.uuid !== u', old)
        self.assertEqual(self.ev('() => { T.draw(); const s = viewer.section; return [s.kindOf([...s.known.values()][0]), s.caps.get("Big")]; }'), ['checking', 'cap'])

    def test_a_black_part_shows_its_lines(self):
        self.with_parts(boxes(('A', (0, 0, 0, 40, 40, 40), '#000000')))
        self.look(0, 0, 1)
        self.cut((0, 0, 1), 20)
        px = [sum(p) for p in self.patch((20, 20, 20), 17)]
        self.assertGreater(max(px) - min(px), 90)

    def test_a_ray_through_an_edge(self):
        """Where a ray meets two triangles at the edge they share, it meets the face once."""
        c = lambda i: (40 if i & 1 else 20, 20 if i & 2 else 0, 0)
        low = stl_box(20, 0, 0, 40, 20, 7)
        other = b''.join(struct.pack('<12fH', 0, 0, 0, *[x for i in t for x in c(i)], 0) for t in ((0, 2, 1), (1, 2, 3)))
        low = low[:84] + other + low[184:]        # the bottom split along the other diagonal
        ell = _joined(stl_box(0, 0, 0, 20, 20, 30), low)
        self.with_parts(Made({'l.stl': ell}, [{'name': 'L', 'stl': 'l.stl', 'color': BLUE}]))
        self.look(0, 0, 1)
        self.cut((0, 0, 1), 15)
        self.assertEqual(self.ev('() => [...viewer.section.caps]'), [['L', 'cap']])
        for x, y, z in ((25, 5, 7), (25, 15, 7), (35, 5, 7), (33, 8, 7), (5, 5, 15), (12, 7, 15)):
            with self.subTest(at=(x, y)):
                got = self.ev('([x, y]) => { const n = viewer.nav; n.setLookFrom([x, y, 500]); n.setLookDirection([0, 0, -1]); return n.getLookAt(); }', [x, y])
                self.assertNear(got, [x, y, z], 1e-3)

    def test_a_part_still_being_checked_is_one_thing_to_the_eye_and_the_click(self):
        """A part built again is drawn as it was until it's checked, and is picked that way too."""
        self.with_parts(boxes(('A', (0, 0, 0, 40, 40, 40), BLUE)))
        self.look(0, 0, 1)
        self.cut((0, 0, 1), 20)
        for kind, z in (('cap', 20), ('open', 0)):
            with self.subTest(kind):
                self.ev('(kind) => { const s = viewer.section, k = [...s.known.values()][0]; k.drawn = kind; s.kindOf = () => "checking"; viewer.view.dirty = true; }', kind)
                h = self.ev('() => S.hit([20, 20, 20])')
                self.assertNear(h['point'][2], z, 0.01)
                self.assertEqual(self.ev('() => S.drawn([20, 20, 20])'), 'A')
                self.assertEqual(self.ev('() => [...viewer.section.caps]'), [['A', kind]])
                got = self.patch((20, 20, 20), 9)
                self.assertEqual(sum(near(x, rgb(BLUE)) for x in got) > 40, kind == 'cap')

    def test_corners_a_hair_apart(self):
        """The same corner written twice, the last digit off, is one corner."""
        box = stl_box(0, 0, 0, 10, 10, 10)
        n = (len(box) - 84) // 50
        off = bytearray(box)
        for i in range(n):
            for c in range(9):
                o = 84 + 50 * i + 12 + 4 * c
                v = struct.unpack_from('<f', off, o)[0]
                struct.pack_into('<f', off, o, v + 0.00005 + (4e-6 if (i + c) % 2 else -4e-6))
        self.with_parts(Made({'off.stl': bytes(off)}, [{'name': 'Off', 'stl': 'off.stl'}]))
        self.assertEqual(self.ev('() => { const s = viewer.section; s.start(true); T.draw(); return [...s.caps]; }'), [['Off', 'cap']])

    def test_a_faded_part_is_filled_nowhere(self):
        """While a row of the list is pointed at, the other parts fade: no solid cut in them, also to a mark."""
        self.with_parts(boxes(('A', (0, 0, 0, 40, 40, 40), BLUE)))
        self.look(0, 0, 1)
        self.cut((0, 0, 1), 20)
        self.ev('() => { T.leaf("A").obj.children[0].material.transparent = true; T.draw(); }')
        self.assertEqual(self.ev('() => [...viewer.section.caps]'), [])
        self.assertIsNone(self.ev('() => S.drawn([20, 20, 20])'))

    def test_a_lost_context_comes_back(self):
        """The graphics card drops the page and takes it back: the same picture."""
        self.with_parts(boxes(('A', (0, 0, 0, 40, 40, 40), BLUE)))
        for on in (False, True):
            with self.subTest(section=on):
                if on:
                    self.cut((0, 0, 1), 20)
                before = self.picture(True)
                self.ev('''async () => { const v = viewer.view, x = v.renderer.getContext().getExtension('WEBGL_lose_context');
                  const back = new Promise((ok) => v.canvas.addEventListener('webglcontextrestored', () => ok(), { once: true }));
                  x.loseContext(); await new Promise((ok) => setTimeout(ok, 100)); x.restoreContext(); await back;
                  await new Promise((ok) => setTimeout(ok, 200)); }''')
                self.assertGreater(self.ev('() => { const a = T.snap(); return new Set(Array.from({ length: a.length / 4 }, (_, i) => a[4 * i] << 16 | a[4 * i + 1] << 8 | a[4 * i + 2])).size; }'), 3)
                self.assertEqual(self.picture(True), before)
        self.errors = [e for e in self.errors if 'Context' not in e and 'context' not in e]


EDGE_AT = '() => { const p = viewer.section.paper; return [p.min.x, p.min.y, p.max.x, p.max.y]; }'


class ReloadTest(Cut):
    """What a reload brings back."""

    def setUp(self):
        super().setUp()
        self.open()

    def test_locked(self):
        self.on()
        self.turn()
        self.tap('sec-lock')
        a, shot = self.plane(), self.picture()
        self.reload()
        b = self.plane()
        self.assertEqual((b['mode'], b['saved']), ('locked', True))
        self.same_plane(b, a, 1e-6)
        self.assertTrue(self.page.is_visible('#secbar'))
        self.assertEqual(self.picture(), shot)

    def test_a_turn_just_before_leaving_is_kept(self):
        """The saved plane, unlocked, goes with the turn, also when the page closes before the plane rests."""
        self.on()
        self.tap('sec-lock')
        self.tap('sec-lock')
        self.page.wait_for_timeout(700)
        was = self.plane()['normal']
        kept, now = self.ev("""() => { viewer.view.orbit(60, 40); dispatchEvent(new Event('pagehide'));
          return [S.memory().saved.normal, viewer.section.normal.toArray()]; }""")
        self.assertNear(kept, now, 1e-4)
        self.assertGreater(math.dist(was, now), 0.3)

    def test_a_browser_that_keeps_nothing(self):
        self.ev("""() => { Storage.prototype.setItem = () => { throw new DOMException('no', 'SecurityError'); }; }""")
        self.on()
        self.tap('sec-lock')
        self.assertEqual(self.plane()['mode'], 'locked')
        self.assertEqual(self.toast(), "Plane locked. This browser won't keep it after a reload")

    def test_unlocked(self):
        """As it was left, saved or not, with its lines and its edge; Off drops one that isn't saved."""
        for saved in (False, True):
            with self.subTest(saved=saved):
                self.on()
                if saved:
                    self.tap('sec-lock')
                    self.tap('sec-lock')
                self.turn()
                self.rest()
                a, more = self.plane(), '() => [...viewer.section.mark.toArray(), viewer.section.step]'
                mark, edge = self.ev(more), self.ev(EDGE_AT)
                self.reload()
                b = self.plane()
                self.assertEqual((b['mode'], b['saved']), ('unlocked', saved))
                self.same_plane(b, a, 1e-4)
                self.assertNear(self.ev(more), mark, 1e-4)
                self.assertNear(self.ev(EDGE_AT), edge, 1e-4)
                self.assertTrue(self.page.is_visible('#secbar'))
                self.tap('t-section')
                self.reload()
                self.assertEqual((self.plane()['mode'], self.plane()['saved']), ('off', saved))
                self.assertFalse(self.page.is_visible('#secbar'))

    def test_saved_and_off(self):
        self.on()
        self.tap('sec-lock')
        a = self.plane()
        self.page.keyboard.press('s')
        self.reload()
        self.assertEqual((self.plane()['mode'], self.plane()['saved']), ('off', True))
        self.page.keyboard.press('s')
        self.assertEqual(self.plane()['mode'], 'locked')
        self.same_plane(self.plane(), a, 1e-6)

    def test_a_broken_memory_is_left_out(self):
        for bad in ('7', '{"on":true}', '{"on":true,"saved":{"turn":[0,0,0,0],"distance":1}}', '{"on":true,"saved":{"turn":[0,0,0],"distance":1}}',
                    '{"on":true,"saved":{"turn":[1,0,0],"distance":1}}', '{"on":true,"saved":{"turn":[0,0,0,1,0],"distance":1}}',
                    '{"on":true,"saved":{"turn":"0001","distance":1}}', '{"on":true,"saved":{"turn":[0,0,0,1],"distance":"1"}}', '{"on":true,"live":{"turn":[1,0,0],"distance":1}}',
                    '{"on":true,"saved":{"turn":[0,0,0,1],"distance":null}}', '{"on":true,"live":{"turn":"x"}}', '[]'):
            with self.subTest(bad):
                self.page.wait_for_timeout(700)
                self.page.goto('about:blank')
                self.page.goto(self.project.url + 'alive')       # the same store, without the viewer to write over it
                self.page.evaluate('''(b) => { const k = Object.keys(localStorage).find((x) => x.startsWith('view:'));
                  const m = JSON.parse(localStorage.getItem(k)); m.section = JSON.parse(b); localStorage.setItem(k, JSON.stringify(m)); }''', bad)
                self.page.goto(self.project.url)
                self.page.wait_for_function(LOADED, timeout=30000)
                self.ev(HELPERS)
                self.ev(HELP)
                self.assertEqual(self.plane()['mode'], 'off')
                self.on()
                self.tap('t-section')

    def test_a_broken_live_plane_leaves_the_saved_one(self):
        self.on()
        self.tap('sec-lock')
        a = self.plane()
        self.memory()
        self.page.goto('about:blank')
        self.page.goto(self.project.url + 'alive')
        self.page.evaluate("""() => { const k = Object.keys(localStorage).find((x) => x.startsWith('view:'));
          const m = JSON.parse(localStorage.getItem(k)); m.section.live = { turn: [0, 0, 1], distance: 1 }; localStorage.setItem(k, JSON.stringify(m)); }""")
        self.page.goto(self.project.url)
        self.page.wait_for_function(LOADED, timeout=30000)
        self.ev(HELPERS)
        self.ev(HELP)
        b = self.plane()
        self.assertEqual((b['mode'], b['saved']), ('locked', True))
        self.same_plane(b, a)

    def test_an_open_comment_keeps_its_cut(self):
        for saved in (False, True):
            with self.subTest(saved=saved):
                self.on() if not saved else (self.tap('t-section') if self.plane()['mode'] == 'off' else None)
                self.turn()
                if saved:
                    self.tap('sec-lock')
                    self.tap('sec-lock')
                    self.turn(-60, 20)
                self.comment()
                a = self.plane()
                self.reload()
                self.until('() => viewer.notes.isOpen && viewer.view.locked')
                b = self.plane()
                self.assertEqual((b['mode'], b['saved']), ('unlocked', saved))
                self.same_plane(b, a, 1e-4)
                self.assertGreater(self.ev('() => viewer.section.caps.size'), 0)
                note = self.save()
                self.assertNear(note['section']['normal'], a['normal'], 1e-3)
                self.assertNear(note['section']['distance_mm'], a['distance'], 0.02)


    def test_an_open_comment_comes_back_locked(self):
        self.on()
        self.tap('sec-lock')
        self.turn()
        self.comment()
        a = self.plane()
        self.reload()
        self.until('() => viewer.notes.isOpen && viewer.view.locked')
        b = self.plane()
        self.assertEqual((b['mode'], b['saved']), ('locked', True))
        self.same_plane(b, a, 1e-4)

    def test_an_open_comment_in_a_window_of_another_size(self):
        """A plane at a slant to the screen: the view's middle comes back late, and the plane doesn't go with it."""
        self.on()
        self.tilt()
        self.comment()
        a = self.plane()
        self.reload(viewport={'width': 760, 'height': 620})
        self.until('() => viewer.notes.isOpen && viewer.view.locked')
        self.same_plane(self.plane(), a, 1e-4)
        self.save()
        self.same_plane(self.plane(), a, 1e-4)


class MeasureTest(Cut):
    """Measure beside a cut."""

    def make(self):
        return boxes(('B', (0, 0, 0, 40, 40, 40), GREEN), ('C', (60, 0, 0, 100, 40, 10), BLUE))

    def setUp(self):
        super().setUp()
        self.open()
        self.look(0.3, -1, 0.8)

    def pick(self, p):
        x, y = self.ev('(p) => T.screen(p)', list(p))
        self.page.mouse.click(x, y)

    def picks(self):
        return self.ev('() => viewer.measure.state().picks')

    def target(self, p):
        """What a click at a point of the model would pick: its kind, or None."""
        return self.ev("""(p) => { const r = viewer.view.canvas.getBoundingClientRect(), [x, y] = T.screen(p); T.draw();
          return viewer.measure.target(x - r.left, y - r.top)?.kind ?? null; }""", list(p))

    def test_the_removed_corners_and_edges_are_not_picked(self):
        self.tap('t-measure')
        self.until('() => { const r = viewer.view.canvas.getBoundingClientRect(), [x, y] = T.screen([20, 0, 20]); return viewer.measure.target(x - r.left, y - r.top); }')
        px = self.ev('() => viewer.view.mmPerPx()')
        corner, top, side, face = (3 * px, 0, 40 - 4 * px), (20, 0, 40 - 4 * px), (3 * px, 0, 10), (20, 0, 10)
        self.assertEqual([self.target(p) for p in (corner, top, side, face)], ['corner', 'edge', 'edge', 'face'])
        self.cut((0, 0, 1), 40 - 2 * px)
        self.assertEqual([self.target(p) for p in (corner, top, side, face)], ['edge', 'face', 'edge', 'face'], 'the top corner and edge are gone')
        self.cut((0, 0, 1), 20)
        self.assertIsNone(self.target((20, 20, 20)), 'a cut face has nothing to measure')
        self.pick((20, 0, 10))
        self.assertEqual([p['kind'] for p in self.picks()], ['face'])
        self.pick((20, 20, 20))
        self.assertEqual([p['kind'] for p in self.picks()], ['face'], 'as a click beside the model: nothing more is picked')

    def test_the_mark_of_a_pick_stays_on_the_kept_half(self):
        self.tap('t-measure')
        up = '() => S.patch([20, 0, 30], 5)'
        self.cut((0, 0, 1), 20)
        bare = self.ev(up)
        kept = self.patch((20, 0, 10), 5)
        self.pick((20, 0, 10))
        self.assertNotEqual(self.patch((20, 0, 10), 5), kept, 'the picked face is colored')
        self.assertEqual(self.ev(up), bare, 'up to the plane')
        px = self.ev('() => viewer.view.mmPerPx()')
        at = """(p) => { const r = viewer.view.canvas.getBoundingClientRect(), [x, y] = T.screen(p), t = viewer.measure.target(x - r.left, y - r.top); return [t.kind, t.point[2]]; }"""
        self.cut((0, 0, 1), 15)
        kind, z = self.ev(at, [3 * px, 0, 8])
        self.assertEqual(kind, 'edge')
        self.assertLess(z, 15, 'the middle of the edge, at 20, is cut away')

    def test_the_mark_of_a_pick_made_before_is_cut_and_whole_again(self):
        self.tap('t-measure')
        self.until('() => { const r = viewer.view.canvas.getBoundingClientRect(), [x, y] = T.screen([20, 0, 10]); return viewer.measure.target(x - r.left, y - r.top); }')
        up = '() => S.patch([20, 0, 30], 5)'
        self.pick((20, 0, 10))
        self.page.mouse.move(5, 790)
        whole = self.ev(up)
        planes = '() => { T.draw(); return viewer.measure.overlay.children.map((o) => (o.material.clippingPlanes ?? []).length); }'
        self.assertEqual(self.ev(planes), [0])
        self.cut((0, 0, 1), 20)
        self.assertEqual(self.ev(planes), [1])
        self.assertNotEqual(self.ev(up), whole)
        self.tap('t-section')
        self.assertEqual(self.ev(planes), [0])
        self.assertEqual(self.ev(up), whole)

    def test_picks_from_before_the_cut_stay(self):
        self.tap('t-measure')
        self.pick([20, 0, 10])
        self.pick([80, 0, 5])
        a = self.picks()
        self.assertEqual(len(a), 2)
        self.cut((0, 0, 1), 20)
        self.assertEqual(self.picks(), a)
        self.tap('t-section')
        self.assertEqual(self.picks(), a)

    def test_both_tools_work_alone(self):
        pg = self.page
        self.on()
        self.tap('t-measure')
        on = lambda: [('on' in (pg.get_attribute('#' + i, 'class') or '').split()) for i in ('t-section', 't-measure')]
        self.assertEqual(on(), [True, True])
        a = self.plane()
        self.tap('t-measure')
        self.assertEqual(on(), [True, False])
        self.same_plane(self.plane(), a)
        self.tap('t-measure')
        self.tap('t-section')
        self.assertEqual(on(), [False, True])


class SpaceMouseTest(Cut):
    """The 3D mouse with a cut, through viewer.nav as its library drives it."""

    def setUp(self):
        super().setUp()
        self.open()

    def nav(self, axis, angle, pan=(0, 0, 0), steps=10):
        self.ev('''([axis, angle, pan, steps]) => { const nav = viewer.nav, M = T.M, V = T.V, P = new V(0, 0, 25);
          const base = new M().fromArray(nav.getViewMatrix());
          for (let k = 1; k <= steps; k++) {
            const m = new M().makeTranslation(pan[0] * k, pan[1] * k, pan[2] * k).multiply(new M().makeTranslation(P.x, P.y, P.z))
              .multiply(new M().makeRotationAxis(new V(...axis).normalize(), angle * k)).multiply(new M().makeTranslation(-P.x, -P.y, -P.z)).multiply(base);
            nav.setViewMatrix(m.elements); T.draw();
          } }''', [list(axis), angle, list(pan), steps])

    def test_a_locked_plane_stays(self):
        self.on()
        self.tap('sec-lock')
        a, cam = self.plane(), self.state()
        self.nav((0.2, 0.4, 1), 0.03, (0.5, 0.2, 0.1))
        self.same_plane(self.plane(), a)
        self.assertGreater(math.dist(self.state()['q'], cam['q']), 0.05, 'the view has the mouse')

    def test_a_pan_moves_the_plane_along_its_normal(self):
        """What of the push goes along the normal, as the person sees it, moves the plane; the view stays."""
        self.square_on()
        a, s = self.plane(), self.state()
        self.nav((0, 0, 1), 0, [0.7 * x + 0.4 * y for x, y in zip(s['right'], s['up'])])
        self.same_plane(self.plane(), a, 1e-3, 'a push across a plane that faces the person')
        self.tilt()
        a = self.plane()
        for way in ('right', 'up'):
            with self.subTest(way):
                n = sum(x * y for x, y in zip(a['normal'], s[way]))
                self.assertGreater(abs(n), 0.1)
                self.nav((0, 0, 1), 0, [0.5 * x for x in s[way]])
                b = self.plane()
                self.assertNear(b['normal'], a['normal'], 1e-6)
                self.assertNear(b['distance'] - a['distance'], -5 * n, 1e-2, 'the view panned one way shows the model going the other')
                a = b
        t = self.state()
        self.assertNear(t['target'] + t['q'] + [t['half']], s['target'] + s['q'] + [s['half']], 1e-6, 'the view stays')

    def test_a_zoom_moves_the_plane(self):
        """In brings it nearer the person and out takes it away, however the plane is turned; the view stays."""
        self.on()
        zoom = lambda f: self.ev('(f) => { viewer.nav.setViewExtents(viewer.nav.getViewExtents().map((x) => x * f)); T.draw(); }', f)
        for flipped in (False, True):
            with self.subTest(flipped=flipped):
                s, a = self.state(), self.plane()
                zoom(0.9)
                b = self.plane()
                zoom(1 / 0.9)
                zoom(1 / 0.9)
                c = self.plane()
                sign = sum(x * y for x, y in zip(a['normal'], a['back']))
                self.assertGreater((b['distance'] - a['distance']) * sign, 0.5)
                self.assertLess((c['distance'] - a['distance']) * sign, -0.5)
                self.assertNear(self.state()['half'], s['half'], 1e-9)
                self.assertNear(self.state()['target'], s['target'], 1e-9)
                self.tap('sec-flip')
        self.tap('sec-lock')
        a, half = self.plane(), self.state()['half']
        zoom(0.9)
        self.same_plane(self.plane(), a)
        self.assertNear(self.state()['half'], 0.9 * half, 1e-3)

    def test_a_turn_turns_the_plane(self):
        self.on()
        a, cam = self.plane(), self.state()
        self.nav((0.2, 0.4, 1), 0.02)
        b = self.plane()
        self.assertGreater(math.dist(a['normal'], b['normal']), 0.1)
        self.assertNear(self.state()['q'], cam['q'], 1e-6, 'the view stays')
        self.assertNear(self.state()['half'], cam['half'], 1e-6)
        dot = max(-1, min(1, sum(x * y for x, y in zip(a['normal'], b['normal']))))
        self.assertLessEqual(math.acos(dot), 0.2 + 1e-3)

    def test_a_turn_of_the_plane_leaves_the_middle_of_the_view(self):
        """The driver turns the camera about the model's middle, not the view's: the view stays even so."""
        self.look(0.5, -1, 0.7)
        self.ev('() => { viewer.view.pan(70, 30); T.draw(); }')
        self.on()
        a, s = self.plane(), self.state()
        self.ev("""() => { const v = viewer.view, nav = viewer.nav, M = T.M, P = v.visibleBox().getCenter(new T.V()); nav.getViewMatrix();
          nav.setViewMatrix(new M().makeTranslation(P.x, P.y, P.z).multiply(new M().makeRotationAxis(v.up(), 0.3)).multiply(new M().makeTranslation(-P.x, -P.y, -P.z))
            .multiply(v.camera.matrixWorld.clone()).elements); T.draw(); }""")
        t = self.state()
        self.assertNear(t['target'] + t['q'], s['target'] + s['q'], 1e-2)
        self.assertGreater(math.dist(self.plane()['normal'], a['normal']), 0.1)

    def test_the_plane_turns_the_way_the_hand_does(self):
        """As the model would under the same push: the view turned by an angle shows the plane turned by minus it."""
        self.square_on()
        s = self.state()
        self.nav(s['up'], 0.02)
        n = self.plane()['normal']
        self.assertNear([sum(x * y for x, y in zip(n, s['right']))], [-math.sin(0.2)], 0.01)
        self.assertNear([sum(x * y for x, y in zip(n, s['up']))], [0], 1e-3)

    def test_a_long_push_of_the_plane_keeps_the_camera_at_its_distance(self):
        self.on()
        r = self.state()['right']
        far, near = self.ev('''(r) => { const v = viewer.view, nav = viewer.nav, was = v.distance();
          nav.getViewMatrix(); const m = v.camera.matrixWorld.clone(); m.elements[12] += 400 * r[0]; m.elements[13] += 400 * r[1]; m.elements[14] += 400 * r[2];
          nav.setViewMatrix(m.elements); return [v.camera.position.distanceTo(v.target), was]; }''', r)
        self.assertNear(far, near, 1e-3)

    def test_look_at_meets_the_cut(self):
        self.ev('() => S.look(0, 0, 1)')
        self.cut((0, 0, 1), 3)
        got = self.ev('''() => { const nav = viewer.nav; nav.setLookFrom([20, -15, 500]); nav.setLookDirection([0, 0, -1]); return nav.getLookAt(); }''')
        self.assertNear(got, [20, -15, 3], 1e-3)
        self.ev('() => viewer.section.off()')
        got = self.ev('''() => { const nav = viewer.nav; nav.setLookFrom([20, -15, 500]); nav.setLookDirection([0, 0, -1]); return nav.getLookAt(); }''')
        self.assertGreater(got[2], 3)


class StepTest(Cut):
    """A STEP board is closed and gets filled cut faces."""
    reads_step = True

    def make(self):
        return Made({'board.step': BOARD}, [{'name': 'Board', 'step': 'board.step'}])

    def test_the_board(self):
        self.open()
        self.until('() => viewer.parts.leaves.has("Board / PCB")')
        self.look(0, 0, 1)
        self.cut((0, 0, 1), -0.8)
        kinds = self.ev('() => Object.fromEntries(viewer.section.caps)')
        self.assertEqual(kinds.get('Board / PCB'), 'cap', kinds)
        self.assertEqual(self.ev('() => S.hit([20, 2, -0.8])')['path'], 'Board / PCB')
        self.tap('sec-lock')
        l, t, r, b = self.ev('() => S.pool()')
        x, y, x2, y2 = self.ev('''() => { const b = new T.Box().setFromObject(viewer.parts.leaves.get('Board / PCB').obj), q = [];
          for (const x of [b.min.x, b.max.x]) for (const y of [b.min.y, b.max.y]) q.push(T.screen([x, y, -0.8]));
          const c = viewer.view.canvas.getBoundingClientRect(), xs = q.map((p) => p[0] - c.left), ys = q.map((p) => p[1] - c.top);
          return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)]; }''')
        self.assertTrue(l < x and t < y and r > x2 and b > y2, ('the puddle is around the cut', (l, t, r, b), (x, y, x2, y2)))


class DecalsCutTest(DecalsBase):
    """Decals are cut with their part and are in no list of the note."""

    def test_a_decal_is_cut(self):
        self.open()
        self.ev(HELP)
        self.look_from(0, -1, 0)
        self.ev('() => { S.cut([0, -1, 0], 0); T.draw(); }')
        self.assertEqual(self.ev('() => viewer.section.note().cuts.concat(viewer.section.note().cut_away).filter((p) => p.startsWith("Decals"))'), [])
        self.assertGreater(self.ev('() => [...viewer.parts.decals.values()].filter((d) => d.obj).length'), 0)
        self.assertTrue(self.ev('() => [...viewer.parts.decals.values()].filter((d) => d.obj).every((d) => d.obj.material.clippingPlanes && d.obj.material.clippingPlanes === d.obj.parent.children[0].material.clippingPlanes)'))
        self.ev('() => { S.cut([1, 0, 0], 30); T.draw(); }')
        self.look_from(0, -1, 0)
        kept, gone = self.colors([tl.on_tube(26.2, 7.8), tl.on_tube(32.8, 10)])        # both blue in the whole picture
        self.assertTrue(tl.blue(kept) and not tl.blue(gone), (kept, gone))
        self.ev('() => { viewer.section.off(); T.draw(); }')
        self.assertTrue(self.ev('() => [...viewer.parts.decals.values()].filter((d) => d.obj).every((d) => !d.obj.material.clippingPlanes)'))
        self.assertTrue(tl.blue(self.colors([tl.on_tube(32.8, 10)])[0]))


# ---------------------------------------------------------------------------------------------
class BarTest(unittest.TestCase):
    """The bar in every window, beside the Customizer, Measure, the toast, the badge and a comment."""

    @classmethod
    def setUpClass(cls):
        cls.project = tc.Project()
        cls.ctx = tv.new_context(viewport=WIDE)

    @classmethod
    def tearDownClass(cls):
        cls.ctx.close()
        cls.project.close()

    def setUp(self):
        self.errors = []
        self.page = None

    def tearDown(self):
        if self.page:
            self.page.close()
        self.assertEqual(self.errors, [])

    def ev(self, js, arg=None):
        return self.page.evaluate(js, arg)

    def open(self, w, h):
        if self.page:
            self.page.close()
        self.page = pg = self.ctx.new_page()
        pg.set_viewport_size({'width': w, 'height': h})
        pg.on('pageerror', lambda e: self.errors.append(str(e)))
        pg.goto(self.project.url)
        pg.wait_for_function(LOADED, timeout=30000)
        self.ev(HELPERS)
        self.ev(HELP)
        pg.wait_for_function('() => !document.getElementById("t-custom").hidden')
        return pg

    def start(self):
        """The cut on, without the click on a part."""
        self.ev('() => { viewer.section.start(true); T.draw(); }')

    def set_tools(self, custom, measure):
        for id, want in (('t-custom', custom), ('t-measure', measure)):
            if ('on' in (self.page.get_attribute('#' + id, 'class') or '').split()) != want:
                self.page.click('#' + id)
        self.page.wait_for_function('() => { const s = S.rect("#stage"), b = S.rect("#secbar"); return !b || document.getElementById("secbar").classList.contains("part") || b.left >= s.left && b.right <= s.right; }')
        self.settle()

    def settle(self):
        """Until the bar has followed the window: its place comes with a frame, and a busy machine is slow to draw one."""
        still = self.ev('''async () => { let was = '', still = 0;
          for (let i = 0; i < 300 && still < 8; i++) { await new Promise(requestAnimationFrame);
            const now = JSON.stringify(['#secbar', '#stage', '#cubebox'].map((q) => S.rect(q))); still = now === was ? still + 1 : 0; was = now; }
          return still; }''')
        self.assertEqual(still, 8, 'the bar never came to rest')

    def overlap(self, a, b):
        """b may be out of sight; a, the thing checked, may not."""
        self.assertIsNotNone(a)
        return b is not None and min(a['right'], b['right']) - max(a['left'], b['left']) > 0.5 and min(a['bottom'], b['bottom']) - max(a['top'], b['top']) > 0.5

    def rect(self, q):
        return self.ev('(q) => S.rect(q)', q)

    def check(self, wide, asking=False):
        bar = self.rect('#secbar')
        self.assertIsNotNone(bar)
        items = self.ev('''() => [...document.querySelectorAll('#secbar .s-head > *, #secbar .s-body > *')].map((e) => ({ id: e.id, r: S.rect(e) })).filter((x) => x.r && x.r.right > x.r.left)''')
        ids = {i['id'] for i in items}
        if asking:
            self.assertEqual(ids, {'sec-title', 'sec-ask', 'sec-close'}, 'the name, what to do and the way out')
        else:
            self.assertLessEqual({'sec-title', 'sec-lock', 'sec-depth-l', 'sec-slider', 'sec-flip', 'sec-reset'}, ids, 'the name and every control are there')
            self.assertIsNotNone(self.rect('#sec-depth'))
        self.assertIn(self.page.inner_text('#sec-title'), ('Section view', 'Section'))
        self.assertTrue(self.ev('() => [...document.querySelectorAll("#sec-title, #sec-ask")].every((e) => e.scrollWidth <= e.clientWidth || !e.clientWidth)'))
        mids = [(i['r']['top'] + i['r']['bottom']) / 2 for i in items]
        self.assertEqual(self.ev('() => [...document.querySelectorAll("#secbar .sb")].filter((e) => e.scrollWidth > e.clientWidth).map((e) => e.id)'), [], 'no button is squeezed')
        for i, a in enumerate(items):
            self.assertGreaterEqual(a['r']['left'], bar['left'] - 0.5, a)
            self.assertLessEqual(a['r']['right'], bar['right'] + 0.5, a)
            for b in items[i + 1:]:
                self.assertFalse(self.overlap(a['r'], b['r']), (a, b))
        if not asking:
            slider = self.rect('#sec-slider')
            self.assertGreaterEqual(slider['right'] - slider['left'], 50)
        if wide:
            self.assertNear(bar['bottom'] - bar['top'], 44, 2)
            self.assertLessEqual(bar['right'] - bar['left'], 861, 'no longer than it needs')
            self.assertLess(max(mids) - min(mids), 6, 'one row')
            stage = self.rect('#stage')
            self.assertTrue(stage['left'] <= bar['left'] and bar['right'] <= stage['right'] and bar['bottom'] <= stage['bottom'], (stage, bar))
            self.ev('() => { for (const id of ["toast", "unseen"]) { const e = document.getElementById(id); e.hidden = false; clearTimeout(e.timer); if (!e.textContent) e.textContent = "Something to say"; } }')
            for q in ('#tools', '#scale', '#cubebox', '#toast', '#unseen', '#panel', '#cz'):
                r = self.rect(q)
                if q not in ('#panel', '#cz'):
                    self.assertIsNotNone(r, q)
                self.assertFalse(self.overlap(bar, r), q)
            self.assertFalse(self.overlap(self.rect('#toast'), self.rect('#unseen')))
            for q in ('#tools', '#scale', '#panel'):
                self.assertFalse(self.overlap(self.rect('#cubebox'), self.rect(q)), 'the cube over ' + q)
            self.assertFalse(self.overlap(self.rect('#tools'), self.rect('#panel')), 'the tools over the list')
        else:
            self.assertTrue(self.ev('''() => { const c = document.getElementById('cz'), k = [...c.children], b = document.getElementById('secbar');
              return b.classList.contains('part') && b.parentElement === c && ['measure', 'cz-head'].every((id) => { const e = document.getElementById(id); return !e || !c.contains(e) || b.compareDocumentPosition(e) & 4; }) && !c.hidden && k.length > 0; }'''))
            self.assertLessEqual(self.rect('#stage canvas')['bottom'], self.rect('#cz')['top'] + 1)

    def assertNear(self, a, b, tol):
        self.assertLessEqual(abs(a - b), tol, '%s vs %s' % (a, b))

    def test_every_window(self):
        for w, h in ((1900, 900), (1280, 800), (900, 700), (700, 800), (600, 800), (390, 844)):
            self.open(w, h)
            self.start()
            for custom, measure in ((False, False), (True, False), (False, True), (True, True)):
                with self.subTest(size=(w, h), custom=custom, measure=measure):
                    self.set_tools(custom, measure)
                    self.check(w >= 700)

    def test_it_asks_in_every_window(self):
        for w, h in ((1900, 900), (1280, 800), (900, 700), (700, 800), (700, 420), (600, 800), (390, 844), (320, 640)):
            self.open(w, h)
            self.page.click('#t-section')
            for custom, measure in ((False, False), (True, False), (False, True), (True, True)):
                with self.subTest(size=(w, h), custom=custom, measure=measure):
                    self.set_tools(custom, measure)
                    self.assertTrue(self.ev('() => viewer.section.asking'))
                    self.check(w >= 700, asking=True)

    def test_at_the_bottom_while_a_shorter_row_fits(self):
        self.open(920, 700)
        self.set_tools(False, False)
        self.start()
        stage, bar = self.rect('#stage'), self.rect('#secbar')
        self.assertNear(stage['bottom'] - bar['bottom'], 12, 1)
        self.check(True)

    def test_below_the_scale_and_the_cube_when_it_does_not_fit_between(self):
        self.open(760, 800)
        self.set_tools(False, False)
        was = [self.rect(q)['bottom'] for q in ('#corner', '#cubebox')]
        self.start()
        self.page.wait_for_timeout(120)
        stage, bar = self.rect('#stage'), self.rect('#secbar')
        self.assertNear(stage['bottom'] - bar['bottom'], 12, 1)
        for q in ('#scale', '#corner', '#cubebox'):
            self.assertNear(bar['top'] - self.rect(q)['bottom'], 12, 1)
            self.assertFalse(self.overlap(self.rect(q), self.rect('#toast')), 'the hint covers no tool')
        self.page.click('#t-section')
        self.page.wait_for_timeout(120)
        for q, y in zip(('#corner', '#cubebox'), was):
            self.assertNear(self.rect(q)['bottom'], y, 0.5)

    def test_it_stays_put_while_the_view_zooms_and_the_plane_moves(self):
        """The scale gets longer and shorter with the zoom."""
        for w in (900, 960, 1040, 1100, 1180, 1280, 1500):
            with self.subTest(w):
                self.open(w, 800)
                self.set_tools(False, False)
                self.start()
                got = self.ev('''async () => { const s = viewer.section, v = viewer.view, bars = new Set(), scales = new Set();
                  const look = async () => { T.draw(); for (let i = 0; i < 3; i++) await new Promise(requestAnimationFrame);
                    bars.add(JSON.stringify(S.rect('#secbar'))); const r = S.rect('#scale'); scales.add(Math.round(r.right - r.left)); };
                  for (let i = 0; i < 40; i++) { v.half *= 0.85; await look(); }
                  for (const d of [s.span * 1.02, s.span / 2, -1]) { s.setDepth(d); await look(); }
                  s.lock(); await look(); s.unlock(); s.setDepth(s.span * 1.02); await look();
                  return { bars: [...bars], scales: [...scales] }; }''')
                self.assertGreater(max(got['scales']) - min(got['scales']), 60, 'the scale did change')
                self.assertLessEqual(max(got['scales']), 222, 'the room kept for it (section-bar.js)')
                self.assertEqual(len(got['bars']), 1, got['bars'])

    def test_a_long_number_fits_its_box(self):
        self.open(1280, 800)
        self.set_tools(False, False)
        self.start()
        for depth, says in ((8.126, '8.13'), (289.891, '289.9'), (2345.678, '2346')):
            self.ev('''(d) => { const s = viewer.section; Object.defineProperty(s, 'depth', { get: () => d, configurable: true });
              Object.defineProperty(s, 'span', { get: () => 9999, configurable: true }); s.onShow(); }''', depth)
            self.assertEqual(self.page.input_value('#sec-depth'), says)
            self.assertTrue(self.ev('() => { const e = document.getElementById("sec-depth"); return e.scrollWidth <= e.clientWidth; }'), says)

    def test_a_low_window_keeps_the_list_and_measure(self):
        seen = lambda q, card: self.ev("""([q, card]) => { const a = S.rect(q), b = S.rect(card);
          return a && b ? Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) : 0; }""", [q, card])
        for w, h in ((844, 390), (700, 420), (1000, 480)):
            self.open(w, h)
            self.start()
            for custom, measure in ((False, False), (False, True), (True, True)):
                with self.subTest(size=(w, h), custom=custom, measure=measure):
                    self.set_tools(custom, measure)
                    self.check(True)
                    self.assertGreaterEqual(seen('#parts', '#panel'), 47)
                    if measure:
                        self.assertGreaterEqual(seen('#measure', '#cz'), 63)
            self.set_tools(False, False)
            self.page.click('#t-comment')
            self.page.locator('#annotate').wait_for(state='visible')
            self.page.wait_for_timeout(200)
            with self.subTest(size=(w, h), comment=True):
                self.assertGreaterEqual(seen('#parts', '#panel'), 47)

    def test_off_leaves_the_other_cards_as_they_were(self):
        for w, h in ((1280, 800), (760, 800)):
            with self.subTest(size=(w, h)):
                self.open(w, h)
                self.set_tools(True, False)
                self.ev('() => { for (const id of ["toast", "unseen"]) { const e = document.getElementById(id); e.hidden = false; e.textContent = "Something to say"; } }')
                at = lambda: [self.ev('(q) => getComputedStyle(document.querySelector(q)).bottom', q) for q in ('#toast', '#unseen')]
                was = at()
                self.start()
                self.page.wait_for_timeout(120)
                self.assertNotEqual(at(), was)
                self.page.click('#t-section')
                self.page.wait_for_timeout(120)
                self.assertEqual(at(), was)
                self.assertEqual(self.ev('() => ["--sec-top", "--sec-low"].map((p) => document.documentElement.style.getPropertyValue(p))'), ['', ''])

    def test_the_sheet_at_its_lowest_has_room_for_the_bar(self):
        self.open(390, 844)
        self.set_tools(True, True)
        def lowest():
            self.ev('() => { viewer.custom.resizeTo(0); viewer.custom.layout(); }')
            self.page.wait_for_timeout(120)
            return self.ev('() => document.getElementById("cz").offsetHeight')
        without = lowest()
        self.start()
        self.page.wait_for_timeout(120)
        self.assertNear(lowest() - without, self.ev('() => document.getElementById("secbar").offsetHeight'), 1)
        self.ev('() => localStorage.removeItem("cz-height")')

    def test_a_long_measure_panel_ends_above_the_bar(self):
        self.open(700, 800)
        self.set_tools(False, True)
        self.start()
        self.ev('() => { const e = document.createElement("div"); e.style.height = "2000px"; document.getElementById("measure").append(e); }')
        self.page.wait_for_timeout(200)
        cz = self.rect('#cz')
        self.assertGreater(cz['bottom'] - cz['top'], 200)
        self.check(True)

    def test_locked_fits_too(self):
        for w, h in ((1280, 800), (700, 800), (390, 844)):
            with self.subTest(size=(w, h)):
                self.open(w, h)
                self.set_tools(False, False)
                self.start()
                self.ev('() => S.cut([0, 0, 1], 11)')
                self.check(w >= 700)

    def test_with_a_comment_open(self):
        for w, h, apart in ((1280, 800, True), (390, 844, False)):       # on a phone the comment takes the foot of the page
            with self.subTest(size=(w, h)):
                self.open(w, h)
                self.set_tools(False, False)
                self.start()
                self.page.click('#t-comment')
                self.page.locator('#annotate').wait_for(state='visible')
                self.page.wait_for_timeout(200)
                bar, note = self.rect('#secbar'), self.rect('#annotate')
                if apart:
                    self.assertFalse(self.overlap(bar, note))
                else:
                    self.assertFalse(self.overlap(self.rect('#cz'), note), 'the comment covers none of the controls')
                self.assertLessEqual(bar['bottom'], h)

    def test_each_step_of_dropping_words_is_reached(self):
        self.open(1280, 800)
        self.start()
        self.page.click('#sec-lock')
        seen = {}
        for custom in (False, True):
            self.page.set_viewport_size({'width': 1280, 'height': 800})
            self.set_tools(custom, False)
            for w in range(1280, 620, -20):
                with self.subTest(width=w, custom=custom):
                    self.page.set_viewport_size({'width': w, 'height': 800})
                    self.page.wait_for_timeout(50)
                    self.settle()
                    if self.ev('() => document.getElementById("secbar").classList.contains("part")'):
                        break
                    self.check(True)
                    seen.setdefault(self.ev('() => ["tight", "tighter", "tightest"].filter((c) => document.getElementById("secbar").classList.contains(c)).length'), (custom, w))
        self.assertEqual(sorted(seen), [0, 1, 2, 3], seen)

    def test_a_long_parts_list_ends_above_the_bar(self):
        project = boxes(*[('Part %d' % i, (12 * i, 0, 0, 12 * i + 10, 10, 10), BLUE) for i in range(40)])
        try:
            for w in (900, 700):
                with self.subTest(width=w):
                    if self.page:
                        self.page.close()
                    self.page = pg = self.ctx.new_page()
                    pg.set_viewport_size({'width': w, 'height': 600})
                    pg.on('pageerror', lambda e: self.errors.append(str(e)))
                    pg.goto(project.url)
                    pg.wait_for_function(LOADED, timeout=30000)
                    self.ev(HELPERS)
                    self.ev(HELP)
                    self.start()
                    pg.wait_for_timeout(200)
                    panel, bar = self.rect('#panel'), self.rect('#secbar')
                    self.assertGreater(panel['bottom'], 300)
                    self.assertFalse(self.overlap(bar, panel), (bar, panel))
        finally:
            self.page.close()
            self.page = None
            project.close()

    def test_a_resize_keeps_the_state(self):
        pg = self.open(1280, 800)
        self.set_tools(False, False)
        self.start()
        pg.click('#sec-lock')
        a = self.ev('() => S.plane()')
        for w, part in ((390, True), (1280, False)):
            pg.set_viewport_size({'width': w, 'height': 800})
            pg.wait_for_function('(p) => document.getElementById("secbar").classList.contains("part") === p', arg=part)
            b = self.ev('() => S.plane()')
            for k in ('mode', 'saved', 'normal', 'distance'):
                self.assertEqual(b[k], a[k])
            self.assertEqual(self.ev('() => document.getElementById("secbar").parentElement.id'), 'cz' if part else 'stage')
            self.assertEqual(pg.is_visible('#cz'), part)
        pg.set_viewport_size({'width': 390, 'height': 800})
        pg.wait_for_function('() => document.getElementById("secbar").classList.contains("part")')
        pg.click('#sec-close')
        self.assertEqual(self.ev('() => [viewer.section.mode, document.activeElement.id]'), ['off', 't-section'])
        self.assertFalse(pg.is_visible('#cz'), 'the sheet goes with the last thing in it')

    def test_the_tab_key_follows_the_eye(self):
        order = '''() => [...document.querySelectorAll('#secbar button, #secbar input')].filter((e) => e.getClientRects().length).map((e) => { const r = e.getBoundingClientRect(); return [e.id, Math.round(r.top + r.height / 2), Math.round(r.left)]; })'''
        pg = self.open(1280, 800)
        self.set_tools(False, False)
        self.start()
        for w in (1280, 390, 1280):
            pg.set_viewport_size({'width': w, 'height': 800})
            pg.wait_for_function('(p) => document.getElementById("secbar").classList.contains("part") === p', arg=w < 700)
            got = self.ev(order)
            rows = [(round(y / 12), x) for _, y, x in got]
            self.assertEqual(rows, sorted(rows), got)
            self.assertEqual(len(got), 5 if w > 700 else 6)

    def test_the_focus_stays_with_the_bar(self):
        pg = self.open(1280, 800)
        self.set_tools(False, False)
        focus = lambda: self.ev('() => document.activeElement.id')
        self.start()
        for id in ('sec-flip', 'sec-reset', 'sec-slider'):
            pg.focus('#' + id)
            for w in (390, 1280):
                pg.set_viewport_size({'width': w, 'height': 800})
                pg.wait_for_function('(p) => document.getElementById("secbar").classList.contains("part") === p', arg=w < 700)
                self.assertEqual(focus(), id)
        pg.keyboard.press('s')
        self.assertEqual([self.ev('() => viewer.section.mode'), focus()], ['off', 't-section'], 'S pressed on a control of the bar')
        pg.focus('#t-measure')
        pg.keyboard.press('s')
        pg.keyboard.press('s')
        self.assertEqual(focus(), 't-measure', 'a focus elsewhere is left alone')

    def test_what_a_screen_reader_gets(self):
        pg = self.open(1280, 800)
        self.set_tools(False, False)
        self.start()
        lock = lambda: [pg.get_attribute('#sec-lock', a) for a in ('aria-label', 'aria-pressed')]
        self.assertEqual(lock(), ['Lock', 'false'])
        pg.click('#sec-lock')
        self.assertEqual(lock(), ['Lock', 'true'])
        self.ev('() => viewer.section.setDepth(12.5)')
        self.assertEqual([pg.get_attribute('#sec-slider', 'aria-valuetext'), pg.input_value('#sec-depth')], ['12.5 mm', '12.5'])
        self.assertEqual([pg.get_attribute(i, 'role') for i in ('#sec-ask', '#toast')], ['status'] * 2)
        self.assertEqual(self.ev('() => document.getElementById("sec-ask").textContent'), '', 'no question left to read out')
        self.assertEqual([pg.inner_text('#sec-depth-l'), pg.get_attribute('#sec-depth-l', 'for'), pg.get_attribute('#sec-depth-l', 'title')], ['Depth:', 'sec-slider', 'How deep the cut goes'])
        held = lambda: self.ev('() => [...document.querySelectorAll("#t-section, #secbar button, #secbar input")].map((e) => e.getAttribute("aria-disabled"))')
        self.assertEqual(set(held()), {None})
        self.ev('() => { viewer.view.locked = true; viewer.section.onShow(); }')
        self.assertEqual(set(held()), {'true'})
        self.assertEqual(self.ev('() => document.getElementById("sec-depth-l").title'), LOCKED_WORDS)
        self.ev('() => { viewer.view.locked = false; viewer.section.onShow(); }')
        self.assertEqual(set(held()), {None})

    def test_with_the_customizer(self):
        pg = self.open(1280, 800)
        self.set_tools(True, False)
        self.start()
        on = lambda: [('on' in (pg.get_attribute('#' + i, 'class') or '').split()) for i in ('t-section', 't-custom')]
        self.assertEqual(on(), [True, True])
        a = self.ev('() => S.plane()')
        pg.click('#t-custom')
        self.assertEqual(on(), [True, False])
        b = self.ev('() => S.plane()')
        self.assertEqual((b['mode'], b['saved']), (a['mode'], a['saved']))
        for x, y in zip(a['normal'] + [a['distance']], b['normal'] + [b['distance']]):
            self.assertNear(x, y, 1e-3)
        pg.click('#t-custom')
        pg.click('#t-section')
        self.assertEqual(on(), [False, True])

    def test_a_preview_is_cut(self):
        pg = self.open(1280, 800)
        self.set_tools(True, False)
        self.ev('() => S.cut([0, 0, 1], 5)')
        old = self.ev('() => T.leaf("Body").obj.uuid')
        pg.fill('#czp-width', '52')
        pg.press('#czp-width', 'Enter')
        pg.wait_for_function('(u) => T.leaf("Body").obj && T.leaf("Body").obj.uuid !== u', arg=old, timeout=20000)
        self.ev('() => T.draw()')
        self.assertEqual(self.ev('() => viewer.section.caps.get("Body")'), 'cap')
        self.assertTrue(self.ev('() => T.leaf("Body").obj.children.every((o) => o.material.clippingPlanes === viewer.section.planes)'))


if __name__ == '__main__':
    unittest.main()
