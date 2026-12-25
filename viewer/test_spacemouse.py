"""Browser tests for the 3D mouse (spacemouse.js): the navModel the 3Dconnexion library talks to, and
the dot in the toolbar with its note.

Run from this folder (needs uv):

    uv run -q --no-project --with playwright==1.61.0 python -m unittest test_spacemouse

The library itself never runs here. Moves are made through viewer.nav, the same calls it makes, and
the dot's tests load a small stand-in library of our own, so they never need a real 3D mouse. Its
hash goes in a stand-in pins.js, so the page takes it the way it takes the real one: from the
offline copy or from jsDelivr (answered by the test, never the network).

Most tests share one page per class and put the view back where it starts before each test. The big
table at the top: the library reads the view once when a move starts, then sends where it has taken
that view every frame. A 3D mouse that drifts never ends its move. Each change the viewer makes to
the view (fits, keys, buttons, the cube, the wheel, a drag, Keep Z up) must stay, with the drift
adding on from there.
"""
import json
import math
import shutil
import unittest

import serve
import testkey  # noqa: E402,F401  (the notes key in a temporary home)
import test_viewer as tv
from test_viewer import Base, LOADED, HELPERS, DRIVER, JSDELIVR, ACAO, ASK, PINS, PLATE, POST, BAR, HOOK, ISO


def setUpModule():
    tv.setUpModule()


def tearDownModule():
    tv.tearDownModule()


START = (1, -1.2, 0.9)          # the view the page opens with
MIDDLE = [0, 0, 25]             # the middle of all the parts

# Puts the view back as the page opens it, and makes the library's last read this view.
RESET = r'''() => {
  const v = viewer.view, nav = viewer.nav;
  if (window.D && D.d) D.d.on = false;
  v.stopLook(); v.letGo(); v.keepZUp = false;
  document.getElementById('zup').checked = false;
  viewer.parts.set([...viewer.parts.leaves.values()], 'shown');
  v.setLook(new T.V(1, -1.2, 0.9), false);
  document.activeElement?.blur?.();
  T.draw(); nav.getViewMatrix(); nav.getViewExtents();
}'''

# A 3D mouse that drifts, the way the library drives the page, and a check of where the view must be.
# kind: pan (moves sideways), turn (turns about MIDDLE) or zoom.
# Each frame it sends the view it read at the start, taken k steps on, and the size it read, scaled.
# It notes the last change the viewer made: a look (fit, cube, keys) at its end, or the view right
# after a wheel, pointer or checkbox event. A step sent while a look runs is overwritten by it.
HARNESS = r'''() => {
  const v = viewer.view, nav = viewer.nav, V = T.V, M = T.M, Q = v.camera.quaternion.constructor, Z = new V(0, 0, 1);
  const PIVOT = new V(0, 0, 25), AXIS = new V(0.3, 0.5, 1).normalize(), ANG = 0.004;
  const PAN = new V(1, 0.7, 0.4).normalize().multiplyScalar(0.05), ZOOM = 1.004;
  const snap = () => ({ q: v.camera.quaternion.clone(), target: v.target.clone(), half: v.half });
  const basis = (q) => [new V(1, 0, 0).applyQuaternion(q), new V(0, 1, 0).applyQuaternion(q), new V(0, 0, 1).applyQuaternion(q)];
  const levelled = (back) => {
    const fwd = back.clone().negate(), right = new V().crossVectors(fwd, Z).normalize();
    return [right, new V().crossVectors(right, fwd).normalize(), back.clone()];
  };
  const across = (t, back) => t.clone().addScaledVector(back, -t.dot(back));
  const ser = (s) => s && { target: s.target.toArray(), half: s.half,
    right: basis(s.q)[0].toArray(), up: basis(s.q)[1].toArray(), back: basis(s.q)[2].toArray() };
  const turnAt = (a) => new M().makeTranslation(PIVOT.x, PIVOT.y, PIVOT.z).multiply(new M().makeRotationAxis(AXIS, a))
    .multiply(new M().makeTranslation(-PIVOT.x, -PIVOT.y, -PIVOT.z));
  window.D = {
    d: null,
    start(kind) {
      const d = D.d = { kind, on: true, k: 0, end: null, after: 0, pre: {},
        base: new M().fromArray(nav.getViewMatrix()), ext: nav.getViewExtents() };
      const step = () => {
        if (!d.on) return;
        d.k++;
        if (v.look) { d.end = { q: v.look.q1.clone(), target: v.look.p1.clone(), half: v.look.h1 }; d.after = 0; }
        else if (d.end) d.after++;
        let m = d.base.clone();
        if (kind === 'pan') m = new M().makeTranslation(PAN.x * d.k, PAN.y * d.k, PAN.z * d.k).multiply(m);
        if (kind === 'turn') m = turnAt(ANG * d.k).multiply(m);
        const s = kind === 'zoom' ? ZOOM ** d.k : 1;
        nav.setViewMatrix(m.elements);
        nav.setViewExtents(d.ext.map((x) => x * s));
        requestAnimationFrame(step);
      };
      requestAnimationFrame(step);
    },
    check() {
      const d = D.d;
      d.on = false;
      if (!d.end) return { after: -1 };
      const r = new Q().setFromAxisAngle(AXIS, ANG), q = d.end.q.clone(), t = d.end.target.clone();
      let h = d.end.half;
      for (let i = 0; i < d.after; i++) {
        if (d.kind === 'pan') t.add(PAN);
        if (d.kind === 'turn') { q.premultiply(r); t.sub(PIVOT).applyQuaternion(r).add(PIVOT); }
        if (d.kind === 'zoom') h *= ZOOM;
      }
      let want = basis(q);
      if (v.keepZUp) want = levelled(want[2]);
      const got = basis(v.camera.quaternion), back = got[2];
      return { after: d.after, k: d.k,
        dq: Math.max(...want.map((w, i) => w.distanceTo(got[i]))),
        dt: across(t, back).distanceTo(across(v.target.clone(), back)),
        dh: Math.abs(v.half / h - 1),
        end: ser(d.end), now: ser(snap()), pre: Object.fromEntries(Object.entries(d.pre).map(([k, s]) => [k, ser(s)])) };
    },
  };
  const mark = () => { const d = D.d; if (d && d.on && !v.look) { d.end = snap(); d.after = 0; } };
  const pre = (e) => { const d = D.d; if (d && d.on) d.pre[e.type] = snap(); };
  for (const type of ['wheel', 'pointermove', 'pointerdown', 'pointerup', 'change']) {
    addEventListener(type, mark);           // after the viewer's own handlers
    addEventListener(type, pre, true);      // before them
  }
}'''

# The start view moved a little sideways, zoomed out and rolled, so a fit or Keep Z up has work to do.
MESS = r'''(dir) => {
  const v = viewer.view, Q = v.camera.quaternion.constructor;
  v.setLook(new T.V(...dir), false);
  v.target.addScaledVector(v.right(), 8).addScaledVector(v.up(), -5);
  v.half *= 1.4;
  v.camera.quaternion.premultiply(new Q().setFromAxisAngle(v.back(), 0.25));
  T.draw(); viewer.nav.getViewMatrix(); viewer.nav.getViewExtents();
}'''


def norm(v):
    n = math.sqrt(sum(x * x for x in v))
    return [x / n for x in v]


def sub(a, b):
    return [x - y for x, y in zip(a, b)]


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


