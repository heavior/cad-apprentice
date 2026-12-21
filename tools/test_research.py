"""Tests for research_frames.py and research_page.py. Run from the kit folder:
python3 -m unittest discover tools
"""
import contextlib, datetime, io, json, os, re, shutil, struct, subprocess, sys, tempfile, unittest, zlib
from contextlib import redirect_stdout
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import research_frames, research_page  # noqa: E402
sys.path.pop(0)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'viewer'))
import testkey  # noqa: E402  (the notes key in a temporary home, to mark notes as made here)
from testkey import tearDownModule  # noqa: E402,F401  (no test touches the person's own key)


def every_picture_opens(page):
    """His rule of 2026-12-18, "EVERY SINGLE IMAGE MUST BE ENLARGABLE", on every page a test builds:
    each picture outside the large views sits in a label that opens it, so it opens in the file
    version too, which has no script."""
    boxed = page.count('<div class="box"')
    shown = len(re.findall(r'<label class="[^"]*" for="see-pic\d+"[^>]*><img ', page))
    if page.count('<img ') - boxed != shown:
        raise AssertionError('%d pictures, %d of them open large' % (page.count('<img ') - boxed, shown))


def _checked(f):
    def built(*a, **k):
        out = f(*a, **k)
        every_picture_opens(out[0] if isinstance(out, tuple) else out)
        return out
    return built


_BUILD = research_page.build
research_page.build = _checked(_BUILD)
sys.path.pop(0)


def tiny_png(path):
    """A valid 2x2 PNG, written by hand so the tests need no Pillow."""
    def chunk(tag, data):
        c = struct.pack('>I', len(data)) + tag + data
        return c + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)
    raw = b''.join(b'\x00' + b'\xff\x00\x00' * 2 for _ in range(2))
    with open(path, 'wb') as f:
        f.write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 2, 2, 8, 2, 0, 0, 0))
                + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))


SOURCES = '''# Sources: Test plane

- id: S01
  pass: 1
  kind: official
  trust: 1
  title: Maker's page <b>bold</b>
  link: https://example.com/plane
  read: 2026-12-17
  gives: drawing, wingspan
  files: [references/S01-01-top.png]

- id: S02
  pass: 2
  kind: photo
  trust: 4
  title: Owner photo
  link: https://example.com/owner
  read: 2026-12-17
  gives: nose close-up
  files: [references/S02-01-nose.png]
'''

SPEC = '''# Spec: Test plane

object: test_plane
also_called: Flugzeug
purpose: display model
units: mm
axes: x forward, z up

## Parts

- id: P01
  name: fuselage
  color: white
  refs: [references/S01-01-top.png]
  closeup: [references/S02-01-nose.png]

## Features

- id: F01
  part: P01
  name: nose cone
  kind: shape
  level: 1
  refs: [references/S02-01-nose.png]
  says: pointed

## Sizes

- id: Z01
  what: wingspan
  value: 7.9 m
  mm: 7900
  from: S01
  trust: 1
  how: stated on the maker's page

## Gaps

- the cockpit inside: no picture
'''


CAMERAS = {'S01-01-top.png': {'method': 'drawing', 'view': 'top'},
           'S02-01-nose.png': {'by_eye': {'az': 30, 'el': 10, 'roll': 0}}}

VIEW = {'parts': [{'name': 'Airframe', 'children': [{'name': 'Wing', 'stl': 'w.stl'}, {'name': 'Wing', 'stl': 'w2.stl'}]},
                  {'name': 'Canopy', 'stl': 'c.stl'}],
        'params': {'canopy_angle': {'value': 0}}}


def make_folder(root, sources=SOURCES, spec=SPEC, pictures=('S01-01-top.png', 'S02-01-nose.png'), cameras=CAMERAS,
                view=None):
    folder = os.path.join(root, 'research')
    os.makedirs(os.path.join(folder, 'references'))
    for name in pictures:
        tiny_png(os.path.join(folder, 'references', name))
    for name, text in (('sources.md', sources), ('spec.md', spec)):
        with open(os.path.join(folder, name), 'w', encoding='utf-8') as f:
            f.write(text)
    for path, data in ((os.path.join(folder, 'cameras.json'), cameras), (os.path.join(root, 'view.json'), view)):
        if data is not None:
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(data, f)
    return folder


def run_page(folder):
    out = io.StringIO()
    with redirect_stdout(out):
        code = research_page.main([folder])
    return code, out.getvalue()


