"""slots.py and --slots: a project's filaments are the slicer's presets, one per filament its parts
print in, with the purge table Bambu Studio would work out for their colours (rule BAMBU-14).

The functions run in this process, so they run with a slicer open. The tests that read the
slicer's presets skip when Bambu Studio's profiles aren't installed.

Run: python3 3dprinting/tests/run_tests.py, or python3 -m unittest test_slots from this folder.
"""
import json, os, sys, unittest, zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *  # noqa
sys.path.insert(0, PRINT)
import slots
import settings_3mf
from ranges_3mf import set_colour

TRUCK = ('PLA Basic=#C12E1F,PLA Basic=#000000,PLA Basic=#FFFFFF,PETG HF=#D6EEFF,'
         'PLA Basic=#A6A9AA,PLA Matte=#00AE42,Generic PLA=#E4BD68')
HAVE_PRESETS = settings_3mf.preset('filament', 'Bambu PLA Basic @BBL X1C') is not None
HAVE_TABLES = slots.table(0) is not None


def number(x):
    """12 and 12.0 are one value to the slicer."""
    try:
        return float(x)
    except ValueError:
        return x


def template():
    with open(os.path.join(TEMPLATE, 'Metadata', 'project_settings.config')) as f:
        return json.load(f)


class PurgeRule(unittest.TestCase):
    """The port of Bambu Studio's rule gives the values Bambu Studio wrote into the template."""

    def test_the_template_table_comes_out_as_bambu_studio_wrote_it(self):
        cfg = template()
        self.assertEqual(slots.min_flush(cfg, 0), [63, 63])   # 107 - pi * 1.75^2 / 4 * 18
        self.assertEqual(slots.purge_table(cfg), cfg['flush_volumes_matrix'])
        self.assertEqual(cfg['flush_volumes_matrix'], ['0', '623', '143', '0'])

    def test_the_colour_rule_without_the_measured_tables(self):
        with mock.patch.object(slots, 'table', return_value=None), \
                mock.patch.object(slots, 'measured', return_value=None):
            self.assertEqual(slots.flush('#000000', '#FFFFFF', 63), 623)   # dark to light: 560 + 63
            self.assertEqual(slots.flush('#FFFFFF', '#000000', 63), 143)   # light to dark: 80 + 63

    @unittest.skipUnless(HAVE_TABLES, "Bambu Studio's measured purge tables aren't installed")
    def test_a_measured_pair_of_colours_wins(self):
        self.assertEqual(slots.flush('#F4EE2A', '#000000', 63), 120 + 63)
        self.assertEqual(slots.flush('#000000', '#F4EE2A', 63), 450 + 63)
        with mock.patch.object(slots, 'table', return_value=None), \
                mock.patch.object(slots, 'measured', return_value=None):
            self.assertNotEqual(slots.flush('#F4EE2A', '#000000', 63), 120 + 63)

    @unittest.skipUnless(HAVE_TABLES, "Bambu Studio's measured purge tables aren't installed")
    def test_a_measured_pair_of_filaments_raises_it(self):
        # PLA Basic (GFA00) to PETG Basic (GFG00): at least 650, whatever the colours say.
        self.assertEqual(slots.flush('#FFFFFF', '#000000', 63, ids=('GFA00', 'GFG00')), 650)

    def test_support_and_the_multiplier(self):
        cfg = template()
        cfg['filament_is_support'] = ['0', '1']
        self.assertEqual(slots.purge_table(cfg)[1], '230')          # to a support filament
        cfg['filament_is_support'] = ['1', '0']
        self.assertEqual(slots.purge_table(cfg)[1], '700')          # from one: at least 700
        cfg = template()
        cfg['flush_multiplier'] = ['2']                               # Bambu Studio applies it when slicing
        self.assertEqual(slots.purge_table(cfg), ['0', '623', '143', '0'])

    def test_values_bambu_studio_never_writes_leave_the_table_alone(self):
        cfg = template()
        cfg['filament_colour'] = ['red', '#FFFFFF']
        self.assertIsNone(slots.purge_table(cfg))
        cfg = template()
        cfg['nozzle_volume'] = ['lots']
        self.assertIsNone(slots.purge_table(cfg))


class Parse(unittest.TestCase):

    def test_names_and_colours(self):
        self.assertEqual(slots.parse(' PLA Basic=#c12e1f , PETG HF=#D6EEFF'),
                         [('PLA Basic', '#C12E1F'), ('PETG HF', '#D6EEFF')])

    def test_what_it_refuses(self):
        for bad in ['PLA Basic=red', '=#FFFFFF', 'PLA Basic', '', ',', 'PLA=#FFF']:
            with self.subTest(bad=bad), self.assertRaises(SystemExit):
                slots.parse(bad)


