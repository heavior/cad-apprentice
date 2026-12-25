"""Traces a real object's shape from square-on photos into tables of numbers, and checks them against the
photos (rules DESIGN-32 and DESIGN-36). For the research skill's "Trace the shape".

  uv run --no-project --with numpy --with pillow --with scipy python3 <kit>/tools/trace.py COMMAND RESEARCH_DIR [...]

RESEARCH_DIR holds references/ (the photos) and trace/config.json (below). Everything is written to
RESEARCH_DIR/trace/, which gets a .gitignore for its pictures (they hold the photos).

  trace RESEARCH_DIR            masks the object in the side and plan photos (trace/mask_*.png), traces the
                                outlines and writes trace/trace.json, all in mm. Prints what it bridged.
  tables RESEARCH_DIR [OUT]     turns trace.json into the smooth tables a model reads, OUT defaults to
                                trace/shape.scad (FUS and one table for each outline and edge in the config)
  check RESEARCH_DIR [SCAD]     draws the tables back over each photo: trace/check_side.png, check_plan.png
  model RESEARCH_DIR DESIGN.scad [-D name=value ...]
                                renders the design in the same two views and scale and lays it over the
                                photos: cyan = the model, red = the photo's object the model misses,
                                yellow = the model's edge. Writes trace/model_side.png and model_plan.png
                                and prints how much of the object each view covers (IoU).
  fit RESEARCH_DIR [PHOTO ...] [--project DIR]
                                finds each photo's camera from the model's silhouette, starting from the camera
                                by eye in RESEARCH_DIR/cameras.json, and writes its fit and method there (fitted,
                                rough or by_eye) and trace/fit_<photo>.png (cyan = the model, red = what it
                                misses). With no PHOTO, every photo with a camera by eye. The model is the STLs
                                of DIR/view.json, DIR the research's parent unless named. Needs only "mask" (or
                                a photo's own) in trace/config.json, not the side and plan. A photo with
                                "inside" or "points" is fitted from its marked points instead (green = where
                                the photo has each point, cyan = where the camera puts it).
  grid RESEARCH_DIR PHOTO       draws a labelled grid of 100 px squares over the photo, trace/grid_<photo>.png,
                                to read a marked point's px off.
  match RESEARCH_DIR [PHOTO ...] [--part P] [--all] [--crop PHOTO X0 Y0 X1 Y1]
                                draws the model (the research's parent folder's) from each photo's camera and
                                in its pose (cameras.json): the match, RESEARCH_DIR/renders/match/<photo>.png
                                and .json, and for the check
                                trace/pair_<photo>.png (the photo and the match side by side) and
                                trace/over_<photo>.png (the match at 50% over the photo). With no PHOTO, the
                                photos whose match is missing or stale; --all, every one; --part, only that
                                part's photos (stale ones, or all of them with --all): the feature's test, while
                                the part is built. Run with no --part when the work is done: the full test
                                (rule DESIGN-41). A camera by eye with az and el and no fit looks at the middle of
                                the model from by_eye's "distance" (mm), or from 2.4 times the model's size, as
                                fit starts. A pose the view STLs can't show is built into out/poses/ there; a
                                pose key at its default is the key left out.
                                --crop writes trace/pair_<photo>_crop.png, the same box of the photo and its
                                match, for a detail too small in the pair. Needs OpenSCAD. When a photo has a
                                check, a redraw whose picture changed, or a new camera or pose, starts a new
                                check that carries the differences not fixed, and the picture it was checked on
                                is kept as renders/match/<photo>.before.png, to judge the new one against: better,
                                worse or only different; one whose picture didn't change keeps the check,
                                carried over (D8).
  verdict RESEARCH_DIR PHOTO --passed | --difference "WHAT" [--again N] [--part P] | --fixed N
          model|camera|pose|decision "HOW" | --settled N "WHY" | --settled new "WHAT" [--part P] | --open N "WHY"
          [--confidence N "WHY"]
                                records what the agent saw in the photo's pair, in its "check" in cameras.json
                                (earlier checks in "past"), and keeps the picture checked as
                                renders/match/<photo>.checked.png. --part names the part a difference is in, so
                                it holds back only that part; --settled new records one that isn't an
                                inconsistency, settled at once. Refuses a record that says more than
                                happened: a pass on a stale match or with a difference neither fixed nor
                                settled, a fix to the model with no changed picture since, to the camera or the
                                pose with none changed, a third fix of one that came back twice. Fixing or
                                settling the last difference doesn't pass the photo: look again, then --passed.
                                --confidence, with a record or alone, says how sure the check is, 0 to 1, and
                                why (a small or blurred photo, a part hidden, a steep angle); the page shows it
                                under the pair. A new check starts with none.
  verdict RESEARCH_DIR PHOTO    says where the photo stands: its check, match and pose, and each difference
                                since it last passed.
  verdict RESEARCH_DIR --part P  says whether the part is done (every photo of it passed on this model), or
                                what is left and why. A difference that names another part doesn't hold it back.

trace/config.json (pixel numbers are the photo's; the side photo's nose and tail, the plan photo's nose and
tail, and the real length between them are the scale):
  {"length_mm": 9590,
   "side": {"photo": "S02-04.jpg", "nose_px": 316, "end_px": 1125, "ground_y": 605,
            "mask": {"hue": [236, 16], "min_sat": 70, "min_val": 18, "min_blob": 3000},
            "clear": [[290, 0, 445, 481]]},
   "plan": {"photo": "S02-03.jpg", "nose_px": 372, "end_px": 806, "centre_y": 404, "mask": {...}},
   "bridge": {"side_top": [[795, 840]], "side_bottom": [[330, 445]], "plan": [[512, 566]]},
   "hand": {"side_top": [[316, 535], [325, 529]]},
   "stations": {"step_mm": 80},
   "outlines": [{"name": "WING", "view": "plan", "rows": [55, 200, 6], "x_range": [590, 740]},
                {"name": "FIN", "view": "side", "rows": [287, 153, -6], "x_range": [880, 1100]}],
   "edges": [{"name": "STRAKE", "x_range": [505, 640], "step": 5}],
   "tables": {"step_mm": 60, "smooth": 2, "widest_fraction": 0.5, "roundness": [2.0, 2.0],
              "straighten": {"FIN": [1, 2]}}}

  mask: hue (0-255, lo > hi wraps, so [236, 16] is red) with a minimum saturation and value; or "png":
        "hand_mask.png" (a black and white picture the size of the photo, made by hand where colour
        fails). min_blob drops specks smaller than that many pixels. clear: rectangles [x0, y0, x1, y1]
        that are not the object (a stand, a person), taken out of the mask.
  bridge: pixel ranges [x0, x1] where the line isn't the body's skin (an antenna, a wheel, an open door):
        a straight line from one end to the other.
  A notch in an outline is real only where the background shows through it. A shadow line inside the
        body is not an edge: a notch that follows one is the mask's mistake, fixed in the mask (a hand
        "png", "hand" points or a bridge), never kept (rule DESIGN-32).
  hand: points [x px, y px] read by eye where the mask fails, for the side's top line; they replace the
        trace between the first and last x. Name each in shape.md.
  outlines: wings, fins, tails. rows: [from, to, step] distances in photo pixels from the centreline (plan;
        both sides averaged) or up from the ground (side); x_range: the pixels to look in. Each row is
        [distance mm, leading edge x mm, trailing edge x mm].
  edges: a plan line by column, [x mm, half width mm], for a strake, a sponson or a bulge.
  tables.straighten: outline name -> [rows to keep curved at the start, at the end]; the rest become a
        straight line (an edge that is straight in the photos but wobbles a pixel or two in the trace).
For fit, "mask" at the top is the object's colour in every photo, and "photos" gives a photo its own:
  {"mask": {"hue": [236, 16], "min_sat": 70, "min_val": 18},
   "photos": {"S03-01-front34.jpg": {"clear": [[440, 305, 640, 427]]}}}
Exit 0 done, 2 a Python library is missing, the config is wrong, or fit, match or verdict refused a photo.
"""
import argparse, contextlib, datetime, hashlib, json, os, re, shutil, subprocess, sys, tempfile
try:
    import fcntl
except ImportError:                  # Windows: no lock, as before
    fcntl = None

sys.dont_write_bytecode = True
LIBS = 'uv run --no-project --with numpy --with pillow --with scipy python3'
try:
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    from scipy import ndimage
    import photo_camera, photo_match, research_page
except ImportError as e:
    sys.exit('trace.py needs numpy, pillow and scipy (%s). Run it as:\n  %s %s ...' % (e, LIBS, sys.argv[0]))

TRACE = 'trace'
VIEWS = ('side', 'plan')


class ConfigError(Exception):
    pass


