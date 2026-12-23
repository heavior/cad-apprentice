"""The keep-out check (rule DESIGN-27): every printed part against one shape of all the space it must
never enter, in one run per part.

The keep-out body is a design of its own (KEEPOUT.scad): every pose of each moving thing joined (a
wheel at each steering angle, a lever along its swing), the fixed things beside them, and the room round
each, built from the measured sizes only. It is built to out/keepout.stl beside it once, and built again only when
its text, the text of its own included files or a -D value changes; out/keepout.json keeps the stamp.

Then each part's STL in STL_FOLDER (the viewer's, OpenSCAD: stl/view, where the parts sit on the model)
is intersected with it. Space shared over 0.01 mm³ and more than 0.05 mm deep on average is a clash,
given with its part, its size and the box it lies in. A moving part is checked as its STL lies.

Usage: scad_keepout.py KEEPOUT.scad STL_FOLDER [--hide GLOB ...] [-D name=value ...] [--json OUT.json]
  --hide   STL names (without .stl) to leave out, such as the models of the things it works with:
           --hide '*do_not_print*'
Exit 1 when a part clashes, or a build or a check couldn't run.
"""
import argparse, fnmatch, hashlib, json, os, sys, time
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scad, scad_params, scad_parts


def stamp(path, defines):
    """A hash of what the keep-out body is made from: its text, every file it includes, the -D values.
    Every included file, wherever it is: the hash only reads them, and the sizes are often one folder up."""
    h = hashlib.sha256()
    for f in [path] + [str(f) for f in scad_params.includes(path, top=os.path.abspath(os.sep))]:
        with open(f, 'rb') as g:
            h.update(os.path.basename(f).encode() + b'\0' + g.read() + b'\0')
    h.update(json.dumps(sorted(defines), default=str).encode())
    return h.hexdigest()


def build(path, defines, timeout):
    """(the keep-out STL, a line saying whether it was built or kept, '' or why it failed)."""
    out = os.path.join(os.path.dirname(os.path.abspath(path)), 'out')
    os.makedirs(out, exist_ok=True)
    stl, note = os.path.join(out, 'keepout.stl'), os.path.join(out, 'keepout.json')
    want = stamp(path, defines)
    try:
        with open(note, encoding='utf8') as f:
            had = json.load(f)
    except (OSError, ValueError):
        had = {}
    if had.get('stamp') == want and os.path.exists(stl):
        return stl, 'keep-out body: kept from %s, nothing it is made from changed' % had.get('built', '?'), ''
    if os.path.exists(note):
        os.remove(note)        # a failed build leaves no stamp, so the next run builds again
    s = time.time()
    r = scad.run(path, stl, defines, timeout=timeout)
    if not r.ok:
        return None, '', 'the keep-out body did not build: %s' % r.why()
    with open(note, 'w', encoding='utf8') as f:
        json.dump({'stamp': want, 'built': time.strftime('%Y-%m-%d %H:%M')}, f)
    return stl, 'keep-out body: built in %.1f s' % (time.time() - s), ''


def check(stl, folder, hide=(), timeout=scad.TIMEOUT, jobs=None, work=None):
    """(the part names checked, [{"part", "mm3", "deep", "box", "why"}] for each one that clashes or
    couldn't be checked)."""
    keep = os.path.realpath(stl)
    names = sorted(f[:-4] for f in os.listdir(folder) if f.lower().endswith('.stl')
                   and os.path.realpath(os.path.join(folder, f)) != keep
                   and not any(fnmatch.fnmatch(f[:-4], g) for g in hide))
    imp = lambda p: 'import(%s);' % json.dumps(os.path.abspath(p))

    def one(name):
        v, deep, box, why = scad_parts.shared(imp(os.path.join(folder, name + '.stl')), imp(stl),
                                              work or os.path.dirname(keep), timeout)
        if v is None:
            return dict(part=name, mm3=None, deep=None, box=None, why=why)
        if v > scad_parts.OVERLAP_MM3 and deep > scad_parts.TOUCH_MM:
            return dict(part=name, mm3=v, deep=deep, box=box, why='')
        return None

    with ThreadPoolExecutor(jobs or os.cpu_count() or 4) as ex:
        return names, [x for x in ex.map(one, names) if x]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('keepout')
    ap.add_argument('folder')
    ap.add_argument('--hide', action='append', default=[])
    ap.add_argument('-D', action='append', default=[], dest='defines', metavar='name=value')
    ap.add_argument('--json')
    ap.add_argument('--timeout', type=float, default=scad.TIMEOUT)
    a = ap.parse_args()
    defines = []
    for d in a.defines:
        k, _, v = d.partition('=')
        try:
            defines.append((k, json.loads(v)))
        except ValueError:
            defines.append((k, v))
    if not os.path.isdir(a.folder):
        sys.exit('%s is not a folder of STL files' % a.folder)
    try:
        stl, said, why = build(a.keepout, defines, a.timeout * 4)
    except OSError as e:         # an included file that can't be read, such as one not in UTF-8
        stl, said, why = None, '', 'the keep-out body or a file it includes can\'t be read: %s' % e
    if why:
        print('PROBLEM: ' + why)
        sys.exit(1)
    print(said)
    s = time.time()
    names, found = check(stl, a.folder, a.hide, a.timeout)
    if not names:   # a check that ran on nothing is not a pass
        print('PROBLEM: no part to check: %s has no STL file but the keep-out body%s'
              % (a.folder, ', or --hide matched every part' if a.hide else ''))
        sys.exit(1)
    for f in found:
        if f['mm3'] is None:
            print('PROBLEM: could not check part %s against the keep-out body: %s' % (f['part'], f['why']))
        else:
            print('CLASH: part %s reaches %.2f mm³ into the keep-out body, about %.2f mm deep%s'
                  % (f['part'], f['mm3'], f['deep'], scad_parts.where(f['box'])))
    clash = sum(f['mm3'] is not None for f in found)
    done = len(names) - (len(found) - clash)
    print('%d part%s checked in %.1f s, %d clash%s%s' % (
        done, '' if done == 1 else 's', time.time() - s, clash, '' if clash == 1 else 'es',
        ', %d could not be checked' % (len(found) - clash) if len(found) > clash else ''))
    if a.json:
        with open(a.json, 'w', encoding='utf8') as f:
            json.dump({'parts': names, 'clashes': found}, f, indent=1)
    sys.exit(1 if found else 0)


if __name__ == '__main__':
    main()
