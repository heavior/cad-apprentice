"""Holes you can see through, found on a model's STLs from every side (rule TEST-8).

  uv run --no-project --with numpy --with scipy --with pillow python3 <kit>/tools/holes.py STL_OR_FOLDER [...]
      [--plugs holes.json] [--hide NAME ...] [--px MM] [--slot MM] [--min MM2] [--pictures DIR] [--json FILE]

The model is drawn as a flat silhouette, with no colour and no light, from 26 directions: the six square-on
sides, the twelve between two of them and the eight corners, so straight below and straight above are among
them. A hole is background the silhouette closes round: wholly inside it, or a slot no wider than --slot that
opens to its edge and reaches in further than half that width (an inside corner is not one). A part's colour can't hide a hole, and the drawing is exact, so an overlap of two faces
can't make one.

A view is named for where it looks from, by the axes, as on the viewer's cube: front from -y, right
from +x, above from +z.

Each place that has a hole comes back once, with every view that sees it: a point on the model at its rim
(x, y, z, in mm), the parts round its rim, most first, and its size. That says which real part to fix.

A hole that is meant (a window, a hole for a screw) can get a plug in the plugs file: a name, why the hole is
there, and a box or an STL that fills the opening. Plugs are drawn only here. A plug that fills no hole, or
sticks out past the model, is a problem too, so the plugs stay true.

holes.json:
  {"hide": ["phone"],                                 parts left out of every pass (objects beside the part)
   "passes": [{"name": "closed", "hide": []},          one run of 26 views each; default: one pass, all parts
              {"name": "lid off", "hide": ["lid"]}],    a lid or a door off, to look inside
   "plugs": [{"name": "cable hole", "why": "the charging cable goes through here",
              "box": [x0, y0, z0, x1, y1, z1]},
             {"name": "window", "why": "glass is a part of its own", "stl": "checks/window.stl"}]}

A part's name is its STL's file name without .stl; --hide and "hide" take names or patterns such as foot_*.
It doesn't see pockets with a bottom, steps, two heights or a poor fit: those need the pictures.
Exit 0 with no hole and no bad plug, 1 with any, 2 when it can't run. Needs numpy and scipy; pillow for
--pictures.
"""
import argparse, fnmatch, itertools, json, math, os, re, sys

LIBS = 'uv run --no-project --with numpy --with scipy --with pillow python3 '
try:
    import numpy as np
    from scipy import ndimage
except ImportError:
    sys.exit('holes.py needs numpy and scipy: run it as  %s%s ...' % (LIBS, os.path.abspath(__file__)))

LONG = 700            # px across the model's longest side when --px isn't given
MAX_PX = 4000         # a picture wider than this is refused: ask for a bigger --px
SLOT_PX = 3           # default --slot, in px: a slot this wide at the edge counts as a hole
MIN_PX = 6            # default --min, in px: smaller patches are left out as noise
SAME_MM = 3.0         # holes from two views this close (or a few px) are the same place,
SAME_SHARE = 0.02     # and on a small model this share of its size, so two small holes side by side stay two
CHUNK = 4000000       # samples drawn at once
RIM_POINTS = 400      # points kept on each patch's rim

# The model's frame, as on the viewer's cube: front is -y, right +x, up +z. A view is named by where its camera sits.


class HoleError(Exception):
    pass


def views():
    """The 26 directions, each (name, the camera's direction into the model)."""
    out = []
    for c in itertools.product((-1, 0, 1), repeat=3):
        if c != (0, 0, 0):
            # c is where the camera sits: x +1 on its right, y -1 in front of it, z +1 above it.
            words = [w for s, w in ((c[1], ('front', 'back')), (c[0], ('left', 'right')), (c[2], ('below', 'above')))
                     for w in [w[s > 0]] if s]
            d = -np.array(c, float)
            out.append(('-'.join(words), d / np.linalg.norm(d)))
    return out


