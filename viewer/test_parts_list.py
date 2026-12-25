"""Browser tests for the parts list (parts.js), how view.json shapes it, and live reloads of view.json
and the STL files.

Run from this folder (needs uv):

    uv run -q --no-project --with playwright==1.61.0 python -m unittest test_parts_list

Builds on test_viewer.py: its Project, Base, LOADED and HELPERS. Classes that change no files share one
open page and put the page back at the start of each test; classes that change files get a project
of their own for each test.
"""
import json
import os
import re
import struct
import zlib
import unittest

import test_viewer as tv
from test_viewer import Base, LOADED, HELPERS, WIDE, PLATE, POST, BAR, HOOK, stl_box


def setUpModule():
    tv.setUpModule()


def tearDownModule():
    tv.tearDownModule()


# The sample's parts: (name, path, row index, box as x0, y0, z0, x1, y1, z1).
LEAVES = [(PLATE, PLATE, 0, (-40, -25, 0, 40, 25, 6)), (POST, POST, 1, (-28, -8, 6, -12, 8, 50)),
          (BAR, 'Arm / Bar', 3, (-20, -5, 38, 30, 5, 46)), (HOOK, 'Arm / Hook', 4, (24, -5, 22, 30, 5, 38))]
ARM_BOX = (-20, -5, 22, 30, 5, 46)
PATHS = [p for _, p, _, _ in LEAVES]
PALETTE = ['rgb(185, 190, 196)', 'rgb(111, 143, 179)', 'rgb(217, 164, 65)', 'rgb(127, 166, 106)',
           'rgb(167, 123, 176)', 'rgb(199, 123, 92)']
TITLE = {'shown': 'Shown. Click: see-through.', 'ghost': 'See-through. Click: hidden.',
         'hidden': 'Hidden. Click: shown.', 'mixed': 'Some shown. Click: shown.'}
NEXT = {'shown': 'ghost', 'ghost': 'hidden', 'hidden': 'shown', 'mixed': 'shown'}

# A part's look in the view: [visible, transparent, face opacity, edge opacity].
LOOK = '''(p) => { const o = viewer.parts.leaves.get(p).obj; if (!o) return null;
  const [m, e] = o.children; return [o.visible, m.material.transparent, m.material.opacity, e.material.opacity]; }'''
CALM = {'shown': [True, False, 1, 0.55], 'ghost': [True, True, 0.2, 0.18]}     # with no row hovered
FADED = [True, True, 0.25, 0.15]                                             # another row hovered

# Puts the page back as it was when it loaded: states, folds, no hover, the view fitted from one side.
RESET = '''(init) => { const p = viewer.parts, v = viewer.view;
  clearTimeout(p.peekWait);
  p.hotSet = null; p.hotRow = null; p.justHid = null; p.mouse = null;
  p.folded = new Set(init.folded);
  for (const l of p.leaves.values()) {
    l.state = init.states[l.path];
    if (!init.loaded.includes(l.path) && l.obj) { p.drop(l); l.loadedV = l.meshV = null; }   // unload what a test loaded
  }
  for (const l of p.leaves.values()) { p.paint(l); p.load(l); }
  p.trace(null); p.draw(); v.partsChanged();
  const list = document.getElementById('parts'), all = document.getElementById('fold-all');
  list.hidden = false; all.textContent = '▾'; all.title = 'Fold the list';
  v.stopLook(); v.setLook(new T.V(1, -1.2, 0.9), false);
  getSelection().removeAllRanges();
  return true; }'''
INIT = '''() => ({ folded: [...viewer.parts.folded],
  loaded: [...viewer.parts.leaves.values()].filter((l) => l.obj).map((l) => l.path),
  states: Object.fromEntries([...viewer.parts.leaves.values()].map((l) => [l.path, l.state])) })'''
SET_STATES = '''(s) => { const p = viewer.parts;
  for (const [path, st] of Object.entries(s)) { const l = p.leaves.get(path); l.state = st; p.paint(l); p.load(l); }
  p.justHid = null; p.draw(); }'''
VIEW = '() => [...viewer.view.target.toArray(), viewer.view.half, viewer.view.look ? 1 : 0]'


def slug(s):
    return ''.join(c if c.isalnum() else '_' for c in s.lower()).strip('_')


def fit_of(box, right, up, aspect):
    """Where a fit puts the view's middle, and its half height: view3d.js lookAt, with its 1.15 margin."""
    c = [(box[i] + box[i + 3]) / 2 for i in range(3)]
    w = h = 0
    for i in range(8):
        p = [(box[3] if i & 1 else box[0]) - c[0], (box[4] if i & 2 else box[1]) - c[1], (box[5] if i & 4 else box[2]) - c[2]]
        w = max(w, abs(sum(a * b for a, b in zip(p, right))))
        h = max(h, abs(sum(a * b for a, b in zip(p, up))))
    return c, max(h, w / aspect, 1) * 1.15


def sample_view(project):
    return json.loads((project.dir / 'view.json').read_text())


class ListBase(Base):
    """Helpers for the list."""

    def at(self, path):
        """The row of this path, found by its data-path (names can hold any character)."""
        i = self.ev('(p) => [...document.querySelectorAll("#parts .row")].findIndex((r) => r.dataset.path === p)', path)
        self.assertGreaterEqual(i, 0, 'no row for %r' % path)
        return self.page.locator('#parts .row').nth(i)

    def off(self):
        self.page.mouse.move(1000, 30)          # off the list: a row under the mouse fades the other parts

    def look(self, path):
        return self.ev(LOOK, path)

    def eyes(self):
        return [r['eye'] for r in self.rows()]

    def names(self):
        return [r['name'] for r in self.rows()]

    def paths(self):
        return self.ev('() => [...document.querySelectorAll("#parts .row")].map((r) => r.dataset.path)')

    def states(self, paths):
        return self.ev('(ps) => ps.map((p) => viewer.parts.leaves.get(p).state)', paths)

    def set_states(self, states):
        self.ev(SET_STATES, states)

    def view_now(self):
        return self.ev(VIEW)

    def assert_fitted_to(self, box):
        self.wait_look()
        s = self.state()
        aspect = self.ev('() => viewer.view.width / viewer.view.height')
        c, half = fit_of(box, s['right'], s['up'], aspect)
        self.assertNear(s['target'], c, 1e-3)
        self.assertNear(s['half'], half, 1e-3)

    def edit_view(self, change):
        data = sample_view(self.project)
        change(data)
        self.project.touch('view.json', json.dumps(data))


class SharedPage(ListBase):
    """One page for the whole class, put back as it loaded at the start of each test."""
    view_json = None                     # a view.json of the class's own, written before the page opens

    @classmethod
    def prepare(cls, project):
        if cls.view_json is not None:
            (project.dir / 'view.json').write_text(json.dumps(cls.view_json))

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.prepare(cls.shared)
        cls.errs = []
        page = cls.ctx.new_page()
        page.set_viewport_size(WIDE)
        page.on('pageerror', lambda e: cls.errs.append(str(e)))
        page.goto(cls.shared.url)
        page.wait_for_function(LOADED, timeout=30000)
        page.evaluate(HELPERS)
        cls.spage = page
        cls.init = page.evaluate(INIT)

    @classmethod
    def tearDownClass(cls):
        cls.spage.close()
        super().tearDownClass()

    def setUp(self):
        self.project = self.shared
        self.errors = self.errs
        del self.errors[:]
        self.page = self.spage
        self.off()
        self.ev(RESET, self.init)

    def tearDown(self):
        self.assertEqual(self.errors, [], 'errors in the page')


# =============================================================================================
class SampleListTest(SharedPage):
    """The sample project's list: rows, eyes, folding, double-click, hover."""

    def test_title_and_tab(self):
        self.assertEqual(self.page.title(), 'Sample: a plate with a post and an arm · viewer')
        self.assertEqual(self.page.inner_text('#title'), 'Sample: a plate with a post and an arm')
        self.assertEqual(self.page.get_attribute('#title', 'title'), 'Sample: a plate with a post and an arm')

    def test_params_are_not_on_the_page(self):
        text = self.page.inner_text('body')
        for word in ('post_height', 'arm_length'):
            self.assertNotIn(word, text)

    def test_row_order_and_paths(self):
        self.assertEqual(self.names(), [PLATE, POST, 'Arm (2)', BAR, HOOK])
        self.assertEqual(self.paths(), [PLATE, POST, 'Arm', 'Arm / Bar', 'Arm / Hook'])

    def test_single_click_on_a_name_changes_nothing(self):
        before = (self.rows(), self.view_now())
        self.at('Arm / Bar').locator('.name').click()
        self.off()
        self.assertEqual((self.rows(), self.view_now()), before)

    def test_double_click_selects_no_text(self):
        for path in ('Arm', PLATE, 'Arm / Hook'):
            self.at(path).locator('.name').dblclick()
            self.assertEqual(self.ev('() => getSelection().toString()'), '', path)
            self.wait_look()

    def test_double_click_a_part_hidden_with_its_eye_still_frames_it(self):
        self.set_states({'Arm / Bar': 'hidden'})
        self.at('Arm / Bar').locator('.name').dblclick()
        self.assert_fitted_to(LEAVES[2][3])
        self.assertEqual(self.states(['Arm / Bar']), ['hidden'], 'framing it shows nothing for good')

    def test_double_click_a_group_with_a_hidden_part_frames_all_its_parts(self):
        self.set_states({'Arm / Hook': 'hidden'})
        self.at('Arm').locator('.name').dblclick()
        self.assert_fitted_to(ARM_BOX)

    def test_double_click_a_group_with_see_through_parts(self):
        self.set_states({'Arm / Hook': 'ghost', 'Arm / Bar': 'ghost'})
        self.at('Arm').locator('.name').dblclick()
        self.assert_fitted_to(ARM_BOX)

    def test_double_click_a_folded_group_frames_its_parts(self):
        self.at('Arm').locator('.fold').click()
        self.at('Arm').locator('.name').dblclick()
        self.assert_fitted_to(ARM_BOX)

    def test_double_click_the_fold_button_neither_fits_nor_stays_folded(self):
        before = self.view_now()
        self.at('Arm').locator('.fold').dblclick()
        self.assertEqual(self.view_now(), before)
        self.assertEqual(self.at('Arm').locator('.fold').text_content(), '▾', 'folded and opened again')
        self.assertEqual(len(self.rows()), 5)

    def test_fold_and_open_the_group(self):
        fold = self.at('Arm').locator('.fold')
        self.assertEqual((fold.text_content(), fold.get_attribute('title')), ('▾', 'Fold the group'))
        fold.click()
        self.assertEqual(self.names(), [PLATE, POST, 'Arm (2)'])
        fold = self.at('Arm').locator('.fold')
        self.assertEqual((fold.text_content(), fold.get_attribute('title')), ('▸', 'Open the group'))
        fold.click()
        self.assertEqual(self.names(), [PLATE, POST, 'Arm (2)', BAR, HOOK])

    def test_folding_keeps_the_parts_states(self):
        self.set_states({'Arm / Bar': 'ghost', 'Arm / Hook': 'hidden'})
        self.at('Arm').locator('.fold').click()
        self.assertEqual(self.rows()[2]['eye'], 'mixed')
        self.at('Arm').locator('.fold').click()
        self.assertEqual(self.eyes()[3:], ['ghost', 'hidden'])
        self.assertEqual(self.states(['Arm / Bar', 'Arm / Hook']), ['ghost', 'hidden'])

    def test_folding_neither_fits_nor_changes_the_view(self):
        before = self.view_now()
        self.at('Arm').locator('.fold').click()
        self.assertEqual(self.view_now(), before)

    def test_folding_shows_and_hides_nothing_in_the_view(self):
        self.at('Arm').locator('.fold').click()
        self.off()
        self.assertEqual([self.look(p) for p in PATHS], [CALM['shown']] * 4)

    def test_eye_of_a_folded_group(self):
        self.at('Arm').locator('.fold').click()
        self.at('Arm').locator('.eye').click()
        self.assertEqual(self.states(['Arm / Bar', 'Arm / Hook']), ['ghost', 'ghost'])
        self.at('Arm').locator('.fold').click()
        self.assertEqual(self.eyes(), ['shown', 'shown', 'ghost', 'ghost', 'ghost'])

    def test_fold_all_hides_the_list_but_not_the_parts(self):
        self.page.click('#fold-all')
        self.off()
        self.assertFalse(self.page.is_visible('#parts'))
        self.assertEqual([self.look(p) for p in PATHS], [CALM['shown']] * 4)
        self.assertEqual(len(self.rows()), 5, 'the rows are kept, only hidden')

    def test_hover_a_see_through_part_shows_it_stronger(self):
        self.set_states({PLATE: 'ghost'})
        self.at(PLATE).hover()
        self.assertEqual(self.look(PLATE), [True, True, 0.45, 0.18])
        self.assertEqual(self.look(POST), FADED)

    def test_hover_a_group_with_a_see_through_part(self):
        self.set_states({'Arm / Bar': 'ghost'})
        self.at('Arm').hover()
        self.assertEqual(self.look('Arm / Bar'), [True, True, 0.45, 0.18])
        self.assertEqual(self.look('Arm / Hook'), CALM['shown'])
        self.assertEqual(self.look(PLATE), FADED)

    def test_hover_a_hidden_part_shows_it_see_through(self):
        self.set_states({POST: 'hidden'})
        self.off()
        self.assertFalse(self.look(POST)[0])
        self.at(POST).hover()
        self.assertEqual(self.look(POST), [True, True, 0.4, 0.3])
        self.off()
        self.assertFalse(self.look(POST)[0])

    def test_a_faded_see_through_part_fades_to_the_dim_value(self):
        self.set_states({PLATE: 'ghost'})
        self.at(POST).hover()
        self.assertEqual(self.look(PLATE), [True, True, 0.2, 0.15], 'see-through keeps 0.2; its edges fade')

    def test_moving_from_row_to_row_moves_the_hover(self):
        self.at(PLATE).hover()
        self.at('Arm / Hook').hover()
        self.assertEqual(self.ev('() => [viewer.parts.hotRow, [...viewer.parts.hotSet]]'), ['Arm / Hook', ['Arm / Hook']])
        self.assertEqual(self.look(PLATE), FADED)
        self.assertEqual(self.look('Arm / Hook'), CALM['shown'])

    def test_eye_click_hidden_then_mouse_stays_keeps_it_hidden(self):
        self.set_states({POST: 'ghost'})
        self.at(POST).locator('.eye').click()           # ghost -> hidden, the mouse still on the row
        self.assertEqual(self.states([POST]), ['hidden'])
        self.assertFalse(self.look(POST)[0], 'hidden a moment ago: no see-through peek under the mouse')
        self.at(PLATE).hover()
        self.at(POST).hover()                            # back on its row: now it peeks
        self.assertEqual(self.look(POST), [True, True, 0.4, 0.3])


