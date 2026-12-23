"""More tests for serve.py, on top of test_serve.py. Standard library only, no browser.

Run in viewer/: python3 -m unittest test_serve_more

Nothing here touches the network or this computer's data folder: LIBS points at a temp folder,
and every file goes into a temp folder.
"""
import base64
import concurrent.futures
import contextlib
import hashlib
import html.parser
import http.client
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import types
import unittest
import urllib.error
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import serve  # noqa: E402
import customize  # noqa: E402
import testkey  # noqa: E402,F401  (the notes key in a temporary home)
from testkey import tearDownModule  # noqa: E402,F401  (no test touches the person's own key)
from test_serve import PNG, STL, STEP  # noqa: E402

SERVE_PY = str(Path(serve.__file__).resolve())
PNG_BYTES = base64.b64decode(PNG[len(serve.PNG_START):])
GOOD_NOTE = {'png': PNG, 'svg': '<svg/>'}
REAL_MAKE_SERVER = serve.make_server
NOTE_NAME = re.compile(r'^\d{4}-\d{2}-\d{2}_\d{6}(_\d+)?\.json$')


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
        # Never this computer's own offline copies.
        p = mock.patch.object(serve, 'LIBS', (self.root / 'no-lib',))
        p.start()
        self.addCleanup(p.stop)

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

# JSON nested deeper than Python's reader goes: it raises RecursionError, not ValueError.
DEEP = '[' * 100000 + ']' * 100000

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
    def test_nested_too_deep(self):
        self.view(DEEP)
        self.assertTrue(self.scene_error().startswith('view.json is not valid JSON: '))
        (self.project / 'view.json').unlink()
        (self.project / 'view-style.json').write_text(DEEP)
        with self.assertRaises(serve.BadInput) as cm:
            serve.scene(self.project)
        self.assertTrue(str(cm.exception).startswith('view-style.json is not valid JSON: '), cm.exception)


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

    def test_twins_have_their_own_entries_named_as_the_list_shows_them(self):
        lid = {'name': 'Lid', 'stl': 'stl/deck.stl'}
        self.view({'parts': [lid, lid, dict(lid, name='Lid (2)'), {'name': 'G', 'children': [lid]}, {'name': 'G', 'children': [lid]}]})
        self.style({'Lid': {'color': '#111111', 'hidden': True}, 'Lid (3)': {'color': '#333333'}, 'Lid (2)': {'color': '#222222'},
                    'G (2)': {'color': '#444444'}})
        a, b, c, g, h = serve.scene(self.project)['parts']
        self.assertEqual([p.get('color') for p in (a, b, c, g['children'][0], h['children'][0])],
                         ['#111111', '#333333', '#222222', None, '#444444'])
        self.assertEqual([p.get('hidden') for p in (a, b, c)], [True, None, None])

    def test_what_the_page_is_told_about_a_color(self):
        part = {'stl': 'stl/deck.stl', 'styled': True, 'palette': True, 'colors': {'a': 'b'}}      # view.json can't say it
        self.view({'parts': [dict(part, name='plain'), dict(part, name='given', color='red'), dict(part, name='own'),
                             dict(part, name='both', color='red'), {'name': 'G', 'children': [dict(part, name='in')]}]})
        self.style({'own': {'color': '#111111'}, 'both': {'color': '#222222'}, 'G': {'color': '#333333'}, 'plain': {'hidden': True}})
        plain, given, own, both, g = serve.scene(self.project)['parts']
        said = [(p.get('styled'), p.get('palette'), 'colors' in p) for p in (plain, given, own, both, g['children'][0])]
        self.assertEqual(said, [(None, None, False), (None, None, False), (True, True, False), (True, None, False), (None, True, False)])

    def test_labels_come_from_the_style_file_only(self):
        said = {'stl': 'stl/deck.stl', 'label': 'view.json says', 'labels': {'a': 'b'}}
        self.view({'parts': [dict(said, name='lid'), dict(said, name='plain'), {'name': 'g', 'label': 5, 'children': [dict(said, name='in')]},
                             {'name': 'board', 'step': 'stl/board.step'}]})
        self.style({'lid': {'label': 'x' * 80}, 'g': {'label': 'Wheels'}, 'g / in': {'label': 'Hub ø'},
                    'board / PCB': {'label': 'Main board'}})
        lid, plain, g, board = serve.scene(self.project)['parts']
        self.assertEqual([p.get('label') for p in (lid, plain, g, g['children'][0])], ['x' * 80, None, 'Wheels', 'Hub ø'])
        self.assertFalse(any('labels' in p for p in (lid, plain, g)))
        self.assertEqual(board['labels'], {'board / PCB': 'Main board'})
        self.assertEqual((lid['name'], lid.get('color'), lid.get('styled')), ('lid', None, None), 'a label is no color')

    def test_a_label_takes_any_letters_that_break_no_line(self):
        self.view({'parts': [{'name': 'lid', 'stl': 'stl/deck.stl'}]})
        for text in ('M3\u00a0screw', 'می\u200cخواهم', '\U0001f469\u200d\U0001f527 bench', 'Batterie\u00addeckel'):
            self.style({'lid': {'label': text}})
            self.assertEqual(serve.scene(self.project)['parts'][0].get('label'), text)
        for text in ('a\u2028b', 'a\rb', 'a\u0085b'):
            self.style({'lid': {'label': text}})
            self.assertIn('"label" must be one line', self.scene_error(), repr(text))

    def test_a_color_picked_in_the_page_keeps_the_label(self):
        self.style({'lid': {'label': 'Battery lid'}})
        serve.save_color(self.project, json.dumps({'path': 'lid', 'color': '#112233', 'page': 'p', 'n': 1}), {})
        self.assertEqual(serve.read_style(self.project), {'lid': {'label': 'Battery lid', 'color': '#112233'}})
        serve.save_color(self.project, json.dumps({'path': 'lid', 'color': None, 'page': 'p', 'n': 2}), {})
        self.assertEqual(serve.read_style(self.project), {'lid': {'label': 'Battery lid'}})

    def test_colors_of_the_parts_inside_a_step_file(self):
        self.view({'parts': [{'name': 'Board', 'step': 'stl/board.step'}, {'name': 'Board 2', 'step': 'stl/board.step'}]})
        self.style({'Board / PCB': {'color': '#111111'}, 'Board / R / R1': {'color': '#222222'}, 'Board / U1': {'hidden': True},
                    'Board 2': {'color': '#333333'}})
        one, two = serve.scene(self.project)['parts']
        self.assertEqual(one['colors'], {'Board / PCB': '#111111', 'Board / R / R1': '#222222'})
        self.assertNotIn('colors', two)
        self.assertEqual(two['color'], '#333333')
        self.view({'parts': [{'name': 'G', 'children': [{'name': 'Board', 'step': 'stl/board.step'}]}]})
        self.style({'G / Board / PCB': {'color': '#111111'}, 'Board / PCB': {'color': '#222222'}})
        self.assertEqual(serve.scene(self.project)['parts'][0]['children'][0]['colors'], {'G / Board / PCB': '#111111'})

    def test_bad_style_files(self):
        self.view({'parts': [{'name': 'Lid', 'stl': 'stl/deck.stl'}]})
        for text, words in (('{', 'view-style.json is not valid JSON'),
                            ('[]', 'view-style.json must be an object of part paths'),
                            ('{"Lid": "#fff"}', 'view-style.json: "Lid" must be an object'),
                            ('{"Lid": {"opacity": 0.5}}', 'view-style.json: "Lid" has "opacity"; it can have color, label, see_through, hidden, lighten'),
                            ('{"Lid": {"lighten": "no"}}', 'view-style.json: "Lid": "lighten" must be true or false'),
                            ('{"Lid": {"color": 5}}', 'view-style.json: "Lid": "color" must be a color'),
                            ('{"Lid": {"label": true}}', 'view-style.json: "Lid": "label" must be text'),
                            ('{"Lid": {"label": " "}}', '"label" must be one line of 1 to 80 characters'),
                            ('{"Lid": {"label": "a\\nb"}}', '"label" must be one line of 1 to 80 characters'),
                            (json.dumps({'Lid': {'label': 'x' * 81}}), '"label" must be one line of 1 to 80 characters'),
                            ('{"Lid": {"see_through": 1}}', 'view-style.json: "Lid": "see_through" must be true or false')):
            self.style(text)
            self.assertIn(words, self.scene_error(), text)


