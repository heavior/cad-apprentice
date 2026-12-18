"""Pictures of a .scad design: a full render (with the Manifold backend it keeps the colors; without it,
the preview), drawn 4 times the size and shrunk, so edges are smooth and the preview's stray white specks
and gaps don't show. On a white background, zoomed and cropped to the model, with a scale bar on the flat
views (rule SCAD-21).

Views: iso (a corner view, no scale bar: its lengths shrink with the angle), front, top, side. All are
orthographic, so in front, top and side views one mm is the same number of pixels everywhere, and the
bar is true for anything facing the camera. A sketch drawn over one of those turns into numbers.

Usage: scad_pictures.py design.scad OUTDIR [--part NAME] [--views iso,front,top,side] [-D name=value ...]
       [--size 1600x1200] [--camera ex,ey,ez,cx,cy,cz --name close_up]
       scad_pictures.py out/scene.scad --shots pictures/shots.json [NAME ...] [--jobs 4]
       scad_pictures.py out/scene.scad [OUTDIR] (--views ... | --camera ... --name NAME) --save-shot
       scad_pictures.py out/scene.scad --shot-from-note notes/NOTE.json --name NAME

Saved shots: pictures/shots.json lists the pictures worth taking again, each with its camera, so after a
change one call retakes them all (--shots, or --shots LIST NAME ... for some). --save-shot adds the
picture just drawn to the list, or replaces the one of that name; --shot-from-note adds the camera, the
hidden and see-through parts and the values of a comment note from the viewer. The list:

  {"design": "my_design.scad",
   "shots": [
    {"name": "gallery/iso", "view": "iso"},
    {"name": "gallery/close_up", "camera": {"eye": [120, -80, 60], "target": [0, 0, 10]}, "part": "lid",
     "values": {"wall": 2.4}, "size": [1600, 1200], "crop": [0.1, 0.2, 0.6, 0.5]},
    {"name": "gallery/as_seen", "camera": {"position": [300, -300, 300], "target": [0, 0, 20],
     "up": [-0.408, 0.408, 0.816], "view_height_mm": 180}, "hide": ["lid"], "see_through": ["box"],
     "from_note": "notes/2026-12-18_120300.json"}
  ]}

  name         where the picture goes, under the list's folder, without .png; "/" between folders.
  view         one of the views above, fitted to the model as usual; a scale bar on the flat ones.
  camera       {eye, target}: from a point, in perspective, up is +z, the whole frame kept. Or a note's
               {position, target, up, view_height_mm}: orthographic, the person's framing and tilt,
               the whole frame kept; a scale bar when it looks straight along an axis.
  part         one printable part, as --part.
  hide         parts left out, see_through parts drawn see-through: paths from view.json's parts,
               "group / part", as the viewer's tree shows them.
  values       design values, as -D. A shot with values or a part draws the design file itself: the
               list's "design" (from the project folder), else the design of the last round. That needs
               OpenSCAD with Manifold, and a named view of it can take 5 full renders.
  size         [width, height] in pixels, 1600 x 1200 when left out.
  crop         [x, y, width, height], parts of the picture from 0 to 1, cut after the draw, in place of
               the crop to the model.
  from_note    the note the camera came from; only a record.

Limits: a shot can't have values or a part and also hide or see_through (those take the round's meshes,
which have the round's values). A view.json placed by hand with "at" or "turn" moves parts in the
viewer but not in the pictures. A full render of the design joins parts that touch, so where parts meet
the colors can differ from the round's pictures.
"""
import argparse, json, math, os, re, stat, sys, tempfile, unicodedata
from concurrent.futures import ThreadPoolExecutor
try:
    from PIL import Image, ImageChops, ImageDraw, ImageFont
except ImportError:                          # the rest of the tools work without it: only pictures need it
    Image = None

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scad
# photo_match's camera words, from the kit's tools/ folder; the folder leaves the path again, so its
# trace.py and check.py can't stand in for other modules of those names.
_KIT_TOOLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'tools')
sys.path.insert(1, _KIT_TOOLS)
from photo_match import camera_args
sys.path.remove(_KIT_TOOLS)

# OpenSCAD's rotation for each view (degrees about x, y, z), its own "gimbal" camera.
VIEWS = {'iso': (55, 0, 25), 'front': (90, 0, 0), 'top': (0, 0, 0), 'side': (90, 0, 90),
         'back': (90, 0, 180), 'bottom': (180, 0, 0), 'iso_back': (55, 0, 205)}
FLAT = ('front', 'top', 'side', 'back', 'bottom')
PAD = 0.06
SHARP = 4   # drawn this many times bigger, then shrunk: OpenSCAD draws its pictures without smoothing
MAX_SIDE = 3000   # px: drawn at 4 times that, a bigger picture takes gigabytes and OpenSCAD may refuse it
NO_PILLOW = 'the pictures need Pillow: ' + scad.pillow_install()


def need_pillow():
    if Image is None:
        raise SystemExit(NO_PILLOW)


def draw(path, png, defines, size, extra, timeout, text=None):
    """One OpenSCAD picture, SHARP times the size. A full render shows colors only with Manifold, and it
    has none of the preview's specks and gaps where shapes meet; an older OpenSCAD gets the preview.
    text: drawn in place of the file's own text, from the file's folder (a shot's own scene)."""
    big = ['--imgsize=%d,%d' % (size[0] * SHARP, size[1] * SHARP), '--colorscheme=Cornfield']
    return scad.run(path, png, defines=defines, render=scad.manifold(), timeout=timeout, extra=big + extra,
                    text=text)


