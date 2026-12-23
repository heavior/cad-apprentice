"""Tests that need no OpenSCAD: the check before a render, parameters, the Hidden tab, the trials'
helpers, mesh checks and the project document's helpers.

Run from the kit folder: python3 -m unittest discover openscad/tests
"""
import math, os, shutil, subprocess, sys, tempfile, unittest
from unittest import mock

from helpers import read_json, read_text, Folder, design, cube_triangles, write_stl, TEMPLATE, TOOLS, needs_pillow, rgb, size_of
from pathlib import Path
import json
import scad, scad_hinges, scad_lint, scad_params, scad_parts, scad_trials, scad_bundle, scad_run, mesh, project_doc, thin

TOP = '''/* [Size] */
// Width of the box
width = 20; // [10:5:40]
'''
BODY = 'in_part("box") paint("white") cube([width, 10, 10]);'


def levels(found, word):
    # The levels of the lint lines whose text holds word.
    return [lvl for lvl, no, msg in found if word in msg]


class Lint(Folder):
    def lint(self, text, publish=False):
        return scad_lint.lint(self.write('d.scad', text), publish)

    def test_template_has_no_errors(self):
        found = scad_lint.lint(TEMPLATE)
        self.assertEqual([f for f in found if f[0] == 'ERROR'], [])

    def test_template_has_no_errors_for_publishing(self):
        found = scad_lint.lint(TEMPLATE, publish=True)
        self.assertEqual([f for f in found if f[0] == 'ERROR'], [])

    def test_small_design_passes(self):
        self.assertEqual([f for f in self.lint(design(TOP, BODY)) if f[0] == 'ERROR'], [])

    def test_set_twice(self):
        found = self.lint(design(TOP + 'width = 30;\n', BODY))
        self.assertIn('ERROR', levels(found, 'set twice'))

    def test_no_part_switch(self):
        text = design(TOP, BODY).replace('part = "all";\n', '')
        self.assertIn('ERROR', levels(self.lint(text), 'no part = "all"'))

    def test_no_color_switch(self):
        text = design(TOP, BODY).replace('$color_only = "";\n', '')
        self.assertIn('ERROR', levels(self.lint(text), 'no $color_only'))

    def test_part_without_in_part(self):
        text = design(TOP, BODY, parts='"box", "lid"', colors='["box", ["white"]], ["lid", ["white"]]')
        self.assertIn('ERROR', levels(self.lint(text), 'no in_part("lid")'))

    def test_all_is_not_a_part_name(self):
        text = design(TOP, BODY + '\nin_part("all") cube(1);', parts='"box", "all"',
                      colors='["box", ["white"]]')
        self.assertIn('ERROR', levels(self.lint(text), '"all" is the whole model'))

    def test_paint_color_not_in_colors(self):
        found = self.lint(design(TOP, BODY + '\nin_part("box") paint("blue") cube(1);'))
        self.assertIn('ERROR', levels(found, 'paint("blue")'))

    def test_color_never_painted(self):
        found = self.lint(design(TOP, BODY, colors='["box", ["white", "red"]]'))
        self.assertIn('WARNING', levels(found, 'nothing is painted "red"'))

    def test_color_outside_paint(self):
        found = self.lint(design(TOP, BODY + '\nin_part("box") color("white") cube(1);'))
        self.assertIn('ERROR', levels(found, 'color() outside paint()'))

    def test_paint_module_over_several_lines(self):
        # A second review found a correct paint() written over three lines failing lint (rule SCAD-6).
        one = 'module paint(c) if ($color_only == "" || $color_only == c) color(c) children();\n'
        several = 'module paint(c)\n    if ($color_only == "" || $color_only == c)\n        color(c) children();\n'
        braces = 'module paint(c) {\n    if ($color_only == "" || $color_only == c)\n        color(c) children();\n}\n'
        for text in (several, braces):
            found = self.lint(design(TOP, BODY).replace(one, text))
            self.assertEqual(levels(found, 'color() outside paint()'), [], text)
        # A color() after the paint module still counts.
        found = self.lint(design(TOP, BODY + '\ncolor("white") cube(1);').replace(one, braces))
        self.assertIn('ERROR', levels(found, 'color() outside paint()'))

    def test_switch_above_every_tab(self):
        # Above every tab the Customizer shows a switch under "Parameters" (rule SCAD-4).
        text = 'part = "all";\n' + design(TOP, BODY).replace('part = "all";\n', '')
        self.assertIn('ERROR', levels(self.lint(text), 'part is above every tab'))

    def test_center_given_by_place(self):
        found = self.lint(design(TOP, 'in_part("box") paint("white") cube(width, true);'))
        self.assertEqual(levels(found, 'without center='), [])
        found = self.lint(design(TOP, 'in_part("box") paint("white") cube(width);'))
        self.assertIn('NOTE', levels(found, 'without center='))

    def test_switch_in_a_visible_tab(self):
        text = TOP + 'part = "all";\n' + design('', BODY).replace('part = "all";\n', '', 1)
        self.assertIn('ERROR', levels(self.lint(text), 'rule SCAD-4'))

    def test_part_as_a_dropdown(self):
        # part may sit in a visible tab as a dropdown of "all" and the parts (rule SCAD-4).
        text = TOP + 'part = "all"; // [all, box]\n' + design('', BODY).replace('part = "all";\n', '', 1)
        self.assertEqual(levels(self.lint(text), 'rule SCAD-4'), [])
        text = TOP + 'part = "all"; // [all, lid]\n' + design('', BODY).replace('part = "all";\n', '', 1)
        self.assertIn('ERROR', levels(self.lint(text), 'part offers [all, lid]'))

    def test_no_fa_fs(self):
        self.assertIn('WARNING', levels(self.lint(design(TOP, BODY)), '$fa'))
        self.assertEqual(levels(self.lint(design(TOP + '$fa = 6; $fs = 0.4;\n', BODY)), '$fa'), [])

    def test_shape_without_center_or_anchor(self):
        self.assertIn('NOTE', levels(self.lint(design(TOP, BODY)), 'rule SCAD-19'))
        body = 'in_part("box") paint("white") cube([width, 10, 10], center = true);'
        self.assertEqual(levels(self.lint(design(TOP, body)), 'rule SCAD-19'), [])

    def test_anchor_on_the_next_line(self):
        body = 'in_part("box") paint("white") cube([width, 10, 10],\n    center = true);'
        self.assertEqual(levels(self.lint(design(TOP, body)), 'rule SCAD-19'), [])

    def test_template_says_where_shapes_sit(self):
        self.assertEqual(levels(scad_lint.lint(TEMPLATE), 'rule SCAD-19'), [])

    def test_letters_outside_ascii(self):
        text = design(TOP.replace('// Width of the box', '// Width of the box, 45\u00b0'), BODY)
        self.assertIn('NOTE', levels(self.lint(text), 'ASCII'))
        self.assertIn('ERROR', levels(self.lint(text, publish=True), 'ASCII'))

    def test_favorite_without_caption(self):
        found = self.lint(design('/* [Size] */\nwidth = 20; // [10:5:40]\n', BODY))
        self.assertIn('WARNING', levels(found, 'no comment line above it'))

    def test_hidden_number_without_range(self):
        found = self.lint(design(TOP, BODY, hidden_extra='gap = 2;\n').replace(
            'cube([width, 10, 10])', 'cube([width + gap, 10, 10])'))
        self.assertIn('WARNING', levels(found, 'gap has no range'))

    def test_fixed_ok_needs_no_range(self):
        found = self.lint(design(TOP, BODY, hidden_extra='gap = 2; // fixed-ok: a standard size\n').replace(
            'cube([width, 10, 10])', 'cube([width + gap, 10, 10])'))
        self.assertEqual(levels(found, 'gap has no range'), [])

    def test_index_and_children_are_not_sizes(self):
        body = ('module row(p) { translate([p[3], 0, 0]) children(4); }\n'
                'in_part("box") paint("white") row([0, 1, 2, width]) cube([width, 10, 10]);')
        found = self.lint(design(TOP, body))
        self.assertEqual(levels(found, 'bare number'), [], found)

    def test_range_off_the_grid(self):
        found = self.lint(design('/* [Size] */\n// Width of the box\nwidth = 22; // [10:5:40]\n', BODY))
        self.assertTrue(any(lvl == 'ERROR' and 'width' in msg for lvl, no, msg in found), found)

    def test_unused_parameter(self):
        found = self.lint(design(TOP + '// Not used\nspare = 3; // [1:1:5]\n', BODY))
        self.assertIn('WARNING', levels(found, 'spare is set but never used'))

    def test_a_design_split_into_part_files(self):
        # A file per real part and a skeleton (rule DESIGN-44): the parameters stay in the main file for the
        # Customizer, the shapes that use them and paint them sit in the included files.
        self.write('skeleton.scad', '// shapes every part is built from\nfunction outline(w) = [[0, 0], [w, 0], [w, 5]];\n')
        self.write('parts/box.scad', '// the box\nmodule box() paint("red") linear_extrude(height) polygon(outline(width));\n')
        top = (TOP + '// Height\nheight = 4; // [1:1:9]\n// Not used anywhere\nspare = 3; // [1:1:5]\n')
        body = ('include <skeleton.scad>\ninclude <parts/box.scad>\n'
                'in_part("box") paint("white") cube([width, 10, 10]);\nin_part("box") box();')
        found = self.lint(design(top, body, colors='["box", ["white", "red"]]'))
        self.assertEqual([f for f in found if f[0] == 'ERROR'], [], found)
        self.assertEqual(levels(found, 'height is set but never used'), [], found)
        self.assertEqual(levels(found, 'nothing is painted "red"'), [], found)
        self.assertIn('WARNING', levels(found, 'spare is set but never used'))

    def test_true_false_favorite(self):
        top = TOP + '// A lid\nlid = true;\n'
        body = BODY + '\nif (lid) in_part("box") paint("white") cube(1);'
        self.assertIn('NOTE', levels(self.lint(design(top, body)), 'lid is true/false'))
        self.assertIn('WARNING', levels(self.lint(design(top, body), publish=True), 'lid is true/false'))

    def test_fn_for_the_whole_file(self):
        found = self.lint(design(TOP, BODY, hidden_extra='$fn = 128;\n'))
        self.assertIn('WARNING', levels(found, '$fn'))

    def test_minkowski(self):
        body = 'in_part("box") paint("white") minkowski() { cube([width, 10, 10]); sphere(1); }'
        self.assertIn('NOTE', levels(self.lint(design(TOP, body)), 'minkowski'))
        self.assertIn('WARNING', levels(self.lint(design(TOP, body), publish=True), 'minkowski'))

    def test_debug_marks(self):
        body = BODY + '\n!in_part("box") cube(1);\n*in_part("box") cube(1);\n%in_part("box") cube(1);\n#in_part("box") cube(1);'
        found = self.lint(design(TOP, body))
        # ! * % change what is exported, so they stop the run; # only highlights.
        self.assertEqual(sorted(levels(found, 'debug mark')), ['ERROR', 'ERROR', 'ERROR', 'WARNING'])
        found = self.lint(design(TOP, body), publish=True)
        self.assertEqual(levels(found, 'debug mark'), ['ERROR'] * 4)

    def test_two_debug_marks_on_one_line(self):
        found = self.lint(design(TOP, BODY + '\nin_part("box") { !cube(1); #cube(2); }'))
        self.assertEqual(sorted(levels(found, 'debug mark')), ['ERROR', 'WARNING'])

    def test_not_debug_marks(self):
        # Multiply, modulo and a color in quotes are not debug marks.
        body = BODY + '\nin_part("box") paint("white") cube([width * 2, width % 7, 1]);\necho("#fff");'
        self.assertEqual(levels(self.lint(design(TOP, body)), 'debug mark'), [])

    def test_debug_mark_after_a_transform(self):
        body = BODY + '\nin_part("box") translate([1, 0, 0]) *cube(1);\nin_part("box") translate([1, 0, 0])\n  #cube(1);'
        self.assertEqual(sorted(levels(self.lint(design(TOP, body)), 'debug mark')), ['ERROR', 'WARNING'])

    def test_maths_on_the_next_line_is_not_a_mark(self):
        top = TOP + 'size = width\n  * 2; // range 20:10:80\n'
        body = BODY + '\nin_part("box") paint("white") cube([size, f(1) * width, width\n  * 2]);\nfunction f(a) = a;'
        self.assertEqual(levels(self.lint(design(top, body)), 'debug mark'), [])

    def test_in_part_name_not_in_parts(self):
        found = self.lint(design(TOP, BODY + '\nin_part("lid") paint("white") cube(1);'))
        self.assertIn('ERROR', levels(found, 'in_part("lid")'))

    def test_paint_with_a_variable(self):
        top = TOP + 'shade = "white";\n'
        found = self.lint(design(top, BODY + '\nin_part("box") paint(shade) cube(1);'))
        self.assertIn('WARNING', levels(found, 'paint() of a variable'))
        self.assertEqual(levels(self.lint(design(TOP, BODY)), 'paint() of a variable'), [])

    def test_bosl2_with_use(self):
        found = self.lint('use <BOSL2/std.scad>\n' + design(TOP, BODY))
        self.assertIn('ERROR', levels(found, 'include <BOSL2/std.scad>'))

    def test_local_include(self):
        self.write('helper.scad', 'module helper() cube(1);\n')
        text = 'include <helper.scad>\n' + design(TOP, BODY)
        self.assertNotIn('ERROR', levels(self.lint(text), 'helper.scad'))
        self.assertIn('ERROR', levels(self.lint(text, publish=True), 'helper.scad'))

    def test_import_when_publishing(self):
        body = BODY + '\nin_part("box") paint("white") import("x.stl");'
        self.assertIn('ERROR', levels(self.lint(design(TOP, body), publish=True), 'import()'))


# A small design with joints: a box, and a lid on a hinge with the joint helpers pasted in (rule SCAD-34).
JOINT_TOP = '''/* [Moving parts] */
// How far the lid is open, degrees
lid_angle = 0; // [0:90]

/* [Size] */
// Width of the box
width = 20; // [10:5:40]

/* [Hidden] */
part = "all";
parts = ["box", "lid"];
colors = [["box", ["white"]], ["lid", ["white"]]];
$color_only = "";
$part_only = "";
$fa = 6; $fs = 0.4;
module paint(c) if ($color_only == "" || $color_only == c) color(c) children();
module box() paint("white") cube([width, 10, 10], center = true);
module lid() paint("white") translate([0, 0, 6]) cube([width, 10, 1], center = true);
'''
JOINT_BODY = 'in_part("box") box();\nhinge("lid", [1, 0, 0], [0, 5, 5], "lid_angle", lid_angle) in_part("lid") lid();\n'


def joint_design(body=JOINT_BODY, top=JOINT_TOP, helpers=None):
    return top + (helpers if helpers is not None else read_text(scad_lint.JOINTS)) + '\n' + body