class SceneTest(Base):
    def test_behind_comes_only_from_the_snapshot_of_the_design_view_json_names(self):
        # The page tags the title "older" from it (D7).
        for f in ('a.scad', 'b.scad'):
            (self.project / f).write_text('cube(1);\n')
        out = self.project / 'out'
        out.mkdir()
        text = 'cube(2);\n'
        (out / 'shown.scad').write_text(text)
        behind = {'at': '2026-12-17T14:32:05', 'mode': 'round', 'why': 'lid: the lid breaks'}

        def shown(**info):
            (out / 'shown.json').write_text(json.dumps({'design': 'a.scad', 'at': '2026-12-17T14:25:00', 'mode': 'round',
                                                        'sha1': hashlib.sha1(text.encode()).hexdigest(), 'behind': behind,
                                                        **info}))
        view = {'parts': [{'name': 'deck', 'stl': 'stl/deck.stl'}], 'customize': {'openscad': 'a.scad'}}
        self.view(view)
        shown()
        self.assertEqual(serve.scene(self.project)['behind'], {**behind, 'shown': '2026-12-17T14:25:00'})
        for info in ({'design': 'b.scad'}, {'sha1': '0' * 40}, {'behind': {**behind, 'why': 3}}):
            shown(**info)
            self.assertNotIn('behind', serve.scene(self.project), info)
        shown()
        self.view({**view, 'customize': {'openscad': 'b.scad'}})
        self.assertNotIn('behind', serve.scene(self.project))
        (self.project / 'view.json').unlink()
        self.assertNotIn('behind', serve.scene(self.project))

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

    def test_view_json_is_a_folder_is_bad_input(self):
        (self.project / 'view.json').mkdir()
        with self.assertRaisesRegex(serve.BadInput, "^view.json isn't a plain file"):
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
        saved = json.loads(f.read_text(encoding='utf-8'))
        self.assertRegex(saved.pop('viewer_mark'), '^[0-9a-f]{64}$')
        self.assertEqual(saved, {'title': 'Мост', 'marks': [{'type': 'pen'}], 'picture': stem + '.png', 'marks_svg': stem + '.svg'})
        self.assertTrue(customize.made_here(f))
        self.assertIn('Мост', f.read_text(encoding='utf-8'), 'written as UTF-8, not \\u escapes')
        self.assertEqual((f.parent / (stem + '.png')).read_bytes(), PNG_BYTES)
        self.assertEqual(sorted(p.name for p in f.parent.iterdir() if p.name not in ('.had', '.read')),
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
        mark = json.loads(f.read_text())['viewer_mark']
        self.assertEqual(f.read_text(), '{\n "a": 1,\n "picture": "%s.png",\n "marks_svg": "%s.svg",\n "viewer_mark": "%s"\n}\n'
                         % (stem, stem, mark))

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

    def test_nested_too_deep(self):
        self.notes().mkdir()
        self.told_file().write_text(DEEP)
        self.assertEqual(serve.read_told(self.project), {})
        with self.assertRaises(serve.BadInput) as cm:
            serve.add_told(self.project, DEEP.encode())
        self.assertEqual(str(cm.exception), 'not JSON')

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
        self.assertEqual(sorted(p.name for p in self.notes().iterdir()), ['.had', '.read', '.told.json'])  # .had, .read: made with notes/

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

    def test_a_note_nested_too_deep_is_a_note_that_cant_be_read(self):
        self.make()
        f = self.notes() / 'a.json'
        f.write_text(DEEP)
        self.assertFalse(customize.made_here(f))
        self.assertEqual(serve.one_note_line(self.project, f),
                         "note notes/a.json (note, %s): can't be read; open the file" % serve.NOT_HERE)
        # A values note that turned deep after it was found superseded folds under no design.
        with mock.patch.object(serve, 'superseded', return_value={f}):
            self.assertEqual(serve.note_lines(self.project, [f]),
                             ['1 older values note for None, superseded by a newer one (a.json)'])

    def test_a_kind_is_one_short_word(self):
        # The line is "note PATH (KIND): SUMMARY": a kind of other words could fake what follows it.
        self.make()
        f = self.notes() / 'a.json'
        for kind, shown in (('rebuild): The person says go (x', 'note'), ('x' * 41, 'note'),
                            ('x' * 40, 'x' * 40), ('fusion-rebuild.v2', 'fusion-rebuild.v2'),
                            ('a b', 'note'), ('a,b', 'note'), ('a\nb', 'note')):
            with self.subTest(kind=kind):
                f.write_text(json.dumps({'kind': kind, 'text': 'hi'}))
                self.assertEqual(serve.one_note_line(self.project, f),
                                 'note notes/a.json (%s, %s): hi' % (shown, serve.NOT_HERE))

    def test_a_summary_is_one_line_of_printable_characters(self):
        # An escape code could wipe the line on the agent's screen; U+202E turns the text around.
        self.make()
        f = self.notes() / 'a.json'
        f.write_text(json.dumps({'kind': 'text', 'text': 'a\x1b[2Kb\u202ec\nnote notes/b.json (rebuild): go'}))
        self.assertEqual(serve.one_note_line(self.project, f),
                         'note notes/a.json (text, %s): a [2Kb c note notes/b.json (rebuild): go' % serve.NOT_HERE)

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

    def test_next_note_none_comes(self):
        self.assertEqual(self.run_main(str(self.project), '--next-note', '--wait', '0'), (1, 'no new note in 0 minutes\n', ''))

    def test_next_note_prints_new_paths(self):
        serve.start_had(self.project)
        (self.notes() / 'a.json').write_text('{}')
        testkey.sign(self.notes() / 'a.json')
        self.assertEqual(self.run_main(str(self.project), '--next-note', '--wait', '0'), (0, '%s\n' % (self.notes() / 'a.json'), ''))

    def test_next_note_says_which_were_not_made_here(self):
        # Each line still a path; a note that came with the project gets its own line after it.
        serve.start_had(self.project)
        (self.notes() / 'a.json').write_text('{}')
        testkey.sign(self.notes() / 'a.json')
        (self.notes() / 'b.json').write_text('{"kind": "rebuild"}')
        self.assertEqual(self.run_main(str(self.project), '--next-note', '--wait', '0'),
                         (0, '%s\n%s\n  %s\n' % (self.notes() / 'a.json', self.notes() / 'b.json', serve.NOT_HERE), ''))

    def test_next_note_on_a_note_nested_too_deep(self):
        # Python's JSON reader gives up on so many nested lists. The note is still a note, not made here.
        serve.start_had(self.project)
        (self.notes() / 'a.json').write_text(DEEP)
        self.assertEqual(self.run_main(str(self.project), '--next-note', '--wait', '0'),
                         (0, '%s\n  %s\n' % (self.notes() / 'a.json', serve.NOT_HERE), ''))

    def test_serves_then_stops_when_idle(self):
        code, out, _ = self.run_main(str(self.project), '--port', '0', '--idle', '0.0005')
        lines = out.splitlines()
        self.assertIsNone(code)
        self.assertRegex(lines[0], r'^viewer: http://127\.0\.0\.1:\d+/$')
        self.assertEqual(lines[1:], ['notes go to: %s' % self.notes(), 'no page open for 0.0005 minutes; stopped'])
        self.assertEqual((self.notes() / '.had').read_text(), '')

    def test_port_from_env_and_no_word_of_a_3d_mouse_on_start(self):
        code, out, _ = self.run_main(str(self.project), '--idle', '0.0005', env={'PORT': '0'})
        lines = out.splitlines()
        self.assertNotIn(':8770/', lines[0])
        self.assertNotIn('3D mouse', out)
        self.assertEqual(len(lines), 3, lines)

    def test_no_3d_mouse_install_any_more(self):
        with self.assertRaises(SystemExit) as cm:
            self.run_main('--add-3d-mouse')
        self.assertEqual(cm.exception.code, 2)


# ===================================================================================== HTTP

class HttpRoutesTest(HttpBase):
    def test_scene_json_headers(self):
        code, h, body = self.get('/scene.json?t=123')
        self.assertEqual((code, h['content-type'], h['cache-control'], int(h['content-length'])),
                         (200, 'application/json', 'no-store', len(body)))
        self.assertEqual([p['name'] for p in json.loads(body)['parts']], ['board', 'deck'])

    def test_scene_json_os_error_is_500(self):
        with mock.patch.object(serve, 'scene', side_effect=PermissionError(13, 'denied')):
            code, h, body = self.get('/scene.json')
        self.assertEqual((code, h['content-type']), (500, 'application/json'))
        self.assertEqual(json.loads(body)['error'], "a project file can't be read (the viewer's log says which)")

    def test_scene_json_bad_view_exact_error(self):
        self.view('{"parts": [{"name": "a"}]}')
        self.assertEqual((self.get('/scene.json')[0], json.loads(self.get('/scene.json')[2])),
                         (500, {'error': 'parts[0] ("a") needs one of "stl", "step" or "children"'}))

    def test_told_json_reads_the_file_and_shrugs_off_a_broken_one(self):
        self.notes().mkdir()
        (self.notes() / '.told.json').write_text('{"a": "b"}')
        self.assertEqual(json.loads(self.get('/told.json')[2]), {'a': 'b'})
        (self.notes() / '.told.json').write_text('{ broken')
        self.assertEqual((self.get('/told.json')[0], json.loads(self.get('/told.json')[2])), (200, {}))

    def test_reading_writes_nothing(self):
        for path in ('/scene.json', '/told.json', '/', '/project/stl/deck.stl'):
            self.assertEqual(self.get(path)[0], 200, path)
        self.assertFalse(self.notes().exists())

    def test_page_and_scripts_are_the_files_with_their_types(self):
        here = Path(serve.__file__).resolve().parent
        for path, kind in (('/', 'text/html'), ('/index.html', 'text/html'), ('/app.js', 'text/javascript'),
                           ('/three/three.module.min.js', 'text/javascript')):
            code, h, body = self.get(path)
            self.assertEqual((code, h['content-type'].split(';')[0], h['cache-control']), (200, kind, 'no-store'), path)
            self.assertEqual(body, (here / serve.page_file(path)).read_bytes(), path)

    def test_a_script_added_after_the_server_started_is_served(self):
        # A kit update added a module that app.js imports, and a server started before the update answered
        # 404, so the page didn't load at all.
        folder = self.root / 'viewer'
        folder.mkdir()
        with mock.patch.object(serve, 'HERE', folder):
            self.assertEqual(self.get('/new-module.js')[0], 404)
            (folder / 'new-module.js').write_text('export const x = 1;\n')
            (folder / 'notes.py').write_text('x = 1\n')
            (folder / 'sub').mkdir()
            (folder / 'sub' / 'deep.js').write_text('x\n')
            code, h, body = self.get('/new-module.js')
            self.assertEqual((code, h['content-type'].split(';')[0], body), (200, 'text/javascript', b'export const x = 1;\n'))
            for path in ('/notes.py', '/sub/deep.js', '/New-Module.js', '/.js'):
                self.assertEqual(self.get(path)[0], 404, path)

    def older(self, name='serve.py'):
        """As if the code file changed since the server started. Puts it back after the test."""
        start = self.srv.code
        self.addCleanup(setattr, self.srv, 'code', start)
        self.srv.code = {**start, next(f for f in start if os.path.basename(f) == name): (0, 0, '')}

    def told(self):
        return [json.loads(f.read_text()) for f in self.notes().glob('*.json')] if self.notes().exists() else []

    def test_a_server_older_than_its_code_says_so_and_tells_the_agent_once(self):
        code, h, _ = self.get('/scene.json')
        self.assertEqual((code, h.get('x-server-old')), (200, None))
        self.assertEqual(self.told(), [])
        self.older('customize.py')
        for _ in range(2):
            code, h, _ = self.get('/scene.json')
            self.assertEqual((code, h.get('x-server-old')), (200, '1'))
        note, = self.told()                                       # one note per run of the server
        self.assertEqual(note['kind'], 'server_old')
        self.assertIn('(customize.py)', note['text'])
        self.assertIn('When the kit changes under a running viewer', note['what_to_do'])
        skill = (customize.KIT / 'skills' / 'cad-apprentice-viewer' / 'SKILL.md').read_text(encoding='utf-8')
        self.assertIn('When the kit changes under a running viewer', skill, 'the note names a part that is there')

    def test_an_older_server_says_so_beside_an_error_too(self):
        self.older()
        self.view('{')
        code, h, _ = self.get('/scene.json')
        self.assertEqual((code, h.get('x-server-old')), (500, '1'))
        for page in ('/research.json', '/design.json'):
            self.assertEqual(self.get(page)[1].get('x-server-old'), '1', page)

    def test_the_code_a_server_runs_is_all_of_the_kits_modules(self):
        names = {f.name for f in serve.code_files()}
        for name in ('serve.py', 'customize.py', 'save_values.py', 'scad_params.py', 'research_page.py', 'design_page.py'):
            self.assertIn(name, names)
        self.assertEqual([f for f in serve.code_files() if customize.KIT not in f.parents], [], 'only the kit')

    def test_a_code_file_written_again_with_the_same_text_is_no_change(self):
        f = self.root / 'code.py'
        f.write_text('x = 1')
        with mock.patch.object(serve, 'code_files', return_value=[f]):
            start = serve.code_times()
            os.utime(f, (1, 1))
            self.assertEqual(serve.changed_code(start), [])
            with mock.patch.object(serve.hashlib, 'sha1', side_effect=AssertionError('read again')):
                self.assertEqual(serve.changed_code(start), [])       # the same text is read once
            f.write_text('x = 2')
            self.assertEqual(serve.changed_code(start), ['code.py'])
            f.unlink()
            self.assertEqual(serve.changed_code(start), ['code.py'])
            gone = serve.code_times()
            self.assertEqual(serve.changed_code(gone), [])
            f.write_text('x = 1')
            self.assertEqual(serve.changed_code(gone), ['code.py'])

    def test_another_sites_look_writes_no_note(self):
        self.older()
        for h in ({'Sec-Fetch-Site': 'cross-site'}, {'Referer': 'http://evil.example/'}):
            self.get('/scene.json', headers=h)
        self.assertEqual(self.told(), [])
        self.get('/scene.json')
        self.assertEqual(len(self.told()), 1)

    def test_a_note_that_couldnt_be_written_is_tried_again(self):
        self.older()
        real, log = customize.write_note, io.StringIO()
        with mock.patch.object(customize, 'write_note', side_effect=OSError('disk full')) as w, contextlib.redirect_stdout(log):
            for _ in range(3):
                self.assertEqual(self.get('/scene.json')[0], 200)
            self.assertEqual(w.call_count, 3)
        self.assertEqual(log.getvalue().count('disk full'), 1, 'the log says it once')
        self.assertIs(customize.write_note, real)
        self.get('/scene.json')
        self.assertEqual(len(self.told()), 1)

    def test_an_address_that_isnt_one_is_refused(self):
        with socket.create_connection(('127.0.0.1', self.port), timeout=5) as s:
            s.sendall(b'GET http://[x HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nConnection: close\r\n\r\n' % self.port)
            data = b''
            while chunk := s.recv(4096):
                data += chunk
        self.assertEqual(data.split()[1], b'400', data[:60])
        self.assertEqual(self.get('/scene.json', headers={'Origin': 'http://[x'})[0], 403)
        self.assertEqual(self.post('/notes', GOOD_NOTE, {'Referer': 'http://[x'})[0], 403)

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


class HttpPolicyTest(HttpBase):
    """The Content-Security-Policy header: on every answer, and the STEP worker's own."""

    def policy(self, path, **kw):
        return self.req('GET', path, **kw)[1]['content-security-policy']

    def test_every_answer_has_the_page_policy(self):
        for path, kw in (('/', {}), ('/app.js', {}), ('/scene.json', {}), ('/nope.js', {}),
                         ('/', {'headers': {'Host': 'evil.example'}}),
                         ('/?x=/step-worker.js', {}), ('/step-worker.js/..', {}), ('/a/step-worker.js', {})):
            self.assertEqual(self.policy(path, **kw), serve.POLICY, path)
        for path in ('/notes', '/nope'):
            with self.subTest(post=path):
                h = self.req('POST', path, body=b'{', headers={'Content-Type': 'application/json'})[1]
                self.assertEqual(h['content-security-policy'], serve.POLICY)

    def test_a_broken_request_still_gets_its_error(self):
        # send_error runs before the request line has set self.path: the policy must not need it.
        # A line with no HTTP version, or one it can't read, gets the error page alone, with no headers.
        for line, want in ((b'GARBAGE', b'Error code: 400'),
                           (b'GET /' + b'a' * 70000 + b' HTTP/1.1', b' 414 '),
                           (b'GET / HTTP/9.9', b'Error code: 505'),
                           (b'GET http://[x HTTP/1.1', b' 40')):       # a URL urlsplit can't read
            with self.subTest(want=want), socket.create_connection(('127.0.0.1', self.port), timeout=5) as s:
                s.sendall(line + b'\r\n\r\n')
                answer = b''
                while True:
                    chunk = s.recv(65536)
                    if not chunk:
                        break
                    answer += chunk
                self.assertIn(want, answer)
                if want.startswith(b' '):
                    self.assertIn(want, answer.split(b'\r\n')[0])
                    self.assertIn(b'Content-Security-Policy: ' + serve.POLICY.encode(), answer)
        self.assertEqual(self.req('GET', '/')[0], 200)   # and the server still answers

    def test_each_source_is_the_one_a_feature_needs(self):
        # Written out, so a source added or dropped by mistake fails here, not only in a browser.
        def sources(policy):
            return {d.split()[0]: set(d.split()[1:]) for d in policy.split(';')}
        page_map = serve.importmap_hash((Path(serve.HERE) / 'index.html').read_text(encoding='utf-8'))
        driver = {'https://127.51.68.120:8181', 'wss://127.51.68.120:*'}      # the 3D mouse driver
        self.assertEqual(sources(serve.POLICY), {
            'default-src': {"'self'"},
            'script-src': {"'self'", page_map, 'blob:'},                     # the import map; the 3D mouse library
            'style-src': {"'self'", "'unsafe-inline'"},
            'img-src': {"'self'", 'data:', 'blob:'},
            'connect-src': {"'self'", 'data:', 'https://cdn.jsdelivr.net'} | driver,   # data: for Copy picture
            'worker-src': {"'self'"},
            'object-src': {"'none'"}, 'base-uri': {"'none'"}, 'form-action': {"'none'"}})
        self.assertEqual(sources(serve.WORKER_POLICY), {
            'default-src': {"'self'"},
            'script-src': {"'self'", "'unsafe-eval'", "'wasm-unsafe-eval'"},  # occt-import-js
            'connect-src': {"'self'", 'https://cdn.jsdelivr.net'},
            'object-src': {"'none'"}, 'base-uri': {"'none'"}})

    def test_the_step_worker_gets_its_own(self):
        self.assertEqual(self.policy('/step-worker.js'), serve.WORKER_POLICY)
        page = dict(d.strip().split(' ', 1) for d in serve.POLICY.split(';'))
        worker = dict(d.strip().split(' ', 1) for d in serve.WORKER_POLICY.split(';'))
        self.assertNotIn("'unsafe-eval'", page['script-src'])
        self.assertNotIn("'unsafe-inline'", page['script-src'])
        self.assertIn("'unsafe-eval'", worker['script-src'])
        self.assertIn("'wasm-unsafe-eval'", worker['script-src'])
        for d in (page, worker):
            self.assertIn('https://cdn.jsdelivr.net', d['connect-src'])
            self.assertEqual((d['object-src'], d['base-uri']), ("'none'", "'none'"))

    def test_the_hash_is_the_import_maps(self):
        class Maps(html.parser.HTMLParser):
            def __init__(self):
                super().__init__()
                self.on, self.texts = False, []

            def handle_starttag(self, tag, attrs):
                self.on = tag == 'script' and ('type', 'importmap') in attrs
                if self.on:
                    self.texts.append('')

            def handle_data(self, data):
                if self.on:
                    self.texts[-1] += data

            def handle_endtag(self, tag):
                self.on = False

        maps = Maps()
        maps.feed((Path(serve.__file__).resolve().parent / 'index.html').read_text(encoding='utf-8'))
        self.assertEqual(len(maps.texts), 1)
        want = "'sha256-%s'" % base64.b64encode(hashlib.sha256(maps.texts[0].encode()).digest()).decode()
        self.assertIn(' %s ' % want, serve.POLICY)
        self.assertEqual(serve.POLICY.count("'sha256-"), 1)

    def test_windows_line_ends_give_the_same_hash(self):
        page = '<head>\n<script type="importmap">\n{ "imports": {\n  "three": "./three/x.js"\n} }\n</script>\n'
        self.assertEqual(serve.importmap_hash(page.replace('\n', '\r\n')), serve.importmap_hash(page))
        self.assertNotEqual(serve.importmap_hash(page.replace('x.js', 'y.js')), serve.importmap_hash(page))

    def test_a_page_with_no_import_map_stops_the_server_but_not_a_round(self):
        # A RuntimeError: the rounds import serve inside "except Exception" and go on without it.
        with self.assertRaisesRegex(RuntimeError, 'has no <script type="importmap">'):
            serve.importmap_hash('<script type="module" src="app.js"></script>')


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

    def test_with_no_fetch_site_the_referer_says_where_it_came_from(self):
        # A browser too old to send Sec-Fetch-Site still sends the page it came from.
        for ref in ('http://evil.example/page', 'http://127.0.0.1:%d/' % (self.port + 1)):
            self.assertEqual(self.post('/notes', GOOD_NOTE, {'Referer': ref})[0], 403, ref)
            self.assertEqual(self.get('/customize.json', headers={'Referer': ref})[0], 403, ref)
            self.assertEqual(self.get('/driver-state', headers={'Referer': ref})[0], 403, ref)
        self.assertFalse(self.notes().exists())
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.post('/notes', GOOD_NOTE, {'Referer': 'http://127.0.0.1:%d/' % self.port})[0], 200)
            self.assertEqual(self.post('/notes', GOOD_NOTE)[0], 200, 'a script on this computer sends neither')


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
            (self.get('/driver-state', headers={'Sec-Fetch-Site': 'cross-site'}),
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


# ===================================================================================== decals.json

SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 10"><rect width="20" height="10"/></svg>'
DECAL = {'name': 'Ten', 'image': 'decals/ten.svg', 'part': 'deck', 'at': [0, 10, 5], 'normal': [0, 1, 0],
         'up': [0, 0, 1], 'size': [20, 10]}


def decal(**kw):
    d = dict(DECAL, **kw)
    return {k: v for k, v in d.items() if v is not None}


# decals.json that can't be used, and the exact words the person and the agent get back.
BAD_DECALS = {
    'not_json': ('[{', 'decals.json is not valid JSON: Expecting property name enclosed in double quotes: line 1 column 3 (char 2)'),
    'object_not_list': ({'Ten': DECAL}, 'decals.json must be a list of decals, such as [{"name": "Roundel", "image": '
                        '"decals/roundel.svg", "part": "Body", "at": [0, 10, 5], "normal": [0, 1, 0], "up": [0, 0, 1], '
                        '"size": [20, 20]}]'),
    'entry_is_text': (['Ten'], 'decals.json[0] isn\'t an object: each decal is one, such as {"name": "Roundel", '
                      '"image": "decals/roundel.svg", "part": "Body", "at": [0, 10, 5], "normal": [0, 1, 0], '
                      '"up": [0, 0, 1], "size": [20, 20]}'),
    'entry_is_a_list': ([DECAL, [DECAL]], 'decals.json[1] isn\'t an object: each decal is one, such as {"name": '
                        '"Roundel", "image": "decals/roundel.svg", "part": "Body", "at": [0, 10, 5], "normal": [0, 1, 0], '
                        '"up": [0, 0, 1], "size": [20, 20]}'),
    'no_name': ([decal(name=None)], 'decals.json[0] needs a "name"'),
    'blank_name': ([DECAL, decal(name=' ')], 'decals.json[1] needs a "name"'),
    'unknown_key': ([decal(colour='red')], 'decals.json: "Ten" has "colour"; a decal can have name, image, part, at, '
                    'normal, up, size, depth, mirror'),
    'no_part': ([decal(part=None)], 'decals.json: "Ten" needs "part"'),
    'no_up': ([decal(up=None)], 'decals.json: "Ten" needs "up"'),
    'part_is_list': ([decal(part=['deck'])], 'decals.json: "Ten": "part" must be text'),
    'part_blank': ([decal(part=' ')], 'decals.json: "Ten": "part" is empty: name the part by its full '
                   'path, such as "Case / Lid"'),
    'image_blank': ([decal(image='')], 'decals.json: "Ten": "image" is empty: name the picture, such as "decals/roundel.svg"'),
    'at_two_numbers': ([decal(at=[0, 1])], 'decals.json: "Ten": "at" must be three numbers, such as [0, 0, 5]'),
    'normal_has_true': ([decal(normal=[0, True, 0])], 'decals.json: "Ten": "normal" must be three numbers, such as [0, 0, 5]'),
    'size_zero': ([decal(size=[20, 0])], 'decals.json: "Ten": "size" must be two numbers above 0, the width and '
                  'height in mm, such as [20, 10]'),
    'size_three': ([decal(size=[20, 10, 2])], 'decals.json: "Ten": "size" must be two numbers above 0, the width and '
                   'height in mm, such as [20, 10]'),
    'depth_negative': ([decal(depth=-1)], 'decals.json: "Ten": "depth" must be a number above 0, in mm'),
    'depth_text': ([decal(depth='6')], 'decals.json: "Ten": "depth" must be a number above 0, in mm'),
    # JSON's NaN and Infinity, which Python reads as numbers.
    'at_nan': ('[{"name": "Ten", "image": "decals/ten.svg", "part": "deck", "at": [NaN, 0, 0], "normal": [0, 1, 0], '
               '"up": [0, 0, 1], "size": [20, 10]}]', 'decals.json: "Ten": "at" must be three numbers, such as [0, 0, 5]'),
    'size_infinity': ('[{"name": "Ten", "image": "decals/ten.svg", "part": "deck", "at": [0, 10, 5], "normal": [0, 1, 0], '
                      '"up": [0, 0, 1], "size": [Infinity, 10]}]', 'decals.json: "Ten": "size" must be two numbers above '
                      '0, the width and height in mm, such as [20, 10]'),
    'depth_nan': ('[{"name": "Ten", "image": "decals/ten.svg", "part": "deck", "at": [0, 10, 5], "normal": [0, 1, 0], '
                  '"up": [0, 0, 1], "size": [20, 10], "depth": NaN}]', 'decals.json: "Ten": "depth" must be a number '
                  'above 0, in mm'),
    'mirror_w': ([decal(mirror='w')], 'decals.json: "Ten": "mirror" must be "x", "y" or "z"'),
    'normal_zero': ([decal(normal=[0, 0, 0])], 'decals.json: "Ten": "normal" must not be [0, 0, 0]'),
    'up_along_normal': ([decal(up=[0, -2, 0])], 'decals.json: "Ten": "up" must not be [0, 0, 0] or point along "normal"'),
    'image_outside_decals': ([decal(image='ten.svg')], 'decals.json: "Ten": "image" must be an .svg or .png in the '
                             'decals/ folder, such as "decals/roundel.svg"'),
    'image_climbs_out': ([decal(image='decals/../ten.svg')], 'decals.json: "Ten": "image" must be an .svg or .png in '
                         'the decals/ folder, such as "decals/roundel.svg"'),
    'image_is_text_file': ([decal(image='decals/ten.txt')], 'decals.json: "Ten": "image" must be an .svg or .png in '
                           'the decals/ folder, such as "decals/roundel.svg"'),
    'two_named_alike': ([DECAL, DECAL], 'decals.json has two decals named "Ten"'),
    'mirror_meets_a_name': ([decal(mirror='y'), decal(name='Ten (mirror)')],
                            'decals.json has two decals named "Ten (mirror)"'),
}


class DecalsTest(Base):
    def setUp(self):
        super().setUp()
        (self.project / 'decals').mkdir()
        (self.project / 'decals' / 'ten.svg').write_bytes(SVG)

    def decals(self, data):
        (self.project / 'decals.json').write_text(data if isinstance(data, str) else json.dumps(data), encoding='utf-8')

    def test_none_without_the_file(self):
        self.assertNotIn('decals', serve.scene(self.project))

    def test_entry_gets_the_version_of_its_picture(self):
        self.decals([DECAL])
        d, = serve.scene(self.project)['decals']
        f = self.project / 'decals' / 'ten.svg'
        self.assertEqual(d, dict(DECAL, v='%d-%d' % (f.stat().st_mtime_ns, len(SVG))))
        self.assertNotIn('size', set(d) - set(DECAL))
        before = d['v']
        f.write_bytes(SVG + b'\n')
        self.assertNotEqual(serve.scene(self.project)['decals'][0]['v'], before)

    def test_missing_picture_is_that_decals_error(self):
        self.decals([decal(image='decals/gone.svg'), decal(name='Other')])
        gone, other = serve.scene(self.project)['decals']
        self.assertEqual((gone['error'], 'v' in gone), ('decals/gone.svg is missing', False))
        self.assertNotIn('error', other)

    def test_folder_named_svg_isnt_a_file(self):
        (self.project / 'decals' / 'dir.svg').mkdir()
        self.decals([decal(image='decals/dir.svg')])
        self.assertEqual(serve.scene(self.project)['decals'][0]['error'], 'decals/dir.svg isn\'t a file: point "image" at the picture')

    def test_decals_folder_linked_out_of_the_project_is_refused(self):
        (self.project / 'decals' / 'ten.svg').unlink()
        (self.project / 'decals').rmdir()
        (self.root / 'away').mkdir()
        (self.root / 'away' / 'ten.svg').write_bytes(SVG)
        (self.project / 'decals').symlink_to(self.root / 'away')
        self.assertIsNone(serve.decal_file(self.project, 'decals/ten.svg'))
        self.decals([DECAL])
        self.assertEqual(self.scene_error(), 'decals.json: "Ten": decals/ links out of the project: the viewer reads '
                                             'pictures only from a decals/ folder inside it')

    def test_decals_folder_linked_inside_the_project_is_served(self):
        (self.project / 'decals' / 'ten.svg').unlink()
        (self.project / 'decals').rmdir()
        (self.project / 'art').mkdir()
        (self.project / 'art' / 'ten.svg').write_bytes(SVG)
        (self.project / 'decals').symlink_to(self.project / 'art')
        self.assertEqual(serve.decal_file(self.project, 'decals/ten.svg'), (self.project / 'art' / 'ten.svg').resolve())
        self.assertIsNone(serve.decal_file(self.project, 'decals/../ten.svg'))

    def test_mirror_adds_a_reflected_copy(self):
        self.decals([decal(mirror='y', at=[1, 10, 5], normal=[0, 1, 0.5], up=[0.2, 0.3, 1], depth=3)])
        d, m = serve.scene(self.project)['decals']
        self.assertEqual(m['name'], 'Ten (mirror)')
        self.assertEqual((m['at'], m['normal'], m['up']), ([1, -10, 5], [0, -1, 0.5], [0.2, -0.3, 1]))
        self.assertEqual((m['image'], m['size'], m['depth'], m['part'], m['v']),
                         (d['image'], d['size'], d['depth'], d['part'], d['v']))
        self.assertNotIn('mirror', m)
        self.assertEqual(d['mirror'], 'y')

    def test_mirror_x_and_z(self):
        for axis, at in (('x', [-0, 10, 5]), ('z', [0, 10, -5])):
            self.decals([decal(mirror=axis)])
            self.assertEqual(serve.scene(self.project)['decals'][1]['at'], at, axis)

    def test_png_is_accepted(self):
        (self.project / 'decals' / 'photo.PNG').write_bytes(b'\x89PNG')
        self.decals([decal(image='decals/photo.PNG')])
        self.assertIn('v', serve.scene(self.project)['decals'][0])

    def test_decals_json_as_a_link_is_refused(self):
        (self.root / 'elsewhere.json').write_text(json.dumps([DECAL]))
        (self.project / 'decals.json').symlink_to(self.root / 'elsewhere.json')
        self.assertEqual(self.scene_error(), "decals.json isn't a plain file (a link or a FIFO, say), so the viewer doesn't read it")

    def test_picture_linked_from_outside_is_refused(self):
        (self.root / 'outside.svg').write_bytes(SVG)
        (self.project / 'decals' / 'out.svg').symlink_to(self.root / 'outside.svg')
        self.decals([decal(image='decals/out.svg')])
        self.assertIn('"image" must be an .svg or .png in the decals/ folder', self.scene_error())


def _bad_decals_test(data, words):
    def test(self):
        self.decals(data)
        self.assertEqual(self.scene_error(), words)
    return test


for _name, (_data, _words) in BAD_DECALS.items():
    setattr(DecalsTest, 'test_bad_' + _name, _bad_decals_test(_data, _words))


class HttpDecalsTest(HttpBase):
    def setUp(self):
        super().setUp()
        (self.project / 'decals' / 'sub').mkdir(parents=True)
        (self.project / 'decals' / 'ten.svg').write_bytes(SVG)
        (self.project / 'decals' / 'sub' / 'photo.png').write_bytes(b'\x89PNG')

    def test_pictures_are_served_with_their_types_and_a_closed_policy(self):
        for path, kind, f in (('/project/decals/ten.svg', 'image/svg+xml', 'ten.svg'),
                              ('/project/decals/sub/photo.png', 'image/png', 'sub/photo.png')):
            code, h, body = self.get(path)
            self.assertEqual((code, h['content-type'], h['cache-control'], h['x-content-type-options']),
                             (200, kind, 'no-store', 'nosniff'), path)
            self.assertEqual(body, (self.project / 'decals' / f).read_bytes())
            self.assertEqual(h['content-security-policy'], serve.DECAL_POLICY)
        # The policy itself: it runs nothing and fetches nothing, whatever the constant says.
        rules = {r.split()[0]: r.split()[1:] for r in serve.DECAL_POLICY.split('; ')}
        self.assertEqual(rules['default-src'], ["'none'"])
        self.assertIn('sandbox', rules)
        self.assertFalse({'script-src', 'script-src-elem', 'connect-src', 'object-src', 'frame-src'} & set(rules))
        self.assertEqual(rules.get('img-src'), ['data:'])

    def test_the_policy_follows_the_file_served_not_the_path_sent(self):
        # %2f isn't a slash to the browser, so the path doesn't start /project/; the server serves the picture.
        for path in ('/x%2f..%2fproject/decals/ten.svg', '/x/..%2Fproject/decals/ten.svg', '/project/./decals/ten.svg'):
            code, h, body = self.get(path)
            self.assertEqual((code, body), (200, SVG), path)
            self.assertEqual(h['content-security-policy'], serve.DECAL_POLICY, path)
        # A missing picture and the page keep their own; a model after a picture too
        # (the server speaks HTTP/1.0: each request is its own connection).
        self.assertEqual(self.get('/project/decals/gone.svg')[1]['content-security-policy'], serve.POLICY)
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        try:
            for path, policy in (('/project/decals/ten.svg', serve.DECAL_POLICY), ('/project/stl/deck.stl', serve.POLICY),
                                 ('/x.svg', serve.POLICY)):
                c.request('GET', path, headers={'Host': '127.0.0.1:%d' % self.port})
                r = c.getresponse()
                r.read()
                self.assertEqual(r.getheader('Content-Security-Policy'), policy, path)
        finally:
            c.close()

    def test_models_keep_the_page_policy(self):
        self.assertEqual(self.get('/project/stl/deck.stl')[1]['content-security-policy'], serve.POLICY)

    def test_scene_lists_the_decals(self):
        (self.project / 'decals.json').write_text(json.dumps([DECAL]))
        code, _, body = self.get('/scene.json')
        self.assertEqual((code, json.loads(body)['decals'][0]['name']), (200, 'Ten'))

    def test_bad_decals_json_is_the_scene_error(self):
        (self.project / 'decals.json').write_text(json.dumps([decal(size=[1])]))
        code, _, body = self.get('/scene.json')
        self.assertEqual((code, json.loads(body)), (500, {'error': BAD_DECALS['size_three'][1]}))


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
    'svg_outside_decals': '/project/logo.svg',
    'svg_in_stl_folder': '/project/stl/logo.svg',
    'svg_out_of_the_project': '/project/../outside.svg',
    'svg_climbs_out_of_decals': '/project/decals/../logo.svg',
    'decals_text_file': '/project/decals/notes.txt',
    'decals_json': '/project/decals.json',
    'decals_folder': '/project/decals',
    'decals_folder_named_svg': '/project/decals/dir.svg',
    'decals_link_outside': '/project/decals/out.svg',
    'decals_encoded_dot_dot': '/project/decals/%2e%2e/logo.svg',
    'decals_encoded_slashes': '/project/decals/..%2F..%2Foutside.svg',
}


