"""Tests for photo_match.py and trace.py match, the model drawn from a photo's camera (R20, D7, D8, D22 and D24).
Run from the kit folder:
uv run --no-project --with numpy --with pillow --with scipy python3 -m unittest tools/test_match.py
They skip without numpy, pillow and scipy, and without OpenSCAD.
"""
import io, json, math, os, re, shutil, subprocess, sys, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(HERE)
SCAD_TOOLS = os.path.join(KIT, 'openscad', 'tools')
BOX = os.path.join(KIT, 'openscad', 'tests', 'hinged_box.scad')
try:
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    sys.path.insert(0, HERE)
    import photo_camera as C
    import photo_match as M
    import research_page as R
    import trace as T
    from test_fit import SOURCES, SPEC, write_stl
    sys.path.pop(0)
    OPENSCAD = M.openscad()
except ImportError:
    np = OPENSCAD = None


def box(lo, hi):
    """The 12 triangles of a box."""
    (x0, y0, z0), (x1, y1, z1) = lo, hi
    v = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    return [[v[a], v[b], v[c]] for f in faces for a, b, c in ((f[0], f[1], f[2]), (f[0], f[2], f[3]))]


def cube(c, s):
    return box(np.array(c) - s / 2, np.array(c) + s / 2)


def blobs(path):
    """The centres of the drawn things in a match (anything not white), largest first."""
    a = np.asarray(Image.open(path).convert('RGB')).astype(int)
    lab, n = ndimage.label((a < 235).any(2))
    cs = ndimage.center_of_mass(np.ones(lab.shape), lab, range(1, n + 1))
    return [(x, y) for y, x in cs]


def camera(size, az, el, roll, eye, lens, shift):
    """A camera as camera_of() gives one: shift the principal point px off the picture's centre."""
    r, u, b = C.axes(az, el, roll)
    return {'position': list(eye), 'right': list(r), 'up': list(u), 'back': list(b), 'lens': lens,
            'centre': [shift[0] / size[1], shift[1] / size[1]], 'size': list(size)}


def entry(stl, **k):
    return dict({'stl': stl, 'key': os.path.basename(stl), 'part': 'p', 'color': 'red', 'alpha': 1.0,
                 'name': os.path.basename(stl), 'matrix': None}, **k)


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    old = sys.argv
    sys.argv = ['trace.py'] + list(argv)
    try:
        with redirect_stdout(out), redirect_stderr(err):
            code = T.main()
    finally:
        sys.argv = old
    return code, out.getvalue(), err.getvalue()


def need():
    return unittest.skipIf(np is None or OPENSCAD is None, 'needs numpy, pillow, scipy and OpenSCAD')


