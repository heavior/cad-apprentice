"""Paint on a .3mf's meshes: the seams a design asks for, and what the person painted in the slicer.

build_3mf.py and update_3mf.py use it; it has no command of its own. It needs numpy only to move
paint onto a changed mesh. The rules are in 3dprinting/rules.md, "Seams".

A seams file is JSON. For each part (its STL's name without .stl), the lines its seam follows:

  {"frame": [{"line": [[0, -15, 0], [0, -15, 40]]},
             {"line": [[20, 0, 0], [20, 0, 40]], "width": 4, "block": true}]}

line    two or more points on the part's skin, in mm, in the STL's own coordinates (the design's).
width   how wide the paint is, in mm: 2 when left out, 50 at most.
block   true keeps the seam away from the line instead. Where two lines overlap, the later one wins.
A part with an empty list gets no seam paint, and update_3mf.py takes off the paint it has.

How the slicer keeps paint: an attribute on a <triangle>, paint_seam="..." (others: paint_supports,
paint_color, paint_fuzzy_skin). Its hex digits are read from the last to the first. A digit's low two
bits say how many of the triangle's sides are halved (0: not cut, the high two bits are the paint);
in a cut triangle the high two bits name the corner the cut starts from, and its pieces follow, last
one first. Paint 1 is "here", 2 is "not here"; 3 and up go on in the next digit.
"""
import json, math, re, shlex, sys, unicodedata

SEAM = 'paint_seam'
HERE, NOT_HERE = 1, 2
WIDTH = 2.0    # mm, a painted line's width
WIDEST = 50.0  # mm
PIECE = 0.25   # mm: a triangle on the edge of the paint is cut until its sides are this short
SAME = 0.1     # mm: the new skin this close to the old one is the same skin, only meshed again
MOVED = 2.0    # mm: a face that moved this little keeps its paint
MANY = 40000   # triangles, old and new: moving paint between more takes minutes
WHAT = {SEAM: 'seam', 'paint_supports': 'support', 'paint_color': 'color', 'paint_fuzzy_skin': 'fuzzy skin'}
TRIANGLE = re.compile(r'<triangle v1="(\d+)" v2="(\d+)" v3="(\d+)"([^>]*?)/?>')
VERTEX = re.compile(r'<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"')


# ---------- points and triangles ----------

def sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def mid(a, b):
    return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2)


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def area(t):
    n = cross(sub(t[1], t[0]), sub(t[2], t[0]))
    return math.sqrt(dot(n, n)) / 2


def unit_normal(t):
    n = cross(sub(t[1], t[0]), sub(t[2], t[0]))
    size = math.sqrt(dot(n, n))
    return (n[0] / size, n[1] / size, n[2] / size) if size else (0, 0, 0)


def ball(t):
    """The middle of a triangle and the distance from it to the farthest corner."""
    (ax, ay, az), (bx, by, bz), (cx, cy, cz) = t
    c = ((ax + bx + cx) / 3, (ay + by + cy) / 3, (az + bz + cz) / 3)
    return c, max(math.dist(c, t[0]), math.dist(c, t[1]), math.dist(c, t[2]))


def nearest(p, t):
    """The point of a triangle nearest to p."""
    a, b, c = t
    ab, ac, ap = sub(b, a), sub(c, a), sub(p, a)
    d1, d2 = dot(ab, ap), dot(ac, ap)
    if d1 <= 0 and d2 <= 0:
        return a
    bp = sub(p, b)
    d3, d4 = dot(ab, bp), dot(ac, bp)
    if d3 >= 0 and d4 <= d3:
        return b
    vc = d1 * d4 - d3 * d2
    if vc <= 0 and d1 >= 0 and d3 <= 0:
        k = d1 / (d1 - d3)
        return (a[0] + k * ab[0], a[1] + k * ab[1], a[2] + k * ab[2])
    cp = sub(p, c)
    d5, d6 = dot(ab, cp), dot(ac, cp)
    if d6 >= 0 and d5 <= d6:
        return c
    vb = d5 * d2 - d1 * d6
    if vb <= 0 and d2 >= 0 and d6 <= 0:
        k = d2 / (d2 - d6)
        return (a[0] + k * ac[0], a[1] + k * ac[1], a[2] + k * ac[2])
    va = d3 * d6 - d5 * d4
    if va <= 0 and d4 - d3 >= 0 and d5 - d6 >= 0:
        k = (d4 - d3) / ((d4 - d3) + (d5 - d6))
        return (b[0] + k * (c[0] - b[0]), b[1] + k * (c[1] - b[1]), b[2] + k * (c[2] - b[2]))
    s = va + vb + vc
    if not s:
        return a
    v, w = vb / s, vc / s
    return (a[0] + ab[0] * v + ac[0] * w, a[1] + ab[1] * v + ac[1] * w, a[2] + ab[2] * v + ac[2] * w)


