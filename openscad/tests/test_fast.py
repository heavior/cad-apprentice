"""Tests that need no OpenSCAD: the check before a render, parameters, the Hidden tab, the trials'
helpers, mesh checks and the project document's helpers.

Run from the kit folder: python3 -m unittest discover openscad/tests
"""
import os, unittest

from helpers import Folder, design, cube_triangles, write_stl, TEMPLATE
import json
import scad, scad_lint, scad_params, scad_parts, scad_trials, scad_bundle, scad_run, mesh, project_doc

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
        self.assertIn('WARNING', levels(found, 'color() outside paint()'))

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
        self.assertEqual(sorted(levels(found, 'debug mark')), ['ERROR', 'ERROR', 'WARNING', 'WARNING'])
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
        body = BODY + '\nin_part("box") translate([1, 0, 0]) *cube(1);\nin_part("box") translate([1, 0, 0])\n  %cube(1);'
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
        self.assertTrue(w['wall'])

    def test_switches_are_not_parameters(self):
        for name in ('part', 'parts', 'colors', '$color_only', '$part_only'):
            self.assertNotIn(name, self.p)

    def test_formula_has_no_value(self):
        self.assertIsNone(self.p['rounding']['value'])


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

    def test_parse_value(self):
        self.assertEqual(scad.parse_value('["a", 2]'), ['a', 2])
        self.assertEqual(scad.parse_value('[["box", ["white", "red"]]]'), [['box', ['white', 'red']]])
        self.assertIs(scad.parse_value('true'), True)


class Layout(Folder):
    def test_template(self):
        lay = scad_parts.layout(TEMPLATE)
        self.assertEqual(lay['parts'], ['box', 'lid'])
        self.assertEqual(lay['colors'], {'box': ['white', 'red'], 'lid': ['white']})
        self.assertEqual(lay['pieces'], {'box': 1, 'lid': 1})

    def test_pieces(self):
        p = self.write('d.scad', design(TOP, BODY, hidden_extra='pieces = [["box", 2]];\n'))
        self.assertEqual(scad_parts.layout(p)['pieces'], {'box': 2})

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

    def test_modes(self):
        m = scad_trials.parse_mode('check')
        self.assertEqual((m['only'], m['tests']), (None, list(scad_trials.TESTS)))
        self.assertEqual(scad_trials.parse_mode('check:width,height')['only'], ['width', 'height'])
        self.assertEqual(scad_trials.parse_mode('check:extremes')['tests'], ['extremes'])
        m = scad_trials.parse_mode('check:random=5,seed=7')
        self.assertEqual((m['runs'], m['seed']), (5, 7))
        self.assertIn('random', m['tests'])
        m = scad_trials.parse_mode('night')
        self.assertEqual(m['tests'], list(scad_trials.TESTS) + ['random'])
        self.assertEqual(m['runs'], 20)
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


class Crash(Folder):
    # OpenSCAD killed by a signal is tried once more; a pass on the retry is noted, not failed.
    def fake(self, codes):
        from unittest import mock
        calls = []

        def run(args, **kw):
            calls.append(args)
            return mock.Mock(returncode=codes[len(calls) - 1], stdout='', stderr='')
        return calls, mock.patch.object(scad.subprocess, 'run', run), mock.patch.multiple(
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
        scad_pictures.finish(p, None)
        out = Image.open(p).convert('RGB')
        self.assertNotIn(scad_pictures.BACKGROUND, [c for n, c in out.getcolors(10000)])
        self.assertIn((200, 0, 0), [c for n, c in out.getcolors(10000)])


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


if __name__ == '__main__':
    unittest.main()
