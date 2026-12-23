"""Parts and colors of a .scad design: export one STL per part and one per color, check them, and check
that no two colors fill the same space (rules SCAD-5 to SCAD-8).

The design lists them in its Hidden tab (see openscad/template/design.scad):
    parts = ["base", "lid"];                                 // every printable part
    colors = [["base", ["white", "red"]], ["lid", ["white"]]]; // the filaments of each part
    pieces = [["lid", 2]];                                   // optional: a part printed as 2 pieces
A design without `parts` is one part, "all". A part without colors is one color.

Usage: scad_parts.py design.scad OUTDIR [-D name=value ...]
  writes OUTDIR/<part>.stl and OUTDIR/<part>_<color>.stl, checks each, prints a JSON report and the
  build_3mf.py command for the 3MF.
"""
import argparse, colorsys, itertools, json, math, os, re, shlex, sys, tempfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scad, scad_params, mesh

BUILD_3MF = str(Path(__file__).resolve().parents[2] / '3dprinting' / 'build_3mf.py')

# OpenSCAD names a few colors that the pictures' and the viewer's light background would hide.
VIEW_COLORS = {'white': '#e9e9e4', 'ivory': '#e9e6d8', 'snow': '#ecebe9'}
# A dark color would hide its part's edges, holes and slots: it shows lifted to this lightness (HLS),
# so black shows as dark grey #4c4c4c. A part's "lighten": false in view-style.json keeps it as printed.
DARK = 0.3
OVERLAP_MM3 = 0.01  # two colors may touch; a shared volume over this is an overlap
TOUCH_MM = 0.05     # two parts may touch: shared space less deep than this on average is a touch, not a clash
# The colors of a part must add up to the whole part within this share (or 0.5 mm³ on small parts).
# 1e-3 let a 728 mm³ knob in an unlisted color slip past a 1000 cm³ part.
ADD_UP_SHARE = 1e-4


def layout(path, text=None):
    """{'parts': [...], 'colors': {part: [...]}, 'pieces': {part: n}, 'groups': {group: [part, ...]}} from
    the design's Hidden tab. groups only sorts the viewer's parts list: a group's parts show under its name.
    text: the design's text as the run read it, in place of the file's."""
    vals = {}
    for a in scad_params.top_level(Path(path).read_text(encoding='utf8') if text is None else text):
        if a['name'] in ('parts', 'colors', 'pieces', 'groups'):
            try:
                vals[a['name']] = scad.parse_value(a['expr'])
            except ValueError:
                raise SystemExit('%s line %d: %s must be a plain list, not a formula' % (path, a['line'], a['name']))
    parts = vals.get('parts') or ['all']
    if not isinstance(parts, list) or not all(isinstance(p, str) for p in parts):
        raise SystemExit('%s: parts must be a list of names, such as ["base", "lid"]' % path)
    colors = {p: [] for p in parts}
    for row in vals.get('colors') or []:
        if not (isinstance(row, list) and len(row) == 2 and row[0] in colors and isinstance(row[1], list)
                and all(isinstance(c, str) for c in row[1])):
            raise SystemExit('%s: each colors row is ["part", ["color", ...]] for a part in parts; %r is not'
                             % (path, row))
        colors[row[0]] = row[1]
    pieces = {p: 1 for p in parts}
    for row in vals.get('pieces') or []:
        if not (isinstance(row, list) and len(row) == 2 and row[0] in pieces):
            raise SystemExit('%s: each pieces row is ["part", count] for a part in parts; %r is not' % (path, row))
        pieces[row[0]] = int(row[1])
    groups, grouped = {}, {}
    rows = vals.get('groups') or []
    if not isinstance(rows, list):
        raise SystemExit('%s: groups is a list of ["group", ["part", ...]] rows; %r is not' % (path, rows))
    for row in rows:
        if not (isinstance(row, list) and len(row) == 2 and isinstance(row[0], str) and row[0].strip()
                and '/' not in row[0]
                and isinstance(row[1], list) and row[1] and all(isinstance(p, str) for p in row[1])):
            raise SystemExit('%s: each groups row is ["group", ["part", ...]], such as ["chassis", ["tire_fl", "tire_fr"]], '
                             'with no "/" in the group\'s name; %r is not' % (path, row))
        g = row[0]
        if g in colors or g in groups:
            raise SystemExit('%s: group "%s" has the name of a part or of another group; rename it' % (path, g))
        for p in row[1]:
            if p not in colors:
                raise SystemExit('%s: group "%s" lists "%s", which is not in parts' % (path, g, p))
            if grouped.get(p) == g:
                raise SystemExit('%s: group "%s" lists "%s" twice' % (path, g, p))
            if p in grouped:
                raise SystemExit('%s: part "%s" is in both group "%s" and group "%s"; a part goes in one'
                                 % (path, p, grouped[p], g))
            grouped[p] = g
        groups[g] = list(row[1])
    names = {}
    for p in parts:
        files = [safe(p)] + (['%s_%s' % (safe(p), safe(c)) for c in colors[p]] if len(colors[p]) > 1 else [])
        for f in files:
            if f in names and names[f] != p:
                raise SystemExit('%s: parts "%s" and "%s" would both write %s.stl; rename one' % (path, names[f], p, f))
            names[f] = p
    return {'parts': parts, 'colors': colors, 'pieces': pieces, 'groups': groups}


def safe(name):
    return re.sub(r'[^A-Za-z0-9_.-]+', '_', name)


def blank(t):
    """True when one color of a part rendered empty and nothing else went wrong: a switch turned that color
    off (a stripe set to "no"). That is fine; an empty whole part is not."""
    r = t['result']
    return bool(t['color']) and r.empty and not r.timed_out and not r.warnings  # OpenSCAD exits 1 on empty


