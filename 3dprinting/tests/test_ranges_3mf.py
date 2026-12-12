"""Group R (R1-R7) of 3dprinting/3mf-test-scenarios.md: ranges_3mf.py adds colour bands by height.

R1-R5 call the script's functions in this process and save copies under run/, so they run with
Bambu Studio open. R6 starts the command line, which refuses while any Bambu Studio runs: then it
checks that refusal instead. R7 slices.

The base project: build_3mf.py from two test STLs, `tall` (a 20 x 20 x 40 box) and `small` (a 10 mm
cube), on the template's two filaments.
"""
import json, os, re, shutil, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *  # noqa
sys.path.insert(0, PRINT)
import ranges_3mf as R
from make_template import is_filament_key
from update_3mf import read_3mf, save_3mf

RANGES_PY = os.path.join(PRINT, 'ranges_3mf.py')
PINK = '#F5A9C8'


def args(**k):
    a = {'path': None, 'ok': 'test run', 'filaments': [], 'ranges': {}, 'clear': []}
    a.update(k)
    return a


class Ranges(Case):

    @classmethod
    def setUpClass(cls):
        d = workdir('ranges-base')
        stls = [write_stl(os.path.join(d, 'stl', 'tall.stl'), box(20, 20, 40)),
                write_stl(os.path.join(d, 'stl', 'small.stl'), box(10, 10, 10))]
        cls.base = os.path.join(d, 'base.3mf')
        p = build(cls.base, stls)
        assert p.returncode == 0, p.stdout + p.stderr

    def copy(self, name):
        d = workdir('ranges-' + name)
        path = os.path.join(d, name + '.3mf')
        shutil.copy(self.base, path)
        return path

    def stripes(self, path):
        """Slot 2 pink PLA like slot 1, slot 1 white, two bands on tall. Saved. Returns (before, after)."""
        order, files = read_3mf(path)
        orig = dict(files)
        want = R.change(files, args(filaments=[(1, '#FFFFFF', None), (2, PINK, 1)],
                                    ranges={'tall': [(10, 15, 2), (25, 30, 2)]}))
        self.assertEqual(R.check(files, orig, want), [])
        save_3mf(path, [n for n in order if n in files] + [n for n in files if n not in order], files)
        return orig, read_3mf(path)[1]

    def test_R1_heights_and_order(self):
        """The parts are listed in build item order with their heights over the plate."""
        files = read_3mf(self.base)[1]
        objs = R.objects(files)
        self.assertEqual([n for _, n in objs], ['tall', 'small'])
        hz = R.heights(files)
        self.assertAlmostEqual(hz[objs[0][0]][1] - hz[objs[0][0]][0], 40, 3)
        self.assertAlmostEqual(hz[objs[1][0]][1] - hz[objs[1][0]][0], 10, 3)

    def test_R1b_order_from_build_items(self):
        """The range numbers follow the build items, not model_settings: with model_settings saved in
        the other order (as Bambu Studio may save it), tall is still range object 1."""
        files = read_3mf(self.base)[1]
        ms = files['Metadata/model_settings.config']
        blocks = re.findall(r'\s*<object id="\d+">.*?</object>', ms, re.S)
        self.assertEqual(len(blocks), 2)
        ms = ms.replace(blocks[0] + blocks[1], blocks[1] + blocks[0])
        files['Metadata/model_settings.config'] = ms
        self.assertIn('value="small"', ms.split('</object>')[0])  # the swap took
        self.assertEqual([n for _, n in R.objects(files)], ['tall', 'small'])
        want = R.change(files, args(ranges={'tall': [(10, 15, 2)]}))
        self.assertEqual(list(want), [1])

    def test_R2_stripes(self):
        """Two bands on tall: the ranges file holds them on range object 1, filament 2; slot 2 is slot 1's
        filament in pink; slot 1 is white; the meshes, the model and the object settings are untouched."""
        path = self.copy('r2')
        before, after = self.stripes(path)
        got = R.read_ranges(after[R.RANGES])
        self.assertEqual([(a, b, o['extruder']) for a, b, o in got[1]], [(10, 15, '2'), (25, 30, '2')])
        self.assertNotIn(2, got)
        cfg, old = json.loads(after[R.SETTINGS]), json.loads(before[R.SETTINGS])
        self.assertEqual(cfg['filament_colour'][:2], ['#FFFFFF', PINK])
        self.assertEqual(cfg['filament_settings_id'][1], old['filament_settings_id'][0])
        self.assertEqual(cfg['filament_type'][1], cfg['filament_type'][0])
        self.assertEqual(cfg['filament_ids'][1], cfg['filament_ids'][0])  # Once kept the old filament's id.
        # Only slot 2's filament settings and the two colours change: the bed, the process and the
        # printer stay (printable_area was once copied as a filament setting, which broke the bed).
        for k, v in old.items():
            if k == 'different_settings_to_system' or k in ('filament_colour', 'filament_multi_colour'):
                continue
            if is_filament_key(k) and isinstance(v, list) and len(v) % 2 == 0:
                w = len(v) // 2
                self.assertEqual(cfg[k][:w], v[:w], 'slot 1 changed: ' + k)
            else:
                self.assertEqual(cfg[k], v, k)
        for n in before:
            if n not in (R.SETTINGS,):
                self.assertEqual(after[n], before[n], n)
        self.note('slot 2 = %s %s' % (cfg['filament_settings_id'][1], PINK))

    def test_R3_second_part_number(self):
        """A band on the second part goes on range object 2, and the first part's bands stay."""
        path = self.copy('r3')
        self.stripes(path)
        order, files = read_3mf(path)
        orig = dict(files)
        want = R.change(files, args(ranges={'small': [(2, 4, 2)]}))
        self.assertEqual(R.check(files, orig, want), [])
        got = R.read_ranges(files[R.RANGES])
        self.assertEqual(sorted(got), [1, 2])
        self.assertEqual(len(got[1]), 2)

    def test_R4_refusals(self):
        """Overlapping bands, a slot the project doesn't have, a part it can't find: each stops it."""
        for name, a in [('overlap', args(ranges={'tall': [(10, 20, 2), (15, 25, 2)]})),
                        ('slot', args(ranges={'tall': [(10, 20, 3)]})),
                        ('part', args(ranges={'ghost': [(10, 20, 2)]})),
                        ('filament', args(filaments=[(3, PINK, None)]))]:
            with self.subTest(name):
                files = read_3mf(self.base)[1]
                with self.assertRaises(SystemExit):
                    R.change(files, a)

    def test_R5_clear(self):
        """--clear takes a part's bands away; with none left the ranges file goes too."""
        path = self.copy('r5')
        self.stripes(path)
        order, files = read_3mf(path)
        orig = dict(files)
        want = R.change(files, args(clear=['tall']))
        self.assertEqual(R.check(files, orig, want), [])
        self.assertNotIn(R.RANGES, files)

    def test_R6_command_line(self):
        """The command line: no --approved stops it; with Bambu Studio open it refuses; else it saves
        with a backup. The file is byte for byte the same after every refusal."""
        path = self.copy('r6')
        sha = sha1(path)
        p = run([sys.executable, RANGES_PY, path, '--range', 'tall:10-15=2'])
        self.assertNotEqual(p.returncode, 0)
        self.assertIn('--approved', p.stdout + p.stderr)
        self.assertEqual(sha1(path), sha)
        p = run([sys.executable, RANGES_PY, path, '--approved', 'test run', '--filament', '2=%s:like=1' % PINK,
                 '--range', 'tall:10-15=2'])
        if slicer_running():
            self.assertNotEqual(p.returncode, 0)
            self.assertRegex(p.stdout + p.stderr, "is running and may have|Can't tell whether a slicer is running")
            self.assertEqual(sha1(path), sha)
            self.skip_part('saving: a slicer is open, checked the refusal only')
            return
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertTrue(os.listdir(os.path.join(os.path.dirname(path), '.backups')))
        self.assertEqual([(a, b) for a, b, _ in R.read_ranges(read_3mf(path)[1][R.RANGES])[1]], [(10, 15)])

    def test_R7_slices_with_a_tool_change(self):
        """The striped project slices, and plate 1's G-code changes filament."""
        path = self.copy('r7')
        self.stripes(path)
        self.note(self.assertSlices(path, 'r7'))
        out = os.path.join(os.path.dirname(path), 'slice-r7')
        if not os.path.isdir(out):
            return
        with open(os.path.join(out, 'plate_1.gcode')) as f:
            gcode = f.read()
        self.assertTrue(re.search(r'^(T1|M620 S1A)\b', gcode, re.M), 'no change to filament 2 in the G-code')


if __name__ == '__main__':
    unittest.main()
