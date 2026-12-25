"""More browser tests for the notes: the picture with marks (annotate.js) and saving it (serve.py).

Run from this folder (needs uv):

    uv run -q --no-project --with playwright==1.61.0 python -m unittest test_notes

Each class has one project, one server and one page. Before each test the page closes the note
the last test left, turns the view to the same look and opens a fresh note, so tests never wait for
the page to load again. In a 1280 x 800 window the picture is as wide as the view: one picture px
per screen px, so most expected values are exact. Points in the tests are picture px unless a name
says screen.

Most presses clear annotate.js's lastPress first: two presses on one spot within 400 ms count as a
double-click, and tests run faster than any hand.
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
EDGE = (400, 200)                       # on the standard box and ellipse's stroke: inside, a press catches neither.
                                        # It is also their `w` handle: once a mark is picked, a drag from here resizes it.
spot_on = lambda kind: EDGE if kind in ('box', 'ellipse') else MID
CROP = {'x': 400, 'y': 150, 'w': 160, 'h': 140}
GLOWS = '() => document.querySelector("#annotate .exit").classList.contains("glow")'
COPIED = 'Copied the picture with its marks.'
# The picture on the clipboard: its size, a hash of its pixels and the colour at each of the given
# picture points; null when the clipboard holds no picture.
CLIP_PNG = '''async (pts) => {
  const item = (await navigator.clipboard.read()).find((i) => i.types.includes('image/png'));
  if (!item) return null;
  const bmp = await createImageBitmap(await item.getType('image/png'));
  const c = document.createElement('canvas');
  c.width = bmp.width; c.height = bmp.height;
  const g = c.getContext('2d');
  g.drawImage(bmp, 0, 0);
  const d = g.getImageData(0, 0, c.width, c.height).data;
  let hash = 0;
  for (let i = 0; i < d.length; i++) hash = (hash * 31 + d[i]) >>> 0;
  return { w: c.width, h: c.height, hash, at: pts.map(([x, y]) => [...g.getImageData(x, y, 1, 1).data.slice(0, 3)]) };
}'''
PC_PAGE = '''Object.defineProperty(Navigator.prototype, "platform", { get: () => "Win32" });
  Object.defineProperty(Navigator.prototype, "userAgentData", { get: () => undefined });'''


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

    def undo(self, n=1):
        for _ in range(n):
            self.key('ControlOrMeta+z')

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

    def text_handle(self, h):
        """The middle of a picked text's handle: 'se' at its corner (its size), 'e' on its side (its width)."""
        hs = sorted(self.live('rect[fill="#fff"]'), key=lambda r: float(r['y']))
        self.assertEqual(len(hs), 2, 'a text has two handles')
        r = hs[1 if h == 'se' else 0]
        return float(r['x']) + float(r['width']) / 2, float(r['y']) + float(r['height']) / 2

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
        self.click(spot_on(kind))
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
        grab = (405, 158) if kind == 'text' else spot_on(kind)   # a mark not picked yet moves in one press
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
        self.click((405, 158) if kind == 'text' else spot_on(kind))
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

    def test_inside_a_big_box_or_ellipse_is_room_to_write_and_draw(self):
        # Only near its stroke does a box or an ellipse catch a press, whatever the tool.
        for kind, (x, y), text, inner in (('box', (300, 100), (420, 260), (560, 220)),
                                           ('ellipse', (320, 70), (420, 330), (560, 160))):
            words = (text[0] + 5, text[1] + 8)
            big = len(self.marks())
            self.draw(kind, (x, y), (1000 - x, 550 - y))
            self.write(text, 'inside ' + kind)
            self.assertEqual([m['type'] for m in self.marks()[big:]], [kind, 'text'], 'Text writes inside it')
            self.tool('box')
            self.stroke(inner, (inner[0] + 40, inner[1] + 40))
            self.assertEqual(self.marks()[-1]['from'], list(inner), 'Box draws inside it')
            self.tool('select')
            self.click((520, 380))
            self.assertIsNone(self.n('sel'), 'Select inside it picks nothing')
            self.click((x, 275))
            self.assertEqual(self.n('sel'), big, 'its stroke picks it')
            self.click(words)
            self.assertEqual(self.n('sel'), big + 1, 'a text inside it is picked by its words')

    def test_the_cursor_says_move_only_on_a_box_or_ellipses_line(self):
        for kind in ('box', 'ellipse'):
            self.draw(kind)
            for tool, inside in (('select', 'default'), ('text', 'text'), ('pen', 'crosshair')):   # Select: marks hold the view
                self.tool(tool)
                for picked in (False, True):
                    if picked:
                        self.ev('() => viewer.notes.select(viewer.notes.marks.length - 1)')
                    self.page.mouse.move(*self.s(*MID))
                    self.assertEqual(self.ev('() => viewer.notes.stage.style.cursor'), inside, (kind, tool, picked))
                    self.page.mouse.move(*self.s(400, 190))
                    self.assertEqual(self.ev('() => viewer.notes.stage.style.cursor'), 'move', (kind, tool, picked))
                self.ev('() => viewer.notes.select(null)')
            self.key('ControlOrMeta+z')

    def test_a_flat_ellipse_is_picked_near_its_line_and_nowhere_else(self):
        self.draw('ellipse', (300, 300), (700, 320))           # 400 × 20: a point 1 px off the curve, far from its ends
        self.tool('select')
        x = 600
        y = 310 + 10 * math.sqrt(1 - ((x - 500) / 200) ** 2)
        self.click((x, round(y) + 2))
        self.assertEqual(self.n('sel'), 0, 'its line picks it, even where it is flat')
        self.click((800, 470))
        self.assertIsNone(self.n('sel'))
        self.key('ControlOrMeta+z')
        self.draw('ellipse', (300, 400), (700, 400))           # no height at all
        self.assertEqual(self.marks()[-1]['from'][1], self.marks()[-1]['to'][1])
        self.tool('select')
        self.click((500, 200))
        self.assertIsNone(self.n('sel'), 'far above it nothing is picked')
        self.click((500, 400))
        self.assertEqual(self.n('sel'), 0, 'its line picks it')

    def test_a_drag_inside_a_picked_box_or_ellipse_leaves_it(self):
        for kind in ('box', 'ellipse'):
            self.draw(kind)
            shape = self.marks()[-1]
            self.tool('select')
            self.click(EDGE)
            self.stroke(MID, (MID[0] + 30, MID[1] + 20))
            self.assertEqual(self.marks()[-1], shape, 'Select: it stays put')
            self.assertIsNone(self.n('sel'), 'and the press inside dropped the pick')
            self.assertTrue(self.ev(GLOWS), 'the drag would turn the view: Save and Discard say why not')
            self.tool('pen')
            self.ev('() => viewer.notes.select(viewer.notes.marks.length - 1)')
            self.stroke(MID, (MID[0] + 30, MID[1] + 20))
            self.assertEqual([m['type'] for m in self.marks()[-2:]], [kind, 'pen'], 'Pen draws inside it')
            self.assertEqual(self.marks()[-2], shape)
            self.tool('text')
            self.ev('() => viewer.notes.select(viewer.notes.marks.length - 2)')
            self.click((MID[0] - 30, MID[1] + 20))
            self.assertEqual(self.page.locator('.atext').count(), 1, 'Text opens a new text inside it')
            self.assertEqual(self.marks()[-2], shape)
            self.key('Escape')
            for _ in range(2):
                self.key('ControlOrMeta+z')
            self.assertEqual(self.marks(), [])

    def test_a_mark_moved_off_the_picture_keeps_its_shape(self):
        # Moved past the right edge, a mark hangs off it as it is: nothing pulls it back or narrows it.
        W = self.n('W')
        self.draw('box', (W - 200, 300), (W - 100, 360))
        self.tool('select')
        self.stroke((W - 200, 330), (W - 10, 330))
        m = self.marks()[0]
        self.assertEqual((m['from'], m['to']), ([W - 10, 300], [W + 90, 360]))
        self.write((W - 300, 150), 'a few words to wrap')
        self.tool('select')
        self.ev('() => viewer.notes.select(1)')
        t = self.marks()[1]
        self.stroke((t['at'][0] + 5, 158), (W - 5, 158))
        n = self.marks()[1]
        self.assertGreater(n['at'][0] + n['wrap'], W, 'it reaches past the edge')
        self.assertEqual((n['wrap'], n.get('fixed'), n['text']), (t['wrap'], t.get('fixed'), t['text']), 'its width as it was')

    def test_the_smallest_mark_under_a_click_is_picked(self):
        self.tool('box')
        self.stroke((350, 100), (700, 450))
        self.stroke((400, 250), (350, 200))             # its left side on the big one's: drawn from inside
        self.tool('select')
        self.click((350, 225))
        self.assertEqual(self.n('sel'), 1, 'on both lines: the small box, not the big one')
        self.click((350, 300))
        self.assertEqual(self.n('sel'), 0)
        self.click((500, 300))
        self.assertIsNone(self.n('sel'), 'inside the big box is empty space')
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
        self.click((300, 130))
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

    def test_a_second_finger_leaves_the_first_ones_stroke_alone(self):
        self.tool('line')
        self.ev('''() => { const s = viewer.notes.stage, r = viewer.notes.svg.getBoundingClientRect(); s.setPointerCapture = () => {}; viewer.notes.lastPress = null;
            const send = (kind, id, x, y) => viewer.notes.svg.dispatchEvent(new PointerEvent(kind, { bubbles: true, cancelable: true, pointerId: id, pointerType: 'touch',
              isPrimary: id === 5, button: kind === 'pointermove' ? -1 : 0, buttons: 1, clientX: r.left + x, clientY: r.top + y }));
            send('pointerdown', 5, 400, 150); send('pointermove', 5, 450, 150);
            send('pointerdown', 6, 700, 500); send('pointermove', 6, 720, 520); send('pointerup', 6, 720, 520);
            send('pointermove', 5, 520, 160); send('pointerup', 5, 520, 160); delete s.setPointerCapture; }''')
        self.assertEqual([(m['from'], m['to']) for m in self.marks()], [([400, 150], [520, 160])])

    def test_a_cancelled_press_leaves_nothing(self):
        self.tool('line')
        self.fresh_press(self.s(*A))
        self.page.mouse.move(*self.s(*A))
        self.page.mouse.down()
        self.page.mouse.move(*self.s(*B), steps=3)
        self.ev('() => viewer.notes.stage.dispatchEvent(new PointerEvent("pointercancel", { pointerId: viewer.notes.pointer, bubbles: true }))')
        self.page.mouse.up()
        self.assertEqual((self.marks(), self.n('history')), ([], []))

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
        self.stroke(EDGE, (440, 260))
        self.assertNotEqual(self.marks(), before)
        self.undo()
        self.assertEqual(self.marks(), before)

    def test_undo_a_resize(self):
        self.draw('ellipse')
        before = self.marks()
        self.tool('select')
        self.click(EDGE)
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
        self.key('ControlOrMeta+a')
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
        self.tool('select'); self.stroke((400, 300), (420, 310)); seen.append(snap())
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

    def test_undo_in_the_first_box_on_a_page_undoes_the_typing(self):
        shared = self.page
        page = Base.open(self)
        try:
            self.reset()
            self.fresh()
            self.assertFalse(self.ev('() => [...document.documentElement.children].some((e) => e.style.left === "-100000px")'),
                             'no text measured yet on this page')
            self.write((400, 300), 'abc', enter=False)
            self.undo()
            self.assertEqual(self.page.input_value('.atext'), '', 'the whole typing step, not one letter')
        finally:
            page.close()
            self.page = shared

    def test_nothing_to_undo_after_a_save(self):
        self.draw('line')
        self.save()
        self.fresh()
        self.undo(2)
        self.assertEqual((self.marks(), self.n('history')), ([], []))

    def test_ctrl_z_is_not_undo_on_a_mac(self):
        if not self.ev("async () => (await import(new URL('keys.js', location.href))).MAC"):
            self.skipTest('only on a Mac')
        self.draw('line')
        self.key('Control+z')                     # a Mac undoes with ⌘Z only; a PC with Ctrl+Z
        self.assertEqual(len(self.marks()), 1)
        self.key('Meta+z')
        self.assertEqual(self.marks(), [])

    def test_a_click_on_a_mark_adds_no_undo_step(self):
        self.draw('box')
        self.tool('select')
        self.click(EDGE)
        self.color(COLORS['red'])                            # the same color again
        self.assertEqual(len(self.n('history')), 1, 'drawing it; the color it has already changes nothing')
        self.click((800, 450))
        self.click(EDGE)
        self.assertEqual(len(self.n('history')), 1, 'picking and dropping it add none')
        self.color(COLORS['blue'])
        self.assertEqual(len(self.n('history')), 2, 'another color is a step')

    def test_cmd_shift_z_does_not_undo(self):
        self.tool('line')
        self.stroke((400, 150), (520, 150))
        self.stroke((400, 250), (520, 250))
        self.undo()
        self.key('ControlOrMeta+Shift+z')
        self.assertEqual([m['from'] for m in self.marks()], [[400, 150]], 'redo must never lose another mark')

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
        self.assertEqual(len(hs), 2, 'a text has two handles: its size and its width')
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
        self.assertEqual((t.get('x'), t.get('font-size'), words_of(t)), ('400', '18', 'hello there'))
        # y is the line its letters stand on, in the first line of 1.15 × 18 px: no other setting moves it.
        self.assertTrue(150 + 14 < float(t.get('y')) < 150 + 18, t.get('y'))
        self.assertIsNone(t.get('dominant-baseline'))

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
        box = self.box()
        self.assertLessEqual(box['right'], box['edge'] + 1, 'a word wider than the picture breaks at its edge')
        self.key('Enter')
        lines = self.lines()
        self.assertGreater(len(lines), 1)
        self.assertTyped(box, lines)
        self.assertTrue(all(w <= self.marks()[0]['wrap'] for _, w in lines))
        f, note, root = self.save()
        self.assertEqual(note['marks'][0]['text'], words, 'the note keeps the words as typed')
        self.assertEqual(words_of(list(root)[0]).replace('\n', ''), words)

    # ----- long words break their lines -----
    def box(self):
        """The box being typed in: its right side, the picture's right side on screen, its width, its
        rows, whether all of it shows, how far the picture slid sideways to follow the caret, the lines
        the browser itself breaks it into, and whether any line runs on past the box's side."""
        return self.ev('''() => { const i = document.querySelector('.atext'), r = i.getBoundingClientRect(), n = viewer.notes;
          const rows = i.rows, lh = parseFloat(getComputedStyle(i).fontSize) * 1.15;
          i.rows = 1; const shown = Math.round(i.scrollHeight / lh); i.rows = rows;
          // where the browser breaks the box's lines: a copy of it, as a div, at its own size and width
          const cs = getComputedStyle(i), d = document.createElement('div');
          for (const k of ['font', 'lineHeight', 'whiteSpace', 'overflowWrap', 'wordBreak', 'letterSpacing', 'tabSize'])
            d.style[k] = cs[k];
          Object.assign(d.style, { position: 'fixed', left: '0', top: '0', visibility: 'hidden', padding: '0', border: '0',
            boxSizing: 'content-box', width: `${i.clientWidth}px` });
          document.body.append(d);
          const typed = [];
          for (const para of i.value.split('\\n')) {
            d.textContent = para;
            const t = d.firstChild, g = document.createRange();
            let start = 0, top = null;
            for (let j = 0; j < para.length; j++) {
              g.setStart(t, j); g.setEnd(t, j + 1);
              const b = g.getClientRects()[0];
              if (!b) continue;
              if (top == null) top = b.top;
              else if (b.top > top + lh / 2) { typed.push(para.slice(start, j).replace(/[ \\t]+$/, '')); start = j; top = b.top; }
            }
            typed.push(para.slice(start));
          }
          d.remove();
          return { right: r.right, edge: n.svg.getBoundingClientRect().right, width: r.width, rows,
            whole: i.scrollHeight <= i.clientHeight, slid: n.stage.scrollLeft, shown, typed,
            sideways: i.scrollWidth > i.clientWidth || i.scrollLeft > 0 }; }''')

    def text_width(self, words, size=18):
        """Measured as annotate.js measures: at 100 px, scaled."""
        return self.ev('''([w, s]) => { const g = document.createElement('canvas').getContext('2d');
          g.font = '600 100px Helvetica, Arial, sans-serif'; return g.measureText(w).width * s / 100; }''', [words, size])

    def assertTyped(self, box, lines):
        """The browser broke the box where the picture breaks the kept text, and nothing ran on sideways."""
        self.assertEqual(box['shown'], len(lines), 'the box and the kept text break into as many lines')
        blank = lambda ts: [t if t.strip() else '' for t in ts]         # an empty line is kept as a no-break space
        self.assertEqual(blank([t.replace('\t', ' ') for t in box['typed']]), blank([t for t, _ in lines]), 'at the same places')
        self.assertEqual(box['rows'], len(lines))
        self.assertFalse(box['sideways'], 'no line runs on past the box\'s side')

    def lines(self, i=0):
        """The lines of the i-th text on the picture, and each one's width in picture px."""
        return self.ev('''(i) => { const g = document.createElement('canvas').getContext('2d'), t = viewer.notes.svg.querySelectorAll('text')[i];
          g.font = '600 100px Helvetica, Arial, sans-serif'; const k = t.getAttribute('font-size') / 100;
          return [...t.querySelectorAll('tspan')].map((s) => [s.textContent, g.measureText(s.textContent).width * k]); }''', i)

    LONG = ' '.join(['word%d' % i for i in range(60)])

    def test_long_words_break_at_the_pictures_edge(self):
        self.write(A, self.LONG, enter=False)
        box = self.box()
        self.assertNear(box['right'], box['edge'], 2, 'the box reaches the picture\'s edge, and no further')
        self.assertEqual(box['slid'], 0, 'the picture never slides sideways')
        self.assertTrue(box['whole'], 'every line shows')
        self.key('Enter')
        m = self.marks()[0]
        self.assertNear(m['wrap'], self.W - A[0], 0.01)
        lines = self.lines()
        self.assertTyped(box, lines)
        self.assertEqual(' '.join(t for t, _ in lines), self.LONG, 'lines break between words')
        self.assertTrue(all(w <= m['wrap'] for _, w in lines))
        for (t, _), (u, _) in zip(lines, lines[1:]):
            self.assertGreater(self.text_width(t + ' ' + u.split(' ')[0]), m['wrap'], 'a line takes as many words as fit')
        f, note, root = self.save()
        self.assertEqual(note['marks'][0]['text'], self.LONG, 'the note has the words, not the breaks')
        self.assertEqual(words_of(list(root)[0]).split('\n'), [t for t, _ in lines], 'the saved picture breaks them the same')

    def least(self):
        return self.text_width('n' * 15)

    def box_left(self):
        return self.ev('() => document.querySelector(".atext").getBoundingClientRect().left')

    def test_near_the_edge_the_box_starts_at_the_click_and_moves_left_as_the_words_come(self):
        p = (self.W - 60, 300)
        self.write(p, 'ab', enter=False)
        self.assertNear(self.box_left(), self.s(*p)[0], 1, 'a short word: the box is where the click was')
        self.page.keyboard.type('cdefgh')
        box = self.box()
        self.assertGreater(self.text_width('abcdefgh'), 60, 'more than the room at the click')
        self.assertNear(box['right'], box['edge'], 2, 'it moved left to end at the edge')
        self.assertLess(self.box_left(), self.s(*p)[0] - 5)
        self.assertEqual(box['rows'], 1, 'and its line is whole')
        self.page.keyboard.press('Backspace')
        self.page.keyboard.press('Backspace')
        self.assertNear(self.box()['right'], box['edge'], 2, 'fewer letters: still at the edge')
        for _ in range(6):
            self.page.keyboard.press('Backspace')
        self.assertNear(self.box_left(), self.s(*p)[0], 1, 'all gone: back at the click')
        self.page.keyboard.type(self.LONG)
        box = self.box()
        least = self.least()
        self.assertNear(box['width'], least / self.k + 2, 1, 'fifteen letters wide')
        self.assertNear(box['right'], box['edge'], 2, 'and moved left so it ends at the edge')
        self.assertEqual(box['slid'], 0)
        self.key('Enter')
        m = self.marks()[0]
        self.assertNear(m['wrap'], least, 0.01)
        self.assertNear(m['at'][0], self.W - least, 0.01, 'the text is kept where the box was')
        lines = self.lines()
        self.assertNear(m['at'][1] + len(lines) * 18 * 1.15, self.H, 1, 'and moved up as its lines came, so the last one is on the picture')
        self.assertTyped(box, lines)
        self.assertTrue(all(w <= least for _, w in lines))
        self.click((self.W - least + 5, 305))
        self.assertNear(self.box()['right'], box['edge'], 2, 'opened again, it stays put')
        self.key('Escape')
        self.assertEqual(self.marks()[0]['at'], m['at'])

    def test_a_word_longer_than_fifteen_letters_widens_the_box(self):
        word = 'Pneumonoultramicroscopicsilicovolcanoconiosis'
        self.write((self.W - 60, 300), 'a ' + word + ' b', enter=False)
        box = self.box()
        self.assertNear(box['right'], box['edge'], 2)
        self.assertIn(word, box['typed'], 'the long word is never split')
        self.key('Enter')
        m = self.marks()[0]
        self.assertGreater(m['wrap'], self.least())
        self.assertNear(m['wrap'], self.text_width(word), 2, 'as wide as the longest word')
        self.assertNear(m['at'][0] + m['wrap'], self.W, 0.01)
        self.assertTyped(box, self.lines())

    def test_a_word_wider_than_the_picture_breaks_at_its_edge(self):
        self.write(A, 'x' * 200, enter=False)
        box = self.box()
        self.assertNear(box['right'], box['edge'], 2, 'never past the edge')
        self.key('Enter')
        m = self.marks()[0]
        self.assertEqual(m['at'][0], 0, 'moved left as far as the picture goes')
        self.assertNear(m['wrap'], self.W, 0.01)
        self.assertGreater(len(self.lines()), 1, 'and the word breaks')
        self.assertTyped(box, self.lines())

    def test_in_a_crop_a_word_wider_than_it_breaks_at_its_edges(self):
        self.tool('crop')
        self.stroke((300, 100), (800, 500))
        self.write((700, 200), 'x' * 200)
        m = self.marks()[0]
        self.assertNear(m['at'][0], 300, 0.01, 'moved left as far as the crop goes')
        self.assertNear(m['wrap'], 500, 0.01)
        lines = [t for t, _ in self.lines()]
        self.assertGreater(len(lines), 1, 'and the word breaks')
        self.assertEqual(''.join(lines), 'x' * 200)

    def test_with_room_enough_the_box_stays_at_the_click(self):
        self.write((self.W - self.least() - 20, 300), self.LONG)
        m = self.marks()[0]
        self.assertEqual(m['at'][0], self.W - self.least() - 20)
        self.write((400, 300), 'two words')
        self.assertEqual(self.marks()[1]['at'], [400, 300], 'nor up while its lines have room under them')

    def set_width(self, p, to):
        """Picks the text at p and drags its side handle to x = to."""
        self.tool('select')
        self.click(p)
        hx, hy = self.text_handle('e')
        self.stroke((hx, hy), (to, hy))

    def test_the_side_handle_sets_a_texts_width_and_its_height_follows(self):
        self.write(A, self.LONG)
        before = len(self.lines())
        undo = len(self.n('history'))
        self.set_width((405, 158), A[0] + 100)
        m = self.marks()[0]
        self.assertLess(100, self.least(), 'narrower than the box would ever be on its own')
        self.assertNear(m['wrap'], 100, 0.01)
        self.assertTrue(m['fixed'])
        self.assertEqual((m['at'], m['size'], m['text']), ([400, 150], 18, self.LONG), 'only its width changed')
        lines = self.lines()
        self.assertGreater(len(lines), before, 'more lines')
        self.assertTrue(all(w <= 100 for _, w in lines), 'none wider than the width')
        self.assertNear(self.text_handle('se')[1] - A[1], len(lines) * 18 * 1.15, 1, 'as tall as its lines: %s' % lines)
        self.assertNear(self.text_handle('e')[0], A[0] + 100, 0.01, 'its side is at the width set, past its words')
        self.assertEqual(len(self.n('history')), undo + 1, 'one undo step')
        self.key('ControlOrMeta+z')
        self.assertNear(self.marks()[0]['wrap'], self.W - A[0], 0.01)
        self.assertNotIn('fixed', self.marks()[0])
        self.set_width((405, 158), A[0] + 100)
        self.tool('text')
        self.click((405, 158))
        self.key('End')
        self.page.keyboard.type(' and more words')
        box = self.box()
        self.assertNear(self.box_left(), self.s(*A)[0], 1, 'typed in, it stays where it is')
        self.assertNear(box['width'], 100 / self.k + 2, 1, 'and as wide as set')
        self.key('Enter')
        m = self.marks()[0]
        self.assertEqual((m['at'], m['wrap'], m['fixed']), ([400, 0], 100, True), 'the width is kept for good; taller than the picture, it starts at the top')
        lines = self.lines()
        self.assertTyped(box, lines)
        self.assertTrue(all(w <= 100 for _, w in lines))
        self.ev('(m) => { viewer.notes.recall(m); viewer.notes.draw(); }', self.ev('() => viewer.notes.memory()'))
        self.assertTrue(self.marks()[0]['fixed'], 'remembered')
        f, note, root = self.save()
        self.assertEqual(words_of(list(root)[0]).split('\n'), [t for t, _ in lines], 'the saved picture breaks it the same')

    def test_the_side_handle_stops_at_the_edge_and_at_a_letter(self):
        self.write(A, 'note')
        self.set_width((405, 158), A[0] - 300)
        m = self.marks()[0]
        self.assertNear(m['wrap'], self.text_width('W'), 0.5, 'dragged past its own left side: a letter wide')
        self.assertEqual(m['at'], [400, 150], 'it never flips over')
        lines = self.lines()
        self.assertGreaterEqual(len(lines), 3, 'a letter or two a line')
        self.assertTrue(all(w <= m['wrap'] + 0.01 for _, w in lines))
        hx, hy = self.text_handle('e')
        self.stroke((hx, hy), (self.W + 200, hy))
        self.assertNear(self.marks()[0]['wrap'], self.W - A[0], 0.01, 'no wider than the room to the edge')

    def test_a_bigger_size_keeps_a_set_width_inside_the_picture(self):
        p = (self.W - 200, 300)
        self.write(p, 'one two three four')
        self.set_width((p[0] + 5, p[1] + 8), self.W - 100)
        hx, hy = self.text_handle('se')                # the corner handle: letters three times as big
        self.stroke((hx, hy), (hx, hy + 150))
        m = self.marks()[0]
        self.assertGreater(m['size'], 36)
        self.assertNear(m['wrap'], 200, 0.01, 'no wider than the room to the edge')
        q = (self.W - 120, 100)                          # the size buttons too
        self.write(q, 'one two three four')
        self.set_width((q[0] + 5, q[1] + 8), self.W - 10)
        self.width(8)
        m = self.marks()[1]
        self.assertNear(m['wrap'], self.W - m['at'][0], 0.01, 'no wider than the room to the edge')
        self.assertTrue(all(m['at'][0] + w <= self.W + 0.5 for _, w in self.lines(1)), 'every line inside the picture')

    def test_in_a_crop_the_side_handle_stops_at_the_crops_edge(self):
        self.tool('crop')
        self.stroke((300, 100), (800, 500))
        self.write((350, 200), 'one two three four')
        self.set_width((355, 208), 1200)
        self.assertNear(self.marks()[0]['wrap'], 450, 0.01, "no wider than the room to the crop's edge")

    def test_near_the_edge_a_set_width_never_moves(self):
        p = (self.W - 60, 300)
        self.write(p, 'ab')
        self.set_width((p[0] + 5, p[1] + 8), self.W - 20)
        self.tool('text')
        self.click((p[0] + 5, p[1] + 8))
        self.key('End')
        self.page.keyboard.type('cdefghijkl')
        self.assertNear(self.box_left(), self.s(*p)[0], 1, 'it stays at its place as the words come')
        self.key('Enter')
        m = self.marks()[0]
        self.assertEqual((m['at'], m['wrap']), ([self.W - 60, 300], 40))
        self.assertGreater(len(self.lines()), 1)

    def test_the_corner_handle_keeps_a_set_width_with_the_letters(self):
        self.write(A, self.LONG)
        self.set_width((405, 158), A[0] + 200)
        before = [t for t, _ in self.lines()]
        hx, hy = self.text_handle('se')
        self.stroke((hx, hy), (A[0] + 1.5 * (hx - A[0]), A[1] + 1.5 * (hy - A[1])))
        m = self.marks()[0]
        self.assertNear(m['size'], 27, 0.5)
        self.assertNear(m['wrap'], 300, 0.5, 'its width grows with its letters')
        self.assertTrue(m['fixed'])
        self.assertEqual([t for t, _ in self.lines()], before)

    def test_over_the_side_handle_the_cursor_says_width(self):
        self.write(A, 'note')
        self.tool('select')
        self.click((405, 158))
        for h, c in [('e', 'ew-resize'), ('se', 'nwse-resize')]:
            self.page.mouse.move(*self.s(*self.text_handle(h)))
            self.assertEqual(self.ev('() => viewer.notes.stage.style.cursor'), c)

    def caret(self):
        return self.ev('() => { const i = viewer.notes.textInput; return [i.selectionStart, i.selectionEnd]; }')

    def test_a_double_click_opens_a_text_with_the_caret_where_it_was(self):
        self.write(A, 'one two three')
        for tool in ['select', 'pen', 'text']:
            self.tool(tool)
            self.page.mouse.dblclick(*self.s(A[0] + self.text_width('one tw'), 158))
            self.assertTrue(self.n('textInput'), 'with %s it opens' % tool)
            self.assertEqual(self.caret(), [6, 6], 'with %s: no word picked, the caret where the click was' % tool)
            self.page.keyboard.type('!')
            self.key('Enter')
            self.assertEqual(self.marks()[0]['text'], 'one tw!o three')
            self.ev('() => { viewer.notes.marks[0] = { ...viewer.notes.marks[0], text: "one two three" }; viewer.notes.draw(); }')

    def test_a_click_with_text_opens_a_text_with_the_caret_where_it_was(self):
        self.write(A, 'one two three')
        self.click((A[0] + self.text_width('one '), 158))
        self.assertEqual(self.caret(), [4, 4])

    def test_past_its_words_the_caret_goes_at_the_end(self):
        self.write(A, 'one two three', enter=False)
        self.key('Shift+Enter')
        self.page.keyboard.type('four')
        self.key('Enter')
        self.tool('select')
        self.page.mouse.dblclick(*self.s(A[0] + self.text_width('four') + 30, 158 + 18 * 1.15))
        self.assertEqual(self.caret(), [18, 18])

    def test_a_right_press_in_the_open_box_picks_nothing(self):
        self.write(A, 'one two three')
        self.click((A[0] + self.text_width('one '), 158))
        spot = self.s(A[0] + self.text_width('one '), 158)
        self.page.mouse.click(*spot, button='right')
        self.page.mouse.move(*spot)
        self.page.mouse.down(button='right', click_count=2)        # at once: the browser counts it a second press
        self.page.mouse.up(button='right', click_count=2)
        self.assertEqual(self.caret()[1] - self.caret()[0], 0, 'two right presses are not a double-click')

    def test_a_triple_click_with_text_opens_with_a_caret(self):
        self.write(A, 'one two three')
        spot = self.s(A[0] + self.text_width('one '), 158)
        self.fresh_press(spot)
        self.page.mouse.click(*spot, click_count=3)
        self.assertEqual(self.caret(), [4, 4], 'the presses that opened it pick nothing')

    def test_a_quick_click_after_opening_still_moves_the_caret(self):
        self.write(A, 'one two three')
        self.click((A[0] + self.text_width('one '), 158))          # with Text, opens it
        self.page.mouse.move(*self.s(A[0] + self.text_width('one two thr'), 158))
        self.page.mouse.down(click_count=2)              # at once, a few letters on: the browser counts it a second press
        self.page.mouse.up(click_count=2)
        self.assertEqual(self.caret(), [11, 11], 'a click in the box, not a double-click: no word picked, not swallowed')
        self.page.mouse.down(click_count=3)              # and again: a double-click in the box
        self.page.mouse.up(click_count=3)
        self.assertEqual(self.caret(), [0, 13])

    def test_a_double_click_in_the_open_box_takes_all_its_words(self):
        self.write(A, 'one two three', enter=False)
        self.key('Shift+Enter')
        self.page.keyboard.type('four')
        self.key('Enter')
        self.tool('select')
        spot = self.s(A[0] + self.text_width('one tw'), 158)
        self.page.mouse.dblclick(*spot)
        self.page.mouse.move(*spot)                  # at once, another double-click: the browser counts presses 3 and 4
        self.page.mouse.down(click_count=3)
        self.page.mouse.up(click_count=3)
        self.page.mouse.down(click_count=4)
        self.page.mouse.up(click_count=4)
        self.assertEqual(self.caret(), [0, 18], 'open, its words are all picked')
        self.page.keyboard.type('new')
        self.key('Enter')
        self.assertEqual(self.marks()[0]['text'], 'new')

    def test_cmd_c_copies_a_picked_texts_words(self):
        self.write(A, 'one two', enter=False)
        self.key('Shift+Enter')
        self.page.keyboard.type('three')
        self.key('Enter')
        self.write((400, 400), 'other')
        self.ev('() => navigator.clipboard.writeText("before")')
        self.tool('select')
        self.ev('() => getSelection().selectAllChildren(document.body)')   # words picked elsewhere on the page before
        self.click((405, 158))
        self.key('ControlOrMeta+c')
        self.until('(w) => document.querySelector("#annotate .amsg").textContent === w', 'Copied the text.')
        self.assertEqual(self.ev('() => navigator.clipboard.readText()'), 'one two\nthree')
        self.assertEqual(len(self.marks()), 2, 'nothing else happens')
        self.key('Escape')
        self.ev('() => navigator.clipboard.writeText("before")')
        self.key('ControlOrMeta+c')
        self.until('(w) => document.querySelector("#annotate .amsg").textContent === w', COPIED)
        self.assertEqual(self.ev(CLIP_PNG, [])['w'], self.W, 'nothing picked: the picture')
        self.click((405, 158))                       # words picked on the page after the text: the browser copies them
        self.ev('() => getSelection().selectAllChildren(document.querySelector("#annotate .exit"))')
        self.ev('() => navigator.clipboard.writeText("before")')
        words = self.ev('() => getSelection().toString()')
        self.assertTrue(words.strip())
        self.key('ControlOrMeta+c')
        self.until('(w) => navigator.clipboard.readText().then((t) => t === w)', words)

    def test_cmd_c_on_any_other_mark_or_none_copies_the_picture_with_its_marks(self):
        red = (0xe0, 0x31, 0x31)
        self.draw('box')
        self.write((600, 350), 'with words')
        self.tool('select')
        self.click(EDGE)
        self.ev('() => navigator.clipboard.writeText("before")')
        self.key('ControlOrMeta+c')
        self.until('(w) => document.querySelector("#annotate .amsg").textContent === w', COPIED)
        clip = self.ev(CLIP_PNG, [list(A), [A[0] - 4, A[1] - 4]])
        self.assertEqual((clip['w'], clip['h']), (self.W, self.H), 'the whole picture')
        self.assertEqual(clip['at'][0], list(red), "the box's corner, not the white handle on it")
        self.assertNotEqual(clip['at'][1], list(red))
        self.assertEqual(self.n('sel'), 0, 'the box stays picked')
        self.assertEqual(len(self.marks()), 2, 'nothing else happens')
        self.until('() => !document.querySelector("#annotate .amsg").textContent')   # the words go by themselves
        self.ev('() => navigator.clipboard.writeText("before")')
        self.done().click()                                                         # Save copies its picture too
        self.until('() => !viewer.notes.isOpen')
        self.until('() => navigator.clipboard.read().then((c) => c.some((i) => i.types.includes("image/png")))')
        self.assertEqual(self.ev(CLIP_PNG, [])['hash'], clip['hash'], "the same picture as Save's")
        self.ev('() => getSelection().selectAllChildren(document.querySelector("#parts"))')   # words picked before the note
        self.fresh()
        self.ev('() => navigator.clipboard.writeText("before")')
        self.key('ControlOrMeta+c')
        self.until('(w) => document.querySelector("#annotate .amsg").textContent === w', COPIED)
        self.assertEqual(self.ev(CLIP_PNG, [])['w'], self.W, 'no marks yet: the picture as it is')

    def test_cmd_c_after_a_failed_save_keeps_its_reason(self):
        self.draw('box')
        self.page.route('**/notes', lambda r: r.fulfill(status=500, content_type='application/json', body='{"error": "disk full"}'))
        self.assertEqual(self.fail_save(), 'Not saved: disk full')
        self.ev('() => navigator.clipboard.writeText("before")')
        self.key('ControlOrMeta+c')
        self.until('() => navigator.clipboard.read().then((c) => c.some((i) => i.types.includes("image/png")))')
        self.page.wait_for_timeout(100)
        self.assertEqual(self.msg(), 'Not saved: disk full')

    def test_cmd_c_held_copies_once(self):
        self.draw('box')
        self.ev('() => { window.writes = 0; const c = navigator.clipboard, w = c.write.bind(c); c.write = (x) => { window.writes++; return w(x); }; }')
        try:
            self.page.keyboard.down('ControlOrMeta')
            for _ in range(4):
                self.page.keyboard.down('c')            # the key repeats while it is held
            self.page.keyboard.up('c')
            self.page.keyboard.up('ControlOrMeta')
            self.until('(w) => document.querySelector("#annotate .amsg").textContent === w', COPIED)
            self.assertEqual(self.ev('() => window.writes'), 1)
        finally:
            self.ev('() => { delete navigator.clipboard.write; }')

    def test_a_copy_the_window_refuses_says_so(self):
        no = 'This window may not let the page use the clipboard.'
        self.draw('box')
        self.write((600, 350), 'words')
        self.ev('() => { for (const k of ["write", "writeText"]) navigator.clipboard[k] = () => Promise.reject(new Error("no")); }')
        try:
            self.tool('select')
            self.click((605, 358))
            self.key('ControlOrMeta+c')
            self.until('(w) => document.querySelector("#annotate .amsg").textContent === w', 'The text wasn\u2019t copied. ' + no)
            self.key('Escape')
            self.key('ControlOrMeta+c')
            self.until('(w) => document.querySelector("#annotate .amsg").textContent === w', 'The picture wasn\u2019t copied. ' + no)
        finally:
            self.ev('() => { delete navigator.clipboard.write; delete navigator.clipboard.writeText; }')

    def test_the_comments_keys_wait_while_the_question_is_open(self):
        self.draw('box')
        self.key('Escape')
        self.until('() => document.getElementById("ask")?.open')
        self.key('ControlOrMeta+z')
        self.key('Delete')
        self.key('t')
        self.assertEqual((len(self.marks()), self.n('tool')), (1, 'box'))
        self.page.click('#ask .primary')

    def test_cmd_c_copies_the_crop(self):
        self.draw('box')
        self.tool('crop')
        self.stroke((CROP['x'], CROP['y']), (CROP['x'] + CROP['w'], CROP['y'] + CROP['h']))
        self.tool('select')
        self.click(EDGE)
        self.key('ControlOrMeta+c')
        self.until('(w) => document.querySelector("#annotate .amsg").textContent === w', COPIED)
        clip = self.ev(CLIP_PNG, [])
        self.assertEqual((clip['w'], clip['h']), (CROP['w'], CROP['h']))

    def test_short_words_keep_a_snug_box(self):
        self.write(A, 'hi', enter=False)
        box = self.box()
        self.assertLess(box['width'], 60, 'the box is as wide as the words, not the picture')
        self.assertEqual(box['rows'], 1)

    def test_own_line_breaks_stay_with_the_new_ones(self):
        self.write(A, 'first', enter=False)
        self.key('Shift+Enter')
        self.page.keyboard.type(self.LONG)
        self.key('Enter')
        lines = [t for t, _ in self.lines()]
        self.assertEqual(lines[0], 'first')
        self.assertEqual(' '.join(lines[1:]), self.LONG)

    def test_the_size_handle_keeps_the_breaks(self):
        self.write(A, self.LONG)
        self.set_width((405, 158), A[0] + 500)
        before = [t for t, _ in self.lines()]
        self.assertGreater(len(before), 1)
        hx, hy = self.text_handle('se')
        x, y = A
        self.stroke((hx, hy), (x + 1.5 * (hx - x), y + 1.5 * (hy - y)))
        m = self.marks()[0]
        self.assertNear(m['size'], 27, 0.5)
        self.assertNear(m['wrap'] / m['size'], 500 / 18, 0.05, 'the breaks grow with the letters')
        self.assertEqual([t for t, _ in self.lines()], before)

    def test_the_width_buttons_keep_the_breaks(self):
        self.write(A, self.LONG)
        self.set_width((405, 158), A[0] + 500)
        before = [t for t, _ in self.lines()]
        self.assertGreater(len(before), 1)
        self.width(8)
        m = self.marks()[0]
        self.assertNear(m['wrap'], 500 * 24 / 18, 0.01)
        self.assertEqual([t for t, _ in self.lines()], before)

    def test_made_larger_a_text_never_runs_past_the_pictures_edge(self):
        self.write(A, self.LONG)
        self.tool('select')
        self.click((405, 158))
        self.width(8)
        m = self.marks()[0]
        self.assertEqual(m['size'], 24)
        self.assertNear(m['wrap'], self.W - A[0], 0.01, 'it broke at the edge, and still does')
        self.assertTrue(all(w <= m['wrap'] + 0.5 for _, w in self.lines()))

    def open_boxes(self):
        return self.page.locator('.atext').count()

    def test_with_text_on_a_text_held_down_opens_only_when_let_go(self):
        self.write(A, 'note')
        self.fresh_press(self.s(405, 158))
        self.page.mouse.move(*self.s(405, 158))
        self.page.mouse.down()
        self.assertEqual(self.open_boxes(), 0, 'held, it may yet be a drag')
        self.page.mouse.up()
        self.assertEqual(self.page.input_value('.atext'), 'note')
        self.assertTrue(self.ev('() => document.activeElement === viewer.notes.textInput'), 'ready to type in')

    def test_with_text_a_drag_moves_a_text(self):
        self.write(A, 'note')
        undo = len(self.n('history'))
        self.stroke((405, 158), (505, 208))
        self.assertEqual(self.open_boxes(), 0, 'dragged, it opens no box')
        self.assertEqual(self.marks()[0]['at'], [500, 200])
        self.assertEqual(self.marks()[0]['text'], 'note')
        self.assertEqual(self.n('sel'), 0, 'it stays picked, with its handles')
        self.assertEqual(len(self.live('rect[fill="#fff"]')), 2)
        self.assertEqual(len(self.n('history')), undo + 1, 'one undo step')
        self.key('ControlOrMeta+z')
        self.assertEqual(self.marks()[0]['at'], [400, 150])

    def test_with_text_a_handle_resizes_a_text(self):
        self.write(A, 'note')
        self.stroke((405, 158), (415, 158))
        hx, hy = self.text_handle('se')
        x, y = 410, 150
        self.stroke((hx, hy), (x + 2 * (hx - x), y + 2 * (hy - y)))
        self.assertEqual(self.open_boxes(), 0)
        self.assertNear(self.marks()[0]['size'], 36, 0.5)
        self.assertEqual(self.marks()[0]['text'], 'note')

    def test_with_text_a_click_on_the_picked_text_opens_it(self):
        self.write(A, 'note')
        self.stroke((405, 158), (505, 158))
        self.click((505, 158))
        self.assertEqual(self.page.input_value('.atext'), 'note')
        self.ev('() => viewer.notes.textInput.setSelectionRange(4, 4)')
        self.page.keyboard.type('s')
        self.key('Enter')
        self.assertEqual(self.marks()[0]['text'], 'notes')
        self.assertEqual(self.marks()[0]['at'], [500, 150])

    def test_a_text_moved_left_breaks_wider_once_edited(self):
        self.write(A, self.LONG)
        self.tool('select')
        self.stroke((405, 158), (305, 158))
        self.assertEqual(self.marks()[0]['at'], [300, 150])
        self.assertNear(self.marks()[0]['wrap'], self.W - 400, 0.01, 'moving keeps its breaks')
        undo = len(self.n('history'))
        spot = self.s(305, 158)                              # still picked: a double-click opens it
        self.fresh_press(spot)
        self.page.mouse.dblclick(*spot)
        self.assertEqual(self.page.input_value('.atext'), self.LONG)
        self.assertEqual(self.box()['slid'], 0)
        self.key('Enter')
        self.assertNear(self.marks()[0]['wrap'], self.W - 400, 0.01, 'opened and closed, it keeps its breaks')
        self.assertEqual(len(self.n('history')), undo, 'and adds no undo step')
        self.fresh_press(spot)
        self.page.mouse.dblclick(*spot)
        self.ev('() => { const i = viewer.notes.textInput; i.setSelectionRange(i.value.length, i.value.length); }')
        self.page.keyboard.type('!')
        self.key('Enter')
        self.assertEqual(self.marks()[0]['text'], self.LONG + '!')
        self.assertNear(self.marks()[0]['wrap'], self.W - 300, 0.01, 'edited, it breaks at the edge again')
        self.assertEqual(len(self.n('history')), undo + 1, 'one undo step')
        self.key('ControlOrMeta+z')
        self.assertNear(self.marks()[0]['wrap'], self.W - 400, 0.01)

    def test_a_text_from_before_put_back_as_it_was_goes_back_to_its_place(self):
        self.write((self.W - 60, 300), 'x')
        mem = self.ev('() => viewer.notes.memory()')
        old, = mem['marks']
        old['text'] = 'one two three four five'
        del old['wrap']
        self.ev('(m) => { viewer.notes.recall(m); viewer.notes.draw(); }', dict(mem, marks=[old]))
        self.tool('select')
        spot = self.s(self.W - 55, 305)
        self.fresh_press(spot)
        self.page.mouse.dblclick(*spot)
        self.assertNear(self.box_left(), self.s(self.W - 60, 0)[0], 1, 'opened as it was, it stays put')
        self.key('End')
        self.page.keyboard.type('!')
        self.assertLess(self.box_left(), self.s(self.W - 60, 0)[0] - 5, 'changed, it moves left to the edge')
        self.page.keyboard.press('Backspace')
        self.assertNear(float(self.n('textInput.style.left')[:-2]) * self.k, self.W - 60, 0.01, 'put back as it was, it goes back')
        self.key('Enter')
        self.assertEqual(self.marks()[0]['at'], [self.W - 60, 300])
        self.assertNotIn('wrap', self.marks()[0])

    def test_a_right_press_then_a_click_is_no_double_click(self):
        self.write(A, 'a', enter=False)
        spot = self.s(700, 400)
        self.page.mouse.click(*spot, button='right')
        self.assertEqual(self.open_boxes(), 0, 'the right press keeps the words')
        self.page.mouse.click(*spot)
        self.assertEqual(self.open_boxes(), 1, 'the click opens a box: the right press was no first half of a double-click')
        self.key('Escape')
        self.assertEqual([m['text'] for m in self.marks()], ['a'])

    def test_a_remembered_text_without_breaks_stays_on_its_line(self):
        self.write(A, 'x')
        mem = self.ev('() => viewer.notes.memory()')
        old, = mem['marks']
        old['text'] = self.LONG
        del old['wrap']
        bad = dict(old, wrap='wide')
        self.ev('(m) => { viewer.notes.recall(m); viewer.notes.draw(); }', dict(mem, marks=[old, bad]))
        self.assertEqual([m.get('wrap') for m in self.marks()], [None], 'a text with a wrap that isn\'t a number is left out')
        self.assertEqual(len(self.lines()), 1, 'a text from before breaks only where its own line breaks are')

    def test_a_double_click_on_a_text_opens_it_with_any_tool(self):
        self.write(A, 'note')
        for tool in ['select', 'text', 'crop'] + DRAWN:
            with self.subTest(tool=tool):
                self.tool(tool)
                undo = len(self.n('history'))
                spot = self.s(405, 158)
                self.fresh_press(spot)
                self.page.mouse.dblclick(*spot)
                self.assertEqual(self.open_boxes(), 1)
                self.assertEqual(self.page.input_value('.atext'), 'note')
                self.assertTrue(self.ev('() => document.activeElement === viewer.notes.textInput'), 'ready to type in')
                self.key('Enter')
                self.assertEqual([m['type'] for m in self.marks()], ['text'], 'and drew nothing')
                self.assertEqual(self.marks()[0]['at'], [400, 150], 'nor moved it')
                self.assertIsNone(self.n('crop'), 'nor cropped')
                self.assertEqual(len(self.n('history')), undo, 'no undo step')

    def test_a_double_click_on_a_picked_text_opens_it_with_any_tool(self):
        self.write(A, 'note')
        for tool in ['select', 'text', 'crop'] + DRAWN:
            with self.subTest(tool=tool):
                self.tool('select')
                self.click((405, 158))
                self.assertEqual(self.n('sel'), 0)
                self.tool(tool)
                spot = self.s(405, 158)
                self.fresh_press(spot)
                self.page.mouse.dblclick(*spot)
                self.assertEqual(self.page.input_value('.atext'), 'note')
                self.key('Enter')
                self.assertEqual(self.marks()[0]['at'], [400, 150])

    def test_a_double_click_on_a_text_while_another_is_open_opens_it(self):
        self.write(A, 'one')
        self.write((400, 400), 'two', enter=False)
        spot = self.s(405, 158)
        self.fresh_press(spot)
        self.page.mouse.dblclick(*spot)
        self.assertEqual(self.page.input_value('.atext'), 'one')
        self.key('Enter')
        self.assertEqual(sorted(m['text'] for m in self.marks()), ['one', 'two'])

    def test_a_double_click_on_a_text_while_another_is_open_opens_it_with_any_tool(self):
        self.write(A, 'one')
        self.write((400, 400), 'two')
        spot = self.s(405, 158)
        for tool in ['select', 'crop', 'arrow']:
            with self.subTest(tool=tool):
                self.tool(tool)
                self.ev('() => viewer.notes.editText(1)')
                self.fresh_press(spot)
                self.page.mouse.dblclick(*spot)
                self.assertEqual(self.page.input_value('.atext'), 'one')
                self.key('Enter')
                self.assertEqual(sorted(m['text'] for m in self.marks()), ['one', 'two'])
                self.assertEqual(self.n('crop'), None)

    def test_a_press_on_a_lower_line_of_a_text_takes_it(self):
        self.write(A, self.LONG)
        rows = len(self.lines())
        low = (405, A[1] + 18 * 1.15 * (rows - 0.5))
        self.click(low)
        self.assertEqual(self.page.input_value('.atext'), self.LONG, 'with Text on it opens')
        self.key('Escape')
        self.tool('select')
        self.stroke(low, (low[0] - 100, low[1]))
        self.assertNear(self.marks()[0]['at'][0], A[0] - 100, 0.5, 'and drags')

    def test_spaces_at_a_texts_end_make_its_box_no_wider(self):
        self.write(A, 'word')
        self.ev('() => { viewer.notes.marks[0] = { ...viewer.notes.marks[0], text: "word" + " ".repeat(400) }; viewer.notes.select(0); }')
        for h in self.live('rect[fill="#fff"]'):
            self.assertLess(float(h['x']) - A[0], 4 * 18, 'its handles stay by the word')

    def test_an_old_text_opened_and_closed_keeps_its_one_line(self):
        self.write((900, 150), self.LONG)
        mem = self.ev('() => viewer.notes.memory()')
        del mem['marks'][0]['wrap']
        self.ev('(m) => { viewer.notes.recall(m); viewer.notes.draw(); }', mem)
        self.assertEqual(len(self.lines()), 1)
        self.click((905, 158))
        self.assertEqual(self.box()['rows'], 1, 'open, as it was')
        self.assertNotIn('wrap', self.ev('() => viewer.notes.memory()')['marks'][0])
        self.key('Enter')
        self.assertEqual(len(self.lines()), 1, 'and closed, too')
        self.click((905, 158))
        self.ev('() => { const i = viewer.notes.textInput; i.setSelectionRange(i.value.length, i.value.length); }')
        self.page.keyboard.type(' ')
        self.assertEqual(self.box()['rows'], 1, 'a space at the end is no new word')
        self.page.keyboard.type('x')
        self.assertGreater(self.box()['rows'], 1, 'new words break at the edge')
        self.key('Enter')
        self.assertNear(self.marks()[0]['wrap'], self.W - 900, 0.01)

    def test_with_text_a_text_held_down_and_undone_opens_nothing(self):
        self.write(A, 'note')
        spot = self.s(405, 158)
        self.fresh_press(spot)
        self.page.mouse.move(*spot)
        self.page.mouse.down()
        self.key('ControlOrMeta+z')                         # takes the text away
        self.page.mouse.up()
        self.assertEqual(self.open_boxes(), 0)
        self.assertEqual(self.marks(), [])                  # and no error: tearDown checks

    def test_with_text_a_text_held_down_and_esc_opens_nothing(self):
        self.write(A, 'note')
        spot = self.s(405, 158)
        self.fresh_press(spot)
        self.page.mouse.move(*spot)
        self.page.mouse.down()
        self.key('Escape')
        self.page.mouse.up()
        self.assertEqual(self.open_boxes(), 0)
        self.assertEqual([m['text'] for m in self.marks()], ['note'])

    def test_with_text_a_double_click_just_beside_a_text_opens_it(self):
        self.write(A, 'note')
        spot = self.s(A[0] - 3, A[1] + 9)                   # left of the letters, out of the box once open
        self.fresh_press(spot)
        self.page.mouse.dblclick(*spot)
        self.assertEqual(self.open_boxes(), 1)
        self.assertEqual(self.page.input_value('.atext'), 'note')

    def test_a_moved_text_keeps_its_breaks_while_open_and_unchanged(self):
        self.write(A, self.LONG)
        before = self.lines()
        self.tool('select')
        self.stroke((405, 158), (305, 158))
        spot = self.s(305, 158)
        self.fresh_press(spot)
        self.page.mouse.dblclick(*spot)
        box = self.box()
        self.assertEqual(box['typed'], [t for t, _ in before], 'the box opens with the lines it had')
        self.assertNear(self.ev('() => viewer.notes.memory().marks[0].wrap'), self.W - 400, 0.01, 'a reload brings back those')
        self.ev('() => { const i = viewer.notes.textInput; i.setSelectionRange(i.value.length, i.value.length); }')
        self.page.keyboard.type('!')
        self.assertNear(self.box()['width'] - box['width'], 100 / self.n('k'), 2, 'new words: the new edge, further off')

    def test_a_line_breaks_after_a_dash_as_in_the_box(self):
        words = ' '.join('part-number%d' % i for i in range(40))
        self.write(A, words, enter=False)
        box = self.box()
        self.key('Enter')
        lines = self.lines()
        self.assertTrue(any(t.endswith('-') for t, _ in lines), 'a line ends after a dash')
        self.assertEqual(''.join(t + ('' if t.endswith('-') else ' ') for t, _ in lines).strip(), words)
        self.assertTyped(box, lines)

    TEXTS = {
            'dashes': ' '.join(['x -foo', '10-20', 'a\u2014b', 'c\u2013d', 'well-known', '(e-mail)', 'end.'][i % 7] + str(i) for i in range(90)),
            'chinese': '\u6c49\u5b57\u7684\u4e00\u884c\uff0c\u4e0d\u95f4\u65ad\u3002' * 30,
            'mixed': ' '.join(('word%d' % i) if i % 3 else ('\u65e5\u672c\u8a9e%d' % i) for i in range(80)),
            'emoji': ' '.join('\U0001F469\u200d\U0001F527 tool%d' % i for i in range(60)),
            'urls': ' '.join('https://example.com/a/very/long/path/%d?q=%d' % (i, i * 7) for i in range(20)),
            'tabs': '\t'.join('cell%d' % i for i in range(60)),
    }

    def test_the_box_and_the_kept_text_break_alike_whatever_the_words(self):
        for x in (400, 707, 913):                              # the lines end at other places
            for name, words in self.TEXTS.items():
                with self.subTest(text=name, x=x):
                    self.ev('() => { viewer.notes.marks = []; viewer.notes.draw(); }')
                    self.write((x, 150), words, enter=False)
                    box = self.box()
                    self.key('Enter')
                    self.assertTyped(box, self.lines())
                    self.assertGreater(box['rows'], 1)

    def test_small_text_breaks_alike(self):
        self.ev('() => { viewer.notes.k = 0.15; }')             # a small photo: letters of a few px
        self.write(A, self.LONG, enter=False)
        box = self.box()
        self.key('Enter')
        self.assertLess(self.marks()[0]['size'], 3)
        self.assertTyped(box, self.lines())

    def test_beside_a_crop_a_text_breaks_at_the_pictures_edge(self):
        self.tool('crop')
        self.stroke((300, 100), (800, 500))
        for at in [(290, 158), (900, 200), (500, 600), (500, 50)]:   # left of it, right of it, below it, above it
            with self.subTest(at=at):
                self.ev('() => { viewer.notes.marks = []; viewer.notes.draw(); }')
                self.write(at, self.LONG)
                self.assertNear(self.marks()[-1]['wrap'], self.W - at[0], 0.01)
                self.assertEqual(self.marks()[-1]['at'], list(at))

    def test_inside_a_crop_near_its_edge_a_text_moves_left(self):
        self.tool('crop')
        self.stroke((300, 100), (800, 500))
        self.write((750, 200), self.LONG)
        self.assertNear(self.marks()[0]['wrap'], self.least(), 0.01)
        self.assertNear(self.marks()[0]['at'][0], 800 - self.least(), 0.01, 'moved left to end at the crop\'s edge')

    def test_a_no_break_space_holds_its_words_together(self):
        units = ['mm', 'millimetres', 'kg', 'kilograms', 's', 'seconds', 'V', 'volts', 'A']
        words = ' '.join('%d\u00a0%s' % (10 + i, units[i % len(units)]) for i in range(80))
        self.write(A, words, enter=False)
        box = self.box()
        self.key('Enter')
        lines = [t for t, _ in self.lines()]
        self.assertGreater(len(lines), 2)
        self.assertFalse([t for t in lines if t[-1].isdigit()], 'no line ends on a number')
        self.assertTrue(all(t[0].isdigit() for t in lines), 'each line starts with a number')
        self.assertTyped(box, self.lines())

    def test_a_word_wider_than_a_line_breaks_between_whole_letters(self):
        words = '\u0915\u093f' * 200                         # one letter of two code points, both with width
        one, two = self.ev('''() => { const c = document.createElement('canvas').getContext('2d');
            c.font = '600 100px Helvetica, Arial, sans-serif';
            return ['\u0915', '\u0915\u093f'].map((t) => c.measureText(t).width * 18 / 100); }''')
        wrap = 30 * two + (one + two) / 2                     # room for the first half of one more letter
        self.write((400, 150), words)
        x = self.marks()[0]['at'][0]
        self.set_width((x + 5, 158), x + wrap)
        self.assertNear(self.marks()[0]['wrap'], wrap, 1)
        lines = [t for t, _ in self.lines()]
        self.assertGreater(len(lines), 1)
        self.assertEqual(''.join(lines), words)
        self.assertTrue(all(len(t) % 2 == 0 for t in lines), 'no line splits a letter: %r' % [len(t) for t in lines])

    def test_in_a_crop_a_text_breaks_at_the_crops_edge(self):
        self.tool('crop')
        self.stroke((300, 100), (800, 500))
        self.write((350, 200), self.LONG, enter=False)
        box = self.box()
        self.assertLessEqual(box['right'], self.s(800, 0)[0] + 1, "the box ends at the crop's edge")
        self.key('Enter')
        self.assertNear(self.marks()[0]['wrap'], 450, 0.01)
        self.assertTyped(box, self.lines())

    def test_a_click_in_the_box_places_the_caret(self):
        self.write(A, 'one two three', enter=False)
        b = self.page.locator('.atext').bounding_box()
        self.page.mouse.click(b['x'] + self.text_width('one tw') / self.n('k'), b['y'] + b['height'] / 2)
        self.assertEqual(self.open_boxes(), 1, 'the box stays open')
        self.assertEqual(self.ev('() => [viewer.notes.textInput.selectionStart, viewer.notes.textInput.selectionEnd]'), [6, 6])
        self.page.keyboard.type('X')
        self.key('Enter')
        self.assertEqual(self.marks()[0]['text'], 'one twXo three')

    def test_spaces_at_a_lines_end_add_no_empty_line(self):
        words = ' '.join(self.LONG.split(' ')[:8])
        self.write(A, words + ' ' * 400, enter=False)     # more than a line of spaces
        self.key('Shift+Enter')
        self.page.keyboard.type('end')
        box = self.box()
        self.key('Enter')
        lines = self.lines()
        self.assertNotIn('', [t.strip() for t, _ in lines], 'no line of only spaces')
        self.assertEqual(lines[-1][0], 'end')
        self.assertTyped(box, lines)

    def test_an_old_text_resized_and_remembered_is_kept(self):
        self.write(A, 'old')
        mem = self.ev('() => viewer.notes.memory()')
        del mem['marks'][0]['wrap']
        self.ev('(m) => { viewer.notes.recall(m); viewer.notes.draw(); }', mem)
        self.tool('select')
        self.click((405, 158))
        self.width(8)
        self.ev('(m) => { viewer.notes.recall(m); viewer.notes.draw(); }', self.ev('() => viewer.notes.memory()'))
        self.assertEqual([m['text'] for m in self.marks()], ['old'])
        self.assertNotIn('wrap', self.marks()[0])
        hx, hy = self.text_handle('se')
        self.stroke((hx, hy), (hx + 20, hy + 20))
        self.assertGreater(self.marks()[0]['size'], 18)
        self.ev('(m) => { viewer.notes.recall(m); viewer.notes.draw(); }', self.ev('() => viewer.notes.memory()'))
        self.assertEqual([m['text'] for m in self.marks()], ['old'], 'its handle drag keeps it, too')
        self.assertNotIn('wrap', self.marks()[0])

    def test_a_remembered_text_keeps_its_breaks_in_a_window_of_another_size(self):
        self.write(A, self.LONG)
        before = [t for t, _ in self.lines()]
        mem = self.ev('() => viewer.notes.memory()')
        wrap = mem['marks'][0]['wrap']
        self.ev('(m) => { viewer.notes.recall(m); viewer.notes.draw(); }', dict(mem, W=mem['W'] * 2, H=mem['H'] * 2))
        self.assertNear(self.marks()[0]['wrap'], wrap / 2, 0.01, 'its breaks shrink with the picture')
        self.assertEqual([t for t, _ in self.lines()], before)

    def test_the_keyboards_own_word_takes_enter_and_escape(self):
        # Japanese and Chinese are typed through a window of the keyboard's own: its Enter and Esc are not the box's.
        self.write(A, 'one', enter=False)
        for key in ('Enter', 'Escape'):
            for how in ('isComposing: true', 'keyCode: 229'):
                with self.subTest(key=key, how=how):
                    taken = self.ev('''() => { const e = new KeyboardEvent('keydown', { key: '%s', bubbles: true, cancelable: true, %s });
                        viewer.notes.textInput.dispatchEvent(e); return e.defaultPrevented; }''' % (key, how))
                    self.assertEqual((taken, bool(self.n('textInput')), self.n('isOpen')), (False, True, True))
        self.key('Enter')
        self.assertEqual(self.marks()[0]['text'], 'one')

    def test_letters_no_file_can_hold_are_left_out(self):
        self.write(A, '', enter=False)
        self.ev('''() => { const i = viewer.notes.textInput; i.value = 'a\\0b\\ud83dc\\u0007 \\ud83d\\ude00'; i.dispatchEvent(new Event('input')); }''')
        self.key('Enter')
        self.assertEqual(self.marks()[0]['text'], 'abc \U0001f600')
        f, note, root = self.save()
        self.assertEqual(note['marks'][0]['text'], 'abc \U0001f600')

    def test_undo_brings_back_words_escape_dropped(self):
        self.write(A, 'one two', enter=False)
        self.key('Escape')
        self.assertEqual(self.marks(), [])
        self.key('ControlOrMeta+z')
        self.assertEqual([m['text'] for m in self.marks()], ['one two'])
        self.key('ControlOrMeta+z')
        self.assertEqual(self.marks(), [])
        self.assertTrue(self.n('isOpen'))

    def test_a_color_or_width_pressed_while_typing_goes_to_that_text(self):
        self.write(A, 'one two', enter=False)
        self.color(COLORS['blue'])
        m, = self.marks()
        self.assertEqual((m['text'], m['color'], self.n('sel')), ('one two', COLORS['blue'], 0))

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
        self.key('ControlOrMeta+a')
        self.page.keyboard.type('new')
        self.key('Escape')
        self.assertEqual([m['text'] for m in self.marks()], ['old'])
        self.assertEqual(self.page.locator('.atext').count(), 0)
        self.assertTrue(self.n('isOpen'))
        self.undo()
        self.assertEqual([m['text'] for m in self.marks()], ['new'], 'words dropped with Esc come back with Undo')
        self.undo()
        self.assertEqual([m['text'] for m in self.marks()], ['old'])
        self.undo()
        self.assertEqual(self.marks(), [])

    def test_the_same_words_again_add_no_undo_step(self):
        self.write(A, 'same')
        self.click((405, 158))
        self.key('Enter')
        self.assertEqual(len(self.n('history')), 1)

    def test_emptied_words_remove_the_text_and_undo_brings_it_back(self):
        self.write(A, 'gone')
        self.click((405, 158))
        self.key('ControlOrMeta+a')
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

    def test_double_click_beside_a_text_with_crop_on_ends_the_crop(self):
        self.write(A, 'stay')
        self.tool('crop')
        spot = self.s(700, 450)
        self.fresh_press(spot)
        self.page.mouse.dblclick(*spot)
        self.assertEqual(self.page.locator('.atext').count(), 0)
        self.assertEqual(self.n('tool'), 'text', 'it ends the crop')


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

    def test_zoomed_in_a_text_breaks_at_the_views_edge(self):
        # The picture's own edge is off the view: the lines break where the view ends, so nothing slides.
        p = (600, 350)
        self.page.mouse.move(*self.s(*p))
        self.page.mouse.wheel(0, -900)
        self.until('() => viewer.notes.zoom > 2')
        spot = (self.ev('() => viewer.notes.stage.getBoundingClientRect().left') + 60, self.screen_of(p)[1])
        self.tool('text')
        self.fresh_press(spot)
        self.page.mouse.click(*spot)
        self.page.keyboard.type(TextTest.LONG)
        box = TextTest.box(self)
        view = self.ev('() => viewer.notes.stage.getBoundingClientRect().right')
        self.assertGreater(box['edge'], view, 'the picture reaches past the view')
        self.assertLessEqual(box['right'], view + 1, 'the box ends at the view\'s edge')
        self.assertGreater(box['right'], view - 40, 'and reaches it')
        self.assertEqual(box['slid'], 0, 'the picture never slides sideways')
        self.key('Enter')
        self.assertEqual(self.n('stage.scrollLeft'), 0)
        lines = TextTest.lines(self)
        TextTest.assertTyped(self, box, lines)              # the box at the zoomed size, the kept text at its own
        self.assertEqual(' '.join(t for t, _ in lines), TextTest.LONG)

    def test_zoomed_in_the_box_breaks_as_the_kept_text_whatever_the_words(self):
        p = (600, 350)
        self.page.mouse.move(*self.s(*p))
        self.page.mouse.wheel(0, -900)
        self.until('() => viewer.notes.zoom > 2')
        spot = (self.ev('() => viewer.notes.stage.getBoundingClientRect().left') + 60, self.screen_of(p)[1])
        self.tool('text')
        for name in ['chinese', 'emoji', 'mixed', 'tabs']:
            with self.subTest(text=name):
                # The line stays: without a mark the picture would fit the view again.
                self.ev('() => { viewer.notes.marks = viewer.notes.marks.slice(0, 1); viewer.notes.draw(); }')
                self.assertGreater(self.n('zoom'), 2)
                self.fresh_press(spot)
                self.page.mouse.click(*spot)
                self.page.keyboard.insert_text(TextTest.TEXTS[name])
                box = TextTest.box(self)
                self.key('Enter')
                TextTest.assertTyped(self, box, TextTest.lines(self))

    def test_zoomed_in_near_the_views_edge_the_box_moves_left_to_end_at_it(self):
        p = (600, 350)
        self.page.mouse.move(*self.s(*p))
        self.page.mouse.wheel(0, -900)
        self.until('() => viewer.notes.zoom > 2')
        spot = (self.n('stage.getBoundingClientRect().right') - 40, self.screen_of(p)[1])
        self.tool('text')
        self.fresh_press(spot)
        self.page.mouse.click(*spot)
        self.page.keyboard.type(TextTest.LONG)
        box, view = TextTest.box(self), self.n('stage.getBoundingClientRect().right')
        self.assertGreater(spot[0] + box['width'], view + 2, 'there was too little room at the click')
        self.assertNear(box['right'], view, 2, 'so it moved left to end at the view\'s edge')
        self.assertEqual(box['slid'], 0, 'and the picture never slid')
        ox = self.n('ox')
        self.key('Enter')
        self.assertEqual([self.n('stage.scrollLeft'), self.n('stage.scrollTop')], [0, 0])
        self.assertEqual(self.n('ox'), ox, 'the picture is where it was')
        TextTest.assertTyped(self, box, TextTest.lines(self))

    def test_zoomed_in_a_word_wider_than_the_view_breaks_at_its_edges(self):
        p = (600, 350)
        self.page.mouse.move(*self.s(*p))
        self.page.mouse.wheel(0, -900)
        self.until('() => viewer.notes.zoom > 2')
        self.assertLess(self.n('ox'), 0, 'the picture\'s left side is off the view')
        self.tool('text')
        spot = self.screen_of(p)
        self.fresh_press(spot)
        self.page.mouse.click(*spot)
        self.page.keyboard.type('x' * 200)
        self.key('Enter')
        m, ox, k, w = self.ev('() => { const n = viewer.notes; return [n.marks.at(-1), n.ox, n.k, n.stage.clientWidth]; }')
        self.assertNear(m['at'][0], -ox * k, 0.01, 'moved left as far as the view goes')
        self.assertNear(m['wrap'], w * k, 0.01, 'and breaks at the view\'s right edge')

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

    def test_a_text_typed_zoomed_in_has_letters_as_large_on_screen(self):
        fit = self.n('k0')
        self.tool('text')
        for i, zoom in enumerate([1, 3, 10]):
            with self.subTest(zoom=zoom):
                self.ev('(z) => { const n = viewer.notes, s = n.fitScale; n.fitPaper(); n.zoomAt(600 * s, 225 * s, z); }', zoom)
                self.assertNear(self.n('zoom'), zoom, 1e-9)
                spot = self.screen_of((600, 225))
                self.fresh_press(spot)
                self.page.mouse.click(*spot)
                self.page.keyboard.type('here')
                self.assertNear(self.ev('() => parseFloat(getComputedStyle(viewer.notes.textInput).fontSize)'), 18, 0.01, 'in the box')
                self.key('Enter')
                m = self.marks()[-1]
                self.assertNear(m['size'], 18 * fit / zoom, 1e-6)
                self.assertNear(m['size'] / self.n('k'), 18, 1e-6, 'and kept')
                self.key('ControlOrMeta+z')

    def test_a_text_typed_at_another_zoom_is_changed_at_the_size_it_shows(self):
        self.write((600, 225), 'some words to break ' * 6)
        lines = TextTest.lines(self, 0)
        self.page.mouse.move(*self.s(600, 225))
        self.page.mouse.wheel(0, -600)
        self.until('() => viewer.notes.zoom > 2')
        self.tool('select')
        m = self.marks()[1]
        self.page.mouse.dblclick(*self.screen_of((m['at'][0] + 8, m['at'][1] + 8)))
        self.until('() => !!viewer.notes.textInput')
        TextTest.assertTyped(self, TextTest.box(self), lines)
        b, f = self.ev('''() => { const b = viewer.notes.textInput.getBoundingClientRect(), f = viewer.notes.textFrame.getBoundingClientRect();
          return [[b.left, b.top, -b.right, -b.bottom], [f.left, f.top, -f.right, -f.bottom]]; }''')
        for side, x, y in zip(['left', 'top', 'right', 'bottom'], b, f):
            self.assertTrue(0 <= x - y <= 3, 'the frame is just round the box, at its %s: %s' % (side, (b, f)))
        self.key('Enter')
        self.assertEqual(self.ev('() => viewer.notes.paper.querySelectorAll(":scope > div").length'), 0, 'and the frame is gone')
        self.assertEqual(self.marks()[1], m, 'a look changes nothing')

    def test_small_letters_make_the_saved_picture_larger(self):
        self.page.mouse.move(*self.s(600, 225))
        self.page.mouse.wheel(0, -900)
        self.until('() => viewer.notes.zoom > 3')
        at = self.screen_of((600, 225))
        self.tool('text')
        self.fresh_press(at)
        self.page.mouse.click(*at)
        self.page.keyboard.type('here')
        self.key('Enter')
        m, half = self.marks()[1], self.camera()['half']
        f = min(8 / m['size'], 4000 / max(self.W, self.H))
        self.assertGreater(f, 1.2)
        file, note, root = self.save()
        w, h = round(self.W * f), round(self.H * f)
        self.assertEqual(png_size(file.with_suffix('.png')), (w, h))
        self.assertEqual((note['image']['width'], note['image']['height']), (w, h))
        self.assertEqual((root.get('width'), root.get('height')), (str(w), str(h)))
        self.assertNear(note['image']['mm_per_px'], 2 * half / h, 2e-4, 'one px of the saved picture in mm')
        line, text = note['marks']
        self.assertNear(line['from'] + line['to'], [v * f for v in A + B], 1.1, 'its marks are in the saved picture\'s px')
        self.assertNear(text['px'], [v * f for v in m['at']], 1.1)

    def test_the_saved_picture_stops_at_4000_px(self):
        self.ev('''() => { const n = viewer.notes; n.marks.push({ ...n.marks[0], type: 'text', text: 'tiny', at: [450, 200], size: 1, width: 1, k: 0.1 }); n.draw(); }''')
        file, note, _ = self.save()
        self.assertEqual(max(png_size(file.with_suffix('.png'))), 4000)
        self.assertEqual(note['image']['width'], 4000)

    def test_the_wheel_keeps_an_open_text_first(self):
        self.tool('text')
        at = self.s(600, 225)
        self.fresh_press(at)
        self.page.mouse.click(*at)
        self.page.keyboard.type('here')
        self.page.mouse.wheel(0, -900)
        self.until('() => viewer.notes.zoom > 1')
        self.assertIsNone(self.ev('() => viewer.notes.textInput ?? null'))
        self.assertEqual(self.marks()[1]['text'], 'here')

    def test_small_letters_and_a_crop(self):
        self.tool('crop')
        self.stroke((400, 150), (560, 290))
        self.ev('''() => { const n = viewer.notes; n.marks.push({ ...n.marks[0], type: 'text', text: 'tiny', at: [450, 200], size: 4, width: 1, k: 0.2 }); n.draw(); }''')
        file, note, _ = self.save()
        self.assertEqual(png_size(file.with_suffix('.png')), (320, 280), 'twice as large, for letters of 8 px')
        self.assertEqual(note['crop'], {'x': 800, 'y': 300, 'width': 320, 'height': 280, 'full_width': 2 * self.W, 'full_height': 2 * self.H})
        self.assertEqual(note['marks'][1]['px'], [100, 100])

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
        self.assertTrue(self.ev(GLOWS), 'at once: the glow lasts under two seconds')
        self.stroke((600, 300), (650, 320), button='right')
        self.stroke((600, 300), (650, 320), button='middle')
        self.assertEqual(self.camera(), cam)
        self.assertEqual([self.n('ox'), self.n('oy')], [100, 40])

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
        self.click(EDGE)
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
        self.assertEqual(self.fail_save(), "Not saved: the viewer's server doesn't answer")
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

    def test_a_text_being_typed_stays_through_a_new_window_size(self):
        self.sized(WIDE)
        self.write((400, 150), 'one two', enter=False)
        self.page.set_viewport_size({'width': 1000, 'height': 800})
        self.until('() => innerWidth === 1000')
        self.ev('() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))')
        self.assertEqual(self.ev('() => viewer.notes.textInput?.value'), 'one two', 'still being typed')

    def test_a_crop_past_the_edge_keeps_to_the_picture_in_whole_px(self):
        self.sized(WIDE)
        self.tool('crop')
        self.sdrag((self.left + 400.4, self.top + 100.6), (self.left + self.W + 60, self.top + 300.3))
        c = self.n('crop')
        self.assertEqual({k: v for k, v in c.items() if v != int(v)}, {})
        self.assertLessEqual(c['x'] + c['w'], self.W)
        self.assertLessEqual(c['y'] + c['h'], self.H)
        self.write((400, 200), 'in it')
        f, note, _ = self.save()
        self.assertEqual(png_size(f.with_suffix('.png')), (c['w'], c['h']))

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
        now = {'x': js_round(400 * sx), 'y': js_round(150 * sy), 'w': js_round(160 * sx), 'h': js_round(140 * sy)}
        self.assertEqual(self.n('crop'), now)
        self.key('Delete')
        self.undo()
        self.assertEqual(self.n('crop'), now)

    def test_undo_brings_a_crop_back_to_its_place_after_a_new_window_size(self):
        self.sized(WIDE)
        self.tool('crop')
        self.stroke((400, 150), (560, 290))
        c, W0 = self.n('crop'), self.W
        self.key('Delete')
        self.page.set_viewport_size({'width': 1000, 'height': 800})
        self.until('() => viewer.notes.W === 1000')
        self.undo()
        self.assertEqual(self.n('crop')['x'], math.floor(c['x'] * 1000 / W0 + 0.5))
        self.assertLessEqual(self.n('crop')['x'] + self.n('crop')['w'], 1000)


