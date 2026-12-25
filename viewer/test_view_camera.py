"""Browser tests for the 3D view and its camera: view3d.js, cube.js and the keys and buttons in app.js
that move the view.

Run from this folder (needs uv):

    uv run -q --no-project --with playwright==1.61.0 python -m unittest test_view_camera

It reuses test_viewer.py's project copy, server, helpers and checks. The tests here only read or
move the view, so each class keeps one page open and puts the view back at the start of each test.
Expected numbers are worked out here from the sample's boxes:

    plate  (-40, -25, 0) .. (40, 25, 6)
    post   (-28, -8, 6) .. (-12, 8, 50)      a cylinder, r 8, around (-20, 0)
    bar    (-20, -5, 38) .. (30, 5, 46)
    hook   (24, -5, 22) .. (30, 5, 38)

The view is 1280 x 800 px, the camera orthographic, and a fit leaves a 1.15 margin.
"""
import math
import unittest

import test_viewer as tv
from test_viewer import Base, LOADED, HELPERS, WIDE, PLATE, POST, BAR, HOOK, ISO

W, H = WIDE['width'], WIDE['height']
ASPECT = W / H
MARGIN = 1.15
TURN_PER_PX = 0.008
LOOK_TIME = 300
START = (1, -1.2, 0.9)                 # where the view looks from when the page opens

BOX = {
    PLATE: (-40, -25, 0, 40, 25, 6),
    POST: (-28, -8, 6, -12, 8, 50),
    BAR: (-20, -5, 38, 30, 5, 46),
    HOOK: (24, -5, 22, 30, 5, 38),
}


def setUpModule():
    tv.setUpModule()


def tearDownModule():
    tv.tearDownModule()


# ----- small vector math, the same as three.js does it -----
def add(a, b): return [x + y for x, y in zip(a, b)]
def sub(a, b): return [x - y for x, y in zip(a, b)]
def mul(a, k): return [x * k for x in a]
def dot(a, b): return sum(x * y for x, y in zip(a, b))
def cross(a, b): return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
def norm(a): return mul(a, 1 / math.sqrt(dot(a, a)))


def union(*boxes):
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), min(b[2] for b in boxes),
            max(b[3] for b in boxes), max(b[4] for b in boxes), max(b[5] for b in boxes))


def center(box):
    return [(box[0] + box[3]) / 2, (box[1] + box[4]) / 2, (box[2] + box[5]) / 2]


ALL = union(*BOX.values())
ARM = union(BOX[BAR], BOX[HOOK])


def basis(frm):
    """right, up, back for a look from `frm`, as setLook works them out."""
    back = norm(frm)
    up0 = [0, 1, 0] if abs(back[2]) > 0.99 else [0, 0, 1]
    right = norm(cross(up0, back))
    return right, cross(back, right), back


def fit_half(right, up, box, aspect=ASPECT):
    c = center(box)
    w = h = 0
    for i in range(8):
        p = sub([box[3] if i & 1 else box[0], box[4] if i & 2 else box[1], box[5] if i & 4 else box[2]], c)
        w, h = max(w, abs(dot(p, right))), max(h, abs(dot(p, up)))
    return max(h, w / aspect, 1) * MARGIN


def rotate(v, axis, angle):
    """v turned by angle (radians) about a unit axis, right-handed."""
    c, s = math.cos(angle), math.sin(angle)
    return add(add(mul(v, c), mul(cross(axis, v), s)), mul(axis, dot(axis, v) * (1 - c)))


def slerp(a, b, t):
    """three.js's Quaternion.slerpQuaternions, [x, y, z, w]."""
    if t == 0:
        return list(a)
    if t == 1:
        return list(b)
    c = dot(a, b)
    if c < 0:
        b, c = [-x for x in b], -c
    if c >= 1:
        return list(a)
    s2 = 1 - c * c
    if s2 <= 2.220446049250313e-16:
        return norm([a[i] * (1 - t) + b[i] * t for i in range(4)])
    s = math.sqrt(s2)
    th = math.atan2(s, c)
    ra, rb = math.sin((1 - t) * th) / s, math.sin(t * th) / s
    return [a[i] * ra + b[i] * rb for i in range(4)]


def smooth(t):
    return t * t * (3 - 2 * t)


def nice_step(x):
    p = 10 ** math.floor(math.log10(x))
    return next(m * p for m in (1, 2, 5, 10) if m * p >= x)


# ----- the page helpers this file adds -----
EXTRA = r'''() => {
  const v = viewer.view;
  window.__blocked0 = window.__blocked0 || v.onBlocked;
  Object.assign(T, {
    // Puts the view back as the page opened it: every part shown, nothing held, looking from START.
    reset(start) {
      v.locked = false; v.onBlocked = window.__blocked0; v.stopLook(); v.letGo();
      v.keepZUp = false; document.getElementById('zup').checked = false;
      document.querySelectorAll('.tst').forEach((e) => e.remove());
      document.activeElement?.blur?.();
      viewer.parts.hotRow = null; viewer.parts.hover([], false);
      const leaves = [...viewer.parts.leaves.values()];
      if (leaves.some((l) => l.state !== 'shown')) viewer.parts.set(leaves, 'shown');
      v.resize();
      v.setLook(new T.V(...start), false);
      v.pivot = null;
      window.__blocks = [];
      T.draw();
    },
    // Counts the calls to onBlocked from here on, with what they were told.
    watchBlocks() { window.__blocks = []; v.onBlocked = (steady) => window.__blocks.push(steady ?? null); },
    eye(names, state) { viewer.parts.set(names.map((n) => T.leaf(n)), state); },
    fitTo(names) { v.fitTo(names.map((n) => T.leaf(n).obj)); },
    box(b) { return [...b.min.toArray(), ...b.max.toArray()]; },
    // A look run by hand: started now, then drawn at now + dt for each dt.
    lookSteps(from, dts) {
      v.setLook(new T.V(...from));
      const t0 = v.look.t0, out = [];
      for (const dt of dts) { v.frame(t0 + dt, true); out.push({ ...T.state(), running: !!v.look }); }
      return out;
    },
    bar() {
      const t = document.getElementById('bar-len');
      return { text: t.firstChild.textContent, grid: t.querySelector('span').textContent,
               px: parseFloat(document.getElementById('bar').style.width), step: v.gridStep };
    },
    wheel(x, y, deltaY, deltaMode = 0, ctrlKey = false) {
      v.canvas.dispatchEvent(new WheelEvent('wheel', { clientX: x, clientY: y, deltaY, deltaMode, ctrlKey, bubbles: true, cancelable: true }));
    },
  });
  T.draw = () => v.frame(performance.now(), true);
}'''

RAF2 = '() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))'


