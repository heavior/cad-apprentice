"""The hinge test of a .scad design with joints (rule SCAD-34): the pose check and the clash check. scad_run.py
runs it in each round at the drivers' ends, and in its hinges mode at more values (D9 of the joints plan).

The pose check: each part that moves with a driver, drawn for real at the driver's min and max (and its middle
in hinges), must be its zero-pose mesh (the view STLs) moved by the joint table. When it isn't, the part
changes shape with the driver, or its joint's pivot or axis isn't the geometry's; that driver is marked
"rebuild" in view.json, so the viewer builds a preview for it.

The clash check: each driver at its min and at its max, the others at the file's values; and each pair of
drivers whose swept boxes meet (their parts can reach each other) at its four end combinations. hinges adds 9
values inside each driver's range, and the pairs on a 3 × 3 grid (min, middle, max). The file's pose is left
to the parts check (rule SCAD-7), and a pose inside a NOT_TOGETHER box is skipped and listed. Each pair of
parts that may meet there is intersected as in the parts check: a shared space over OVERLAP_MM3 and deeper
than TOUCH_MM is a clash. A declared FIT holds at the file's pose only: anywhere else its parts must not clash.

It writes out/hinges.md (what it tried and found, the skipped poses, a close-up of each clash in out/hinges/)
and out/hinges-cache.json: each render and pair that passed, keyed by the SHA-256 of the STLs it read (and
of the design, for a render) and the poses it used, so a round of a design that didn't change runs no
OpenSCAD for it.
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
CACHE_VERSION = 1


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
    """The box round a box's 8 corners moved by m."""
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


def driver_pairs(table, swept):
    """The pairs of drivers whose swept boxes meet (D15), in the table's order."""
    ds = [d for d in table['drivers'] if d in swept]
    return [(a, b) for a, b in itertools.combinations(ds, 2) if meet(swept[a], swept[b])]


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


