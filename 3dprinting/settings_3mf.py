"""Print settings in a Bambu-format .3mf, set so Bambu Studio keeps them.

Bambu Studio keeps the project's settings in Metadata/project_settings.config, and in the same file
the list of settings the person changed from the presets: different_settings_to_system, one entry for
the process, one per filament, one for the printer, each the key names joined with ";". A setting
that isn't on that list is read back from the preset when the project opens, so a value written
only into the settings is lost (seen 2026-12-16: a brim, speeds and accelerations set in the file
didn't show in the slicer). This writes both. See 3dprinting/rules.md, rule BAMBU-8.

Usage:
  python3 <kit>/3dprinting/settings_3mf.py PROJECT.3mf
      lists the settings marked as changed from the presets, with their values. Changes nothing.
  python3 <kit>/3dprinting/settings_3mf.py PROJECT.3mf --approved "<their words>" [--filament N] KEY=VALUE ...

KEY=VALUE      one setting, by Bambu Studio's name for it (brim_width=5, sparse_infill_density=100%,
               hot_plate_temp=65). A value that starts with "[" is a JSON list and replaces the whole list,
               one of the same length.
--filament N   a filament setting (a bed or nozzle temperature, a flow ratio) goes to filament N only
               (from 1); without it, to every filament.
--approved     the person's words asking for these settings, as in build_3mf.py. Required for a change.
--standard     only when the person asks for it: puts back the slicer's own preset wherever the project isn't on it (rule BAMBU-19): a
               filament named after one preset but built on another gets every setting of the preset
               it is named after, its colour kept, and is built on that preset again; G-code changed
               from a preset loses its mark, so the slicer reads the preset's G-code back on open.
               Other settings the person changed stay. Needs --approved and Bambu Studio's profiles.
--custom-approved  the person's words asking for G-code or a filament preset of their own. Without it,
               a save that would add one, a *_gcode KEY=VALUE too, is refused; what the project
               already has is kept (rule BAMBU-19).

- Which entry a setting belongs to (process, filament, printer) comes from the slicer's own profiles;
  one in neither the filament nor the printer profiles is a process setting. A name the project
  doesn't hold yet is written, with a line saying to check it.
- A process or printer setting kept as a list (one value per nozzle type) gets the value in every place.
- Refuses while a slicer is running, backs the file up first, changes only project_settings.config,
  and reads every value and mark back before saving.
"""
import argparse, glob, json, os, sys

from build_3mf import approved, custom_presets
from make_template import SLOT_KEYS, filament_keys, is_filament_key, profile_folders
from update_3mf import bambu_only, read_3mf, refuse_if_slicer_open, save_3mf

SETTINGS = 'Metadata/project_settings.config'
MARKS = 'different_settings_to_system'
_PRINTER_KEYS = None


def printer_keys():
    """Every setting a printer (machine) profile can hold, from the slicer's profiles; empty without them."""
    global _PRINTER_KEYS
    if _PRINTER_KEYS is None:
        _PRINTER_KEYS = set()
        for folder in profile_folders():
            for f in glob.glob(os.path.join(folder, '*', 'machine', '**', '*.json'), recursive=True):
                try:
                    with open(f) as fh:
                        _PRINTER_KEYS |= set(json.load(fh))
                except (OSError, ValueError, TypeError):
                    pass
            if _PRINTER_KEYS:
                break
        _PRINTER_KEYS -= {'name', 'inherits', 'from', 'setting_id', 'instantiation', 'type', 'version',
                          'description', 'include'}
    return _PRINTER_KEYS


def kind(key, cfg=None):
    if not profiles_found():
        sys.exit('Bambu Studio\'s profiles were not found, so which settings belong to a filament is '
                 'unknown; a mark in the wrong entry gets the preset\'s value back. Install Bambu Studio '
                 'or set the setting in the slicer.')
    if is_filament_key(key):
        return 'filament'
    # filament_colour and a few more are per filament but not in the filament profiles; others named
    # filament_ hold one value for the project (filament_map_mode). The project's own shape tells:
    # a list of each filament's value, or one value.
    if key.startswith('filament_'):
        old = (cfg or {}).get(key)
        count = len((cfg or {}).get('filament_settings_id') or [1])
        if old is None or (isinstance(old, list) and old and len(old) % count == 0):
            return 'filament'
    return 'printer' if key in printer_keys() else 'process'


