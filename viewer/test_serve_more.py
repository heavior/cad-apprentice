"""More tests for serve.py, on top of test_serve.py. Standard library only, no browser.

Run in viewer/: python3 -m unittest test_serve_more

Nothing here touches the network or this computer's data folder: LIBS, find_mouse and the
download are swapped for fakes, and every file goes into a temp folder.
"""
import base64
import contextlib
import hashlib
import http.client
import io
import json
import os
import plistlib
import re
import socket
import subprocess
import sys
import tarfile
import tempfile
import threading
import types
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import serve  # noqa: E402
from test_serve import PNG, STL, STEP  # noqa: E402

SERVE_PY = str(Path(serve.__file__).resolve())
PNG_BYTES = base64.b64decode(PNG[len(serve.PNG_START):])
GOOD_NOTE = {'png': PNG, 'svg': '<svg/>'}
REAL_MAKE_SERVER = serve.make_server
REAL_FIND_MOUSE = serve.find_mouse      # Base swaps it for a fake; the Darwin tests call the real one
NOTE_NAME = re.compile(r'^\d{4}-\d{2}-\d{2}_\d{6}(_\d+)?\.json$')


def no_network(url):
    raise AssertionError('a test tried to download %s' % url)


class FakeClock:
    """Stands in for the time module inside serve: sleep() moves the clock, nothing waits."""

    def __init__(self, on_sleep=None):
        self.now, self.sleeps, self.on_sleep = 0.0, [], on_sleep

    def monotonic(self):
        return self.now

    def sleep(self, s):
        self.sleeps.append(s)
        self.now += s
        if self.on_sleep:
            self.on_sleep(self)

    def patch(self):
        return mock.patch.object(serve, 'time', types.SimpleNamespace(monotonic=self.monotonic, sleep=self.sleep))


class Base(unittest.TestCase):
    """A project in a temp folder: stl/deck.stl and stl/board.step, and a file next to it."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.project = self.root / 'proj'
        (self.project / 'stl').mkdir(parents=True)
        (self.project / 'stl' / 'deck.stl').write_bytes(STL)
        (self.project / 'stl' / 'board.step').write_bytes(STEP)
        (self.project / 'secret.txt').write_text('no')
        (self.root / 'outside.stl').write_bytes(b'solid outside\nendsolid outside\n')
        # Never the real data folder, never a real look for a 3D mouse, never the network.
        # add_mouse_lib keeps the real download as its default, so that default is swapped too.
        for p in (mock.patch.object(serve, 'LIBS', (self.root / 'no-lib',)),
                  mock.patch.object(serve, 'find_mouse', return_value=None),
                  mock.patch.object(serve, 'download', no_network),
                  mock.patch.object(serve.add_mouse_lib, '__defaults__', (None, no_network))):
            p.start()
            self.addCleanup(p.stop)
        serve._mouse.update(at=-10.0, found=None)
        self.addCleanup(serve._mouse.update, at=-10.0, found=None)

    def view(self, data):
        (self.project / 'view.json').write_text(data if isinstance(data, str) else json.dumps(data), encoding='utf-8')

    def scene_error(self):
        with self.assertRaises(serve.BadInput) as cm:
            serve.scene(self.project)
        return str(cm.exception)

    def notes(self):
        return self.project / 'notes'


class HttpBase(Base):
    """Base plus a running server on a free port."""

    def setUp(self):
        super().setUp()
        self.srv = serve.make_server(self.project, 0)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def req(self, method, path, body=None, headers=None):
        """(status, headers, body)."""
        h = {'Host': '127.0.0.1:%d' % self.port}
        h.update(headers or {})
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        try:
            c.request(method, path, body=body, headers=h)
            r = c.getresponse()
            return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()
        finally:
            c.close()

    def get(self, path, **kw):
        return self.req('GET', path, **kw)

    def post(self, path, body, headers=None):
        h = {'Content-Type': 'application/json', 'Origin': 'http://127.0.0.1:%d' % self.port}
        h.update(headers or {})
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        return self.req('POST', path, body, h)


# ===================================================================================== scene()

# view.json that can't be used, and the exact words the person and the agent get back.
BAD_VIEWS = {
    'top_level_list': ('[]', 'view.json needs a "parts" list with at least one part'),
    'no_parts_key': ('{"title": "x"}', 'view.json needs a "parts" list with at least one part'),
    'parts_is_object': ('{"parts": {"a": 1}}', 'view.json needs a "parts" list with at least one part'),
    'part_is_text': ('{"parts": ["deck"]}', 'parts[0] needs a "name"'),
    'name_is_number': ('{"parts": [{"name": 7, "stl": "stl/deck.stl"}]}', 'parts[0] needs a "name"'),
    'second_part_has_no_name': ('{"parts": [{"name": "a", "stl": "stl/deck.stl"}, {"stl": "stl/deck.stl"}]}',
                                'parts[1] needs a "name"'),
    'deep_child_has_no_name': (
        '{"parts": [{"name": "a", "children": [{"name": "b", "children": '
        '[{"name": "c", "stl": "stl/deck.stl"}, {"stl": "stl/deck.stl"}]}]}]}',
        'parts[0].children[0].children[1] needs a "name"'),
    'stl_and_children': ('{"parts": [{"name": "a", "stl": "stl/deck.stl", "children": [{"name": "b", "stl": "stl/deck.stl"}]}]}',
                         'parts[0] ("a") needs one of "stl", "step" or "children"'),
    'children_is_object': ('{"parts": [{"name": "g", "children": {"name": "b", "stl": "stl/deck.stl"}}]}',
                           'parts[0] ("g"): "children" must be a list with at least one part'),
    'children_is_null': ('{"parts": [{"name": "g", "children": null}]}',
                         'parts[0] ("g"): "children" must be a list with at least one part'),
    'turn_has_four_numbers': ('{"parts": [{"name": "a", "stl": "stl/deck.stl", "turn": [0, 0, 0, 0]}]}',
                              'parts[0] ("a"): "turn" must be three numbers, such as [0, 0, 5]'),
    'at_is_infinity': ('{"parts": [{"name": "a", "stl": "stl/deck.stl", "at": [0, Infinity, 0]}]}',
                       'parts[0] ("a"): "at" must be three numbers, such as [0, 0, 5]'),
    'at_is_text': ('{"parts": [{"name": "a", "stl": "stl/deck.stl", "at": "0,0,5"}]}',
                   'parts[0] ("a"): "at" must be three numbers, such as [0, 0, 5]'),
    'at_is_nested_lists': ('{"parts": [{"name": "a", "stl": "stl/deck.stl", "at": [[0], [0], [0]]}]}',
                           'parts[0] ("a"): "at" must be three numbers, such as [0, 0, 5]'),
    'step_turn_has_null': ('{"parts": [{"name": "b", "step": "stl/board.step", "turn": [0, null, 0]}]}',
                           'parts[0] ("b"): "turn" must be three numbers, such as [0, 0, 5]'),
    'stl_is_a_number': ('{"parts": [{"name": "a", "stl": 5}]}',
                        'parts[0] ("a"): "5" is not an .stl inside the project'),
    'stl_is_a_folder_name': ('{"parts": [{"name": "a", "stl": "stl"}]}',
                             'parts[0] ("a"): "stl" is not an .stl inside the project'),
    'step_is_a_text_file': ('{"parts": [{"name": "a", "step": "secret.txt"}]}',
                            'parts[0] ("a"): "secret.txt" is not an .step or .stp inside the project'),
    'view_json_names_itself': ('{"parts": [{"name": "a", "stl": "view.json"}]}',
                               'parts[0] ("a"): "view.json" is not an .stl inside the project'),
    'error_in_second_group': ('{"parts": [{"name": "a", "stl": "stl/deck.stl"}, {"name": "g", "children": '
                              '[{"name": "x", "stl": "stl/board.step"}]}]}',
                              'parts[1].children[0] ("x"): "stl/board.step" is not an .stl inside the project'),
    'title_is_null': ('{"parts": [{"name": "a", "stl": "stl/deck.stl"}], "title": null}', 'view.json: "title" must be text'),
    'params_is_list': ('{"parts": [{"name": "a", "stl": "stl/deck.stl"}], "params": [1, 2]}',
                       'view.json: "params" must be an object, such as {"width": 40}'),
    'params_is_null': ('{"parts": [{"name": "a", "stl": "stl/deck.stl"}], "params": null}',
                       'view.json: "params" must be an object, such as {"width": 40}'),
    'empty_file': ('', 'view.json is not valid JSON: Expecting value: line 1 column 1 (char 0)'),
    'starts_with_a_bom': ('﻿{"parts": []}',
                          'view.json is not valid JSON: Unexpected UTF-8 BOM (decode using utf-8-sig): line 1 column 1 (char 0)'),
}


class BadViewTest(Base):
    pass


def _bad_view_test(text, words):
    def test(self):
        self.view(text)
        self.assertEqual(self.scene_error(), words)
    return test


for _name, (_text, _words) in BAD_VIEWS.items():
    setattr(BadViewTest, 'test_bad_view_' + _name, _bad_view_test(_text, _words))


class StyleTest(Base):
    """view-style.json: the agent's view colors and starting states, laid over view.json by part path."""

    def style(self, data):
        (self.project / 'view-style.json').write_text(data if isinstance(data, str) else json.dumps(data), encoding='utf-8')

    def test_color_and_see_through_by_path_over_view_json(self):
        self.view({'parts': [{'name': 'Lid', 'stl': 'stl/deck.stl', 'color': 'white'},
                             {'name': 'Case', 'children': [{'name': 'red', 'stl': 'stl/deck.stl', 'color': 'red'},
                                                           {'name': 'black', 'stl': 'stl/deck.stl', 'color': 'black'}]}]})
        self.style({'Lid': {'color': '#6f8fb3', 'see_through': True}, 'Case': {'color': '#b9bec4', 'hidden': True},
                    'Case / black': {'color': '#c77b5c'}, 'Gone': {'color': '#000000'}})
        lid, case = serve.scene(self.project)['parts']
        self.assertEqual((lid['color'], lid['see_through']), ('#6f8fb3', True))
        self.assertEqual((case['hidden'], 'color' in case), (True, False), 'a group passes its color to its parts')
        self.assertEqual([c['color'] for c in case['children']], ['#b9bec4', '#c77b5c'], 'the nearer entry wins')

    def test_a_folder_without_view_json_is_styled_too(self):
        self.style({'deck': {'color': '#7fa66a'}})
        deck = next(p for p in serve.scene(self.project)['parts'] if p['name'] == 'deck')
        self.assertEqual(deck['color'], '#7fa66a')

    def test_lighten_is_for_the_runner_not_the_page(self):
        self.view({'parts': [{'name': 'Frame', 'stl': 'stl/deck.stl', 'color': 'black'},
                             {'name': 'Case', 'children': [{'name': 'black', 'stl': 'stl/deck.stl', 'color': 'black'}]}]})
        self.style({'Frame': {'lighten': False}, 'Case': {'lighten': False}})
        frame, case = serve.scene(self.project)['parts']
        self.assertEqual((frame['color'], 'lighten' in frame), ('black', False))
        self.assertNotIn('lighten', case)
        self.assertNotIn('lighten', case['children'][0])

    def test_no_style_file_changes_nothing(self):
        self.view({'parts': [{'name': 'Lid', 'stl': 'stl/deck.stl', 'color': 'white'}]})
        self.assertEqual(serve.scene(self.project)['parts'][0]['color'], 'white')

    def test_bad_style_files(self):
        self.view({'parts': [{'name': 'Lid', 'stl': 'stl/deck.stl'}]})
        for text, words in (('{', 'view-style.json is not valid JSON'),
                            ('[]', 'view-style.json must be an object of part paths'),
                            ('{"Lid": "#fff"}', 'view-style.json: "Lid" must be an object'),
                            ('{"Lid": {"opacity": 0.5}}', 'view-style.json: "Lid" has "opacity"; it can have color, see_through, hidden, lighten'),
                            ('{"Lid": {"lighten": "no"}}', 'view-style.json: "Lid": "lighten" must be true or false'),
                            ('{"Lid": {"color": 5}}', 'view-style.json: "Lid": "color" must be a color'),
                            ('{"Lid": {"see_through": 1}}', 'view-style.json: "Lid": "see_through" must be true or false')):
            self.style(text)
            self.assertIn(words, self.scene_error(), text)