class Page(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_good_folder_writes_the_page(self):
        folder = make_folder(self.tmp)
        code, out = run_page(folder)
        self.assertEqual(code, 0, out)
        with open(os.path.join(folder, 'index.html'), encoding='utf-8') as f:
            page = f.read()
        for ident in ('S01', 'S02', 'P01', 'F01', 'Z01'):
            self.assertIn('id="%s"' % ident, page)
        self.assertIn('href="#S01"', page)
        self.assertIn('Maker&#x27;s page &lt;b&gt;bold&lt;/b&gt;', page)
        self.assertNotIn('<b>bold</b>', page)
        self.assertIn('the cockpit inside', page)
        srcs = re.findall(r'<img src="([^"]+)"', page)
        self.assertTrue(srcs)
        for s in srcs:
            self.assertFalse(os.path.isabs(s))
            self.assertTrue(os.path.isfile(os.path.join(folder, s)), s)
        self.assertNotIn('<script', page)
        self.assertIn('2 sources', out)

    def test_a_picture_not_traced_is_named_but_is_not_a_problem(self):
        # Rule DESIGN-33: every picture is traced; until then the page and the tool name each one.
        folder = make_folder(self.tmp)
        code, out = run_page(folder)
        self.assertEqual(code, 0, out)
        self.assertIn('not traced yet (tools/curves.py check, rule DESIGN-33): S01-01-top.png, S02-01-nose.png', out)
        with open(os.path.join(folder, 'index.html'), encoding='utf-8') as f:
            page = f.read()
        self.assertIn('Pictures traced: 0 of 2', page)
        self.assertIn('no edges yet', page)

    def test_problems_are_reported_and_the_page_still_written(self):
        sources = SOURCES.replace('S02\n  pass: 2', 'S01\n  pass: 2').replace('references/S02-01-nose.png', 'references/missing.png')
        spec = (SPEC.replace('part: P01', 'part: P99').replace('from: S01\n  trust: 1', 'from: estimate\n  trust: 2'))
        folder = make_folder(self.tmp, sources, spec)
        code, out = run_page(folder)
        self.assertEqual(code, 1)
        self.assertIn('duplicate id S01', out)
        self.assertIn('part \'P99\' is not a known part', out)
        self.assertIn('references/missing.png does not exist', out)
        self.assertIn('estimate cannot have trust better than 4', out)
        self.assertTrue(os.path.isfile(os.path.join(folder, 'index.html')))

    def test_an_id_the_page_uses_itself_is_a_problem(self):
        # A part, feature, source or size id is an element id on the page: one of the page's own would
        # take its place, so a link to it or a box keyed by it would find the wrong one.
        spec = SPEC.replace('- id: F01', '- id: overview').replace('- id: Z01', '- id: more-F01')
        folder = make_folder(self.tmp, spec=spec)
        code, out = run_page(folder)
        self.assertEqual(code, 1)
        self.assertIn('feature id overview is one the research page uses itself: give it another', out)
        self.assertIn('size id more-F01 is one the research page uses itself: give it another', out)

    def test_each_feature_keeps_its_own_more_box_and_each_fold_its_name(self):
        # Keyed by the feature, not by its place: a box opened stays with its feature when the page is
        # fetched again with a feature added above it. Folds by name, not by look: the traced fold looks
        # like the problems fold while pictures are left, and must not take its state or its button.
        spec = SPEC.replace('## Sizes', '- id: F02\n  part: P01\n  name: tail\n  kind: shape\n  level: 2\n'
                            '  refs: [references/S01-01-top.png]\n  says: swept\n\n## Sizes')
        folder = make_folder(self.tmp, spec=spec)
        code, out = run_page(folder)
        self.assertEqual(code, 0, out)
        with open(os.path.join(folder, 'index.html'), encoding='utf-8') as f:
            page = f.read()
        for f in ('F01', 'F02'):
            self.assertIn('<input type="checkbox" class="more" id="more-%s"><label class="says" for="more-%s">' % (f, f), page)
        self.assertNotIn('id="more-1"', page)
        self.assertIn('<details class="fold problems" data-fold="traced" open><summary>Pictures traced: 0 of 2', page)
        self.assertNotIn('data-fold="problems"', page)

    def test_missing_fields_and_bad_trust(self):
        sources = SOURCES.replace('  link: https://example.com/owner\n', '').replace('trust: 4', 'trust: 9')
        folder = make_folder(self.tmp, sources)
        code, out = run_page(folder)
        self.assertEqual(code, 1)
        self.assertIn('source S02 has no link', out)
        self.assertIn('not 1 to 5', out)

    def test_size_from_unknown_source(self):
        folder = make_folder(self.tmp, spec=SPEC.replace('from: S01', 'from: S42'))
        code, out = run_page(folder)
        self.assertEqual(code, 1)
        self.assertIn("neither a source nor estimate", out)

    def test_every_picture_opens_large_with_its_source(self):
        folder = make_folder(self.tmp)
        run_page(folder)
        with open(os.path.join(folder, 'index.html'), encoding='utf-8') as f:
            page = f.read()
        shown = re.findall(r'<label class="pic[^"]*" for="see-(pic\d+)"[^>]*><img src="([^"]+)"', page)
        # Every picture outside the large views is in such a label.
        self.assertEqual(len(shown), page.count('<img ') - page.count('<div class="box"'))
        self.assertTrue(shown)
        for n, src in shown:
            # A label, not a #hash link: a page shown from a data: URL (the Claude app's
            # file pane) sets no hash on a click, so .box:target never matched there.
            box = re.search(r'<input type="checkbox" class="pick" id="see-%s"><div class="box" id="%s">'
                            r'<label class="shut" for="see-%s" title="close"></label>'
                            r'<label class="x" for="see-%s" title="Close \(Esc\)">×</label><p><img src="([^"]+)"'
                            r'.*?</div>' % (n, n, n, n), page)
            self.assertTrue(box, n)
            self.assertEqual(box.group(1), src)
            if src.startswith('references/'):
                self.assertRegex(box.group(0), r'<a href="#S0[12]">S0[12]</a>, trust ')
        self.assertNotIn('source unknown', page)

    def test_a_picture_added_by_hand_opens_large_too(self):
        # His rule, 2026-12-18: "EVERY SINGLE IMAGE MUST BE ENLARGABLE". A research document beside spec.md
        # shows a figure, and links it too; another picture sits in figures/ with no document.
        folder = make_folder(self.tmp)
        os.makedirs(os.path.join(folder, 'figures'))
        for f in ('curves.png', 'loose.png'):
            tiny_png(os.path.join(folder, 'figures', f))
        with open(os.path.join(folder, 'tail.md'), 'w', encoding='utf-8') as f:
            f.write('# The tail and belly\n\nPicture: [figures/curves.png](figures/curves.png).\n\n'
                    '![the curves across the body](figures/curves.png)\n\nAnd [a photo](references/S01-01-top.png).\n')
        code, out = run_page(folder)
        self.assertEqual(code, 0, out)
        with open(os.path.join(folder, 'index.html'), encoding='utf-8') as f:
            page = f.read()
        docs = page[page.index('<section class="block card" id="docs">'):]
        docs = docs[:docs.index('</section>')]
        self.assertIn('<h3><a href="tail.md">The tail and belly</a> <span class="when">tail.md</span></h3>', docs)
        shown = re.findall(r'<label class="pic" for="see-(pic\d+)" title="([^"]+)"><img src="([^"]+)"', docs)
        self.assertEqual([s for _, _, s in shown], ['figures/curves.png', 'references/S01-01-top.png', 'figures/loose.png'])
        self.assertIn('<figcaption>the curves across the body</figcaption>', docs)
        for n, _, src in shown:
            self.assertRegex(page, r'<input type="checkbox" class="pick" id="see-%s"><div class="box" id="%s">'
                                   r'<label class="shut" for="see-%s" title="close"></label>'
                                   r'<label class="x" for="see-%s" title="Close \(Esc\)">×</label><p><img src="%s"'
                             % (n, n, n, n, re.escape(src)))
        # Every picture on the page, these too, is in a label that opens it large.
        self.assertEqual(len(re.findall(r'<label class="pic[^"]*" for="see-', page)),
                         page.count('<img ') - page.count('<div class="box"'))
        self.assertIn('<a class="row" href="#docs"><span class="name">Research notes</span><span class="when">2</span></a>',
                      page)

    def test_a_documents_picture_the_page_cannot_show_is_reported(self):
        folder = make_folder(self.tmp)
        os.makedirs(os.path.join(folder, 'notes-pics'))
        tiny_png(os.path.join(folder, 'notes-pics', 'a.png'))
        with open(os.path.join(folder, 'more.md'), 'w', encoding='utf-8') as f:
            f.write('![gone](figures/gone.png) ![elsewhere](notes-pics/a.png) ![out](../../x.png) '
                    '![web](https://example.com/p.jpg) ![drawn](figures/d.svg) [a page](other.md)\n')
        code, out = run_page(folder)
        self.assertEqual(code, 1)
        for line in ('more.md: picture figures/gone.png not found',
                     "more.md: picture notes-pics/a.png isn't one the page can show (put it in figures/ as a PNG, "
                     "JPEG, WebP or GIF, and name it from there: figures/a.png)",
                     "more.md: picture ../../x.png isn't one the page can show",
                     "more.md: picture figures/d.svg isn't one the page can show",
                     'more.md shows a picture from the web (https://example.com/p.jpg): save it in figures/'):
            self.assertIn(line, out)
        self.assertNotIn('other.md', out)

    def test_a_picture_from_no_source_is_reported(self):
        spec = SPEC.replace('references/S01-01-top.png', 'references/found.png', 1)
        folder = make_folder(self.tmp, spec=spec, pictures=('S01-01-top.png', 'S02-01-nose.png', 'found.png'))
        code, out = run_page(folder)
        self.assertEqual(code, 1)
        self.assertIn('references/found.png comes from no source', out)

    def test_a_photo_with_no_camera_is_reported(self):
        folder = make_folder(self.tmp, cameras={'S01-01-top.png': CAMERAS['S01-01-top.png']})
        code, out = run_page(folder)
        self.assertEqual(code, 1)
        self.assertIn('S02-01-nose.png has no entry in cameras.json', out)
        self.assertTrue(os.path.isfile(os.path.join(folder, 'index.html')))

    def test_none_needs_why(self):
        folder = make_folder(self.tmp, cameras=dict(CAMERAS, **{'S02-01-nose.png': {'method': 'none'}}))
        code, out = run_page(folder)
        self.assertEqual(code, 1)
        self.assertIn('S02-01-nose.png: method none needs why', out)

    def test_drawing_needs_view(self):
        folder = make_folder(self.tmp, cameras=dict(CAMERAS, **{'S01-01-top.png': {'method': 'drawing'}}))
        code, out = run_page(folder)
        self.assertEqual(code, 1)
        self.assertIn('S01-01-top.png: method drawing needs view', out)

    def test_nearest_view_is_gone(self):
        folder = make_folder(self.tmp, cameras=dict(CAMERAS, **{'S02-01-nose.png': {'method': 'nearest_view'}}))
        code, out = run_page(folder)
        self.assertEqual(code, 1)
        self.assertIn('S02-01-nose.png: method nearest_view is gone', out)

    def test_a_pose_key_that_is_not_a_parameter(self):
        nose = dict(CAMERAS['S02-01-nose.png'], pose={'canopy_angle': 30, 'gear_angle': 0})
        folder = make_folder(self.tmp, cameras=dict(CAMERAS, **{'S02-01-nose.png': nose}), view=VIEW)
        code, out = run_page(folder)
        self.assertEqual(code, 1)
        self.assertIn("S02-01-nose.png: pose gear_angle is not one of view.json's params", out)
        self.assertNotIn('pose canopy_angle', out)

    def test_a_model_path_view_json_does_not_have(self):
        spec = SPEC.replace('  color: white\n', '  color: white\n  model: [Airframe / Wing (2), Canopy, Airframe / Tail]\n')
        folder = make_folder(self.tmp, spec=spec, view=VIEW)
        code, out = run_page(folder)
        self.assertEqual(code, 1)
        self.assertIn('part P01: model Airframe / Tail is not a part or group in view.json', out)
        self.assertNotIn('model Canopy', out)
        self.assertNotIn('Wing (2) is not', out)

    def test_a_slider_that_is_not_a_parameter(self):
        spec = SPEC.replace('  says: pointed\n', '  says: pointed\n  slider: [canopy_angle, nose_angle]\n')
        folder = make_folder(self.tmp, spec=spec, view=VIEW)
        code, out = run_page(folder)
        self.assertEqual(code, 1)
        self.assertIn("feature F01: slider nose_angle is not one of view.json's params", out)
        self.assertNotIn('slider canopy_angle', out)

    def test_with_airframes_a_photo_needs_one_in_the_list(self):
        spec = SPEC.replace('## Parts', '## Airframes\n- **A1 The plane.**\n- **A2 The mock-up.** differs: wing\n\n## Parts')
        cams = {'S01-01-top.png': dict(CAMERAS['S01-01-top.png'], airframe='A1'),
                'S02-01-nose.png': dict(CAMERAS['S02-01-nose.png'])}
        folder = make_folder(self.tmp, spec=spec, cameras=cams)
        code, out = run_page(folder)
        self.assertEqual(code, 1)
        self.assertIn("S02-01-nose.png has no airframe (one of spec.md's ## Airframes: A1, A2)", out)
        self.assertNotIn('S01-01-top.png', out.split('not traced yet')[0])

    def test_with_airframes_an_artists_render_needs_none(self):
        spec = SPEC.replace('## Parts', '## Airframes\n- **A1 The plane.**\n\n## Parts')
        cams = {'S01-01-top.png': dict(CAMERAS['S01-01-top.png'], airframe='A1'),
                'S02-01-nose.png': {'method': 'none', 'why': 'an artist\'s render of the type'}}
        folder = make_folder(self.tmp, spec=spec, cameras=cams)
        code, out = run_page(folder)
        self.assertNotIn('no airframe', out)

    def test_an_airframe_that_is_a_list_is_a_problem_not_a_crash(self):
        spec = SPEC.replace('## Parts', '## Airframes\n- **A1 The plane.**\n\n## Parts')
        cams = {k: dict(v, airframe='A1') for k, v in CAMERAS.items()}
        cams['S02-01-nose.png']['airframe'] = ['A1']
        code, out = run_page(make_folder(self.tmp, spec=spec, cameras=cams))
        self.assertEqual(code, 1)
        self.assertIn('S02-01-nose.png: airframe must be one id, such as "A1"', out)

    def test_nan_or_infinity_in_cameras_json_is_a_problem(self):
        for word in ('NaN', 'Infinity', '-Infinity', '1e400'):
            folder = make_folder(os.path.join(self.tmp, word), cameras={})
            with open(os.path.join(folder, 'cameras.json'), 'w') as f:
                f.write('{"S01-01-top.png": {"method": "drawing", "view": "top"}, '
                        '"S02-01-nose.png": {"by_eye": {"az": %s, "el": 0, "roll": 0}}}' % word)
            code, out = run_page(folder)
            self.assertEqual(code, 1, word)
            self.assertIn('cameras.json: ', out)
            served = research_page.build(folder, served=True)[0]
            data = re.search(r'<script type="application/json" id="research-data">(.*?)</script>', served, re.S)
            json.loads(data.group(1), parse_constant=lambda s: self.fail('%s in the page: %s' % (s, word)))

    def test_a_picture_name_with_hash_question_or_percent_opens(self):
        names = ('S01-01-top#1.png', 'S02-01-nose? 50%.png')
        sources = SOURCES.replace('S01-01-top.png', names[0]).replace('S02-01-nose.png', names[1])
        spec = SPEC.replace('S01-01-top.png', names[0]).replace('S02-01-nose.png', names[1])
        cams = {names[0]: CAMERAS['S01-01-top.png'], names[1]: CAMERAS['S02-01-nose.png']}
        folder = make_folder(self.tmp, sources, spec, names, cams)
        for served in (False, True):
            page = research_page.build(folder, served=served)[0]
            self.assertIn('src="%sreferences/S01-01-top%%231.png' % ('/research/' if served else ''), page)
            self.assertIn('references/S02-01-nose%3F%2050%25.png', page)
            self.assertNotRegex(page, r'(src|href)="[^"]*(#1|\? 50%)\.png')

    def test_a_picture_no_source_lists_is_reported(self):
        folder = make_folder(self.tmp, pictures=('S01-01-top.png', 'S02-01-nose.png', 'dropped.png'))
        tiny_png(os.path.join(folder, 'top.png'))
        code, out = run_page(folder)
        self.assertIn("references/dropped.png: no source lists it, so the page doesn't show it", out)
        self.assertIn("problem: top.png: no source lists it", out)
        self.assertNotIn('S01-01-top.png: no source', out)

    def test_an_svg_picture_is_reported_not_shown_broken(self):
        folder = make_folder(self.tmp)
        os.makedirs(os.path.join(folder, 'renders'))
        with open(os.path.join(folder, 'renders', 'P01-side.svg'), 'w') as f:
            f.write('<svg xmlns="http://www.w3.org/2000/svg"/>')
        code, out = run_page(folder)
        self.assertIn("renders/P01-side.svg: an SVG picture isn't shown; save it as a PNG", out)
        with open(os.path.join(folder, 'index.html'), encoding='utf-8') as f:
            self.assertNotIn('P01-side.svg"', f.read())

    def test_an_airframe_not_in_the_list(self):
        spec = SPEC.replace('## Parts', '## Airframes\n- **A1 The plane.**\n\n## Parts')
        cams = {k: dict(v, airframe='A1') for k, v in CAMERAS.items()}
        cams['S02-01-nose.png']['airframe'] = 'A7'
        folder = make_folder(self.tmp, spec=spec, cameras=cams)
        code, out = run_page(folder)
        self.assertEqual(code, 1)
        self.assertIn("S02-01-nose.png: airframe A7 is not in spec.md's ## Airframes", out)

    def test_each_part_shows_its_latest_render_beside_its_photos(self):
        folder = make_folder(self.tmp)
        code, out = run_page(folder)
        with open(os.path.join(folder, 'index.html'), encoding='utf-8') as f:
            page = f.read()
        self.assertIn('Photos, each beside the model from the same camera', page)
        self.assertIn('Not drawn yet', page)
        self.assertIn('not confirmed yet', page)
        self.assertNotIn('Latest renders', page)
        self.assertIn('0 renders', out)
        os.makedirs(os.path.join(folder, 'renders'))
        for name, when in (('P01-side.png', 1000), ('P01-top.png', 2000), ('X9-side.png', 2000)):
            path = os.path.join(folder, 'renders', name)
            tiny_png(path)
            os.utime(path, (1765000000 + when, 1765000000 + when))
        spec = SPEC.replace('  color: white\n', '  color: white\n  confirmed: 2020-01-01\n')
        with open(os.path.join(folder, 'spec.md'), 'w', encoding='utf-8') as f:
            f.write(spec)
        code, out = run_page(folder)
        self.assertEqual(code, 1, out)
        self.assertIn('renders/X9-side.png: its name starts with no part id', out)
        self.assertIn('2 renders', out)
        with open(os.path.join(folder, 'index.html'), encoding='utf-8') as f:
            page = f.read()
        # After the pairs, newest first, each with the time it was rendered, and a click opens it large.
        self.assertLess(page.index('Photos, each beside'), page.index('Latest renders'))
        self.assertLess(page.index('src="renders/P01-top.png"'), page.index('src="renders/P01-side.png"'))
        latest = page[page.index('Latest renders'):]
        for name, when in (('top', 2000), ('side', 1000)):
            self.assertIn('<figcaption>%s</figcaption>' % research_page.stamp(1765000000 + when), latest)
        self.assertEqual(page.count('rendered 20'), 2)      # in each one's large view
        # No view.json: the renders are the model, and they are newer than the confirmation.
        self.assertIn('confirmed 2020-01-01, model changed since', page)
        self.assertNotIn('src="renders/X9-side.png"', page)

    def test_missing_files_exit_2(self):
        code, _ = run_page(self.tmp)
        self.assertEqual(code, 2)

    def test_the_page_is_never_written_through_a_link(self):
        # A project from elsewhere can hold index.html as a link to one of the person's files.
        folder = make_folder(self.tmp)
        outside = os.path.join(self.tmp, 'yours.txt')
        with open(outside, 'w') as f:
            f.write('keep me')
        page = os.path.join(folder, 'index.html')
        if os.path.lexists(page):
            os.remove(page)
        os.symlink(outside, page)
        run_page(folder)
        with open(outside) as f:
            self.assertEqual(f.read(), 'keep me')
        self.assertFalse(os.path.islink(page))
        with open(page, encoding='utf-8') as f:
            self.assertIn('<html', f.read())
        self.assertEqual([n for n in os.listdir(folder) if n.endswith('.tmp.html')], [])

    def test_a_spec_that_is_not_utf8_is_named_not_a_traceback(self):
        folder = make_folder(self.tmp)
        with open(os.path.join(folder, 'spec.md'), 'wb') as f:
            f.write(b'# Spec\n\xff\xfe not text\n')
        code, out = run_page(folder)
        self.assertEqual(code, 2)
        self.assertIn('spec.md in %s is not UTF-8 text' % folder, out)
        self.assertFalse(os.path.exists(os.path.join(folder, 'index.html')))

    def test_served_page_holds_the_viewers_import_map_byte_for_byte(self):
        # The server's policy lets only that map run, by the hash of its text.
        folder = make_folder(self.tmp)
        with open(os.path.join(os.path.dirname(HERE), 'viewer', 'index.html'), 'rb') as f:
            want = re.search(rb'<script type="importmap">.*?</script>', f.read(), re.S).group(0)
        page, bad, counts = research_page.build(folder, served=True)
        self.assertEqual(page.encode('utf-8').count(want), 1)
        self.assertIn('<script type="importmap">', page)
        self.assertIn('<script type="module" src="/research.js"></script>', page)
        # Its pictures under /research/; the rest as the file version.
        srcs = re.findall(r'<img src="([^"]+)"', page)
        self.assertTrue(srcs)
        for s in srcs:
            self.assertTrue(s.startswith('/research/'), s)
            self.assertTrue(os.path.isfile(os.path.join(folder, s[len('/research/'):])), s)
        filed = research_page.build(folder)
        self.assertNotIn('<script', filed[0])
        self.assertEqual((bad, counts), filed[1:])
        # The file version adds only its bar and "Print with ⌘P".
        bar = '<div id="filebar">%s</div>' % research_page.e(research_page.FILEBAR)
        self.assertEqual(filed[0].count(bar), 1)
        # The served page adds its script's look and data in the head; nothing else differs.
        self.assertEqual(page.count('<style id="served">'), 1)
        self.assertEqual(page.count('<script type="application/json" id="research-data">'), 1)
        bare = re.sub(r'<style id="served">.*?</style>|<script type="application/json" id="research-data">.*?</script>',
                      '', page, flags=re.S)
        self.assertEqual(re.sub(r'(src|href)="/research/', r'\1="', bare.replace(want.decode('utf-8'), '').replace(
            '<script type="module" src="/research.js"></script>', '')),
            filed[0].replace(bar, '').replace('<span class="when">Print with ⌘P</span>', ''))
        self.assertNotIn('Print with', page)


# A plane with a part for each state of a photo's check (D25), a part with no photos, and notes.
PHOTOS = ['S01-%02d-%s.png' % (i + 1, n) for i, n in enumerate(
    ['passed', 'stale', 'mockup', 'carried', 'settled', 'nomatch', 'open', 'fixed', 'none', 'canopy', 'found'])]

CHECKED_SOURCES = SOURCES.replace('files: [references/S01-01-top.png]',
                                  'files: [%s]' % ', '.join('references/' + f for f in PHOTOS))

CHECKED_SPEC = """# Spec: Test plane

object: test_plane
also_called: Flugzeug
purpose: display model

One plane built; the mock-up came first.

## Airframes

- **A1 The plane.**
- **A2 The first mock-up.** differs: mock wing

## Parts

- id: P01
  name: fuselage
  color: white
  model: [Airframe]
  refs: [%s]

- id: P02
  name: canopy
  color: clear
  model: [Canopy]
  refs: [references/S01-10-canopy.png]

- id: P03
  name: wing tips
  color: red

## Features

- id: F01
  part: P02
  name: canopy hinge
  kind: moving
  level: 1
  slider: [canopy_angle]
  range: 0 to 60 deg
  says: opens forward

- id: F02
  part: P01
  name: gear door
  kind: moving
  level: 2
  slider: [canopy_angle]
  says: drops down

## Sizes

- id: Z01
  what: wingspan
  value: 7.9 m
  mm: 7900
  from: S01
  trust: 1
  how: stated on the maker's page

## Gaps

- the cockpit inside: no picture
""" % ', '.join('references/' + f for f in PHOTOS[:9] + PHOTOS[10:])

T0 = '2026-12-10T10:00'


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f)


