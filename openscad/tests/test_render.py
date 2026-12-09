"""Tests that render with OpenSCAD: exports, the color and overlap checks, the bundle, a whole round,
the parameter test and the project document. Skipped when OpenSCAD is not found. About a minute.

Run from the kit folder: python3 -m unittest discover openscad/tests
"""
import json, os, subprocess, sys, unittest

from helpers import Folder, design, needs_openscad, needs_bosl2, TOOLS
import scad, scad_parts, scad_bundle, scad_trials, project_doc

TOP = '''/* [Size] */
// Width of the box
width = 20; // [10:5:40]
'''


def by(done, part, color):
    return next(t for t in done if t['part'] == part and t['color'] == color)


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


@needs_openscad
class Checks(Folder):
    def test_color_outside_paint_does_not_add_up(self):
        # The cube outside paint() is in the part but in no color, so the colors miss its volume.
        body = ('in_part("box") paint("white") cube([width, 10, 10]);\n'
                'in_part("box") translate([0, 20, 0]) cube(10);')
        p = self.write('d.scad', design(TOP, body))
        done = scad_parts.export(p, os.path.join(self.dir, 'out'))
        probs = scad_parts.problems(done)
        self.assertTrue(probs, 'colors should not add up to the part')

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


@needs_bosl2
class Bundle(Folder):
    def test_template_with_a_local_include(self):
        # Move the template's model into a helper file, then bundle it back into one file.
        p = self.template()
        text = open(p, encoding='utf8').read()
        self.write('extra.scad', 'module extra_mark() cube(0.01);\n')
        with open(p, 'w', encoding='utf8') as f:
            f.write('include <extra.scad>\n' + text)
        out = os.path.join(self.dir, 'publish', 'design.scad')
        r = subprocess.run([sys.executable, os.path.join(TOOLS, 'scad_bundle.py'), p, out],
                           capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('BUNDLE OK', r.stdout)
        bundled = open(out, encoding='utf8').read()
        self.assertIn('module extra_mark()', bundled)
        self.assertNotIn('include <extra.scad>', bundled)

    def test_same_model_spots_a_change(self):
        p = self.template()
        q = self.write('other.scad', open(p, encoding='utf8').read().replace('width = 60;', 'width = 65;'))
        self.assertEqual(scad_bundle.same_params(p, p), [])
        self.assertTrue(scad_bundle.same_params(p, q), 'a changed default is a different parameter')
        self.assertTrue(scad_bundle.same_model(p, q, self.dir))


@needs_bosl2
class Round(Folder):
    def test_round_on_the_template(self):
        p = self.template()
        r = subprocess.run([sys.executable, os.path.join(TOOLS, 'scad_run.py'), p, 'round'],
                           capture_output=True, text=True, timeout=900)
        log = r.stdout + r.stderr
        self.assertEqual(r.returncode, 0, log)
        self.assertIn('DONE', log)
        out = os.path.join(self.dir, 'out')
        run = json.load(open(os.path.join(out, 'last-run.json')))
        self.assertTrue(run)
        view = json.load(open(os.path.join(self.dir, 'view.json')))
        self.assertTrue(view)
        for f in ('scene.scad',):
            self.assertTrue(os.path.exists(os.path.join(out, f)), f)
        pngs = [f for f in os.listdir(os.path.join(self.dir, 'pictures')) if f.endswith('.png')]
        self.assertTrue(pngs, 'a round shoots pictures')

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
        r = run('stl')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('build_3mf.py', r.stdout)
        self.assertTrue(os.path.exists(os.path.join(self.dir, 'stl', 'box_red.stl')))
        r = run('check:random=3,seed=7')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        test = json.load(open(os.path.join(self.dir, 'out', 'last-test.json')))
        self.assertEqual(test['test']['seed'], 7)
        self.assertTrue(test['passed'])

    def test_round_stops_on_lint_errors(self):
        p = self.write('d.scad', 'cube(1);\n')
        r = subprocess.run([sys.executable, os.path.join(TOOLS, 'scad_run.py'), p, 'round'],
                           capture_output=True, text=True, timeout=300)
        self.assertNotEqual(r.returncode, 0)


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
        text = open(readme, encoding='utf8').read()
        self.assertIn('To keep pens.', text)
        self.assertIn(scad.sha12(p), text)
        self.assertEqual([x for x in project_doc.check(p) if 'stale' in x], [])
        # Change the design: the doc goes stale.
        with open(p, 'a', encoding='utf8') as f:
            f.write('\n// a change\n')
        self.assertTrue(any('stale' in x for x in project_doc.check(p)))


if __name__ == '__main__':
    unittest.main()