class JointLint(Folder):
    def lint(self, text):
        return scad_lint.lint(self.write('d.scad', text))

    def errors(self, text):
        return [msg for lvl, no, msg in self.lint(text) if lvl == 'ERROR']

    def test_small_design_with_a_joint_passes(self):
        self.assertEqual(self.errors(joint_design()), [])

    def test_the_test_boxes(self):
        # Every hinged box passes but the one with a rotate() around the stay arm's hinge, which moves the
        # frame its pivot and axis are in.
        here = os.path.dirname(os.path.abspath(__file__))
        for v in ('', '_clash', '_squash', '_rebuild', '_together'):
            found = scad_lint.lint(os.path.join(here, 'hinged_box%s.scad' % v))
            self.assertEqual([f for f in found if f[0] == 'ERROR'], [], v)
        found = [f for f in scad_lint.lint(os.path.join(here, 'hinged_box_transform.scad')) if f[0] == 'ERROR']
        self.assertEqual(len(found), 1, found)
        self.assertIn('hinge("stay") stands inside rotate()', found[0][2])

    def test_helpers_changed(self):
        helpers = read_text(scad_lint.JOINTS).replace('rotate(a = a, v = axis)', 'rotate(a = -a, v = axis)')
        found = self.errors(joint_design(helpers=helpers))
        self.assertTrue(any('rotate(a = a, v = axis)' in m and 'word for word' in m for m in found), found)

    def test_helpers_missing(self):
        found = self.errors(joint_design(helpers='module in_part(p) children();\n'))
        self.assertTrue(any('has no module hinge()' in m for m in found), found)

    def test_by_must_be_a_driver(self):
        cases = {'"width"': 'is not in the /* [Moving parts] */ tab',
                 '"lid_tilt"': 'is no parameter of the design'}
        for by, why in cases.items():
            body = JOINT_BODY.replace('"lid_angle", lid_angle', '%s, %s' % (by, by[1:-1]))
            found = self.errors(joint_design(body))
            self.assertTrue(any(why in m for m in found), (by, found))
        found = self.errors(joint_design(JOINT_BODY.replace('"lid_angle"', 'lid_angle')))
        self.assertTrue(any('by is the driver\'s name in quotes' in m for m in found), found)

    def test_driver_without_range_or_with_a_wrong_name(self):
        found = self.errors(joint_design(top=JOINT_TOP.replace('lid_angle = 0; // [0:90]', 'lid_angle = 0;')))
        self.assertTrue(any('has no range' in m for m in found), found)
        top = JOINT_TOP.replace('lid_angle', 'lid_open')
        found = self.errors(joint_design(JOINT_BODY.replace('lid_angle', 'lid_open'), top))
        self.assertTrue(any('ends in _angle (degrees) or _slide (mm)' in m for m in found), found)
        body = JOINT_BODY.replace('hinge("lid", [1, 0, 0], [0, 5, 5],', 'slide("lid", [1, 0, 0],')
        found = self.errors(joint_design(body))
        self.assertTrue(any('so its name ends in _slide' in m for m in found), found)

    def test_t_must_be_the_driver(self):
        found = self.errors(joint_design(JOINT_BODY.replace('"lid_angle", lid_angle)', '"lid_angle", 45)')))
        self.assertTrue(any('t is 45, but it must be the driver lid_angle' in m for m in found), found)

    def test_one_driving_joint_per_driver(self):
        two = JOINT_BODY + 'hinge("lid2", [1, 0, 0], [0, 5, 5], "lid_angle", lid_angle) in_part("box") box();\n'
        found = self.errors(joint_design(two))
        self.assertTrue(any('lid_angle has 2 driving joints' in m for m in found), found)
        none = JOINT_BODY.replace('lid_angle)', 'lid_angle, function(a) a / 2)')
        found = self.errors(joint_design(none))
        self.assertTrue(any('lid_angle has no driving joint' in m for m in found), found)
        named = JOINT_BODY.replace('lid_angle)', 'lid_angle, angle = function(a) a / 2)')
        self.assertTrue(any('no driving joint' in m for m in self.errors(joint_design(named))))

    def test_moving_parts_tab_comes_first(self):
        top = JOINT_TOP.replace('/* [Moving parts] */', '/* [Size] */\nheight = 5; // [5:10]\n\n/* [Moving parts] */')
        found = self.errors(joint_design(JOINT_BODY.replace('[0, 5, 5]', '[0, 5, height]'), top))
        self.assertTrue(any('its first tab is /* [Moving parts] */' in m for m in found), found)

    def test_not_together_form(self):
        twice = 'echo("NOT_TOGETHER", "lid_angle", [1, 90], "lid_angle", [0, width]);\n'
        self.assertEqual(levels(self.lint(joint_design(JOINT_BODY + twice)), 'this NOT_TOGETHER'), ['ERROR'])
        for bad in ('echo("NOT_TOGETHER", "lid_angle", [1, 90]);\n',
                    'echo("NOT_TOGETHER", "lid_angle", 1, "width", [0, 80]);\n'):
            found = self.errors(joint_design(JOINT_BODY + bad))
            self.assertTrue(any('not well formed' in m for m in found), (bad, found))
        found = self.errors(joint_design(JOINT_BODY + 'echo("NOT_TOGETHER", "lid_angle", [1, width], "width", [0, 80]);\n'))
        self.assertTrue(any('NOT_TOGETHER names width, which moves no hinge() or slide()' in m for m in found), found)

    def test_where_a_joint_stands(self):
        cases = {'translate([0, 0, 1]) ' + JOINT_BODY.split('\n')[1]: 'stands inside translate()',
                 'translate([0, 0, 1]) {\n' + JOINT_BODY.split('\n')[1] + '\n}': 'stands inside translate()',
                 'in_part("lid") ' + JOINT_BODY.split('\n')[1].replace(' in_part("lid")', ''): 'stands inside in_part()',
                 'module lid_on() ' + JOINT_BODY.split('\n')[1] + '\nlid_on();': 'stands inside module lid_on'}
        for body, why in cases.items():
            found = self.errors(joint_design('in_part("box") box();\n' + body + '\n'))
            self.assertTrue(any(why in m for m in found), (body, found))

    def test_joints_in_joints_and_ifs_are_fine(self):
        body = ('in_part("box") box();\nif (width > 0) hinge("lid", [1, 0, 0], [0, 5, 5], "lid_angle", lid_angle) {\n'
                '    in_part("lid") lid();\n'
                '    for (k = [0:0]) hinge("tab", [0, 0, 1], [0, 0, 7], "lid_angle", lid_angle, function(a) a / 2)\n'
                '        in_part("lid") lid();\n}\n')
        self.assertEqual(self.errors(joint_design(body)), [])

    def test_hand_made_hinge(self):
        body = JOINT_BODY.replace('in_part("lid") lid();', 'in_part("lid") rotate([lid_angle, 0, 0]) lid();')
        found = self.errors(joint_design(body))
        self.assertTrue(any('in_part("lid") has a rotate() on its statement' in m for m in found), found)
        # The same part drawn again elsewhere with a translate() is found too.
        body = JOINT_BODY + 'in_part("lid") translate([0, 0, 1]) lid();\n'
        self.assertTrue(any('in_part("lid") has a translate()' in m for m in self.errors(joint_design(body))))

    def test_no_joint_checks_without_joints(self):
        # A design that never calls hinge() or slide() needs no helpers and no Moving parts tab.
        self.assertEqual(levels(self.lint(design(TOP, BODY)), 'rule SCAD-34'), [])


def split3(x):
    # The JOINT echo's three-part split of a number (openscad/template/joints.scad).
    i = math.floor(x)
    f = (x - i) * 1e6
    j = math.floor(f)
    return [i, j, (f - j) * 1e6]


def jrow(name, by, parent='', driving=True, kind='revolute', axis=(0, 0, 1), pivot=(0, 0, 0), curve=None, value=0):
    # One JOINT echo as read_echo gives it.
    if curve is None:
        curve = [[0, 0], [90, 90]] if driving else [[x * 2.25, x * 1.125] for x in range(41)]
    c = curve if isinstance(curve, str) else [[split3(a), split3(b)] for a, b in curve]
    return ['JOINT', kind, name, parent, [split3(x) for x in axis], [split3(x) for x in pivot], by, driving, value,
            split3(value), c]


RANGES = {'lid_angle': {'min': 0, 'max': 90, 'step': 1, 'value': 0},
          'knob_angle': {'min': 0, 'max': 90, 'step': 1, 'value': 0},
          'door_angle': {'min': 0, 'max': 90, 'step': 1, 'value': 0}}
PARTS = ['box', 'lid', 'knob', 'door', 'stay']


class JointTable(unittest.TestCase):
    def table(self, echoes, ranges=RANGES, parts=PARTS):
        return scad_parts.joint_table(echoes, ranges, parts)

    def good(self):
        # A box; a lid with a knob on it; a door with a stay that follows it.
        return [['ON_JOINT', 'box', ''],
                jrow('lid', 'lid_angle', axis=(-1, 0, 0), pivot=(0, 7123.456789123, -60.123456789)),
                ['ON_JOINT', 'lid', 'lid'],
                jrow('knob', 'knob_angle', parent='lid'), ['ON_JOINT', 'knob', 'knob'],
                jrow('door', 'door_angle'), ['ON_JOINT', 'door', 'door'],
                jrow('stay', 'door_angle', driving=False), ['ON_JOINT', 'stay', 'stay']]

    def problems(self, echoes, **kw):
        return self.table(echoes, **kw)[1]

    def assertProblem(self, echoes, words, **kw):
        found = self.problems(echoes, **kw)
        self.assertTrue(any(words in p for p in found), found)

    def test_split_numbers_join_back(self):
        for x in (7123.456789123, -60.123456789, 31.5, -0.75, 0):
            self.assertAlmostEqual(scad_parts.joined(split3(x)), x, delta=1e-9)
        self.assertIsNone(scad_parts.joined([1, 2]))

    def test_good_table(self):
        t, probs = self.table(self.good() + [['NOT_TOGETHER', 'lid_angle', [1, 90], 'door_angle', [0, 80]]])
        self.assertEqual(probs, [])
        lid = t['joints'][0]
        self.assertEqual(lid['axis'], [-1, 0, 0])
        self.assertAlmostEqual(lid['pivot'][1], 7123.456789123, delta=1e-9)
        self.assertAlmostEqual(lid['pivot'][2], -60.123456789, delta=1e-9)
        self.assertEqual(t['moving'], {'lid': {'joint': 'lid', 'grip': 'lid_angle'},
                                       'knob': {'joint': 'knob', 'grip': 'lid_angle'},
                                       'door': {'joint': 'door', 'grip': 'door_angle'},
                                       'stay': {'joint': 'stay', 'grip': 'door_angle'}})
        self.assertEqual(t['drivers']['door_angle'], {'min': 0, 'max': 90, 'step': 1, 'value': 0,
                                                      'joint': 'door', 'rebuild': False})
        self.assertEqual(t['joints'][3]['curve'][40], [90, 45])
        self.assertEqual(t['not_together'], [[['lid_angle', 1, 90], ['door_angle', 0, 80]]])

    def test_two_joints_share_a_name(self):
        self.assertProblem(self.good() + [jrow('lid', 'lid_angle', driving=False), ['ON_JOINT', 'box', 'lid']],
                           'two joints are named "lid"')

    def test_by_without_range(self):
        self.assertProblem(self.good() + [jrow('flap', 'flap_angle', curve='no range'), ['ON_JOINT', 'door', 'flap']],
                           'joint "flap" is moved by flap_angle, which has no range')

    def test_parent_is_no_joint(self):
        self.assertProblem(self.good() + [jrow('tab', 'lid_angle', driving=False, parent='hatch'),
                                          ['ON_JOINT', 'box', 'tab']], 'joint "tab" hangs on "hatch", which is no joint')

    def test_part_on_two_joints(self):
        self.assertProblem(self.good() + [['ON_JOINT', 'lid', '']], 'part lid is on joint "lid" and no joint')

    def test_joint_with_no_part(self):
        self.assertProblem(self.good() + [jrow('hatch', 'door_angle', driving=False)],
                           'joint "hatch" has no part on it or under it')
        # A joint with only a joint under it, and a part on that, carries the part.
        echoes = self.good() + [jrow('frame', 'lid_angle', driving=False), jrow('pane', 'lid_angle', driving=False,
                                                                              parent='frame'), ['ON_JOINT', 'box', 'pane']]
        self.assertFalse(any('"frame" has no part' in p for p in self.problems(echoes)))

    def test_moving_part_not_in_parts(self):
        self.assertProblem(self.good() + [['ON_JOINT', 'hatch', 'lid']], 'part hatch hangs on joint "lid" but is not in parts')

    def test_curve_missing_not_finite_or_not_rising(self):
        self.assertProblem(self.good() + [jrow('a', 'lid_angle', curve='flat'), ['ON_JOINT', 'box', 'a']],
                           'joint "a" has no curve')
        nan = '"JOINT", "revolute", "b", "", [[0, 0, 0], [0, 0, 0], [1, 0, 0]], [[nan, 0, 0]]'
        self.assertProblem(self.good() + [[nan]], 'joint "b": a number in its row is not finite')
        self.assertProblem(self.good() + [jrow('c', 'lid_angle', driving=False, curve=[[0, 0], [50, 1], [50, 2]]),
                                          ['ON_JOINT', 'box', 'c']], 'joint "c": its curve\'s driver values don\'t rise')

    def test_joints_with_only_the_part_all(self):
        echoes = [jrow('lid', 'lid_angle'), ['ON_JOINT', 'all', 'lid']]
        self.assertProblem(echoes, 'has joints but only the part "all"', parts=['all'])

    def test_driving_joints(self):
        self.assertProblem(self.good() + [jrow('lid2', 'lid_angle'), ['ON_JOINT', 'box', 'lid2']],
                           'lid_angle has 2 driving joints (lid, lid2)')
        echoes = [e for e in self.good() if e[:3] != ['JOINT', 'revolute', 'lid']] + [
            jrow('lid', 'lid_angle', driving=False)]
        self.assertProblem(echoes, 'lid_angle has no driving joint')

    def test_a_driver_outside_its_range(self):
        # The page poses a driver only inside its range, so a file value outside it is a problem.
        for v in (110, -5, 90.5):
            ranges = dict(RANGES, lid_angle=dict(RANGES['lid_angle'], value=v))
            echoes = [e if e[:3] != ['JOINT', 'revolute', 'lid'] else
                      jrow('lid', 'lid_angle', axis=(-1, 0, 0), pivot=(0, 7123.456789123, -60.123456789), value=v)
                      for e in self.good()]
            self.assertProblem(echoes, 'lid_angle = %s is outside its range 0 to 90 in the Moving parts tab: widen '
                               'the range to the object\'s, or set a value inside it (rule SCAD-34)'
                               % scad.literal(v), ranges=ranges)
            # A preview's values are the person's: the table still poses them, with no problem.
            self.assertEqual(scad_parts.joint_table(echoes, ranges, PARTS, file_values=False)[1], [])
        for v in (0, 90, 45.5):
            ranges = dict(RANGES, lid_angle=dict(RANGES['lid_angle'], value=v))
            self.assertFalse(any('outside its range' in p for p in self.problems(self.good(), ranges=ranges)), v)

    def test_not_together(self):
        nt = lambda *a: self.good() + [['NOT_TOGETHER'] + list(a)]
        self.assertProblem(nt('lid_angle', [1, 90], 'flap_angle', [0, 80]), 'NOT_TOGETHER names flap_angle, which moves no joint')
        self.assertProblem(nt('lid_angle', [1, 95], 'door_angle', [0, 80]), 'NOT_TOGETHER gives lid_angle [1, 95], outside its range [0, 90]')
        self.assertProblem(nt('lid_angle', [1, 90]), 'is not a NOT_TOGETHER')
        self.assertProblem(nt('lid_angle', [90, 1], 'door_angle', [0, 80]), 'is not a NOT_TOGETHER')
        self.assertProblem(nt('lid_angle', [0, 90], 'door_angle', [0, 80]), 'the file\'s values sit inside NOT_TOGETHER')
        self.assertFalse(any('sit inside' in p for p in self.problems(nt('lid_angle', [1, 90], 'door_angle', [0, 80]))))
        self.assertEqual(scad_parts.joint_table(nt('lid_angle', [0, 90], 'door_angle', [0, 80]), RANGES, PARTS,
                                                file_values=False)[1], [])

    def test_a_pivot_a_kilometer_away(self):
        self.assertProblem(self.good() + [jrow('far', 'lid_angle', driving=False, pivot=(0, 2e6, 0)),
                                          ['ON_JOINT', 'box', 'far']], 'joint "far": its pivot or axis has a number of a million')

    def test_not_a_joint_row(self):
        self.assertProblem(self.good() + [['JOINT', 'revolute', 'x']], 'a JOINT echo is not what openscad/template/joints.scad writes')

    def test_driver_ranges_come_from_the_moving_parts_tab(self):
        params = [dict(name='lid_angle', tab='Moving parts', low=0.0, high=110.0, step=None, value=0.0),
                  dict(name='width', tab='Size', low=50.0, high=90.0, step=5.0, value=60.0),
                  dict(name='knob_angle', tab='Moving parts', low=None, high=None, step=None, value=0.0)]
        self.assertEqual(scad_parts.driver_ranges(params, [('lid_angle', 30)]),
                         {'lid_angle': {'min': 0, 'max': 110, 'step': 1, 'value': 30}})


def moved_point(m, p):
    return [sum(m[i][j] * x for j, x in enumerate(list(p) + [1])) for i in range(3)]


