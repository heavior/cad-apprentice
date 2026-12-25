"""Browser tests for the research page: in print (D12), the page opened as a file, printed to A4 by
Chrome, and the PDF read back page by page; and as the viewer's server sends it (D2, D9, D10, D11,
D19, D20), with its notes, the 2D viewer and paper.

Run from this folder (needs uv):

    uv run -q --no-project --with playwright==1.61.0 --with pypdf python -m unittest test_research_page

It prints the test plane of tools/test_research.py, whose first part has eleven photos. With
RESEARCH_PROJECT set to a project folder that has research/ inside (a copy of a real project's, never the
person's own), it prints that one too.
"""
import base64
import datetime
import glob
import html
import json
import os
import re
import shutil
import struct
import sys
import tempfile
import threading
import unittest
import zlib

from pypdf import PdfReader

import testkey  # noqa: F401  (the notes key in a temporary home)
import serve
import test_viewer as tv

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'tools'))
import research_page  # noqa: E402
import test_research  # noqa: E402
sys.path.pop(0)


def setUpModule():
    global BROWSER
    tv.setUpModule()                  # one browser, the libraries from the tests' own cache
    BROWSER = tv.BROWSER


def tearDownModule():
    tv.tearDownModule()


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


def png(path, w, h, colour=(40, 90, 160)):
    """A w×h PNG with a gradient across it, written by hand (no Pillow in the browser tests)."""
    def chunk(tag, data):
        c = struct.pack('>I', len(data)) + tag + data
        return c + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)
    row = b'\x00' + b''.join(bytes(((c + x) % 256 for c in colour)) for x in range(w))
    with open(path, 'wb') as f:
        f.write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
                + chunk(b'IDAT', zlib.compress(row * h, 1)) + chunk(b'IEND', b''))


def png_size(path):
    with open(path, 'rb') as f:
        return struct.unpack('>II', f.read(24)[16:24])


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
        self.assertIn('Not checked: The first mock-up (mock wing).', p01)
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
        # The page is written into research/, as research_page.py does: so into a copy of it, never the
        # project's own. The rest of the project (its STLs, too big to copy) is linked beside the copy.
        real = os.path.abspath(os.environ['RESEARCH_PROJECT'])
        project = os.path.join(self.tmp, os.path.basename(real))
        os.makedirs(project)
        for name in os.listdir(real):
            if name != 'research':
                os.symlink(os.path.join(real, name), os.path.join(project, name))
        shutil.copytree(os.path.join(real, 'research'), os.path.join(project, 'research'), symlinks=True)
        pages, found, checked = self.check_print(os.path.join(project, 'research'))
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
        self.context = tv.new_context(viewport={'width': 1600, 'height': 1000})
        self.addCleanup(self.context.close)
        self.tab = self.context.new_page()
        self.said = []
        # The 3D page looks for a 3D mouse's driver, which the tests keep away: that error isn't one.
        self.tab.on('console', lambda m: m.location['url'].startswith('https://127.51.68.120')
                    or self.said.append('%s: %s' % (m.type, m.text)))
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
        self.assertEqual(self.tab.inner_text('#top .seg a.on'), 'Project')
        self.tab.click('#top .seg a:text("3D model")')
        self.tab.wait_for_url(self.url + '/')
        # The 3D page is in a frame over this one, which stays as it was (test_pages.py).
        model = self.tab.frame_locator('iframe[data-page="/"]')
        model.locator('#unseen:not([hidden])').wait_for()
        self.assertEqual(model.locator('.seg a.on').inner_text(), '3D model')
        model.locator('.seg a:text("Project")').click()
        self.tab.wait_for_url(self.url + '/research')
        # With a model, Open in 3D beside Print goes there too.
        self.assertEqual(self.tab.inner_text('#go3d'), 'Open in 3D')
        self.tab.click('#go3d')
        self.tab.wait_for_url(self.url + '/')
        self.no_errors()

    def test_every_picture_opens_large_a_documents_and_one_put_in_by_hand(self):
        # His rule, 2026-12-18: "EVERY SINGLE IMAGE MUST BE ENLARGABLE".
        os.makedirs(os.path.join(self.folder, 'figures'))
        test_research.tiny_png(os.path.join(self.folder, 'figures', 'curves.png'))
        with open(os.path.join(self.folder, 'tail.md'), 'w', encoding='utf-8') as f:
            f.write('# The tail\n\n![the curves](figures/curves.png)\n')
        self.open()
        # A document's figure opens in the 2D viewer, as every picture does (his rule: each preview the
        # same), and takes a note.
        self.tab.click('#docs label.pic')
        self.tab.wait_for_function('() => window.research.viewer && window.research.viewer.ann.W > 0')
        self.assertFalse(self.tab.is_visible('.box:has(img[src="/research/figures/curves.png"])'))
        self.assertEqual(self.tab.inner_text('#v2d .where'), 'curves.png')
        self.assertTrue(self.tab.locator('#v2d.viewing').count() == 1)
        self.tab.click('#v2d .vtools .tb')
        box = self.tab.locator('#v2d .paper').bounding_box()
        self.tab.mouse.move(box['x'] + box['width'] / 2 - 20, box['y'] + box['height'] / 2)
        self.tab.mouse.down()
        self.tab.mouse.move(box['x'] + box['width'] / 2 + 20, box['y'] + box['height'] / 2, steps=4)
        self.tab.mouse.up()
        self.tab.click('#v2d .exit .primary')
        self.assertEqual(self.saved(1)[0]['research'], {'part': None, 'on': 'photo', 'file': 'figures/curves.png', 'mode': 'photo'})
        self.tab.keyboard.press('Escape')
        self.tab.wait_for_selector('#v2d', state='hidden')
        # A picture put in the page by hand, in no label of the page's own.
        self.tab.evaluate("""() => { const i = document.createElement('img'); i.id = 'hand';
            i.src = '/research/figures/curves.png'; i.style.width = '80px'; document.querySelector('#docs').append(i); }""")
        self.tab.click('#hand')
        self.tab.wait_for_selector('#big img[src$="/research/figures/curves.png"]')
        self.assertTrue(self.tab.is_visible('#big'))
        self.tab.keyboard.press('Escape')
        self.assertEqual(self.tab.locator('#big').count(), 0)
        self.tab.click('#hand')
        self.tab.click('#big', position={'x': 5, 'y': 5})
        self.assertEqual(self.tab.locator('#big').count(), 0)
        self.no_errors()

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
        # Confirmed today: a day before would be older than the sample's model files, written as the test starts,
        # and so "model changed since".
        today = datetime.date.today().isoformat()
        self.b.note(self.folder, today + '_000000', {'part': 'P03'}, 'Confirmed P03 wing tips', confirm=True)
        self.b.note(self.folder, today + '_000100', {'part': 'P02'}, 'the canopy is tinted')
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
        self.tab.click('details[data-fold="problems"] summary [data-tell]')
        note = self.saved(1)[0]
        self.assertEqual(note['text'], 'Problems in the research (%d):\n%s' % (
            len(data['problems']), '\n'.join('- ' + p for p in data['problems'])))
        self.assertEqual(note['research'], {'part': data['problems_part']})

    def test_folds_and_features_boxes_keep_their_state_when_the_page_is_fetched_again(self):
        # The traced fold looks like the problems fold while pictures are left: each keeps its own
        # state, and only the problems fold has the button.
        self.open()
        state = '''() => [Object.fromEntries([...document.querySelectorAll('details.fold')].map((d) => [d.dataset.fold, d.open])),
          [...document.querySelectorAll('input.more:checked')].map((i) => i.id)]'''
        folds, _ = self.tab.evaluate(state)
        self.assertEqual((folds.get('problems'), folds.get('traced')), (True, True))
        self.assertEqual(self.tab.locator('details.fold [data-tell]').count(), 1)
        self.assertEqual(self.tab.locator('details[data-fold="problems"] [data-tell]').count(), 1)
        box = self.tab.evaluate("document.querySelector('input.more').id")
        self.tab.evaluate('''(box) => { document.querySelector('details[data-fold="problems"]').open = false;
          document.getElementById(box).checked = true; }''', box)
        want = self.tab.evaluate(state)
        self.assertEqual(want, [dict(folds, problems=False), [box]])
        self.tab.evaluate('window.research.refresh()')
        self.assertEqual(self.tab.evaluate(state), want)
        self.assertEqual(self.tab.locator('details.fold [data-tell]').count(), 1)


VIEW_LOCKED = 'Save or discard your marks to move the view'
SAVE_HINT = 'Save sends the %s with your marks and this note to your agent, filed under %s. It shows on the block until your agent answers.'


class TwoD(Served):
    """Served, with renders, and what the 2D viewer's tests do."""

    def make(self):
        folder = super().make()
        os.makedirs(os.path.join(folder, 'renders'), exist_ok=True)
        for name, when in (('P01-side.png', 1000), ('P01-top.png', 2000), ('P02-side.png', 1000)):
            path = os.path.join(folder, 'renders', name)
            png(path, 120, 80, (200, 120, 40))
            os.utime(path, (1765000000 + when, 1765000000 + when))
        return folder

    def where(self):
        return self.tab.inner_text('#v2d .where')

    def click_pic(self, part, i, which='photo', comment=True):
        """Clicks a picture of part's block: the i-th photo, the model beside it, or the i-th render. It
        opens to look at; comment, then Comment turns the pens on."""
        sel = {'photo': '#%s .pp .pair > .pic:first-child', 'model': '#%s .pp .pair > .pic.model',
               'render': '#%s .pic.render'}[which] % part
        self.tab.locator(sel).nth(i).click(position={'x': 20, 'y': 20})
        self.tab.wait_for_selector('#v2d:not([hidden])')
        self.painted()
        if comment:
            self.tab.click('#v2d .vtools .tb')
            self.tab.wait_for_selector('#v2d:not(.viewing)')

    def pen(self, pics, i):
        """Clicks the pen of the i-th of pics, which shows when the pointer is over its picture."""
        pic = self.tab.locator(pics).nth(i)
        pic.hover()
        pic.locator('.pen').click()
        self.painted()

    def shut(self):
        """Closes the picture from its comment: Esc ends the comment and the picture stays to look at, as on
        the 3D page; the next Esc closes it."""
        self.tab.keyboard.press('Escape')
        self.tab.wait_for_selector('#v2d.viewing:not([hidden])')
        self.tab.keyboard.press('Escape')
        self.tab.wait_for_selector('#v2d', state='hidden')

    def painted(self):
        self.tab.wait_for_function('() => window.research.viewer && window.research.viewer.ann.W > 0')
        self.tab.wait_for_timeout(50)

    def canvas(self):
        return self.tab.evaluate('[document.querySelector("#v2d .paper canvas").width, document.querySelector("#v2d .paper canvas").height]')

    def mode_buttons(self):
        return self.tab.evaluate('[...document.querySelectorAll("#v2d .papers button")].map(b => [b.textContent, b.disabled, b.title, b.classList.contains("on")])')

    def mark(self):
        """A pen stroke across the middle of the part of the picture on screen."""
        x, y = self.tab.evaluate("""() => { const { paper, stage } = window.research.viewer.ann, a = paper.getBoundingClientRect(), b = stage.getBoundingClientRect();
          return [(Math.max(a.left, b.left) + Math.min(a.right, b.right)) / 2, (Math.max(a.top, b.top) + Math.min(a.bottom, b.bottom)) / 2]; }""")
        self.tab.mouse.move(x - 30, y)
        self.tab.mouse.down()
        self.tab.mouse.move(x, y + 10, steps=4)
        self.tab.mouse.move(x + 30, y, steps=4)
        self.tab.mouse.up()
        self.tab.wait_for_function('() => window.research.viewer.ann.locked')

    def save(self, n):
        """Saves the marks: paper closes, a picture stays open to look at."""
        self.tab.click('#v2d .exit .primary')
        self.tab.wait_for_function('() => document.querySelector("#v2d").hidden || document.querySelector("#v2d").classList.contains("viewing")')
        return self.saved(n)



