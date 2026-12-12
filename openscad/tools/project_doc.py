"""The project document of a .scad design (rules DOC-1 to DOC-8): writes README.md next to the design.

From the design and its last runs it fills in: the parameter table, pictures at the ends of the ranges
of the parameters that change the shape, the parts with their pictures and sizes, the colors, the
tests, and the footer with the script's hash. What a person or the agent writes by hand sits between
<!-- hand: NAME --> and <!-- /hand --> marks, and is kept each time the document is written again.

Run scad_run.py first: the document reads its out/last-run.json, out/last-test.json and pictures.

Usage: project_doc.py design.scad [--no-pictures] [--view iso] [--jobs N] [--timeout S]
       project_doc.py design.scad --check      exit 1 when README.md is stale or a section is missing
"""
import argparse, json, os, re, shutil, sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scad, scad_params, scad_parts, thin
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'viewer'))
import pictures

SECTIONS = ('What it is', 'Where it stands', 'How to change it', "How it's built", "Why it's like this",
            'Printing', 'Tests', 'Not done or not checked')
HAND = re.compile(r'<!-- hand: ([^>\n]+?) -->\n?(.*?)\n?<!-- /hand -->', re.S)
FOOTER = re.compile(r'Script hash: `([0-9a-f]{12})`')
NOT_YET = 'Not written yet.'
# Two renders count as the same shape when the volume differs by less than this share and each side of
# the box by less than SAME_MM.
SAME_SHARE, SAME_MM = 1e-4, 0.01


# Every document says where its rule names come from: a reader without the kit can still look them up.
RULE_NAMES = ('Rule names such as SCAD-16, DESIGN-8 or DOC-1 are the cad-apprentice kit\'s rules: `openscad/rules.md` '
              'for SCAD, `rules/*.md` for the rest, and tools such as `scad_run.py` are in `openscad/tools/`, '
              'all in https://github.com/heavior/cad-apprentice')

def kept_blocks(readme):
    if not os.path.exists(readme):
        return {}, None
    text = Path(readme).read_text(encoding='utf8')
    title = re.match(r'#\s+(.+)', text)
    return {m.group(1): m.group(2) for m in HAND.finditer(text)}, title.group(1).strip() if title else None


class Doc:
    def __init__(self, kept):
        self.kept, self.used = kept, set()

    def hand(self, name, default=NOT_YET):
        self.used.add(name)
        body = self.kept.get(name, default).strip('\n') or default
        return '<!-- hand: %s -->\n%s\n<!-- /hand -->' % (name, body)

    def orphans(self):
        return {k: v for k, v in self.kept.items() if k not in self.used and v.strip() and v.strip() != NOT_YET}


def unit(p):
    # The unit, from the caption first ("Wall, mm"), then the name. '' when it can't tell.
    text = (p['caption'] or '') + ' ' + p['name'].replace('_', ' ')
    for pat, u in ((r'\bmm\b', 'mm'), (r'degree|°|\bangle\b', '°'), (r'\bshare\b|ratio|factor|fraction', 'share'),
                   (r'\bcount\b|number of|\bn\b', 'count'), (r'percent|%', '%')):
        if re.search(pat, text, re.I):
            return u
    # The kit's designs keep sizes in mm (rule DESIGN-6), so a plain number on a slider is taken as mm.
    return 'mm' if p['low'] is not None else ''


def cell(v):
    return str(v).replace('|', '\\|').replace('\n', ' ')


def fmt(v):
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return json.dumps(v) if isinstance(v, str) else str(v)


def ends(p):
    """The values a picture is taken at: the two ends of a range, or each choice of a dropdown (up to 6)."""
    if p['options']:
        return [(fmt(o), o) for o in p['options'][:6]]
    if p['low'] is not None:
        lo, hi = p['low'], p['high']
        return [('low', int(lo) if lo.is_integer() else lo), ('high', int(hi) if hi.is_integer() else hi)]
    return []