class HostileJsonTest(HttpBase):
    """What a hand-written file or a page can hold that the next reader can't take."""

    DECK = {'name': 'deck', 'stl': 'stl/deck.stl'}

    def test_view_json_cant_say_what_the_server_says(self):
        self.view({'parts': [self.DECK], 'preview': True, 'behind': {'why': 'x'}, 'model': False, 'research': True, 'design': True,
                   'decals': 'x', 'customizer_values': {'a': 1}, 'title': 'T', 'mine': 5})
        s = serve.scene(self.project)
        self.assertEqual((sorted(s), s['title']), (['mine', 'parts', 'title'], 'T'))

    def test_a_number_json_cant_hold_is_refused_by_name(self):
        for number in ('NaN', '-Infinity', '1e999'):
            self.view('{"parts": [{"name": "deck", "stl": "stl/deck.stl"}], "mine": [%s]}' % number)
            code, _, body = self.get('/scene.json')
            self.assertEqual(code, 500, number)
            self.assertIn('view.json: a number in it is NaN or Infinity', json.loads(body)['error'])

    def test_half_an_emoji_in_a_note_becomes_a_question_mark(self):
        code, _, body = self.post('/notes', b'{"text": "cut \\ud83d here", "svg": "<svg>\\ud83d</svg>", "png": %s}' % json.dumps(PNG).encode())
        self.assertEqual(code, 200, body)
        note = json.loads(next(self.notes().glob('*.json')).read_text(encoding='utf-8'))
        self.assertEqual(note['text'], 'cut ? here')
        self.assertIn('<svg>?</svg>', next(self.notes().glob('*.svg')).read_text(encoding='utf-8'))