def export(path, outdir, defines=(), timeout=scad.TIMEOUT, jobs=None, colors=True, lay=None, text=None):
    """Renders every part, and every color of a part with more than one. Returns a list of dicts:
    part, color (None for the whole part), stl, result (scad.Result), mesh (mesh.check or None).
    text: the design's text to render through stdin, in place of the file's."""
    lay = lay or layout(path, text)
    os.makedirs(outdir, exist_ok=True)
    todo = []
    for p in lay['parts']:
        d = list(defines) + ([('part', p)] if p != 'all' else [])
        todo.append(dict(part=p, color=None, stl=os.path.join(outdir, safe(p) + '.stl'), defines=d))
        cs = lay['colors'][p]
        if colors and len(cs) > 1:
            for c in cs:
                todo.append(dict(part=p, color=c, stl=os.path.join(outdir, '%s_%s.stl' % (safe(p), safe(c))),
                                 defines=d + [('$color_only', c)]))

    def one(t):
        t['result'] = scad.run(path, t['stl'], defines=t['defines'], timeout=timeout, text=text)
        t['mesh'] = None
        t['empty'] = blank(t)
        if t['result'].ok:
            # A color alone may be several pieces (stripes); only the whole part has a piece count.
            want = lay['pieces'][t['part']] if t['color'] is None else None
            t['mesh'] = mesh.check(t['stl'], want)
            cs = lay['colors'].get(t['part'], [])
            if colors and t['color'] is None and len(cs) == 1:
                t['paint'] = one_color(t, cs[0])
        return t

    def one_color(t, c):
        # A part with one color is exported whole, so check here that all of it is painted that color
        # (rule SCAD-6): painted another color or left unpainted, the volumes differ.
        stl = t['stl'][:-4] + '.paint-check.stl'
        try:
            r = scad.run(path, stl, defines=t['defines'] + [('$color_only', c)], timeout=timeout, text=text)
            if r.empty:
                return 'nothing in it is painted "%s", its color in colors (rule SCAD-6)' % c
            if not r.ok:
                return 'could not check that it is all painted "%s": %s' % (c, r.why())
            v, whole = mesh.volume(stl), t['mesh']['volume']
            if abs(v - whole) > max(0.5, ADD_UP_SHARE * whole):
                return ('only %.1f of its %.1f mm³ is painted "%s", its color in colors; the rest is painted '
                        'another color or not at all (rule SCAD-6)' % (v, whole, c))
            return ''
        finally:
            if os.path.exists(stl):
                os.remove(stl)

    with ThreadPoolExecutor(jobs or os.cpu_count() or 4) as ex:
        return list(ex.map(one, todo))


def view_files(lay, only=None):
    """(part, color, file name) of each STL in the "all" view, for the parts in only (all when None)."""
    files = []
    for p in lay['parts']:
        if only is not None and p not in only:
            continue
        for c in (lay['colors'][p] if len(lay['colors'][p]) > 1 else [None]):
            files.append((p, c, safe(p) + ('_' + safe(c) if c else '') + '.stl'))
    return files


def export_view(path, outdir, defines=(), timeout=scad.TIMEOUT, jobs=None, lay=None, done=None, only=None,
                text=None):
    """Each part where it sits in the "all" view, one STL per color, for the viewer and the pictures:
    part=all with $part_only and $color_only. Returns dicts: part, color, stl, result, mesh (and pose, for
    a design with joints). A one-part design without joints reuses the print STLs from done (the same
    render). only: just these parts. text: the design's text to render through stdin."""
    lay = lay or layout(path, text)
    # A design with joints draws its moving parts at the zero pose (rule SCAD-34): each entry gets the
    # pose of the run's driver values as 'pose', for the pictures and the parts check.
    ranges = joint_ranges(path, defines, text=text)
    extra = [] if ranges is None else [('$unposed', True), ('$drivers', [[n, d['min'], d['max']]
                                                                         for n, d in ranges.items()])]
    if lay['parts'] == ['all'] and done and ranges is None:
        cols = [t for t in done if t['color'] and not t.get('empty')]
        return paint(path, cols or [t for t in done if t['color'] is None], text=text)
    os.makedirs(outdir, exist_ok=True)
    todo = []
    for p, c, name in view_files(lay, only):
        base = list(defines) + extra + ([('$part_only', p)] if p != 'all' else [])
        todo.append(dict(part=p, color=c or (lay['colors'][p] or [None])[0], stl=os.path.join(outdir, name),
                         defines=base + ([('$color_only', c)] if c else [])))

    def one(t):
        t['result'] = scad.run(path, t['stl'], defines=t['defines'], timeout=timeout, text=text)
        t['mesh'] = mesh.check(t['stl'], None) if t['result'].ok else None
        t['empty'] = blank(t)
        return t

    # A color switched off is left out of the view.
    with ThreadPoolExecutor(jobs or os.cpu_count() or 4) as ex:
        view = paint(path, [t for t in ex.map(one, todo) if not t['empty']], text=text, groups=lay.get('groups'))
    if ranges is not None:
        table = view_table(view, ranges, lay['parts'])[0]
        for t in view:
            t['pose'] = part_pose(table, t['part'])
            t['moving'] = t['part'] in table['moving']
    return view


