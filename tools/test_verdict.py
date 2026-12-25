"""Tests for trace.py verdict and the check trace.py match keeps (R20, D25): the record, its guards, the check a
redraw starts or carries over, past, and when a part is done. Run from the kit folder:
uv run --no-project --with numpy --with pillow --with scipy python3 -m unittest tools/test_verdict.py
They skip without numpy, pillow and scipy; the loop end to end skips without OpenSCAD too.
"""
import io, json, os, re, shutil, subprocess, sys, tempfile, threading, unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
try:
    import numpy as np
    from PIL import Image
    sys.path.insert(0, HERE)
    import photo_match as M
    import research_page as R
    import trace as T
    from test_fit import write_stl
    from test_match import BOX, SCAD_TOOLS, SIDE, box, research_with
    sys.path.pop(0)
    OPENSCAD = M.openscad()
except ImportError:
    np = OPENSCAD = None

SPEC = """# Spec: Toy

object: toy
builds: A1

## Airframes
- **A1 The toy, white.**
- **A2 The toy, blue.** differs: paint
- **A3 The first mock-up.** differs: mock wing, gear and cockpit

## Parts

- id: P01
  name: body
  refs: [references/a.png, references/mock.png, references/rig.png]
  closeup: [references/near.png]

## Features

- id: F01
  part: P01
  name: the hatch
  refs: [references/feat.png]
"""

SOURCES = """# Sources: Toy

- id: S01
  pass: 1
  kind: photo
  trust: 2
  title: Toy photos
  files: [references/a.png, references/mock.png, references/rig.png, references/near.png, references/feat.png]
"""

CAM = {'airframe': 'A1', 'method': 'by_eye', 'by_eye': {'az': 90, 'el': 0, 'roll': 0}}


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    old = sys.argv
    sys.argv = ['trace.py'] + list(argv)
    try:
        with redirect_stdout(out), redirect_stderr(err):
            try:
                code = T.main()
            except SystemExit as e:         # argparse's errors
                code = e.code
    finally:
        sys.argv = old
    return code, out.getvalue(), err.getvalue()


def picture(x):
    """A match picture: a dark block x px from the left on white. 20 px apart is a change D8 sees; 1 px isn't."""
    a = np.full((150, 200, 3), 255, np.uint8)
    a[50:100, x:x + 60] = 40
    return a


def need(openscad=False):
    return unittest.skipIf(np is None or (openscad and OPENSCAD is None),
                           'needs numpy, pillow, scipy%s' % (' and OpenSCAD' if openscad else ''))


class Toy:
    """A research folder of five photos with fake matches: draw() writes a match as trace.py match would, with
    the model's stamp, and runs match's own code after it (follow), as `trace.py match` does."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.research = os.path.join(self.tmp, 'research')
        os.makedirs(os.path.join(self.research, 'references'))
        write_stl(os.path.join(self.tmp, 'body.stl'), box((0, 0, 0), (100, 100, 100)))
        for name, text in (('spec.md', SPEC), ('sources.md', SOURCES)):
            with open(os.path.join(self.research, name), 'w') as f:
                f.write(text)
        cams = {f: dict(CAM) for f in ('a.png', 'near.png', 'feat.png')}
        cams['mock.png'] = dict(CAM, airframe='A3')
        cams['rig.png'] = {'method': 'none', 'why': 'a test rig'}
        for f in cams:
            Image.new('RGB', (200, 150), 'white').save(os.path.join(self.research, 'references', f))
        self.save(cams)
        self.clock = 0

    def tearDown(self):
        shutil.rmtree(self.tmp, True)

    def cams(self):
        with open(os.path.join(self.research, 'cameras.json')) as f:
            return json.load(f)

    def save(self, cams):
        with open(os.path.join(self.research, 'cameras.json'), 'w') as f:
            json.dump(cams, f)

    def entry(self, photo='a.png'):
        return self.cams()[photo]

    def tick(self):
        self.clock += 1
        return '2026-12-18T10:%02d:%02d' % divmod(self.clock, 60)

    def fake(self, photo, x):
        """Writes the photo's match picture and .json as photo_match.match does, at the next tick."""
        entry = self.entry(photo)
        folder = M.match_folder(self.research)
        stem = os.path.splitext(photo)[0]
        Image.fromarray(picture(x)).save(os.path.join(folder, stem + '.png'))
        data = {'camera': {k: entry[k] for k in R.CAMERA_KEYS if k in entry}, 'pose': T.pose_of(entry),
                'stls': {'body.stl': R.stl_stamp(os.path.join(self.tmp, 'body.stl'))}, 'time': self.tick(),
                'seconds': 0.1, 'drawn': {}, 'photo': photo,
                'model': R.stl_stamp(os.path.join(self.tmp, 'body.stl'))}
        with open(os.path.join(folder, stem + '.json'), 'w') as f:
            json.dump(data, f)
        return dict(data, built=0)

    def draw(self, photo='a.png', x=20):
        """`trace.py match RESEARCH PHOTO` with photo_match.match drawing picture(x). Returns its line."""
        def match(research, p, entry, project=None, log=print):
            return self.fake(p, x)
        with mock.patch.object(M, 'openscad', return_value='openscad'), mock.patch.object(M, 'match', match):
            code, out, err = run('match', self.research, photo)
        self.assertEqual(code, 0, out + err)
        return out.splitlines()[0]

    def change_model(self):
        """The model written again: every match goes stale until it is drawn again."""
        with open(os.path.join(self.tmp, 'body.stl'), 'a') as f:
            f.write('\n')

    def verdict(self, *args, photo='a.png', ok=True):
        code, out, err = run('verdict', self.research, photo, *args)
        if ok:
            self.assertEqual(code, 0, out + err)
        else:
            self.assertEqual(code, 2, out + err)
        return out.strip()

    def line(self, photo='a.png'):
        entry = self.entry(photo)
        _, frames = T.read_research(self.research)
        return R.check_line(entry, R.match_of(self.research, photo, entry), frames, False, False)[0]

    def checked(self, photo='a.png'):
        return os.path.join(self.research, 'renders', 'match', os.path.splitext(photo)[0] + '.checked.png')