@need()
class Projection(unittest.TestCase):
    """D7: markers placed in the test land within 2 px of where photo_camera puts them."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, True)

    def markers(self, size, cam):
        """Five small cubes at chosen px and depths, back from the camera; their px by photo_camera."""
        W, H = size
        r, u, b = (np.array(cam[k]) for k in ('right', 'up', 'back'))
        f = H / 2 / math.tan(math.radians(cam['lens'] / 2))
        cx, cy = (W - 1) / 2 + cam['centre'][0] * H, (H - 1) / 2 + cam['centre'][1] * H
        tris, pts = [], []
        # not symmetric about either axis or the centre: a match drawn mirrored, flipped or turned misses
        for (fx, fy), d in zip(((0.5, 0.5), (0.2, 0.25), (0.7, 0.2), (0.25, 0.75), (0.8, 0.7)),
                               (300, 450, 600, 350, 500)):
            x, y = fx * W, fy * H
            p = np.array(cam['position']) + d * ((x - cx) / f * r - (y - cy) / f * u - b)
            tris += cube(p, 5 * d / f)
            pts.append(p)
        return np.array(tris), np.array(pts)

    def test_markers_land_where_photo_camera_puts_them(self):
        for size in ((400, 300), (300, 400)):
            for lens in (22.5, 40, 70, 100):
                for roll in (0, 15):
                    for shift in ((0, 0), (60, 60)):
                        az, el = 30, 20
                        eye = 1000 * np.array(C.axes(az, el, 0)[2])
                        cam = camera(size, az, el, roll, eye, lens, shift)
                        tris, pts = self.markers(size, cam)
                        stl = os.path.join(self.tmp, 'm.stl')
                        write_stl(stl, tris)
                        png = os.path.join(self.tmp, 'm.png')
                        M.render([entry(stl)], cam, size, png, long=max(size))
                        want = C.point_pixels(np.r_[eye, az, el, roll, lens, shift], pts, size, True)
                        got = blobs(png)
                        what = 'at %s, lens %s, roll %s, shift %s' % (size, lens, roll, shift)
                        self.assertEqual(len(got), 5, what)
                        for w in want:
                            miss = min(math.dist(w, g) for g in got)
                            self.assertLess(miss, 2, what)


@unittest.skipIf(np is None, 'needs numpy, pillow and scipy')
class DrawingSides(unittest.TestCase):
    """A drawing's view is drawn from its own side (model: forward -y, left +x, up +z): a match from the
    other side would show each part mirrored."""

    def test_each_view_looks_from_its_side_nose_left(self):
        want = {  # right, up, back (back points from the model to the eye)
            'side': ((0, 1, 0), (0, 0, 1), (1, 0, 0)),      # from the left, the nose (-y) to the left
            'top': ((0, 1, 0), (-1, 0, 0), (0, 0, 1)),      # from above, the nose to the left
            'front': ((1, 0, 0), (0, 0, 1), (0, -1, 0)),    # from ahead: the left wing on the picture's right
            'rear': ((-1, 0, 0), (0, 0, 1), (0, 1, 0)),     # from behind: the left wing on the left
        }
        for name, axes in want.items():
            for got, w in zip(M.view_axes(name), axes):
                np.testing.assert_allclose(got, w, atol=1e-9, err_msg=name)


@need()
class Clipping(unittest.TestCase):
    """D24: OpenSCAD's clip planes hold the model in view, or the match says why not."""

    def test_a_camera_inside_a_closed_box_draws_the_face_300_mm_ahead(self):
        with tempfile.TemporaryDirectory() as tmp:
            walls, face = [], box((-500, -510, -500), (500, -500, 500))           # the face, red
            for lo, hi in (((-510, -510, -510), (-500, 510, 510)), ((500, -510, -510), (510, 510, 510)),
                           ((-510, 500, -510), (510, 510, 510)), ((-510, -510, -510), (510, 510, -500)),
                           ((-510, -510, 500), (510, 510, 510))):
                walls += box(lo, hi)
            write_stl(os.path.join(tmp, 'walls.stl'), walls)
            write_stl(os.path.join(tmp, 'face.stl'), face)
            r, u, b = C.axes(180, 0, 0)                                            # looking at -y
            cam = {'position': [0, -200, 0], 'right': list(r), 'up': list(u), 'back': list(b), 'lens': 70,
                   'centre': [0, 0]}
            png = os.path.join(tmp, 'm.png')
            M.render([entry(os.path.join(tmp, 'walls.stl'), color='white'), entry(os.path.join(tmp, 'face.stl'))],
                     cam, (400, 300), png, long=400)
            a = np.asarray(Image.open(png).convert('RGB')).astype(int)
            red = (a[..., 0] > a[..., 1] + 60)
            self.assertGreater(red.mean(), 0.99)

    def test_a_camera_that_cant_hold_both_clip_planes_stops_with_the_reason(self):
        r, u, b = C.axes(0, 0, 0)
        cam = {'position': [0, -10, 0], 'right': list(r), 'up': list(u), 'back': list(b), 'lens': 40,
               'centre': [0, 0], 'size': [400, 300]}
        pts = np.array([[0, -9, 0], [0, 10000, 0]], float)      # 1 mm and 10 m ahead
        with self.assertRaises(M.MatchError) as e:
            M.perspective(cam, pts)
        self.assertIn('the model in view runs from 1 mm to 10010 mm from the camera, more than 500 times farther, '
                      'and OpenSCAD clips one end or the other', str(e.exception))
        with self.assertRaises(M.MatchError) as e:
            M.perspective(cam, np.array([[0, -20, 0]], float))
        self.assertEqual(str(e.exception), 'nothing of the model is in view of this camera')


