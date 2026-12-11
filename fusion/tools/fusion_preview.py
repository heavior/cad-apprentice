"""The viewer's Customizer renders a Fusion design with this, one run per change (viewer/customize.py).

  fusion_preview.py PROJECT/scripts/fusion/NAME --params
      prints the parameters as the panel shows them (JSON), from PROJECT/stl/params.json: the build
      script writes it at every normal round (Builder.write_params) and collect copies it there.
  fusion_preview.py PROJECT/scripts/fusion/NAME OUTDIR --values '{"block_width": 50}'
      has the CadApprenticeRunner add-in run the script in preview mode: the values in place of the
      script's, in an unsaved preview tab, STLs only, nothing saved, the person's tab back in front.
      Writes OUTDIR/result.json: {"ok": true, "files": [{"stl", "part", "color"}], "seconds"} or
      {"ok": false, "error"}.
  fusion_preview.py PROJECT/scripts/fusion/NAME --close
      closes the script's preview tabs, unsaved: the values are back to the built ones.

A preview holds the design's run.lock, like an agent's run (fusion_outputs.py), and waits while
another run holds it or waits for it (run.waiting): the agent's round goes first. Stopped with
SIGTERM (a newer change came in), it takes its request back if Fusion hasn't started it; once
started, Fusion finishes it and the next preview waits for that.
"""
import json, os, random, signal, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fusion_outputs as fo

MARK = 'PREVIEW_READY'
NOTE = 'cad_apprentice.preview('
MORE = 'More'
WAIT = 10 * 60   # seconds; the request expires after this, so a late one never runs


def read(f):
    with open(f, encoding='utf-8') as h:
        return h.read()


def label(name):
    words = name.replace('_', ' ').strip()
    return words[:1].upper() + words[1:]


def project_of(target):
    # PROJECT/scripts/fusion/NAME -> PROJECT
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(target))))


def params(target):
    name = os.path.basename(os.path.abspath(target))
    f = os.path.join(project_of(target), 'stl', 'params.json')
    if not os.path.isfile(f):
        return {'params': [], 'error': 'no stl/params.json yet: run one normal round of %s (fusion_outputs.py run, '
                                       'then collect), and the panel fills in' % name}
    try:
        found = json.loads(read(f))['params']
    except (OSError, ValueError, KeyError, TypeError):
        return {'params': [], 'error': 'stl/params.json is not readable; run a normal round of %s again' % name}
    out = []
    for p in found:
        fav = bool(p.get('favorite'))
        out.append({'name': p['name'], 'label': label(p['name']), 'help': p.get('help') or '',
                    'tab': 'Parameters' if fav else MORE, 'kind': 'number', 'value': whole(p['value']),
                    'low': whole(p.get('low')), 'high': whole(p.get('high')), 'step': whole(p.get('step')),
                    'options': None, 'maxlength': None, 'unit': p.get('unit') or '', 'more': not fav,
                    'problem': None})
    # The favorites first, in the script's order: they are the model's controls.
    out.sort(key=lambda q: q['more'])
    return {'params': out}


def whole(v):
    return int(v) if isinstance(v, float) and v == int(v) else v


def entry_problem(target):
    # Why this script can't preview yet, or None: its entry file (both copies) and its code must know the mode.
    name = os.path.basename(os.path.abspath(target))
    mine = os.path.join(target, name + '.py')
    theirs = os.path.join(fo.SCRIPTS, name, name + '.py')
    for f, where in ((mine, 'scripts/fusion/%s/%s.py' % (name, name)), (theirs, "Fusion's Scripts folder (%s)" % theirs)):
        if not os.path.isfile(f):
            return 'no entry file %s in %s' % (name + '.py', where)
        if MARK not in read(f):
            return ('the entry file in %s has no preview mode yet: bring it up to date from fusion/template/Entry.py '
                    'and copy it to Fusion\'s Scripts folder (viewer/README.md, Customize)' % where)
    code = [f for f in os.listdir(target) if f.endswith('.py') and f != name + '.py']
    if not any(NOTE in read(os.path.join(target, f)) for f in code):
        return 'the build script has no preview mode: it never calls cad_apprentice.preview() (fusion/template/build.py shows how)'
    return None


