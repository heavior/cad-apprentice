"""Group P of 3dprinting/3mf-test-scenarios.md: paint_3mf.py's own functions, the seams file and paint
moved from one mesh to another. No slicer and no project file, so it runs with a slicer open.

The tests that move paint onto a changed mesh need numpy (uv run --with numpy python3 ...); without
it they are skipped.
"""
import contextlib, io, json, math, os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *  # noqa
import paint_3mf as P

UP = (0, 0, 1)


def seam(*points, width=P.WIDTH, paint=P.HERE):
    return [([tuple(map(float, p)) for p in points], width, paint)]


def quiet(f, *a):
    """f's result and what it printed."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        r = f(*a)
    return r, out.getvalue()


def in_three(tris):
    """The same skin with every triangle cut in three around its middle."""
    out = []
    for a, b, c in tris:
        m = tuple((a[k] + b[k] + c[k]) / 3 for k in range(3))
        out += [(a, b, m), (b, c, m), (c, a, m)]
    return out


def painted(tris, paint, kind=P.SEAM):
    """The painted pieces, [(paint, piece)], from carry()'s or repaint()'s answer."""
    return [x for (turn, codes), t in zip(paint, tris) if kind in codes
            for x in P.leaves(P.read_code(codes[kind]), t[turn:] + t[:turn]) if x[0]]


class Paint(Case):

    def codes(self, tris, lines):
        codes, pieces = P.seam_paint('part', tris, lines)
        return [{P.SEAM: c} if c else {} for c in codes], pieces

    def test_P1_codes(self):
        for code in ('4', '8', '0C', '1C', '44403'):
            self.assertEqual(P.write_code(P.read_code(code)), code)
        self.assertEqual((P.write_code(P.HERE), P.write_code(P.NOT_HERE), P.write_code(0)), ('4', '8', ''))
        for paint in (1, 2, 3, 17, 18, 40):
            self.assertEqual(P.read_code(P.write_code(paint)), paint)
        t = ((0, 0, 0), (4, 0, 0), (0, 3, 0))
        for sides, corner in ((1, 0), (1, 1), (1, 2), (2, 0), (2, 1), (2, 2), (3, 0)):
            tree = (sides, corner, [k % 3 for k in range(sides + 1)])
            self.assertEqual(P.read_code(P.write_code(tree)), tree)
            self.assertAlmostEqual(sum(P.area(x) for _, x in P.leaves(tree, t)), 6)    # the pieces fill the triangle
        for bad in ('', '3', 'C', '444', '4F3', 'G'):
            with self.assertRaises(ValueError, msg=bad):
                P.read_code(bad)
        self.note('codes read back as written, cut triangles too; a broken one is refused')

    def test_P2_seams_file(self):
        d = workdir('p2')
        path = os.path.join(d, 'seams.json')

        def read(text):
            with open(path, 'w') as f:
                f.write(text if isinstance(text, str) else json.dumps(text))
            return P.read_seams(path)
        a, b = [0, 0, 0], [0, 0, 9]
        got = read({'x': [{'line': [a, b]}, {'line': [a, b, a], 'width': 4, 'block': True}], 'y': []})
        self.assertEqual(got, {'x': [([(0, 0, 0), (0, 0, 9)], 2, P.HERE), ([(0, 0, 0), (0, 0, 9), (0, 0, 0)], 4, P.NOT_HERE)], 'y': []})
        for bad in ('{', '[]', {'x': {}}, {'x': [[a, b]]}, {'x': [{'line': [a]}]}, {'x': [{'line': [a, [0, 0]]}]},
                    {'x': [{'line': [a, [0, 0, '9']]}]}, '{"x": [{"line": [[0, 0, 0], [0, 0, NaN]]}]}', {'x': [{}]},
                    {'x': [{'line': [a, b], 'width': 0}]}, {'x': [{'line': [a, b], 'block': 1}]}, {'x': [{'line': [a, b], 'widht': 3}]}):
            with self.subTest(bad=bad), self.assertRaisesRegex(SystemExit, 'seams.json.*Nothing written'):
                read(bad)
        with self.assertRaisesRegex(SystemExit, 'Nothing written'):
            P.read_seams(os.path.join(d, 'none.json'))
        self.note('lines, width and block read; 13 broken files stop with what is wrong')

    def test_P3_a_line_painted(self):
        tris = box(30, 20, 20)
        codes, pieces = self.codes(tris, seam((12, 0, 0), (12, 0, 20)))
        self.assertAlmostEqual(sum(P.area(p) for _, p in pieces), 2 * 20 + math.pi / 2, delta=2)    # and a half round on the bottom and top
        for _, p in pieces:
            for q in p:
                self.assertLessEqual(math.dist((12, 0), q[:2]), 1 + P.PIECE)
        # The later line wins where two overlap.
        both = seam((12, 0, 0), (12, 0, 20)) + seam((12, 0, 5), (12, 0, 15), width=4, paint=P.NOT_HERE)
        _, pieces = self.codes(tris, both)
        z = [q[2] for paint, p in pieces if paint == P.HERE for q in p]
        self.assertFalse([x for x in z if 5.3 < x < 14.7])
        self.assertTrue(any(paint == P.NOT_HERE for paint, _ in pieces))
        self.note('a 2 mm line is painted where it lies; a later "block" line takes its place')

    def test_P4_a_line_off_the_skin(self):
        tris = box(30, 20, 20)
        with self.assertRaisesRegex(SystemExit, 'line 1 is nowhere on the part\'s skin, nothing written'):
            P.seam_paint('part', tris, seam((12, 9, 5), (12, 9, 15)))
        _, said = quiet(P.seam_paint, 'part', tris, seam((12, 0, 0), (12, 0, 40)))
        self.assertRegex(said, r'WARNING: part: \d+% of seam line 1 is off')
        _, said = quiet(P.seam_paint, 'part', tris, seam((12, 0, 0), (12, 0, 20)))
        self.assertEqual(said, '')
        self.note('a line inside the part stops it; one that runs past the top is a warning')

    def test_P5_how_high(self):
        tris = box(30, 20, 20)
        for a, b, up, want in ((0, 20, UP, 'the whole height, 20.0 mm'), (0, 10, UP, r'at 11\.\d to 20.0 mm up'),
                               (0, 10, (0, 0, -1), r'at 0.0 to (8|9)\.\d mm up')):
            _, pieces = self.codes(tris, seam((12, 0, a), (12, 0, b)))
            self.assertRegex(P.reach(tris, pieces, up), want)
        _, pieces = self.codes(tris, seam((12, 0, 0), (12, 0, 20), paint=P.NOT_HERE))
        self.assertIsNone(P.reach(tris, pieces, up=UP))
        self.note('says which heights the seam paint leaves to the slicer, also for a part turned over')

    def test_P6_same_mesh_turned(self):
        old = box(30, 20, 20)
        paint, pieces = self.codes(old, seam((12, 0, 0), (12, 0, 20)))
        paint = [dict(p, paint_color='1C') if i == 0 else p for i, p in enumerate(paint)]
        new = [t[1:] + t[:1] for t in reversed(old)]    # the same triangles, in another order, from another corner
        out, report = P.carry(old, paint, new, UP)
        area = sum(P.area(p) for _, p in pieces)
        self.assertAlmostEqual(sum(P.area(p) for _, p in painted(new, out)), area, places=6)
        self.assertEqual(sorted(tuple(sorted(p)) for _, p in painted(new, out)), sorted(tuple(sorted(p)) for _, p in pieces))
        self.assertEqual(set(report), {P.SEAM, 'paint_color'})
        self.assertEqual([r[2] for r in report.values()], [0, 0])
        self.note('every painted piece at the same place, no numpy needed')

    def test_P7_new_mesh(self):
        self.needs_numpy()
        old = box(30, 20, 20)
        paint, pieces = self.codes(old, seam((12, 0, 0), (12, 0, 20)))
        area = sum(P.area(p) for _, p in pieces)
        for name, new, front in (('cut in three', in_three(old), 0), ('front 1 mm in', box(30, 19, 20, y0=1), 1), ('front 1 mm out', box(30, 21, 20, y0=-1), -1)):
            with self.subTest(name):
                out, report = P.carry(old, paint, new, UP)
                before, after, lost = report[P.SEAM]
                self.assertEqual(lost, 0)
                self.assertAlmostEqual(after, area, delta=area / 10)
                on_front = [p for _, p in painted(new, out) if all(abs(q[1] - front) < 1e-6 for q in p)]
                self.assertGreater(sum(map(P.area, on_front)), 36)
                self.assertTrue(all(abs(q[0] - 12) < 1.6 for p in on_front for q in p))
        self.note('the seam stays at its place on a new mesh, and on a face moved by 1 mm')

    def test_P8_lost(self):
        self.needs_numpy()
        old = box(30, 20, 20)
        paint, _ = self.codes(old, seam((12, 0, 0), (12, 0, 20)))
        out, report = P.carry(old, paint, box(30, 15, 20, y0=5), UP)
        self.assertGreater(report[P.SEAM][2], 38)
        self.assertEqual(painted(box(30, 15, 20, y0=5), out), [])
        self.assertEqual(P.carry(old, paint, box(30, 20, 30), UP)[1][P.SEAM][2], 0)    # only the top moved
        self.note('a face 5 mm away takes no paint and the loss is counted; a top that moved is no loss')

    def test_P9_same_seams(self):
        def xml(tris):
            return '<vertices>%s</vertices><triangles>%s</triangles>' % (
                ''.join('<vertex x="%g" y="%g" z="%g"/>' % p for t in tris for p in t),
                ''.join('<triangle v1="%d" v2="%d" v3="%d"/>' % (3 * i, 3 * i + 1, 3 * i + 2) for i in range(len(tris))))
        tris = box(30, 20, 20)
        plain = xml(tris)
        front, back = ([(0, p) for p in self.codes(tris, seam((x, y, 0), (x, y, 20)))[0]] for x, y in ((12, 0), (18, 20)))
        self.assertTrue(P.same_seams(P.with_paint(plain, front), plain, front))
        self.assertFalse(P.same_seams(P.with_paint(plain, front), plain, back))    # the same codes, on other triangles
        self.assertFalse(P.same_seams(plain, plain, front))
        self.note('the same seam is recognised; one moved to the opposite face is not taken for it')

    def needs_numpy(self):
        try:
            import numpy  # noqa: F401
        except ImportError:
            self.skipTest('needs numpy: uv run --with numpy python3 ...')


if __name__ == '__main__':
    unittest.main()