# Each row of the sample: (path, name shown, indent, swatch, children of the row).
SAMPLE_ROWS = [(PLATE, PLATE, '0px', PALETTE[0], ['eye', 'swatch', 'name']),
               (POST, POST, '0px', PALETTE[1], ['eye', 'swatch', 'name']),
               ('Arm', 'Arm (2)', '0px', None, ['eye', 'name', 'fold']),
               ('Arm / Bar', BAR, '16px', PALETTE[2], ['eye', 'swatch', 'name']),
               ('Arm / Hook', HOOK, '16px', PALETTE[3], ['eye', 'swatch', 'name'])]
ROW_BOX = {PLATE: LEAVES[0][3], POST: LEAVES[1][3], 'Arm': ARM_BOX, 'Arm / Bar': LEAVES[2][3], 'Arm / Hook': LEAVES[3][3]}
ROW_LEAVES = {PLATE: [PLATE], POST: [POST], 'Arm': ['Arm / Bar', 'Arm / Hook'], 'Arm / Bar': ['Arm / Bar'], 'Arm / Hook': ['Arm / Hook']}


def _row_test(i, path, name, pad, swatch, kids):
    def test(self):
        r = self.rows()[i]
        self.assertEqual((r['name'], r['pad'], r['swatch'], r['kids'], r['eye'], r['eyeTitle'], r['bad']),
                         (name, pad, swatch, kids, 'shown', TITLE['shown'], None))
        row = self.at(path)
        self.assertEqual(row.locator('.name').get_attribute('title'), path, 'the tooltip is the full path')
        self.assertEqual(row.locator('.name').get_attribute('class'), 'name shown')
    return test


def _eye_test(path, start):
    def test(self):
        self.set_states({path: start})
        self.at(path).locator('.eye').click()
        self.off()
        want = NEXT[start]
        self.assertEqual(self.states([path]), [want])
        r = self.at(path)
        self.assertEqual((r.locator('.eye').get_attribute('class'), r.locator('.eye').get_attribute('title'),
                          r.locator('.name').get_attribute('class')), ('eye ' + want, TITLE[want], 'name ' + want))
        self.assertEqual(self.look(path)[0], want != 'hidden')
        if want != 'hidden':
            self.assertEqual(self.look(path), CALM[want])
        others = [p for p in PATHS if p != path]
        self.assertEqual(self.states(others), ['shown'] * 3, 'the other parts stay as they were')
        group = 'mixed' if path.startswith('Arm') and want != 'shown' else 'shown'
        self.assertEqual(self.rows()[2]['eye'], group)
    return test


# Children states of the arm before its eye is clicked: (bar, hook) -> group eye before, after.
GROUP_CASES = [(('shown', 'shown'), 'shown', 'ghost'), (('ghost', 'ghost'), 'ghost', 'hidden'),
               (('hidden', 'hidden'), 'hidden', 'shown'), (('shown', 'ghost'), 'mixed', 'shown'),
               (('shown', 'hidden'), 'mixed', 'shown'), (('ghost', 'hidden'), 'mixed', 'shown')]


def _group_eye_test(kids, before, after):
    def test(self):
        self.set_states({'Arm / Bar': kids[0], 'Arm / Hook': kids[1]})
        eye = self.at('Arm').locator('.eye')
        self.assertEqual((eye.get_attribute('class'), eye.get_attribute('title')), ('eye ' + before, TITLE[before]))
        eye.click()
        self.off()
        self.assertEqual(self.states(['Arm / Bar', 'Arm / Hook']), [after, after])
        self.assertEqual(self.eyes()[2:], [after] * 3)
        self.assertEqual(self.at('Arm').locator('.eye').get_attribute('title'), TITLE[after])
        self.assertEqual(self.states([PLATE, POST]), ['shown', 'shown'])
    return test


def _eye_no_fit_test(path):
    def test(self):
        before = self.view_now()
        self.at(path).locator('.eye').click()
        self.assertEqual(self.view_now(), before, 'no fit, no look started')
        self.assertEqual(len(self.rows()), 5, 'no fold')
        self.assertEqual(self.ev('() => getSelection().toString()'), '')
    return test


def _dblclick_test(path):
    def test(self):
        self.at(path).locator('.name').dblclick()
        self.assertEqual(self.ev('() => getSelection().toString()'), '')
        self.assert_fitted_to(ROW_BOX[path])
        self.assertEqual(self.states(PATHS), ['shown'] * 4, 'framing changes no eye')
        self.assertEqual(len(self.rows()), 5)
    return test


def _dblclick_eye_test(path):
    def test(self):
        before = self.view_now()
        self.at(path).locator('.eye').dblclick()
        self.assertEqual(self.view_now(), before, 'a double-click on the eye is two eye clicks, no fit')
        self.assertEqual(self.states(ROW_LEAVES[path]), ['hidden'] * len(ROW_LEAVES[path]))
    return test


def _hover_test(path):
    def test(self):
        self.at(path).hover()
        hot = ROW_LEAVES[path]
        self.assertEqual(self.ev('() => viewer.parts.hotRow'), path)
        for p in PATHS:
            self.assertEqual(self.look(p), CALM['shown'] if p in hot else FADED, p)
        self.off()
        self.assertIsNone(self.ev('() => viewer.parts.hotSet'))
        self.assertEqual([self.look(p) for p in PATHS], [CALM['shown']] * 4, 'all back once the mouse leaves')
    return test


for _i, (_path, _name, _pad, _sw, _kids) in enumerate(SAMPLE_ROWS):
    _s = slug(_path)
    setattr(SampleListTest, 'test_row_%d_%s' % (_i, _s), _row_test(_i, _path, _name, _pad, _sw, _kids))
    setattr(SampleListTest, 'test_eye_click_no_fit_no_fold_%s' % _s, _eye_no_fit_test(_path))
    setattr(SampleListTest, 'test_double_click_frames_%s' % _s, _dblclick_test(_path))
    setattr(SampleListTest, 'test_double_click_eye_no_fit_%s' % _s, _dblclick_eye_test(_path))
    setattr(SampleListTest, 'test_hover_fades_the_others_%s' % _s, _hover_test(_path))
for _path in PATHS:
    for _start in ('shown', 'ghost', 'hidden'):
        setattr(SampleListTest, 'test_eye_%s_from_%s' % (slug(_path), _start), _eye_test(_path, _start))
for _kids, _before, _after in GROUP_CASES:
    setattr(SampleListTest, 'test_group_eye_bar_%s_hook_%s' % _kids, _group_eye_test(_kids, _before, _after))


# =============================================================================================
UNI = 'Шестерёнка 齿轮 🚲 ñ'
HTML = '<b>bold</b> & <img src=x onerror="window.injected=1">'
LONG = 'L' + 'o' * 200 + 'ng'
ODD = 'stl/détails ø/a#b?.stl'


def leaf(name, stl='stl/plate.stl', color='#010203', **kw):
    p = {'name': name, 'stl': stl, **kw}
    if color is not None:
        p['color'] = color
    return p


CUSTOM = {'title': 'Custom <i>tree</i> & co', 'params': {'gap': 2}, 'parts': [
    {'name': 'Top', 'children': [
        {'name': 'Mid', 'children': [
            {'name': 'Low', 'children': [leaf('Deep plate', color='#112233'), leaf('Deep post', 'stl/post.stl', '#445566')]},
            leaf('Mid bar', 'stl/arm/bar.stl', '#778899')]},
        leaf('Top hook', 'stl/arm/hook.stl', '#aabbcc')]},
    leaf(UNI), leaf(HTML), leaf(LONG),
    leaf('Plain A', color=None), leaf('Plain B', color=None), leaf('Number color', color=255),
    leaf('Short hex', color='#abc'), leaf('Named red', color='red'),
    leaf('Twin', 'stl/arm/bar.stl', '#200000'), leaf('Twin', 'stl/arm/hook.stl', '#300000'),
    {'name': 'Pair', 'children': [leaf('P1', color='#400000')]},
    {'name': 'Pair', 'children': [leaf('P2', color='#500000')]},
    {'name': 'Solo', 'children': [leaf('Only', 'stl/post.stl', '#600000')]},
    leaf('Stowed', 'stl/arm/bar.stl', '#700000', hidden=True),
    leaf('Stowed too', 'stl/arm/hook.stl', '#700000', hidden=True),
    {'name': 'Spares', 'hidden': True, 'children': [leaf('Spare 1', color='#800000'), leaf('Spare 2', 'stl/post.stl', '#800000')]},
    {'name': 'Packed', 'fold': True, 'children': [leaf('In 1', color='#880000'), leaf('In 2', color='#880000')]},
    leaf('Moved', 'stl/arm/hook.stl', '#900000', at=[100, 0, 0], turn=[0, 0, 90]),
    leaf('Odd path', ODD, '#a00000'),
    {'name': 'Lost', 'children': [leaf('Gone', 'stl/nothing.stl', '#b00000')]},
]}

