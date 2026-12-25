"""Tests for curves.py. Run from the kit folder: python3 -m unittest discover tools
They need numpy, pillow and scipy and skip without them:
uv run --no-project --with numpy --with pillow --with scipy python3 -m unittest tools/test_curves.py
"""
import contextlib, io, json, os, shutil, subprocess, sys, tempfile, unittest
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
try:
    import numpy as np
    from PIL import Image, ImageDraw
    import scipy  # noqa: F401
    sys.path.insert(0, HERE)
    import curves as C
    sys.path.pop(0)
except ImportError:
    np = None

PHOTO = 'below.png'
NS = '{http://www.w3.org/2000/svg}'


def body_picture(size=(600, 400)):
    """A red body seen from below, mirrored about y = 200: an ellipse 400 px long and 160 across, with a darker
    dome on each side of the axis, 18 px round, at (300, 160) and (300, 240), and a dark vent on one side only."""
    im = Image.new('RGB', size, (235, 235, 240))
    d = ImageDraw.Draw(im)
    d.ellipse([100, 120, 500, 280], fill=(215, 40, 40))
    for y in (160, 240):
        d.ellipse([282, y - 18, 318, y + 18], fill=(150, 20, 20))
    d.rectangle([400, 150, 440, 165], fill=(60, 10, 10))
    return im


def photo(folder):
    os.makedirs(os.path.join(folder, 'references'))
    body_picture().save(os.path.join(folder, 'references', PHOTO))


def quiet(f, *a):
    with contextlib.redirect_stdout(io.StringIO()) as out:
        f(*a)
    return out.getvalue()


def chain_at(rec, x, y):
    """The chain with a point nearest (x, y), photo pixels."""
    best = min(rec['chains'].items(), key=lambda kv: np.hypot(*(np.array(kv[1]['pts']) - [x, y]).T).min())
    return best[0]


def lines(folder, body, name='below', root=''):
    os.makedirs(os.path.join(folder, 'lines'), exist_ok=True)
    with open(os.path.join(folder, 'lines', name + '.svg'), 'w') as f:
        f.write('<svg xmlns="http://www.w3.org/2000/svg"%s>%s</svg>' % (root, body))


def read_lines(folder, name='below'):
    root = ET.parse(os.path.join(folder, 'lines', name + '.svg')).getroot()
    return root, {p.get('id'): p for p in root.iter(NS + 'path')}


def overlay_alpha(folder, name='below'):
    with Image.open(os.path.join(folder, 'renders', 'lines', name + '.png')) as im:
        return np.asarray(im)[:, :, 3]