class Viewer(TwoD):
    """Step 4.2: the 2D viewer, photo2d.js."""

    def test_opens_from_the_picture_and_from_its_pen(self):
        self.open()
        files = self.tab.evaluate('window.research.data.parts[0].photos.map(p => p.file)')
        self.click_pic('P01', 2)
        self.assertEqual(self.where(), 'P01 fuselage · photo 3 of 10')
        self.assertEqual(self.tab.inner_text('#v2d .side h4'), os.path.basename(files[2]))
        self.assertEqual(self.tab.inner_text('#v2d .papers .on'), 'Side by side')
        self.shut()
        # The pen on the model beside a photo opens that photo, side by side.
        self.pen('#P01 .pp .pair > .pic.model', 0)
        self.assertEqual(self.where(), 'P01 fuselage · photo 1 of 10')
        self.shut()
        self.pen('#P01 .pic.render', 1)
        self.assertEqual(self.where(), 'P01 fuselage · render 2 of 2')
        self.assertEqual(self.tab.inner_text('#v2d .side h4'), 'P01-side.png')    # newest first
        self.assertIn('View\nside', self.tab.inner_text('#v2d .side dl'))
        self.assertTrue(self.tab.locator('#v2d .papers').is_hidden())
        self.shut()
        self.click_pic('P02', 0, 'render')
        self.assertEqual(self.where(), 'P02 canopy · render 1 of 1')
        self.no_errors()

    def test_the_three_modes(self):
        self.open()
        self.click_pic('P01', 0)
        self.assertEqual(self.canvas(), [2 + 24 + 2, 2])          # the photo, a gap, the model as tall
        self.assertEqual(self.tab.evaluate('window.research.viewer.block()'), {
            'part': 'P01', 'on': 'photo', 'file': 'references/S01-01-passed.png', 'mode': 'side',
            'camera': self.tab.evaluate('window.research.data.parts[0].photos[0].camera')})
        self.tab.click('#v2d .papers button:text-is("Model over the photo")')
        self.painted()
        self.assertEqual(self.canvas(), [2, 2])
        self.assertEqual(self.tab.evaluate('window.research.viewer.block().mode'), 'over')
        self.tab.click('#v2d .papers button:text-is("Photo only")')
        self.assertEqual(self.tab.evaluate('window.research.viewer.block().mode'), 'photo')
        self.assertEqual(self.tab.inner_text('#v2d .papers .on'), 'Photo only')
        # A photo with no model from its camera shows alone; the other two say why they're grey.
        self.shut()
        self.click_pic('P01', 5)
        self.assertEqual(self.tab.inner_text('#v2d .side h4'), 'S01-06-nomatch.png')
        self.assertEqual(self.mode_buttons(), [
            ['Side by side', True, 'No model from this camera yet', False],
            ['Model over the photo', True, 'No model from this camera yet', False],
            ['Photo with its lines', True, 'No lines read off this photo yet', False],
            ['Photo only', False, '', True]])

    def test_lines_by_name_hidden_on_ask_and_the_one_under_the_pointer_stands_out(self):
        png(os.path.join(self.folder, 'references', 'S01-01-passed.png'), 400, 300, (230, 230, 230))
        os.makedirs(os.path.join(self.folder, 'renders', 'lines'), exist_ok=True)
        png(os.path.join(self.folder, 'renders', 'lines', 'S01-01-passed.png'), 400, 300, (0, 0, 0))
        data = os.path.join(self.folder, 'renders', 'lines', 'S01-01-passed.json')
        with open(data, 'w') as f:
            json.dump({'photo': 'S01-01-passed.png', 'size': [400, 300], 'lines': [
                {'id': 'L01', 'name': 'canopy frame', 'kind': 'outline', 'confidence': 0.8, 'status': 'open',
                 'colour': '#ff0000', 'dashed': False, 'runs': [[[40, 100], [360, 100]]]},
                {'id': 'L02', 'name': 'wing root', 'kind': 'panel', 'confidence': 0.6, 'status': 'open',
                 'colour': '#0000ff', 'dashed': True, 'runs': [[[40, 220], [360, 220]]]},
                {'id': 'L03', 'name': '<b>no runs</b>', 'runs': [[[1, 'x']]]}]}, f)
        self.open()
        self.click_pic('P01', 0)
        self.tab.click('#v2d .papers button:text-is("Photo with its lines")')
        self.tab.wait_for_function('() => window.research.viewer.traced')
        v = 'window.research.viewer'
        self.assertEqual(self.tab.evaluate(v + '.traced.data.lines.map(l => l.name)'), ['canopy frame', 'wing root'])
        self.assertEqual(self.tab.evaluate(v + '.traced.labels.length'), 2)
        button = self.tab.locator('#v2d .zoom .names')
        self.assertEqual(button.inner_text(), 'Hide names')
        k = self.tab.evaluate(v + '.traced.k')
        red = ('p => { const d = document.querySelector("#v2d .paper canvas").getContext("2d")'
               '.getImageData(p[0], p[1], 1, 1).data; return d[0] - d[2] > 60; }')
        self.assertTrue(self.tab.evaluate(red, [round(200 * k), round(100 * k)]))
        button.click()
        self.assertEqual((button.inner_text(), self.tab.evaluate(v + '.traced.labels.length')), ('Show names', 0))
        self.assertTrue(self.tab.evaluate(red, [round(200 * k), round(100 * k)]))       # the lines stay

        def at(x, y):                                                 # photo pixels to the screen
            return self.tab.evaluate('p => { const r = document.querySelector("#v2d .paper canvas").getBoundingClientRect(); '
                                     'return [r.left + p[0] * r.width / 400, r.top + p[1] * r.height / 300]; }', [x, y])
        size = self.tab.evaluate('[document.querySelector("#v2d .paper canvas.hover").width, '
                                 'document.querySelector("#v2d .paper canvas.hover").height]')
        self.assertEqual(size, self.canvas())
        lit = ('s => [...document.querySelector("#v2d .paper canvas.hover").getContext("2d")'
               '.getImageData(0, 0, s[0], s[1]).data].some(v => v)')
        self.tab.mouse.move(*at(200, 222))
        self.tab.wait_for_function('() => window.research.viewer.hot === 1')
        self.assertTrue(self.tab.evaluate(lit, size))
        self.tab.mouse.move(*at(200, 160))                            # between the lines, near neither
        self.tab.wait_for_function('() => window.research.viewer.hot === null')
        self.assertFalse(self.tab.evaluate(lit, size))
        button.click()                                                # names back: a name lights its line
        box = self.tab.evaluate(v + '.traced.labels.find(b => b.i === 0)')
        self.tab.mouse.move(*at((box['x'] + box['w'] / 2) / k, (box['y'] + box['h'] / 2) / k))
        self.tab.wait_for_function('() => window.research.viewer.hot === 0')
        self.tab.mouse.move(5, 5)
        # Data that can't be read: the picture of the lines instead, and no names button.
        with open(data, 'w') as f:
            f.write('not json')
        os.utime(data, (1765100000, 1765100000))
        self.shut()
        self.open()
        self.click_pic('P01', 0)
        self.tab.click('#v2d .papers button:text-is("Photo with its lines")')
        self.painted()
        self.tab.wait_for_timeout(200)
        self.assertIsNone(self.tab.evaluate(v + '.traced'))
        self.assertTrue(button.is_hidden())
        self.no_errors()

    def test_next_previous_and_the_filmstrip(self):
        self.open()
        self.click_pic('P01', 0)
        self.tab.click('#v2d .navbtn.next')
        self.painted()
        self.assertEqual(self.where(), 'P01 fuselage · photo 2 of 10')
        self.tab.keyboard.press('ArrowRight')
        self.assertEqual(self.where(), 'P01 fuselage · photo 3 of 10')
        self.tab.keyboard.press('ArrowLeft')
        self.tab.keyboard.press('ArrowLeft')
        self.tab.keyboard.press('ArrowLeft')      # round to the last render
        self.assertEqual(self.where(), 'P01 fuselage · render 2 of 2')
        # The filmstrip: the photos, then the renders, each kind labelled.
        film = self.tab.evaluate('[...document.querySelectorAll("#v2d .film > *")].map(x => x.tagName === "IMG" ? x.title : x.textContent)')
        photos = self.tab.evaluate('window.research.data.parts[0].photos.map(p => p.file)')
        self.assertEqual(film, ['Photos'] + photos + ['Model', 'renders/P01-top.png', 'renders/P01-side.png'])
        self.assertEqual(self.tab.get_attribute('#v2d .film img.on', 'title'), 'renders/P01-side.png')
        self.tab.click('#v2d .film img[title="%s"]' % photos[3])
        self.painted()
        self.assertEqual(self.where(), 'P01 fuselage · photo 4 of 10')
        self.assertEqual(self.tab.get_attribute('#v2d .film img.on', 'title'), photos[3])
        # Typing in the note box moves nothing.
        self.tab.click('#v2d .side textarea')
        self.tab.keyboard.press('ArrowRight')
        self.assertEqual(self.where(), 'P01 fuselage · photo 4 of 10')

    def test_zoom_and_fit(self):
        self.open()
        self.click_pic('P01', 0, 'render')
        chip = '#v2d .zoom .chip'
        fitted = self.tab.inner_text(chip)
        self.assertRegex(fitted, r'^\d+%$')
        box = self.tab.locator('#v2d .astage').bounding_box()
        self.tab.mouse.move(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
        self.tab.mouse.wheel(0, -400)
        self.tab.wait_for_function('([s, f]) => document.querySelector(s).textContent !== f', arg=[chip, fitted])
        self.assertGreater(int(self.tab.inner_text(chip)[:-1]), int(fitted[:-1]))
        # A right drag pans it.
        left = self.tab.evaluate('window.research.viewer.ann.ox')
        self.tab.mouse.down(button='right')
        self.tab.mouse.move(box['x'] + box['width'] / 2 + 80, box['y'] + box['height'] / 2, steps=4)
        self.tab.mouse.up(button='right')
        self.assertAlmostEqual(self.tab.evaluate('window.research.viewer.ann.ox') - left, 80, delta=2)
        self.tab.click('#v2d .zoom button:text-is("Fit")')
        self.assertEqual(self.tab.inner_text(chip), fitted)

    def test_a_pen_mark_locks_the_view(self):
        self.open()
        self.click_pic('P01', 0)
        self.mark()
        for name, disabled, title, on in self.mode_buttons():
            self.assertEqual((disabled, title), (True, VIEW_LOCKED), name)
        for b in ('prev', 'next'):
            self.assertEqual(self.tab.evaluate('b => [document.querySelector("#v2d .navbtn." + b).disabled, document.querySelector("#v2d .navbtn." + b).title]', b),
                             [True, VIEW_LOCKED])
        self.assertEqual(self.tab.get_attribute('#v2d .film', 'title'), VIEW_LOCKED)
        self.tab.keyboard.press('ArrowRight')
        self.tab.locator('#v2d .film img').nth(4).click(force=True)
        self.assertEqual(self.where(), 'P01 fuselage · photo 1 of 10')
        # Undone, the view moves again.
        self.tab.keyboard.press('Meta+z' if sys.platform == 'darwin' else 'Control+z')
        self.tab.wait_for_function('() => !window.research.viewer.ann.locked')
        self.assertEqual(self.mode_buttons()[0][:3], ['Side by side', False, ''])
        self.tab.keyboard.press('ArrowRight')
        self.assertEqual(self.where(), 'P01 fuselage · photo 2 of 10')

    def test_nothing_moves_when_a_line_starts(self):
        # The bar must not grow at the first mark: the picture would jump under the pen, mid-line.
        self.open()
        where = '''() => ['.v2bar', '.vstage', '.paper'].map(s => { const r = document.querySelector('#v2d ' + s).getBoundingClientRect();
          return [r.x, r.y, r.width, r.height]; })'''
        for width in (1400, 900, 660, 380):
            self.tab.set_viewport_size({'width': width, 'height': 900})
            for part, i, which in (('P01', 0, 'photo'), ('P01', 0, 'render')):
                with self.subTest(width=width, which=which):
                    self.click_pic(part, i, which)
                    before = self.tab.evaluate(where)
                    x, y, w, h = before[2]
                    self.tab.mouse.move(x + w / 2 - 20, y + h / 2)
                    self.tab.mouse.down()
                    self.tab.mouse.move(x + w / 2, y + h / 2 + 8, steps=4)
                    self.tab.wait_for_function('() => window.research.viewer.ann.locked')
                    self.tab.wait_for_timeout(60)
                    during = self.tab.evaluate(where)
                    self.tab.mouse.up()
                    self.assertEqual(during, before, 'moved while the line was drawn')
                    self.assertEqual(self.tab.evaluate(where), before, 'moved after the line')
                    self.assertNotIn(VIEW_LOCKED, self.tab.inner_text('#v2d'))
                    self.tab.click('#v2d .exit button:text-is("Discard")')
                    self.tab.click('#v2d .vclose')

    def test_discard_leaves_at_once_esc_asks_first(self):
        self.open()
        self.click_pic('P01', 0)
        self.tab.click('#v2d .exit button:text-is("Discard")')      # no marks: back to looking
        self.tab.wait_for_selector('#v2d.viewing')
        self.tab.click('#v2d .vtools .tb')
        self.mark()
        self.tab.click('#v2d .exit button:text-is("Discard")')      # marks: Discard asks nothing, as on the 3D page
        self.tab.wait_for_selector('#v2d.viewing')
        self.assertTrue(self.tab.locator('dialog#ask[open]').count() == 0)
        self.assertEqual(self.notes(), [])
        self.tab.click('#v2d .vtools .tb')
        self.mark()
        self.tab.keyboard.press('Escape')                            # Esc still asks: a press too many loses the work
        self.tab.wait_for_selector('dialog#ask[open]')
        self.assertIn('Discard your marks?', self.tab.inner_text('dialog#ask'))
        self.tab.click('dialog#ask button:text-is("Keep")')
        self.assertTrue(self.tab.evaluate('window.research.viewer.ann.locked'))

    def test_a_note_on_a_photo_and_one_on_a_render(self):
        self.open()
        self.click_pic('P01', 0)
        self.assertEqual(self.tab.inner_text('#v2d .side .hint'), SAVE_HINT % ('photo', 'P01'))
        self.tab.fill('#v2d .side textarea', 'the nose is longer')
        self.mark()
        note = self.save(1)[0]
        self.assertEqual(note['text'], 'the nose is longer')
        self.assertEqual(note['research'], {'part': 'P01', 'on': 'photo', 'file': 'references/S01-01-passed.png',
                                            'mode': 'side', 'camera': note['research']['camera']})
        self.assertIsInstance(note['research']['camera'], dict)
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, 'notes', note['picture'])))
        self.assertEqual(png_size(os.path.join(self.tmp, 'notes', note['picture']))[1], 2)
        self.tab.keyboard.press('Escape')                 # saved, the photo stays open to look at
        # Over a render, on another part.
        self.click_pic('P02', 0, 'render')
        self.assertEqual(self.tab.inner_text('#v2d .side .hint'), SAVE_HINT % ('render', 'P02'))
        self.assertEqual(self.tab.input_value('#v2d .side textarea'), '')
        self.tab.fill('#v2d .side textarea', 'the hinge is at the back')
        self.mark()
        note = self.save(2)[1]
        self.assertEqual((note['text'], note['research']), ('the hinge is at the back',
                                                            {'part': 'P02', 'on': 'render', 'file': 'renders/P02-side.png'}))
        # After a reload the photo and the render say they have a note, and the notes show on their blocks.
        self.tab.reload()
        self.tab.wait_for_selector('.compose')
        first = self.tab.locator('#P01 .pp').nth(0)
        self.assertEqual(first.locator('.pair > .pic:first-child .marked').count(), 1)
        self.assertEqual(self.tab.locator('#P01 .marked').count(), 1)
        self.assertEqual(self.tab.locator('#P02 .pic.render .marked').count(), 1)
        self.assertIn('the nose is longer', self.tab.inner_text('#P01 .notes'))
        self.assertIn('the hinge is at the back', self.tab.inner_text('#P02 .notes'))
        self.no_errors()

    def test_a_notes_picture_opens_in_the_viewer_and_takes_a_note(self):
        self.open()
        self.click_pic('P01', 0)
        self.mark()
        first = self.save(1)[0]['picture'][:-4]
        self.tab.keyboard.press('Escape')
        self.tab.locator('#P01 .note label.pic').first.click()
        self.painted()
        self.assertTrue(self.where().startswith('P01 fuselage · your note, '), self.where())
        self.assertTrue(self.tab.locator('#v2d .film').is_hidden())
        self.assertTrue(self.tab.locator('#v2d .navbtn.next').is_hidden())
        self.tab.click('#v2d .vtools .tb')
        self.mark()
        self.assertEqual(self.save(2)[1]['research'], {'part': 'P01', 'on': 'note', 'note': first})
        self.tab.keyboard.press('Escape')
        self.assertIn('marks on your note of', self.tab.inner_text('#P01'))
        self.no_errors()

    def test_a_note_from_the_3d_viewer_shows_and_its_picture_opens(self):
        notes = os.path.join(self.tmp, 'notes')
        os.makedirs(notes, exist_ok=True)
        png(os.path.join(notes, '2026-12-18_090000.png'), 80, 60)
        with open(os.path.join(notes, '2026-12-18_090000.json'), 'w') as f:
            json.dump({'text': 'the canopy is lower', 'marks': [], 'picture': '2026-12-18_090000.png'}, f)
        self.open()
        self.assertIn('the canopy is lower', self.tab.inner_text('#model-notes'))
        self.tab.locator('#model-notes .note label.pic').first.click()
        self.painted()
        self.assertTrue(self.where().startswith('your note, '), self.where())
        self.tab.click('#v2d .vtools .tb')
        self.mark()
        self.assertEqual(self.save(2)[1]['research'], {'part': None, 'on': 'note', 'note': '2026-12-18_090000'})
        self.no_errors()

    def refuse_notes(self):
        """The server refuses every note, as it does one from another site or one too big."""
        self.tab.route('**/notes', lambda r: r.fulfill(status=403, json={'error': 'refused for the test'})
                       if r.request.method == 'POST' else r.continue_())

    def test_a_refused_save_says_why_and_keeps_the_marks_and_words(self):
        self.open()
        self.refuse_notes()
        self.click_pic('P01', 0)
        self.tab.fill('#v2d .side textarea', 'the nose is longer')
        self.mark()
        self.tab.click('#v2d .exit .primary')
        self.tab.wait_for_selector('#v2d .amsg.bad')
        self.assertEqual(self.tab.inner_text('#v2d .amsg.bad'), 'Not saved: refused for the test')
        # Still drawing, with the marks and the words, and Save works again.
        self.assertTrue(self.tab.evaluate('window.research.viewer.ann.locked'))
        self.assertFalse(self.tab.evaluate('document.querySelector("#v2d").classList.contains("viewing")'))
        self.assertEqual(self.tab.input_value('#v2d .side textarea'), 'the nose is longer')
        self.assertFalse(self.tab.is_disabled('#v2d .exit .primary'))
        self.assertEqual(self.notes(), [])
        # A word note in a block: the toast says why and the box keeps its words.
        self.tab.keyboard.press('Escape')                       # marks: Esc asks, Discard goes back to looking
        self.tab.click('dialog#ask button:text-is("Discard")')
        self.tab.wait_for_selector('#v2d.viewing')
        self.tab.keyboard.press('Escape')
        self.tab.wait_for_selector('#v2d', state='hidden')
        box = '.compose[data-part="P02"] textarea'
        self.tab.fill(box, 'the frame is thinner')
        self.tab.click('.compose[data-part="P02"] .primary')
        self.tab.wait_for_selector('#toast.bad:not([hidden])')
        self.assertEqual(self.tab.inner_text('#toast'), 'Not saved: refused for the test')
        self.assertEqual(self.tab.input_value(box), 'the frame is thinner')
        self.assertEqual(self.notes(), [])

    def test_a_decal_opens_in_the_viewer_and_takes_a_note(self):
        os.makedirs(os.path.join(self.tmp, 'decals'))
        with open(os.path.join(self.tmp, 'decals', 'roundel.svg'), 'w', encoding='utf-8') as f:
            f.write('<svg xmlns="http://www.w3.org/2000/svg" width="80" height="80"><circle cx="40" cy="40" r="30" fill="red"/></svg>')
        spec = os.path.join(self.folder, 'spec.md')
        with open(spec, encoding='utf-8') as f:
            text = f.read()
        with open(spec, 'w', encoding='utf-8') as f:
            f.write(text.replace('## Sizes', '- id: F09\n  part: P01\n  name: roundel\n  kind: marking\n  level: 2\n'
                                 '  image: decals/roundel.svg\n  says: on the fin\n\n## Sizes', 1))
        self.open()
        self.tab.locator('#F09 label.pic.decal').click(position={'x': 10, 'y': 10})
        self.painted()
        self.assertTrue(self.tab.evaluate('document.querySelector("#v2d").classList.contains("viewing")'))
        self.tab.click('#v2d .vtools .tb')
        self.tab.fill('#v2d .side textarea', 'the ring is thicker')
        self.mark()
        note = self.save(1)[0]
        self.assertEqual((note['text'], note['research']['part'], note['research']['on'], note['research']['file']),
                         ('the ring is thicker', 'P01', 'decal', 'decals/roundel.svg'))
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, 'notes', note['picture'])))
        self.no_errors()

    def test_a_big_photo_side_by_side_saves_under_the_limit(self):
        refs = os.path.join(self.folder, 'references')
        png(os.path.join(refs, 'S01-01-passed.png'), 4032, 3024)
        png(os.path.join(self.folder, 'renders', 'match', 'S01-01-passed.png'), 4032, 3024, (230, 230, 230))
        self.open()
        self.click_pic('P01', 0)
        self.assertEqual(self.canvas(), [1600 + 24 + 1600, 1200])
        self.tab.fill('#v2d .side textarea', 'big')
        self.mark()
        note = self.save(1)[0]
        picture = os.path.join(self.tmp, 'notes', note['picture'])
        self.assertLess(os.path.getsize(picture), serve.MAX_NOTE)
        self.assertEqual(png_size(picture), (3224, 1200))
        # Each mark says where it is, in the photo's own pixels.
        self.assertTrue(all(m['on']['file'] == 'references/S01-01-passed.png' for m in note['marks'] if m.get('on')))


