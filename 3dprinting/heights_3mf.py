"""What a .3mf ties to heights: height ranges, and the layer heights set by hand.

update_3mf.py and ranges_3mf.py use it; it has no command of its own. It needs numpy only to work
out where a range goes on a changed part. The rules are in 3dprinting/rules.md, "Colour bands by
height".

- Metadata/layer_config_ranges.xml: each object's ranges, min_z to max_z over the plate, with the
  settings used there.
- Metadata/layer_heights_profile.txt: the layer heights set by hand, a line per object:
  object_id=1|z;height;z;height... The slicer drops the whole line, without a word, when its last z
  is not the object's height (Bambu Studio, checked by slicing on 2026-12-23).
- Both number the objects from 1 in the order of the build items in 3D/3dmodel.model, not by id.
- Metadata/custom_gcode_per_layer.xml: a plate's pauses and filament changes, by height.

When a part changes, a range's ends move with the part and its settings stay. Each end keeps its
distance to the nearest flat face that both shapes have (the bottom and the top count). The two
shapes' cross-sections, matched from the bottom up, say which face is which. An end is "to check"
when the shape around it changed or it could belong to two places.
"""
import re, shlex, sys
import xml.etree.ElementTree as ET

from build_3mf import xml_attr, xml_text

RANGES = 'Metadata/layer_config_ranges.xml'
CURVES = 'Metadata/layer_heights_profile.txt'
PAUSES = 'Metadata/custom_gcode_per_layer.xml'
END = 1e-3       # mm: a curve that ends further than this from the top is dropped by the slicer
NEAR = 0.15      # mm: two heights this close are one place
GONE = 0.12      # what it costs to say a slice of the old shape is gone, against a poor match
STEP = 0.002     # and a little for each slice left out, so equal slices pair up first
CLOSE = 0.2      # an end this near a flat face, of the way to the next one, belongs to that face
SAME = 0.01      # slices that differ less than this, on average, are the same shape
EXACT = 5e-4     # and less than this, one by one, nothing at all changed there


def local(el):
    return el.tag.rsplit('}', 1)[-1]


# ---------- the files ----------

def objects(files):
    """The project's objects in the order Bambu Studio numbers them: [(object id, name)]. The ranges file
    counts objects from 1 in the order of the build items in 3D/3dmodel.model, not by their ids and not
    in model_settings.config's order, which Bambu Studio may save shuffled (seen 2026-12-07: a saved
    project listed back_piece first in model_settings, but its slice used the stripes of range objects
    1 and 2 on forward_piece and back_piece, the first two build items)."""
    names = {oid: xml_text(re.search(r'key="name" value="([^"]*)"', body).group(1))
             for oid, body in re.findall(r'<object id="(\d+)">(.*?)</object>', files['Metadata/model_settings.config'], re.S)}
    order = []
    for t in re.findall(r'<item [^>]*/>', files['3D/3dmodel.model']):
        oid = re.search(r'\bobjectid="([^"]*)"', t).group(1)
        if oid in names and oid not in order:
            order.append(oid)
    return [(oid, names[oid]) for oid in order]


def read_ranges(text):
    """{range object number: [(min_z, max_z, {option: value})]} from the ranges file's text."""
    out = {}
    if not text:
        return out
    for o in ET.fromstring(text.encode()):
        if local(o) == 'object':
            out[int(o.get('id'))] = [(float(r.get('min_z')), float(r.get('max_z')),
                                      {e.get('opt_key'): e.text or '' for e in r if local(e) == 'option'})
                                     for r in o if local(r) == 'range']
    return out


def write_ranges(ranges):
    """The ranges file's text, written the way Bambu Studio writes it."""
    out = ['<?xml version="1.0" encoding="utf-8"?>', '<objects>']
    for n in sorted(ranges):
        if not ranges[n]:
            continue
        out.append(' <object id="%d">' % n)
        for lo, hi, opts in sorted(ranges[n], key=lambda r: r[0]):
            out.append('  <range min_z="%.9g" max_z="%.9g">' % (lo, hi))
            out += ['   <option opt_key="%s">%s</option>' % (xml_attr(k), xml_attr(str(v))) for k, v in opts.items()]
            out.append('  </range>')
        out.append(' </object>')
    out.append('</objects>')
    return '\n'.join(out) + '\n'


def curves_text(files):
    """The layer heights file's text. read_3mf keeps a .txt as the bytes it is."""
    text = files.get(CURVES) or ''
    return text.decode('utf-8', 'surrogateescape') if isinstance(text, bytes) else text