class Shared(Base):
    """One page for the whole class. Each test starts from the view the page opens with."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.perrs = []
        page = cls.spage = cls.ctx.new_page()
        page.on('pageerror', lambda e: cls.perrs.append(str(e)))
        page.goto(cls.shared.url)
        page.wait_for_function(LOADED, timeout=30000)
        page.evaluate(HELPERS)
        page.evaluate(HARNESS)

    @classmethod
    def tearDownClass(cls):
        cls.spage.close()
        super().tearDownClass()

    def setUp(self):
        super().setUp()
        self.page = self.spage
        self.errors = self.perrs
        self.errors.clear()
        self.page.mouse.move(1000, 30)          # off the list and the parts
        self.ev(RESET)

    def tearDown(self):
        self.page = None                         # the class closes it
        super().tearDown()

    def basis_near(self, a, b, tol, msg=None):
        for k in ('right', 'up', 'back'):
            self.assertNear(a[k], b[k], tol, msg)

    def empty_spot(self):
        for x, y in ((1150, 150), (1100, 400), (700, 60), (1150, 700)):
            if self.ev('([x, y]) => document.elementFromPoint(x, y) === viewer.view.canvas && !T.hitAt(x, y)', [x, y]):
                return x, y
        self.fail('no empty spot found')


# ---------------------------------------------------------------------------------------------
# The main table: (each view change the viewer makes) x (a 3D mouse drifting by pan, turn or zoom).

FACES = {'right': (1, 0, 0), 'left': (-1, 0, 0), 'back': (0, 1, 0), 'front': (0, -1, 0), 'top': (0, 0, 1), 'bottom': (0, 0, -1)}
ROWS = {'plate': (PLATE, [0, 0, 3]), 'post': (POST, [-20, 0, 28]), 'arm_group': ('Arm', [5, 0, 34]),
        'bar': (BAR, [5, 0, 42]), 'hook': (HOOK, [27, 0, 30])}


def face_start(n):
    """A start view that sees the face with normal n from the side, so a click on it turns the view."""
    others = [i for i in range(3) if not n[i]]
    s = list(n)
    s[others[0]] += 0.45
    s[others[1]] += 0.35
    return s


class DriftTest(Shared):
    """A change made by the viewer while the 3D mouse drifts stays, and the drift adds on from it."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        fold = cls.spage.locator('#parts .row').filter(has=cls.spage.locator('.name', has_text='Arm')).first.locator('.fold')
        if fold.text_content() == '▸':
            fold.click()

    def drift_case(self, kind, change):
        start = FACES[change[5:-5]] if change.startswith('cube_') else START
        self.ev(MESS, face_start(start) if change.startswith('cube_') else list(START))
        self.ev('(k) => D.start(k)', kind)
        self.page.wait_for_timeout(120)
        getattr(self, 'do_' + change.split('_')[0])(change)
        self.wait_look()
        self.page.wait_for_timeout(300)
        r = self.ev('() => D.check()')
        self.assertGreaterEqual(r['after'], 3, 'the drift went on after the change: %s' % r)
        self.assertLess(r['dq'], 1e-6, 'the turn is the change plus the drift')
        self.assertLess(r['dt'], 1e-5, 'the middle of the view is the change plus the drift')
        self.assertLess(r['dh'], 1e-9, 'the size is the change plus the drift')
        self.what_changed(change, r)

    # The changes. Each gets the case's name.
    def do_row(self, change):
        self.row(ROWS[change[4:]][0]).locator('.name').dblclick()

    def do_canvas(self, change):
        spot = self.ev('(p) => T.screen(p)', [30, -20, 6])
        self.assertEqual(self.ev('([x, y]) => T.hitAt(x, y)?.path', spot), self.ev('(n) => T.leaf(n).path', PLATE))
        self.page.mouse.dblclick(*spot)

    def do_key(self, change):
        self.page.keyboard.press({'fit': 'ControlOrMeta+Shift+V', 'iso': 'ControlOrMeta+0'}[change[4:]])

    def do_button(self, change):
        self.page.click('#' + change[7:])

    def do_cube(self, change):
        self.page.mouse.click(*self.ev('(p) => T.cubeSpot(p)', list(FACES[change[5:-5]])))

    def do_wheel(self, change):
        self.page.mouse.move(700, 420)
        self.page.mouse.wheel(0, -200)
        self.page.wait_for_timeout(50)

    def do_drag(self, change):
        self.drag((700, 450), (780, 410))

    def do_zup(self, change):
        self.page.click('#zup')

    def what_changed(self, change, r):
        """The change itself is what it should be."""
        end = r['end']
        if change.startswith('row_'):
            self.assertNear(end['target'], ROWS[change[4:]][1], 1e-4, 'the fit filled the view with the row')
        elif change.startswith('canvas'):
            self.assertNear(end['target'], [0, 0, 3], 1e-4, 'the plate double-clicked fills the view')
        elif change in ('key_fit', 'button_fit'):
            self.assertNear(end['target'], MIDDLE, 1e-4)
        elif change in ('key_iso', 'button_iso'):
            self.assertNear(end['back'], ISO, 1e-5)
            self.assertNear(end['target'], MIDDLE, 1e-4)
        elif change.startswith('cube_'):
            self.assertNear(end['back'], FACES[change[5:-5]], 1e-9)
            self.assertNear(end['target'], MIDDLE, 1e-4)
        elif change == 'wheel_zoom':
            self.assertNear(end['half'] / r['pre']['wheel']['half'], math.exp(-200 * 0.0015), 1e-12, 'one wheel notch')
        elif change == 'drag_turn':
            turned = math.acos(max(-1, min(1, dot(end['back'], r['pre']['pointerdown']['back']))))
            self.assertGreater(turned, 0.3, 'the drag turned the view')
        elif change == 'zup_tick':
            self.assertGreater(abs(r['pre']['change']['right'][2]), 0.1, 'the view was tipped before')
            self.assertLess(abs(r['now']['right'][2]), 1e-9, 'Keep Z up levelled it')
            self.assertGreaterEqual(r['now']['up'][2], 0)


CHANGES = (['row_' + k for k in ROWS] + ['canvas_double_click', 'key_fit', 'key_iso', 'button_fit', 'button_iso']
           + ['cube_%s_face' % f for f in FACES] + ['wheel_zoom', 'drag_turn', 'zup_tick'])
for _kind in ('pan', 'turn', 'zoom'):
    for _change in CHANGES:
        def _test(self, kind=_kind, change=_change):
            self.drift_case(kind, change)
        _test.__name__ = 'test_%s_stays_under_%s_drift' % (_change, _kind)
        _test.__doc__ = '%s, while the 3D mouse drifts by %s' % (_change.replace('_', ' '), _kind)
        setattr(DriftTest, _test.__name__, _test)
del _test, _kind, _change


