"""Checks a research folder and writes its page, for the research skill.

  python3 <kit>/tools/research_page.py <research folder>

Reads sources.md and spec.md (formats: skills/cad-apprentice-research/SKILL.md), reports what is
wrong (duplicate ids, unknown parts or sources, bad trust, missing files, an estimate trusted better
than 4), and writes index.html in the folder: one self-contained file, no scripts, no web requests,
pictures by relative path, ready to read and print. The viewer's server sends the same page at
/research with its script (build(folder, served=True)).

The page has an overview, then one block per part in spec.md's order: each reference photo beside
the model drawn from the same camera (renders/match/<photo>.png) or the reason there is none, with
the pose and the photo's check under the pair; the part's sketches and latest renders
(renders/<part id>-<view>.png, each with the time its file was written); what the sources say; and
the person's notes from ../notes/ with the agent's answers. Then what no source shows, and the
sources. A part's `does:` and `made:` show under its name (rule DESIGN-31), or that spec.md doesn't say yet. A
part's `confirmed: 2026-12-17` shows that it was confirmed, and says so when the model
changed since. The page is written even when there are problems. Exit 0 clean, 1 problems found, 2 a
file is missing. Plain Python, standard library only.
"""
import collections, datetime, hashlib, html, json, math, os, pathlib, re, stat, sys, unicodedata
import xml.etree.ElementTree as ET
from urllib.parse import quote, unquote

sys.dont_write_bytecode = True
IMAGES = ('.jpg', '.jpeg', '.png', '.gif', '.webp')     # what the server sends; an .svg is reported (svgs_in)


def _value(text):
    text = text.strip()
    if text.startswith('[') and text.endswith(']'):
        return [x.strip() for x in text[1:-1].split(',') if x.strip()]
    return text


def parse(text):
    """-> (header, sections). header: the `key: value` lines before the first entry or `## `.
    sections: {name: {'entries': [dict], 'lines': [str]}}; entries before any `## ` are under ''."""
    header, sections, cur, entry = {}, {'': {'entries': [], 'lines': []}}, '', None
    for raw in text.splitlines():
        if raw.startswith('## '):
            cur = raw[3:].strip()
            sections.setdefault(cur, {'entries': [], 'lines': []})
            entry = None
            continue
        m = re.match(r'- id:\s*(.*)$', raw)
        if m:
            entry = {'id': m.group(1).strip()}
            sections[cur]['entries'].append(entry)
            continue
        if raw.startswith('- '):
            entry = None
            sections[cur]['lines'].append(raw[2:].strip())
            continue
        m = re.match(r'(\s*)([A-Za-z_][\w-]*):\s*(.*)$', raw)
        if m and m.group(1) and entry is not None:
            entry[m.group(2)] = _value(m.group(3))
        elif m and not m.group(1) and cur == '' and entry is None:
            header[m.group(2)] = _value(m.group(3))
    return header, sections


def as_list(v):
    return v if isinstance(v, list) else ([v] if v else [])


def trust_of(v):
    try:
        n = int(v)
    except (TypeError, ValueError):
        return None
    return n if 1 <= n <= 5 else None


CAMERAS = 'cameras.json'


def photos_of(sources, spec):
    """The file names of the pictures the research uses: its sources' files and its parts' and features'
    refs and close-ups. cameras.json keeps one entry for each, by file name."""
    items = sources[1]['']['entries'] + [e for n in ('Parts', 'Features') for e in spec[1].get(n, {}).get('entries', [])]
    return sorted({os.path.basename(f) for x in items for k in ('files', 'refs', 'closeup') for f in as_list(x.get(k))
                   if f.lower().endswith(IMAGES)})


def load_cameras(folder):
    """cameras.json: {photo file name: entry}, {} when there is none. ValueError when it can't be read."""
    path = os.path.join(folder, CAMERAS)
    if not os.path.exists(path):
        return {}
    def number(s):
        x = float(s)
        if not math.isfinite(x):
            raise ValueError('%s: %s is too large for a number' % (path, s))
        return x

    def constant(s):
        raise ValueError('%s: %s is not a number JSON allows' % (path, s))
    with open(path, encoding='utf-8') as f:
        cams = json.load(f, parse_float=number, parse_constant=constant)
    if not isinstance(cams, dict) or not all(isinstance(v, dict) for v in cams.values()):
        raise ValueError('%s must be an object of photo file names, each an object such as '
                         '{"airframe": "A1", "by_eye": {"az": 90, "el": 3, "roll": 0}}' % path)
    return cams


def airframes(spec):
    """{id: (name, differs)} from spec.md's `## Airframes`, or None when it has none. differs is what the
    line says differs from the build: '' for none, 'paint' for the same airframe in other paint."""
    sec = spec[1].get('Airframes')
    if sec is None:
        return None
    out = {}
    for line in sec['lines']:
        m = re.match(r'\*\*(\S+)\s+(.*?)\*\*\s*(?:differs:\s*(.*))?$', line)
        if m:
            out[m.group(1)] = (m.group(2).rstrip('.'), (m.group(3) or '').strip())
    return out


def twin_name(name, own, taken):
    """Twins get "(2)", "(3)"..., skipping a label a sibling already has as its own name (as the viewer)."""
    label, k = name, 2
    while label in taken:
        label = '%s (%d)' % (name, k)
        if label in own:
            label = name
        k += 1
    taken.add(label)
    return label


def named_parts(parts):
    """The entries of a view.json parts list that are objects with a name: a view.json from elsewhere can
    hold anything."""
    return [p for p in parts if isinstance(p, dict) and isinstance(p.get('name'), str)] if isinstance(parts, list) else []


def view_paths(view):
    """Every group's and part's path in view.json, joined with " / " as the viewer names them."""
    out = set()

    def walk(parts, prefix):
        parts = named_parts(parts)
        own, taken = {p['name'] for p in parts}, set()
        for p in parts:
            path = '%s / %s' % (prefix, twin_name(p['name'], own, taken)) if prefix else twin_name(p['name'], own, taken)
            out.add(path)
            walk(p.get('children', []), path)

    walk(view.get('parts', []), '')
    return out


def camera_problems(sources, spec, folder):
    """cameras.json's problems: a picture with no entry, an entry missing what its method needs, a pose key, a
    model path or a slider view.json doesn't have, an airframe missing or not in spec.md's list."""
    try:
        cams = load_cameras(folder)
    except ValueError as e:
        return ['cameras.json: %s' % e]
    bad = []
    view = None
    path = os.path.join(folder, '..', 'view.json')
    if os.path.exists(path):
        try:
            with open(path, encoding='utf-8') as f:
                view = json.load(f)
        except (OSError, ValueError, RecursionError) as e:
            bad.append('view.json: %s' % e)
        if view is not None and not isinstance(view, dict):
            bad.append('view.json is not an object of parts and params, so the page doesn\'t read it')
            view = None
    params = (view or {}).get('params')
    params = set(params) if isinstance(params, dict) else set()
    frames = airframes(spec)
    for photo in photos_of(sources, spec):
        c = cams.get(photo)
        if c is None:
            bad.append('%s has no entry in cameras.json' % photo)
            continue
        m = c.get('method')
        if m == 'none' and not c.get('why'):
            bad.append('%s: method none needs why (what it shows instead of the model)' % photo)
        if m == 'drawing' and not c.get('view'):
            bad.append('%s: method drawing needs view (the drawing\'s view, such as side)' % photo)
        if m == 'nearest_view':
            bad.append('%s: method nearest_view is gone: a photo inside has its own camera (inside and by_eye)' % photo)
        pose = c.get('pose')
        if pose is not None and not isinstance(pose, dict):
            bad.append('%s: pose is an object of view.json\'s params and their values, such as {"canopy_angle": 30}'
                       % photo)
        elif view is not None:
            for k in pose or {}:
                if k not in params:
                    bad.append('%s: pose %s is not one of view.json\'s params' % (photo, k))
        if frames is not None:
            if c.get('airframe') is not None and not isinstance(c['airframe'], str):
                bad.append('%s: airframe must be one id, such as "A1"' % photo)
            elif not c.get('airframe'):
                if m != 'none':                                 # an artist's render is no airframe
                    bad.append('%s has no airframe (one of spec.md\'s ## Airframes: %s)' % (photo, ', '.join(frames)))
            elif c['airframe'] not in frames:
                bad.append('%s: airframe %s is not in spec.md\'s ## Airframes' % (photo, c['airframe']))
    if view is not None:
        paths = view_paths(view)
        for e in spec[1].get('Parts', {}).get('entries', []):
            for p in as_list(e.get('model')):
                if p not in paths:
                    bad.append('part %s: model %s is not a part or group in view.json' % (e['id'], p))
        for e in spec[1].get('Features', {}).get('entries', []):
            for s in as_list(e.get('slider')):
                if s not in params:
                    bad.append('feature %s: slider %s is not one of view.json\'s params' % (e['id'], s))
    return bad


def loose_pictures(folder, used):
    """Pictures put in references/ or at research/'s top that no source or part names: the page
    can't say whose they are, so each is a problem to fix, not a picture left off quietly."""
    out = []
    for sub in ('references', ''):
        d = os.path.join(folder, sub)
        if os.path.isdir(d) and not os.path.islink(d):
            out += [(sub + '/' if sub else '') + f for f in sorted(os.listdir(d))
                    if f.lower().endswith(IMAGES) and f not in used and plain(os.path.join(d, f))]
    return out


def svgs_in(folder):
    """The .svg pictures in research/'s picture folders: the page can't show them (the server sends
    no SVG, which could carry a script), so each is a problem to fix, not a picture left off."""
    out = []
    for sub in ('references', 'renders', 'figures'):
        top = os.path.join(folder, sub)
        if os.path.isdir(top) and not os.path.islink(top):
            for d, dirs, files in os.walk(top):
                dirs[:] = [x for x in dirs if not os.path.islink(os.path.join(d, x))]
                out += sorted(os.path.relpath(os.path.join(d, f), folder).replace(os.sep, '/')
                              for f in files if f.lower().endswith('.svg'))
    return out


def problems_in(sources, spec, folder):
    """A list of plain-English problems."""
    bad = []
    src = sources[1]['']['entries']
    parts = spec[1].get('Parts', {}).get('entries', [])
    feats = spec[1].get('Features', {}).get('entries', [])
    sizes = spec[1].get('Sizes', {}).get('entries', [])
    seen = {}
    for kind, items in (('source', src), ('part', parts), ('feature', feats), ('size', sizes)):
        for e in items:
            if not e['id']:
                bad.append('a %s has no id' % kind)
            elif e['id'] in seen:
                bad.append('duplicate id %s' % e['id'])
            seen[e['id']] = kind
            if e['id'] in PAGE_IDS or e['id'].startswith(PAGE_ID_STARTS):
                bad.append('%s id %s is one the research page uses itself: give it another' % (kind, e['id']))
    for e in src:
        if not e.get('link'):
            bad.append('source %s has no link' % e['id'])
        elif not isinstance(e['link'], str):
            bad.append('source %s: link is one address, not a list' % e['id'])
        if not e.get('trust'):
            bad.append('source %s has no trust' % e['id'])
        elif trust_of(e['trust']) is None:
            bad.append('source %s: trust %r is not 1 to 5' % (e['id'], e['trust']))
    for e in feats:
        if not isinstance(e.get('part', ''), str):
            bad.append('feature %s: part is one part id, not a list' % e['id'])
        elif e.get('part') not in {p['id'] for p in parts}:
            bad.append('feature %s: part %r is not a known part' % (e['id'], e.get('part', '')))
    source_ids = {e['id'] for e in src}
    for e in sizes:
        if not isinstance(e.get('from', ''), str):
            bad.append('size %s: from is one source id or estimate, not a list' % e['id'])
        elif e.get('from') != 'estimate' and e.get('from') not in source_ids:
            bad.append('size %s: from %r is neither a source nor estimate' % (e['id'], e.get('from', '')))
        t = trust_of(e.get('trust'))
        if t is None:
            bad.append('size %s: trust %r is not 1 to 5' % (e['id'], e.get('trust', '')))
        elif e.get('from') == 'estimate' and t < 4:
            bad.append('size %s: an estimate cannot have trust better than 4 (has %d)' % (e['id'], t))
    for kind, items, keys in (('source', src, ('files',)), ('part', parts, ('refs', 'closeup')),
                              ('feature', feats, ('refs',))):
        for e in items:
            for k in keys:
                for f in as_list(e.get(k)):
                    if not os.path.isfile(os.path.join(folder, f)):
                        bad.append('%s %s: %s %s does not exist' % (kind, e['id'], k, f))
                    elif f.lower().endswith(IMAGES) and os.path.dirname(f.replace(os.sep, '/')) != 'references':
                        bad.append('%s %s: %s %s: keep pictures in references/ itself, not in another folder; '
                                   'their lines and camera are found by file name' % (kind, e['id'], k, f))
    return bad + camera_problems(sources, spec, folder)


_EDGES_HASH = {}


# The research page's own element ids (here, in viewer/research.js and viewer/photo2d.js): a part, feature,
# source or size id is an element id on the page too, so none may be one of these.
PAGE_IDS = {'docs', 'filebar', 'gaps', 'loose', 'model-notes', 'overview', 'research-data', 'served', 'sketches', 'sources', 'toc',
            'top', 'wrap', 'printbtn', 'go3d', 'toast', 'unseen', 'big', 'v2d', 'ask'}
PAGE_ID_STARTS = ('more-', 'see-', 'unseen-')


def trace_stamp(root, edges):
    """What a fit's counts rest on, as a short hash: the edges file (its chains, crop and scale), and in the
    lines file each line's fields but those fit and mark write (a confidence, a why, a name or a held-in
    change no count; whether each is given still counts), a false line's d, and the skip groups.
    tools/curves.py fit writes it on the lines file as data-stamp; a stamp that no longer matches means
    the file or the edges changed since. None when the edges can't be read."""
    try:
        st = os.stat(edges)
        key = (edges, st.st_mtime_ns, st.st_size)
        if key not in _EDGES_HASH:
            with open(edges, 'rb') as f:
                _EDGES_HASH[key] = hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None
    h = hashlib.sha256(_EDGES_HASH[key].encode())
    for el in root.iter():
        tag = el.tag.rsplit('}', 1)[-1] if isinstance(el.tag, str) else ''
        if tag == 'path':
            false = el.get('data-status') == 'false'
            keep = sorted((k, v) for k, v in el.attrib.items() if k not in STAMP_FREE)
            keep += [('false', false), ('d', el.get('d', '') if false else ''),
                     ('confidence', el.get('data-confidence') is not None),
                     ('why', bool((el.get('data-why') or '').strip()))]
        elif tag == 'g' and el.get('data-skip') is not None:
            keep = [('skip', el.get('data-skip')), ('why', bool((el.get('data-why') or '').strip()))]
        else:
            continue
        h.update(json.dumps([tag, keep]).encode())
    return h.hexdigest()[:16]