def read_curves(text):
    """{object number: [(z, layer height)]} from the layer heights file's text."""
    out = {}
    for n, row in re.findall(r'^object_id=(\d+)\|(.*)$', text or '', re.M):
        v = [float(x) for x in row.strip().strip(';').split(';') if x]
        if len(v) > 1:
            out[int(n)] = list(zip(v[::2], v[1::2]))
    return out


def with_curve(text, n, curve):
    """The layer heights file's text with object n's line replaced. Points that stay keep their digits."""
    def row(m):
        v = [x for x in m.group(2).strip().strip(';').split(';') if x]
        old = [(float(a), float(b), a + ';' + b) for a, b in zip(v[::2], v[1::2])]
        return m.group(1) + ';'.join(old[k][2] if k < len(old) and old[k][:2] == p else '%f;%f' % p for k, p in enumerate(curve))
    return re.sub(r'^(object_id=%d\|)([^\r\n]*)' % n, row, text, count=1, flags=re.M)


def pauses(text):
    """{plate number: [height]} from the pauses file's text."""
    out = {}
    for body in re.findall(r'<plate>(.*?)</plate>', text or '', re.S):
        k = re.search(r'<plate_info id="(\d+)"', body)
        if k:
            out[int(k.group(1))] = [float(z) for z in re.findall(r'<layer [^>]*?top_z="([^"]+)"', body)]
    return {k: v for k, v in out.items() if v}


# ---------- layer heights set by hand ----------

def fit_curve(curve, top):
    """The same layer heights at the same places, with the end moved to the part's new top: cut off
    there, or the last height goes on up to it."""
    out = [p for p in curve if p[0] < top - END]
    if len(out) < len(curve):
        (a, ha), (b, hb) = out[-1] if out else curve[0], curve[len(out)]
        out.append((top, ha + (hb - ha) * (top - a) / (b - a) if b > a else hb))
    else:
        out.append((top, curve[-1][1]))
    return out


# ---------- where a height went ----------

def numpy_or_stop():
    try:
        import numpy
        return numpy
    except ImportError:
        sys.exit('A changed part has height ranges, and working out where they go on the new shape needs numpy. Nothing '
                 'written. Run it as: uv run --no-project --with numpy python3 ' + ' '.join(shlex.quote(a) for a in sys.argv))


def slices(np, t, count):
    """The part cut into count slices from its bottom (z = 0) to its top. Each: the root of its area,
    its outline's length, and its extent (x from, x to, y from, y to)."""
    top = t[:, :, 2].max()
    out = np.zeros((count, 6))
    t = t[np.argsort(t[:, :, 2].min(1))]
    lo, hi = t[:, :, 2].min(1), t[:, :, 2].max(1)
    for k in range(count):
        z = (k + .5) * top / count
        q = t[:np.searchsorted(lo, z)]
        q = q[hi[:len(q)] > z]
        if not len(q):
            continue
        up = q[:, :, 2] > z
        one = up.sum(1) == 1                         # one corner above the cut and two below, or the reverse
        lone, r = np.where(one, up.argmax(1), (~up).argmax(1)), np.arange(len(q))
        a, b, c = q[r, lone], q[r, (lone + 1) % 3], q[r, (lone + 2) % 3]
        cut = lambda p, o: (p + (o - p) * ((z - p[:, 2]) / (o[:, 2] - p[:, 2]))[:, None])[:, :2]
        p1, p2 = cut(a, b), cut(a, c)
        area = abs((np.where(one, 1, -1) * (p1[:, 0] * p2[:, 1] - p1[:, 1] * p2[:, 0])).sum()) / 2
        every = np.vstack([p1, p2])
        l, h = every.min(0), every.max(0)
        out[k] = area ** .5, np.hypot(*(p2 - p1).T).sum(), l[0], h[0], l[1], h[1]
    return out


def scaled(np, p, ref):
    """Slices as parts of a size: ref's width and depth, each part measured from its own middle."""
    def span(q, i):
        full = q[q[:, 1] > 0]
        return (full[:, i].min(), full[:, i + 1].max()) if len(full) else (0, 1)
    w, d = [max(b - a, 1e-9) for a, b in (span(ref, 2), span(ref, 4))]
    x, y = [sum(span(p, i)) / 2 for i in (2, 4)]
    return np.column_stack([p[:, 0] / (w * d) ** .5, p[:, 1] / (2 * (w + d)), (p[:, 2:4] - x) / w / 2, (p[:, 4:6] - y) / d / 2])