def hinged(root, rebuild=False):
    """The kit's hinged box as a project, its lid open 40 degrees by default; view.json by scad_run.py live."""
    os.makedirs(root)
    with open(BOX) as f:
        text = f.read().replace('lid_angle = 0; // [0:110]', 'lid_angle = 40; // [0:110]', 1)
    design = os.path.join(root, 'hinged_box.scad')
    with open(design, 'w') as f:
        f.write(text)
    r = subprocess.run([sys.executable, os.path.join(SCAD_TOOLS, 'scad_run.py'), design, 'live', '--quiet'],
                       capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stdout + r.stderr
    vj = os.path.join(root, 'view.json')
    with open(vj) as f:
        view = json.load(f)
    view['drivers']['lid_angle']['rebuild'] = rebuild
    with open(vj, 'w') as f:
        json.dump(view, f)
    research = os.path.join(root, 'research')
    os.makedirs(os.path.join(research, 'references'))
    Image.new('RGB', (400, 300), 'white').save(os.path.join(research, 'references', 'box.png'))
    return research


# The hinged box from the left and a little above, the lid's hinge at the back.
BOX_CAMERA = {'method': 'by_eye', 'by_eye': {'eye': [-200, -60, 120], 'look': [30, 20, 30], 'roll': 0, 'lens': 30}}


@need()
class Poses(unittest.TestCase):
    """D22: a pose drawn without a build, by part_pose() on view.json's table, and with one, kept in
    out/poses/<hash>/."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.plain = hinged(os.path.join(cls.tmp, 'plain'))
        cls.built = hinged(os.path.join(cls.tmp, 'built'), rebuild=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, True)

    def draw(self, research, pose, name):
        cams = {'box.png': dict(BOX_CAMERA, pose=pose)}
        with open(os.path.join(research, 'cameras.json'), 'w') as f:
            json.dump(cams, f)
        d = M.match(research, 'box.png', cams['box.png'], log=lambda *a: None)
        png = os.path.join(self.tmp, name + '.png')
        shutil.copy(os.path.join(research, 'renders', 'match', 'box.png'), png)
        return d, png

    def test_the_lid_at_60_by_part_pose_and_by_a_build_are_the_same_picture(self):
        a, pa = self.draw(self.plain, {'lid_angle': 60}, 'plain60')
        b, pb = self.draw(self.built, {'lid_angle': 60}, 'built60')
        self.assertNotIn('pose_hash', a)
        self.assertRegex(b['pose_hash'], '^[0-9a-f]{16}$')
        self.assertLess(M.change(pa, pb), M.TOLERANCE)
        _, p40 = self.draw(self.plain, {'lid_angle': 40}, 'plain40')
        self.assertGreater(M.change(pa, p40), M.TOLERANCE)

    def test_at_the_defaults_the_lid_stands_at_its_default_not_the_zero_pose(self):
        _, defaults = self.draw(self.plain, {}, 'defaults')
        _, forty = self.draw(self.plain, {'lid_angle': 40}, 'forty')
        _, zero = self.draw(self.plain, {'lid_angle': 0}, 'zero')
        self.assertEqual(M.change(defaults, forty), 0)
        self.assertGreater(M.change(defaults, zero), M.TOLERANCE)

    def test_a_build_is_kept_reused_cleaned_and_its_hash_makes_the_match_stale(self):
        root = os.path.dirname(self.built)
        poses = os.path.join(root, 'out', 'poses')
        first, _ = self.draw(self.built, {'lid_angle': 80}, 'b80')
        self.assertGreater(first['built'], 0)
        again, _ = self.draw(self.built, {'lid_angle': 80}, 'b80again')
        self.assertEqual(again['built'], 0)                       # reused from out/poses/<hash>/
        self.assertEqual(again['pose_hash'], first['pose_hash'])
        cam = dict(BOX_CAMERA, pose={'lid_angle': 80})
        self.assertFalse(R.match_of(self.built, 'box.png', cam)['stale'])
        # A fix to the design gives the same values another hash: the match is stale.
        design = os.path.join(root, 'hinged_box.scad')
        with open(design) as f:
            text = f.read()
        with open(design, 'a') as f:
            f.write('\n// a fix\n')
        self.assertTrue(R.match_of(self.built, 'box.png', cam)['stale'])
        with open(design, 'w') as f:
            f.write(text)
        self.assertFalse(R.match_of(self.built, 'box.png', cam)['stale'])
        # A pose no photo uses is removed; a folder that isn't a build is left alone.
        os.makedirs(os.path.join(poses, 'notes'))
        with redirect_stdout(io.StringIO()):
            T.clean_poses(root, {'box.png': cam})
        self.assertIn(first['pose_hash'], os.listdir(poses))
        with redirect_stdout(io.StringIO()) as out:
            T.clean_poses(root, {'box.png': dict(BOX_CAMERA, pose={'lid_angle': 70})})
        self.assertEqual(sorted(os.listdir(poses)), ['notes'])
        self.assertIn('removed 1 pose build no photo uses now', out.getvalue())

    def test_a_build_that_failed_isnt_tried_again_in_the_same_run(self):
        root = os.path.dirname(self.built)
        design = os.path.join(root, 'hinged_box.scad')
        runs = []

        def fails(*a, **k):
            runs.append(a)
            return subprocess.CompletedProcess(a, 1, '', 'ERROR: the build broke')
        with mock.patch.object(M.subprocess, 'run', fails):
            for _ in range(2):
                with self.assertRaisesRegex(M.MatchError, 'the build at lid_angle 33 failed: ERROR: the build broke'):
                    M.build_pose(root, design, {'lid_angle': 33}, log=lambda *a: None)
        self.assertEqual(len(runs), 1)


def long_model(root, move=0):
    """A body 7 m long and a fin on it, moved move mm back: a 7 m aircraft's scale in a 1600 px match."""
    write_stl(os.path.join(root, 'body.stl'), box((-400, -3500, 0), (400, 3500, 900)))
    write_stl(os.path.join(root, 'fin.stl'), box((-40, 2500, 900), (40, 3300, 2200)))
    return [entry(os.path.join(root, 'body.stl'), color='white'),
            entry(os.path.join(root, 'fin.stl'), matrix=[[1, 0, 0, 0], [0, 1, 0, move], [0, 0, 1, 0], [0, 0, 0, 1]])]


# The 7 m body from its left, about 0.23 px/mm in a 1600 x 1067 px match.
CLOSE = {'method': 'by_eye', 'by_eye': {'eye': [-8700, 0, 1100], 'look': [0, 0, 1100], 'lens': 30}}


@need()
class Carried(unittest.TestCase):
    """D8's compare, at a 7 m aircraft's scale (about 0.23 px/mm): what can't be seen and what can."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cam = M.camera_of(CLOSE, (1600, 1067))
        cls.pngs = {}
        for name, move in (('again', 0), (0, 0), (5, 5), (10, 10), (15, 15), (20, 20)):
            png = os.path.join(cls.tmp, '%s.png' % name)
            M.render(long_model(cls.tmp, move), cam, (1600, 1067), png)
            cls.pngs[name] = png

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, True)

    def test_scale_is_srs(self):
        a = np.asarray(Image.open(self.pngs[0]).convert('RGB')).astype(int)
        xs = np.nonzero((a < 235).any(2).any(0))[0]
        self.assertAlmostEqual((xs.max() - xs.min()) / 7000, 0.23, delta=0.03)

    def test_an_unchanged_model_is_under_the_tolerance(self):
        self.assertLess(M.change(self.pngs[0], self.pngs['again']), M.TOLERANCE)

    def test_a_20_mm_move_is_over_it_and_a_5_mm_one_under(self):
        p = self.pngs
        self.assertGreater(M.change(p[0], p[20]), M.TOLERANCE)
        self.assertLess(M.change(p[0], p[5]), M.TOLERANCE)

    def test_three_5_mm_moves_each_under_it_go_over_it_against_the_checked_render(self):
        p = self.pngs
        for a, b in ((0, 5), (5, 10), (10, 15)):
            self.assertLess(M.change(p[a], p[b]), M.TOLERANCE)
        self.assertGreater(M.change(p[0], p[15]), M.TOLERANCE)

    def test_a_one_px_line_is_one_px_thick_and_a_band_its_width(self):
        a = np.full((50, 80, 3), 255, np.uint8)
        b = a.copy()
        b[20, 5:75] = 0
        self.assertEqual(M.change(a, b), 1)
        b[20:24, 5:75] = 0
        self.assertEqual(M.change(a, b), 4)
        self.assertEqual(M.change(a, a), 0)


def research_with(root, cams, photo_size=(400, 300)):
    """A research folder in a project of the toy body and fin, its photos white pictures."""
    os.makedirs(os.path.join(root, 'research', 'references'))
    entries = long_model(root)
    with open(os.path.join(root, 'view.json'), 'w') as f:
        json.dump({'parts': [{'name': 'body', 'stl': 'body.stl', 'color': 'white'},
                             {'name': 'fin', 'stl': 'fin.stl', 'color': 'red'}]}, f)
    research = os.path.join(root, 'research')
    for name in cams:
        Image.new('RGB', photo_size, (200, 220, 240)).save(os.path.join(research, 'references', name))
    with open(os.path.join(research, 'cameras.json'), 'w') as f:
        json.dump(cams, f)
    return research, entries


SIDE = {'method': 'by_eye', 'by_eye': {'eye': [-14000, 0, 1100], 'look': [0, 0, 1100], 'lens': 30}}


@need()
class NoOpenSCAD(unittest.TestCase):

    def test_match_stops_with_d24s_words_and_the_page_says_not_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            research, _ = research_with(tmp, {'side.png': SIDE})
            with mock.patch.object(M._kit()[0], 'binary', side_effect=SystemExit('OpenSCAD not found. Install it')):
                code, out, err = run('match', research)
            self.assertEqual(code, 2)
            self.assertEqual(err.strip(), "OpenSCAD isn't installed: the photo checks (rule DESIGN-40) need it; "
                                          "SETUP.md says how to install it")
            self.assertTrue(os.path.exists(os.path.join(research, 'renders', 'match', 'no-openscad.json')))
            self.assertEqual(R.check_line(SIDE, None, None, False, True)[0], "Not checked: OpenSCAD isn't installed.")
            code, out, err = run('match', research)                  # found again: the record goes
            self.assertEqual(code, 0, out + err)
            self.assertFalse(os.path.exists(os.path.join(research, 'renders', 'match', 'no-openscad.json')))


@need()
class Files(unittest.TestCase):
    """D24's files: written whole, never through a link, the pictures for the verdict at their sizes."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.research, _ = research_with(cls.tmp, {
            'side.png': SIDE, 'tall.png': SIDE,
            'plan.png': {'method': 'drawing', 'view': {'name': 'side', 'mm_per_px': 20, 'origin_px': [200, 250]}},
            'mock.png': dict(SIDE, airframe='A3'), 'rig.png': {'method': 'none', 'why': 'a test rig'}})
        Image.new('RGB', (300, 400), 'white').save(os.path.join(cls.research, 'references', 'tall.png'))
        for name, text in (('spec.md', SPEC), ('sources.md', SOURCES)):
            with open(os.path.join(cls.research, name), 'w') as f:
                f.write(text)
        cls.code, cls.out, cls.err = run('match', cls.research)
        cls.lines = dict(x.split(': ', 1) for x in cls.out.splitlines() if ': ' in x)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, True)

    def test_each_photo_gets_its_line_and_files(self):
        self.assertEqual(self.code, 0, self.out + self.err)
        self.assertRegex(self.lines['side.png'], r'^the defaults, \d+\.\d s, drawn$')
        self.assertEqual(self.lines['mock.png'], "skipped: another airframe, The toy's mock-up (no wing)")
        self.assertEqual(self.lines['rig.png'], 'skipped: nothing of the model in it')
        folder = os.path.join(self.research, 'renders', 'match')
        with open(os.path.join(folder, 'side.json')) as f:
            data = json.load(f)
        self.assertEqual(data['camera'], SIDE)
        self.assertEqual(data['pose'], {})
        self.assertEqual(sorted(data['stls']), ['body.stl', 'fin.stl'])
        self.assertNotIn('pose_hash', data)
        self.assertFalse(R.match_of(self.research, 'side.png', SIDE)['stale'])
        self.assertEqual(Image.open(os.path.join(folder, 'side.png')).size, (1600, 1200))
        self.assertEqual(Image.open(os.path.join(folder, 'tall.png')).size, (1200, 1600))

    def test_no_temporary_file_is_left(self):
        for d in ('renders/match', 'trace'):
            left = [f for f in os.listdir(os.path.join(self.research, d)) if 'tmp' in f]
            self.assertEqual(left, [], d)

    def test_a_second_run_draws_only_the_stale(self):
        code, out, _ = run('match', self.research)
        self.assertEqual(code, 0)
        self.assertIn('3 more photos with a match that is up to date', out)
        self.assertNotIn('drawn', out)

    def test_the_pair_and_the_overlay_are_at_most_1568_px(self):
        t = os.path.join(self.research, 'trace')
        self.assertEqual(Image.open(os.path.join(t, 'pair_side.png')).size, (1568, 588))
        self.assertEqual(Image.open(os.path.join(t, 'pair_tall.png')).size, (1568, 1045))
        self.assertEqual(max(Image.open(os.path.join(t, 'over_side.png')).size), 1568)
        self.assertEqual(Image.open(os.path.join(t, 'over_side.png')).size, (1568, 1176))
        with open(os.path.join(t, '.gitignore')) as f:
            self.assertEqual(f.read(), '*.png\n')

    def test_crop_writes_the_box(self):
        code, out, _ = run('match', self.research, '--crop', 'side.png', '100', '50', '300', '150')
        self.assertEqual(code, 0, out)
        im = Image.open(os.path.join(self.research, 'trace', 'pair_side_crop.png'))
        self.assertEqual(im.size, (1568, 392))
        code, out, _ = run('match', self.research, '--crop', 'side.png', '100', '50', '500', '150')
        self.assertEqual(code, 2)
        self.assertIn("the box [100, 50, 500, 150] isn't inside the photo (400 x 300 px)", out)

    def test_a_drawing_is_drawn_orthographic_at_its_views_scale(self):
        # side view: the body from 3500 mm behind to 3500 ahead, at 20 mm a px, the origin at 200, 250
        a = np.asarray(Image.open(os.path.join(self.research, 'renders', 'match', 'plan.png')).convert('RGB'))
        s = 1600 / 400
        ys, xs = np.nonzero((a.astype(int) < 235).any(2))
        self.assertAlmostEqual(xs.min() / s, 200 - 175, delta=1)
        self.assertAlmostEqual(xs.max() / s, 200 + 175, delta=1)
        self.assertAlmostEqual(ys.max() / s, 250, delta=1)
        self.assertAlmostEqual(ys.min() / s, 250 - 110, delta=1)
        with open(os.path.join(self.research, 'renders', 'match', 'plan.json')) as f:
            self.assertEqual(json.load(f)['drawn']['view']['name'], 'side')

    def test_renders_match_as_a_link_out_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            research, _ = research_with(os.path.join(tmp, 'p'), {'side.png': SIDE})
            os.makedirs(os.path.join(research, 'renders'))
            os.symlink(tmp, os.path.join(research, 'renders', 'match'))
            code, out, _ = run('match', research)
            self.assertEqual(code, 2)
            self.assertIn('side.png: refused: renders/match links out of the research folder, so nothing is written '
                          'there', out)
            self.assertEqual(sorted(os.listdir(tmp)), ['p'])

    def test_a_match_picture_that_is_a_link_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            research, _ = research_with(os.path.join(tmp, 'p'), {'side.png': SIDE})
            os.makedirs(os.path.join(research, 'renders', 'match'))
            theirs = os.path.join(tmp, 'theirs.png')
            with open(theirs, 'wb') as f:
                f.write(b'their picture')
            os.symlink(theirs, os.path.join(research, 'renders', 'match', 'side.png'))
            code, out, _ = run('match', research)
            self.assertEqual(code, 2)
            self.assertIn("side.png: refused: renders/match/side.png isn't in the research folder, so nothing is "
                          "written there", out)
            with open(theirs, 'rb') as f:
                self.assertEqual(f.read(), b'their picture')
            self.assertTrue(os.path.islink(os.path.join(research, 'renders', 'match', 'side.png')))
            self.assertEqual(sorted(os.listdir(tmp)), ['p', 'theirs.png'])


