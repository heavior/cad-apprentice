"""The camera a photo was taken with, found from the model's outline (R20, D6 and D7). trace.py fit uses it.

The model is a cloud of points on its STLs. A camera draws them as a silhouette, and the fit moves the camera
until the silhouette covers the photo's object best (IoU). It starts from the camera the agent set by eye and
stays near it, since an outline can't tell a near-symmetric object from its mirror image.

The model's frame: forward is -y, left +x, up +z. az turns the camera around the object, 0 in front (looking
along +y), 90 on its left side; el is the camera's height in degrees; roll turns the picture.
Needs numpy and scipy.
"""
import datetime, json, os, re, sys, time

import numpy as np
from scipy import ndimage, optimize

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


class FitError(Exception):
    pass


# --- The model -------------------------------------------------------------------------------------------

def model_files(project):
    """[(stl path, top-level part)] for the STLs view.json lists, less those hidden or see-through in view.json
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
            part = top if top is not None else p['name']
            if 'children' in p:
                walk(p['children'], path, gone, part)
            elif p.get('stl') and not gone:
                out.append((os.path.join(project, p['stl']), part))

    walk(view.get('parts', []), '', False, None)
    return out, view


def twin_name(name, own, taken):
    """Twins get "(2)", "(3)"..., skipping a label a sibling already has as its own name (as the viewer)."""
    label, k = name, 2
    while label in taken:
        label = '%s (%d)' % (name, k)
        if label in own:
            label = name
        k += 1
    taken.add(label)
    return label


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
    if not mask.any():
        raise FitError('the photo\'s mask has nothing in it: no pixel has the object\'s colour')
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
    """fitted, rough or by_eye from the fit's score and bounds; a wide lens is rough at best."""
    if fit['score'] < ROUGH:
        return 'by_eye'
    if fit['score'] >= FITTED and not fit['on_bound'] and lens_kind != 'wide':
        return 'fitted'
    return 'rough'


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
