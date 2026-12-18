"""The parameter reader: every parameter of a .scad design, with its value, range and tab.

- Favorites are the visible Customizer tabs. They come from OpenSCAD's own Customizer export
  (-o x.param), so they are read the way MakerWorld and Thingiverse read them.
- The rest sit in the /* [Hidden] */ tab, with the range in a comment of our own: `// range 1:0.5:4`
  (rule SCAD-3). OpenSCAD's export leaves Hidden out, so those are read from the text.
- The kit's own names (part, parts, colors, pieces, $color_only, $part_only) are never parameters.

Usage: scad_params.py design.scad           prints one JSON line per parameter
"""
import hashlib, json, os, re, sys, tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scad

TAB = re.compile(r'^\s*/\*\s*\[([^\]]*)\]\s*\*/\s*$')
HEAD = re.compile(r'^\s*(\$?[A-Za-z_][A-Za-z0-9_]*)\s*=(?!=)\s*(.*)$')
RANGE = re.compile(r'\brange\s+(-?[0-9.]+)\s*:\s*(-?[0-9.]+)\s*:\s*(-?[0-9.]+)')
INCLUDE = re.compile(r'^\s*include\s*<([^>]+)>')


TEXT_MAX = 8 << 20     # bytes: an included file past this isn't read


def read_utf8(path):
    """A file's text, or OSError saying it isn't UTF-8 (in place of a UnicodeDecodeError's codec words)."""
    try:
        return Path(path).read_text(encoding='utf8')
    except UnicodeDecodeError:
        raise OSError(scad.NOT_UTF8 % path)


def own_includes(path, text=None):
    """[(line, file)] for each `include <x>` of the file that names a file of the design's own, found
    beside the file (a fit scene that pulls in the part, say). A library (BOSL2 and the like, found on
    OpenSCAD's library path) isn't one: its values are never the person's to set. text: the file's
    text as the run read it, when given."""
    out = []
    if text is None:
        if Path(path).stat().st_size > TEXT_MAX:
            return out
        text = read_utf8(path)
    import scad_lint            # here, not at the top: scad_lint imports this file
    # Comments blanked out (line numbers kept): an include in a /* */ opened mid-line is no include.
    for n, line in enumerate(scad_lint.no_comments(text).splitlines(), 1):
        m = INCLUDE.match(line)
        if m:
            f = (Path(path).parent / m.group(1)).resolve()
            if f.is_file():
                out.append((n, f))
    return out


def project_top(path, top=None):
    """The folder a design's included files must be in: top (the project) when given, else the folder
    this runs in when the design is inside it (the viewer runs its worker in the project), else the
    design's own folder. Save writes into included files, and a design from elsewhere could include
    one of the person's files by an absolute path or ../; a scene in fit/ that includes ../part.scad
    is still the project's own."""
    if top is not None:
        return Path(top).resolve()
    path, here = Path(path).resolve(), Path.cwd().resolve()
    return here if path.is_relative_to(here) else path.parent


def includes(path, text=None, top=None):
    """Every file of the design's own that path includes, nested ones too, each once, inside the
    project (project_top). text: path's own text, when given."""
    seen, out = {Path(path).resolve()}, []
    top = project_top(path, top)
    def walk(f, text=None):
        for _, g in own_includes(f, text):
            if g not in seen and g.is_relative_to(top):
                seen.add(g)
                out.append(g)
                walk(g)
    walk(path, text)
    return out


def read_all(path, _seen=None, text=None, top=None):
    """read(), with the parameters of the files of the design's own that it includes, each in its
    place: a scene that includes the part shows the part's parameters too. OpenSCAD's own Customizer
    leaves an included file's out. Each has 'file', the file it's set in. A name set again after the
    include (or twice) keeps only the last one, the value OpenSCAD uses. text: path's own text, when
    given (its includes are read from their files); 'file' still names path."""
    path = Path(path).resolve()
    top = project_top(path, top)        # as includes(): only the project's own files
    seen = _seen if _seen is not None else set()
    seen.add(path)
    own = read(path, text)
    for p in own:
        p['file'] = str(path)
    merged, incs = [], [i for i in own_includes(path, text) if i[1].is_relative_to(top)]
    for p in own:
        while incs and incs[0][0] < p['line']:
            f = incs.pop(0)[1]
            if f not in seen:
                merged += read_all(f, seen, top=top)
        merged.append(p)
    for _, f in incs:
        if f not in seen:
            merged += read_all(f, seen, top=top)
    last = {p['name']: i for i, p in enumerate(merged)}
    return [p for i, p in enumerate(merged) if last[p['name']] == i]