def view_color(color, lighten=True):
    """The color a part shows in, in the pictures and the viewer: its print color, but white a little
    grey so it shows on the white page, and a dark color lifted to DARK so its edges show.
    lighten=False keeps a dark color as it prints. A color that isn't a known name or #hex stays."""
    if not color:
        return None
    if color.lower() in VIEW_COLORS:
        return VIEW_COLORS[color.lower()]
    if not lighten:
        return color
    try:
        from PIL import ImageColor
        rgba = ImageColor.getrgb(color)
    except (ImportError, ValueError):
        return color
    h, l, s = colorsys.rgb_to_hls(*(x / 255 for x in rgba[:3]))
    if l >= DARK:
        return color
    lifted = [round(x * 255) for x in colorsys.hls_to_rgb(h, DARK, s)] + list(rgba[3:])
    return '#' + ''.join('%02x' % x for x in lifted)


def keep_dark(project):
    """The part paths ("frame", "frame / black") whose entry in the project's view-style.json has
    "lighten": false: their dark colors show as they print. An entry for a part covers its colors.
    A missing or broken file keeps nothing (the viewer says what's wrong with it)."""
    try:
        with open(os.path.join(project, 'view-style.json'), encoding='utf8') as f:
            style = json.load(f)
    except (OSError, ValueError):
        return set()
    if not isinstance(style, dict):
        return set()
    return {p for p, s in style.items() if isinstance(s, dict) and s.get('lighten') is False}


def paint(path, view, text=None, groups=None):
    """Gives each view entry its view_color, by its path in the viewer's list: the part's name (the
    design's title for "all"), and the part's name / the color when the part has more than one. groups
    (layout's): a part in one has the group's name before its own, and the group's entry covers it.
    text: taken so every step of a run gets the run's text; the colors come from the file's name and
    view-style.json, never from the design's text."""
    keep = keep_dark(os.path.dirname(os.path.abspath(path)))
    title = os.path.splitext(os.path.basename(path))[0].replace('_', ' ')
    in_group = {p: g for g, ps in (groups or {}).items() for p in ps}
    for t in view:
        name = title if t['part'] == 'all' else t['part']
        g = in_group.get(t['part'])
        paths = {name} if g is None else {g, '%s / %s' % (g, name)}
        name = name if g is None else '%s / %s' % (g, name)
        if sum(u['part'] == t['part'] for u in view) > 1:
            paths.add('%s / %s' % (name, t['color']))
        t['view_color'] = view_color(t['color'], not keep & paths)
    return view


def shown_color(t):
    """A view entry's view color (from paint), or its print color made into one."""
    return t['view_color'] if 'view_color' in t else view_color(t['color'])


def picture_scene(view, scene):
    """Writes a .scad that imports the view STLs in their colors: clean pictures, no preview speckles.
    Paths are relative to the scene file, so it holds no account name and still loads when the folder moves.
    A moving part's STLs, drawn at the zero pose, are moved to the pose of the view's driver values."""
    here = os.path.dirname(os.path.abspath(scene))
    with open(scene, 'w') as f:
        for t in view:
            if not (t['result'].ok and os.path.exists(t['stl'])):
                continue
            imp = moved(t, 'import(%s);' % json.dumps(os.path.relpath(os.path.abspath(t['stl']), here)))
            c = shown_color(t)
            f.write(('color(%s) %s\n' % (json.dumps(c), imp)) if c else imp + '\n')
    return scene


def problems(done):
    """Plain-words problems from export(): failed renders, bad meshes, colors that don't add up."""
    out = []
    for t in done:
        what = t['part'] + (' in %s' % t['color'] if t['color'] else '')
        if t.get('empty'):
            continue
        if not t['result'].ok:
            out.append('%s: %s' % (what, t['result'].why()))
        elif t['mesh']['problems']:
            out.append('%s: %s' % (what, '; '.join(t['mesh']['problems'])))
        if t.get('paint'):
            out.append('%s: %s' % (what, t['paint']))
    by = {}
    for t in done:
        if t['mesh'] or t.get('empty'):
            by.setdefault(t['part'], {})[t['color']] = t['mesh']['volume'] if t['mesh'] else 0.0
    for part, v in by.items():
        if None in v and len(v) > 1:
            total = sum(x for c, x in v.items() if c is not None)
            if abs(total - v[None]) > max(0.5, ADD_UP_SHARE * v[None]):
                out.append('%s: its colors add up to %.1f mm³ but the part is %.1f mm³. Something is painted in a '
                           'color not in colors, or not painted and so in every color (rule SCAD-6)'
                           % (part, total, v[None]))
    return out


def overlaps(done, workdir, timeout=scad.TIMEOUT, jobs=None):
    """Every pair of colors in a part, intersected: [(part, a, b, mm³)] for each pair over OVERLAP_MM3."""
    by = {}
    for t in done:
        if t['color'] and t['result'].ok:
            by.setdefault(t['part'], []).append(t)
    pairs = [(p, a, b) for p, ts in by.items() for a, b in itertools.combinations(ts, 2)]

    def one(x):
        p, a, b = x
        fd, w = tempfile.mkstemp(suffix='.scad', dir=workdir)
        os.close(fd)
        with open(w, 'w') as f:
            f.write('intersection() { import(%s); import(%s); }\n'
                    % (json.dumps(os.path.abspath(a['stl'])), json.dumps(os.path.abspath(b['stl']))))
        out = w[:-5] + '.stl'
        try:
            r = scad.run(w, out, timeout=timeout)
            if r.empty:     # nothing in common: no overlap
                return (p, a['color'], b['color'], 0.0, '')
            if not r.ok:    # the check couldn't run: say so, never count it as no overlap (rule BASIC-7)
                return (p, a['color'], b['color'], None, r.why())
            return (p, a['color'], b['color'], abs(mesh.volume(out)), '')
        finally:
            for f in (w, out):
                if os.path.exists(f):
                    os.remove(f)

    with ThreadPoolExecutor(jobs or os.cpu_count() or 4) as ex:
        return [x for x in ex.map(one, pairs) if x[3] is None or x[3] > OVERLAP_MM3]