class SceneTest(Base):
    def test_absolute_path_to_a_file_outside_is_refused(self):
        out = str(self.root / 'outside.stl')
        self.view({'parts': [{'name': 'a', 'stl': out}]})
        self.assertEqual(self.scene_error(), 'parts[0] ("a"): "%s" is not an .stl inside the project' % out)

    def test_link_in_the_project_to_a_file_outside_is_refused(self):
        (self.project / 'stl' / 'out.stl').symlink_to(self.root / 'outside.stl')
        self.view({'parts': [{'name': 'a', 'stl': 'stl/out.stl'}]})
        self.assertEqual(self.scene_error(), 'parts[0] ("a"): "stl/out.stl" is not an .stl inside the project')

    def test_no_view_json_and_no_stl_folder(self):
        (self.project / 'stl' / 'deck.stl').unlink()
        (self.project / 'stl' / 'board.step').unlink()
        (self.project / 'stl').rmdir()
        self.assertEqual(self.scene_error(), '%s has no view.json and no stl/ folder' % self.project)

    def test_stl_folder_with_nothing_to_show(self):
        (self.project / 'stl' / 'deck.stl').unlink()
        (self.project / 'stl' / 'board.step').unlink()
        (self.project / 'stl' / 'empty').mkdir()
        (self.project / 'stl' / 'only-text').mkdir()
        (self.project / 'stl' / 'only-text' / 'readme.txt').write_text('x')
        (self.project / 'stl' / '.hidden.stl').write_bytes(STL)
        self.assertEqual(self.scene_error(), '%s has no STL or STEP files' % (self.project / 'stl'))

    def test_view_json_is_a_folder_is_an_os_error(self):
        (self.project / 'view.json').mkdir()
        with self.assertRaises(IsADirectoryError):
            serve.scene(self.project)

    def test_unicode_names_and_files(self):
        (self.project / 'stl' / 'мост.stl').write_bytes(STL)
        self.view({'title': 'Мост ✓', 'parts': [{'name': 'Пролёт 1 ✓', 'stl': 'stl/мост.stl'}]})
        s = serve.scene(self.project)
        self.assertEqual((s['title'], s['parts'][0]['name'], s['parts'][0]['stl'], s['parts'][0]['size']),
                         ('Мост ✓', 'Пролёт 1 ✓', 'stl/мост.stl', len(STL)))

    def test_duplicate_names_both_kept(self):
        self.view({'parts': [{'name': 'Leg', 'stl': 'stl/deck.stl'}, {'name': 'Leg', 'stl': 'stl/deck.stl'}]})
        parts = serve.scene(self.project)['parts']
        self.assertEqual([(p['name'], p['stl']) for p in parts], [('Leg', 'stl/deck.stl')] * 2)
        self.assertEqual(parts[0]['v'], parts[1]['v'])

    def test_three_levels_of_groups_each_file_stamped(self):
        self.view({'parts': [{'name': 'a', 'children': [{'name': 'b', 'children': [
            {'name': 'c', 'stl': 'stl/deck.stl'}, {'name': 'd', 'step': 'stl/board.step'}]}]}]})
        a = serve.scene(self.project)['parts'][0]
        c, d = a['children'][0]['children']
        self.assertEqual((c['size'], d['size']), (len(STL), len(STEP)))
        self.assertNotIn('v', a)
        self.assertNotIn('v', a['children'][0])

    def test_extra_keys_kept_as_written(self):
        self.view({'parts': [{'name': 'a', 'stl': 'stl/deck.stl', 'hidden': True, 'fold': 1, 'note': {'x': [1]}}],
                   'params': {'w': 3}, 'made_by': 'scad_run'})
        s = serve.scene(self.project)
        self.assertEqual((s['parts'][0]['hidden'], s['parts'][0]['fold'], s['parts'][0]['note'], s['made_by']),
                         (True, 1, {'x': [1]}, 'scad_run'))

    def test_empty_title_kept(self):
        self.view({'title': '', 'parts': [{'name': 'a', 'stl': 'stl/deck.stl'}]})
        self.assertEqual(serve.scene(self.project)['title'], '')

    def test_missing_title_is_the_folder_name(self):
        self.view({'parts': [{'name': 'a', 'stl': 'stl/deck.stl'}]})
        self.assertEqual(serve.scene(self.project)['title'], 'proj')

    def test_at_null_is_left_as_null(self):
        self.view({'parts': [{'name': 'a', 'stl': 'stl/deck.stl', 'at': None, 'turn': None}]})
        p = serve.scene(self.project)['parts'][0]
        self.assertEqual((p['at'], p['turn']), (None, None))

    def test_at_ints_floats_negative_and_huge(self):
        self.view({'parts': [{'name': 'a', 'stl': 'stl/deck.stl', 'at': [-0.0, 1e308, -7], 'turn': [360, 0.5, -90]}]})
        p = serve.scene(self.project)['parts'][0]
        self.assertEqual((p['at'], p['turn']), ([-0.0, 1e308, -7], [360, 0.5, -90]))

    def test_step_part_with_at_and_turn_in_a_group(self):
        (self.project / 'stl' / 'pcb.STP').write_bytes(STEP)
        self.view({'parts': [{'name': 'g', 'at': [1, 2, 3], 'children': [
            {'name': 'pcb', 'step': 'stl/pcb.STP', 'at': [0, 0, 7.6], 'turn': [0, 0, 90]}]}]})
        g = serve.scene(self.project)['parts'][0]
        pcb = g['children'][0]
        self.assertEqual((g['at'], pcb['step'], pcb['at'], pcb['turn'], pcb['size']),
                         ([1, 2, 3], 'stl/pcb.STP', [0, 0, 7.6], [0, 0, 90], len(STEP)))

    def test_paths_with_dot_parts_inside_kept_as_written(self):
        self.view({'parts': [{'name': 'a', 'stl': 'stl/./deck.stl'}, {'name': 'b', 'stl': 'stl/../stl/deck.stl'}]})
        a, b = serve.scene(self.project)['parts']
        self.assertEqual((a['stl'], b['stl'], a['size'], b['size']), ('stl/./deck.stl', 'stl/../stl/deck.stl', len(STL), len(STL)))

    def test_link_to_a_file_inside_the_project_is_fine(self):
        (self.project / 'stl' / 'same.stl').symlink_to(self.project / 'stl' / 'deck.stl')
        self.view({'parts': [{'name': 'a', 'stl': 'stl/same.stl'}]})
        self.assertEqual(serve.scene(self.project)['parts'][0]['size'], len(STL))

    def test_folder_named_like_an_stl_gets_no_version(self):
        (self.project / 'stl' / 'dir.stl').mkdir()
        self.view({'parts': [{'name': 'a', 'stl': 'stl/dir.stl'}]})
        self.assertNotIn('v', serve.scene(self.project)['parts'][0])


# The server doesn't read colors: each kind comes back exactly as written, and the page decides.
COLORS = {'hex6': '#ff0000', 'hex3': '#abc', 'css_name': 'rebeccapurple', 'rgb_function': 'rgb(10, 20, 30)',
          'number': 16711680, 'not_a_color': 'not a color', 'null': None}


def _color_test(color):
    def test(self):
        self.view({'parts': [{'name': 'a', 'stl': 'stl/deck.stl', 'color': color},
                             {'name': 'b', 'step': 'stl/board.step', 'color': color}]})
        self.assertEqual([p['color'] for p in serve.scene(self.project)['parts']], [color, color])
    return test


for _name, _color in COLORS.items():
    setattr(SceneTest, 'test_color_passes_through_' + _name, _color_test(_color))


class FolderPartsTest(Base):
    def test_hidden_files_and_other_files_skipped(self):
        (self.project / 'stl' / '.deck.stl').write_bytes(STL)
        (self.project / 'stl' / 'notes.txt').write_text('x')
        (self.project / 'stl' / '.git').mkdir()
        (self.project / 'stl' / '.git' / 'x.stl').write_bytes(STL)
        names = [p['name'] for p in serve.scene(self.project)['parts']]
        self.assertEqual(names, ['board', 'deck'])

    def test_sorted_without_case_and_any_case_suffix(self):
        (self.project / 'stl' / 'Arm.STL').write_bytes(STL)
        (self.project / 'stl' / 'case.Stp').write_bytes(STEP)
        parts = serve.scene(self.project)['parts']
        self.assertEqual([(p['name'], 'stl' if 'stl' in p else 'step') for p in parts],
                         [('Arm', 'stl'), ('board', 'step'), ('case', 'step'), ('deck', 'stl')])
        self.assertEqual(parts[0]['stl'], 'stl/Arm.STL')

    def test_name_keeps_dots_before_the_suffix(self):
        (self.project / 'stl' / 'deck.v2.final.stl').write_bytes(STL)
        self.assertIn('deck.v2.final', [p['name'] for p in serve.scene(self.project)['parts']])

    def test_subfolders_nest_as_hidden_groups(self):
        (self.project / 'stl' / 'a' / 'b').mkdir(parents=True)
        (self.project / 'stl' / 'a' / 'b' / 'pin.stl').write_bytes(STL)
        group = [p for p in serve.scene(self.project)['parts'] if p['name'] == 'a'][0]
        inner = group['children'][0]
        self.assertEqual((group['hidden'], inner['name'], inner['hidden'], inner['children'][0]['stl']),
                         (True, 'b', True, 'stl/a/b/pin.stl'))
        self.assertNotIn('hidden', inner['children'][0])

    def test_big_file_hidden_only_above_the_limit_and_only_at_the_top(self):
        self.addCleanup(setattr, serve, 'BIG_STL', serve.BIG_STL)
        serve.BIG_STL = len(STL)
        (self.project / 'stl' / 'big.stl').write_bytes(STL + b'x')
        (self.project / 'stl' / 'sub').mkdir()
        (self.project / 'stl' / 'sub' / 'big.stl').write_bytes(STL + b'x')
        parts = {p['name']: p for p in serve.scene(self.project)['parts']}
        self.assertEqual(parts['big'].get('hidden'), True)
        self.assertNotIn('hidden', parts['deck'], 'exactly the limit is not "over" it')
        self.assertNotIn('hidden', parts['sub']['children'][0])

    def test_link_to_a_file_outside_is_not_listed(self):
        (self.project / 'stl' / 'out.stl').symlink_to(self.root / 'outside.stl')
        self.assertEqual([p['name'] for p in serve.scene(self.project)['parts']], ['board', 'deck'])

    def test_link_back_up_lists_each_file_once(self):
        (self.project / 'stl' / 'loop').symlink_to(self.project / 'stl')
        leaves = []

        def walk(parts):
            for p in parts:
                walk(p['children']) if 'children' in p else leaves.append(p['name'])
        walk(serve.scene(self.project)['parts'])
        self.assertEqual(sorted(leaves), ['board', 'deck'])


