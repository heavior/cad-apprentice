"""Browser tests of the switch between the 3D page and the project page (pages.js): both stay loaded in
the tab, so a switch reloads nothing, and the address, the title, Back, the keys and Print go with the
page shown.

Run from this folder (needs uv):

    uv run -q --with playwright==1.61.0 --with pypdf --with pillow python -m unittest test_pages
"""
import os
import shutil
import tempfile
import threading
import unittest

import testkey  # noqa: F401  (the notes key in a temporary home)
import serve
import test_viewer as tv
import test_research_page as trp     # its test plane; its tests stay in their own module

VIEW = "() => JSON.stringify([viewer.view.target.toArray(), viewer.view.camera.quaternion.toArray(), viewer.view.half])"


def setUpModule():
    tv.setUpModule()


def tearDownModule():
    tv.tearDownModule()


class Pages(unittest.TestCase):
    """trp.Live's test plane with a body and a tail that have a shape, its server and a tab."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.box('body.stl', 60)
        self.box('tail.stl', 20)
        cams = {f: {'by_eye': {'az': 30, 'el': 10, 'roll': 0}} for f in trp.LIVE_STL}
        view = {'parts': [{'name': 'Body', 'stl': 'body.stl'}, {'name': 'Tail', 'stl': 'tail.stl'}]}
        trp.test_research.make_folder(self.tmp, trp.LIVE_SOURCES, trp.LIVE_SPEC, list(trp.LIVE_STL), cams, view)
        self.srv = serve.make_server(self.tmp, 0)
        self.url = 'http://127.0.0.1:%d' % self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.context = tv.BROWSER.new_context(viewport={'width': 1200, 'height': 700})
        self.addCleanup(self.context.close)
        self.context.route(tv.DRIVER, lambda r: r.abort())      # never this computer's own 3D mouse driver
        self.tab = self.context.new_page()
        self.errors, self.asked = [], []
        self.tab.on('pageerror', lambda e: self.errors.append(str(e)))
        self.tab.on('request', lambda r: self.asked.append(r.url[len(self.url):]))

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def box(self, name, size):
        with open(os.path.join(self.tmp, name), 'wb') as f:
            f.write(tv.stl_box(0, 0, 0, size, 20, 10))

    def model(self):
        """The 3D page, wherever it is in the tab, with its parts in."""
        return self.page('/', '() => window.viewer?.parts.leaves.size === 2 && [...viewer.parts.leaves.values()].every(l => l.obj)')

    def project(self):
        return self.page('/research', '() => window.research && document.querySelector("#top .seg")')

    def page(self, path, ready):
        for _ in range(100):
            for f in self.tab.frames:
                if f.url.split('#')[0] == self.url + path and f.evaluate('() => !!window.pages && pages.here === "%s"' % path):
                    f.wait_for_function(ready, timeout=15000)
                    return f
            self.tab.wait_for_timeout(50)
        self.fail('no %s in %r' % (path, [f.url for f in self.tab.frames]))

    def to_project(self, page):
        page.click('.seg a:text("Project")')
        self.tab.wait_for_url(self.url + '/research')
        return self.project()

    def to_model(self, page):
        page.click('.seg a:text("3D model")')
        self.tab.wait_for_url(self.url + '/')
        return self.model()

    def seen(self):
        """The page at the middle of the window, as the person sees it."""
        return self.tab.evaluate("""() => {
            const e = document.elementFromPoint(innerWidth / 2, innerHeight / 2);
            return e?.dataset.page ?? pages.here; }""")

    def test_a_switch_and_back_reloads_nothing(self):
        for start in ('/', '/research'):
            with self.subTest(start):
                self.tab.goto(self.url + start)
                if start == '/':
                    model = self.model()
                    project = self.to_project(model)
                else:
                    project = self.project()
                    model = self.to_model(project)
                    self.to_project(model)
                # Each page as the person leaves it.
                self.assertEqual(self.seen(), '/research')
                project.evaluate('window.mark = 1')
                project.fill('.compose textarea >> nth=0', 'the wing is')
                project.evaluate('scrollTo(0, 200)')
                self.to_model(project)
                self.assertEqual(self.seen(), '/')
                model.evaluate('window.mark = 2')
                model.evaluate('viewer.view.half = 33; viewer.view.dirty = true')
                was = model.evaluate(VIEW)
                self.tab.wait_for_timeout(300)
                self.asked.clear()
                self.to_project(model)
                self.assertEqual(self.seen(), '/research')
                self.assertEqual(project.evaluate('[window.mark, scrollY, document.querySelector(".compose textarea").value]'),
                                 [1, 200, 'the wing is'])
                self.to_model(project)
                self.assertEqual(self.seen(), '/')
                self.assertEqual(model.evaluate('window.mark'), 2)
                self.assertEqual(model.evaluate(VIEW), was)
                # Only the looks every 2 s: no page, script, picture or part again.
                looks = ('/scene.json', '/research.json', '/design.json', '/notes-status', '/customize', '/alive', '/driver-state')
                self.assertEqual([a for a in self.asked if a.startswith('/') and not a.startswith(looks)], [])

    def test_an_open_comment_is_as_it_was_after_a_switch_and_back(self):
        self.tab.goto(self.url + '/')
        model = self.model()
        model.click('#t-comment')
        model.wait_for_function('() => viewer.notes.isOpen && viewer.notes.W > 0')
        r = self.tab.locator('.paper').bounding_box()
        x, y = r['x'] + r['width'] / 2, r['y'] + r['height'] / 2
        self.tab.mouse.move(x - 40, y)
        self.tab.mouse.down()
        self.tab.mouse.move(x + 40, y + 20, steps=4)
        self.tab.mouse.up()
        state = '() => JSON.stringify([viewer.notes.isOpen, viewer.notes.locked, viewer.notes.zoom, viewer.notes.marks])'
        was = model.evaluate(state)
        self.assertIn('"type":"pen"', was)
        project = self.to_project(model)
        self.assertEqual(self.seen(), '/research')
        self.to_model(project)
        self.assertEqual(self.seen(), '/')
        self.assertEqual(model.evaluate(state), was)

    def test_the_address_the_title_back_and_a_reload_go_with_the_page_shown(self):
        self.tab.goto(self.url + '/')
        model = self.model()
        titles = [self.tab.title()]
        self.to_project(model)
        titles.append(self.tab.title())
        self.assertTrue(titles[0].endswith('· viewer') and titles[1].startswith('Research: '), titles)
        self.tab.go_back()
        self.tab.wait_for_function('() => location.pathname === "/"')
        self.assertEqual((self.seen(), self.tab.title()), ('/', titles[0]))
        self.tab.go_forward()
        self.tab.wait_for_function('() => location.pathname === "/research"')
        self.assertEqual((self.seen(), self.tab.title()), ('/research', titles[1]))
        self.tab.reload()
        self.project()
        self.assertEqual((len(self.tab.frames), self.seen()), (1, '/research'))
        # Back after the reload: the 3D page comes in its turn.
        self.tab.go_back()
        self.model()
        self.assertEqual((self.tab.evaluate('location.pathname'), self.seen()), ('/', '/'))

    def test_keys_go_to_the_page_shown_with_no_click_first(self):
        self.tab.goto(self.url + '/')
        model = self.model()
        project = self.to_project(model)
        for p in (model, project):
            p.evaluate('window.keys = 0; document.addEventListener("keydown", () => { keys++; })')
        self.tab.keyboard.press('x')
        self.assertEqual([model.evaluate('keys'), project.evaluate('keys')], [0, 1])
        self.to_model(project)
        self.tab.keyboard.press('x')
        self.assertEqual([model.evaluate('keys'), project.evaluate('keys')], [1, 1])

    def test_a_hidden_3d_page_takes_new_parts_and_no_3d_mouse(self):
        self.tab.goto(self.url + '/')
        model = self.model()
        project = self.to_project(model)
        was = model.evaluate(VIEW)
        turn = """() => { const m = viewer.nav.getViewMatrix(); m[12] += 5; viewer.nav.setViewMatrix(m); }"""
        model.evaluate(turn)
        self.assertEqual(model.evaluate(VIEW), was)
        self.box('body.stl', 90)
        model.wait_for_function("""() => { const b = viewer.view.visibleBox(); return Math.abs(b.max.x - b.min.x - 90) < 1; }""",
                                timeout=15000)
        self.assertEqual(self.seen(), '/research')
        self.to_model(project)
        model.evaluate(turn)
        self.assertNotEqual(model.evaluate(VIEW), was)

    def test_a_hidden_project_page_looks_when_it_is_shown(self):
        self.tab.goto(self.url + '/')
        model = self.model()
        project = self.to_project(model)
        project.wait_for_function('() => window.research')
        self.tab.wait_for_timeout(2500)
        self.to_model(project)
        self.tab.wait_for_timeout(500)
        self.asked.clear()
        self.tab.wait_for_timeout(4500)
        self.assertNotIn('/research.json', self.asked)
        with open(os.path.join(self.tmp, 'research', 'spec.md'), encoding='utf-8') as f:
            text = f.read()
        with open(os.path.join(self.tmp, 'research', 'spec.md'), 'w', encoding='utf-8') as f:
            f.write(text.replace('fuselage', 'hull'))
        self.to_project(model)
        project.wait_for_function('() => document.querySelector("#P01").textContent.includes("hull")', timeout=1900)

    def test_a_page_the_server_can_not_send_shows_why_as_a_plain_link_would(self):
        self.tab.goto(self.url + '/')
        model = self.model()
        os.rename(os.path.join(self.tmp, 'research', 'sources.md'), os.path.join(self.tmp, 'research', 'x.md'))
        model.click('.seg a:text("Project")')
        self.tab.wait_for_function('() => !window.pages && document.body.textContent.includes("sources.md not found")')
        self.assertEqual((self.tab.url, len(self.tab.frames)), (self.url + '/research', 1))

    def test_a_modified_click_opens_a_tab_and_a_link_elsewhere_takes_the_whole_tab(self):
        self.tab.goto(self.url + '/')
        model = self.model()
        with self.context.expect_page() as new:
            model.click('.seg a:text("Project")', modifiers=['ControlOrMeta'])
        new.value.close()
        self.assertEqual((self.seen(), self.tab.evaluate('location.pathname')), ('/', '/'))
        project = self.to_project(model)
        self.context.route('http://elsewhere.test/**', lambda r: r.fulfill(body='<p>elsewhere</p>', content_type='text/html'))
        project.evaluate("""document.body.insertAdjacentHTML('afterbegin', '<a id="out" href="http://elsewhere.test/x">out</a>')""")
        # A place on the page itself moves only that page.
        project.evaluate("""document.body.insertAdjacentHTML('afterbegin', '<a id="in" href="#P02">in</a>')""")
        project.click('#in')
        self.assertTrue(project.url.endswith('/research#P02'))
        self.assertEqual(self.tab.url, self.url + '/research')
        project.click('#out')
        self.tab.wait_for_url('http://elsewhere.test/x')

    def test_print_prints_the_project_page_not_the_page_around_it(self):
        self.tab.goto(self.url + '/')
        project = self.to_project(self.model())
        for f in (self.tab, project):
            f.evaluate('() => { window.printed = 0; window.print = () => { printed++; }; }')
        project.click('#printbtn')
        self.tab.keyboard.press('ControlOrMeta+p')
        self.assertEqual([self.tab.evaluate('printed'), project.evaluate('printed')], [0, 2])


if __name__ == '__main__':
    unittest.main()
