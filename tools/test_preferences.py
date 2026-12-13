"""Tests for preferences.py: reading and writing preferences.json. Run from the kit folder:
python3 -m unittest discover tools
"""
import io, json, os, sys, tempfile, unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import preferences  # noqa: E402


class Preferences(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = os.path.join(self.tmp.name, 'cad-apprentice')
        self.old = preferences.FILE
        preferences.FILE = os.path.join(self.data, 'preferences.json')

    def tearDown(self):
        preferences.FILE = self.old
        if os.path.isdir(self.data):
            os.chmod(self.data, 0o755)
        self.tmp.cleanup()

    def write(self, text):
        os.makedirs(self.data, exist_ok=True)
        with open(preferences.FILE, 'w') as f:
            f.write(text)

    def text(self):
        with open(preferences.FILE) as f:
            return f.read()

    def test_the_real_file_is_in_the_data_folder(self):
        self.assertEqual(self.old, os.path.expanduser('~/Library/Application Support/cad-apprentice/preferences.json'))

    def test_nothing_saved_yet(self):
        self.assertEqual(preferences.load(), ({}, None))
        self.assertIsNone(preferences.get('slicer'))
        self.assertFalse(os.path.exists(self.data))

    def test_put_makes_the_folder_and_reads_back(self):
        preferences.put('slicer', '/Applications/OrcaSlicer.app')
        self.assertEqual(preferences.get('slicer'), '/Applications/OrcaSlicer.app')
        self.assertEqual(self.text(), '{\n  "slicer": "/Applications/OrcaSlicer.app"\n}\n')
        self.assertEqual(os.listdir(self.data), ['preferences.json'], 'the .tmp file must be gone')

    def test_put_keeps_the_data_folder_to_this_user(self):
        os.makedirs(self.data, mode=0o755)
        os.chmod(self.data, 0o755)
        preferences.put('slicer', 'x')
        self.assertEqual(os.stat(self.data).st_mode & 0o777, 0o700)

    def test_the_first_save_makes_the_folder_private(self):
        old = os.umask(0o022)
        try:
            preferences.put('slicer', 'x')
        finally:
            os.umask(old)
        self.assertEqual(os.stat(self.data).st_mode & 0o777, 0o700)

    def test_two_saves_at_once_keep_both_keys_and_a_whole_file(self):
        # Each save writes its own temp file, so saves in two threads never mix their bytes;
        # with the read-modify-write in each, the file is always whole JSON at the end.
        import threading
        preferences.put('cad', 'openscad')
        errors = []
        def save(key, n):
            try:
                for i in range(40):
                    preferences.put(key, '%s-%d' % (key, i))
            except Exception as e:      # a clash on one temp name showed up as FileNotFoundError
                errors.append(e)
        ts = [threading.Thread(target=save, args=(k, 40)) for k in ('slicer', 'other')]
        for th in ts:
            th.start()
        for th in ts:
            th.join()
        self.assertEqual(errors, [])
        values = json.loads(self.text())
        self.assertIsInstance(values, dict)
        self.assertEqual(sorted(os.listdir(self.data)), ['preferences.json'], 'no temp files left')

    def test_put_keeps_keys_it_doesnt_know(self):
        self.write('{"cad": "openscad", "later": {"nested": [1, 2]}, "note": "é"}')
        preferences.put('slicer', '/Applications/BambuStudio.app')
        self.assertEqual(json.loads(self.text()), {'cad': 'openscad', 'later': {'nested': [1, 2]}, 'note': 'é',
                                                   'slicer': '/Applications/BambuStudio.app'})
        preferences.put('cad', 'fusion')
        self.assertEqual(json.loads(self.text())['cad'], 'fusion')
        self.assertEqual(json.loads(self.text())['later'], {'nested': [1, 2]})

    def test_broken_json_reads_as_empty_and_says_why(self):
        for text, why in (('{"cad": ', 'not valid JSON'), ('["cad"]', 'no JSON object'), ('', 'not valid JSON')):
            with self.subTest(text=text):
                self.write(text)
                values, problem = preferences.load()
                self.assertEqual(values, {})
                self.assertIn(why, problem)
                self.assertIn(preferences.FILE, problem)
                self.assertIsNone(preferences.get('cad'))

    def test_a_set_on_broken_json_refuses_and_leaves_it(self):
        self.write('{"cad": "fusion",')
        with self.assertRaises(preferences.Broken):
            preferences.put('slicer', '/Applications/OrcaSlicer.app')
        self.assertEqual(self.text(), '{"cad": "fusion",')

    def test_not_utf8_reads_as_empty_and_a_bom_reads(self):
        os.makedirs(self.data, exist_ok=True)
        with open(preferences.FILE, 'wb') as f:
            f.write(b'\xff\xfe{"cad": "fusion"}')
        values, problem = preferences.load()
        self.assertEqual(values, {})
        self.assertIn('not UTF-8', problem)
        with self.assertRaises(preferences.Broken):
            preferences.put('slicer', '/Applications/OrcaSlicer.app')
        with open(preferences.FILE, 'wb') as f:
            f.write(b'\xef\xbb\xbf{"cad": "fusion"}')
        self.assertEqual(preferences.load(), ({'cad': 'fusion'}, None))

    def test_a_file_that_cant_be_read(self):
        self.write('{"cad": "fusion"}')
        os.chmod(preferences.FILE, 0)
        try:
            values, problem = preferences.load()
            self.assertEqual(values, {})
            self.assertIn("can't read", problem)
            # A read the command limits refuse is no broken file: the person gets the command to run.
            out = io.StringIO()
            with redirect_stdout(out), self.assertRaises(SystemExit):
                preferences.save_or_explain('slicer', '/Applications/OrcaSlicer.app', ['python3', 'x.py'])
            self.assertIn('run this in Terminal', out.getvalue())
        finally:
            os.chmod(preferences.FILE, 0o644)
        self.assertEqual(self.text(), '{"cad": "fusion"}')

    def test_a_folder_that_cant_be_written(self):
        self.write('{"cad": "fusion"}')
        os.chmod(self.data, 0o555)
        with self.assertRaises(OSError):
            preferences.put('slicer', '/Applications/OrcaSlicer.app')
        self.assertEqual(self.text(), '{"cad": "fusion"}')
        self.assertEqual(os.listdir(self.data), ['preferences.json'])

    def test_save_or_explain(self):
        out = io.StringIO()
        with redirect_stdout(out):
            preferences.save_or_explain('slicer', '/Applications/My Slicer.app', ['python3', 'x.py', '--use', '/Applications/My Slicer.app'])
        self.assertEqual(out.getvalue(), '')
        self.assertEqual(preferences.get('slicer'), '/Applications/My Slicer.app')
        os.chmod(self.data, 0o555)
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(SystemExit) as e:
            preferences.save_or_explain('slicer', '/Applications/Other.app', ['python3', '/a b/x.py', '--use', '/Applications/My Slicer.app'])
        self.assertEqual(e.exception.code, 1)
        lines = out.getvalue().splitlines()
        self.assertEqual(len(lines), 2, out.getvalue())
        self.assertTrue(lines[0].startswith('not saved: '))
        self.assertTrue(lines[1].endswith(": python3 '/a b/x.py' --use '/Applications/My Slicer.app'"), lines[1])
        self.assertEqual(preferences.get('slicer'), '/Applications/My Slicer.app')


if __name__ == '__main__':
    unittest.main()
