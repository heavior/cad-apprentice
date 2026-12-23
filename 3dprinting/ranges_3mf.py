"""Colour bands by height in a Bambu-format .3mf: height range modifiers, and the filament slots they use.

A height range modifier prints one stretch of a part's height (min_z to max_z, from the plate up) with
another filament. Stripes on a part printed on its side are bands across the print height. Bambu Studio
keeps them in Metadata/layer_config_ranges.xml. This changes only that file and the filament slots
named, so every other thing the person set up stays. See 3dprinting/rules.md § Colour bands by height.

Usage:
  python3 <kit>/3dprinting/ranges_3mf.py PROJECT.3mf
      lists the parts with their heights, their ranges, and the filament slots. Changes nothing.
  python3 <kit>/3dprinting/ranges_3mf.py PROJECT.3mf --approved "<their words>" \\
      [--filament N=#RRGGBB[:like=M]] ... [--range PART:MIN-MAX=N] ... [--clear PART] ...

--approved "..."   the person's OK, in their words, as in build_3mf.py. Required for a change.
--filament N=#RRGGBB      gives filament slot N (from 1) this colour.
--filament N=#RRGGBB:like=M   also makes slot N the same filament as slot M (every setting of M's but
                   its colour and nozzle), so a pink PLA stripe on a white PLA part prints as PLA.
--range PART:MIN-MAX=N    prints PART from MIN to MAX mm (its own height above the plate) with
                   filament N. All --range of one part replace that part's old ranges.
--clear PART       takes all of PART's ranges away.
--custom-approved "..."  the person's words asking for G-code or a filament preset of their own; without
                   it, a save that would add one is refused; what the project already has is kept
                   (rule BAMBU-19).

- PART is the object's name as the slicer shows it.
- Refuses while a slicer is running (any the kit knows, and the saved one), and backs the file up first (as update_3mf.py).
- Refuses ranges that overlap, a slot the project doesn't have, and a part it can't find.
- Warns when a range reaches past the part's top or below 0.
- Reads back every file it changed and refuses to save if a range or a count isn't the one asked for.
"""
import json, re, sys

from build_3mf import approved, xml_attr, xml_text
from make_template import swap_filament
from update_3mf import IDENTITY, apply, attrs, bambu_only, box, counts, local, mesh_verts, read_3mf, refuse_if_slicer_open, save_3mf

import xml.etree.ElementTree as ET

RANGES = 'Metadata/layer_config_ranges.xml'
SETTINGS = 'Metadata/project_settings.config'


def objects(files):
    """The project's objects in the order Bambu Studio numbers them: [(object id, name)]. The ranges file
    counts objects from 1 in the order of the build items in 3D/3dmodel.model, not by their ids and not
    in model_settings.config's order, which Bambu Studio may save shuffled (seen 2026-12-07: a saved
    project listed back_piece first in model_settings, but its slice used the stripes of range objects
    1 and 2 on forward_piece and back_piece, the first two build items)."""
    names = {oid: xml_text(re.search(r'key="name" value="([^"]*)"', body).group(1))
             for oid, body in re.findall(r'<object id="(\d+)">(.*?)</object>', files['Metadata/model_settings.config'], re.S)}
    order = []
    for t in re.findall(r'<item [^>]*/>', files['3D/3dmodel.model']):
        oid = attrs(t)['objectid']
        if oid in names and oid not in order:
            order.append(oid)
    return [(oid, names[oid]) for oid in order]


def heights(files):
    """Each object's lowest and highest point over the plate, in mm, with its first copy's turn."""
    model = files['3D/3dmodel.model']
    items = {a['objectid']: list(map(float, a.get('transform', IDENTITY).split()))
             for a in (attrs(t) for t in re.findall(r'<item [^>]*/>', model))}
    out = {}
    for oid, body in re.findall(r'<object id="(\d+)"[^>]*>\s*<components>(.*?)</components>', model, re.S):
        if oid not in items:
            continue
        pts = []
        for c in re.findall(r'<component [^>]*/>', body):
            a = attrs(c)
            cm = list(map(float, a.get('transform', IDENTITY).split()))
            text = files[a['p:path'].lstrip('/')] if 'p:path' in a else model
            pts += [apply(items[oid], apply(cm, v)) for v in mesh_verts(text, a['objectid'])]
        if pts:
            lo, hi = box(pts)
            out[oid] = (lo[2], hi[2])
    return out


