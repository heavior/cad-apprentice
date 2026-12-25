"""Tests for trace.py. Run from the kit folder: python3 -m unittest discover tools
They need numpy, pillow and scipy (and OpenSCAD for the model check) and skip without them:
uv run --no-project --with numpy --with pillow --with scipy python3 -m unittest tools/test_trace.py
"""
import json, os, shutil, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
try:
    import numpy as np
    from PIL import Image, ImageDraw
    import scipy  # noqa: F401
    sys.path.insert(0, HERE)
    import trace as T
    sys.path.pop(0)
except ImportError:
    np = T = None

RED = (220, 20, 20)
CONFIG = {
    'length_mm': 3000,
    'side': {'photo': 'side.png', 'nose_px': 50, 'end_px': 350, 'ground_y': 130},
    'plan': {'photo': 'plan.png', 'nose_px': 50, 'end_px': 350, 'centre_y': 100},
    'outlines': [{'name': 'WING', 'view': 'plan', 'rows': [45, 60, 5], 'x_range': [200, 300]}],
    'edges': [{'name': 'BULGE', 'x_range': [100, 140], 'step': 10}],
    'tables': {'step_mm': 100},
}


def photos(folder):
    """A red ellipse 300 px long: 60 px tall in the side photo, 80 wide in the plan, with a wing across the plan."""
    os.makedirs(os.path.join(folder, 'references'))
    for name, ry in (('side', 30), ('plan', 40)):
        im = Image.new('RGB', (400, 200), (240, 240, 240))
        d = ImageDraw.Draw(im)
        d.ellipse([50, 100 - ry, 350, 100 + ry], fill=RED)
        if name == 'plan':
            d.rectangle([220, 40, 260, 160], fill=RED)           # the wing: 120 px across
        im.save(os.path.join(folder, 'references', name + '.png'))