def align(np, old, new, exact=False):
    """Matches two stacks of slices in order; slices may be left out on either side. Returns, for each
    border between old slices and each between new ones, the cost of the best match in which they are
    one place; the best cost of all; and how much each two slices differ. exact pairs only slices that
    are the same, and leaves out as few of the others as it can."""
    diff = np.zeros((len(old), len(new)))
    for k in range(6):
        diff += abs(old[:, k][:, None] - new[:, k][None])
    n, m = diff.shape
    pair = np.minimum(diff, 2 * GONE)
    p = np.pad(diff, 1, constant_values=9.)
    gone = np.minimum(np.minimum(p[1:-1, :-1], p[1:-1, 1:]), GONE) + STEP    # old slice i left out at new border j
    added = np.minimum(np.minimum(p[:-1, 1:-1], p[1:, 1:-1]), GONE) + STEP   # new slice j left out at old border i
    if exact:
        pair, gone, added = np.where(diff < EXACT, 0, 9.), np.full_like(gone, STEP), np.full_like(added, STEP)

    def run(pair, gone, added):
        f = np.zeros((n + 1, m + 1))
        f[0, 1:] = np.cumsum(added[0])
        for i in range(n):
            best = f[i] + gone[i]
            best[1:] = np.minimum(best[1:], f[i, :-1] + pair[i])
            c = np.concatenate([[0], np.cumsum(added[i + 1])])
            f[i + 1] = np.minimum.accumulate(best - c) + c
        return f
    f = run(pair, gone, added)
    back = run(pair[::-1, ::-1], gone[::-1, ::-1], added[::-1, ::-1])[::-1, ::-1]
    return f + back, f[-1, -1], diff


def in_common(np, diff):
    """How many slices the two stacks have in common, unchanged and in the same order."""
    best = np.zeros(diff.shape[1] + 1)
    for same in diff < EXACT:
        best[1:] = np.maximum(best[1:], best[:-1] + same)
        best = np.maximum.accumulate(best)
    return best[-1]


def flats(np, t):
    """The part's flat level faces: [(z, area, 1 up or -1 down)], leaving out the tiny ones."""
    level = np.ptp(t[:, :, 2], axis=1) < 1e-3
    q = t[level]
    n = np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0])[:, 2] / 2
    least = 5e-4 * np.ptp(t[:, :, 0]) * np.ptp(t[:, :, 1])
    out = []
    for way in (1, -1):
        side = n * way > 0
        zs, areas = q[side][:, 0, 2], abs(n[side])
        by = np.argsort(zs)
        for group in np.split(by, np.flatnonzero(np.diff(zs[by]) > .02) + 1):
            if len(group) and areas[group].sum() >= least:
                out.append((float(np.average(zs[group], weights=areas[group])), float(areas[group].sum()), way))
    return sorted(out)