@need()
class Records(Toy, unittest.TestCase):
    """Each option writes its record, and the guards refuse what didn't happen."""

    def test_each_option_writes_its_record(self):
        self.draw()
        render = self.entry()['check'] if 'check' in self.entry() else None
        self.assertIsNone(render)                    # match starts no check where there was none
        out = self.verdict('--difference', 'the fin is too tall')
        self.assertEqual(out, 'a.png: difference 1 recorded')
        c = self.entry()['check']
        self.assertEqual(c['result'], 'differences')
        self.assertEqual(c['render'], '2026-12-18T10:00:01')
        self.assertEqual(c['camera'], T.camera_hash(CAM))
        self.assertEqual(c['pose'], {})
        d = c['differences'][0]
        self.assertEqual({k: d[k] for k in ('n', 'what', 'again')}, {'n': 1, 'what': 'the fin is too tall', 'again': 0})
        self.assertRegex(d['found'], r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d$')
        self.verdict('--difference', 'a person in the seat')
        self.verdict('--difference', 'the panel colour')
        self.assertEqual(self.verdict('--settled', '2', "people aren't modelled"),
                         "a.png: difference 2 settled: people aren't modelled")
        self.assertEqual(self.verdict('--open', '3', 'the sources disagree'),
                         'a.png: difference 3 open, to ask the person: the sources disagree')
        c = self.entry()['check']
        self.assertEqual(c['result'], 'open')
        self.assertEqual(c['differences'][1]['settled'], "people aren't modelled")
        self.assertEqual(c['differences'][2]['open'], 'the sources disagree')
        self.assertEqual(self.line(), '1 difference found, not fixed yet: the fin is too tall. '     # both shown
                                      '1 difference open, to ask the person: the panel colour; the sources disagree.')
        self.assertEqual(self.verdict('--fixed', '3', 'decision', 'he chose red, decisions.md'),
                         'a.png: difference 3 fixed (decision)')
        d3 = self.entry()['check']['differences'][2]
        self.assertEqual((d3['fixed'], d3['how'], d3['asked']), ('decision', 'he chose red, decisions.md', 'the sources disagree'))
        self.assertNotIn('open', d3)
        self.assertIn('fixed_at', d3)
        self.change_model()
        self.draw(x=40)
        self.verdict('--fixed', '1', 'model', 'the fin from 40 to 20 mm')
        out = self.verdict('--passed')
        self.assertEqual(out, 'a.png: Passed after 2 fixes: the fin is too tall (model); the panel colour (decision). '
                              'Settled: a person in the seat.')
        c = self.entry()['check']
        self.assertEqual(c['result'], 'passed')
        self.assertEqual(c['differences'][0]['fixed'], 'model')

    def test_passed_on_a_stale_match_is_refused(self):
        self.draw()
        self.change_model()
        out = self.verdict('--passed', ok=False)
        self.assertEqual(out, 'a.png: refused: its match is stale (the model changed since it was drawn): '
                              'run trace.py match, then look again')
        self.assertNotIn('check', self.entry())

    def test_passed_with_a_difference_neither_fixed_nor_settled_is_refused(self):
        self.draw()
        self.verdict('--difference', 'the fin is too tall')
        self.verdict('--difference', 'the wheel')
        self.verdict('--settled', '2', 'a stand')
        out = self.verdict('--passed', ok=False)
        self.assertEqual(out, "a.png: refused: it can't pass: difference 1 (the fin is too tall) is neither fixed "
                              "nor settled")
        self.verdict('--open', '1', 'the photo is unclear')
        self.assertIn('neither fixed nor settled', self.verdict('--passed', ok=False))

    def test_settled_and_open_with_no_why_are_refused(self):
        self.draw()
        self.verdict('--difference', 'the fin is too tall')
        self.assertEqual(self.verdict('--settled', '1', ' ', ok=False), 'a.png: refused: --settled needs a why')
        self.assertEqual(self.verdict('--open', '1', '', ok=False), 'a.png: refused: --open needs a why')
        code, out, err = run('verdict', self.research, 'a.png', '--settled', '1')
        self.assertEqual(code, 2)                    # argparse: the why is missing altogether
        self.assertEqual(self.entry()['check']['differences'][0].keys(), {'n', 'what', 'found', 'again'})

    def test_fixed_model_with_no_redraw_or_an_unchanged_picture_is_refused(self):
        self.draw()
        self.verdict('--difference', 'the fin is too tall')
        words = ("a.png: refused: the match wasn't drawn again from a changed model, with a changed picture, since "
                 "difference 1 was found: change the model, run trace.py match, then look again")
        self.assertEqual(self.verdict('--fixed', '1', 'model', 'shorter', ok=False), words)
        self.change_model()
        self.assertIn("the check is carried over", self.draw(x=21))     # 1 px: D8 doesn't see it
        self.assertEqual(self.verdict('--fixed', '1', 'model', 'shorter', ok=False), words)
        self.change_model()
        self.draw(x=40)
        self.verdict('--fixed', '1', 'model', 'shorter')

    def test_fixed_model_after_only_the_camera_changed_is_refused(self):
        self.draw()
        self.verdict('--difference', 'the fin is too tall')
        cams = self.cams()
        cams['a.png']['by_eye']['el'] = 4
        self.save(cams)
        self.assertIn('a new check carrying difference 1', self.draw(x=40))    # a new camera: the model the same
        self.assertEqual(self.verdict('--fixed', '1', 'model', 'shorter', ok=False),
                         "a.png: refused: the match wasn't drawn again from a changed model, with a changed picture, "
                         "since difference 1 was found: change the model, run trace.py match, then look again")
        self.change_model()
        self.draw(x=60)
        self.verdict('--fixed', '1', 'model', 'shorter')

    def test_fixed_camera_or_pose_with_none_changed_is_refused(self):
        self.draw()
        self.verdict('--difference', 'the camera sits low')
        self.assertEqual(self.verdict('--fixed', '1', 'camera', 'up 4 degrees', ok=False),
                         "a.png: refused: the camera hasn't changed since difference 1 was found")
        self.assertEqual(self.verdict('--fixed', '1', 'pose', 'canopy open', ok=False),
                         "a.png: refused: the pose hasn't changed since difference 1 was found")
        cams = self.cams()
        cams['a.png']['by_eye']['el'] = 4
        self.save(cams)
        self.draw(x=20)                               # a new camera starts a new check, the picture the same
        c = self.entry()
        self.assertEqual(len(c['past']), 1)
        self.assertEqual([d['n'] for d in c['check']['differences']], [1])
        self.verdict('--fixed', '1', 'camera', 'up 4 degrees')
        self.assertEqual(self.verdict('--passed'), 'a.png: Passed after 1 fix: the camera sits low (camera).')
        self.verdict('--difference', 'the canopy is shut')
        cams = self.cams()
        cams['a.png']['pose'] = {'canopy_angle': 40}
        self.save(cams)
        self.verdict('--fixed', '2', 'pose', 'canopy at 40')     # the pose changed: no redraw needed to say so

    def test_another_airframe_is_refused_with_its_reason(self):
        out = self.verdict('--passed', photo='mock.png', ok=False)
        self.assertEqual(out, 'mock.png: refused: mock shows A3, the first mock-up: not checked against this model')
        out = self.verdict('--passed', photo='rig.png', ok=False)
        self.assertEqual(out, 'rig.png: refused: nothing of the model in it (a test rig), so nothing to check')

    def test_no_match_and_unknown_numbers_are_refused(self):
        self.assertEqual(self.verdict('--passed', ok=False), 'a.png: refused: no match yet: run trace.py match first')
        self.draw()
        self.assertEqual(self.verdict('--fixed', '4', 'model', 'x', ok=False),
                         'a.png: refused: no difference 4 in its current check')
        self.assertEqual(self.verdict('--fixed', 'one', 'model', 'x', ok=False),
                         'a.png: refused: --fixed takes the number of a difference, not "one"')
        self.verdict('--difference', 'the fin')
        self.assertEqual(self.verdict('--fixed', '1', 'luck', 'x', ok=False),
                         'a.png: refused: --fixed takes model, camera, pose or decision, not "luck"')
        self.assertEqual(self.verdict('--difference', 'the fin', '--again', '1', ok=False),
                         "a.png: refused: difference 1 isn't fixed, so it can't have come back")
        self.assertEqual(self.verdict('--difference', 'the fin', '--again', '7', ok=False),
                         'a.png: refused: no difference 7 since it last passed')
        code, _, err = run('verdict', self.research, 'a.png', '--passed', '--again', '1')
        self.assertEqual(code, 2)
        self.assertIn('--again goes with --difference', err)

    def test_verdict_writes_the_checked_copy(self):
        self.draw()
        self.assertFalse(os.path.exists(self.checked()))
        self.verdict('--passed')
        png = os.path.join(self.research, 'renders', 'match', 'a.png')
        with open(png, 'rb') as a, open(self.checked(), 'rb') as b:
            self.assertEqual(a.read(), b.read())
        self.assertEqual(self.line(), 'Passed %s.' % R.when(self.entry()['check']['time']))


@need()
class Hostile(Toy, unittest.TestCase):
    """Audit 4: a cameras.json from elsewhere, two runs at once, hand-edited values, links in the research."""

    def match_with(self, *args, pictures=None, during=None):
        """`trace.py match RESEARCH ARGS`, photo_match.match drawing pictures[photo] (20 if none named) and
        calling during(photo) first, as another run would meanwhile. Returns (code, out, err)."""
        def match(research, p, entry, project=None, log=print):
            if during:
                during(p)
            x = (pictures or {}).get(p, 20)
            if isinstance(x, Exception):
                raise x
            return self.fake(p, x)
        with mock.patch.object(M, 'openscad', return_value='openscad'), mock.patch.object(M, 'match', match):
            return run('match', self.research, *args)

    def test_a_name_with_a_folder_is_refused_and_nothing_is_written_outside(self):
        for name in ('../out.png', os.path.join(self.tmp, 'abs.png'), '.hidden.png', 'sub/a.png'):
            cams = self.cams()
            cams[name] = dict(CAM)
            self.save(cams)
            code, out, err = run('match', self.research)
            self.assertEqual(code, 2, name)
            self.assertIn("cameras.json: %r isn't a photo's file name in references/" % name, err)
            with self.assertRaisesRegex(M.MatchError, "isn't a file name in references/"):
                M.match(self.research, name, CAM)
            del cams[name]
            self.save(cams)
        self.assertEqual(sorted(os.listdir(self.tmp)), ['body.stl', 'research'])
        self.assertFalse(os.path.exists(os.path.join(self.research, 'renders')))

    def test_two_photos_of_one_name_but_for_the_extension_are_refused(self):
        cams = self.cams()
        cams['A.jpg'] = dict(CAM)
        self.save(cams)
        code, out, err = run('match', self.research)
        self.assertEqual(code, 2)
        self.assertIn('cameras.json: a.png and A.jpg have the same name but for the extension, so their matches '
                      'would be the same files: rename one of the photos, and its entry', err)
        del cams['A.jpg']
        self.save(cams)
        self.draw()
        self.assertIsNotNone(R.match_of(self.research, 'a.png', CAM))
        self.assertIsNone(R.match_of(self.research, 'a.jpg', CAM))      # a.json is a.png's

    def test_a_verdict_recorded_while_match_draws_another_photo_is_kept(self):
        self.draw('near.png')
        self.verdict('--passed', photo='near.png')        # so its redraw starts a new check, and saves

        def during(p):
            if p == 'near.png':
                code, out, err = run('verdict', self.research, 'a.png', '--difference', 'the fin is too tall')
                self.assertEqual(out, 'a.png: difference 1 recorded\n', err)
        code, out, err = self.match_with('a.png', 'near.png', pictures={'near.png': 40}, during=during)
        self.assertEqual(code, 0, out + err)
        self.assertIn('near.png: the defaults, 0.1 s, drawn, a new check', out)
        self.assertEqual([d['what'] for d in self.entry()['check']['differences']], ['the fin is too tall'])

    def test_a_save_never_writes_through_a_link_and_two_at_once_lose_nothing(self):
        victim = os.path.join(self.tmp, 'victim.txt')
        with open(victim, 'w') as f:
            f.write('mine')
        os.symlink(victim, os.path.join(self.research, 'cameras.json.tmp'))
        self.draw()
        self.verdict('--passed')
        with open(victim) as f:
            self.assertEqual(f.read(), 'mine')
        self.assertFalse(os.path.islink(os.path.join(self.research, 'cameras.json')))
        self.assertEqual(self.entry()['check']['result'], 'passed')

        def bump(photo):
            for _ in range(25):
                T.update_entry(self.research, photo, lambda e: e.update(n=e.get('n', 0) + 1) or True)
        runs = [threading.Thread(target=bump, args=(p,)) for p in ('a.png', 'near.png', 'feat.png')]
        for t in runs:
            t.start()
        for t in runs:
            t.join()
        self.assertEqual([self.entry(p).get('n') for p in ('a.png', 'near.png', 'feat.png')], [25, 25, 25])
        self.assertEqual([f for f in os.listdir(self.research) if 'tmp' in f], ['cameras.json.tmp'])   # the link

    def test_a_fit_saves_only_its_fit_and_not_over_a_change_made_meanwhile(self):
        cams = self.cams()
        cams['a.png'] = dict(CAM, inside=True, points=[])
        cams['near.png'] = dict(CAM, inside=True, points=[])
        self.save(cams)

        def fitted(research, photo, entry):
            now = self.cams()
            if photo == 'a.png':
                now['feat.png']['check'] = {'render': 'r', 'differences': []}      # a verdict meanwhile
            else:
                now['near.png']['by_eye']['el'] = 7                                  # the camera moved meanwhile
            self.save(now)
            entry['fit'], entry['method'] = {'az': 1}, 'fitted'
            return 'fitted from 0 points'
        with mock.patch.object(T, 'fit_from_points', fitted):
            code, out, err = run('fit', self.research, 'a.png', 'near.png')
        self.assertEqual(code, 2, out + err)
        self.assertEqual(out.splitlines(), ['a.png: fitted from 0 points',
                                            'near.png: refused: its entry in cameras.json changed while it was '
                                            'fitted: run trace.py fit again'])
        self.assertEqual(self.entry()['fit'], {'az': 1})
        self.assertEqual(self.entry('feat.png')['check'], {'render': 'r', 'differences': []})
        self.assertNotIn('fit', self.entry('near.png'))
        self.assertEqual(self.entry('near.png')['by_eye']['el'], 7)

    def test_match_with_another_project_is_refused(self):
        other = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, other, True)
        code, out, err = run('match', self.research, '--project', other)
        self.assertEqual(code, 2)
        self.assertIn("match draws the model of the folder the research is in, %s: --project can't name another"
                      % os.path.realpath(self.tmp), err)
        code, out, err = self.match_with('a.png', '--project', self.tmp + '/')       # the parent, as the skill has it
        self.assertEqual(code, 0, out + err)

    def test_trace_as_a_link_out_is_refused_and_a_gitignore_link_is_not_followed(self):
        elsewhere = os.path.join(self.tmp, 'elsewhere')
        os.makedirs(elsewhere)
        os.symlink(elsewhere, os.path.join(self.research, 'trace'))
        code, out, err = run('grid', self.research, 'a.png')
        self.assertEqual(code, 2)
        self.assertIn('trace links out of the research folder, so nothing is written there', err)
        self.assertEqual(os.listdir(elsewhere), [])
        os.remove(os.path.join(self.research, 'trace'))
        os.makedirs(os.path.join(self.research, 'trace'))
        victim = os.path.join(self.tmp, 'victim')
        os.symlink(victim, os.path.join(self.research, 'trace', '.gitignore'))     # a link to nothing yet
        code, out, err = run('grid', self.research, 'a.png')
        self.assertEqual(code, 0, out + err)
        self.assertFalse(os.path.lexists(victim))

    def test_a_fit_again_that_found_the_same_camera_is_the_same_camera(self):
        fit = {'az': 90, 'el': 0, 'roll': 0, 'distance': 500, 'x': 0, 'y': 0, 'scale': 1, 'eye': [1, 2, 3],
               'look': [0, 0, 0], 'size': [200, 150], 'time': '2026-12-18T10:00:00', 'seconds': 3.1}
        cams = self.cams()
        cams['a.png']['fit'] = fit
        self.save(cams)
        self.draw()
        self.verdict('--difference', 'the camera sits low')
        cams = self.cams()
        cams['a.png']['fit'] = dict(fit, time='2026-12-18T11:00:00', seconds=2.9)
        self.save(cams)
        self.assertEqual(T.camera_hash(self.entry()), self.entry()['check']['camera'])
        self.assertFalse(R.match_of(self.research, 'a.png', self.entry())['stale'])
        self.assertEqual(self.verdict('--fixed', '1', 'camera', 'refitted', ok=False),
                         "a.png: refused: the camera hasn't changed since difference 1 was found")

    def test_a_record_with_part_and_no_photo_is_refused(self):
        for record in (['--passed'], ['--difference', 'y'], ['--fixed', '1', 'model', 'z']):
            code, out, err = run('verdict', self.research, '--part', 'P01', *record)
            self.assertEqual(code, 2, record)
            self.assertIn('a record needs a photo', err)
            self.assertEqual(out, '')

    def test_an_option_the_command_doesnt_read_is_refused(self):
        for argv, words in ((['verdict', self.research, 'a.png', '--passed', '--crop', 'a.png', '0', '0', '9', '9'],
                             '--crop goes with match only, not verdict'),
                            (['fit', self.research, '--crop', 'a.png', '0', '0', '9', '9'],
                             '--crop goes with match only, not fit'),
                            (['fit', self.research, '--all'], '--all goes with match only, not fit'),
                            (['match', self.research, '--passed'], '--passed goes with verdict only, not match'),
                            (['grid', self.research, 'a.png', '--part', 'P01'],
                             '--part goes with match or verdict only, not grid'),
                            (['verdict', self.research, 'a.png', '--project', self.tmp],
                             '--project goes with fit or match only, not verdict'),
                            (['fit', self.research, '-D', 'x=1'], '-D goes with model only, not fit')):
            code, out, err = run(*argv)
            self.assertEqual(code, 2, argv)
            self.assertIn(words, err)
        code, out, err = run('--help')
        self.assertEqual(code, 0)
        self.assertIn('checks them against the photos (rules DESIGN-32 and DESIGN-36). For the research skill\'s '
                      '"Trace the shape".', ' '.join(out.split()))
        self.assertIn("by the person's decision", ' '.join(out.split()))

    def test_an_old_before_picture_goes_when_there_is_none_to_keep(self):
        before = os.path.join(self.research, 'renders', 'match', 'a.before.png')
        self.draw(x=20)
        self.verdict('--passed')
        self.assertIn('the picture changed: look at it beside renders/match/a.before.png', self.draw(x=120))
        self.verdict('--difference', 'two')
        os.remove(self.checked())                          # the picture checked on is gone
        line = self.draw(x=60)
        self.assertEqual(line, 'a.png: the defaults, 0.1 s, drawn, a new check carrying difference 1')
        self.assertFalse(os.path.lexists(before))         # it showed x=20, two checks back
        cams = self.cams()
        cams['a.png']['by_eye']['el'] = 4
        self.save(cams)
        self.verdict('--passed', ok=False)
        self.verdict('--difference', 'three')
        self.assertIn('; the camera changed: look at the picture beside renders/match/a.before.png',
                      self.draw(x=60))

    def test_hand_edited_values_refuse_their_photo_and_the_rest_are_drawn(self):
        code, out, err = self.match_with(pictures={'a.png': KeyError('scale')})
        self.assertEqual(code, 2, out + err)
        lines = dict(x.split(': ', 1) for x in out.splitlines() if ': ' in x)
        self.assertEqual(lines['a.png'], "refused: 'scale'")
        self.assertRegex(lines['near.png'], 'drawn$')
        size = (1600, 1200)
        fit = {'az': 90, 'el': 0, 'roll': 0, 'distance': 500, 'x': 0, 'y': 0, 'scale': 1, 'eye': [1, 2, 3],
               'look': [0, 0, 0], 'size': [200, 150]}
        for entry, words in (
                ({'method': 'by_eye', 'by_eye': 'left'}, 'by_eye is the camera by eye'),
                ({'method': 'by_eye', 'by_eye': {'eye': [0, 0, 0], 'look': [1, 0, 0], 'roll': 'x'}}, 'roll'),
                ({'method': 'by_eye', 'by_eye': {'eye': [0, 0, 0], 'look': [0, 0, 0]}}, 'the same point'),
                ({'method': 'fitted', 'by_eye': {'az': 1, 'el': 1}, 'fit': {k: v for k, v in fit.items()
                                                                            if k != 'scale'}},
                 'the fit in cameras.json is missing a number or has a wrong one'),
                ({'method': 'fitted', 'by_eye': {'az': 1, 'el': 1}, 'fit': dict(fit, scale='big')},
                 'the fit in cameras.json is missing a number or has a wrong one')):
            with self.assertRaisesRegex(M.MatchError, re.escape(words)):
                M.camera_of(entry, size)
        P = M._kit()[2]
        with self.assertRaisesRegex(P.FitError, "a fit from the outline needs by_eye's az and el"):
            P.fit(None, None, {'eye': [0, 0, 0], 'look': [1, 0, 0]})
        with self.assertRaisesRegex(P.FitError, 'is a list of the marked points'):
            P.fit_points('x', {'eye': [0, 0, 0], 'look': [1, 0, 0]}, size=size)
        with self.assertRaises(P.FitError):
            P.fit_points([], 'left', size=size)

    def test_a_passed_check_with_a_difference_left_isnt_passed(self):
        self.draw()
        self.verdict('--passed')
        cams = self.cams()
        cams['a.png']['check']['differences'].append({'n': 1, 'what': 'x'})       # a hand edit
        self.save(cams)
        self.assertEqual(self.line(), '1 difference found, not fixed yet: x.')
        self.assertFalse(T.passed_now(self.entry(), R.match_of(self.research, 'a.png', self.entry())))

    def test_a_turned_photo_is_read_upright(self):
        im = Image.new('RGB', (200, 150), 'white')
        exif = im.getexif()
        exif[0x0112] = 6                                   # stored on its side: shown turned a quarter
        im.save(os.path.join(self.research, 'references', 'a.jpg'), exif=exif)
        P = M._kit()[2]
        self.assertEqual(P.photo_size(os.path.join(self.research, 'references', 'a.jpg')), (150, 200))
        self.assertEqual(P.open_photo(os.path.join(self.research, 'references', 'a.jpg')).size, (150, 200))
        code, out, err = run('grid', self.research, 'a.jpg')
        self.assertEqual(code, 0, out + err)
        with Image.open(os.path.join(self.research, 'trace', 'grid_a.png')) as g:
            self.assertEqual(g.size, (150, 200))