# ===================================================================================== stamp()

class StampTest(Base):
    def test_version_is_time_and_size(self):
        f = self.project / 'stl' / 'deck.stl'
        os.utime(f, ns=(1_700_000_000_123_456_789, 1_700_000_000_123_456_789))
        self.assertEqual(serve.stamp({}, f), {'v': '1700000000123456789-%d' % len(STL), 'size': len(STL)})

    def test_version_changes_when_size_changes_at_the_same_time(self):
        f = self.project / 'stl' / 'deck.stl'
        os.utime(f, ns=(10**18, 10**18))
        before = serve.stamp({}, f)['v']
        f.write_bytes(STL + b' ')
        os.utime(f, ns=(10**18, 10**18))
        self.assertNotEqual(serve.stamp({}, f)['v'], before)

    def test_version_changes_when_time_changes_at_the_same_size(self):
        f = self.project / 'stl' / 'deck.stl'
        os.utime(f, ns=(10**18, 10**18))
        before = serve.stamp({}, f)['v']
        os.utime(f, ns=(10**18 + 1, 10**18 + 1))
        self.assertEqual((before, serve.stamp({}, f)['v']), ('%d-%d' % (10**18, len(STL)), '%d-%d' % (10**18 + 1, len(STL))))

    def test_missing_file_leaves_the_part_alone(self):
        part = {'name': 'a', 'v': 'old'}
        self.assertIs(serve.stamp(part, self.project / 'gone.stl'), part)
        self.assertEqual(part, {'name': 'a', 'v': 'old'})

    def test_same_part_object_comes_back(self):
        part = {'name': 'a'}
        self.assertIs(serve.stamp(part, self.project / 'stl' / 'deck.stl'), part)


# ================================================================================ project_file()

class ProjectFileTest(Base):
    def test_cases(self):
        deck = self.project / 'stl' / 'deck.stl'
        for rel, want in [('stl/deck.stl', deck), ('stl/../stl/deck.stl', deck), (str(deck), deck),
                          ('stl/board.step', self.project / 'stl' / 'board.step'),
                          ('stl/new.STP', self.project / 'stl' / 'new.STP'),
                          ('../outside.stl', None), (str(self.root / 'outside.stl'), None),
                          ('view.json', None), ('notes/x.json', None), ('', None), ('stl', None),
                          ('a\x00.stl', None), (None, None), (5, None), (['stl/deck.stl'], None)]:
            with self.subTest(rel=rel):
                self.assertEqual(serve.project_file(self.project, rel), want)

    def test_check_is_on_the_target_not_the_name(self):
        (self.project / 'model.txt').symlink_to(self.project / 'stl' / 'deck.stl')
        (self.project / 'stl' / 'text.stl').symlink_to(self.project / 'secret.txt')
        self.assertEqual(serve.project_file(self.project, 'model.txt'), self.project / 'stl' / 'deck.stl')
        self.assertIsNone(serve.project_file(self.project, 'stl/text.stl'))


# =================================================================================== save_note()

# Notes that must be refused, and the start of the exact error.
BAD_NOTES = {
    'not_json': (b'nope', 'the picture data was broken ('),
    'json_list': (b'[1, 2]', 'the picture data was broken ('),
    'json_null': (b'null', 'the picture data was broken ('),
    'not_utf8': (b'{"png": "\xff"}', 'the picture data was broken ('),
    'png_is_a_number': (b'{"png": 5, "svg": "<svg/>"}', 'the picture data was broken ('),
    'png_bad_base64': (json.dumps({'png': serve.PNG_START + '@@@@', 'svg': '<svg/>'}).encode(), 'the picture data was broken ('),
    'empty_object': (b'{}', 'the picture was missing. Try again.'),
    'png_missing': (json.dumps({'svg': '<svg/>'}).encode(), 'the picture was missing. Try again.'),
    'png_is_a_jpeg': (json.dumps({'png': 'data:image/jpeg;base64,' + base64.b64encode(b'\xff\xd8\xff').decode(),
                                  'svg': '<svg/>'}).encode(), 'the picture was missing. Try again.'),
    'png_bytes_not_png': (json.dumps({'png': serve.PNG_START + base64.b64encode(b'GIF89a....').decode(),
                                      'svg': '<svg/>'}).encode(), 'the picture was missing. Try again.'),
    'png_empty': (json.dumps({'png': serve.PNG_START, 'svg': '<svg/>'}).encode(), 'the picture was missing. Try again.'),
    'svg_missing': (json.dumps({'png': PNG}).encode(), 'the marks were missing. Try again.'),
    'svg_is_a_number': (json.dumps({'png': PNG, 'svg': 3}).encode(), 'the marks were missing. Try again.'),
    'svg_is_html': (json.dumps({'png': PNG, 'svg': '<html><svg/></html>'}).encode(), 'the marks were missing. Try again.'),
}


class SaveNoteTest(Base):
    def test_saved_json_holds_the_rest_and_names_its_files(self):
        f = serve.save_note(self.project, json.dumps({**GOOD_NOTE, 'title': 'Мост', 'marks': [{'type': 'pen'}],
                                                      'picture': 'mine.png'}).encode())
        self.assertRegex(f.name, NOTE_NAME)
        stem = f.name[:-len('.json')]
        self.assertEqual(json.loads(f.read_text(encoding='utf-8')),
                         {'title': 'Мост', 'marks': [{'type': 'pen'}], 'picture': stem + '.png', 'marks_svg': stem + '.svg'})
        self.assertIn('Мост', f.read_text(encoding='utf-8'), 'written as UTF-8, not \\u escapes')
        self.assertEqual((f.parent / (stem + '.png')).read_bytes(), PNG_BYTES)
        self.assertEqual(sorted(p.name for p in f.parent.iterdir() if p.name != '.had'),
                         sorted([stem + '.png', stem + '.svg', stem + '.json']), 'nothing left behind')

    def test_the_page_names_the_values_it_shows(self):
        # A view locked by marks keeps its scene while newer previews come in: the page's own values
        # win over the server's newest, and null means the built design.
        f = serve.save_note(self.project, json.dumps({**GOOD_NOTE, 'customizer_values': {'width': 45}}).encode(), {'width': 60})
        self.assertEqual(json.loads(f.read_text())['customizer_values'], {'width': 45})
        f = serve.save_note(self.project, json.dumps({**GOOD_NOTE, 'customizer_values': None}).encode(), {'width': 60})
        self.assertNotIn('customizer_values', json.loads(f.read_text()))
        f = serve.save_note(self.project, json.dumps(GOOD_NOTE).encode(), {'width': 60})
        self.assertEqual(json.loads(f.read_text())['customizer_values'], {'width': 60})
        with self.assertRaisesRegex(serve.BadInput, 'the note was broken'):
            serve.save_note(self.project, json.dumps({**GOOD_NOTE, 'customizer_values': [1]}).encode())

    def test_json_layout(self):
        f = serve.save_note(self.project, json.dumps({**GOOD_NOTE, 'a': 1}).encode())
        stem = f.name[:-len('.json')]
        self.assertEqual(f.read_text(), '{\n "a": 1,\n "picture": "%s.png",\n "marks_svg": "%s.svg"\n}\n' % (stem, stem))

    def test_svg_after_spaces_is_kept_as_sent(self):
        svg = '\n  <svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0"/></svg>'
        f = serve.save_note(self.project, json.dumps({'png': PNG, 'svg': svg}).encode())
        self.assertEqual(f.with_suffix('.svg').read_text(encoding='utf-8'), svg)

    def test_notes_in_the_same_second_get_numbers(self):
        with mock.patch.object(serve, 'datetime', mock.Mock(now=lambda: datetime(2026, 1, 2, 3, 4, 5))):
            names = [serve.save_note(self.project, json.dumps(GOOD_NOTE).encode()).name for _ in range(4)]
        self.assertEqual(names, ['2026-01-02_030405.json', '2026-01-02_030405_2.json',
                                 '2026-01-02_030405_3.json', '2026-01-02_030405_4.json'])

    def test_notes_folder_that_is_a_file_is_an_os_error(self):
        self.notes().write_text('x')
        with self.assertRaises(FileExistsError):
            serve.save_note(self.project, json.dumps(GOOD_NOTE).encode())


def _bad_note_test(body, words):
    def test(self):
        with self.assertRaises(serve.BadInput) as cm:
            serve.save_note(self.project, body)
        self.assertTrue(str(cm.exception).startswith(words), str(cm.exception))
        self.assertFalse(self.notes().exists(), 'nothing written')
    return test


for _name, (_body, _words) in BAD_NOTES.items():
    setattr(SaveNoteTest, 'test_bad_note_' + _name, _bad_note_test(_body, _words))


# ============================================================================ read_told / add_told