@unittest.skipIf(np is None, 'needs numpy, pillow and scipy')
class Curves(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # The photo and its edges are made once; each test works on its own copy of them.
        cls.made = tempfile.mkdtemp()
        photo(cls.made)
        cls.said = quiet(C.command_edges, cls.made, PHOTO, None, True)
        with open(os.path.join(cls.made, 'trace', 'edges_below.json')) as f:
            cls.rec = json.load(f)
        cls.top = chain_at(cls.rec, 300, 120)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.made)

    def setUp(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        self.dir = os.path.join(tmp, 'research')
        shutil.copytree(self.made, self.dir)

    def fit(self):
        return quiet(C.command_fit, self.dir, PHOTO)

    def outline(self, lid='L01', side='centre', more=''):
        return ('<path id="%s" data-part="P01" data-name="body outline" data-kind="outline" data-side="%s" '
                'data-chains="%s@150,100,450,160" data-confidence="0.9" data-why="clean edge"%s/>'
                % (lid, side, self.top, more))

    def test_edges_writes_the_chains_the_close_ups_and_the_axis(self):
        self.assertTrue(os.path.isfile(os.path.join(self.dir, 'trace', 'edges_below.png')))
        self.assertTrue(os.path.isfile(os.path.join(self.dir, 'trace', 'edges_below_1.png')))
        with open(os.path.join(self.dir, 'trace', '.gitignore')) as f:
            self.assertEqual(f.read(), '*.png\n')
        a = self.rec['axis']
        self.assertEqual(a['way'], 'h')
        self.assertAlmostEqual(a['k'] * 300 + a['b'], 200, delta=2)    # y = 200 across the middle
        self.assertGreater(self.rec['chains'][self.top]['twin'], 0.8)
        self.assertIn('mirror axis: y = ', self.said)

    def test_a_line_from_a_chain_is_fitted_and_measured(self):
        lines(self.dir, self.outline())
        self.fit()
        root, by = read_lines(self.dir)
        p = by['L01']
        run = np.concatenate(C.runs_of(p.get('d')))
        want = 200 - 80 * np.sqrt(1 - ((run[:, 0] - 300) / 200) ** 2)    # the ellipse's top edge
        self.assertLess(np.abs(run[:, 1] - want).max(), 2.0)
        self.assertGreater(float(p.get('data-support')), 0.9)
        self.assertLess(float(p.get('data-miss')), 1.5)
        self.assertGreater(float(p.get('data-mirror')), 0.8)
        self.assertEqual(p.get('stroke-dasharray'), None)
        self.assertIsNotNone(root.find(NS + 'image'))
        self.assertEqual(root.get('viewBox'), '0 0 600 400')
        self.assertTrue(root.get('data-edges').startswith('crop 0 0 600 400 scale '))
        self.assertTrue(os.path.isfile(os.path.join(self.dir, 'trace', 'lines_below.png')))
        over = Image.open(os.path.join(self.dir, 'renders', 'lines', 'below.png'))    # for the research page
        self.assertEqual((over.mode, over.size), ('RGBA', (600, 400)))
        a = np.asarray(over)[:, :, 3]
        self.assertEqual(a[5, 5], 0)                                    # clear where there is no line
        x = 300
        y = int(round(want[np.argmin(np.abs(run[:, 0] - x))]))
        self.assertGreater(a[y - 2:y + 3, x].max(), 0)                  # the line where it was fitted

    def test_fit_counts_every_long_edge_traced_or_skipped(self):
        # Rule DESIGN-33: every edge a picture shows gets a line, or is skipped with why; none is left silently.
        lines(self.dir, self.outline())
        said = self.fit()
        root, _ = read_lines(self.dir)
        n, left = int(root.get('data-long')), root.get('data-left').split()
        self.assertGreater(n, 1)
        self.assertTrue(left)
        self.assertEqual(int(root.get('data-traced')) + len(left), n)
        self.assertIn('neither traced nor skipped: %s' % ' '.join(left), said)
        skip = '<g data-skip="%s" data-why="the vent and the domes, later">' % ' '.join(left)
        lines(self.dir, self.outline() + skip + '</g>')
        said = self.fit()
        root, _ = read_lines(self.dir)
        self.assertEqual((root.get('data-left'), int(root.get('data-skipped'))), ('', len(left)))
        self.assertIn('every one is accounted for', said)
        for bad, why in (('<g data-skip="%s">' % left[0], 'needs data-why'),
                         ('<g data-skip="999" data-why="x">', '999 is not a chain number')):
            lines(self.dir, self.outline() + bad + '</g>')
            with self.assertRaises(C.Problem) as e:
                self.fit()
            self.assertIn(why, str(e.exception))

    def test_check_passes_only_when_every_picture_is_traced(self):
        with open(os.path.join(self.dir, 'sources.md'), 'w') as f:
            f.write('# Sources: T\n\n- id: S01\n  pass: 1\n  kind: photo\n  trust: 3\n  title: t\n'
                    '  link: https://example.com\n  read: 2026-12-18\n  gives: x\n'
                    '  files: [references/below.png, references/other.png]\n')
        with open(os.path.join(self.dir, 'spec.md'), 'w') as f:
            f.write('# Spec: T\n')
        shutil.copy(os.path.join(self.dir, 'references', PHOTO), os.path.join(self.dir, 'references', 'other.png'))
        run = lambda: subprocess.run([sys.executable, os.path.join(HERE, 'curves.py'), 'check', self.dir],
                                     capture_output=True, text=True)
        r = run()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('no lines yet', r.stdout)
        self.assertIn('no edges yet', r.stdout)
        self.assertIn('0 of 2 pictures traced', r.stdout)
        lines(self.dir, self.outline())
        self.fit()
        self.assertIn('neither:', run().stdout)
        root, _ = read_lines(self.dir)
        path = os.path.join(self.dir, 'lines', 'below.svg')
        with open(path) as f:
            text = f.read()
        with open(path, 'w') as f:    # the skips added to the fitted file: it changed since its fit
            f.write(text.replace('</svg>', '<g data-skip="%s" data-why="later"/></svg>' % root.get('data-left')))
        self.assertIn('changed since it was fitted', run().stdout)
        self.fit()
        quiet(C.command_edges, self.dir, 'other.png', None, False)
        lines(self.dir, '<g data-skip="%s" data-why="a test copy">' % ' '.join(
            json.load(open(os.path.join(self.dir, 'trace', 'edges_other.json')))['chains']) + '</g>', 'other')
        quiet(C.command_fit, self.dir, 'other.png')
        r = run()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn('2 of 2 pictures traced: making sense of the surface can end', r.stdout)
        r = subprocess.run([sys.executable, os.path.join(HERE, 'curves.py'), 'check', self.dir, PHOTO],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn('check takes the research folder only', r.stderr)

    def research(self, more_files=''):
        with open(os.path.join(self.dir, 'sources.md'), 'w') as f:
            f.write('# Sources: T\n\n- id: S01\n  pass: 1\n  kind: photo\n  trust: 3\n  title: t\n'
                    '  link: https://example.com\n  read: 2026-12-18\n  gives: x\n'
                    '  files: [references/below.png%s]\n' % more_files)
        with open(os.path.join(self.dir, 'spec.md'), 'w') as f:
            f.write('# Spec: T\n')

    def state(self, name=PHOTO):
        return C.rp.trace_state(self.dir, name)

    def traced(self):
        """below.png traced: the outline, every other long edge skipped."""
        lines(self.dir, self.outline())
        self.fit()
        root, _ = read_lines(self.dir)
        lines(self.dir, self.outline() + '<g data-skip="%s" data-why="later"/>' % root.get('data-left'))
        self.fit()
        self.assertTrue(self.state()['done'], self.state())

    def test_a_change_by_hand_is_seen_whatever_runs_after_it(self):
        # mark rewrites the file and its picture: a skip added by hand before it is still not counted.
        self.traced()
        quiet(C.command_mark, self.dir, PHOTO, 'L01', None, None, ('0.8', 'checked again'))
        self.assertTrue(self.state()['done'], 'a new confidence changes no count')
        path = os.path.join(self.dir, 'lines', 'below.svg')
        with open(path) as f:
            text = f.read()
        with open(path, 'w') as f:
            f.write(text.replace('data-chains=', 'data-gap="20" data-chains='))
        quiet(C.command_mark, self.dir, PHOTO, 'L01', None, None, ('0.7', 'and again'))
        self.assertEqual(self.state()['line'], 'changed since it was fitted: curves.py fit')
        self.fit()
        self.assertTrue(self.state()['done'])
        with open(os.path.join(self.dir, 'trace', 'edges_below.json'), 'a') as f:
            f.write(' ')    # the edges run again since the fit, whatever the file times say
        self.assertEqual(self.state()['line'], 'changed since it was fitted: curves.py fit')

    def test_a_reopened_false_line_needs_a_fit(self):
        self.traced()
        quiet(C.command_mark, self.dir, PHOTO, 'L01', None, 'a reflection', None)
        self.assertTrue(self.state()['done'], 'a false line was looked at: it still counts')
        quiet(C.command_mark, self.dir, PHOTO, 'L01', None, None, ('0.6', 'real after all'))
        self.assertIn('changed since it was fitted', self.state()['line'])

    def test_a_fit_that_refused_a_line_is_not_done(self):
        self.traced()
        root, _ = read_lines(self.dir)
        lines(self.dir, self.outline() + self.outline('L02', more=' data-kind-x="1"').replace(
            ' data-confidence="0.9"', '') + '<g data-skip="%s" data-why="later"/>' % root.get('data-left'))
        with self.assertRaises(C.Problem):
            self.fit()
        t = self.state()
        self.assertFalse(t['done'])
        self.assertEqual(t['line'], 'fit refused 1: curves.py fit says why')

    def test_edges_of_part_of_a_picture_say_so(self):
        quiet(C.command_edges, self.dir, PHOTO, [100, 100, 500, 300], False)
        lines(self.dir, '')
        self.fit()
        root, _ = read_lines(self.dir)
        lines(self.dir, '<g data-skip="%s" data-why="a test">' % root.get('data-left') + '</g>')
        self.fit()
        self.assertEqual(self.state()['line'], 'done, %s long edges: 0 traced, %s skipped (edges found in 100 100 500 '
                         '300 only, not the whole picture)' % (root.get('data-long'), root.get('data-long')))

    def test_the_table_on_the_page(self):
        self.research(', references/other.png')
        shutil.copy(os.path.join(self.dir, 'references', PHOTO), os.path.join(self.dir, 'references', 'other.png'))
        os.makedirs(os.path.join(self.dir, 'lines'), exist_ok=True)
        with open(os.path.join(self.dir, 'trace', 'edges_other.json'), 'w') as f:
            f.write('{}')
        with open(os.path.join(self.dir, 'lines', 'other.svg'), 'w') as f:
            f.write('<svg')
        lines(self.dir, '')
        self.assertEqual(self.state()['line'], "not fitted with this kit's fit yet: curves.py fit")
        self.assertIn("lines/other.svg can't be read", self.state('other.png')['line'])
        page = C.rp.build(self.dir)[0]
        self.assertIn('<details class="fold problems" data-fold="traced" open><summary>Pictures traced: 0 of 2', page)
        os.remove(os.path.join(self.dir, 'references', 'other.png'))
        self.research()
        self.traced()
        page = C.rp.build(self.dir)[0]
        self.assertIn('<details class="fold" data-fold="traced"><summary>Pictures traced: 1 of 1', page)

    def test_two_pictures_with_one_name_are_not_done(self):
        self.research(', references/below.jpg')
        self.traced()
        body_picture().save(os.path.join(self.dir, 'references', 'below.jpg'))
        states = dict(C.rp.tracing_of(self.dir, *(C.rp.parse(open(os.path.join(self.dir, n)).read())
                                                   for n in ('sources.md', 'spec.md'))))
        self.assertFalse(states['below.png']['done'])
        self.assertIn('another picture has its name', states['below.jpg']['line'])

    def test_nothing_is_written_through_a_link(self):
        outside = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, outside, True)
        lines(self.dir, self.outline())
        for folder in ('trace', 'lines', os.path.join('renders', 'lines')):
            with self.subTest(folder):
                where = os.path.join(self.dir, folder)
                self.fit() if folder == 'trace' else None
                kept = where + '.kept'
                shutil.move(where, kept)
                os.symlink(outside, where)
                if folder == 'lines':    # the file read through the link is never written back there
                    shutil.copy(os.path.join(kept, 'below.svg'), outside)
                before = {n: open(os.path.join(outside, n), 'rb').read() for n in os.listdir(outside)}
                try:
                    with self.assertRaises(C.Problem) as e:
                        self.fit() if folder != 'trace' else quiet(C.command_edges, self.dir, PHOTO, None, True)
                    self.assertIn('links out of the research folder', str(e.exception))
                    self.assertEqual({n: open(os.path.join(outside, n), 'rb').read() for n in os.listdir(outside)},
                                     before)
                finally:
                    os.remove(where)
                    shutil.move(kept, where)
                    for n in os.listdir(outside):
                        os.remove(os.path.join(outside, n))
        # a link left at a file's own name is replaced, not followed
        target = os.path.join(outside, 'x.png')
        with open(target, 'w') as f:
            f.write('keep')
        png = os.path.join(self.dir, 'renders', 'lines', 'below.png')
        os.remove(png)
        os.symlink(target, png)
        self.fit()
        self.assertFalse(os.path.islink(png))
        self.assertEqual(open(target).read(), 'keep')

    def test_lines_copied_off_the_edges_are_asked_about(self):
        self.traced()
        root, _ = read_lines(self.dir)
        skip = '<g data-skip="%s" data-why="later"/>' % root.find(NS + 'g').get('data-skip')
        copied = ''.join(self.outline('L0%d' % i).replace('body outline', 'body outline (piece %d)' % i)
                         for i in (1, 2, 3))
        lines(self.dir, copied + skip)
        out = self.fit()
        self.assertIn('look again', out)
        t = self.state()
        self.assertFalse(t['done'])
        self.assertIn('but look again: 3 lines share 1 name (3 are "body outline")', t['line'])
        lines(self.dir, copied + skip, root=' data-looked="three passes over one edge, kept to compare"')
        self.fit()
        t = self.state()
        self.assertTrue(t['done'])
        self.assertIn('(looked again: three passes over one edge, kept to compare)', t['line'])
        # the same name on each side of a mirrored part is two lines, not a copy
        lines(self.dir, self.outline('L01', 'left') + self.outline('L02', 'right') + skip)
        self.fit()
        self.assertTrue(self.state()['done'])
        self.assertNotIn('looked again', self.state()['line'])

    def test_one_edge_has_one_colour_in_every_picture(self):
        def colour(**a):
            return C.edge_colour(ET.Element('path', {'data-' + k: v for k, v in a.items()}))
        fin = colour(part='P04', name='fin leading edge', side='centre')
        self.assertEqual(colour(part='P04', name='Fin  leading edge', side='centre'), fin, 'case and spacing aside')
        self.assertNotEqual(colour(part='P04', name='fin trailing edge', side='centre'), fin)
        self.assertNotEqual(colour(part='P04', name='fin leading edge', side='left'), fin)
        self.assertNotEqual(colour(part='P05', name='fin leading edge', side='centre'), fin)
        self.assertGreater(max(fin) - min(fin), 60, 'a strong colour: grey is a false line\'s')
        lines(self.dir, self.outline())
        self.fit()
        _, got = read_lines(self.dir)
        self.assertEqual(got['L01'].get('stroke'), '#%02x%02x%02x' % colour(part='P01', name='body outline',
                                                                            side='centre'))
        quiet(C.command_mark, self.dir, PHOTO, 'L01', None, 'a reflection', None)
        self.assertEqual(read_lines(self.dir)[1]['L01'].get('stroke'), '#969696')

    def test_what_counts_as_copied(self):
        def notes(paths):
            return C.rp.look_again(ET.fromstring('<svg xmlns="http://www.w3.org/2000/svg">%s</svg>' % ''.join(
                '<path data-name="%s" data-confidence="%s"%s/>' % p for p in paths)))
        named = [('edge %s' % c, '0.%d' % (i % 9 + 1), '') for i, c in enumerate('abcdefghijkl')]
        self.assertEqual(notes(named), [])
        hedged = [('wing or flap %s' % c, v, x) for c, v, x in named[:3]] + named[3:]
        self.assertEqual(len(notes(hedged)), 1)
        self.assertIn('3 of 12 names hedge', notes(hedged)[0])
        self.assertEqual(notes(hedged[:2] + named[2:]), [], 'two hedged names of twelve are doubt, not a habit')
        flat = [(n, '0.4', x) for n, _, x in named[:10]] + named[10:]
        self.assertIn('10 of 12 lines have confidence 0.4', notes(flat)[0])
        self.assertEqual(notes(flat[:5]), [], 'five lines with one confidence are too few to say')
        false = [(n, '0.4', ' data-status="false"') for n, _, _ in named[:10]] + named[10:]
        self.assertEqual(notes(false), [], 'false lines are left out')
        self.assertIn('4 lines share 1 name', notes([('seam 1', '0.1', ''), ('Seam 2', '0.2', ''), ('seam, part 3', '0.3', ''),
                                                    ('seam (piece 4)', '0.5', '')])[0])

    def test_held_in_its_own_photo_and_a_box_with_no_numbers_are_refused(self):
        self.traced()
        with self.assertRaises(C.Problem) as e:
            quiet(C.command_mark, self.dir, PHOTO, 'L01', 'references/below.png', None, None)
        self.assertIn('--held names the photo the line is on', str(e.exception))
        lines(self.dir, self.outline().replace('@150,100,450,160', '@'))
        with self.assertRaises(C.Problem) as e:
            self.fit()
        self.assertIn('after @ give a box, x0,y0,x1,y1 in photo pixels', str(e.exception))

    def test_a_round_part_and_a_mirrored_line(self):
        lines(self.dir, '<path id="L01" data-part="P03" data-name="dome rim" data-kind="crease" data-side="left" '
                        'data-twin="L02" data-round="300,160" data-radius="8,30" data-confidence="0.7" '
                        'data-why="clean rim"/>'
                        '<path id="L02" data-part="P03" data-name="dome rim, far side" data-kind="crease?" '
                        'data-side="right" data-twin="L01" data-mirror-of="L01" data-confidence="0.4" '
                        'data-why="a guess from its twin"/>')
        self.fit()
        _, by = read_lines(self.dir)
        rim = C.runs_of(by['L01'].get('d'))[0]
        r = np.hypot(rim[:, 0] - 300, rim[:, 1] - 160)
        self.assertLess(np.abs(r - 18).max(), 2.0)
        twin = C.runs_of(by['L02'].get('d'))[0]
        r = np.hypot(twin[:, 0] - 300, twin[:, 1] - 240)
        self.assertLess(np.abs(r - 18).max(), 2.5)
        self.assertEqual(by['L02'].get('stroke-dasharray'), '6 5')    # under 0.5: drawn dashed

    def test_a_line_with_no_confidence_is_refused_and_the_rest_are_fitted(self):
        lines(self.dir, '<path id="L01" data-part="P01" data-kind="outline" data-side="centre" '
                        'data-chains="%s@150,100,450,160"/>' % self.top + self.outline('L02'))
        with self.assertRaises(C.Problem) as e:
            self.fit()
        self.assertIn('L01: no data-confidence', str(e.exception))
        _, by = read_lines(self.dir)
        self.assertTrue(by['L02'].get('d'))
        self.assertIsNone(by['L01'].get('d'))

    def test_a_chain_that_folds_back_is_refused(self):
        lines(self.dir, '<path id="L01" data-part="P01" data-kind="outline" data-side="centre" data-chains="%s" '
                        'data-along="x" data-confidence="0.8" data-why="clean"/>' % chain_at(self.rec, 300, 142))
        with self.assertRaises(C.Problem) as e:
            self.fit()
        self.assertIn('fold back along x', str(e.exception))

    def test_unsure_where_from_no_part_and_a_wrong_kind_are_refused(self):
        lines(self.dir, '<path id="L01" data-part="P01" data-kind="outline" data-side="one" data-confidence="0.5" '
                        'data-why="w"/>'
                        '<path id="L02" data-kind="outline" data-side="one" data-chains="%s" data-confidence="0.5"/>'
                        '<path id="L03" data-part="P01" data-kind="edge" data-side="one" data-chains="%s" '
                        'data-confidence="0.5" data-why="w"/>' % (self.top, self.top))
        with self.assertRaises(C.Problem) as e:
            self.fit()
        said = str(e.exception)
        self.assertIn('L01: say where it comes from', said)
        self.assertIn('L02: no data-part', said)
        self.assertIn('L03: data-kind "edge"', said)

    def test_every_confidence_needs_a_why(self):
        # DESIGN-33: each line carries its confidence with why, sure or not, an edge under it or not.
        vent = '%s@395,145,445,155' % chain_at(self.rec, 420, 150)
        self.assertLess(self.rec['chains'][chain_at(self.rec, 420, 150)]['twin'], 0.3)    # no twin
        body = ('<path id="L01" data-part="P04" data-kind="panel" data-side="left" data-chains="%s" '
                'data-confidence="0.9" data-why="clean"/><path id="L02" data-part="P04" data-kind="panel" '
                'data-side="right" data-mirror-of="L01" data-confidence="%s"%s/>')
        for conf in ('0.8', '0.3'):
            lines(self.dir, body % (vent, conf, ''))
            with self.assertRaises(C.Problem) as e:
                self.fit()
            self.assertIn('L02: data-confidence %s needs data-why' % conf, str(e.exception))
        lines(self.dir, body % (vent, '0.8', ' data-why="  "'))
        with self.assertRaises(C.Problem):
            self.fit()
        lines(self.dir, body % (vent, '0.8', ' data-why="the vent is on both sides in the side photos"'))
        self.fit()
        _, by = read_lines(self.dir)
        self.assertEqual(by['L02'].get('data-support'), '0.00')

    def test_side_and_twin_are_checked(self):
        cases = (('', 'L01: data-side is left, right, centre or one, not ""'),
                 ('data-side="top"', 'L01: data-side is left, right, centre or one, not "top"'),
                 ('data-side="left" data-twin="L07"', 'L01: data-twin names L07, no other line in this file'),
                 ('data-side="left" data-twin="L01"', 'L01: data-twin names L01, no other line in this file'),
                 ('data-side="one" data-twin="L02"', 'L01: data-side "one" is a part with no twin, but data-twin'))
        for attrs, said in cases:
            lines(self.dir, '<path id="L01" data-part="P01" data-kind="outline" %s data-chains="%s@150,100,450,160" '
                            'data-confidence="0.9" data-why="clean"/>' % (attrs, self.top) + self.outline('L02'))
            with self.assertRaises(C.Problem) as e:
                self.fit()
            self.assertIn(said, str(e.exception))
        lines(self.dir, self.outline('L01', 'left', ' data-twin="L02"') + self.outline('L02', 'right', ' data-twin="L01"'))
        self.fit()

    def test_a_repeated_id_is_refused_in_fit_and_mark(self):
        lines(self.dir, self.outline('L01') + self.outline('L01'))
        with self.assertRaises(C.Problem) as e:
            self.fit()
        self.assertIn('L01: 2 lines have this id; give each its own', str(e.exception))
        _, by = read_lines(self.dir)
        with self.assertRaises(C.Problem) as e:
            C.command_mark(self.dir, PHOTO, 'L01', None, 'a shadow', None)
        self.assertIn('has 2 lines L01', str(e.exception))

    def test_a_refused_line_is_not_drawn_on_the_page_picture(self):
        # A d left from before, or written by hand, on a line fit refuses: it stays off the overlay.
        lines(self.dir, self.outline('L01') + '<path id="L02" data-part="P01" data-kind="outline" data-side="centre" '
                                              'data-chains="%s" data-confidence="0.9" d="M 0 0 L 599 399"/>' % self.top)
        with self.assertRaises(C.Problem):
            self.fit()
        a = overlay_alpha(self.dir)
        self.assertEqual(max(a[k, round(k * 599 / 399)] for k in range(20, 380, 7)), 0)
        _, by = read_lines(self.dir)
        self.assertIsNone(by['L02'].get('d'))
        self.assertIsNone(by['L02'].get('data-support'))
        self.assertTrue(by['L01'].get('d'))

    def test_a_bad_path_or_confidence_is_a_problem_not_a_crash(self):
        for d in ('M 1 2 L 3', 'M 1 2 C 3 4 5 6', 'm 1 2 l 3 4', 'M 1e300 2 L 3 4', 'M inf 2 L 3 4', 'L 1 2'):
            with self.assertRaises(C.Problem, msg=d):
                C.runs_of(d)
        self.assertEqual(len(C.runs_of('M 1 2 L 3 4 M 5 6 L 7 8')), 2)
        false = ('<path id="L02" data-part="P01" data-kind="outline" data-side="centre" data-status="false" '
                 'data-confidence="0" data-why="false: a shadow" d="M 1 2 L 3"/>')
        lines(self.dir, self.outline() + false)
        with self.assertRaises(C.Problem) as e:
            self.fit()
        self.assertIn('L02: its d is not a path fit writes', str(e.exception))
        lines(self.dir, self.outline().replace('"0.9"', '"high"'))
        with self.assertRaises(C.Problem) as e:
            self.fit()
        self.assertIn('L01: data-confidence is a number from 0 to 1, not "high"', str(e.exception))
        for attrs, said in (('data-gap="abc"', 'L01: data-gap is a number above 0, not "abc"'),
                            ('data-smooth="nan"', 'L01: data-smooth is a number above 0, not "nan"')):
            lines(self.dir, self.outline(more=' ' + attrs))
            with self.assertRaises(C.Problem) as e:
                self.fit()
            self.assertIn(said, str(e.exception))
        lines(self.dir, '<path id="L01" data-part="P03" data-kind="crease" data-side="one" data-round="300,160" '
                        'data-radius="30,8" data-confidence="0.7" data-why="w"/>')
        with self.assertRaises(C.Problem) as e:
            self.fit()
        self.assertIn('L01: data-radius', str(e.exception))
        # From the command line: exit 2 and the reason, no traceback.
        lines(self.dir, self.outline() + false)
        r = subprocess.run([sys.executable, os.path.join(HERE, 'curves.py'), 'fit', self.dir, PHOTO],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn('its d is not a path fit writes', r.stderr)
        self.assertNotIn('Traceback', r.stderr)
        r = subprocess.run([sys.executable, os.path.join(HERE, 'curves.py'), 'mark', self.dir, PHOTO, 'L01',
                            '--confidence', 'abc', 'why'], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn('--confidence is a number from 0 to 1, not "abc"', r.stderr)
        self.assertNotIn('Traceback', r.stderr)

    def test_a_photo_turned_by_its_exif_is_read_as_shown(self):
        # A phone's portrait photo: 600 x 400 pixels stored, Orientation 6, shown 400 x 600.
        shown = body_picture().rotate(90, expand=True)              # what the page shows
        stored = shown.transpose(Image.ROTATE_90)                     # what the file holds, turned back
        exif = Image.Exif()
        exif[0x0112] = 6
        stored.save(os.path.join(self.dir, 'references', 'phone.jpg'), exif=exif, quality=95)
        self.assertEqual(stored.size, (600, 400))
        quiet(C.command_edges, self.dir, 'phone.jpg', None, False)
        with open(os.path.join(self.dir, 'trace', 'edges_phone.json')) as f:
            rec = json.load(f)
        self.assertEqual(rec['crop'], [0, 0, 400, 600])
        side = chain_at(rec, 120, 300)                                # the body's left side, upright
        lines(self.dir, '<path id="L01" data-part="P01" data-kind="outline" data-side="left" data-chains="%s@100,150,190,450" '
                        'data-confidence="0.9" data-why="clean"/>' % side, 'phone')
        quiet(C.command_fit, self.dir, 'phone.jpg')
        root, by = read_lines(self.dir, 'phone')
        self.assertEqual(root.get('viewBox'), '0 0 400 600')
        run = np.concatenate(C.runs_of(by['L01'].get('d')))
        self.assertLess(abs(run[np.argmin(np.abs(run[:, 1] - 300)), 0] - 120), 3)    # where the page shows it
        self.assertEqual(overlay_alpha(self.dir, 'phone').shape, (600, 400))
        quiet(C.command_mark, self.dir, 'phone.jpg', 'L01', None, None, ('0.8', 'held in the side photo'))
        self.assertEqual(overlay_alpha(self.dir, 'phone').shape, (600, 400))

    def test_the_page_picture_is_the_photos_size_whatever_the_file_says(self):
        for root in (' width="200000" height="200000"', ''):
            lines(self.dir, self.outline(), root=root)
            quiet(C.command_mark, self.dir, PHOTO, 'L01', None, None, ('0.8', 'checked'))
            self.assertEqual(overlay_alpha(self.dir).shape, (400, 600), root)
            self.assertGreater(overlay_alpha(self.dir).max(), -1)
        lines(self.dir, self.outline(), root=' width="200000" height="200000"')
        self.fit()
        self.assertEqual(overlay_alpha(self.dir).shape, (400, 600))

    def test_mark_keeps_a_false_line_and_records_where_one_held(self):
        for name in ('side.jpg', 'top view.jpg', 'top.jpg'):
            body_picture().save(os.path.join(self.dir, 'references', name))
        lines(self.dir, self.outline() + '<path id="L02" data-part="P01" data-kind="shadow" data-side="centre" '
                                         'data-chains="%s@150,100,450,160" data-confidence="0.6" data-why="maybe"/>'
              % self.top)
        self.fit()
        quiet(C.command_mark, self.dir, PHOTO, 'L01', 'side.jpg', None, None)
        quiet(C.command_mark, self.dir, PHOTO, 'L01', 'references/side.jpg', None, None)
        quiet(C.command_mark, self.dir, PHOTO, 'L02', None, 'the edge of a shadow', None)
        self.fit()
        _, by = read_lines(self.dir)
        self.assertEqual((by['L01'].get('data-status'), by['L01'].get('data-held')), ('held', 'side.jpg'))
        f = by['L02']
        self.assertEqual((f.get('data-status'), f.get('data-confidence')), ('false', '0'))
        self.assertIn('shadow', f.get('data-why'))
        self.assertTrue(f.get('d'))    # kept, drawn grey
        self.assertEqual(f.get('stroke'), '#969696')
        page = os.path.join(self.dir, 'renders', 'lines', 'below.png')
        os.remove(page)
        quiet(C.command_mark, self.dir, PHOTO, 'L01', None, None, ('0.6', 'it missed the side photo by 4 px'))
        self.assertTrue(os.path.isfile(page))                           # drawn again
        _, by = read_lines(self.dir)
        self.assertEqual((by['L01'].get('data-confidence'), by['L01'].get('data-why')),
                         ('0.6', 'it missed the side photo by 4 px'))
        with self.assertRaises(C.Problem):
            C.command_mark(self.dir, PHOTO, 'L09', 'side.jpg', None, None)
        # A name with a space is one name.
        said = quiet(C.command_mark, self.dir, PHOTO, 'L01', 'top view.jpg', None, None)
        quiet(C.command_mark, self.dir, PHOTO, 'L01', 'top.jpg', None, None)
        _, by = read_lines(self.dir)
        self.assertEqual(C.held_names(by['L01']), ['side.jpg', 'top view.jpg', 'top.jpg'])
        self.assertIn('held in side.jpg, top view.jpg', said)
        with self.assertRaises(C.Problem) as e:
            C.command_mark(self.dir, PHOTO, 'L01', 'gone.jpg', None, None)
        self.assertIn('--held "gone.jpg": no such picture in references/', str(e.exception))

    def test_mark_takes_one_finding_and_a_new_confidence_opens_a_false_line(self):
        lines(self.dir, self.outline())
        self.fit()
        with self.assertRaises(C.Problem):
            C.command_mark(self.dir, PHOTO, 'L01', None, 'a shadow', ('0.8', 'y'))
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as e:
            C.main(['mark', self.dir, PHOTO, 'L01', '--false', 'x', '--confidence', '0.8', 'y'])
        self.assertEqual(e.exception.code, 2)
        self.assertIn('not allowed with argument', err.getvalue())
        quiet(C.command_mark, self.dir, PHOTO, 'L01', None, 'a shadow', None)
        quiet(C.command_mark, self.dir, PHOTO, 'L01', None, None, ('0.8', 'it is the hull after all'))
        _, by = read_lines(self.dir)
        self.assertEqual((by['L01'].get('data-status'), by['L01'].get('data-confidence')), ('open', '0.8'))
        for bad in ((None, '  ', None), (None, None, ('0.5', ' ')), (None, None, ('2', 'w'))):
            with self.assertRaises(C.Problem):
                C.command_mark(self.dir, PHOTO, 'L01', *bad)

    def test_a_note_in_the_file_is_kept(self):
        lines(self.dir, '<!-- the hull seam, ask about it -->' + self.outline())
        self.fit()
        with open(os.path.join(self.dir, 'lines', 'below.svg')) as f:
            self.assertIn('<!-- the hull seam, ask about it -->', f.read())

    def test_photo_is_a_name_in_references_with_no_twin_by_ending(self):
        lines(self.dir, self.outline())
        quiet(C.command_fit, self.dir, 'references/below.png')
        for bad in ('../below.png', 'close/below.png', '/tmp/below.png', ''):
            with self.assertRaises(C.Problem) as e:
                C.command_fit(self.dir, bad)
            self.assertIn('name a picture in references/', str(e.exception))
        os.makedirs(os.path.join(self.dir, 'references', 'close'))
        body_picture().save(os.path.join(self.dir, 'references', 'close', 'below.jpg'))
        for command in (lambda: C.command_edges(self.dir, PHOTO, None, False), lambda: C.command_fit(self.dir, PHOTO),
                        lambda: C.command_mark(self.dir, PHOTO, 'L01', None, 'x', None)):
            with self.assertRaises(C.Problem) as e:
                command()
            self.assertIn('references/below.png and references/close/below.jpg have the same name but for the '
                          'extension, so their lines would be the same files: rename one of the photos', str(e.exception))
        os.remove(os.path.join(self.dir, 'references', 'close', 'below.jpg'))
        body_picture().save(os.path.join(self.dir, 'references', 'Below.JPG'))     # one name on the Mac's disk
        with self.assertRaises(C.Problem) as e:
            C.command_fit(self.dir, PHOTO)
        self.assertIn('references/below.png and references/Below.JPG have the same name but for the extension',
                      str(e.exception))

    def test_lines_numbered_from_another_edges_run_are_refused(self):
        root_path = os.path.join(self.dir, 'lines', 'below.svg')
        os.makedirs(os.path.dirname(root_path))
        with open(root_path, 'w') as f:
            f.write('<svg xmlns="http://www.w3.org/2000/svg" data-edges="crop 0 0 300 300 scale 4.0000"></svg>')
        with self.assertRaises(C.Problem) as e:
            self.fit()
        self.assertIn('another edges run', str(e.exception))

    def ring(self, lid, name, boxes, along, more=''):
        """A line round the left dome, 18 px round at (300, 160), read off its chain in pieces: one box each."""
        k = chain_at(self.rec, 300, 142)
        return ('<path id="%s" data-part="P01" data-name="%s" data-kind="outline" data-side="left" data-chains="%s" '
                'data-along="%s" data-confidence="0.8" data-why="clean"%s/>'
                % (lid, name, ' | '.join('%s@%s' % (k, b) for b in boxes), along, more))

    QUARTERS = ('286,138,314,152', '296,140,320,180', '286,168,314,182', '280,140,304,180')
    HALVES = ('280,138,320,161', '280,159,320,182')

    def test_one_edge_in_pieces_is_one_line_and_the_viewer_gets_it_as_data(self):
        lines(self.dir, self.ring('L01', 'dome rim', self.QUARTERS, 'x | y | x | y'))
        self.fit()
        _, by = read_lines(self.dir)
        runs = C.runs_of(by['L01'].get('d'))
        self.assertEqual(len(runs), 1)                          # the four pieces end to end, one line
        r = np.hypot(runs[0][:, 0] - 300, runs[0][:, 1] - 160)
        self.assertLess(np.abs(r - 18).max(), 2.0)
        self.assertLess(float(by['L01'].get('data-miss')), 1.5)
        with open(os.path.join(self.dir, 'renders', 'lines', 'below.json')) as f:
            data = json.load(f)
        self.assertEqual((data['photo'], data['size']), (PHOTO, [600, 400]))
        [l] = data['lines']
        self.assertEqual({k: l[k] for k in ('id', 'name', 'part', 'side', 'kind', 'confidence', 'status', 'dashed')},
                         {'id': 'L01', 'name': 'dome rim', 'part': 'P01', 'side': 'left', 'kind': 'outline',
                          'confidence': 0.8, 'status': 'open', 'dashed': False})
        self.assertRegex(l['colour'], '^#[0-9a-f]{6}$')
        self.assertEqual(len(l['runs']), 1)
        self.assertLess(len(l['runs'][0]), len(runs[0]))         # simplified, and still on the line
        pts = np.array(l['runs'][0])
        self.assertLess(np.abs(np.hypot(pts[:, 0] - 300, pts[:, 1] - 160) - 18).max(), 2.0)

    def test_pieces_need_a_way_each_or_one_for_all(self):
        for chains, along, said in ((self.QUARTERS, 'x | y', 'data-along gives 2 ways for 4 pieces'),
                                    (self.HALVES + ('',), 'x', 'data-chains has an empty piece'),
                                    (self.HALVES, 'x | z', 'data-along is x or y, for each piece')):
            with self.subTest(along=along):
                body = self.ring('L01', 'dome rim', chains, along)
                lines(self.dir, body.replace('|  @', '| ').replace(' | %s@"' % chain_at(self.rec, 300, 142), ' | "'))
                with self.assertRaises(C.Problem) as e:
                    self.fit()
                self.assertIn(said, str(e.exception))

    def test_pieces_of_one_edge_are_pointed_out_and_joined(self):
        other = chain_at(self.rec, 300, 258)
        lines(self.dir, self.ring('L01', 'dome rim (top)', self.HALVES[:1], 'x')
              + self.ring('L02', 'dome rim — bottom', self.HALVES[1:], 'x', ' data-twin="L03"')
              + '<path id="L03" data-part="P01" data-name="dome rim" data-kind="outline" data-side="right" '
                'data-twin="L02" data-chains="%s@280,238,320,280" data-along="x" data-confidence="0.9" data-why="clean"/>'
              % other)
        said = self.fit()
        self.assertIn('pieces of one edge? L01 L02, "dome rim"', said)
        self.assertIn('curves.py join', said)
        said = quiet(C.command_join, self.dir, PHOTO, ['L01', 'L02'], None)
        self.assertIn('L02 joined into L01 "dome rim"', said)
        self.assertNotIn('pieces of one edge?', said)
        _, by = read_lines(self.dir)
        self.assertEqual(sorted(by), ['L01', 'L03'])
        p = by['L01']
        self.assertEqual((p.get('data-name'), p.get('data-along'), p.get('data-twin'), p.get('data-confidence')),
                         ('dome rim', 'x | x', 'L03', '0.8'))
        self.assertEqual(by['L03'].get('data-twin'), 'L01')
        self.assertEqual(len(C.runs_of(p.get('d'))), 1)

    def test_join_refuses_what_is_not_pieces_of_one_edge_and_writes_nothing(self):
        lines(self.dir, self.ring('L01', 'dome rim — top', self.HALVES[:1], 'x')
              + self.ring('L02', 'dome rim — bottom', self.HALVES[1:], 'x')
              + self.ring('L03', 'vent', self.HALVES[1:], 'x', ' data-twin="L04"').replace('"left"', '"right"')
              + self.ring('L04', 'vent', self.HALVES[:1], 'x', ' data-twin="L03"')
              + self.outline('L05'))
        self.fit()
        with open(os.path.join(self.dir, 'lines', 'below.svg')) as f:
            before = f.read()
        for ids, name, said in ((['L01'], None, 'join takes two lines or more, each named once'),
                                (['L01', 'L01'], None, 'join takes two lines or more, each named once'),
                                (['L01', 'L09'], None, 'no line L09'),
                                (['L01', 'L03'], None, 'more than one part or side'),
                                (['L01', 'L04'], None, 'give the joined line its name with --name'),
                                (['L01', 'L02'], ' ', '--name needs a name')):
            with self.subTest(ids=ids):
                with self.assertRaises(C.Problem) as e:
                    quiet(C.command_join, self.dir, PHOTO, ids, name)
                self.assertIn(said, str(e.exception))
                with open(os.path.join(self.dir, 'lines', 'below.svg')) as f:
                    self.assertEqual(f.read(), before)
        for args, said in ((['fit', self.dir, PHOTO, '--name', 'x'], '--name is for join'),
                           (['mark', self.dir, PHOTO, 'L01', 'L02', '--false', 'no'], 'mark needs one line id')):
            r = subprocess.run([sys.executable, os.path.join(HERE, 'curves.py')] + args, capture_output=True, text=True)
            self.assertEqual(r.returncode, 2, r.stderr)
            self.assertIn(said, r.stderr)

    def test_ends_that_meet_and_run_on_are_pointed_out(self):
        lines(self.dir, self.ring('L01', 'dome top arc', self.QUARTERS[:2], 'x | y')
              + self.ring('L02', 'dome bottom arc', self.QUARTERS[2:], 'x | y') + self.outline('L03'))
        said = self.fit()
        self.assertIn('one edge? L01 "dome top arc", L02 "dome bottom arc" run on where they meet', said)
        self.assertIn('curves.py join %s %s L01 L02 --name' % (self.dir, PHOTO), said)
        self.assertNotIn('L03 "body outline"', said.split('one edge?')[1])
        self.assertNotIn('drawn twice?', said)

    @staticmethod
    def paths(*specs):
        """Lines as fit leaves them: (id, d) or (id, d, {more attributes})."""
        out = []
        for spec in specs:
            p = ET.Element('path', {'id': spec[0], 'd': spec[1], 'data-chains': 'c1@0,0,1,1', 'data-part': 'P01',
                                    'data-side': 'left', 'data-kind': 'crease', 'data-name': 'line ' + spec[0]})
            for k, v in (spec[2] if len(spec) > 2 else {}).items():
                p.set(k, v)
            out.append(p)
        return out

    def test_what_runs_on_and_what_is_a_corner(self):
        straight = self.paths(('L01', 'M 0 0 L 50 0 L 100 0'), ('L02', 'M 210 2 L 160 1 L 108 0'),
                              ('L03', 'M 210 2 L 260 3'))
        self.assertEqual(C.run_on(straight), [['L01', 'L02', 'L03']])       # in the order they meet
        corner = self.paths(('L01', 'M 0 0 L 100 0'), ('L02', 'M 100 0 L 100 100'))
        self.assertEqual(C.run_on(corner), [])
        apart = self.paths(('L01', 'M 0 0 L 100 0'), ('L02', 'M 130 0 L 200 0'))
        self.assertEqual(C.run_on(apart), [])
        for more in ({'data-part': 'P02'}, {'data-side': 'right'}, {'data-kind': 'outline'}, {'data-status': 'false'},
                     {'data-mirror-of': 'L09'}, {'data-round': '1,1'}, {'data-name': 'line L01 — outer'}):
            with self.subTest(more=more):
                two = self.paths(('L01', 'M 0 0 L 100 0', {'data-name': 'line L01 — inner'}
                                  if 'data-name' in more else {}), ('L02', 'M 100 0 L 200 0', more))
                self.assertEqual(C.run_on(two), [])

    def test_a_line_drawn_on_another_is_pointed_out(self):
        two = self.paths(('L01', 'M 0 0 L 200 0'), ('L02', 'M 40 1 L 120 2'), ('L03', 'M 0 40 L 200 40'),
                         ('L04', 'M 0 80 L 100 80'), ('L05', 'M 60 82 L 200 82'))
        self.assertEqual(C.drawn_twice(two), [('L02', 'L01')])             # L05 lies on L04 for under 80 %
        self.assertEqual(C.drawn_twice(self.paths(('L01', 'M 0 0 L 100 0'), ('L02', 'M 100 0 L 0 1'))),
                         [('L01', 'L02')])

    def test_what_counts_as_pieces_of_one_edge(self):
        for name, base in (('flap edge - inner', 'flap edge'), ('flap edge — outer', 'flap edge'),
                           ('flap edge (middle)', 'flap edge'), ('flap edge 2nd piece', 'flap edge'),
                           ('flap edge piece 2', 'flap edge'), ('wing root inner half', 'wing root'),
                           ('cowl lip inner', 'cowl lip inner'), ('frame 2', 'frame 2'), ('gear door', 'gear door'),
                           ('wing leading edge — third piece from the tip', 'wing leading edge'),
                           ('wing leading edge, 2nd piece nearest the root', 'wing leading edge'),
                           ('wing leading edge (piece 3 from the root)', 'wing leading edge'),
                           ('door from the tip', 'door from the tip'),
                           ('actuator edge — fourteenth piece from the left', 'actuator edge'),
                           ('push rod, upper edge, right part', 'push rod, upper edge'),
                           ('hole rim — right', 'hole rim'), ('north edge', 'north edge'),
                           ('rim — tenth', 'rim'), ('deck edge — twenty-first piece from the left', 'deck edge'),
                           ('panel — north', 'panel — north'), ('frame 21st', 'frame 21st'),
                           ('duct edge — fore part', 'duct edge'), ('outline — rest', 'outline'),
                           ('harness — L13', 'harness'), ('mast — base', 'mast — base')):
            with self.subTest(name=name):
                self.assertEqual(C.base_name(name), base)

    def test_the_command_line_exits_2_on_a_problem(self):
        r = subprocess.run([sys.executable, os.path.join(HERE, 'curves.py'), 'fit', self.dir, 'none.png'],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn('PHOTO "none.png": no such picture in references/', r.stderr)

    def test_a_missing_library_exits_2(self):
        run = ('import runpy, sys; sys.modules["scipy"] = None; sys.argv = ["curves.py", "fit", "x", "y"]; '
               'runpy.run_path(%r, run_name="__main__")' % os.path.join(HERE, 'curves.py'))
        r = subprocess.run([sys.executable, '-c', run], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn('curves.py needs numpy, pillow and scipy', r.stderr)


if __name__ == '__main__':
    unittest.main()
