"""Reads a curved surface off a photo as lines: the edges the photo really has, joined into the parts they
belong to, each fitted with a smooth spline and saved with how sure it is (rule DESIGN-33). For the research
skill's "Read the surface".

  uv run --with numpy --with pillow --with scipy python3 <kit>/tools/curves.py COMMAND RESEARCH_DIR PHOTO [...]

  edges RESEARCH_DIR PHOTO [--crop X0 Y0 X1 Y1] [--mirror]
        finds the photo's edges in two passes, a plain one and a low-contrast one for soft edges (a fairing,
        a dome's rim), joins them into chains numbered from left to right and writes trace/edges_<photo>.json,
        trace/edges_<photo>.png (the whole crop, its close-ups outlined) and the numbered close-ups
        trace/edges_<photo>_1.png, _2.png ..., the photo's own pixels marked every 50. --mirror, for a photo
        square-on to the object's mirror plane (from above, below, the front or the back), finds the mirror
        axis and gives each chain its twin share: how much of it has an edge at its mirror place. A chain
        with none is drawn faint, its number in brackets.
  fit RESEARCH_DIR PHOTO
        reads research/lines/<photo>.svg (below), fits each line, writes its path and its evidence back into
        the file and draws trace/lines_<photo>.png, the lines over the photo with their ids and confidence, and
        research/renders/lines/<photo>.png, the lines alone the photo's size, which the research page lays over
        the photo beside its match.
  mark RESEARCH_DIR PHOTO LINE (--held PHOTO2 | --false WHY | --confidence N WHY)
        records what a later check found: the line held when the model was matched to another photo, it was
        a false line (it stays in the file, drawn grey), or the line's confidence changed and why; the
        page's picture of the lines is drawn again.

research/lines/<photo>.svg is the record. Each line is a <path> you write with:
  id                 L01, L02 ...
  data-part          the spec's part id (P04); a line with no part needs data-why
  data-name          what it is on that part: "intake duct top edge"
  data-kind          outline, crease, blend, inflection, panel, paint, highlight or shadow; a "?" after it
                     when unsure ("crease?")
  data-side          left, right, centre or one (a part that has no twin)
  data-twin          the id of the same edge on the other side, when it has one
  data-confidence    0 to 1, how sure you are the line is real shape where it is drawn, and data-why
  and where it comes from, one of:
  data-chains        the chain numbers from edges, "12 14 20"; "20@860,100,1000,118" takes only the chain's
                     points inside that box (photo pixels). With data-along (x or y: the line is fitted as a
                     function of it; by default the longer way), data-smooth (default 1: higher is smoother)
                     and data-gap (photo pixels bridged between pieces, default 15)
  data-round         "cx,cy" for a part made round (a hole, a dome): the rim found along rays from that centre
                     between data-radius "r0,r1" (photo pixels), fitted as a round part seen at an angle
  data-mirror-of     another line's id: this one is its mirror image across the axis, for a side the photo
                     hides (needs edges --mirror). Its confidence is a guess's
fit writes d, data-support (the share of the line with an edge of the photo under it), data-miss (the fit's
largest miss from its points, photo pixels) and, after --mirror, data-mirror (the share whose mirror place
has an edge). mark writes data-status (open, held or false) and data-held (the photos it held in).
Exit 0 done, 2 a Python library is missing, a file is wrong, or a line has no confidence.
"""
import argparse, colorsys, json, os, re, sys
import xml.etree.ElementTree as ET

sys.dont_write_bytecode = True
LIBS = 'uv run --with numpy --with pillow --with scipy python3'
try:
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    from scipy import ndimage
    from scipy.interpolate import UnivariateSpline
except ImportError as e:
    sys.exit('curves.py needs numpy, pillow and scipy (%s). Run it as:\n  %s %s ...' % (e, LIBS, sys.argv[0]))

TRACE, LINES = 'trace', 'lines'
SVG = 'http://www.w3.org/2000/svg'
ET.register_namespace('', SVG)
KINDS = ('outline', 'crease', 'blend', 'inflection', 'panel', 'paint', 'highlight', 'shadow')
COLOURS = {'outline': (0, 150, 230), 'crease': (225, 120, 0), 'blend': (185, 0, 185), 'inflection': (0, 60, 210),
           'panel': (0, 135, 0), 'paint': (0, 135, 0), 'highlight': (110, 110, 110), 'shadow': (110, 110, 110)}
