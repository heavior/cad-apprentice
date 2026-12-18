"""Browser test for the research page in print (D12): the page opened as a file, printed to A4 by
Chrome, and the PDF read back page by page.

Run from this folder (needs uv):

    uv run -q --with playwright==1.61.0 --with pypdf python -m unittest test_research_page

It prints the test plane of tools/test_research.py, whose first part has eleven photos. With
RESEARCH_PROJECT set to a project folder that has research/ inside (a copy of SR-10's, never the
person's own), it prints that one too.
"""
import html
import os
import re
import shutil
import sys
import tempfile
import unittest

from playwright.sync_api import sync_playwright
from pypdf import PdfReader

import testkey  # noqa: F401  (the notes key in a temporary home)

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


if __name__ == '__main__':
    unittest.main()
