"""Saved shots (pictures/shots.json) without OpenSCAD: the list's checks, the note camera as OpenSCAD's,
the crop made part of the camera, which file a shot draws, saving and retaking. OpenSCAD's drawing is
replaced by a fake one. The renders that check the camera maths for real are in test_render.py (Shots).

Run from the kit folder: python3 -m unittest discover openscad/tests
"""
import contextlib, io, json, math, os, subprocess, sys, unittest
from unittest import mock

from helpers import Folder, read_json, read_text, needs_pillow, TOOLS, rgb, size_of
import scad
import scad_pictures as sp

SCENE = ('color("#e9e9e4") import("../stl/view/box.stl");\n'
         'color("red") multmatrix([[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]]) import("../stl/view/lid_red.stl");\n'
         'import("../stl/view/lid_plain.stl");\n')
VIEW = {'parts': [{'name': 'box', 'stl': 'stl/view/box.stl', 'color': '#e9e9e4'},
                  {'name': 'lid', 'children': [{'name': 'red', 'stl': 'stl/view/lid_red.stl', 'color': 'red'},
                                               {'name': 'plain', 'stl': 'stl/view/lid_plain.stl'}]}],
        'params': {'width': 60, 'wall': 2}}
FRONT = {'position': [0, -1000, 0], 'target': [0, 0, 0], 'up': [0, 0, 1], 'view_height_mm': 600}


def said(e):
    return str(e.exception)



class Project(Folder):
    """A project as a round leaves it: the design, out/scene.scad, out/shown.json and view.json."""

    def setUp(self):
        super().setUp()
        self.design = self.write('box.scad', 'cube(10);\n')
        self.scene = self.write('out/scene.scad', SCENE)
        self.write('out/shown.json', json.dumps({'design': 'box.scad'}))
        self.write('view.json', json.dumps(VIEW))
        self.pictures = os.path.join(self.dir, 'pictures')
        self.drawn = []

    def fake_draw(self, path, png, defines, size, extra, timeout, text=None):
        # A drawing the size OpenSCAD makes: the cream background with a dark block in the middle fifth.
        from PIL import Image
        self.drawn.append(dict(path=path, defines=list(defines), size=size, extra=list(extra), text=text))
        w, h = size[0] * sp.SHARP, size[1] * sp.SHARP
        im = Image.new('RGB', (w, h), sp.BACKGROUND)
        im.paste((40, 40, 40), (int(w * 0.4), int(h * 0.4), int(w * 0.6), int(h * 0.6)))
        im.save(png)
        r = scad.Result()
        r.ok, r.out = True, png
        r.summary = {'camera': {'translation': [0, 0, 0], 'distance': 100, 'fov': 22.5}}
        return r

    def main(self, *args):
        """Runs the tool in this process with OpenSCAD faked. Returns (exit code, what it printed)."""
        out = io.StringIO()
        code = 0
        # Drawn at the end size (SHARP 1), so a fake 1600 x 1200 picture is quick.
        with mock.patch.object(sp, 'draw', self.fake_draw), mock.patch.object(scad, 'manifold', return_value=True), \
                mock.patch.object(sp, 'SHARP', 1), mock.patch.object(sys, 'argv', ['scad_pictures.py'] + list(args)), \
                contextlib.redirect_stdout(out):
            try:
                sp.main()
            except SystemExit as e:
                code = e.code if isinstance(e.code, int) else (0 if e.code is None else e.code)
        return code, out.getvalue()

    def shots(self, data):
        os.makedirs(self.pictures, exist_ok=True)
        p = os.path.join(self.pictures, 'shots.json')
        with open(p, 'w', encoding='utf8') as f:
            f.write(data if isinstance(data, str) else json.dumps(data))
        return p