def shape(view):
    """Total volume and overall box of the "all" view's meshes, or None when a render failed."""
    if not view or any(not t['result'].ok or not t['mesh'] or not t['mesh']['size'] for t in view):
        return None
    lo = [min(t['mesh']['min'][i] for t in view) for i in range(3)]
    hi = [max(t['mesh']['max'][i] for t in view) for i in range(3)]
    return sum(t['mesh']['volume'] for t in view), lo, hi


def same(a, b):
    if a is None or b is None:
        return False
    return (abs(a[0] - b[0]) <= SAME_SHARE * max(abs(a[0]), 1e-9)
            and all(abs(x - y) <= SAME_MM for x, y in zip(a[1] + a[2], b[1] + b[2])))


def size_text(s):
    return '%s mm' % ' × '.join('%.1f' % (h - l) for l, h in zip(s[1], s[2])) if s else 'not measured'


def range_pictures(path, project, favorites, lay, view_name, jobs, timeout, todo):
    """Renders the design at each end of every favorite. Returns {name: {'changes': bool, 'shots': [(label,
    png or None, size text)], 'failed': [text]}} and the default shape. The pictures to take go on todo,
    as draw() takes them."""
    work = os.path.join(project, 'stl', 'doc')
    pics = os.path.join(project, 'pictures', 'range')
    os.makedirs(pics, exist_ok=True)
    base = shape(scad_parts.export_view(path, os.path.join(work, 'default'), (), timeout, jobs, lay))
    out = {}
    for p in favorites:
        info = {'changes': False, 'shots': [], 'failed': []}
        for label, value in ends(p):
            tag = scad_parts.safe('%s_%s' % (p['name'], label))
            view = scad_parts.export_view(path, os.path.join(work, tag), [(p['name'], value)], timeout, jobs, lay)
            s = shape(view)
            if s is None:
                why = '; '.join(t['result'].why() for t in view if not t['result'].ok) or 'empty mesh'
                info['failed'].append('%s = %s: %s' % (p['name'], fmt(value), why))
                info['shots'].append((label, None, 'failed'))
                continue
            if not same(s, base):
                info['changes'] = True
            info['shots'].append((label, (view, tag), size_text(s)))
        if info['changes']:
            shots = []
            for label, v, size in info['shots']:
                if v is None:
                    shots.append((label, None, size))
                    continue
                view, tag = v
                png = os.path.join(pics, tag + '_' + view_name + '.png')
                todo.append(('range ' + tag, view, png))
                shots.append((label, png, size))
            info['shots'] = shots
        else:
            info['shots'] = [(l, None, s) for l, v, s in info['shots']]
        out[p['name']] = info
    return out, base


def part_pictures(path, project, lay, view_name, jobs, timeout, todo):
    # One picture of each part where it sits in the "all" view, when there is more than one part.
    if len(lay['parts']) < 2:
        return {}
    view = scad_parts.export_view(path, os.path.join(project, 'stl', 'doc', 'parts'), (), timeout, jobs, lay)
    out = {}
    for part in lay['parts']:
        mine = [t for t in view if t['part'] == part]
        png = os.path.join(project, 'pictures', 'part_%s_%s.png' % (scad_parts.safe(part), view_name))
        todo.append(('part ' + part, mine, png))
        out[part] = (png, shape(mine))
    return out


RANGE_LONG = 880  # px: the table shows a range picture 220 px wide; 4 times that stays sharp when clicked


def shot(name, view_name, group):
    # A range picture is a small one in the parameters table, so it's taken smaller than the rest.
    s = {'name': name, 'view': view_name, 'show': [group]}
    if group.startswith('range '):
        s['long'] = RANGE_LONG
    return s


BATCH_BYTES = 200 * 2 ** 20  # STL bytes per page load: a whole range of a big design is gigabytes


