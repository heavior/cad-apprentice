"""Checks a research folder and writes its page, for the research skill.

  python3 <kit>/tools/research_page.py <research folder>

Reads sources.md and spec.md (formats: skills/cad-apprentice-research/SKILL.md), reports what is
wrong (duplicate ids, unknown parts or sources, bad trust, missing files, an estimate trusted better
than 4), and writes index.html in the folder: one self-contained file, no scripts, no web requests,
pictures by relative path. Each part shows its reference photos beside the latest renders of that
part from the model: renders/<part id>-<view>.png (renders/P01-side.png), each stamped with the time
its file was written, so the person can go down the spec and confirm the parts one by one. A part's
`confirmed: 2026-12-17` shows that it was confirmed, and says so when a render is newer. The page is written even when there are problems. Exit 0 clean,
1 problems found, 2 a file is missing. Plain Python, standard library only.
"""
import datetime, html, json, os, re, sys

sys.dont_write_bytecode = True
IMAGES = ('.jpg', '.jpeg', '.png', '.gif', '.webp', '.svg')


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
    with open(path, encoding='utf-8') as f:
        cams = json.load(f)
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
            if not c.get('airframe'):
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


CSS = '''body{font:15px/1.45 system-ui,sans-serif;margin:0 auto;max-width:1100px;padding:16px;color:#222}
h1{margin-bottom:4px}h2{margin-top:32px;border-bottom:2px solid #ddd;padding-bottom:4px}
table{border-collapse:collapse;width:100%}th,td{border:1px solid #ddd;padding:5px 8px;text-align:left;vertical-align:top}
th{background:#f3f3f3}dl{display:grid;grid-template-columns:max-content 1fr;gap:2px 12px}dt{font-weight:600}dd{margin:0}
.part{border:1px solid #ccc;border-radius:6px;padding:8px 14px;margin:14px 0}.feat{margin:8px 0 8px 12px;padding-left:10px;border-left:3px solid #ccc}
.pics figure{display:inline-block;margin:3px;vertical-align:top;max-width:220px}.pics img{height:110px;border:1px solid #bbb}.pics figcaption{font-size:12px;color:#555}.box{display:none;position:fixed;inset:0;background:rgba(0,0,0,.88);z-index:9;padding:20px;text-align:center;color:#eee}.pick{display:none}.box:target,.pick:checked+.box{display:block}.pics label{cursor:zoom-in}.box .shut{cursor:zoom-out}.box img{max-width:96%;max-height:82vh;border:0}.box a{color:#9cf}.box .shut{position:absolute;inset:0}.box p{position:relative}
.trust1,.trust2{color:#157f2b}.trust4,.trust5{color:#a33}.muted{color:#777}
.cmp{display:grid;grid-template-columns:1fr 1fr;gap:12px}.cmp>div{min-width:0}.cmp h4{margin:6px 0 2px;font-size:13px;color:#555}
.render img{border-color:#2a6}.ok{color:#157f2b}.stale{color:#a33}
.problems{background:#fff0f0;border:1px solid #d99;padding:6px 14px}'''


def e(x):
    return html.escape(str(x), quote=True)


# The 3D page beside this folder: served, the research page takes its import map from it (D1).
INDEX = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'viewer', 'index.html')


def importmap():
    """viewer/index.html's import map, byte for byte as the file holds it: the server's policy lets
    only that map run (by its hash), and the viewer's modules import three by its bare name."""
    with open(INDEX, encoding='utf-8', newline='') as f:
        m = re.search(r'<script type="importmap">.*?</script>', f.read(), re.S)
    if not m:
        raise RuntimeError('viewer/index.html has no <script type="importmap">; the page needs one')
    return m.group(0)


def scripts(served):
    """What the served page adds to its head: the import map and its one script. Nothing opened as a file."""
    return importmap() + '<script type="module" src="/research.js"></script>' if served else ''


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


