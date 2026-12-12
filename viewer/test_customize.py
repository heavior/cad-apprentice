"""Tests for the Customizer's engine (customize.py) with a fake worker, and for the Fusion worker's
parts that run without Fusion (fusion/tools/fusion_preview.py, the run lock in fusion_outputs.py).

    python3 -m unittest test_customize      (from viewer/)
"""
import json, os, re, subprocess, sys, tempfile, textwrap, threading, time, unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / 'fusion' / 'tools'))
import customize
import save_values
import fusion_outputs as fo
import fusion_preview as fp

# A worker that does what the real ones do, fast. The values steer it: "delay" makes it slow,
# "fail" makes it fail, "busy" says the design is busy. Its --params answer is PARAMS below.
FAKE = textwrap.dedent('''
    import json, os, sys, time
    PARAMS = %s
    if sys.argv[2] == '--close':                 # the Fusion worker closing its preview tab
        open(os.path.join(os.getcwd(), 'closed'), 'a').write('x')
        sys.exit(0)
    if sys.argv[2] == '--params':
        print(json.dumps({'params': PARAMS, 'built_with': {}}))
        sys.exit(0)
    out, values = sys.argv[2], json.loads(sys.argv[4])
    open(os.path.join(out, 'started'), 'w').write(json.dumps(values))
    time.sleep(values.get('delay', 0))
    if values.get('fail'):
        r = {'ok': False, 'error': 'it broke at %%s' %% values['width']}
    elif values.get('busy'):
        r = {'ok': False, 'error': 'busy', 'busy': True}
    elif values.get('escape'):
        r = {'ok': True, 'files': [{'stl': '/etc/hosts', 'part': 'x', 'color': None}]}
    else:
        for part in ('body', 'lid'):
            open(os.path.join(out, part + '.stl'), 'w').write('solid x\\nendsolid x\\n')
        r = {'ok': True, 'files': [{'stl': os.path.join(out, p + '.stl'), 'part': p, 'color': None}
                                   for p in ('body', 'lid')], 'seconds': 0.1}
    open(os.path.join(out, 'result.json'), 'w').write(json.dumps(r))
''')

PARAMS = [
    {'name': 'width', 'label': 'Width', 'kind': 'number', 'value': 40, 'low': 10, 'high': 100, 'step': 1},
    {'name': 'delay', 'label': 'Delay', 'kind': 'number', 'value': 0, 'low': 0, 'high': 30, 'step': 0.1},
    {'name': 'fail', 'label': 'Fail', 'kind': 'bool', 'value': False},
    {'name': 'busy', 'label': 'Busy', 'kind': 'bool', 'value': False},
    {'name': 'escape', 'label': 'Escape', 'kind': 'bool', 'value': False},
    {'name': 'shape', 'label': 'Shape', 'kind': 'choice', 'value': 'round',
     'options': [{'value': 'round', 'label': 'Round'}, {'value': 'square', 'label': 'Square'}]},
    {'name': 'text', 'label': 'Text', 'kind': 'text', 'value': 'hi', 'maxlength': 5},
    {'name': 'size', 'label': 'Size', 'kind': 'vector', 'value': [1, 2, 3], 'low': 0, 'high': 10},
]


# A rebuilder in place of scad_run.py and fusion_outputs.py: logs its arguments to rebuilt.log in the
# project, and is steered by files there: rebuild_delay (seconds), rebuild_fail, held (Fusion's run
# says "is already running" while it exists).
FAKE_REBUILD = textwrap.dedent('''
    import json, os, sys, time
    open('rebuilt.log', 'a').write(json.dumps(sys.argv[1:]) + '\\n')
    if os.path.exists('rebuild_delay'):
        time.sleep(float(open('rebuild_delay').read()))
    if sys.argv[1] == 'run' and os.path.exists('held'):
        print('10:00:01 another run (pid 99) is already running; try again when it ends')
        sys.exit(1)
    if os.path.exists('rebuild_fail'):
        print('10:00:01 render: 3 parts')
        print('10:00:02 ERROR: wall.scad line 4: Parser error')
        print('CHECK FAILED')
        sys.exit(1)
    print('10:00:03 DONE')
''')
REBUILD_DIR = tempfile.TemporaryDirectory()
FAKE_REBUILDER = Path(REBUILD_DIR.name) / 'fake_rebuild.py'
FAKE_REBUILDER.write_text(FAKE_REBUILD)
# No test runs the real round or Fusion: every Customizer here rebuilds with the fake.
customize.REBUILDERS = {'openscad': FAKE_REBUILDER, 'fusion': FAKE_REBUILDER}
customize.fusion_running = lambda: True


def rebuilt(project):
    f = Path(project) / 'rebuilt.log'
    return [json.loads(l) for l in f.read_text().splitlines()] if f.exists() else []


def closes(test, c):
    """Close the Customizer when the test ends, after its rebuild: a Save's rebuild thread outlives the
    test otherwise and writes its note into a folder that's being deleted."""
    test.addCleanup(c.close)
    test.addCleanup(lambda: wait_for(lambda: not (c.rebuild_thread and c.rebuild_thread.is_alive()), 'the rebuild to end', 20))


def wait_for(test, what, limit=15):
    end = time.time() + limit
    while time.time() < end:
        if test():
            return
        time.sleep(0.05)
    raise AssertionError('timed out waiting for ' + what)


class Checks(unittest.TestCase):
    def by(self, name):
        return next(p for p in PARAMS if p['name'] == name)

    def test_numbers(self):
        p = self.by('width')
        self.assertIsNone(customize.wrong(p, 40))
        self.assertIsNone(customize.wrong(p, 40.5))          # between steps is fine (D4)
        self.assertEqual(customize.wrong(p, 5), 'at least 10')
        self.assertEqual(customize.wrong(p, 101), 'at most 100')
        self.assertEqual(customize.wrong(p, True), 'a number')
        self.assertEqual(customize.wrong(p, float('nan')), 'a number')
        self.assertEqual(customize.wrong(p, '40'), 'a number')

    def test_other_kinds(self):
        self.assertIsNone(customize.wrong(self.by('fail'), True))
        self.assertEqual(customize.wrong(self.by('fail'), 1), 'true or false')
        self.assertIsNone(customize.wrong(self.by('shape'), 'square'))
        self.assertEqual(customize.wrong(self.by('shape'), 'oval'), 'one of the choices')
        self.assertEqual(customize.wrong(self.by('text'), 'toolong'), 'at most 5 characters')
        self.assertEqual(customize.wrong(self.by('text'), 'a\nb'), 'one line of text')
        self.assertIsNone(customize.wrong(self.by('size'), [0, 5, 10]))
        self.assertEqual(customize.wrong(self.by('size'), [1, 2]), '3 numbers')
        self.assertEqual(customize.wrong(self.by('size'), [1, 2, 11]), 'each at most 10')
        self.assertEqual(customize.wrong(self.by('text'), 5), 'text')
        self.assertEqual(customize.wrong(self.by('size'), 5), '3 numbers')
        self.assertEqual(customize.wrong(self.by('size'), [1, '2', 3]), '3 numbers')
        self.assertEqual(customize.wrong(dict(self.by('width'), kind='slider'), 1),
                         "the panel can't change this kind of parameter. Ask your agent to change it")

    def test_number_choices(self):
        # the page sends 1.0 as 1 (JSON can't tell them apart), so 1 picks the 1.0 option;
        # true is not 1 there
        p = {'name': 'layer', 'label': 'Layer', 'kind': 'choice', 'value': 0.2,
             'options': [{'value': 0.2, 'label': 'fine'}, {'value': 1.0, 'label': 'coarse'},
                         {'value': 3, 'label': 'thick'}]}
        self.assertIsNone(customize.wrong(p, json.loads('1')))
        self.assertIsNone(customize.wrong(p, 3.0))
        self.assertEqual(customize.wrong(p, True), 'one of the choices')
        self.assertEqual(customize.wrong(p, '1'), 'one of the choices')
        got = customize.check([p], {'layer': json.loads('1')})['layer']
        self.assertEqual((got, type(got)), (1.0, float))

    def test_check_takes_only_known_names(self):
        with self.assertRaisesRegex(customize.BadValues, 'no such parameter'):
            customize.check(PARAMS, {'width); import("x': 1})
        with self.assertRaisesRegex(customize.BadValues, 'Width must be at most 100'):
            customize.check(PARAMS, {'width': 1000})
        self.assertEqual(customize.check(PARAMS, {'width': 50}), {'width': 50})

    def test_a_number_too_big_for_a_float(self):
        self.assertFalse(customize.number(10 ** 400))
        with self.assertRaises(customize.BadValues):
            customize.check(PARAMS, {'width': 10 ** 400})

    def test_the_built_value_passes_unchecked(self):
        # The design's own default out of its range is the agent's to fix: it never stops the person
        # changing another value. A new value still must be in range.
        base = {'width': 5}
        self.assertEqual(customize.check(PARAMS, {'width': 5, 'shape': 'square'}, base), {'width': 5, 'shape': 'square'})
        with self.assertRaisesRegex(customize.BadValues, 'at least 10'):
            customize.check(PARAMS, {'width': 6}, base)
        with self.assertRaisesRegex(customize.BadValues, 'at least 10'):
            customize.check(PARAMS, {'width': 5})

    def test_allow_lets_a_value_past_its_limits(self):
        # The person said yes to these names: their range is not checked, their kind still is.
        self.assertEqual(customize.check(PARAMS, {'width': 500}, allow={'width'}), {'width': 500})
        self.assertEqual(customize.check(PARAMS, {'size': [1, 2, 99]}, allow=True), {'size': [1, 2, 99]})
        with self.assertRaisesRegex(customize.BadValues, 'Delay must be at most 30'):
            customize.check(PARAMS, {'width': 500, 'delay': 31}, allow={'width'})
        with self.assertRaisesRegex(customize.BadValues, 'Width must be a number'):
            customize.check(PARAMS, {'width': 'wide'}, allow=True)
        with self.assertRaisesRegex(customize.BadValues, 'at most 5 characters'):
            customize.check(PARAMS, {'text': 'toolong'}, allow=True)

    def test_outside_names_only_a_broken_limit(self):
        self.assertEqual(customize.outside(self.by('width'), 5), 'at least 10')
        self.assertEqual(customize.outside(self.by('width'), 101), 'at most 100')
        self.assertIsNone(customize.outside(self.by('width'), 50))
        self.assertIsNone(customize.outside(self.by('width'), 'wide'), 'the wrong kind is not a limit')
        self.assertEqual(customize.outside(self.by('size'), [1, 2, 11]), 'each at most 10')
        self.assertIsNone(customize.outside(self.by('text'), 'toolong'), 'a length is not a limit to push')

    def test_an_unknown_kind_is_refused(self):
        rows = [dict(self.by('width'), kind='slider')]
        with self.assertRaisesRegex(customize.BadValues,
                                    "^Width: the panel can't change this kind of parameter. Ask your agent to change it$"):
            customize.check(rows, {'width': 3})
        # Its built value still passes: one row the panel can't change never blocks the others.
        self.assertEqual(customize.check(rows, {'width': 40}, {'width': 40}), {'width': 40})

    def test_a_problem_row_takes_no_value(self):
        rows = PARAMS + [{'name': 'gap', 'label': 'Gap', 'kind': 'problem', 'value': None, 'problem': 'its range is wrong'}]
        with self.assertRaisesRegex(customize.BadValues, "Gap: can't be set here: its range is wrong"):
            customize.check(rows, {'gap': 3})

    def test_a_vector_with_no_value(self):
        self.assertEqual(customize.wrong({'name': 'v', 'label': 'V', 'kind': 'vector', 'value': None}, [1]), '0 numbers')


