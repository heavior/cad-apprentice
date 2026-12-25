"""Reads a curved surface off a photo as lines: the edges the photo really has, joined into the parts they
belong to, each fitted with a smooth spline and saved with how sure it is (rule DESIGN-33). For the research
skill's "Read the surface".

  uv run --no-project --with numpy --with pillow --with scipy python3 <kit>/tools/curves.py COMMAND RESEARCH_DIR PHOTO [...]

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
        research/renders/lines/<photo>.png, the lines alone the photo's size and each named, which the research
        page lays over the photo beside its match, with research/renders/lines/<photo>.json, the same lines as
        data (each one's name, colour and points), which the page's 2D viewer draws: names it can hide, a line
        that stands out under the pointer. It says which lines look like pieces of one edge: named as pieces,
        ends that meet and run on, or one line lying on another.
  join RESEARCH_DIR PHOTO LINE LINE [...] [--name NAME]
        joins lines that are pieces of one edge (an edge split where no one way along could fit it, named
        "... inner", "... piece 2") into the first of them: its data-chains become the pieces', written with
        "|" between them, its confidence the lowest of theirs, its name NAME or the name they share; the others
        go, a twin or a mirror that named one of them names the first. Only lines read off chains, on one part
        and one side, join, and only when the joined line fits; then fit runs.
  mark RESEARCH_DIR PHOTO LINE (--held PHOTO2 | --false WHY | --confidence N WHY)
        records what a later check found, one of: the line held when the model was matched to another photo,
        it was a false line (it stays in the file, drawn grey), or the line's confidence changed and why (on a
        false line this opens it again); the page's picture of the lines is drawn again.

  check RESEARCH_DIR
        every picture the research uses (its sources' files, its parts' and features' refs and close-ups), one
        line each: done, or what is left (no edges, no lines, not fitted since the file changed, or the long
        edges neither traced nor skipped, or lines that look copied off the edges, not read). Exit 1 while any
        is left: making sense of the object isn't done.

Every long edge of a photo (a chain at least 5% of the crop's diagonal) is traced, when half of it lies within
4 photo pixels of a fitted line, a false one included, or skipped: listed in a <g data-skip="12 14 20"
data-why="the hangar wall behind"/> in the lines file, with why. fit counts them and writes on the <svg>
data-long, data-traced, data-skipped and data-left (the chains neither traced nor skipped). A crop that leaves
the background out (edges --crop) leaves its edges out too.

The counts can be met by lines copied off the chains instead of read from the object, so fit and check also
ask of a picture's lines (the false ones aside) whether they were read: three or more lines on one side with
one name (a trailing "piece 2" or number aside), a fifth of the names hedging ("this or that"), or four in five
lines with one confidence. Such a picture isn't done until its lines are fixed, or the <svg> says why they
stand in data-looked="..."; the research page shows that why to the person.

PHOTO is a picture's name in research/references/ (S01-01-top.jpg, or references/S01-01-top.jpg). Its lines
and pictures are named after it without its extension, so two pictures there that have the same name but for
the extension (a.jpg and a.png, or A.jpg and a.png: the Mac's disk counts those as one name) are refused:
rename one.

research/lines/<photo>.svg is the record. Each line is a <path> you write with:
  id                 L01, L02 ..., each used once
  data-part          the spec's part id (P04); a line with no part needs data-why
  data-name          what it is on that part: "intake duct top edge". The same edge in another picture gets
                     the same part, name and side, and so the same colour: the edge seen from two angles
                     reads as one. A false line is grey
  data-kind          outline, crease, blend, inflection, panel, paint, highlight or shadow; a "?" after it
                     when unsure ("crease?")
  data-side          left, right, centre or one (a part that has no twin)
  data-twin          the id of the same edge on the other side, when it has one (not with side "one")
  data-confidence    0 to 1, how sure you are the line is real shape where it is drawn, and data-why, always
  and where it comes from, one of:
  data-chains        the chain numbers from edges, "12 14 20"; "20@860,100,1000,118" takes only the chain's
                     points inside that box (photo pixels). With data-along (x or y: the line is fitted as a
                     function of it; by default the longer way), data-smooth (default 1: higher is smoother)
                     and data-gap (photo pixels bridged between pieces, default 15). An edge that turns back
                     on itself, which no one way along can fit, is still one line: its pieces go in one
                     data-chains with "|" between them, "12@0,0,400,300 | 12@400,0,900,300 | 14", data-along
                     one way for all or one for each ("x | y | x"); each piece is fitted on its own and fit
                     joins them end to end where they meet (within data-gap)
  data-round         "cx,cy" for a part made round (a hole, a dome): the rim found along rays from that centre
                     between data-radius "r0,r1" (photo pixels), fitted as a round part seen at an angle
  data-mirror-of     another line's id: this one is its mirror image across the axis, for a side the photo
                     hides (needs edges --mirror). Its confidence is a guess's
fit writes d, data-support (the share of the line with an edge of the photo under it), data-miss (the fit's
largest miss from its points, photo pixels) and, after --mirror, data-mirror (the share whose mirror place
has an edge). A line fit refuses loses them and is left out of the pictures; a false line keeps its d. mark
writes data-status (open, held or false) and data-held (the photos it held in, a space between them, a space
inside a name written %20).
Exit 0 done, 1 check found a picture not traced yet, 2 a Python library is missing, a file is wrong, or a line
is wrong.
"""
import argparse, colorsys, hashlib, json, math, os, re, sys
import xml.etree.ElementTree as ET
from urllib.parse import quote, unquote

sys.dont_write_bytecode = True
LIBS = 'uv run --no-project --with numpy --with pillow --with scipy python3'
try:
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    from scipy import ndimage
    from scipy.interpolate import UnivariateSpline
except ImportError as e:
    print('curves.py needs numpy, pillow and scipy (%s). Run it as:\n  %s %s ...' % (e, LIBS, sys.argv[0]),
          file=sys.stderr)
    sys.exit(2)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import photo_match as pm, research_page as rp    # the standard library only, at import

