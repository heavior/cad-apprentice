"""Thin spots measured on an exported STL, so a design's WALL echoes are not the only report of what is
too thin to print. Plain Python, no numpy.

Two kinds, both found from the mesh alone:
- thin wall: a ray from a face straight into the solid leaves it again within the limit (plates, fins,
  rods). Every face is tried, up to RAYS of them; a bigger mesh gets an even sample.
- small detail: a flat face narrower than the limit with sharp edges along it, at least one of them an
  outside corner (a ledge, a band or a groove wall that stands out less than a nozzle width). Faces
  between two inside corners are narrow gaps, not material, and are left out. So are the faces of a
  round surface, which meet their neighbours at shallow angles.

The limit is 0.32 mm, under the 0.4 mm nozzle on purpose: $fs = 0.4 draws a 0.4 mm round rod with five
sides, which measures 0.32 mm across its flats, and that is the rod the design asked for. Spots from
0.32 mm up to the nozzle width (0.4 mm) come back apart, as "near": a slicer may print them thinner than
drawn or leave them out, so they are reported, but a 0.4 mm rod lands there too, so they never fail.

Usage: thin.py part.stl [...]      prints one JSON line per file
"""
import json, math, os, random, sys, time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                                'fusion', 'tests'))
import stl_check

LIMIT_MM = 0.32
NOZZLE_MM = 0.4                         # spots from LIMIT_MM up to this are "near": reported apart
SHARP_COS = math.cos(math.radians(80))  # faces meeting at 80° or more make a sharp edge
RAYS = 200000                           # faces tried for thin walls; a bigger mesh gets an even sample.
NEAR_EPS_MM = 0.001                     # a wall drawn at the nozzle width measures 0.39999: not "near"
# Every face of a 35k-face bridge part takes 3.8 s against 2.6 s for 20k of them (2026-12-10).
CELL_MM = 2.0


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(u, v):
    return (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])


def _dot(u, v):
    return u[0] * v[0] + u[1] * v[1] + u[2] * v[2]


def _load(path):
    ids, pts, tris = {}, [], []
    for t in stl_check.read(path):
        f = []
        for p in t:
            k = (round(p[0], 4), round(p[1], 4), round(p[2], 4))
            if k not in ids:
                ids[k] = len(pts)
                pts.append(tuple(p))
            f.append(ids[k])
        if len(set(f)) == 3:
            tris.append(tuple(f))
    return pts, tris


def _ray_hit(o, d, a, b, c, far):
    # Möller–Trumbore: distance along d to triangle abc, or None.
    e1, e2 = _sub(b, a), _sub(c, a)
    p = _cross(d, e2)
    det = _dot(e1, p)
    if abs(det) < 1e-12:
        return None
    s = _sub(o, a)
    u = _dot(s, p) / det
    if u < 0 or u > 1:
        return None
    q = _cross(s, e1)
    v = _dot(d, q) / det
    if v < 0 or u + v > 1:
        return None
    t = _dot(e2, q) / det
    return t if 1e-6 < t <= far else None


def _other(edges, t, j, me):
    # The triangle across edge j of triangle t, or me when there is none.
    e = (t[j], t[(j + 1) % 3])
    ts = edges.get((min(e), max(e)), ())
    return next((x for x in ts if x != me), me) if len(ts) == 2 else me


def _depth(o, d, grid, tris, pts, me, limit):
    # How far a ray from o along d travels before it meets another face, up to limit (None past it).
    end = (o[0] + d[0] * limit, o[1] + d[1] * limit, o[2] + d[2] * limit)
    lo = [int(math.floor(min(o[k], end[k]) / CELL_MM)) for k in range(3)]
    hi = [int(math.floor(max(o[k], end[k]) / CELL_MM)) for k in range(3)]
    seen, best = set(), None
    for x in range(lo[0], hi[0] + 1):
        for y in range(lo[1], hi[1] + 1):
            for z in range(lo[2], hi[2] + 1):
                for j in grid.get((x, y, z), ()):
                    if j == me or j in seen:
                        continue
                    seen.add(j)
                    t = _ray_hit(o, d, *(pts[v] for v in tris[j]), best or limit)
                    if t is not None:
                        best = t
    return best


