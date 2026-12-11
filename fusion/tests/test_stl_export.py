# STL export with helpers.write_stl: a part used twice is written where each copy sits in the design.
# Fusion writes an occurrence, or a body in one, where its component has it, without the occurrence's
# move (seen 2026-12-11 with the bridge's second tower), so write_stl moves the mesh itself.
# One part (a 20 x 10 x 5 mm block) placed twice: as drawn, and moved 100 mm along x and 50 mm up after
# a quarter turn about z. Each copy is exported as an occurrence and as its body; the first copy also
# as the part's own body, which must stay where the part has it. Each file's box must match Fusion's.
# Run through the CadApprenticeRunner add-in:
# {"id": "stl_export", "file": "tests/test_stl_export.py", "args": {}}
import math, os
import adsk.core, adsk.fusion
from cad_apprentice import helpers
import upsert_harness as H

OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'run')


def main(args):
    os.makedirs(OUT_DIR, exist_ok=True)
    V = H.Verdict()
    out, log = {}, []
    doc, des = H.new_tab()
    try:
        root = des.rootComponent
        first = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
        part = first.component
        part.name = 'Block'
        s = part.sketches.add(part.xYConstructionPlane)
        s.sketchCurves.sketchLines.addTwoPointRectangle(adsk.core.Point3D.create(0, 0, 0), adsk.core.Point3D.create(2, 1, 0))
        part.features.extrudeFeatures.addSimple(s.profiles.item(0), adsk.core.ValueInput.createByReal(0.5),
                                                adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
        m = adsk.core.Matrix3D.create()
        m.setToRotation(math.pi / 2, adsk.core.Vector3D.create(0, 0, 1), adsk.core.Point3D.create(0, 0, 0))
        m.translation = adsk.core.Vector3D.create(10, 0, 5)
        second = root.occurrences.addExistingComponent(part, m)
        body = part.bRepBodies.item(0)
        cases = [('part body', body, [0, 0, 0], [20, 10, 5])]
        for label, occ, lo, hi in (('first', first, [0, 0, 0], [20, 10, 5]),
                                   ('second', second, [90, 0, 50], [100, 20, 55])):
            cases.append((label + ' occurrence', occ, lo, hi))
            cases.append((label + ' body', body.createForAssemblyContext(occ), lo, hi))
        for label, what, lo, hi in cases:
            p = os.path.join(OUT_DIR, 'stl-export-%s.stl' % label.replace(' ', '-'))
            helpers.write_stl(des, log, what, p)
            got = [[round(x, 2) for x in c] for c in helpers.stl_box(open(p, 'rb').read())]
            out[label] = got
            V.expect(all(abs(a - b) < 0.01 for a, b in zip(got[0] + got[1], lo + hi)),
                     '%s: the STL box is %s, not %s' % (label, got, [lo, hi]))
    finally:
        H.close_tab(doc)
    out['log'] = log
    V.expect(sum('moved to where' in l for l in log) == 2, 'only the two second-copy files should be moved: %s' % log)
    return V.result(**out)