# ---------------------------------------------------------------------------------------------
class NavModelTest(Shared):
    """Each getter and setter the library calls."""

    # ----- fixed answers -----
    def test_coordinate_system_is_z_up_and_y_into_the_screen(self):
        self.assertEqual(self.ev('() => viewer.nav.getCoordinateSystem()'), [1, 0, 0, 0, 0, 0, -1, 0, 0, 1, 0, 0, 0, 0, 0, 1])

    def test_front_view_looks_along_plus_y(self):
        self.assertEqual(self.ev('() => viewer.nav.getFrontView()'), [1, 0, 0, 0, 0, 0, 1, 0, 0, -1, 0, 0, 0, 0, 0, 1])

    def test_front_view_turn_undoes_the_coordinate_system(self):
        r = self.ev('''() => { const a = new T.M().fromArray(viewer.nav.getCoordinateSystem()), b = new T.M().fromArray(viewer.nav.getFrontView());
          return a.multiply(b).elements; }''')
        self.assertEqual([round(x, 12) + 0 for x in r], [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1])

    def test_units_are_mm_and_there_is_no_floor(self):
        self.assertEqual(self.ev('() => [viewer.nav.getUnitsToMeters(), viewer.nav.getFloorPlane()]'), [0.001, None])

    def test_no_construction_plane_which_would_stop_turns_from_the_top(self):
        self.assertFalse(self.ev("() => 'getConstructionPlane' in viewer.nav"))

    def test_view_is_flat_turns_and_has_no_selection(self):
        self.assertEqual(self.ev('''() => [viewer.nav.getPerspective(), viewer.nav.getViewRotatable(),
                                         viewer.nav.getSelectionEmpty()]'''), [False, True, True])

    # ----- the view matrix -----
    def test_view_matrix_is_the_cameras_turn_and_place(self):
        m = self.ev('() => viewer.nav.getViewMatrix()')
        s = self.state()
        dist = self.ev('() => viewer.view.distance()')
        self.assertNear(m[0:3], s['right'], 1e-12)
        self.assertNear(m[4:7], s['up'], 1e-12)
        self.assertNear(m[8:11], s['back'], 1e-12)
        self.assertNear(m[12:15], [t + b * dist for t, b in zip(s['target'], s['back'])], 1e-9)
        self.assertEqual([m[3], m[7], m[11], m[15]], [0, 0, 0, 1])

    def test_view_matrix_sent_back_50_times_moves_nothing(self):
        before = self.state()
        self.ev('() => { for (let i = 0; i < 50; i++) { viewer.nav.setViewMatrix(viewer.nav.getViewMatrix()); T.draw(); } }')
        after = self.state()
        self.basis_near(after, before, 1e-12)
        self.assertNear(after['target'], before['target'], 1e-9)
        self.assertEqual(after['half'], before['half'])

    def test_front_view_matrix_gives_the_cubes_front_view(self):
        self.ev('() => viewer.nav.setViewMatrix(viewer.nav.getFrontView())')
        s = self.state()
        self.assertNear(s['right'], [1, 0, 0], 1e-12)
        self.assertNear(s['up'], [0, 0, 1], 1e-12)
        self.assertNear(s['back'], [0, -1, 0], 1e-12)

    def test_a_stale_matrix_sent_again_moves_nothing(self):
        # The library sends the same view again after the viewer fitted: that is no step at all.
        r = self.ev('''() => {
          const nav = viewer.nav, m = nav.getViewMatrix();
          m[12] += 5; m[13] -= 3;
          nav.setViewMatrix(m);
          viewer.view.fit(false); T.draw();
          const fitted = T.state();
          nav.setViewMatrix(m); T.draw();
          return [fitted, T.state()]; }''')
        self.basis_near(r[1], r[0], 1e-12)
        self.assertNear(r[1]['target'], r[0]['target'], 1e-9)

    def test_reading_the_view_again_steps_from_it(self):
        # After the viewer moved the view, a fresh read makes the next matrix a step from there.
        r = self.ev('''() => {
          const v = viewer.view, nav = viewer.nav, m = nav.getViewMatrix();
          m[12] += 5; nav.setViewMatrix(m);
          v.target.y += 30; T.draw();
          const t0 = v.target.clone(), back = v.back(), m2 = nav.getViewMatrix();
          m2[12] += 3; nav.setViewMatrix(m2);
          const d = v.target.clone().sub(t0), step = new T.V(3, 0, 0);
          return [d.addScaledVector(back, -d.dot(back)).toArray(), step.addScaledVector(back, -step.dot(back)).toArray()]; }''')
        self.assertNear(r[0], r[1], 1e-9)

    def test_a_turn_step_turns_the_view_the_viewer_set(self):
        # A turn the library sends after the viewer went to ISO turns the ISO view by one step.
        r = self.ev('''() => {
          const v = viewer.view, nav = viewer.nav, base = new T.M().fromArray(nav.getViewMatrix());
          const R = (a) => new T.M().makeRotationAxis(new T.V(0, 0, 1), a);
          nav.setViewMatrix(R(0.2).multiply(base.clone()).elements);
          v.setLook(new T.V(1, -1, 1), false); T.draw();
          nav.setViewMatrix(R(0.5).multiply(base.clone()).elements);
          return [v.back().toArray(), new T.V(1, -1, 1).normalize().applyMatrix4(R(0.3)).toArray()]; }''')
        self.assertNear(r[0], r[1], 1e-12)

    # ----- the view's size -----
    def test_view_extents_are_the_view_box(self):
        r = self.ev('() => [viewer.nav.getViewExtents(), viewer.view.half, viewer.view.width / viewer.view.height, viewer.view.camera.far]')
        e, h, a, far = r
        self.assertNear(e, [-h * a, -h, -far, h * a, h, far], 1e-9)

    def test_view_extents_sent_back_20_times_keep_the_size(self):
        half = self.state()['half']
        self.ev('() => { for (let i = 0; i < 20; i++) viewer.nav.setViewExtents(viewer.nav.getViewExtents()); }')
        self.assertEqual(self.state()['half'], half)

    def test_extents_three_times_as_tall_zoom_out_three_times(self):
        half = self.state()['half']
        self.ev('() => viewer.nav.setViewExtents(viewer.nav.getViewExtents().map((x) => x * 3))')
        self.assertNear(self.state()['half'], half * 3, 1e-9)

    def test_extents_step_from_a_size_the_viewer_set(self):
        r = self.ev('''() => {
          const v = viewer.view, nav = viewer.nav, e = nav.getViewExtents(), h0 = v.half;
          nav.setViewExtents(e.map((x) => x / 2));
          const a = v.half;
          v.half = 100;                                  // the viewer zooms by itself
          nav.setViewExtents(e.map((x) => x / 4));       // one more halving
          return [h0, a, v.half]; }''')
        self.assertNear(r[1], r[0] / 2, 1e-9)
        self.assertNear(r[2], 50, 1e-9)

    def test_only_the_bottom_and_top_count(self):
        r = self.ev('''() => {
          const v = viewer.view, nav = viewer.nav, h = v.half, e = nav.getViewExtents();
          nav.setViewExtents([-999, e[1], -1, 999, e[4], 1]);     // only wider: no change
          const a = v.half;
          nav.setViewExtents([-999, -h, -1, 999, 3 * h, 1]);     // twice as tall, off centre
          return [h, a, v.half]; }''')
        self.assertEqual(r[1], r[0])
        self.assertNear(r[2], 2 * r[0], 1e-9)

    def zero_or_bad(self, bad):
        r = self.ev('''(bad) => {
          const v = viewer.view, nav = viewer.nav, h = v.half, e = nav.getViewExtents();
          nav.setViewExtents(bad === 'nan' ? [-1, NaN, -1, 1, 5, 1] : bad === 'zero' ? [-1, 7, -1, 1, 7, 1] : [-1, 10, -1, 1, -10, 1]);
          const a = v.half;
          nav.setViewExtents(e.map((x) => x * 0.5));           // the next good one steps from the last good one
          return [h, a, v.half]; }''', bad)
        self.assertEqual(r[1], r[0], '%s extents are ignored' % bad)
        self.assertNear(r[2], r[0] * 0.5, 1e-9)

    def test_zero_height_extents_are_ignored(self):
        self.zero_or_bad('zero')

    def test_upside_down_extents_are_ignored(self):
        self.zero_or_bad('negative')

    def test_nan_extents_are_ignored(self):
        self.zero_or_bad('nan')

    # The 3D mouse zooms within the wheel's limits: half stays between 0.05 and 1e7 mm.
    def test_3d_mouse_zoom_stays_in_the_wheels_limits(self):
        r = self.ev('''() => {
          const v = viewer.view, nav = viewer.nav, e = nav.getViewExtents();
          nav.setViewExtents(e.map((x) => x * 1e-6)); const small = v.half;
          nav.getViewExtents(); v.half = 1e6; const e2 = nav.getViewExtents();
          nav.setViewExtents(e2.map((x) => x * 1e3)); return [small, v.half]; }''')
        self.assertGreaterEqual(r[0], 0.05, 'zoomed in past the wheel limit')
        self.assertLessEqual(r[1], 1e7, 'zoomed out past the wheel limit')

    def test_infinite_extents_are_ignored(self):
        r = self.ev('''() => {
          const v = viewer.view, nav = viewer.nav, h = v.half, e = nav.getViewExtents();
          nav.setViewExtents([-1, -Infinity, -1, 1, Infinity, 1]);
          const a = v.half;
          nav.setViewExtents(e);
          return [h, a, v.half]; }''')
        self.assertEqual(r[1], r[0])
        self.assertEqual(r[2], r[0])

    # ----- the pivot -----
    def test_pivot_set_then_read(self):
        self.ev('() => viewer.nav.setPivotPosition([1.5, -2.25, 3])')
        self.assertEqual(self.ev('() => viewer.nav.getPivotPosition()'), [1.5, -2.25, 3])

    def test_setting_the_pivot_does_not_move_the_view(self):
        before = self.state()
        self.ev('() => { viewer.nav.setPivotPosition([100, 100, 100]); T.draw(); }')
        self.assertEqual(self.state(), before)

    def test_default_pivot_is_the_middle_of_the_parts(self):
        self.assertNear(self.ev('() => viewer.nav.getPivotPosition()'), MIDDLE, 1e-6)

    def test_default_pivot_skips_hidden_parts(self):
        self.ev('(n) => viewer.parts.set([T.leaf(n)], "hidden")', PLATE)
        self.assertNear(self.ev('() => viewer.nav.getPivotPosition()'), [1, 0, 28], 1e-5)

    def test_a_fit_clears_the_pivot(self):
        self.ev('() => viewer.nav.setPivotPosition([7, 8, 9])')
        self.page.click('#fit')
        self.wait_look()
        self.assertNear(self.ev('() => viewer.nav.getPivotPosition()'), MIDDLE, 1e-6)

    def test_a_drag_from_empty_space_turns_about_the_pivot_set(self):
        p = [-20, 0, 50]
        self.ev('(p) => viewer.nav.setPivotPosition(p)', p)
        s = self.ev('(p) => T.screen(p)', p)
        q = self.state()['q']
        e = self.empty_spot()
        self.drag(e, (e[0] - 80, e[1] + 40))
        self.assertNotEqual(self.state()['q'], q)
        self.assertNear(self.ev('(p) => T.screen(p)', p), s, 0.5)

    def test_a_drag_from_empty_space_with_no_pivot_turns_about_the_middle(self):
        s = self.ev('(p) => T.screen(p)', MIDDLE)
        e = self.empty_spot()
        self.drag(e, (e[0] - 80, e[1] + 40))
        self.assertNear(self.ev('(p) => T.screen(p)', MIDDLE), s, 0.5)

    # ----- the pointer -----
    def test_pointer_is_read_when_asked(self):
        # Moved once, then zoomed out twice: the point under the pointer is twice as far out.
        r = self.ev('''() => {
          const v = viewer.view, c = v.canvas, r = c.getBoundingClientRect();
          c.dispatchEvent(new PointerEvent('pointermove', { clientX: r.right - 1, clientY: r.top + 1, bubbles: true }));
          const a = new T.V(...viewer.nav.getPointerPosition()).sub(v.target).dot(v.right());
          v.half *= 2; T.draw();
          const b = new T.V(...viewer.nav.getPointerPosition()).sub(v.target).dot(v.right());
          return [a, b]; }''')
        self.assertGreater(r[0], 10)
        self.assertNear(r[1], 2 * r[0], 1e-6)

    def pointer_at(self, fx, fy):
        r = self.ev('''([fx, fy]) => {
          const v = viewer.view, c = v.canvas, r = c.getBoundingClientRect();
          const x = r.left + fx * r.width, y = r.top + fy * r.height;
          c.dispatchEvent(new PointerEvent('pointermove', { clientX: x, clientY: y, bubbles: true }));
          const p = new T.V(...viewer.nav.getPointerPosition()), d = p.clone().sub(v.target);
          return { on: [d.dot(v.right()), d.dot(v.up()), d.dot(v.back())], screen: T.screen(p.toArray()), at: [x, y],
                   half: v.half, aspect: v.width / v.height }; }''', [fx, fy])
        nx, ny = 2 * fx - 1, 1 - 2 * fy
        self.assertNear(r['on'][:2], [nx * r['half'] * r['aspect'], ny * r['half']], 1e-6)
        self.assertNear(r['on'][2], -0.05, 1e-6, 'half way between the camera planes')
        self.assertNear(r['screen'], r['at'], 1e-6, 'the point is under the pointer')