def follow(np, old, new):
    """A function from a height on the old part to (the height on the new one, whether it is sure).
    old and new are the parts' triangles, turned as they print, bottoms at z = 0."""
    old, new = np.asarray(old, float), np.asarray(new, float)
    h, h2 = float(old[:, :, 2].max()), float(new[:, :, 2].max())
    step = max(.05, max(h, h2) / 1200)
    n, m = max(1, round(h / step)), max(1, round(h2 / step))
    a, b = slices(np, old, n), slices(np, new, m)
    # The part may have grown as a whole, or only got something wider added. When one shape is the other with
    # slices left out, it kept its size; otherwise take the reading that fits better.
    kept, grown = [align(np, scaled(np, a, a), scaled(np, b, r)) for r in (a, b)]
    if in_common(np, kept[2]) > .97 * min(n, m):
        kept = grown = align(np, scaled(np, a, a), scaled(np, b, a), exact=True)
    cost, best, diff = min(kept, grown, key=lambda r: r[1])
    fits = cost <= best + 3 * STEP
    level = abs(h - h2) < 1e-3                       # as tall as before

    def place(z):
        """The range of new heights that old height z could be, and whether it is one range with no gaps."""
        row = fits[min(n, max(0, round(z / h * n)))]
        lo, hi = row.argmax(), m - row[::-1].argmax()
        return lo * h2 / m, hi * h2 / m, bool(row[lo:hi + 1].all())

    def put_in(z, lo, hi):
        """Something of another shape was put in right at z, so z could be on either side of it."""
        i, new = min(n, max(0, round(z / h * n))), slice(round(lo / h2 * m) + 1, round(hi / h2 * m) - 1)
        beside = diff[max(0, i - 2):i + 2, new]      # two slices each way: a border can fall inside one
        return beside.size > 0 and beside.min(0).max() > SAME

    def unlike(z, z2):
        """How much the shapes differ within a millimeter of z on the old part and z2 on the new: (on average, at most)."""
        i, j, r = round(z / h * n), round(z2 / h2 * m), max(1, round(1 / step))
        d = [diff[i + k, j + k] for k in range(-r, r) if 0 <= i + k < n and 0 <= j + k < m]
        return (sum(d) / len(d), max(d)) if d else (1, 1)

    def stays(z):
        """The part is as tall as before, and within a millimeter above z, or below it, nothing changed."""
        i, r = round(z / h * n), max(1, round(1 / step))
        return level and any(all(diff[k, k] < EXACT for k in range(max(0, i + a), min(n, m, i + b))) and 0 < i < n for a, b in ((0, r), (-r, 0)))

    # The flat faces both shapes have: (old height, new height, whether no other face could be the one).
    anchors, faces, alone = [(0., 0., True), (h, h2, True)], flats(np, new), []
    for z, area, way in flats(np, old):
        lo, hi, one = place(z)
        same = [f for f in faces if f[2] == way and lo - 2 * NEAR <= f[0] <= hi + 2 * NEAR and .5 < f[1] / area < 2]
        if same and NEAR < z < h - NEAR:
            z2 = min(same, key=lambda f: abs(f[1] - area))[0]
            anchors.append((z, z2, one and max(f[0] for f in same) - min(f[0] for f in same) < NEAR))
        elif NEAR < z < h - NEAR:
            alone.append((z, area, way))

    def gone_to(z):
        """Where the flat face at z may have gone: a face like it, at a height where the old part had none."""
        return [f[0] for a, area, way in alone if abs(a - z) < NEAR for f in faces
                if f[2] == way and .5 < f[1] / area < 2 and NEAR < f[0] < h2 - NEAR and all(abs(f[0] - p[1]) > NEAR for p in anchors)]

    def where(z):
        if z <= 0:
            return z, True
        if z >= h - NEAR:                            # a range may reach past the top; it goes on doing so
            return z + h2 - h, True
        near, near2, only = min(anchors, key=lambda p: abs(p[0] - z))
        by_face = z + near2 - near
        lo, hi, one = place(z)
        room = min((abs(p[0] - near) for p in anchors if (p[0] - near) * (z - near) > 0), default=0)
        if only and one and abs(z - near) <= max(NEAR, CLOSE * room) and lo - NEAR <= by_face <= hi + NEAR:
            return by_face, abs(z - near) > NEAR or not put_in(z, lo, hi) or abs(by_face - z) < NEAR and stays(z)    # at that face, or just past it
        moved = gone_to(z)
        if moved:
            return min(moved, key=lambda f: abs(f - by_face)), False
        if hi - lo > 4 * NEAR:                       # plain walls on both sides: nothing says where it went
            return by_face, level and by_face == z and lo - NEAR <= z <= hi + NEAR and unlike(z, z)[1] < EXACT
        if level and abs(by_face - z) > NEAR and lo - NEAR <= z <= hi + NEAR:    # a face near it moved, the part didn't grow
            return by_face, False
        if lo - NEAR <= by_face <= hi + NEAR:
            return by_face, True
        mid = (lo + hi) / 2
        if unlike(z, mid)[0] < SAME:                 # the very same shape, found somewhere else
            return round(mid, 2), True
        return by_face, False
    return where


