"""Browser tests for a part's color picked from its square in the parts list (part-color.js, parts.js;
the server's half is in test_serve_more.py's ColorTest): what the pick changes, where it is kept, what
stays after a reload, a failed save, STEP files and the Customizer's preview.

The browser's color picker is a window of its own: most tests set the input's value and send its
events, as the picker does; test_the_browsers_own_picker works the real one with keys.

Run from this folder (needs uv):

    uv run -q --no-project --with playwright==1.61.0 python -m unittest test_part_color
"""
import json
import threading
import unittest
from unittest import mock

import serve
import test_viewer as tv
from test_viewer import PLATE, POST, LOADED, HELPERS, step_view
from test_parts_list import ListBase


def setUpModule():
    tv.setUpModule()


def tearDownModule():
    tv.tearDownModule()


BAR = 'Arm / Bar'
HOOK = 'Arm / Hook'
MOVE = '''(v) => { const i = document.querySelector('.color-pick'); i.value = v; i.dispatchEvent(new Event('input', { bubbles: true })); }'''
CLOSE = '''() => document.querySelector('.color-pick').dispatchEvent(new Event('change', { bubbles: true }))'''
MESH = '''(p) => { const m = viewer.parts.leaves.get(p).obj.children[0].material; return [m.color.getHex(), m.vertexColors]; }'''
SAVED = '() => { const c = viewer.parts.colors; return !c.sending && ![...c.picks.values()].some((p) => p.waiting); }'
POST_RGB = 'rgb(111, 143, 179)'         # the sample's own


class ColorBase(ListBase):
    fresh_project = True

    def square(self, path):
        return self.at(path).locator('.swatch')

    def shown(self, path):
        return self.square(path).evaluate('(e) => e.style.background')

    def pick(self, path, *values, close=True):
        self.square(path).click()
        for v in values:
            self.ev(MOVE, v)
        if close:
            self.ev(CLOSE)
            self.until(SAVED)

    def kept(self):
        f = self.project.dir / 'view-style.json'
        return json.loads(f.read_text(encoding='utf-8')) if f.exists() else None

    def style(self, data):
        self.project.touch('view-style.json', json.dumps(data))

    def reload(self):
        self.page.reload()
        self.page.wait_for_function(LOADED, timeout=30000)
        self.page.evaluate(HELPERS)

    def picks(self):
        return self.ev('() => viewer.parts.colors.picks.size')

    def sent(self):
        """The colors the page sends from now on."""
        got = []
        self.page.on('request', lambda r: got.append(r.post_data_json['color']) if r.url.endswith('/color') else None)
        return got

    def hold_the_wait(self):
        """The wait before a save (300 ms) runs out only when the test calls waited()."""
        self.ev("""() => { const set = window.setTimeout, clear = window.clearTimeout, held = new Map(); let n = -1;
          window.setTimeout = (f, ms, ...a) => { if (ms !== 300) return set(f, ms, ...a); held.set(n, f); return n--; };
          window.clearTimeout = (id) => { if (!held.delete(id)) clear(id); };
          window.waited = () => { const all = [...held.values()]; held.clear(); all.forEach((f) => f()); return all.length; }; }""")