@need()
class PartRuns(Toy, unittest.TestCase):
    """match --part P draws only P's photos: the feature's test; match alone, every stale one: the full test
    (rule DESIGN-41)."""

    def run_match(self, *args):
        drawn = []

        def match(research, p, entry, project=None, log=print):
            drawn.append(p)
            return self.fake(p, 20)
        with mock.patch.object(M, 'openscad', return_value='openscad'), mock.patch.object(M, 'match', match):
            code, out, err = run('match', self.research, *args)
        self.assertEqual(code, 0, out + err)
        return drawn, out

    def test_only_the_parts_photos_then_all(self):
        cams = self.cams()
        cams['other.png'] = dict(CAM)
        self.save(cams)
        Image.new('RGB', (200, 150), 'white').save(os.path.join(self.research, 'references', 'other.png'))
        drawn, out = self.run_match('--part', 'P01')
        self.assertNotIn('other.png', drawn)
        self.assertIn('a.png', drawn)
        self.assertIn("P01's photos only: 1 other not looked at. When the work is done, run match with no --part: "
                      'the full test (rule DESIGN-41)', out)
        drawn, out = self.run_match()
        self.assertEqual(drawn, ['other.png'])                      # the rest are up to date
        self.assertNotIn('photos only', out)


@need()
class Confidence(Toy, unittest.TestCase):
    """--confidence N WHY: how sure the check is (rule DESIGN-40), with a record or alone, shown under the pair."""

    def test_with_a_record_and_alone(self):
        self.draw()
        self.assertEqual(self.verdict('--difference', 'the fin is too tall', '--confidence', '0.6', 'a small photo'),
                         'a.png: difference 1 recorded; confidence 0.6: a small photo')
        self.assertEqual(self.entry()['check']['confidence'], {'n': 0.6, 'why': 'a small photo'})
        self.assertTrue(self.line().endswith(' Confidence 0.6: a small photo.'), self.line())
        self.verdict('--fixed', '1', 'decision', 'the person said so')
        self.verdict('--passed')
        self.assertEqual(self.line(), 'Passed after 1 fix: the fin is too tall (decision). Confidence 0.6: a small photo.')
        out = self.verdict('--confidence', '0.9', 'the close-up shows the fin')
        self.assertTrue(out.endswith('Confidence 0.9: the close-up shows the fin.'), out)
        self.assertEqual(self.entry()['check']['result'], 'passed')     # alone, it changes nothing else

    def test_refused(self):
        self.draw()
        self.assertEqual(self.verdict('--confidence', '0.5', 'why', ok=False),
                         'a.png: refused: nothing checked yet to be sure of: record what the pair shows first')
        self.assertEqual(self.verdict('--passed', '--confidence', '1.5', 'why', ok=False),
                         'a.png: refused: --confidence takes a number from 0 to 1, not 1.5')
        self.assertEqual(self.verdict('--passed', '--confidence', 'high', 'why', ok=False),
                         'a.png: refused: --confidence takes a number from 0 to 1, not "high"')
        self.assertEqual(self.verdict('--passed', '--confidence', '0.5', ' ', ok=False),
                         'a.png: refused: --confidence needs why: what makes the check more or less sure')
        self.assertNotIn('check', self.entry())


