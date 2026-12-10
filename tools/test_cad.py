"""Tests for cad.py: finding Fusion and OpenSCAD, and the saved choice. Run from the kit folder:
python3 -m unittest discover tools
"""
import os, subprocess, sys, tempfile, unittest

TOOL = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'cad.py')


class Cad(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.choice = os.path.join(self.home.name, 'Library', 'Application Support', 'cad-apprentice', 'cad.txt')

    def tearDown(self):
        self.home.cleanup()

    def run_tool(self, *args, path=None):
        env = dict(os.environ, HOME=self.home.name)
        env.pop('OPENSCAD', None)
        if path is not None:
            env['PATH'] = path
        return subprocess.run([sys.executable, TOOL] + list(args), env=env, capture_output=True, text=True)

    def lines(self, out):
        return dict(l.split(': ', 1) for l in out.splitlines())

    def test_no_choice_at_first(self):
        r = self.run_tool()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.lines(r.stdout)['choice'], 'not set')
        self.assertFalse(os.path.exists(self.choice))

    def test_choice_is_saved_and_read(self):
        for word in ('openscad', 'both', 'fusion'):
            r = self.run_tool('--use', word)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(open(self.choice).read(), word + '\n')
            self.assertEqual(self.lines(self.run_tool().stdout)['choice'], word)

    def test_other_words_are_refused(self):
        r = self.run_tool('--use', 'blender')
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(os.path.exists(self.choice))

    def test_a_broken_choice_file_counts_as_not_set(self):
        os.makedirs(os.path.dirname(self.choice))
        open(self.choice, 'w').write('maybe\n')
        self.assertEqual(self.lines(self.run_tool().stdout)['choice'], 'not set')

    def test_fusion_in_the_home_applications_folder(self):
        os.makedirs(os.path.join(self.home.name, 'Applications', 'Autodesk Fusion.app'))
        found = self.lines(self.run_tool().stdout)['Fusion']
        self.assertEqual(found, os.path.join(self.home.name, 'Applications', 'Autodesk Fusion.app'))

    def test_fusion_data_folder_alone(self):
        if os.path.isdir('/Applications/Autodesk Fusion.app') or os.path.isdir('/Applications/Autodesk Fusion 360.app'):
            self.skipTest('Fusion is installed for every user on this computer')
        os.makedirs(os.path.join(self.home.name, 'Library', 'Application Support', 'Autodesk', 'Autodesk Fusion 360'))
        self.assertIn('data folder is there', self.lines(self.run_tool().stdout)['Fusion'])

    def test_openscad_on_the_path(self):
        bin_dir = os.path.join(self.home.name, 'bin')
        os.makedirs(bin_dir)
        fake = os.path.join(bin_dir, 'openscad')
        open(fake, 'w').write('#!/bin/sh\n')
        os.chmod(fake, 0o755)
        self.assertEqual(self.lines(self.run_tool(path=bin_dir).stdout)['OpenSCAD'], fake)


if __name__ == '__main__':
    unittest.main()
