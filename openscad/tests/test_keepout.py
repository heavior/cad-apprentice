"""The keep-out check (rule DESIGN-27): the keep-out body built once and kept until what it is made
from changes, and each part's STL intersected with it, a clash given with its place."""
import os, subprocess, sys, unittest

from helpers import Folder, cube_triangles, needs_openscad, write_stl, TOOLS

import scad_keepout  # noqa: E402

# A wheel at two steering angles, joined, with 1 mm of room round it, from a measured size in surroundings.scad.
KEEPOUT = ('include <surroundings.scad>\n'
           'for (a = [-20, 20]) rotate([0, 0, a]) translate([-wheel_d / 2 - 1, -6, 0]) cube([wheel_d + 2, 12, 10]);\n')


@needs_openscad
class KeepOut(Folder):
    def setUp(self):
        super().setUp()
        self.write('surroundings.scad', 'wheel_d = 20;\n')
        self.keepout = self.write('keepout.scad', KEEPOUT)
        self.stl = os.path.join(self.dir, 'stl')
        os.makedirs(self.stl)
        write_stl(os.path.join(self.stl, 'fender.stl'), cube_triangles(-2, -2, 2, s=4))     # inside it
        write_stl(os.path.join(self.stl, 'hood.stl'), cube_triangles(40, 40, 0, s=5))       # far off
        write_stl(os.path.join(self.stl, 'tire_do_not_print.stl'), cube_triangles(-5, -5, 0, s=10))

    def test_a_part_in_the_keep_out_body_clashes_with_its_place(self):
        stl, said, why = scad_keepout.build(self.keepout, [], 60)
        self.assertEqual(why, '')
        self.assertIn('built', said)
        names, found = scad_keepout.check(stl, self.stl, hide=['*do_not_print*'])
        self.assertEqual(names, ['fender', 'hood'])
        self.assertEqual([f['part'] for f in found], ['fender'])
        self.assertAlmostEqual(found[0]['mm3'], 64, delta=0.5)
        lo, hi = found[0]['box']
        self.assertEqual([round(x) for x in lo + hi], [-2, -2, 2, 2, 2, 6])

    def test_built_once_and_again_only_when_a_measurement_changes(self):
        stl, said, _ = scad_keepout.build(self.keepout, [], 60)
        first = os.path.getmtime(stl)
        with open(stl, 'rb') as f:
            small = f.read()
        _, said, _ = scad_keepout.build(self.keepout, [], 60)
        self.assertIn('kept', said)
        self.assertEqual(os.path.getmtime(stl), first)
        self.write('surroundings.scad', 'wheel_d = 30;\n')        # a measurement changed, in an included file
        _, said, _ = scad_keepout.build(self.keepout, [], 60)
        self.assertIn('built', said)
        with open(stl, 'rb') as f:
            self.assertNotEqual(f.read(), small)                 # a bigger wheel, a new body
        _, said, _ = scad_keepout.build(self.keepout, [('wheel_d', 26)], 60)   # and a -D value
        self.assertIn('built', said)

    def test_sizes_one_folder_up_count_from_anywhere(self):
        sub = os.path.join(self.dir, 'fit')
        os.makedirs(sub)
        body = self.write('fit/keepout.scad', KEEPOUT.replace('<surroundings.scad>', '<../surroundings.scad>'))
        here = os.getcwd()
        os.chdir(sub)                                            # not the project's folder
        self.addCleanup(os.chdir, here)
        scad_keepout.build(body, [], 60)
        self.write('surroundings.scad', 'wheel_d = 30;\n')
        _, said, _ = scad_keepout.build(body, [], 60)
        self.assertIn('built', said)

    def test_a_failed_build_says_so_and_keeps_no_stamp(self):
        stl, _, why = scad_keepout.build(self.keepout, [], 60)      # a good build first leaves a stamp
        self.assertEqual(why, '')
        self.assertTrue(os.path.exists(os.path.join(self.dir, 'out', 'keepout.json')))
        self.write('keepout.scad', 'include <surroundings.scad>\nassert(wheel_d > 100, "too small");\ncube(wheel_d);\n')
        stl, said, why = scad_keepout.build(self.keepout, [], 60)
        self.assertIsNone(stl)
        self.assertIn('did not build', why)
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'out', 'keepout.json')))

    def test_the_command_fails_on_a_clash(self):
        r = subprocess.run([sys.executable, os.path.join(TOOLS, 'scad_keepout.py'), self.keepout, self.stl,
                            '--hide', '*do_not_print*'], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('CLASH: part fender reaches 64.00 mm³ into the keep-out body', r.stdout)
        self.assertIn('(between x -2 and 2, y -2 and 2, z 2 and 6)', r.stdout)
        self.assertIn('2 parts checked', r.stdout)


    def test_the_command_fails_when_it_checked_no_part(self):
        r = subprocess.run([sys.executable, os.path.join(TOOLS, 'scad_keepout.py'), self.keepout, self.stl,
                            '--hide', '*'], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('PROBLEM: no part to check', r.stdout)

if __name__ == '__main__':
    unittest.main()