def load_config(research):
    path = os.path.join(research, TRACE, 'config.json')
    try:
        with open(path, encoding='utf-8') as f:
            c = json.load(f)
    except (OSError, ValueError) as e:
        raise ConfigError('%s: %s' % (path, e))
    for v, keys in (('side', ('photo', 'nose_px', 'end_px', 'ground_y')), ('plan', ('photo', 'nose_px', 'end_px', 'centre_y'))):
        if not isinstance(c.get(v), dict) or any(k not in c[v] for k in keys):
            raise ConfigError('config.json needs "%s": {%s}' % (v, ', '.join(keys)))
        if not photo_match.bare_name(c[v]['photo']):
            raise ConfigError('config.json\'s %s photo is a file name in references/, not %r' % (v, c[v]['photo']))
    if not c.get('length_mm'):
        raise ConfigError('config.json needs "length_mm", the real length between the nose and tail pixels')
    return c


def out_path(research, name):
    """research/trace/<name>, with its .gitignore: the pictures hold the photos (other people's work).
    Refused when trace/ links out of the research folder (photo_match.trace_path)."""
    try:
        return photo_match.trace_path(research, name)
    except photo_match.MatchError as e:
        raise ConfigError(str(e))


def scales(c):
    """mm per pixel of each view: the same real length between the nose and tail pixels."""
    return {v: c['length_mm'] / (c[v]['end_px'] - c[v]['nose_px']) for v in VIEWS}


# ---- the masks ------------------------------------------------------------------------------------------

def make_mask(research, entry, long=None):
    """The object's pixels in a photo: entry is {"photo", "mask", "clear"} (a view of the config, or a photo's
    entry from load_photos()). With long, the photo is first made that many pixels on its long side, and the
    clear boxes and min_blob with it."""
    cfg = entry.get('mask', {})
    if cfg.get('png'):
        path = cfg['png'] if os.path.isabs(cfg['png']) else os.path.join(research, TRACE, cfg['png'])
        im = Image.open(path).convert('L')
    else:
        im = photo_camera.open_photo(os.path.join(research, 'references', entry['photo']))
    k = long / max(im.size) if long else 1
    if long:
        im = im.resize((max(1, round(im.size[0] * k)), max(1, round(im.size[1] * k))), Image.BILINEAR)
    if cfg.get('png'):
        m = np.asarray(im) > 127
    else:
        h, s, v = [np.asarray(ch, dtype=float) for ch in im.convert('HSV').split()]
        lo, hi = cfg.get('hue', [0, 255])
        hue = (h >= lo) & (h <= hi) if lo <= hi else (h >= lo) | (h <= hi)
        m = hue & (s > cfg.get('min_sat', 70)) & (v > cfg.get('min_val', 18))
        m = ndimage.binary_opening(m, iterations=1)
        m = ndimage.binary_closing(m, iterations=2)
    for x0, y0, x1, y1 in entry.get('clear', []):
        m[int(y0 * k):int(y1 * k), int(x0 * k):int(x1 * k)] = False
    lab, n = ndimage.label(m)
    if n:
        sizes = ndimage.sum(m, lab, range(1, n + 1))
        keep = sizes >= cfg.get('min_blob', 3000) * k * k
        if not keep.any():
            keep = sizes == sizes.max()            # nothing big enough: the biggest piece
        m = np.isin(lab, np.nonzero(keep)[0] + 1)
    return ndimage.binary_fill_holes(m)


def save_mask(research, view, m):
    Image.fromarray((m * 255).astype('uint8')).save(out_path(research, 'mask_%s.png' % view))


def load_mask(research, view):
    p = os.path.join(research, TRACE, 'mask_%s.png' % view)
    if not os.path.exists(p):
        raise ConfigError('no %s: run the trace command first' % p)
    return np.asarray(Image.open(p).convert('L')) > 127


# ---- tracing --------------------------------------------------------------------------------------------

def bridge(a, ranges):
    """A straight line across each pixel range [x0, x1] of the column array a."""
    a = a.copy()
    for x0, x1 in ranges:
        x0, x1 = int(x0), int(x1)
        a[x0:x1 + 1] = np.interp(np.arange(x0, x1 + 1), [x0, x1], [a[x0], a[x1]])
    return a


def fill_gaps(a, lo, hi):
    """Columns lo..hi with no value (NaN) get a straight line between their neighbours; returns the array
    and the pixel ranges it filled."""
    a = a.copy()
    cols = np.arange(lo, hi + 1)
    bad = np.isnan(a[lo:hi + 1])
    filled = []
    if bad.any() and not bad.all():
        a[lo:hi + 1] = np.interp(cols, cols[~bad], a[lo:hi + 1][~bad])
        start = None
        for x, b in zip(cols, bad):
            if b and start is None:
                start = x
            if not b and start is not None:
                filled.append([int(start), int(x - 1)]); start = None
        if start is not None:
            filled.append([int(start), int(hi)])
    return a, filled


def smooth(a, sigma):
    return ndimage.gaussian_filter1d(a, sigma, mode='nearest') if sigma else a


def trace_side(c, m, notes):
    s = c['side']
    n = m.shape[1]
    top = np.full(n, np.nan); bot = np.full(n, np.nan)
    for x in range(s['nose_px'], min(s['end_px'], n - 1) + 1):
        ys = np.nonzero(m[:, x])[0]
        if len(ys):
            top[x], bot[x] = ys.min(), min(ys.max(), s['ground_y'])
    top, gaps_t = fill_gaps(top, s['nose_px'], s['end_px'])
    bot, gaps_b = fill_gaps(bot, s['nose_px'], s['end_px'])
    for name, g in (('side_top', gaps_t), ('side_bottom', gaps_b)):
        if g:
            notes.append('%s: no object pixels at photo x %s; a straight line was drawn across' % (name, g))
    br = c.get('bridge', {})
    top = bridge(top, br.get('side_top', []))
    bot = bridge(bot, br.get('side_bottom', []))
    hand = c.get('hand', {}).get('side_top')
    if hand:
        hx, hy = zip(*sorted(hand))
        x0, x1 = int(hx[0]), int(hx[-1])
        top[x0:x1 + 1] = np.interp(np.arange(x0, x1 + 1), hx, hy)
        notes.append('side_top: read by hand between photo x %d and %d' % (x0, x1))
    sg = c.get('smooth_px', 2)
    lo, hi = s['nose_px'], s['end_px']
    top[lo:hi + 1] = smooth(top[lo:hi + 1], sg); bot[lo:hi + 1] = smooth(bot[lo:hi + 1], sg)
    return top, bot


def trace_plan(c, m, notes):
    p = c['plan']
    cy = p['centre_y']
    n = m.shape[1]
    half = np.full(n, np.nan)
    for x in range(p['nose_px'], min(p['end_px'], n - 1) + 1):
        col = m[:, x]
        if not col[cy]:
            continue
        a = b = cy
        while a > 0 and col[a - 1]:
            a -= 1
        while b < len(col) - 1 and col[b + 1]:
            b += 1
        half[x] = (b - a) / 2
    raw = half.copy()
    half, gaps = fill_gaps(half, p['nose_px'], p['end_px'])
    if gaps:
        notes.append('plan: the centreline is outside the object at photo x %s; a straight line was drawn across' % gaps)
    half = bridge(half, c.get('bridge', {}).get('plan', []))
    sg = c.get('smooth_px', 2)
    lo, hi = p['nose_px'], p['end_px']
    half[lo:hi + 1] = smooth(half[lo:hi + 1], sg)
    return half, raw


def stations(c):
    st = c.get('stations', {})
    step, close = st.get('step_mm', 80), st.get('close_step_mm', 40)
    until = st.get('close_until_mm', 400)
    L = c['length_mm']
    xs = list(np.arange(0, until, close)) + list(np.arange(until, L, step)) + [L]
    return [float(x) for x in xs]


def scan_rows(mask, y, x0, x1):
    xs = np.nonzero(mask[y, x0:x1 + 1])[0] + x0
    return (int(xs.min()), int(xs.max())) if len(xs) > 2 else None


def trace_outline(c, spec, masks, ks, kp):
    a, b, step = spec['rows']
    x0, x1 = spec['x_range']
    rows = []
    if spec['view'] == 'plan':
        p, m = c['plan'], masks['plan']
        for d in range(a, b, step):
            up, dn = scan_rows(m, p['centre_y'] - d, x0, x1), scan_rows(m, p['centre_y'] + d, x0, x1)
            if up and dn:
                rows.append([round(d * kp), round(((up[0] + dn[0]) / 2 - p['nose_px']) * kp),
                             round(((up[1] + dn[1]) / 2 - p['nose_px']) * kp)])
            elif up or dn:
                q = up or dn
                rows.append([round(d * kp), round((q[0] - p['nose_px']) * kp), round((q[1] - p['nose_px']) * kp), 'one'])
    else:
        s, m = c['side'], masks['side']
        for d in range(a, b, step):
            q = scan_rows(m, s['ground_y'] - d, x0, x1)
            if q:
                rows.append([round(d * ks), round((q[0] - s['nose_px']) * ks), round((q[1] - s['nose_px']) * ks)])
    return rows


