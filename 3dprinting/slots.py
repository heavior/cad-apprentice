"""The filament slots of a print project: one per filament the parts use, each a standard preset of the
slicer, and the purge table worked out from their colours as Bambu Studio works it out.

build_3mf.py --slots uses it. A slot is written NAME=#RRGGBB, NAME being a filament preset of the
slicer: its full name ("Bambu PLA Basic @BBL X1C") or the part before the printer ("PLA Basic",
"Bambu PETG HF", "Generic PLA"). Each slot starts as the template's slot of the same filament (or of
the same type, or slot 1) and takes every setting of the preset; only the colour is its own. So a
file gets exactly the slots its parts print in, all on the slicer's presets (rule BAMBU-19), and
never a filament copied from another of the person's projects (rule BAMBU-14).

The purge table: Bambu Studio's FlushVolCalc.cpp, WipeTowerDialog.cpp and Plater.cpp
(get_min_flush_volumes), ported line for line, with the measured tables it ships in
Resources/flush/ when Bambu Studio is installed. Without them, the colour rule alone.
"""
import colorsys, json, math, os, re, struct, sys

from make_template import SLOT_KEYS, is_filament_key, profile_folders
from settings_3mf import NOT_SETTINGS, preset

MAX_FLUSH = 900               # g_max_flush_volume
TO_SUPPORT = 230              # g_flush_volume_to_support
FROM_SUPPORT_MIN = 700        # g_min_flush_volume_from_support
DATA = {0: 'flush_data_standard.txt', 1: 'flush_data_dual_standard.txt', 2: 'flush_data_dual_highflow.txt'}
# Per-slot lists that aren't filament settings by the profiles' names.
ALSO_PER_SLOT = {'flush_volumes_vector', 'filament_ids'}


def f32(x):
    """x as the C++ float Bambu Studio holds it: the rule truncates to whole mm³, so the last digit counts."""
    return struct.unpack('f', struct.pack('f', x))[0]


def rgba(colour):
    """#RRGGBB or #RRGGBBAA as four 0-255 values; a slicer reads a missing alpha as opaque."""
    if not re.fullmatch(r'#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?', colour or ''):
        raise ValueError(colour)
    v = [int(colour[i:i + 2], 16) for i in range(1, len(colour), 2)]
    return v + [255] if len(v) == 3 else v


# --- the measured tables -------------------------------------------------------------------------

def flush_folder():
    for p in profile_folders():
        d = os.path.join(os.path.dirname(p), 'flush')    # Contents/Resources/flush, beside profiles
        if os.path.isdir(d):
            return d
    return None


_TABLES = {}


def table(dataset):
    """(colours, {(from, to): mm³}) from Bambu Studio's measured file for this nozzle, or None."""
    if dataset not in _TABLES:
        _TABLES[dataset] = None
        folder, name = flush_folder(), DATA.get(dataset)
        if folder and name and os.path.isfile(os.path.join(folder, name)):
            lines = open(os.path.join(folder, name)).read().split('\n')
            try:
                colours = [tuple(rgba(c)[:3]) for c in lines[1].split()]
                pairs = {}
                for line in lines[3:]:
                    if line.strip():
                        a, b, v = line.split()
                        pairs[(tuple(rgba(a)[:3]), tuple(rgba(b)[:3]))] = float(v)
                _TABLES[dataset] = (colours, pairs)
            except (ValueError, IndexError):
                pass
    return _TABLES[dataset]


_MEASURED = None


def measured(src_id, dst_id):
    """Bambu Studio's measured purge for this pair of filaments by id (PLA Basic to PETG Basic), or None."""
    global _MEASURED
    if _MEASURED is None:
        _MEASURED = {}
        folder = flush_folder()
        try:
            with open(os.path.join(folder, 'flush_data_material_pair.json')) as f:
                pairs = json.load(f).get('pairs', [])
            for p in pairs:
                _MEASURED[(p['from'], p['to'])] = float(p['purge'])
        except (OSError, TypeError, ValueError, KeyError, AttributeError):
            pass
    return _MEASURED.get((src_id, dst_id))


def lab(c):
    def gamma(x):
        return ((x + 0.055) / 1.055) ** 2.4 if x > 0.04045 else x / 12.92
    r, g, b = (gamma(v / 255.0) * 100 for v in c)
    x = 0.412453 * r + 0.357580 * g + 0.180423 * b
    y = 0.212671 * r + 0.715160 * g + 0.072169 * b
    z = 0.019334 * r + 0.119193 * g + 0.950227 * b

    def f(t):
        return t ** (1 / 3) if t > f32(0.008856) else 7.787 * t + 0.137931
    xn, yn, zn = f(x / 95.0489), f(y / 100), f(z / 108.8840)
    return 116 * yn - 16, 500 * (xn - yn), 200 * (yn - zn)