def to_segment(p, a, b):
    ab = sub(b, a)
    size = dot(ab, ab)
    k = max(0, min(1, dot(sub(p, a), ab) / size)) if size else 0
    return math.dist(p, (a[0] + k * ab[0], a[1] + k * ab[1], a[2] + k * ab[2]))


def box_of(t, grow=0):
    xs, ys, zs = zip(*t)
    return (min(xs) - grow, min(ys) - grow, min(zs) - grow, max(xs) + grow, max(ys) + grow, max(zs) + grow)


def meet(a, b):
    return a[0] <= b[3] and b[0] <= a[3] and a[1] <= b[4] and b[1] <= a[4] and a[2] <= b[5] and b[2] <= a[5]


class Boxes:
    """Finds the triangles whose boxes meet a box: a tree of boxes, halved at the middle one."""

    def __init__(self, tris, ids=None):
        self.boxes = {i: box_of(tris[i]) for i in (range(len(tris)) if ids is None else ids)}
        self.root = self.node(list(self.boxes)) if self.boxes else None

    def node(self, ids):
        b = [self.boxes[i] for i in ids]
        whole = tuple(min(x[k] for x in b) for k in range(3)) + tuple(max(x[k] for x in b) for k in range(3, 6))
        if len(ids) <= 8:
            return whole, ids, None
        k = max(range(3), key=lambda k: whole[k + 3] - whole[k])
        ids.sort(key=lambda i: self.boxes[i][k] + self.boxes[i][k + 3])
        half = len(ids) // 2
        return whole, self.node(ids[:half]), self.node(ids[half:])

    def find(self, box):
        out, todo = [], [self.root] if self.root else []
        while todo:
            whole, a, b = todo.pop()
            if not meet(whole, box):
                continue
            if b is None:
                out += [i for i in a if meet(self.boxes[i], box)]
            else:
                todo += [a, b]
        return out


# ---------- the paint code ----------
# A triangle's paint as a tree: a number (one paint all over) or (sides, corner, [pieces]).

def pieces(t, sides, corner):
    """A triangle cut the way the slicer cuts it."""
    a, b, c = t[corner:] + t[:corner]
    if sides == 1:
        d = mid(b, c)
        return [(a, b, d), (d, c, a)]
    if sides == 2:
        d, e = mid(a, b), mid(a, c)
        return [(a, d, e), (d, b, e), (b, c, e)]
    d, e, f = mid(a, b), mid(b, c), mid(c, a)
    return [(a, d, f), (d, b, e), (e, c, f), (d, e, f)]


def read_code(code):
    """The tree a paint code holds. ValueError on one the slicer wouldn't write."""
    digits = iter([int(x, 16) for x in reversed(code)])

    def walk(depth=0):
        n = next(digits)
        sides, high = n & 3, n >> 2
        if sides:
            if high > 2 or depth > 60:
                raise ValueError('not a paint code')
            return (sides, high, [walk(depth + 1) for _ in range(sides + 1)][::-1])
        if high < 3:
            return high
        paint, n = 3, next(digits)
        while n == 15:
            paint, n = paint + 15, next(digits)
        return paint + n
    try:
        tree = walk()
    except StopIteration:
        raise ValueError('not a paint code')
    if next(digits, None) is not None:
        raise ValueError('not a paint code')
    return tree