for _name, _fx, _fy in (('top_left', 0, 0), ('top_right', 1, 0), ('bottom_left', 0, 1), ('bottom_right', 1, 1),
                        ('middle', 0.5, 0.5)):
    def _test(self, fx=_fx, fy=_fy):
        self.pointer_at(fx, fy)
    _test.__name__ = 'test_pointer_position_at_the_%s_of_the_canvas' % _name
    setattr(NavModelTest, _test.__name__, _test)


# getLookAt: name, (part, state) to set first, from, direction, the point it hits (None: nothing).
LOOKS = (
    ('post_top_from_above', None, (-18.7, 2.3, 200), (0, 0, -1), [-18.7, 2.3, 50]),
    ('bar_top_from_above', None, (2.3, -1.1, 200), (0, 0, -1), [2.3, -1.1, 46]),
    ('hook_side_from_the_right', None, (100, 1.3, 30), (-1, 0, 0), [30, 1.3, 30]),
    ('plate_top_beside_the_parts', None, (30, 20, 200), (0, 0, -1), [30, 20, 6]),
    ('plate_bottom_from_below', None, (30, 20, -100), (0, 0, 1), [30, 20, 0]),
    ('nothing_in_empty_space', None, (100, 100, 200), (0, 0, -1), None),
    ('nothing_pointing_away', None, (2.3, -1.1, 200), (0, 0, 1), None),
    ('plate_through_a_see_through_post', (POST, 'ghost'), (-18.7, 6.5, 200), (0, 0, -1), [-18.7, 6.5, 6]),
    ('post_top_beside_the_bar', None, (-18.7, 6.5, 200), (0, 0, -1), [-18.7, 6.5, 50]),
    ('plate_through_a_hidden_bar', (BAR, 'hidden'), (2.3, -1.1, 200), (0, 0, -1), [2.3, -1.1, 6]),
    ('nothing_where_the_plate_is_hidden', (PLATE, 'hidden'), (30, 20, 200), (0, 0, -1), None),
    ('bar_with_a_long_direction', None, (2.3, -1.1, 200), (0, 0, -5), [2.3, -1.1, 46]),
)
for _name, _set, _from, _dir, _want in LOOKS:
    def _test(self, setup=_set, frm=_from, d=_dir, want=_want):
        if setup:
            self.ev('([n, s]) => viewer.parts.set([T.leaf(n)], s)', list(setup))
        got = self.ev('([f, d]) => { const n = viewer.nav; n.setLookFrom(f); n.setLookDirection(d); return n.getLookAt(); }',
                      [list(frm), list(d)])
        if want is None:
            self.assertIsNone(got)
        else:
            self.assertNear(got, want, 1e-4)
    _test.__name__ = 'test_look_at_hits_%s' % _name
    setattr(NavModelTest, _test.__name__, _test)


# getModelExtents: name, parts and states to set, the box.
EXTENTS = (
    ('all_shown', (), [-40, -25, 0, 40, 25, 50]),
    ('plate_hidden', ((PLATE, 'hidden'),), [-28, -8, 6, 30, 8, 50]),
    ('post_hidden', ((POST, 'hidden'),), [-40, -25, 0, 40, 25, 46]),
    ('only_the_arm', ((PLATE, 'hidden'), (POST, 'hidden')), [-20, -5, 22, 30, 5, 46]),
    ('only_the_hook', ((PLATE, 'hidden'), (POST, 'hidden'), (BAR, 'hidden')), [24, -5, 22, 30, 5, 38]),
    ('all_hidden_counts_them_all', ((PLATE, 'hidden'), (POST, 'hidden'), (BAR, 'hidden'), (HOOK, 'hidden')),
     [-40, -25, 0, 40, 25, 50]),
    ('see_through_plate_still_counts', ((PLATE, 'ghost'), (POST, 'hidden')), [-40, -25, 0, 40, 25, 46]),
)
for _name, _states, _want in EXTENTS:
    def _test(self, states=_states, want=_want):
        for n, s in states:
            self.ev('([n, s]) => viewer.parts.set([T.leaf(n)], s)', [n, s])
        self.assertNear(self.ev('() => viewer.nav.getModelExtents()'), want, 1e-5)
    _test.__name__ = 'test_model_extents_%s' % _name
    setattr(NavModelTest, _test.__name__, _test)


# Keep Z up: 20 turns about the middle, about each axis. Z stays up after every one, the line of
# sight follows the turns exactly, and so does the middle of the view.
AXES = {'x': (1, 0, 0), 'y': (0, 1, 0), 'z': (0, 0, 1), 'xy': (1, 1, 0), 'xz': (1, 0, 1), 'yz': (0, 1, 1),
        'xyz': (1, 1, 1), 'slanted': (-1, 2, 0.5)}
for _name, _axis in list(AXES.items()) + [('line_of_sight', None)]:
    def _test(self, axis=_axis):
        self.page.click('#zup')
        self.assertTrue(self.ev('() => viewer.view.keepZUp'))
        self.page.mouse.move(1000, 30)
        r = self.ev(r'''(axis) => {
          const v = viewer.view, nav = viewer.nav, P = new T.V(0, 0, 25);
          const a = axis ? new T.V(...axis).normalize() : v.back();
          const base = new T.M().fromArray(nav.getViewMatrix()), back0 = v.back(), t0 = v.target.clone(), b0 = T.state();
          const turn = (k) => new T.M().makeTranslation(P.x, P.y, P.z).multiply(new T.M().makeRotationAxis(a, 0.03 * k))
            .multiply(new T.M().makeTranslation(-P.x, -P.y, -P.z));
          let worst = 0, lowest = 1;
          for (let k = 1; k <= 20; k++) {
            nav.setViewMatrix(turn(k).multiply(base.clone()).elements);
            worst = Math.max(worst, Math.abs(v.right().z)); lowest = Math.min(lowest, v.up().z);
            T.draw();
          }
          const R = new T.M().makeRotationAxis(a, 0.6), back = v.back();
          const t = t0.clone().sub(P).applyMatrix4(R).add(P), across = (p) => p.clone().addScaledVector(back, -p.dot(back));
          return { worst, lowest, back: back.toArray(), want: back0.applyMatrix4(R).toArray(),
                   dt: across(t).distanceTo(across(v.target.clone())), b0, b1: T.state() }; }''', list(axis) if axis else None)
        self.assertLess(r['worst'], 1e-9, 'the right side stayed level')
        self.assertGreaterEqual(r['lowest'], 0, 'the top stayed up')
        self.assertNear(r['back'], r['want'], 1e-9, 'the line of sight followed the turns')
        self.assertLess(r['dt'], 1e-9, 'the middle of the view followed the turns')
        if axis is None:
            self.basis_near(r['b1'], r['b0'], 1e-9, 'a roll is all levelled away')
    _test.__name__ = 'test_keep_z_up_through_turns_about_%s' % _name
    setattr(NavModelTest, _test.__name__, _test)