def command_trace(research):
    c = load_config(research)
    ks, kp = scales(c)['side'], scales(c)['plan']
    masks = {v: make_mask(research, c[v]) for v in VIEWS}
    for v in VIEWS:
        save_mask(research, v, masks[v])
        print('%s: %d object pixels (trace/mask_%s.png: look at it, it is the whole trace\'s ground)' % (v, masks[v].sum(), v))
    notes = []
    top, bot = trace_side(c, masks['side'], notes)
    half, raw = trace_plan(c, masks['plan'], notes)
    s, p = c['side'], c['plan']
    rows = []
    for X in stations(c):
        i = int(round(min(s['nose_px'] + X / ks, s['end_px'])))
        j = int(round(min(p['nose_px'] + X / kp, p['end_px'])))
        rows.append([round(X), round((s['ground_y'] - top[i]) * ks), round((s['ground_y'] - bot[i]) * ks), round(half[j] * kp)])
    out = {'length_mm': c['length_mm'], 'mm_per_px': {'side': ks, 'plan': kp}, 'stations': rows,
           'outlines': {}, 'edges': {}, 'notes': notes}
    for spec in c.get('outlines', []):
        out['outlines'][spec['name']] = trace_outline(c, spec, masks, ks, kp)
    for spec in c.get('edges', []):
        x0, x1 = spec['x_range']
        out['edges'][spec['name']] = [[round((x - p['nose_px']) * kp), round(raw[x] * kp)] for x in range(x0, x1, spec.get('step', 5))
                                      if not np.isnan(raw[x])]
    with open(out_path(research, 'trace.json'), 'w', encoding='utf-8') as f:
        json.dump(out, f)
    for n in notes:
        print('note:', n)
    print('wrote trace/trace.json: %d stations, outlines %s, edges %s' % (len(rows), list(out['outlines']), list(out['edges'])))


# ---- the tables -----------------------------------------------------------------------------------------

def gauss(a, s):
    return ndimage.gaussian_filter1d(np.asarray(a, float), s, mode='nearest') if s else np.asarray(a, float)


def straighten(rows, keep_lo, keep_hi):
    a = np.array([r[:3] for r in rows], float)
    mid = slice(keep_lo, len(a) - keep_hi)
    if len(a[mid]) >= 3:
        for col in (1, 2):
            k = np.polyfit(a[mid, 0], a[mid, col], 1)
            a[mid, col] = np.polyval(k, a[mid, 0])
    return [[int(r[0]), round(r[1]), round(r[2])] for r in a]


def command_tables(research, out=None):
    c = load_config(research)
    with open(out_path(research, 'trace.json'), encoding='utf-8') as f:
        T = json.load(f)
    t = c.get('tables', {})
    step, sg, frac = t.get('step_mm', 60), t.get('smooth', 2), t.get('widest_fraction', 0.5)
    up, dn = t.get('roundness', [2.0, 2.0])
    st = np.array(T['stations'], float)
    X = np.arange(0, T['length_mm'] + 1, float(step))
    top, bot, W = (gauss(np.interp(X, st[:, 0], st[:, k]), sg) for k in (1, 2, 3))
    top = np.maximum(top, bot + 2)
    W[0] = max(W[0], 1)
    zw = bot + frac * (top - bot)
    fus = [[int(x), round(a), round(b), round(w), round(z), up, dn] for x, a, b, w, z in zip(X, top, bot, W, zw)]
    lines = ['// Generated by tools/trace.py from the photo outlines (trace/trace.json). Fix the trace or config.json, not this file.',
             '// FUS rows: [x from the nose, top z, bottom z, half width, z of the widest line, roundness above it, roundness below it]',
             '// (superellipse exponents: 2 = an ellipse, higher = squarer), mm, every %g mm.' % step,
             'FUS = ' + json.dumps(fus).replace('],', '],\n  ') + ';']
    for spec in c.get('outlines', []):
        rows = T['outlines'][spec['name']]
        keep = t.get('straighten', {}).get(spec['name'])
        if keep and all(len(r) == 3 for r in rows):
            rows = straighten(rows, *keep)
        what = 'both sides averaged' if spec['view'] == 'plan' else 'side'
        lines.append('// %s rows: [%s, leading edge x, trailing edge x] (%s; in the order traced).' %
                     (spec['name'], 'y from the centreline' if spec['view'] == 'plan' else 'z above the ground', what))
        lines.append('%s = %s;' % (spec['name'], json.dumps([r[:3] for r in rows]).replace('],', '],\n  ')))
    for spec in c.get('edges', []):
        lines.append('// %s rows: [x, half width of the edge] (plan).' % spec['name'])
        lines.append('%s = %s;' % (spec['name'], json.dumps(T['edges'][spec['name']])))
    path = out or out_path(research, 'shape.scad')
    with open(path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    print('wrote %s: %d FUS rows' % (path, len(fus)))


def read_table(text, name):
    m = re.search(r'^%s = (\[.*?\]);' % re.escape(name), text, re.S | re.M)
    if not m:
        raise ConfigError('no table %s in the tables file' % name)
    return json.loads(m.group(1))


# ---- the checks -----------------------------------------------------------------------------------------

def command_check(research, scad=None):
    c = load_config(research)
    ks, kp = scales(c)['side'], scales(c)['plan']
    with open(scad or os.path.join(research, TRACE, 'shape.scad'), encoding='utf-8') as f:
        text = f.read()
    s, p = c['side'], c['plan']
    S = lambda x, z: (s['nose_px'] + x / ks, s['ground_y'] - z / ks)
    P = lambda x, y: (p['nose_px'] + x / kp, p['centre_y'] + y / kp)
    fus = read_table(text, 'FUS')
    im = photo_camera.open_photo(os.path.join(research, 'references', s['photo'])); d = ImageDraw.Draw(im)
    d.line([S(r[0], r[1]) for r in fus], fill='yellow', width=2)
    d.line([S(r[0], r[2]) for r in fus], fill='yellow', width=2)
    d.line([S(r[0], r[4]) for r in fus], fill='cyan', width=1)
    for spec in c.get('outlines', []):
        if spec['view'] == 'side':
            rows = read_table(text, spec['name'])
            d.line([S(r[1], r[0]) for r in rows], fill='magenta', width=2)
            d.line([S(r[2], r[0]) for r in rows], fill='magenta', width=2)
    im.save(out_path(research, 'check_side.png'))
    im = photo_camera.open_photo(os.path.join(research, 'references', p['photo'])); d = ImageDraw.Draw(im)
    for sign in (-1, 1):
        d.line([P(r[0], sign * r[3]) for r in fus], fill='yellow', width=2)
        for spec in c.get('edges', []):
            d.line([P(r[0], sign * r[1]) for r in read_table(text, spec['name'])], fill='lime', width=2)
        for spec in c.get('outlines', []):
            if spec['view'] == 'plan':
                rows = read_table(text, spec['name'])
                d.line([P(r[1], sign * r[0]) for r in rows] + [P(r[2], sign * r[0]) for r in rows[::-1]], fill='magenta', width=2)
    im.save(out_path(research, 'check_plan.png'))
    print('wrote trace/check_side.png and trace/check_plan.png: look at every line against the photo')


def openscad_binary():
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'openscad', 'tools'))
    try:
        import scad
        return scad.binary()
    except Exception:
        return os.environ.get('OPENSCAD') or 'openscad'
    finally:
        sys.path.pop(0)


def render_view(binary, scad, cam, defines, folder):
    png = os.path.join(folder, 'render.png')
    cmd = [binary, '--backend=manifold', '--render', '-o', png, '--imgsize=2400,1400', '--projection=o',
           '--viewall', '--autocenter', '--camera=' + cam] + sum([['-D', a] for a in defines], []) + [scad]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode or not os.path.exists(png):
        raise ConfigError('OpenSCAD failed:\n' + r.stderr[-800:])
    a = np.asarray(Image.open(png).convert('RGB')).astype(int)
    m = np.abs(a - a[0, 0]).sum(2) > 20
    return a, ndimage.binary_opening(m, iterations=1)


def place(photo_mask, photo, a, m, x0, x1, ybase=None, ymid=None):
    """The render scaled so its extent spans x0..x1 of the photo, set on the ground line or the centreline;
    returns the overlay picture and the IoU of the model with the photo's object."""
    ys, xs = np.nonzero(m)
    k = (x1 - x0) / (xs.max() - xs.min())
    W, H = photo.size
    size = (max(1, round(a.shape[1] * k)), max(1, round(a.shape[0] * k)))
    mm = np.asarray(Image.fromarray(np.uint8(m * 255)).resize(size, Image.NEAREST)) > 0
    ox = round(x0 - xs.min() * k)
    oy = round(ybase - ys.max() * k) if ybase is not None else round(ymid - (ys.min() + ys.max()) / 2 * k)
    mk = np.zeros((H, W), bool)
    sx0, sy0, dx0, dy0 = max(0, -ox), max(0, -oy), max(0, ox), max(0, oy)
    w, h = min(W - dx0, mm.shape[1] - sx0), min(H - dy0, mm.shape[0] - sy0)
    if w > 0 and h > 0:
        mk[dy0:dy0 + h, dx0:dx0 + w] = mm[sy0:sy0 + h, sx0:sx0 + w]
    base = np.asarray(photo.convert('RGB')).astype(float)
    out = base.copy()
    out[mk] = 0.55 * base[mk] + 0.45 * np.array([0, 230, 230])
    missed = photo_mask & ~mk
    out[missed] = 0.5 * base[missed] + 0.5 * np.array([255, 0, 0])
    out[mk & ~ndimage.binary_erosion(mk, iterations=1)] = [255, 255, 0]
    return Image.fromarray(np.uint8(out)), photo_camera.iou(mk, photo_mask)