WORK = 1400            # the long side of the crop, in work pixels, the edges are found at
MIN_CHAIN = 30         # work pixels: a shorter edge is a speck


class Problem(Exception):
    pass


def out_path(research, name):
    folder = os.path.join(research, TRACE)
    os.makedirs(folder, exist_ok=True)
    ignore = os.path.join(folder, '.gitignore')
    if not os.path.exists(ignore):    # the pictures hold the photos (other people's work)
        with open(ignore, 'w') as f:
            f.write('*.png\n')
    return os.path.join(folder, name)


def stem(photo):
    return os.path.splitext(os.path.basename(photo))[0]


def font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:    # Pillow before 10.1
        return ImageFont.load_default()


# ---- the work picture -------------------------------------------------------------------------------------

def work_picture(research, photo, crop):
    path = os.path.join(research, 'references', photo)
    try:
        im = Image.open(path).convert('RGB')
    except OSError as e:
        raise Problem('%s: %s' % (path, e))
    w, h = im.size
    x0, y0, x1, y1 = crop or (0, 0, w, h)
    if not (0 <= x0 < x1 <= w and 0 <= y0 < y1 <= h):
        raise Problem('--crop %s is not inside the photo (%d x %d)' % (crop, w, h))
    s = max(1.0, min(4.0, WORK / max(x1 - x0, y1 - y0)))
    big = im.crop((x0, y0, x1, y1)).resize((round((x1 - x0) * s), round((y1 - y0) * s)), Image.LANCZOS)
    return im, big, [x0, y0, x1, y1], s


def luminance(big):
    return np.asarray(big).astype(float) @ [0.299, 0.587, 0.114]


def canny(img, sigma, hi_p, lo_p, min_size):
    """Thin edges: the strongest pixel across each edge, kept where it joins a strong one."""
    g = ndimage.gaussian_filter(img, sigma)
    gx, gy = ndimage.sobel(g, 1), ndimage.sobel(g, 0)
    m = np.hypot(gx, gy)
    ang = (np.round(np.arctan2(gy, gx) / (np.pi / 4)) % 4).astype(int)
    keep = np.zeros_like(m, bool)
    for k, ((a1, b1), (a2, b2)) in {0: ((0, 1), (0, -1)), 1: ((1, 1), (-1, -1)),
                                    2: ((1, 0), (-1, 0)), 3: ((1, -1), (-1, 1))}.items():
        keep |= (ang == k) & (m >= np.roll(np.roll(m, a1, 0), b1, 1)) & (m >= np.roll(np.roll(m, a2, 0), b2, 1))
    keep[:2], keep[-2:], keep[:, :2], keep[:, -2:] = False, False, False, False
    hi, lo = np.percentile(m, hi_p), np.percentile(m, lo_p)
    lab, _ = ndimage.label(keep & (m > lo), np.ones((3, 3)))
    good = np.unique(lab[keep & (m > hi)])
    out = np.isin(lab, good[good > 0])
    lab, _ = ndimage.label(out, np.ones((3, 3)))
    return out & (np.bincount(lab.ravel())[lab] >= min_size)


def find_edges(big, s):
    """-> (plain, soft) edge maps: the plain pass, and a low-contrast pass with the slow shading taken out
    and each place's contrast scaled to its own spread, for the soft edges a plain pass misses."""
    lum = luminance(big)
    plain = canny(lum, 2.0 * s / 3, 93, 85, 10)
    wide = 25 * s / 3
    loc = lum - ndimage.gaussian_filter(lum, wide)
    loc /= np.sqrt(ndimage.gaussian_filter(loc ** 2, wide)) + 3
    soft = canny(loc, 3.0 * s / 3, 85, 70, 40)
    return plain, soft


def mirror_axis(edges):
    """The object's mirror axis in work pixels: ('h', k, b) for y = k x + b or ('v', k, b) for x = k y + b,
    and the share of edge pixels with a twin across it."""
    best = None
    near = ndimage.binary_dilation(edges, iterations=2)
    for way in ('h', 'v'):
        e, n = (edges, near) if way == 'h' else (edges.T, near.T)
        H, W = e.shape
        ys, xs = np.nonzero(e)
        if len(xs) < 50:
            continue
        pick = np.random.default_rng(0).choice(len(xs), min(4000, len(xs)), replace=False)
        ys, xs = ys[pick], xs[pick]

        def score(k, b):
            my = np.round(2 * (k * xs + b) - ys).astype(int)
            ok = (my >= 0) & (my < H)
            return n[my[ok], xs[ok]].sum() / len(xs)
        ks = np.arange(-0.06, 0.0601, 0.004)
        bs = np.arange(H * 0.2, H * 0.8, 2.0)
        sc, k, b = max((score(k, b), k, b) for k in ks for b in bs)
        for _ in range(2):    # refine
            sc, k, b = max((score(kk, bb), kk, bb) for kk in np.linspace(k - 0.004, k + 0.004, 9)
                           for bb in np.arange(b - 2, b + 2.01, 0.5))
        if best is None or sc > best[3]:
            best = (way, float(k), float(b), float(sc))
    return best


