"""The hinge test of a .scad design with joints (rule SCAD-34): the pose check, the still check and the clash
check. scad_run.py runs it in each round at the drivers' ends, which keeps a round quick, and in its hinges
mode at more values.

The pose check: each part that moves with a driver, drawn by OpenSCAD at the driver's min and max (and its
middle in hinges), must be its zero-pose mesh (the view STLs) moved by the joint table. When it isn't, the part
changes shape with the driver, or its joint's pivot or axis isn't the geometry's; that driver is marked
"rebuild" in view.json, so the viewer builds a preview for it.

The still check: the parts a driver doesn't move, drawn as their view STLs were but with the driver at those
values, must keep their shape. One drawing of them per value and color, the parts the driver moves left out,
is compared with the same drawing at the file's values; only when they differ is each drawn alone in that
color. A part that changes with a driver that doesn't move it (a box that grows, or turns red, as the lid
opens) marks the driver "rebuild" too.

The clash check: each driver at its min and at its max, the others at the file's values; and each pair of
drivers whose swept boxes meet (their parts can reach each other) at its four end combinations. hinges adds 9
values inside each driver's range, and the pairs on a 3 × 3 grid (min, middle, max). The file's pose is left
to the parts check (rule SCAD-7), and a pose inside a NOT_TOGETHER box is skipped and listed. Each pair of
parts that may meet there is intersected as in the parts check: a shared space over OVERLAP_MM3 and deeper
than TOUCH_MM is a clash. A declared FIT holds at the file's pose only: anywhere else its parts must not clash.
A part the pose or still check found changing shape with a driver isn't its view STLs moved: at a pose with
that driver off its file value it is drawn there by OpenSCAD, and that drawing is what is intersected. Such a
driver is tried in a pair with every other driver, as its parts' swept boxes can't tell what they reach.

It writes out/hinges.md (what it tried and found, the skipped poses, a close-up of each clash in out/hinges/)
and out/hinges-cache.json: each render and pair that passed, keyed by the OpenSCAD version, the SHA-256 of
the STLs it compared with and the poses or -D values it used; a render also keeps the SHA-256 of every file
OpenSCAD read for it (the design and what it includes, uses or imports, from its -d depfile) and counts only
while they are the same. A round of a design that didn't change runs no OpenSCAD for it, but for the parts
that change shape with a driver: those are drawn again each round.
"""
import hashlib, itertools, json, math, os, shutil, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mesh, scad, scad_parts
from scad_parts import OVERLAP_MM3, TOUCH_MM, IDENTITY

SAMPLES = 41        # driver values a part's swept box is posed at
SAMPLES_DEEP = 11   # ... per driver, once a part hangs on 3 or more drivers (41³ poses would be slow)
INSIDE = 9          # hinges: values inside each driver's range, evenly spaced
POSE_SHARE = 1e-4   # a part drawn posed may differ from its moved mesh by OVERLAP_MM3 plus this share of it
SAME = 1e-7         # two matrices this close are the same pose
CACHE_MAX = 20000   # entries out/hinges-cache.json keeps, the last used first
CACHE_VERSION = 2
KIT_NAMES = ('$unposed', '$drivers', '$part_only', '$color_only', '$part_skip')    # the kit's own -D names, never the person's


def chain(table, part):
    """The joint rows a part hangs on, innermost first: its own joint, then the ones it hangs on."""
    by_name = {r['name']: r for r in table['joints']}
    out, j = [], (table['moving'].get(part) or {}).get('joint')
    while j in by_name and by_name[j] not in out:
        out.append(by_name[j])
        j = by_name[j]['parent']
    return out


def part_drivers(table, part):
    """The drivers a part moves with: those of every joint in its chain, in the table's order."""
    used = {r['by'] for r in chain(table, part)}
    return [d for d in table['drivers'] if d in used]


def pose(table, part, values=None):
    """part_pose() as a matrix, IDENTITY for a part that stays where it is drawn."""
    return scad_parts.part_pose(table, part, values) or IDENTITY


def point(m, p):
    return [sum(m[i][j] * x for j, x in enumerate(list(p) + [1])) for i in range(3)]


def corners(box):
    lo, hi = box
    return [[(lo, hi)[(k >> i) & 1][i] for i in range(3)] for k in range(8)]


def posed_box(box, m):
    """The box around a box's 8 corners moved by m."""
    pts = [point(m, c) for c in corners(box)]
    return [min(p[i] for p in pts) for i in range(3)], [max(p[i] for p in pts) for i in range(3)]


def join(a, b):
    if a is None:
        return b
    return [min(a[0][i], b[0][i]) for i in range(3)], [max(a[1][i], b[1][i]) for i in range(3)]


def grow(box, mm):
    return [x - mm for x in box[0]], [x + mm for x in box[1]]


def meet(a, b):
    return all(a[0][i] <= b[1][i] and b[0][i] <= a[1][i] for i in range(3))


def part_boxes(view):
    """{part: box} of the view STLs (zero pose), each part's colors in one box."""
    out = {}
    for t in view:
        if t['part'] != 'all' and t['result'].ok and t.get('mesh') and t['mesh'].get('min'):
            out[t['part']] = join(out.get(t['part']), (t['mesh']['min'], t['mesh']['max']))
    return out


def samples(d, n):
    lo, hi = d['min'], d['max']
    return [lo + (hi - lo) * k / (n - 1) for k in range(n)]


