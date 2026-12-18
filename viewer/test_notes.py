"""More browser tests for the notes: the picture with marks (annotate.js) and saving it (serve.py).

Run from this folder (needs uv):

    uv run -q --with playwright==1.61.0 python -m unittest test_notes

Each class has one project, one server and one page. Before each test the page closes the note
the last test left, turns the view to the same look and opens a fresh note, so tests never wait for
the page to load again. In a 1280 x 800 window the picture is as wide as the view: one picture px
per screen px, so most expected values are exact. Points in the tests are picture px unless a name
says screen.

Some presses clear annotate.js's lastPress first: two presses on one spot within 400 ms count as a
double-click, and tests run faster than any hand. One test keeps it, to show what that does.
"""
import json
import math
import re
import unittest
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

import test_viewer as tv
from test_viewer import Base, WIDE, POST, BAR, HOOK, PLATE, png_size


def words_of(text):
    """A text mark's words in the SVG: one <tspan> per line (Shift+Enter breaks a line)."""
    return '\n'.join(t.text or '' for t in text)


def setUpModule():
    tv.setUpModule()


def tearDownModule():
    tv.tearDownModule()


ARM_BAR, ARM_HOOK = 'Arm / ' + BAR, 'Arm / ' + HOOK
COLORS = {'red': '#e03131', 'orange': '#f08c00', 'blue': '#1971c2', 'green': '#2f9e44', 'black': '#212529'}
CUSTOM = '#7048e8'
TEXT = {2: 14, 4: 18, 8: 24}           # text size for each width button
DRAWN = ['pen', 'line', 'arrow', 'box', 'ellipse']
KINDS = DRAWN + ['text']
HANDLES = ['nw', 'n', 'ne', 'e', 'se', 's', 'sw', 'w']
NS = '{http://www.w3.org/2000/svg}'
LOCKED = 'Save or discard your marks to move the view'
ASK = 'Discard your marks?'
A, B = (400, 150), (520, 250)          # the standard mark: from A to B, middle at (460, 200)
MID = (460, 200)
CROP = {'x': 400, 'y': 150, 'w': 160, 'h': 140}
GLOWS = '() => document.querySelector("#annotate .exit").classList.contains("glow")'


def r1(v):
    """annotate.js's rounding to tenths (Math.round, halves up)."""
    return math.floor(v * 10 + 0.5) / 10


def nums(d):
    return [float(x) for x in re.findall(r'-?\d+(?:\.\d+)?', d)]


def push(h):
    """How far a test drags handle h: out from the box on the edges it moves, sideways on the rest
    (which must change nothing)."""
    dx = 30 if 'e' in h else -30 if 'w' in h else 7
    dy = 20 if 's' in h else -20 if 'n' in h else 9
    return dx, dy


def handle_spot(b, h):
    """Handle h of box b = (x1, y1, x2, y2)."""
    x1, y1, x2, y2 = b
    x = x1 if 'w' in h else x2 if 'e' in h else (x1 + x2) / 2
    y = y1 if 'n' in h else y2 if 's' in h else (y1 + y2) / 2
    return x, y


def pushed_box(b, h):
    """Box b after handle h is dragged by push(h)."""
    x1, y1, x2, y2 = b
    dx, dy = push(h)
    if 'w' in h: x1 += dx
    if 'e' in h: x2 += dx
    if 'n' in h: y1 += dy
    if 's' in h: y2 += dy
    return x1, y1, x2, y2