@need()
class Redraws(Toy, unittest.TestCase):
    """What trace.py match does to a check: a new one, or the same one carried over (D8, D25)."""

    def test_a_changed_picture_moves_the_check_to_past_and_an_unchanged_one_keeps_it_carried(self):
        self.draw()
        self.verdict('--difference', 'the fin is too tall')
        self.verdict('--difference', 'a person in the seat')
        self.verdict('--settled', '2', "people aren't modelled")
        a = self.entry()['check']
        self.change_model()
        self.assertEqual(self.draw(x=21).split('drawn', 1)[1], ", the picture didn't change: the check is carried over")
        kept = self.entry()
        self.assertEqual(kept['check']['render'], a['render'])
        self.assertEqual(kept['check']['carried'], '2026-12-18T10:00:02')
        self.assertNotIn('past', kept)
        self.assertTrue(os.path.exists(self.checked()))
        self.change_model()
        with open(self.checked(), 'rb') as f:
            was = f.read()
        self.assertEqual(self.draw(x=40).split('drawn', 1)[1],
                         ', a new check carrying difference 1; the picture changed: look at it beside '
                         'renders/match/a.before.png in the research, the one it was last checked on, and the photo: '
                         'better, worse or only different')
        with open(self.checked().replace('.checked.png', '.before.png'), 'rb') as f:
            self.assertEqual(f.read(), was)                         # kept, to judge the new picture against
        e = self.entry()
        self.assertEqual(e['past'], [kept['check']])
        b = e['check']
        self.assertEqual(b['render'], '2026-12-18T10:00:03')
        self.assertNotIn('result', b)
        self.assertNotIn('carried', b)
        found = {d['n']: d['found'] for d in a['differences']}
        self.assertEqual(b['differences'], [
            {'n': 1, 'what': 'the fin is too tall', 'found': found[1], 'again': 0},
            {'n': 2, 'what': 'a person in the seat', 'found': found[2], 'again': 0, 'settled': "people aren't modelled"}])
        self.assertFalse(os.path.exists(self.checked()))
        self.assertEqual(self.line(), 'The model changed since this check.')
        self.verdict('--passed', ok=False)                          # 1 is carried, not fixed
        self.assertFalse(os.path.exists(self.checked()))

    def test_a_redraw_is_compared_with_the_checked_picture_not_the_last_one(self):
        self.draw(x=20)
        self.verdict('--passed')
        for x in (21, 22):                                          # 1 px at a time: none seen on its own
            self.change_model()
            self.assertIn('carried over', self.draw(x=x))
            self.assertLessEqual(M.change(picture(x - 1), picture(x)), 1)
        self.assertEqual(self.entry()['check']['carried'], '2026-12-18T10:00:03')
        self.assertEqual(self.line()[:7], 'Passed ')
        self.change_model()
        self.assertIn(', a new check', self.draw(x=23))            # 1 px from the last, 3 px from the checked one
        self.assertEqual(self.entry()['past'][0]['result'], 'passed')

    def test_a_check_with_no_record_yet_moves_to_the_next_drawing(self):
        self.draw()
        self.verdict('--difference', 'the fin')
        self.change_model()
        self.draw(x=40)
        self.change_model()
        self.assertEqual(self.draw(x=60).split('drawn', 1)[1], '')   # B had no record: it now stands for this one
        e = self.entry()
        self.assertEqual(len(e['past']), 1)
        self.assertEqual(e['check']['render'], '2026-12-18T10:00:03')

    def test_past_keeps_every_check_since_the_last_pass_and_that_pass(self):
        self.draw(x=20)
        self.verdict('--difference', 'the fin')                     # check 1
        self.change_model(); self.draw(x=40)
        self.verdict('--fixed', '1', 'model', 'shorter')
        self.verdict('--passed')                                    # check 2 passes
        self.change_model(); self.draw(x=60)
        self.verdict('--difference', 'the wing')                    # check 3
        self.change_model(); self.draw(x=80)
        self.verdict('--difference', 'the nose')                    # check 4
        self.change_model(); self.draw(x=100)                       # check 5
        past = self.entry()['past']
        self.assertEqual([c['result'] for c in past], ['passed', 'differences', 'differences'])
        self.assertEqual([d['n'] for d in past[0]['differences']], [1])
        self.verdict('--fixed', '2', 'model', 'x')
        self.verdict('--fixed', '3', 'model', 'y')
        self.verdict('--passed')
        self.change_model(); self.draw(x=120)
        past = self.entry()['past']
        self.assertEqual(len(past), 1)                              # the new pass, and nothing before it
        self.assertEqual(past[0]['result'], 'passed')

    def test_a_difference_after_a_pass_on_the_same_picture_starts_a_check_and_keeps_the_pass(self):
        self.draw()
        self.verdict('--passed')
        self.verdict('--difference', 'the antenna is missing')
        e = self.entry()
        self.assertEqual(e['past'][0]['result'], 'passed')
        self.assertEqual(e['check']['render'], e['past'][0]['render'])
        self.assertEqual(self.line(), '1 difference found, not fixed yet: the antenna is missing.')