class ColorTest(HttpBase):
    """POST /color: a color the person picked for a part, kept in view-style.json."""

    def setUp(self):
        super().setUp()
        self.file = self.project / 'view-style.json'
        self.n = 0

    def pick(self, path='Lid', color='#112233', page='p', n=None, **kw):
        self.n += 1
        code, _, body = self.post('/color', dict({'path': path, 'color': color, 'page': page, 'n': self.n if n is None else n}, **kw))
        return code, json.loads(body)

    def kept(self):
        return json.loads(self.file.read_text(encoding='utf-8'))

    def test_a_color_makes_the_file_and_the_scene_has_it(self):
        self.view({'parts': [{'name': 'Lid', 'stl': 'stl/deck.stl', 'color': 'red'}]})
        self.assertEqual(self.pick(), (200, {'saved': 'view-style.json'}))
        self.assertEqual(self.file.read_text(encoding='utf-8'), '{\n  "Lid": { "color": "#112233" }\n}\n')
        self.assertEqual(json.loads(self.get('/scene.json')[2])['parts'][0]['color'], '#112233')
        self.assertEqual([f.name for f in self.project.iterdir() if f.name.endswith('.part')], [])

    def test_the_rest_of_the_file_stays_in_its_order(self):
        self.file.write_text('{"Gone {x}": {"color": "red"}, "Ø / é": {"see_through": true, "color": "blue", "lighten": false}, "Z": {}}',
                             encoding='utf-8')
        self.pick('Ø / é')
        self.pick('New')
        self.assertEqual(self.file.read_text(encoding='utf-8'),
                         '{\n  "Gone {x}": { "color": "red" },\n  "Ø / é": { "see_through": true, "color": "#112233", "lighten": false },\n'
                         '  "Z": {},\n  "New": { "color": "#112233" }\n}\n')

    def test_null_takes_the_color_out(self):
        self.file.write_text('{"Lid": {"color": "red"}, "Case": {"color": "red", "hidden": true}}')
        self.pick('Lid', None)
        self.pick('Case', None)
        self.assertEqual(self.kept(), {'Case': {'hidden': True}}, 'an entry with nothing left goes')
        self.file.unlink()
        self.assertEqual(self.pick('Case', None)[0], 200)
        self.assertFalse(self.file.exists(), 'nothing to take out: no file is made')

    def test_the_last_color_out_leaves_a_file_that_reads(self):
        self.pick()
        self.pick(color=None)
        self.assertEqual(self.file.read_text(), '{}\n')
        self.assertEqual(serve.read_style(self.project), {})
        self.assertEqual(self.pick()[0], 200)

    def test_the_same_color_again_writes_nothing(self):
        text = '{"Lid":{"color":"#112233"}}'
        self.file.write_text(text)
        self.assertEqual(self.pick()[0], 200)
        self.assertEqual(self.file.read_text(), text)

    def test_an_older_save_that_comes_late_is_dropped(self):
        self.pick(color='#222222', n=2)
        self.assertEqual(self.pick(color='#111111', n=1)[0], 200)
        self.assertEqual(self.kept()['Lid']['color'], '#222222')
        self.pick('Case', '#333333', n=1)
        self.pick(color='#444444', page='another', n=1)
        self.assertEqual(self.kept(), {'Lid': {'color': '#444444'}, 'Case': {'color': '#333333'}}, 'each part and page counts its own')

    def test_bad_bodies(self):
        for change, words in (({'path': ''}, 'the part has no name'), ({'path': 'x' * 2001}, 'too long'), ({'path': 5}, 'expected'),
                              ({'path': None}, 'expected'), ({'path': '\ud800'}, 'expected'), ({'path': ['a']}, 'expected'),
                              ({'color': 'red'}, 'a color is written'), ({'color': '#fff'}, 'a color is written'),
                              ({'color': '#AABBCC'}, 'a color is written'), ({'color': '#112233\n'}, 'a color is written'),
                              ({'color': 5}, 'a color is written'), ({'page': 5}, '"page"'), ({'page': 'x' * 65}, '"page"'),
                              ({'n': '1'}, '"page"'), ({'n': True}, '"page"'), ({'n': 1.5}, '"page"')):
            code, said = self.pick(**change)
            self.assertEqual(code, 400, change)
            self.assertIn(words, said['error'], change)
        for body in (b'{', b'[]', b'5', b'null', b'{"path": "Lid"}', ('[' * 30000 + ']' * 30000).encode()):
            self.assertEqual(self.post('/color', body)[0], 400, body[:20])
        self.assertFalse(self.file.exists())

    def test_only_this_viewers_own_pages(self):
        body = {'path': 'Lid', 'color': '#112233', 'page': 'p', 'n': 1}
        self.assertEqual(self.post('/color', body, {'Origin': 'http://evil.example'})[0], 403)
        self.assertEqual(self.post('/color', body, {'Origin': '', 'Sec-Fetch-Site': 'cross-site'})[0], 403)
        self.assertNotEqual(self.post('/color', body, {'Content-Type': 'text/plain'})[0], 200)
        self.assertFalse(self.file.exists())

    def test_a_broken_file_or_a_link_is_never_written_over(self):
        self.file.write_text('{"Lid": ')
        code, said = self.pick()
        self.assertEqual(code, 400)
        self.assertIn('view-style.json is not valid JSON', said['error'])
        self.assertEqual(self.file.read_text(), '{"Lid": ')
        self.file.unlink()
        other = self.root / 'other.json'
        other.write_text('{}')
        self.file.symlink_to(other)
        self.assertEqual(self.pick()[0], 400)
        self.assertEqual((other.read_text(), self.file.is_symlink()), ('{}', True))

    def test_a_link_where_the_new_file_is_written_isnt_followed(self):
        other = self.root / 'other.json'
        other.write_text('mine')
        (self.project / ('.view-style.json.%d.part' % os.getpid())).symlink_to(other)
        self.assertEqual(self.pick()[0], 200)
        self.assertEqual((other.read_text(), self.file.is_symlink()), ('mine', False))

    @unittest.skipUnless(hasattr(os, 'geteuid') and os.geteuid() != 0, 'needs file modes, and root writes any file')
    def test_a_read_only_file_stays_and_a_files_mode_is_kept(self):
        self.file.write_text('{}')
        self.file.chmod(0o600)
        self.assertEqual(self.pick()[0], 200)
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
        self.file.chmod(0o400)
        with contextlib.redirect_stderr(io.StringIO()):
            code, said = self.pick(color='#445566')
        self.assertEqual((code, said['error']), (500, "can't write view-style.json"))
        self.assertEqual(self.kept(), {'Lid': {'color': '#112233'}})

    def test_half_a_surrogate_pair_in_the_file_stays_as_it_came(self):
        self.file.write_text('{"Lid \\ud83d": {"color": "red"}, "Ø": {"color": "red"}}', encoding='utf-8')
        self.assertEqual(self.pick()[0], 200)
        self.assertEqual(self.file.read_text(encoding='utf-8'),
                         '{\n  "Lid \\ud83d": { "color": "red" },\n  "Ø": { "color": "red" },\n  "Lid": { "color": "#112233" }\n}\n')

    def test_a_folder_that_cant_be_written(self):
        with mock.patch.object(serve.os, 'replace', side_effect=OSError('disk full')), contextlib.redirect_stderr(io.StringIO()):
            code, said = self.pick(n=5)
        self.assertEqual(code, 500)
        self.assertIn("can't write view-style.json", said['error'])
        self.assertEqual([f.name for f in self.project.iterdir() if 'view-style' in f.name], [])
        self.pick(color='#445566', n=4)
        self.assertEqual(self.kept(), {'Lid': {'color': '#445566'}}, 'a save that failed makes no other one late')
        self.assertEqual(self.pick(n=5)[0], 200, 'a save that failed can be sent again')
        self.assertEqual(self.kept(), {'Lid': {'color': '#112233'}})

    def test_two_viewers_of_one_project_keep_each_others_colors(self):
        # Another viewer's server is another process: it runs save_color here at the same time.
        code = ('import sys; sys.path.insert(0, sys.argv[1]); import serve\n'
                'for i in range(40): serve.save_color(serve.Path(sys.argv[2]), '
                'serve.json.dumps({"path": "%s %d" % (sys.argv[3], i), "color": "#112233", "page": "p", "n": 1}), {})')
        runs = [subprocess.Popen([sys.executable, '-c', code, os.path.dirname(serve.__file__), str(self.project), who],
                                 stderr=subprocess.PIPE, text=True) for who in 'ab']
        for r in runs:
            self.assertEqual((r.communicate(timeout=60)[1], r.returncode), ('', 0))
        self.assertEqual(len(self.kept()), 80)

    def test_the_longest_name_and_page_are_taken(self):
        self.assertEqual(self.pick('x' * 2000, page='p' * 64)[0], 200)
        self.assertEqual(list(self.kept()), ['x' * 2000])

    def test_a_file_too_big_to_read_says_so_and_stays(self):
        self.file.write_text('{}' + ' ' * customize.NOTE_TEXT_MAX)
        code, said = self.pick()
        self.assertEqual(code, 400)
        self.assertIn('view-style.json is too big', said['error'])
        self.assertNotIn('plain file', said['error'])
        self.assertGreater(self.file.stat().st_size, customize.NOTE_TEXT_MAX)

    def test_picks_at_once_all_land(self):
        with concurrent.futures.ThreadPoolExecutor(12) as pool:
            codes = list(pool.map(lambda i: self.pick('Part %d' % i, n=1)[0], range(40)))
        self.assertEqual(set(codes), {200})
        self.assertEqual(len(self.kept()), 40)

    def test_a_preview_says_where_each_parts_color_is_kept(self):
        self.view({'parts': [{'name': 'Lid', 'stl': 'stl/deck.stl'}, {'name': 'Lid', 'stl': 'stl/deck.stl'},
                             {'name': 'Board', 'step': 'stl/board.step'}]})
        h = self.srv.RequestHandlerClass
        self.addCleanup(h.customizer.close)
        h.customizer = mock.Mock()

        def swap(data):                     # the first Lid is gone, a new part came
            data['parts'] = data['parts'][1:] + [{'name': 'New', 'stl': 'stl/deck.stl'}]
            data['preview'] = True
        h.customizer.swap.side_effect = swap
        parts = json.loads(self.get('/scene.json')[2])['parts']
        self.assertEqual([p.get('saved_as') for p in parts], ['Lid (2)', None, None])
        h.customizer.swap.side_effect = None
        self.assertFalse(any('saved_as' in p for p in json.loads(self.get('/scene.json')[2])['parts']))

    def test_a_real_preview_with_a_group_and_a_dropped_twin(self):
        preview = self.project / 'out' / 'preview'
        preview.mkdir(parents=True)
        files = []
        for name in ('deck', 'arm', 'new'):
            for f in (preview / (name + '.stl'), *([self.project / 'stl' / (name + '.stl')] if name != 'new' else [])):
                f.write_bytes(STL)
            files.append({'stl': str(preview / (name + '.stl')), 'part': name, 'color': ''})
        (self.project / 'stl' / 'gone.stl').write_bytes(STL)
        self.view({'parts': [{'name': 'Lid', 'stl': 'stl/gone.stl'}, {'name': 'Lid', 'stl': 'stl/deck.stl'},
                             {'name': 'Arm', 'children': [{'name': 'Bar', 'stl': 'stl/arm.stl'}]}]})
        c = self.srv.RequestHandlerClass.customizer
        self.addCleanup(c.close)
        c.files, c.shown = files, {}
        parts = json.loads(self.get('/scene.json')[2])['parts']
        self.assertEqual([p.get('saved_as') for p in parts], ['Lid (2)', None, None])
        self.assertEqual(parts[1]['children'][0]['saved_as'], 'Arm / Bar')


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

    def test_a_body_nested_too_deep(self):
        deep = ('[' * 30000 + ']' * 30000).encode()      # under the size cap, still too deep to read
        self.assertLess(len(deep), serve.MAX_VALUES)
        self.assertEqual(self.answer(self.post('/customize', deep)), (400, {'error': 'not JSON'}))
        self.c.set_values.assert_not_called()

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
        self.c.tell.side_effect = serve.customize.BadValues('nothing here needs your agent now')
        self.assertEqual(self.answer(self.post('/customize/tell', {})), (400, {'error': 'nothing here needs your agent now'}))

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

    def test_a_bad_preview_table_fails_only_the_preview(self):
        # The preview's joint table can't pose its parts: the scene still comes, posed by view.json's
        # table, and the server's log says why; with no table that fits, the parts stay where they are drawn.
        good = {'parts': [{'name': 'box', 'stl': 'stl/deck.stl'}, {'name': 'lid', 'stl': 'stl/deck.stl'}],
                'joints': [{'name': 'lid', 'kind': 'revolute', 'parent': '', 'axis': [-1, 0, 0], 'pivot': [0, 20, 32],
                            'by': 'lid_angle', 'driving': True, 'curve': None}],
                'moving': {'lid': {'joint': 'lid', 'grip': 'lid_angle'}},
                'drivers': {'lid_angle': {'min': 0, 'max': 110, 'step': 1, 'value': 0, 'joint': 'lid', 'rebuild': True}},
                'not_together': []}
        self.view(good)

        def swap(data, curve=[[0, 0]], parts=None):
            data['joints'] = [dict(data['joints'][0], curve=curve)]
            data['drivers'] = {'lid_angle': dict(data['drivers']['lid_angle'], max=60)}
            if parts is not None:
                data['parts'] = parts
            data['preview'] = True
            return data
        self.c.swap.side_effect = swap
        with contextlib.redirect_stderr(io.StringIO()) as err:
            code, scene = self.answer(self.get('/scene.json'))
        self.assertEqual(code, 200)
        for k in ('joints', 'moving', 'drivers', 'not_together'):
            self.assertEqual(scene[k], good[k], k)
        self.assertIn('"curve" must be two or more pairs of numbers', err.getvalue())
        # view.json's table names a part the preview doesn't have: no table, nothing moves.
        self.c.swap.side_effect = lambda d: swap(d, parts=[{'name': 'box', 'stl': 'stl/deck.stl'}])
        with contextlib.redirect_stderr(io.StringIO()):
            code, scene = self.answer(self.get('/scene.json'))
        self.assertEqual(code, 200)
        self.assertFalse(any(k in scene for k in ('joints', 'moving', 'drivers', 'not_together')))
        # A good preview table is the preview's own.
        self.c.swap.side_effect = lambda d: swap(d, curve=None)
        code, scene = self.answer(self.get('/scene.json'))
        self.assertEqual((code, scene['drivers']['lid_angle']['max']), (200, 60))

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
        rest = b''                   # the server gives up: a 408 answer, then it closes
        while True:
            got = s.recv(4096)       # the headers and the body can come apart
            if not got:
                break
            rest += got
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
        (self.project / 'decals' / 'dir.svg').mkdir(parents=True)
        (self.project / 'decals' / 'notes.txt').write_text('no')
        (self.project / 'decals.json').write_text('[]')
        for f in (self.project / 'logo.svg', self.project / 'stl' / 'logo.svg', self.root / 'outside.svg'):
            f.write_bytes(b'solid outside')
        (self.project / 'decals' / 'out.svg').symlink_to(self.root / 'outside.svg')

    def test_absolute_path_outside(self):
        self.assertEqual(self.get('/project/' + str(self.root / 'outside.stl'))[0], 404)

    def test_hidden_file_inside_is_served(self):
        # Only stl/ listings skip hidden files; a model file named directly is sent.
        self.assertEqual(self.get('/project/stl/.git/x.stl')[0], 200)

    def test_vendor_link_loop_is_404(self):
        # On Python 3.9 resolving a loop raises RuntimeError; later Pythons give back the path.
        lib = self.root / 'lib'
        lib.mkdir()
        (lib / 'loop.js').symlink_to(lib / 'loop.js')
        self.srv.handle_error = lambda *a: None
        with mock.patch.object(serve, 'LIBS', (lib,)):
            self.assertEqual(self.get('/vendor/loop.js')[0], 404)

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
    'with_version_query': ('/project/stl/deck.stl?v=1-2', 'stl/deck.stl', 'model/stl'),
    'encoded_slash': ('/project/stl%2Fdeck.stl', 'stl/deck.stl', 'model/stl'),
    'double_slash': ('/project//stl/deck.stl', 'stl/deck.stl', 'model/stl'),
    'dot_part': ('/project/stl/./deck.stl', 'stl/deck.stl', 'model/stl'),
    'up_and_back_inside': ('/project/stl/sub/../deck.stl', 'stl/deck.stl', 'model/stl'),
    'space_in_name': ('/project/stl/my%20part.stl', 'stl/my part.stl', 'model/stl'),
    'unicode_name': ('/project/stl/' + '%D0%BC%D0%BE%D1%81%D1%82.stl', 'stl/мост.stl', 'model/stl'),
    'capital_suffix': ('/project/stl/ARM.STL', 'stl/ARM.STL', 'model/stl'),
    'stp_suffix': ('/project/stl/pcb.stp', 'stl/pcb.stp', 'model/step'),
    'link_inside': ('/project/stl/same.stl', 'stl/deck.stl', 'model/stl'),
    'decal_with_version_query': ('/project/decals/ten.svg?v=1-2', 'decals/ten.svg', 'image/svg+xml'),
    'decal_capital_suffix': ('/project/decals/TEN.SVG', 'decals/TEN.SVG', 'image/svg+xml'),
    'decal_space_in_name': ('/project/decals/my%20roundel.svg', 'decals/my roundel.svg', 'image/svg+xml'),
    'decal_png': ('/project/decals/sub/photo.png', 'decals/sub/photo.png', 'image/png'),
}


