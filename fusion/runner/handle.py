# Runs one request from run/requests/. Read from the kit on every request, so a fix here needs no
# Fusion restart. A request is JSON: {"id": ..., "file": <a .py, relative to the kit's fusion/ folder, or a full path>, "func": "main",
# "args": {...}}. The file is run fresh, with cad_apprentice and the test modules (upsert_*) reloaded,
# and func(args) gives the result. The result goes to run/results/<id>.json, with the time and the
# open tabs before and after. A result with "status" "pass" or "fail" sets the request's status; any
# other result that returns is "done". An id used before has its old files cleared first, so a rerun
# never reads the last run's files as its own. A request left in run/active/ was cut off by a crash: it runs again with
# args['resume'] set and its crash count up by one, unless it says "no_resume": true, and at most
# twice. A request past its "expires" time (seconds since 1970) is refused, not run. A file that isn't
# JSON goes to run/bad/. Any error in this file is written as the request's result, so nothing is
# picked up again and again (once, 109 times in 3 minutes). An id names a folder in run/results/ that is
# cleared, so only a plain name is taken: letters, digits, '.', '-' and '_'.
# Every tab a run opens (app.documents.add) and never saves is closed, unsaved, when the run ends, pass
# or fail: its log, pictures and STLs are on disk, and test tabs left open pile up until Fusion runs
# out of memory. A request with "keep_tabs": true keeps them (a preview that is built again in the
# same tab). Its result lists them in "closed_tabs".
# Nothing runs while a tab has unsaved changes, with two exceptions. A tab a run opened and left
# unsaved (kept, or one that could not be closed) is marked with that run's id and
# doesn't stop the next run, as long as it has never been saved. And a request can name, in
# "unsaved_ok" (a list), unsaved tabs the person has said may be lost.
import json, os, re, shutil, sys, time, traceback
import adsk.core, adsk.fusion

KIT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
LIB = os.path.join(KIT, 'lib')
TESTS = os.path.join(KIT, 'tests')
ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,99}')


LEFT_BY = ('cad_apprentice', 'left by run')


def left_by(d):
    # The id of the run that left this tab open and unsaved, or None.
    try:
        des = adsk.fusion.Design.cast(d.products.itemByProductType('DesignProductType'))
        a = des.attributes.itemByName(*LEFT_BY) if des else None
        return a.value if a else None
    except:
        return None


def plain(rid):
    return isinstance(rid, str) and bool(ID.fullmatch(rid)) and '..' not in rid


def tabs(app):
    out = []
    for i in range(app.documents.count):
        d = app.documents.item(i)
        # A tab whose first save is still uploading, or failed, has no file Fusion can name yet.
        try:
            fid = d.dataFile.id if d.dataFile else None
        except RuntimeError as err:
            fid = 'unknown: %s' % err
        out.append({'name': d.name, 'file': fid, 'modified': d.isModified, 'saved': d.isSaved, 'left_by': left_by(d)})
    return out


def docs(app):
    return [app.documents.item(i) for i in range(app.documents.count)]


def opened_before(d, before):
    # Fusion's objects compare by what they stand for, not by the Python wrapper.
    for x in before:
        try:
            if d == x:
                return True
        except:
            pass
    return False


def mark_left(app, rid, ok, before):
    # Marks the unsaved tabs this run opened, so they don't stop the next run. Not a tab open before
    # the run, and not one the person opened while it ran. Only a tab never saved: changes a run left
    # in a saved design still stop the next run.
    out = []
    for d in docs(app):
        if d.isModified and not d.isSaved and d.name not in ok and not left_by(d) and not opened_before(d, before):
            des = adsk.fusion.Design.cast(d.products.itemByProductType('DesignProductType'))
            if des:
                des.attributes.add(LEFT_BY[0], LEFT_BY[1], rid)
                out.append(d.name)
    return out


