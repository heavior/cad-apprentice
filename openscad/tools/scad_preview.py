"""The viewer's Customizer renders an OpenSCAD design with this, one run per change (viewer/customize.py).

  scad_preview.py design.scad --params            prints the parameters as the panel shows them (JSON)
  scad_preview.py design.scad OUTDIR --values '{"width": 40}'
      renders every part where it sits in the "all" view, one STL per color, the same files and
      names as the view STLs a round writes (scad_run.py), into OUTDIR, and writes OUTDIR/result.json:
      {"ok": true, "files": [{"stl", "part", "color"}], "seconds"} or {"ok": false, "short", "error",
      "you"}: short is the few words the panel shows, you is true when other values may fix it.
  Either one with --from FILE at the end reads the design's text from FILE (a copy of out/shown.scad,
  the design as the parts on screen were built from it) and renders it through stdin from the
  design's folder, so its includes and imports resolve as the design's own.

Stopped with SIGTERM (a newer change came in), it kills its OpenSCAD runs at once and exits.
The values go in with -D only (rule SCAD-30). It checks nothing about them: the viewer does.
"""
import json, os, re, signal, sys, threading, time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scad, scad_params, scad_parts

TIMEOUT = 120      # seconds one part may take; a live preview that takes longer is not live
# Half the cores, so the agent's own round, run at the same time, isn't starved.
JOBS = max(1, (os.cpu_count() or 2) // 2)
MORE = 'More'
PARSE = re.compile(r'Parser error|syntax error', re.I)
# Words a caption names a unit with, and how the panel shows it. A file has no unit field, so the
# caption is all there is: "(mm)", "(mm; capped at …)", "in degrees", "Wall, mm".
UNITS = {'mm': 'mm', 'millimeter': 'mm', 'millimeters': 'mm', 'millimetre': 'mm', 'millimetres': 'mm',
         'cm': 'cm', 'deg': '°', 'degree': '°', 'degrees': '°', '°': '°', '%': '%', 'percent': '%'}
_U = '|'.join(sorted(map(re.escape, UNITS), key=len, reverse=True))
_SAYS = [re.compile(r'\(\s*(%s)\s*(?=[;,)])' % _U, re.I),             # (mm) or (mm; …)
         re.compile(r'(?<![\w-])in (%s)(?![\w-])' % _U, re.I),           # in mm
         re.compile(r'[,:]\s*(%s)\s*$' % _U, re.I)]                      # Wall, mm
_BARE = re.compile(r'\s*\(\s*(%s)\s*\)\s*$' % _U, re.I)


def unit_of(caption):
    """The unit a caption names ('' when it names none, never a guess), and the caption without a
    "(mm)" at its end, since the unit then shows beside the box."""
    c = caption or ''
    for pat in _SAYS:
        m = pat.search(c)
        if m:
            return UNITS[m.group(1).lower()], _BARE.sub('', c)
    return '', c


def label(name):
    # road_width -> Road width, as MakerWorld shows a name.
    words = name.replace('_', ' ').strip()
    return words[:1].upper() + words[1:]


def params(path, text=None):
    """The Customizer's parameters (the visible tabs, as OpenSCAD reads them), then the hidden values
    with a range, in a last tab that starts folded. Each: name, label, help, tab, kind (number,
    choice, bool, text, vector, color, font), value, low, high, step, options [{value, label}],
    maxlength, unit, more (true for the hidden ones), problem; switch for a [yes, no] choice."""
    out = []
    own = str(Path(path).resolve())
    # A scene that includes the part (a fit check) shows the part's parameters too.
    for p in (scad_params.read_all(path) if text is None else scad_params.read_all(path, text=text)):
        f = (scad_params.customizer(p['file']) if text is None or p['file'] != own
             else scad_params.customizer(p['file'], text)).get(p['name'])
        q = dict(name=p['name'], label=label(p['name']), help=p['caption'] or '', tab=p['tab'] or 'Parameters',
                 kind='number', value=p['value'], low=p['low'], high=p['high'], step=p['step'], options=None,
                 maxlength=None, unit='', more=False, problem=p['problem'])
        try:
            src = scad_params.literal(p['expr'])
        except ValueError:
            src = None
        if f:
            mark = (p['comment'] or '').strip().lower()
            if 'options' in f:
                q['kind'] = 'choice'
                q['options'] = [{'value': whole(o['value'], src), 'label': str(o['name'])} for o in f['options']]
                # Rule SCAD-28's on or off, [yes, no]: the panel shows it as a switch and sends the words.
                if sorted(str(o['value']).lower() for o in f['options']) == ['no', 'yes']:
                    q['switch'] = True
            elif f['type'] == 'boolean':
                q['kind'] = 'bool'
            elif f['type'] == 'string':
                q['kind'] = {'color': 'color', 'font': 'font'}.get(mark, 'text')
                q['maxlength'] = f.get('maxLength')
            elif isinstance(f.get('initial'), list):
                q['kind'] = 'vector'
                q['low'], q['high'] = f.get('min'), f.get('max')
                q['step'] = f.get('step')
            else:
                q['step'] = f.get('step', q['step'])
            q['value'] = whole(f.get('initial'), src)
        elif p['problem'] and (p['tab'] or '').lower() != 'hidden':
            # In a visible tab, left out by OpenSCAD: the row shows why, with no control; the panel
            # never sends it (customize.py keeps it out of the values).
            q['kind'], q['value'] = 'problem', None
        elif p['low'] is not None and scad_params.numeric(p):
            q['tab'], q['more'] = MORE, True
            q['value'] = whole(p['value'], src)
            # A hidden value's own words follow its range on the same line ("range 0.2:0.1:1  the wall
            # each side"); the comment block above it is often a note about the design, not a caption.
            m = scad_params.RANGE.search(p['comment'] or '')
            own = (p['comment'] or '')[m.end():].strip(' -:;,') if m else ''
            if own:
                q['help'] = own
        else:
            continue                  # a hidden value with no range, or the kit's own names
        q['unit'], q['help'] = unit_of(q['help'])
        out.append(q)
    return out


def whole(v, src):
    # OpenSCAD's export gives every number as a float; keep a whole number whole when the file wrote it so.
    if isinstance(v, list):
        return [whole(x, s) for x, s in zip(v, src if isinstance(src, list) else [None] * len(v))]
    if isinstance(v, float) and v == int(v) and (isinstance(src, int) or src is None) and not isinstance(src, bool):
        return int(v)
    return v


def render(path, outdir, values, text=None):
    t0 = time.time()
    lay = scad_parts.layout(path) if text is None else scad_parts.layout(path, text)
    defines = sorted(values.items())
    try:
        done = scad_parts.export_view(path, outdir, defines=defines, timeout=TIMEOUT, jobs=JOBS, lay=lay, text=text)
    except RuntimeError as e:              # stopped while it ran
        return {'ok': False, 'short': 'Stopped', 'you': True, 'error': str(e)}
    bad = [t for t in done if not t['result'].ok]
    if bad:
        t = bad[0]
        why = t['result'].why()
        where = '%s%s: ' % (t['part'], ' (%s)' % t['color'] if t['color'] else '')
        if PARSE.search(why):
            # The file itself doesn't read: no value fixes that, so it is the agent's.
            return {'ok': False, 'short': 'Design has an error', 'error': where + why}
        if t['result'].timed_out:
            why = 'took over %d s, so it was stopped' % TIMEOUT
        return {'ok': False, 'you': True, 'short': ('%s took too long' if t['result'].timed_out else '%s failed with these values') % t['part'],
                'error': where + why}
    files = [{'stl': os.path.abspath(t['stl']), 'part': t['part'], 'color': t['color']} for t in done]
    if not files:
        return {'ok': False, 'short': 'These values give an empty model', 'you': True, 'error': 'every part came out empty with these values'}
    # A part the view doesn't draw may still draw when it is picked (a test piece): a round is fine with
    # it, so the preview shows the rest. One that comes out empty on its own stops the agent's next round
    # ("the model is empty"), so the preview says so now.
    gone = []
    for p in lay['parts']:
        if p == 'all' or any(t['part'] == p for t in done):
            continue
        try:
            r = scad.run(path, os.path.join(outdir, 'alone.stl'), defines=defines + [('part', p)], timeout=TIMEOUT, text=text)
        except RuntimeError as e:          # stopped while it ran
            return {'ok': False, 'short': 'Stopped', 'you': True, 'error': str(e)}
        if r.empty and not r.timed_out and not r.warnings:
            gone.append(p)
        elif not r.ok:
            return {'ok': False, 'you': True, 'short': ('%s took too long' if r.timed_out else '%s failed with these values') % p,
                    'error': '%s: %s' % (p, r.why())}
    if gone:
        return {'ok': False, 'short': '%s is empty with these values' % gone[0], 'you': True,
                'error': '%s came out empty with these values: a round would stop on it' % ', '.join(gone)}
    res = {'ok': True, 'files': files, 'seconds': round(time.time() - t0, 1)}
    # A design with joints: the table from these runs, as a size value can move a pivot (rule SCAD-34).
    ranges = scad_parts.joint_ranges(path, defines) if text is None else scad_parts.joint_ranges(path, defines, text=text)
    if ranges is not None:
        # The values are the person's, not the file's: a driver inside a NOT_TOGETHER is only a pose.
        table, probs = scad_parts.view_table(done, ranges, lay['parts'], file_values=False)
        if probs:
            # The design's joints are wrong with these values: the viewer can't pose its parts by them.
            return {'ok': False, 'short': 'Joint table problem', 'error': '; '.join(probs)}
        res.update(table)
    return res


def stop(*_):
    scad.stop_all()
    os._exit(143)


def main(argv):
    text = None
    if len(argv) in (5, 7) and argv[-2] == '--from':
        text = scad.read_design(argv[-1])
        argv = argv[:-2]
    if len(argv) == 3 and argv[2] == '--params':
        print(json.dumps({'params': params(argv[1], text)}))
        return 0
    if len(argv) != 5 or argv[3] != '--values':
        raise SystemExit(__doc__)
    path, outdir = argv[1], argv[2]
    values = json.loads(argv[4])
    signal.signal(signal.SIGTERM, stop)
    try:
        os.nice(10)      # a preview yields to the agent's round, which may run beside it on every core (D6)
    except (AttributeError, OSError):
        pass
    os.makedirs(outdir, exist_ok=True)
    box = {}
    # The render runs in a thread so the main one is free to take SIGTERM at once.
    def work():
        try:
            box['r'] = render(path, outdir, values, text)
        except BaseException as e:         # SystemExit too: scad_parts.layout() stops on a design error with it
            box['r'] = {'ok': False, 'short': 'Design error', 'error': str(e) or type(e).__name__}

    t = threading.Thread(target=work, daemon=True)
    t.start()
    while t.is_alive():
        t.join(0.2)
    r = box.get('r') or {'ok': False, 'short': 'Render stopped', 'error': 'the render stopped without a result'}
    part = os.path.join(outdir, 'result.json.part')
    with open(part, 'w', encoding='utf-8') as f:
        json.dump(r, f)
    os.replace(part, os.path.join(outdir, 'result.json'))
    return 0 if r['ok'] else 1


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv))
    except SystemExit:
        raise
    except BaseException as e:             # a design the reader can't read: say so, in the result
        if len(sys.argv) > 4 and sys.argv[3] == '--values':
            os.makedirs(sys.argv[2], exist_ok=True)
            with open(os.path.join(sys.argv[2], 'result.json'), 'w', encoding='utf-8') as f:
                json.dump({'ok': False, 'short': 'Preview crashed', 'error': '%s: %s' % (type(e).__name__, e)}, f)
        raise
