"""Pictures of a .scad design: preview mode (the only mode that shows colors), on a white background,
cropped to the model, with a scale bar on the flat views (rule SCAD-20).

Views: iso (a corner view, no scale bar: its lengths shrink with the angle), front, top, side. All are
orthographic, so in front, top and side views one mm is the same number of pixels everywhere, and the
bar is true for anything facing the camera. A sketch drawn over one of those turns into numbers.

Usage: scad_pictures.py design.scad OUTDIR [--part NAME] [--views iso,front,top,side] [-D name=value ...]
       [--size 1600x1200] [--camera ex,ey,ez,cx,cy,cz --name close_up]
"""
import argparse, math, os, sys
from concurrent.futures import ThreadPoolExecutor
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scad

# OpenSCAD's rotation for each view (degrees about x, y, z), its own "gimbal" camera.
VIEWS = {'iso': (55, 0, 25), 'front': (90, 0, 0), 'top': (0, 0, 0), 'side': (90, 0, 90),
         'back': (90, 0, 180), 'bottom': (180, 0, 0), 'iso_back': (55, 0, 205)}
FLAT = ('front', 'top', 'side', 'back', 'bottom')
PAD = 0.06


def shoot(path, png, view='iso', defines=(), size=(1600, 1200), camera=None, timeout=120):
    """One picture. Returns (scad.Result, mm per pixel or None). camera: 'ex,ey,ez,cx,cy,cz' for a close-up
    from a point (perspective, no scale bar)."""
    extra = ['--imgsize=%d,%d' % size, '--colorscheme=Cornfield']
    if camera:
        extra += ['--camera=' + camera, '--projection=perspective']
    else:
        rx, ry, rz = VIEWS[view]
        extra += ['--camera=0,0,0,%g,%g,%g,0' % (rx, ry, rz), '--viewall', '--autocenter', '--projection=ortho']
    r = scad.run(path, png, defines=defines, render=False, timeout=timeout, extra=extra)
    if not r.ok:
        return r, None
    cam = r.summary.get('camera', {})
    mmpx = None
    if not camera and view in FLAT and cam.get('distance'):
        # Ortho: the picture's height covers 2·d·tan(fov/2) mm (checked on a 40 mm cube: 554 px of 555).
        mmpx = 2 * cam['distance'] * math.tan(math.radians(cam.get('fov', 22.5) / 2)) / size[1]
    finish(png, mmpx)
    return r, mmpx


# The Cornfield color scheme's background (measured on a 2026.10.11 picture).
BACKGROUND = (255, 255, 229)


def finish(png, mmpx):
    # White background, crop to the model plus a margin, then the scale bar.
    im = Image.open(png).convert('RGB')
    bg = BACKGROUND  # the corner pixel can be the model in a close-up
    px = im.load()
    for y in range(im.height):
        for x in range(im.width):
            if px[x, y] == bg:
                px[x, y] = (255, 255, 255)
    box = Image.eval(im, lambda v: 255 - v).convert('L').point(lambda v: 255 if v > 8 else 0).getbbox()
    if box:
        l, t, r, b = box
        m = int(max(r - l, b - t) * PAD) + 10
        im = im.crop((max(l - m, 0), max(t - m, 0), min(r + m, im.width), min(b + m + (60 if mmpx else 0), im.height)))
    if mmpx:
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
              prefix=None, jobs=4):
    """The usual set of views of the design or one part. Returns [(png, Result)]."""
    os.makedirs(outdir, exist_ok=True)
    d = list(defines) + ([('part', part)] if part else [])
    stem = prefix or (part if part and part != 'all' else 'model')
    todo = [(v, os.path.join(outdir, '%s_%s.png' % (stem, v))) for v in views]
    with ThreadPoolExecutor(jobs) as ex:
        res = list(ex.map(lambda t: (t[1], shoot(path, t[1], t[0], d, size)[0]), todo))
    return res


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
    a = ap.parse_args()
    size = tuple(int(x) for x in a.size.split('x'))
    defines = [(n, scad.parse_value(v)) for n, v in (x.split('=', 1) for x in a.D)]
    if a.camera:
        png = os.path.join(a.outdir, a.name + '.png')
        os.makedirs(a.outdir, exist_ok=True)
        r, _ = shoot(a.scad, png, defines=defines + ([('part', a.part)] if a.part else []), size=size, camera=a.camera)
        print(png if r.ok else 'FAILED: %s' % r.why())
        sys.exit(0 if r.ok else 1)
    bad = 0
    for png, r in shoot_all(a.scad, a.outdir, a.views.split(','), a.part, defines, size):
        print(png if r.ok else 'FAILED %s: %s' % (png, r.why()))
        bad += not r.ok
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