def profiles_found():
    return len(filament_keys()) > 1 and bool(printer_keys())


def marks(cfg):
    """The changed-settings list as sets: [process, filament 1, ..., printer]."""
    count = len(cfg['filament_settings_id'])
    d = cfg.get(MARKS)
    if d is None:
        d = [''] * (count + 2)
    elif not isinstance(d, list) or len(d) != count + 2:
        # Starting it fresh would drop every earlier mark, and those settings go back to the preset.
        sys.exit('%s has %s entries, not %d (process, %d filaments, printer): not a shape this tool '
                 'knows; set the setting in the slicer' % (MARKS, len(d) if isinstance(d, list) else 'no list of',
                                                          count + 2, count))
    return [set(x for x in str(s).split(';') if x) for s in d]


def set_settings(cfg, values, filament=None):
    """Sets each KEY to VALUE in the project settings and marks it changed in the right entry.
    values: [(key, value)], value a string or a list. filament: a slot from 1, or None for all.
    Returns lines saying what changed."""
    count = len(cfg['filament_settings_id'])
    if filament is not None and not 1 <= filament <= count:
        sys.exit('--filament %d: this project has %d filament%s' % (filament, count, '' if count == 1 else 's'))
    m, said = marks(cfg), []
    if filament is not None and not any(kind(key, cfg) == 'filament' for key, _ in values):
        sys.exit('--filament %d: none of %s is a filament setting; leave out --filament'
                 % (filament, ', '.join(key for key, _ in values)))
    for key, value in values:
        k = kind(key, cfg)
        old = cfg.get(key)
        # A list given whole replaces one of the same length: a shorter or empty one would drop
        # filaments' or nozzles' values, or the bed outline's corners, and still read back as asked.
        if isinstance(value, list) and (not value or isinstance(old, list) and len(value) != len(old)):
            sys.exit('%s: the list given has %d entries; the project holds %d (%s). Give one for each'
                     % (key, len(value), len(old) if isinstance(old, list) else 0, json.dumps(old)))
        if k == 'filament':
            slots = [filament] if filament else list(range(1, count + 1))
            # One filament's value goes in its own place in a list of every filament's: a list given whole,
            # a setting the project doesn't hold, or one of another shape would change the other
            # filaments too, unmarked, so the slicer would quietly put their presets back.
            if filament and isinstance(value, list):
                sys.exit('%s: --filament %d sets one filament\'s value; a list sets every filament\'s. Give one '
                         'value, or leave out --filament' % (key, filament))
            if filament and not (isinstance(old, list) and old and len(old) % count == 0):
                sys.exit('%s: this project holds no list of each filament\'s value for it (%s), so --filament %d '
                         'can\'t set one filament alone. Leave out --filament to set it for every filament, or '
                         'set it in the slicer' % (key, 'not there' if old is None else json.dumps(old), filament))
            if isinstance(value, list):
                cfg[key] = [str(v) for v in value]
            elif isinstance(old, list) and old and len(old) % count == 0:
                w = len(old) // count
                if w > 1 and any(len(set(old[(n - 1) * w:n * w])) > 1 for n in slots):
                    sys.exit('%s holds different values in one filament\'s entries (%s): give the whole '
                             'list as JSON, %s=[...]' % (key, json.dumps(old), key))
                new = list(old)
                for n in slots:
                    new[(n - 1) * w:n * w] = [str(value)] * w
                cfg[key] = new
            else:
                cfg[key] = [str(value)] * count
            for n in slots:
                m[n].add(key)
            where = 'filament %s' % ', '.join(map(str, slots))
        else:
            if isinstance(value, list):
                cfg[key] = [str(v) for v in value]
            elif isinstance(old, list):
                # A list of one value per nozzle type takes the value for each; a list whose entries
                # differ (a bed outline, a matrix) is not one value, so it needs the whole list.
                if len(set(old)) > 1:
                    sys.exit('%s is a list of different values (%s): give the whole list as JSON, %s=[...]'
                             % (key, json.dumps(old), key))
                cfg[key] = [str(value)] * max(len(old), 1)
            else:
                cfg[key] = str(value)
            m[0 if k == 'process' else -1].add(key)
            where = k
        if old is None:
            where += '; new to this project: check the name is one Bambu Studio uses'
        said.append('%s: %s -> %s (%s)' % (key, json.dumps(old), json.dumps(cfg[key]), where))
    cfg[MARKS] = [';'.join(sorted(s)) for s in m]
    return said


