"""Tests for check.py: the one report of what the kit needs. Run from the kit folder:
python3 -m unittest discover tools
"""
import base64, hashlib, os, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import check  # noqa: E402
sys.path.pop(0)


def facts(**kw):
    """A computer with everything in place; kw changes one thing."""
    f = {'python': (3, 12, 1), 'git': '2.44.0', 'pillow': '11.0.0', 'pillow_install': 'brew install pillow',
         'choice': 'both', 'fusion': '/Applications/Autodesk Fusion.app', 'fusion_ready': True,
         'openscad': '/opt/homebrew/bin/openscad', 'openscad_version': '2026.10.11', 'manifold': True,
         'bosl2': '2.0.791', 'tested': ('2026.10.11', '2.0.791'), 'mac': True,
         'slicers': ['Bambu Studio 2.3.0'], 'slicer_saved': None, 'offline': '/x',
         'copies': [('the STEP reader', 'missing', '/x/a.wasm'), ('the 3D mouse library', 'ok', '/x/b.js')]}
    f.update(kw)
    return f


class Report(unittest.TestCase):
    def fixes(self, **kw):
        return check.report(facts(**kw), kit='/kit')[1]

    def test_all_in_place(self):
        lines, fixes = check.report(facts(), kit='/kit')
        self.assertEqual(fixes, [])
        self.assertIn('Fusion: /Applications/Autodesk Fusion.app, uses this kit', lines)
        self.assertIn('viewer: the STEP reader, from jsDelivr when needed', lines)
        self.assertIn('viewer: the 3D mouse library, offline copy', lines)

    def test_each_missing_thing_is_one_fix(self):
        fixes = self.fixes(python=(3, 8, 10), git=None, pillow=None, fusion_ready=False,
                           openscad=None, choice='both')
        self.assertEqual([x.split(':')[0] for x in fixes], ['python3', 'git', 'Pillow', 'Fusion', 'OpenSCAD'])
        self.assertIn('brew install pillow', fixes[2])
        self.assertIn('/kit/fusion/tools/fusion_outputs.py setup', fixes[3])
        self.assertIn('2026.10.11', fixes[4])

    def test_only_the_chosen_program_needs_fixing(self):
        self.assertEqual(self.fixes(choice='fusion', openscad=None), [])
        self.assertEqual(self.fixes(choice='openscad', fusion=None), [])
        self.assertEqual(self.fixes(choice='openscad', fusion_ready=False), [])
        self.assertEqual(len(self.fixes(choice='fusion', fusion=None)), 1)

    def test_no_choice_asks_and_sets_up_what_is_there(self):
        fixes = self.fixes(choice=None, fusion_ready=False)
        self.assertTrue(fixes[0].startswith('choice: ask'))
        self.assertTrue(fixes[1].startswith('Fusion: python3 /kit/'))

    def test_old_openscad_and_bosl2_are_optional(self):
        fixes = self.fixes(choice='openscad', openscad_version='2021.01', bosl2=None)
        self.assertEqual([x.split(':')[0] for x in fixes], ['OpenSCAD (optional)', 'BOSL2 (optional)'])
        lines = check.report(facts(openscad_version='2021.01'), kit='/kit')[0]
        self.assertTrue(any('older than 2026.10.11' in l for l in lines))

    def test_cgal_only_openscad_needs_the_tested_one(self):
        self.assertIn('Manifold', self.fixes(choice='openscad', manifold=False)[0])

    def test_no_slicer_is_not_a_fix(self):
        lines, fixes = check.report(facts(slicers=[]), kit='/kit')
        self.assertEqual(fixes, [])
        self.assertTrue(any(l.startswith('slicers: none found') for l in lines))

    def test_a_bad_offline_copy_is_a_fix(self):
        fixes = self.fixes(copies=[('the STEP reader', 'wrong', '/x/a.wasm')])
        self.assertEqual(len(fixes), 1)
        self.assertIn('/x/a.wasm', fixes[0])


class Copies(unittest.TestCase):
    def test_pins_reads_both_files(self):
        got = check.pins()
        self.assertEqual(len(got), 2)
        self.assertTrue(all(i.startswith(('sha256-', 'sha384-')) for _, _, i in got))

    def test_copy_state_checks_the_hash(self):
        with tempfile.TemporaryDirectory() as d:
            data = b'hello'
            pin = 'sha256-' + base64.b64encode(hashlib.sha256(data).digest()).decode()
            self.assertEqual(check.copy_state(d, 'pkg@1/dist/f.wasm', pin), 'missing')
            os.makedirs(os.path.join(d, 'pkg@1', 'dist'))
            with open(os.path.join(d, 'pkg@1', 'dist', 'f.wasm'), 'wb') as f:
                f.write(data)
            self.assertEqual(check.copy_state(d, 'pkg@1/dist/f.wasm', pin), 'ok')
            with open(os.path.join(d, 'pkg@1', 'dist', 'f.wasm'), 'wb') as f:
                f.write(b'other')
            self.assertEqual(check.copy_state(d, 'pkg@1/dist/f.wasm', pin), 'wrong')


class Run(unittest.TestCase):
    def test_runs_and_changes_nothing(self):
        with tempfile.TemporaryDirectory() as home:
            env = dict(os.environ, HOME=home)
            r = subprocess.run([sys.executable, os.path.join(HERE, 'check.py')], env=env,
                               capture_output=True, text=True, timeout=120)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn('python3: ', r.stdout)
            self.assertTrue('to fix:' in r.stdout or 'nothing to fix' in r.stdout)
            # OpenSCAD may leave its font cache in ~/.cache; the kit itself writes nothing
            self.assertEqual([n for n in os.listdir(home) if n != '.cache'], [])


if __name__ == '__main__':
    unittest.main()
