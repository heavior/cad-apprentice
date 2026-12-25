"""Group B of 3dprinting/3mf-test-scenarios.md: build_3mf.py builds a project from STLs.

Run: TMPDIR=3dprinting/tests/run/tmp/ python3 -m unittest test_build_3mf   (from this folder)
or all groups through run_tests.py.
"""
import json, os, re, shutil, subprocess, sys, zipfile
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *  # noqa
import summary as S

AXIS = {'x': 0, 'y': 1, 'z': 2}


def face_area(tris, face):
    """Area of the STL's triangles lying on the named outer face (-z = the bottom as drawn)."""
    k = AXIS[face[1]]
    pts = [p for t in tris for p in t]
    v = min(p[k] for p in pts) if face[0] == '-' else max(p[k] for p in pts)
    return sum(S.tri_area(*t) for t in tris if all(abs(p[k] - v) < 1e-4 for p in t))


def zip_problems(path):
    """§ 2 check 7: the zip reads, and every file its content types and _rels name is in it."""
    z = zipfile.ZipFile(path)
    bad = z.testzip()
    if bad:
        return ['bad CRC in %s' % bad]
    names = set(z.namelist())
    out = []
    ct = ET.fromstring(z.read('[Content_Types].xml'))
    for el in ct:
        if el.tag.endswith('Override') and el.get('PartName', '').lstrip('/') not in names:
            out.append('content types name a missing %s' % el.get('PartName'))
    for n in names:
        if n.endswith('.rels'):
            for el in ET.fromstring(z.read(n)):
                t = el.get('Target', '')
                if t.startswith('/'):
                    t = t[1:]
                else:  # relative to the folder that holds _rels
                    t = os.path.normpath(os.path.join(os.path.dirname(os.path.dirname(n)), t))
                if t not in names:
                    out.append('%s names a missing %s' % (n, el.get('Target')))
    return out


def check_build(case, out, stls, down=None, ref=TEMPLATE_3MF, stdout='', do_slice=True, name='out'):
    """Every check of § 2 (9, the project files, runs once around the whole night). Returns notes."""
    down = down or {}
    case.assertTrue(os.path.exists(out), 'no output file %s' % out)
    case.assertEqual(zip_problems(out), [])  # 7
    p = S.Project(out)
    s = p.summary()
    bw, bh = s['bed']
    ref_settings = zipfile.ZipFile(ref).read('Metadata/project_settings.config')
    case.assertEqual(p.raw['Metadata/project_settings.config'], ref_settings, 'settings not copied byte for byte')  # 4
    parts = [os.path.splitext(os.path.basename(x))[0] for x in stls]
    case.assertEqual([pl['name'] for pl in s['plates']], parts, 'plates not one per part, in order')  # 1
    case.assertEqual([pl['id'] for pl in s['plates']], list(range(1, len(parts) + 1)))
    n = len(parts)
    big = []
    for k, (pl, part, stl) in enumerate(zip(s['plates'], parts, stls)):
        case.assertEqual(len(pl['instances']), 1, 'plate %d holds %d objects' % (k + 1, len(pl['instances'])))
        oid = pl['instances'][0][0]
        o = s['objects'][oid]
        case.assertEqual(o['name'], part)  # 6
        case.assertNotIn('.stl', o['name'])
        case.assertEqual(o['extruder'], '1')  # 5
        for prt in o['parts']:
            case.assertEqual(prt['meta'].get('extruder', '1'), '1')
        case.assertEqual(len(o['items']), 1)
        w = o['items'][0]['world']
        # 3: the mesh kept, turned if --down was given
        tris = S.read_stl(stl)
        st = S.stats(tris)
        face = down.get(part, '-z')
        k_up = AXIS[face[1]]
        exp_plane = sorted(st['size'][j] for j in range(3) if j != k_up)
        case.assertAlmostEqual(w['size'][2], st['size'][k_up], delta=0.01, msg='%s height' % part)
        for a, b in zip(sorted(w['size'][:2]), exp_plane):
            case.assertAlmostEqual(a, b, delta=0.01, msg='%s footprint %s vs %s' % (part, w['size'][:2], exp_plane))
        case.assertAlmostEqual(w['volume'], st['volume'], delta=abs(st['volume']) * 0.001, msg='%s volume' % part)
        fa = face_area(tris, face)
        case.assertAlmostEqual(w['area_low'], fa, delta=max(0.01, fa * 0.001), msg='%s: face %s is not the one down' % (part, face))
        # 2: centred on its own plate, on the plate, inside the bed or warned
        ox, oy = S.plate_origin(k, n, bw, bh)
        case.assertAlmostEqual(w['centre'][0], ox + bw / 2, delta=0.01, msg='%s x centre' % part)
        case.assertAlmostEqual(w['centre'][1], oy + bh / 2, delta=0.01, msg='%s y centre' % part)
        case.assertAlmostEqual(w['lowest'], 0, delta=0.01, msg='%s lowest point' % part)
        if w['size'][0] > bw or w['size'][1] > bh:
            big.append(part)
            case.assertIn('WARNING: %s' % part, stdout)
        else:
            case.assertGreaterEqual(w['min'][0], ox - 0.01)
            case.assertGreaterEqual(w['min'][1], oy - 0.01)
            case.assertLessEqual(w['max'][0], ox + bw + 0.01)
            case.assertLessEqual(w['max'][1], oy + bh + 0.01)
    notes = ['%d plates, checks 1-7 pass' % n]
    if do_slice and not big:
        notes.append(case.assertSlices(out, name))  # 8
    elif big:
        notes.append('not sliced: %s bigger than the bed' % ', '.join(big))
    return notes