TRACE, LINES = 'trace', 'lines'
SVG = 'http://www.w3.org/2000/svg'
ET.register_namespace('', SVG)
SIDES = ('left', 'right', 'centre', 'one')
PICTURES = ('.png', '.jpg', '.jpeg', '.webp', '.gif')
FIT_KEYS = ('d', 'data-support', 'data-miss', 'data-mirror')    # what fit writes on a line
BIG = 1e6              # photo pixels: no line's point is this far out
KINDS = ('outline', 'crease', 'blend', 'inflection', 'panel', 'paint', 'highlight', 'shadow')
WORK = 1400            # the long side of the crop, in work pixels, the edges are found at
MIN_CHAIN = 30         # work pixels: a shorter edge is a speck
LONG = 0.05            # a chain this long (its extent, a share of the crop's diagonal) is traced or skipped
NEAR = 4               # photo pixels: a chain point this near a line is on it; a chain half on lines is traced


class Problem(Exception):
    pass


def out_path(research, name):
    """research/trace/<name>, with the .gitignore that keeps its pictures (they hold the photos) out of git;
    refused when trace/ links out of the research folder."""
    try:
        return pm.trace_path(research, name)
    except pm.MatchError as e:
        raise Problem(str(e))


def folder_in(research, *names):
    """research/<names...>, made when missing; refused when a folder on the way is a link or leads out of the
    research folder, so nothing is written anywhere else."""
    top, p = os.path.realpath(research), research
    for n in names:
        p = os.path.join(p, n)
        if os.path.islink(p) or (os.path.exists(p) and not os.path.realpath(p).startswith(top + os.sep)):
            raise Problem('%s links out of the research folder, so nothing is written there'
                          % os.path.relpath(p, research))
    os.makedirs(p, exist_ok=True)
    return p


def save(path, write):
    """write(a temporary file beside path), then renamed over path: nothing half-written stays, and a link
    left at path is replaced, not followed."""
    pm.write_atomic(path, write)


def write_bytes(path, data):
    with open(path, 'wb') as f:
        f.write(data)


def save_svg(research, path, tree):
    folder_in(research, LINES)
    save(path, lambda t: tree.write(t, encoding='utf-8', xml_declaration=False))


def stem(photo):
    return os.path.splitext(os.path.basename(photo))[0]


def stem_key(name):
    """A picture's name without its extension, compared as the Mac's disk compares names (case, and accents
    written two ways, count as the same), as photo_match.py compares them."""
    import unicodedata
    return unicodedata.normalize('NFC', stem(name)).casefold()


def photo_name(research, photo, what='PHOTO', clash=True):
    """PHOTO as the name of a picture in references/: "a.jpg" or "references/a.jpg" -> "a.jpg". Refused when
    it names another folder, or when another picture in references/ has the same name but for the extension,
    since the lines and pictures made from it are named that way."""
    name = photo[len('references/'):] if photo.replace(os.sep, '/').startswith('references/') else photo
    if not name or name in ('.', '..') or os.path.basename(name) != name or '/' in name:
        raise Problem('%s "%s": name a picture in references/, such as S01-01-top.jpg' % (what, photo))
    refs = os.path.join(research, 'references')
    if not os.path.isfile(os.path.join(refs, name)):
        raise Problem('%s "%s": no such picture in references/' % (what, photo))
    same = []
    for top, dirs, files in os.walk(refs) if clash else ():
        dirs.sort()
        for f in sorted(files):
            rel = os.path.relpath(os.path.join(top, f), refs).replace(os.sep, '/')
            if rel != name and stem_key(f) == stem_key(name) and f.lower().endswith(PICTURES):
                same.append('references/' + rel)
    if same:
        raise Problem('references/%s and %s have the same name but for the extension, so their lines would be the '
                      'same files: rename one of the photos' % (name, ', '.join(same)))
    return name


def photo_size(research, photo):
    """The photo's width and height as it is shown, turned by its EXIF orientation."""
    path = os.path.join(research, 'references', photo)
    try:
        with Image.open(path) as im:
            w, h = im.size
            turned = im.getexif().get(0x0112) in (5, 6, 7, 8)
    except (OSError, ValueError, Image.DecompressionBombError) as e:
        raise Problem('%s: %s' % (path, e))
    return (h, w) if turned else (w, h)


def font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:    # Pillow before 10.1
        return ImageFont.load_default()


# ---- the work picture -------------------------------------------------------------------------------------

def work_picture(research, photo, crop):
    path = os.path.join(research, 'references', photo)
    try:    # turned as its EXIF says, so it stands as the page shows it
        im = ImageOps.exif_transpose(Image.open(path)).convert('RGB')
    except (OSError, ValueError, Image.DecompressionBombError) as e:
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
    photo = photo_name(research, photo)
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
    def write_json(t):
        with open(t, 'w', encoding='utf-8') as f:
            json.dump(rec, f)
    save(out_path(research, 'edges_%s.json' % st), write_json)
    save(out_path(research, 'edges_%s.npz' % st),
         lambda t: np.savez_compressed(t, edges=np.packbits(edges), shape=edges.shape))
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
        save(out_path(research, name), im.save)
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
    save(out_path(research, 'edges_%s.png' % st), ov.save)
    return names


# ---- the lines --------------------------------------------------------------------------------------------

def edges_file(research, photo):
    return os.path.join(research, TRACE, 'edges_%s.json' % stem(photo))


def load_edges(research, photo):
    st = stem(photo)
    path = edges_file(research, photo)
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
    try:    # comments kept: a person's note in the file stays
        tree = ET.parse(path, ET.XMLParser(target=ET.TreeBuilder(insert_comments=True)))
    except (OSError, ET.ParseError) as e:
        raise Problem('%s: %s' % (path, e))
    return path, tree


def paths_of(root):
    return [p for p in root.iter('{%s}path' % SVG)]