# Pushes along the line of sight: nothing on screen changes, and the middle of the view stays level
# with the middle of the parts.
for _name, _look, _sign in (('front', (0, -1, 0), -1), ('top', (0, 0, 1), -1), ('iso', (1, -1, 1), -1),
                            ('iso_pulled_away', (1, -1, 1), 1)):
    def _test(self, look=_look, sign=_sign):
        self.ev('(d) => { viewer.view.setLook(new T.V(...d), false); T.draw(); }', list(look))
        pts = [[40, 25, 6], [-20, 0, 50], [27, 0, 30]]
        before, s0 = self.ev('(ps) => ps.map((p) => T.ndc(p))', pts), self.state()
        r = self.ev('''(sign) => {
          const v = viewer.view, nav = viewer.nav, b = v.back(), base = nav.getViewMatrix();
          for (let k = 1; k <= 30; k++) {
            const m = base.slice(); m[12] += sign * 40 * k * b.x; m[13] += sign * 40 * k * b.y; m[14] += sign * 40 * k * b.z;
            nav.setViewMatrix(m); T.draw();
          }
          return v.target.clone().sub(new T.V(0, 0, 25)).dot(v.back()); }''', sign)
        self.assertNear(r, 0, 1e-9, 'level with the middle of the parts')
        self.assertNear(sum(self.ev('(ps) => ps.map((p) => T.ndc(p))', pts), []), sum(before, []), 1e-9)
        s1 = self.state()
        self.basis_near(s1, s0, 1e-12)
        self.assertEqual(s1['half'], s0['half'])
        self.assertNear(s1['far'], s0['far'], 1e-6, 'the camera range did not grow')
    _test.__name__ = 'test_pushes_along_the_line_of_sight_change_nothing_%s' % _name
    setattr(NavModelTest, _test.__name__, _test)
del _test, _name


class MotionAndLogTest(Shared):
    """onStartMotion, the no-op setters, and the log of what the library set."""

    def test_start_of_a_move_stops_a_running_fit_half_way(self):
        r = self.ev('''async () => {
          const v = viewer.view;
          v.setLook(new T.V(1, -1, 1), true);
          await new Promise((ok) => setTimeout(ok, 120));
          const mid = T.state(); viewer.nav.onStartMotion();
          const stopped = v.look === null;
          await new Promise((ok) => setTimeout(ok, 400));
          return { mid, stopped, now: T.state() }; }''')
        self.assertTrue(r['stopped'])
        self.assertEqual(r['now']['q'], r['mid']['q'], 'the view stays where the fit had got to')
        self.assertEqual(r['now']['target'], r['mid']['target'])
        self.assertEqual(r['now']['half'], r['mid']['half'])
        iso = norm([1, -1, 1])
        self.assertLess(dot(r['now']['back'], iso), 0.9999, 'it did not reach ISO')
        self.assertLess(dot(r['now']['back'], norm(START)), 0.9999, 'it had left the start')

    def test_start_of_a_move_with_no_fit_running_changes_nothing(self):
        before = self.state()
        self.ev('() => { viewer.nav.onStartMotion(); viewer.nav.onStopMotion(); T.draw(); }')
        self.assertEqual(self.state(), before)

    def test_no_op_setters_change_nothing_and_are_logged(self):
        before = self.state()
        r = self.ev('''() => { const n = viewer.nav;
          n.setPivotVisible(true); n.setLookAperture(0.2); n.setSelectionOnly(true); n.setTransaction(1); T.draw();
          return n.log.slice(-4).map((e) => [e[1], e[2]]); }''')
        self.assertEqual(self.state(), before)
        self.assertEqual(r, [['setPivotVisible', [True]], ['setLookAperture', [0.2]], ['setSelectionOnly', [True]],
                             ['setTransaction', [1]]])

    def test_log_keeps_the_last_300_setter_calls(self):
        r = self.ev('''() => { const n = viewer.nav;
          for (let i = 0; i < 350; i++) n.setPivotPosition([i, 0, 0]);
          return [n.log.length, n.log[0][2], n.log[299][2]]; }''')
        self.assertEqual(r, [300, [[50, 0, 0]], [[349, 0, 0]]])

    def test_log_keeps_a_copy_of_the_arguments(self):
        r = self.ev('''() => { const n = viewer.nav, a = [1, 2, 3], m = n.getViewMatrix();
          n.setPivotPosition(a); a[0] = 99;
          n.setViewMatrix(m); const kept = m.slice(); m[0] = 42;
          return [n.log.at(-2)[2], n.log.at(-1)[2][0].length, n.log.at(-1)[2][0][0] === kept[0]]; }''')
        self.assertEqual(r, [[[1, 2, 3]], 16, True])

    def test_log_entry_is_time_name_and_arguments(self):
        r = self.ev('''() => { const t = performance.now(); viewer.nav.setLookFrom([1, 2, 3]);
          const e = viewer.nav.log.at(-1); return [Number.isInteger(e[0]), Math.abs(e[0] - t), e[1], e[2]]; }''')
        self.assertTrue(r[0])
        self.assertLessEqual(r[1], 2)
        self.assertEqual(r[2:], ['setLookFrom', [[1, 2, 3]]])

    def test_getters_and_motion_calls_are_not_logged(self):
        r = self.ev('''() => { const n = viewer.nav;
          n.setTransaction(0); const last = n.log.at(-1);
          n.getViewMatrix(); n.getViewExtents(); n.getModelExtents(); n.getPivotPosition(); n.getPointerPosition();
          n.getLookAt(); n.getCoordinateSystem(); n.getFrontView(); n.onStartMotion(); n.onStopMotion();
          return n.log.at(-1) === last; }''')
        self.assertTrue(r)


# ---------------------------------------------------------------------------------------------
class FreshPageTest(Base):
    """Before the library has read the view, the first thing it sends is taken as it is."""

    def test_first_matrix_on_a_fresh_page_is_taken_as_is(self):
        self.open()
        self.ev('() => viewer.nav.setViewMatrix([1, 0, 0, 0, 0, 0, 1, 0, 0, -1, 0, 0, 7, -300, 20, 1])')
        s = self.state()
        self.assertNear(s['back'], [0, -1, 0], 1e-12)
        self.assertNear(s['up'], [0, 0, 1], 1e-12)
        self.assertNear([s['target'][0], s['target'][2]], [7, 20], 1e-9, 'the middle of the view is in line with the camera')
        self.assertNear(s['target'][1], 0, 1e-9, 'level with the middle of the parts')

    def test_first_extents_on_a_fresh_page_set_the_size(self):
        self.open()
        self.ev('() => viewer.nav.setViewExtents([-30, -20, -5, 30, 20, 5])')
        self.assertNear(self.state()['half'], 20, 1e-12)