@need()
class Numbers(Toy, unittest.TestCase):
    """Audit 3 and 4: numbers, --again and the cap, settled ones carried, the "Passed after" line."""

    def test_a_settled_difference_carries_over_settled_and_the_line_lists_it(self):
        self.draw()
        self.verdict('--difference', 'a person in the seat')
        self.verdict('--settled', '1', "people aren't modelled")
        self.verdict('--difference', 'the fin is too tall')
        self.change_model(); self.draw(x=40)
        d = self.entry()['check']['differences']
        self.assertEqual(d[0]['settled'], "people aren't modelled")
        self.assertEqual(self.entry()['past'][0]['differences'][0]['settled'], "people aren't modelled")
        self.verdict('--fixed', '2', 'model', 'shorter')
        self.assertEqual(self.verdict('--passed'), 'a.png: Passed after 1 fix: the fin is too tall (model). '
                                                   'Settled: a person in the seat.')

    def test_a_new_difference_after_a_carried_one_takes_the_next_number_never_one_in_past(self):
        self.draw()
        self.verdict('--difference', 'the fin')
        self.verdict('--difference', 'the wing')
        self.change_model(); self.draw(x=40)
        self.verdict('--fixed', '2', 'model', 'wider')
        self.change_model(); self.draw(x=60)                        # 1 carried again; 2 is only in past
        self.assertEqual([d['n'] for d in self.entry()['check']['differences']], [1])
        self.assertEqual(self.verdict('--difference', 'the nose'), 'a.png: difference 3 recorded')

    def test_back_after_a_pass_it_takes_again_1_from_past_and_the_line_counts_the_fix_in_past(self):
        self.draw(x=20)
        self.verdict('--difference', 'the fin is too tall')
        self.change_model(); self.draw(x=40)
        self.verdict('--fixed', '1', 'model', 'shorter')
        self.verdict('--passed')
        self.change_model(); self.draw(x=60)                        # a later change: the fin is back
        self.assertEqual(self.verdict('--difference', 'the fin is too tall again', '--again', '1'),
                         'a.png: difference 2 recorded, again 1 after difference 1 was fixed')
        d = self.entry()['check']['differences'][0]
        self.assertEqual((d['n'], d['again']), (2, 1))
        self.change_model(); self.draw(x=80)
        self.verdict('--fixed', '2', 'model', 'shorter still')
        self.change_model(); self.draw(x=100)                       # another change, seen: 2's fix is now in past
        self.assertNotIn('fixed', json.dumps(self.entry()['check']))
        self.assertEqual(self.verdict('--passed'), 'a.png: Passed after 1 fix: the fin is too tall again (model).')

    def test_a_fix_that_didnt_work_counts_toward_the_cap(self):
        self.draw(x=20)
        self.verdict('--difference', 'the fin is too tall')
        self.change_model(); self.draw(x=40)
        self.verdict('--fixed', '1', 'model', 'tried 30 mm')        # it didn't work: still there after the redraw
        self.verdict('--difference', 'the fin is too tall', '--again', '1')
        self.change_model(); self.draw(x=60)
        self.verdict('--fixed', '2', 'model', 'tried 20 mm')
        self.verdict('--difference', 'the fin is too tall', '--again', '2')
        self.change_model(); self.draw(x=80)
        self.assertEqual(self.entry()['check']['differences'][-1]['again'], 2)
        self.assertEqual(self.verdict('--fixed', '3', 'model', 'tried 10 mm', ok=False),
                         'a.png: refused: it came back after two fixes: ask the person (--open 3)')
        self.verdict('--fixed', '3', 'decision', 'he says 25 mm', ok=False)      # his answer comes after asking
        self.verdict('--open', '3', 'it came back after two fixes')
        code, out, _ = run('verdict', self.research, '--part', 'P01')
        self.assertTrue(out.startswith('P01: not done, 0 of 3 photos passed, 1 difference to ask the person about; '
                                       'left:'), out)
        self.verdict('--fixed', '3', 'decision', 'he says 25 mm, decisions.md')