HINT = {
    'blank': 'A sketch of a part from nothing: blank or grid paper, the same pens as everywhere. It goes to your agent like any note, filed under the part.',
    'grid': 'Grid squares are not millimetres: write the sizes you mean.',
    'render': 'The render is faded under your pen so you can draw how the part should be. The sketch keeps which render it was drawn over.',
    'photo': 'The photo is faded under your pen so you can draw how the part should be. The sketch keeps which photo it was drawn over.',
}


class Commenting(TwoD):
    """Commenting is one thing on the 3D page and on the pictures: it looks the same and does the same."""
    ANN = {'3D page': 'viewer.notes', 'picture': 'window.research.viewer.ann'}
    BUTTON = {'3D page': '#t-comment', 'picture': '#v2d .vtools .tb'}

    def pages(self, comment=True):
        """Each page in turn, with the pens on: its name, and what its Annotate is called there."""
        for name, ann in self.ANN.items():
            if name == '3D page':
                self.tab.goto(self.url + '/')
                self.tab.wait_for_function('() => window.viewer && viewer.parts.leaves.size')
                if comment:
                    self.tab.click('#t-comment')
            else:
                self.open()
                self.click_pic('P01', 0, 'render', comment)
            if comment:
                self.tab.wait_for_function('() => %s.isOpen && %s.W > 0' % (ann, ann))
            yield name, ann

    def same(self, seen):
        a, b = seen['3D page'], seen['picture']
        self.assertEqual(sorted(a), sorted(b))
        for what in a:
            if what in b and isinstance(a[what], list) and len(a[what]) == len(b[what]):
                for x, y in zip(a[what], b[what]):
                    if isinstance(x, dict):
                        self.assertEqual({k: (x[k], y.get(k)) for k in x if x[k] != y.get(k)}, {}, what)
            self.assertEqual(a[what], b[what], '%s: the 3D page has the first, the picture the second' % what)

    def mark(self):
        """A pen stroke across the picture, in the color on."""
        x, y = self.spot()
        self.tab.click('.abar .tool[data-tool=pen]')
        self.tab.mouse.move(x - 30, y - 60)
        self.tab.mouse.down()
        self.tab.mouse.move(x + 30, y - 60, steps=4)
        self.tab.mouse.up()

    def spot(self):
        """The middle of the picture, on screen."""
        r = self.tab.locator('.paper').bounding_box()
        return r['x'] + r['width'] / 2, r['y'] + r['height'] / 2

    LOOK = """(sels) => { const out = {};
      const place = /^(width|height|inline-size|block-size|inset.*|top|left|right|bottom|transform-origin|perspective-origin)$/;
      for (const [name, sel, sized] of sels) {
        const all = [...document.querySelectorAll(sel)].filter((e) => e.getClientRects().length);
        out[name] = all.map((e) => { const s = getComputedStyle(e), o = {};
          for (const p of s) if (!p.startsWith('--') && (!place.test(p) || sized)) o[p] = s.getPropertyValue(p);
          if (sized) { delete o['inset-inline-end']; delete o['inset-inline-start']; for (const p of ['left', 'right', 'top', 'bottom', 'inset-block-start', 'inset-block-end']) delete o[p]; }
          return o; }); }
      return out; }"""

    def test_it_looks_the_same(self):
        seen = {}
        for name, ann in self.pages():
            bar = '#annotate' if name == '3D page' else '#v2d .v2bar'
            self.tab.click('.abar .tool[data-tool=text]')
            self.tab.mouse.click(*self.spot())
            self.tab.wait_for_selector('.atext')
            self.tab.evaluate('%s.msg.textContent = "Not saved"' % ann)
            self.tab.mouse.move(2, 500)
            self.tab.wait_for_timeout(400)                            # the colors' own transitions
            look = self.tab.evaluate(self.LOOK, [
                ['tools', bar + ' .tool', True], ['their pictures', bar + ' .tool svg', True], ['colors', bar + ' .color', True],
                ['widths', bar + ' .width', True], ['their lines', bar + ' .width span', True], ['Discard and Save', bar + ' .exit', True],
                ['the buttons', bar + ' .exit button', True], ['a message', '.amsg', False], ['the text box', '.atext', False]])
            for what, found in look.items():
                self.assertTrue(found, what)
            look['the bar'] = self.tab.evaluate("""(sel) => { const s = getComputedStyle(document.querySelector(sel));
              return ['color', 'background-color', 'box-shadow', 'border-bottom', 'padding', 'gap', 'font', 'line-height'].map((p) => s.getPropertyValue(p)); }""", bar + ' .abar')
            look['what the bar says'] = self.tab.evaluate("""(sel) => [...document.querySelectorAll(sel + ' :is(.tool, .color, .width, .exit button)')]
              .map((b) => [b.innerHTML, b.title, b.getAttribute('aria-label')]).sort()""", bar)     # the picture's bar has its name first, so its rows go another way
            self.tab.keyboard.type('hi')
            self.tab.keyboard.press('Enter')
            self.tab.keyboard.press('Escape')
            self.tab.wait_for_selector('#ask[open]')
            self.tab.wait_for_timeout(200)
            look.update(self.tab.evaluate(self.LOOK, [['the question', '#ask', True], ['its words', '#ask p', True], ['its buttons', '#ask button', True]]))
            look['what it asks'] = self.tab.inner_html('#ask')
            self.tab.click('#ask .plain')
            self.tab.wait_for_function('() => !%s.isOpen || document.querySelector("#v2d.viewing")' % ann)
            self.tab.mouse.move(2, 500)
            self.tab.wait_for_timeout(200)
            look.update(self.tab.evaluate(self.LOOK, [['the Comment button', self.BUTTON[name], True]]))
            look['on the Comment button'] = self.tab.inner_html(self.BUTTON[name])
            seen[name] = look
        self.same(seen)
        self.no_errors()

    def test_the_comment_button_turns_it_on_and_off(self):
        state = '(sel) => { const b = document.querySelector(sel); return [b.classList.contains("on"), b.getAttribute("aria-pressed")]; }'
        for name, ann in self.pages(comment=False):
            button = self.BUTTON[name]
            self.assertEqual(self.tab.evaluate(state, button), [False, 'false'])
            self.tab.click(button)
            self.assertEqual(self.tab.evaluate(state, button), [True, 'true'])
            self.tab.click(button)                                    # nothing drawn: off at once
            self.assertEqual(self.tab.evaluate(state, button), [False, 'false'])
            self.tab.click(button)
            x, y = self.spot()
            self.tab.mouse.move(x - 30, y)
            self.tab.mouse.down()
            self.tab.mouse.move(x + 30, y, steps=4)
            self.tab.mouse.up()
            self.tab.click(button)                                    # a mark: asks first
            self.tab.wait_for_selector('#ask[open]')
            self.tab.click('#ask .primary')
            self.assertEqual(self.tab.evaluate(state, button), [True, 'true'])
            self.assertEqual(self.tab.evaluate(ann + '.marks.length'), 1)

    def test_a_text_stays_where_it_was_typed(self):
        # Its box closes and the words are drawn on the picture: they must not hop.
        def shot():
            r = self.tab.locator('.astage').bounding_box()
            return 'data:image/png;base64,' + base64.b64encode(self.tab.screenshot(clip={
                'x': r['x'], 'y': r['y'], 'width': r['width'], 'height': r['height']})).decode()

        def ink(empty):
            """The box around the green that wasn't on the picture before, in screen px."""
            return self.tab.evaluate("""async (urls) => {
              const [was, now] = await Promise.all(urls.map(async (u) => { const i = new Image(); i.src = u; await i.decode();
                const c = document.createElement('canvas'); c.width = i.width; c.height = i.height;
                const g = c.getContext('2d'); g.drawImage(i, 0, 0); return { w: c.width, d: g.getImageData(0, 0, c.width, c.height).data }; }));
              const green = (d, p) => d[p] < 110 && d[p + 1] > 120 && d[p + 2] < 120;
              let b = [1e9, 1e9, -1, -1];
              for (let p = 0; p < now.d.length; p += 4) if (green(now.d, p) && !green(was.d, p)) { const q = p / 4, u = q % now.w, v = (q - u) / now.w;
                b = [Math.min(b[0], u), Math.min(b[1], v), Math.max(b[2], u), Math.max(b[3], v)]; }
              return b; }""", [empty, shot()])
        for name, ann in self.pages():
            self.tab.add_style_tag(content='.atext{caret-color:transparent!important;border-color:transparent!important}')
            self.tab.click('.abar .color[data-color="#2f9e44"]')
            middle = self.spot()
            for width, zoom in (('2', 1), ('4', 1), ('8', 1), ('4', 3)):
                self.tab.click('.abar .width[data-width="%s"]' % width)
                if zoom > 1:
                    self.mark()                                       # the 3D page zooms the picture only once it is marked
                    self.tab.evaluate(ann + '.zoomAt(300, 300, 3)')
                self.tab.click('.abar .tool[data-tool=text]')
                x, y = middle
                empty = shot()
                self.tab.mouse.click(x - 120, y + 60)
                self.tab.wait_for_selector('.atext')
                self.tab.keyboard.type('Hxg')
                self.tab.keyboard.press('Shift+Enter')
                self.tab.keyboard.type('Two')
                self.tab.wait_for_timeout(80)
                typed = ink(empty)
                self.assertGreater(typed[3], 0, 'the words are on screen')
                self.tab.keyboard.press('Enter')
                self.tab.wait_for_selector('.atext', state='detached')
                self.tab.wait_for_timeout(80)
                kept = ink(empty)
                for a, b in zip(typed, kept):
                    self.assertLessEqual(abs(a - b), 1, '%s, width %s: typed at %s, kept at %s' % (name, width, typed, kept))
                self.tab.keyboard.press('ControlOrMeta+z')
                self.assertEqual(self.tab.evaluate(ann + '.marks.length'), int(zoom > 1))

    def test_a_long_text_keeps_its_line_breaks_after_a_save(self):
        # The project page rebuilds its body after each save: what measures the breaks must live through it.
        said = 'note %d is ' + 'long enough to break its lines a few times before it comes to its end, ' * 3
        for name, ann in self.pages():
            for i in range(3):
                with self.subTest(name, saved=i):
                    if i:                                              # Save turned the pens off
                        self.tab.click(self.BUTTON[name])
                        self.tab.wait_for_function('() => %s.isOpen && %s.W > 0' % (ann, ann))
                    x, y = self.spot()
                    self.tab.click('.abar .tool[data-tool=text]')
                    self.tab.mouse.click(x + 60, y)
                    self.tab.keyboard.type(said % i)
                    rows = self.tab.evaluate(ann + '.textInput.rows')
                    self.tab.keyboard.press('Enter')
                    self.assertGreater(rows, 2)
                    self.assertEqual(self.tab.locator('.paper svg text tspan').count(), rows)
                    self.tab.evaluate("document.querySelector('.compose')?.insertAdjacentHTML('beforebegin', '<i id=old></i>')")
                    self.tab.click('.abar .exit .primary')
                    self.tab.wait_for_function('(b) => !document.querySelector(b).classList.contains("on")', arg=self.BUTTON[name])
                    self.tab.wait_for_function('() => !document.querySelector("#old")')      # the page was made anew

    def test_the_wheel_zooms_about_the_pointer(self):
        for name, ann in self.pages():
            x, y = self.spot()
            self.tab.mouse.move(x - 30, y - 60)
            self.tab.mouse.down()
            self.tab.mouse.move(x + 30, y - 60, steps=4)
            self.tab.mouse.up()
            for marks in ((True, False) if name == 'picture' else (True,)):    # the 3D page's own wheel moves its camera
                if not marks:
                    self.tab.keyboard.press('ControlOrMeta+z')
                    self.assertFalse(self.tab.evaluate(ann + '.locked'))
                    self.tab.evaluate(ann + '.fitPaper()')
                at = '([x, y]) => { const r = document.querySelector(".paper").getBoundingClientRect(); return [(x - r.x) / r.width, (y - r.y) / r.height, r.width]; }'
                p = [x + 80, y + 50]
                self.tab.mouse.move(*p)
                before = self.tab.evaluate(at, p)
                self.tab.mouse.wheel(0, -400)
                self.tab.wait_for_function('w => document.querySelector(".paper").getBoundingClientRect().width > w * 1.2', arg=before[2])
                after = self.tab.evaluate(at, p)
                self.assertAlmostEqual(after[2] / before[2], 1.822, 2)
                for a, b in zip(before[:2], after[:2]):
                    self.assertAlmostEqual(a, b, 2, 'the point under the pointer stays (marks: %s)' % marks)

    def test_letters_typed_zoomed_in_are_as_large_on_screen(self):
        every = []
        for name, ann in self.pages():
            x, y = self.spot()
            self.tab.mouse.move(x - 30, y - 60)
            self.tab.mouse.down()                                     # a mark: both pages now zoom the picture
            self.tab.mouse.move(x + 30, y - 60, steps=4)
            self.tab.mouse.up()
            sizes = []
            for zoom in (1, 4, 10):
                self.tab.evaluate(ann + '.fitPaper()')
                self.tab.evaluate('([x, y, z]) => { const a = %s, r = a.stage.getBoundingClientRect(); a.zoomAt(x - r.left, y - r.top, z); }' % ann, [x, y, zoom])
                self.tab.click('.abar .tool[data-tool=text]')
                self.tab.mouse.click(x, y)
                self.tab.keyboard.type('here')
                self.tab.keyboard.press('Enter')
                # As drawn, whatever the code says its size is.
                sizes.append(self.tab.evaluate('document.querySelector(".paper svg text").getBoundingClientRect().height'))
                self.assertEqual(self.tab.evaluate(ann + '.zoom'), zoom)
                self.tab.keyboard.press('ControlOrMeta+z')
            every.append(sizes)
        self.assertTrue(18 <= every[0][0] <= 27, every)               # 18 px letters and the room above and below
        for sizes in every:
            for h in sizes:
                self.assertAlmostEqual(h, every[0][0], delta=1, msg='3D page, picture at 1, 4, 10 times: %s' % every)

    def test_fit_by_its_key(self):
        ann = self.ANN['picture']                                     # the 3D page's own Fit: test_viewer, test_notes
        self.open()
        self.click_pic('P01', 0, 'render')
        for marked in (False, True):
            if marked:
                self.mark()
            self.tab.evaluate(ann + '.zoomAt(100, 100, 3)')
            self.assertEqual(self.tab.evaluate(ann + '.zoom'), 3)
            self.tab.keyboard.press('ControlOrMeta+Shift+v')
            self.assertEqual(self.tab.evaluate(ann + '.zoom'), 1, 'marked: %s' % marked)
        self.assertEqual(self.tab.evaluate(ann + '.marks.length'), 1)

    def test_a_save_says_the_same(self):
        said = {}
        for name, ann in self.pages():
            sent = []
            self.tab.route('**/notes', lambda r: (sent.append(r.request.post_data_json), r.fulfill(json={'ok': True})))
            x, y = self.spot()
            self.tab.mouse.move(x - 30, y)
            self.tab.mouse.down()
            self.tab.mouse.move(x + 30, y, steps=4)
            self.tab.mouse.up()
            self.tab.dblclick('.abar .exit .primary')                 # a double click sends one note
            self.tab.wait_for_function('() => !document.querySelector("#toast").hidden')
            self.tab.wait_for_timeout(200)
            self.assertEqual(len(sent), 1, name)
            said[name] = {'words': self.tab.inner_text('#toast').split('\n')[0], 'notes': len(sent),
                          'mark': sorted(set(sent[0]['marks'][0]) - {'parts'})}     # only a model has parts under a mark
            self.tab.unroute('**/notes')
            self.tab.route('**/notes', lambda r: r.fulfill(status=500, json={'error': 'the disk is full'}))
            self.tab.click(self.BUTTON[name])
            self.tab.mouse.move(x - 30, y)
            self.tab.mouse.down()
            self.tab.mouse.move(x + 30, y, steps=4)
            self.tab.mouse.up()
            self.tab.click('.abar .exit .primary')
            self.tab.wait_for_function('() => !["", "Saving…"].includes(document.querySelector(".amsg").textContent)')
            said[name]['not saved'] = [self.tab.inner_text('.amsg'), self.tab.get_attribute('.amsg', 'class')]
            self.tab.unroute('**/notes')
        self.same(said)
        self.assertTrue(said['picture']['words'].startswith('Note saved'), said)
        self.assertEqual(said['picture']['not saved'], ['Not saved: the disk is full', 'amsg bad'])


