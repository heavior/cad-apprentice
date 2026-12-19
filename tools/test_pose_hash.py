"""Tests for research_page.py's design_files() and pose_hash() (D22): the files a design reads make a pose's
build stale. Run from the kit folder:
python3 -m unittest tools/test_pose_hash.py
"""
import os, shutil, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import research_page as R  # noqa: E402
sys.path.pop(0)


class DesignFiles(unittest.TestCase):
    """A pose's hash takes in the files the design includes, uses or imports beside it or under it, and
    nothing else: not a name in a comment, not a file outside the design's folder, not a link."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = os.path.join(self.tmp, 'p')
        os.makedirs(os.path.join(self.root, 'parts'))
        self.design = os.path.join(self.root, 'box.scad')

    def tearDown(self):
        shutil.rmtree(self.tmp, True)

    def write(self, rel, text):
        f = os.path.join(self.root, rel)
        with open(f, 'w') as fh:
            fh.write(text)
        return f

    def test_an_included_file_changes_the_hash(self):
        self.write('box.scad', 'include <part.scad>\nlid_angle = 40;\npart();\n')
        part = self.write('part.scad', 'module part() cube(10);\n')
        self.assertEqual(R.design_files(self.design), [part])
        before = R.pose_hash(self.design, {'lid_angle': 60})
        self.assertRegex(before, '^[0-9a-f]{16}$')
        self.assertEqual(R.pose_hash(self.design, {'lid_angle': 60}), before)
        self.write('part.scad', 'module part() cube(12);  // a fix\n')
        self.assertNotEqual(R.pose_hash(self.design, {'lid_angle': 60}), before)

    def test_use_import_and_nested_includes_count_each_once(self):
        self.write('box.scad', 'use <parts/hinge.scad>\ninclude <part.scad>\nimport("parts/deck.stl");\n'
                               'include <part.scad>\n')
        part = self.write('part.scad', 'include <parts/hinge.scad>\nmodule part() cube(10);\n')
        hinge = self.write(os.path.join('parts', 'hinge.scad'), 'surface(file = "bump.dat");\n')
        bump = self.write(os.path.join('parts', 'bump.dat'), '0 1\n1 0\n')
        deck = self.write(os.path.join('parts', 'deck.stl'), 'solid deck\nendsolid deck\n')
        self.assertEqual(R.design_files(self.design), sorted([part, hinge, bump, deck]))
        before = R.pose_hash(self.design, {})
        self.write(os.path.join('parts', 'bump.dat'), '0 1 2\n1 0 2\n')     # read only through hinge.scad
        self.assertNotEqual(R.pose_hash(self.design, {}), before)

    def test_an_include_in_a_comment_is_ignored(self):
        self.write('box.scad', '// include <part.scad>\n/* use <part.scad>\n   import("part.scad"); */\ncube(1);\n')
        self.write('part.scad', 'module part() cube(10);\n')
        self.assertEqual(R.design_files(self.design), [])
        before = R.pose_hash(self.design, {})
        self.write('part.scad', 'module part() cube(12);  // a fix\n')
        self.assertEqual(R.pose_hash(self.design, {}), before)

    def test_an_include_out_of_the_designs_folder_is_ignored(self):
        outside = os.path.join(self.tmp, 'outside.scad')
        with open(outside, 'w') as f:
            f.write('module o() cube(1);\n')
        self.write('box.scad', 'include <../outside.scad>\ninclude <%s>\ncube(1);\n' % outside)
        self.assertEqual(R.design_files(self.design), [])
        before = R.pose_hash(self.design, {})
        with open(outside, 'w') as f:
            f.write('module o() cube(2);  // changed\n')
        self.assertEqual(R.pose_hash(self.design, {}), before)

    def test_an_include_through_a_link_is_ignored(self):
        # A link to a file outside the folder, and one to a file inside it: neither is read.
        outside = os.path.join(self.tmp, 'outside.scad')
        with open(outside, 'w') as f:
            f.write('module o() cube(1);\n')
        inside = self.write(os.path.join('parts', 'real.scad'), 'module r() cube(1);\n')
        os.symlink(outside, os.path.join(self.root, 'out.scad'))
        os.symlink(inside, os.path.join(self.root, 'in.scad'))
        self.write('box.scad', 'include <out.scad>\nuse <in.scad>\ncube(1);\n')
        self.assertEqual(R.design_files(self.design), [])
        before = R.pose_hash(self.design, {})
        for f in (outside, inside):
            with open(f, 'w') as fh:
                fh.write('module x() cube(3);  // changed\n')
        self.assertEqual(R.pose_hash(self.design, {}), before)

    def test_a_folder_named_like_the_project_beside_it_is_outside(self):
        # p2/ starts with p's path: only p/ itself and what is under it count.
        os.makedirs(os.path.join(self.tmp, 'p2'))
        with open(os.path.join(self.tmp, 'p2', 'part.scad'), 'w') as f:
            f.write('module part() cube(10);\n')
        self.write('box.scad', 'include <../p2/part.scad>\ncube(1);\n')
        self.assertEqual(R.design_files(self.design), [])

    def test_an_unreadable_design_has_no_hash(self):
        self.assertIsNone(R.pose_hash(self.design, {}))                     # not there
        if hasattr(os, 'mkfifo'):
            os.mkfifo(self.design)
            self.assertIsNone(R.pose_hash(self.design, {}))                 # a FIFO: never read, never waits


if __name__ == '__main__':
    unittest.main()
