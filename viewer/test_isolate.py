"""Browser tests for Isolate, Hide, Unisolate and Unisolate All (parts.js, menu.js, app.js; R22): the right-click
menus in the parts list and the 3D view, picking rows with ⌘-click, what Isolate hides and Unisolate puts
back, the eye while isolated, a reload, a live reload, and STEP files read later.

Run from this folder (needs uv):

    uv run -q --no-project --with playwright==1.61.0 python -m unittest test_isolate
"""
import json
import unittest

import test_viewer as tv
from test_viewer import LOADED, HELPERS, PLATE, POST, BAR, HOOK, WIDE, BOARD, WORLD_BOX, step_view
from test_parts_list import SharedPage, ListBase, DecalsBase, TEN, leaf
from test_measure import Tool


def setUpModule():
    tv.setUpModule()


def tearDownModule():
    tv.tearDownModule()


ALL = [PLATE, POST, 'Arm / Bar', 'Arm / Hook']
BAR_ROW = 'Arm / Bar'
MENU = '() => [...document.querySelectorAll(".menu button")].map((b) => b.textContent)'
MENU_BOX = '''() => { const m = document.querySelector('.menu'); if (!m) return null; const r = m.getBoundingClientRect();
  return { left: r.left, top: r.top, right: r.right, bottom: r.bottom, w: innerWidth, h: innerHeight }; }'''
# Every state a part is painted with, in order, from now on.
LOG = '''() => { const p = viewer.parts; window.painted = [];
  if (!p.paint0) { p.paint0 = p.paint; p.paint = function (l) { window.painted.push([l.path, l.state]); return p.paint0.call(this, l); }; } }'''
UNLOG = '() => { const p = viewer.parts; if (p.paint0) { p.paint = p.paint0; delete p.paint0; } }'
# Every STEP file read from now on, by its row's path.
READS = '''() => { const p = viewer.parts; window.reads = [];
  if (!p.read0) { p.read0 = p.read; p.read = function (path, ...a) { window.reads.push(path); return p.read0.call(this, path, ...a); }; } }'''
MAC_PAGE = '''Object.defineProperty(Navigator.prototype, "platform", { get: () => "MacIntel" });
  Object.defineProperty(Navigator.prototype, "userAgentData", { get: () => undefined });'''
PC_PAGE = MAC_PAGE.replace('MacIntel', 'Win32')
FRAMES = '() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))'
UNISOLATE = '() => { viewer.parts.isolation = null; viewer.parts.looks.clear(); viewer.parts.picks.clear(); }'


class Menus:
    """Helpers for the menus, on any test class with a page."""

    def menu(self):
        return self.ev(MENU)

    def right_click_row(self, path):
        self.at(path).locator('.name').click(button='right')
        return self.menu()

    def right_click(self, x, y):
        self.page.mouse.click(x, y, button='right')
        return self.menu()

    def choose(self, label):
        self.page.get_by_role('menuitem', name=label, exact=True).click()
        self.assertEqual(self.menu(), [], 'a command closes the menu')
        self.page.mouse.move(1000, 30)      # off the list: a hidden row under the mouse is read and drawn faintly

    def isolate(self, path):
        self.assertIn('Isolate', self.right_click_row(path))
        self.choose('Isolate')

    def unisolate_all(self):
        self.assertIn('Unisolate All', self.right_click_row(self.paths()[0]))
        self.choose('Unisolate All')

    def all_states(self, paths=ALL):
        return dict(zip(paths, self.states(paths)))

    def iso(self):
        return self.ev('() => viewer.parts.isolation && { targets: viewer.parts.isolation.targets, changed: Object.fromEntries(viewer.parts.isolation.changed) }')

    def picked(self):
        return self.ev('() => [...document.querySelectorAll("#parts .row.picked")].map((r) => r.dataset.path)')

    def empty_spot(self):
        for x, y in ((1150, 150), (1100, 400), (700, 60)):
            if self.ev('([x, y]) => T.hitAt(x, y)', [x, y]) is None and self.ev(
                    '([x, y]) => document.elementFromPoint(x, y) === viewer.view.canvas', [x, y]):
                return x, y
        self.fail('no empty spot found')


