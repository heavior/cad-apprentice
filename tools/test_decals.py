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


def tilted(deg):
    """A flat triangle through the origin whose normal leans deg degrees from +z toward +x."""
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    e1, e2 = (c, 0, -s), (0, 1, 0)
    pt = lambda i, j: tuple(i * a + j * b for a, b in zip(e1, e2))
    return [(pt(-20, -20), pt(20, -20), pt(0, 20))]


def write_ascii(path, tris):
    with open(path, 'w') as f:
        f.write('solid x\n')
        for t in tris:
            f.write(' facet normal 0 0 0\n  outer loop\n%s  endloop\n endfacet\n' % ''.join('   vertex %r %r %r\n' % v for v in t))
        f.write('endsolid x\n')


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
        self.near(out['at'], D.scale(d, -20), 0.1)        # on the ideal sphere, to its facets' sag
        t, (a, b, c) = D.hit(tris, (-60, -60, -30), d)    # on the facet the ray meets, to 0.01 mm
        face = D.unit(D.cross(D.sub(b, a), D.sub(c, a)))
        self.assertLess(abs(D.dot(D.sub(out['at'], a), face)), 0.01)
        self.near(out['at'], [o + k * t for o, k in zip((-60, -60, -30), d)], 0.01)
        self.near(out['normal'], D.scale(d, -1), 0.04)
        self.assertAlmostEqual(D.dot(out['up'], out['normal']), 0, places=3)
        self.assertGreater(out['up'][2], 0)

    def test_up_is_laid_flat_on_the_skin(self):
        out = D.place(box((-10, -5, 0), (10, 5, 4)), (0, -50, 2), (0, 1, 0), up=(1, -3, 1))
        self.near(out['up'], (0.7071, 0, 0.7071))
        with self.assertRaises(ValueError):
            D.place(box((-10, -5, 0), (10, 5, 4)), (0, -50, 2), (0, 1, 0), up=(0, -1, 0))

    def test_a_skin_near_flat_takes_x_as_its_up(self):
        for deg, up in ((20, (math.cos(math.radians(20)), 0, -math.sin(math.radians(20)))),     # within NEAR_Z: +x
                        (30, (-math.cos(math.radians(30)), 0, math.sin(math.radians(30))))):    # past it: +z
            out = D.place(tilted(deg), (0, 0, 50), (0, 0, -1))
            self.near(out['normal'], (math.sin(math.radians(deg)), 0, math.cos(math.radians(deg))))
            self.near(out['up'], up)

    def test_a_ray_from_inside_the_part_is_refused(self):
        for tris in (box((-10, -5, 0), (10, 5, 4)), [(a, c, b) for a, b, c in box((-10, -5, 0), (10, 5, 4))]):
            with self.assertRaisesRegex(ValueError, r'^The ray starts inside the part: it meets the skin from '
                                                    r'within at 0,0,4\. Start it outside the part'):
                D.place(tris, (0, 0, 1), (0, 0, 1))

    def test_an_open_or_oddly_wound_surface_has_no_inside_to_refuse(self):
        sheet = [((-20, -20, 10), (20, -20, 10), (0, 20, 10))]      # off the origin, normal +z
        self.assertEqual(D.place(sheet, (0, 0, -5), (0, 0, 1))['normal'], [0.0, 0.0, -1.0])
        cup = [t for t in box((-10, -5, 0), (10, 5, 4)) if not all(v[2] == 4 for v in t)]     # the top off
        self.assertEqual(D.place(cup, (3, 1, 30), (0, 0, -1))['at'], [3.0, 1.0, 0.0])
        flipped = box((-10, -5, 0), (10, 5, 4))
        a, b, c = flipped[0]
        flipped[0] = (a, c, b)                                       # one face wound backwards
        self.assertEqual(D.place(flipped, (3, -50, 2), (0, 1, 0))['normal'], [0.0, -1.0, 0.0])

    def test_a_miss(self):
        self.assertIsNone(D.place(box((-10, -5, 0), (10, 5, 4)), (50, -50, 2), (0, 1, 0)))
        self.assertIsNone(D.place(box((-10, -5, 0), (10, 5, 4)), (0, -50, 2), (0, -1, 0)), 'behind the ray')


