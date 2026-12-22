"""The camera a photo was taken with, found from the model's outline or from points marked on the photo (R20, D6,
D7 and D23). trace.py fit uses it.

The model is a cloud of points on its STLs. A camera draws them as a silhouette, and the fit moves the camera
until the silhouette covers the photo's object best (IoU). It starts from the camera the agent set by eye and
stays near it, since an outline can't tell a near-symmetric object from its mirror image.

The model's frame: forward is -y, left +x, up +z. az turns the camera around the object, 0 in front (looking
along +y), 90 on its left side; el is the camera's height in degrees; roll turns the picture. A lens is
the picture's angle top to bottom in degrees (not across, and not a focal length in mm).
Needs numpy and scipy.
"""
import datetime, json, os, re, sys, time

import numpy as np
from scipy import ndimage, optimize
from research_page import twin_name

LONG = 240           # px on the long side of the masks the fit compares
POINTS = 200000      # points on the model, spread by area
# D6's bounds: how far each angle may move from the camera by eye, and the camera's distance in object sizes
# (the old fill angle's 60 to 5 degrees).
TURN = {'az': 40, 'el': 25, 'roll': 20}
DISTANCE = (1.37, 11.9)
# A number this close to its bound is "on its bound": 2 degrees for an angle, 3% for the distance.
NEAR_DEG, NEAR_SHARE = 2, 0.03
# IoU for each method: fitted from 0.80 with nothing on a bound, rough from 0.60, below that by_eye.
FITTED, ROUGH = 0.80, 0.60
# Nelder-Mead: at most this many silhouettes, then one restart of at most this many.
TRIES, RESTART = 500, 300
# An outline this few px across (on the mask's LONG side) is too small to fix a camera: crop the photo or mark
# points.
SMALLEST = 24
# A lens outside these degrees is no camera's: the fit is by_eye.
LENS_REAL = (2, 120)


class FitError(Exception):
    pass


# --- The model -------------------------------------------------------------------------------------------

def model_files(project):
    """[(stl path, part)] for the STLs view.json lists, less those hidden or see-through in view.json
    or view-style.json. A group's mark passes to the parts under it, as the viewer lays them."""
    view = read_json(os.path.join(project, 'view.json'))
    style = read_json(os.path.join(project, 'view-style.json')) if os.path.exists(
        os.path.join(project, 'view-style.json')) else {}
    out = []

    def walk(parts, prefix, off, top):
        own, taken = {p['name'] for p in parts}, set()
        for p in parts:
            name = twin_name(p['name'], own, taken)
            path = '%s / %s' % (prefix, name) if prefix else name
            s = style.get(path, {})
            gone = off or any(p.get(k) or s.get(k) for k in ('hidden', 'see_through'))
            part = top if top is not None else None if p.get('group') else p['name']   # a group of parts is none
            if 'children' in p:
                walk(p['children'], path, gone, part)
            elif p.get('stl') and not gone:
                out.append((os.path.join(project, p['stl']), part))

    walk(view.get('parts', []), '', False, None)
    return out, view


def load_model(project, pose=None):
    """The model's triangles, an (n, 3, 3) array in mm. A design with joints has its STLs at the zero pose:
    each moving part is placed at the pose's values, or at the drivers' own values when pose is None."""
    files, view = model_files(project)
    if not files:
        raise FitError('%s lists no STL that shows' % os.path.join(project, 'view.json'))
    table = view if view.get('moving') else None
    tris = []
    for path, part in files:
        t = read_stl(path)
        m = part_pose(table, part, pose) if table else None
        if m is not None:
            m = np.array(m, float)
            t = t @ m[:3, :3].T + m[:3, 3]
        tris.append(t)
    return np.concatenate(tris)


def part_pose(table, part, pose):
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'openscad', 'tools'))
    try:
        import scad_parts
    finally:
        sys.path.pop(0)
    return scad_parts.part_pose(table, part, pose)


def read_json(path):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except ValueError as e:
        raise FitError('%s is not valid JSON: %s' % (path, e))