class Poses(unittest.TestCase):
    # The pose of a part from the joint table (rule SCAD-34): a hinge turns about its axis through its
    # pivot, right-handed and in degrees as OpenSCAD's rotate(a, v); a slide moves along its axis; a joint
    # on a joint is moved by both, the outer one last.
    def table(self, rows, moving, values):
        return {'joints': rows, 'moving': {p: {'joint': j, 'grip': None} for p, j in moving.items()},
                'drivers': {d: {'value': v} for d, v in values.items()}, 'not_together': []}

    def row(self, name, by, kind='revolute', axis=(0, 0, 1), pivot=(0, 0, 0), parent='', curve=((0, 0), (90, 90))):
        return {'name': name, 'kind': kind, 'parent': parent, 'axis': list(axis), 'pivot': list(pivot), 'by': by,
                'driving': True, 'curve': [list(c) for c in curve]}

    def assertPoint(self, got, want):
        for g, w in zip(got, want):
            self.assertAlmostEqual(g, w, places=9)

    def test_a_hinge_turns_about_its_pivot(self):
        t = self.table([self.row('lid', 'lid_angle', axis=(-1, 0, 0), pivot=(0, 20, 32))], {'lid': 'lid'},
                       {'lid_angle': 90})
        m = scad_parts.part_pose(t, 'lid')
        self.assertPoint(moved_point(m, (0, 20, 32)), (0, 20, 32))    # the pivot stays
        # Right-handed about -X: the lid's front edge, 40 mm in front of the pivot, goes up.
        self.assertPoint(moved_point(m, (0, -20, 32)), (0, 20, 72))
        self.assertIsNone(scad_parts.part_pose(t, 'lid', {'lid_angle': 0}))   # at zero it stays put
        self.assertIsNone(scad_parts.part_pose(t, 'box'))                     # on no joint

    def test_a_slide_moves_along_its_axis(self):
        t = self.table([self.row('drawer', 'drawer_slide', kind='prismatic', axis=(0, -2, 0), curve=((0, 0), (35, 35)))],
                       {'drawer': 'drawer'}, {'drawer_slide': 20})
        self.assertPoint(moved_point(scad_parts.part_pose(t, 'drawer'), (1, 2, 3)), (1, -18, 3))

    def test_a_joint_on_a_joint(self):
        # A knob turning about Z on a lid that turns about X: knob first, then the lid.
        t = self.table([self.row('lid', 'lid_angle', axis=(1, 0, 0), pivot=(0, 0, 10)),
                        self.row('knob', 'knob_angle', axis=(0, 0, 1), pivot=(0, 5, 10), parent='lid')],
                       {'lid': 'lid', 'knob': 'knob'}, {'lid_angle': 90, 'knob_angle': 90})
        m = scad_parts.part_pose(t, 'knob')
        # (1, 5, 10): the knob turns it to (0, 6, 10); the lid turns that about X through z = 10 to (0, 0, 16).
        self.assertPoint(moved_point(m, (1, 5, 10)), (0, 0, 16))
        self.assertPoint(moved_point(scad_parts.part_pose(t, 'lid'), (1, 5, 10)), (1, 0, 15))

    def test_a_follower_reads_its_curve(self):
        stay = self.row('stay', 'lid_angle', curve=[(x * 2.75, x * 2.5) for x in range(41)])   # lookup [[0,0],[110,100]]
        stay['driving'] = False
        t = self.table([stay], {'stay': 'stay'}, {'lid_angle': 55})
        self.assertAlmostEqual(scad_parts.curve_at(stay['curve'], 55), 50)
        self.assertAlmostEqual(scad_parts.curve_at(stay['curve'], 56.375), 51.25)   # between two points
        self.assertPoint(moved_point(scad_parts.part_pose(t, 'stay'), (10, 0, 0)),
                         (10 * math.cos(math.radians(50)), 10 * math.sin(math.radians(50)), 0))

    def test_the_curve_holds_at_its_ends(self):
        curve = [[0, 0], [110, 100]]
        self.assertEqual(scad_parts.curve_at(curve, -5), 0)
        self.assertEqual(scad_parts.curve_at(curve, 200), 100)
        t = self.table([self.row('lid', 'lid_angle', curve=curve)], {'lid': 'lid'}, {'lid_angle': 0})
        self.assertEqual(scad_parts.part_pose(t, 'lid', {'lid_angle': 500}), scad_parts.part_pose(t, 'lid', {'lid_angle': 110}))

    def test_a_moved_import(self):
        self.assertEqual(scad_parts.moved({'pose': None}, 'import("a.stl");'), 'import("a.stl");')
        m = [[1.0, 0.0, 0.0, 2.5], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 1e-17], [0.0, 0.0, 0.0, 1.0]]
        self.assertEqual(scad_parts.moved({'pose': m}, 'import("a.stl");'),
                         'multmatrix([[1.0, 0.0, 0.0, 2.5], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], '
                         '[0.0, 0.0, 0.0, 1.0]]) import("a.stl");')

    def test_the_table_from_the_view_runs(self):
        # Every view run echoes every JOINT; each echoes ON_JOINT only for the part it draws. A part
        # live:a,b didn't draw keeps the last table's joint.
        rows = [jrow('lid', 'lid_angle'), jrow('door', 'door_angle')]
        run = lambda *on: {'part': on[0][0], 'result': type('R', (), {'ok': True, 'echoes': rows + [
            ['ON_JOINT', p, j] for p, j in on]})()}
        view = [run(('box', '')), run(('lid', 'lid'))]
        t, probs = scad_parts.view_table(view, RANGES, ['box', 'lid', 'door'], {'door': {'joint': 'door', 'grip': 'x'}})
        self.assertEqual(probs, [])
        self.assertEqual(t['moving'], {'lid': {'joint': 'lid', 'grip': 'lid_angle'},
                                       'door': {'joint': 'door', 'grip': 'door_angle'}})

    def test_designs_with_joints(self):
        self.assertTrue(scad_parts.has_joints(os.path.join(os.path.dirname(__file__), 'hinged_box.scad')))
        self.assertFalse(scad_parts.has_joints(TEMPLATE))


class Hinges(unittest.TestCase):
    # The hinge test's pure part (rule SCAD-34): swept boxes, pairs of drivers, the poses tried and skipped,
    # the pairs of parts to intersect, the cache keys. The table and boxes are tests/hinged_box.scad's.
    def box_table(self, **values):
        row = lambda name, by, kind, axis, pivot, parent='', hi=90, to=None: dict(
            name=name, kind=kind, parent=parent, axis=axis, pivot=pivot, by=by, driving=to is None,
            curve=[[0, 0], [hi, hi if to is None else to]])
        d = lambda hi, j: {'min': 0, 'max': hi, 'step': 1, 'value': values.get(j, 0), 'joint': None, 'rebuild': False}
        return {'joints': [row('lid', 'lid_angle', 'revolute', [-1, 0, 0], [0, 20, 32], hi=110),
                           row('knob', 'knob_angle', 'revolute', [0, 0, 1], [0, -10, 32], 'lid'),
                           row('stay', 'lid_angle', 'revolute', [-1, 0, 0], [31.5, 14, 24], hi=110, to=100),
                           row('drawer', 'drawer_slide', 'prismatic', [0, -1, 0], [0, 0, 0], hi=35),
                           row('door_l', 'flap_angle', 'revolute', [0, 0, -1], [-20.5, -25.75, 0]),
                           row('door_r', 'flap_angle', 'revolute', [0, 0, 1], [20.5, -25.75, 0], to=90)],
                'moving': {p: {'joint': j, 'grip': None} for p, j in (
                    ('lid', 'lid'), ('knob', 'knob'), ('stay', 'stay'), ('drawer', 'drawer'), ('handle', 'drawer'),
                    ('door_l', 'door_l'), ('door_r', 'door_r'))},
                'drivers': {'lid_angle': d(110, 'lid_angle'), 'knob_angle': d(90, 'knob_angle'),
                            'drawer_slide': d(35, 'drawer_slide'), 'flap_angle': d(90, 'flap_angle')},
                'not_together': [[['drawer_slide', 1, 35], ['flap_angle', 0, 80]]]}

    BOXES = {'box': ([-30, -20, 0], [30, 20, 30]), 'lid': ([-30, -20, 26], [30, 20, 32]),
             'knob': ([-6, -11, 32], [6, -9, 35]), 'stay': ([30.5, -6, 23], [32.5, 15, 25]),
             'drawer': ([-16, -20, 3], [16, 10, 14]), 'handle': ([-6, -24, 7.5], [6, -19.99, 9.5]),
             'door_l': ([-20.5, -26.5, 2.5], [-0.25, -25, 14.5]), 'door_r': ([0.25, -26.5, 2.5], [20.5, -25, 14.5])}

    def assertInside(self, box, outer):
        for i in range(3):
            self.assertLessEqual(outer[0][i], box[0][i] + 1e-9)
            self.assertGreaterEqual(outer[1][i], box[1][i] - 1e-9)

    def test_a_lid_swung_open_is_boxed_through_its_top(self):
        # B1: a lid turned 0 to 180 degrees stands straight up at 90; a box of its two ends would miss that.
        t = self.box_table()
        t['drivers']['lid_angle']['max'] = 180
        t['joints'][0]['curve'] = [[0, 0], [180, 180]]
        swept = scad_hinges.swept_box(t, 'lid', self.BOXES['lid'])
        # Its far bottom edge, 40 mm in front of the pivot and 6 below it, at its highest (near 90 degrees).
        top = 32 + math.hypot(40, 6)
        self.assertGreaterEqual(swept[1][2], top)
        self.assertLess(swept[1][2], top + 0.1)               # grown by the bulge and TOUCH_MM, no more
        self.assertAlmostEqual(swept[1][1], 60 + 0.031 + scad_parts.TOUCH_MM, places=2)   # at 180, behind
        for k in range(1001):   # every pose in between sits inside, between the samples too
            self.assertInside(scad_hinges.posed_box(self.BOXES['lid'], scad_hinges.pose(t, 'lid', {'lid_angle': 0.18 * k})), swept)

    def test_a_part_on_a_part_is_boxed_over_both_drivers(self):
        t = self.box_table()
        swept = scad_hinges.swept_box(t, 'knob', self.BOXES['knob'])
        for i in range(56):
            for j in range(46):
                m = scad_hinges.pose(t, 'knob', {'lid_angle': 2 * i, 'knob_angle': 2 * j})
                self.assertInside(scad_hinges.posed_box(self.BOXES['knob'], m), swept)

    def test_pairs_of_drivers(self):
        # The knob rides on the lid; the drawer comes out between the doors. The knob and the drawer never
        # come near each other, so knob_angle × drawer_slide is no pair, nor is any other.
        t = self.box_table()
        swept = scad_hinges.swept_boxes(t, self.BOXES)
        self.assertEqual(sorted(swept), sorted(t['drivers']))
        self.assertEqual(scad_hinges.driver_pairs(t, swept), [('lid_angle', 'knob_angle'), ('drawer_slide', 'flap_angle')])

    def test_poses_of_a_round(self):
        # Each driver at its ends, the pairs at their four ends; the file's pose left out, and the drawer
        # out with the doors shut skipped as NOT_TOGETHER.
        t = self.box_table()
        pairs = [('lid_angle', 'knob_angle'), ('drawer_slide', 'flap_angle')]
        tried, skipped = scad_hinges.poses(t, pairs)
        off = lambda vals: {d: v for d, v in vals.items() if v}
        self.assertEqual([off(v) for v in tried], [{'lid_angle': 110}, {'knob_angle': 90}, {'flap_angle': 90},
                                                   {'lid_angle': 110, 'knob_angle': 90},
                                                   {'drawer_slide': 35, 'flap_angle': 90}])
        self.assertEqual([(off(v), b) for v, b in skipped], [({'drawer_slide': 35}, t['not_together'][0])])
        self.assertTrue(all(len(v) == 4 for v in tried))
        self.assertEqual(scad_hinges.pose_text(t, skipped[0][0]), 'drawer_slide = 35')
        # Never knob_angle × drawer_slide: no pose moves both.
        self.assertFalse(any(v['knob_angle'] and v['drawer_slide'] for v in tried))
        # hinges: 9 values inside each range and the pairs on a 3 × 3 grid. 11 values a driver, the file's
        # one out: 40; each pair's grid adds the 4 with both off the file's values: 48. Of those, the
        # drawer out with the doors shut or at 45: 10 + 2 skipped.
        tried, skipped = scad_hinges.poses(t, pairs, sweep=True)
        self.assertEqual((len(tried), len(skipped)), (36, 12))
        self.assertIn({'lid_angle': 55, 'knob_angle': 45, 'drawer_slide': 0, 'flap_angle': 0}, tried)
        self.assertIn({'lid_angle': 0, 'knob_angle': 0, 'drawer_slide': 17.5, 'flap_angle': 90}, tried)
        # A file's value inside the range: both ends are tried.
        t = self.box_table(lid_angle=100)
        self.assertIn({'lid_angle': 0, 'knob_angle': 0, 'drawer_slide': 0, 'flap_angle': 0},
                      scad_hinges.poses(t, [])[0])

    def test_not_together_edges(self):
        t = self.box_table()
        box = t['not_together'][0]
        at = lambda d, f: scad_hinges.inside(t, {'lid_angle': 0, 'knob_angle': 0, 'drawer_slide': d, 'flap_angle': f})
        self.assertEqual(at(1, 80), box)       # both ends count
        self.assertIsNone(at(0.5, 0))
        self.assertIsNone(at(35, 81))

    def test_pairs_of_parts_to_intersect(self):
        t = self.box_table(lid_angle=100)
        pairs = lambda **v: [(a, b) for a, b, _, _ in scad_hinges.to_check(t, self.BOXES, dict(scad_hinges.file_values(t), **v))]
        # Shut, the lid comes down on the box; the knob on it moves with it, so it isn't checked against it.
        self.assertEqual(pairs(lid_angle=0), [('box', 'lid')])
        # The knob turned: only it against the lid it sits on. The lid and the box keep the file's pose (the
        # parts check's), and the knob is nowhere near the box.
        self.assertEqual(pairs(knob_angle=90), [('knob', 'lid')])
        # The doors swung open sit far from everything (their boxes don't meet).
        self.assertEqual(pairs(flap_angle=90), [])
        # A part on no joint never moves: two of those are never paired.
        self.assertEqual(pairs(), [])

    def test_a_part_drawn_at_its_pose_is_checked_by_its_drawing(self):
        # A part that changes shape with a driver is drawn where it sits: it counts as moved whatever its
        # relative pose, and its drawing's box stands in for its moved view box.
        t = self.box_table()
        vals = dict(scad_hinges.file_values(t), knob_angle=90)
        pairs = lambda drawn: [(a, b) for a, b, _, _ in scad_hinges.to_check(t, self.BOXES, vals, drawn)]
        self.assertEqual(pairs(None), [('knob', 'lid')])
        # Grown down through the lid and the box: the box is now near enough to try too.
        self.assertEqual(pairs({'knob': ([-6, -11, 20], [6, -9, 35])}), [('box', 'knob'), ('knob', 'lid')])
        # Drawn far away: nothing to try.
        self.assertEqual(pairs({'knob': ([500, 500, 500], [501, 501, 501])}), [])
        # A driver a part changes shape with is paired with every other: its swept box can't tell what it reaches.
        swept = scad_hinges.swept_boxes(t, self.BOXES)
        self.assertEqual(scad_hinges.driver_pairs(t, swept, {'knob_angle'}),
                         [('lid_angle', 'knob_angle'), ('knob_angle', 'drawer_slide'), ('knob_angle', 'flap_angle'),
                          ('drawer_slide', 'flap_angle')])

    def test_the_still_check_reads_the_rounds_text(self):
        # The design's colors come from the text the round drew, never from the file saved since.
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        stl = os.path.join(d, 'a.stl')
        write_stl(stl, cube_triangles())
        ok = scad.Result()
        ok.ok = True
        view = [dict(part='a', result=ok, stl=stl, defines=[('$part_only', 'a')])]
        path = os.path.join(d, 'gone.scad')        # no such file: reading it fails
        text = 'parts = ["a"];\ncolors = [["a", ["red"]]];\ncube(1);\n'
        test = scad_hinges.Test(path, view, {'joints': [], 'moving': {}, 'drivers': {}, 'not_together': []}, d,
                                text=text)
        test.still_check(d)
        self.assertEqual(test.still_tried, 0)

    def test_the_files_a_run_read(self):
        # OpenSCAD's depfile: Make's form, a space in a path written as "\\ ", the design as it was named.
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        dep = os.path.join(d, 'a.dep')
        with open(dep, 'w') as f:
            f.write('out/x.stl: \\\n\tdesign.scad \\\n\t/lib/my\\ parts/$#a.scad \\\n\t/lib/b.stl\n')
        self.assertEqual(scad.read_depfile(dep, cwd='/proj'),
                         ['/proj/design.scad', '/lib/my parts/$#a.scad', '/lib/b.stl'])
        self.assertIsNone(scad.read_depfile(os.path.join(d, 'none.dep')))

    def test_cache_keys(self):
        # A pair is passed again only with the same STLs at the same poses (rounded to 1e-9, -0 as 0).
        m = scad_hinges.pose(self.box_table(), 'lid', {'lid_angle': 110})
        k = lambda shas, mm: scad_hinges.key('pair', shas, scad_hinges.rounded(mm), ['b'], scad_hinges.rounded(scad_parts.IDENTITY))
        self.assertEqual(k(['a'], m), k(['a'], [[v + 1e-12 for v in r] for r in m]))
        self.assertNotEqual(k(['a'], m), k(['a2'], m))
        self.assertNotEqual(k(['a'], m), k(['a'], scad_hinges.pose(self.box_table(), 'lid', {'lid_angle': 109})))
        self.assertEqual(k(['a'], [[-0.0] * 4] * 4), k(['a'], [[0.0] * 4] * 4))
        self.assertEqual(len(k(['a'], m)), 64)


class Params(unittest.TestCase):
    def setUp(self):
        self.p = {p['name']: p for p in scad_params.read(TEMPLATE)}

    def test_favorite_slider(self):
        w = self.p['width']
        self.assertTrue(w['favorite'])
        self.assertEqual((w['value'], w['low'], w['high'], w['step']), (60, 30.0, 120.0, 5.0))
        self.assertEqual(w['tab'], 'Size')

    def test_dropdown(self):
        self.assertEqual(self.p['corners']['options'], ['round', 'sharp'])
        self.assertEqual(self.p['stripe']['options'], ['yes', 'no'])

    def test_hidden_range(self):
        w = self.p['wall']
        self.assertFalse(w['favorite'])
        self.assertEqual((w['low'], w['high'], w['step']), (1.2, 4.0, 0.4))

    def test_switches_are_not_parameters(self):
        for name in ('part', 'parts', 'colors', '$color_only', '$part_only'):
            self.assertNotIn(name, self.p)

    def test_formula_has_no_value(self):
        self.assertIsNone(self.p['rounding']['value'])


