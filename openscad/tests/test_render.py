"""Tests that render with OpenSCAD: exports, the color and overlap checks, the bundle, a whole round,
the parameter test and the project document. Skipped when OpenSCAD is not found. About a minute.

Run from the kit folder: python3 -m unittest discover openscad/tests
"""
import hashlib, json, math, os, re, subprocess, sys, time, unittest
from unittest import mock
from pathlib import Path

from helpers import read_json, read_text, Folder, design, needs_openscad, needs_bosl2, needs_pillow, TOOLS, rgb, size_of
import scad, scad_parts, scad_bundle, scad_hinges, scad_trials, project_doc, mesh, stl_check

TOP = '''/* [Size] */
// Width of the box
width = 20; // [10:5:40]
'''


def by(done, part, color):
    return next(t for t in done if t['part'] == part and t['color'] == color)


@needs_pillow
class Pictures(Folder):
    @needs_openscad
    def test_long_model_fills_the_end_view(self):
        # A bar ten times longer than wide: the end view used to be a sliver in the middle of the frame.
        import scad_pictures
        from PIL import Image
        p = os.path.join(self.dir, 'bar.scad')
        with open(p, 'w') as f:
            f.write('cube([40, 400, 40]);\n')
        png = os.path.join(self.dir, 'front.png')
        r, mmpx = scad_pictures.shoot(p, png, 'front')
        self.assertTrue(r.ok, r.why())
        im = rgb(png)
        row = [x for x in range(im.width) if im.getpixel((x, im.height // 2)) != (255, 255, 255)]
        self.assertGreater(len(row), 600, 'the end of the bar fills the frame')
        self.assertAlmostEqual((max(row) - min(row) + 1) * mmpx, 40, delta=0.5)

    @needs_openscad
    def test_end_view_never_cut_off_and_bar_below_the_model(self):
        # A second review found lengths whose first, tiny end view measured a pixel off: at 2620 mm the
        # model was cut off top and bottom, and at 1400 mm the scale bar sat on the model.
        import scad_pictures
        from PIL import Image
        for length in (1400, 2620):
            p = os.path.join(self.dir, 'bar%d.scad' % length)
            with open(p, 'w') as f:
                f.write('color("red") cube([%d, 20, 20], center = true);\n' % length)
            png = os.path.join(self.dir, 'side%d.png' % length)
            r, mmpx = scad_pictures.shoot(p, png, 'side')
            self.assertTrue(r.ok, r.why())
            im = rgb(png)
            red = [y for y in range(im.height) for x in range(0, im.width, 8)
                   if im.getpixel((x, y))[0] > 150 and im.getpixel((x, y))[1] < 100]
            self.assertGreater(min(red), 5, 'cut off at the top at %d mm' % length)
            self.assertLess(max(red), im.height - 60, 'the bar strip is under the model at %d mm' % length)
            self.assertAlmostEqual((max(red) - min(red) + 1) * mmpx, 20, delta=0.5)


@needs_bosl2
class Export(Folder):
    def test_template_parts_and_colors(self):
        p = self.template()
        done = scad_parts.export(p, os.path.join(self.dir, 'out'))
        self.assertEqual(sorted((t['part'], t['color'] or '') for t in done),
                         [('box', ''), ('box', 'red'), ('box', 'white'), ('lid', '')])
        self.assertTrue(all(t['result'].ok and not t['mesh']['problems'] for t in done))
        self.assertEqual(scad_parts.problems(done), [])

    def test_switched_off_color_is_allowed(self):
        p = self.template()
        done = scad_parts.export(p, os.path.join(self.dir, 'out'), defines=[('stripe', 'no')])
        red = by(done, 'box', 'red')
        self.assertTrue(red['empty'] if 'empty' in red else scad_parts.blank(red))
        self.assertEqual(scad_parts.problems(done), [])

    def test_template_lid_at_range_ends(self):
        # The clean audit found the lid failing here: a thick wall on a shallow box with round corners.
        p = self.template()
        stl = os.path.join(self.dir, 'lid.stl')
        r = scad.run(p, stl, defines=[('part', 'lid'), ('depth', 30), ('wall', 4), ('corner_share', 0.3)])
        self.assertTrue(r.ok, r.why())
        self.assertEqual(mesh.check(stl)['problems'], [])

    def test_template_plate_chamfer_and_plate_size(self):
        # Rule PRINT-1: the box's footprint at z = 0 is smaller than the box. At the largest sizes the
        # "all" view still fits a 240 mm plate (rule SCAD-25).
        p = self.template()
        stl = os.path.join(self.dir, 'box.stl')
        self.assertTrue(scad.run(p, stl, defines=[('part', 'box')]).ok)
        floor = [v for t in stl_check.read(stl) for v in t if abs(v[2]) < 1e-6]
        self.assertLess(max(v[0] for v in floor) - min(v[0] for v in floor), 60 - 0.5)
        stl = os.path.join(self.dir, 'all.stl')
        r = scad.run(p, stl, defines=[('width', 120), ('depth', 100), ('part_gap', 30)])
        self.assertTrue(r.ok, r.why())
        self.assertLessEqual(max(mesh.check(stl, None)['size'][:2]), 240)


@needs_openscad
class Checks(Folder):
    def test_color_outside_paint_does_not_add_up(self):
        # The cube outside paint() is in the part and in every color's export, so the colors count it twice.
        body = ('in_part("box") paint("white") cube([width, 10, 10]);\n'
                'in_part("box") paint("red") translate([0, 0, 10]) cube([width, 10, 10]);\n'
                'in_part("box") translate([0, 0, 20]) cube(10);')
        p = self.write('d.scad', design(TOP, body, colors='["box", ["white", "red"]]'))
        done = scad_parts.export(p, os.path.join(self.dir, 'out'))
        probs = scad_parts.problems(done)
        self.assertTrue(any('colors add up to' in x and 'rule SCAD-6' in x for x in probs), probs)

    def test_overlap_between_colors(self):
        # Two colors of one part fill the same space: the printer can't put both there.
        body = ('in_part("box") paint("white") cube([width, 10, 10]);\n'
                'in_part("box") paint("red") translate([5, 0, 5]) cube(10);')
        p = self.write('d.scad', design(TOP, body, colors='["box", ["white", "red"]]'))
        done = scad_parts.export(p, os.path.join(self.dir, 'out'))
        found = scad_parts.overlaps(done, self.dir)
        self.assertEqual([x[:3] for x in found], [('box', 'white', 'red')])
        self.assertAlmostEqual(found[0][3], 500, delta=1)

    def test_no_overlap(self):
        body = ('in_part("box") paint("white") cube([width, 10, 10]);\n'
                'in_part("box") paint("red") translate([0, 0, 10]) cube(10);')
        p = self.write('d.scad', design(TOP, body, colors='["box", ["white", "red"]]'))
        done = scad_parts.export(p, os.path.join(self.dir, 'out'))
        self.assertEqual(scad_parts.overlaps(done, self.dir), [])

    def test_parts_sharing_space_in_all(self):
        # A peg sunk 2 mm into its base where they sit in "all": printed apart, the peg won't fit.
        # A lid sunk only a hair (0.01 mm) into the base touches it, which is fine.
        body = ('in_part("base") paint("white") cube([width, 10, 10]);\n'
                'in_part("peg") paint("white") translate([2, 2, 8]) cube([4, 4, 10]);\n'
                'in_part("lid") paint("white") translate([10, 0, 9.99]) cube([10, 10, 2]);')
        p = self.write('d.scad', design(TOP, body, parts='"base", "peg", "lid"',
                                        colors='["base", ["white"]], ["peg", ["white"]], ["lid", ["white"]]'))
        view = scad_parts.export_view(p, os.path.join(self.dir, 'view'))
        found = scad_parts.part_overlaps(view, self.dir)
        self.assertEqual(len(found), 1, found)
        self.assertIn('parts base and peg share 32.00 mm³', found[0])
        # Where it is, so a clash with a keep-out body (rule DESIGN-27) can be found on the model.
        self.assertIn('(between x 2 and 6, y 2 and 6, z 8 and 10)', found[0])
        self.assertIn('rule SCAD-7', found[0])

    def fit_design(self, squeeze, declare='echo("FIT", "clip", "post", squeeze);', extra=''):
        # A clip whose two arms press 'squeeze' mm into a post on each side, as built (they bend on fitting).
        body = (declare + '\n'
                'in_part("clip") paint("white") { translate([0, 0, 0]) cube([3, 10, 10]); '
                'translate([13, 0, 0]) cube([3, 10, 10]); }\n'
                'in_part("post") paint("white") translate([3 - squeeze, 2, 0]) cube([10 + 2 * squeeze, 6, 10]);\n'
                + extra)
        top = TOP + 'squeeze = %s; // [0:0.1:1]\n' % squeeze
        p = self.write('d.scad', design(top, body, parts='"clip", "post"',
                                        colors='["clip", ["white"]], ["post", ["white"]]'))
        view = scad_parts.export_view(p, os.path.join(self.dir, 'view'))
        notes = []
        return scad_parts.part_overlaps(view, self.dir, notes=notes), notes

    def test_a_declared_fit_passes(self):
        # Arms that bend round a post overlap it as drawn: declared, that's the design, not a clash.
        found, notes = self.fit_design(0.3)
        self.assertEqual(found, [])
        self.assertEqual(len(notes), 1, notes)
        self.assertRegex(notes[0], r'^fit: clip and post press 0\.\d\d mm into each other on average, declared 0\.30 mm')

    def test_view_json_names_the_declared_fits(self):
        # The viewer marks each fit by its parts, so the overlap there reads as the design.
        self.fit_design(0.3)
        view = scad_parts.export_view(os.path.join(self.dir, 'd.scad'), os.path.join(self.dir, 'view'))
        self.assertEqual(scad_parts.declared_fits(view)[0], {('clip', 'post'): 0.3})

    def test_an_undeclared_fit_says_how_to_declare_it(self):
        found, _ = self.fit_design(0.3, declare='')
        self.assertEqual(len(found), 1, found)
        self.assertIn('echo("FIT", "clip", "post", squeeze)', found[0])

    def test_a_fit_cleared_to_pass_the_check_fails(self):
        # The agent shrank the post until nothing overlapped: the arms no longer grip it.
        found, notes = self.fit_design(0, declare='echo("FIT", "clip", "post", 0.3);')
        self.assertEqual(notes, [])
        self.assertEqual(len(found), 1, found)
        self.assertIn('no longer press into each other', found[0])

    def test_a_fit_deeper_than_declared_fails(self):
        found, _ = self.fit_design(0.3, declare='echo("FIT", "clip", "post", 0.3);',
                                   extra='in_part("post") paint("white") translate([-1, 2, 0]) cube([3, 6, 10]);')
        self.assertEqual(len(found), 1, found)
        self.assertIn('deeper than their declared fit of 0.30 mm', found[0])

    def test_a_fit_far_shallower_than_declared_fails(self):
        # Drawn 0.3 mm in, declared 1 mm: the check bounds the depth from below too.
        found, _ = self.fit_design(0.3, declare='echo("FIT", "clip", "post", 1);')
        self.assertEqual(len(found), 1, found)
        self.assertIn('far less than their declared fit of 1.00 mm', found[0])

    def test_a_squeeze_under_a_tenth_is_not_a_fit(self):
        found, _ = self.fit_design(0.3, declare='echo("FIT", "clip", "post", 0.05);')
        self.assertTrue(any('at least 0.1 mm' in x for x in found), found)

    def test_a_fit_echo_that_names_no_part_is_a_problem(self):
        found, _ = self.fit_design(0.3, declare='echo("FIT", "clip", "pin", squeeze);')
        self.assertTrue(any('is not a fit' in x for x in found), found)

    def test_one_color_part_painted_another_color(self):
        # One color in colors, so the part is exported whole; the paint check still catches a computed color.
        body = 'in_part("box") paint(str("bl", "ue")) cube([width, 10, 10]);'
        p = self.write('d.scad', design(TOP, body))
        probs = scad_parts.problems(scad_parts.export(p, os.path.join(self.dir, 'out')))
        self.assertTrue(any('painted "white"' in x for x in probs), probs)

    def test_one_color_part_partly_painted(self):
        body = ('in_part("box") paint("white") cube([width, 10, 10]);\n'
                'in_part("box") paint(str("bl", "ue")) translate([0, 20, 0]) cube(10);')
        p = self.write('d.scad', design(TOP, body))
        probs = scad_parts.problems(scad_parts.export(p, os.path.join(self.dir, 'out')))
        self.assertTrue(any('only 2000.0 of its 3000.0' in x for x in probs), probs)

    def test_one_color_part_all_painted(self):
        p = self.write('d.scad', design(TOP, 'in_part("box") paint("white") cube([width, 10, 10]);'))
        done = scad_parts.export(p, os.path.join(self.dir, 'out'))
        self.assertEqual(scad_parts.problems(done), [])
        self.assertEqual(os.listdir(os.path.join(self.dir, 'out')), ['box.stl'])

    def test_two_pieces_flagged(self):
        body = ('in_part("box") paint("white") cube([width, 10, 10]);\n'
                'in_part("box") paint("white") translate([0, 30, 0]) cube(5);')
        p = self.write('d.scad', design(TOP, body))
        done = scad_parts.export(p, os.path.join(self.dir, 'out'))
        self.assertTrue(any('separate pieces' in x for t in done for x in t['mesh']['problems']))

    def test_assert_fails_the_export(self):
        body = 'assert(width < 15, "too wide");\nin_part("box") paint("white") cube([width, 10, 10]);'
        p = self.write('d.scad', design(TOP, body))
        done = scad_parts.export(p, os.path.join(self.dir, 'out'))
        self.assertFalse(any(t['result'].ok for t in done))


@needs_openscad
class Joints(Folder):
    BOX = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'hinged_box.scad')

    def test_hinged_box_table(self):
        # One echo-only run gives the whole joint table (rule SCAD-34).
        t, probs = scad_parts.joints(self.BOX)
        self.assertEqual(probs, [])
        rows = {j['name']: j for j in t['joints']}
        self.assertEqual(list(rows), ['lid', 'knob', 'stay', 'drawer', 'door_l', 'door_r'])
        self.assertEqual(rows['lid'], {'name': 'lid', 'kind': 'revolute', 'parent': '', 'axis': [-1, 0, 0],
                                       'pivot': [0, 20, 32], 'by': 'lid_angle', 'driving': True,
                                       'curve': [[0, 0], [110, 110]]})
        self.assertEqual((rows['knob']['parent'], rows['knob']['axis'], rows['knob']['pivot']),
                         ('lid', [0, 0, 1], [0, -10, 32]))
        self.assertEqual((rows['stay']['by'], rows['stay']['driving'], len(rows['stay']['curve'])),
                         ('lid_angle', False, 41))
        self.assertEqual((rows['stay']['curve'][0], rows['stay']['curve'][20], rows['stay']['curve'][40]),
                         ([0, 0], [55, 50], [110, 100]))
        self.assertEqual((rows['drawer']['kind'], rows['drawer']['axis'], rows['drawer']['pivot']),
                         ('prismatic', [0, -1, 0], [0, 0, 0]))
        self.assertEqual((rows['door_l']['axis'], rows['door_l']['pivot']), ([0, 0, -1], [-20.5, -25.75, 0]))
        self.assertEqual((rows['door_r']['axis'], rows['door_r']['driving'], rows['door_r']['curve'][40]),
                         ([0, 0, 1], False, [90, 90]))
        self.assertEqual(t['moving'], {
            'lid': {'joint': 'lid', 'grip': 'lid_angle'}, 'knob': {'joint': 'knob', 'grip': 'lid_angle'},
            'stay': {'joint': 'stay', 'grip': 'lid_angle'}, 'drawer': {'joint': 'drawer', 'grip': 'drawer_slide'},
            'handle': {'joint': 'drawer', 'grip': 'drawer_slide'}, 'door_l': {'joint': 'door_l', 'grip': 'flap_angle'},
            'door_r': {'joint': 'door_r', 'grip': 'flap_angle'}})
        d = lambda hi, j: {'min': 0, 'max': hi, 'step': 1, 'value': 0, 'joint': j, 'rebuild': False}
        self.assertEqual(t['drivers'], {'lid_angle': d(110, 'lid'), 'knob_angle': d(90, 'knob'),
                                        'drawer_slide': d(35, 'drawer'), 'flap_angle': d(90, 'door_l')})
        self.assertEqual(t['not_together'], [[['drawer_slide', 1, 35], ['flap_angle', 0, 80]]])

    def test_values_inside_a_not_together(self):
        # The drawer pulled out with the doors shut is a state the real box never takes.
        t, probs = scad_parts.joints(self.BOX, defines=[('drawer_slide', 10)])
        self.assertEqual(t['drivers']['drawer_slide']['value'], 10)
        self.assertEqual(len(probs), 1, probs)
        self.assertIn("the file's values sit inside NOT_TOGETHER drawer_slide [1, 35] and flap_angle [0, 80]", probs[0])

    def round(self, variant='', mode='round', pictures=False, extra=(), text=None):
        """A copy of hinged_box<variant>.scad, run: (folder, its run.log). text: the design's own text
        in place of the variant's, for a variant only one test uses. extra: more arguments."""
        d = os.path.join(self.dir, (variant or 'plain').strip('_') + '_' + mode)
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, 'hinged_box%s.scad' % variant)
        if not os.path.exists(p):
            Path(p).write_text(text or read_text(self.BOX.replace('.scad', variant + '.scad')), encoding='utf8')
        r = subprocess.run([sys.executable, os.path.join(TOOLS, 'scad_run.py'), p, mode]
                           + ([] if pictures else ['--no-pictures']) + list(extra),
                           capture_output=True, text=True, timeout=900)
        return d, r, read_text(os.path.join(d, 'out', 'run.log'))

    @staticmethod
    def runs(log):
        """The hinge test's OpenSCAD runs in a round's log: {"pose": n, "still": n, "clash": n}."""
        return {m.group(1): int(m.group(2)) for m in
                re.finditer(r'^(pose|still|clash) check: .*?(\d+) OpenSCAD runs', log, re.M)}

    @staticmethod
    def steps(log):
        """Each step's seconds, from a round's time: line."""
        line = next(x for x in log.splitlines() if x.startswith('time: '))
        return {k: float(v) for k, v in re.findall(r'(\w+) ([\d.]+) s\b', line)}

    def failures(self, d):
        """The round's CHECK FAILED lines, as 'at POSE: PART and PART'."""
        log = read_text(os.path.join(d, 'out', 'run.log'))
        out = []
        for x in log.splitlines():
            if x.startswith('CHECK FAILED: '):
                pose, rest = x[len('CHECK FAILED: at '):].split(' (the other drivers', 1)
                out.append('at %s: %s' % (pose, rest[rest.index('parts ') + 6:rest.index(' share')]))
        return out

    def test_a_clash_at_an_end_pose(self):
        # The stay's stop meets the lid only near lid_angle 110: the parts check, at the file's 0, can't
        # see it; the hinge test, at the drivers' ends, does. Once, though the lid and the stay sit the
        # same with the knob turned too.
        d, r, log = self.round('_clash', pictures=True)
        self.assertEqual(r.returncode, 1, log)
        self.assertEqual(self.failures(d), ['at lid_angle = 110: lid and stay'])
        self.assertIn('share 3.5', log)
        md = read_text(os.path.join(d, 'out', 'hinges.md'))
        self.assertIn('1. lid_angle = 110: parts lid and stay share 3.5', md)
        try:
            import PIL
        except ImportError:   # the close-up needs Pillow, as the pictures do
            self.assertIn('hinges: no close-ups: the pictures need Pillow', log)
        else:
            self.assertIn('close-up: out/hinges/clash_1.png', log)
            self.assertTrue(os.path.getsize(os.path.join(d, 'out', 'hinges', 'clash_1.png')) > 1000)
            self.assertIn('![close-up](hinges/clash_1.png)', md)
        self.assertTrue(os.path.exists(os.path.join(d, 'view.json')), 'view.json shows the design that clashes')

    def test_a_drawer_out_with_its_doors_shut(self):
        # Without its NOT_TOGETHER, the drawer pulled out (checked at its end like a hinge) goes through
        # the doors.
        d, r, log = self.round('_together')
        self.assertEqual(r.returncode, 1, log)
        self.assertEqual(self.failures(d), ['at drawer_slide = 35: door_l and drawer',
                                            'at drawer_slide = 35: door_r and drawer'])

    def test_a_part_that_changes_shape_with_its_driver(self):
        # The knob grows as it turns: rendered in its pose, it isn't its zero-pose mesh moved, so its driver is
        # rebuilt in the viewer. Not a failure: the viewer still works.
        d, r, log = self.round('_squash')
        self.assertEqual(r.returncode, 0, log)
        self.assertIn('REBUILD: knob at knob_angle = 90: drawn posed it differs from its zero-pose mesh moved by '
                      'the joint table by 36.00 mm³', log)
        self.assertNotIn('REBUILD: lid', log)
        view = read_json(os.path.join(d, 'view.json'))
        self.assertEqual({n: x['rebuild'] for n, x in view['drivers'].items()},
                         {'lid_angle': False, 'knob_angle': True, 'drawer_slide': False, 'flap_angle': False})

    def test_a_part_that_changes_shape_into_another_clashes(self):
        # The knob sinks into the lid as it turns. Its view STLs moved don't reach the lid, so the clash check
        # draws it where it sits at knob_angle = 90 and finds the clash: never "no clash" for a part it rebuilds.
        line = 'translate([-knob_l / 2, -depth / 4 - arm_t / 2, height + lid_t]) cube([knob_l, arm_t, knob_h]);'
        text = read_text(self.BOX)
        self.assertEqual(text.count(line), 1)
        text = text.replace(line, 'translate([-knob_l / 2, -depth / 4 - arm_t / 2, height + lid_t - knob_angle / 60]) '
                                  'cube([knob_l, arm_t, knob_h + knob_angle / 60]);')
        for n in range(2):      # the second round, from the cache, must find it too
            d, r, log = self.round('_sink', text=text)
            self.assertEqual(r.returncode, 1, log)
            self.assertIn('REBUILD: knob at knob_angle = 90', log)
            self.assertIn('at knob_angle = 90: knob and lid', self.failures(d))
            self.assertIn('parts knob and lid share 36.00 mm³', log)

    def test_hinge_test_of_a_round_its_cache_and_hinges(self):
        # The box passes: its FIT holds at the file's pose, the drawer out with the doors shut is skipped
        # and listed, the pairs are tried at their ends (never the knob with the drawer).
        d, r, log = self.round()
        self.assertEqual(r.returncode, 0, log)
        md = read_text(os.path.join(d, 'out', 'hinges.md'))
        self.assertIn('Pairs of drivers (their parts can meet, so they are tried together): lid_angle × knob_angle, '
                      'drawer_slide × flap_angle.', md)
        self.assertIn('- drawer_slide = 35: inside NOT_TOGETHER drawer_slide [1, 35] and flap_angle [0, 80]', md)
        for pose in ('lid_angle = 110', 'knob_angle = 90', 'flap_angle = 90', 'lid_angle = 110, knob_angle = 90',
                     'drawer_slide = 35, flap_angle = 90'):
            self.assertIn('\n- %s: ' % pose, md)
        self.assertNotIn('knob_angle = 90, drawer_slide', md)
        self.assertIn('- knob_angle = 90: knob and lid', md)
        self.assertIn('pose check: 8 posed drawings of moving parts at the drivers\' ends (0 from the cache), '
                      '16 OpenSCAD runs', log)
        self.assertIn('still check: 8 drawings of parts a driver doesn\'t move, at its ends (0 from the cache), '
                      '16 OpenSCAD runs', log)
        self.assertIn('hinges: no clash; every moving part posed by the table; 1 pose skipped inside a NOT_TOGETHER', log)
        # The round's joint work stays within its budget (20 s; plan step 1.5).
        took = self.steps(log)
        self.assertLess(took['joints'] + took['hinges'], 20, log)
        # The lid prints top down: its top face on the bed, its lip up (rule SCAD-34).
        r = scad.run(self.BOX, os.path.join(d, 'lid_alone.stl'), defines=[('part', 'lid')])
        self.assertTrue(r.ok, r.why())
        lo, hi, _ = r.box()
        self.assertAlmostEqual(lo[2], 0, places=6)
        self.assertAlmostEqual(hi[2], 2 + 4, places=6)        # lid_t + lip
        # A second round of the same design runs no OpenSCAD for the hinge test.
        d, r, log = self.round()
        self.assertEqual(r.returncode, 0, log)
        self.assertIn('pose check: 8 posed drawings of moving parts at the drivers\' ends (8 from the cache), '
                      '0 OpenSCAD runs', log)
        self.assertIn('clash check: 5 poses, 2 pairs of parts that may meet (2 from the cache), 0 OpenSCAD runs', log)
        self.assertEqual(self.runs(log), {'pose': 0, 'still': 0, 'clash': 0})
        # A new OpenSCAD draws everything again.
        p = os.path.join(d, 'hinged_box.scad')
        view = scad_parts.export_view(p, os.path.join(d, 'stl', 'view'))
        table = scad_parts.joints(p)[0]
        test = lambda: scad_hinges.Test(p, view, table, os.path.join(d, 'out'), pictures=False,
                                        text=read_text(p)).run().runs   # the round's text, as scad_run passes it
        self.assertEqual(test(), {'pose': 0, 'still': 0, 'clash': 0, 'pictures': 0})
        with mock.patch.object(scad_hinges.Test, 'version', lambda self: 'OpenSCAD 0.0'):
            got = test()
        self.assertTrue(got['pose'] > 0 and got['still'] > 0 and got['clash'] > 0, got)
        # What the cache keys on: a -D value (the view STLs stay the same), a change to the design file or a
        # file it includes (the same STLs again, so the pairs stay cached), and the parts' shapes.
        text = read_text(p)
        d, r, log = self.round(extra=['-D', 'knob_angle=30'])
        self.assertEqual(r.returncode, 0, log)
        got = self.runs(log)
        self.assertTrue(got['pose'] > 0 and got['clash'] > 0, got)
        Path(p).write_text(text.replace('// A turn-key on the lid.', '// A turn-key on the lid, turned by hand.'),
                           encoding='utf8')
        d, r, log = self.round()
        got = self.runs(log)
        self.assertTrue(got['pose'] > 0 and got['still'] > 0 and got['clash'] == 0, got)
        Path(d, 'extra.scad').write_text('// one\n', encoding='utf8')
        Path(p).write_text(text + '\ninclude <extra.scad>\n', encoding='utf8')
        self.round()
        Path(d, 'extra.scad').write_text('// two\n', encoding='utf8')
        d, r, log = self.round()
        got = self.runs(log)
        self.assertTrue(got['pose'] > 0 and got['still'] > 0 and got['clash'] == 0, got)
        Path(p).write_text(text.replace('gap = 0.5;', 'gap = 0.6;'), encoding='utf8')
        d, r, log = self.round()
        self.assertEqual(r.returncode, 0, log)
        self.assertGreater(self.runs(log)['clash'], 0)
        # hinges: more values, within its budget (60 s on an M1 Max; it takes about 1).
        d, r, log = self.round(mode='hinges')
        self.assertEqual(r.returncode, 0, log)
        self.assertIn('pose check: 16 posed drawings of moving parts at the drivers\' ends and middles', log)
        self.assertIn('still check: 16 drawings of parts a driver doesn\'t move, at its ends and middle', log)
        self.assertIn('clash check: 36 poses', log)
        self.assertIn('12 poses skipped inside a NOT_TOGETHER', log)
        took = float(log.split(' hinges ')[-1].split(' s')[0])
        self.assertLess(took, 60)

    def test_a_part_a_driver_does_not_move_changes_shape(self):
        # The box grows taller as the lid opens, though the joint table doesn't move it: the page would pose
        # the lid over the old box, so the still check finds it and the lid's driver is rebuilt.
        text = read_text(self.BOX).replace('cube([width, depth, height]);',
                                           'cube([width, depth, height + lid_angle / 20]);', 1)
        self.assertIn('lid_angle / 20', text)
        d, r, log = self.round('_grows', text=text)
        self.assertIn('REBUILD: box at lid_angle = 110: drawn at that value it differs from its mesh by ', log)
        self.assertIn('though the joint table doesn\'t move it with lid_angle: its shape changes with the driver; if '
                      'it shouldn\'t, find where the part\'s code reads lid_angle (rule SCAD-34). The viewer rebuilds '
                      'the design for lid_angle', log)
        self.assertNotIn('REBUILD: box at knob_angle', log)
        view = read_json(os.path.join(d, 'view.json'))
        self.assertEqual({n: x['rebuild'] for n, x in view['drivers'].items()},
                         {'lid_angle': True, 'knob_angle': False, 'drawer_slide': False, 'flap_angle': False})
        # A driver's value outside its range fails the joints step: the table would pose it only inside.
        d, r, log = self.round('_grows', extra=['-D', 'knob_angle=120'])
        self.assertEqual(r.returncode, 1, log)
        self.assertIn('knob_angle = 120 is outside its range 0 to 90 in the Moving parts tab: widen the range to '
                      'the object\'s, or set a value inside it (rule SCAD-34)', log)

    def box_with(self, color, line):
        """hinged_box's text with line added to box(), and color listed for the box."""
        text = read_text(self.BOX).replace('["box", ["white"]]', '["box", ["white"%s]]' % (
            ', "%s"' % color if color != 'white' else ''), 1).replace(
            'module box() paint("white") difference() {',
            'module box() {\n    %s\n    paint("white") difference() {' % line, 1).replace(
            'cube([hole_w, wall + 2 * eps, hole_h]);\n}\n', 'cube([hole_w, wall + 2 * eps, hole_h]);\n}}\n', 1)
        self.assertEqual(text.count(line), 1)
        self.assertIn('}}\n', text)
        return text

    def test_a_color_that_shows_only_as_the_lid_opens(self):
        # A blue flag on the box pops up once the lid is open past 50 degrees. Blue is the box's alone, so
        # at the file's pose it is empty and has no view STL, but the parts drawn in blue with the lid open
        # have it. A second round, from the cache, must find it too: each color has its own cache entry.
        text = self.box_with('blue', 'if (lid_angle > 50) paint("blue") translate([-width / 2 - 6, 0, 0]) cube(5);')
        for n in range(2):
            d, r, log = self.round('_flag', text=text)
            self.assertEqual(r.returncode, 0, log)
            self.assertIn('REBUILD: box at lid_angle = 110: drawn at that value it differs from its mesh by '
                          '125.00 mm³', log)
            view = read_json(os.path.join(d, 'view.json'))
            self.assertEqual({n: x['rebuild'] for n, x in view['drivers'].items()},
                             {'lid_angle': True, 'knob_angle': False, 'drawer_slide': False, 'flap_angle': False})
        self.assertRegex(log, r'still check: \d+ drawings of parts a driver doesn\'t move, at its ends \([1-9]\d* from '
                              r'the cache\)')

    def test_a_part_that_grows_where_the_lid_was(self):
        # A white tab rises from the box once the lid is open, inside where the closed lid sat. The lid is
        # left out of the drawings at lid_angle's ends, so it hides nothing.
        text = self.box_with('white', 'if (lid_angle > 50) paint("white") translate([-5, 0, height + 0.2]) '
                                      'cube([10, 5, 1.5]);')
        d, r, log = self.round('_tab', text=text)
        self.assertEqual(r.returncode, 0, log)
        self.assertIn('REBUILD: box at lid_angle = 110: drawn at that value it differs from its mesh by 75.00 mm³',
                      log)
        self.assertNotIn('REBUILD: box at knob_angle', log)

    def test_a_part_that_fails_at_a_driver_end(self):
        # The box asserts once the lid is open: the still check says it couldn't draw it, it doesn't pass it.
        text = self.box_with('white', 'assert(lid_angle < 100, "the box breaks with the lid open");')
        d, r, log = self.round('_breaks', text=text)
        self.assertIn('PROBLEM: the still check could not draw box at lid_angle = 110: ', log)
        self.assertNotIn('REBUILD: box at lid_angle', log)

    def test_a_part_that_only_changes_color(self):
        # The box turns from white to red as the lid opens past 50 degrees, keeping its shape: drawn in each
        # color, its white is gone at the lid's end and its red is new.
        text = read_text(self.BOX).replace('["box", ["white"]]', '["box", ["white", "red"]]', 1).replace(
            'module box() paint("white") difference() {',
            'module box() paint(lid_angle > 50 ? "red" : "white") difference() {', 1)
        self.assertEqual(text.count('lid_angle > 50'), 1)
        d, r, log = self.round('_repaint', text=text)
        self.assertEqual(r.returncode, 0, log)
        self.assertIn('REBUILD: box at lid_angle = 110: drawn at that value it differs from its mesh by ', log)
        self.assertNotIn('REBUILD: box at knob_angle', log)
        view = read_json(os.path.join(d, 'view.json'))
        self.assertEqual({n: x['rebuild'] for n, x in view['drivers'].items()},
                         {'lid_angle': True, 'knob_angle': False, 'drawer_slide': False, 'flap_angle': False})

    def test_a_part_another_driver_moves_changes_shape(self):
        # The drawer's handle slides with drawer_slide but widens as the lid opens: lid_angle doesn't move it,
        # so the still check draws it at lid_angle's ends too.
        text = read_text(self.BOX).replace('cube([handle_w, handle_l + eps, arm_t]);',
                                           'cube([handle_w + lid_angle / 10, handle_l + eps, arm_t]);', 1)
        self.assertIn('lid_angle / 10', text)
        d, r, log = self.round('_handle', text=text)
        self.assertEqual(r.returncode, 0, log)
        self.assertIn('REBUILD: handle at lid_angle = 110: drawn at that value it differs from its mesh by ', log)
        self.assertIn('find where the part\'s code reads lid_angle', log)
        self.assertNotIn('REBUILD: handle at drawer_slide', log)
        view = read_json(os.path.join(d, 'view.json'))
        self.assertEqual({n: x['rebuild'] for n, x in view['drivers'].items()},
                         {'lid_angle': True, 'knob_angle': False, 'drawer_slide': False, 'flap_angle': False})

    def test_trials_leave_the_drivers_alone(self):
        # A joint's driver moves parts: the hinge test tries it, the parameter test never does.
        p = self.write('hinged_box.scad', read_text(self.BOX))
        lines = []
        t = scad_trials.Test(p, lines.append, jobs=4, timeout=120)
        t.run(only=['lid_angle', 'knob_angle', 'drawer_slide', 'flap_angle', 'knob_h'], tests=['ends'])
        text = '\n'.join(lines)
        self.assertIn('drawer_slide, flap_angle, knob_angle, lid_angle: the driver of a joint, so not tried; the '
                      'hinge test moves it', text)
        self.assertIn('trial knob_h = 2', text)
        for n in ('lid_angle', 'knob_angle', 'drawer_slide', 'flap_angle'):
            self.assertNotIn('%s = ' % n, text)

    def test_the_joint_table_takes_one_quick_run(self):
        t0 = time.time()
        table, probs = scad_parts.joints(self.BOX)
        self.assertEqual(probs, [])
        self.assertLess(time.time() - t0, 1)

    def test_live_keeps_the_rounds_rebuild_flags(self):
        # Which drivers need a rebuild only a round's hinge test finds: live, plain or live:NAMES, keeps the
        # flags view.json has. With no joint table there yet, live:NAMES says so and leaves view.json alone.
        p = self.write('hinged_box.scad', read_text(self.BOX))
        live = lambda mode: subprocess.run([sys.executable, os.path.join(TOOLS, 'scad_run.py'), p, mode, '--quiet'],
                                           capture_output=True, text=True, timeout=900)
        vj = os.path.join(self.dir, 'view.json')
        r = live('live')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        view = read_json(vj)
        self.assertFalse(any(x['rebuild'] for x in view['drivers'].values()))
        view['drivers']['lid_angle']['rebuild'] = True
        Path(vj).write_text(json.dumps(view), encoding='utf8')
        for mode in ('live', 'live:lid'):
            r = live(mode)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual({n: x['rebuild'] for n, x in read_json(vj)['drivers'].items()},
                             {'lid_angle': True, 'knob_angle': False, 'drawer_slide': False, 'flap_angle': False}, mode)
        for k in scad_parts.TABLE_KEYS:
            view.pop(k, None)
        Path(vj).write_text(json.dumps(view), encoding='utf8')
        r = live('live:lid')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('view.json has no joint table yet: run plain live or a round to add it',
                      read_text(os.path.join(self.dir, 'out', 'live.log')))
        self.assertEqual(read_json(vj), view)

    def test_a_preview_poses_the_persons_values(self):
        # The Customizer's preview builds a rebuild driver at the person's value. Inside a NOT_TOGETHER it is
        # only a pose, not a problem of the file's values: the preview passes with that value in its table.
        p = self.write('hinged_box.scad', read_text(self.BOX))
        out = os.path.join(self.dir, 'preview')
        r = subprocess.run([sys.executable, os.path.join(TOOLS, 'scad_preview.py'), p, out, '--values',
                            json.dumps({'drawer_slide': 20})], capture_output=True, text=True, timeout=300)
        res = read_json(os.path.join(out, 'result.json'))
        self.assertTrue(res['ok'], res)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(res['drivers']['drawer_slide']['value'], 20)
        self.assertEqual(res['not_together'], [[['drawer_slide', 1, 35], ['flap_angle', 0, 80]]])

    def test_a_fit_holds_at_the_files_pose(self):
        # The lid's snap is declared at the file's pose (rule SCAD-34). Set open in the file, the lid no
        # longer presses into the box: the parts check says to keep the lid shut in the file. And the FIT
        # never covers another pose: the hinge test, with the lid shut, finds the lip pressing in.
        text = read_text(self.BOX).replace('lid_angle = 0; //', 'lid_angle = 100; //')
        d, r, log = self.round('_open', text=text)
        self.assertEqual(r.returncode, 1, log)
        self.assertIn('parts box and lid are a declared fit (0.20 mm) but no longer press into each other', log)
        self.assertIn('drop the FIT echo if the design changed (rule SCAD-7), or a driver holds them apart: keep it '
                      'at its closed value in the file (rule SCAD-34)', log)
        p = os.path.join(d, 'hinged_box_open.scad')
        table, probs = scad_parts.joints(p)
        self.assertEqual((probs, table['drivers']['lid_angle']['value']), ([], 100))
        view = scad_parts.export_view(p, os.path.join(d, 'view_stl'))
        work = os.path.join(d, 'hinge_work')
        os.makedirs(work)
        t = scad_hinges.Test(p, view, table, work, pictures=False).run()
        self.assertTrue(any(x.startswith('at lid_angle = 0 ') and 'parts box and lid share' in x for x in t.problems),
                        t.problems)

    def test_round_with_the_lid_shut_and_open(self):
        # The view STLs are drawn at the zero pose, so the lid's is the same file at any lid_angle, and so
        # is its print STL; the pictures and the parts check move it by the joint table. Open, the lid's
        # snap no longer presses into the box, so that copy drops its FIT (rule SCAD-34: a fit holds at the
        # file's pose); it still passes only because the parts check moves the lid: the lid drawn shut
        # presses 0.2 mm into the box with no FIT to allow it.
        import hashlib
        text = read_text(self.BOX)
        sha = lambda f: hashlib.sha256(Path(f).read_bytes()).hexdigest()
        got = {}
        for angle in (0, 100):
            d = os.path.join(self.dir, 'lid_%d' % angle)
            os.makedirs(d)
            p = os.path.join(d, 'hinged_box.scad')
            t = text.replace('lid_angle = 0; //', 'lid_angle = %d; //' % angle)
            if angle:
                t = t.replace('echo("FIT", "lid", "box", squeeze);\n', '')
            Path(p).write_text(t, encoding='utf8')
            r = subprocess.run([sys.executable, os.path.join(TOOLS, 'scad_run.py'), p, 'round'],
                               capture_output=True, text=True, timeout=900)
            if angle:
                # The hinge test tries the lid shut too, and there, with no FIT, the lid's lip presses into
                # the box: a clash, the one problem of the round. view.json is still written. (The rule's
                # way is to keep the FIT and the lid shut in the file: test_a_fit_holds_at_the_files_pose.)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertEqual(self.failures(d), ['at lid_angle = 0: box and lid'])
            else:
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            table, probs = scad_parts.joints(p)
            self.assertEqual(probs, [])
            self.assertEqual(table['drivers']['lid_angle']['value'], angle)
            view = read_json(os.path.join(d, 'view.json'))
            self.assertEqual({k: view[k] for k in scad_parts.TABLE_KEYS}, table)
            scene = read_text(os.path.join(d, 'out', 'scene.scad')).splitlines()
            got[angle] = dict(view=sha(os.path.join(d, 'stl', 'view', 'lid.stl')),
                              print=sha(os.path.join(d, 'stl', 'lid.stl')), table=table,
                              lid=next(x for x in scene if x.endswith('"../stl/view/lid.stl");')),
                              knob=next(x for x in scene if x.endswith('"../stl/view/knob.stl");')))
        self.assertEqual(got[0]['view'], got[100]['view'])
        self.assertEqual(got[0]['print'], got[100]['print'])
        self.assertEqual(got[0]['table']['joints'], got[100]['table']['joints'])
        self.assertEqual(got[0]['table']['moving'], got[100]['table']['moving'])
        # The picture's scene: shut, the lid is imported as drawn; open, in the matrix of 100 degrees
        # right-handed about -X through the hinge at [0, 20, 32], the knob on it with it.
        self.assertNotIn('multmatrix', got[0]['lid'])
        m = json.loads(got[100]['lid'][got[100]['lid'].index('multmatrix(') + 11:got[100]['lid'].index(') import')])
        at = lambda p: [sum(m[i][j] * x for j, x in enumerate(p + [1])) for i in range(3)]
        a = math.radians(100)
        for p, want in (([0, 20, 32], [0, 20, 32]), ([0, -20, 32], [0, 20 - 40 * math.cos(a), 32 + 40 * math.sin(a)]),
                        ([30, 20, 40], [30, 20 + 8 * math.sin(a), 32 + 8 * math.cos(a)])):
            for g, w in zip(at(p), want):
                self.assertAlmostEqual(g, w, places=9)
        self.assertEqual(got[100]['knob'][:got[100]['knob'].index(' import')],
                         got[100]['lid'][:got[100]['lid'].index(' import')].replace('"#e9e9e4"', '"red"'))


@needs_bosl2
class Bundle(Folder):
    def test_template_with_a_local_include(self):
        # Move the template's model into a helper file, then bundle it back into one file.
        p = self.template()
        text = read_text(p)
        self.write('extra.scad', 'module extra_mark() cube(0.01);\n')
        with open(p, 'w', encoding='utf8') as f:
            f.write('include <extra.scad>\n' + text)
        out = os.path.join(self.dir, 'publish', 'design.scad')
        r = subprocess.run([sys.executable, os.path.join(TOOLS, 'scad_bundle.py'), p, out],
                           capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('BUNDLE OK', r.stdout)
        bundled = read_text(out)
        self.assertIn('module extra_mark()', bundled)
        self.assertNotIn('include <extra.scad>', bundled)

    def test_same_model_spots_a_change(self):
        p = self.template()
        q = self.write('other.scad', read_text(p).replace('width = 60;', 'width = 65;'))
        self.assertEqual(scad_bundle.same_params(p, p), [])
        self.assertTrue(scad_bundle.same_params(p, q), 'a changed default is a different parameter')
        self.assertTrue(scad_bundle.same_model(p, q, self.dir))

    def test_same_model_with_a_color_switched_off(self):
        # With the stripe off the red export is blank on both sides: the same model, not a failed render.
        p = self.template()
        q = self.write('off.scad', read_text(p).replace('stripe = "yes";', 'stripe = "no";'))
        self.assertNotEqual(read_text(p), read_text(q))
        self.assertEqual(scad_bundle.same_model(q, q, self.dir), [])


@needs_bosl2
class Round(Folder):
    @needs_pillow
    def test_round_on_the_template(self):
        p = self.template()
        decals = b'[{"name": "Ten", "image": "decals/ten.svg", "part": "body", "at": [0, 0, 1], "normal": [0, 0, 1],\n  "up": [0, 1, 0], "size": [10, 10]}]\n'
        with open(os.path.join(self.dir, 'decals.json'), 'wb') as fh:      # the agent's own file
            fh.write(decals)
        r = subprocess.run([sys.executable, os.path.join(TOOLS, 'scad_run.py'), p, 'round'],
                           capture_output=True, text=True, timeout=900)
        log = r.stdout + r.stderr
        self.assertEqual(r.returncode, 0, log)
        self.assertIn('DONE', log)
        out = os.path.join(self.dir, 'out')
        run = read_json(os.path.join(out, 'last-run.json'))
        self.assertTrue(run)
        view = read_json(os.path.join(self.dir, 'view.json'))
        self.assertTrue(view)
        with open(os.path.join(self.dir, 'decals.json'), 'rb') as fh:
            self.assertEqual(fh.read(), decals, 'a round leaves decals.json as the agent wrote it')
        for f in ('scene.scad',):
            self.assertTrue(os.path.exists(os.path.join(out, f)), f)
        pngs = [f for f in os.listdir(os.path.join(self.dir, 'pictures')) if f.endswith('.png')]
        self.assertTrue(pngs, 'a round shoots pictures')
        # The part STLs are binary (what slicers use), and the log holds no folder path.
        stl = os.path.join(self.dir, 'stl')
        for f in [f for f in os.listdir(stl) if f.endswith('.stl')]:
            with open(os.path.join(stl, f), 'rb') as fh:
                data = fh.read()
            self.assertEqual(len(data), 84 + 50 * int.from_bytes(data[80:84], 'little'), f + ' is not binary STL')
        with open(os.path.join(out, 'run.log'), encoding='utf8') as fh:
            text = fh.read()
        self.assertNotIn(os.path.abspath(self.dir), text)
        self.assertNotIn(os.path.expanduser('~'), text)

    def test_changed_stl_and_random(self):
        p = self.template()
        run = lambda *a: subprocess.run([sys.executable, os.path.join(TOOLS, 'scad_run.py'), p] + list(a),
                                        capture_output=True, text=True, timeout=900)
        self.assertIn('no round has passed yet', run('changed').stdout)
        self.assertEqual(run('round', '--quiet').returncode, 0)
        with open(p, encoding='utf8') as f:
            text = f.read()
        with open(p, 'w', encoding='utf8') as f:
            f.write(text.replace('width = 60;', 'width = 70;'))
        self.assertIn('1 line changed since the last round that passed', run('changed').stdout)
        # The second round logs what changed by the file's name only, and --no-pictures draws none.
        self.assertEqual(run('round', '--no-pictures', '--quiet').returncode, 0)
        with open(os.path.join(self.dir, 'out', 'run.log'), encoding='utf8') as fh:
            log = fh.read()
        self.assertIn('changed since the last round that passed', log)
        self.assertIn('pictures: not drawn', log)
        self.assertNotIn(os.path.dirname(os.path.abspath(p)), log)
        r = run('stl')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('build_3mf.py', r.stdout)
        self.assertTrue(os.path.exists(os.path.join(self.dir, 'stl', 'box_red.stl')))
        r = run('check:random=3,seed=7')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        test = read_json(os.path.join(self.dir, 'out', 'last-test.json'))
        self.assertEqual(test['test']['seed'], 7)
        self.assertTrue(test['passed'])

    def test_stl_mode_keeps_the_view_and_bad_names_stop_early(self):
        p = self.template()
        run = lambda *a: subprocess.run([sys.executable, os.path.join(TOOLS, 'scad_run.py'), p] + list(a),
                                        capture_output=True, text=True, timeout=900)
        self.assertEqual(run('round', '--quiet').returncode, 0)
        view = read_text(os.path.join(self.dir, 'view.json'))
        views = sorted(os.listdir(os.path.join(self.dir, 'stl', 'view')))
        self.assertTrue(views)
        scene = read_text(os.path.join(self.dir, 'out', 'scene.scad'))
        self.assertNotIn('color("white")', scene, 'white on the white background')
        self.assertNotIn(os.path.abspath(self.dir), scene, 'no full paths: they hold the account name')
        self.assertNotIn('import("/', scene, 'no full paths: they hold the account name')
        moved = os.path.join(self.dir, 'out', 'moved.png')
        r = subprocess.run(['openscad', '-o', moved, os.path.join(self.dir, 'out', 'scene.scad')],
                           capture_output=True, text=True, timeout=300, cwd=os.path.expanduser('~'))
        self.assertTrue(os.path.exists(moved), 'the scene loads from any folder: ' + r.stderr[-400:])
        r = run('stl', '--quiet')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('print detail: $fa = 1, $fs = 0.1', read_text(os.path.join(self.dir, 'out', 'run.log')))
        self.assertEqual(run('stl', '--quiet', '-D', '$fs=0.2').returncode, 0)
        self.assertIn('print detail: $fa = 1\n', read_text(os.path.join(self.dir, 'out', 'run.log')), 'your own $fs wins')
        self.assertEqual(read_text(os.path.join(self.dir, 'view.json')), view)
        self.assertEqual(sorted(os.listdir(os.path.join(self.dir, 'stl', 'view'))), views)
        r = run('check:widht')
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('widht: no such parameter', r.stderr)
        self.assertNotIn('part box', r.stdout, 'a misspelt name stops before the round')

    def test_live_updates_the_view_only(self):
        p = self.template()
        run = lambda *a: subprocess.run([sys.executable, os.path.join(TOOLS, 'scad_run.py'), p] + list(a),
                                        capture_output=True, text=True, timeout=900)
        view_dir = os.path.join(self.dir, 'stl', 'view')
        # Names need a view.json to keep the rest of the view.
        r = run('live:box')
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('run plain live, or a round', r.stderr)
        # Plain live writes the view and view.json, and nothing a round writes.
        r = run('live', '--quiet')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(sorted(os.listdir(view_dir)), ['box_red.stl', 'box_white.stl', 'lid.stl'])
        self.assertTrue(read_json(os.path.join(self.dir, 'view.json'))['parts'])
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'pictures')))
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'out', 'last-run.json')))
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'out', '.last-built.scad')))
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'out', 'live')))
        self.assertTrue(read_text(os.path.join(self.dir, 'out', 'live.log')).rstrip().endswith('DONE'))
        # live:box redraws the box only; the lid's file and view.json stay as they were.
        view = read_text(os.path.join(self.dir, 'view.json'))
        lid = os.stat(os.path.join(view_dir, 'lid.stl')).st_mtime_ns
        box = read_text(os.path.join(view_dir, 'box_white.stl'))
        with open(p, encoding='utf8') as f:
            text = f.read()
        with open(p, 'w', encoding='utf8') as f:
            f.write(text.replace('width = 60;', 'width = 70;'))
        r = run('live:box', '--quiet')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotEqual(read_text(os.path.join(view_dir, 'box_white.stl')), box)
        self.assertEqual(os.stat(os.path.join(view_dir, 'lid.stl')).st_mtime_ns, lid)
        self.assertEqual(read_text(os.path.join(self.dir, 'view.json')), view)
        r = run('live:boxx')
        self.assertIn('boxx: no such part', r.stderr)
        # A round running: live does nothing and says so.
        with open(os.path.join(self.dir, 'out', 'running'), 'w') as f:
            f.write('%d\n' % os.getppid())
        r = run('live:box')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('live did nothing', r.stdout)

    def test_an_edit_saved_during_a_round_goes_into_none_of_it(self):
        # One text per run: a stub OpenSCAD saves an edit to the design after the round's first
        # STL; every STL of the round is still the old text's, and the copy kept as passed is too.
        old = os.path.join(self.dir, 'old')
        os.makedirs(old)
        ref = self.template('old/design.scad')
        run = lambda p, *a, **kw: subprocess.run([sys.executable, os.path.join(TOOLS, 'scad_run.py'), p] + list(a),
                                                 capture_output=True, text=True, timeout=900, **kw)
        r = run(ref, 'round', '--no-pictures', '--quiet')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        p = self.template()
        text = read_text(p)
        stub = self.write('stub.py', """#!%s
import os, subprocess, sys
r = subprocess.run([os.environ['STUB_REAL']] + sys.argv[1:])
def first():
    # Only the run that makes the mark edits: STLs are exported side by side, so a look-then-make would let two in.
    try:
        os.close(os.open(os.environ['STUB_MARK'], os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        return True
    except FileExistsError:
        return False
if any(a.endswith('.stl') for a in sys.argv) and first():
    with open(os.environ['STUB_DESIGN'], encoding='utf8') as f:
        t = f.read()
    with open(os.environ['STUB_DESIGN'], 'w', encoding='utf8') as f:
        f.write(t.replace('width = 60;', 'width = 70;'))
sys.exit(r.returncode)
""" % sys.executable)
        os.chmod(stub, 0o755)
        mark = os.path.join(self.dir, 'edited')
        env = dict(os.environ, OPENSCAD=stub, STUB_REAL=scad.binary(), STUB_MARK=mark, STUB_DESIGN=p)
        r = run(p, 'round', '--no-pictures', '--quiet', env=env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(os.path.exists(mark), 'the stub saved its edit')
        self.assertIn('width = 70;', read_text(p))
        tri = lambda f: sorted(tuple(map(tuple, t)) for t in stl_check.read(f))
        for sub in ('stl', os.path.join('stl', 'view')):
            names = sorted(f for f in os.listdir(os.path.join(old, sub)) if f.endswith('.stl'))
            self.assertTrue(names)
            self.assertEqual(sorted(f for f in os.listdir(os.path.join(self.dir, sub)) if f.endswith('.stl')), names)
            for f in names:
                self.assertEqual(tri(os.path.join(self.dir, sub, f)), tri(os.path.join(old, sub, f)), f)
        self.assertEqual(read_text(os.path.join(self.dir, 'out', '.last-built.scad')), text)
        # The favorites in view.json and the record's stamp are the old text's too.
        self.assertEqual(read_json(os.path.join(self.dir, 'view.json'))['params']['width'], 60)
        self.assertEqual(read_json(os.path.join(self.dir, 'out', 'last-run.json'))['script'], scad.sha12(p, text))
        self.assertNotIn('<stdin>', read_text(os.path.join(self.dir, 'out', 'run.log')))
        r = run(p, 'live', '--quiet')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn('<stdin>', read_text(os.path.join(self.dir, 'out', 'live.log')))

    def test_stop_file_ends_stopped(self):
        p = self.template()
        os.makedirs(os.path.join(self.dir, 'out'), exist_ok=True)
        # The stop file is there before the test starts, so the first trial stops it.
        open(os.path.join(self.dir, 'out', 'stop'), 'w').close()
        r = subprocess.run([sys.executable, os.path.join(TOOLS, 'scad_run.py'), p, 'check:extremes'],
                           capture_output=True, text=True, timeout=900)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(r.stdout.strip().splitlines()[-1], 'STOPPED')
        run = read_json(os.path.join(self.dir, 'out', 'last-run.json'))
        self.assertFalse(run['passed'])
        self.assertTrue(run['stopped'])
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'out', '.last-built.scad')))

    def test_round_stops_on_lint_errors(self):
        p = self.write('d.scad', 'cube(1);\n')
        r = subprocess.run([sys.executable, os.path.join(TOOLS, 'scad_run.py'), p, 'round'],
                           capture_output=True, text=True, timeout=300)
        self.assertNotEqual(r.returncode, 0)
        lines = r.stdout.strip().splitlines()
        self.assertEqual(lines[-1], 'CHECK FAILED')
        self.assertIn('nothing was rendered', r.stdout)
        self.assertTrue(any(x.startswith('CHECK FAILED: lint: ') for x in lines), r.stdout)
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'stl')))