# ---------------------------------------------------------------------------------------------
class LockedTest(Base):
    """A picture with marks locks the view: the 3D mouse's steps don't move it, don't pile up while
    it is locked, and don't jump when it unlocks."""

    def locked(self):
        self.open()
        self.page.click('#t-comment')
        self.page.locator('#annotate').wait_for(state='visible')
        l, t, w, h = self.ev('() => { const r = viewer.notes.svg.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }')
        self.drag((l + 0.45 * w, t + 0.45 * h), (l + 0.5 * w, t + 0.47 * h))
        self.assertTrue(self.ev('() => viewer.view.locked'))

    def unlock(self):
        self.page.keyboard.press('ControlOrMeta+z')
        self.assertFalse(self.ev('() => viewer.view.locked'))

    def test_steps_while_locked_move_nothing(self):
        self.locked()
        before = self.state()
        self.ev('''() => { const n = viewer.nav, m = n.getViewMatrix(), e = n.getViewExtents();
          for (let k = 1; k <= 10; k++) { const a = m.slice(); a[12] += 2 * k; n.setViewMatrix(a); n.setViewExtents(e.map((x) => x * 1.1 ** k)); }
          T.draw(); }''')
        self.assertEqual(self.state(), before)

    def test_moves_while_locked_dont_jump_in_on_unlock(self):
        self.locked()
        self.ev('''() => { const n = viewer.nav; window.B = n.getViewMatrix();
          for (let k = 1; k <= 10; k++) { const a = B.slice(); a[12] += 2 * k; n.setViewMatrix(a); } }''')
        self.unlock()
        r = self.ev('''() => { const v = viewer.view, t0 = v.target.clone(), a = B.slice(); a[12] += 22;
          viewer.nav.setViewMatrix(a); const d = v.target.clone().sub(t0), s = new T.V(2, 0, 0), b = v.back();
          return [d.addScaledVector(b, -d.dot(b)).toArray(), s.addScaledVector(b, -s.dot(b)).toArray()]; }''')
        self.assertNear(r[0], r[1], 1e-9, 'one step on, not eleven')

    def test_zooms_while_locked_dont_jump_in_on_unlock(self):
        self.locked()
        h = self.ev('''() => { const n = viewer.nav; window.E = n.getViewExtents();
          for (let k = 1; k <= 10; k++) n.setViewExtents(E.map((x) => x * 1.1 ** k)); return viewer.view.half; }''')
        self.unlock()
        self.ev('() => viewer.nav.setViewExtents(E.map((x) => x * 1.1 ** 11))')
        self.assertNear(self.state()['half'], h * 1.1, 1e-9)

    def test_turns_while_locked_dont_jump_in_on_unlock(self):
        self.locked()
        self.ev('''() => { const n = viewer.nav; window.B = new T.M().fromArray(n.getViewMatrix());
          window.R = (k) => new T.M().makeRotationAxis(new T.V(0, 0, 1), 0.05 * k).multiply(B.clone()).elements;
          for (let k = 1; k <= 10; k++) n.setViewMatrix(R(k)); }''')
        b0 = self.state()['back']
        self.unlock()
        self.ev('() => viewer.nav.setViewMatrix(R(11))')
        b1 = self.state()['back']
        c, s = math.cos(0.05), math.sin(0.05)
        self.assertNear(b1, [c * b0[0] - s * b0[1], s * b0[0] + c * b0[1], b0[2]], 1e-9)

    GLOWS = '() => document.querySelector("#annotate .exit").classList.contains("glow")'

    def push_for(self, ms, call):
        self.ev('''([ms, call]) => new Promise((ok) => { const n = viewer.nav, m = n.getViewMatrix(), e = n.getViewExtents(), t0 = performance.now();
          let k = 0; const id = setInterval(() => { k++;
            if (call === 'matrix') { const a = m.slice(); a[12] += k; n.setViewMatrix(a); } else n.setViewExtents(e.map((x) => x * 1.01 ** k));
            if (performance.now() - t0 > ms) { clearInterval(id); ok(); } }, 16); })''', [ms, call])

    def test_a_held_push_glows_the_way_out(self):
        self.locked()
        self.push_for(100, 'matrix')
        self.assertFalse(self.ev(self.GLOWS), 'a short nudge is not a push yet')
        self.page.wait_for_timeout(400)               # a gap: the next push starts over
        self.push_for(450, 'matrix')
        self.assertTrue(self.ev(self.GLOWS))
        self.assertTrue(self.ev('() => viewer.notes.bubble.hidden'), 'the 3D mouse has no spot for a bubble')

    def test_a_held_zoom_glows_the_way_out_too(self):
        self.locked()
        self.push_for(450, 'extents')
        self.assertTrue(self.ev(self.GLOWS))

    def test_the_log_keeps_recording_while_locked(self):
        self.locked()
        r = self.ev('''() => { const n = viewer.nav, m = n.getViewMatrix(); n.setTransaction(5); const i = n.log.length;
          n.setViewMatrix(m); n.setPivotPosition([1, 2, 3]);
          return [n.log.length - i, n.log.at(-1)[1], viewer.view.pivot.toArray()]; }''')
        self.assertEqual(r, [2, 'setPivotPosition', [1, 2, 3]])


# ---------------------------------------------------------------------------------------------
# A stand-in for 3Dconnexion's library: the same class name and the calls the page makes on it.
FAKE_LIB = r'''export class _3Dconnexion {
  constructor(client) { this.client = client; FAKE.made.push(this); }
  connect() {
    FAKE.connects++;
    if (FAKE.connect && FAKE.answer) setTimeout(() => this.client.onConnect(), 0);
    return FAKE.connect;
  }
  create3dmouse(w, name) {
    FAKE.created.push([w === window, name]);
    setTimeout(() => this.client.on3dmouseCreated(), 0);
  }
}'''

# Faster checks: the 5 s and 30 s waits between looks 50 times shorter, the 10 s give-up 1.5 s
# (long enough for the stand-in library to answer on a busy machine).
# SKEW moves the page's clock on, to pass the first minute.
SPEED = r'''(() => {
  const st = window.setTimeout, fast = { 5000: 100, 10000: 1500, 30000: 600 };
  window.DELAYS = [];
  window.setTimeout = function (f, ms, ...a) { if (ms in fast) { DELAYS.push(ms); ms = fast[ms]; } return st.call(window, f, ms, ...a); };
  const pn = performance.now.bind(performance);
  performance.now = () => pn() + (window.SKEW || 0);
})();'''

NO_DRIVER = object()
TITLE = '() => document.getElementById("mouse").title'
DOT = '() => document.getElementById("mouse-dot").className'
POP = '() => document.getElementById("mouse-pop")'
FAKE = FAKE_LIB.encode()
OTHER = FAKE + b'\n// not the pinned bytes\n'
NO_LIB = "Couldn't get the 3D mouse library (3dconnexion.module.min.js) from jsDelivr. " + ASK
BAD_COPY = "The offline copy of the 3D mouse library (3dconnexion.module.min.js) doesn't match the kit's hash. " + ASK
# Notes each Blob URL the page makes and drops.
BLOBS = '''(() => { const make = URL.createObjectURL, drop = URL.revokeObjectURL; window.BLOBS = [];
  URL.createObjectURL = (b) => { const u = make(b); BLOBS.push(['made', b.type, u]); return u; };
  URL.revokeObjectURL = (u) => { BLOBS.push(['dropped', u]); drop(u); }; })();'''