def read_ranges(text):
    """{range object number: [(min_z, max_z, {option: value})]} from the ranges file's text."""
    out = {}
    if not text:
        return out
    for o in ET.fromstring(text.encode()):
        if local(o) == 'object':
            out[int(o.get('id'))] = [(float(r.get('min_z')), float(r.get('max_z')),
                                      {e.get('opt_key'): e.text for e in r if local(e) == 'option'})
                                     for r in o if local(r) == 'range']
    return out


def write_ranges(ranges):
    """The ranges file's text, written the way Bambu Studio writes it."""
    out = ['<?xml version="1.0" encoding="utf-8"?>', '<objects>']
    for n in sorted(ranges):
        if not ranges[n]:
            continue
        out.append(' <object id="%d">' % n)
        for lo, hi, opts in sorted(ranges[n], key=lambda r: r[0]):
            out.append('  <range min_z="%.9g" max_z="%.9g">' % (lo, hi))
            out += ['   <option opt_key="%s">%s</option>' % (xml_attr(k), xml_attr(str(v))) for k, v in opts.items()]
            out.append('  </range>')
        out.append(' </object>')
    out.append('</objects>')
    return '\n'.join(out) + '\n'


def set_colour(cfg, n, colour, like=None):
    """Slot n gets this colour; with like, slot like's filament first. Returns the settings changed."""
    count = len(cfg['filament_settings_id'])
    for k in (n, like):
        if k is not None and not 1 <= k <= count:
            sys.exit('--filament: there is no filament %d, the project has %d' % (k, count))
    changed = []
    if like and like != n:
        changed, skipped = swap_filament(cfg, n, json.loads(json.dumps(cfg)), like)
        if skipped:
            print('  not copied, they don\'t line up: %s' % ', '.join(skipped))
    for k in ('filament_colour', 'filament_multi_colour'):
        if isinstance(cfg.get(k), list) and len(cfg[k]) == count and cfg[k][n - 1] != colour:
            cfg[k][n - 1] = colour
            changed.append(k)
    if changed and isinstance(cfg.get('flush_volumes_matrix'), list):
        import slots    # here, not at the top: slots imports settings_3mf, which imports update_3mf
        table, old = slots.purge_table(cfg), cfg['flush_volumes_matrix']
        if table:
            # Bambu Studio works out again the purges to and from the slot whose colour changed; the
            # person's own values for the other pairs stay.
            new = table if len(table) != len(old) else [
                v if (k % (count * count)) // count == n - 1 or k % count == n - 1 else old[k]
                for k, v in enumerate(table)]
            if new != old:
                cfg['flush_volumes_matrix'] = new
                changed.append('flush_volumes_matrix')
    return changed


def parse(argv):
    args = {'path': None, 'ok': '', 'custom': '', 'filaments': [], 'ranges': {}, 'clear': []}
    it = iter(argv)
    for a in it:
        if a == '--approved':
            args['ok'] = next(it, '')
        elif a == '--custom-approved':
            args['custom'] = next(it, '')
        elif a == '--filament':
            m = re.fullmatch(r'(\d+)=(#[0-9A-Fa-f]{6})(?::like=(\d+))?', next(it, ''))
            if not m:
                sys.exit('--filament: write it as N=#RRGGBB or N=#RRGGBB:like=M')
            args['filaments'].append((int(m.group(1)), m.group(2).upper(), int(m.group(3)) if m.group(3) else None))
        elif a == '--range':
            m = re.fullmatch(r'(.+):(-?[\d.]+)-(-?[\d.]+)=(\d+)', next(it, ''))
            if not m:
                sys.exit('--range: write it as PART:MIN-MAX=N, for example rear_fender:14.4-29.4=2')
            lo, hi = float(m.group(2)), float(m.group(3))
            if hi <= lo:
                sys.exit('--range %s: the top (%g) must be above the bottom (%g)' % (m.group(1), hi, lo))
            args['ranges'].setdefault(m.group(1), []).append((lo, hi, int(m.group(4))))
        elif a == '--clear':
            args['clear'].append(next(it, ''))
        elif args['path'] is None and not a.startswith('--'):
            args['path'] = a
        else:
            sys.exit(__doc__)
    if not args['path']:
        sys.exit(__doc__)
    return args


def show(files):
    cfg = json.loads(files[SETTINGS])
    print('filaments:')
    for i, (sid, col) in enumerate(zip(cfg['filament_settings_id'], cfg['filament_colour'])):
        print('  %d  %-8s %s' % (i + 1, col, sid))
    rng, hz = read_ranges(files.get(RANGES)), heights(files)
    for k, (oid, name) in enumerate(objects(files), 1):
        lo, hi = hz.get(oid, (0, 0))
        print('%s: %.1f to %.1f mm' % (name, lo, hi))
        for a, b, opts in rng.get(k, []):
            print('  %g-%g mm  filament %s' % (a, b, opts.get('extruder')))