CUSTOM_ROWS = [('Top', 'Top (4)', '0px'), ('Top / Mid', 'Mid (3)', '16px'), ('Top / Mid / Low', 'Low (2)', '32px'),
               ('Top / Mid / Low / Deep plate', 'Deep plate', '48px'), ('Top / Mid / Low / Deep post', 'Deep post', '48px'),
               ('Top / Mid / Mid bar', 'Mid bar', '32px'), ('Top / Top hook', 'Top hook', '16px'),
               (UNI, UNI, '0px'), (HTML, HTML, '0px'), (LONG, LONG, '0px'),
               ('Plain A', 'Plain A', '0px'), ('Plain B', 'Plain B', '0px'), ('Number color', 'Number color', '0px'),
               ('Short hex', 'Short hex', '0px'), ('Named red', 'Named red', '0px'),
               ('Twin', 'Twin', '0px'), ('Twin (2)', 'Twin (2)', '0px'),
               ('Pair', 'Pair (1)', '0px'), ('Pair / P1', 'P1', '16px'),
               ('Pair (2)', 'Pair (2) (1)', '0px'), ('Pair (2) / P2', 'P2', '16px'),
               ('Solo', 'Solo (1)', '0px'), ('Solo / Only', 'Only', '16px'),
               ('Stowed', 'Stowed', '0px'), ('Stowed too', 'Stowed too', '0px'),
               ('Spares', 'Spares (2)', '0px'), ('Spares / Spare 1', 'Spare 1', '16px'), ('Spares / Spare 2', 'Spare 2', '16px'),
               ('Packed', 'Packed (2)', '0px'), ('Moved', 'Moved', '0px'), ('Odd path', 'Odd path', '0px'),
               ('Lost', 'Lost (1)', '0px'), ('Lost / Gone', 'Gone', '16px')]
DEEP = ['Top / Mid / Low / Deep plate', 'Top / Mid / Low / Deep post', 'Top / Mid / Mid bar', 'Top / Top hook']


class CustomTreeTest(SharedPage):
    """A view.json with deep groups, odd names, colors in many forms, twins, hidden and folded parts."""
    view_json = CUSTOM

    @classmethod
    def prepare(cls, project):
        (project.dir / 'stl' / 'détails ø').mkdir()
        (project.dir / ODD).write_bytes(stl_box(200, 0, 0, 210, 10, 10))
        super().prepare(project)

    def row_of(self, path):
        return self.rows()[[p for p, _, _ in CUSTOM_ROWS].index(path)]

    def test_rows_names_indents_and_paths(self):
        self.assertEqual([(r['name'], r['pad']) for r in self.rows()], [(n, pad) for _, n, pad in CUSTOM_ROWS])
        self.assertEqual(self.paths(), [p for p, _, _ in CUSTOM_ROWS])

    def test_title_shows_html_as_text(self):
        self.assertEqual(self.page.title(), 'Custom <i>tree</i> & co · viewer')
        self.assertEqual(self.page.inner_text('#title'), 'Custom <i>tree</i> & co')
        self.assertEqual(self.ev('() => document.getElementById("title").children.length'), 0)

    def test_group_names_count_the_parts_at_every_depth(self):
        self.assertEqual([self.row_of(p)['name'] for p in ('Top', 'Top / Mid', 'Top / Mid / Low')],
                         ['Top (4)', 'Mid (3)', 'Low (2)'])

    def test_fold_a_middle_group_hides_everything_under_it(self):
        self.at('Top / Mid').locator('.fold').click()
        self.assertEqual(self.paths()[:3], ['Top', 'Top / Mid', 'Top / Top hook'])
        self.at('Top / Mid').locator('.fold').click()
        self.assertEqual(self.paths()[:7], [p for p, _, _ in CUSTOM_ROWS[:7]], 'the low group kept open inside')

    def test_fold_inside_a_folded_group_is_kept(self):
        self.at('Top / Mid / Low').locator('.fold').click()
        self.at('Top').locator('.fold').click()
        self.at('Top').locator('.fold').click()
        self.assertEqual(self.paths()[:5], ['Top', 'Top / Mid', 'Top / Mid / Low', 'Top / Mid / Mid bar', 'Top / Top hook'])
        self.assertEqual(self.at('Top / Mid / Low').locator('.fold').text_content(), '▸')

    def test_top_eye_sets_every_part_at_every_depth(self):
        self.at('Top').locator('.eye').click()
        self.off()
        self.assertEqual(self.states(DEEP), ['ghost'] * 4)
        self.assertEqual(self.eyes()[:7], ['ghost'] * 7)

    def test_one_deep_part_hidden_makes_every_group_above_mixed(self):
        self.at('Top / Mid / Low / Deep post').locator('.eye').dblclick()       # shown -> ghost -> hidden
        self.off()
        self.assertEqual(self.eyes()[:7], ['mixed', 'mixed', 'mixed', 'shown', 'hidden', 'shown', 'shown'])
        self.at('Top').locator('.eye').click()
        self.assertEqual(self.states(DEEP), ['shown'] * 4, 'mixed -> all shown')

    def test_double_click_a_deep_group_frames_its_parts(self):
        self.at('Top / Mid / Low').locator('.name').dblclick()
        self.assert_fitted_to((-40, -25, 0, 40, 25, 50))           # the plate and the post

    def test_hover_a_deep_group_keeps_its_parts_and_fades_the_rest(self):
        self.at('Top / Mid').hover()
        self.assertEqual([self.look(p) for p in DEEP], [CALM['shown']] * 3 + [FADED])
        self.assertEqual(self.look(UNI), FADED)

    def test_unicode_name(self):
        r = self.row_of(UNI)
        self.assertEqual(r['name'], UNI)
        self.assertEqual(self.at(UNI).locator('.name').get_attribute('title'), UNI)
        self.assertEqual(self.look(UNI), CALM['shown'])

    def test_html_in_a_name_is_text(self):
        name = self.at(HTML).locator('.name')
        self.assertEqual(name.text_content(), HTML)
        self.assertEqual(self.ev('''(p) => [...document.querySelectorAll("#parts .row")].find((r) => r.dataset.path === p)
          .querySelectorAll("b, img").length''', HTML), 0)
        self.assertIsNone(self.ev('() => window.injected ?? null'))
        self.assertEqual(name.get_attribute('title'), HTML)

    def test_long_name_stays_in_the_panel(self):
        row = self.at(LONG)
        panel = self.page.locator('#panel').bounding_box()
        box = row.bounding_box()
        self.assertLessEqual(box['x'] + box['width'], panel['x'] + panel['width'] + 0.5)
        self.assertEqual(self.ev('() => { const p = document.getElementById("panel"); return p.scrollWidth <= p.clientWidth; }'), True,
                         'no sideways scroll')
        clipped = self.ev('''(p) => { const n = [...document.querySelectorAll("#parts .row")].find((r) => r.dataset.path === p).querySelector(".name");
          return [n.scrollWidth > n.clientWidth, getComputedStyle(n).textOverflow]; }''', LONG)
        self.assertEqual(clipped, [True, 'ellipsis'])
        eye = row.locator('.eye').bounding_box()
        self.assertGreaterEqual(eye['x'], panel['x'], 'the eye is still there to click')

    def test_parts_with_no_color_take_the_palette_in_turn(self):
        self.assertEqual([self.row_of(p)['swatch'] for p in ('Plain A', 'Plain B', 'Number color')], PALETTE[:3])

    def test_color_given_as_a_number_falls_back_to_the_palette(self):
        self.assertEqual(self.ev('() => viewer.parts.leaves.get("Number color").obj.children[0].material.color.getHexString()'),
                         'd9a441')

    def test_colors_in_hex_short_hex_and_by_name(self):
        self.assertEqual([self.row_of(p)['swatch'] for p in ('Top / Mid / Low / Deep plate', 'Short hex', 'Named red')],
                         ['rgb(17, 34, 51)', 'rgb(170, 187, 204)', 'rgb(255, 0, 0)'])
        self.assertEqual(self.ev('''() => ["Top / Mid / Low / Deep plate", "Short hex", "Named red"]
          .map((p) => viewer.parts.leaves.get(p).obj.children[0].material.color.getHex())'''), [0x112233, 0xaabbcc, 0xff0000])

    def test_twins_are_two_parts(self):
        self.assertEqual([self.row_of(p)['swatch'] for p in ('Twin', 'Twin (2)')], ['rgb(32, 0, 0)', 'rgb(48, 0, 0)'])
        self.assertEqual(self.ev('() => ["Twin", "Twin (2)"].map((p) => viewer.parts.leaves.get(p).stl)'),
                         ['stl/arm/bar.stl', 'stl/arm/hook.stl'])

    def test_twins_eyes_are_their_own(self):
        self.at('Twin (2)').locator('.eye').click()
        self.assertEqual(self.states(['Twin', 'Twin (2)']), ['shown', 'ghost'])

    def test_groups_with_the_same_name_are_two_groups(self):
        self.at('Pair (2)').locator('.eye').click()
        self.assertEqual(self.states(['Pair / P1', 'Pair (2) / P2']), ['shown', 'ghost'])
        self.at('Pair').locator('.fold').click()
        self.assertEqual(self.at('Pair (2)').locator('.fold').text_content(), '▾')

    def test_group_with_one_child(self):
        r = self.row_of('Solo')
        self.assertEqual((r['name'], r['kids'], r['fold']), ('Solo (1)', ['eye', 'name', 'fold'], '▾'))
        for _ in range(3):
            self.at('Solo').locator('.eye').click()
            self.assertEqual(self.row_of('Solo')['eye'], self.row_of('Solo / Only')['eye'], 'never mixed')

    def test_hidden_in_view_json_starts_hidden_and_unloaded(self):
        r = self.row_of('Stowed too')
        self.assertEqual((r['eye'], r['nameClass'], r['eyeTitle']), ('hidden', 'name hidden', TITLE['hidden']))
        self.assertIsNone(self.look('Stowed too'), 'not loaded until it is shown')

    def test_hidden_group_starts_with_every_part_hidden(self):
        self.assertEqual([self.row_of(p)['eye'] for p in ('Spares', 'Spares / Spare 1', 'Spares / Spare 2')], ['hidden'] * 3)

    def test_showing_a_hidden_part_loads_it(self):
        self.at('Spares').locator('.eye').click()
        self.until('() => viewer.parts.leaves.get("Spares / Spare 2").obj !== null && viewer.parts.leaves.get("Spares / Spare 1").obj !== null')
        self.off()
        self.assertEqual([self.look('Spares / Spare 1'), self.look('Spares / Spare 2')], [CALM['shown']] * 2)

    def test_hovering_an_unloaded_hidden_part_loads_it_see_through(self):
        self.at('Stowed').hover()
        self.until('() => viewer.parts.leaves.get("Stowed").obj !== null')
        self.assertEqual(self.look('Stowed'), [True, True, 0.4, 0.3])
        self.off()
        self.assertFalse(self.look('Stowed')[0])
        self.assertEqual(self.states(['Stowed']), ['hidden'])

    def test_double_click_an_unloaded_hidden_part_moves_nothing(self):
        self.assertIsNone(self.look('Stowed too'))
        before = self.view_now()
        self.at('Stowed too').locator('.name').dblclick()
        self.assertEqual(self.view_now(), before, 'nothing to frame yet')

    def test_fold_in_view_json_starts_folded(self):
        r = self.row_of('Packed')
        self.assertEqual((r['fold'], r['name']), ('▸', 'Packed (2)'))
        self.assertNotIn('Packed / In 1', self.paths())
        self.assertEqual(self.look('Packed / In 1'), CALM['shown'], 'folded parts are still drawn')

    def test_double_click_a_moved_and_turned_part_frames_where_it_is(self):
        self.at('Moved').locator('.name').dblclick()
        self.assert_fitted_to((95, 24, 22, 105, 30, 38))

    def test_file_with_odd_characters_in_its_path_loads(self):
        self.assertIsNone(self.row_of('Odd path')['bad'])
        self.at('Odd path').locator('.name').dblclick()
        self.assert_fitted_to((200, 0, 0, 210, 10, 10))

    def test_missing_file_in_a_group_marks_only_its_row(self):
        marks = {r['name']: r['bad'] for r in self.rows() if r['bad']}
        self.assertEqual(marks, {'Gone': 'File not found'})
        self.assertEqual(self.at('Lost / Gone').locator('.bad').text_content(), '!')
        self.assertEqual(self.row_of('Lost / Gone')['kids'], ['eye', 'swatch', 'name', 'bad'])