def to_check(table, boxes, vals):
    """The pairs of parts to intersect at a pose: [(a, b, matrix of a, matrix of b)]. At least one of the two
    moves with a driver off its file value; their relative pose isn't the file's (the parts check covered
    that); and their posed boxes, grown by TOUCH_MM, meet."""
    base = file_values(table)
    moving = {p for p in boxes if any(vals[d] != base[d] for d in part_drivers(table, p))}
    out = []
    for a, b in itertools.combinations(sorted(boxes), 2):
        if a not in moving and b not in moving:
            continue
        ma, mb = pose(table, a, vals), pose(table, b, vals)
        fa, fb = pose(table, a), pose(table, b)
        if same(scad_parts.matmul(inverse(ma), mb), scad_parts.matmul(inverse(fa), fb)):
            continue
        if not meet(grow(posed_box(boxes[a], ma), TOUCH_MM), grow(posed_box(boxes[b], mb), TOUCH_MM)):
            continue
        out.append((a, b, ma, mb))
    return out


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
                 pictures=True, mode='round'):
        self.path, self.view, self.table, self.out = path, view, table, out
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
        self.runs = {'pose': 0, 'clash': 0, 'pictures': 0}
        self.cached = {'pose': 0, 'clash': 0}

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
        with open(self.cache_file, 'w', encoding='utf8') as f:
            json.dump({'version': CACHE_VERSION, 'passed': dict(items)}, f, indent=0)
            f.write('\n')

    def hit(self, k, what):
        if k in self.old:
            self.used[k] = what
            return True
        return False

    def sha(self, f):
        if f not in self.shas:
            with open(f, 'rb') as fh:
                self.shas[f] = hashlib.sha256(fh.read()).hexdigest()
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
        design = hashlib.sha256(open(self.path, 'rb').read()).hexdigest()
        todo = []
        self.pose_tried = 0
        for d, x in table['drivers'].items():
            xs = [x['min'], x['max']] + ([(x['min'] + x['max']) / 2] if self.sweep else [])
            for v in dict.fromkeys(num(v) for v in xs):
                for p in [p for p in table['moving'] if p in self.files and d in part_drivers(table, p)]:
                    # At the file's values a part drawn where it sits is its view STL: nothing to compare.
                    if v == base[d] and scad_parts.part_pose(table, p) is None:
                        continue
                    self.pose_tried += 1
                    what = '%s at %s = %s' % (p, d, scad.literal(v))
                    k = key('pose', design, sorted((n, scad.literal(y)) for n, y in self.defines), d, v, self.stls(p))
                    if self.hit(k, what):
                        self.cached['pose'] += 1
                        continue
                    todo.append((d, v, p, what, k))
        given = [(n, y) for n, y in self.defines if n not in ('$unposed', '$drivers', '$part_only', '$color_only')]

        def one(job):
            d, v, p, what, k = job
            fd, real = tempfile.mkstemp(suffix='.stl', dir=work)
            os.close(fd)
            defines = [(n, y) for n, y in given if n != d] + [(d, v), ('$unposed', False), ('$drivers', ranges),
                                                               ('$part_only', p)]
            r = scad.run(self.path, real, defines=defines, timeout=self.timeout)
            if r.empty and not r.warnings and not r.timed_out:
                # Gone at this pose: all of it differs.
                return job, sum(t['mesh']['volume'] for t in self.files[p] if t.get('mesh')), '', 1
            if not r.ok:
                return job, None, r.why(), 1
            m = pose(table, p, {d: v})
            mine = self.mesh_text(p, m)
            got = 'import(%s);' % json.dumps(os.path.abspath(real))
            fd, w = tempfile.mkstemp(suffix='.scad', dir=work)
            os.close(fd)
            with open(w, 'w') as f:
                f.write('union() { difference() { %s %s } difference() { %s %s } }\n' % (got, mine, mine, got))
            diff = w[:-5] + '.stl'
            r2 = scad.run(w, diff, timeout=self.timeout)
            if r2.empty:
                return job, 0.0, '', 2
            if not r2.ok:
                return job, None, 'the comparison did not run: %s' % r2.why(), 2
            return job, abs(mesh.volume(diff)), '', 2

        with ThreadPoolExecutor(self.jobs) as ex:
            res = list(ex.map(one, todo))
        marked = []
        for (d, v, p, what, k), dv, why, n in res:
            self.runs['pose'] += n
            whole = sum(t['mesh']['volume'] for t in self.files[p] if t.get('mesh'))
            if dv is None:
                self.problems.append('the pose check could not draw %s posed: %s (rule SCAD-34)' % (what, why))
            elif dv > OVERLAP_MM3 + POSE_SHARE * whole:
                self.rebuild.append('%s: drawn posed it differs from its zero-pose mesh moved by the joint table by '
                                    '%.2f mm³: the part changes shape with the driver, or its declared pivot or axis '
                                    'isn\'t the geometry\'s (a transform around the joint? rule SCAD-34). The viewer '
                                    'rebuilds the design for %s' % (what, dv, d))
                if d not in marked:
                    marked.append(d)
            else:
                self.used[k] = what
        for d in marked:
            table['drivers'][d]['rebuild'] = True

    # The clash check.

    def clash_check(self, work, shots):
        table = self.table
        self.swept = swept_boxes(table, self.boxes)
        self.pairs = driver_pairs(table, self.swept)
        self.poses, self.skipped = poses(table, self.pairs, self.sweep)
        jobs, self.tried = {}, []
        for vals in self.poses:
            pairs = to_check(table, {p: b for p, b in self.boxes.items() if p in self.files}, vals)
            ks = []
            for a, b, ma, mb in pairs:
                k = key('pair', self.stls(a), rounded(ma), self.stls(b), rounded(mb))
                ks.append((a, b, k))
                if k not in jobs:
                    jobs[k] = (a, b, ma, mb, vals)
            self.tried.append((vals, ks))
        todo = []
        for k, (a, b, ma, mb, vals) in jobs.items():
            if self.hit(k, '%s and %s at %s' % (a, b, pose_text(table, vals))):
                self.cached['clash'] += 1
            else:
                todo.append(k)

        def one(k):
            a, b, ma, mb, vals = jobs[k]
            return k, scad_parts.shared(self.mesh_text(a, ma), self.mesh_text(b, mb), work, self.timeout)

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
                        self.clashes.append(dict(vals=vals, a=a, b=b, v=v, deep=deep, box=box, key=k))
                        said.add(k)
                else:
                    self.used[k] = '%s and %s at %s' % (a, b, where)
        if self.clashes and self.pictures:
            self.close_ups(shots)
        for c in self.clashes:
            self.problems.append(
                'at %s (the other drivers at the file\'s values) parts %s and %s share %.2f mm³, about %.2f mm deep: '
                'they clash as the mechanism moves. Give them room, move a pivot or fix a shape; narrow the range only '
                'if the real object\'s is narrower; a pose the real object never takes is declared with '
                'echo("NOT_TOGETHER", ...) (rules SCAD-34, DESIGN-36)%s'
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
             '%s. Rule SCAD-34: the pose check and the clash check, %s. The drivers not named in a pose sit at '
             'the file\'s values.' % (time.strftime('%Y-%m-%d %H:%M'),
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
        L += ['', '## Pose check', '']
        L += ['- ' + x for x in self.rebuild] or ['Every moving part, drawn posed, is its zero-pose mesh moved by '
                                                  'the joint table.']
        L += ['', '## Poses tried', '']
        for vals, ks in self.tried:
            L.append('- %s: %s' % (pose_text(table, vals), ', '.join('%s and %s' % (a, b) for a, b, _ in ks)
                                   if ks else 'no pair to check (none comes near that the file\'s pose doesn\'t already cover)'))
        if not self.tried:
            L.append('None.')
        L += ['', '## Poses skipped', '']
        L += ['- %s: inside NOT_TOGETHER %s' % (pose_text(table, v), box_text(b)) for v, b in self.skipped] or ['None.']
        probs = [p for p in self.problems if not p.startswith('at ')]
        if probs:
            L += ['', '## Checks that could not run', ''] + ['- ' + p for p in probs]
        L += ['', 'OpenSCAD runs: pose check %d, clash check %d, close-ups %d; from the cache: %d renders, %d pairs.'
              % (self.runs['pose'], self.runs['clash'], self.runs['pictures'], self.cached['pose'], self.cached['clash'])]
        with open(os.path.join(self.out, 'hinges.md'), 'w', encoding='utf8') as f:
            f.write('\n'.join(L) + '\n')