class Shared(Base):
    """One page for the whole class; each test starts from the view the page opened with."""
    pg = None
    errs = None

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.pg, cls.errs = None, []

    @classmethod
    def tearDownClass(cls):
        if cls.pg:
            cls.pg.close()
        super().tearDownClass()

    def setUp(self):
        cls = type(self)
        self.project = cls.shared
        if cls.pg is None or cls.pg.is_closed():
            cls.pg = page = cls.ctx.new_page()
            page.set_viewport_size(WIDE)
            page.on('pageerror', lambda e: cls.errs.append(str(e)))
            page.goto(self.project.url)
            page.wait_for_function(LOADED, timeout=30000)
            page.evaluate(HELPERS)
            page.evaluate(EXTRA)
        self.page = cls.pg
        for b in ('left', 'right', 'middle'):
            try:
                self.page.mouse.up(button=b)
            except Exception:
                pass
        for k in ('Shift', 'Meta', 'Control'):
            self.page.keyboard.up(k)
        if self.page.viewport_size != WIDE:
            self.page.set_viewport_size(WIDE)
            self.until('() => viewer.view.width === %d && viewer.view.height === %d' % (W, H))
        self.page.mouse.move(1, 1)
        self.ev('(s) => T.reset(s)', START)
        self.errors = cls.errs
        self.errors.clear()

    def tearDown(self):
        errs, self.page = list(self.errors), None
        self.errors.clear()
        self.assertEqual(errs, [], 'errors in the page')

    # ----- helpers -----
    def look_from(self, frm):
        self.ev('(f) => viewer.view.setLook(new T.V(...f), false)', list(frm))

    def scramble(self):
        """Moves the view off its fit without turning it."""
        self.ev('() => { const v = viewer.view; v.target.x += 300; v.target.z -= 40; v.half *= 3; }')

    def screen(self, p):
        return self.ev('(p) => T.screen(p)', list(p))

    def spot(self, p):
        """The whole page px nearest a world point."""
        return [round(c) for c in self.screen(p)]

    def hit(self, xy):
        return self.ev('([x, y]) => T.hitAt(x, y)', list(xy))

    def empty_spot(self):
        for xy in ((1150, 150), (1100, 400), (700, 60), (400, 700)):
            if self.hit(xy) is None:
                return xy
        self.fail('no empty spot found')

    def assertView(self, st, frm, box, tol=1e-4, msg=None):
        """The view looks from `frm` and fits `box`."""
        right, up, back = basis(frm)
        self.assertNear(st['back'], back, tol, msg)
        self.assertNear(st['right'], right, tol, msg)
        self.assertNear(st['up'], up, tol, msg)
        self.assertNear(st['target'], center(box), tol, msg)
        self.assertNear(st['half'], fit_half(right, up, box), tol, msg)

    def assertFits(self, st, box, tol=1e-4, msg=None):
        """The view fits `box`, turned however it is."""
        self.assertNear(st['target'], center(box), tol, msg)
        self.assertNear(st['half'], fit_half(st['right'], st['up'], box), tol, msg)

    def assertSameView(self, a, b, tol=1e-9, msg=None):
        self.assertNear(a['q'], b['q'], tol, msg)
        self.assertNear(a['target'], b['target'], tol, msg)
        self.assertNear(a['half'], b['half'], tol, msg)

    def assertSameTurn(self, qa, qb, tol=1e-6, msg=None):
        if dot(qa, qb) < 0:
            qb = [-x for x in qb]
        self.assertNear(qa, qb, tol, msg)


# ---------------------------------------------------------------------------------------------
NAMES = {0: {1: 'right', -1: 'left'}, 1: {1: 'back', -1: 'front'}, 2: {1: 'top', -1: 'bottom'}}
NUDGE = (0.21, -0.17, 0.13)            # the start view is near the one picked, so the spot is in sight


def cube_dirs():
    for x in (-1, 0, 1):
        for y in (-1, 0, 1):
            for z in (-1, 0, 1):
                d = (x, y, z)
                n = sum(1 for c in d if c)
                if n:
                    words = [NAMES[i][d[i]] for i in (2, 1, 0) if d[i]]
                    yield ['face', 'edge', 'corner'][n - 1] + '_' + '_'.join(words), d


class CubeTest(Shared):
    """The orientation cube: each face, edge and corner, the lit patch, and what it follows."""

    def cube_spot(self, d):
        """Page px of a point on the cube's skin that picks d: on the face of d's first axis, 0.8 out
        along the others (the pick bands start at 0.6)."""
        i = next(i for i in range(3) if d[i])
        p = [0.8 * c for c in d]
        p[i] = d[i]
        return self.ev('(p) => T.cubeSpot(p)', p)

    def check_pick(self, d):
        self.look_from(add(d, NUDGE))
        xy = self.cube_spot(d)
        self.page.mouse.move(*xy)
        self.assertEqual(self.ev('() => viewer.cube.lit'), ','.join(str(c) for c in d), 'lit before the click')
        self.assertEqual(self.ev('() => viewer.cube.canvas.style.cursor'), 'pointer')
        self.page.mouse.click(*xy)
        self.assertTrue(self.ev('() => !!viewer.view.look'), 'the cube turns the view smoothly')
        self.wait_look()
        self.assertView(self.state(), d, ALL)

    def test_cube_glow_on_a_face(self):
        self.page.mouse.move(*self.cube_spot((0, -1, 0)))
        g = self.ev('() => { const g = viewer.cube.glow; return [g.visible, g.scale.toArray(), g.position.toArray()]; }')
        self.assertEqual(g[0], True)
        self.assertNear(g[1], [1.2, 0.42, 1.2], 1e-9, 'a face: the middle band on two axes, the outer band on one')
        self.assertNear(g[2], [0, -0.81, 0], 1e-9)

    def test_cube_glow_on_an_edge(self):
        self.page.mouse.move(*self.cube_spot((1, -1, 0)))
        g = self.ev('() => { const g = viewer.cube.glow; return [g.visible, g.scale.toArray(), g.position.toArray()]; }')
        self.assertEqual(g[0], True)
        self.assertNear(g[1], [0.42, 0.42, 1.2], 1e-9)
        self.assertNear(g[2], [0.81, -0.81, 0], 1e-9)

    def test_cube_glow_on_a_corner(self):
        self.page.mouse.move(*self.cube_spot((1, -1, 1)))
        g = self.ev('() => { const g = viewer.cube.glow; return [g.visible, g.scale.toArray(), g.position.toArray()]; }')
        self.assertEqual(g[0], True)
        self.assertNear(g[1], [0.42, 0.42, 0.42], 1e-9)
        self.assertNear(g[2], [0.81, -0.81, 0.81], 1e-9)

    def test_cube_glow_goes_off_the_cube_and_off_the_canvas(self):
        self.page.mouse.move(*self.cube_spot((0, 0, 1)))
        self.assertTrue(self.ev('() => viewer.cube.glow.visible'))
        r = self.page.locator('#cube').bounding_box()
        self.page.mouse.move(r['x'] + 3, r['y'] + 3)            # the canvas's corner, off the cube
        self.assertEqual(self.ev('() => [viewer.cube.glow.visible, viewer.cube.lit, viewer.cube.canvas.style.cursor]'),
                         [False, '', 'default'])
        self.page.mouse.move(*self.cube_spot((0, 0, 1)))
        self.page.mouse.move(640, 300)                         # off the canvas: pointerleave
        self.assertEqual(self.ev('() => [viewer.cube.glow.visible, viewer.cube.lit]'), [False, ''])

    def test_cube_click_off_the_cube_does_nothing(self):
        before = self.state()
        r = self.page.locator('#cube').bounding_box()
        self.page.mouse.click(r['x'] + 3, r['y'] + 3)
        self.assertIsNone(self.ev('() => viewer.view.look'))
        self.assertSameView(self.state(), before)

    def test_cube_turns_with_the_view(self):
        self.look_from((-0.3, 0.8, -0.5))
        c = self.ev('''() => { viewer.cube.frame(true); const c = viewer.cube.camera;
                         return [c.quaternion.toArray(), c.position.toArray()]; }''')
        st = self.state()
        self.assertNear(c[0], st['q'], 1e-12)
        self.assertNear(c[1], mul(st['back'], 8), 1e-9)

    def test_cube_draws_only_when_the_view_turned(self):
        self.ev('() => { viewer.cube.frame(); }')
        key = self.ev('() => viewer.cube.drawn')
        self.ev('() => { viewer.view.target.x += 10; viewer.view.half *= 2; viewer.cube.frame(); }')
        self.assertEqual(self.ev('() => viewer.cube.drawn'), key, 'a move or a zoom leaves the cube as it is')
        self.look_from((0, -1, 0))
        self.page.evaluate(RAF2)
        self.assertNotEqual(self.ev('() => viewer.cube.drawn'), key)

    def test_cube_click_fits_only_the_shown_parts(self):
        self.ev('() => T.eye([%r], "hidden")' % PLATE)
        self.look_from(add((0, 0, 1), NUDGE))
        self.page.mouse.click(*self.cube_spot((0, 0, 1)))
        self.wait_look()
        self.assertView(self.state(), (0, 0, 1), union(BOX[POST], BOX[BAR], BOX[HOOK]))

    def test_cube_click_with_keep_z_up_on_lands_level(self):
        self.page.click('#zup')
        self.look_from(add((1, 1, 1), NUDGE))
        self.page.mouse.click(*self.cube_spot((1, 1, 1)))
        self.wait_look()
        st = self.state()
        self.assertView(st, (1, 1, 1), ALL)
        self.assertNear(st['right'][2], 0, 1e-9)