def overlap_problems(done, workdir, timeout=scad.TIMEOUT, jobs=None):
    """The overlap check's findings as problem lines (rule SCAD-7), a run that failed included."""
    out = []
    for p, a, b, v, why in overlaps(done, workdir, timeout, jobs):
        if v is None:
            out.append('%s: could not check whether %s and %s overlap: %s (rule SCAD-7)' % (p, a, b, why))
        else:
            out.append('%s: %s and %s share %.2f mm³; two filaments cannot fill one spot (rule SCAD-7)' % (p, a, b, v))
    return out


FIT_DEEP = 1.5      # a fit's shared space may run this many times its declared depth (+ TOUCH_MM) on average
FIT_SHALLOW = 3.0   # ...and no shallower than its depth over this (a sliver averages ~2/3 of its deepest point)
FIT_MIN = 0.1       # a squeeze below this is a touch: under what a printer makes, and the check can't see it


def declared_fits(view, lay=None):
    """The fits the design declares with echo("FIT", "part", "part", mm): parts meant to press into each
    other where they sit in "all" (a press fit, arms that bend round a post), mm being how deep, such as
    the squeeze. Returns ({(a, b): mm} with a < b, [problem lines]). Read from the "all" view's runs, so at
    the round's values."""
    parts = set((lay or {}).get('parts') or [t['part'] for t in view])
    found, probs = {}, []
    for t in view:
        if not t['result'].ok or not hasattr(t['result'], 'echoes'):
            continue
        for e in scad.echoes(t['result'], 'FIT'):
            ok = (len(e) >= 3 and isinstance(e[0], str) and isinstance(e[1], str) and e[0] != e[1]
                  and e[0] in parts and e[1] in parts and isinstance(e[2], (int, float))
                  and not isinstance(e[2], bool) and math.isfinite(e[2]) and e[2] >= FIT_MIN)
            if not ok:
                line = ('echo("FIT", %s) is not a fit: write echo("FIT", "part", "other part", mm) with two '
                        'different parts from parts and how deep they press in per side, at least %g mm '
                        '(less is a touch a printer can\'t make) (rule SCAD-7)'
                        % (', '.join(json.dumps(x) for x in e), FIT_MIN))
                if line not in probs:
                    probs.append(line)
                continue
            key = tuple(sorted(e[:2]))
            if key in found and found[key] != float(e[2]):
                line = ('the fit of %s and %s is declared twice, %g mm and %g mm: keep one echo("FIT") for the '
                        'pair (rule SCAD-7)' % (key[0], key[1], found[key], float(e[2])))
                if line not in probs:
                    probs.append(line)
            found[key] = float(e[2])
    return found, probs


def shared(a, b, workdir, timeout=scad.TIMEOUT):
    """The space two solids share, each given as OpenSCAD text (a union() of imports): (mm³, how deep it goes
    on average in mm, its box [min, max] or None, ''), or (None, None, None, why) when the run failed."""
    fd, w = tempfile.mkstemp(suffix='.scad', dir=workdir)
    os.close(fd)
    with open(w, 'w') as f:
        f.write('intersection() { %s %s }\n' % (a, b))
    out = w[:-5] + '.stl'
    try:
        r = scad.run(w, out, timeout=timeout)
        if r.empty:     # nothing in common
            return 0.0, 0.0, None, ''
        if not r.ok:    # the check couldn't run: say so, never count it as no overlap (rule BASIC-7)
            return None, None, None, r.why()
        v = abs(mesh.volume(out))
        # How deep the shared space goes on average: a slab d deep has volume d·A/2 for surface A.
        # Parts that only touch (an eps into each other) share a thin skin, below what a printer makes.
        ar = mesh.area(out)
        box = r.box()
        return v, 2 * v / ar if ar else 0.0, [box[0], box[1]] if box else None, ''
    finally:
        for f in (w, out):
            if os.path.exists(f):
                os.remove(f)


def where(box):
    """Where a shared space is, for a problem line: ' (between x 1 and 3, y 2 and 6, z 8 and 10)', or ''.
    One box round all of it, so two clashes far apart give one wide box."""
    if not box:
        return ''
    return ' (between %s)' % ', '.join('%s %s and %s' % (n, '%g' % round(lo, 1), '%g' % round(hi, 1))
                                       for n, lo, hi in zip('xyz', box[0], box[1]))