def write_code(tree):
    """The code for a tree, '' when nothing is painted."""
    out = []

    def walk(t):
        if isinstance(t, tuple):
            sides, corner, kids = t
            out.append(corner << 2 | sides)
            for k in reversed(kids):
                walk(k)
        elif t < 3:
            out.append(t << 2)
        else:
            t -= 3
            out.append(12)
            while t >= 15:
                out.append(15)
                t -= 15
            out.append(t)
    walk(tree)
    return '' if tree == 0 else ''.join('%X' % n for n in reversed(out))


def leaves(tree, t):
    """The pieces of a painted triangle: (paint, piece) each, the bare ones (paint 0) too."""
    if isinstance(tree, tuple):
        for kid, piece in zip(tree[2], pieces(t, tree[0], tree[1])):
            yield from leaves(kid, piece)
    else:
        yield tree, t


def how_to_cut(t):
    """(sides, corner): only the long sides are halved, so a sliver gets rounder pieces."""
    long = [math.dist(t[1], t[2]), math.dist(t[2], t[0]), math.dist(t[0], t[1])]  # by the corner across
    halve = [x > max(long) / 2 for x in long]
    sides = sum(halve)
    return sides, 0 if sides == 3 else halve.index(True) if sides == 1 else halve.index(False)


def join(sides, corner, kids):
    """A cut triangle's tree, or one paint when all its pieces have the same."""
    if not isinstance(kids[0], tuple) and all(k == kids[0] for k in kids):
        return kids[0]
    return sides, corner, kids


def cut(t, look, near):
    """The tree of a triangle. look(triangle, near) gives its paint, or None to cut it, and what's near
    it, for its pieces."""
    paint, near = look(t, near)
    if paint is not None:
        return paint
    sides, corner = how_to_cut(t)
    return join(sides, corner, [cut(p, look, near) for p in pieces(t, sides, corner)])


# ---------- seams from the design ----------

def read_seams(path):
    """A seams file as {part: [(points, width, paint)]}. Stops on anything it can't read."""
    def bad(why):
        sys.exit('--seams %s: %s. Nothing written' % (path, why))

    def once(pairs):
        names = [unicodedata.normalize('NFC', k) for k, _ in pairs]    # a Mac may write an accent as a letter of its own
        for k in names:
            if names.count(k) > 1:
                bad('"%s" is there twice, and only one can count' % k)
        return dict(pairs)
    try:
        with open(path, encoding='utf-8-sig') as f:
            data = json.load(f, object_pairs_hook=once)
    except OSError as e:
        bad(e.strerror)
    except (ValueError, RecursionError) as e:
        bad('not JSON (%s)' % e)

    def number(x):
        return isinstance(x, (int, float)) and not isinstance(x, bool) and abs(x) < 1e6    # not NaN either
    if not isinstance(data, dict):
        bad('it must be {"part": [{"line": [[x, y, z], [x, y, z]]}]}')
    out = {}
    for part, lines in data.items():
        if not isinstance(lines, list):
            bad('%s must be a list of lines' % part)
        out[part] = []
        for i, l in enumerate(lines):
            at = '%s, line %d' % (part, i + 1)
            if not isinstance(l, dict):
                bad('%s must be {"line": [[x, y, z], [x, y, z]]}' % at)
            for k in l:
                if k not in ('line', 'width', 'block'):
                    bad('%s: unknown "%s". It can have "line", "width" and "block"' % (at, k))
            pts, width, block = l.get('line'), l.get('width', WIDTH), l.get('block', False)
            if not isinstance(pts, list) or len(pts) < 2 or not all(isinstance(p, list) and len(p) == 3 and all(map(number, p)) for p in pts):
                bad('%s: "line" must be two or more points, each [x, y, z] in mm' % at)
            if not number(width) or not 2 * PIECE <= width <= WIDEST:
                bad('%s: "width" must be %g to %g mm' % (at, 2 * PIECE, WIDEST))
            if not isinstance(block, bool):
                bad('%s: "block" must be true or false' % at)
            out[part].append(([tuple(map(float, p)) for p in pts], float(width), NOT_HERE if block else HERE))
    return out