for _name, _d in cube_dirs():
    setattr(CubeTest, 'test_cube_' + _name, lambda self, d=_d: self.check_pick(d))


# ---------------------------------------------------------------------------------------------
VIEWS = {'front': (0, -1, 0), 'top': (0, 0, 1), 'right': (1, 0, 0), 'bottom': (0, 0, -1),
         'iso': (1, -1, 1), 'start': START}
FIT_TO = {'plate': [PLATE], 'post': [POST], 'bar': [BAR], 'hook': [HOOK],
          'plate_and_post': [PLATE, POST], 'post_and_hook': [POST, HOOK], 'every_part': [PLATE, POST, BAR, HOOK]}
EYES = {  # name: ({part: state}, box the fit should frame)
    'plate_hidden': ({PLATE: 'hidden'}, union(BOX[POST], BOX[BAR], BOX[HOOK])),
    'post_hidden': ({POST: 'hidden'}, union(BOX[PLATE], BOX[BAR], BOX[HOOK])),
    'arm_hidden': ({BAR: 'hidden', HOOK: 'hidden'}, union(BOX[PLATE], BOX[POST])),
    'plate_and_post_hidden': ({PLATE: 'hidden', POST: 'hidden'}, ARM),
    'only_hook_shown': ({PLATE: 'hidden', POST: 'hidden', BAR: 'hidden'}, BOX[HOOK]),
    'plate_see_through': ({PLATE: 'ghost'}, ALL),
    'all_but_post_see_through': ({PLATE: 'ghost', BAR: 'ghost', HOOK: 'ghost'}, ALL),
    'plate_see_through_rest_hidden': ({PLATE: 'ghost', POST: 'hidden', BAR: 'hidden', HOOK: 'hidden'}, BOX[PLATE]),
    'all_hidden_fits_everything': ({PLATE: 'hidden', POST: 'hidden', BAR: 'hidden', HOOK: 'hidden'}, ALL),
}
ISO_FROM = {'top_by_button': ((0, 0, 1), 'button'), 'bottom_by_key': ((0, 0, -1), 'key'),
            'front_by_button': ((0, -1, 0), 'button'), 'back_left_below_by_key': ((-1, 1, -0.5), 'key'),
            'iso_itself_by_key': ((1, -1, 1), 'key')}
KEY_BLOCKED = {  # name: (key, html of the focused element or None, modifier); the tests run as a Mac
    'fit_in_a_text_field': ('Shift+V', '<input type="text">', 'Meta'),        # ⇧⌘V pastes there
    'iso_in_a_number_field': ('0', '<input type="number">', 'Meta'),
    'top_in_a_text_area': ('4', '<textarea></textarea>', 'Meta'),
    'iso_in_an_editable_box': ('0', '<div contenteditable="true" tabindex="0">x</div>', 'Meta'),
    'fit_in_a_search_field': ('Shift+V', '<input type="search">', 'Meta'),
    'front_in_a_list': ('8', '<select><option>a</option></select>', 'Meta'),
    'iso_with_a_dialog_open': ('0', '<dialog open><button>x</button></dialog>', 'Meta'),
    'iso_with_ctrl_on_a_mac': ('0', None, 'Control'),
    'fit_with_ctrl_on_a_mac': ('Shift+V', None, 'Control'),
    'fit_with_alt_too': ('Alt+Shift+V', None, 'Meta'),
    'plain_v': ('v', None, None),
    'plain_0': ('0', None, None),
}