@need()
class Groups(unittest.TestCase):
    def test_a_part_in_a_group_of_parts_poses_by_its_own_name(self):
        # A design's groups (view.json "group": true) hold parts; a part's colors are pieces of it.
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        view = {'parts': [{'name': 'box', 'children': [{'name': 'white', 'stl': 'stl/box_white.stl'}]},
                          {'name': 'front', 'group': True, 'children': [
                              {'name': 'drawer', 'stl': 'stl/drawer.stl'},
                              {'name': 'door', 'children': [{'name': 'red', 'stl': 'stl/door_red.stl'}]}]}]}
        with open(os.path.join(tmp, 'view.json'), 'w') as f:
            json.dump(view, f)
        want = ['box', 'drawer', 'door']
        self.assertEqual([e['part'] for e in M.view_entries(tmp)[0]], want)
        self.assertEqual([p for _, p in C.model_files(tmp)[0]], want)


@need()
class PosesOutOfTheProject(unittest.TestCase):
    """D22: out/poses/ or out/ as a link out of the project: no build is kept there."""

    def test_poses_or_out_as_a_link_out_is_refused(self):
        for link in ('out', os.path.join('out', 'poses')):
            with tempfile.TemporaryDirectory() as tmp:
                root, away = os.path.join(tmp, 'p'), os.path.join(tmp, 'away')
                os.makedirs(os.path.join(root, 'out'))
                os.makedirs(away)
                design = os.path.join(root, 'hinged_box.scad')
                shutil.copy(BOX, design)
                if link == 'out':
                    os.rmdir(os.path.join(root, 'out'))
                os.symlink(away, os.path.join(root, link))
                runs = []

                def build(*a, **k):
                    runs.append(a)
                    return subprocess.CompletedProcess(a, 1, '', 'ERROR: no build here')
                with mock.patch.object(M.subprocess, 'run', build):
                    with self.assertRaisesRegex(M.MatchError, re.escape(
                            '%s links out of the project, so no build is kept there' % M.POSES)):
                        M.build_pose(root, design, {'lid_angle': 33}, log=lambda *a: None)
                self.assertEqual(runs, [], link)
                self.assertEqual(os.listdir(away), [], link)