STAMP_FREE = ('d', 'data-support', 'data-miss', 'data-mirror', 'data-status', 'data-held', 'data-confidence',
              'data-why', 'data-name', 'fill', 'stroke', 'stroke-width', 'vector-effect', 'stroke-dasharray')


def lines_fitted(folder, photo):
    """True when lines/<photo>.svg and its edges are as they were when tools/curves.py fit last ran."""
    st = os.path.splitext(os.path.basename(photo))[0]
    try:
        root = ET.parse(os.path.join(folder, 'lines', st + '.svg')).getroot()
    except (OSError, ET.ParseError):
        return False
    stamp = root.get('data-stamp')
    return bool(stamp) and stamp == trace_stamp(root, os.path.join(folder, 'trace', 'edges_%s.json' % st))


HEDGED = re.compile(r'\bor\b|\?', re.I)
PIECE = re.compile(r'[\s,(-]*\b(?:piece|part|segment|bit)\s*\d+\)?\s*$|[\s,(-]*\d+\)?\s*$', re.I)


def look_again(root):
    """Signs that a picture's lines were copied off its edges, not read from the object (rule DESIGN-33):
    many lines with one name, names that hedge, every line with one confidence. Each is a question for the
    agent, not a verdict: fix the lines, or say on the <svg> in data-looked why they stand. -> [note]."""
    lines = [p for p in root.iter() if isinstance(p.tag, str) and p.tag.rsplit('}', 1)[-1] == 'path'
             and p.get('data-status') != 'false']
    notes = []
    names = collections.Counter((PIECE.sub('', (p.get('data-name') or '').strip().lower()), p.get('data-side'))
                                for p in lines if (p.get('data-name') or '').strip())
    alike = {k: n for k, n in names.items() if n >= 3}
    if alike:
        (name, _), n = max(alike.items(), key=lambda kv: kv[1])
        notes.append('%d lines share %d name%s (%d are "%s"): name each for the edge it is on its part'
                     % (sum(alike.values()), len(alike), '' if len(alike) == 1 else 's', n, name))
    hedged = sum(1 for p in lines if HEDGED.search(p.get('data-name') or ''))
    if hedged >= 3 and hedged >= 0.2 * len(lines):
        notes.append('%d of %d names hedge ("this or that"): name what it most likely is, the doubt goes in its '
                     'confidence' % (hedged, len(lines)))
    confs = collections.Counter((p.get('data-confidence') or '').strip() for p in lines)
    confs.pop('', None)
    if len(lines) >= 10 and confs:
        value, n = confs.most_common(1)[0]
        if n >= 0.8 * len(lines):
            notes.append('%d of %d lines have confidence %s: weigh each line on its own' % (n, len(lines), value))
    return notes


def trace_state(folder, photo):
    """How far a picture's tracing is (rule DESIGN-33), from the files tools/curves.py writes: {'done', 'line',
    'long', 'traced', 'skipped', 'left'}. Done when lines/<photo>.svg and its edges are as they were when fit
    last ran (its data-stamp), fit refused nothing, every long edge is traced or skipped, and any sign that
    the lines were copied, not read (look_again), is fixed or answered in data-looked.
    tools/curves.py check prints the same."""
    st = os.path.splitext(os.path.basename(photo))[0]
    edges = os.path.join(folder, 'trace', 'edges_%s.json' % st)
    svg = os.path.join(folder, 'lines', st + '.svg')
    out = {'done': False, 'long': None, 'traced': None, 'skipped': None, 'left': None}
    if not plain(edges):
        return dict(out, line='no edges yet: curves.py edges')
    if not plain(svg):
        return dict(out, line='no lines yet: lines/%s.svg' % st)
    try:
        root = ET.parse(svg).getroot()
    except (OSError, ET.ParseError) as e:
        return dict(out, line='lines/%s.svg can\'t be read: %s' % (st, e))
    try:
        n, traced, skipped = (int(root.get(k)) for k in ('data-long', 'data-traced', 'data-skipped'))
    except (TypeError, ValueError):
        return dict(out, line='not fitted with this kit\'s fit yet: curves.py fit')
    left = (root.get('data-left') or '').split()
    out.update(long=n, traced=traced, skipped=skipped, left=left)
    if not root.get('data-stamp') or root.get('data-stamp') != trace_stamp(root, edges):
        return dict(out, line='changed since it was fitted: curves.py fit')
    refused = root.get('data-refused')
    if refused:
        return dict(out, line='fit refused %s: curves.py fit says why' % refused)
    crop = root.get('data-crop')
    counts = '%d long edges: %d traced, %d skipped%s' % (
        n, traced, skipped, ' (edges found in %s only, not the whole picture)' % crop if crop else '')
    if left:
        return dict(out, line='%s, %d neither: %s' % (counts, len(left), ' '.join(left)))
    notes, looked = look_again(root), (root.get('data-looked') or '').strip()
    if notes and not looked:
        return dict(out, line='%s, but look again: %s. Fix the lines, or say why they stand in data-looked on '
                    'the <svg>' % (counts, '; '.join(notes)))
    return dict(out, done=True, line='done, %s%s' % (counts, ' (looked again: %s)' % looked if notes else ''))


def tracing_of(folder, sources, spec):
    """[(picture, trace_state)] for each picture the research uses, the list tools/curves.py check prints and
    the page's "Pictures traced" table. A picture with another's name but for the extension isn't done:
    the two would share one lines file."""
    named = [f for x in sources[1]['']['entries'] + [e for n in ('Parts', 'Features')
                                                    for e in spec[1].get(n, {}).get('entries', [])]
             for k in ('files', 'refs', 'closeup') for f in as_list(x.get(k)) if f.lower().endswith(IMAGES)]
    clashed = {stem_key(f) for c in stem_clashes(folder, sorted(set(named))) for f in c}
    out = []
    for f in photos_of(sources, spec):
        t = trace_state(folder, f)
        if stem_key(f) in clashed:
            t = dict(t, done=False, line='another picture has its name but for the extension: rename one')
        out.append((f, t))
    return out


# The viewer's look (viewer/index.html), copied: the file version can't load the viewer's files (D2).
CSS = ''':root{--ink:#2b3138;--soft:#6b747d;--line:#d5dade;--accent:#1971c2;--bg:#f4f6f8}
*{box-sizing:border-box}html,body{margin:0;font:13px/1.4 system-ui,-apple-system,sans-serif;color:var(--ink);background:var(--bg)}
a{color:var(--accent)}code{font:12px ui-monospace,SFMono-Regular,Menlo,monospace;background:#eef1f4;padding:0 4px;border-radius:3px}
.chip{font-size:12px;padding:1px 8px;border-radius:10px;background:#e9ecef;color:var(--soft);white-space:nowrap}
.chip.warn{background:#fff3bf;color:#8a5a00}.chip.bad{background:#ffe3e3;color:#c92a2a}.chip.ok{background:#d3f9d8;color:#2b8a3e}
.card{background:#fff;border:1px solid var(--line);border-radius:8px;box-shadow:0 1px 4px rgba(0,0,0,.06)}
#top{position:sticky;top:0;z-index:5;display:flex;align-items:center;gap:12px;padding:8px 14px;background:#fff;border-bottom:1px solid var(--line)}
#top .ttl{min-width:0}#top h1{font-size:15px;margin:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#top .sub{color:var(--soft);white-space:nowrap}.grow{flex:1}
#filebar{background:#fff4e6;border-bottom:1px solid #f08c00;padding:8px 14px}
#wrap{display:grid;grid-template-columns:250px minmax(0,1fr);gap:16px;max-width:1400px;margin:0 auto;padding:14px}
#toc{position:sticky;top:62px;align-self:start;padding:6px 8px;max-height:calc(100vh - 80px);overflow:auto}
.row{display:flex;align-items:center;gap:6px;padding:3px 4px;border-radius:5px;white-space:nowrap;text-decoration:none;color:var(--ink)}
.row:hover{background:#f1f3f5}.row .name{overflow:hidden;text-overflow:ellipsis;flex:1}
.row .id{color:var(--soft);font-size:11px;width:26px;flex:none}
.row.sep{margin-top:6px;border-top:1px solid var(--line);border-radius:0;padding-top:7px}.row .blank{visibility:hidden}
.dot{width:9px;height:9px;border-radius:50%;background:#ced4da;flex:none;display:inline-block}.dot.ok{background:#2f9e44}.dot.warn{background:#f08c00}
.count{font-size:11px;font-weight:700;color:#8a5a00;background:#fff3bf;border-radius:8px;padding:0 6px}
main{min-width:0;display:flex;flex-direction:column;gap:16px}
.block{padding:14px 16px 16px;scroll-margin-top:64px}
.bhead{display:flex;align-items:flex-start;gap:10px;flex-wrap:wrap}
.bhead .pid{font-weight:700;color:var(--soft);font-size:13px;padding-top:3px}.bhead h2{font-size:17px;margin:0}
.bhead .desc{color:var(--soft);margin-top:2px}.bhead .acts{margin-left:auto;display:flex;gap:6px;flex-wrap:wrap;align-items:center}
.cols{display:grid;grid-template-columns:minmax(0,3fr) minmax(0,2fr);gap:16px;margin-top:12px}
h3{font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--soft);margin:0 0 6px;font-weight:700;display:flex;align-items:center;gap:6px}
.photos,.modelrow,.sketches{margin-top:12px}
.strip{display:grid;grid-template-columns:repeat(auto-fill,minmax(132px,1fr));gap:8px}.strip figure{margin:0}
.strip figcaption{color:var(--soft);font-size:12px;margin-top:2px}
.pic{display:block;position:relative;border-radius:6px;overflow:hidden;background:#e9ecef;aspect-ratio:3/2;cursor:zoom-in;border:1px solid var(--line)}
.pic img{width:100%;height:100%;object-fit:cover;display:block}
.pic.render{background:#fff}.pic.render img{object-fit:contain}.sketchpic{aspect-ratio:4/3;background:#fff}.sketchpic img{object-fit:contain}
.pairs{display:grid;grid-template-columns:repeat(auto-fill,minmax(290px,1fr));gap:10px}
.pp{min-width:0}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:2px;background:var(--line);border:1px solid var(--line);border-radius:6px;overflow:hidden}
.pair .pic{border:0;border-radius:0}.pair .pic.model{background:#fff}.pair .pic.model img{object-fit:contain}
.pair .pic.model .tag{background:rgba(255,255,255,.92);color:#1b2a4a;border:1px solid var(--line)}
.pp.three{grid-column:span 2}.pair.three{grid-template-columns:1fr 1fr 1fr}
.pair .pic.traced .tag{background:rgba(255,255,255,.92);color:#1b2a4a;border:1px solid var(--line)}
.pair .pic.traced .tag.stale,.pair .pic.model .tag.stale{white-space:normal;background:#fff3bf;color:#8a5a00;border-color:#f08c00}
.pair .pic.none{display:grid;place-items:center;background:#f8f9fa;color:var(--soft);font-size:12px;text-align:center;padding:8px;cursor:default}
.lines{font-size:12px;color:var(--soft);padding:4px 2px 0}.lines div{margin-top:1px}
.lines .ok{color:#2b8a3e}.lines .warn{color:#8a5a00}
.pic .tag{position:absolute;left:4px;bottom:4px;font-size:11px;font-weight:600;background:rgba(27,42,74,.82);color:#fff;padding:0 6px;border-radius:4px;display:flex;gap:5px;align-items:center;max-width:calc(100% - 8px);overflow:hidden;white-space:nowrap}
.pic .tag i{width:7px;height:7px;border-radius:50%;display:inline-block;flex:none}
.pic .marked{position:absolute;right:4px;top:4px;background:#ffd43b;color:#1b2a4a;font-size:11px;font-weight:700;padding:0 6px;border-radius:4px}
.t1,.t2{background:#2f9e44}.t3{background:#f08c00}.t4,.t5{background:#adb5bd}
.when{color:var(--soft);font-size:12px;font-weight:400;text-transform:none;letter-spacing:0}
.when.warn{color:#8a5a00}.sense{font-size:13px;color:#495057;margin:2px 0 8px;max-width:80ch}.sense div{margin-top:2px}.sense b{font-weight:600;color:var(--ink)}
p.when{margin:4px 0}
.feats{margin-top:14px;display:flex;flex-direction:column;gap:2px}
.feat{display:grid;grid-template-columns:34px minmax(0,1fr) auto;gap:4px 10px;padding:8px 6px;border-top:1px solid #eef1f4}
.feat .fid{color:var(--soft);font-weight:600}.feat b{font-weight:600}
.feat .says{grid-column:2/4;color:#495057;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;cursor:pointer}
.more{display:none}.feat .more:checked+.says{display:block}
.feat .meta{display:flex;gap:4px;align-items:flex-start;flex-wrap:wrap;justify-content:flex-end}
.feat .params{grid-column:2/4;display:flex;gap:4px;flex-wrap:wrap;align-items:center}
.kind-moving{background:#d0ebff;color:#1864ab}.kind-marking{background:#f3d9fa;color:#862e9c}.kind-texture,.kind-color{background:#fff0f6;color:#a61e4d}
.mini{display:flex;gap:4px;flex-wrap:wrap}.mini .pic{width:52px;aspect-ratio:auto;height:34px;border-radius:3px}
.pic.decal{background:#fff}.pic.decal img{object-fit:contain}
details.fold{margin-top:10px;border-top:1px solid #eef1f4;padding-top:8px}
details.fold summary{cursor:pointer;font-weight:600;color:var(--soft);list-style:none}
details.fold summary::before{content:'\\203a  ';display:inline-block;transition:transform .15s}details.fold[open] summary::before{transform:rotate(90deg)}
details.problems summary{color:#c92a2a}details.problems ul{max-height:240px;overflow:auto;margin:6px 0;padding-left:20px}
.notes{margin-top:12px;display:flex;flex-direction:column;gap:8px}
.note{display:grid;grid-template-columns:120px minmax(0,1fr);gap:10px;padding:8px;border:1px solid #ffe066;background:#fff9db;border-radius:8px}
.note.textonly{grid-template-columns:minmax(0,1fr)}
.note .pic{width:120px;aspect-ratio:auto;background:#fff}.note .pic img{height:auto}
.note .who{font-size:12px;color:var(--soft);display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.note p{margin:4px 0;white-space:pre-wrap;overflow-wrap:anywhere}
.reply{margin-top:6px;padding:6px 10px;border-left:3px solid var(--accent);background:#fff;border-radius:0 6px 6px 0;white-space:pre-wrap;overflow-wrap:anywhere}
.lead{font-size:14px;max-width:80ch;margin:8px 0 0}.intro{max-width:80ch}
.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px;margin-top:12px}
.tile{border:1px solid var(--line);border-radius:8px;padding:8px 10px}.tile .v{font-size:20px;font-weight:700}
.tile .k{color:var(--soft);font-size:12px;display:flex;gap:6px;align-items:center}.tile .k .dot{width:7px;height:7px}
.progress{display:flex;gap:3px;margin-top:12px}.progress span{flex:1;height:6px;border-radius:3px;background:#dee2e6}
.progress span.ok{background:#2f9e44}.progress span.warn{background:#f08c00}
table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:5px 8px;border-bottom:1px solid #eef1f4;vertical-align:top}
th{font-size:11px;text-transform:uppercase;letter-spacing:.05em;color:var(--soft)}.scroll{overflow-x:auto}
.gaps li{margin:4px 0}
.pick{display:none}.box{display:none;position:fixed;inset:0;background:rgba(0,0,0,.88);z-index:9;padding:20px;text-align:center;color:#eee}
.box:target,.pick:checked+.box{display:block}.box .shut{position:absolute;inset:0;cursor:zoom-out}
.box .x{position:absolute;z-index:1;top:10px;right:14px;width:40px;height:40px;line-height:38px;border-radius:50%;font-size:28px;color:#fff;background:rgba(255,255,255,.14);cursor:pointer}.box .x:hover{background:rgba(255,255,255,.3)}
.box img{max-width:96%;max-height:82vh;border:0}.box a{color:#9cf}.box p{position:relative}
@media (max-width:900px){#wrap{grid-template-columns:minmax(0,1fr);padding:10px}
#toc{position:sticky;top:50px;z-index:4;display:flex;gap:4px;overflow-x:auto;padding:4px;max-height:none}.block{scroll-margin-top:96px}
#toc .row.sep{display:none}#toc .row{border:1px solid var(--line);background:#fff}#toc .row .name{max-width:120px}
.cols,.pairs{grid-template-columns:minmax(0,1fr)}.pp.three{grid-column:auto}#top .sub{display:none}}
.po{display:none}
@page{size:A4;margin:12mm 12mm 14mm}
@media print{html,body{background:#fff;color:#111;font-size:10pt}*{-webkit-print-color-adjust:exact;print-color-adjust:exact}
#filebar,#top,#toc,.box,.pick,.more{display:none!important}
#wrap{display:block;max-width:none;margin:0;padding:0}main{display:block}a{color:inherit;text-decoration:none}
.card{border:0;box-shadow:none;border-radius:0}.block{padding:0;break-before:page}#overview{break-before:auto}#sources{break-before:auto;margin-top:14pt}
.po{display:block}.run{display:flex;justify-content:space-between;color:#868e96;font-size:8pt;border-bottom:.5pt solid #ced4da;padding-bottom:3pt;margin-bottom:10pt}
#overview .tiles,#overview .progress,#overview details{display:none}#overview h2{font-size:22pt}
.po table{margin-top:4pt}.k{font-size:8pt;font-weight:700;text-transform:uppercase;letter-spacing:.05em;color:#868e96;margin:12pt 0 3pt}
.pairs{grid-template-columns:1fr 1fr;gap:6pt}.pairs .pp:nth-child(n+7){display:none}.more-photos{font-size:8pt;color:#868e96;margin-top:4pt}
.pp,.feat,.note,.strip figure,tr,.real{break-inside:avoid}.pic{cursor:auto}
.feat .says{display:block;-webkit-line-clamp:unset;overflow:visible}.strip{grid-template-columns:repeat(4,1fr)}
.chip{border:.7pt solid currentColor}.real{margin-top:12pt}
.tick{display:inline-block;width:9pt;height:9pt;border:.8pt solid #495057;border-radius:2pt;vertical-align:-1pt;margin:0 4pt 0 10pt}.tick:first-of-type{margin-left:0}}
@media (max-width:520px){#top{flex-wrap:wrap;gap:6px 10px;position:static}#toc{top:0}.block{scroll-margin-top:44px}#top h1{flex:1 1 100%}
.bhead .acts{margin-left:0}.note{grid-template-columns:84px minmax(0,1fr)}.note .pic{width:84px}
.feat{grid-template-columns:30px minmax(0,1fr)}.feat .meta{grid-column:2;justify-content:flex-start}}'''