def read_stl(path):
    """The triangles of a binary or text STL, an (n, 3, 3) array."""
    if not os.path.exists(path):
        raise FitError('%s is missing: view.json lists it' % path)
    with open(path, 'rb') as f:
        data = f.read()
    if len(data) >= 84:
        n = int.from_bytes(data[80:84], 'little')
        if len(data) == 84 + 50 * n:
            rec = np.dtype([('normal', '<f4', 3), ('v', '<f4', 9), ('attr', '<u2')])
            return np.frombuffer(data, rec, n, 84)['v'].astype(float).reshape(-1, 3, 3)
    v = re.findall(rb'vertex\s+(\S+)\s+(\S+)\s+(\S+)', data)
    return np.array(v).astype(float).reshape(-1, 3, 3)


def sample(tris, n=POINTS, seed=1):
    """n points on the triangles, spread by area, the same ones for the same seed."""
    rng = np.random.default_rng(seed)
    area = np.linalg.norm(np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]), axis=1)
    t = tris[rng.choice(len(tris), n, p=area / area.sum())]
    s, r = np.sqrt(rng.random(n)), rng.random(n)
    return (1 - s)[:, None] * t[:, 0] + (s * (1 - r))[:, None] * t[:, 1] + (s * r)[:, None] * t[:, 2]


# --- The photo ------------------------------------------------------------------------------------------
# A phone keeps its photos as the sensor took them and says in EXIF which way is up. A browser shows them turned
# upright, so every px the agent reads off a photo is upright: the tools read them the same way.

def open_photo(path):
    """The photo at path as an RGB picture, turned upright by its EXIF orientation."""
    from PIL import Image, ImageOps
    with Image.open(path) as im:
        return ImageOps.exif_transpose(im).convert('RGB')


def photo_size(path):
    """The photo's (W, H) px upright, by its EXIF orientation, without reading its pixels."""
    from PIL import Image
    with Image.open(path) as im:
        W, H = im.size
        turned = im.getexif().get(0x0112) in (5, 6, 7, 8)     # 90 or 270 degrees: the sides swap
    return (H, W) if turned else (W, H)


def angle(v):
    """True for an angle or a length: a plain number, not true/false, not NaN or infinite."""
    return isinstance(v, (int, float)) and not isinstance(v, bool) and bool(np.isfinite(v))


def triple(v):
    return isinstance(v, (list, tuple)) and len(v) == 3 and all(angle(x) for x in v)


# --- The camera ------------------------------------------------------------------------------------------

def axes(az, el, roll):
    """The camera's right, up and back (toward the camera) in the model's frame."""
    az, el, roll = np.radians([az, el, roll])
    back = np.array([np.sin(az) * np.cos(el), -np.cos(az) * np.cos(el), np.sin(el)])
    right = np.cross([0, 0, 1.0], back)
    right /= np.linalg.norm(right) + 1e-12
    up = np.cross(back, right)
    c, s = np.cos(roll), np.sin(roll)
    return right * c + up * s, -right * s + up * c, back


def project(points, az, el, roll, distance):
    """Picture coordinates (x right, y down), in mm at the object's centre, of points around the object's
    centre seen from a pinhole camera that distance away and looking at it."""
    r, u, b = axes(az, el, roll)
    k = distance / (distance - points @ b)
    return points @ r * k, -(points @ u) * k


def silhouette(x, y, scale, ox, oy, shape):
    """The filled outline of projected points: each point to a pixel (scale px per mm, the centre at ox, oy),
    gaps closed, holes filled."""
    H, W = shape
    px, py = np.round(x * scale + ox).astype(int), np.round(y * scale + oy).astype(int)
    ok = (px >= 0) & (px < W) & (py >= 0) & (py < H)
    m = np.zeros(shape, bool)
    m[py[ok], px[ok]] = True
    return ndimage.binary_fill_holes(ndimage.binary_closing(m, iterations=2))


def iou(a, b):
    """How much two masks share: the overlap over the union, 0 to 1."""
    union = (a | b).sum()
    return (a & b).sum() / union if union else 0.0