def basis(d):
    """Right and up on the picture for a camera looking along d."""
    hint = np.array([0.0, 0.0, 1.0]) if abs(d[2]) < 0.99 else np.array([0.0, 1.0, 0.0])
    right = np.cross(d, hint)
    right /= np.linalg.norm(right)
    return right, np.cross(right, d)


def read_stl(path):
    """The triangles of a binary or text STL, an (n, 3, 3) array."""
    try:
        with open(path, 'rb') as f:
            data = f.read()
    except OSError as e:
        raise HoleError('%s: %s' % (path, e.strerror))
    if len(data) >= 84:
        n = int.from_bytes(data[80:84], 'little')
        if len(data) == 84 + 50 * n:
            rec = np.dtype([('normal', '<f4', 3), ('v', '<f4', 9), ('attr', '<u2')])
            return finite(np.frombuffer(data, rec, n, 84)['v'].astype(float).reshape(-1, 3, 3), path)
    v = re.findall(rb'vertex\s+(\S+)\s+(\S+)\s+(\S+)', data)
    if not v or len(v) % 3:
        raise HoleError('%s is not an STL with triangles' % path)
    try:
        t = np.array(v).astype(float).reshape(-1, 3, 3)
    except ValueError:
        raise HoleError('%s has a vertex that is not a number' % path)
    return finite(t, path)


def finite(tris, path):
    if not np.isfinite(tris).all():
        raise HoleError('%s has a vertex that is not a number (nan or inf)' % path)
    return tris


def box_tris(b):
    """A box [x0, y0, z0, x1, y1, z1] as 12 triangles."""
    x0, y0, z0, x1, y1, z1 = b
    p = np.array([[x, y, z] for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)], float)
    faces = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1),
             (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)]
    return p[np.array(faces)]