class Opened:
    # Notes every tab the run makes, while it runs. Only tabs made through the API: the person may open
    # one of their own meanwhile (a run lets Fusion catch up now and then), and that one is theirs.
    def __init__(self):
        self.tabs = []

    def __enter__(self):
        self.real = real = adsk.core.Documents.add

        def add(docs, *a, **k):
            d = real(docs, *a, **k)
            self.tabs.append(d)
            return d
        adsk.core.Documents.add = add
        return self

    def __exit__(self, *_):
        adsk.core.Documents.add = self.real


def never_saved(d):
    try:
        return not d.isSaved and d.dataFile is None
    except RuntimeError:
        return False  # a first save still uploading: saved


def close_opened(tabs):
    # Closes, unsaved, the tabs the run made that are still open and were never saved. A tab the run
    # saved is a design now, and stays. Returns (closed, errors).
    closed, errors = [], []
    for d in tabs:
        try:
            if not d.isValid or not never_saved(d):
                continue
            name = d.name
            d.close(False)
            closed.append(name)
        except:
            errors.append(traceback.format_exc())
    return closed, errors


def write(path, data):
    # Written whole, then renamed, so a reader never sees half a file.
    with open(path + '.tmp', 'w') as f:
        json.dump(data, f, indent=1, default=str)
    os.replace(path + '.tmp', path)


def finish(name, rid, req, status, error, active, results):
    write(os.path.join(results, rid + '.json'), {'id': rid, 'request': req, 'status': status, 'error': error})
    os.remove(os.path.join(active, name))
    note('%s: %s' % (rid, status))


def handle(app):
    requests, active, results = (os.path.join(RUN, d) for d in ('requests', 'active', 'results'))
    for d in (active, results):
        os.makedirs(d, exist_ok=True)
    left = sorted(n for n in os.listdir(active) if n.endswith('.json'))
    if left:
        name = left[0]
    else:
        waiting = sorted(n for n in os.listdir(requests) if n.endswith('.json'))
        if not waiting:
            return
        name = waiting[0]
        os.replace(os.path.join(requests, name), os.path.join(active, name))
    rid, req = name[:-len('.json')], None
    if not plain(rid):
        rid = 'bad-request'
    try:
        req = json.load(open(os.path.join(active, name)))
        if not plain(req.get('id', rid)):
            return finish(name, rid, req, 'refused', 'the id must be a plain name: letters, digits, ".", "-" and "_"',
                          active, results)
        rid = req.get('id', rid)
        if left:
            if req.get('no_resume'):
                # A design run cut off by a quit is reported, not run again: the person may have quit Fusion
                # to stop it (once, a stuck bridge run restarted by itself when Fusion came back).
                return finish(name, rid, req, 'cut off', 'Fusion quit or crashed during the run', active, results)
            if req.get('crashes', 0) >= 2:
                return finish(name, rid, req, 'crashed twice', 'cut off twice; not run again', active, results)
            req['crashes'] = req.get('crashes', 0) + 1
            req.setdefault('args', {})['resume'] = True
            write(os.path.join(active, name), req)
            note('picking up %s after a crash (%d)' % (name, req['crashes']))
        elif req.get('expires') and time.time() > req['expires']:
            return finish(name, rid, req, 'expired', 'nobody was waiting for it any more', active, results)
        run(app, name, rid, req, active, results, resumed=bool(left))
    except:
        err = traceback.format_exc()
        try:
            if req is None:
                os.makedirs(os.path.join(RUN, 'bad'), exist_ok=True)
                os.replace(os.path.join(active, name), os.path.join(RUN, 'bad', name))
                write(os.path.join(results, rid + '.json'), {'id': rid, 'status': 'unreadable', 'error': err})
                note('%s is unreadable, moved to bad/:\n%s' % (name, err))
            elif os.path.exists(os.path.join(active, name)):
                finish(name, rid, req, 'runner error', err, active, results)
        except:
            # Even the error can't be written: move the request out of active/, or it would block the queue.
            os.makedirs(os.path.join(RUN, 'bad'), exist_ok=True)
            if os.path.exists(os.path.join(active, name)):
                os.replace(os.path.join(active, name), os.path.join(RUN, 'bad', name))
            note('%s moved to bad/ after an error the runner could not write:\n%s' % (name, err))