@unittest.skipIf(np is None, 'numpy, pillow and scipy are not installed')
class Trace(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        photos(self.tmp)
        os.makedirs(os.path.join(self.tmp, 'trace'))
        self.write_config(CONFIG)

    def write_config(self, c):
        with open(os.path.join(self.tmp, 'trace', 'config.json'), 'w') as f:
            json.dump(c, f)

    def run_tool(self, *args):
        return subprocess.run([sys.executable, os.path.join(HERE, 'trace.py'), *args], capture_output=True, text=True)

    def test_trace_gives_the_outlines_in_mm(self):
        r = self.run_tool('trace', self.tmp)
        self.assertEqual(r.returncode, 0, r.stderr)
        t = json.load(open(os.path.join(self.tmp, 'trace', 'trace.json')))
        mid = min(t['stations'], key=lambda s: abs(s[0] - 1500))
        self.assertAlmostEqual(mid[1], 600, delta=40)       # top: 60 px above the ground line, 10 mm a pixel
        self.assertAlmostEqual(mid[2], 0, delta=20)         # the ellipse rests on the ground line
        self.assertAlmostEqual(mid[3], 400, delta=40)       # half width: 40 px
        wing = t['outlines']['WING']
        self.assertEqual(len(wing), 3)       # beyond the body's 40 px, only the wing
        self.assertAlmostEqual(wing[0][1], 1700, delta=30)  # leading edge 170 px behind the nose
        self.assertAlmostEqual(wing[0][2], 2100, delta=30)
        self.assertEqual(wing[-1][0], 550)                  # row 55 px from the centreline
        self.assertTrue(t['edges']['BULGE'])
        self.assertTrue(os.path.exists(os.path.join(self.tmp, 'trace', 'mask_side.png')))
        self.assertEqual(open(os.path.join(self.tmp, 'trace', '.gitignore')).read(), '*.png\n')

    def test_a_bridge_and_a_hand_line_replace_the_trace(self):
        at = lambda t, x: min(t['stations'], key=lambda s: abs(s[0] - x))
        self.assertEqual(self.run_tool('trace', self.tmp).returncode, 0)
        t = json.load(open(os.path.join(self.tmp, 'trace', 'trace.json')))
        self.assertAlmostEqual(at(t, 1900)[3], 600, delta=40)    # the wing crosses the plan there: 60 px
        c = dict(CONFIG, bridge={'plan': [[200, 300]]})
        self.write_config(c)
        self.assertEqual(self.run_tool('trace', self.tmp).returncode, 0)
        t = json.load(open(os.path.join(self.tmp, 'trace', 'trace.json')))
        self.assertAlmostEqual(at(t, 1900)[3], 390, delta=40)    # bridged: a straight line over the wing
        c['hand'] = {'side_top': [[50, 100], [350, 100]]}      # a flat top at the middle line: 30 px above the ground
        self.write_config(c)
        r = self.run_tool('trace', self.tmp)
        self.assertIn('read by hand', r.stdout)
        t = json.load(open(os.path.join(self.tmp, 'trace', 'trace.json')))
        self.assertAlmostEqual(at(t, 1500)[1], 300, delta=20)

    def test_tables_and_check_pictures(self):
        self.assertEqual(self.run_tool('trace', self.tmp).returncode, 0)
        r = self.run_tool('tables', self.tmp)
        self.assertEqual(r.returncode, 0, r.stderr)
        text = open(os.path.join(self.tmp, 'trace', 'shape.scad')).read()
        fus = T.read_table(text, 'FUS')
        self.assertEqual(len(fus), 31)                        # every 100 mm of 3000
        self.assertEqual(len(fus[0]), 7)
        self.assertTrue(all(r[1] > r[2] for r in fus))
        self.assertEqual(len(T.read_table(text, 'WING')), 3)
        r = self.run_tool('check', self.tmp)
        self.assertEqual(r.returncode, 0, r.stderr)
        for n in ('check_side.png', 'check_plan.png'):
            self.assertTrue(os.path.exists(os.path.join(self.tmp, 'trace', n)))

    def test_straighten_keeps_the_ends_curved(self):
        rows = [[0, 100, 200], [10, 111, 212], [20, 119, 221], [30, 131, 229], [40, 300, 400]]
        out = T.straighten(rows, 0, 1)
        self.assertEqual(out[-1][1:], [300, 400])
        self.assertEqual(out[1][1] - out[0][1], out[2][1] - out[1][1])

    def test_a_missing_config_says_so(self):
        os.remove(os.path.join(self.tmp, 'trace', 'config.json'))
        r = self.run_tool('trace', self.tmp)
        self.assertEqual(r.returncode, 2)
        self.assertIn('config.json', r.stderr)

    @unittest.skipUnless(shutil.which('openscad') or os.path.exists('/Applications/OpenSCAD.app'), 'OpenSCAD is not installed')
    def test_the_model_overlay_scores_a_matching_model(self):
        self.assertEqual(self.run_tool('trace', self.tmp).returncode, 0)
        scad = os.path.join(self.tmp, 'm.scad')
        open(scad, 'w').write('scale([1500, 400, 300]) sphere(1, $fn=48);\n')
        r = self.run_tool('model', self.tmp, scad)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertIn('side:', r.stdout)
        side = float(r.stdout.split('side:')[1].split('%')[0].split()[-1])
        self.assertGreater(side, 80)
        for n in ('model_side.png', 'model_plan.png'):
            self.assertTrue(os.path.exists(os.path.join(self.tmp, 'trace', n)))


if __name__ == '__main__':
    unittest.main()


@unittest.skipIf(T is None, 'needs numpy, scipy and Pillow')
class PhotoNames(unittest.TestCase):
    """A photo named without its extension is the photo it can only mean; a wrong name says why."""

    def setUp(self):
        self.r = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.r, 'references'))
        for f in ('S03-07.jpg', 'S03-09.jpg', 'S04.jpg', 'S04.png'):
            open(os.path.join(self.r, 'references', f), 'w').close()

    def tearDown(self):
        shutil.rmtree(self.r)

    def test_a_name_without_its_extension_or_with_a_folder(self):
        self.assertEqual(T.photo_names(self.r, ['S03-07', 'references/S03-09', 'S03-09.jpg']),
                         ['S03-07.jpg', 'S03-09.jpg', 'S03-09.jpg'])

    def test_a_name_that_could_be_two_photos(self):
        with self.assertRaisesRegex(T.ConfigError, 'S04 could be S04.jpg or S04.png'):
            T.photo_names(self.r, ['S04'])

    def test_a_typo_lists_the_photos(self):
        with self.assertRaisesRegex(T.ConfigError, 'no photo called S03-7 .*the photos are S03-07.jpg'):
            T.photo_names(self.r, ['S03-7'])

    def test_match_says_so_instead_of_skipping(self):
        p = subprocess.run([sys.executable, os.path.join(HERE, 'trace.py'), 'match', self.r, 'S03-7'],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 2)
        self.assertIn('no photo called S03-7', p.stderr)
        self.assertNotIn('skipped', p.stdout)
