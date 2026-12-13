"""What the skills remember between sessions, in one file:
~/Library/Application Support/cad-apprentice/preferences.json, a JSON object such as

  {
    "cad": "openscad",
    "slicer": "/Applications/OrcaSlicer.app"
  }

Only tools/cad.py and 3dprinting/slicer.py use it, through load() and save_or_explain(). A write keeps every key
it doesn't know, goes to a .tmp file first and then replaces the file, so a crash never leaves half
a file. A file that isn't a JSON object counts as empty when read, and is never written over: the
person fixes or deletes it. Plain Python, standard library only.
"""
import json, os, shlex, sys, tempfile

DATA = os.path.expanduser('~/Library/Application Support/cad-apprentice')
FILE = os.path.join(DATA, 'preferences.json')


CANT_READ = "can't read "  # how load() starts a problem that isn't the file's fault, as under an agent's command limits


class Broken(Exception):
    """The file is there but can't be read as a JSON object."""


def read():
    """The saved values. Raises Broken when the file isn't a JSON object in UTF-8, or OSError when it
    can't be read, as under an agent's command limits. A missing file is nothing saved yet."""
    try:
        with open(FILE, encoding='utf-8-sig') as f:  # -sig: a file saved with a BOM still reads
            text = f.read()
    except FileNotFoundError:
        return {}
    except UnicodeDecodeError:
        raise Broken('%s is not UTF-8 text; fix or delete it' % FILE)
    try:
        values = json.loads(text)
    except ValueError as e:
        raise Broken('%s is not valid JSON (%s); fix or delete it' % (FILE, e))
    if not isinstance(values, dict):
        raise Broken('%s holds no JSON object; fix or delete it' % FILE)
    return values


def load():
    """(values, problem): the saved values, and why the file was not read, or None."""
    try:
        return read(), None
    except Broken as e:
        return {}, str(e)
    except OSError as e:
        return {}, CANT_READ + "%s (%s)" % (FILE, e.strerror or e)


def get(key):
    """The saved value, or None."""
    return load()[0].get(key)


def private(folder):
    """Takes the kit's data folder away from other users; the user's own rights stay as they are.
    Skipped where that fails (and Windows ignores it: the folder is in the user's own profile there)."""
    try:
        os.chmod(folder, os.stat(folder).st_mode & 0o700)
    except OSError:
        pass


def put(key, value):
    """Save one value and keep the rest. Raises Broken when the file isn't a JSON object (it is left
    as it is), or OSError when it can't be read or written, as under an agent's command limits."""
    values = read()
    values[key] = value
    os.makedirs(os.path.dirname(FILE), exist_ok=True)
    private(os.path.dirname(FILE))
    # A temp file of its own beside the real one, so two saves at once can't write into each other.
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(FILE), prefix='.preferences-', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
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
    again; it is printed for the person to run in Terminal, where the agent's command limits don't apply."""
    try:
        put(key, value)
    except Broken as e:
        print('not saved: %s' % e)
        sys.exit(1)
    except OSError as e:
        print('not saved: %s (%s)' % (e.strerror or e, getattr(e, 'filename', None) or FILE))
        print('to keep it, run this in Terminal, or let your agent run it with your OK: %s' % shlex.join(command))
        sys.exit(1)