def seam_paint(part, tris, lines):
    """The seam code for each triangle ('' for a bare one) and the painted pieces, [(paint, piece)].
    Stops when a line lies off the part's skin, and warns when a stretch of one does."""
    if not lines:
        return [''] * len(tris), []
    segments = [(a, b, width / 2, paint) for pts, width, paint in lines for a, b in zip(pts, pts[1:])]

    def look(t, near):
        c, r = ball(t)
        near = [s for s in near if to_segment(c, s[0], s[1]) < s[2] + r]
        for a, b, half, paint in reversed(near):    # the later line wins
            if max(math.dist(t[k], t[k - 1]) for k in range(3)) <= PIECE:
                if to_segment(c, a, b) <= half:
                    return paint, near
            elif all(to_segment(p, a, b) <= half for p in t):
                return paint, near
            else:
                return None, near
        return 0, near
    boxes = [box_of(s[:2], s[2]) for s in segments]
    whole = tuple(min(b[k] for b in boxes) for k in range(3)) + tuple(max(b[k] for b in boxes) for k in range(3, 6))
    codes, painted, close = [], [], []
    for t in tris:
        b = box_of(t)
        near = [s for s, sb in zip(segments, boxes) if meet(b, sb)] if meet(b, whole) else []
        tree = 0
        if near:
            close.append(t)
            tree = cut(t, look, near)
            painted += [x for x in leaves(tree, t) if x[0]]
        codes.append(write_code(tree))
    find = Boxes(close)
    for i, (pts, width, paint) in enumerate(lines):
        off, total = [], 0
        for a, b in zip(pts, pts[1:]):
            n = max(1, math.ceil(math.dist(a, b) / (width / 2)))
            for k in range(n + 1):
                p = tuple(a[j] + (b[j] - a[j]) * k / n for j in range(3))
                total += 1
                if not any(math.dist(p, nearest(p, close[j])) <= width / 2 for j in find.find(box_of([p], width / 2))):
                    off.append(p)
        if len(off) == total:
            lo, hi = box_of([p for t in tris for p in t])[:3], box_of([p for t in tris for p in t])[3:]
            sys.exit('--seams: %s, line %d is nowhere on the part\'s skin, nothing written. The line goes from %s to %s; '
                     'the part, from %s to %s' % (part, i + 1, show(pts[0]), show(pts[-1]), show(lo), show(hi)))
        if off:
            print('WARNING: %s: %d%% of seam line %d is off the part\'s skin, first at %s. No paint there'
                  % (part, max(1, round(100 * len(off) / total)), i + 1, show(off[0])))
    return codes, painted


def reach(tris, painted, up):
    """How high a part's seam paint goes, in words. Heights are from the part's own lowest point; up is
    the direction that points up from the plate, as long as the part is scaled that way in the slicer. The
    slicer picks its own spot on a bare layer."""
    heights = [dot(p, up) for t in tris for p in t]
    low, top = min(heights), max(heights)
    spans = sorted((min(z) - low, max(z) - low) for z in ([dot(p, up) for p in t] for paint, t in painted if paint == HERE))
    if not spans:
        return None
    bare, at = [], 0
    for a, b in spans + [(top - low, top - low)]:
        if a - at > 0.5:
            bare.append('%.1f to %.1f' % (at, a))
        at = max(at, b)
    return 'the seam paint covers the whole height, %.1f mm' % (top - low) if not bare else \
        'the seam paint covers part of the height, %.1f mm. The slicer picks the seam itself at %s mm up' % (top - low, ', '.join(bare))


def show(p):
    return '(%s)' % ', '.join('%g' % round(x, 2) for x in p)


# ---------- paint the person made ----------

def read_mesh(body):
    """A mesh's triangles, each as three points, and each one's paint, {attribute: code}."""
    v = [tuple(map(float, m)) for m in VERTEX.findall(body)]
    tris, paint = [], []
    for a, b, c, rest in TRIANGLE.findall(body):
        tris.append((v[int(a)], v[int(b)], v[int(c)]))
        paint.append(dict(re.findall(r'\b(paint_\w+)="([^"]+)"', rest)) if 'paint_' in rest else {})
    return tris, paint