def part_overlaps(view, workdir, timeout=scad.TIMEOUT, jobs=None, fits=None, notes=None, lay=None, text=None):
    """Every pair of parts where they sit in the "all" view, intersected: problem lines for each pair
    sharing over OVERLAP_MM3 and more than TOUCH_MM deep, or one the check couldn't run (rule SCAD-7).
    Parts printed apart that share space in "all" don't fit together. A moving part is checked at the pose
    of the view's driver values (its entries' 'pose', from export_view).
    A declared fit (declared_fits; fits overrides) is the other way round: its two parts must press into
    each other, no deeper than FIT_DEEP times its depth. A fit lost is a problem, so clearing the overlap
    never fixes it. notes, a list, gets a line for each fit that holds. text: taken so every step of a
    run gets the run's text; the check reads the view's STLs and their echoes, never the design."""
    by = {}
    for t in view:
        if t['result'].ok and t['part'] != 'all':
            by.setdefault(t['part'], []).append(t)
    probs = []
    if fits is None:
        fits, probs = declared_fits(view, lay)
    for a, b in sorted(fits):
        if a not in by or b not in by:
            probs.append('the fit of %s and %s can\'t be checked: %s isn\'t in the "all" view (rule SCAD-7)'
                         % (a, b, b if a in by else a))
    pairs = list(itertools.combinations(sorted(by), 2))

    def one(x):
        a, b = x
        fit = fits.get(x)
        imp = lambda ts: 'union() { %s }' % ' '.join(moved(t, 'import(%s);' % json.dumps(os.path.abspath(t['stl'])))
                                                       for t in ts)
        v, deep, box, why = shared(imp(by[a]), imp(by[b]), workdir, timeout)
        if v is None:
            return 'could not check whether parts %s and %s overlap: %s (rule SCAD-7)' % (a, b, why), None
        clash = v > OVERLAP_MM3 and deep > TOUCH_MM
        if fit is None:
            if clash:
                return ('parts %s and %s share %.2f mm³, about %.2f mm deep, where they sit in "all"%s: printed '
                        'apart they would not fit, printed together the slicer gives that space to one of them. '
                        'Cut a socket in one for the other, or move it clear. If they are meant to press '
                        'together (a press fit, arms that bend round a post), declare it: '
                        'echo("FIT", "%s", "%s", squeeze) (rule SCAD-7)' % (a, b, v, deep, where(box), a, b)), None
            return None, None
        if not clash:
            # A fit holds at the file's pose (rule SCAD-34): a driver set open in the file pulls it apart.
            held = (', or a driver holds them apart: keep it at its closed value in the file (rule SCAD-34)'
                    if any(t.get('moving') for t in by[a] + by[b]) else '')
            return ('parts %s and %s are a declared fit (%.2f mm) but no longer press into each other where '
                    'they sit in "all": the grip is gone. Never clear a declared fit to pass a check; set its '
                    'depth, or drop the FIT echo if the design changed (rule SCAD-7)%s' % (a, b, fit, held)), None
        if deep > FIT_DEEP * fit + TOUCH_MM:
            return ('parts %s and %s share %.2f mm³, about %.2f mm deep where they sit in "all": deeper than '
                    'their declared fit of %.2f mm, so more than the fit presses in. Find what else of one '
                    'sits in the other (rule SCAD-7)' % (a, b, v, deep, fit)), None
        if deep < fit / FIT_SHALLOW:
            return ('parts %s and %s press only about %.2f mm into each other where they sit in "all", far '
                    'less than their declared fit of %.2f mm: the grip is mostly gone, or the squeeze was given '
                    'across the diameter (it is per side). Set the depth they really press in (rule SCAD-7)'
                    % (a, b, deep, fit)), None
        return None, ('fit: %s and %s press %.2f mm into each other on average, declared %.2f mm, as '
                      'designed (rule SCAD-7)' % (a, b, deep, fit))

    with ThreadPoolExecutor(jobs or os.cpu_count() or 4) as ex:
        res = list(ex.map(one, pairs))
    if notes is not None:
        notes += [n for _, n in res if n]
    return probs + [x for x, _ in res if x]


MOVING_TAB = 'moving parts'   # the Customizer tab the drivers sit in, first in the file (rule SCAD-34)
FAR = 1e6                     # a number of the joint table this big or more (a pivot a kilometer away) is a slip


def driver_ranges(params, defines=()):
    """{name: {min, max, step, value}} for each ranged parameter in the /* [Moving parts] */ tab: the
    drivers the kit hands the design as $drivers (rule SCAD-34). A -D value wins over the file's."""
    given = dict(defines)
    out = {}
    for p in params:
        if (p['tab'] or '').lower() == MOVING_TAB and p['low'] is not None and p['high'] is not None:
            out[p['name']] = {'min': tidy(p['low']), 'max': tidy(p['high']), 'step': tidy(p['step'] or 1),
                              'value': tidy(given.get(p['name'], p['value']))}
    return out


def tidy(x):
    # A whole float as an int, so the table reads [0, 1, 0], not [0.0, 1.0, 0.0].
    return int(x) if isinstance(x, float) and x.is_integer() else x


def joined(t):
    """A number the JOINT echo split in three, [i, j, k], back to i + j/1e6 + k/1e12; None when t isn't one."""
    if not (isinstance(t, list) and len(t) == 3 and all(isinstance(x, (int, float)) and not isinstance(x, bool)
                                                      for x in t)):
        return None
    # Rounded to the last place the split keeps, so 27.5 doesn't come back as 27.500000000000004.
    return tidy(round(t[0] + t[1] * 1e-6 + t[2] * 1e-12, 12))


