"""Tests for decals.py. Run from the kit folder: python3 -m unittest tools/test_decals.py"""
import json, math, os, struct, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import decals as D
sys.path.pop(0)


def box(lo, hi):
    """A box's 12 triangles, wound outward."""
    (x0, y0, z0), (x1, y1, z1) = lo, hi
    p = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    quads = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (2, 3, 7, 6), (1, 2, 6, 5), (0, 4, 7, 3)]
    return [t for a, b, c, d in quads for t in ((p[a], p[b], p[c]), (p[a], p[c], p[d]))]


def sphere(r, n=48):
    """A UV sphere of radius r about the origin."""
    pt = lambda i, j: (r * math.sin(math.pi * i / n) * math.cos(2 * math.pi * j / n),
                       r * math.sin(math.pi * i / n) * math.sin(2 * math.pi * j / n), r * math.cos(math.pi * i / n))
    tris = []
    for i in range(n):
        for j in range(n):
            a, b, c, d = pt(i, j), pt(i + 1, j), pt(i + 1, j + 1), pt(i, j + 1)
            tris += [(a, b, c), (a, c, d)]
    return tris


def write_stl(path, tris):
    with open(path, 'wb') as f:
        f.write(b'\0' * 80 + struct.pack('<I', len(tris)))
        for t in tris:
            f.write(struct.pack('<12fH', 0, 0, 0, *t[0], *t[1], *t[2], 0))


class PlaceTest(unittest.TestCase):
    def near(self, a, b, tol=0.01):
        self.assertTrue(all(abs(x - y) <= tol for x, y in zip(a, b)) and len(a) == len(b), (a, b))

    def test_a_box_side_and_top(self):
        tris = box((-10, -5, 0), (10, 5, 4))
        out = D.place(tris, (3, -50, 2), (0, 1, 0))
        self.near(out['at'], (3, -5, 2))
        self.near(out['normal'], (0, -1, 0))
        self.near(out['up'], (0, 0, 1))
        top = D.place(tris, (1, 2, 30), (0, 0, -1))
        self.near(top['at'], (1, 2, 4))
        self.near(top['normal'], (0, 0, 1))
        self.near(top['up'], (1, 0, 0))

    def test_the_normal_faces_the_ray_whatever_the_winding(self):
        tris = [(a, c, b) for a, b, c in box((-10, -5, 0), (10, 5, 4))]
        self.near(D.place(tris, (3, -50, 2), (0, 1, 0))['normal'], (0, -1, 0))

    def test_a_sphere(self):
        tris = sphere(20, 96)
        d = D.unit((1, 1, 0.5))
        out = D.place(tris, (-60, -60, -30), d)
        self.near(out['at'], D.scale(d, -20), 0.1)        # on the skin, facing the ray
        self.near(out['normal'], D.scale(d, -1), 0.04)
        self.assertAlmostEqual(D.dot(out['up'], out['normal']), 0, places=3)
        self.assertGreater(out['up'][2], 0)

    def test_up_is_laid_flat_on_the_skin(self):
        out = D.place(box((-10, -5, 0), (10, 5, 4)), (0, -50, 2), (0, 1, 0), up=(1, -3, 1))
        self.near(out['up'], (0.7071, 0, 0.7071))
        with self.assertRaises(ValueError):
            D.place(box((-10, -5, 0), (10, 5, 4)), (0, -50, 2), (0, 1, 0), up=(0, -1, 0))

    def test_a_miss(self):
        self.assertIsNone(D.place(box((-10, -5, 0), (10, 5, 4)), (50, -50, 2), (0, 1, 0)))
        self.assertIsNone(D.place(box((-10, -5, 0), (10, 5, 4)), (0, -50, 2), (0, -1, 0)), 'behind the ray')


class CommandTest(unittest.TestCase):
    def run_place(self, *args):
        return subprocess.run([sys.executable, os.path.join(HERE, 'decals.py'), 'place', *args],
                              capture_output=True, text=True)

    def test_prints_json_and_exits_2_on_a_miss(self):
        with tempfile.TemporaryDirectory() as d:
            stl = os.path.join(d, 'box.stl')
            write_stl(stl, box((-10, -5, 0), (10, 5, 4)))
            r = self.run_place(stl, '--from', '0,-50,2', '--dir', '0,1,0')
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(json.loads(r.stdout), {'at': [0.0, -5.0, 2.0], 'normal': [0.0, -1.0, 0.0], 'up': [0.0, 0.0, 1.0]})
            r = self.run_place(stl, '--from', '50,-50,2', '--dir', '0,1,0')
            self.assertEqual(r.returncode, 2)
            self.assertIn('meets nothing', r.stderr)
            r = self.run_place(stl, '--from', '0,-50', '--dir', '0,1,0')
            self.assertEqual(r.returncode, 2)          # argparse: a bad argument
            self.assertIn('three numbers', r.stderr)
            r = self.run_place(stl, '--from', '0,-50,2', '--dir', '0,0,0')
            self.assertEqual(r.returncode, 1)
            self.assertIn('--dir is zero', r.stderr)
            r = self.run_place(os.path.join(d, 'nope.stl'), '--from', '0,-50,2', '--dir', '0,1,0')
            self.assertEqual(r.returncode, 1)


if __name__ == '__main__':
    unittest.main()
