"""Save in the viewer's Customizer: the person's values written into the design file as its new
defaults (viewer/README.md, Customize; rule D37 of the plan).

  OpenSCAD: the literal on the parameter's own line, `name = 150; // [133:1:781]` -> `name = 160; ...`
  Fusion:   the value in the build script's PARAMS row, `('name', '150 mm', ...)` -> `('name', '160 mm', ...)`

Only a plain value is written: a number (with its unit, in Fusion), true or false, text, or a list of
numbers, on one line, named once. Anything else (an expression, a value over several lines) is the
agent's to change; the row says why. The file is written whole under another name and renamed, so a
reader never sees half of it, and read again to check; a check that fails puts the old text back.
"""
import json, math, os, re, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'openscad' / 'tools'))

FUSION_EXPR = re.compile(r'^\s*(-?\d+(?:\.\d+)?)\s*([A-Za-z°]*)\s*$')


class SaveFailed(OSError):
    """The save went wrong and the old file is back. Its words are for the person."""


class Changed(Exception):
    """The design file changed since the person's dialog read it."""


def text_of(f):
    """The design file's text. OSError for one that isn't UTF-8 too: the viewer shows such a design
    (it reads it leniently), and Save must then say why it can't write it."""
    try:
        with open(f, encoding='utf-8', newline='') as h:
            return h.read()
    except UnicodeDecodeError:
        raise OSError("%s isn't UTF-8 text" % Path(f).name) from None


def whole(v):
    return int(v) if isinstance(v, float) and v.is_integer() else v


def number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def num_text(v):
    return str(v) if isinstance(v, int) else format(v, '.15g')


def scad_text(v):
    """A value as an OpenSCAD literal, or None when it isn't a plain one."""
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if number(v):
        return num_text(v)
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, list) and all(number(x) for x in v):
        return '[' + ', '.join(num_text(x) for x in v) + ']'
    return None


# ---- OpenSCAD

NOT_SET = "it's set inside the code, not in the list at the top"

def scad_places(text, names):
    """{name: (start, end, value) of its literal in text, or the reason it can't be written}."""
    import scad_params
    found = {}
    for a in scad_params.top_level(text):
        if a['name'] in names:
            found.setdefault(a['name'], []).append(a)
    lines = text.splitlines(keepends=True)
    starts = [0]
    for ln in lines:
        starts.append(starts[-1] + len(ln))
    out = {}
    for name in names:
        hits = found.get(name, [])
        if not hits:
            out[name] = NOT_SET
            continue
        if len(hits) > 1:
            out[name] = "it's set in two places in the file"
            continue
        a = hits[0]
        try:
            value = scad_params.literal(a['expr'])
        except ValueError:
            out[name] = "it's worked out from other parameters (%s)" % a['expr']
            continue
        line = lines[a['line'] - 1]
        m = re.match(r'\s*%s\s*=\s*' % re.escape(name), line)
        if not m or not line[m.end():].startswith(a['expr']) or not line[m.end() + len(a['expr']):].lstrip().startswith(';'):
            out[name] = 'its value runs over several lines'
            continue
        at = starts[a['line'] - 1] + m.end()
        out[name] = (at, at + len(a['expr']), whole(value))
    return out


# ---- Fusion

def fusion_places(text, names):
    """{name: (start, end, value, unit) of the value in its PARAMS row, or the reason it can't be written}."""
    out = {}
    for name in names:
        hits = list(re.finditer(r'''\(\s*(['"])%s\1\s*,\s*(['"])(.*?)\2''' % re.escape(name), text))
        if not hits:
            out[name] = "it's not in the build script's parameter list"
            continue
        if len(hits) > 1:
            out[name] = "it's in the build script's parameter list twice"
            continue
        m = hits[0]
        e = FUSION_EXPR.match(m.group(3))
        if not e:
            out[name] = "it's worked out from other parameters (%s)" % m.group(3)
            continue
        out[name] = (m.start(3), m.end(3), whole(float(e.group(1))), e.group(2))
    return out


def places(kind, text, names):
    return (scad_places if kind == 'openscad' else fusion_places)(text, names)