def delta_e(c1, c2):
    """CIEDE2000, as FlushVolPredictor.cpp has it."""
    (l1, a1, b1), (l2, a2, b2) = lab(c1), lab(c2)
    p25 = 25 ** 7
    cm = (math.hypot(a1, b1) + math.hypot(a2, b2)) / 2
    g = 0.5 * (1 - math.sqrt(cm ** 7 / (cm ** 7 + p25)))
    pa1, pa2 = (1 + g) * a1, (1 + g) * a2
    pc1, pc2 = math.hypot(pa1, b1), math.hypot(pa2, b2)
    ph1 = 0 if pa1 == 0 and b1 == 0 else math.atan2(b1, pa1) % (2 * math.pi)
    ph2 = 0 if pa2 == 0 and b2 == 0 else math.atan2(b2, pa2) % (2 * math.pi)
    dl, dc = l2 - l1, pc2 - pc1
    if pc1 * pc2 == 0:
        dh = 0
    else:
        dh = ph2 - ph1
        if dh < -math.pi:
            dh += 2 * math.pi
        elif dh > math.pi:
            dh -= 2 * math.pi
        dh = 2 * math.sqrt(pc1 * pc2) * math.sin(dh / 2)
    lm, cmean, hs = (l1 + l2) / 2, (pc1 + pc2) / 2, ph1 + ph2
    if pc1 * pc2 == 0:
        hm = hs
    elif abs(ph1 - ph2) <= math.pi:
        hm = hs / 2
    else:
        hm = (hs + 2 * math.pi) / 2 if hs < 2 * math.pi else (hs - 2 * math.pi) / 2
    r = math.radians
    t = 1 - 0.17 * math.cos(hm - r(30)) + 0.24 * math.cos(2 * hm) + 0.32 * math.cos(3 * hm + r(6)) - 0.2 * math.cos(4 * hm - r(63))
    dtheta = r(30) * math.exp(-((hm - r(275)) / r(25)) ** 2)
    rc = 2 * math.sqrt(cmean ** 7 / (cmean ** 7 + p25))
    sl = 1 + 0.015 * (lm - 50) ** 2 / math.sqrt(20 + (lm - 50) ** 2)
    sc, sh = 1 + 0.045 * cmean, 1 + 0.015 * cmean * t
    rt = -math.sin(2 * dtheta) * rc
    return math.sqrt((dl / sl) ** 2 + (dc / sc) ** 2 + (dh / sh) ** 2 + rt * (dc / sc) * (dh / sh))


def from_table(dataset, a, b):
    t = table(dataset)
    if not t:
        return None
    colours, pairs = t
    sa = next((c for c in colours if delta_e(c, a) <= 5.0), None)
    sb = next((c for c in colours if delta_e(c, b) <= 5.0), None)
    return pairs.get((sa, sb)) if sa and sb else None


# --- the colour rule -----------------------------------------------------------------------------

def by_colour(a, b):
    """FlushVolCalculator::calc_flush_vol_rgb without the table: hue and saturation distance, and a
    luminance step that counts more from dark to light."""
    fa, fb = [f32(v / 255) for v in a], [f32(v / 255) for v in b]
    ha, sa, va = colorsys.rgb_to_hsv(*fa)
    hb, sb, vb = colorsys.rgb_to_hsv(*fb)
    dx = math.cos(ha * 2 * math.pi) * sa * va - math.cos(hb * 2 * math.pi) * sb * vb
    dy = math.sin(ha * 2 * math.pi) * sa * va - math.sin(hb * 2 * math.pi) * sb * vb
    hs = f32(min(1.2, f32(math.hypot(dx, dy))))
    la = f32(fa[0] * 0.3 + fa[1] * 0.59 + fa[2] * 0.11)
    lb = f32(fb[0] * 0.3 + fb[1] * 0.59 + fb[2] * 0.11)
    if lb >= la:
        lumi = f32(f32((lb - la) ** f32(0.7)) * 560)
    else:
        lumi = f32((la - lb) * 80)
        hs = min(f32(0.67 * vb + 0.33 * va), hs)
    h = f32(230 * hs)
    v = f32(math.sqrt(h * h + lumi * lumi - 2 * h * lumi * math.cos(math.radians(120))))
    return int(max(v, 60.0))


