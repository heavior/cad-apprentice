"""Tests for curves.py. Run from the kit folder: python3 -m unittest discover tools
They need numpy, pillow and scipy and skip without them:
uv run --with numpy --with pillow --with scipy python3 -m unittest tools/test_curves.py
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


def photo(folder):
    """A red body seen from below, mirrored about y = 200: an ellipse 400 px long and 160 across, with a darker
    dome on each side of the axis, 18 px round, at (300, 160) and (300, 240), and a dark vent on one side only."""
    os.makedirs(os.path.join(folder, 'references'))
    im = Image.new('RGB', (600, 400), (235, 235, 240))
    d = ImageDraw.Draw(im)
    d.ellipse([100, 120, 500, 280], fill=(215, 40, 40))
    for y in (160, 240):
        d.ellipse([282, y - 18, 318, y + 18], fill=(150, 20, 20))
    d.rectangle([400, 150, 440, 165], fill=(60, 10, 10))
    im.save(os.path.join(folder, 'references', PHOTO))


def quiet(f, *a):
    with contextlib.redirect_stdout(io.StringIO()) as out:
        f(*a)
    return out.getvalue()


def chain_at(rec, x, y):
    """The chain with a point nearest (x, y), photo pixels."""
    best = min(rec['chains'].items(), key=lambda kv: np.hypot(*(np.array(kv[1]['pts']) - [x, y]).T).min())
    return best[0]


def lines(folder, body):
    os.makedirs(os.path.join(folder, 'lines'), exist_ok=True)
    with open(os.path.join(folder, 'lines', 'below.svg'), 'w') as f:
        f.write('<svg xmlns="http://www.w3.org/2000/svg">%s</svg>' % body)


def read_lines(folder):
    root = ET.parse(os.path.join(folder, 'lines', 'below.svg')).getroot()
    return root, {p.get('id'): p for p in root.iter(NS + 'path')}


@unittest.skipIf(np is None, 'needs numpy, pillow and scipy')
class Curves(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        photo(cls.dir)
        cls.said = quiet(C.command_edges, cls.dir, PHOTO, None, True)
        with open(os.path.join(cls.dir, 'trace', 'edges_below.json')) as f:
            cls.rec = json.load(f)
        cls.top = chain_at(cls.rec, 300, 120)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir)

    def fit(self):
        return quiet(C.command_fit, self.dir, PHOTO)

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
        lines(self.dir, '<path id="L01" data-part="P01" data-name="body outline" data-kind="outline" '
                        'data-chains="%s@150,100,450,160" data-confidence="0.9" data-why="clean edge"/>' % self.top)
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

    def test_a_round_part_and_a_mirrored_line(self):
        lines(self.dir, '<path id="L01" data-part="P03" data-name="dome rim" data-kind="crease" data-round="300,160" '
                        'data-radius="8,30" data-confidence="0.7" data-why="clean rim"/>'
                        '<path id="L02" data-part="P03" data-name="dome rim, far side" data-kind="crease?" '
                        'data-mirror-of="L01" data-confidence="0.4" data-why="a guess from its twin"/>')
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
        lines(self.dir, '<path id="L01" data-part="P01" data-kind="outline" data-chains="%s@150,100,450,160"/>'
                        '<path id="L02" data-part="P01" data-kind="outline" data-chains="%s@150,100,450,160" '
                        'data-confidence="0.8" data-why="clean"/>' % (self.top, self.top))
        with self.assertRaises(C.Problem) as e:
            self.fit()
        self.assertIn('L01: no data-confidence', str(e.exception))
        _, by = read_lines(self.dir)
        self.assertTrue(by['L02'].get('d'))

    def test_a_chain_that_folds_back_is_refused(self):
        lines(self.dir, '<path id="L01" data-part="P01" data-kind="outline" data-chains="%s" data-along="x" '
                        'data-confidence="0.8" data-why="clean"/>' % chain_at(self.rec, 300, 142))
        with self.assertRaises(C.Problem) as e:
            self.fit()
        self.assertIn('fold back along x', str(e.exception))

    def test_unsure_where_from_no_part_and_a_wrong_kind_are_refused(self):
        lines(self.dir, '<path id="L01" data-part="P01" data-kind="outline" data-confidence="0.5"/>'
                        '<path id="L02" data-kind="outline" data-chains="%s" data-confidence="0.5"/>'
                        '<path id="L03" data-part="P01" data-kind="edge" data-chains="%s" data-confidence="0.5"/>'
                        % (self.top, self.top))
        with self.assertRaises(C.Problem) as e:
            self.fit()
        said = str(e.exception)
        self.assertIn('L01: say where it comes from', said)
        self.assertIn('L02: no data-part', said)
        self.assertIn('L03: data-kind "edge"', said)

    def test_confident_with_little_under_it_needs_a_why(self):
        vent = '%s@395,145,445,155' % chain_at(self.rec, 420, 150)
        self.assertLess(self.rec['chains'][chain_at(self.rec, 420, 150)]['twin'], 0.3)    # no twin
        body = ('<path id="L01" data-part="P04" data-kind="panel" data-chains="%s" data-confidence="0.9" '
                'data-why="clean"/><path id="L02" data-part="P04" data-kind="panel" data-mirror-of="L01" '
                'data-confidence="%s"%s/>')
        lines(self.dir, body % (vent, '0.8', ''))
        with self.assertRaises(C.Problem) as e:
            self.fit()
        self.assertIn('L02: confidence 0.8 but the photo shows an edge under only 0.00 of it', str(e.exception))
        lines(self.dir, body % (vent, '0.8', ' data-why="the vent is on both sides in the side photos"'))
        self.fit()
        lines(self.dir, body % (vent, '0.3', ''))
        self.fit()
        _, by = read_lines(self.dir)
        self.assertEqual(by['L02'].get('data-support'), '0.00')

    def test_mark_keeps_a_false_line_and_records_where_one_held(self):
        lines(self.dir, '<path id="L01" data-part="P01" data-name="body outline" data-kind="outline" '
                        'data-chains="%s@150,100,450,160" data-confidence="0.9" data-why="clean"/>'
                        '<path id="L02" data-part="P01" data-kind="shadow" data-chains="%s@150,100,450,160" '
                        'data-confidence="0.6" data-why="maybe"/>' % (self.top, self.top))
        self.fit()
        quiet(C.command_mark, self.dir, PHOTO, 'L01', 'side.jpg', None, None)
        quiet(C.command_mark, self.dir, PHOTO, 'L01', 'side.jpg', None, None)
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

    def test_lines_numbered_from_another_edges_run_are_refused(self):
        lines(self.dir, '<svg/>')
        root_path = os.path.join(self.dir, 'lines', 'below.svg')
        with open(root_path, 'w') as f:
            f.write('<svg xmlns="http://www.w3.org/2000/svg" data-edges="crop 0 0 300 300 scale 4.0000"></svg>')
        with self.assertRaises(C.Problem) as e:
            self.fit()
        self.assertIn('another edges run', str(e.exception))

    def test_the_command_line_exits_2_on_a_problem(self):
        r = subprocess.run([sys.executable, os.path.join(HERE, 'curves.py'), 'fit', self.dir, 'none.png'],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn('Run curves.py edges first', r.stderr)


if __name__ == '__main__':
    unittest.main()
