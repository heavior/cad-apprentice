"""Tests for photo_camera.py and trace.py fit, the camera fit (R20, D5, D6 and D7). Run from the kit folder:
uv run --no-project --with numpy --with pillow --with scipy python3 -m unittest tools/test_fit.py
They skip without numpy, pillow and scipy.
"""
import io, json, math, os, shutil, sys, tempfile, unittest
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
try:
    import numpy as np
    from PIL import Image  # noqa: F401
    from scipy import ndimage
    sys.path.insert(0, HERE)
    import photo_camera as C
    import trace as T
    sys.path.pop(0)
except ImportError:
    np = C = T = None

SIZE = (240, 160)        # the test photo's mask, W x H
SHIFT = (25, -15)        # the principal point off the picture's centre, px


def box(lo, hi):
    """The 12 triangles of a box."""
    (x0, y0, z0), (x1, y1, z1) = lo, hi
    v = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    return [[v[a], v[b], v[c]] for f in faces for a, b, c in ((f[0], f[1], f[2]), (f[0], f[2], f[3]))]


def small_model():
    """A body 200 mm long, a fin on its back and a wing on its left side only, so no view is its own mirror."""
    tris = box((-20, -100, -15), (20, 100, 15))          # the body, nose toward -y
    tris += box((-2, 50, 15), (2, 95, 60))               # the fin
    tris += box((20, -20, -3), (110, 30, 3))             # the left wing (+x)
    return np.array(tris, float)


def eye_at(points, az, el, distance):
    """The eye az, el and distance from the object's centre, and that centre."""
    lo, hi = points.min(0), points.max(0)
    c = (lo + hi) / 2
    a, e = math.radians(az), math.radians(el)
    return c + distance * np.array([math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)]), c


def up_for(eye, look, roll):
    """The picture's up: the world's up seen from the eye, turned by roll degrees."""
    fwd = (look - eye) / np.linalg.norm(look - eye)
    right = np.cross(fwd, [0, 0, 1.0])
    right /= np.linalg.norm(right)
    up = np.cross(right, fwd)
    r = math.radians(roll)
    return -right * math.sin(r) + up * math.cos(r)


def pinhole(points, eye, look, up, lens, shift=SHIFT):
    """The test's own camera: a pinhole at eye looking at look, lens the vertical angle in degrees, the
    principal point shift px off the picture's centre. Returns the filled silhouette."""
    W, H = SIZE
    eye, look, up = (np.asarray(v, float) for v in (eye, look, up))
    fwd = (look - eye) / np.linalg.norm(look - eye)
    right = np.cross(fwd, up)
    right /= np.linalg.norm(right)
    up = np.cross(right, fwd)
    f = H / 2 / math.tan(math.radians(lens) / 2)
    q = points - eye
    depth = q @ fwd
    px = f * (q @ right) / depth + (W - 1) / 2 + shift[0]
    py = -f * (q @ up) / depth + (H - 1) / 2 + shift[1]
    m = np.zeros((H, W), bool)
    ok = (px >= 0) & (px < W) & (py >= 0) & (py < H)
    m[np.round(py[ok]).astype(int), np.round(px[ok]).astype(int)] = True
    return ndimage.binary_fill_holes(ndimage.binary_closing(m, iterations=2))


def photo(points, az, el, roll, distance, lens):
    """The test photo's mask: the camera at az, el, roll and distance, looking at the object's centre."""
    eye, look = eye_at(points, az, el, distance)
    return pinhole(points, eye, look, up_for(eye, look, roll), lens)


def lens_for(distance, width_px):
    """A lens that draws the 200 mm body about width_px wide at that distance."""
    return math.degrees(2 * math.atan(SIZE[1] / 2 / (width_px * distance / 200)))