# What only the served page has (D2, D9, D10, D11): the controls research.js puts in, the notes badge,
# and the 2D viewer of photo2d.js, with Annotate's bar and stage as viewer/index.html styles them.
SERVED_CSS = '''button{font:inherit;color:inherit;cursor:pointer}[hidden]{display:none!important}
.primary{background:var(--accent);color:#fff;border:0;border-radius:6px;padding:6px 12px;font-weight:600}.primary:disabled{opacity:.5}
.plain{background:#fff;border:1px solid var(--line);border-radius:6px;padding:5px 10px}a.plain{color:var(--ink);text-decoration:none;white-space:nowrap}
.plain:hover{border-color:var(--accent);color:var(--accent)}.plain:disabled{opacity:.5;cursor:not-allowed}
.plain svg,.primary svg{width:15px;height:15px;vertical-align:-3px;margin-right:4px}
.chip.on{background:#d0ebff;color:#1864ab}
.seg{display:inline-flex;border:1px solid var(--line);border-radius:7px;padding:2px;background:#f1f3f5;flex:none}
.seg a{border-radius:5px;padding:3px 12px;font-weight:600;color:var(--soft);text-decoration:none}.seg a:hover{color:var(--ink)}
.seg a.on{background:#fff;color:var(--ink);box-shadow:0 1px 2px rgba(0,0,0,.12)}
.seg a.off,.seg a.off:hover{color:#b8bec5;cursor:default}
#wrap.alone{grid-template-columns:minmax(0,1fr);max-width:1100px}
#toc .filters{display:flex;gap:4px;flex-wrap:wrap;margin:4px 2px 6px}#toc .filters button{border:0}
.pic .pen{position:absolute;right:4px;top:4px;width:26px;height:26px;border-radius:6px;border:0;background:rgba(255,255,255,.92);display:none;place-items:center;padding:0;color:var(--ink)}
.pic:hover .pen,.pic .pen:focus-visible{display:grid}.pic .pen svg{width:16px;height:16px}.pic:hover .marked{display:none}
.compose{display:flex;gap:8px;margin-top:10px}
.compose textarea{flex:1;min-height:34px;height:34px;resize:vertical;font:inherit;border:1px solid var(--line);border-radius:6px;padding:7px 9px}
details.problems summary .plain{margin-left:8px;color:var(--ink);font-weight:400}
#unseen,#toast{position:fixed;left:50%;transform:translateX(-50%);z-index:25}
#unseen{bottom:12px;background:#fff9db;border-color:#f59f00;max-width:min(560px,calc(100% - 24px))}
#unseen-btn{font:inherit;color:var(--ink);background:none;border:0;padding:7px 14px;cursor:pointer}
#unseen-btn:focus-visible{outline:2px solid var(--accent);outline-offset:-2px;border-radius:8px}
#unseen.done{background:#ebfbee;border-color:#2f9e44}#unseen-pop{padding:0 14px 10px}#unseen-pop p{margin:0 0 6px}
#unseen-cmd{display:block;padding:6px 8px;background:#fff;border:1px solid var(--line);border-radius:4px;font-size:13px;overflow-wrap:anywhere;user-select:all}
#unseen-copy{margin-top:6px;font:inherit;padding:3px 12px;border:1px solid var(--line);border-radius:4px;background:#fff;cursor:pointer}
#toast{bottom:64px;padding:8px 14px;background:#ebfbee;border-color:#2f9e44}#toast.bad{background:#fff5f5;border-color:#e03131}
#ask{border:1px solid var(--line);border-radius:10px;padding:14px 18px 12px;box-shadow:0 10px 34px rgba(0,0,0,.22);color:var(--ink)}
#ask::backdrop{background:rgba(33,37,41,.35)}#ask p{margin:0 0 12px;font-weight:600}
.ask-foot{display:flex;justify-content:flex-end;gap:8px}.ask-foot button{min-height:34px}
#v2d{position:fixed;inset:0;z-index:20;display:flex;flex-direction:column;background:#e9ecef;--panel:rgba(255,255,255,.92)}
.v2bar{position:relative;z-index:2;outline:none}
.exit{display:flex;gap:8px;border-radius:10px;padding:3px;margin:-3px;transition:box-shadow .25s,background .25s}
.exit.glow{background:rgba(255,212,59,.35);box-shadow:0 0 0 2px #ffd43b,0 0 22px 6px rgba(255,212,59,.75);animation:glow .9s ease-in-out infinite alternate}
@keyframes glow{from{box-shadow:0 0 0 2px #ffd43b,0 0 10px 2px rgba(255,212,59,.5)}}
.amsg{position:absolute;top:calc(100% + 8px);right:12px;max-width:min(380px,calc(100% - 24px));padding:8px 12px;border-radius:8px;background:#1b2a4a;color:#fff;font-size:13px;line-height:1.35;box-shadow:0 6px 18px rgba(0,0,0,.3);pointer-events:none}
.amsg:empty{display:none}.amsg.lock{box-shadow:0 0 0 2px #ffd43b,0 6px 18px rgba(0,0,0,.3)}
.amsg.bad{color:#ffa8a8;box-shadow:0 0 0 2px #e03131,0 6px 18px rgba(0,0,0,.3)}
.abubble{position:fixed;z-index:30;max-width:260px;padding:8px 12px;border-radius:8px;background:#1b2a4a;color:#fff;font-size:13px;line-height:1.35;box-shadow:0 0 0 2px #ffd43b,0 6px 18px rgba(0,0,0,.3);pointer-events:none}
.abar{--ink:#fff;--soft:#b4c2da;--line:#34466b;color:var(--ink);background:#1b2a4a;border-bottom:1px solid #34466b;box-shadow:0 2px 10px rgba(0,0,0,.35);position:relative;z-index:1;padding:6px 12px;display:flex;flex-direction:column;gap:6px}
.arow{display:flex;align-items:center;gap:8px 14px;flex-wrap:wrap}
.group{display:flex;align-items:center;gap:3px;flex-wrap:wrap}
.tool{display:flex;align-items:center;gap:4px;border:1px solid transparent;background:none;border-radius:6px;padding:4px 8px}
.tool svg{width:18px;height:18px}.tool.on{border-color:#fff;background:#fff;color:#1b2a4a}.tool:hover:not(.on){background:rgba(255,255,255,.12)}
.abar .plain{background:none;color:#fff;border-color:#8a9bbb}.abar .plain:hover{background:rgba(255,255,255,.12)}.abar .primary{background:#339af0}
.color{width:22px;height:22px;border-radius:50%;border:2px solid #fff;box-shadow:0 0 0 1px var(--line);padding:0}.color.on{box-shadow:0 0 0 2px var(--ink)}
.color.custom{background:radial-gradient(circle,var(--picked,transparent) 52%,transparent 54%),conic-gradient(#e03131,#f08c00,#fab005,#2f9e44,#1098ad,#1971c2,#7048e8,#c2255c,#e03131)}
.abar input[type=color]{position:absolute;width:0;height:0;opacity:0;border:0;padding:0}
.width{width:30px;height:26px;border:1px solid transparent;background:none;border-radius:6px;display:grid;place-items:center}
.width span{display:block;width:18px;background:var(--ink);border-radius:4px}.width.on{border-color:#fff;background:#fff}.width.on span{background:#1b2a4a}
.abar .where{font-weight:600}.abar .where span{color:#b4c2da;font-weight:400}
.papers{display:flex;gap:2px;background:rgba(255,255,255,.08);border-radius:7px;padding:2px}
.papers button{border:0;background:none;color:#b4c2da;border-radius:5px;padding:3px 9px;font-weight:600}
.papers button.on{background:#fff;color:#1b2a4a}.papers button:disabled{opacity:.4;cursor:not-allowed}
.vlock{color:#ffd43b;font-size:12px}
#v2d.viewing .abar .group,#v2d.viewing .exit,#v2d.viewing .side .note,#v2d.viewing .side .savehint,#v2d:not(.viewing) .vclose{display:none}
.vtools{position:absolute;z-index:1;left:12px;bottom:12px;display:flex;flex-direction:column;gap:2px;padding:4px;background:var(--panel);border:1px solid var(--line);border-radius:8px;box-shadow:0 1px 4px rgba(0,0,0,.06)}
#v2d .vstage.filmed .vtools{bottom:82px}
.tb{display:flex;flex-direction:column;align-items:center;gap:2px;width:66px;padding:6px 2px 5px;border:0;border-radius:6px;background:none;font-size:11px;font-weight:600;font-family:inherit;line-height:1.2;color:var(--ink);cursor:pointer}
.tb svg{width:20px;height:20px;display:block}.tb:hover:not(.on){background:#f1f3f5}.tb.on{background:var(--accent);color:#fff}
.tb:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
.vbody{flex:1;display:flex;min-height:0}.vstage{flex:1;position:relative;overflow:hidden;min-width:0;background:#e9ecef}
#v2d .astage{position:absolute;inset:40px 60px;overflow:hidden;touch-action:none;background:#e9ecef;outline:none}
#v2d .vstage.filmed .astage{bottom:110px}
.paper{position:absolute;box-shadow:0 2px 14px rgba(0,0,0,.18)}#v2d .afit{display:none!important}
.paper canvas,.paper svg{position:absolute;inset:0;width:100%;height:100%;display:block}.paper svg{touch-action:none}
.atext{position:absolute;border:1px dashed var(--accent);background:rgba(255,255,255,.85);font-weight:600;font-family:Helvetica,Arial,sans-serif;padding:0;margin:-1px;line-height:1.15;outline:none;resize:none;overflow:hidden;white-space:pre-wrap;overflow-wrap:break-word;display:block;box-sizing:content-box}
.navbtn{position:absolute;z-index:1;top:50%;transform:translateY(-50%);width:38px;height:54px;border-radius:8px;border:1px solid var(--line);background:var(--panel);font-size:22px;color:var(--ink)}
.navbtn.prev{left:12px}.navbtn.next{right:12px}.navbtn:disabled{opacity:.35;cursor:not-allowed}
.zoom{position:absolute;z-index:1;right:12px;top:12px;display:flex;gap:6px;align-items:center}.zoom .chip{background:var(--panel);border:1px solid var(--line)}
.film{position:absolute;z-index:1;left:0;right:0;bottom:0;height:70px;display:flex;gap:6px;padding:8px 12px;overflow-x:auto;background:rgba(255,255,255,.9);border-top:1px solid var(--line)}
.film img{height:52px;border-radius:4px;border:2px solid transparent;cursor:pointer;flex:none;background:#fff}.film img.on{border-color:var(--accent)}
.film.locked img{cursor:not-allowed;opacity:.5}.film.locked img.on{opacity:1}
.film .lbl{align-self:center;font-size:11px;font-weight:700;color:var(--soft);text-transform:uppercase;letter-spacing:.05em;padding:0 4px;writing-mode:vertical-rl;transform:rotate(180deg)}
.side{width:300px;flex:none;background:#fff;border-left:1px solid var(--line);padding:12px 14px;overflow:auto;display:flex;flex-direction:column;gap:10px}
.side h4{margin:0;font-size:14px;overflow-wrap:anywhere}.side dl{display:grid;grid-template-columns:max-content 1fr;gap:3px 10px;margin:0}
.side dt{color:var(--soft)}.side dd{margin:0;overflow-wrap:anywhere}
.side textarea{width:100%;min-height:90px;font:inherit;border:1px solid var(--line);border-radius:6px;padding:8px;resize:vertical}
.side .hint{color:var(--soft);font-size:12px}
@media (max-width:900px){#toc .filters{display:none}.vbody{flex-direction:column}
.side{width:auto;max-height:38%;border-left:0;border-top:1px solid var(--line)}}
@media (max-width:860px){.tool span{display:none}}
@media (max-width:520px){.print-label,.navbtn{display:none}}
@media print{.seg,#printbtn,#go3d,.compose,.pen,#v2d,#unseen,#toast,.acts button,details.problems summary .plain{display:none!important}}'''