def mirror_work(axis, x, y):
    way, k, b = axis[:3]
    if way == 'h':
        return x, 2 * (k * x + b) - y
    return 2 * (k * y + b) - x, y


def command_edges(research, photo, crop, mirror):
    im, big, crop, s = work_picture(research, photo, crop)
    plain, soft = find_edges(big, s)
    edges = plain | soft
    lab, n = ndimage.label(edges, np.ones((3, 3)))
    size = np.bincount(lab.ravel())
    ids = [i for i in range(1, n + 1) if size[i] >= MIN_CHAIN]
    where = ndimage.find_objects(lab)
    pts = {}
    for i in ids:
        sl = where[i - 1]
        yy, xx = np.nonzero(lab[sl] == i)
        pts[i] = (xx + sl[1].start, yy + sl[0].start)
    order = sorted(ids, key=lambda i: (pts[i][0].min(), pts[i][1].min()))
    axis = mirror_axis(edges) if mirror else None
    dist = ndimage.distance_transform_edt(~edges) if axis else None
    x0, y0 = crop[:2]
    chains = {}
    for num, i in enumerate(order, 1):
        xx, yy = pts[i]
        c = {'pts': [[round(x0 + a / s, 1), round(y0 + b / s, 1)] for a, b in zip(xx.tolist(), yy.tolist())],
             'soft': bool(soft[yy, xx].mean() > 0.5 and plain[yy, xx].mean() < 0.5)}
        if axis:
            c['twin'] = round(twin_share(axis, dist, xx.astype(float), yy.astype(float), 3), 2)
        chains[str(num)] = c
    rec = {'photo': photo, 'crop': crop, 'scale': s, 'chains': chains}
    if axis:
        way, k, b, sc = axis
        # in photo pixels: y = k x + B (h) or x = k y + B (v)
        B = (y0 - k * x0 + b / s) if way == 'h' else (x0 - k * y0 + b / s)
        rec['axis'] = {'way': way, 'k': round(k, 5), 'b': round(B, 2), 'work_b': b, 'twins': round(sc, 3)}
    st = stem(photo)
    with open(out_path(research, 'edges_%s.json' % st), 'w') as f:
        json.dump(rec, f)
    np.savez_compressed(out_path(research, 'edges_%s.npz' % st), edges=np.packbits(edges), shape=edges.shape)
    tiles = draw_chains(research, st, big, chains, crop, s, rec.get('axis'))
    print('%d chains (%d from the low-contrast pass) in %s, crop %s at %.2fx; close-ups: %s'
          % (len(chains), sum(c['soft'] for c in chains.values()), photo, crop, s, ', '.join(tiles)))
    if axis:
        a = rec['axis']
        print('mirror axis: %s = %.5f %s + %.2f (photo pixels); %.0f%% of the edges have a twin'
              % ('y' if a['way'] == 'h' else 'x', a['k'], 'x' if a['way'] == 'h' else 'y', a['b'], 100 * a['twins']))


def twin_share(axis, dist, xx, yy, tol):
    mx, my = mirror_work(axis, xx, yy)
    mx, my = np.round(mx).astype(int), np.round(my).astype(int)
    H, W = dist.shape
    ok = (mx >= 0) & (mx < W) & (my >= 0) & (my < H)
    if not ok.any():
        return 0.0
    return float((dist[my[ok], mx[ok]] <= tol).sum() / len(xx))


def colour(n):
    return tuple(int(v * 255) for v in colorsys.hsv_to_rgb((n * 0.618) % 1, 0.95, 0.7))