def measure(path, limit=LIMIT_MM, rays=RAYS, seed=1, near=NOZZLE_MM):
    """{'walls': [(mm, (x, y, z))], 'details': [...], 'near_walls': [...], 'near_details': [...],
    'faces': n, 'tried': n, 'seconds': s}: every thin spot under limit mm, and apart from them every spot
    from limit up to near mm, thinnest first, at most one per millimetre cube in each list."""
    s0 = time.time()
    far = max(limit, near - NEAR_EPS_MM if near else 0)
    pts, tris = _load(path)
    n = len(tris)
    nrm, area, cen = [], [], []
    for a, b, c in tris:
        cr = _cross(_sub(pts[b], pts[a]), _sub(pts[c], pts[a]))
        l = math.sqrt(_dot(cr, cr))
        nrm.append((cr[0] / l, cr[1] / l, cr[2] / l) if l else (0.0, 0.0, 0.0))
        area.append(l / 2)
        cen.append(tuple((pts[a][i] + pts[b][i] + pts[c][i]) / 3 for i in range(3)))

    # Small details: flat faces made of coplanar neighbours.
    edges = {}
    for i, t in enumerate(tris):
        for j in range(3):
            e = (t[j], t[(j + 1) % 3])
            edges.setdefault((min(e), max(e)), []).append(i)
    parent = list(range(n))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for e, ts in edges.items():
        if len(ts) == 2 and _dot(nrm[ts[0]], nrm[ts[1]]) > 0.99999:
            parent[root(ts[0])] = root(ts[1])
    faces = {}
    for i in range(n):
        f = faces.setdefault(root(i), {'area': 0.0, 'mid': [0.0, 0.0, 0.0], 'per': 0.0, 'sharp': 0.0, 'out': 0.0})
        f['area'] += area[i]
        for k in range(3):
            f['mid'][k] += cen[i][k] * area[i]
    for (p, q), ts in edges.items():
        if len(ts) != 2 or root(ts[0]) == root(ts[1]):
            continue
        l = math.dist(pts[p], pts[q])
        sharp = _dot(nrm[ts[0]], nrm[ts[1]]) <= SHARP_COS
        for me, other in ((ts[0], ts[1]), (ts[1], ts[0])):
            f = faces[root(me)]
            f['per'] += l
            if sharp:
                f['sharp'] += l
                w = [v for v in tris[other] if v not in (p, q)][0]
                if _dot(nrm[me], _sub(pts[w], pts[p])) < 0:  # the neighbour falls away: an outside corner
                    f['out'] += l
    details = []
    for f in faces.values():
        A, P = f['area'], f['per']
        if not A or not P:
            continue
        # A long face: the width of the rectangle with this area and perimeter. A round or square one:
        # 4A/P, a disc's diameter.
        q = P * P / 4 - 4 * A
        width = (P / 2 - math.sqrt(q)) / 2 if P * P / (4 * math.pi * A) > 2 and q > 0 else 4 * A / P
        if width < far and f['sharp'] >= 0.7 * P and f['out'] >= 0.3 * P:
            details.append((width, tuple(m / A for m in f['mid'])))

    # Thin walls: short rays straight in.
    grid = {}
    for i, (a, b, c) in enumerate(tris):
        lo = [int(math.floor(min(pts[a][k], pts[b][k], pts[c][k]) / CELL_MM)) for k in range(3)]
        hi = [int(math.floor(max(pts[a][k], pts[b][k], pts[c][k]) / CELL_MM)) for k in range(3)]
        for x in range(lo[0], hi[0] + 1):
            for y in range(lo[1], hi[1] + 1):
                for z in range(lo[2], hi[2] + 1):
                    grid.setdefault((x, y, z), []).append(i)
    order = list(range(n))
    if n > rays:
        random.Random(seed).shuffle(order)
        order = order[:rays]
    walls = []
    for i in order:
        d = (-nrm[i][0], -nrm[i][1], -nrm[i][2])
        if d == (0.0, 0.0, 0.0):
            continue
        # From the middle, and from the middle of each edge shared with a flat neighbour: a facet of a
        # round rod is two triangles, and only the edge between them lies over the rod's axis. The
        # thickest of these is the triangle's thickness.
        thick, at = 0.0, None
        for o in [cen[i]] + [tuple((pts[tris[i][j]][k] + pts[tris[i][(j + 1) % 3]][k]) / 2 for k in range(3))
                             for j in range(3) if root(i) == root(_other(edges, tris[i], j, i))]:
            t = _depth(o, d, grid, tris, pts, i, far)
            if t is None:
                thick = None
                break
            if t > thick:
                thick, at = t, tuple(o[k] + d[k] * t / 2 for k in range(3))
        if thick is not None and thick < far:
            walls.append((thick, at))

    def spots(found):
        out, cubes = [], set()
        for mm, at in sorted(found):
            c = tuple(int(math.floor(x)) for x in at)
            if c not in cubes:
                cubes.add(c)
                out.append((round(mm, 3), tuple(round(x, 2) for x in at)))
        return out
    return {'walls': spots([w for w in walls if w[0] < limit]), 'details': spots([w for w in details if w[0] < limit]),
            'near_walls': spots([w for w in walls if w[0] >= limit]),
            'near_details': spots([w for w in details if w[0] >= limit]),
            'faces': n, 'tried': len(order), 'seconds': round(time.time() - s0, 2)}


def sampled(r):
    """Plain words when the mesh had more faces than RAYS and only a sample was tried, else ''."""
    if r.get('tried', 0) < r.get('faces', 0):
        return ('tried %d of %d faces, an even sample: a thin spot can slip past. Raise thin.RAYS if a '
                'part this dense is the usual' % (r['tried'], r['faces']))
    return ''


def text(r, limit=LIMIT_MM, most=3, near=False):
    """Plain words for a log line, or '' when nothing is under the limit. near: the spots from the limit
    up to the nozzle width instead."""
    bits = []
    for key, what in (('walls', 'wall'), ('details', 'detail')):
        key = 'near_' + key if near else key
        if r.get(key):
            bits.append('%d %s spot%s, thinnest %s' % (
                len(r[key]), what, '' if len(r[key]) == 1 else 's',
                ', '.join('%.2f mm at (%s)' % (mm, ', '.join('%g' % x for x in at)) for mm, at in r[key][:most])))
    return '; '.join(bits)


def main():
    for p in sys.argv[1:]:
        print(json.dumps(dict(measure(p), file=p)))


if __name__ == '__main__':
    main()
