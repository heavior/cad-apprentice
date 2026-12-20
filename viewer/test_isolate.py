"""Browser tests for Isolate, Unisolate and Unisolate All (parts.js, menu.js, app.js; R22): the right-click
menus in the parts list and the 3D view, picking rows with ⌘-click, what Isolate hides and Unisolate puts
back, the eye while isolated, a reload, a live reload, and STEP files read later.

Run from this folder (needs uv):

    uv run -q --with playwright==1.61.0 python -m unittest test_isolate
"""
import json
import unittest

import test_viewer as tv
from test_viewer import LOADED, HELPERS, PLATE, POST, BAR, HOOK, WIDE, step_view
from test_parts_list import SharedPage, ListBase, DecalsBase, TEN, leaf
from test_measure import Tool


def setUpModule():
    tv.setUpModule()


def tearDownModule():
    tv.tearDownModule()


ALL = [PLATE, POST, 'Arm / Bar', 'Arm / Hook']
MENU = '() => [...document.querySelectorAll(".menu button")].map((b) => b.textContent)'
MENU_BOX = '''() => { const m = document.querySelector('.menu'); if (!m) return null; const r = m.getBoundingClientRect();
  return { left: r.left, top: r.top, right: r.right, bottom: r.bottom, w: innerWidth, h: innerHeight }; }'''
# Every state a part is painted with, in order, from now on.
LOG = '''() => { const p = viewer.parts; window.painted = [];
  if (!p.paint0) { p.paint0 = p.paint; p.paint = function (l) { window.painted.push([l.path, l.state]); return p.paint0.call(this, l); }; } }'''