def placed(x, y, mask, grow, dx, dy):
    """Scale and centre that set the projection's box on the mask's box, then grown by e**grow about the
    box's centre and moved by dx, dy px."""
    ys, xs = np.nonzero(mask)
    s0 = np.ptp(xs) / (np.ptp(x) + 1e-9)
    cx, cy = (x.min() + x.max()) / 2, (y.min() + y.max()) / 2
    s = s0 * np.exp(grow)
    return s, (xs.min() + xs.max()) / 2 - cx * s + dx, (ys.min() + ys.max()) / 2 - cy * s + dy


# --- The fit ---------------------------------------------------------------------------------------------

def bounds(by_eye, size):
    az, el, roll = by_eye['az'], by_eye['el'], by_eye.get('roll', 0)
    return [(az - TURN['az'], az + TURN['az']), (max(el - TURN['el'], -89), min(el + TURN['el'], 89)),
            (roll - TURN['roll'], roll + TURN['roll']), (DISTANCE[0] * size, DISTANCE[1] * size),
            (None, None), (None, None), (None, None)]


def fit(points, mask, by_eye):
    """The camera whose silhouette of the points covers the mask best, from the camera by eye
    ({"az", "el", "roll"}) and within D6's bounds of it. Returns the fit as cameras.json keeps it."""
    if not isinstance(by_eye, dict) or not all(angle(by_eye.get(k, 0)) for k in ('az', 'el', 'roll')) \
            or 'az' not in by_eye or 'el' not in by_eye:
        raise FitError('a fit from the outline needs by_eye\'s az and el (and roll if any) in degrees; a camera '
                       'by eye with an eye and a look is fitted from marked points ("points")')
    if not mask.any():
        raise FitError('the photo\'s mask has nothing in it: no pixel has the object\'s colour')
    ys, xs = np.nonzero(mask)
    across = max(np.ptp(xs), np.ptp(ys)) + 1
    if across < SMALLEST:
        raise FitError('the object is %d px across in the mask (%d on its long side), too small for its outline '
                       'to fix a camera: crop the photo to the object (crop in cameras.json) or mark points'
                       % (across, max(mask.shape)))
    t0 = time.time()
    lo, hi = points.min(0), points.max(0)
    centre, size = (lo + hi) / 2, float((hi - lo).max())
    P = points - centre
    bd = bounds(by_eye, size)
    low = [b[0] if b[0] is not None else -np.inf for b in bd]
    high = [b[1] if b[1] is not None else np.inf for b in bd]
    count = [0]

    def miss(p):
        count[0] += 1
        x, y = project(P, *p[:4])
        return 1 - iou(silhouette(x, y, *placed(x, y, mask, *p[4:]), mask.shape), mask)

    def run(start, steps, most):
        simplex = np.clip(np.array(start, float) + np.vstack([np.zeros(7), np.diag(steps)]), low, high)
        return optimize.minimize(miss, start, method='Nelder-Mead', bounds=bd,
                                 options={'xatol': 0.3, 'fatol': 1e-4, 'maxfev': most, 'initial_simplex': simplex})

    # the distance starts where the old fill angle of 30 degrees put it
    start = [by_eye['az'], by_eye['el'], by_eye.get('roll', 0), 2.366 * size, 0, 0, 0]
    r = run(start, [12, 8, 6, -0.66 * size, 0.1, 6, 6], TRIES)
    r2 = run(r.x, [6, 4, 3, 0.5 * size, 0.08, 4, 4], RESTART)
    best = r2 if r2.fun < r.fun else r
    az, el, roll, distance, grow, dx, dy = (float(v) for v in best.x)
    x, y = project(P, az, el, roll, distance)
    scale, ox, oy = placed(x, y, mask, grow, dx, dy)
    right, up, back = axes(az, el, roll)
    eye = centre + back * distance
    out = {'az': round(az, 2), 'el': round(el, 2), 'roll': round(roll, 2), 'distance': round(distance, 1),
           'x': round(float(ox), 2), 'y': round(float(oy), 2), 'scale': round(float(scale), 6),
           'eye': [round(float(v), 1) for v in eye], 'look': [round(float(v), 1) for v in centre],
           'by': 'silhouette', 'score': round(1 - float(best.fun), 4), 'error': None,
           'on_bound': on_bound(best.x, bd), 'seconds': round(time.time() - t0, 1),
           'time': datetime.datetime.now().strftime('%Y-%m-%dT%H:%M'),
           'geometry': {'size': round(size, 1), 'points': len(points), 'mask': [mask.shape[1], mask.shape[0]],
                        'silhouettes': count[0]}}
    cam = camera(out, out['geometry']['mask'])
    out['lens'], out['centre'] = cam['lens'], cam['centre']
    return out


