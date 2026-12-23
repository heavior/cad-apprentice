"""settings_3mf.py: a print setting written into a .3mf is also marked changed from the preset
(different_settings_to_system), or Bambu Studio puts the preset's value back when it opens the file.

The functions run in this process on a copy, so they run with a slicer open; the command line
refuses while one runs.
"""
import contextlib, io, json, os, shutil, sys, unittest, zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *  # noqa
sys.path.insert(0, PRINT)
import build_3mf as B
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

    def test_a_filament_named_setting_of_one_value_stays_one_value(self):
        # filament_map_mode holds one value for the whole project: a list of each filament's would be a
        # shape the slicer doesn't read, and check() would compare it against the same wrong shape.
        cfg = self.cfg()
        cfg['filament_map_mode'] = 'Auto'
        S.set_settings(cfg, [('filament_map_mode', 'Manual')])
        self.assertEqual(cfg['filament_map_mode'], 'Manual')
        self.assertIn('filament_map_mode', S.marks(cfg)[0])
        self.assertEqual(S.check(cfg, [('filament_map_mode', 'Manual')], None), [])

    def test_a_list_of_another_length_is_refused(self):
        # An empty list would wipe the bed outline, a short one drop filaments' values; both read back as asked.
        cfg = self.cfg()
        count = len(cfg['filament_settings_id'])
        before = json.dumps(cfg, sort_keys=True)
        for key, value in (('printable_area', []), ('nozzle_temperature', ['230'] * (len(cfg['nozzle_temperature']) + 1)),
                           ('brand_new_setting', [])):
            with self.subTest(key):
                with self.assertRaises(SystemExit) as e:
                    S.set_settings(cfg, [(key, value)])
                self.assertIn('Give one for each', str(e.exception))
                self.assertEqual(json.dumps(cfg, sort_keys=True), before)
        S.set_settings(cfg, [('nozzle_temperature', ['231'] * len(cfg['nozzle_temperature']))])
        self.assertTrue(all(v == '231' for v in cfg['nozzle_temperature']), count)

    def test_filament_with_no_filament_setting_is_refused(self):
        with self.assertRaises(SystemExit) as e:
            S.set_settings(self.cfg(), [('brim_width', '8')], filament=1)
        self.assertIn('none of brim_width is a filament setting', str(e.exception))

    def test_names_the_slicer_keeps_are_refused(self):
        for item, words in (('print_settings_id=x', "slicer's to keep"), ('different_settings_to_system=x', "slicer's to keep"),
                            ('a;b=1', 'no ";"'), ('brim width=1', 'no ";" or spaces')):
            with self.subTest(item):
                with self.assertRaises(SystemExit) as e:
                    S.parse([item])
                self.assertIn(words, str(e.exception))
        with self.assertRaises(SystemExit) as e:
            S.parse(['brim_width=5', 'brim_width=6'])
        self.assertIn('given twice', str(e.exception))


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