def joint_table(echoes, ranges, parts, file_values=True):
    """The joint table from one run's echoes (JOINT, ON_JOINT and NOT_TOGETHER lines, rule SCAD-34):
    ({'joints': [...], 'moving': {...}, 'drivers': {...}, 'not_together': [...]}, [problem lines]).
    ranges is driver_ranges(); parts is the design's parts list. file_values: the drivers' values are the
    file's, so one outside its range or inside a NOT_TOGETHER is a problem; a preview's are the person's."""
    probs = []
    say = lambda line: probs.append(line) if line not in probs else None
    rows, on = [], {}
    for e in echoes:
        if len(e) == 1 and isinstance(e[0], str) and re.match(r'\s*"(JOINT|NOT_TOGETHER)"', e[0]):
            # read_echo keeps a line with nan or inf as one piece of text.
            m = re.match(r'\s*"JOINT",\s*"[^"]*",\s*"((?:\\.|[^"\\])*)"', e[0])
            say(('joint "%s": a number in its row is not finite (nan or inf): its pivot, axis or curve divides by '
                 'zero somewhere (rule SCAD-34)' % m.group(1)) if m else
                'a NOT_TOGETHER echo holds a number that is not finite (nan or inf) (rule SCAD-34)')
            continue
        if not e or e[0] not in ('JOINT', 'ON_JOINT'):
            continue
        if e[0] == 'ON_JOINT':
            if len(e) == 3 and all(isinstance(x, str) for x in e[1:]):
                on.setdefault(e[1], [])
                if e[2] not in on[e[1]]:
                    on[e[1]].append(e[2])
            continue
        row = joint_row(e)
        if isinstance(row, str):
            say(row)
        else:
            rows.append(row)

    names = [r['name'] for r in rows]
    for n in sorted({n for n in names if names.count(n) > 1}):
        say('two joints are named "%s": each hinge() and slide() needs a name of its own (rule SCAD-34)' % n)
    by_name = {r['name']: r for r in rows}
    for r in rows:
        if r['curve'] == 'no range':
            say('joint "%s" is moved by %s, which has no range in the /* [Moving parts] */ tab: write %s = 0; '
                '// [min:max] there (rule SCAD-34)' % (r['name'], r['by'], r['by']))
        elif not isinstance(r['curve'], list):
            say('joint "%s" has no curve: paste the joint helpers again from openscad/template/joints.scad '
                '(rule SCAD-34)' % r['name'])
        elif any(not math.isfinite(v) for p in r['curve'] for v in p):
            say('joint "%s": its curve is not finite (nan or inf) somewhere in its driver\'s range (rule SCAD-34)'
                % r['name'])
            r['curve'] = None       # said: nothing reads it (curve_at would)
        elif any(b[0] <= a[0] for a, b in zip(r['curve'], r['curve'][1:])) or len(r['curve']) < 2:
            say('joint "%s": its curve\'s driver values don\'t rise, so %s\'s range is empty or runs '
                'backwards (rule SCAD-34)' % (r['name'], r['by']))
            r['curve'] = None
        if r['parent'] and r['parent'] not in by_name:
            say('joint "%s" hangs on "%s", which is no joint: $joint is set only by hinge() and slide() '
                '(rule SCAD-34)' % (r['name'], r['parent']))
        if any(abs(v) >= FAR for v in r['axis'] + r['pivot']):
            say('joint "%s": its pivot or axis has a number of a million or more (a pivot a kilometer away): '
                'a slip in the units? (rule SCAD-34)' % r['name'])

    def chain(j):
        # The joint and every joint it hangs on, innermost first.
        out = []
        while j in by_name and j not in out:
            out.append(j)
            j = by_name[j]['parent']
        return out

    moving = {}
    for p, js in on.items():
        if len(js) > 1:
            say('part %s is on %s: a part is one rigid body, on one joint or none. Put all of it in one '
                'in_part("%s") inside one joint (rule SCAD-34)'
                % (p, ' and '.join('joint "%s"' % j if j else 'no joint' for j in js), p))
            continue
        if js[0]:
            c = chain(js[0])
            moving[p] = {'joint': js[0], 'grip': by_name[c[-1]]['by'] if c else None}
            if p not in parts:
                say('part %s hangs on joint "%s" but is not in parts (rule SCAD-34)' % (p, js[0]))
    carried = {j for js in on.values() for x in js for j in chain(x)}
    for r in rows:
        if r['name'] not in carried:
            say('joint "%s" has no part on it or under it: put the part in in_part("name") in its children '
                '(rule SCAD-34)' % r['name'])
    if rows and list(parts) == ['all']:
        say('the design has joints but only the part "all": a moving piece is a part of its own, listed in parts '
            '(rule SCAD-34)')

    drivers = {}
    for d in [d for d in ranges if any(r['by'] == d for r in rows)]:
        driving = [r['name'] for r in rows if r['by'] == d and r['driving']]
        if len(driving) != 1:
            say('%s has %s: exactly one of its joints takes it straight, with no %s function, and the others '
                'follow it (rule SCAD-34)' % (d, 'no driving joint' if not driving else '%d driving joints (%s)'
                                              % (len(driving), ', '.join(driving)), 'angle or distance'))
        value = by_name[driving[0]]['value'] if len(driving) == 1 else None
        drivers[d] = dict(ranges[d], value=ranges[d]['value'] if value is None else value,
                          joint=driving[0] if len(driving) == 1 else None, rebuild=False)
        # The table poses a driver only inside its range, while OpenSCAD draws the value it's given.
        x = drivers[d]
        if file_values and all(isinstance(x[k], (int, float)) and not isinstance(x[k], bool)
                               for k in ('value', 'min', 'max')) and not x['min'] <= x['value'] <= x['max']:
            say('%s = %s is outside its range %s to %s in the Moving parts tab: widen the range to the '
                'object\'s, or set a value inside it (rule SCAD-34)'
                % (d, scad.literal(x['value']), scad.literal(x['min']), scad.literal(x['max'])))

    not_together = []
    for e in echoes:
        if not e or e[0] != 'NOT_TOGETHER':
            continue
        box = not_together_box(e)
        if box is None:
            say('echo(%s) is not a NOT_TOGETHER: write echo("NOT_TOGETHER", "driver", [from, to], '
                '"other_driver", [from, to]) with two different drivers (rule SCAD-34)'
                % ', '.join(json.dumps(x) for x in e))
            continue
        ok = True
        for n, lo, hi in box:
            if n not in drivers:
                say('NOT_TOGETHER names %s, which moves no joint: a NOT_TOGETHER names two drivers '
                    '(rule SCAD-34)' % n)
                ok = False
            elif lo < drivers[n]['min'] or hi > drivers[n]['max']:
                say('NOT_TOGETHER gives %s [%g, %g], outside its range [%g, %g] (rule SCAD-34)'
                    % (n, lo, hi, drivers[n]['min'], drivers[n]['max']))
                ok = False
        not_together.append(box)
        if file_values and ok and all(lo <= drivers[n]['value'] <= hi for n, lo, hi in box):
            say('the file\'s values sit inside NOT_TOGETHER %s %s and %s %s, a state the object never takes: '
                'set the file\'s values outside it (rule SCAD-34)'
                % (box[0][0], [box[0][1], box[0][2]], box[1][0], [box[1][1], box[1][2]]))
    table = {'joints': [{k: r[k] for k in ('name', 'kind', 'parent', 'axis', 'pivot', 'by', 'driving', 'curve')}
                        for r in rows],
             'moving': moving, 'drivers': drivers, 'not_together': not_together}
    return table, probs