@needs_bosl2
class Snapshot(Folder):
    """out/shown.scad and out/shown.json: the design the parts on screen were built from (D1-D3, D7)."""

    def scad_run(self, p, *a):
        return subprocess.run([sys.executable, os.path.join(TOOLS, 'scad_run.py'), p] + list(a),
                              capture_output=True, text=True, timeout=900)

    def shown(self):
        out = os.path.join(self.dir, 'out')
        return read_text(os.path.join(out, 'shown.scad')), read_json(os.path.join(out, 'shown.json'))

    def view(self):
        # view.json and every view STL, as bytes: what the viewer shows.
        d = os.path.join(self.dir, 'stl', 'view')
        return (read_text(os.path.join(self.dir, 'view.json')),
                {f: Path(d, f).read_bytes() for f in sorted(os.listdir(d))})

    def edit(self, p, old, new):
        text = read_text(p)
        self.assertIn(old, text)
        Path(p).write_text(text.replace(old, new), encoding='utf8')

    def landed_in_order(self, folder):
        # The STLs land in folder, then view.json names them, then the STLs it no longer names go
        # (old.stl, put there before the run), then the snapshot: by the times the files and the folder
        # last changed (a file moved in or removed changes its folder's).
        mtime = lambda *f: os.stat(os.path.join(self.dir, *f)).st_mtime_ns
        self.assertNotIn('old.stl', os.listdir(os.path.join(self.dir, folder)))
        self.assertLess(mtime('view.json'), mtime(folder), 'old.stl went after view.json stopped naming it')
        self.assertLessEqual(mtime(folder), mtime('out', 'shown.json'), 'the snapshot comes last')

    def test_a_round_that_fails_leaves_what_is_shown(self):
        p = self.template()
        text = read_text(p)
        self.write('stl/view/old.stl', 'solid old\nendsolid old\n')
        r = self.scad_run(p, 'round', '--no-pictures', '--quiet')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.landed_in_order(os.path.join('stl', 'view'))
        shown, info = self.shown()
        self.assertEqual(shown, text)
        self.assertEqual(set(info), {'design', 'at', 'mode', 'sha1'})
        self.assertEqual((info['design'], info['mode']), ('design.scad', 'round'))
        self.assertEqual(info['sha1'], hashlib.sha1(text.encode('utf8')).hexdigest())
        self.assertEqual(scad.shown(os.path.join(self.dir, 'out')), (text, info))
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'out', 'view')), 'the view moved in whole')
        before = self.view()
        self.assertEqual(sorted(before[1]), ['box_red.stl', 'box_white.stl', 'lid.stl'])
        # The second part fails: the old view, view.json and snapshot stay; behind says why.
        self.edit(p, 'module lid() {\n', 'module lid() {\n    assert(part != "lid", "the lid breaks");\n')
        r = self.scad_run(p, 'round', '--no-pictures', '--quiet')
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.view(), before)
        self.assertEqual(self.shown()[0], text)
        behind = self.shown()[1]['behind']
        self.assertEqual(behind['mode'], 'round')
        self.assertIn('lid', behind['why'])
        self.assertLessEqual(len(behind['why']), 200)
        # The overlap check fails: the lid sits in the box. The same.
        Path(p).write_text(text, encoding='utf8')
        self.edit(p, 'else translate([0, depth + part_gap, 0]) lid();', 'else lid();')
        r = self.scad_run(p, 'round', '--no-pictures', '--quiet')
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('where they sit in "all"', read_text(os.path.join(self.dir, 'out', 'run.log')))
        self.assertEqual(self.view(), before)
        self.assertEqual(self.shown()[0], text)
        self.assertIn('behind', self.shown()[1])
        # The lint fails: the same, and behind names the lint.
        Path(p).write_text('cube(1);\n', encoding='utf8')
        r = self.scad_run(p, 'round', '--quiet')
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.view(), before)
        shown, info = self.shown()
        self.assertEqual(shown, text)
        self.assertTrue(info['behind']['why'].startswith('lint: '), info)
        # check is a round too: it writes the snapshot, and clears behind. stl doesn't write it.
        Path(p).write_text(text.replace('width = 60;', 'width = 65;'), encoding='utf8')
        r = self.scad_run(p, 'check:width', '--no-pictures', '--quiet')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        shown, info = self.shown()
        self.assertIn('width = 65;', shown)
        self.assertEqual(info['mode'], 'check:width')
        self.assertNotIn('behind', info)
        json_before = read_text(os.path.join(self.dir, 'out', 'shown.json'))
        Path(p).write_text(text, encoding='utf8')
        r = self.scad_run(p, 'stl', '--quiet')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('width = 65;', self.shown()[0])
        self.assertEqual(read_text(os.path.join(self.dir, 'out', 'shown.json')), json_before)

    def test_a_one_part_design_that_fails_keeps_its_stl(self):
        p = self.write('d.scad', design(TOP, '$fa = 6; $fs = 0.4;\nin_part("all") paint("white") cube([width, 10, 10]);\n'
                                        'in_part("all") paint("red") translate([0, 0, 10]) cube([width, 10, 10]);',
                                        parts='', colors='["all", ["white", "red"]]'))
        text = read_text(p)
        self.write('stl/old.stl', 'solid old\nendsolid old\n')
        r = self.scad_run(p, 'round', '--no-pictures', '--quiet')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.landed_in_order('stl')
        stls = lambda: {f: Path(self.dir, 'stl', f).read_bytes() for f in sorted(os.listdir(os.path.join(self.dir, 'stl')))
                        if f.endswith('.stl')}
        data = stls()
        self.assertEqual(sorted(data), ['all.stl', 'all_red.stl', 'all_white.stl'])
        view = read_text(os.path.join(self.dir, 'view.json'))
        self.assertEqual(read_json(os.path.join(self.dir, 'view.json'))['parts'][0]['children'][0]['stl'], 'stl/all_white.stl')
        self.assertEqual(self.shown()[1]['mode'], 'round')
        self.edit(p, 'cube([width, 10, 10]);', 'cube([width, 10, 10]); assert(false, "broken");')
        r = self.scad_run(p, 'round', '--no-pictures', '--quiet')
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(stls(), data)
        self.assertEqual(read_text(os.path.join(self.dir, 'view.json')), view)
        self.assertIn('behind', self.shown()[1])
        # Every part renders, and a check fails after (a cube in no color): the same.
        unpainted = text + 'in_part("all") translate([0, 0, 20]) cube(10);\n'
        Path(p).write_text(unpainted, encoding='utf8')
        r = self.scad_run(p, 'round', '--no-pictures', '--quiet')
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('colors add up to', read_text(os.path.join(self.dir, 'out', 'run.log')))
        self.assertEqual(stls(), data)
        self.assertEqual(read_text(os.path.join(self.dir, 'view.json')), view)
        # stl swaps the STLs on screen here, so it writes the snapshot when its checks pass (D2), and
        # leaves them and it alone when they fail; it never writes behind.
        Path(p).write_text(text.replace('width = 20;', 'width = 25;'), encoding='utf8')
        r = self.scad_run(p, 'stl', '--quiet')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotEqual(stls(), data)
        self.assertEqual(sorted(stls()), sorted(data))
        self.assertEqual(read_text(os.path.join(self.dir, 'view.json')), view)
        shown, info = self.shown()
        self.assertEqual((shown, info['mode']), (read_text(p), 'stl'))
        self.assertNotIn('behind', info)
        data, json_before = stls(), read_text(os.path.join(self.dir, 'out', 'shown.json'))
        Path(p).write_text(unpainted, encoding='utf8')
        r = self.scad_run(p, 'stl', '--quiet')
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(stls(), data)
        self.assertEqual(read_text(os.path.join(self.dir, 'out', 'shown.json')), json_before)
        # Another one-part design in this folder, which the viewer doesn't show: its stl run leaves the
        # shown design's snapshot alone.
        other = self.write('e.scad', text.replace('width = 20;', 'width = 30;'))
        r = self.scad_run(other, 'stl', '--quiet')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(read_text(os.path.join(self.dir, 'out', 'shown.json')), json_before)

    def test_live_writes_the_snapshot_when_its_parts_rendered(self):
        p = self.template()
        text = read_text(p)
        self.write('stl/view/old.stl', 'solid old\nendsolid old\n')
        r = self.scad_run(p, 'live', '--quiet')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.landed_in_order(os.path.join('stl', 'view'))
        self.assertEqual(self.shown()[0], text)
        self.assertEqual(self.shown()[1]['mode'], 'live')
        self.edit(p, 'width = 60;', 'width = 70;')
        r = self.scad_run(p, 'live:box', '--quiet')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('width = 70;', self.shown()[0])
        self.assertEqual(self.shown()[1]['mode'], 'live:box')
        # The lid fails, the box changed: the box moves in, the lid's file and the snapshot stay.
        shown = self.shown()[0]
        view_dir = os.path.join(self.dir, 'stl', 'view')
        lid = Path(view_dir, 'lid.stl').read_bytes()
        box = Path(view_dir, 'box_white.stl').read_bytes()
        self.edit(p, 'width = 70;', 'width = 80;')
        self.edit(p, 'module lid() {\n', 'module lid() {\n    assert($part_only != "lid", "the lid breaks");\n')
        r = self.scad_run(p, 'live', '--quiet')
        self.assertNotEqual(r.returncode, 0)
        self.assertNotEqual(Path(view_dir, 'box_white.stl').read_bytes(), box)
        self.assertEqual(Path(view_dir, 'lid.stl').read_bytes(), lid)
        self.assertEqual(self.shown()[0], shown)
        info = self.shown()[1]
        self.assertEqual(info['behind']['mode'], 'live')
        self.assertIn('lid', info['behind']['why'])
        self.assertNotIn('<stdin>', info['behind']['why'])