def flush(src, dst, min_flush, dataset=0, ids=('', '')):
    """mm³ purged going from colour src to colour dst (#RRGGBB), as FlushVolCalculator::calc_flush_vol."""
    a, b = rgba(src), rgba(dst)
    a = [255, 255, 255] if a[3] == 0 else a[:3]       # a clear filament counts as white
    b = [255, 255, 255] if b[3] == 0 else b[:3]
    v = from_table(dataset, tuple(a), tuple(b)) if dataset != 0 else None
    if v is None:
        v = from_table(0, tuple(a), tuple(b)) if dataset == 0 else None
        v = by_colour(a, b) if v is None else int(v)
        if dataset != 0 and (a[0] * 0.3 + a[1] * 0.59 + a[2] * 0.11) > 180 / 255 \
                and (b[0] * 0.3 + b[1] * 0.59 + b[2] * 0.11) < 75 / 255:   # 0-255 against 0-1, as Bambu Studio has it
            v *= 1.3
        v += min_flush
    out = min(int(v), MAX_FLUSH)
    m = measured(*ids)
    return min(max(out, int(m)), MAX_FLUSH) if m is not None else out


def at(cfg, key, i, default):
    v = cfg.get(key)
    if isinstance(v, list):
        return v[i] if i < len(v) else default
    return default if v is None else v


def min_flush(cfg, nozzle):
    """Per filament: the nozzle's volume less what a long retraction on cut leaves out (Plater.cpp
    get_min_flush_volumes)."""
    nozzle_volume = int(float(at(cfg, 'nozzle_volume', nozzle, 0)))
    level = int(float(cfg.get('enable_long_retraction_when_cut', 0) or 0))
    machine_on = at(cfg, 'long_retractions_when_cut', nozzle, '0') in ('1', 1, True)
    printer_len = float(at(cfg, 'retraction_distances_when_cut', nozzle, 18))
    out = []
    for i, d in enumerate(cfg['filament_diameter']):
        length = printer_len if level and machine_on else 0
        on = str(at(cfg, 'filament_long_retractions_when_cut', i, '0'))
        if on == '0':
            length = 0
        elif on == '1' and level == 2:
            f = at(cfg, 'filament_retraction_distances_when_cut', i, 18)
            length = int(float(f)) if f not in ('nil', None) else printer_len
        out.append(int(nozzle_volume - math.pi * float(d) ** 2 / 4 * length))
    return out


def purge_table(cfg):
    """flush_volumes_matrix for the project's colours, one n×n table per nozzle, times its multiplier.
    None when a colour or nozzle value isn't one Bambu Studio writes: the table then stays as it is."""
    try:
        return _purge_table(cfg)
    except (ValueError, TypeError, IndexError, KeyError, AttributeError, OverflowError):
        return None


def _purge_table(cfg):
    cols, n = cfg['filament_colour'], len(cfg['filament_colour'])
    ids = cfg.get('filament_ids') or [''] * n
    support = [str(x) == '1' for x in cfg.get('filament_is_support') or ['0'] * n]
    nozzles = len(cfg.get('nozzle_diameter') or ['0.4'])
    mult = cfg.get('flush_multiplier') or ['1']
    out = []
    for z in range(nozzles):
        mins, dataset = min_flush(cfg, z), int(float(at(cfg, 'nozzle_flush_dataset', z, 0)))
        k = float(mult[z] if z < len(mult) else 1)
        for i in range(n):
            for j in range(n):
                if i == j:
                    v = 0
                elif support[j]:
                    v = TO_SUPPORT
                else:
                    v = flush(cols[i], cols[j], mins[i], dataset, (ids[i] if i < len(ids) else '', ids[j] if j < len(ids) else ''))
                    if support[i]:
                        v = max(FROM_SUPPORT_MIN, v)
                out.append('%g' % (v * k))
    return out


# --- the slots -----------------------------------------------------------------------------------

def find_preset(name, cfg):
    """The installed filament preset NAME names, as (full name, settings), for this project's printer."""
    suffixes = sorted({re.sub(r'^.*?( @.*)?$', r'\1', s) for s in cfg['filament_settings_id']} - {''})
    tries = [name + s for s in suffixes] + ['Bambu ' + name + s for s in suffixes] + [name]
    for t in tries:
        p = preset('filament', t)
        # A base preset ("fdm_filament_pla", a maker's "Generic PLA") is one the slicer never lists.
        if p is None or str(p.get('instantiation', 'true')).lower() == 'false':
            continue
        ok = p.get('compatible_printers')
        if ok and cfg.get('printer_settings_id') not in ok:
            continue
        return t, p
    sys.exit('--slots: %r is not a filament preset installed for %s (tried %s). Name one the slicer '
             'lists for this printer' % (name, cfg.get('printer_settings_id'), ', '.join(repr(t) for t in tries)))


def parse(text):
    """NAME=#RRGGBB,NAME=#RRGGBB,... as [(name, colour)]."""
    out = []
    for item in [s for s in (text or '').split(',') if s.strip()]:
        name, eq, colour = item.rpartition('=')
        try:
            rgba(colour.strip())
        except ValueError:
            name = ''
        if not eq or not name.strip():
            sys.exit('--slots %s: write each slot as NAME=#RRGGBB, like "PLA Basic=#C12E1F,PETG HF=#D6EEFF"' % item)
        out.append((name.strip(), colour.strip().upper()))
    if not out:
        sys.exit('--slots: give at least one slot, like "PLA Basic=#C12E1F"')
    return out