def move_ranges(name, ranges, where, pinned=None):
    """The ranges at their new heights, settings untouched, and what to say: (ranges, lines, problems).
    pinned: {old height: new height} the agent worked out from the design; it wins."""
    pinned, out, lines, problems = pinned or {}, [], [], []
    came, guesses = {}, {}                           # {new height: the old ones that went there}, {old height: its guess}

    def go(z):
        for old, new in pinned.items():
            if abs(old - z) < 5e-3:
                return new, True
        return where(z)
    for lo, hi, opts in ranges:
        (a, sure_a), (b, sure_b) = go(lo), go(hi)
        a, b = round(a, 4), round(b, 4)
        what = ', '.join('%s %s' % ('filament' if k == 'extruder' else k, v) for k, v in opts.items())
        if b - a < .04:
            if abs(b - a) < .04 and all(any(abs(old - z) < 5e-3 for old in pinned) for z in (lo, hi)):
                lines.append(name + ': range %g-%g mm taken out, as asked (%s)' % (lo, hi, what))
            else:
                problems.append(name + ': range %g-%g mm (%s) has no place on the new shape' % (lo, hi, what))
            continue
        for z, new, sure in ((lo, a, sure_a), (hi, b, sure_b)):
            came.setdefault(new, set()).add(z)
            if not sure:
                guesses[z] = new
        out.append((a, b, opts))
        moved = abs(a - lo) > 1e-4 or abs(b - hi) > 1e-4
        lines.append(name + ': range %g-%g mm %s, settings kept (%s)' % (lo, hi, 'is now %g-%g mm' % (a, b) if moved else 'stays', what))
    for z, new in guesses.items():
        fix = 'run again with --heights %s:%g=HEIGHT (%s:%g=HEIGHT if this run is not saved)' % (shlex.quote(name), new, shlex.quote(name), z) \
            if len(came[new]) == 1 else 'give the ranges again with ranges_3mf.py, as %s mm all went there' % ' and '.join('%g' % x for x in sorted(came[new]))
        lines.append('WARNING: %s: %g mm is a guess for where %g mm went: the shape around it changed. Work it out from the design; '
                     'if it is another height, %s' % (name, new, z, fix))
    out.sort(key=lambda r: r[0])
    for (a, b, _), (c, d, _) in zip(out, out[1:]):
        if c < b - 1e-4:
            problems.append(name + ': ranges %g-%g and %g-%g mm now overlap' % (a, b, c, d))
    return out, lines, problems


# ---------- a whole update ----------

def triangles(files, oid):
    """An object's triangles as its first copy stands on the plate, its bottom at z = 0. Modifiers and
    supports drawn as parts are left out: they don't count in its height."""
    model, ms = files['3D/3dmodel.model'], files['Metadata/model_settings.config']
    numbers = lambda tag: list(map(float, re.search(r'transform="([^"]*)"', tag).group(1).split())) if 'transform="' in tag else \
        [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0]
    turn = lambda m, p: tuple(p[0] * m[k] + p[1] * m[3 + k] + p[2] * m[6 + k] + m[9 + k] for k in range(3))
    item = next(t for t in re.findall(r'<item [^>]*/>', model) if re.search(r'\bobjectid="%s"' % oid, t))
    settings = re.search(r'<object id="%s">(.*?)</object>' % oid, ms, re.S).group(1)
    extra = [pid for pid, kind in re.findall(r'<part id="(\d+)" subtype="([^"]*)"', settings) if kind != 'normal_part']
    out = []
    for tag in re.findall(r'<component [^>]*/>', re.search(r'<object id="%s"[^>]*>\s*<components>(.*?)</components>' % oid, model, re.S).group(1)):
        pid, where = re.search(r'\bobjectid="([^"]*)"', tag).group(1), re.search(r'p:path="/?([^"]*)"', tag)
        if pid in extra:
            continue
        body = re.search(r'<object id="%s"[^>]*>\s*<mesh>(.*?)</mesh>' % pid, files[where.group(1)] if where else model, re.S).group(1)
        a, b = numbers(tag), numbers(item)
        v = [turn(b, turn(a, tuple(map(float, p)))) for p in re.findall(r'<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"', body)]
        out += [(v[int(i)], v[int(j)], v[int(k)]) for i, j, k in re.findall(r'<triangle v1="(\d+)" v2="(\d+)" v3="(\d+)"', body)]
    low = min(p[2] for t in out for p in t)
    return [tuple((x, y, z - low) for x, y, z in t) for t in out]


