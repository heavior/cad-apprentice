"""Decals: pictures laid on a part's skin in the viewer (rule DESIGN-38; viewer/README.md, decals.json).

  python3 <kit>/tools/decals.py place PART.stl --from X,Y,Z --dir DX,DY,DZ [--up UX,UY,UZ]

place casts a ray from --from along --dir at the part's STL (in its file's coordinates, mm) and prints
where it first meets the skin, ready to paste into a decal's entry in decals.json:

  {"at": [x, y, z], "normal": [x, y, z], "up": [x, y, z]}

normal is the hit face's, turned toward where the ray came from. up is --up laid flat on the skin, or
without it the part's +z laid flat on the skin (+x where the skin faces up or down). Values may start
with a minus: --from -50,0,1. Plain Python: reads binary and ASCII STL.

Exits 0 with the JSON, 3 when the ray meets nothing, 2 when the command can't be read (argparse), and 1
for anything else it can't do (no file, not an STL, a zero --dir or --up, a ray that starts inside the
part), with a message saying why.
"""
import argparse, json, math, os, struct, sys

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(KIT, 'fusion', 'tests'))
import stl_check  # noqa: E402
sys.path.pop(0)

EPS = 1e-12
MISS = 3                     # the exit code when the ray meets nothing
VECTORS = ('--from', '--dir', '--up')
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


def crossings(tris, origin, d):
    """Every crossing of the ray with the triangles (Möller–Trumbore), nearest first: [(t, triangle)]."""
    found = []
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
        if t > EPS:
            found.append((t, (a, b, c)))
    return sorted(found, key=lambda f: f[0])


def hit(tris, origin, d):
    """The nearest crossing of the ray with the triangles: (t, triangle) or None."""
    found = crossings(tris, origin, d)
    return found[0] if found else None


def flat(v, n):
    """v laid flat on a surface with normal n, as a unit vector; None when v is along n."""
    w = sub(v, scale(n, dot(v, n)))
    return None if math.sqrt(dot(w, w)) < 1e-6 else unit(w)


def closed(tris):
    """True when every edge of the surface is shared by an even number of triangles: a surface with an
    inside. A sheet or a cup with its top off has edges used once, and no inside."""
    count = {}
    key = lambda v: tuple(round(x, 5) + 0.0 for x in v)
    for tri in tris:
        for i in range(3):
            p, q = key(tri[i]), key(tri[(i + 1) % 3])
            if p != q:
                e = (p, q) if p < q else (q, p)
                count[e] = count.get(e, 0) + 1
    return all(n % 2 == 0 for n in count.values())


def starts_inside(tris, found):
    """True when the ray starts inside a closed part: it crosses the skin an odd number of times, the
    crossings met at one point (a shared edge) counted once."""
    ts = [t for t, _ in found]
    n = sum(1 for i, t in enumerate(ts) if i == 0 or t - ts[i - 1] > 1e-7 * (1 + t))
    return n % 2 == 1 and closed(tris)


def place(tris, origin, direction, up=None):
    d = unit(direction)
    found = crossings(tris, origin, d)
    if not found:
        return None
    t, (a, b, c) = found[0]
    n = unit(cross(sub(b, a), sub(c, a)))
    if starts_inside(tris, found):
        at = tuple(o + k * t for o, k in zip(origin, d))
        raise ValueError('The ray starts inside the part: it meets the skin from within at %s. Start it '
                         'outside the part, on the side the picture faces' % ','.join('%g' % round(x, 3) for x in at))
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


def joined(argv):
    """--from -50,0,1 as --from=-50,0,1: argparse takes a value that starts with a minus for an option."""
    out, it = [], iter(argv)
    for x in it:
        if x in VECTORS:
            v = next(it, None)
            out.append(x if v is None else '%s=%s' % (x, v))
        else:
            out.append(x)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0], epilog=__doc__.split('\n\n')[-1].strip(),
                                 allow_abbrev=False)
    sp = ap.add_subparsers(dest='cmd', required=True)
    p = sp.add_parser('place', allow_abbrev=False, help='where a ray meets the part: at, normal and up for decals.json',
                      epilog=__doc__.split('\n\n')[-1].strip())
    p.add_argument('stl', help="the part's STL file")
    p.add_argument('--from', dest='origin', type=three, required=True, help='where the ray starts, mm: X,Y,Z')
    p.add_argument('--dir', type=three, required=True, help='which way it goes: DX,DY,DZ')
    p.add_argument('--up', type=three, help="the picture's top, laid flat on the skin (default: +z, or +x on a skin facing up or down)")
    a = ap.parse_args(joined(sys.argv[1:] if argv is None else argv))
    if not os.path.isfile(a.stl):
        ap.exit(1, 'No file %s\n' % a.stl)
    try:
        tris = stl_check.read(a.stl)
        if not all(len(t) == 3 and all(len(v) == 3 and all(math.isfinite(x) for x in v) for v in t) for t in tris):
            raise ValueError
    except (ValueError, IndexError, OSError, struct.error):
        ap.exit(1, "Can't read %s: not a valid STL file\n" % a.stl)
    if not tris:
        ap.exit(1, 'No triangles in %s\n' % a.stl)
    if math.hypot(*a.dir) < EPS:
        ap.exit(1, '--dir is zero: give the way the ray goes\n')
    if a.up is not None and math.hypot(*a.up) < EPS:
        ap.exit(1, "--up is zero: give the picture's top\n")
    try:
        out = place(tris, a.origin, a.dir, a.up)
    except ValueError as e:
        ap.exit(1, str(e) + '\n')
    if out is None:
        ap.exit(MISS, 'The ray from %s along %s meets nothing in %s\n' % (','.join('%g' % x for x in a.origin),
                                                                         ','.join('%g' % x for x in a.dir), a.stl))
    print(json.dumps(out))


if __name__ == '__main__':
    main()