class Find(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def script(self, name, preview=True):
        d = self.p / 'scripts' / 'fusion' / name
        d.mkdir(parents=True)
        (d / 'build.py').write_text('cad_apprentice.preview(VALUES)\n' if preview else 'pass\n')
        return d

    def test_none(self):
        self.assertTrue(customize.find(self.p)['none'])

    def test_one_scad(self):
        (self.p / 'box.scad').write_text('w = 1;')
        d = customize.find(self.p)
        self.assertEqual((d['kind'], d['design']), ('openscad', 'box.scad'))

    def test_fusion_needs_preview_mode(self):
        self.script('old', preview=False)
        d = customize.find(self.p)
        self.assertEqual(d['short'], 'Add a preview mode')
        self.assertIn('scripts/fusion/old', d['why'])
        self.script('block')
        d = customize.find(self.p)
        self.assertEqual((d['kind'], d['design']), ('fusion', 'scripts/fusion/block/build.py'))

    def test_fusion_code_under_any_name(self):
        # The build code is any .py beside the entry file with a preview mode, like build_bridge.py.
        d = self.p / 'scripts' / 'fusion' / 'Bridge'
        d.mkdir(parents=True)
        (d / 'Bridge.py').write_text('# PREVIEW_READY, cad_apprentice.preview( named in a comment\n')
        (d / 'helpers.py').write_text('pass\n')
        (d / 'build_bridge.py').write_text('cad_apprentice.preview(VALUES)\n')
        self.assertEqual(customize.find(self.p)['design'], 'scripts/fusion/Bridge/build_bridge.py')
        self.assertEqual(customize.find(self.p, {'customize': {'fusion': 'Bridge'}})['design'],
                         'scripts/fusion/Bridge/build_bridge.py')

    def test_two_designs_need_view_json(self):
        (self.p / 'a.scad').write_text('')
        self.script('block')
        self.assertIn('more than one design', customize.find(self.p)['why'])
        d = customize.find(self.p, {'customize': {'fusion': 'block'}})
        self.assertEqual(d['kind'], 'fusion')
        d = customize.find(self.p, {'customize': {'openscad': 'a.scad', 'built_with': {'w': 2}}})
        self.assertEqual((d['kind'], d['built_with']), ('openscad', {'w': 2}))

    def test_view_json_mistakes(self):
        self.assertIn('not a .scad file', customize.find(self.p, {'customize': {'openscad': '../x.scad'}})['why'])
        self.assertIn('has no build code', customize.find(self.p, {'customize': {'fusion': 'nope'}})['why'])
        self.assertIn('must be an object', customize.find(self.p, {'customize': 'a.scad'})['why'])
        self.assertIn('view.json must be an object', customize.find(self.p, ['a.scad'])['why'])


class Engine(unittest.TestCase):
    """The render thread with the fake worker: newest wins, errors keep the last model, cancel, notes."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)          # cleanups run last first: the Customizer closes before this
        self.p = Path(self.tmp.name)
        (self.p / 'box.scad').write_text('width = 40;')
        worker = self.p.parent / ('fake_worker_%s.py' % self.p.name)
        worker.write_text(FAKE % repr(PARAMS))
        self.addCleanup(worker.unlink)
        self.worker = worker
        self.c = customize.Customizer(self.p, lambda: None, workers={'openscad': worker, 'fusion': worker})
        closes(self, self.c)

    def idle(self, limit=15):
        wait_for(lambda: self.c.state == 'idle' and self.c.handled == self.c.asked, 'the render', limit)
        return self.c.status()

    def notes(self):
        return sorted((self.p / 'notes').glob('*.json')) if (self.p / 'notes').is_dir() else []

    def test_status_before_any_change(self):
        s = self.c.status()
        self.assertTrue(s['available'])
        self.assertEqual(s['values'], s['baseline'])
        self.assertFalse(s['previewing'])
        self.assertFalse(s['stale'])

    def test_render_and_back_to_baseline(self):
        self.c.set_values({'width': 55})
        s = self.idle()
        self.assertTrue(s['last']['ok'])
        self.assertTrue(s['previewing'])
        self.assertEqual(s['shown']['width'], 55)
        self.assertFalse(s['stale'])
        scene = self.c.swap({'parts': [{'name': 'Body', 'stl': 'stl/body.stl'}, {'name': 'Gone', 'stl': 'stl/gone.stl'}]})
        names = [p['name'] for p in scene['parts']]
        self.assertEqual(names, ['Body', 'lid'])                 # a part with no preview file drops out
        self.assertTrue(scene['parts'][0]['stl'].startswith('out/preview/'))
        self.c.set_values({'width': 40})                         # the built value again
        s = self.idle()
        self.assertFalse(s['previewing'])
        self.assertIsNone(s['last'])

    def test_newest_values_win(self):
        self.c.set_values({'width': 20, 'delay': 5})
        wait_for(lambda: self.c.state == 'rendering', 'the first render to start')
        t0 = time.time()
        self.c.set_values({'width': 30, 'delay': 0})
        s = self.idle()
        self.assertLess(time.time() - t0, 4.5, 'the slow render was not stopped')
        self.assertEqual(s['shown']['width'], 30)
        self.assertTrue(s['last']['ok'])

    def test_an_error_keeps_the_last_good_model(self):
        self.c.set_values({'width': 60})
        self.idle()
        self.c.set_values({'width': 70, 'fail': True})
        s = self.idle()
        self.assertFalse(s['last']['ok'])
        self.assertIn('it broke at 70', s['last']['error'])
        self.assertEqual(s['shown']['width'], 60)                 # still the last good one
        self.assertTrue(s['stale'])
        # The note is written just after the state turns idle, outside the lock: wait for it.
        wait_for(lambda: any('it broke at 70' in f.read_text() for f in self.notes()), 'a note telling the agent of the error', 5)

    def test_busy_answer_is_not_a_note(self):
        self.c.set_values({'busy': True})
        s = self.idle()
        self.assertTrue(s['last'].get('busy'))
        self.assertEqual(self.notes(), [])

    def test_worker_cannot_point_outside_its_folder(self):
        self.c.set_values({'escape': True})
        s = self.idle()
        self.assertIn('outside its folder', s['last']['error'])
        self.assertFalse(s['previewing'])

    def test_cancel(self):
        self.c.set_values({'width': 22, 'delay': 10})
        wait_for(lambda: self.c.state == 'rendering', 'the render to start')
        self.c.stop_render()
        s = self.idle(6)
        self.assertTrue(s['last']['cancelled'])
        self.assertTrue(s['stale'])
        self.assertEqual(s['values']['width'], 22)               # the panel keeps the values

    def test_bad_values_are_refused(self):
        with self.assertRaises(customize.BadValues):
            self.c.set_values({'width': 5})
        self.assertEqual(self.c.asked, 0)

    def test_outside_values_need_the_persons_yes(self):
        with self.assertRaisesRegex(customize.BadValues, 'at most 100'):
            self.c.set_values({'width': 150})
        with self.assertRaisesRegex(customize.BadValues, 'expected'):
            self.c.set_values({'width': 150}, 'width')
        with self.assertRaisesRegex(customize.BadValues, 'expected'):
            self.c.set_values({'width': 150}, [3])
        self.assertEqual(self.c.asked, 0)
        with mock.patch.object(customize, 'NOTE_AFTER', 0.3):
            self.c.set_values({'width': 150}, ['width'])
            s = self.idle()
            self.assertEqual(s['shown']['width'], 150)
            wait_for(lambda: self.notes(), 'the values note', 5)
        n = json.loads(self.notes()[-1].read_text())
        self.assertEqual((n['values'], n['outside']), ({'width': 150}, {'width': 'at most 100'}))
        self.assertTrue(n['text'].endswith(" Outside the design's limits, by the person's choice: "
                                           "width (the design wants at most 100)."), n['text'])
        # The page sends the yes with each POST: another change still builds with it, and a name with
        # no yes is checked as before.
        self.c.set_values({'width': 150, 'shape': 'square'}, ['width'])
        shown = self.idle()['shown']
        self.assertEqual((shown['width'], shown['shape']), (150, 'square'))
        with self.assertRaisesRegex(customize.BadValues, 'Delay must be at most 30'):
            self.c.set_values({'width': 150, 'delay': 99}, ['width'])
        # The page reads which values had their yes (a reload asks again only for the others).
        self.assertEqual(self.c.status()['allow'], ['width'])
        # A POST with only the changed names keeps the yes for a held value it doesn't touch.
        self.c.set_values({'shape': 'round'}, [])
        s = self.idle()
        self.assertEqual((s['allow'], s['shown']['width']), (['width'], 150))
        # A build checks with the yes it was asked with, not one a later request brought.
        self.c.handle(self.c.asked, {'width': 150}, set())
        self.assertEqual(self.c.status()['last']['short'], 'Design changed')
        self.c.set_values({'width': 50})
        self.assertEqual(self.idle()['allow'], [])

    def test_tell_writes_a_note_now(self):
        self.c.set_values({'width': 45, 'shape': 'square'})
        self.idle()
        f = self.c.tell()
        n = json.loads(Path(f).read_text())
        self.assertEqual(n['kind'], 'customizer')
        self.assertTrue(n['asked'])
        self.assertTrue(n['rendered'])
        self.assertEqual(n['values'], {'width': 45, 'shape': 'square'})

    def test_tell_with_no_design(self):
        (self.p / 'box.scad').unlink()
        with self.assertRaisesRegex(customize.BadValues, 'no design to customize'):
            self.c.tell()
        self.assertEqual(self.notes(), [])

    def test_a_design_change_alone_writes_no_note(self):
        # The design's own change renders the person's values again (D17), but they were told of
        # already: no second values note.
        with mock.patch.object(customize, 'NOTE_AFTER', 0.2):
            self.c.set_values({'width': 47})
            self.idle()
            wait_for(lambda: self.notes(), 'the values note', 5)
            self.touch_design()
            self.c.status()
            self.idle()
            time.sleep(0.6)
        self.assertEqual(len(self.notes()), 1)

    def test_scene_names_the_values_it_shows(self):
        self.c.set_values({'width': 52})
        self.idle()
        scene = self.c.swap({'parts': [{'name': 'Body', 'stl': 'stl/body.stl'}]})
        self.assertEqual(scene['customizer_values']['width'], 52)

    def test_close_twice(self):
        self.c.set_values({'width': 22, 'delay': 20})
        wait_for(lambda: self.c.proc is not None and self.c.state == 'rendering', 'the render to start')
        proc = self.c.proc
        self.c.close()
        self.c.close()                                           # the idle timer and the shutdown
        self.assertIsNotNone(proc.poll())

    def test_note_after_the_values_rest(self):
        with mock.patch.object(customize, 'NOTE_AFTER', 0.3):
            self.c.set_values({'width': 47})
            self.idle()
            wait_for(lambda: self.notes(), 'the values note', 5)
        n = json.loads(self.notes()[-1].read_text())
        self.assertEqual(n['values'], {'width': 47})
        self.assertFalse(n['asked'])

    def test_preview_folders_are_pruned(self):
        for w in (11, 12, 13, 14):
            self.c.set_values({'width': w})
            self.idle()
        top = self.p / 'out' / 'preview'
        # The old folders go just after the state turns idle, outside the lock: wait for them.
        wait_for(lambda: len(list(top.iterdir())) <= customize.KEEP, 'the old folders deleted', 5)
        kept = sorted(int(p.name) for p in top.iterdir())
        newest = max(kept)
        self.assertTrue((self.p / 'out' / 'preview' / str(newest) / 'body.stl').exists())   # the one on screen stays
        self.assertIn(str(newest), self.c.files[0]['stl'])

    def test_design_change_renders_again(self):
        self.c.set_values({'width': 33})
        self.idle()
        before = self.c.asked
        time.sleep(0.01)
        (self.p / 'box.scad').write_text('width = 40; // changed')
        self.c.status()                                          # the page's next poll
        self.assertEqual(self.c.asked, before + 1)
        s = self.idle()
        self.assertTrue(s['last']['ok'])

    def touch_design(self):
        time.sleep(0.01)
        (self.p / 'box.scad').write_text('width = 40; // changed %s' % time.time())

    def test_renamed_parameter_drops_out(self):
        # D17: the design renames width while the person has it changed; the old name is never sent again
        self.c.set_values({'width': 33, 'shape': 'square'})
        self.idle()
        renamed = [dict(p, name='breadth') if p['name'] == 'width' else p for p in PARAMS]
        self.worker.write_text(FAKE % repr(renamed))
        self.touch_design()
        self.c.status()
        s = self.idle()
        self.assertNotIn('width', s['values'])
        self.assertEqual(s['values']['breadth'], 40)
        self.assertEqual(s['values']['shape'], 'square')
        self.assertTrue(s['last']['ok'])
        self.assertFalse(s['stale'])
        newest = max((self.p / 'out' / 'preview').iterdir(), key=lambda f: int(f.name))
        self.assertNotIn('width', json.loads((newest / 'started').read_text()))

    def test_new_range_refuses_a_value(self):
        self.c.set_values({'width': 90})
        self.idle()
        narrower = [dict(p, high=50) if p['name'] == 'width' else p for p in PARAMS]
        self.worker.write_text(FAKE % repr(narrower))
        self.touch_design()
        self.c.status()
        s = self.idle()
        self.assertIn('the design changed: Width must be at most 50', s['last']['error'])

    def test_cancel_does_not_stick(self):
        self.c.stop_render()                                     # nothing to stop: no effect
        self.c.set_values({'width': 50})
        self.assertTrue(self.idle()['last']['ok'])
        self.c.set_values({'width': 22, 'delay': 10})
        wait_for(lambda: self.c.state == 'rendering', 'the render to start')
        self.c.stop_render()
        self.assertTrue(self.idle(6)['last']['cancelled'])
        self.touch_design()                                      # D17 renders again: not cancelled
        self.c.status()
        wait_for(lambda: self.c.state == 'rendering', 'the render after the design changed')
        self.c.set_values({'width': 23, 'delay': 0})
        self.assertTrue(self.idle()['last']['ok'])

    def test_cancel_while_waiting_for_the_agent(self):
        (self.p / 'out').mkdir()
        sleeper = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])
        self.addCleanup(lambda: (sleeper.kill(), sleeper.wait()))
        (self.p / 'out' / 'running').write_text('%d\n' % sleeper.pid)
        with mock.patch.object(customize, 'BUSY_EVERY', 0.1):
            self.c.set_values({'width': 66})
            wait_for(lambda: self.c.state == 'busy', 'the busy state')
            self.c.stop_render()
            s = self.idle(5)
        self.assertEqual(s['last']['error'], 'stopped before it started')

    def test_note_waits_for_the_newest_values(self):
        with mock.patch.object(customize, 'NOTE_AFTER', 0.5):
            self.c.set_values({'width': 47})
            self.idle()
            self.c.set_values({'width': 48, 'delay': 1.5})       # the person moved on: no note for 47
            time.sleep(1)
            self.assertEqual(self.notes(), [])
            self.idle()
            wait_for(lambda: self.notes(), 'the note for 48', 5)
        self.assertEqual(json.loads(self.notes()[-1].read_text())['values'], {'width': 48, 'delay': 1.5})

    def test_error_noted_once(self):
        for w in (70, 71, 70):
            self.c.set_values({'width': w, 'fail': w == 70})
            self.idle()
        errs = [n for n in map(lambda f: json.loads(f.read_text()), self.notes()) if 'error' in n]
        self.assertEqual(len(errs), 1)

    def test_a_broken_design_is_read_once(self):
        count = self.p / 'count'
        self.worker.write_text('import sys\nopen(%r, "a").write("x")\nsys.exit("parse error")\n' % str(count))
        self.touch_design()
        for _ in range(3):
            s = self.c.status()
        self.assertFalse(s['available'])
        self.assertIn('parse error', s['why'])
        self.assertEqual(count.read_text(), 'x')

    def test_close_ends_a_running_worker(self):
        self.c.set_values({'width': 22, 'delay': 20})
        wait_for(lambda: self.c.proc is not None and self.c.state == 'rendering', 'the render to start')
        proc = self.c.proc
        self.c.close()
        self.assertIsNotNone(proc.poll())

    def test_kill_escalates(self):
        stubborn = subprocess.Popen([sys.executable, '-c', 'import signal, time, sys\n'
                                     'signal.signal(signal.SIGTERM, signal.SIG_IGN)\n'
                                     'print("ready", flush=True)\ntime.sleep(30)'],
                                    stdout=subprocess.PIPE, start_new_session=True)
        self.addCleanup(stubborn.stdout.close)
        stubborn.stdout.readline()
        with mock.patch.object(customize, 'KILL_AFTER', 0.5):
            self.c.kill(stubborn, 0.5)
        self.assertEqual(stubborn.returncode, -9)

    def test_folder_numbers_go_on(self):
        (self.p / 'out' / 'preview' / '7').mkdir(parents=True)
        c = customize.Customizer(self.p, lambda: None, workers={'openscad': self.worker, 'fusion': self.worker})
        closes(self, c)
        self.assertEqual(c.first_folder(), 7)
        c.set_values({'width': 12})
        wait_for(lambda: c.state == 'idle' and c.handled == c.asked, 'the render')
        self.assertTrue((self.p / 'out' / 'preview' / '8' / 'body.stl').exists())

    def test_a_worker_with_no_result(self):
        self.c.set_values({'width': 61})
        self.idle()
        self.worker.write_text(FAKE.replace("if sys.argv[2] == '--params':",
                                            "if sys.argv[2] not in ('--params', '--close'):\n    sys.exit('out of memory')\nif sys.argv[2] == '--params':", 1) % repr(PARAMS))
        self.c.set_values({'width': 62})
        s = self.idle()
        self.assertIn('without a result: out of memory', s['last']['error'])
        self.assertEqual(s['shown']['width'], 61)
        wait_for(lambda: any('error' in json.loads(n.read_text()) for n in self.notes()), 'the error note', 5)

    def test_a_slow_step_builds_and_goes_to_the_agent(self):
        # A Fusion preview goes on past a step's time limit (fusion/rules.md § Speed): the model shows,
        # and Tell my agent sends the slow steps with the values that made them slow.
        self.worker.write_text(FAKE.replace("'seconds': 0.1}",
                                            "'seconds': 0.1, 'slow': ['Hanger web: took 9.0 s, over its time limit of 2 s']}", 1) % repr(PARAMS))
        self.c.set_values({'width': 63})
        s = self.idle()
        self.assertTrue(s['last']['ok'])
        self.assertEqual(s['last']['slow'], ['Hanger web: took 9.0 s, over its time limit of 2 s'])
        self.assertEqual(s['shown']['width'], 63)
        n = json.loads(Path(self.c.tell()).read_text())
        self.assertEqual(n['fix'], customize.SLOW_SHORT)
        self.assertIn('Hanger web: took 9.0 s', n['error'])
        self.assertIn('b.allow(seconds, why)', n['error'])
        self.assertEqual(n['all_values']['width'], 63)
        # The next preview with no slow step clears it: Tell my agent is the values note again.
        self.worker.write_text(FAKE % repr(PARAMS))
        self.c.set_values({'width': 64})
        s = self.idle()
        self.assertNotIn('slow', s['last'])
        self.assertNotIn('fix', json.loads(Path(self.c.tell()).read_text()))

    def test_params_that_are_not_json(self):
        self.worker.write_text('print("Warning: something")\nprint("[1, 2]")\n')
        self.touch_design()
        s = self.c.status()
        self.assertFalse(s['available'])
        self.assertIn('not an object', s['why'])
        self.worker.write_text('print("{not json")\n')
        self.touch_design()
        self.assertIn("couldn't read the parameters", self.c.status()['why'])

    def test_a_worker_that_cannot_start(self):
        with mock.patch.object(self.c, 'python', '/no/such/python'):
            self.touch_design()
            s = self.c.status()
        self.assertFalse(s['available'])
        self.assertIn("couldn't start the worker", s['why'])

    def test_busy_waits_for_the_agents_openscad_round(self):
        (self.p / 'out').mkdir()
        sleeper = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])
        self.addCleanup(lambda: (sleeper.kill(), sleeper.wait()))
        (self.p / 'out' / 'running').write_text('%d\n' % sleeper.pid)
        with mock.patch.object(customize, 'BUSY_EVERY', 0.1):
            self.c.set_values({'width': 66})
            wait_for(lambda: self.c.state == 'busy', 'the busy state')
            self.assertEqual(self.c.status()['busy_why'], customize.WAIT_AGENT)
            sleeper.kill()
            sleeper.wait()
            s = self.idle()
        self.assertTrue(s['last']['ok'])


    # ---- Save (D37)

    def test_save_rows_list_what_differs_from_the_file(self):
        self.c.set_values({'width': 55, 'text': 'hey'})
        self.idle()
        a = self.c.save_rows()
        self.assertEqual([(r['name'], r['file'], r['yours'], r['why']) for r in a['rows']],
                         [('width', 40, 55, None), ('text', 'hi', 'hey', "it's set inside the code, not in the list at the top")])
        self.assertEqual((a['design'], a['busy'], a['unbuilt']), ('box.scad', '', False))
        # The page's values not sent yet (Update live off) count too, and aren't built.
        a = self.c.save_rows(values={'width': 60})
        self.assertEqual(a['rows'][0]['yours'], 60)
        self.assertTrue(a['unbuilt'])
        # Out of range is the person's choice to save; the row says so. The wrong kind is still refused.
        a = self.c.save_rows(values={'width': 5})
        self.assertEqual((a['rows'][0]['yours'], a['rows'][0]['outside']), (5, 'at least 10'))
        self.assertIsNone(self.c.save_rows()['rows'][0]['outside'])
        with self.assertRaises(customize.BadValues):
            self.c.save_rows(values={'width': 'wide'})

    def test_save_writes_the_file_and_renders_nothing(self):
        self.c.set_values({'width': 55, 'text': 'hey'})
        self.idle()
        asked = self.c.asked
        a = self.c.save({'width': 55, 'text': 'hey'}, {'width': 40, 'text': 'hi'})
        self.assertEqual((a['saved'], a['agent']), (['width'], ['text']))
        self.assertEqual((self.p / 'box.scad').read_text(), 'width = 55;')
        n = json.loads((self.p / a['note']).read_text())
        self.assertEqual(n['saved'], {'width': {'from': 40, 'to': 55}})
        self.assertEqual(n['not_written']['text']['why'], "it's set inside the code, not in the list at the top")
        self.assertIn('yours to change', n['text'])
        time.sleep(0.6)
        self.assertEqual(self.c.asked, asked, 'the Save started a render')
        self.assertEqual(len(self.notes()), 1, 'a note besides the save note')

    def test_save_writes_a_value_past_its_limits(self):
        a = self.c.save({'width': 150}, {'width': 40})
        self.assertEqual(a['saved'], ['width'])
        self.assertEqual((self.p / 'box.scad').read_text(), 'width = 150;')
        with self.assertRaises(customize.BadValues):
            self.c.save({'width': 'wide'}, {'width': 150})
        self.assertEqual((self.p / 'box.scad').read_text(), 'width = 150;')

    def test_save_into_a_file_that_moved(self):
        self.c.set_values({'width': 55})
        self.idle()
        (self.p / 'box.scad').write_text('width = 50;')
        with self.assertRaises(customize.FileChanged) as e:
            self.c.save({'width': 55}, {'width': 40})
        self.assertEqual([(r['name'], r['file']) for r in e.exception.rows], [('width', 50)])
        self.assertEqual((self.p / 'box.scad').read_text(), 'width = 50;')

    def test_save_keeps_what_the_parts_were_built_with(self):
        # OpenSCAD reads the built values from view.json: the saved name keeps the old one until the next round.
        (self.p / 'view.json').write_text(json.dumps({'parts': [], 'customize': {'openscad': 'box.scad'}}))
        c = customize.Customizer(self.p, lambda: json.loads((self.p / 'view.json').read_text()),
                                 workers={'openscad': self.worker, 'fusion': self.worker})
        closes(self, c)
        c.save({'width': 60}, {'width': 40})
        self.assertEqual(json.loads((self.p / 'view.json').read_text())['customize']['built_with'], {'width': 40})


class Rebuild(unittest.TestCase):
    """Save builds the saved parts again (#8): the agent's own round, run by the viewer, then a note."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.p = Path(self.tmp.name)
        (self.p / 'box.scad').write_text('width = 40;')
        worker = self.p.parent / ('fake_worker_%s.py' % self.p.name)
        worker.write_text(FAKE % repr(PARAMS))
        self.addCleanup(worker.unlink)
        self.worker = worker
        self.c = self.customizer()

    def customizer(self, **kw):
        c = customize.Customizer(self.p, lambda: None, workers={'openscad': self.worker, 'fusion': self.worker}, **kw)
        self.addCleanup(c.close)
        self.addCleanup(lambda: wait_for(lambda: not (c.rebuild_thread and c.rebuild_thread.is_alive()), 'the rebuild to end', 20))
        return c

    def done(self, c=None, limit=15):
        c = c or self.c
        wait_for(lambda: (c.rebuild or {}).get('state') in ('done', 'failed') and not c.rebuilding, 'the rebuild', limit)
        wait_for(lambda: self.note('rebuild'), 'the rebuild note', 5)
        return c.status()['rebuild']

    def note(self, kind):
        found = [json.loads(f.read_text()) for f in sorted((self.p / 'notes').glob('*.json'))] \
            if (self.p / 'notes').is_dir() else []
        found = [n for n in found if n.get('kind') == kind]
        return found[-1] if found else None

    def test_save_rebuilds_the_parts_and_tells_the_agent(self):
        (self.p / 'rebuild_delay').write_text('0.5')
        a = self.c.save({'width': 55}, {'width': 40})
        self.assertTrue(a['rebuilding'])
        self.assertEqual(a['rebuild']['state'], 'running')
        save = self.note('customizer')
        self.assertTrue(save['rebuilding'])
        self.assertIn('wait for its "rebuild" note', save['what_to_do'])
        r = self.done()
        self.assertEqual(r['state'], 'done')
        self.assertIsNone(r['error'])
        self.assertIsNotNone(r['ago'])
        self.assertEqual(rebuilt(self.p), [[str((self.p / 'box.scad').resolve()), 'round', '--quiet']])
        n = self.note('rebuild')
        self.assertEqual((n['ok'], n['engine'], n['design']), (True, 'openscad', 'box.scad'))
        self.assertIn('Nothing to build', n['what_to_do'])
        self.assertNotIn('log_tail', n)
        self.assertNotIn('--prune', n['what_to_do'])

    def test_values_left_for_the_agent_start_no_rebuild(self):
        # "text" is set inside the code: the agent's round builds everything, so the viewer doesn't race it.
        a = self.c.save({'width': 55, 'text': 'hey'}, {'width': 40, 'text': 'hi'})
        self.assertFalse(a['rebuilding'])
        self.assertIsNone(a['rebuild'])
        self.assertIn('Run a normal round', self.note('customizer')['what_to_do'])
        time.sleep(0.5)
        self.assertEqual(rebuilt(self.p), [])

    def test_a_failed_rebuild_says_why_and_carries_the_log(self):
        (self.p / 'rebuild_fail').write_text('')
        self.c.save({'width': 55}, {'width': 40})
        r = self.done()
        self.assertEqual(r['state'], 'failed')
        self.assertEqual(r['error'], 'ERROR: wall.scad line 4: Parser error')   # not CHECK FAILED, no time
        n = self.note('rebuild')
        self.assertFalse(n['ok'])
        self.assertIn('Parser error', n['text'])
        self.assertIn('CHECK FAILED', n['log_tail'])
        self.assertIn('Read log_tail', n['what_to_do'])

    def test_previews_wait_for_the_rebuild(self):
        (self.p / 'rebuild_delay').write_text('1.5')
        self.c.save({'width': 55}, {'width': 40})
        d = self.c.design()
        self.assertEqual(self.c.busy(d), customize.WAIT_REBUILD)
        self.assertTrue(self.c.save_rows(values={'width': 60})['rebuilding'])
        self.assertFalse(self.c.save_rows(values={'width': 60})['busy'], 'the rebuild is not the agent')
        self.c.set_values({'width': 60})
        wait_for(lambda: self.c.state == 'busy', 'the preview to wait')
        self.assertEqual(self.c.status()['busy_why'], customize.WAIT_REBUILD)
        self.done()
        wait_for(lambda: self.c.state == 'idle' and self.c.handled == self.c.asked, 'the preview after the rebuild')
        self.assertEqual(self.c.status()['shown']['width'], 60)
        self.assertEqual(self.c.busy(d), '')

    def test_a_save_during_a_rebuild_builds_once_more(self):
        (self.p / 'rebuild_delay').write_text('1')
        self.c.save({'width': 55}, {'width': 40})
        wait_for(lambda: len(rebuilt(self.p)) == 1, 'the first rebuild')
        a = self.c.save({'width': 66}, {'width': 55})
        self.assertTrue(a['rebuilding'])
        self.done(limit=20)
        self.assertEqual(len(rebuilt(self.p)), 2, 'the second Save was not built')
        self.assertEqual(len([f for f in (self.p / 'notes').glob('*.json')
                              if json.loads(f.read_text()).get('kind') == 'rebuild']), 1, 'one rebuild note for both')

    def test_a_save_during_a_rebuild_of_the_same_file_builds_once(self):
        # The second Save wrote what the first already had: nothing new to build.
        (self.p / 'rebuild_delay').write_text('1')
        self.c.save({'width': 55}, {'width': 40})
        wait_for(lambda: len(rebuilt(self.p)) == 1, 'the first rebuild')
        with self.c.cv:
            self.c.start_rebuild(self.c.design())
        self.done(limit=20)
        self.assertEqual(len(rebuilt(self.p)), 1)

    def test_the_agent_editing_the_design_during_a_rebuild_builds_once_more(self):
        # No second Save: the file still moved, so "the parts match the design file" would be false.
        (self.p / 'rebuild_delay').write_text('1')
        self.c.save({'width': 55}, {'width': 40})
        wait_for(lambda: len(rebuilt(self.p)) == 1, 'the first rebuild')
        (self.p / 'box.scad').write_text('width = 70;')
        self.done(limit=20)
        self.assertEqual(len(rebuilt(self.p)), 2, 'the agent\'s edit was not built')

    def test_the_save_note_comes_before_the_rebuild_note(self):
        # A rebuild that fails at once must not get its note out ahead of the save note.
        c = self.customizer(rebuilders={'openscad': self.p / 'missing.py', 'fusion': self.p / 'missing.py'})
        c.save({'width': 55}, {'width': 40})
        self.done(c)
        kinds = [json.loads(f.read_text())['kind'] for f in
                 sorted((self.p / 'notes').glob('*.json'), key=lambda f: (f.stat().st_mtime_ns, f.name))]
        self.assertEqual(kinds, ['customizer', 'rebuild'])

    def test_the_viewer_stopping_mid_rebuild_tells_the_agent(self):
        (self.p / 'rebuild_delay').write_text('2')
        self.c.save({'width': 55}, {'width': 40})
        wait_for(lambda: len(rebuilt(self.p)) == 1, 'the rebuild to start')
        self.c.close()
        n = self.note('rebuild')
        self.assertTrue(n['interrupted'])
        self.assertFalse(n['ok'])
        self.assertIn('Run a normal round', n['what_to_do'])
        wait_for(lambda: not self.c.rebuilding, 'the build to end', 10)   # its thread writes no second note
        self.assertEqual(len([f for f in (self.p / 'notes').glob('*.json')
                              if json.loads(f.read_text()).get('kind') == 'rebuild']), 1)

    def test_an_ok_rebuild_without_pictures_says_so(self):
        # A round passes without a browser for the pictures; the note mustn't say they match.
        tail = '12:00:01 pictures: not drawn: the pictures need playwright\n12:00:02 DONE'
        n = json.loads(self.c.rebuild_note(self.c.design(), True, 3, None, tail).read_text())
        self.assertEqual(n['pictures_not_drawn'], ['pictures: not drawn: the pictures need playwright'])
        self.assertIn('pictures were not drawn', n['what_to_do'])
        self.assertNotIn('parts, pictures and view.json match', n['what_to_do'])

    def test_stopping_just_after_a_rebuild_waits_for_its_note(self):
        # The build ended but its note isn't written yet: close() waits for it.
        real = self.c.rebuild_note
        def slow(*a):
            time.sleep(1)
            return real(*a)
        self.c.rebuild_note = slow
        self.c.save({'width': 55}, {'width': 40})
        wait_for(lambda: (self.c.rebuild or {}).get('state') == 'done', 'the build to end', 15)
        self.c.close()
        n = self.note('rebuild')
        self.assertIsNotNone(n, 'the viewer stopped before the rebuild note was written')
        self.assertTrue(n['ok'])

    def test_a_crashing_rebuild_still_ends(self):
        c = self.customizer(rebuilders={'openscad': self.p / 'missing.py', 'fusion': self.p / 'missing.py'})
        c.save({'width': 55}, {'width': 40})
        r = self.done(c)
        self.assertEqual(r['state'], 'failed')
        self.assertTrue(r['error'])


class FusionRebuild(unittest.TestCase):
    """A Fusion design's rebuild: fusion_outputs run --mode saved, then collect, never --prune."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.p = Path(self.tmp.name)
        d = self.p / 'scripts' / 'fusion' / 'block'
        d.mkdir(parents=True)
        (d / 'build.py').write_text("PARAMS = [\n    ('width', '40 mm', 'mm', 'Width'),\n]\ncad_apprentice.preview(VALUES)\n")
        worker = self.p.parent / ('fake_fusion_rb_%s.py' % self.p.name)
        worker.write_text(FAKE % repr(PARAMS))
        self.addCleanup(worker.unlink)
        self.worker = worker
        runs = self.p / 'fusion-runs'
        runs.mkdir()
        for patch in (mock.patch.object(customize, 'fusion_scripts', lambda: runs),
                      mock.patch.object(customize, 'REBUILD_RETRY', 0.2)):
            patch.start()
            self.addCleanup(patch.stop)

    def customizer(self, up=True):
        c = customize.Customizer(self.p, lambda: None, workers={'openscad': self.worker, 'fusion': self.worker},
                                 fusion_up=lambda: up)
        self.addCleanup(c.close)
        self.addCleanup(lambda: wait_for(lambda: not (c.rebuild_thread and c.rebuild_thread.is_alive()), 'the rebuild to end', 20))
        return c

    def finish(self, c):
        wait_for(lambda: (c.rebuild or {}).get('state') in ('done', 'failed') and not c.rebuilding, 'the rebuild')
        wait_for(lambda: list((self.p / 'notes').glob('*.json')) and any(
            json.loads(f.read_text()).get('kind') == 'rebuild' for f in (self.p / 'notes').glob('*.json')), 'the note', 5)
        return next(json.loads(f.read_text()) for f in (self.p / 'notes').glob('*.json')
                    if json.loads(f.read_text()).get('kind') == 'rebuild')

    def test_run_then_collect_without_prune(self):
        c = self.customizer()
        c.save({'width': 55}, {'width': 40})
        n = self.finish(c)
        self.assertTrue(n['ok'], n)
        self.assertEqual(rebuilt(self.p), [['run', 'block', '--mode', 'saved'], ['collect', 'block', str(self.p.resolve())]])
        self.assertIn('without --prune', n['what_to_do'])

    def test_waits_while_the_agents_run_holds_the_design(self):
        (self.p / 'held').write_text('')
        c = self.customizer()
        c.save({'width': 55}, {'width': 40})
        wait_for(lambda: len(rebuilt(self.p)) >= 2, 'a second try')
        self.assertEqual(c.status()['rebuild']['state'], 'running')
        (self.p / 'held').unlink()
        n = self.finish(c)
        self.assertTrue(n['ok'], n)
        runs = [a for a in rebuilt(self.p) if a[0] == 'run']
        self.assertGreaterEqual(len(runs), 2)
        self.assertEqual(rebuilt(self.p)[-1][0], 'collect')

    def test_fusion_closed_fails_at_once(self):
        c = self.customizer(up=False)
        c.save({'width': 55}, {'width': 40})
        n = self.finish(c)
        self.assertFalse(n['ok'])
        self.assertIn("Fusion isn't running", n['text'])
        self.assertEqual(rebuilt(self.p), [])


class SaveValues(unittest.TestCase):
    """save_values: the plain value on a parameter's own line, written in place; the rest goes to the agent."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.f = Path(self.tmp.name) / 'd.scad'

    def put(self, text):
        self.f.write_text(text)
        return self.f

    def test_openscad_kinds(self):
        self.put('a = 150; // [133:1:781]\nb = false;\nc = "hi";\nd = [1, 2, 3];\ne = 0.5;\n')
        skipped = save_values.write('openscad', self.f, {'a': 160, 'b': True, 'c': 'say "yo"', 'd': [4, 5.5, 6], 'e': 0.25})
        self.assertEqual(skipped, {})
        self.assertEqual(self.f.read_text(),
                         'a = 160; // [133:1:781]\nb = true;\nc = "say \\"yo\\"";\nd = [4, 5.5, 6];\ne = 0.25;\n')

    def test_openscad_reasons(self):
        self.put('a = 2 * 3;\nb = 1;\nb = 2;\nc = [1,\n 2];\n')
        _, why = save_values.file_values('openscad', self.f, ['a', 'b', 'c', 'z'])
        self.assertEqual(why['a'], "it's worked out from other parameters (2 * 3)")
        self.assertEqual(why['b'], "it's set in two places in the file")
        self.assertEqual(why['c'], 'its value runs over several lines')
        self.assertEqual(why['z'], "it's set inside the code, not in the list at the top")
        before = self.f.read_text()
        self.assertEqual(set(save_values.write('openscad', self.f, {'a': 7, 'z': 1})), {'a', 'z'})
        self.assertEqual(self.f.read_text(), before, 'nothing to write: the file is as it was')

    def test_a_bad_read_back_restores_the_file(self):
        self.put('a = 150;\n')
        real = save_values.places
        calls = []
        def wrong_after_write(kind, text, names):
            calls.append(1)
            got = real(kind, text, names)
            return got if len(calls) == 1 else {k: (0, 0, 'not it') for k in names}
        with mock.patch.object(save_values, 'places', wrong_after_write):
            with self.assertRaises(save_values.SaveFailed) as e:
                save_values.write('openscad', self.f, {'a': 160})
        self.assertEqual(str(e.exception), 'the file came out wrong, so the old one was restored (a)')
        self.assertIsInstance(e.exception, OSError)
        self.assertEqual(self.f.read_text(), 'a = 150;\n')

    def test_a_value_the_panel_cannot_write(self):
        self.put('a = 150;\n')
        self.assertEqual(save_values.write('openscad', self.f, {'a': {'x': 1}}), {'a': "the panel can't write this kind of value"})
        self.assertEqual(self.f.read_text(), 'a = 150;\n')

    def test_changed(self):
        self.put('a = 150;\n')
        with self.assertRaises(save_values.Changed):
            save_values.write('openscad', self.f, {'a': 160}, {'a': 140})
        self.assertEqual(self.f.read_text(), 'a = 150;\n')
        # One it can't write has no value in the file to compare: it goes to the agent, no Changed.
        self.assertEqual(save_values.write('openscad', self.f, {'a': 160, 'z': 1}, {'a': 150, 'z': 1}),
                         {'z': "it's set inside the code, not in the list at the top"})
        self.assertEqual(self.f.read_text(), 'a = 160;\n')

    def test_fusion_params_rows(self):
        f = Path(self.tmp.name) / 'build.py'
        f.write_text("PARAMS = [\n    ('tower_height', '150 mm', 'mm', 'Tower'),\n    ('count', '3', '', 'n'),\n"
                     "    ('gap', 'tower_height / 2', 'mm', 'x'),\n]\n")
        skipped = save_values.write('fusion', f, {'tower_height': 160.5, 'count': 4, 'gap': 9, 'gone': 1, })
        self.assertEqual(set(skipped), {'gap', 'gone'})
        self.assertEqual(skipped['gap'], "it's worked out from other parameters (tower_height / 2)")
        self.assertEqual(skipped['gone'], "it's not in the build script's parameter list")
        self.assertIn("('tower_height', '160.5 mm', 'mm', 'Tower')", f.read_text())
        self.assertIn("('count', '4', '', 'n')", f.read_text())
        self.assertEqual(set(save_values.write('fusion', f, {'count': 'many'})), {'count'}, 'a word in a number row')


class FusionTab(unittest.TestCase):
    """The Fusion preview tab closes when the values are back at the built ones, and when the viewer
    stops (D12); it stays while a preview shows."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.p = Path(self.tmp.name)
        d = self.p / 'scripts' / 'fusion' / 'block'
        d.mkdir(parents=True)
        (d / 'build.py').write_text('cad_apprentice.preview(VALUES)\n')
        worker = self.p.parent / ('fake_fusion_%s.py' % self.p.name)
        worker.write_text(FAKE % repr(PARAMS))
        self.addCleanup(worker.unlink)
        runs = self.p / 'fusion-runs'   # not 'Scripts': this disk ignores case, and scripts/ is here
        runs.mkdir()
        patch = mock.patch.object(customize, 'fusion_scripts', lambda: runs)
        patch.start()
        self.addCleanup(patch.stop)
        self.c = customize.Customizer(self.p, lambda: None, workers={'openscad': worker, 'fusion': worker})

    def closed(self):
        f = self.p / 'closed'
        return len(f.read_text()) if f.exists() else 0

    def idle(self):
        wait_for(lambda: self.c.state == 'idle' and self.c.handled == self.c.asked, 'the render')

    def test_back_to_built_values_closes_the_tab(self):
        self.c.set_values({'width': 55})
        self.idle()
        self.assertTrue(self.c.status()['previewing'])
        self.assertEqual(self.closed(), 0, 'the tab stays while a preview shows')
        self.c.set_values({'width': 40})
        self.idle()
        wait_for(lambda: self.closed() == 1, 'the tab to close')
        self.c.close()
        time.sleep(0.5)
        self.assertEqual(self.closed(), 1, 'nothing left to close when the viewer stops')

    def test_save_writes_the_params_rows(self):
        # Save on a Fusion design: the PARAMS rows of build.py, units kept, no render, a note for the agent.
        f = self.p / 'scripts' / 'fusion' / 'block' / 'build.py'
        f.write_text("PARAMS = [\n    ('width', '40 mm', 'mm', 'Width'),\n    ('shape', 'round', '', 'Shape'),\n]\n"
                     "cad_apprentice.preview(VALUES)\n")
        self.c.set_values({'width': 55, 'delay': 2})
        self.idle()
        rows = self.c.save_rows()['rows']
        self.assertEqual([(r['name'], r['file'], r['yours'], r['why'] is None) for r in rows],
                         [('width', 40, 55, True), ('delay', 0, 2, False)])
        asked = self.c.asked
        a = self.c.save({'width': 55, 'delay': 2}, {'width': 40, 'delay': 0})
        self.assertEqual((a['saved'], a['agent']), (['width'], ['delay']))
        self.assertIn("('width', '55 mm', 'mm', 'Width')", f.read_text())
        self.assertIn("('shape', 'round', '', 'Shape')", f.read_text())
        time.sleep(0.6)
        self.assertEqual(self.c.asked, asked, 'the Save started a render')
        # The file moved under the dialog: nothing written, its values sent back.
        f.write_text(f.read_text().replace("'55 mm'", "'50 mm'"))
        with self.assertRaises(customize.FileChanged):
            self.c.save({'width': 60}, {'width': 55})
        self.assertIn("'50 mm'", f.read_text())

    def test_viewer_stopping_closes_the_tab(self):
        self.c.set_values({'width': 55})
        self.idle()
        self.c.close()
        wait_for(lambda: self.closed() == 1, 'the tab to close')

    def test_a_cancelled_preview_still_closes_the_tab(self):
        # A Cancel leaves no preview on screen, but Fusion may have opened the tab.
        self.c.set_values({'width': 55, 'delay': 10})
        wait_for(lambda: self.c.state == 'rendering', 'the render to start')
        self.c.stop_render()
        self.idle()
        self.assertFalse(self.c.status()['previewing'])
        self.c.close()
        wait_for(lambda: self.closed() == 1, 'the tab to close')

    def test_never_previewed_closes_nothing(self):
        self.c.status()
        self.c.close()
        time.sleep(0.5)
        self.assertEqual(self.closed(), 0)


class FusionBusy(unittest.TestCase):
    def test_agent_run_and_preview_locks(self):
        with tempfile.TemporaryDirectory() as t:
            scripts = Path(t)
            (scripts / 'block').mkdir()
            c = customize.Customizer(t, lambda: None)
            d = {'kind': 'fusion', 'target': Path(t) / 'scripts' / 'fusion' / 'block'}
            with mock.patch.object(customize, 'fusion_scripts', lambda: scripts):
                self.assertEqual(c.busy(d), '')
                (scripts / 'block' / 'run.lock').write_text('%d preview.block-1' % os.getpid())
                self.assertEqual(c.busy(d), '')                  # the panel's own preview
                (scripts / 'block' / 'run.lock').write_text('%d block-20261210-1' % os.getpid())
                self.assertEqual(c.busy(d), customize.WAIT_AGENT)
                (scripts / 'block' / 'run.lock').write_text('999999 block-1')
                self.assertEqual(c.busy(d), '')                  # left by a dead run
                (scripts / 'block' / 'run.waiting').write_text('%d block-2' % os.getpid())
                self.assertEqual(c.busy(d), customize.WAIT_AGENT)


class FusionWorker(unittest.TestCase):
    """fusion_preview.py and the shared lock, with a fake runner in place of Fusion."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.project = t / 'proj'
        self.target = self.project / 'scripts' / 'fusion' / 'block'
        self.target.mkdir(parents=True)
        (self.target / 'build.py').write_text('cad_apprentice.preview(VALUES)\n')
        entry = '# PREVIEW_READY\n'
        (self.target / 'block.py').write_text(entry)
        self.scripts = t / 'Scripts'
        (self.scripts / 'block').mkdir(parents=True)
        (self.scripts / 'block' / 'block.py').write_text(entry)
        self.run = t / 'run'
        for f in ('requests', 'active', 'results'):
            (self.run / f).mkdir(parents=True)
        for obj, name, value in ((fo, 'SCRIPTS', str(self.scripts)), (fp.fo, 'SCRIPTS', str(self.scripts)),
                                 (fo, 'RUN', str(self.run)), (fo, 'fusion_up', lambda: True)):
            p = mock.patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.out = t / 'out'
        self.out.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def runner(self, log='PREVIEW applied: block_width=50\nDONE\n', status='done', stl=True, delay=0.0, seen=None,
               error='Traceback\nValueError: nope'):
        # Takes the first request like the add-in: requests -> active -> results, writing the log and STL.
        def go():
            end = time.time() + 10
            while time.time() < end:
                reqs = list((self.run / 'requests').glob('*.json'))
                if reqs:
                    break
                time.sleep(0.05)
            else:
                return
            req = json.loads(reqs[0].read_text())
            if seen is not None:
                seen.append(req)
            active = self.run / 'active' / reqs[0].name
            os.replace(reqs[0], active)
            time.sleep(delay)
            out = req['args'].get('out')
            if out and log is not None:
                Path(out, 'block.log').write_text(log)
                if stl:
                    Path(out, 'block.stl').write_text('solid\nendsolid\n')
            (self.run / 'results' / reqs[0].name).write_text(json.dumps({'status': status, 'error': error}))
            active.unlink()
        th = threading.Thread(target=go, daemon=True)
        th.start()
        return th

    def test_params_from_the_last_round(self):
        r = fp.params(self.target)
        self.assertEqual(r['params'], [])
        self.assertIn('run one normal round', r['error'])
        (self.project / 'stl').mkdir()
        (self.project / 'stl' / 'params.json').write_text(json.dumps({'params': [
            {'name': 'block_height', 'unit': 'deg', 'help': 'block height', 'favorite': False, 'value': 10.0, 'low': 5.0, 'high': 30.0, 'step': 5.0},
            {'name': 'block_width', 'unit': 'mm', 'help': 'block size along X', 'favorite': True, 'value': 40.0, 'low': 20.0, 'high': 80.0, 'step': 5.0},
        ]}))
        r = fp.params(self.target)
        self.assertEqual([p['name'] for p in r['params']], ['block_width', 'block_height'])
        w, h = r['params']
        self.assertEqual((w['label'], w['tab'], w['more'], w['value'], w['unit']), ('Block width', 'Parameters', False, 40, 'mm'))
        self.assertEqual((h['tab'], h['more'], h['unit']), ('More', True, '°'))
        self.assertTrue(customize.wrong(w, 81))
        self.assertIsNone(customize.wrong(w, 42.5))

    def test_entry_problems(self):
        # Each problem says what to do in a few words (the chip), then the detail (hover, the box).
        self.assertIsNone(fp.entry_problem(self.target))
        theirs = self.scripts / 'block' / 'block.py'
        theirs.write_text('# old entry\n')
        short, detail = fp.entry_problem(self.target)
        self.assertEqual(short, "Update Fusion's copy")
        self.assertIn(str(theirs.parent), detail)
        theirs.unlink()
        self.assertEqual(fp.entry_problem(self.target)[0], 'Copy the script into Fusion')
        theirs.write_text('# PREVIEW_READY\n')
        (self.target / 'build.py').write_text('pass\n')
        short, detail = fp.entry_problem(self.target)
        self.assertEqual(short, 'Add a preview mode')
        self.assertIn('never calls cad_apprentice.preview()', detail)
        self.assertEqual(fp.render(self.target, str(self.out), {})['short'], 'Add a preview mode')

    def test_render(self):
        seen = []
        self.runner(seen=seen)
        r = fp.render(str(self.target), str(self.out), {'block_width': 50})
        self.assertTrue(r['ok'], r)
        self.assertEqual([f['part'] for f in r['files']], ['block'])
        args = seen[0]['args']
        self.assertEqual((args['mode'], args['values'], args['out']), ('preview', {'block_width': 50}, str(self.out)))
        self.assertTrue(seen[0]['id'].startswith(fo.PREVIEW))
        self.assertFalse((self.scripts / 'block' / 'run.lock').exists(), 'the lock was left behind')

    def test_stage_while_it_runs(self):
        # The worker writes OUTDIR/stage: queued, then building once the runner takes the request.
        seen = []
        def watch():
            end = time.time() + 8
            while time.time() < end:
                try:
                    what = (self.out / 'stage').read_text().split()[0]
                except (OSError, IndexError):
                    what = None
                if what and (not seen or seen[-1] != what):
                    seen.append(what)
                time.sleep(0.02)
        threading.Thread(target=watch, daemon=True).start()
        self.runner(delay=1.0)
        r = fp.render(str(self.target), str(self.out), {'block_width': 50})
        self.assertTrue(r['ok'], r)
        self.assertEqual(seen[:2], ['queued', 'building'])
        # The server reads it with the build log's last line.
        c = customize.Customizer.__new__(customize.Customizer)
        c.out = self.out
        (self.out / 'block.log').write_text('00:01:02 mode preview: building\n00:01:03     make Tower front\n')
        st = c.stage({'kind': 'fusion', 'target': self.target})
        self.assertEqual((st['step'], st['now']), ('building', 'make Tower front'))
        self.assertIsNone(c.stage({'kind': 'openscad', 'target': self.target}))
        c.out = None
        self.assertIsNone(c.stage({'kind': 'fusion', 'target': self.target}))

    def test_preview_ids_pass_the_runner(self):
        # The runner refuses an id that isn't a plain name (runner/handle.py ID and plain); every
        # preview was refused once, when the start was 'preview..'.
        handle = (Path(fo.__file__).parent.parent / 'runner' / 'handle.py').read_text()
        rule = re.compile(re.search(r"^ID = re\.compile\(r'(.+)'\)$", handle, re.M).group(1))
        self.assertIn("'..' not in rid", handle)
        seen = []
        self.runner(seen=seen)
        fp.render(str(self.target), str(self.out), {'block_width': 50})
        rid = seen[0]['id']
        self.assertTrue(rule.fullmatch(rid) and '..' not in rid, rid)

    def test_request_dropped_with_no_answer(self):
        # A request the runner takes and answers under another name (bad-request) fails in seconds,
        # not after the full wait.
        def go():
            end = time.time() + 10
            while time.time() < end:
                reqs = list((self.run / 'requests').glob('*.json'))
                if reqs:
                    active = self.run / 'active' / reqs[0].name
                    os.replace(reqs[0], active)
                    (self.run / 'results' / 'bad-request.json').write_text('{"status": "refused"}')
                    active.unlink()
                    return
                time.sleep(0.05)
        threading.Thread(target=go, daemon=True).start()
        t0 = time.time()
        r = fp.render(str(self.target), str(self.out), {'block_width': 50})
        self.assertLess(time.time() - t0, 8)
        self.assertFalse(r['ok'])
        self.assertEqual(r['short'], 'Fusion refused the run')
        self.assertIn('runner.log', r['error'])

    def test_failed_build(self):
        self.runner(log='Traceback (most recent call last):\n  File x\nValueError: the fillet failed\nSTOPPED: see the error above\n')
        r = fp.render(str(self.target), str(self.out), {'block_width': 50})
        self.assertFalse(r['ok'])
        self.assertIn('the build failed', r['error'])
        self.assertIn('the fillet failed', r['error'])
        self.assertTrue(r['you'], 'a step that fails with these values is the person\'s to change')

    # The tail a real stopped preview writes after STOPPED (seen 2026-12-11): the marker move, the
    # "NOT GOING BACK" line and the tab closing. The panel showed "preview failed: its tab closed".
    CLEANUP = ('STOPPED: see the error above\n    marker to the end\n    marker to the end: done in 49.1 s\n'
               'NOT GOING BACK: the design was never saved, so there is no version to go back to.\n'
               'preview failed: its tab closed, unsaved\n')

    def test_failed_build_names_the_cause_not_the_cleanup(self):
        # As the bridge wrote it at tower_height 160: Fusion's own error inside, the library's after it.
        self.runner(log='Traceback (most recent call last):\n  File x\nRuntimeError: 3 : Combine3 / Compute Failed\n\n'
                        'During handling of the above exception, another exception occurred:\n\n  File y\n'
                        'Exception: Fusion could not build Hangers and bands joined to the main span cable: '
                        'Failed to perform boolean operation.\n\n' + self.CLEANUP)
        r = fp.render(str(self.target), str(self.out), {'block_width': 50})
        self.assertEqual(r['short'], 'These values break the build')
        self.assertIn('could not build Hangers and bands', r['error'])
        self.assertNotIn('tab closed', r['error'])

    def test_stopped_names_its_own_reason(self):
        self.runner(log='Traceback (most recent call last):\nValueError: an older error\n'
                        'STOPPED: these values break the model: the deck is thinner than the cables\n' + self.CLEANUP[len('STOPPED: see the error above\n'):])
        r = fp.render(str(self.target), str(self.out), {'block_width': 50})
        self.assertEqual(r['short'], 'These values break the build')
        self.assertIn('the deck is thinner than the cables', r['error'])
        self.assertNotIn('older error', r['error'])

    def test_broken_steps_with_no_stopped(self):
        self.runner(log='PREVIEW applied: block_width=50\nBROKEN: 2 steps failed: Fillet, Shell\n'
                        'NOT GOING BACK: the design was never saved\npreview failed: its tab closed, unsaved\n')
        r = fp.render(str(self.target), str(self.out), {'block_width': 50})
        self.assertIn('BROKEN: 2 steps failed: Fillet, Shell', r['error'])

    def test_an_unsaved_tab_is_the_persons(self):
        self.runner(status='refused', log=None, error='Fusion has tabs with unsaved changes: Bracket v3. Save or close them first')
        r = fp.render(str(self.target), str(self.out), {'block_width': 50})
        self.assertEqual(r['short'], 'Save or close your Fusion tab')
        self.assertTrue(r['you'])
        self.assertIn('Bracket v3', r['error'])

    def test_waiting_for_the_lock_is_a_stage(self):
        lock = self.scripts / 'block' / 'run.lock'
        lock.write_text('%d block-agent' % os.getpid())
        th = threading.Thread(target=lambda: fp.render(str(self.target), str(self.out), {'block_width': 50}))
        th.start()
        wait_for(lambda: (self.out / 'stage').exists(), 'the stage')
        self.assertTrue((self.out / 'stage').read_text().startswith('waiting '))
        self.runner()
        lock.unlink()
        th.join(10)

    def test_too_slow_step_is_the_agents(self):
        self.runner(log='Traceback (most recent call last):\n  File x\n    _check_limits()\n'
                        'cad_apprentice.TooSlow: Hanger web, main span: over its time limit of 2 s. Look for a faster way first\n'
                        + self.CLEANUP)
        r = fp.render(str(self.target), str(self.out), {'block_width': 50})
        self.assertFalse(r['ok'])
        self.assertEqual(r['short'], 'A step is too slow in Fusion')
        self.assertFalse(r.get('you'), 'a slow step is the agent\'s to speed up')
        self.assertIn('"Hanger web, main span"', r['error'])
        self.assertIn('2 s', r['error'])

    def test_a_slow_step_in_a_preview_still_builds(self):
        # The library logs a step over its limit as SLOW and goes on in a preview: the STLs come back.
        self.runner(log='PREVIEW applied: block_width=50\n13:02:11 SLOW: Hanger web, main span: took 9.0 s, over its time limit of 2 s\nDONE\n')
        r = fp.render(str(self.target), str(self.out), {'block_width': 50})
        self.assertTrue(r['ok'], r)
        self.assertEqual(r['slow'], ['Hanger web, main span: took 9.0 s, over its time limit of 2 s'])

    def test_broken_script_is_the_agents(self):
        # A script that doesn't even compile fails with any values: the panel sends it to the agent.
        self.runner(log='Traceback (most recent call last):\n  File "build_bridge.py", line 1171\nIndentationError: unexpected indent\nSTOPPED: see the error above\n')
        r = fp.render(str(self.target), str(self.out), {'block_width': 50})
        self.assertFalse(r['ok'])
        self.assertFalse(r.get('you'))
        self.assertEqual(r['short'], 'Build script is broken')
        self.assertIn('IndentationError', r['error'])

    def test_refused_and_errored(self):
        self.runner(status='refused', log=None)
        r = fp.render(str(self.target), str(self.out), {})
        self.assertIn('Fusion did not run it', r['error'])
        self.runner(status='error', log=None)
        r = fp.render(str(self.target), str(self.out), {})
        self.assertIn('ValueError: nope', r['error'])

    def test_values_never_applied(self):
        self.runner(log='DONE\n')
        r = fp.render(str(self.target), str(self.out), {'block_width': 50})
        self.assertIn('preview_check', r['error'])

    def test_fusion_closed(self):
        with mock.patch.object(fo, 'fusion_up', lambda: False):
            r = fp.render(str(self.target), str(self.out), {})
        self.assertIn('Fusion is not open', r['error'])

    def test_preview_waits_for_an_agent_run(self):
        lock = self.scripts / 'block' / 'run.lock'
        lock.write_text('%d block-agent' % os.getpid())
        seen = []
        self.runner(seen=seen)
        done = []
        th = threading.Thread(target=lambda: done.append(fp.render(str(self.target), str(self.out), {'block_width': 50})))
        th.start()
        time.sleep(1)
        self.assertEqual(seen, [], 'the preview went ahead of the agent run')
        lock.unlink()
        th.join(10)
        self.assertTrue(done and done[0]['ok'], done)

    def test_agent_run_waits_for_a_preview(self):
        d = str(self.scripts / 'block')
        Path(d, 'run.lock').write_text('%d preview.block-x' % os.getpid())
        got = []
        th = threading.Thread(target=lambda: got.append(fo.lock(d, 'block-agent')))
        th.start()
        wait_for(lambda: Path(d, 'run.waiting').exists(), 'run.waiting')
        self.assertIn('block-agent', Path(d, 'run.waiting').read_text())
        Path(d, 'run.lock').unlink()
        th.join(10)
        self.assertEqual(got, [os.path.join(d, 'run.lock')])
        self.assertFalse(Path(d, 'run.waiting').exists())
        os.remove(got[0])

    def test_agent_run_stops_on_another_agent_run(self):
        d = str(self.scripts / 'block')
        Path(d, 'run.lock').write_text('%d block-other' % os.getpid())
        with self.assertRaises(SystemExit) as e:
            fo.lock(d, 'block-agent')
        self.assertIn('already running', str(e.exception))

    def test_a_run_fusion_still_does_holds_the_design(self):
        d = str(self.scripts / 'block')
        (self.run / 'active' / 'block-old.json').write_text(json.dumps({'id': 'block-old', 'args': {'name': 'block'}}))
        path, other = fo.take(d, 'block-new')
        self.assertIsNone(path)
        self.assertEqual(other, 'block-old')
        self.assertFalse(Path(d, 'run.lock').exists())
        with mock.patch.object(fo, 'fusion_up', lambda: False):    # left by a Fusion that quit
            path, other = fo.take(d, 'block-new')
        self.assertTrue(path)
        os.remove(path)

    def test_a_stale_lock_is_cleared(self):
        d = str(self.scripts / 'block')
        Path(d, 'run.lock').write_text('999999 block-dead')
        path, other = fo.take(d, 'block-new')
        self.assertTrue(path)
        os.remove(path)

    def test_a_started_build_finishes_first(self):
        # D11: SIGTERM after Fusion took the request: the worker waits for the result, still holding
        # run.lock, so the next preview doesn't start in the tab while Fusion builds.
        th = self.runner(delay=1.5)
        p = subprocess.Popen([sys.executable, '-c', textwrap.dedent('''
            import sys; sys.path.insert(0, %r)
            import fusion_outputs as fo, fusion_preview as fp
            fo.SCRIPTS = fp.fo.SCRIPTS = %r; fo.RUN = %r; fo.fusion_up = lambda: True
            sys.exit(fp.main(['x', %r, %r, '--values', '{}']))
        ''') % (str(HERE.parent / 'fusion' / 'tools'), str(self.scripts), str(self.run), str(self.target), str(self.out))])
        wait_for(lambda: list((self.run / 'active').glob('*.json')), 'Fusion to take the request')
        t0 = time.time()
        p.terminate()
        time.sleep(0.5)
        self.assertIsNone(p.poll(), 'the worker left while Fusion was still building')
        self.assertTrue((self.scripts / 'block' / 'run.lock').exists())
        self.assertEqual(p.wait(10), 143)
        self.assertGreater(time.time() - t0, 0.9)
        self.assertFalse((self.scripts / 'block' / 'run.lock').exists())
        th.join(5)

    def test_hold_gives_up(self):
        other = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])
        self.addCleanup(lambda: (other.kill(), other.wait()))
        (self.scripts / 'block' / 'run.lock').write_text('%d block-1' % other.pid)
        t0 = time.time()
        self.assertIsNone(fp.hold(str(self.scripts / 'block'), 'preview.x', time.time() + 0.3))
        self.assertLess(time.time() - t0, 3)

    def test_stopped_before_fusion_starts_it(self):
        # No runner: SIGTERM while queued takes the request back and lets the lock go.
        p = subprocess.Popen([sys.executable, '-c', textwrap.dedent('''
            import sys; sys.path.insert(0, %r)
            import fusion_outputs as fo, fusion_preview as fp
            fo.SCRIPTS = fp.fo.SCRIPTS = %r; fo.RUN = %r; fo.fusion_up = lambda: True
            sys.exit(fp.main(['x', %r, %r, '--values', '{}']))
        ''') % (str(HERE.parent / 'fusion' / 'tools'), str(self.scripts), str(self.run), str(self.target), str(self.out))])
        wait_for(lambda: list((self.run / 'requests').glob('*.json')), 'the request')
        p.terminate()
        self.assertEqual(p.wait(10), 143)
        self.assertEqual(list((self.run / 'requests').glob('*.json')), [])
        self.assertFalse((self.scripts / 'block' / 'run.lock').exists())
        self.assertFalse((self.out / 'result.json').exists())


if __name__ == '__main__':
    unittest.main()