def update(files, orig, changed, pinned):
    """After the changed objects (ids) got their new meshes: moves their ranges and fits their layer
    heights. pinned: {object name: {old height: new height}}, for any object. Changes files. Returns (lines to
    print, problems, the ranges the file should hold now)."""
    ranges, curves = read_ranges(files.get(RANGES)), read_curves(curves_text(files))
    lines, problems = [], []
    objs = objects(orig)
    for name in pinned:
        ends = [z for n, (oid, x) in enumerate(objs, 1) if x == name for r in ranges.get(n, []) for z in r[:2]]
        for old in pinned[name]:
            if not any(abs(old - z) < 5e-3 for z in ends):
                problems.append('--heights %s: no range of a part named so starts or ends at %g mm%s'
                                % (name, old, ' (they do at %s)' % ', '.join('%g' % z for z in sorted(set(ends))) if ends else ''))
    before = dict(ranges)
    for n, (oid, name) in enumerate(objs, 1):
        if oid not in changed and pinned.get(name) and ranges.get(n):    # its mesh was updated before; only a height is put right
            ranges[n], said, bad = move_ranges(name, ranges[n], lambda z: (z, True), pinned[name])
            lines, problems = lines + said, problems + bad
        if oid not in changed or not (ranges.get(n) or curves.get(n)):
            continue
        old, new = triangles(orig, oid), triangles(files, oid)
        top, top2 = [max(p[2] for t in ts for p in t) for ts in (old, new)]
        if ranges.get(n):
            np = numpy_or_stop()
            ranges[n], said, bad = move_ranges(name, ranges[n], follow(np, old, new), pinned.get(name))
            lines, problems = lines + said, problems + bad
        if curves.get(n):
            end = curves[n][-1][0]
            if abs(end - top) > .01:
                lines.append('WARNING: %s: its layer heights set by hand end at %g mm, but the part was %g mm tall already, so '
                             'the slicer was not using them. They are left as they are' % (name, end, top))
            elif abs(top - top2) > END or abs(end - top2) > END:
                files[CURVES] = with_curve(curves_text(files), n, fit_curve(curves[n], top2)).encode('utf-8', 'surrogateescape')
                lines.append('%s: layer heights set by hand kept, %s' % (name, 'cut off at the new top, %.4g mm' % top2 if top2 < top else
                             'with the last one, %g mm, going on from %.4g to the new top, %.4g mm' % (curves[n][-1][1], top, top2)))
            else:
                lines.append('%s: layer heights set by hand kept' % name)
    if ranges != before:
        files[RANGES] = write_ranges(ranges)
    stops, ms = pauses(files.get(PAUSES)), orig['Metadata/model_settings.config']
    names = dict(objs)
    for plate in re.findall(r'<plate>(.*?)</plate>', ms, re.S):
        k = re.search(r'key="plater_id" value="(\d+)"', plate)
        here = sorted({names[o] for o in re.findall(r'key="object_id" value="(\d+)"', plate) if o in changed and o in names})
        if k and here and int(k.group(1)) in stops:
            lines.append('WARNING: plate %s has pauses or filament changes at %s mm, left as they are. %s changed: check they still '
                         'come at the right height' % (k.group(1), ', '.join('%g' % z for z in stops[int(k.group(1))]), ', '.join(here)))
    return lines, problems, ranges


def lost(files, orig, ranges):
    """What an update must not change, and did: each object's and part's own settings, its
    layer heights, and its ranges but for the moves update() made. A list of problems, empty when all is kept."""
    moving = ('matrix', 'source_offset_x', 'source_offset_y', 'source_offset_z')

    def settings(text):
        out = {}
        for o in ET.fromstring(text.encode()):
            if local(o) == 'object':
                out[o.get('id')] = [(e.get('key'), e.get('value')) for e in o if local(e) == 'metadata' and e.get('key')]
                for p in o:
                    if local(p) == 'part':
                        out[o.get('id'), p.get('id')] = [(e.get('key'), e.get('value')) for e in p if local(e) == 'metadata'
                                                         and e.get('key') not in moving]
        return out
    out, names = [], dict(objects(orig))
    was, now = [settings(f['Metadata/model_settings.config']) for f in (orig, files)]
    for k in was:
        if was[k] != now.get(k):
            out.append('%s would lose settings of its own' % names.get(k if isinstance(k, str) else k[0], k))
    if objects(files)[:len(names)] != objects(orig):
        out.append('the objects would change their order, and with it whose ranges are whose')
    was, now = [read_curves(curves_text(f)) for f in (orig, files)]
    for n, curve in was.items():
        kept, ends = now.get(n, []), len(curve) - 1
        if not kept or any(p != q for p, q in zip(curve[:ends], kept[:-1])):
            out.append('object %d would lose layer heights set by hand' % n)
    now = read_ranges(files.get(RANGES))
    for n, rs in ranges.items():
        kept, rs = [sorted(x, key=lambda r: r[:2]) for x in (now.get(n, []), rs)]
        if len(kept) != len(rs) or any(max(abs(p[0] - q[0]), abs(p[1] - q[1])) > 1e-4 or p[2] != q[2] for p, q in zip(kept, rs)):
            out.append('object %d has other height ranges than it should' % n)
    return out