@need()
class Done(Toy, unittest.TestCase):
    """D25's done: every photo of the part, its close-ups and its features' too, passed on this model."""

    def part(self):
        code, out, err = run('verdict', self.research, '--part', 'P01')
        self.assertEqual(code, 0, out + err)
        return out

    def test_a_part_is_done_only_when_every_photo_passed_close_ups_counted(self):
        for f in ('a.png', 'feat.png', 'near.png'):
            self.draw(f)
        self.verdict('--passed')
        self.verdict('--passed', photo='feat.png')
        out = self.part()
        self.assertEqual(out, 'P01: not done, 2 of 3 photos passed; left:\n'
                              '  near.png: Not checked on this model yet.\n')
        self.verdict('--passed', photo='near.png')
        self.assertEqual(self.part(), 'P01: done, every photo of it passed on this model (3)\n')
        self.change_model()                                         # every match stale: nothing is done
        out = self.part()
        self.assertTrue(out.startswith('P01: not done, 0 of 3 photos passed; left:\n'), out)
        self.assertIn('  a.png: its match is stale (the model changed): run trace.py match\n', out)
        for f in ('a.png', 'feat.png', 'near.png'):
            self.draw(f, x=21)                                      # unchanged pictures: carried over
        self.assertEqual(self.part(), 'P01: done, every photo of it passed on this model (3)\n')

    def test_a_part_with_an_inconsistency_open_says_it_is_to_ask_the_person_about(self):
        for f in ('a.png', 'feat.png', 'near.png'):
            self.draw(f)
            self.verdict('--passed', photo=f)
        self.verdict('--difference', 'the panel colour', photo='near.png')
        self.verdict('--open', '1', 'the sources disagree', photo='near.png')
        self.assertEqual(self.part(), 'P01: not done, 2 of 3 photos passed, 1 difference to ask the person about; '
                                      'left:\n  near.png: Difference 1, the panel colour: open, to ask the person: '
                                      'the sources disagree.\n')

    def test_a_photo_with_no_camera_is_left(self):
        cams = self.cams()
        del cams['feat.png']
        self.save(cams)
        self.assertIn('  feat.png: no camera in cameras.json yet\n', self.part())


@need(openscad=True)
class Loop(unittest.TestCase):
    """Audit 3: the loop end to end with OpenSCAD: --difference (check A), a changed model, match (check B,
    difference 1 carried), --fixed 1 model (into B), --passed, and the line reads "Passed after 1 fix"."""

    def test_the_loop(self):
        with tempfile.TemporaryDirectory() as tmp:
            research, _ = research_with(tmp, {'side.png': SIDE})
            code, out, err = run('match', research)
            self.assertEqual(code, 0, out + err)
            code, out, _ = run('verdict', research, 'side.png', '--difference', 'the fin is 400 mm too far forward')
            self.assertEqual(out, 'side.png: difference 1 recorded\n')
            with open(os.path.join(research, 'cameras.json')) as f:
                a = json.load(f)['side.png']['check']
            write_stl(os.path.join(tmp, 'fin.stl'), box((-40, 2900, 900), (40, 3700, 2200)))   # 400 mm back
            code, out, err = run('match', research)
            self.assertEqual(code, 0, out + err)
            self.assertIn('drawn, a new check carrying difference 1', out)
            with open(os.path.join(research, 'cameras.json')) as f:
                e = json.load(f)['side.png']
            self.assertEqual(e['past'], [a])
            self.assertEqual(e['check']['differences'], [{'n': 1, 'what': 'the fin is 400 mm too far forward',
                                                          'found': a['differences'][0]['found'], 'again': 0}])
            code, out, _ = run('verdict', research, 'side.png', '--passed')
            self.assertEqual(code, 2)                               # B before the fix
            self.assertIn("it can't pass: difference 1", out)
            code, out, _ = run('verdict', research, 'side.png', '--fixed', '1', 'model', 'the fin 400 mm back')
            self.assertEqual((code, out), (0, 'side.png: difference 1 fixed (model); every difference is fixed or '
                                              'settled: record --passed once the pair shows nothing else\n'))
            code, out, _ = run('verdict', research, 'side.png', '--passed')
            self.assertEqual((code, out), (0, 'side.png: Passed after 1 fix: the fin is 400 mm too far forward (model).\n'))
            with open(os.path.join(research, 'cameras.json')) as f:
                b = json.load(f)['side.png']['check']
            self.assertEqual(b['differences'][0]['fixed'], 'model')
            self.assertEqual(b['result'], 'passed')
            self.assertEqual(len(b['differences']), 1)


SKILL = os.path.join(os.path.dirname(HERE), 'skills', 'cad-apprentice-research', 'SKILL.md')

BOX_SPEC = """# Spec: Box

object: box
builds: A1

## Airframes
- **A1 The box.**

## Parts

- id: P01
  name: box
  refs: [references/open.png, references/shut.png]
"""

BOX_SOURCES = """# Sources: Box

- id: S01
  pass: 1
  kind: photo
  trust: 2
  title: Box photos
  files: [references/open.png, references/shut.png]
"""