# =============================================================================================
MANY = {'title': 'Many', 'parts': [leaf('Part %d' % i, ['stl/plate.stl', 'stl/post.stl', 'stl/arm/bar.stl', 'stl/arm/hook.stl'][i % 4],
                                        None) for i in range(32, 0, -1)]
        + [{'name': 'Bin', 'children': [leaf('Bin part %d' % i, color=None) for i in range(1, 9)]}]}


class ManyPartsTest(SharedPage):
    """40 parts: 32 at the top in view.json's order, 8 in a group, none with a color."""
    view_json = MANY

    def test_order_is_view_json_order(self):
        self.assertEqual(self.names()[:32], ['Part %d' % i for i in range(32, 0, -1)])
        self.assertEqual(self.names()[32:], ['Bin (8)'] + ['Bin part %d' % i for i in range(1, 9)])

    def test_palette_cycles_through_six_colors(self):
        swatches = [r['swatch'] for r in self.rows() if r['swatch']]
        self.assertEqual(len(swatches), 40)
        self.assertEqual(swatches, [PALETTE[i % 6] for i in range(40)])

    def test_list_scrolls_and_the_last_row_works(self):
        self.assertTrue(self.ev('() => { const p = document.getElementById("parts"); return p.scrollHeight > p.clientHeight; }'))
        self.at('Bin / Bin part 8').locator('.eye').click()
        self.assertEqual(self.states(['Bin / Bin part 8']), ['ghost'])
        self.ev('() => { document.getElementById("parts").scrollTop = 0; }')

    def test_the_switch_and_the_title_stay_while_the_list_scrolls(self):
        tops = lambda: [self.page.locator(s).bounding_box()['y'] for s in ('#panel .seg', '#title', '#fold-all')]
        before = tops()
        self.at('Part 32').hover()
        self.page.mouse.wheel(0, 5000)
        self.page.wait_for_function('() => { const p = document.getElementById("parts"); return p.scrollTop > 0 && p.scrollTop + p.clientHeight >= p.scrollHeight - 1; }')
        self.assertEqual(tops(), before)
        last, panel = self.at('Bin / Bin part 8').bounding_box(), self.page.locator('#panel').bounding_box()
        self.assertLessEqual(last['y'] + last['height'], panel['y'] + panel['height'])
        self.page.locator('#fold-all').click(timeout=2000)          # in reach from the list's end
        self.assertFalse(self.page.locator('#parts').is_visible())
        self.page.locator('#fold-all').click(timeout=2000)
        self.assertTrue(self.page.locator('#parts').is_visible())
        self.ev('() => { document.getElementById("parts").scrollTop = 0; }')

    def test_every_part_loaded_once(self):
        self.assertEqual(self.ev('() => viewer.view.model.children.length'), 40)

    def test_group_eye_sets_all_eight(self):
        self.at('Bin').locator('.eye').click()
        self.assertEqual(self.states(['Bin / Bin part %d' % i for i in range(1, 9)]), ['ghost'] * 8)
        self.assertEqual(self.states(['Part 1']), ['shown'])
        self.ev('() => { document.getElementById("parts").scrollTop = 0; }')


# =============================================================================================
class ReadableNamesTest(SharedPage):
    """Names written for code read as words. The part keeps its own name in the files and the notes."""

    @classmethod
    def prepare(cls, project):
        (project.dir / 'view.json').write_text(json.dumps({'title': 'rc-truck-body', 'params': {}, 'parts': [
            {'name': 'body', 'children': [leaf('glass'), leaf('main_shell')]},
            leaf('fender_r'), leaf('fender_l'), leaf('cover_fr'), leaf('cover_rl'), leaf('hatch_r'), leaf('hatch_r'), leaf('Tail Light'),
            leaf('k2'), leaf('<b>x</b>')], 'fits': [{'parts': ['fender_r', 'k2'], 'mm': 0.2}]}))
        (project.dir / 'view-style.json').write_text(json.dumps({'k2': {'label': 'Battery <i>door</i>'}, 'body / glass': {'label': 'Windows'}}))

    def test_the_list_and_the_title_read_as_words(self):
        self.assertEqual(self.names(), ['Body (2)', 'Windows', 'Main shell', 'Right fender', 'Left fender', 'Front right cover', 'Rear left cover',
                                        'Hatch r', 'Hatch r (2)', 'Tail Light', 'Battery <i>door</i>', '<b>x</b>'])
        self.assertEqual((self.page.inner_text('#title'), self.page.title()), ('RC truck body', 'RC truck body · viewer'))

    def test_the_tooltip_adds_the_name_in_the_files_when_it_differs(self):
        tip = lambda p: self.at(p).locator('.name').get_attribute('title')
        self.assertEqual(tip('fender_r'), 'Right fender\nfender_r')
        self.assertEqual(tip('body / glass'), 'Body / Windows\nbody / glass')
        self.assertEqual(tip('Tail Light'), 'Tail Light')

    def test_a_fit_names_the_other_part_the_same_way(self):
        self.assertEqual(self.at('fender_r').locator('.note').inner_text(), 'fits Battery <i>door</i>')
        self.assertEqual(self.at('k2').locator('.note').inner_text(), 'fits Right fender')

    def test_over_the_model_the_tip_says_the_same_name_and_the_notes_keep_the_files(self):
        self.ev('() => { for (const l of viewer.parts.leaves.values()) { l.state = l.path === "body / main_shell" ? "shown" : "hidden"; viewer.parts.paint(l); } viewer.parts.draw(); }')
        x, y = self.ev('() => { const v = viewer.view, r = v.canvas.getBoundingClientRect(), b = v.bounds, p = b.getCenter(b.min.clone()).project(v.camera);'
                       ' return [r.left + (p.x + 1) / 2 * r.width, r.top + (1 - p.y) / 2 * r.height]; }')
        self.page.mouse.move(x, y)
        self.until('() => !document.getElementById("tip").hidden')
        self.assertEqual(self.page.inner_text('#tip'), 'Body / Main shell')
        self.assertEqual(self.ev('() => viewer.parts.states().shown'), ['body / main_shell'])

    def test_which_names_change_and_how(self):
        say = lambda names, labels=(): self.ev('async ([n, l]) => (await import("/words.js")).humanNames(n, l)', [names, list(labels)])
        for names, out in ((['a_b', 'a-b'], ['a_b', 'a-b']),                      # two that would read the same
                           (['lid', 'Lid'], ['lid', 'Lid']),
                           (['motor_r'], ['Motor r']),                            # r alone may mean anything
                           (['motor_r', 'motor_f'], ['Motor r', 'Motor f']),
                           (['l', 'r'], ['L', 'R']),
                           (['wheelCover', 'usb_socket', 'status_leds', 'bolt_m3x8', '2020_rail'],
                            ['Wheel cover', 'USB socket', 'Status LEDs', 'Bolt M3x8', '2020 rail']),
                           (['R_0402', 'M3-washer', 'ESP32-S3', 'Case Lid', 'case lid', '__', '2020', ''],
                            ['R 0402', 'M3-washer', 'ESP32-S3', 'Case Lid', 'case lid', '__', '2020', '']),
                           (['lid (2)', 'constructor_toString'], ['Lid (2)', 'Constructor to string'])):
            self.assertEqual(say(names), out)
        self.assertEqual(say(['a_b', 'a-b', 'c'], ['Same', 'Same']), ['Same', 'Same', 'C'], 'a label is always shown as written')


class FolderTest(SharedPage):
    """No view.json: the stl/ folder is the list."""

    @classmethod
    def prepare(cls, project):
        (project.dir / 'view.json').unlink()
        d = project.dir / 'stl'
        (d / 'arm' / 'extra').mkdir()
        (d / 'arm' / 'extra' / 'tip.stl').write_bytes(stl_box(30, -2, 40, 34, 2, 44))
        (d / 'BIG.STL').write_bytes(stl_box(50, 0, 0, 60, 10, 10))
        (d / '.dot.stl').write_bytes(stl_box(0, 0, 0, 1, 1, 1))
        (d / 'readme.txt').write_text('not a part')
        (d / 'empty').mkdir()

    def test_rows_from_the_folder(self):
        self.assertEqual([(r['name'], r['pad']) for r in self.rows()],
                         [('Arm (3)', '0px'), ('Bar', '16px'), ('Extra (1)', '16px'), ('Tip', '32px'), ('Hook', '16px'),
                          ('BIG', '0px'), ('Plate', '0px'), ('Post', '0px')])

    def test_title_is_the_folder_name(self):
        self.assertEqual(self.page.inner_text('#title'), 'Sample')
        self.assertEqual(self.page.title(), 'Sample · viewer')

    def test_subfolders_start_hidden_and_files_at_the_top_shown(self):
        self.assertEqual(self.eyes(), ['hidden'] * 5 + ['shown'] * 3)
        self.assertEqual(self.ev('() => ["arm / bar", "arm / extra / tip"].map((p) => viewer.parts.leaves.get(p).obj)'),
                         [None, None])

    def test_palette_in_folder_order(self):
        self.assertEqual([r['swatch'] for r in self.rows() if r['swatch']], PALETTE)

    def test_dot_files_other_files_and_empty_folders_left_out(self):
        self.assertEqual(sorted(self.ev('() => [...viewer.parts.leaves.keys()]')),
                         ['BIG', 'arm / bar', 'arm / extra / tip', 'arm / hook', 'plate', 'post'])

    def test_showing_a_subfolder_shows_its_folder_inside(self):
        self.at('arm').locator('.eye').click()
        self.until('() => ["arm / bar", "arm / hook", "arm / extra / tip"].every((p) => viewer.parts.leaves.get(p).obj)')
        self.assertEqual(self.eyes()[:5], ['shown'] * 5)


# =============================================================================================
class MarksTest(ListBase):
    """A part whose file won't load: the red mark and what its title says, the first time."""

    def mark_for(self, handler):
        self.open(routes=[('**/stl/plate.stl*', handler)])
        r = self.rows()[0]
        self.assertEqual(r['kids'], ['eye', 'swatch', 'name', 'bad'])
        self.assertEqual(self.at(PLATE).locator('.bad').text_content(), '!')
        self.assertIsNone(self.look(PLATE), 'no mesh')
        return r['bad']

    def test_server_error(self):
        self.assertEqual(self.mark_for(lambda r: r.fulfill(status=500, body='x')), "Can't open stl/plate.stl: error 500")

    def test_not_found(self):
        self.assertEqual(self.mark_for(lambda r: r.fulfill(status=404, body='x')), "Can't open stl/plate.stl: not found")

    def test_empty_file(self):
        self.assertEqual(self.mark_for(lambda r: r.fulfill(status=200, body=b'')), "Can't open stl/plate.stl: the file is empty")

    def test_no_triangles(self):
        bad = self.mark_for(lambda r: r.fulfill(status=200, body=b'x' * 80 + b'\0\0\0\0'))
        self.assertEqual(bad, "Can't open stl/plate.stl: no shapes in the file")

    def test_not_an_stl(self):
        bad = self.mark_for(lambda r: r.fulfill(status=200, body=b'solid x\nendsolid x\n'))
        self.assertTrue(bad.startswith("Can't open stl/plate.stl: "), bad)
        self.assertNotIn('Showing the last version', bad, 'there was no good one')

    def test_loading_note_while_the_file_comes(self):
        held = []
        self.page = page = self.ctx.new_page()
        page.on('pageerror', lambda e: self.errors.append(str(e)))
        page.route('**/stl/plate.stl*', lambda r: held.append(r))
        page.goto(self.project.url)
        page.wait_for_function('() => document.querySelectorAll("#parts .row").length === 5')
        self.wait_for(lambda: held)
        note = '() => [...document.querySelectorAll("#parts .row")[0].querySelectorAll(".note")].map((n) => n.textContent)'
        self.until('() => document.querySelector("#parts .row .note")')
        self.assertEqual(self.ev(note), ['loading…'])
        held[0].continue_()
        page.wait_for_function(LOADED, timeout=30000)
        self.assertEqual(self.ev(note), [])