UNISOLATE = '() => { viewer.parts.isolation = null; viewer.parts.picks.clear(); }'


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
        self.page.keyboard.press('Escape')        # a menu left open by a failed test
        self.ev(UNISOLATE)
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
        self.unisolate_all()
        self.assertEqual(self.view_now(), before)

    def test_isolate_a_group_keeps_its_parts_states(self):
        self.set_states({'Arm / Hook': 'hidden', 'Arm / Bar': 'ghost'})
        self.isolate('Arm')
        self.assertEqual(self.all_states(), {PLATE: 'hidden', POST: 'hidden', 'Arm / Bar': 'ghost', 'Arm / Hook': 'hidden'})
        self.unisolate_all()
        self.assertEqual(self.all_states(), {PLATE: 'shown', POST: 'shown', 'Arm / Bar': 'ghost', 'Arm / Hook': 'hidden'})

    def test_isolate_a_part_in_a_folded_group(self):
        self.isolate('Arm / Bar')
        self.at('Arm').locator('.fold').click()
        self.off()
        self.assertEqual(self.all_states(), {PLATE: 'hidden', POST: 'hidden', 'Arm / Bar': 'shown', 'Arm / Hook': 'hidden'})
        self.assertEqual(self.right_click_row('Arm'), ['Isolate', 'Unisolate All'])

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
        self.assertEqual(self.right_click_row(POST), ['Unisolate', 'Unisolate All'])
        self.choose('Unisolate')
        self.assertEqual(self.all_states(), {PLATE: 'hidden', POST: 'shown', 'Arm / Bar': 'shown', 'Arm / Hook': 'ghost'},
                         'a part hidden before stays hidden; a see-through one comes back see-through')
        self.assertIsNone(self.iso())
        self.assertEqual(self.right_click_row(POST), ['Isolate'], 'nothing to undo now')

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

    def test_hidden_by_isolate_in_the_rows_tooltip(self):
        self.set_states({PLATE: 'hidden'})
        self.isolate(POST)
        title = lambda p: self.at(p).locator('.name').get_attribute('title')
        self.assertEqual(title('Arm / Bar'), 'Arm / Bar\nHidden by Isolate')
        self.assertEqual(title('Arm'), 'Arm\nHidden by Isolate')
        self.assertEqual(title(PLATE), PLATE, 'hidden before: not by Isolate')
        self.assertEqual(title(POST), POST)
        self.unisolate_all()
        self.assertEqual(title('Arm / Bar'), 'Arm / Bar')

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
        self.assertEqual(self.right_click_row('Arm'), ['Unisolate', 'Unisolate All'])
        self.page.keyboard.press('Escape')
        self.assertEqual(self.right_click_row('Arm / Bar'), ['Isolate', 'Unisolate', 'Unisolate All'])
        self.choose('Isolate')
        self.assertEqual(self.all_states(), {PLATE: 'hidden', POST: 'hidden', 'Arm / Bar': 'shown', 'Arm / Hook': 'hidden'})
        self.unisolate_all()
        self.assertEqual(set(self.all_states().values()), {'shown'})

    def test_isolate_again_never_shows_a_part_outside_both_for_a_moment(self):
        self.isolate(POST)
        self.ev(LOG)
        self.isolate('Arm / Bar')
        painted = self.ev('() => window.painted')
        self.assertEqual({s for p, s in painted if p in (PLATE, 'Arm / Hook')}, {'hidden'})
        self.assertEqual(self.all_states(), {PLATE: 'hidden', POST: 'hidden', 'Arm / Bar': 'shown', 'Arm / Hook': 'hidden'})

    # ----- the list's menu -----
    def test_list_menu_items(self):
        self.assertEqual(self.right_click_row(POST), ['Isolate'])
        self.page.keyboard.press('Escape')
        self.assertEqual(self.right_click_row('Arm'), ['Isolate'])
        self.choose('Isolate')
        self.assertEqual(self.right_click_row(POST), ['Isolate', 'Unisolate All'])
        self.page.keyboard.press('Escape')
        self.assertEqual(self.right_click_row('Arm / Hook'), ['Isolate', 'Unisolate', 'Unisolate All'])
        self.page.keyboard.press('Escape')
        self.assertEqual(self.right_click_row('Arm'), ['Unisolate', 'Unisolate All'])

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

    def test_menu_keys(self):
        self.right_click_row(POST)
        self.assertTrue(self.ev('() => document.activeElement.classList.contains("menu")'))
        self.page.keyboard.press('ArrowDown')
        self.assertEqual(self.ev('() => document.activeElement.textContent'), 'Isolate')
        self.page.keyboard.press('Enter')
        self.assertEqual(self.menu(), [])
        self.assertEqual(self.iso()['targets'], [POST])

    def test_one_menu_at_a_time(self):
        self.right_click_row(POST)
        self.right_click_row(PLATE)
        self.assertEqual(self.ev('() => document.querySelectorAll(".menu").length'), 1)

    def test_a_menu_open_across_a_redraw_isolates_the_right_part(self):
        self.right_click_row('Arm / Bar')
        self.ev('() => { viewer.parts.apply(viewer.parts.data); }')     # as a poll does: the rows are new
        self.choose('Isolate')
        self.assertEqual(self.iso()['targets'], ['Arm / Bar'])
        self.assertEqual(self.all_states()['Arm / Bar'], 'shown')
        self.assertEqual(self.all_states()[POST], 'hidden')

    # ----- picking rows -----
    def test_command_click_picks_rows_to_isolate_together(self):
        self.at(POST).locator('.name').click(modifiers=['Meta'])
        self.at('Arm / Hook').locator('.name').click(modifiers=['Meta'])
        self.assertEqual(self.picked(), [POST, 'Arm / Hook'])
        self.at(PLATE).locator('.name').click(modifiers=['Meta'])
        self.at(PLATE).locator('.name').click(modifiers=['Meta'])       # a second click lets it go
        self.assertEqual(self.picked(), [POST, 'Arm / Hook'])
        self.at(PLATE).locator('.eye').click()                         # an eye keeps the picks
        self.at(PLATE).locator('.eye').click()
        self.at(PLATE).locator('.eye').click()
        self.assertEqual(self.picked(), [POST, 'Arm / Hook'])
        self.isolate('Arm / Hook')
        self.assertEqual(self.all_states(), {PLATE: 'hidden', POST: 'shown', 'Arm / Bar': 'hidden', 'Arm / Hook': 'shown'})
        self.assertEqual(sorted(self.iso()['targets']), sorted([POST, 'Arm / Hook']))
        self.assertEqual(self.picked(), [], 'a command lets go of the picks')
        self.assertEqual(self.right_click_row(POST), ['Isolate', 'Unisolate', 'Unisolate All'],
                         'one of several targets is not the whole isolation')

    def test_right_click_on_a_row_not_picked_isolates_only_it(self):
        self.at(POST).locator('.name').click(modifiers=['Meta'])
        self.at(PLATE).locator('.name').click(modifiers=['Meta'])
        self.isolate('Arm / Bar')
        self.assertEqual(self.iso()['targets'], ['Arm / Bar'])
        self.assertEqual(self.picked(), [])

    def test_a_plain_click_or_esc_lets_go_of_the_picks(self):
        self.at(POST).locator('.name').click(modifiers=['Meta'])
        self.at(PLATE).locator('.name').click()
        self.assertEqual(self.picked(), [])
        self.at(POST).locator('.name').click(modifiers=['Meta'])
        self.off()
        self.page.keyboard.press('Escape')
        self.assertEqual(self.picked(), [])

    def test_picked_rows_are_darker_than_the_hover(self):
        self.at(POST).locator('.name').click(modifiers=['Meta'])
        bg = lambda p: self.ev('(p) => getComputedStyle([...document.querySelectorAll("#parts .row")].find((r) => r.dataset.path === p)).backgroundColor', p)
        self.at(PLATE).hover()
        self.assertEqual(bg(PLATE), 'rgb(241, 243, 245)')
        self.assertEqual(bg(POST), 'rgb(227, 231, 235)')

    # ----- the view's menu -----
    def test_right_click_a_part_in_the_view(self):
        post = self.ev('() => T.screen([-20, 0, 50])')
        self.assertEqual(self.right_click(*post), ['Isolate'])
        self.choose('Isolate')
        self.assertEqual(self.iso()['targets'], [POST])
        self.assertEqual(self.right_click(*post), ['Unisolate All'], 'the whole isolation: nothing to isolate')
        self.page.keyboard.press('Escape')
        self.assertEqual(self.right_click(*self.empty_spot()), ['Unisolate All'])
        self.choose('Unisolate All')
        self.assertEqual(set(self.all_states().values()), {'shown'})
        self.assertEqual(self.right_click(*self.empty_spot()), [], 'empty space with nothing isolated: no menu')

    def test_right_click_a_see_through_part(self):
        self.set_states({POST: 'ghost'})
        self.assertEqual(self.right_click(*self.ev('() => T.screen([-20, 0, 50])')), ['Isolate'])
        self.choose('Isolate')
        self.assertEqual(self.all_states(), {PLATE: 'hidden', POST: 'ghost', 'Arm / Bar': 'hidden', 'Arm / Hook': 'hidden'})

    def test_a_right_drag_moves_the_view_and_opens_no_menu(self):
        s = self.ev('() => T.screen([-20, 0, 50])')
        before = self.view_now()
        self.drag(s, (s[0] + 40, s[1] + 20), button='right')
        self.assertEqual(self.menu(), [])
        self.assertNotEqual(self.view_now(), before)

    def test_ctrl_click_on_a_mac_opens_the_menu_and_does_not_turn_the_view(self):
        self.assertTrue(self.ev('() => /mac/i.test(navigator.platform)'), 'runs on a Mac')
        s = self.ev('() => T.screen([-20, 0, 50])')
        q = self.state()['q']
        kb = self.page.keyboard
        kb.down('Control')
        self.page.mouse.click(*s)
        kb.up('Control')
        self.assertEqual(self.menu(), ['Isolate'])
        self.assertEqual(self.state()['q'], q)
        self.page.keyboard.press('Escape')
        kb.down('Control')
        self.drag(s, (s[0] + 40, s[1] + 20))
        kb.up('Control')
        self.assertEqual(self.state()['q'], q, 'a Ctrl-drag moves the view, as a right drag, and never turns it')
        self.assertEqual(self.menu(), [])

    def test_no_tip_beside_the_menu(self):
        post = self.ev('() => T.screen([-20, 0, 50])')
        self.right_click(*post)
        self.page.mouse.move(post[0] + 2, post[1] + 2)
        self.page.wait_for_timeout(200)
        self.assertTrue(self.page.is_hidden('#tip'))

    # ----- the menu and the other tools -----
    def test_esc_in_a_menu_leaves_measure_and_its_pick(self):
        self.page.click('#t-measure')
        self.addCleanup(lambda: self.ev('() => viewer.measure.on && document.getElementById("t-measure").click()'))
        plate = self.ev('() => T.screen([30, 15, 6])')
        self.page.mouse.click(*plate)
        self.until('() => viewer.measure.picks.length === 1')
        self.assertEqual(self.right_click(*plate), ['Isolate'])
        self.page.keyboard.press('Escape')
        self.assertEqual(self.menu(), [])
        self.assertTrue(self.ev('() => viewer.measure.on'))
        self.assertEqual(self.ev('() => viewer.measure.picks.length'), 1, 'the pick stays: one Esc does one thing')

    def test_a_right_click_while_commenting_opens_no_menu_in_the_view(self):
        self.page.click('#t-comment')
        self.addCleanup(lambda: self.ev('() => viewer.notes.isOpen && viewer.notes.cancel(false)'))
        self.until('() => document.body.classList.contains("commenting")')
        self.right_click(*self.ev('() => T.screen([-20, 0, 50])'))
        self.assertEqual(self.menu(), [])

    # ----- the window's edges -----
    def test_the_menu_stays_inside_the_window(self):
        self.isolate(POST)                       # so empty space has a menu too
        for w, h in ((1600, 900), (900, 700), (600, 800), (400, 760)):
            self.page.set_viewport_size({'width': w, 'height': h})
            self.until('(w) => innerWidth === w', w)
            for x, y in ((w - 4, h // 2), (w // 2, h - 4), (w - 4, h - 4), (4, h // 2)):
                if not self.ev('([x, y]) => document.elementFromPoint(x, y) === viewer.view.canvas', [x, y]):
                    continue
                self.assertEqual(self.right_click(x, y), ['Unisolate All'], (w, x, y))
                b = self.ev(MENU_BOX)
                self.assertTrue(8 <= b['left'] and b['right'] <= w - 8 and 8 <= b['top'] and b['bottom'] <= h - 8, (w, x, y, b))
                self.page.keyboard.press('Escape')
            rows = self.paths()
            self.at(rows[-1]).locator('.name').click(button='right')
            b = self.ev(MENU_BOX)
            self.assertTrue(8 <= b['left'] and b['right'] <= w - 8 and 8 <= b['top'] and b['bottom'] <= h - 8, (w, b))
            self.page.keyboard.press('Escape')
        self.page.set_viewport_size(WIDE)


# =============================================================================================
class IsolateDecalsTest(Menus, DecalsBase):
    """A decal isn't a part: its row and the Decals group offer only Unisolate All."""

    def test_decal_rows(self):
        self.open()
        self.assertEqual(self.right_click_row(TEN), [], 'nothing to offer with nothing isolated')
        self.assertEqual(self.right_click_row('Decals'), [])
        self.isolate('Plate')
        self.assertEqual(self.states(['Tube', 'Plate']), ['hidden', 'shown'])
        self.assertEqual(self.right_click_row(TEN), ['Unisolate All'])
        self.page.keyboard.press('Escape')
        self.at(TEN).locator('.name').click(modifiers=['Meta'])
        self.assertEqual(self.picked(), [], 'a decal is not picked')
        self.assertEqual(self.right_click_row('Decals'), ['Unisolate All'])
        self.choose('Unisolate All')
        self.assertEqual(self.states(['Tube', 'Plate']), ['shown', 'shown'])


# =============================================================================================
class IsolateReloadTest(Menus, ListBase):
    """A reload and a live reload while isolated."""
    fresh_project = True

    def reload(self):
        self.page.wait_for_timeout(700)
        self.page.reload()
        self.page.wait_for_function(LOADED, timeout=30000)
        self.page.evaluate(HELPERS)

    def test_a_reload_keeps_the_isolation(self):
        self.open()
        self.set_states({'Arm / Hook': 'ghost'})
        self.isolate(POST)
        self.at(PLATE).locator('.eye').click()          # shown with the eye while isolated
        self.off()
        self.reload()
        self.assertEqual(self.iso()['targets'], [POST])
        self.assertEqual(self.all_states(), {PLATE: 'shown', POST: 'shown', 'Arm / Bar': 'hidden', 'Arm / Hook': 'hidden'})
        self.unisolate_all()
        self.assertEqual(self.all_states(), {PLATE: 'shown', POST: 'shown', 'Arm / Bar': 'shown', 'Arm / Hook': 'ghost'})
        self.reload()
        self.assertIsNone(self.iso())

    def test_a_new_part_while_isolated_is_hidden_and_comes_back(self):
        self.open()
        self.isolate(POST)
        self.edit_view(lambda d: d['parts'].append(leaf('New', 'stl/post.stl', '#123456')))
        self.until('() => viewer.parts.leaves.has("New")')
        self.assertEqual(self.states(['New', POST, PLATE]), ['hidden', 'shown', 'hidden'])
        self.unisolate_all()
        self.assertEqual(self.states(['New', POST, PLATE]), ['shown', 'shown', 'shown'])

    def test_a_target_gone_for_a_while_is_waited_for(self):
        self.open()
        self.isolate(POST)
        data = json.loads((self.project.dir / 'view.json').read_text())
        self.edit_view(lambda d: d['parts'].pop(1))
        self.until('(p) => !viewer.parts.leaves.has(p)', POST)
        self.assertEqual(self.iso()['targets'], [POST], 'the isolation does not end by itself')
        self.project.touch('view.json', json.dumps(data))
        self.until('(p) => viewer.parts.leaves.has(p)', POST)
        self.assertEqual(self.states([POST, PLATE]), ['shown', 'hidden'])

    def test_a_broken_kept_isolation_is_ignored(self):
        self.open()
        self.isolate(POST)
        self.page.wait_for_timeout(700)
        self.ev('''() => { const k = Object.keys(localStorage).find((k) => k.startsWith('view:')); const m = JSON.parse(localStorage.getItem(k));
          m.parts.isolation = { targets: [5], changed: { x: ['up', 'down'] } }; localStorage.setItem(k, JSON.stringify(m));
          const put = () => localStorage.setItem(k, JSON.stringify(m));     // after the page's own writes
          addEventListener('pagehide', put); document.addEventListener('visibilitychange', put); }''')
        self.page.reload()
        self.page.wait_for_function(LOADED, timeout=30000)
        self.assertIsNone(self.iso())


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
        self.page.wait_for_timeout(700)
        self.page.reload()
        self.page.wait_for_function(LOADED, timeout=30000)
        self.page.evaluate(HELPERS)

    def board(self):
        return self.ev('() => Object.fromEntries([...viewer.parts.leaves.values()].filter((l) => l.path.startsWith("Board")).map((l) => [l.path, l.state]))')

    def test_a_board_isolated_away_and_back_over_a_reload(self):
        self.open_board()
        self.ev('() => viewer.parts.set([viewer.parts.leaves.get("Board / PCB")], "hidden")')
        self.ev('() => viewer.parts.set([viewer.parts.leaves.get("Board / U1 · SOIC-8")], "ghost")')
        before = self.board()
        self.isolate(PLATE)
        self.reload()
        self.assertEqual(self.ev('() => viewer.parts.leaves.get("Board")?.step'), 'board.step', 'hidden, so not read')
        self.assertEqual(self.states(['Board', PLATE]), ['hidden', 'shown'])
        self.unisolate_all()
        self.until('() => viewer.parts.leaves.has("Board / PCB")')
        self.assertEqual(self.board(), before, 'the part hidden before stays hidden; the see-through one comes back')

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
        self.isolate(PLATE)
        self.isolate('Arm')
        self.isolate(PLATE)
        self.page.wait_for_timeout(300)
        self.assertEqual(self.ev('() => viewer.parts.leaves.get("Red board")?.step'), 'board.step', 'Red board was hidden: never read')
        self.unisolate_all()
        self.assertEqual(self.states(['Red board']), ['hidden'])
        self.assertEqual(set(self.board().values()), {'shown'})


if __name__ == '__main__':
    unittest.main()
