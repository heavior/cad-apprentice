"""The model drawn from a photo's camera, its match (R20, D7, D8, D22 and D24). trace.py match uses it.

OpenSCAD's own camera can't take a photo's: its view angle is fixed and its picture's centre is the
camera's axis. So the match draws through a fixed camera, eye (0, -D, 0) looking at the origin, up +z,
perspective, and one multmatrix around the whole model holds the photo's camera: the turn into the
camera's frame, the depth scaled by k = tan(lens / 2) / tan(11.25 degrees) so the fixed angle draws the
photo's, and the principal point as a shear (x and z moved in proportion to the depth), so the centre
moves without turning the camera. A drawing's view (Question 3) is orthographic at its scale.

The pose (D22): the view STLs, a moving part placed by the joint table, when every value the photo sets
is a driver the viewer moves; else a build of the design at the values (scad_preview.py, the
Customizer's worker) kept in the project's out/poses/<hash>/.

Run with numpy, scipy and pillow; scad_pictures.py imports camera_args() alone, which needs none.
"""
import datetime, hashlib, json, math, os, re, shutil, stat, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
SCAD_TOOLS = os.path.join(HERE, '..', 'openscad', 'tools')

LONG = 1600                 # px on the match's long side
PAIR = 1568                 # px: the most a picture reaches the agent at without shrinking (D24)
FOV = 22.5                  # degrees: OpenSCAD's vertical view angle, the same in landscape and portrait (§ 2)
GLASS = 0.3                 # the opacity of a see-through part (estimated to read as glass)
BACKGROUND = (255, 255, 229)    # the Cornfield color scheme's background, made white
LENS = 50                   # degrees: the lens of a camera by eye that names none (photo_camera.LENS_START)
START = 2.366               # a camera by eye's az and el: its distance in the model's largest size, where the fit
                            # starts (photo_camera.fit, the old fill angle of 30 degrees)
NEAR, FAR = 0.1, 100        # OpenSCAD clips at these times D, D the distance from its eye to its centre (§ 2)
# D8's compare: pixels that differ by more than LEVELS in any colour are a change; it can't be seen when its
# thickest region is under TOLERANCE px thick in the 1600 px render. Set in step 1.5 on a 7 m aircraft's scale: see
# tools/test_match.py's carried checks.
LEVELS = 8
TOLERANCE = 2.0
VIEWS = ('side', 'top', 'front', 'rear')    # a drawing's views
POSES = os.path.join('out', 'poses')
HASH = re.compile(r'^[0-9a-f]{16}$')
NO_OPENSCAD = ("OpenSCAD isn't installed: the photo checks (rule DESIGN-40) need it; SETUP.md says how to "
               "install it")
NO_OPENSCAD_FILE = 'no-openscad.json'


class MatchError(Exception):
    pass


def camera_args(camera):
    """OpenSCAD's options for a perspective picture from a camera 'ex,ey,ez,cx,cy,cz': eye and centre, up +z."""
    return ['--camera=' + camera, '--projection=perspective']


def _kit():
    """The kit's OpenSCAD tools (scad, scad_parts) and the research tools, imported on first use."""
    for p in (SCAD_TOOLS, HERE):
        if p not in sys.path:
            sys.path.insert(0, p)
    import scad, scad_parts, photo_camera, research_page
    return scad, scad_parts, photo_camera, research_page


def openscad():
    """OpenSCAD's path, or None when it isn't installed. A wrong OPENSCAD stops with its own words."""
    scad = _kit()[0]
    try:
        return scad.binary()
    except SystemExit as e:
        if str(e).startswith('OpenSCAD not found'):
            return None
        raise MatchError(str(e))


# --- The camera ------------------------------------------------------------------------------------------