def e(x):
    return html.escape(str(x), quote=True)


# The 3D page beside this folder: served, the research page takes its import map from it (D1).
KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX = os.path.join(KIT, 'viewer', 'index.html')


def importmap():
    """viewer/index.html's import map, byte for byte as the file holds it: the server's policy lets
    only that map run (by its hash), and the viewer's modules import three by its bare name."""
    with open(INDEX, encoding='utf-8', newline='') as f:
        m = re.search(r'<script type="importmap">.*?</script>', f.read(), re.S)
    if not m:
        raise RuntimeError('viewer/index.html has no <script type="importmap">; the page needs one')
    return m.group(0)


def served_head(data):
    """What the served page adds to its head: the import map, its one script, the controls' look
    (SERVED_CSS) and data, what the script needs to know, as JSON. Nothing opened as a file."""
    text = json.dumps(data, ensure_ascii=False).replace('<', '\\u003c')     # no "</script>" inside
    return ('%s<script type="module" src="/research.js"></script><style id="served">%s</style>'
            '<script type="application/json" id="research-data">%s</script>' % (importmap(), SERVED_CSS, text))


# The bar of the file version (D13), word for word.
FILEBAR = ("Opened as a file: everything is here to read and print, but drawing and notes need the viewer's "
           "server. Ask your agent to open the viewer.")


def owner_of(f, by_id, owner):
    """The source entry a picture belongs to: listed in its files (owner, made by build() from
    sources.md), or named by its S-number."""
    f = f.replace(os.sep, '/')
    if f in owner:
        return owner[f]
    m = re.match(r'(S\d+)-', os.path.basename(f))
    return by_id.get(m.group(1)) if m else None


def credit(s):
    """'S03, trust 2: <title linked to its page>' for a picture's caption."""
    if not s:
        return '<span class="trust5">source unknown</span>'
    title = link(s.get('link'), s.get('title') or s.get('link') or s['id'])
    when = ' at %s' % e(s['time']) if s.get('time') else ''
    return '<a href="#%s">%s</a>, trust %s: %s%s' % (e(s['id']), e(s['id']), trust_cell(s.get('trust', '')), title, when)


class Boxes:
    """The page's large views, one per picture: a hidden checkbox and the box it opens, so a click
    shows the picture large with no script, even from a data: URL (D1). One per build, not a module
    global: the server builds two pages at once on its threads."""

    def __init__(self):
        self.ids, self.html = {}, []

    def add(self, href, caption, under='', open_link=True):
        """The id that opens href large (made on first use, with its caption's HTML); under, a picture the
        same shape shown beneath it (the photo under its lines); open_link False leaves out "open the file"
        (an SVG opened as a page could run a script in it; shown as a picture, it can't)."""
        if href not in self.ids:
            n = 'pic%d' % (len(self.html) + 1)
            self.ids[href] = n
            name = e(unquote(href.split('?v=')[0].rsplit('/', 1)[-1]))
            self.html.append('<input type="checkbox" class="pick" id="see-%s"><div class="box" id="%s">'
                             '<label class="shut" for="see-%s" title="close"></label><label class="x" for="see-%s" title="Close (Esc)">×</label>'
                             '<p><img src="%s" alt="%s" loading="lazy"%s></p><p>%s<br>%s · %s<label for="see-%s">'
                             '<u>close</u></label></p></div>'
                             % (n, n, n, n, e(href), name, under_style(under, '100% 100%'), name, caption,
                                '<a href="%s" target="_blank">open the file</a> · ' % e(href) if open_link else '', n))
        return self.ids[href]


def url(href):
    """href as an address: the file's name escaped (a '#', '?', '%' or space in it), the ?v= kept."""
    m = re.match(r'(.*?)(\?v=\d+)?$', href, re.S)
    return quote(m.group(1), safe='/') + (m.group(2) or '')


def pic(href, caption, boxes, cls='pic', tag='', extra='', title='', under='', open_link=True):
    """A picture that opens large on a click: href is its path as the page links it; under, a picture the
    same shape shown beneath it; open_link, as Boxes.add."""
    href = url(href)
    under = url(under) if under else ''
    n = boxes.add(href, caption, under, open_link)
    return ('<label class="%s" for="see-%s"%s><img src="%s" alt="%s" loading="lazy"%s>%s%s</label>'
            % (cls, n, ' title="%s"' % e(title) if title else '', e(href), e(unquote(href.split('?')[0].rsplit('/', 1)[-1])),
               under_style(under, 'cover'), '<span class="tag">%s</span>' % tag if tag else '', extra))


def under_style(href, size):
    """The style that shows href beneath a picture, or ''. href is an escaped address (url()), so it has
    no quote or bracket to end the url()."""
    return ' style="background:url(&quot;%s&quot;) center/%s no-repeat"' % (e(href), size) if href else ''


def photo(f, by_id, owner, boxes, root, extra='', closeup=False):
    """A photo with its source's trust dot and id on its tag."""
    s = owner_of(f, by_id, owner)
    t = trust_of(s.get('trust')) if s else None
    tag = '<i class="t%s"></i>%s%s' % (t or 5, e(s['id']) if s else 'source unknown', ' · close-up' if closeup else '')
    title = '%s: %s' % (f, (s.get('title') or '') if s else 'source unknown')
    return pic(root + f.replace(os.sep, '/'), credit(s), boxes, tag=tag, extra=extra, title=title)


def mini(files, by_id, owner, boxes, root, folder):
    """Small thumbnails, as the sources table shows each source's files; a file that isn't a picture the
    viewer sends (can_show) is its name as plain text, no link: the server sends nothing else, and a
    name in sources.md can be any address (javascript:, say)."""
    out = []
    for f in as_list(files):
        if f.lower().endswith(IMAGES) and can_show(folder, f):
            out.append(pic(root + f.replace(os.sep, '/'), credit(owner_of(f, by_id, owner)), boxes, title=f))
        else:
            out.append('<span>%s</span>' % e(f))
    return '<div class="mini">%s</div>' % ''.join(out) if out else ''


# The research's own documents beside spec.md (tail-belly.md, say) and their pictures (his rule, 2026-12-18: "EVERY
# SINGLE IMAGE MUST BE ENLARGABLE"): each picture a document shows or links opens large on the page, as every other.
# A document's pictures come from these folders, as files the viewer's server sends.
FIGURE_DIRS = ('figures', 'references', 'renders')
FIGURE_TYPES = ('.png', '.jpg', '.jpeg', '.webp', '.gif')
DOC_PIC = re.compile(r'\[([^\]]*)\]\(\s*(?:<([^>\n]+)>|([^)\s]+))(?:\s+"[^"]*")?\s*\)')


def documents_of(folder):
    """-> (docs, figures, problems). docs: [(name, title, [(picture, its words)])] for each .md in folder
    but spec.md and sources.md, with each picture it shows (![words](figures/x.png)) or links, once;
    figures: the pictures in figures/ that no document names; problems: a picture the page can't show."""
    docs, bad = [], []
    names = sorted(f for f in os.listdir(folder) if f.lower().endswith('.md') and f not in ('spec.md', 'sources.md'))
    for name in names:
        path = os.path.join(folder, name)
        if not plain(path) or os.path.getsize(path) > JSON_MAX:
            bad.append("%s isn't a plain file under 4 MB, so the page doesn't read it" % name)
            continue
        with open(path, encoding='utf-8', errors='replace') as f:
            text = f.read()
        title = next((l[2:].strip() for l in text.splitlines() if l.startswith('# ')), '') or name
        pics = []
        for words, spaced, ref in DOC_PIC.findall(text):
            ref = spaced or unquote(ref.split('#')[0].split('?')[0])     # <a b.png>, or a%20b.png
            if not ref.lower().endswith(IMAGES + ('.svg',)):
                continue
            if re.match(r'[a-z][a-z0-9+.-]*:', ref, re.I):
                bad.append('%s shows a picture from the web (%s): save it in figures/ so the page can show it large'
                           % (name, ref))
                continue
            rel = os.path.normpath(ref).replace(os.sep, '/')
            if (os.path.isabs(ref) or rel.split('/')[0] not in FIGURE_DIRS or not rel.lower().endswith(FIGURE_TYPES)
                    or os.path.islink(os.path.join(folder, rel.split('/')[0])) or not viewer_sends(folder, rel)):
                bad.append("%s: picture %s isn't one the page can show (put it in figures/ as a PNG, JPEG, WebP or "
                           "GIF, and name it from there: figures/%s)" % (name, ref, os.path.basename(ref)))
            elif not plain(os.path.join(folder, rel)):
                bad.append('%s: picture %s not found' % (name, ref))
            else:
                words = '' if words.strip() in (ref, rel, os.path.basename(ref)) else words.strip()
                have = [i for i, (r, _) in enumerate(pics) if r == rel]
                if not have:
                    pics.append((rel, words))
                elif words and not pics[have[0]][1]:
                    pics[have[0]] = (rel, words)
        docs.append((name, title, pics))
    named = {r for _, _, ps in docs for r, _ in ps}
    d = os.path.join(folder, 'figures')
    figures = [] if os.path.islink(d) or not os.path.isdir(d) else [
        'figures/' + f for f in sorted(os.listdir(d)) if f.lower().endswith(FIGURE_TYPES)
        and plain(os.path.join(d, f)) and 'figures/' + f not in named]
    return docs, figures, bad


def renders_of(folder, part_ids):
    """{part id: [(path, mtime)]} from renders/, newest first; the renders that name no part; and those
    left out, as the viewer doesn't send them (viewer_sends())."""
    d = os.path.join(folder, 'renders')
    found, loose, skipped = {}, [], []
    names = sorted(os.listdir(d)) if os.path.isdir(d) else []
    for f in names:
        if not f.lower().endswith(IMAGES):
            continue
        m = re.match(r'([^-_.]+)[-_.]', f)
        pid = m.group(1) if m else None
        rel = 'renders/' + f
        if not viewer_sends(folder, rel) or not os.path.isfile(os.path.join(d, f)):
            skipped.append(rel)
        elif pid in part_ids:
            found.setdefault(pid, []).append((rel, os.path.getmtime(os.path.join(d, f))))
        else:
            loose.append(rel)
    for v in found.values():
        v.sort(key=lambda r: -r[1])
    return found, loose, skipped


def stamp(mtime):
    return datetime.datetime.fromtimestamp(mtime).strftime('%Y-%m-%d %H:%M')


def redrawn(root, rel, ns):
    """rel as the page links a picture the kit draws again under the same name (a match, a render),
    ns its mtime in ns. Served, the address carries it (?v=), so the page fetched again shows the new
    picture and not the one the browser keeps for the old address; as a file, plain."""
    return '%s%s?v=%d' % (root, rel, ns) if root.startswith('/') else root + rel


def render_view(pid, f):
    """A render's view from its name: 'side' for renders/P01-side.png."""
    return os.path.splitext(os.path.basename(f))[0][len(pid):].lstrip('-_.') or os.path.basename(f)


def render_strip(pid, renders, boxes, root, badge=lambda f: ''):
    """A part's latest renders from renders/, newest first, each with its view and the time it was
    rendered (Question 18); badge(f) marks one that has a note."""
    out = []
    for f, mtime in renders:
        out.append('<figure>%s<figcaption>%s</figcaption></figure>' % (
            pic(redrawn(root, f, int(mtime * 1e9)), 'the model, rendered %s' % e(stamp(mtime)), boxes, 'pic render',
                e(render_view(pid, f)),
                badge(f)), e(stamp(mtime))))
    return '<div class="strip">%s</div>' % ''.join(out)


def link(url, label):
    """label linked to url when url is one web address; else label as text."""
    label = ', '.join(label) if isinstance(label, list) else label
    if isinstance(url, str) and re.match(r'https?://', url):
        return '<a href="%s">%s</a>' % (e(url), e(label))
    return e(label)


def trust_cell(t):
    n = trust_of(t)
    return '<span class="trust%s">%s</span>' % (n or '', e(t))


# ---------------------------------------------------------------- what the page reads beside spec.md

# As serve.py names the notes and the agent's answers (D3, D4).
NOTE_NAME = re.compile(r'^(\d{4}-\d\d-\d\d_\d{6})(?:_(\d+))?$')
PLAIN_NAME = re.compile(r'^[A-Za-z0-9_.-]+\Z')
ANSWER = re.compile(r'\.answer(?:-\d+)?\.json\Z')
JSON_MAX = 4 << 20     # bytes: a bigger note or match file isn't read


def plain(path):
    """True when path is a plain file itself, not a link, a FIFO or a device."""
    try:
        return stat.S_ISREG(os.lstat(path).st_mode)
    except OSError:
        return False


def viewer_sends(folder, rel):
    """True when the viewer's server sends rel (a path inside research/) to the served page: serve.py's
    research_file, mirrored here, so both pages show only those pictures. The file the name leads to,
    links followed, must be a picture inside references/, renders/ or figures/, and that folder must
    lead inside research/: a picture at research/'s top, or in a folder that links elsewhere, isn't sent."""
    if not isinstance(rel, str) or not rel:
        return False
    try:
        top = pathlib.Path(folder).resolve()
        f = (top / rel).resolve()
        subs = [(top / n).resolve() for n in ('references', 'renders', 'figures')]
    except (ValueError, OSError, RuntimeError):
        return False
    return f.suffix.lower() in IMAGES and any(
        f.is_relative_to(s) and f != s and s.is_relative_to(top) and s != top for s in subs)


