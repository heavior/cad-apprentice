"""What the skills remember between sessions, in one file:
~/Library/Application Support/cad-apprentice/preferences.json, a JSON object such as

  {
    "cad": "openscad",
    "slicer": "/Applications/OrcaSlicer.app"
  }

Only tools/cad.py and 3dprinting/slicer.py use it, through get() and put(). A write keeps every key
it doesn't know, goes to a .tmp file first and then replaces the file, so a crash never leaves half
a file. A file that isn't a JSON object counts as empty when read, and is never written over: the
person fixes or deletes it. Plain Python, standard library only.
"""
import json, os, shlex, sys

DATA = os.path.expanduser('~/Library/Application Support/cad-apprentice')
FILE = os.path.join(DATA, 'preferences.json')


class Broken(Exception):
    """The file is there but can't be read as a JSON object."""


def load():
    """(values, problem): the saved values, and why the file was not read, or None.
    A missing file is no problem: nothing is saved yet."""
    try:
        with open(FILE, encoding='utf-8') as f:
            text = f.read()
    except FileNotFoundError:
        return {}, None
    except OSError as e:
        return {}, "can't read %s (%s)" % (FILE, e.strerror or e)
    try:
        values = json.loads(text)
    except ValueError as e:
        return {}, '%s is not valid JSON (%s); fix or delete it' % (FILE, e)
    if not isinstance(values, dict):
        return {}, '%s holds no JSON object; fix or delete it' % FILE
    return values, None


def get(key):
    """The saved value, or None."""
    return load()[0].get(key)


def put(key, value):
    """Save one value and keep the rest. Raises Broken when the file can't be read (it is left as it
    is), or OSError when it can't be written, as under a sandbox."""
    values, problem = load()
    if problem:
        raise Broken(problem)
    values[key] = value
    os.makedirs(os.path.dirname(FILE), exist_ok=True)
    tmp = FILE + '.tmp'
    try:
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(values, f, indent=2, ensure_ascii=False)
            f.write('\n')
        os.replace(tmp, FILE)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def save_or_explain(key, value, command):
    """put(), or the lines that say why it wasn't saved and exit 1. COMMAND is the list that saves it
    again; it is printed for the person to run in Terminal, where the sandbox doesn't apply."""
    try:
        put(key, value)
    except Broken as e:
        print('not saved: %s' % e)
        sys.exit(1)
    except OSError as e:
        print('not saved: %s (%s)' % (e.strerror or e, getattr(e, 'filename', None) or FILE))
        print('to keep it, run this in Terminal, or approve it outside the sandbox: %s' % shlex.join(command))
        sys.exit(1)