def camera_of(entry, size, pts=None):
    """The camera to draw a photo's match from, for its size (W, H) px: {position, target, up, lens, centre,
    right, back} as photo_camera.camera() gives them (D7), or {'view': …} for a drawing. A fitted or rough
    camera draws its fit; a camera by eye its eye, look, roll and lens (LENS when it names none), or, from
    outside, its az, el and roll, looking at the middle of the model's box (pts, the posed model's points)
    from its distance, or START times the model's largest size, where trace.py fit starts. With az and el
    and no pts, it checks them and returns None: the model's box comes after the build."""
    np, pc = _np(), _kit()[2]
    method = entry.get('method')
    if method == 'drawing':
        view = entry.get('view')
        if not isinstance(view, dict) or view.get('name') not in VIEWS or not _number(view.get('mm_per_px')) \
                or view['mm_per_px'] <= 0 or not _pair(view.get('origin_px')):
            raise MatchError('a drawing needs "view": {"name": one of %s, "mm_per_px": the scale, "origin_px": '
                             '[x, y], where the model\'s origin is on the drawing}' % ', '.join(VIEWS))
        return {'view': view}
    f, by_eye = entry.get('fit'), entry.get('by_eye') or {}
    if not isinstance(by_eye, dict):
        raise MatchError('by_eye is the camera by eye, {"az", "el"} or {"eye", "look"}, not %r' % (by_eye,))
    if method in ('fitted', 'rough') and isinstance(f, dict):
        cam, (r, u, b) = _fit_camera(f, size), pc.axes(f['az'], f['el'], f['roll'])
    elif _triple(by_eye.get('eye')) and _triple(by_eye.get('look')):
        if by_eye['eye'] == by_eye['look']:
            raise MatchError('by_eye\'s eye and look are the same point: the look is where the camera looks at')
        if not _number(by_eye.get('roll', 0)):
            raise MatchError('by_eye\'s roll is an angle in degrees, not %r' % (by_eye.get('roll'),))
        az, el = pc.look_angles(by_eye['eye'], by_eye['look'])
        r, u, b = pc.axes(az, el, by_eye.get('roll', 0))
        cam = {'position': list(by_eye['eye']), 'target': list(by_eye['look']), 'up': [round(float(v), 4) for v in u],
               'lens': _lens(by_eye), 'centre': [0, 0]}
    elif 'az' in by_eye or 'el' in by_eye:
        if 'az' not in by_eye or 'el' not in by_eye:
            raise MatchError('by_eye needs both az and el, the camera\'s angles in degrees')
        for k in ('az', 'el', 'roll'):
            if not _number(by_eye.get(k, 0)):
                raise MatchError('by_eye\'s %s is an angle in degrees, not %r' % (k, by_eye.get(k)))
        distance = by_eye.get('distance')
        if distance is not None and (not _number(distance) or distance <= 0):
            raise MatchError('by_eye\'s distance is the camera\'s distance from the middle of the model in mm, '
                             'not %r' % (distance,))
        lens = _lens(by_eye)
        if pts is None:
            return None
        lo, hi = pts.min(0), pts.max(0)
        look = (lo + hi) / 2
        r, u, b = pc.axes(by_eye['az'], by_eye['el'], by_eye.get('roll', 0))
        eye = look + b * (distance or START * float((hi - lo).max()))
        cam = {'position': [round(float(v), 1) for v in eye], 'target': [round(float(v), 1) for v in look],
               'up': [round(float(v), 4) for v in u], 'lens': lens, 'centre': [0, 0]}
    else:
        raise MatchError('no camera to draw from: give by_eye its az and el (from outside), or an eye and a look '
                         '(from inside), or run trace.py fit')
    cam = dict(cam, size=list(size), right=[float(v) for v in r], back=[float(v) for v in b])
    cam['up'] = [float(v) for v in u]
    return cam


def _fit_camera(f, size):
    """The camera of a fit in cameras.json, checked: a fit edited by hand, or half there, is refused."""
    pc = _kit()[2]
    need = ('az', 'el', 'roll', 'distance', 'x', 'y', 'scale')
    geometry = f.get('geometry') if isinstance(f.get('geometry'), dict) else {}
    fsize = geometry.get('mask' if f.get('by') == 'silhouette' else 'size') or size
    fsize = list(fsize) if isinstance(fsize, (list, tuple)) else None
    if not all(_number(f.get(k)) for k in need) or not _triple(f.get('eye')) or not _triple(f.get('look')) \
            or not _pair(fsize) or f['scale'] <= 0 or f['distance'] <= 0 or min(fsize) <= 0:
        raise MatchError('the fit in cameras.json is missing a number or has a wrong one (it needs %s, eye and '
                         'look): run trace.py fit again' % ', '.join(need))
    return pc.camera(f, tuple(fsize))


def _lens(by_eye):
    lens = by_eye.get('lens', LENS)
    if not _number(lens) or not 1 <= lens <= 170:
        raise MatchError('by_eye\'s lens is the vertical view angle in degrees, 1 to 170, not %r' % (lens,))
    return lens