class Kept(TwoD):
    """What the picture viewer keeps of a comment, and what it asks about before it drops it."""
    V = 'window.research.viewer'
    ANN = V + '.ann'

    def entry(self):
        """What the browser keeps for this project's page, or None."""
        return self.tab.evaluate("""() => { const k = Object.keys(localStorage).filter((k) => /^view:.*:research$/.test(k));
            return k.length ? JSON.parse(localStorage.getItem(k[0])) : null; }""")

    def discard(self, question):
        self.tab.keyboard.press('Escape')
        self.tab.wait_for_selector('#ask[open]')
        self.assertEqual(self.tab.inner_text('#ask p'), question)
        self.tab.click('#ask .plain')
        self.tab.wait_for_selector('#v2d.viewing:not([hidden])')

    def test_the_zoom_stays_when_a_comment_ends(self):
        self.open()
        self.click_pic('P01', 0, 'render')
        self.mark()
        self.tab.evaluate(self.ANN + '.zoomAt(200, 200, 3)')
        place = '(() => { const a = %s; return [a.zoom, Math.round(a.ox), Math.round(a.oy)]; })()' % self.ANN
        was = self.tab.evaluate(place)
        self.assertEqual(was[0], 3)
        self.tab.keyboard.press('ControlOrMeta+z')                    # the last mark goes
        self.assertEqual((self.tab.evaluate(self.ANN + '.locked'), self.tab.evaluate(place)), (False, was))
        self.tab.wait_for_timeout(450)                               # a press there sooner is a double-click
        self.mark()
        self.discard('Discard your marks?')
        self.assertEqual(self.tab.evaluate(place), was)
        self.tab.click('#v2d .vtools .tb')
        self.mark()
        self.save(1)
        self.assertEqual(self.tab.evaluate(place), was)
        self.no_errors()

    def test_another_picture_takes_no_undo_and_no_crop_with_it(self):
        self.open()
        self.click_pic('P01', 0, 'render')
        self.mark()
        self.tab.keyboard.press('ControlOrMeta+a')
        self.tab.evaluate('(() => { const a = %s; a.select(0); })()' % self.ANN)
        self.tab.keyboard.press('Delete')
        self.assertEqual(self.tab.evaluate(self.ANN + '.marks.length'), 0)
        self.assertGreater(self.tab.evaluate(self.ANN + '.history.length'), 0)
        self.tab.keyboard.press('ArrowRight')
        self.painted()
        self.assertEqual(self.where(), 'P01 fuselage · render 2 of 2')
        self.tab.keyboard.press('ControlOrMeta+z')
        self.assertEqual(self.tab.evaluate(self.ANN + '.marks.length'), 0)

    def test_nothing_is_drawn_or_saved_before_the_picture_came(self):
        # The page shows its pictures as usual; the viewer's own copy of one render comes late.
        self.tab.add_init_script("""{ const decode = HTMLImageElement.prototype.decode;
            HTMLImageElement.prototype.decode = function () {
              return this.src.includes('P01-side') && !this.isConnected ? new Promise((ok, no) => { window.come = () => decode.call(this).then(ok, no); window.fail = no; }) : decode.call(this); }; }""")
        self.open()
        self.click_pic('P01', 0, 'render')
        save = '#v2d .exit .primary'
        self.assertTrue(self.tab.is_enabled(save))
        box = self.tab.locator('#v2d .paper').bounding_box()
        x, y = box['x'] + box['width'] / 2, box['y'] + box['height'] / 2

        def stroke():
            self.tab.mouse.move(x - 30, y)
            self.tab.mouse.down()
            self.tab.mouse.move(x + 30, y, steps=4)
            self.tab.mouse.up()
        self.tab.keyboard.press('ArrowRight')
        self.tab.wait_for_function('() => !!window.come')
        self.assertEqual((self.tab.is_enabled(save), self.tab.get_attribute(save, 'title')), (False, 'The picture is still loading'))
        stroke()
        self.assertEqual(self.tab.evaluate(self.ANN + '.marks.length'), 0)
        self.assertEqual(self.tab.inner_text('#v2d .amsg'), 'The picture is still loading')
        self.tab.evaluate('window.come()')
        self.tab.wait_for_function('(s) => !document.querySelector(s).disabled', arg=save)
        stroke()
        self.assertEqual(self.tab.evaluate(self.ANN + '.marks.length'), 1)
        self.assertEqual(self.save(1)[0]['research']['file'], 'renders/P01-side.png')

    def test_a_picture_that_does_not_open_takes_no_marks(self):
        self.tab.add_init_script("""{ const decode = HTMLImageElement.prototype.decode;
            HTMLImageElement.prototype.decode = function () {
              return this.src.includes('P01-side') && !this.isConnected ? Promise.reject(new Error('no')) : decode.call(this); }; }""")
        self.open()
        self.click_pic('P01', 0, 'render')
        self.tab.keyboard.press('ArrowRight')
        save = '#v2d .exit .primary'
        self.tab.wait_for_function('(s) => document.querySelector(s).disabled && document.querySelector(s).title !== "The picture is still loading"', arg=save)
        self.assertTrue(self.tab.inner_text('#v2d .amsg'))
        self.tab.mouse.move(700, 400)
        self.tab.mouse.down()
        self.tab.mouse.move(800, 420, steps=4)
        self.tab.mouse.up()
        self.assertEqual(self.tab.evaluate(self.ANN + '.marks.length'), 0)

    def test_words_alone_are_asked_about(self):
        self.open()
        self.click_pic('P01', 0, 'render')
        self.tab.fill('#v2d .side textarea', 'the nose is longer')
        self.tab.click('#v2d .side h4')                               # out of the box
        self.tab.keyboard.press('Escape')
        self.tab.wait_for_selector('#ask[open]')
        self.tab.click('#ask .primary')                               # Keep
        self.assertEqual(self.tab.input_value('#v2d .side textarea'), 'the nose is longer')
        self.assertTrue(self.tab.evaluate(self.ANN + '.isOpen'))
        self.discard('Discard your note?')
        self.assertEqual(self.tab.input_value('#v2d .side textarea'), '')

    def test_a_reload_brings_the_words_and_the_comment_back(self):
        self.open()
        self.tab.wait_for_timeout(300)
        self.assertIsNone(self.entry())
        self.tab.fill('.compose[data-part="P02"] textarea', 'the canopy is lower')
        self.click_pic('P01', 1, 'render')
        self.tab.fill('#v2d .side textarea', 'the nose is longer')
        self.mark()
        marks = self.tab.evaluate(self.ANN + '.marks')
        self.tab.reload()
        self.tab.wait_for_function('() => window.research?.viewer?.ann.locked')
        self.assertEqual(self.where(), 'P01 fuselage · render 2 of 2')
        self.assertEqual(self.tab.input_value('#v2d .side textarea'), 'the nose is longer')
        self.assertEqual(self.tab.input_value('.compose[data-part="P02"] textarea'), 'the canopy is lower')
        now = self.tab.evaluate(self.ANN + '.marks')
        self.assertEqual([(m['type'], m['color'], len(m['points'])) for m in now],
                         [(m['type'], m['color'], len(m['points'])) for m in marks])
        note = self.save(1)[0]
        self.assertEqual((note['text'], note['research']), ('the nose is longer',
                                                            {'part': 'P01', 'on': 'render', 'file': 'renders/P01-side.png'}))
        self.tab.wait_for_timeout(700)
        self.assertEqual((self.entry()['viewer'], self.entry()['boxes']), (None, {'P02': 'the canopy is lower'}))
        self.tab.keyboard.press('Escape')
        self.tab.click('.compose[data-part="P02"] .primary')
        self.saved(2)
        self.tab.wait_for_timeout(700)
        self.assertIsNone(self.entry())                               # nothing left to lose: nothing kept
        self.tab.reload()
        self.tab.wait_for_selector('.compose')
        self.tab.wait_for_timeout(500)
        self.assertTrue(self.tab.is_hidden('#v2d'))
        self.no_errors()

    def test_a_kept_comment_whose_picture_is_gone_is_said_and_keeps_its_words(self):
        self.open()
        self.tab.wait_for_timeout(300)
        self.click_pic('P01', 1, 'render')
        self.tab.fill('#v2d .side textarea', 'the nose is longer')
        self.mark()
        self.tab.wait_for_timeout(700)
        os.remove(os.path.join(self.folder, 'renders', 'P01-side.png'))
        self.tab.reload()
        self.tab.wait_for_function('() => window.research && !document.querySelector("#toast").hidden')
        self.assertEqual(self.tab.inner_text('#toast'), 'Your unsaved comment is gone, because its picture is. Its words are in the note box.')
        self.assertTrue(self.tab.is_hidden('#v2d'))
        self.assertEqual(self.tab.input_value('.compose[data-part="P01"] textarea'), 'the nose is longer')
        self.no_errors()

    def test_a_reload_right_after_save_brings_no_sent_comment_back(self):
        # The clipboard's answer may take seconds: the comment is over once the note is saved.
        self.tab.add_init_script("navigator.clipboard.write = () => new Promise(() => {});")
        self.open()
        self.tab.wait_for_timeout(300)
        self.click_pic('P01', 0, 'render')
        self.mark()
        self.tab.wait_for_timeout(700)
        self.assertTrue(self.entry()['viewer'])
        self.tab.click('#v2d .exit .primary')
        self.tab.wait_for_selector('#v2d.viewing')
        self.assertEqual(len(self.notes()), 1)
        self.assertTrue(self.tab.is_hidden('#toast'), 'still copying')
        self.tab.reload()
        self.tab.wait_for_selector('.compose')
        self.tab.wait_for_timeout(700)
        self.assertTrue(self.tab.is_hidden('#v2d'))
        self.assertIsNone(self.entry())

    def test_the_same_picture_drawn_again_keeps_the_crop(self):
        self.open()
        self.tab.wait_for_timeout(300)
        self.click_pic('P01', 0, 'render')
        self.tab.evaluate("(() => { const a = %s; a.crop = { x: 10, y: 10, w: 40, h: 30 }; a.draw(); })()" % self.ANN)
        file = self.tab.evaluate(self.V + '.items(%s.part)[%s.at].file' % (self.V, self.V))
        src = self.tab.evaluate(self.V + '.items(%s.part)[%s.at].src' % (self.V, self.V))
        size = self.tab.evaluate('[%s.W, %s.H]' % (self.ANN, self.ANN))
        png(os.path.join(self.folder, file), *size, (200, 60, 40))
        self.tab.wait_for_function('(was) => { const v = %s; return v.items(v.part)[v.at].src !== was; }' % self.V, arg=src, timeout=5000)
        self.tab.wait_for_timeout(300)
        self.assertEqual(self.tab.evaluate(self.ANN + '.crop'), {'x': 10, 'y': 10, 'w': 40, 'h': 30})

    def test_a_note_on_its_way_holds_its_button_until_the_page_shows_it(self):
        self.open()
        self.tab.wait_for_timeout(300)
        held = []
        self.tab.route('**/research.json', lambda r: held.append(r))
        button = '.compose[data-part="P02"] .primary'
        self.tab.fill('.compose[data-part="P02"] textarea', 'the tail is taller')
        self.tab.click(button)
        self.tab.wait_for_function('() => !document.querySelector(\'.compose[data-part="P02"] textarea\').value')
        self.assertTrue(self.tab.is_disabled(button))
        self.assertTrue(self.tab.is_enabled('.compose[data-part="P01"] .primary'))
        self.tab.unroute('**/research.json')
        self.saved(1)                                                 # unroute lets the held ones go on
        self.assertTrue(self.tab.is_enabled(button))

    def test_what_came_while_marked_shows_after_discard(self):
        self.open()
        self.tab.wait_for_timeout(300)
        self.click_pic('P01', 0, 'render')
        self.mark()
        renders = self.V + '.part.renders.length'
        self.assertEqual(self.tab.evaluate(renders), 2)
        png(os.path.join(self.folder, 'renders', 'P01-back.png'), 120, 80, (20, 120, 40))
        self.tab.wait_for_function('() => window.research.data.parts[0].renders.length === 3', timeout=5000)
        self.assertEqual(self.tab.evaluate(renders), 2, 'the marks hold the picture')
        self.discard('Discard your marks?')
        self.assertEqual(self.tab.evaluate(renders), 3)
        self.assertEqual(self.tab.locator('#v2d .film img[title^="renders/P01"]').count(), 3)

    def test_a_press_on_what_waits_says_why(self):
        self.open()
        self.click_pic('P01', 0)
        self.mark()
        for what in ('.navbtn.next', '.papers button >> nth=3', '.film img >> nth=2'):
            with self.subTest(what):
                self.tab.evaluate('(() => { const a = %s; a.unglow(); a.bubble.textContent = ""; })()' % self.ANN)
                r = self.tab.locator('#v2d ' + what).bounding_box()
                self.tab.mouse.click(r['x'] + r['width'] / 2, r['y'] + r['height'] / 2)
                self.assertTrue(self.tab.evaluate(self.ANN + '.exit.classList.contains("glow")'))
                self.assertTrue(self.tab.evaluate(self.ANN + '.bubble.textContent'))
        self.assertEqual(self.where(), 'P01 fuselage · photo 1 of 10')

    def test_two_quick_clicks_make_one_viewer(self):
        self.open()
        self.tab.evaluate("() => { const p = document.querySelectorAll('#P01 .pic.render'); p[0].click(); p[1].click(); }")
        self.tab.wait_for_selector('#v2d:not([hidden])')
        self.painted()
        self.assertEqual(self.tab.locator('.v2d, #v2d').count(), 1)

    def test_a_viewer_that_can_not_be_loaded_is_said_and_tried_again(self):
        self.context.route('**/photo2d.js*', lambda r: r.abort())
        self.open()
        self.tab.locator('#P01 .pic.render').first.click(position={'x': 20, 'y': 20})
        self.tab.wait_for_function('() => !document.querySelector("#toast").hidden')
        self.assertEqual(self.tab.inner_text('#toast'), "The picture didn't open: the viewer's server doesn't answer")

    def test_a_percent_sign_in_a_pictures_address(self):
        self.open()
        self.tab.evaluate("""() => { const l = document.querySelector('#docs') ?? document.body, i = document.createElement('img');
            i.id = 'odd'; i.src = '/research/renders/P01-top.png?50%'; i.setAttribute('src', '/research/renders/100%.png'); i.style.width = '80px'; i.style.height = '60px';
            const b = document.createElement('label'); b.className = 'pic'; b.htmlFor = 'see-odd'; b.append(i); l.prepend(b); }""")
        self.tab.click('#odd')
        self.tab.wait_for_selector('#v2d:not([hidden])')
        self.assertEqual(self.where(), '100%.png')
        self.assertEqual([x for x in self.said if x.startswith('pageerror')], [])

    def test_a_note_on_its_way_is_sent_once_and_words_typed_meanwhile_stay(self):
        held = []
        self.tab.route('**/notes', lambda r: held.append(r) if r.request.method == 'POST' else r.continue_())
        self.open()
        box, send = '.compose[data-part="P02"] textarea', '.compose[data-part="P02"] .primary'
        self.tab.fill(box, 'the canopy is lower')
        self.tab.evaluate('(s) => { const b = document.querySelector(s); b.click(); b.click(); }', send)
        self.tab.wait_for_timeout(200)
        self.assertEqual((len(held), self.tab.is_disabled(send)), (1, True))
        self.assertFalse(self.tab.is_disabled('.compose[data-part="P01"] .primary'))     # another part's note may go
        self.tab.fill(box, 'the canopy is lower, and longer')
        held[0].continue_()
        self.assertEqual([n['text'] for n in self.saved(1)], ['the canopy is lower'])
        self.assertEqual(self.tab.input_value(box), 'the canopy is lower, and longer')
        self.tab.wait_for_function('(s) => !document.querySelector(s).disabled', arg=send)

    def test_no_answer_keeps_the_words_and_says_why(self):
        self.tab.route('**/notes', lambda r: r.abort() if r.request.method == 'POST' else r.continue_())
        self.open()
        box, send = '.compose[data-part="P02"] textarea', '.compose[data-part="P02"] .primary'
        self.tab.fill(box, 'the canopy is lower')
        self.tab.click(send)
        self.tab.wait_for_function('() => !document.querySelector("#toast").hidden')
        self.assertEqual(self.tab.inner_text('#toast'), "Not saved: the viewer's server doesn't answer")
        self.assertEqual((self.tab.input_value(box), self.tab.is_disabled(send)), ('the canopy is lower', False))