def command_model(research, scad, defines):
    c = load_config(research)
    s, p = c['side'], c['plan']
    binary = openscad_binary()
    with tempfile.TemporaryDirectory() as tmp:
        a, m = render_view(binary, scad, '0,0,0,90,0,0,1', defines, tmp)
        photo = photo_camera.open_photo(os.path.join(research, 'references', s['photo']))
        img, iou = place(load_mask(research, 'side'), photo, a, m, s['nose_px'], s['end_px'], ybase=s['ground_y'])
        img.save(out_path(research, 'model_side.png'))
        print('side: the model covers %.0f%% of the photo\'s object and the photo\'s (IoU)' % (iou * 100))
        a, m = render_view(binary, scad, '0,0,0,180,0,0,1', defines, tmp)       # from below, as the plan photo
        photo = photo_camera.open_photo(os.path.join(research, 'references', p['photo']))
        img, iou = place(load_mask(research, 'plan'), photo, a, m, p['nose_px'], p['end_px'], ymid=p['centre_y'])
        img.save(out_path(research, 'model_plan.png'))
        print('plan: IoU %.0f%%' % (iou * 100))
    print('wrote trace/model_side.png and trace/model_plan.png: cyan = model, red = what the model misses')


# ---- the photos' cameras (fit) ----------------------------------------------------------------------------

NO_MASK = 'no colour mask: write `mask` in trace/config.json (the research skill, § The model beside the photos)'


def load_photos(research):
    """trace/config.json's "mask" (the research's default) and "photos" ({file: {"mask", "clear"}}), and
    nothing else: a research needn't have traced a side and a plan to fit its cameras."""
    path = os.path.join(research, TRACE, 'config.json')
    if not os.path.exists(path):
        return None, {}
    try:
        with open(path, encoding='utf-8') as f:
            c = json.load(f)
    except (OSError, ValueError) as e:
        raise ConfigError('%s: %s' % (path, e))
    photos = c.get('photos', {})
    if not isinstance(photos, dict) or not all(isinstance(v, dict) for v in photos.values()):
        raise ConfigError('%s: "photos" must be {photo file: {"mask": {...}, "clear": [...]}}' % path)
    return c.get('mask'), photos


def photo_entry(research, photo, default, photos):
    """make_mask()'s entry for a photo: its own mask and clear boxes, or the default mask. None: no mask."""
    own = photos.get(photo, {})
    mask = own.get('mask', default)
    return {'photo': photo, 'mask': mask, 'clear': own.get('clear', [])} if mask else None


def load_cameras(research):
    """cameras.json, its names checked: each a photo's file name in references/ (never a folder or a path, so
    nothing is drawn or written outside the research), and no two that differ only in their extension (or in
    upper and lower case), since a photo's match files go by its name without the extension."""
    try:
        cams = research_page.load_cameras(research)
    except ValueError as e:
        raise ConfigError(str(e))
    seen = {}
    for name in cams:
        if not photo_match.bare_name(name):
            raise ConfigError('cameras.json: %r isn\'t a photo\'s file name in references/ (a name with no folder, '
                              'not starting with a dot): give the file name alone' % (name,))
        other = seen.setdefault(photo_match.stem_key(name), name)
        if other != name:
            raise ConfigError('cameras.json: %s and %s have the same name but for the extension, so their matches '
                              'would be the same files: rename one of the photos, and its entry' % (other, name))
    return cams


def save_cameras(research, cams):
    """cameras.json, through a new file beside it renamed into place, so a stopped run, or two at once, never
    leave half a file. Call it inside locked(), with cameras.json loaded inside the same lock."""
    path = os.path.join(research, research_page.CAMERAS)

    def write(tmp):
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(cams, f, indent=2, ensure_ascii=False, allow_nan=False)
            f.write('\n')
    photo_match.write_atomic(path, write)


@contextlib.contextmanager
def locked(research):
    """Holds the research's cameras.json for one load, change and save: another trace.py run waits its turn, so
    neither saves over what the other wrote. Never held twice at once: the second would wait forever."""
    fd = None
    if fcntl is not None:
        try:
            fd = os.open(research, os.O_RDONLY)
            fcntl.flock(fd, fcntl.LOCK_EX)
        except OSError:
            pass                    # a folder that can't be locked: go on without, as before
    try:
        yield
    finally:
        if fd is not None:
            os.close(fd)            # closing it lets the lock go


def update_entry(research, photo, change):
    """Loads cameras.json, calls change(entry) on the photo's entry as it is now and saves it when change
    returns something, all inside the lock, so a verdict or a fit written meanwhile stays. Returns what change
    returned; None when the photo has no entry now."""
    with locked(research):
        cams = load_cameras(research)
        entry = cams.get(photo)
        if entry is None:
            return None
        out = change(entry)
        if out:
            save_cameras(research, cams)
        return out


def read_research(research):
    """The research's photos (its pictures and cameras.json's entries) and its airframes (None: no list)."""
    try:
        with open(os.path.join(research, 'sources.md'), encoding='utf-8') as f:
            sources = research_page.parse(f.read())
        with open(os.path.join(research, 'spec.md'), encoding='utf-8') as f:
            spec = research_page.parse(f.read())
    except OSError:
        return [], None
    return research_page.photos_of(sources, spec), research_page.airframes(spec)


def why_skipped(entry, frames):
    """Why the fit leaves a photo, or None to fit it."""
    if entry.get('method') == 'drawing':
        return 'skipped: a drawing (its view is %s)' % entry.get('view', 'not named')
    if entry.get('method') == 'none':
        return 'skipped: nothing of the model in it'
    a = entry.get('airframe')
    if frames is not None and a is not None:
        if a not in frames:
            return 'skipped: airframe %s isn\'t in spec.md\'s ## Airframes' % a
        name, differs = frames[a]
        if differs not in ('', 'paint'):
            return 'skipped: another airframe, %s (%s)' % (name, differs)
    if not entry.get('by_eye'):
        return 'no camera by eye yet'
    return None


def bound_words(f, by_eye):
    """The fit's numbers on a bound in words: "distance on its near bound"."""
    bd = dict(zip(('az', 'el', 'roll', 'distance'), photo_camera.bounds(by_eye, f['geometry']['size'])))
    out = []
    for name in f['on_bound']:
        lo, hi = bd[name]
        if name == 'distance':
            out.append('distance on its %s bound' % ('near' if f[name] - lo < hi - f[name] else 'far'))
        else:
            out.append('%s on its bound' % name)
    return ', '.join(out)


def draw_fit(research, photo, points, f, mask):
    """trace/fit_<photo>.png: the photo with the fitted model over it, cyan the model, red what it misses."""
    x, y = photo_camera.project(points - f['look'], f['az'], f['el'], f['roll'], f['distance'])
    model = photo_camera.silhouette(x, y, f['scale'], f['x'], f['y'], mask.shape)
    im = photo_camera.open_photo(os.path.join(research, 'references', photo))
    grow = lambda m: np.asarray(Image.fromarray(np.uint8(m * 255)).resize(im.size, Image.NEAREST)) > 0
    model, missed = grow(model), grow(mask & ~model)
    base = np.asarray(im).astype(float)
    out = base.copy()
    out[model] = 0.55 * base[model] + 0.45 * np.array([0, 230, 230])
    out[missed] = 0.5 * base[missed] + 0.5 * np.array([255, 0, 0])
    Image.fromarray(np.uint8(out)).save(out_path(research, 'fit_%s.png' % os.path.splitext(photo)[0]))


