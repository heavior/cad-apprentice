"""Tests for cad.py: finding Fusion and OpenSCAD, and the saved choice. Run from the kit folder:
python3 -m unittest discover tools
"""
import json, os, subprocess, sys, tempfile, unittest

TOOL = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'cad.py')


class Cad(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.data = os.path.join(self.home.name, 'Library', 'Application Support', 'cad-apprentice')
        self.choice = os.path.join(self.data, 'cad.txt')
        self.prefs = os.path.join(self.data, 'preferences.json')

    def tearDown(self):
        if os.path.isdir(self.data):
            os.chmod(self.data, 0o755)
        self.home.cleanup()

    def write(self, path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as f:
            f.write(text)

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
        self.assertFalse(os.path.exists(self.data))

    def test_choice_is_saved_and_read(self):
        for word in ('openscad', 'both', 'fusion'):
            r = self.run_tool('--use', word)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn(self.prefs, r.stdout)
            self.assertEqual(json.load(open(self.prefs)), {'cad': word})
            self.assertEqual(self.lines(self.run_tool().stdout)['choice'], word)
        self.assertFalse(os.path.exists(self.choice))
        self.assertFalse(os.path.exists(self.prefs + '.tmp'))

    def test_other_words_are_refused(self):
        r = self.run_tool('--use', 'blender')
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(os.path.exists(self.data))

    def test_a_broken_choice_file_counts_as_not_set(self):
        self.write(self.choice, 'maybe\n')
        self.assertEqual(self.lines(self.run_tool().stdout)['choice'], 'not set')

    def test_the_older_cad_txt_counts_until_preferences_has_cad(self):
        self.write(self.choice, 'openscad\n')
        self.assertEqual(self.lines(self.run_tool().stdout)['choice'], 'openscad')
        # Another key in preferences.json doesn't hide cad.txt.
        self.write(self.prefs, '{"slicer": "/Applications/OrcaSlicer.app"}')
        self.assertEqual(self.lines(self.run_tool().stdout)['choice'], 'openscad')
        r = self.run_tool('--use', 'fusion')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('(was openscad)', r.stdout)
        self.assertEqual(self.lines(self.run_tool().stdout)['choice'], 'fusion')
        self.assertEqual(open(self.choice).read(), 'openscad\n', 'cad.txt must be left as it was')
        self.assertEqual(json.load(open(self.prefs)), {'slicer': '/Applications/OrcaSlicer.app', 'cad': 'fusion'})

    def test_a_bad_cad_in_preferences_wins_over_cad_txt(self):
        self.write(self.choice, 'openscad\n')
        self.write(self.prefs, '{"cad": "blender"}')
        self.assertEqual(self.lines(self.run_tool().stdout)['choice'], 'not set')

    def test_broken_preferences_are_read_as_empty_and_never_written_over(self):
        self.write(self.prefs, '{"cad": "fusion",')
        out = self.lines(self.run_tool().stdout)
        self.assertEqual(out['choice'], 'not set')
        self.assertIn('not valid JSON', out['note'])
        r = self.run_tool('--use', 'openscad')
        self.assertEqual(r.returncode, 1)
        self.assertIn('not saved: ', r.stdout)
        self.assertNotIn('Terminal', r.stdout, 'running it again in Terminal would fail the same way')
        self.assertEqual(open(self.prefs).read(), '{"cad": "fusion",')

    def test_a_data_folder_that_cant_be_written(self):
        # The command-limits case: the folder is there but refuses writes.
        os.makedirs(self.data)
        os.chmod(self.data, 0o555)
        r = self.run_tool('--use', 'openscad')
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        lines = r.stdout.splitlines()
        self.assertEqual(len(lines), 2, r.stdout)
        self.assertTrue(lines[0].startswith('not saved: '), lines[0])
        self.assertIn('run this in Terminal', lines[1])
        self.assertTrue(lines[1].endswith(' --use openscad'), lines[1])
        self.assertIn(os.path.join('tools', 'cad.py'), lines[1])
        self.assertEqual(os.listdir(self.data), [])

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