def pics(files, by_id, owner, boxes, root=''):
    """Thumbnails: a click opens the picture large, with its source, on the same page. boxes gets each
    picture's large view; root goes before each path ('/research/' served, '' opened as a file)."""
    out = []
    for f in as_list(files):
        name = e(f.replace(os.sep, '/'))
        href = e(root + f.replace(os.sep, '/'))
        cap = credit(owner_of(f, by_id, owner))
        if f.lower().endswith(IMAGES):
            n = 'pic%d' % (len(boxes) + 1)
            boxes.append('<input type="checkbox" class="pick" id="see-%s"><div class="box" id="%s">'
                         '<label class="shut" for="see-%s" title="close"></label>'
                         '<p><img src="%s" alt="%s"></p><p>%s<br>%s · <a href="%s" target="_blank">open the file</a>'
                         ' · <label for="see-%s"><u>close</u></label></p></div>' % (n, n, n, href, name, name, cap, href, n))
            out.append('<figure><label for="see-%s"><img src="%s" alt="%s" loading="lazy"></label><figcaption>%s</figcaption></figure>'
                       % (n, href, name, cap))
        else:
            out.append('<figure><a href="%s">%s</a><figcaption>%s</figcaption></figure>' % (href, name, cap))
    return '<div class="pics">%s</div>' % ''.join(out) if out else ''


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


def render_pics(renders, boxes, root=''):
    """The model's renders of a part, each with the time it was rendered; a click opens it large.
    boxes and root as in pics()."""
    out = []
    for f, mtime in renders:
        name, href = e(f), e(root + f)
        cap = 'rendered %s · %s' % (e(stamp(mtime)), e(os.path.basename(f)))
        n = 'pic%d' % (len(boxes) + 1)
        boxes.append('<input type="checkbox" class="pick" id="see-%s"><div class="box" id="%s">'
                     '<label class="shut" for="see-%s" title="close"></label>'
                     '<p><img src="%s" alt="%s"></p><p>the model, %s · <a href="%s" target="_blank">open the file</a>'
                     ' · <label for="see-%s"><u>close</u></label></p></div>' % (n, n, n, href, name, cap, href, n))
        out.append('<figure><label for="see-%s"><img src="%s" alt="%s" loading="lazy"></label><figcaption>%s</figcaption></figure>'
                   % (n, href, name, cap))
    return '<div class="pics render">%s</div>' % ''.join(out)


def confirmed_html(p, renders):
    """'confirmed 2026-12-17', and whether a render is newer than that day."""
    when = p.get('confirmed')
    if not when:
        return '<span class="muted">not confirmed yet</span>'
    try:
        day = datetime.datetime.strptime(str(when)[:10], '%Y-%m-%d').date()
    except ValueError:
        return '<span class="ok">confirmed %s</span>' % e(when)
    newer = [f for f, mtime in renders if datetime.datetime.fromtimestamp(mtime).date() > day]
    if newer:
        return '<span class="stale">confirmed %s, but the model has changed since: check it again</span>' % e(when)
    return '<span class="ok">confirmed %s</span>' % e(when)


def link(url, label):
    if re.match(r'https?://', url or ''):
        return '<a href="%s">%s</a>' % (e(url), e(label))
    return e(label)


def trust_cell(t):
    n = trust_of(t)
    return '<span class="trust%s">%s</span>' % (n or '', e(t))