def setting(p, key, default, lid):
    """A line's data-gap or data-smooth: a number above 0."""
    try:
        v = float(p.get(key, default))
    except ValueError:
        v = -1
    if not 0 < v < BIG:
        raise Problem('%s: %s is a number above 0, not "%s"' % (lid, key, p.get(key)))
    return v


def numbers(text, n, what):
    try:
        v = [float(t) for t in text.replace(',', ' ').split()]
    except ValueError:
        v = []
    if len(v) != n or not all(abs(t) < BIG for t in v):
        raise Problem('%s needs %d numbers, not "%s"' % (what, n, text))
    return v


def chain_points(rec, spec, lid):
    out = []
    for item in spec.split():
        m = re.fullmatch(r'(\d+)(?:@([\d.,\s-]+))?', item)
        if not m and re.fullmatch(r'\d+@.*', item):
            raise Problem('%s: data-chains has "%s": after @ give a box, x0,y0,x1,y1 in photo pixels' % (lid, item))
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
                      'it holds more than one edge there, or one edge that turns back on itself. Take only this '
                      'edge\'s part with a box (data-chains "16@X0,Y0,X1,Y1"), fit it along the other way, or, for '
                      'one edge that turns, keep it one line in pieces: "16@box | 16@box", each fitted on its own'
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


def fit_pieces(rec, p, lid):
    """A data-chains line's runs and its largest miss, photo pixels. Its pieces, "12 14 | 20@..." for an edge
    that turns back on itself, are each fitted on its own and joined end to end where they meet."""
    specs = [s.strip() for s in p.get('data-chains').split('|')]
    if not all(specs):
        raise Problem('%s: data-chains has an empty piece: write the chains of each piece between the "|"' % lid)
    ways = [a.strip() for a in (p.get('data-along') or '').split('|')]
    if len(ways) not in (1, len(specs)):
        raise Problem('%s: data-along gives %d ways for %d pieces: one for all of them, or one for each'
                      % (lid, len(ways), len(specs)))
    gap = setting(p, 'data-gap', 15, lid)
    smooth = setting(p, 'data-smooth', 1, lid)
    runs, miss = [], 0.0
    for i, spec in enumerate(specs):
        pts = chain_points(rec, spec, lid)
        along = ways[i if len(ways) > 1 else 0] or ('x' if np.ptp(pts[:, 0]) >= np.ptp(pts[:, 1]) else 'y')
        if along not in ('x', 'y'):
            raise Problem('%s: data-along is x or y%s' % (lid, ', for each piece' if len(specs) > 1 else ''))
        work = (pts - rec['crop'][:2]) * rec['scale']
        try:
            wr, m = fit_chains(work, along, smooth, gap * rec['scale'], fold_at=3 * rec['scale'], step=rec['scale'],
                               origin=rec['crop'][0 if along == 'x' else 1], scale=rec['scale'])
        except Problem as e:
            raise Problem('%s: %s%s' % (lid, 'piece %d (%s): ' % (i + 1, spec) if len(specs) > 1 else '', e))
        runs += [r / rec['scale'] + rec['crop'][:2] for r in wr]
        miss = max(miss, m / rec['scale'])
    return (joined(runs, gap) if len(specs) > 1 else runs), miss


def joined(runs, reach):
    """The runs chained end to end, the two nearest ends first, while they lie within reach (photo pixels) of
    each other; a run turned round when its other end is the near one. Runs that meet nothing stay apart."""
    runs = [np.asarray(r, float) for r in runs]
    while len(runs) > 1:
        best = None
        for i, a in enumerate(runs):
            for j, b in enumerate(runs):
                if i < j:
                    for ea, eb in ((-1, 0), (-1, -1), (0, 0), (0, -1)):
                        d = math.hypot(*(a[ea] - b[eb]))
                        if best is None or d < best[0]:
                            best = (d, i, j, ea, eb)
        d, i, j, ea, eb = best
        if d > reach:
            break
        a = runs[i] if ea == -1 else runs[i][::-1]       # a ends where b starts
        b = runs[j] if eb == 0 else runs[j][::-1]
        runs = [r for k, r in enumerate(runs) if k not in (i, j)] + [np.vstack([a, b])]
    return runs


def fit_round(rec, lid, centre, radius):
    """A part made round, seen at an angle: its rim found along rays from the centre, fitted with an
    offset ellipse (two harmonics of the radius round the centre). -> (closed run, largest miss, share seen)."""
    x0, y0 = rec['crop'][:2]
    s = rec['scale']
    lum = rec['lum']
    if not 0 <= radius[0] < radius[1] <= max(lum.shape) / s:
        raise Problem('%s: data-radius "r0,r1" needs 0 <= r0 < r1, r1 no bigger than the crop' % lid)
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
    """The runs of a path fit wrote: "M x y L x y L x y M x y ...". A Problem for any other path."""
    bad = Problem('its d is not a path fit writes ("M x y L x y ...", in photo pixels)')
    words = d.replace(',', ' ').split()
    runs = []
    for k in range(0, len(words), 3):
        cmd, xy = words[k], words[k + 1:k + 3]
        if cmd not in ('M', 'L') or (cmd == 'L' and not runs) or len(xy) != 2:
            raise bad
        try:
            x, y = float(xy[0]), float(xy[1])
        except ValueError:
            raise bad
        if not (abs(x) < BIG and abs(y) < BIG):    # also not nan or inf
            raise bad
        if cmd == 'M':
            runs.append([])
        runs[-1].append((x, y))
    if not runs:
        raise bad
    return [np.array(r) for r in runs]


def confidence_of(p):
    """The line's confidence as a number from 0 to 1, or None."""
    try:
        c = float(p.get('data-confidence'))
    except (TypeError, ValueError):
        return None
    return c if 0 <= c <= 1 else None


