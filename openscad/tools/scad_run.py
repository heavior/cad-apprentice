"""Runs one round of a .scad design: the fail-fast check, every part and color to STL, the mesh and
overlap checks, the pictures, the viewer's parts list, and (when asked) the parameter test.
The OpenSCAD side of the Fusion runner (fusion/tools/fusion_outputs.py); see openscad/README.md.

Usage: scad_run.py design.scad [MODE] [-D name=value ...] [--jobs N] [--timeout S] [--no-pictures] [--quiet]
MODE:
  round                (the default) lint, parts, checks, pictures, view.json
  hinges               a round whose hinge test (rule SCAD-34) tries more poses: 9 values inside each driver's
                       range, its middle in the pose and still checks, the pairs of drivers on a 3 × 3 grid
  check                a round, then the parameter test: ends, steps, extremes, 12 random sets (seed 1)
  check:a,b            ... only for these parameters
  check:extremes       ... only these stages (ends, steps, extremes, random=N, seed=S)
  night                a round, then all three stages and 200 random sets, the random stage held to
                       15 minutes (after random sets that failed, the same seed again until it passes)
  stl                  the parts and colors to STL for printing, at print detail ($fa = 1, $fs = 0.1:
                       a large circle gets 360 sides, not 60), with their checks, no pictures, and the
                       command that builds the .3mf print project. -D $fa=… or -D $fs=… sets your own
  changed              what changed in the .scad since the last round that passed (a diff)
  live                 only the viewer's STLs (stl/view) and view.json, at the design's own detail: no
                       checks, no pictures, no print STLs, not a round that passed. For watching the
                       work live: run it in the background after each change while you keep working
  live:a,b             ... only these parts, the rest of the view kept as it is (the parts and their
                       colors must be the ones the last view.json lists; else plain live or a round)
                       Its log is out/live.log; a round already running makes it stop at once.
The project folder is the one the .scad is in. It writes:
  stl/<part>.stl and stl/<part>_<color>.stl   pictures/<name>_<view>.png   view.json
  out/run.log (this run, the parameter test too)  out/last-run.json  out/last-test.json (the last
  check or night)  out/hinges.md and out/hinges-cache.json (the hinge test of a design with joints)
  out/scene.scad (what the pictures show)  out/.versions/NNN.scad (each design that passed a round)
  out/.last-built.scad (the last one)
  out/shown.scad and out/shown.json: the design as the parts in stl/view were built from, with its time,
  mode and SHA-1. The viewer's Customizer previews it. If the last run failed, shown.json has a `behind`
  entry with the time and the first failed line.
  out/running: its process id, while it runs. A second round of the design waits up to 30 minutes for
  it; the viewer's Customizer waits only when it has no out/shown.scad to preview.
stl mode leaves the pictures, stl/view and view.json as they were. A one-part design's view is its
stl/all*.stl, so there stl mode writes out/shown.scad and out/shown.json too.
-D values are the base the parameter test steps around.
--no-pictures skips the pictures (the round's old ones are still removed): for the fix loop, when
only the checks and the parameter test matter.
The log's last line is DONE, STOPPED (the stop file out/stop was made during the parameter test; nothing
is saved as passed), or CHECK FAILED with the reasons above it. Exit 0 only for DONE.
"""
import argparse, concurrent.futures, difflib, hashlib, json, os, re, shutil, signal, sys, time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mesh, scad, scad_hinges, scad_lint, scad_params, scad_parts, scad_pictures, scad_trials, thin
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'viewer'))
try:
    import serve    # viewer/serve.py: the viewer's notes the agent hasn't read
except Exception as e:                  # a broken viewer never stops a round
    serve = None
    SERVE_ERROR = e

VIEWS = ('iso', 'front', 'top', 'side')
SLOW_PART_S = 10   # a part slower than this may time out on a Customize site (rule SCAD-13: one timed out at about 16 s)
SLOW_TEST_S = 2    # a part slower than this makes the parameter test slow: it renders each part once a set


def versions(out, path, text=None):
    """(changed lines since the last round that passed, that file or None). text: the design's text as
    the run read it, in place of the file's."""
    last = os.path.join(out, '.last-built.scad')
    if not os.path.exists(last):
        return None, None
    a = Path(last).read_text(encoding='utf8').splitlines()
    b = (Path(path).read_text(encoding='utf8') if text is None else text).splitlines()
    # An edited line counts once, not as one line out and one in.
    n = sum(max(i2 - i1, j2 - j1) for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b).get_opcodes() if op != 'equal')
    return n, last


def keep(out, path, text=None):
    # Saves the design that passed: out/.last-built.scad and out/.versions/NNN.scad when it changed.
    # text: the design as the run read it and rendered it, so an edit saved during the run isn't kept.
    d = os.path.join(out, '.versions')
    os.makedirs(d, exist_ok=True)
    # By number, not by name: 1000.scad comes after 999.scad. Other files there are left alone.
    old = sorted((int(f[:-5]), f) for f in os.listdir(d) if re.fullmatch(r'\d+\.scad', f))
    if text is None:
        text = scad.read_design(path)
    # Every copy keeps every old name and comment, so git leaves the folder out (rule SCAD-26).
    ignore = os.path.join(d, '.gitignore')
    if not os.path.exists(ignore):
        Path(ignore).write_text('# Old copies of the design, with every name and comment it ever had: never share them.\n*\n',
                                encoding='utf8')
    if not old or Path(os.path.join(d, old[-1][1])).read_bytes() != text.encode('utf8'):
        write_text(os.path.join(d, '%03d.scad' % (old[-1][0] + 1 if old else 1)), text)
    write_text(os.path.join(out, '.last-built.scad'), text)