def check(cfg, values, filament):
    """Every value and mark as asked; the problems, or []."""
    m, count, bad = marks(cfg), len(cfg['filament_settings_id']), []
    for key, value in values:
        v, k = cfg.get(key), kind(key, cfg)
        want = [str(x) for x in value] if isinstance(value, list) else str(value)
        if isinstance(value, list):
            ok = v == want
        elif isinstance(v, list):
            if k == 'filament' and filament:
                w = len(v) // count
                ok = v[(filament - 1) * w:filament * w] == [want] * w
            else:
                ok = all(x == want for x in v)
        else:
            ok = v == want
        slots = ([filament] if filament else range(1, count + 1)) if k == 'filament' else [0 if k == 'process' else count + 1]
        if not ok:
            bad.append('%s is %s, not %s' % (key, json.dumps(v), json.dumps(want)))
        if any(key not in m[s] for s in slots):
            bad.append('%s is not marked changed' % key)
    return bad


def shown(v):
    # One value as the slicer shows it: a list of one repeated value as that value.
    if isinstance(v, list):
        return v[0] if v and len(set(v)) == 1 else ' / '.join(map(str, v))
    return str(v)


def expect(cfg, values, filament):
    """What the person should see once the slicer opens the file, by where it shows: the lines to
    pass on, so they can check each value without asking (rule BAMBU-8)."""
    count, out = len(cfg['filament_settings_id']), {}
    for key, _ in values:
        k, v = kind(key, cfg), cfg.get(key)
        if k == 'filament':
            w = len(v) // count if isinstance(v, list) and v and len(v) % count == 0 else 0
            for n in ([filament] if filament else range(1, count + 1)):
                one = v[(n - 1) * w:n * w] if w else v
                out.setdefault('filament %d (%s)' % (n, cfg['filament_settings_id'][n - 1]), []).append(
                    '%s = %s' % (key, shown(one)))
        else:
            where = 'process' if k == 'process' else 'printer'
            name = cfg.get('print_settings_id' if k == 'process' else 'printer_settings_id', '')
            out.setdefault('%s (%s)' % (where, name), []).append(
                '%s = %s' % (key, shown(v)))
    return ['expect in Bambu Studio, each marked as changed from its preset:'] + \
        ['  %s: %s' % (w, ', '.join(s)) for w, s in out.items()]


# Which presets the project uses and the list of changed settings: the slicer's own bookkeeping.
OWN_KEYS = {'filament_settings_id', 'print_settings_id', 'printer_settings_id', MARKS, 'inherits', 'inherits_group',
            'print_compatible_printers', 'version'}


# What a preset file says about itself, not a setting a project holds per filament or printer.
NOT_SETTINGS = {'name', 'inherits', 'from', 'setting_id', 'instantiation', 'type', 'version', 'description',
                'include', 'filament_settings_id', 'compatible_printers', 'compatible_printers_condition',
                'compatible_prints', 'compatible_prints_condition'}