def can_show(folder, rel):
    """viewer_sends(), and the file is there."""
    return viewer_sends(folder, rel) and os.path.isfile(os.path.join(folder, rel))


# What the page says of a picture it leaves out because the viewer doesn't send it (viewer_sends()).
LEFT_OUT = ("%s isn't inside research/references/, renders/ or figures/ (a folder that links elsewhere doesn't "
            "count), so the viewer doesn't send it and the page leaves it out: move it into references/")

DECAL_TYPES = ('.svg', '.png')


def viewer_sends_decal(project, rel):
    """True when the viewer's server sends rel (a path inside the project) as a decal: serve.py's
    decal_file, mirrored here. The file the name leads to must be an .svg or .png inside decals/, and
    decals/ must lead inside the project."""
    if not isinstance(rel, str) or not rel:
        return False
    try:
        root = pathlib.Path(project).resolve()
        f = (root / rel).resolve()
        d = (root / 'decals').resolve()
    except (ValueError, OSError, RuntimeError):
        return False
    return f.suffix.lower() in DECAL_TYPES and f.is_relative_to(d) and f != d and d.is_relative_to(root) and d != root


def stem_key(name):
    """A picture's name without its folder and extension, compared as the Mac's disk compares names (case,
    and accents written two ways, count as the same), as photo_match.py compares them."""
    return unicodedata.normalize('NFC', os.path.splitext(os.path.basename(name))[0]).casefold()


def stem_clashes(folder, named):
    """[[path, path...]] for the pictures in references/ (its folders too) and those the research names
    (named) that have the same name but for the extension: a photo's lines are named that way, so
    theirs would be the same files."""
    paths, seen, named = {}, set(), list(named)
    for d, dirs, files in os.walk(os.path.join(folder, 'references')):
        dirs.sort()
        named += [os.path.relpath(os.path.join(d, f), folder) for f in sorted(files)]
    for f in named:
        rel = os.path.normpath(f).replace(os.sep, '/')
        try:
            st = os.stat(os.path.join(folder, rel))
        except (OSError, ValueError):
            continue
        if not rel.lower().endswith(IMAGES) or (st.st_dev, st.st_ino) in seen:
            continue
        seen.add((st.st_dev, st.st_ino))
        paths.setdefault(stem_key(rel), []).append(rel)
    return [sorted(v) for v in paths.values() if len(v) > 1]


# As curves.py and trace.py say it.
CLASH = ('%s have the same name but for the extension, so their lines would be the same files: rename one of '
         'the photos')

DESIGN_MAX = 8 << 20    # bytes: a design file or one it reads past this isn't read


