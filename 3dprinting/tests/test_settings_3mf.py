"""settings_3mf.py: a print setting written into a .3mf is also marked changed from the preset
(different_settings_to_system), or Bambu Studio puts the preset's value back when it opens the file.

The functions run in this process on a copy, so they run with a slicer open; the command line
refuses while one runs.
"""
import json, os, shutil, sys, unittest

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

    def test_check_finds_a_value_left_unmarked(self):
        cfg = self.cfg()
        cfg['brim_width'] = '8'      # what a script that edits only the value does
        self.assertEqual(S.check(cfg, [('brim_width', '8')], None), ['brim_width is not marked changed'])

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