class Paper(TwoD):
    """Step 4.3: paper (D10), and the Sketches block of a project with no research (D19)."""

    def sketch(self, part):
        self.tab.click('#%s [data-sketch]' % part)
        self.tab.wait_for_selector('#v2d:not([hidden])')
        self.painted()

    def paper(self, label):
        self.tab.click('#v2d .papers button:text-is("%s")' % label)
        self.painted()

    def hints(self):
        return self.tab.evaluate('[...document.querySelectorAll("#v2d .side .hint")].map(h => h.textContent)')

    def test_blank_and_grid(self):
        self.open()
        self.sketch('P01')
        self.assertEqual(self.where(), 'Sketch · P01 fuselage · on blank paper')
        self.assertEqual(self.canvas(), [1600, 1000])
        self.assertEqual(self.tab.inner_text('#v2d .side h4'), 'Sketch for P01')
        self.assertEqual(self.hints(), [HINT['blank'], SAVE_HINT % ('sketch', 'P01')])
        self.assertEqual(self.tab.evaluate('document.querySelectorAll("#v2d .film img.on").length'), 0)
        self.assertTrue(self.tab.locator('#v2d .navbtn.next').is_hidden())
        self.tab.fill('#v2d .side textarea', 'a fairing here')
        self.mark()
        note = self.save(1)[0]
        self.assertEqual((note['text'], note['research']), ('a fairing here', {'part': 'P01', 'on': 'paper', 'paper': 'blank'}))
        self.assertEqual(png_size(os.path.join(self.tmp, 'notes', note['picture'])), (1600, 1000))
        self.sketch('P01')
        self.paper('Grid')
        self.assertEqual(self.where(), 'Sketch · P01 fuselage · on grid paper')
        self.assertEqual(self.hints(), [HINT['grid'], SAVE_HINT % ('sketch', 'P01')])
        # Grid lines, not millimetres: a pixel on a line is the grid's grey, one beside it white.
        self.assertEqual(self.tab.evaluate('Array.from(document.querySelector("#v2d .paper canvas").getContext("2d").getImageData(40, 30, 2, 1).data)'),
                         [0xe7, 0xed, 0xf3, 255, 255, 255, 255, 255])
        self.mark()
        note = self.save(2)[1]
        self.assertEqual(note['research'], {'part': 'P01', 'on': 'paper', 'paper': 'grid'})
        # Both show in P01's Sketches strip after a reload, and nowhere else.
        self.tab.reload()
        self.tab.wait_for_selector('.compose')
        self.assertEqual(self.tab.locator('#P01 .pic.sketchpic').count(), 2)
        self.assertEqual(self.tab.locator('.pic.sketchpic').count(), 2)

    def test_over_a_render_and_over_a_photo(self):
        self.open()
        photos = self.tab.evaluate('window.research.data.parts[0].photos.map(p => p.file)')
        self.sketch('P01')
        self.paper('Over a render')
        self.assertEqual(self.where(), 'Sketch · P01 fuselage · over the render top, faded')    # the newest
        self.assertEqual(self.canvas(), [120, 80])
        self.assertEqual(self.hints(), [HINT['render'], SAVE_HINT % ('sketch', 'P01')])
        self.assertEqual(self.tab.get_attribute('#v2d .film img.on', 'title'), 'renders/P01-top.png')
        # The filmstrip picks the picture under the pen.
        self.tab.click('#v2d .film img[title="renders/P01-side.png"]')
        self.painted()
        self.assertEqual(self.where(), 'Sketch · P01 fuselage · over the render side, faded')
        # Faded: the render shows at 35%, in grey, on white.
        r, g, b, a = self.tab.evaluate('Array.from(document.querySelector("#v2d .paper canvas").getContext("2d").getImageData(60, 40, 1, 1).data)')
        self.assertEqual((r, a), (g, 255))
        self.assertGreater(r, 200)
        self.mark()
        note = self.save(1)[0]
        self.assertEqual(note['research'], {'part': 'P01', 'on': 'paper', 'paper': 'render', 'file': 'renders/P01-side.png'})
        self.assertTrue(all(m['on'] == {'file': 'renders/P01-side.png', 'px': m['on']['px']} for m in note['marks']))
        self.sketch('P01')
        self.paper('Over a photo')
        self.assertEqual(self.hints(), [HINT['photo'], SAVE_HINT % ('sketch', 'P01')])
        self.assertEqual(self.tab.get_attribute('#v2d .film img.on', 'title'), photos[0])
        self.tab.click('#v2d .film img[title="%s"]' % photos[2])
        self.painted()
        self.assertEqual(self.where(), 'Sketch · P01 fuselage · over the photo %s, faded' % os.path.basename(photos[2])[:-4])
        # A render picked in the filmstrip puts the render under the pen.
        self.tab.click('#v2d .film img[title="renders/P01-top.png"]')
        self.painted()
        self.assertEqual(self.tab.inner_text('#v2d .papers .on'), 'Over a render')
        self.tab.click('#v2d .film img[title="%s"]' % photos[2])
        self.painted()
        self.tab.fill('#v2d .side textarea', 'the hatch is here')
        self.mark()
        note = self.save(2)[1]
        self.assertEqual((note['text'], note['research']), ('the hatch is here', {'part': 'P01', 'on': 'paper', 'paper': 'photo', 'file': photos[2]}))
        self.tab.reload()
        self.tab.wait_for_selector('.compose')
        self.assertEqual(self.tab.locator('#P01 .pic.sketchpic').count(), 2)