def line_problem(p, count):
    """What is wrong with a line's own fields, or None. count: how many lines in the file have each id."""
    lid = p.get('id') or '?'
    if not re.fullmatch(r'L\d+', lid):
        return 'a line needs an id L01, L02 ..., not "%s"' % lid
    if count.get(lid, 0) > 1:
        return '%s: %d lines have this id; give each its own' % (lid, count[lid])
    kind = p.get('data-kind', '')
    if kind.rstrip('?') not in KINDS:
        return '%s: data-kind "%s" is none of %s' % (lid, kind, ', '.join(KINDS))
    why = (p.get('data-why') or '').strip()
    if not p.get('data-part') and not why:
        return '%s: no data-part; a line that belongs to no part needs data-why' % lid
    side = p.get('data-side')
    if side not in SIDES:
        return '%s: data-side is left, right, centre or one, not "%s"' % (lid, side or '')
    twin = p.get('data-twin')
    if twin is not None:
        if side == 'one':
            return '%s: data-side "one" is a part with no twin, but data-twin names %s' % (lid, twin)
        if twin == lid or twin not in count:
            return '%s: data-twin names %s, no other line in this file' % (lid, twin)
    conf = p.get('data-confidence')
    if conf is None:
        return '%s: no data-confidence (0 to 1) with data-why: how sure you are it is real shape' % lid
    if confidence_of(p) is None:
        return '%s: data-confidence is a number from 0 to 1, not "%s"' % (lid, conf)
    if not why:
        return '%s: data-confidence %s needs data-why: what makes you that sure' % (lid, conf)
    return None


def id_count(paths):
    count = {}
    for p in paths:
        count[p.get('id')] = count.get(p.get('id'), 0) + 1
    return count


def edge_key(p):
    """Which edge of the object a line is: its part, its name on the part (case and spacing aside) and its
    side. The same edge seen in another picture has the same key, and so the same colour."""
    name = ' '.join((p.get('data-name') or '').lower().split())
    return '%s|%s|%s' % ((p.get('data-part') or '').strip(), name, (p.get('data-side') or '').strip())


