"""Browser tests for pictures.py: pictures of a project taken in the viewer.

Run from this folder (needs uv):

    uv run -q --with playwright==1.61.0 python -m unittest test_pictures

Each test gets a copy of sample/ or a project of boxes of its own. The sample's parts:

    plate  (-40, -25, 0) .. (40, 25, 6)      grey
    post   (-28, -8, 6) .. (-12, 8, 50)      blue, a cylinder, r 8
    bar    (-20, -5, 38) .. (30, 5, 46)      yellow   } the group "Arm"
    hook   (24, -5, 22) .. (30, 5, 38)       green    }
"""
import json
import math
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from PIL import Image

import pictures
import make_sample
from test_viewer import SAMPLE, PLATE, POST


def box(im, keep):
    """The box (left, top, right, bottom) of the pixels keep(r, g, b) is true for, or None."""
    mask = Image.new('L', im.size, 0)
    px, mp = im.load(), mask.load()
    for y in range(im.height):
        for x in range(im.width):
            if keep(*px[x, y]):
                mp[x, y] = 255
    return mask.getbbox()


def model(r, g, b):
    return min(r, g, b) < 235


def red(r, g, b):
    return r > 150 and g < 90 and b < 90


def yellow(r, g, b):
    return r > 150 and g > 110 and b < 110 and r - b > 60


def green(r, g, b):
    return g > r + 15 and g > b + 15


def blue(r, g, b):
    return b > r + 25


def longest_dark_run(im):
    # The scale bar: the longest row of black pixels (the label's letters are short).
    px, best = im.load(), 0
    for y in range(im.height):
        n = 0
        for x in range(im.width):
            n = n + 1 if sum(px[x, y]) < 60 else 0
            best = max(best, n)
    return best


def nice(mm):
    k = 10 ** math.floor(math.log10(mm))
    return next((f * k for f in (5, 2, 1) if f * k <= mm), k)