@need()
class Stamp(unittest.TestCase):
    """A match's time names the picture a check was made on, so two draws never share one (audit 4)."""

    def test_two_draws_in_a_row_have_two_times(self):
        with tempfile.TemporaryDirectory() as tmp:
            research, _ = research_with(tmp, {'side.png': SIDE})
            times = []
            for _ in range(2):
                code, out, err = run('match', research, 'side.png')
                self.assertEqual(code, 0, out + err)
                with open(os.path.join(research, 'renders', 'match', 'side.json')) as f:
                    times.append(json.load(f)['time'])
            self.assertRegex(times[0], r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{6}$')     # to the microsecond
            self.assertNotEqual(times[0], times[1])
            code, out, err = run('verdict', research, 'side.png')
            self.assertIn('Match drawn %s.' % times[1][:19].replace('T', ' '), out)    # shown to the second


@unittest.skipIf(np is None, 'needs numpy, pillow and scipy')
class PoseDefaults(unittest.TestCase):
    """D22: a pose key written at its default is the key left out, so it builds and draws nothing new."""

    VIEW = {'params': {'canopy_angle': 0, 'gear_down': True, 'paint': 'white', 'door': {'value': 80}},
            'moving': {'lid': {'joint': 'hinge'}}, 'joints': [],
            'drivers': {'lid_angle': {'value': 40, 'min': 0, 'max': 110}}}

    def test_keys_at_their_defaults_drop_out(self):
        pose = {'canopy_angle': 0.0, 'gear_down': True, 'paint': 'white', 'door': 80, 'lid_angle': 40}
        self.assertEqual(M.normal_pose(self.VIEW, pose), {})
        self.assertEqual(M.normal_pose(self.VIEW, {'canopy_angle': 90, 'gear_down': 1, 'lid_angle': 60}),
                         {'canopy_angle': 90, 'gear_down': 1, 'lid_angle': 60})    # 1 isn't true
        self.assertEqual(M.normal_pose({}, {'canopy_angle': 0}), {'canopy_angle': 0})
        self.assertEqual(M.normal_pose(self.VIEW, None), {})

    def test_a_key_at_its_default_needs_no_build(self):
        self.assertFalse(M.needs_build(self.VIEW, {'canopy_angle': 0, 'lid_angle': 40}))
        self.assertTrue(M.needs_build(self.VIEW, {'canopy_angle': 0, 'paint': 'red'}))
        self.assertFalse(M.needs_build(self.VIEW, {'lid_angle': 70}))     # a driver: part_pose moves it

    def test_the_check_isnt_new_when_a_default_is_written_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, 'view.json'), 'w') as f:
                json.dump(self.VIEW, f)
            self.assertTrue(T.same_pose(tmp, {}, {'canopy_angle': 0, 'lid_angle': 40.0}))
            self.assertFalse(T.same_pose(tmp, {}, {'canopy_angle': 10}))