def move_in(files, folder):
    """Moves each entry's STL into folder whole (os.replace), so the folder never holds half a file.
    Returns their names, for prune()."""
    names = set()
    if not files and not os.path.isdir(folder):
        return names
    os.makedirs(folder, exist_ok=True)
    for t in files:
        if os.path.exists(t['stl']):
            final = os.path.join(folder, os.path.basename(t['stl']))
            os.replace(t['stl'], final)
            t['stl'] = final
        names.add(os.path.basename(t['stl']))
    return names


def prune(folder, names):
    """Removes the STLs in folder that aren't among names: the folder ends with this run's set. For the
    viewer's STLs, after view.json names the new set, so it never names a file that is gone."""
    if not os.path.isdir(folder):
        return
    for f in os.listdir(folder):
        if f.endswith('.stl') and f not in names:
            os.remove(os.path.join(folder, f))


def write_text(path, text):
    # The text as it is, its line ends kept, like the copy of a file it was read from.
    with open(path, 'w', encoding='utf8', newline='') as f:
        f.write(text)


def view_json(project, title, view, lay, params, scad_file, defines, table=None):
    # The viewer's tree: one entry per part, a group of its colors when it has more than one.
    # "customize" tells the viewer's Customizer which design to render and the -D values these
    # parts were built with, so its Reset goes back to what the saved parts show.
    # table: a design's joint table (rule SCAD-34), so the viewer poses the parts drawn at the zero pose.
    def item(name, t):
        it = {'name': name, 'stl': os.path.relpath(t['stl'], project)}
        if t['color']:
            it['color'] = scad_parts.shown_color(t)
        return it
    def entry(p):
        ts = [t for t in view if t['part'] == p]
        name = p if p != 'all' else title
        if len(ts) > 1:
            return {'name': name, 'children': [item(t['color'], t) for t in ts]}
        return item(name, ts[0]) if ts else None
    # The design's groups (scad_parts.layout): "group": true tells the viewer the children are parts,
    # each moving on its own, not the colors of one. A group sits where its first part would.
    in_group = {p: g for g, ps in (lay.get('groups') or {}).items() for p in ps}
    parts, groups = [], {}
    for p in lay['parts']:
        it = entry(p)
        if it is None:
            continue
        g = in_group.get(p)
        if g is None:
            parts.append(it)
        else:
            if g not in groups:
                groups[g] = {'name': g, 'group': True, 'children': []}
                parts.append(groups[g])
            groups[g]['children'].append(it)
    # Declared fits (echo("FIT", ...)): the viewer names each by its parts, so an overlap there reads
    # as the design, not a clash.
    fits = [{'parts': list(k), 'mm': mm} for k, mm in sorted(scad_parts.declared_fits(view, lay)[0].items())]
    data = {'title': title, 'parts': parts, 'params': params,
            'customize': {'openscad': os.path.relpath(scad_file, project), 'built_with': dict(defines)}}
    if fits:
        data['fits'] = fits
    if table:
        data.update({k: table[k] for k in scad_parts.TABLE_KEYS})
    write_view_json(project, data)


def write_view_json(project, data):
    write_whole(os.path.join(project, 'view.json'), (json.dumps(data, indent=1, ensure_ascii=False) + '\n').encode('utf8'))


def write_whole(path, data):
    # To a temporary name beside it, then os.replace: a reader never gets half a file.
    tmp = '%s.%d.tmp' % (path, os.getpid())
    with open(tmp, 'wb') as f:
        f.write(data)
    os.replace(tmp, path)


SHOWN = {}   # the run's snapshot: out, project, design, mode, at, text; written once it is out/shown.scad and .json


def shows(project, path):
    """Whether view.json names this design: an stl run of a one-part design moves the snapshot only when
    the viewer shows that design, so another design's snapshot in the same folder stays."""
    try:
        with open(os.path.join(project, 'view.json'), encoding='utf8') as f:
            named = json.load(f)['customize']['openscad']
    except (OSError, ValueError, KeyError, TypeError):
        return False
    return os.path.normpath(named) == os.path.relpath(path, project)


def take_snapshot(out, project, path, mode, text):
    """Readies the snapshot of a run that holds out/running (a round, check, night, hinges or live): the
    text it renders, written by snapshot() when its view parts land."""
    SHOWN.update(out=out, project=project, design=os.path.relpath(path, project), mode=mode,
                 at=time.strftime('%Y-%m-%dT%H:%M:%S'), text=text, written=False)