class FitTest(Shared):
    """Fit, fitTo, the ISO view and the keys and buttons for them."""

    def eyes(self, states):
        for name, state in states.items():
            self.ev('([n, s]) => T.eye([n], s)', [name, state])

    def check_fit_to(self, names):
        before = self.state()
        self.ev('(n) => T.fitTo(n)', names)
        self.assertTrue(self.ev('() => !!viewer.view.look'), 'fitTo moves smoothly')
        self.wait_look()
        st = self.state()
        self.assertSameTurn(st['q'], before['q'], 1e-9, 'fitTo keeps the turn')
        self.assertFits(st, union(*[BOX[n] for n in names]))

    def check_eyes(self, states, box):
        self.eyes(states)
        self.scramble()
        self.page.click('#fit')
        self.wait_look()
        self.assertView(self.state(), START, box)
        self.assertNear(self.ev('() => T.box(viewer.view.visibleBox())'), list(box), 1e-4)

    def check_view_fit(self, frm, how):
        self.look_from(frm)
        self.scramble()
        q = self.state()['q']
        self.page.mouse.move(640, 790)
        if how == 'button':
            self.page.click('#fit')
        else:
            self.page.keyboard.press('Meta+Shift+V')
        self.wait_look()
        st = self.state()
        self.assertNear(st['q'], q, 1e-9, 'fit keeps the turn')
        self.assertView(st, frm, ALL)

    def check_iso(self, frm, how):
        self.look_from(frm)
        self.page.click('#iso') if how == 'button' else self.page.keyboard.press('Meta+0')
        self.wait_look()
        st = self.state()
        self.assertView(st, ISO, ALL)
        self.assertNear(st['back'], ISO, 1e-5)

    def check_key_blocked(self, key, html, mod):
        self.scramble()
        before = self.state()
        if html:
            self.ev('(h) => { const d = document.createElement("div"); d.className = "tst"; d.innerHTML = h;'
                    ' d.style.cssText = "position:fixed;left:400px;top:20px;z-index:99"; document.body.append(d);'
                    ' (d.querySelector("button") || d.firstChild).focus(); }', html)
        self.page.keyboard.press('%s+%s' % (mod, key) if mod else key)
        self.assertIsNone(self.ev('() => viewer.view.look'))
        self.page.wait_for_timeout(100)
        self.assertSameView(self.state(), before)

    # ----- the page opens fitted -----
    def test_bounds_cover_every_part(self):
        self.assertNear(self.ev('() => T.box(viewer.view.bounds)'), list(ALL), 1e-4)

    def test_bounds_keep_hidden_parts(self):
        self.eyes({PLATE: 'hidden', POST: 'hidden'})
        self.assertNear(self.ev('() => T.box(viewer.view.bounds)'), list(ALL), 1e-4)
        self.assertNear(self.ev('() => T.box(viewer.view.visibleBox())'), list(ARM), 1e-4)

    def test_page_opens_fitted_from_the_start_view(self):
        # Nothing remembered: the page loads as the first time (test_viewer's init script clears it).
        self.page.evaluate('() => sessionStorage.removeItem("fresh")')
        self.page.reload()
        self.page.wait_for_function(LOADED, timeout=30000)
        self.page.evaluate(HELPERS)
        self.page.evaluate(EXTRA)
        self.assertView(self.state(), START, ALL)

    # ----- fitTo -----
    def test_fit_to_a_hidden_part_frames_its_box(self):
        self.eyes({HOOK: 'hidden'})
        self.check_fit_to([HOOK])

    def test_fit_to_nothing_does_nothing(self):
        before = self.state()
        self.ev('() => viewer.view.fitTo([])')
        self.assertIsNone(self.ev('() => viewer.view.look'))
        self.assertSameView(self.state(), before)

    def test_fit_to_from_the_top_view(self):
        self.look_from((0, 0, 1))
        self.ev('(n) => T.fitTo(n)', [BAR])
        self.wait_look()
        self.assertView(self.state(), (0, 0, 1), BOX[BAR])
        self.assertNear(self.state()['half'], 25 / ASPECT * MARGIN, 1e-6, 'a 50 mm bar seen from above: as wide as fits')

    def check_row_dblclick(self, name, box):
        self.row(name).locator('.name').dblclick()
        self.page.mouse.move(1, 1)
        self.wait_look()
        self.assertFits(self.state(), box)

    def check_canvas_dblclick(self, name, p):
        xy = self.spot(p)
        self.assertEqual(self.hit(xy)['path'], name if name in (PLATE, POST) else 'Arm / ' + name)
        self.page.mouse.dblclick(*xy)
        self.wait_look()
        self.assertFits(self.state(), BOX[name])

    def test_canvas_double_click_on_empty_space_does_nothing(self):
        xy = self.empty_spot()
        before = self.state()
        self.page.mouse.dblclick(*xy)
        self.assertIsNone(self.ev('() => viewer.view.look'))
        self.assertSameView(self.state(), before)

    def dbl_with_drag(self, px):
        """A double-click whose second press moves px to the right before letting go."""
        self.ev('() => { window.__dbl = 0; if (!window.__dblOn) viewer.view.canvas.addEventListener("dblclick", () => window.__dbl++);'
                ' window.__dblOn = true; }')
        x, y = self.spot([-20, 0, 50])                   # the top of the post
        before = self.state()
        m = self.page.mouse
        m.move(x, y)
        m.down()
        m.up()
        m.down(click_count=2)
        m.move(x + px, y, steps=2)
        m.up(click_count=2)
        self.assertEqual(self.ev('() => window.__dbl'), 1, 'the browser saw a double-click')
        return before

    def test_canvas_double_click_moving_4px_still_fills_the_view(self):
        before = self.dbl_with_drag(4)
        self.assertTrue(self.ev('() => !!viewer.view.look'))
        self.wait_look()
        st = self.state()
        self.assertNear(st['target'], center(BOX[POST]), 1e-4)
        self.assertLess(st['half'], before['half'] * 0.9)

    def test_canvas_double_click_moving_5px_is_a_drag(self):
        before = self.dbl_with_drag(5)
        self.assertIsNone(self.ev('() => viewer.view.look'))
        st = self.state()
        self.assertNear(st['half'], before['half'], 1e-12, 'no zoom')
        self.assertNotEqual(st['q'], before['q'], 'the drag turned the view')

    # ----- Fit and ISO, buttons and keys -----
    def test_the_old_f_and_i_keys_do_nothing(self):
        self.scramble()
        before = self.state()
        for k in ('f', 'i', 'Shift+F', 'Shift+I', '0'):
            self.page.keyboard.press(k)
        self.page.wait_for_timeout(400)
        self.assertEqual(self.state()['q'], before['q'])

    def test_keys_work_with_a_button_focused(self):
        self.page.focus('#iso')
        self.scramble()
        self.page.keyboard.press('Meta+Shift+V')
        self.wait_look()
        self.assertView(self.state(), START, ALL)

    def test_keys_work_with_the_checkbox_focused(self):
        self.page.click('#zup')
        self.page.keyboard.press('Meta+0')
        self.wait_look()
        self.assertView(self.state(), ISO, ALL)

    def test_other_keys_do_nothing(self):
        self.scramble()
        before = self.state()
        for k in ('g', 'o', 'z', 'Escape', 'Enter', ' ', 'ArrowLeft'):
            self.page.keyboard.press(k)
        self.assertIsNone(self.ev('() => viewer.view.look'))
        self.assertSameView(self.state(), before)

    def test_fit_twice_lands_in_the_same_place(self):
        self.page.click('#fit')
        self.wait_look()
        a = self.state()
        self.page.click('#fit')
        self.wait_look()
        self.assertSameView(self.state(), a, 1e-9)
        self.assertView(a, START, ALL)


for _n, _names in FIT_TO.items():
    setattr(FitTest, 'test_fit_to_' + _n, lambda self, n=_names: self.check_fit_to(n))
for _n, (_states, _box) in EYES.items():
    setattr(FitTest, 'test_fit_with_' + _n, lambda self, s=_states, b=_box: self.check_eyes(s, b))
for _v, _frm in VIEWS.items():
    for _how in ('button', 'key'):
        setattr(FitTest, 'test_fit_by_%s_from_%s' % (_how, _v), lambda self, f=_frm, h=_how: self.check_view_fit(f, h))
for _n, (_frm, _how) in ISO_FROM.items():
    setattr(FitTest, 'test_iso_from_' + _n, lambda self, f=_frm, h=_how: self.check_iso(f, h))
for _n, _args in KEY_BLOCKED.items():
    setattr(FitTest, 'test_key_ignored_' + _n, lambda self, a=_args: self.check_key_blocked(*a))
for _n, _box in ((PLATE, BOX[PLATE]), (POST, BOX[POST]), (BAR, BOX[BAR]), (HOOK, BOX[HOOK]), ('Arm', ARM)):
    setattr(FitTest, 'test_row_double_click_fills_the_view_with_' + _n.split()[0].lower(),
            lambda self, n=_n, b=_box: self.check_row_dblclick(n, b))
for _n, _p in ((PLATE, [30, -20, 6]), (POST, [-20, 0, 50]), (BAR, [10, 0, 46]), (HOOK, [27, -5, 30])):
    setattr(FitTest, 'test_canvas_double_click_fills_the_view_with_' + _n.split()[0].lower(),
            lambda self, n=_n, p=_p: self.check_canvas_dblclick(n, p))