def on_bound(values, bd):
    """The names of the numbers within 2 degrees (an angle) or 3% (the distance) of their bounds."""
    out = []
    for name, v, (lo, hi) in zip(('az', 'el', 'roll', 'distance'), values, bd):
        near = NEAR_SHARE * v if name == 'distance' else NEAR_DEG
        if v - lo <= near or hi - v <= near:
            out.append(name)
    return out


def method(fit, lens_kind=None):
    """fitted, rough or by_eye from the fit's score (a fit from points: its error) and bounds; a wide lens is
    rough at best."""
    lens = fit.get('lens')
    if lens is not None and not LENS_REAL[0] <= lens <= LENS_REAL[1]:
        return 'by_eye'
    if fit.get('by') == 'points':
        if fit['error'] > POINT_ROUGH or fit.get('unsure'):
            return 'by_eye'
        good = fit['error'] <= POINT_FITTED
    else:
        if fit['score'] < ROUGH:
            return 'by_eye'
        good = fit['score'] >= FITTED
    return 'fitted' if good and not fit['on_bound'] and lens_kind != 'wide' else 'rough'


def camera(fit, size):
    """The fit as one camera for a picture size (W, H) px, the size of the mask it was fitted on: position,
    target, up, lens (the vertical angle in degrees) and centre (the principal point, x and y off the
    picture's centre as fractions of its height)."""
    W, H = size
    f = fit['scale'] * fit['distance']                  # the focal length in px
    _, up, _ = axes(fit['az'], fit['el'], fit['roll'])
    return {'position': fit['eye'], 'target': fit['look'], 'up': [round(float(v), 4) for v in up],
            'lens': round(float(np.degrees(2 * np.arctan(H / 2 / f))), 2),
            'centre': [round((fit['x'] - (W - 1) / 2) / H, 4), round((fit['y'] - (H - 1) / 2) / H, 4)],
            'size': [W, H]}


# --- A camera from marked points (D23) -------------------------------------------------------------------
# A photo taken inside the object, a close-up or one with no clean colour mask has no outline to fit. The agent
# marks points instead, each with its place in the photo (px) and in the model (mm), and the fit moves a pinhole
# camera until it puts each point where the photo has it.

# D23's bounds: the eye within this many mm of the camera by eye's on each axis (or half the distance from the
# eye to the look, if more: a camera far off is guessed less closely), the direction within this many degrees,
# the roll within this many, and the lens's vertical angle between these (3 for a long lens from far off).
POINT_BOUNDS = {'eye': 500, 'eye_share': 0.5, 'turn': 30, 'roll': 20, 'lens': (3, 100)}
FEWEST, FEWEST_CROP = 6, 8     # points the fit needs; a crop's principal point takes two more numbers
# How sure the fit is of the eye and the lens, from how much each could move for the misses to grow by the
# marking's own error (MARK_PX, or the misses themselves if more). Points on one plane facing the camera, or a
# far camera's points with little depth between them, leave the depth and the lens free: the fit can put the
# points right with a wrong eye. Sure means the eye within EYE_SURE of its distance and the lens within LENS_SURE
# of itself.
MARK_PX, EYE_SURE, LENS_SURE = 2.0, 0.10, 0.10
LENS_START = 50                # degrees: the lens the fit starts from, since a camera by eye names none
# The error (the misses' root mean square, % of the photo's diagonal) for each method: fitted to 1.0 with nothing
# on a bound, rough to 2.0, above that by_eye.
POINT_FITTED, POINT_ROUGH = 1.0, 2.0