class Corners:
    """Gives points within tol of each other one number."""

    def __init__(self, tol=1e-3):
        self.tol, self.cells, self.points = tol, {}, []

    def number(self, p, add=False):
        size = 10 * self.tol
        spans = [{math.floor((x - self.tol) / size), math.floor((x + self.tol) / size)} for x in p]
        for x in spans[0]:
            for y in spans[1]:
                for z in spans[2]:
                    for i in self.cells.get((x, y, z), ()):
                        if math.dist(p, self.points[i]) <= self.tol:
                            return i
        if not add:
            return None
        self.points.append(p)
        self.cells.setdefault(tuple(math.floor(x / size) for x in p), []).append(len(self.points) - 1)
        return len(self.points) - 1


class Skin:
    """A mesh to ask for the point nearest to another, among the faces that look the same way."""

    def __init__(self, tris):
        self.tris, self.normals = tris, [unit_normal(t) for t in tris]
        self.boxes = Boxes(tris)

    def facing(self, box, normal):
        return [i for i in self.boxes.find(box) if dot(self.normals[i], normal) >= 0.5]

    def distance(self, p, normal, reach):
        """How far p is from the skin, or None beyond reach."""
        d = min((math.dist(p, nearest(p, self.tris[i])) for i in self.facing(box_of([p], reach), normal)), default=None)
        return d if d is not None and d <= reach else None


def numpy_or_stop():
    try:
        import numpy
        return numpy
    except ImportError:
        sys.exit('A changed part has paint on it, and moving the paint to the new mesh needs numpy. Nothing written. '
                 'Run it as: uv run --no-project --with numpy python3 ' + ' '.join(shlex.quote(a) for a in sys.argv))


def distances(np, p, t):
    """How far each point of p is from the triangle in the same row of t."""
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    size = np.sqrt((n * n).sum(1))
    out, inside = np.inf, size > 1e-12
    for k in range(3):
        a = t[:, k]
        ab, ap = t[:, (k + 1) % 3] - a, p - a
        along = np.clip((ap * ab).sum(1) / np.maximum((ab * ab).sum(1), 1e-30), 0, 1)
        d = ap - along[:, None] * ab
        out = np.minimum(out, (d * d).sum(1))
        inside &= (ap * np.cross(n, ab)).sum(1) >= 0
    height = ((p - t[:, 0]) * n).sum(1) / np.maximum(size, 1e-30)
    return np.where(inside, np.abs(height), np.sqrt(out))