def build(folder, served=False):
    """-> (html, problems, counts). served: the page the viewer's server sends at /research, with the
    import map and its script, and the pictures under /research/; else the file, index.html."""
    with open(os.path.join(folder, 'sources.md'), encoding='utf-8') as f:
        sources = parse(f.read())
    with open(os.path.join(folder, 'spec.md'), encoding='utf-8') as f:
        spec = parse(f.read())
    bad = problems_in(sources, spec, folder)
    head = spec[0]
    src = sources[1]['']['entries']
    sec = lambda n: spec[1].get(n, {'entries': [], 'lines': []})
    parts, feats, sizes = sec('Parts')['entries'], sec('Features')['entries'], sec('Sizes')['entries']
    gaps = sec('Gaps')['lines'] + [x['id'] for x in sec('Gaps')['entries']]
    known = {x['id'] for x in src}
    by_id = {x['id']: x for x in src}
    # Locals, not module globals: the server builds two pages at once on its threads.
    owner, boxes, root = {}, [], '/research/' if served else ''
    for s in src:
        for f in as_list(s.get('files')):
            owner.setdefault(f.replace(os.sep, '/'), s)
    for x in parts + feats:
        for k in ('refs', 'closeup'):
            for f in as_list(x.get(k)):
                if not owner_of(f, by_id, owner):
                    bad.append('%s: picture %s comes from no source (list it in a source\'s files)' % (x['id'], f))
    h = []
    h.append('<h1>%s</h1>' % e(head.get('object', 'Research')))
    h.append('<dl>%s</dl>' % ''.join('<dt>%s</dt><dd>%s</dd>' % (e(k), e(head.get(k, '')))
                                    for k in ('also_called', 'purpose', 'units', 'axes') if head.get(k)))
    if bad:
        h.append('<div class="problems"><b>Problems found</b><ul>%s</ul></div>' % ''.join('<li>%s</li>' % e(b) for b in bad))
    h.append('<h2>Overall sizes</h2>')
    rows = []
    for z in sizes:
        frm = z.get('from', '')
        frm_html = '<a href="#%s">%s</a>' % (e(frm), e(frm)) if frm in known else e(frm)
        rows.append('<tr id="%s"><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
            e(z['id']), e(z.get('what', '')), e(z.get('value', '')), frm_html, trust_cell(z.get('trust', '')), e(z.get('how', ''))))
    h.append('<table><tr><th>What</th><th>Value</th><th>From</th><th>Trust</th><th>How</th></tr>%s</table>' % ''.join(rows))
    h.append('<h2>Parts and features</h2>')
    part_ids = {p['id'] for p in parts}
    renders, loose_renders = renders_of(folder, part_ids)
    for f in loose_renders:
        bad.append('%s: its name starts with no part id (name it like renders/P01-side.png)' % f)
    def feat_html(x):
        return ('<div class="feat" id="%s"><b>%s</b> %s <span class="muted">%s, level %s</span><br>%s%s</div>' % (
            e(x['id']), e(x['id']), e(x.get('name', '')), e(x.get('kind', '')), e(x.get('level', '')),
            e(x.get('says', '')), pics(x.get('refs'), by_id, owner, boxes, root)))
    for p in parts:
        rs = renders.get(p['id'], [])
        refs = pics(p.get('refs'), by_id, owner, boxes, root)
        if p.get('closeup'):
            refs += '<h4>Close-ups</h4>' + pics(p['closeup'], by_id, owner, boxes, root)
        h.append('<div class="part" id="%s"><h3>%s %s</h3><div class="muted">%s</div>%s'
                 '<div class="cmp"><div><h4>Reference photos</h4>%s</div><div><h4>Latest render%s</h4>%s</div></div>' % (
            e(p['id']), e(p['id']), e(p.get('name', '')), e(p.get('color', '')), confirmed_html(p, rs),
            refs, ', %s' % e(stamp(rs[0][1])) if rs else '',
            render_pics(rs, boxes, root) if rs else '<span class="muted">no render yet</span>'))
        h.append(''.join(feat_html(x) for x in feats if x.get('part') == p['id']))
        h.append('</div>')
    loose = [x for x in feats if x.get('part') not in part_ids]
    if loose:
        h.append('<div class="part"><h3>Features with no known part</h3>%s</div>' % ''.join(feat_html(x) for x in loose))
    h.append('<h2>Gaps</h2><ul>%s</ul>' % ''.join('<li>%s</li>' % e(g) for g in gaps))
    h.append('<h2>Sources</h2>')
    def key(s):
        return (_int(s.get('pass')), _int(s.get('trust')))
    rows = []
    for s in sorted(src, key=key):
        rows.append('<tr id="%s"><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
            e(s['id']), e(s['id']), e(s.get('pass', '')), e(s.get('kind', '')), trust_cell(s.get('trust', '')),
            link(s.get('link'), s.get('title') or s.get('link') or s['id']) + (' at %s' % e(s['time']) if s.get('time') else ''),
            e(s.get('read', '')), e(s.get('gives', '')), pics(s.get('files'), by_id, owner, boxes, root)))
    h.append('<table><tr><th>Id</th><th>Pass</th><th>Kind</th><th>Trust</th><th>Title</th><th>Read</th><th>Gives</th><th>Pictures</th></tr>%s</table>' % ''.join(rows))
    page = ('<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8"><title>Research: %s</title>'
            '<style>%s</style>%s</head><body>\n%s\n%s\n</body></html>\n') % (
        e(head.get('object', '')), CSS, scripts(served), '\n'.join(h), '\n'.join(boxes))
    counts = {'sources': len(src), 'parts': len(parts), 'features': len(feats), 'sizes': len(sizes),
              'gaps': len(gaps), 'pictures': len({f for x in src + parts + feats for k in ('files', 'refs', 'closeup')
                                                  for f in as_list(x.get(k))}),
              'renders': sum(len(v) for v in renders.values())}
    return page, bad, counts


def sketches_page(served=False):
    """The page of a project with no research yet (D19): one block, Sketches."""
    return ('<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8"><title>Research</title>'
            '<style>%s</style>%s</head><body>\n<div class="part" id="sketches"><h3>Sketches</h3>'
            '<p class="muted">None yet. Sketch opens blank paper.</p></div>\n</body></html>\n') % (CSS, scripts(served))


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