def draw(project, todo, view_name, timeout):
    """Takes the pictures on todo, [(group, view, png)], in the viewer: stl/doc/view.json holds a batch of
    groups' STLs, and each picture shows its group alone. Returns {png: error or None} and why none
    could be taken (None when they could)."""
    work = os.path.join(project, 'stl', 'doc')
    good = [(g, [t for t in v if t['result'].ok and os.path.exists(t['stl'])], png) for g, v, png in todo]
    good = [x for x in good if x[1]]
    done = {png: 'nothing to draw' for g, v, png in todo}
    batches, size = [], BATCH_BYTES
    for x in good:
        n = sum(os.path.getsize(t['stl']) for t in x[1])
        if size + n > BATCH_BYTES:
            batches.append([])
            size = 0
        batches[-1].append(x)
        size += n
    shots = os.path.join(work, 'shots')
    for batch in batches:
        parts = [{'name': g, 'children': [scad_parts.view_item(t['part'] + (' ' + t['color'] if t['color'] else ''),
                                                               t, work) for t in v]} for g, v, png in batch]
        with open(os.path.join(work, 'view.json'), 'w', encoding='utf8') as f:
            json.dump({'title': 'project_doc pictures', 'parts': parts}, f, indent=1, ensure_ascii=False)
        made, why = pictures.take(work, shots, [shot('shot%d' % i, view_name, g) for i, (g, v, png) in enumerate(batch)],
                                  timeout=max(600, timeout or 0))
        if why:
            shutil.rmtree(shots, ignore_errors=True)
            return done, why
        for (g, v, png), (made_png, err) in zip(batch, made):
            done[png] = err
            if not err:
                os.makedirs(os.path.dirname(png), exist_ok=True)
                os.replace(made_png, png)
    shutil.rmtree(shots, ignore_errors=True)
    return done, None


def load(path):
    try:
        return json.loads(Path(path).read_text(encoding='utf8'))
    except (OSError, ValueError):
        return None


def thinnest(t):
    # The Printing table's cell for one part's thin.measure() result.
    if not t:
        return 'not measured'
    found = [('wall', t['walls'][0][0]) if t['walls'] else None, ('detail', t['details'][0][0]) if t['details'] else None]
    found = [f for f in found if f]
    if found:
        return ', '.join('%s %.2f mm' % f for f in sorted(found, key=lambda f: f[1]))
    near = [('wall', t['near_walls'][0][0]) if t.get('near_walls') else None,
            ('detail', t['near_details'][0][0]) if t.get('near_details') else None]
    near = [f for f in near if f]
    if near:
        return 'none under %.2f mm; near the nozzle: %s' % (
            thin.LIMIT_MM, ', '.join('%s %.2f mm' % f for f in sorted(near, key=lambda f: f[1])))
    if 'near_walls' in t:
        return 'none under %.2f mm' % thin.NOZZLE_MM
    return 'none under %.2f mm' % thin.LIMIT_MM


def rel(project, path):
    return os.path.relpath(path, project).replace(os.sep, '/')