def swept_box(table, part, box):
    """The box a part sweeps over its drivers' ranges: posed at SAMPLES values of each driver of its chain at
    once (the knob at every knob_angle with the lid at every lid_angle), grown by how far a turning box bulges
    past its samples, R·(1 − cos(Δθ/2)) for each hinge in its chain, R being the box's farthest corner from
    that hinge's axis and Δθ the largest step between samples, and by TOUCH_MM."""
    ds = part_drivers(table, part)
    n = SAMPLES if len(ds) < 3 else SAMPLES_DEEP
    grid = [samples(table['drivers'][d], n) for d in ds]
    out = None
    for vals in itertools.product(*grid):
        out = join(out, posed_box(box, pose(table, part, dict(zip(ds, vals)))))
    bulge = 0.0
    for r in chain(table, part):
        if r['kind'] != 'revolute' or not isinstance(r['curve'], list) or r['by'] not in table['drivers']:
            continue
        qs = [scad_parts.curve_at(r['curve'], x) for x in samples(table['drivers'][r['by']], n)]
        step = max(abs(b - a) for a, b in zip(qs, qs[1:])) if len(qs) > 1 else 0.0
        norm = math.sqrt(sum(x * x for x in r['axis']))
        k = [x / norm for x in r['axis']]
        far = 0.0
        for c in corners(box):
            v = [c[i] - r['pivot'][i] for i in range(3)]
            along = sum(v[i] * k[i] for i in range(3))
            far = max(far, math.sqrt(max(0.0, sum(x * x for x in v) - along * along)))
        bulge += far * (1 - math.cos(math.radians(min(step, 360)) / 2))
    return grow(out or box, bulge + TOUCH_MM)


def swept_boxes(table, boxes):
    """{driver: box}: the union of the swept boxes of the parts that move with each driver."""
    out = {}
    for p in table['moving']:
        if p not in boxes:
            continue
        b = swept_box(table, p, boxes[p])
        for d in part_drivers(table, p):
            out[d] = join(out.get(d), b)
    return out


def driver_pairs(table, swept, changing=()):
    """The pairs of drivers whose swept boxes meet, in the table's order: only their parts can reach each other,
    so only they are tried together. changing: drivers some part changes shape with; a swept box, made from
    the view STLs, can't tell what those parts reach, so each is paired with every other driver."""
    ds = [d for d in table['drivers'] if d in swept or d in changing]
    return [(a, b) for a, b in itertools.combinations(ds, 2)
            if a in changing or b in changing or meet(swept[a], swept[b])]


def file_values(table):
    return {d: x['value'] for d, x in table['drivers'].items()}


def num(x):
    return scad_parts.tidy(round(x, 6))


def inside(table, vals):
    """The first NOT_TOGETHER box the values sit in, or None."""
    for box in table['not_together']:
        if all(n in vals and lo <= vals[n] <= hi for n, lo, hi in box):
            return box
    return None


def poses(table, pairs, sweep=False):
    """The poses to try, as {driver: value} with every driver, and the ones skipped inside a NOT_TOGETHER
    box as [(values, box)]: each driver at its min and max (hinges: and INSIDE values between), the others at
    the file's values; then each pair at its four end combinations (hinges: a 3 × 3 grid). The file's own
    pose, and a pose already listed, is left out."""
    base = file_values(table)
    want = []
    for d, x in table['drivers'].items():
        lo, hi = x['min'], x['max']
        xs = [lo, hi] + ([lo + (hi - lo) * k / (INSIDE + 1) for k in range(1, INSIDE + 1)] if sweep else [])
        want += [{d: num(v)} for v in xs]
    for a, b in pairs:
        ends = lambda x: [x['min'], (x['min'] + x['max']) / 2, x['max']] if sweep else [x['min'], x['max']]
        want += [{a: num(u), b: num(v)} for u in ends(table['drivers'][a]) for v in ends(table['drivers'][b])]
    seen, out, skipped = {tuple(sorted(base.items()))}, [], []
    for w in want:
        vals = dict(base, **w)
        key = tuple(sorted(vals.items()))
        if key in seen:
            continue
        seen.add(key)
        box = inside(table, vals)
        if box:
            skipped.append((vals, box))
        else:
            out.append(vals)
    return out, skipped


def pose_text(table, vals):
    """The drivers off their file values: 'drawer_slide = 35, flap_angle = 90'."""
    base = file_values(table)
    return ', '.join('%s = %s' % (d, scad.literal(v)) for d, v in vals.items() if v != base.get(d)) or 'the file\'s values'


def box_text(box):
    return ' and '.join('%s %s' % (n, scad.literal([lo, hi])) for n, lo, hi in box)


def inverse(m):
    # A rigid motion's inverse: the rotation turned over, the move back.
    r = [[m[j][i] for j in range(3)] for i in range(3)]
    t = [-sum(r[i][j] * m[j][3] for j in range(3)) for i in range(3)]
    return [r[i] + [t[i]] for i in range(3)] + [[0.0, 0.0, 0.0, 1.0]]


def same(a, b):
    return all(abs(a[i][j] - b[i][j]) < SAME for i in range(4) for j in range(4))


def to_check(table, boxes, vals, drawn=None):
    """The pairs of parts to intersect at a pose: [(a, b, matrix of a, matrix of b)]. At least one of the two
    moves with a driver off its file value; their relative pose isn't the file's (the parts check covered
    that); and their posed boxes, grown by TOUCH_MM, meet. drawn: {part: box} of the parts drawn at this pose
    (their shape changes with a driver off its file value): such a part counts as moved, whatever its
    relative pose, and its drawing's box stands in for its posed one."""
    base = file_values(table)
    drawn = drawn or {}
    moving = {p for p in boxes if p in drawn or any(vals[d] != base[d] for d in part_drivers(table, p))}
    out = []
    for a, b in itertools.combinations(sorted(boxes), 2):
        if a not in moving and b not in moving:
            continue
        ma, mb = pose(table, a, vals), pose(table, b, vals)
        fa, fb = pose(table, a), pose(table, b)
        if a not in drawn and b not in drawn and \
                same(scad_parts.matmul(inverse(ma), mb), scad_parts.matmul(inverse(fa), fb)):
            continue
        ba = drawn[a] if a in drawn else posed_box(boxes[a], ma)
        bb = drawn[b] if b in drawn else posed_box(boxes[b], mb)
        if not meet(grow(ba, TOUCH_MM), grow(bb, TOUCH_MM)):
            continue
        out.append((a, b, ma, mb))
    return out