def read_capped(path, limit=DESIGN_MAX):
    """path's bytes when it is a plain file no bigger than limit, else None; a link is followed only
    to a plain file, never to a FIFO or a device."""
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NONBLOCK', 0))
        with os.fdopen(fd, 'rb') as f:
            st = os.fstat(f.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_size > limit:
                return None
            return f.read(limit + 1)
    except OSError:
        return None


def read_json(path):
    """The JSON object in path, or None when path isn't a plain file of one: read without following a
    link, since a project from elsewhere can put one where a note should be."""
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))
        with os.fdopen(fd, 'rb') as f:
            st = os.fstat(f.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_size > JSON_MAX:
                return None
            data = json.loads(f.read(JSON_MAX + 1).decode('utf-8'))
    except (OSError, ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


def customize_module():
    """viewer/customize.py, for made_here(); imported only when a page has notes."""
    viewer = os.path.join(KIT, 'viewer')
    if viewer not in sys.path:
        sys.path.append(viewer)
    import customize
    return customize


def note_time(name):
    """'2026-12-17 14:36' from a note's name (local time)."""
    return '%s %s:%s' % (name[:10], name[11:13], name[13:15])


def notes_of(folder, notes_dir=None, key='research'):
    """The research notes in <research>/../notes/ (D3), or in notes_dir, oldest first, each a dict:
    name, part, on, file, text, picture (its .png's name or ''), confirm, checks, here (made on this
    computer), had (the agent has had it), waiting, answers [(time, text, here)] (D4). Only plain files are
    read, and a notes folder that is a link is skipped, as the server skips it. key: the block that
    files the note, "research", or "design" for the notes on a design page (tools/design_page.py), or
    "model" for the notes the person left in the 3D viewer: those with neither block (model_words)."""
    d = str(notes_dir) if notes_dir is not None else os.path.join(folder, '..', 'notes')
    if os.path.islink(d) or not os.path.isdir(d):
        return []
    try:
        names = os.listdir(d)
    except OSError:
        return []
    had = None
    if plain(os.path.join(d, '.had')):
        try:
            with open(os.path.join(d, '.had'), encoding='utf-8', errors='replace') as f:
                had = set(f.read().split())
        except OSError:
            pass
    answers = {}
    for n in names:
        m = re.match(r'(.+)\.answer(?:-(\d+))?\.json\Z', n)
        if m and PLAIN_NAME.match(n):
            a = read_json(os.path.join(d, n))
            if a and isinstance(a.get('text'), str):
                answers.setdefault(m.group(1), []).append((int(m.group(2) or 1), str(a.get('time') or ''), a['text'],
                                                          os.path.join(d, n)))
    out = []
    for n in names:
        m = NOTE_NAME.match(n[:-5]) if n.endswith('.json') else None
        if not m or not PLAIN_NAME.match(n) or ANSWER.search(n):
            continue
        note = read_json(os.path.join(d, n))
        if key == 'model':
            if not note or isinstance(note.get('research'), dict) or isinstance(note.get('design'), dict):
                continue
            r, text = {'on': 'model'}, model_words(note)
            if text is None:
                continue
        else:
            r = note.get(key) if note else None
            if not isinstance(r, dict):
                continue
            text = None
        stem = n[:-5]
        if text is None:
            text = note.get('text') if isinstance(note.get('text'), str) else ''
        if not text.strip():
            text = next((k['text'] for k in note.get('marks') or [] if isinstance(k, dict) and k.get('type') == 'text'
                         and isinstance(k.get('text'), str)), '')
        png = stem + '.png'
        checks = note.get('checks') if isinstance(note.get('checks'), dict) else {}
        out.append({'name': stem, 'path': os.path.join(d, n), 'order': (m.group(1), int(m.group(2) or 1)),
                    'part': r.get('part') if isinstance(r.get('part'), str) else None,
                    'on': r.get('on') if isinstance(r.get('on'), str) else '',
                    'file': r.get('file') if isinstance(r.get('file'), str) else '',
                    'note': r.get('note') if isinstance(r.get('note'), str) and NOTE_NAME.match(r['note']) else '',
                    'text': text, 'picture': png if note.get('picture') == png and plain(os.path.join(d, png)) else '',
                    'confirm': note.get('confirm') is True, 'open': _count(checks.get('open')),
                    'had': had is not None and n in had, 'waiting': had is not None and n not in had,
                    'answers': [(t, x, f) for _, t, x, f in sorted(answers.get(stem, []))]})
    if out:
        made_here = customize_module().made_here
        for x in out:
            x['here'] = made_here(pathlib.Path(x['path']))
            # An answer is the agent's here only when this computer's viewer signed it (serve.py's
            # write_answer): a project from elsewhere can bring answers that say anything.
            x['answers'] = [(t, text, made_here(pathlib.Path(f))) for t, text, f in x['answers']]
    out.sort(key=lambda x: x['order'])
    return out


def model_words(note):
    """What a note the person left in the 3D viewer says, in the person's terms; None for a note that
    isn't theirs to see: the viewer's own (a rebuild, a driver that hangs) and the Customizer's values
    noted on their own while the person tries them. A drawing on the model says its words, or ''."""
    if note.get('picture'):
        return note['text'] if isinstance(note.get('text'), str) else ''
    if note.get('kind') != 'customizer' or note.get('asked') is not True:
        return None
    show = lambda v: json.dumps(v, ensure_ascii=False)
    if isinstance(note.get('values'), dict):
        v = note['values']
        return 'Customizer values: %s' % (', '.join('%s = %s' % (k, show(x)) for k, x in v.items())
                                          if v else "back to the design's own")
    if isinstance(note.get('saved'), dict):
        saved = note['saved']
        return 'Saved the Customizer values into %s%s' % (
            note['design'] if isinstance(note.get('design'), str) else 'the design',
            ': ' + ', '.join('%s = %s' % (k, show(r.get('to'))) for k, r in saved.items() if isinstance(r, dict))
            if saved else '')
    if isinstance(note.get('fix'), str):
        return 'Asked your agent to fix the Customizer: %s' % note['fix']
    return None


def _count(v):
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else 0


def note_html(x, boxes, notes_root):
    """A note on its block, with the agent's answers under it; every field escaped (D3, D4)."""
    if x['on'] in ('photo', 'render', 'decal') and x['file']:
        what = 'marks on %s' % e(os.path.basename(x['file']))
    elif x['on'] == 'note' and x['note']:
        what = 'marks on your note of %s' % e(note_time(x['note']))
    elif x['on'] == 'paper' and x['picture']:
        what = 'a sketch'
    elif x['on'] == 'model':
        what = 'on the 3D model' if x['picture'] else 'in the Customizer'
    else:
        what = 'a comment'
    chips = ''
    if x['waiting']:
        chips += ' <span class="chip warn">waiting for your agent</span>'
    elif x['answers']:
        chips += ' <span class="chip ok">answered</span>'
    if not x['here']:
        chips += ' <span class="chip bad">not made on this computer</span>'
    picture = ''
    if x['picture']:
        picture = pic(notes_root + x['picture'], 'your note, %s' % e(note_time(x['name'])), boxes)
    replies = ''.join('<div class="reply"><div class="who"><b>%s</b>%s</div>%s</div>' % (
        'Your agent' if here else 'An answer not made on this computer',
        ' · %s' % e(t.replace('T', ' ')[:16]) if t else '', e(text)) for t, text, here in x['answers'])
    return '<div class="note%s">%s<div><div class="who"><b>You</b> · %s · %s%s</div><p>%s</p>%s</div></div>' % (
        '' if picture else ' textonly', picture, what, e(note_time(x['name'])), chips, e(x['text']), replies)


# ---------------------------------------------------------------- the model beside each photo (D8, D24, D25)

# What places a photo's camera in cameras.json: a match drawn with other values is stale (D8).
CAMERA_KEYS = ('method', 'by_eye', 'fit', 'points', 'view', 'lens_kind', 'crop', 'inside')


def stl_stamp(path):
    """An STL's stamp as the viewer's versions() keys it: "<mtime_ns>-<size>", None when it is gone."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    return '%d-%d' % (st.st_mtime_ns, st.st_size)


# What a design reads beside it: include <x> and use <x>, import("x") and surface("x"), comments left out.
DEPENDS = re.compile(r'\b(?:include|use)\s*<([^>]+)>|\b(?:import|surface)\s*\(\s*(?:file\s*=\s*)?"([^"]+)"')
COMMENTS = re.compile(r'/\*.*?\*/|//[^\n]*', re.S)


def design_files(design):
    """The files the design reads that sit beside it or under it (its own includes, uses and imports,
    nested ones too, each once); a library on OpenSCAD's own path isn't found here and isn't one."""
    top = os.path.realpath(os.path.dirname(os.path.abspath(design)))
    seen, out, todo = {os.path.abspath(design)}, [], [os.path.abspath(design)]
    while todo:
        f = todo.pop()
        data = read_capped(f)
        if data is None:
            continue
        text = COMMENTS.sub('', data.decode('utf-8', 'replace'))
        for m in DEPENDS.finditer(text):
            g = os.path.abspath(os.path.join(os.path.dirname(f), m.group(1) or m.group(2)))
            if g not in seen and plain(g) and os.path.realpath(g).startswith(top + os.sep):
                seen.add(g)
                out.append(g)
                if g.lower().endswith('.scad'):
                    todo.append(g)
    return sorted(out)


def pose_hash(design, values):
    """D22: the name of a pose's build in out/poses/, from the design's text, the stamps of the files it
    reads and the values; None when the design can't be read. A fix to the design changes it, so a
    match drawn from the old build is stale (D8)."""
    h = hashlib.sha256()
    data = read_capped(design)
    if data is None:
        return None
    h.update(data)
    here = os.path.dirname(os.path.abspath(design))
    for g in design_files(design):
        h.update(('\n%s %s' % (os.path.relpath(g, here), stl_stamp(g))).encode('utf-8'))
    h.update(('\n' + json.dumps(values or {}, sort_keys=True)).encode('utf-8'))
    return h.hexdigest()[:16]


def design_of(project):
    """The project's design file, as view.json's Customizer names it; None when it names none."""
    view = read_json(os.path.join(project, 'view.json')) or {}
    name = (view.get('customize') or {}).get('openscad') if isinstance(view.get('customize'), dict) else None
    if not isinstance(name, str) or not name:
        return None
    f = os.path.join(project, name)
    top = os.path.realpath(project)
    # A view.json from elsewhere could name /dev/zero or a file outside the project: neither is the design.
    return f if plain(f) and os.path.realpath(f).startswith(top + os.sep) else None


def match_of(folder, f, cam):
    """A photo's match from renders/match/ (D8, D24): {'png', 'data', 'stale', 'why', 'checked',
    'drawn_ns'}, or None when there is none. Its .json is {"camera", "pose", "stls": {STL: stamp},
    "time", "seconds"}, and "pose_hash" when a build drew the pose (D22); stale when an STL it drew
    changed or is gone, the photo's camera or pose changed since (a key written at its default is
    the key left out, photo_match.normal_pose), or today's design gives the drawn pose another hash.
    why: what changed, of 'model', 'camera' and 'pose' (empty when it isn't stale);
    drawn_ns: the picture's mtime."""
    stem = os.path.splitext(os.path.basename(f))[0]
    base = os.path.join(folder, 'renders', 'match', stem)
    if os.path.islink(os.path.join(folder, 'renders')) or not plain(base + '.png'):
        return None
    data = read_json(base + '.json') or {}
    if data.get('photo') not in (None, os.path.basename(f)):
        return None                 # another photo's match, of the same name but for the extension
    project = os.path.join(folder, '..')
    stls = data.get('stls')
    why = []
    if (not isinstance(stls, dict) or not stls
            or any(os.path.isabs(k) or '..' in k.replace('\\', '/').split('/')
                   or stl_stamp(os.path.join(project, k)) != v for k, v in stls.items())):
        why.append('model')
    if not isinstance(data.get('camera'), dict) or match_camera(data['camera']) != match_camera(cam):
        why.append('camera')
    if normal_pose(project, data.get('pose')) != normal_pose(project, cam.get('pose')):
        why.append('pose')
    if not why and data.get('pose_hash'):
        design = design_of(project)
        drawn = data.get('pose') if isinstance(data.get('pose'), dict) else {}
        if design is None or pose_hash(design, drawn) != data['pose_hash']:
            why.append('model')
    return {'png': 'renders/match/%s.png' % stem, 'data': data, 'stale': bool(why), 'why': why,
            'checked': plain(base + '.checked.png'), 'drawn_ns': os.stat(base + '.png').st_mtime_ns}


def match_camera(cam):
    """The keys of a camera a match is drawn from (CAMERA_KEYS), less the fit's time and seconds: a fit
    again that found the same camera is the same camera."""
    out = {k: cam[k] for k in CAMERA_KEYS if k in cam}
    if isinstance(out.get('fit'), dict):
        out['fit'] = {k: v for k, v in out['fit'].items() if k not in ('time', 'seconds')}
    return out


def normal_pose(project, pose):
    """The pose without the keys at their defaults (photo_match.normal_pose, with view.json)."""
    if not isinstance(pose, dict):
        return {}
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    import photo_match
    return photo_match.normal_pose(read_json(os.path.join(project, 'view.json')) or {}, pose)


def what_of(d):
    """A difference's words, with its part when it names one: "the flap's edge (P07)"."""
    part = d.get('part')
    return '%s (%s)' % (d.get('what', ''), part) if isinstance(part, str) and part else str(d.get('what', ''))


def pose_line(cam):
    """D25's pose line: "Pose: canopy_angle 40. From the photo: …" or "Pose: the defaults."."""
    pose = cam.get('pose') if isinstance(cam.get('pose'), dict) else {}
    if not pose:
        return 'Pose: the defaults.'
    line = 'Pose: %s.' % ', '.join('%s %s' % (k, v) for k, v in pose.items())
    why = str(cam.get('pose_from') or '').strip()
    if why:
        line += ' From the photo: %s%s' % (why, '' if why[-1] in '.!?' else '.')
    return line


def when(t):
    """'2026-12-19 14:02' from a check's time."""
    return str(t or '').replace('T', ' ')[:16]


def since_pass(cam):
    """The differences of the current check and of past checks back to the last pass (that pass
    left out), each number once, the current check's record first (D25)."""
    checks = [cam['check']]
    for c in reversed(cam.get('past') if isinstance(cam.get('past'), list) else []):
        if not isinstance(c, dict) or c.get('result') == 'passed':
            break
        checks.append(c)
    seen = {}
    for c in checks:
        for d in c.get('differences') or []:
            if isinstance(d, dict):
                n = d.get('n')
                seen.setdefault(n if isinstance(n, int) else id(d), d)
    return list(seen.values())


def plural(n, word):
    return '%d %s%s' % (n, word, '' if n == 1 else ('es' if word.endswith(('x', 's')) else 's'))


RESULTS = ('passed', 'differences', 'open')


def check_current(check, match):
    """D8, D25: the check stands for the match as drawn now. The match isn't stale, its picture is the
    one the check was made on (the check's render is the match's time) or the redraw the check was
    carried over (its carried is), and the picture it was made on is kept as .checked.png."""
    t = match['data'].get('time')
    return (not match['stale'] and match['checked'] and isinstance(t, str) and t != ''
            and t in (check.get('render'), check.get('carried')))


def check_of(cam, match, frames, fusion, no_openscad):
    """D25's check under a pair, as a dict: line, cls, counted (the photo counts toward the part's
    checks: not `none`, not another airframe), passed, open (its differences still open), and state,
    one of none, other_airframe, no_fusion_pose, no_openscad, unchecked, old (a check of an earlier
    picture, or of an earlier camera or pose), found, open, reviewed (every difference fixed or
    settled, not passed yet), passed."""
    def out(line, cls, counted, state, passed=False, open_=0):
        return {'line': line, 'cls': cls, 'counted': counted, 'passed': passed, 'open': open_, 'state': state}

    if cam is None:
        return out('Not checked on this model yet.', '', True, 'unchecked')
    if cam.get('method') == 'none':
        return out('No counterpart in the model: %s' % (cam.get('why') or ''), '', False, 'none')
    frame = (frames or {}).get(cam.get('airframe')) if isinstance(cam.get('airframe'), str) else None
    if frame and frame[1] not in ('', 'paint'):
        return out('Not checked: %s (%s).' % frame, '', False, 'other_airframe')
    if fusion and cam.get('pose'):
        return out('Not checked: no Fusion pose yet.', 'warn', True, 'no_fusion_pose')
    if match is None:
        if no_openscad:
            return out("Not checked: OpenSCAD isn't installed.", 'warn', True, 'no_openscad')
        return out('Not checked on this model yet.', '', True, 'unchecked')
    check = cam.get('check')
    past = [c for c in cam.get('past') if isinstance(c, dict)] if isinstance(cam.get('past'), list) else []
    if not isinstance(check, dict) or check.get('result') not in RESULTS:
        # trace.py match starts a new check when the picture changed; until its first record the
        # photo's last record, in past, is of the model before (D25).
        if any(c.get('result') in RESULTS for c in past):
            return out('The model changed since this check.', 'warn', True, 'old')
        return out('Not checked on this model yet.', '', True, 'unchecked')
    if not check_current(check, match):
        return out('The model changed since this check.', 'warn', True, 'old')
    sure = sure_words(check)
    diffs = [d for d in check.get('differences') or [] if isinstance(d, dict)]
    still = [d for d in diffs if d.get('open')]
    new = [d for d in diffs if not d.get('open') and not d.get('fixed') and not d.get('settled')]
    if still or new:                # a difference not fixed or settled: never shown as passed
        said = []
        if new:
            said.append('%s found, not fixed yet: %s.' % (plural(len(new), 'difference'), '; '.join(
                what_of(d) for d in new)))
        if still:
            said.append('%s open, to ask the person: %s' % (plural(len(still), 'difference'), ' '.join(
                '%s; %s.' % (what_of(d), d['open']) for d in still)))
        return out(' '.join(said) + sure, 'warn', True, 'open' if still else 'found', open_=len(still))
    if check['result'] != 'passed':
        return out('Every difference is fixed or settled: not passed yet, the pair waits for another look.' + sure,
                   'warn', True, 'reviewed')
    done = since_pass(cam)
    fixes = [d for d in done if d.get('fixed')]
    settled = [d for d in done if d.get('settled')]
    if fixes:
        line = 'Passed after %s: %s.' % (plural(len(fixes), 'fix'), '; '.join(
            '%s (%s)' % (d.get('what', ''), d['fixed']) for d in fixes))
    elif check.get('carried'):
        line = "Passed %s, carried over %s: the change doesn't show in this photo." % (
            when(check.get('time')), when(check['carried'])[11:] or when(check['carried']))
    else:
        line = 'Passed %s.' % when(check.get('time'))
    if settled:
        line += ' Settled: %s.' % '; '.join(str(d.get('what', '')) for d in settled)
    return out(line + sure, 'ok', True, 'passed', passed=True)


def sure_words(check):
    """How sure the check is, as trace.py verdict --confidence gave it (rule DESIGN-40), or ''."""
    c = check.get('confidence')
    if not isinstance(c, dict) or not isinstance(c.get('n'), (int, float)) or isinstance(c.get('n'), bool):
        return ''
    why = str(c.get('why') or '').strip().rstrip('.')
    return ' Confidence %g%s.' % (c['n'], ': ' + why if why else '')


def check_line(cam, match, frames, fusion, no_openscad):
    """check_of() as a tuple: (text, class, counted, passed, open)."""
    c = check_of(cam, match, frames, fusion, no_openscad)
    return c['line'], c['cls'], c['counted'], c['passed'], c['open']


def photo_state(f, cam, match, check):
    """A photo as /research.json gives it: its file, pose, match and check (D8, D14, D25). A match is
    stale when the model, the camera or the pose changed since it was drawn (why says which); a check
    is stale (state old) when it isn't of the picture drawn now."""
    rec = (cam or {}).get('check')
    past = (cam or {}).get('past')
    pose = None
    if cam is not None and check['counted']:
        pose = {'values': cam.get('pose') if isinstance(cam.get('pose'), dict) else {},
                'from': cam.get('pose_from') or None, 'line': pose_line(cam)}
    return {'file': f.replace(os.sep, '/'), 'method': (cam or {}).get('method'), 'pose': pose,
            'match': {'png': match['png'], 'time': match['data'].get('time'), 'stale': match['stale'],
                      'why': match['why'], 'checked': match['checked'],
                      'drawn_ns': match['drawn_ns']} if match else None,
            'check': {'state': check['state'], 'stale': check['state'] == 'old', 'line': check['line'],
                      'counted': check['counted'], 'passed': check['passed'], 'open': check['open'],
                      'record': rec if isinstance(rec, dict) else None,
                      'past': len(past) if isinstance(past, list) else 0}}


def lines_of(folder, f):
    """The photo's lines as the page lays them over it (rules DESIGN-33 and DESIGN-40): renders/lines/<photo>.png,
    which tools/curves.py draws from lines/<photo>.svg, and renders/lines/<photo>.json, the same lines as data
    for the 2D viewer to draw. {'png', 'ns', 'stale', 'data', 'data_ns'}, or None when there is no picture;
    stale when the .svg changed since fit last ran, as trace_state says; data None when there is no data
    the viewer sends (lines_data_sent)."""
    stem = os.path.splitext(os.path.basename(f))[0]
    png = os.path.join(folder, 'renders', 'lines', stem + '.png')
    if not viewer_sends(folder, 'renders/lines/%s.png' % stem) or not plain(png):
        return None
    ns = os.stat(png).st_mtime_ns
    svg = os.path.join(folder, 'lines', stem + '.svg')
    rel = 'renders/lines/%s.json' % stem
    data = rel if lines_data_sent(folder, rel) and plain(os.path.join(folder, rel)) else None
    return {'png': 'renders/lines/%s.png' % stem, 'ns': ns,
            'stale': plain(svg) and not lines_fitted(folder, f),
            'data': data, 'data_ns': os.stat(os.path.join(folder, rel)).st_mtime_ns if data else None}


def lines_data_sent(folder, rel):
    """True when the viewer's server sends rel, a photo's lines as data: serve.py's research_lines_data,
    mirrored here. The file the name leads to must be a .json right in renders/lines/, and renders/ and
    renders/lines/ must lead inside research/."""
    if not isinstance(rel, str) or not rel:
        return False
    try:
        top = pathlib.Path(folder).resolve()
        f = (top / rel).resolve()
        renders = (top / 'renders').resolve()
        lines = (renders / 'lines').resolve()
    except (ValueError, OSError, RuntimeError):
        return False
    return (f.suffix.lower() == '.json' and f.parent == lines and renders.is_relative_to(top) and renders != top
            and lines.is_relative_to(renders) and lines != renders)


def traced_pic(f, lines, boxes, root):
    """The photo with its lines over it, between the photo and its match (rule DESIGN-40)."""
    name = os.path.basename(f)
    cap = 'the lines read off %s, from lines/%s.svg' % (e(name), e(os.path.splitext(name)[0]))
    tag = 'lines changed since this picture: run curves.py fit' if lines['stale'] else 'lines'
    out = pic(redrawn(root, lines['png'], lines['ns']), cap, boxes, 'pic traced', e(tag),
              under=root + f.replace(os.sep, '/'))
    return out.replace('<span class="tag">', '<span class="tag stale">') if lines['stale'] else out


def model_pic(f, cam, match, frames, boxes, root, extra):
    """What stands beside a photo: its match, or why there is none (D8)."""
    if cam is not None and cam.get('method') == 'none':
        return '<div class="pic none">%s</div>' % e(cam.get('why') or '')
    frame = (frames or {}).get((cam or {}).get('airframe')) if isinstance((cam or {}).get('airframe'), str) else None
    if frame and frame[1] not in ('', 'paint'):
        return '<div class="pic none">Another airframe: %s</div>' % e(frame[0])
    if match is None:
        return '<div class="pic none">%s</div>' % ('No camera yet' if cam is None else 'Not drawn yet')
    t = match['data'].get('time')
    cap = 'the model from the camera of %s%s' % (e(os.path.basename(f)), ', drawn %s' % e(when(t)) if t else '')
    tag = 'model changed since this render' if match['stale'] else 'model'
    out = pic(redrawn(root, match['png'], match['drawn_ns']), cap, boxes, 'pic model', e(tag), extra)
    return out.replace('<span class="tag">', '<span class="tag stale">') if match['stale'] else out


# ---------------------------------------------------------------- a part's status (D2, D17)

def view_stls(view, wanted=None):
    """The files (relative to the project) of view.json's parts; with wanted, only of those paths
    and what is under them (D17)."""
    out = []

    def walk(parts, prefix, inside):
        parts = named_parts(parts)
        own, taken = {p['name'] for p in parts}, set()
        for p in parts:
            name = twin_name(p.get('name'), own, taken)
            path = '%s / %s' % (prefix, name) if prefix else name
            hit = inside or wanted is None or path in wanted
            f = p.get('stl') or p.get('file')
            if hit and isinstance(f, str):
                out.append(f)
            walk(p.get('children') or [], path, hit)

    walk(view.get('parts') or [], '', False)
    return out


def day_of(text):
    try:
        return datetime.datetime.strptime(str(text)[:10], '%Y-%m-%d').date()
    except ValueError:
        return None


def status_of(p, notes, model_days):
    """(confirmed day as written or '', changed since, differences open when confirmed). The day is
    the later of spec.md's `confirmed:` and the latest Confirm note made on this computer; the open
    count is that note's when it is the later (D2, D3). model_days: the days the part's model files
    were written (D17)."""
    when_, open_ = str(p.get('confirmed') or ''), 0
    for x in notes:
        if x['confirm'] and x['here'] and (not when_ or x['name'][:10] >= when_[:10]):
            when_, open_ = x['name'][:10], x['open']
    day = day_of(when_)
    changed = bool(day) and any(d > day for d in model_days)
    return when_, changed, open_


def status_chip(when_, changed, open_):
    if not when_:
        return '<span class="chip">not confirmed yet</span>'
    if changed:
        return '<span class="chip warn">confirmed %s, model changed since</span>' % e(when_)
    if open_:
        return '<span class="chip warn">confirmed %s, with %s open</span>' % (e(when_), plural(open_, 'difference'))
    return '<span class="chip ok">confirmed %s</span>' % e(when_)


def intro_of(text):
    """spec.md's words before its first `## ` that are neither its title nor a `key: value` line."""
    out = []
    for raw in text.split('\n## ', 1)[0].splitlines():
        line = raw.strip()
        if line and not line.startswith('#') and not re.match(r'[A-Za-z_][\w-]*:\s', line + ' '):
            out.append(line)
    return ' '.join(out)


# In print (D12): six pairs a part, the rest by name; and the line to tick against the real thing.
PRINTED = 6
REAL = ('<div class="po real"><div class="k">Check against the real thing</div><div><span class="tick"></span>shape'
        '<span class="tick"></span>sizes<span class="tick"></span>colours<span class="tick"></span>moving parts'
        ' &nbsp; Notes: ______________________________</div></div>')


def run(left, right):
    """A page's running header in print (D12): Chrome repeats none, so it heads the block's first page."""
    return '<div class="po run"><span>%s</span><span>%s</span></div>' % (e(left), e(right))


# A marking's words under its name (step 8 of the research skill), each left out when spec.md doesn't give it.
MARKING = (('colors', 'Colors'), ('size_mm', 'Size'), ('station', 'Station'), ('side', 'Side'), ('photos', 'Photos'))


def marking_words(x):
    """A marking's colors, size, station, side and photos as short plain text."""
    out = []
    for key, label in MARKING:
        v = x.get(key)
        if not v:
            continue
        text = (' × ' if key == 'size_mm' else ', ').join(as_list(v))
        if key == 'size_mm' and not text.endswith('mm'):
            text += ' mm'
        out.append('<span><b>%s:</b> %s</span>' % (label, e(text)))
    return ' · '.join(out)


def marking_image(folder, x):
    """(where the picture is, relative to the project or to research/, or None; a problem or None) for a
    marking's image: an SVG or PNG in decals/ (sent as the viewer sends a decal), or a picture the
    research has (viewer_sends())."""
    rel = x.get('image')
    if not rel:
        return None, None
    if not isinstance(rel, str):
        return None, 'feature %s: image is one file, not a list' % x['id']
    project = os.path.join(folder, '..')
    if viewer_sends_decal(project, rel):
        if os.path.isfile(os.path.join(project, rel)):
            return ('decal', rel.replace(os.sep, '/')), None
    elif viewer_sends(folder, rel):
        if os.path.isfile(os.path.join(folder, rel)):
            return ('research', rel.replace(os.sep, '/')), None
    else:
        return None, ("feature %s: image %s isn't one the page can show (an SVG or PNG in the project's decals/, "
                      "such as decals/%s)" % (x['id'], rel, os.path.basename(rel)))
    return None, 'feature %s: image %s not found' % (x['id'], rel)


def build(folder, served=False, notes_dir=None):
    """-> (html, problems, counts): page_and_data() without its data."""
    return page_and_data(folder, served, notes_dir)[:3]


def page_and_data(folder, served=False, notes_dir=None):
    """-> (html, problems, counts, parts, traced). parts: each part's status, checks, and each photo's
    pose, match and check, and which are stale (photo_state), its renders and notes, for the server's
    /research.json. traced: each picture's tracing as the "Pictures traced" table shows it (its line,
    and when its lines picture was drawn), so the page also fetches itself again when a trace moves on. served: the page the viewer's server sends at /research, with the
    import map, its script and what the script needs to know (served_head), the pictures under
    /research/ and the notes' under /notes/; else the file, index.html, with the bar of D13 and no
    script. notes_dir: the notes folder, when it isn't <folder>/../notes."""
    with open(os.path.join(folder, 'sources.md'), encoding='utf-8') as f:
        sources = parse(f.read())
    with open(os.path.join(folder, 'spec.md'), encoding='utf-8') as f:
        text = f.read()
    spec, intro = parse(text), intro_of(text)
    bad = problems_in(sources, spec, folder)
    tracing = tracing_of(folder, sources, spec)
    todo = [f for f, t in tracing if not t['done']]
    head = spec[0]
    src = sources[1]['']['entries']
    sec = lambda n: spec[1].get(n, {'entries': [], 'lines': []})
    parts, feats, sizes = sec('Parts')['entries'], sec('Features')['entries'], sec('Sizes')['entries']
    gaps = sec('Gaps')['lines'] + [x['id'] for x in sec('Gaps')['entries']]
    by_id = {x['id']: x for x in src}
    # Locals, not module globals: the server builds two pages at once on its threads.
    owner, boxes = {}, Boxes()
    root, notes_root = ('/research/', '/notes/') if served else ('', '../notes/')
    for s in src:
        for f in as_list(s.get('files')):
            owner.setdefault(f.replace(os.sep, '/'), s)
    for x in parts + feats:
        for k in ('refs', 'closeup'):
            for f in as_list(x.get(k)):
                if not owner_of(f, by_id, owner):
                    bad.append('%s: picture %s comes from no source (list it in a source\'s files)' % (x['id'], f))
    part_ids = {p['id'] for p in parts}
    renders, loose_renders, skipped = renders_of(folder, part_ids)
    bad += [LEFT_OUT % f for f in skipped]
    # Only the pictures the viewer sends (viewer_sends(), as serve.py's research_file), in the file version
    # too, so the two show the same; one the research names that it doesn't send is a problem, not left off quietly.
    named = sorted({f for x in src + parts + feats for k in ('files', 'refs', 'closeup') for f in as_list(x.get(k))
                    if f.lower().endswith(IMAGES)})
    bad += [LEFT_OUT % f for f in named if os.path.isfile(os.path.join(folder, f)) and not can_show(folder, f)]
    # Two photos with the same name but for the extension would share one lines picture: neither gets one.
    clashes = stem_clashes(folder, named)
    bad += [CLASH % ' and '.join(c) for c in clashes]
    clashed = {stem_key(f) for c in clashes for f in c}
    docs, figures, doc_bad = documents_of(folder)
    bad += doc_bad
    bad += ['%s: an SVG picture isn\'t shown; save it as a PNG' % f for f in svgs_in(folder)]
    used = set(photos_of(sources, spec))
    bad += ['%s: no source lists it, so the page doesn\'t show it (add it to its source\'s files: in sources.md)' % f
            for f in loose_pictures(folder, used)]
    for f in loose_renders:
        bad.append('%s: its name starts with no part id (name it like renders/P01-side.png)' % f)
    try:
        cams = load_cameras(folder)
    except ValueError:
        cams = {}                       # problems_in() said why
    view = read_json(os.path.join(folder, '..', 'view.json'))
    custom = (view or {}).get('customize')
    fusion = isinstance(custom, dict) and isinstance(custom.get('fusion'), str)
    frames = airframes(spec)
    no_openscad = plain(os.path.join(folder, 'renders', 'match', 'no-openscad.json'))
    notes = notes_of(folder, notes_dir)
    project = os.path.join(folder, '..')
    data = []           # each part as the served page's script needs it (research.js, photo2d.js)
    state_json = []     # each part as /research.json gives it (page_and_data)

    def days(files):
        out = []
        for f in files:
            try:
                out.append(datetime.date.fromtimestamp(os.path.getmtime(os.path.join(project, f))))
            except (OSError, ValueError):
                pass
        return out

    whole = days(view_stls(view)) if view else None

    def users(f):
        """What a picture is used for: 'P09; F22 main gear doors', the parts and features listing it."""
        return '; '.join(x['id'] if x in parts else '%s %s' % (x['id'], x.get('name', '')) for x in parts + feats
                         if f in as_list(x.get('refs')) + as_list(x.get('closeup')))
    # A marking's picture (step 8 of the research skill): a decal from decals/, or a picture the research has.
    marks = {}
    for x in feats:
        if x.get('kind') == 'marking':
            marks[x['id']], why = marking_image(folder, x)
            if why:
                bad.append(why)

    def marking_html(x):
        thumb = ''
        if marks.get(x['id']):
            kind, rel = marks[x['id']]
            href = (('/project/' if served else '../') if kind == 'decal' else root) + rel
            # An SVG is shown only as a picture (<img>), never put in the page or opened as one: a script
            # in it doesn't run that way.
            thumb = '<div class="mini">%s</div>' % pic(href, 'the marking %s, from %s' % (e(x['id']), e(rel)), boxes,
                                                       'pic decal', title=rel, open_link=not rel.lower().endswith('.svg'))
        words = marking_words(x)
        return '<div class="params">%s%s</div>' % (thumb, words) if thumb or words else ''

    def feat_html(x):
        params = ''
        if x.get('kind') == 'moving':
            params = '<div class="params">%s%s</div>' % (
                ''.join('<code>%s</code>' % e(s) for s in as_list(x.get('slider'))),
                '' if x.get('range') else '<span class="chip warn">range unknown</span>')
        elif x.get('kind') == 'marking':
            params = marking_html(x)
        return ('<div class="feat" id="%s"><span class="fid">%s</span><b>%s</b><span class="meta">'
                '<span class="chip kind-%s">%s</span><span class="chip">level %s</span></span>%s'
                '<input type="checkbox" class="more" id="more-%s"><label class="says" for="more-%s">%s</label></div>' % (
                    e(x['id']), e(x['id']), e(x.get('name', '')), e(x.get('kind', '')), e(x.get('kind', '')),
                    e(x.get('level', '')), params, e(x['id']), e(x['id']), e(x.get('says', ''))))

    blocks, rows, state, cover = [], [], {}, []
    for p in parts:
        pid = p['id']
        mine = [x for x in notes if x['part'] == pid]
        own = [x for x in feats if x.get('part') == pid]
        rs = renders.get(pid, [])
        if view is None:
            model_days = [datetime.date.fromtimestamp(m) for _, m in rs]
        elif p.get('model'):
            model_days = days(view_stls(view, set(as_list(p['model']))))
        else:
            model_days = whole
        when_, changed, open_ = status_of(p, mine, model_days)
        state[pid] = (when_, changed, open_)
        marked = {x['file'] for x in mine if x['on'] in ('photo', 'render') and x['file'] and x['picture']}
        badge = lambda rel: '<span class="marked">marked</span>' if rel in marked else ''
        shots = []
        files, closeups = [], set()
        for k, items in (('refs', [p]), ('closeup', [p]), ('refs', own)):
            for x in items:
                for f in as_list(x.get(k)):
                    if f.lower().endswith(IMAGES) and f not in files and can_show(folder, f):
                        files.append(f)
                        if k == 'closeup':
                            closeups.add(f)
        pairs, counted, passed, still, states = [], 0, 0, 0, []
        for f in files:
            cam = cams.get(os.path.basename(f))
            match = match_of(folder, f, cam) if cam is not None and cam.get('method') != 'none' else None
            traced = lines_of(folder, f) if stem_key(f) not in clashed else None
            c = check_of(cam, match, frames, fusion, no_openscad)
            line, cls, counts_, ok, open_now = c['line'], c['cls'], c['counted'], c['passed'], c['open']
            states.append(photo_state(f, cam, match, c))
            counted += counts_
            passed += ok
            still += open_now
            s = owner_of(f, by_id, owner)
            fit = (cam or {}).get('fit') if isinstance((cam or {}).get('fit'), dict) else {}
            shots.append({'file': f.replace(os.sep, '/'), 'src': url(root + f.replace(os.sep, '/')),
                          'match': url(redrawn(root, match['png'], match['drawn_ns'])) if match else None, 'closeup': f in closeups,
                          'lines': url(redrawn(root, traced['png'], traced['ns'])) if traced else None,
                          'traces': url(redrawn(root, traced['data'], traced['data_ns'])) if traced and traced['data'] else None,
                          'source': {k: s.get(k) for k in ('id', 'title', 'link', 'trust', 'read')} if s else None,
                          'used': users(f), 'camera': cam, 'method': (cam or {}).get('method'),
                          'score': fit.get('score'),
                          'pose': pose_line(cam) if counts_ and cam is not None else '', 'check': line})
            lines = ''
            if counts_ and cam is not None:
                lines += '<div class="pose">%s</div>' % e(pose_line(cam))
            lines += '<div class="%s">%s</div>' % (('check ' + cls).strip(), e(line))
            pairs.append('<div class="pp%s"><div class="pair%s">%s%s%s</div><div class="lines">%s</div></div>' % (
                ' three' if traced else '', ' three' if traced else '',
                photo(f, by_id, owner, boxes, root, badge(f), f in closeups),
                traced_pic(f, traced, boxes, root) if traced else '',
                model_pic(f, cam, match, frames, boxes, root, badge(match['png']) if match else ''), lines))
        acts = status_chip(when_, changed, open_)
        if counted:
            acts += (' <span class="chip ok">Done: every photo passed on this model.</span>' if passed == counted
                     else ' <span class="chip">Photos passed %d of %d</span>' % (passed, counted))
        b = ['<section class="block card" id="%s">%s<div class="bhead"><span class="pid">%s</span><div><h2>%s</h2>'
             '<div class="desc">%s</div></div><div class="acts">%s</div></div>' % (
                 e(pid), run('%s · Research' % head.get('object', ''), pid), e(pid), e(p.get('name', '')),
                 e(p.get('color', '')), acts)]
        # What the part does and how it is made (rule DESIGN-31): the agent's reading of the part, shown
        # where the person confirms it, so a wrong reading is caught before anything is traced or built.
        sense = ''.join('<div><b>%s</b> %s</div>' % (k, e(str(p[key]))) for key, k in (
            ('does', 'Does:'), ('made', 'Made:')) if p.get(key))
        if sense:
            b.append('<div class="sense">%s</div>' % sense)
        else:
            b.append('<p class="when warn">spec.md doesn\'t say yet what %s does or how it\'s made '
                     '(<code>does:</code> and <code>made:</code>, rule DESIGN-31).</p>' % e(pid))
        if not p.get('model'):
            b.append('<p class="when">spec.md names no model parts for %s, so any change to the model counts.</p>' % e(pid))
        sketches = [x for x in reversed(mine) if x['on'] == 'paper' and x['picture']]
        strip = ''.join('<figure>%s<figcaption>%s</figcaption></figure>' % (
            pic(notes_root + x['picture'], 'your sketch, %s' % e(note_time(x['name'])), boxes, 'pic sketchpic',
                'your sketch'), e(note_time(x['name']))) for x in sketches)
        latest = ('<h3>Latest renders <span class="when">%d</span></h3>%s' % (
            len(rs), render_strip(pid, rs, boxes, root, badge)) if rs else '')
        if pairs:
            b.append('<div class="photos"><h3>Photos, each beside the model from the same camera '
                     '<span class="when">%d</span></h3><div class="pairs">%s</div>%s</div>' % (
                         len(files), ''.join(pairs), '<div class="po more-photos">and %d more: %s</div>' % (
                             len(files) - PRINTED, e(', '.join(os.path.basename(f) for f in files[PRINTED:])))
                         if len(files) > PRINTED else ''))
            if strip:
                b.append('<div class="sketches"><h3>Sketches <span class="when">%d</span></h3><div class="strip">%s</div></div>'
                         % (len(sketches), strip))
            if latest:
                b.append('<div class="modelrow">%s</div>' % latest)
        else:
            if latest:
                model = latest
            elif any(x['had'] for x in mine if x['on'] == 'paper'):
                model = '<h3>The model</h3><p class="when">Your agent is building it from your sketch.</p>'
            else:
                model = '<h3>The model</h3><p class="when">Not built yet.</p>'
            b.append('<div class="cols"><div><h3>Sketches <span class="when">%d</span></h3>%s</div><div>%s</div></div>' % (
                len(sketches), '<div class="strip">%s</div>' % strip if strip else
                '<p class="when">None yet. Sketch opens blank paper; you can also draw over a render.</p>', model))
        if own:
            b.append('<div class="feats"><h3>What the sources say</h3>%s</div>' % ''.join(feat_html(x) for x in own))
        if mine:
            b.append('<div class="notes">%s</div>' % ''.join(note_html(x, boxes, notes_root) for x in mine))
        b.append(REAL)
        b.append('</section>')
        data.append({'id': pid, 'name': p.get('name', ''), 'notes': len(mine), 'confirmed': bool(when_ and not changed),
                     'moving': any(x.get('kind') == 'moving' for x in own),
                     'checks': {'passed': passed, 'of': counted, 'open': still}, 'photos': shots,
                     'renders': [{'file': f, 'src': url(redrawn(root, f, int(m * 1e9))), 'view': render_view(pid, f),
                                  'time': stamp(m)} for f, m in rs]})
        state_json.append({'id': pid, 'name': p.get('name', ''),
                           'status': {'confirmed': when_ or None, 'changed': changed, 'open': open_},
                           'checks': {'passed': passed, 'of': counted, 'open': still}, 'photos': states,
                           'renders': [{'file': f, 'time': stamp(m)} for f, m in rs],
                           'notes': [{'name': x['name'], 'waiting': x['waiting'], 'answers': len(x['answers'])}
                                     for x in mine]})
        cover.append('<tr><td>%s</td><td>%s</td><td>%s</td><td>%d</td><td>%s</td></tr>' % (
            e(pid), e(p.get('name', '')), status_chip(when_, changed, open_), len(files), len(mine) or ''))
        blocks.append(''.join(b))
        waiting = sum(x['waiting'] for x in mine)
        dot = '' if not when_ else 'warn' if changed or open_ else 'ok'
        rows.append('<a class="row" href="#%s"><span class="dot %s"></span><span class="id">%s</span><span class="name">%s</span>%s</a>' % (
            e(pid), dot, e(pid), e(p.get('name', '')), '<span class="count">%d</span>' % waiting if waiting
            else '<span class="when">%d</span>' % len(mine) if mine else ''))
    # The notes the person left in the 3D viewer: on no part of the research, so in a block of their own.
    model_notes = notes_of(folder, notes_dir, key='model')
    if model_notes:
        blocks.append('<section class="block card" id="model-notes"><div class="bhead"><h2>From the 3D viewer</h2>'
                      '<div class="desc">The notes you left on the model, with your agent\'s answers.</div></div>'
                      '<div class="notes">%s</div></section>' % ''.join(note_html(x, boxes, notes_root) for x in model_notes))
        rows.append('<a class="row sep" href="#model-notes"><span class="name">From the 3D viewer</span>%s</a>' % (
            '<span class="count">%d</span>' % sum(x['waiting'] for x in model_notes)
            if any(x['waiting'] for x in model_notes) else '<span class="when">%d</span>' % len(model_notes)))
    loose = [x for x in feats if not isinstance(x.get('part'), str) or x['part'] not in part_ids]
    if loose:
        blocks.append('<section class="block card" id="loose"><div class="bhead"><h2>Features with no known part</h2></div>'
                      '<div class="feats">%s</div></section>' % ''.join(feat_html(x) for x in loose))

    if docs or figures:
        fig = lambda rel, words, doc: '<figure>%s<figcaption>%s</figcaption></figure>' % (
            pic(root + rel, '%s%s' % (e(words or os.path.basename(rel)), ' · from %s' % e(doc) if doc else ''), boxes,
                title=rel), e(words or os.path.basename(rel)))
        # Served, the document itself isn't sent (the server sends pictures only), so its title is no link.
        out = ['<div class="doc"><h3>%s <span class="when">%s</span></h3>%s</div>' % (
            e(title) if served else '<a href="%s">%s</a>' % (e(quote(name)), e(title)), e(name),
            '<div class="strip">%s</div>' % ''.join(fig(r, w, name) for r, w in ps) if ps else '') for name, title, ps in docs]
        if figures:
            out.append('<div class="doc"><h3>Figures <span class="when">%d</span></h3><div class="strip">%s</div></div>'
                       % (len(figures), ''.join(fig(r, '', '') for r in figures)))
        blocks.append('<section class="block card" id="docs"><div class="bhead"><h2>Research notes</h2></div>%s</section>'
                      % ''.join(out))

    # The overview (D18).
    ok = sum(1 for w, c, _ in state.values() if w and not c)
    with_open = sum(1 for w, c, o in state.values() if w and not c and o)
    o = ['<section class="block card" id="overview">%s<div class="bhead"><div><h2>%s</h2><div class="desc">%s</div></div>'
         '<div class="acts"><span class="chip%s">%d of %d parts confirmed%s</span></div></div>' % (
             run('Research', 'page made %s' % datetime.date.today().isoformat()), e(head.get('object', 'Research')), e(head.get('also_called', '')), ' ok' if ok else '', ok, len(parts),
             ', %d with a difference open' % with_open if with_open else '')]
    if head.get('purpose'):
        o.append('<p class="lead">%s</p>' % e(head['purpose']))
    if intro:
        o.append('<p class="when intro">%s</p>' % e(intro))
    if parts:
        o.append('<div class="progress">%s</div>' % ''.join(
            '<span class="%s" title="%s %s"></span>' % ('' if not state[p['id']][0] else 'warn' if state[p['id']][1] or state[p['id']][2]
                                                       else 'ok', e(p['id']), e(p.get('name', ''))) for p in parts))
    if sizes:
        o.append('<div class="tiles">%s</div>' % ''.join(
            '<div class="tile" id="%s" title="%s"><div class="v">%s</div><div class="k"><i class="dot t%s"></i>%s · %s</div></div>' % (
                e(z['id']), e(z.get('how', '')), e(z.get('value', '')), trust_of(z.get('trust')) or 5,
                e(z.get('what', '')), e(z.get('from', ''))) for z in sizes))
    moving = [x for x in feats if x.get('kind') == 'moving']
    if moving:
        o.append('<details class="fold moving" data-fold="moving" open><summary>Moving parts (%d)</summary><div class="scroll"><table>'
                 '<tr><th>Part</th><th>What moves</th><th>Slider</th><th>Range</th></tr>%s</table></div></details>' % (
                     len(moving), ''.join('<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
                         e(x.get('part', '')), e(x.get('name', '')),
                         ' '.join('<code>%s</code>' % e(s) for s in as_list(x.get('slider'))),
                         e(x['range']) if x.get('range') else '<span class="chip warn">range unknown</span>') for x in moving)))
    if sizes:
        o.append('<div class="po"><div class="k">Sizes</div><table><tr><th>What</th><th>Value</th><th>From</th>'
                 '<th>Trust</th></tr>%s</table></div>' % ''.join('<tr><td>%s</td><td><b>%s</b></td><td>%s</td><td>%s</td></tr>' % (
                     e(z.get('what', '')), e(z.get('value', '')), e(z.get('from', '')), e(z.get('trust', ''))) for z in sizes))
    if cover:
        o.append('<div class="po"><div class="k">Parts</div><table><tr><th></th><th>Part</th><th>Status</th><th>Photos</th>'
                 '<th>Notes</th></tr>%s</table></div>' % ''.join(cover))
    if bad:
        o.append('<details class="fold problems" data-fold="problems" open><summary>Problems in the research (%d)</summary><ul>%s</ul></details>'
                 % (len(bad), ''.join('<li>%s</li>' % e(x) for x in bad)))
    if tracing:
        o.append('<details class="fold%s" data-fold="traced"%s><summary>Pictures traced: %d of %d</summary><p>Every picture gets '
                 'its lines, every long edge traced or skipped with why; making sense of the object isn\'t done '
                 'until <code>tools/curves.py check</code> passes (rule DESIGN-33).</p><table><tr><th>Picture</th>'
                 '<th>Long edges</th><th>Traced</th><th>Skipped</th><th>State</th></tr>%s</table></details>' % (
                     ' problems' if todo else '', ' open' if todo else '', len(tracing) - len(todo), len(tracing), ''.join(
                         '<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
                             e(f), e(t['long'] if t['long'] is not None else ''),
                             e(t['traced'] if t['traced'] is not None else ''),
                             e(t['skipped'] if t['skipped'] is not None else ''), e(t['line'])) for f, t in tracing)))
    o.append('</section>')

    tail = ['<section class="block card" id="gaps">%s<div class="bhead"><h2>What no source shows</h2></div>'
            '<ul class="gaps">%s</ul></section>' % (run('%s · Research' % head.get('object', ''), 'Gaps and sources'),
                                                     ''.join('<li>%s</li>' % e(g) for g in gaps))]
    srows = []
    for s in sorted(src, key=lambda s: (_int(s.get('pass')), _int(s.get('trust')))):
        t = trust_of(s.get('trust'))
        srows.append('<tr id="%s"><td>%s</td><td><span class="chip"><i class="dot t%s"></i> %s</span></td><td>%s%s'
                     '<div class="when">%s · read %s</div></td><td>%s</td><td>%s</td></tr>' % (
                         e(s['id']), e(s['id']), t or 5, e(s.get('trust', '')),
                         link(s.get('link'), s.get('title') or s.get('link') or s['id']),
                         ' at %s' % e(s['time']) if s.get('time') else '', e(s.get('kind', '')), e(s.get('read', '')),
                         e(s.get('gives', '')), mini(s.get('files'), by_id, owner, boxes, root, folder)))
    tail.append('<section class="block card" id="sources"><div class="bhead"><h2>Sources</h2></div><div class="scroll"><table>'
                '<tr><th>Id</th><th>Trust</th><th>Source</th><th>Gives</th><th>Pictures</th></tr>%s</table></div></section>'
                % ''.join(srows))

    waiting = sum(x['waiting'] for x in notes if x['part'] in part_ids)
    top = ('<header id="top"><div class="ttl"><h1>%s</h1><div class="sub">Research · %s · %s · %s</div></div>'
           '<div class="grow"></div>%s%s</header>' % (
               e(head.get('object', 'Research')), plural(len(parts), 'part'), plural(len(feats), 'feature'),
               plural(len(src), 'source'),
               '<span class="chip warn">%s waiting for your agent</span>' % plural(waiting, 'note') if waiting else '',
               '' if served else '<span class="when">Print with ⌘P</span>'))
    toc = ('<nav id="toc" class="card"><a class="row" href="#overview"><span class="dot blank"></span>'
           '<span class="name"><b>Overview</b></span></a>%s<a class="row sep" href="#gaps"><span class="name">What no source shows'
           '</span><span class="when">%d</span></a>%s<a class="row" href="#sources"><span class="name">Sources</span>'
           '<span class="when">%d</span></a></nav>' % (''.join(rows), len(gaps), '<a class="row" href="#docs"><span class='
                                                      '"name">Research notes</span><span class="when">%d</span></a>' % (
                                                          len(docs) + bool(figures)) if docs or figures else '', len(src)))
    body = '%s%s\n<div id="wrap">%s<main>\n%s\n</main></div>\n%s' % (
        '' if served else '<div id="filebar">%s</div>' % e(FILEBAR), top, toc,
        '\n'.join([''.join(o)] + blocks + tail), '\n'.join(boxes.html))
    # Tell my agent files the problems under a part when every one names that part and no other (D20).
    named = [{i for i in re.findall(r'[\w-]+', b) if i in part_ids} for b in bad]
    one = named[0] if named and len(named[0]) == 1 and all(n == named[0] for n in named) else None
    page = ('<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1"><title>Research: %s</title>'
            '<style>%s</style>%s</head><body>\n%s\n</body></html>\n') % (
        e(head.get('object', '')), CSS, served_head({
            'research': True, 'object': head.get('object', ''), 'parts': data, 'problems': bad,
            'problems_part': next(iter(one)) if one else None}) if served else '', body)
    counts = {'sources': len(src), 'parts': len(parts), 'features': len(feats), 'sizes': len(sizes),
              'gaps': len(gaps), 'pictures': len({f for x in src + parts + feats for k in ('files', 'refs', 'closeup')
                                                  for f in as_list(x.get(k))}),
              'renders': sum(len(v) for v in renders.values()), 'no_lines': todo}
    traced = [{'file': f.replace(os.sep, '/'), 'done': t['done'], 'line': t['line'],
               'lines_ns': (lines_of(folder, f) or {}).get('ns')} for f, t in tracing]
    return page, bad, counts, state_json, traced


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return 99


