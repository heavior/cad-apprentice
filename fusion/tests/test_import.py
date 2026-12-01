# STEP import, built by the library. Three STEP files are written first from throwaway boxes. Run 1
# imports the first into a component, run 2 changes nothing, run 3 swaps the file on disk for the
# second, which must import it again. Run 4 swaps in a file of two parts, like a board and its chips,
# which comes in as one part with both bodies. Run 5 changes a block made just before the import, so
# the marker sits before the board when its step comes, and the board must stay as it is. Each run also
# checks the script can read the bodies as soon as import_step returns. Run through the CadApprenticeRunner add-in:
# {"id": "import", "file": "tests/test_import.py", "args": {}}
import os, shutil, tempfile
import adsk.core, adsk.fusion
import upsert_harness as H
from test_features import rect

New = adsk.fusion.FeatureOperations.NewBodyFeatureOperation
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'run')


def box(comp, x, w, d, h):
    sk = comp.sketches.add(comp.xYConstructionPlane)
    rect((x, 0, 0), (x + w, d, 0))(sk)
    ei = comp.features.extrudeFeatures.createInput(sk.profiles.item(0), New)
    ei.setDistanceExtent(False, adsk.core.ValueInput.createByReal(h))
    comp.features.extrudeFeatures.add(ei)


def write_box_step(path, w, d, h, parts=1):
    # A box w x d x h cm saved as STEP, from a tab that is closed again. parts=2 puts a second box,
    # 2 x 2 x 1 cm, beside it, each in a part of its own.
    doc, des = H.new_tab()
    try:
        root = des.rootComponent
        if parts == 1:
            box(root, 0, w, d, h)
        else:
            for x, size in ((0, (w, d, h)), (w + 1, (2, 2, 1))):
                box(root.occurrences.addNewComponent(adsk.core.Matrix3D.create()).component, x, *size)
        em = des.exportManager
        em.execute(em.createSTEPExportOptions(path, root))
    finally:
        H.close_tab(doc)


def describe(b, v):
    with b.component('holder', 'Holder'):
        xy = b.comp.xYConstructionPlane
        sk = b.sketch('block_sketch', 'Block sketch', lambda: xy, rect((-3, 0, 0), (-3 + v['block'], 1, 0)), spec=(v['block'],))
        b.extrude('block', 'Block', sk, New, distance='0.5 cm', body_name='Block')
        occ = b.import_step('board', 'Board', v['path'])
        # The script reads the bodies straight away, as a design does to place the board.
        v['seen'] = occ.component.bRepBodies.count


def main(args):
    os.makedirs(OUT_DIR, exist_ok=True)
    tmp = tempfile.mkdtemp()
    small, big, two, path = (os.path.join(tmp, n) for n in ('small.step', 'big.step', 'two.step', 'board.step'))
    write_box_step(small, 2, 2, 1)
    write_box_step(big, 3, 2, 1)
    write_box_step(two, 3, 2, 1, parts=2)
    shutil.copy(small, path)
    out = {}
    V = H.Verdict()
    doc, des = H.new_tab()
    try:
        swapped = {'Board': 'replaced', 'Board body': 'replaced'}
        for label, src, want, count, volume, block in (('v1', None, None, 1, 4, 1), ('v2', None, None, 1, 4, 1),
                                                       ('v3', big, swapped, 1, 6, 1), ('v4', two, swapped, 2, 10, 1),
                                                       ('v5', None, {'Block sketch': 'updated', 'Block': 'updated'}, 2, 10, 2)):
            if src:
                shutil.copy(src, path)
            v = {'path': path, 'block': block}
            r = H.build(doc, des, describe, v, os.path.join(OUT_DIR, 'import-%s.log' % label))
            b = r.get('builder')
            occ = b.known.get('board') if b else None
            bodies = [occ.bRepBodies.item(i) for i in range(occ.bRepBodies.count)] if occ and occ.isValid else []
            out[label] = {'ok': r['ok'], 'error': r.get('trace') or r['error'], 'counts': r.get('counts'),
                          'touched': r.get('touched'), 'bodies': len(bodies),
                          'volume': round(sum(x.volume for x in bodies), 4),
                          'parent': occ.sourceComponent.name if occ and occ.isValid else None, 'seen': v.get('seen')}
            if not V.run(label, r, des, first=label == 'v1', want=want, may_replace=('Board', 'Board body')):
                break
            o = out[label]
            V.expect(o['bodies'] == count, '%s: the board has %d bodies, not %d' % (label, o['bodies'], count))
            V.expect(o['seen'] == count, '%s: the script saw %s bodies right after the import, not %d' % (label, o['seen'], count))
            V.expect(abs(o['volume'] - volume) < 1e-3, '%s: the board is %.3f cm³, not %d' % (label, o['volume'], volume))
            V.expect(o['parent'] == 'Holder', '%s: the board sits in %s, not Holder' % (label, o['parent']))
            V.expect(occ.component.name == 'Board', '%s: the part is named %s, not Board' % (label, occ.component.name))
    finally:
        H.close_tab(doc)
        shutil.rmtree(tmp, ignore_errors=True)
    return V.result(**out)