class PickTest(ColorBase):
    def test_a_pick_colors_the_part_its_square_and_the_file_and_survives_a_reload(self):
        self.open()
        self.pick(POST, '#cc3366')
        self.assertEqual(self.ev(MESH, POST), [0xcc3366, False])
        self.assertEqual(self.shown(POST), 'rgb(204, 51, 102)')
        self.assertIn('#cc3366', self.square(POST).get_attribute('title'))
        self.assertEqual(self.kept(), {POST: {'color': '#cc3366'}})
        self.reload()
        self.assertEqual((self.shown(POST), self.ev(MESH, POST)[0]), ('rgb(204, 51, 102)', 0xcc3366))
        self.assertEqual(self.shown(PLATE), 'rgb(185, 190, 196)', 'the other parts keep theirs')

    def test_the_picker_opens_on_the_parts_color_at_its_square(self):
        self.open()
        self.square(BAR).click()
        got = self.ev('''() => { const i = document.querySelector('.color-pick'), a = i.getBoundingClientRect();
          return [i.type, i.value, a.left, a.top, document.querySelectorAll('.color-pick').length]; }''')
        at = self.square(BAR).bounding_box()
        self.assertEqual(got[:2], ['color', '#d9a441'])
        self.assertNear(got[2:4], (at['x'], at['y']), 1)
        self.square(HOOK).click()
        self.assertEqual(self.ev('() => [...document.querySelectorAll(".color-pick")].map((i) => i.value)'), ['#7fa66a'])

    def test_the_part_changes_while_picking_and_is_saved_without_closing_the_picker(self):
        self.open()
        self.pick(POST, '#101010', '#202020', '#303030', close=False)
        self.assertEqual(self.ev(MESH, POST)[0], 0x303030)
        self.until(SAVED)
        self.assertEqual(self.kept(), {POST: {'color': '#303030'}})

    def test_only_the_last_of_many_moves_is_sent(self):
        self.open()
        self.hold_the_wait()
        sent = self.sent()
        self.square(POST).click()
        self.ev("""() => { const i = document.querySelector('.color-pick');
          for (let k = 1; k < 60; k++) { i.value = '#0000' + k.toString(16).padStart(2, '0'); i.dispatchEvent(new Event('input')); } }""")
        self.assertEqual(self.ev('() => waited()'), 1, 'each move starts the wait again')
        self.until(SAVED)
        self.assertEqual(sent, ['#00003b'])

    def test_closing_the_picker_saves_at_once(self):
        self.open()
        self.hold_the_wait()
        sent = self.sent()
        self.square(POST).click()
        self.ev("""() => { const i = document.querySelector('.color-pick'); i.value = '#cc3366'; i.dispatchEvent(new Event('change')); }""")
        self.until(SAVED)
        self.assertEqual((sent, self.kept()), (['#cc3366'], {POST: {'color': '#cc3366'}}))

    def test_back_at_the_start_after_a_save_drops_the_color(self):
        self.open()
        self.pick(POST, '#cc3366', close=False)
        self.until(SAVED)
        self.assertEqual(self.kept(), {POST: {'color': '#cc3366'}})
        self.ev(MOVE, '#6f8fb3')
        self.ev(CLOSE)
        self.until(SAVED)
        self.assertEqual((self.shown(POST), self.kept() or None), (POST_RGB, None))

    def test_opening_and_closing_changes_nothing(self):
        self.open()
        self.pick(POST)
        self.assertEqual((self.shown(POST), self.kept(), self.picks()), (POST_RGB, None, 0))

    def test_back_at_the_start_leaves_no_color_of_its_own(self):
        self.open()
        self.pick(POST, '#cc3366', '#6f8fb3')
        self.assertEqual((self.shown(POST), self.kept()), (POST_RGB, None))

    def test_back_at_a_color_it_had_of_its_own_keeps_it(self):
        self.style({POST: {'color': '#112233', 'see_through': True}})
        self.open()
        self.pick(POST, '#cc3366', '#112233')
        self.assertEqual(self.kept(), {POST: {'color': '#112233', 'see_through': True}})
        self.pick(POST, '#445566')
        self.pick(POST, '#cc3366', '#445566')
        self.assertEqual(self.kept()[POST]['color'], '#445566', 'and one picked on this page')

    def test_a_part_with_a_groups_color_gets_its_own_entry(self):
        self.style({'Arm': {'color': '#112233'}})
        self.open()
        self.pick(BAR, '#cc3366')
        self.assertEqual(self.kept(), {'Arm': {'color': '#112233'}, BAR: {'color': '#cc3366'}})
        self.reload()
        self.assertEqual((self.shown(BAR), self.shown(HOOK)), ('rgb(204, 51, 102)', 'rgb(17, 34, 51)'))

    def test_a_pick_moves_no_other_parts_turn_in_the_palette(self):
        self.edit_view(lambda d: [p.pop('color', None) for p in d['parts'] + d['parts'][2]['children']])
        self.open()
        before = [r['swatch'] for r in self.rows()]
        self.pick(PLATE, '#cc3366')
        self.reload()
        after = [r['swatch'] for r in self.rows()]
        self.assertEqual((after[0], after[1:]), ('rgb(204, 51, 102)', before[1:]))

    def test_twins_are_colored_apart(self):
        self.edit_view(lambda d: d['parts'].append(dict(d['parts'][1])))
        self.open()
        self.pick(POST + ' (2)', '#cc3366')
        self.reload()
        self.assertEqual((self.shown(POST), self.shown(POST + ' (2)')), (POST_RGB, 'rgb(204, 51, 102)'))

    def test_a_folded_groups_part_and_a_redrawn_list(self):
        self.open()
        self.pick(BAR, '#cc3366', close=False)
        self.at('Arm').locator('.fold').click()             # the row goes while the picker is open
        self.ev(MOVE, '#ddeeff')
        self.ev(CLOSE)
        self.until(SAVED)
        self.assertEqual(self.ev(MESH, BAR)[0], 0xddeeff)
        self.at('Arm').locator('.fold').click()
        self.assertEqual(self.shown(BAR), 'rgb(221, 238, 255)')
        self.assertEqual(self.kept(), {BAR: {'color': '#ddeeff'}})

    def test_a_hidden_part_keeps_its_pick_until_shown(self):
        self.open()
        self.set_states({POST: 'hidden'})
        self.pick(POST, '#cc3366')
        self.off()
        self.assertEqual(self.states([POST]), ['hidden'])
        self.set_states({POST: 'shown'})
        self.assertEqual(self.ev(MESH, POST)[0], 0xcc3366)


    def test_a_part_with_the_path_of_a_part_in_a_group(self):
        # "A / B" the part and B the group in A: one path for both, and the group's row has no square
        def change(d):
            d['parts'] = [{'name': 'A', 'children': [{'name': 'B', 'children': [dict(d['parts'][1], name='C')]}]}, dict(d['parts'][0], name='A / B')]
        self.edit_view(change)
        self.open()
        square = self.page.locator('#parts .row').last.locator('.swatch')
        square.click()
        self.ev(MOVE, '#cc3366')
        self.until(SAVED)
        self.assertEqual((square.evaluate('(e) => e.style.background'), self.kept()), ('rgb(204, 51, 102)', {'A / B': {'color': '#cc3366'}}))