class TheList(Project):
    def stops(self, data, *words):
        with self.assertRaises(SystemExit) as e:
            sp.read_shots(self.shots(data))
        for w in words:
            self.assertIn(w, said(e))
        return said(e)

    def test_a_good_list_reads(self):
        data = {'design': 'box.scad', 'shots': [
            {'name': 'gallery/iso', 'view': 'iso'},
            {'name': 'gallery/close', 'camera': {'eye': [120, -80, 60], 'target': [0, 0, 10]}, 'part': 'lid',
             'values': {'wall': 2.4, '$fn': 64}, 'size': [800, 600], 'crop': [0.1, 0.2, 0.6, 0.5]},
            {'name': 'as_seen', 'camera': dict(FRONT), 'hide': ['lid'], 'see_through': ['box'],
             'from_note': 'notes/a.json'}]}
        self.assertEqual(sp.read_shots(self.shots(data)), data)

    def test_an_unknown_key_says_the_shot_and_the_key(self):
        # A typo never drops a crop without a word.
        self.stops({'shots': [{'name': 'gallery/iso', 'view': 'iso', 'crpo': [0, 0, 1, 1]}]},
                   '"gallery/iso"', '"crpo"', 'crop')
        self.stops({'shot': []}, 'shots')
        self.stops({'shots': [], 'desing': 'x.scad'}, '"desing"')

    def test_nan_infinity_and_huge_numbers_stop(self):
        for text in ('{"shots": [{"name": "a", "view": "iso", "values": {"wall": NaN}}]}',
                     '{"shots": [{"name": "a", "view": "iso", "values": {"wall": -Infinity}}]}',
                     '{"shots": [{"name": "a", "view": "iso", "values": {"wall": 1e999}}]}'):
            with self.subTest(text):
                self.stops(text, "can't be read as JSON")
        far = {'position': [1e308, 0, 0], 'target': [-1e308, 0, 0], 'up': [0, 0, 1], 'view_height_mm': 10}
        self.stops({'shots': [{'name': 'a', 'camera': far}]}, '"a"', 'too big to draw')

    def test_a_whole_number_too_big_for_a_float_stops_in_plain_words(self):
        # JSON reads 1 followed by 400 zeros as a whole number, not a float: never a traceback.
        big = '1' + '0' * 400
        for shot in ('{"name": "a", "camera": {"eye": [%s, 0, 0], "target": [0, 0, 0]}}' % big,
                     '{"name": "a", "camera": {"position": [0, -10, 0], "target": [0, 0, 0], "up": [0, 0, 1], '
                     '"view_height_mm": %s}}' % big,
                     '{"name": "a", "view": "iso", "crop": [0, 0, %s, 1]}' % big):
            with self.subTest(shot[:60]):
                self.stops('{"shots": [%s]}' % shot, '"a"')
        self.stops('{"shots": [{"name": "a", "view": "iso", "values": {"wall": [1, %s]}}]}' % big,
                   '"a"', 'values wall', "can't read this number")

    def test_a_picture_and_a_folder_of_one_name_stop(self):
        # Shot "x" is x.png, and shot "x.png/y" needs x.png as a folder: one of them could never be written.
        self.stops({'shots': [{'name': 'g/x', 'view': 'iso'}, {'name': 'G/X.png/y', 'view': 'top'}]},
                   '"g/x"', '"G/X.png/y"', 'as a folder')
        self.stops({'shots': [{'name': 'x.png/y', 'view': 'top'}, {'name': 'x', 'view': 'iso'}]}, 'as a folder')
        self.assertTrue(sp.read_shots(self.shots({'shots': [{'name': 'x', 'view': 'iso'},
                                                             {'name': 'x/y', 'view': 'top'}]})))

    def test_names_that_are_one_file_on_a_mac_stop(self):
        # "café" with one accented letter and with e plus a combining accent: one file on a Mac.
        self.stops({'shots': [{'name': 'caf\u00e9', 'view': 'iso'}, {'name': 'Cafe\u0301', 'view': 'top'}]},
                   'two shots are called')

    def test_a_crop_too_small_to_hold_a_pixel_stops(self):
        self.stops({'shots': [{'name': 'a', 'view': 'iso', 'crop': [0, 0, 0.0001, 0.0001]}]},
                   '"a"', 'less than 8 pixels')
        self.assertTrue(sp.read_shots(self.shots({'shots': [
            {'name': 'a', 'view': 'iso', 'size': [100, 100], 'crop': [0, 0, 0.08, 0.08]}]})))

    def test_a_design_outside_the_folder_stops(self):
        for design in ('../../x.scad', '/etc/x.scad', 'a/../../x.scad'):
            with self.subTest(design):
                self.stops({'design': design, 'shots': [{'name': 'a', 'view': 'iso'}]}, 'design', '..')

    def test_a_shot_needs_a_view_or_a_camera_and_not_both(self):
        self.stops({'shots': [{'name': 'a'}]}, '"a"', 'view', 'camera')
        self.stops({'shots': [{'name': 'a', 'view': 'iso', 'camera': {'eye': [1, 1, 1], 'target': [0, 0, 0]}}]},
                   'one of')
        self.stops({'shots': [{'name': 'a', 'view': 'isometric'}]}, '"isometric"', 'iso, front')
        self.stops({'shots': [{'view': 'iso'}]}, 'name')

    def test_a_bad_camera_says_how_to_write_one(self):
        for cam in ({'eye': [1, 1], 'target': [0, 0, 0]}, {'eye': [1, 1, 1]}, {'position': [0, 0, 1]},
                    dict(FRONT, view_height_mm=0), dict(FRONT, up=[0, 1, 0]), {'eye': [1, 2, 3], 'target': [1, 2, 3]},
                    dict(FRONT, extra=1), {'eye': [1, 'a', 3], 'target': [0, 0, 0]}):
            with self.subTest(cam):
                self.stops({'shots': [{'name': 'a', 'camera': cam}]}, '"a"', 'camera')

    def test_case_twins_are_the_same_name(self):
        # macOS ignores capitals in file names: Gallery/Iso and gallery/iso would be one file.
        self.stops({'shots': [{'name': 'gallery/iso', 'view': 'iso'}, {'name': 'Gallery/Iso', 'view': 'front'}]},
                   '"gallery/iso"', '"Gallery/Iso"', 'capitals')

    def test_bad_sizes_stop(self):
        for size in ([0, 100], [100], [100, 3001], [1.5, 100], '1600x1200', [True, 100]):
            with self.subTest(size):
                self.stops({'shots': [{'name': 'a', 'view': 'iso', 'size': size}]}, '"a"', 'size', '3000')

    def test_names_that_leave_the_folder_stop(self):
        for name in ('../away', 'a/../../b', '/etc/x', 'a\\b', 'a//b', 'a/', '', 'C:x', './a', 'a\nb', 7):
            with self.subTest(name):
                self.stops({'shots': [{'name': name, 'view': 'iso'}]}, 'name', '"/" between folders')

    def test_a_crop_outside_the_picture_stops(self):
        for crop in ([0.5, 0, 0.6, 1], [-0.1, 0, 0.5, 0.5], [0, 0, 0, 0.5], [0, 0, 1], [0, 0, 1, 1.2], ['0', 0, 1, 1]):
            with self.subTest(crop):
                self.stops({'shots': [{'name': 'a', 'view': 'iso', 'crop': crop}]}, '"a"', 'crop', 'from 0 to 1')

    def test_values_are_names_and_values(self):
        for v in ({'1x': 2}, {'a b': 2}, [['a', 1]], {'a': {'b': 1}}):
            with self.subTest(v):
                self.stops({'shots': [{'name': 'a', 'view': 'iso', 'values': v}]}, '"a"', 'values')

    def test_values_or_a_part_with_hidden_parts_stop(self):
        # Those draw the design; hide and see_through take the round's meshes.
        self.stops({'shots': [{'name': 'a', 'view': 'iso', 'values': {'w': 1}, 'hide': ['lid']}]}, 'round')
        self.stops({'shots': [{'name': 'a', 'view': 'iso', 'part': 'lid', 'see_through': ['box']}]}, 'part')

    def test_a_broken_list_says_so(self):
        self.stops('{"shots": [', "can't be read")
        with self.assertRaises(SystemExit) as e:
            sp.read_shots(os.path.join(self.dir, 'none.json'))
        self.assertIn('--save-shot', said(e))