def shoot(path, png, view='iso', defines=(), size=(1600, 1200), camera=None, timeout=None, note=None,
          whole=False, crop=None, text=None):
    """One picture. Returns (scad.Result, mm per pixel or None). camera: 'ex,ey,ez,cx,cy,cz' for a close-up
    from a point (perspective, no scale bar). note: a note's camera, {position, target, up, view_height_mm}
    (orthographic, the whole frame kept). whole: keep the camera's whole frame, no crop to the model.
    crop: [x, y, w, h], parts of the picture from 0 to 1, cut in place of the crop to the model.
    text: drawn in place of path's own text. timeout: seconds for each render, scad.TIMEOUT when None."""
    need_pillow()
    timeout = timeout or scad.TIMEOUT
    if note:
        extra, whole = note_args(note), True
    elif camera:
        extra = camera_args(camera)
    else:
        rx, ry, rz = VIEWS[view]
        extra = ['--camera=0,0,0,%g,%g,%g,0' % (rx, ry, rz), '--viewall', '--autocenter', '--projection=ortho']
    r = draw(path, png, defines, size, extra, timeout, text)
    if not r.ok:
        return r, None
    cam = r.summary.get('camera', {})
    # --viewall fits the model's bounding sphere, so a long model's end view is a sliver (60 px wide for a
    # 1.4 m bridge). Shoot again from closer, at the same center, so the model fills the frame. A sliver
    # measures to a pixel or two, so check each new shot and correct it: closer when there's room, farther
    # when the model touches the frame's edge, until it fills about 90% of it. A camera's own framing stays.
    for _ in range(0 if camera or note else 4):
        zoom = fill(png, size)
        if not zoom or not cam.get('distance') or not cam.get('translation'):
            break
        again = ['--projection=ortho', '--camera=%s,%g,%g,%g,%g' % (
            ','.join('%g' % v for v in cam['translation']), rx, ry, rz, cam['distance'] / zoom)]
        r2 = draw(path, png, defines, size, again, timeout, text)
        if not r2.ok:
            return r2, None
        r2.seconds += r.seconds
        r, cam = r2, r2.summary.get('camera', {})
    mmpx = None
    if note:
        if on_axis(note):
            mmpx = note['view_height_mm'] / size[1]
    elif not camera and view in FLAT and cam.get('distance'):
        # Ortho: the picture's height covers 2·d·tan(fov/2) mm (checked on a 40 mm cube: 554 px of 555).
        mmpx = 2 * cam['distance'] * math.tan(math.radians(cam.get('fov', FOV) / 2)) / size[1]
    finish(png, mmpx, size, whole=whole, crop=crop)
    return r, mmpx


# ----- a note's camera, as OpenSCAD's -----
FOV = 22.5   # degrees, OpenSCAD's field of view, top to bottom; an ortho picture is 2·d·tan(FOV/2) mm high


def _unit(v):
    n = math.sqrt(sum(x * x for x in v))
    if n < 1e-12:
        raise ValueError('length 0')
    return [x / n for x in v]


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def frame(cam):
    """A note camera's back, right and up: unit vectors. back points from the target to the camera; up is
    made square to it (the note keeps it to 3 decimals). ValueError when they don't make a camera."""
    if not all(math.isfinite(x) for k in ('position', 'target', 'up') for x in cam[k]):
        raise ValueError('far')
    b = _unit([p - t for p, t in zip(cam['position'], cam['target'])])
    if not all(math.isfinite(x) for x in b):
        raise ValueError('far')
    up = cam['up']
    u = _unit([x - _dot(up, b) * y for x, y in zip(up, b)])
    return b, _cross(u, b), u


def gimbal(cam):
    """OpenSCAD's --camera rotation (rx, ry, rz in degrees) for a note camera. OpenSCAD turns the scene by
    (90 - rx) about x, then -ry about y, then -rz about z, in the order a matrix Rx·Ry·Rz reads; its rows
    are the screen's right, the way the camera looks and the screen's up. So rx 0 looks down, rx 90 looks
    from the front, and ry tilts the picture. Checked by renders in test_render.py."""
    b, r, u = frame(cam)
    f = [-x for x in b]
    sy = max(-1.0, min(1.0, r[2]))
    oy = math.asin(sy)
    if math.hypot(r[0], r[1]) > 1e-6:     # not cos(oy): rounding leaves it at 2e-8 on a quarter turn
        oz = math.atan2(-r[1], r[0])
        ox = math.atan2(-f[2], u[2])
    else:          # tilted a quarter turn: x and z turn about the same line, so z takes 0
        oz = 0.0
        ox = math.atan2(f[0] * sy, f[1])
    angles = [90 - math.degrees(ox), -math.degrees(oy), -math.degrees(oz)]
    return tuple(0.0 if abs(a) < 1e-9 else a for a in angles)


def note_args(cam):
    """OpenSCAD's arguments for a note camera: orthographic, from the camera's direction with its tilt,
    at the distance whose picture is view_height_mm high. The note's position is a made-up far point;
    only its direction counts."""
    rx, ry, rz = gimbal(cam)
    d = cam['view_height_mm'] / (2 * math.tan(math.radians(FOV / 2)))
    nums = list(cam['target']) + [rx, ry, rz, d]
    return ['--camera=' + ','.join('%.10g' % v for v in nums), '--projection=ortho']


def on_axis(cam):
    # Looking straight along x, y or z (within about 0.8 degrees): lengths facing the camera are true.
    return max(abs(x) for x in frame(cam)[0]) >= 0.9999


def from_note(note, round_values=None, known=None):
    """A shot from a viewer note: its camera with the note's crop made part of it (the target moves to the
    crop's middle, the height is the crop's), the size in the picture's shape with 1600 px on the long
    side, its hidden and see-through parts and the values the person changed. Returns (shot, the part
    paths left out because the round no longer has them). Stops with plain words when it can't."""
    cam = note.get('camera') if isinstance(note, dict) else None
    if not isinstance(cam, dict) or not all(k in cam for k in ('position', 'target', 'up', 'view_height_mm')):
        raise SystemExit('this note has no 3D camera (a note from the research page or a note in words), so '
                         'it can\'t become a shot. Use a note saved in the viewer\'s 3D view, or write the '
                         'shot by hand: --camera ex,ey,ez,cx,cy,cz --name NAME --save-shot')
    cam = {k: cam[k] for k in ('position', 'target', 'up', 'view_height_mm')}
    check_camera(cam, 'the note')
    image = note.get('image') if isinstance(note.get('image'), dict) else {}
    crop = note.get('crop')
    if crop:
        ok = isinstance(crop, dict) and all(_number(crop.get(k)) for k in ('width', 'height', 'full_width')) \
            and all(_number(crop.get(k), 0) for k in ('x', 'y')) and _number(image.get('mm_per_px'))
        if not ok:
            raise SystemExit('this note\'s picture was cropped, and the note doesn\'t say how wide the whole '
                             'picture was (a note saved before the viewer kept it), so where the crop sat can\'t '
                             'be worked out. Save the note again in the viewer, or save it without a crop, then add "crop": [x, y, width, height] to the shot '
                             'in shots.json, as parts of the picture from 0 to 1')
        mmpx, full_w = image['mm_per_px'], crop['full_width']
        full_h = crop.get('full_height') if _number(crop.get('full_height')) else cam['view_height_mm'] / mmpx
        b, r, u = frame(cam)
        dx = (crop['x'] + crop['width'] / 2 - full_w / 2) * mmpx
        dy = -(crop['y'] + crop['height'] / 2 - full_h / 2) * mmpx
        shift = [dx * a + dy * c for a, c in zip(r, u)]
        cam['target'] = [round(t + s, 4) for t, s in zip(cam['target'], shift)]
        cam['position'] = [round(p + s, 4) for p, s in zip(cam['position'], shift)]
        cam['view_height_mm'] = round(crop['height'] * mmpx, 4)
        aspect = crop['width'] / crop['height']
    elif _number(image.get('width')) and _number(image.get('height')):
        aspect = image['width'] / image['height']
    else:
        aspect = 4 / 3
    side = 1600
    size = [side, max(1, round(side / aspect))] if aspect >= 1 else [max(1, round(side * aspect)), side]
    shot = {'camera': cam}
    parts = note.get('parts') if isinstance(note.get('parts'), dict) else {}
    dropped = []
    for key, src in (('hide', 'hidden'), ('see_through', 'see_through')):
        paths = [p for p in parts.get(src) or [] if isinstance(p, str)]
        if known is not None:
            dropped += [p for p in paths if not _known(p, known)]
            paths = [p for p in paths if _known(p, known)]
        if paths:
            shot[key] = paths
    values = note.get('customizer_changed')
    if isinstance(values, dict):
        changed = dict(values)
    else:
        # A note from before the viewer kept customizer_changed: every value that isn't the note's own.
        values = note.get('customizer_values')
        base = note.get('params') if isinstance(note.get('params'), dict) else (round_values or {})
        changed = {k: v for k, v in values.items() if base.get(k) != v} if isinstance(values, dict) else {}
    if changed:
        shot['values'] = changed
        if shot.get('hide') or shot.get('see_through'):
            raise SystemExit('this note shows changed values (%s) and hidden or see-through parts; a shot draws '
                             'the design for values and the round\'s meshes for hiding, not both. Run a round '
                             'with those values (-D) and take the note again there' % ', '.join(sorted(changed)))
    if size != list(DEFAULT_SIZE):
        shot['size'] = size
    return shot, dropped


