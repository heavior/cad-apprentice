"""Mesh checks on an exported STL: the Fusion side's stl_check (watertight, faces the same way, how many
pieces, size) plus the volume. Plain Python, no numpy.

Usage: mesh.py part.stl [...]      prints one JSON line per file
"""
import array, json, os, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                                'fusion', 'tests'))
import stl_check


def volume(path):
    # The signed volume of the closed mesh in mm³ (sum of tetrahedra from the origin). Holes still give
    # a number, so read it together with check()'s ok.
    v = 0.0
    for a, b, c in stl_check.read(path):
        v += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0])
              + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6.0
    return v


def area(path):
    # The surface area of the mesh in mm².
    a = 0.0
    for p, q, r in stl_check.read(path):
        u = (q[0] - p[0], q[1] - p[1], q[2] - p[2])
        v = (r[0] - p[0], r[1] - p[1], r[2] - p[2])
        a += 0.5 * ((u[1] * v[2] - u[2] * v[1]) ** 2 + (u[2] * v[0] - u[0] * v[2]) ** 2
                    + (u[0] * v[1] - u[1] * v[0]) ** 2) ** 0.5
    return a


def bad_edges(path, n=3, digits=5):
    """Where the first n bad edges are: [(kind, (x, y, z), (x, y, z))], kind 'open' or 'same way'.
    Matches stl_check's counting, so a failed check can say where to look."""
    edges, out = {}, []
    for t in stl_check.read(path):
        k = [tuple(round(c, digits) for c in p) for p in t]
        if len(set(k)) < 3:
            continue
        for a, b in ((k[0], k[1]), (k[1], k[2]), (k[2], k[0])):
            edges[(a, b)] = edges.get((a, b), 0) + 1
    for (a, b), c in edges.items():
        if c > 1:
            out.append(('same way', a, b))
        elif (b, a) not in edges:
            out.append(('open', a, b))
        if len(out) >= n:
            break
    return out


def to_binary(path):
    """Rewrite an STL as binary STL (32-bit numbers, what slicers write), without the triangles that
    collapse at 32 bits. Returns 1 when it rewrote the file, 0 when it was binary already or empty."""
    import struct
    with open(path, 'rb') as f:
        head = f.read(84)
    size = os.path.getsize(path)
    if len(head) == 84 and size == 84 + 50 * struct.unpack('<I', head[80:84])[0]:
        return 0
    tris = stl_check.read(path)
    if not tris:
        return 0
    # A triangle whose points merge at 32 bits has no area: slicers drop it, and so does this, so the file
    # holds only real faces. check() fails the part when the faces left don't close (binary_breaks).
    f32 = lambda q: tuple(array.array('f', q))
    tris = [t for t in tris if len({f32(q) for q in t}) == 3]
    out = bytearray(b'binary STL'.ljust(80, b' ') + struct.pack('<I', len(tris)))
    for a, b, c in tris:
        u = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
        v = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
        n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
        l = (n[0] ** 2 + n[1] ** 2 + n[2] ** 2) ** 0.5 or 1.0
        out += struct.pack('<12fH', n[0] / l, n[1] / l, n[2] / l, *a, *b, *c, 0)
    with open(path, 'wb') as f:
        f.write(out)
    return 1


def binary_breaks(path):
    """The mesh as a slicer reads it from a binary STL: every number rounded to 32 bits, and points joined
    only when exactly equal. Returns (flat, broken, at): triangles whose points merged into a line or a
    point, edges not matched by exactly one edge going the other way, and a point of the first flat
    triangle (or None). The rounding check above can't see this: it joins points 1e-5 mm apart and
    skips the triangles that collapse."""
    tris = stl_check.read(path)
    v = array.array('f', [c for t in tris for p in t for c in p])  # 'f' rounds each number to 32 bits
    ids, faces, flat, at = {}, [], 0, None
    for i in range(len(tris)):
        f = tuple(ids.setdefault(tuple(v[9 * i + 3 * j:9 * i + 3 * j + 3]), len(ids)) for j in range(3))
        if len(set(f)) < 3:
            flat += 1
            if at is None:
                at = tuple(v[9 * i:9 * i + 3])
            continue
        faces.append(f)
    edges = {}
    for f in faces:
        for e in ((f[0], f[1]), (f[1], f[2]), (f[2], f[0])):
            edges[e] = edges.get(e, 0) + 1
    broken = sum(1 for (a, b), c in edges.items() if c != 1 or edges.get((b, a), 0) != 1)
    return flat, broken, at


def where(path):
    # ' First at (x, y, z)–(x, y, z); ...' for a problem line, or ''.
    bad = bad_edges(path)
    if not bad:
        return ''
    f = lambda p: '(%s)' % ', '.join('%g' % round(c, 2) for c in p)
    return ' First at ' + '; '.join('%s–%s' % (f(a), f(b)) for _, a, b in bad) + '.'


def check(path, pieces=1):
    """stl_check's result plus volume, and 'problems': a list of plain-words reasons it fails.
    pieces: how many separate bodies the part should have (rule SCAD-15); None skips that check."""
    r = stl_check.check(path)
    r['volume'] = volume(path)
    p = []
    if r['triangles'] == 0:
        p.append('the mesh is empty')
    if r['open_edges']:
        p.append('%d open edges: the mesh is not watertight.%s' % (r['open_edges'], where(path)))
    if r['same_way_edges']:
        p.append('%d edges used the same way twice: faces turned over, or two bodies touching on an edge, '
                 'often two faces that meet flush (move one a hair, eps, into the other).%s'
                 % (r['same_way_edges'], where(path)))
    if pieces is not None and r['pieces'] != pieces:
        p.append('%d separate pieces, expected %d. When that is meant (parts that print apart, or a sealed '
                 'hollow, which counts its inside surface as a piece too), say so in pieces = [["part", %d]] '
                 '(rule SCAD-15)' % (r['pieces'], pieces, r['pieces']))
    flat, broken, at = binary_breaks(path) if r['triangles'] else (0, 0, None)
    r['binary_flat'], r['binary_broken'] = flat, broken
    # Triangles that only collapse leave a closed mesh once dropped (to_binary drops them, and so do
    # slicers): a sliver where two faces cross at a shallow angle. Edges that break are a real hole.
    if broken and not r['open_edges'] and not r['same_way_edges']:
        what = ' and '.join(x for x in ('%d triangles collapse' % flat if flat else '', '%d edges break' % broken))
        p.append('as binary STL (32-bit numbers, what slicers read) %s: points under about 1e-6 mm apart merge '
                 'into one. Most often a face lies exactly in the plane of another solid\'s face, or a corner '
                 'sits exactly on it: move one a hair (eps) into or out of the other.%s'
                 % (what, (' First at (%s).' % ', '.join('%g' % round(c, 2) for c in at)) if at else ''))
    if r['triangles'] and r['volume'] <= 0:
        p.append('volume %.3f mm³: the faces point inward' % r['volume'])
    r['problems'] = p
    r['ok'] = not p  # stl_check's ok wants one piece; here pieces decides
    return r


def text(r):
    s = r['size']
    if not s:
        return 'no triangles: the part is empty'
    return '%d triangles, %.1f × %.1f × %.1f mm, %.0f mm³, %d piece%s' % (
        r['triangles'], s[0], s[1], s[2], r['volume'], r['pieces'], '' if r['pieces'] == 1 else 's')


if __name__ == '__main__':
    for f in sys.argv[1:]:
        print(json.dumps(dict(check(f, None), file=f)))
