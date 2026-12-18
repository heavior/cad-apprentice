"""Tests for photo_camera.py, the camera fit (R20, D6 and D7). Run from the kit folder:
uv run --with numpy --with pillow --with scipy python3 -m unittest tools/test_fit.py
They skip without numpy, pillow and scipy.
"""
import math, os, sys, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
try:
    import numpy as np
    from PIL import Image  # noqa: F401
    from scipy import ndimage
    sys.path.insert(0, HERE)
    import photo_camera as C
    sys.path.pop(0)
except ImportError:
    np = None

SIZE = (240, 160)        # the test photo's mask, W x H
SHIFT = (25, -15)        # the principal point off the picture's centre, px


def box(lo, hi):
    """The 12 triangles of a box."""
    (x0, y0, z0), (x1, y1, z1) = lo, hi
    v = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    return [[v[a], v[b], v[c]] for f in faces for a, b, c in ((f[0], f[1], f[2]), (f[0], f[2], f[3]))]


def test_model():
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
        cls.points = C.sample(test_model(), 40000, seed=1)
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

    def test_the_method_follows_the_score_and_the_bounds(self):
        f = {'score': 0.85, 'on_bound': []}
        self.assertEqual(C.method(f), 'fitted')
        self.assertEqual(C.method(f, 'wide'), 'rough')
        self.assertEqual(C.method(dict(f, on_bound=['distance'])), 'rough')
        self.assertEqual(C.method(dict(f, score=0.7)), 'rough')
        self.assertEqual(C.method(dict(f, score=0.59)), 'by_eye')
        self.assertEqual(C.method(dict(f, score=0.59, on_bound=['az'])), 'by_eye')


if __name__ == '__main__':
    unittest.main()