def recut(np, tris, near, olds, paints, gone):
    """The trees of new triangles, painted as the old pieces near them are.

    olds are the old pieces, paints their paints; near[i] lists the ones to look at for tris[i].
    gone(i, points) says at which of the points, on the old skin near tris[i], the face is gone.
    All triangles are cut together, level by level: a table of pairs, a new piece and an old one near
    it, gets shorter as the pieces get smaller."""
    middles = olds.mean(1)
    radii = np.sqrt(((olds - middles[:, None]) ** 2).sum(2)).max(1)
    nodes = [0] * len(tris)    # a paint, or (sides, corner, [nodes])
    unsure = {}                # by triangle: the nodes painted only if the old face is gone, and where
    count = np.array([len(x) for x in near])
    work = [(np.array(tris), np.arange(len(tris)), np.arange(len(tris)), np.repeat(np.arange(len(tris)), count), np.concatenate(near))]
    while work:
        t, node, owner, i, k = work.pop()
        if len(i) > 500000 and len(t) > 1:    # by halves, to spare the memory
            half = len(t) // 2
            left = i < half
            work += [(t[half:], node[half:], owner[half:], i[~left] - half, k[~left]), (t[:half], node[:half], owner[:half], i[left], k[left])]
            continue
        c = t.mean(1)
        r = np.sqrt(((t - c[:, None]) ** 2).sum(2)).max(1)
        top = np.sqrt(((t - np.roll(t, 1, 1)) ** 2).sum(2)).max(1)

        def least(x, empty):
            out = np.full(len(t), empty, x.dtype)
            if len(i):
                at = np.flatnonzero(np.r_[True, i[1:] != i[:-1]])
                out[i[at]] = np.minimum.reduceat(x, at)
            return out
        # Nothing farther than the nearest old piece plus 2 r is the nearest to any point of a new one.
        far = np.sqrt(((c[i] - middles[k]) ** 2).sum(1))
        keep = far - radii[k] <= np.minimum(least(far, np.inf), MOVED + r)[i] + 2 * r[i]
        i, k = i[keep], k[keep]
        d = distances(np, c[i], olds[k])
        best = least(d, np.inf)
        keep = d <= (best + 2 * r)[i] + 1e-9
        i, k, d = i[keep], k[keep], d[keep]
        low, high = least(paints[k], 0), -least(-paints[k], 0)
        one = low == high
        bare = (best - r > MOVED) | (one & (low == 0))
        whole = one & ~bare & (best <= SAME)
        some = whole[i]
        a, b = i[some], k[some]
        for corner in range(3):    # all of the piece lies on that paint
            reach = np.full(len(t), np.inf)
            np.minimum.at(reach, a, distances(np, t[a, corner], olds[b]))
            whole &= reach <= SAME
        small = ~bare & ~whole & (top <= np.where(one, 1, PIECE))
        first = np.zeros(len(t), int)
        nearest_one = d == best[i]
        first[i[nearest_one]] = k[nearest_one]
        here = paints[first]
        put = small & (best <= MOVED) & (here > 0)
        for x in np.flatnonzero(whole | put):
            nodes[node[x]] = int(here[x])
        for x in np.flatnonzero(put & (best > SAME)):
            unsure.setdefault(int(owner[x]), []).append((node[x], nearest(tuple(c[x]), tuple(map(tuple, olds[first[x]])))))
        parents, kids, ids = [], [], []
        for x in np.flatnonzero(~(bare | whole | small)):
            p = tuple(map(tuple, t[x].tolist()))
            sides, corner = how_to_cut(p)
            nodes[node[x]] = sides, corner, list(range(len(nodes), len(nodes) + sides + 1))
            ids += nodes[node[x]][2]
            nodes += [0] * (sides + 1)
            parents += [x] * (sides + 1)
            kids += pieces(p, sides, corner)
        if kids:    # each piece starts from its triangle's pairs
            parents = np.array(parents)
            count = np.bincount(i, minlength=len(t))
            start = np.cumsum(count) - count
            n = count[parents]
            at = np.arange(n.sum()) + np.repeat(start[parents] - (np.cumsum(n) - n), n)
            work.append((np.array(kids), np.array(ids), owner[parents], np.repeat(np.arange(len(kids)), n), k[at]))
    # Off the old skin, the paint moves only when the old face is gone from there, so a new face beside a
    # painted one stays bare.
    for x, spots in unsure.items():
        for (n, _), yes in zip(spots, gone(x, np.array([p for _, p in spots]))):
            if not yes:
                nodes[n] = 0

    def tree(n):
        return join(nodes[n][0], nodes[n][1], [tree(x) for x in nodes[n][2]]) if isinstance(nodes[n], tuple) else nodes[n]
    return [tree(n) for n in range(len(tris))]


