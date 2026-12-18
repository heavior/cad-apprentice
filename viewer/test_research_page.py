"""Browser tests for the research page: in print (D12), the page opened as a file, printed to A4 by
Chrome, and the PDF read back page by page; and as the viewer's server sends it (D2, D9, D10, D11,
D19, D20), with its notes, the 2D viewer and paper.

Run from this folder (needs uv):

    uv run -q --with playwright==1.61.0 --with pypdf python -m unittest test_research_page

It prints the test plane of tools/test_research.py, whose first part has eleven photos. With
RESEARCH_PROJECT set to a project folder that has research/ inside (a copy of SR-10's, never the
person's own), it prints that one too.
"""
import glob
import html
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import unittest

from playwright.sync_api import sync_playwright
from pypdf import PdfReader

import testkey  # noqa: F401  (the notes key in a temporary home)
import serve

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'tools'))
import research_page  # noqa: E402
import test_research  # noqa: E402
sys.path.pop(0)


def setUpModule():
    global PW, BROWSER
    PW = sync_playwright().start()
    BROWSER = PW.chromium.launch()


def tearDownModule():
    BROWSER.close()
    PW.stop()
    testkey.tearDownModule()


def printed(folder, out):
    """The file version of folder's page, printed to A4 at out: the HTML, and the PDF's text page by page."""
    page, bad, counts = research_page.build(folder)
    path = os.path.join(folder, 'index.html')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(page)
    tab = BROWSER.new_page()
    try:
        tab.goto('file://' + path)
        # Chrome's own print loads the lazy pictures first; a headless printToPDF doesn't wait for them.
        tab.evaluate("Promise.all([...document.images].map(i => (i.loading = 'eager', i.decode().catch(() => 0))))")
        tab.pdf(path=out, format='A4')
    finally:
        tab.close()
    return page, [p.extract_text() for p in PdfReader(out).pages]



def flat(text):
    return re.sub(r'\s+', ' ', text)