def look_angles(eye, look):
    """az and el (as axes() takes them) of a camera at eye looking at look."""
    back = np.asarray(eye, float) - np.asarray(look, float)
    back /= np.linalg.norm(back)
    return float(np.degrees(np.arctan2(back[0], -back[1]))), float(np.degrees(np.arcsin(back[2])))


def point_pixels(params, mm, size, crop):
    """Where the camera params (eye x, y, z, az, el, roll, lens, and a crop's principal point in px off the
    picture's centre) puts each point, in the picture's px (x right, y down)."""
    W, H = size
    right, up, back = axes(*params[3:6])
    f = H / 2 / np.tan(np.radians(params[6]) / 2)
    q = mm - params[:3]
    depth = np.maximum(-(q @ back), 1e-6)               # a point behind the camera lands far off
    cx, cy = params[7:9] if crop else (0, 0)
    return np.stack([f * (q @ right) / depth + (W - 1) / 2 + cx, -f * (q @ up) / depth + (H - 1) / 2 + cy], 1)


def fit_points(points, by_eye, bounds=POINT_BOUNDS, *, size, crop=False):
    """The camera that puts each marked point where the photo has it: points is [{"name", "px": [x, y],
    "mm": [x, y, z]}], by_eye {"eye", "look", "roll"} in mm in the model's frame, size the photo's (W, H) px.
    Seven numbers (the eye, the direction, the roll, the lens), two more for a crop's principal point, by least
    squares within bounds of the camera by eye. Returns the fit as cameras.json keeps it, its error the misses'
    root mean square as a percent of the photo's diagonal."""
    t0 = time.time()
    fewest = FEWEST_CROP if crop else FEWEST
    if not isinstance(points, list):
        raise FitError('"points" is a list of the marked points, each {"name", "px": [x, y], "mm": [x, y, z]}')
    if len(points) < fewest:
        raise FitError('%d points marked: the fit needs at least %d%s' % (
            len(points), fewest, ', since a crop\'s principal point is found too' if crop else ''))
    for p in points:
        if not isinstance(p, dict) or not (isinstance(p.get('px'), list) and len(p['px']) == 2
                                           and all(angle(x) for x in p['px'])) or not triple(p.get('mm')):
            raise FitError('point %s needs "px": [x, y] and "mm": [x, y, z], each a number'
                           % (p.get('name', '(no name)') if isinstance(p, dict) else p))
    if not isinstance(by_eye, dict) or not triple(by_eye.get('eye')) or not triple(by_eye.get('look')):
        raise FitError('the camera by eye needs "eye" and "look" in mm for a fit from points')
    if not angle(by_eye.get('roll', 0)):
        raise FitError('by_eye\'s roll is an angle in degrees, not %r' % (by_eye.get('roll'),))
    if list(by_eye['eye']) == list(by_eye['look']):
        raise FitError('the camera by eye\'s eye and look are the same point: the look is where it looks at')
    px = np.array([p['px'] for p in points], float)
    mm = np.array([p['mm'] for p in points], float)
    W, H = size
    eye0 = np.array(by_eye['eye'], float)
    az0, el0 = look_angles(eye0, by_eye['look'])
    roll0, turn = by_eye.get('roll', 0), bounds['turn']
    reach = max(bounds['eye'], bounds.get('eye_share', 0) * float(np.linalg.norm(eye0 - np.asarray(by_eye['look'], float))))
    lo = list(eye0 - reach) + [az0 - turn, max(el0 - turn, -89), roll0 - bounds['roll'], bounds['lens'][0]]
    hi = list(eye0 + reach) + [az0 + turn, min(el0 + turn, 89), roll0 + bounds['roll'], bounds['lens'][1]]
    start = list(eye0) + [az0, el0, roll0, LENS_START]
    if crop:
        lo, hi, start = lo + [-W / 2, -H / 2], hi + [W / 2, H / 2], start + [0, 0]
    start = np.clip(start, lo, hi)

    def misses(p):
        return (point_pixels(p, mm, size, crop) - px).ravel()

    r = optimize.least_squares(misses, start, bounds=(lo, hi), x_scale=[100, 100, 100, 5, 5, 5, 5] + [20, 20] * crop)
    p = r.x
    miss = np.hypot(*(point_pixels(p, mm, size, crop) - px).T)
    error = float(np.sqrt(np.mean(miss ** 2)) / np.hypot(W, H) * 100)
    eye_sd, lens_sd = spread(r.jac, max(float(np.sqrt(np.mean(miss ** 2))), MARK_PX))
    right, up, back = axes(*p[3:6])
    distance = float(np.median(-(mm - p[:3]) @ back))    # the look point: the points' middle depth ahead
    f = float(H / 2 / np.tan(np.radians(p[6]) / 2))
    cx, cy = p[7:9] if crop else (0, 0)
    out = {'az': round(float(p[3]), 2), 'el': round(float(p[4]), 2), 'roll': round(float(p[5]), 2),
           'distance': round(distance, 1), 'x': round(float((W - 1) / 2 + cx), 2), 'y': round(float((H - 1) / 2 + cy), 2),
           'scale': round(f / distance, 6), 'eye': [round(float(v), 1) for v in p[:3]],
           'look': [round(float(v), 1) for v in p[:3] - back * distance], 'by': 'points', 'score': None,
           'error': round(error, 3), 'on_bound': points_on_bound(p, lo, hi),
           'spread': {'eye': round(eye_sd, 1), 'lens': round(lens_sd, 2)},
           'unsure': [n for n, bad in (('eye', eye_sd > EYE_SURE * distance), ('lens', lens_sd > LENS_SURE * p[6])) if bad],
           'seconds': round(time.time() - t0, 2), 'time': datetime.datetime.now().strftime('%Y-%m-%dT%H:%M'),
           'geometry': {'size': [W, H], 'points': len(points),
                        'worst': [points[int(miss.argmax())].get('name', ''), round(float(miss.max()), 1)]}}
    cam = camera(out, size)
    out['lens'], out['centre'] = cam['lens'], cam['centre']
    return out