class FileTest(ColorBase):
    """The pick and the file: a scene that comes in later, the agent's own changes, a failed save."""

    def test_the_file_takes_over_once_the_scene_has_the_pick(self):
        self.open()
        self.pick(POST, '#cc3366')
        self.until('() => viewer.parts.colors.picks.size === 0', timeout=15000)
        self.assertEqual(self.shown(POST), 'rgb(204, 51, 102)')
        self.style({POST: {'color': '#112233'}})            # the agent changes it
        self.until('(p) => viewer.parts.leaves.get(p).color === 0x112233', POST, timeout=15000)
        self.assertEqual(self.shown(POST), 'rgb(17, 34, 51)')

    def test_a_scene_asked_for_before_the_save_doesnt_take_the_pick_back(self):
        self.open()
        self.ev('''() => { const f = window.fetch; window.held = null;
          window.fetch = async (u, ...a) => { const r = await f(u, ...a); if (u === 'scene.json' && !window.held) { await new Promise((ok) => { window.held = ok; }); } return r; }; }''')
        self.until('() => !!window.held', timeout=10000)
        self.pick(POST, '#cc3366')
        self.ev("""() => { const c = viewer.parts.colors, f = c.settle; c.settle = (a) => { f.call(c, a); window.settled = true; }; window.held(); }""")
        self.until('() => window.settled')
        self.assertEqual(self.shown(POST), 'rgb(204, 51, 102)')

    def test_a_scene_between_a_move_and_its_save_loses_nothing(self):
        self.open()
        self.pick(POST, '#cc3366')
        self.square(POST).click()
        self.ev("""() => { const i = document.querySelector('.color-pick'); i.value = '#445566'; i.dispatchEvent(new Event('input'));
          viewer.parts.colors.settle(performance.now()); }""")
        self.assertEqual(self.shown(POST), 'rgb(68, 85, 102)')
        self.until(SAVED)
        self.assertEqual(self.kept(), {POST: {'color': '#445566'}})

    def test_the_list_laid_again_during_a_pick_keeps_it(self):
        # as when a STEP file has been read: the scene on the page doesn't have the pick yet
        self.open()
        self.pick(POST, '#cc3366', close=False)
        self.ev('() => viewer.parts.apply(viewer.parts.data)')
        self.assertEqual((self.shown(POST), self.ev(MESH, POST)[0]), ('rgb(204, 51, 102)', 0xcc3366))

    def test_a_late_event_of_the_last_picker_colors_nothing(self):
        self.open()
        self.square(POST).click()
        self.ev('() => { window.late = document.querySelector(".color-pick"); }')
        self.square(BAR).click()
        self.ev('() => { late.value = "#cc3366"; late.dispatchEvent(new Event("input")); late.dispatchEvent(new Event("change")); }')
        self.assertEqual((self.shown(POST), self.shown(BAR), self.picks()), (POST_RGB, 'rgb(217, 164, 65)', 0))

    def test_a_failed_save_says_why_and_puts_the_color_back(self):
        self.open()
        self.pick(BAR, '#aabbcc')                           # this one is saved
        self.project.touch('view-style.json', '{"broken": ')
        self.pick(BAR, '#cc3366')
        self.pick(POST, '#cc3366')
        toast = self.ev('() => document.body.innerText')
        self.assertIn("Couldn't save the color: view-style.json is not valid JSON", toast)
        self.assertEqual((self.shown(BAR), self.shown(POST)), ('rgb(170, 187, 204)', POST_RGB))
        self.assertEqual(self.ev(MESH, POST)[0], 0x6f8fb3)
        self.assertEqual((self.project.dir / 'view-style.json').read_text(), '{"broken": ')
        self.style({BAR: {'color': '#112233'}})             # mended by the agent, with a color of its own
        self.until('(p) => viewer.parts.leaves.get(p).color === 0x112233', BAR)

    def test_a_stopped_server_puts_the_color_back(self):
        self.open(routes=[('**/color', lambda r: r.abort())])
        self.pick(POST, '#cc3366')
        self.assertIn("Couldn't save the color: the viewer stopped", self.ev('() => document.body.innerText'))
        self.assertEqual((self.shown(POST), self.picks()), (POST_RGB, 0))

    def held_save(self):
        """The first save waits in the server until the test lets it go; the others go through."""
        real, first, go, ended = serve.save_color, threading.Event(), threading.Event(), threading.Event()
        calls = []

        def save(project, body, taken):
            calls.append(json.loads(body)['color'])
            if len(calls) == 1:
                first.set()
                go.wait(20)
                try:
                    real(project, body, taken)
                finally:
                    ended.set()
                return
            real(project, body, taken)

        def let_go():
            go.set()
            if first.is_set():
                self.assertTrue(ended.wait(20), 'the held save never ended')
        patch = mock.patch.object(serve, 'save_color', save)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(let_go)
        return first, let_go, calls

    def test_a_pick_during_a_failing_save_stays(self):
        held = []
        self.open(routes=[('**/color', lambda r: held.append(r) if not held else r.continue_())])
        self.pick(POST, '#cc3366', close=False)
        self.ev(CLOSE)
        self.wait_page(lambda: held)
        self.ev(MOVE, '#445566')
        held[0].abort()
        self.until(SAVED)
        self.assertEqual((self.shown(POST), self.kept()), ('rgb(68, 85, 102)', {POST: {'color': '#445566'}}))

    def wait_page(self, check):
        for _ in range(500):
            if check():
                return
            self.page.wait_for_timeout(20)
        self.fail('waited 10 s')

    def test_saves_go_one_at_a_time(self):
        self.open()
        first, let_go, calls = self.held_save()
        sent = self.sent()
        self.pick(POST, '#cc3366', close=False)
        self.ev(CLOSE)
        self.wait_page(first.is_set)
        self.ev(MOVE, '#445566')
        self.ev(CLOSE)
        self.page.wait_for_timeout(500)
        self.assertEqual((sent, calls), (['#cc3366'], ['#cc3366']))
        let_go()
        self.until(SAVED)
        self.assertEqual((calls, self.kept()), (['#cc3366', '#445566'], {POST: {'color': '#445566'}}))

    def test_a_reload_right_after_the_pick_keeps_it(self):
        self.open()
        self.hold_the_wait()                                # the reload comes before the wait ends
        self.pick(POST, '#cc3366', close=False)
        self.pick(BAR, '#445566', close=False)
        self.assertIsNone(self.kept())
        # Playwright's routing of requests can drop the saves a page sends as it goes away, though a
        # browser without it sends them. So the routes are off while the page is left.
        self.ctx.unroute_all(behavior='wait')
        self.page.unroute_all(behavior='wait')
        try:
            self.page.goto('about:blank')
            self.wait_page(lambda: self.kept() == {POST: {'color': '#cc3366'}, BAR: {'color': '#445566'}})
        finally:
            tv.routed(self.ctx)
        self.page.go_back()
        self.page.wait_for_function(LOADED, timeout=30000)
        self.page.evaluate(HELPERS)
        self.until('() => viewer.parts.colors.picks.size === 0', timeout=15000)
        self.assertEqual((self.shown(POST), self.shown(BAR)), ('rgb(204, 51, 102)', 'rgb(68, 85, 102)'))

    def test_a_reload_during_a_save_keeps_the_later_color(self):
        self.open()
        first, let_go, calls = self.held_save()
        self.pick(POST, '#cc3366', close=False)
        self.ev(CLOSE)
        self.wait_page(first.is_set)
        self.ev(MOVE, '#445566')
        self.reload()
        self.wait_page(lambda: self.kept() == {POST: {'color': '#445566'}})
        let_go()                                            # the first one lands after the second
        self.assertEqual((calls, self.kept()), (['#cc3366', '#445566'], {POST: {'color': '#445566'}}))

    def test_a_pick_after_a_reload_is_saved(self):
        self.open()
        self.pick(POST, '#cc3366')
        self.pick(POST, '#445566')
        self.reload()
        self.pick(POST, '#101010')
        self.assertEqual(self.kept(), {POST: {'color': '#101010'}})

    def test_a_pick_while_a_mark_holds_the_view(self):
        self.open()
        self.page.click('#t-comment')
        self.page.locator('#annotate').wait_for(state='visible')
        l, t, w, h = self.ev('() => { const r = viewer.notes.svg.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }')
        self.drag((l + w * .45, t + h * .45), (l + w * .55, t + h * .5))
        self.assertTrue(self.ev('() => viewer.view.locked'))
        self.pick(POST, '#cc3366')
        self.assertEqual((self.ev(MESH, POST)[0], self.kept()), (0xcc3366, {POST: {'color': '#cc3366'}}))
        self.ev('() => document.querySelector(".color-pick").remove()')      # closes the browser's picker, which has the keys
        self.page.keyboard.press('ControlOrMeta+z')
        self.assertFalse(self.ev('() => viewer.view.locked'))
        self.until('() => viewer.parts.colors.picks.size === 0')
        self.assertEqual(self.shown(POST), 'rgb(204, 51, 102)')