def write(path, pictures=True, view_name='iso', jobs=None, timeout=scad.TIMEOUT):
    project = os.path.dirname(os.path.abspath(path))
    stem = os.path.splitext(os.path.basename(path))[0]
    readme = os.path.join(project, 'README.md')
    kept, title = kept_blocks(readme)
    d = Doc(kept)
    params = scad_params.read(path)
    favorites = [p for p in params if p['favorite']]
    lay = scad_parts.layout(path)
    run = load(os.path.join(project, 'out', 'last-run.json'))
    test = load(os.path.join(project, 'out', 'last-test.json'))
    sha = scad.sha12(path)
    rng, parts_pics, base = {}, {}, None
    not_drawn = []
    if pictures:
        # Renders from an older version would pile up or be read as current: start from an empty folder.
        shutil.rmtree(os.path.join(project, 'stl', 'doc'), ignore_errors=True)
        todo = []
        rng, base = range_pictures(path, project, favorites, lay, view_name, jobs, timeout, todo)
        parts_pics = part_pictures(path, project, lay, view_name, jobs, timeout, todo)
        drawn, why = draw(project, todo, view_name, timeout)
        if why:
            print('pictures: not drawn: %s' % why)
            not_drawn.append('The pictures were not drawn: %s.' % why)
        for info in rng.values():
            for i, (label, png, size) in enumerate(info['shots']):
                if png and drawn.get(png, 'not drawn'):
                    if not why:
                        info['failed'].append('picture %s: %s' % (os.path.basename(png), drawn.get(png, 'not drawn')))
                    info['shots'][i] = (label, None, size)
        parts_pics = {k: (png if not drawn.get(png, 'not drawn') else None, sz) for k, (png, sz) in parts_pics.items()}
    open_items = list(not_drawn)
    L = ['# %s' % (title or stem.replace('_', ' ').replace('-', ' ').capitalize()), '']

    # What it is
    L += ['## What it is', '', d.hand('about', NOT_YET + ' One paragraph: what it is and what it is for.'), '']
    main = os.path.join(project, 'pictures', '%s_%s.png' % (stem, view_name))
    gallery = os.path.join(project, 'pictures', 'gallery', stem + '.png')
    if os.path.exists(gallery):
        # A gallery collage, when the pictures skill made one, is the better first picture.
        L += ['![%s](%s)' % (stem, rel(project, gallery)), '']
        L += ['*Overall %s (from the last render).*' % size_text(base), ''] if base else []
    elif os.path.exists(main):
        L += ['![%s, %s view, Z up](%s)' % (stem, view_name, rel(project, main)), '',
              '*%s view, Z up. Overall %s (from the last render).*' % (view_name.capitalize(), size_text(base))
              if base else '*%s view, Z up.*' % view_name.capitalize(), '']
    else:
        open_items.append('No main picture yet: run `scad_run.py %s.scad` (it makes pictures/).' % stem)
    L += ['**Spec and setup:**', '', d.hand('spec', NOT_YET + ' What it must do, fit or hold, and where it is used.'),
          '']

    # Where it stands
    L += ['## Where it stands', '', d.hand('stage', NOT_YET + ' The stage, and what is next.'), '']

    # How to change it
    L += ['## How to change it', '']
    if not favorites:
        L += ['The design has no parameters to tune.', '']
    else:
        L += ['Open `%s.scad` in OpenSCAD and change these in the Customizer, or with `-D name=value`.' % stem, '']
        shape_ps = [p for p in favorites if not pictures or rng.get(p['name'], {}).get('changes')]
        small = [p for p in favorites if p not in shape_ps]
        if shape_ps:
            L += ['| Parameter | What it changes | Default | Range | Unit | %s |' % (
                'Pictures at the ends' if pictures else 'Pictures'), '|---|---|---|---|---|---|']
            for p in shape_ps:
                rg = ('%s to %s, step %s' % (fmt(p['low']), fmt(p['high']), fmt(p['step'])) if p['low'] is not None
                      else ', '.join(fmt(o) for o in p['options']) if p['options'] else '')
                pics = []
                for label, png, size in rng.get(p['name'], {}).get('shots', []):
                    if png:
                        pics.append('%s (%s):<br><img src="%s" alt="%s %s" width="220">'
                                    % (label, size, rel(project, png), p['name'], label))
                    else:
                        pics.append('%s: %s' % (label, size))
                L.append('| `%s` | %s | %s | %s | %s | %s |' % (p['name'], cell(p['caption'] or ''), fmt(p['value']), rg,
                                                             unit(p), '<br>'.join(pics) if pics else 'not taken'))
            L.append('')
            if pictures:
                L += ['*Pictures: %s view, Z up; the size under each is the whole design\'s box.*' % view_name, '']
        if small:
            L += ['**Small settings** (no change to the overall shape at the ends of their range): '
                  + '; '.join('`%s` = %s%s' % (p['name'], fmt(p['value']), ' (%s)' % cell(p['caption']) if p['caption'] else '')
                              for p in small) + '.', '']
        if not pictures:
            open_items.append('The pictures at the ends of the ranges were not taken (`--no-pictures`), so the '
                              'table does not split the parameters that change the shape from the small settings.')
        for name, info in rng.items():
            for f in info['failed']:
                open_items.append('At the end of a range the design did not render: %s.' % f)
        missing = [p['name'] for p in favorites if not p['caption']]
        if missing:
            open_items.append('No comment above %s in the script, so the table cannot say what it changes '
                              '(rule DOC-5).' % ', '.join('`%s`' % m for m in missing))

    # How it's built
    L += ["## How it's built", '']
    for part in lay['parts']:
        if len(lay['parts']) > 1:
            L += ['### %s' % part, '']
        L += [d.hand('part:' + part), '']
        png, s = parts_pics.get(part, (None, None))
        if png:
            L += ['![%s](%s)' % (part, rel(project, png)), '', '*%s view, Z up. %s.*' % (view_name.capitalize(), size_text(s)), '']
        cols = lay['colors'][part]
        if cols:
            L += ['Colors: %s.' % ', '.join(cols), '']
    if len(lay['parts']) > 1:
        L += ['**How they go together:**', '', d.hand('assembly', NOT_YET + ' The order, and the hardware.'), '']

    # Why it's like this
    L += ["## Why it's like this", '', d.hand('why', NOT_YET + ' Each reason, linked to `decisions.md` or a rule.'), '']
    if not os.path.exists(os.path.join(project, 'decisions.md')):
        open_items.append('No `decisions.md` yet (rule DOC-1).')

    # Printing
    L += ['## Printing', '']
    if run and run.get('parts'):
        L += ['| Part | Filament | Size (mm) | Volume (cm³) | Pieces | Thinnest, measured |', '|---|---|---|---|---|---|']
        for r in run['parts']:
            if r['color'] is not None:
                continue
            cols = [c for c in run['parts'] if c['part'] == r['part'] and c['color'] is not None]
            fil = (', '.join('%s %s' % (c['color'], '(%.1f cm³)' % (c['volume'] / 1000) if c['volume'] is not None
                                        else '(switched off)') for c in cols)
                   if cols else ', '.join(lay['colors'].get(r['part'], [])) or 'any one')
            L.append('| %s | %s | %s | %s | %s | %s |' % (
                r['part'], fil, ' × '.join('%.1f' % x for x in r['size']) if r['size'] else 'none',
                '%.1f' % (r['volume'] / 1000) if r['volume'] is not None else 'none', r['pieces'], thinnest(r.get('thin'))))
            if r.get('thin') and (r['thin']['walls'] or r['thin']['details']):
                open_items.append('Part %s has spots thinner than %.2f mm, measured on its mesh: %s. A nozzle '
                                  'of 0.4 mm may skip them (rule SCAD-16).' % (r['part'], thin.LIMIT_MM, thin.text(r['thin'])))
        L += ['', '*From the last run, %s. "Thinnest" is measured on each exported mesh (`thin.py`: walls by a ray '
              'straight in, details by the width of each flat face), not taken from the script\'s numbers. Spots '
              'from %.2f mm up to the %.1f mm nozzle are listed as "near the nozzle": a slicer may print them '
              'thinner or leave them out, and a round rod drawn %.1f mm wide lands there too. Above %.1f mm it '
              'says nothing. Grams and time come from a slicer, not from here.*'
              % (run['date'], thin.LIMIT_MM, thin.NOZZLE_MM, thin.NOZZLE_MM, thin.NOZZLE_MM), '']
    L += [d.hand('printing', 'Not printed yet.'), '']

    # Tests
    L += ['## Tests', '']
    if not run:
        L += ['No run yet.', '']
        open_items.append('No run yet: `scad_run.py %s.scad`.' % stem)
    else:
        for rec, what in ((run, 'Last run'), (test, 'Last parameter test') if test and not run.get('test') else (None, None)):
            if not rec:
                continue
            line = '- **%s:** %s, `%s` mode, %s, %.0f s, script `%s`, OpenSCAD %s, BOSL2 %s.' % (
                what, rec['date'], rec['mode'], 'passed' if rec['passed'] else 'FAILED', rec['seconds'], rec['script'],
                rec['openscad'], rec['bosl2'] or 'not found')
            if rec.get('values'):
                line += ' Values: %s.' % ', '.join('%s = %s' % (k, fmt(v)) for k, v in rec['values'].items())
            L.append(line)
            if rec.get('test'):
                t = rec['test']
                L.append('  - Parameter test: stages %s%s; %d trials, %d failed.' % (
                    ', '.join(t['stages']), ' (only %s)' % ', '.join(t['only']) if t.get('only') else '', t['trials'],
                    len(t['failed'])))
                for f in t['failed'][:10]:
                    L.append('  - failed: %s' % cell(f))
            for f in rec['failed'][:10]:
                if not f.startswith('trial '):
                    L.append('  - problem: %s' % cell(f))
            if rec['script'] != sha:
                open_items.append('The script changed after the %s (%s), so its result may not hold now.' % (what.lower(), rec['date']))
        L += ['', 'Every run checks: the fail-fast lint, a clean solid for each part and color (binary STL too), the '
              'colors adding up to the part, no two colors or parts sharing space, thin spots on each mesh, and the '
              'pictures. Details in `out/run.log`.', '',
              '**Without the kit:** these checks and this document come from the cad-apprentice kit '
              '(`openscad/tools/`: `scad_run.py`, `project_doc.py`, `thin.py`), which is not copied into this '
              'folder. Plain OpenSCAD can still render a part, `openscad -D \'part="NAME"\' -o NAME.stl %s.scad`, '
              'and show it. It can\'t rerun the parameter test, the overlap check between parts and colors, the '
              'binary-STL check or the thin-spot measure, and it can\'t rewrite this document. After a change made '
              'without the kit, the numbers here describe the old script (its hash is at the bottom): say which of '
              'them were not checked again.' % stem, '']
        if not test:
            open_items.append('The parameter test has not run: `scad_run.py %s.scad check`.' % stem)

    # Not done
    L += ['## Not done or not checked', '', d.hand('open', 'Nothing open that the agent knows of.'), '']
    if open_items:
        L += ['From the design and its runs:', ''] + ['- ' + o for o in open_items] + ['']
    orphans = d.orphans()
    if orphans:
        L += ['*Kept from before; their part or section is gone:*', '']
        for name, body in sorted(orphans.items()):
            L += ['<!-- hand: %s -->\n%s\n<!-- /hand -->' % (name, body.strip('\n')), '']

    L += ['---', '', 'Script hash: `%s` (first 12 characters of `shasum -a 256 %s.scad`). Update this document '
          'after editing the script: `project_doc.py %s.scad`.' % (sha, stem, stem), '',
          RULE_NAMES, '']
    with open(readme, 'w', encoding='utf8') as f:
        f.write('\n'.join(L))
    return readme, open_items