def draw_chains(research, st, big, chains, crop, s, axis):
    """The numbered close-ups, 2x, ticks every 50 photo pixels, and an overview with their boxes."""
    W, H = big.size
    faded = Image.blend(big, Image.new('RGB', big.size, (255, 255, 255)), 0.55)
    tw, th = 480, 420
    boxes = []
    for ty in range(0, max(1, H - 20), th - 20):
        for tx in range(0, max(1, W - 20), tw - 20):
            boxes.append((tx, ty, min(W, tx + tw), min(H, ty + th)))
    x0, y0 = crop[:2]
    work = {n: (np.array(c['pts']) - [x0, y0]) * s for n, c in chains.items()}
    names, f = [], font(12)
    for t, (bx0, by0, bx1, by1) in enumerate(boxes, 1):
        z = 2
        im = faded.crop((bx0, by0, bx1, by1)).resize(((bx1 - bx0) * z, (by1 - by0) * z))
        g = ImageDraw.Draw(im)
        for n, p in work.items():
            m = (p[:, 0] >= bx0) & (p[:, 0] < bx1) & (p[:, 1] >= by0) & (p[:, 1] < by1)
            if m.sum() < 8:
                continue
            col = colour(int(n))
            lone = axis and chains[n].get('twin', 1) < 0.3
            if lone:
                col = tuple(int(v + (255 - v) * 0.55) for v in col)
            q = (p[m] - [bx0, by0]) * z
            for a, b in q:
                g.rectangle([a, b, a + 1, b + 1], fill=col)
            a, b = q[np.argsort(q[:, 0])[len(q) // 2]]
            g.text((a + 3, b - 14), '(%s)' % n if lone else n, fill=col, font=f, stroke_width=2,
                   stroke_fill=(255, 255, 255))
        for X in range(int((x0 + bx0 / s) // 50 + 1) * 50, int(x0 + bx1 / s) + 1, 50):
            g.text(((X - x0) * s * z - bx0 * z, im.size[1] - 14), str(X), fill=(0, 0, 0), font=f)
        for Y in range(int((y0 + by0 / s) // 50 + 1) * 50, int(y0 + by1 / s) + 1, 50):
            g.text((2, (Y - y0) * s * z - by0 * z), str(Y), fill=(0, 0, 0), font=f)
        name = 'edges_%s_%d.png' % (st, t)
        im.save(out_path(research, name))
        names.append(name)
    ov = faded.copy()
    g = ImageDraw.Draw(ov)
    for n, p in work.items():
        g.point([tuple(v) for v in p.tolist()], fill=colour(int(n)))
    for t, b in enumerate(boxes, 1):
        g.rectangle(b, outline=(0, 0, 0))
        g.text((b[0] + 4, b[1] + 2), str(t), fill=(0, 0, 0), font=font(16))
    if axis:
        a = axis
        if a['way'] == 'h':
            g.line([(0, a['work_b']), (W, a['k'] * W + a['work_b'])], fill=(0, 120, 255))
        else:
            g.line([(a['work_b'], 0), (a['k'] * H + a['work_b'], H)], fill=(0, 120, 255))
    ov.save(out_path(research, 'edges_%s.png' % st))
    return names


# ---- the lines --------------------------------------------------------------------------------------------

def load_edges(research, photo):
    st = stem(photo)
    path = os.path.join(research, TRACE, 'edges_%s.json' % st)
    try:
        with open(path, encoding='utf-8') as f:
            rec = json.load(f)
        z = np.load(os.path.join(research, TRACE, 'edges_%s.npz' % st))
    except (OSError, ValueError) as e:
        raise Problem('%s: %s. Run curves.py edges first.' % (path, e))
    shape = tuple(z['shape'])
    rec['map'] = np.unpackbits(z['edges'])[:shape[0] * shape[1]].reshape(shape).astype(bool)
    return rec


def lines_path(research, photo):
    return os.path.join(research, LINES, stem(photo) + '.svg')


def load_svg(research, photo):
    path = lines_path(research, photo)
    try:
        tree = ET.parse(path)
    except (OSError, ET.ParseError) as e:
        raise Problem('%s: %s' % (path, e))
    return path, tree


def paths_of(root):
    return [p for p in root.iter('{%s}path' % SVG)]


def numbers(text, n, what):
    try:
        v = [float(t) for t in text.replace(',', ' ').split()]
    except ValueError:
        v = []
    if len(v) != n:
        raise Problem('%s needs %d numbers, not "%s"' % (what, n, text))
    return v


def chain_points(rec, spec, lid):
    out = []
    for item in spec.split():
        m = re.fullmatch(r'(\d+)(?:@([\d.,\s-]+))?', item)
        if not m or m.group(1) not in rec['chains']:
            raise Problem('%s: data-chains has "%s", no chain of the edges run' % (lid, item))
        p = np.array(rec['chains'][m.group(1)]['pts'], float)
        if m.group(2):
            bx0, by0, bx1, by1 = numbers(m.group(2), 4, '%s: the box after %s@' % (lid, m.group(1)))
            p = p[(p[:, 0] >= bx0) & (p[:, 0] <= bx1) & (p[:, 1] >= by0) & (p[:, 1] <= by1)]
        out.append(p)
    p = np.concatenate(out) if out else np.zeros((0, 2))
    if len(p) < 6:
        raise Problem('%s: its chains give %d points, too few to fit' % (lid, len(p)))
    return p


def fit_chains(p, along, smooth, gap, fold_at=6.0, step=2.0, origin=0.0, scale=1.0):
    """A smoothing spline through the points as a function of x (or y), drawn only where they are, gaps up
    to gap bridged. -> (runs of [x, y] samples, the largest miss)."""
    i, j = (0, 1) if along == 'x' else (1, 0)
    u, v = p[:, i], p[:, j]
    uu, inv = np.unique(np.round(u, 0), return_inverse=True)
    vv = np.bincount(inv, v) / np.bincount(inv)
    lo, hi = np.full(len(uu), np.inf), np.full(len(uu), -np.inf)
    np.minimum.at(lo, inv, v), np.maximum.at(hi, inv, v)
    fold = hi - lo > fold_at
    if fold.mean() > 0.08:    # the points turn back on themselves: two edges, or one that isn't a function of u
        at = uu[fold] / scale + origin
        raise Problem('its points fold back along %s over %d%% of it (between %s %.0f and %.0f, photo pixels): '
                      'it holds more than one edge there. Take only this edge\'s part with a box '
                      '(data-chains "16@X0,Y0,X1,Y1"), split it into lines, or fit it along the other way'
                      % (along, 100 * fold.mean(), along, at.min(), at.max()))
    if len(uu) < 5:
        raise Problem('too short along %s: fit it along the other way (data-along)' % along)
    rough = UnivariateSpline(uu, vv, k=3, s=len(uu) * 4)
    r = np.abs(rough(uu) - vv)
    keep = r < max(1.0, 3 * np.median(r))
    f = UnivariateSpline(uu[keep], vv[keep], k=3, s=keep.sum() * 0.15 * smooth)
    miss = float(np.abs(f(uu[keep]) - vv[keep]).max())
    runs = []
    cut = np.nonzero(np.diff(uu[keep]) > gap)[0]
    for seg in np.split(uu[keep], cut + 1):
        if len(seg) < 2:
            continue
        U = np.linspace(seg[0], seg[-1], max(2, int((seg[-1] - seg[0]) / step) + 1))
        V = f(U)
        runs.append(np.c_[U, V] if along == 'x' else np.c_[V, U])
    return runs, miss


def fit_round(rec, lid, centre, radius):
    """A part made round, seen at an angle: its rim found along rays from the centre, fitted with an
    offset ellipse (two harmonics of the radius round the centre). -> (closed run, largest miss, share seen)."""
    x0, y0 = rec['crop'][:2]
    s = rec['scale']
    lum = rec['lum']
    cx, cy = (centre[0] - x0) * s, (centre[1] - y0) * s
    R = np.arange(radius[0] * s, radius[1] * s, 0.5)
    th = np.linspace(0, 2 * np.pi, 180, endpoint=False)
    X, Y = cx + np.cos(th)[:, None] * R, cy + np.sin(th)[:, None] * R
    v = ndimage.map_coordinates(lum, [Y, X], order=1)
    d = np.abs(np.gradient(v, axis=1))
    rb, strength = R[d.argmax(1)], d.max(1)
    ok = strength > np.percentile(strength, 40)
    A = np.c_[[np.ones_like(th)] + [f(k * th) for k in (1, 2) for f in (np.cos, np.sin)]].T
    for _ in range(3):
        c, *_ = np.linalg.lstsq(A[ok], rb[ok], rcond=None)
        r = A @ c
        res = np.abs(r - rb)
        ok &= res < max(2.5, 2.5 * np.median(res[ok]))
        if ok.sum() < 12:
            raise Problem('%s: too little rim between data-radius %s' % (lid, radius))
    run = np.c_[x0 + (cx + np.cos(th) * r) / s, y0 + (cy + np.sin(th) * r) / s]
    return np.r_[run, run[:1]], float(res[ok].max() / s), float(ok.mean())


def evidence(rec, runs, mirror):
    """The share of the line with an edge under it, and of its mirror image, in work pixels."""
    x0, y0 = rec['crop'][:2]
    s = rec['scale']
    if 'dist' not in rec:
        rec['dist'] = ndimage.distance_transform_edt(~rec['map'])
    dist = rec['dist']
    H, W = dist.shape
    pts = np.concatenate(runs)
    xx, yy = (pts[:, 0] - x0) * s, (pts[:, 1] - y0) * s
    xi, yi = np.round(xx).astype(int), np.round(yy).astype(int)
    inside = (xi >= 0) & (xi < W) & (yi >= 0) & (yi < H)
    support = float((dist[yi[inside], xi[inside]] <= 2).sum() / len(xx))
    out = {'data-support': '%.2f' % support}
    if mirror and rec.get('axis'):
        a = rec['axis']
        out['data-mirror'] = '%.2f' % twin_share((a['way'], a['k'], a['work_b']), dist, xx, yy, 6)
    return out


def mirror_run(rec, run):
    a = rec['axis']
    x, y = run[:, 0], run[:, 1]
    if a['way'] == 'h':
        return np.c_[x, 2 * (a['k'] * x + a['b']) - y]
    return np.c_[2 * (a['k'] * y + a['b']) - x, y]


def path_d(runs):
    out = []
    for run in runs:
        out.append('M ' + ' L '.join('%.1f %.1f' % (a, b) for a, b in run.tolist()))
    return ' '.join(out)


def runs_of(d):
    runs = []
    for part in d.split('M')[1:]:
        v = [float(t) for t in part.replace('L', ' ').split()]
        runs.append(np.array(v).reshape(-1, 2))
    return runs


def style(p):
    kind = p.get('data-kind', '').rstrip('?')
    conf = p.get('data-confidence')
    false = p.get('data-status') == 'false'
    col = (150, 150, 150) if false else COLOURS.get(kind, (0, 0, 0))
    p.set('fill', 'none')
    p.set('stroke', '#%02x%02x%02x' % col)
    p.set('stroke-width', '2')
    p.set('vector-effect', 'non-scaling-stroke')
    dashed = false or kind in ('highlight', 'shadow') or (conf is not None and float(conf) < 0.5)
    if dashed:
        p.set('stroke-dasharray', '6 5')
    elif 'stroke-dasharray' in p.attrib:
        del p.attrib['stroke-dasharray']
    return col, dashed


def command_fit(research, photo):
    rec = load_edges(research, photo)
    path, tree = load_svg(research, photo)
    root = tree.getroot()
    im, big, crop, s = work_picture(research, photo, rec['crop'])
    rec['lum'] = ndimage.gaussian_filter(luminance(big), 1.5)
    sig = 'crop %s scale %.4f' % (' '.join(str(v) for v in rec['crop']), rec['scale'])
    if root.get('data-edges') and root.get('data-edges') != sig:
        raise Problem('%s: its chain numbers come from another edges run (%s, now %s). Run edges with that crop again, '
                      'or renumber the lines from the new close-ups.' % (path, root.get('data-edges'), sig))
    root.set('data-edges', sig)
    w, h = im.size
    root.set('width', str(w)), root.set('height', str(h)), root.set('viewBox', '0 0 %d %d' % (w, h))
    root.set('data-photo', photo)
    if root.find('{%s}image' % SVG) is None:    # the photo under the lines when the file is opened on its own
        img = ET.Element('{%s}image' % SVG, {'href': '../references/' + photo, 'width': str(w), 'height': str(h)})
        root.insert(0, img)
    paths = paths_of(root)
    by_id = {p.get('id'): p for p in paths}
    errors, done = [], {}
    order = sorted(paths, key=lambda p: p.get('data-mirror-of') is not None)    # a mirror after its line
    for p in order:
        lid = p.get('id') or '?'
        try:
            if not re.fullmatch(r'L\d+', lid):
                raise Problem('a line needs an id L01, L02 ..., not "%s"' % lid)
            kind = p.get('data-kind', '')
            if kind.rstrip('?') not in KINDS:
                raise Problem('%s: data-kind "%s" is none of %s' % (lid, kind, ', '.join(KINDS)))
            if not p.get('data-part') and not p.get('data-why'):
                raise Problem('%s: no data-part; a line that belongs to no part needs data-why' % lid)
            if p.get('data-status') == 'false':
                runs = runs_of(p.get('d', '')) if p.get('d') else []
            elif p.get('data-round'):
                run, miss, seen = fit_round(rec, lid, numbers(p.get('data-round'), 2, lid + ': data-round'),
                                            numbers(p.get('data-radius', ''), 2, lid + ': data-radius'))
                runs = [run]
                p.set('data-miss', '%.1f' % miss)
            elif p.get('data-chains'):
                pts = chain_points(rec, p.get('data-chains'), lid)
                along = p.get('data-along') or ('x' if np.ptp(pts[:, 0]) >= np.ptp(pts[:, 1]) else 'y')
                if along not in ('x', 'y'):
                    raise Problem('%s: data-along is x or y' % lid)
                gap = float(p.get('data-gap', 15)) * rec['scale']
                work = (pts - rec['crop'][:2]) * rec['scale']
                try:
                    wr, miss = fit_chains(work, along, float(p.get('data-smooth', 1)), gap,
                                          fold_at=3 * rec['scale'], step=rec['scale'],
                                          origin=rec['crop'][0 if along == 'x' else 1], scale=rec['scale'])
                except Problem as e:
                    raise Problem('%s: %s' % (lid, e))
                runs = [r / rec['scale'] + rec['crop'][:2] for r in wr]
                p.set('data-miss', '%.1f' % (miss / rec['scale']))
            elif p.get('data-mirror-of'):
                src = p.get('data-mirror-of')
                if not rec.get('axis'):
                    raise Problem('%s: data-mirror-of needs the mirror axis: run edges with --mirror' % lid)
                if src not in done:
                    raise Problem('%s: data-mirror-of names %s, no fitted line' % (lid, src))
                runs = [mirror_run(rec, r) for r in done[src]]
            else:
                raise Problem('%s: say where it comes from: data-chains, data-round or data-mirror-of' % lid)
            if runs:
                p.set('d', path_d(runs))
                for k, v in evidence(rec, runs, p.get('data-chains') or p.get('data-round')).items():
                    p.set(k, v)
            done[lid] = runs
            conf = p.get('data-confidence')
            if conf is None:
                raise Problem('%s: no data-confidence (0 to 1) with data-why: how sure you are it is real shape' % lid)
            if not 0 <= float(conf) <= 1:
                raise Problem('%s: data-confidence is 0 to 1' % lid)
            if float(conf) >= 0.7 and float(p.get('data-support', 1)) < 0.5 and not p.get('data-why'):
                raise Problem('%s: confidence %s but the photo shows an edge under only %s of it: say why in data-why, '
                              'or lower it' % (lid, conf, p.get('data-support')))
            style(p)
        except (Problem, ValueError) as e:
            errors.append(str(e))
    ET.indent(tree) if hasattr(ET, 'indent') else None
    tree.write(path, encoding='unicode', xml_declaration=False)
    picture = draw_lines(research, photo, im, rec, paths, done)
    overlay(research, photo, root)
    print('%d lines fitted into %s; the picture: %s' % (len(done), path, picture))
    for p in paths:
        if p.get('id') in done:
            print('  %s %-40s %-11s conf %-4s support %-4s miss %-4s%s%s' % (
                p.get('id'), (p.get('data-name') or '')[:40], p.get('data-kind'), p.get('data-confidence', '-'),
                p.get('data-support', '-'), p.get('data-miss', '-'),
                ' mirror %s' % p.get('data-mirror') if p.get('data-mirror') else '',
                ' [%s]' % p.get('data-status') if p.get('data-status', 'open') != 'open' else ''))
    if errors:
        raise Problem('\n'.join(errors))


def draw_lines(research, photo, im, rec, paths, done):
    x0, y0, x1, y1 = rec['crop']
    z = max(1.0, min(3.0, 2000 / max(x1 - x0, y1 - y0)))
    pic = im.crop((x0, y0, x1, y1)).resize((round((x1 - x0) * z), round((y1 - y0) * z)), Image.LANCZOS)
    pic = Image.blend(pic, Image.new('RGB', pic.size, (255, 255, 255)), 0.45)
    g = ImageDraw.Draw(pic)
    f = font(max(12, pic.size[1] // 45))
    for p in paths:
        runs = done.get(p.get('id'))
        if not runs:
            continue
        col, dashed = style(p)
        for run in runs:
            q = [((a - x0) * z, (b - y0) * z) for a, b in run]
            if dashed:
                for k in range(0, len(q) - 1, 16):
                    g.line(q[k:k + 9], fill=col, width=3)
            else:
                g.line(q, fill=col, width=3)
        run = max(runs, key=len)
        a, b = run[len(run) // 2]
        g.text(((a - x0) * z + 4, (b - y0) * z - f.size - 2 if hasattr(f, 'size') else (b - y0) * z - 14),
               '%s %s' % (p.get('id'), p.get('data-confidence', '')), fill=col, font=f, stroke_width=3,
               stroke_fill=(255, 255, 255))
    name = 'lines_%s.png' % stem(photo)
    pic.save(out_path(research, name))
    return name


def overlay(research, photo, root):
    """renders/lines/<photo>.png: the lines alone on a clear picture the photo's size, for the research page to
    lay over the photo (rule DESIGN-40). It holds none of the photo, so it can be kept with the research; the
    page can't show the .svg itself (the viewer sends no SVG, which could carry a script)."""
    try:
        w, h = int(float(root.get('width'))), int(float(root.get('height')))
    except (TypeError, ValueError):
        return None
    pic = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    g = ImageDraw.Draw(pic)
    width = max(2, round(max(w, h) / 450))
    f = font(max(12, max(w, h) // 70))
    for p in paths_of(root):
        if not p.get('d'):
            continue
        col, dashed = style(p)
        runs = [r for r in runs_of(p.get('d')) if len(r) > 1]
        if not runs:
            continue
        for run in runs:
            q = [tuple(v) for v in run.tolist()]
            if dashed:
                step = max(1, round(6 * width / 2))
                for k in range(0, len(q) - 1, 2 * step):
                    g.line(q[k:k + step + 1], fill=col + (255,), width=width)
            else:
                g.line(q, fill=col + (255,), width=width)
        run = max(runs, key=len)
        a, b = run[len(run) // 2]
        g.text((a + 4, b - getattr(f, 'size', 11) - 4), '%s %s' % (p.get('id'), p.get('data-confidence', '')),
               fill=col + (255,), font=f, stroke_width=3, stroke_fill=(255, 255, 255, 255))
    folder = os.path.join(research, 'renders', LINES)
    os.makedirs(folder, exist_ok=True)
    name = os.path.join(folder, stem(photo) + '.png')
    pic.save(name)
    return name


def command_mark(research, photo, line, held, false, confidence):
    path, tree = load_svg(research, photo)
    p = next((q for q in paths_of(tree.getroot()) if q.get('id') == line), None)
    if p is None:
        raise Problem('%s has no line %s' % (path, line))
    if held:
        have = (p.get('data-held') or '').split()
        p.set('data-held', ' '.join(have + [held] if held not in have else have))
        if p.get('data-status') != 'false':
            p.set('data-status', 'held')
    if false:
        p.set('data-status', 'false')
        p.set('data-confidence', '0')
        p.set('data-why', 'false: %s' % false)
    if confidence:
        n, why = confidence
        if not 0 <= float(n) <= 1:
            raise Problem('--confidence is 0 to 1')
        p.set('data-confidence', '%g' % float(n))
        p.set('data-why', why)
    style(p)
    tree.write(path, encoding='unicode', xml_declaration=False)
    overlay(research, photo, tree.getroot())
    print('%s %s: status %s, confidence %s%s' % (photo, line, p.get('data-status', 'open'), p.get('data-confidence'),
                                                ', held in ' + p.get('data-held') if p.get('data-held') else ''))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('command', choices=('edges', 'fit', 'mark'))
    ap.add_argument('research')
    ap.add_argument('photo')
    ap.add_argument('line', nargs='?')
    ap.add_argument('--crop', nargs=4, type=int)
    ap.add_argument('--mirror', action='store_true')
    ap.add_argument('--held')
    ap.add_argument('--false')
    ap.add_argument('--confidence', nargs=2)
    a = ap.parse_args()
    try:
        if a.command == 'edges':
            command_edges(a.research, a.photo, a.crop, a.mirror)
        elif a.command == 'fit':
            command_fit(a.research, a.photo)
        else:
            if not a.line or not (a.held or a.false or a.confidence):
                raise Problem('mark needs a line id and --held PHOTO, --false WHY or --confidence N WHY')
            command_mark(a.research, a.photo, a.line, a.held, a.false, a.confidence)
    except Problem as e:
        print(e, file=sys.stderr)
        sys.exit(2)


if __name__ == '__main__':
    main()
