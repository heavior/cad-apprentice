# STEP import, built by the library. Two STEP files are written first from throwaway boxes. Run 1
# imports the first into a component, run 2 changes nothing, run 3 swaps the file on disk for the
# second, which must import it again. Run through the CadApprenticeRunner add-in:
# {"id": "import", "file": "tests/test_import.py", "args": {}}
import os, shutil, tempfile
import adsk.core, adsk.fusion
import upsert_harness as H
from test_features import rect

New = adsk.fusion.FeatureOperations.NewBodyFeatureOperation
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'run')


def write_box_step(path, w, d, h):
    # A box w x d x h cm saved as STEP, from a tab that is closed again.
    doc, des = H.new_tab()
    try:
        comp = des.rootComponent
        sk = comp.sketches.add(comp.xYConstructionPlane)
        rect((0, 0, 0), (w, d, 0))(sk)
        ei = comp.features.extrudeFeatures.createInput(sk.profiles.item(0), New)
        ei.setDistanceExtent(False, adsk.core.ValueInput.createByReal(h))
        comp.features.extrudeFeatures.add(ei)
        em = des.exportManager
        em.execute(em.createSTEPExportOptions(path, comp))
    finally:
        H.close_tab(doc)


def describe(b, v):
    with b.component('holder', 'Holder'):
        b.import_step('board', 'Board', v['path'])


def main(args):
    os.makedirs(OUT_DIR, exist_ok=True)
    tmp = tempfile.mkdtemp()
    small, big, path = (os.path.join(tmp, n) for n in ('small.step', 'big.step', 'board.step'))
    write_box_step(small, 2, 2, 1)
    write_box_step(big, 3, 2, 1)
    shutil.copy(small, path)
    out = {}
    V = H.Verdict()
    doc, des = H.new_tab()
    try:
        for label, src, want, volume in (('v1', None, None, 4), ('v2', None, None, 4), ('v3', big, {'Board': 'replaced', 'Board body': 'replaced'}, 6)):
            if src:
                shutil.copy(src, path)
            r = H.build(doc, des, describe, {'path': path}, os.path.join(OUT_DIR, 'import-%s.log' % label))
            b = r.get('builder')
            occ = b.known.get('board') if b else None
            bodies = [occ.bRepBodies.item(i) for i in range(occ.bRepBodies.count)] if occ and occ.isValid else []
            out[label] = {'ok': r['ok'], 'error': r.get('trace') or r['error'], 'counts': r.get('counts'),
                          'touched': r.get('touched'), 'bodies': len(bodies),
                          'volume': round(sum(x.volume for x in bodies), 4),
                          'parent': occ.sourceComponent.name if occ and occ.isValid else None}
            if not V.run(label, r, des, first=label == 'v1', want=want, may_replace=('Board', 'Board body')):
                break
            o = out[label]
            V.expect(o['bodies'] == 1, '%s: the board has %d bodies, not 1' % (label, o['bodies']))
            V.expect(abs(o['volume'] - volume) < 1e-3, '%s: the board is %.3f cm³, not %d' % (label, o['volume'], volume))
            V.expect(o['parent'] == 'Holder', '%s: the board sits in %s, not Holder' % (label, o['parent']))
            V.expect(occ.component.name == 'Board', '%s: the part is named %s, not Board' % (label, occ.component.name))
    finally:
        H.close_tab(doc)
        shutil.rmtree(tmp, ignore_errors=True)
    return V.result(**out)