# ---------------------------------------------------------------------------------------------
class LookTest(Shared):
    """lookAt and its animation, stopLook, free() and the lock."""

    def front_end(self, st0):
        right, up, _ = basis((0, -1, 0))
        return center(ALL), fit_half(right, up, ALL)

    def test_look_not_animated_is_there_at_once(self):
        self.ev('() => viewer.view.setLook(new T.V(0, -1, 0), false)')
        self.assertIsNone(self.ev('() => viewer.view.look'))
        self.assertView(self.state(), (0, -1, 0), ALL)

    def test_look_animated_starts_where_the_view_was(self):
        st0 = self.state()
        look = self.ev('''() => { viewer.view.setLook(new T.V(0, -1, 0)); const L = viewer.view.look;
                         return [L.q0.toArray(), L.p0.toArray(), L.h0, L.p1.toArray(), L.h1, T.state()]; }''')
        self.assertSameView(look[5], st0, 0, 'nothing moves before the next frame')
        self.assertNear(look[0], st0['q'], 0)
        self.assertNear(look[1], st0['target'], 0)
        self.assertEqual(look[2], st0['half'])
        target, half = self.front_end(st0)
        self.assertNear(look[3], target, 1e-6)
        self.assertNear(look[4], half, 1e-6)

    def check_look_at(self, dt):
        st0 = self.state()
        q1 = self.ev('(s) => { const v = viewer.view; v.setLook(new T.V(0, -1, 0), false); const q = v.camera.quaternion.toArray();'
                     ' v.setLook(new T.V(...s), false); return q; }', list(START))
        st = self.ev('(dt) => T.lookSteps([0, -1, 0], [dt])[0]', dt)
        target, half = self.front_end(st0)
        e = smooth(min(dt / LOOK_TIME, 1))
        self.assertSameTurn(st['q'], slerp(st0['q'], q1, e), 1e-6)
        self.assertNear(st['target'], add(st0['target'], mul(sub(target, st0['target']), e)), 1e-6)
        self.assertNear(st['half'], st0['half'] * (half / st0['half']) ** e, 1e-6)
        self.assertEqual(st['running'], dt < LOOK_TIME)

    def test_look_a_quarter_of_the_way(self):
        self.check_look_at(75)          # eased: 0.15625 of the way

    def test_look_half_way(self):
        self.check_look_at(150)

    def test_look_three_quarters_of_the_way(self):
        self.check_look_at(225)         # eased: 0.84375

    def test_look_still_running_just_before_look_time(self):
        self.check_look_at(LOOK_TIME - 1)

    def test_look_ends_at_look_time(self):
        self.check_look_at(LOOK_TIME)
        self.assertIsNone(self.ev('() => viewer.view.look'))

    def test_look_ends_exactly_on_the_new_view(self):
        st = self.ev('() => T.lookSteps([0, -1, 0], [10000])[0]')
        self.assertFalse(st['running'])
        self.assertView(st, (0, -1, 0), ALL, 1e-9)

    def test_look_in_real_time_takes_look_time(self):
        took = self.page.evaluate('''async () => { const v = viewer.view; v.setLook(new T.V(0, -1, 0)); const t0 = v.look.t0;
          await new Promise((r) => { const f = () => (v.look ? requestAnimationFrame(f) : r()); f(); });
          return performance.now() - t0; }''')
        self.assertGreaterEqual(took, LOOK_TIME - 1)
        self.assertLess(took, 3000)
        self.assertView(self.state(), (0, -1, 0), ALL)

    def test_stop_look_half_way_holds_the_view(self):
        mid = self.ev('() => { const s = T.lookSteps([0, -1, 0], [150])[0]; viewer.view.stopLook(); return s; }')
        self.page.evaluate(RAF2)
        self.page.wait_for_timeout(LOOK_TIME + 50)
        st = self.state()
        self.assertIsNone(self.ev('() => viewer.view.look'))
        self.assertNear(st['q'], mid['q'], 1e-12)
        self.assertNear(st['target'], mid['target'], 1e-12)
        self.assertNear(st['half'], mid['half'], 1e-12)

    def test_a_press_on_the_view_stops_a_look(self):
        self.page.mouse.move(*self.empty_spot())
        self.ev('() => viewer.view.setLook(new T.V(0, -1, 0))')
        self.page.mouse.down()
        self.assertIsNone(self.ev('() => viewer.view.look'))
        held = self.state()
        self.page.mouse.up()
        self.page.wait_for_timeout(LOOK_TIME + 50)
        self.assertSameView(self.state(), held, 0, 'the view stays where the press caught it')
        self.assertGreater(abs(held['back'][0]), 0.05, 'caught before it got to the front view')

    def test_the_wheel_stops_a_look(self):
        self.ev('() => viewer.view.setLook(new T.V(0, -1, 0))')
        self.ev('() => T.wheel(640, 400, 0)')                  # a wheel event that zooms by 1
        self.assertIsNone(self.ev('() => viewer.view.look'))

    def test_a_look_forgets_the_pivot(self):
        self.ev('() => { viewer.view.pivot = new T.V(1, 2, 3); viewer.view.fit(); }')
        self.assertIsNone(self.ev('() => viewer.view.pivot'))
        self.ev('() => { viewer.view.pivot = new T.V(1, 2, 3); viewer.view.fit(false); }')
        self.assertIsNone(self.ev('() => viewer.view.pivot'))

    def test_fit_animated_ends_where_fit_not_animated_does(self):
        self.scramble()
        a = self.ev('() => { viewer.view.fit(false); return T.state(); }')
        self.scramble()
        self.ev('() => viewer.view.fit()')
        self.wait_look()
        self.assertSameView(self.state(), a, 1e-9)

    def test_set_look_takes_any_length(self):
        a = self.ev('() => { viewer.view.setLook(new T.V(3, -2, 1), false); return T.state(); }')
        b = self.ev('() => { viewer.view.setLook(new T.V(30, -20, 10), false); return T.state(); }')
        self.assertSameView(a, b, 1e-12)
        self.assertView(a, (3, -2, 1), ALL)

    def test_set_look_steeper_than_0_99_turns_y_up(self):
        frm = (0, -0.1, 0.995)                        # z = 0.995 once made a unit vector
        self.look_from(frm)
        st = self.state()
        self.assertView(st, frm, ALL)
        self.assertNear(st['right'], [1, 0, 0], 1e-9, 'y up on the screen: x to the right')

    def test_set_look_just_under_0_99_keeps_z_up(self):
        frm = (0, -0.15, 0.985)
        self.look_from(frm)
        st = self.state()
        self.assertView(st, frm, ALL)
        self.assertNear(st['right'], [1, 0, 0], 1e-9)
        self.assertGreater(st['up'][2], 0)

    def test_look_at_an_empty_box_goes_to_the_origin(self):
        st = self.ev('() => { viewer.view.lookAt(viewer.view.camera.quaternion.clone(), false, new T.Box()); return T.state(); }')
        self.assertNear(st['target'], [0, 0, 0], 0)
        self.assertEqual(st['half'], 50)

    def test_look_at_a_tiny_box_stops_at_1_mm(self):
        st = self.ev('''() => { viewer.view.lookAt(viewer.view.camera.quaternion.clone(), false,
                          new T.Box(new T.V(5, 5, 5), new T.V(5.1, 5.1, 5.1))); return T.state(); }''')
        self.assertNear(st['target'], [5.05, 5.05, 5.05], 1e-9)
        self.assertNear(st['half'], MARGIN, 1e-12, 'never closer than 1 mm half height, with the margin')

    def test_a_wide_box_fits_by_its_width(self):
        self.look_from((0, -1, 0))
        st = self.ev('() => { viewer.view.lookAt(viewer.view.camera.quaternion.clone(), false, new T.Box(new T.V(-100, 0, 0), new T.V(100, 1, 10))); return T.state(); }')
        self.assertNear(st['half'], 100 / ASPECT * MARGIN, 1e-9)

    def test_a_tall_box_fits_by_its_height(self):
        self.look_from((0, -1, 0))
        st = self.ev('() => { viewer.view.lookAt(viewer.view.camera.quaternion.clone(), false, new T.Box(new T.V(-10, 0, 0), new T.V(10, 1, 300))); return T.state(); }')
        self.assertNear(st['half'], 150 * MARGIN, 1e-9)

    # ----- free() and the lock -----
    def test_free_when_unlocked(self):
        self.ev('() => T.watchBlocks()')
        self.assertEqual(self.ev('() => [viewer.view.free(), viewer.view.free(true)]'), [True, True])
        self.assertEqual(self.ev('() => window.__blocks'), [])

    def test_free_when_locked_says_why_and_passes_steady(self):
        self.ev('() => { T.watchBlocks(); viewer.view.locked = true; }')
        self.assertEqual(self.ev('() => [viewer.view.free(), viewer.view.free(true)]'), [False, False])
        self.assertEqual(self.ev('() => window.__blocks'), [False, True])

    def check_locked(self, act):
        self.ev('() => { T.watchBlocks(); viewer.view.locked = true; }')
        before = self.state()
        act(self)
        self.page.wait_for_timeout(50)
        self.assertIsNone(self.ev('() => viewer.view.look'))
        self.assertSameView(self.state(), before, 0, 'a locked view does not move')
        self.assertGreater(len(self.ev('() => window.__blocks')), 0, 'and says why')

    def test_locked_resize_keeps_the_canvas_size(self):
        self.ev('() => { viewer.view.locked = true; }')
        self.page.set_viewport_size({'width': 1000, 'height': 700})
        self.page.wait_for_timeout(150)
        self.page.evaluate(RAF2)
        self.assertEqual(self.ev('() => [viewer.view.width, viewer.view.height]'), [W, H])
        self.ev('() => { viewer.view.locked = false; viewer.view.resize(); }')
        self.assertEqual(self.ev('() => [viewer.view.width, viewer.view.height]'), [1000, 700], 'unlocked, it takes the new size')

    def test_locked_view_is_not_levelled(self):
        self.ev('() => { const v = viewer.view; v.setLook(new T.V(1, -1.2, 0.9), false); v.camera.quaternion.premultiply(new v.camera.quaternion.constructor().setFromAxisAngle(new T.V(0, 1, 0), 0.3)); }')
        before = self.state()
        self.ev('() => { viewer.view.locked = true; viewer.view.keepZUp = true; T.draw(); }')
        self.assertNear(self.state()['q'], before['q'], 0)
        self.ev('() => { viewer.view.locked = false; T.draw(); }')
        self.assertNear(self.state()['right'][2], 0, 1e-9, 'unlocked, the next frame levels it')


