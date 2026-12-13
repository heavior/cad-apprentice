"""The viewer's Customizer renders a Fusion design with this, one run per change (viewer/customize.py).

  fusion_preview.py PROJECT/scripts/fusion/NAME --params
      prints the parameters as the panel shows them (JSON), from PROJECT/stl/params.json: the build
      script writes it at every normal round (Builder.write_params) and collect copies it there.
  fusion_preview.py PROJECT/scripts/fusion/NAME OUTDIR --values '{"block_width": 50}'
      has the CadApprenticeRunner add-in run the script in preview mode: the values in place of the
      script's, in an unsaved preview tab, STLs only, nothing saved, the person's tab back in front.
      Writes OUTDIR/result.json: {"ok": true, "files": [{"stl", "part", "color"}], "seconds"}, with
      "slow": [steps over their time limit] when there were any, or {"ok": false, "error"}.
  fusion_preview.py PROJECT/scripts/fusion/NAME --close
      closes the script's preview tabs, unsaved: the values are back to the built ones.

A preview holds the design's run.lock, like an agent's run (fusion_outputs.py), and waits while
another run holds it or waits for it (run.waiting): the agent's round goes first. Stopped with
SIGTERM (a newer change came in), it takes its request back if Fusion hasn't started it; once
started, Fusion finishes it and the next preview waits for that.
While it runs, OUTDIR/stage says where it is, for the panel: "queued <time>" once the request is in
the runner's queue, "building <time>" once Fusion took it. The build's own log is OUTDIR/NAME.log.
"""
import json, os, random, re, signal, stat, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fusion_outputs as fo

MARK = 'PREVIEW_READY'
NOTE = 'cad_apprentice.preview('
MORE = 'More'
# Errors in the script's own code, which no value causes or fixes.
CODE_ERROR = re.compile(r'\b(SyntaxError|IndentationError|TabError|NameError|ImportError|ModuleNotFoundError)\b'
                        r'|the script never set')     # preview_check(): a value the script has no param() for
# Lines a run writes after the failure, while it cleans up: never the cause.
CLEANUP = re.compile(r'NOT GOING BACK|preview failed|marker to the end|could not put the marker|closed the test tab|went back')
UNSAVED = re.compile(r'tabs with unsaved changes: (.+?)\. Save or close')
EXCEPTION = re.compile(r'^[\w.]*(Error|Exception|TooSlow)\b')    # a traceback's last line
TOO_SLOW = re.compile(r'TooSlow: (.+?): over its time limit of ([\d.]+ s)')
WAIT = 10 * 60   # seconds; the request expires after this, so a late one never runs


def read(f):
    with open(f, encoding='utf-8') as h:
        return h.read()


def project_text(f):
    """A file of the project's, or '' when it's a link, a FIFO or another file that isn't plain. A
    project from elsewhere can ship one: a link reaches outside the project, and reading a FIFO (a
    file another program writes into as it's read) can wait forever. '' too when it can't be read:
    a link refused here gives the person the same message as a file without the words looked for."""
    try:
        fd = os.open(f, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))
        with open(fd, encoding='utf-8') as h:
            return h.read() if stat.S_ISREG(os.fstat(fd).st_mode) else ''
    except (OSError, ValueError):       # ValueError: not UTF-8
        return ''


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
        return {'params': [], 'short': 'Build it once in Fusion',
                'error': 'no stl/params.json yet: run one normal round of %s (fusion_outputs.py run, '
                         'then collect), and the panel fills in' % name}
    try:
        found = json.loads(project_text(f))['params']
    except (OSError, ValueError, KeyError, TypeError):
        return {'params': [], 'short': 'Build it again in Fusion',
                'error': 'stl/params.json is not readable; run a normal round of %s again' % name}
    out = []
    for p in found:
        fav = bool(p.get('favorite'))
        out.append({'name': p['name'], 'label': label(p['name']), 'help': p.get('help') or '',
                    'tab': 'Parameters' if fav else MORE, 'kind': 'number', 'value': whole(p['value']),
                    'low': whole(p.get('low')), 'high': whole(p.get('high')), 'step': whole(p.get('step')),
                    'options': None, 'maxlength': None, 'unit': {'deg': '°'}.get(p.get('unit') or '', p.get('unit') or ''), 'more': not fav,
                    'problem': None})
    # The favorites first, in the script's order: they are the model's controls.
    out.sort(key=lambda q: q['more'])
    return {'params': out}


def whole(v):
    return int(v) if isinstance(v, float) and v == int(v) else v