class StatusTest(Base):
    """The dot, its tip and its note, for each way things stand, with a stand-in library."""

    def setUp(self):
        super().setUp()
        self.told().unlink(missing_ok=True)

    def told(self):
        return self.project.dir / 'notes' / '.told.json'

    def offline(self, data):
        """Puts an offline copy of the library in the server's folder."""
        f = serve.LIBS[0] / PINS['mouse'][0]
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)
        self.addCleanup(shutil.rmtree, serve.LIBS[0], True)

    def open_status(self, lib='offline', driver=NO_DRIVER, connect=True, answer=True, speed=True,
                    told=None, told_status=None, init=None, old_server=False):
        """lib: where the stand-in library is: 'offline' (the offline copy; jsDelivr is out of reach),
        'jsdelivr' (no offline copy), 'abort' or '404' (neither), 'other' (other bytes from jsDelivr),
        'bad-copy' (an offline copy with other bytes); driver: the version the driver answers with
        ('unreadable': not JSON), or NO_DRIVER; init: a script to run first in the page; old_server: the
        server can't say whether it has an offline copy (404 for vendor-has/), as before it could."""
        if told is not None:
            self.told().parent.mkdir(exist_ok=True)
            self.told().write_text(json.dumps(told))
        if lib in ('offline', 'bad-copy'):
            self.offline(FAKE if lib == 'offline' else OTHER)
        self.page = page = self.ctx.new_page()
        page.on('pageerror', lambda e: self.errors.append(str(e)))
        self.console = []
        page.on('console', lambda m: self.console.append(m.text))
        self.asked = {'driver': 0, 'has': [], 'vendor': [], 'cdn': [], 'told': []}
        page.route('**/pins.js', tv.pins_with(mouse=FAKE))
        self.lib = lib

        def vendor(r):                                  # the server answers, from its folder
            self.asked['vendor'].append(r.request.url)
            r.fallback()
        page.route('**/vendor/**', vendor)

        def has(r):                                     # the server says whether it has a copy
            self.asked['has'].append(r.request.url)
            r.fulfill(status=404, body='') if old_server else r.fallback()
        page.route('**/vendor-has/**', has)

        def cdn(r):
            self.asked['cdn'].append(r.request.url)
            if self.lib in ('offline', 'abort', 'bad-copy'):
                r.abort()
            elif self.lib == '404':
                r.fulfill(status=404, headers=ACAO, body='')
            else:
                r.fulfill(status=200, headers=ACAO, content_type='application/javascript',
                          body=FAKE if self.lib == 'jsdelivr' else OTHER)
        page.route(JSDELIVR, cdn)
        self.driver = driver

        def answer_driver(r):
            self.asked['driver'] += 1
            if self.driver is NO_DRIVER:
                return r.abort()
            body = 'not json' if self.driver == 'unreadable' else json.dumps({'port': 8182, 'version': self.driver})
            r.fulfill(status=200, content_type='application/json', headers=ACAO, body=body)
        page.route(DRIVER, answer_driver)
        if told_status:
            page.route('**/told.json', lambda r: r.fulfill(status=told_status, body='no'))

        def post(r):
            if r.request.method == 'POST':
                self.asked['told'].append(r.request.post_data)
            r.fallback()
        page.route('**/told', post)
        page.add_init_script('window.FAKE = %s;' % json.dumps(
            {'connect': connect, 'answer': answer, 'made': [], 'connects': 0, 'created': []}))
        if speed:
            page.add_init_script(SPEED)
        if init:
            page.add_init_script(init)
        page.goto(self.project.url)
        page.wait_for_function(LOADED, timeout=30000)
        page.evaluate(HELPERS)
        return page

    def until_title(self, title, timeout=10000):
        self.until('(t) => document.getElementById("mouse").title === t', title, timeout=timeout)

    def pop_open(self):
        return self.ev('() => !document.getElementById("mouse-pop").hidden')

    def pop_html(self):
        return self.ev('() => document.getElementById("mouse-pop").innerHTML')

    def shown(self):
        return self.page.is_visible('#mouse')

    def told_now(self):
        return json.loads(self.told().read_text()) if self.told().exists() else None

    def library_asks(self):
        return len(self.asked['vendor']) + len(self.asked['cdn'])        # the library itself, not vendor-has/

    # ----- no driver: no dot, no library -----
    def test_no_driver_no_dot_and_no_library_asked_for(self):
        self.open_status(lib='jsdelivr')
        self.wait_for(lambda: self.asked['driver'] >= 3)
        self.assertFalse(self.shown())
        self.assertFalse(self.pop_open())
        self.assertEqual((self.asked['has'], self.asked['vendor'], self.asked['cdn']), ([], [], []),
                         'the library only once the driver answers')
        self.assertIsNone(self.told_now())
        self.assertEqual(self.ev('() => FAKE.connects'), 0)

    def test_the_driver_coming_later_brings_the_library(self):
        self.open_status(lib='jsdelivr')
        self.wait_for(lambda: self.asked['driver'] >= 2)
        self.assertEqual(self.library_asks(), 0)
        self.driver = '1.5.1'
        self.until_title('3D mouse: ready')
        self.assertEqual(self.library_asks(), 1, 'jsDelivr once: no offline copy to ask for')

    # ----- connecting and ready -----
    def test_connecting_while_the_driver_has_not_answered(self):
        self.open_status(driver='1.5.1', answer=False, speed=False)
        self.until_title('3D mouse: connecting…')
        self.assertEqual(self.ev(DOT), 'dot wait')
        self.assertEqual(self.pop_html(), '<p class="">Connecting to your 3D mouse…</p>')
        self.assertFalse(self.pop_open(), 'no note opens unasked')

    def test_ready(self):
        self.open_status(driver='1.5.1')
        self.until_title('3D mouse: ready')
        self.assertEqual(self.ev(DOT), 'dot ok')
        self.assertEqual(self.pop_html(), '<p class="ok"><b>Ready.</b> Push or twist the 3D mouse to move the view.</p>')
        self.page.wait_for_timeout(300)
        self.assertFalse(self.pop_open(), 'no note opens unasked')
        self.assertEqual(self.asked['told'], [])

    def test_the_library_from_the_offline_copy_and_nothing_from_jsdelivr(self):
        self.open_status(driver='1.5.1')
        self.until_title('3D mouse: ready')
        self.assertEqual([u.split('/vendor/')[1] for u in self.asked['vendor']], [PINS['mouse'][0]])
        self.assertEqual(self.asked['cdn'], [])

    def test_the_library_from_jsdelivr_with_no_offline_copy(self):
        self.open_status(lib='jsdelivr', driver='1.5.1')
        self.until_title('3D mouse: ready')
        self.assertEqual([u.split('/vendor-has/')[1] for u in self.asked['has']], [PINS['mouse'][0]], 'the server asked first')
        self.assertEqual(self.asked['vendor'], [], 'no offline copy asked for, so no 404 in the console')
        self.assertEqual([m for m in self.console if '404' in m], [])
        self.assertEqual(self.asked['cdn'], ['https://cdn.jsdelivr.net/npm/' + PINS['mouse'][0]])

    def test_a_server_that_cant_say_is_asked_for_the_copy_itself(self):
        # A viewer's server started before the kit could answer vendor-has/: as before, the offline
        # copy first, then jsDelivr.
        self.open_status(lib='jsdelivr', driver='1.5.1', old_server=True)
        self.until_title('3D mouse: ready')
        self.assertEqual(len(self.asked['has']), 1)
        self.assertEqual(len(self.asked['vendor']), 1, 'the offline copy first')
        self.assertEqual(self.asked['cdn'], ['https://cdn.jsdelivr.net/npm/' + PINS['mouse'][0]])

    def test_the_library_runs_from_a_blob_dropped_after(self):
        self.open_status(driver='1.5.1', init=BLOBS)
        self.until_title('3D mouse: ready')
        blobs = self.ev('() => BLOBS')
        self.assertEqual([b[:2] for b in blobs], [['made', 'text/javascript'], ['dropped', blobs[0][2]]])

    def test_the_whole_page_connects_once(self):
        self.open_status(driver='1.5.1')
        self.until_title('3D mouse: ready')
        self.ev('() => { DELAYS.length = 0; }')
        self.wait_for(lambda: self.ev('() => DELAYS.length') >= 3)        # it keeps looking
        self.assertEqual(self.ev('() => [FAKE.connects, FAKE.created]'), [1, [[True, 'cad-apprentice viewer']]], self.console)
        self.assertEqual(self.library_asks(), 1)

    def test_the_library_gets_the_nav_model(self):
        self.open_status(driver='1.5.1')
        self.until_title('3D mouse: ready')
        r = self.ev('''() => { const c = FAKE.made[0].client;
          c.setPivotPosition([4, 5, 6]);
          return [Object.getPrototypeOf(c) === viewer.nav, c.getUnitsToMeters(), viewer.view.pivot.toArray(), viewer.nav.log.at(-1)[1]]; }''')
        self.assertEqual(r, [True, 0.001, [4, 5, 6], 'setPivotPosition'])

    def test_the_driver_closing_says_why_and_connects_again(self):
        self.open_status(driver='1.5.1')
        self.until_title('3D mouse: ready')
        # Read in the same call: the next check may connect again a moment later.
        title = self.ev('() => { FAKE.made[0].client.onDisconnect("driver restarted"); return document.getElementById("mouse").title; }')
        self.assertEqual(title, '3D mouse: connecting…')
        self.assertIn('3D mouse: the driver closed the connection: driver restarted', self.console)
        self.until_title('3D mouse: ready')
        self.assertEqual(self.ev('() => [FAKE.connects, FAKE.made.length, FAKE.created.length]'), [2, 2, 2])
        self.assertEqual(self.library_asks(), 1, 'the library it has')

    def test_the_driver_closing_with_no_reason(self):
        self.open_status(driver='1.5.1')
        self.until_title('3D mouse: ready')
        self.ev('() => FAKE.made[0].client.onDisconnect()')
        self.assertIn('3D mouse: the driver closed the connection: no reason given', self.console)

    def test_the_driver_gone_hides_the_dot(self):
        self.open_status(driver='1.5.1')
        self.until_title('3D mouse: ready')
        self.driver = NO_DRIVER                         # the driver quits
        self.ev('() => FAKE.made[0].client.onDisconnect("quit")')
        self.until('() => document.getElementById("mouse").hidden')
        self.driver = '1.5.1'                           # and starts again
        self.until_title('3D mouse: ready')
        self.assertEqual(self.library_asks(), 1)

    def test_a_connection_given_up_on_is_ignored(self):
        self.open_status(driver='1.5.1', answer=False)
        self.until_title('3D mouse: driver not responding')
        self.assertIn('3D mouse: no connection in 10 s', self.console)
        self.ev('() => { const c = FAKE.made[0].client; c.onConnect(); c.on3dmouseCreated(); c.onDisconnect("late"); }')
        self.page.wait_for_timeout(50)
        self.assertEqual(self.ev(TITLE), '3D mouse: driver not responding')
        self.assertEqual(self.ev('() => FAKE.created.length'), 0, 'a late onConnect makes no 3D mouse')
        self.assertNotIn('3D mouse: the driver closed the connection: late', self.console)
        self.ev('() => { FAKE.answer = true; }')           # the next try gets through
        self.until_title('3D mouse: ready')
        self.assertEqual(self.ev('() => FAKE.created.length'), 1)

    # ----- what to fix -----
    def test_library_that_cant_connect_means_restart(self):
        self.open_status(driver='1.5.1', connect=False)
        self.until_title('3D mouse: driver not responding')
        self.assertEqual(self.ev(DOT), 'dot warn')
        self.assertEqual(self.ev('() => document.getElementById("mouse-pop").textContent'),
                         'Restart your computer. The 3Dconnexion driver is on but not responding.')
        self.assertEqual(self.ev('() => document.querySelector("#mouse-pop p").className'), 'fix')
        self.wait_for(lambda: self.ev('() => FAKE.connects') >= 3)      # it keeps trying
        self.assertEqual(self.ev(TITLE), '3D mouse: driver not responding', 'and the warning stays')
        self.assertFalse(self.pop_open(), 'no note opens unasked')
        self.assertEqual(self.asked['told'], [])

    def test_driver_that_answers_unreadably_is_on(self):
        self.open_status(driver='unreadable', connect=False)
        self.until_title('3D mouse: driver not responding')
        self.assertGreaterEqual(self.ev('() => FAKE.connects'), 1)

    def no_library(self, lib, says, init=None):
        """The library can't be had: "!", the message as the tip and the note, and the page works."""
        self.open_status(lib=lib, driver='1.5.1', init=init)
        self.until_title(says)
        self.assertEqual(self.ev(DOT), 'dot bad')
        self.assertEqual(self.ev('() => getComputedStyle(document.getElementById("mouse-dot"), "::after").content'), '"!"')
        self.assertEqual(self.pop_html(), '<p class="fix">%s</p>' % says)
        self.page.wait_for_timeout(300)
        self.assertFalse(self.pop_open(), 'no note opens unasked')
        self.assertEqual(self.asked['told'], [])
        self.assertEqual(self.ev('() => FAKE.connects'), 0)
        before = self.state()['q']
        self.drag((1000, 500), (1100, 540))
        self.assertGreater(max(abs(a - b) for a, b in zip(self.state()['q'], before)), 0.01,
                           'the model still turns with the mouse pointer')
        self.assertEqual(len(self.rows()), 5, 'the rest of the page works')

    def test_jsdelivr_out_of_reach_says_what_to_do(self):
        self.no_library('abort', NO_LIB)
        self.page.close()
        self.no_library('404', NO_LIB)

    def test_other_bytes_from_jsdelivr_are_refused(self):
        self.no_library('other', NO_LIB)
        self.assertEqual(len(self.asked['cdn']), 1)

    def test_an_offline_copy_with_other_bytes_is_refused_not_passed_over(self):
        self.no_library('bad-copy', BAD_COPY)
        self.assertEqual(self.asked['cdn'], [], 'no quiet download')

    NO_SUBTLE = "Object.defineProperty(crypto, 'subtle', { get: () => undefined });"

    def test_with_no_crypto_subtle_the_browser_checks_the_offline_copy(self):
        self.open_status(driver='1.5.1', init=self.NO_SUBTLE)
        self.until_title('3D mouse: ready')
        self.assertEqual(len(self.asked['vendor']), 2, 'read again, with integrity')
        self.assertEqual(self.asked['cdn'], [])

    def test_with_no_crypto_subtle_other_bytes_are_still_refused(self):
        self.no_library('bad-copy', BAD_COPY, init=self.NO_SUBTLE)
        self.assertEqual(len(self.asked['vendor']), 2, 'read again, with integrity')
        self.assertEqual(self.asked['cdn'], [], 'no quiet download')

    def test_once_per_page_load_and_a_reload_tries_again(self):
        self.open_status(lib='abort', driver='1.5.1')
        self.until_title(NO_LIB)
        n = self.asked['driver']
        self.wait_for(lambda: self.asked['driver'] >= n + 3)      # it keeps looking for the driver
        self.assertEqual(self.library_asks(), 1, 'but asks for the library only once')
        self.lib = 'jsdelivr'                                     # jsDelivr is back
        self.page.reload()
        self.page.wait_for_function(LOADED, timeout=30000)
        self.until_title('3D mouse: ready')

    def test_old_driver_note(self):
        self.open_status(driver='1.4.4.19984', connect=False)
        self.until_title('3D mouse: update its driver')
        self.until('() => !document.getElementById("mouse-pop").hidden')
        self.assertEqual(self.ev('() => document.getElementById("mouse-pop").textContent'),
                         'Your 3Dconnexion driver is out of date. Download the latest.')
        a = self.ev('() => { const a = document.querySelector("#mouse-pop a"); return [a.href, a.target, a.rel]; }')
        self.assertEqual(a, ['https://3dconnexion.com/us/drivers/', '_blank', 'noopener'])
        self.wait_for(lambda: self.told_now() == {'3dmouse-old': '1.4.4.19984'})

    def test_old_driver_told_once_per_version_as_written(self):
        self.open_status(driver='1.4.4', connect=False, told={'3dmouse-old': '1.4.4'})
        self.until_title('3D mouse: update its driver')
        self.page.wait_for_timeout(300)
        self.assertFalse(self.pop_open(), 'this version was told already')
        self.page.close()
        self.open_status(driver='1.4.4.20000', connect=False)
        self.until('() => !document.getElementById("mouse-pop").hidden')
        self.wait_for(lambda: self.told_now() == {'3dmouse-old': '1.4.4.20000'})

    def test_nothing_opens_unasked_when_told_json_fails(self):
        self.open_status(driver='1.4.4', connect=False, told_status=500)
        self.until_title('3D mouse: update its driver')
        self.page.wait_for_timeout(400)
        self.assertFalse(self.pop_open())
        self.assertEqual(self.asked['told'], [])
        self.assertIsNone(self.told_now())

    # ----- the note opens and closes -----
    def test_the_note_opens_and_closes(self):
        self.open_status(driver='1.5.1')
        self.until_title('3D mouse: ready')
        self.page.click('#mouse-dot')
        self.assertTrue(self.pop_open(), 'the dot opens it')
        self.page.click('#mouse-pop')
        self.assertTrue(self.pop_open(), 'a click inside keeps it open')
        self.page.click('#mouse-dot')
        self.assertFalse(self.pop_open(), 'the dot closes it')
        self.page.click('#mouse', position={'x': 40, 'y': 8})
        self.assertTrue(self.pop_open(), 'the label opens it')
        self.page.mouse.click(640, 400)
        self.assertFalse(self.pop_open(), 'a click on the view closes it')

    # ----- how often it looks -----
    def test_looks_every_5_s_in_the_first_minute_then_every_30_s(self):
        self.open_status()
        self.wait_for(lambda: self.ev('() => DELAYS.filter((d) => d === 5000).length') >= 3)
        self.assertNotIn(30000, self.ev('() => DELAYS'))
        self.ev('() => { window.SKEW = 61000; DELAYS.length = 0; }')
        self.wait_for(lambda: self.ev('() => DELAYS.length') >= 2)
        self.assertEqual(set(self.ev('() => DELAYS')), {30000})

    def test_keeps_looking_every_5_s_while_ready(self):
        self.open_status(driver='1.5.1')
        self.until_title('3D mouse: ready')
        self.ev('() => { window.SKEW = 61000; DELAYS.length = 0; }')
        self.wait_for(lambda: self.ev('() => DELAYS.length') >= 3)
        self.assertEqual(set(self.ev('() => DELAYS')), {5000})

    # ----- the version in the console -----
    def test_driver_version_numbers_go_to_the_console(self):
        self.open_status(driver='1.5.1.BUILD_DATECODE')
        self.until_title('3D mouse: ready')
        self.assertIn('3D mouse: driver version 1.5.1 (tested with 1.5.1)', self.console)

    def test_driver_version_without_numbers_first_goes_as_it_is(self):
        self.open_status(driver='v2.0-beta')
        self.until_title('3D mouse: ready')
        self.assertIn('3D mouse: driver version v2.0-beta (tested with 1.5.1)', self.console)