def _drag_mid(self):
    self.drag((640, 400), (700, 440))


def _right_drag(self):
    self.drag((640, 400), (700, 440), button='right')


def _cube_click(self):
    r = self.page.locator('#cube').bounding_box()
    self.page.mouse.click(r['x'] + r['width'] / 2, r['y'] + r['height'] / 2)


def _zup(self):
    self.page.click('#zup')
    self.assertFalse(self.page.is_checked('#zup'), 'the box stays unticked')


LOCKED = {
    'drag_turn': _drag_mid,
    'right_drag_move': _right_drag,
    'wheel': lambda self: (self.page.mouse.move(640, 400), self.page.mouse.wheel(0, -300)),
    'fit_button': lambda self: self.page.click('#fit'),
    'fit_key': lambda self: self.page.keyboard.press('Meta+Shift+V'),
    'iso_button': lambda self: self.page.click('#iso'),
    'iso_key': lambda self: self.page.keyboard.press('Meta+0'),
    'cube_click': _cube_click,
    'fit_to': lambda self: self.ev('(n) => T.fitTo(n)', [POST]),
    'keep_z_up_box': _zup,
    'zoom_at': lambda self: self.ev('() => viewer.view.zoomAt(100, 100, 0.5)'),
}
for _n, _act in LOCKED.items():
    setattr(LookTest, 'test_locked_blocks_' + _n, lambda self, a=_act: self.check_locked(a))


# ---------------------------------------------------------------------------------------------
SCALES = {  # half: (bar text, bar mm, grid text, grid step)
    0.06: ('0.02 mm', 0.02, '0.005 mm', 0.005),
    0.6: ('0.2 mm', 0.2, '0.05 mm', 0.05),
    6: ('2 mm', 2, '0.5 mm', 0.5),
    40: ('10 mm', 10, '5 mm', 5),
    50: ('10 mm', 10, '5 mm', 5),
    300: ('100 mm', 100, '50 mm', 50),
    3000: ('1 m', 1000, '500 mm', 500),
    30000: ('10 m', 10000, '5 m', 5000),
    3e6: ('1 km', 1e6, '500 m', 5e5),
    1e7: ('2 km', 2e6, '1 km', 1e6),
}


