"""The parameter test for a .scad design (rule SCAD-17): the same stages and log words as the Fusion one
(fusion/lib/README.md, The parameter test), run as many OpenSCAD calls at once as the computer has cores.

Each trial renders every printable part with the trial's values (-D) and fails on any WARNING or ERROR,
a failed assert(), an empty part, a time limit passed, or a mesh that isn't watertight or has the wrong
number of pieces. Triangles that collapse once saved as binary STL (slivers) don't fail a trial: the
kit's stl/ leaves them out, as slicers do. But OpenSCAD's own export keeps them, and so does the STL a
Customize site makes, so each trial logs them and the test ends with a count. Every trial is a fresh OpenSCAD run, so unlike Fusion there is nothing to put back and
no "did not come back" check.

Stages, quick ones first; the test stops after the first stage with a failure:
  ends      each parameter alone at the low and the high end of its range. When an end fails, the gap
            to the value that works is halved to find the edge: RANGE TOO WIDE: name works from A to B.
  steps     each parameter alone one step either side of its value.
  extremes  every parameter with a range at its low end at once, then all at the high end, then each
            one at its high end with the rest low, and at its low end with the rest high: a tall
            tower over a narrow road breaks where neither all low nor all high looks.
  random    N sets of random values from every range, seed logged. check runs 12 with seed 1, so a
            check that passed passes again. Every second
            set takes values anywhere in the ranges, not only on the slider steps: a typed value
            or a -D can land between steps, and rounding bugs hide there. night asks for 200 sets
            with a 15-minute limit on this stage: a fault that breaks 3 slider mixes in 100 (flat
            triangles from a shrunk round, say) slips past 20 sets about half the time, past 200
            almost never. Sets not started when the limit passes are skipped and counted in the log.
A value whose line says `// fixed-ok: <why>` is a constant on purpose and isn't tried, unless it has a range.
A number with no range is tried a step either side (a whole number ±1, never below 1; else 0.8 and
1.25 times) and left out of extremes and random. A dropdown is tried at each of its other choices, a
true/false at the other one; both join random. Formulas are not tried.

Usage: scad_trials.py design.scad [--mode check|check:NAMES|check:STAGES|check:random=N,seed=S|night]
       [-D name=value ...] [--skip a,b] [--jobs N] [--timeout S] [--log FILE] [--stop FILE]
The trials step around the file's values, or around the -D values when given.
The last line of the log is DONE, STOPPED (the stop file was made), or CHECK FAILED with the failed
trials above it. Most often run through scad_run.py design.scad check, which writes run.log instead.
"""
import argparse, os, random, shlex, shutil, sys, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scad, scad_params, scad_parts, mesh, thin

TESTS = ('ends', 'steps', 'extremes')
NOZZLE_MM = thin.NOZZLE_MM  # one number for the echoed walls and the measured ones
CHECK_RUNS = 12          # random sets in a check run: a fault in 1 mix of 4 slips past 12 about 3 times in 100
CHECK_SEED = 1           # fixed, so a check that passed passes again; night takes a new seed
NIGHT_RUNS = 200         # random sets in a night run
NIGHT_BUDGET_S = 15 * 60  # the random stage of a night stops starting new sets after this long


def fmt(v):
    return scad.literal(v)


def trial_values(v):
    # The Fusion side's fallback for a number with no range. Zero has no size to grow or shrink.
    if v == 0:
        return []
    if isinstance(v, int) or (isinstance(v, float) and v == int(v) and abs(v) >= 1):
        return [int(x) for x in (v - 1, v + 1) if x >= 1]
    return [round(v * f, 4) for f in (0.8, 1.25)]


def merge(bad):
    # 'box: X', 'lid: X' -> 'box, lid: X', so one assert failing in every part is said once.
    out = {}
    for b in bad:
        part, sep, what = b.partition(': ')
        if not sep or ' ' in part:
            part, what = '', b
        out.setdefault(what, []).append(part)
    return ['%s: %s' % (', '.join(p), w) if all(p) else w for w, p in out.items()]


class Stop(Exception):
    pass