# Step 4.4: two parts, each with its own STL, and three photos: the side and the nose of the fuselage,
# drawn and checked, and the tail, not drawn yet.
LIVE_SOURCES = test_research.SOURCES.split('- id: S02')[0].replace(
    'files: [references/S01-01-top.png]',
    'files: [references/S01-01-side.png, references/S01-02-nose.png, references/S01-03-tail.png]')
LIVE_SPEC = """# Spec: Test plane

object: test_plane

## Parts

- id: P01
  name: fuselage
  confirmed: 2026-12-17
  model: [Body]
  refs: [references/S01-01-side.png, references/S01-02-nose.png]

- id: P02
  name: tail
  model: [Tail]
  refs: [references/S01-03-tail.png]
"""
LIVE_STL = {'S01-01-side.png': 'body.stl', 'S01-02-nose.png': 'body.stl', 'S01-03-tail.png': 'tail.stl'}
T1 = '2026-12-17T10:00:00'
BEFORE = 1797500000          # 2026-12-17, before the fuselage was confirmed
STALE_CHIPS = """() => [...document.querySelectorAll('.tag.stale')].map(t => {
    const r = t.getBoundingClientRect(), p = t.closest('.pic').getBoundingClientRect();
    return t.scrollWidth <= t.clientWidth && t.scrollHeight <= t.clientHeight
        && r.left >= p.left && r.right <= p.right && r.top >= p.top && r.bottom <= p.bottom; })"""