def stl_box(path):
    """An STL's box [min, max], None when it has no triangles."""
    pts = [p for t in mesh.stl_check.read(path) for p in t]
    if not pts:
        return None
    return [min(p[i] for p in pts) for i in range(3)], [max(p[i] for p in pts) for i in range(3)]


def drawing_key(defines):
    return json.dumps([[n, scad.literal(y)] for n, y in defines])


def key(*parts):
    """A cache key: the SHA-256 of what a check read and used, with the limits it measured by."""
    text = json.dumps([CACHE_VERSION, OVERLAP_MM3, TOUCH_MM, POSE_SHARE] + list(parts), sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()


def rounded(m):
    return [[round(v, 9) + 0.0 for v in r] for r in m]


class Test:
    """The hinge test of one round. run() fills: rebuild (lines, and the drivers marked in table), problems
    (clashes and checks that couldn't run), lines for the log, and writes out/hinges.md."""

    def __init__(self, path, view, table, out, defines=(), timeout=scad.TIMEOUT, jobs=None, sweep=False,
                 pictures=True, mode='round', text=None):
        self.path, self.view, self.table, self.out = path, view, table, out
        # The round's text, drawn through stdin. Its depfile then names only the files the design reads,
        # so a drawing's key holds the text's SHA-1: an edit to the design still misses the cache.
        self.text = text
        self.text_sha = None if text is None else hashlib.sha1(text.encode('utf8')).hexdigest()
        self.defines, self.timeout, self.jobs = list(defines), timeout, jobs or os.cpu_count() or 4
        self.sweep, self.pictures, self.mode = sweep, pictures, mode
        self.files = {}
        for t in view:
            if t['part'] != 'all' and t['result'].ok:
                self.files.setdefault(t['part'], []).append(t)
        self.boxes = part_boxes(view)
        self.cache_file = os.path.join(out, 'hinges-cache.json')
        self.old = self.load()
        self.used = {}
        self.shas = {}
        self.rebuild, self.problems, self.lines = [], [], []
        self.changes = {}         # {part: drivers it changes shape with}, from the pose and still checks
        self.drawings = {}        # {drawing_key(defines): (STL, '' when empty, None when it failed; why)}
        self.runs = {'pose': 0, 'still': 0, 'clash': 0, 'pictures': 0}
        self.cached = {'pose': 0, 'still': 0, 'clash': 0}
        self.openscad = None

    def load(self):
        try:
            with open(self.cache_file, encoding='utf8') as f:
                data = json.load(f)
            if isinstance(data, dict) and data.get('version') == CACHE_VERSION and isinstance(data.get('passed'), dict):
                return data['passed']
        except (OSError, ValueError):
            pass
        return {}

    def save(self):
        keep = {k: v for k, v in self.old.items() if k not in self.used}
        keep.update(self.used)
        items = list(keep.items())[-CACHE_MAX:]
        # Written aside and moved in whole: a run killed mid-write leaves the old cache, not half of one.
        part = self.cache_file + '.part'
        with open(part, 'w', encoding='utf8') as f:
            json.dump({'version': CACHE_VERSION, 'passed': dict(items)}, f, indent=0)
            f.write('\n')
        os.replace(part, self.cache_file)

    def hit(self, k, what):
        """Whether k passed before: a pair's entry is its words; a drawing's also holds the SHA-256 of each file
        OpenSCAD read for it, and counts only while every one of them is the same."""
        old = self.old.get(k)
        if old is None:
            return False
        if isinstance(old, dict):
            reads = old.get('reads')
            if not isinstance(reads, dict) or any(self.sha(f) != s for f, s in reads.items()):
                return False
        self.used[k] = old
        return True

    def sha(self, f):
        """A file's SHA-256, None when it can't be read."""
        if f not in self.shas:
            try:
                with open(f, 'rb') as fh:
                    self.shas[f] = hashlib.sha256(fh.read()).hexdigest()
            except OSError:
                self.shas[f] = None
        return self.shas[f]

    def stls(self, part):
        return [self.sha(t['stl']) for t in self.files[part]]

    def mesh_text(self, part, m):
        """A part's view STLs in one union, moved by m (an import() needs a path OpenSCAD can read)."""
        imp = 'union() { %s }' % ' '.join('import(%s);' % json.dumps(os.path.abspath(t['stl'])) for t in self.files[part])
        return scad_parts.posed(None if same(m, IDENTITY) else m, imp)

    def run(self):
        work = tempfile.mkdtemp(prefix='hinges-', dir=self.out)
        shots = os.path.join(self.out, 'hinges')
        shutil.rmtree(shots, ignore_errors=True)
        try:
            t0 = time.time()
            self.pose_check(work)
            self.pose_seconds = time.time() - t0
            t0 = time.time()
            self.still_check(work)
            self.still_seconds = time.time() - t0
            t0 = time.time()
            self.clash_check(work, shots)
            self.clash_seconds = time.time() - t0
        finally:
            shutil.rmtree(work, ignore_errors=True)
        self.save()
        self.report()
        return self

    # The pose check.

    def pose_check(self, work):
        table = self.table
        base = file_values(table)
        ranges = [[n, d['min'], d['max']] for n, d in table['drivers'].items()]
        given = [(n, y) for n, y in self.defines if n not in KIT_NAMES]
        todo = []
        self.pose_tried = 0
        for d, x in table['drivers'].items():
            for v in self.ends(x):
                for p in [p for p in table['moving'] if p in self.files and d in part_drivers(table, p)]:
                    # At the file's values a part drawn where it sits is its view STL: nothing to compare.
                    if v == base[d] and scad_parts.part_pose(table, p) is None:
                        continue
                    self.pose_tried += 1
                    what = '%s at %s = %s' % (p, d, scad.literal(v))
                    defines = [(n, y) for n, y in given if n != d] + [(d, v), ('$unposed', False), ('$drivers', ranges),
                                                                       ('$part_only', p)]
                    k = key('pose', self.version(), [[n, scad.literal(y)] for n, y in defines], self.stls(p),
                            self.text_sha)
                    if self.hit(k, what):
                        self.cached['pose'] += 1
                        continue
                    todo.append(dict(d=d, v=v, p=p, what=what, k=k, defines=defines))

        def one(job):
            p = job['p']
            whole = sum(t['mesh']['volume'] for t in self.files[p] if t.get('mesh'))
            real, r = self.draw(job, work)
            # Kept for the clash check, which draws a part that changes shape just so.
            if r.empty and not r.warnings and not r.timed_out:
                self.drawings[drawing_key(job['defines'])] = ('', '')
                return job, whole, '', 1                 # gone at this pose: all of it differs
            if not r.ok:
                self.drawings[drawing_key(job['defines'])] = (None, r.why())
                return job, None, r.why(), 1
            self.drawings[drawing_key(job['defines'])] = (real, '')
            dv, why = self.differ('import(%s);' % json.dumps(os.path.abspath(real)),
                                  self.mesh_text(p, pose(table, p, {job['d']: job['v']})), work)
            return job, dv, why, 2

        with ThreadPoolExecutor(self.jobs) as ex:
            res = list(ex.map(one, todo))
        for job, dv, why, n in res:
            self.runs['pose'] += n
            whole = sum(t['mesh']['volume'] for t in self.files[job['p']] if t.get('mesh'))
            if dv is None:
                self.problems.append('the pose check could not draw %s posed: %s (rule SCAD-34)' % (job['what'], why))
            elif dv > OVERLAP_MM3 + POSE_SHARE * whole:
                self.rebuild.append('%s: drawn posed it differs from its zero-pose mesh moved by the joint table by '
                                    '%.2f mm³: the part changes shape with the driver, or its declared pivot or axis '
                                    'isn\'t the geometry\'s (a transform around the joint? rule SCAD-34). The viewer '
                                    'rebuilds the design for %s' % (job['what'], dv, job['d']))
                self.mark(job['d'])
                self.changes.setdefault(job['p'], set()).add(job['d'])
            else:
                self.keep(job)

    # The still check: the parts a driver doesn't move must keep their shape as it moves.

    def still_check(self, work):
        """The parts a driver doesn't move, drawn as their view STLs were (the zero pose) but with the driver at
        its min and max (hinges: and its middle), must keep their shape: the page poses the driver without a
        build, so a part that grows with it would show wrong. One drawing per value and color (the colors of
        the design's colors list) of the parts the driver doesn't move, the others left out with $part_skip,
        against the same drawing at the file's values (the same to the byte needs no comparison); only when it
        differs is each of those parts drawn alone in that color, against its view STL in it, to name the ones
        that changed. All of a color that is empty at the file's values counts as changed, and a part that only
        changes color differs in both."""
        table = self.table
        base = file_values(table)
        withs = [t for p in sorted(self.files) for t in self.files[p] if 'defines' in t]
        self.still_tried = 0
        if not withs:
            return
        # The view runs' defines, but for the part and the color: they draw every part, as "all" does.
        common = [(n, y) for n, y in withs[0]['defines'] if n not in ('$part_only', '$color_only')]
        stls = [self.sha(t['stl']) for t in withs]
        # The colors come from the design's colors list (read from the file, no OpenSCAD run), so a color
        # that is empty at the file's values is drawn too. A design without colors is drawn whole.
        lay = scad_parts.layout(self.path, self.text)
        listed = {p: lay['colors'].get(p, []) for p in self.files}
        colors = sorted({c for cs in listed.values() for c in cs}) or [None]
        with_color = lambda ds, c: ds + ([('$color_only', c)] if c else [])
        todo = []
        for d, x in table['drivers'].items():
            off = [p for p in sorted(self.files) if d not in (part_drivers(table, p) if p in table['moving'] else [])]
            if not off:
                continue
            # The parts the driver moves are left out: at their zero pose they would hide what grows where
            # they were.
            skip = [p for p in sorted(self.files) if p not in off]
            mine = [(n, y) for n, y in common if n != d] + ([('$part_skip', skip)] if skip else [])
            for v in self.ends(x):
                if v == base[d]:
                    continue                             # the view STLs are drawn at the file's values
                for c in colors:
                    self.still_tried += 1
                    what = '%s = %s' % (d, scad.literal(v)) + (' in %s' % c if c else '')
                    defines = with_color(mine + [(d, v)], c)
                    k = key('still', self.version(), [[n, scad.literal(y)] for n, y in defines], stls, self.text_sha)
                    if self.hit(k, what):
                        self.cached['still'] += 1
                        continue
                    todo.append(dict(d=d, v=v, c=c, off=off, skip=skip, what=what, k=k, defines=defines))
        if not todo:
            return

        def gone(r):
            """An empty drawing: a color with nothing in it, and nothing else went wrong."""
            return r.empty and not r.warnings and not r.timed_out

        def reference(sc):
            """Every part but those in skip, in color c, at the file's values: ((skip, c), the STL, or '' when
            it is empty, or None when it failed and the view STLs in c stand in)."""
            skip, c = sc
            ref, r = self.draw(dict(defines=with_color(common + ([('$part_skip', list(skip))] if skip else []), c)),
                               work)
            return sc, ('' if gone(r) else ref if r.ok else None)

        with ThreadPoolExecutor(self.jobs) as ex:
            refs = dict(ex.map(reference, sorted({(tuple(job['skip']), job['c']) for job in todo}, key=str)))
        self.runs['still'] += len(refs)

        def at_value(job):
            """Whether every part drawn at the job's value is as at the file's: (job, kept, OpenSCAD runs)."""
            real, r = self.draw(job, work)
            if not r.ok and not gone(r):
                return job, False, 1                     # each part alone says why
            ref = refs[(tuple(job['skip']), job['c'])]
            if ref is None:                              # the view STLs in that color stand in
                ins = [t for p in job['off'] for t in self.files[p] if t['color'] in (job['c'], None)]
                if gone(r) or not ins:
                    return job, gone(r) and not ins, 1
                dv, why = self.differ('import(%s);' % json.dumps(os.path.abspath(real)), 'union() { %s }' % ' '.join(
                    'import(%s);' % json.dumps(os.path.abspath(t['stl'])) for t in ins), work)
                return job, dv is not None and dv <= OVERLAP_MM3, 2
            if gone(r) or ref == '':
                return job, gone(r) and ref == '', 1
            if open(real, 'rb').read() == open(ref, 'rb').read():
                return job, True, 1
            dv, why = self.differ('import(%s);' % json.dumps(os.path.abspath(real)),
                                  'import(%s);' % json.dumps(os.path.abspath(ref)), work)
            return job, dv is not None and dv <= OVERLAP_MM3, 2

        with ThreadPoolExecutor(self.jobs) as ex:
            res = list(ex.map(at_value, todo))
        parts = []
        for job, kept, n in res:
            self.runs['still'] += n
            if kept:
                self.keep(job)
                continue
            d, v, c = job['d'], job['v'], job['c']
            for p in job['off']:
                self.still_tried += 1
                what = '%s at %s = %s' % (p, d, scad.literal(v))
                defines = with_color([(n_, y) for n_, y in common if n_ != d] + [('$part_only', p), (d, v)], c)
                k = key('still', self.version(), [[n_, scad.literal(y)] for n_, y in defines], self.stls(p),
                        self.text_sha)
                if self.hit(k, what):
                    self.cached['still'] += 1
                    continue
                parts.append(dict(d=d, v=v, c=c, p=p, what=what, k=k, defines=defines))

        def known(p, c):
            """Part p in color c at the file's values, when the view STLs tell: its STL, '' when it has none
            there (a listed color that is empty), None when only a drawing can tell."""
            fs = self.files[p]
            for t in fs:
                if dict(t.get('defines', [])).get('$color_only') == c:
                    return t['stl']
            if c is None or (len(fs) == 1 and '$color_only' not in dict(fs[0].get('defines', [])) and listed[p] == [c]):
                return fs[0]['stl'] if len(fs) == 1 else None
            return '' if c in listed[p] else None

        def one(job):
            """How much part p in color c differs at the value from the file's: (job, mm³ or None, why, runs)."""
            p, c = job['p'], job['c']
            real, r = self.draw(job, work)
            if not r.ok and not gone(r):
                return job, None, r.why(), 1
            real = '' if gone(r) else real
            ref, n = known(p, c), 1
            if ref is None:                              # drawn at the file's values, as the view would
                ref, r0 = self.draw(dict(defines=[(n_, base[d] if n_ == d else y) for n_, y in job['defines']]), work)
                n += 1
                if not r0.ok and not gone(r0):
                    return job, None, r0.why(), n
                ref = '' if gone(r0) else ref
            if real == ref == '':
                return job, 0.0, '', n
            if '' in (real, ref):                        # there only at one of the two: all of it differs
                return job, abs(mesh.volume(real or ref)), '', n
            if open(real, 'rb').read() == open(ref, 'rb').read():
                return job, 0.0, '', n
            dv, why = self.differ('import(%s);' % json.dumps(os.path.abspath(real)),
                                  'import(%s);' % json.dumps(os.path.abspath(ref)), work)
            return job, dv, why, n + 1

        with ThreadPoolExecutor(self.jobs) as ex:
            res = list(ex.map(one, parts))
        # A part's colors add up: it differs by the sum of theirs, against the whole part.
        by = {}
        for job, dv, why, n in res:
            self.runs['still'] += n
            b = by.setdefault((job['d'], job['v'], job['p']), dict(jobs=[], dv=0.0, why=None, what=job['what']))
            b['jobs'].append(job)
            if dv is None:
                b['why'] = b['why'] or why
            else:
                b['dv'] += dv
        for (d, v, p), b in by.items():
            whole = sum(t['mesh']['volume'] for t in self.files[p] if t.get('mesh'))
            if b['why'] is not None:
                self.problems.append('the still check could not draw %s: %s (rule SCAD-34)' % (b['what'], b['why']))
            elif b['dv'] > OVERLAP_MM3 + POSE_SHARE * whole:
                self.rebuild.append('%s: drawn at that value it differs from its mesh by %.2f mm³, though the joint '
                                    'table doesn\'t move it with %s: its shape changes with the driver; if it '
                                    'shouldn\'t, find where the part\'s code reads %s (rule SCAD-34). The viewer '
                                    'rebuilds the design for %s' % (b['what'], b['dv'], d, d, d))
                self.mark(d)
                self.changes.setdefault(p, set()).add(d)
            else:
                for job in b['jobs']:
                    self.keep(job)

    # What both checks share.

    def ends(self, x):
        """A driver's values to draw at: its min and max, and its middle in hinges."""
        xs = [x['min'], x['max']] + ([(x['min'] + x['max']) / 2] if self.sweep else [])
        return list(dict.fromkeys(num(v) for v in xs))

    def version(self):
        if self.openscad is None:
            self.openscad = scad.version()
        return self.openscad

    def draw(self, job, work):
        """Renders a job's defines to an STL in work, with a depfile: (the STL, the result). job['reads'] gets
        {file: SHA-256} of every file OpenSCAD read (the design, what it includes, uses and imports), or None."""
        fd, real = tempfile.mkstemp(suffix='.stl', dir=work)
        os.close(fd)
        dep = real[:-4] + '.d'
        r = scad.run(self.path, real, defines=job['defines'], timeout=self.timeout, extra=['-d', dep], text=self.text)
        files = scad.read_depfile(dep, None if self.text is None else os.path.dirname(os.path.abspath(self.path)))
        if files is None and self.text is not None and r.ok and os.path.exists(dep):
            files = []      # a text that reads no other file: the key holds the text itself
        reads = {f: self.sha(f) for f in files} if files is not None else None
        job['reads'] = reads if reads is not None and None not in reads.values() else None
        return real, r

    def differ(self, a, b, work):
        """The volume of a and b's difference both ways (OpenSCAD code each): (mm³, None) or (None, why)."""
        fd, w = tempfile.mkstemp(suffix='.scad', dir=work)
        os.close(fd)
        with open(w, 'w') as f:
            f.write('union() { difference() { %s %s } difference() { %s %s } }\n' % (a, b, b, a))
        diff = w[:-5] + '.stl'
        r = scad.run(w, diff, timeout=self.timeout)
        if r.empty:
            return 0.0, None
        if not r.ok:
            return None, 'the comparison did not run: %s' % r.why()
        return abs(mesh.volume(diff)), None

    def keep(self, job):
        """A drawing that passed goes in the cache with the files it read, when the depfile named them all."""
        if job.get('reads') is not None:
            self.used[job['k']] = {'what': job['what'], 'reads': job['reads']}

    def mark(self, d):
        self.table['drivers'][d]['rebuild'] = True

    # The clash check.

    def posed_defines(self, p, vals):
        """The defines that draw part p where it sits at the pose vals, as the pose check draws it."""
        base = file_values(self.table)
        off = [(d, v) for d, v in vals.items() if v != base[d]]
        ranges = [[n, d['min'], d['max']] for n, d in self.table['drivers'].items()]
        given = [(n, y) for n, y in self.defines if n not in KIT_NAMES and n not in dict(off)]
        return given + off + [('$unposed', False), ('$drivers', ranges), ('$part_only', p)]

    def clash_check(self, work, shots):
        table = self.table
        base = file_values(table)
        changing = {d for ds in self.changes.values() for d in ds}
        self.swept = swept_boxes(table, self.boxes)
        self.pairs = driver_pairs(table, self.swept, changing)
        self.poses, self.skipped = poses(table, self.pairs, self.sweep)
        # A part that changes shape with a driver off its file value is drawn at the pose: its view STLs moved
        # aren't its shape there. The pose check's drawings at a driver's end are used again.
        at, need = [], {}
        for vals in self.poses:
            off = {d for d, v in vals.items() if v != base[d]}
            mine = {}
            for p in sorted(self.files):
                if self.changes.get(p, set()) & off:
                    ds = self.posed_defines(p, vals)
                    mine[p] = drawing_key(ds)
                    if mine[p] not in self.drawings:
                        need[mine[p]] = ds
            at.append((vals, mine))

        def draw_one(k):
            real, r = self.draw(dict(defines=need[k]), work)
            if r.empty and not r.warnings and not r.timed_out:
                return k, ('', '')
            return k, (real, '') if r.ok else (None, r.why())

        with ThreadPoolExecutor(self.jobs) as ex:
            self.drawings.update(ex.map(draw_one, list(need)))
        self.runs['clash'] += len(need)
        boxes_of = {}
        jobs, self.tried = {}, []
        for vals, mine in at:
            boxes = {p: b for p, b in self.boxes.items() if p in self.files}
            drawn, stls = {}, {}
            for p, dk in mine.items():
                stl, why = self.drawings[dk]
                if stl is None and dk not in boxes_of:
                    boxes_of[dk] = None
                    # Never "no clash" for a part that couldn't be drawn here: it is a problem of its own.
                    self.problems.append('the clash check could not draw %s at %s, so whether it clashes there '
                                         'is not known: %s (rule SCAD-34)' % (p, pose_text(table, vals), why))
                if not stl:              # failed, or nothing of it at this pose: nothing to intersect
                    boxes.pop(p, None)
                    continue
                if stl not in boxes_of:
                    boxes_of[stl] = stl_box(stl)
                if boxes_of[stl] is None:
                    boxes.pop(p, None)
                    continue
                drawn[p], stls[p] = boxes_of[stl], stl
            ks = []
            for a, b, ma, mb in to_check(table, boxes, vals, drawn):
                sides = []
                for p, m in ((a, ma), (b, mb)):
                    if p in stls:      # drawn where it sits: no move
                        sides.append((['drawn', self.sha(stls[p])], 'import(%s);' % json.dumps(os.path.abspath(stls[p]))))
                    else:
                        sides.append(([self.stls(p), rounded(m)], self.mesh_text(p, m)))
                k = key('pair', self.version(), *sides[0][0], *sides[1][0])
                ks.append((a, b, k))
                if k not in jobs:
                    jobs[k] = (a, b, sides[0][1], sides[1][1], vals, {p: stls[p] for p in (a, b) if p in stls})
            self.tried.append((vals, ks))
        todo = []
        for k, (a, b, ta, tb, vals, _) in jobs.items():
            if self.hit(k, '%s and %s at %s' % (a, b, pose_text(table, vals))):
                self.cached['clash'] += 1
            else:
                todo.append(k)

        def one(k):
            a, b, ta, tb, vals, _ = jobs[k]
            return k, scad_parts.shared(ta, tb, work, self.timeout)

        with ThreadPoolExecutor(self.jobs) as ex:
            found = dict(ex.map(one, todo))
        self.runs['clash'] += len(todo)
        self.clashes = []
        said = set()
        for vals, ks in self.tried:
            for a, b, k in ks:
                if k not in found:
                    continue
                v, deep, box, why = found[k]
                where = pose_text(table, vals)
                if v is None:
                    if k not in said:
                        self.problems.append('could not check whether parts %s and %s clash at %s: %s (rule SCAD-34)'
                                             % (a, b, where, why))
                        said.add(k)
                elif v > OVERLAP_MM3 and deep > TOUCH_MM:
                    # Once, at the first pose it shows in: the same two parts at the same matrices clash alike.
                    if k not in said:
                        self.clashes.append(dict(vals=vals, a=a, b=b, v=v, deep=deep, box=box, key=k,
                                                 drawn=jobs[k][5]))
                        said.add(k)
                else:
                    self.used[k] = '%s and %s at %s' % (a, b, where)
        if self.clashes and self.pictures:
            self.close_ups(shots)
        for c in self.clashes:
            self.problems.append(
                'at %s (the other drivers at the file\'s values) parts %s and %s share %.2f mm³, about %.2f mm deep: '
                'they clash as the mechanism moves. Give them room, move a pivot or fix a shape; narrow the range only '
                'if the object\'s is narrower; a pose the object never takes is declared with '
                'echo("NOT_TOGETHER", ...) (rules SCAD-34, DESIGN-39)%s'
                % (pose_text(table, c['vals']), c['a'], c['b'], c['v'], c['deep'],
                   '; close-up: out/hinges/%s' % c['picture'] if c.get('picture') else ''))

    def close_ups(self, shots):
        """One perspective picture of each clash, at the shared space's box, every part posed."""
        try:
            import scad_pictures
            scad_pictures.need_pillow()
        except (ImportError, SystemExit) as e:
            self.lines.append('hinges: no close-ups: %s' % e)
            return
        os.makedirs(shots, exist_ok=True)
        todo, by = [], {}
        for c in self.clashes:
            if c['key'] in by:
                c['picture'] = by[c['key']]
                continue
            n = len(by) + 1
            name = 'clash_%d.png' % n
            by[c['key']] = c['picture'] = name
            scene = os.path.join(shots, 'clash_%d.scad' % n)
            # The two parts see-through in their colors, the space they share in red inside them.
            body = {}
            for p in (c['a'], c['b']):
                if p in c['drawn']:
                    # Drawn at the pose: a copy beside the scene, as the drawing goes with the round's work folder.
                    keep = os.path.join(shots, 'clash_%d_%s.stl' % (n, scad_parts.safe(p)))
                    shutil.copyfile(c['drawn'][p], keep)
                    body[p] = [(scad_parts.shown_color(self.files[p][0]),
                                'import(%s);' % json.dumps(os.path.basename(keep)))]
                    continue
                m = pose(self.table, p, c['vals'])
                body[p] = []
                for t in self.files[p]:
                    imp = 'import(%s);' % json.dumps(os.path.relpath(os.path.abspath(t['stl']), shots))
                    body[p].append((scad_parts.shown_color(t), scad_parts.posed(None if same(m, IDENTITY) else m, imp)))
            with open(scene, 'w') as f:
                f.write('color("red") intersection() { %s }\n'
                        % ' '.join('union() { %s }' % ' '.join(x for _, x in body[p]) for p in (c['a'], c['b'])))
                for p in (c['a'], c['b']):
                    for col, x in body[p]:
                        f.write('color(%s, 0.35) %s\n' % (json.dumps(col or '#d8d8d0'), x))
            lo, hi = c['box'] or posed_box(self.boxes[c['a']], pose(self.table, c['a'], c['vals']))
            mid = [(lo[i] + hi[i]) / 2 for i in range(3)]
            # The picture spans about 4 times the shared space's box, at least 40 mm (OpenSCAD's view is
            # 22.5 degrees wide, so a span w needs a distance of about 2.5·w).
            far = 2.5 * max(40.0, 4 * math.sqrt(sum((hi[i] - lo[i]) ** 2 for i in range(3))))
            look = [1.0, -1.3, 1.0]
            n_ = math.sqrt(sum(x * x for x in look))
            eye = [mid[i] + far * look[i] / n_ for i in range(3)]
            todo.append((scene, os.path.join(shots, name), ','.join('%g' % round(x, 3) for x in eye + mid)))

        def one(t):
            scene, png, camera = t
            size = (1200, 900)
            try:
                # Lazy union keeps the three apart, so the red shows through the parts; an OpenSCAD without
                # it draws them as one solid, the red hidden inside.
                r = scad_pictures.draw(scene, png, (), size, ['--enable=lazy-union', '--camera=' + camera,
                                                              '--projection=perspective'], self.timeout)
                if r.ok:
                    scad_pictures.finish(png, None, size)
                    return png, r
                return png, scad_pictures.shoot(scene, png, defines=(), size=size, camera=camera,
                                                timeout=self.timeout)[0]
            except (SystemExit, Exception) as e:
                r = scad.Result()
                r.warnings = [str(e) or type(e).__name__]
                return png, r

        with ThreadPoolExecutor(self.jobs) as ex:
            for png, r in ex.map(one, todo):
                self.runs['pictures'] += 1
                if not r.ok:
                    self.lines.append('hinges: close-up %s not drawn: %s' % (os.path.basename(png), r.why()))
                    for c in self.clashes:
                        if c.get('picture') == os.path.basename(png):
                            c.pop('picture')

    # The log's lines and out/hinges.md.

    def summary(self):
        """The log's lines: each check's OpenSCAD runs and time, then the round's summary line."""
        n_pairs = len({k for _, ks in self.tried for _, _, k in ks})
        plural = lambda n, word: '%d %s%s' % (n, word, '' if n == 1 else 's')
        out = ['pose check: %s of moving parts at the drivers\' %s (%d from the cache), %s, %.1f s'
               % (plural(self.pose_tried, 'posed drawing'), 'ends and middles' if self.sweep else 'ends',
                  self.cached['pose'], plural(self.runs['pose'], 'OpenSCAD run'), self.pose_seconds),
               'still check: %s of parts a driver doesn\'t move, at its %s (%d from the cache), %s, %.1f s'
               % (plural(self.still_tried, 'drawing'), 'ends and middle' if self.sweep else 'ends',
                  self.cached['still'], plural(self.runs['still'], 'OpenSCAD run'), self.still_seconds),
               'clash check: %s, %s of parts that may meet (%d from the cache), %s%s, %.1f s'
               % (plural(len(self.poses), 'pose'), plural(n_pairs, 'pair'), self.cached['clash'],
                  plural(self.runs['clash'], 'OpenSCAD run'),
                  ' and %s' % plural(self.runs['pictures'], 'close-up') if self.runs['pictures'] else '',
                  self.clash_seconds)]
        out += self.lines
        said = ['%d clash%s' % (len(self.clashes), '' if len(self.clashes) == 1 else 'es') if self.clashes
                else 'no clash',
                '%s to rebuild' % plural(len(self.rebuilt()), 'driver') if self.rebuilt()
                else 'every moving part posed by the table']
        if self.skipped:
            said.append('%s skipped inside a NOT_TOGETHER' % plural(len(self.skipped), 'pose'))
        said.append('pairs of drivers: %s' % (', '.join('%s × %s' % p for p in self.pairs) or 'none'))
        out.append('hinges: %s (out/hinges.md)' % '; '.join(said))
        return out

    def rebuilt(self):
        return [d for d, x in self.table['drivers'].items() if x.get('rebuild')]

    def report(self):
        table = self.table
        name = os.path.splitext(os.path.basename(self.path))[0]
        L = ['# The hinge test of %s (%s)' % (name, self.mode), '',
             '%s. Rule SCAD-34: the pose check, the still check and the clash check, %s. The drivers not named in a '
             'pose sit at the file\'s values.' % (time.strftime('%Y-%m-%d %H:%M'),
                                     'at more values (scad_run.py hinges)' if self.sweep else
                                     'at the drivers\' ends (scad_run.py hinges tries more values)'), '',
             'Drivers: %s.' % ', '.join('%s = %s (%s to %s)' % (d, scad.literal(x['value']), scad.literal(x['min']),
                                                               scad.literal(x['max']))
                                       for d, x in table['drivers'].items()),
             'Pairs of drivers (their parts can meet, so they are tried together): %s.'
             % (', '.join('%s × %s' % p for p in self.pairs) or 'none'), '', '## Clashes', '']
        if self.clashes:
            for i, c in enumerate(self.clashes, 1):
                L.append('%d. %s: parts %s and %s share %.2f mm³, about %.2f mm deep.%s'
                         % (i, pose_text(table, c['vals']), c['a'], c['b'], c['v'], c['deep'],
                            ' ![close-up](hinges/%s)' % c['picture'] if c.get('picture') else ''))
        else:
            L.append('None.')
        L += ['', '## Pose check and still check', '']
        L += ['- ' + x for x in self.rebuild] or ['Every moving part, drawn posed, is its zero-pose mesh moved by '
                                                  'the joint table, and every other part keeps its shape as the '
                                                  'drivers move.']
        L += ['', '## Poses tried', '']
        for vals, ks in self.tried:
            L.append('- %s: %s' % (pose_text(table, vals), ', '.join('%s and %s' % (a, b) for a, b, _ in ks)
                                   if ks else 'no pair to check beyond those the file\'s pose already covers'))
        if not self.tried:
            L.append('None.')
        L += ['', '## Poses skipped', '']
        L += ['- %s: inside NOT_TOGETHER %s' % (pose_text(table, v), box_text(b)) for v, b in self.skipped] or ['None.']
        probs = [p for p in self.problems if not p.startswith('at ')]
        if probs:
            L += ['', '## Checks that could not run', ''] + ['- ' + p for p in probs]
        L += ['', 'OpenSCAD runs: pose check %d, still check %d, clash check %d, close-ups %d; from the cache: %d '
              'renders, %d pairs.' % (self.runs['pose'], self.runs['still'], self.runs['clash'], self.runs['pictures'],
                                      self.cached['pose'] + self.cached['still'], self.cached['clash'])]
        with open(os.path.join(self.out, 'hinges.md'), 'w', encoding='utf8') as f:
            f.write('\n'.join(L) + '\n')