def answer(outdir, r):
    path = os.path.join(outdir, 'result.json')
    with open(path + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(r, f)
    os.replace(path + '.tmp', path)


class Stop(Exception):
    pass


def stop(*_):
    raise Stop()


def hold(d, rid, until=None):
    # run.lock, waiting while another run holds it or waits for it. Returns its path, or None at `until`.
    waiting = os.path.join(d, 'run.waiting')
    while True:
        if not fo.holder(waiting):
            path, other = fo.take(d, rid)
            if path:
                return path
        if until is not None and time.time() > until:
            return None
        time.sleep(0.5)


def wait_for(result, give_up):
    while not os.path.exists(result):
        if time.time() > give_up:
            return None
        time.sleep(0.3)
    return json.loads(read(result))


def ask(d, rid, args, give_up):
    # Queues the request and waits for the runner's result. Returns the result, or raises Stop.
    queued = os.path.join(fo.RUN, 'requests', rid + '.json')
    result = os.path.join(fo.RUN, 'results', rid + '.json')
    req = {'id': rid, 'file': 'tools/run_design.py', 'args': args, 'no_resume': True, 'expires': time.time() + WAIT}
    os.makedirs(os.path.dirname(queued), exist_ok=True)
    with open(queued[:-5] + '.tmp', 'w') as f:
        json.dump(req, f)
    os.replace(queued[:-5] + '.tmp', queued)
    try:
        return wait_for(result, give_up)
    except Stop:
        try:
            os.remove(queued)           # never started: taken back
        except FileNotFoundError:
            # Fusion took it already and can't stop a build halfway: let it finish while this
            # still holds run.lock, so nothing else starts in the preview tab meanwhile (D11).
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            wait_for(result, give_up)
        raise
    finally:
        try:
            os.remove(queued)
        except FileNotFoundError:
            pass


def render(target, outdir, values):
    t0 = time.time()
    name = os.path.basename(os.path.abspath(target))
    why = entry_problem(target)
    if why:
        return {'ok': False, 'error': why}
    if not fo.fusion_up():
        return {'ok': False, 'error': 'Fusion is not open. Open it (the CadApprenticeRunner add-in starts with it), then change a value again.'}
    d = os.path.join(fo.SCRIPTS, name)
    rid = '%s%s-%s-%04x' % (fo.PREVIEW, name, time.strftime('%Y%m%d-%H%M%S'), random.getrandbits(16))
    held = hold(d, rid)
    try:
        r = ask(d, rid, {'name': name, 'mode': 'preview', 'out': os.path.abspath(outdir), 'values': values},
                time.time() + WAIT)
    finally:
        os.remove(held)
    if r is None:
        return {'ok': False, 'error': 'Fusion did not take the preview in %d minutes. Is the CadApprenticeRunner add-in '
                                      'running? (Utilities > Add-Ins in Fusion)' % (WAIT // 60)}
    if r.get('status') == 'refused':
        return {'ok': False, 'error': 'Fusion did not run it: ' + str(r.get('error') or 'refused')}
    if r.get('status') == 'expired':
        return {'ok': False, 'error': 'Fusion was busy for over %d minutes, so the preview never started' % (WAIT // 60)}
    if r.get('status') != 'done':
        err = (str(r.get('error') or '').strip().splitlines() or ['the runner says ' + str(r.get('status'))])[-1]
        return {'ok': False, 'error': 'the run failed in Fusion: ' + err}
    log = os.path.join(outdir, name + '.log')
    lines = read(log).splitlines() if os.path.exists(log) else []
    plain = [l.split(' ', 1)[1] if l[:2].isdigit() and ' ' in l else l for l in lines]
    if not any(l.strip() == 'DONE' for l in plain[-5:]):
        bad = [l.strip() for l in plain if l.strip() and not l.startswith(' ')]
        last = next((l for l in reversed(bad) if 'Error' in l or 'Exception' in l), bad[-1] if bad else 'no log')
        return {'ok': False, 'error': 'the build failed with these values: ' + last}
    if not any(l.startswith('PREVIEW applied:') for l in plain):
        return {'ok': False, 'error': 'the build script ran without the values: it never called cad_apprentice.preview_check()'}
    stls = sorted(f for f in os.listdir(outdir) if f.lower().endswith('.stl'))
    if not stls:
        return {'ok': False, 'error': 'the build wrote no STL files'}
    files = [{'stl': os.path.abspath(os.path.join(outdir, f)), 'part': f[:-4], 'color': None} for f in stls]
    return {'ok': True, 'files': files, 'seconds': round(time.time() - t0, 1)}


def close(target):
    name = os.path.basename(os.path.abspath(target))
    if entry_problem(target) or not fo.fusion_up():
        return
    d = os.path.join(fo.SCRIPTS, name)
    rid = '%sclose-%s-%04x' % (fo.PREVIEW, name, random.getrandbits(16))
    held = hold(d, rid, time.time() + 60)
    if not held:
        return                          # another run kept Fusion busy: the tab stays for now
    try:
        ask(d, rid, {'name': name, 'mode': 'preview_close'}, time.time() + 60)
    finally:
        os.remove(held)


def main(argv):
    if len(argv) == 3 and argv[2] == '--params':
        print(json.dumps(params(argv[1])))
        return 0
    signal.signal(signal.SIGTERM, stop)
    if len(argv) == 3 and argv[2] == '--close':
        try:
            close(argv[1])
        except Stop:
            return 143
        return 0
    if len(argv) != 5 or argv[3] != '--values':
        raise SystemExit(__doc__)
    target, outdir = argv[1], argv[2]
    values = json.loads(argv[4])
    os.makedirs(outdir, exist_ok=True)
    try:
        r = render(target, outdir, values)
    except Stop:
        return 143
    answer(outdir, r)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