class ListTest(ColorBase):
    """The square among the list's other clicks and keys."""

    def test_a_double_click_on_the_square_leaves_the_view(self):
        self.open()
        before = self.view_now()
        self.square(POST).dblclick()
        self.page.wait_for_timeout(500)
        self.assertEqual(self.view_now(), before)

    def test_command_click_on_the_square_picks_the_row(self):
        self.open()
        self.square(POST).click(modifiers=['ControlOrMeta'])
        self.assertEqual(self.ev('() => [...viewer.parts.picks]'), [POST])
        self.assertEqual(self.page.locator('.color-pick').count(), 0)

    def test_the_browsers_own_picker(self):
        # Its window takes the keys while it is open: the arrows move the color, Enter keeps it,
        # Esc goes back to the color it opened on, and a second Esc closes it.
        self.open()
        keys = self.page.keyboard
        color = '() => viewer.parts.leaves.get("%s").color' % POST
        def move(key, was):
            self.square(POST).click()
            for _ in range(100):                            # the first ones come before its window is up
                keys.press(key)
                self.page.wait_for_timeout(50)
                if abs(self.ev(color) - was) > 2:
                    return
            self.fail('the picker never moved the color')
        move('ArrowRight', 0x6f8fb3)
        keys.press('Enter')
        self.until(SAVED)
        picked = self.ev(color)
        self.wait_for(lambda: self.kept() == {POST: {'color': '#%06x' % picked}})
        move('ArrowLeft', picked)
        keys.press('Escape')
        self.until('(c) => viewer.parts.leaves.get("%s").color === c' % POST, picked)
        self.until(SAVED)
        self.assertEqual(self.kept(), {POST: {'color': '#%06x' % picked}})
        keys.press('Escape')
        for _ in range(100):                                # the page has the keys again once its window is gone
            keys.press('d')
            if self.ev('() => viewer.measure.on'):
                break
            self.page.wait_for_timeout(50)
        self.assertTrue(self.ev('() => viewer.measure.on'))

    def test_groups_and_unread_step_files_have_no_square_to_click(self):
        (self.project.dir / 'board.step').write_text('ISO-10303-21;')
        self.edit_view(lambda d: d['parts'].append({'name': 'Board', 'step': 'board.step', 'hidden': True}))
        self.open()
        self.assertEqual(self.at('Arm').locator('.swatch').count(), 0)
        self.assertEqual(self.at('Board').locator('span.swatch').count(), 1)
        self.assertEqual(self.at('Board').locator('button.swatch').count(), 0)
        self.assertIn('Click: change it.', self.square(POST).get_attribute('title'))
        self.assertNotIn('Click', self.at('Board').locator('.swatch').get_attribute('title') or '')

    def test_the_squares_size_and_the_rows_height_stay(self):
        self.open()
        for size in ({'width': 1600, 'height': 900}, {'width': 900, 'height': 700}, {'width': 600, 'height': 700}, {'width': 400, 'height': 700}):
            self.page.set_viewport_size(size)
            b = self.square(POST).bounding_box()
            self.assertEqual((b['width'], b['height']), (10, 10), size)
            self.assertEqual(self.at(POST).bounding_box()['height'], self.at('Arm').bounding_box()['height'], size)

    def test_the_square_is_easy_to_hit_and_takes_nothing_from_the_eye(self):
        self.open()
        got = self.square(POST).evaluate('''(s) => { const r = s.getBoundingClientRect(), y = r.top + 5, eye = s.previousElementSibling.getBoundingClientRect();
          const at = (x, y) => document.elementFromPoint(x, y).closest('button')?.className ?? null;
          return [at(r.left + 5, r.top - 4), at(r.left + 5, r.bottom + 4), at(eye.right - 1, y)]; }''')
        self.assertEqual(got, ['swatch', 'swatch', 'eye shown'])