def _np():
    import numpy
    return numpy


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _pair(v):
    return isinstance(v, list) and len(v) == 2 and all(_number(x) for x in v)


def _triple(v):
    return isinstance(v, list) and len(v) == 3 and all(_number(x) for x in v)


def view_axes(name):
    """A drawing view's right, up and back in the model's frame (forward -y, left +x, up +z): side from the
    left, its nose to the left; top from above, the nose the same way; front and rear level."""
    np, pc = _np(), _kit()[2]
    if name == 'top':
        return np.array([0, 1.0, 0]), np.array([-1.0, 0, 0]), np.array([0, 0, 1.0])
    return pc.axes({'side': 90, 'front': 0, 'rear': 180}[name], 0, 0)


def size_of(photo_size, long=LONG):
    """The match's size: the photo's shape, long px on its long side."""
    W, H = photo_size
    s = long / max(W, H)
    return max(1, round(W * s)), max(1, round(H * s))


def perspective(cam, pts):
    """The match's matrix and D for a photo's camera, from the model's points: D is set so the nearest
    point in view is at least twice D / 10 away and the farthest within 100 D, in the scaled depth (D24).
    Raises MatchError when nothing is in view or both can't hold."""
    np = _np()
    W, H = cam['size']
    r, u, b = (np.array(cam[k], float) for k in ('right', 'up', 'back'))
    P = np.array(cam['position'], float)
    f0 = H / 2 / math.tan(math.radians(FOV / 2))
    f = H / 2 / math.tan(math.radians(cam['lens'] / 2))
    k = f0 / f
    cx, cy = cam['centre'][0] * H, cam['centre'][1] * H      # px off the picture's centre, y down
    q = pts - P
    d = -(q @ b)
    with np.errstate(divide='ignore', invalid='ignore'):
        px = f * (q @ r) / d + (W - 1) / 2 + cx
        py = -f * (q @ u) / d + (H - 1) / 2 + cy
    seen = (d > 0) & (px >= -0.5) & (px <= W - 0.5) & (py >= -0.5) & (py <= H - 0.5)
    if not seen.any():
        raise MatchError('nothing of the model is in view of this camera')
    near, far = float(d[seen].min()), float(d[seen].max())
    lo, hi = k * far / FAR, k * near / (2 * NEAR)
    if lo > hi:
        raise MatchError('the model in view runs from %.0f mm to %.0f mm from the camera, more than %d times '
                         'farther, and OpenSCAD clips one end or the other' % (near, far, FAR / (2 * NEAR)))
    D = math.sqrt(lo * hi)
    sx, sz = cx * k / f0, -cy * k / f0
    rows = [r - sx * b, -k * b, u - sz * b]
    m = [list(map(float, row)) + [float(-(row @ P))] for row in rows]
    m[1][3] -= D
    return m + [[0, 0, 0, 1]], D


def orthographic(view, size, photo_size, pts):
    """The matrix and D for a drawing's view: its scale and origin on the drawing, the depth squeezed to
    fit between the clip planes (an orthographic picture doesn't change with it)."""
    np = _np()
    W, H = size
    s = W / photo_size[0]                                   # render px per drawing px
    mm = view['mm_per_px'] / s                              # mm per render px
    D = H * mm / (2 * math.tan(math.radians(FOV / 2)))      # the picture's height covers 2 D tan(fov / 2) mm
    r, u, b = view_axes(view['name'])
    ox, oy = view['origin_px'][0] * s, view['origin_px'][1] * s
    depth = -(pts @ b)
    mid, half = (depth.min() + depth.max()) / 2, (depth.max() - depth.min()) / 2
    kd = min(1.0, 0.8 * D / half) if half > 0 else 1.0
    m = [list(map(float, r)) + [(ox - (W - 1) / 2) * mm],
         list(map(float, -kd * b)) + [-kd * mid],
         list(map(float, u)) + [((H - 1) / 2 - oy) * mm],
         [0, 0, 0, 1]]
    return m, D


def project(cam, pts):
    """Where the match puts the points, in its px (x right, y down): photo_camera's pinhole, for the tests."""
    np = _np()
    W, H = cam['size']
    r, u, b = (np.array(cam[k], float) for k in ('right', 'up', 'back'))
    q = np.asarray(pts, float) - np.array(cam['position'], float)
    f = H / 2 / math.tan(math.radians(cam['lens'] / 2))
    d = -(q @ b)
    return np.stack([f * (q @ r) / d + (W - 1) / 2 + cam['centre'][0] * H,
                     -f * (q @ u) / d + (H - 1) / 2 + cam['centre'][1] * H], 1)