def system_folders():
    """Where Bambu Studio keeps the system presets it downloaded since it was installed, newer than
    the ones inside the app."""
    homes = [os.path.expanduser('~/Library/Application Support/BambuStudio')]
    if os.environ.get('APPDATA'):
        homes.append(os.path.join(os.environ['APPDATA'], 'BambuStudio'))
    return [os.path.join(h, 'system') for h in homes if os.path.isdir(os.path.join(h, 'system'))]


def preset(kind, name):
    """The slicer's own preset by name, kind 'filament' or 'machine', with every setting it inherits;
    None when no installed profile has that name. The presets it inherits from are looked up in the
    same maker's folder: every maker has its own fdm_filament_pla, with other values."""
    def load(f):
        try:
            with open(f) as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            return None
        return d if isinstance(d, dict) else None

    def named(folder, want):
        for f in glob.glob(os.path.join(folder, kind, '**', '*.json'), recursive=True):
            d = load(f)
            if d and d.get('name') == want:
                return d
        return None

    for profiles in system_folders() + profile_folders():
        for maker in sorted(glob.glob(os.path.join(profiles, '*', ''))):
            d = named(maker, name)
            if d is None:
                continue
            chain = [d]
            while chain[-1].get('inherits') and len(chain) < 20:
                parent = named(maker, chain[-1]['inherits'])
                if parent is None:
                    return None
                chain.append(parent)
            out = {}
            for d in reversed(chain):
                # A preset's include files come over what it inherits, and its own keys over them,
                # as in the slicer: the X1 Carbon's G-code is in its include files.
                # One missing or not a name is passed over, as the slicer does.
                incs = d.get('include')
                for inc in [incs] if isinstance(incs, str) else incs if isinstance(incs, list) else []:
                    e = named(maker, inc) if isinstance(inc, str) and inc else None
                    if e is not None:
                        out.update({k: v for k, v in e.items() if k not in NOT_SETTINGS and k != 'filament_id'})
                out.update(d)
            return out
    return None


def standard(cfg):
    """Puts the slicer's presets back where custom_presets finds the project off them. Returns lines
    saying what changed; stops if a preset isn't installed."""
    fils = cfg['filament_settings_id']
    count, m = len(fils), marks(cfg)
    groups = cfg.get('inherits_group')
    if not isinstance(groups, list) or len(groups) != count + 2:
        groups = None
    said = []
    for i in range(1, count + 2):
        printer = i == count + 1
        name = cfg.get('printer_settings_id') if printer else fils[i - 1]
        label = 'printer (%s)' % name if printer else 'filament %d (%s)' % (i, name)
        built_on = groups[i] if groups else ''
        whole = bool(built_on) and built_on != name
        gcode = sorted(k for k in m[i] if k.endswith('_gcode'))
        if not (whole or gcode):
            continue
        p = preset('machine' if printer else 'filament', name)
        if p is None:
            sys.exit('%s is not one of the slicer\'s installed presets, so it can\'t be put back. Pick a '
                     'preset for it in the slicer. Nothing written' % label)
        changed, skipped = [], []
        theirs = {('filament_ids' if k == 'filament_id' else k): v for k, v in p.items()}   # the project's names
        # A G-code the person set where the preset has none goes back to none.
        for k in gcode:
            if k not in theirs and k in cfg:
                theirs[k] = [''] if not printer else [''] * len(cfg[k]) if isinstance(cfg[k], list) else ''
        for k, v in sorted(theirs.items()):
            if k in NOT_SETTINGS or k in OWN_KEYS or k in SLOT_KEYS or k not in cfg:
                continue
            if k in gcode and kind(k, cfg) != ('printer' if printer else 'filament'):
                continue    # marked in the wrong entry: its value is left alone and the mark goes
            cur = cfg[k]
            if not (whole or k in gcode):
                continue
            if printer:     # the printer's settings are its own, not one slice of a list per filament: a
                # list is copied whole, at the preset's length, as picking the preset in the slicer does
                if type(cur) is not type(v) and not (k in gcode and isinstance(v, str)):
                    skipped.append(k)
                elif cur != v:
                    cfg[k] = v
                    changed.append(k)
                continue
            new = v if isinstance(v, list) else [v]
            if not isinstance(cur, list) or not cur or len(cur) % count:
                if k in gcode:      # the filament's own, in a shape that doesn't fit
                    skipped.append(k)
                continue
            w = len(cur) // count
            new = new * w if len(new) == 1 else new
            if len(new) != w:
                skipped.append(k)
            elif cur[(i - 1) * w:i * w] != new:
                cur[(i - 1) * w:i * w] = new
                changed.append(k)
        # What wasn't copied stays marked: the project still has its own value there.
        m[i] = m[i] & set(skipped) if whole else m[i] - (set(gcode) - set(skipped))
        if whole and groups:
            groups[i] = ''
        said.append('%s: back to the preset, %d settings changed%s' % (label, len(changed),
                    '; not copied, they don\'t line up: ' + ', '.join(skipped) if skipped else ''))
    cfg[MARKS] = [';'.join(sorted(s)) for s in m]
    return said