def top_level(text):
    """Every top-level assignment, in order, as dicts: name, expr, comment, line, tab, before_module,
    caption (the comment line above it). Skips anything inside braces, block comments and strings.
    An assignment may run over several lines (a list written one row per line)."""
    out, tab, depth, in_block, caption, seen_module, pending = [], None, 0, False, None, False, None
    for no, line in enumerate(text.splitlines(), 1):
        if pending is not None:
            code, com = _split(line)
            pending['code'].append(code)
            if com is not None:
                pending['comment'] = com
            joined = ' '.join(pending['code']).strip()
            if joined.endswith(';') and _balance(joined) == 0:
                out.append(dict(name=pending['name'], expr=joined[:-1].strip(), comment=pending['comment'].strip(),
                                line=pending['line'], tab=tab, before_module=not seen_module,
                                caption=pending['caption']))
                pending = None
            continue
        if depth == 0 and not in_block:
            m = TAB.match(line)
            if m:
                tab = m.group(1).strip()
                caption = None
                continue
            code, com = _split(line)
            m = HEAD.match(code)
            if m:
                rest = m.group(2).strip()
                if rest.endswith(';') and _balance(rest) == 0:
                    out.append(dict(name=m.group(1), expr=rest[:-1].strip(), comment=(com or '').strip(),
                                    line=no, tab=tab, before_module=not seen_module, caption=caption))
                else:
                    pending = dict(name=m.group(1), code=[rest], comment=com or '', line=no, caption=caption)
                caption = None
                continue
            s = line.strip()
            if s.startswith('//'):
                caption = s[2:].strip()
                continue
            if re.match(r'^\s*(module|function)\b', line):
                seen_module = True
            caption = None
        depth, in_block = _scan(line, depth, in_block)
    return out


def _split(line):
    # (code, comment) of one line: the comment is the text after a // that isn't inside a string, or None.
    q = None
    i = 0
    while i < len(line):
        c = line[i]
        if q:
            if c == '\\':
                i += 2
                continue
            if c == q:
                q = None
        elif c == '"':
            q = c
        elif line.startswith('//', i):
            return line[:i], line[i + 2:]
        i += 1
    return line, None


def _balance(code):
    # Open ( [ { minus closed ones, outside strings.
    n, q, i = 0, None, 0
    while i < len(code):
        c = code[i]
        if q:
            if c == '\\':
                i += 2
                continue
            if c == q:
                q = None
        elif c == '"':
            q = c
        elif c in '([{':
            n += 1
        elif c in ')]}':
            n -= 1
        i += 1
    return n


def _scan(line, depth, in_block):
    # Moves the brace depth over one line, skipping strings and comments.
    i, n, q = 0, len(line), None
    while i < n:
        c = line[i]
        if in_block:
            if line.startswith('*/', i):
                in_block = False
                i += 2
                continue
        elif q:
            if c == '\\':
                i += 2
                continue
            if c == q:
                q = None
        elif line.startswith('//', i):
            break
        elif line.startswith('/*', i):
            in_block = True
            i += 2
            continue
        elif c == '"':
            q = c
        elif c in '{[(':
            depth += 1 if c == '{' else 0
        elif c == '}':
            depth -= 1
        i += 1
    return depth, in_block


def literal(expr):
    # The value of a plain literal (number, string, bool, list of those), or raise ValueError.
    return scad.parse_value(expr)


NO_PART = '__kit_params__'   # a part no design has: OpenSCAD reads the parameters and builds nothing
_seen = {}                    # (path, size, mtime) or (path, text's sha1) -> the parameters, so one run reads each once