@needs_openscad
class Trials(Folder):
    def test_range_too_wide(self):
        # The wall is cut through when width drops under 16: the range says 10, so the test must say so.
        top = TOP
        body = ('assert(width >= 16, "width under 16 cuts the wall");\n'
                'in_part("box") paint("white") cube([width, 10, 10]);')
        p = self.write('d.scad', design(top, body))
        lines = []
        t = scad_trials.Test(p, lines.append, jobs=2, timeout=120)
        t.run(tests=['ends', 'steps'])
        text = '\n'.join(lines)
        self.assertTrue(t.failed, text)
        self.assertIn('RANGE TOO WIDE: width', text)

    def test_trials_step_around_the_d_values(self):
        body = ('assert(width >= 16, "width under 16 cuts the wall");\n'
                'in_part("box") paint("white") cube([width, 10, 10]);')
        p = self.write('d.scad', design(TOP, body))
        lines = []
        t = scad_trials.Test(p, lines.append, jobs=2, timeout=120, base=[('width', 15)])
        t.run(tests=['steps'])
        text = '\n'.join(lines)
        # Around 15 the steps are 10 and 20; 10 fails. Around the file's 20 they would be 15 and 25.
        self.assertIn('trial width = 10: FAILED', text)
        self.assertNotIn('width = 25', text)

    def test_fixed_ok_values_are_not_tried(self):
        body = 'in_part("box") paint("white") cube([width + gap, 10, 10]);'
        p = self.write('d.scad', design(TOP, body, hidden_extra='gap = 2; // fixed-ok: a standard size\n'))
        lines = []
        scad_trials.Test(p, lines.append, jobs=2, timeout=120).run(tests=['ends'])
        text = '\n'.join(lines)
        self.assertIn('fixed on purpose (fixed-ok), not tried: gap', text)
        self.assertNotIn('gap = ', text)

    def test_all_view_is_tried_at_both_ends(self):
        # Code that runs only for the whole model breaks at the top of the range: each part alone passes.
        body = ('in_part("box") paint("white") cube([width, 10, 10]);\n'
                'if (part == "all") assert(width < 40, "the whole model breaks at 40");')
        p = self.write('d.scad', design(TOP, body))
        lines = []
        t = scad_trials.Test(p, lines.append, jobs=2, timeout=120)
        t.run(tests=['extremes'])
        text = '\n'.join(lines)
        self.assertIn('trial all high: FAILED: all (the whole model)', text)
        self.assertIn('trial all low: ok', text)

    def test_clean_design_passes(self):
        body = 'in_part("box") paint("white") cube([width, 10, 10]);'
        p = self.write('d.scad', design(TOP, body))
        lines = []
        t = scad_trials.Test(p, lines.append, jobs=2, timeout=120)
        t.run(tests=['ends', 'steps', 'extremes'])
        self.assertFalse(t.failed, '\n'.join(lines))
        self.assertGreater(t.count, 0)