def edge_colour(p):
    """A line's colour, from its edge_key: one edge has one colour in every picture of it, so the edge seen
    from two angles reads as one. Strong colours only: grey is a false line's."""
    h = int(hashlib.sha256(edge_key(p).encode()).hexdigest()[:8], 16)
    hue, shade = (h % 3600) / 3600, (h // 3600) % 3
    return tuple(int(v * 255) for v in colorsys.hsv_to_rgb(hue, (0.95, 0.75, 1.0)[shade], (0.85, 0.65, 0.5)[shade]))


def style(p):
    kind = p.get('data-kind', '').rstrip('?')
    conf = confidence_of(p)
    false = p.get('data-status') == 'false'
    col = (150, 150, 150) if false else edge_colour(p)
    p.set('fill', 'none')
    p.set('stroke', '#%02x%02x%02x' % col)
    p.set('stroke-width', '2')
    p.set('vector-effect', 'non-scaling-stroke')
    dashed = false or kind in ('highlight', 'shadow') or (conf is not None and conf < 0.5)
    if dashed:
        p.set('stroke-dasharray', '6 5')
    elif 'stroke-dasharray' in p.attrib:
        del p.attrib['stroke-dasharray']
    return col, dashed


def long_chains(rec):
    """{chain number: its points, photo pixels} for the chains long enough that each is traced or skipped."""
    x0, y0, x1, y1 = rec['crop']
    least = LONG * math.hypot(x1 - x0, y1 - y0)
    out = {}
    for k, c in rec['chains'].items():
        P = np.asarray(c['pts'], float).reshape(-1, 2)
        if len(P) and math.hypot(*np.ptp(P, axis=0)) >= least:
            out[k] = P
    return out


def skips_of(root, rec, errors):
    """{chain number: why} from the file's <g data-skip="12 14" data-why="..."> elements: long edges that are
    not the object's (the background, a person, a reflection on the ground), each with why."""
    out = {}
    for g in root.iter('{%s}g' % SVG):
        if g.get('data-skip') is None:
            continue
        why = (g.get('data-why') or '').strip()
        nums = g.get('data-skip').split()
        if not why:
            errors.append('a data-skip group (%s) needs data-why: what those edges are' % ' '.join(nums[:6]))
            continue
        for n in nums:
            if n not in rec['chains']:
                errors.append('data-skip: %s is not a chain number of this photo\'s edges' % n)
            else:
                out[n] = why
    return out


def account(rec, done, skips, scale):
    """How the photo's long chains are accounted for: (long, traced, skipped, left), the last three lists of
    chain numbers. A chain is traced when half its points lie within NEAR photo pixels of a fitted line (a
    false one too: it was looked at)."""
    from scipy.spatial import cKDTree
    chains = long_chains(rec)
    near = max(NEAR, 2.0 / scale)
    samples = []
    for runs in done.values():
        for r in runs:
            r = np.asarray(r, float)
            for a, b in zip(r[:-1], r[1:]):
                n = max(2, int(math.hypot(*(b - a))) + 1)
                samples.append(a + (b - a) * np.linspace(0, 1, n)[:, None])
            if len(r) == 1:
                samples.append(r)
    tree = cKDTree(np.vstack(samples)) if samples else None
    traced, skipped, left = [], [], []
    for k in sorted(chains, key=int):
        if tree is not None and (tree.query(chains[k])[0] <= near).mean() >= 0.5:
            traced.append(k)
        elif k in skips:
            skipped.append(k)
        else:
            left.append(k)
    return len(chains), traced, skipped, left


def command_fit(research, photo):
    photo = photo_name(research, photo)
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
    img = root.find('{%s}image' % SVG)
    if img is None:    # the photo under the lines when the file is opened on its own
        img = ET.Element('{%s}image' % SVG, {'href': '../references/' + quote(photo)})
        root.insert(0, img)
    img.set('width', str(w)), img.set('height', str(h))
    paths = paths_of(root)
    count = id_count(paths)
    errors, done = [], {}
    order = sorted(paths, key=lambda p: p.get('data-mirror-of') is not None)    # a mirror after its line
    for p in order:
        lid = p.get('id') or '?'
        false = p.get('data-status') == 'false'
        try:
            problem = line_problem(p, count)
            if problem:
                raise Problem(problem)
            got = {}    # what fit writes, set on the line only once every check passed
            if false:
                try:
                    runs = runs_of(p.get('d', '')) if p.get('d') else []
                except Problem as e:
                    raise Problem('%s: %s' % (lid, e))
            elif p.get('data-round'):
                run, miss, seen = fit_round(rec, lid, numbers(p.get('data-round'), 2, lid + ': data-round'),
                                            numbers(p.get('data-radius', ''), 2, lid + ': data-radius'))
                runs = [run]
                got['data-miss'] = '%.1f' % miss
            elif p.get('data-chains'):
                runs, miss = fit_pieces(rec, p, lid)
                got['data-miss'] = '%.1f' % miss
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
                got['d'] = path_d(runs)
                got.update(evidence(rec, runs, p.get('data-chains') or p.get('data-round')))
            for k in FIT_KEYS:
                if k in p.attrib and not (false and k == 'd' and 'd' not in got):
                    del p.attrib[k]
            for k, v in got.items():
                p.set(k, v)
            done[lid] = runs
            style(p)
        except (Problem, ValueError) as e:
            errors.append(str(e))
            for k in FIT_KEYS:    # a line refused is left out of the pictures; a false one keeps its d
                if k in p.attrib and not (false and k == 'd'):
                    del p.attrib[k]
    skips = skips_of(root, rec, errors)
    n, traced, skipped, left = account(rec, done, skips, rec['scale'])
    root.set('data-long', str(n)), root.set('data-traced', str(len(traced)))
    root.set('data-skipped', str(len(skipped))), root.set('data-left', ' '.join(left))
    for key, value in (('data-refused', str(len(errors)) if errors else None),
                       ('data-crop', None if list(rec['crop']) == [0, 0, w, h] else ' '.join('%g' % v for v in rec['crop']))):
        if value is None:
            root.attrib.pop(key, None)
        else:
            root.set(key, value)
    ET.indent(tree) if hasattr(ET, 'indent') else None
    root.set('data-stamp', rp.trace_stamp(root, edges_file(research, photo)))
    save_svg(research, path, tree)
    picture = draw_lines(research, photo, im, rec, paths, done)
    overlay(research, photo, root, im.size)
    print('%d lines fitted into %s; the picture: %s' % (len(done), path, picture))
    for p in paths:
        if p.get('id') in done:
            print('  %s %-40s %-11s conf %-4s support %-4s miss %-4s%s%s' % (
                p.get('id'), (p.get('data-name') or '')[:40], p.get('data-kind'), p.get('data-confidence', '-'),
                p.get('data-support', '-'), p.get('data-miss', '-'),
                ' mirror %s' % p.get('data-mirror') if p.get('data-mirror') else '',
                ' [%s]' % p.get('data-status') if p.get('data-status', 'open') != 'open' else ''))
    print('%d long edges: %d traced, %d skipped%s' % (
        n, len(traced), len(skipped), '; neither traced nor skipped: %s (the close-ups in trace/edges_%s_*.png)'
        % (' '.join(left), stem(photo)) if left else '; every one is accounted for'))
    for ids, name in pieces_of(paths):
        print('pieces of one edge? %s, "%s": one edge is one line; join them: curves.py join %s %s %s' % (
            ' '.join(ids), name, research, photo, ' '.join(ids)))
    names = {p.get('id'): p.get('data-name') or '' for p in paths}
    for ids in run_on(paths):
        print('one edge? %s run on where they meet: if they are one edge, name it once and join them: curves.py '
              'join %s %s %s --name "..."; where two edges meet at a corner, leave them' % (
                  ', '.join('%s "%s"' % (i, names[i]) for i in ids), research, photo, ' '.join(ids)))
    for i, j in drawn_twice(paths):
        print('drawn twice? %s "%s" lies on %s "%s": one edge is one line; drop the one that is not the edge, '
              'or mark it --false' % (i, names[i], j, names[j]))
    notes = rp.look_again(root)
    if notes:
        print('look again (were these lines read from the object, or copied off its edges?): %s.%s' % (
            '; '.join(notes), ' data-looked says: ' + root.get('data-looked') if root.get('data-looked') else
            ' Fix the lines, or say why they stand in data-looked on the <svg>.'))
    if errors:
        raise Problem('\n'.join(errors))


def command_check(research):
    """Exit 1 unless every picture the research uses is traced: its edges found, its lines fitted since the file
    last changed, and every long edge traced or skipped (rule DESIGN-33)."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import research_page as rp
    try:
        with open(os.path.join(research, 'sources.md'), encoding='utf-8') as f:
            sources = rp.parse(f.read())
        with open(os.path.join(research, 'spec.md'), encoding='utf-8') as f:
            spec = rp.parse(f.read())
    except OSError as e:
        raise Problem('%s: %s' % (research, e))
    states = rp.tracing_of(research, sources, spec)
    for f, t in states:
        print('%-40s %s' % (f, t['line']))
    todo = [f for f, t in states if not t['done']]
    print('%d of %d pictures traced%s' % (len(states) - len(todo), len(states),
                                         '' if todo else ': making sense of the surface can end'))
    return 1 if todo else 0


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
    save(out_path(research, name), pic.save)
    return name


def overlay(research, photo, root, size):
    """renders/lines/<photo>.png: the lines alone on a clear picture the photo's size, for the research page to
    lay over the photo (rule DESIGN-40). It holds none of the photo, so it can be kept with the research; the
    page can't show the .svg itself (the viewer sends no SVG, which could carry a script). Only a line with
    every field right is drawn. -> what kept the others out."""
    w, h = size
    pic = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    g = ImageDraw.Draw(pic)
    width = max(2, round(max(w, h) / 450))
    f = font(max(12, max(w, h) // 70))
    paths = paths_of(root)
    count = id_count(paths)
    left_out, drawn, data = [], [], []
    for p in paths:
        if not p.get('d'):
            continue
        problem = line_problem(p, count)
        try:
            if problem:
                raise Problem(problem)
            runs = [r for r in runs_of(p.get('d')) if len(r) > 1]
        except Problem as e:
            left_out.append('%s' % e if problem else '%s: %s' % (p.get('id'), e))
            continue
        if not runs:
            continue
        col, dashed = style(p)
        for run in runs:
            q = [tuple(v) for v in run.tolist()]
            if dashed:
                step = max(1, round(6 * width / 2))
                for k in range(0, len(q) - 1, 2 * step):
                    g.line(q[k:k + step + 1], fill=col + (255,), width=width)
            else:
                g.line(q, fill=col + (255,), width=width)
        drawn.append((p, runs, col))
        data.append({'id': p.get('id'), 'name': (p.get('data-name') or '').strip(), 'part': p.get('data-part') or '',
                     'side': p.get('data-side'), 'kind': p.get('data-kind'), 'confidence': confidence_of(p),
                     'status': p.get('data-status', 'open'), 'colour': '#%02x%02x%02x' % col, 'dashed': dashed,
                     'runs': [[[round(float(x), 1), round(float(y), 1)] for x, y in simplified(r)] for r in runs]})
    # Each line's name by it, the longest lines first; a name that would cover another is left out (the
    # 2D viewer shows every name under the pointer).
    taken = []
    for p, runs, col in sorted(drawn, key=lambda d: -sum(len(r) for r in d[1])):
        text = (p.get('data-name') or '').strip() or p.get('id')
        run = max(runs, key=len)
        for at in (0.5, 0.3, 0.7, 0.15, 0.85):
            a, b = run[int((len(run) - 1) * at)]
            xy = (a + 4, b - getattr(f, 'size', 11) - 4)
            box = g.textbbox(xy, text, font=f, stroke_width=3)
            if not any(box[0] < o[2] and o[0] < box[2] and box[1] < o[3] and o[1] < box[3] for o in taken):
                taken.append(box)
                g.text(xy, text, fill=col + (255,), font=f, stroke_width=3, stroke_fill=(255, 255, 255, 255))
                break
    folder = folder_in(research, 'renders', LINES)
    save(os.path.join(folder, stem(photo) + '.png'), pic.save)
    body = json.dumps({'photo': photo, 'size': [w, h], 'lines': data}, separators=(',', ':')).encode()
    save(os.path.join(folder, stem(photo) + '.json'), lambda t: write_bytes(t, body))
    return left_out


def simplified(run, eps=0.5):
    """The run with each point that lies within eps photo pixels of the line through its neighbours left out
    (Ramer, Douglas and Peucker): the same line in far fewer points."""
    run = np.asarray(run, float)
    keep = np.zeros(len(run), bool)
    keep[[0, -1]] = True
    todo = [(0, len(run) - 1)]
    while todo:
        i, j = todo.pop()
        if j <= i + 1:
            continue
        ab, rest = run[j] - run[i], run[i + 1:j] - run[i]
        n = math.hypot(*ab)
        d = np.abs(ab[0] * rest[:, 1] - ab[1] * rest[:, 0]) / n if n else np.hypot(rest[:, 0], rest[:, 1])
        k = int(np.argmax(d))
        if d[k] > eps:
            keep[i + 1 + k] = True
            todo += [(i, i + 1 + k), (i + 1 + k, j)]
    return run[keep]


# A name's word for a piece of an edge: "... - inner", "... (outer)", "... 2nd piece", "... piece 2", "... inner half".
# Not a bare "inner" or "2": "lip inner" and "frame 2" are edges of their own.
FROM = r'(?:\s+(?:from|nearest|near|towards?|by|at)\s+(?:the\s+)?[\w-]+)?'    # "... piece from the tip"
WHERE = r'inner|middle|outer|inboard|outboard|upper|lower|top|bottom|front|rear|fore|aft|left|right|centre|center|start|end|rest|L\d+'
ORDINAL = (r'(?:\w+-)?(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth|\w+teenth|'
           r'\w+tieth)|\d+(?:st|nd|rd|th)|last')             # first, twenty-first, 12th, last ...
PIECE = r'(?:piece|part|segment|bit|half)'
PART_OF = re.compile(
    r'(?:\s+[-–—]\s+|\s*\(\s*)(?:' + WHERE + r'|' + ORDINAL + r'|\d+)(?:\s+' + PIECE + FROM + r')?\s*\)?\s*$'
    r'|[\s,(-]+(?:piece|part|segment|bit)\s*\d+' + FROM + r'\)?\s*$'
    r'|[\s,]+(?:' + ORDINAL + r'|' + WHERE + r')\s+' + PIECE + FROM + r'\s*$', re.I)


def base_name(name):
    """A line's name without what makes it a piece of an edge: "flap edge" for "flap edge - inner"."""
    name = ' '.join((name or '').split())
    while True:
        short = PART_OF.sub('', name).strip()
        if short == name or not short:
            return name
        name = short


def pieces_of(paths):
    """[(ids, name)]: lines that look like pieces of one edge: read off chains, on one part and side, their
    names alike but for a piece's word, and at least one of them with such a word."""
    groups = {}
    for p in paths:
        if p.get('data-chains') and p.get('data-status') != 'false' and (p.get('data-name') or '').strip():
            key = (p.get('data-part') or '', p.get('data-side') or '', base_name(p.get('data-name')).lower())
            groups.setdefault(key, []).append(p)
    return [([p.get('id') for p in g], base_name(g[0].get('data-name'))) for g in groups.values()
            if len(g) > 1 and any(base_name(p.get('data-name')) != ' '.join(p.get('data-name').split()) for p in g)]


def joinable(p):
    """A line join could take: read off chains, not round, not a mirror, not false, fitted."""
    return (p.get('data-chains') and not p.get('data-round') and not p.get('data-mirror-of')
            and p.get('data-status') != 'false' and p.get('d'))


def fitted_runs(p):
    try:
        return runs_of(p.get('d'))
    except Problem:
        return []


def end_ways(run, back=8.0):
    """The run's two ends, each with the way the run leaves through it (a unit vector), read over its last
    back photo pixels."""
    out = []
    for r in (run, run[::-1]):
        far = r[-1]
        walked = 0.0
        for k in range(len(r) - 2, -1, -1):
            walked += math.hypot(*(r[k + 1] - r[k]))
            far = r[k]
            if walked >= back:
                break
        v = r[-1] - far
        n = math.hypot(*v)
        if n > 0:
            out.append((r[-1], v / n))
    return out


def run_on(paths, reach=15.0, turn=35.0):
    """[[ids]]: lines on one part and side, of one kind, whose ends meet within reach photo pixels and that
    run on through the meeting turning less than turn degrees: maybe one edge drawn as several lines. Lines
    pieces_of already names are left out; each group comes once, its lines in the order they meet."""
    named = {i for ids, _ in pieces_of(paths) for i in ids}
    ends = {}
    for p in paths:
        if joinable(p) and p.get('id') not in named:
            key = (p.get('data-part') or '', p.get('data-side') or '', p.get('data-kind') or '')
            ends.setdefault(key, []).extend((p.get('id'), e, w) for run in fitted_runs(p) for e, w in end_ways(run))
    cos = math.cos(math.radians(turn))
    links = {}
    for group in ends.values():
        for i, (a, ea, wa) in enumerate(group):
            for b, eb, wb in group[i + 1:]:
                if a != b and math.hypot(*(ea - eb)) <= reach and float(np.dot(wa, wb)) <= -cos:
                    links.setdefault(a, set()).add(b)
                    links.setdefault(b, set()).add(a)
    seen, out = set(), []
    for start in sorted(links, key=lambda i: (len(links[i]) != 1, i)):    # from a chain's end when it has one
        if start in seen:
            continue
        chain, todo = [], [start]
        while todo:
            i = todo.pop()
            if i not in seen:
                seen.add(i)
                chain.append(i)
                todo.extend(sorted(links[i] - seen, reverse=True))
        out.append(chain)
    return out


def drawn_twice(paths, near=3.0, share=0.8):
    """[(id, other)]: a line that lies, for share of its length or more, within near photo pixels of another
    line: the same edge drawn twice, the shorter one named first."""
    from scipy.spatial import cKDTree
    dense = {}
    for p in paths:
        if p.get('data-status') != 'false' and p.get('d'):
            pts = []
            for run in fitted_runs(p):
                for a, b in zip(run[:-1], run[1:]):
                    n = max(1, int(math.hypot(*(b - a)) / 2))
                    pts.extend(a + (b - a) * t for t in np.arange(n) / n)
                if len(run):
                    pts.append(run[-1])
            if len(pts) > 1:
                dense[p.get('id')] = np.array(pts)
    trees = {i: cKDTree(pts) for i, pts in dense.items()}
    out = []
    for i in sorted(dense, key=lambda i: (len(dense[i]), i)):
        for j in sorted(dense, key=lambda j: (len(dense[j]), j)):
            if i != j and len(dense[j]) >= len(dense[i]) and (j, i) not in out:
                lo, hi = dense[i].min(0) - near, dense[i].max(0) + near
                if np.any(dense[j].max(0) < lo) or np.any(dense[j].min(0) > hi):
                    continue
                d, _ = trees[j].query(dense[i], distance_upper_bound=near)
                if np.mean(d <= near) >= share:
                    out.append((i, j))
                    break
    return out

def command_join(research, photo, ids, name):
    photo = photo_name(research, photo)
    if len(ids) < 2 or len(set(ids)) < len(ids):
        raise Problem('join takes two lines or more, each named once')
    rec = load_edges(research, photo)
    path, tree = load_svg(research, photo)
    root = tree.getroot()
    paths = paths_of(root)
    count = id_count(paths)
    lines = []
    for lid in ids:
        if count.get(lid, 0) != 1:
            raise Problem('%s has %s line %s' % (path, 'no' if not count.get(lid) else '%d lines with the id' % count[lid], lid))
        p = next(q for q in paths if q.get('id') == lid)
        if not p.get('data-chains') or p.get('data-round') or p.get('data-mirror-of'):
            raise Problem('%s isn\'t read off chains (data-chains): only such lines join' % lid)
        if p.get('data-status') == 'false':
            raise Problem('%s is a false line: it joins nothing' % lid)
        lines.append(p)
    where = sorted({'%s %s' % (p.get('data-part') or 'no part', p.get('data-side')) for p in lines})
    if len(where) > 1:
        raise Problem('%s are on more than one part or side (%s): only pieces of one edge join' % (' '.join(ids), ', '.join(where)))
    if name is None:
        names = {base_name(p.get('data-name')) for p in lines}
        if len({n.lower() for n in names}) != 1 or not next(iter(names)):
            raise Problem('their names are not one edge\'s (%s): give the joined line its name with --name'
                          % '; '.join('%s "%s"' % (p.get('id'), p.get('data-name') or '') for p in lines))
        name = base_name(lines[0].get('data-name'))
    if not name.strip():
        raise Problem('--name needs a name: what the edge is on its part')
    specs, ways = [], []
    for p in lines:
        mine = [s.strip() for s in p.get('data-chains').split('|')]
        along = [a.strip() for a in (p.get('data-along') or '').split('|')]
        for i, s in enumerate(mine):
            a = along[i] if len(along) == len(mine) else along[0]
            if not a:
                pts = chain_points(rec, s, p.get('id'))
                a = 'x' if np.ptp(pts[:, 0]) >= np.ptp(pts[:, 1]) else 'y'
            specs.append(s)
            ways.append(a)
    first, rest = lines[0], lines[1:]
    first.set('data-chains', ' | '.join(specs))
    first.set('data-along', ' | '.join(ways))
    first.set('data-name', ' '.join(name.split()))
    confs = [c for c in (confidence_of(p) for p in lines) if c is not None]
    if confs:
        first.set('data-confidence', '%g' % min(confs))
    gone = {p.get('id') for p in rest}
    if first.get('data-twin') is None:
        twin = next((p.get('data-twin') for p in rest if p.get('data-twin') and p.get('data-twin') not in gone), None)
        if twin and twin != first.get('id'):
            first.set('data-twin', twin)
    fit_pieces(rec, first, first.get('id'))    # the joined line fits, or nothing is written
    parent = {c: q for q in root.iter() for c in q}
    for p in rest:
        parent[p].remove(p)
    for q in paths_of(root):
        for key in ('data-twin', 'data-mirror-of'):
            if q.get(key) in gone:
                q.set(key, first.get('id'))
        if q.get('data-twin') == q.get('id'):
            del q.attrib['data-twin']
    save_svg(research, path, tree)
    print('%s joined into %s "%s", its pieces: %s' % (' '.join(sorted(gone)), first.get('id'), first.get('data-name'),
                                                     first.get('data-chains')))
    command_fit(research, photo)


def held_names(p):
    return [unquote(n) for n in (p.get('data-held') or '').split()]


def command_mark(research, photo, line, held, false, confidence):
    photo = photo_name(research, photo)
    given = [x for x in (held, false, confidence) if x is not None]
    if len(given) != 1:
        raise Problem('mark takes one of --held PHOTO, --false WHY or --confidence N WHY')
    if held is not None:
        held = photo_name(research, held, '--held', clash=False)
        if stem_key(held) == stem_key(photo):
            raise Problem('--held names the photo the line is on; name another photo the line held in')
    if false is not None and not false.strip():
        raise Problem('--false needs a why: what the line really is')
    if confidence is not None:
        n, why = confidence
        try:
            n = float(n)
        except ValueError:
            n = -1
        if not 0 <= n <= 1:
            raise Problem('--confidence is a number from 0 to 1, not "%s"' % confidence[0])
        if not why.strip():
            raise Problem('--confidence needs a why after the number')
    size = photo_size(research, photo)
    path, tree = load_svg(research, photo)
    paths = paths_of(tree.getroot())
    same = [q for q in paths if q.get('id') == line]
    if not same:
        raise Problem('%s has no line %s' % (path, line))
    if len(same) > 1:
        raise Problem('%s has %d lines %s; give each its own id' % (path, len(same), line))
    p = same[0]
    root = tree.getroot()
    edges = edges_file(research, photo)
    fitted = bool(root.get('data-stamp')) and root.get('data-stamp') == rp.trace_stamp(root, edges)
    reopened = confidence is not None and p.get('data-status') == 'false'
    if held is not None:
        have = held_names(p)
        p.set('data-held', ' '.join(quote(n, safe='') for n in (have if held in have else have + [held])))
        if p.get('data-status') != 'false':
            p.set('data-status', 'held')
    if false is not None:
        p.set('data-status', 'false')
        p.set('data-confidence', '0')
        p.set('data-why', 'false: %s' % false)
    if confidence is not None:
        if p.get('data-status') == 'false':    # a new confidence opens a false line again
            p.set('data-status', 'held' if p.get('data-held') else 'open')
        p.set('data-confidence', '%g' % n)
        p.set('data-why', why)
    style(p)
    if fitted and not reopened:    # nothing a count rests on changed: still as fit left it
        root.set('data-stamp', rp.trace_stamp(root, edges))
    save_svg(research, path, tree)
    left_out = overlay(research, photo, root, size)
    print('%s %s: status %s, confidence %s%s' % (photo, line, p.get('data-status', 'open'), p.get('data-confidence'),
                                                ', held in ' + ', '.join(held_names(p)) if p.get('data-held') else ''))
    if left_out:
        raise Problem('Saved, but these lines are left out of the picture until fit takes them:\n' + '\n'.join(left_out))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('command', choices=('edges', 'fit', 'mark', 'join', 'check'))
    ap.add_argument('research')
    ap.add_argument('photo', nargs='?')
    ap.add_argument('line', nargs='*')
    ap.add_argument('--name')
    ap.add_argument('--crop', nargs=4, type=int)
    ap.add_argument('--mirror', action='store_true')
    one = ap.add_mutually_exclusive_group()
    one.add_argument('--held')
    one.add_argument('--false')
    one.add_argument('--confidence', nargs=2)
    a = ap.parse_args(argv)
    try:
        if a.command == 'check':
            if a.photo or a.line or a.crop or a.mirror or a.name is not None or (a.held, a.false, a.confidence) != (None, None, None):
                raise Problem('check takes the research folder only: it checks every picture')
            sys.exit(command_check(a.research))
        if not a.photo:
            raise Problem('%s needs PHOTO' % a.command)
        if a.name is not None and a.command != 'join':
            raise Problem('--name is for join')
        if a.command == 'edges':
            command_edges(a.research, a.photo, a.crop, a.mirror)
        elif a.command == 'fit':
            command_fit(a.research, a.photo)
        elif a.command == 'join':
            if (a.held, a.false, a.confidence) != (None, None, None):
                raise Problem('join takes line ids and --name only')
            command_join(a.research, a.photo, a.line, a.name)
        else:
            if len(a.line) != 1 or (a.held, a.false, a.confidence) == (None, None, None):
                raise Problem('mark needs one line id and --held PHOTO, --false WHY or --confidence N WHY')
            command_mark(a.research, a.photo, a.line[0], a.held, a.false, a.confidence)
    except (Problem, ValueError) as e:
        print(e, file=sys.stderr)
        sys.exit(2)


if __name__ == '__main__':
    main()
