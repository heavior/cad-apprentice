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
import datetime, hashlib, html, json, math, os, pathlib, re, stat, sys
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


def view_paths(view):
    """Every group's and part's path in view.json, joined with " / " as the viewer names them."""
    out = set()

    def walk(parts, prefix):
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
        except (OSError, ValueError) as e:
            bad.append('view.json: %s' % e)
    params = set((view or {}).get('params') or {})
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
        if view is not None:
            for k in c.get('pose') or {}:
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
    for e in src:
        if not e.get('link'):
            bad.append('source %s has no link' % e['id'])
        if not e.get('trust'):
            bad.append('source %s has no trust' % e['id'])
        elif trust_of(e['trust']) is None:
            bad.append('source %s: trust %r is not 1 to 5' % (e['id'], e['trust']))
    for e in feats:
        if e.get('part') not in {p['id'] for p in parts}:
            bad.append('feature %s: part %r is not a known part' % (e['id'], e.get('part', '')))
    source_ids = {e['id'] for e in src}
    for e in sizes:
        if e.get('from') != 'estimate' and e.get('from') not in source_ids:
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
    return bad + camera_problems(sources, spec, folder)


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
.plain{background:#fff;border:1px solid var(--line);border-radius:6px;padding:5px 10px}
.plain:hover{border-color:var(--accent);color:var(--accent)}.plain:disabled{opacity:.5;cursor:not-allowed}
.plain svg,.primary svg{width:15px;height:15px;vertical-align:-3px;margin-right:4px}
.chip.on{background:#d0ebff;color:#1864ab}
.seg{display:inline-flex;border:1px solid var(--line);border-radius:7px;padding:2px;background:#f1f3f5;flex:none}
.seg a{border-radius:5px;padding:3px 12px;font-weight:600;color:var(--soft);text-decoration:none}.seg a:hover{color:var(--ink)}
.seg a.on{background:#fff;color:var(--ink);box-shadow:0 1px 2px rgba(0,0,0,.12)}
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
.vbody{flex:1;display:flex;min-height:0}.vstage{flex:1;position:relative;overflow:hidden;min-width:0;background:#e9ecef}
#v2d .astage{position:absolute;inset:40px 60px;overflow:hidden;touch-action:none;background:#e9ecef;outline:none}
#v2d .vstage.filmed .astage{bottom:110px}
.paper{position:absolute;box-shadow:0 2px 14px rgba(0,0,0,.18)}#v2d .afit{display:none!important}
.paper canvas,.paper svg{position:absolute;inset:0;width:100%;height:100%;display:block}.paper svg{touch-action:none}
.atext{position:absolute;border:1px dashed var(--accent);background:rgba(255,255,255,.85);font-weight:600;font-family:Helvetica,Arial,sans-serif;padding:0;margin:-1px;line-height:1.15;outline:none;resize:none;overflow:hidden;white-space:pre;display:block}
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
@media print{.seg,#printbtn,.compose,.pen,#v2d,#unseen,#toast,.acts button,details.problems summary .plain{display:none!important}}'''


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

    def add(self, href, caption, under=''):
        """The id that opens href large (made on first use, with its caption's HTML); under, a picture the
        same shape shown beneath it (the photo under its lines)."""
        if href not in self.ids:
            n = 'pic%d' % (len(self.html) + 1)
            self.ids[href] = n
            name = e(unquote(href.split('?v=')[0].rsplit('/', 1)[-1]))
            self.html.append('<input type="checkbox" class="pick" id="see-%s"><div class="box" id="%s">'
                             '<label class="shut" for="see-%s" title="close"></label>'
                             '<p><img src="%s" alt="%s" loading="lazy"%s></p><p>%s<br>%s · <a href="%s" target="_blank">'
                             'open the file</a> · <label for="see-%s"><u>close</u></label></p></div>'
                             % (n, n, n, e(href), name, under_style(under, '100% 100%'), name, caption, e(href), n))
        return self.ids[href]


def url(href):
    """href as an address: the file's name escaped (a '#', '?', '%' or space in it), the ?v= kept."""
    m = re.match(r'(.*?)(\?v=\d+)?$', href, re.S)
    return quote(m.group(1), safe='/') + (m.group(2) or '')


def pic(href, caption, boxes, cls='pic', tag='', extra='', title='', under=''):
    """A picture that opens large on a click: href is its path as the page links it; under, a picture the
    same shape shown beneath it."""
    href = url(href)
    under = url(under) if under else ''
    n = boxes.add(href, caption, under)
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


def mini(files, by_id, owner, boxes, root):
    """Small thumbnails, as the sources table shows each source's files; a file that isn't a picture
    is a link."""
    out = []
    for f in as_list(files):
        href = root + f.replace(os.sep, '/')
        if f.lower().endswith(IMAGES):
            out.append(pic(href, credit(owner_of(f, by_id, owner)), boxes, title=f))
        else:
            out.append('<a href="%s">%s</a>' % (e(href), e(f)))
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
                    or os.path.islink(os.path.join(folder, rel.split('/')[0]))):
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
    """{part id: [(path, mtime)]} from renders/, newest first; and the renders that name no part."""
    d = os.path.join(folder, 'renders')
    found, loose = {}, []
    names = sorted(os.listdir(d)) if os.path.isdir(d) else []
    for f in names:
        if not f.lower().endswith(IMAGES):
            continue
        m = re.match(r'([^-_.]+)[-_.]', f)
        pid = m.group(1) if m else None
        rel = 'renders/' + f
        if pid in part_ids:
            found.setdefault(pid, []).append((rel, os.path.getmtime(os.path.join(d, f))))
        else:
            loose.append(rel)
    for v in found.values():
        v.sort(key=lambda r: -r[1])
    return found, loose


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
    if re.match(r'https?://', url or ''):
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


def notes_of(folder, notes_dir=None):
    """The research notes in <research>/../notes/ (D3), or in notes_dir, oldest first, each a dict:
    name, part, on, file, text, picture (its .png's name or ''), confirm, checks, here (made on this
    computer), had (the agent has had it), waiting, answers [(time, text)] (D4). Only plain files are
    read, and a notes folder that is a link is skipped, as the server skips it."""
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
                answers.setdefault(m.group(1), []).append((int(m.group(2) or 1), str(a.get('time') or ''), a['text']))
    out = []
    for n in names:
        m = NOTE_NAME.match(n[:-5]) if n.endswith('.json') else None
        if not m or not PLAIN_NAME.match(n) or ANSWER.search(n):
            continue
        note = read_json(os.path.join(d, n))
        r = note.get('research') if note else None
        if not isinstance(r, dict):
            continue
        stem = n[:-5]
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
                    'text': text, 'picture': png if note.get('picture') == png and plain(os.path.join(d, png)) else '',
                    'confirm': note.get('confirm') is True, 'open': _count(checks.get('open')),
                    'had': had is not None and n in had, 'waiting': had is not None and n not in had,
                    'answers': [(t, x) for _, t, x in sorted(answers.get(stem, []))]})
    if out:
        made_here = customize_module().made_here
        for x in out:
            x['here'] = made_here(pathlib.Path(x['path']))
    out.sort(key=lambda x: x['order'])
    return out


def _count(v):
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else 0


def note_html(x, boxes, notes_root):
    """A note on its block, with the agent's answers under it; every field escaped (D3, D4)."""
    if x['on'] in ('photo', 'render') and x['file']:
        what = 'marks on %s' % e(os.path.basename(x['file']))
    elif x['on'] == 'paper' and x['picture']:
        what = 'a sketch'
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
    replies = ''.join('<div class="reply"><div class="who"><b>Your agent</b>%s</div>%s</div>' % (
        ' · %s' % e(t.replace('T', ' ')[:16]) if t else '', e(text)) for t, text in x['answers'])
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
    seen, out, todo = {os.path.abspath(design)}, [], [os.path.abspath(design)]
    while todo:
        f = todo.pop()
        try:
            with open(f, encoding='utf-8', errors='replace') as fh:
                text = COMMENTS.sub('', fh.read())
        except OSError:
            continue
        for m in DEPENDS.finditer(text):
            g = os.path.abspath(os.path.join(os.path.dirname(f), m.group(1) or m.group(2)))
            if g not in seen and os.path.isfile(g):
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
    try:
        with open(design, 'rb') as f:
            h.update(f.read())
    except OSError:
        return None
    here = os.path.dirname(os.path.abspath(design))
    for g in design_files(design):
        h.update(('\n%s %s' % (os.path.relpath(g, here), stl_stamp(g))).encode('utf-8'))
    h.update(('\n' + json.dumps(values or {}, sort_keys=True)).encode('utf-8'))
    return h.hexdigest()[:16]


def design_of(project):
    """The project's design file, as view.json's Customizer names it; None when it names none."""
    view = read_json(os.path.join(project, 'view.json')) or {}
    name = (view.get('customize') or {}).get('openscad')
    return os.path.join(project, name) if isinstance(name, str) and name else None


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
    project = os.path.join(folder, '..')
    stls = data.get('stls')
    why = []
    if (not isinstance(stls, dict) or not stls
            or any(os.path.isabs(k) or '..' in k.replace('\\', '/').split('/')
                   or stl_stamp(os.path.join(project, k)) != v for k, v in stls.items())):
        why.append('model')
    if data.get('camera') != {k: cam[k] for k in CAMERA_KEYS if k in cam}:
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
    if still or (new and check['result'] != 'passed'):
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
                      'why': match['why'], 'checked': match['checked']} if match else None,
            'check': {'state': check['state'], 'stale': check['state'] == 'old', 'line': check['line'],
                      'counted': check['counted'], 'passed': check['passed'], 'open': check['open'],
                      'record': rec if isinstance(rec, dict) else None,
                      'past': len(past) if isinstance(past, list) else 0}}


def lines_of(folder, f):
    """The photo's lines as the page lays them over it (rules DESIGN-33 and DESIGN-40): renders/lines/<photo>.png,
    which tools/curves.py draws from lines/<photo>.svg. {'png', 'ns', 'stale'}, or None when there is none;
    stale when the .svg changed since the picture was drawn."""
    stem = os.path.splitext(os.path.basename(f))[0]
    png = os.path.join(folder, 'renders', 'lines', stem + '.png')
    if os.path.islink(os.path.join(folder, 'renders')) or not plain(png):
        return None
    ns = os.stat(png).st_mtime_ns
    svg = os.path.join(folder, 'lines', stem + '.svg')
    return {'png': 'renders/lines/%s.png' % stem, 'ns': ns, 'stale': plain(svg) and os.stat(svg).st_mtime_ns > ns}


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
        own, taken = {p.get('name') for p in parts}, set()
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


def build(folder, served=False, notes_dir=None):
    """-> (html, problems, counts): page_and_data() without its data."""
    return page_and_data(folder, served, notes_dir)[:3]


def page_and_data(folder, served=False, notes_dir=None):
    """-> (html, problems, counts, parts). parts: each part's status, checks, and each photo's pose,
    match and check, and which are stale (photo_state), its renders and notes, for the server's
    /research.json. served: the page the viewer's server sends at /research, with the
    import map, its script and what the script needs to know (served_head), the pictures under
    /research/ and the notes' under /notes/; else the file, index.html, with the bar of D13 and no
    script. notes_dir: the notes folder, when it isn't <folder>/../notes."""
    with open(os.path.join(folder, 'sources.md'), encoding='utf-8') as f:
        sources = parse(f.read())
    with open(os.path.join(folder, 'spec.md'), encoding='utf-8') as f:
        text = f.read()
    spec, intro = parse(text), intro_of(text)
    bad = problems_in(sources, spec, folder)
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
    renders, loose_renders = renders_of(folder, part_ids)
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
    fusion = isinstance(((view or {}).get('customize') or {}).get('fusion'), str)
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
    more_n = [0]

    def feat_html(x):
        more_n[0] += 1
        params = ''
        if x.get('kind') == 'moving':
            params = '<div class="params">%s%s</div>' % (
                ''.join('<code>%s</code>' % e(s) for s in as_list(x.get('slider'))),
                '' if x.get('range') else '<span class="chip warn">range unknown</span>')
        return ('<div class="feat" id="%s"><span class="fid">%s</span><b>%s</b><span class="meta">'
                '<span class="chip kind-%s">%s</span><span class="chip">level %s</span></span>%s'
                '<input type="checkbox" class="more" id="more-%d"><label class="says" for="more-%d">%s</label></div>' % (
                    e(x['id']), e(x['id']), e(x.get('name', '')), e(x.get('kind', '')), e(x.get('kind', '')),
                    e(x.get('level', '')), params, more_n[0], more_n[0], e(x.get('says', ''))))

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
                    if f.lower().endswith(IMAGES) and f not in files:
                        files.append(f)
                        if k == 'closeup':
                            closeups.add(f)
        pairs, counted, passed, still, states = [], 0, 0, 0, []
        for f in files:
            cam = cams.get(os.path.basename(f))
            match = match_of(folder, f, cam) if cam is not None and cam.get('method') != 'none' else None
            traced = lines_of(folder, f)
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
    loose = [x for x in feats if x.get('part') not in part_ids]
    if loose:
        blocks.append('<section class="block card" id="loose"><div class="bhead"><h2>Features with no known part</h2></div>'
                      '<div class="feats">%s</div></section>' % ''.join(feat_html(x) for x in loose))

    if docs or figures:
        fig = lambda rel, words, doc: '<figure>%s<figcaption>%s</figcaption></figure>' % (
            pic(root + rel, '%s%s' % (e(words or os.path.basename(rel)), ' · from %s' % e(doc) if doc else ''), boxes,
                title=rel), e(words or os.path.basename(rel)))
        # Served, the document itself isn't sent (the server sends pictures only), so its title is no link.
        out = ['<div class="doc"><h3>%s <span class="when">%s</span></h3>%s</div>' % (
            e(title) if served else '<a href="%s">%s</a>' % (e(name), e(title)), e(name),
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
        o.append('<details class="fold moving" open><summary>Moving parts (%d)</summary><div class="scroll"><table>'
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
        o.append('<details class="fold problems" open><summary>Problems in the research (%d)</summary><ul>%s</ul></details>'
                 % (len(bad), ''.join('<li>%s</li>' % e(x) for x in bad)))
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
                         e(s.get('gives', '')), mini(s.get('files'), by_id, owner, boxes, root)))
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
              'renders': sum(len(v) for v in renders.values())}
    return page, bad, counts, state_json


def sketches_page(served=False, notes_dir=None):
    """The page of a project with no research yet (D19): one block, Sketches, with the sketches and
    notes in notes_dir that name no part, newest sketch first."""
    notes = [x for x in notes_of('', notes_dir) if x['part'] is None] if notes_dir is not None else []
    boxes = Boxes()
    sketches = [x for x in reversed(notes) if x['on'] == 'paper' and x['picture']]
    strip = ''.join('<figure>%s<figcaption>%s</figcaption></figure>' % (
        pic('/notes/' + x['picture'], 'your sketch, %s' % e(note_time(x['name'])), boxes, 'pic sketchpic', 'your sketch'),
        e(note_time(x['name']))) for x in sketches)
    block = ('<h3>Sketches <span class="when">%d</span></h3><div class="strip">%s</div>' % (len(sketches), strip) if strip
             else '<h3>Sketches</h3><p class="when">None yet. Sketch opens blank paper.</p>')
    if notes:
        block += '<div class="notes">%s</div>' % ''.join(note_html(x, boxes, '/notes/') for x in notes)
    return ('<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1"><title>Research</title>'
            '<style>%s</style>%s</head><body>\n<header id="top"><div class="ttl"><h1>Research</h1></div>'
            '<div class="grow"></div></header>\n<div id="wrap" class="alone"><main><section class="block card" id="sketches">'
            '<div class="bhead"><div class="acts"></div></div>%s</section></main></div>\n%s\n</body></html>\n') % (
        CSS, served_head({'research': False}) if served else '', block, '\n'.join(boxes.html))


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return 99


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
    page, bad, c = build(folder)
    path = os.path.join(folder, 'index.html')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(page)
    for b in bad:
        print('problem: ' + b)
    print('wrote %s' % path)
    print('%d sources, %d pictures, %d parts, %d renders, %d features, %d sizes, %d gaps, %d problems' % (
        c['sources'], c['pictures'], c['parts'], c['renders'], c['features'], c['sizes'], c['gaps'], len(bad)))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