def snapshot():
    """out/shown.scad, the design as the parts on screen were built from it, then out/shown.json, which
    names it: the viewer's previews render it. Clears behind."""
    s = SHOWN
    if not s:
        return     # an stl run of a design the viewer doesn't show takes no snapshot
    data = s['text'].encode('utf8')
    write_whole(os.path.join(s['out'], 'shown.scad'), data)
    info = {'design': s['design'], 'at': s['at'], 'mode': s['mode'], 'sha1': hashlib.sha1(data).hexdigest()}
    write_whole(os.path.join(s['out'], 'shown.json'), (json.dumps(info, indent=1, ensure_ascii=False) + '\n').encode('utf8'))
    s['written'] = True


def behind(why):
    """A run that failed before its parts landed: out/shown.json gets behind (when, the mode, the first
    failed line), so the page says the parts on screen are an older version. The next snapshot clears it."""
    s = SHOWN
    if not s or s['written'] or s['mode'] == 'stl':
        return
    f = os.path.join(s['out'], 'shown.json')
    try:
        with open(f, encoding='utf8') as fh:
            info = json.load(fh)
    except (OSError, ValueError):
        return
    # The snapshot of another design in this folder: this run's failure says nothing of its parts.
    if not isinstance(info, dict) or info.get('design') != s['design']:
        return
    why = str(why)
    for p in sorted({s['project'], os.path.realpath(s['project'])}, key=len, reverse=True):
        why = why.replace(p + os.sep, '')      # no full path: it holds the account name
    info['behind'] = {'at': time.strftime('%Y-%m-%dT%H:%M:%S'), 'mode': s['mode'], 'why': why[:200]}
    write_whole(f, (json.dumps(info, indent=1, ensure_ascii=False) + '\n').encode('utf8'))


def favorites(path, defines, text=None):
    """The favorite parameters and their values, the -D values over them, for view.json. text: the
    design's text as the run read it."""
    params = {}
    try:
        for p in scad_params.read(path, text):
            if p['favorite']:
                params[p['name']] = p['value']
    except SystemExit:
        pass
    params.update({k: v for k, v in defines})
    return {k: int(v) if isinstance(v, float) and v.is_integer() else v for k, v in params.items()}