# --- The model -------------------------------------------------------------------------------------------

def view_entries(project):
    """The view STLs view.json lists, less the hidden ones: [{stl, key, part, color, alpha, name}], key the
    STL's path in the project (the stamps' key), part the part the joint table names, alpha GLASS
    for a see-through one. view-style.json's marks and colours apply as the viewer lays them."""
    rp = _kit()[3]
    view = rp.read_json(os.path.join(project, 'view.json'))
    if view is None:
        raise MatchError('%s is missing or not a JSON object: run the design once (scad_run.py)'
                         % os.path.join(project, 'view.json'))
    style = rp.read_json(os.path.join(project, 'view-style.json')) or {}
    out = []

    def walk(parts, prefix, marks, color, top):
        own, taken = {p.get('name') for p in parts}, set()
        for p in parts:
            name = rp.twin_name(p.get('name'), own, taken)
            path = '%s / %s' % (prefix, name) if prefix else name
            s = style.get(path) if isinstance(style.get(path), dict) else {}
            m = dict(marks)
            for k in ('hidden', 'see_through'):
                if k in s:
                    m[k] = bool(s[k])
                elif p.get(k):
                    m[k] = True
            c = s.get('color', color)
            part = top if top is not None else None if p.get('group') else p.get('name')   # a group of parts is none
            if p.get('children'):
                walk(p['children'], path, m, c, part)
            elif isinstance(p.get('stl'), str) and not m.get('hidden'):
                out.append({'stl': os.path.join(project, p['stl']), 'key': p['stl'], 'part': part,
                            'color': c if c is not None else p.get('color'), 'name': os.path.basename(p['stl']),
                            'alpha': GLASS if m.get('see_through') else 1.0})

    walk(view.get('parts') or [], '', {}, None, None)
    return out, view


def joint_table(t):
    """The joint table in view.json or a build's result.json, or None for a design without joints."""
    return t if isinstance(t, dict) and t.get('moving') and t.get('joints') is not None and t.get('drivers') else None


def defaults(view):
    """D22: the value each pose key takes when the pose leaves it out: a driver's value in view.json's joint
    table, else the value view.json's params give it (what the view STLs were built with)."""
    out = {}
    for k, v in ((view or {}).get('params') or {}).items():
        out[k] = v.get('value') if isinstance(v, dict) else v
    table = joint_table(view)
    for k, d in (table['drivers'] if table else {}).items():
        if isinstance(d, dict) and 'value' in d:
            out[k] = d['value']
    return out


def same_value(a, b):
    """True when a pose value is its default: numbers by value (40 and 40.0), anything else as it is."""
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if _number(a) and _number(b):
        return float(a) == float(b)
    return a == b


def normal_pose(view, pose):
    """The pose without the keys set to their defaults: a key written at its default is the key left out
    (D22), so both draw from the same build and neither makes a match stale."""
    d = defaults(view)
    return {k: v for k, v in (pose or {}).items() if not (k in d and same_value(v, d[k]))}


def needs_build(view, pose):
    """D22: True when the pose needs a build: a value that isn't a driver of view.json's joint table, or one
    marked rebuild. A key at its default needs none."""
    table = joint_table(view)
    drivers = table['drivers'] if table else {}
    return any(k not in drivers or drivers[k].get('rebuild') for k in normal_pose(view, pose))


# Builds that failed in this run, by folder: the same design and values would fail the same way again.
_failed = {}