class Blocks(unittest.TestCase):
    """The page of step 3.1: each photo beside the model, its pose and check lines, the parts'
    status, the overview and the notes (D2, D3, D4, D8, D17, D18, D19, D25)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def stamps(self, *names):
        return {n: research_page.stl_stamp(os.path.join(self.tmp, n)) for n in names}

    def checked(self):
        """The plane, its view.json and STLs, cameras with checks and the matches they were made on."""
        for n in ('w.stl', 'c.stl'):
            with open(os.path.join(self.tmp, n), 'w') as f:
                f.write('solid x\nendsolid x\n')
        cams = {f: {'by_eye': {'az': 30, 'el': 10, 'roll': 0}, 'airframe': 'A1'} for f in PHOTOS}
        cams['S01-03-mockup.png']['airframe'] = 'A2'
        cams['S01-09-none.png'] = {'method': 'none', 'why': 'the inside of the hangar', 'airframe': 'A1'}
        cams['S01-02-stale.png']['pose'] = {'canopy_angle': 40}
        cams['S01-02-stale.png']['pose_from'] = 'the frame stands about 40 degrees off the sill'
        ok = {'result': 'passed', 'time': '2026-12-19T14:02', 'render': T0, 'differences': []}
        cams['S01-01-passed.png']['check'] = dict(ok)
        cams['S01-02-stale.png']['check'] = dict(ok)
        cams['S01-04-carried.png']['check'] = dict(ok, carried='2026-12-19T15:30')
        cams['S01-05-settled.png']['check'] = dict(ok, differences=[
            {'n': 1, 'what': 'a person in the seat', 'found': T0, 'settled': "people aren't modelled"}])
        cams['S01-06-nomatch.png']['check'] = dict(ok)
        cams['S01-07-open.png']['check'] = dict(ok, result='open', differences=[
            {'n': 1, 'what': 'the panel colour', 'found': T0, 'open': 'the sources disagree'}])
        cams['S01-08-fixed.png']['check'] = dict(ok, differences=[
            {'n': 1, 'what': 'the canopy frame was too thick', 'found': T0, 'fixed': 'model'}])
        cams['S01-08-fixed.png']['past'] = [
            {'result': 'passed', 'time': '2026-12-01T10:00', 'differences': [{'n': 9, 'what': 'old', 'fixed': 'model'}]},
            {'result': 'differences', 'time': '2026-12-09T10:00', 'differences': [
                {'n': 2, 'what': 'the camera sat 4 degrees low', 'fixed': 'camera'}]}]
        cams['S01-11-found.png']['check'] = dict(ok, result='differences', differences=[
            {'n': 1, 'what': 'the nose is too long', 'found': T0}])
        cams['S01-10-canopy.png']['check'] = dict(ok)
        view = {'parts': [{'name': 'Airframe', 'children': [{'name': 'Wing', 'stl': 'w.stl'}]},
                          {'name': 'Canopy', 'stl': 'c.stl'}], 'params': {'canopy_angle': {'value': 0}}}
        folder = make_folder(self.tmp, CHECKED_SOURCES, CHECKED_SPEC, ['S02-01-nose.png'] + PHOTOS, cams, view)
        for f, cam in cams.items():
            if cam.get('method') == 'none' or f == 'S01-06-nomatch.png':
                continue
            stem = os.path.join(folder, 'renders', 'match', f[:-4])
            os.makedirs(os.path.dirname(stem), exist_ok=True)
            tiny_png(stem + '.png')
            tiny_png(stem + '.checked.png')
            write_json(stem + '.json', {'camera': {k: cam[k] for k in research_page.CAMERA_KEYS if k in cam},
                                        'pose': cam.get('pose'), 'time': T0, 'seconds': 1,
                                        'stls': self.stamps('c.stl' if 'canopy' in f else 'w.stl')})
        # The model changed after the stale one was drawn.
        stale = os.path.join(folder, 'renders', 'match', 'S01-02-stale.json')
        with open(stale) as f:
            data = json.load(f)
        data['stls']['w.stl'] = '1-1'
        write_json(stale, data)
        return folder

    def note(self, folder, name, research, text='', picture=False, sign=True, **more):
        notes = os.path.join(folder, '..', 'notes')
        os.makedirs(notes, exist_ok=True)
        note = dict({'kind': 'research', 'text': text, 'research': research}, **more)
        if picture:
            tiny_png(os.path.join(notes, name + '.png'))
            note['picture'] = name + '.png'
        path = os.path.join(notes, name + '.json')
        write_json(path, note)
        if sign:
            testkey.sign(path)
        return path

    def page(self, folder):
        page, bad, counts = research_page.build(folder)
        return page

    def block(self, page, pid):
        return re.search(r'<section class="block card" id="%s">.*?</section>' % pid, page, re.S).group(0)

    def pair(self, page, photo):
        """The pair of a photo with its two lines."""
        i = page.index('<img src="references/%s"' % photo)
        start = page.rindex('<div class="pp', 0, i)
        return page[start:page.index('</div></div></div>', i) + 18]

    def test_a_photo_with_lines_stands_as_three_pictures(self):
        """The photo, the photo with its lines (renders/lines/, drawn by curves.py) and the match: rule DESIGN-40."""
        folder = self.checked()
        os.makedirs(os.path.join(folder, 'lines'))
        svg = os.path.join(folder, 'lines', 'S01-01-passed.svg')
        os.makedirs(os.path.join(folder, 'trace'))
        edges = os.path.join(folder, 'trace', 'edges_S01-01-passed.json')
        with open(edges, 'w') as f:
            f.write('{"chains": {}}')
        stamp = research_page.trace_stamp(ET.fromstring('<svg xmlns="http://www.w3.org/2000/svg"/>'), edges)
        with open(svg, 'w') as f:
            f.write('<svg xmlns="http://www.w3.org/2000/svg" data-stamp="%s"/>' % stamp)
        os.makedirs(os.path.join(folder, 'renders', 'lines'))
        tiny_png(os.path.join(folder, 'renders', 'lines', 'S01-01-passed.png'))
        pair = self.pair(self.block(self.page(folder), 'P01'), 'S01-01-passed.png')
        self.assertTrue(pair.startswith('<div class="pp three"><div class="pair three">'), pair[:80])
        pics = re.findall(r'<img src="([^"]+)"[^>]*?(?: style="([^"]*)")?>', pair)
        self.assertEqual([p[0] for p in pics],
                         ['references/S01-01-passed.png', 'renders/lines/S01-01-passed.png',
                          'renders/match/S01-01-passed.png'])
        self.assertEqual(pics[1][1], 'background:url(&quot;references/S01-01-passed.png&quot;) center/cover no-repeat')
        self.assertIn('<span class="tag">lines</span>', pair)
        # Served, the 2D viewer gets the lines as data too (renders/lines/<photo>.json) when curves.py wrote it.
        def shot():
            served, _, _ = research_page.build(folder, served=True)
            data = json.loads(re.search(r'id="research-data">(.*?)</script>', served, re.S).group(1))
            return next(x for p in data['parts'] for x in p['photos'] if x['file'].endswith('S01-01-passed.png'))
        self.assertRegex(shot()['lines'], r'^/research/renders/lines/S01-01-passed\.png\?v=\d+$')
        self.assertIsNone(shot()['traces'])
        lines_json = os.path.join(folder, 'renders', 'lines', 'S01-01-passed.json')
        with open(lines_json, 'w') as f:
            f.write('{"lines": []}')
        self.assertRegex(shot()['traces'], r'^/research/renders/lines/S01-01-passed\.json\?v=\d+$')
        os.remove(lines_json)
        with open(os.path.join(self.tmp, 'away.json'), 'w') as f:
            f.write('{"lines": []}')
        os.symlink(os.path.join(self.tmp, 'away.json'), lines_json)  # a link is no file of the research's
        self.assertIsNone(shot()['traces'])
        os.remove(lines_json)
        for rel, sent in (('renders/lines/S01-01-passed.json', True), ('renders/lines/S01-01-passed.JSON', True),
                          ('renders/lines/S01-01-passed.png', False), ('renders/S01-01-passed.json', False),
                          ('renders/lines/sub/x.json', False), ('renders/lines/../../cameras.json', False),
                          ('', False), (None, False)):
            self.assertIs(research_page.lines_data_sent(folder, rel), sent, rel)
        with open(svg, 'w') as f:                                   # the lines changed since fit drew them
            f.write('<svg xmlns="http://www.w3.org/2000/svg" data-stamp="%s"><path id="L01"/></svg>' % stamp)
        pair = self.pair(self.block(self.page(folder), 'P01'), 'S01-01-passed.png')
        self.assertIn('<span class="tag stale">lines changed since this picture: run curves.py fit</span>', pair)
        other = self.pair(self.block(self.page(folder), 'P01'), 'S01-02-stale.png')
        self.assertTrue(other.startswith('<div class="pp"><div class="pair">'))
        self.assertNotIn('renders/lines/', other)

    def test_how_sure_a_check_is_follows_its_line(self):
        check = {'result': 'passed', 'differences': [], 'confidence': {'n': 0.7, 'why': 'a small photo.'}}
        self.assertEqual(research_page.sure_words(check), ' Confidence 0.7: a small photo.')
        for bad in ({'n': True}, {'n': '0.7'}, 'high', None):
            self.assertEqual(research_page.sure_words({'confidence': bad}), '')

    def test_each_photo_beside_its_model_with_its_check_line(self):
        folder = self.checked()
        page = self.page(folder)
        lines = {
            'S01-01-passed.png': 'Passed 2026-12-19 14:02.',
            'S01-02-stale.png': 'The model changed since this check.',
            'S01-03-mockup.png': 'Not checked: The first mock-up (mock wing).',
            'S01-04-carried.png': "Passed 2026-12-19 14:02, carried over 15:30: the change doesn&#x27;t show in this photo.",
            'S01-05-settled.png': 'Passed 2026-12-19 14:02. Settled: a person in the seat.',
            'S01-06-nomatch.png': 'Not checked on this model yet.',
            'S01-07-open.png': '1 difference open, to ask the person: the panel colour; the sources disagree.',
            'S01-08-fixed.png': 'Passed after 2 fixes: the canopy frame was too thick (model); '
                                'the camera sat 4 degrees low (camera).',
            'S01-09-none.png': 'No counterpart in the model: the inside of the hangar',
            'S01-11-found.png': '1 difference found, not fixed yet: the nose is too long.',
        }
        p01 = self.block(page, 'P01')
        for photo, line in lines.items():
            pair = self.pair(p01, photo)
            self.assertIn('>%s</div>' % line, pair, photo)
        # The model beside each photo, or why it isn't there.
        self.assertIn('src="renders/match/S01-01-passed.png"', self.pair(p01, 'S01-01-passed.png'))
        self.assertIn('model changed since this render', self.pair(p01, 'S01-02-stale.png'))
        self.assertNotIn('model changed since this render', self.pair(p01, 'S01-01-passed.png'))
        self.assertIn('Another airframe: The first mock-up', self.pair(p01, 'S01-03-mockup.png'))
        self.assertIn('>Not drawn yet</div>', self.pair(p01, 'S01-06-nomatch.png'))
        self.assertIn('>the inside of the hangar</div>', self.pair(p01, 'S01-09-none.png'))
        # Served, the 2D viewer gets the match with its time (?v=), as the page's own picture does, so
        # a match drawn again while the page is open shows there too; the file version keeps it plain.
        served, _, _ = research_page.build(folder, served=True)
        data = json.loads(re.search(r'id="research-data">(.*?)</script>', served, re.S).group(1))
        shot = next(x for p in data['parts'] for x in p['photos'] if x['file'].endswith('S01-01-passed.png'))
        self.assertRegex(shot['match'], r'^/research/renders/match/S01-01-passed\.png\?v=\d+$')
        # Pose lines, none for `none` or another airframe.
        self.assertIn('Pose: canopy_angle 40. From the photo: the frame stands about 40 degrees off the sill.',
                      self.pair(p01, 'S01-02-stale.png'))
        self.assertIn('Pose: the defaults.', self.pair(p01, 'S01-01-passed.png'))
        for photo in ('S01-03-mockup.png', 'S01-09-none.png'):
            self.assertNotIn('Pose:', self.pair(p01, photo))
        # A photo with no camera has no pose yet.
        bare = research_page.build(make_folder(os.path.join(self.tmp, 'bare'), cameras={}))[0]
        self.assertIn('No camera yet', bare)
        self.assertNotIn('Pose:', bare)
        # 10 photos, 8 counted (not none, not the mock-up), 4 passed.
        self.assertIn('Photos passed 4 of 8', p01)
        self.assertIn('Done: every photo passed on this model.', self.block(page, 'P02'))
        # One block per part in spec.md's order, after the overview.
        self.assertLess(page.index('id="overview"'), page.index('id="P01"'))
        self.assertLess(page.index('id="P01"'), page.index('id="P02"'))
        self.assertLess(page.index('id="P02"'), page.index('id="P03"'))
        self.assertLess(page.index('id="P03"'), page.index('id="gaps"'))

    def test_a_camera_or_pose_changed_since_the_match_is_stale(self):
        folder = self.checked()
        with open(os.path.join(folder, 'cameras.json')) as f:
            cams = json.load(f)
        cams['S01-01-passed.png']['by_eye']['az'] = 31
        cams['S01-04-carried.png']['pose'] = {'canopy_angle': 10}
        write_json(os.path.join(folder, 'cameras.json'), cams)
        p01 = self.block(self.page(folder), 'P01')
        for photo in ('S01-01-passed.png', 'S01-04-carried.png'):
            self.assertIn('The model changed since this check.', self.pair(p01, photo))
            self.assertIn('model changed since this render', self.pair(p01, photo))

    def test_no_openscad_and_fusion(self):
        folder = self.checked()
        write_json(os.path.join(folder, 'renders', 'match', 'no-openscad.json'), {'time': T0})
        p01 = self.block(self.page(folder), 'P01')
        self.assertIn("Not checked: OpenSCAD isn&#x27;t installed.", self.pair(p01, 'S01-06-nomatch.png'))
        self.assertIn('Passed 2026-12-19 14:02.', self.pair(p01, 'S01-01-passed.png'))
        with open(os.path.join(self.tmp, 'view.json'), encoding='utf-8') as f:
            view = json.load(f)
        view['customize'] = {'fusion': 'plane.f3d'}
        write_json(os.path.join(self.tmp, 'view.json'), view)
        p01 = self.block(self.page(folder), 'P01')
        self.assertIn('Not checked: no Fusion pose yet.', self.pair(p01, 'S01-02-stale.png'))
        self.assertIn('Passed 2026-12-19 14:02.', self.pair(p01, 'S01-01-passed.png'))

    def test_status_overview_and_notes(self):
        folder = self.checked()
        today = datetime.date.today().isoformat()
        # P01 confirmed long ago: its model changed since. P02 confirmed today with a difference open.
        with open(os.path.join(folder, 'spec.md'), encoding='utf-8') as f:
            spec = f.read().replace('  model: [Airframe]\n', '  model: [Airframe]\n  confirmed: 2020-01-01\n'
                                    '  does: carries the <wing>\n  made: two moulded halves, bonded\n')
        with open(os.path.join(folder, 'spec.md'), 'w', encoding='utf-8') as f:
            f.write(spec)
        self.note(folder, today + '_100000', {'part': 'P02', 'on': 'paper'}, 'Confirmed P02 canopy',
                  confirm=True, checks={'passed': 0, 'of': 1, 'open': 1})
        evil = '<img src=x onerror=alert(1)>'
        first = self.note(folder, today + '_100100', {'part': 'P01', 'on': 'photo', 'file': 'references/S01-01-passed.png'},
                          evil, picture=True)
        # The answers as this computer's viewer writes them: signed (serve.py's write_answer).
        for name, answer in (('.answer.json', {'time': today + 'T10:05', 'text': 'Done: <b>fixed</b>'}),
                             ('.answer-2.json', {'time': today + 'T10:09', 'text': 'and the second'})):
            write_json(first[:-5] + name, answer)
            testkey.sign(first[:-5] + name)
        self.note(folder, today + '_100200', {'part': 'P01', 'on': 'render', 'file': 'renders/match/S01-07-open.png'},
                  'from elsewhere', picture=True, sign=False)
        self.note(folder, today + '_100300', {'part': 'P03', 'on': 'paper'}, 'the tip', picture=True)
        with open(os.path.join(folder, '..', 'notes', '.had'), 'w') as f:
            f.write(today + '_100300.json\n')
        page = self.page(folder)
        p01, p02, p03 = (self.block(page, p) for p in ('P01', 'P02', 'P03'))
        self.assertIn('confirmed 2020-01-01, model changed since', p01)
        self.assertIn('confirmed %s, with 1 difference open' % today, p02)
        self.assertIn('not confirmed yet', p03)
        self.assertIn('spec.md names no model parts for P03, so any change to the model counts.', p03)
        # What each part does and how it is made (rule DESIGN-31), or that spec.md doesn't say yet.
        self.assertIn('<div class="sense"><div><b>Does:</b> carries the &lt;wing&gt;</div>'
                      '<div><b>Made:</b> two moulded halves, bonded</div></div>', p01)
        self.assertIn("spec.md doesn't say yet what P03 does or how it's made", p03)
        self.assertNotIn("doesn't say yet", p01)
        # The overview.
        over = self.block(page, 'overview')
        self.assertIn('1 of 3 parts confirmed, 1 with a difference open', over)
        self.assertIn('<div class="v">7.9 m</div>', over)
        self.assertIn('<p class="when intro">One plane built; the mock-up came first.</p>', over)
        self.assertRegex(over, r'<tr><td>P02</td><td>canopy hinge</td><td><code>canopy_angle</code></td><td>0 to 60 deg</td></tr>')
        self.assertRegex(over, r'<tr><td>P01</td><td>gear door</td><td><code>canopy_angle</code></td>'
                               r'<td><span class="chip warn">range unknown</span></td></tr>')
        # The notes under their part, every field as text, with the answers under them.
        self.assertNotIn(evil, page)
        self.assertIn(html_escape(evil), p01)
        self.assertNotIn('<b>fixed</b>', page)
        self.assertIn('Done: &lt;b&gt;fixed&lt;/b&gt;', p01)
        self.assertLess(p01.index('Done: &lt;b&gt;'), p01.index('and the second'))
        self.assertIn('marks on S01-01-passed.png', p01)
        self.assertEqual(p01.count('not made on this computer'), 1)
        self.assertIn('from elsewhere', p01[p01.index('not made on this computer') - 400:])
        self.assertNotIn('from elsewhere', p03)
        self.assertNotIn('the tip', p01)
        # Waiting: the three notes not in .had; the sketch the agent has had is on P03.
        self.assertIn('3 notes waiting for your agent', page)
        self.assertIn('waiting for your agent', p01)
        # The badge on a picture a note marked: the photo, and the match beside the open one.
        self.assertIn('<span class="marked">marked</span>', self.pair(p01, 'S01-01-passed.png'))
        self.assertIn('<span class="marked">marked</span>', self.pair(p01, 'S01-07-open.png'))
        self.assertNotIn('marked</span>', self.pair(p01, 'S01-05-settled.png'))
        # D19 on P03: its sketch, and the agent building from it.
        self.assertIn('src="../notes/%s_100300.png"' % today, p03)
        self.assertIn('Your agent is building it from your sketch.', p03)

    def test_an_answer_not_made_here_is_not_called_your_agents(self):
        """An answer the viewer here didn't sign (serve.py's write_answer) came with the project: it says so."""
        folder = self.checked()
        today = datetime.date.today().isoformat()
        first = self.note(folder, today + '_100100', {'part': 'P01', 'on': 'paper'}, 'the nose')
        write_json(first[:-5] + '.answer.json', {'time': today + 'T10:05', 'text': 'signed here'})
        testkey.sign(first[:-5] + '.answer.json')
        write_json(first[:-5] + '.answer-2.json', {'time': today + 'T10:09', 'text': 'brought in'})
        p01 = self.block(self.page(folder), 'P01')
        self.assertRegex(p01, r'<b>Your agent</b>[^<]*</div>signed here')
        self.assertRegex(p01, r'<b>An answer not made on this computer</b>[^<]*</div>brought in')
        self.assertNotRegex(p01, r'<b>Your agent</b>[^<]*</div>brought in')

    def test_a_spec_with_parts_and_no_photos(self):
        spec = """# Spec: Box\n\nobject: box\n\n## Parts\n\n- id: P01\n  name: base\n  color: grey\n\n- id: P02\n  name: lid\n  color: grey\n"""
        folder = make_folder(self.tmp, SOURCES, spec, cameras={})
        page = self.page(folder)
        for pid in ('P01', 'P02'):
            block = self.block(page, pid)
            self.assertIn('<h3>Sketches <span class="when">0</span></h3>', block)
            self.assertIn('None yet. Sketch opens blank paper; you can also draw over a render.', block)
            self.assertIn('Not built yet.', block)
        today = datetime.date.today().isoformat()
        self.note(folder, today + '_090000', {'part': 'P01', 'on': 'paper'}, 'a base', picture=True)
        page = self.page(folder)
        self.assertIn('src="../notes/%s_090000.png"' % today, self.block(page, 'P01'))
        self.assertNotIn('_090000.png', self.block(page, 'P02'))
        self.assertIn('Not built yet.', self.block(page, 'P01'))      # no .had: not handed out

    def test_a_linked_notes_folder_or_note_is_not_read(self):
        folder = make_folder(self.tmp)
        today = datetime.date.today().isoformat()
        elsewhere = os.path.join(self.tmp, 'elsewhere')
        os.makedirs(elsewhere)
        note = {'kind': 'research', 'text': 'linked note', 'research': {'part': 'P01', 'on': 'paper'}}
        write_json(os.path.join(elsewhere, today + '_090000.json'), note)
        os.symlink(elsewhere, os.path.join(self.tmp, 'notes'))
        self.assertNotIn('linked note', self.page(folder))
        os.remove(os.path.join(self.tmp, 'notes'))
        os.makedirs(os.path.join(self.tmp, 'notes'))
        os.symlink(os.path.join(elsewhere, today + '_090000.json'), os.path.join(self.tmp, 'notes', today + '_090000.json'))
        self.assertNotIn('linked note', self.page(folder))

    def test_the_file_has_no_script_and_its_bar(self):
        folder = self.checked()
        page = self.page(folder)
        self.assertNotIn('<script', page)
        self.assertIn("<div id=\"filebar\">Opened as a file: everything is here to read and print, but drawing and "
                      "notes need the viewer&#x27;s server. Ask your agent to open the viewer.</div>", page)
        self.assertIn('Print with ⌘P', page)
        for word in ('switch', 'Tell my agent', 'Confirm</', 'Sketch</'):
            self.assertNotIn(word, page)
        # Every picture opens large.
        shown = re.findall(r'<label class="pic[^"]*" for="see-(pic\d+)"', page)
        self.assertEqual(len(shown), page.count('<img ') - page.count('<div class="box"'))
        for n in set(shown):
            self.assertIn('<input type="checkbox" class="pick" id="see-%s"><div class="box" id="%s">' % (n, n), page)


