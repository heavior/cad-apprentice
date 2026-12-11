# A preview (the viewer's Customizer) always builds with the person's value. In a normal run a value
# changed by hand in Fusion's Parameters dialog sticks (the script's own value is kept back, B-rules);
# in a preview the same hand change gives way, so the "PREVIEW applied" line is true.
# Run 1: a normal build, w = 20 mm. Then w is set to 30 mm by hand.
# Run 2: a normal build again: the hand value 30 mm stays.
# Run 3: a preview with w = 25: the parameter is 25 mm, and preview_check() names it as applied.
# Run through the CadApprenticeRunner add-in:
# {"id": "preview_values", "file": "tests/test_preview_values.py", "args": {}}
import os
import adsk.core, adsk.fusion
import cad_apprentice
import upsert_harness as H

New = adsk.fusion.FeatureOperations.NewBodyFeatureOperation
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'run')


def rect(s):
    p = lambda x, y: adsk.core.Point3D.create(x, y, 0)
    s.sketchCurves.sketchLines.addTwoPointRectangle(p(0, 0), p(2, 1))


def describe(b, v):
    b.param('w', '20 mm', 'mm', 'block height', favorite=True, range=('10 mm', '40 mm'), step='5 mm')
    s = b.sketch('base_sk', 'Base sketch', lambda: b.comp.xYConstructionPlane, rect)
    b.extrude('block', 'Block', s, New, distance='w', body_name='Block')


def main(args):
    os.makedirs(OUT_DIR, exist_ok=True)
    V = H.Verdict()
    out = {}
    doc, des = H.new_tab()
    try:
        for label, preview in (('first', None), ('hand change kept', None), ('preview', {'w': 25})):
            if label == 'hand change kept':
                des.userParameters.itemByName('w').expression = '30 mm'
            cad_apprentice._preview = {'values': dict(preview), 'applied': []} if preview else None
            try:
                r = H.build(doc, des, describe, {}, os.path.join(OUT_DIR, 'preview-values-%s.log' % label.replace(' ', '-')))
                applied = []
                if preview:
                    cad_apprentice.preview_check(applied)
            finally:
                cad_apprentice._preview = None
            w = des.userParameters.itemByName('w').expression
            out[label] = {'error': r.get('error'), 'w': w, 'kept': r.get('params_kept'), 'applied': applied}
            V.expect(not r.get('error'), '%s: the run failed: %s' % (label, r.get('error')))
            want = {'first': '20 mm', 'hand change kept': '30 mm', 'preview': '25 mm'}[label]
            V.expect(w.replace(' ', '') == want.replace(' ', ''), '%s: w is %s, not %s' % (label, w, want))
        V.expect(any(l.startswith('PREVIEW applied: w=25') for l in out['preview']['applied']),
                 'preview: no "PREVIEW applied: w=25" line: %s' % out['preview']['applied'])
    finally:
        H.close_tab(doc)
    return V.result(**out)