def entry_problem(target):
    # Why this script can't preview yet, as (what to do, in a few words; the detail), or None: its entry
    # file (both copies) and its code must know the mode.
    name = os.path.basename(os.path.abspath(target))
    mine = os.path.join(target, name + '.py')
    theirs = os.path.join(fo.SCRIPTS, name, name + '.py')
    if not os.path.isfile(mine):
        return ('Add the entry file', 'scripts/fusion/%s/ has no entry file %s.py: copy fusion/template/Entry.py there '
                '(fusion_outputs.py new makes both)' % (name, name))
    if MARK not in project_text(mine):
        return ('Update the entry file', 'scripts/fusion/%s/%s.py has no preview mode yet: bring it up to date from '
                'fusion/template/Entry.py, then copy it to %s' % (name, name, os.path.dirname(theirs)))
    if not os.path.isfile(theirs):
        return ('Copy the script into Fusion', "Fusion's Scripts folder has no %s yet: copy scripts/fusion/%s/%s.py and "
                '%s.manifest into %s' % (name, name, name, name, os.path.dirname(theirs)))
    if MARK not in read(theirs):
        return ("Update Fusion's copy", "Fusion's copy of %s.py is older than the project's: copy scripts/fusion/%s/%s.py "
                'to %s again' % (name, name, name, os.path.dirname(theirs)))
    code = [f for f in os.listdir(target) if f.endswith('.py') and f != name + '.py']
    if not any(NOTE in project_text(os.path.join(target, f)) for f in code):
        return ('Add a preview mode', 'the build script never calls cad_apprentice.preview(): add the preview mode '
                'as fusion/template/build.py has it')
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


def stage(outdir, what):
    # OUTDIR/stage: what the panel shows while the preview runs (viewer/customize.py, status).
    if outdir:
        path = os.path.join(outdir, 'stage')
        with open(path + '.tmp', 'w') as f:
            f.write('%s %.1f' % (what, time.time()))
        os.replace(path + '.tmp', path)


def wait_for(result, give_up, queued=None, outdir=None):
    # None at give_up. A request the runner took and dropped with no result under its id (it refuses an
    # id it can't use as a folder name, and answers as bad-request) is refused here at once, not after
    # the full wait: the runner writes the result before it lets go of the request (runner/handle.py).
    active = os.path.join(fo.RUN, 'active', os.path.basename(queued)) if queued else None
    gone, taken = None, False
    while not os.path.exists(result):
        if time.time() > give_up:
            return None
        if active and not taken and os.path.exists(active):
            taken = True
            stage(outdir, 'building')
        if active and not os.path.exists(queued) and not os.path.exists(active):
            gone = gone or time.time()
            if time.time() - gone > 2:
                return {'status': 'refused', 'error': "the runner took the request and gave no answer under its id "
                        "(%s): see runner.log in %s" % (os.path.basename(queued)[:-5], fo.RUN)}
        else:
            gone = None
        time.sleep(0.3)
    return json.loads(read(result))


