"""Decals: pictures laid on a part's skin in the viewer (rule DESIGN-35; viewer/README.md, decals.json).

  python3 <kit>/tools/decals.py place PART.stl --from X,Y,Z --dir DX,DY,DZ [--up UX,UY,UZ]

place casts a ray from --from along --dir at the part's STL (in its file's coordinates, mm) and prints
where it first meets the skin, ready to paste into a decal's entry in decals.json:

  {"at": [x, y, z], "normal": [x, y, z], "up": [x, y, z]}

normal is the hit face's, turned toward where the ray came from. up is --up laid flat on the skin, or
without it the part's +z laid flat on the skin (+x where the skin faces up or down). Exits 2 when the
ray meets nothing. Plain Python: reads binary and ASCII STL.
"""
import argparse, json, math, os, sys

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(KIT, 'fusion', 'tests'))
import stl_check  # noqa: E402
sys.path.pop(0)

EPS = 1e-12
NEAR_Z = 0.9                 # a normal this close to ±z takes +x as its up


def sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
def cross(a, b): return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
def scale(a, k): return (a[0] * k, a[1] * k, a[2] * k)


def unit(a):
    n = math.sqrt(dot(a, a))
    if n < EPS:
        raise ValueError('a zero vector')
    return scale(a, 1 / n)


def hit(tris, origin, d):
    """The nearest crossing of the ray with the triangles (Möller–Trumbore): (t, triangle) or None."""
    best = None
    for a, b, c in tris:
        e1, e2 = sub(b, a), sub(c, a)
        p = cross(d, e2)
        det = dot(e1, p)
        if abs(det) < EPS:
            continue                 # the ray runs along the triangle
        inv = 1 / det
        s = sub(origin, a)
        u = dot(s, p) * inv
        if u < 0 or u > 1:
            continue
        q = cross(s, e1)
        v = dot(d, q) * inv
        if v < 0 or u + v > 1:
            continue
        t = dot(e2, q) * inv
        if t > EPS and (best is None or t < best[0]):
            best = (t, (a, b, c))
    return best


def flat(v, n):
    """v laid flat on a surface with normal n, as a unit vector; None when v is along n."""
    w = sub(v, scale(n, dot(v, n)))
    return None if math.sqrt(dot(w, w)) < 1e-6 else unit(w)


def place(tris, origin, direction, up=None):
    d = unit(direction)
    found = hit(tris, origin, d)
    if not found:
        return None
    t, (a, b, c) = found
    n = unit(cross(sub(b, a), sub(c, a)))
    if dot(n, d) > 0:
        n = scale(n, -1)             # toward where the ray came from
    if up is not None:
        u = flat(unit(up), n)
        if u is None:
            raise ValueError('--up runs along the skin\'s normal there: give one that lies across the skin')
    else:
        u = flat((1, 0, 0) if abs(n[2]) > NEAR_Z else (0, 0, 1), n)
    at = tuple(o + k * t for o, k in zip(origin, d))
    r = lambda v, k: [round(x, k) + 0.0 for x in v]    # + 0.0: no -0.0
    return {'at': r(at, 3), 'normal': r(n, 4), 'up': r(u, 4)}


def three(text):
    try:
        v = tuple(float(x) for x in text.split(','))
    except ValueError:
        v = ()
    if len(v) != 3 or not all(math.isfinite(x) for x in v):
        raise argparse.ArgumentTypeError('%r: three numbers with commas, such as 0,-50,10' % text)
    return v


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sp = ap.add_subparsers(dest='cmd', required=True)
    p = sp.add_parser('place', help='where a ray meets the part: at, normal and up for decals.json')
    p.add_argument('stl', help="the part's STL file")
    p.add_argument('--from', dest='origin', type=three, required=True, help='where the ray starts, mm: X,Y,Z')
    p.add_argument('--dir', type=three, required=True, help='which way it goes: DX,DY,DZ')
    p.add_argument('--up', type=three, help="the picture's top, laid flat on the skin (default: +z, or +x on a skin facing up or down)")
    a = ap.parse_args(argv)
    if not os.path.isfile(a.stl):
        ap.exit(1, 'No file %s\n' % a.stl)
    tris = stl_check.read(a.stl)
    if not tris:
        ap.exit(1, 'No triangles in %s\n' % a.stl)
    try:
        out = place(tris, a.origin, a.dir, a.up)
    except ValueError as e:
        ap.exit(1, ('--dir is zero: give the way the ray goes' if str(e) == 'a zero vector' and a.up is None else str(e)) + '\n')
    if out is None:
        ap.exit(2, 'The ray from %s along %s meets nothing in %s\n' % (','.join('%g' % x for x in a.origin),
                                                                         ','.join('%g' % x for x in a.dir), a.stl))
    print(json.dumps(out))


if __name__ == '__main__':
    main()