@unittest.skipUnless(HAVE_PRESETS, "Bambu Studio's filament presets aren't installed")
class SetSlots(unittest.TestCase):

    def test_the_template_is_its_presets(self):
        """The template's slots hold their presets' values, where the template lays a list out as
        the preset does (cost, bed and vitrification temperatures had drifted)."""
        cfg = template()
        n = len(cfg['filament_settings_id'])
        widths = slots.per_slot(cfg, n)
        for i, name in enumerate(cfg['filament_settings_id']):
            p = settings_3mf.preset('filament', name)
            for k, v in p.items():
                key = 'filament_ids' if k == 'filament_id' else k
                if k in settings_3mf.NOT_SETTINGS or key not in widths:
                    continue
                w = widths[key]
                new = slots.expand(v, w)
                if len(new) == w and k not in ('filament_extruder_variant', 'filament_preheat_temperature_delta'):
                    self.assertEqual([number(x) for x in cfg[key][i * w:(i + 1) * w]], [number(x) for x in new],
                                     '%s %s' % (name, k))

    def test_seven_slots_for_a_truck(self):
        cfg = template()
        said = slots.set_slots(cfg, slots.parse(TRUCK))
        n = 7
        self.assertEqual(len(said), n)
        self.assertEqual(cfg['filament_settings_id'],
                         ['Bambu PLA Basic @BBL X1C'] * 3 + ['Bambu PETG HF @BBL X1C', 'Bambu PLA Basic @BBL X1C',
                                                             'Bambu PLA Matte @BBL X1C', 'Generic PLA'])
        self.assertEqual(cfg['filament_colour'], [c for _, c in slots.parse(TRUCK)])
        self.assertEqual(cfg['filament_ids'], ['GFA00'] * 3 + ['GFG02', 'GFA00', 'GFA01', 'GFL99'])
        self.assertEqual(cfg['filament_type'][::len(cfg['filament_type']) // n], ['PLA'] * 3 + ['PETG'] + ['PLA'] * 3)
        self.assertEqual(len(cfg['different_settings_to_system']), n + 2)
        if 'inherits_group' in cfg:
            self.assertEqual(len(cfg['inherits_group']), n + 2)
        self.assertEqual(settings_3mf.custom_presets(cfg), [])
        self.assertEqual(len(cfg['flush_volumes_matrix']), n * n)
        self.assertEqual(cfg['flush_volumes_matrix'], slots.purge_table(cfg))
        w = len(cfg['filament_self_index']) // n
        self.assertEqual(cfg['filament_self_index'][::w], [str(i + 1) for i in range(n)])
        before = template()
        for k, v in cfg.items():
            if isinstance(v, list) and len(before.get(k) or []) % 2 == 0 and k in slots.per_slot(before, 2):
                self.assertEqual(len(v) * 2, len(before[k]) * n, k)
        # A preset the template doesn't hold takes its own values: PLA Matte's cost, Generic PLA's.
        self.assertEqual(cfg['filament_cost'][5], settings_3mf.preset('filament', 'Bambu PLA Matte @BBL X1C')['filament_cost'][0])

    def test_a_slot_on_the_same_preset_keeps_what_the_person_changed(self):
        cfg = template()
        w = len(cfg['nozzle_temperature']) // 2
        cfg['nozzle_temperature'][:w] = ['230'] * w
        cfg['different_settings_to_system'][1] = 'nozzle_temperature'
        slots.set_slots(cfg, slots.parse('PETG HF=#FFFFFF,PLA Basic=#000000,PLA Matte=#00AE42'))
        self.assertEqual(cfg['different_settings_to_system'][1:4], ['', 'nozzle_temperature', ''])
        self.assertEqual(cfg['nozzle_temperature'][w:2 * w], ['230'] * w)
        # PLA Matte started from the same slot, but it is its preset as installed.
        matte = settings_3mf.preset('filament', 'Bambu PLA Matte @BBL X1C')['nozzle_temperature']
        self.assertEqual(cfg['nozzle_temperature'][2 * w:3 * w], slots.expand(matte, w))

    def test_a_filament_the_slicer_has_not_is_refused(self):
        with self.assertRaises(SystemExit) as e:
            slots.set_slots(template(), slots.parse('PLA Nonsense=#FF0000'))
        self.assertIn('PLA Nonsense', str(e.exception.code))

    def test_settings_made_to_break_give_words_not_a_traceback(self):
        for key, value in [('filament_type', 7), ('filament_settings_id', [None, 3]), ('nozzle_volume', 'x'),
                           ('different_settings_to_system', 'x'), ('filament_colour', None), ('filament_cost', {})]:
            cfg = template()
            cfg[key] = value
            with self.subTest(key=key):
                try:
                    slots.set_slots(cfg, slots.parse('PLA Basic=#000000,PETG HF=#FFFFFF'))
                except SystemExit as e:
                    self.assertIsInstance(e.code, str)

    def test_a_new_colour_in_a_saved_project_gets_its_purges(self):
        cfg = template()
        changed = set_colour(cfg, 2, '#C12E1F')
        self.assertIn('flush_volumes_matrix', changed)
        self.assertEqual(cfg['flush_volumes_matrix'], slots.purge_table(cfg))
        self.assertNotEqual(cfg['flush_volumes_matrix'], template()['flush_volumes_matrix'])


@unittest.skipUnless(HAVE_PRESETS, "Bambu Studio's filament presets aren't installed")
class CommandLine(Case):

    def test_build_with_the_slots_the_parts_use(self):
        d = workdir('slots-build')
        stls = [write_stl(os.path.join(d, 'stl', '%s.stl' % p), box(20, 20, 10)) for p in 'abc']
        out = os.path.join(d, 'out.3mf')
        p = build(out, stls, extra=['--slots', 'PLA Basic=#C12E1F,PLA Basic=#000000,PETG HF=#D6EEFF,PLA Basic=#FFFFFF',
                                    '--filament', 'b=2', '--filament', 'c=3'])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn('filament 3: Bambu PETG HF @BBL X1C #D6EEFF', p.stdout)
        self.assertIn('no part prints in filament 4 yet', p.stdout)
        cfg = json.loads(zipfile.ZipFile(out).read('Metadata/project_settings.config'))
        self.assertEqual(cfg['filament_colour'], ['#C12E1F', '#000000', '#D6EEFF', '#FFFFFF'])
        self.assertEqual(settings_3mf.custom_presets(cfg), [])
        self.assertEqual(cfg['flush_volumes_matrix'], slots.purge_table(cfg))

    def test_too_few_filaments_points_at_slots(self):
        d = workdir('slots-few')
        stls = [write_stl(os.path.join(d, 'stl', '%s.stl' % p), box(20, 20, 10)) for p in 'ab']
        p = build(os.path.join(d, 'out.3mf'), stls, extra=['--filament', 'b=3'])
        self.assertNotEqual(p.returncode, 0)
        self.assertIn('--slots', p.stdout + p.stderr)
        self.assertFalse(os.path.exists(os.path.join(d, 'out.3mf')))

    def test_make_template_sets_its_filaments_from_the_presets(self):
        d = workdir('slots-template')
        out = os.path.join(d, 't.3mf')
        p = run([sys.executable, os.path.join(PRINT, 'make_template.py'), TEMPLATE, out,
                 '--slots', 'PLA Basic=#000000,PETG HF=#FFFFFF'])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(json.loads(zipfile.ZipFile(out).read('Metadata/project_settings.config')), template())

    def test_make_template_takes_other_slots_than_its_own(self):
        d = workdir('slots-template-other')
        out = os.path.join(d, 't.3mf')
        p = run([sys.executable, os.path.join(PRINT, 'make_template.py'), TEMPLATE, out,
                 '--slots', 'PETG HF=#D6EEFF,PLA Basic=#C12E1F,PLA Basic=#FFFFFF'])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        cfg = json.loads(zipfile.ZipFile(out).read('Metadata/project_settings.config'))
        self.assertEqual(cfg['filament_colour'], ['#D6EEFF', '#C12E1F', '#FFFFFF'])
        self.assertEqual([i.split(' @')[0] for i in cfg['filament_settings_id']],
                         ['Bambu PETG HF', 'Bambu PLA Basic', 'Bambu PLA Basic'])
        self.assertEqual(settings_3mf.custom_presets(cfg), [])
        self.assertEqual(cfg['flush_volumes_matrix'], slots.purge_table(cfg))
        self.assertNotEqual(cfg['flush_volumes_matrix'], template()['flush_volumes_matrix'])


    def test_a_colour_change_keeps_their_purges_between_other_slots(self):
        d = workdir('slots-own-purges')
        out = os.path.join(d, 't.3mf')
        p = run([sys.executable, os.path.join(PRINT, 'make_template.py'), TEMPLATE, out,
                 '--slots', 'PLA Basic=#FFFFFF,PLA Basic=#000000,PLA Basic=#C12E1F'])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        cfg = json.loads(zipfile.ZipFile(out).read('Metadata/project_settings.config'))
        cfg['flush_volumes_matrix'][1] = '400'                  # 1 to 2: their own value
        set_colour(cfg, 3, '#00FF00')
        table = slots.purge_table(cfg)
        self.assertEqual(cfg['flush_volumes_matrix'][1], '400')
        for k in (2, 5, 6, 7):                                  # 1 to 3, 2 to 3, 3 to 1, 3 to 2
            self.assertEqual(cfg['flush_volumes_matrix'][k], table[k])

if __name__ == '__main__':
    unittest.main()
