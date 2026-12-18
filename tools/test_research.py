"""Tests for research_frames.py and research_page.py. Run from the kit folder:
python3 -m unittest discover tools
"""
import io, json, os, re, shutil, struct, subprocess, sys, tempfile, unittest, zlib
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import research_frames, research_page  # noqa: E402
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
        figures = re.findall(r'<figure>(.*?)</figure>', page, re.S)
        self.assertTrue(figures)
        for fig in figures:
            # A label, not a #hash link: a page shown from a data: URL (the Claude app's
            # file pane) sets no hash on a click, so .box:target never matched there.
            box = re.match(r'<label for="see-(pic\d+)"><img ', fig)
            self.assertTrue(box, fig)
            self.assertIn('<input type="checkbox" class="pick" id="see-%s"><div class="box" id="%s">'
                          % (box.group(1), box.group(1)), page)
            self.assertIn('<label class="shut" for="see-%s"' % box.group(1), page)
            self.assertRegex(fig, r'<figcaption><a href="#S0[12]">S0[12]</a>, trust ')
        self.assertNotIn('source unknown', page)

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
        self.assertNotIn('S01-01-top.png', out.split('wrote')[0])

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
        page = open(os.path.join(folder, 'index.html'), encoding='utf-8').read()
        self.assertIn('Reference photos', page)
        self.assertIn('no render yet', page)
        self.assertIn('not confirmed yet', page)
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
        page = open(os.path.join(folder, 'index.html'), encoding='utf-8').read()
        self.assertIn('Latest render, ', page)
        # Newest first, each with the time it was rendered, and a click opens it large.
        self.assertLess(page.index('src="renders/P01-top.png"'), page.index('src="renders/P01-side.png"'))
        self.assertEqual(page.count('rendered 20'), 4)
        self.assertIn('the model has changed since', page)
        self.assertNotIn('src="renders/X9-side.png"', page)

    def test_missing_files_exit_2(self):
        code, _ = run_page(self.tmp)
        self.assertEqual(code, 2)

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
        self.assertEqual(re.sub(r'(src|href)="/research/', r'\1="', page.replace(want.decode('utf-8'), '').replace(
            '<script type="module" src="/research.js"></script>', '')), filed[0])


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


if __name__ == '__main__':
    unittest.main()