@needs_bosl2
class Doc(Folder):
    def test_write_then_check(self):
        p = self.template()
        readme = os.path.join(self.dir, 'README.md')
        with open(readme, 'w', encoding='utf8') as f:
            f.write('# Pen box\n\n<!-- hand: why -->\nTo keep pens.\n<!-- /hand -->\n')
        project_doc.write(p, pictures=False)
        text = read_text(readme)
        self.assertIn('To keep pens.', text)
        self.assertIn(scad.sha12(p), text)
        # A reader without the kit can look up the rule names the document cites (A/B round 4).
        self.assertIn('https://github.com/heavior/cad-apprentice', text.split('Script hash')[-1])
        self.assertEqual([x for x in project_doc.check(p) if 'stale' in x], [])
        # Change the design: the doc goes stale.
        with open(p, 'a', encoding='utf8') as f:
            f.write('\n// a change\n')
        self.assertTrue(any('stale' in x for x in project_doc.check(p)))


@needs_openscad
class Stdin(Folder):
    def test_a_design_read_from_stdin_renders_as_the_file(self):
        # What the snapshot rests on: OpenSCAD reads a design from stdin ("-"); its include and its SVG
        # import resolve against the working folder, so from the design's folder the STL is the file's.
        self.write('sub/inc.scad', 'w = 5;\n')
        self.write('sub/sq.svg', '<svg xmlns="http://www.w3.org/2000/svg" width="10mm" height="10mm" '
                                 'viewBox="0 0 10 10"><rect x="0" y="0" width="10" height="10"/></svg>\n')
        p = self.write('d.scad', 'include <sub/inc.scad>\nlinear_extrude(w) import("sub/sq.svg");\n')
        text = read_text(p)
        run = lambda out, *a, **kw: subprocess.run([scad.binary(), '-o', out, '-D', 'w=7'] + list(a),
                                                   capture_output=True, text=True, timeout=300, **kw)
        from_file = os.path.join(self.dir, 'file.stl')
        from_stdin = os.path.join(self.dir, 'stdin.stl')
        self.assertEqual(run(from_file, p).returncode, 0)
        r = run(from_stdin, '-', input=text, cwd=self.dir)
        self.assertEqual(r.returncode, 0, r.stderr)
        tri = lambda f: sorted(tuple(map(tuple, t)) for t in stl_check.read(f))
        self.assertTrue(tri(from_file))
        self.assertEqual(tri(from_stdin), tri(from_file))
        self.assertAlmostEqual(mesh.check(from_stdin, None)['size'][2], 7, places=3)
        # From elsewhere the include and the import fail.
        r = run(os.path.join(self.dir, 'lost.stl'), '-', input=text, cwd='/')
        self.assertIn("Can't", r.stdout + r.stderr)

    def test_a_run_of_a_text_names_the_design_in_its_log(self):
        # scad.run(text=) renders the text through stdin from the design's folder; the log names the design.
        self.write('sub/inc.scad', 'w = 5;\n')
        p = self.write('d.scad', 'include <sub/inc.scad>\necho(nothing_here);\ncube(1);\n')
        r = scad.run(p, os.path.join(self.dir, 'd.stl'), text='include <sub/inc.scad>\necho(nothing_here);\ncube(w);\n')
        self.assertIn('unknown variable "nothing_here" in file d.scad, line 2', r.log)
        self.assertNotIn('<stdin>', r.log)
        self.assertNotIn("Can't", r.log)
        # With -D too: the name is still the design's.
        r = scad.run(p, os.path.join(self.dir, 'd.stl'), defines=[('w', 6), ('$part_only', 'box')],
                     text='include <sub/inc.scad>\necho(nothing_here);\ncube(w);\n')
        self.assertIn('unknown variable "nothing_here" in file d.scad, line 2', r.log)


