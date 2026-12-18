"""settings_3mf.py: a print setting written into a .3mf is also marked changed from the preset
(different_settings_to_system), or Bambu Studio puts the preset's value back when it opens the file.

The functions run in this process on a copy, so they run with a slicer open; the command line
refuses while one runs.
"""
import json, os, shutil, sys, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *  # noqa
sys.path.insert(0, PRINT)
import settings_3mf as S
from update_3mf import read_3mf, save_3mf


class Settings(Case):

    @classmethod
    def setUpClass(cls):
        d = workdir('settings-base')
        stl = write_stl(os.path.join(d, 'stl', 'a.stl'), box(20, 20, 10))
        cls.base = os.path.join(d, 'base.3mf')
        p = build(cls.base, [stl])
        assert p.returncode == 0, p.stdout + p.stderr

    def cfg(self):
        return json.loads(read_3mf(self.base)[1][S.SETTINGS])

    def test_marks_each_setting_in_its_own_entry(self):
        cfg = self.cfg()
        count = len(cfg['filament_settings_id'])
        values = [('brim_width', '8'), ('default_acceleration', '6000'), ('hot_plate_temp', '65')]
        S.set_settings(cfg, values, filament=count)
        self.assertEqual(S.check(cfg, values, count), [])
        m = S.marks(cfg)
        self.assertIn('brim_width', m[0])
        self.assertIn('default_acceleration', m[0])
        self.assertIn('hot_plate_temp', m[count])
        self.assertTrue(all('hot_plate_temp' not in m[n] for n in range(1, count)), 'only the filament asked for')
        self.assertTrue(all(v == '6000' for v in cfg['default_acceleration']), 'every nozzle type')
        self.assertEqual(cfg['hot_plate_temp'][count - 1], '65')
        lines = S.expect(cfg, values, count)
        self.assertTrue(any(l.strip().startswith('process') and 'brim_width = 8' in l for l in lines), lines)
        self.assertTrue(any(l.strip().startswith('filament %d' % count) and 'hot_plate_temp = 65' in l for l in lines), lines)
        # What was marked before stays marked.
        self.assertTrue({'enable_support', 'sparse_infill_pattern'} <= m[0])

    def test_a_filament_setting_without_a_slot_goes_to_every_filament(self):
        cfg = self.cfg()
        S.set_settings(cfg, [('nozzle_temperature', '230')])
        m = S.marks(cfg)
        count = len(cfg['filament_settings_id'])
        self.assertTrue(all('nozzle_temperature' in m[n] for n in range(1, count + 1)))
        self.assertTrue(all(v == '230' for v in cfg['nozzle_temperature']))

    def test_one_filament_never_changes_the_others(self):
        # --filament N with a setting the project doesn't hold, or holds in another shape, would write every
        # filament's value and mark only N's; a list given whole too. Each is refused, the settings untouched.
        cfg = self.cfg()
        count = len(cfg['filament_settings_id'])
        cfg['nozzle_temperature'] = ['220'] * (count + 1)        # not a whole number of entries a filament
        cfg.pop('hot_plate_temp_initial_layer', None)
        before = json.dumps(cfg, sort_keys=True)
        for values, words in (([('hot_plate_temp_initial_layer', '60')], 'not there'),
                              ([('nozzle_temperature', '230')], 'no list of each filament'),
                              ([('hot_plate_temp', ['60'] * count)], 'a list sets every filament')):
            with self.subTest(values[0][0]):
                with self.assertRaises(SystemExit) as e:
                    S.set_settings(cfg, values, filament=1)
                self.assertIn(words, str(e.exception))
                self.assertEqual(json.dumps(cfg, sort_keys=True), before)

    def test_check_finds_a_value_left_unmarked(self):
        cfg = self.cfg()
        cfg['brim_width'] = '8'      # what a script that edits only the value does
        self.assertEqual(S.check(cfg, [('brim_width', '8')], None), ['brim_width is not marked changed'])

    def test_one_value_into_a_list_of_different_values_is_refused(self):
        # The bed outline is four corners: one value copied into each would break the bed.
        cfg = self.cfg()
        before = json.dumps(cfg, sort_keys=True)
        with self.assertRaises(SystemExit) as e:
            S.set_settings(cfg, [('printable_area', '0x0')])
        self.assertIn('give the whole list as JSON', str(e.exception))
        self.assertEqual(json.dumps(cfg, sort_keys=True), before)

    def test_a_marks_list_of_another_shape_is_refused_not_wiped(self):
        cfg = self.cfg()
        cfg[S.MARKS] = ['enable_support', '']
        with self.assertRaises(SystemExit):
            S.set_settings(cfg, [('brim_width', '8')])

    def test_no_profiles_refuses(self):
        # Without Bambu Studio's profiles a filament setting can't be told from a process one.
        with mock.patch.object(S, 'profiles_found', return_value=False):
            with self.assertRaises(SystemExit) as e:
                S.set_settings(self.cfg(), [('hot_plate_temp', '65')])
        self.assertIn('profiles were not found', str(e.exception))

    def test_filament_colour_is_a_filament_setting(self):
        self.assertEqual(S.kind('filament_colour'), 'filament')

    def test_saved_file_reads_back(self):
        d = workdir('settings-save')
        path = os.path.join(d, 'p.3mf')
        shutil.copy(self.base, path)
        order, files = read_3mf(path)
        cfg = json.loads(files[S.SETTINGS])
        S.set_settings(cfg, [('brim_type', 'outer_only')])
        files[S.SETTINGS] = json.dumps(cfg, indent=4) + '\n'
        save_3mf(path, order, files)
        back = json.loads(read_3mf(path)[1][S.SETTINGS])
        self.assertEqual(S.check(back, [('brim_type', 'outer_only')], None), [])
        self.assertEqual(len(back[S.MARKS]), len(back['filament_settings_id']) + 2)


if __name__ == '__main__':
    unittest.main()