HEADING_CLEAR = """() => {
    const bars = ['top', 'toc'].map(id => document.getElementById(id)).filter(b =>
        getComputedStyle(b).position === 'sticky' && b.getBoundingClientRect().width > innerWidth / 2);
    const cover = Math.max(0, ...bars.map(b => parseFloat(getComputedStyle(b).top) + b.getBoundingClientRect().height));
    return [...document.querySelectorAll('.block[id]')].filter(b => b.querySelector('h2')).map(b => {
        const at = parseFloat(getComputedStyle(b).scrollMarginTop)
            + b.querySelector('h2').getBoundingClientRect().top - b.getBoundingClientRect().top;
        return at >= cover ? null : `${b.id}: heading at ${Math.round(at)} px, bars to ${Math.round(cover)} px`;
    }).filter(Boolean); }"""


class Live(Served):
    """Step 4.4: the page looks at /research.json and shows what the agent writes, without a reload."""

    def make(self):
        for n in ('body.stl', 'tail.stl'):
            path = os.path.join(self.tmp, n)
            with open(path, 'w') as f:
                f.write('solid x\nendsolid x\n')
            os.utime(path, (BEFORE, BEFORE))
        self.cams = {f: {'by_eye': {'az': 30, 'el': 10, 'roll': 0}} for f in LIVE_STL}
        for f in ('S01-01-side.png', 'S01-02-nose.png'):
            self.cams[f]['check'] = {'render': T1, 'time': '2026-12-17T10:05', 'result': 'passed', 'differences': []}
        view = {'parts': [{'name': 'Body', 'stl': 'body.stl'}, {'name': 'Tail', 'stl': 'tail.stl'}]}
        self.research = test_research.make_folder(self.tmp, LIVE_SOURCES, LIVE_SPEC, list(LIVE_STL), self.cams, view)
        for f in ('S01-01-side.png', 'S01-02-nose.png'):
            self.draw(f, T1, 120)
        return self.research

    def draw(self, photo, time, width):
        """The match as trace.py match writes it: the picture (width px wide), then its .json."""
        stem = os.path.join(self.research, 'renders', 'match', photo[:-4])
        os.makedirs(os.path.dirname(stem), exist_ok=True)
        png(stem + '.png', width, 80, (200, 120, 40))
        png(stem + '.checked.png', width, 80, (200, 120, 40))
        cam = self.cams[photo]
        stl = os.path.join(self.tmp, LIVE_STL[photo])
        test_research.write_json(stem + '.json', {
            'camera': {k: cam[k] for k in research_page.CAMERA_KEYS if k in cam}, 'pose': {}, 'time': time,
            'seconds': 1, 'stls': {LIVE_STL[photo]: research_page.stl_stamp(stl)}})

    def save_cams(self):
        test_research.write_json(os.path.join(self.research, 'cameras.json'), self.cams)

    def lines(self, part):
        """Each pair's check line in part's block."""
        return self.tab.evaluate('p => [...document.querySelectorAll(`#${p} .pp .lines .check`)].map(d => d.textContent)', part)

    def within_a_poll(self, js):
        """Waits for js to hold, no longer than a look at /research.json and a fetch of the page."""
        self.tab.wait_for_function(js, timeout=3000)

    def opened(self):
        self.open()
        self.tab.evaluate('window.notReloaded = true')
        self.tab.wait_for_timeout(300)          # the first look, which only notes what the page shows

    def test_a_server_older_than_its_code_shows_a_banner(self):
        self.open()
        start = self.srv.code
        self.srv.code = {**start, next(f for f in start if f.endswith('serve.py')): (0, 0, '')}     # as if it changed since
        self.tab.wait_for_function('() => !document.getElementById("banner").hidden')
        self.assertIn('restart it, then reload this page', self.tab.inner_text('#banner'))
        top, banner = (self.tab.locator(s).bounding_box() for s in ('#top', '#banner'))
        self.assertGreaterEqual(banner['y'], top['y'] + top['height'], 'the top bar stays in sight')
        self.srv.code = start
        self.tab.wait_for_function('() => document.getElementById("banner").hidden')

    def test_a_new_match_and_check_show_within_one_poll(self):
        self.opened()
        self.assertEqual(self.lines('P02'), ['Not checked on this model yet.'])
        self.assertEqual(self.tab.inner_text('#P02 .pair > .pic.none'), 'Not drawn yet')
        # The person is writing a note meanwhile.
        box = '.compose[data-part="P02"] textarea'
        self.tab.fill(box, 'the tail is taller')
        self.tab.evaluate('s => document.querySelector(s).setSelectionRange(4, 8)', box)
        # The agent draws the tail's match: a new picture beside the photo, no check yet.
        self.draw('S01-03-tail.png', '2026-12-18T09:00:00', 90)
        self.within_a_poll('() => document.querySelector("#P02 .pair > .pic.model img")')
        self.assertEqual(self.lines('P02'), ['Not checked on this model yet.'])
        self.tab.wait_for_function('() => document.querySelector("#P02 .pair > .pic.model img").naturalWidth === 90')
        # Then its verdict: the check passed.
        self.cams['S01-03-tail.png']['check'] = {'render': '2026-12-18T09:00:00', 'time': '2026-12-18T09:02',
                                                 'result': 'passed', 'differences': []}
        self.save_cams()
        self.within_a_poll('() => document.querySelector("#P02 .pp .lines .check").textContent.startsWith("Passed")')
        self.assertEqual(self.lines('P02'), ['Passed 2026-12-18 09:02.'])
        self.assertIn('Done: every photo passed on this model.', self.tab.inner_text('#P02 .bhead'))
        # The page was not loaded again, and what the person had in hand stayed.
        self.assertTrue(self.tab.evaluate('window.notReloaded'))
        self.assertEqual(self.tab.evaluate("""() => { const t = document.activeElement;
            return [t.closest('.compose').dataset.part, t.value, t.selectionStart, t.selectionEnd]; }"""),
            ['P02', 'the tail is taller', 4, 8])
        # A redrawn match shows its new picture, not the one the page had.
        self.draw('S01-01-side.png', '2026-12-18T09:10:00', 60)
        self.cams['S01-01-side.png']['check']['carried'] = '2026-12-18T09:10:00'
        self.save_cams()
        self.within_a_poll('() => document.querySelector("#P01 .pair > .pic.model img").naturalWidth === 60')
        self.assertEqual(self.lines('P01')[0],
                         "Passed 2026-12-17 10:05, carried over 09:10: the change doesn't show in this photo.")
        self.no_errors()

    def test_a_stale_match_says_the_model_changed_since_this_render(self):
        self.opened()
        self.assertEqual(self.tab.locator('.tag.stale').count(), 0)
        with open(os.path.join(self.tmp, 'body.stl'), 'a') as f:
            f.write('\n')
        self.within_a_poll('() => document.querySelectorAll("#P01 .tag.stale").length === 2')
        self.assertEqual(self.tab.evaluate('[...document.querySelectorAll(".tag.stale")].map(t => t.textContent)'),
                         ['model changed since this render'] * 2)
        self.assertEqual(self.lines('P01'), ['The model changed since this check.'] * 2)
        self.assertIn('model changed since', self.tab.inner_text('#P01 .bhead'))
        # The chip is whole at each width: none of its words cut off, and inside its picture.
        for width in (1600, 900, 600, 400):
            self.tab.set_viewport_size({'width': width, 'height': 1000})
            self.assertEqual(self.tab.evaluate(STALE_CHIPS), [True, True], width)
        self.assertTrue(self.tab.evaluate('window.notReloaded'))
        self.no_errors()

    def test_a_part_opened_from_the_list_shows_its_heading_below_the_bars(self):
        """A jump to a part puts its block scroll-margin-top below the window's top: its heading must land
        below the bars that stay at the top at that width (the header, and the parts list as a strip)."""
        self.opened()
        for width in (1600, 901, 900, 700, 521, 520, 400):
            self.tab.set_viewport_size({'width': width, 'height': 1000})
            self.assertEqual(self.tab.evaluate(HEADING_CLEAR), [], width)
        self.no_errors()

    def test_the_box_typed_in_is_the_same_one_after_an_update(self):
        self.opened()
        box = '.compose[data-part="P02"] textarea'
        self.tab.click(box)
        self.tab.keyboard.type('the tail is taller')
        self.tab.evaluate('s => { window.box = document.querySelector(s); }', box)
        self.draw('S01-03-tail.png', '2026-12-18T09:00:00', 90)
        self.within_a_poll('() => document.querySelector("#P02 .pair > .pic.model img")')
        self.assertTrue(self.tab.evaluate('window.box.isConnected && document.activeElement === window.box'))
        self.tab.keyboard.type(' by 2')
        self.assertEqual(self.tab.input_value(box), 'the tail is taller by 2')

    def test_a_word_half_made_with_an_input_method_holds_the_update(self):
        self.opened()
        box = '.compose[data-part="P02"] textarea'
        self.tab.click(box)
        fire = '(kind) => document.activeElement.dispatchEvent(new CompositionEvent(kind, { bubbles: true }))'
        self.tab.evaluate(fire, 'compositionstart')
        self.draw('S01-03-tail.png', '2026-12-18T09:00:00', 90)
        self.tab.wait_for_timeout(3000)
        self.assertEqual(self.tab.locator('#P02 .pair > .pic.model img').count(), 0)
        self.tab.evaluate(fire, 'compositionend')
        self.within_a_poll('() => document.querySelector("#P02 .pair > .pic.model img")')

    def test_a_request_that_never_ends_does_not_stop_the_looks(self):
        self.tab.add_init_script("""{ const timeout = AbortSignal.timeout.bind(AbortSignal); window.waits = [];
            AbortSignal.timeout = (ms) => { window.waits.push(ms); return timeout(200); }; }""")
        self.opened()
        hung = []
        self.tab.route('**/research.json', lambda r: hung.append(r) if len(hung) < 1 else r.continue_())
        for _ in range(60):
            if hung:
                break
            self.tab.wait_for_timeout(50)
        self.assertEqual(len(hung), 1)
        self.draw('S01-03-tail.png', '2026-12-18T09:00:00', 90)
        self.tab.wait_for_function('() => document.querySelector("#P02 .pair > .pic.model img")', timeout=5000)
        self.assertEqual(self.tab.evaluate('[...new Set(waits)]'), [30000])

    def test_print_shows_the_latest(self):
        self.opened()
        self.cams['S01-02-nose.png']['check'] = {'render': T1, 'time': '2026-12-18T09:20', 'result': 'differences',
                                                 'differences': [{'n': 1, 'what': 'the nose is too long', 'found': T1}]}
        self.save_cams()
        self.within_a_poll('() => document.querySelectorAll("#P01 .lines .check")[1].textContent.includes("too long")')
        self.tab.evaluate("Promise.all([...document.images].map(i => (i.loading = 'eager', i.decode().catch(() => 0))))")
        out = os.path.join(self.tmp, 'live.pdf')
        self.tab.pdf(path=out, format='A4')
        text = flat(' '.join(p.extract_text() for p in PdfReader(out).pages))
        self.assertIn('1 difference found, not fixed yet: the nose is too long.', text)
        self.assertEqual(text.count('Passed 2026-12-17 10:05.'), 1)       # the side's; the nose's is gone
        self.assertTrue(self.tab.evaluate('window.notReloaded'))