class Preview(Folder):
    # scad_preview.py, the viewer's Customizer worker: what it reads as parameters, and one render.
    TOP = '''/* [Size] */
// Width of the box
width = 20; // [10:5:40]
// Lid style
lid = "flat"; // [flat:Flat lid, dome:Domed lid]
// Add a hole
hole = "yes"; // [yes, no]
// Round the corners
round = true;
// Name on the lid
label = "box"; // 12
// Body color
body = "#ff0000"; // color
// Size of the foot
foot = [4, 4]; // [1:10]
'''
    EXTRA = ('''wall = 1.6; // range 0.8:0.4:3  the side wall's thickness (mm)
// A note about the design, not a caption.
lip = 0.5; // range 0.2:0.1:1
no_range = 3;
''')

    def test_unit_from_the_caption(self):
        # A file has no unit field: the panel shows the one the caption names, and never guesses.
        import scad_preview
        u = scad_preview.unit_of
        self.assertEqual(u('Tower height (mm)'), ('mm', 'Tower height'))
        self.assertEqual(u('Free height (mm; capped at 60)'), ('mm', 'Free height (mm; capped at 60)'))
        self.assertEqual(u('Wall thickness in mm')[0], 'mm')
        self.assertEqual(u('Tilt, degrees')[0], '°')
        self.assertEqual(u('Angle (°)'), ('°', 'Angle'))
        self.assertEqual(u('Opening in percent')[0], '%')
        for none in ('wheel(s) to fit', 'share of the depth', 'summing', ''):
            self.assertEqual(u(none), ('', none))

    def params(self):
        import scad_preview
        p = self.write('d.scad', design(self.TOP, 'in_part("box") paint("white") cube([width, 10, 10]);',
                                        hidden_extra=self.EXTRA))
        return p, {q['name']: q for q in scad_preview.params(p)}

    @needs_openscad
    def test_kinds_tabs_and_more(self):
        _, by_name = self.params()
        self.assertEqual(by_name['width']['kind'], 'number')
        self.assertEqual((by_name['width']['low'], by_name['width']['high'], by_name['width']['step']), (10, 40, 5))
        self.assertEqual(by_name['width']['value'], 20)
        self.assertIsInstance(by_name['width']['value'], int, 'a whole number stays whole')
        self.assertEqual(by_name['width']['help'], 'Width of the box')
        self.assertEqual(by_name['width']['tab'], 'Size')
        self.assertEqual(by_name['lid']['kind'], 'choice')
        self.assertEqual(by_name['lid']['options'], [{'value': 'flat', 'label': 'Flat lid'},
                                                     {'value': 'dome', 'label': 'Domed lid'}])
        self.assertTrue(by_name['hole'].get('switch'), 'a [yes, no] choice shows as a switch')
        self.assertEqual(by_name['round']['kind'], 'bool')
        self.assertEqual(by_name['label']['kind'], 'text')
        self.assertEqual(by_name['label']['maxlength'], 12)
        self.assertEqual(by_name['body']['kind'], 'color')
        self.assertEqual(by_name['foot']['kind'], 'vector')
        self.assertEqual(by_name['foot']['value'], [4, 4])
        # Hidden values with a range go in the last tab. Their own words after the range win over the
        # comment above; with none, the comment above is the help.
        self.assertTrue(by_name['wall']['more'])
        self.assertEqual((by_name['wall']['help'], by_name['wall']['unit']), ("the side wall's thickness", 'mm'))
        self.assertEqual(by_name['lip']['help'], 'A note about the design, not a caption.')
        self.assertNotIn('no_range', by_name)
        self.assertNotIn('part', by_name)
        self.assertFalse(any(q['more'] for n, q in by_name.items() if n not in ('wall', 'lip')))

    @needs_openscad
    def test_render_and_error(self):
        p, _ = self.params()
        tool = os.path.join(TOOLS, 'scad_preview.py')
        out = os.path.join(self.dir, 'v1')
        r = subprocess.run([sys.executable, tool, p, out, '--values', json.dumps({'width': 35})],
                           capture_output=True, text=True, timeout=300)
        res = read_json(os.path.join(out, 'result.json'))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(res['ok'], res)
        self.assertEqual([f['part'] for f in res['files']], ['box'])
        self.assertAlmostEqual(mesh.volume(res['files'][0]['stl']), 35 * 10 * 10, delta=1)
        # A value that leaves nothing to print says so, and the exit code is 1.
        out = os.path.join(self.dir, 'v2')
        r = subprocess.run([sys.executable, tool, p, out, '--values', json.dumps({'width': 0})],
                           capture_output=True, text=True, timeout=300)
        res = read_json(os.path.join(out, 'result.json'))
        self.assertEqual(r.returncode, 1)
        self.assertFalse(res['ok'])
        self.assertTrue(res['error'])

    @needs_openscad
    def test_a_part_drawn_only_when_picked_does_not_stop_a_preview(self):
        # A test piece listed in parts that the whole view leaves out: a round passes, so the preview shows
        # the rest. A part the values empty on its own too still stops it, as it stops a round.
        top = ('/* [Size] */\n// Width\nwidth = 20; // [10:5:40]\n'
               '// Show the test piece\ntest_piece = "no"; // [yes, no]\n')
        p = self.write('t.scad', design(top, """if (test_piece == "no" || part == "box") in_part("box") paint("white") cube([width, 10, 10]);
if (test_piece == "yes" || part == "fit") in_part("fit") paint("red") cube([5, 5, 5]);
if (width < 40) in_part("pin") paint("white") translate([60, 0, 0]) cube([5, 5, 5]);""",
                                        parts='"box", "fit", "pin"',
                                        colors='["box", ["white"]], ["fit", ["red"]], ["pin", ["white"]]'))

        def preview(name, **values):
            out = os.path.join(self.dir, name)
            subprocess.run([sys.executable, os.path.join(TOOLS, 'scad_preview.py'), p, out, '--values', json.dumps(values)],
                           capture_output=True, text=True, timeout=300)
            return read_json(os.path.join(out, 'result.json'))

        for i, (values, parts) in enumerate([({'width': 25}, ['box', 'pin']), ({'test_piece': 'yes'}, ['fit', 'pin'])]):
            res = preview('v%d' % i, **values)
            self.assertTrue(res['ok'], res)
            self.assertEqual([f['part'] for f in res['files']], parts)
        res = preview('empty', width=40)
        self.assertFalse(res['ok'])
        self.assertEqual(res['short'], 'pin is empty with these values')

    @needs_openscad
    def test_a_preview_renders_the_snapshot_while_the_design_does_not_read(self):
        # --from: the worker renders the snapshot's text, from the design's folder (its include
        # resolves), while the design file holds the agent's half-done edit (D4).
        self.write('sub/h.scad', 'h = 7;\n')
        snap = design(self.TOP + '// Depth of the box\ndepth = 10; // [5:5:30]\n',
                      'include <sub/h.scad>\nin_part("box") paint("white") cube([width, depth, h]);')
        p = self.write('d.scad', 'width = ;\n')
        copy = self.write('out/preview/1/shown.scad', snap)
        tool = os.path.join(TOOLS, 'scad_preview.py')
        out = os.path.join(self.dir, 'v1')
        r = subprocess.run([sys.executable, tool, p, out, '--values', json.dumps({'width': 35}), '--from', copy],
                           capture_output=True, text=True, timeout=300)
        res = read_json(os.path.join(out, 'result.json'))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(res['ok'], res)
        self.assertEqual([f['part'] for f in res['files']], ['box'])
        self.assertAlmostEqual(mesh.volume(res['files'][0]['stl']), 35 * 10 * 7, delta=1)
        # The parameters are the snapshot's too.
        r = subprocess.run([sys.executable, tool, p, '--params', '--from', copy],
                           capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stderr)
        by_name = {q['name']: q for q in json.loads(r.stdout)['params']}
        self.assertEqual((by_name['width']['value'], by_name['depth']['value']), (20, 10))
        # Without --from it renders the file as it is now, as before.
        out = os.path.join(self.dir, 'v2')
        r = subprocess.run([sys.executable, tool, p, out, '--values', json.dumps({'width': 35})],
                           capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 1)
        res = read_json(os.path.join(out, 'result.json'))
        self.assertEqual(res['short'], 'Design has an error')
        # A snapshot that fails names the design, not <stdin>.
        bad = self.write('out/preview/2/shown.scad', snap.replace('cube([width, depth, h]);', 'assert(width < 30, "too wide") cube(1);'))
        out = os.path.join(self.dir, 'v4')
        r = subprocess.run([sys.executable, tool, p, out, '--values', json.dumps({'width': 35}), '--from', bad],
                           capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 1)
        res = read_json(os.path.join(out, 'result.json'))
        self.assertIn('too wide', res['error'])
        self.assertIn('d.scad', res['error'])
        self.assertNotIn('<stdin>', res['error'])
        # A crash with --from at the end still leaves its result.
        out = os.path.join(self.dir, 'v3')
        r = subprocess.run([sys.executable, tool, p, out, '--values', '{', '--from', copy],
                           capture_output=True, text=True, timeout=300)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(read_json(os.path.join(out, 'result.json'))['short'], 'Preview crashed')

    # Every widget form OpenSCAD's Customizer reads (its manual, "Customizer"), as the panel gets it.
    EVERY = '''/* [All] */
// numeric dropdown
n_drop = 2; // [0, 1, 2, 3]
// labeled numeric dropdown
n_lab = 20; // [10:Small, 20:Medium, 30:Large]
// string dropdown
s_drop = "foo"; // [foo, bar, baz]
// labeled string dropdown
s_lab = "S"; // [S:Small, M:Medium, L:Large]
// slider, the top only
max_only = 34; // [50]
// slider
min_max = 34; // [10:100]
// slider with a step
stepped = 2; // [0:0.5:10]
// spinbox
spin = 5;
// spinbox with a step
spin_step = 5.5; // 0.5
// checkbox
check = false;
// textbox
txt = "hello";
// textbox, at most 8 characters
txt_max = "ab"; // 8
// font
fnt = "Liberation Sans"; // font
// color
clr = "#00ff00"; // color
// vector
v1 = [1, 2];
// vector with a range
v2 = [1, 2, 3]; // [0:10]
// vector with a range and a step
v3 = [1, 2, 3, 4]; // [0:0.5:10]
'''
    # The design checks each value it gets: a value passed on wrong breaks the render.
    CHECKS = '''assert(n_drop == 3); assert(n_lab == 30); assert(s_drop == "baz"); assert(s_lab == "L");
assert(max_only == 50); assert(min_max == 10); assert(stepped == 9.5); assert(spin == -2); assert(spin_step == 7.5);
assert(check == true); assert(txt == "a \\"quoted\\" word"); assert(txt_max == "12345678"); assert(fnt == "Liberation Mono");
assert(clr == "#0000ff"); assert(v1 == [3, 4]); assert(v2 == [0, 5, 10]); assert(v3 == [0.5, 1, 1.5, 2]);
in_part("box") paint("white") cube([10, 10, 10]);'''

    @needs_openscad
    def test_every_customizer_form(self):
        import scad_preview
        p = self.write('every.scad', design(self.EVERY, self.CHECKS))
        got = {q['name']: (q['kind'], q['value'], q['low'], q['high'], q['step'], q['options'], q['maxlength'])
               for q in scad_preview.params(p)}
        opts = lambda *o: [{'value': v, 'label': l} for v, l in o]
        self.assertEqual(got, {
            'n_drop': ('choice', 2, None, None, None, opts((0, '0'), (1, '1'), (2, '2'), (3, '3')), None),
            'n_lab': ('choice', 20, None, None, None, opts((10, 'Small'), (20, 'Medium'), (30, 'Large')), None),
            's_drop': ('choice', 'foo', None, None, None, opts(('foo', 'foo'), ('bar', 'bar'), ('baz', 'baz')), None),
            's_lab': ('choice', 'S', None, None, None, opts(('S', 'Small'), ('M', 'Medium'), ('L', 'Large')), None),
            'max_only': ('number', 34, 0, 50, 1, None, None),
            'min_max': ('number', 34, 10, 100, 1, None, None),
            'stepped': ('number', 2, 0, 10, 0.5, None, None),
            'spin': ('number', 5, None, None, 1, None, None),
            'spin_step': ('number', 5.5, None, None, 0.5, None, None),
            'check': ('bool', False, None, None, None, None, None),
            'txt': ('text', 'hello', None, None, None, None, None),
            'txt_max': ('text', 'ab', None, None, None, None, 8),
            'fnt': ('font', 'Liberation Sans', None, None, None, None, None),
            'clr': ('color', '#00ff00', None, None, None, None, None),
            'v1': ('vector', [1, 2], None, None, None, None, None),
            'v2': ('vector', [1, 2, 3], 0, 10, 1, None, None),
            'v3': ('vector', [1, 2, 3, 4], 0, 10, 0.5, None, None),
        })
        # Each kind's value reaches OpenSCAD as itself: the design's asserts pass only if all do.
        values = {'n_drop': 3, 'n_lab': 30, 's_drop': 'baz', 's_lab': 'L', 'max_only': 50, 'min_max': 10,
                  'stepped': 9.5, 'spin': -2, 'spin_step': 7.5, 'check': True, 'txt': 'a "quoted" word',
                  'txt_max': '12345678', 'fnt': 'Liberation Mono', 'clr': '#0000ff', 'v1': [3, 4],
                  'v2': [0, 5, 10], 'v3': [0.5, 1, 1.5, 2]}
        out = os.path.join(self.dir, 'every')
        r = subprocess.run([sys.executable, os.path.join(TOOLS, 'scad_preview.py'), p, out, '--values', json.dumps(values)],
                           capture_output=True, text=True, timeout=300)
        res = read_json(os.path.join(out, 'result.json'))
        self.assertTrue(res['ok'], res)
        self.assertEqual(r.returncode, 0, r.stderr)

    @needs_openscad
    def test_a_formula_favorite_is_a_problem_row(self):
        # OpenSCAD leaves a formula out of its Customizer: the panel shows the row with why, and no control.
        import scad_preview
        p = self.write('f.scad', design('/* [Size] */\n// Width\nwidth = 20; // [10:5:40]\n// Depth\ndepth = width / 2;\n',
                                        'in_part("box") paint("white") cube([width, depth, 10]);'))
        by_name = {q['name']: q for q in scad_preview.params(p)}
        self.assertEqual(by_name['width']['kind'], 'number')
        self.assertEqual(by_name['depth']['kind'], 'problem')
        self.assertIsNone(by_name['depth']['value'])