def per_slot(cfg, n0):
    """The lists that hold so many values per slot, and how many."""
    out = {}
    for k, v in cfg.items():
        if not isinstance(v, list) or not v or k == 'flush_volumes_matrix' or k in NOT_SETTINGS:
            continue
        if (is_filament_key(k) or k in SLOT_KEYS or k in ALSO_PER_SLOT or k.startswith('filament_')) and len(v) % n0 == 0:
            out[k] = len(v) // n0
    return out


def expand(v, w):
    v = v if isinstance(v, list) else [v]
    v = [str(x) for x in v]
    return v * w if len(v) == 1 else v


def set_slots(cfg, slots):
    """The project's slots become these (name, colour); returns lines saying what each is."""
    try:
        return _set_slots(cfg, slots)
    except (ValueError, TypeError, IndexError, KeyError, AttributeError):   # values of a kind Bambu Studio never writes
        sys.exit("--slots: the settings' filament lists aren't laid out as Bambu Studio writes them, so "
                 "the slots can't be set. Use the kit template")


def _set_slots(cfg, slots):
    names = cfg['filament_settings_id']
    n0, n = len(names), len(slots)
    if n0 < 2:
        sys.exit('--slots: the settings hold %d filament; it takes 2 or more to tell which lists are per '
                 'filament. Use the kit template' % n0)
    wanted = [find_preset(name, cfg) for name, _ in slots]
    own = [preset('filament', s) or {} for s in names]
    types = [at(cfg, 'filament_type', i, '') for i in range(n0)]
    src = []
    for full, p in wanted:
        t = expand(p.get('filament_type', ''), 1)[0]
        src.append(names.index(full) if full in names else types.index(t) if t in types else 0)
    widths = per_slot(cfg, n0)
    old = {k: list(cfg[k]) for k in widths}
    said = []
    for k, w in widths.items():
        cfg[k] = [x for s in src for x in old[k][s * w:(s + 1) * w]]
    marks = cfg.get('different_settings_to_system')
    marks = marks if isinstance(marks, list) and len(marks) == n0 + 2 else [''] * (n0 + 2)
    for j, ((full, p), s) in enumerate(zip(wanted, src)):
        changed = 0
        # What the person changed in the source slot is theirs for that preset only: a slot on
        # another preset takes that preset's value, or Bambu Studio would quietly put it back.
        theirs = set(str(marks[1 + s]).split(';')) - {''} if names[s] != full else set()
        for k, v in p.items():
            key = 'filament_ids' if k == 'filament_id' else k
            if k in NOT_SETTINGS or key in SLOT_KEYS or key not in widths:
                continue
            w = widths[key]
            new, base = expand(v, w), own[s].get(k)
            # Only where the template's slot holds its own preset's value as such: a list the slicer
            # lays out another way (per nozzle variant, per AMS) stays as the template has it.
            if len(new) != w or base is None or (expand(base, w) != old[key][s * w:(s + 1) * w] and k not in theirs):
                continue
            if cfg[key][j * w:(j + 1) * w] != new:
                cfg[key][j * w:(j + 1) * w] = new
                changed += 1
        names_note = '' if names[s] == full else ', %d settings from the preset' % changed
        said.append('filament %d: %s %s (started from filament %d%s)' % (j + 1, full, slots[j][1], s + 1, names_note))
    cfg['filament_settings_id'] = [full for full, _ in wanted]
    cols = [c for _, c in slots]
    for k in ('filament_colour', 'filament_multi_colour'):
        if k in widths:
            cfg[k] = cols
    if 'default_filament_colour' in widths:
        cfg['default_filament_colour'] = [''] * n
    if 'filament_self_index' in widths:
        w = widths['filament_self_index']
        cfg['filament_self_index'] = [str(j + 1) for j in range(n) for _ in range(w)]
    for k in ('different_settings_to_system', 'inherits_group'):
        d = cfg.get(k)
        if isinstance(d, list) and len(d) == n0 + 2:
            # A slot on the same preset as its source keeps the settings marked changed there; one on
            # another preset is that preset as installed.
            cfg[k] = [d[0]] + [d[1 + s] if names[s] == full else '' for (full, _), s in zip(wanted, src)] + [d[-1]]
    table = purge_table(cfg)
    if table is None:
        sys.exit("--slots: the settings' nozzle or colour values aren't ones Bambu Studio writes, so the "
                 "purge table can't be worked out. Use the kit template")
    cfg['flush_volumes_matrix'] = table
    return said