def build_pose(project, design, pose, log=print):
    """The design built at the pose, in out/poses/<hash>/ (kept for the next match): (the build's result,
    the hash, seconds it took, 0 when it was kept from before). Raises MatchError when it fails."""
    rp = _kit()[3]
    h = rp.pose_hash(design, pose)
    if h is None:
        raise MatchError('the design %s can\'t be read' % design)
    poses = os.path.join(project, POSES)
    if os.path.islink(poses) or os.path.islink(os.path.dirname(poses)):
        raise MatchError('%s links out of the project, so no build is kept there' % POSES)
    out = os.path.join(poses, h)
    res = rp.read_json(os.path.join(out, 'result.json'))
    if res and res.get('ok') and all(os.path.exists(x.get('stl', '')) for x in res.get('files') or []):
        return res, h, 0.0
    if out in _failed:
        raise MatchError(_failed[out])
    os.makedirs(out, exist_ok=True)
    t0 = time.time()
    log('building the pose %s in %s/%s/ (scad_preview.py) ...' % (words(pose), POSES.replace(os.sep, '/'), h))
    p = subprocess.run([sys.executable, os.path.join(SCAD_TOOLS, 'scad_preview.py'), design, out, '--values',
                        json.dumps(pose)], capture_output=True, text=True)
    res = rp.read_json(os.path.join(out, 'result.json'))
    if not res or not res.get('ok'):
        why = (res or {}).get('error') or (p.stderr or p.stdout).strip()[-400:] or 'no result.json'
        _failed[out] = 'the build at %s failed: %s' % (words(pose), why)
        raise MatchError(_failed[out])
    return res, h, time.time() - t0


def clean_poses(project, used):
    """Removes each build in out/poses/ that no photo's pose uses now (a folder named by a hash; anything
    else there is left alone). Returns how many it removed."""
    poses = os.path.join(project, POSES)
    if not os.path.isdir(poses) or os.path.islink(poses) or os.path.islink(os.path.dirname(poses)):
        return 0
    gone = 0
    for name in os.listdir(poses):
        p = os.path.join(poses, name)
        if HASH.match(name) and name not in used and os.path.isdir(p) and not os.path.islink(p):
            shutil.rmtree(p)
            gone += 1
    return gone


def model(project, pose, log=print):
    """The STLs to draw at the pose (D22): ([{stl, key, color, alpha, matrix}], the pose's hash or None,
    seconds the build took). A design with joints has its STLs at the zero pose, so each moving part is
    placed by part_pose() on the table its STLs came with; one without joints is posed by its build."""
    scad_parts, rp = _kit()[1], _kit()[3]
    entries, view = view_entries(project)
    pose = normal_pose(view, pose)
    h, built = None, 0.0
    table = joint_table(view)
    if needs_build(view, pose):
        design = rp.design_of(project)
        if design is None:
            raise MatchError('view.json names no design ("customize": {"openscad": …}), so the pose can\'t be built')
        res, h, built = build_pose(project, design, pose, log)
        by_name = {e['name']: e for e in entries}
        hidden = {os.path.basename(e['stl']) for e in view_entries_all(project)} - set(by_name)
        new = []
        for f in res['files']:
            name = os.path.basename(f['stl'])
            if name in hidden:
                continue
            e = by_name.get(name, {'color': scad_parts.view_color(f.get('color')), 'alpha': 1.0})
            new.append({'stl': f['stl'], 'key': os.path.relpath(f['stl'], project), 'part': f['part'],
                        'color': e['color'], 'alpha': e['alpha'], 'name': name})
        entries, table = new, joint_table(res)
    for e in entries:
        e['matrix'] = scad_parts.part_pose(table, e['part'], pose) if table else None
    return entries, h, built


def view_entries_all(project):
    """Every view STL view.json lists, hidden ones too: [{stl}]."""
    rp = _kit()[3]
    view = rp.read_json(os.path.join(project, 'view.json')) or {}
    return [{'stl': os.path.join(project, f)} for f in rp.view_stls(view)]


def points(entries, n=200000):
    """The posed model's corners and n points spread over it, for the clip planes."""
    np, pc = _np(), _kit()[2]
    tris = []
    for e in entries:
        try:
            t = pc.read_stl(e['stl'])
        except pc.FitError as x:
            raise MatchError(str(x))
        if e.get('matrix'):
            m = np.array(e['matrix'], float)
            t = t @ m[:3, :3].T + m[:3, 3]
        tris.append(t)
    tris = np.concatenate(tris)
    if not len(tris):
        raise MatchError('the model has no triangles to draw')
    return np.concatenate([tris.reshape(-1, 3), pc.sample(tris, n)])


# --- The picture -----------------------------------------------------------------------------------------