@need()
class PoseDefaultsBuilt(unittest.TestCase):
    """D22 with OpenSCAD: a pose with a default written out reuses the build of the same pose without it."""

    def test_one_build_for_a_pose_with_and_without_its_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            research = hinged(os.path.join(tmp, 'p'), rebuild=True)
            root = os.path.dirname(research)
            plain = dict(BOX_CAMERA, pose={'lid_angle': 80})
            spelt = dict(BOX_CAMERA, pose={'lid_angle': 80, 'knob_angle': 0, 'drawer_slide': 0.0})
            log = lambda *a: None
            first = M.match(research, 'box.png', plain, log=log)
            self.assertGreater(first['built'], 0)
            again = M.match(research, 'box.png', spelt, log=log)
            self.assertEqual(again['built'], 0)                    # the same build, not a second one
            self.assertEqual(again['pose'], spelt['pose'])         # the match keeps the pose as written
            self.assertFalse(R.match_of(research, 'box.png', spelt)['stale'])
            poses = os.path.join(root, 'out', 'poses')
            self.assertEqual(len(os.listdir(poses)), 1)
            with redirect_stdout(io.StringIO()):
                T.clean_poses(root, {'box.png': spelt})
            self.assertEqual(len(os.listdir(poses)), 1)            # the photo still uses it
            # the defaults alone: no build at all
            d = M.match(research, 'box.png', dict(BOX_CAMERA, pose={'lid_angle': 40, 'knob_angle': 0}), log=log)
            self.assertNotIn('pose_hash', d)
            self.assertEqual(d['built'], 0)