@unittest.skipIf(np is None, 'numpy, pillow and scipy are not installed')
class Fit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.points = C.sample(small_model(), 40000, seed=1)
        cls.size = float(np.ptp(cls.points, axis=0).max())

    def test_finds_the_camera_from_15_degrees_off(self):
        d = 3 * self.size
        mask = photo(self.points, 60, 20, 5, d, lens_for(d, 150))
        f = C.fit(self.points, mask, {'az': 75, 'el': 5, 'roll': -10})
        self.assertGreater(f['score'], 0.95)
        for k, want in (('az', 60), ('el', 20), ('roll', 5)):
            self.assertLess(abs(f[k] - want), 2, '%s %.2f, want %s' % (k, f[k], want))
        H = SIZE[1]
        self.assertLess(abs(f['centre'][0] * H - SHIFT[0]), 2, f['centre'])
        self.assertLess(abs(f['centre'][1] * H - SHIFT[1]), 2, f['centre'])
        self.assertEqual(f['on_bound'], [])
        self.assertEqual(C.method(f), 'fitted')

    def test_the_camera_redraws_the_fit(self):
        """camera()'s position, lens and principal point, drawn by the test's own pinhole, cover the photo as
        the fit did. The lens itself isn't compared with the photo's: the distance sits in a flat valley."""
        d = 3 * self.size
        mask = photo(self.points, 60, 20, 5, d, lens_for(d, 150))
        f = C.fit(self.points, mask, {'az': 75, 'el': 5, 'roll': -10})
        cam = C.camera(f, SIZE)
        self.assertEqual((cam['lens'], cam['centre']), (f['lens'], f['centre']))
        want = math.degrees(2 * math.atan(SIZE[1] / 2 / (f['scale'] * f['distance'])))
        self.assertLess(abs(cam['lens'] - want), 0.01)
        H = SIZE[1]
        again = pinhole(self.points, cam['position'], cam['target'], cam['up'], cam['lens'],
                        (cam['centre'][0] * H, cam['centre'][1] * H))
        self.assertGreater(C.iou(again, mask), f['score'] - 0.01)

    def test_camera_gives_a_known_pinholes_lens_and_centre(self):
        """A fit holding a known camera's numbers: its lens within 1 degree, its principal point within 2 px."""
        W, H = SIZE
        lens, d = 30.0, 500.0
        focal = H / 2 / math.tan(math.radians(lens) / 2)
        f = {'az': 0, 'el': 0, 'roll': 0, 'distance': d, 'scale': focal / d, 'eye': [0, -d, 0], 'look': [0, 0, 0],
             'x': (W - 1) / 2 + SHIFT[0], 'y': (H - 1) / 2 + SHIFT[1]}
        cam = C.camera(f, SIZE)
        self.assertLess(abs(cam['lens'] - lens), 1)
        self.assertLess(abs(cam['centre'][0] * H - SHIFT[0]), 2)
        self.assertLess(abs(cam['centre'][1] * H - SHIFT[1]), 2)

    def test_the_mirror_side_stays_within_its_bounds(self):
        d = 3 * self.size
        mask = photo(self.points, 60, 15, 0, d, lens_for(d, 150))
        f = C.fit(self.points, mask, {'az': -60, 'el': 15, 'roll': 0})
        self.assertLessEqual(abs(f['az'] + 60), 40)
        self.assertGreater(abs(f['az'] - 60), 60)

    def test_a_camera_closer_than_the_near_bound_is_on_it(self):
        d = 0.9 * self.size
        mask = photo(self.points, 45, 15, 0, d, lens_for(d, 140))
        f = C.fit(self.points, mask, {'az': 45, 'el': 15, 'roll': 0})
        self.assertEqual(f['on_bound'], ['distance'])
        self.assertLess(f['distance'], 1.05 * C.DISTANCE[0] * self.size)
        self.assertNotEqual(C.method(f), 'fitted')

    def test_a_mask_with_no_object_says_so(self):
        with self.assertRaisesRegex(C.FitError, 'nothing in it'):
            C.fit(self.points, np.zeros((SIZE[1], SIZE[0]), bool), {'az': 0, 'el': 0, 'roll': 0})

    def test_an_object_a_few_px_across_is_refused(self):
        mask = np.zeros((SIZE[1], SIZE[0]), bool)
        mask[80:86, 100:112] = True                                     # 12 px across
        with self.assertRaisesRegex(C.FitError, 'the object is 12 px across in the mask \\(240 on its long side\\), '
                                                'too small for its outline to fix a camera: crop the photo'):
            C.fit(self.points, mask, {'az': 0, 'el': 0, 'roll': 0})

    def test_a_lens_no_camera_has_is_by_eye(self):
        self.assertEqual(C.method({'score': 1.0, 'on_bound': [], 'lens': 163.6}), 'by_eye')
        self.assertEqual(C.method({'score': 1.0, 'on_bound': [], 'lens': 1.0}), 'by_eye')
        self.assertEqual(C.method({'score': 1.0, 'on_bound': [], 'lens': 40}), 'fitted')
        pts = {'by': 'points', 'error': 0.5, 'on_bound': [], 'lens': 40}
        self.assertEqual(C.method(pts), 'fitted')
        self.assertEqual(C.method(dict(pts, unsure=['lens'])), 'by_eye')

    def test_the_method_follows_the_score_and_the_bounds(self):
        f = {'score': 0.85, 'on_bound': []}
        self.assertEqual(C.method(f), 'fitted')
        self.assertEqual(C.method(f, 'wide'), 'rough')
        self.assertEqual(C.method(dict(f, on_bound=['distance'])), 'rough')
        self.assertEqual(C.method(dict(f, score=0.7)), 'rough')
        self.assertEqual(C.method(dict(f, score=0.59)), 'by_eye')
        self.assertEqual(C.method(dict(f, score=0.59, on_bound=['az'])), 'by_eye')