def raster(tris, ids, d, right, up, u0, v1, px, W, H):
    """Draw triangles seen along d: the nearest depth and its triangle's id per px (-1 for none)."""
    zbuf = np.full(W * H, np.inf)
    idbuf = np.full(W * H, -1, np.int64)
    if not len(tris):
        return zbuf.reshape(H, W), idbuf.reshape(H, W)
    x = (tris @ right - u0) / px                 # (n, 3) in px, left to right
    y = (v1 - tris @ up) / px                    # top to bottom
    z = tris @ d
    i0 = np.ceil(x.min(1) - 0.5).astype(np.int64).clip(0, W - 1)
    i1 = np.floor(x.max(1) - 0.5).astype(np.int64).clip(-1, W - 1)
    j0 = np.ceil(y.min(1) - 0.5).astype(np.int64).clip(0, H - 1)
    j1 = np.floor(y.max(1) - 0.5).astype(np.int64).clip(-1, H - 1)
    w, h = i1 - i0 + 1, j1 - j0 + 1
    area = (x[:, 1] - x[:, 0]) * (y[:, 2] - y[:, 0]) - (x[:, 2] - x[:, 0]) * (y[:, 1] - y[:, 0])
    keep = (w > 0) & (h > 0) & (np.abs(area) > 1e-12)
    size = np.maximum(w, h)
    bucket = np.where(keep, np.ceil(np.log2(np.maximum(size, 1))).astype(np.int64), -1)
    for k in np.unique(bucket[bucket >= 0]):
        S = 1 << int(k)
        oy, ox = np.divmod(np.arange(S * S), S)
        idx = np.nonzero(bucket == k)[0]
        step = max(1, CHUNK // (S * S))
        for s in range(0, len(idx), step):
            t = idx[s:s + step]
            xs = i0[t, None] + ox[None, :]
            ys = j0[t, None] + oy[None, :]
            ok = (ox[None, :] < w[t, None]) & (oy[None, :] < h[t, None])
            cx, cy = xs + 0.5, ys + 0.5
            X, Y, A = x[t], y[t], area[t, None]
            w0 = ((X[:, 1, None] - cx) * (Y[:, 2, None] - cy) - (X[:, 2, None] - cx) * (Y[:, 1, None] - cy)) / A
            w1 = ((X[:, 2, None] - cx) * (Y[:, 0, None] - cy) - (X[:, 0, None] - cx) * (Y[:, 2, None] - cy)) / A
            w2 = 1 - w0 - w1
            ok &= (w0 >= -1e-7) & (w1 >= -1e-7) & (w2 >= -1e-7)
            Z = w0 * z[t, 0, None] + w1 * z[t, 1, None] + w2 * z[t, 2, None]
            pix, Z = (ys * W + xs)[ok], Z[ok]
            tid = np.broadcast_to(ids[t, None], ok.shape)[ok]
            if not len(pix):
                continue
            order = np.lexsort((Z, pix))
            pix, Z, tid = pix[order], Z[order], tid[order]
            first = np.ones(len(pix), bool)
            first[1:] = pix[1:] != pix[:-1]
            pix, Z, tid = pix[first], Z[first], tid[first]
            nearer = Z < zbuf[pix]
            zbuf[pix[nearer]] = Z[nearer]
            idbuf[pix[nearer]] = tid[nearer]
    return zbuf.reshape(H, W), idbuf.reshape(H, W)


def disk(r):
    a = np.arange(-r, r + 1)
    return (a[:, None] ** 2 + a[None, :] ** 2) <= r * r + 0.5


def outline(cover, r):
    """The model's outline: its silhouette with every enclosed gap and every edge slot up to 2r px filled."""
    closed = ndimage.binary_closing(cover, structure=disk(r)) if r > 0 else cover
    return ndimage.binary_fill_holes(closed | cover)


def matches(name, pats):
    return any(name == p or fnmatch.fnmatchcase(name, p) for p in pats)


def stl_files(paths):
    """(name, path) for each STL given, folders read one level deep, sorted."""
    out = []
    for p in paths:
        if os.path.isdir(p):
            for f in sorted(os.listdir(p)):
                if f.lower().endswith('.stl') and os.path.isfile(os.path.join(p, f)):
                    out.append((f[:-4], os.path.join(p, f)))
        elif os.path.isfile(p):
            out.append((os.path.splitext(os.path.basename(p))[0], p))
        else:
            raise HoleError('%s is not a file or folder' % p)
    names = [n for n, _ in out]
    dup = sorted({n for n in names if names.count(n) > 1})
    if dup:
        raise HoleError('two STLs have the same name: %s; give one folder at a time' % ', '.join(dup))
    if not out:
        raise HoleError('no STL found in %s' % ', '.join(paths))
    return out


def read_plugs(path):
    """The plugs file: (hide, passes, plugs). Plugs are dicts with name, why and tris."""
    if not path:
        return [], [{'name': 'all', 'hide': []}], []
    try:
        with open(path, encoding='utf-8') as f:
            cfg = json.load(f)
    except OSError as e:
        raise HoleError('%s: %s' % (path, e.strerror))
    except ValueError as e:
        raise HoleError('%s is not valid JSON: %s' % (path, e))
    if not isinstance(cfg, dict):
        raise HoleError('%s must hold one object with hide, passes and plugs' % path)
    extra = sorted(set(cfg) - {'hide', 'passes', 'plugs'})
    if extra:
        raise HoleError('%s: unknown key %s (hide, passes and plugs are read)' % (path, ', '.join(extra)))
    hide = cfg.get('hide', [])
    if not isinstance(hide, list) or not all(isinstance(h, str) for h in hide):
        raise HoleError('%s: hide must be a list of part names' % path)
    passes = cfg.get('passes') or [{'name': 'all', 'hide': []}]
    if not isinstance(passes, list):
        raise HoleError('%s: passes must be a list' % path)
    seen = set()
    for p in passes:
        if (not isinstance(p, dict) or not isinstance(p.get('name'), str) or not p['name']
                or not isinstance(p.get('hide', []), list)):
            raise HoleError('%s: each pass needs a name and a list hide' % path)
        if p['name'] in seen:
            raise HoleError('%s: two passes are named %s' % (path, p['name']))
        seen.add(p['name'])
    plugs, names = [], set()
    base = os.path.dirname(os.path.abspath(path))
    for i, pl in enumerate(cfg.get('plugs', [])):
        if not isinstance(pl, dict):
            raise HoleError('%s: plug %d is not an object' % (path, i + 1))
        name, why = pl.get('name'), pl.get('why')
        if not isinstance(name, str) or not name.strip():
            raise HoleError('%s: plug %d has no name' % (path, i + 1))
        if name in names:
            raise HoleError('%s: two plugs are named %s' % (path, name))
        names.add(name)
        if not isinstance(why, str) or not why.strip():
            raise HoleError('%s: plug %s has no why: say what the hole is for' % (path, name))
        if ('box' in pl) == ('stl' in pl):
            raise HoleError('%s: plug %s needs a box or an stl, one of them' % (path, name))
        if 'box' in pl:
            b = pl['box']
            if (not isinstance(b, list) or len(b) != 6
                    or not all(isinstance(c, (int, float)) and not isinstance(c, bool) and math.isfinite(c)
                               for c in b)
                    or not all(b[k] < b[k + 3] for k in range(3))):
                raise HoleError('%s: plug %s: box is [x0, y0, z0, x1, y1, z1] with each 0 below its 1'
                                % (path, name))
            tris = box_tris(b)
        else:
            if not isinstance(pl['stl'], str):
                raise HoleError('%s: plug %s: stl is a path' % (path, name))
            tris = read_stl(os.path.join(base, pl['stl']))
        plugs.append({'name': name, 'why': why, 'tris': tris})
    return hide, passes, plugs


def frame(tris, px):
    """The picture's size and place for every view: one size, so a px means the same in each."""
    lo, hi = tris.reshape(-1, 3).min(0), tris.reshape(-1, 3).max(0)
    with np.errstate(over='ignore', invalid='ignore'):
        center, radius = (lo + hi) / 2, np.linalg.norm(hi - lo) / 2
    if not (np.isfinite(radius) and np.isfinite(center).all()):
        raise HoleError('the model is too big to look at: is one vertex far from the rest?')
    if px is None:
        px = max(2 * radius / LONG, 1e-6)
    return center, radius, px


def run(stls, hide=(), passes=None, plugs=(), px=None, slot=None, min_area=None, pictures=None):
    """Every hole and every bad plug, as a dict (what --json writes)."""
    passes = passes or [{'name': 'all', 'hide': []}]
    parts = []
    for name, path in stls:
        if matches(name, hide):
            continue
        t = read_stl(path)
        if len(t):
            parts.append((name, t))
    if not parts:
        raise HoleError('every part is hidden or empty: nothing to look at')
    every = np.concatenate([t for _, t in parts])
    center, radius, px = frame(every, px)
    r = max(1, int(round((slot if slot is not None else SLOT_PX * px) / 2 / px)))
    min_px = max(1, int(math.ceil((min_area if min_area is not None else MIN_PX * px * px) / (px * px))))
    margin = 2 * r + 3
    side = int(math.ceil(2 * radius / px)) + 2 * margin
    if side > MAX_PX:
        raise HoleError('a %d px picture is too big: give --px of at least %.3g mm' % (side, 2 * radius / (MAX_PX - 2 * margin)))
    W = H = side
    names = [n for n, _ in parts]
    # A vertex far from the rest makes the model a few px in the picture, and then no hole can show.
    def covered(d):
        right, up = basis(d)
        ids = raster(every, np.arange(len(every)), d, right, up, center @ right - radius - margin * px,
                     center @ up + radius + margin * px, px, W, H)[1]
        return int((ids >= 0).sum())
    look = max(covered(np.array(d, float)) for d in ((0, 1, 0), (0, 0, 1), (1, 0, 0)))
    if look < 400:
        raise HoleError('the model covers only %d px of the picture at %.3g mm a px, too few to see a hole: is '
                        'one vertex far from the rest? If not, give a smaller --px' % (look, px))
    holes, used, sticks = [], {p['name']: 0 for p in plugs}, {p['name']: 0 for p in plugs}
    for ps in passes:
        keep = [(n, t) for n, t in parts if not matches(n, ps.get('hide', []))]
        if not keep:
            raise HoleError('pass %s hides every part' % ps['name'])
        tris = np.concatenate([t for _, t in keep])
        owner = np.concatenate([np.full(len(t), names.index(n)) for n, t in keep])
        for vname, d in views():
            right, up = basis(d)
            u0 = center @ right - radius - margin * px
            v1 = center @ up + radius + margin * px
            zbuf, ibuf = raster(tris, np.arange(len(tris)), d, right, up, u0, v1, px, W, H)
            cover = ibuf >= 0
            out = outline(cover, r)
            before = out & ~cover
            plugged = np.zeros_like(cover)
            for pl in plugs:
                _, pb = raster(pl['tris'], np.zeros(len(pl['tris']), np.int64), d, right, up, u0, v1, px, W, H)
                pm = pb >= 0
                plugged |= pm
                used[pl['name']] += int((pm & before).sum())
                sticks[pl['name']] += int((pm & ~out).sum())
            left = before & ~plugged
            lab, n = ndimage.label(left)
            if not n:
                continue
            filled = ndimage.binary_fill_holes(cover | plugged)
            deep = ndimage.distance_transform_edt(out)   # how far in from the outline's edge
            sizes = ndimage.sum(left, lab, range(1, n + 1))
            found = []
            for k in range(1, n + 1):
                if sizes[k - 1] < min_px:
                    continue
                m = lab == k
                rows, cols = np.nonzero(m)
                enclosed = bool(filled[rows[0], cols[0]])
                # Closing also fills every inside corner of the outline, a notch that reaches in about r or
                # less, more where a slanted view makes the corner sharp. A slot at the edge counts when it
                # reaches in further than half the width --slot closes.
                if not enclosed and deep[m].max() <= r + 1.5:
                    continue
                ring = ndimage.binary_dilation(m, structure=disk(2)) & cover
                if not ring.any():
                    continue
                rr, rc = np.nonzero(ring)
                if len(rr) > RIM_POINTS:
                    pick = np.linspace(0, len(rr) - 1, RIM_POINTS).astype(int)
                    rr, rc = rr[pick], rc[pick]
                # The rim in 3D: each px round the patch is a point on the surface it shows.
                rim = ((u0 + (rc + 0.5) * px)[:, None] * right + (v1 - (rr + 0.5) * px)[:, None] * up
                       + zbuf[rr, rc][:, None] * d)
                across = float(max(np.ptp(rows), np.ptp(cols)) + 1) * px
                who = np.bincount(owner[ibuf[ring]], minlength=len(names))
                near = [names[i] for i in np.argsort(-who, kind='stable') if who[i]]
                found.append({
                    'pass': ps['name'], 'view': vname, 'rim': rim,
                    'parts': near, 'mm2': round(float(sizes[k - 1]) * px * px, 2), 'across_mm': round(across, 2),
                    'kind': 'enclosed' if enclosed else 'slot at the edge',
                    'px': (int(round(rows.mean())), int(round(cols.mean()))),
                    # the patch on the plane through the origin square to d, the same for -d
                    'd': d, 'plane': plane_points(rows, cols, u0, v1, px, right, up),
                })
            holes.extend(found)
            if pictures and found:
                picture(pictures, ps['name'], vname, cover, plugged, left, found, px)
    places = group(holes, max(min(SAME_MM, SAME_SHARE * 2 * radius), 4 * px), 1.5 * px)
    bad = []
    for pl in plugs:
        if not used[pl['name']]:
            bad.append({'plug': pl['name'], 'problem': 'fills no hole: move it into its hole, or remove it'})
        if sticks[pl['name']]:
            bad.append({'plug': pl['name'], 'problem': 'sticks out past the model by %.1f mm² over all views: '
                        'make it the size of its hole, so it hides no gap beside it'
                        % (sticks[pl['name']] * px * px)})
    return {'px_mm': round(px, 4), 'slot_mm': round(2 * r * px, 3), 'min_mm2': round(min_px * px * px, 3),
            'parts': names, 'passes': [p['name'] for p in passes], 'views': len(views()),
            'plugs': [{'name': p['name'], 'why': p['why']} for p in plugs],
            'holes': places, 'bad_plugs': bad}


def plane_points(rows, cols, u0, v1, px, right, up, most=RIM_POINTS):
    if len(rows) > most:
        pick = np.linspace(0, len(rows) - 1, most).astype(int)
        rows, cols = rows[pick], cols[pick]
    return (u0 + (cols + 0.5) * px)[:, None] * right + (v1 - (rows + 0.5) * px)[:, None] * up


def group(holes, near, overlap=0.0):
    """Patches from many views that show one hole become one place, with every view that sees it. Two
    patches are one hole when their rims, as points on the model, come within near of each other: the rim of
    a window seen from the front, the same window's inner sides seen at an angle, its back seen from behind.
    A hole deeper than near shows its front rim and its back rim far apart, so patches seen from opposite
    sides are one hole too when they cover the same place, within overlap."""
    from scipy.spatial import cKDTree
    n = len(holes)
    root = list(range(n))
    trees = [cKDTree(h['rim']) for h in holes]
    lo = [h['rim'].min(0) - near for h in holes]
    hi = [h['rim'].max(0) + near for h in holes]
    # The places patches cover, for those seen from opposite sides: a box first, a tree only when boxes meet.
    flat = {i: (h['plane'].min(0) - overlap, h['plane'].max(0) + overlap) for i, h in enumerate(holes)
            if 'd' in h and len(h.get('plane', ())) > 0}
    flat_trees = {}

    def covers(i, j):
        (li, hi_), (lj, hj) = flat[i], flat[j]
        if (li > hj).any() or (lj > hi_).any():
            return False
        if i not in flat_trees:
            flat_trees[i] = cKDTree(holes[i]['plane'])
        return flat_trees[i].query(holes[j]['plane'], distance_upper_bound=overlap + 1e-9)[0].min() <= overlap

    def find(i):
        while root[i] != i:
            root[i] = root[root[i]]
            i = root[i]
        return i
    for i in range(n):
        for j in range(i + 1, n):
            if find(i) == find(j):
                continue
            if i in flat and j in flat and holes[i]['d'] @ holes[j]['d'] < -0.999 and covers(i, j):
                root[find(i)] = find(j)
                continue
            if (lo[i] > hi[j]).any() or (lo[j] > hi[i]).any():
                continue
            if trees[i].query(holes[j]['rim'], distance_upper_bound=near)[0].min() <= near:
                root[find(i)] = find(j)
    groups = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(holes[i])
    places = []
    for g in groups.values():
        g.sort(key=lambda h: -h['mm2'])
        at = np.median(np.concatenate([h['rim'] for h in g]), axis=0)
        parts = []
        for h in g:
            parts += [q for q in h['parts'] if q not in parts]
        seen = []
        for h in g:
            v = '%s %s' % (h['pass'], h['view']) if h['pass'] != 'all' else h['view']
            if v not in seen:
                seen.append(v)
        places.append({'at': [round(float(c), 1) for c in at], 'parts': parts, 'mm2': g[0]['mm2'],
                       'across_mm': g[0]['across_mm'], 'kind': g[0]['kind'], 'seen_from': seen})
    places.sort(key=lambda p: -p['mm2'])
    return places


def picture(folder, pname, vname, cover, plugged, left, found, px):
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        raise HoleError('--pictures needs pillow: run it as  %s%s ...' % (LIBS, os.path.abspath(__file__)))
    os.makedirs(folder, exist_ok=True)
    img = np.full(cover.shape + (3,), 255, np.uint8)
    img[cover] = (150, 150, 150)
    img[plugged & ~cover] = (110, 150, 200)
    img[left] = (220, 30, 30)
    im = Image.fromarray(img)
    dr = ImageDraw.Draw(im)
    for f in found:
        y, x = f['px']
        r = int(f['across_mm'] / px / 2) + 8
        dr.ellipse([x - r, y - r, x + r, y + r], outline=(220, 30, 30), width=2)
    safe = re.sub(r'[^A-Za-z0-9_-]+', '_', pname)
    im.save(os.path.join(folder, 'holes_%s_%s.png' % (safe, vname)))


def text(res):
    lines = ['%d place%s with a hole, %d view%s per pass, %s px; plugs: %d'
             % (len(res['holes']), '' if len(res['holes']) == 1 else 's', res['views'], '' if res['views'] == 1 else 's',
                '%g mm' % res['px_mm'], len(res['plugs']))]
    if res['holes']:
        lines.append('(a view is named for where it looks from: front from -y, right from +x, above from +z)')
    for h in res['holes']:
        lines.append('HOLE at x %g, y %g, z %g, %s, by %s: %g mm², %g mm across; seen from %s'
                     % (h['at'][0], h['at'][1], h['at'][2], h['kind'], ', '.join(h['parts'][:3]),
                        h['mm2'], h['across_mm'], ', '.join(h['seen_from'][:6])
                        + (' and %d more' % (len(h['seen_from']) - 6) if len(h['seen_from']) > 6 else '')))
    for b in res['bad_plugs']:
        lines.append('PLUG %s %s' % (b['plug'], b['problem']))
    if not res['holes'] and not res['bad_plugs']:
        lines.append('no hole to see through, from any of the views')
    return '\n'.join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('stls', nargs='+', help='STL files or folders of them')
    ap.add_argument('--plugs', help='holes.json: parts to hide, passes and the plugs of meant holes')
    ap.add_argument('--hide', action='append', default=[], help='a part left out, by name or pattern; repeat')
    ap.add_argument('--px', type=float, help='mm per px (default: %d px across the model)' % LONG)
    ap.add_argument('--slot', type=float, help='widest slot at the edge that counts, mm (default %d px)' % (2 * ((SLOT_PX + 1) // 2)))
    ap.add_argument('--min', type=float, dest='min_area', help='smallest hole that counts, mm² (default %d px)' % MIN_PX)
    ap.add_argument('--pictures', help='folder for a picture of each view that has a hole')
    ap.add_argument('--json', help='write the result here too')
    a = ap.parse_args(argv)
    try:
        for v, what in ((a.px, '--px'), (a.slot, '--slot'), (a.min_area, '--min')):
            if v is not None and not (math.isfinite(v) and v > 0):
                raise HoleError('%s must be a number above 0' % what)
        hide, passes, plugs = read_plugs(a.plugs)
        res = run(stl_files(a.stls), hide=list(hide) + a.hide, passes=passes, plugs=plugs, px=a.px,
                  slot=a.slot, min_area=a.min_area, pictures=a.pictures)
    except HoleError as e:
        print('holes.py: %s' % e, file=sys.stderr)
        return 2
    print(text(res))
    if a.json:
        with open(a.json, 'w', encoding='utf-8') as f:
            json.dump(res, f, indent=1)
    return 1 if res['holes'] or res['bad_plugs'] else 0


if __name__ == '__main__':
    sys.exit(main())
