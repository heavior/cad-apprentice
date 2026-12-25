"""Group R (R1-R11) of 3dprinting/3mf-test-scenarios.md: ranges_3mf.py adds colour bands by height.

R1-R5 call the script's functions in this process and save copies under run/, so they run with
a slicer open. R6 starts the command line, which refuses while a slicer runs (slicer.py): then it
checks that refusal instead. R7 slices.

The base project: build_3mf.py from two test STLs, `tall` (a 20 x 20 x 40 box) and `small` (a 10 mm
cube), on the template's two filaments.
"""
import contextlib, io, json, os, re, shutil, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *  # noqa
sys.path.insert(0, PRINT)
import ranges_3mf as R
import slots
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

    def test_R8_from_elsewhere(self):
        """A project someone else made: a link where the update writes is never followed, and a zip
        missing a slicer's files stops with words, not a traceback."""
        path = self.copy('elsewhere')
        d = os.path.dirname(path)
        theirs = os.path.join(d, 'theirs.txt')
        with open(theirs, 'w') as f:
            f.write('mine')
        # A link named like a fixed temporary file, next to the project.
        os.symlink(theirs, path + '.tmp')
        order, files = read_3mf(path)
        save_3mf(path, order, files)
        with open(theirs) as f:
            self.assertEqual(f.read(), 'mine')
        self.assertFalse(os.path.islink(path))
        self.assertEqual(read_3mf(path)[1], files)
        self.assertEqual([n for n in os.listdir(d) if n.endswith('.tmp') and n != 'elsewhere.3mf.tmp'], [])
        # A backup name already taken by a link, even one to nothing, is skipped.
        backups = os.path.join(d, '.backups')
        for name in os.listdir(backups):
            os.remove(os.path.join(backups, name))
        import time
        now = time.time()
        for s in range(-1, 5):      # the second the backup is named for, whichever it turns out to be
            stamp = time.strftime('%Y%m%d-%H%M%S', time.localtime(now + s))
            os.symlink(os.path.join(d, 'gone.3mf'), os.path.join(backups, 'elsewhere-%s.3mf' % stamp))
        b = save_3mf(path, order, files)
        self.assertFalse(os.path.islink(b))
        self.assertFalse(os.path.exists(os.path.join(d, 'gone.3mf')))   # never copied through one
        # .backups itself a link: nothing is copied there and the project is left as it was.
        shutil.rmtree(backups)
        away = os.path.join(d, 'away')
        os.mkdir(away)
        os.symlink(away, backups)
        before = open(path, 'rb').read()
        with self.assertRaisesRegex(SystemExit, r"\.backups is a link, so the backup isn't made there"):
            save_3mf(path, order, files)
        self.assertEqual(os.listdir(away), [])
        self.assertEqual(open(path, 'rb').read(), before)
        os.remove(backups)                                  # a link to nothing gets the same words
        os.symlink(os.path.join(d, 'nowhere'), backups)
        with self.assertRaisesRegex(SystemExit, r"\.backups is a link, so the backup isn't made there"):
            save_3mf(path, order, files)
        self.assertFalse(os.path.lexists(os.path.join(d, 'nowhere')))
        os.remove(backups)                                  # a file by that name
        open(backups, 'w').close()
        with self.assertRaisesRegex(SystemExit, r"can't make the backup folder .*\.backups .*isn't changed"):
            save_3mf(path, order, files)
        os.remove(backups)
        self.assertEqual(open(path, 'rb').read(), before)
        # A zip with no model or settings.
        bare = os.path.join(d, 'bare.3mf')
        import zipfile
        with zipfile.ZipFile(bare, 'w') as z:
            z.writestr('3D/3dmodel.model', '<model/>')
        with self.assertRaisesRegex(SystemExit, r"bare.3mf is not a .3mf Bambu Studio wrote: it has no "
                                    r"Metadata/model_settings.config, Metadata/project_settings.config"):
            read_3mf(bare)

    def test_R9_made_to_break(self):
        """A .3mf made to break the tools: XML that never closes a tag (the patterns would take hours
        over it), markup hidden in a comment or a declaration, settings that aren't JSON, or files
        that read but lack what Bambu Studio writes. Each stops in seconds, with words, not a
        traceback, and the project is left byte for byte as it was."""
        import time, zipfile
        from unittest import mock
        import update_3mf as U

        def crafted(name, changes):
            path = self.copy('r9-' + name)
            with zipfile.ZipFile(path) as z:
                files = {n: z.read(n) for n in z.namelist()}
            for n, f in changes.items():
                files[n] = f(files[n].decode()).encode()
            with zipfile.ZipFile(path, 'w') as z:
                for n, data in files.items():
                    z.writestr(n, data)
            return path

        ms, ps, mm = 'Metadata/model_settings.config', 'Metadata/project_settings.config', '3D/3dmodel.model'
        refused = {
            'open-tags': ({ms: lambda t: t.replace('</config>', '<object id="1">' * 200000)},
                          r"model_settings.config isn't XML that reads"),
            'comment': ({ms: lambda t: t.replace('<config>', '<config><!-- <object id="1"> -->')},
                        r'model_settings.config holds a comment, a declaration or an instruction'),
            'entities': ({mm: lambda t: t.replace('<model', '<!DOCTYPE m [<!ENTITY a "aaaaaaaaaa">'
                                                  '<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">]><model', 1)},
                         r'3dmodel.model holds a comment, a declaration or an instruction'),
            'instruction': ({ms: lambda t: t.replace('<config>', '<config><?x <object id="1"> ?>')},
                            r'model_settings.config holds a comment'),
            'not-json': ({ps: lambda t: t[:-3]}, r"project_settings.config isn't JSON"),
            'json-list': ({ps: lambda t: '[%s]' % t}, r"project_settings.config isn't a JSON object"),
            'json-deep': ({ps: lambda t: '[' * 200000 + ']' * 200000}, r"project_settings.config isn't JSON"),
        }
        for name, (changes, says) in refused.items():
            with self.subTest(name):
                path = crafted(name, changes)
                sha = sha1(path)
                start = time.time()
                p = run([sys.executable, RANGES_PY, path], timeout=60)
                self.assertLess(time.time() - start, 30)
                self.assertNotEqual(p.returncode, 0)
                self.assertRegex(p.stderr, r'is not a \.3mf Bambu Studio wrote: its \S*' + says)
                self.assertNotIn('Traceback', p.stderr)
                self.assertEqual(sha1(path), sha)
        # Files that read, but lack what the tools look for.
        lacking = {
            'no-name': ({ms: lambda t: re.sub(r'<metadata key="name" value="[^"]*"/>', '', t)}, 'AttributeError'),
            'no-filaments': ({ps: lambda t: t.replace('"filament_settings_id"', '"x_filament_settings_id"')},
                             'KeyError'),     # update_3mf doesn't read the filaments
            'not-a-number': ({mm: lambda t: re.sub(r'transform="[^"]*"', 'transform="a b c"', t)}, 'ValueError'),
        }
        for name, (changes, kind) in lacking.items():
            with self.subTest(name):
                path = crafted(name, changes)
                sha = sha1(path)
                p = run([sys.executable, RANGES_PY, path], timeout=60)
                self.assertNotEqual(p.returncode, 0)
                self.assertRegex(p.stderr, r'is not a \.3mf Bambu Studio wrote \(%s: .*\), so it is left as is' % kind)
                self.assertNotIn('Traceback', p.stderr)
                with mock.patch.object(R, 'refuse_if_slicer_open'), \
                        mock.patch.object(sys, 'argv', [RANGES_PY, path, '--approved', 'test run', '--range', 'tall:10-15=2']), \
                        self.assertRaisesRegex(SystemExit, r'so it is left as is'):
                    R.main()
                if name == 'no-filaments':
                    continue
                stl = write_stl(os.path.join(os.path.dirname(path), 'stl', 'tall.stl'), box(20, 20, 30))
                with mock.patch.object(U, 'refuse_if_slicer_open'), \
                        mock.patch.object(sys, 'argv', [U.__file__, path, '--approved', 'test run', stl]), \
                        self.assertRaisesRegex(SystemExit, r'is not a \.3mf Bambu Studio wrote \(\w+: .*\), so it is left as is'):
                    U.main()
                self.assertEqual(sha1(path), sha)
        # A FIFO named like a project holds no tool.
        if hasattr(os, 'mkfifo'):
            fifo = os.path.join(workdir('ranges-r9-fifo'), 'fifo.3mf')
            os.mkfifo(fifo)
            p = run([sys.executable, RANGES_PY, fifo], timeout=60)
            self.assertNotEqual(p.returncode, 0)
            self.assertIn("isn't a file, so it isn't a .3mf", p.stderr)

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
        # The purge table is worked out again for the new colours, as Bambu Studio does.
        self.assertEqual(cfg['flush_volumes_matrix'], slots.purge_table(cfg))
        self.assertNotEqual(cfg['flush_volumes_matrix'], old['flush_volumes_matrix'])
        # Only slot 2's filament settings, the two colours and their purges change: the bed, the
        # process and the printer stay (printable_area was once copied as a filament setting, which
        # broke the bed).
        for k, v in old.items():
            if k == 'different_settings_to_system' or k in ('filament_colour', 'filament_multi_colour', 'flush_volumes_matrix'):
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

    def test_R10_layer_height(self):
        """A range's layer height wins over the part's, so a new band takes the part's own, and a band
        in the place of an old one keeps what was set there."""
        files = dict(read_3mf(self.base)[1])
        ms = files['Metadata/model_settings.config']
        oid = R.objects(files)[0][0]
        head = '<object id="%s">\n' % oid
        self.assertIn(head, ms)
        files['Metadata/model_settings.config'] = ms.replace(head, head + '    <metadata key="layer_height" value="0.12"/>\n', 1)
        layers = lambda: [(a, b, o['extruder'], o['layer_height'], o.get('wall_loops')) for a, b, o in R.read_ranges(files[R.RANGES])[1]]
        R.change(files, args(ranges={'tall': [(10, 15, 2)], 'small': [(2, 4, 2)]}))
        self.assertEqual(layers(), [(10, 15, '2', '0.12', None)])
        project = json.loads(files['Metadata/project_settings.config'])['layer_height']
        self.assertEqual(R.read_ranges(files[R.RANGES])[2][0][2]['layer_height'], project)
        files[R.RANGES] = R.write_ranges({1: [(10, 15, {'extruder': '2', 'layer_height': '0.08', 'wall_loops': '4'})]})
        R.change(files, args(ranges={'tall': [(10, 15, 1), (20, 25, 2)]}))
        self.assertEqual(layers(), [(10, 15, '1', '0.08', '4'), (20, 25, '2', '0.12', None)])
        # A band moved or made a little taller still takes the old one's place; one that only touches it, or is
        # much larger, doesn't. Of two old ones, the one that holds more of it counts.
        old = {1: [(10, 14, {'extruder': '2', 'layer_height': '0.08'}), (14, 20, {'extruder': '2', 'layer_height': '0.16'})]}
        for new, height in (((9.5, 13.5), '0.08'), ((12, 18), '0.16'), ((8, 12), '0.08'), ((7, 11), '0.12'),
                            ((20, 24), '0.12'), ((0, 40), '0.12'), ((11, 13), '0.08')):
            with self.subTest(new):
                files[R.RANGES] = R.write_ranges(old)
                R.change(files, args(ranges={'tall': [(*new, 1)]}))
                self.assertEqual([x[3] for x in layers()], [height])
        # Other settings that go with an old band are named, and only when no new band has them.
        for new, own, said in (((10, 15), '0.08', None), ((10, 15), '0.080', None), ((0, 25), '0.08', 'layer_height 0.08, wall_loops 4'), ((0, 25), '0.12', 'wall_loops 4')):
            files[R.RANGES] = R.write_ranges({1: [(10, 15, {'extruder': '2', 'layer_height': own, 'wall_loops': '4'})]})
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                R.change(files, args(ranges={'tall': [(*new, 1)]}))
            m = re.search('the old 10-15 mm are not in the new ranges: (.*)', out.getvalue())
            self.assertEqual(m and m.group(1), said, out.getvalue())
        # The part's own height written another way is still its own.
        files[R.RANGES] = R.write_ranges({1: [(10, 15, {'extruder': '2', 'layer_height': '0.120'})]})
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            R.change(files, args(ranges={'tall': [(0, 25, 1)]}))
        self.assertNotIn('not in the new ranges', out.getvalue())

    def test_R11_checked_before_saving(self):
        """check() finds a band that isn't as asked: another height, or another layer height."""
        files = dict(read_3mf(self.base)[1])
        orig = dict(files)
        want = R.change(files, args(ranges={'tall': [(10, 15, 2)]}))
        self.assertEqual(R.check(files, orig, want), [])
        good = files[R.RANGES]
        for bad in (good.replace('max_z="15"', 'max_z="16"'), re.sub(r'(opt_key="layer_height">)[^<]*', r'\g<1>0.3', good)):
            self.assertNotEqual(bad, good)
            files[R.RANGES] = bad
            self.assertTrue(R.check(files, orig, want))

    def test_R6_command_line(self):
        """The command line: no --approved stops it; with a slicer open it refuses; else it saves
        with a backup. The file is byte for byte the same after every refusal."""
        path = self.copy('r6')
        sha = sha1(path)
        p = run([sys.executable, RANGES_PY, path, '--range', 'tall:10-15=2'])
        self.assertNotEqual(p.returncode, 0)
        self.assertIn('--approved', p.stdout + p.stderr)
        self.assertEqual(sha1(path), sha)
        p = run([sys.executable, RANGES_PY, path, '--approved', 'test run', '--filament', '2=%s:like=1' % PINK,
                 '--range', 'tall:10-15=2'])
        if slicer_busy():
            self.assertNotEqual(p.returncode, 0)
            self.assertIn("is running and may have", p.stdout + p.stderr)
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
