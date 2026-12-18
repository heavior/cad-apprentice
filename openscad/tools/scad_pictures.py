"""Pictures of a .scad design: a full render (with the Manifold backend it keeps the colors; without it,
the preview), drawn 4 times the size and shrunk, so edges are smooth and the preview's stray white specks
and gaps don't show. On a white background, zoomed and cropped to the model, with a scale bar on the flat
views (rule SCAD-21).

Views: iso (a corner view, no scale bar: its lengths shrink with the angle), front, top, side. All are
orthographic, so in front, top and side views one mm is the same number of pixels everywhere, and the
bar is true for anything facing the camera. A sketch drawn over one of those turns into numbers.

Usage: scad_pictures.py design.scad OUTDIR [--part NAME] [--views iso,front,top,side] [-D name=value ...]
       [--size 1600x1200] [--camera ex,ey,ez,cx,cy,cz --name close_up]
"""
import argparse, math, os, sys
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


def draw(path, png, defines, size, extra, timeout):
    """One OpenSCAD picture, SHARP times the size. A full render shows colors only with Manifold, and it
    has none of the preview's specks and gaps where shapes meet; an older OpenSCAD gets the preview."""
    big = ['--imgsize=%d,%d' % (size[0] * SHARP, size[1] * SHARP), '--colorscheme=Cornfield']
    return scad.run(path, png, defines=defines, render=scad.manifold(), timeout=timeout, extra=big + extra)


def shoot(path, png, view='iso', defines=(), size=(1600, 1200), camera=None, timeout=None):
    """One picture. Returns (scad.Result, mm per pixel or None). camera: 'ex,ey,ez,cx,cy,cz' for a close-up
    from a point (perspective, no scale bar). timeout: seconds for each render, scad.TIMEOUT when None."""
    need_pillow()
    timeout = timeout or scad.TIMEOUT
    if camera:
        extra = camera_args(camera)
    else:
        rx, ry, rz = VIEWS[view]
        extra = ['--camera=0,0,0,%g,%g,%g,0' % (rx, ry, rz), '--viewall', '--autocenter', '--projection=ortho']
    r = draw(path, png, defines, size, extra, timeout)
    if not r.ok:
        return r, None
    cam = r.summary.get('camera', {})
    # --viewall fits the model's bounding sphere, so a long model's end view is a sliver (60 px wide for a
    # 1.4 m bridge). Shoot again from closer, at the same center, so the model fills the frame. A sliver
    # measures to a pixel or two, so check each new shot and correct it: closer when there's room, farther
    # when the model touches the frame's edge, until it fills about 90% of it.
    for _ in range(0 if camera else 4):
        zoom = fill(png, size)
        if not zoom or not cam.get('distance') or not cam.get('translation'):
            break
        again = ['--projection=ortho', '--camera=%s,%g,%g,%g,%g' % (
            ','.join('%g' % v for v in cam['translation']), rx, ry, rz, cam['distance'] / zoom)]
        r2 = draw(path, png, defines, size, again, timeout)
        if not r2.ok:
            return r2, None
        r2.seconds += r.seconds
        r, cam = r2, r2.summary.get('camera', {})
    mmpx = None
    if not camera and view in FLAT and cam.get('distance'):
        # Ortho: the picture's height covers 2·d·tan(fov/2) mm (checked on a 40 mm cube: 554 px of 555).
        mmpx = 2 * cam['distance'] * math.tan(math.radians(cam.get('fov', 22.5) / 2)) / size[1]
    finish(png, mmpx, size)
    return r, mmpx


# The Cornfield color scheme's background (measured on a 2026.10.11 picture).
BACKGROUND = (255, 255, 229)


def fill(png, size, margin=0.9):
    """How much closer the camera should go so the model fills `margin` of the frame (centered on the
    frame's middle, as --autocenter puts it): over 1 is closer, under 1 farther (the model touches the
    edge, so part of it may be cut off). None when it is close enough already."""
    im = Image.open(png).convert('RGB')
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


def finish(png, mmpx, size):
    # The background turns white while the drawing is still big and its pixels exact, then it shrinks
    # to size, smoothly. Then the crop to the model plus a margin, and the scale bar.
    im = Image.open(png).convert('RGB')
    model = ImageChops.difference(im, Image.new('RGB', im.size, BACKGROUND)).convert('L').point(
        lambda v: 255 if v else 0)
    im = Image.composite(im, Image.new('RGB', im.size, (255, 255, 255)), model)
    if im.size != tuple(size):
        im = im.resize(tuple(size), Image.LANCZOS)
        model = model.resize(tuple(size), Image.BOX)
    box = model.getbbox()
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
    todo = [(v, os.path.join(outdir, '%s_%s.png' % (stem, v))) for v in views]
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


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('scad')
    ap.add_argument('outdir')
    ap.add_argument('--part')
    ap.add_argument('--views', default='iso,front,top,side')
    ap.add_argument('-D', action='append', default=[], help='name=value, OpenSCAD syntax')
    ap.add_argument('--size', default='1600x1200')
    ap.add_argument('--camera')
    ap.add_argument('--name', default='close_up')
    ap.add_argument('--timeout', type=float, default=scad.TIMEOUT, help='seconds for each render')
    a = ap.parse_args()
    try:
        size = tuple(int(x) for x in a.size.lower().split('x'))
        assert len(size) == 2 and min(size) > 0
    except (ValueError, AssertionError):
        raise SystemExit('--size %s: give width x height in pixels, like 1600x1200' % a.size)
    if max(size) > MAX_SIDE:
        raise SystemExit('--size %s: at most %d pixels a side' % (a.size, MAX_SIDE))
    defines = scad.parse_defines(a.D)
    scad.plain_folders(a.outdir)
    if a.camera:
        png = os.path.join(a.outdir, a.name + '.png')
        os.makedirs(a.outdir, exist_ok=True)
        r, _ = shoot(a.scad, png, defines=defines + ([('part', a.part)] if a.part else []), size=size, camera=a.camera,
                     timeout=a.timeout)
        print(png if r.ok else 'FAILED: %s' % r.why())
        sys.exit(0 if r.ok else 1)
    bad = 0
    for png, r in shoot_all(a.scad, a.outdir, a.views.split(','), a.part, defines, size, timeout=a.timeout):
        print(png if r.ok else 'FAILED %s: %s' % (png, r.why()))
        bad += not r.ok
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