def scene(entries, matrix, path):
    """A .scad that imports each STL in its colour and opacity, every one inside the camera's matrix."""
    scad_parts = _kit()[1]
    lines = ['multmatrix(%s) {' % json.dumps(matrix)]
    for e in entries:
        imp = scad_parts.posed(e.get('matrix'), 'import(%s);' % json.dumps(os.path.abspath(e['stl'])))
        if e.get('color') or e['alpha'] < 1:
            imp = 'color(%s, %r) %s' % (json.dumps(e.get('color') or 'gainsboro'), e['alpha'], imp)
        lines.append('  ' + imp)
    lines.append('}')
    with open(path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    return path


def render(entries, cam, photo_size, png, timeout=None, long=LONG, pts=None):
    """Draws the match into png (a preview render on white, the photo's shape, long px on its long side).
    Returns (seconds, D). Raises MatchError when OpenSCAD fails or the clip planes can't hold."""
    scad = _kit()[0]
    from PIL import Image
    size = size_of(photo_size, long)
    if pts is None:
        pts = points(entries)
    if 'view' in cam:
        m, D = orthographic(cam['view'], size, photo_size, pts)
        proj = '--projection=o'
    else:
        m, D = perspective(dict(cam, size=list(size)), pts)
        proj = '--projection=p'
    with tempfile.TemporaryDirectory() as tmp:
        sc = scene(entries, m, os.path.join(tmp, 'match.scad'))
        out = os.path.join(tmp, 'match.png')
        r = scad.run(sc, out, render=False, timeout=timeout, extra=[
            '--imgsize=%d,%d' % size, '--colorscheme=Cornfield', '--camera=0,%r,0,0,0,0' % -D, proj])
        if not r.ok:
            raise MatchError('OpenSCAD failed to draw it: %s' % r.why())
        np = _np()
        a = np.asarray(Image.open(out).convert('RGB')).copy()
        a[(a == BACKGROUND).all(2)] = 255
        Image.fromarray(a).save(png)
    return r.seconds, D


# --- The files -------------------------------------------------------------------------------------------

def match_folder(research):
    """research/renders/match/, made when it is missing; refused when renders/ or match/ links out of the
    research folder (D24)."""
    top = os.path.realpath(research)
    folder = os.path.join(research, 'renders', 'match')
    for p in (os.path.join(research, 'renders'), folder):
        if os.path.islink(p) or (os.path.exists(p) and not os.path.realpath(p).startswith(top + os.sep)):
            raise MatchError('%s links out of the research folder, so nothing is written there'
                             % os.path.relpath(p, research))
    os.makedirs(folder, exist_ok=True)
    return folder


def write_atomic(path, write):
    """Writes path through a new temporary file beside it, renamed into place, so nothing half-written stays.
    The temporary file's name is new each time and made only if nothing has it, so two runs at once, or a link
    left at a name, can't send the writing anywhere else; a link at path itself is replaced, not followed."""
    folder, name = os.path.split(path)
    fd, tmp = tempfile.mkstemp(dir=folder or '.', prefix='.%s.' % name, suffix='.tmp' + os.path.splitext(name)[1])
    os.close(fd)
    try:
        try:
            mode = os.stat(path, follow_symlinks=False).st_mode
            mode = stat.S_IMODE(mode) if stat.S_ISREG(mode) else 0o644
        except OSError:
            mode = 0o644
        os.chmod(tmp, mode)
        write(tmp)
        os.replace(tmp, path)
    finally:
        if os.path.lexists(tmp):
            os.remove(tmp)


def write_json(path, data):
    def w(tmp):
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=1, ensure_ascii=False)
            f.write('\n')
    write_atomic(path, w)


def photo_name(photo):
    """A photo's name in cameras.json is a file in references/, never a path: refused otherwise, so nothing
    is read or written outside the research folder."""
    if not bare_name(photo):
        raise MatchError('%r isn\'t a file name in references/ (a name with no folder, not starting with a dot)'
                         % (photo,))
    return photo


def bare_name(name):
    """True for a plain file name: no folder, no leading dot, no NUL."""
    return (isinstance(name, str) and name != '' and not name.startswith('.') and '\0' not in name
            and '/' not in name and '\\' not in name and os.path.basename(name) == name)


def stem_key(name):
    """The name a photo's match files go by, compared the way the Mac's disk compares names (case and accents
    written two ways count as the same)."""
    import unicodedata
    return unicodedata.normalize('NFC', os.path.splitext(name)[0]).casefold()


def camera_keys(entry):
    """The keys of cameras.json a match is drawn from (D8), less the fit's time and seconds: a fit again that
    found the same camera is the same camera."""
    return _kit()[3].match_camera(entry)