def customizer(path, text=None):
    """OpenSCAD's own Customizer export: the favorites, as it sees them.
    The parameters come from the file's text, so the read sets part to a name no design has and
    nothing is built: in a test, 0.2 s instead of 10.6 s for a clip built with BOSL2's region
    functions. A design that stops on an unknown part (an assert) is read the slow way.
    text: the design's text, read through stdin from path's folder in place of the file."""
    if text is None:
        st = os.stat(path)
        key = (os.path.abspath(path), st.st_size, st.st_mtime_ns)
    else:
        key = (os.path.abspath(path), hashlib.sha1(text.encode('utf8')).hexdigest())
    if key in _seen:
        return dict(_seen[key])
    fd, out = tempfile.mkstemp(suffix='.param', prefix='scad-')
    os.close(fd)
    try:
        r = scad.run(path, out, defines=[('part', NO_PART)], text=text)
        if not r.out:
            r = scad.run(path, out, text=text)
        if not r.out:
            why = r.why()
            if 'was assigned on line' in why:   # OpenSCAD's own words for a name set twice in one scope
                raise SystemExit('a name is set twice in one scope, so the first value is lost (rule SCAD-2): %s' % why)
            raise SystemExit('could not read the Customizer section of %s: %s' % (path, why))
        found = {p['name']: p for p in json.loads(Path(out).read_text(encoding='utf8')).get('parameters', [])}
        _seen[key] = found
        return dict(found)
    finally:
        if os.path.exists(out):
            os.remove(out)


def read(path, text=None):
    """All parameters of the design, in file order. Each is a dict:
    name, value, expr, tab, favorite, caption, line, low, high, step (None when no range),
    options (dropdown values or None), wall (tagged as a wall), problem (text or None).
    text: the design's text as the run read it, in place of the file's."""
    fav = customizer(path, text) if text is not None else None
    if text is None:
        text = read_utf8(path)
        fav = customizer(path)
    params = []
    for a in top_level(text):
        if a['name'] in scad.SELECTORS or a['name'].startswith('$'):
            continue
        p = dict(name=a['name'], expr=a['expr'], tab=a['tab'], line=a['line'], caption=a['caption'],
                 favorite=False, value=None, low=None, high=None, step=None, options=None,
                 problem=None, comment=a['comment'])
        try:
            p['value'] = literal(a['expr'])
        except ValueError:
            p['value'] = None
        hidden = (a['tab'] or '').lower() == 'hidden'
        if a['name'] in fav:
            f = fav[a['name']]
            p['favorite'] = True
            p['caption'] = f.get('caption') or a['caption']
            p['value'] = f.get('initial')
            if 'options' in f:
                p['options'] = [o['value'] for o in f['options']]
            elif 'min' in f and 'max' in f and isinstance(f.get('initial'), (int, float)):
                p['low'], p['high'] = float(f['min']), float(f['max'])
                p['step'] = float(f.get('step', 1))
        elif not hidden and a['tab'] is not None:
            # In a visible tab but OpenSCAD didn't list it: a formula, or after the first module.
            p['problem'] = ('is in tab "%s" but the Customizer leaves it out: %s'
                            % (a['tab'], 'it comes after the first module or function' if not a['before_module']
                               else 'a favorite must be a plain value, not a formula'))
        else:
            m = RANGE.search(a['comment'] or '')
            if m:
                try:
                    lo, st, hi = (float(x) for x in m.groups())
                    p['low'], p['high'], p['step'] = lo, hi, st
                except ValueError:
                    p['problem'] = '"%s": each of low:step:high must be a number' % m.group(0)
        if p['low'] is not None and isinstance(p['value'], (int, float)) and not isinstance(p['value'], bool):
            try:
                check(p)
            except Exception as e:
                p['problem'] = str(e)
        params.append(p)
    return params


def check(p):
    # Raises when the range can't be used (reuses the Fusion side's checks: low below high, whole steps,
    # the value on the range's grid).
    return scad.ranges.check(p['name'], repr(float(p['value'])), '', repr(p['low']), repr(p['high']), repr(p['step']))


def numeric(p):
    return isinstance(p['value'], (int, float)) and not isinstance(p['value'], bool)


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    for p in read(sys.argv[1]):
        print(json.dumps(p))