class MouseTest(Shared):
    """Turning, moving and zooming with the mouse; hit(); the scale bar and the grid; resizing."""

    # ----- turning -----
    def check_turn_about(self, name, p):
        xy = self.spot(p)
        h = self.hit(xy)
        self.assertEqual(h['path'], name)
        before = self.state()
        self.drag(xy, (xy[0] + 80, xy[1] + 40))
        self.assertNotEqual(self.state()['q'], before['q'])
        self.assertNear(self.screen(h['point']), xy, 1e-3, 'the point under the mouse stays put')
        self.assertNear(self.ev('() => viewer.view.pivot.toArray()'), h['point'], 1e-9)

    def test_drag_on_empty_space_turns_about_the_middle_of_the_parts(self):
        xy = self.empty_spot()
        mid = center(ALL)
        s = self.screen(mid)
        self.drag(xy, (xy[0] - 60, xy[1] + 30))
        self.assertNear(self.screen(mid), s, 1e-3)

    def test_a_press_that_cannot_be_captured_leaves_the_mouse_working(self):
        # A pointer already gone (a quick tap) can't be captured; it must not hold the view for good.
        self.ev('''() => viewer.view.canvas.dispatchEvent(new PointerEvent('pointerdown',
            { pointerId: 4242, bubbles: true, button: 0, buttons: 1, isPrimary: true }))''')
        st0 = self.state()
        x, y = self.empty_spot()
        self.drag((x, y), (x - 100, y))
        self.assertNotEqual(self.state()['q'], st0['q'])

    def test_drag_on_empty_space_keeps_the_last_pivot(self):
        xy = self.spot([-20, 0, 50])
        p = self.hit(xy)['point']
        self.drag(xy, (xy[0] + 30, xy[1]))
        s = self.screen(p)
        e = self.empty_spot()
        self.drag(e, (e[0] - 50, e[1] + 40))
        self.assertNear(self.screen(p), s, 1e-3)

    def test_drag_on_hidden_part_turns_about_what_is_behind(self):
        xy = self.spot([-20, -8, 20])                 # the post's front; the plate behind it
        self.ev('() => T.eye([%r], "hidden")' % POST)
        h = self.hit(xy)
        self.assertEqual(h['path'], PLATE)
        self.drag(xy, (xy[0] + 40, xy[1]))
        self.assertNear(self.ev('() => viewer.view.pivot.toArray()'), h['point'], 1e-9)

    def test_sideways_drag_turns_about_the_screen_up(self):
        st0 = self.state()
        x, y = self.empty_spot()
        self.drag((x, y), (x - 100, y))
        st = self.state()
        self.assertNear(st['up'], st0['up'], 1e-9, 'up stays')
        self.assertNear(st['back'], rotate(st0['back'], st0['up'], 100 * TURN_PER_PX), 1e-6)

    def test_up_down_drag_tilts_about_the_screen_right(self):
        st0 = self.state()
        x, y = self.empty_spot()
        self.drag((x, y), (x, y + 50))
        st = self.state()
        self.assertNear(st['right'], st0['right'], 1e-9, 'right stays')
        self.assertNear(st['back'], rotate(st0['back'], st0['right'], -50 * TURN_PER_PX), 1e-6)

    def test_a_turn_keeps_the_zoom(self):
        h = self.state()['half']
        self.drag((640, 400), (720, 330))
        self.assertEqual(self.state()['half'], h)

    def test_keep_z_up_sideways_drag_spins_about_z(self):
        self.page.click('#zup')
        st0 = self.state()
        x, y = self.empty_spot()
        self.drag((x, y), (x + 70, y))
        st = self.state()
        self.assertNear(st['back'], rotate(st0['back'], [0, 0, 1], -70 * TURN_PER_PX), 1e-6)
        self.assertNear(st['right'][2], 0, 1e-9)

    def test_keep_z_up_after_many_drags(self):
        self.page.click('#zup')
        for d in ((60, 70), (-90, 20), (30, -80), (120, 120)):
            self.drag((640, 400), (640 + d[0], 400 + d[1]))
        st = self.state()
        self.assertNear(st['right'][2], 0, 1e-9)
        self.assertGreaterEqual(st['up'][2], -1e-9)

    def test_keep_z_up_stops_at_the_top(self):
        self.page.click('#zup')
        self.drag((640, 300), (640, 790), steps=30)       # 490 px: far past straight down
        st = self.state()
        self.assertGreaterEqual(st['up'][2], -1e-6)
        self.assertNear(st['right'][2], 0, 1e-9)
        self.assertGreater(st['back'][2], 0.99, 'looking straight down, not flipped over')

    def test_without_keep_z_up_a_drag_tips_the_view(self):
        for _ in range(3):
            self.drag((640, 400), (700, 470))
        self.assertGreater(abs(self.state()['right'][2]), 0.01)

    def test_keep_z_up_levels_the_view_on_the_next_frame(self):
        for _ in range(3):
            self.drag((640, 400), (700, 470))
        st0 = self.state()
        self.ev('() => { viewer.view.keepZUp = true; T.draw(); }')
        st = self.state()
        self.assertNear(st['back'], st0['back'], 1e-9, 'it keeps looking the same way')
        self.assertNear(st['right'][2], 0, 1e-9)
        self.assertGreater(st['up'][2], 0)

    def test_keep_z_up_looking_straight_down_keeps_the_right_side(self):
        self.look_from((0, 0, 1))
        self.ev('''() => { const v = viewer.view, Q = v.camera.quaternion.constructor;
                     v.camera.quaternion.premultiply(new Q().setFromAxisAngle(new T.V(0, 0, 1), 0.5)); }''')
        st0 = self.state()
        self.ev('() => { viewer.view.keepZUp = true; T.draw(); }')
        st = self.state()
        self.assertNear(st['right'], st0['right'], 1e-9)
        self.assertNear(st['back'], [0, 0, 1], 1e-9)

    def test_keep_z_up_holds_a_still_view(self):
        a, b = math.radians(-117), math.radians(-28)
        self.look_from((math.cos(b) * math.cos(a), math.cos(b) * math.sin(a), math.sin(b)))
        self.ev('() => { viewer.view.keepZUp = true; T.draw(); }')
        st0 = self.state()
        self.ev('() => { for (let i = 0; i < 1200; i++) viewer.view.frame(performance.now()); }')
        self.assertNear(self.state()['back'], st0['back'], 1e-9)

    # ----- moving -----
    def check_pan(self, how, half=None):
        if half:
            self.ev('(h) => { viewer.view.half = h; }', half)
        st0 = self.state()
        a, b = (600, 380), (660, 420)
        if how == 'shift':
            self.page.keyboard.down('Shift')
            self.drag(a, b)
            self.page.keyboard.up('Shift')
        else:
            self.drag(a, b, button=how)
        st = self.state()
        k = 2 * st0['half'] / H
        want = add(add(st0['target'], mul(st0['right'], -60 * k)), mul(st0['up'], 40 * k))
        self.assertNear(st['target'], want, 1e-6)
        self.assertNear(st['q'], st0['q'], 0, 'moving does not turn')
        self.assertEqual(st['half'], st0['half'])

    def test_right_drag_moves(self):
        self.check_pan('right')

    def test_middle_drag_moves(self):
        self.check_pan('middle')

    def test_shift_drag_moves(self):
        self.check_pan('shift')

    def test_right_drag_moves_less_zoomed_in(self):
        self.check_pan('right', half=4)

    def test_a_moved_point_follows_the_mouse(self):
        p = [30, -20, 6]
        s = self.screen(p)
        xy = self.spot(p)
        self.drag(xy, (xy[0] - 123, xy[1] + 45), button='right')
        self.assertNear(self.screen(p), [s[0] - 123, s[1] + 45], 1e-3)

    # ----- zooming -----
    def check_wheel(self, xy, delta, mode=0, ctrl=False, real=False):
        st0 = self.state()
        p = self.ev('([x, y]) => { const v = viewer.view, k = v.mmPerPx(); return v.target.clone()'
                    '.addScaledVector(v.right(), (x - v.width / 2) * k).addScaledVector(v.up(), -(y - v.height / 2) * k).toArray(); }',
                    list(xy))
        if real:
            self.page.mouse.move(*xy)
            self.page.mouse.wheel(0, delta)
            self.until('(h) => viewer.view.half !== h', st0['half'])
        else:
            self.ev('(a) => T.wheel(...a)', [xy[0], xy[1], delta, mode, ctrl])
        st = self.state()
        f = math.exp(delta * (16 if mode == 1 else 1) * (0.01 if ctrl else 0.0015))
        self.assertNear(st['half'], st0['half'] * f, st0['half'] * 1e-9)
        self.assertNear(self.screen(p), xy, 1e-3, 'the point under the mouse stays put')
        self.assertNear(st['q'], st0['q'], 0)

    def test_wheel_up_zooms_in_about_the_mouse(self):
        self.check_wheel((900, 250), -200, real=True)

    def test_wheel_down_zooms_out_about_the_mouse(self):
        self.check_wheel((300, 600), 300, real=True)

    def test_wheel_in_lines_zooms_16_times_more(self):
        self.check_wheel((700, 300), -3, mode=1)

    def test_pinch_zooms_faster(self):
        self.check_wheel((500, 450), -20, ctrl=True)

    def test_wheel_in_the_middle_keeps_the_target(self):
        st0 = self.state()
        self.ev('() => T.wheel(640, 400, -100)')
        self.assertNear(self.state()['target'], st0['target'], 1e-9)

    def test_zoom_in_stops_at_0_05(self):
        self.ev('() => viewer.view.zoomAt(640, 400, 1e-9)')
        self.assertEqual(self.state()['half'], 0.05)

    def test_zoom_out_stops_at_1e7(self):
        self.ev('() => viewer.view.zoomAt(640, 400, 1e12)')
        self.assertEqual(self.state()['half'], 1e7)

    def test_zoom_stopped_at_the_limit_still_keeps_the_point(self):
        xy = (900, 200)
        p = self.ev('([x, y]) => { const v = viewer.view, k = v.mmPerPx(); return v.target.clone()'
                    '.addScaledVector(v.right(), (x - v.width / 2) * k).addScaledVector(v.up(), -(y - v.height / 2) * k).toArray(); }',
                    list(xy))
        self.ev('() => viewer.view.zoomAt(900, 200, 1e-9)')
        self.assertNear(self.screen(p), xy, 1e-3)

    # ----- what's where -----
    def check_hit(self, name, p):
        h = self.hit(self.screen(p))
        self.assertEqual(h['path'], name)
        self.assertNear(h['point'], p, 1e-3)

    def test_hit_on_empty_space_is_nothing(self):
        self.assertIsNone(self.hit(self.empty_spot()))
        self.assertIsNone(self.ev('() => viewer.view.hit(-5, -5)'), 'off the canvas')

    def test_hit_goes_through_a_see_through_part(self):
        p = [-20, -8, 20]                               # the post's front, the plate behind
        xy = self.screen(p)
        self.assertEqual(self.hit(xy)['path'], POST)
        self.ev('() => T.eye([%r], "ghost")' % POST)
        h = self.hit(xy)
        self.assertEqual(h['path'], PLATE)
        _, _, back = basis(START)
        s = (p[2] - 6) / back[2]                         # along the line of sight down to the plate's top
        self.assertNear(h['point'], sub(p, mul(back, s)), 1e-3)

    def test_hit_goes_through_a_hidden_part(self):
        self.look_from((0, 0, 1))
        xy = self.screen([10, 0, 46])                   # the bar's top, seen from above; the plate under it
        self.assertEqual(self.hit(xy)['path'], 'Arm / ' + BAR)
        self.ev('() => T.eye(["Bar"], "hidden")')
        h = self.hit(xy)
        self.assertEqual(h['path'], PLATE)
        self.assertNear(h['point'], [10, 0, 6], 1e-3)

    def test_hit_names_the_part_with_its_group(self):
        self.assertEqual(self.hit(self.screen([27, -5, 30]))['path'], 'Arm / Hook')

    def test_mm_per_px(self):
        self.assertNear(self.ev('() => viewer.view.mmPerPx()'), 2 * self.state()['half'] / H, 1e-12)
        self.ev('() => { viewer.view.half = 400; }')
        self.assertEqual(self.ev('() => viewer.view.mmPerPx()'), 1)

    def test_the_target_is_the_middle_of_the_screen(self):
        self.drag((600, 380), (700, 300), button='right')
        self.assertNear(self.screen(self.state()['target']), [W / 2, H / 2], 1e-3)

    def test_the_camera_sits_outside_everything(self):
        self.ev('() => { viewer.view.half = 3000; viewer.view.target.set(5000, -2000, 30); T.draw(); }')
        r = self.ev('''() => { const v = viewer.view, cam = v.camera, b = v.bounds, g = v.grid;
          const toCam = (p) => p.clone().sub(cam.position).dot(v.back().negate());
          const corners = []; for (let i = 0; i < 8; i++) corners.push(new T.V(i & 1 ? b.max.x : b.min.x, i & 2 ? b.max.y : b.min.y, i & 4 ? b.max.z : b.min.z));
          const gc = []; for (const [x, y] of [[-1, -1], [1, -1], [-1, 1], [1, 1]]) gc.push(new T.V(g.position.x + x * 60 * v.gridStep, g.position.y + y * 60 * v.gridStep, g.position.z));
          const d = [...corners, ...gc].map(toCam);
          return [Math.min(...d), Math.max(...d), cam.near, cam.far]; }''')
        self.assertGreater(r[0], r[2], 'everything is past the near plane')
        self.assertLess(r[1], r[3], 'and before the far one')

    # ----- resizing -----
    def test_resize_keeps_the_view(self):
        st0 = self.state()
        self.page.set_viewport_size({'width': 1000, 'height': 700})
        self.until('() => viewer.view.width === 1000 && viewer.view.height === 700')
        st = self.state()
        self.assertSameView(st, st0, 0)
        self.assertEqual(self.ev('() => viewer.view.mmPerPx()'), 2 * st0['half'] / 700)
        self.assertNear(self.screen(st['target']), [500, 350], 1e-3)
        size = self.ev('() => [viewer.view.canvas.clientWidth, viewer.view.canvas.clientHeight, viewer.view.canvas.width / devicePixelRatio]')
        self.assertEqual(size, [1000, 700, 1000])

    # ----- the scale bar and the grid -----
    def check_scale(self, half, text, mm, grid_text, step):
        self.ev('(h) => { viewer.view.half = h; }', half)
        self.page.evaluate(RAF2)
        b = self.ev('() => T.bar()')
        k = 2 * half / H
        self.assertEqual(b['text'], text)
        self.assertNear(b['px'], mm / k, 1e-3)              # the style keeps 3 decimals
        self.assertEqual(b['grid'], ' · grid ' + grid_text)
        self.assertNear(b['step'], step, step * 1e-9)
        self.assertEqual(nice_step(80 * k), mm, 'the bar is the next 1, 2 or 5 step past 80 px')
        self.assertEqual(nice_step(30 * k), step, 'grid squares at least 30 px')

    def grid(self):
        return self.ev('() => { T.draw(); const g = viewer.view.grid; return [...g.position.toArray(), viewer.view.gridStep]; }')

    def test_grid_sits_just_under_the_lowest_part(self):
        self.assertNear(self.grid()[2], 0 - 80 * 0.002, 1e-9)

    def test_grid_follows_the_target_seen_from_above(self):
        self.look_from((0, 0, 1))
        self.ev('() => viewer.view.target.set(1234, -567, 25)')
        g = self.grid()
        self.assertEqual(g[3], 5)
        self.assertNear(g[:2], [1250, -550], 1e-9, 'on whole jumps of 10 squares, nearest the target')

    def test_grid_follows_where_the_view_meets_the_plate(self):
        frm = (0, -1, 1)                          # 45 degrees: the middle line meets the plate 25 mm further back
        self.look_from(frm)
        self.ev('() => viewer.view.target.set(0, 10, 25)')
        g = self.grid()
        step = g[3]
        hop = 10 * step
        my = 10 + (25 + 0.16)
        self.assertNear(g[1], round(my / hop) * hop, 1e-9)
        self.assertNotEqual(g[1], round(10 / hop) * hop, 'not the target itself')

    def test_grid_takes_the_target_when_looking_almost_level(self):
        frm = (0, -1, 0.2)                        # the middle line hardly falls: the target's own x, y
        self.look_from(frm)
        self.ev('() => viewer.view.target.set(0, 10, 25)')
        g = self.grid()
        hop = 10 * g[3]
        self.assertNear(g[:2], [0, round(10 / hop) * hop], 1e-9)

    def test_no_grid_from_below(self):
        """The grid is the ground: from below it would lie over the model, and the scale says nothing of it."""
        for frm, want in (((0, 0, 1), True), ((1, -1, 1), True), ((0, -1, 0), True), ((1, 0, 0), True),
                          ((0, -1, -0.05), False), ((1, -1, -1), False), ((0, 0, -1), False), ((1, -1, 0.05), True)):
            self.look_from(frm)
            self.page.evaluate(RAF2)
            self.assertEqual(self.ev('() => { T.draw(); return viewer.view.grid.visible; }'), want, frm)
            self.assertEqual(bool(self.ev('() => T.bar()')['grid']), want, frm)
        # A new grid made while looking from below (a zoom, a part that changed) is hidden too.
        self.look_from((1, -1, -1))
        self.ev('() => { viewer.view.half *= 20; viewer.view.partsChanged(); T.draw(); }')
        self.assertFalse(self.ev('() => viewer.view.grid.visible'))

    def test_grid_does_not_move_for_small_pans(self):
        self.look_from((0, 0, 1))
        g0 = self.ev('() => { T.draw(); return viewer.view.gridKey; }')
        self.ev('() => { viewer.view.target.x += 3; viewer.view.target.y -= 4; }')
        self.assertEqual(self.ev('() => { T.draw(); return viewer.view.gridKey; }'), g0)


for _n, _p in ((PLATE, [30, -20, 6]), (POST, [-20, 0, 50]), (BAR, [10, 0, 46]), (HOOK, [27, -5, 30])):
    _short = _n.split()[0].lower()
    _path = _n if _n in (PLATE, POST) else 'Arm / ' + _n
    setattr(MouseTest, 'test_drag_turns_about_the_point_on_the_' + _short,
            lambda self, n=_path, p=_p: self.check_turn_about(n, p))
    setattr(MouseTest, 'test_hit_on_the_' + _short, lambda self, n=_path, p=_p: self.check_hit(n, p))
for _half, _want in SCALES.items():
    setattr(MouseTest, 'test_scale_bar_and_grid_at_half_%s' % ('%g' % _half).replace('.', '_').replace('+', ''),
            lambda self, h=_half, w=_want: self.check_scale(h, *w))


if __name__ == '__main__':
    unittest.main()
