"""Imported by every viewer test module that reaches the viewer's code: the notes key
(customize.KEY_FILE) goes in a temporary home, never the person's own data folder, so a test run
neither makes nor reads their key. A serve.py the tests start gets the same home from env()."""
import atexit
import os
import shutil
import tempfile
from pathlib import Path
from unittest import mock

import customize

def real_key():
    """The person's own notes key, as (exists, modified time): no test may make or change it."""
    try:
        return True, (customize.data_folder() / 'notes.key').stat().st_mtime_ns
    except OSError:
        return False, None


REAL = real_key()
HOME = Path(tempfile.mkdtemp(prefix='cad-apprentice-home-')).resolve()
ENV = {'HOME': str(HOME), 'XDG_DATA_HOME': str(HOME / '.local' / 'share'),
       'LOCALAPPDATA': str(HOME / 'AppData' / 'Local'), 'USERPROFILE': str(HOME)}
with mock.patch.dict(os.environ, ENV):
    customize.KEY_FILE = (customize.data_folder() / 'notes.key',)
atexit.register(shutil.rmtree, HOME, True)


def tearDownModule():
    """Imported by each viewer test module, so unittest runs it after the module's tests: a serve.py
    started without env() would have made the person's own key."""
    assert real_key() == REAL, "a test made or changed the person's own notes key"


def env():
    """os.environ for a serve.py a test starts: its notes key is the tests' one."""
    return {**os.environ, **ENV}


def sign(path):
    """Marks a note a test wrote by hand as made here, the way customize.finish_note does."""
    import json
    path = Path(path)
    note = json.loads(path.read_text(encoding='utf-8'))
    text = customize.signed_text(path.parent, path.stem, note)
    assert text, "%s can't be marked: its picture isn't its own plain file beside it" % path
    note[customize.MARK] = customize.mark(customize.note_key(make=True), text)
    path.write_text(customize.note_text(note), encoding='utf-8')   # as the viewer writes it
    return path