def model_stamp(project):
    """12 hex digits for the model as built, whatever the pose: the stamps of view.json's STLs and of the design
    and the files it reads. A difference fixed in the model needs a match drawn since with another one (D25)."""
    rp = _kit()[3]
    h = hashlib.sha1()
    for e in sorted(view_entries_all(project), key=lambda e: e['stl']):
        h.update(('%s %s\n' % (os.path.relpath(e['stl'], project), rp.stl_stamp(e['stl']))).encode('utf-8'))
    design = rp.design_of(project)
    h.update(str(rp.pose_hash(design, {}) if design else None).encode('utf-8'))
    return h.hexdigest()[:12]


def words(pose):
    """'canopy_angle 90' or 'the defaults'."""
    return ', '.join('%s %s' % (k, v) for k, v in pose.items()) if pose else 'the defaults'


def match(research, photo, entry, project=None, log=print):
    """Draws a photo's match: renders/match/<stem>.png and .json, trace/pair_<stem>.png and
    trace/over_<stem>.png. Returns its .json, with 'built' the seconds a build of the pose took."""
    rp = _kit()[3]
    project = project or os.path.join(research, '..')
    photo = photo_name(photo)
    folder = match_folder(research)
    t0 = time.time()
    photo_size = _kit()[2].photo_size(os.path.join(research, 'references', photo))
    cam = camera_of(entry, size_of(photo_size))
    pose = entry.get('pose') if isinstance(entry.get('pose'), dict) else {}
    entries, h, built = model(project, pose, log)
    pts = points(entries)
    if cam is None:
        cam = camera_of(entry, size_of(photo_size), pts)
    stem = os.path.splitext(photo)[0]
    png = os.path.join(folder, stem + '.png')
    if os.path.dirname(os.path.realpath(png)) != os.path.realpath(folder):
        raise MatchError('renders/match/%s.png isn\'t in the research folder, so nothing is written there' % stem)
    seconds, D = [], []
    write_atomic(png, lambda tmp: seconds.append(render(entries, cam, photo_size, tmp, pts=pts)))
    drawn = {k: cam[k] for k in ('position', 'target', 'up', 'lens', 'centre', 'size') if k in cam}
    if 'view' in cam:
        drawn = {'view': cam['view'], 'size': list(size_of(photo_size))}
    drawn['distance'] = round(seconds[0][1], 3)
    # time to the microsecond: a redraw in the same second is another picture (D8)
    data = {'photo': photo, 'camera': camera_keys(entry), 'pose': pose,
            'stls': {e['key'].replace(os.sep, '/'): rp.stl_stamp(e['stl']) for e in entries},
            'model': model_stamp(project), 'time': datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S.%f'),
            'seconds': round(time.time() - t0 - built, 1), 'drawn': drawn}
    if h:
        data['pose_hash'] = rp.pose_hash(rp.design_of(project), pose)   # the photo's pose, as match_of hashes it
    write_json(os.path.join(folder, stem + '.json'), data)
    pictures(research, photo, png)
    return dict(data, built=round(built, 1))


def trace_path(research, name):
    """research/trace/<name>, with the .gitignore that keeps its pictures out of git (they hold the photos).
    Refused when trace/ links out of the research folder: the pictures would land where nothing keeps them
    out of git. A link left at the name itself is taken away, so the picture is written in trace/."""
    top = os.path.realpath(research)
    folder = os.path.join(research, 'trace')
    if os.path.islink(folder) or (os.path.exists(folder) and not os.path.realpath(folder).startswith(top + os.sep)):
        raise MatchError('trace links out of the research folder, so nothing is written there')
    os.makedirs(folder, exist_ok=True)
    ignore = os.path.join(folder, '.gitignore')
    if not os.path.lexists(ignore):
        try:
            fd = os.open(ignore, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o644)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd, 'w') as f:
                f.write('*.png\n')
    path = os.path.join(folder, name)
    if os.path.islink(path):
        os.remove(path)
    return path


def side_by_side(a, b, long=PAIR):
    """a and b at the same height side by side, long px at most on the long side."""
    from PIL import Image
    h = min(a.size[1], b.size[1])
    a = a.resize((max(1, round(a.size[0] * h / a.size[1])), h), Image.LANCZOS)
    b = b.resize((max(1, round(b.size[0] * h / b.size[1])), h), Image.LANCZOS)
    s = long / max(a.size[0] + b.size[0], h)
    a = a.resize((max(1, round(a.size[0] * s)), max(1, round(h * s))), Image.LANCZOS)
    b = b.resize((max(1, round(b.size[0] * s)), max(1, round(h * s))), Image.LANCZOS)
    out = Image.new('RGB', (a.size[0] + b.size[0], a.size[1]), 'white')
    out.paste(a, (0, 0))
    out.paste(b, (a.size[0], 0))
    return out