class Design(TwoD):
    """A part made from scratch: the design page, its pictures in the 2D viewer, Comment, and the notes."""

    def make(self):
        d = os.path.join(self.tmp, 'design')
        for sub_ in ('from-you', 'sketches'):
            os.makedirs(os.path.join(d, sub_))
        png(os.path.join(d, 'from-you', 'napkin.png'), 120, 80)
        png(os.path.join(d, 'sketches', '01-side.png'), 120, 80, (200, 120, 40))
        with open(os.path.join(d, 'sketches', '01-side.txt'), 'w', encoding='utf-8') as f:
            f.write('Side view: the hook bends 90 degrees.')
        with open(os.path.join(d, 'brief.md'), 'w', encoding='utf-8') as f:
            f.write('a hook for my helmet')
        return None

    def state(self):
        return self.tab.evaluate("""() => { const v = document.querySelector('#v2d'), shown = (s) => !!v.querySelector(s)?.offsetParent;
            return [v.hidden, v.classList.contains('viewing'), v.querySelector('.vtools .tb').getAttribute('aria-pressed'),
                    shown('.vclose'), shown('.exit'), shown('.abar .tool'), shown('.side textarea')]; }""")

    def test_a_refused_save_on_the_design_page_keeps_the_marks(self):
        self.open('/')
        self.tab.route('**/notes', lambda r: r.fulfill(status=403, json={'error': 'refused for the test'})
                       if r.request.method == 'POST' else r.continue_())
        self.tab.click('#from-you .pic[data-i="0"]', position={'x': 20, 'y': 20})
        self.painted()
        self.tab.click('#v2d .vtools .tb')
        self.mark()
        self.tab.click('#v2d .exit .primary')
        self.tab.wait_for_selector('#v2d .amsg.bad')
        self.assertEqual(self.tab.inner_text('#v2d .amsg.bad'), 'Not saved: refused for the test')
        self.assertTrue(self.tab.evaluate('window.research.viewer.ann.locked'))
        self.assertFalse(self.tab.is_disabled('#v2d .exit .primary'))
        self.assertEqual(self.notes(), [])

    def test_a_picture_opens_to_look_at_and_comment_draws_on_it(self):
        self.open('/')
        self.assertEqual(self.tab.url, self.url + '/design')
        self.assertEqual(self.tab.inner_text('#top .seg a.on'), 'Project')
        self.assertEqual(self.tab.locator('#go3d').count(), 0)          # no model yet: no way into 3D
        self.tab.click('#from-you .pic[data-i="0"]', position={'x': 20, 'y': 20})
        self.painted()
        # To look at: Close, the Comment card, no pens, no note box.
        self.assertEqual(self.state(), [False, True, 'false', True, False, False, False])
        self.assertEqual(self.where(), 'From you · 1 of 1')
        self.tab.keyboard.press('Escape')
        self.assertEqual(self.state()[0], True)
        # A click beside the picture closes it too; a drag on the picture only moves it.
        self.tab.click('#from-you .pic[data-i="0"]', position={'x': 20, 'y': 20})
        self.painted()
        box = self.tab.locator('#v2d .paper').bounding_box()
        self.tab.mouse.move(box['x'] + 40, box['y'] + 40)
        self.tab.mouse.down()
        self.tab.mouse.move(box['x'] + 90, box['y'] + 70, steps=4)
        self.tab.mouse.up()
        self.assertEqual(self.state()[:2], [False, True])
        stage = self.tab.locator('#v2d .vstage').bounding_box()
        self.tab.mouse.click(stage['x'] + stage['width'] / 2, stage['y'] + 15)
        self.assertEqual(self.state()[0], True)
        # Comment: the pens, Discard and Save, the note box; Comment again leaves them, the picture stays.
        self.tab.click('#from-you .pic[data-i="0"]', position={'x': 20, 'y': 20})
        self.painted()
        self.tab.click('#v2d .vtools .tb')
        self.assertEqual(self.state(), [False, False, 'true', False, True, True, True])
        self.tab.click('#v2d .vtools .tb')
        self.assertEqual(self.state()[:3], [False, True, 'false'])
        self.tab.click('#v2d .vtools .tb')
        self.mark()
        self.tab.keyboard.press('Escape')                  # with marks, Esc asks first
        self.tab.wait_for_selector('#ask[open]')
        self.tab.click('#ask .primary')                    # Keep
        self.tab.fill('#v2d .side textarea', 'the hook is longer')
        self.save(1)
        note = self.notes()[0]
        self.assertEqual((note['text'], note['design']), ('the hook is longer', {'on': 'photo', 'file': 'from-you/napkin.png'}))
        self.assertEqual(self.state()[:3], [False, True, 'false'])      # saved: back to looking, as on the 3D page
        self.tab.click('#v2d .vclose')
        self.assertEqual(self.state()[0], True)
        # The pen on a picture opens it to draw on.
        self.pen('#sketches .pic[data-i]', 0)
        self.assertEqual(self.state()[:3], [False, False, 'true'])
        self.assertEqual(self.where(), "Your agent's sketches · 1 of 1")
        self.assertIn('Side view: the hook bends 90 degrees.', self.tab.inner_text('#v2d .side'))
        self.tab.click('#v2d .exit .plain')                # Discard, with no marks: back to looking
        self.assertEqual(self.state()[:2], [False, True])
        self.tab.keyboard.press('Escape')
        self.no_errors()

    def test_sketch_and_a_word_note(self):
        self.open('/design')
        self.tab.click('#from-you [data-sketch]')
        self.painted()
        self.assertEqual(self.state()[:3], [False, False, 'true'])
        self.assertEqual(self.where(), 'Sketch · on blank paper')
        self.assertEqual(self.tab.evaluate('[...document.querySelectorAll("#v2d .papers button")].map(b => [b.textContent, b.disabled])'),
                         [['Blank', False], ['Grid', False], ['Over a picture', False]])
        self.tab.fill('#v2d .side textarea', 'a shelf for the hall')
        self.mark()
        self.save(1)
        self.assertEqual(self.state()[0], True)            # paper has nothing to look at: it closes
        self.assertEqual(self.notes()[0]['design'], {'on': 'paper', 'paper': 'blank'})
        self.tab.wait_for_function('() => document.querySelectorAll("#from-you .pic.sketchpic").length === 1')
        self.tab.fill('#notes .compose textarea', 'oak, not pine')
        self.tab.click('#notes .compose .primary')
        note = self.saved(2)[1]
        self.assertEqual((note['text'], note['design']), ('oak, not pine', {}))
        self.tab.reload()
        self.tab.wait_for_selector('.compose')
        self.assertIn('oak, not pine', self.tab.inner_text('#notes'))
        # Your sketch opens in the 2D viewer too, to look at, and Comment draws on it.
        sketch = self.notes()[0]['picture'][:-4]
        self.tab.click('#from-you .pic.sketchpic')
        self.painted()
        self.assertEqual(self.state()[:2], [False, True])
        self.assertTrue(self.where().startswith('your sketch, '))
        self.assertEqual(self.tab.locator('.pick:checked').count(), 0)
        self.tab.click('#v2d .vtools .tb')
        self.mark()
        self.save(3)
        self.assertEqual(self.notes()[2]['design'], {'on': 'note', 'note': sketch})
        self.tab.keyboard.press('Escape')
        self.assertEqual(self.state()[0], True)
        self.no_errors()


class Sketches(Served):
    """D19: a project whose spec has parts and no photos."""

    def make(self):
        return None

    def test_parts_and_no_photos_a_sketch_on_base_is_on_base(self):
        spec = '# Spec: Box\n\nobject: box\n\n## Parts\n\n- id: P01\n  name: base\n  color: grey\n\n- id: P02\n  name: lid\n  color: grey\n'
        test_research.make_folder(self.tmp, test_research.SOURCES, spec, pictures=(), cameras={})
        self.open()
        self.tab.click('#P01 [data-sketch]')
        self.tab.wait_for_function('() => window.research.viewer && window.research.viewer.ann.W > 0')
        self.assertEqual(self.tab.inner_text('#v2d .where'), 'Sketch · P01 base · on blank paper')
        box = self.tab.locator('#v2d .paper').bounding_box()
        self.tab.mouse.move(box['x'] + 100, box['y'] + 100)
        self.tab.mouse.down()
        self.tab.mouse.move(box['x'] + 200, box['y'] + 150, steps=4)
        self.tab.mouse.up()
        self.tab.click('#v2d .exit .primary')
        note = self.saved(1)[0]
        self.assertEqual(note['research'], {'part': 'P01', 'on': 'paper', 'paper': 'blank'})
        self.tab.reload()
        self.tab.wait_for_selector('.compose')
        self.assertEqual(self.tab.locator('#P01 .pic.sketchpic').count(), 1)
        self.assertEqual(self.tab.locator('#P02 .pic.sketchpic').count(), 0)


if __name__ == '__main__':
    unittest.main()