def joint_row(e):
    """One JOINT echo as a dict, its split numbers joined; or a problem line when it isn't what joints.scad
    writes: ["JOINT", kind, name, parent, axis, pivot, by, driving, t, value, curve]."""
    bad = 'a JOINT echo is not what openscad/template/joints.scad writes: %s. Paste the helpers again (rule SCAD-34)'
    if len(e) != 11 or not all(isinstance(e[i], str) for i in (1, 2, 3, 6)) or not isinstance(e[7], bool) \
            or e[1] not in ('revolute', 'prismatic'):
        return bad % json.dumps(e)[:200]
    axis = [joined(t) for t in e[4]] if isinstance(e[4], list) else None
    pivot = [joined(t) for t in e[5]] if isinstance(e[5], list) else None
    value = joined(e[9])
    if not axis or len(axis) != 3 or None in axis or not pivot or len(pivot) != 3 or None in pivot or value is None:
        return bad % json.dumps(e)[:200]
    curve = e[10]
    if isinstance(curve, list):
        pts = [[joined(t) for t in p] if isinstance(p, list) and len(p) == 2 else [None] for p in curve]
        curve = pts if all(None not in p and len(p) == 2 for p in pts) else None
    return {'name': e[2], 'kind': e[1], 'parent': e[3], 'axis': axis, 'pivot': pivot, 'by': e[6],
            'driving': e[7], 'value': value, 'curve': curve}


def not_together_box(e):
    """["NOT_TOGETHER", "a", [lo, hi], "b", [lo, hi]] as [["a", lo, hi], ["b", lo, hi]], or None when it
    isn't one (two different drivers, each with a range that doesn't run backwards)."""
    num = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)
    if len(e) != 5 or not isinstance(e[1], str) or not isinstance(e[3], str) or e[1] == e[3]:
        return None
    box = []
    for n, r in ((e[1], e[2]), (e[3], e[4])):
        if not (isinstance(r, list) and len(r) == 2 and all(num(x) for x in r) and r[0] <= r[1]):
            return None
        box.append([n, tidy(r[0]), tidy(r[1])])
    return box


def joints(path, defines=(), timeout=scad.TIMEOUT, lay=None, params=None, text=None):
    """The design's joint table (rule SCAD-34) from one echo-only run, with $drivers from the ranges of
    its /* [Moving parts] */ tab: (table, [problem lines]); see joint_table(). defines: -D values for the
    run (a driver's value among them sets its value in the table). text: the design's text to render."""
    lay = lay or layout(path, text)
    ranges = driver_ranges(params if params is not None else scad_params.read(path, text), defines)
    fd, out = tempfile.mkstemp(suffix='.echo', prefix='scad-joints-')
    os.close(fd)
    try:
        r = scad.run(path, out, defines=list(defines) + [('$drivers', [[n, d['min'], d['max']]
                                                                        for n, d in ranges.items()])],
                     timeout=timeout, text=text)
    finally:
        if os.path.exists(out):
            os.remove(out)
    if not r.ok:
        return ({'joints': [], 'moving': {}, 'drivers': {}, 'not_together': []},
                ['could not read the joint table: %s (rule SCAD-34)' % r.why()])
    return joint_table(r.echoes, ranges, lay['parts'])


def has_joints(path, text=None):
    """True when the design calls hinge() or slide() (rule SCAD-34). text: the design's text, when given."""
    import scad_lint   # here, not at the top: scad_lint imports this module
    bare = scad_lint.no_comments(Path(path).read_text(encoding='utf8') if text is None else text)
    return any(c['name'] in scad_lint.JOINT_ARGS for c in scad_lint.statements(bare))


def joint_ranges(path, defines=(), params=None, text=None):
    """driver_ranges() of a design with joints, or None for a design without: a view run of one with joints
    gets $unposed=true and $drivers from these (rule SCAD-34). text: the design's text, when given."""
    if not has_joints(path, text):
        return None
    return driver_ranges(params if params is not None else scad_params.read(path, text), defines)


def view_table(view, ranges, parts, moving=None, file_values=True):
    """The joint table from the runs of export_view (see joint_table()): (table, [problem lines]). Every run
    echoes every JOINT and NOT_TOGETHER, so they come from one run, and each part's ON_JOINT from the run
    that drew it. moving: the last table's moving, for the parts these runs didn't draw (live:a,b).
    file_values: see joint_table()."""
    ok = [t for t in view if t['result'].ok and hasattr(t['result'], 'echoes')]
    if not ok:
        return ({'joints': [], 'moving': {}, 'drivers': {}, 'not_together': []},
                ['could not read the joint table: no view STL rendered (rule SCAD-34)'])
    echoes = [e for e in ok[0]['result'].echoes if not (e and e[0] == 'ON_JOINT')]
    echoes += [e for t in ok for e in t['result'].echoes if e and e[0] == 'ON_JOINT']
    drawn = {t['part'] for t in ok}
    echoes += [['ON_JOINT', p, m['joint']] for p, m in (moving or {}).items() if p not in drawn]
    return joint_table(echoes, ranges, parts, file_values)