def ask(d, rid, args, give_up, outdir=None):
    # Queues the request and waits for the runner's result. Returns the result, or raises Stop.
    queued = os.path.join(fo.RUN, 'requests', rid + '.json')
    result = os.path.join(fo.RUN, 'results', rid + '.json')
    req = {'id': rid, 'file': 'tools/run_design.py', 'args': args, 'no_resume': True, 'expires': time.time() + WAIT,
           # The preview tab stays open between changes (closed by --close), so the runner must not close it.
           'keep_tabs': True}
    os.makedirs(os.path.dirname(queued), exist_ok=True)
    with open(queued[:-5] + '.tmp', 'w') as f:
        json.dump(req, f)
    os.replace(queued[:-5] + '.tmp', queued)
    stage(outdir, 'queued')
    try:
        return wait_for(result, give_up, queued, outdir)
    except Stop:
        try:
            os.remove(queued)           # never started: taken back
        except FileNotFoundError:
            # Fusion took it already and can't stop a build halfway: let it finish while this
            # still holds run.lock, so nothing else starts in the preview tab meanwhile (D11).
            # A fresh deadline: the panel's own give-up may have been what stopped it, and the
            # build still needs its time to finish.
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            wait_for(result, time.time() + WAIT, queued)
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
        return {'ok': False, 'short': why[0], 'error': why[1]}
    if not fo.fusion_up():
        return {'ok': False, 'short': 'Open Fusion', 'you': True,
                'error': 'Fusion is not open. Open it (the CadApprenticeRunner add-in starts with it), then change a value again.'}
    d = os.path.join(fo.SCRIPTS, name)
    rid = '%s%s-%s-%04x' % (fo.PREVIEW, name, time.strftime('%Y%m%d-%H%M%S'), random.getrandbits(16))
    stage(outdir, 'waiting')            # for run.lock: the last preview or the agent's own build
    held = hold(d, rid)
    try:
        r = ask(d, rid, {'name': name, 'mode': 'preview', 'out': os.path.abspath(outdir), 'values': values},
                time.time() + WAIT, outdir)
    finally:
        os.remove(held)
    if r is None:
        return {'ok': False, 'short': 'Start the runner add-in', 'error': 'Fusion did not take the preview in %d minutes. Is the CadApprenticeRunner add-in '
                                      'running? (Utilities > Add-Ins in Fusion)' % (WAIT // 60)}
    unsaved = UNSAVED.search(str(r.get('error') or '')) if r.get('status') == 'refused' else None
    if unsaved:
        # The runner never runs while one of the person's tabs has unsaved changes (a crash would lose
        # them): the person saves or closes it.
        return {'ok': False, 'short': 'Save or close your Fusion tab', 'you': True,
                'error': 'Save or close your Fusion tab %s, then change a value again: Fusion runs nothing while a tab has unsaved changes.' % unsaved.group(1)}
    if r.get('status') == 'refused':
        return {'ok': False, 'short': 'Fusion refused the run', 'error': 'Fusion did not run it: ' + str(r.get('error') or 'refused')}
    if r.get('status') == 'expired':
        return {'ok': False, 'short': 'Fusion is busy: try again', 'you': True,
                'error': 'Fusion was busy for over %d minutes, so the preview never started' % (WAIT // 60)}
    if r.get('status') != 'done':
        err = (str(r.get('error') or '').strip().splitlines() or ['the runner says ' + str(r.get('status'))])[-1]
        return {'ok': False, 'short': 'Script crashed in Fusion', 'error': 'the run failed in Fusion: ' + err}
    log = os.path.join(outdir, name + '.log')
    lines = project_text(log).splitlines() if os.path.exists(log) else []
    plain = [l.split(' ', 1)[1] if l[:2].isdigit() and ' ' in l else l for l in lines]
    if not any(l.strip() == 'DONE' for l in plain[-5:]):
        # The cause is the STOPPED line's own reason ("STOPPED: these values break the model: ..."),
        # or, when it says to look above, the error just before it. After it a real run still writes
        # its cleanup (the marker move, "NOT GOING BACK", "preview failed: its tab closed"), which
        # says nothing.
        stop = max((i for i, l in enumerate(plain) if l.startswith('STOPPED')), default=None)
        own = plain[stop][len('STOPPED'):].strip(' :') if stop is not None else ''
        broken = next((l for l in plain if l.startswith('BROKEN: ')), None)
        if own and 'see the error above' not in own and 'did not come back' not in own:
            last = own
        elif broken and stop is None:
            last = broken             # finish() found broken steps; no STOPPED follows it
        else:
            keep = lambda l: l.strip() and not l.startswith(' ') and not CLEANUP.search(l)
            bad = [l.strip() for l in plain[:stop] if keep(l)] or [l.strip() for l in plain if keep(l)]
            last = next((l for l in reversed(bad) if EXCEPTION.match(l)),
                        next((l for l in reversed(bad) if 'Error' in l or 'Exception' in l), bad[-1] if bad else 'no log'))
        if CODE_ERROR.search(last):
            # The script itself is broken: no value fixes it, so it is the agent's.
            return {'ok': False, 'short': 'Build script is broken', 'error': 'the build script has an error: ' + last}
        # Previews skip the time limits (they log SLOW: instead), so this is a guard for a slow()
        # stretch or an older library that still raises TooSlow.
        slow = TOO_SLOW.search(last)
        if slow:
            # A step over its time limit (fusion/rules.md § Speed): the agent speeds it up or gives it
            # more time. Other values may pass, but the person can't fix the step.
            return {'ok': False, 'short': 'A step is too slow in Fusion',
                    'error': 'Fusion stopped the build: the step "%s" took longer than its limit of %s with these values. '
                             'Your agent can make it faster or give it more time (fusion/rules.md § Speed).' % (slow.group(1), slow.group(2))}
        return {'ok': False, 'short': 'These values break the build', 'you': True, 'error': 'the build failed with these values: ' + last}
    if not any(l.startswith('PREVIEW applied:') for l in plain):
        return {'ok': False, 'short': 'Script ignored the values', 'error': 'the build script ran without the values: it never called cad_apprentice.preview_check()'}
    stls = sorted(f for f in os.listdir(outdir) if f.lower().endswith('.stl'))
    if not stls:
        return {'ok': False, 'short': 'Build wrote no STLs', 'error': 'the build wrote no STL files: its preview mode must call stls()'}
    files = [{'stl': os.path.abspath(os.path.join(outdir, f)), 'part': f[:-4], 'color': None} for f in stls]
    out = {'ok': True, 'files': files, 'seconds': round(time.time() - t0, 1)}
    # Steps over their time limit: a preview goes on past them (fusion/rules.md § Speed), and the panel
    # passes them to the agent.
    slow = [l[len('SLOW: '):].strip() for l in plain if l.startswith('SLOW: ')]
    if slow:
        out['slow'] = slow
    return out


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