# Where each photo was taken from, the lid's angle in it, and the camera by eye that starts its fit.
SHOTS = {'open.png': ([-200, -60, 120], 60), 'shut.png': ([190, -90, 90], 0)}
LOOK = [30, 20, 30]


@need(openscad=True)
class SkillLoop(unittest.TestCase):
    """Step 5.1, his rule of 2026-12-18: on a project with one part, two photos and a joint, the loop as the
    research skill spells it runs as written, its commands from the project folder: fit, match, a difference,
    a fix, a settled one, a pass, and --part says done; the page line reads "Passed after 1 fix"."""

    def live(self, height):
        with open(self.design) as f:
            text = f.read()
        with open(self.design, 'w') as f:
            f.write(re.sub(r'^height = \d+;', 'height = %d;' % height, text, count=1, flags=re.M))
        r = subprocess.run([sys.executable, os.path.join(SCAD_TOOLS, 'scad_run.py'), self.design, 'live', '--quiet'],
                           capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def trace(self, *argv):
        """A command as the skill writes it, run from the project folder."""
        old = os.getcwd()
        os.chdir(self.root)
        try:
            return run(*argv)
        finally:
            os.chdir(old)

    def cams(self):
        with open(os.path.join(self.root, 'research', 'cameras.json')) as f:
            return json.load(f)

    def test_the_loop_as_the_skill_spells_it(self):
        with open(SKILL) as f:
            skill = ' '.join(f.read().split())      # a command may be wrapped onto two lines
        for form in ('`tools/trace.py fit research/ --project .`', '`tools/trace.py match research/ --project .`',
                     'trace.py verdict research/ PHOTO --difference "', 'None: `--passed`', '`--settled 2 "',
                     '`--fixed 1 model "', '`trace.py verdict research/ --part P09`'):
            self.assertIn(form, skill)
        with tempfile.TemporaryDirectory() as tmp:
            self.root = os.path.join(tmp, 'box')
            os.makedirs(os.path.join(self.root, 'research', 'references'))
            os.makedirs(os.path.join(self.root, 'research', 'trace'))
            self.design = os.path.join(self.root, 'box.scad')
            with open(BOX) as f:
                text = f.read().replace('["white"]', '["red"]').replace('paint("white")', 'paint("red")')
            with open(self.design, 'w') as f:
                f.write(text)
            research = os.path.join(self.root, 'research')
            # The photos: the box 40 mm high, drawn from each photo's own camera with its lid as the photo has it.
            self.live(40)
            for name, (eye, lid) in SHOTS.items():
                Image.new('RGB', (400, 300), 'white').save(os.path.join(research, 'references', name))
                M.match(research, name, {'method': 'by_eye', 'by_eye': {'eye': eye, 'look': LOOK, 'lens': 30},
                                         'pose': {'lid_angle': lid}}, log=lambda *a: None)
                shutil.copy(os.path.join(research, 'renders', 'match', name), os.path.join(research, 'references', name))
            shutil.rmtree(os.path.join(research, 'renders'))
            for f in os.listdir(os.path.join(research, 'trace')):
                os.remove(os.path.join(research, 'trace', f))
            # The model as it stands, 10 mm too low; the research as steps 1 and 2 write it.
            self.live(30)
            for name, text in (('spec.md', BOX_SPEC), ('sources.md', BOX_SOURCES)):
                with open(os.path.join(research, name), 'w') as f:
                    f.write(text)
            with open(os.path.join(research, 'trace', 'config.json'), 'w') as f:
                json.dump({'mask': {'hue': [236, 16], 'min_sat': 70, 'min_val': 18}}, f)
            cams = {}
            for name, (eye, lid) in SHOTS.items():
                az, el = (round(v) for v in M._kit()[2].look_angles(eye, LOOK))
                cams[name] = {'airframe': 'A1', 'method': 'by_eye', 'by_eye': {'az': az + 8, 'el': el - 5, 'roll': 0},
                              'pose': {'lid_angle': lid}, 'pose_from': 'the lid as the photo shows it'}
            with open(os.path.join(research, 'cameras.json'), 'w') as f:
                json.dump(cams, f)

            # 3. Fit the camera.
            code, out, err = self.trace('fit', 'research/', '--project', '.')
            self.assertEqual(code, 0, out + err)
            for name, e in self.cams().items():
                self.assertIn(e['method'], ('fitted', 'rough'), (name, out))
            # 4. Render the match.
            code, out, err = self.trace('match', 'research/', '--project', '.')
            self.assertEqual(code, 0, out + err)
            for name in SHOTS:
                self.assertTrue(os.path.exists(os.path.join(research, 'renders', 'match', name)), name)
                self.assertTrue(os.path.exists(os.path.join(research, 'trace', 'pair_' + name)), name)
            # 5. Check each photo: a difference on one, on the other a person who isn't one (6. settled).
            code, out, _ = self.trace('verdict', 'research/', 'open.png', '--difference', 'the box is 10 mm too low')
            self.assertEqual((code, out), (0, 'open.png: difference 1 recorded\n'))
            code, out, _ = self.trace('verdict', 'research/', 'shut.png', '--difference', 'a person beside the box')
            self.assertEqual((code, out), (0, 'shut.png: difference 1 recorded\n'))
            code, out, _ = self.trace('verdict', 'research/', 'shut.png', '--settled', '1', 'a person')
            self.assertEqual(code, 0, out)
            code, out, _ = self.trace('verdict', 'research/', 'shut.png', '--passed')
            self.assertEqual(code, 0, out)
            code, out, _ = self.trace('verdict', 'research/', '--part', 'P01')
            self.assertEqual(out.splitlines()[0], 'P01: not done, 1 of 2 photos passed; left:')
            self.assertIn('open.png', out)
            # 7. Fix it in the model, match again (the new check carries difference 1), record the fix, pass.
            self.live(40)
            code, out, err = self.trace('match', 'research/', '--project', '.')
            self.assertEqual(code, 0, out + err)
            self.assertIn('drawn, a new check carrying difference 1', out)
            code, out, _ = self.trace('verdict', 'research/', 'open.png', '--fixed', '1', 'model', 'height from 30 to 40')
            self.assertEqual((code, out), (0, 'open.png: difference 1 fixed (model); every difference is fixed or '
                                              'settled: record --passed once the pair shows nothing else\n'))
            code, out, _ = self.trace('verdict', 'research/', 'open.png', '--passed')
            self.assertEqual((code, out), (0, 'open.png: Passed after 1 fix: the box is 10 mm too low (model).\n'))
            # The change redrew the other photo too: its new check carries the person over, settled, and waits
            # for a look on the new model.
            shut = self.cams()['shut.png']
            self.assertEqual(shut['past'][-1]['result'], 'passed')
            self.assertNotIn('result', shut['check'])
            self.assertEqual([(d['n'], d.get('settled')) for d in shut['check']['differences']], [(1, 'a person')])
            code, out, _ = self.trace('verdict', 'research/', 'shut.png', '--passed')
            self.assertEqual(code, 0, out)
            # 8. The part is done.
            code, out, _ = self.trace('verdict', 'research/', '--part', 'P01')
            self.assertEqual(code, 0, out)
            self.assertRegex(out.splitlines()[0], r'^P01: done')
            # 10. The page shows the pair's line.
            page, _, _ = R.build(research)
            self.assertIn('Passed after 1 fix: the box is 10 mm too low (model).', page)


TWO_PARTS = SPEC.replace("""
## Features""", """
- id: P02
  name: wing
  refs: [references/a.png]

## Features""")

LEFT_NONE = 'every difference is fixed or settled: record --passed once the pair shows nothing else'


@need()
class Review(Toy, unittest.TestCase):
    """The second review of the verdict: what settling the last difference says, a difference in one part,
    what a part's line shows, the person not asked yet, a pose with its defaults written out, one call to
    settle something that isn't an inconsistency, and a photo's state."""

    def setUp(self):
        super().setUp()
        with open(os.path.join(self.research, 'spec.md'), 'w') as f:
            f.write(TWO_PARTS)

    def part(self, pid):
        code, out, err = run('verdict', self.research, '--part', pid)
        self.assertEqual(code, 0, out + err)
        return out

    def state(self, photo='a.png'):
        code, out, err = run('verdict', self.research, photo)
        self.assertEqual(code, 0, out + err)
        return out

    def test_settling_the_last_difference_says_to_pass_it_and_doesnt(self):
        self.draw()
        self.verdict('--difference', 'a person in the seat')
        self.assertEqual(self.verdict('--settled', '1', "people aren't modelled"),
                         "a.png: difference 1 settled: people aren't modelled; " + LEFT_NONE)
        self.assertEqual(self.entry()['check']['result'], 'differences')
        self.assertIn('  a.png: Every difference is fixed or settled: record --passed once the pair shows nothing '
                      'else.\n', self.part('P01'))
        self.assertTrue(self.state().startswith('a.png: Every difference is fixed or settled'))
        self.verdict('--passed')
        self.assertNotIn('a.png', self.part('P01'))

    def test_a_difference_in_one_part_holds_back_only_that_part(self):
        for f in ('a.png', 'feat.png', 'near.png'):
            self.draw(f)
            self.verdict('--passed', photo=f)
        self.draw(x=40)                                    # a.png's picture changed: a new check
        self.assertEqual(self.verdict('--difference', 'the wing tip is square', '--part', 'P02'),
                         'a.png: difference 1 recorded in P02')
        self.assertEqual(self.entry()['check']['differences'][0]['part'], 'P02')
        self.assertEqual(self.part('P01'), 'P01: done, every photo of it passed on this model (3)\n')
        self.assertEqual(self.part('P02'), 'P02: not done, 0 of 1 photos passed; left:\n  a.png: Difference 1 '
                                           '(P02), the wing tip is square: found, not fixed yet.\n')
        self.verdict('--difference', 'the panel colour')    # no part: it holds back every part of the photo
        self.assertIn('a.png: Difference 2, the panel colour: found, not fixed yet.', self.part('P01'))
        self.assertIn('Difference 1 (P02)', self.part('P02'))
        self.assertNotIn('Difference 1', self.part('P01'))

    def test_a_part_is_carried_kept_on_again_and_checked_against_spec(self):
        self.draw()
        self.verdict('--difference', 'the wing tip is square', '--part', 'P02')
        self.change_model()
        self.assertIn('a new check carrying difference 1', self.draw(x=40))
        self.assertEqual(self.entry()['check']['differences'][0]['part'], 'P02')
        self.verdict('--fixed', '1', 'model', 'rounded the tip')
        self.verdict('--difference', 'the tip is square again', '--again', '1')
        self.assertEqual(self.entry()['check']['differences'][-1]['part'], 'P02')
        self.assertEqual(self.verdict('--difference', 'x', '--part', 'P09', ok=False),
                         'a.png: refused: spec.md has no part P09')
        self.draw('near.png')
        self.assertEqual(self.verdict('--difference', 'the hatch', '--part', 'P02', photo='near.png'),
                         "near.png: difference 1 recorded in P02; near.png isn't one of P02's photos in spec.md, so "
                         "P02's verdict doesn't count it")
        code, _, err = run('verdict', self.research, 'a.png', '--passed', '--part', 'P01')
        self.assertEqual(code, 2)
        self.assertIn('--part goes with --difference or --settled new', err)

    def test_a_parts_line_shows_the_open_difference_and_the_one_not_fixed(self):
        self.draw()
        self.verdict('--difference', 'the fin is too tall')
        self.verdict('--difference', 'the panel colour')
        self.assertEqual(self.verdict('--open', '2', 'the sources disagree'),
                         'a.png: difference 2 open, to ask the person: the sources disagree')
        out = self.part('P01')
        self.assertEqual(out.splitlines()[0], 'P01: not done, 0 of 3 photos passed, 1 difference to ask the person '
                                              'about; left:')
        self.assertIn('  a.png: Difference 1, the fin is too tall: found, not fixed yet. Difference 2, the panel '
                      'colour: open, to ask the person: the sources disagree.\n', out)
        self.assertNotIn('asked', out)
        self.assertNotIn('waiting', out)

    def test_a_default_written_out_keeps_the_check(self):
        with open(os.path.join(self.tmp, 'view.json'), 'w') as f:
            json.dump({'parts': [{'name': 'body', 'stl': 'body.stl'}], 'params': {'canopy_angle': 0}}, f)
        self.draw()
        self.verdict('--difference', 'the canopy is shut')
        cams = self.cams()
        cams['a.png']['pose'] = {'canopy_angle': 0}
        self.save(cams)
        self.assertIn("the check is carried over", self.draw())
        self.assertEqual(self.verdict('--fixed', '1', 'pose', 'the canopy at 0', ok=False),
                         "a.png: refused: the pose hasn't changed since difference 1 was found")
        cams = self.cams()
        cams['a.png']['pose'] = {'canopy_angle': 60}
        self.save(cams)
        self.assertIn('a new check', self.draw(x=40))
        self.verdict('--fixed', '1', 'pose', 'the canopy open 60')

    def test_settled_new_records_and_settles_in_one_call(self):
        self.draw()
        self.assertEqual(self.verdict('--settled', 'new', 'a person in the seat'),
                         'a.png: difference 1 recorded and settled: a person in the seat; ' + LEFT_NONE)
        d = self.entry()['check']['differences'][0]
        self.assertEqual((d['n'], d['what'], d['settled']), (1, 'a person in the seat', 'a person in the seat'))
        self.verdict('--passed')
        # on a check that passed: it stays passed, and the number goes on
        self.assertEqual(self.verdict('--settled', 'new', 'a ladder', '--part', 'P02'),
                         'a.png: difference 2 recorded and settled in P02: a ladder')
        self.assertEqual(self.entry()['check']['result'], 'passed')
        self.assertEqual(self.entry()['check']['differences'][1]['part'], 'P02')
        self.assertEqual(self.verdict('--settled', 'new', ' ', ok=False),
                         'a.png: refused: --settled new needs what it is')
        self.assertEqual(self.verdict('--settled', 'two', 'x', ok=False),
                         'a.png: refused: --settled takes the number of a difference, not "two"')

    def test_a_photo_alone_says_where_it_stands(self):
        self.assertEqual(self.state(), 'a.png: Not checked on this model yet.\n  No match yet: run trace.py match.\n'
                                       '  Pose: the defaults.\n')
        self.draw()
        self.verdict('--difference', 'the fin is too tall', '--part', 'P01')
        self.verdict('--difference', 'a person')
        self.verdict('--settled', '2', 'not modelled')
        self.verdict('--difference', 'the panel colour')
        self.verdict('--open', '3', 'the sources disagree')
        self.change_model()
        self.draw(x=40)
        self.verdict('--fixed', '1', 'model', 'the fin 20 mm lower')
        lines = self.state().splitlines()
        self.assertEqual(lines[1], '  Match drawn 2026-12-18 10:00:02.')
        self.assertEqual(lines[2], '  Pose: the defaults.')
        self.assertEqual(lines[3:], [
            '  Difference 1 (P01), the fin is too tall: fixed (model): the fin 20 mm lower.',
            '  Difference 2, a person: settled: not modelled.',
            '  Difference 3, the panel colour: open, to ask the person: the sources disagree.'])
        self.change_model()
        self.assertIn('stale: the model changed', self.state())
        self.assertEqual(self.state('rig.png'), 'rig.png: No counterpart in the model: a test rig\n')


if __name__ == '__main__':
    unittest.main()