def _real(v):
    # A plain number a picture can use: not true/false, not NaN or infinite, not too big for a float.
    return isinstance(v, (int, float)) and not isinstance(v, bool) and scad.readable(v)


def _number(v, low=None):
    # A real number over 0 (or at least low).
    return _real(v) and (v > 0 if low is None else v >= low)


def _known(path, leaves):
    # A path is known when it is one of the parts, or a group some of them are in.
    return any(p == path or p.startswith(path + ' / ') for p in leaves)


# The Cornfield color scheme's background (measured on a 2026.10.11 picture).
BACKGROUND = (255, 255, 229)


def fill(png, size, margin=0.9):
    """How much closer the camera should go so the model fills `margin` of the frame (centered on the
    frame's middle, as --autocenter puts it): over 1 is closer, under 1 farther (the model touches the
    edge, so part of it may be cut off). None when it is close enough already."""
    with Image.open(png) as f:     # closed at once: finish() writes the same file
        im = f.convert('RGB')
    if im.width > size[0]:
        im = im.reduce(im.width // size[0])    # the big drawing, looked at the size it ends up
    px, w, h = im.load(), im.width, im.height
    xs = [x for x in range(w) for y in range(0, h, 4) if px[x, y] != BACKGROUND]
    if not xs:
        return None
    ys = [y for y in range(h) for x in range(0, w, 4) if px[x, y] != BACKGROUND]
    if min(xs) == 0 or max(xs) == w - 1 or min(ys) == 0 or max(ys) == h - 1:
        return 0.6
    cx, cy = w / 2.0, h / 2.0
    half_w = max(abs(min(xs) - cx), abs(max(xs) + 1 - cx), 1)
    half_h = max(abs(min(ys) - cy), abs(max(ys) + 1 - cy), 1)
    k = min(margin * cx / half_w, margin * cy / half_h)
    return k if (k > 1.1 or k < 0.97) else None


def finish(png, mmpx, size, whole=False, crop=None):
    # The background turns white while the drawing is still big and its pixels exact, then it shrinks
    # to size, smoothly. Then the crop to the model plus a margin, and the scale bar. whole keeps the
    # whole frame; crop ([x, y, w, h], parts of the picture) cuts that piece in place of the crop to the model.
    with Image.open(png) as f:
        im = f.convert('RGB')
    model = ImageChops.difference(im, Image.new('RGB', im.size, BACKGROUND)).convert('L').point(
        lambda v: 255 if v else 0)
    im = Image.composite(im, Image.new('RGB', im.size, (255, 255, 255)), model)
    if im.size != tuple(size):
        im = im.resize(tuple(size), Image.LANCZOS)
        model = model.resize(tuple(size), Image.BOX)
    box = None if whole or crop else model.getbbox()
    if crop:
        x, y, w, h = crop
        im = im.crop((round(x * im.width), round(y * im.height), round((x + w) * im.width),
                      round((y + h) * im.height)))
    if box:
        l, t, r, b = box
        m = int(max(r - l, b - t) * PAD) + 10
        im = im.crop((max(l - m, 0), max(t - m, 0), min(r + m, im.width), min(b + m, im.height)))
    if mmpx:
        # The bar goes in a strip of its own under the picture, never over the model.
        framed = Image.new('RGB', (im.width, im.height + 60), (255, 255, 255))
        framed.paste(im, (0, 0))
        im = framed
        bar(im, mmpx)
    im.save(png)


def nice(mm):
    # The round length (1, 2 or 5 times a power of ten) at or below mm.
    k = 10 ** math.floor(math.log10(mm))
    for f in (5, 2, 1):
        if f * k <= mm:
            return f * k
    return k


def bar(im, mmpx):
    d = ImageDraw.Draw(im)
    length = nice(im.width * mmpx / 4)
    w = int(round(length / mmpx))
    x0, y = 20, im.height - 24
    d.rectangle([x0, y - 4, x0 + w, y], fill=(0, 0, 0))
    for x in (x0, x0 + w):
        d.rectangle([x, y - 12, x + 1, y], fill=(0, 0, 0))
    try:
        font = ImageFont.truetype('/System/Library/Fonts/Helvetica.ttc', 18)
    except OSError:
        font = ImageFont.load_default()
    d.text((x0 + w + 10, y - 18), '%g mm' % length, fill=(0, 0, 0), font=font)


def shoot_all(path, outdir, views=('iso', 'front', 'top', 'side'), part=None, defines=(), size=(1600, 1200),
              prefix=None, jobs=4, timeout=None):
    """The usual set of views of the design or one part. Returns [(png, Result)]."""
    os.makedirs(outdir, exist_ok=True)
    d = list(defines) + ([('part', part)] if part else [])
    stem = prefix or (part if part and part != 'all' else 'model')
    wrong = [v for v in views if v not in VIEWS]
    if wrong:
        raise SystemExit('no view called %s; the views are %s' % (', '.join(wrong), ', '.join(VIEWS)))
    # A view asked for twice is shot once: two threads drawing one png would race.
    todo = [(v, os.path.join(outdir, '%s_%s.png' % (stem, v))) for v in dict.fromkeys(views)]
    def one(t):
        # One view that breaks (Pillow, a full disk) fails alone; the others are still drawn.
        try:
            return t[1], shoot(path, t[1], t[0], d, size, timeout=timeout)[0]
        except (SystemExit, Exception) as e:
            r = scad.Result()
            r.warnings = [str(e) or type(e).__name__]
            return t[1], r
    with ThreadPoolExecutor(jobs) as ex:
        return list(ex.map(one, todo))


# ----- saved shots: pictures/shots.json -----
SHOT_KEYS = ('name', 'view', 'camera', 'part', 'hide', 'see_through', 'values', 'size', 'crop', 'from_note')
LIST_KEYS = ('design', 'shots')
DEFAULT_SIZE = (1600, 1200)
VALUE_NAME = re.compile(r'^\$?[A-Za-z_][A-Za-z0-9_]*$')
SCENE_LINE = re.compile(r'^(?:color\((?P<color>[^()]*)\) )?(?P<move>multmatrix\(\[[^()]*\]\) )?'
                        r'import\((?P<path>"(?:\\.|[^"\\])*")\);$')
SEE_THROUGH = 0.3      # how much of a see-through part shows
GHOST = '"#d8d8d0"'     # a see-through part's color when the scene gives it none


def same_file(name):
    # Names a Mac takes as one file: capitals and the two ways to write an accent are the same.
    return unicodedata.normalize('NFC', name).casefold()


def _float(s):
    v = float(s)
    if not math.isfinite(v):
        raise ValueError('%s is too big for a picture' % s)
    return v


def _finite(s):
    raise ValueError('%s isn\'t a number a picture can use' % s)


def check_rel(name, what):
    """A path under a folder: relative, "/" between folders, no "..", no empty part, no backslash, no
    control characters. Stops with plain words when it isn't one."""
    bad = (not isinstance(name, str) or not name or name.startswith('/') or '\\' in name
           or any(ord(c) < 32 or c == '\x7f' for c in name) or re.match(r'^[A-Za-z]:', name)
           or any(part in ('', '.', '..') for part in name.split('/')))
    if bad:
        raise SystemExit('%s %s: write a path under the folder, with "/" between folders, like gallery/iso: '
                         'no "..", no "/" at the start or end, no backslash' % (what, json.dumps(name)))
    return name


def check_camera(cam, who):
    """A shot's camera: {eye, target} or {position, target, up, view_height_mm}, with numbers."""
    def vec(v):
        return isinstance(v, list) and len(v) == 3 and all(_real(x) for x in v)
    words = ('%s: camera is {"eye": [x, y, z], "target": [x, y, z]}, or a note\'s {"position", "target", "up", '
             '"view_height_mm"}, each a list of 3 numbers and the height in mm' % who)
    if not isinstance(cam, dict) or set(cam) not in ({'eye', 'target'}, {'position', 'target', 'up', 'view_height_mm'}):
        raise SystemExit(words)
    if not all(vec(cam[k]) for k in cam if k != 'view_height_mm'):
        raise SystemExit(words)
    if 'eye' in cam:
        if cam['eye'] == cam['target']:
            raise SystemExit('%s: the camera\'s eye and target are the same point; move the eye back' % who)
        return
    if not _number(cam['view_height_mm']):
        raise SystemExit('%s: the camera\'s view_height_mm is how tall the picture is in mm; make it over 0' % who)
    try:
        frame(cam)
    except ValueError as e:
        if str(e) == 'far':
            raise SystemExit('%s: the camera\'s numbers are too big to draw; save the note again, or bring '
                             'position and target nearer the design' % who)
        raise SystemExit('%s: the camera\'s position is its target, or its up points the way it looks, so '
                         'the picture has no direction. Save the note again, or fix position and up' % who)


def check_shot(shot, n):
    """One shot of a list, checked. Stops with the shot's name and what is wrong."""
    who = 'shot %d' % (n + 1)
    if not isinstance(shot, dict):
        raise SystemExit('%s: each shot is {"name": ..., "view": ...} or {"name": ..., "camera": ...}' % who)
    if isinstance(shot.get('name'), str):
        who = 'shot %s' % json.dumps(shot['name'])
    for k in shot:
        if k not in SHOT_KEYS:
            raise SystemExit('%s: no key called %s. The keys are %s' % (who, json.dumps(k), ', '.join(SHOT_KEYS)))
    if 'name' not in shot:
        raise SystemExit('%s: give it a "name", the picture\'s path under the list\'s folder, like gallery/iso' % who)
    check_rel(shot['name'], who + ': name')
    if ('view' in shot) == ('camera' in shot):
        raise SystemExit('%s: give it one of "view" (%s) or "camera"' % (who, ', '.join(VIEWS)))
    if 'view' in shot and shot['view'] not in VIEWS:
        raise SystemExit('%s: no view called %s; the views are %s' % (who, json.dumps(shot['view']), ', '.join(VIEWS)))
    if 'camera' in shot:
        check_camera(shot['camera'], who)
    if 'part' in shot and not (isinstance(shot['part'], str) and shot['part']):
        raise SystemExit('%s: part is the name of one printable part, like "lid"' % who)
    for k in ('hide', 'see_through'):
        if k in shot and not (isinstance(shot[k], list) and all(isinstance(p, str) and p for p in shot[k])):
            raise SystemExit('%s: %s is a list of part paths from view.json, like ["lid", "box / red"]' % (who, k))
    if 'values' in shot:
        v = shot['values']
        if not isinstance(v, dict) or not all(isinstance(k, str) and VALUE_NAME.match(k) for k in v) or \
                any(isinstance(x, dict) for x in v.values()):
            raise SystemExit('%s: values is {"name": value, ...}, the design\'s values by name, as -D takes them'
                             % who)
        bad = sorted(k for k, x in v.items() if not scad.readable(x))
        if bad:
            raise SystemExit('%s: values %s: OpenSCAD can\'t read this number (not a number, infinite or too big). '
                             'Write a plain number' % (who, ', '.join(bad)))
        if (v or 'part' in shot) and (shot.get('hide') or shot.get('see_through')):
            raise SystemExit('%s: a shot with values or a part draws the design, so it can\'t also hide parts or '
                             'show them see-through (those take the round\'s meshes). Run a round with those '
                             'values first, or leave out hide and see_through' % who)
    if 'part' in shot and (shot.get('hide') or shot.get('see_through')):
        raise SystemExit('%s: a shot of one part draws the design, so it can\'t also hide parts or show them '
                         'see-through. Leave out part, or hide and see_through' % who)
    if 'size' in shot:
        z = shot['size']
        if not (isinstance(z, list) and len(z) == 2 and all(isinstance(x, int) and not isinstance(x, bool)
                                                            and 0 < x <= MAX_SIDE for x in z)):
            raise SystemExit('%s: size is [width, height] in whole pixels, each 1 to %d' % (who, MAX_SIDE))
    if 'crop' in shot:
        c = shot['crop']
        if not (isinstance(c, list) and len(c) == 4 and all(_number(x, 0) for x in c) and c[2] > 0 and c[3] > 0
                and c[0] + c[2] <= 1 + 1e-9 and c[1] + c[3] <= 1 + 1e-9):
            raise SystemExit('%s: crop is [x, y, width, height], parts of the picture from 0 to 1, like '
                             '[0.25, 0.25, 0.5, 0.5] for the middle; x + width and y + height at most 1' % who)
        w, h = shot.get('size') or DEFAULT_SIZE
        if c[2] * w < 8 or c[3] * h < 8:
            raise SystemExit('%s: crop %s keeps less than 8 pixels of the %dx%d picture: make it bigger, or '
                             'make size bigger' % (who, json.dumps(c), w, h))
    if 'from_note' in shot and not isinstance(shot['from_note'], str):
        raise SystemExit('%s: from_note is the note\'s path, like notes/2026-12-18_120300.json' % who)


def read_shots(path):
    """The shot list at path, checked: {"design"?: ..., "shots": [...]}. Stops with plain words when it
    can't be read or a shot is wrong, so a typo never drops a crop without a word."""
    scad.plain_folders(files=[path])
    try:
        with open(path, encoding='utf8') as f:
            data = json.load(f, parse_constant=_finite, parse_float=_float)
    except FileNotFoundError:
        raise SystemExit('%s: no such file. Save a shot with --save-shot to start one' % path)
    except (OSError, ValueError) as e:
        raise SystemExit('%s can\'t be read as JSON (%s). Fix it, or move it away and save the shots again'
                         % (path, e))
    if not isinstance(data, dict) or not isinstance(data.get('shots'), list):
        raise SystemExit('%s: write it as {"shots": [{"name": ..., "view": ...}, ...]}' % path)
    for k in data:
        if k not in LIST_KEYS:
            raise SystemExit('%s: no key called %s at the top. The keys are %s' % (path, json.dumps(k),
                                                                                ', '.join(LIST_KEYS)))
    if 'design' in data:
        check_rel(data['design'], '%s: design' % path)
    seen = {}
    for n, shot in enumerate(data['shots']):
        try:
            check_shot(shot, n)
        except SystemExit as e:
            raise SystemExit('%s: %s' % (path, e))
        key = same_file(shot['name'])
        if key in seen:
            raise SystemExit('%s: two shots are called %s and %s; names that differ only in capitals are the '
                             'same file on a Mac. Rename one' % (path, json.dumps(seen[key]), json.dumps(shot['name'])))
        seen[key] = shot['name']
    # A picture and a folder can't share a path: shot "x" is x.png, which shot "x.png/y" needs as a folder.
    pngs = {same_file(n + '.png'): n for n in seen.values()}
    for name in seen.values():
        parts = name.split('/')
        for i in range(1, len(parts)):
            other = pngs.get(same_file('/'.join(parts[:i])))
            if other is not None:
                raise SystemExit('%s: shot %s is the picture %s.png, which shot %s needs as a folder. Rename one'
                                 % (path, json.dumps(other), other, json.dumps(name)))
    return data


def safe_png(base, name):
    """base/name.png, with each folder on the way made if missing. Stops when the base, a folder on the way
    or the picture is a link or anything not plain: a project from elsewhere can ship one, and writing
    through a link reaches outside the project."""
    check_rel(name, 'name')
    p = base
    for part in [None] + name.split('/')[:-1]:
        if part:
            p = os.path.join(p, part)
        try:
            m = os.lstat(p).st_mode
        except FileNotFoundError:
            os.makedirs(p, exist_ok=True)
            continue
        if not stat.S_ISDIR(m):
            raise SystemExit("%s is a link, a FIFO or another file that isn't plain, so this doesn't use it. "
                             "Move it away and run this again" % p)
    png = os.path.join(base, name + '.png')
    scad.plain_folders(files=[png])
    return png


def is_scene(path):
    """True when path is a picture scene as a round writes it (out/scene.scad): only imports of meshes in
    their colors. -D and --part change nothing in one."""
    try:
        with open(path, encoding='utf8') as f:
            lines = [l.strip() for l in f if l.strip()]
    except (OSError, UnicodeDecodeError):
        return False
    return bool(lines) and all(SCENE_LINE.match(l) for l in lines)


def leaves(parts, at=''):
    # view.json's part tree as {"group / part": stl}, the paths the viewer's tree and notes use.
    out = {}
    for p in parts if isinstance(parts, list) else []:
        if not isinstance(p, dict) or not isinstance(p.get('name'), str):
            continue
        path = at + ' / ' + p['name'] if at else p['name']
        if isinstance(p.get('stl'), str):
            out[path] = p['stl']
        out.update(leaves(p.get('children'), path))
    return out


def scene_text(scene, project, view, hide=(), see_through=()):
    """The scene's text with the hidden parts left out and the see-through ones faded."""
    parts = leaves(view.get('parts'))
    wrong = [p for p in list(hide) + list(see_through) if not _known(p, parts)]
    if wrong:
        raise SystemExit('no part called %s in view.json. The parts are its "parts" paths, as the viewer\'s '
                         'tree shows them, like %s' % (', '.join(json.dumps(p) for p in wrong),
                                                       ', '.join(json.dumps(p) for p in list(parts)[:3])))
    by_file = {os.path.normcase(os.path.normpath(os.path.join(project, stl))): path for path, stl in parts.items()}
    here = os.path.dirname(os.path.abspath(scene))
    hit = lambda path, among: any(path == p or path.startswith(p + ' / ') for p in among)
    out = []
    with open(scene, encoding='utf8') as f:
        for line in f:
            m = SCENE_LINE.match(line.strip())
            if not m:
                out.append(line.rstrip('\n'))
                continue
            path = by_file.get(os.path.normcase(os.path.normpath(os.path.join(here, json.loads(m['path'])))))
            if path and hit(path, hide):
                continue
            if path and hit(path, see_through):
                line = 'color(%s, %g) %simport(%s);' % (m['color'] or GHOST, SEE_THROUGH, m['move'] or '', m['path'])
            out.append(line.rstrip('\n'))
    return '\n'.join(out) + '\n'


class Project:
    """Where a shot's files are: FILE (a scene or a design), the project folder (the one holding out/ when
    FILE is a round's scene in out/, else FILE's own, as scad_run takes it), its pictures/ and view.json,
    and the design to draw for values."""

    def __init__(self, file, design=None):
        self.file = file
        here = os.path.dirname(os.path.abspath(file))
        self.scene = file if is_scene(file) else None
        # A design kept in a folder that happens to be called out is its own project, as for scad_run.
        self.project = os.path.dirname(here) if self.scene and os.path.basename(here) == 'out' else here
        self.pictures = os.path.join(self.project, 'pictures')
        self.listed = design          # the list's "design", from the project folder

    def design(self):
        """The design file for a shot with values or a part."""
        if self.listed:
            p = os.path.join(self.project, check_rel(self.listed, 'design'))
        elif not self.scene:
            p = self.file
        else:
            info = os.path.join(self.project, 'out', 'shown.json')
            try:
                scad.plain_folders(files=[info])
                with open(info, encoding='utf8') as f:
                    rel = json.load(f)['design']
            except (OSError, ValueError, KeyError, TypeError):
                raise SystemExit('a shot with values or a part draws the design file, and there is no '
                                 'out/shown.json to name it. Add "design": "my_design.scad" at the top of the '
                                 'shot list, or run a round')
            p = os.path.join(self.project, check_rel(rel, 'out/shown.json: design'))
        # A design the list or out/shown.json names is the project's: a linked folder on the way would draw
        # a file from elsewhere.
        if (self.listed or self.scene) and not inside(p, self.project):
            raise SystemExit('%s is outside the project %s: name a design file inside it' % (p, self.project))
        scad.plain_folders(files=[p])
        if not os.path.isfile(p):
            raise SystemExit('%s: no such design file. Fix "design" at the top of the shot list' % p)
        return p

    def view(self):
        p = os.path.join(self.project, 'view.json')
        scad.plain_folders(files=[p])
        try:
            with open(p, encoding='utf8') as f:
                v = json.load(f)
        except (OSError, ValueError):
            raise SystemExit('hide and see_through need the round\'s view.json, and there is none to read. '
                             'Run a round first')
        return v if isinstance(v, dict) else {}


def take(shot, where, outdir, timeout=None):
    """Draws one shot into outdir/name.png. Returns (png, scad.Result, mm per pixel or None)."""
    png = safe_png(outdir, shot['name'])
    size = tuple(shot.get('size', DEFAULT_SIZE))
    hide, see = shot.get('hide') or [], shot.get('see_through') or []
    path, text, defines = where.file, None, []
    if shot.get('values') or 'part' in shot:
        if not scad.manifold():
            raise SystemExit('a shot with values or a part draws the design itself, and only OpenSCAD with the '
                             'Manifold backend (2025 or newer) keeps its colors there. Update OpenSCAD, or set '
                             'those values in the design and run a round, then take the shot without them')
        path = where.design()
        defines = list((shot.get('values') or {}).items()) + ([('part', shot['part'])] if 'part' in shot else [])
    elif hide or see:
        if not where.scene:
            raise SystemExit('hide and see_through take the round\'s meshes: give out/scene.scad as the file')
        text = scene_text(where.scene, where.project, where.view(), hide, see)
    cam = shot.get('camera')
    if cam and 'eye' in cam:
        r, mmpx = shoot(path, png, defines=defines, size=size, timeout=timeout, whole=True, crop=shot.get('crop'),
                        camera=','.join('%.10g' % v for v in cam['eye'] + cam['target']), text=text)
    elif cam:
        r, mmpx = shoot(path, png, defines=defines, size=size, timeout=timeout, note=cam, crop=shot.get('crop'),
                        text=text)
    else:
        r, mmpx = shoot(path, png, shot['view'], defines, size, timeout=timeout, crop=shot.get('crop'), text=text)
    return png, r, mmpx


def cost(shots):
    # The line said before shots that draw the design: those are full renders, and slow on a big model.
    n = sum(1 for s in shots if s.get('values') or 'part' in s)
    if not n:
        return None
    views = sum(1 for s in shots if (s.get('values') or 'part' in s) and 'view' in s)
    return ('%s the design itself (values or a part), a full render each%s'
            % ('1 of these shots draws' if n == 1 else '%d of these shots draw' % n,
               '; a named view of it can take up to 5' if views else ''))


def take_all(shots, where, outdir, jobs=4, timeout=None):
    """Draws the shots, jobs at a time. Returns [(png or name, Result)]; one that breaks fails alone."""
    def one(shot):
        try:
            png, r, _ = take(shot, where, outdir, timeout)
            return png, r
        except (SystemExit, Exception) as e:
            r = scad.Result()
            r.warnings = [str(e) or type(e).__name__]
            return shot['name'], r
    with ThreadPoolExecutor(max(1, jobs)) as ex:
        return list(ex.map(one, shots))


def dump(data):
    """The list as text: the top keys, then one shot to a line, so a change shows as one line."""
    head = ''.join(' %s: %s,\n' % (json.dumps(k), json.dumps(v, ensure_ascii=False))
                   for k, v in data.items() if k != 'shots')
    shots = ',\n'.join('  ' + json.dumps(s, ensure_ascii=False) for s in data['shots'])
    return '{\n%s "shots": [\n%s\n ]\n}\n' % (head, shots) if shots else '{\n%s "shots": []\n}\n' % head


try:
    import fcntl
except ImportError:
    fcntl = None
try:
    import msvcrt
except ImportError:
    msvcrt = None


def save_shots(pictures, shots, design=None):
    """Adds each shot to pictures/shots.json, or replaces the one of the same name (capitals aside), keeping
    the others and their order. Locked, then written whole through a temp file, so two saves at once keep
    both and a stopped save never leaves half a list. design: the list's "design", set when it has none."""
    import time
    os.makedirs(pictures, exist_ok=True)
    scad.plain_folders(files=[os.path.join(pictures, '.shots.lock')])
    path = os.path.join(pictures, 'shots.json')
    fd = os.open(os.path.join(pictures, '.shots.lock'), os.O_RDWR | os.O_CREAT | getattr(os, 'O_NOFOLLOW', 0), 0o644)
    try:
        if fcntl:
            fcntl.flock(fd, fcntl.LOCK_EX)
        elif msvcrt:
            while True:
                try:
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    time.sleep(0.05)
        data = read_shots(path) if os.path.lexists(path) else {'shots': []}
        if design and data.get('design', design) != design:
            raise SystemExit('%s draws its shots with values from %s, and this one is of %s. Keep one design '
                             'to a list, or save this shot from %s' % (path, data['design'], design, data['design']))
        if design:
            data = dict([('design', design)] + [(k, v) for k, v in data.items() if k != 'design'])
        for shot in shots:
            shot = {k: shot[k] for k in SHOT_KEYS if k in shot}
            check_shot(shot, 0)
            at = [i for i, s in enumerate(data['shots']) if same_file(s['name']) == same_file(shot['name'])]
            if at:
                data['shots'][at[0]] = shot
            else:
                data['shots'].append(shot)
        tmp_fd, tmp = tempfile.mkstemp(prefix='.shots-', suffix='.json', dir=pictures)
        try:
            with os.fdopen(tmp_fd, 'w', encoding='utf8') as f:
                f.write(dump(data))
            os.chmod(tmp, 0o644)        # a temp file starts readable by its owner only
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
    finally:
        os.close(fd)        # lets go of the lock
    return path


def inside(folder, base):
    # Inside base once links are followed. Inside it as written but not once followed: a link on the
    # way, which is said as such, in place of a puzzling "not in pictures/".
    def under(x, y):
        return x == y or x.startswith(y.rstrip(os.sep) + os.sep)
    if under(os.path.realpath(folder), os.path.realpath(base)):
        return True
    if any(under(os.path.abspath(folder), y) for y in (os.path.abspath(base), os.path.realpath(base))):
        raise SystemExit("%s goes through a folder that is a link, a FIFO or another file that isn't plain, "
                         "so this doesn't use it. Give a plain folder inside %s." % (folder, base))
    return False


def rel_name(png, pictures):
    # A picture's path under pictures/, "/" between folders, without .png: its shot's name.
    return os.path.relpath(os.path.realpath(png), os.path.realpath(pictures))[:-4].replace(os.sep, '/')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('scad')
    ap.add_argument('outdir', nargs='?', help='the pictures\' folder; pictures/ with --save-shot')
    ap.add_argument('--part')
    ap.add_argument('--views', default=None, help='iso,front,top,side when left out')
    ap.add_argument('-D', action='append', default=[], help='name=value, OpenSCAD syntax')
    ap.add_argument('--size', default=None, help='1600x1200 when left out')
    ap.add_argument('--camera')
    ap.add_argument('--name', default=None, help='the close-up\'s file name, close_up when left out')
    ap.add_argument('--timeout', type=scad.seconds, default=scad.TIMEOUT, help='seconds for each render')
    ap.add_argument('--shots', nargs='+', metavar=('LIST', 'NAME'),
                    help='take the shots in LIST again (pictures/shots.json), all or the ones named')
    ap.add_argument('--save-shot', action='store_true', help='add the pictures drawn to pictures/shots.json')
    ap.add_argument('--shot-from-note', metavar='NOTE', help='a viewer note\'s camera as a shot: drawn and saved')
    ap.add_argument('--jobs', type=scad.jobs, default=4, help='pictures drawn at once with --shots')
    a = ap.parse_args()
    try:
        size = tuple(int(x) for x in (a.size or '1600x1200').lower().split('x'))
        assert len(size) == 2 and min(size) > 0
    except (ValueError, AssertionError):
        raise SystemExit('--size %s: give width x height in pixels, like 1600x1200' % a.size)
    if max(size) > MAX_SIDE:
        raise SystemExit('--size %s: at most %d pixels a side' % (a.size, MAX_SIDE))
    defines = scad.parse_defines(a.D)
    where = Project(a.scad)
    if (a.D or a.part) and where.scene:
        raise SystemExit('%s holds the round\'s meshes, so -D and --part change nothing in it. Give the design '
                         'file instead (-D and --part draw it, a full render), or set the values in the design '
                         'and run a round' % a.scad)
    if a.shots:
        return retake(a, where)
    if a.shot_from_note:
        return note_shot(a, where)
    save = a.save_shot
    if save and a.outdir and not inside(a.outdir, where.pictures):
        raise SystemExit('--save-shot keeps its list in the project\'s pictures/ (%s), so the pictures go in '
                         'there too: leave out OUTDIR, or give a folder inside it' % where.pictures)
    outdir = a.outdir or (where.pictures if save else None)
    if not outdir:
        raise SystemExit('give OUTDIR, the folder for the pictures, or --save-shot to put them in pictures/ '
                         'and add them to pictures/shots.json')
    scad.plain_folders(where.pictures if save else outdir, outdir)
    values = {k: v for k, v in defines}
    design = file_design(where, a.part, values) if save else None
    if a.camera:
        try:
            nums = [float(x) for x in a.camera.split(',')]
            assert len(nums) == 6 and all(math.isfinite(x) for x in nums)
        except (ValueError, AssertionError):
            raise SystemExit('--camera %s: give ex,ey,ez,cx,cy,cz, six numbers: the eye, then the point it '
                             'looks at' % a.camera)
        name = a.name or 'close_up'
        png = safe_png(outdir, name)
        r, _ = shoot(a.scad, png, defines=defines + ([('part', a.part)] if a.part else []), size=size,
                     camera=a.camera, timeout=a.timeout, whole=True)
        print(png if r.ok else 'FAILED: %s' % r.why())
        if r.ok and save:
            nums = [int(x) if x.is_integer() else x for x in nums]
            shot = dict(name=rel_name(png, where.pictures), camera={'eye': nums[:3], 'target': nums[3:]})
            say_saved(where, [extras(shot, a.part, values, size)], design)
        sys.exit(0 if r.ok else 1)
    views = (a.views or 'iso,front,top,side').split(',')
    bad, good = 0, []
    for png, r in shoot_all(a.scad, outdir, views, a.part, defines, size, timeout=a.timeout):
        print(png if r.ok else 'FAILED %s: %s' % (png, r.why()))
        bad += not r.ok
        if r.ok:
            # The view's name may hold "_" (iso_back): take it from the list, longest first.
            view = next(v for v in sorted(views, key=len, reverse=True) if png.endswith('_%s.png' % v))
            good.append(extras(dict(name=rel_name(png, where.pictures), view=view), a.part, values, size))
    if save and good:
        say_saved(where, good, design)
    sys.exit(1 if bad else 0)


def extras(shot, part, values, size):
    # A shot's part, values and size, in the list's order of keys; the size only when it isn't the usual.
    if part:
        shot['part'] = part
    if values:
        shot['values'] = values
    if tuple(size) != DEFAULT_SIZE:
        shot['size'] = list(size)
    return shot


def list_design(pictures):
    """The "design" of the list in pictures/, None when it has none or there is no list yet."""
    path = os.path.join(pictures, 'shots.json')
    return read_shots(path).get('design') if os.path.lexists(path) else None


def file_design(where, part, values):
    # The design to name in the list, when a shot with values or a part was drawn from a design file that
    # isn't the round's: a retake from out/scene.scad then draws the same file. Called before drawing, so a
    # list that names another design stops it there: its retakes would draw that one.
    if not (part or values) or where.scene:
        return None
    rel = os.path.relpath(os.path.realpath(where.file), os.path.realpath(where.project)).replace(os.sep, '/')
    if rel == '..' or rel.startswith('../') or os.path.isabs(rel):
        raise SystemExit('%s is outside the project %s (it\'s a link to %s), so a list can\'t name it: save the '
                         'shot from a design file inside the project' % (where.file, where.project, rel))
    listed = list_design(where.pictures)
    if listed is not None:
        if listed != rel:
            raise SystemExit('%s draws its shots with values from %s, and this one is of %s. Keep one design '
                             'to a list, or save this shot from %s' % (
                                 os.path.join(where.pictures, 'shots.json'), listed, rel, listed))
        return rel
    try:
        with open(os.path.join(where.project, 'out', 'shown.json'), encoding='utf8') as f:
            if json.load(f).get('design') == rel:
                return None
    except (OSError, ValueError, AttributeError):
        pass
    return rel


def say_saved(where, shots, design=None):
    path = save_shots(where.pictures, shots, design)
    shown = os.path.relpath(path)
    for s in shots:
        print('saved as %s in %s' % (json.dumps(s['name']), shown))
    scene = os.path.join(where.project, 'out', 'scene.scad')
    file = where.file if where.scene or not os.path.isfile(scene) else scene
    print('take them again after a change: scad_pictures.py %s --shots %s' % (os.path.relpath(file), shown))


def retake(a, where):
    for flag, given in (('OUTDIR', a.outdir), ('--views', a.views), ('--camera', a.camera), ('--name', a.name),
                        ('--size', a.size), ('--save-shot', a.save_shot), ('--shot-from-note', a.shot_from_note),
                        ('-D', a.D), ('--part', a.part)):
        if given:
            raise SystemExit('--shots takes each picture as its shot in the list says, so %s isn\'t used with it. '
                             'Change the shot in the list, or save it again with --save-shot' % flag)
    lst, names = a.shots[0], a.shots[1:]
    outdir = os.path.dirname(os.path.abspath(lst))
    # The list's pictures and the design it names are the project's: one from elsewhere would mix two.
    if not inside(outdir, where.pictures):
        raise SystemExit('%s isn\'t in the project\'s pictures/ (%s): --shots takes the list there, as '
                         '--save-shot keeps it' % (lst, where.pictures))
    data = read_shots(lst)
    where.listed = data.get('design')
    shots = data['shots']
    if names:
        have = {same_file(s['name']): s for s in shots}
        wrong = [n for n in names if same_file(n) not in have]
        if wrong:
            raise SystemExit('no shot called %s in %s. The shots are %s' % (
                ', '.join(wrong), lst, ', '.join(s['name'] for s in shots) or 'none yet'))
        shots = [have[same_file(n)] for n in dict.fromkeys(names)]
    scad.plain_folders(outdir)
    said = cost(shots)
    if said:
        print(said)
    bad = 0
    for png, r in take_all(shots, where, outdir, a.jobs or os.cpu_count() or 4, a.timeout):
        print(png if r.ok else 'FAILED %s: %s' % (png, r.why()))
        bad += not r.ok
    sys.exit(1 if bad else 0)


def note_shot(a, where):
    for flag, given in (('--views', a.views), ('--camera', a.camera), ('--size', a.size), ('-D', a.D),
                        ('--part', a.part)):
        if given:
            raise SystemExit('--shot-from-note takes the camera, parts and values from the note, so %s isn\'t '
                             'used with it. Change the shot in pictures/shots.json after, if you need to' % flag)
    if not a.name:
        raise SystemExit('--shot-from-note needs --name, the picture\'s path under pictures/, like gallery/as_seen')
    if a.outdir and not inside(a.outdir, where.pictures):
        raise SystemExit('a shot from a note goes in the project\'s pictures/ (%s): leave out OUTDIR, or give a '
                         'folder inside it' % where.pictures)
    outdir = a.outdir or where.pictures
    note_path = a.shot_from_note
    scad.plain_folders(files=[note_path])
    try:
        with open(note_path, encoding='utf8') as f:
            note = json.load(f, parse_constant=_finite, parse_float=_float)
    except (OSError, ValueError) as e:
        raise SystemExit('%s can\'t be read as a note (%s)' % (note_path, e))
    if not isinstance(note, dict):
        raise SystemExit('%s isn\'t a note from the viewer' % note_path)
    view = None
    try:
        view = where.view()
    except SystemExit:
        pass
    known = leaves(view.get('parts')) if view else None
    shot, dropped = from_note(note, (view or {}).get('params'), known)
    scad.plain_folders(where.pictures, outdir)
    png = safe_png(outdir, a.name)
    shot = dict(name=rel_name(png, where.pictures), **shot)
    if inside(note_path, where.project):
        shot['from_note'] = os.path.relpath(os.path.realpath(note_path), os.path.realpath(where.project)).replace(os.sep, '/')
    else:
        shot['from_note'] = os.path.basename(note_path)
    check_shot(shot, 0)
    # As --shots draws it: from the list's design when it names one, and a design that isn't the round's
    # is named in the list.
    where.listed = list_design(where.pictures)
    design = file_design(where, None, shot.get('values'))
    if dropped:
        print('left out %d hidden or see-through part%s the round no longer has: %s' % (
            len(dropped), 's' if len(dropped) > 1 else '', ', '.join(dropped)))
    said = cost([shot])
    if said:
        print(said)
    png, r, _ = take(shot, where, where.pictures, a.timeout)
    print(png if r.ok else 'FAILED: %s' % r.why())
    if r.ok:
        say_saved(where, [shot], design)
    sys.exit(0 if r.ok else 1)


if __name__ == '__main__':
    main()