# =============================================================================================
GOOD = json.loads((tv.SAMPLE / 'view.json').read_text())


def plus(part):
    d = json.loads(json.dumps(GOOD))
    d['parts'].append(part)
    return json.dumps(d)


def tweak(change):
    d = json.loads(json.dumps(GOOD))
    change(d)
    return json.dumps(d)


THREE = 'must be three numbers, such as [0, 0, 5]'
# (test name, view.json text, what the banner says after "Can't load the project: ")
BANNERS = [
    ('top_is_a_list', '[]', 'view.json needs a "parts" list with at least one part'),
    ('no_parts', '{"title": "x"}', 'view.json needs a "parts" list with at least one part'),
    ('parts_empty', '{"parts": []}', 'view.json needs a "parts" list with at least one part'),
    ('parts_not_a_list', '{"parts": {"a": 1}}', 'view.json needs a "parts" list with at least one part'),
    ('title_a_number', tweak(lambda d: d.update(title=5)), 'view.json: "title" must be text'),
    ('params_a_list', tweak(lambda d: d.update(params=[1])), 'view.json: "params" must be an object, such as {"width": 40}'),
    ('part_not_an_object', plus('Lid'), 'parts[3] needs a "name"'),
    ('part_without_name', plus({'stl': 'stl/plate.stl'}), 'parts[3] needs a "name"'),
    ('name_a_number', plus({'name': 7, 'stl': 'stl/plate.stl'}), 'parts[3] needs a "name"'),
    ('no_file', plus({'name': 'Lid'}), 'parts[3] ("Lid") needs one of "stl", "step" or "children"'),
    ('file_and_children', plus({'name': 'Lid', 'stl': 'stl/plate.stl', 'children': [{'name': 'x', 'stl': 'stl/plate.stl'}]}),
     'parts[3] ("Lid") needs one of "stl", "step" or "children"'),
    ('stl_and_step', plus({'name': 'Lid', 'stl': 'stl/plate.stl', 'step': 'a.step'}),
     'parts[3] ("Lid") needs one of "stl", "step" or "children"'),
    ('path_outside', plus({'name': 'Lid', 'stl': '../outside.stl'}), 'parts[3] ("Lid"): "../outside.stl" is not an .stl inside the project'),
    ('absolute_path', plus({'name': 'Lid', 'stl': '/tmp/x.stl'}), 'parts[3] ("Lid"): "/tmp/x.stl" is not an .stl inside the project'),
    ('not_an_stl_file', plus({'name': 'Lid', 'stl': 'view.json'}), 'parts[3] ("Lid"): "view.json" is not an .stl inside the project'),
    ('step_file_as_stl', plus({'name': 'Lid', 'stl': 'a.step'}), 'parts[3] ("Lid"): "a.step" is not an .stl inside the project'),
    ('stl_file_as_step', plus({'name': 'Lid', 'step': 'stl/plate.stl'}),
     'parts[3] ("Lid"): "stl/plate.stl" is not an .step or .stp inside the project'),
    ('stl_a_number', plus({'name': 'Lid', 'stl': 5}), 'parts[3] ("Lid"): "5" is not an .stl inside the project'),
    ('at_two_numbers', plus({'name': 'Lid', 'stl': 'stl/plate.stl', 'at': [1, 2]}), 'parts[3] ("Lid"): "at" ' + THREE),
    ('at_text', plus({'name': 'Lid', 'stl': 'stl/plate.stl', 'at': '1 2 3'}), 'parts[3] ("Lid"): "at" ' + THREE),
    ('at_true', plus({'name': 'Lid', 'stl': 'stl/plate.stl', 'at': [True, 0, 0]}), 'parts[3] ("Lid"): "at" ' + THREE),
    ('turn_text_numbers', plus({'name': 'Lid', 'stl': 'stl/plate.stl', 'turn': ['0', '0', '90']}), 'parts[3] ("Lid"): "turn" ' + THREE),
    ('at_nan', plus({'name': 'Lid', 'stl': 'stl/plate.stl', 'at': [0, 0, 0]}).replace('[0, 0, 0]', '[0, NaN, 0]'),
     'parts[3] ("Lid"): "at" ' + THREE),
    ('children_empty', plus({'name': 'Box', 'children': []}), 'parts[3] ("Box"): "children" must be a list with at least one part'),
    ('children_an_object', plus({'name': 'Box', 'children': {}}), 'parts[3] ("Box"): "children" must be a list with at least one part'),
    ('bad_part_in_a_group', tweak(lambda d: d['parts'][2]['children'][1].update(stl='../h.stl')),
     'parts[2].children[1] ("Hook"): "../h.stl" is not an .stl inside the project'),
]


class BannerTest(SharedPage):
    """A view.json the server can't use: the banner says why, and the list stays as it was."""

    def setUp(self):
        super().setUp()
        self.good()

    def good(self):
        if (self.project.dir / 'view.json').read_text() != json.dumps(GOOD):
            self.project.touch('view.json', json.dumps(GOOD))
        self.until('() => document.getElementById("banner").hidden')

    def broken(self, text):
        self.project.touch('view.json', text)
        self.until('() => !document.getElementById("banner").hidden')
        return self.page.inner_text('#banner')

    def test_invalid_json(self):
        said = self.broken('{"parts": [')
        self.assertTrue(said.startswith("Can't load the project: view.json is not valid JSON: Expecting value: line 1"), said)
        self.assertTrue(said.endswith('. Showing the last version.'), said)

    def test_link_out_of_the_project(self):
        outside = self.project.dir.parent / 'outside.stl'
        outside.write_bytes(stl_box(0, 0, 0, 1, 1, 1))
        link = self.project.dir / 'stl' / 'link.stl'
        os.symlink(outside, link)
        self.addCleanup(link.unlink)
        said = self.broken(plus({'name': 'Lid', 'stl': 'stl/link.stl'}))
        self.assertEqual(said, 'Can\'t load the project: parts[3] ("Lid"): "stl/link.stl" is not an .stl inside the project. '
                               'Showing the last version.')

    def test_states_and_folds_kept_through_a_bad_view_json(self):
        self.set_states({PLATE: 'ghost', 'Arm / Hook': 'hidden'})
        self.at('Arm').locator('.fold').click()
        self.broken('{"parts": []}')
        self.good()
        self.assertEqual(self.names(), [PLATE, POST, 'Arm (2)'])
        self.assertEqual(self.states([PLATE, 'Arm / Hook']), ['ghost', 'hidden'])

    def test_banner_goes_when_fixed(self):
        self.broken('[]')
        self.good()
        self.assertFalse(self.page.is_visible('#banner'))
        self.assertEqual(self.page.text_content('#banner'), '')


def _banner_test(text, why):
    def test(self):
        said = self.broken(text)
        self.assertEqual(said, "Can't load the project: %s. Showing the last version." % why)
        self.assertEqual(self.names(), [PLATE, POST, 'Arm (2)', BAR, HOOK], 'the last good list stays')
        self.assertEqual(self.ev('() => viewer.view.model.children.length'), 4)
    return test


for _name, _text, _why in BANNERS:
    setattr(BannerTest, 'test_' + _name, _banner_test(_text, _why))