class Included(Folder):
    # A fit scene that includes the part shows the part's parameters too (OpenSCAD's own Customizer
    # leaves an included file's out), each in its place, with the file that sets it.
    def test_an_included_files_parameters_show(self):
        part = self.write('part.scad', '/* [Grip] */\n// Arm thickness\narm_t = 1.4; // [0.8:0.2:1.6]\n'
                                       '/* [Hidden] */\nmodule thing() cube(arm_t);\n')
        scene = self.write('scene.scad', '// A scene\ninclude <part.scad>\ninclude <BOSL2/std.scad>\n'
                                         '/* [Scene] */\n// Cup\ncup_d = 40; // [30:1:50]\nthing();\n')
        got = [(p['name'], p['tab'], os.path.basename(p['file'])) for p in scad_params.read_all(scene)]
        self.assertEqual(got, [('arm_t', 'Grip', 'part.scad'), ('cup_d', 'Scene', 'scene.scad')])
        self.assertEqual([str(f) for f in scad_params.includes(scene)], [str(Path(part).resolve())])

    def test_a_name_set_again_after_the_include_keeps_the_last(self):
        self.write('part.scad', '/* [Grip] */\narm_t = 1.4; // [0.8:0.2:1.6]\n')
        scene = self.write('scene.scad', 'include <part.scad>\n/* [Grip] */\narm_t = 1.2; // [0.8:0.2:1.6]\n')
        got = [(p['name'], os.path.basename(p['file']), p['value']) for p in scad_params.read_all(scene)]
        self.assertEqual(got, [('arm_t', 'scene.scad', 1.2)])

    def test_a_file_outside_the_project_is_never_its_own(self):
        # Save writes into the included files: one by ../ or an absolute path could be the person's.
        outside = self.write('victim.scad', '/* [Grip] */\nwidth = 5; // [1:1:99]\n')
        scene = self.write('design/main.scad', 'include <../victim.scad>\ninclude <%s>\n'
                                               '/* [Main] */\nh = 2; // [1:1:9]\n' % outside)
        project = os.path.join(self.dir, 'design')
        self.assertEqual(scad_params.includes(scene, top=project), [])
        self.assertEqual([p['name'] for p in scad_params.read_all(scene, top=project)], ['h'])
        # With no project named, the design's folder is the limit when this runs elsewhere.
        self.assertEqual(scad_params.includes(scene), [])

    def test_a_scene_in_a_subfolder_includes_its_projects_part(self):
        # A fit scene in fit/ that includes ../part.scad is the project's own; a file above the project isn't.
        project = os.path.join(self.dir, 'project')
        part = self.write('project/part.scad', '/* [Grip] */\narm_t = 1.4; // [0.8:0.2:1.6]\n')
        self.write('victim.scad', 'width = 5; // [1:1:99]\n')
        scene = self.write('project/fit/fit.scad', 'include <../part.scad>\ninclude <../../victim.scad>\n')
        self.assertEqual(scad_params.includes(scene, top=project), [Path(part).resolve()])
        self.assertEqual([p['name'] for p in scad_params.read_all(scene, top=project)], ['arm_t'])
        here = os.getcwd()
        try:
            os.chdir(project)          # the viewer runs its worker in the project
            self.assertEqual(scad_params.includes(scene), [Path(part).resolve()])
        finally:
            os.chdir(here)


class TopLevel(unittest.TestCase):
    def test_list_over_several_lines(self):
        text = 'colors = [\n  ["box", ["white", "red"]],\n  ["lid", ["white"]]\n];\nwidth = 20;\n'
        got = {a['name']: a for a in scad_params.top_level(text)}
        self.assertIn('colors', got)
        self.assertIn('width', got)
        self.assertEqual(got['width']['line'], 5)

    def test_semicolon_and_slashes_in_a_string(self):
        got = scad_params.top_level('label = "a; // b"; // the label\nw = 2;\n')
        self.assertEqual([a['name'] for a in got], ['label', 'w'])


class Values(unittest.TestCase):
    def test_literal(self):
        self.assertEqual(scad.literal('a'), '"a"')
        self.assertEqual(scad.literal(True), 'true')
        self.assertEqual(scad.literal(2.5), '2.5')
        self.assertEqual(scad.literal([1, 'x']), '[1, "x"]')
        # Past the basic set a character goes in as it is: OpenSCAD reads a \\u escape pair as two junk ones.
        self.assertEqual(scad.literal('caf\u00e9 \U0001F600'), '"caf\u00e9 \U0001F600"')

    def test_parse_value(self):
        self.assertEqual(scad.parse_value('["a", 2]'), ['a', 2])
        self.assertEqual(scad.parse_value('[["box", ["white", "red"]]]'), [['box', ['white', 'red']]])
        self.assertIs(scad.parse_value('true'), True)

    def test_a_number_openscad_cant_read_back_stops_at_d(self):
        # NaN, infinity and a number too big for a float would reach OpenSCAD as text it can't read
        # (-D w=nan is an unknown name there), and a saved shot with one breaks its list.
        for text in ('NaN', 'Infinity', '-Infinity', '1e999', '1' + '0' * 400, '[1, NaN]'):
            with self.subTest(text):
                with self.assertRaises(SystemExit) as e:
                    scad.parse_defines(['w=' + text])
                self.assertIn('can\'t read this number', str(e.exception))
        for name in ('a;b', '1x', 'x y', 'cube(1)'):
            with self.subTest(name):
                with self.assertRaises(SystemExit) as e:
                    scad.parse_defines([name + '=1'])
                self.assertIn('not a name OpenSCAD reads', str(e.exception))
        self.assertEqual(scad.parse_defines(['$fn=32', 'w=[1, 2.5]', 't="x"', 'b=true', 'u=undef']),
                         [('$fn', 32), ('w', [1, 2.5]), ('t', 'x'), ('b', True), ('u', None)])

    def test_run_never_passes_a_bad_define(self):
        # Every tool's -D goes through scad.run: one it can't pass is a failed run, and OpenSCAD isn't started.
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        out = os.path.join(d, 'x.stl')
        with mock.patch.object(scad, 'call') as call:
            for defines in ([('w', float('nan'))], [('w', [1, float('inf')])], [('w', 10 ** 400)], [('a;b', 1)],
                            [('w', {'a': 1})]):
                with self.subTest(defines):
                    r = scad.run(os.path.join(d, 'x.scad'), out, defines=defines)
                    self.assertFalse(r.ok)
                    self.assertIn('OpenSCAD was not run', r.why())
            call.assert_not_called()

    def test_timeout_and_jobs_take_plain_numbers(self):
        import argparse
        for bad in ('nan', 'inf', '0', '-1', 'x'):
            with self.subTest(bad), self.assertRaises(argparse.ArgumentTypeError):
                scad.seconds(bad)
        self.assertEqual(scad.seconds('2.5'), 2.5)
        for bad in ('-1', 'x', '1.5'):
            with self.subTest(bad), self.assertRaises(argparse.ArgumentTypeError):
                scad.jobs(bad)
        self.assertEqual((scad.jobs('0'), scad.jobs('3')), (0, 3))
        for tool in ('scad_run.py', 'scad_trials.py', 'scad_pictures.py', 'project_doc.py'):
            for flag in (['--jobs', '-1'], ['--timeout', 'nan']):
                with self.subTest(tool=tool, flag=flag):
                    r = subprocess.run([sys.executable, os.path.join(TOOLS, tool), 'none.scad'] + flag,
                                       capture_output=True, text=True, timeout=60)
                    self.assertEqual(r.returncode, 2, r.stderr)
                    self.assertNotIn('Traceback', r.stderr)
                    self.assertIn(flag[0], r.stderr)


class TestedVersions(unittest.TestCase):
    def test_note_only_for_an_older_version(self):
        # The tested version and newer ones print plain (updating is fine); an older one names
        # the tested version so the person knows where to look.
        self.assertEqual(scad.untested(scad.TESTED_OPENSCAD, scad.TESTED_OPENSCAD), '')
        self.assertEqual(scad.untested('2027.01.01', scad.TESTED_OPENSCAD), '')
        self.assertEqual(scad.untested('2.0.800', scad.TESTED_BOSL2), '')
        self.assertEqual(scad.untested('unknown', scad.TESTED_OPENSCAD), '')
        note = scad.untested('2025.06.01', scad.TESTED_OPENSCAD)
        self.assertIn('older than ' + scad.TESTED_OPENSCAD, note)
        self.assertIn('openscad/README.md', note)
        self.assertIn('older than', scad.untested('2.0.700', scad.TESTED_BOSL2))

    def test_the_pillow_line_says_how_to_update_an_old_one(self):
        with mock.patch.object(scad, 'pillow_install', return_value='brew install pillow'):
            self.assertEqual(scad.pillow_line('9.5.0'),
                             'Pillow: 9.5.0, too old. The pictures need %s or newer: brew upgrade pillow' % scad.PILLOW_MIN)
            self.assertEqual(scad.pillow_line('11.0.0'), 'Pillow: 11.0.0')
            self.assertEqual(scad.pillow_line(None), 'Pillow: not found. The pictures need it: brew install pillow')

    def test_the_check_prints_the_pillow_line(self):
        # "python3 scad.py" is what the agent runs to check the tools; an old Pillow is named there.
        import subprocess, sys, tempfile
        with tempfile.TemporaryDirectory() as d:
            os.mkdir(os.path.join(d, 'PIL'))
            with open(os.path.join(d, 'PIL', '__init__.py'), 'w') as f:
                f.write("__version__ = '9.0.0'\n")
            r = subprocess.run([sys.executable, os.path.join(TOOLS, 'scad.py')], capture_output=True, text=True,
                               env={**os.environ, 'PYTHONPATH': d}, timeout=120)
        self.assertIn('\nPillow: 9.0.0, too old. The pictures need %s or newer: ' % scad.PILLOW_MIN, r.stdout)

    def test_an_old_pillow_is_updated_the_way_it_came(self):
        # Installing again leaves Homebrew's old one, and the system's package may be the old one.
        self.assertEqual(scad.pillow_update('brew install pillow'), 'brew upgrade pillow')
        self.assertEqual(scad.pillow_update(scad.PILLOW_PIP), scad.PILLOW_PIP)
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, 'EXTERNALLY-MANAGED'), 'w').close()
            apt = scad.pillow_update(scad.pillow_install('/usr', d))
        self.assertIn('--user', apt)
        self.assertIn('pillow>=%s,<13' % scad.PILLOW_MIN, apt)

    def test_pillow_install_fits_the_python(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            # No EXTERNALLY-MANAGED marker: pip may install.
            self.assertEqual(scad.pillow_install('/opt/homebrew/opt/python@3.13', d), scad.PILLOW_PIP)
            open(os.path.join(d, 'EXTERNALLY-MANAGED'), 'w').close()
            # Marked, and Homebrew's: brew. Marked, and someone else's: the system's package.
            self.assertEqual(scad.pillow_install('/opt/homebrew/opt/python@3.13/Frameworks', d), 'brew install pillow')
            self.assertEqual(scad.pillow_install('/usr/local/Cellar/python@3.12/3.12.1', d), 'brew install pillow')
            self.assertIn('apt install python3-pil', scad.pillow_install('/usr', d))
            # A venv made from Homebrew's Python takes pip, though its stdlib is marked.
            self.assertEqual(scad.pillow_install('/opt/homebrew/opt/python@3.13/Frameworks', d, venv=True),
                             scad.PILLOW_PIP)

    def test_pip_installs_pillow_in_a_range(self):
        self.assertEqual(scad.PILLOW_PIP, 'python3 -m pip install "pillow>=10,<13"')

    def test_pillow_too_old_only_below_the_floor(self):
        # A newer Pillow, installed or updated by the person, passes: the cap is only on what pip installs.
        for v, old in (('9.5.0', True), ('10.0.0', False), ('12.2.0', False), ('13.1.0', False),
                       ('20.0.0.dev0', False), ('', False), (None, False)):
            self.assertEqual(scad.pillow_too_old(v), old, v)

    def test_readme_names_the_same_versions(self):
        # The pins in openscad/README.md and the ones scad.py checks against must agree.
        text = (Path(TOOLS).parent / 'README.md').read_text(encoding='utf-8')
        self.assertIn('OpenSCAD-%s.dmg' % scad.TESTED_OPENSCAD, text)
        self.assertIn('tag v%s of' % scad.TESTED_BOSL2, text)
        # The Pillow range too, wherever a person reads it.
        kit = Path(TOOLS).parent.parent
        for f in ('README.md', 'openscad/README.md', 'fusion/tools/trim_picture.py'):
            with self.subTest(f=f):
                self.assertIn(scad.PILLOW_PIP, (kit / f).read_text(encoding='utf-8'))


class Layout(Folder):
    def test_template(self):
        lay = scad_parts.layout(TEMPLATE)
        self.assertEqual(lay['parts'], ['box', 'lid'])
        self.assertEqual(lay['colors'], {'box': ['white', 'red'], 'lid': ['white']})
        self.assertEqual(lay['pieces'], {'box': 1, 'lid': 1})

    def test_pieces(self):
        p = self.write('d.scad', design(TOP, BODY, hidden_extra='pieces = [["box", 2]];\n'))
        self.assertEqual(scad_parts.layout(p)['pieces'], {'box': 2})

    def test_groups(self):
        parts, colors = '"box", "lid", "tire"', '["box", ["white"]], ["lid", ["white"]], ["tire", ["black"]]'
        p = self.write('d.scad', design(TOP, BODY, parts=parts, colors=colors,
                                        hidden_extra='groups = [["mock-ups", ["tire", "lid"]]];\n'))
        self.assertEqual(scad_parts.layout(p)['groups'], {'mock-ups': ['tire', 'lid']})
        self.assertEqual(scad_parts.layout(self.write('e.scad', design(TOP, BODY)))['groups'], {})
        self.assertEqual([f for f in scad_lint.lint(p) if 'groups' in f[2]], [], 'one of the kit\'s switches')
        for groups, words in [('[["g", ["wheel"]]]', '"wheel", which is not in parts'),
                              ('[["g", ["tire"]], ["h", ["tire"]]]', 'part "tire" is in both group "g" and group "h"'),
                              ('[["box", ["tire"]]]', 'group "box" has the name of a part'),
                              ('[["g", ["tire"]], ["g", ["lid"]]]', 'group "g" has the name of a part or of another group'),
                              ('[["g", []]]', 'each groups row is ["group", ["part", ...]]'),
                              ('[["g", "tire"]]', 'each groups row is'),
                              ('5', 'groups is a list of'),
                              ('[["a/b", ["tire"]]]', 'no "/" in the group'),
                              ('[["g", ["tire", "tire"]]]', 'group "g" lists "tire" twice')]:
            p = self.write('d.scad', design(TOP, BODY, parts=parts, colors=colors, hidden_extra='groups = %s;\n' % groups))
            with self.assertRaises(SystemExit) as e:
                scad_parts.layout(p)
            self.assertIn(words, str(e.exception), groups)

    def test_bad_colors_row(self):
        p = self.write('d.scad', design(TOP, BODY, colors='["lid", ["white"]]'))
        with self.assertRaises(SystemExit):
            scad_parts.layout(p)

    def test_multi_line_colors(self):
        text = design(TOP, BODY).replace('colors = [["box", ["white"]]];', 'colors = [\n  ["box", ["white", "red"]]\n];')
        self.assertEqual(scad_parts.layout(self.write('d.scad', text))['colors'], {'box': ['white', 'red']})

    def test_stl_name_clash(self):
        p = self.write('d.scad', design(TOP, BODY + '\nin_part("box_red") paint("white") cube(1);',
                                        parts='"box", "box_red"',
                                        colors='["box", ["white", "red"]], ["box_red", ["white"]]'))
        with self.assertRaises(SystemExit) as e:
            scad_parts.layout(p)
        self.assertIn('box_red.stl', str(e.exception))

    def test_one_color_part_gets_its_slot(self):
        done = [dict(part='box', color='white', stl='stl/box_white.stl'), dict(part='box', color='red', stl='stl/box_red.stl'),
                dict(part='box', color=None, stl='stl/box.stl'), dict(part='lid', color=None, stl='stl/lid.stl')]
        lay = {'colors': {'box': ['white', 'red'], 'lid': ['red']}}
        cmd, slots = scad_parts.command_3mf(done, 'x.3mf', 'ok', lay)
        self.assertEqual(slots, ['white', 'red'])
        self.assertIn('--filament lid=2', cmd)

    def test_no_parts_means_all(self):
        p = self.write('d.scad', 'cube(1);\n')
        self.assertEqual(scad_parts.layout(p)['parts'], ['all'])

    def test_empty_color_helper(self):
        r = scad.Result()
        r.empty, r.code = True, 1
        self.assertTrue(scad_parts.blank({'color': 'red', 'result': r}))
        self.assertFalse(scad_parts.blank({'color': None, 'result': r}))
        r.warnings = ['WARNING: something']
        self.assertFalse(scad_parts.blank({'color': 'red', 'result': r}))


class TrialHelpers(unittest.TestCase):
    def test_values_without_range(self):
        self.assertEqual(scad_trials.trial_values(10), [9, 11])
        self.assertEqual(scad_trials.trial_values(1), [2])
        self.assertEqual(scad_trials.trial_values(0.5), [0.4, 0.625])
        self.assertEqual(scad_trials.trial_values(0), [])

    def test_merge(self):
        self.assertEqual(scad_trials.merge(['box: X', 'lid: X', 'box: Y']), ['box, lid: X', 'box: Y'])
        self.assertEqual(scad_trials.merge(['took too long: 5 s']), ['took too long: 5 s'])

    def test_corners_put_each_parameter_against_the_rest(self):
        params = [dict(name='h', grid=[1, 2, 3]), dict(name='w', grid=[10, 20]), dict(name='c', grid=[0.1, 0.5])]
        got = {what: dict(s) for _n, s, what in scad_trials.corners(params)}
        self.assertEqual(len(got), 6)
        self.assertEqual(got['h high, the rest low'], dict(h=3, w=10, c=0.1))
        self.assertEqual(got['w low, the rest high'], dict(h=3, w=10, c=0.5))

    def test_corners_with_two_parameters_have_no_repeats(self):
        # "a high, the rest low" is the same set as "b low, the rest high": rendered once, not twice.
        got = scad_trials.corners([dict(name='a', grid=[1, 2, 3]), dict(name='b', grid=[10, 20])])
        self.assertEqual(sorted(sorted(dict(s).items()) for _n, s, _w in got), [[('a', 1), ('b', 20)], [('a', 3), ('b', 10)]])

    def test_thin_is_the_openscad_one_after_scad(self):
        # fusion/lib/cad_apprentice has a thin.py too; importing scad must not put it first.
        import importlib, scad  # noqa: F401
        import thin
        self.assertTrue(hasattr(importlib.reload(thin), 'measure'), thin.__file__)

    def test_random_values_off_the_slider_steps(self):
        import random
        rng = random.Random(3)
        p = dict(grid=[12.0, 12.5, 13.0, 13.5, 14.0])
        on = {scad_trials.random_value(p, rng, False) for _ in range(50)}
        self.assertTrue(on <= set(p['grid']))
        off = [scad_trials.random_value(p, rng, True) for _ in range(50)]
        self.assertTrue(all(12.0 <= x <= 14.0 for x in off))
        self.assertTrue(any(x not in p['grid'] for x in off), 'some values land between the steps')
        whole = dict(grid=[1, 2, 3, 4, 5, 6])
        self.assertTrue(all(scad_trials.random_value(whole, rng, True) in whole['grid'] for _ in range(50)))

    def test_modes(self):
        m = scad_trials.parse_mode('check')
        # check ends with a few random sets on a fixed seed: the A/B round 4 bridge passed the three
        # stages and failed 18 of 30 random mixes.
        self.assertEqual((m['only'], m['tests']), (None, list(scad_trials.TESTS) + ['random']))
        self.assertEqual((m['runs'], m['seed'], m['budget']), (scad_trials.CHECK_RUNS, scad_trials.CHECK_SEED, None))
        self.assertGreaterEqual(m['runs'], 10)
        m = scad_trials.parse_mode('check:width,height')
        self.assertEqual((m['only'], m['tests'], m['seed']), (['width', 'height'], list(scad_trials.TESTS) + ['random'],
                                                             scad_trials.CHECK_SEED))
        self.assertEqual(scad_trials.parse_mode('check:extremes')['tests'], ['extremes'])
        self.assertIsNone(scad_trials.parse_mode('check:random')['seed'])  # asked for: a new seed each time
        self.assertEqual(scad_trials.parse_mode('night:extremes')['runs'], scad_trials.NIGHT_RUNS)
        m = scad_trials.parse_mode('check:random=5,seed=7')
        self.assertEqual((m['runs'], m['seed']), (5, 7))
        self.assertIn('random', m['tests'])
        m = scad_trials.parse_mode('night')
        self.assertEqual(m['tests'], list(scad_trials.TESTS) + ['random'])
        self.assertIsNone(m['seed'])
        self.assertEqual((m['runs'], m['budget']), (scad_trials.NIGHT_RUNS, scad_trials.NIGHT_BUDGET_S))
        self.assertGreaterEqual(m['runs'], 200)  # 20 missed faults in 3 of 100 mixes about half the time
        self.assertIsNone(scad_trials.parse_mode('check:random=5')['budget'])
        with self.assertRaises(SystemExit):
            scad_trials.parse_mode('weekly')


class NightSeed(Folder):
    def seed(self, rec):
        with open(os.path.join(self.dir, 'last-test.json'), 'w') as f:
            json.dump(rec, f)
        return scad_run.failed_seed(self.dir)

    def test_failed_random_sets_give_their_seed(self):
        rec = {'passed': False, 'stopped': False,
               'test': {'stages': ['random'], 'failed': ['width = 3: FAILED'], 'seed': 42}}
        self.assertEqual(self.seed(rec), 42)

    def test_passed_stopped_or_no_random_give_none(self):
        test = {'stages': ['random'], 'failed': ['x'], 'seed': 42}
        self.assertIsNone(self.seed({'passed': True, 'stopped': False, 'test': test}))
        self.assertIsNone(self.seed({'passed': False, 'stopped': True, 'test': test}))
        self.assertIsNone(self.seed({'passed': False, 'stopped': False, 'test': dict(test, stages=['ends'])}))
        self.assertIsNone(scad_run.failed_seed(os.path.join(self.dir, 'none')))


class RoundWaits(Folder):
    """Two rounds of one design never run at once: the second waits for out/running to go (#8: the
    viewer rebuilds after a Save while the agent may start a round)."""

    def tearDown(self):
        scad_run.RUNNING[:] = []
        super().tearDown()

    def test_free_folder_is_claimed(self):
        f = scad_run.mark_running(self.dir, wait=1)
        self.assertEqual(read_text(f).strip(), str(os.getpid()))
        scad_run.unmark_running()
        self.assertFalse(os.path.exists(f))

    def test_dead_holder_is_taken_over_at_once(self):
        import subprocess, sys, time
        p = subprocess.Popen([sys.executable, '-c', 'pass'])
        p.wait()
        self.write('running', '%d\n' % p.pid)
        t = time.time()
        f = scad_run.mark_running(self.dir, wait=5)
        self.assertLess(time.time() - t, 1)
        self.assertEqual(read_text(f).strip(), str(os.getpid()))

    def test_live_holder_is_waited_for(self):
        import subprocess, sys, threading, time
        p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])
        try:
            self.write('running', '%d\n' % p.pid)
            threading.Timer(1.5, lambda: os.remove(os.path.join(self.dir, 'running'))).start()
            t = time.time()
            f = scad_run.mark_running(self.dir, wait=20, every=0.1)
            self.assertGreater(time.time() - t, 1.2)
            self.assertEqual(read_text(f).strip(), str(os.getpid()))
        finally:
            p.kill()
            p.wait()

    def test_live_holder_too_long_stops_the_round(self):
        import subprocess, sys
        p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])
        try:
            self.write('running', '%d\n' % p.pid)
            with self.assertRaises(SystemExit) as e:
                scad_run.mark_running(self.dir, wait=0.5, every=0.1)
            self.assertIn('pid %d' % p.pid, str(e.exception))
        finally:
            p.kill()
            p.wait()

    def test_a_left_behind_file_another_waiter_replaced_is_kept(self):
        # Two waiters read the same dead pid; the first removed the file and claimed a new one.
        # The second must not remove that new one.
        import subprocess, sys
        from unittest import mock
        p = subprocess.Popen([sys.executable, '-c', 'pass'])
        p.wait()
        f = os.path.join(self.dir, 'running')
        self.write('running', '%d\n' % p.pid)
        def first_waiter_claims(pid):
            os.remove(f)
            self.write('running', '%d\n' % os.getppid())
            return False
        with mock.patch.object(scad_run, 'alive', first_waiter_claims):
            self.assertIsNone(scad_run.other_round(f))
        self.assertEqual(read_text(f).strip(), str(os.getppid()), "the other round's claim was removed")

    def test_empty_file_left_behind_is_taken_over(self):
        self.write('running', '')
        old = os.path.getmtime(os.path.join(self.dir, 'running')) - 60
        os.utime(os.path.join(self.dir, 'running'), (old, old))
        f = scad_run.mark_running(self.dir, wait=1)
        self.assertEqual(read_text(f).strip(), str(os.getpid()))