@needs_openscad
@needs_pillow
class Shots(Folder):
    """Saved shots drawn by OpenSCAD: a note's camera lands each point where the viewer had it, the
    picture's height is the note's, hidden and see-through parts, and a whole list after a round."""
    MARKERS = ('color("black") cube(4, center = true);\n'
               'color("red") translate([40, 0, 0]) cube(4, center = true);\n'
               'color("lime") translate([0, 30, 0]) cube(4, center = true);\n'
               'color("blue") translate([0, 0, 20]) cube(4, center = true);\n')
    AT = {'black': (0, 0, 0), 'red': (40, 0, 0), 'lime': (0, 30, 0), 'blue': (0, 0, 20)}

    @staticmethod
    def found(im, height):
        # Where each marker color sits: the middle of its pixels. A face in shade is darker, so a color
        # counts by its own channel being clearly the biggest; black by all three being dark. Only the
        # picture, not the scale bar's strip under it.
        px, spots = im.load(), {}
        for y in range(height):
            for x in range(im.width):
                r, g, b = px[x, y]
                name = ('black' if max(r, g, b) < 40 else 'red' if r > 100 and g + b < 60 else
                        'lime' if g > 100 and r + b < 60 else 'blue' if b > 100 and r + g < 60 else None)
                if name:
                    spots.setdefault(name, []).append((x, y))
        return {k: (sum(p[0] for p in v) / len(v), sum(p[1] for p in v) / len(v))
                for k, v in spots.items() if len(v) > 20}

    def test_a_note_camera_puts_each_point_where_the_viewer_had_it(self):
        # Each view is written as the viewer saves it: where the camera is, what it looks at and which
        # way is up. The picture's right (r) and up (u) are worked out by hand for each, and a point p
        # should land at x = 400 + (p - target)·r / 0.2, y = 300 - (p - target)·u / 0.2 in an 800 x 600
        # picture 120 mm high (0.2 mm a pixel). Markers hidden behind another one are left out.
        import scad_pictures
        from PIL import Image
        p = self.write('markers.scad', self.MARKERS)
        s2, s3, s5, s6 = math.sqrt(2), math.sqrt(3), math.sqrt(5), math.sqrt(6)
        views = {
            # name: (from, up, right, picture's up, markers seen)
            'top': ((0, 0, 1), (0, 1, 0), (1, 0, 0), (0, 1, 0), 'red lime blue'),
            'front': ((0, -1, 0), (0, 0, 1), (1, 0, 0), (0, 0, 1), 'black red blue'),
            'roll30': ((0, -1, 0), (0.5, 0, s3 / 2), (s3 / 2, 0, -0.5), (0.5, 0, s3 / 2), 'black red blue'),
            'iso': ((1, -1, 1), (0, 0, 1), (1 / s2, 1 / s2, 0), (-1 / s6, 1 / s6, 2 / s6), 'black red lime blue'),
            'tilt': ((0, -1, 2), (0, 0, 1), (1, 0, 0), (0, 2 / s5, 1 / s5), 'black red lime blue'),
            'ry90': ((0, -1, 0), (1, 0, 0), (0, 0, -1), (1, 0, 0), 'black red blue'),
            'ry-90': ((0, -1, 0), (-1, 0, 0), (0, 0, 1), (-1, 0, 0), 'black red blue'),
        }
        target = (5, 5, 5)
        for name, (frm, up, right, pup, seen) in views.items():
            with self.subTest(name):
                cam = {'position': [t + 1000 * f for t, f in zip(target, frm)], 'target': list(target),
                       'up': list(up), 'view_height_mm': 120}
                png = os.path.join(self.dir, name + '.png')
                r, mmpx = scad_pictures.shoot(p, png, note=cam, size=(800, 600))
                self.assertTrue(r.ok, r.why())
                im = rgb(png)
                self.assertEqual(im.width, 800)
                spots = self.found(im, 600)
                self.assertEqual(sorted(spots), sorted(seen.split()), name)
                for color in seen.split():
                    d = [a - t for a, t in zip(self.AT[color], target)]
                    want = (400 + sum(a * b for a, b in zip(d, right)) / 0.2,
                            300 - sum(a * b for a, b in zip(d, pup)) / 0.2)
                    got = spots[color]
                    self.assertLess(math.hypot(got[0] - want[0], got[1] - want[1]), 3,
                                    '%s %s at %s, not %s' % (name, color, got, want))

    def test_the_height_is_the_notes(self):
        # A 40 mm cube from the front, the picture 100 mm high in 600 px: 240 px wide, and the bar says
        # 1/6 mm a pixel.
        import scad_pictures
        from PIL import Image
        p = self.write('cube.scad', 'color("red") cube(40, center = true);\n')
        png = os.path.join(self.dir, 'cube.png')
        cam = {'position': [0, -500, 0], 'target': [0, 0, 0], 'up': [0, 0, 1], 'view_height_mm': 100}
        r, mmpx = scad_pictures.shoot(p, png, note=cam, size=(800, 600))
        self.assertTrue(r.ok, r.why())
        self.assertAlmostEqual(mmpx, 100 / 600)
        im = rgb(png)
        self.assertEqual(im.size, (800, 660), 'the whole frame, and the bar under it')
        row = [x for x in range(im.width) if im.getpixel((x, 300))[0] > 100 and im.getpixel((x, 300))[1] < 100]
        self.assertAlmostEqual(len(row), 240, delta=240 * 0.02)
        self.assertAlmostEqual((min(row) + max(row) + 1) / 2, 400, delta=2)

    def test_a_camera_close_to_its_target_cuts_nothing_off(self):
        # A 4 mm picture puts OpenSCAD's camera 10 mm from the target. A plate 50 mm in front of the target,
        # behind that camera, still shows: an ortho picture cuts nothing off near the camera.
        import scad_pictures
        from PIL import Image
        p = self.write('plate.scad', 'color("red") translate([0, -50, 0]) cube([100, 1, 100], center = true);\n'
                                     'color("blue") cube(2, center = true);\n')
        png = os.path.join(self.dir, 'plate.png')
        cam = {'position': [0, -500, 0], 'target': [0, 0, 0], 'up': [0, 0, 1], 'view_height_mm': 4}
        self.assertLess(float(scad_pictures.note_args(cam)[0].split(',')[-1]), 11)
        r, _ = scad_pictures.shoot(p, png, note=cam, size=(400, 300))
        self.assertTrue(r.ok, r.why())
        c = rgb(png).getpixel((200, 150))
        self.assertTrue(c[0] > 100 and c[2] < 60, c)

    def mini(self):
        # A project as a round leaves it: a red cube with a blue one in front of it (from the front).
        from helpers import write_stl, cube_triangles
        os.makedirs(os.path.join(self.dir, 'stl', 'view'))
        write_stl(os.path.join(self.dir, 'stl', 'view', 'back.stl'), cube_triangles(-10, -10, -10, 20))
        write_stl(os.path.join(self.dir, 'stl', 'view', 'front.stl'), cube_triangles(-10, -40, -10, 20))
        self.write('view.json', json.dumps({'parts': [
            {'name': 'back', 'stl': 'stl/view/back.stl', 'color': 'red'},
            {'name': 'front', 'stl': 'stl/view/front.stl', 'color': 'blue'}]}))
        return self.write('out/scene.scad', 'color("red") import("../stl/view/back.stl");\n'
                                            'color("blue") import("../stl/view/front.stl");\n')

    def test_hidden_and_see_through_parts(self):
        import scad_pictures
        from PIL import Image
        scene = self.mini()
        where = scad_pictures.Project(scene)
        out = os.path.join(self.dir, 'pictures')
        cam = {'position': [0, -500, 0], 'target': [0, 0, 0], 'up': [0, 0, 1], 'view_height_mm': 60}
        middle = {}
        for name, extra in (('plain', {}), ('see', {'see_through': ['front']}), ('hide', {'hide': ['front']})):
            png, r, _ = scad_pictures.take(dict(extra, name=name, camera=cam, size=[400, 300]), where, out)
            self.assertTrue(r.ok, r.why())
            im = rgb(png)
            middle[name] = im.getpixel((200, 150))
            if name == 'hide':
                self.assertFalse([1 for x in range(0, 400, 2) for y in range(0, 300, 2)
                                  if im.getpixel((x, y))[2] > 100 and sum(im.getpixel((x, y))[:2]) < 60],
                                 'no blue left')
        plain, see, hide = middle['plain'], middle['see'], middle['hide']
        self.assertTrue(plain[2] > 100 and plain[0] < 60, plain)
        self.assertTrue(hide[0] > 100 and hide[2] < 60, hide)
        # Through the faded blue: mostly the red behind it, some blue.
        self.assertTrue(see[0] > see[2] > hide[2] + 20, (see, hide))
        self.assertEqual(read_text(scene), 'color("red") import("../stl/view/back.stl");\n'
                                           'color("blue") import("../stl/view/front.stl");\n')

    def test_a_list_after_a_round(self):
        # The hinged box's round, then three shots from its list: a named view with its scale bar, a
        # close-up from a point and a note's camera, each its own size.
        import shutil
        from PIL import Image
        box = os.path.join(self.dir, 'hinged_box.scad')
        shutil.copy(Joints.BOX, box)
        r = subprocess.run([sys.executable, os.path.join(TOOLS, 'scad_run.py'), box, 'round'],
                           capture_output=True, text=True, timeout=900)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        os.makedirs(os.path.join(self.dir, 'pictures'), exist_ok=True)
        with open(os.path.join(self.dir, 'pictures', 'shots.json'), 'w') as f:
            json.dump({'shots': [
                {'name': 'list/front', 'view': 'front', 'size': [800, 600]},
                {'name': 'list/close', 'camera': {'eye': [120, -80, 60], 'target': [0, 0, 10]}, 'size': [400, 300]},
                {'name': 'list/note', 'size': [400, 320], 'hide': ['lid'],
                 'camera': {'position': [300, -300, 300], 'target': [0, 0, 15], 'up': [-0.408, 0.408, 0.816],
                            'view_height_mm': 90}}]}, f)
        r = subprocess.run([sys.executable, os.path.join(TOOLS, 'scad_pictures.py'),
                            os.path.join(self.dir, 'out', 'scene.scad'), '--shots',
                            os.path.join(self.dir, 'pictures', 'shots.json')],
                           capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(r.stdout.splitlines()), 3, r.stdout)
        pics = os.path.join(self.dir, 'pictures', 'list')
        front = rgb(os.path.join(pics, 'front.png'))
        self.assertLessEqual(front.size, (800, 660))
        strip = [front.getpixel((x, y)) for x in range(front.width) for y in range(front.height - 30, front.height)]
        self.assertIn((0, 0, 0), strip, 'the scale bar')
        self.assertEqual(size_of(os.path.join(pics, 'close.png')), (400, 300))
        self.assertEqual(size_of(os.path.join(pics, 'note.png')), (400, 320))


if __name__ == '__main__':
    unittest.main()