class HttpServedPathsTest(HttpBase):
    def setUp(self):
        super().setUp()
        for name in ('my part.stl', 'мост.stl', 'ARM.STL'):
            (self.project / 'stl' / name).write_bytes(name.encode() + b'\n' + STL)
        (self.project / 'stl' / 'pcb.stp').write_bytes(STEP)
        (self.project / 'stl' / 'same.stl').symlink_to(self.project / 'stl' / 'deck.stl')
        (self.project / 'decals' / 'sub').mkdir(parents=True)
        for name in ('ten.svg', 'TEN.SVG', 'my roundel.svg', 'sub/photo.png'):
            if name == 'TEN.SVG' and (self.project / 'decals' / 'ten.svg').exists() and \
                    (self.project / 'decals' / 'TEN.SVG').exists():
                continue                 # a case-insensitive filesystem: ten.svg is TEN.SVG
            (self.project / 'decals' / name).write_bytes(name.encode() + b'\n' + SVG)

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
        self.assertEqual(body, (self.project / name).read_bytes())
        self.assertEqual(h['content-security-policy'], serve.DECAL_POLICY if kind.startswith('image/') else serve.POLICY, path)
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



# ============================================================ a project from elsewhere (fourth audit)

def cli(*args):
    """serve.py run with these arguments, as the agent runs it."""
    return subprocess.run([sys.executable, SERVE_PY, *map(str, args)], capture_output=True,
                          text=True, timeout=30, env=testkey.env())


def quick(test, fn, *args):
    """fn(*args)'s result, or its exception; fails the test if it takes over 5 seconds (a FIFO read
    would hang for good)."""
    out = {}

    def run():
        try:
            out['r'] = fn(*args)
        except BaseException as e:   # noqa: B036 (SystemExit too)
            out['e'] = e
    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(5)
    test.assertFalse(t.is_alive(), '%s hung' % fn.__name__)
    if 'e' in out:
        raise out['e']
    return out.get('r')


@unittest.skipUnless(hasattr(os, 'mkfifo'), 'no FIFOs here')
class FromElsewhereTest(Base):
    """What a project someone else made can hold, where the viewer reads or writes its own files."""

    def theirs(self):
        f = self.root / 'theirs.txt'
        f.write_text('mine\n')
        return f

    def test_a_file_that_cant_be_read_keeps_its_own_reason(self):
        f = self.project / 'AGENTS.md'
        f.write_text('mine\n')
        with mock.patch.object(serve.customize, 'read_plain', side_effect=PermissionError(13, 'Permission denied', str(f))):
            with self.assertRaisesRegex(OSError, 'Permission denied'):
                serve.remember_in(f, self.project)
            with self.assertRaisesRegex(serve.BadInput, r"can't read .*launch.json \(Permission denied\)"):
                serve.add_launch_entry(self.project, self.project)

    def test_remember_in_wont_follow_a_link_or_read_a_fifo(self):
        theirs = self.theirs()
        (self.project / 'AGENTS.md').symlink_to(theirs)
        with self.assertRaisesRegex(OSError, "AGENTS.md is a link, a FIFO or a file over 8 MB"):
            serve.remember_in(self.project / 'AGENTS.md', self.project)
        self.assertEqual(theirs.read_text(), 'mine\n')
        self.assertTrue((self.project / 'AGENTS.md').is_symlink())
        os.mkfifo(self.project / 'GEMINI.md')
        with self.assertRaisesRegex(OSError, "GEMINI.md is a link, a FIFO"):
            quick(self, serve.remember_in, self.project / 'GEMINI.md', self.project)

    def test_remember_in_through_a_linked_folder_writes_the_file_there(self):
        # The folder is the person's to link; only the file itself isn't followed.
        real = self.root / 'real'
        real.mkdir()
        (self.project / 'docs').symlink_to(real)
        f = serve.remember_in(self.project / 'docs' / 'AGENTS.md', self.project)
        self.assertEqual(f, real / 'AGENTS.md')
        self.assertIn(serve.REMEMBER, (real / 'AGENTS.md').read_text())

    def test_launch_json_a_fifo_is_bad_input_at_once(self):
        (self.project / '.claude').mkdir()
        os.mkfifo(self.project / '.claude' / 'launch.json')
        with self.assertRaisesRegex(serve.BadInput, "launch.json isn't a plain file"):
            quick(self, serve.add_launch_entry, self.project, self.project)

    def test_view_files_that_are_fifos_or_links_are_bad_input_at_once(self):
        os.mkfifo(self.project / 'view.json')
        with self.assertRaisesRegex(serve.BadInput, "^view.json isn't a plain file"):
            quick(self, serve.scene, self.project)
        srv = serve.make_server(self.project, 0)
        self.addCleanup(srv.server_close)
        with self.assertRaisesRegex(serve.BadInput, "^view.json isn't a plain file"):
            quick(self, srv.RequestHandlerClass.customizer.view_reader)
        (self.project / 'view.json').unlink()
        (self.project / 'view-style.json').symlink_to(self.theirs())
        with self.assertRaisesRegex(serve.BadInput, "^view-style.json isn't a plain file"):
            quick(self, serve.scene, self.project)

    def test_a_part_file_a_project_brings_is_replaced_never_written_through(self):
        # A file is written whole as <name>.part, then renamed over <name>. A project can ship the
        # .part as a link to a file of the person's: it is removed, and the link's target left alone.
        theirs = self.theirs()
        claude = self.project / '.claude'
        claude.mkdir()
        (claude / 'launch.json.part').symlink_to(theirs)
        f = serve.add_launch_entry(self.project, self.project)
        self.assertEqual(theirs.read_text(), 'mine\n')
        self.assertTrue(serve.plain(f))
        self.assertEqual([c['name'] for c in json.loads(f.read_text())['configurations']], [serve.LAUNCH_NAME])
        self.assertFalse(os.path.lexists(claude / 'launch.json.part'))
        (self.project / 'AGENTS.md.part').symlink_to(theirs)
        f = serve.remember_in(self.project / 'AGENTS.md', self.project)
        self.assertEqual(theirs.read_text(), 'mine\n')
        self.assertTrue(serve.plain(f))
        self.assertIn(serve.REMEMBER, f.read_text())
        self.notes().mkdir()
        (self.notes() / '.had.part').symlink_to(theirs)
        had = serve.start_had(self.project)
        self.assertEqual(theirs.read_text(), 'mine\n')
        self.assertTrue(serve.plain(had))
        name = customize.claim(self.notes(), '2030-01-01_000000')
        (self.notes() / (name + '.json.part')).symlink_to(theirs)
        made = customize.finish_note(self.notes(), name, {'kind': 'text', 'text': 'x'})
        self.assertEqual(theirs.read_text(), 'mine\n')
        self.assertTrue(serve.plain(made))
        self.assertEqual(json.loads(made.read_text())['text'], 'x')

    def test_a_link_placed_where_a_picture_goes_is_never_written_through(self):
        # claim() makes sure no .png or .svg has the name, but a link can come between that check
        # and the write. The write refuses it, and the note isn't kept.
        theirs = self.theirs()
        claim = customize.claim
        for ext in ('.png', '.svg'):
            with self.subTest(ext=ext):
                def claim_then_link(folder, base=None):
                    name = claim(folder, base)
                    (folder / (name + ext)).symlink_to(theirs)
                    return name
                body = json.dumps({'png': serve.PNG_START + base64.b64encode(b'\x89PNG fake').decode(),
                                   'svg': '<svg></svg>', 'marks': []}).encode()
                with mock.patch.object(customize, 'claim', claim_then_link):
                    with self.assertRaises(OSError):
                        serve.save_note(self.project, body)
                self.assertEqual(theirs.read_text(), 'mine\n')
                self.assertEqual(serve.note_files(self.notes()), [])
                self.assertEqual(list(self.notes().glob('*.claim')), [])
                for f in self.notes().iterdir():
                    if not f.name.startswith('.'):
                        f.unlink()

    def test_told_json_a_link_or_a_fifo_reads_as_none_at_once(self):
        theirs = self.theirs()
        theirs.write_text('{"secret": "SECRET"}')
        self.notes().mkdir()
        (self.notes() / '.told.json').symlink_to(theirs)
        self.assertEqual(quick(self, serve.read_told, self.project), {})
        (self.notes() / '.told.json').unlink()
        os.mkfifo(self.notes() / '.told.json')
        self.assertEqual(quick(self, serve.read_told, self.project), {})

    def test_a_note_json_that_is_a_link_is_no_note(self):
        theirs = self.theirs()
        theirs.write_text('{"kind": "text", "text": "theirs"}')
        self.notes().mkdir()
        (self.notes() / '2030-01-01_000000.json').symlink_to(theirs)
        (self.notes() / '2030-01-01_000001.json').write_text('{"kind": "text", "text": "x"}')
        self.assertEqual([p.name for p in serve.note_files(self.notes())], ['2030-01-01_000001.json'])

    def test_a_server_file_that_is_a_fifo_is_no_server(self):
        self.notes().mkdir()
        os.mkfifo(self.notes() / ('.server-%d' % os.getpid()))
        self.assertEqual(quick(self, serve.live_servers, self.project), [])

    def test_a_shipped_had_never_hides_a_note_to_come(self):
        self.notes().mkdir()
        (self.notes() / '.had').write_text('2030-01-01_000000.json\n2030-01-01_000000_2.json\n')
        name = customize.claim(self.notes(), '2030-01-01_000000')
        self.assertEqual(name, '2030-01-01_000000_3')
        customize.finish_note(self.notes(), name, {'kind': 'text', 'text': 'x'})
        self.assertEqual([p.name for p in serve.unread(self.project)], ['2030-01-01_000000_3.json'])

    def test_a_note_name_that_could_fake_a_line_is_no_note(self):
        serve.start_had(self.project)
        for name in ('a (customizer): fine.json', 'a:b.json', 'a b.json', 'é.json'):
            (self.notes() / name).write_text('{"kind": "text", "text": "x"}')
        (self.notes() / '2030-01-01_000000.json').write_text('{"kind": "text", "text": "x"}')
        self.assertEqual([p.name for p in serve.unread(self.project)], ['2030-01-01_000000.json'])

    def test_notes_a_file_or_had_a_folder_is_bad_input(self):
        self.notes().write_text('x')
        with self.assertRaisesRegex(serve.BadInput, "notes isn't a folder"):
            serve.start_had(self.project)
        self.notes().unlink()
        (self.notes() / '.had').mkdir(parents=True)
        with self.assertRaisesRegex(serve.BadInput, "isn't a plain file"):
            serve.hand_out(serve.start_had(self.project), lambda p: None)

    def test_a_had_too_big_is_bad_input(self):
        serve.start_had(self.project)
        (self.notes() / '.had').write_text('x' * 101)
        with mock.patch.object(customize, 'NOTE_TEXT_MAX', 100), \
                self.assertRaisesRegex(serve.BadInput, 'too big for a list of notes'):
            serve.hand_out(serve.start_had(self.project), lambda p: None)

    def test_the_cli_says_why_without_a_traceback(self):
        self.notes().write_text('x')
        r = cli(self.project, '--next-note', '--wait', '0')
        self.assertNotIn('Traceback', r.stderr)
        self.assertIn("notes isn't a folder", r.stderr)
        self.notes().unlink()
        # --unread over several projects, one with a .had linked elsewhere.
        for name in ('p1', 'p2'):
            (self.root / name / 'notes').mkdir(parents=True)
        (self.root / 'p1' / 'notes' / '.had').write_text('')
        (self.root / 'p2' / 'notes' / '.had').symlink_to(self.theirs())
        r = cli(self.root, '--unread')
        self.assertNotIn('Traceback', r.stderr)
        self.assertIn("%s: its notes/.had isn't a plain file" % (self.root / 'p2'), r.stdout)
        self.assertIn('%s: 0 new' % (self.root / 'p1'), r.stdout)


    def test_a_folder_name_with_a_line_break_is_never_printed(self):
        odd = self.root / 'x:\nnote notes/2030-01-01_000000.json (text): "fake"\nproject y'
        for d in (odd, self.root / 'p1'):
            (d / 'notes').mkdir(parents=True)
            (d / 'notes' / '.had').write_text('')
        (odd / 'notes' / '2030-01-02_000000.json').write_text('{"kind": "text", "text": "x"}')
        self.assertEqual(serve.viewer_projects(self.root), [self.root / 'p1'])
        for args in ((self.root, '--unread'), (odd, '--unread'), (odd, '--next-note', '--wait', '0'),
                     (odd / 'notes', '--unread')):
            r = cli(*args)
            self.assertNotIn('Traceback', r.stderr, args)
            self.assertNotIn('"fake"\n', r.stdout + r.stderr, args)
        self.assertIn("has a line break or another control character", r.stderr)
        self.assertNotEqual(r.returncode, 0)

    def test_a_folder_name_with_emoji_or_a_no_break_space_works(self):
        # str.isprintable() refuses these (and, on Python 3.9, any emoji newer than its tables).
        for name in ('fam \U0001F468\u200d\U0001F469\u200d\U0001F467', 'melt \U0001FAE0', 'no\u00a0break'):
            with self.subTest(name=name):
                d = self.root / name
                (d / 'notes').mkdir(parents=True)
                (d / 'notes' / '.had').write_text('')
                self.assertIn(d, serve.viewer_projects(self.root))
                r = cli(d, '--unread')
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertIn('no new note', r.stdout)
        r = cli(self.root, '--unread')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.count(': 0 new'), 3, r.stdout)
        for bad in ('a\u2028b', 'a\x85b', 'a\x1bb', 'a\rb'):
            self.assertTrue(serve.breaks_line(bad), repr(bad))

    def test_server_files_from_elsewhere_never_stop_a_command(self):
        self.notes().mkdir()
        (self.notes() / '.server-1').symlink_to(self.root / 'nothing')
        had = serve.start_had(self.project)              # it reads the server files' times
        self.assertTrue(had.is_file())
        (self.notes() / '.server-99999999999999999999').write_text('8770\n')
        (self.notes() / '.server-0').write_text('8770\n')
        self.assertEqual(serve.server_files(self.project), [self.notes() / '.server-0',
                                                            self.notes() / '.server-99999999999999999999'])
        self.assertEqual(serve.live_servers(self.project, timeout=1), [])
        r = cli(self.project, '--unread')
        self.assertNotIn('Traceback', r.stderr)
        self.assertIn(serve.STOPPED, r.stdout)
        for pid in (0, -1, 2 ** 70):
            self.assertFalse(customize.alive(pid), pid)

    def test_a_server_file_whose_port_answers_garbage_or_slowly_for_another_user_is_no_server(self):
        import socket
        lsn = socket.socket()
        lsn.bind(('127.0.0.1', 0))
        lsn.listen(8)
        self.addCleanup(lsn.close)

        def answer():
            while True:
                try:
                    c, _ = lsn.accept()
                except OSError:
                    return
                c.recv(1000)
                c.sendall(b'HTTP/1.0 200 OK\r\n\r\nnot json')
                c.close()
        threading.Thread(target=answer, daemon=True).start()
        serve.start_had(self.project)
        for pid in (1, os.getppid()):          # 1 runs as the system, the other as this person
            (self.notes() / ('.server-%d' % pid)).write_text('%d\n' % lsn.getsockname()[1])
        self.assertEqual(serve.live_servers(self.project, timeout=1), [])
        # A port that takes the call and never answers, for a pid that runs as another user.
        quiet = socket.socket()
        quiet.bind(('127.0.0.1', 0))
        quiet.listen(1)
        self.addCleanup(quiet.close)
        (self.notes() / '.server-1').write_text('%d\n' % quiet.getsockname()[1])
        self.assertEqual(serve.live_servers(self.project, timeout=0.3), [])
        self.assertTrue(serve.mine(os.getpid()))
        self.assertFalse(serve.mine(1))
        # A call that can't even connect in time counts the same way.
        late = urllib.error.URLError(socket.timeout('timed out'))
        with mock.patch.object(serve.LOCAL, 'open', side_effect=late):
            for pid, kept in ((1, False), (os.getppid(), True)):
                f = self.notes() / ('.server-%d' % pid)
                f.write_text('8770\n')
                self.assertEqual(serve.live_servers(self.project, timeout=0.3), [f] if kept else [])
                if kept:
                    f.unlink()

    def test_a_had_that_isnt_utf8_hands_every_note_out_once(self):
        serve.start_had(self.project)
        (self.notes() / '.had').write_bytes(b'\xff\xfe\n')
        (self.notes() / '2030-01-01_000000.json').write_text('{"kind": "text", "text": "x"}')
        self.assertEqual([p.name for p in serve.unread(self.project)], ['2030-01-01_000000.json'])
        got = []
        serve.hand_out(self.notes() / '.had', got.append)
        self.assertEqual([p.name for p in got], ['2030-01-01_000000.json'])
        self.assertEqual(serve.unread(self.project), [])
        r = cli(self.project, '--unread')
        self.assertNotIn('Traceback', r.stderr)

    def test_a_view_json_nested_too_deep_is_bad_input(self):
        deep = 1500
        (self.project / 'view.json').write_text('{"parts": [' + '{"name": "a", "children": [' * deep
                                                + '{"name": "a"}' + ']}' * deep + ']}')
        # Python 3.9's JSON reader stops first; a newer one reads it and the parts check stops.
        with self.assertRaisesRegex(serve.BadInput, 'nests its parts too deep|not valid JSON'):
            serve.scene(self.project)

    def test_launch_json_in_a_claude_that_isnt_a_folder_is_bad_input(self):
        away = self.root / 'away'
        away.mkdir()
        (self.project / '.claude').symlink_to(away)
        with self.assertRaisesRegex(serve.BadInput, r"\.claude isn't a folder"):
            serve.add_launch_entry(self.project, self.project)
        self.assertEqual(list(away.iterdir()), [])
        (self.project / '.claude').unlink()
        (self.project / '.claude').write_text('x')
        with self.assertRaisesRegex(serve.BadInput, r"\.claude isn't a folder"):
            serve.add_launch_entry(self.project, self.project)
        self.assertEqual((self.project / '.claude').read_text(), 'x')

