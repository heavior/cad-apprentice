"""Tests for slicer.py: finding slicers, the saved pick, the running check, --open and --quit, and
make_template.py's profiles. No slicer needs to be installed, and none is opened or quit.

- The app folders are fake: empty .app folders with an Info.plist, in a temporary folder. The
  person's real /Applications never counts: the script's two app folders are pointed elsewhere.
- The data folder is a temporary HOME, so preferences.json is a test copy.
- A running slicer is /bin/sleep started under the app's program path (as U11 does).
- open, osascript, ps and pgrep are fake scripts first on PATH where a test needs them.
- Every test sees ps and pgrep without the apps outside its own folder (but for macOS's own, in
  /System), so a slicer the person has open never shows and never changes a result.

Run: python3 3dprinting/tests/run_tests.py, or python3 -m unittest test_slicer from this folder.
"""
import json, os, plistlib, re, shlex, shutil, subprocess, sys, tempfile, time, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *  # noqa
import slicer  # noqa: E402  (common puts 3dprinting/ on the path)
import make_template  # noqa: E402
import build_3mf, update_3mf, zipfile  # noqa: E402

SLICER = os.path.join(PRINT, 'slicer.py')
RANGES = os.path.join(PRINT, 'ranges_3mf.py')
# Runs slicer.py's main() with its app folders pointed at the test's own.
WRAP = '''import sys
sys.path.insert(0, %r)
import slicer
slicer.APP_DIRS = %r
slicer.QUIT_WAIT = 1
if %r is not None:
    slicer.MAC = %r
sys.argv = ['slicer.py'] + %r
slicer.main()
'''
FAKE_OPEN = '''#!/bin/sh
printf '%s\\n' "$@" > "$FAKE_LOG/open.txt"
if [ -n "$FAKE_OPEN_FAILS" ]; then echo "LSOpenURLsWithRole() failed with error -10810" >&2; exit 1; fi
'''
FAKE_OSASCRIPT = '''#!/bin/sh
printf '%s\\n' "$@" >> "$FAKE_LOG/osascript.txt"
if [ -f "$FAKE_LOG/quits.pid" ]; then kill $(cat "$FAKE_LOG/quits.pid"); fi
'''
FAILING_PS = '#!/bin/sh\necho "ps: Operation not permitted" >&2\nexit 1\n'
EMPTY_PS = '#!/bin/sh\nexit 0\n'
FAILING_PGREP = '#!/bin/sh\necho "pgrep: Cannot get process list" >&2\nexit 3\n'
PARTIAL_PS = '#!/bin/sh\necho "  500 /bin/sh"\n'  # no launchd: it sees only some processes
BARE_PS = '#!/bin/sh\necho "    1 launchd"\necho "  500 sh"\n'  # names, not paths
EMPTY_PGREP = '#!/bin/sh\nexit 1\n'
NO_DOCK_PGREP = '#!/bin/sh\necho "4242 /Applications/Notes.app/Contents/MacOS/Notes"\n'  # some apps only
FAILING_OSASCRIPT = '''#!/bin/sh
printf '%s\\n' "$@" >> "$FAKE_LOG/osascript.txt"
echo "execution error: OrcaSlicer got an error: AppleEvent timed out. (-1712)" >&2
exit 1
'''
# Every test runs with these first on PATH: the real ps and pgrep without the lines of any app
# outside KEEP (the test's folder) but for macOS's own in /System. A slicer the person has open,
# wherever it lives, never shows, and the Dock and loginwindow still do.
HIDE = '''awk -v keep=%s '{ l = tolower($0) }
index(l, ".app/contents/macos/") == 0 || index($0, keep) || $2 ~ /^\\/System\\//' '''
HIDE_PS = '''#!/bin/sh
out=$(/bin/ps "$@") || exit $?
printf '%%s\\n' "$out" | %s
exit 0
'''
HIDE_PGREP = '''#!/bin/sh
out=$(/usr/bin/pgrep "$@"); rc=$?
out=$(printf '%%s\\n' "$out" | %s | grep .)
if [ -n "$out" ]; then printf '%%s\\n' "$out"; exit 0; fi
if [ $rc -gt 1 ]; then exit $rc; fi
exit 1
'''


def text(path):
    with open(path) as f:
        return f.read()


def fake_app(folder, name, version=None, bundle_id=None, plist=True):
    """An app folder with an Info.plist, as macOS has it. Returns its path."""
    app = os.path.join(folder, name + '.app')
    os.makedirs(os.path.join(app, 'Contents', 'MacOS'), exist_ok=True)
    if plist:
        d = {'CFBundleName': name}
        if version:
            d['CFBundleShortVersionString'] = version
        if bundle_id:
            d['CFBundleIdentifier'] = bundle_id
        with open(os.path.join(app, 'Contents', 'Info.plist'), 'wb') as f:
            plistlib.dump(d, f)
    return app


def fake_bin(folder, scripts):
    os.makedirs(folder, exist_ok=True)
    for name, text in scripts.items():
        p = os.path.join(folder, name)
        with open(p, 'w') as f:
            f.write(text)
        os.chmod(p, 0o755)
    return folder


