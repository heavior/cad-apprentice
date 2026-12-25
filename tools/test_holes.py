"""Tests for holes.py. Run from the kit folder: python3 -m unittest discover tools
They need numpy, scipy and pillow and skip without them:
uv run --no-project --with numpy --with pillow --with scipy python3 -m unittest tools/test_holes.py
"""
import contextlib, io, json, os, shutil, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
try:
    import numpy as np
    import scipy  # noqa: F401
    from PIL import Image  # noqa: F401
    sys.path.insert(0, HERE)
    import holes as H
    sys.path.pop(0)
except ImportError:
    np = None


def write_stl(path, tris, text=False):
    tris = np.asarray(tris, float).reshape(-1, 3, 3)
    if text:
        with open(path, 'w') as f:
            f.write('solid t\n')
            for t in tris:
                f.write(' facet normal 0 0 0\n  outer loop\n')
                for p in t:
                    f.write('   vertex %r %r %r\n' % tuple(float(c) for c in p))
                f.write('  endloop\n endfacet\n')
            f.write('endsolid t\n')
        return
    rec = np.zeros(len(tris), np.dtype([('normal', '<f4', 3), ('v', '<f4', 9), ('attr', '<u2')]))
    rec['v'] = tris.reshape(-1, 9)
    with open(path, 'wb') as f:
        f.write(b'\0' * 80 + len(tris).to_bytes(4, 'little') + rec.tobytes())


def boxes(*bs):
    return np.concatenate([H.box_tris(b) for b in bs])


# A frame 40 x 40 mm and 4 mm deep (along y), standing up, with a 10 x 10 mm window through it from front to
# back: x and z from 15 to 25.
FRAME = SOLID = None
if np is not None:
    FRAME = boxes([0, 0, 0, 40, 4, 15], [0, 0, 25, 40, 4, 40], [0, 0, 15, 15, 4, 25], [25, 0, 15, 40, 4, 25])
    SOLID = boxes([0, 0, 0, 40, 4, 40])
WINDOW = [15, 0, 15, 25, 4, 25]
PX = 0.5