@need()
class ByEyeAngles(unittest.TestCase):
    """D5, D24: a camera by eye written as az, el and roll is drawn as the fit starts: looking at the middle of
    the model's box from 2.366 times its largest size, or from its distance."""

    def test_az_and_el_are_drawn_from_the_middle_of_the_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            cam = {'method': 'by_eye', 'by_eye': {'az': 90, 'el': 0, 'roll': 0}}
            research, _ = research_with(tmp, {'side.png': cam, 'far.png': dict(cam, by_eye=dict(cam['by_eye'],
                                                                                                distance=20000))})
            code, out, err = run('match', research)
            self.assertEqual(code, 0, out + err)
            self.assertIn('side.png: the defaults', out)
            folder = os.path.join(research, 'renders', 'match')
            with open(os.path.join(folder, 'side.json')) as f:
                drawn = json.load(f)['drawn']
            # the body and fin: x -400..400, y -3500..3500, z 0..2200; az 90 is the left side, +x
            self.assertEqual(drawn['target'], [0.0, 0.0, 1100.0])
            self.assertAlmostEqual(drawn['position'][0], 2.366 * 7000, delta=1)
            self.assertAlmostEqual(drawn['position'][1], 0, delta=1)
            self.assertAlmostEqual(drawn['position'][2], 1100, delta=1)
            self.assertEqual(drawn['lens'], M.LENS)
            with open(os.path.join(folder, 'far.json')) as f:
                self.assertAlmostEqual(json.load(f)['drawn']['position'][0], 20000, delta=1)
            # the model is in the picture: something drawn near its middle
            a = np.asarray(Image.open(os.path.join(folder, 'side.png')).convert('RGB')).astype(int)
            ys, xs = np.nonzero((a < 235).any(2))
            self.assertAlmostEqual(xs.mean() / a.shape[1], 0.5, delta=0.1)

    def test_what_a_camera_by_eye_is_missing_is_said_in_plain_words(self):
        size = (1600, 1200)
        for by_eye, words in (({}, 'give by_eye its az and el (from outside), or an eye and a look (from inside)'),
                              ({'el': 10}, 'by_eye needs both az and el'),
                              ({'az': 'left', 'el': 0}, "by_eye's az is an angle in degrees, not 'left'"),
                              ({'az': 90, 'el': 0, 'distance': -5}, "by_eye's distance is the camera's distance")):
            with self.assertRaisesRegex(M.MatchError, re.escape(words)):
                M.camera_of({'method': 'by_eye', 'by_eye': by_eye}, size)
        self.assertIsNone(M.camera_of({'method': 'by_eye', 'by_eye': {'az': 90, 'el': 0}}, size))


if __name__ == '__main__':
    unittest.main()