class CommandTest(unittest.TestCase):
    def run_place(self, *args):
        return subprocess.run([sys.executable, os.path.join(HERE, 'decals.py'), 'place', *args],
                              capture_output=True, text=True)

    def test_prints_json_and_exits_3_on_a_miss(self):
        with tempfile.TemporaryDirectory() as d:
            stl = os.path.join(d, 'box.stl')
            write_stl(stl, box((-10, -5, 0), (10, 5, 4)))
            r = self.run_place(stl, '--from', '0,-50,2', '--dir', '0,1,0')
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(json.loads(r.stdout), {'at': [0.0, -5.0, 2.0], 'normal': [0.0, -1.0, 0.0], 'up': [0.0, 0.0, 1.0]})
            r = self.run_place(stl, '--from', '50,-50,2', '--dir', '0,1,0')
            self.assertEqual((r.returncode, r.stderr), (3, 'The ray from 50,-50,2 along 0,1,0 meets nothing in %s\n' % stl))
            r = self.run_place(stl, '--from', '0,-50', '--dir', '0,1,0')
            self.assertEqual(r.returncode, 2)          # argparse: a bad argument, never the miss's code
            self.assertIn('three numbers', r.stderr)
            r = self.run_place(stl, '--dir', '0,1,0')
            self.assertEqual(r.returncode, 2)
            self.assertIn('--from', r.stderr)
            r = self.run_place(os.path.join(d, 'nope.stl'), '--from', '0,-50,2', '--dir', '0,1,0')
            self.assertEqual((r.returncode, r.stderr), (1, 'No file %s\n' % os.path.join(d, 'nope.stl')))

    def test_values_may_start_with_a_minus(self):
        with tempfile.TemporaryDirectory() as d:
            stl = os.path.join(d, 'box.stl')
            write_stl(stl, box((-10, -5, 0), (10, 5, 4)))
            for args in (('--from', '-50,0,2', '--dir', '1,0,0'), ('--from=-50,0,2', '--dir=1,0,0'),
                         ('--dir', '1,0,0', '--from', '-50,0,2', '--up', '-0,0,1')):
                r = self.run_place(stl, *args)
                self.assertEqual(r.returncode, 0, (args, r.stderr))
                self.assertEqual(json.loads(r.stdout), {'at': [-10.0, 0.0, 2.0], 'normal': [-1.0, 0.0, 0.0], 'up': [0.0, 0.0, 1.0]})
            r = self.run_place(stl, '--from', '50,0,2', '--dir', '-1,0,0', '--up', '0,-1,0')
            self.assertEqual(json.loads(r.stdout)['up'], [0.0, -1.0, 0.0])

    def test_zero_vectors_say_which(self):
        with tempfile.TemporaryDirectory() as d:
            stl = os.path.join(d, 'box.stl')
            write_stl(stl, box((-10, -5, 0), (10, 5, 4)))
            for args, words in ((('--dir', '0,0,0'), '--dir is zero: give the way the ray goes\n'),
                                (('--dir', '0,0,0', '--up', '1,0,0'), '--dir is zero: give the way the ray goes\n'),
                                (('--dir', '0,1,0', '--up', '0,0,0'), "--up is zero: give the picture's top\n")):
                r = self.run_place(stl, '--from', '0,-50,2', *args)
                self.assertEqual((r.returncode, r.stderr), (1, words), args)

    def test_a_ray_from_inside_exits_1_and_says_so(self):
        with tempfile.TemporaryDirectory() as d:
            stl = os.path.join(d, 'box.stl')
            write_stl(stl, box((-10, -5, 0), (10, 5, 4)))
            r = self.run_place(stl, '--from', '0,0,1', '--dir', '0,0,1')
            self.assertEqual((r.returncode, r.stdout), (1, ''))
            self.assertEqual(r.stderr, 'The ray starts inside the part: it meets the skin from within at 0,0,4. '
                                       'Start it outside the part, on the side the picture faces\n')

    def test_ascii_stl_bad_stl_and_no_triangles(self):
        with tempfile.TemporaryDirectory() as d:
            stl = os.path.join(d, 'box.stl')
            write_ascii(stl, box((-10, -5, 0), (10, 5, 4)))
            r = self.run_place(stl, '--from', '0,-50,2', '--dir', '0,1,0')
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(json.loads(r.stdout), {'at': [0.0, -5.0, 2.0], 'normal': [0.0, -1.0, 0.0], 'up': [0.0, 0.0, 1.0]})
            for name, text in (('words.stl', 'solid x\n vertex a b c\n vertex 1 2 3\n vertex 4 5 6\nendsolid x\n'),
                               ('short.stl', 'solid x\n vertex 1 2\n vertex 1 2 3\n vertex 4 5 6\nendsolid x\n'),
                               ('nan.stl', 'solid x\n vertex nan 0 0\n vertex 1 2 3\n vertex 4 5 6\nendsolid x\n')):
                bad = os.path.join(d, name)
                with open(bad, 'w') as f:
                    f.write(text)
                r = self.run_place(bad, '--from', '0,-50,2', '--dir', '0,1,0')
                self.assertEqual((r.returncode, r.stderr), (1, "Can't read %s: not a valid STL file\n" % bad), name)
            empty = os.path.join(d, 'empty.stl')
            with open(empty, 'w') as f:
                f.write('solid x\nendsolid x\n')
            r = self.run_place(empty, '--from', '0,-50,2', '--dir', '0,1,0')
            self.assertEqual((r.returncode, r.stderr), (1, 'No triangles in %s\n' % empty))


if __name__ == '__main__':
    unittest.main()