def carry(old, paint, new, up, part='', say=None):
    """The old mesh's paint on a new mesh of the same part, both in one frame.

    Returns the new triangles' [(turn, {attribute: code})], and {attribute: (mm2 painted before, mm2
    painted now, mm2 with no place on the new mesh)}. turn says which corner the triangle must start from for its
    code to be right. A triangle that is still there keeps its code as it is. On the others, the paint
    goes where the old skin had it; a face that moved by up to MOVED takes its paint along. Seam paint
    on a top or a bottom does nothing, so losing it there doesn't count; up says which way is up. A line
    about paint that can't be read is added to say."""
    say = [] if say is None else say
    corners = Corners()
    at = {}
    for i, t in enumerate(old):
        n = [corners.number(p, add=True) for p in t]
        for k in range(3):
            at[tuple(n[k:] + n[:k])] = (i, k)
    out, same, fresh = [], set(), []
    for j, t in enumerate(new):
        i, k = at.get(tuple(corners.number(p) for p in t), (None, 0))
        if i is None:
            fresh.append(j)
            out.append((0, {}))
        else:    # the new triangle starts at the old one's corner k
            same.add(i)
            out.append(((3 - k) % 3, dict(paint[i])))
    report = {}
    was, now = Skin(old), Skin(new)
    for kind in sorted({k for p in paint for k in p}):
        trees, unread = {}, []
        for i, p in enumerate(paint):
            if kind in p:
                try:
                    trees[i] = read_code(p[kind])
                except ValueError:
                    unread.append(i)
        if any(i not in same for i in unread):
            say.append('WARNING: %s: the %s paint on %d of its triangles can\'t be read, and is lost where the face changed. '
                       'Tell the person: check it' % (part, WHAT.get(kind, kind), sum(i not in same for i in unread)))
        spots, near = Boxes(old, trees), {}
        for j in fresh:
            b = box_of(new[j], MOVED)
            if spots.find(b):
                close = was.facing(b, now.normals[j])
                if any(i in trees for i in close):
                    near[j] = close
        if near:
            np = numpy_or_stop()
            olds, paints, at = [], [], {}
            for i in sorted({i for close in near.values() for i in close}):
                l = list(leaves(trees.get(i, 0), old[i]))
                at[i] = np.arange(len(olds), len(olds) + len(l))
                olds += [p for _, p in l]
                paints += [x for x, _ in l]
            cut_up = list(near)

            def gone(x, points):
                j = cut_up[x]
                around = np.array([new[i] for i in now.facing(box_of(new[j], MOVED + SAME), now.normals[j])])
                return [distances(np, np.repeat([p], len(around), 0), around).min() > SAME for p in points]
            for j, tree in zip(cut_up, recut(np, [new[j] for j in cut_up], [np.concatenate([at[i] for i in near[j]]) for j in cut_up],
                                             np.array(olds), np.array(paints), gone)):
                if tree:
                    out[j][1][kind] = write_code(tree)
        # A paint is lost where the new mesh has none of it near, looking the same way.
        painted = {}
        for (turn, codes), t in zip(out, new):
            if kind in codes and readable(codes[kind]):
                for s, p in leaves(read_code(codes[kind]), t[turn:] + t[:turn]):
                    if s:
                        painted.setdefault(s, []).append(p)
        after = sum(area(p) for ps in painted.values() for p in ps)
        there = {s: Skin(ps) for s, ps in painted.items()}
        before = lost = 0
        for i, tree in trees.items():
            for s, p in leaves(tree, old[i]):
                if not s:
                    continue
                before += area(p)
                if i not in same and not (kind == SEAM and abs(dot(was.normals[i], up)) > 0.95):
                    todo = [p]
                    while todo:    # a big piece is asked about bit by bit
                        p = todo.pop()
                        c, r = ball(p)
                        if r > 2:
                            todo += pieces(p, 3, 0)
                        elif s not in there or there[s].distance(c, was.normals[i], MOVED) is None:
                            lost += area(p)
        report[kind] = before, after, lost
    return out, report


def readable(code):
    try:
        read_code(code)
        return True
    except ValueError:
        return False