def spread(jac, px):
    """How far the eye (mm) and the lens (degrees) could move with the misses growing by about px each: from the
    fit's Jacobian, the standard error of each."""
    jac = np.asarray(jac, float)
    try:
        cov = np.linalg.pinv(jac.T @ jac) * px ** 2
    except np.linalg.LinAlgError:
        return float('inf'), float('inf')
    sd = np.sqrt(np.abs(np.diag(cov)))
    return float(np.linalg.norm(sd[:3])), float(sd[6])


def unsure_words(fit):
    """What a fit from points couldn't fix, in words, or ''."""
    if not fit.get('unsure'):
        return ''
    sp = fit.get('spread', {})
    parts = {'eye': 'the eye (give or take %d mm)' % sp.get('eye', 0),
             'lens': 'the lens (give or take %.0f degrees)' % sp.get('lens', 0)}
    return ('the points don\'t fix %s: mark points nearer and farther from the camera, not all on one face; '
            'match draws the camera by eye meanwhile' % ' or '.join(parts[n] for n in fit['unsure']))


def points_on_bound(p, lo, hi):
    """The names of the point fit's numbers on a bound: an angle within 2 degrees of it, the eye within 3% of
    its reach, a crop's principal point within 2 px."""
    names = ('eye x', 'eye y', 'eye z', 'az', 'el', 'roll', 'lens', 'centre x', 'centre y')
    out = []
    for name, v, a, b in zip(names, p, lo, hi):
        near = NEAR_SHARE * (b - a) / 2 if name.startswith('eye') else NEAR_DEG
        if v - a <= near or b - v <= near:
            out.append(name)
    return out