class SlicerCase(Case):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='slicer-', dir=TMP)
        self.home = os.path.join(self.tmp, 'home')
        self.apps = os.path.join(self.tmp, 'Applications')
        self.home_apps = os.path.join(self.home, 'Applications')
        self.log = os.path.join(self.tmp, 'log')
        for d in (self.home, self.apps, self.home_apps, self.log):
            os.makedirs(d)
        self.prefs = os.path.join(self.home, 'Library', 'Application Support', 'cad-apprentice', 'preferences.json')
        self.procs = []
        hide = HIDE % shlex.quote(self.tmp)
        self.hide = fake_bin(os.path.join(self.tmp, 'hide'), {'ps': HIDE_PS % hide, 'pgrep': HIDE_PGREP % hide})
        self.old_path = os.environ['PATH']
        os.environ['PATH'] = self.hide + os.pathsep + self.old_path
        # The module, for the tests that call it directly.
        self.saved_state = (slicer.APP_DIRS, slicer.MAC, slicer.preferences.FILE)
        slicer.APP_DIRS = [self.apps, self.home_apps]
        slicer.preferences.FILE = self.prefs

    def tearDown(self):
        for p in self.procs:
            if p.poll() is None:
                p.kill()
            p.wait()
        slicer.APP_DIRS, slicer.MAC, slicer.preferences.FILE = self.saved_state
        os.environ['PATH'] = self.old_path
        data = os.path.dirname(self.prefs)
        if os.path.isdir(data):
            os.chmod(data, 0o755)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def env(self, path_first=None, **extra):
        e = env()
        e['PATH'] = self.hide + os.pathsep + self.old_path
        e['HOME'] = self.home
        e['FAKE_LOG'] = self.log
        if path_first:
            e['PATH'] = path_first + os.pathsep + e['PATH']
        e.update(extra)
        return e

    def cli(self, *args, mac=None, path_first=None, **extra):
        code = WRAP % (PRINT, [self.apps, self.home_apps], mac, mac, list(args))
        return subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, timeout=120,
                              env=self.env(path_first, **extra), cwd=self.tmp)

    def lines(self, r, key):
        return [l.split(': ', 1)[1] for l in r.stdout.splitlines() if l.startswith(key + ': ')]

    def save(self, values):
        os.makedirs(os.path.dirname(self.prefs), exist_ok=True)
        with open(self.prefs, 'w') as f:
            f.write(values if isinstance(values, str) else json.dumps(values))

    def start(self, app, program=None):
        """A stand-in for the app running: /bin/sleep under its program's path."""
        prog = os.path.join(app, 'Contents', 'MacOS', program or os.path.basename(app)[:-4])
        p = subprocess.Popen([prog, '60'], executable='/bin/sleep')
        self.procs.append(p)
        end = time.time() + 5
        while time.time() < end and not any(r.pid == str(p.pid) for r in slicer.running([app])):
            time.sleep(0.1)
        self.assertTrue(any(r.pid == str(p.pid) for r in slicer.running([app])), 'the stand-in never showed')
        return p

    def project(self):
        """A print project with one part, alpha, and its STL, for the update and ranges runs."""
        d = os.path.join(self.tmp, 'project')
        os.makedirs(d)
        p = os.path.join(d, 'p.3mf')
        stl = os.path.join(d, 'stl', 'alpha.stl')
        write_stl(stl, box(20, 20, 20))
        r = build(p, [stl])
        if r.returncode != 0:
            raise RuntimeError('build failed: ' + r.stderr[-800:])
        write_stl(stl, box(20, 20, 30))  # a changed part, so the update has something to write
        return p, stl

    def fake_bins(self, **scripts):
        return fake_bin(os.path.join(self.tmp, 'bin'), scripts)