def room_points():
    """Points on the walls and floor of a box 1000 mm wide, 2000 long and 1000 tall, 250 mm apart, as a
    cockpit's corners and edges would be marked."""
    out = [[x, 0, z] for x in range(-500, 501, 250) for z in range(100, 1000, 250)]            # the front wall
    out += [[s * 500, y, z] for s in (-1, 1) for y in range(250, 2000, 250) for z in range(100, 1000, 250)]
    out += [[x, y, 0] for x in range(-250, 251, 250) for y in range(250, 2000, 250)]            # the floor
    return np.array(out, float)


PHOTO = (1280, 720)


def marked(mm, eye, look, roll, lens, shift=(0, 0), noise=0, seed=1, size=PHOTO):
    """The points a known camera puts in a photo of that size, those in the picture only, each with noise px of
    scatter, as cameras.json's points."""
    az, el = C.look_angles(eye, look)
    px = C.point_pixels(np.array(list(eye) + [az, el, roll, lens] + list(shift), float), mm, size, True)
    px = px + np.random.default_rng(seed).normal(0, noise, px.shape) if noise else px
    seen = (px[:, 0] > 10) & (px[:, 0] < size[0] - 10) & (px[:, 1] > 10) & (px[:, 1] < size[1] - 10)
    return [{'name': 'p%d' % i, 'px': [float(v) for v in px[i]], 'mm': [float(v) for v in mm[i]]}
            for i in np.nonzero(seen)[0]]


def turned(az, el):
    """The direction a camera at az, el looks."""
    return -C.axes(az, el, 0)[2]