class Crash(Folder):
    # OpenSCAD killed by a signal is tried once more; a pass on the retry is noted, not failed.
    def fake(self, codes):
        from unittest import mock
        calls = []

        def run(args, **kw):
            calls.append(args)
            return mock.Mock(returncode=codes[len(calls) - 1], stdout='', stderr='')
        return calls, mock.patch.object(scad, 'call', run), mock.patch.multiple(
            scad, binary=lambda: 'openscad', manifold=lambda: False)

    def test_one_crash_is_retried_and_noted(self):
        calls, a, b = self.fake([-11, 0])
        del scad.CRASHES[:]
        with a, b:
            r = scad.run(self.write('d.scad', 'cube(1);'), os.path.join(self.dir, 'd.echo'), defines=[('w', 3)])
        self.assertEqual((len(calls), r.code), (2, 0))
        self.assertEqual(scad.CRASHES, ['d.scad -D w=3: signal 11'])
        del scad.CRASHES[:]

    def test_two_crashes_fail_and_say_so(self):
        calls, a, b = self.fake([-11, -11])
        with a, b:
            r = scad.run(self.write('d.scad', 'cube(1);'), os.path.join(self.dir, 'd.echo'))
        self.assertEqual(len(calls), 2)
        self.assertIn('crashed (signal 11) twice', r.why())

    def test_an_error_is_not_retried(self):
        calls, a, b = self.fake([1])
        with a, b:
            scad.run(self.write('d.scad', 'cube(1);'), os.path.join(self.dir, 'd.echo'))
        self.assertEqual(len(calls), 1)


class NoCrashPython(Folder):
    # Apple's own python3 is killed (EXC_GUARD, with a crash report) when it takes its crash ports.
    def test_apple_pythons_are_known(self):
        import nocrash
        for p in ('/usr/bin/python3', '/Library/Developer/CommandLineTools/usr/bin/python3',
                  '/Applications/Xcode.app/Contents/Developer/usr/bin/python3'):
            self.assertTrue(nocrash.apple_python(p), p)
        self.assertFalse(nocrash.apple_python('/opt/homebrew/bin/python3'))

    def test_wrapper_never_runs_under_apple_python(self):
        from unittest import mock
        import nocrash
        brew = self.write('bin/python3', '#!/bin/sh\n')
        os.chmod(brew, 0o755)
        del scad._WRAPPER[:]
        try:
            with mock.patch.object(nocrash, 'apple_python', lambda exe=None: exe is None), \
                    mock.patch.dict(os.environ, {'PATH': os.path.dirname(brew)}):
                self.assertEqual(scad.wrapper_python(), brew)
            del scad._WRAPPER[:]
            with mock.patch.object(nocrash, 'apple_python', lambda exe=None: True):
                self.assertIsNone(scad.wrapper_python())
        finally:
            del scad._WRAPPER[:]

    @unittest.skipUnless(os.path.exists('/usr/bin/python3') and os.uname().sysname == 'Darwin', 'Mac only')
    def test_under_apple_python_it_runs_the_program_as_it_is(self):
        import subprocess
        p = subprocess.run(['/usr/bin/python3', '-I', scad.NOCRASH, '/bin/sh', '-c', 'exit 4'],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 4)
        self.assertIn("Apple's own python3", p.stderr)


@needs_pillow
class ViewColors(Folder):
    def test_dark_colors_lift_and_white_greys(self):
        v = scad_parts.view_color
        self.assertEqual(v('black'), '#4c4c4c')
        self.assertEqual(v('#000'), '#4c4c4c')
        self.assertEqual(v('navy'), '#000099', 'the hue stays')
        self.assertEqual(v('#11223380'), '#264c7380', 'the alpha stays')
        for c in ('red', 'dimgray', '#808080', 'not a color'):
            self.assertEqual(v(c), c)
        self.assertEqual(v('White'), scad_parts.VIEW_COLORS['white'])
        self.assertEqual(v('black', lighten=False), 'black')
        self.assertEqual(v('white', lighten=False), scad_parts.VIEW_COLORS['white'], 'white still shows on the page')
        self.assertIsNone(v(None))

    def entries(self, *pc):
        return [dict(part=p, color=c) for p, c in pc]

    def test_lighten_false_in_view_style_keeps_black(self):
        path = self.write('my_case.scad', 'cube(1);')
        view = self.entries(('frame', 'black'), ('lid', 'black'), ('lid', 'red'), ('knob', 'black'), ('all', 'navy'))
        self.write('view-style.json', json.dumps({'frame': {'lighten': False}, 'lid / black': {'lighten': False},
                                                  'my case': {'lighten': False}, 'knob': {'color': '#123456'}}))
        got = [t['view_color'] for t in scad_parts.paint(path, view)]
        self.assertEqual(got, ['black', 'black', 'red', '#4c4c4c', 'navy'])

    def test_a_group_entry_covers_its_colors(self):
        path = self.write('d.scad', 'cube(1);')
        self.write('view-style.json', json.dumps({'lid': {'lighten': False}}))
        got = [t['view_color'] for t in scad_parts.paint(path, self.entries(('lid', 'black'), ('lid', 'navy')))]
        self.assertEqual(got, ['black', 'navy'])

    def test_lighten_false_goes_by_the_path_in_a_group(self):
        path = self.write('d.scad', 'cube(1);')
        groups = {'chassis': ['tire', 'frame'], 'stand-ins': ['motor']}
        view = self.entries(('tire', 'black'), ('tire', 'navy'), ('frame', 'black'), ('motor', 'black'), ('lid', 'black'))
        for style, want in (({'chassis / tire': 0}, ['black', 'navy', '#4c4c4c', '#4c4c4c', '#4c4c4c']),
                            ({'chassis / tire / navy': 0}, ['#4c4c4c', 'navy', '#4c4c4c', '#4c4c4c', '#4c4c4c']),
                            ({'chassis / frame': 0}, ['#4c4c4c', '#000099', 'black', '#4c4c4c', '#4c4c4c']),
                            ({'stand-ins': 0, 'lid': 0}, ['#4c4c4c', '#000099', '#4c4c4c', 'black', 'black']),
                            ({'tire': 0}, ['#4c4c4c', '#000099', '#4c4c4c', '#4c4c4c', '#4c4c4c'])):
            self.write('view-style.json', json.dumps({k: {'lighten': False} for k in style}))
            got = [t['view_color'] for t in scad_parts.paint(path, [dict(t) for t in view], groups=groups)]
            self.assertEqual(got, want, style)

    def test_no_or_broken_style_file_lifts(self):
        path = self.write('d.scad', 'cube(1);')
        self.assertEqual(scad_parts.paint(path, self.entries(('lid', 'black')))[0]['view_color'], '#4c4c4c')
        self.write('view-style.json', '{')
        self.assertEqual(scad_parts.paint(path, self.entries(('lid', 'black')))[0]['view_color'], '#4c4c4c')

    def test_the_scene_and_view_json_use_the_view_color(self):
        stl = os.path.join(self.dir, 'a.stl'); write_stl(stl, cube_triangles())
        view = [dict(part='a', color='black', stl=stl, result=type('R', (), {'ok': True})(), view_color='#4c4c4c')]
        scene = scad_parts.picture_scene(view, os.path.join(self.dir, 'scene.scad'))
        self.assertIn('color("#4c4c4c") import(', read_text(scene))
        lay = {'parts': ['a']}
        scad_run.view_json(self.dir, 't', view, lay, {}, os.path.join(self.dir, 'd.scad'), ())
        self.assertEqual(read_json(os.path.join(self.dir, 'view.json'))['parts'][0]['color'], '#4c4c4c')

    def test_view_json_puts_a_group_where_its_first_part_is(self):
        def t(part, color=None):
            return dict(part=part, color=color, stl=os.path.join(self.dir, 'stl', 'view', '%s_%s.stl' % (part, color)),
                        view_color=color, result=type('R', (), {'ok': True})())
        view = [t('body'), t('tire', 'black'), t('tire', 'grey'), t('seat'), t('arm')]
        lay = {'parts': ['body', 'tire', 'seat', 'arm'], 'groups': {'chassis': ['arm', 'tire']}}
        scad_run.view_json(self.dir, 't', view, lay, {}, os.path.join(self.dir, 'd.scad'), ())
        parts = read_json(os.path.join(self.dir, 'view.json'))['parts']
        self.assertEqual([p['name'] for p in parts], ['body', 'chassis', 'seat'])
        self.assertTrue(parts[1]['group'])
        self.assertEqual([c['name'] for c in parts[1]['children']], ['tire', 'arm'], "the parts' order, not the group's")
        self.assertEqual([c['name'] for c in parts[1]['children'][0]['children']], ['black', 'grey'])
        self.assertNotIn('group', parts[1]['children'][0], "a part's colors are no group")