class S(SlicerCase):
    # ---------- finding ----------

    def test_S1_nothing_found(self):
        self.assertEqual(slicer.find(), [])
        r = self.cli()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.lines(r, 'found'), ['none in %s or %s' % (self.apps, self.home_apps)])
        self.assertEqual(self.lines(r, 'saved'), ['not set'])
        self.assertEqual(len(self.lines(r, 'running')), 1)
        self.assertFalse(os.path.exists(self.prefs), 'listing must write nothing')

    def test_S2_bambu_and_orca_are_compatible(self):
        bambu = fake_app(self.apps, 'BambuStudio', '02.09.02.62', 'com.example.test-bambu')
        orca = fake_app(self.home_apps, 'OrcaSlicer', '2.5.3', 'com.example.test-orca')
        found = {s.name: s for s in slicer.find()}
        self.assertEqual(sorted(found), ['Bambu Studio', 'OrcaSlicer'])
        self.assertEqual(found['Bambu Studio'], slicer.Slicer(bambu, 'Bambu Studio', '02.09.02.62', 'com.example.test-bambu', slicer.COMPATIBLE))
        self.assertEqual(found['OrcaSlicer'].verdict, slicer.COMPATIBLE)
        self.assertEqual(found['OrcaSlicer'].path, orca)
        r = self.cli()
        self.assertIn('Bambu Studio 02.09.02.62, compatible, %s' % bambu, self.lines(r, 'found'))
        self.assertIn('OrcaSlicer 2.5.3, compatible, %s' % orca, self.lines(r, 'found'))

    def test_S3_prusaslicer_and_cura_by_version(self):
        cases = [('PrusaSlicer', '2.7.2', slicer.OLD), ('PrusaSlicer', '2.7.3', slicer.SHAPES),
                 ('PrusaSlicer', '2.9.0', slicer.SHAPES), ('PrusaSlicer', '2.10.0', slicer.SHAPES),
                 ('UltiMaker Cura', '5.10.1', slicer.OLD), ('UltiMaker Cura', '5.11.0', slicer.SHAPES),
                 ('Ultimaker Cura', '5.3.0', slicer.OLD), ('UltiMaker Cura', '5.11.0-beta.1', slicer.SHAPES),
                 ('UltiMaker Cura', '5.11', slicer.SHAPES), ('PrusaSlicer', '2.7', slicer.OLD),
                 ('SuperSlicer', '2.5.59.13', slicer.OLD), ('ElegooSlicer', '1.5.3.5', slicer.LIKELY),
                 ('Snapmaker Orca', '2.4.2', slicer.LIKELY)]
        for i, (name, version, verdict) in enumerate(cases):
            with self.subTest(name=name, version=version):
                app = fake_app(os.path.join(self.tmp, 'v%d' % i), name, version)
                self.assertEqual(slicer.describe(app).verdict, verdict)
        # The older Cura's folder name is found and named as Cura.
        fake_app(self.apps, 'Ultimaker Cura', '5.3.0', 'nl.ultimaker.cura_UltiMaker_Cura_5.3.0')
        self.assertEqual([(s.name, s.verdict) for s in slicer.find()], [('UltiMaker Cura', slicer.OLD)])

    def test_S4_versions_compare_as_numbers(self):
        self.assertEqual(slicer.version_tuple('02.09.02.62'), (2, 9, 2, 62))
        self.assertEqual(slicer.version_tuple('5.11.0-beta.1'), (5, 11, 0))
        self.assertIsNone(slicer.version_tuple('beta'))
        self.assertIsNone(slicer.version_tuple(None))
        self.assertGreater(slicer.version_tuple('2.10.0'), (2, 7, 3))

    def test_S5_no_info_plist_or_a_broken_one(self):
        app = fake_app(self.apps, 'PrusaSlicer', plist=False)
        s = slicer.describe(app)
        self.assertEqual((s.name, s.version, s.bundle_id), ('PrusaSlicer', None, None))
        self.assertIn('version unknown', s.verdict)
        with open(os.path.join(app, 'Contents', 'Info.plist'), 'w') as f:
            f.write('<plist><dict><key>CFBundle')
        self.assertIn('version unknown', slicer.describe(app).verdict)
        # Bambu Studio needs no version to be compatible.
        self.assertEqual(slicer.describe(fake_app(self.apps, 'BambuStudio', plist=False)).verdict, slicer.COMPATIBLE)
        r = self.cli()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('PrusaSlicer, %s, %s' % (s.verdict, app), self.lines(r, 'found'))

    def test_S6_one_folder_deep_in_applications_only(self):
        vendor = os.path.join(self.apps, 'Bambu Lab')
        app = fake_app(vendor, 'BambuStudio', '2.0')
        fake_app(os.path.join(vendor, 'deeper'), 'OrcaSlicer', '2.5.3')        # two deep: not searched
        fake_app(os.path.join(self.home_apps, 'Vendor'), 'PrusaSlicer', '2.9.0')  # ~/Applications: top only
        fake_app(self.apps, 'TextEdit', '1.0')                                     # not a slicer
        self.assertEqual([s.path for s in slicer.find()], [app])

    def test_S7_names_match_ignoring_case_and_spaces(self):
        fake_app(self.apps, 'orcaslicer', '2.5.3')
        fake_app(self.apps, 'Snapmaker_Orca', '2.4.2')
        self.assertEqual(sorted(s.name for s in slicer.find()), ['OrcaSlicer', 'Snapmaker Orca'])

    # ---------- the saved pick ----------

    def test_S8_use_by_name_and_by_path(self):
        bambu = fake_app(self.apps, 'BambuStudio', '02.09.02.62')
        orca = fake_app(self.apps, 'OrcaSlicer', '2.5.3')
        self.save({'cad': 'openscad', 'later': [1]})
        r = self.cli('--use', 'orcaslicer')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(json.loads(text(self.prefs)), {'cad': 'openscad', 'later': [1], 'slicer': orca})
        self.assertIn('(was not set)', r.stdout)
        r = self.cli('--use', 'Bambu Studio')
        self.assertEqual(json.loads(text(self.prefs))['slicer'], bambu)
        self.assertIn('(was %s)' % orca, r.stdout)
        r = self.cli('--use', orca + '/')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(json.loads(text(self.prefs))['slicer'], orca)
        self.assertEqual(self.lines(self.cli(), 'saved'), ['OrcaSlicer 2.5.3, compatible, %s' % orca])

    def test_S9_an_app_off_the_list_by_path(self):
        app = fake_app(os.path.join(self.tmp, 'elsewhere'), 'My Slicer', '1.0', 'com.example.myslicer')
        r = self.cli('--use', app)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(json.loads(text(self.prefs))['slicer'], app)
        self.assertEqual(self.lines(self.cli(), 'saved'), ['My Slicer 1.0, %s, %s' % (slicer.UNKNOWN, app)])
        # By name it isn't found: only the known slicers are searched.
        r = self.cli('--use', 'My Slicer')
        self.assertEqual(r.returncode, 1)
        self.assertIn('give its path', r.stderr)

    def test_S10_use_refuses_what_isnt_there(self):
        notes = os.path.join(self.tmp, 'Notes')
        os.makedirs(notes)
        for word, code, why in (('OrcaSlicer', 1, 'no slicer called OrcaSlicer'),
                                (os.path.join(self.apps, 'Gone.app'), 1, 'no app at'),
                                (notes, 1, 'is not an app (a folder ending in .app)'),
                                (self.apps, 1, 'is not an app')):
            with self.subTest(word=word):
                r = self.cli('--use', word)
                self.assertEqual(r.returncode, code, r.stdout + r.stderr)
                self.assertIn(why, r.stderr)
        # Two copies by one name: the path is asked for.
        fake_app(self.apps, 'OrcaSlicer', '2.5.3')
        fake_app(self.home_apps, 'OrcaSlicer', '2.6.0-beta')
        r = self.cli('--use', 'OrcaSlicer')
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertEqual(len(self.lines(r, 'found')), 2)
        self.assertFalse(os.path.exists(self.prefs))
        # A bare folder name is a name from the list first, not a path in the current folder.
        r = self.cli('--use', 'OrcaSlicer.app')
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_S11_a_saved_path_gone(self):
        self.save({'slicer': os.path.join(self.apps, 'OrcaSlicer.app')})
        self.assertEqual(self.lines(self.cli(), 'saved'), ['%s, moved or removed; pick again from the list'
                                                           % os.path.join(self.apps, 'OrcaSlicer.app')])

    def test_S11b_a_saved_path_written_with_a_tilde(self):
        # A path the person wrote by hand as ~/Applications/... is the same app, not a gone one.
        orca = fake_app(self.home_apps, 'OrcaSlicer', '2.5.3')
        self.save({'slicer': '~/Applications/OrcaSlicer.app'})
        r = self.cli()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn('moved or removed', r.stdout)
        proj, _ = self.project()
        bins = self.fake_bins(open=FAKE_OPEN)
        r = self.cli('--open', proj, path_first=bins)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.opened(), ['-a', orca, proj])

    def test_S12_a_broken_slicer_in_preferences_counts_as_not_set(self):
        for body, why in (('{"slicer": 5}', 'not an app path'), ('{"slicer": ""}', 'not an app path'),
                          ('{"slicer": ', 'not valid JSON'), ('[]', 'no JSON object')):
            with self.subTest(body=body):
                self.save(body)
                self.assertEqual(slicer.saved()[0], None)
                r = self.cli()
                saved = self.lines(r, 'saved')
                self.assertEqual(len(saved), 1)
                self.assertTrue(saved[0].startswith('not set (') and why in saved[0], saved[0])
                # The saved slicer may be one the kit doesn't know, so the running check can't tell.
                with self.assertRaises(slicer.CannotCheck) as e:
                    slicer.running()
                self.assertIn(why, str(e.exception))
                self.assertTrue(self.lines(r, 'running')[0].startswith("can't tell (the saved slicer is unknown"), r.stdout)
        # A set on a broken file leaves it alone.
        fake_app(self.apps, 'OrcaSlicer', '2.5.3')
        r = self.cli('--use', 'OrcaSlicer')
        self.assertEqual(r.returncode, 1)
        self.assertTrue(r.stdout.startswith('not saved: '), r.stdout)
        self.assertEqual(text(self.prefs), '[]')
        # The 3MF update goes on, and says to fix the file, not to lift the command limits.
        proj, stl = self.project()
        r = subprocess.run([sys.executable, UPDATE, proj, '--approved', 'test run', stl], capture_output=True,
                           text=True, env=self.env(), cwd=self.tmp, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("note: can't tell whether a slicer is running", r.stdout)
        self.assertIn('ask the person to fix or delete %s' % self.prefs, r.stdout)
        self.assertNotIn('command limits', r.stdout)
        # A known slicer that runs still stops it: the broken file only hides a saved one.
        sha = sha1(proj)
        orca = fake_app(os.path.join(self.tmp, 'anywhere'), 'OrcaSlicer', '2.5.3')
        p = self.start(orca)
        try:
            self.assertEqual([x.name for x in slicer.running()], ['OrcaSlicer'])
            r = subprocess.run([sys.executable, UPDATE, proj, '--approved', 'test run', stl], capture_output=True,
                               text=True, env=self.env(), cwd=self.tmp, timeout=120)
            self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn('OrcaSlicer (pid', r.stderr)
            self.assertEqual(sha1(proj), sha, 'the file changed')
        finally:
            p.kill()
            p.wait()
        # One that can't be read (as under an agent's command limits) isn't the file's fault: no "fix or delete".
        if os.geteuid() == 0:
            return  # root reads a file of mode 000
        self.save({'slicer': '/Applications/OrcaSlicer.app'})
        os.chmod(self.prefs, 0)
        try:
            with self.assertRaises(slicer.CannotCheck) as e:
                slicer.running()
        finally:
            os.chmod(self.prefs, 0o644)
        self.assertIn("can't read", str(e.exception))
        self.assertIn('without your command limits', e.exception.fix)
        self.assertIn('fix or delete', e.exception.fix)

    def test_S13_a_data_folder_that_cant_be_written(self):
        orca = fake_app(self.apps, 'Orca Slicer copy', '2.5.3')
        os.makedirs(os.path.dirname(self.prefs))
        os.chmod(os.path.dirname(self.prefs), 0o555)
        r = self.cli('--use', orca)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        out = r.stdout.splitlines()
        self.assertEqual(len(out), 2, r.stdout)
        self.assertTrue(out[0].startswith('not saved: '), out[0])
        self.assertIn('run this in Terminal', out[1])
        self.assertTrue(out[1].endswith(' --use %s' % shlex.quote(orca)) and 'slicer.py' in out[1], out[1])
        self.assertFalse(os.path.exists(self.prefs))

    def test_S14_off_a_mac(self):
        app = fake_app(self.apps, 'OrcaSlicer', '2.5.3')
        r = self.cli(mac=False)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(self.lines(r, 'found')), 1)
        self.assertIn('Mac only', self.lines(r, 'found')[0])
        r = self.cli('--use', app, mac=False)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(json.loads(text(self.prefs))['slicer'], app)
        p, _ = self.project()
        bins = self.fake_bins(open=FAKE_OPEN, osascript=FAKE_OSASCRIPT)
        for args in (('--open', p), ('--quit',)):
            with self.subTest(args=args):
                r = self.cli(*args, mac=False, path_first=bins)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn('Ask the person', r.stdout)
        self.assertEqual(os.listdir(self.log), [], 'open or osascript ran')
        # The running check needs a Mac: off one it can't tell, so the 3MF tools go on with a note.
        slicer.MAC = False
        with self.assertRaises(slicer.CannotCheck) as e:
            slicer.running()
        self.assertIn('Mac only', str(e.exception))
        self.assertIsNone(e.exception.fix)

    # ---------- the running check ----------

    def test_S15_running_names_each_app(self):
        self.assertEqual([r for r in slicer.running() if self.tmp in r.app], [])
        orca = fake_app(os.path.join(self.tmp, 'anywhere'), 'OrcaSlicer', '2.5.3')
        p = self.start(orca)
        self.assertIn(slicer.Running(str(p.pid), 'OrcaSlicer', orca), slicer.running())
        # An app off the list counts only when it is the saved one, or asked about.
        mystery = fake_app(os.path.join(self.tmp, 'apps2'), 'Mystery', '1.0', 'com.example.mystery')
        q = self.start(mystery)
        self.assertFalse([r for r in slicer.running() if r.app == mystery])
        self.assertTrue([r for r in slicer.running([mystery]) if r.app == mystery])
        self.save({'slicer': mystery})
        self.assertIn(slicer.Running(str(q.pid), 'Mystery', mystery), slicer.running())
        # Saved in another case: a Mac's disk ignores case, so it is the same app.
        self.save({'slicer': mystery.upper()})
        self.assertTrue([r for r in slicer.running() if r.app == mystery])
        # Saved with a ~ by hand: it is the home folder.
        home = os.path.expanduser('~')
        if mystery.startswith(home + '/'):
            self.save({'slicer': '~' + mystery[len(home):]})
            self.assertTrue([r for r in slicer.running() if r.app == mystery])
        p.kill(), q.kill(), p.wait(), q.wait()
        self.assertEqual([r for r in slicer.running() if self.tmp in r.app], [])

    def test_S16_a_command_line_that_only_mentions_a_slicer_doesnt_count(self):
        fake = os.path.join(self.tmp, 'OrcaSlicer.app', 'Contents', 'MacOS', 'OrcaSlicer')
        p = subprocess.Popen(['/bin/sh', '-c', 'sleep 300; echo %s' % fake], start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            end = time.time() + 5
            while time.time() < end and str(p.pid) not in [pid for pid, _ in slicer.ps_lines()]:
                time.sleep(0.05)
            self.assertIn(str(p.pid), [pid for pid, _ in slicer.ps_lines()], 'the sh never showed')
            self.assertEqual([r for r in slicer.running() if self.tmp in r.app], [])
        finally:
            os.killpg(p.pid, 9)
            p.wait()

    def test_S17_fails_closed_when_the_process_list_cant_be_read(self):
        for ps, pgrep, why in ((FAILING_PS, FAILING_PGREP, 'pgrep: Cannot get process list'),
                               (EMPTY_PS, FAILING_PGREP, 'pgrep: Cannot get process list'),
                               (FAILING_PS, EMPTY_PGREP, 'found no loginwindow or Dock'),
                               (FAILING_PS, NO_DOCK_PGREP, 'found no loginwindow or Dock'),
                               (PARTIAL_PS, EMPTY_PGREP, 'no /sbin/launchd (pid 1)'),
                               (BARE_PS, EMPTY_PGREP, 'no /sbin/launchd (pid 1)')):
            with self.subTest(ps=ps.splitlines()[1], pgrep=pgrep.splitlines()[1]):
                bins = self.fake_bins(ps=ps, pgrep=pgrep)
                old = os.environ['PATH']
                os.environ['PATH'] = bins + os.pathsep + old
                try:
                    with self.assertRaises(slicer.CannotCheck) as e:
                        slicer.running()
                finally:
                    os.environ['PATH'] = old
                self.assertIn(why, str(e.exception))
                r = self.cli(path_first=bins)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertTrue(self.lines(r, 'running')[0].startswith("can't tell"), r.stdout)

    def test_S18_pgrep_when_ps_is_refused(self):
        orca = fake_app(os.path.join(self.tmp, 'anywhere'), 'OrcaSlicer', '2.5.3')
        p = self.start(orca)
        bins = self.fake_bins(ps=FAILING_PS)
        old = os.environ['PATH']
        os.environ['PATH'] = bins + os.pathsep + old
        try:
            busy = slicer.running()
        finally:
            os.environ['PATH'] = old
        self.assertIn(slicer.Running(str(p.pid), 'OrcaSlicer', orca), busy)

    def test_S19_update_and_ranges_refuse_and_name_the_slicer(self):
        """update_3mf.py and ranges_3mf.py use the check: an OrcaSlicer or a saved app off the list
        stops them, and the file stays as it was. A process list that can't be read doesn't: they
        update, with a note."""
        proj, stl = self.project()
        sha = sha1(proj)
        update_cmd = [sys.executable, UPDATE, proj, '--approved', 'test run', stl]
        ranges_cmd = [sys.executable, RANGES, proj, '--approved', 'test run', '--range', 'alpha:1-2=1']
        orca = fake_app(os.path.join(self.tmp, 'anywhere'), 'OrcaSlicer', '2.5.3')
        mystery = fake_app(os.path.join(self.tmp, 'apps2'), 'Mystery', '1.0')
        self.save({'slicer': mystery})
        bins = self.fake_bins(ps=FAILING_PS, pgrep=FAILING_PGREP)
        for what, app, path_first, want in (('OrcaSlicer', orca, None, 'OrcaSlicer (pid'),
                                            ('the saved app', mystery, None, 'Mystery (pid')):
            p = self.start(app) if app else None
            try:
                for cmd in (update_cmd, ranges_cmd):
                    with self.subTest(what=what, script=os.path.basename(cmd[1])):
                        r = subprocess.run(cmd, capture_output=True, text=True, env=self.env(path_first), cwd=self.tmp, timeout=120)
                        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
                        self.assertIn(want, r.stderr)
                        self.assertIn('save and quit' if app else 'left as is', r.stderr)
                        self.assertEqual(sha1(proj), sha, 'the file changed')
                        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(proj), '.backups')))
            finally:
                if p:
                    p.kill()
                    p.wait()
        r = subprocess.run(update_cmd, capture_output=True, text=True, env=self.env(bins), cwd=self.tmp, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("note: can't tell whether a slicer is running", r.stdout)
        self.assertIn("don't save there", r.stdout)
        self.assertTrue(os.listdir(os.path.join(os.path.dirname(proj), '.backups')))
        r = subprocess.run(ranges_cmd, capture_output=True, text=True, env=self.env(bins), cwd=self.tmp, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("note: can't tell whether a slicer is running", r.stdout)

    # ---------- --open ----------

    def opened(self):
        p = os.path.join(self.log, 'open.txt')
        return text(p).splitlines() if os.path.exists(p) else None

    def test_S20_open_in_the_saved_slicer_or_the_one_asked(self):
        proj, _ = self.project()
        bins = self.fake_bins(open=FAKE_OPEN)
        orca = fake_app(self.apps, 'OrcaSlicer', '2.5.3')
        bambu = fake_app(self.apps, 'BambuStudio', '02.09.02.62')
        self.save({'slicer': orca})
        r = self.cli('--open', proj, path_first=bins)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.opened(), ['-a', orca, proj])
        self.assertIn('opened: ', r.stdout)
        r = self.cli('--open', proj, '--app', bambu, path_first=bins)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.opened(), ['-a', bambu, proj])
        os.remove(os.path.join(self.log, 'open.txt'))
        r = self.cli('--open', proj, '--app', 'Bambu Studio', path_first=bins)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.opened(), ['-a', bambu, proj])
        self.assertEqual(json.loads(text(self.prefs)), {'slicer': orca}, '--open must not change the pick')

    def test_S21_open_with_nothing_saved(self):
        proj, _ = self.project()
        bins = self.fake_bins(open=FAKE_OPEN)
        # Nothing found at all: exit 2, and the free slicers are named.
        r = self.cli('--open', proj, path_first=bins)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn('Bambu Studio and OrcaSlicer are free', r.stdout)
        # One compatible slicer (Cura doesn't count): used, not saved.
        bambu = fake_app(self.apps, 'BambuStudio', '02.09.02.62')
        fake_app(self.apps, 'UltiMaker Cura', '5.11.0')
        # A saved pick that is gone counts as none: the one compatible slicer is used.
        self.save({'slicer': os.path.join(self.apps, 'Gone.app')})
        r = self.cli('--open', proj, path_first=bins)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('moved or removed', r.stdout)
        self.assertEqual(self.opened(), ['-a', bambu, proj])
        os.remove(self.prefs)
        os.remove(os.path.join(self.log, 'open.txt'))
        r = self.cli('--open', proj, path_first=bins)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.opened(), ['-a', bambu, proj])
        self.assertIn('the one compatible slicer found', r.stdout)
        self.assertFalse(os.path.exists(self.prefs))
        # Several: listed, exit 2, nothing opened.
        os.remove(os.path.join(self.log, 'open.txt'))
        fake_app(self.home_apps, 'OrcaSlicer', '2.5.3')
        r = self.cli('--open', proj, path_first=bins)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertEqual(len(self.lines(r, 'found')), 3)
        self.assertIn('ask the person', self.lines(r, 'pick')[0])
        self.assertIsNone(self.opened())
        # A saved pick that is gone counts as none.
        self.save({'slicer': os.path.join(self.apps, 'Gone.app')})
        r = self.cli('--open', proj, path_first=bins)
        self.assertEqual(r.returncode, 2)
        self.assertIn('moved or removed', r.stdout)

    def test_S22_open_refuses_while_a_slicer_runs(self):
        proj, _ = self.project()
        bambu = fake_app(self.apps, 'BambuStudio', '02.09.02.62')
        self.save({'slicer': bambu})
        orca = fake_app(os.path.join(self.tmp, 'anywhere'), 'OrcaSlicer', '2.5.3')
        p = self.start(orca)
        bins = self.fake_bins(open=FAKE_OPEN)
        r = self.cli('--open', proj, path_first=bins)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('already running: OrcaSlicer (pid %d)' % p.pid, r.stdout)
        self.assertIsNone(self.opened())
        p.kill(), p.wait()
        # When it can't tell, it opens anyway, with a note.
        bins = self.fake_bins(open=FAKE_OPEN, ps=FAILING_PS, pgrep=FAILING_PGREP)
        r = self.cli('--open', proj, path_first=bins)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("note: can't tell whether a slicer is running", r.stdout)
        self.assertIsNotNone(self.opened())

    def test_S23_open_that_fails_gives_the_plain_command(self):
        proj, _ = self.project()
        orca = fake_app(self.apps, 'Orca Slicer', '2.5.3')
        bins = self.fake_bins(open=FAKE_OPEN)
        r = self.cli('--open', proj, '--app', orca, path_first=bins, FAKE_OPEN_FAILS='1')
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        out = r.stdout.splitlines()
        self.assertIn('not opened: LSOpenURLsWithRole() failed with error -10810', out)
        self.assertIn('run this in Terminal, or let your agent run it with your OK: open -a %s %s'
                      % (shlex.quote(orca), shlex.quote(proj)), out)
        r = self.cli('--open', os.path.join(self.tmp, 'none.3mf'), '--app', orca, path_first=bins)
        self.assertEqual(r.returncode, 1)
        self.assertIn('no file at', r.stderr)

    def test_S32_open_refuses_when_the_app_asked_for_already_runs(self):
        """--app off the list (a session whose save failed): the check sees that app too."""
        proj, _ = self.project()
        mystery = fake_app(os.path.join(self.tmp, 'apps2'), 'Mystery', '1.0')
        p = self.start(mystery)
        bins = self.fake_bins(open=FAKE_OPEN)
        r = self.cli('--open', proj, '--app', mystery, path_first=bins)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('already running: Mystery (pid %d)' % p.pid, r.stdout)
        self.assertIsNone(self.opened())

    def test_S33_use_an_app_off_the_list_warns_and_an_empty_word_is_refused(self):
        mystery = fake_app(os.path.join(self.tmp, 'apps2'), 'Mystery', '1.0')
        r = self.cli('--use', mystery)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('not a slicer the kit knows; --quit quits it too', r.stdout)
        orca = fake_app(self.apps, 'OrcaSlicer', '2.5.3')
        r = self.cli('--use', orca)
        self.assertNotIn('note:', r.stdout)
        for args in (('--use', ''), ('--use', ' '), ('--open', ''), ('--open', 'x.3mf', '--app', '')):
            with self.subTest(args=args):
                r = self.cli(*args)
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertIn('an empty name or path', r.stderr)
        self.assertEqual(json.loads(text(self.prefs)), {'slicer': orca})

    def test_S24_open_in_a_slicer_that_isnt_compatible_says_so(self):
        proj, _ = self.project()
        cura = fake_app(self.apps, 'UltiMaker Cura', '5.11.0')
        bins = self.fake_bins(open=FAKE_OPEN)
        r = self.cli('--open', proj, '--app', cura, path_first=bins)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('note: UltiMaker Cura is shapes only', r.stdout)

    # ---------- --quit ----------

    def quits(self):
        p = os.path.join(self.log, 'osascript.txt')
        return text(p).splitlines() if os.path.exists(p) else []

    def test_S25_quit_with_nothing_running(self):
        # osascript is always the fake, and the person's own apps are hidden: nothing real is quit.
        bins = self.fake_bins(osascript=FAKE_OSASCRIPT)
        r = self.cli('--quit', path_first=bins)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.strip(), 'running: none')
        self.assertEqual(self.quits(), [])

    def quit_case(self, app, kill, osascript=FAKE_OSASCRIPT):
        apps = app if isinstance(app, list) else [app]
        procs = [self.start(a) for a in apps]
        if kill:
            with open(os.path.join(self.log, 'quits.pid'), 'w') as f:
                f.write(' '.join(str(p.pid) for p in procs))
        p = procs if isinstance(app, list) else procs[0]
        bins = self.fake_bins(osascript=osascript)
        return p, self.cli('--quit', path_first=bins)

    def test_S26_quit_by_bundle_id_then_check_again(self):
        orca = fake_app(os.path.join(self.tmp, 'anywhere'), 'OrcaSlicer', '2.5.3', 'com.example.test-orca')
        p, r = self.quit_case(orca, kill=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.quits(), ['-e', 'with timeout of 10 seconds', '-e', 'quit app id "com.example.test-orca"', '-e', 'end timeout'])
        self.assertIn('quit: OrcaSlicer (pid %d)' % p.pid, r.stdout)
        self.assertTrue(r.stdout.strip().endswith('running: none'), r.stdout)

    def test_S27_a_slicer_that_wont_quit_is_reported(self):
        orca = fake_app(os.path.join(self.tmp, 'anywhere'), 'OrcaSlicer', '2.5.3', 'com.example.test-orca')
        p, r = self.quit_case(orca, kill=False)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('still running: OrcaSlicer (pid %d)' % p.pid, r.stdout)
        self.assertIn('never click it', r.stdout)
        self.assertEqual(len(self.quits()), 6)

    def test_S28_an_app_with_no_bundle_id(self):
        orca = fake_app(os.path.join(self.tmp, 'anywhere'), 'OrcaSlicer', '2.5.3')
        p, r = self.quit_case(orca, kill=False)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('no bundle id', r.stdout)
        self.assertEqual(self.quits(), [])

    def test_S30_two_slicers_both_quit(self):
        orca = fake_app(os.path.join(self.tmp, 'anywhere'), 'OrcaSlicer', '2.5.3', 'com.example.test-orca')
        bambu = fake_app(os.path.join(self.tmp, 'other'), 'BambuStudio', '02.09.02.62', 'com.example.test-bambu')
        (p, q), r = self.quit_case([orca, bambu], kill=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        quits = [l for l in self.quits() if l.startswith('quit app id')]
        self.assertEqual(sorted(quits), ['quit app id "com.example.test-bambu"', 'quit app id "com.example.test-orca"'])
        quit = self.lines(r, 'quit')
        self.assertEqual(len(quit), 1, r.stdout)
        self.assertEqual(sorted(quit[0].split(', ')), ['Bambu Studio (pid %d)' % q.pid, 'OrcaSlicer (pid %d)' % p.pid])
        self.assertTrue(r.stdout.strip().endswith('running: none'), r.stdout)

    def test_S31_a_quit_that_errors_is_reported(self):
        orca = fake_app(os.path.join(self.tmp, 'anywhere'), 'OrcaSlicer', '2.5.3', 'com.example.test-orca')
        p, r = self.quit_case(orca, kill=False, osascript=FAILING_OSASCRIPT)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('note: OrcaSlicer: execution error: OrcaSlicer got an error: AppleEvent timed out. (-1712)', r.stdout)
        self.assertIn('still running: OrcaSlicer (pid %d)' % p.pid, r.stdout)

    def test_S29_quit_when_it_cant_tell(self):
        bins = self.fake_bins(osascript=FAKE_OSASCRIPT, ps=FAILING_PS, pgrep=FAILING_PGREP)
        r = self.cli('--quit', path_first=bins)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("can't tell", r.stdout)
        self.assertEqual(self.quits(), [])


class T(SlicerCase):
    """make_template.py reads which settings are filament settings from a slicer's own profiles:
    Bambu Studio's first, then the saved slicer's."""

    def profile(self, app, keys):
        d = os.path.join(app, 'Contents', 'Resources', 'profiles', 'Vendor', 'filament', 'base')
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, 'pla.json'), 'w') as f:
            json.dump({k: '1' for k in keys}, f)

    def setUp(self):
        super().setUp()
        # The keys are cached for the run: these fake ones must not reach the tests after (R2).
        self.cached_keys = make_template._FILAMENT_KEYS
        make_template._FILAMENT_KEYS = None

    def tearDown(self):
        make_template._FILAMENT_KEYS = self.cached_keys
        super().tearDown()

    def keys(self):
        make_template._FILAMENT_KEYS = None
        return make_template.filament_keys()

    def test_T2_bambu_studio_profiles_first(self):
        bambu = fake_app(self.apps, 'BambuStudio', '02.09.02.62')
        orca = fake_app(self.apps, 'OrcaSlicer', '2.5.3')
        self.profile(bambu, ['from_bambu'])
        self.profile(orca, ['from_orca'])
        self.save({'slicer': orca})
        self.assertEqual(self.keys(), {'from_bambu', 'filament_ids'})

    def test_T3_the_saved_slicer_when_there_is_no_bambu_studio(self):
        orca = fake_app(self.apps, 'OrcaSlicer', '2.5.3')
        self.profile(orca, ['from_orca'])
        self.save({'slicer': orca})
        self.assertEqual(self.keys(), {'from_orca', 'filament_ids'})

    def test_T4_neither_the_note(self):
        orca = fake_app(self.apps, 'OrcaSlicer', '2.5.3')
        self.profile(orca, ['from_orca'])  # found, but not saved: not read
        import io
        from contextlib import redirect_stdout
        out = io.StringIO()
        with redirect_stdout(out):
            keys = self.keys()
            self.assertFalse(make_template.is_filament_key('from_orca'))
            self.assertTrue(make_template.is_filament_key('filament_type'))
        self.assertEqual(keys, {'filament_ids'})
        self.assertIn('no slicer filament profiles found', out.getvalue())

    def bad_3mf(self, name, data=b'x'):
        """The test template as a .3mf with one more file, named NAME."""
        path = os.path.join(self.tmp, 'bad.3mf')
        shutil.copy(TEMPLATE_3MF, path)
        with zipfile.ZipFile(path, 'a') as z:
            z.writestr(name, data)
        return path

    def test_T5_a_name_that_leaves_the_folder(self):
        # A .3mf from the web can name a file "../../.zshrc": unpacked as written, it lands outside.
        out = os.path.join(self.tmp, 'out', 'template_3mf')
        if os.path.exists('/tmp/cad-apprentice-escaped.txt'):   # left by an older run, so it can't be blamed on this one
            os.remove('/tmp/cad-apprentice-escaped.txt')
        for name in ('Metadata/../../../escaped.txt', '/tmp/cad-apprentice-escaped.txt', 'C:/escaped.txt',
                     'Metadata\\..\\..\\escaped.txt', '.', 'Metadata/./x.txt', 'Metadata//x.txt',
                     '\\escaped.txt', 'C:escaped.txt', 'Metadata/D:escaped.txt', 'Metadata/x.txt:stream',
                     'Metadata\\x.txt'):
            with self.subTest(name=name):
                bad = self.bad_3mf(name)
                r = subprocess.run([sys.executable, os.path.join(PRINT, 'make_template.py'), bad, out],
                                   capture_output=True, text=True, env=env())
                self.assertNotEqual(r.returncode, 0)
                self.assertIn('points outside the project', r.stderr)
                self.assertFalse(os.path.exists(os.path.join(self.tmp, 'out')))
                self.assertFalse(os.path.exists(os.path.join(self.tmp, 'escaped.txt')))
                self.assertFalse(os.path.exists('/tmp/cad-apprentice-escaped.txt'))
                # The other two tools open the same file the same way.
                with zipfile.ZipFile(bad) as z, self.assertRaises(SystemExit) as e:
                    build_3mf.zip_entries(z, bad)
                self.assertIn('points outside the project', str(e.exception))
                with self.assertRaises(SystemExit):
                    update_3mf.read_3mf(bad)
                with self.assertRaises(SystemExit):
                    build_3mf.read_settings(bad)
        # A name with ".." in it, but not as a folder, is fine, and so is a folder's own entry.
        good = self.bad_3mf('Metadata/a..b.txt')
        with zipfile.ZipFile(good, 'a') as z:
            z.writestr('Metadata/more/', b'')
        r = subprocess.run([sys.executable, os.path.join(PRINT, 'make_template.py'), good, out],
                           capture_output=True, text=True, env=env())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.isfile(os.path.join(out, 'Metadata', 'project_settings.config')))

    def test_T6_too_big_unzipped(self):
        # A small zip can unpack into gigabytes. The sizes are read before any file is.
        bad = self.bad_3mf('Metadata/zeros.bin', bytes(1 << 20))
        saved = build_3mf.UNZIPPED_MAX
        build_3mf.UNZIPPED_MAX = 1 << 20
        try:
            for read in (make_template.read_3mf, update_3mf.read_3mf, build_3mf.read_settings):
                with self.subTest(read=read.__module__), self.assertRaises(SystemExit) as e:
                    read(bad)
                self.assertIn('more than the', str(e.exception))
        finally:
            build_3mf.UNZIPPED_MAX = saved
        self.assertTrue(make_template.read_3mf(bad))
        self.assertGreater(build_3mf.UNZIPPED_MAX, 1 << 30)

    def test_T6_a_compressed_bomb_is_refused_before_any_file_is_read(self):
        # Zeros squeeze to almost nothing: the cap counts what they unzip to. The settings file
        # itself is the bomb here, and no file may be read before the sizes are checked.
        bad = os.path.join(self.tmp, 'bomb.3mf')
        with zipfile.ZipFile(TEMPLATE_3MF) as src, zipfile.ZipFile(bad, 'w') as z:
            for i in src.infolist():
                data = src.read(i)
                if i.filename == 'Metadata/project_settings.config':
                    data += b' ' * (4 << 20)
                z.writestr(i, data, compress_type=zipfile.ZIP_DEFLATED)
        self.assertLess(os.path.getsize(bad), 1 << 20, 'the test needs a zip smaller than the cap')
        def no_reading(*a, **kw):
            raise AssertionError('a file was read before the sizes were checked')
        saved = build_3mf.UNZIPPED_MAX
        build_3mf.UNZIPPED_MAX = 4 << 20
        try:
            for read in (make_template.read_3mf, update_3mf.read_3mf, build_3mf.read_settings):
                with self.subTest(read=read.__module__), mock.patch.object(zipfile.ZipFile, 'open', no_reading), \
                        self.assertRaises(SystemExit) as e:
                    read(bad)
                self.assertIn('more than the', str(e.exception))
        finally:
            build_3mf.UNZIPPED_MAX = saved

    def test_T6_a_broken_zip_stops_with_words_not_a_traceback(self):
        # Not a zip at all, or one whose file doesn't match what the zip says of it.
        junk = os.path.join(self.tmp, 'junk.3mf')
        with open(junk, 'wb') as f:
            f.write(b'not a zip')
        lying = self.bad_3mf('Metadata/plain.txt', b'A' * 4000)
        with zipfile.ZipFile(lying) as z:
            at = z.getinfo('Metadata/plain.txt').header_offset
        data = bytearray(open(lying, 'rb').read())
        data[data.index(b'A' * 4000, at)] = ord('B')       # the CRC no longer matches
        with open(lying, 'wb') as f:
            f.write(data)
        out = os.path.join(self.tmp, 'out', 'template_3mf')
        for bad in (junk, lying):
            with self.subTest(bad=os.path.basename(bad)):
                r = subprocess.run([sys.executable, os.path.join(PRINT, 'make_template.py'), bad, out],
                                   capture_output=True, text=True, env=env())
                self.assertNotEqual(r.returncode, 0)
                self.assertIn('is not a .3mf a slicer wrote', r.stderr)
                self.assertNotIn('Traceback', r.stderr)
                with self.assertRaises(SystemExit):
                    update_3mf.read_3mf(bad)

    def test_T6_settings_not_utf8_stop_with_words(self):
        # A .3mf, or an unpacked folder, from elsewhere can hold any bytes in its settings file.
        bad = os.path.join(self.tmp, 'latin.3mf')
        with zipfile.ZipFile(TEMPLATE_3MF) as src, zipfile.ZipFile(bad, 'w') as z:
            for i in src.infolist():
                data = src.read(i)
                if i.filename == 'Metadata/project_settings.config':
                    data = b'{"name": "Caf\xe9"}'
                z.writestr(i, data)
        folder = os.path.join(self.tmp, 'latin', 'Metadata')
        os.makedirs(folder)
        with open(os.path.join(folder, 'project_settings.config'), 'wb') as f:
            f.write(b'\xff\xfe')
        for ref in (bad, os.path.dirname(folder)):
            with self.subTest(ref=ref), self.assertRaises(SystemExit) as e:
                build_3mf.read_settings(ref)
            self.assertIn('its project_settings.config is not UTF-8 text', str(e.exception))
        with self.assertRaises(SystemExit) as e:
            update_3mf.read_3mf(bad)
        self.assertIn('is not a .3mf a slicer wrote', str(e.exception))

    def test_T6_make_template_gives_words_for_a_project_made_to_break_it(self):
        # FROM, or OTHER in --filament N=OTHER:M, can come from elsewhere: words, never a traceback.
        def crafted(name, **files):
            path = os.path.join(self.tmp, name + '.3mf')
            with zipfile.ZipFile(TEMPLATE_3MF) as src, zipfile.ZipFile(path, 'w') as z:
                for i in src.infolist():
                    if i.filename in files and files[i.filename] is None:
                        continue
                    z.writestr(i, files.get(i.filename, src.read(i)))
            return path
        ps = 'Metadata/project_settings.config'
        cases = {
            'no-settings': (crafted('no-settings', **{ps: None}), 'it has no Metadata/project_settings.config'),
            'no-rels': (crafted('no-rels', **{'_rels/.rels': None}), 'it has no _rels/.rels'),
            'deep': (crafted('deep', **{ps: b'[' * 200000 + b']' * 200000}), "isn't the settings Bambu Studio writes"),
            'list': (crafted('list', **{ps: b'[1]'}), "isn't the settings Bambu Studio writes"),
            'latin': (crafted('latin', **{'3D/3dmodel.model': b'<model>\xe9</model>'}), "isn't UTF-8 text"),
            'odd-values': (crafted('odd', **{ps: json.dumps({'filament_settings_id': ['a'],
                                                             'filament_type': 5,
                                                             'different_settings_to_system': 'abc'}).encode()}),
                           None),
        }
        out = os.path.join(self.tmp, 'out', 'template_3mf')
        for name, (bad, says) in cases.items():
            for args in ([bad, out], ['--filament', '1=%s:1' % bad, TEMPLATE_3MF, out]):
                if name in ('no-rels', 'latin') and args[0] == '--filament':
                    continue          # OTHER gives only its settings
                with self.subTest(name=name, other=args[0] == '--filament'):
                    r = subprocess.run([sys.executable, os.path.join(PRINT, 'make_template.py')] + args,
                                       capture_output=True, text=True, env=env())
                    self.assertNotIn('Traceback', r.stderr)
                    if says:
                        self.assertNotEqual(r.returncode, 0)
                        self.assertIn(says, r.stderr)

    def test_T7_the_folder_writer_checks_before_it_deletes(self):
        # A FROM folder can't hold such a name, but write_3mf checks every name before it removes
        # the older template, so a bad one leaves it as it was.
        out = os.path.join(self.tmp, 'template_3mf')
        make_template.write_3mf(make_template.read_3mf(TEMPLATE_3MF), out)
        before = sorted(os.listdir(os.path.join(out, 'Metadata')))
        with self.assertRaises(SystemExit) as e:
            make_template.write_3mf({'Metadata/../../escaped.txt': b'x'}, out)
        self.assertIn('would land outside', str(e.exception))
        self.assertEqual(sorted(os.listdir(os.path.join(out, 'Metadata'))), before)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'escaped.txt')))
        # A name that is the folder itself, or a folder of another file, can't be written either.
        for files in ({'.': b'x'}, {'Metadata//x.txt': b'x'}, {'Metadata': b'x', 'Metadata/y.txt': b'y'},
                      {'Metadata/A': b'x', 'metadata/a/b.txt': b'y'}, {'Metadata/D:x.txt': b'x'},
                      {'Metadata\\x.txt': b'x'}):
            with self.subTest(files=sorted(files)), self.assertRaises(SystemExit):
                make_template.write_3mf(files, out)
            self.assertEqual(sorted(os.listdir(os.path.join(out, 'Metadata'))), before)


if __name__ == '__main__':
    unittest.main()


class ProjectHashes(unittest.TestCase):
    """The run's before-and-after list of the person's .3mf files."""

    def test_a_pipe_and_other_checkouts_are_left_out(self):
        import common
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            Path(d, 'a.3mf').write_bytes(b'x')
            os.mkfifo(os.path.join(d, 'fifo.3mf'))          # opening it would wait forever
            other = os.path.join(d, '.claude', 'worktrees', 'w')
            os.makedirs(other)
            Path(other, 'b.3mf').write_bytes(b'y')
            with mock.patch.object(common, 'ROOT', d):
                self.assertEqual(list(common.project_3mfs()), ['a.3mf'])