TABLE_KEYS = ('joints', 'moving', 'drivers', 'not_together')


def curve_at(curve, x):
    """A joint's angle or travel at driver value x: its curve read straight between points and held at
    its ends, as OpenSCAD's lookup() does. The curve is one joint_table() let through: two points or
    more, its x rising."""
    if x <= curve[0][0]:
        return curve[0][1]
    for (x0, y0), (x1, y1) in zip(curve, curve[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return curve[-1][1]


IDENTITY = [[1.0 if i == j else 0.0 for j in range(4)] for i in range(4)]


def matmul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def joint_matrix(row, value):
    """The 4x4 matrix of one joint of the table at its driver's value: T(pivot)·R(axis, curve(value))·T(−pivot)
    for a hinge (degrees, right-handed about the axis, as OpenSCAD's rotate(a, v)), T(axis·curve(value))
    for a slide. A joint with no curve stays put."""
    if not isinstance(row['curve'], list):
        return [r[:] for r in IDENTITY]
    q = curve_at(row['curve'], value)
    n = math.sqrt(sum(x * x for x in row['axis']))
    k = [x / n for x in row['axis']]
    if row['kind'] == 'prismatic':
        m = [r[:] for r in IDENTITY]
        for i in range(3):
            m[i][3] = k[i] * q
        return m
    c, s = math.cos(math.radians(q)), math.sin(math.radians(q))
    x, y, z = k
    r = [[c + x * x * (1 - c), x * y * (1 - c) - z * s, x * z * (1 - c) + y * s],
         [y * x * (1 - c) + z * s, c + y * y * (1 - c), y * z * (1 - c) - x * s],
         [z * x * (1 - c) - y * s, z * y * (1 - c) + x * s, c + z * z * (1 - c)]]
    p = row['pivot']
    return [r[i] + [p[i] - sum(r[i][j] * p[j] for j in range(3))] for i in range(3)] + [[0.0, 0.0, 0.0, 1.0]]


def part_pose(table, part, values=None):
    """The 4x4 matrix that moves a part from its zero pose to the pose of the drivers' values: its joint's
    matrix after those of the joints it hangs on, outermost first. values: {driver: value}, each driver
    not in it at its value in the table. None for a part on no joint, or one its joints leave in place."""
    if part not in table['moving']:
        return None
    vals = {d: x['value'] for d, x in table['drivers'].items()}
    vals.update(values or {})
    by_name = {r['name']: r for r in table['joints']}
    chain, j = [], table['moving'][part]['joint']
    while j in by_name and j not in chain:
        chain.append(j)
        j = by_name[j]['parent']
    m = IDENTITY
    for j in reversed(chain):
        r = by_name[j]
        if r['by'] in vals:
            m = matmul(m, joint_matrix(r, vals[r['by']]))
    if all(abs(m[i][j] - IDENTITY[i][j]) < 1e-12 for i in range(4) for j in range(4)):
        return None
    return m


def moved(t, imp):
    """An import() of a view entry, in multmatrix() of the entry's pose when it has one."""
    return posed(t.get('pose'), imp)


def posed(m, imp):
    """OpenSCAD text in multmatrix() of m, or as it is when m is None."""
    if not m:
        return imp
    num = lambda v: repr(0.0 if abs(v) < 1e-15 else v)
    return 'multmatrix([%s]) %s' % (', '.join('[%s]' % ', '.join(num(v) for v in r) for r in m), imp)


def command_3mf(done, out3mf, approved='<their words>', lay=None):
    """The build_3mf.py command for these STLs (3dprinting/rules.md): one object per part, one part of it
    per color, each color a filament slot in the order the colors first appear. A part with one color
    (from lay) gets that color's slot too, so a red lid next to a white box prints red."""
    slots, objs, files, fil = [], [], [], []
    by = {}
    for t in done:
        if not t.get('empty'):
            by.setdefault(t['part'], []).append(t)
    for part, ts in by.items():
        cols = [t for t in ts if t['color']]
        use = cols or [t for t in ts if t['color'] is None]
        names = []
        for t in use:
            n = os.path.splitext(os.path.basename(t['stl']))[0]
            names.append(n)
            files.append(t['stl'])
            color = t['color'] or ((lay or {}).get('colors', {}).get(part) or [None])[0]
            if color:
                if color not in slots:
                    slots.append(color)
                fil += ['--filament', '%s=%d' % (n, slots.index(color) + 1)]
        if len(names) > 1:
            objs += ['--object', '%s=%s' % (safe(part), ','.join(names))]
    # Every path quoted, so a folder with a space in its name still makes one argument.
    return shlex.join(['python3', BUILD_3MF, out3mf, '--approved', approved] + objs + fil + files), slots


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('scad')
    ap.add_argument('outdir')
    ap.add_argument('-D', action='append', default=[])
    a = ap.parse_args()
    defines = scad.parse_defines(a.D)
    scad.plain_folders(a.outdir, files=[os.path.join(os.path.dirname(os.path.abspath(a.scad)), 'view-style.json')])
    done = export(a.scad, a.outdir, defines)
    bad = problems(done) + overlap_problems(done, a.outdir)
    for t in done:
        print(json.dumps({'part': t['part'], 'color': t['color'], 'stl': t['stl'], 'ok': t['result'].ok,
                          'seconds': round(t['result'].seconds, 2),
                          'mesh': mesh.text(t['mesh']) if t['mesh'] else None}))
    for b in bad:
        print('PROBLEM: ' + b)
    print(command_3mf(done, os.path.join(a.outdir, 'model.3mf'))[0])
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