@needs_pillow
class Pictures(Folder):
    def test_close_up_background_turns_white(self):
        # A close-up where the model covers the top-left corner: the background must still turn white.
        from PIL import Image
        import scad_pictures
        im = Image.new('RGB', (100, 100), scad_pictures.BACKGROUND)
        for x in range(60):
            for y in range(60):
                im.putpixel((x, y), (200, 0, 0))
        p = os.path.join(self.dir, 'p.png')
        im.save(p)
        scad_pictures.finish(p, None, (100, 100))
        out = rgb(p)
        self.assertNotIn(scad_pictures.BACKGROUND, [c for n, c in out.getcolors(10000)])
        self.assertIn((200, 0, 0), [c for n, c in out.getcolors(10000)])

    def test_the_big_drawing_shrinks_to_size_with_smooth_edges(self):
        # Drawn SHARP times bigger: it ends at the size asked for, and the model's edge is smoothed,
        # with no trace of the background's colour left round it.
        from PIL import Image
        import scad_pictures
        k = scad_pictures.SHARP
        im = Image.new('RGB', (100 * k, 100 * k), scad_pictures.BACKGROUND)
        im.paste((200, 0, 0), (20 * k, 20 * k, 80 * k + 2, 80 * k))   # the right edge off the grid
        p = os.path.join(self.dir, 'p.png')
        im.save(p)
        scad_pictures.finish(p, None, (100, 100))
        out = rgb(p)
        self.assertLessEqual(max(out.size), 100)
        colors = [c for n, c in out.getcolors(10000)]
        self.assertTrue(any(c not in ((255, 255, 255), (200, 0, 0)) for c in colors), 'a blended edge')
        # Red on white blends green and blue alike; the cream background would leave less blue.
        self.assertTrue(all(abs(c[1] - c[2]) <= 1 for c in colors), 'no cream from the background')

    def test_the_drawing_is_big_and_a_full_render_with_manifold(self):
        from unittest import mock
        import scad, scad_pictures
        for has in (True, False):
            with mock.patch.object(scad, 'manifold', return_value=has), mock.patch.object(scad, 'run') as run:
                scad_pictures.draw('a.scad', 'a.png', (), (160, 120), ['--projection=ortho'], 30)
            kw = run.call_args.kwargs
            self.assertEqual(kw['render'], has)
            self.assertIn('--imgsize=%d,%d' % (160 * scad_pictures.SHARP, 120 * scad_pictures.SHARP), kw['extra'])
            self.assertIn('--projection=ortho', kw['extra'])

    def test_small_model_gets_zoomed(self):
        # A model in the middle tenth of the frame: the camera can go several times closer.
        from PIL import Image
        import scad_pictures
        im = Image.new('RGB', (200, 100), scad_pictures.BACKGROUND)
        for x in range(95, 105):
            for y in range(45, 55):
                im.putpixel((x, y), (0, 0, 0))
        p = os.path.join(self.dir, 'p.png')
        im.save(p)
        k = scad_pictures.fill(p, (200, 100))
        self.assertTrue(6 < k < 10, k)
        for x in range(10, 190):
            for y in range(10, 90):
                im.putpixel((x, y), (0, 0, 0))
        im.save(p)
        self.assertIsNone(scad_pictures.fill(p, (200, 100)), 'a model that fills the frame stays as it is')


class Mesh(Folder):
    def test_cube(self):
        r = mesh.check(write_stl(os.path.join(self.dir, 'c.stl'), cube_triangles()))
        self.assertEqual(r['problems'], [])
        self.assertAlmostEqual(r['volume'], 1000, places=3)
        self.assertEqual(r['pieces'], 1)

    def test_two_pieces(self):
        p = write_stl(os.path.join(self.dir, 'c.stl'), cube_triangles() + cube_triangles(x0=20))
        self.assertTrue(any(x.startswith('2 separate pieces, expected 1') for x in mesh.check(p)['problems']))
        self.assertEqual(mesh.check(p, pieces=2)['problems'], [])
        self.assertEqual(mesh.check(p, pieces=None)['problems'], [])
        self.assertTrue(mesh.check(p, pieces=None)['ok'])
        self.assertFalse(mesh.check(p)['ok'])

    def test_inside_out(self):
        r = mesh.check(write_stl(os.path.join(self.dir, 'c.stl'), cube_triangles(flip=True)))
        self.assertTrue(any('inward' in p for p in r['problems']), r['problems'])

    def test_open(self):
        r = mesh.check(write_stl(os.path.join(self.dir, 'c.stl'), cube_triangles()[:-1]))
        self.assertTrue(any('open edges' in p and 'First at (' in p for p in r['problems']), r['problems'])

    def test_text_of_an_empty_mesh(self):
        r = mesh.check(write_stl(os.path.join(self.dir, 'c.stl'), []))
        self.assertIn('empty', mesh.text(r))

    def test_empty(self):
        r = mesh.check(write_stl(os.path.join(self.dir, 'c.stl'), []))
        self.assertIn('the mesh is empty', r['problems'])

    def test_pieces_message_names_the_fix(self):
        r = mesh.check(write_stl(os.path.join(self.dir, 'c.stl'), cube_triangles() + cube_triangles(20)), 1)
        self.assertTrue(any('pieces = [["part", 2]]' in x for x in r['problems']), r['problems'])


    def sliver_tetra(self, gap):
        # A tetrahedron whose edge A-B is split at two points gap mm apart, joined by two sliver
        # triangles: watertight as written, but under 32-bit rounding the two points merge.
        A, B, C, D = (0, 0, 0), (10, 0, 0), (0, 10, 0), (0, 0, 10)
        M, M2 = (5, 0, 0), (5 + gap, 0, 0)
        return [(A, C, M), (M, C, B), (A, M2, D), (M2, B, D), (A, D, C), (B, C, D), (A, M, M2), (M, B, M2)]

    def write_ascii(self, tris):
        p = os.path.join(self.dir, 'a.stl')
        with open(p, 'w') as f:
            f.write('solid t\n')
            for t in tris:
                f.write(' facet normal 0 0 0\n  outer loop\n')
                f.write(''.join('   vertex %.12f %.12f %.12f\n' % q for q in t))
                f.write('  endloop\n endfacet\n')
            f.write('endsolid t\n')
        return p

    def test_slivers_that_collapse_in_binary_stl_are_dropped(self):
        # 1e-9 mm apart: two sliver triangles fall flat at 32 bits, and the faces left still close,
        # so the part passes and the binary file leaves the slivers out.
        p = self.write_ascii(self.sliver_tetra(1e-9))
        r = mesh.check(p)
        self.assertEqual((r['open_edges'], r['same_way_edges']), (0, 0))
        self.assertEqual((r['binary_flat'], r['binary_broken']), (2, 0))
        self.assertEqual(r['problems'], [])
        self.assertEqual(mesh.to_binary(p), 1)
        self.assertEqual(len(mesh.stl_check.read(p)), 6)
        r = mesh.check(p)
        self.assertEqual((r['binary_flat'], r['binary_broken'], r['problems']), (0, 0, []))

    def test_faces_a_hair_apart_break_in_binary_stl(self):
        # Two boxes 3e-5 mm apart, 1 m up: apart in ASCII and to the rounding check, but at 32 bits (a step
        # of 6e-5 there) the top of one and the bottom of the other land on the same points.
        r = mesh.check(self.write_ascii(cube_triangles(z0=1000) + cube_triangles(z0=1010 + 3e-5)), pieces=2)
        self.assertEqual((r['open_edges'], r['same_way_edges']), (0, 0))
        self.assertGreater(r['binary_broken'], 0)
        self.assertTrue(any(x.startswith('as binary STL') and 'eps' in x for x in r['problems']), r['problems'])

    def test_points_far_enough_apart_for_binary_stl(self):
        r = mesh.check(self.write_ascii(self.sliver_tetra(0.01)))
        self.assertEqual((r['binary_flat'], r['binary_broken']), (0, 0))
        self.assertEqual(r['problems'], [])


class DocHelpers(Folder):
    def test_units(self):
        self.assertEqual(project_doc.unit({'name': 'tilt', 'caption': 'Tilt of the arm, degrees', 'options': None,
                                           'low': 0, 'value': 10}), '°')
        self.assertEqual(project_doc.unit({'name': 'corner_share', 'caption': '', 'options': None,
                                           'low': 0, 'value': 0.1}), 'share')
        self.assertEqual(project_doc.unit({'name': 'width', 'caption': 'Width', 'options': None,
                                           'low': 10, 'value': 20}), 'mm')

    def test_rectangle_is_not_an_angle(self):
        self.assertEqual(project_doc.unit({'name': 'rectangle_w', 'caption': 'Rectangle width', 'options': None,
                                           'low': 1, 'value': 2}), 'mm')

    def test_hand_block_name_with_spaces(self):
        readme = self.write('README.md', '<!-- hand: part:big lid -->\nThe big lid.\n<!-- /hand -->\n')
        self.assertEqual(project_doc.kept_blocks(readme)[0], {'part:big lid': 'The big lid.'})

    def test_same(self):
        a = (1000.0, [0, 0, 0], [10, 10, 10])
        self.assertTrue(project_doc.same(a, (1000.05, [0, 0, 0], [10, 10, 10.005])))
        self.assertFalse(project_doc.same(a, (1200.0, [0, 0, 0], [10, 10, 12])))
        self.assertFalse(project_doc.same(a, None))

    def test_hand_blocks_are_kept(self):
        readme = self.write('README.md', '# My box\n\n<!-- hand: about -->\nA box for pens.\n<!-- /hand -->\n')
        kept, title = project_doc.kept_blocks(readme)
        self.assertEqual(title, 'My box')
        doc = project_doc.Doc(kept)
        self.assertIn('A box for pens.', doc.hand('about'))
        self.assertIn(project_doc.NOT_YET, doc.hand('why'))
        self.assertEqual(doc.orphans(), {})

    def test_orphans(self):
        readme = self.write('README.md', '<!-- hand: part:old -->\nThe old part.\n<!-- /hand -->\n')
        doc = project_doc.Doc(project_doc.kept_blocks(readme)[0])
        self.assertIn('part:old', doc.orphans())

    def test_check_without_readme(self):
        p = self.template()
        self.assertTrue(any('no README.md' in x for x in project_doc.check(p)))

    def test_check_stale(self):
        p = self.template()
        self.write('README.md', '# Box\n\nScript hash: `000000000000`\n')
        probs = project_doc.check(p)
        self.assertTrue(any('stale' in x for x in probs), probs)
        self.assertTrue(any('no "What it is" section' in x for x in probs), probs)


class BundleHelpers(unittest.TestCase):
    def test_defs_only(self):
        text = 'a = 1;\nmodule m() {\n  cube(a);\n}\nfunction f(x) = x * 2;\ncube(3);\ninclude <BOSL2/std.scad>\n'
        out, names = scad_bundle.defs_only(text)
        self.assertIn('module m()', out)
        self.assertIn('function f(x)', out)
        self.assertIn('include <BOSL2/std.scad>', out)
        self.assertNotIn('cube(3)', out)
        self.assertEqual(names, ['a'])

    def test_defs_only_function_over_lines(self):
        text = 'function pts(n) = [\n  for (i = [0:n]) [i, 0]\n];\nb = 2;\n'
        out, names = scad_bundle.defs_only(text)
        self.assertIn('for (i = [0:n])', out)
        self.assertEqual(names, ['b'])


class ViewerByDefault(unittest.TestCase):
    """Every round shows in the viewer as well as in pictures (rule BASIC-4): no doc makes it optional."""
    KIT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))

    def read(self, *path):
        with open(os.path.join(self.KIT, *path), encoding='utf-8') as f:
            return f.read()

    def test_no_doc_makes_the_viewer_optional(self):
        for path in (('rules', 'basics.md'), ('skills', 'cad-apprentice', 'SKILL.md'),
                     ('skills', 'cad-apprentice-openscad', 'SKILL.md'), ('README.md',)):
            text = ' '.join(self.read(*path).split())
            for phrase in ('the viewer when the person uses it', 'When the person uses the viewer',
                           'when the person wants the viewer', 'after the first `collect`'):
                self.assertNotIn(phrase, text, os.path.join(*path))

    def test_each_skill_iterates_with_both(self):
        for skill in ('cad-apprentice', 'cad-apprentice-openscad'):
            self.assertIn('Iterate with pictures and the viewer, both every round',
                          self.read('skills', skill, 'SKILL.md'), skill)

    def test_fusion_template_writes_viewer_stls(self):
        self.assertRegex(self.read('fusion', 'template', 'build.py'), r'(?m)^MAKE_STL = True$')




class Failures(Folder):
    """What happens when a check can't run or an input is wrong (rule BASIC-7): a plain line, never a
    traceback, never a silent pass."""

    def test_bad_define_value(self):
        self.assertEqual(scad.parse_defines(['w=3', 'c="sharp"', 'l=[1, 2]', 'u=undef']),
                         [('w', 3), ('c', 'sharp'), ('l', [1, 2]), ('u', None)])
        for bad in ('corners=sharp', 'w', 'w=', '=3'):
            with self.assertRaises(SystemExit) as e:
                scad.parse_defines([bad])
            self.assertIn('-D ', str(e.exception))

    def test_bad_range_numbers(self):
        p = self.write('d.scad', design(TOP, BODY, hidden_extra='gap = 2; // range .:1:5  a gap\n'))
        found = self.lint_found(p)
        self.assertIn('ERROR', levels(found, 'must be a number'))

    def test_a_fit_in_the_hidden_tab_warns(self):
        # A/B round 4: every skill-built clip hid its squeeze and gaps, so no one downloading it could set them.
        for line, warns in (('cable_gap = 0.2; // range 0:0.05:0.6  clearance around the cable, mm\n', True),
                            ('ring_gap = 1.2; // range 0.8:0.2:3  space between rings so each flexes, mm\n', False),
                            ('lip = 0.3; // range 0:0.1:1  clearance on each side, mm\n', True),
                            ('grip_squeeze = 0.4; // fixed-ok: tuned on three printers\n', False),
                            ('squeeze = min(1, 2); // worked out from the others\n', False),
                            ('part_gap = 10; // range 5:5:30  space between parts in the all view\n', False),
                            ('// Clearance around the cable, mm\ncable_room = 0.2; // range 0:0.05:0.6\n', True),
                            ('tol = 0.2; // range 0:0.05:0.4\n', True),
                            ('press_height = 3; // range 1:1:6  how far the lever goes down, mm\n', False),
                            ('$slop = 0.15;\n', True),
                            ('fit = 0.15;\n$slop = fit;\n', True)):
            p = self.write('d.scad', design(TOP, BODY, hidden_extra=line))
            found = [l for l in levels(self.lint_found(p), 'fit a person sets')]
            self.assertEqual(len(found), int(warns), line)
            self.assertTrue(all(l == 'WARNING' for l in found), found)

    def test_the_template_shows_its_fit(self):
        params = scad_params.top_level(read_text(TEMPLATE))
        fit = next(a for a in params if a['name'] == 'fit_gap')
        self.assertEqual(fit['tab'], 'Fit')
        self.assertEqual([], levels(self.lint_found(TEMPLATE), 'fit a person sets'))

    def lint_found(self, p):
        from unittest import mock
        # The parameter read needs OpenSCAD for the favorites; the range is read from the text, so give it none.
        with mock.patch.object(scad_params, 'customizer', lambda path: {}):
            return scad_lint.lint(p)

    def test_failed_overlap_run_is_a_problem(self):
        from unittest import mock
        r = scad.Result()
        r.timed_out, r.code, r.seconds = True, -1, 300
        done = [dict(part='box', color=c, stl=os.path.join(self.dir, c + '.stl'), result=scad.Result())
                for c in ('white', 'red')]
        for t in done:
            t['result'].ok = True
        with mock.patch.object(scad, 'run', lambda *a, **k: r):
            probs = scad_parts.overlap_problems(done, self.dir)
        self.assertEqual(len(probs), 1)
        self.assertIn('could not check whether white and red overlap', probs[0])

    def test_empty_overlap_is_no_overlap(self):
        from unittest import mock
        r = scad.Result()
        r.empty, r.code = True, 1
        done = [dict(part='box', color=c, stl=os.path.join(self.dir, c + '.stl'), result=scad.Result())
                for c in ('white', 'red')]
        for t in done:
            t['result'].ok = True
        with mock.patch.object(scad, 'run', lambda *a, **k: r):
            self.assertEqual(scad_parts.overlap_problems(done, self.dir), [])

    def test_3mf_command_survives_spaces(self):
        import shlex
        done = [dict(part='box', color=None, stl='/a folder/stl/box.stl')]
        cmd, _ = scad_parts.command_3mf(done, '/a folder/stl/box.3mf', 'looks good', {'colors': {'box': ['white']}})
        args = shlex.split(cmd)
        self.assertEqual(args[1], scad_parts.BUILD_3MF)
        self.assertTrue(os.path.isabs(args[1]) and os.path.exists(args[1]))
        self.assertIn('/a folder/stl/box.stl', args)
        self.assertEqual(args[args.index('--approved') + 1], 'looks good')

    def test_summary_file_removed_on_error(self):
        from unittest import mock
        import glob, tempfile
        before = set(glob.glob(os.path.join(tempfile.gettempdir(), 'scad-summary-*')))

        def boom(*a, **k):
            raise KeyboardInterrupt
        with mock.patch.object(scad, '_run', boom), self.assertRaises(KeyboardInterrupt):
            scad.run(os.path.join(self.dir, 'x.scad'), os.path.join(self.dir, 'x.stl'))
        self.assertEqual(set(glob.glob(os.path.join(tempfile.gettempdir(), 'scad-summary-*'))) - before, set())

    def test_trials_make_no_folder_until_they_run(self):
        from unittest import mock
        import glob, tempfile
        before = set(glob.glob(os.path.join(tempfile.gettempdir(), 'scad-trials-*')))
        with mock.patch.object(scad_parts, 'layout', lambda p: {'parts': ['all'], 'colors': {'all': []},
                                                                  'pieces': {'all': 1}}):
            t = scad_trials.Test(os.path.join(self.dir, 'x.scad'), lambda *a: None)
        self.assertIsNone(t.work)
        self.assertEqual(set(glob.glob(os.path.join(tempfile.gettempdir(), 'scad-trials-*'))) - before, set())

    def test_log_always_ends(self):
        log = scad.Log(os.path.join(self.dir, 'run.log'), quiet=True)
        scad_run.OPEN_LOG[:] = [log]
        try:
            scad_run.end_log(ValueError('bad thing'))
        finally:
            scad_run.OPEN_LOG[:] = []
        lines = read_text(log.path).splitlines()
        self.assertEqual(lines[-1], 'CHECK FAILED')
        self.assertIn('ValueError: bad thing', lines[-2])

    def test_interrupted_log_ends_with_stopped(self):
        # The last line is exactly DONE, STOPPED or CHECK FAILED, Ctrl-C included.
        log = scad.Log(os.path.join(self.dir, 'run.log'), quiet=True)
        scad_run.OPEN_LOG[:] = [log]
        try:
            scad_run.end_log(KeyboardInterrupt())
        finally:
            scad_run.OPEN_LOG[:] = []
        self.assertEqual(read_text(log.path).splitlines()[-1], 'STOPPED')

    def test_killed_log_ends_with_stopped(self):
        # SIGTERM or SIGHUP (a tool's time limit, a closed terminal) stops the round as Ctrl-C does.
        log = scad.Log(os.path.join(self.dir, 'run.log'), quiet=True)
        scad_run.OPEN_LOG[:] = [log]
        try:
            scad_run.end_log(scad_run.Killed('SIGTERM'))
        finally:
            scad_run.OPEN_LOG[:] = []
        self.assertEqual(read_text(log.path).splitlines()[-2:], ['stopped by SIGTERM', 'STOPPED'])

    def test_unknown_view(self):
        from scad_pictures import shoot_all
        with self.assertRaises(SystemExit) as e:
            shoot_all(os.path.join(self.dir, 'x.scad'), self.dir, ['iso', 'frnt'])
        self.assertIn('frnt', str(e.exception))
        self.assertIn('front', str(e.exception))

    def test_wrong_openscad_path(self):
        from unittest import mock
        with mock.patch.dict(os.environ, {'OPENSCAD': os.path.join(self.dir, 'no-such-openscad')}):
            with self.assertRaises(SystemExit) as e:
                scad.binary()
        self.assertIn('no such file', str(e.exception))

    def test_openscad_as_a_command_name(self):
        # OPENSCAD may name a command on PATH (openscad-nightly), not only a file.
        from unittest import mock
        tool = self.write('my-openscad', '#!/bin/sh\n')
        os.chmod(tool, 0o755)
        env = {'OPENSCAD': 'my-openscad', 'PATH': self.dir + os.pathsep + os.environ.get('PATH', '')}
        with mock.patch.dict(os.environ, env):
            self.assertEqual(os.path.realpath(scad.binary()), os.path.realpath(tool))

    def test_one_timeout_for_every_render(self):
        # Every render gets the shared timeout when none is given (the README promises it).
        import inspect, scad_pictures
        self.assertIsNone(inspect.signature(scad_pictures.shoot).parameters['timeout'].default)
        from unittest import mock
        seen = []
        with mock.patch.object(scad, '_run', lambda r, s, o, d, e, t, *rest: seen.append(t) or r):
            scad.run(os.path.join(self.dir, 'x.scad'), os.path.join(self.dir, 'x.stl'))
        self.assertEqual(seen, [scad.TIMEOUT])