@unittest.skipIf(np is None, 'needs numpy, scipy and pillow: uv run --no-project --with numpy --with pillow --with scipy')
class Holes(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)

    def stl(self, name, tris, text=False):
        p = os.path.join(self.dir, name + '.stl')
        write_stl(p, tris, text)
        return p

    def plugs(self, cfg):
        p = os.path.join(self.dir, 'holes.json')
        with open(p, 'w') as f:
            json.dump(cfg, f)
        return p

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = H.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_views(self):
        v = dict(H.views())
        self.assertEqual(len(v), 26)
        # Straight below looks up; the front camera sits at -y and looks along +y, and right is +x, as on
        # the viewer's cube.
        np.testing.assert_allclose(v['below'], [0, 0, 1])
        np.testing.assert_allclose(v['front'], [0, 1, 0])
        np.testing.assert_allclose(v['right'], [-1, 0, 0])
        self.assertIn('back-right-above', v)

    def test_a_solid_has_no_hole(self):
        code, out, _ = self.run_cli(self.stl('plate', SOLID), '--px', str(PX))
        self.assertEqual(code, 0, out)
        self.assertIn('no hole to see through', out)

    def test_a_window_is_found_where_it_is(self):
        res = H.run([('frame', self.stl('frame', FRAME))], px=PX)
        self.assertEqual(len(res['holes']), 1, res['holes'])
        h = res['holes'][0]
        self.assertEqual(h['kind'], 'enclosed')
        self.assertEqual(h['parts'], ['frame'])
        self.assertAlmostEqual(h['at'][0], 20, delta=1)
        self.assertAlmostEqual(h['at'][2], 20, delta=1)
        self.assertGreaterEqual(h['at'][1], -0.5)
        self.assertLessEqual(h['at'][1], 4.5)
        self.assertAlmostEqual(h['mm2'], 100, delta=12)
        self.assertIn('front', h['seen_from'])
        self.assertIn('back', h['seen_from'])
        self.assertNotIn('left', h['seen_from'])

    def test_two_small_holes_side_by_side_on_a_small_part_stay_two(self):
        # A 20 mm plate with two 3 mm windows and 1.5 mm between them.
        plate = boxes([0, 0, 0, 20, 1, 5], [0, 0, 8, 20, 1, 13], [0, 0, 5, 5, 1, 8], [8, 0, 5, 9.5, 1, 8],
                      [12.5, 0, 5, 20, 1, 8])
        res = H.run([('plate', self.stl('plate', plate))], px=0.05)
        self.assertEqual(len(res['holes']), 2, res['holes'])

    def test_a_gap_between_two_parts_names_both(self):
        # Two halves of a plate with a 2 mm gap between them, closed at the top and the bottom by a bar.
        a = boxes([0, 0, 5, 19, 4, 35])
        b = boxes([21, 0, 5, 40, 4, 35])
        bar = boxes([0, 0, 0, 40, 4, 5], [0, 0, 35, 40, 4, 40])
        stls = [('half_a', self.stl('half_a', a)), ('half_b', self.stl('half_b', b)), ('bar', self.stl('bar', bar))]
        res = H.run(stls, px=PX)
        self.assertEqual(len(res['holes']), 1, res['holes'])
        self.assertEqual(sorted(res['holes'][0]['parts'][:2]), ['half_a', 'half_b'])

    def test_a_narrow_slot_at_the_edge_counts_and_a_wide_one_doesnt(self):
        # A U: a 1 mm slot opening to the top edge is a hole; a 12 mm wide notch is the shape.
        narrow = boxes([0, 0, 0, 40, 4, 20], [0, 0, 20, 19.5, 4, 40], [20.5, 0, 20, 40, 4, 40])
        res = H.run([('u', self.stl('u', narrow))], px=PX, slot=2)
        self.assertEqual(len(res['holes']), 1, res['holes'])
        self.assertEqual(res['holes'][0]['kind'], 'slot at the edge')
        wide = boxes([0, 0, 0, 40, 4, 20], [0, 0, 20, 14, 4, 40], [26, 0, 20, 40, 4, 40])
        self.assertEqual(H.run([('u', self.stl('u', wide))], px=PX, slot=2)['holes'], [])

    def test_an_inside_corner_is_no_hole_with_a_wider_slot(self):
        # An L: closing rounds its inside corner, which is the shape, not a slot.
        ell = boxes([0, 0, 0, 40, 4, 10], [0, 0, 10, 10, 4, 40])
        for slot in (1, 2, 4):
            self.assertEqual(H.run([('l', self.stl('l', ell))], px=PX, slot=slot)['holes'], [], slot)

    def test_a_hole_deeper_than_wide_is_one_place(self):
        # A 3 mm square hole through a 5 mm plate of a 100 mm model: its front and back rims are 5 mm apart.
        plate = boxes([0, 0, 0, 100, 5, 48.5], [0, 0, 51.5, 100, 5, 100], [0, 0, 48.5, 48.5, 5, 51.5],
                      [51.5, 0, 48.5, 100, 5, 51.5])
        res = H.run([('plate', self.stl('plate', plate))])
        self.assertEqual(len(res['holes']), 1, res['holes'])
        self.assertIn('front', res['holes'][0]['seen_from'])
        self.assertIn('back', res['holes'][0]['seen_from'])

    def test_a_vertex_not_a_number_or_far_off_stops_with_why(self):
        bad = SOLID.copy()
        bad[0, 0, 0] = np.nan
        with self.assertRaises(H.HoleError) as e:
            H.run([('nan', self.stl('nan', bad))])
        self.assertIn('not a number', str(e.exception))
        far = SOLID.copy()
        far[0, 0, 0] = 1e30
        with self.assertRaises(H.HoleError) as e:
            H.run([('far', self.stl('far', far))])
        self.assertIn('far from the rest', str(e.exception))
        huge = SOLID.copy()                      # finite, but too far for the picture's size to be a number
        huge[0, 0, 0] = 1e200
        with self.assertRaises(H.HoleError) as e:
            H.run([('huge', self.stl('huge', huge, text=True))])
        self.assertIn('far from the rest', str(e.exception))

    def test_text_stl(self):
        res = H.run([('frame', self.stl('frame', FRAME, text=True))], px=PX)
        self.assertEqual(len(res['holes']), 1)

    def test_a_plug_fills_its_hole(self):
        stl = self.stl('frame', FRAME)
        cfg = self.plugs({'plugs': [{'name': 'window', 'why': 'glass goes here', 'box': WINDOW}]})
        code, out, _ = self.run_cli(stl, '--px', str(PX), '--plugs', cfg)
        self.assertEqual(code, 0, out)
        self.assertIn('plugs: 1', out)

    def test_a_plug_as_stl_next_to_the_plugs_file(self):
        stl = self.stl('frame', FRAME)
        os.makedirs(os.path.join(self.dir, 'checks'))
        write_stl(os.path.join(self.dir, 'checks', 'window.stl'), H.box_tris(WINDOW))
        cfg = self.plugs({'plugs': [{'name': 'window', 'why': 'glass goes here', 'stl': 'checks/window.stl'}]})
        code, out, _ = self.run_cli(stl, '--px', str(PX), '--plugs', cfg)
        self.assertEqual(code, 0, out)

    def test_a_plug_that_fills_nothing_is_a_problem(self):
        stl = self.stl('frame', FRAME)
        cfg = self.plugs({'plugs': [{'name': 'window', 'why': 'glass', 'box': WINDOW},
                                    {'name': 'old', 'why': 'was a post hole', 'box': [2, 0, 2, 6, 4, 6]}]})
        code, out, _ = self.run_cli(stl, '--px', str(PX), '--plugs', cfg)
        self.assertEqual(code, 1, out)
        self.assertIn('PLUG old fills no hole', out)
        self.assertNotIn('PLUG window', out)

    def test_a_plug_bigger_than_its_hole_is_a_problem(self):
        stl = self.stl('frame', FRAME)
        cfg = self.plugs({'plugs': [{'name': 'window', 'why': 'glass', 'box': [15, 0, 15, 25, 4, 45]}]})
        code, out, _ = self.run_cli(stl, '--px', str(PX), '--plugs', cfg)
        self.assertEqual(code, 1, out)
        self.assertIn('PLUG window sticks out past the model', out)

    def test_a_pass_with_the_lid_off_looks_inside(self):
        # A box open at the top with a hole in its floor; a lid on top hides the hole from above and below.
        floor = boxes([0, 0, 0, 14, 40, 2], [26, 0, 0, 40, 40, 2], [14, 0, 0, 26, 14, 2], [14, 26, 0, 26, 40, 2])
        walls = boxes([0, 0, 2, 2, 40, 20], [38, 0, 2, 40, 40, 20], [2, 0, 2, 38, 2, 20], [2, 38, 2, 38, 40, 20])
        lid = boxes([0, 0, 20, 40, 40, 22])
        stls = [('floor', self.stl('floor', floor)), ('walls', self.stl('walls', walls)), ('lid', self.stl('lid', lid))]
        self.assertEqual(H.run(stls, px=PX)['holes'], [])
        res = H.run(stls, px=PX, passes=[{'name': 'closed', 'hide': []}, {'name': 'lid off', 'hide': ['lid']}])
        self.assertEqual(len(res['holes']), 1, res['holes'])
        self.assertTrue(all(s.startswith('lid off ') for s in res['holes'][0]['seen_from']))
        self.assertIn('lid off below', res['holes'][0]['seen_from'])
        self.assertEqual(res['holes'][0]['parts'][0], 'floor')   # the walls show round it from the side

    def test_hide_takes_patterns(self):
        stls = [('frame', self.stl('frame', FRAME)), ('car_do_not_print', self.stl('car_do_not_print', SOLID))]
        self.assertEqual(H.run(stls, px=PX)['holes'], [])     # the car behind fills the window
        code, out, _ = self.run_cli(self.dir, '--px', str(PX), '--hide', '*do_not_print')
        self.assertEqual(code, 1, out)
        self.assertIn('by frame:', out)

    def test_pictures(self):
        pics = os.path.join(self.dir, 'pics')
        self.run_cli(self.stl('frame', FRAME), '--px', str(PX), '--pictures', pics, '--json',
                     os.path.join(self.dir, 'r.json'))
        self.assertIn('holes_all_front.png', os.listdir(pics))
        self.assertNotIn('holes_all_left.png', os.listdir(pics))
        with open(os.path.join(self.dir, 'r.json')) as f:
            self.assertEqual(len(json.load(f)['holes']), 1)

    def test_bad_input_stops_with_why(self):
        stl = self.stl('frame', FRAME)
        for cfg, said in (({'plugs': [{'name': 'w', 'box': WINDOW}]}, 'has no why'),
                          ({'plugs': [{'name': 'w', 'why': 'x', 'box': WINDOW, 'stl': 'a.stl'}]}, 'one of them'),
                          ({'plugs': [{'name': 'w', 'why': 'x', 'box': [1, 1, 1, 0, 2, 2]}]}, 'each 0 below its 1'),
                          ({'plugs': [{'name': 'w', 'why': 'x', 'box': WINDOW}, {'name': 'w', 'why': 'y', 'box': WINDOW}]},
                           'two plugs are named w'),
                          ({'plug': []}, 'unknown key plug'),
                          ({'passes': [{'name': 'a'}, {'name': 'a'}]}, 'two passes are named a'),
                          ({'passes': [{'name': 'all', 'hide': ['frame']}]}, 'hides every part')):
            code, _, err = self.run_cli(stl, '--px', str(PX), '--plugs', self.plugs(cfg))
            self.assertEqual(code, 2, cfg)
            self.assertIn(said, err)
        for args, said in (([os.path.join(self.dir, 'none.stl')], 'not a file or folder'),
                           ([stl, '--px', '0'], '--px must be a number above 0'),
                           ([stl, '--px', '0.001'], 'too big')):
            code, _, err = self.run_cli(*args)
            self.assertEqual(code, 2, args)
            self.assertIn(said, err)
        bad = os.path.join(self.dir, 'bad.stl')
        with open(bad, 'w') as f:
            f.write('solid nothing\nendsolid\n')
        code, _, err = self.run_cli(bad)
        self.assertEqual(code, 2)
        self.assertIn('not an STL with triangles', err)


if __name__ == '__main__':
    unittest.main()