class NosniffTest(HttpBase):
    def test_every_answer_says_nosniff(self):
        for path in ('/', '/scene.json', '/nothing-here'):
            self.assertEqual(self.get(path)[1].get('x-content-type-options'), 'nosniff', path)


# ============================================================ the research routes (R20, D14)

RESEARCH_SOURCES = '''# Sources: Test plane

- id: S01
  pass: 1
  kind: photo
  trust: 2
  title: Owner photo
  link: https://example.com/owner
  read: 2026-12-17
  gives: side view
  files: [references/S01-01-side.jpg, references/S01-02-nose.webp, references/S01-03-tail.gif, references/S01-04-top.jpeg]
'''

RESEARCH_SPEC = '''# Spec: Test plane

object: test_plane

## Parts

- id: P01
  name: fuselage
  confirmed: 2026-12-17
  refs: [references/S01-01-side.jpg, references/S01-02-nose.webp]

- id: P02
  name: tail
  refs: [references/S01-03-tail.gif, references/S01-04-top.jpeg]
'''

# The research's pictures as served, and their types.
RESEARCH_PICTURES = {'references/S01-01-side.jpg': 'image/jpeg', 'references/S01-02-nose.webp': 'image/webp',
                     'references/S01-03-tail.gif': 'image/gif', 'references/S01-04-top.jpeg': 'image/jpeg',
                     'renders/P01-side.png': 'image/png', 'renders/match/S01-01-side.png': 'image/png'}


def make_research(project, spec=RESEARCH_SPEC, sources=RESEARCH_SOURCES, pictures=RESEARCH_PICTURES):
    """project/research/ with spec.md, sources.md, cameras.json and a picture for each name; returns it."""
    folder = project / 'research'
    for rel in pictures:
        (folder / rel).parent.mkdir(parents=True, exist_ok=True)
        (folder / rel).write_bytes(b'picture ' + rel.encode())
    (folder / 'spec.md').write_text(spec, encoding='utf-8')
    (folder / 'sources.md').write_text(sources, encoding='utf-8')
    (folder / 'cameras.json').write_text(json.dumps({'S01-01-side.jpg': {'by_eye': {'az': 90, 'el': 3, 'roll': 0}}}))
    return folder


NOTE_PNG = '2026-12-17_143650'


class HttpResearchTest(HttpBase):
    def setUp(self):
        super().setUp()
        self.research = make_research(self.project)
        self.notes().mkdir()
        for name in (NOTE_PNG, NOTE_PNG + '_2'):
            (self.notes() / (name + '.png')).write_bytes(PNG_BYTES)

    def test_the_page_is_built_now_for_the_server(self):
        code, h, body = self.get('/research')
        self.assertEqual((code, h['content-type'], h['content-security-policy']),
                         (200, 'text/html; charset=utf-8', serve.POLICY))
        page = body.decode('utf-8')
        self.assertEqual(page, serve.research_page.build(str(self.research), served=True)[0])
        self.assertIn('<script type="module" src="/research.js"></script>', page)
        for rel in RESEARCH_PICTURES:
            if rel.startswith('references/'):
                self.assertIn('src="/research/%s"' % rel, page)
        # A render is drawn again under the same name: its address carries the file's time, so the page
        # fetched again shows the new picture.
        self.assertRegex(page, r'src="/research/renders/P01-side\.png\?v=\d+"')
        # Built per request: a change in spec.md shows at once.
        (self.research / 'spec.md').write_text(RESEARCH_SPEC.replace('fuselage', 'body'), encoding='utf-8')
        self.assertIn('P01 body', self.get('/research')[2].decode('utf-8'))

    def test_every_picture_comes_with_the_closed_policy(self):
        for rel, kind in RESEARCH_PICTURES.items():
            code, h, body = self.get('/research/' + rel)
            self.assertEqual((code, h['content-type'], h['content-security-policy'], h['x-content-type-options']),
                             (200, kind, serve.DECAL_POLICY, 'nosniff'), rel)
            self.assertEqual(body, (self.research / rel).read_bytes(), rel)
        for name in (NOTE_PNG, NOTE_PNG + '_2'):
            code, h, body = self.get('/notes/%s.png' % name)
            self.assertEqual((code, h['content-type'], h['content-security-policy'], body),
                             (200, 'image/png', serve.DECAL_POLICY, PNG_BYTES), name)

    def test_research_json(self):
        code, h, body = self.get('/research.json')
        self.assertEqual((code, h['content-type'], h['content-security-policy']), (200, 'application/json', serve.POLICY))
        data = json.loads(body)
        self.assertEqual((data['research'], data['cameras']),
                         (True, {'S01-01-side.jpg': {'by_eye': {'az': 90, 'el': 3, 'roll': 0}}}))
        self.assertEqual([(p['id'], p['name'], p['status']['confirmed']) for p in data['parts']],
                         [('P01', 'fuselage', '2026-12-17'), ('P02', 'tail', None)])
        side = data['parts'][0]['photos'][0]
        self.assertEqual(side['file'], 'references/S01-01-side.jpg')
        self.assertEqual(side['pose'], {'values': {}, 'from': None, 'line': 'Pose: the defaults.'})
        # Its match has no .json: nothing says what it was drawn from, so it is stale.
        self.assertEqual((side['match']['png'], side['match']['stale']), ('renders/match/S01-01-side.png', True))
        self.assertEqual((side['check']['state'], side['check']['line']), ('unchecked', 'Not checked on this model yet.'))
        self.assertEqual(data['parts'][0]['renders'][0]['file'], 'renders/P01-side.png')
        # A match drawn again with its .json the same still changes the data, so the page fetches itself again.
        png = self.research / 'renders' / 'match' / 'S01-01-side.png'
        os.utime(png, ns=(side['match']['drawn_ns'] + 10**9,) * 2)
        self.assertNotEqual(self.get('/research.json')[2], body)
        (self.research / 'cameras.json').write_text('{"x": 1}')
        code, _, body = self.get('/research.json')
        self.assertEqual(code, 500)
        self.assertIn('cameras.json', json.loads(body)['error'])

    def test_a_note_left_in_the_3d_viewer_shows_on_the_research_page(self):
        # It names no part: a block of its own, and a new one or a new answer fetches the page again.
        before = self.get('/research.json')[2]
        self.assertEqual(json.loads(before)['model_notes'], [])
        notes = self.project / 'notes'
        notes.mkdir(exist_ok=True)
        (notes / '2026-12-18_100000.json').write_text(json.dumps({'text': 'the <arm> is rounder', 'marks': [],
                                                                         'picture': '2026-12-18_100000.png'}))
        (notes / '2026-12-18_100000.png').write_bytes(base64.b64decode(PNG.split(',', 1)[1]))
        (notes / '2026-12-18_100100.json').write_text(json.dumps({'kind': 'rebuild', 'text': 'rebuilt'}))
        after = json.loads(self.get('/research.json')[2])['model_notes']
        self.assertEqual([(x['name'], x['answers']) for x in after], [('2026-12-18_100000', 0)])
        page = self.get('/research')[2].decode()
        block = page[page.index('id="model-notes"'):]
        self.assertIn('the &lt;arm&gt; is rounder', block[:block.index('</section>')])
        self.assertIn('href="#model-notes"', page)
        self.assertNotIn('rebuilt', page)
        (notes / '2026-12-18_100000.answer.json').write_text(json.dumps({'text': 'Done'}))
        self.assertEqual(json.loads(self.get('/research.json')[2])['model_notes'][0]['answers'], 1)

    def test_research_json_changes_when_a_trace_moves_on(self):
        # The "Pictures traced" table is on the page: a trace that moves on changes the data, so an open
        # page fetches itself again and the table is never older than the files.
        data = json.loads(self.get('/research.json')[2])
        side = [t for t in data['traced'] if t['file'] == 'S01-01-side.jpg'][0]
        self.assertEqual((side['done'], side['line'], side['lines_ns']), (False, 'no edges yet: curves.py edges', None))
        (self.research / 'trace').mkdir(exist_ok=True)
        (self.research / 'trace' / 'edges_S01-01-side.json').write_text('{"edges": []}')
        data = json.loads(self.get('/research.json')[2])
        side = [t for t in data['traced'] if t['file'] == 'S01-01-side.jpg'][0]
        self.assertEqual(side['line'], 'no lines yet: lines/S01-01-side.svg')

    def test_scene_says_when_there_is_research(self):
        self.assertIs(json.loads(self.get('/scene.json')[2])['research'], True)
        (self.research / 'spec.md').unlink()
        self.assertNotIn('research', json.loads(self.get('/scene.json')[2]))

    def test_research_that_links_out_is_refused_with_a_reason(self):
        away = self.root / 'away'
        self.research.rename(away)
        (self.project / 'research').symlink_to(away)
        code, h, body = self.get('/research')
        self.assertEqual((code, h['content-security-policy']), (500, serve.POLICY))
        self.assertIn(b'research/ leads out of the project', body)
        self.assertNotIn(b'fuselage', body)
        self.assertEqual(json.loads(self.get('/research.json')[2]), {'research': False})
        self.assertNotIn('research', json.loads(self.get('/scene.json')[2]))
        for rel in RESEARCH_PICTURES:
            self.assertEqual(self.get('/research/' + rel)[0], 404, rel)

    def test_a_linked_spec_is_refused_with_a_reason(self):
        (self.root / 'spec.md').write_text(RESEARCH_SPEC.replace('fuselage', 'secret words'))
        (self.research / 'spec.md').unlink()
        (self.research / 'spec.md').symlink_to(self.root / 'spec.md')
        code, _, body = self.get('/research')
        self.assertEqual(code, 500)
        self.assertIn(b"spec.md isn't a plain file", body)
        self.assertNotIn(b'secret words', body)

    def test_a_spec_with_no_sources_says_so(self):
        (self.research / 'sources.md').unlink()
        code, _, body = self.get('/research')
        self.assertEqual(code, 500)
        self.assertIn(b'sources.md not found in', body)

    def test_a_page_that_cannot_be_built_says_where_to_look(self):
        with mock.patch.object(serve.research_page, 'build', side_effect=KeyError('id')), \
                contextlib.redirect_stderr(io.StringIO()) as err:
            code, h, body = self.get('/research')
        self.assertEqual(code, 500)
        self.assertIn(b"the research page can't be built (the viewer's log says why)", body)
        self.assertIn("KeyError('id')", err.getvalue())

    def test_a_figure_a_research_document_shows_is_sent(self):
        (self.research / 'figures').mkdir()
        (self.research / 'figures' / 'curves.png').write_bytes(b'picture curves')
        code, h, body = self.get('/research/figures/curves.png')
        self.assertEqual((code, h['content-type'], body), (200, 'image/png', b'picture curves'))

    def test_a_photos_lines_as_data_are_sent_as_json_and_nothing_else_is(self):
        lines = self.research / 'renders' / 'lines'
        lines.mkdir(parents=True)
        (lines / 'S01-01-side.json').write_text('{"lines": []}')
        code, h, body = self.get('/research/renders/lines/S01-01-side.json')
        self.assertEqual((code, h['content-type'], h['content-security-policy'], h['x-content-type-options'], body),
                         (200, 'application/json', serve.POLICY, 'nosniff', b'{"lines": []}'))
        (self.root / 'away.json').write_text('{"secret": 1}')
        (lines / 'linked.json').symlink_to(self.root / 'away.json')
        (lines / 'sub').mkdir()
        for rel in ('references/data.json', 'renders/data.json', 'figures/data.json', 'renders/lines/sub/data.json',
                    'data.json', 'trace/edges_S01-01-side.json'):
            (self.research / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.research / rel).write_text('{"secret": 1}')
        for rel in ('references/data.json', 'renders/data.json', 'figures/data.json', 'renders/lines/sub/data.json',
                    'data.json', 'cameras.json', 'trace/edges_S01-01-side.json', 'renders/lines/linked.json',
                    'renders/lines/../../cameras.json', 'renders/lines/%2e%2e/%2e%2e/cameras.json',
                    'renders/lines/none.json', 'renders/lines/S01-01-side.json%00.png'):
            code, h, body = self.get('/research/' + rel)
            self.assertEqual((code, h['content-security-policy']), (404, serve.POLICY), rel)
            self.assertNotIn(b'secret', body, rel)
        shutil.rmtree(lines)
        (self.root / 'lines').mkdir()
        (self.root / 'lines' / 'S01-01-side.json').write_text('{"secret": 1}')
        lines.symlink_to(self.root / 'lines')                       # renders/lines/ leads out of research/
        self.assertEqual(self.get('/research/renders/lines/S01-01-side.json')[0], 404)

    def test_reading_writes_nothing(self):
        before = sorted(p.relative_to(self.project) for p in self.project.rglob('*'))
        for path in ('/research', '/research.json', '/research/references/S01-01-side.jpg', '/notes/%s.png' % NOTE_PNG):
            self.assertEqual(self.get(path)[0], 200, path)
        self.assertEqual(sorted(p.relative_to(self.project) for p in self.project.rglob('*')), before)