class Pictures(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='pictures-')
        self.out = os.path.join(self.dir, 'out')

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def sample(self):
        p = os.path.join(self.dir, 'sample')
        shutil.copytree(SAMPLE, p, ignore=shutil.ignore_patterns('notes'))
        return p

    def boxes(self, parts):
        """A project of boxes: parts is [(name, color, (x0, y0, z0, x1, y1, z1))]."""
        p = os.path.join(self.dir, 'boxes')
        os.makedirs(os.path.join(p, 'stl'))
        items = []
        for name, color, b in parts:
            make_sample.write(Path(p, 'stl', name + '.stl'), make_sample.box(*b))
            items.append({'name': name, 'stl': 'stl/%s.stl' % name, 'color': color})
        Path(p, 'view.json').write_text(json.dumps({'title': 'boxes', 'parts': items}))
        return p

    def shoot(self, project, shots):
        made = pictures.shoot(project, self.out, shots, log=lambda s: None)
        return {os.path.basename(png)[:-4]: (png, err) for png, err in made}

    def test_views_of_the_whole_model(self):
        # Each view fits the model, cropped tight; the flat ones get a scale bar in a strip below.
        p = self.sample()
        before = {f: os.path.getmtime(os.path.join(r, f)) for r, _, fs in os.walk(p) for f in fs}
        made = self.shoot(p, [{'view': v} for v in ('iso', 'front', 'side', 'top')])
        self.assertEqual(sorted(made), ['front', 'iso', 'side', 'top'])
        sizes = {'front': (80, 50), 'side': (50, 50), 'top': (80, 50)}
        for name, (png, err) in made.items():
            self.assertIsNone(err, name)
            im = Image.open(png).convert('RGB')
            self.assertAlmostEqual(im.width, pictures.LONG, delta=2, msg=name + ': the long side is LONG px')
            if name == 'iso':
                self.assertIsNone(box(im.crop((0, im.height - 40, im.width, im.height)), lambda r, g, b: r + g + b < 60),
                                  'no scale bar under an iso view')
                continue
            # The model's box, above the strip, has the model's own shape.
            strip = max(60, round(60 * max(1, min(im.width, 3000) / 1000)))
            l, t, r, b = box(im.crop((0, 0, im.width, im.height - strip)), model)
            w, h = sizes[name]
            self.assertAlmostEqual((r - l) / (b - t), w / h, delta=0.03 * w / h, msg=name)
            self.assertGreater(l, 0, name + ': a margin left')
            self.assertGreater(t, 0, name + ': a margin on top')
            # The bar: black, a round length, as long as that length is at the model's scale.
            run = longest_dark_run(im.crop((0, im.height - strip, im.width, im.height)))
            self.assertGreater(run, 100, name + ': a scale bar')
            length = run * w / (r - l)
            self.assertAlmostEqual(length, nice(length * 1.02), delta=0.04 * length, msg=name)
        front = Image.open(made['front'][0]).convert('RGB')
        for color in (blue, yellow, green):
            self.assertIsNotNone(box(front, color), 'the parts keep their colors: ' + color.__name__)
        after = {f: os.path.getmtime(os.path.join(r, f)) for r, _, fs in os.walk(p) for f in fs}
        self.assertEqual(before, after, 'the project is not changed')

    def test_show_and_hide(self):
        p = self.sample()
        made = self.shoot(p, [{'name': 'post', 'view': 'front', 'show': [POST]},
                              {'name': 'no_arm', 'view': 'front', 'hide': ['Arm']},
                              {'name': 'all', 'view': 'front'}])
        post = Image.open(made['post'][0]).convert('RGB')
        self.assertIsNone(box(post, yellow))
        self.assertIsNone(box(post, green))
        l, t, r, b = box(post.crop((0, 0, post.width, post.height - 60)), model)
        self.assertAlmostEqual((r - l) / (b - t), 16 / 44, delta=0.02, msg='the fit is the post alone')
        self.assertAlmostEqual(post.height, pictures.LONG + 60, delta=2, msg='a tall picture: LONG px high')
        no_arm = Image.open(made['no_arm'][0]).convert('RGB')
        self.assertIsNone(box(no_arm, yellow))
        self.assertIsNotNone(box(no_arm, blue))
        self.assertIsNotNone(box(Image.open(made['all'][0]).convert('RGB'), yellow),
                             'a later shot shows the parts view.json shows again')

    def test_close_up(self):
        p = self.sample()
        made = self.shoot(p, [{'name': 'close', 'eye': [70, -70, 60], 'at': [0, 0, 30], 'size': [800, 600],
                               'crop': False},
                              {'name': 'cropped', 'eye': [300, -300, 250], 'at': [0, 0, 25], 'size': [800, 600]}])
        close = Image.open(made['close'][0]).convert('RGB')
        self.assertEqual(close.size, (800, 600))
        self.assertIsNotNone(box(close, blue))
        cropped = Image.open(made['cropped'][0]).convert('RGB')
        self.assertLess(cropped.width, 800, 'a far close-up is cropped to the model')
        self.assertIsNotNone(box(cropped, blue))

    def test_bad_shots(self):
        p = self.sample()
        made = self.shoot(p, [{'name': 'ghost', 'view': 'iso', 'show': ['No such part']},
                              {'name': 'ok', 'view': 'iso', 'show': [PLATE]}])
        self.assertIn('No such part', made['ghost'][1])
        self.assertIn(PLATE, made['ghost'][1], 'the error lists the parts')
        self.assertFalse(os.path.exists(made['ghost'][0]))
        self.assertIsNone(made['ok'][1], 'one bad shot does not stop the others')
        with self.assertRaises(pictures.Failed):
            self.shoot(p, [{'view': 'frnt'}])

    def test_long_model_fills_the_end_view(self):
        # A bar ten times longer than wide, seen from its end: a square that fills the picture.
        p = self.boxes([('bar', 'red', (0, 0, 0, 40, 400, 40))])
        made = self.shoot(p, [{'view': 'front'}])
        im = Image.open(made['front'][0]).convert('RGB')
        l, t, r, b = box(im, red)
        self.assertGreater(r - l, 0.8 * pictures.LONG)
        self.assertAlmostEqual((r - l) / (b - t), 1, delta=0.02)

    def test_thin_model_never_cut_off_and_bar_below_it(self):
        # Long thin bars from the front: never cut off, and the scale bar's strip is under the model.
        for length in (1400, 2620):
            p = self.boxes([('bar%d' % length, 'red', (-length / 2, -10, -10, length / 2, 10, 10))])
            made = self.shoot(p, [{'view': 'front'}])
            im = Image.open(made['front'][0]).convert('RGB')
            l, t, r, b = box(im, red)
            self.assertGreater(l, 0, 'cut off on the left at %d mm' % length)
            self.assertGreater(t, 0, 'cut off on top at %d mm' % length)
            self.assertLess(r, im.width, 'cut off on the right at %d mm' % length)
            self.assertLess(b, im.height - 60, 'the bar strip is under the model at %d mm' % length)
            self.assertAlmostEqual((r - l) / (b - t), length / 20, delta=length / 20 * 0.1)
            shutil.rmtree(p)


class Take(unittest.TestCase):
    def test_take_in_this_python(self):
        d = tempfile.mkdtemp(prefix='pictures-')
        try:
            made, why = pictures.take(str(SAMPLE), d, [{'name': 'x_iso', 'view': 'iso'}])
            self.assertIsNone(why)
            self.assertEqual([(os.path.join(d, 'x_iso.png'), None)], made)
            self.assertTrue(os.path.exists(made[0][0]))
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