class CommandLine(Case):
    """main(): the person's words, the slicer check, the backup, the read-back and what to expect."""

    def setUp(self):
        d = workdir('settings-cli')
        self.path = os.path.join(d, 'p.3mf')
        shutil.copy(Settings.base, self.path)
        self.original = open(self.path, 'rb').read()

    @classmethod
    def setUpClass(cls):
        if not hasattr(Settings, 'base'):
            Settings.setUpClass()

    def run_main(self, *args, open_slicer=False):
        out = []
        refuse = (lambda p: sys.exit('a slicer is open')) if open_slicer else (lambda p: None)
        with mock.patch.object(sys, 'argv', ['settings_3mf.py', self.path] + list(args)), \
                mock.patch.object(S, 'refuse_if_slicer_open', refuse), \
                mock.patch('builtins.print', lambda *a, **k: out.append(' '.join(map(str, a)))):
            try:
                S.main()
                code = 0
            except SystemExit as e:
                code = e.code
        return code, '\n'.join(out)

    def test_a_change_is_saved_backed_up_read_back_and_listed(self):
        code, out = self.run_main('--approved', 'Looks good', 'brim_width=7')
        self.assertEqual(code, 0, out)
        self.assertIn('approved: Looks good', out)
        self.assertIn('every value and mark read back', out)
        self.assertIn('brim_width = 7', out)
        self.assertEqual(json.loads(read_3mf(self.path)[1][S.SETTINGS])['brim_width'], '7')
        backups = os.listdir(os.path.join(os.path.dirname(self.path), '.backups'))
        self.assertEqual(len(backups), 1)
        code, listed = self.run_main()
        self.assertEqual(code, 0)
        self.assertIn('brim_width = "7"', listed)

    def test_without_the_persons_words_nothing_changes(self):
        code, out = self.run_main('brim_width=7')
        self.assertIn('no --approved', str(code))
        self.assertEqual(open(self.path, 'rb').read(), self.original)

    def test_with_a_slicer_open_nothing_changes(self):
        code, out = self.run_main('--approved', 'ok', 'brim_width=7', open_slicer=True)
        self.assertEqual(code, 'a slicer is open')
        self.assertEqual(open(self.path, 'rb').read(), self.original)

    def test_a_save_that_does_not_read_back_says_so(self):
        # The file saved holds the old settings: the read-back must catch it and name the backup.
        def save_old(path, order, files, custom=''):
            return save_3mf(path, order, dict(files, **{S.SETTINGS: read_3mf(path)[1][S.SETTINGS]}), custom)
        with mock.patch.object(S, 'save_3mf', save_old):
            code, out = self.run_main('--approved', 'ok', 'brim_width=7')
        self.assertIn('saved, but reading it back', str(code))
        self.assertIn('.backups', str(code))


TPU = 'Bambu TPU for AMS @BBL X1C'


def off_preset(cfg, n=1):
    """Filament n named Bambu PLA Basic but built on TPU, with TPU's type and its own start G-code."""
    count = len(cfg['filament_settings_id'])
    cfg['inherits_group'] = [''] * (count + 2)
    cfg['inherits_group'][n] = TPU
    w = len(cfg['filament_type']) // count
    cfg['filament_type'][(n - 1) * w:n * w] = ['TPU-AMS'] * w
    w = len(cfg['filament_start_gcode']) // count
    cfg['filament_start_gcode'][(n - 1) * w:n * w] = ['; my own start\n'] * w
    m = S.marks(cfg)
    m[n] |= {'filament_start_gcode', 'filament_type'}
    cfg[S.MARKS] = [';'.join(sorted(x)) for x in m]
    return cfg


