"""More browser tests for the research page as the viewer's server sends it: each pen opens its picture
as the page shows it, the open 2D viewer follows the page when it fetches itself again, a part or a
picture gone meanwhile breaks nothing, the 2D viewer keeps one decoded picture per file, and the 3D
page's decals keep their eyes across a reload.

Run from this folder (needs uv):

    uv run -q --no-project --with playwright==1.61.0 --with pypdf --with pillow python -m unittest test_research_more
"""
import json
import os
import shutil
import tempfile
import threading
import unittest

import testkey  # noqa: F401  (the notes key in a temporary home)
import serve
import test_viewer as tv
import test_parts_list as tpl
import test_research_page as trp     # its setup and its test plane; its tests stay in their own module

research_page, test_research = trp.research_page, trp.test_research


def setUpModule():
    tv.setUpModule()                  # one browser for every test here: the 3D page's tests need its own


def tearDownModule():
    tv.tearDownModule()


class Research(unittest.TestCase):
    """trp.Live's project, two parts and three photos, with two renders of the fuselage and the lines
    read off its side photo; its server on a free port and a page at 1600 px."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.make()
        self.srv = serve.make_server(self.tmp, 0)
        self.url = 'http://127.0.0.1:%d' % self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.context = tv.new_context(viewport={'width': 1600, 'height': 1000})
        self.addCleanup(self.context.close)
        self.tab = self.context.new_page()
        self.said = []
        self.tab.on('console', lambda m: self.said.append('%s: %s' % (m.type, m.text)))
        self.tab.on('pageerror', lambda e: self.said.append('pageerror: %s' % e))

    def make(self):
        for n in ('body.stl', 'tail.stl'):
            path = os.path.join(self.tmp, n)
            with open(path, 'w') as f:
                f.write('solid x\nendsolid x\n')
            os.utime(path, (trp.BEFORE, trp.BEFORE))
        self.cams = {f: {'by_eye': {'az': 30, 'el': 10, 'roll': 0}} for f in trp.LIVE_STL}
        view = {'parts': [{'name': 'Body', 'stl': 'body.stl'}, {'name': 'Tail', 'stl': 'tail.stl'}]}
        self.research = test_research.make_folder(self.tmp, trp.LIVE_SOURCES, trp.LIVE_SPEC, list(trp.LIVE_STL),
                                                  self.cams, view)
        for f in ('S01-01-side.png', 'S01-02-nose.png'):
            self.draw(f, 120)
        os.makedirs(os.path.join(self.research, 'renders', 'lines'))
        trp.png(os.path.join(self.research, 'renders', 'lines', 'S01-01-side.png'), 120, 80, (0, 0, 0))
        for name, when in (('P01-side.png', 1000), ('P01-top.png', 2000)):
            path = os.path.join(self.research, 'renders', name)
            trp.png(path, 120, 80, (200, 120, 40))
            os.utime(path, (1765000000 + when, 1765000000 + when))

    def draw(self, photo, width, time=trp.T1):
        """The match as trace.py match writes it (trp.Live.draw): the picture, then its .json."""
        stem = os.path.join(self.research, 'renders', 'match', photo[:-4])
        os.makedirs(os.path.dirname(stem), exist_ok=True)
        trp.png(stem + '.png', width, 80, (200, 120, 40))
        trp.png(stem + '.checked.png', width, 80, (200, 120, 40))
        cam = self.cams[photo]
        stl = os.path.join(self.tmp, trp.LIVE_STL[photo])
        test_research.write_json(stem + '.json', {
            'camera': {k: cam[k] for k in research_page.CAMERA_KEYS if k in cam}, 'pose': {}, 'time': time,
            'seconds': 1, 'stls': {trp.LIVE_STL[photo]: research_page.stl_stamp(stl)}})

    def spec(self, text):
        with open(os.path.join(self.research, 'spec.md'), 'w', encoding='utf-8') as f:
            f.write(text)

    def open(self):
        self.tab.goto(self.url + '/research')
        self.tab.wait_for_selector('.compose')
        self.tab.wait_for_timeout(300)          # the first look, which only notes what the page shows

    def ev(self, js, arg=None):
        return self.tab.evaluate(js, arg)

    def within_a_poll(self, js, arg=None):
        """Waits for js to hold, no longer than a look at /research.json and a fetch of the page."""
        self.tab.wait_for_function(js, arg=arg, timeout=3000)

    def pen(self, sel):
        """Clicks the pen of the picture sel, which shows when the pointer is over it."""
        pic = self.tab.locator(sel).first
        pic.hover()
        pic.locator('.pen').click()
        self.painted()

    def painted(self):
        self.tab.wait_for_selector('#v2d:not([hidden])')
        self.tab.wait_for_function('() => window.research.viewer.ann.W > 0')
        self.tab.wait_for_timeout(50)

    def close(self):
        self.ev('window.research.viewer.leave()')

    def comment(self):
        self.tab.click('#v2d .vtools .tb')
        self.tab.wait_for_selector('#v2d:not(.viewing)')

    def modes(self):
        """The mode buttons: [label, disabled, on]."""
        return self.ev('[...document.querySelectorAll("#v2d .papers button")].map(b => [b.textContent, b.disabled, b.classList.contains("on")])')

    def mode_on(self):
        return [m[0] for m in self.modes() if m[2]]

    def mark(self):
        """A pen stroke across the middle of the picture."""
        box = self.tab.locator('#v2d .paper').bounding_box()
        x, y = box['x'] + box['width'] / 2, box['y'] + box['height'] / 2
        self.tab.mouse.move(x - 30, y)
        self.tab.mouse.down()
        self.tab.mouse.move(x, y + 10, steps=4)
        self.tab.mouse.move(x + 30, y, steps=4)
        self.tab.mouse.up()
        self.tab.wait_for_function('() => window.research.viewer.ann.locked')

    def toast(self):
        return self.ev('(() => { const t = document.querySelector("#toast"); return t.hidden ? null : [t.textContent, t.classList.contains("bad")]; })()')

    def no_errors(self):
        self.assertEqual([x for x in self.said if x.startswith(('error', 'pageerror'))], [])

    def notes(self):
        folder = os.path.join(self.tmp, 'notes')
        return sorted(n for n in os.listdir(folder) if n.endswith('.json')) if os.path.isdir(folder) else []

    # ----- finding 1: each pen opens its picture as the page shows it -----
    def test_each_pen_opens_its_picture_as_the_page_shows_it(self):
        self.open()
        pair = '#P01 .pp:first-child .pair'
        self.assertEqual(self.ev('s => [...document.querySelectorAll(s + " > .pic")].map(p => [p.className, p.dataset.mode ?? null, p.querySelector(".pen").title])', pair), [
            ['pic', 'side', 'Draw on this photo'],
            ['pic traced', 'lines', 'Draw on the photo with its lines'],
            ['pic model', 'side', 'Draw on the photo and the model, side by side']])
        self.assertEqual(self.ev('[...document.querySelectorAll("#P01 .pic.render .pen")].map(p => p.title)'),
                         ['Draw on this render'] * 2)
        self.pen(pair + ' > .pic.traced')
        self.assertEqual(self.mode_on(), ['Photo with its lines'])
        self.assertIn('photo 1 of 2', self.tab.inner_text('#v2d .where'))
        self.close()
        # The lines picture itself opens the same way as its pen.
        self.tab.locator(pair + ' > .pic.traced').click(position={'x': 20, 'y': 20})
        self.painted()
        self.assertEqual(self.mode_on(), ['Photo with its lines'])
        self.close()
        for which in ('model', 'pic:first-child'):
            self.pen('%s > .%s' % (pair, which))
            self.assertEqual(self.mode_on(), ['Side by side'], which)
            self.close()
        self.pen('#P01 .pic.render')
        self.assertIn('render 1 of 2', self.tab.inner_text('#v2d .where'))
        self.assertEqual(self.modes(), [])
        self.no_errors()

    # ----- finding 2 and 4: the open viewer follows the page, one decoded picture per file -----
    def test_the_open_viewer_takes_the_new_pictures_and_keeps_the_note_being_typed(self):
        self.open()
        # The tail has no model from its camera yet: its photo shows alone.
        self.tab.locator('#P02 .pp .pair > .pic:first-child').click(position={'x': 20, 'y': 20})
        self.painted()
        self.assertEqual(self.mode_on(), ['Photo only'])
        self.assertTrue(self.modes()[0][1], 'Side by side waits for the match')
        self.comment()
        self.tab.click('#v2d .side textarea')
        self.tab.keyboard.type('the fin is taller')
        self.ev('() => { const t = window.research.viewer.text; t.setSelectionRange(4, 7); }')
        # The agent draws the match: Side by side can be picked, with no reload, and the words stay in hand.
        self.draw('S01-03-tail.png', 120)
        self.within_a_poll('() => !document.querySelector("#v2d .papers button[data-mode=side]").disabled')
        self.assertEqual(self.mode_on(), ['Photo only'])
        self.assertEqual(self.ev('''() => { const t = window.research.viewer.text;
            return [document.activeElement === t, t.value, t.selectionStart, t.selectionEnd, !!window.research.viewer.part.photos[0].match]; }'''),
            [True, 'the fin is taller', 4, 7, True])
        self.tab.click('#v2d .papers button[data-mode=side]')
        self.painted()
        self.assertEqual(self.mode_on(), ['Side by side'])
        self.close()
        # The fuselage's side photo, side by side: its match drawn again, wider, shows at once.
        self.tab.locator('#P01 .pp .pair > .pic.model').first.click(position={'x': 20, 'y': 20})
        self.painted()
        width = self.ev('document.querySelector("#v2d .paper canvas").width')
        match = self.ev('window.research.viewer.part.photos[0].match')
        self.draw('S01-01-side.png', 200, '2026-12-17T11:00:00')   # trace.py match writes when it drew
        self.within_a_poll('m => window.research.viewer.part.photos[0].match !== m', match)
        self.within_a_poll('w => document.querySelector("#v2d .paper canvas").width > w', width)
        self.assertEqual(self.mode_on(), ['Side by side'])
        # One decoded picture per file: the match drawn again took the old one's place.
        url = self.ev('performance.getEntriesByType("resource").map(e => e.name).find(n => n.includes("photo2d.js"))')
        kept = self.ev('async (u) => [...(await import(u)).loaded].map(([k, v]) => [k, v.src])', url)
        self.assertEqual(len(kept), len({k for k, _ in kept}))
        for k, src in kept:
            self.assertNotIn('?', k)
            self.assertTrue(src.startswith(k))
        side = [src for k, src in kept if 'match/S01-01-side' in k]
        self.assertEqual(side, [self.ev('window.research.viewer.part.photos[0].match')])
        self.no_errors()

    # ----- finding 2 and 3: a part or a picture gone while the viewer is open -----
    def test_a_part_gone_closes_the_viewer_with_a_toast(self):
        self.open()
        self.tab.locator('#P02 .pp .pair > .pic:first-child').click(position={'x': 20, 'y': 20})
        self.painted()
        self.spec(trp.LIVE_SPEC.split('- id: P02')[0])
        self.within_a_poll('() => document.querySelector("#v2d").hidden')
        self.assertEqual(self.toast(), ['P02 is no longer in the research, so the 2D viewer closed.', False])
        self.no_errors()

    def test_a_picture_gone_closes_the_viewer_with_a_toast(self):
        self.open()
        self.tab.locator('#P01 .pic.render').first.click(position={'x': 20, 'y': 20})
        self.painted()
        self.assertIn('render 1 of 2', self.tab.inner_text('#v2d .where'))
        shown = self.ev('window.research.viewer.part.renders[0].file')
        os.remove(os.path.join(self.research, shown))
        self.within_a_poll('() => document.querySelector("#v2d").hidden')
        self.assertEqual(self.toast(), ['%s is no longer in the research, so the 2D viewer closed.' % os.path.basename(shown), False])
        # Another render, shown while a third is drawn: it stays, and the strip shows the new one.
        self.tab.locator('#P01 .pic.render').first.click(position={'x': 20, 'y': 20})
        self.painted()
        left = self.ev('window.research.viewer.part.renders[0].file')
        trp.png(os.path.join(self.research, 'renders', 'P01-front.png'), 120, 80, (90, 90, 90))
        self.within_a_poll('() => document.querySelectorAll("#v2d .film img").length === 4')
        self.assertFalse(self.ev('document.querySelector("#v2d").hidden'))
        self.assertEqual(self.ev('window.research.viewer.block().file'), left)
        self.assertEqual(self.ev('document.querySelector("#v2d .film img.on").title'), left)
        self.assertIn('render 2 of 2', self.tab.inner_text('#v2d .where'))
        self.no_errors()

    def test_marks_keep_the_picture_until_they_go(self):
        self.open()
        self.tab.locator('#P02 .pp .pair > .pic:first-child').click(position={'x': 20, 'y': 20})
        self.painted()
        self.comment()
        self.mark()
        msg = '() => { const m = document.querySelector("#v2d .amsg"); return m.classList.contains("gone") ? m.textContent : null; }'
        self.spec(trp.LIVE_SPEC.split('- id: P02')[0])
        self.within_a_poll(msg)
        self.assertEqual(self.ev(msg), "P02 is no longer in the research, so this note can't be saved.")
        self.assertFalse(self.ev('document.querySelector("#v2d").hidden'), 'the marks stay')
        # Back in the spec: the line goes.
        self.spec(trp.LIVE_SPEC)
        self.within_a_poll('() => !document.querySelector("#v2d .amsg").textContent')
        # Gone again, and the marks undone: the viewer closes then.
        self.spec(trp.LIVE_SPEC.split('- id: P02')[0])
        self.within_a_poll(msg)
        self.ev('window.research.viewer.ann.undo()')
        self.within_a_poll('() => document.querySelector("#v2d").hidden')
        self.assertEqual(self.toast(), ['P02 is no longer in the research, so the 2D viewer closed.', False])
        self.no_errors()

    def test_a_kept_picture_comes_back_only_from_this_server(self):
        self.open()
        r = self.ev('''async () => { const { localPath } = await import('./photo2d.js');
          const ok = ['/research/a.png', '/project/decals/b.png', '/notes/c.png'];
          const bad = ['//evil.com/a.png', '/\\\\evil.com/a.png', '/\\t/evil.com/a.png', '/\\t\\\\evil.com',
                       '/\\n/evil.com', 'https://evil.com/a.png', 'research/a.png', '', null, 5];
          return { ok: ok.filter((v) => !localPath(v)), bad: bad.filter((v) => localPath(v)) }; }''')
        self.assertEqual(r, {'ok': [], 'bad': []})
        # A kept picture comes back only when every path it has is on this server.
        kept = self.ev('''async () => { const { keptLoose } = await import('./photo2d.js');
          const l = { kind: 'photo', file: 'a.png', src: '/research/a.png', lines: '/research/a.lines.png' };
          return [!!keptLoose(l), ...['src', 'match', 'lines', 'traces'].map((k) => !!keptLoose({ ...l, [k]: '//evil.com/x.png' })),
                  !!keptLoose({ ...l, file: 5 }), !!keptLoose(null)]; }''')
        self.assertEqual(kept, [True, False, False, False, False, False, False])
        self.no_errors()

    def test_text_breaks_its_lines_at_the_pictures_edge(self):
        self.open()
        self.tab.locator('#P02 .pp .pair > .pic:first-child').click(position={'x': 20, 'y': 20})
        self.painted()
        self.comment()
        self.tab.click('#v2d button.tool[data-tool=text]')
        paper = self.tab.locator('#v2d .paper').bounding_box()
        self.tab.mouse.click(paper['x'] + paper['width'] * 0.4, paper['y'] + paper['height'] * 0.3)
        self.tab.keyboard.type(' '.join('word%d' % i for i in range(60)))
        box = self.ev('''() => { const i = document.querySelector('#v2d .atext'), r = i.getBoundingClientRect(), a = window.research.viewer.ann;
          const rows = i.rows, lh = parseFloat(getComputedStyle(i).fontSize) * 1.15;
          i.rows = 1; const shown = Math.round(i.scrollHeight / lh); i.rows = rows;
          return { right: r.right, edge: a.svg.getBoundingClientRect().right, rows, shown, slid: a.stage.scrollLeft,
            sideways: i.scrollWidth > i.clientWidth }; }''')
        self.assertLessEqual(box['right'], box['edge'] + 1, "the box ends at the picture's edge")
        self.assertGreater(box['right'], box['edge'] - 40, 'and reaches it')
        self.assertEqual(box['slid'], 0, 'the picture never slides sideways')
        self.assertGreater(box['rows'], 1)
        self.assertEqual(box['shown'], box['rows'], 'the browser breaks the box where the saved text breaks')
        self.assertFalse(box['sideways'])
        self.tab.keyboard.press('Enter')
        kept = self.ev('''() => { const a = window.research.viewer.ann, m = a.marks[0];
          return [a.svg.querySelectorAll('text tspan').length, m.wrap, a.W - m.at[0]]; }''')
        self.assertEqual(kept[0], box['rows'], 'the kept text has the lines the box had')
        self.assertAlmostEqual(kept[1], kept[2], 3)
        self.no_errors()

    def test_a_part_gone_meanwhile_does_nothing_when_its_buttons_are_clicked(self):
        # The page fetched itself again between the click and the part's lookup: the button names a part
        # the data no longer has.
        self.open()
        self.ev('''() => {
            document.querySelector('[data-confirm="P02"]').dataset.confirm = 'P09';
            document.querySelector('[data-sketch="P02"]').dataset.sketch = 'P09';
            document.querySelector('#P02 .pic[data-i]').dataset.part = 'P09'; }''')
        self.tab.click('[data-confirm="P09"]')
        self.tab.click('[data-sketch="P09"]')
        self.tab.locator('#P02 .pic[data-i]').first.click(position={'x': 20, 'y': 20})
        self.tab.wait_for_timeout(500)
        self.assertEqual(self.notes(), [])
        self.assertTrue(self.ev('!window.research.viewer || !window.research.viewer.isOpen'))
        # The viewer itself: a picture the part doesn't have is no pick, and its block keeps its file.
        self.tab.click('[data-sketch="P01"]')
        self.painted()
        self.ev('window.research.viewer.pick(99)')
        self.assertEqual(self.ev('window.research.viewer.block()'), {'part': 'P01', 'on': 'paper', 'paper': 'blank'})
        self.no_errors()


class DecalStates(tpl.DecalsBase):
    """The 3D page: a decal's eye stays as the person left it across a reload, as a part's does."""

    def reload(self):
        """As test_remember's: waits for the page to write what changed, then reloads."""
        self.page.wait_for_timeout(700)
        self.page.reload()
        self.page.wait_for_function(tv.LOADED, timeout=30000)
        self.page.evaluate(tv.HELPERS)
        self.until(tpl.BUILT)
        self.page.wait_for_timeout(200)

    def test_decal_eyes_stay_across_a_reload(self):
        self.open()
        self.at(tpl.TEN).locator('.eye').click()
        self.off()
        for _ in range(2):
            self.at(tpl.PLATE_TEN).locator('.eye').click()
            self.off()
        want = {tpl.TEN: 'ghost', tpl.TEN_BACK: 'shown', tpl.PLATE_TEN: 'hidden'}
        self.assertEqual({p: self.decal(p)['state'] for p in want}, want)
        saved = json.dumps(self.ev('() => viewer.parts.memory().states'))
        self.reload()
        self.assertEqual({p: self.decal(p)['state'] for p in want}, want, saved)
        self.assertEqual([self.decal(p)['shows'] for p in want], [True, True, False])
        self.assertEqual([r['eye'] for r in self.rows()[-3:]], ['ghost', 'shown', 'hidden'])


if __name__ == '__main__':
    unittest.main()