class AuditFixes(Folder):
    """The bugs the clean audit of the OpenSCAD branch found, one test each."""

    def test_undef_inside_a_string_stays_text(self):
        self.assertEqual(scad.parse_value('"undef"'), 'undef')
        self.assertEqual(scad.parse_value('["a undef b", 1, undef]'), ['a undef b', 1, None])

    def test_repeated_echoes_in_the_echo_file_all_count(self):
        if not scad.binary():
            self.skipTest('no OpenSCAD')
        p = self.write('e.scad', 'echo("same"); echo("same"); echo("same");\n')
        r = scad.run(p, os.path.join(self.dir, 'e.echo'))
        self.assertEqual([e for e in r.echoes if e == ['same']], [['same']] * 3)

    def lint(self, text):
        return scad_lint.lint(self.write('d.scad', text))

    def test_paint_in_a_comment_is_not_a_color(self):
        found = self.lint(design(TOP, BODY + '\n// paint("black") cube(1);'))
        self.assertFalse([m for l, n, m in found if 'black' in m], found)

    def test_slashes_in_a_string_do_not_hide_an_unknown_part(self):
        found = self.lint(design(TOP, BODY + '\nlabel = "a//b"; in_part("nope") cube(1, center=true);'))
        self.assertTrue([m for l, n, m in found if l == 'ERROR' and 'nope' in m], found)

    def test_in_part_only_in_a_comment_does_not_show_the_part(self):
        body = BODY + '\n/* in_part("lid") cube(1); */'
        found = self.lint(design(TOP, body, parts='"box", "lid"', colors='["box", ["white"]], ["lid", ["white"]]'))
        self.assertTrue([m for l, n, m in found if l == 'ERROR' and 'lid' in m], found)

    def test_no_comments_keeps_strings_and_lines(self):
        t = 'a = "x//y"; // gone\n/* gone\n gone */ b = "q\\\\\\"//";'
        out = scad_lint.no_comments(t)
        self.assertEqual(out.count('\n'), 2)
        self.assertIn('"x//y"', out)
        self.assertNotIn('gone', out)
        self.assertIn('b = "q\\\\\\"//";', out)

    def test_bundle_refuses_values_a_used_file_includes(self):
        self.write('cfg.scad', 'size = 99;\n')
        self.write('lib.scad', 'include <cfg.scad>\nmodule m() cube(1);\n')
        p = self.write('main.scad', 'use <lib.scad>\nsize = 3;\ncube(size);\n')
        with self.assertRaises(SystemExit) as e:
            scad_bundle.flatten(p)
        self.assertIn('included by a used file', str(e.exception))
        self.assertIn('size', str(e.exception))

    def test_bad_random_and_seed_numbers_get_a_plain_line(self):
        for mode in ('check:random=ten', 'check:seed=x', 'check:random=', 'check:random=0', 'check:seed=-1'):
            with self.assertRaises(SystemExit, msg=mode) as e:
                scad_trials.parse_mode(mode)
            self.assertIn('whole number', str(e.exception), mode)

    def test_slivers_are_logged_and_counted_but_never_fail(self):
        from unittest import mock
        p = self.write('d.scad', design('/* [Size] */\n// Width\nwidth = 20; // [10:5:30]\n', BODY))
        lines = []
        t = scad_trials.Test(p, lines.append, jobs=1)
        ok = scad.Result()
        ok.ok = True
        m = {'problems': [], 'binary_flat': 24}
        params = scad_params.read(p)  # before scad.run is faked: it reads the Customizer section with OpenSCAD
        with mock.patch.object(scad_params, 'read', lambda path: params), \
                mock.patch.object(scad, 'run', lambda *a, **k: ok), mock.patch.object(mesh, 'check', lambda *a, **k: m):
            t.run(tests=['steps'])
        self.assertEqual(t.failed, [])
        self.assertTrue(any(l.strip().startswith('slivers: ') and '24 triangles' in l for l in lines), lines)
        self.assertTrue(any(l.startswith('SLIVERS in 2 of 2 trials, most 24 triangles') for l in lines), lines)

    def test_random_runs_with_only_dropdowns(self):
        from unittest import mock
        top = '/* [Look] */\n// Style\nstyle = "a"; // [a, b, c]\n// Rounded\nround_it = true;\n'
        p = self.write('d.scad', design(top, BODY.replace('width', '20')))
        lines, sets = [], []
        t = scad_trials.Test(p, lines.append, jobs=1)
        with mock.patch.object(t, 'one', lambda s, label=None: sets.append(dict(s))):
            t.run(tests=['random'], runs=4, seed=3)
        self.assertEqual(len(sets), 4, '\n'.join(lines))
        self.assertTrue(all(set(s) == {'style', 'round_it'} for s in sets), sets)

    def test_random_sets_past_the_time_limit_are_skipped_and_counted(self):
        top = '/* [Look] */\n// Style\nstyle = "a"; // [a, b, c]\n'
        p = self.write('d.scad', design(top, BODY.replace('width', '20')))
        lines = []
        t = scad_trials.Test(p, lines.append, jobs=1)
        t.run(tests=['random'], runs=5, seed=3, budget=-1)  # the limit has passed before the first set
        self.assertEqual((t.count, t.skipped, t.failed), (0, 5, []))
        self.assertTrue(any('0 of 5 sets; 5 not run' in l and 'check:random=5,seed=3' in l for l in lines), lines)

    def test_versions_count_past_999_and_skip_other_files(self):
        out = os.path.join(self.dir, 'out')
        d = os.path.join(out, '.versions')
        os.makedirs(d)
        for n in (998, 999, 1000):
            Path(os.path.join(d, '%03d.scad' % n)).write_text('v%d' % n)
        Path(os.path.join(d, 'notes.scad')).write_text('mine')
        Path(os.path.join(d, 'old-1.scad')).write_text('mine')
        p = self.write('d.scad', 'v1001')
        scad_run.keep(out, p)
        self.assertEqual(read_text(os.path.join(d, '1001.scad')), 'v1001')
        scad_run.keep(out, p)
        self.assertFalse(os.path.exists(os.path.join(d, '1002.scad')))

    def test_old_copies_stay_out_of_git_and_publish_notes_them(self):
        # A/B round 4: a design renamed to drop a trademark still had it in four old copies.
        out = os.path.join(self.dir, 'out')
        p = self.write('d.scad', design(TOP, BODY))
        scad_run.keep(out, p)
        ignore = read_text(os.path.join(out, '.versions', '.gitignore'))
        self.assertIn('*', ignore.splitlines())
        Path(os.path.join(out, '.versions', '.gitignore')).write_text('mine\n')
        scad_run.keep(out, p)  # a .gitignore already there is left alone
        self.assertEqual(read_text(os.path.join(out, '.versions', '.gitignore')), 'mine\n')
        from unittest import mock
        with mock.patch.object(scad_params, 'customizer', lambda path: {}):
            self.assertEqual(['NOTE'], levels(scad_lint.lint(p, publish=True), 'out/.versions holds 1 old copy'))
            self.assertEqual([], levels(scad_lint.lint(p), 'out/.versions'))

    def test_colors_row_must_be_names(self):
        p = self.write('d.scad', design(TOP, BODY, colors='["box", ["white", 3]]'))
        with self.assertRaises(SystemExit) as e:
            scad_parts.layout(p)
        self.assertIn('colors row', str(e.exception))

    def test_pictures_size_without_an_x(self):
        import subprocess, sys
        r = subprocess.run([sys.executable, os.path.join(TOOLS, 'scad_pictures.py'), self.write('d.scad', 'cube(1);'),
                            self.dir, '--size', '1600'], capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('width x height', r.stderr)
        self.assertNotIn('Traceback', r.stderr)

    def test_naming_a_fixed_ok_parameter_says_so(self):
        top = TOP + '// Wall\nwall = 2; // fixed-ok: the nozzle sets it\n'
        p = self.write('d.scad', design(top, BODY))
        lines = []
        t = scad_trials.Test(p, lines.append, jobs=1)
        t.run(tests=['steps'], only=['wall'])
        text = '\n'.join(lines)
        self.assertIn('wall: marked fixed-ok', text)
        self.assertNotIn('no such plain-value parameter', text)

    def test_fixed_ok_with_a_range_is_still_tried(self):
        # fixed-ok silences a lint warning; a range on the same value keeps it in the test.
        p = self.write('d.scad', design(TOP, BODY, hidden_extra='fit = 0.2; // fixed-ok: not a fit. range 0.1:0.05:0.3\n'))
        tried = []
        t = scad_trials.Test(p, lambda *a: None, jobs=1)
        t.one = lambda changes, label=None: tried.extend(changes) or True
        t.run(tests=['steps'], only=['fit'])
        self.assertEqual(sorted(v for n, v in tried if n == 'fit'), [0.15, 0.25])



def box(dx, dy, dz):
    # The 12 triangles of a box from the origin, faces pointing out.
    return [tuple((p[0] * dx / 10, p[1] * dy / 10, p[2] * dz / 10) for p in t) for t in cube_triangles()]


class ThinSpots(Folder):
    """thin.py: thin spots measured on the mesh, so a missing WALL echo can't hide them."""

    def test_a_thick_box_has_none(self):
        r = thin.measure(write_stl(os.path.join(self.dir, 'a.stl'), box(5, 5, 5)))
        self.assertEqual((r['walls'], r['details'], r['near_walls'], r['near_details']), ([], [], [], []))
        self.assertEqual(project_doc.thinnest(r), 'none under 0.40 mm')
        # A record from before the near band says only what it measured.
        self.assertEqual(project_doc.thinnest({'walls': [], 'details': []}), 'none under 0.32 mm')

    def test_a_plate_under_the_nozzle_but_over_the_limit_is_near(self):
        r = thin.measure(write_stl(os.path.join(self.dir, 'n.stl'), box(5, 5, 0.36)))
        self.assertEqual((r['walls'], r['details']), ([], []))
        self.assertAlmostEqual(r['near_walls'][0][0], 0.36, places=3)
        self.assertEqual(thin.text(r), '')
        self.assertIn('0.36 mm at (', thin.text(r, near=True))
        self.assertEqual(project_doc.thinnest(r), 'none under 0.32 mm; near the nozzle: wall 0.36 mm, detail 0.36 mm')

    def test_a_sampled_mesh_says_so(self):
        # A part with more faces than RAYS gets only a sample; the round logs it, so a miss isn't silent.
        path = write_stl(os.path.join(self.dir, 's.stl'), box(5, 5, 5))
        r = thin.measure(path, rays=5)
        self.assertEqual((r['tried'], r['faces']), (5, 12))
        self.assertIn('tried 5 of 12 faces', thin.sampled(r))
        self.assertEqual('', thin.sampled(thin.measure(path)))

    def test_a_wall_at_the_nozzle_width_is_not_near(self):
        self.assertEqual([], thin.measure(write_stl(os.path.join(self.dir, 'n.stl'), box(5, 5, 0.4)))['near_walls'])
        r = thin.measure(write_stl(os.path.join(self.dir, 'm.stl'), box(5, 5, 0.36)))
        self.assertAlmostEqual(r['near_walls'][0][0], 0.36, places=3)

    def test_a_thin_plate_is_a_wall_and_its_edges_are_details(self):
        r = thin.measure(write_stl(os.path.join(self.dir, 'b.stl'), box(5, 5, 0.3)))
        self.assertAlmostEqual(r['walls'][0][0], 0.3, places=3)
        self.assertAlmostEqual(r['details'][0][0], 0.3, places=3)
        self.assertEqual(project_doc.thinnest(r), 'wall 0.30 mm, detail 0.30 mm')
        self.assertIn('0.30 mm at (', thin.text(r))

    def test_not_measured_says_so(self):
        self.assertEqual(project_doc.thinnest(None), 'not measured')

    def scad_stl(self, text):
        if not scad.binary():
            self.skipTest('no OpenSCAD')
        p = self.write('t.scad', text)
        out = os.path.join(self.dir, 't.stl')
        self.assertTrue(scad.run(p, out).ok)
        return thin.measure(out)

    def test_a_band_standing_proud_of_a_cable_is_a_detail(self):
        r = self.scad_stl('$fs = 0.4; $fa = 6; cylinder(d = 10, h = 5); cylinder(d = 10.26, h = 1);\n')
        self.assertEqual(r['walls'], [])
        self.assertAlmostEqual(r['details'][0][0], 0.13, places=2)

    def test_a_narrow_slot_is_a_gap_not_a_detail(self):
        r = self.scad_stl('difference() { cube([10, 5, 5]); translate([4.85, -1, 2]) cube([0.3, 7, 4]); }\n')
        self.assertEqual((r['walls'], r['details']), ([], []))

    def test_a_round_rod_at_the_nozzle_width_passes_and_a_thinner_one_does_not(self):
        ok = self.scad_stl('$fs = 0.4; $fa = 6; cylinder(d = 0.4, h = 5);\n')
        self.assertEqual((ok['walls'], ok['details']), ([], []))
        self.assertTrue(ok['near_walls'])  # reported, never failed
        bad = self.scad_stl('$fs = 0.4; $fa = 6; cylinder(d = 0.3, h = 5);\n')
        self.assertTrue(bad['walls'])


if __name__ == '__main__':
    unittest.main()


class Shown(Folder):
    """The snapshot pair is used only when shown.scad's SHA-1 is the one shown.json names (D1)."""

    def test_a_snapshot_whose_sha1_does_not_match_is_not_used(self):
        import hashlib
        out = os.path.join(self.dir, 'out')
        os.makedirs(out)
        self.assertIsNone(scad.shown(out))
        text = 'cube(1);\n'
        self.write('out/shown.scad', text)
        info = {'design': 'd.scad', 'at': '2026-12-17T14:32:05', 'mode': 'round',
                'sha1': hashlib.sha1(text.encode('utf8')).hexdigest()}
        self.write('out/shown.json', json.dumps(info))
        self.assertEqual(scad.shown(out), (text, info))
        # A run stopped between the two writes: a new text under the old json.
        self.write('out/shown.scad', 'cube(2);\n')
        self.assertIsNone(scad.shown(out))
        self.write('out/shown.json', '{"sha1": ')
        self.assertIsNone(scad.shown(out))

    def test_behind_goes_into_the_snapshot_until_the_next_one(self):
        out = os.path.join(self.dir, 'out')
        os.makedirs(out)
        p = self.write('d.scad', 'cube(1);\n')
        with mock.patch.dict(scad_run.SHOWN, clear=True):
            scad_run.behind('no snapshot yet: nothing to mark')
            self.assertFalse(os.path.exists(os.path.join(out, 'shown.json')))
            scad_run.take_snapshot(out, self.dir, p, 'round', 'cube(1);\n')
            scad_run.snapshot()
            scad_run.take_snapshot(out, self.dir, p, 'live:box', 'cube(2);\n')
            scad_run.behind('x' * 300)
            text, info = scad.shown(out)
            self.assertEqual(text, 'cube(1);\n')
            self.assertEqual(info['behind']['mode'], 'live:box')
            self.assertEqual(len(info['behind']['why']), 200)
            scad_run.snapshot()
            text, info = scad.shown(out)
            self.assertEqual(text, 'cube(2);\n')
            self.assertNotIn('behind', info)
            self.assertEqual(sorted(os.listdir(out)), ['shown.json', 'shown.scad'], 'no temporary file left')

    def test_behind_marks_only_this_designs_snapshot_with_the_time_it_failed(self):
        out = os.path.join(self.dir, 'out')
        os.makedirs(out)
        a = self.write('a.scad', 'cube(1);\n')
        b = self.write('b.scad', 'cube(2);\n')
        with mock.patch.dict(scad_run.SHOWN, clear=True):
            scad_run.take_snapshot(out, self.dir, a, 'round', 'cube(1);\n')
            scad_run.snapshot()
            json_a = read_text(os.path.join(out, 'shown.json'))
            # Another design in the folder fails: a's snapshot says nothing of it.
            scad_run.take_snapshot(out, self.dir, b, 'round', 'cube(2);\n')
            scad_run.behind('b breaks')
            self.assertEqual(read_text(os.path.join(out, 'shown.json')), json_a)
            # stl writes no behind (D7).
            scad_run.take_snapshot(out, self.dir, a, 'stl', 'cube(3);\n')
            scad_run.behind('a breaks in stl')
            self.assertEqual(read_text(os.path.join(out, 'shown.json')), json_a)
            # a fails later than it started: behind gives the time it failed, and no folder path.
            scad_run.take_snapshot(out, self.dir, a, 'round', 'cube(3);\n')
            started = scad_run.SHOWN['at']
            with mock.patch.object(scad_run.time, 'strftime', return_value='2026-12-17T23:59:59'):
                scad_run.behind('%s: no such file %s' % (a, os.path.join(os.path.realpath(self.dir), 'lib', 'x.scad')))
            behind = scad.shown(out)[1]['behind']
            self.assertNotEqual(started, '2026-12-17T23:59:59')
            self.assertEqual(behind['at'], '2026-12-17T23:59:59')
            self.assertEqual(behind['why'], 'a.scad: no such file %s' % os.path.join('lib', 'x.scad'))

    def test_a_run_that_crashes_marks_behind(self):
        out = os.path.join(self.dir, 'out')
        os.makedirs(out)
        p = self.write('d.scad', 'cube(1);\n')
        with mock.patch.dict(scad_run.SHOWN, clear=True), mock.patch.object(scad_run, 'OPEN_LOG', []):
            scad_run.take_snapshot(out, self.dir, p, 'round', 'cube(1);\n')
            scad_run.snapshot()
            scad_run.take_snapshot(out, self.dir, p, 'round', 'cube(2);\n')
            scad_run.OPEN_LOG.append(scad.Log(os.path.join(out, 'run.log'), quiet=True))
            scad_run.end_log(KeyError('x'))
            self.assertEqual(scad.shown(out)[1]['behind']['why'], "the run crashed: KeyError: 'x'")
            self.assertEqual(read_text(os.path.join(out, 'run.log')).splitlines()[-2:],
                             ["CHECK FAILED: KeyError: 'x'", 'CHECK FAILED'])


class FromElsewhere(Folder):
    """A project made elsewhere (a cloned repo, a downloaded zip) can ship a link or a FIFO where a tool
    writes, deletes or reads. Every tool stops with a plain line before it writes anything, and nothing
    outside the project changes. A FIFO is a file another program writes into as it's read."""
    KIT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))

    def setUp(self):
        super().setUp()
        self.project = os.path.join(self.dir, 'project')
        self.away = os.path.join(self.dir, 'away')
        os.makedirs(self.project)
        os.makedirs(self.away)
        self.scad = os.path.join(self.project, 'design.scad')
        with open(self.scad, 'w', encoding='utf8') as f:
            f.write(design(TOP, BODY))
        for name, text in (('precious.stl', 'mine'), ('rc.txt', 'mine'), ('README.md', 'mine')):
            with open(os.path.join(self.away, name), 'w') as f:
                f.write(text)
        os.makedirs(os.path.join(self.away, '.versions'))

    def away_files(self):
        found = {}
        for d, _, files in os.walk(self.away):
            for f in files:
                found[os.path.relpath(os.path.join(d, f), self.away)] = read_text(os.path.join(d, f))
        return found

    def run_tool(self, *args):
        import subprocess, sys
        r = subprocess.run([sys.executable] + list(args), capture_output=True, text=True, timeout=60,
                           env=dict(os.environ, OPENSCAD=sys.executable))
        return r.returncode, r.stdout + r.stderr

    def link(self, rel, target):
        p = os.path.join(self.project, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        os.symlink(target, p)

    def check_stops(self, args, want):
        before = self.away_files()
        code, said = self.run_tool(*args)
        self.assertNotEqual(code, 0, said)
        self.assertRegex(said, want)
        self.assertNotIn('Traceback', said)
        self.assertEqual(self.away_files(), before)
        return said

    def test_the_round_never_writes_or_deletes_through_a_link(self):
        run = os.path.join(TOOLS, 'scad_run.py')
        cases = (('stl', self.away, "stl is a link, a FIFO"),
                 ('pictures', self.away, "pictures is a link, a FIFO"),
                 ('view.json', os.path.join(self.away, 'rc.txt'), "view.json is a link, a FIFO"),
                 ('decals.json', os.path.join(self.away, 'rc.txt'), "decals.json is a link, a FIFO"),
                 ('out/run.log', os.path.join(self.away, 'log.txt'), "run.log is a link, a FIFO"),
                 ('out/.versions', os.path.join(self.away, '.versions'), "\\.versions is a link, a FIFO"),
                 ('stl/view', self.away, "view is a link, a FIFO"),
                 ('out/.last-built.scad', os.path.join(self.away, 'rc.txt'), "last-built.scad is a link, a FIFO"))
        for rel, target, want in cases:
            with self.subTest(rel):
                self.link(rel, target)
                for mode in ('round', 'stl', 'changed', 'check'):
                    self.check_stops([run, self.scad, mode], want)
                os.unlink(os.path.join(self.project, rel))
        self.assertEqual(sorted(os.listdir(self.away)), ['.versions', 'README.md', 'precious.stl', 'rc.txt'])

    @unittest.skipUnless(hasattr(os, 'mkfifo'), 'no FIFOs here')
    def test_a_fifo_never_holds_a_tool(self):
        os.mkfifo(os.path.join(self.project, 'view-style.json'))
        for args in ([os.path.join(TOOLS, 'scad_run.py'), self.scad],
                     [os.path.join(TOOLS, 'project_doc.py'), self.scad],
                     [os.path.join(TOOLS, 'scad_parts.py'), self.scad, os.path.join(self.project, 'stl')]):
            with self.subTest(os.path.basename(args[0])):
                self.check_stops(args, "view-style.json is a link, a FIFO")

    def test_the_other_tools_never_write_through_a_link(self):
        cases = (([os.path.join(TOOLS, 'project_doc.py'), self.scad], 'README.md', os.path.join(self.away, 'README.md'),
                  "README.md is a link, a FIFO"),
                 ([os.path.join(TOOLS, 'project_doc.py'), self.scad, '--check'], 'pictures/range', self.away,
                  "range is a link, a FIFO"),
                 ([os.path.join(TOOLS, 'project_doc.py'), self.scad], 'stl/doc', self.away, "doc is a link, a FIFO"),
                 ([os.path.join(TOOLS, 'scad_trials.py'), self.scad], 'out/trials.log',
                  os.path.join(self.away, 'rc.txt'), "trials.log is a link, a FIFO"),
                 ([os.path.join(TOOLS, 'scad_parts.py'), self.scad, os.path.join(self.project, 'stl')],
                  'stl/box.stl', os.path.join(self.away, 'precious.stl'), "box.stl is a link, a FIFO"),
                 ([os.path.join(TOOLS, 'scad_pictures.py'), self.scad, os.path.join(self.project, 'pictures')],
                  'pictures/design_iso.png', os.path.join(self.away, 'rc.txt'), "design_iso.png is a link, a FIFO"))
        for args, rel, target, want in cases:
            with self.subTest(rel):
                self.link(rel, target)
                self.check_stops(args, want)
                os.unlink(os.path.join(self.project, rel))

    def test_plain_folders_take_what_a_round_makes(self):
        # Folders that don't exist yet, plain files and folders inside them all pass.
        os.makedirs(os.path.join(self.project, 'stl', 'view'))
        with open(os.path.join(self.project, 'stl', 'box.stl'), 'w') as f:
            f.write('solid')
        scad.plain_folders(os.path.join(self.project, 'stl'), os.path.join(self.project, 'none'),
                           files=[os.path.join(self.project, 'design.scad'), os.path.join(self.project, 'nothing.json')])

    def fusion_outputs(self):
        import sys
        sys.path.insert(0, os.path.join(self.KIT, 'fusion', 'tools'))
        import fusion_outputs
        return fusion_outputs

    def test_fusion_collect_never_writes_through_a_link(self):
        import argparse, contextlib, io
        fo = self.fusion_outputs()
        made = os.path.join(self.dir, 'made')
        os.makedirs(made)
        with open(os.path.join(made, 'box.stl'), 'w') as f:
            f.write('new')
        a = argparse.Namespace(name='box', project=self.project, prune=True)
        for rel, target, want in (('stl', self.away, "stl is a link, a FIFO"),
                                  ('stl/box.stl', os.path.join(self.away, 'precious.stl'), "box.stl is a link, a FIFO"),
                                  ('pictures/sketches', self.away, "sketches is a link, a FIFO")):
            with self.subTest(rel):
                self.link(rel, target)
                before = self.away_files()
                with mock.patch.object(fo, 'script_dir', return_value=made), \
                        contextlib.redirect_stdout(io.StringIO()):
                    with self.assertRaisesRegex(SystemExit, want):
                        fo.collect(a)
                self.assertEqual(self.away_files(), before)
                os.unlink(os.path.join(self.project, rel))

    def test_fusion_collect_lists_the_viewer_notes(self):
        # collect reaches the kit's viewer: before 1.0.0 it looked in fusion/viewer and never listed a note.
        import argparse, contextlib, io
        fo = self.fusion_outputs()
        made = os.path.join(self.dir, 'made')
        os.makedirs(made)
        said = io.StringIO()
        with mock.patch.object(fo, 'script_dir', return_value=made), contextlib.redirect_stdout(said):
            fo.collect(argparse.Namespace(name='box', project=self.project, prune=False))
        self.assertNotIn('viewer notes not checked', said.getvalue())
        import serve
        with mock.patch.object(serve, 'round_report', return_value=['NOTE LINE']), \
                mock.patch.object(fo, 'script_dir', return_value=made), contextlib.redirect_stdout(said):
            fo.collect(argparse.Namespace(name='box', project=self.project, prune=False))
        self.assertIn('NOTE LINE', said.getvalue())

    @unittest.skipUnless(hasattr(os, 'mkfifo'), 'no FIFOs here')
    def test_fusion_preview_never_reads_a_link_or_a_fifo(self):
        import sys, threading
        sys.path.insert(0, os.path.join(self.KIT, 'fusion', 'tools'))
        import fusion_preview
        os.makedirs(os.path.join(self.project, 'stl'))
        os.symlink(os.path.join(self.away, 'rc.txt'), os.path.join(self.project, 'stl', 'params.json'))
        self.assertEqual(fusion_preview.project_text(os.path.join(self.project, 'stl', 'params.json')), '')
        # A linked entry file or build script gives the panel a message, never a crash.
        target = os.path.join(self.project, 'scripts', 'fusion', 'Box')
        os.makedirs(target)
        with open(os.path.join(self.away, 'Box.py'), 'w') as f:
            f.write(fusion_preview.MARK)
        os.symlink(os.path.join(self.away, 'Box.py'), os.path.join(target, 'Box.py'))
        self.assertEqual(fusion_preview.entry_problem(target)[0], 'Update the entry file')
        os.mkdir(os.path.join(target, 'build.py'))      # a folder by a script's name
        self.assertEqual(fusion_preview.project_text(os.path.join(target, 'build.py')), '')
        fifo = os.path.join(self.project, 'fifo.py')
        os.mkfifo(fifo)
        got = []
        t = threading.Thread(target=lambda: got.append(fusion_preview.project_text(fifo)), daemon=True)
        t.start()
        t.join(5)
        self.assertEqual(got, [''])


class SecondAudit(Folder):
    """The OpenSCAD findings of the research-viewer branch's audit, one test each."""

    def test_a_design_that_is_not_utf8_is_refused_with_words(self):
        p = os.path.join(self.dir, 'l1.scad')
        Path(p).write_bytes(b'// caf\xe9\ncube(1);\n')
        with self.assertRaises(SystemExit) as e:
            scad.read_design(p)
        self.assertIn("isn't UTF-8 text", str(e.exception))
        for read in (scad_params.read, scad_params.own_includes, scad_lint.lint):
            with self.assertRaises(OSError) as e:
                read(p)
            self.assertIn("isn't UTF-8 text", str(e.exception))
        # A UTF-8 design reads as its bytes: the record's stamp is the file's.
        good = self.write('ok.scad', '// café\r\ncube(1);\n')
        self.assertEqual(scad.read_design(good).encode('utf8'), Path(good).read_bytes())

    def test_an_include_inside_a_block_comment_opened_mid_line_is_none(self):
        self.write('part.scad', 'arm_t = 1.4; // [0.8:0.2:1.6]\n')
        self.write('other.scad', 'w = 2; // [1:1:9]\n')
        scene = self.write('scene.scad', 'x = 1; /* old\ninclude <part.scad>\n*/ include <other.scad>\n'
                                         'include <other.scad>\n')
        got = [(n, f.name) for n, f in scad_params.own_includes(scene)]
        # Line 3's include comes after the comment closes: OpenSCAD reads it, so it counts.
        self.assertEqual(got, [(3, 'other.scad'), (4, 'other.scad')])

    def test_a_curve_the_table_refuses_is_never_read(self):
        jt = JointTable()
        for name, curve in (('e', []), ('r', [[0, 0], [0, 90]])):
            echoes = jt.good() + [jrow(name, 'lid_angle', driving=False, curve=curve), ['ON_JOINT', 'box', name]]
            table, probs = jt.table(echoes)
            self.assertTrue(any('joint "%s": its curve\'s driver values don\'t rise' % name in p for p in probs), probs)
            row = [r for r in table['joints'] if r['name'] == name][0]
            self.assertIsNone(row['curve'])
            self.assertEqual(scad_parts.joint_matrix(row, 45), scad_parts.IDENTITY)   # no IndexError, no ZeroDivisionError

    def test_a_fit_is_finite_and_a_pair_declared_twice_is_said(self):
        class R:
            ok = True
            def __init__(self, echoes):
                self.echoes = echoes
        view = lambda *fits: [{'part': 'clip', 'result': R([['FIT'] + list(f) for f in fits])},
                              {'part': 'post', 'result': R([])}]
        found, probs = scad_parts.declared_fits(view(('clip', 'post', float('inf'))))
        self.assertEqual(found, {})
        self.assertTrue(any('is not a fit' in p for p in probs), probs)
        found, probs = scad_parts.declared_fits(view(('clip', 'post', 0.3), ('post', 'clip', 0.5)))
        self.assertTrue(any('declared twice, 0.3 mm and 0.5 mm' in p for p in probs), probs)
        found, probs = scad_parts.declared_fits(view(('clip', 'post', 0.3), ('post', 'clip', 0.3)))
        self.assertEqual((found, probs), ({('clip', 'post'): 0.3}, []))

    def test_a_view_asked_for_twice_is_shot_once(self):
        # Two threads drawing one png would race: each view is shot once, in the order asked.
        import scad_pictures
        shot = []
        def shoot(path, png, view, *a, **kw):
            shot.append(view)
            return scad.Result(), None
        with mock.patch.object(scad_pictures, 'shoot', shoot):
            got = scad_pictures.shoot_all(self.write('d.scad', 'cube(1);\n'), self.dir, views=['iso', 'iso', 'top', 'iso'])
        self.assertEqual(sorted(shot), ['iso', 'top'])
        self.assertEqual([os.path.basename(png) for png, r in got], ['model_iso.png', 'model_top.png'])

    def test_part_skip_is_the_kits_and_the_cache_is_replaced_whole(self):
        self.assertIn('$part_skip', scad_hinges.KIT_NAMES)
        src = Path(scad_hinges.__file__).read_text(encoding='utf8')
        self.assertIn("os.replace(part, self.cache_file)", src)