def parse(items):
    out, seen = [], set()
    for it in items:
        key, sep, value = it.partition('=')
        if not sep or not key.strip():
            sys.exit('%s: write KEY=VALUE, like brim_width=5' % it)
        if ';' in key or any(c.isspace() for c in key.strip()):
            sys.exit('%s: a setting\'s name has no ";" or spaces' % it)
        if key.strip() in OWN_KEYS:
            sys.exit('%s: which presets the project uses and which settings are changed are the slicer\'s to '
                     'keep; choose a preset in the slicer' % key.strip())
        if key.strip() in seen:
            sys.exit('%s is given twice: give it once' % key.strip())
        seen.add(key.strip())
        value = value.strip()
        if value.startswith('['):
            try:
                value = json.loads(value)
            except ValueError:
                sys.exit('%s: a value that starts with "[" is a JSON list, like ["220","230"]' % it)
        out.append((key.strip(), value))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('project')
    ap.add_argument('settings', nargs='*', metavar='KEY=VALUE')
    ap.add_argument('--filament', type=int)
    ap.add_argument('--approved', default='')
    ap.add_argument('--standard', action='store_true')
    ap.add_argument('--custom-approved', default='')
    a = ap.parse_args()
    path = a.project
    if not a.settings and not a.standard:
        files = read_3mf(path)[1]
        with bambu_only(path):
            cfg = json.loads(files[SETTINGS])
            names = ['process'] + ['filament %d' % n for n in range(1, len(cfg['filament_settings_id']) + 1)] + ['printer']
            for name, keys in zip(names, marks(cfg)):
                print('%s: %s' % (name, ', '.join('%s = %s' % (k, json.dumps(cfg.get(k))) for k in sorted(keys)) or 'as the preset'))
            for line in custom_presets(cfg):
                print('not the slicer\'s preset (rule BAMBU-19): ' + line)
        return
    values = parse(a.settings)
    approved(a.approved)
    refuse_if_slicer_open(path)
    order, files = read_3mf(path)
    with bambu_only(path):
        cfg = json.loads(files[SETTINGS])
        if a.standard:
            for line in standard(cfg):
                print(line)
        for line in set_settings(cfg, values, a.filament):
            print(line)
        files[SETTINGS] = json.dumps(cfg, indent=4, ensure_ascii=False) + '\n'
        bad = check(json.loads(files[SETTINGS]), values, a.filament)
    if bad:
        sys.exit('not saved: ' + '; '.join(bad))
    backup = save_3mf(path, order, files, a.custom_approved)
    bad = check(json.loads(read_3mf(path)[1][SETTINGS]), values, a.filament)
    if bad:
        sys.exit('saved, but reading it back: %s. The old file is %s' % ('; '.join(bad), backup))
    print('saved %s (backup %s); every value and mark read back' % (path, backup))
    for line in expect(json.loads(read_3mf(path)[1][SETTINGS]), values, a.filament):
        print(line)


if __name__ == '__main__':
    main()
