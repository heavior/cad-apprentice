"""Shared bits for the OpenSCAD tool tests: the tools on sys.path, small designs, temporary folders."""
import json, os, shutil, struct, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.join(os.path.dirname(HERE), 'tools')
TEMPLATE = os.path.join(os.path.dirname(HERE), 'template', 'design.scad')
sys.path.insert(0, TOOLS)

import scad  # noqa: E402

# The Hidden tab every design needs (rules SCAD-4 to SCAD-6), for one part with the colors given.
HIDDEN = '''/* [Hidden] */
part = "all";
parts = [%(parts)s];
colors = [%(colors)s];
$color_only = "";
$part_only = "";
module paint(c) if ($color_only == "" || $color_only == c) color(c) children();
module in_part(p) if (part == p || (part == "all" && ($part_only == "" || $part_only == p))) children();
'''


def design(top, body, parts='"box"', colors='["box", ["white"]]', hidden_extra=''):
    """A small design: top (favorites, with their tabs), the Hidden tab, then body."""
    return top + '\n' + HIDDEN % dict(parts=parts, colors=colors) + hidden_extra + '\n' + body + '\n'


def read_text(path):
    with open(path, encoding='utf8') as f:
        return f.read()


def rgb(png):
    """A picture's pixels, its file closed."""
    from PIL import Image
    with Image.open(png) as im:
        return im.convert('RGB')


def size_of(png):
    from PIL import Image
    with Image.open(png) as im:
        return im.size


def read_json(path):
    with open(path, encoding='utf8') as f:
        return json.load(f)


def has_openscad():
    try:
        scad.binary()
        return True
    except SystemExit:
        return False


needs_openscad = unittest.skipUnless(has_openscad(), 'OpenSCAD not found')
needs_bosl2 = unittest.skipUnless(has_openscad() and scad.bosl2_version(), 'OpenSCAD or BOSL2 not found')
try:
    import PIL                          # the pictures and the view colors need it; the kit's check asks for it
    needs_pillow = lambda test: test
except ImportError:
    needs_pillow = unittest.skip('Pillow is not installed')


class Folder(unittest.TestCase):
    """A test with its own temporary folder, removed after."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='scad-test-')

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def write(self, name, text):
        p = os.path.join(self.dir, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf8') as f:
            f.write(text)
        return p

    def template(self, name='design.scad'):
        p = os.path.join(self.dir, name)
        shutil.copy(TEMPLATE, p)
        return p


def cube_triangles(x0=0, y0=0, z0=0, s=10, flip=False):
    """The 12 triangles of a cube, faces pointing out (or in, with flip)."""
    c = [(x0 + s * i, y0 + s * j, z0 + s * k) for i in (0, 1) for j in (0, 1) for k in (0, 1)]
    v = lambda i, j, k: c[i * 4 + j * 2 + k]
    quads = [
        (v(0, 0, 0), v(0, 1, 0), v(1, 1, 0), v(1, 0, 0)),  # bottom, -z
        (v(0, 0, 1), v(1, 0, 1), v(1, 1, 1), v(0, 1, 1)),  # top, +z
        (v(0, 0, 0), v(1, 0, 0), v(1, 0, 1), v(0, 0, 1)),  # front, -y
        (v(0, 1, 0), v(0, 1, 1), v(1, 1, 1), v(1, 1, 0)),  # back, +y
        (v(0, 0, 0), v(0, 0, 1), v(0, 1, 1), v(0, 1, 0)),  # left, -x
        (v(1, 0, 0), v(1, 1, 0), v(1, 1, 1), v(1, 0, 1)),  # right, +x
    ]
    tris = []
    for a, b, cc, d in quads:
        for t in ((a, b, cc), (a, cc, d)):
            tris.append(t[::-1] if flip else t)
    return tris


def write_stl(path, tris):
    # A binary STL.
    with open(path, 'wb') as f:
        f.write(b'\0' * 80 + struct.pack('<I', len(tris)))
        for t in tris:
            f.write(struct.pack('<3f', 0, 0, 0))
            for p in t:
                f.write(struct.pack('<3f', *p))
            f.write(b'\0\0')
    return path