# =============================================================================================
class LiveReloadTest(ListBase):
    """The list follows view.json and the STL files while the page is open."""
    fresh_project = True

    def uuid(self, path):
        return self.ev('(p) => viewer.parts.leaves.get(p).obj.uuid', path)

    def test_stl_changed_keeps_the_parts_state(self):
        self.open()
        self.set_states({PLATE: 'ghost'})
        old = self.uuid(PLATE)
        self.project.touch('stl/plate.stl', stl_box(-60, -25, 0, 60, 25, 6))
        self.until('(u) => viewer.parts.leaves.get("%s").obj.uuid !== u' % PLATE, old)
        self.off()
        self.assertEqual(self.look(PLATE), CALM['ghost'], 'the new mesh is see-through too')
        self.assertEqual(self.rows()[0]['eye'], 'ghost')
        self.assertNear(self.ev('() => viewer.view.bounds.max.x'), 60, 1e-3)

    def test_stl_changed_while_hidden_loads_when_shown(self):
        self.open()
        self.set_states({POST: 'hidden'})
        v0 = self.ev('() => viewer.parts.leaves.get("%s").meshV' % POST)
        self.project.touch('stl/post.stl', stl_box(-30, -10, 6, -10, 10, 60))
        self.until('(v) => viewer.parts.leaves.get("%s").v !== v' % POST, v0)
        self.page.wait_for_timeout(300)
        self.assertEqual(self.ev('() => viewer.parts.leaves.get("%s").meshV' % POST), v0, 'not loaded while hidden')
        self.at(POST).locator('.eye').click()
        self.until('(v) => viewer.parts.leaves.get("%s").meshV !== v' % POST, v0)

    def test_stl_deleted_keeps_the_old_mesh_and_marks_the_row(self):
        self.open()
        old = self.uuid(POST)
        (self.project.dir / 'stl/post.stl').unlink()
        self.until('() => T.rows()[1].bad === "File not found"')
        self.assertEqual(self.uuid(POST), old)
        self.assertEqual(self.look(POST), CALM['shown'])
        self.assertEqual([r['bad'] for r in self.rows()], [None, 'File not found', None, None, None])

    def test_new_part_and_its_file_added(self):
        self.open()
        self.project.touch('stl/cap.stl', stl_box(-10, -10, 50, 10, 10, 60))
        self.edit_view(lambda d: d['parts'].append({'name': 'Cap', 'stl': 'stl/cap.stl'}))
        self.until('() => viewer.parts.leaves.get("Cap")?.obj')
        r = self.rows()[-1]
        self.assertEqual((r['name'], r['pad'], r['swatch'], r['eye']), ('Cap', '0px', PALETTE[0], 'shown'))
        self.assertNear(self.ev('() => viewer.view.bounds.max.z'), 60, 1e-3)
        self.assertEqual(self.ev('() => viewer.view.model.children.length'), 5)

    def test_part_removed_takes_its_mesh_away(self):
        self.open()
        self.edit_view(lambda d: d['parts'].pop(1))
        self.until('() => !viewer.parts.leaves.has("%s")' % POST)
        self.assertEqual(self.names(), [PLATE, 'Arm (2)', BAR, HOOK])
        self.assertEqual(self.ev('() => viewer.view.model.children.length'), 3)

    def test_reordered_keeps_each_parts_state_and_mesh(self):
        self.open()
        self.set_states({PLATE: 'ghost', 'Arm / Bar': 'hidden'})
        ids = {p: self.uuid(p) for p in PATHS}

        def turn_around(d):
            d['parts'].reverse()
            d['parts'][0]['children'].reverse()
        self.edit_view(turn_around)
        self.until('() => T.rows()[0].name === "Arm (2)"')
        self.assertEqual(self.names(), ['Arm (2)', HOOK, BAR, POST, PLATE])
        self.assertEqual(self.eyes(), ['mixed', 'shown', 'hidden', 'shown', 'ghost'])
        self.assertEqual({p: self.uuid(p) for p in PATHS}, ids, 'nothing loaded again')

    def test_renamed_part_starts_over(self):
        self.open()
        self.set_states({PLATE: 'ghost'})
        self.edit_view(lambda d: d['parts'][0].update(name='Base plate'))
        self.until('() => viewer.parts.leaves.get("Base plate")?.obj')
        self.assertEqual(self.rows()[0]['eye'], 'shown', 'a new name is a new part')
        self.assertEqual(self.ev('() => viewer.view.model.children.length'), 4, 'the old mesh went')

    def test_part_moved_into_a_group_starts_over(self):
        self.open()
        self.set_states({POST: 'hidden'})
        self.edit_view(lambda d: d['parts'][2]['children'].append(d['parts'].pop(1)))
        self.until('() => viewer.parts.leaves.get("Arm / %s")?.obj' % POST)
        self.assertEqual(self.names(), [PLATE, 'Arm (3)', BAR, HOOK, POST])
        self.assertEqual(self.eyes()[-1], 'shown')

    def test_hidden_added_for_a_part_already_there_changes_nothing(self):
        self.open()
        self.edit_view(lambda d: d['parts'][0].update(hidden=True, color='#000001'))
        self.until('() => T.rows()[0].swatch === "rgb(0, 0, 1)"')
        self.assertEqual(self.rows()[0]['eye'], 'shown', 'the person\'s choice stays')

    def test_new_part_hidden_in_view_json_starts_hidden(self):
        self.open()
        self.edit_view(lambda d: d['parts'].append({'name': 'Spare', 'stl': 'stl/plate.stl', 'hidden': True}))
        self.until('() => viewer.parts.leaves.has("Spare")')
        self.assertEqual(self.rows()[-1]['eye'], 'hidden')
        self.assertIsNone(self.look('Spare'))

    def test_new_part_see_through_in_view_json_starts_see_through(self):
        self.open()
        self.edit_view(lambda d: d['parts'].extend([
            {'name': 'Window', 'stl': 'stl/plate.stl', 'see_through': True},
            {'name': 'Covers', 'see_through': True, 'children': [{'name': 'Lid', 'stl': 'stl/post.stl'}]},
            {'name': 'Both', 'stl': 'stl/plate.stl', 'see_through': True, 'hidden': True}]))
        self.until('() => viewer.parts.leaves.has("Both")')
        self.assertEqual([self.ev('(p) => viewer.parts.leaves.get(p).state', p) for p in ('Window', 'Covers / Lid', 'Both')],
                         ['ghost', 'ghost', 'hidden'], 'a group passes it to its parts; hidden wins')

    def test_color_change_repaints_without_loading_again(self):
        self.open()
        old = self.uuid(POST)
        self.edit_view(lambda d: d['parts'][1].update(color='#ff0000'))
        self.until('() => T.rows()[1].swatch === "rgb(255, 0, 0)"')
        self.assertEqual(self.ev('() => viewer.parts.leaves.get("%s").obj.children[0].material.color.getHex()' % POST), 0xff0000)
        self.assertEqual(self.uuid(POST), old)

    def test_at_change_moves_the_part_without_loading_again(self):
        self.open()
        old = self.uuid(PLATE)
        self.edit_view(lambda d: d['parts'][0].update(at=[0, 0, 10]))
        self.until('() => viewer.parts.leaves.get("%s").place !== null' % PLATE)
        self.assertNear(self.ev(tv.WORLD_BOX, PLATE), [-40, -25, 10, 40, 25, 16], 1e-4)
        self.assertEqual(self.uuid(PLATE), old)

    def test_fold_kept_across_a_reload(self):
        self.open()
        self.at('Arm').locator('.fold').click()
        self.edit_view(lambda d: d['parts'][1].update(color='#00ff00'))
        self.until('() => T.rows()[1].swatch === "rgb(0, 255, 0)"')
        self.assertEqual(self.names(), [PLATE, POST, 'Arm (2)'])

    def test_fold_flag_opened_by_hand_stays_open(self):
        self.edit_view(lambda d: d['parts'][2].update(fold=True))
        self.open()
        self.assertEqual(self.names(), [PLATE, POST, 'Arm (2)'])
        self.at('Arm').locator('.fold').click()
        self.edit_view(lambda d: d['parts'][2].update(fold=True, name='Arm') or d['parts'][1].update(color='#00ff00'))
        self.until('() => T.rows()[1].swatch === "rgb(0, 255, 0)"')
        self.assertEqual(self.names(), [PLATE, POST, 'Arm (2)', BAR, HOOK])

    def test_new_group_with_fold_flag_starts_folded(self):
        self.open()
        self.edit_view(lambda d: d['parts'].append({'name': 'Box', 'fold': True, 'children': [{'name': 'Lid', 'stl': 'stl/plate.stl'}]}))
        self.until('() => viewer.parts.leaves.has("Box / Lid")')
        self.assertEqual(self.names()[-1], 'Box (1)')
        self.assertEqual(self.rows()[-1]['fold'], '▸')

    def test_folded_list_stays_folded_across_a_reload(self):
        self.open()
        self.page.click('#fold-all')
        self.edit_view(lambda d: d['parts'][1].update(color='#00ff00'))
        self.until('() => T.rows()[1].swatch === "rgb(0, 255, 0)"')
        self.assertFalse(self.page.is_visible('#parts'))

    def test_title_change(self):
        self.open()
        self.edit_view(lambda d: d.update(title='New title'))
        self.until('() => document.title === "New title · viewer"')
        self.assertEqual((self.page.inner_text('#title'), self.page.get_attribute('#title', 'title')), ('New title', 'New title'))

    def test_params_change_keeps_everything(self):
        self.open()
        self.set_states({PLATE: 'ghost'})
        before = (self.rows(), {p: self.uuid(p) for p in PATHS})
        self.edit_view(lambda d: d['params'].update(post_height=45))
        self.until('() => viewer.parts.data.params.post_height === 45')
        self.assertEqual((self.rows(), {p: self.uuid(p) for p in PATHS}), before)

    def test_hover_kept_through_a_reload(self):
        self.open()
        self.at(PLATE).hover()
        self.edit_view(lambda d: d['parts'][1].update(color='#00ff00'))
        self.until('() => T.rows()[1].swatch === "rgb(0, 255, 0)"')
        self.assertEqual(self.ev('() => viewer.parts.hotRow'), PLATE)
        self.assertEqual(self.look(POST), FADED)
        self.assertEqual(self.look(PLATE), CALM['shown'])

    def test_hover_dropped_when_its_row_goes(self):
        self.open()
        self.at('Arm / Hook').hover()
        self.edit_view(lambda d: d['parts'][2]['children'].pop())
        self.until('() => !viewer.parts.leaves.has("Arm / Hook")')
        self.assertIsNone(self.ev('() => viewer.parts.hotSet'))
        self.assertEqual(self.look(PLATE), CALM['shown'])

    def test_view_json_removed_falls_back_to_the_folder(self):
        self.open()
        (self.project.dir / 'view.json').unlink()
        self.until('() => document.title === "Sample · viewer"')
        self.assertEqual(self.names(), ['Arm (2)', 'Bar', 'Hook', 'Plate', 'Post'])

    def test_a_name_like_a_twins_label_is_its_own_part(self):
        # Bug: "Box", "Box", "Box (2)" give two leaves with the path "Box (2)"; one never loads.
        self.edit_view(lambda d: d.update(parts=[{'name': 'Box', 'stl': 'stl/plate.stl'}, {'name': 'Box', 'stl': 'stl/post.stl'},
                                                 {'name': 'Box (2)', 'stl': 'stl/arm/bar.stl'}]))
        self.open()
        self.assertEqual(len(self.rows()), 3)
        self.assertEqual(self.ev('() => viewer.parts.leaves.size'), 3)
        self.assertEqual(self.ev('() => viewer.view.model.children.length'), 3)


class FolderLiveTest(ListBase):
    """No view.json: files added to and taken out of stl/ while the page is open."""
    fresh_project = True

    def setUp(self):
        super().setUp()
        (self.project.dir / 'view.json').unlink()

    def test_file_added(self):
        self.open()
        self.project.touch('stl/lid.stl', stl_box(-5, -5, 50, 5, 5, 55))
        self.until('() => viewer.parts.leaves.get("lid")?.obj')
        self.assertEqual(self.names(), ['Arm (2)', 'Bar', 'Hook', 'Lid', 'Plate', 'Post'])
        self.assertEqual(self.rows()[3]['eye'], 'shown')

    def test_file_taken_out(self):
        self.open()
        (self.project.dir / 'stl/post.stl').unlink()
        self.until('() => !viewer.parts.leaves.has("post")')
        self.assertEqual(self.names(), ['Arm (2)', 'Bar', 'Hook', 'Plate'])
        self.assertEqual(self.ev('() => viewer.view.model.children.length'), 1)

    def test_last_file_in_a_subfolder_taken_out_takes_the_group_away(self):
        self.open()
        for f in ('bar', 'hook'):
            (self.project.dir / 'stl/arm' / (f + '.stl')).unlink()
        self.until('() => !viewer.parts.leaves.has("arm / bar")')
        self.assertEqual(self.names(), ['Plate', 'Post'])


# =============================================================================================
# Decals (decals.json): test_data/decals has a tube 60 mm long and 20 mm across, laid along x
# (turn [0, 90, 0], at [0, 0, 10]), a 2 mm plate beside it, a "10" on the tube's front with a mirror
# copy on its back, and a "10" on the plate's top.
DECALS_DIR = tv.HERE / 'test_data' / 'decals'
TEN, TEN_BACK, PLATE_TEN = 'Decals / Ten', 'Decals / Ten (mirror)', 'Decals / Plate ten'
DIM = 0.25                               # parts.js: every other part while a row is hovered
# Laid, or can't be yet; and the list drawn (it is drawn once, before the next frame).
BUILT = '() => [...viewer.parts.decals.values()].every((d) => d.obj || d.error || !viewer.parts.leaves.get(d.part)?.obj) && !viewer.parts.drawWait'
# A decal as drawn: its triangles, whether it shows, its opacity, its row's error.
DECAL = '''(p) => { const d = viewer.parts.decals.get(p);
  const shows = !!d.obj && d.obj.visible && d.obj.parent.visible && !!d.obj.parent.parent;
  return { tris: d.obj ? d.obj.geometry.attributes.position.count / 3 : 0, shows, opacity: d.obj?.material.opacity ?? null,
    error: d.error, state: d.state }; }'''
# The smallest dot of a decal's faces with its normal, both in the view (after its part's turn);
# and the lowest and highest z of its faces.
FACING = '''([p, n]) => { const o = viewer.parts.decals.get(p).obj; o.updateWorldMatrix(true, false);
  const want = new T.V(...n).applyMatrix4(new T.M().extractRotation(o.matrixWorld)).normalize();
  const pos = o.geometry.attributes.position, a = new T.V(), b = new T.V(), c = new T.V();
  let low = 1, zmin = Infinity, zmax = -Infinity;
  for (let i = 0; i < pos.count; i += 3) {
    a.fromBufferAttribute(pos, i).applyMatrix4(o.matrixWorld); b.fromBufferAttribute(pos, i + 1).applyMatrix4(o.matrixWorld);
    c.fromBufferAttribute(pos, i + 2).applyMatrix4(o.matrixWorld);
    low = Math.min(low, b.clone().sub(a).cross(c.clone().sub(a)).normalize().dot(want));
    zmin = Math.min(zmin, a.z, b.z, c.z); zmax = Math.max(zmax, a.z, b.z, c.z);
  }
  return { low, zmin, zmax }; }'''