class Test:
    def __init__(self, path, log, jobs=None, timeout=scad.TIMEOUT, stop=None, parts=None, base=(), text=None):
        self.path, self.log, self.timeout, self.stop = path, log, timeout, stop
        self.text = text         # the round's text, rendered through stdin (None: the file)
        self.base = list(base)   # -D values of the run: the trials step around these
        self.jobs = jobs or os.cpu_count() or 4
        self.lay = scad_parts.layout(path) if text is None else scad_parts.layout(path, text)
        if parts:
            self.lay['parts'] = [p for p in self.lay['parts'] if p in parts]
        self.lock = threading.Lock()
        self.seen = {}
        self.failed = []
        self.held = {}
        self.count = 0
        self.stopped = False
        self.thin_hits = 0
        self.thinnest = None
        self.sliver_hits = 0
        self.slivers = None  # (count, part, trial) of the trial with the most
        self.slowest = (0.0, '')
        self.work = None     # made when the trials start, removed when they end
        self.deadline = None # random sets not started by this time are skipped
        self.skipped = 0

    def say(self, *a):
        with self.lock:
            self.log(*a)

    def one(self, changes, label=None):
        """Renders every part with these (name, value) changes. Returns the list of problems, [] for none."""
        key = tuple(changes) if label is None and len(changes) == 1 else None
        if key is not None:
            with self.lock:
                if key in self.seen:
                    return self.seen[key]
        if self.stop and os.path.exists(self.stop):
            raise Stop()
        if self.deadline is not None and time.time() > self.deadline:
            with self.lock:
                self.skipped += 1
            return []
        with self.lock:
            self.count += 1
            n = self.count
        label = label or '%s = %s' % (changes[0][0], fmt(changes[0][1]))
        d = tempfile.mkdtemp(dir=self.work)
        bad, walls, took, slivers = [], {}, 0.0, {}
        for p in self.lay['parts']:
            names = {k for k, _ in changes}
            defs = [(k, v) for k, v in self.base if k not in names] + list(changes) + ([('part', p)] if p != 'all' else [])
            stl = os.path.join(d, scad_parts.safe(p) + '.stl')
            r = scad.run(self.path, stl, defines=defs, timeout=self.timeout, text=self.text)
            took += r.seconds
            where = '' if p == 'all' else '%s: ' % p
            if not r.ok:
                bad.append(where + r.why())
                continue
            m = mesh.check(stl, self.lay['pieces'][p])
            bad += [where + x for x in m['problems']]
            if m.get('binary_flat') and not m['problems']:
                slivers[p] = m['binary_flat']
            for e in scad.echoes(r, 'WALL'):
                if len(e) >= 2 and isinstance(e[1], (int, float)):
                    walls[str(e[0])] = min(walls.get(str(e[0]), 1e9), e[1])
        if label in ('all low', 'all high') and self.lay['parts'] != ['all']:
            # The whole model too, as `all` draws it, once at each end: code that runs only for `all`
            # gets tried there. No mesh check: parts that sit on each other share faces in `all`.
            r = scad.run(self.path, os.path.join(d, 'all.stl'), timeout=self.timeout, text=self.text,
                         defines=[(k, v) for k, v in self.base if k not in {c for c, _ in changes}] + list(changes))
            took += r.seconds
            if not r.ok:
                bad.append('all (the whole model): ' + r.why())
        shutil.rmtree(d, ignore_errors=True)
        bad = merge(bad)
        thin = sorted((v, k) for k, v in walls.items() if v < NOZZLE_MM - 1e-9)
        with self.lock:
            if took > self.slowest[0]:
                self.slowest = (took, label)
            self.log('trial %s: %s' % (label, 'FAILED: ' + '; '.join(bad) if bad else 'ok'))
            if bad and len(changes) > 1:
                self.log('  the set: %s' % ', '.join('%s = %s' % (k, fmt(v)) for k, v in changes))
            if bad:
                every = [(k, v) for k, v in self.base if k not in {c for c, _ in changes}] + list(changes)
                self.log('  try it: openscad --hardwarnings %s -o x.stl %s' % (
                    ' '.join('-D %s' % shlex.quote('%s=%s' % (k, fmt(v))) for k, v in every),
                    shlex.quote(os.path.basename(self.path))))
                what = label if len(changes) == 1 else '%s (%s)' % (label, ', '.join('%s = %s' % (k, fmt(v)) for k, v in changes))
                self.failed.append('%s: %s' % (what, '; '.join(bad)))
            if slivers and not bad:
                self.sliver_hits += 1
                self.log('  slivers: %s' % ', '.join('%s %d triangle%s' % (p, n, '' if n == 1 else 's')
                                                      for p, n in sorted(slivers.items())))
                top = max(slivers.items(), key=lambda x: x[1])
                if self.slivers is None or top[1] > self.slivers[0]:
                    self.slivers = (top[1], top[0], label if len(changes) == 1 else '%s (%s)' % (
                        label, ', '.join('%s = %s' % (k, fmt(v)) for k, v in changes)))
            if thin:
                self.thin_hits += 1
                self.log('THIN (under %.1f mm) %s: %s' % (NOZZLE_MM, label, ', '.join('%s %.2f mm' % (k, v) for v, k in thin)))
                if self.thinnest is None or thin[0][0] < self.thinnest[0]:
                    self.thinnest = (thin[0][0], thin[0][1], label)
            if key is not None:
                self.seen[key] = bad
        return bad

    def ends(self, p):
        g, at = p['grid'], p['at']
        last = len(g) - 1
        held = [at, at]
        for side, end in ((0, 0), (1, last)):
            if end == at:
                continue
            if not self.one([(p['name'], g[end])]):
                held[side] = end
                continue
            good, bad_i = at, end
            while abs(bad_i - good) > 1:
                mid = (good + bad_i) // 2
                good, bad_i = (good, mid) if self.one([(p['name'], g[mid])]) else (mid, bad_i)
            held[side] = good
        self.held[p['name']] = (g[held[0]], g[held[1]])
        if held != [0, last]:
            self.say('RANGE TOO WIDE: %s works from %s to %s, its range is %s to %s'
                     % (p['name'], fmt(g[held[0]]), fmt(g[held[1]]), fmt(g[0]), fmt(g[last])))

    def run(self, only=None, tests=TESTS, runs=20, seed=None, skip=(), budget=None):
        # budget: seconds for the random stage; sets not started by then are skipped.
        ranges = scad.ranges
        params, no_range, formulas, others, fixed = [], [], [], [], []
        base = dict(self.base)
        read = scad_params.read(self.path) if self.text is None else scad_params.read(self.path, self.text)
        # A joint's driver stays at its file value: it moves parts, the hinge test moves them (rule SCAD-34).
        drivers = set(scad_parts.joint_ranges(self.path, params=read, text=self.text) or ())
        for p in read:
            if p['name'] in base:
                p = dict(p, value=base[p['name']])
            if p['name'] in skip or (only and p['name'] not in only) or p['name'] in drivers:
                continue
            if p['problem']:
                self.say('not tried, %s: %s' % (p['name'], p['problem']))
                continue
            if 'fixed-ok' in (p.get('comment') or '') and p['low'] is None and p['options'] is None:
                # A range wins over fixed-ok: a note that silences a lint warning never takes a size out of the test.
                fixed.append(p['name'])
                continue
            v = p['value']
            if p['options'] is not None or isinstance(v, bool):
                choices = p['options'] if p['options'] is not None else [True, False]
                others.append(dict(p, choices=[c for c in choices if c != v], all=choices))
            elif scad_params.numeric(p) and p['low'] is not None:
                g = ranges.grid(p['low'], p['high'], p['step'])
                g = [int(round(x)) if float(p['step']).is_integer() and float(p['low']).is_integer() else round(x, 6)
                     for x in g]
                at = min(range(len(g)), key=lambda k: abs(g[k] - v))
                params.append(dict(p, grid=g, at=at))
            elif scad_params.numeric(p):
                if trial_values(v):
                    no_range.append(p)
            elif v is None:
                formulas.append(p['name'])
        if only:
            missing = set(only) - {p['name'] for p in params + no_range + others} - set(fixed) - drivers
            if set(only) & drivers:
                self.say('%s: the driver of a joint, so not tried; the hinge test moves it'
                         % ', '.join(sorted(set(only) & drivers)))
            if set(only) & set(fixed):
                self.say('%s: marked fixed-ok, so not tried; take the fixed-ok note off to test it'
                         % ', '.join(sorted(set(only) & set(fixed))))
            if missing:
                raise SystemExit('the parameter test names %s, but the design has no such plain-value parameter'
                                 % ', '.join(sorted(missing)))
        if formulas:
            self.say('not tried, a formula: %s' % ', '.join(formulas))
        if drivers and not only:
            self.say('not tried, the driver of a joint (the hinge test moves it): %s' % ', '.join(sorted(drivers)))
        if fixed:
            self.say('fixed on purpose (fixed-ok), not tried: %s' % ', '.join(fixed))
        if no_range:
            self.say('no range for %s: tried a step either side, and left out of extremes and random. Give each '
                     'one a range: // [low:step:high] for a favorite, // range low:step:high in Hidden (rule SCAD-3)'
                     % ', '.join(p['name'] for p in no_range))
        t0 = time.time()
        self.say('parameter test: %s, %d parameters, %d part%s, %d at once' % (
            ', '.join(tests), len(params) + len(no_range) + len(others), len(self.lay['parts']),
            '' if len(self.lay['parts']) == 1 else 's', self.jobs))
        self.work = tempfile.mkdtemp(prefix='scad-trials-')
        ex = ThreadPoolExecutor(self.jobs)
        stopped = False
        try:
            for t, test in enumerate(tests):
                failed = len(self.failed)
                self.say('--- %s' % test)
                jobs = []
                if test in ('ends', 'steps'):
                    for p in no_range:
                        jobs += [ex.submit(self.one, [(p['name'], x)]) for x in trial_values(p['value'])]
                    for p in others:
                        if test == 'ends':
                            jobs += [ex.submit(self.one, [(p['name'], x)]) for x in p['choices']]
                    for p in params:
                        if test == 'ends':
                            jobs.append(ex.submit(self.ends, p))
                        else:
                            jobs += [ex.submit(self.one, [(p['name'], p['grid'][k])])
                                     for k in (p['at'] - 1, p['at'] + 1) if 0 <= k < len(p['grid'])]
                elif test == 'extremes' and not params:
                    self.say('no parameter has a range, so there is no extremes stage')
                elif not params and not others:
                    self.say('no parameter has a range or choices, so there is no random stage')
                elif test == 'extremes':
                    jobs.append(ex.submit(self.one, [(p['name'], p['grid'][0]) for p in params], 'all low'))
                    jobs.append(ex.submit(self.one, [(p['name'], p['grid'][-1]) for p in params], 'all high'))
                    if len(params) > 1:
                        for name, s, what in corners(params):
                            jobs.append(ex.submit(self.one, s, what))
                    self.say('(no "all low, then all high": every OpenSCAD trial starts fresh, so the way between '
                             'two sets cannot matter)')
                else:
                    seed = seed if seed is not None else int(time.time())
                    self.seed = seed
                    rng = random.Random(seed)
                    self.say('random sets: %d, seed %d%s' % (runs, seed, ', time limit %d s' % budget if budget else ''))
                    if budget:
                        self.deadline = time.time() + budget
                    for k in range(runs):
                        s = [(p['name'], random_value(p, rng, k % 2 == 1)) for p in params]
                        s += [(p['name'], rng.choice(p['all'])) for p in others]
                        jobs.append(ex.submit(self.one, s, 'random %d of %d' % (k + 1, runs)))
                for j in jobs:
                    j.result()
                if self.deadline is not None:
                    self.deadline = None
                    if self.skipped:
                        self.say('random sets: the time limit passed after %d of %d sets; %d not run. Run '
                                 'check:random=%d,seed=%d (no time limit there) to try them all'
                                 % (runs - self.skipped, runs, self.skipped, runs, self.seed))
                if len(self.failed) > failed and t + 1 < len(tests):
                    self.say('the %s stage failed, so %s did not run' % (test, ', '.join(tests[t + 1:])))
                    break
        except Stop:
            stopped = self.stopped = True
            self.say('parameter test stopped by the stop file after %d trials' % self.count)
            os.remove(self.stop)
        finally:
            ex.shutdown(cancel_futures=True)
            shutil.rmtree(self.work, ignore_errors=True)
        self.say('parameter test: %d of %d trials failed, %.0f s' % (len(self.failed), self.count, time.time() - t0))
        if self.slowest[1]:
            self.say('slowest trial: %s, %.1f s' % (self.slowest[1], self.slowest[0]))
        if self.sliver_hits:
            self.say('SLIVERS in %d of %d trials, most %d triangles in %s at %s: triangles that collapse to a '
                     'line once saved as binary STL, most often where two faces cross at a shallow angle. The kit\'s '
                     'stl/ and slicers leave them out, so they don\'t fail the test, but OpenSCAD\'s own export and a '
                     'Customize site\'s STL keep them. Reported only; to get rid of them, give the faces a clear '
                     'angle or overlap at that set (rule SCAD-15)'
                     % (self.sliver_hits, self.count, self.slivers[0], self.slivers[1], self.slivers[2]))
        if self.thin_hits:
            self.say('thin parts in %d of %d trials, thinnest %s %.2f mm at %s (reported only, rule SCAD-16)'
                     % (self.thin_hits, self.count, self.thinnest[1], self.thinnest[0], self.thinnest[2]))
        return not stopped


