"""Tests for design_page.py, the page of a part made from scratch. Run from the kit folder:
python3 -m unittest discover tools
"""
import io, json, os, re, struct, sys, tempfile, unittest, zlib
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import design_page  # noqa: E402
sys.path.pop(0)


def tiny_png(path, colour=(200, 220, 240)):
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff)
    raw = b''.join(b'\x00' + bytes(colour) * 2 for _ in range(2))
    with open(path, 'wb') as f:
        f.write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 2, 2, 8, 2, 0, 0, 0))
                + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))


def every_picture_opens(page):
    """His rule, "EVERY SINGLE IMAGE MUST BE ENLARGABLE": each picture outside the large views sits in a
    label that opens it (as tools/test_research.py checks the research page)."""
    boxed = page.count('<div class="box"')
    shown = len(re.findall(r'<label class="[^"]*" for="see-pic\d+"[^>]*><img ', page))
    assert page.count('<img ') - boxed == shown, '%d pictures, %d of them open large' % (page.count('<img ') - boxed, shown)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)


class DesignPageTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = os.path.join(os.path.realpath(tmp.name), 'hook')
        self.root = os.path.dirname(self.project)
        self.d = os.path.join(self.project, 'design')
        os.makedirs(os.path.join(self.d, 'from-you'))
        os.makedirs(os.path.join(self.d, 'sketches'))
        tiny_png(os.path.join(self.d, 'from-you', 'napkin.png'))
        tiny_png(os.path.join(self.d, 'from-you', 'Bike photo.jpg'))
        tiny_png(os.path.join(self.d, 'sketches', '01-side.png'))
        write(os.path.join(self.d, 'sketches', '01-side.txt'), 'Side view: the hook bends <90> degrees & holds 2 kg.\n')
        tiny_png(os.path.join(self.d, 'sketches', '02-top.png'))
        write(os.path.join(self.d, 'sketches', '02-top.txt'), 'Top view.')
        write(os.path.join(self.d, 'brief.md'), '2026-12-18, the person: "a hook for my <bike> helmet"\n')

    def run_main(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out):
            code = design_page.main(list(argv))
        return code, out.getvalue()

    def page(self):
        with open(os.path.join(self.d, 'index.html'), encoding='utf-8') as f:
            return f.read()

    def note(self, name, body, png=False):
        os.makedirs(os.path.join(self.project, 'notes'), exist_ok=True)
        if png:
            tiny_png(os.path.join(self.project, 'notes', name + '.png'))
            body = dict(body, picture=name + '.png')
        write(os.path.join(self.project, 'notes', name + '.json'), json.dumps(body))

    def test_a_clean_design_writes_its_page_and_exits_0(self):
        code, out = self.run_main(self.project)
        self.assertEqual(code, 0, out)
        self.assertIn('2 pictures from the person, 2 sketches of yours, 0 notes, 0 problems', out)
        page = self.page()
        every_picture_opens(page)
        # The three blocks in the order he asked for: his pictures, the agent's sketches, his notes.
        at = [page.index(x) for x in ('id="from-you"', 'id="sketches"', 'id="notes"')]
        self.assertEqual(at, sorted(at))
        self.assertLess(page.index('Bike%20photo.jpg'), page.index('napkin.png'))     # in the order of their names
        self.assertLess(page.index('01-side.png'), page.index('02-top.png'))
        self.assertIn('src="from-you/napkin.png"', page)                              # beside the page, by relative path
        self.assertIn('Side view: the hook bends &lt;90&gt; degrees &amp; holds 2 kg.', page)
        self.assertIn('a hook for my &lt;bike&gt; helmet', page)
        self.assertNotIn('<script', page)
        self.assertNotIn('data-i=', page)          # the 2D viewer's places are the served page's only
        self.assertNotIn('Problems', page)

    def test_the_served_page_has_the_script_and_the_viewer_s_places(self):
        page, bad = design_page.build(self.project, served=True, model=False)
        self.assertEqual(bad, [])
        every_picture_opens(page)
        self.assertIn('<script type="module" src="/research.js"></script>', page)
        self.assertRegex(page, r'src="/design/from-you/napkin\.png\?v=\d+"')
        self.assertIn('<body data-no-model', page)
        self.assertEqual(re.findall(r'data-part="" data-i="(\d)"', page), ['0', '1', '2', '3'])
        data = json.loads(re.search(r'<script type="application/json" id="research-data">(.*?)</script>', page, re.S)
                          .group(1).replace('<\\/', '</'))
        self.assertEqual((data['design'], data['research'], data['model']), (True, False, False))
        [part] = data['parts']
        self.assertEqual([(p['file'], p['from']) for p in part['photos']],
                         [('from-you/Bike photo.jpg', 'you'), ('from-you/napkin.png', 'you'),
                          ('sketches/01-side.png', 'agent'), ('sketches/02-top.png', 'agent')])
        self.assertEqual(part['photos'][3]['caption'], 'Top view.')

    def test_problems(self):
        os.remove(os.path.join(self.d, 'brief.md'))
        os.remove(os.path.join(self.d, 'sketches', '02-top.txt'))
        write(os.path.join(self.d, 'from-you', 'plan.svg'), '<svg/>')
        write(os.path.join(self.d, 'from-you', 'notes.pdf'), 'x')
        os.makedirs(os.path.join(self.d, 'from-you', 'more'))
        tiny_png(os.path.join(self.root, 'away.png'))
        os.symlink(os.path.join(self.root, 'away.png'), os.path.join(self.d, 'sketches', '03-away.png'))
        code, out = self.run_main(self.project)
        self.assertEqual(code, 1)
        for words in ("no design/brief.md: write down the person's words",
                      'design/sketches/02-top.png has no caption: write what it shows in 02-top.txt',
                      "design/from-you/plan.svg isn't shown: an SVG can hold a script; save it as a PNG",
                      "design/from-you/notes.pdf isn't shown: not a picture",
                      "design/from-you/more isn't shown: a folder",
                      "design/sketches/03-away.png isn't shown: a link that leads out of its folder"):
            self.assertIn('problem: ' + words, out)
        page = self.page()
        every_picture_opens(page)
        self.assertIn('Problems (6)', page)
        self.assertNotIn('away.png"', page)
        self.assertNotIn('plan.svg"', page)

    def test_an_empty_brief_and_no_sketch_yet(self):
        write(os.path.join(self.d, 'brief.md'), '  \n')
        for n in os.listdir(os.path.join(self.d, 'sketches')):
            os.remove(os.path.join(self.d, 'sketches', n))
        page, bad = design_page.build(self.project)
        self.assertEqual(bad, ["design/brief.md has no words: write down the person's words, as they gave them",
                               'no sketch of yours in design/sketches/: draw how you understand the part before '
                               'the first build (rule BASIC-2)'])
        self.assertIn('None yet. Your agent sketches how it understands the part', page)

    def test_no_design_folder_yet(self):
        project = os.path.join(self.root, 'fresh')
        os.makedirs(project)
        code, out = self.run_main(project)
        self.assertEqual(code, 1)
        self.assertTrue(os.path.isfile(os.path.join(project, 'design', 'index.html')))
        self.assertIn('None yet. Pictures you give your agent go in design/from-you/', self.page_of(project))

    def test_nothing_is_written_through_a_link(self):
        outside = os.path.join(self.root, 'elsewhere')
        os.makedirs(outside)
        # design/ itself a link out of the project: refused, nothing written there.
        project = os.path.join(self.root, 'linked')
        os.makedirs(project)
        os.symlink(outside, os.path.join(project, 'design'))
        code, out = self.run_main(project)
        self.assertEqual(code, 2)
        self.assertIn('is a link or leads out of the project', out)
        self.assertEqual(os.listdir(outside), [])
        # index.html a link to the person's file: the link is replaced, the file stays as it was.
        yours = os.path.join(outside, 'yours.txt')
        write(yours, 'keep me')
        os.symlink(yours, os.path.join(self.d, 'index.html'))
        self.run_main(self.project)
        with open(yours) as f:
            self.assertEqual(f.read(), 'keep me')
        self.assertFalse(os.path.islink(os.path.join(self.d, 'index.html')))
        self.assertIn('<html', self.page())

    def page_of(self, project):
        with open(os.path.join(project, 'design', 'index.html'), encoding='utf-8') as f:
            return f.read()

    def test_usage_and_no_project(self):
        self.assertEqual(self.run_main()[0], 2)
        self.assertEqual(self.run_main(os.path.join(self.root, 'none'))[0], 2)

    def test_a_design_folder_that_leads_out_shows_nothing(self):
        other = os.path.join(self.root, 'other')
        os.rename(self.d, other)
        os.symlink(other, self.d)
        self.assertFalse(design_page.inside(self.project))
        self.assertFalse(design_page.sends(self.project, 'sketches/01-side.png'))
        page, bad = design_page.build(self.project)
        self.assertNotIn('01-side.png', page)
        self.assertIn('design/sketches/ leads out of the design folder, so the viewer shows nothing in it', bad)

    def test_sends_only_pictures_in_the_two_folders(self):
        tiny_png(os.path.join(self.d, 'top.png'))
        self.assertTrue(design_page.sends(self.project, 'sketches/01-side.png'))
        self.assertTrue(design_page.sends(self.project, 'from-you/napkin.png'))
        for rel in ('top.png', 'brief.md', 'sketches/01-side.txt', 'sketches/../top.png', '../design/top.png',
                    'from-you', '', None, 'sketches/nested/x.png'):
            self.assertFalse(design_page.sends(self.project, rel), rel)

    def test_the_notes_on_the_page_with_the_agent_s_answers(self):
        self.note('2026-12-18_100000', {'kind': 'design', 'text': 'Make it <5 mm> thicker', 'design': {}})
        self.note('2026-12-18_100100', {'kind': 'design', 'text': 'like this', 'marks': [],
                                        'design': {'on': 'paper', 'paper': 'blank'}}, png=True)
        self.note('2026-12-18_100200', {'kind': 'design', 'text': 'longer', 'marks': [],
                                        'design': {'on': 'photo', 'file': 'sketches/01-side.png'}}, png=True)
        self.note('2026-12-18_100300', {'kind': 'note', 'text': 'from the 3D page'})
        write(os.path.join(self.project, 'notes', '2026-12-18_100000.answer.json'),
              json.dumps({'text': 'Will do: 5 mm thicker'}))
        page = design_page.build(self.project)[0]
        every_picture_opens(page)
        notes = page[page.index('id="notes"'):]
        self.assertIn('Make it &lt;5 mm&gt; thicker', notes)
        self.assertIn('longer', notes)
        self.assertIn('Will do: 5 mm thicker', notes)
        self.assertNotIn('from the 3D page', page)
        # The paper sketch shows with the person's pictures too.
        mine = page[page.index('id="from-you"'):page.index('id="sketches"')]
        self.assertIn('../notes/2026-12-18_100100.png', mine)
        self.assertIn('your sketch,', mine)

    def test_the_notes_left_in_the_3d_viewer_show_in_their_place(self):
        self.note('2026-12-18_100000', {'kind': 'design', 'text': 'first', 'design': {}})
        self.note('2026-12-18_100100', {'text': 'the arm is <rounder>', 'marks': [{'type': 'pen'}]}, png=True)
        self.note('2026-12-18_100200', {'kind': 'customizer', 'asked': True, 'design': 'hook.scad',
                                        'values': {'width': 12, 'name': 'Ann'}})
        self.note('2026-12-18_100300', {'kind': 'customizer', 'asked': False, 'design': 'hook.scad',
                                        'values': {'width': 99}, 'text': 'set on its own'})
        self.note('2026-12-18_100400', {'kind': 'rebuild', 'ok': True, 'text': 'The viewer rebuilt the parts'})
        self.note('2026-12-18_100500', {'kind': 'customizer', 'asked': True, 'design': 'hook.scad',
                                        'saved': {'width': {'from': 10, 'to': 12}}})
        self.note('2026-12-18_100600', {'kind': 'customizer', 'asked': True, 'fix': 'a value has no default'})
        self.note('2026-12-18_100700', {'kind': 'research', 'text': 'about P01', 'research': {'part': 'P01'},
                                        'marks': []}, png=True)
        page = design_page.build(self.project)[0]
        every_picture_opens(page)
        notes = page[page.index('id="notes"'):]
        said = ['first', 'the arm is &lt;rounder&gt;', 'Customizer values: width = 12, name = &quot;Ann&quot;',
                'Saved the Customizer values into hook.scad: width = 12',
                'Asked your agent to fix the Customizer: a value has no default']
        at = [notes.index(x) for x in said]
        self.assertEqual(at, sorted(at), 'in time order')
        self.assertIn('on the 3D model', notes)
        self.assertIn('in the Customizer', notes)
        self.assertIn('/notes/2026-12-18_100100.png', notes)
        for gone in ('set on its own', 'width = 99', 'rebuilt the parts', 'about P01'):
            self.assertNotIn(gone, page)

    def test_old_sketches_from_before_the_design_page_stay_the_person_s(self):
        # The page of a project with no research was the sketches page: its notes name no part.
        self.note('2026-12-17_090000', {'kind': 'research', 'text': 'my old sketch', 'marks': [],
                                        'research': {'part': None, 'on': 'paper', 'paper': 'grid'}}, png=True)
        self.note('2026-12-17_090100', {'kind': 'research', 'text': 'about P01',
                                        'research': {'part': 'P01'}})
        page = design_page.build(self.project)[0]
        self.assertIn('my old sketch', page)
        self.assertNotIn('about P01', page)
        os.makedirs(os.path.join(self.project, 'research'))
        self.assertNotIn('my old sketch', design_page.build(self.project)[0])

    def test_the_state_changes_with_what_the_page_shows(self):
        first = design_page.state(self.project)
        self.assertEqual(first['problems'], [])
        write(os.path.join(self.d, 'sketches', '02-top.txt'), 'Top view, from above.')
        os.utime(os.path.join(self.d, 'sketches', '02-top.png'), ns=(1, 1))
        second = design_page.state(self.project)
        self.assertNotEqual(first, second)
        write(os.path.join(self.d, 'brief.md'), 'more words')
        os.utime(os.path.join(self.d, 'brief.md'), ns=(2, 2))
        third = design_page.state(self.project)
        self.assertNotEqual(second, third)
        self.note('2026-12-18_100000', {'kind': 'design', 'text': 'x', 'design': {}})
        self.assertNotEqual(third, design_page.state(self.project))


if __name__ == '__main__':
    unittest.main()