def change(files, args):
    """Applies the asked changes to files (in place). Returns what to check after: {range object: ranges}."""
    cfg = json.loads(files[SETTINGS])
    count = len(cfg['filament_settings_id'])
    for n, colour, like in args['filaments']:
        changed = set_colour(cfg, n, colour, like)
        print('filament %d: %s %s, %d settings changed' % (n, colour, cfg['filament_settings_id'][n - 1], len(changed)))
    if args['filaments']:
        files[SETTINGS] = json.dumps(cfg, indent=4, ensure_ascii=False) + '\n'
    objs = objects(files)
    names = [name for _, name in objs]
    rng, hz = read_ranges(files.get(RANGES)), heights(files)
    layer = cfg.get('layer_height', '0.2')
    want = {}
    for part in args['clear'] + list(args['ranges']):
        if names.count(part) != 1:
            sys.exit('no single part named %s. The parts are: %s' % (part, ', '.join(names)))
    for part in args['clear']:
        want[names.index(part) + 1] = []
    for part, rs in args['ranges'].items():
        k = names.index(part) + 1
        rs = sorted(rs)
        for (a, b, _), (c, d, _) in zip(rs, rs[1:]):
            if c < b:
                sys.exit('--range %s: %g-%g and %g-%g overlap' % (part, a, b, c, d))
        lo, hi = hz.get(objs[k - 1][0], (None, None))
        for a, b, n in rs:
            if not 1 <= n <= count:
                sys.exit('--range %s: there is no filament %d, the project has %d' % (part, n, count))
            if hi is not None and (a < 0 or b > hi - lo + 1e-6):
                print('WARNING: %s %g-%g mm reaches outside the part, which is %.2f mm tall' % (part, a, b, hi - lo))
        want[k] = [(a, b, {'extruder': str(n), 'layer_height': str(layer)}) for a, b, n in rs]
        print('%s: %s' % (part, ', '.join('%g-%g mm filament %d' % r for r in rs)))
    rng.update(want)
    if any(rng.values()):
        files[RANGES] = write_ranges(rng)
    elif RANGES in files:
        del files[RANGES]
    return want


def check(files, orig, want):
    """The changed files read back right. Returns the problems; the caller refuses to save on any."""
    out = []
    for n in (RANGES, 'Metadata/model_settings.config', '3D/3dmodel.model'):
        if n in files:
            try:
                ET.fromstring(files[n].encode())
            except ET.ParseError as e:
                out.append('%s does not parse: %s' % (n, e))
    try:
        json.loads(files[SETTINGS])
    except ValueError as e:
        out.append('%s does not parse: %s' % (SETTINGS, e))
    if out:
        return out
    got = read_ranges(files.get(RANGES))
    for k, rs in want.items():
        if [(a, b, o['extruder']) for a, b, o in got.get(k, [])] != [(a, b, o['extruder']) for a, b, o in rs]:
            out.append('object %d has ranges %s, expected %s' % (k, got.get(k), rs))
    if counts(files['3D/3dmodel.model'], files['Metadata/model_settings.config']) != \
            counts(orig['3D/3dmodel.model'], orig['Metadata/model_settings.config']):
        out.append('the count of objects, parts, copies or plates changed')
    return out


def main():
    args = parse(sys.argv[1:])
    path = args['path']
    if not (args['filaments'] or args['ranges'] or args['clear']):
        files = read_3mf(path)[1]
        with bambu_only(path):
            show(files)
        return
    approved(args['ok'])
    refuse_if_slicer_open(path)
    order, files = read_3mf(path)
    orig = dict(files)
    with bambu_only(path):
        want = change(files, args)
        if files == orig:
            print('nothing changed, %s is left as is' % path)
            return
        problems = check(files, orig, want)
    if problems:
        sys.exit('not saved, %s is left as is: the project does not read back right:\n  %s' % (path, '\n  '.join(problems)))
    # A new ranges file goes in after the model settings, where Bambu Studio puts it.
    order = [n for n in order if n in files] + [n for n in files if n not in order]
    backup = save_3mf(path, order, files, args['custom'])
    print('saved %s (backup: %s)' % (path, backup))


if __name__ == '__main__':
    main()