def on_tube(x, z, side=-1):
    """The point on the tube's skin at x and height z, on its front (side -1) or back (+1)."""
    return [x, side * (100 - (z - 10) ** 2) ** 0.5, z]


def white(c):
    return min(c) > 225                  # the decal's white reads 241-245; the bare tube 191-200


def png(w, h, rgb):
    """A plain w × h PNG of one colour."""
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    rows = b''.join(b'\0' + bytes(rgb) * w for _ in range(h))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))


def blue(c):
    return c[2] > c[0] + 50


class DecalsBase(ListBase):
    source = DECALS_DIR

    def open(self, **kw):
        page = super().open(**kw)
        self.until(BUILT)
        return page

    def decal(self, path):
        return self.ev(DECAL, path)

    def look_from(self, *d):
        self.ev('(d) => viewer.view.setLook(new T.V(...d), false)', list(d))
        self.wait_look()

    def colors(self, points):
        return [self.ev('(p) => T.pixel(p)', pt) for pt in points]


class DecalsTest(DecalsBase):
    """Decals on the page: their rows, eyes and look."""

    def test_rows(self):
        self.open()
        rows = self.rows()
        self.assertEqual([r['name'] for r in rows], ['Tube', 'Plate', 'Decals (3)', 'Ten · on Tube',
                                                     'Ten (mirror) · on Tube', 'Plate ten · on Plate'])
        self.assertEqual(self.paths()[2:], ['Decals', TEN, TEN_BACK, PLATE_TEN])
        self.assertEqual(rows[3]['kids'], ['eye', 'thumb', 'name', 'note'])
        self.assertEqual(rows[3]['pad'], '16px')
        self.assertEqual(self.at(TEN).locator('.note').text_content(), 'decal')
        self.until('() => [...document.querySelectorAll("#parts .thumb")].every((i) => i.complete && i.naturalWidth > 0)')
        # A decal that fits its picture says only its path: no stretch warning, nothing else.
        self.assertEqual(self.at(TEN).locator('.name').get_attribute('title'), TEN)

    def test_decals_with_the_same_picture_and_size_share_one_texture(self):
        self.open()
        same, other, kept, width = self.ev('''([a, b, c]) => { const d = (p) => viewer.parts.decals.get(p).tex;
          return [d(a) === d(b) && d(a).users === 2, d(a) !== d(c), viewer.parts.pictures.size, d(a).texture.image.width]; }''',
                                           [TEN, TEN_BACK, PLATE_TEN])
        self.assertEqual([same, other, kept], [True, True, 2])
        self.assertEqual(width, 256, '8 px a mm, at least 256')

    def test_decals_take_only_faces_that_face_out(self):
        self.open()
        for path, normal in ((TEN, (0, -1, 0)), (TEN_BACK, (0, 1, 0)), (PLATE_TEN, (0, 0, 1))):
            self.assertGreater(self.decal(path)['tris'], 0, path)
            self.assertGreater(self.ev(FACING, [path, list(normal)])['low'], 0.15, path)
        z = self.ev(FACING, [PLATE_TEN, [0, 0, 1]])
        self.assertNear([z['zmin'], z['zmax']], [2, 2], 1e-3, "on the plate's top, none on its back")

    def test_ten_reads_on_the_turned_tube_from_both_sides(self):
        # The "1" has its flag top left: white at the flag, blue below it; the "0"'s hole is blue.
        # Along the tube (x) on the front: flag 26.2, stem 28, ring 30.8, hole 32.8; the back reads the other way.
        self.open()
        self.look_from(0, -1, 0)
        flag, under, stem, ring, hole = self.colors([on_tube(26.2, 12.2), on_tube(26.2, 7.8), on_tube(28, 10),
                                                     on_tube(30.8, 10), on_tube(32.8, 10)])
        self.assertTrue(white(flag) and white(stem) and white(ring), (flag, stem, ring))
        self.assertTrue(blue(under) and blue(hole), (under, hole))
        self.look_from(0, 1, 0)
        flag, under, stem, ring, hole = self.colors([on_tube(33.8, 12.2, 1), on_tube(33.8, 7.8, 1), on_tube(32, 10, 1),
                                                     on_tube(29.2, 10, 1), on_tube(27.2, 10, 1)])
        self.assertTrue(white(flag) and white(stem) and white(ring), ('mirror', flag, stem, ring))
        self.assertTrue(blue(under) and blue(hole), ('mirror', under, hole))

    def test_the_decal_reaches_the_rim_of_its_disc_and_reads_from_a_slant(self):
        # 6 mm above and below the axis the skin turns 37° from the decal's normal: the disc is blue there.
        self.open()
        self.look_from(0, -1, 0)
        top, bottom = self.colors([on_tube(30, 16), on_tube(30, 4)])
        self.assertTrue(blue(top) and blue(bottom), (top, bottom))
        self.look_from(0, -1, 0.6)
        flag, stem, hole, top = self.colors([on_tube(26.2, 12.2), on_tube(28, 10), on_tube(32.8, 10), on_tube(30, 16)])
        self.assertTrue(white(flag) and white(stem), ('slant', flag, stem))
        self.assertTrue(blue(hole) and blue(top), ('slant', hole, top))
        # The decal lies on the skin itself: it is drawn pulled toward the eye, and leaves the depth alone,
        # or it fights the skin. (The samples above don't show that fight on this machine's renderer.)
        self.assertEqual(self.ev('''(p) => { const m = viewer.parts.decals.get(p).obj.material;
          return [m.polygonOffset, m.polygonOffsetFactor < 0, m.depthWrite, m.transparent]; }''', TEN), [True, True, False, True])

    def test_its_eye_hides_it(self):
        self.open()
        eye = self.at(TEN).locator('.eye')
        eye.click()
        self.off()
        self.assertEqual([self.decal(TEN)['state'], self.decal(TEN)['opacity']], ['ghost', 0.2])
        eye.click()
        self.off()
        self.assertFalse(self.decal(TEN)['shows'])
        self.assertTrue(self.decal(TEN_BACK)['shows'])
        self.assertEqual(self.look('Tube')[:3], [True, False, 1], 'the part stays')

    def test_hiding_the_part_hides_its_decals_and_greys_their_rows(self):
        self.open()
        self.at('Tube').locator('.eye').click()
        self.at('Tube').locator('.eye').click()
        self.off()
        for path in (TEN, TEN_BACK):
            self.assertFalse(self.decal(path)['shows'], path)
            self.assertEqual(self.decal(path)['state'], 'shown', path)
        rows = {r['name']: r for r in self.rows()}
        self.assertEqual([rows['Ten · on Tube']['nameClass'], rows['Ten · on Tube']['eye']], ['name shown hidden', 'shown'])
        self.assertIn('Tube is hidden', self.at(TEN).locator('.name').get_attribute('title'))
        self.assertEqual(rows['Plate ten · on Plate']['nameClass'], 'name shown')
        self.assertTrue(self.decal(PLATE_TEN)['shows'])

    def test_the_groups_eye_hides_them_all(self):
        self.open()
        eye = self.at('Decals').locator('.eye')
        eye.click()
        eye.click()
        self.off()
        self.assertEqual([self.decal(p)['shows'] for p in (TEN, TEN_BACK, PLATE_TEN)], [False] * 3)
        self.assertTrue(self.look('Tube')[0])
        self.at('Decals').locator('.eye').click()
        self.off()
        self.assertEqual([self.decal(p)['shows'] for p in (TEN, TEN_BACK, PLATE_TEN)], [True] * 3)

    def test_see_through_follows_the_part(self):
        self.open()
        self.at('Tube').locator('.eye').click()
        self.off()
        self.assertEqual([self.decal(TEN)['shows'], self.decal(TEN)['opacity']], [True, 0.2])
        self.assertEqual(self.decal(PLATE_TEN)['opacity'], 1)

    def test_hovering_a_row_fades_the_other_decals(self):
        self.open()
        self.at('Plate').hover()
        self.assertEqual([self.decal(TEN)['opacity'], self.decal(PLATE_TEN)['opacity']], [DIM, 1])
        self.at(TEN).hover()
        self.assertEqual([self.decal(TEN)['opacity'], self.decal(PLATE_TEN)['opacity']], [1, DIM])

    def test_double_click_fits_the_view_to_the_decal(self):
        self.open()
        self.at(TEN).locator('.name').dblclick()
        self.wait_look()
        c = self.ev('(p) => new T.Box().setFromObject(viewer.parts.decals.get(p).obj).getCenter(new T.V()).toArray()', TEN)
        self.assertNear(self.state()['target'], c, 1e-3)

    def test_picking_still_finds_the_part(self):
        # The ray meets the tube's own mesh, not the decal on it, and the decal is no solid to pick.
        self.open()
        self.look_from(0, -1, 0)
        self.assertEqual(self.ev('(p) => T.hitAt(...T.screen(p))?.path', on_tube(30, 10)), 'Tube')
        self.assertEqual(self.ev('''([p, d]) => { const v = viewer.view, [x, y] = T.screen(p), r = v.canvas.getBoundingClientRect();
          v.hit(x - r.left, y - r.top);
          const first = v.raycaster.intersectObjects(v.solids(), false)[0].object, tube = viewer.parts.leaves.get("Tube").obj;
          return [first === tube.children[0], v.solids().includes(viewer.parts.decals.get(d).obj)]; }''', [on_tube(30, 10), TEN]),
                         [True, False])