@unittest.skipIf(np is None, 'numpy, pillow and scipy are not installed')
class FitPoints(unittest.TestCase):
    """The camera inside the object, from marked points (D23)."""
    EYE, LOOK = (np.array([60.0, 1700, 900]), np.array([0.0, 0, 400])) if np else (None, None)
    BY_EYE = {'eye': [260, 1550, 1000], 'look': [150, 0, 250], 'roll': 0}      # 250 mm and 6 degrees off

    def test_points_from_a_camera_inside_a_box_give_its_eye_and_direction(self):
        points = marked(room_points(), self.EYE, self.LOOK, 5, 70, noise=5)
        f = C.fit_points(points, self.BY_EYE, size=PHOTO)
        self.assertLess(np.linalg.norm(np.array(f['eye']) - self.EYE), 20, f['eye'])
        az, el = C.look_angles(self.EYE, self.LOOK)
        off = math.degrees(math.acos(min(1, turned(f['az'], f['el']) @ turned(az, el))))
        self.assertLess(off, 1, (f['az'], f['el']))
        self.assertEqual((f['by'], f['on_bound']), ('points', []))
        self.assertEqual(C.method(f), 'fitted')

    def test_five_points_are_refused(self):
        points = marked(room_points(), self.EYE, self.LOOK, 5, 70)[:5]
        with self.assertRaisesRegex(C.FitError, '5 points marked: the fit needs at least 6'):
            C.fit_points(points, self.BY_EYE, size=PHOTO)

    def test_points_on_one_face_toward_the_camera_leave_it_unsure_and_say_so(self):
        mm = np.array([[x, 0, z] for x in (-400, -200, 0, 200, 400) for z in (300, 500, 700)], float)  # the front wall
        points = marked(mm, self.EYE, self.LOOK, 5, 70, noise=1)
        f = C.fit_points(points, self.BY_EYE, size=PHOTO)
        self.assertLess(f['error'], C.POINT_FITTED)                     # the points land right...
        self.assertTrue(f['unsure'], f['spread'])                       # ...with the depth and lens free
        self.assertEqual(C.method(f), 'by_eye')
        self.assertIn('mark points nearer and farther from the camera', C.unsure_words(f))

    def test_the_fit_command_prints_what_unsure_points_leave_free(self):
        mm = np.array([[x, 0, z] for x in (-400, -200, 0, 200, 400) for z in (300, 500, 700)], float)
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        os.makedirs(os.path.join(root, 'references'))
        Image.new('RGB', PHOTO).save(os.path.join(root, 'references', 'wall.jpg'))
        entry = {'inside': True, 'by_eye': self.BY_EYE, 'points': marked(mm, self.EYE, self.LOOK, 5, 70, noise=1)}
        line = T.fit_from_points(root, 'wall.jpg', entry)
        self.assertEqual(entry['method'], 'by_eye')
        self.assertIn("by_eye, error ", line)
        self.assertIn("; the points don't fix ", line)
        self.assertIn('mark points nearer and farther from the camera', line)

    def test_points_on_one_face_tilted_to_the_camera_fix_it(self):
        # a panel 1000 by 700 mm whose face is turned 45 degrees from the camera's line of sight (D23 refused any
        # points on one plane; only a face square to the camera leaves the depth free)
        az, el = C.look_angles(self.EYE, self.LOOK)
        r, u, b = C.axes(az, el, 0)
        t = math.radians(45)
        mm = np.array([self.LOOK + x * r + z * (u * math.cos(t) + b * math.sin(t))
                       for x in (-500, -170, 170, 500) for z in (-350, 0, 350)])
        points = marked(mm, self.EYE, self.LOOK, 5, 70, noise=1)
        f = C.fit_points(points, self.BY_EYE, size=PHOTO)
        self.assertEqual(f['unsure'], [], f['spread'])
        self.assertLess(np.linalg.norm(np.array(f['eye']) - self.EYE), 0.05 * np.linalg.norm(self.EYE - self.LOOK))
        self.assertLess(abs(f['lens'] - 70), 3, f['lens'])
        self.assertEqual(C.unsure_words(f), '')

    def test_a_camera_far_off_with_a_long_lens_is_reached(self):
        # an aircraft-sized box from 25 m with a 15 degree lens, the camera by eye 2 m off: the eye's reach grows
        # with the distance (it was 500 mm) and the lens goes below the old 20 degrees
        mm = np.array([[x, y, z] for x in (-1500, 0, 1500) for y in (-3000, 0, 3000) for z in (0, 1500)], float)
        eye, look = np.array([18000.0, -16000, 5000]), np.array([0.0, 0, 750])
        points = marked(mm, eye, look, 2, 15, noise=1)
        self.assertEqual(len(points), len(mm))
        f = C.fit_points(points, {'eye': list(eye + [1500, -1000, 800]), 'look': [300, -300, 900], 'roll': 0},
                         size=PHOTO)
        self.assertLess(abs(f['lens'] - 15), 0.5, f['lens'])
        self.assertEqual((f['on_bound'], f['unsure']), ([], []))
        self.assertLess(np.linalg.norm(np.array(f['eye']) - eye), 0.02 * np.linalg.norm(eye - look))
        self.assertEqual(C.method(f), 'fitted')

    def test_a_crop_finds_its_principal_point(self):
        points = marked(room_points(), self.EYE, self.LOOK, 5, 70, shift=(60, -40))
        points = points[::len(points) // 8][:8]                        # 8 spread over the walls and floor
        f = C.fit_points(points, self.BY_EYE, size=PHOTO, crop=True)
        W, H = PHOTO
        self.assertLess(abs(f['x'] - (W - 1) / 2 - 60), 5, f['x'])
        self.assertLess(abs(f['y'] - (H - 1) / 2 + 40), 5, f['y'])
        with self.assertRaisesRegex(C.FitError, '7 points marked: the fit needs at least 8'):
            C.fit_points(points[:7], self.BY_EYE, size=PHOTO, crop=True)


if __name__ == '__main__':
    unittest.main()


def write_stl(path, tris):
    """An ASCII STL, as OpenSCAD writes."""
    with open(path, 'w') as f:
        f.write('solid toy\n')
        for t in tris:
            f.write(' facet normal 0 0 0\n  outer loop\n%s  endloop\n endfacet\n'
                    % ''.join('   vertex %g %g %g\n' % tuple(v) for v in t))
        f.write('endsolid toy\n')


SPEC = """# Spec: Toy

object: toy
builds: A1

## Airframes
- **A1 The toy, white.**
- **A2 The toy, blue.** differs: paint
- **A3 The toy's mock-up.** differs: no wing

## Parts

- id: P01
  name: body
  refs: [references/toy.jpg, references/noeye.jpg]
"""

SOURCES = """# Sources: Toy

- id: S01
  pass: 1
  kind: photo
  trust: 2
  title: Toy photos
  files: [references/toy.jpg, references/noeye.jpg, references/mockup.jpg, references/sketch.jpg, references/rig.jpg, references/cockpit.jpg]
"""

# Every field D5 has the agent write, on the photo the fit fits.
TOY = {'airframe': 'A2', 'by_eye': {'az': 75, 'el': 5, 'roll': -10}, 'pose': {}, 'pose_from': 'the parked look',
       'lens_kind': 'wide', 'crop': [0, 0, 480, 320]}
OTHERS = {'mockup.jpg': {'airframe': 'A3', 'by_eye': {'az': 75, 'el': 5, 'roll': 0}},
          'sketch.jpg': {'airframe': 'A1', 'method': 'drawing', 'view': 'side'},
          'rig.jpg': {'airframe': 'A1', 'method': 'none', 'why': 'a test rig'}}


def make_project(root, mask=True):
    """A project with the small model and a research folder: the toy photo in red on white, seen from 60, 20,
    5; the same picture under the other names."""
    pts = C.sample(small_model(), 40000)
    os.makedirs(os.path.join(root, 'research', 'references'))
    os.makedirs(os.path.join(root, 'research', 'trace'))
    write_stl(os.path.join(root, 'toy.stl'), small_model())
    with open(os.path.join(root, 'view.json'), 'w') as f:
        json.dump({'parts': [{'name': 'toy', 'stl': 'toy.stl'}]}, f)
    research = os.path.join(root, 'research')
    d = 3 * float((pts.max(0) - pts.min(0)).max())
    m = photo(pts, 60, 20, 5, d, lens_for(d, 150))
    im = np.full(m.shape + (3,), 255, np.uint8)
    im[m] = (220, 20, 20)
    im = Image.fromarray(im).resize((480, 320), Image.NEAREST)
    for name in ('toy', 'noeye', 'mockup', 'sketch', 'rig', 'cockpit'):
        im.save(os.path.join(research, 'references', name + '.jpg'), quality=95)
    config = {'mask': {'hue': [236, 16], 'min_sat': 70, 'min_val': 18}} if mask else {}
    with open(os.path.join(research, 'trace', 'config.json'), 'w') as f:
        json.dump(config, f)
    cams = dict(OTHERS, **{'toy.jpg': TOY})          # noeye.jpg has no entry: the research lists it
    # cockpit.jpg: the body's 8 corners, marked where a camera behind and over its back end puts them
    cams['cockpit.jpg'] = {'airframe': 'A1', 'inside': True, 'by_eye': {'eye': [15, 230, 70], 'look': [0, -90, 0], 'roll': 0},
                           'points': marked(np.array([(x, y, z) for x in (-20, 20) for y in (-100, 100) for z in (-15, 15)],
                                                     float), [0, 250, 60], [0, -100, 0], 0, 70, size=(480, 320))}
    with open(os.path.join(research, 'cameras.json'), 'w') as f:
        json.dump(cams, f)
    for name, text in (('spec.md', SPEC), ('sources.md', SOURCES)):
        with open(os.path.join(research, name), 'w') as f:
            f.write(text)
    return research


def run_fit(research, *photos):
    out = io.StringIO()
    argv = sys.argv
    sys.argv = ['trace.py', 'fit', research] + list(photos)
    try:
        with redirect_stdout(out):
            code = T.main()
    finally:
        sys.argv = argv
    lines = dict(line.split(': ', 1) for line in out.getvalue().splitlines())
    with open(os.path.join(research, 'cameras.json')) as f:
        return code, lines, json.load(f)


@unittest.skipIf(np is None, 'needs numpy, pillow and scipy')
class FitCommand(unittest.TestCase):
    """trace.py fit on a small project: what it writes in cameras.json and what it says of each photo."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.research = make_project(cls.tmp)
        cls.code, cls.lines, cls.cams = run_fit(cls.research)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, True)

    def test_cameras_json_keeps_every_field_and_gains_the_fit(self):
        self.assertEqual(self.code, 0, self.lines)
        toy = self.cams['toy.jpg']
        for k, v in TOY.items():
            self.assertEqual(toy[k], v, k)
        self.assertEqual(set(toy['fit']), {'az', 'el', 'roll', 'distance', 'lens', 'centre', 'x', 'y', 'scale', 'eye',
                                           'look', 'by', 'score', 'error', 'time', 'geometry', 'on_bound', 'seconds'})
        self.assertGreater(toy['fit']['score'], 0.9)
        self.assertEqual(toy['method'], 'rough')            # a wide lens is rough at best
        self.assertTrue(self.lines['toy.jpg'].startswith('rough, IoU 0.9'), self.lines['toy.jpg'])
        self.assertTrue(os.path.exists(os.path.join(self.research, 'trace', 'fit_toy.png')))
        for name, entry in OTHERS.items():
            self.assertEqual(self.cams[name], entry, name)

    def test_a_photo_with_no_camera_by_eye_is_said_not_guessed(self):
        self.assertEqual(self.lines['noeye.jpg'], 'no camera by eye yet')
        self.assertNotIn('noeye.jpg', self.cams)

    def test_another_airframe_a_drawing_and_none_are_skipped(self):
        self.assertEqual(self.lines['mockup.jpg'], "skipped: another airframe, The toy's mock-up (no wing)")
        self.assertEqual(self.lines['sketch.jpg'], 'skipped: a drawing (its view is side)')
        self.assertEqual(self.lines['rig.jpg'], 'skipped: nothing of the model in it')

    def test_a_camera_inside_is_fitted_from_its_points(self):
        cockpit = self.cams['cockpit.jpg']
        self.assertEqual((cockpit['fit']['by'], cockpit['method']), ('points', 'fitted'))
        self.assertLess(np.linalg.norm(np.array(cockpit['fit']['eye']) - [0, 250, 60]), 1)
        self.assertTrue(self.lines['cockpit.jpg'].startswith('fitted, error 0.00% of the diagonal, lens 70.0 degrees'),
                        self.lines['cockpit.jpg'])
        self.assertTrue(os.path.exists(os.path.join(self.research, 'trace', 'fit_cockpit.png')))

    def test_a_config_with_a_mask_and_no_traced_views_is_read(self):
        mask, photos = T.load_photos(self.research)
        self.assertEqual(mask['hue'], [236, 16])
        self.assertEqual(photos, {})
        with self.assertRaises(T.ConfigError):
            T.load_config(self.research)

    def test_a_photo_with_no_mask_is_refused_with_the_reason(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        research = make_project(root, mask=False)
        code, lines, cams = run_fit(research, 'toy.jpg')
        self.assertEqual(code, 2)
        self.assertEqual(lines['toy.jpg'], 'refused: ' + T.NO_MASK)
        self.assertNotIn('fit', cams['toy.jpg'])