# ---------------------------------------------------------------------------------------------
class PcKeysTest(Note):
    """The page as a PC sees it, on any machine: Ctrl is ⌘."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ctx.add_init_script(PC_PAGE)

    def test_ctrl_c_copies_and_the_windows_key_does_not(self):
        self.assertFalse(self.ev("async () => (await import(new URL('keys.js', location.href))).MAC"))
        self.draw('box')
        self.write((600, 350), 'words')
        self.tool('select')
        self.click(EDGE)
        self.ev('() => navigator.clipboard.writeText("before")')
        self.ev('''() => { window.taken = []; addEventListener('keydown', (e) => { if (e.key === 'c') taken.push(e.defaultPrevented); }); }''')
        self.key('Meta+c')
        self.key('Control+c')
        self.assertEqual(self.ev('() => taken'), [False, True], 'the Windows key is not Ctrl')
        self.until('(w) => document.querySelector("#annotate .amsg").textContent === w', COPIED)
        self.assertEqual((self.ev(CLIP_PNG, [])['w']), self.W)
        self.click((605, 358))
        self.assertEqual(self.n('sel'), 1)
        self.key('Control+c')
        self.until('() => navigator.clipboard.readText().then((t) => t === "words")')

    def test_ctrl_z_undoes_and_the_windows_key_does_not(self):
        self.draw('line')
        self.key('Meta+z')
        self.assertEqual(len(self.marks()), 1)
        self.key('Control+z')
        self.assertEqual(self.marks(), [])


if __name__ == '__main__':
    unittest.main()