def write_page(path, page):
    """The page into path through a new file renamed into place: a link left at path is replaced, never
    followed, so the page can't overwrite a file outside the project."""
    import tempfile
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or '.', prefix='.index.', suffix='.tmp.html')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(page)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    finally:
        if os.path.lexists(tmp):
            os.remove(tmp)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print('usage: research_page.py <research folder>')
        return 2
    folder = argv[0]
    for name in ('sources.md', 'spec.md'):
        if not os.path.isfile(os.path.join(folder, name)):
            print('%s not found in %s' % (name, folder))
            return 2
        try:
            with open(os.path.join(folder, name), encoding='utf-8') as f:
                f.read()
        except UnicodeDecodeError:
            print('%s in %s is not UTF-8 text: save it as UTF-8' % (name, folder))
            return 2
    page, bad, c = build(folder)
    path = os.path.join(folder, 'index.html')
    write_page(path, page)
    for b in bad:
        print('problem: ' + b)
    if c.get('no_lines'):
        print('not traced yet (tools/curves.py check, rule DESIGN-33): ' + ', '.join(c['no_lines']))
    print('wrote %s' % path)
    print('%d sources, %d pictures, %d parts, %d renders, %d features, %d sizes, %d gaps, %d problems' % (
        c['sources'], c['pictures'], c['parts'], c['renders'], c['features'], c['sizes'], c['gaps'], len(bad)))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