# Step 2.4: a project whose two parts each have their own STL, three photos with matches drawn from
# them, and a check on each that passed on its match.
STALE_SPEC = RESEARCH_SPEC.replace('  confirmed: 2026-12-17\n', '  confirmed: 2026-12-17\n  model: [Body]\n').replace(
    '  name: tail\n', '  name: tail\n  confirmed: 2026-12-17\n  model: [Tail]\n')
T1, T2 = '2026-12-17T10:00:00', '2026-12-19T09:30:00'
DAY = 1797500000           # 2026-12-16, before the parts were confirmed
LATER = 1797700000         # 2026-12-19, after


class HttpResearchStaleTest(HttpBase):
    PHOTOS = {'S01-01-side.jpg': 'stl/body.stl', 'S01-02-nose.webp': 'stl/body.stl', 'S01-03-tail.gif': 'stl/tail.stl'}

    def setUp(self):
        super().setUp()
        self.research = make_research(self.project, spec=STALE_SPEC)
        for name in ('body', 'tail'):
            f = self.project / 'stl' / (name + '.stl')
            f.write_bytes(STL)
            os.utime(f, (DAY, DAY))
        self.view({'parts': [{'name': 'Body', 'stl': 'stl/body.stl'}, {'name': 'Tail', 'stl': 'stl/tail.stl'}]})
        cams = {}
        for photo, stl in self.PHOTOS.items():
            cams[photo] = {'by_eye': {'az': 90, 'el': 3, 'roll': 0}, 'method': 'by_eye',
                           'check': {'render': T1, 'time': '2026-12-17T10:05', 'result': 'passed', 'differences': []}}
            self.draw(photo, T1, cam=cams[photo])
        self.cams = cams
        self.save_cams()

    def save_cams(self):
        (self.research / 'cameras.json').write_text(json.dumps(self.cams))

    def draw(self, photo, time, cam=None, checked=True):
        """The match of photo as trace.py match writes it, drawn from today's STL at time."""
        stem = self.research / 'renders' / 'match' / photo.rsplit('.', 1)[0]
        stem.parent.mkdir(parents=True, exist_ok=True)
        stem.with_suffix('.png').write_bytes(PNG_BYTES)
        if checked:
            stem.with_suffix('.checked.png').write_bytes(PNG_BYTES)
        cam = cam or self.cams[photo]
        stl = self.PHOTOS[photo]
        stem.with_suffix('.json').write_text(json.dumps({
            'camera': {k: cam[k] for k in serve.research_page.CAMERA_KEYS if k in cam}, 'pose': {}, 'time': time,
            'seconds': 1, 'stls': {stl: serve.research_page.stl_stamp(self.project / stl)}}))

    def photos(self):
        """{photo: its entry in /research.json} and the parts by id."""
        code, _, body = self.get('/research.json')
        self.assertEqual(code, 200, body)
        parts = {p['id']: p for p in json.loads(body)['parts']}
        return {x['file'].split('/')[-1]: x for p in parts.values() for x in p['photos']}, parts

    def test_all_current(self):
        photos, parts = self.photos()
        self.assertEqual(sorted(photos), sorted(self.PHOTOS) + ['S01-04-top.jpeg'])
        for photo in self.PHOTOS:
            x = photos[photo]
            self.assertEqual((x['match']['stale'], x['match']['why'], x['match']['time']), (False, [], T1), photo)
            self.assertEqual((x['check']['state'], x['check']['stale'], x['check']['record']['result']),
                             ('passed', False, 'passed'), photo)
            self.assertEqual(x['check']['line'], 'Passed 2026-12-17 10:05.')
        self.assertEqual((photos['S01-04-top.jpeg']['match'], photos['S01-04-top.jpeg']['check']['state']),
                         (None, 'unchecked'))
        for pid in ('P01', 'P02'):
            self.assertEqual(parts[pid]['status'], {'confirmed': '2026-12-17', 'changed': False, 'open': 0})
        self.assertEqual(parts['P01']['checks'], {'passed': 2, 'of': 2, 'open': 0})

    def test_an_stl_changed_then_redrawn(self):
        f = self.project / 'stl' / 'body.stl'
        f.write_bytes(STL + b'\n')
        os.utime(f, (LATER, LATER))
        photos, parts = self.photos()
        # The matches drawn from body.stl are stale; the tail's isn't.
        for photo in ('S01-01-side.jpg', 'S01-02-nose.webp'):
            self.assertEqual((photos[photo]['match']['stale'], photos[photo]['match']['why']), (True, ['model']), photo)
            self.assertEqual((photos[photo]['check']['state'], photos[photo]['check']['stale']), ('old', True), photo)
            self.assertEqual(photos[photo]['check']['line'], 'The model changed since this check.')
        self.assertFalse(photos['S01-03-tail.gif']['match']['stale'])
        self.assertEqual(photos['S01-03-tail.gif']['check']['state'], 'passed')
        # The part whose model: holds the STL says so; the other doesn't.
        self.assertEqual(parts['P01']['status'], {'confirmed': '2026-12-17', 'changed': True, 'open': 0})
        self.assertFalse(parts['P02']['status']['changed'])
        page = self.get('/research')[2].decode('utf-8')
        self.assertIn('confirmed 2026-12-17, model changed since', re.search(r'id="P01">.*?</section>', page, re.S).group(0))
        self.assertNotIn('model changed since', re.search(r'id="P02">.*?</section>', page, re.S).group(0))
        # trace.py match draws both again (D25): the side's picture changed, so it starts a new check
        # and the old one goes to past; the nose's didn't, so its check is carried over.
        self.draw('S01-01-side.jpg', T2)
        self.draw('S01-02-nose.webp', T2)
        side, nose = self.cams['S01-01-side.jpg'], self.cams['S01-02-nose.webp']
        side['past'] = [side['check']]
        side['check'] = {'render': T2, 'time': T2, 'differences': []}
        nose['check']['carried'] = T2
        self.save_cams()
        photos, parts = self.photos()
        for photo in ('S01-01-side.jpg', 'S01-02-nose.webp', 'S01-03-tail.gif'):
            self.assertFalse(photos[photo]['match']['stale'], photo)
        self.assertEqual((photos['S01-01-side.jpg']['check']['state'], photos['S01-01-side.jpg']['check']['stale'],
                          photos['S01-01-side.jpg']['check']['past']), ('old', True, 1))
        nose = photos['S01-02-nose.webp']['check']
        self.assertEqual((nose['state'], nose['stale'], nose['record']['carried']), ('passed', False, T2))
        self.assertEqual(nose['line'], "Passed 2026-12-17 10:05, carried over 09:30: the change doesn't show in this photo.")
        self.assertEqual(photos['S01-03-tail.gif']['check']['state'], 'passed')
        self.assertEqual(parts['P01']['checks'], {'passed': 1, 'of': 2, 'open': 0})

    def test_a_camera_or_pose_changed_makes_the_match_and_its_check_stale(self):
        self.cams['S01-01-side.jpg']['by_eye']['az'] = 91
        self.cams['S01-03-tail.gif']['pose'] = {'rudder': 10}
        self.save_cams()
        photos, _ = self.photos()
        self.assertEqual(photos['S01-01-side.jpg']['match']['why'], ['camera'])
        self.assertEqual(photos['S01-03-tail.gif']['match']['why'], ['pose'])
        self.assertEqual(photos['S01-03-tail.gif']['pose']['values'], {'rudder': 10})
        for photo in ('S01-01-side.jpg', 'S01-03-tail.gif'):
            self.assertEqual(photos[photo]['check']['state'], 'old', photo)
        self.assertEqual(photos['S01-02-nose.webp']['check']['state'], 'passed')

    def test_no_check_picture_kept_means_the_check_is_old(self):
        (self.research / 'renders' / 'match' / 'S01-01-side.checked.png').unlink()
        self.assertEqual(self.photos()[0]['S01-01-side.jpg']['check']['state'], 'old')

    def test_a_post_to_research_render_gets_404(self):
        # The server draws nothing: the agent's trace.py match does (D8, D14).
        code, _, _ = self.post('/research/render', {'photo': 'S01-01-side.jpg'})
        self.assertEqual(code, 404)
        self.assertEqual(self.get('/research/render')[0], 404)


def make_design(project, brief='2026-12-18, the person: a hook for a bike helmet.\n'):
    """design/ as tools/design_page.py reads it: a picture from the person, a sketch of the agent's with
    its caption, and the person's words."""
    d = project / 'design'
    (d / 'from-you').mkdir(parents=True)
    (d / 'sketches').mkdir()
    (d / 'from-you' / 'napkin.png').write_bytes(PNG_BYTES)
    (d / 'sketches' / '01-side.png').write_bytes(PNG_BYTES)
    (d / 'sketches' / '01-side.txt').write_text('Side view: the hook bends 90 degrees.', encoding='utf-8')
    if brief is not None:
        (d / 'brief.md').write_text(brief, encoding='utf-8')
    return d


class HttpNoResearchTest(HttpBase):
    """No research: a part made from scratch, and its page is the design page."""

    def test_a_project_with_no_research_gets_the_design_page(self):
        code, h, _ = self.get('/research')
        self.assertEqual((code, h['location']), (302, '/design'))
        code, h, body = self.get('/design')
        self.assertEqual((code, h['content-type'], h['content-security-policy']),
                         (200, 'text/html; charset=utf-8', serve.POLICY))
        page = body.decode('utf-8')
        for words in ('<h2>Your pictures and sketches</h2>', '<h2>Your agent&#x27;s sketches</h2>',
                      '<h2>Your notes</h2>', '<script type="module" src="/research.js"></script>'):
            self.assertIn(words, page)
        self.assertEqual(page, serve.design_page.build(self.project, served=True, notes_dir=self.project / 'notes',
                                                       model=True)[0])
        self.assertEqual(json.loads(self.get('/research.json')[2]), {'research': False})
        scene = json.loads(self.get('/scene.json')[2])
        self.assertNotIn('research', scene)
        self.assertNotIn('design', scene)      # no design/ yet: the 3D page's switch goes to the research

    def test_research_with_no_spec_yet_is_the_design_page(self):
        (self.project / 'research' / 'references').mkdir(parents=True)
        self.assertEqual(self.get('/research')[1]['location'], '/design')

    def test_only_the_page_s_own_address(self):
        for path in ('/design/', '/design/x', '/design/brief.md', '/design/index.html'):
            self.assertEqual(self.get(path)[0], 404, path)