def check(path):
    """Problems with README.md: missing, stale (hash), sections missing or out of order. [] when fine."""
    project = os.path.dirname(os.path.abspath(path))
    readme = os.path.join(project, 'README.md')
    if not os.path.exists(readme):
        return ['no README.md next to %s (rule DOC-1)' % os.path.basename(path)]
    text = Path(readme).read_text(encoding='utf8')
    out = []
    m = FOOTER.search(text)
    sha = scad.sha12(path)
    if not m:
        out.append('README.md has no script hash in its footer (rule DOC-6)')
    elif m.group(1) != sha:
        out.append('README.md is stale: it was written for script %s, the script is now %s (rule DOC-6)' % (m.group(1), sha))
    heads = [h.strip() for h in re.findall(r'^##\s+(.+)$', text, re.M)]
    found = [s for s in heads if s in SECTIONS]
    for s in SECTIONS:
        if s not in heads:
            out.append('README.md has no "%s" section (rule DOC-2)' % s)
    if found != [s for s in SECTIONS if s in found]:
        out.append('README.md sections are out of order (rule DOC-2): %s' % ', '.join(found))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('scad')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--no-pictures', action='store_true')
    ap.add_argument('--view', default='iso', choices=sorted(pictures.VIEWS))
    ap.add_argument('--jobs', type=int)
    ap.add_argument('--timeout', type=float, default=scad.TIMEOUT)
    a = ap.parse_args()
    if a.check:
        probs = check(a.scad)
        for p in probs:
            print('PROBLEM: ' + p)
        print('DOC STALE' if probs else 'DOC OK')
        sys.exit(1 if probs else 0)
    readme, items = write(a.scad, not a.no_pictures, a.view, a.jobs, a.timeout)
    print('wrote %s' % readme)
    for o in items:
        print('open: ' + o)
    left = [m.group(1) for m in HAND.finditer(Path(readme).read_text(encoding='utf8')) if m.group(2).strip().startswith(NOT_YET)]
    if left:
        print('to write by hand: %s' % ', '.join(left))


if __name__ == '__main__':
    main()