def owners(kind, f, names, top=None):
    """{name: the file that sets it}. For OpenSCAD a name the design doesn't set itself may be set in a
    file of its own that it includes (a fit scene that pulls in the part): Save writes it there."""
    out = {k: Path(f) for k in names}
    if kind != 'openscad':
        return out
    import scad_params
    left = [k for k, v in places(kind, text_of(f), list(names)).items() if isinstance(v, str)]
    # Every included file in order, a later one over an earlier: OpenSCAD uses the last value, so
    # when two included files set a name, Save writes the later one, the one that counts.
    for g in scad_params.includes(f, top=top):
        here = places(kind, text_of(g), left)
        for k in left:
            if here[k] != NOT_SET:
                out[k] = g
    return out


def by_file(kind, f, names, top=None):
    groups = {}
    for k, g in owners(kind, f, names, top).items():
        groups.setdefault(g, []).append(k)
    return groups


def file_values(kind, f, names, top=None):
    """{name: the file's value now, or None} and {name: why it can't be written}, for names."""
    p = {}
    for g, ks in by_file(kind, f, list(names), top).items():
        p.update(places(kind, text_of(g), ks))
    return ({k: (v[2] if isinstance(v, tuple) else None) for k, v in p.items()},
            {k: v for k, v in p.items() if isinstance(v, str)})


def new_text(kind, place, v):
    if kind == 'openscad':
        return scad_text(v)
    if not number(v):
        return None
    unit = place[3]
    return num_text(whole(v)) + (' ' + unit if unit else '')


def write(kind, f, values, expect=None, top=None):
    """Writes values {name: value} into the design file f, each into the file that sets it (rule:
    owners()). expect {name: the value the person saw in the file}: Changed when one differs now.
    Returns {name: why} for the values it couldn't write; the rest are written, all at once: when one
    file fails, the files already written are put back as they were."""
    groups = by_file(kind, f, list(values), top)
    now = file_values(kind, f, list(values), top)[0]
    for k, want in (expect or {}).items():
        if k in values and now.get(k) is not None and now[k] != want:
            raise Changed(k)
    skipped, done = {}, []
    try:
        for g, ks in groups.items():
            skipped.update(write_one(kind, g, {k: values[k] for k in ks}, done=done))
    except BaseException:
        for g, text in reversed(done):
            try:
                put(g, text)
            except OSError:
                pass
        raise
    return skipped


def write_one(kind, f, values, expect=None, done=None):
    """Writes values into f alone; done, a list, gets (f, its old text) once f is written."""
    f = Path(f)
    text = text_of(f)
    p = places(kind, text, list(values))
    for k, want in (expect or {}).items():
        now = p.get(k)
        if k in values and isinstance(now, tuple) and now[2] != want:   # one it can't write goes to the agent
            raise Changed(k)
    skipped, edits = {}, []
    for k, v in values.items():
        place = p[k]
        if isinstance(place, str):
            skipped[k] = place
            continue
        t = new_text(kind, place, v)
        if t is None:
            skipped[k] = "the panel can't write this kind of value"
            continue
        edits.append((place[0], place[1], t))
    if not edits:
        return skipped
    out = text
    for a, b, t in sorted(edits, reverse=True):
        out = out[:a] + t + out[b:]
    put(f, out)
    if done is not None:
        done.append((f, text))
    # Read it back: each written value must read as the one sent, and nothing else may move.
    check = places(kind, out, list(values))
    bad = [k for k in values if k not in skipped and
           (not isinstance(check.get(k), tuple) or check[k][2] != whole(values[k]))]
    if bad:
        put(f, text)
        raise SaveFailed('the file came out wrong, so the old one was restored (%s)' % ', '.join(bad))
    return skipped


def put(f, text):
    # The whole file under another name in the same folder, then renamed over it, mode kept.
    fd, tmp = tempfile.mkstemp(prefix='.' + f.name + '.', suffix='.part', dir=str(f.parent))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='') as h:
            h.write(text)
        try:
            os.chmod(tmp, os.stat(f).st_mode & 0o7777)
        except OSError:
            pass
        os.replace(tmp, f)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