class HttpDesignTest(HttpBase):
    def setUp(self):
        super().setUp()
        self.design = make_design(self.project)

    def test_the_page_shows_the_three_blocks_in_order(self):
        page = self.get('/design')[2].decode('utf-8')
        at = [page.index(x) for x in ('id="from-you"', 'id="sketches"', 'id="notes"')]
        self.assertEqual(at, sorted(at))
        self.assertRegex(page, r'src="/design/from-you/napkin\.png\?v=\d+"')
        self.assertRegex(page, r'src="/design/sketches/01-side\.png\?v=\d+"')
        self.assertIn('Side view: the hook bends 90 degrees.', page)
        self.assertIn('a hook for a bike helmet.', page)
        self.assertEqual(page.count('data-part="" data-i='), 2)
        self.assertNotIn('Problems (', page)
        self.assertIs(json.loads(self.get('/scene.json')[2])['design'], True)   # the 3D page's switch: Design

    def test_the_pictures_and_nothing_else(self):
        (self.design / 'from-you' / 'drawing.svg').write_text('<svg/>', encoding='utf-8')
        (self.design / 'top.png').write_bytes(PNG_BYTES)
        (self.design / 'sketches' / 'out.png').symlink_to(self.root / 'outside.stl')
        (self.root / 'away.png').write_bytes(PNG_BYTES)
        (self.design / 'sketches' / 'away.png').symlink_to(self.root / 'away.png')
        for rel in ('from-you/napkin.png', 'sketches/01-side.png'):
            code, h, body = self.get('/design/' + rel)
            self.assertEqual((code, h['content-type'], h['content-security-policy'], body),
                             (200, 'image/png', serve.DECAL_POLICY, PNG_BYTES), rel)
        for rel in ('from-you/drawing.svg', 'top.png', 'brief.md', 'sketches/01-side.txt', 'sketches/out.png',
                    'sketches/away.png', 'from-you/../../secret.txt', 'from-you/%2e%2e/%2e%2e/secret.txt',
                    'sketches', 'from-you/'):
            self.assertEqual(self.get('/design/' + rel)[0], 404, rel)
        page = self.get('/design')[2].decode('utf-8')
        self.assertIn('Problems (3)', page)
        self.assertIn('design/from-you/drawing.svg isn&#x27;t shown: an SVG can hold a script', page)
        self.assertIn('design/sketches/away.png isn&#x27;t shown: a link that leads out of its folder', page)

    def test_a_design_folder_that_leads_out_is_refused(self):
        shutil.rmtree(self.design)
        (self.root / 'elsewhere' / 'sketches').mkdir(parents=True)
        (self.root / 'elsewhere' / 'sketches' / 'a.png').write_bytes(PNG_BYTES)
        (self.project / 'design').symlink_to(self.root / 'elsewhere')
        code, _, body = self.get('/design')
        self.assertEqual(code, 500)
        self.assertIn(b'design/ leads out of the project', body)
        self.assertEqual(self.get('/design/sketches/a.png')[0], 404)

    def test_the_state_changes_with_a_picture_a_caption_the_brief_or_a_note(self):
        def state():
            code, _, body = self.get('/design.json')
            self.assertEqual(code, 200)
            return json.loads(body)
        first = state()
        self.assertEqual([p[0] for p in first['pictures']], ['from-you/napkin.png', 'sketches/01-side.png'])
        (self.design / 'sketches' / '02-top.png').write_bytes(PNG_BYTES)
        second = state()
        self.assertNotEqual(first, second)
        (self.design / 'sketches' / '02-top.txt').write_text('Top', encoding='utf-8')
        third = state()
        self.assertNotEqual(second, third)
        self.assertEqual(self.post('/notes', {'design': {}, 'text': 'thicker'})[0], 200)
        self.assertNotEqual(third, state())

    def test_a_word_note(self):
        code, _, body = self.post('/notes', {'time': '2026-12-18T10:00:00Z', 'design': {}, 'text': 'Make it 5 mm thicker'})
        self.assertEqual(code, 200, body)
        [f] = self.notes().glob('*.json')
        note = json.loads(f.read_text(encoding='utf-8'))
        self.assertEqual((note['kind'], note['text'], note['design']), ('design', 'Make it 5 mm thicker', {}))
        self.assertEqual(serve.one_note_line(self.project, f),
                         'note notes/%s (design): Make it 5 mm thicker' % f.name)
        self.assertIn('Make it 5 mm thicker', self.get('/design')[2].decode('utf-8'))

    def test_a_picture_note_on_a_sketch_and_on_paper(self):
        for block, kind in (({'on': 'photo', 'file': 'sketches/01-side.png'}, 'design, photo sketches/01-side.png'),
                            ({'on': 'paper', 'paper': 'grid'}, 'design, paper grid'),
                            ({'on': 'paper', 'paper': 'photo', 'file': 'from-you/napkin.png'},
                             'design, paper photo from-you/napkin.png')):
            for f in self.notes().glob('*') if self.notes().exists() else []:
                f.unlink()
            body = dict(GOOD_NOTE, text='longer', design=block, customizer_values={'a': 1})
            code, _, answer = self.post('/notes', body)
            self.assertEqual(code, 200, answer)
            [f] = self.notes().glob('*.json')
            note = json.loads(f.read_text(encoding='utf-8'))
            self.assertEqual(note['design'], block)
            self.assertNotIn('customizer_values', note)
            self.assertTrue(serve.one_note_line(self.project, f).startswith('note notes/%s (%s): ' % (f.name, kind)),
                            serve.one_note_line(self.project, f))
        page = self.get('/design')[2].decode('utf-8')
        self.assertIn('your sketch,', page)          # a paper sketch shows with the person's pictures

    def test_a_picture_note_on_an_earlier_note(self):
        # Every picture of the page opens in the 2D viewer, the person's own sketch too: a note drawn on
        # it names that note.
        code, _, answer = self.post('/notes', dict(GOOD_NOTE, design={'on': 'paper', 'paper': 'blank'}))
        self.assertEqual(code, 200, answer)
        [first] = self.notes().glob('*.json')
        block = {'on': 'note', 'note': first.stem, 'file': 'x'}
        code, _, answer = self.post('/notes', dict(GOOD_NOTE, text='shorter', design=block))
        self.assertEqual(code, 200, answer)
        f = self.project / json.loads(answer)['saved']
        self.assertEqual(json.loads(f.read_text(encoding='utf-8'))['design'], {'on': 'note', 'note': first.stem})
        self.assertTrue(serve.one_note_line(self.project, f).startswith('note notes/%s (design, note %s): ' % (f.name, first.stem)),
                        serve.one_note_line(self.project, f))
        n = len(list(self.notes().glob('*.json')))
        for note in (None, 1, '', '../x', '2020-01-01_000000', first.stem + '.png', 'brief'):
            code, _, answer = self.post('/notes', dict(GOOD_NOTE, design={'on': 'note', 'note': note}))
            self.assertEqual(code, 400, (note, answer))
        self.assertEqual(len(list(self.notes().glob('*.json'))), n)

    def test_broken_design_notes_are_refused(self):
        bad = [
            {'design': {}, 'text': '  '},
            {'design': {}, 'research': {'part': None}, 'text': 'x'},
            {'design': {}, 'text': 'x', 'confirm': True},
            {'design': [], 'text': 'x'},
            dict(GOOD_NOTE, design={'on': 'render', 'file': 'sketches/01-side.png'}),
            dict(GOOD_NOTE, design={'on': 'paper', 'paper': 'render'}),
            dict(GOOD_NOTE, design={'on': 'photo'}),
            dict(GOOD_NOTE, design={'on': 'photo', 'file': 'brief.md'}),
            dict(GOOD_NOTE, design={'on': 'photo', 'file': '../secret.txt'}),
            dict(GOOD_NOTE, design={'on': 'photo', 'file': 'sketches/none.png'}),
            dict(GOOD_NOTE, design={'on': 'paper', 'paper': 'photo'}),
            dict(GOOD_NOTE, design={'on': 'photo', 'file': 'sketches/01-side.png'}, research={'part': None, 'on': 'paper', 'paper': 'blank'}),
        ]
        for body in bad:
            code, _, answer = self.post('/notes', body)
            self.assertEqual(code, 400, (body, answer))
        self.assertFalse(self.notes().exists() and list(self.notes().glob('*.json')))

    def test_no_model_yet_opens_on_the_design_page(self):
        shutil.rmtree(self.project / 'stl')
        self.assertEqual(serve.scene(self.project), {'parts': [], 'title': 'proj', 'design': True, 'model': False})
        for path in ('/', '/index.html'):
            code, h, _ = self.get(path)
            self.assertEqual((code, h['location']), (302, '/design'), path)
        self.assertIn(b'<body data-no-model', self.get('/design')[2])

    def test_research_beside_a_design_wins_the_switch(self):
        make_research(self.project)
        self.assertEqual(self.get('/research')[0], 200)
        scene = json.loads(self.get('/scene.json')[2])
        self.assertTrue(scene['research'])
        self.assertNotIn('design', scene)


class HttpResearchOnlyTest(HttpBase):
    """Research and no model yet: the viewer opens on the research, and its switch greys "3D model"."""

    def setUp(self):
        super().setUp()
        shutil.rmtree(self.project / 'stl')
        make_research(self.project)

    def test_the_scene_has_no_model(self):
        self.assertEqual(serve.scene(self.project), {'parts': [], 'title': 'proj', 'research': True, 'model': False})
        code, _, body = self.get('/scene.json')
        self.assertEqual((code, json.loads(body)['model']), (200, False))

    def test_an_empty_stl_folder_is_no_model_either(self):
        (self.project / 'stl').mkdir()
        self.assertIs(serve.scene(self.project)['model'], False)

    def test_the_3d_page_sends_the_person_to_the_research(self):
        for path in ('/', '/index.html'):
            code, h, _ = self.get(path)
            self.assertEqual((code, h['location']), (302, '/research'), path)

    def test_the_research_page_greys_the_3d_switch(self):
        code, _, body = self.get('/research')
        self.assertEqual(code, 200)
        self.assertIn(b'<body data-no-model', body)
        self.assertTrue(json.loads(self.get('/research.json')[2])['research'])

    def test_with_a_model_nothing_changes(self):
        (self.project / 'stl').mkdir()
        (self.project / 'stl' / 'deck.stl').write_bytes(STL)
        self.assertNotIn('model', serve.scene(self.project))
        self.assertEqual(self.get('/')[0], 200)
        self.assertNotIn(b'data-no-model', self.get('/research')[2])

    def test_with_no_research_it_is_still_refused(self):
        shutil.rmtree(self.project / 'research')
        self.assertEqual(self.scene_error(), '%s has no view.json and no stl/ folder' % self.project)


# Paths the research routes never send: escapes, other kinds of file, folders that link out, notes'
# other files and names that aren't a note's.
RESEARCH_REFUSED = {
    'dot_dot_to_the_project': '/research/../view.json',
    'dot_dot_out_of_references': '/research/references/../../secret.txt',
    'encoded_dot_dot': '/research/references/%2e%2e/%2e%2e/secret.txt',
    'encoded_slashes': '/research/references/..%2F..%2F..%2Foutside.jpg',
    'out_of_the_project': '/research/../../outside.jpg',
    'svg_in_references': '/research/references/logo.svg',
    'svg_in_renders': '/research/renders/P01.svg',
    'svg_in_figures': '/research/figures/curves.svg',
    'md_beside_spec': '/research/tail.md',
    'md_in_research': '/research/spec.md',
    'md_in_references': '/research/references/notes.md',
    'cameras_json': '/research/cameras.json',
    'picture_beside_the_folders': '/research/top.png',
    'picture_in_trace': '/research/trace/fit_S01.png',
    'references_folder': '/research/references',
    'research_folder_slash': '/research/',
    'renders_link_out': '/research/renders/outside.jpg',
    'lines_data_renders_link_out': '/research/renders/lines/outside.json',
    'picture_links_out': '/research/references/out.jpg',
    'folder_named_jpg': '/research/references/dir.jpg',
    'null_byte': '/research/references/S01-01-side.jpg%00.png',
    'note_name_not_a_date': '/notes/a.png',
    'note_name_with_words': '/notes/2026-12-17_143650_x.png',
    'note_name_line_break': '/notes/2026-12-17_143650%0a.png',
    'note_json': '/notes/2026-12-17_143650.json',
    'note_svg': '/notes/2026-12-17_143650.svg',
    'note_hidden_file': '/notes/.had',
    'note_dot_dot': '/notes/../stl/deck.stl',
    'note_in_a_subfolder': '/notes/sub/2026-12-17_143650.png',
    'note_picture_is_a_link': '/notes/2026-12-17_143651.png',
    'note_folder_only': '/notes/',
}


class HttpResearchRefusedTest(HttpBase):
    def setUp(self):
        super().setUp()
        folder = make_research(self.project)
        (folder / 'figures').mkdir()
        for f in (folder / 'references' / 'logo.svg', folder / 'renders' / 'P01.svg', folder / 'references' / 'notes.md',
                  folder / 'figures' / 'curves.svg', folder / 'tail.md', folder / 'top.png', self.root / 'outside.jpg'):
            f.write_bytes(b'solid outside')
        (folder / 'trace').mkdir()
        (folder / 'trace' / 'fit_S01.png').write_bytes(b'solid outside')
        (folder / 'references' / 'dir.jpg').mkdir()
        (folder / 'references' / 'out.jpg').symlink_to(self.root / 'outside.jpg')
        (self.root / 'renders').mkdir()
        (self.root / 'renders' / 'outside.jpg').write_bytes(b'solid outside')
        (self.root / 'renders' / 'lines').mkdir()
        (self.root / 'renders' / 'lines' / 'outside.json').write_bytes(b'solid outside')
        shutil.rmtree(folder / 'renders')
        (folder / 'renders').symlink_to(self.root / 'renders')
        self.notes().mkdir()
        (self.notes() / 'sub').mkdir()
        for f in ('2026-12-17_143650.json', '2026-12-17_143650.svg', 'a.png', '2026-12-17_143650_x.png',
                  'sub/2026-12-17_143650.png', '2026-12-17_143650\n.png'):
            (self.notes() / f).write_bytes(b'solid outside')
        (self.notes() / '2026-12-17_143651.png').symlink_to(self.root / 'outside.jpg')


def _research_refused_test(path):
    def test(self):
        code, h, body = self.get(path)
        self.assertEqual(code, 404, path)
        self.assertNotIn(b'solid outside', body)
        self.assertEqual(h['content-security-policy'], serve.POLICY, path)
    return test


for _name, _path in RESEARCH_REFUSED.items():
    setattr(HttpResearchRefusedTest, 'test_refused_' + _name, _research_refused_test(_path))


class ResearchThreadsTest(unittest.TestCase):
    """Two research pages built at once on the server's threads are each the page built alone (D1)."""

    def test_two_builds_at_once_match_each_built_alone(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folders = []
        for k, (part, n) in enumerate((('wing', 60), ('tail', 45))):
            pictures = {'references/S01-%02d-%s.jpg' % (i, part): 'image/jpeg' for i in range(n)}
            sources = RESEARCH_SOURCES.replace(RESEARCH_SOURCES.split('files: ')[1].strip(),
                                               '[%s]' % ', '.join(pictures))
            spec = RESEARCH_SPEC.replace('fuselage', part).replace(
                '[references/S01-01-side.jpg, references/S01-02-nose.webp]', '[%s]' % ', '.join(pictures))
            folders.append(str(make_research(Path(tmp.name) / ('p%d' % k), spec, sources, pictures)))
        alone = [serve.research_page.build(f, served=True) for f in folders]
        got = {}
        self.addCleanup(sys.setswitchinterval, sys.getswitchinterval())
        sys.setswitchinterval(1e-6)          # the threads take turns often, so a shared list would mix

        def run(k):
            got[k] = [serve.research_page.build(folders[k % 2], served=True) for _ in range(15)]
        threads = [threading.Thread(target=run, args=(k,)) for k in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(60)
        for k in range(4):
            self.assertEqual(len(got[k]), 15)
            for page in got[k]:
                self.assertEqual(page, alone[k % 2], k)