def html_escape(s):
    import html
    return html.escape(s, quote=True)


VTT = '''WEBVTT
Kind: captions
Language: en

00:00:01.000 --> 00:00:03.000
hello <c>there</c>

00:00:03.000 --> 00:00:05.000
hello there
and welcome

00:01:24.500 --> 00:01:26.000
and welcome
the nose
'''


MARKING = """
- id: F02
  part: P01
  name: roundel
  kind: marking
  level: 2
  says: on the fin
"""


class Untrusted(unittest.TestCase):
    """What spec.md, sources.md, cameras.json and view.json say comes from anyone who wrote the project: a
    value of the wrong type is a problem line, never a crash, and the page shows only what the viewer sends."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def page(self, folder, served=False):
        page, bad, counts = research_page.build(folder, served=served)
        return page, '\n'.join(bad)

    def test_a_list_where_one_value_belongs_is_a_problem_not_a_crash(self):
        sources = SOURCES.replace('link: https://example.com/owner', 'link: [https://a.example, https://b.example]')
        spec = SPEC.replace('part: P01\n  name: nose cone', 'part: [P01, P02]\n  name: nose cone').replace(
            'from: S01', 'from: [S01, S02]')
        folder = make_folder(self.tmp, sources, spec)
        page, bad = self.page(folder)
        self.assertIn('source S02: link is one address, not a list', bad)
        self.assertIn('feature F01: part is one part id, not a list', bad)
        self.assertIn('size Z01: from is one source id or estimate, not a list', bad)
        self.assertNotIn('href="[', page)

    def test_a_view_json_or_pose_that_is_not_an_object(self):
        folder = make_folder(self.tmp, view=['not', 'an', 'object'])
        page, bad = self.page(folder)
        self.assertIn("view.json is not an object of parts and params, so the page doesn't read it", bad)
        cams = json.loads(json.dumps(CAMERAS))
        cams['S02-01-nose.png']['pose'] = ['canopy_angle', 30]
        shutil.rmtree(self.tmp)
        folder = make_folder(self.tmp, cameras=cams, view=VIEW)
        page, bad = self.page(folder)
        self.assertIn('S02-01-nose.png: pose is an object of view.json\'s params and their values, such as '
                      '{"canopy_angle": 30}', bad)

    def test_only_the_pictures_the_viewer_sends_are_shown(self):
        """serve.py's research_file sends a picture only from inside references/, renders/ or figures/, folders
        that lead inside research/: the file version shows no more, and says what it left out."""
        outside = os.path.join(self.tmp, 'outside')
        os.makedirs(outside)
        tiny_png(os.path.join(outside, 'far.png'))
        sources = SOURCES.replace('files: [references/S01-01-top.png]',
                                  'files: [references/S01-01-top.png, top.png, references/far/far.png]')
        folder = make_folder(self.tmp, sources)
        tiny_png(os.path.join(folder, 'top.png'))
        os.symlink(outside, os.path.join(folder, 'references', 'far'))
        os.makedirs(os.path.join(folder, 'renders'))
        os.symlink(os.path.join(outside, 'far.png'), os.path.join(folder, 'renders', 'P01-far.png'))
        for served in (False, True):
            page, bad = self.page(folder, served)
            for f in ('top.png', 'references/far/far.png', 'renders/P01-far.png'):
                self.assertIn(research_page.LEFT_OUT % f, bad)
                self.assertNotRegex(page, r'"(/research/)?%s"' % re.escape(f))
            self.assertIn('references/S01-01-top.png"', page)

    def test_a_file_that_is_not_a_picture_is_its_name_not_a_link(self):
        sources = SOURCES.replace('files: [references/S01-01-top.png]',
                                  'files: [references/S01-01-top.png, javascript:alert(1), references/a #1.pdf]')
        folder = make_folder(self.tmp, sources)
        for served in (False, True):
            page, bad = self.page(folder, served)
            self.assertNotIn('javascript:alert(1)"', page)
            self.assertIn('<span>javascript:alert(1)</span>', page)
            self.assertIn('<span>references/a #1.pdf</span>', page)
            self.assertNotIn('a #1.pdf"', page)

    def test_a_documents_name_is_an_address_in_its_link(self):
        folder = make_folder(self.tmp)
        with open(os.path.join(folder, 'notes #1?.md'), 'w', encoding='utf-8') as f:
            f.write('# The nose\n\nlong\n')
        page, bad = self.page(folder)
        self.assertIn('<a href="notes%20%231%3F.md">The nose</a>', page)

    def test_two_photos_with_the_same_name_but_for_the_extension_get_no_lines(self):
        folder = make_folder(self.tmp)
        os.makedirs(os.path.join(folder, 'references', 'close'))
        tiny_png(os.path.join(folder, 'references', 'close', 'S01-01-TOP.jpg'))
        os.makedirs(os.path.join(folder, 'renders', 'lines'))
        tiny_png(os.path.join(folder, 'renders', 'lines', 'S01-01-top.png'))
        page, bad = self.page(folder)
        self.assertIn('references/S01-01-top.png and references/close/S01-01-TOP.jpg have the same name but for '
                      'the extension, so their lines would be the same files: rename one of the photos', bad)
        self.assertNotIn('renders/lines/S01-01-top.png', page)
        os.remove(os.path.join(folder, 'references', 'close', 'S01-01-TOP.jpg'))
        page, bad = self.page(folder)
        self.assertNotIn('same name but for the extension', bad)
        self.assertIn('renders/lines/S01-01-top.png', page)

    def decal(self, name, text='<svg xmlns="http://www.w3.org/2000/svg"/>'):
        os.makedirs(os.path.join(self.tmp, 'decals'), exist_ok=True)
        with open(os.path.join(self.tmp, 'decals', name), 'w', encoding='utf-8') as f:
            f.write(text)

    def test_a_marking_shows_its_picture_and_its_fields(self):
        marking = MARKING.replace('  says:', '  image: decals/roundel 1.svg\n  colors: [red, white, blue]\n'
                                  '  size_mm: [300, 280]\n  station: fin, 400 from the tip\n  side: both\n'
                                  '  photos: [references/S01-01-top.png]\n  says:')
        folder = make_folder(self.tmp, spec=SPEC.replace('## Sizes', marking + '\n## Sizes'))
        self.decal('roundel 1.svg')
        for served, src in ((False, '../decals/roundel%201.svg'), (True, '/project/decals/roundel%201.svg')):
            page, bad = self.page(folder, served)
            feat = re.search(r'<div class="feat" id="F02">.*?</div></div>', page, re.S).group(0)
            self.assertRegex(feat, r'<label class="pic decal" for="see-pic\d+"[^>]*><img src="%s"' % re.escape(src))
            self.assertIn('<b>Colors:</b> red, white, blue', feat)
            self.assertIn('<b>Size:</b> 300 × 280 mm', feat)
            self.assertIn('<b>Station:</b> fin, 400 from the tip', feat)
            self.assertIn('<b>Side:</b> both', feat)
            self.assertIn('<b>Photos:</b> references/S01-01-top.png', feat)
            self.assertNotIn('F02', bad)

    def test_a_marking_with_no_fields_shows_none(self):
        folder = make_folder(self.tmp, spec=SPEC.replace('## Sizes', MARKING + '\n## Sizes'))
        page, bad = self.page(folder)
        feat = re.search(r'<div class="feat" id="F02">.*?</label></div>', page, re.S).group(0)
        self.assertNotIn('class="params"', feat)
        self.assertNotIn('F02', bad)

    def test_a_marking_picture_outside_decals_or_missing_is_a_problem(self):
        os.makedirs(os.path.join(self.tmp, 'elsewhere'))
        with open(os.path.join(self.tmp, 'elsewhere', 'x.svg'), 'w') as f:
            f.write('<svg xmlns="http://www.w3.org/2000/svg"/>')
        self.decal('real.svg')
        os.symlink(os.path.join(self.tmp, 'elsewhere', 'x.svg'), os.path.join(self.tmp, 'decals', 'out.svg'))
        for image, why in (('decals/../view.json', "isn't one the page can show"), ('../../secret.svg', "isn't one"),
                           ('/etc/hosts', "isn't one"), ('elsewhere/x.svg', "isn't one"),
                           ('decals/out.svg', "isn't one"), ('decals/gone.svg', 'not found')):
            shutil.rmtree(os.path.join(self.tmp, 'research'), True)
            marking = MARKING.replace('  says:', '  image: %s\n  says:' % image)
            folder = make_folder(self.tmp, spec=SPEC.replace('## Sizes', marking + '\n## Sizes'), view=VIEW)
            page, bad = self.page(folder)
            self.assertIn('feature F02: image %s %s' % (image, why), bad)
            self.assertNotIn('decal', re.search(r'<div class="feat" id="F02">.*?</label></div>', page, re.S).group(0))
        # decals/ itself a link to a folder outside the project: the viewer sends nothing from it.
        away = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, away, True)
        shutil.copy(os.path.join(self.tmp, 'elsewhere', 'x.svg'), away)
        shutil.rmtree(os.path.join(self.tmp, 'decals'))
        os.symlink(away, os.path.join(self.tmp, 'decals'))
        shutil.rmtree(os.path.join(self.tmp, 'research'))
        marking = MARKING.replace('  says:', '  image: decals/x.svg\n  says:')
        folder = make_folder(self.tmp, spec=SPEC.replace('## Sizes', marking + '\n## Sizes'))
        self.assertIn("feature F02: image decals/x.svg isn't one", self.page(folder)[1])

    def test_a_script_in_a_marking_svg_never_runs(self):
        """The SVG is shown only as a picture (<img>), which runs no script: never put in the page, and no
        "open the file" link that would open it as a page of its own."""
        script = '<svg xmlns="http://www.w3.org/2000/svg"><script>alert("svg")</script></svg>'
        self.decal('evil.svg', script)
        marking = MARKING.replace('  says:', '  image: decals/evil.svg\n  says:')
        folder = make_folder(self.tmp, spec=SPEC.replace('## Sizes', marking + '\n## Sizes'))
        for served in (False, True):
            page, bad = self.page(folder, served)
            self.assertNotIn('alert("svg")', page)
            self.assertNotIn('<svg', page[page.index('id="F02"'):])
            self.assertRegex(page, r'<img src="[^"]*decals/evil\.svg"')
            self.assertNotRegex(page, r'<a href="[^"]*evil\.svg"')


class CheckLines(unittest.TestCase):
    """The page says what the verdict tool says (step 6.2's review): a difference found and one open both
    shown, each with its part, every one fixed or settled but not passed yet, and a pose with a default
    written out drawing the same match."""
    MATCH = {'stale': False, 'checked': True, 'data': {'time': T0}}

    def line(self, *diffs, result='differences'):
        cam = {'method': 'fitted', 'check': {'result': result, 'render': T0, 'differences': list(diffs)}}
        return research_page.check_of(cam, self.MATCH, {}, False, False)

    def test_a_difference_found_and_one_open_are_both_shown_with_their_parts(self):
        c = self.line({'n': 1, 'what': 'the tip is square', 'part': 'P02'},
                      {'n': 2, 'what': 'the panel colour', 'open': 'the sources disagree'}, result='open')
        self.assertEqual((c['line'], c['state'], c['open']),
                         ('1 difference found, not fixed yet: the tip is square (P02). 1 difference open, to ask '
                          'the person: the panel colour; the sources disagree.', 'open', 1))

    def test_every_difference_fixed_or_settled_is_not_shown_as_not_checked(self):
        c = self.line({'n': 1, 'what': 'a person in the seat', 'settled': "people aren't modelled"},
                      {'n': 2, 'what': 'the fin', 'fixed': 'model'})
        self.assertEqual((c['state'], c['passed'], c['cls']), ('reviewed', False, 'warn'))
        self.assertTrue(c['line'].startswith('Every difference is fixed or settled'), c['line'])

    def test_a_pose_key_written_at_its_default_leaves_the_match_current(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        folder = os.path.join(root, 'research')
        os.makedirs(os.path.join(folder, 'renders', 'match'))
        write_json(os.path.join(root, 'view.json'), {'params': {'canopy_angle': {'value': 0}}})
        with open(os.path.join(root, 'w.stl'), 'w') as f:
            f.write('solid w\nendsolid w\n')
        stem = os.path.join(folder, 'renders', 'match', 'a')
        tiny_png(stem + '.png')
        cam = {'method': 'fitted', 'fit': {'az': 10}}
        write_json(stem + '.json', {'camera': {'method': 'fitted', 'fit': {'az': 10}}, 'pose': {}, 'time': T0,
                                    'stls': {'w.stl': research_page.stl_stamp(os.path.join(root, 'w.stl'))}})
        self.assertFalse(research_page.match_of(folder, 'references/a.png', dict(cam, pose={'canopy_angle': 0.0}))['stale'])
        m = research_page.match_of(folder, 'references/a.png', dict(cam, pose={'canopy_angle': 40}))
        self.assertEqual((m['stale'], m['why']), (True, ['pose']))


class Frames(unittest.TestCase):
    def test_parse_time(self):
        self.assertEqual(research_frames.parse_time('1:24'), 84.0)
        self.assertEqual(research_frames.parse_time('0:12'), 12.0)
        self.assertEqual(research_frames.parse_time('1:02:03'), 3723.0)
        self.assertEqual(research_frames.parse_time('84'), 84.0)
        self.assertEqual(research_frames.parse_time('84s'), 84.0)

    def test_names_and_links(self):
        self.assertEqual(research_frames.show_time(84), '1:24')
        self.assertEqual(research_frames.file_time(84), '1m24s')
        self.assertEqual(research_frames.file_time(12), '0m12s')
        self.assertEqual(research_frames.link_at('https://www.youtube.com/watch?v=abc', 84),
                         'https://www.youtube.com/watch?v=abc&t=84s')
        self.assertEqual(research_frames.link_at('https://youtu.be/abc', 84), 'https://youtu.be/abc?t=84s')
        self.assertEqual(research_frames.link_at('https://vimeo.com/1', 84), '')

    def test_vtt_to_text_drops_repeats_and_tags(self):
        text = research_frames.vtt_to_text(VTT)
        self.assertEqual(text.splitlines(), ['[0:01] hello there', '[0:03] and welcome', '[1:24] the nose'])

    def test_choose_times(self):
        t = research_frames.choose_times([1, 2, 3, 4, 5, 6, 7, 8], [4.2], 10, 4)
        self.assertEqual(len(t), 4)
        self.assertIn(4.2, t)
        self.assertEqual(t, sorted(t))
        self.assertEqual(len(research_frames.choose_times([], [], 10, 5)), 5)

    def test_a_time_that_is_not_one_is_refused(self):
        for bad in ('nan', 'inf', 'abc', '-5', '1:-2', '1:2:3:4', '', '1e3', 's'):
            with self.assertRaises(ValueError, msg=bad):
                research_frames.parse_time(bad)
        err = io.StringIO()
        for args in (['--at', '0:12,nan'], ['--at', '-5'], ['--scenes', 'nan'], ['--id', '../x'], ['--id', 'S 1']):
            with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as e:
                research_frames.main(['x.mp4', '--out', 'o', '--id', 'S01'] + args)
            self.assertEqual(e.exception.code, 2, args)
        self.assertIn('--at: "nan" is not a time such as 1:24', err.getvalue())
        self.assertNotIn('Traceback', err.getvalue())

    def test_a_link_with_a_hash_gets_its_time_before_it(self):
        self.assertEqual(research_frames.link_at('https://www.youtube.com/watch?v=abc#chapter', 84),
                         'https://www.youtube.com/watch?v=abc&t=84s#chapter')
        self.assertEqual(research_frames.link_at('https://youtu.be/abc#x', 84), 'https://youtu.be/abc?t=84s#x')

    def test_a_video_of_unknown_length_keeps_the_times_asked_for(self):
        self.assertEqual(research_frames.choose_times([], [10, 20, 30], 0.0, 40), [10, 20, 30])
        self.assertEqual(research_frames.choose_times([], [10, 99], 50.0, 40), [10, 49.9])

    def test_the_link_reaches_yt_dlp_as_a_link_only(self):
        from unittest import mock
        calls, tmp = [], tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        with mock.patch('subprocess.run', side_effect=lambda c, **k: calls.append(c)):
            research_frames.download(['yt-dlp'], 'https://example.com/v', tmp)
        self.assertEqual(calls[0][-3:], ['--ignore-config', '--', 'https://example.com/v'])
        out = io.StringIO()
        with mock.patch('shutil.which', return_value='/bin/x'), mock.patch('subprocess.run') as run, \
                redirect_stdout(out):
            self.assertEqual(research_frames.main(['--out', 'o', '--id', 'S01', '--', '--exec=touch x']), 2)
            self.assertEqual(research_frames.main(['file:///etc/passwd', '--out', 'o', '--id', 'S01']), 2)
        run.assert_not_called()
        self.assertIn('neither a file nor a link starting with http:// or https://', out.getvalue())

    def test_missing_ffmpeg_exits_2(self):
        from unittest import mock
        out = io.StringIO()
        with mock.patch('shutil.which', return_value=None), redirect_stdout(out):
            self.assertEqual(research_frames.main(['x.mp4', '--out', 'o', '--id', 'S01']), 2)
        self.assertIn('nothing was downloaded', out.getvalue())


@unittest.skipUnless(shutil.which('ffmpeg'), 'ffmpeg is not installed')
class FramesEndToEnd(unittest.TestCase):
    def test_local_file(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        video = os.path.join(root, 'in.mp4')
        make = subprocess.run(
            ['ffmpeg', '-loglevel', 'error', '-f', 'lavfi', '-i', 'color=c=red:s=320x240:d=3:r=10',
             '-f', 'lavfi', '-i', 'color=c=blue:s=320x240:d=3:r=10', '-filter_complex', '[0][1]concat=n=2:v=1[v]',
             '-map', '[v]', '-pix_fmt', 'yuv420p', video], capture_output=True, text=True)
        if make.returncode != 0:
            self.skipTest('ffmpeg could not make the test video: ' + make.stderr[-200:])
        scratch = os.path.join(root, 'scratch')
        os.makedirs(scratch)
        out_dir = os.path.join(root, 'research', 'references')
        out = io.StringIO()
        old = tempfile.tempdir
        tempfile.tempdir = scratch   # the tool's temp folder lands here, so we can see it go
        try:
            with redirect_stdout(out):
                code = research_frames.main([video, '--out', out_dir, '--id', 'S07', '--at', '0:01'])
        finally:
            tempfile.tempdir = old
        self.assertEqual(code, 0, out.getvalue())
        names = sorted(os.listdir(out_dir))
        self.assertTrue(names)
        for n in names:
            self.assertRegex(n, r'^S07-f\d\d-\d+m\d+s\.jpg$')
            self.assertGreater(os.path.getsize(os.path.join(out_dir, n)), 0)
        self.assertIn('S07-f01-0m01s.jpg', names)
        self.assertGreaterEqual(len(names), 2)   # the 0:01 frame and the red-to-blue cut
        self.assertIn('S07 0:01 references/S07-f01-0m01s.jpg', out.getvalue())
        self.assertEqual(os.listdir(scratch), [])   # the copied video is gone
        self.assertTrue(os.path.isfile(video))      # the original stays


def skill(name):
    with open(os.path.join(os.path.dirname(HERE), 'skills', name, 'SKILL.md'), encoding='utf-8') as f:
        return f.read()


class Skills(unittest.TestCase):
    """The skills name what R20 gives the agent (step 5.1 of the research viewer's plan)."""

    def test_the_research_skill_names_the_loop_and_the_notes(self):
        text = skill('cad-apprentice-research')
        for words in ('trace.py fit', 'trace.py match', 'trace.py verdict', 'cameras.json', '`airframe`',
                      '`pose`', '--settled', 'research note', '--answer', '`model:', '`slider:', '`range:',
                      'builds: A1', '## Airframes', '## Left out', '`mask`', '`photos`', 'DESIGN-40', 'DESIGN-31'):
            self.assertIn(words, text)
        self.assertIn('`check` (the tables', text)   # trace.py check still lays the tables over the photos
        self.assertIn('## The model beside the photos', text)

    def test_the_research_skills_examples_read_as_the_tools_read_them(self):
        text = skill('cad-apprentice-research')
        for block in re.findall(r'```json\n(.*?)```', text, re.S):
            json.loads(block)
        spec = next(b for b in re.findall(r'```\n(.*?)```', text, re.S) if '## Airframes' in b)
        parsed = research_page.parse(spec)
        self.assertEqual(parsed[0].get('builds'), 'A1')
        self.assertEqual(research_page.airframes(parsed), {
            'A1': ('N123AB, red 2016-17', ''), 'A2': ('N123AB, primer 2015', 'paint'),
            'A3': ('The first mock-up', 'mock wing, gear and cockpit; black paint')})

    def test_the_openscad_skill_matches_each_photo(self):
        text = skill('cad-apprentice-openscad')
        for words in ('DESIGN-40', 'DESIGN-31', 'trace.py match', '(rules DESIGN-30 to DESIGN-37, DESIGN-40, DESIGN-41)'):
            self.assertIn(words, text)

    def test_the_viewer_skill_has_the_research_side(self):
        text = skill('cad-apprentice-viewer')
        for words in ('Research side', '--answer', '(research, P04, confirm)'):
            self.assertIn(words, text)


# The real-object rules as the kit author asked for them on 2026-12-18: a copy run as a software project
# (DESIGN-30), its sense kept at every step (DESIGN-31), lines with their confidence (DESIGN-33), the
# photo, its lines and the render with the check (DESIGN-40), and the feature's tests then the full test (DESIGN-41).
DESIGN_30 = (
    '- DESIGN-30. **A copy of a real object is run like a software project: research, make sense,'
    ' write the tasks, build each with its tests, then the full test.** The research collects '
    'what the object is: its sources, pictures, frames and sizes, its parts and features, on the '
    'research page. Making sense comes next, as a pass of its own: the object taken apart into '
    'its parts and small parts, its symmetry, what each part does and how it is made (rule '
    'DESIGN-31), and every reference photo read with the tracer for its outlines, sections and '
    'lines (rules DESIGN-32, DESIGN-33). Its outcome is the shape spec: the review spec a builder'
    ' works from, with the close-ups, the traces and every detail the builder needs to know, '
    'split into tasks, a part or a region each. Then the build, one task at a time, each tested '
    'as it lands: its photos matched and checked (rule DESIGN-40); and when the work and the '
    'feedback in hand are all done, the full test of every photo (rule DESIGN-41). Why: the kit '
    'author, on 2026-12-18: "we treat this as similar to a software project. We plan, we do '
    'research, we do plan, we write task, then we execute. And as we execute, we test every '
    'execution step. And at the end, we run full test."')
DESIGN_31 = (
    '- DESIGN-31. **Make sense of the object first, then of every part, and keep that sense at '
    'every step.** Before tracing or modelling, understand the object as a physical thing: what '
    'it is for, what its parts are and what each one does, how each is made, joined and held, '
    'what is mirrored, what moves and how, and what is painted or printed on it (rule DESIGN-38). The trace, the lines, the model and every check '
    'are read through that, step by step: a line, a section or a part that would make no sense on'
    ' the real object is wrong, however well it fits the pixels. Before a part counts as done, '
    "look at it with an engineer's common sense and ask whether it makes sense as a piece of the "
    "real object: what it does, how it was made, what holds it, how it meets what's around it. "
    '"Does a broken line make sense here? Is the piece solid? Should it be connected?" are '
    "examples of that look, not a list to tick off; the question is open. Whatever wouldn't make "
    'sense on the real object is fixed, or asked about, never left. Why: on 2026-12-18 that look '
    "found, on a real aircraft's model, a strip between flap and aileron that doesn't exist, a "
    'step in the flap\'s edge and a bracket hanging in the air; and the kit author: "remaining '
    'function-aware at each step of the replicator skill is crucial: only when you make sense of '
    'the real object (parts, symmetrics, curves) - only then you have a chance of designing '
    'something useful."')
DESIGN_33 = (
    '- DESIGN-33. **A curved surface is read off the photos as lines, each with how sure it is.**'
    ' Before a curved region is modelled, the photos that show it get lines drawn over them: the '
    'outlines, creases, blends and turns of the surface, the panel and paint lines, each one an '
    'edge of a named part (which part, what kind of edge, which side, its twin on the other '
    "side), found from the photo's own edges, joined by what the part is, and fitted as rule "
    'DESIGN-32 says. Every picture of the object gets its lines, not only the outside views: '
    'close-ups, the inside (a cockpit, a cabin), drawings and renders of the real object, and '
    'pictures with no camera yet; and each gets every edge it shows, an underside\'s panels, doors '
    'and fairings as much as its outline. Making sense of the object (rule DESIGN-31) isn\'t done '
    'while a picture has none, or while an edge of the object it shows is left: each long edge is '
    'traced, or set aside with why when it isn\'t the object\'s (the background, a person, the '
    'ground). A soft, low-contrast edge counts as much as a sharp one. Each line is read from the '
    'object, not copied off its edges: named for the edge it is on its part, with a confidence '
    'weighed on its own. One edge has one name, and so one colour, in every picture that shows '
    'it, so the same edge seen from two angles reads as one, to the builder and the person. A '
    'mirrored part is '
    'evidence of the shape, but each side is traced on its own edges: a photo is seldom '
    'square-on. No line is certain: each carries its confidence, 0 to 1, with why, beside how '
    'much of it the photo shows, and some lines are false (a shadow, a reflection, a seam of '
    'another part). A false line is marked false and kept, so no one draws it again. The person '
    'looks at the lines before the region is modelled. The builder weighs each line by its '
    'confidence and challenges the curves it builds on: matched against the other photos, at '
    "their angles, a line that holds is marked so, and one that doesn't is moved, lowered or "
    "marked false, never forced into the model. The kit's `tools/curves.py` finds the edges, fits"
    ' the lines, keeps them with their confidence in `research/lines/<photo>.svg` and checks that '
    'every picture is traced (the research skill, § Read the surface). Why: the kit author, on 2026-12-18: "confidence for the'
    ' lines is not 100% and when modelling, agent should challenge specific curves to better '
    'match at different angles. And some curves are false positive", and "it\'s good to save '
    'confidence measure for each line, so that later modeller can take this into account." And, '
    'looking at the lines of a real aircraft\'s research: "Every picture should have traces", and '
    'of its underside, "like 10x more traces".')
DESIGN_40 = (
    '- DESIGN-40. **Every reference photo has its match, and the agent checks the pair and fixes '
    'what differs.** For a model of a real object, each photo in the research gets a render of '
    'the model from the same camera, of the same thing, in the same configuration. The same '
    "camera: perspective with the photo's lens, from where the photo was taken, inside the object"
    " when it was taken inside; a drawing's view gets the orthographic render of that view at its"
    ' scale. The same thing: the airframe or version the model builds, in any paint; a photo of '
    "another one gets no render, is filed with why and isn't checked. The same configuration: "
    'every moving part set to what the photo shows (a cockpit photo with the canopy open gets a '
    'render with the canopy open; a flight photo, the gear up), not the defaults when the photo '
    'shows otherwise. Then the agent puts each photo beside its render, one at a time, and asks '
    "what differs between the two, and why: the outline, the proportions, a part's place or size, a "
    "moving part's position, a colour or a marking, or anything else, such as a missing antenna. "
    'A difference only in this photo or this '
    'render, not in the object (shades and light in a flat render, a person, a stand), '
    "isn't an inconsistency; the agent settles it and says so. Every inconsistency is fixed, in the model, or in the camera or the pose when "
    "they are what is wrong, and the photo is matched and checked again. One the agent can't fix "
    '(say, the sources disagree, the photo is unclear, a trusted size would change, or it came back after'
    ' two fixes) is written down and asked about, and the part waits. A part is done only when '
    'every photo of it that shows the airframe the model builds has passed on the current model; '
    "a change that shows in a photo makes its check old. Each check's result, with each "
    "inconsistency and what fixed or settled it, is kept beside the photo's camera in "
    '`research/cameras.json`, and the research page shows it under the pair. A photo with nothing'
    " of the model in it (a test rig, a hangar, the real object's inside structure) has no render"
    ' either, and says why. The tools are `tools/trace.py fit`, `match` and `verdict` (the '
    'research skill, § The model beside the photos). On the research page each photo then stands '
    'as three pictures: the photo, the photo with its lines (rule DESIGN-33), and the render from'
    ' its camera, stamped with the time it was drawn; and under them the check: whether they '
    'match, how sure the check is, and what is missing or different. Each part also keeps its '
    'latest render, stamped with its time, beside its reference photos, so the person goes down '
    'the spec and confirms the parts one by one. Why: the kit author, on 2026-12-18: "after '
    'implementation, the researcher has original reference photo, traced reference photo, and '
    'render at the same angle that matches. And the summary of the match, right? Does it match? '
    'What\'s the confidence level? What\'s missing?"')
DESIGN_41 = (
    "- DESIGN-41. **Test as software is tested: the feature's checks while working on it, the "
    'full test when the work is done.** While a part or a region is being built or fixed, only '
    'its photos are matched and checked, after each change, so each step is tested as it lands. '
    'When all the work and the feedback in hand are done, before the model is called ready, every'
    ' photo is matched again: the full test. Each new render is compared with the one its last '
    "check was made on. One that hasn't visibly changed keeps its check without a new look. One "
    'that has is looked at beside the render before it and the photo: better, worse, or only '
    'different. A worse one, and any old difference that is back, is fixed before the work is '
    'called done. Why: the kit author, on 2026-12-18: "after a bunch of features is complete and '
    'before merging, we run full tests. And so here it\'s the same", and "If the render noticeably'
    ' changed compared to the previous render, then we need to make sure if it got better, if it '
    'got worse".')


class Rules(unittest.TestCase):
    """rules/design.md holds the real-object rules word for word, in order, and the index, the audit and the
    sources know them."""

    def read(self, *path):
        with open(os.path.join(os.path.dirname(HERE), *path), encoding='utf-8') as f:
            return ' '.join(f.read().split())

    def test_the_rules_word_for_word_and_in_order(self):
        text = self.read('rules', 'design.md')
        for rule in (DESIGN_30, DESIGN_31, DESIGN_33, DESIGN_40, DESIGN_41):
            self.assertIn(rule, text)
        for n in range(29, 42):
            self.assertLess(text.index('- DESIGN-%d.' % n), text.index('- DESIGN-%d.' % (n + 1)))
        # DESIGN-32 keeps the fitting that was part of the making-sense rule
        trace = text[text.index('- DESIGN-32.'):text.index('- DESIGN-33.')]
        for words in ('otherwise a smooth spline through the points', 'A true circular or elliptic arc is rare',
                      'a shadow line inside the body is not an edge', "give the fit's largest miss"):
            self.assertIn(words, trace)

    def test_the_index_the_audit_and_the_sources(self):
        self.assertIn("the feature's tests and the full test, the research keeping every detail, each part built and fixed as the real thing, a skeleton and a file per part, one keep-out body | DESIGN-1–45 |",
                      self.read('rules.md'))
        audit = self.read('rules', 'audit.md')
        rows = ('| DESIGN-29 |', '| DESIGN-30–31 |', '| DESIGN-32 |', '| DESIGN-33 |', '| DESIGN-34–37 |',
                '| DESIGN-38 |', '| DESIGN-39 |', '| DESIGN-40 |', '| DESIGN-41 |', '| DESIGN-42 |')
        for a, b in zip(rows, rows[1:]):
            self.assertLess(audit.index(a), audit.index(b))
        self.assertIn('not by a fixed list', audit)
        sources = self.read('sources', 'design.md')
        for n in (30, 33, 38, 39, 41, 42):
            self.assertIn('DESIGN-%d: from the kit author' % n, sources)
        self.assertIn("DESIGN-31 and DESIGN-32's fitting: from the kit author's words of 2026-12-18 in a real "
                      "aircraft's audit", sources)


class KeepTheResearch(unittest.TestCase):
    """DESIGN-42 (his words of 2026-12-18): every detail the model learns goes back into the research, and the
    research and OpenSCAD skills say so."""

    def read(self, *path):
        with open(os.path.join(os.path.dirname(HERE), *path), encoding='utf-8') as f:
            return ' '.join(f.read().split())

    def test_the_rule_and_where_it_is_told(self):
        text = self.read('rules', 'design.md')
        self.assertLess(text.index('- DESIGN-41.'), text.index('- DESIGN-42.'))
        self.assertIn('this is the only way you will have a reference to check if new renders broke old parts', text)
        self.assertIn("DESIGN-42: from the kit author's words of 2026-12-18", self.read('sources', 'design.md'))
        for skill in ('cad-apprentice-research', 'cad-apprentice-openscad'):
            words = self.read('skills', skill, 'SKILL.md')
            self.assertIn('(rule DESIGN-42)', words, skill)
            self.assertIn('later render', words, skill)



class TextBox(unittest.TestCase):
    def test_the_box_typed_in_is_the_same_on_the_project_viewer_and_the_3d_viewer(self):
        # Both break its lines where annotate.js breaks the saved text; a difference shows as the
        # box and the saved picture breaking in different places.
        def rules(css):
            body = re.search(r'\.atext\s*\{([^}]*)\}', css).group(1)
            return {k.strip(): re.sub(r'\s*,\s*', ',', v.strip()) for k, v in (d.split(':', 1) for d in body.split(';') if d.strip())}
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'viewer', 'index.html'), encoding='utf-8') as f:
            viewer = rules(f.read())
        self.assertEqual(rules(research_page.SERVED_CSS), viewer)
        self.assertEqual(viewer['white-space'], 'pre-wrap')
        self.assertEqual(viewer['box-sizing'], 'content-box')


if __name__ == '__main__':
    unittest.main()
