"""Mesh checks on an exported STL: the Fusion side's stl_check (watertight, faces the same way, how many
pieces, size) plus the volume. Plain Python, no numpy.

Usage: mesh.py part.stl [...]      prints one JSON line per file
"""
import json, os, sys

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


def where(path):
    # ' First at (x, y, z)–(x, y, z); ...' for a problem line, or ''.
    bad = bad_edges(path)
    if not bad:
        return ''
    f = lambda p: '(%s)' % ', '.join('%g' % round(c, 2) for c in p)
    return ' First at ' + '; '.join('%s–%s' % (f(a), f(b)) for _, a, b in bad) + '.'


def check(path, pieces=1):
    """stl_check's result plus volume, and 'problems': a list of plain-words reasons it fails.
    pieces: how many separate bodies the part should have (rule SCAD-14); None skips that check."""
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
                 '(rule SCAD-14)' % (r['pieces'], pieces, r['pieces']))
    if r['triangles'] and r['volume'] <= 0:
        p.append('volume %.3f mm³: the faces point inward' % r['volume'])
    r['problems'] = p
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