def fit_long(im, long=PAIR):
    """im scaled to long px on its long side."""
    from PIL import Image
    s = long / max(im.size)
    return im.resize((max(1, round(im.size[0] * s)), max(1, round(im.size[1] * s))), Image.LANCZOS)


def pictures(research, photo, png):
    """trace/pair_<stem>.png (the photo and its match side by side) and trace/over_<stem>.png (the match at
    50% over the photo), each at most PAIR px on its long side (D24)."""
    from PIL import Image
    stem = os.path.splitext(photo_name(photo))[0]
    ph = _kit()[2].open_photo(os.path.join(research, 'references', photo))
    mt = Image.open(png).convert('RGB')
    pair = side_by_side(ph, mt)
    write_atomic(trace_path(research, 'pair_%s.png' % stem), lambda tmp: pair.save(tmp, 'PNG'))
    ph = fit_long(ph)
    over = Image.blend(ph, mt.resize(ph.size, Image.LANCZOS), 0.5)
    write_atomic(trace_path(research, 'over_%s.png' % stem), lambda tmp: over.save(tmp, 'PNG'))


def crop(research, photo, box):
    """trace/pair_<stem>_crop.png: the same box (x0, y0, x1, y1 in the photo's px) of the photo and its
    match, side by side at up to PAIR px on the long side."""
    from PIL import Image
    stem = os.path.splitext(photo_name(photo))[0]
    png = os.path.join(match_folder(research), stem + '.png')
    if not os.path.isfile(png) or os.path.islink(png):
        raise MatchError('no match yet: run trace.py match first')
    ph = _kit()[2].open_photo(os.path.join(research, 'references', photo))
    mt = Image.open(png).convert('RGB')
    x0, y0, x1, y1 = box
    W, H = ph.size
    if not (0 <= x0 < x1 <= W and 0 <= y0 < y1 <= H):
        raise MatchError('the box %s isn\'t inside the photo (%d x %d px)' % (list(box), W, H))
    s = mt.size[0] / W
    a = ph.crop((x0, y0, x1, y1))
    b = mt.crop(tuple(round(v * s) for v in (x0, y0, x1, y1)))
    pair = side_by_side(a, b.resize(a.size, Image.LANCZOS))
    path = trace_path(research, 'pair_%s_crop.png' % stem)
    write_atomic(path, lambda tmp: pair.save(tmp, 'PNG'))
    return path


def no_openscad(research):
    """Records that OpenSCAD isn't installed, so each photo's line on the page says so (D24)."""
    write_json(os.path.join(match_folder(research), NO_OPENSCAD_FILE),
               {'time': datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S'), 'why': NO_OPENSCAD})


def openscad_found(research):
    """OpenSCAD is here: the record that it wasn't goes."""
    p = os.path.join(research, 'renders', 'match', NO_OPENSCAD_FILE)
    if os.path.lexists(p) and not os.path.islink(os.path.join(research, 'renders')):
        os.remove(p)


# --- D8's compare ----------------------------------------------------------------------------------------

def change(a, b, levels=LEVELS):
    """How far the picture moved between two renders, in px: the thickest region of the pixels that differ by
    more than levels in any colour, a region's thickness twice the largest distance from a pixel in it to its
    border (D8), so a 1 px sliver along a long edge is 1 px thick however long. Measured on the regions drawn
    at twice the size, so an even thickness counts as itself. 0 for the same picture; inf for two sizes."""
    np = _np()
    from PIL import Image
    from scipy import ndimage
    A = np.asarray(Image.open(a).convert('RGB') if isinstance(a, str) else a).astype(int)
    B = np.asarray(Image.open(b).convert('RGB') if isinstance(b, str) else b).astype(int)
    if A.shape != B.shape:
        return float('inf')
    diff = (np.abs(A - B) > levels).any(2)
    if not diff.any():
        return 0.0
    big = np.pad(diff.repeat(2, 0).repeat(2, 1), 1)
    return float(ndimage.distance_transform_edt(big).max())
