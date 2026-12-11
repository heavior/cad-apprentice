# Step time limits (fusion/rules.md § Speed), with the step limit set to 1 s (Builder(step_seconds=1)) so
# the test is quick.
# Run 1: a sketch that takes 1.5 s stops the run at its next Fusion call, before the step after it.
# Run 2: the same sketch inside allow(5, why) passes (5 s on the 2 s scale is 2.5 s at step_seconds=1),
# and the log names it as the slowest step, with why.
# Run 3: the same sketch with step_seconds=3, as a slow computer would set it, passes with no allow().
# Run 4: the same sketch in a preview (the viewer's Customizer) goes on past its limit: the block after
# it is built, and the log has a SLOW line naming the sketch, for the panel to pass to the agent.
# Also: allow() refuses a missing why and a limit no higher than STEP_SECONDS, and allow(5) gives
# 5 * step_seconds / 2. A slow() stretch with seconds= stops at its end. A TooSlow that the work inside
# catches and drops still stops the limit at its end. Time inside not_counted (a marker move) doesn't
# count toward a limit.
# Run through the CadApprenticeRunner add-in:
# {"id": "time_limit", "file": "tests/test_time_limit.py", "args": {}}
import os, time
import adsk.core, adsk.fusion
import cad_apprentice
import upsert_harness as H

New = adsk.fusion.FeatureOperations.NewBodyFeatureOperation
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'run')
WHY = 'the test draw sleeps 1.5 s'


def slow_rect(s):
    time.sleep(1.5)
    p = lambda x, y: adsk.core.Point3D.create(x, y, 0)
    s.sketchCurves.sketchLines.addTwoPointRectangle(p(0, 0), p(2, 1))


def describe(b, v):
    xy = b.comp.xYConstructionPlane
    if v['allow']:
        with b.allow(5, WHY):
            s = b.sketch('slow_sk', 'Slow sketch', lambda: xy, slow_rect)
    else:
        s = b.sketch('slow_sk', 'Slow sketch', lambda: xy, slow_rect)
    b.extrude('block', 'Block', s, New, distance='0.5 cm', body_name='Block')
    v['scaled'] = b.allow(5, WHY).entry[0]
    for args in ((5, ''), (cad_apprentice.STEP_SECONDS, WHY)):
        try:
            b.allow(*args)
            v['refused'].append(None)
        except Exception as err:
            v['refused'].append(str(err))


def main(args):
    os.makedirs(OUT_DIR, exist_ok=True)
    V = H.Verdict()
    out = {}
    for label, allow, seconds in (('over', False, 1), ('allowed', True, 1), ('slow computer', False, 3), ('preview', False, 1)):
        doc, des = H.new_tab()
        cad_apprentice._preview = {'values': {}, 'applied': []} if label == 'preview' else None
        try:
            v = {'allow': allow, 'refused': []}
            r = H.build(doc, des, describe, v, os.path.join(OUT_DIR, 'time-limit-%s.log' % label.replace(' ', '-')), step_seconds=seconds)
            log = r.get('log', [])
            out[label] = {'error': r.get('error'), 'refused': v['refused'], 'log': [l for l in log if 'slowest' in l or 'STOPPED' in l or l.startswith('SLOW')]}
            if label == 'preview':
                V.expect(not r.get('error'), 'preview: a slow step stopped the preview: %s' % r.get('error'))
                b = r.get('builder')
                V.expect(b is not None and 'block' in b.visited, 'preview: the step after the slow one did not run')
                V.expect(any(l.startswith('SLOW: Slow sketch: took ') and 'over its time limit of 1 s' in l for l in log),
                         'preview: no SLOW line naming the sketch: %s' % out[label]['log'])
            elif label == 'over':
                V.expect('Slow sketch: over its time limit of 1 s' in (r.get('error') or ''),
                         'over: the run should stop on the slow sketch, got: %s' % r.get('error'))
                b = r.get('builder')
                V.expect(b is not None and 'block' not in b.visited, 'over: the step after the slow one still ran')
            else:
                V.expect(not r.get('error'), '%s: the run failed: %s' % (label, r.get('error')))
                V.expect(any(l.startswith('slowest step: Slow sketch') and (WHY in l) == allow for l in log),
                         '%s: no slowest-step line naming the sketch: %s' % (label, out[label]['log']))
                V.expect(len(v['refused']) == 2 and all(v['refused']), '%s: allow() took a bad call: %s' % (label, v['refused']))
                V.expect(v.get('scaled') == 5 * seconds / 2, '%s: allow(5) gave %s s, not %g' % (label, v.get('scaled'), 5 * seconds / 2))
        finally:
            cad_apprentice._preview = None
            H.close_tab(doc)
    try:
        with cad_apprentice.slow(None, 'a slow check', seconds=1):
            time.sleep(1.5)
        out['slow'] = None
    except cad_apprentice.TooSlow as err:
        out['slow'] = str(err)
    V.expect(out['slow'] and 'a slow check: over its time limit' in out['slow'], 'slow(seconds=1) let 1.5 s pass: %s' % out['slow'])
    try:
        with cad_apprentice.limit('a dropped error', 1):
            time.sleep(1.5)
            try:
                cad_apprentice._check_limits()  # What a Fusion call does after it returns.
            except Exception:
                pass  # Code like a constraint attempt that logs an error and goes on.
        out['dropped'] = None
    except cad_apprentice.TooSlow as err:
        out['dropped'] = str(err)
    V.expect(out['dropped'] and 'a dropped error: over its time limit' in out['dropped'],
             'a TooSlow caught inside the limit turned the limit off: %s' % out['dropped'])
    try:
        with cad_apprentice.limit('a marker move', 1) as lim:
            with cad_apprentice.not_counted():
                time.sleep(1.5)
        out['not counted'] = round(lim.took, 2)
    except cad_apprentice.TooSlow as err:
        out['not counted'] = str(err)
    V.expect(isinstance(out['not counted'], float) and out['not counted'] < 0.5,
             'not_counted: 1.5 s inside it should not count toward a 1 s limit: %s' % out['not counted'])
    return V.result(**out)