def corners(params):
    """[(name, set, label)]: each ranged parameter at one end with every other one at the other end."""
    out = []
    for p in params:
        for end, rest, word in ((-1, 0, 'high'), (0, -1, 'low')):
            s = [(q['name'], q['grid'][end] if q is p else q['grid'][rest]) for q in params]
            if s not in [o[1] for o in out]:  # with two parameters, "a high" is "b low"
                out.append((p['name'], s, '%s %s, the rest %s' % (p['name'], word, 'low' if word == 'high' else 'high')))
    return out


def random_value(p, rng, between):
    """A random value of a ranged parameter: a slider step, or with between anywhere in the range.
    A whole-number parameter stays a whole number."""
    g = p['grid']
    if not between or all(isinstance(x, int) for x in g):
        return rng.choice(g)
    return round(rng.uniform(g[0], g[-1]), 4)


def parse_mode(mode):
    """'check', 'check:width,height', 'check:extremes', 'check:random=50,seed=7', 'night' ->
    dict(only, tests, runs, seed, budget). check = the three stages plus CHECK_RUNS random sets with
    CHECK_SEED; night = the three stages plus NIGHT_RUNS random sets, the random stage held to
    NIGHT_BUDGET_S. Naming stages runs only those."""
    kind, _, rest = mode.partition(':')
    out = dict(only=None, tests=list(TESTS) + ['random'], runs=CHECK_RUNS, seed=CHECK_SEED, budget=None)
    if kind == 'night':
        out['seed'] = None
        out['tests'] = list(TESTS) + ['random']
        out['runs'], out['budget'] = NIGHT_RUNS, NIGHT_BUDGET_S
    elif kind != 'check':
        raise SystemExit('mode %s: use check, check:NAMES, check:extremes, check:random=N,seed=S or night' % mode)
    if rest:
        words = [w.strip() for w in rest.split(',') if w.strip()]
        stages = [w for w in words if w in TESTS + ('random',) or w.startswith(('random=', 'seed='))]
        names = [w for w in words if w not in stages]
        if names:
            out['only'] = names
        if stages:
            out['tests'] = []
            if kind == 'check':  # named stages: random only when named, 20 sets and a new seed unless given
                out['runs'], out['seed'] = 20, None
            def number(w, low):
                try:
                    n = int(w.split('=')[1])
                except ValueError:
                    n = None
                if n is None or n < low:
                    raise SystemExit('mode %s: %s needs a whole number%s, like check:random=20,seed=7'
                                     % (mode, w.split('=')[0], ' of 1 or more' if low else ''))
                return n
            for w in stages:
                if w.startswith('random'):
                    out['tests'].append('random')
                    if '=' in w:
                        out['runs'] = number(w, 1)
                elif w.startswith('seed='):
                    out['seed'] = number(w, 0)
                else:
                    out['tests'].append(w)
            if out['seed'] is not None and 'random' not in out['tests']:
                out['tests'].append('random')
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('scad')
    ap.add_argument('--mode', default='check', help='check, check:NAMES, check:extremes, check:random=N,seed=S, night')
    ap.add_argument('--jobs', type=scad.jobs)
    ap.add_argument('--timeout', type=scad.seconds, default=scad.TIMEOUT, help='seconds for one trial (default %d)' % scad.TIMEOUT)
    ap.add_argument('--log')
    ap.add_argument('--stop')
    ap.add_argument('--skip', default='')
    ap.add_argument('-D', dest='defines', action='append', default=[], metavar='NAME=VALUE')
    a = ap.parse_args()
    m = parse_mode(a.mode)
    base = scad.parse_defines(a.defines)
    if not a.log:
        scad.plain_folders(os.path.join(os.path.dirname(os.path.abspath(a.scad)), 'out'))
    log = scad.Log(a.log or os.path.join(os.path.dirname(os.path.abspath(a.scad)), 'out', 'trials.log'))
    t = Test(a.scad, log, a.jobs, a.timeout, a.stop or os.path.join(os.path.dirname(log.path), 'stop'), base=base)
    try:
        t.run(m['only'], m['tests'], m['runs'], m['seed'], [s for s in a.skip.split(',') if s], m['budget'])
    except SystemExit as e:
        t.failed.append(str(e))
    for f in t.failed:
        log('TRIAL FAILED: ' + f)
    log('CHECK FAILED' if t.failed else 'STOPPED' if t.stopped else 'DONE')
    log.close()
    sys.exit(1 if t.failed or t.stopped else 0)


if __name__ == '__main__':
    main()
