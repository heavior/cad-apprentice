"""Group P of 3dprinting/3mf-test-scenarios.md: paint_3mf.py's own functions, the seams file and paint
moved from one mesh to another. No slicer and no project file, so it runs with a slicer open.

The tests that move paint onto a changed mesh need numpy (uv run --no-project --with numpy python3 ...); without
it they are skipped.
"""
import contextlib, io, json, math, os, re, sys, unittest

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


def mesh(tris):
    """The triangles as a mesh in a project's file."""
    return '<vertices>%s</vertices><triangles>%s</triangles>' % (
        ''.join('<vertex x="%g" y="%g" z="%g"/>' % p for t in tris for p in t),
        ''.join('<triangle v1="%d" v2="%d" v3="%d"/>' % (3 * i, 3 * i + 1, 3 * i + 2) for i in range(len(tris))))


def on(tris, test, code='4'):
    """Support paint on every triangle whose corners all pass the test."""
    return [(0, {'paint_supports': code} if all(map(test, t)) else {}) for t in tris]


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
        one, two = 'caf\u00e9', 'cafe\u0301'    # an accent written both ways is one name
        for bad in ('{"%s": [], "%s": []}' % (one, two), '{', '[]', {'x': {}}, {'x': [[a, b]]}, {'x': [{'line': [a]}]}, {'x': [{'line': [a, [0, 0]]}]},
                    {'x': [{'line': [a, [0, 0, '9']]}]}, '{"x": [{"line": [[0, 0, 0], [0, 0, NaN]]}]}', {'x': [{}]},
                    '{"x": [], "x": [{"line": [[0, 0, 0], [0, 0, 9]]}]}', {'x': [{'line': [a, b], 'width': 51}]},
                    {'x': [{'line': [a, b], 'width': 0}]}, {'x': [{'line': [a, b], 'block': 1}]}, {'x': [{'line': [a, b], 'widht': 3}]}):
            with self.subTest(bad=bad), self.assertRaisesRegex(SystemExit, 'seams.json.*Nothing written'):
                read(bad)
        with self.assertRaisesRegex(SystemExit, 'Nothing written'):
            P.read_seams(os.path.join(d, 'none.json'))
        self.assertEqual(list(read('\ufeff{"крышка": []}')), ['крышка'])    # as a Windows editor saves it
        self.note('lines, width and block read; 16 broken files stop with what is wrong')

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
        tris = box(30, 20, 20)
        plain = mesh(tris)
        front, back = ([(0, p) for p in self.codes(tris, seam((x, y, 0), (x, y, 20)))[0]] for x, y in ((12, 0), (18, 20)))
        self.assertTrue(P.same_seams(P.with_paint(plain, front), plain, front))
        self.assertFalse(P.same_seams(P.with_paint(plain, front), plain, back))    # the same codes, on other triangles
        self.assertFalse(P.same_seams(plain, plain, front))
        self.note('the same seam is recognised; one moved to the opposite face is not taken for it')

    def moved(self, old, paint, new, at=(0, 0, 0), centre=(0, 0, 0), lines=None):
        """A part's new mesh as repaint() paints it: ({kind: [(paint, piece)]}, what it says)."""
        out, say = P.repaint('part', P.with_paint(mesh(old), paint), at, mesh(new), centre, UP, lines)
        return {k: painted(new, out, k) for k in (P.SEAM, 'paint_supports')}, ' '.join(say)

    def area(self, pieces):
        return sum(P.area(p) for _, p in pieces)

    def test_P10_seams_beside_other_paint(self):
        old = box(30, 20, 20)
        new = [t[1:] + t[:1] for t in reversed(old)]    # the same skin, each triangle from another corner
        got, _ = self.moved(old, on(old, lambda p: p[1] == 0), new, lines=seam((8, 0, 0), (8, 0, 20)))
        self.assertAlmostEqual(self.area(got['paint_supports']), 600, places=3)
        self.assertGreater(self.area(got[P.SEAM]), 38)
        self.assertTrue(all(abs(q[0] - 8) < 1.6 for _, p in got[P.SEAM] for q in p))
        self.note('the design\'s seam and the person\'s support paint, each at its place')

    def test_P11_drawn_somewhere_else(self):
        self.needs_numpy()
        # A project keeps a mesh around its middle, and centre says how far the new one was moved for that.
        middle = [tuple((x - 15, y - 10, z - 10) for x, y, z in t) for t in box(30, 20, 20)]
        paint = [(0, c) for c in self.codes(middle, seam((-3, -10, -10), (-3, -10, 10)))[0]]
        knob = box(3, 2, 2, -1, -1, 10.5)
        got, said = self.moved(middle, paint, middle + knob, (15, 10, 10), (115, 10, 10))
        self.assertGreater(self.area(got[P.SEAM]), 38)
        self.assertNotIn('WARNING', said)
        # Drawn elsewhere and 10 mm taller: its middle is 5 mm higher, and the bottom still matches.
        taller = [tuple((x - 15, y - 10, z - 15) for x, y, z in t) for t in box(30, 20, 30)]
        got, said = self.moved(middle, paint, taller, (15, 10, 10), (115, 10, 15))
        z = [q[2] for _, p in got[P.SEAM] for q in p]
        self.assertAlmostEqual(min(z), -15, places=3)
        self.assertLess(max(z), 7)
        # Drawn elsewhere and another size: the sides as long as before say how far, not a corner that matches by chance.
        bar = box(100, 20, 20)
        paint = [(0, c) for c in self.codes(bar, seam((50, 0, 0), (50, 0, 20)))[0]]
        for x in (1.5, 5, 20, -50):
            with self.subTest(x):
                got, _ = self.moved(bar, paint, box(100, 20, 25, x0=x))
                self.assertGreater(self.area(got[P.SEAM]), 38)
                self.assertTrue(all(abs(q[0] - 50 - x) < 1.6 for _, p in got[P.SEAM] for q in p), got)
        cut = lambda x, h: grid_solid([x, x + 40, x + 60, x + 100], [0, 20], [0, h], lambda i, j, k: True)
        patch = on(cut(0, 20), lambda p: p[1] == 0 and 40 <= p[0] <= 60)
        for x in (5, 20):    # 20 further, the old corner at 40 is where the new one at 60 was
            with self.subTest(x):
                got, _ = self.moved(cut(0, 20), patch, cut(x, 25))
                xs = [q[0] for _, p in got['paint_supports'] for q in p]
                self.assertAlmostEqual(min(xs), 40 + x, delta=.5)
                self.assertAlmostEqual(max(xs), 60 + x, delta=.5)
        # A base made longer, with a post at its end, drawn elsewhere: the post's paint stays on the post.
        bracket = lambda y, g: grid_solid([0, 50 + g, 60 + g], [y, y + 20], [0, 5, 40], lambda i, j, k: k == 0 or i == 1)
        old = bracket(0, 0)
        got, _ = self.moved(old, on(old, lambda p: p[2] >= 5 and p[0] >= 50), bracket(150, 6))
        self.assertAlmostEqual(self.area(got['paint_supports']), 60 * 35 + 200, delta=150)
        # Two paints on opposite ends, and longer and drawn elsewhere along one axis: the place that
        # keeps one of them wins, also when rounding makes the other's loss differ in the last digits.
        def centred(l, *at):
            tris = box(l, 52.92, 18, *at)
            b = P.box_of([p for t in tris for p in t])
            c = tuple((b[k] + b[k + 3]) / 2 for k in range(3))
            return [tuple(tuple(p[k] - c[k] for k in range(3)) for p in t) for t in tris], c
        (old, was), (new, now) = centred(39.01, 14.9, -6.2, 18.7), centred(50.51, 32, -6.2, 18.7)
        paint = [(0, {kind: '4' for kind, side in (('paint_supports', -1), ('paint_color', 1)) if all(p[0] * side > 19.5 for p in t)}) for t in old]
        got, _ = self.moved(old, paint, new, was, now)
        self.assertGreater(self.area(got['paint_supports']), 900)
        self.note('the paint finds its face again')

    def test_P12_lost_paint_is_said(self):
        self.needs_numpy()
        old = box(30, 20, 20)
        front = lambda p: p[1] == 0
        step = grid_solid([0, 15, 30], [0, 5, 20], [0, 20], lambda i, j, k: j == 1 or i == 0)    # half of the front 5 mm back
        for name, where, new, lost in (('one of two faces', lambda p: p[1] == 0 or p[0] == 30, box(25, 20, 20), 460),
                                       ('a top', lambda p: p[2] == 20, box(30, 20, 30), 600), ('half of a face', front, step, 300),
                                       ('moved 1.9 mm', front, box(30, 18.1, 20, y0=1.9), 0), ('moved 2.2 mm', front, box(30, 17.8, 20, y0=2.2), 600)):
            with self.subTest(name):
                paint = on(old, where) if name != 'one of two faces' else \
                    [(0, {'paint_supports': '4'} if all(p[1] == 0 for p in t) or all(p[0] == 30 for p in t) else {}) for t in old]
                got, said = self.moved(old, paint, new)
                m = re.search(r'WARNING: part: ([\d.]+) mm2 of its support paint is lost', said)
                self.assertAlmostEqual(float(m.group(1)) if m else 0, lost, delta=70 if lost == 300 else 25, msg=said)
        # A small pocket in a big painted face: little is lost, and said all the same.
        pocket = grid_solid([0, 12, 18, 30], [0, 5, 20], [0, 7, 13, 20], lambda i, j, k: not (i == 1 and j == 0 and k == 1))
        _, said = self.moved(old, on(old, front), pocket)
        self.assertRegex(said, r'WARNING: part: [1-9][.\d]* mm2 of its support paint is lost')
        self.note('the lost area is counted for a face, a top, a part of a face and a small pocket')

    def test_P13_unreadable_paint(self):
        self.needs_numpy()
        old = box(30, 20, 20)
        for code in ('3', 'xyz'):
            paint = on(old, lambda p: p[1] == 0, code)
            said = lambda new: ' '.join(P.repaint('part', P.with_paint(mesh(old), paint), (0, 0, 0), mesh(new), (0, 0, 0), UP)[1])
            self.assertIn("WARNING: part: the support paint on 2 of its triangles can't be read", said(box(30, 20, 30)))
            self.assertNotIn('WARNING', said(old))    # nothing moved, nothing lost
        self.note('one line with the count, and none when the face is the same')

        got, said = self.moved(old, on(old, lambda p: p[1] == 0, 'xyz'), box(30, 20, 30))
        self.assertNotIn('paint kept', said)
        # Seam paint that can't be read, with new seams from the design in its place: nothing is lost.
        bad = [(0, {P.SEAM: 'xyz'} if all(p[1] == 0 for p in t) else {}) for t in old]
        got, said = self.moved(old, bad, box(30, 20, 30), lines=seam((8, 0, 0), (8, 0, 30)))
        self.assertGreater(self.area(got[P.SEAM]), 58)
        self.assertNotIn('WARNING', said)

    def test_P14_a_part_that_grew_where_it_is(self):
        self.needs_numpy()
        # 1.5 mm on every side: no corner is where one was, and the seam still stays where it was.
        old, new = box(30, 20, 20), box(33, 23, 23, -1.5, -1.5, -1.5)
        paint = [(0, c) for c in self.codes(old, seam((8, 0, 0), (8, 0, 20)))[0]]
        got, said = self.moved(old, paint, new)
        self.assertGreater(self.area(got[P.SEAM]), 38, said)
        self.assertTrue(all(6.4 < q[0] < 9.6 for _, p in got[P.SEAM] for q in p), got)

        def tube(r, n=48):
            p = [(r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n)) for i in range(n)]
            out = []
            for i in range(n):
                a, b = p[i], p[(i + 1) % n]
                out += [(a + (0.,), b + (0.,), b + (20.,)), (a + (0.,), b + (20.,), a + (20.,))]
                if 0 < i < n - 1:
                    out += [(p[0] + (20.,), a + (20.,), b + (20.,)), (p[0] + (0.,), b + (0.,), a + (0.,))]
            return out
        for r in (18.5, 21, 21.5):
            with self.subTest(r):
                a, b = tube(20), tube(r)
                wall = [(0, {'paint_supports': '4'} if len({p[2] for p in t}) > 1 else {}) for t in a]
                got, said = self.moved(a, wall, b)
                self.assertNotIn('WARNING', said)
                self.assertGreater(self.area(got['paint_supports']), .85 * 2 * math.pi * r * 20)
        self.note('a box and a round part made a little larger or smaller in place keep their paint')

    def needs_numpy(self):
        try:
            import numpy  # noqa: F401
        except ImportError:
            self.skipTest('needs numpy: uv run --no-project --with numpy python3 ...')


if __name__ == '__main__':
    unittest.main()