class ToldTest(Base):
    def told_file(self):
        return self.notes() / '.told.json'

    def test_read_missing_is_empty(self):
        self.assertEqual(serve.read_told(self.project), {})

    def test_read_empty_corrupt_or_list_is_empty(self):
        self.notes().mkdir()
        for text in ('', '{"a": ', '[1, 2]', '"text"', '\x00\x01'):
            with self.subTest(text=text):
                self.told_file().write_text(text)
                self.assertEqual(serve.read_told(self.project), {})

    def test_add_repeated_key_takes_the_last_value(self):
        serve.add_told(self.project, b'{"a": "1", "b": "x"}')
        self.assertEqual(serve.add_told(self.project, b'{"a": "2"}'), {'a': '2', 'b': 'x'})
        self.assertEqual(json.loads(self.told_file().read_text()), {'a': '2', 'b': 'x'})

    def test_add_over_a_corrupt_file_starts_fresh(self):
        self.notes().mkdir()
        self.told_file().write_text('{ broken')
        self.assertEqual(serve.add_told(self.project, b'{"a": "b"}'), {'a': 'b'})

    def test_add_empty_object_writes_what_was_there(self):
        self.assertEqual(serve.add_told(self.project, b'{}'), {})
        self.assertEqual(self.told_file().read_text(), '{}\n')

    def test_limits_64_characters_and_100_names(self):
        k64, v64 = 'я' * 64, 'v' * 64
        self.assertEqual(serve.add_told(self.project, json.dumps({k64: v64, 'e': ''}).encode()), {k64: v64, 'e': ''})
        self.assertIn(k64, self.told_file().read_text(encoding='utf-8'), 'written as UTF-8')
        for body in ({'k' * 65: 'v'}, {'k': 'v' * 65}, {'': 'v'}, {'k': 1}, {'k': None}, {'k': ['v']}):
            with self.subTest(body=body), self.assertRaises(serve.BadInput) as cm:
                serve.add_told(self.project, json.dumps(body).encode())
            self.assertEqual(str(cm.exception), 'expected {"name": "value"}, short strings')

    def test_hundred_names_fit_the_next_is_too_many(self):
        serve.add_told(self.project, json.dumps({'k%d' % i: 'v' for i in range(100)}).encode())
        self.assertEqual(len(serve.add_told(self.project, b'{"k5": "new"}')), 100, 'a known name still fits')
        before = self.told_file().read_text()
        with self.assertRaises(serve.BadInput) as cm:
            serve.add_told(self.project, b'{"k100": "v"}')
        self.assertEqual((str(cm.exception), self.told_file().read_text()), ('too many', before))

    def test_not_json(self):
        with self.assertRaises(serve.BadInput) as cm:
            serve.add_told(self.project, b'{a: b}')
        self.assertEqual(str(cm.exception), 'not JSON')

    def test_no_part_file_left(self):
        serve.add_told(self.project, b'{"a": "b"}')
        self.assertEqual(sorted(p.name for p in self.notes().iterdir()), ['.had', '.told.json'])  # .had: made with notes/

    def test_many_at_once_none_lost(self):
        threads = [threading.Thread(target=serve.add_told, args=(self.project, json.dumps({'k%d' % i: 'v'}).encode()))
                   for i in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(serve.read_told(self.project), {'k%d' % i: 'v' for i in range(20)})


# ============================================================ note_files / start_had / next_notes

class NotesWatchTest(Base):
    def make(self, *names):
        self.notes().mkdir(exist_ok=True)
        for n in names:
            (self.notes() / n).write_text('{}')

    def test_note_files_only_visible_jsons_at_the_top_oldest_first(self):
        self.make('2026-01-02_000002.json', '2026-01-01_000000.json', '.told.json', '.x.json', 'a.json.part',
                  'a.png', 'a.svg', '.had')
        (self.notes() / 'sub').mkdir()
        (self.notes() / 'sub' / 'b.json').write_text('{}')
        self.assertEqual([p.name for p in serve.note_files(self.notes())],
                         ['2026-01-01_000000.json', '2026-01-02_000002.json'])

    def test_note_files_tenth_note_of_a_second_comes_last(self):
        names = ['2026-01-02_030405.json'] + ['2026-01-02_030405_%d.json' % n for n in range(2, 11)]
        self.make(*names)
        self.assertEqual([p.name for p in serve.note_files(self.notes())], names)

    def test_start_had_lists_notes_already_there(self):
        self.make('b.json', 'a.json', '.told.json')
        f = serve.start_had(self.project)
        self.assertEqual((f, f.read_text()), (self.notes() / '.had', 'a.json\nb.json\n'))

    def test_start_had_makes_the_notes_folder(self):
        f = serve.start_had(self.project)
        self.assertEqual((self.notes().is_dir(), f.read_text()), (True, ''))

    def test_start_had_keeps_an_existing_list(self):
        self.make('a.json')
        (self.notes() / '.had').write_text('old.json\n')
        serve.start_had(self.project)
        self.assertEqual((self.notes() / '.had').read_text(), 'old.json\n')

    def test_next_notes_oldest_first_and_shown_in_order(self):
        serve.start_had(self.project)
        self.make('2026-01-03_000000.json', '2026-01-01_000000.json', '2026-01-02_000000.json')
        shown = []
        got = serve.next_notes(self.project, 0, show=shown.append)
        self.assertEqual([p.name for p in got], ['2026-01-01_000000.json', '2026-01-02_000000.json', '2026-01-03_000000.json'])
        self.assertEqual(shown, got)
        self.assertEqual((self.notes() / '.had').read_text().split(), [p.name for p in got])

    def test_had_list_with_odd_spacing_still_counts(self):
        self.make('a.json', 'b.json')
        (self.notes() / '.had').write_text('\n\n   a.json   \r\n\t')
        self.assertEqual([p.name for p in serve.next_notes(self.project, 0)], ['b.json'])

    def test_waits_for_a_note_with_a_fake_clock(self):
        serve.start_had(self.project)

        def on_sleep(clock):
            if len(clock.sleeps) == 2:
                self.make('late.json')
        clock = FakeClock(on_sleep)
        with clock.patch():
            got = serve.next_notes(self.project, 1, every=10)
        self.assertEqual(([p.name for p in got], clock.sleeps), (['late.json'], [10, 10]))

    def test_gives_up_after_the_wait_with_a_fake_clock(self):
        clock = FakeClock()
        with clock.patch():
            self.assertEqual(serve.next_notes(self.project, 1, every=10), [])
        self.assertEqual(clock.sleeps, [10] * 6)

    def test_short_real_wait_returns_empty(self):
        self.assertEqual(serve.next_notes(self.project, 0.001, every=0.01), [])

    def test_note_comes_again_if_showing_it_failed(self):
        serve.start_had(self.project)
        self.make('a.json')

        def boom(p):
            raise RuntimeError('agent died')
        with self.assertRaises(RuntimeError):
            serve.next_notes(self.project, 0, show=boom)
        self.assertEqual((self.notes() / '.had').read_text(), '')
        self.assertEqual([p.name for p in serve.next_notes(self.project, 0)], ['a.json'])

    def test_two_watchers_never_get_the_same_note(self):
        serve.start_had(self.project)
        self.make(*('n%02d.json' % i for i in range(12)))
        got, lock = [], threading.Lock()

        def watch():
            found = serve.next_notes(self.project, 0)
            with lock:
                got.extend(p.name for p in found)
        threads = [threading.Thread(target=watch) for _ in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(got), ['n%02d.json' % i for i in range(12)])


# ================================================================================ data_folder()

HOME = Path.home()
DATA_FOLDERS = {
    'darwin_ignores_xdg_and_localappdata': ('Darwin', {'XDG_DATA_HOME': '/x', 'LOCALAPPDATA': '/w'},
                                            HOME / 'Library' / 'Application Support' / 'cad-apprentice' / 'viewer'),
    'linux_empty_xdg_falls_back': ('Linux', {'XDG_DATA_HOME': ''}, HOME / '.local' / 'share' / 'cad-apprentice' / 'viewer'),
    'linux_ignores_localappdata': ('Linux', {'LOCALAPPDATA': '/w'}, HOME / '.local' / 'share' / 'cad-apprentice' / 'viewer'),
    'windows_without_localappdata': ('Windows', {}, HOME / 'AppData' / 'Local' / 'cad-apprentice' / 'viewer'),
    'windows_empty_localappdata': ('Windows', {'LOCALAPPDATA': ''}, HOME / 'AppData' / 'Local' / 'cad-apprentice' / 'viewer'),
    'windows_ignores_xdg': ('Windows', {'XDG_DATA_HOME': '/x', 'LOCALAPPDATA': '/w'}, Path('/w/cad-apprentice/viewer')),
    'other_unix_uses_xdg': ('FreeBSD', {'XDG_DATA_HOME': '/x'}, Path('/x/cad-apprentice/viewer')),
}


class DataFolderTest(unittest.TestCase):
    def test_system_none_asks_platform(self):
        with mock.patch('platform.system', return_value='Linux'):
            self.assertEqual(serve.data_folder(None, {'XDG_DATA_HOME': '/q'}), Path('/q/cad-apprentice/viewer'))

    def test_env_none_reads_the_environment(self):
        with mock.patch.dict(os.environ, {'XDG_DATA_HOME': '/from-env'}):
            self.assertEqual(serve.data_folder('Linux'), Path('/from-env/cad-apprentice/viewer'))


def _data_folder_test(system, env, want):
    def test(self):
        self.assertEqual(serve.data_folder(system, env), want)
    return test


for _name, _case in DATA_FOLDERS.items():
    setattr(DataFolderTest, 'test_' + _name, _data_folder_test(*_case))


# ============================================================================ the 3D mouse: is_mouse

MICE = {
    'spacemouse_compact': (0x256f, 'SpaceMouse Compact', True),
    'spacemouse_enterprise': (0x256f, 'SpaceMouse Enterprise', True),
    'vendor_alone_no_name': (0x256f, '', True),
    'logitech_era_space_explorer': (0x046d, 'SpaceExplorer', True),
    'logitech_era_space_pilot_pro': (0x046d, 'SpacePilot Pro', True),
    'logitech_era_spaceball': (0x046d, 'SpaceBall 5000', True),
    'logitech_era_space_traveler': (0x046d, 'SpaceTraveler', True),
    'logitech_era_space_traveller': (0x046d, 'SpaceTraveller', True),
    'logitech_era_space_navigator_with_a_space': (0x046d, 'Space Navigator', True),
    'name_in_capitals': (0x046d, 'SPACEMOUSE PRO', True),
    'name_match_any_vendor': (0x1234, 'Generic SpaceMouse clone', True),
    'virtual_in_capitals': (0x256f, 'VIRTUAL DEVICE', False),
    'virtual_keyboard_by_name': (0x046d, '3Dconnexion Virtual Keyboard', False),
    'logitech_plain_mouse': (0x046d, 'MX Master 3', False),
    'apple_keyboard': (0x05ac, 'Apple Internal Keyboard / Trackpad', False),
    'spaceship_gamepad': (0x1234, 'Spaceship Gamepad', False),
    'space_bar_keyboard': (0x1234, 'Space Bar Keyboard', False),
    'next_vendor_id': (0x2570, 'Wireless Mouse', False),
    'no_vendor_no_name': (None, '', False),
}


class MouseTest(Base):
    def test_is_mouse_cadmouse_is_not_a_3d_mouse(self):
        self.assertFalse(serve.is_mouse(0x256f, 'CadMouse Pro'))

    def ioreg(self, devices):
        out = plistlib.dumps(devices) if devices is not None else b''
        return mock.patch('subprocess.run', return_value=subprocess.CompletedProcess([], 0, stdout=out))

    def darwin(self, devices):
        with mock.patch('platform.system', return_value='Darwin'), self.ioreg(devices):
            return REAL_FIND_MOUSE()

    def test_darwin_real_device_found(self):
        self.assertIs(self.darwin([{'Transport': 'USB', 'VendorID': 0x256f, 'Product': 'SpaceMouse Compact'},
                                   {'Transport': 'USB', 'VendorID': 0x05ac, 'Product': 'Keyboard'}]), True)

    def test_darwin_device_with_no_transport_is_the_drivers(self):
        self.assertIs(self.darwin([{'VendorID': 0x256f, 'Product': 'SpaceMouse Compact'}]), False)

    def test_darwin_virtual_device_with_transport_is_no_mouse(self):
        self.assertIs(self.darwin([{'Transport': 'Virtual', 'VendorID': 0x256f, 'Product': '3Dconnexion Virtual Mouse'}]), False)

    def test_darwin_no_product_name_uses_the_vendor(self):
        self.assertIs(self.darwin([{'Transport': 'Bluetooth', 'VendorID': 0x256f}]), True)

    def test_darwin_empty_output_is_none_plugged_in(self):
        self.assertIs(self.darwin(None), False)

    def test_darwin_garbage_output_cannot_tell(self):
        with mock.patch('platform.system', return_value='Darwin'), \
                mock.patch('subprocess.run', return_value=subprocess.CompletedProcess([], 0, stdout=b'not a plist')):
            self.assertIsNone(REAL_FIND_MOUSE())

    def test_darwin_ioreg_timeout_cannot_tell(self):
        with mock.patch('platform.system', return_value='Darwin'), \
                mock.patch('subprocess.run', side_effect=subprocess.TimeoutExpired('ioreg', 5)):
            self.assertIsNone(REAL_FIND_MOUSE())

    def test_linux_unreadable_device_list_cannot_tell(self):
        with mock.patch('platform.system', return_value='Linux'), \
                mock.patch.object(Path, 'read_text', side_effect=PermissionError('no')):
            self.assertIsNone(REAL_FIND_MOUSE())

    def test_mouse_found_asks_once_every_two_seconds(self):
        clock = FakeClock()
        look = mock.Mock(side_effect=[True, False])
        with clock.patch(), mock.patch.object(serve, 'find_mouse', look):
            clock.now = 100.0
            first = [serve.mouse_found() for _ in range(3)]
            clock.now = 101.9
            still = serve.mouse_found()
            clock.now = 102.1
            later = serve.mouse_found()
        self.assertEqual((first, still, later, look.call_count), ([True] * 3, True, False, 2))

    def test_lib_installed(self):
        a, b = self.root / 'a', self.root / 'b'
        with mock.patch.object(serve, 'LIBS', (a, b)):
            self.assertFalse(serve.lib_installed())
            (b / serve.LIB_FILE).mkdir(parents=True)
            self.assertFalse(serve.lib_installed(), 'a folder with the name is not the file')
            (b / serve.LIB_FILE).rmdir()
            (b / serve.LIB_FILE).write_text('x')
            self.assertTrue(serve.lib_installed(), 'the second place counts too')

    def test_mouse_hint_names_this_script_and_notes_it(self):
        with mock.patch.object(serve, 'find_mouse', return_value=True):
            line = serve.mouse_hint(self.project)
        self.assertTrue(line.endswith('run: python3 %s --add-3d-mouse' % SERVE_PY), line)
        self.assertEqual(serve.read_told(self.project), {'agent-3dmouse-library': 'yes'})

    def test_mouse_hint_silent_when_the_page_already_told(self):
        serve.add_told(self.project, b'{"agent-3dmouse-library": "yes", "other": "1"}')
        with mock.patch.object(serve, 'find_mouse', return_value=True):
            self.assertIsNone(serve.mouse_hint(self.project))
        self.assertEqual(serve.read_told(self.project), {'agent-3dmouse-library': 'yes', 'other': '1'})

    def test_mouse_hint_with_a_full_told_file_still_returns_the_line(self):
        serve.add_told(self.project, json.dumps({'k%d' % i: 'v' for i in range(100)}).encode())
        with mock.patch.object(serve, 'find_mouse', return_value=True):
            self.assertIn('--add-3d-mouse', serve.mouse_hint(self.project))

    def test_mouse_hint_with_notes_unwritable_still_returns_the_line(self):
        (self.project / 'notes').write_text('a file where the folder should be')
        with mock.patch.object(serve, 'find_mouse', return_value=True):
            self.assertIn('--add-3d-mouse', serve.mouse_hint(self.project))



def _mouse_test(vendor, name, want):
    def test(self):
        self.assertIs(serve.is_mouse(vendor, name), want)
    return test


for _name, _case in MICE.items():
    setattr(MouseTest, 'test_is_mouse_' + _name, _mouse_test(*_case))


# ============================================================================ add_mouse_lib()

MODULE = b'export const _3Dconnexion = 1;'


def tarball(members):
    """members: (name, bytes) for files, or ready TarInfo objects."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w:gz') as tar:
        for m in members:
            if isinstance(m, tarfile.TarInfo):
                tar.addfile(m)
            else:
                info = tarfile.TarInfo(m[0])
                info.size = len(m[1])
                tar.addfile(info, io.BytesIO(m[1]))
    return buf.getvalue()


def sha(data):
    return base64.b64encode(hashlib.sha512(data).digest()).decode()


GOOD_MEMBERS = [('package/build/3dconnexion.module.min.js', MODULE), ('package/LicenseAgreementSDK.txt', b'license')]


def _info(name, kind, linkname=''):
    i = tarfile.TarInfo(name)
    i.type, i.linkname = kind, linkname
    return i


# Members a package must never get to write.
EVIL_MEMBERS = {
    'dot_dot_deep': ('package/build/../../evil.js', b'x'),
    'dot_part': ('package/./evil.js', b'x'),
    'empty_part': ('package//evil.js', b'x'),
    'absolute': ('/package/evil.js', b'x'),
    'outside_package': ('other/evil.js', b'x'),
    'bare_package_file': ('package', b'x'),
    'hard_link': _info('package/evil.js', tarfile.LNKTYPE, 'package/build/3dconnexion.module.min.js'),
    'fifo': _info('package/evil.js', tarfile.FIFOTYPE),
    'folder': _info('package/evil.js', tarfile.DIRTYPE),
}


class AddMouseLibTest(Base):
    def install(self, data, folder=None, digest=None):
        with mock.patch.object(serve, 'LIB_SHA512', digest or sha(data)):
            return serve.add_mouse_lib(folder or self.root / 'data', fetch=lambda url: data)

    def files(self, dest):
        return sorted(p.relative_to(dest).as_posix() for p in dest.rglob('*'))

    def test_default_folder_is_libs_first_and_url_is_pinned(self):
        data, asked = tarball(GOOD_MEMBERS), []
        with mock.patch.object(serve, 'LIBS', (self.root / 'first', self.root / 'second')), \
                mock.patch.object(serve, 'LIB_SHA512', sha(data)):
            dest = serve.add_mouse_lib(fetch=lambda url: asked.append(url) or data)
        self.assertEqual((dest, asked), (self.root / 'first' / '3dconnexionjs', [serve.LIB_URL]))
        self.assertTrue(serve.LIB_URL.endswith('/3dconnexionjs-%s.tgz' % serve.LIB_VERSION))
        self.assertFalse((self.root / 'second').exists())

    def test_download_failure_installs_nothing_and_keeps_the_old(self):
        dest = self.install(tarball(GOOD_MEMBERS))

        def fail(url):
            raise OSError('could not download')
        with self.assertRaises(OSError):
            serve.add_mouse_lib(self.root / 'data', fetch=fail)
        self.assertEqual(self.files(dest), ['LicenseAgreementSDK.txt', 'build', 'build/3dconnexion.module.min.js'])

    def test_not_a_tarball_even_with_the_right_checksum(self):
        with self.assertRaises(tarfile.ReadError):
            self.install(b'this is not gzip')
        self.assertEqual(list((self.root).glob('data*')), [])

    def test_new_install_replaces_the_old_one_whole(self):
        dest = self.install(tarball(GOOD_MEMBERS + [('package/old.js', b'old')]))
        self.install(tarball(GOOD_MEMBERS))
        self.assertEqual(self.files(dest), ['LicenseAgreementSDK.txt', 'build', 'build/3dconnexion.module.min.js'])
        self.assertEqual((dest / 'build' / '3dconnexion.module.min.js').read_bytes(), MODULE)

    def test_leftover_part_folder_is_cleared(self):
        part = self.root / 'data' / '3dconnexionjs.part'
        (part / 'junk').mkdir(parents=True)
        dest = self.install(tarball(GOOD_MEMBERS))
        self.assertEqual((part.exists(), 'junk' in self.files(dest)), (False, False))

    def test_cut_off_download_is_reported_by_main(self):
        data = tarball(GOOD_MEMBERS)[:-30]
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(serve, 'LIB_SHA512', sha(data)), mock.patch.object(serve.add_mouse_lib, '__defaults__', (None, lambda url: data)), \
                mock.patch.object(serve, 'LIBS', (self.root / 'data',)), \
                mock.patch.object(sys, 'argv', ['serve.py', '--add-3d-mouse']), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = serve.main()
        self.assertEqual(code, 1)
        self.assertTrue(err.getvalue().startswith('3D mouse library not installed: '))

    def test_cut_off_download_leaves_nothing(self):
        data = tarball(GOOD_MEMBERS)[:-30]
        with self.assertRaises(EOFError):
            self.install(data)
        self.assertEqual(list(self.root.rglob('*.js')), [])

    def test_wrong_checksum_message(self):
        with self.assertRaises(serve.BadInput) as cm:
            self.install(tarball(GOOD_MEMBERS), digest='AAAA')
        self.assertEqual(str(cm.exception), "the download doesn't match npm's checksum for 3DconnexionJS %s; nothing installed"
                         % serve.LIB_VERSION)

    def test_missing_module_message(self):
        with self.assertRaises(serve.BadInput) as cm:
            self.install(tarball([('package/LicenseAgreementSDK.txt', b'license')]))
        self.assertEqual(str(cm.exception), 'the package has no %s; nothing installed' % serve.LIB_FILE)
        self.assertFalse((self.root / 'data' / '3dconnexionjs.part').exists())


def _evil_member_test(member):
    def test(self):
        dest = self.install(tarball(GOOD_MEMBERS + [member]))
        self.assertEqual(self.files(dest), ['LicenseAgreementSDK.txt', 'build', 'build/3dconnexion.module.min.js'])
        self.assertEqual(list(self.root.rglob('evil.js')), [])
    return test


for _name, _member in EVIL_MEMBERS.items():
    setattr(AddMouseLibTest, 'test_tar_member_skipped_' + _name, _evil_member_test(_member))


# ========================================================================== add_launch_entry()

class LaunchJsonTest(Base):
    def entry(self):
        return {'name': 'cad-apprentice viewer', 'runtimeExecutable': 'python' if os.name == 'nt' else 'python3',
                'runtimeArgs': [SERVE_PY, str(self.project), '--port', '8770'], 'port': 8770, 'autoPort': True}

    def launch(self):
        return self.root / 'session' / '.claude' / 'launch.json'

    def write(self, doc):
        self.launch().parent.mkdir(parents=True)
        self.launch().write_text(doc if isinstance(doc, str) else json.dumps(doc))

    def test_new_file_exact_text(self):
        f = serve.add_launch_entry(str(self.root / 'session'), self.project)
        doc = {'version': '0.0.1', 'configurations': [self.entry()]}
        self.assertEqual((f, f.read_text()), (self.launch(), json.dumps(doc, indent=2) + '\n'))

    def test_existing_version_and_other_keys_kept(self):
        self.write({'version': '0.0.9', 'extra': {'a': 1}, 'configurations': []})
        doc = json.loads(serve.add_launch_entry(self.root / 'session', self.project).read_text())
        self.assertEqual(doc, {'version': '0.0.9', 'extra': {'a': 1}, 'configurations': [self.entry()]})

    def test_file_with_no_configurations_gets_them(self):
        self.write({'version': '0.0.1'})
        doc = json.loads(serve.add_launch_entry(self.root / 'session', self.project).read_text())
        self.assertEqual(doc['configurations'], [self.entry()])

    def test_old_entry_moves_to_the_end_odd_entries_kept(self):
        self.write({'configurations': [{'name': 'cad-apprentice viewer', 'port': 1}, 'odd', {'name': 'web'}]})
        doc = json.loads(serve.add_launch_entry(self.root / 'session', self.project).read_text())
        self.assertEqual(doc['configurations'], ['odd', {'name': 'web'}, self.entry()])

    def test_configurations_not_a_list_left_alone(self):
        self.write('{"configurations": {"a": 1}}')
        with self.assertRaises(serve.BadInput) as cm:
            serve.add_launch_entry(self.root / 'session', self.project)
        self.assertEqual(str(cm.exception), '%s has no list of configurations; add the entry by hand' % self.launch())
        self.assertEqual(self.launch().read_text(), '{"configurations": {"a": 1}}')

    def test_attach_localhost_drops_path_and_query(self):
        f = serve.add_launch_entry(self.root / 'session', self.project, attach='http://localhost:9001/x?y=1#z')
        self.assertEqual(json.loads(f.read_text())['configurations'],
                         [{'name': 'cad-apprentice viewer', 'url': 'http://localhost:9001', 'port': 9001}])

    def test_attach_refused_for_other_addresses(self):
        for bad in ('http://[::1]:8770/', 'http://0.0.0.0:8770/', 'http://127.0.0.1:0/', 'ftp://127.0.0.1:8770/',
                    '127.0.0.1:8770', 'http://127.0.0.2:8770/'):
            with self.subTest(url=bad), self.assertRaises(serve.BadInput) as cm:
                serve.add_launch_entry(self.root / 'session', self.project, attach=bad)
            self.assertEqual(str(cm.exception), '--attach needs the address the server printed, like http://127.0.0.1:8770/')
        self.assertFalse(self.launch().exists())

    def test_attach_with_an_impossible_port_is_bad_input(self):
        with self.assertRaises(serve.BadInput):
            serve.add_launch_entry(self.root / 'session', self.project, attach='http://127.0.0.1:99999/')


# =========================================================== make_server() and stop_when_idle()

class ServerStartTest(Base):
    def test_port_zero_is_any_free_port_on_this_computer_only(self):
        srv = serve.make_server(self.project / 'stl' / '..', 0)
        self.addCleanup(srv.server_close)
        self.assertEqual(srv.server_address[0], '127.0.0.1')
        self.assertGreater(srv.server_address[1], 0)
        self.assertEqual(srv.RequestHandlerClass.project, self.project, 'the project folder, resolved')
        self.assertLessEqual(srv.last_request, serve.time.monotonic())

    def test_busy_port_moves_up(self):
        s = socket.socket()
        self.addCleanup(s.close)
        s.bind(('127.0.0.1', 0))
        s.listen()
        busy = s.getsockname()[1]
        srv = serve.make_server(self.project, busy)
        self.addCleanup(srv.server_close)
        self.assertIn(srv.server_address[1], range(busy + 1, busy + 21))

    def test_tries_each_port_in_turn(self):
        tried = []

        def fake(addr, handler):
            tried.append(addr)
            if len(tried) < 4:
                raise OSError('busy')
            return types.SimpleNamespace()
        with mock.patch.object(serve, 'ThreadingHTTPServer', fake):
            srv = serve.make_server(self.project, 9000)
        self.assertEqual(tried, [('127.0.0.1', p) for p in (9000, 9001, 9002, 9003)])
        self.assertTrue(hasattr(srv, 'last_request'))

    def test_no_free_port(self):
        with mock.patch.object(serve, 'ThreadingHTTPServer', side_effect=OSError('busy')) as fake:
            with self.assertRaises(SystemExit) as cm:
                serve.make_server(self.project, 9000)
        self.assertEqual((str(cm.exception), fake.call_count), ('No free port from 9000 to 9020', 21))

    def test_stop_when_idle_sleeps_then_stops(self):
        clock = FakeClock()
        srv = types.SimpleNamespace(last_request=0.0, shutdown=mock.Mock())
        out = io.StringIO()
        with clock.patch(), contextlib.redirect_stdout(out):
            serve.stop_when_idle(srv, 1)
        self.assertEqual((clock.sleeps, srv.shutdown.call_count, out.getvalue()),
                         ([5] * 12, 1, 'no page open for 1 minutes; stopped\n'))   # every 5 s: --watch sees the server's file again soon

    def test_stop_when_idle_waits_while_pages_ask(self):
        def ask(clock):
            if len(clock.sleeps) == 1:
                srv.last_request = clock.now
        clock = FakeClock(ask)
        srv = types.SimpleNamespace(last_request=0.0, shutdown=mock.Mock())
        with clock.patch(), contextlib.redirect_stdout(io.StringIO()):
            serve.stop_when_idle(srv, 1)
        self.assertEqual((clock.sleeps, srv.shutdown.call_count), ([5] * 13, 1))

    def test_stop_when_idle_short_time_sleeps_short(self):
        clock = FakeClock()
        srv = types.SimpleNamespace(last_request=0.0, shutdown=mock.Mock())
        out = io.StringIO()
        with clock.patch(), contextlib.redirect_stdout(out):
            serve.stop_when_idle(srv, 0.05)
        self.assertEqual((clock.sleeps, out.getvalue()), ([3], 'no page open for 0.05 minutes; stopped\n'))


# ========================================================================================= main()

class MainTest(Base):
    def run_main(self, *args, env=None):
        out, err = io.StringIO(), io.StringIO()

        def make_server(project, port):
            # main() never closes its server; close it here once the test ends
            srv = REAL_MAKE_SERVER(project, port)
            self.addCleanup(srv.server_close)
            return srv
        with mock.patch.object(sys, 'argv', ['serve.py', *args]), mock.patch.dict(os.environ, env or {}), \
                mock.patch.object(serve, 'make_server', make_server), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = serve.main()
        return code, out.getvalue(), err.getvalue()

    def test_lib_folder(self):
        self.assertEqual(self.run_main('--lib-folder'), (0, '%s\n' % serve.LIBS[0], ''))

    def test_add_3d_mouse_success(self):
        dest = self.root / 'lib' / '3dconnexionjs'
        with mock.patch.object(serve, 'add_mouse_lib', return_value=dest):
            code, out, err = self.run_main('--add-3d-mouse')
        self.assertEqual((code, err), (0, ''))
        self.assertEqual(out.splitlines()[:2], ['3DconnexionJS %s installed in %s' % (serve.LIB_VERSION, dest),
                                                "It comes under 3Dconnexion's SDK license: %s" % (dest / 'LicenseAgreementSDK.txt')])

    def test_add_3d_mouse_failures_say_why(self):
        for e in (OSError('offline'), serve.BadInput('bad sum'), tarfile.ReadError('bad tar')):
            with self.subTest(e=e), mock.patch.object(serve, 'add_mouse_lib', side_effect=e):
                self.assertEqual(self.run_main('--add-3d-mouse'), (1, '', '3D mouse library not installed: %s\n' % e))

    def test_no_project(self):
        with self.assertRaises(SystemExit) as cm:
            self.run_main()
        self.assertEqual(cm.exception.code, 2)

    def test_project_not_a_folder(self):
        with self.assertRaises(SystemExit) as cm:
            self.run_main(str(self.project / 'secret.txt'))
        self.assertEqual(str(cm.exception), '%s is not a folder' % (self.project / 'secret.txt'))

    def test_bad_view_json_stops_before_serving(self):
        self.view('{"parts": []}')
        with self.assertRaises(SystemExit) as cm:
            self.run_main(str(self.project), '--port', '0')
        self.assertEqual(str(cm.exception), 'view.json needs a "parts" list with at least one part')
        self.assertFalse(self.notes().exists(), 'no .had either')

    def test_launch_json_declares_and_says_so(self):
        code, out, err = self.run_main(str(self.project), '--launch-json', str(self.root / 's'))
        f = self.root / 's' / '.claude' / 'launch.json'
        self.assertEqual((code, out, err), (0, 'declared "cad-apprentice viewer" in %s\n' % f, ''))
        self.assertEqual(json.loads(f.read_text())['configurations'][0]['runtimeArgs'][1], str(self.project))

    def test_launch_json_bad_attach_returns_1(self):
        code, out, err = self.run_main(str(self.project), '--launch-json', str(self.root / 's'), '--attach', 'http://evil.example:1/')
        self.assertEqual((code, out), (1, ''))
        self.assertTrue(err.startswith('launch.json not changed: --attach needs'), err)

    def test_launch_json_tells_about_the_mouse_library(self):
        with mock.patch.object(serve, 'find_mouse', return_value=True):
            code, out, _ = self.run_main(str(self.project), '--launch-json', str(self.root / 's'))
        self.assertEqual((code, out.splitlines()[1].startswith('3D mouse: one is plugged in')), (0, True))

    def test_next_note_none_comes(self):
        self.assertEqual(self.run_main(str(self.project), '--next-note', '--wait', '0'), (1, 'no new note in 0 minutes\n', ''))

    def test_next_note_prints_new_paths(self):
        serve.start_had(self.project)
        (self.notes() / 'a.json').write_text('{}')
        self.assertEqual(self.run_main(str(self.project), '--next-note', '--wait', '0'), (0, '%s\n' % (self.notes() / 'a.json'), ''))

    def test_serves_then_stops_when_idle(self):
        code, out, _ = self.run_main(str(self.project), '--port', '0', '--idle', '0.0005')
        lines = out.splitlines()
        self.assertIsNone(code)
        self.assertRegex(lines[0], r'^viewer: http://127\.0\.0\.1:\d+/$')
        self.assertEqual(lines[1:], ['notes go to: %s' % self.notes(), 'no page open for 0.0005 minutes; stopped'])
        self.assertEqual((self.notes() / '.had').read_text(), '')

    def test_port_from_env_and_mouse_hint_on_start(self):
        with mock.patch.object(serve, 'find_mouse', return_value=True):
            code, out, _ = self.run_main(str(self.project), '--idle', '0.0005', env={'PORT': '0'})
        lines = out.splitlines()
        self.assertNotIn(':8770/', lines[0])
        self.assertTrue(lines[2].startswith('3D mouse: one is plugged in'), lines)


# ===================================================================================== HTTP

class HttpRoutesTest(HttpBase):
    def test_scene_json_headers(self):
        code, h, body = self.get('/scene.json?t=123')
        self.assertEqual((code, h['content-type'], h['cache-control'], int(h['content-length'])),
                         (200, 'application/json', 'no-store', len(body)))
        self.assertEqual([p['name'] for p in json.loads(body)['parts']], ['board', 'deck'])

    def test_scene_json_os_error_is_500(self):
        (self.project / 'view.json').mkdir()
        code, h, body = self.get('/scene.json')
        self.assertEqual((code, h['content-type']), (500, 'application/json'))
        self.assertEqual(json.loads(body)['error'], "a project file can't be read (the viewer's log says which)")

    def test_scene_json_bad_view_exact_error(self):
        self.view('{"parts": [{"name": "a"}]}')
        self.assertEqual((self.get('/scene.json')[0], json.loads(self.get('/scene.json')[2])),
                         (500, {'error': 'parts[0] ("a") needs one of "stl", "step" or "children"'}))

    def test_mouse_json_with_the_library(self):
        lib = self.root / 'lib'
        (lib / serve.LIB_FILE).parent.mkdir(parents=True)
        (lib / serve.LIB_FILE).write_text('x')
        with mock.patch.object(serve, 'LIBS', (lib,)), mock.patch.object(serve, 'find_mouse', return_value=True):
            code, h, body = self.get('/mouse.json')
        self.assertEqual((code, h['content-type'], json.loads(body)), (200, 'application/json', {'found': True, 'lib': True}))

    def test_told_json_reads_the_file_and_shrugs_off_a_broken_one(self):
        self.notes().mkdir()
        (self.notes() / '.told.json').write_text('{"a": "b"}')
        self.assertEqual(json.loads(self.get('/told.json')[2]), {'a': 'b'})
        (self.notes() / '.told.json').write_text('{ broken')
        self.assertEqual((self.get('/told.json')[0], json.loads(self.get('/told.json')[2])), (200, {}))

    def test_reading_writes_nothing(self):
        for path in ('/scene.json', '/mouse.json', '/told.json', '/', '/project/stl/deck.stl'):
            self.assertEqual(self.get(path)[0], 200, path)
        self.assertFalse(self.notes().exists())

    def test_page_and_scripts_are_the_files_with_their_types(self):
        here = Path(serve.__file__).resolve().parent
        for path, kind in (('/', 'text/html'), ('/index.html', 'text/html'), ('/app.js', 'text/javascript'),
                           ('/three/three.module.min.js', 'text/javascript')):
            code, h, body = self.get(path)
            self.assertEqual((code, h['content-type'].split(';')[0], h['cache-control']), (200, kind, 'no-store'), path)
            self.assertEqual(body, (here / (serve.PAGE[path])).read_bytes(), path)

    def test_head_is_405_with_no_body(self):
        for path in ('/', '/scene.json', '/project/stl/deck.stl'):
            code, h, body = self.req('HEAD', path)
            self.assertEqual((code, body, h['cache-control']), (405, b'', 'no-store'), path)

    def test_other_methods_are_501(self):
        for method in ('PUT', 'DELETE', 'PATCH'):
            self.assertEqual(self.req(method, '/notes', b'{}')[0], 501, method)

    def test_post_to_other_paths_is_404(self):
        for path in ('/scene.json', '/notes/', '/told.json', '/', '/project/stl/deck.stl'):
            self.assertEqual(self.post(path, GOOD_NOTE)[0], 404, path)

    def test_errors_also_say_no_store(self):
        for code, h, _ in (self.get('/nothing'), self.get('/', headers={'Host': 'evil.example'})):
            self.assertEqual(h['cache-control'], 'no-store', code)

    def test_each_request_counts_as_activity(self):
        self.srv.last_request = 0.0
        self.get('/nothing')
        self.assertGreater(self.srv.last_request, 0.0)


class HttpHostsTest(HttpBase):
    def test_localhost_by_name_is_ours(self):
        self.assertEqual(self.get('/scene.json', headers={'Host': 'localhost:%d' % self.port})[0], 200)

    def test_hosts_refused(self):
        for host in ('127.0.0.1', '127.0.0.1:%d' % (self.port + 1), 'LOCALHOST:%d' % self.port, '[::1]:%d' % self.port,
                     'evil.example:%d' % self.port, ''):
            self.assertEqual(self.get('/scene.json', headers={'Host': host})[0], 403, host)

    def test_no_host_header_refused(self):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        c.putrequest('GET', '/scene.json', skip_host=True)
        c.endheaders()
        self.assertEqual(c.getresponse().status, 403)
        c.close()

    def test_origin_localhost_may_post(self):
        code, _, body = self.post('/told', b'{"a": "b"}', {'Origin': 'http://localhost:%d' % self.port})
        self.assertEqual((code, json.loads(body)), (200, {'a': 'b'}))

    def test_origins_refused(self):
        for origin in ('null', 'http://127.0.0.1:%d' % (self.port + 1), 'http://evil.example', 'file://'):
            self.assertEqual(self.post('/told', b'{"a": "b"}', {'Origin': origin})[0], 403, origin)
        self.assertFalse(self.notes().exists())

    def test_fetch_site_other_than_same_origin_refused(self):
        for site in ('same-site', 'none', 'cross-site'):
            self.assertEqual(self.post('/notes', GOOD_NOTE, {'Sec-Fetch-Site': site})[0], 403, site)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.post('/notes', GOOD_NOTE, {'Sec-Fetch-Site': 'same-origin'})[0], 200)


    def test_refusals_say_why_in_json_and_close(self):
        # Each refusal is JSON the page can show, and closes: a body the server didn't read may follow.
        cases = (
            (self.get('/scene.json', headers={'Host': 'evil.example:%d' % self.port}),
             403, 'only pages on this server may use it'),
            (self.post('/told', b'{"a": "b"}', {'Origin': 'http://evil.example'}),
             403, 'only pages on this server may use it'),
            (self.post('/notes', GOOD_NOTE, {'Sec-Fetch-Site': 'cross-site'}),
             403, "only this viewer's own pages may do that"),
            (self.get('/customize.json', headers={'Sec-Fetch-Site': 'cross-site'}),
             403, "only this viewer's own pages may do that"),
            (self.post('/notes', GOOD_NOTE, {'Content-Type': 'text/plain'}),
             415, 'the page sent the wrong kind of data'),
            (self.post('/told', b'{"a": "%s"}' % (b'x' * (serve.MAX_TOLD + 10))), 413, 'too big to send'),
        )
        for (code, h, body), want, words in cases:
            self.assertEqual((code, h['content-type'], json.loads(body)), (want, 'application/json', {'error': words}), words)
            self.assertEqual(h['connection'], 'close', words)

    def test_a_note_too_big_says_so(self):
        s = socket.create_connection(('127.0.0.1', self.port), timeout=5)
        s.sendall(b'POST /notes HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nContent-Type: application/json\r\n'
                  b'Content-Length: %d\r\n\r\n' % (self.port, serve.MAX_NOTE + 1))
        data = b''
        while chunk := s.recv(4096):
            data += chunk
        s.close()
        self.assertEqual(json.loads(data.split(b'\r\n\r\n', 1)[1]),
                         {'error': 'the note is too big to save (the picture, most likely)'})


class HttpPostTest(HttpBase):
    def test_note_saved_answer_and_log_line(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code, h, body = self.post('/notes', GOOD_NOTE, {'Content-Type': 'application/json; charset=utf-8'})
        rel = json.loads(body)['saved']
        self.assertEqual((code, h['content-type']), (200, 'application/json'))
        self.assertRegex(rel, r'^notes/' + NOTE_NAME.pattern[1:])
        self.assertEqual(out.getvalue(), 'note saved: %s\n' % (self.project / rel))

    def test_notes_in_one_second_over_http(self):
        with mock.patch.object(serve, 'datetime', mock.Mock(now=lambda: datetime(2026, 1, 2, 3, 4, 5))), \
                contextlib.redirect_stdout(io.StringIO()):
            saved = [json.loads(self.post('/notes', GOOD_NOTE)[2])['saved'] for _ in range(3)]
        self.assertEqual(saved, ['notes/2026-01-02_030405.json', 'notes/2026-01-02_030405_2.json', 'notes/2026-01-02_030405_3.json'])

    def test_bad_note_exact_error(self):
        code, h, body = self.post('/notes', {'png': PNG})
        self.assertEqual((code, json.loads(body)), (400, {'error': 'the marks were missing. Try again.'}))

    def test_notes_folder_is_a_file_note_500_told_500(self):
        self.notes().write_text('x')
        code, _, body = self.post('/notes', GOOD_NOTE)
        self.assertEqual(code, 500)
        self.assertEqual(json.loads(body)['error'], "can't write to the notes folder")   # the detail goes to the log
        self.assertEqual(self.post('/told', b'{"a": "b"}')[0], 500)

    def test_told_errors_exact(self):
        for body, words in ((b'{a}', 'not JSON'), (b'{"a": 1}', 'expected {"name": "value"}, short strings')):
            code, _, data = self.post('/told', body)
            self.assertEqual((code, json.loads(data)), (400, {'error': words}), body)

    def test_told_size_limit_exact(self):
        fits = b'{"a": "b"}'.ljust(serve.MAX_TOLD)
        self.assertEqual(self.post('/told', fits)[0], 200)
        self.assertEqual(self.post('/told', fits + b' ')[0], 413)

    def test_zero_and_negative_length_refused(self):
        for n in ('0', '-5'):
            c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
            c.putrequest('POST', '/notes')
            for k, v in (('Host', '127.0.0.1:%d' % self.port), ('Content-Type', 'application/json'), ('Content-Length', n)):
                c.putheader(k, v)
            c.endheaders()
            self.assertEqual(c.getresponse().status, 413, n)
            c.close()

    def test_huge_note_refused_before_reading_it(self):
        s = socket.create_connection(('127.0.0.1', self.port), timeout=5)
        s.sendall(b'POST /notes HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nContent-Type: application/json\r\n'
                  b'Content-Length: %d\r\n\r\n' % (self.port, serve.MAX_NOTE + 1))
        data = b''
        while chunk := s.recv(4096):
            data += chunk
        s.close()
        self.assertTrue(data.startswith(b'HTTP/1.0 413') or data.startswith(b'HTTP/1.1 413'), data[:40])
        self.assertFalse(self.notes().exists())


# Paths that must never send anything: escapes from the project, encoded tricks, folders.
REFUSED_PATHS = {
    'project_dot_dot': '/project/../outside.stl',
    'project_encoded_dot_dot': '/project/%2e%2e/outside.stl',
    'project_double_encoded_dot_dot': '/project/%252e%252e/outside.stl',
    'project_encoded_slashes': '/project/..%2F..%2Foutside.stl',
    'project_backslashes': '/project/..%5Coutside.stl',
    'project_backslash_inside': '/project/stl%5Cdeck.stl',
    'project_overlong_utf8_dots': '/project/%c0%ae%c0%ae/outside.stl',
    'project_null_then_stl': '/project/secret.txt%00.stl',
    'project_folder': '/project/stl',
    'project_root': '/project/',
    'project_no_slash': '/project',
    'project_view_json': '/project/view.json',
    'project_note_json': '/project/notes/a.json',
    'project_folder_named_stl': '/project/stl/dir.stl/',
    'project_link_outside': '/project/stl/out.stl',
    'project_link_loop': '/project/stl/loop.stl',
    'root_dot_dots_to_etc': '/%2e%2e/%2e%2e/%2e%2e/etc/passwd',
    'kit_test_file': '/test_serve.py',
    'kit_sample_script': '/make_sample.py',
    'kit_folder': '/three/addons/',
    'vendor_root': '/vendor/',
    'vendor_no_slash': '/vendor',
}


class HttpCustomizeTest(HttpBase):
    """The Customizer's routes, with a stand-in Customizer: what reaches it and what comes back."""

    def setUp(self):
        super().setUp()
        h = self.srv.RequestHandlerClass
        real = h.customizer
        self.addCleanup(real.close)
        self.c = h.customizer = mock.Mock()
        self.c.status.return_value = {'available': True, 'state': 'idle'}
        self.c.set_values.return_value = {'available': True, 'state': 'waiting'}
        self.c.stop_render.return_value = {'available': True, 'state': 'idle'}
        self.c.shown_values.return_value = None

    def answer(self, r):
        code, _, body = r
        return code, json.loads(body)

    def test_status(self):
        self.assertEqual(self.answer(self.get('/customize.json')), (200, {'available': True, 'state': 'idle'}))

    def test_values_reach_the_customizer(self):
        self.assertEqual(self.answer(self.post('/customize', {'values': {'width': 50}})),
                         (200, {'available': True, 'state': 'waiting'}))
        self.c.set_values.assert_called_once_with({'width': 50}, [])
        self.c.set_values.reset_mock()
        self.post('/customize', {'values': {'width': 500}, 'outside': ['width']})
        self.c.set_values.assert_called_once_with({'width': 500}, ['width'])

    def test_bad_bodies(self):
        for body, words in ((b'{x', 'not JSON'), (b'[1]', 'expected an object'),
                            (b'{}', 'expected {"values": {"name": value}}')):
            self.assertEqual(self.answer(self.post('/customize', body)), (400, {'error': words}), body)
        self.c.set_values.side_effect = serve.customize.BadValues('Width: at most 100')
        self.assertEqual(self.answer(self.post('/customize', {'values': {'width': 1000}})),
                         (400, {'error': 'Width: at most 100'}))

    def test_size_cap_and_same_origin(self):
        big = json.dumps({'values': {'label': 'x' * serve.MAX_VALUES}}).encode()
        self.assertEqual(self.post('/customize', big)[0], 413)
        self.assertEqual(self.post('/customize', {'values': {}}, {'Sec-Fetch-Site': 'cross-site'})[0], 403)
        self.assertEqual(self.post('/customize', {'values': {}}, {'Content-Type': 'text/plain'})[0], 415)
        self.assertEqual(self.post('/customize', {'values': {}}, {'Host': 'evil.example:%d' % self.port})[0], 403)
        self.c.set_values.assert_not_called()

    def test_cancel_and_tell(self):
        self.assertEqual(self.post('/customize/cancel', {})[0], 200)
        self.c.stop_render.assert_called_once_with()
        self.c.tell.return_value = self.project / 'notes' / 'a.json'
        self.assertEqual(self.answer(self.post('/customize/tell', {})), (200, {'saved': 'notes/a.json'}))
        self.c.tell.return_value = None
        self.assertEqual(self.post('/customize/tell', {})[0], 500)

    def test_save(self):
        self.c.save_rows.return_value = {'rows': [], 'design': 'd.scad', 'busy': '', 'unbuilt': False}
        self.assertEqual(self.answer(self.post('/customize/save', {'check': True, 'values': {'width': 50}}))[0], 200)
        self.c.save_rows.assert_called_once_with(values={'width': 50})
        self.c.save.return_value = {'saved': ['width'], 'agent': [], 'note': 'notes/a.json'}
        self.assertEqual(self.answer(self.post('/customize/save', {'values': {'width': 50}, 'expect': {'width': 40}})),
                         (200, {'saved': ['width'], 'agent': [], 'note': 'notes/a.json'}))
        self.c.save.assert_called_once_with({'width': 50}, {'width': 40})
        # The file moved since the dialog read it: 409 with its values now, nothing written.
        self.c.save.side_effect = serve.customize.FileChanged([{'name': 'width', 'file': 45}])
        code, body = self.answer(self.post('/customize/save', {'values': {'width': 50}, 'expect': {'width': 40}}))
        self.assertEqual((code, body['rows']), (409, [{'name': 'width', 'file': 45}]))
        # The save went wrong and the old file is back: its own words, 500. Another write error is plain.
        self.c.save.side_effect = serve.save_values.SaveFailed('the file came out wrong, so the old one was restored (width)')
        code, body = self.answer(self.post('/customize/save', {'values': {'width': 50}, 'expect': {'width': 40}}))
        self.assertEqual((code, body), (500, {'error': 'the file came out wrong, so the old one was restored (width)'}))
        self.c.save.side_effect = PermissionError(13, 'Permission denied')
        with contextlib.redirect_stdout(io.StringIO()):
            code, body = self.answer(self.post('/customize/save', {'values': {'width': 50}, 'expect': {'width': 40}}))
        self.assertEqual((code, body), (500, {'error': "can't write the design file"}))

    def test_scene_swaps_in_the_preview(self):
        self.assertEqual(self.get('/scene.json')[0], 200)
        self.assertEqual(self.c.swap.call_count, 1)

    def test_a_comment_on_a_preview_says_so(self):
        with contextlib.redirect_stdout(io.StringIO()):
            rel = json.loads(self.post('/notes', GOOD_NOTE)[2])['saved']
            note = json.loads((self.project / rel).read_text())
            self.assertNotIn('customizer_values', note)
            self.c.shown_values.return_value = {'width': 50}
            rel = json.loads(self.post('/notes', GOOD_NOTE)[2])['saved']
        note = json.loads((self.project / rel).read_text())
        self.assertEqual(note['customizer_values'], {'width': 50})
        self.assertIn('Customizer preview', note['customizer_text'])

    def test_no_customizer(self):
        self.srv.RequestHandlerClass.customizer = None
        self.assertEqual(self.answer(self.get('/customize.json')),
                         (200, {'available': False, 'why': 'no Customizer on this server'}))
        self.assertEqual(self.answer(self.post('/customize', {'values': {}})),
                         (400, {'error': 'no Customizer on this server'}))


class HttpStalledTest(HttpBase):
    def test_a_post_that_stops_sending_lets_go_of_its_thread(self):
        # The body says 100 bytes and sends 10: the server waits only its read timeout, then closes.
        self.srv.RequestHandlerClass.timeout = 0.3
        self.srv.handle_error = lambda *a: None
        s = socket.create_connection(('127.0.0.1', self.port), timeout=5)
        self.addCleanup(s.close)
        s.sendall(('POST /told HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nContent-Type: application/json\r\n'
                   'Content-Length: 100\r\n\r\n{"a": "b"' % self.port).encode())
        t0 = datetime.now()
        rest = s.recv(4096)          # the server gives up: a 408 answer, then it closes
        self.assertTrue(rest.startswith(b'HTTP/1.0 408'), rest[:40])
        self.assertIn(b'the upload stopped partway', rest)
        self.assertLess((datetime.now() - t0).total_seconds(), 3)

    def test_a_note_that_stops_sending_gets_408_too(self):
        self.srv.RequestHandlerClass.timeout = 0.3
        s = socket.create_connection(('127.0.0.1', self.port), timeout=5)
        self.addCleanup(s.close)
        s.sendall(('POST /notes HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nContent-Type: application/json\r\n'
                   'Content-Length: 100\r\n\r\n{"png"' % self.port).encode())
        self.assertTrue(s.recv(4096).startswith(b'HTTP/1.0 408'))

    def test_a_note_nested_too_deep_is_a_400(self):
        for body in (b'[' * 20000, b'[' * 20000 + b']' * 20000):
            code, _, data = self.post('/notes', body)
            self.assertEqual(code, 400)
            self.assertIn('the picture data was broken', json.loads(data)['error'])

    def test_the_read_timeout_is_30_seconds(self):
        self.assertEqual(serve.Handler.timeout, 30)


class HttpRefusedPathsTest(HttpBase):
    def setUp(self):
        super().setUp()
        (self.project / 'notes').mkdir()
        (self.project / 'notes' / 'a.json').write_text('{}')
        (self.project / 'view.json').write_text('{"parts": [{"name": "a", "stl": "stl/deck.stl"}]}')
        (self.project / 'stl' / 'dir.stl').mkdir()
        (self.project / 'stl' / 'out.stl').symlink_to(self.root / 'outside.stl')
        (self.project / 'stl' / 'loop.stl').symlink_to(self.project / 'stl' / 'loop.stl')
        (self.project / 'stl' / '.git').mkdir()
        (self.project / 'stl' / '.git' / 'x.stl').write_bytes(STL)

    def test_absolute_path_outside(self):
        self.assertEqual(self.get('/project/' + str(self.root / 'outside.stl'))[0], 404)

    def test_hidden_file_inside_is_served(self):
        # Only stl/ listings skip hidden files; a model file named directly is sent.
        self.assertEqual(self.get('/project/stl/.git/x.stl')[0], 200)

    def test_vendor_null_byte_is_404(self):
        self.srv.handle_error = lambda *a: None          # keep the traceback out of the test output
        self.assertEqual(self.get('/vendor/a%00.js')[0], 404)


def _refused_test(path):
    def test(self):
        code, _, body = self.get(path)
        self.assertEqual(code, 404, path)
        self.assertNotIn(b'solid outside', body)
    return test


for _name, _path in REFUSED_PATHS.items():
    setattr(HttpRefusedPathsTest, 'test_refused_' + _name, _refused_test(_path))


# Odd but harmless ways to name a project file: each sends exactly that file.
SERVED_PATHS = {
    'with_version_query': ('/project/stl/deck.stl?v=1-2', 'deck.stl', 'model/stl'),
    'encoded_slash': ('/project/stl%2Fdeck.stl', 'deck.stl', 'model/stl'),
    'double_slash': ('/project//stl/deck.stl', 'deck.stl', 'model/stl'),
    'dot_part': ('/project/stl/./deck.stl', 'deck.stl', 'model/stl'),
    'up_and_back_inside': ('/project/stl/sub/../deck.stl', 'deck.stl', 'model/stl'),
    'space_in_name': ('/project/stl/my%20part.stl', 'my part.stl', 'model/stl'),
    'unicode_name': ('/project/stl/' + '%D0%BC%D0%BE%D1%81%D1%82.stl', 'мост.stl', 'model/stl'),
    'capital_suffix': ('/project/stl/ARM.STL', 'ARM.STL', 'model/stl'),
    'stp_suffix': ('/project/stl/pcb.stp', 'pcb.stp', 'model/step'),
    'link_inside': ('/project/stl/same.stl', 'deck.stl', 'model/stl'),
}


class HttpServedPathsTest(HttpBase):
    def setUp(self):
        super().setUp()
        for name in ('my part.stl', 'мост.stl', 'ARM.STL'):
            (self.project / 'stl' / name).write_bytes(name.encode() + b'\n' + STL)
        (self.project / 'stl' / 'pcb.stp').write_bytes(STEP)
        (self.project / 'stl' / 'same.stl').symlink_to(self.project / 'stl' / 'deck.stl')

    def test_vendor_js_type(self):
        lib = self.root / 'lib'
        (lib / 'x').mkdir(parents=True)
        (lib / 'x' / 'a.js').write_text('js')
        (lib / 'x' / 'b.wasm').write_bytes(b'\0asm')
        with mock.patch.object(serve, 'LIBS', (lib,)):
            for path, kind, body in (('/vendor/x/a.js', 'text/javascript', b'js'), ('/vendor/x/b.wasm', 'application/wasm', b'\0asm')):
                code, h, data = self.get(path)
                self.assertEqual((code, h['content-type'], h['cache-control'], data), (200, kind, 'no-store', body), path)


def _served_test(path, name, kind):
    def test(self):
        code, h, body = self.get(path)
        self.assertEqual((code, h['content-type'], h['cache-control']), (200, kind, 'no-store'), path)
        self.assertEqual(body, (self.project / 'stl' / name).read_bytes())
    return test


for _name, _case in SERVED_PATHS.items():
    setattr(HttpServedPathsTest, 'test_served_' + _name, _served_test(*_case))


class NoBrowserDialogsTest(unittest.TestCase):
    """The page never uses the browser's confirm(), alert() or prompt(): a browser built into an app
    answers them by itself, with Cancel, and the person never sees the question."""

    def test_no_native_dialogs(self):
        here = Path(__file__).parent
        for f in sorted(here.glob('*.js')) + [here / 'index.html']:
            for n, line in enumerate(f.read_text(encoding='utf-8').splitlines(), 1):
                line = line.split('//')[0]          # a comment may name them
                self.assertNotRegex(line, r'(?<![\w.])(confirm|alert|prompt)\s*\(|window\.(confirm|alert|prompt)\b',
                                    '%s:%d' % (f.name, n))


if __name__ == '__main__':
    unittest.main()