def stl_set(folder, shapes, ascii_names=()):
    """Write {name: triangles} as STLs into folder; returns the paths in order."""
    return [write_stl(os.path.join(folder, n + '.stl'), t, ascii=n in ascii_names) for n, t in shapes]


def build_with(out, stls, down=None, settings_from=None, tmp=None, raw_down=(), extra=()):
    """build_3mf.py in its own TMPDIR, so a test can see it leaves nothing there."""
    args = [out, '--approved', 'test run'] + list(stls) + list(extra)
    for part, face in (down or {}).items():
        args += ['--down', '%s=%s' % (part, face)]
    for d in raw_down:
        args += ['--down', d]
    if settings_from:
        args += ['--settings-from', settings_from]
    e = env()
    if tmp:
        e['TMPDIR'] = tmp + '/'
    return subprocess.run([sys.executable, os.path.join(PRINT, 'build_3mf.py')] + args, capture_output=True, text=True, env=e, timeout=600, cwd=RUN)


def leftovers(tmp):
    """Files left in a test's TMPDIR."""
    return sorted(os.listdir(tmp))


class B(Case):

    # ---------- the gaps, first (plan § 4 step 2) ----------

    def gap_setup(self, name):
        d = workdir(name)
        tmp = os.path.join(d, 'tmp')
        os.makedirs(tmp)
        return d, tmp

    def assertCleanError(self, r, out, tmp, words=()):
        msg = (r.stdout + r.stderr).strip()
        self.assertNotEqual(r.returncode, 0, 'no error: ' + msg)
        self.assertNotIn('Traceback', r.stderr, 'a Python traceback, not a clear error: ' + r.stderr[-600:])
        for w in words:
            self.assertIn(w, msg)
        self.assertFalse(os.path.exists(out), 'an output file was written')
        self.assertEqual(leftovers(tmp), [], 'temp files left behind')
        return msg.splitlines()[-1]

    def test_B21_not_approved(self):
        d, tmp = self.gap_setup('b21')
        stls = stl_set(d, [('cube', box(20, 20, 20))])
        out = os.path.join(d, 'out.3mf')
        for extra in ([], ['--approved', ' ']):
            with self.subTest(approved=extra):
                e = env()
                e['TMPDIR'] = tmp + '/'
                r = subprocess.run([sys.executable, os.path.join(PRINT, 'build_3mf.py'), out] + stls + extra,
                                   capture_output=True, text=True, env=e, timeout=600, cwd=RUN)
                last = self.assertCleanError(r, out, tmp, words=['--approved'])
        self.note('error: ' + last)

    def test_B13_down_missing_part(self):
        d, tmp = self.gap_setup('b13')
        stls = stl_set(d, [('cube', box(20, 20, 20))])
        out = os.path.join(d, 'out.3mf')
        r = build_with(out, stls, down={'ghost': '-y'}, tmp=tmp)
        last = self.assertCleanError(r, out, tmp, words=['ghost'])
        self.note('error: ' + last)

    def test_B14_down_bad_face(self):
        d, tmp = self.gap_setup('b14')
        stls = stl_set(d, [('cube', box(20, 20, 20))])
        out = os.path.join(d, 'out.3mf')
        lines = []
        for raw in ('cube=-q', 'cube'):
            with self.subTest(down=raw):
                r = build_with(out, stls, raw_down=[raw], tmp=tmp)
                lines.append(self.assertCleanError(r, out, tmp, words=FACES))
        self.note('errors: ' + ' / '.join(lines))

    def test_B15_same_name_two_folders(self):
        d, tmp = self.gap_setup('b15')
        a = write_stl(os.path.join(d, 'a', 'part.stl'), box(20, 20, 20))
        b = write_stl(os.path.join(d, 'b', 'part.stl'), box(30, 10, 5))
        out = os.path.join(d, 'out.3mf')
        r = build_with(out, [a, b], tmp=tmp)
        last = self.assertCleanError(r, out, tmp, words=['part.stl'])
        self.note('error: ' + last)

    def test_B16_bad_stl(self):
        d, tmp = self.gap_setup('b16')
        empty = os.path.join(d, 'empty.stl')
        open(empty, 'w').close()
        out = os.path.join(d, 'out.3mf')
        lines = []
        for stls, words in (([empty], ['empty.stl', 'no triangles']), ([os.path.join(d, 'gone.stl')], ['gone.stl', 'no such file'])):
            with self.subTest(stls=stls):
                r = build_with(out, stls, tmp=tmp)
                lines.append(self.assertCleanError(r, out, tmp, words=words))
        # An open mesh: the script doesn't repair meshes, so it builds.
        opened = write_stl(os.path.join(d, 'open.stl'), open_cube())
        out2 = os.path.join(d, 'open.3mf')
        r2 = build_with(out2, [opened], tmp=tmp)
        self.assertNotIn('Traceback', r2.stderr)
        self.assertEqual(r2.returncode, 0, r2.stderr[-800:])
        self.assertEqual(leftovers(tmp), [])
        self.note('errors: %s; open mesh builds' % ' / '.join(lines))

    def test_B17_turn_on_item(self):
        d = workdir('b17')
        stls = stl_set(d, [('lblock', l_block()), ('bar', box(120, 20, 10)), ('cube', box(20, 20, 20))])
        out = os.path.join(d, 'b17.3mf')
        r = build(out, stls, down={'lblock': '-y'})
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        pr = S.Project(out)
        # Each component only moves its part to where the STL put it; the turn from --down is on the item.
        turned = [c['transform'] for cs in pr.wrappers.values() for c in cs if [round(v, 6) for v in c['transform'][:9]] != [1, 0, 0, 0, 1, 0, 0, 0, 1]]
        self.assertEqual(turned, [])
        notes = check_build(self, out, stls, down={'lblock': '-y'}, stdout=r.stdout, name='b17')
        self.note('no component turns, the turn is on the item; ' + '; '.join(notes))

    def test_B18_filament_per_part(self):
        d = workdir('b18')
        # Three colors of one print (a frame, an inlay on it, a strip along one edge) and a loose cube.
        stls = stl_set(d, [('frame', box(30, 30, 4)), ('inlay', box(10, 10, 2, 10, 10, 4)), ('strip', box(30, 5, 3, 0, 0, 4)),
                           ('cube', box(20, 20, 20))])
        out = os.path.join(d, 'b18.3mf')
        r = build(out, stls, extra=['--object', 'badge=frame,inlay,strip', '--filament', 'inlay=2', '--filament', 'strip=2'])
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        p = S.Project(out)
        s = p.summary()
        self.assertEqual([pl['name'] for pl in s['plates']], ['badge', 'cube'])
        oid = s['plates'][0]['instances'][0][0]
        o = s['objects'][oid]
        self.assertEqual(o['name'], 'badge')
        self.assertEqual([(prt['meta'].get('name'), prt['meta'].get('extruder')) for prt in o['parts']],
                         [('frame', '1'), ('inlay', '2'), ('strip', '2')])
        cube = s['objects'][s['plates'][1]['instances'][0][0]]
        self.assertEqual((cube['name'], cube['extruder']), ('cube', '1'))
        # Each part moved by the same amount as the others: they still sit where the STLs put them.
        item = [i for i in p.items if i['objectid'] == oid][0]
        shifts = []
        for prt, stl in zip(o['parts'], stls):
            w = S.stats(p.world_tris(item, part=prt['id']))
            st = S.stats(S.read_stl(stl))
            shifts.append([w['min'][k] - st['min'][k] for k in range(3)])
        for sh in shifts[1:]:
            for a, b in zip(sh, shifts[0]):
                self.assertAlmostEqual(a, b, delta=0.01, msg='parts moved apart: %s' % shifts)
        self.assertAlmostEqual(o['items'][0]['world']['lowest'], 0, delta=0.01)
        notes = ['one object of 3 parts on filaments 1, 2, 2, offsets kept', self.assertSlices(out, 'b18')]
        # Clean errors: a slot the settings don't have, a part that isn't there, and --down on a part inside an object.
        d2, tmp = self.gap_setup('b18-errors')
        stls2 = stl_set(d2, [('frame', box(30, 30, 4)), ('inlay', box(10, 10, 2, 10, 10, 4))])
        out2 = os.path.join(d2, 'out.3mf')
        for extra, words in ((['--filament', 'inlay=3'], ['3', '2 filament']), (['--object', 'p=frame,ghost'], ['ghost']),
                             (['--object', 'p=frame,inlay', '--down', 'inlay=+z'], ['inside object p'])):
            with self.subTest(extra=extra):
                r = build_with(out2, stls2, tmp=tmp, extra=extra)
                notes.append(self.assertCleanError(r, out2, tmp, words=words))
        self.note('; '.join(notes))

    def test_B19_reference_without_settings(self):
        d, tmp = self.gap_setup('b19')
        stls = stl_set(d, [('cube', box(20, 20, 20))])
        plain = os.path.join(d, 'plain.3mf')
        with zipfile.ZipFile(plain, 'w') as z:
            z.writestr('3D/3dmodel.model', '<model/>')
        notzip = os.path.join(d, 'notzip.3mf')
        with open(notzip, 'w') as f:
            f.write('not a zip')
        # Bed corners out of order: the outline crosses itself.
        twisted = os.path.join(d, 'twisted.3mf')
        with zipfile.ZipFile(TEMPLATE_3MF) as zi, zipfile.ZipFile(twisted, 'w', zipfile.ZIP_DEFLATED) as zo:
            for i in zi.infolist():
                data = zi.read(i.filename)
                if i.filename == 'Metadata/project_settings.config':
                    js = json.loads(data)
                    js['printable_area'] = ['0x0', '256x256', '0x256', '256x0']
                    data = json.dumps(js, indent=4).encode()
                zo.writestr(i, data)
        lines = []
        for ref in (plain, notzip, os.path.join(d, 'missing.3mf'), twisted):
            with self.subTest(ref=os.path.basename(ref)):
                out = os.path.join(d, 'out.3mf')
                r = build_with(out, stls, settings_from=ref, tmp=tmp)
                lines.append(self.assertCleanError(r, out, tmp, words=[os.path.basename(ref)]))
        self.note('errors: ' + ' / '.join(lines))

    def test_B24_reference_from_elsewhere(self):
        """A reference project from elsewhere: a settings file that is a link is never copied into the
        new project, and a FIFO named like a .3mf holds neither tool."""
        import make_template
        d, tmp = self.gap_setup('b24')
        stls = stl_set(d, [('cube', box(20, 20, 20))])
        secret = os.path.join(d, 'secret.json')
        with zipfile.ZipFile(TEMPLATE_3MF) as z:
            with open(secret, 'wb') as f:
                f.write(z.read('Metadata/project_settings.config'))
        linked = os.path.join(d, 'linked')
        os.makedirs(os.path.join(linked, 'Metadata'))
        os.symlink(secret, os.path.join(linked, 'Metadata', 'project_settings.config'))
        refs = [linked]
        if hasattr(os, 'mkfifo'):
            fifo = os.path.join(d, 'fifo.3mf')
            os.mkfifo(fifo)
            refs.append(fifo)
        for ref in refs:
            with self.subTest(ref=os.path.basename(ref)):
                out = os.path.join(d, 'out.3mf')
                r = build_with(out, stls, settings_from=ref, tmp=tmp)
                self.assertCleanError(r, out, tmp, words=["is a link, a FIFO or another file that isn't plain"])
                with self.assertRaisesRegex(SystemExit, "is a link, a FIFO or another file that isn't plain"):
                    make_template.read_3mf(ref)

    # ---------- the rest of B ----------

    def test_B1_one_stl(self):
        d = workdir('b1')
        stls = stl_set(d, [('cube', box(20, 20, 20))])
        out = os.path.join(d, 'b1.3mf')
        r = build(out, stls)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        notes = check_build(self, out, stls, stdout=r.stdout, name='b1')
        # The checks must catch a broken file too: the part moved 5 mm, then the settings changed.
        for what, fname, change in (('moved', '3D/3dmodel.model', lambda t: re.sub(r'(<item [^>]*transform="(?:\S+ ){9})(\S+)', lambda m: m.group(1) + str(float(m.group(2)) + 5), t)),
                                    ('settings', 'Metadata/project_settings.config', lambda t: t.replace('"wall_loops": "2"', '"wall_loops": "3"'))):
            bad = os.path.join(d, 'b1-%s.3mf' % what)
            with zipfile.ZipFile(out) as zi, zipfile.ZipFile(bad, 'w') as zo:
                for i in zi.infolist():
                    data = zi.read(i.filename)
                    zo.writestr(i, change(data.decode()).encode() if i.filename == fname else data)
            self.assertNotEqual(sha1(bad), sha1(out))
            with self.assertRaises(AssertionError, msg='checks missed a %s part' % what):
                check_build(self, bad, stls, stdout=r.stdout, do_slice=False)
        self.note('; '.join(notes) + '; a part moved 5 mm and a changed setting are both caught')

    def test_B2_six_stls(self):
        d = workdir('b2')
        stls = stl_set(d, [('p%d' % i, box(10 + 5 * i, 20, 5 + i)) for i in range(1, 7)])
        out = os.path.join(d, 'b2.3mf')
        r = build(out, stls)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        notes = check_build(self, out, stls, stdout=r.stdout, name='b2')
        s = S.summarize(out)
        xs = sorted({round(o['items'][0]['world']['centre'][0], 1) for o in s['objects'].values()})
        ys = sorted({round(o['items'][0]['world']['centre'][1], 1) for o in s['objects'].values()})
        self.assertEqual(len(xs), 3, 'not 3 columns: %s' % xs)
        self.assertEqual(len(ys), 2, 'not 2 rows: %s' % ys)
        self.note('rows of 3 at x %s, y %s; %s' % (xs, ys, '; '.join(notes)))

    def test_B3_grid_sizes(self):
        done, sliced = [], []
        for n in (1, 2, 3, 4, 5, 7, 9, 10):
            with self.subTest(n=n):
                d = workdir('b3/n%d' % n)
                stls = stl_set(d, [('c%02d' % i, box(10 + i, 10 + 2 * i, 5)) for i in range(n)])
                out = os.path.join(d, 'b3-%d.3mf' % n)
                r = build(out, stls)
                self.assertEqual(r.returncode, 0, r.stderr[-800:])
                notes = check_build(self, out, stls, stdout=r.stdout, name='n%d' % n)
                s = S.summarize(out)
                cols = len({round(o['items'][0]['world']['centre'][0], 1) for o in s['objects'].values()})
                self.assertEqual(cols, math.ceil(math.sqrt(n) - 1e-9))
                done.append('%d:%d' % (n, cols))
                sliced.append(notes[-1].startswith('slices'))
        self.note('n:columns %s, %s' % (' '.join(done), 'all sliced' if sliced and all(sliced) else
                                        '%d of %d sliced' % (sum(sliced), len(sliced))))

    def test_B4_each_face_down(self):
        got = []
        for face in FACES:
            with self.subTest(face=face):
                d = workdir('b4/%s' % face.replace('-', 'm').replace('+', 'p'))
                stls = stl_set(d, [('lblock', l_block())])
                out = os.path.join(d, 'b4.3mf')
                r = build(out, stls, down={'lblock': face})
                self.assertEqual(r.returncode, 0, r.stderr[-800:])
                check_build(self, out, stls, down={'lblock': face}, stdout=r.stdout, name='b4')
                w = list(S.summarize(out)['objects'].values())[0]['items'][0]['world']
                self.assertAlmostEqual(w['area_z0'], L_FACES[face], delta=0.5)
                self.assertAlmostEqual(w['volume'], L_VOLUME, delta=L_VOLUME * 0.001)
                got.append('%s %.0f' % (face, w['area_z0']))
        self.note('area on the plate: ' + ', '.join(got))

    def test_B5_down_one_of_several(self):
        d = workdir('b5')
        stls = stl_set(d, [('la', l_block()), ('lb', l_block()), ('lc', l_block())])
        out = os.path.join(d, 'b5.3mf')
        r = build(out, stls, down={'lb': '+x'})
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        notes = check_build(self, out, stls, down={'lb': '+x'}, stdout=r.stdout, name='b5')
        s = S.summarize(out)
        area = {o['name']: round(o['items'][0]['world']['area_z0']) for o in s['objects'].values()}
        self.assertEqual(area, {'la': 1200, 'lb': 300, 'lc': 1200})
        self.note('area down %s; %s' % (area, '; '.join(notes)))

    def test_B6_bigger_than_bed(self):
        d = workdir('b6')
        stls = stl_set(d, [('cube', box(20, 20, 20)), ('longbar', long_bar())])
        out = os.path.join(d, 'b6.3mf')
        r = build(out, stls)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        warn = [l for l in r.stdout.splitlines() if l.startswith('WARNING')]
        self.assertEqual(len(warn), 1, r.stdout)
        self.assertIn('longbar', warn[0])
        self.assertIn('300', warn[0])
        self.assertIn('256', warn[0])
        check_build(self, out, stls, stdout=r.stdout, name='b6')
        self.note('warning: ' + warn[0])

    def test_B7_output_exists(self):
        d = workdir('b7')
        stls = stl_set(d, [('cube', box(20, 20, 20))])
        out = os.path.join(d, 'tuned.3mf')
        shutil.copy(TEMPLATE_3MF, out)
        before = sha1(out)
        r = build(out, stls)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('exists', r.stderr)
        self.assertEqual(sha1(out), before)
        self.note('stops: ' + r.stderr.strip().splitlines()[-1])

    def test_B8_hole_and_overhang(self):
        d = workdir('b8')
        stls = stl_set(d, [('holed', holed_overhang())])
        out = os.path.join(d, 'b8.3mf')
        r = build(out, stls)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        notes = check_build(self, out, stls, stdout=r.stdout, name='b8')
        p = S.Project(out)
        world = p.world_tris(p.items[0])
        src = S.read_stl(stls[0])
        self.assertEqual(len(world), len(src), 'faces lost or merged')
        self.assertTrue(S.same_shape(world, src), 'mesh changed')
        self.note('%d triangles kept, same shape; %s' % (len(src), '; '.join(notes)))

    def test_B9_binary_and_ascii(self):
        d = workdir('b9')
        stls = stl_set(d, [('bin_cube', box(20, 20, 20)), ('ascii_lblock', l_block())], ascii_names=('ascii_lblock',))
        with open(stls[1], 'rb') as f:
            self.assertEqual(f.read(5), b'solid')
        out = os.path.join(d, 'b9.3mf')
        r = build(out, stls)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.note('; '.join(check_build(self, out, stls, stdout=r.stdout, name='b9')))

    def test_B10_spaces_and_letters(self):
        d = workdir('b10')
        folder = os.path.join(d, 'папка с пробелами', 'Модель é')
        stls = stl_set(folder, [('куб тест', box(20, 20, 20)), ('part two', l_block())])
        out = os.path.join(d, 'выход проект.3mf')
        r = build(out, stls)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.note('; '.join(check_build(self, out, stls, stdout=r.stdout, name='b10')))

    def test_B11_other_reference(self):
        notes = []
        with self.subTest(ref='own'):
            if not OTHER_REF or not os.path.exists(OTHER_REF):
                notes.append('B11_REF_3MF not set or missing: skipped')
            else:
                d = workdir('b11/own')
                ref = os.path.join(d, 'own-copy.3mf')
                shutil.copy(OTHER_REF, ref)
                stls = stl_set(d, [('cube', box(20, 20, 20)), ('lblock', l_block())])
                out = os.path.join(d, 'b11.3mf')
                r = build(out, stls, settings_from=ref)
                self.assertEqual(r.returncode, 0, r.stderr[-800:])
                n = check_build(self, out, stls, ref=ref, stdout=r.stdout, name='b11')
                bed = S.summarize(out)['bed']
                notes.append('%s (bed %gx%g): %s' % (os.path.basename(OTHER_REF), bed[0], bed[1], '; '.join(n)))
        with self.subTest(ref='180 bed'):
            # A reference with a smaller bed, made from the template: only printable_area changes.
            d = workdir('b11/bed180')
            ref = os.path.join(d, 'bed180.3mf')
            with zipfile.ZipFile(TEMPLATE_3MF) as zi, zipfile.ZipFile(ref, 'w', zipfile.ZIP_DEFLATED) as zo:
                for i in zi.infolist():
                    data = zi.read(i.filename)
                    if i.filename == 'Metadata/project_settings.config':
                        js = json.loads(data)
                        js['printable_area'] = ['0x0', '180x0', '180x180', '0x180']
                        data = json.dumps(js, indent=4).encode()
                    zo.writestr(i, data)
            stls = stl_set(d, [('c%d' % i, box(20 + 10 * i, 20, 10)) for i in range(4)])
            out = os.path.join(d, 'b11b.3mf')
            r = build(out, stls, settings_from=ref)
            self.assertEqual(r.returncode, 0, r.stderr[-800:])
            n = check_build(self, out, stls, ref=ref, stdout=r.stdout, name='b11b')
            self.assertEqual(S.summarize(out)['bed'], [180, 180])
            notes.append('180 mm bed: plates laid out on 180 x 1.2; %s' % '; '.join(n))
        self.note(' | '.join(notes))

    def test_B12_twice_same(self):
        d = workdir('b12')
        stls = stl_set(d, [('cube', box(20, 20, 20)), ('lblock', l_block()), ('holed', holed_overhang())])
        outs = []
        for k in (1, 2):
            out = os.path.join(d, 'b12-%d.3mf' % k)
            r = build(out, stls, down={'lblock': '+y'})
            self.assertEqual(r.returncode, 0, r.stderr[-800:])
            outs.append(out)
        a, b = S.summarize(outs[0]), S.summarize(outs[1])
        # The same plates, transforms and meshes, and the same files in the same order inside the zip.
        self.assertEqual(a['files'], b['files'], 'zip file order differs')
        for s in (a, b):
            s.pop('path')
            s['files'] = sorted(s['files'])
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
        pa, pb = S.Project(outs[0]), S.Project(outs[1])
        meshes = [n for n in pa.names if n.startswith('3D/Objects/')]
        same = [n for n in meshes if pa.raw[n] == pb.raw[n]]
        self.assertEqual(same, meshes, 'mesh files differ')
        diff = sorted(n for n in pa.names if pa.raw[n] != pb.raw.get(n))
        self.note('same plates, transforms, meshes and zip order; files that differ in bytes: %s' % (', '.join(diff) or 'none'))

    def test_B20_no_plate_pictures(self):
        d = workdir('b20')
        stls = stl_set(d, [('a', box(20, 20, 20)), ('b', box(30, 20, 10)), ('c', box(10, 10, 30))])
        out = os.path.join(d, 'b20.3mf')
        r = build(out, stls)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        s = S.summarize(out)
        keys = ('thumbnail_file', 'thumbnail_no_light_file', 'top_file', 'pick_file')
        for pl in s['plates']:
            self.assertFalse(any(k in pl['meta'] for k in keys))
        self.assertEqual([n for n in s['files'] if n.endswith('.png')], [])
        # Every file a _rels file points at is in the zip.
        with zipfile.ZipFile(out) as z:
            names = set(z.namelist())
            rels = [n for n in names if n.endswith('.rels')]
            missing = [t for n in rels for t in re.findall(r'Target="([^"]+)"', z.read(n).decode()) if t.lstrip('/') not in names]
        self.assertTrue(rels)
        self.assertEqual(missing, [])
        notes = check_build(self, out, stls, stdout=r.stdout, name='b20')
        self.note('no pictures, none named; Bambu Studio draws them when it opens the file; ' + '; '.join(notes))

    def test_B22_xml_signs_in_names(self):
        d = workdir('b22')
        stls = stl_set(d, [('a&b', box(20, 20, 20)), ('c<d"e>', l_block())])
        out = os.path.join(d, 'b22.3mf')
        r = build(out, stls)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        s = S.summarize(out)  # reads every XML file in the zip: a bad sign stops it
        self.assertEqual([pl['name'] for pl in s['plates']], ['a&b', 'c<d"e>'])
        notes = check_build(self, out, stls, stdout=r.stdout, name='b22')
        self.note('parts a&b and c<d"e>: the XML reads back, plates named after them; ' + '; '.join(notes))

    def test_B23_written_whole(self):
        d = workdir('b23')
        stls = stl_set(d, [('a', box(20, 20, 20))])
        out = os.path.join(d, 'b23.3mf')
        r = build(out, stls)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        left = [n for n in os.listdir(d) if n.endswith('.tmp')]
        self.assertEqual(left, [], 'temp files left behind')
        self.assertIsNone(zipfile.ZipFile(out).testzip())
        self.note('written to a temp file and linked in; no .tmp left, the zip reads')

    def test_B27_broken_stl(self):
        d = workdir('b27')
        good = write_stl(os.path.join(d, 'stl', 'good.stl'), box(20, 20, 20))
        word = write_stl(os.path.join(d, 'stl', 'word.stl'), box(20, 20, 20), ascii=True)
        with open(word) as f:
            text = f.read()
        with open(word, 'w') as f:
            f.write(text.replace('vertex 20.000000', 'vertex twenty', 1))
        nan = write_stl(os.path.join(d, 'stl', 'nan.stl'), [((0, 0, float('nan')), (9, 0, 0), (0, 9, 0))] + box(20, 20, 20))
        cut = os.path.join(d, 'stl', 'cut.stl')
        with open(cut, 'w') as f:
            f.write('\n'.join([l for l in text.splitlines() if 'vertex' in l][:-1]))
        out = os.path.join(d, 'b27.3mf')
        for bad, words in ((word, 'no triangles'), (nan, 'not numbers'), (cut, 'not numbers')):
            with self.subTest(os.path.basename(bad)):
                r = build(out, [good, bad])
                self.assertNotEqual(r.returncode, 0)
                self.assertIn(words, r.stderr)
                self.assertIn('othing written', r.stderr)
                self.assertNotIn('Traceback', r.stderr)
                self.assertFalse(os.path.exists(out))
        self.note('a word, a missing corner, a point that is no number: each stops, nothing written')

    def seams(self, d, data):
        path = os.path.join(d, 'seams.json')
        with open(path, 'w') as f:
            json.dump(data, f)
        return ['--seams', path]

    def test_B26_seams_where_the_design_says(self):
        d = workdir('b24')
        stls = stl_set(d, [('up', box(30, 20, 20)), ('turned', box(30, 20, 24)), ('bare', box(20, 20, 10))])
        # up: x = 12 on its front. turned: lies on its -y face, so its height is y and the line runs along y on its top as drawn.
        extra = self.seams(d, {'up': [{'line': [[12, 0, 0], [12, 0, 20]]}], 'turned': [{'line': [[12, 0, 24], [12, 20, 24]]}]})
        out = os.path.join(d, 'b24.3mf')
        r = build(out, stls, down={'turned': '-y'}, extra=extra)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertRegex(r.stdout, r'up: the seam paint covers the whole height, 20.0 mm')
        self.assertRegex(r.stdout, r'turned: the seam paint covers the whole height, 20.0 mm')
        self.assertNotIn('bare: ', r.stdout)
        notes = check_build(self, out, stls, down={'turned': '-y'}, stdout=r.stdout, name='b24')
        with zipfile.ZipFile(out) as z:
            has = [b'paint_seam="' in z.read('3D/Objects/object_%d.model' % n) for n in (1, 2, 3)]
        self.assertEqual(has, [True, True, False])
        if slice_supported():
            # The bed's middle is 128, 128: x = 12 of a 30 mm part is 3 mm left of it.
            for n in (1, 2):
                starts = wall_starts(os.path.join(d, 'slice-b24', 'plate_%d.gcode' % n))
                self.assertGreater(len(starts), 90)
                self.assertEqual([s for s in starts if abs(s[1] - 125) > 1], [], 'plate %d: walls that start off the painted line' % n)
                self.assertLess(max(s[2] for s in starts) - min(s[2] for s in starts), 1)    # on one face, not on two
            notes.append('every outer wall of both parts starts on its line')
        self.note('; '.join(notes))

    def test_B28_accents(self):
        """A Mac may write an accent as a letter of its own: a name given either way finds its part."""
        one, two = 'caf\u00e9', 'cafe\u0301'
        for name, given in ((two, one), (one, two)):
            with self.subTest(ascii(name)):
                d = workdir('b28')
                stls = stl_set(d, [(name, box(30, 20, 20)), ('b', box(20, 20, 10))])
                extra = self.seams(d, {given: [{'line': [[12, 0, 0], [12, 0, 20]]}]}) + ['--filament', given + '=1']
                out = os.path.join(d, 'b28.3mf')
                r = build(out, stls, down={given: '-z'}, extra=extra)
                self.assertEqual(r.returncode, 0, r.stderr[-800:])
                self.assertIn('the seam paint covers the whole height', r.stdout)
                out = os.path.join(d, 'joined.3mf')
                r = build(out, stls, extra=['--object', 'both=%s,b' % given])
                self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.note('--seams, --filament, --down and --object take both')

    def test_B25_seams_file_wrong(self):
        d = workdir('b25')
        stls = stl_set(d, [('a', box(30, 20, 20))])
        out = os.path.join(d, 'b25.3mf')
        on = [{'line': [[12, 0, 0], [12, 0, 20]]}]
        for name, data, words in (('unknown part', {'ghost': on}, 'no part named ghost'), ('a list', [], 'must be'),
                                  ('off the part', {'a': [{'line': [[12, 9, 5], [12, 9, 15]]}]}, 'nowhere on the part')):
            with self.subTest(name):
                r = build(out, stls, extra=self.seams(d, data))
                self.assertNotEqual(r.returncode, 0)
                self.assertIn(words, r.stderr)
                self.assertNotIn('Traceback', r.stderr)
                self.assertFalse(os.path.exists(out))
        self.note('each stops with what is wrong, nothing written')


if __name__ == '__main__':
    unittest.main()