class NoteCamera(unittest.TestCase):
    """The note's camera as OpenSCAD's gimbal angles, against angles worked out by hand from OpenSCAD's
    own words for its camera: rx 0 looks straight down, rx 90 looks from the front (from -y), rz turns the
    camera round the z axis toward +x, ry tilts the picture. The kit's named views give the same numbers."""

    def angles(self, position, up, target=(0, 0, 0)):
        return sp.gimbal({'position': list(position), 'target': list(target), 'up': list(up), 'view_height_mm': 1})

    def same(self, got, want):
        for g, w in zip(got, want):
            self.assertAlmostEqual(g, w, places=3, msg='%s, not %s' % (got, want))

    def test_top_front_side_and_back(self):
        self.same(self.angles((0, 0, 100), (0, 1, 0)), (0, 0, 0))
        self.same(self.angles((0, -100, 0), (0, 0, 1)), sp.VIEWS['front'])
        self.same(self.angles((100, 0, 0), (0, 0, 1)), sp.VIEWS['side'])
        self.same(self.angles((0, 100, 0), (0, 0, 1)), sp.VIEWS['back'])
        self.same(self.angles((5, -100, 7), (0, 0, 1), target=(5, 0, 7)), (90, 0, 0))   # the target doesn't turn it

    def test_a_tilt_of_30_degrees(self):
        # From the front with up leaning 30 degrees toward +x: the picture is tilted 30 degrees.
        c = math.sqrt(3) / 2
        self.same(self.angles((0, -100, 0), (0.5, 0, c)), (90, 30, 0))
        self.same(self.angles((0, -100, 0), (-0.5, 0, c)), (90, -30, 0))

    def test_a_corner_view(self):
        # From (1, -1, 1): 54.7356 degrees down from straight above (the cube's corner, acos(1/sqrt 3)),
        # turned 45 degrees from the front toward +x.
        self.same(self.angles((100, -100, 100), (0, 0, 1)), (54.7356, 0, 45))
        # up saved to 3 decimals and not quite square to the direction: squared first.
        self.same(self.angles((100, -100, 100), (-0.408, 0.408, 0.816)), (54.7356, 0, 45))

    def test_a_quarter_turn_tilt(self):
        # up along +x or -x from the front: the picture turned a quarter, ry = 90 or -90. x and z turn
        # about the same line there, so rz takes 0.
        self.same(self.angles((0, -100, 0), (1, 0, 0)), (90, 90, 0))
        self.same(self.angles((0, -100, 0), (-1, 0, 0)), (90, -90, 0))

    def test_the_angles_give_back_the_camera(self):
        # OpenSCAD turns the scene by Rx(90 - rx)·Ry(-ry)·Rz(-rz); that matrix's rows must be the camera's
        # right, the way it looks and its up. A quarter-turn roll seen from a diagonal once took the
        # general branch on rounding noise and looked the wrong way.
        def turn(axis, a):
            c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
            return {'x': [[1, 0, 0], [0, c, -s], [0, s, c]], 'y': [[c, 0, s], [0, 1, 0], [-s, 0, c]],
                    'z': [[c, -s, 0], [s, c, 0], [0, 0, 1]]}[axis]
        times = lambda A, B: [[sum(A[i][k] * B[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
        for pos, up in (((300, -800, 400), (0, 0, 1)), ((0, -100, 0), (1, 0, 0)), ((-1000, 1000, 0), (1, 1, 0)),
                        ((-1000, 1000, 0), (1, 1, 1e-4)), ((1000, 2000, 0), (2, -1, 0)), ((1, 1, 0), (1, -1, 0)),
                        ((200, -50, -300), (0.3, 0.2, 1)), ((0, 0, 500), (0, 1, 0))):
            with self.subTest(pos=pos, up=up):
                cam = {'position': list(pos), 'target': [0, 0, 0], 'up': list(up), 'view_height_mm': 10}
                rx, ry, rz = sp.gimbal(cam)
                b, r, u = sp.frame(cam)
                m = times(times(turn('x', 90 - rx), turn('y', -ry)), turn('z', -rz))
                for row, want in zip(m, (r, [-x for x in b], u)):
                    for got, w in zip(row, want):
                        self.assertAlmostEqual(got, w, places=6)

    def test_the_distance_gives_the_height(self):
        # An ortho picture is 2·d·tan(11.25°) mm high: 100 mm takes d = 100 / (2 × 0.198912) = 251.367.
        args = sp.note_args(dict(FRONT, position=[1, -998, 3], target=[1, 2, 3], view_height_mm=100))
        self.assertEqual(args[1], '--projection=ortho')
        nums = [float(x) for x in args[0][len('--camera='):].split(',')]
        self.assertEqual(nums[:3], [1, 2, 3])
        self.assertAlmostEqual(nums[3], 90)
        self.assertAlmostEqual(nums[6], 251.367, places=3)

    def test_on_an_axis(self):
        self.assertTrue(sp.on_axis(FRONT))
        self.assertTrue(sp.on_axis(dict(FRONT, position=[0, -1000, 10])))      # 0.6 degrees off
        self.assertFalse(sp.on_axis(dict(FRONT, position=[0, -1000, 30])))     # 1.7 degrees off


class FromNote(unittest.TestCase):
    def test_the_crop_becomes_the_camera(self):
        # From the front, 0.5 mm a pixel, the whole picture 1600 x 1200 (600 mm high). The crop's middle
        # is at (1000, 250): 200 px right and 350 px up from the picture's, so 100 mm along +x and 175 mm
        # along +z. Its 300 px are 150 mm.
        note = {'camera': FRONT, 'image': {'width': 400, 'height': 300, 'mm_per_px': 0.5},
                'crop': {'x': 800, 'y': 100, 'width': 400, 'height': 300, 'full_width': 1600,
                         'full_height': 1200}}
        shot, _ = sp.from_note(note)
        cam = shot['camera']
        self.assertEqual(cam['target'], [100, 0, 175])
        self.assertEqual(cam['position'], [100, -1000, 175])
        self.assertEqual(cam['view_height_mm'], 150)
        self.assertNotIn('size', shot, '4:3 is the usual 1600 x 1200')
        self.assertNotIn('crop', shot, "a note's crop is in the camera, never a crop step")
        # A tall crop: 1600 on its long side.
        note['crop'].update(width=300, height=600)
        self.assertEqual(sp.from_note(note)[0]['size'], [800, 1600])

    def test_the_crop_reads_the_whole_pictures_height(self):
        # The viewer writes full_height; a picture 1000 px high puts the crop's middle 100 px lower down
        # than the camera's 1200 px would (the 600 mm the camera shows at 0.5 mm a pixel).
        note = {'camera': FRONT, 'image': {'width': 400, 'height': 300, 'mm_per_px': 0.5},
                'crop': {'x': 800, 'y': 100, 'width': 400, 'height': 300, 'full_width': 1600,
                         'full_height': 1000}}
        self.assertEqual(sp.from_note(note)[0]['camera']['target'], [100, 0, 125])
        del note['crop']['full_height']
        self.assertEqual(sp.from_note(note)[0]['camera']['target'], [100, 0, 175])

    def test_a_crop_without_its_scale_or_with_a_negative_corner_stops(self):
        for note in ({'camera': FRONT, 'image': {'width': 400, 'height': 300},
                      'crop': {'x': 0, 'y': 0, 'width': 400, 'height': 300, 'full_width': 1600}},
                     {'camera': FRONT, 'image': {'width': 400, 'height': 300, 'mm_per_px': 0.5},
                      'crop': {'x': -5, 'y': 0, 'width': 400, 'height': 300, 'full_width': 1600}}):
            with self.subTest(note['crop']['x']):
                with self.assertRaises(SystemExit) as e:
                    sp.from_note(note)
                self.assertIn('cropped', said(e))

    def test_no_crop_keeps_the_pictures_shape(self):
        shot, _ = sp.from_note({'camera': FRONT, 'image': {'width': 1260, 'height': 1600, 'mm_per_px': 0.4}})
        self.assertEqual(shot['size'], [1260, 1600])
        self.assertEqual(shot['camera'], FRONT)

    def test_a_crop_without_the_whole_width_stops(self):
        # Today's viewer saves the crop's size, not the whole picture's: where the crop sat is lost.
        with self.assertRaises(SystemExit) as e:
            sp.from_note({'camera': FRONT, 'image': {'width': 400, 'height': 300, 'mm_per_px': 0.5},
                          'crop': {'x': 800, 'y': 100, 'width': 400, 'height': 300}})
        self.assertIn('without a crop', said(e))
        self.assertIn('"crop"', said(e))

    def test_hidden_and_see_through_parts(self):
        leaves = sp.leaves(VIEW['parts'])
        note = {'camera': FRONT, 'parts': {'shown': ['box'], 'see_through': ['lid / red'],
                                           'hidden': ['lid / plain', 'Canopy / glass']}}
        shot, dropped = sp.from_note(note, known=leaves)
        self.assertEqual(shot['hide'], ['lid / plain'])
        self.assertEqual(shot['see_through'], ['lid / red'])
        self.assertEqual(dropped, ['Canopy / glass'])

    def test_only_the_values_the_person_changed(self):
        note = {'camera': FRONT, 'params': {'width': 60, 'wall': 2},
                'customizer_values': {'width': 70, 'wall': 2, 'lid_angle': 40}}
        self.assertEqual(sp.from_note(note)[0]['values'], {'width': 70, 'lid_angle': 40})
        self.assertNotIn('values', sp.from_note(dict(note, customizer_values=None))[0])

    def test_a_note_names_the_values_the_person_changed(self):
        # The viewer writes every setting into customizer_values; customizer_changed is what moved.
        note = {'camera': FRONT, 'params': {'hinge': 0},
                'customizer_values': {'lid_gap': 0.3, 'hinge': 30, 'part': 'all'},
                'customizer_changed': {'hinge': 30}}
        self.assertEqual(sp.from_note(note)[0]['values'], {'hinge': 30})
        self.assertNotIn('values', sp.from_note(dict(note, customizer_changed={}))[0])

    def test_a_note_with_changed_values_and_hidden_parts_says_what_to_do(self):
        note = {'camera': FRONT, 'customizer_changed': {'hinge': 30}, 'parts': {'hidden': ['lid']}}
        with self.assertRaises(SystemExit) as e:
            sp.from_note(note)
        self.assertIn('hinge', said(e))
        self.assertIn('Run a round with those values', said(e))
        self.assertNotIn('leave out hide', said(e))

    def test_notes_with_no_3d_camera_stop(self):
        research = {'research': {'part': 'lid', 'on': 'photo'}, 'png': 'x.png', 'marks': []}
        words = {'research': {'part': 'lid', 'on': 'paper'}, 'text': 'the lid is too thin'}
        for note in (research, words, {'camera': {'position': [0, 0, 1]}}, []):
            with self.subTest(note):
                with self.assertRaises(SystemExit) as e:
                    sp.from_note(note)
                self.assertIn('no 3D camera', said(e))
                self.assertIn('--camera', said(e))


@needs_pillow
class Drawing(Project):
    def test_a_note_shot_draws_once_and_keeps_the_whole_frame(self):
        # No fill() to zoom, no crop to the model, no --viewall: the framing is the camera's.
        from PIL import Image
        png = os.path.join(self.dir, 'n.png')
        with mock.patch.object(sp, 'draw', self.fake_draw), mock.patch.object(sp, 'fill') as fill:
            r, mmpx = sp.shoot(self.scene, png, note=dict(FRONT), size=(400, 300))
            self.assertTrue(r.ok)
            fill.assert_not_called()
            self.assertEqual(len(self.drawn), 1)
            self.assertFalse(any(x in a for a in self.drawn[0]['extra'] for x in ('--viewall', '--autocenter')))
            self.assertEqual(mmpx, 600 / 300, 'looks along an axis: a scale bar')
            self.assertEqual(size_of(png), (400, 300 + 60), 'the whole frame, and the bar under it')
            # Off an axis: no bar, the frame exactly.
            sp.shoot(self.scene, png, note=dict(FRONT, position=[300, -1000, 200]), size=(400, 300))
            self.assertEqual(size_of(png), (400, 300))

    def test_an_eye_shot_keeps_the_whole_frame_too(self):
        from PIL import Image
        png = os.path.join(self.dir, 'e.png')
        with mock.patch.object(sp, 'draw', self.fake_draw):
            sp.shoot(self.scene, png, camera='100,-100,100,0,0,0', size=(400, 300), whole=True)
            self.assertEqual(size_of(png), (400, 300))
            sp.shoot(self.scene, png, camera='100,-100,100,0,0,0', size=(400, 300))
        self.assertLess(size_of(png), (400, 300), 'without whole, cropped to the model as before')
        self.assertEqual(len(self.drawn), 2)

    def test_a_named_view_still_fits_and_crops(self):
        from PIL import Image
        png = os.path.join(self.dir, 'v.png')
        with mock.patch.object(sp, 'draw', self.fake_draw):
            sp.shoot(self.scene, png, 'iso', size=(400, 300))
        self.assertLess(size_of(png), (400, 300))

    def test_a_crop_lands_on_its_pixels(self):
        # A 400 x 300 picture, white with a red block at x 100 to 199, y 60 to 149: the crop
        # [0.25, 0.2, 0.25, 0.3] is exactly that block.
        from PIL import Image
        png = os.path.join(self.dir, 'c.png')
        im = Image.new('RGB', (400, 300), sp.BACKGROUND)
        im.paste((255, 0, 0), (100, 60, 200, 150))
        im.save(png)
        sp.finish(png, None, (400, 300), crop=[0.25, 0.2, 0.25, 0.3])
        out = rgb(png)
        self.assertEqual(out.size, (100, 90))
        self.assertEqual(out.getcolors(), [(100 * 90, (255, 0, 0))])


class WhichFile(Project):
    def take(self, shot, file=None):
        seen = []
        fake = lambda path, png, *a, **kw: seen.append(dict(path=path, args=a, kw=kw)) or (scad.Result(), None)
        where = sp.Project(file or self.scene)
        with mock.patch.object(sp, 'shoot', fake), mock.patch.object(scad, 'manifold', return_value=True):
            sp.take(shot, where, self.pictures)
        return seen[0]

    def test_a_hand_written_crop_reaches_the_drawing(self):
        # A crop in shots.json is never dropped on the way: an eye shot and a named view both pass it on.
        for shot in ({'name': 'a', 'view': 'front', 'crop': [0.1, 0.2, 0.5, 0.4]},
                     {'name': 'a', 'camera': {'eye': [120, -80, 60], 'target': [0, 0, 10]}, 'crop': [0.1, 0.2, 0.5, 0.4]},
                     {'name': 'a', 'camera': dict(FRONT), 'crop': [0.1, 0.2, 0.5, 0.4]}):
            with self.subTest(sorted(shot)):
                self.assertEqual(self.take(shot)['kw'].get('crop'), [0.1, 0.2, 0.5, 0.4])

    def test_a_plain_shot_draws_the_scene(self):
        got = self.take({'name': 'a', 'view': 'front'})
        self.assertEqual(got['path'], self.scene)
        self.assertEqual(got['args'][1], [])

    def test_a_part_or_values_draw_the_design(self):
        got = self.take({'name': 'a', 'view': 'iso', 'part': 'lid', 'values': {'wall': 2.4}})
        self.assertEqual(os.path.realpath(got['path']), os.path.realpath(self.design))
        self.assertEqual(got['args'][1], [('wall', 2.4), ('part', 'lid')])
        # The list's design wins over the round's.
        other = self.write('other.scad', 'cube(5);\n')
        where = sp.Project(self.scene, 'other.scad')
        self.assertEqual(os.path.realpath(where.design()), os.path.realpath(other))

    def test_the_design_needs_manifold(self):
        with mock.patch.object(scad, 'manifold', return_value=False), self.assertRaises(SystemExit) as e:
            sp.take({'name': 'a', 'view': 'iso', 'values': {'wall': 3}}, sp.Project(self.scene), self.pictures)
        self.assertIn('Manifold', said(e))

    def test_no_design_to_find_says_what_to_do(self):
        os.remove(os.path.join(self.dir, 'out', 'shown.json'))
        with self.assertRaises(SystemExit) as e:
            sp.Project(self.scene).design()
        self.assertIn('"design"', said(e))

    def test_hidden_and_see_through_parts_make_a_scene_of_their_own(self):
        got = self.take({'name': 'a', 'camera': dict(FRONT), 'hide': ['lid / plain'], 'see_through': ['lid']})
        self.assertEqual(got['path'], self.scene)
        text = got['kw']['text'].splitlines()
        self.assertEqual(text, ['color("#e9e9e4") import("../stl/view/box.stl");',
                                'color("red", 0.3) multmatrix([[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]]) '
                                'import("../stl/view/lid_red.stl");'])
        got = self.take({'name': 'a', 'camera': dict(FRONT), 'see_through': ['lid / plain']})
        self.assertIn('color("#d8d8d0", 0.3) import("../stl/view/lid_plain.stl");', got['kw']['text'])
        self.assertEqual(read_text(self.scene), SCENE, 'the round\'s scene is left as it was')

    def test_an_unknown_part_says_the_names(self):
        with self.assertRaises(SystemExit) as e:
            self.take({'name': 'a', 'view': 'iso', 'hide': ['lidd']})
        self.assertIn('"lidd"', said(e))
        self.assertIn('"box"', said(e))

    def test_scene_or_design(self):
        self.assertTrue(sp.is_scene(self.scene))
        self.assertFalse(sp.is_scene(self.design))
        self.assertFalse(sp.is_scene(os.path.join(self.dir, 'none.scad')))
        where = sp.Project(self.scene)
        self.assertEqual(os.path.realpath(where.project), os.path.realpath(self.dir))
        self.assertEqual(os.path.realpath(sp.Project(self.design).project), os.path.realpath(self.dir))

    def test_a_design_kept_in_a_folder_called_out_is_its_own_project(self):
        # As scad_run takes it: only a round's scene in out/ belongs to the folder above.
        d = self.write('out/d.scad', 'cube(3);\n')
        self.assertEqual(os.path.realpath(sp.Project(d).project), os.path.realpath(os.path.join(self.dir, 'out')))
        self.assertEqual(os.path.realpath(sp.Project(self.scene).project), os.path.realpath(self.dir))

    @unittest.skipUnless(hasattr(os, 'symlink'), 'no links here')
    def test_a_design_through_a_linked_folder_is_refused(self):
        away = self.dir + '-away'
        os.makedirs(away)
        self.addCleanup(lambda: __import__('shutil').rmtree(away, ignore_errors=True))
        with open(os.path.join(away, 'd.scad'), 'w') as f:
            f.write('cube(10);\n')
        os.symlink(away, os.path.join(self.dir, 'sub'))
        for where in (sp.Project(self.scene, 'sub/d.scad'), sp.Project(self.scene)):
            if not where.listed:
                self.write('out/shown.json', json.dumps({'design': 'sub/d.scad'}))
            with self.subTest(listed=where.listed):
                with self.assertRaises(SystemExit) as e:
                    where.design()
                self.assertIn('link', said(e))

    def test_only_a_scene_line_is_a_scene_line(self):
        # A design whose one line runs from one import to another is no scene: its path stops at its own quote,
        # its color and its move at their own brackets.
        for text in ('import("a.stl"); cube(1); import("b.stl");\n',
                     'color("red") cube(1); color("x") import("a.stl");\n',
                     'multmatrix([[1,0,0,0]]) cube(1); multmatrix([[1,0,0,0]]) import("a.stl");\n'):
            with self.subTest(text):
                self.assertFalse(sp.is_scene(self.write('d.scad', text)))
        self.assertTrue(sp.is_scene(self.write('d.scad', 'color("red", 0.3) multmatrix([[1,0,0,0],[0,1,0,0]]) '
                                                        'import("../stl/a) b \\"c\\".stl");\n')))


@needs_pillow
class Command(Project):
    def test_d_and_part_on_a_scene_stop(self):
        for flags in (['-D', 'wall=3'], ['--part', 'lid']):
            with self.subTest(flags):
                code, out = self.main(self.scene, os.path.join(self.dir, 'pics'), *flags)
                self.assertNotEqual(code, 0)
                self.assertEqual(self.drawn, [])
        with self.assertRaises(SystemExit) as e:
            with mock.patch.object(sys, 'argv', ['x', self.scene, self.dir, '-D', 'wall=3']):
                sp.main()
        self.assertIn('change nothing', said(e))
        self.assertIn('design file', said(e))

    def test_outdir_is_needed_only_for_plain_views(self):
        with self.assertRaises(SystemExit) as e:
            with mock.patch.object(sys, 'argv', ['x', self.scene]):
                sp.main()
        self.assertIn('OUTDIR', said(e))
        self.assertIn('--save-shot', said(e))
        code, out = self.main(self.scene, '--views', 'front', '--save-shot')
        self.assertEqual(code, 0, out)
        self.assertTrue(os.path.exists(os.path.join(self.pictures, 'model_front.png')))
        code, out = self.main(self.scene, '--shots', os.path.join(self.pictures, 'shots.json'))
        self.assertEqual(code, 0, out)

    def test_save_shot_outside_pictures_stops(self):
        with self.assertRaises(SystemExit) as e:
            with mock.patch.object(sys, 'argv', ['x', self.scene, self.dir, '--save-shot']):
                sp.main()
        self.assertIn('pictures', said(e))

    def test_save_writes_replaces_and_keeps_the_order(self):
        lst = os.path.join(self.pictures, 'shots.json')
        self.assertEqual(self.main(self.scene, '--views', 'iso,front', '--save-shot')[0], 0)
        self.assertEqual(self.main(self.scene, os.path.join(self.pictures, 'gallery'), '--camera', '120,-80,60,0,0,10',
                                   '--name', 'close', '--save-shot', '--size', '800x600')[0], 0)
        self.assertEqual([s['name'] for s in read_json(lst)['shots']], ['model_iso', 'model_front', 'gallery/close'])
        self.assertEqual(read_json(lst)['shots'][2], {'name': 'gallery/close', 'size': [800, 600],
                                                      'camera': {'eye': [120, -80, 60], 'target': [0, 0, 10]}})
        # The same name (capitals aside) replaces it where it stands.
        self.assertEqual(self.main(self.scene, '--views', 'iso', '--save-shot', '--size', '400x300')[0], 0)
        shots = read_json(lst)['shots']
        self.assertEqual([s['name'] for s in shots], ['model_iso', 'model_front', 'gallery/close'])
        self.assertEqual(shots[0], {'name': 'model_iso', 'view': 'iso', 'size': [400, 300]})
        # One shot to a line.
        self.assertEqual(len(read_text(lst).splitlines()), 3 + 4)

    def test_the_same_name_in_other_capitals_replaces_it(self):
        lst = os.path.join(self.pictures, 'shots.json')
        for name in ('close', 'Close'):
            self.assertEqual(self.main(self.scene, os.path.join(self.pictures, 'gallery'), '--camera',
                                       '120,-80,60,0,0,10', '--name', name, '--save-shot')[0], 0)
        self.assertEqual([s['name'] for s in read_json(lst)['shots']], ['gallery/Close'])
        sp.read_shots(lst)

    def test_a_broken_list_is_never_written_over(self):
        lst = self.shots('{"shots": [{"name": "mine", "view": "iso"},')
        code, out = self.main(self.scene, '--views', 'iso', '--save-shot')
        self.assertNotEqual(code, 0)
        self.assertEqual(read_text(lst), '{"shots": [{"name": "mine", "view": "iso"},')

    def test_a_design_shot_names_the_design_when_it_isnt_the_rounds(self):
        other = self.write('other.scad', 'cube(5);\n')
        code, out = self.main(other, '--views', 'iso', '-D', 'wall=3', '--save-shot')
        self.assertEqual(code, 0, out)
        data = read_json(os.path.join(self.pictures, 'shots.json'))
        self.assertEqual(data['design'], 'other.scad')
        self.assertEqual(data['shots'], [{'name': 'model_iso', 'view': 'iso',
                                          'values': {'wall': 3}}])
        # The round's own design needs no name: out/shown.json has it.
        os.remove(os.path.join(self.pictures, 'shots.json'))
        self.assertEqual(self.main(self.design, '--views', 'iso', '-D', 'wall=3', '--save-shot')[0], 0)
        self.assertNotIn('design', read_json(os.path.join(self.pictures, 'shots.json')))

    def test_shots_with_names_draw_only_those(self):
        self.shots({'shots': [{'name': 'a', 'view': 'iso'}, {'name': 'g/b', 'view': 'front'},
                              {'name': 'c', 'camera': dict(FRONT)}]})
        lst = os.path.join(self.pictures, 'shots.json')
        code, out = self.main(self.scene, '--shots', lst, 'G/B', 'c')
        self.assertEqual(code, 0, out)
        self.assertEqual(out.split(), [os.path.join(self.pictures, 'g', 'b.png'), os.path.join(self.pictures, 'c.png')])
        self.assertFalse(os.path.exists(os.path.join(self.pictures, 'a.png')))
        with self.assertRaises(SystemExit) as e:
            with mock.patch.object(sys, 'argv', ['x', self.scene, '--shots', lst, 'a', 'nope']):
                sp.main()
        self.assertIn('nope', said(e))
        self.assertIn('a, g/b, c', said(e))
        # All of them: one line each.
        self.drawn.clear()
        code, out = self.main(self.scene, '--shots', lst)
        self.assertEqual(len(out.splitlines()), 3)

    def test_one_broken_shot_fails_alone(self):
        self.shots({'shots': [{'name': 'a', 'view': 'iso'}, {'name': 'b', 'view': 'iso', 'hide': ['nope']}]})
        code, out = self.main(self.scene, '--shots', os.path.join(self.pictures, 'shots.json'))
        self.assertEqual(code, 1)
        self.assertIn('a.png', out.splitlines()[0])
        self.assertIn('FAILED b', out)
        self.assertIn('"nope"', out)

    def test_the_cost_of_drawing_the_design_is_said_first(self):
        self.shots({'shots': [{'name': 'a', 'view': 'iso', 'values': {'wall': 3}}, {'name': 'b', 'view': 'iso'}]})
        code, out = self.main(self.scene, '--shots', os.path.join(self.pictures, 'shots.json'))
        self.assertEqual(code, 0, out)
        self.assertIn('1 of these shots draws the design itself', out.splitlines()[0])
        self.assertIn('up to 5', out.splitlines()[0])

    def test_shots_takes_no_other_options(self):
        lst = self.shots({'shots': [{'name': 'a', 'view': 'iso'}]})
        for flags in (['--views', 'iso'], ['--size', '10x10'], ['--save-shot'], [self.dir]):
            with self.subTest(flags):
                with self.assertRaises(SystemExit) as e:
                    with mock.patch.object(sys, 'argv', ['x', self.scene] + flags + ['--shots', lst]):
                        sp.main()
                self.assertIn('--shots', said(e))

    def test_a_note_becomes_a_shot(self):
        self.write('notes/n.json', json.dumps({
            'image': {'width': 800, 'height': 600, 'mm_per_px': 0.75}, 'crop': None, 'camera': dict(FRONT),
            'parts': {'shown': ['box'], 'see_through': ['lid / red'], 'hidden': ['lid / plain', 'old / part']},
            'params': VIEW['params'], 'customizer_values': None}))
        code, out = self.main(self.scene, '--shot-from-note', os.path.join(self.dir, 'notes', 'n.json'),
                              '--name', 'gallery/as_seen')
        self.assertEqual(code, 0, out)
        self.assertIn('left out 1', out)
        self.assertIn('old / part', out)
        self.assertIn('saved as "gallery/as_seen"', out)
        shot = read_json(os.path.join(self.pictures, 'shots.json'))['shots'][0]
        self.assertEqual(shot, {'name': 'gallery/as_seen', 'camera': FRONT, 'hide': ['lid / plain'],
                                'see_through': ['lid / red'], 'from_note': 'notes/n.json'})
        self.assertEqual(len(self.drawn), 1)
        self.assertNotIn('lid_plain', self.drawn[0]['text'])

    def test_a_note_with_no_camera_stops_before_drawing(self):
        self.write('notes/r.json', json.dumps({'research': {'part': 'lid'}, 'png': 'r.png'}))
        with self.assertRaises(SystemExit) as e:
            with mock.patch.object(sys, 'argv', ['x', self.scene, '--shot-from-note',
                                                 os.path.join(self.dir, 'notes', 'r.json'), '--name', 'r']):
                sp.main()
        self.assertIn('no 3D camera', said(e))
        self.assertFalse(os.path.exists(os.path.join(self.pictures, 'shots.json')))

    def test_a_value_openscad_cant_read_is_never_drawn_or_saved(self):
        for value in ('nan', 'inf', '1e999'):
            with self.subTest(value):
                code, out = self.main(self.design, '--views', 'iso', '-D', 'wall=' + value, '--save-shot')
                self.assertNotEqual(code, 0)
                self.assertEqual(self.drawn, [])
                self.assertFalse(os.path.exists(os.path.join(self.pictures, 'shots.json')))

    def test_a_list_from_another_project_is_not_retaken_here(self):
        # Its pictures would land beside it, drawn from this project's design.
        os.makedirs(os.path.join(self.dir, 'elsewhere'))
        lst = os.path.join(self.dir, 'elsewhere', 'shots.json')
        with open(lst, 'w') as f:
            json.dump({'shots': [{'name': 'a', 'view': 'iso'}]}, f)
        with self.assertRaises(SystemExit) as e:
            with mock.patch.object(sys, 'argv', ['x', self.scene, '--shots', lst]):
                sp.main()
        self.assertIn("isn't in the project's pictures/", said(e))
        self.assertEqual(self.drawn, [])

    def note(self, name='v.json'):
        # A note that changed the wall: its shot draws the design.
        self.write('notes/' + name, json.dumps({'image': {'width': 800, 'height': 600}, 'crop': None,
                                                'camera': dict(FRONT), 'customizer_changed': {'wall': 3}}))
        return os.path.join(self.dir, 'notes', name)

    def test_a_note_shot_of_another_design_names_it_and_says_its_cost(self):
        other = self.write('other.scad', 'cube(5);\n')
        code, out = self.main(other, '--shot-from-note', self.note(), '--name', 'n')
        self.assertEqual(code, 0, out)
        self.assertIn('1 of these shots draws the design itself', out.splitlines()[0])
        data = read_json(os.path.join(self.pictures, 'shots.json'))
        self.assertEqual(data['design'], 'other.scad')
        self.assertEqual(data['shots'][0]['values'], {'wall': 3})
        self.assertEqual(os.path.realpath(self.drawn[0]['path']), os.path.realpath(other))
        # The list's retake draws that design again, not the round's.
        self.drawn.clear()
        self.assertEqual(self.main(self.scene, '--shots', os.path.join(self.pictures, 'shots.json'))[0], 0)
        self.assertEqual(os.path.realpath(self.drawn[0]['path']), os.path.realpath(other))

    def test_a_note_shot_follows_the_lists_design(self):
        other = self.write('other.scad', 'cube(5);\n')
        self.shots({'design': 'other.scad', 'shots': [{'name': 'a', 'view': 'iso'}]})
        # From the scene: drawn from the list's design, as --shots draws it.
        code, out = self.main(self.scene, '--shot-from-note', self.note(), '--name', 'n')
        self.assertEqual(code, 0, out)
        self.assertEqual(os.path.realpath(self.drawn[0]['path']), os.path.realpath(other))
        # From the round's design: the list draws another, so it stops before drawing.
        self.drawn.clear()
        with self.assertRaises(SystemExit) as e:
            with mock.patch.object(sp, 'draw', self.fake_draw), mock.patch.object(scad, 'manifold', return_value=True), \
                    mock.patch.object(sys, 'argv', ['x', self.design, '--shot-from-note', self.note(), '--name', 'm']):
                sp.main()
        self.assertIn('Keep one design to a list', said(e))
        self.assertEqual(self.drawn, [])
        self.assertEqual([s['name'] for s in read_json(os.path.join(self.pictures, 'shots.json'))['shots']], ['a', 'n'])


class DesignOutside(Project):
    def test_a_linked_design_outside_the_project_isnt_written_to_the_list(self):
        other = os.path.join(self.dir + '-other')
        os.makedirs(other, exist_ok=True)
        self.addCleanup(lambda: __import__('shutil').rmtree(other, ignore_errors=True))
        with open(os.path.join(other, 'd.scad'), 'w') as f:
            f.write('cube(10);\n')
        os.symlink(os.path.join(other, 'd.scad'), os.path.join(self.dir, 'linked.scad'))
        where = mock.Mock(scene=False, file=os.path.join(self.dir, 'linked.scad'), project=self.dir,
                          pictures=self.pictures)
        with self.assertRaises(SystemExit) as e:
            sp.file_design(where, 'lid', None)
        self.assertIn('outside the project', said(e))
        self.assertIsNone(sp.file_design(mock.Mock(scene=False, file=self.design, project=self.dir,
                                                   pictures=self.pictures), 'lid', None))


class Safety(Project):
    def test_bad_names_from_the_command_line_stop(self):
        for name in ('../away', '/tmp/x', 'a\\b', 'a//b'):
            with self.subTest(name):
                with self.assertRaises(SystemExit) as e:
                    sp.safe_png(self.pictures, name)
                self.assertIn('"/" between folders', said(e))

    @unittest.skipUnless(hasattr(os, 'symlink'), 'no links here')
    def test_a_linked_folder_on_the_way_stops(self):
        away = os.path.join(self.dir, 'away')
        os.makedirs(away)
        os.makedirs(self.pictures)
        os.symlink(away, os.path.join(self.pictures, 'gallery'))
        with self.assertRaises(SystemExit) as e:
            sp.safe_png(self.pictures, 'gallery/iso')
        self.assertIn('gallery is a link', said(e))
        # A linked picture, and a linked list.
        os.symlink(os.path.join(away, 'x.png'), os.path.join(self.pictures, 'iso.png'))
        with self.assertRaises(SystemExit):
            sp.safe_png(self.pictures, 'iso')
        os.symlink(os.path.join(away, 'shots.json'), os.path.join(self.pictures, 'shots.json'))
        with self.assertRaises(SystemExit) as e:
            sp.save_shots(self.pictures, [{'name': 'a', 'view': 'iso'}])
        self.assertIn('shots.json is a link', said(e))
        self.assertEqual(os.listdir(away), [])

    @unittest.skipUnless(hasattr(os, 'symlink'), 'no links here')
    def test_the_command_never_draws_through_a_linked_gallery(self):
        # As the other tools' FromElsewhere tests: a subprocess, with a stand-in OpenSCAD that would fail.
        away = os.path.join(self.dir, 'away')
        os.makedirs(away)
        os.makedirs(self.pictures)
        os.symlink(away, os.path.join(self.pictures, 'gallery'))
        r = subprocess.run([sys.executable, os.path.join(TOOLS, 'scad_pictures.py'), self.scene,
                            os.path.join(self.pictures, 'gallery'), '--camera', '1,1,1,0,0,0', '--save-shot'],
                           capture_output=True, text=True, timeout=60, env=dict(os.environ, OPENSCAD=sys.executable))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('is a link, a FIFO', r.stdout + r.stderr)
        self.assertNotIn('Traceback', r.stderr)
        self.assertEqual(os.listdir(away), [])

    def test_two_saves_at_once_keep_both(self):
        # Two processes, each adding 25 shots one save at a time: all 50 are in the list after.
        code = ('import sys; sys.path.insert(0, %r); import scad_pictures as sp\n'
                'for i in range(25):\n'
                '    sp.save_shots(%r, [{"name": "%%s_%%d" %% (sys.argv[1], i), "view": "iso"}])\n'
                % (TOOLS, self.pictures))
        ps = [subprocess.Popen([sys.executable, '-c', code, who]) for who in ('a', 'b')]
        for p in ps:
            self.assertEqual(p.wait(timeout=120), 0)
        names = [s['name'] for s in read_json(os.path.join(self.pictures, 'shots.json'))['shots']]
        self.assertEqual(sorted(names), sorted('%s_%d' % (w, i) for w in 'ab' for i in range(25)))
        self.assertEqual([n for n in names if n.startswith('a')], ['a_%d' % i for i in range(25)], 'in order')
        self.assertFalse([f for f in os.listdir(self.pictures) if f.startswith('.shots-')], 'no temp files left')


if __name__ == '__main__':
    unittest.main()