def listed_stls(project):
    """The STL paths view.json lists (as written, relative to the project), or None without one."""
    try:
        with open(os.path.join(project, 'view.json'), encoding='utf8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    found = set()

    def walk(items):
        for it in items if isinstance(items, list) else []:
            if isinstance(it, dict):
                if isinstance(it.get('stl'), str):
                    found.add(os.path.normpath(it['stl']))
                walk(it.get('children'))
    walk(data.get('parts') if isinstance(data, dict) else None)
    return found


def live(path, project, out, stem, mode, defines, a):
    """live and live:a,b: the viewer's STLs and (plain live) view.json, nothing else, so the person
    watches the work as it goes. Each STL is rendered aside and moved into stl/view when it is whole,
    so the viewer never loads half a file, and a part that fails keeps its last good one. The design's
    text is read once, here: every render of the run is of that text."""
    text = scad.read_design(path)
    lay = scad_parts.layout(path, text)
    only = None
    if mode.startswith('live:'):
        only = [n.strip() for n in mode[5:].split(',') if n.strip()]
        bad = [n for n in only if n not in lay['parts']]
        if bad or not only:
            raise SystemExit('live:%s: no such part. The parts are %s' % (','.join(bad), ', '.join(lay['parts'])))
        listed = listed_stls(project)
        want = [os.path.normpath(os.path.join('stl', 'view', f)) for _, _, f in scad_parts.view_files(lay, only)]
        if listed is None or any(w not in listed for w in want):
            raise SystemExit('the parts or their colors are not the ones the last view.json lists: run plain live, '
                             'or a round')
    try:
        mark_running(out, wait=0)
    except SystemExit:
        print('a round of this design is running: its parts reach the viewer when it ends; live did nothing')
        return
    take_snapshot(out, project, path, mode, text)
    log = scad.Log(os.path.join(out, 'live.log'), quiet=a.quiet)
    OPEN_LOG.append(log)
    t0 = time.time()
    log('%s %s, %s' % (stem, mode, time.strftime('%Y-%m-%d %H:%M:%S')))
    for lvl, no, msg in scad_lint.lint(path, text=text):
        if lvl == 'ERROR':
            log('ERROR%s: %s' % (' line %d' % no if no else '', msg))
            log('the fail-fast check found errors, so nothing was rendered')
            log('CHECK FAILED')
            log.close()
            behind('lint: ' + msg)
            sys.exit(1)
    view_dir = os.path.join(project, 'stl', 'view')
    aside = os.path.join(out, 'live')
    shutil.rmtree(aside, ignore_errors=True)
    os.makedirs(view_dir, exist_ok=True)
    view = scad_parts.export_view(path, aside, defines, a.timeout, a.jobs, lay, only=only, text=text)
    failed = []
    # A design with joints: the table from these runs' echoes, the parts not drawn from view.json's. Which
    # drivers need a rebuild only a round's hinge test finds, so those flags stay the last view.json's.
    ranges = scad_parts.joint_ranges(path, defines, text=text)
    table, old, probs, no_table = None, {}, [], False
    if ranges is not None and all(t['result'].ok for t in view):
        try:
            with open(os.path.join(project, 'view.json'), encoding='utf8') as f:
                old = json.load(f)
        except (OSError, ValueError):
            pass
        old = old if isinstance(old, dict) else {}
        moving = old.get('moving') if isinstance(old.get('moving'), dict) else None
        if only is not None and moving is None:
            # No table to take the other parts from: theirs would read as joints with no part.
            no_table = True
        else:
            table, probs = scad_parts.view_table(view, ranges, lay['parts'], moving if only is not None else {})
            was = old.get('drivers') if isinstance(old.get('drivers'), dict) else {}
            for n, x in table['drivers'].items():
                x['rebuild'] = bool(isinstance(was.get(n), dict) and was[n].get('rebuild'))
    names = set()
    for t in view:
        if t['result'].ok:
            final = os.path.join(view_dir, os.path.basename(t['stl']))
            os.replace(t['stl'], final)
            t['stl'] = final
            names.add(os.path.basename(final))
            log('part %s%s: %.1f s' % (t['part'], ' in %s' % t['color'] if len(lay['colors'][t['part']]) > 1 else '',
                                      t['result'].seconds))
        else:
            failed.append('%s: %s' % (t['part'], t['result'].why()))
    shutil.rmtree(aside, ignore_errors=True)
    if probs:
        table = None
    if only is None and not failed and not probs:
        view_json(project, stem.replace('_', ' '), view, lay, favorites(path, defines, text), path, defines, table)
        prune(view_dir, names)
        log('view.json: %d part%s' % (len(lay['parts']), '' if len(lay['parts']) == 1 else 's'))
    elif table and not failed and old:
        old.update({k: table[k] for k in scad_parts.TABLE_KEYS})
        write_view_json(project, old)
        log('view.json: the joint table')
    # Every part it drew is in: the previews render this text. A part that failed keeps the old one.
    if failed:
        behind(failed[0])
    else:
        snapshot()
    if no_table and not failed:
        log('view.json has no joint table yet: run plain live or a round to add it')
    log('time: %.0f s; not a round: run one for the checks and pictures' % (time.time() - t0))
    for f in failed:
        log('CHECK FAILED: ' + f + ' (the viewer keeps its last good STL)')
    for p in probs:
        log('CHECK FAILED: %s (view.json keeps its last joint table)' % p)
    log('CHECK FAILED' if failed or probs else 'DONE')
    log.close()
    sys.exit(1 if failed or probs else 0)


def record(out, path, mode, defines, done, test, trials, failed, seconds, stopped=False, text=None):
    """out/last-run.json: what the last run checked and how it went, for the project document (rule DOC-5).
    A check or night run is also kept as out/last-test.json, so a later round doesn't hide the last test."""
    rec = {'date': time.strftime('%Y-%m-%d %H:%M'), 'mode': mode, 'script': scad.sha12(path, text),
           'openscad': scad.version(), 'bosl2': scad.bosl2_version(), 'values': {k: v for k, v in defines},
           'seconds': round(seconds, 1), 'passed': not failed and not stopped, 'stopped': stopped,
           'failed': failed,
           'parts': [{'part': r['part'], 'color': r['color'], 'seconds': round(r['result'].seconds, 2),
                      'size': [round(x, 2) for x in r['mesh']['size']] if r['mesh'] and r['mesh']['size'] else None,
                      'volume': round(r['mesh']['volume'], 1) if r['mesh'] else None,
                      'pieces': r['mesh']['pieces'] if r['mesh'] else None,
                      'thin': r.get('thin')} for r in done]}
    if test is not None:
        rec['test'] = {'stages': list(trials['tests']), 'only': trials['only'], 'trials': test.count,
                       'failed': list(test.failed), 'seed': getattr(test, 'seed', trials['seed'])}
    with open(os.path.join(out, 'last-run.json'), 'w') as f:
        json.dump(rec, f, indent=1)
    if test is not None:
        with open(os.path.join(out, 'last-test.json'), 'w') as f:
            json.dump(rec, f, indent=1)


def failed_seed(out):
    # The seed of the last random sets when they failed (not stopped), else None: night reuses it, so a
    # fix is proved on the values that broke.
    try:
        with open(os.path.join(out, 'last-test.json'), encoding='utf8') as f:
            rec = json.load(f)
    except (OSError, ValueError):
        return None
    test = rec.get('test') or {}
    if rec.get('passed') or rec.get('stopped') or 'random' not in test.get('stages', []) or not test.get('failed'):
        return None
    return test.get('seed')


# The detail of the STLs for printing (stl mode): curves as fine as a printer can show. The design's own
# $fa = 6; $fs = 0.4 (rule SCAD-13) give a large circle 60 sides, flats a viewer and a big print show.
PRINT_DETAIL = [('$fa', 1), ('$fs', 0.1)]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('scad')
    ap.add_argument('mode', nargs='?', default='round')
    ap.add_argument('-D', dest='defines', action='append', default=[], metavar='NAME=VALUE')
    ap.add_argument('--jobs', type=scad.jobs)
    ap.add_argument('--timeout', type=scad.seconds, default=scad.TIMEOUT, help='seconds for one part (default %d)' % scad.TIMEOUT)
    ap.add_argument('--no-pictures', action='store_true', help='skip the pictures')
    ap.add_argument('--quiet', action='store_true')
    a = ap.parse_args()

    path = os.path.abspath(a.scad)
    project = os.path.dirname(path)
    out = os.path.join(project, 'out')
    # A project from elsewhere can ship a link where the round writes or deletes: stop before any.
    scad.plain_folders(out, os.path.join(out, '.versions'), os.path.join(out, 'print'), os.path.join(out, 'view'),
                       os.path.join(project, 'stl'),
                       os.path.join(project, 'stl', 'view'), os.path.join(project, 'pictures'),
                       files=[os.path.join(project, f) for f in ('view.json', 'view-style.json', 'decals.json')])
    os.makedirs(out, exist_ok=True)
    stem = os.path.splitext(os.path.basename(path))[0]

    if a.mode == 'changed':
        scad.read_design(path)      # a design that isn't UTF-8 stops here, with words
        n, last = versions(out, path)
        if last is None:
            print('no round has passed yet, so there is nothing to compare with')
            return
        sys.stdout.writelines(difflib.unified_diff(Path(last).read_text(encoding='utf8').splitlines(True),
                                                   Path(path).read_text(encoding='utf8').splitlines(True), 'last round', 'now'))
        print('%d line%s changed since the last round that passed' % (n, '' if n == 1 else 's'))
        return

    defines = scad.parse_defines(a.defines)
    mode = a.mode
    if mode == 'live' or mode.startswith('live:'):
        live(path, project, out, stem, mode, defines, a)
        return
    trials = None
    if mode.startswith(('check', 'night')):
        trials = scad_trials.parse_mode(mode)
    elif mode not in ('round', 'hinges', 'stl'):
        raise SystemExit('mode %s: use round, hinges, check, check:NAMES, check:STAGES, night, stl, live, live:PARTS '
                         'or changed' % mode)

    if trials and trials['only']:
        # A misspelt name or stage word should stop the run now, not after a whole round.
        known = {p['name'] for p in scad_params.read(path, scad.read_design(path))}
        missing = [n for n in trials['only'] if n not in known]
        if missing:
            raise SystemExit('%s: no such parameter. After check: give parameter names, or the stages %s, '
                             'random=N, seed=S' % (', '.join(missing), ', '.join(scad_trials.TESTS + ('random',))))

    replay = None
    if mode == 'night' and trials['seed'] is None:
        replay = failed_seed(out)
        trials['seed'] = replay

    # Before the log opens: a round already running (the agent's, or the viewer's rebuild after a
    # Save) is waited for, so its log and files aren't wiped under it.
    mark_running(out)
    # The design's text, read once: every render of the round is of it, so an edit saved meanwhile
    # goes into none of it (nor into the copy kept as passed).
    text = scad.read_design(path)
    if mode != 'stl':
        take_snapshot(out, project, path, mode, text)
    log = scad.Log(os.path.join(out, 'run.log'), quiet=a.quiet)
    OPEN_LOG.append(log)
    if replay is not None:
        log('night: the last random sets failed with seed %d, so this night uses that seed again; a new '
            'seed comes once it passes' % replay)
    t0 = time.time()
    times = []
    failed = []

    def step(name, since):
        times.append((name, time.time() - since))

    log('%s %s, OpenSCAD %s, BOSL2 %s, %s' % (stem, mode, scad.version(), scad.bosl2_version() or 'not found',
                                           time.strftime('%Y-%m-%d %H:%M:%S')))
    if defines:
        log('values: %s' % ', '.join('%s = %s' % (k, scad.literal(v)) for k, v in defines))
    n, _ = versions(out, path, text)
    if n is not None:
        log('changed since the last round that passed: %d lines (scad_run.py %s changed)' % (n, os.path.basename(a.scad)))

    # The round's own pictures go first, so after a failed round (lint included) no old picture passes for
    # the new design. Close-ups and range pictures are named otherwise and stay.
    if mode != 'stl':
        for v in VIEWS:
            old = os.path.join(project, 'pictures', '%s_%s.png' % (stem, v))
            if os.path.exists(old):
                os.remove(old)

    # 1. The fail-fast check.
    s = time.time()
    for lvl, no, msg in scad_lint.lint(path, text=text):
        if lvl != 'NOTE' or mode != 'stl':
            log('%s%s: %s' % (lvl, ' line %d' % no if no else '', msg))
        if lvl == 'ERROR':
            failed.append('lint: ' + msg)
    step('lint', s)
    if failed:
        log('the fail-fast check found errors, so nothing was rendered')
        for f in failed:
            log('CHECK FAILED: ' + f)
        log('CHECK FAILED')
        log.close()
        behind(failed[0])
        sys.exit(1)

    # 2. Every part and color to STL, with the mesh and overlap checks.
    s = time.time()
    lay = scad_parts.layout(path, text)
    stl = os.path.join(project, 'stl')
    # The STLs render aside, in out/print and out/view, and move into stl/ and stl/view whole: the viewer
    # never loads half a file, and a round that fails leaves the parts on screen as they were. A one-part
    # design's view is its print STL (export_view reuses it), so in a round its print STLs move in with the view.
    aside, view_aside = os.path.join(out, 'print'), os.path.join(out, 'view')
    for d in (aside, view_aside):
        shutil.rmtree(d, ignore_errors=True)
    with_view = lay['parts'] == ['all']
    if mode == 'stl' and with_view and shows(project, path):
        take_snapshot(out, project, path, mode, text)
    # The print files get fine curves; a round for the viewer keeps the design's own fast ones.
    given = {k for k, _ in defines}
    fine = [(k, v) for k, v in PRINT_DETAIL if mode == 'stl' and k not in given]
    if fine:
        log('print detail: %s' % ', '.join('%s = %s' % (k, scad.literal(v)) for k, v in fine))
    done = scad_parts.export(path, aside, defines + fine, timeout=a.timeout * (4 if fine else 1), jobs=a.jobs, lay=lay,
                             text=text)
    if not with_view:
        prune(stl, move_in(done, stl))
    for r in done:
        what = r['part'] + (' in %s' % r['color'] if r['color'] else '')
        if r.get('empty'):
            log('part %s: empty, this color is switched off, %.1f s' % (what, r['result'].seconds))
            continue
        m = r['mesh']
        flat = m.get('binary_flat') if m and not m.get('problems') else 0
        log('part %s: %s, %.1f s%s%s' % (what, mesh.text(m) if m else 'no mesh', r['result'].seconds,
                                       '' if r['result'].ok else ' FAILED',
                                       '; slivers: %d triangle%s collapse as binary STL, left out of stl/ but kept '
                                       'by OpenSCAD\'s own export (rule SCAD-15)' % (flat, '' if flat == 1 else 's')
                                       if flat else ''))
    # Thin walls, once each. A WALL echo at the top of the file prints in every part's run, so it names
    # no part; one inside a part's module names the parts it came from.
    walls, whole = {}, [r for r in done if r['color'] is None and not r.get('empty')]
    for r in whole:
        for e in scad.echoes(r['result'], 'WALL'):
            if len(e) >= 2 and isinstance(e[1], (int, float)) and e[1] < thin.NOZZLE_MM - 1e-9:
                walls.setdefault((str(e[0]), e[1]), []).append(r['part'])
    for (name, mm), where in walls.items():
        log('THIN (under %.1f mm) %s%s %.2f mm (at the defaults: fix it if the design is meant to print, rules SCAD-16 and PRINT-4)'
            % (thin.NOZZLE_MM, '' if len(where) == len(whole) > 1 else ', '.join(where) + ': ', name, mm))
    # Thin spots measured on the mesh itself, so what no WALL echo names is found too, and the project
    # document can give measured sizes rather than the script's own claims.
    # Plain Python and slow on a dense mesh, so the parts are measured side by side, one process each.
    s_thin = time.time()
    todo = [r for r in whole if r['mesh'] and r['mesh']['triangles'] and r['result'].ok]
    if todo:
        with concurrent.futures.ProcessPoolExecutor(max_workers=max(1, min(a.jobs or os.cpu_count() or 1,
                                                                           len(todo)))) as ex:
            for r, res in zip(todo, ex.map(thin.measure, [r['stl'] for r in todo])):
                r['thin'] = res
                if thin.sampled(res):
                    log('thin check on %s: %s' % (r['part'], thin.sampled(res)))
                said = thin.text(res)
                if said:
                    log('THIN (measured, under %.2f mm) %s: %s (rule SCAD-16)' % (thin.LIMIT_MM, r['part'], said))
                said = thin.text(res, near=True)
                if said:
                    log('near the nozzle (measured, %.2f to %.2f mm) %s: %s; a slicer may print these thinner or '
                        'leave them out, a %.1f mm round rod lands here too (reported only, rule SCAD-16)'
                        % (thin.LIMIT_MM, thin.NOZZLE_MM, r['part'], said, thin.NOZZLE_MM))
    thin_s = time.time() - s_thin
    s += thin_s  # the time line shows the thin check on its own
    probs = scad_parts.problems(done)
    probs += scad_parts.overlap_problems(done, out, timeout=a.timeout * (4 if fine else 1), jobs=a.jobs)
    for p in probs:
        log('PROBLEM: ' + p)
        failed.append(p)
    slow = max(done, key=lambda r: r['result'].seconds)
    log('slowest part: %s%s, %.1f s' % (slow['part'], ' in %s' % slow['color'] if slow['color'] else '',
                                        slow['result'].seconds))
    # Print detail is slower by design and neither a Customize site nor the parameter test uses it.
    for r in (done if not fine else []):
        if r['color'] is None and r['result'].seconds > SLOW_PART_S:
            log('SLOW: part %s takes %.0f s; over %d s a Customize site may give up (one MakerWorld design timed out at about 16 s, rule SCAD-13)'
                % (r['part'], r['result'].seconds, SLOW_PART_S))
        elif r['color'] is None and r['result'].seconds > SLOW_TEST_S:
            log('SLOW FOR TESTS: part %s takes %.1f s, and the parameter test renders it once in each of its '
                'sets: dozens in check, %d more in night. Find what is slow before the test: BOSL2 functions that work on point lists '
                '(offset(), union(), offset_sweep()) run far slower than OpenSCAD\'s own offset() and hull() '
                '(rule SCAD-13)' % (r['part'], r['result'].seconds, scad_trials.NIGHT_RUNS))
    step('parts', s)
    times.append(('thin', thin_s))

    # 3. Each part where it sits in "all", for the pictures and the viewer.
    view, table = [], None
    if mode != 'stl' and not failed and scad_parts.has_joints(path, text):
        # The joint table (rule SCAD-34), for the viewer and the poses.
        s = time.time()
        table, probs = scad_parts.joints(path, defines, a.timeout, lay, text=text)
        for p in probs:
            log('PROBLEM: ' + p)
            failed.append(p)
        step('joints', s)
    if mode != 'stl' and not failed:
        s = time.time()
        view = scad_parts.export_view(path, view_aside, defines, a.timeout, a.jobs, lay, done, text=text)
        for t in view:
            if not t['result'].ok:
                log('PROBLEM: the "all" view of %s: %s' % (t['part'], t['result'].why()))
                failed.append('the "all" view of %s: %s' % (t['part'], t['result'].why()))
        fit_notes = []
        for p in scad_parts.part_overlaps(view, out, timeout=a.timeout, jobs=a.jobs, notes=fit_notes, lay=lay,
                                          text=text):
            log('PROBLEM: ' + p)
            failed.append(p)
        for n in fit_notes:
            log(n)
        step('view', s)
    # The hinge test (rule SCAD-34): each moving part rendered in its pose, against its mesh moved by the
    # table, each other part at the drivers' ends against its own mesh, and the parts at the drivers' ends
    # for clashes. Its clashes fail the round after view.json is written, so the viewer shows the design
    # that clashes.
    hinge_failed, scene = [], None
    if mode != 'stl' and not failed and table:
        s = time.time()
        hinges = scad_hinges.Test(path, view, table, out, defines, a.timeout, a.jobs, sweep=mode == 'hinges',
                                  pictures=not a.no_pictures, mode=mode, text=text).run()
        for p in hinges.rebuild:
            log('REBUILD: ' + p)
        for p in hinges.problems:
            log('PROBLEM: ' + p)
            hinge_failed.append(p)
        for n in hinges.summary():
            log(n)
        step('hinges', s)
    elif mode == 'hinges' and not failed:
        log('hinges: the design has no joints (rule SCAD-34), so there is nothing to sweep')
    if mode != 'stl' and not failed and a.no_pictures:
        log('pictures: not drawn (--no-pictures)')
    elif mode != 'stl' and not failed:
        s = time.time()
        pics = os.path.join(project, 'pictures')
        try:
            scene = scad_parts.picture_scene(view, os.path.join(out, 'scene.scad'))
            made = scad_pictures.shoot_all(scene, pics, VIEWS, None, (), prefix=stem, jobs=4 if a.jobs is None else a.jobs or os.cpu_count() or 4,
                                           timeout=a.timeout)
            log('pictures: %s' % ', '.join(os.path.relpath(m, project) for m, r in made if r.ok))
            for m, r in made:
                if not r.ok:
                    log('pictures: %s not drawn: %s' % (os.path.basename(m), r.why()))
        except (SystemExit, Exception) as e:
            # The pictures are for the person, not a check: the round still passes and says why.
            log('pictures: not drawn: %s' % e)
        step('pictures', s)
    params = favorites(path, defines, text)
    binary = 0
    if not failed and (mode != 'stl' or with_view):
        # Every view STL rendered and the overlap check passed: the view lands whole, then view.json
        # names it, then the snapshot.
        if with_view:
            binary = sum(mesh.to_binary(r['stl']) for r in done if os.path.exists(r['stl']))
            names = move_in(done, stl)
        if mode != 'stl':
            view_dir = os.path.join(stl, 'view')
            view_names = move_in([t for t in view if os.path.dirname(t['stl']) == view_aside], view_dir)
            if scene:
                scad_parts.picture_scene(view, scene)     # the scene loads the STLs where they are now
            view_json(project, stem.replace('_', ' '), view, lay, params, path, defines, table)
            # No path in the log: a full path holds the account name, and the folder gets shared.
            log('view.json: %d part%s for the viewer (from this folder: <kit>/viewer/serve.py .)'
                % (len(lay['parts']), '' if len(lay['parts']) == 1 else 's'))
            prune(view_dir, view_names)
        if with_view:
            prune(stl, names)
        snapshot()
        for d in (aside, view_aside):
            shutil.rmtree(d, ignore_errors=True)
    elif failed:
        behind(failed[0])
    failed += hinge_failed

    # 4. The parameter test.
    test = None
    if trials and not failed:
        s = time.time()
        test = scad_trials.Test(path, log, a.jobs, a.timeout, os.path.join(out, 'stop'), base=defines, text=text)
        try:
            test.run(trials['only'], trials['tests'], trials['runs'], trials['seed'], budget=trials['budget'])
        except SystemExit as e:
            failed.append(str(e))
        for f in test.failed:
            failed.append('trial ' + f)
        step('parameter test', s)
    elif trials:
        log('the round failed, so the parameter test did not run')

    # The part STLs in stl/ as binary, what slicers write and read, after a failed round too. The checks above
    # read OpenSCAD's ASCII output and also test it as binary (mesh.binary_breaks), so a part that passed
    # holds up here.
    if os.path.isdir(stl):
        n = binary + sum(mesh.to_binary(os.path.join(stl, f)) for f in sorted(os.listdir(stl)) if f.endswith('.stl'))
        log('stl/: %d part and color file%s as binary STL' % (n, '' if n == 1 else 's'))
    stopped = bool(test and test.stopped)
    if not failed and not stopped:
        keep(out, path, text)
    record(out, path, mode, defines, done, test, trials, failed, time.time() - t0, stopped, text)
    if mode == 'stl' and not failed:
        log('to build the .3mf print project: %s'
            % scad_parts.command_3mf(done, os.path.join(stl, stem + '.3mf'), '<their words>', lay)[0])
    if scad.CRASHES:
        log('OpenSCAD crashed %d time%s and passed on a retry (a crash of OpenSCAD itself, not the design; '
            'say so in the report, rule SCAD-11): %s' % (len(scad.CRASHES), '' if len(scad.CRASHES) == 1 else 's',
                                                   '; '.join(scad.CRASHES[:5])))
    # Notes from the viewer the agent hasn't taken: an agent that can't hear the viewer as it works
    # still learns of them here, at the end of each round.
    for line in (serve.round_report(project) if serve else ['viewer notes not checked: %s' % SERVE_ERROR]):
        log(line)
    log('time: %s, all %.0f s' % (', '.join('%s %.1f s' % t for t in times), time.time() - t0))
    for f in failed:
        log(('TRIAL FAILED: ' + f[6:]) if f.startswith('trial ') else 'CHECK FAILED: ' + f)
    log('CHECK FAILED' if failed else 'STOPPED' if stopped else 'DONE')
    log.close()
    sys.exit(1 if failed or stopped else 0)


OPEN_LOG = []   # the run's log once it is open, so an error anywhere still ends it with its last line
RUNNING = []    # out/running while this round runs: the viewer's Customizer waits for it to go when it has no out/shown.scad
RUN_WAIT = 30 * 60   # seconds a round waits for another round of the same design to end
FRESH = 5            # seconds an empty out/running counts as just made, not left behind


def alive(pid):
    if os.name == 'nt':            # os.kill(pid, 0) would end the process there
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)          # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        try:
            return bool(k.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259   # STILL_ACTIVE
        finally:
            k.CloseHandle(h)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def other_round(f):
    """The pid of the live round holding out/running, or None when the file is free or left behind
    (then it is removed)."""
    try:
        with open(f) as fh:
            text = fh.read().split()
        mtime = os.path.getmtime(f)
        age = time.time() - mtime
    except FileNotFoundError:
        return None
    try:
        pid = int(text[0])
    except (ValueError, IndexError):
        if age < FRESH:        # another round made it a moment ago and writes its pid next
            return -1
        pid = None
    if pid is not None and pid != os.getpid() and alive(pid):
        return pid
    # Two waiters can both find the same left-behind file. The first removes it and claims a new
    # one; the second must not remove that one, so it removes only the file it read.
    try:
        with open(f) as fh:
            still = fh.read().split() == text and os.path.getmtime(f) == mtime
        if still:
            os.remove(f)
    except FileNotFoundError:
        pass
    return None


def mark_running(out, wait=RUN_WAIT, every=1.0):
    """Claims out/running for this round. While another live round holds it, waits (up to wait
    seconds), so two rounds of one design never write the same files."""
    f = os.path.join(out, 'running')
    end = time.time() + wait
    told = False
    while True:
        try:
            fd = os.open(f, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            pid = other_round(f)
            if pid is None:
                continue
            if time.time() >= end:
                raise SystemExit('waited %d minutes for another round of this design (pid %d); try again when '
                                 'it ends' % (wait // 60, pid))
            if not told and pid > 0:
                print('waiting for the round already running (pid %d)' % pid, flush=True)
                told = True
            time.sleep(every)
            continue
        os.write(fd, ('%d\n' % os.getpid()).encode())
        os.close(fd)
        RUNNING.append(f)
        return f


def unmark_running():
    for f in RUNNING:
        try:
            with open(f) as fh:
                mine = fh.read().strip() == str(os.getpid())
            if mine:
                os.remove(f)
        except OSError:
            pass


class Killed(BaseException):
    """SIGTERM or SIGHUP: the round stops as for Ctrl-C, so out/running goes and the log ends."""


def killed(signum, _frame):
    raise Killed(signal.Signals(signum).name)


def end_log(e):
    """An error stopped the run after its log was opened: write the line the log always ends with."""
    log = OPEN_LOG[0]
    if log.f.closed:
        return
    if isinstance(e, KeyboardInterrupt):
        log('interrupted (Ctrl-C)')
        log('STOPPED')
    elif isinstance(e, Killed):
        log('stopped by %s' % e)
        log('STOPPED')
    else:
        why = e if isinstance(e, SystemExit) else '%s: %s' % (type(e).__name__, e)
        log('CHECK FAILED: %s' % why)
        log('CHECK FAILED')
        behind(why if isinstance(e, SystemExit) else 'the run crashed: %s' % why)
    log.close()


if __name__ == '__main__':
    # A tool's time limit or a closed terminal: without this, out/running stays, and a later process
    # given the same number would look like a round still running to the viewer's Customizer.
    for sig in ('SIGTERM', 'SIGHUP'):
        if hasattr(signal, sig):
            signal.signal(getattr(signal, sig), killed)
    try:
        main()
    except BaseException as e:
        if OPEN_LOG and not (isinstance(e, SystemExit) and e.code in (0, 1, None)):
            end_log(e)
        raise
    finally:
        unmark_running()