class StepColorTest(ColorBase):
    reads_step = True
    PCB = 'Board / PCB'
    R1 = 'Board / R_0603 / R1'

    def open_board(self, **board):
        step_view(self.project.dir, **board)
        self.open()
        self.read()

    def read(self):
        self.until('() => viewer.parts.leaves.get("Board / PCB")?.obj')
        if not self.ev('() => [...document.querySelectorAll("#parts .row")].some((r) => r.dataset.path === "Board / PCB")'):
            self.unfold('Board')

    def test_a_part_inside_takes_one_color_and_keeps_it(self):
        self.open_board()
        own = self.ev(MESH, self.PCB)
        self.assertTrue(own[1], "the file's colors")
        self.pick(self.PCB, '#cc3366')
        self.assertEqual(self.ev(MESH, self.PCB), [0xcc3366, False])
        self.assertEqual(self.kept(), {self.PCB: {'color': '#cc3366'}})
        self.reload()
        self.read()
        self.assertEqual(self.ev(MESH, self.PCB), [0xcc3366, False])
        self.assertTrue(self.ev(MESH, 'Board / U1 · SOIC-8')[1], 'its neighbors keep the file\'s')

    def test_back_at_the_start_gives_the_files_colors_back(self):
        self.open_board()
        own = self.ev(MESH, self.PCB)
        start = '#%06x' % self.ev('(p) => viewer.parts.leaves.get(p).color', self.PCB)
        self.pick(self.PCB, '#cc3366', start)
        self.assertEqual((self.ev(MESH, self.PCB), self.kept()), (own, None))

    def test_back_at_a_saved_color_keeps_it(self):
        self.style({self.PCB: {'color': '#112233'}})
        self.open_board()
        self.pick(self.PCB, '#cc3366', '#112233')
        self.assertEqual(self.kept(), {self.PCB: {'color': '#112233'}})

    def test_a_group_inside_and_the_nearer_entry(self):
        self.style({'Board': {'color': '#111111'}, 'Board / R_0603': {'color': '#222222'}, self.R1: {'color': '#333333'}})
        self.open_board()
        color = lambda p: self.ev('(p) => viewer.parts.leaves.get(p).color', p)
        self.assertEqual([color(p) for p in (self.PCB, 'Board / R_0603 / R2', self.R1)], [0x111111, 0x222222, 0x333333])


class PreviewColorTest(ColorBase):
    def test_a_pick_in_a_preview_goes_to_the_saved_part(self):
        self.edit_view(lambda d: d['parts'].insert(1, dict(d['parts'][1], color='#101010')))      # two posts
        serve_h = self.project.srv.RequestHandlerClass
        real = serve_h.customizer

        def swap(data):
            data['parts'] = [p for i, p in enumerate(data['parts']) if i != 1] + [dict(data['parts'][0], name='New')]
            data['preview'] = True
        self.addCleanup(real.close)
        serve_h.customizer = type('C', (), {'swap': staticmethod(swap), 'status': staticmethod(lambda: {'available': False, 'why': 'a test'}),
                                            'close': staticmethod(lambda: None)})()
        self.open()
        self.assertEqual(self.at('New').locator('button.swatch').count(), 0, 'a part only the preview has')
        self.pick(POST, '#cc3366')
        self.assertEqual(self.kept(), {POST + ' (2)': {'color': '#cc3366'}})
        self.assertEqual(self.shown(POST), 'rgb(204, 51, 102)')


if __name__ == '__main__':
    unittest.main()