def cam_up(v):
    """The camera's up for view3d.setLook(v): Z up, or Y when looking straight down or up."""
    n = math.sqrt(sum(c * c for c in v))
    back = [c / n for c in v]
    up = (0, 1, 0) if abs(back[2]) > 0.99 else (0, 0, 1)
    cross = lambda a, b: [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
    right = cross(up, back)
    m = math.sqrt(sum(c * c for c in right))
    return cross(back, [c / m for c in right])


class Note(Base):
    """One page for the class; a fresh note for each test."""
    auto = True                         # open a note before each test

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ctx.grant_permissions(['clipboard-read', 'clipboard-write'])
        cls.pg = None
        cls.errs, cls.native = [], []

    @classmethod
    def tearDownClass(cls):
        if cls.pg:
            cls.pg.close()
        super().tearDownClass()

    def setUp(self):
        self.project = self.shared
        self.errors = self.errs
        self.errs.clear()
        self.native.clear()
        if self.pg is None:
            Base.open(self)
            cls = type(self)
            cls.pg = self.page
            # The browser's own confirm() never shows: a browser built into an app answers it with Cancel.
            self.page.on('dialog', lambda d: (cls.native.append(d.message), d.dismiss()))
        self.page = self.pg
        self.reset()
        if self.auto:
            self.fresh()

    def tearDown(self):
        page, self.page = self.page, None   # kept for the next test
        page.unroute('**/notes')
        try:
            page.mouse.up()
        except Exception:
            pass
        self.assertEqual(self.errors, [], 'errors in the page')
        self.assertEqual(self.native, [], 'no confirm(), alert() or prompt() of the browser')

    # ----- getting a note -----
    def question(self):
        """The question the page asks on itself, or None."""
        return self.ev("() => { const d = document.getElementById('ask'); return d?.open ? d.querySelector('p').textContent : null; }")

    def reset(self, look=(1, -1, 1), viewport=WIDE):
        """Closes any note, shows every part, turns the view to look, sizes the window."""
        self.ev('''(look) => { const n = viewer.notes;
          document.getElementById('ask')?.close();
          if (n.isOpen) { n.saveButton.disabled = false; n.close(); }
          const off = [...viewer.parts.leaves.values()].filter((l) => l.state !== 'shown');
          if (off.length) viewer.parts.set(off, 'shown');
          viewer.view.keepZUp = false; document.getElementById('zup').checked = false;
          document.getElementById('toast').hidden = true;
          viewer.view.setLook(new T.V(...look), false); }''', list(look))
        if self.page.viewport_size != viewport:
            self.page.set_viewport_size(viewport)
            self.until('(w) => innerWidth === w', viewport['width'])
            self.page.wait_for_timeout(100)

    def fresh(self):
        self.page.click('#t-comment')
        self.page.locator('#annotate').wait_for(state='visible')
        self.left, self.top, self.W, self.H, self.k = self.ev('''() => { const n = viewer.notes;
          n.setTool('pen'); n.prevTool = 'pen'; n.setColor('#e03131'); n.setWidth(4); n.lastPress = null;
          const r = n.svg.getBoundingClientRect(); return [r.left, r.top, n.W, n.H, n.k]; }''')

    # ----- where things are -----
    def s(self, x, y):
        """Screen spot of a picture point (with the picture fitted)."""
        return (self.left + x / self.k, self.top + y / self.k)

    def n(self, expr):
        return self.ev('() => viewer.notes.%s' % expr)

    def marks(self):
        return self.n('marks')

    def live(self, sel):
        """The attributes of the elements on the picture on screen that match sel."""
        return self.ev('''(sel) => [...viewer.notes.svg.querySelectorAll(sel)].map((e) =>
          ({ ...Object.fromEntries([...e.attributes].map((a) => [a.name, a.value])), text: e.textContent }))''', sel)

    def done(self):
        return self.page.locator('#annotate button.primary')

    def msg(self):
        return self.page.inner_text('#annotate .amsg')

    # ----- doing things -----
    def tool(self, name):
        self.page.click('#annotate button.tool[data-tool=%s]' % name)

    def color(self, c):
        self.page.click('#annotate button.color[data-color="%s"]' % c)

    def width(self, w):
        self.page.click('#annotate button.width[data-width="%s"]' % w)

    def pick_color(self, c):
        """The native color picker can't be driven; this is what it sends."""
        self.ev('(c) => { const p = viewer.notes.picker; p.value = c; p.dispatchEvent(new Event("change")); }', c)

    def fresh_press(self, screen):
        ok = self.ev('''([x, y]) => { viewer.notes.lastPress = null; const e = document.elementFromPoint(x, y);
          return !!e && viewer.notes.stage.contains(e); }''', list(screen))
        self.assertTrue(ok, 'the press at %s lands on the picture' % (screen,))

    def sdrag(self, a, b, button='left', steps=8):
        """A drag between screen spots, as a fresh press."""
        self.fresh_press(a)
        self.drag(a, b, button, steps)

    def stroke(self, a, b, button='left', steps=8):
        self.sdrag(self.s(*a), self.s(*b), button, steps)

    def click(self, p):
        spot = self.s(*p)
        self.fresh_press(spot)
        self.page.mouse.click(*spot)

    def key(self, k):
        self.page.keyboard.press(k)

    def write(self, p, words, enter=True):
        self.tool('text')
        self.click(p)
        self.page.keyboard.type(words)
        if enter:
            self.key('Enter')

    def draw(self, kind, a=A, b=B):
        """One mark of a kind with the color and width on now: a drag from a to b, or 'note' at a."""
        self.tool(kind)
        if kind == 'text':
            self.write(a, 'note')
        else:
            self.stroke(a, b)

    def save(self):
        """Clicks Save and returns the new note: its JSON path, the JSON and the SVG's root."""
        before = set(self.project.notes())
        self.done().click()
        self.until('() => !viewer.notes.isOpen')
        new = sorted(set(self.project.notes()) - before)
        self.assertEqual(len(new), 1, 'one note saved')
        f = new[0]
        return f, json.loads(f.read_text(encoding='utf-8')), ET.fromstring(f.with_suffix('.svg').read_text(encoding='utf-8'))

    def fail_save(self):
        self.done().click()
        self.until('() => document.querySelector("#annotate .amsg").textContent.startsWith("Not saved")')
        return self.msg()

    def bbox(self, pts):
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return min(xs), min(ys), max(xs), max(ys)

    def camera(self):
        return self.ev('() => T.state()')


# ---------------------------------------------------------------------------------------------
class MarkTest(Note):
    """Each tool's mark: color, width, handles, moving, deleting, tiny drags, the picture's edges."""


def color_case(kind, color, custom=False):
    def test(self):
        if custom:
            self.pick_color(color)
            self.assertTrue(self.n('custom.classList.contains("on")'))
        else:
            self.color(color)
            self.assertEqual(self.ev('() => [...document.querySelectorAll("#annotate .color.on")].map((b) => b.dataset.color)'), [color])
        self.draw(kind)
        f, note, root = self.save()
        m = note['marks'][0]
        self.assertEqual((m['type'], m['color']), (kind, color))
        self.assertEqual(root.get('viewBox'), '0 0 %d %d' % (self.W, self.H))
        els = list(root)
        tags = [e.tag.replace(NS, '') for e in els]
        if kind == 'text':
            self.assertEqual(tags, ['text'])
            self.assertEqual((els[0].get('fill'), els[0].get('stroke'), words_of(els[0])), (color, '#fff', 'note'))
        elif kind == 'arrow':
            self.assertEqual(tags, ['path', 'path'])
            self.assertEqual((els[0].get('stroke'), els[0].get('fill')), (color, 'none'), 'the shaft')
            self.assertEqual((els[1].get('fill'), els[1].get('stroke')), (color, None), 'the head')
        else:
            self.assertEqual(tags, [{'pen': 'path', 'line': 'path', 'box': 'rect', 'ellipse': 'ellipse'}[kind]])
            self.assertEqual((els[0].get('stroke'), els[0].get('fill')), (color, 'none'))
    return test


for i, kind in enumerate(KINDS):
    name, c = list(COLORS.items())[(i + 1) % 5]
    setattr(MarkTest, 'test_%s_in_%s_saved' % (kind, name), color_case(kind, c))
    setattr(MarkTest, 'test_%s_in_a_picked_color_saved' % kind, color_case(kind, CUSTOM, custom=True))


def width_case(kind, w):
    def test(self):
        self.width(w)
        self.assertEqual(self.ev('() => [...document.querySelectorAll("#annotate .width.on")].map((b) => +b.dataset.width)'), [w])
        self.draw(kind)
        m = self.marks()[0]
        red = '[stroke="#e03131"]'
        if kind == 'text':
            self.assertEqual((m['size'], m['width']), (TEXT[w], w))
            t, = self.live('text')
            self.assertEqual((float(t['font-size']), float(t['stroke-width'])), (TEXT[w], r1(TEXT[w] * 0.18)))
            return
        self.assertEqual(m['width'], w)
        if kind == 'box':
            r, = self.live('rect' + red)
            self.assertEqual((float(r['stroke-width']), float(r['rx'])), (w, w), 'the corners round with the width')
        elif kind == 'ellipse':
            e, = self.live('ellipse' + red)
            self.assertEqual(float(e['stroke-width']), w)
        elif kind == 'arrow':
            shaft, = self.live('path' + red)
            head, = self.live('path[fill="#e03131"]')
            self.assertEqual(float(shaft['stroke-width']), w)
            a = math.atan2(B[1] - A[1], B[0] - A[0])
            L = 0.95 * (max(w * 4, w + 10) + 0.55 * w)
            self.assertNear(nums(shaft['d']), [*A, B[0] - 0.7 * L * math.cos(a), B[1] - 0.7 * L * math.sin(a)], 0.11,
                            'the shaft stops inside the head')
            wing = lambda s: [B[0] - L * math.cos(a + s), B[1] - L * math.sin(a + s)]
            self.assertNear(nums(head['d']), [*B, *wing(0.45), *wing(-0.45)], 0.11)
        else:
            p, = self.live('path' + red)
            self.assertEqual(float(p['stroke-width']), w)
    return test


for kind in KINDS:
    for w in (2, 8):
        setattr(MarkTest, 'test_%s_width_%d' % (kind, w), width_case(kind, w))


def handle_case(kind, h):
    def test(self):
        self.draw(kind)
        self.tool('select')
        self.click(MID)
        self.assertEqual(self.n('sel'), 0)
        box = (*A, *B)
        spot = handle_spot(box, h)
        dx, dy = push(h)
        self.stroke(spot, (spot[0] + dx, spot[1] + dy))
        want = pushed_box(box, h)
        m = self.marks()[0]
        if kind == 'pen':
            self.assertNear(self.bbox(m['points']), want, 1e-6)
            return
        self.assertEqual((m['from'], m['to']), (list(want[:2]), list(want[2:])))
        x1, y1, x2, y2 = want
        if kind == 'box':
            r, = self.live('rect[stroke="#e03131"]')
            self.assertEqual([float(r[k]) for k in ('x', 'y', 'width', 'height')], [x1, y1, x2 - x1, y2 - y1])
        else:
            e, = self.live('ellipse[stroke="#e03131"]')
            self.assertEqual([float(e[k]) for k in ('cx', 'cy', 'rx', 'ry')], [r1((x1 + x2) / 2), r1((y1 + y2) / 2), r1((x2 - x1) / 2), r1((y2 - y1) / 2)])
    return test


for kind in ('box', 'ellipse', 'pen'):
    for h in HANDLES if kind == 'box' else (['nw', 'ne', 'se', 'sw'] if kind == 'ellipse' else ['n', 'e', 's', 'w']):
        setattr(MarkTest, 'test_resize_%s_from_%s' % (kind, h), handle_case(kind, h))


def end_case(kind, end):
    def test(self):
        self.draw(kind)
        self.tool('select')
        self.click(MID)
        self.assertEqual(len(self.live('rect[fill="#fff"]')), 2, 'a line has a handle at each end, no box')
        spot = A if end == 'from' else B
        self.stroke(spot, (380, 300))
        m = self.marks()[0]
        self.assertEqual(m[end], [380, 300])
        self.assertEqual(m['to' if end == 'from' else 'from'], list(B if end == 'from' else A), 'the other end stays')
    return test


for kind in ('line', 'arrow'):
    for end in ('from', 'to'):
        setattr(MarkTest, 'test_%s_%s_end_drags' % (kind, end), end_case(kind, end))


def move_case(kind):
    def test(self):
        self.draw(kind)
        before = self.marks()[0]
        self.tool('select')
        grab = (405, 158) if kind == 'text' else MID       # a mark not picked yet moves in one press
        self.stroke(grab, (grab[0] + 37, grab[1] + 23))
        m = self.marks()[0]
        shift = lambda p: [p[0] + 37, p[1] + 23]
        if kind == 'pen':
            self.assertNear([c for p in m['points'] for c in p], [c for p in before['points'] for c in shift(p)], 1e-9)
        elif kind == 'text':
            self.assertEqual((m['at'], m['text']), (shift(before['at']), 'note'))
        else:
            self.assertEqual((m['from'], m['to']), (shift(before['from']), shift(before['to'])))
        self.assertEqual(self.n('sel'), 0)
    return test


def delete_case(kind, key):
    def test(self):
        self.draw(kind)
        self.tool('select')
        self.click((405, 158) if kind == 'text' else MID)
        self.assertEqual(self.n('sel'), 0)
        self.key(key)
        self.assertEqual(self.marks(), [])
        self.assertEqual(self.live('[stroke="#e03131"], [fill="#e03131"], rect[fill="#fff"]'), [], 'the mark and its handles are gone')
        self.assertFalse(self.n('locked'), 'no marks: the view is free')
    return test


for i, kind in enumerate(KINDS):
    setattr(MarkTest, 'test_move_%s' % kind, move_case(kind))
    key = 'Delete' if i % 2 == 0 else 'Backspace'
    setattr(MarkTest, 'test_delete_%s_with_%s' % (kind, key.lower()), delete_case(kind, key))


def tiny_case(kind):
    def test(self):
        self.tool(kind)
        self.stroke(A, (A[0] + 2, A[1] + 1))
        self.assertEqual((self.marks(), self.n('history')), ([], []))
        self.assertFalse(self.ev('() => viewer.view.locked'), 'the view stays free')
    return test


for kind in DRAWN:
    setattr(MarkTest, 'test_a_2px_%s_drag_draws_nothing' % kind, tiny_case(kind))


def edge_case(side):
    def test(self):
        self.tool('line')
        start = (600, 300)
        y = self.top + 300
        to = {'left': (-50, y), 'right': (self.left + self.W + 120, y), 'top': (self.left + 600, 10), 'bottom': (self.left + 600, 900)}[side]
        self.sdrag(self.s(*start), to)
        want = {'left': [0, 300], 'right': [self.W, 300], 'top': [600, 0], 'bottom': [600, self.H]}[side]
        self.assertEqual(self.marks()[0]['to'], want, 'the end stops at the picture edge')
    return test


for side in ('left', 'right', 'top', 'bottom'):
    setattr(MarkTest, 'test_line_dragged_past_the_%s_edge_ends_on_it' % side, edge_case(side))


def _extra_mark_tests():
    def test_a_4px_drag_draws(self):
        self.tool('line')
        self.stroke(A, (A[0] + 4, A[1]))
        self.assertEqual([(m['from'], m['to']) for m in self.marks()], [(list(A), [A[0] + 4, A[1]])])

    def test_the_smallest_mark_under_a_click_is_picked(self):
        self.tool('box')
        self.stroke((350, 100), (700, 450))
        self.stroke((450, 200), (500, 250))
        self.tool('select')
        self.click((475, 225))
        self.assertEqual(self.n('sel'), 1, 'the small box inside the big one')
        self.click((380, 130))
        self.assertEqual(self.n('sel'), 0)
        self.click((800, 470))
        self.assertIsNone(self.n('sel'), 'empty space drops the pick')

    def test_a_color_button_restyles_only_the_picked_mark(self):
        self.tool('line')
        self.stroke((400, 150), (520, 150))
        self.stroke((400, 250), (520, 250))
        self.tool('select')
        self.click((460, 250))
        self.color(COLORS['green'])
        self.assertEqual([m['color'] for m in self.marks()], [COLORS['red'], COLORS['green']])
        self.width(8)
        self.assertEqual([m['width'] for m in self.marks()], [4, 8])
        self.tool('line')
        self.stroke((400, 350), (520, 350))
        self.assertEqual((self.marks()[2]['color'], self.marks()[2]['width']), (COLORS['green'], 8), 'and stay for the next mark')

    return locals()


for _n, _f in _extra_mark_tests().items():
    setattr(MarkTest, _n, _f)


# ---------------------------------------------------------------------------------------------
class CropTest(Note):
    """The crop: drawing, moving, resizing from each handle, deleting, and what Save makes of it."""

    def crop(self):
        return self.n('crop')

    def shade(self):
        """The dark path round the crop."""
        p = self.live('path[fill-rule="evenodd"]')
        return p[0]['d'] if p else None

    def make(self):
        self.tool('crop')
        self.stroke((CROP['x'], CROP['y']), (CROP['x'] + CROP['w'], CROP['y'] + CROP['h']))
        self.assertEqual(self.crop(), CROP)

    def test_draw_backwards_gives_the_same_crop(self):
        self.tool('crop')
        self.stroke((560, 290), (400, 150))
        self.assertEqual(self.crop(), CROP)
        self.assertEqual(self.shade(), 'M0 0H%dV%dH0ZM400 150v140h160v-140Z' % (self.W, self.H))

    def test_move(self):
        self.make()
        self.stroke((480, 220), (517, 243))
        self.assertEqual(self.crop(), {'x': 437, 'y': 173, 'w': 160, 'h': 140})

    def test_move_stops_at_the_top_left(self):
        self.make()
        a = self.s(480, 220)
        self.sdrag(a, (a[0] - 600, a[1] - 400))
        self.assertEqual(self.crop(), {'x': 0, 'y': 0, 'w': 160, 'h': 140})

    def test_move_stops_at_the_bottom_right(self):
        self.make()
        a = self.s(480, 220)
        self.sdrag(a, (a[0] + 1000, a[1] + 600))
        self.assertEqual(self.crop(), {'x': self.W - 160, 'y': self.H - 140, 'w': 160, 'h': 140})

    def test_an_edge_dragged_past_the_other_flips(self):
        self.make()
        self.stroke((560, 220), (350, 220))
        self.assertEqual(self.crop(), {'x': 350, 'y': 150, 'w': 50, 'h': 140})

    def test_never_smaller_than_8px(self):
        self.make()
        self.stroke((560, 220), (403, 220))
        self.assertEqual(self.crop(), {'x': 400, 'y': 150, 'w': 8, 'h': 140})

    def test_a_2px_drag_makes_no_crop(self):
        self.tool('crop')
        self.stroke(A, (A[0] + 2, A[1] + 1))
        self.assertIsNone(self.crop())
        self.assertIsNone(self.shade())

    def test_delete_removes_the_crop_only_with_crop_on(self):
        self.make()
        self.tool('pen')
        self.key('Delete')
        self.assertEqual(self.crop(), CROP, 'with Pen on, Delete leaves the crop')
        self.tool('crop')
        self.key('Backspace')
        self.assertIsNone(self.crop())

    def test_crop_tool_drops_the_pick(self):
        self.draw('box', (300, 100), (360, 160))
        self.tool('select')
        self.click((330, 130))
        self.assertEqual(self.n('sel'), 0)
        self.tool('crop')
        self.assertIsNone(self.n('sel'))
        self.assertEqual(self.live('rect[fill="#fff"]'), [], 'no handles of the mark while cropping')

    def test_double_click_goes_back_to_the_tool_before(self):
        self.tool('ellipse')
        self.make()
        spot = self.s(700, 420)
        self.fresh_press(spot)
        self.page.mouse.dblclick(*spot)
        self.assertEqual(self.n('tool'), 'ellipse')
        self.assertEqual(self.crop(), CROP)
        self.assertEqual(self.ev('() => document.querySelector("#annotate .tool.on").dataset.tool'), 'ellipse')

    def test_saved_files_follow_the_crop(self):
        self.make()
        self.draw('box', (420, 170), (460, 200))
        f, note, root = self.save()
        self.assertEqual(png_size(f.with_suffix('.png')), (160, 140))
        self.assertEqual((root.get('viewBox'), root.get('width'), root.get('height')), ('400 150 160 140', '160', '140'))
        self.assertEqual(note['crop'], {'x': 400, 'y': 150, 'width': 160, 'height': 140, 'full_width': self.W, 'full_height': self.H})
        self.assertEqual((note['image']['width'], note['image']['height']), (160, 140))
        m, = note['marks']
        self.assertEqual((m['box'], m['px']), ([20, 20, 40, 30], [40, 35]), 'places count from the crop corner')

    def test_saved_picture_is_the_cropped_view(self):
        self.make()
        f, note, root = self.save()
        import base64
        data = base64.b64encode(f.with_suffix('.png').read_bytes()).decode()
        diff = self.ev('''async ([data, c]) => {
          const b = await createImageBitmap(await (await fetch('data:image/png;base64,' + data)).blob());
          const g = (src, x, y) => { const k = document.createElement('canvas'); k.width = c.w; k.height = c.h;
            const t = k.getContext('2d'); t.drawImage(src, x, y, c.w, c.h, 0, 0, c.w, c.h); return t.getImageData(0, 0, c.w, c.h).data; };
          const saved = g(b, 0, 0), view = g(viewer.notes.img, c.x, c.y);
          let worst = 0, plain = 0;
          for (let i = 0; i < saved.length; i += 4) {
            worst = Math.max(worst, Math.abs(saved[i] - view[i]), Math.abs(saved[i + 1] - view[i + 1]), Math.abs(saved[i + 2] - view[i + 2]));
            if (view[i] > 240 && view[i + 1] > 240 && view[i + 2] > 240) plain++;
          }
          return [b.width, b.height, worst, plain / (c.w * c.h)]; }''', [data, CROP])
        self.assertEqual(diff[:2], [160, 140])
        self.assertLessEqual(diff[2], 2, 'each pixel is the view under the crop')
        self.assertLess(diff[3], 0.95, 'the crop has the parts in it, not only white')


def crop_handle_case(h):
    def test(self):
        self.make()
        box = (400, 150, 560, 290)
        spot = handle_spot(box, h)
        dx, dy = push(h)
        self.stroke(spot, (spot[0] + dx, spot[1] + dy))
        x1, y1, x2, y2 = pushed_box(box, h)
        self.assertEqual(self.crop(), {'x': x1, 'y': y1, 'w': x2 - x1, 'h': y2 - y1})
        self.assertEqual(self.shade(), 'M0 0H%dV%dH0ZM%d %dv%dh%dv%dZ' % (self.W, self.H, x1, y1, y2 - y1, x2 - x1, -(y2 - y1)))
    return test


for h in HANDLES:
    setattr(CropTest, 'test_resize_from_%s' % h, crop_handle_case(h))


# ---------------------------------------------------------------------------------------------
class UndoTest(Note):
    """⌘Z across each kind of change. There is no redo."""

    def undo(self, n=1):
        for _ in range(n):
            self.key('ControlOrMeta+z')

    def test_undo_past_the_start_does_nothing_more(self):
        self.tool('line')
        self.stroke((400, 150), (520, 150))
        self.stroke((400, 250), (520, 250))
        self.undo(5)
        self.assertEqual((self.marks(), self.n('history')), ([], []))
        self.assertTrue(self.n('isOpen'))
        self.assertIsNone(self.question())
        self.assertFalse(self.ev('() => viewer.view.locked'))
        self.stroke((400, 150), (520, 150))
        self.assertEqual(len(self.marks()), 1, 'drawing still works')

    def test_undo_a_move(self):
        self.draw('box')
        before = self.marks()
        self.tool('select')
        self.stroke(MID, (500, 260))
        self.assertNotEqual(self.marks(), before)
        self.undo()
        self.assertEqual(self.marks(), before)

    def test_undo_a_resize(self):
        self.draw('ellipse')
        before = self.marks()
        self.tool('select')
        self.click(MID)
        self.stroke(B, (600, 320))
        self.assertEqual(self.marks()[0]['to'], [600, 320])
        self.undo()
        self.assertEqual(self.marks(), before)

    def test_undo_a_color_then_a_width_change(self):
        self.draw('line')
        self.tool('select')
        self.click(MID)
        self.color(COLORS['blue'])
        self.width(8)
        self.assertEqual([self.marks()[0][k] for k in ('color', 'width')], [COLORS['blue'], 8])
        self.undo()
        self.assertEqual([self.marks()[0][k] for k in ('color', 'width')], [COLORS['blue'], 4])
        self.undo()
        self.assertEqual([self.marks()[0][k] for k in ('color', 'width')], [COLORS['red'], 4])

    def test_undo_a_delete_puts_it_back_in_its_place(self):
        self.tool('line')
        for y in (150, 250, 350):
            self.stroke((400, y), (520, y))
        before = self.marks()
        self.tool('select')
        self.click((460, 250))
        self.key('Delete')
        self.assertEqual([m['from'][1] for m in self.marks()], [150, 350])
        self.undo()
        self.assertEqual(self.marks(), before)

    def test_shift_enter_breaks_the_line_inside_the_text_box(self):
        self.write(A, 'first', enter=False)
        self.key('Shift+Enter')
        self.page.keyboard.type('second')
        self.key('Enter')                                    # Enter alone still keeps the text
        m = self.marks()
        self.assertEqual(len(m), 1)
        self.assertEqual(m[0]['text'], 'first\nsecond')
        self.assertEqual(self.page.locator('svg text tspan').count(), 2)

    def test_undo_a_text_edit(self):
        self.write(A, 'first')
        self.click((405, 158))                               # with Text on, a click on a text edits it
        self.page.keyboard.type('second')
        self.key('Enter')
        self.assertEqual(self.marks()[0]['text'], 'second')
        self.undo()
        self.assertEqual(self.marks()[0]['text'], 'first')

    def test_undo_crop_steps(self):
        self.tool('crop')
        self.stroke((400, 150), (560, 290))
        c0 = self.n('crop')
        self.stroke((480, 220), (500, 230))
        c1 = self.n('crop')
        self.key('Delete')
        self.assertIsNone(self.n('crop'))
        self.undo()
        self.assertEqual(self.n('crop'), c1)
        self.undo()
        self.assertEqual(self.n('crop'), c0)
        self.undo()
        self.assertIsNone(self.n('crop'))

    def test_undo_a_mixed_run_step_by_step(self):
        snap = lambda: self.ev('() => JSON.stringify([viewer.notes.marks, viewer.notes.crop])')
        seen = [snap()]
        self.tool('line'); self.stroke((400, 150), (520, 150)); seen.append(snap())
        self.tool('box'); self.stroke((400, 250), (520, 350)); seen.append(snap())
        self.tool('select'); self.stroke((460, 300), (480, 310)); seen.append(snap())
        self.color(COLORS['blue']); seen.append(snap())
        self.click((460, 150)); self.key('Delete'); seen.append(snap())
        self.tool('crop'); self.stroke((300, 100), (700, 450)); seen.append(snap())
        self.assertEqual(len(set(seen)), 7, 'each step changed something')
        for want in reversed(seen[:-1]):
            self.undo()
            self.assertEqual(snap(), want)

    def test_undo_while_typing_undoes_the_typing(self):
        self.draw('line')
        self.write((400, 300), 'abc', enter=False)
        self.undo()
        self.assertEqual(self.page.input_value('.atext'), '', 'the box takes the key for its own words')
        self.key('Enter')
        self.assertEqual([m['type'] for m in self.marks()], ['line'])

    def test_nothing_to_undo_after_a_save(self):
        self.draw('line')
        self.save()
        self.fresh()
        self.undo(2)
        self.assertEqual((self.marks(), self.n('history')), ([], []))

    def test_ctrl_z_is_not_undo_on_a_mac(self):
        self.draw('line')
        self.key('Control+z')                     # a Mac undoes with ⌘Z only; a PC with Ctrl+Z
        self.assertEqual(len(self.marks()), 1)
        self.key('Meta+z')
        self.assertEqual(self.marks(), [])

    def test_a_click_on_a_mark_adds_no_undo_step(self):
        self.draw('box')
        self.tool('select')
        self.click(MID)
        self.color(COLORS['red'])                            # the same color again
        self.assertEqual(len(self.n('history')), 2, 'drawing it, and the color (even the same)')
        self.click((800, 450))
        self.click(MID)
        self.assertEqual(len(self.n('history')), 2, 'picking and dropping it add none')

    def test_cmd_shift_z_does_not_undo(self):
        self.tool('line')
        self.stroke((400, 150), (520, 150))
        self.stroke((400, 250), (520, 250))
        self.undo()
        self.key('ControlOrMeta+Shift+z')
        self.assertGreaterEqual(len(self.marks()), 1, 'redo must never lose another mark')

    def test_a_quick_drag_after_a_drag_is_not_a_double_click(self):
        # The second press lands on the first line, so it moves it (a press on a mark picks it up).
        # Before the fix it counted as a double-click with the first press and moved nothing.
        self.tool('line')
        start = self.s(*A)
        self.fresh_press(start)
        self.drag(start, self.s(520, 150), steps=3)
        self.drag(start, self.s(400, 300), steps=3)
        self.assertEqual([(m['from'], m['to']) for m in self.marks()], [([400, 300], [520, 300])])


# ---------------------------------------------------------------------------------------------
class TextTest(Note):
    """Words on the picture: what is kept, how it's saved, the size handle."""

    def text_box(self):
        """The text's box: x, y, width (measured here), height."""
        m = self.marks()[0]
        w = self.ev('''([t, s]) => { const g = document.createElement('canvas').getContext('2d');
          g.font = `600 ${s}px Helvetica, Arial, sans-serif`; return g.measureText(t).width; }''', [m['text'], m['size']])
        return m['at'][0], m['at'][1], w, m['size'] * 1.15

    def grab_size(self, to_fn):
        self.write(A, 'big')
        self.tool('select')
        self.click((405, 158))
        x, y, w, h = self.text_box()
        hs = self.live('rect[fill="#fff"]')
        self.assertEqual(len(hs), 1, 'a text has one handle')
        self.stroke((x + w, y + h), to_fn(x, y, w, h))
        return self.marks()[0]['size']

    def test_the_box_opens_at_the_click_in_the_color_and_size(self):
        self.color(COLORS['blue'])
        self.write(A, '', enter=False)
        box = self.ev('''() => { const i = document.querySelector('.atext'), r = i.getBoundingClientRect(), s = getComputedStyle(i);
          return [r.left + 1, r.top + 1, s.fontSize, s.color, document.activeElement === i]; }''')
        self.assertNear(box[:2], list(self.s(*A)), 0.5)
        self.assertEqual(box[2:], ['18px', 'rgb(25, 113, 194)', True])

    def test_saved_with_its_place_and_words(self):
        self.write(A, 'hello there')
        m = self.marks()[0]
        self.assertEqual((m['at'], m['size'], m['width'], m['color']), (list(A), 18, 4, COLORS['red']))
        f, note, root = self.save()
        n, = note['marks']
        self.assertEqual((n['type'], n['text'], n['px']), ('text', 'hello there', list(A)))
        t, = list(root)
        self.assertEqual((t.get('x'), t.get('y'), t.get('font-size'), t.get('dominant-baseline'), words_of(t)), ('400', '150', '18', 'hanging', 'hello there'))

    def test_unicode_saved_as_typed(self):
        words = 'Привет 世界 ✓ 🙂'
        self.write(A, words)
        f, note, root = self.save()
        self.assertEqual(note['marks'][0]['text'], words)
        self.assertEqual(words_of(list(root)[0]), words)
        self.assertIn(words, f.read_text(encoding='utf-8'), 'the JSON keeps the letters, not \\u escapes')

    def test_markup_in_the_words_is_escaped_in_the_svg(self):
        words = '<b> & "q"'
        self.write(A, words)
        f, note, root = self.save()
        self.assertIn('&lt;b&gt; &amp; &quot;q&quot;', f.with_suffix('.svg').read_text(encoding='utf-8'))
        self.assertEqual((note['marks'][0]['text'], words_of(list(root)[0])), (words, words))

    def test_very_long_words_saved_whole(self):
        words = 'abcd' * 75
        self.write(A, words, enter=False)
        grown = self.ev('() => document.querySelector(".atext").getBoundingClientRect().width')
        self.assertGreater(grown, 2000, 'the box grows with the words')
        self.key('Enter')
        f, note, root = self.save()
        self.assertEqual(note['marks'][0]['text'], words)
        self.assertEqual(len(words_of(list(root)[0])), 300)

    def test_only_spaces_make_no_text(self):
        self.write(A, '    ')
        self.assertEqual((self.marks(), self.n('history')), ([], []))
        self.assertFalse(self.ev('() => viewer.view.locked'))

    def test_spaces_round_the_words_are_trimmed(self):
        self.write(A, '  hi  ')
        self.assertEqual(self.marks()[0]['text'], 'hi')

    def test_esc_while_editing_keeps_the_old_words(self):
        self.write(A, 'old')
        self.click((405, 158))
        self.assertEqual(self.page.input_value('.atext'), 'old')
        self.page.keyboard.type('new')                       # the old words are selected: typing replaces them
        self.key('Escape')
        self.assertEqual([m['text'] for m in self.marks()], ['old'])
        self.assertEqual(self.page.locator('.atext').count(), 0)
        self.assertTrue(self.n('isOpen'))
        self.assertEqual(len(self.n('history')), 1)

    def test_the_same_words_again_add_no_undo_step(self):
        self.write(A, 'same')
        self.click((405, 158))
        self.key('Enter')
        self.assertEqual(len(self.n('history')), 1)

    def test_emptied_words_remove_the_text_and_undo_brings_it_back(self):
        self.write(A, 'gone')
        self.click((405, 158))
        self.key('Backspace')
        self.key('Enter')
        self.assertEqual(self.marks(), [])
        self.key('ControlOrMeta+z')
        self.assertEqual([m['text'] for m in self.marks()], ['gone'])

    def test_size_handle_scales_the_words(self):
        size = self.grab_size(lambda x, y, w, h: (x + 2 * w, y + 1.5 * h))
        self.assertNear(size, 36, 0.05, 'the larger of the two stretches, 2x, from 18')

    def test_size_handle_stops_at_6(self):
        self.assertEqual(self.grab_size(lambda x, y, w, h: (x + 1, y + 1)), 6)

    def test_size_handle_stops_at_200(self):
        self.assertEqual(self.grab_size(lambda x, y, w, h: (x + 15 * w, y + 15 * h)), 200)

    def test_width_and_color_buttons_restyle_a_picked_text(self):
        self.write(A, 'style')
        self.tool('select')
        self.click((405, 158))
        self.width(8)
        self.color(COLORS['green'])
        m = self.marks()[0]
        self.assertEqual((m['size'], m['width'], m['color']), (24, 4, COLORS['green']), 'the width buttons set a text\'s size')
        t, = self.live('text')
        self.assertEqual((t['font-size'], t['fill']), ('24', COLORS['green']))

    def test_double_click_on_a_text_with_crop_on_does_not_edit(self):
        self.write(A, 'stay')
        self.tool('crop')
        spot = self.s(405, 158)
        self.fresh_press(spot)
        self.page.mouse.dblclick(*spot)
        self.assertEqual(self.page.locator('.atext').count(), 0)
        self.assertEqual(self.n('tool'), 'text', 'it ends the crop instead')


# ---------------------------------------------------------------------------------------------
class ZoomTest(Note):
    """Zooming and moving the picture once it has a mark; the marks stay on it."""

    def setUp(self):
        super().setUp()
        self.tool('line')
        self.stroke(A, B)                                    # a mark: the wheel now zooms the picture

    def screen_of(self, p):
        """Screen spot of picture point p at the zoom now."""
        return self.ev('''([x, y]) => { const n = viewer.notes, r = n.stage.getBoundingClientRect(), s = n.fitScale * n.zoom;
          return [r.left + n.ox + x * s, r.top + n.oy + y * s]; }''', list(p))

    def under(self, spot):
        return self.ev('''([x, y]) => { const e = document.elementFromPoint(x, y); return e && e.tagName === 'path' ? e.getAttribute('stroke') : null; }''', list(spot))

    def test_wheel_zooms_about_the_mouse(self):
        at = self.s(600, 225)
        self.page.mouse.move(*at)
        self.page.mouse.wheel(0, -300)
        self.until('() => viewer.notes.zoom > 1')
        self.assertNear(self.n('zoom'), math.exp(0.45), 1e-9)
        self.assertNear(self.screen_of((600, 225)), list(at), 1e-6, 'the point under the mouse stays put')

    def test_ctrl_wheel_is_a_pinch(self):
        self.page.mouse.move(*self.s(600, 225))
        self.page.keyboard.down('Control')
        try:
            self.page.mouse.wheel(0, -30)
            self.until('() => viewer.notes.zoom > 1')
        finally:
            self.page.keyboard.up('Control')
        self.assertNear(self.n('zoom'), math.exp(0.3), 1e-9)

    def test_zoom_stops_at_10(self):
        self.page.mouse.move(*self.s(600, 225))
        for _ in range(4):
            self.page.mouse.wheel(0, -1000)
        self.until('() => viewer.notes.zoom === 10')

    def test_zooming_out_past_the_whole_picture_fits_it(self):
        self.page.mouse.move(*self.s(600, 225))
        self.page.mouse.wheel(0, -300)
        self.until('() => viewer.notes.zoom > 1')
        self.page.mouse.wheel(0, 600)
        self.until('() => viewer.notes.zoom === 1')
        self.assertEqual([self.n('ox'), self.n('oy')], [0, 0])
        self.assertFalse(self.page.is_visible('.afit'))

    def test_marks_stay_on_the_picture(self):
        self.page.mouse.move(*self.s(600, 225))
        self.page.mouse.wheel(0, -300)
        self.until('() => viewer.notes.zoom > 1')
        self.stroke((600, 225), (640, 255), button='right')
        mid = self.screen_of(MID)
        self.assertEqual(self.under(mid), COLORS['red'], 'the line is drawn where its picture point went')
        self.assertIsNone(self.under((mid[0] - 15, mid[1] + 15)), 'and not beside it')

    def test_right_drag_moves_the_picture(self):
        self.stroke((600, 225), (650, 245), button='right')
        self.assertEqual([self.n('ox'), self.n('oy')], [50, 20])
        self.assertTrue(self.page.is_visible('.afit'))

    def test_middle_drag_moves_the_picture(self):
        self.stroke((600, 225), (570, 265), button='middle')
        self.assertEqual([self.n('ox'), self.n('oy')], [-30, 40])

    def test_fit_button_brings_back_the_whole_picture(self):
        self.page.mouse.move(*self.s(600, 225))
        self.page.mouse.wheel(0, -300)
        self.stroke((600, 225), (650, 245), button='right')
        self.page.click('.afit')
        self.assertEqual([self.n('zoom'), self.n('ox'), self.n('oy')], [1, 0, 0])
        self.assertFalse(self.page.is_visible('.afit'))

    def test_fit_key_fits_the_picture(self):
        self.page.mouse.move(*self.s(600, 225))
        self.page.mouse.wheel(0, -300)
        self.stroke((600, 225), (650, 245), button='right')
        self.key('Meta+Shift+V')
        self.assertEqual([self.n('zoom'), self.n('ox'), self.n('oy')], [1, 0, 0])
        self.assertEqual(len(self.marks()), 1)

    def test_a_mark_drawn_zoomed_keeps_its_picture_width(self):
        self.page.mouse.move(*self.s(600, 225))
        self.page.mouse.wheel(0, -600)
        self.until('() => viewer.notes.zoom > 2')
        z = self.n('zoom')
        a, b = self.screen_of((500, 300)), self.screen_of((560, 340))
        self.tool('box')
        self.sdrag(a, b)
        m = self.marks()[1]
        self.assertEqual(m['width'], 4, 'as wide in the picture as at any zoom')
        self.assertNear(m['from'] + m['to'], [500, 300, 560, 340], 0.5 / z)

    def test_handles_keep_their_size_on_screen(self):
        self.page.mouse.move(*self.s(*MID))
        self.page.mouse.wheel(0, -600)
        self.until('() => viewer.notes.zoom > 2')
        self.tool('select')
        self.sdrag(self.screen_of(MID), self.screen_of(MID), steps=1)
        sizes = self.ev('() => [...viewer.notes.svg.querySelectorAll("rect[fill=\'#fff\']")].map((r) => r.getBoundingClientRect().width)')
        self.assertEqual(len(sizes), 2)
        self.assertNear(sizes, [8, 8], 0.2)


# ---------------------------------------------------------------------------------------------
class LockTest(Note):
    """While the note has marks nothing moves the view; leaving it frees the view. Discard and Esc."""

    def lock(self):
        self.draw('line')
        self.assertTrue(self.ev('() => viewer.view.locked'))
        return self.camera()

    def test_mouse_moves_only_the_picture(self):
        cam = self.lock()
        self.tool('select')
        self.stroke((700, 400), (760, 430))                  # Select on empty space would turn the view
        self.stroke((600, 300), (650, 320), button='right')
        self.stroke((600, 300), (650, 320), button='middle')
        self.assertEqual(self.camera(), cam)
        self.assertEqual([self.n('ox'), self.n('oy')], [100, 40])
        self.assertTrue(self.ev(GLOWS))

    def test_wheel_moves_only_the_picture(self):
        cam = self.lock()
        self.page.mouse.move(*self.s(600, 300))
        self.page.mouse.wheel(0, -300)
        self.until('() => viewer.notes.zoom > 1')
        self.assertEqual(self.camera(), cam)

    def test_fit_before_the_first_mark_fits_the_view_once(self):
        # Unlocked, ⇧⌘V is the view's Fit; the note's own key handler leaves it alone.
        self.ev('() => { const v = viewer.view, f = v.fit.bind(v); window.fits = 0; v.fit = (...a) => { window.fits++; return f(...a); }; }')
        self.key('Meta+Shift+V')
        self.page.wait_for_timeout(300)
        self.assertEqual(self.ev('() => window.fits'), 1)
        self.assertFalse(self.ev('() => viewer.view.locked'))

    def test_keys_leave_the_view(self):
        cam = self.lock()
        for k in ('Meta+0', 'Meta+4', 'Meta+8'):          # ⇧⌘V is the picture's Fit here
            self.key(k)
        self.assertEqual(self.camera(), cam)
        self.assertTrue(self.ev(GLOWS))
        self.assertEqual(self.msg(), LOCKED)

    def test_3d_mouse_moves_leave_the_view(self):
        cam = self.lock()
        free = self.ev('''() => { const nav = viewer.nav, m = nav.getViewMatrix(); m[12] += 20; m[14] -= 10; nav.setViewMatrix(m);
          const e = nav.getViewExtents(); nav.setViewExtents(e.map((x) => x / 2)); T.draw(); return viewer.view.free(true); }''')
        self.assertFalse(free)
        self.assertEqual(self.camera(), cam)

    def test_view_box_buttons_leave_the_view(self):
        cam = self.lock()
        self.page.click('#iso')
        self.page.click('#fit')
        self.page.click('#cube')
        self.page.click('#zup')
        self.page.wait_for_timeout(450)                      # past a turn's time, had one started
        self.assertEqual(self.camera(), cam)
        self.assertFalse(self.page.is_checked('#zup'), 'Keep Z up would turn the view')
        self.assertFalse(self.n('bubble.hidden'), 'and a press there says why')

    def test_discard_with_marks_closes_without_asking(self):
        before = len(self.project.notes())
        self.lock()
        self.page.click('#annotate button.plain:text-is("Discard")')
        self.assertFalse(self.n('isOpen'))
        self.assertIsNone(self.question())
        self.assertEqual(len(self.project.notes()), before, 'nothing saved')

    def test_esc_with_only_a_crop_asks_and_no_keeps_it(self):
        self.tool('crop')
        self.stroke((400, 150), (560, 290))
        self.key('Escape')
        self.assertEqual(self.question(), ASK)
        self.key('Escape')
        self.assertIsNone(self.question(), 'Esc on the question keeps the marks')
        self.assertTrue(self.n('isOpen'))
        self.assertEqual(self.n('crop'), CROP)
        self.key('Escape')
        self.page.click('#ask button:text-is("Keep")')
        self.assertTrue(self.n('isOpen'))
        self.assertEqual(self.n('crop'), CROP)

    def test_esc_while_typing_drops_the_words_then_closes(self):
        self.write(A, 'not kept', enter=False)
        self.key('Escape')
        self.assertTrue(self.n('isOpen'))
        self.assertEqual(self.marks(), [])
        self.key('Escape')
        self.assertFalse(self.n('isOpen'))
        self.assertIsNone(self.question(), 'nothing to lose: no question')

    def test_esc_with_a_pick_only_drops_the_pick(self):
        self.draw('box')
        self.tool('select')
        self.click(MID)
        self.key('Escape')
        self.page.wait_for_timeout(100)
        self.assertEqual((self.n('sel'), self.question(), self.n('isOpen')), (None, None, True))

    def test_discard_while_typing_saves_nothing(self):
        before = len(self.project.notes())
        self.write(A, 'half typed', enter=False)
        self.page.click('#annotate button.plain:text-is("Discard")')
        self.assertFalse(self.n('isOpen'))
        self.assertEqual(len(self.project.notes()), before)

    def test_a_new_note_after_discard_starts_clean(self):
        self.draw('box')
        self.tool('crop')
        self.stroke((300, 100), (700, 450))
        self.page.click('#annotate button.plain:text-is("Discard")')
        self.page.click('#t-comment')
        self.assertEqual([self.marks(), self.n('crop'), self.n('history'), self.n('zoom'), self.n('sel')], [[], None, [], 1, None])
        self.assertEqual(self.live('*'), [])
        self.assertTrue(self.done().is_enabled())


def leave_case(how):
    def test(self):
        self.lock()
        if how == 'discard':
            self.page.click('#annotate button.plain:text-is("Discard")')
        elif how == 'save':
            self.save()
        else:
            self.key('Escape')
            self.assertEqual(self.question(), ASK)
            self.page.click('#ask button:text-is("Discard")')
            self.until('() => !viewer.notes.isOpen')
        self.assertFalse(self.n('isOpen'))
        self.assertEqual(self.ev('() => [viewer.view.locked, document.getElementById("cubebox").classList.contains("locked")]'), [False, False])
        half = self.camera()['half']
        self.page.mouse.move(640, 400)
        self.page.mouse.wheel(0, -300)
        self.until('(h) => viewer.view.half < h', half)
    return test


for how in ('discard', 'save', 'esc'):
    setattr(LockTest, 'test_the_view_moves_again_after_%s' % how, leave_case(how))


# ---------------------------------------------------------------------------------------------
class SaveTest(Note):
    """Saving: failures and a retry, two notes in a row, and what the JSON says."""

    def setUp(self):
        super().setUp()
        self.draw('line')

    def test_500_without_words_says_the_status(self):
        self.page.route('**/notes', lambda r: r.fulfill(status=500, content_type='text/html', body='<h1>oops</h1>'))
        self.assertEqual(self.fail_save(), 'Not saved: error 500')

    def test_503_without_an_error_field_says_the_status(self):
        self.page.route('**/notes', lambda r: r.fulfill(status=503, content_type='application/json', body='{"why": "busy"}'))
        self.assertEqual(self.fail_save(), 'Not saved: error 503')

    def test_network_down_keeps_the_picture(self):
        self.page.route('**/notes', lambda r: r.abort())
        self.assertEqual(self.fail_save(), 'Not saved: Failed to fetch')
        self.assertTrue(self.n('isOpen'))
        self.assertTrue(self.done().is_enabled())
        self.assertEqual(len(self.marks()), 1)
        self.assertTrue(self.ev('() => viewer.view.locked'), 'still locked under the marks')

    def test_slow_server_holds_the_picture_until_it_answers(self):
        held = []
        self.page.route('**/notes', lambda r: held.append(r))
        before = set(self.project.notes())
        self.done().click()
        self.wait_for(lambda: held)
        self.assertEqual((self.msg(), self.done().is_enabled()), ('Saving…', False))
        self.tool('box')
        self.stroke((600, 300), (700, 400))
        self.assertEqual(len(self.marks()), 1, 'no marks while saving: the note is what Save saw')
        held[0].continue_()
        self.until('() => !viewer.notes.isOpen')
        new = sorted(set(self.project.notes()) - before)
        self.assertEqual(len(new), 1)
        self.assertEqual([m['type'] for m in json.loads(new[0].read_text())['marks']], ['line'])

    def test_retry_after_a_failure_saves_once(self):
        self.page.route('**/notes', lambda r: r.fulfill(status=500, content_type='application/json', body='{"error": "disk full"}'))
        self.assertEqual(self.fail_save(), 'Not saved: disk full')
        self.page.unroute('**/notes')
        f, note, root = self.save()
        self.assertEqual([m['type'] for m in note['marks']], ['line'])
        self.assertRegex(self.page.inner_text('#toast'), r'^Note saved for your agent\.')

    def test_server_refuses_a_note_without_its_png(self):
        def strip(r):
            body = json.loads(r.request.post_data)
            del body['png']
            r.continue_(post_data=json.dumps(body))
        self.page.route('**/notes', strip)
        self.assertEqual(self.fail_save(), 'Not saved: the picture was missing. Try again.')

    def test_server_refuses_a_note_without_its_svg(self):
        def strip(r):
            body = json.loads(r.request.post_data)
            body['svg'] = ''
            r.continue_(post_data=json.dumps(body))
        self.page.route('**/notes', strip)
        before = len(self.project.notes())
        self.assertEqual(self.fail_save(), 'Not saved: the marks were missing. Try again.')
        self.assertEqual(len(self.project.notes()), before)

    def test_two_notes_in_a_row_get_their_own_files(self):
        f1, n1, _ = self.save()
        self.fresh()
        self.draw('box')
        f2, n2, _ = self.save()
        self.assertNotEqual(f1, f2)
        for f, n, kind in ((f1, n1, 'line'), (f2, n2, 'box')):
            self.assertRegex(f.stem, r'^\d{4}-\d{2}-\d{2}_\d{6}(_\d+)?$')
            self.assertEqual((n['picture'], n['marks_svg']), (f.stem + '.png', f.stem + '.svg'))
            self.assertTrue(f.with_suffix('.png').exists() and f.with_suffix('.svg').exists())
            self.assertEqual([m['type'] for m in n['marks']], [kind])

    def test_the_note_has_its_time(self):
        t0 = datetime.now(timezone.utc)
        f, note, _ = self.save()
        self.assertRegex(note['time'], r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$')
        t = datetime.strptime(note['time'], '%Y-%m-%dT%H:%M:%S.%fZ').replace(tzinfo=timezone.utc)
        self.assertLess(abs((t - t0).total_seconds()), 30)

    def test_picture_size_scale_and_project(self):
        half = self.camera()['half']
        f, note, _ = self.save()
        self.assertEqual(png_size(f.with_suffix('.png')), (self.W, self.H))
        self.assertEqual((note['image']['width'], note['image']['height'], note['crop']), (self.W, self.H, None))
        self.assertNear(note['camera']['view_height_mm'], 2 * half, 0.006)
        self.assertNear(note['image']['mm_per_px'], 2 * half / self.H, 1e-5, 'one picture px in mm')
        self.assertEqual(set(note['geometry']), {'stl/plate.stl', 'stl/post.stl', 'stl/arm/bar.stl', 'stl/arm/hook.stl'})
        self.assertEqual((note['title'], note['params']), ('Sample: a plate with a post and an arm', {'post_height': 44, 'arm_length': 50}))

    def test_parts_changed_after_the_first_mark_go_in_as_they_are(self):
        self.row(BAR).locator('.eye').click()
        self.row(BAR).locator('.eye').click()                # hidden
        self.row(HOOK).locator('.eye').click()               # see-through
        f, note, _ = self.save()
        self.assertEqual(note['parts'], {'shown': [PLATE, POST], 'see_through': ['Arm / Hook'], 'hidden': ['Arm / Bar']})

    def test_a_hidden_part_is_not_what_a_mark_points_at(self):
        tip = self.ev('() => T.screen([-14.3, -5.66, 30])')
        self.assertEqual(self.ev('([x, y]) => T.hitAt(x, y).path', tip), POST)
        self.row(POST).locator('.eye').click()
        self.row(POST).locator('.eye').click()               # hidden
        self.tool('arrow')
        self.sdrag((tip[0] - 120, tip[1] - 80), tuple(tip))
        f, note, _ = self.save()
        on = note['marks'][1]['on']
        self.assertTrue(on is None or on['part'] != POST, on)


class MarkPartsTest(Note):
    """Each mark names the parts it meets (`parts` in the note), checked against the view's own
    raycast at the same spots: an arrow's two ends, the parts under a line or a pen stroke, and the
    parts inside a box or an ellipse and the ones its outline crosses. The view is zoomed out so the
    whole model fits with room round it."""
    auto = False

    def setUp(self):
        super().setUp()
        self.ev('() => { viewer.view.half *= 2.5; viewer.view.dirty = true; T.draw(); }')
        self.fresh()

    def pic(self, screen):
        """The picture point under a screen spot."""
        return ((screen[0] - self.left) * self.k, (screen[1] - self.top) * self.k)

    def at(self, world):
        """The picture point of a world point."""
        return self.pic(self.ev('(p) => T.screen(p)', list(world)))

    def hits(self, pts):
        """The part the view's raycast finds at each picture point, or None."""
        return self.ev('(ps) => ps.map(([x, y]) => { const h = T.hitAt(x, y); return h && h.path; })',
                       [list(self.s(*p)) for p in pts])

    def hit(self, p):
        return self.hits([p])[0]

    def model_box(self, pad):
        """The picture box round every shown part, pad px wider on each side."""
        pts = self.ev('''() => { const b = viewer.view.visibleBox(), out = [];
          for (const x of [b.min.x, b.max.x]) for (const y of [b.min.y, b.max.y]) for (const z of [b.min.z, b.max.z]) out.push(T.screen([x, y, z]));
          return out; }''')
        x0, y0, x1, y1 = self.bbox([self.pic(q) for q in pts])
        return (x0 - pad, y0 - pad), (x1 + pad, y1 + pad)

    def seen(self, step=5):
        """Every part the raycast finds on a grid over the whole picture."""
        pts = [(x, y) for y in range(step // 2, int(self.H), step) for x in range(step // 2, int(self.W), step)]
        return {h for h in self.hits(pts) if h}

    def along(self, a, b, step=1.0):
        """The parts the raycast finds every step px along the line from a to b."""
        n = max(1, int(math.dist(a, b) / step))
        return {h for h in self.hits([(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n + 1)]) if h}

    def only(self, kind, a, b=None):
        self.draw(kind, a, b)
        f, note, _ = self.save()
        self.assertEqual(len(note['marks']), 1)
        return note['marks'][0]

    # ----- the map of parts -----
    def test_the_part_map_agrees_with_the_raycast(self):
        names = self.ev('() => viewer.view.partMap(viewer.notes.W, viewer.notes.H).leaves.map((l) => l.path)')
        self.assertEqual(set(names), {PLATE, POST, ARM_BAR, ARM_HOOK})
        spots = [(x, y) for y in range(10, int(self.H), 9) for x in range(10, int(self.W), 11)]
        got = self.ev('''(ps) => { const n = viewer.notes, m = viewer.view.partMap(n.W, n.H);
          return ps.map(([x, y]) => { const i = m.id[Math.floor(y) * m.w + Math.floor(x)]; return i < 0 ? null : m.leaves[i].path; }); }''', spots)
        want = self.hits([(x + 0.5, y + 0.5) for x, y in spots])
        wrong = [(s, g, w) for s, g, w in zip(spots, got, want) if g != w]
        self.assertGreater(sum(w is not None for w in want), 100, 'enough of the grid lands on parts')
        self.assertEqual(len({w for w in want if w}), 4, 'and on each part')
        self.assertLessEqual(len(wrong), len(spots) * 0.01, wrong[:10])

    def test_the_part_map_leaves_the_renderer_as_it_was(self):
        state = '''() => { const r = viewer.view.renderer, c = [...viewer.parts.leaves.values()].find((l) => l.obj).obj.children[0].material.color.clone();
          return [r.getRenderTarget(), r.getClearColor(c).getHex(), r.getClearAlpha()]; }'''
        before = self.ev(state)
        self.ev('() => { viewer.view.partMap(100, 60); }')
        self.assertEqual(self.ev(state), before)

    # ----- each kind of mark -----
    def test_an_arrow_names_the_part_at_each_end(self):
        plate, post = self.at([30, 15, 6]), self.at([-14.3, -5.66, 30])
        self.assertEqual(self.hits([plate, post]), [PLATE, POST])
        mark = self.only('arrow', plate, post)
        self.assertEqual(mark['parts'], {'from': PLATE, 'to': POST})
        self.assertNear(mark['from'], plate, 1.5, 'the pixel ends keep their names')

    def test_an_arrow_from_empty_space(self):
        (x0, y0), _ = self.model_box(40)
        self.assertIsNone(self.hit((x0, y0)))
        mark = self.only('arrow', (x0, y0), self.at([-14.3, -5.66, 30]))
        self.assertEqual(mark['parts'], {'from': None, 'to': POST})

    def test_an_arrow_that_stops_just_short_of_a_part_points_at_it(self):
        # Out from the plate's middle past its corner, to the first spot off it, and 1 px more.
        mid, corner = self.at([0, 0, 3]), self.at([40, -25, 0])
        n = math.dist(mid, corner)
        d = ((corner[0] - mid[0]) / n, (corner[1] - mid[1]) / n)
        p = corner
        while self.hit(p):
            p = (p[0] + d[0], p[1] + d[1])
        p = (p[0] + d[0], p[1] + d[1])
        far = (p[0] + 40 * d[0], p[1] + 40 * d[1])
        self.assertEqual(self.along(p, far), set())
        self.tool('arrow')
        self.stroke(far, p)
        self.stroke((far[0], far[1] + 30), far)
        f, note, _ = self.save()
        short, off = note['marks']
        self.assertEqual(short['parts']['to'], PLATE)
        self.assertIsNone(off['parts']['to'])

    def test_a_line_names_every_part_it_crosses(self):
        a, b = self.at([-60, -5.66, 30]), self.at([60, -5.66, 3])
        want = self.along(a, b)
        self.assertGreaterEqual(len(want), 2, 'the line crosses more than one part')
        mark = self.only('line', a, b)
        self.assertEqual(set(mark['parts']), {'touching'})
        self.assertEqual(set(mark['parts']['touching']), want)

    def test_a_pen_stroke_on_one_part(self):
        a, b = self.at([20, 10, 6]), self.at([35, 18, 6])
        self.assertEqual(self.along(a, b), {PLATE})
        self.assertEqual(self.only('pen', a, b)['parts'], {'touching': [PLATE]})

    def test_a_pen_stroke_with_turns(self):
        pts = [self.at(p) for p in ([30, 15, 6], [-14.3, -5.66, 30], [-30, 15, 6])]
        self.tool('pen')
        self.fresh_press(self.s(*pts[0]))
        self.page.mouse.move(*self.s(*pts[0]))
        self.page.mouse.down()
        for q in pts[1:]:
            self.page.mouse.move(*self.s(*q), steps=12)
        self.page.mouse.up()
        f, note, _ = self.save()
        want = self.along(pts[0], pts[1]) | self.along(pts[1], pts[2])
        self.assertIn(POST, want)
        self.assertEqual(set(note['marks'][0]['parts']['touching']), want)

    def test_a_box_round_everything_has_it_all_inside(self):
        a, b = self.model_box(20)
        mark = self.only('box', a, b)
        self.assertEqual(mark['parts']['touching'], [])
        self.assertEqual(set(mark['parts']['inside']), self.seen())
        self.assertEqual(mark['parts']['inside'][0], PLATE, 'the part it covers most comes first')

    def test_an_ellipse_round_everything_has_it_all_inside(self):
        (x0, y0), (x1, y1) = self.model_box(20)
        cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
        mark = self.only('ellipse', (cx - rx * 1.5, cy - ry * 1.5), (cx + rx * 1.5, cy + ry * 1.5))
        self.assertEqual((mark['parts']['touching'], set(mark['parts']['inside'])), ([], self.seen()))

    def test_a_pen_loop_drawn_round_everything_has_it_all_inside(self):
        # Drawn by hand round the model, its ends left a little apart.
        (x0, y0), (x1, y1) = self.model_box(30)
        cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) * 0.75, (y1 - y0) * 0.75
        pts = [(cx + rx * math.cos(a / 60 * math.tau), cy + ry * math.sin(a / 60 * math.tau)) for a in range(58)]
        self.tool('pen')
        self.fresh_press(self.s(*pts[0]))
        self.page.mouse.move(*self.s(*pts[0]))
        self.page.mouse.down()
        for q in pts[1:]:
            self.page.mouse.move(*self.s(*q), steps=3)
        self.page.mouse.up()
        f, note, _ = self.save()
        self.assertEqual(note['marks'][0]['parts'], {'touching': [], 'inside': self.sorted_by_size(self.seen())})

    def test_a_box_on_one_face_touches_that_part_only(self):
        c = self.at([25, 12, 6])
        a, b = (c[0] - 10, c[1] - 8), (c[0] + 10, c[1] + 8)
        rim = self.along(a, (b[0], a[1])) | self.along(a, (a[0], b[1])) | self.along(b, (b[0], a[1])) | self.along(b, (a[0], b[1]))
        self.assertEqual(rim, {PLATE})
        self.assertEqual(self.only('box', a, b)['parts'], {'touching': [PLATE], 'inside': []})

    def test_a_box_round_the_post_top_crosses_the_post(self):
        # The post goes on down past the box, so the box's outline crosses it: touching, not inside.
        top = [self.at([-14.3 + 8 * math.cos(t / 8 * math.tau), -5.66 + 8 * math.sin(t / 8 * math.tau), 44]) for t in range(8)]
        x0, y0, x1, y1 = self.bbox(top)
        mark = self.only('box', (x0 - 6, y0 - 6), (x1 + 6, y1 + 6))
        self.assertIn(POST, mark['parts']['touching'])
        self.assertNotIn(POST, mark['parts']['inside'])

    def test_a_box_drawn_tight_still_has_the_parts_inside(self):
        # Its stroke lies over the model's outer edge: the parts are still inside.
        everything = self.seen()
        (x0, y0), (x1, y1) = self.model_box(-1)
        self.assertEqual(self.only('box', (x0, y0), (x1, y1))['parts'], {'touching': [], 'inside': self.sorted_by_size(everything)})

    def sorted_by_size(self, names):
        """names, the part with the most pixels in the picture first."""
        counts = self.ev('''() => { const n = viewer.notes, m = viewer.view.partMap(n.W, n.H), c = {};
          for (const i of m.id) if (i >= 0) c[m.leaves[i].path] = (c[m.leaves[i].path] ?? 0) + 1; return c; }''')
        return sorted(names, key=lambda p: -counts[p])

    def synthetic(self, mark, w, h, stripe):
        """markParts on a w × h map of upright stripes, stripe px wide, each a part of its own."""
        return self.ev('''async ([mark, w, h, stripe]) => {
          const { markParts } = await import(new URL('annotate.js', location.href));
          const id = new Int32Array(w * h), n = Math.ceil(w / stripe);
          for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) id[y * w + x] = Math.floor(x / stripe);
          return markParts(mark, { w, h, id, names: Array.from({ length: n }, (_, i) => 'c' + i) }); }''', [mark, w, h, stripe])

    def test_a_long_thin_ellipse_meets_the_parts_at_its_tips(self):
        # 1400 × 6 px across 100 px stripes, its ends on the borders of c0 | c1 and c14 | c15: only
        # the round tips of its 4 px stroke reach 2 px into c0 and c15.
        got = self.synthetic({'type': 'ellipse', 'from': [100, 297], 'to': [1500, 303], 'width': 4}, 1600, 600, 100)
        self.assertEqual(sorted(got['touching'], key=lambda c: int(c[1:])), ['c%d' % i for i in range(16)])
        self.assertEqual(got['inside'], [])

    def test_a_flat_box_or_ellipse_meets_what_its_line_crosses(self):
        for kind in ('box', 'ellipse'):
            got = self.synthetic({'type': kind, 'from': [150, 300], 'to': [450, 300], 'width': 4}, 600, 600, 100)
            self.assertEqual(sorted(got['touching']), ['c1', 'c2', 'c3', 'c4'], kind)
            self.assertEqual(got['inside'], [], kind)

    def blocks(self, mark, w, h, rects):
        """markParts on a w × h map of empty space with parts r0, r1, … as the boxes rects (x0, y0, x1, y1)."""
        return self.ev('''async ([mark, w, h, rects]) => {
          const { markParts } = await import(new URL('annotate.js', location.href));
          const id = new Int32Array(w * h).fill(-1);
          rects.forEach(([x0, y0, x1, y1], i) => { for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) id[y * w + x] = i; });
          return markParts(mark, { w, h, id, names: rects.map((_, i) => 'r' + i) }); }''', [mark, w, h, rects])

    # r0 in the middle, r1 across the loop's right side, r2 far off.
    RECTS = [(250, 250, 350, 350), (420, 280, 520, 320), (20, 20, 60, 60)]

    def test_a_pen_loop_has_what_it_goes_round_inside(self):
        got = self.blocks(pen(arc(300, 300, 150, 0, 350)), 600, 600, self.RECTS)
        self.assertEqual(got, {'touching': ['r1'], 'inside': ['r0']})

    def test_a_pen_arc_open_wide_is_a_stroke(self):
        # A three-quarter circle: its ends 212 px apart, it goes round nothing.
        got = self.blocks(pen(arc(300, 300, 150, 0, 270)), 600, 600, self.RECTS)
        self.assertEqual(got, {'touching': ['r1']})

    def test_a_pen_stroke_back_and_forth_is_a_stroke(self):
        # It ends where it started but goes round nothing.
        there = [(150 + 10 * i, 300 + (i % 2) * 3) for i in range(30)]
        got = self.blocks(pen(there + there[::-1]), 600, 600, self.RECTS)
        self.assertEqual(set(got), {'touching'})
        self.assertIn('r0', got['touching'])

    def test_a_dot_a_tick_or_a_flat_stroke_is_no_loop(self):
        flat = [(150 + 10 * i, 300) for i in range(30)]
        tick = [(300 + i, 300 + i) for i in range(7)] + [(306 + i, 306 - 2 * i) for i in range(8)]
        for name, pts in [('flat', flat + flat[::-1]), ('dot', [(300, 300)] * 10), ('tick', tick)]:
            loop = self.ev("""async (pts) => { const { closedLoop } = await import(new URL('annotate.js', location.href));
                return closedLoop({ type: 'pen', points: pts, width: 3, k: 1 }); }""", pts)
            self.assertFalse(loop, name)

    def test_a_part_map_that_fails_still_saves_the_note(self):
        self.ev("() => { viewer.notes.partMap = () => { throw new Error('no map'); }; }")
        mark = self.only('line', self.at([20, 10, 6]), self.at([35, 18, 6]))
        self.assertNotIn('parts', mark)
        self.assertEqual(mark['on']['part'], PLATE)

    def test_a_box_on_empty_space(self):
        (x0, y0), _ = self.model_box(80)
        self.assertEqual(self.only('box', (x0, y0), (x0 + 30, y0 + 20))['parts'], {'touching': [], 'inside': []})

    def test_text_has_no_parts(self):
        self.assertNotIn('parts', self.only('text', self.at([30, 15, 6])))

    # ----- what counts -----
    def test_hidden_and_see_through_parts_are_left_out(self):
        self.row(POST).locator('.eye').click()
        self.row(POST).locator('.eye').click()               # hidden
        self.row(HOOK).locator('.eye').click()               # see-through
        a, b = self.model_box(20)
        mark = self.only('box', a, b)
        self.assertEqual(mark['parts']['touching'], [])
        self.assertEqual(set(mark['parts']['inside']), {PLATE, ARM_BAR})

    def test_one_map_for_all_marks_at_the_pictures_size(self):
        self.ev('''() => { const n = viewer.notes, f = n.partMap; window.maps = [];
          n.partMap = (w, h) => { window.maps.push([w, h]); return f(w, h); }; }''')
        self.draw('line', self.at([20, 10, 6]), self.at([35, 18, 6]))
        self.draw('box', self.at([20, 10, 6]), self.at([35, 18, 6]))
        self.save()
        self.assertEqual(self.ev('() => window.maps'), [[self.W, self.H]])

    def test_no_map_for_words_alone(self):
        self.ev('''() => { const n = viewer.notes, f = n.partMap; window.maps = [];
          n.partMap = (w, h) => { window.maps.push([w, h]); return f(w, h); }; }''')
        self.only('text', self.at([30, 15, 6]))
        self.assertEqual(self.ev('() => window.maps'), [])


def look_case(v, words):
    def test(self):
        self.reset(look=v)
        self.fresh()
        self.draw('line')
        cam = self.camera()
        f, note, _ = self.save()
        c = note['camera']
        self.assertEqual(c['looking'], words)
        self.assertNear(c['up'], cam_up(v), 0.0006)
        self.assertNear(c['target'], cam['target'], 0.006)
        self.assertNear(c['view_height_mm'], 2 * cam['half'], 0.006)
    return test


for name, v, words in (('front', (0, -1, 0), 'from front'), ('back', (0, 1, 0), 'from back'),
                       ('left', (-1, 0, 0), 'from left'), ('right', (1, 0, 0), 'from right'),
                       ('above', (0, 0, 1), 'from above'), ('below', (0, 0, -1), 'from below'),
                       ('back_left_below', (-1, 1, -1), 'from back-left, below')):
    setattr(SaveTest, 'test_camera_looking_from_%s' % name, look_case(v, words))


# ---------------------------------------------------------------------------------------------
RED = '#e03131'


def text_mark(x, y, words='too thin', size=20, k=1):
    return {'type': 'text', 'at': [x, y], 'text': words, 'size': size * k, 'width': 4 * k, 'k': k, 'color': RED}


def shape(kind, a, b, width=4, k=1):
    return {'type': kind, 'from': list(a), 'to': list(b), 'width': width * k, 'k': k, 'color': RED}


def pen(points, width=4, k=1):
    return {'type': 'pen', 'points': [list(p) for p in points], 'width': width * k, 'k': k, 'color': RED}


def arc(cx, cy, r, start, end, step=6):
    """Points round a circle from angle start to end, in degrees, every step degrees."""
    return [(cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a))) for a in range(start, end + 1, step)]


class MarkLinksTest(Note):
    """Each mark names the other marks it meets (`marks` in the note): an arrow the marks at its two
    ends, a line or a pen stroke the marks it crosses, a box or an ellipse the marks inside it and the
    words and shapes its outline crosses. First markLinks on marks made up here, then marks drawn and
    saved."""

    def links(self, marks):
        return self.ev("""async (marks) => {
          const { markLinks } = await import(new URL('annotate.js', location.href));
          return markLinks(marks); }""", marks)

    def box_of(self, m):
        """A mark's box in picture px: x, y, w, h."""
        b = self.ev("""async (m) => { const { bbox } = await import(new URL('annotate.js', location.href)); return bbox(m); }""", m)
        return b['x'], b['y'], b['w'], b['h']

    # ----- an arrow's ends -----
    def test_an_arrow_from_words_to_a_box(self):
        words, box = text_mark(100, 100), shape('box', (300, 80), (400, 180))
        arrow = shape('arrow', (110, 110), (300, 130))
        self.assertEqual(self.links([words, box, arrow]), [None, None, {'from': 0, 'to': 1}])

    def test_an_arrow_from_a_box_to_just_under_the_words(self):
        # People stop an arrow a little short of the words: 6 px under them still counts.
        words, box = text_mark(100, 100), shape('box', (300, 80), (400, 180))
        x, y, w, h = self.box_of(words)
        arrow = shape('arrow', (350, 180), (x + w / 2, y + h + 6))
        self.assertEqual(self.links([words, box, arrow])[2], {'from': 1, 'to': 0})

    def test_an_arrow_that_ends_nowhere_names_nothing(self):
        words = text_mark(100, 100)
        self.assertEqual(self.links([words, shape('arrow', (300, 300), (500, 400))]), [None, None])

    def test_an_arrow_out_of_a_box_names_the_box(self):
        box = shape('box', (300, 80), (400, 180))
        self.assertEqual(self.links([box, shape('arrow', (350, 130), (600, 300))])[1], {'from': 0, 'to': None})

    def test_an_arrow_from_words_inside_a_box_names_the_words(self):
        box, words = shape('box', (80, 80), (400, 200)), text_mark(120, 120)
        x, y, w, h = self.box_of(words)
        got = self.links([box, words, shape('arrow', (x + 5, y + h / 2), (600, 300))])
        self.assertEqual(got[2], {'from': 1, 'to': None})
        self.assertEqual(got[0], {'inside': [1], 'touching': []})

    def test_the_nearest_mark_wins(self):
        # Both outlines are in reach of the tip: it is on the big box's ink and 3 px off the small
        # one's, so the big box wins though it is bigger.
        big, small = shape('box', (280, 97), (420, 220)), shape('box', (300, 101), (400, 200))
        got = self.links([small, big, shape('arrow', (350, 30), (350, 96))])
        self.assertEqual(got[2], {'from': None, 'to': 1})

    def test_on_a_tie_the_smaller_mark_wins(self):
        big, small = shape('box', (280, 98), (420, 220)), shape('box', (300, 102), (400, 200))
        for marks in ([big, small], [small, big]):
            got = self.links(marks + [shape('arrow', (350, 30), (350, 100))])
            self.assertEqual(got[2], {'from': None, 'to': marks.index(small)})

    def test_many_big_ellipses_link_quickly(self):
        # Six nested ellipses near the picture's size and a long scribble: a Save stays quick.
        marks = [shape('ellipse', (40 + 20 * n, 30 + 15 * n), (1560 - 20 * n, 1000 - 15 * n)) for n in range(6)]
        marks.append(pen([(800 + 600 * math.cos(i / 50), 500 + 400 * math.sin(i / 37)) for i in range(3000)]))
        took = self.page.evaluate('''async (marks) => {
            const { markLinks } = await import('./annotate.js');
            const t = performance.now(); markLinks(marks); return performance.now() - t; }''', marks)
        self.assertLess(took, 500, '%d ms' % took)

    def test_a_tip_just_off_a_line_names_the_line(self):
        line = shape('line', (100, 300), (500, 300))
        self.assertEqual(self.links([line, shape('arrow', (300, 100), (300, 295))])[1], {'from': None, 'to': 0})

    def test_a_tip_well_off_a_line_names_nothing(self):
        line = shape('line', (100, 300), (500, 300))
        self.assertIsNone(self.links([line, shape('arrow', (300, 100), (300, 285))])[1])

    def test_room_grows_with_the_zoom(self):
        # Drawn zoomed out (k 3), a 12 px stroke: 10 px from the box is on it. At k 1 it isn't.
        box = shape('box', (300, 100), (400, 200))
        self.assertEqual(self.links([box, shape('arrow', (350, 20), (350, 90), k=3)])[1], {'from': None, 'to': 0})
        self.assertIsNone(self.links([box, shape('arrow', (350, 20), (350, 90))])[1])

    # ----- lines and pen strokes -----
    def test_a_line_names_what_it_crosses_in_order(self):
        ell, box, far = shape('ellipse', (100, 250), (200, 350)), shape('box', (300, 250), (400, 350)), shape('box', (600, 600), (700, 700))
        got = self.links([box, far, ell, shape('line', (50, 300), (500, 300))])
        self.assertEqual(got[3], {'touching': [0, 2]})

    def test_a_pen_underline_names_the_words(self):
        words = text_mark(100, 100)
        x, y, w, h = self.box_of(words)
        got = self.links([words, pen([(x, y + h + 5), (x + w / 2, y + h + 6), (x + w, y + h + 4)])])
        self.assertEqual(got, [None, {'touching': [0]}])

    # ----- boxes and ellipses -----
    def test_a_box_round_words_has_them_inside(self):
        words = text_mark(100, 100)
        x, y, w, h = self.box_of(words)
        got = self.links([words, shape('box', (x - 10, y - 10), (x + w + 10, y + h + 10))])
        self.assertEqual(got, [None, {'inside': [0], 'touching': []}])

    def test_a_snug_ellipse_round_words_has_them_inside(self):
        # The ellipse through the corners of the words' box would be much bigger; one drawn round
        # them by hand cuts the corners.
        words = text_mark(100, 100)
        x, y, w, h = self.box_of(words)
        got = self.links([words, shape('ellipse', (x - 4, y - 3), (x + w + 4, y + h + 3))])
        self.assertEqual(got[1], {'inside': [0], 'touching': []})

    def test_a_pen_loop_round_words_has_them_inside(self):
        # Drawn by hand: a little wobbly, its ends 15 px apart.
        words = text_mark(100, 100)
        x, y, w, h = self.box_of(words)
        cx, cy = x + w / 2, y + h / 2
        loop = [(cx + (w / 2 + 20) * math.cos(t) + 3 * math.sin(5 * t), cy + (h / 2 + 15) * math.sin(t))
                for t in (i / 40 * math.tau for i in range(38))]
        self.assertEqual(self.links([words, pen(loop)]), [None, {'inside': [0], 'touching': []}])

    def test_an_arrow_into_a_pen_loop_names_the_loop(self):
        got = self.links([pen(arc(300, 300, 80, 0, 350)), shape('arrow', (600, 600), (300, 300))])
        self.assertEqual(got[1], {'from': None, 'to': 0})

    def test_a_pen_arc_open_wide_round_words_names_nothing(self):
        words = text_mark(100, 100)
        x, y, w, h = self.box_of(words)
        got = self.links([words, pen(arc(x + w / 2, y + h / 2, w / 2 + 40, 0, 200))])
        self.assertEqual(got, [None, None])

    def test_a_box_half_over_words_touches_them(self):
        words = text_mark(100, 100)
        x, y, w, h = self.box_of(words)
        got = self.links([words, shape('box', (x + w / 2, y - 10), (x + w + 60, y + h + 10))])
        self.assertEqual(got[1], {'inside': [], 'touching': [0]})

    def test_boxes_nest(self):
        small, big = shape('box', (150, 150), (200, 200)), shape('ellipse', (50, 50), (300, 300))
        self.assertEqual(self.links([small, big]), [None, {'inside': [0], 'touching': []}])

    def test_two_boxes_that_overlap_touch_each_other(self):
        a, b = shape('box', (100, 100), (200, 200)), shape('box', (150, 150), (250, 250))
        self.assertEqual(self.links([a, b]), [{'inside': [], 'touching': [1]}, {'inside': [], 'touching': [0]}])

    def test_a_stroke_across_a_box_is_named_once(self):
        # The line names the box; the box doesn't name the line back.
        box = shape('box', (100, 100), (200, 200))
        self.assertEqual(self.links([box, shape('line', (50, 150), (250, 150))]), [None, {'touching': [0]}])

    def test_strokes_wholly_inside_a_box_are_inside(self):
        box = shape('box', (100, 100), (300, 300))
        got = self.links([box, shape('arrow', (150, 150), (250, 250)), pen([(120, 280), (150, 260), (180, 280)])])
        self.assertEqual(got[0], {'inside': [1, 2], 'touching': []})

    def test_marks_far_apart_name_nothing(self):
        marks = [text_mark(50, 50), shape('box', (300, 300), (400, 400)), shape('line', (600, 50), (700, 60)),
                 pen([(50, 500), (80, 520), (110, 500)]), shape('arrow', (600, 500), (700, 600))]
        self.assertEqual(self.links(marks), [None] * 5)

    # ----- drawn and saved -----
    def part_spot(self):
        """A picture point with a part under it, near the middle."""
        for dx, dy in ((0, 0), (20, 0), (-20, 0), (0, 20), (0, -20), (40, 40), (-40, -40)):
            x, y = self.W / 2 + dx, self.H / 2 + dy
            if self.ev('([x, y]) => !!T.hitAt(x, y)', list(self.s(x, y))):
                return x, y
        self.fail('no part near the middle of the picture')

    def text_box(self, i):
        return self.box_of(self.marks()[i])

    def test_drawn_words_an_arrow_and_a_box_name_each_other(self):
        px, py = self.part_spot()
        self.write((px - 240, py - 160), 'too thin')
        x, y, w, h = self.text_box(0)
        # The arrow starts a little under the words (a press on them would move them) and ends on the part.
        self.tool('arrow')
        self.stroke((x + w / 2, y + h + 8 * self.k), (px, py))
        self.tool('box')
        self.stroke((px - 50, py - 50), (px + 50, py + 50))
        f, note, _ = self.save()
        self.assertEqual([m['type'] for m in note['marks']], ['text', 'arrow', 'box'])
        words, arrow, box = note['marks']
        self.assertEqual(arrow['marks'], {'from': {'index': 0, 'type': 'text', 'text': 'too thin'}, 'to': {'index': 2, 'type': 'box'}})
        self.assertIsNone(arrow['parts']['from'])
        self.assertTrue(arrow['parts']['to'], 'the arrow names the part at its tip')
        self.assertNotIn('marks', words)
        self.assertNotIn('marks', box, 'a stroke across a box is named by the stroke only')

    def test_a_mark_the_crop_leaves_out_is_named_by_none(self):
        self.write((CROP['x'] + CROP['w'] + 150, CROP['y'] + CROP['h'] + 80), 'gone')
        self.write((CROP['x'] + 10, CROP['y'] + 10), 'kept')
        x, y, w, h = self.text_box(1)
        self.tool('arrow')
        self.stroke((x + w / 2, y + h + 8 * self.k), (CROP['x'] + 140, CROP['y'] + 120))
        self.tool('crop')
        self.stroke((CROP['x'], CROP['y']), (CROP['x'] + CROP['w'], CROP['y'] + CROP['h']))
        f, note, _ = self.save()
        self.assertEqual([m.get('text', m['type']) for m in note['marks']], ['kept', 'arrow'])
        self.assertEqual(note['marks'][1]['marks'], {'from': {'index': 0, 'type': 'text', 'text': 'kept'}, 'to': None})

    def test_a_mark_that_meets_nothing_has_no_marks_key(self):
        self.draw('box')
        f, note, _ = self.save()
        self.assertNotIn('marks', note['marks'][0])


# ---------------------------------------------------------------------------------------------
class WindowTest(Note):
    """Other window sizes: the picture is the view's size, at most 1600 px on its long side."""
    auto = False

    def sized(self, vp):
        self.reset(viewport=vp)
        self.fresh()
        return self.ev('() => [viewer.view.width, viewer.view.height]')

    def check_window(self, vp):
        vw, vh = self.sized(vp)
        self.assertEqual((self.W, self.H, self.k), (vw, vh, 1), 'one picture px per screen px')
        a, b = (vw // 2 - 60, vh // 2), (vw // 2 + 20, vh // 2 + 30)
        self.tool('line')
        self.stroke(a, b)
        self.assertEqual((self.marks()[0]['from'], self.marks()[0]['to']), (list(a), list(b)))
        self.assertTrue(self.ev('() => document.querySelector("#annotate .abar").scrollWidth <= innerWidth'))
        f, note, _ = self.save()
        self.assertEqual(png_size(f.with_suffix('.png')), (vw, vh))

    def test_narrow_window(self):
        self.check_window({'width': 800, 'height': 700})

    def test_tall_window(self):
        self.check_window({'width': 600, 'height': 1000})

    def test_wide_window_caps_the_picture_at_1600(self):
        vw, vh = self.sized({'width': 2000, 'height': 900})
        H = math.floor(vh * 0.8 + 0.5)
        self.assertEqual((self.W, self.H), (1600, H))
        k0 = 1 / min(vw / 1600, vh / H)
        self.assertNear(self.n('k0'), k0, 1e-9)
        a, b = self.s(800, 300), self.s(900, 380)
        self.tool('box')
        self.sdrag(a, b)
        m = self.marks()[0]
        self.assertNear(m['width'], 4 * k0, 1e-9, 'as thick in the picture as it looks on screen')
        self.assertNear(m['from'] + m['to'], [800, 300, 900, 380], 1e-6)
        self.write((800, 200), 'wide')
        self.assertNear(self.marks()[1]['size'], 18 * k0, 1e-9)
        f, note, _ = self.save()
        self.assertEqual(png_size(f.with_suffix('.png')), (1600, H))

    def test_a_crop_keeps_its_place_when_the_window_changes(self):
        self.sized(WIDE)
        self.tool('crop')
        self.stroke((400, 150), (560, 290))
        W0, H0 = self.W, self.H
        self.page.set_viewport_size({'width': 1000, 'height': 800})
        self.until('() => viewer.notes.W === 1000')
        W1, H1 = self.n('W'), self.n('H')
        js_round = lambda v: math.floor(v + 0.5)
        sx, sy = W1 / W0, H1 / H0
        self.assertEqual(self.n('crop'), {'x': js_round(400 * sx), 'y': js_round(150 * sy), 'w': js_round(160 * sx), 'h': js_round(140 * sy)})


if __name__ == '__main__':
    unittest.main()