class Print(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def check_print(self, folder):
        """The checks of step 3.2 on any research folder: what they find, for the test's own asserts."""
        with open(os.path.join(folder, 'spec.md'), encoding='utf-8') as f:
            spec = research_page.parse(f.read())
        parts = spec[1].get('Parts', {}).get('entries', [])
        obj = spec[0].get('object', '')
        page, pages = printed(folder, os.path.join(self.tmp, 'print.pdf'))
        pages = [flat(t) for t in pages]
        self.assertGreaterEqual(len(pages), len(parts) + 1)
        self.assertIn('page made', pages[0])
        found, checked = {}, {'pose': 0, 'check': 0}
        for p in parts:
            pid = p['id']
            # The part's first page opens with its running header, then its heading.
            first = [i for i, t in enumerate(pages) if re.match(r'%s · Research %s %s ?%s' % (
                re.escape(obj), pid, pid, re.escape(p.get('name', ''))), t)]
            self.assertEqual(len(first), 1, pid)
            i = first[0]
            end = next((j for j in range(i + 1, len(pages)) if re.match(r'.* · Research (P\d+|Gaps)', pages[j])
                        and not pages[j].startswith('%s · Research %s ' % (obj, pid))), len(pages))
            text = ' '.join(pages[i:end])
            self.assertIn('check against the real thing', text.lower(), pid)   # in capitals, as headings print
            # Each printed pair, the first six, with its pose line and its check line.
            block = re.search(r'<section class="block card" id="%s">.*?</section>' % pid, page, re.S).group(0)
            pairs = re.findall(r'<div class="lines">((?:<div class="[^"]*">[^<]*</div>)+)</div>', block)
            self.assertEqual(len(pairs), block.count('<div class="pp">'), pid)
            for lines in pairs[:6]:
                for kind, line in re.findall(r'<div class="([^"]*)">([^<]*)</div>', lines):
                    self.assertIn(flat(html.unescape(line)), text, pid)
                    checked[kind.split()[0]] += 1
            found[pid] = text
        return pages, found, checked

    def test_the_test_plane(self):
        b = test_research.Blocks('test_each_photo_beside_its_model_with_its_check_line')
        b.tmp = self.tmp
        folder = b.checked()
        b.note(folder, '2026-12-19_100000', {'part': 'P01', 'on': 'paper'}, 'the wing tip is round', picture=True)
        pages, found, checked = self.check_print(folder)
        self.assertEqual(checked, {'pose': 6, 'check': 7})   # P01's six pairs (the other airframe's has no pose), P02's one
        p01 = found['P01']
        # Six pairs printed, the other photos by name after "and".
        photos = [f for f in test_research.PHOTOS if 'canopy' not in f]
        self.assertGreater(len(photos), 6)
        self.assertIn('and %d more: %s' % (len(photos) - 6, ', '.join(photos[6:])), p01)
        # Each printed pair with its pose line and its check line.
        self.assertIn('Pose: canopy_angle 40. From the photo: the frame stands about 40 degrees off the sill.', p01)
        self.assertIn('The model changed since this check.', p01)
        self.assertIn('Passed 2026-12-19 14:02. Settled: a person in the seat.', p01)
        self.assertIn('Not checked on this model yet.', p01)
        self.assertNotIn('the panel colour', p01)          # the seventh photo's, not printed
        self.assertIn('Not checked: The 2009 mock-up (mock wing).', p01)
        self.assertGreaterEqual(p01.count('Pose: the defaults.'), 3)
        # The note, what the sources say in full, the tick line; the cover's tables.
        self.assertIn('the wing tip is round', p01)
        self.assertIn('Notes:', p01)
        for word in ('shape', 'sizes', 'colours', 'moving parts'):
            self.assertIn(word, p01.lower().split('check against the real thing')[1])
        self.assertIn('SIZES WHAT VALUE FROM TRUST wingspan 7.9 m S01 1', pages[0])
        self.assertIn('PARTS PART STATUS PHOTOS NOTES P01 fuselage not confirmed yet 10 1', pages[0])
        # Gaps and sources last, from a new page; no side list, no file bar.
        self.assertTrue(pages[-1].startswith('test_plane · Research Gaps and sources'))
        self.assertNotIn('Opened as a file', ' '.join(pages))
        self.assertNotIn('Print with', ' '.join(pages))

    @unittest.skipUnless(os.environ.get('RESEARCH_PROJECT'), 'RESEARCH_PROJECT names no copy of a project')
    def test_a_real_project(self):
        # Too big to copy again (its STLs): the page is written into its research/, as research_page.py does.
        pages, found, checked = self.check_print(os.path.join(os.environ['RESEARCH_PROJECT'], 'research'))
        self.assertTrue(found)
        self.assertTrue(checked['check'])


# ===================================================================================== served

class Served(unittest.TestCase):
    """A project with the test plane's research, its server on a free port and a page at 1600 px."""
    STATUS = None                     # what notes-status answers, or None for the server's own

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.folder = self.make()
        self.srv = serve.make_server(self.tmp, 0)
        self.url = 'http://127.0.0.1:%d' % self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.tab = BROWSER.new_page(viewport={'width': 1600, 'height': 1000})
        self.addCleanup(self.tab.close)
        self.said = []
        self.tab.on('console', lambda m: self.said.append('%s: %s' % (m.type, m.text)))
        self.tab.on('pageerror', lambda e: self.said.append('pageerror: %s' % e))
        self.tab.on('requestfailed', lambda r: self.said.append('failed: %s %s' % (r.url, r.failure)))
        if self.STATUS is not None:
            self.tab.route('**/notes-status', lambda r: r.fulfill(json=self.STATUS))

    def make(self):
        """The project's research folder: the test plane, checked."""
        self.b = test_research.Blocks('test_each_photo_beside_its_model_with_its_check_line')
        self.b.tmp = self.tmp
        return self.b.checked()

    def open(self, path='/research'):
        self.tab.goto(self.url + path)
        self.tab.wait_for_function('() => document.querySelector(".compose, #wrap3d, canvas")')

    def notes(self):
        """The notes the server wrote, oldest first, as dicts."""
        out = []
        for f in sorted(glob.glob(os.path.join(self.tmp, 'notes', '*.json'))):
            if '.answer' not in f:
                with open(f, encoding='utf-8') as fh:
                    out.append(json.load(fh))
        return out

    def saved(self, n):
        """Waits for the toast after the n-th note, and returns the notes."""
        self.tab.wait_for_function('n => !document.querySelector("#toast").hidden && document.querySelector("#toast").textContent.startsWith("Note saved")', arg=n)
        self.tab.wait_for_function('() => document.querySelector("#top .seg")')
        notes = self.notes()
        self.assertEqual(len(notes), n)
        self.tab.evaluate('document.querySelector("#toast").hidden = true')
        return notes

    def shown(self):
        """The ids of the part blocks shown, and of the side list's rows."""
        return self.tab.evaluate("""() => [
            [...document.querySelectorAll('section.block[id^=P]')].filter(s => !s.hidden).map(s => s.id),
            [...document.querySelectorAll('#toc a.row[href^="#P"]')].filter(a => !a.hidden).map(a => a.getAttribute('href').slice(1))]""")

    def no_errors(self):
        bad = [x for x in self.said if x.startswith(('error', 'pageerror'))]
        self.assertEqual(bad, [])


class ServedPage(Served):
    """Step 4.1: the page's head, the blocks' controls and the word notes."""
    STATUS = {'unseen': 2, 'oldest_s': 60, 'prompt': 'Read my notes'}

    def test_modules_load_with_no_policy_error(self):
        self.open()
        self.tab.wait_for_function('() => window.research && document.querySelectorAll(".pen").length')
        self.tab.wait_for_timeout(300)
        self.no_errors()
        self.assertFalse([x for x in self.said if 'Content Security Policy' in x or 'Refused' in x])

    def test_the_switch_goes_both_ways_and_the_badge_shows_on_both(self):
        self.open()
        self.tab.wait_for_selector('#unseen:not([hidden])')
        self.assertEqual(self.tab.inner_text('#unseen-btn'), "2 notes your agent hasn't seen")
        self.assertEqual(self.tab.inner_text('#top .seg a.on'), 'Research')
        self.tab.click('#top .seg a:text("3D model")')
        self.tab.wait_for_url(self.url + '/')
        self.tab.wait_for_selector('#unseen:not([hidden])')
        self.assertEqual(self.tab.inner_text('.seg a.on'), '3D model')
        self.tab.click('.seg a:text("Research")')
        self.tab.wait_for_url(self.url + '/research')
        self.tab.wait_for_selector('#unseen:not([hidden])')
        # The 3D page looks for a 3Dconnexion mouse's driver, which isn't there: only the scripts' errors count.
        self.assertEqual([x for x in self.said if x.startswith('pageerror')], [])

    def test_print_calls_print(self):
        self.tab.add_init_script('window.print = () => { window.printed = (window.printed || 0) + 1; }')
        self.open()
        self.tab.click('#printbtn')
        self.assertEqual(self.tab.evaluate('window.printed'), 1)
        # The cover says the day it was printed (D12).
        self.tab.evaluate('window.dispatchEvent(new Event("beforeprint"))')
        self.assertEqual(self.tab.inner_text('#overview .po.run span:last-child'),
                         'page made ' + self.tab.evaluate('new Date().toLocaleDateString("en-CA")'))

    def test_send_writes_a_word_note_and_clears_the_box(self):
        self.open()
        box = '.compose[data-part="P02"] textarea'
        self.assertEqual(self.tab.get_attribute(box, 'placeholder'), 'A note about canopy for your agent')
        self.tab.fill(box, 'the frame is thinner')
        self.tab.click('.compose[data-part="P02"] .primary')
        note = self.saved(1)[0]
        self.assertEqual((note['kind'], note['text'], note['research']), ('research', 'the frame is thinner', {'part': 'P02'}))
        self.assertNotIn('confirm', note)
        self.assertEqual(self.tab.input_value(box), '')
        self.assertIn('the frame is thinner', self.tab.inner_text('#P02 .notes'))

    def test_send_with_an_empty_box_does_nothing(self):
        self.open()
        posts = []
        self.tab.on('request', lambda r: posts.append(r.url) if r.method == 'POST' else None)
        self.tab.fill('.compose[data-part="P01"] textarea', '   ')
        self.tab.click('.compose[data-part="P01"] .primary')
        self.tab.wait_for_timeout(300)
        self.assertEqual((posts, self.notes()), ([], []))
        self.assertTrue(self.tab.locator('#toast').is_hidden())

    def test_confirm_writes_a_confirm_note_with_the_box_words(self):
        self.open()
        self.tab.fill('.compose[data-part="P03"] textarea', 'round tips, as drawn')
        self.tab.click('#P03 [data-confirm]')
        note = self.saved(1)[0]
        self.assertEqual(note['text'], 'Confirmed P03 wing tips. round tips, as drawn')
        self.assertIs(note['confirm'], True)
        self.assertNotIn('checks', note)              # no photos, nothing checked
        self.assertEqual(self.tab.input_value('.compose[data-part="P03"] textarea'), '')
        self.assertRegex(self.tab.inner_text('#P03 .bhead .chip').lower(), r'^confirmed \d{4}-\d\d-\d\d$')

    def test_confirm_with_a_difference_open(self):
        self.open()
        checks = self.tab.evaluate('window.research.data.parts.find(p => p.id === "P01").checks')
        self.assertEqual(checks['open'], 1)
        self.tab.click('#P01 [data-confirm]')
        note = self.saved(1)[0]
        self.assertEqual(note['checks'], checks)
        self.assertEqual(note['text'], 'Confirmed P01 fuselage. Photos passed %d of %d; 1 difference open' % (
            checks['passed'], checks['of']))
        day = os.path.basename(sorted(glob.glob(os.path.join(self.tmp, 'notes', '*.json')))[0])[:10]
        self.assertIn(('Confirmed %s, with 1 difference open' % day).lower(), self.tab.inner_text('#P01 .bhead').lower())

    def test_each_filter_chip_shows_the_parts_it_names(self):
        self.b.note(self.folder, '2026-12-19_100000', {'part': 'P03'}, 'Confirmed P03 wing tips', confirm=True)
        self.b.note(self.folder, '2026-12-19_100100', {'part': 'P02'}, 'the canopy is tinted')
        self.open()
        want = {'All': ['P01', 'P02', 'P03'], 'Moving': ['P01', 'P02'], 'Not confirmed': ['P01', 'P02'],
                'With notes': ['P02', 'P03']}
        for chip, parts in want.items():
            self.tab.click('#toc .filters button:text-is("%s")' % chip)
            self.assertEqual(self.shown(), [parts, parts], chip)
            self.assertEqual(self.tab.inner_text('#toc .filters .chip.on'), chip)
        # A note sent keeps the filter.
        self.tab.fill('.compose[data-part="P02"] textarea', 'and the frame is black')
        self.tab.click('.compose[data-part="P02"] .primary')
        self.saved(3)
        self.assertEqual(self.shown(), [want['With notes']] * 2)

    def test_tell_my_agent_writes_a_note_listing_the_problems(self):
        self.open()
        data = self.tab.evaluate('window.research.data')
        self.assertTrue(data['problems'])
        self.tab.click('details.problems summary [data-tell]')
        note = self.saved(1)[0]
        self.assertEqual(note['text'], 'Problems in the research (%d):\n%s' % (
            len(data['problems']), '\n'.join('- ' + p for p in data['problems'])))
        self.assertEqual(note['research'], {'part': data['problems_part']})


if __name__ == '__main__':
    unittest.main()