# =============================================================================================
class IsolateTest(Menus, SharedPage):
    """The sample: Plate, Post, and the group Arm with Bar and Hook."""

    def setUp(self):
        self.page = self.spage
        self.page.keyboard.up('Control')           # what a failed test may have left
        self.page.set_viewport_size(WIDE)
        self.page.wait_for_function('(w) => innerWidth === w', arg=WIDE['width'])
        self.ev(FRAMES)
        self.page.keyboard.press('Escape')
        self.ev(UNISOLATE)
        self.ev(UNLOG)
        super().setUp()

    # ----- Isolate from the list -----
    def test_isolate_a_part_hides_every_other_part(self):
        self.isolate(POST)
        self.assertEqual(self.all_states(), {PLATE: 'hidden', POST: 'shown', 'Arm / Bar': 'hidden', 'Arm / Hook': 'hidden'})
        self.assertEqual([r['eye'] for r in self.rows()], ['hidden', 'shown', 'hidden', 'hidden', 'hidden'],
                         'the eyes say so, as in Fusion')
        self.assertEqual(self.ev('() => viewer.parts.states()')['hidden'], [PLATE, 'Arm / Bar', 'Arm / Hook'],
                         'a note saved now records what is on screen')

    def test_the_view_does_not_move(self):
        before = self.view_now()
        self.isolate(POST)
        self.assertEqual(self.view_now(), before)
        self.unisolate_all()
        self.assertEqual(self.view_now(), before)

    def test_isolate_a_group_keeps_its_parts_states(self):
        self.set_states({'Arm / Hook': 'hidden', 'Arm / Bar': 'ghost'})
        self.isolate('Arm')
        self.assertEqual(self.all_states(), {PLATE: 'hidden', POST: 'hidden', 'Arm / Bar': 'ghost', 'Arm / Hook': 'hidden'})
        self.unisolate_all()
        self.assertEqual(self.all_states(), {PLATE: 'shown', POST: 'shown', 'Arm / Bar': 'ghost', 'Arm / Hook': 'hidden'})

    def test_isolate_a_folded_group(self):
        self.set_states({'Arm / Hook': 'ghost'})
        self.at('Arm').locator('.fold').click()
        self.addCleanup(lambda: self.at('Arm').locator('.fold').click())
        self.off()
        self.assertEqual(self.paths(), [PLATE, POST, 'Arm'])
        self.isolate('Arm')
        self.assertEqual(self.all_states(), {PLATE: 'hidden', POST: 'hidden', 'Arm / Bar': 'shown', 'Arm / Hook': 'ghost'})
        self.unisolate_all()
        self.assertEqual(self.all_states(), {PLATE: 'shown', POST: 'shown', 'Arm / Bar': 'shown', 'Arm / Hook': 'ghost'})

    def test_isolate_a_part_then_fold_its_group(self):
        self.isolate('Arm / Bar')
        self.at('Arm').locator('.fold').click()
        self.off()
        self.assertEqual(self.all_states(), {PLATE: 'hidden', POST: 'hidden', 'Arm / Bar': 'shown', 'Arm / Hook': 'hidden'})
        self.assertEqual(self.right_click_row('Arm'), ['Isolate', 'Hide', 'See Through', 'Unisolate All'])

    def test_isolate_a_hidden_part_shows_it_and_unisolate_hides_it_again(self):
        self.set_states({POST: 'hidden'})
        self.isolate(POST)
        self.assertEqual(self.all_states()[POST], 'shown')
        self.unisolate_all()
        self.assertEqual(self.all_states(), {PLATE: 'shown', POST: 'hidden', 'Arm / Bar': 'shown', 'Arm / Hook': 'shown'})

    def test_isolate_a_group_with_every_part_hidden_shows_them(self):
        self.set_states({'Arm / Hook': 'hidden', 'Arm / Bar': 'hidden'})
        self.isolate('Arm')
        self.assertEqual(self.states(['Arm / Bar', 'Arm / Hook']), ['shown', 'shown'])

    def test_unisolate_restores_hidden_and_see_through_parts(self):
        self.set_states({PLATE: 'hidden', 'Arm / Hook': 'ghost'})
        self.isolate(POST)
        self.assertEqual(self.right_click_row(POST), ['Hide', 'See Through', 'Unisolate', 'Unisolate All'])
        self.choose('Unisolate')
        self.assertEqual(self.all_states(), {PLATE: 'hidden', POST: 'shown', 'Arm / Bar': 'shown', 'Arm / Hook': 'ghost'},
                         'a part hidden before stays hidden; a see-through one comes back see-through')
        self.assertIsNone(self.iso())
        self.assertEqual(self.right_click_row(POST), ['Isolate', 'Hide', 'See Through'], 'nothing to undo now')

    def test_the_eye_while_isolated_holds_over_a_redraw(self):
        self.isolate(POST)
        self.at(PLATE).locator('.eye').click()                    # hidden by Isolate → shown
        self.off()
        self.assertEqual(self.all_states()[PLATE], 'shown')
        self.ev('() => viewer.parts.apply(structuredClone(viewer.parts.data))')     # as a poll or a preview does
        self.assertEqual(self.all_states()[PLATE], 'shown')
        self.unisolate_all()
        self.assertEqual(self.all_states()[PLATE], 'shown')

    def test_the_eye_works_while_isolated_and_wins_over_unisolate(self):
        self.isolate(POST)
        eye = self.at(PLATE).locator('.eye')
        eye.click()                       # hidden → shown
        eye.click()                       # shown → see-through
        self.off()
        self.assertEqual(self.all_states()[PLATE], 'ghost')
        self.at(POST).locator('.eye').click()   # the target too: shown → see-through
        self.off()
        self.unisolate_all()
        self.assertEqual(self.all_states(), {PLATE: 'ghost', POST: 'ghost', 'Arm / Bar': 'shown', 'Arm / Hook': 'shown'})

    def test_isolate_ends_the_eyes_hold_on_the_faint_look(self):
        bar = self.at(BAR_ROW)
        bar.locator('.eye').click()
        bar.locator('.eye').click()                              # shown → see-through → hidden
        self.assertEqual(self.states([BAR_ROW]), ['hidden'])
        # The mouse stays on Bar's row: Plate's menu opened and chosen from the keyboard. Hiding
        # with the eye holds off the faint look until the mouse leaves; Isolate ends that hold.
        self.at(BAR_ROW).locator('.name').hover()
        self.assertFalse(self.ev('(p) => viewer.parts.peeks(viewer.parts.leaves.get(p))', BAR_ROW))
        self.at(PLATE).locator('.name').dispatch_event('contextmenu', {'clientX': 600, 'clientY': 300})
        self.assertEqual(self.menu(), ['Isolate', 'Hide', 'See Through'])
        self.page.keyboard.press('ArrowDown')
        self.page.keyboard.press('Enter')
        self.assertEqual(self.iso()['targets'], [PLATE])
        self.until('(p) => viewer.parts.peeks(viewer.parts.leaves.get(p))', BAR_ROW)
        self.off()

    def test_hidden_by_isolate_in_the_rows_tooltip(self):
        self.set_states({PLATE: 'hidden'})
        self.isolate(POST)
        title = lambda p: self.at(p).locator('.name').get_attribute('title')
        self.assertEqual(title('Arm / Bar'), 'Arm / Bar\nHidden by Isolate')
        self.assertEqual(title('Arm'), 'Arm\nHidden by Isolate')
        self.assertEqual(title(PLATE), PLATE, 'hidden before: not by Isolate')
        self.assertEqual(title(POST), POST)
        self.unisolate_all()
        self.set_states({PLATE: 'shown', 'Arm / Hook': 'hidden'})
        self.isolate(POST)
        self.assertEqual(title('Arm'), 'Arm', 'one part hidden before, one by Isolate: not the group')
        self.assertEqual(title('Arm / Bar'), 'Arm / Bar\nHidden by Isolate')
        self.unisolate_all()
        self.assertEqual(title('Arm / Bar'), 'Arm / Bar')

    # ----- Hide -----
    def test_hide_a_part_from_the_view(self):
        post = self.ev('() => T.screen([-20, 0, 50])')
        self.assertEqual(self.right_click(*post), ['Isolate', 'Hide', 'See Through'])
        self.choose('Hide')
        self.assertEqual(self.all_states(), {PLATE: 'shown', POST: 'hidden', 'Arm / Bar': 'shown', 'Arm / Hook': 'shown'})
        self.assertIsNone(self.iso(), 'no isolation')
        self.assertNotEqual((self.ev('([x, y]) => T.hitAt(x, y)', post) or {}).get('path'), POST, 'out of the way: the pointer goes past it')
        self.at(POST).locator('.eye').click()
        self.assertEqual(self.all_states()[POST], 'shown', 'the eye brings it back')

    def test_hide_from_the_list(self):
        self.right_click_row('Arm')
        self.choose('Hide')
        self.assertEqual(self.all_states(), {PLATE: 'shown', POST: 'shown', 'Arm / Bar': 'hidden', 'Arm / Hook': 'hidden'})
        self.assertEqual(self.right_click_row('Arm'), ['Isolate', 'Unisolate All'], 'hidden already')
        self.page.keyboard.press('Escape')
        self.set_states({'Arm / Bar': 'ghost'})
        self.assertEqual(self.right_click_row('Arm'), ['Isolate', 'Hide', 'Unisolate All'], 'one part of it still seen, see-through')
        self.choose('Hide')
        self.assertEqual(self.states(['Arm / Bar', 'Arm / Hook']), ['hidden', 'hidden'])

    def test_hide_the_picked_rows_together(self):
        for p in (POST, 'Arm / Hook'):
            self.at(p).locator('.name').click(modifiers=['ControlOrMeta'])
        self.right_click_row(POST)
        self.choose('Hide')
        self.assertEqual(self.all_states(), {PLATE: 'shown', POST: 'hidden', 'Arm / Bar': 'shown', 'Arm / Hook': 'hidden'})
        self.assertEqual(self.picked(), [])

    def test_a_part_hidden_while_isolated_stays_hidden_after(self):
        self.isolate('Arm')
        self.right_click_row('Arm / Hook')
        self.choose('Hide')
        self.assertEqual(self.iso()['targets'], ['Arm'], 'still isolated')
        self.right_click_row('Arm')
        self.choose('Unisolate')
        self.assertEqual(self.all_states(), {PLATE: 'shown', POST: 'shown', 'Arm / Bar': 'shown', 'Arm / Hook': 'hidden'})
        self.unisolate_all()
        self.assertEqual(set(self.all_states().values()), {'shown'})

    def test_unisolate_all_brings_back_what_hide_hid(self):
        before = {PLATE: 'shown', POST: 'ghost', 'Arm / Bar': 'hidden', 'Arm / Hook': 'shown'}
        self.set_states({POST: 'ghost', 'Arm / Bar': 'hidden'})
        self.assertEqual(self.right_click_row(PLATE), ['Isolate', 'Hide', 'See Through'], 'hidden with the eye: nothing to bring back')
        self.page.keyboard.press('Escape')
        for path in (POST, 'Arm'):
            self.right_click_row(path)
            self.choose('Hide')
        self.assertEqual(self.right_click(*self.empty_spot()), ['Unisolate All'], 'on empty space too')
        self.choose('Unisolate All')
        self.assertEqual(self.all_states(), before, 'see-through again, and the one hidden with the eye stays hidden')
        self.assertEqual(self.right_click_row(PLATE), ['Isolate', 'Hide', 'See Through'], 'nothing left to bring back')

    def test_unisolate_all_after_hide_and_isolate(self):
        # Hidden, then isolated away or isolated itself: one Unisolate All brings everything back.
        for target in (PLATE, POST):
            with self.subTest(target):
                self.right_click_row(POST)
                self.choose('Hide')
                self.isolate(target)
                self.unisolate_all()
                self.assertEqual(set(self.all_states().values()), {'shown'})
                self.assertEqual(self.right_click_row(PLATE), ['Isolate', 'Hide', 'See Through'])
                self.page.keyboard.press('Escape')

    def test_a_part_only_isolate_shows_goes_back_to_hidden_after_hide(self):
        self.set_states({POST: 'hidden'})
        self.isolate(POST)
        self.right_click_row(POST)
        self.choose('Hide')
        self.unisolate_all()
        self.assertEqual(self.all_states(), {PLATE: 'shown', POST: 'hidden', 'Arm / Bar': 'shown', 'Arm / Hook': 'shown'})

    def test_see_through(self):
        # From the list, on a group: only what's shown changes. From the view, one part.
        self.set_states({'Arm / Hook': 'hidden'})
        self.right_click_row('Arm')
        self.choose('See Through')
        self.assertEqual(self.all_states(), {PLATE: 'shown', POST: 'shown', 'Arm / Bar': 'ghost', 'Arm / Hook': 'hidden'})
        self.assertEqual(self.right_click_row('Arm'), ['Isolate', 'Hide', 'Unisolate All'], 'see-through already')
        self.choose('Unisolate All')
        self.assertEqual(self.all_states(), {PLATE: 'shown', POST: 'shown', 'Arm / Bar': 'shown', 'Arm / Hook': 'hidden'})
        self.right_click(*self.ev('() => T.screen([-20, 0, 50])'))
        self.choose('See Through')
        self.assertEqual(self.states([POST]), ['ghost'])
        self.assertEqual(self.right_click(*self.empty_spot()), ['Unisolate All'])

    def test_see_through_the_picked_rows(self):
        for path in (PLATE, 'Arm / Bar'):
            self.at(path).locator('.name').click(modifiers=['ControlOrMeta'])
        self.right_click_row(PLATE)
        self.choose('See Through')
        self.assertEqual(self.all_states(), {PLATE: 'ghost', POST: 'shown', 'Arm / Bar': 'ghost', 'Arm / Hook': 'shown'})

    def test_unisolate_all_goes_back_to_how_it_was_first(self):
        # Made see-through, isolated away or not, then hidden: shown again, not see-through.
        for between in (None, POST, PLATE):
            with self.subTest(between):
                self.right_click_row(POST)
                self.choose('See Through')
                if between:
                    self.isolate(between)
                if between != PLATE:
                    self.right_click_row(POST)
                    self.choose('Hide')
                self.unisolate_all()
                self.assertEqual(set(self.all_states().values()), {'shown'})
        with self.subTest('hidden, isolated, then hidden again'):
            self.right_click_row(POST)
            self.choose('Hide')
            self.isolate(POST)
            self.right_click_row(POST)
            self.choose('Hide')
            self.unisolate_all()
            self.assertEqual(set(self.all_states().values()), {'shown'})

    def test_transparent_while_isolated(self):
        # One only Isolate shows: Unisolate leaves it as the menu set it, Unisolate All puts it back to hidden.
        self.set_states({POST: 'hidden'})
        self.isolate(POST)
        self.right_click_row(POST)
        self.choose('See Through')
        self.right_click_row(POST)
        self.choose('Unisolate')
        self.assertEqual(self.all_states()[POST], 'ghost')
        self.unisolate_all()
        self.assertEqual(self.all_states(), {PLATE: 'shown', POST: 'hidden', 'Arm / Bar': 'shown', 'Arm / Hook': 'shown'})

    def test_the_menu_shows_the_eyes_pictures(self):
        eye = lambda: self.ev('(p) => { const r = [...document.querySelectorAll(".row")].find((r) => r.dataset.path === p); return r.querySelector(".eye").innerHTML; }', POST)
        pics = '() => Object.fromEntries([...document.querySelectorAll(".menu button")].map((b) => [b.textContent, b.querySelector(".pic")?.innerHTML]))'
        self.right_click_row(POST)
        seen = self.ev(pics)
        lefts = self.ev('''() => [...document.querySelectorAll(".menu button")].map((b) => { const r = document.createRange();
          r.selectNodeContents(b.lastChild); return Math.round(r.getBoundingClientRect().left); })''')
        self.assertEqual(len(set(lefts)), 1, 'the words start in line')
        self.page.keyboard.press('Escape')
        self.assertEqual(seen['Isolate'], '')
        for label, state in (('Hide', 'hidden'), ('See Through', 'ghost')):
            self.set_states({POST: state})
            self.assertEqual(seen[label], eye(), label)
        self.set_states({POST: 'shown'})
        self.right_click_row(POST)
        self.choose('Hide')
        self.right_click(*self.empty_spot())
        self.assertEqual(self.ev(pics), {'Unisolate All': None}, 'no gap in a menu with no pictures')

    def test_the_eye_wins_over_hide(self):
        self.right_click_row(POST)
        self.choose('Hide')
        eye = self.at(POST).locator('.eye')
        for state in ('shown', 'ghost', 'hidden'):
            eye.click()
            self.assertEqual(self.all_states()[POST], state)
            self.off()
            self.assertEqual(self.right_click_row(PLATE), ['Isolate', 'Hide', 'See Through'], state)
            self.page.keyboard.press('Escape')

    # ----- isolating again -----
    def test_isolate_again_replaces_and_unisolate_goes_back_to_before_the_first(self):
        self.set_states({'Arm / Hook': 'ghost'})
        self.isolate(POST)
        self.isolate('Arm')
        self.assertEqual(self.all_states(), {PLATE: 'hidden', POST: 'hidden', 'Arm / Bar': 'shown', 'Arm / Hook': 'ghost'})
        self.assertEqual(self.iso()['targets'], ['Arm'])
        self.unisolate_all()
        self.assertEqual(self.all_states(), {PLATE: 'shown', POST: 'shown', 'Arm / Bar': 'shown', 'Arm / Hook': 'ghost'})

    def test_isolate_inside_the_target_narrows_it(self):
        self.isolate('Arm')
        self.assertEqual(self.right_click_row('Arm'), ['Hide', 'See Through', 'Unisolate', 'Unisolate All'])
        self.page.keyboard.press('Escape')
        self.assertEqual(self.right_click_row('Arm / Bar'), ['Isolate', 'Hide', 'See Through', 'Unisolate', 'Unisolate All'])
        self.choose('Isolate')
        self.assertEqual(self.all_states(), {PLATE: 'hidden', POST: 'hidden', 'Arm / Bar': 'shown', 'Arm / Hook': 'hidden'})
        self.unisolate_all()
        self.assertEqual(set(self.all_states().values()), {'shown'})

    def test_isolate_again_never_shows_a_part_outside_both_for_a_moment(self):
        self.isolate(POST)
        self.ev(LOG)
        self.isolate('Arm / Bar')
        painted = self.ev('() => window.painted')
        self.assertNotIn('shown', {s for p, s in painted if p in (PLATE, 'Arm / Hook')})
        self.assertEqual(self.all_states(), {PLATE: 'hidden', POST: 'hidden', 'Arm / Bar': 'shown', 'Arm / Hook': 'hidden'})

    # ----- the list's menu -----
    def test_list_menu_items(self):
        self.assertEqual(self.right_click_row(POST), ['Isolate', 'Hide', 'See Through'])
        self.page.keyboard.press('Escape')
        self.assertEqual(self.right_click_row('Arm'), ['Isolate', 'Hide', 'See Through'])
        self.choose('Isolate')
        self.assertEqual(self.right_click_row(POST), ['Isolate', 'Unisolate All'])
        self.page.keyboard.press('Escape')
        self.assertEqual(self.right_click_row('Arm / Hook'), ['Isolate', 'Hide', 'See Through', 'Unisolate', 'Unisolate All'])
        self.page.keyboard.press('Escape')
        self.assertEqual(self.right_click_row('Arm'), ['Hide', 'See Through', 'Unisolate', 'Unisolate All'])

    def test_a_menu_closes_on_esc_a_click_outside_and_the_wheel(self):
        self.right_click_row(POST)
        self.page.keyboard.press('Escape')
        self.assertEqual(self.menu(), [])
        self.right_click_row(POST)
        self.page.mouse.click(1000, 30)
        self.assertEqual(self.menu(), [])
        self.right_click_row(POST)
        self.page.mouse.move(700, 400)
        self.page.mouse.wheel(0, 100)
        self.assertEqual(self.menu(), [])
        self.assertEqual(set(self.all_states().values()), {'shown'}, 'closing does nothing')

    def test_a_click_that_closes_a_menu_does_nothing_else(self):
        self.right_click_row(POST)
        self.at(PLATE).locator('.eye').click()
        self.assertEqual(self.menu(), [])
        self.assertEqual(self.states([PLATE]), ['shown'], 'the eye is not clicked')
        self.at(PLATE).locator('.eye').click()
        self.assertEqual(self.states([PLATE]), ['ghost'], 'the next click is')
        self.set_states({PLATE: 'shown'})
        self.right_click_row(POST)
        self.assertEqual(self.right_click_row(PLATE), ['Isolate', 'Hide', 'See Through'], 'a right-click elsewhere opens its own menu')
        self.page.keyboard.press('Escape')
        self.right_click_row(POST)
        before = self.view_now()
        self.page.mouse.dblclick(*self.ev('() => T.screen([-20, 0, 50])'))
        self.assertEqual(self.menu(), [])
        self.assertEqual(self.view_now(), before, 'nor does the double-click it starts: no fit to the part')
        self.off()

    def test_the_panels_title_offers_unisolate_all(self):
        box = self.page.locator('#title').bounding_box()
        x, y = box['x'] + 10, box['y'] + box['height'] / 2
        self.assertEqual(self.right_click(x, y), [], 'nothing to undo: no menu')
        self.isolate(POST)
        self.assertEqual(self.right_click(x, y), ['Unisolate All'])
        self.choose('Unisolate All')
        self.assertIsNone(self.iso())
        self.assertEqual(set(self.all_states().values()), {'shown'})

    def test_one_menu_item_lit_at_a_time(self):
        self.isolate(POST)
        self.right_click_row(PLATE)
        items = self.page.get_by_role('menuitem')
        items.nth(0).hover()
        self.page.keyboard.press('ArrowDown')
        lit = self.ev('() => [...document.querySelectorAll(".menu button")].map((b) => getComputedStyle(b).backgroundColor !== "rgba(0, 0, 0, 0)")')
        self.assertEqual(lit, [False, True], 'the focused item only, not the one under the pointer')
        self.page.mouse.move(1000, 30)
        self.assertEqual(self.ev('() => document.activeElement.className'), 'menu card', 'none lit once the pointer leaves')
        self.page.keyboard.press('Escape')

    def test_menu_keys(self):
        focused = lambda: self.ev('() => document.activeElement.textContent')
        self.right_click_row(POST)
        self.assertTrue(self.ev('() => document.activeElement.classList.contains("menu")'))
        self.page.keyboard.press('ArrowDown')
        self.assertEqual(focused(), 'Isolate')
        self.page.keyboard.press('Enter')
        self.assertEqual(self.menu(), [])
        self.assertEqual(self.iso()['targets'], [POST])
        self.isolate('Arm')
        self.assertEqual(self.right_click_row('Arm / Bar'), ['Isolate', 'Hide', 'See Through', 'Unisolate', 'Unisolate All'])
        self.page.keyboard.press('ArrowUp')
        self.assertEqual(focused(), 'Unisolate All', 'up from nothing: the last')
        self.page.keyboard.press('ArrowDown')
        self.assertEqual(focused(), 'Isolate', 'down from the last: the first')
        self.page.keyboard.press('ArrowUp')
        self.assertEqual(focused(), 'Unisolate All')
        self.page.keyboard.press('Tab')
        self.assertEqual(self.menu(), [])
        self.assertEqual(self.iso()['targets'], ['Arm'], 'Tab closes and does nothing')
        self.right_click_row('Arm / Bar')
        self.page.keyboard.press('Enter')
        self.assertEqual(self.iso()['targets'], ['Arm / Bar'], 'Enter with nothing focused: the first')

    def test_one_menu_at_a_time(self):
        self.right_click_row(POST)
        # A menu opened with no press outside the first, as from the keyboard's menu key.
        self.at(PLATE).locator('.name').dispatch_event('contextmenu', {'button': 2, 'clientX': 100, 'clientY': 100})
        self.assertEqual(self.ev('() => document.querySelectorAll(".menu").length'), 1)
        self.page.keyboard.press('Escape')

    def test_nothing_left_to_isolate_isolates_nothing(self):
        data = self.ev('() => viewer.parts.data')
        self.addCleanup(lambda: self.ev('(d) => viewer.parts.apply(d)', data))
        self.right_click_row(BAR_ROW)
        self.ev('''() => { const d = structuredClone(viewer.parts.data);
          const arm = d.parts.find((p) => p.name === 'Arm'); arm.children = arm.children.filter((c) => c.name !== 'Bar');
          viewer.parts.apply(d); }''')
        self.assertFalse(self.ev('() => viewer.parts.leaves.has("Arm / Bar")'))
        self.choose('Isolate')
        self.assertIsNone(self.iso(), 'its part is gone: nothing is hidden')
        self.assertEqual(set(self.states([PLATE, POST, 'Arm / Hook'])), {'shown'})

    def test_a_menu_closes_when_the_window_loses_focus_or_the_list_scrolls(self):
        self.right_click_row(POST)
        self.ev('() => dispatchEvent(new Event("blur"))')
        self.assertEqual(self.menu(), [])
        self.right_click_row(POST)
        self.ev('() => document.getElementById("parts").dispatchEvent(new Event("scroll"))')
        self.assertEqual(self.menu(), [])

    def test_an_open_menu_takes_the_keys(self):
        self.right_click_row(POST)
        self.page.keyboard.press('d')
        self.assertEqual(self.menu(), ['Isolate', 'Hide', 'See Through'], 'still open')
        self.assertFalse(self.ev('() => viewer.measure.on'))
        self.page.keyboard.press('Escape')

    def test_space_runs_the_first_command_and_a_closed_menu_gives_the_focus_back(self):
        focus = '() => document.activeElement.id'
        self.page.focus('#t-measure')
        self.ev('''(p) => [...document.querySelectorAll("#parts .row")].find((r) => r.dataset.path === p)
          .dispatchEvent(new MouseEvent("contextmenu", { clientX: 60, clientY: 200, bubbles: true, cancelable: true }))''', POST)
        self.assertEqual(self.menu(), ['Isolate', 'Hide', 'See Through'])
        self.assertNotEqual(self.ev(focus), 't-measure')
        self.page.keyboard.press('Escape')
        self.assertEqual(self.ev(focus), 't-measure')
        self.right_click_row(POST)
        self.off()                                          # no command under the mouse
        self.page.keyboard.press('Space')
        self.assertEqual((self.menu(), self.iso()['targets']), ([], [POST]))

    def test_a_menu_open_across_a_redraw_isolates_the_right_part(self):
        self.right_click_row('Arm / Bar')
        # Bar dropped and back, as a Customizer preview may do: a new part, new rows.
        data = self.ev('() => viewer.parts.data')
        self.ev('() => { window.oldBar = viewer.parts.leaves.get("Arm / Bar"); const d = structuredClone(viewer.parts.data);'
                ' const arm = d.parts.find((p) => p.name === "Arm"); arm.children = arm.children.filter((c) => c.name !== "Bar");'
                ' viewer.parts.apply(d); }')
        self.ev('(d) => viewer.parts.apply(d)', data)
        self.assertFalse(self.ev('() => viewer.parts.leaves.get("Arm / Bar") === oldBar'), 'a new part')
        self.assertEqual(self.menu(), ['Isolate', 'Hide', 'See Through'], 'still open')
        self.choose('Isolate')
        self.assertEqual(self.iso()['targets'], ['Arm / Bar'])
        self.assertEqual(self.all_states()['Arm / Bar'], 'shown')
        self.assertEqual(self.all_states()[POST], 'hidden')

    # ----- picking rows -----
    def test_command_click_picks_rows_to_isolate_together(self):
        self.at(POST).locator('.name').click(modifiers=['ControlOrMeta'])
        self.at('Arm / Hook').locator('.name').click(modifiers=['ControlOrMeta'])
        self.assertEqual(self.picked(), [POST, 'Arm / Hook'])
        self.at(PLATE).locator('.name').click(modifiers=['ControlOrMeta'])
        self.at(PLATE).locator('.name').click(modifiers=['ControlOrMeta'])       # a second click lets it go
        self.assertEqual(self.picked(), [POST, 'Arm / Hook'])
        self.at(PLATE).locator('.eye').click()                         # an eye keeps the picks
        self.at(PLATE).locator('.eye').click()
        self.at(PLATE).locator('.eye').click()
        self.assertEqual(self.picked(), [POST, 'Arm / Hook'])
        self.isolate('Arm / Hook')
        self.assertEqual(self.all_states(), {PLATE: 'hidden', POST: 'shown', 'Arm / Bar': 'hidden', 'Arm / Hook': 'shown'})
        self.assertEqual(sorted(self.iso()['targets']), sorted([POST, 'Arm / Hook']))
        self.assertEqual(self.picked(), [], 'a command lets go of the picks')
        self.assertEqual(self.right_click_row(POST), ['Isolate', 'Hide', 'See Through', 'Unisolate', 'Unisolate All'],
                         'one of several targets is not the whole isolation')
        self.page.keyboard.press('Escape')
        self.at(POST).locator('.name').click(modifiers=['ControlOrMeta'])
        self.at('Arm / Hook').locator('.name').click(modifiers=['ControlOrMeta'])
        self.assertEqual(self.right_click_row(POST), ['Hide', 'See Through', 'Unisolate', 'Unisolate All'], 'picked, they are the whole isolation')

    def test_right_click_on_a_row_not_picked_lets_go_of_the_picks(self):
        self.at(POST).locator('.name').click(modifiers=['ControlOrMeta'])
        self.at(PLATE).locator('.name').click(modifiers=['ControlOrMeta'])
        self.right_click_row(BAR_ROW)
        self.page.keyboard.press('Escape')
        self.assertEqual(self.picked(), [], 'as in Fusion: the right-click picks only its row')

    def test_a_click_in_the_list_outside_the_rows_lets_go_of_the_picks(self):
        self.at(POST).locator('.name').click(modifiers=['ControlOrMeta'])
        self.page.click('#title')
        self.assertEqual(self.picked(), [])

    def test_right_click_on_a_row_not_picked_isolates_only_it(self):
        self.at(POST).locator('.name').click(modifiers=['ControlOrMeta'])
        self.at(PLATE).locator('.name').click(modifiers=['ControlOrMeta'])
        self.isolate('Arm / Bar')
        self.assertEqual(self.iso()['targets'], ['Arm / Bar'])
        self.assertEqual(self.picked(), [])

    def test_a_plain_click_or_esc_lets_go_of_the_picks(self):
        self.at(POST).locator('.name').click(modifiers=['ControlOrMeta'])
        self.at(PLATE).locator('.name').click()
        self.assertEqual(self.picked(), [])
        self.at(POST).locator('.name').click(modifiers=['ControlOrMeta'])
        self.off()
        self.page.keyboard.press('Escape')
        self.assertEqual(self.picked(), [])

    def test_folding_a_group_lets_go_of_the_picks_in_it(self):
        self.at(POST).locator('.name').click(modifiers=['ControlOrMeta'])
        self.at(BAR_ROW).locator('.name').click(modifiers=['ControlOrMeta'])
        for _ in range(2):                              # folded, and unfolded again
            self.at('Arm').locator('.fold').click()
            self.assertEqual(self.picked(), [POST])
        self.right_click_row(POST)
        self.choose('Hide')
        self.assertEqual(self.all_states(), {PLATE: 'shown', POST: 'hidden', BAR_ROW: 'shown', 'Arm / Hook': 'shown'})

    def test_two_picks_on_a_row_are_no_double_click(self):
        before = self.view_now()
        self.at(POST).locator('.name').dblclick(modifiers=['ControlOrMeta'])
        self.assertEqual(self.picked(), [])
        self.ev(FRAMES)
        self.assertEqual(self.view_now(), before)

    def test_hide_by_hand_wins_over_unisolate(self):
        # Each way to hide what Isolate shows or hid: the eye twice, Hide on the part, Hide on its group.
        def eye():
            self.at(BAR_ROW).locator('.eye').click()     # shown
            self.at(BAR_ROW).locator('.eye').click()     # see-through
            self.at(BAR_ROW).locator('.eye').click()     # hidden
            self.off()
        def hide(row):
            self.right_click_row(row)
            self.choose('Hide')
        for name, act, end in (('eye', eye, ['hidden', 'shown']), ('part', lambda: hide(BAR_ROW), ['hidden', 'shown']),
                               ('group', lambda: hide('Arm'), ['hidden', 'hidden'])):
            with self.subTest(name):
                self.ev(UNISOLATE)
                self.set_states({p: 'shown' for p in ALL})
                self.isolate(POST)
                if name == 'eye':
                    eye()
                else:
                    self.at(BAR_ROW).locator('.eye').click()
                    self.off()
                    act()
                self.right_click_row(POST)
                self.choose('Unisolate')
                self.assertEqual(self.states([BAR_ROW, 'Arm / Hook']), end)
                self.assertEqual(self.states([PLATE]), ['shown'])

    def test_isolate_is_offered_once_something_else_shows(self):
        self.isolate(POST)
        self.at(PLATE).locator('.eye').click()
        self.off()
        self.isolate(POST)
        self.assertEqual(self.all_states(), {PLATE: 'hidden', POST: 'shown', BAR_ROW: 'hidden', 'Arm / Hook': 'hidden'})
        self.assertNotIn('Isolate', self.right_click_row(POST))

    def test_esc_with_the_picks_folded_away_goes_to_measure(self):
        self.at(BAR_ROW).locator('.name').click(modifiers=['ControlOrMeta'])
        self.addCleanup(lambda: self.ev('() => viewer.measure.on && document.getElementById("t-measure").click()'))
        self.page.click('#fold-all')                    # the rows stay in the page, off the screen
        self.addCleanup(lambda: self.page.click('#fold-all'))
        self.assertIsNone(self.ev('() => document.querySelector("#parts .row.picked").offsetParent'))
        self.off()
        self.page.keyboard.press('d')
        self.assertTrue(self.ev('() => viewer.measure.on'))
        self.page.keyboard.press('Escape')
        self.assertFalse(self.ev('() => viewer.measure.on'), 'the Esc is for what is on screen')
        self.assertEqual(self.picked(), [BAR_ROW], 'the picks stay')

    def test_esc_lets_go_of_the_picks_before_measure(self):
        self.addCleanup(lambda: self.ev('() => viewer.measure.on && document.getElementById("t-measure").click()'))
        self.at(POST).locator('.name').click(modifiers=['ControlOrMeta'])
        self.off()
        self.page.keyboard.press('d')
        self.assertTrue(self.ev('() => viewer.measure.on'))
        self.page.keyboard.press('Escape')
        self.assertEqual(self.picked(), [])
        self.assertTrue(self.ev('() => viewer.measure.on'), 'one Esc does one thing')
        self.page.keyboard.press('Escape')
        self.assertFalse(self.ev('() => viewer.measure.on'))

    def test_unisolate_lets_go_of_the_picks(self):
        self.ev('(p) => viewer.parts.isolate([p])', POST)
        self.at(POST).locator('.name').click(modifiers=['ControlOrMeta'])
        self.assertEqual(self.picked(), [POST])
        self.ev('() => viewer.parts.unisolate()')
        self.assertEqual(self.picked(), [])

    def test_a_function_key_or_a_shortcut_closes_the_menu_and_goes_on(self):
        self.ev('() => { window.keysSeen = []; window.keysHeard = (e) => keysSeen.push(e.key); addEventListener("keydown", keysHeard); }')
        self.addCleanup(lambda: self.ev('() => removeEventListener("keydown", keysHeard)'))
        for key in ({'key': 'F5'}, {'key': 'k', 'metaKey': True}, {'key': 'k', 'ctrlKey': True}):
            self.right_click_row(POST)
            # Dispatched, not pressed: a real F5 the page lets through reloads it.
            self.ev('(k) => document.body.dispatchEvent(new KeyboardEvent("keydown", { ...k, bubbles: true, cancelable: true }))', key)
            self.assertEqual(self.menu(), [], key)
        self.assertEqual(self.ev('() => keysSeen'), ['F5', 'k', 'k'], 'and the page gets the key')
        self.right_click_row(POST)
        for k in ('Meta', 'Control'):
            self.page.keyboard.down(k)
            self.page.keyboard.up(k)
        self.assertEqual(self.menu(), ['Isolate', 'Hide', 'See Through'], 'not ⌘ or Ctrl alone: Ctrl is held for a right-click on a Mac')
        self.page.keyboard.press('Escape')

    def test_no_browser_menu_over_ours_and_none_on_the_links(self):
        self.right_click_row(POST)
        self.assertTrue(self.ev('''() => { const e = new MouseEvent('contextmenu', { bubbles: true, cancelable: true });
          document.querySelector('.menu button').dispatchEvent(e); return e.defaultPrevented; }'''))
        self.page.keyboard.press('Escape')
        self.ev('(p) => viewer.parts.isolate([p])', POST)
        self.page.locator('#panel .seg a[href="/research"]').click(button='right')
        self.assertEqual(self.menu(), [], 'a link keeps the browser menu')
        self.page.click('#title', button='right')
        self.assertEqual(self.menu(), ['Unisolate All'])
        self.page.keyboard.press('Escape')
        for where, want in (('#parts .row .name', True), ('#title', True), ('#panel .seg a[href="/research"]', False)):
            self.assertEqual(self.ev('''(s) => { const e = new MouseEvent('contextmenu', { clientX: 60, clientY: 200, bubbles: true, cancelable: true });
              document.querySelector(s).dispatchEvent(e); return e.defaultPrevented; }''', where), want, where)
            self.page.keyboard.press('Escape')

    def test_esc_while_the_customizer_renders_leaves_the_picks(self):
        self.at(POST).locator('.name').click(modifiers=['ControlOrMeta'])
        self.off()
        # In one step, so no poll puts the real state back before the key.
        self.ev('''() => { const c = viewer.custom, was = c.status; c.status = { state: "rendering" };
          try { document.body.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true })); }
          finally { c.status = was; } }''')
        self.assertEqual(self.picked(), [POST], "its Esc stops the render, and one Esc does one thing")

    def test_picked_rows_are_darker_than_the_hover(self):
        self.at(POST).locator('.name').click(modifiers=['ControlOrMeta'])
        bg = lambda p: self.ev('(p) => getComputedStyle([...document.querySelectorAll("#parts .row")].find((r) => r.dataset.path === p)).backgroundColor', p)
        self.at(PLATE).hover()
        self.assertEqual(bg(PLATE), 'rgb(241, 243, 245)')
        self.assertEqual(bg(POST), 'rgb(227, 231, 235)')

    # ----- the view's menu -----
    def test_right_click_a_part_in_the_view(self):
        post = self.ev('() => T.screen([-20, 0, 50])')
        self.assertEqual(self.right_click(*post), ['Isolate', 'Hide', 'See Through'])
        self.choose('Isolate')
        self.assertEqual(self.iso()['targets'], [POST])
        self.assertEqual(self.right_click(*post), ['Hide', 'See Through', 'Unisolate All'], 'the whole isolation: nothing to isolate')
        self.page.keyboard.press('Escape')
        self.assertEqual(self.right_click(*self.empty_spot()), ['Unisolate All'])
        self.choose('Unisolate All')
        self.assertEqual(set(self.all_states().values()), {'shown'})
        self.assertEqual(self.right_click(*self.empty_spot()), [], 'empty space with nothing isolated: no menu')

    def test_right_click_a_see_through_part(self):
        self.set_states({POST: 'ghost'})
        self.assertEqual(self.right_click(*self.ev('() => T.screen([-20, 0, 50])')), ['Isolate', 'Hide'])
        self.choose('Isolate')
        self.assertEqual(self.all_states(), {PLATE: 'hidden', POST: 'ghost', 'Arm / Bar': 'hidden', 'Arm / Hook': 'hidden'})

    def test_a_right_click_may_move_under_4_px(self):
        s = self.ev('() => T.screen([-20, 0, 50])')
        for d, want in ((3, ['Isolate', 'Hide', 'See Through']), (4, [])):
            self.page.mouse.move(*s)
            self.page.mouse.down(button='right')
            self.page.mouse.move(s[0] + d, s[1])
            self.page.mouse.up(button='right')
            self.assertEqual(self.menu(), want, '%d px' % d)
            self.page.keyboard.press('Escape')
            self.off()

    def test_a_right_drag_moves_the_view_and_opens_no_menu(self):
        s = self.ev('() => T.screen([-20, 0, 50])')
        before = self.view_now()
        self.drag(s, (s[0] + 40, s[1] + 20), button='right')
        self.assertEqual(self.menu(), [])
        self.assertNotEqual(self.view_now(), before)

    def test_near_an_edge_the_menu_opens_away_from_it(self):
        w, h = self.ev('() => [innerWidth, innerHeight]')
        for x, y in ((60, 200), (w - 12, 200), (60, h - 12), (w - 12, h - 12)):
            with self.subTest(at=(x, y)):
                r = self.ev('''async ([x, y]) => { (await import('./menu.js')).openMenu(x, y, [{ label: 'One', run() {} }, { label: 'Two', run() {} }]);
                  const { left, top, right, bottom } = document.querySelector('.menu').getBoundingClientRect(); return { left, top, right, bottom }; }''', [x, y])
                self.page.keyboard.press('Escape')
                self.assertLessEqual(r['right'], x) if x > w / 2 else self.assertGreaterEqual(r['left'], x)
                self.assertLessEqual(r['bottom'], y) if y > h / 2 else self.assertGreaterEqual(r['top'], y)

    def test_a_right_drag_that_ends_where_it_began_opens_no_menu(self):
        x, y = self.ev('() => T.screen([-20, 0, 50])')
        m = self.page.mouse
        m.move(x, y)
        m.down(button='right')
        m.move(x + 40, y, steps=4)
        m.move(x, y, steps=4)
        m.up(button='right')
        self.assertEqual(self.menu(), [])

    def test_a_measure_drag_that_ends_where_it_began_picks_nothing(self):
        self.page.click('#t-measure')
        self.addCleanup(lambda: self.ev('() => viewer.measure.on && document.getElementById("t-measure").click()'))
        x, y = self.ev('() => T.screen([30, 15, 6])')
        m = self.page.mouse
        m.move(x, y)
        m.down()
        m.move(x + 40, y, steps=4)
        m.move(x, y, steps=4)
        m.up()
        self.assertEqual(self.ev('() => viewer.measure.picks.length'), 0)

    def test_a_long_press_by_touch_opens_the_menu(self):
        # A browser with a long press sends contextmenu while the finger is down.
        x, y = self.ev('() => T.screen([-20, 0, 50])')
        self.ev('''([x, y]) => { const c = viewer.view.canvas, o = { clientX: x, clientY: y, bubbles: true, cancelable: true };
          c.setPointerCapture = () => {};
          try {
            c.dispatchEvent(new PointerEvent('pointerdown', { ...o, pointerId: 7, pointerType: 'touch', button: 0, buttons: 1 }));
            c.dispatchEvent(new MouseEvent('contextmenu', { ...o, button: 0 }));
          } finally { delete c.setPointerCapture; }
          c.dispatchEvent(new PointerEvent('pointercancel', { ...o, pointerId: 7, pointerType: 'touch' })); }''', [x, y])
        self.assertEqual(self.menu(), ['Isolate', 'Hide', 'See Through'])
        q = self.state()['q']
        self.page.keyboard.press('Escape')
        self.page.mouse.move(x + 60, y + 10, steps=3)
        self.assertEqual(self.state()['q'], q, 'nothing is left dragging')

    def test_a_second_finger_does_not_take_over_the_view(self):
        x, y = self.empty_spot()
        q = self.state()['q']
        self.ev('''([x, y]) => { const c = viewer.view.canvas; c.setPointerCapture = () => {};
          const send = (kind, id, dx, buttons = 1) => c.dispatchEvent(new PointerEvent(kind, { pointerId: id, pointerType: 'touch', isPrimary: id === 7,
            clientX: x + dx, clientY: y, button: kind === 'pointermove' ? -1 : 0, buttons, bubbles: true, cancelable: true }));
          try {
            send('pointerdown', 7, 0); send('pointerdown', 8, -300); send('pointermove', 8, -400);
            window.after = JSON.stringify(T.state().q);
            send('pointerup', 8, -400, 0); send('pointermove', 7, 30);
            send('pointerup', 7, 30, 0);
          } finally { delete c.setPointerCapture; } }''', [x, y])
        self.assertEqual(json.loads(self.ev('() => window.after')), q, 'the second finger turns nothing')
        self.assertNotEqual(self.state()['q'], q, 'the first one still does')

    def test_no_tip_beside_the_menu(self):
        post, higher = self.ev('() => [T.screen([-20, 0, 30]), T.screen([-20, 0, 45])]')
        self.page.mouse.move(*higher)
        self.until('() => !document.getElementById("tip").hidden')       # with no menu, a tip
        self.right_click(*post)
        self.assertTrue(self.page.is_hidden('#tip'))
        self.page.mouse.move(higher[0] - 1, higher[1] - 1)                 # on the part, not on the menu (below right)
        self.page.mouse.move(*higher)
        self.page.wait_for_timeout(300)
        self.assertEqual(self.menu(), ['Isolate', 'Hide', 'See Through'])
        self.assertTrue(self.page.is_hidden('#tip'))

    # ----- the menu and the other tools -----
    def test_esc_in_a_menu_leaves_measure_and_its_pick(self):
        self.page.click('#t-measure')
        self.addCleanup(lambda: self.ev('() => viewer.measure.on && document.getElementById("t-measure").click()'))
        plate = self.ev('() => T.screen([30, 15, 6])')
        self.page.mouse.click(*plate)
        self.until('() => viewer.measure.picks.length === 1')
        self.assertEqual(self.right_click(*plate), ['Isolate', 'Hide', 'See Through'])
        self.page.keyboard.press('Escape')
        self.assertEqual(self.menu(), [])
        self.assertTrue(self.ev('() => viewer.measure.on'))
        self.assertEqual(self.ev('() => viewer.measure.picks.length'), 1, 'the pick stays: one Esc does one thing')

    def test_a_right_click_while_commenting_opens_no_menu_in_the_view(self):
        self.page.click('#t-comment')
        self.addCleanup(lambda: self.ev('() => viewer.notes.isOpen && viewer.notes.cancel(false)'))
        self.until('() => document.body.classList.contains("commenting")')
        x, y = self.ev('() => T.screen([-20, 0, 50])')
        self.right_click(x, y)
        self.assertEqual(self.menu(), [])
        # Past the comment layer, straight on the view, as a press the layer let through would be.
        self.ev('''([x, y]) => { window.lifted = [];
          for (let e = document.elementFromPoint(x, y); e && e !== viewer.view.canvas; e = document.elementFromPoint(x, y)) {
            window.lifted.push([e, e.style.pointerEvents]); e.style.pointerEvents = 'none'; } }''', [x, y])
        self.addCleanup(lambda: self.ev('() => { for (const [e, v] of window.lifted) e.style.pointerEvents = v; }'))
        self.assertTrue(self.ev('([x, y]) => document.elementFromPoint(x, y) === viewer.view.canvas', [x, y]))
        self.right_click(x, y)
        self.assertEqual(self.menu(), [], "commenting: the right-click is the comment tool's")

    def test_esc_in_a_row_menu_while_commenting_closes_only_the_menu(self):
        self.page.click('#t-comment')
        self.addCleanup(lambda: self.ev('() => viewer.notes.isOpen && viewer.notes.cancel(false)'))
        self.until('() => document.body.classList.contains("commenting")')
        self.assertEqual(self.right_click_row(POST), ['Isolate', 'Hide', 'See Through'])
        self.page.keyboard.press('Escape')
        self.assertEqual(self.menu(), [])
        self.assertTrue(self.ev('() => document.body.classList.contains("commenting") && viewer.notes.isOpen'))

    # ----- the window's edges -----
    def test_the_menu_stays_inside_the_window(self):
        self.isolate(POST)                       # so empty space has a menu too
        for w, h in ((1600, 900), (900, 700), (600, 800), (400, 760)):
            self.page.set_viewport_size({'width': w, 'height': h})
            self.until('(w) => innerWidth === w', w)
            self.ev(FRAMES)                        # the window's resize event, which closes a menu, is past
            tried = 0
            for x, y in ((w - 4, h // 2), (w // 2, h - 4), (w - 4, h - 4), (4, h // 2), (w // 2, h // 2)):
                if not self.ev('([x, y]) => document.elementFromPoint(x, y) === viewer.view.canvas', [x, y]):
                    continue
                tried += 1
                self.assertEqual(self.right_click(x, y), ['Unisolate All'], (w, x, y))
                b = self.ev(MENU_BOX)
                self.assertTrue(8 <= b['left'] and b['right'] <= w - 8 and 8 <= b['top'] and b['bottom'] <= h - 8, (w, x, y, b))
                self.page.keyboard.press('Escape')
            self.assertGreater(tried, 0, w)
            box = self.at(self.paths()[-1]).locator('.name').bounding_box()
            for x in (box['x'] + 2, box['x'] + box['width'] - 2):          # its row, at both ends
                self.page.mouse.click(x, box['y'] + box['height'] / 2, button='right')
                b = self.ev(MENU_BOX)
                self.assertTrue(8 <= b['left'] and b['right'] <= w - 8 and 8 <= b['top'] and b['bottom'] <= h - 8, (w, b))
                self.page.keyboard.press('Escape')
        self.page.set_viewport_size({'width': 900, 'height': 300})       # the list's last row near the bottom
        self.until('() => innerHeight === 300')
        self.ev(FRAMES)
        name = self.at(self.paths()[-1]).locator('.name')
        name.scroll_into_view_if_needed()
        self.ev(FRAMES)                                # the scroll, which closes a menu, is past
        box = name.bounding_box()
        self.page.mouse.click(box['x'] + box['width'] - 2, box['y'] + box['height'] / 2, button='right')
        self.assertIn('Isolate', self.menu(), "the row's own menu")
        b = self.ev(MENU_BOX)
        self.assertTrue(b and 8 <= b['top'] and b['bottom'] <= 300 - 8, b)
        self.page.keyboard.press('Escape')
        # A window shorter than the menu: its top stays in the window, and it scrolls to its last item.
        # (At 110 px the toolbar covers the list, so the menu is opened as a row's would be.)
        self.page.set_viewport_size({'width': 900, 'height': 110})
        self.until('() => innerHeight === 110')
        self.ev(FRAMES)
        self.ev('''async () => (await import('./menu.js')).openMenu(60, 20,
          ['Isolate', 'Hide', 'See Through', 'Color', 'Unisolate', 'Show All', 'Unisolate All'].map((label) => ({ label, run() {} })))''')
        items = self.menu()
        self.assertGreater(len(items), 3, items)
        b = self.ev(MENU_BOX)
        self.assertTrue(b and 8 <= b['top'] and b['bottom'] <= 110 - 8, b)
        self.assertTrue(self.ev('() => { const m = document.querySelector(".menu"); return m.scrollHeight > m.clientHeight; }'))
        last = self.page.get_by_role('menuitem', name=items[-1], exact=True)
        last.scroll_into_view_if_needed()
        lb = last.bounding_box()
        self.assertTrue(lb['y'] >= 8 and lb['y'] + lb['height'] <= 110 - 8 + 1, lb)
        # The wheel over the menu scrolls it and leaves it open; the arrow keys bring the lit item into view.
        self.ev('() => { document.querySelector(".menu").scrollTop = 0; }')
        self.page.mouse.move(b['left'] + 10, b['top'] + 10)
        self.page.mouse.wheel(0, 40)
        self.until('() => document.querySelector(".menu")?.scrollTop > 0')
        # The wheel's scroll is animated: let it end before the keys, or it scrolls on past what they show.
        self.ev('''() => new Promise((ok) => { const m = document.querySelector(".menu"); let last = -1, same = 0;
          const tick = () => { same = m.scrollTop === last ? same + 1 : 0; last = m.scrollTop;
            if (same >= 5) ok(); else requestAnimationFrame(tick); }; tick(); })''')
        self.ev('() => { document.querySelector(".menu").scrollTop = 0; }')
        self.page.keyboard.press('ArrowUp')                                  # up from the item the pointer lit
        shown = '''() => { const m = document.querySelector(".menu"), f = document.activeElement.getBoundingClientRect(),
          r = m.getBoundingClientRect(); return f.top >= r.top - 1 && f.bottom <= r.bottom + 1; }'''
        self.assertTrue(self.ev(shown))
        self.page.keyboard.press('ArrowDown')
        self.assertTrue(self.ev(shown))
        for _ in range(len(items) - 1):
            want = self.ev('''() => { const all = [...document.querySelectorAll(".menu button")];
              return all[(all.indexOf(document.activeElement) + 1) % all.length].textContent; }''')
            self.page.keyboard.press('ArrowDown')
            self.ev(FRAMES)                         # the browser's hover after the scroll, if it sends one
            self.assertTrue(self.ev(shown))
            self.assertEqual(self.ev('() => document.activeElement.textContent'), want)
        # The keys scroll the menu under a pointer that hasn't moved, and the browser tells of it entering
        # the item now under it: the item the keys lit stays lit. Moving the pointer lights the one under it.
        self.page.keyboard.press('ArrowUp')                                  # one up from the last, the menu at its bottom
        lit = self.ev('() => document.activeElement.textContent')
        px, py = b['left'] + 10, b['top'] + 10
        stolen = '''([x, y]) => { const t = document.elementFromPoint(x, y).closest('button');
          for (const type of ['pointerleave', 'pointerenter']) {
            const el = type === 'pointerenter' ? t : document.activeElement;
            el.dispatchEvent(new PointerEvent(type, { clientX: x, clientY: y })); }
          return t.textContent; }'''
        under = self.ev(stolen, [px, py])
        self.assertNotEqual(under, lit)
        self.assertEqual(self.ev('() => document.activeElement.textContent'), lit)
        now = self.ev('([x, y]) => document.elementFromPoint(x, y).closest("button").textContent', [px, py + 3])
        self.assertNotEqual(now, lit)
        self.page.mouse.move(px, py + 3, steps=12)                          # slowly, a quarter pixel at a time
        self.assertEqual(self.ev('() => document.activeElement.textContent'), now)
        self.page.set_viewport_size(WIDE)
        self.until('() => !document.querySelector(".menu")')                  # a resize closes it


# =============================================================================================
class IsolatePlatformTest(Menus, ListBase):
    """Ctrl on a Mac and on a PC, on any machine: each with its own platform."""

    def as_platform(self, script):
        ctx = tv.new_context(viewport=WIDE)                  # its own context: the fake platform stays in it
        ctx.add_init_script(script)
        self.ctx = ctx
        self.addCleanup(ctx.close)
        self.open()

    def test_ctrl_click_on_a_mac_opens_the_menu_and_does_not_turn_the_view(self):
        self.as_platform(MAC_PAGE)
        s = self.ev('() => T.screen([-20, 0, 50])')
        q = self.state()['q']
        kb = self.page.keyboard
        kb.down('Control')
        self.page.mouse.click(*s)
        kb.up('Control')
        self.assertEqual(self.menu(), ['Isolate', 'Hide', 'See Through'])
        self.page.keyboard.press('Escape')
        target = self.state()['target']
        kb.down('Control')
        self.drag(s, (s[0] + 40, s[1] + 20))
        kb.up('Control')
        self.assertEqual(self.state()['q'], q, 'a Ctrl-drag moves the view, as a right drag, and never turns it')
        self.assertNotEqual(self.state()['target'], target, 'it moves it')
        self.assertEqual(self.menu(), [])
        self.at(POST).locator('.name').click(modifiers=['Meta'])
        self.assertEqual(self.picked(), [POST], '⌘-click picks a row')
        # A Ctrl-click with a menu open closes it and opens the next, as a right-click does.
        self.right_click_row(PLATE)
        self.off()
        kb.down('Control')
        self.page.mouse.click(*s)
        kb.up('Control')
        self.assertEqual(self.menu(), ['Isolate', 'Hide', 'See Through'])
        self.choose('Isolate')
        self.assertEqual(self.iso()['targets'], [POST])

    def test_on_a_pc_ctrl_click_picks_rows_and_a_ctrl_click_in_the_view_opens_nothing(self):
        self.as_platform(PC_PAGE)
        # A real Ctrl-click on this Mac is the Mac's right-click: the PC's click is sent as it comes.
        click = lambda p, **mods: self.at(p).locator('.name').dispatch_event('click', mods)
        click(POST, ctrlKey=True)
        click(PLATE, ctrlKey=True)
        self.assertEqual(self.picked(), [PLATE, POST])
        click(BAR_ROW, metaKey=True)                                    # the Windows key isn't Ctrl
        self.assertEqual(self.picked(), [])
        self.off()
        s = self.ev('() => T.screen([-20, 0, 50])')
        self.page.keyboard.down('Control')
        self.page.mouse.click(*s)
        self.page.keyboard.up('Control')
        self.assertEqual(self.menu(), [])
        self.assertEqual(self.right_click(*s), ['Isolate', 'Hide', 'See Through'])


# =============================================================================================
class IsolateDecalsTest(Menus, DecalsBase):
    """A decal isn't a part: its row and the Decals group offer only Unisolate All."""

    def test_decal_rows(self):
        self.open()
        self.assertEqual(self.right_click_row(TEN), [], 'nothing to offer with nothing isolated')
        self.assertEqual(self.right_click_row('Decals'), [])
        self.ev('(p) => viewer.parts.set([viewer.parts.decals.get(p)], "ghost")', TEN)
        decal = lambda: self.ev('(p) => viewer.parts.decals.get(p).state', TEN)
        self.isolate('Plate')
        self.assertEqual(self.states(['Tube', 'Plate']), ['hidden', 'shown'])
        self.assertEqual(decal(), 'ghost', 'a decal keeps its own state')
        self.assertEqual(self.right_click_row(TEN), ['Unisolate All'])
        self.page.keyboard.press('Escape')
        self.at(TEN).locator('.name').click(modifiers=['ControlOrMeta'])
        self.assertEqual(self.picked(), [], 'a decal is not picked')
        self.assertEqual(self.right_click_row('Decals'), ['Unisolate All'])
        self.choose('Unisolate All')
        self.assertEqual(self.states(['Tube', 'Plate']), ['shown', 'shown'])
        self.assertEqual(decal(), 'ghost')


# =============================================================================================
class IsolateReloadTest(Menus, ListBase):
    """A reload and a live reload while isolated."""
    fresh_project = True

    def reload(self):
        self.page.reload()                       # the page writes its memory as it goes
        self.page.wait_for_function(LOADED, timeout=30000)
        self.page.evaluate(HELPERS)

    def test_a_reload_keeps_the_isolation(self):
        self.open()
        self.set_states({'Arm / Hook': 'ghost'})
        self.isolate(POST)
        self.at(PLATE).locator('.eye').click()          # hidden → shown → see-through with the eye while isolated
        self.at(PLATE).locator('.eye').click()
        self.off()
        self.assertEqual(self.states([PLATE]), ['ghost'])
        self.reload()
        self.assertEqual(self.iso()['targets'], [POST])
        self.assertEqual(self.all_states(), {PLATE: 'ghost', POST: 'shown', 'Arm / Bar': 'hidden', 'Arm / Hook': 'hidden'})
        self.unisolate_all()
        self.assertEqual(self.all_states(), {PLATE: 'ghost', POST: 'shown', 'Arm / Bar': 'shown', 'Arm / Hook': 'ghost'},
                         'the eye wins over Unisolate, after a reload too')
        self.reload()
        self.assertIsNone(self.iso())

    def test_a_reload_keeps_what_hide_hid(self):
        self.open()
        self.set_states({POST: 'ghost'})
        for path, label in ((POST, 'Hide'), (PLATE, 'See Through')):
            self.right_click_row(path)
            self.choose(label)
        self.reload()
        self.assertEqual(self.states([POST, PLATE]), ['hidden', 'ghost'])
        self.unisolate_all()
        self.assertEqual(self.states([POST, PLATE]), ['ghost', 'shown'])

    def test_a_new_part_while_isolated_is_hidden_and_comes_back(self):
        self.open()
        self.isolate(POST)
        self.edit_view(lambda d: d['parts'].append(leaf('New', 'stl/post.stl', '#123456')))
        self.until('() => viewer.parts.leaves.has("New")')
        self.assertEqual(self.states(['New', POST, PLATE]), ['hidden', 'shown', 'hidden'])
        self.unisolate_all()
        self.assertEqual(self.states(['New', POST, PLATE]), ['shown', 'shown', 'shown'])

    def test_a_new_part_inside_an_isolated_group_shows(self):
        self.open()
        self.isolate('Arm')
        self.edit_view(lambda d: next(p for p in d['parts'] if p['name'] == 'Arm')['children'].append(
            leaf('Pin', 'stl/post.stl', '#123456')))
        self.until('() => viewer.parts.leaves.has("Arm / Pin")')
        self.assertEqual(self.states(['Arm / Pin', PLATE]), ['shown', 'hidden'])
        self.assertNotIn('Arm / Pin', self.iso()['changed'])
        self.unisolate_all()
        self.assertEqual(self.states(['Arm / Pin', PLATE]), ['shown', 'shown'])

    def test_a_target_gone_for_a_while_is_waited_for(self):
        self.open()
        self.isolate(POST)
        data = json.loads((self.project.dir / 'view.json').read_text())
        self.edit_view(lambda d: d['parts'].pop(1))
        self.until('(p) => !viewer.parts.leaves.has(p)', POST)
        self.assertEqual(self.iso()['targets'], [POST], 'the isolation does not end by itself')
        self.assertEqual(self.states([PLATE, BAR_ROW]), ['shown', 'shown'], 'no empty view meanwhile')
        self.assertIn('Unisolate All', self.right_click_row(PLATE))
        self.page.keyboard.press('Escape')
        self.project.touch('view.json', json.dumps(data))
        self.until('(p) => viewer.parts.leaves.has(p)', POST)
        self.assertEqual(self.states([POST, PLATE]), ['shown', 'hidden'])
        self.unisolate_all()
        self.assertEqual(set(self.all_states().values()), {'shown'})

    def test_a_target_gone_over_a_reload_is_still_waited_for(self):
        self.open()
        self.set_states({PLATE: 'ghost'})
        self.isolate(POST)
        data = json.loads((self.project.dir / 'view.json').read_text())
        self.edit_view(lambda d: d['parts'].pop(1))
        self.until('(p) => !viewer.parts.leaves.has(p)', POST)
        self.assertEqual(self.states([PLATE, BAR_ROW]), ['ghost', 'shown'])
        self.page.wait_for_function('''() => { const k = Object.keys(localStorage).find((k) => k.startsWith('view:'));
          return k && JSON.parse(localStorage.getItem(k)).parts?.isolation?.away; }''')
        self.reload()
        self.assertEqual(self.states([PLATE, BAR_ROW]), ['ghost', 'shown'])
        self.project.touch('view.json', json.dumps(data))
        self.until('(p) => viewer.parts.leaves.has(p)', POST)
        self.assertEqual(self.states([POST, PLATE, BAR_ROW]), ['shown', 'hidden', 'hidden'])
        self.unisolate_all()
        self.assertEqual(self.states([POST, PLATE, BAR_ROW]), ['shown', 'ghost', 'shown'])

    def test_a_part_hidden_by_hand_gone_and_back_stays_hidden(self):
        self.open()
        for isolated in (False, True):
            with self.subTest(isolated=isolated):
                if isolated:
                    self.set_states({PLATE: 'shown'})
                    self.isolate(POST)
                    self.at(PLATE).locator('.eye').click()
                    self.at(PLATE).locator('.eye').click()     # see-through, by the eye
                    self.off()
                else:
                    self.set_states({PLATE: 'hidden'})
                was = self.states([PLATE])
                data = json.loads((self.project.dir / 'view.json').read_text())
                self.edit_view(lambda d: d['parts'].pop(0))
                self.until('(p) => !viewer.parts.leaves.has(p)', PLATE)
                self.project.touch('view.json', json.dumps(data))
                self.until('(p) => viewer.parts.leaves.has(p)', PLATE)
                self.assertEqual(self.states([PLATE]), was)

    def test_a_part_gone_while_unisolated_comes_back_as_before(self):
        self.open()
        self.isolate(POST)
        data = json.loads((self.project.dir / 'view.json').read_text())
        self.edit_view(lambda d: d['parts'].pop(0))
        self.until('(p) => !viewer.parts.leaves.has(p)', PLATE)
        self.unisolate_all()
        self.project.touch('view.json', json.dumps(data))
        self.until('(p) => viewer.parts.leaves.has(p)', PLATE)
        self.assertEqual(self.states([PLATE]), ['shown'])

    def test_a_part_with_an_objects_own_name_keeps_its_state(self):
        self.edit_view(lambda d: d['parts'].append(leaf('__proto__', 'stl/post.stl', '#123456')))
        self.open()
        self.until('() => viewer.parts.leaves.has("__proto__")')
        self.right_click_row('__proto__')
        self.choose('Hide')
        self.reload()
        self.assertEqual(self.states(['__proto__', PLATE]), ['hidden', 'shown'])

    def test_a_target_the_project_hides_comes_back_shown(self):
        self.open()
        self.set_states({PLATE: 'hidden'})
        self.isolate(PLATE)
        self.assertEqual(self.states([PLATE, POST]), ['shown', 'hidden'])
        data = json.loads((self.project.dir / 'view.json').read_text())
        self.edit_view(lambda d: d['parts'].pop(0))
        self.until('(p) => !viewer.parts.leaves.has(p)', PLATE)
        data['parts'][0]['hidden'] = True                     # back as the project hides it
        self.project.touch('view.json', json.dumps(data))
        self.until('(p) => viewer.parts.leaves.has(p)', PLATE)
        self.assertEqual(self.states([PLATE, POST]), ['shown', 'hidden'], 'as Isolate showed it')
        self.unisolate_all()
        self.assertEqual(self.states([PLATE, POST]), ['hidden', 'shown'])

    def test_a_part_hidden_by_isolate_dropped_and_back_is_hidden_again(self):
        self.open()
        self.set_states({PLATE: 'ghost'})
        self.isolate(POST)
        data = json.loads((self.project.dir / 'view.json').read_text())
        self.edit_view(lambda d: d['parts'].pop(0))           # as a Customizer preview may
        self.until('(p) => !viewer.parts.leaves.has(p)', PLATE)
        self.project.touch('view.json', json.dumps(data))
        self.until('(p) => viewer.parts.leaves.has(p)', PLATE)
        self.assertEqual(self.states([PLATE]), ['hidden'])
        self.unisolate_all()
        self.assertEqual(self.states([PLATE]), ['ghost'])

    def test_a_picked_row_that_goes_is_let_go(self):
        self.open()
        self.at(PLATE).locator('.name').click(modifiers=['ControlOrMeta'])
        self.at(POST).locator('.name').click(modifiers=['ControlOrMeta'])
        self.edit_view(lambda d: d['parts'].pop(1))
        self.until('(p) => !viewer.parts.leaves.has(p)', POST)
        self.assertEqual(self.picked(), [PLATE])
        self.assertEqual(self.ev('() => [...viewer.parts.picks]'), [PLATE])

    def test_a_broken_kept_isolation_is_ignored(self):
        self.open()
        self.isolate(POST)
        self.page.wait_for_function('''() => { const k = Object.keys(localStorage).find((k) => k.startsWith('view:'));
          return k && JSON.parse(localStorage.getItem(k)).parts?.isolation; }''')
        self.ev('''() => { const k = Object.keys(localStorage).find((k) => k.startsWith('view:')); const m = JSON.parse(localStorage.getItem(k));
          m.parts.isolation = { targets: [5], changed: { x: ['up', 'down'] } }; localStorage.setItem(k, JSON.stringify(m));
          const put = () => localStorage.setItem(k, JSON.stringify(m));     // after the page's own writes
          addEventListener('pagehide', put); document.addEventListener('visibilitychange', put); }''')
        self.page.reload()
        self.page.wait_for_function(LOADED, timeout=30000)
        self.assertIsNone(self.iso())

    def test_broken_records_in_a_kept_isolation_are_dropped(self):
        self.open()
        self.isolate(POST)
        self.page.wait_for_function('''() => { const k = Object.keys(localStorage).find((k) => k.startsWith('view:'));
          return k && JSON.parse(localStorage.getItem(k)).parts?.isolation; }''')
        self.ev('''(plate) => { const k = Object.keys(localStorage).find((k) => k.startsWith('view:')); const m = JSON.parse(localStorage.getItem(k));
          m.parts.isolation = { targets: ['Post Ø16', 7], changed: { x: ['up', 'down'], y: 'z', w: ['shown'], [plate]: ['shown', 'hidden'] } };
          const put = () => localStorage.setItem(k, JSON.stringify(m));
          put(); addEventListener('pagehide', put); document.addEventListener('visibilitychange', put); }''', PLATE)
        self.page.reload()
        self.page.wait_for_function(LOADED, timeout=30000)
        self.assertEqual(self.iso(), {'targets': [POST], 'changed': {PLATE: ['shown', 'hidden']}})

    def test_broken_kept_records_of_hide_are_dropped(self):
        for looks, iso in (({'x': 5, PLATE: ['up', 'down']}, {'targets': [POST]}), (7, {'targets': [POST], 'changed': 5})):
            with self.subTest(looks=looks):
                self.open()
                self.isolate(POST)
                self.page.wait_for_function('''() => { const k = Object.keys(localStorage).find((k) => k.startsWith('view:'));
                  return k && JSON.parse(localStorage.getItem(k)).parts?.isolation; }''')
                self.ev('''([looks, isolation]) => { const k = Object.keys(localStorage).find((k) => k.startsWith('view:')); const m = JSON.parse(localStorage.getItem(k));
                  Object.assign(m.parts, { looks, isolation });
                  const put = () => localStorage.setItem(k, JSON.stringify(m));
                  put(); addEventListener('pagehide', put); document.addEventListener('visibilitychange', put); }''', [looks, iso])
                self.page.reload()
                self.page.wait_for_function(LOADED, timeout=30000)
                self.assertIsNone(self.iso())
                self.assertEqual(self.ev('() => viewer.parts.looks.size'), 0)
                self.assertFalse(self.ev('() => viewer.parts.canUnisolateAll()'))


# =============================================================================================
class IsolateStepTest(Menus, Tool, ListBase):
    """STEP files: a board read later, and one not read again after a reload."""
    reads_step = True
    fresh_project = True
    BOARD = ['Board / PCB', 'Board / U1 · SOIC-8']

    def setUp(self):
        super().setUp()
        step_view(self.project.dir)

    def open_board(self):
        self.open()
        self.until('() => viewer.parts.leaves.has("Board / PCB")')
        self.page.evaluate(HELPERS)

    def reload(self):
        self.page.reload()
        self.page.wait_for_function(LOADED, timeout=30000)
        self.page.evaluate(HELPERS)

    def board(self, name='Board'):
        return self.ev('(n) => Object.fromEntries([...viewer.parts.leaves.values()].filter((l) => l.path.startsWith(n + " / ")).map((l) => [l.path, l.state]))', name)

    def test_a_board_isolated_away_and_back_over_a_reload(self):
        self.open_board()
        self.ev('() => viewer.parts.set([viewer.parts.leaves.get("Board / PCB")], "hidden")')
        self.ev('() => viewer.parts.set([viewer.parts.leaves.get("Board / U1 · SOIC-8")], "ghost")')
        before = self.board()
        self.isolate(PLATE)
        self.reload()
        self.assertEqual(self.ev('() => viewer.parts.leaves.get("Board")?.step'), 'board.step', 'hidden, so not read')
        self.assertEqual(self.states(['Board', PLATE]), ['hidden', 'shown'])
        self.assertIn('Hidden by Isolate', self.at('Board').locator('.name').get_attribute('title'))
        self.unisolate_all()
        self.until('() => viewer.parts.leaves.has("Board / PCB")')
        self.assertEqual(self.board(), before, 'the part hidden before stays hidden; the see-through one comes back')

    def test_a_board_hidden_and_back_over_a_reload(self):
        # Not read while hidden; brought back, or read under the mouse first, its parts are as before.
        self.open_board()
        self.ev('() => viewer.parts.set([viewer.parts.leaves.get("Board / PCB")], "hidden")')
        self.ev('() => viewer.parts.set([viewer.parts.leaves.get("Board / U1 · SOIC-8")], "ghost")')
        before = self.board()
        for look in (False, True):
            with self.subTest(read_first=look):
                self.right_click_row('Board')
                self.choose('Hide')
                self.reload()
                self.assertEqual(self.ev('() => viewer.parts.leaves.get("Board")?.step'), 'board.step', 'hidden, so not read')
                if look:
                    self.at('Board').locator('.name').hover()
                    self.until('() => viewer.parts.leaves.has("Board / PCB")')
                    self.off()
                    self.assertEqual(set(self.board().values()), {'hidden'})
                self.unisolate_all()
                self.until('() => viewer.parts.leaves.has("Board / PCB")')
                self.assertEqual(self.board(), before)

    def test_a_target_inside_a_board_stays_isolated_over_a_reload(self):
        self.open_board()
        self.unfold('Board')
        self.isolate('Board / PCB')
        self.assertEqual(self.states(['Board / PCB', 'Board / U1 · SOIC-8', PLATE]), ['shown', 'hidden', 'hidden'])
        self.reload()
        self.until('() => viewer.parts.leaves.has("Board / PCB")')
        self.assertEqual(self.iso()['targets'], ['Board / PCB'])
        self.assertEqual(self.states(['Board / PCB', 'Board / U1 · SOIC-8', PLATE]), ['shown', 'hidden', 'hidden'])
        self.unisolate_all()
        self.assertEqual(set(self.board().values()) | {self.states([PLATE])[0]}, {'shown'})

    def test_isolating_again_reads_no_hidden_board(self):
        self.open_board()
        self.ev('() => viewer.parts.set([viewer.parts.leaves.get("Board / PCB")], "hidden")')
        self.ev('() => viewer.parts.set([viewer.parts.leaves.get("Board / U1 · SOIC-8")], "ghost")')
        before = self.board()
        self.isolate(PLATE)
        self.reload()                                    # Board comes back hidden and not read
        self.assertEqual(self.ev('() => viewer.parts.leaves.get("Board")?.step'), 'board.step')
        self.ev(READS)
        self.off()                                       # a hovered hidden row is read to show it faintly
        self.ev('() => viewer.parts.isolate(["Arm"])')
        self.ev('(p) => viewer.parts.isolate([p])', PLATE)
        self.page.wait_for_timeout(500)
        self.assertEqual(self.ev('() => window.reads'), [], 'neither board is read')
        self.unisolate_all()
        self.until('() => viewer.parts.leaves.has("Board / PCB")')
        self.assertEqual(self.states(['Red board']), ['hidden'])
        self.assertEqual(self.board(), before, 'each part as it was before the first Isolate')

    def test_a_board_isolated_away_and_back_without_a_reload(self):
        self.open_board()
        self.ev('() => viewer.parts.set([viewer.parts.leaves.get("Board / PCB")], "hidden")')
        before = self.board()
        self.isolate(PLATE)
        self.assertEqual(set(self.board().values()), {'hidden'})
        self.unisolate_all()
        self.assertEqual(self.board(), before)

    def test_a_board_isolated_away_and_read_while_isolated(self):
        self.open_board()
        self.ev('() => viewer.parts.set([viewer.parts.leaves.get("Board / PCB")], "hidden")')
        before = self.board()
        self.isolate(PLATE)
        self.reload()
        self.assertEqual(self.ev('() => viewer.parts.leaves.get("Board")?.step'), 'board.step', 'hidden, so not read')
        self.at('Board').locator('.name').hover()             # a hidden row hovered is read, to show it faintly
        self.until('() => viewer.parts.leaves.has("Board / PCB")')
        self.off()
        self.assertEqual(set(self.board().values()), {'hidden'}, 'still hidden by Isolate')
        self.unisolate_all()
        self.assertEqual(self.board(), before)
        self.assertIsNone(self.iso())

    def as_one_stl(self):
        """The Board as one STL, as a Customizer preview sends it, and what puts it back."""
        data = json.loads((self.project.dir / 'view.json').read_text())
        def one(d):
            i = next(i for i, p in enumerate(d['parts']) if p['name'] == 'Board')
            d['parts'][i] = leaf('Board', 'stl/post.stl', '#123456')
        flat = json.loads(json.dumps(data))
        one(flat)
        self.project.touch('view.json', json.dumps(flat))
        self.until('() => viewer.parts.leaves.get("Board")?.stl')
        def back():
            self.project.touch('view.json', json.dumps(data))
            self.until('() => viewer.parts.leaves.has("Board / PCB") || viewer.parts.leaves.get("Board")?.step')
        return back

    def test_a_boards_parts_keep_their_states_through_a_preview(self):
        self.open_board()
        self.ev('() => viewer.parts.set([viewer.parts.leaves.get("Board / PCB")], "hidden")')
        self.ev('() => viewer.parts.set([viewer.parts.leaves.get("Board / U1 · SOIC-8")], "ghost")')
        before = self.board()
        back = self.as_one_stl()
        self.assertEqual(self.states(['Board']), ['shown'], 'its parts differ, so it shows')
        back()
        self.until('() => viewer.parts.leaves.has("Board / PCB")')
        self.assertEqual(self.board(), before)

    def test_a_hidden_board_stays_hidden_in_a_preview_and_after(self):
        self.open_board()
        self.right_click_row('Board')
        self.choose('Hide')
        back = self.as_one_stl()
        self.assertEqual(self.states(['Board']), ['hidden'])
        back()
        self.assertTrue(set(self.ev('() => [...viewer.parts.leaves.values()].filter((l) => l.path.startsWith("Board")).map((l) => l.state)')) == {'hidden'})

    def test_a_target_inside_a_board_shows_as_the_board_in_a_preview(self):
        self.open_board()
        self.unfold('Board')
        self.isolate('Board / PCB')
        back = self.as_one_stl()
        self.assertEqual(self.states(['Board', PLATE]), ['shown', 'hidden'])
        back()
        self.until('() => viewer.parts.leaves.has("Board / PCB")')
        self.assertEqual(self.states(['Board / PCB', 'Board / U1 · SOIC-8', PLATE]), ['shown', 'hidden', 'hidden'])
        self.unisolate_all()
        self.assertEqual(set(self.board().values()) | {self.states([PLATE])[0]}, {'shown'})

    def test_unisolate_in_a_preview_shows_a_board_isolated_away(self):
        self.open_board()
        self.isolate(PLATE)
        back = self.as_one_stl()
        self.assertEqual(self.states(['Board', PLATE]), ['hidden', 'shown'])
        self.unisolate_all()
        self.assertEqual(self.states(['Board', PLATE]), ['shown', 'shown'])
        back()
        self.until('() => viewer.parts.leaves.has("Board / PCB")')
        self.assertEqual(set(self.board().values()), {'shown'})

    def test_the_eye_on_a_board_in_a_preview_sets_its_parts_after_it(self):
        # What the person last said of the board holds for the parts inside, whatever they were before.
        for first, then in (('ghost', 'shown'), ('ghost', 'hidden'), ('hidden', 'shown'), ('shown', 'ghost'), ('hidden', 'ghost')):
            with self.subTest(before=first, set=then):
                self.open_board()
                self.ev('(s) => viewer.parts.set([viewer.parts.leaves.get("Board / PCB")], s)', first)
                self.ev('() => viewer.parts.set([viewer.parts.leaves.get("Board / U1 · SOIC-8")], "shown")')
                back = self.as_one_stl()
                self.ev('() => viewer.parts.set([viewer.parts.leaves.get("Board")], "hidden")')
                self.ev('(s) => viewer.parts.set([viewer.parts.leaves.get("Board")], s)', then)
                back()
                if then == 'hidden':
                    self.assertEqual(self.states(['Board']) if self.ev('() => viewer.parts.leaves.has("Board")') else list(set(self.board().values())), ['hidden'])
                    self.ev('() => viewer.parts.set([...viewer.parts.leaves.values()].filter((l) => l.path.startsWith("Board")), "shown")')
                    self.until('() => viewer.parts.leaves.has("Board / PCB")')
                else:
                    self.until('() => viewer.parts.leaves.has("Board / PCB")')
                    self.assertEqual(set(self.board().values()), {then})

    def test_a_board_hidden_from_the_menu_in_a_preview_comes_back_as_it_was(self):
        self.open_board()
        self.ev('() => viewer.parts.set([viewer.parts.leaves.get("Board / PCB")], "hidden")')
        self.ev('() => viewer.parts.set([viewer.parts.leaves.get("Board / U1 · SOIC-8")], "ghost")')
        before = self.board()
        back = self.as_one_stl()
        self.right_click_row('Board')
        self.choose('Hide')
        self.assertEqual(self.states(['Board']), ['hidden'])
        self.unisolate_all()
        self.assertEqual(self.states(['Board']), ['shown'])
        back()
        self.until('() => viewer.parts.leaves.has("Board / PCB")')
        self.assertEqual(self.board(), before)

    def test_a_board_hidden_by_hand_in_a_preview_stays_hidden_at_unisolate(self):
        self.open_board()
        self.isolate(PLATE)
        self.as_one_stl()
        self.ev('() => viewer.parts.set([viewer.parts.leaves.get("Board")], "shown")')
        self.ev('() => viewer.parts.set([viewer.parts.leaves.get("Board")], "hidden")')
        self.ev('() => viewer.parts.unisolate()')
        self.assertEqual(self.states(['Board', PLATE]), ['hidden', 'shown'])

    def test_a_reload_in_a_preview_keeps_what_was_set_inside_a_board(self):
        self.open_board()
        self.ev('() => viewer.parts.set([viewer.parts.leaves.get("Board / PCB")], "hidden")')
        self.as_one_stl()
        # Only a view that says it is a preview: a part the project itself dropped is forgotten.
        kept = '() => Object.keys(viewer.parts.memory().states).includes("Board / PCB")'
        self.assertFalse(self.ev(kept))
        self.ev('() => { viewer.parts.data = { ...viewer.parts.data, preview: true }; }')
        self.assertTrue(self.ev(kept))

    def test_a_part_new_to_a_file_read_after_a_reload_is_hidden(self):
        self.open_board()
        self.unfold('Board')
        self.isolate('Board / PCB')
        u1 = 'Board / U1 · SOIC-8'
        # As if U1 came into board.step while the page was closed: no memory of it, no record.
        self.page.wait_for_function('''() => { const k = Object.keys(localStorage).find((k) => k.startsWith('view:'));
          return k && JSON.parse(localStorage.getItem(k)).parts?.isolation; }''')
        self.ev('''(u1) => { const k = Object.keys(localStorage).find((k) => k.startsWith('view:'));
          const put = () => { const m = JSON.parse(localStorage.getItem(k)); delete m.parts.states[u1];
            delete m.parts.isolation.changed[u1]; localStorage.setItem(k, JSON.stringify(m)); };
          put(); addEventListener('pagehide', put); document.addEventListener('visibilitychange', put); }''', u1)
        self.reload()
        self.until('(p) => viewer.parts.leaves.has(p)', u1)
        self.assertEqual(self.states(['Board / PCB', u1]), ['shown', 'hidden'])
        self.assertEqual(self.iso()['changed'].get(u1), ['shown', 'hidden'])
        self.unisolate_all()
        self.assertEqual(self.states(['Board / PCB', u1]), ['shown', 'shown'])

    def test_unisolate_while_a_shown_board_is_read_after_a_reload(self):
        self.open_board()
        self.unfold('Board')
        self.isolate('Board / PCB')
        self.page.wait_for_function('''() => { const k = Object.keys(localStorage).find((k) => k.startsWith('view:'));
          return k && JSON.parse(localStorage.getItem(k)).parts?.isolation; }''')
        held = []
        self.page.route('**/board.step*', lambda r: held.append(r) if not held else r.continue_())
        self.page.reload()
        self.wait_for(lambda: held)                       # Board, shown, is being read
        self.page.wait_for_function('() => window.viewer && viewer.parts.isolation && viewer.parts.leaves.get("Board")?.step')
        self.ev('() => viewer.parts.unisolate()')
        self.assertIsNone(self.ev('() => viewer.parts.isolation'))
        held[0].continue_()
        self.page.wait_for_function(LOADED, timeout=30000)
        self.page.evaluate(HELPERS)
        self.until('() => viewer.parts.leaves.has("Board / U1 · SOIC-8")')
        self.assertEqual(set(self.board().values()) | set(self.states([PLATE])), {'shown'},
                         'its parts take back their states once read')

    def hold_board_and_reload(self):
        held = []
        self.page.route('**/board.step*', lambda r: held.append(r) if not held else r.continue_())
        self.page.reload()
        self.wait_for(lambda: held)                       # Board, shown, is being read
        self.page.wait_for_function('() => window.viewer && viewer.parts.leaves.get("Board")?.step')
        return held

    def read_board(self, held):
        held[0].continue_()
        self.page.wait_for_function(LOADED, timeout=30000)
        self.page.evaluate(HELPERS)
        self.until('() => viewer.parts.leaves.has("Board / U1 · SOIC-8")')

    def test_the_eye_on_a_board_being_read_wins_over_unisolate(self):
        self.open_board()
        self.unfold('Board')
        self.isolate('Board / PCB')
        self.page.wait_for_function('''() => { const k = Object.keys(localStorage).find((k) => k.startsWith('view:'));
          return k && JSON.parse(localStorage.getItem(k)).parts?.isolation; }''')
        held = self.hold_board_and_reload()
        self.ev('() => viewer.parts.set([viewer.parts.leaves.get("Board")], "ghost")')
        self.ev('() => viewer.parts.unisolate()')
        self.read_board(held)
        self.assertEqual(set(self.board().values()), {'ghost'}, 'the whole board, as the eye set it')

    def test_isolate_while_a_shown_board_is_read_after_a_reload(self):
        self.open_board()
        self.ev('() => viewer.parts.set([viewer.parts.leaves.get("Board / PCB")], "hidden")')
        self.ev('() => viewer.parts.set([viewer.parts.leaves.get("Board / U1 · SOIC-8")], "ghost")')
        before = self.board()
        self.page.wait_for_function('''() => { const k = Object.keys(localStorage).find((k) => k.startsWith('view:'));
          return k && JSON.parse(localStorage.getItem(k)).parts?.states?.['Board / U1 · SOIC-8'] === 'ghost'; }''')
        held = self.hold_board_and_reload()
        self.ev('(p) => viewer.parts.isolate([p])', PLATE)
        self.read_board(held)
        self.assertEqual(set(self.board().values()), {'hidden'})
        self.assertEqual(self.states([PLATE]), ['shown'])
        self.assertNotIn('Board', self.iso()['changed'], 'its record went to its parts')
        self.ev('() => viewer.parts.unisolate()')
        self.assertEqual(self.board(), before, 'each part as it was')

    def test_isolating_a_board_whose_parts_are_all_hidden_shows_them(self):
        self.open_board()
        self.ev('() => viewer.parts.set([...viewer.parts.leaves.values()].filter((l) => l.path.startsWith("Board / ")), "hidden")')
        self.ev('() => viewer.parts.isolate(["Board / PCB"])')         # shows PCB, as Isolate does
        self.ev('() => viewer.parts.set([viewer.parts.leaves.get("Board / PCB")], "hidden")')
        self.ev('(p) => viewer.parts.set([viewer.parts.leaves.get(p)], "shown")', PLATE)   # something to see after the reload
        self.page.wait_for_function('''() => { const k = Object.keys(localStorage).find((k) => k.startsWith('view:'));
          return k && JSON.parse(localStorage.getItem(k)).parts?.isolation; }''')
        self.reload()
        self.assertEqual(self.ev('() => viewer.parts.leaves.get("Board")?.step'), 'board.step', 'hidden, so not read')
        self.off()
        self.ev('() => viewer.parts.isolate(["Board"])')
        self.until('() => viewer.parts.leaves.has("Board / PCB")')
        self.assertEqual(set(self.board().values()), {'shown'}, 'a target with every part hidden shows')
        self.assertEqual(self.states([PLATE]), ['hidden'])
        self.ev('() => viewer.parts.unisolate()')
        self.assertEqual(set(self.board().values()), {'hidden'})

    def test_isolating_a_board_the_last_isolation_hid_keeps_its_parts(self):
        self.open_board()
        self.ev('() => viewer.parts.set([viewer.parts.leaves.get("Board / PCB")], "hidden")')
        self.ev('() => viewer.parts.set([viewer.parts.leaves.get("Board / U1 · SOIC-8")], "ghost")')
        before = self.board()
        self.isolate(PLATE)
        self.reload()
        self.assertEqual(self.ev('() => viewer.parts.leaves.get("Board")?.step'), 'board.step', 'hidden, so not read')
        self.off()
        self.ev('() => viewer.parts.isolate(["Board"])')
        self.until('() => viewer.parts.leaves.has("Board / PCB")')
        self.assertEqual(self.board(), before, 'each part as before the first Isolate')
        self.assertEqual(self.states([PLATE]), ['hidden'])

    def test_a_board_changed_while_isolated_away_comes_back_new(self):
        self.open_board()
        self.isolate(PLATE)
        old = self.ev('() => viewer.parts.files.get("Board").v')
        spot = "CARTESIAN_POINT('',(32.,15.,0.))"
        self.assertEqual(BOARD.count(spot), 1)
        self.project.touch('board.step', BOARD.replace(spot, "CARTESIAN_POINT('',(36.,15.,0.))"))
        self.until('() => viewer.parts.data.parts.find((p) => p.name === "Board").v !== viewer.parts.files.get("Board").v')
        self.assertEqual(self.ev('() => { const f = viewer.parts.files.get("Board"); return [f.v, f.busy, f.triedV, !!f.later]; }'),
                         [old, False, old, True], 'every part hidden: not read yet, but marked to read')
        self.unisolate_all()
        self.until('(f) => (%s)("Board / D1 · LED_5050")[0] > 13' % WORLD_BOX)

    def test_a_board_changed_while_isolated_away_shows_new_under_the_mouse(self):
        self.open_board()
        self.isolate(PLATE)
        self.page.mouse.move(0, 0)
        spot = "CARTESIAN_POINT('',(32.,15.,0.))"
        self.project.touch('board.step', BOARD.replace(spot, "CARTESIAN_POINT('',(36.,15.,0.))"))
        self.until('() => viewer.parts.files.get("Board").later')
        self.assertTrue(self.ev('() => viewer.parts.leaves.get("Board / D1 · LED_5050").obj != null'), 'its parts keep their meshes')
        self.at('Board').locator('.name').hover()          # the faint look reads the new version
        self.until('(f) => (%s)("Board / D1 · LED_5050")[0] > 13' % WORLD_BOX)
        self.until('(p) => viewer.parts.peeks(viewer.parts.leaves.get(p))', 'Board / D1 · LED_5050')
        self.page.mouse.move(0, 0)
        self.assertEqual(set(self.board().values()), {'hidden'})

    def test_a_part_hidden_before_is_not_hidden_by_isolate(self):
        self.open_board()
        self.ev('() => viewer.parts.set([viewer.parts.leaves.get("Board / PCB")], "hidden")')
        self.page.wait_for_function('''() => { const k = Object.keys(localStorage).find((k) => k.startsWith('view:'));
          return k && JSON.parse(localStorage.getItem(k)).parts?.states?.["Board / PCB"] === 'hidden'; }''')
        held = self.hold_board_and_reload()               # PCB's state only kept while the board is read
        self.ev('(p) => viewer.parts.isolate([p])', PLATE)
        self.read_board(held)
        self.unfold('Board')
        title = lambda p: self.at(p).locator('.name').get_attribute('title')
        self.assertEqual(title('Board / PCB'), 'Board / PCB', 'hidden before Isolate')
        self.assertEqual(title('Board / U1 · SOIC-8'), 'Board / U1 · SOIC-8\nHidden by Isolate')
        self.unisolate_all()
        self.assertEqual(self.board()['Board / PCB'], 'hidden')
        self.assertEqual(self.board()['Board / U1 · SOIC-8'], 'shown')

    def test_a_file_read_while_isolated_goes_back_with_unisolate(self):
        self.open_board()
        self.assertIn('Isolate', self.right_click_row('Red board'))
        self.assertEqual(self.ev('() => viewer.parts.leaves.get("Red board")?.step'), 'board.step', 'not read yet')
        self.choose('Isolate')                            # hidden, not read: shown and read now
        self.until('() => viewer.parts.leaves.has("Red board / PCB")')
        red = self.board('Red board')
        self.assertEqual(set(red.values()), {'shown'})
        self.assertEqual(set(self.board().values()) | set(self.states([PLATE])), {'hidden'})
        self.unisolate_all()
        self.assertEqual(set(self.board('Red board').values()), {'hidden'}, 'each of its parts hidden again')
        self.assertEqual(set(self.board().values()) | set(self.states([PLATE])), {'shown'})

if __name__ == '__main__':
    unittest.main()