def repaint(part, old_body, offset, xml, centre, up, lines=None):
    """The paint for a part's new mesh, for with_paint(), and the lines that say what became of it.
    None when there is no paint to keep or make. Both meshes are placed by their STLs' own
    coordinates: a corner plus offset, or plus centre. up points up from the plate (reach()). lines are the design's
    seams for the part, which take the place of its seam paint; None keeps that too."""
    old, paint = read_mesh(old_body)
    new, _ = read_mesh(xml)
    if lines is None and not any(paint):
        return None

    def place(tris, o):
        return [tuple((p[0] + o[0], p[1] + o[1], p[2] + o[2]) for p in t) for t in tris]

    def fit(o):
        """How many corners the old mesh, placed at o, has in common with the new one."""
        return len(there & {tuple(round(p[k] + o[k], 2) for k in range(3)) for p in ends})
    new = place(new, centre)
    there, ends = {tuple(round(x, 2) for x in p) for t in new for p in t}, {p for t in old for p in t}
    # A part drawn somewhere else since then matches when both sit on their middles.
    at = offset if fit(offset) >= fit(centre) else centre
    if ends:    # drawn somewhere else and another size: its sides that are as long as before say how far it moved
        a, b = box_of(ends), box_of(there)
        moved = tuple(b[k] - a[k] if abs(b[k + 3] - b[k] - a[k + 3] + a[k]) < .01 else at[k] for k in range(3))
        at = max(at, moved, key=fit)
    other = at
    if ends and (at not in (offset, centre) or not fit(at)):    # drawn somewhere else and another size, maybe: a side or a corner may still match
        ways = [[b[k] - a[k], (b[k] + b[k + 3] - a[k] - a[k + 3]) / 2, b[k + 3] - a[k + 3]] for k in range(3)]
        other = max([at] + [(x, y, z) for x in ways[0] for y in ways[1] for z in ways[2]], key=fit)
    if any(paint) and len(old) + len(new) > MANY:
        print('%s: moving the paint to a mesh this fine takes minutes' % part, flush=True)
    size, before = math.hypot(*up) or 1, 0
    if lines is not None:    # its own seam paint goes, so there is nothing to carry of it
        before = sum(area(p) for codes, t in zip(paint, old) if readable(codes.get(SEAM, '')) for s, p in leaves(read_code(codes[SEAM]), t) if s)
        paint = [{k: c for k, c in codes.items() if k != SEAM} for codes in paint]

    def carried(o):
        said = []
        return carry(place(old, o), paint, new, tuple(x / size for x in up), part, said) + (said,)
    out, report, say = carried(at)
    if other != at and sum(r[2] for r in report.values()) > .5:    # the part's own place comes first; the other only if no paint loses more
        again = carried(other)
        more = [again[1][kind][2] - r[2] for kind, r in report.items()]
        if max(more) < 1e-6 and min(more) < -1e-6:
            out, report, say = again
    if lines is not None:
        # The design's seams are worked out on the triangles as carry() turned them for the other paint.
        codes, painted = seam_paint(part, [t[turn:] + t[:turn] for (turn, _), t in zip(out, new)], lines)
        for (_, kinds), code in zip(out, codes):
            kinds.pop(SEAM, None)
            if code:
                kinds[SEAM] = code
        if lines:
            say.append('seams painted from the design: %.1f mm2%s' % (sum(area(p) for _, p in painted),
                                                                     ', in place of %.1f mm2' % before if before else ''))
        elif before:
            say.append('seam paint taken off: %.1f mm2' % before)
    for kind, (was, now, lost) in report.items():
        what = WHAT.get(kind, kind)
        if not was:    # none of it could be read, and carry() said so
            continue
        say.append('%s paint kept: %.1f mm2, it was %.1f' % (what, now, was))
        if lost > 0.5:
            say.append('WARNING: %s: %.1f mm2 of its %s paint is lost, on faces that are gone, changed or moved more than %g mm. '
                       'Tell the person: where the face is still there, it needs painting again' % (part, lost, what, MOVED))
    high = reach(new, [x for (turn, kinds), t in zip(out, new) if readable(kinds.get(SEAM, ''))
                       for x in leaves(read_code(kinds[SEAM]), t[turn:] + t[:turn])], up)
    if high:
        say.append(high)
    return out, say


def same_seams(old_body, xml, paint):
    """The seam paint is the one the old mesh already has, triangle by triangle. xml is the same mesh,
    maybe with its triangles in another order."""
    def seams(body):
        return {tuple(tuple(round(x, 3) for x in p) for p in t): codes[SEAM].upper() for t, codes in zip(*read_mesh(body)) if SEAM in codes}
    return seams(old_body) == seams(with_paint(xml, paint))


def with_paint(xml, paint):
    """A mesh's XML with [(turn, {attribute: code})] written on its triangles."""
    todo = iter(paint)

    def one(g):
        turn, codes = next(todo)
        v = [g.group(1), g.group(2), g.group(3)]
        return '<triangle v1="%s" v2="%s" v3="%s"%s/>' % (*(v[turn:] + v[:turn]), ''.join(' %s="%s"' % kv for kv in sorted(codes.items())))
    return TRIANGLE.sub(one, xml)