class Presets(Case):
    """Rule BAMBU-19: the kit adds no G-code and no filament other than the slicer's own presets
    unless the person asks for it, and keeps the ones their project already has. custom_presets
    finds them, every writer refuses to add them, --standard puts the presets back."""

    @classmethod
    def setUpClass(cls):
        if not hasattr(Settings, 'base'):
            Settings.setUpClass()
        cls.base = Settings.base

    def cfg(self):
        return json.loads(read_3mf(self.base)[1][S.SETTINGS])

    def custom_copy(self, name):
        path = os.path.join(workdir('presets-' + name), 'custom.3mf')
        order, files = read_3mf(self.base)
        files[S.SETTINGS] = json.dumps(off_preset(self.cfg()), indent=4).encode()
        with zipfile.ZipFile(path, 'w') as z:
            for f in order:
                z.writestr(f, files[f])
        return path

    def test_the_template_is_on_the_presets(self):
        self.assertEqual(S.custom_presets(self.cfg()), [])
        with open(TEMPLATE + '/Metadata/project_settings.config') as f:
            self.assertEqual(S.custom_presets(json.load(f)), [])

    def test_a_filament_built_on_another_preset_and_its_gcode_are_found(self):
        found = S.custom_presets(off_preset(self.cfg()))
        self.assertEqual(len(found), 1, found)
        self.assertIn('filament 1', found[0])
        self.assertIn(TPU, found[0])
        self.assertIn('filament_start_gcode', found[0])

    def test_printer_gcode_marked_is_found(self):
        cfg = self.cfg()
        m = S.marks(cfg)
        m[-1].add('machine_start_gcode')
        cfg[S.MARKS] = [';'.join(sorted(x)) for x in m]
        found = S.custom_presets(cfg)
        self.assertTrue(len(found) == 1 and found[0].startswith('printer') and 'machine_start_gcode' in found[0], found)

    def test_standard_puts_the_preset_back_and_keeps_the_slot(self):
        if S.preset('filament', 'Bambu PLA Basic @BBL X1C') is None:
            return self.skip_part("Bambu Studio's profiles aren't installed")
        cfg = off_preset(self.cfg())
        colour, ids = list(cfg['filament_colour']), list(cfg['filament_settings_id'])
        said = S.standard(cfg)
        self.assertTrue(any(l.startswith('filament 1') for l in said), said)
        self.assertEqual(S.custom_presets(cfg), [])
        w = len(cfg['filament_type']) // len(ids)
        self.assertEqual(set(cfg['filament_type'][:w]), {'PLA'})
        self.assertNotIn('my own start', cfg['filament_start_gcode'][0])
        self.assertEqual(S.marks(cfg)[1], set())
        self.assertEqual(cfg['inherits_group'][1], '')
        self.assertEqual(cfg['filament_colour'], colour)
        self.assertEqual(cfg['filament_settings_id'], ids)

    def test_standard_puts_the_filament_id_back(self):
        if S.preset('filament', 'Bambu PLA Basic @BBL X1C') is None:
            return self.skip_part("Bambu Studio's profiles aren't installed")
        cfg = off_preset(self.cfg())
        cfg['filament_ids'][0] = 'GFU02'                    # TPU's, from the preset it was built on
        S.standard(cfg)
        self.assertEqual(cfg['filament_ids'][0], 'GFA00')   # PLA Basic's

    def test_standard_puts_the_printers_gcode_back(self):
        name = self.cfg()['printer_settings_id']
        p = S.preset('machine', name)
        if p is None:
            return self.skip_part("Bambu Studio's profiles aren't installed")
        cfg = self.cfg()
        cfg['machine_start_gcode'] = 'G28 ; mine'
        m = S.marks(cfg)
        m[-1].add('machine_start_gcode')
        cfg[S.MARKS] = [';'.join(sorted(x)) for x in m]
        said = S.standard(cfg)
        self.assertTrue(any(l.startswith('printer') for l in said), said)
        self.assertEqual(cfg['machine_start_gcode'], p['machine_start_gcode'])
        # The printer's own G-code, from its include file, not the generic one it inherits.
        self.assertNotIn('G28', p['machine_start_gcode'].split('\n')[0])
        self.assertTrue(p['machine_start_gcode'].startswith(';'), p['machine_start_gcode'][:80])
        self.assertEqual(S.custom_presets(cfg), [])

    def test_standard_keeps_the_projects_own_names_and_clears_gcode_the_preset_lacks(self):
        name = self.cfg()['printer_settings_id']
        p = S.preset('machine', name)
        if p is None:
            return self.skip_part("Bambu Studio's profiles aren't installed")
        cfg = self.cfg()
        n = len(cfg['filament_settings_id'])
        # The whole printer preset put back: its chain's own name for itself is not the project's.
        groups = cfg.get('inherits_group')
        cfg['inherits_group'] = (groups if isinstance(groups, list) and len(groups) == n + 2 else [''] * (n + 2))[:]
        cfg['inherits_group'][-1] = name + ' (an older one)'
        # A G-code the person set where the preset has none.
        key = next((k for k in cfg if k.endswith('_gcode') and k not in p and isinstance(cfg[k], str)), None)
        if key:
            cfg[key] = 'G4 ; mine'
            m = S.marks(cfg)
            m[-1].add(key)
            cfg[S.MARKS] = [';'.join(sorted(x)) for x in m]
        # A printer list of its own length, and a marked G-code with no value at all.
        cfg['upward_compatible_machine'] = ['x']
        other = next((k for k in cfg if k.endswith('_gcode') and k not in p and k != key
                      and S.kind(k, cfg) == 'printer'), None)
        if other:
            cfg[other] = None
            m = S.marks(cfg)
            m[-1].add(other)
            cfg[S.MARKS] = [';'.join(sorted(x)) for x in m]
        before = {k: cfg[k] for k in S.OWN_KEYS if k in cfg and k != S.MARKS and k != 'inherits_group'}
        said = S.standard(cfg)
        self.assertEqual({k: cfg[k] for k in before}, before)
        self.assertEqual(cfg['printer_settings_id'], name)
        self.assertNotIn('not copied', ' '.join(said), said)
        if 'upward_compatible_machine' in p:
            self.assertEqual(cfg['upward_compatible_machine'], p['upward_compatible_machine'])
        for k in (key, other):
            if k:
                self.assertEqual(cfg[k], '')
                self.assertNotIn(k, S.marks(cfg)[-1])

    def test_standard_keeps_marks_on_what_it_did_not_copy(self):
        name = self.cfg()['printer_settings_id']
        if S.preset('machine', name) is None:
            return self.skip_part("Bambu Studio's profiles aren't installed")
        cfg = self.cfg()
        n = len(cfg['filament_settings_id'])
        cfg['inherits_group'] = [''] * (n + 2)
        cfg['inherits_group'][-1] = name + ' (an older one)'
        # Printer: a list made a number is not copied and stays marked. A filament's G-code and a
        # process G-code marked there are left alone, and lose the mark.
        cfg['upward_compatible_machine'] = 5
        own = ['f%d own' % j for j in range(n)]
        cfg['filament_start_gcode'] = own[:]
        m = S.marks(cfg)
        cfg['printing_by_object_gcode'] = 'G4 ; mine'
        m[-1] |= {'upward_compatible_machine', 'filament_start_gcode', 'printing_by_object_gcode'}
        # Filament 1: the printer's G-code marked there has no place in a filament and goes.
        m[1].add('machine_start_gcode')
        cfg[S.MARKS] = [';'.join(sorted(x)) for x in m]
        S.standard(cfg)
        m = S.marks(cfg)
        self.assertEqual(cfg['upward_compatible_machine'], 5)
        self.assertEqual(cfg['filament_start_gcode'], own)
        self.assertEqual(cfg['printing_by_object_gcode'], 'G4 ; mine')
        self.assertIn('upward_compatible_machine', m[-1])
        self.assertFalse({'filament_start_gcode', 'printing_by_object_gcode'} & m[-1], m[-1])
        self.assertNotIn('machine_start_gcode', m[1])

    def test_a_preset_takes_its_include_files_under_its_own_keys(self):
        f = S.preset('filament', 'Bambu PLA Basic @BBL X1C')
        if f is None:
            return self.skip_part("Bambu Studio's profiles aren't installed")
        tpl = self.cfg()
        slot = tpl['filament_settings_id'].index('Bambu PLA Basic @BBL X1C') if 'Bambu PLA Basic @BBL X1C' in tpl['filament_settings_id'] else None
        self.assertEqual(f['filament_flow_ratio'][0], '0.98')      # its own, over its include's 0.95
        if slot is not None and 'filament_preheat_temperature_delta' in tpl:
            w = len(tpl['filament_preheat_temperature_delta']) // len(tpl['filament_settings_id'])
            self.assertEqual(f['filament_preheat_temperature_delta'][:1],
                             tpl['filament_preheat_temperature_delta'][slot * w:slot * w + 1])

    def save(self, path, change):
        """What save_3mf prints after change(cfg) on the project's settings; its SystemExit gets out."""
        order, files = read_3mf(path)
        cfg = json.loads(files[S.SETTINGS])
        change(cfg)
        files[S.SETTINGS] = json.dumps(cfg, indent=4)
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            save_3mf(path, order, files)
        return said.getvalue()

    def test_what_the_project_already_has_is_kept(self):
        path = self.custom_copy('kept')
        found = S.custom_presets(json.loads(read_3mf(path)[1][S.SETTINGS]))
        said = self.save(path, lambda cfg: None)
        self.assertIn('kept as the project had them', said)
        self.assertIn(found[0], said)
        self.assertEqual(S.custom_presets(json.loads(read_3mf(path)[1][S.SETTINGS])), found)

    def test_other_gcode_than_the_projects_is_refused(self):
        path = self.custom_copy('other')
        before = open(path, 'rb').read()
        def change(cfg):
            cfg['filament_start_gcode'][0] = '; not theirs'
        with self.assertRaises(SystemExit) as e:
            self.save(path, change)
        self.assertIn('BAMBU-19', str(e.exception.code))
        self.assertEqual(open(path, 'rb').read(), before)

    def test_one_more_custom_preset_beside_theirs_is_refused(self):
        path = self.custom_copy('more')
        def change(cfg):
            m = S.marks(cfg)
            m[-1].add('machine_start_gcode')
            cfg[S.MARKS] = [';'.join(sorted(x)) for x in m]
        with self.assertRaises(SystemExit) as e:
            self.save(path, change)
        self.assertIn('machine_start_gcode', str(e.exception.code))
        self.assertNotIn(TPU, str(e.exception.code))

    def test_their_filament_in_another_slot_is_not_new(self):
        cfg = off_preset(self.cfg())
        ids = cfg['filament_settings_id']
        if len(ids) < 2:
            return self.skip_part('one filament only')
        two = off_preset(json.loads(json.dumps(cfg)), 2)
        two['filament_settings_id'][1] = ids[0]
        two['inherits_group'][1] = TPU
        self.assertEqual(B.added_custom(two, cfg)[0], [])
        self.assertEqual(len(B.added_custom(two, None)[0]), 2)

    def test_adding_custom_presets_needs_the_persons_words(self):
        path = os.path.join(workdir('presets-save'), 'plain.3mf')
        shutil.copy(self.base, path)
        before = open(path, 'rb').read()
        order, files = read_3mf(path)
        files[S.SETTINGS] = json.dumps(off_preset(self.cfg()), indent=4)
        with mock.patch('builtins.print'):
            with self.assertRaises(SystemExit) as e:
                save_3mf(path, order, files)
            self.assertIn('BAMBU-19', str(e.exception.code))
            self.assertEqual(open(path, 'rb').read(), before)
            save_3mf(path, order, files, 'the person asked for their own start G-code')
        self.assertEqual(S.custom_presets(json.loads(read_3mf(path)[1][S.SETTINGS]))[0][:10], 'filament 1')

    def test_build_from_custom_settings_is_refused_unless_asked(self):
        path = self.custom_copy('build')
        d = os.path.dirname(path)
        stl = write_stl(os.path.join(d, 'stl', 'a.stl'), box(10, 10, 5))
        out = os.path.join(d, 'out.3mf')
        r = build(out, [stl], settings_from=path)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('BAMBU-19', r.stdout + r.stderr)
        self.assertFalse(os.path.exists(out))
        r = build(out, [stl], settings_from=path, extra=['--custom-approved', 'keep my TPU slot'])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('custom presets kept', r.stdout)

    def test_a_template_from_custom_settings_is_refused(self):
        path = self.custom_copy('template')
        out = os.path.join(os.path.dirname(path), 'template.3mf')
        r = run([sys.executable, os.path.join(PRINT, 'make_template.py'), path, out])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('BAMBU-19', r.stdout + r.stderr)
        self.assertFalse(os.path.exists(out))

    def test_a_gcode_setting_needs_the_persons_words_for_it(self):
        path = self.custom_copy('cli')
        shutil.copy(self.base, path)
        c = CommandLine('run_main')
        c.path = path
        code, out = c.run_main('--approved', 'ok', 'machine_end_gcode=; mine')
        self.assertIn('BAMBU-19', str(code))
        code, out = c.run_main('--approved', 'ok', '--custom-approved', 'use my end G-code',
                               'machine_end_gcode=; mine')
        self.assertEqual(code, 0, out)


if __name__ == '__main__':
    unittest.main()