class DecalsChangesTest(DecalsBase):
    """Decals follow decals.json, their pictures and their parts on disk."""
    fresh_project = True

    def edit(self, rel, change):
        data = json.loads((self.project.dir / rel).read_text())
        change(data)
        self.project.touch(rel, json.dumps(data))

    def test_an_edited_picture_shows_within_two_polls(self):
        self.open()
        self.look_from(0, -1, 0)
        self.assertTrue(blue(self.colors([on_tube(32.8, 10)])[0]))
        v0 = self.ev('(p) => viewer.parts.decals.get(p).v', TEN)
        self.project.touch('decals/ten.svg', (DECALS_DIR / 'decals' / 'ten.svg').read_text().replace('#1a3a8c', '#e03131'))
        # app.js polls every 2 s and takes a change once it reads it twice: two polls, then the picture.
        self.until('([p, v]) => { const d = viewer.parts.decals.get(p); return d.v !== v && d.obj && !d.job && d.key.includes(d.v); }',
                   [TEN, v0])
        red = self.colors([on_tube(32.8, 10)])[0]
        self.assertTrue(red[0] > red[2] + 50, red)

    def center(self, path):
        return self.ev('(p) => new T.Box().setFromObject(viewer.parts.decals.get(p).obj).getCenter(new T.V()).toArray()', path)

    def test_a_changed_entry_moves_its_decal(self):
        self.open()
        old, before = self.ev('(p) => viewer.parts.decals.get(p).obj.uuid', PLATE_TEN), self.center(PLATE_TEN)
        self.edit('decals.json', lambda data: data[1].__setitem__('at', [5, 0, 2]))
        self.until('([p, u]) => { const d = viewer.parts.decals.get(p); return d.obj && d.obj.uuid !== u && !d.job; }', [PLATE_TEN, old])
        self.assertNear(self.center(PLATE_TEN), [before[0] + 5] + before[1:], 1e-3)

    def test_removed_decals_leave_and_free_their_picture(self):
        self.open()
        self.ev('(p) => { window.freed = 0; viewer.parts.decals.get(p).tex.texture.addEventListener("dispose", () => freed++); }', TEN)
        decals = '() => [...viewer.parts.leaves.get("%s").obj.children].filter((c) => c.userData.decal).map((c) => c.userData.decal.path)'
        # Without its mirror, Ten keeps the picture they shared.
        self.edit('decals.json', lambda data: data[0].pop('mirror'))
        self.until('(p) => !viewer.parts.decals.has(p)', TEN_BACK)
        self.assertEqual([self.ev(decals % 'Tube'), self.ev('() => freed')], [[TEN], 0])
        self.assertEqual(self.ev('(p) => viewer.parts.decals.get(p).tex.users', TEN), 1)
        self.edit('decals.json', lambda data: data.pop(1))
        self.until('(p) => !viewer.parts.decals.has(p)', PLATE_TEN)
        self.assertEqual(self.ev(decals % 'Plate'), [])
        self.assertEqual(self.paths()[2:], ['Decals', TEN])
        # None left: the group goes, and so does the picture.
        self.project.touch('decals.json', '[]')
        self.until('() => viewer.parts.decals.size === 0 && !viewer.parts.drawWait')
        self.assertEqual(self.paths(), ['Tube', 'Plate'])
        self.assertEqual([self.ev(decals % 'Tube'), self.ev('() => freed'), self.ev('() => viewer.parts.pictures.size')], [[], 1, 0])

    def test_a_decal_moved_to_a_part_not_loaded_yet_leaves_its_old_part(self):
        self.edit('view.json', lambda v: v['parts'][1].__setitem__('hidden', True))
        self.open()
        self.assertEqual(self.decal(PLATE_TEN)['tris'], 0)
        self.edit('decals.json', lambda data: data[0].__setitem__('part', 'Plate'))
        self.until('(p) => viewer.parts.decals.get(p).part === "Plate"', TEN)
        self.until(BUILT)
        on_tube_now = '() => [...viewer.parts.leaves.get("Tube").obj.children].filter((c) => c.userData.decal).length'
        self.assertEqual([self.ev(on_tube_now), self.decal(TEN)['tris'], self.decal(TEN)['error']], [0, 0, None])
        # Shown, the plate gets it; but no face of the plate is near the tube's spot.
        self.at('Plate').locator('.eye').click()
        self.until('(p) => viewer.parts.decals.get(p).error', TEN)
        self.until(BUILT)
        self.assertEqual(self.at(TEN).locator('.bad').get_attribute('title'),
                         'No face of Plate faces out inside the decal\'s box: check its "at" and "normal"')
        self.assertTrue(self.decal(PLATE_TEN)['shows'])

    def test_a_decal_moved_to_a_part_not_loaded_yet_drops_the_old_error(self):
        self.edit('decals.json', lambda data: data[0].__setitem__('at', [0, -60, 30]))     # misses the tube
        self.edit('view.json', lambda v: v['parts'][1].__setitem__('hidden', True))
        self.open()
        self.assertIn('No face of Tube', self.at(TEN).locator('.bad').get_attribute('title'))
        self.edit('decals.json', lambda data: data[0].__setitem__('part', 'Plate'))
        self.until('(p) => viewer.parts.decals.get(p).part === "Plate"', TEN)
        self.until(BUILT)
        self.assertEqual(self.ev('(p) => viewer.parts.decals.get(p).error', TEN), None)
        self.assertEqual(self.at(TEN).locator('.bad').count(), 0)

    def test_a_decal_that_meets_no_face_says_so(self):
        self.edit('decals.json', lambda data: data[0].__setitem__('at', [0, -60, 30]))     # 50 mm in front of the tube
        self.open()
        marks = {r['name']: r['bad'] for r in self.rows() if r['bad']}
        self.assertEqual(marks, {'Ten · on Tube': 'No face of Tube faces out inside the decal\'s box: check its "at" and "normal"',
                                 'Ten (mirror) · on Tube': 'No face of Tube faces out inside the decal\'s box: check its "at" and "normal"'})
        self.assertTrue(self.decal(PLATE_TEN)['shows'])
        # In a Customizer preview the part's shape may have changed, so the row says so instead.
        self.ev("""() => { const data = structuredClone(viewer.parts.data); data.preview = true;
          data.decals = data.decals.map((e) => e.name === 'Plate ten' ? { ...e, at: [0, 0, 40] } : e); viewer.parts.apply(data); }""")
        self.until('(p) => viewer.parts.decals.get(p).error', PLATE_TEN)
        self.until(BUILT)
        self.assertEqual(self.at(PLATE_TEN).locator('.bad').get_attribute('title'),
                         'No face of Plate faces out inside the decal\'s box in the Customizer preview, which may have '
                         'changed the part\'s shape. If the saved part shows the decal, leave its "at" and "normal". '
                         'Showing the last version.')

    def test_a_picture_the_browser_cant_read_marks_its_row(self):
        self.project.touch('decals/bad.svg', b'not an svg')
        self.edit('decals.json', lambda data: data[1].__setitem__('image', 'decals/bad.svg'))
        self.open()
        marks = {r['name']: r['bad'] for r in self.rows() if r['bad']}
        self.assertEqual(marks, {'Plate ten · on Plate': "Can't open decals/bad.svg: not a picture the browser can read"})
        self.assertTrue(self.decal(TEN)['shows'] and self.decal(TEN_BACK)['shows'])

    def test_a_part_named_decals_moves_the_group_aside(self):
        self.edit('view.json', lambda v: v['parts'][1].__setitem__('name', 'Decals'))
        self.edit('decals.json', lambda data: data[1].__setitem__('part', 'Decals'))
        self.open()
        self.assertEqual(self.paths(), ['Tube', 'Decals', 'Decals (2)', 'Decals (2) / Ten', 'Decals (2) / Ten (mirror)',
                                        'Decals (2) / Plate ten'])
        self.assertEqual(self.names()[2:4], ['Decals (2) (3)', 'Ten · on Tube'])
        self.assertTrue(self.decal('Decals (2) / Plate ten')['shows'])

    def test_png_raster_size_and_stretch(self):
        self.project.touch('decals/red.png', png(20, 20, (220, 30, 30)))

        def change(data):
            data[1]['image'] = 'decals/red.png'
            data.append({'name': 'Long', 'image': 'decals/ten.svg', 'part': 'Plate', 'at': [0, 0, 2], 'normal': [0, 0, 1],
                         'up': [0, 1, 0], 'size': [300, 10]})
        self.edit('decals.json', change)
        self.open()
        self.look_from(0, 0, 1)
        red, plate = self.colors([[0, 40, 2], [15, 40, 2]])
        self.assertTrue(red[0] > red[2] + 100 and red[1] < 100, red)
        self.assertFalse(red == plate, plate)
        size = '(p) => { const i = viewer.parts.decals.get(p).tex.texture.image; return [i.width, i.height]; }'
        self.assertEqual(self.ev(size, PLATE_TEN), [256, 256])
        self.assertEqual(self.ev(size, 'Decals / Long'), [2048, 68], '8 px a mm, at most 2048')
        self.assertEqual(self.at('Decals / Long').locator('.name').get_attribute('title'),
                         'Decals / Long\nThe picture is 40 × 40 but the decal is 300 × 10 mm: it is stretched to fit')
        self.assertEqual(self.at(PLATE_TEN).locator('.name').get_attribute('title'), PLATE_TEN)

    def test_a_hostile_picture_runs_nothing_and_asks_nothing(self):
        evil = (b'<svg xmlns="http://www.w3.org/2000/svg" width="40" height="40">'
                b'<script>document.documentElement.setAttribute("data-ran", "1"); fetch("https://example.com/ran");</script>'
                b'<rect width="40" height="40" fill="#1a3a8c"/>'
                b'<image href="https://example.com/x.png" width="40" height="40"/>'
                b'<foreignObject width="40" height="40"><div xmlns="http://www.w3.org/1999/xhtml">hi</div></foreignObject>'
                b'</svg>')
        self.project.touch('decals/evil.svg', evil)
        self.edit('decals.json', lambda data: data[1].__setitem__('image', 'decals/evil.svg'))
        # A request the page's policy blocks never reaches the network, so it never reaches this route.
        left, away = [], re.compile(r'(https?|wss?)://(?!127\.)')
        self.ctx.route(away, lambda route: (left.append(route.request.url), route.abort()))
        self.addCleanup(self.ctx.unroute, away)
        self.open()
        self.look_from(0, 0, 1)
        d = self.decal(PLATE_TEN)
        self.assertTrue(d['shows'] or d['error'], d)
        # Opened on its own, the picture's script doesn't run either.
        self.page.goto(self.project.url + 'project/decals/evil.svg')
        self.assertIsNone(self.page.evaluate('() => document.documentElement.getAttribute("data-ran")'))
        self.assertEqual(left, [])

    def test_many_decals_are_listed_in_one_draw(self):
        self.open()
        self.ev('() => { const p = viewer.parts, draw = p.draw; window.draws = 0; p.draw = function () { draws++; return draw.call(this); }; }')
        self.edit('decals.json', lambda data: data.extend(dict(data[1], name='Copy %d' % i) for i in range(12)))
        self.until('() => viewer.parts.decals.size === 15')
        self.until(BUILT)
        self.assertEqual(len(self.rows()), 2 + 1 + 15)
        self.assertLessEqual(self.ev('() => draws'), 3)

    def test_a_reloaded_part_gets_its_decals_again(self):
        self.open()
        old = self.ev('(p) => viewer.parts.decals.get(p).obj.uuid', TEN)
        self.project.touch('stl/tube.stl', (self.project.dir / 'stl' / 'tube.stl').read_bytes())
        self.until('''([p, u]) => { const d = viewer.parts.decals.get(p), o = viewer.parts.leaves.get("Tube").obj;
          return d.obj && d.obj.uuid !== u && d.obj.parent === o && d.on === o.children[0]; }''', [TEN, old])
        self.assertGreater(self.decal(TEN)['tris'], 0)

    def test_a_missing_part_or_a_group_marks_only_its_row(self):
        self.edit('view.json', lambda v: v['parts'].__setitem__(1, {'name': 'Base', 'children': [v['parts'][1]]}))

        def change(data):
            data[0]['part'] = 'Nope'
            data[1]['part'] = 'Base'
            data.append({'name': 'Wide', 'image': 'decals/ten.svg', 'part': 'Base / Plate', 'at': [0, 0, 2],
                         'normal': [0, 0, 1], 'up': [0, 1, 0], 'size': [20, 10]})
        self.edit('decals.json', change)
        self.open()
        marks = {r['name']: r['bad'] for r in self.rows() if r['bad']}
        self.assertEqual(marks, {'Ten · on Nope': 'No part "Nope" in the parts list',
                                 'Ten (mirror) · on Nope': 'No part "Nope" in the parts list',
                                 'Plate ten · on Base': '"Base" is a group: a decal goes on one part, by its full path, such as "Base / Plate"'})
        self.assertTrue(self.decal('Decals / Wide')['shows'])
        self.assertIn('stretched', self.at('Decals / Wide').locator('.name').get_attribute('title'))
        self.assertEqual(self.decal(TEN)['tris'], 0)

    def test_a_missing_picture_marks_its_rows_until_it_comes_back(self):
        (self.project.dir / 'decals' / 'ten.svg').unlink()
        self.open()
        self.assertEqual({r['bad'] for r in self.rows()[3:]}, {'decals/ten.svg is missing'})
        self.project.touch('decals/ten.svg', (DECALS_DIR / 'decals' / 'ten.svg').read_text())
        self.until('() => [...viewer.parts.decals.values()].every((d) => d.obj && !d.error)')
        self.assertEqual([r['bad'] for r in self.rows()], [None] * 6)

    def test_a_decal_on_a_hidden_part_is_laid_when_the_part_shows(self):
        self.edit('view.json', lambda v: v['parts'][0].__setitem__('hidden', True))
        self.open()
        self.assertEqual([self.decal(TEN)['tris'], self.decal(TEN)['error']], [0, None])
        self.at('Tube').locator('.eye').click()
        self.until('(p) => viewer.parts.decals.get(p).obj', TEN)
        self.off()
        self.assertTrue(self.decal(TEN)['shows'])


if __name__ == '__main__':
    unittest.main()
