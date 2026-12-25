"""Group H (H1-H7) of 3dprinting/3mf-test-scenarios.md: heights_3mf.py works out where height ranges
go on a changed part, and keeps layer heights set by hand. Functions only, so it runs with a slicer open.
"""
import os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *  # noqa
import heights_3mf as H

try:
    import numpy as np
except ImportError:
    np = None

FINE = {'extruder': '2', 'layer_height': '0.08', 'wall_loops': '4'}


def post(foot, neck, head, w=(40, 20, 30)):
    """A wide foot, a narrow neck and a head on top, each this tall."""
    m = max(w) / 2
    half = [x / 2 for x in w]
    xs = sorted({m - h for h in half} | {m + h for h in half})
    zs = [0, foot, foot + neck, foot + neck + head]
    return grid_solid(xs, xs, zs, lambda i, j, k: all(abs((xs[n] + xs[n + 1]) / 2 - m) < half[k] for n in (i, j)))


@unittest.skipUnless(np, 'needs numpy: uv run --no-project --with numpy python3 3dprinting/tests/run_tests.py')
class Follow(Case):

    def moved(self, old, new, *ranges, pinned=None):
        out, lines, problems = H.move_ranges('part', [(a, b, dict(FINE)) for a, b in ranges], H.follow(np, old, new), pinned)
        for _, _, opts in out:
            self.assertEqual(opts, FINE)
        return [(round(a, 2), round(b, 2)) for a, b, _ in out], [l for l in lines if 'WARNING' in l], problems

    def test_H1_a_range_stays_on_its_feature(self):
        old = post(10, 10, 10)
        for name, new, want in (('foot taller', post(16, 10, 10), (16, 26)), ('foot lower', post(4, 10, 10), (4, 14)),
                                ('neck taller', post(10, 17, 10), (10, 27)), ('head taller', post(10, 10, 22), (10, 20)),
                                ('foot and neck, the same total', post(14, 6, 10), (14, 20))):
            with self.subTest(name):
                self.assertEqual(self.moved(old, new, (10, 20)), ([want], [], []))

    def test_H2_ends_past_a_feature_and_past_the_top(self):
        old, new = post(10, 10, 10), post(16, 10, 10)
        # 1 mm past the foot and 2 mm short of the head stay that; the bottom stays the bottom; past the top stays past it.
        self.assertEqual(self.moved(old, new, (0, 11), (11, 18), (18, 32)), ([(0, 17), (17, 24), (24, 38)], [], []))

    def test_H3_wider_not_taller(self):
        self.assertEqual(self.moved(post(10, 10, 10), post(10, 10, 10, w=(60, 30, 45)), (10, 20)), ([(10, 20)], [], []))

    def test_H4_a_plain_wall_is_a_guess(self):
        got, warnings, problems = self.moved(box(20, 20, 30), box(20, 20, 40), (12, 18))
        self.assertEqual(problems, [])
        self.assertEqual(len(warnings), 2, warnings)
        self.assertIn('--heights part:', warnings[0])
        # Two ranges share a border: one warning for it. What to run next, saved or not.
        got, warnings, _ = self.moved(box(20, 20, 30), box(20, 20, 40), (2, 8), (8, 15))
        at8 = [w for w in warnings if 'for where 8 mm went' in w]
        self.assertEqual(len(at8), 1, warnings)
        self.assertIn('--heights part:%g=HEIGHT (part:8=HEIGHT if this run is not saved)' % got[0][1], at8[0])
        # The same height as before and the same shape there: nothing to guess.
        self.assertEqual(self.moved(box(20, 20, 30), box(20, 20, 30), (12, 18)), ([(12, 18)], [], []))

    def test_H5_a_feature_that_is_gone(self):
        old = post(10, 10, 10)
        got, warnings, problems = self.moved(old, box(30, 30, 10), (10, 20))
        self.assertTrue(problems or warnings, got)
        got, _, problems = self.moved(old, post(10, 10, 10), (10, 20), pinned={10: 12, 20: 12})
        self.assertEqual((got, problems), ([], []))
        got, _, problems = self.moved(old, post(10, 10, 10), (10, 20), pinned={10: 21})
        self.assertIn('no place on the new shape', problems[0])

    def test_H6_a_height_given_wins(self):
        got, warnings, problems = self.moved(box(20, 20, 30), box(20, 20, 40), (12, 18), (18, 24), pinned={12: 15, 18: 22, 24: 30})
        self.assertEqual((got, warnings, problems), ([(15, 22), (22, 30)], [], []))
        got, _, problems = self.moved(box(20, 20, 30), box(20, 20, 30), (2, 8), (12, 18), pinned={12: 6})
        self.assertIn('overlap', problems[0])


    def test_H8_two_ends_at_one_height(self):
        # Two old ends now at one height: --heights can't tell them apart any more, so the warning doesn't offer it.
        where = lambda z: {2: (2, True), 8: (12, False), 10: (12, False), 15: (17, True)}[z]
        out, lines, problems = H.move_ranges('part', [(2, 8, FINE), (10, 15, FINE)], where)
        self.assertEqual(([r[:2] for r in out], problems), ([(2, 12), (12, 17)], []))
        warnings = [l for l in lines if 'WARNING' in l]
        self.assertEqual(len(warnings), 2, lines)
        for w in warnings:
            self.assertIn('give the ranges again with ranges_3mf.py, as 8 and 10 mm all went there', w)
            self.assertNotIn('--heights', w)


class Curves(Case):

    def test_H7_layer_heights_set_by_hand(self):
        curve = [(0, .2), (10, .2), (12, .08), (20, .08), (22, .2), (30, .2)]
        self.assertEqual(H.fit_curve(curve, 30), curve)
        self.assertEqual(H.fit_curve(curve, 36), curve + [(36, .2)])
        self.assertEqual(H.fit_curve(curve, 15), curve[:3] + [(15, .08)])
        cut = H.fit_curve(curve, 21)
        self.assertEqual(cut[:4], curve[:4])
        self.assertAlmostEqual(cut[4][1], .14)
        self.assertEqual(H.read_curves('object_id=1|\nobject_id=2|0;0.2;9;0.1\n'), {2: [(0, .2), (9, .1)]})    # an empty row is no curve
        text = 'object_id=1|0;0.2;30;0.2\nobject_id=2|0.0000001;0.2000;10;0.1;30;0.2\n'
        new = H.with_curve(text, 2, H.fit_curve(H.read_curves(text)[2], 20))
        self.assertTrue(new.startswith('object_id=1|0;0.2;30;0.2\nobject_id=2|0.0000001;0.2000;10;0.1;20.000000;0.150000\n'), new)


if __name__ == '__main__':
    unittest.main()