def draw_points(research, photo, points, f):
    """trace/fit_<photo>.png for a fit from points: green where the photo has each point, cyan where the camera
    puts it, a line between."""
    im = photo_camera.open_photo(os.path.join(research, 'references', photo))
    d = ImageDraw.Draw(im)
    cam = photo_camera.camera(f, im.size)
    params = list(f['eye']) + [f['az'], f['el'], f['roll'], cam['lens'], f['x'] - (im.size[0] - 1) / 2,
                               f['y'] - (im.size[1] - 1) / 2]
    mm = np.array([p['mm'] for p in points], float)
    font = ImageFont.load_default(size=max(12, im.size[1] // 50))
    for p, (x, y) in zip(points, photo_camera.point_pixels(params, mm, im.size, True)):
        (gx, gy), r = p['px'], max(3, im.size[1] // 200)
        d.line([(gx, gy), (x, y)], fill='yellow', width=2)
        d.ellipse([gx - r, gy - r, gx + r, gy + r], outline='lime', width=2)
        d.ellipse([x - r, y - r, x + r, y + r], outline='cyan', width=2)
        d.text((gx + r + 2, gy + r), p.get('name', ''), fill='lime', font=font, stroke_width=2, stroke_fill='black')
    im.save(out_path(research, 'fit_%s.png' % os.path.splitext(photo)[0]))


def fit_from_points(research, photo, entry):
    """A photo's camera from its marked points (D23). Returns the line to print."""
    size = photo_camera.photo_size(os.path.join(research, 'references', photo))
    f = photo_camera.fit_points(entry.get('points') or [], entry.get('by_eye'), size=size, crop=bool(entry.get('crop')))
    entry['fit'], entry['method'] = f, photo_camera.method(f, entry.get('lens_kind'))
    draw_points(research, photo, entry['points'], f)
    bound = ', '.join('%s on its bound' % n for n in f['on_bound'])
    unsure = photo_camera.unsure_words(f)
    return '%s, error %.2f%% of the diagonal, lens %.1f degrees, %.1f s%s%s' % (
        entry['method'], f['error'], f['lens'], f['seconds'], ', ' + bound if bound else '',
        '; ' + unsure if unsure else '')


def command_grid(research, photo):
    """trace/grid_<photo>.png: the photo under a grid of 100 px squares, each line labelled with its px."""
    im = photo_camera.open_photo(os.path.join(research, 'references', photo))
    W, H = im.size
    d = ImageDraw.Draw(im)
    font = ImageFont.load_default(size=14)
    for x in range(0, W, 100):
        d.line([(x, 0), (x, H)], fill='yellow', width=1)
    for y in range(0, H, 100):
        d.line([(0, y), (W, y)], fill='yellow', width=1)
    for x in range(100, W, 100):
        for y in (2, H - 18):
            d.text((x + 3, y), str(x), fill='yellow', font=font, stroke_width=2, stroke_fill='black')
    for y in range(100, H, 100):
        for x in (3, W - 40):
            d.text((x, y + 2), str(y), fill='yellow', font=font, stroke_width=2, stroke_fill='black')
    name = 'grid_%s.png' % os.path.splitext(photo)[0]
    im.save(out_path(research, name))
    print('wrote trace/%s: read each point\'s px off it (x across, y down)' % name)


def command_fit(research, names, project=None):
    """Fits the cameras of the photos named, or of all with a camera by eye. Returns how many it refused."""
    project = project or os.path.join(research, '..')
    cams = load_cameras(research)
    default, photos = load_photos(research)
    pictures, frames = read_research(research)
    models, refused = {}, 0
    view = research_page.read_json(os.path.join(project, 'view.json')) or {}
    for photo in names or sorted(set(pictures) | set(cams)):
        entry = load_cameras(research).get(photo, {})      # as it is now: a verdict may have come in meanwhile
        try:
            line = fit_one(research, project, photo, entry, frames, default, photos, view, models)
        except photo_camera.FitError as e:
            line = 'refused: %s' % e
        except Exception as e:      # a hand-edited value fit can't read: this photo is refused, the rest go on
            line = 'refused: %s' % (str(e) or type(e).__name__)
        refused += line.startswith('refused')
        print('%s: %s' % (photo, line))
    return refused


FIT_FROM = ('by_eye', 'points', 'inside', 'crop', 'lens_kind', 'pose')     # what a fit is made from


def fit_one(research, project, photo, entry, frames, default, photos, view, models):
    """Fits one photo's camera and saves it into cameras.json as it is now. Returns the line to print."""
    why = why_skipped(entry, frames)
    if why is None and (entry.get('inside') or entry.get('points')):
        line = fit_from_points(research, photo, entry)
    else:
        if why is None and photo_entry(research, photo, default, photos) is None:
            why = 'refused: ' + NO_MASK
        if why:
            return why
        pose = entry.get('pose')
        key = json.dumps(photo_match.normal_pose(view, pose if isinstance(pose, dict) else {}), sort_keys=True)
        if key not in models:
            models[key] = photo_camera.sample(photo_camera.load_model(project, pose))
        mask = make_mask(research, photo_entry(research, photo, default, photos), photo_camera.LONG)
        f = photo_camera.fit(models[key], mask, entry['by_eye'])
        entry['fit'], entry['method'] = f, photo_camera.method(f, entry.get('lens_kind'))
        draw_fit(research, photo, models[key], f, mask)
        words = bound_words(f, entry['by_eye'])
        line = '%s, IoU %.2f, lens %.1f degrees, %.1f s%s' % (entry['method'], f['score'], f['lens'], f['seconds'],
                                                              ', ' + words if words else '')

    def save(now):
        if any(now.get(k) != entry.get(k) for k in FIT_FROM):
            return False
        now['fit'], now['method'] = entry['fit'], entry['method']
        return True
    if not update_entry(research, photo, save):
        return 'refused: its entry in cameras.json changed while it was fitted: run trace.py fit again'
    return line


def part_photos(research, pid):
    """The photos of a part in spec.md, as the page lists them: its refs, its close-ups, its features' refs."""
    try:
        with open(os.path.join(research, 'spec.md'), encoding='utf-8') as f:
            spec = research_page.parse(f.read())
    except OSError as e:
        raise ConfigError(str(e))
    parts = spec[1].get('Parts', {}).get('entries', [])
    feats = spec[1].get('Features', {}).get('entries', [])
    p = next((x for x in parts if x.get('id') == pid), None)
    if p is None:
        raise ConfigError('spec.md has no part %s' % pid)
    out = []
    for k, items in (('refs', [p]), ('closeup', [p]), ('refs', [x for x in feats if x.get('part') == pid])):
        for x in items:
            for f in research_page.as_list(x.get(k)):
                f = os.path.basename(f)
                if f.lower().endswith(research_page.IMAGES) and f not in out:
                    out.append(f)
    return out


def command_match(research, names, project=None, part=None, every=False, crop=None):
    """Draws the matches of the photos named, or of the stale ones (D24). Returns how many it refused."""
    import photo_match
    project = project or os.path.join(research, '..')
    if crop:
        try:
            box = [int(v) for v in crop[1:]]
            print(photo_match.crop(research, crop[0], box))
        except ValueError:
            raise ConfigError('--crop takes a photo and four whole numbers of its px, X0 Y0 X1 Y1')
        except photo_match.MatchError as e:
            print('%s: refused: %s' % (crop[0], e))
            return 1
        return 0
    try:
        if photo_match.openscad() is None:
            photo_match.no_openscad(research)
            print(photo_match.NO_OPENSCAD, file=sys.stderr)
            return 1
        photo_match.openscad_found(research)
    except photo_match.MatchError as e:
        print('refused: %s' % e)
        return 1
    cams = load_cameras(research)
    pictures, frames = read_research(research)
    order = list(names) or sorted(set(pictures) | set(cams))
    others = 0
    if part:
        mine = part_photos(research, part)
        if names:
            order = [f for f in mine if f in order] + [f for f in order if f not in mine]
        else:
            # the feature's test (rule DESIGN-41): only the part's photos, while the part is built
            others = len([f for f in order if f not in mine])
            order = [f for f in mine if f in order]
    refused = current = 0
    for photo in order:
        entry = load_cameras(research).get(photo)           # as it is now: a verdict may have come in meanwhile
        if entry is None:
            print('%s: skipped: no camera in cameras.json' % photo)
            continue
        if entry.get('method') != 'drawing':
            why = why_skipped(entry, frames)
            if why and why.startswith('skipped'):
                print('%s: %s' % (photo, why))
                continue
        if not names and not every:
            m = research_page.match_of(research, photo, entry)
            if m and not m['stale']:
                current += 1
                continue
        try:
            d = photo_match.match(research, photo, entry, project)
            now = {}

            def follow_now(e):
                now.update(entry=e)
                return follow(research, photo, e, d, project)
            did = update_entry(research, photo, follow_now)
        except Exception as e:      # MatchError, a file it can't read or a hand-edited value: the rest go on
            print('%s: refused: %s' % (photo, str(e) or type(e).__name__))
            refused += 1
            continue
        print('%s: %s, %.1f s%s, drawn%s' % (photo, photo_match.words(d['pose']), d['seconds'],
                                             ', the pose built in %.0f s' % d['built'] if d['built'] else '',
                                             followed_words(did, now.get('entry'), research, photo)))
    if current:
        print('%d more photo%s with a match that is up to date' % (current, '' if current == 1 else 's'))
    if others:
        print("%s's photos only: %d other%s not looked at. When the work is done, run match with no --part: "
              'the full test (rule DESIGN-41)' % (part, others, '' if others == 1 else 's'))
    clean_poses(project, load_cameras(research))
    return refused


def clean_poses(project, cams):
    """Removes the builds in out/poses/ that no photo's pose uses now (D22)."""
    import photo_match
    try:
        _, view = photo_match.view_entries(project)
    except photo_match.MatchError:
        return
    design = research_page.design_of(project)
    if design is None:
        return
    used = {research_page.pose_hash(design, photo_match.normal_pose(view, e['pose'])) for e in cams.values()
            if isinstance(e, dict) and isinstance(e.get('pose'), dict) and e.get('method') != 'none'
            and photo_match.needs_build(view, e['pose'])}
    gone = photo_match.clean_poses(project, used)
    if gone:
        print('removed %d pose build%s no photo uses now, from %s' % (gone, '' if gone == 1 else 's',
                                                                      os.path.join(project, photo_match.POSES)))


# ---------------------------------------------------------------- the verdict (D25)

CHECKED = '.checked.png'       # the match picture a check was made on, beside the match (D8)
BEFORE = '.before.png'         # the picture the check before was made on, once a changed redraw starts a new one
RESULTS = ('passed', 'differences', 'open')
KINDS = ('model', 'camera', 'pose', 'decision')


class Refused(Exception):
    """A verdict the tool won't record, with the reason."""


def now():
    return datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S')


def camera_hash(entry):
    """12 hex digits for a photo's camera: the keys of cameras.json a match is drawn from (D5), less the fit's
    time and seconds (photo_match.camera_keys)."""
    cam = photo_match.camera_keys(entry)
    return hashlib.sha1(json.dumps(cam, sort_keys=True).encode()).hexdigest()[:12]


def drawn_on(data):
    """What a check records of the match it stands for (data, the match's .json): its camera's hash, its pose,
    and the model's stamp (photo_match.model_stamp) when the match has one."""
    out = {'camera': camera_hash(data.get('camera') or {}),
           'pose': data.get('pose') if isinstance(data.get('pose'), dict) else {}}
    if isinstance(data.get('model'), str):
        out['model'] = data['model']
    return out


def pose_of(entry):
    return entry.get('pose') if isinstance(entry.get('pose'), dict) else {}


def same_pose(project, a, b):
    """D22: two poses are the same when they differ only in keys written at their defaults."""
    import photo_match
    view = research_page.read_json(os.path.join(project, 'view.json')) or {}
    return (photo_match.normal_pose(view, a if isinstance(a, dict) else {})
            == photo_match.normal_pose(view, b if isinstance(b, dict) else {}))


def match_base(research, photo):
    return os.path.join(research, 'renders', 'match', os.path.splitext(photo)[0])


def carry(check):
    """What a new check takes over from the one before (D25): every difference not fixed, with its number,
    when it was found and how often it came back; a settled one still settled, an open one still open."""
    return [{k: d[k] for k in ('n', 'what', 'part', 'found', 'again', 'settled', 'open') if k in d}
            for d in check.get('differences') or [] if isinstance(d, dict) and not d.get('fixed')]


def to_past(entry, check):
    """Puts a check at the end of past, which keeps every check since the photo last passed, and that pass."""
    past = [c for c in entry.get('past') or [] if isinstance(c, dict)] + [check]
    last = max((i for i, c in enumerate(past) if c.get('result') == 'passed'), default=0)
    entry['past'] = past[last:]


def follow(research, photo, entry, data, project=None):
    """D8, D25: brings a photo's check up to its match as drawn now (data, the match's .json). A redraw whose
    picture changed, by change() against the picture the check was made on, or a new camera or pose, starts a
    new check carrying the differences not fixed, and the old one goes to past; one whose picture didn't
    change keeps the check, carried over. A check with no record yet stands for the new drawing. Returns
    None (nothing to do), 'kept', 'new' or 'moved'."""
    import photo_match
    check, t = entry.get('check'), data.get('time')
    if not isinstance(check, dict) or not t or t in (check.get('render'), check.get('carried')):
        return None
    drawn = drawn_on(data)
    base = match_base(research, photo)
    if check.get('result') not in RESULTS:
        check.update(render=t, **drawn)
        check.pop('carried', None)
        return 'moved'
    if (check.get('camera') == drawn['camera']
            and same_pose(project or os.path.join(research, '..'), check.get('pose'), drawn['pose'])
            and os.path.isfile(base + CHECKED) and not os.path.islink(base + CHECKED)
            and photo_match.change(base + '.png', base + CHECKED) <= photo_match.TOLERANCE):
        check['carried'] = t
        return 'kept'
    to_past(entry, check)
    entry['check'] = dict(render=t, differences=carry(check), **drawn)
    # the picture the old check was made on is kept as BEFORE, so the agent can judge the new picture against
    # it: better, worse or only different. With none to keep (gone, or a link), an older BEFORE goes too: it
    # isn't the picture the last check was made on.
    if os.path.isfile(base + CHECKED) and not os.path.islink(base + CHECKED):
        os.replace(base + CHECKED, base + BEFORE)
    else:
        for p in (base + CHECKED, base + BEFORE):
            if os.path.lexists(p):
                os.remove(p)
    return 'new'


def followed_words(did, entry, research=None, photo=None):
    """What match did to the check, after "drawn"."""
    if did == 'kept':
        return ", the picture didn't change: the check is carried over"
    if did == 'new':
        ns = [d['n'] for d in entry['check']['differences'] if not d.get('settled')]
        out = ', a new check%s' % (' carrying difference%s %s' % ('' if len(ns) == 1 else 's', ', '.join(map(str, ns)))
                                   if ns else '')
        # follow() keeps BEFORE only when it has just moved the checked picture there
        if research and photo and os.path.isfile(match_base(research, photo) + BEFORE):
            old, new = (entry.get('past') or [{}])[-1], entry['check']
            what = ['camera'] if old.get('camera') != new.get('camera') else []
            if not same_pose(os.path.join(research, '..'), old.get('pose'), new.get('pose')):
                what.append('pose')
            out += ('; the %s changed: look at %s beside %s in the research, the one it was last checked on, and '
                    'the photo: better, worse or only different'
                    % (' and the '.join(what) or 'picture', 'the picture' if what else 'it',
                       '/'.join(('renders', 'match', os.path.basename(match_base(research, photo)) + BEFORE))))
        return out
    return ''


def other_airframe(photo, entry, frames):
    """D25's reason a photo isn't checked against this model, or None."""
    a = entry.get('airframe')
    if frames is None or a is None:
        return None
    if a not in frames:
        return "its airframe %s isn't in spec.md's ## Airframes" % a
    name, differs = frames[a]
    if differs in ('', 'paint'):
        return None
    name = name[0].lower() + name[1:] if name.startswith('The ') else name
    return '%s shows %s, %s: not checked against this model' % (os.path.splitext(photo)[0], a, name)


def numbered(checks, n):
    """The checks, oldest first, that hold difference n."""
    return [c for c in checks if any(isinstance(d, dict) and d.get('n') == n for d in c.get('differences') or [])]


def find(check, n):
    return next((d for d in check.get('differences') or [] if isinstance(d, dict) and d.get('n') == n), None)


def number(text, what):
    try:
        return int(text)
    except (TypeError, ValueError):
        raise Refused('%s takes the number of a difference, not "%s"' % (what, text))


def add_difference(check, past, what, t, again=0, part=None, settled=None):
    """A new difference in the check, numbered on from every difference since the photo last passed."""
    d = {'n': 1 + max([x.get('n') for c in past + [check] for x in c.get('differences') or []
                       if isinstance(x, dict) and isinstance(x.get('n'), int)] or [0]),
         'what': what, 'found': t, 'again': again}
    if part:
        d['part'] = part
    if settled:
        d['settled'] = settled
    check['differences'].append(d)
    return d


def part_note(research, photo, part):
    """Refused when spec.md has no such part; words to add when the photo isn't one of the part's."""
    try:
        photos = part_photos(research, part)
    except ConfigError as e:
        raise Refused(str(e))
    return '' if photo in photos else (
        "; %s isn't one of %s's photos in spec.md, so %s's verdict doesn't count it" % (photo, part, part))


LEFT_NONE = 'every difference is fixed or settled: record --passed once the pair shows nothing else'


def left_in(check, part=None):
    """The check's differences neither fixed nor settled; with part, only those of that part or of none."""
    return [d for d in check.get('differences') or [] if isinstance(d, dict) and not d.get('fixed')
            and not d.get('settled') and (part is None or d.get('part') in (None, part))]


def record(research, photo, entry, m, a):
    """Writes one verdict into the photo's check (D25), its match m (match_of()) followed already. Returns the
    words to print, None for the check's line. Refused: the reason."""
    import photo_match
    data = m['data']
    settle_new = bool(a.settled) and a.settled[0] == 'new'
    sure = confidence_of(getattr(a, 'confidence', None))
    alone = sure is not None and not (a.passed or a.difference is not None or a.fixed or a.settled or a.open)
    note = part_note(research, photo, a.part) if getattr(a, 'part', None) else ''
    if not isinstance(entry.get('check'), dict):
        entry['check'] = dict(render=data['time'], differences=[], **drawn_on(data))
    check = entry['check']
    check['differences'] = [d for d in check.get('differences') or [] if isinstance(d, dict)]
    first = check.get('result') not in RESULTS
    past = [c for c in entry.get('past') or [] if isinstance(c, dict)]
    t = now()
    if alone:
        if first:
            raise Refused('nothing checked yet to be sure of: record what the pair shows first')
        said = None
    elif a.passed:
        if m['stale']:
            raise Refused('its match is stale (the %s changed since it was drawn): run trace.py match, then look '
                          'again' % ' and the '.join(m.get('why') or ['model']))
        left = [d for d in check['differences'] if not d.get('fixed') and not d.get('settled')]
        if left:
            raise Refused('it can\'t pass: %s neither fixed nor settled' % '; '.join(
                'difference %s (%s) is' % (d.get('n'), d.get('what', '')) for d in left))
        check['result'] = 'passed'
        said = None
    elif a.difference is not None:
        if not a.difference.strip():
            raise Refused('--difference needs what differs')
        again, part = 0, a.part
        if a.again is not None:
            old = find(check, a.again) or next((find(c, a.again) for c in reversed(past) if find(c, a.again)), None)
            if old is None:
                raise Refused('no difference %d since it last passed' % a.again)
            if not old.get('fixed'):
                raise Refused('difference %d isn\'t fixed, so it can\'t have come back' % a.again)
            again = (old.get('again') or 0) + 1
            part = part or old.get('part')
        if check.get('result') == 'passed':
            # it passed on this picture: the pass stays in past, and the new difference starts a check of its own
            to_past(entry, check)
            check = dict({k: check[k] for k in ('render', 'carried', 'camera', 'pose', 'model') if k in check},
                         differences=carry(check))
            entry['check'], past, first = check, entry['past'], False
        d = add_difference(check, past, a.difference.strip(), t, again, part)
        said = 'difference %d recorded%s%s%s' % (
            d['n'], ' in %s' % part if part else '',
            ', again %d after difference %d was fixed' % (d['again'], a.again) if a.again is not None else '', note)
    elif settle_new:
        # something in the photo that isn't an inconsistency (a person in the seat): found and settled at once
        why = a.settled[1].strip()
        if not why:
            raise Refused('--settled new needs what it is')
        d = add_difference(check, past, why, t, part=a.part, settled=why)
        said = 'difference %d recorded and settled%s: %s%s' % (d['n'], ' in %s' % a.part if a.part else '', why, note)
        if check.get('result') != 'passed' and not left_in(check):
            said += '; ' + LEFT_NONE
    else:
        (opt, n, why) = (('fixed', a.fixed[0], a.fixed[2]) if a.fixed else
                         ('settled', a.settled[0], a.settled[1]) if a.settled else ('open', a.open[0], a.open[1]))
        n = number(n, '--' + opt)
        if not why.strip():
            raise Refused('--%s needs %s' % (opt, 'how it was fixed' if opt == 'fixed' else 'a why'))
        d = find(check, n)
        if d is None:
            raise Refused('no difference %d in its current check' % n)
        if d.get('fixed'):
            raise Refused('difference %d is fixed already (%s)' % (n, d['fixed']))
        if opt == 'fixed':
            kind = a.fixed[1]
            if kind not in KINDS:
                raise Refused('--fixed takes model, camera, pose or decision, not "%s"' % kind)
            if d.get('settled'):
                raise Refused('difference %d is settled (%s): record what is left as a new --difference' % (n, d['settled']))
            if (d.get('again') or 0) >= 2 and not (kind == 'decision' and d.get('open')):
                # the cap: what comes back after two fixes goes to the person, and only his answer fixes it
                raise Refused('it came back after two fixes: ask the person (--open %d)' % n)
            where = (numbered(past, n) + [check])[0]        # the check it was found in
            # a fix in the model: a check since, of a match drawn from another model (its stamp; a check from
            # before matches had one asks only for a check since)
            if kind == 'model' and (where is check or ('model' in where and where['model'] == check.get('model'))):
                raise Refused('the match wasn\'t drawn again from a changed model, with a changed picture, since '
                              'difference %d was found: change the model, run trace.py match, then look again' % n)
            if kind == 'camera' and where.get('camera') == camera_hash(entry):
                raise Refused('the camera hasn\'t changed since difference %d was found' % n)
            if kind == 'pose' and same_pose(os.path.join(research, '..'), where.get('pose'), pose_of(entry)):
                raise Refused('the pose hasn\'t changed since difference %d was found' % n)
            d.update(fixed=kind, how=why.strip(), fixed_at=t)
            said = 'difference %d fixed (%s)' % (n, kind)
        elif opt == 'settled':
            d['settled'] = why.strip()
            said = 'difference %d settled: %s' % (n, d['settled'])
        else:
            d.pop('settled', None)
            d['open'] = why.strip()
            said = 'difference %d open, to ask the person: %s' % (n, d['open'])
        if 'open' in d and opt != 'open':
            d['asked'] = d.pop('open')
        if opt != 'open' and check.get('result') != 'passed' and not left_in(check):
            said += '; ' + LEFT_NONE
    if alone:
        pass
    elif any(d.get('open') for d in check['differences']):
        check['result'] = 'open'
    elif not a.passed and not (check.get('result') == 'passed' and a.settled):
        check['result'] = 'differences'
    if sure is not None:
        check['confidence'] = {'n': sure[0], 'why': sure[1]}
        if said is not None:
            said += '; confidence %g: %s' % sure
    check['time'] = t
    base = match_base(research, photo)
    if first or not os.path.isfile(base + CHECKED):
        # the picture this check was made on, for D8's compare when the match is drawn again
        photo_match.match_folder(research)        # refused when renders/match links out of the research
        photo_match.write_atomic(base + CHECKED, lambda tmp: shutil.copyfile(base + '.png', tmp))
    return said


def confidence_of(given):
    """--confidence N WHY as (N, WHY), N from 0 to 1; None when not given. Refused: the reason."""
    if given is None:
        return None
    try:
        n = float(given[0])
    except ValueError:
        raise Refused('--confidence takes a number from 0 to 1, not "%s"' % given[0])
    if not 0 <= n <= 1:
        raise Refused('--confidence takes a number from 0 to 1, not %s' % given[0])
    if not given[1].strip():
        raise Refused('--confidence needs why: what makes the check more or less sure')
    return round(n, 2), given[1].strip()


def command_verdict(research, photo, a):
    """Records a verdict on a photo's pair (D25). Returns 0, or 2 when it was refused."""
    photo = os.path.basename(photo)
    _, frames = read_research(research)
    with locked(research):          # a match or a fit saving meanwhile waits, and this verdict isn't lost
        code, said, entry = record_verdict(research, photo, a, frames)
    if code:
        return code
    if said is None:
        said = check_words(entry, research_page.match_of(research, photo, entry), frames, no_openscad(research))
    print('%s: %s' % (photo, said))
    return 0


def record_verdict(research, photo, a, frames):
    """command_verdict's load, record and save, inside the lock: (0, the words, the entry), or (2, …) refused."""
    cams = load_cameras(research)
    entry, followed = cams.get(photo), None
    try:
        if entry is None:
            raise Refused('no camera in cameras.json')
        if entry.get('method') == 'none':
            raise Refused('nothing of the model in it (%s), so nothing to check' % (entry.get('why') or 'no why given'))
        why = other_airframe(photo, entry, frames)
        if why:
            raise Refused(why)
        m = research_page.match_of(research, photo, entry)
        if m is None:
            raise Refused('no match yet: run trace.py match first')
        if not m['data'].get('time'):
            raise Refused('its match has no time: draw it again with trace.py match')
        # a match drawn again some other way than trace.py match: the check follows it first
        followed = follow(research, photo, entry, m['data'])
        said = record(research, photo, entry, m, a)
    except Refused as e:
        if followed:
            save_cameras(research, cams)
        print('%s: refused: %s' % (photo, e))
        return 2, None, entry
    save_cameras(research, cams)
    return 0, said, entry


def sentence(text):
    text = text.strip()
    return text[:1].upper() + text[1:] + ('' if text.endswith(('.', '!', '?')) else '.')


def current(entry, m):
    """The photo's check, when it has a record and stands for the match as drawn now; else None."""
    c = entry.get('check') if entry else None
    if isinstance(c, dict) and c.get('result') in RESULTS and m is not None and research_page.check_current(c, m):
        return c
    return None


def check_words(entry, m, frames, gone):
    """The check's line as the research page gives it, but for a check with nothing left that isn't passed
    yet, which the page shows as not checked: that one waits for --passed."""
    c = current(entry, m)
    if c is not None and c.get('result') != 'passed' and not left_in(c):
        return sentence(LEFT_NONE)
    return research_page.check_line(entry, m, frames, False, gone)[0]


def difference_words(d):
    """One difference as a sentence: its number, part, what, and where it stands."""
    if d.get('fixed'):
        state = 'fixed (%s): %s' % (d['fixed'], d.get('how', ''))
    elif d.get('settled'):
        state = 'settled: %s' % d['settled']
    elif d.get('open'):
        state = 'open, to ask the person: %s' % d['open']
    else:
        state = 'found, not fixed yet'
    out = 'Difference %s%s, %s: %s' % (d.get('n'), ' (%s)' % d['part'] if d.get('part') else '', d.get('what', ''),
                                       state.rstrip('.'))
    if d.get('asked'):
        out += '; the person was asked: %s' % d['asked'].rstrip('.')
    if d.get('again'):
        out += '; it came back %s after a fix' % {1: 'once', 2: 'twice'}.get(d['again'], '%s times' % d['again'])
    return out + '.'


def command_state(research, photo):
    """Prints where a photo stands: its check, its match and pose, and each difference since it last passed."""
    cams = load_cameras(research)
    _, frames = read_research(research)
    entry = cams.get(photo)
    if entry is None:
        print('%s: no camera in cameras.json yet' % photo)
        return 0
    m = research_page.match_of(research, photo, entry)
    print('%s: %s' % (photo, check_words(entry, m, frames, no_openscad(research))))
    if entry.get('method') == 'none':
        return 0
    if m is None:
        print('  No match yet: run trace.py match.')
    else:
        print('  Match drawn %s%s.' % (str(m['data'].get('time') or '?').replace('T', ' ')[:19],
                                      ', stale: the %s changed' % ' and the '.join(m['why']) if m['stale'] else ''))
    print('  ' + research_page.pose_line(entry))
    if isinstance(entry.get('check'), dict):
        for d in research_page.since_pass(entry):
            print('  ' + difference_words(d))
    return 0


def no_openscad(research):
    import photo_match
    return os.path.isfile(os.path.join(research, 'renders', 'match', photo_match.NO_OPENSCAD_FILE))


def passed_now(entry, m):
    """D25: the photo has a check that passed and isn't old (of the match as drawn now)."""
    c = entry.get('check')
    return (isinstance(c, dict) and c.get('result') == 'passed' and m is not None and not m['stale'] and m['checked']
            and m['data'].get('time') in (c.get('render'), c.get('carried')) and not left_in(c))


def command_part(research, pid):
    """D25's done: a part is done when every photo of it that isn't `none` or another airframe has a check that
    passed and isn't old. Prints that, or what is left and why."""
    photos = part_photos(research, pid)
    cams = load_cameras(research)
    _, frames = read_research(research)
    gone = no_openscad(research)
    left, counted, passed, ask = [], 0, 0, 0
    for photo in photos:
        entry = cams.get(photo)
        if entry is not None and (entry.get('method') == 'none' or other_airframe(photo, entry, frames)):
            continue
        counted += 1
        if entry is None:
            left.append((photo, 'no camera in cameras.json yet'))
            continue
        m = research_page.match_of(research, photo, entry)
        if passed_now(entry, m):
            passed += 1
            continue
        check = current(entry, m)
        if m is not None and m['stale']:
            why = 'its match is stale (the %s changed): run trace.py match' % ' and the '.join(m.get('why') or ['model'])
        elif check is not None and check.get('result') != 'passed':
            mine = left_in(check, pid)
            if not mine and left_in(check):
                passed += 1                 # what is left there is another part's
                continue
            ask += sum(1 for d in mine if d.get('open'))
            why = ' '.join(difference_words(d) for d in mine) or sentence(LEFT_NONE)
        else:
            why = research_page.check_line(entry, m, frames, False, gone)[0]
        left.append((photo, why))
    if not counted:
        print('%s: no photo of it to check against' % pid)
    elif not left:
        print('%s: done, every photo of it passed on this model (%d)' % (pid, counted))
    else:
        ask = ', %s to ask the person about' % research_page.plural(ask, 'difference') if ask else ''
        print('%s: not done, %d of %d photos passed%s; left:' % (pid, passed, counted, ask))
        for photo, why in left:
            print('  %s: %s' % (photo, why))
    return 0


def photo_names(research, names):
    """The photos the person named, as files in references/: a name without its extension, or with a
    folder in front, is the one photo it can only mean. A name that fits none, or several, stops with
    the photos there are, so a typo is never a silent "skipped"."""
    ref = os.path.join(research, 'references')
    have = sorted(f for f in os.listdir(ref) if not f.startswith('.')) if os.path.isdir(ref) else []
    cams = set(load_cameras(research))
    out = []
    for name in names:
        if name in have or name in cams:
            out.append(name)
            continue
        base = os.path.basename(name)
        hits = [f for f in have if f == base or os.path.splitext(f)[0] == base]
        if len(hits) == 1:
            out.append(hits[0])
        elif hits:
            raise ConfigError('%s could be %s: give the whole name' % (name, ' or '.join(hits)))
        else:
            raise ConfigError('no photo called %s in %s%s' % (
                name, ref, (': the photos are ' + ', '.join(have[:12]) + (', …' if len(have) > 12 else '')) if have else ''))
    return out


def main():
    ap = argparse.ArgumentParser(description=' '.join(__doc__.split('\n\n')[0].split()))
    ap.add_argument('command', choices=('trace', 'tables', 'check', 'model', 'fit', 'grid', 'match', 'verdict'))
    ap.add_argument('research')
    ap.add_argument('rest', nargs='*', help='tables: OUT.scad; check: tables file; model: DESIGN.scad; fit, match: photos; '
                                            'grid, verdict: a photo')
    ap.add_argument('-D', action='append', default=[], metavar='name=value', help='model: passed to OpenSCAD')
    ap.add_argument('--project', help='fit: the folder with view.json, if not the research\'s parent (match always '
                                      'draws the model of the research\'s parent)')
    ap.add_argument('--part', help='match: only this part\'s photos; verdict: whether the part is done, or with '
                                   '--difference or --settled new, the part the difference is in')
    ap.add_argument('--all', action='store_true', help='match: every photo, not only the stale ones')
    ap.add_argument('--crop', nargs=5, metavar=('PHOTO', 'X0', 'Y0', 'X1', 'Y1'),
                    help='match: the same box of the photo and its match, side by side')
    v = ap.add_mutually_exclusive_group()
    v.add_argument('--passed', action='store_true', help='verdict: the pair shows no difference left')
    v.add_argument('--difference', metavar='WHAT', help='verdict: one inconsistency between the photo and the match')
    v.add_argument('--fixed', nargs=3, metavar=('N', 'KIND', 'HOW'),
                   help='verdict: difference N fixed in the model, camera, pose, or by the person\'s decision')
    v.add_argument('--settled', nargs=2, metavar=('N', 'WHY'),
                   help='verdict: difference N isn\'t an inconsistency; N new records one that is settled at once')
    v.add_argument('--open', nargs=2, metavar=('N', 'WHY'), help='verdict: difference N is to ask the person about')
    ap.add_argument('--again', type=int, metavar='N', help='verdict, with --difference: it came back after N was fixed')
    ap.add_argument('--confidence', nargs=2, metavar=('N', 'WHY'),
                    help='verdict: how sure the check is, 0 to 1, and why; with a record or alone')
    a = ap.parse_args()
    # an option the command doesn't read is refused, never silently left out
    for name, given, used_by in (('--crop', a.crop, ('match',)), ('--all', a.all, ('match',)),
                                 ('--part', a.part, ('match', 'verdict')), ('-D', a.D, ('model',)),
                                 ('--project', a.project, ('fit', 'match')),
                                 *(('--' + k, getattr(a, k) is not None and getattr(a, k) is not False, ('verdict',))
                                   for k in ('passed', 'difference', 'fixed', 'settled', 'open', 'again', 'confidence'))):
        if given and a.command not in used_by:
            ap.error('%s goes with %s only, not %s' % (name, ' or '.join(used_by), a.command))
    if a.command == 'match' and a.project and (os.path.realpath(a.project)
                                               != os.path.realpath(os.path.join(a.research, '..'))):
        # the checks read the model from the research's parent (D8): a match of another model would be stale
        ap.error('match draws the model of the folder the research is in, %s: --project can\'t name another'
                 % os.path.realpath(os.path.join(a.research, '..')))
    try:
        if a.command == 'trace':
            command_trace(a.research)
        elif a.command == 'tables':
            command_tables(a.research, *a.rest[:1])
        elif a.command == 'check':
            command_check(a.research, *a.rest[:1])
        elif a.command == 'fit':
            return 2 if command_fit(a.research, photo_names(a.research, a.rest), a.project) else 0
        elif a.command == 'match':
            crop = [photo_names(a.research, a.crop[:1])[0]] + a.crop[1:] if a.crop else None
            return 2 if command_match(a.research, photo_names(a.research, a.rest), a.project, a.part, a.all, crop) else 0
        elif a.command == 'verdict':
            if a.again is not None and a.difference is None:
                ap.error('--again goes with --difference')
            records = a.passed or any(x is not None for x in (a.difference, a.fixed, a.settled, a.open, a.confidence))
            if not a.rest and a.part:
                if records:
                    ap.error('a record needs a photo: verdict RESEARCH_DIR PHOTO --passed (or another record); '
                             '--part P with no photo only says whether the part is done')
                return command_part(a.research, a.part)
            if len(a.rest) != 1:
                ap.error('verdict needs a photo, with one of --passed, --difference, --fixed, --settled, --open '
                         'or none to see where it stands; or --part P')
            if a.part and a.difference is None and not (a.settled and a.settled[0] == 'new'):
                ap.error('--part goes with --difference or --settled new, or alone for the part\'s verdict')
            if not records:
                return command_state(a.research, photo_names(a.research, a.rest)[0])
            return command_verdict(a.research, photo_names(a.research, a.rest)[0], a)
        elif a.command == 'grid':
            if len(a.rest) != 1:
                ap.error('grid needs one photo, a file in RESEARCH_DIR/references')
            command_grid(a.research, photo_names(a.research, a.rest)[0])
        else:
            if not a.rest:
                ap.error('model needs the design file')
            command_model(a.research, a.rest[0], a.D)
    except (ConfigError, OSError, KeyError) as e:
        print('trace.py: %s' % e, file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