def run(app, name, rid, req, active, results, resumed=False):
    note('running %s' % rid)
    result = {'id': rid, 'request': req, 'started': time.strftime('%Y-%m-%d %H:%M:%S'), 'tabs_before': tabs(app)}
    t0 = time.time()
    opened = Opened()
    # A crash or forced quit loses every unsaved tab, so nothing runs while one of the person's has changes.
    before = docs(app)
    ok = req.get('unsaved_ok') or []
    good = isinstance(ok, list) and all(isinstance(x, str) for x in ok)
    # A tab a run left counts only while it has never been saved: once saved, it is the person's.
    unsaved = [t['name'] for t in result['tabs_before']
               if t['modified'] and not (t['left_by'] and not t['saved']) and t['name'] not in ok] if good else []
    if not good:
        result['status'] = 'refused'
        result['error'] = '"unsaved_ok" must be a list of tab names, not %r' % (ok,)
    elif unsaved:
        result['status'] = 'refused'
        result['error'] = ('tabs with unsaved changes: %s. Save or close them, or once the person says they may be lost, '
                           'name them in the request\'s "unsaved_ok"' % ', '.join(unsaved))
    else:
        try:
            if LIB not in sys.path:
                sys.path.insert(0, LIB)
            if TESTS not in sys.path:
                sys.path.insert(0, TESTS)
            # cad_apprentice's submodules too, or an edited helpers.py isn't picked up.
            for m in [m for m in sys.modules if m == 'cad_apprentice' or m.startswith('cad_apprentice.') or m.startswith('upsert_')]:
                del sys.modules[m]
            path = os.path.join(KIT, req['file'])
            out = os.path.join(results, rid)
            if os.path.isdir(out) and not resumed:
                # A run picked up after a crash keeps its files: the suite skips the scenarios it finished.
                old = sum(len(f) for _, _, f in os.walk(out))
                shutil.rmtree(out)
                result['cleared'] = '%d files from an earlier run with this id' % old
            os.makedirs(out, exist_ok=True)
            scope = {'__name__': 'upsert_request_' + rid, '__file__': path, 'OUT_DIR': out, 'REQUEST': req}
            with opened:
                exec(compile(open(path, encoding='utf-8').read(), path, 'exec'), scope)
                result['result'] = scope[req.get('func', 'main')](req.get('args', {}))
            got = result['result'].get('status') if isinstance(result['result'], dict) else None
            result['status'] = got if got in ('pass', 'fail') else 'done'
        except:
            result['status'] = 'error'
            result['error'] = traceback.format_exc()
    # A script that never closed its log leaves the library's timers on every Fusion call; take them off.
    if 'cad_apprentice' in sys.modules:
        try:
            sys.modules['cad_apprentice'].wrap_fusion(False)
        except:
            result['unwrap_error'] = traceback.format_exc()
    result['seconds'] = round(time.time() - t0, 1)
    if result['status'] != 'refused' and req.get('keep_tabs') is not True:
        result['closed_tabs'], errors = close_opened(opened.tabs)
        if errors:
            result['close_errors'] = errors
    if result['status'] != 'refused':
        try:
            result['left_open'] = mark_left(app, rid, ok, before)
        except:
            result['left_open'] = traceback.format_exc()
    try:
        result['tabs_after'] = tabs(app)
    except:
        result['tabs_after'] = traceback.format_exc()
    write(os.path.join(results, rid + '.json'), result)
    os.remove(os.path.join(active, name))
    note('finished %s: %s in %.0f s' % (rid, result['status'], result['seconds']))