# Which driver versions count as older than the one it was tested with (1.5.1): seen when the
# library can't connect, as "update its driver" (old) or "driver not responding" (stuck).
VERSIONS = (
    ('1_4_4_19984', '1.4.4.19984', 'old'), ('1_5', '1.5', 'old'), ('1_5_0_999', '1.5.0.999', 'old'),
    ('0_9', '0.9', 'old'), ('v1_4_4', 'v1.4.4', 'old'), ('number_1_4', 1.4, 'old'),
    ('1_5_1', '1.5.1', 'stuck'), ('1_5_1_BUILD_DATECODE', '1.5.1.BUILD_DATECODE', 'stuck'), ('1_10_0', '1.10.0', 'stuck'),
    ('2', '2', 'stuck'), ('10_8_14', '10.8.14', 'stuck'), ('empty', '', 'stuck'), ('null', None, 'stuck'),
)
SAYS = {'old': '3D mouse: update its driver', 'stuck': '3D mouse: driver not responding'}


class VersionTest(StatusTest):
    pass


for _t in [k for k in vars(StatusTest) if k.startswith('test_')]:
    setattr(VersionTest, _t, None)          # only the version table runs here
for _name, _v, _says in VERSIONS:
    def _test(self, v=_v, says=_says):
        self.open_status(driver=v, connect=False)
        self.until('() => /(driver|responding)$/.test(document.getElementById("mouse").title)')
        self.assertEqual(self.ev(TITLE), SAYS[says])
    _test.__name__ = 'test_driver_version_%s_is_%s' % (_name, _says)
    setattr(VersionTest, _test.__name__, _test)
del _test, _name, _v, _says, _t


if __name__ == '__main__':
    unittest.main()
