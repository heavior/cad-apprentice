"""Build a Bambu Studio .3mf from STLs: one plate per object, print settings from one of the person's own projects.

Plain Python, no Bambu Studio needed: it writes every file inside the .3mf (a zip) itself, laid out
as Bambu Studio writes a new project. It opens in any compatible slicer (3dprinting/slicer.py). See
3dprinting/rules.md.

Usage:
  python3 <kit>/3dprinting/build_3mf.py OUT.3mf --approved "<their words>" [--settings-from REF.3mf]
      [--slots "NAME=#RRGGBB,..."] [--object NAME=PART,PART ...] [--filament PART=N ...]
      [--down OBJECT=-y ...] [--seams seams.json] a.stl b.stl ...

--approved       the person's OK on the design as it is now, in their words ("Looks good"), or their
                 words saying to skip that ("no need to show me"). Required: they see the design
                 before any .3mf (3dprinting/rules.md).

--settings-from  a .3mf whose printer, print and filament settings get copied, or a folder holding
                 one unpacked. Default: the template, the folder 3dprinting/template_3mf/
                 (make_template.py). Only a project the person names for it: never one of their
                 older projects picked to get more filaments (rule BAMBU-14); --slots does that.
--slots "NAME=#RRGGBB,NAME=#RRGGBB,..."
                 the filament slots, in order: one per filament the parts print in, each a filament
                 preset of the slicer ("PLA Basic", "PETG HF", "Bambu PLA Matte @BBL X1C") and its
                 colour. Each starts from the template's slot and takes the preset's settings; the
                 purge table is worked out from the colours as Bambu Studio does (slots.py).
                 Default: the template's slots as they are.
--object NAME=PART,PART,...
                 join these parts into one object called NAME, each where its STL puts it. Use it
                 for a multicolor print, one part per color. Without it, each part is an object of
                 its own.
--filament PART=N
                 the filament slot PART prints in, 1 by default. N can't be more than the filaments
                 in the settings.
--custom-approved "<their words>"
                 the person's words asking for G-code or a filament preset of their own in the
                 project. Without it, settings that aren't the slicer's own presets are refused
                 (3dprinting/rules.md, rule BAMBU-19).
--down OBJECT=FACE
                 the face of OBJECT (a joined object, or a part on its own) that goes on the plate:
                 -z (the default, as drawn), +z, -x, +x, -y or +y.
--seams FILE     paint the seams the design asks for: a JSON file with the lines each part's seam follows,
                 {"frame": [{"line": [[0, -15, 0], [0, -15, 40]]}]}, in the STL's coordinates
                 (paint_3mf.py; 3dprinting/rules.md, "Seams").
Parts are named after their STL files. Each object gets its own plate, named after it, in the order
its first STL comes in the list.
"""
import argparse, json, math, os, re, stat, struct, sys, tempfile, time, unicodedata, uuid, zipfile
from xml.sax.saxutils import escape, unescape

import paint_3mf

# Rows of a 3MF matrix (a point times it) that turn the named face down onto the plate.
DOWN = {
    '-z': [1, 0, 0, 0, 1, 0, 0, 0, 1],
    '-y': [1, 0, 0, 0, 0, 1, 0, -1, 0],
    '+y': [1, 0, 0, 0, 0, -1, 0, 1, 0],
    '-x': [0, 0, 1, 0, 1, 0, -1, 0, 0],
    '+x': [0, 0, -1, 0, 1, 0, 1, 0, 0],
    '+z': [1, 0, 0, 0, -1, 0, 0, 0, -1],
}
GAP = 1.2  # Bambu Studio lays plates out one bed plus a fifth apart.
# The most a .3mf may unzip to, in bytes. A big Bambu Studio project is a few hundred MB; a small
# zip made to unpack into gigabytes is refused before it fills the memory.
UNZIPPED_MAX = 2 << 30
# A name in an XML attribute: & < > and " written as entities, and read back.
QUOTE = {'"': '&quot;'}


def xml_attr(text):
    return escape(text, QUOTE)


def xml_text(value):
    return unescape(value, {'&quot;': '"', '&apos;': "'"})


def zip_entries(z, path):
    """The entries of the open .3mf Z, checked before any is read: a name must stay inside the folder
    it would unpack into (no "..", ".", empty part, leading /, colon or backslash), and all of them together must unzip to
    at most UNZIPPED_MAX. A .3mf from the web can be made to break either."""
    infos = z.infolist()
    for i in infos:
        parts = i.filename.replace('\\', '/').split('/')
        inner = parts[:-1] if i.filename.endswith(('/', '\\')) else parts
        if (i.filename.startswith('/') or '..' in parts or ':' in i.filename   # a drive, or a Windows stream
                or '\\' in i.filename                                         # a folder, on Windows
                or not inner or '' in inner or '.' in inner):
            sys.exit('%s holds a file named %r, which points outside the project. Not opened: '
                     'this .3mf was not made by a slicer' % (path, i.filename))
    if sum(i.file_size for i in infos) > UNZIPPED_MAX:
        sys.exit('%s unzips to %.1f GB, more than the %d GB a .3mf may hold. Not opened'
                 % (path, sum(i.file_size for i in infos) / 1e9, UNZIPPED_MAX >> 30))
    return infos


def bed_outline(settings):
    return [tuple(map(float, p.split('x'))) for p in re.search(r'"printable_area":\s*\[([^\]]*)\]', settings).group(1).replace('"', '').split(',')]


def bed_size(settings):
    xs, ys = zip(*bed_outline(settings))
    return max(xs), max(ys)


def plain_file(path, inside=False):
    """Stops the run when PATH isn't a plain file: a FIFO would hold the tool until something writes
    to it. A file INSIDE a project folder from elsewhere mustn't be a link either: one aimed at
    another file would copy that file into the project this writes."""
    try:
        m = (os.lstat if inside else os.stat)(path).st_mode
    except OSError as e:
        sys.exit('%s: %s. Not opened' % (path, e.strerror or e))
    if not stat.S_ISREG(m):
        sys.exit("%s is a link, a FIFO or another file that isn't plain, so this doesn't use it. Not opened" % path)


def read_settings(ref):
    """The global settings of a Bambu Studio project, checked before anything runs."""
    try:
        if os.path.isdir(ref):
            path = os.path.join(ref, 'Metadata', 'project_settings.config')
            if not os.path.lexists(path):
                raise KeyError(path)
            plain_file(path, inside=True)
            with open(path, 'rb') as f:
                settings = f.read().decode()
        else:
            plain_file(ref)
            with zipfile.ZipFile(ref) as z:
                zip_entries(z, ref)
                settings = z.read('Metadata/project_settings.config').decode()
    except OSError as e:
        sys.exit('--settings-from %s: %s' % (ref, e.strerror or e))
    except zipfile.BadZipFile:
        sys.exit('--settings-from %s is not a .3mf (it is not a zip file)' % ref)
    except UnicodeDecodeError:
        sys.exit('--settings-from %s: its project_settings.config is not UTF-8 text, so it is not one '
                 'Bambu Studio wrote' % ref)
    except KeyError:
        sys.exit('--settings-from %s has no Metadata/project_settings.config, so it is not a Bambu Studio '
                 'project and has no settings to copy' % ref)
    if not re.search(r'"printable_area":\s*\[', settings):
        sys.exit('--settings-from %s: its settings have no printable_area (bed size)' % ref)
    # The corners must go round the bed in order. Out of order, the outline crosses itself and Bambu
    # Studio finds no object fully inside it on every plate but the first, then slices plate 1 again
    # for each of them, with no error.
    pts = bed_outline(settings)
    if any(a[0] != b[0] and a[1] != b[1] for a, b in zip(pts, pts[1:] + pts[:1])):
        sys.exit('--settings-from %s: its printable_area %s does not go round the bed corner by corner, '
                 'so Bambu Studio would see no plate but the first' % (ref, ['%gx%g' % p for p in pts]))
    return settings


def approved(words):
    # The person sees the design and says OK before any .3mf, after every design change too. Their
    # words go in the output.
    if not words.strip():
        sys.exit('no --approved: show the person the design (pictures from Fusion) and wait for their OK first. Then pass '
                 'their words: --approved "Looks good" (3dprinting/rules.md § The job)')
    print('approved: %s' % words.strip())


def custom_presets(cfg):
    """What in a project's settings isn't the slicer's own presets, one line each; empty when none.
    Two things: G-code changed from a preset (a *_gcode setting on a different_settings_to_system
    list), and a filament or the printer named after one preset but built on another (its
    inherits_group entry). Bambu Studio warns about the first when it opens the file. The second
    was a slot named Bambu PLA Basic built on Bambu TPU for AMS, with TPU's bed, fan and nozzle
    settings (seen 2026-12-21). Both lists hold one entry for the process, one per filament, one for
    the printer. See 3dprinting/rules.md, rule BAMBU-19."""
    if not isinstance(cfg, dict) or not isinstance(cfg.get('filament_settings_id'), list):
        return []
    fils = cfg['filament_settings_id']
    own = [cfg.get('print_settings_id')] + fils + [cfg.get('printer_settings_id')]
    names = ['process'] + ['filament %d (%s)' % (n, f) for n, f in enumerate(fils, 1)] + \
            ['printer (%s)' % cfg.get('printer_settings_id')]
    marks, groups = cfg.get('different_settings_to_system'), cfg.get('inherits_group')
    if not isinstance(marks, list) or len(marks) != len(own):
        marks = []
    if not isinstance(groups, list) or len(groups) != len(own):
        groups = []
    out = []
    for i, name in enumerate(names):
        said = []
        g = groups[i] if i < len(groups) else ''
        if i and g and g != own[i]:     # the process may be the person's own; it holds no G-code
            said.append('built on %s, not on the preset it is named after' % g)
        gcode = [k for k in str(marks[i]).split(';') if k.endswith('_gcode')] if i < len(marks) else []
        if gcode:
            said.append('G-code changed from its preset: %s' % ', '.join(gcode))
        if said:
            out.append('%s: %s' % (name, '; '.join(said)))
    return out


def gcode_values(cfg):
    """Each G-code setting's texts in a project, as {name: {texts}}."""
    return {k: set(v if isinstance(v, list) else [v]) for k, v in cfg.items()
            if k.endswith('_gcode') and isinstance(v, (str, list)) and all(isinstance(x, str) for x in v)}


def added_custom(cfg, before):
    """(what of custom_presets(cfg) the project didn't have before, what it already had). What it had
    is the person's: they saved it in the slicer. The slot's number doesn't count, so their filament
    copied to another slot isn't new; a G-code text that wasn't in the file is."""
    said = lambda line: re.sub(r'^filament \d+ ', '', line)
    had = {said(line) for line in custom_presets(before)}
    texts = gcode_values(before) if isinstance(before, dict) else {}
    new, kept = [], []
    for line in custom_presets(cfg):
        keys = line.partition('G-code changed from its preset: ')[2].split(', ')
        same = all(gcode_values(cfg).get(k, set()) <= texts.get(k, set()) for k in keys if k)
        (kept if said(line) in had and same else new).append(line)
    return new, kept


def no_custom(cfg, where, words, before=None):
    """Stops when the settings hold G-code or a filament that isn't the slicer's own preset, unless
    the person asked for it (--custom-approved, their words) or the project had it before."""
    found, kept = added_custom(cfg, before)
    if kept:
        print('kept as the project had them, not the slicer\'s own presets:\n  %s' % '\n  '.join(kept))
    if not found:
        return
    if words.strip():
        print('custom presets kept, as the person asked: %s\n  %s' % (words.strip(), '\n  '.join(found)))
        return
    sys.exit('%s: settings that are not the slicer\'s own presets:\n  %s\nNo G-code and no custom filament '
             'goes into a .3mf unless the person asks for it (3dprinting/rules.md, rule BAMBU-19). Ask whether '
             'they are theirs. If so, pass --custom-approved "<their words>". If not, put the presets back: '
             'python3 <kit>/3dprinting/settings_3mf.py PROJECT.3mf --standard --approved "<their words>"'
             % (where, '\n  '.join(found)))


def part_names(stls):
    """Each STL's part name, its file name without .stl. Parts and plates are named after their files,
    so two files with one name would collide."""
    order = [os.path.splitext(os.path.basename(s))[0] for s in stls]
    names = [unicodedata.normalize('NFC', part) for part in order]    # a Mac may write an accent as a letter of its own
    for i, part in enumerate(names):
        if part in names[:i]:
            sys.exit('two STLs are both named %s: %s and %s. Rename one, since parts are named after their files'
                     % (os.path.basename(stls[i]), stls[names.index(part)], stls[i]))
    return order


def spelled(name, names):
    """The name as names has it: the same letters may be written with an accent of its own (see part_names)."""
    same = [n for n in names if unicodedata.normalize('NFC', n) == unicodedata.normalize('NFC', name)]
    return name if name in names or not same else same[0]


def filament_count(settings):
    """How many filaments the settings hold: the length of filament_settings_id."""
    found = re.search(r'"filament_settings_id":\s*\[([^\]]*)\]', settings)
    return len(re.findall(r'"[^"]*"', found.group(1))) if found else 1


def objects_of(order, joins):
    """[(object name, [parts])] in the order each object's first STL comes, from the --object values."""
    groups, owner = {}, {}
    for j in joins:
        name, eq, parts = j.partition('=')
        parts = [spelled(x.strip(), order) for x in parts.split(',') if x.strip()]
        if not eq or not name.strip() or not parts:
            sys.exit('--object %s: write it as NAME=PART,PART,...' % j)
        name = spelled(name.strip(), order + list(groups))
        if name in groups:
            sys.exit('--object %s: there are two objects named %s' % (j, name))
        for part in parts:
            if part not in order:
                sys.exit('--object %s: no part named %s. The parts are: %s' % (j, part, ', '.join(order)))
            if part in owner:
                sys.exit('--object %s: part %s is already in object %s' % (j, part, owner[part]))
            owner[part] = name
        groups[name] = parts
    for name in groups:
        if name in order and owner.get(name) != name:
            sys.exit('--object %s=...: a part on its own is already named %s. Pick another object name' % (name, name))
    out = []
    for part in order:
        name = owner.get(part, part)
        if name not in [o[0] for o in out]:
            out.append((name, groups.get(name, [part])))
    return out, set(groups)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('out')
    ap.add_argument('stls', nargs='+')
    ap.add_argument('--settings-from', default=os.path.join(os.path.dirname(os.path.abspath(__file__)), 'template_3mf'))
    ap.add_argument('--slots', default='')
    ap.add_argument('--object', action='append', default=[])
    ap.add_argument('--filament', action='append', default=[])
    ap.add_argument('--down', action='append', default=[])
    ap.add_argument('--seams')
    ap.add_argument('--approved', default='')
    ap.add_argument('--custom-approved', default='')
    a = ap.parse_args()
    approved(a.approved)
    # The person tunes the project in Bambu Studio after the first build, so a rebuild would wipe that.
    # Later rounds swap only the meshes (3dprinting/rules.md).
    if os.path.exists(a.out):
        sys.exit('%s exists: update its meshes instead of rebuilding it' % a.out)
    order = part_names(a.stls)
    objects, joined = objects_of(order, a.object)
    names = [o[0] for o in objects]
    down = {}
    for d in a.down:
        name, eq, face = d.partition('=')
        if not eq or face not in DOWN:
            sys.exit('--down %s: write it as OBJECT=FACE, where FACE is one of -z +z -x +x -y +y' % d)
        name = spelled(name, names + order)
        if name not in names:
            inside = [o for o, parts in objects if name in parts]
            if inside:
                sys.exit('--down %s: part %s is inside object %s, which turns as a whole. Write --down %s=%s'
                         % (d, name, inside[0], inside[0], face))
            sys.exit('--down %s: no object named %s. The objects are: %s' % (d, name, ', '.join(names)))
        down[name] = face
    filament = {}
    for f in a.filament:
        part, eq, n = f.partition('=')
        if not eq or not n.isdigit() or int(n) < 1:
            sys.exit('--filament %s: write it as PART=N, where N is a filament slot, 1 or more' % f)
        part = spelled(part, order)
        if part not in order:
            sys.exit('--filament %s: no part named %s. The parts are: %s' % (f, part, ', '.join(order)))
        filament[part] = int(n)
    lines = paint_3mf.read_seams(a.seams) if a.seams else {}
    lines = {spelled(part, order): line for part, line in lines.items()}
    for part in lines:
        if part not in order:
            sys.exit('--seams %s: no part named %s. The parts are: %s' % (a.seams, part, ', '.join(order)))
    settings = read_settings(a.settings_from)
    try:
        cfg = json.loads(settings)
    except (ValueError, RecursionError):
        sys.exit('--settings-from %s: its project_settings.config is not the JSON Bambu Studio writes' % a.settings_from)
    no_custom(cfg, '--settings-from %s' % a.settings_from, a.custom_approved)
    if a.slots:
        import slots    # here, not at the top: slots imports settings_3mf, which imports this file
        for line in slots.set_slots(cfg, slots.parse(a.slots)):
            print(line)
        settings = json.dumps(cfg, indent=4, ensure_ascii=False) + '\n'
        unused = sorted(set(range(1, len(cfg['filament_settings_id']) + 1)) - set(filament.values()) - ({1} if len(filament) < len(order) else set()))
        if unused:
            print('note: no part prints in filament %s yet' % ', '.join(map(str, unused)))
    have = filament_count(settings)
    if max(filament.values(), default=1) > have:
        sys.exit('--filament: slot %d asked for, but the settings from %s hold %d filament(s). Give every '
                 'filament the parts print in with --slots "NAME=#RRGGBB,..."' % (max(filament.values()), a.settings_from, have))
    meshes = {}
    for part, path in zip(order, a.stls):
        if not os.path.isfile(path):
            sys.exit('%s: no such file' % path)
        meshes[part] = new_mesh(path)
    seams = {}
    for part, wanted in lines.items():
        xml, verts, c, nf = meshes[part]
        tris = [tuple(tuple(p[k] + c[k] for k in range(3)) for p in t) for t in paint_3mf.read_mesh(xml)[0]]
        codes, painted = paint_3mf.seam_paint(part, tris, wanted)
        seams[part] = tris, painted
        meshes[part] = paint_3mf.with_paint(xml, [(0, {paint_3mf.SEAM: code} if code else {}) for code in codes]), verts, c, nf
    build(a, objects, joined, filament, down, settings, meshes, seams)


def box(pts):
    lo = [min(p[k] for p in pts) for k in range(3)]
    hi = [max(p[k] for p in pts) for k in range(3)]
    return lo, hi


def fmt(vals):
    return ' '.join('%.9g' % v for v in vals)


def read_stl(path):
    """The triangles of a binary or text STL, each as three points."""
    with open(path, 'rb') as f:
        data = f.read()
    n = struct.unpack_from('<I', data, 80)[0] if len(data) >= 84 else -1
    if len(data) == 84 + 50 * n:
        return [(t[0:3], t[3:6], t[6:9]) for t in (struct.unpack_from('<9f', data, 84 + 50 * i + 12) for i in range(n))]
    v = [tuple(map(float, m)) for m in re.findall(rb'vertex\s+(\S+)\s+(\S+)\s+(\S+)', data)]
    return [tuple(v[i:i + 3]) for i in range(0, len(v), 3)]


def new_mesh(path):
    """The STL as a Bambu mesh: shared vertices, centred on its outline like Bambu Studio does.
    Returns the mesh's XML, its vertices, the centre it was moved from and its triangle count."""
    idx, verts, faces = {}, [], []
    try:
        tris = read_stl(path)
    except OSError as e:
        sys.exit('%s: %s. Nothing written' % (path, e.strerror or e))
    except ValueError:    # a word where a text STL has a number
        tris = []
    if not all(len(t) == 3 and all(math.isfinite(x) for p in t for x in p) for t in tris):
        sys.exit('%s has points that are not numbers (a broken STL), nothing written. Export it again' % path)
    for t in tris:
        f = []
        for p in t:
            if p not in idx:
                idx[p] = len(verts)
                verts.append(p)
            f.append(idx[p])
        if len(set(f)) == 3:
            faces.append(f)
    if not faces:
        sys.exit('%s has no triangles (an empty or broken STL), nothing written. Export it again' % path)
    lo, hi = box(verts)
    c = [(lo[k] + hi[k]) / 2 for k in range(3)]
    verts = [tuple(p[k] - c[k] for k in range(3)) for p in verts]
    xml = ('<mesh>\n    <vertices>\n' + ''.join('     <vertex x="%.9g" y="%.9g" z="%.9g"/>\n' % p for p in verts)
           + '    </vertices>\n    <triangles>\n' + ''.join('     <triangle v1="%d" v2="%d" v3="%d"/>\n' % tuple(f) for f in faces)
           + '    </triangles>\n   </mesh>')
    return xml, verts, c, len(faces)


HEAD = ('<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" '
        'xmlns:BambuStudio="http://schemas.bambulab.com/package/2021" xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06" requiredextensions="p">\n')
MODEL_REL = 'http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel'


def build(a, objects, joined, filament, down, settings, meshes, seams):
    """Write the .3mf: the files inside it laid out as Bambu Studio itself writes a new project
    (seen in an export from its 2.09 command line), with the settings from --settings-from."""
    stl = {os.path.splitext(os.path.basename(x))[0]: x for x in a.stls}
    bw, bh = bed_size(settings)
    n = len(objects)
    cols = max(1, round(n ** 0.5) + (1 if n ** 0.5 > round(n ** 0.5) else 0))
    found = re.search(r'"version":\s*"([^"]+)"', settings)
    version = found.group(1) if found else '02.07.01.57'
    today = time.strftime('%Y-%m-%d', time.gmtime())
    meta = [('Application', 'BambuStudio-' + version), ('BambuStudio:3mfVersion', '1'), ('Copyright', ''), ('CreationDate', today),
            ('Description', ''), ('Designer', ''), ('DesignerCover', ''), ('DesignerUserId', ''), ('License', ''),
            ('ModificationDate', today), ('Origin', ''), ('ProfileCover', ''), ('ProfileDescription', ''), ('ProfileTitle', ''), ('Title', '')]
    files = {
        '[Content_Types].xml': '<?xml version="1.0" encoding="UTF-8"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n'
                               ' <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n'
                               ' <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>\n'
                               ' <Default Extension="png" ContentType="image/png"/>\n <Default Extension="gcode" ContentType="text/x.gcode"/>\n</Types>\n',
    }
    resources, items, rels, ms_objects, plates, cuts = [], [], [], [], [], []
    next_id, source = 1, 0
    for i, (name, parts) in enumerate(objects):
        k = i + 1
        path = '3D/Objects/object_%d.model' % k
        sub, comps, ms_parts, pts, faces = [], [], [], [], 0
        for j, part in enumerate(parts):
            xml, verts, c, nf = meshes[part]
            mid = next_id
            next_id += 1
            sub.append('  <object id="%d" p:UUID="%04x%04x-81cb-4c03-9d28-80fed5dfa1dc" type="model">\n   %s\n  </object>\n' % (mid, k, j, xml))
            comps.append('    <component p:path="/%s" objectid="%d" p:UUID="%04x%04x-b206-40ff-9872-83e8017abed1" transform="%s"/>\n'
                         % (path, mid, k, j, fmt([1, 0, 0, 0, 1, 0, 0, 0, 1] + c)))
            pts += [tuple(p[m] + c[m] for m in range(3)) for p in verts]
            faces += nf
            # A part in a joined object carries its own filament; a part on its own takes the object's.
            ms_parts.append('    <part id="%d" subtype="normal_part" uuid="%s">\n      <metadata key="name" value="%s"/>\n'
                            '      <metadata key="matrix" value="%s"/>\n      <metadata key="source_file" value="%s"/>\n'
                            '      <metadata key="source_object_id" value="%d"/>\n      <metadata key="source_volume_id" value="0"/>\n'
                            '      <metadata key="source_offset_x" value="%.9g"/>\n      <metadata key="source_offset_y" value="%.9g"/>\n'
                            '      <metadata key="source_offset_z" value="%.9g"/>\n%s'
                            '      <mesh_stat face_count="%d" edges_fixed="0" degenerate_facets="0" facets_removed="0" facets_reversed="0" backwards_edges="0"/>\n    </part>\n'
                            % (mid, uuid.uuid4(), xml_attr(part), fmt([1, 0, 0, c[0], 0, 1, 0, c[1], 0, 0, 1, c[2], 0, 0, 0, 1]),
                               xml_attr(os.path.basename(stl[part])), source, c[0], c[1], c[2],
                               '      <metadata key="extruder" value="%d"/>\n' % filament.get(part, 1) if name in joined else '', nf))
            source += 1
        oid = next_id
        next_id += 1
        files[path] = HEAD + ' <metadata name="BambuStudio:3mfVersion">1</metadata>\n <resources>\n' + ''.join(sub) + ' </resources>\n <build/>\n</model>\n'
        rels.append(' <Relationship Target="/%s" Id="rel-%d" Type="%s"/>\n' % (path, k, MODEL_REL))
        resources.append('  <object id="%d" p:UUID="%08x-61cb-4c03-9d28-80fed5dfa1dc" type="model">\n   <components>\n%s   </components>\n  </object>\n'
                         % (oid, k, ''.join(comps)))
        # Turn the named face down, centre the object on its own plate and stand it on the plate.
        r = DOWN[down.get(name, '-z')]
        q = [(x * r[0] + y * r[3] + z * r[6], x * r[1] + y * r[4] + z * r[7], x * r[2] + y * r[5] + z * r[8]) for x, y, z in pts]
        lo, hi = box(q)
        if hi[0] - lo[0] > bw or hi[1] - lo[1] > bh:
            print('WARNING: %s is %.0f x %.0f mm, bigger than the %.0f x %.0f bed' % (name, hi[0] - lo[0], hi[1] - lo[1], bw, bh))
        cx, cy = bw / 2 + (i % cols) * bw * GAP, bh / 2 - (i // cols) * bh * GAP
        items.append('  <item objectid="%d" p:UUID="%08x-b1ec-4553-aec9-835e5b724bb4" transform="%s" printable="1"/>\n'
                     % (oid, oid, fmt(r + [cx - (lo[0] + hi[0]) / 2, cy - (lo[1] + hi[1]) / 2, -lo[2]])))
        ms_objects.append('  <object id="%d">\n    <metadata key="name" value="%s"/>\n%s    <metadata face_count="%d"/>\n%s  </object>\n'
                          % (oid, xml_attr(name), '' if name in joined else '    <metadata key="extruder" value="%d"/>\n' % filament.get(parts[0], 1),
                             faces, ''.join(ms_parts)))
        plates.append('  <plate>\n    <metadata key="plater_id" value="%d"/>\n    <metadata key="plater_name" value="%s"/>\n'
                      '    <metadata key="locked" value="false"/>\n    <metadata key="filament_map_mode" value="Auto For Flush"/>\n'
                      '    <metadata key="gcode_file" value=""/>\n    <model_instance>\n      <metadata key="object_id" value="%d"/>\n'
                      '      <metadata key="instance_id" value="0"/>\n      <metadata key="identify_id" value="%d"/>\n    </model_instance>\n  </plate>\n'
                      % (k, xml_attr(name), oid, 49 + k))
        cuts.append(' <object id="%d">\n  <cut_id id="0" check_sum="1" connectors_cnt="0"/>\n </object>\n' % k)
        print('plate %d: %-18s %.1f x %.1f x %.1f mm, %s down' % (k, name, hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2], down.get(name, '-z')))
        if name in joined:
            print('         parts: %s' % ', '.join('%s (filament %d)' % (part, filament.get(part, 1)) for part in parts))
        elif filament.get(name, 1) != 1:
            print('         filament %d' % filament[name])
        for part in parts:
            if part in seams:
                high = paint_3mf.reach(*seams[part], (r[2], r[5], r[8]))
                if high:
                    print('         %s: %s' % (part, high))
    files['3D/3dmodel.model'] = (HEAD + ''.join(' <metadata name="%s">%s</metadata>\n' % kv for kv in meta) + ' <resources>\n' + ''.join(resources)
                                 + ' </resources>\n <build p:UUID="%s">\n%s </build>\n</model>\n' % (uuid.uuid4(), ''.join(items)))
    files['3D/_rels/3dmodel.model.rels'] = ('<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
                                            + ''.join(rels) + '</Relationships>\n')
    files['Metadata/project_settings.config'] = settings
    files['Metadata/model_settings.config'] = ('<?xml version="1.0" encoding="UTF-8"?>\n<config>\n' + ''.join(ms_objects) + ''.join(plates)
                                               + '  <assemble>\n  </assemble>\n</config>\n')
    files['Metadata/cut_information.xml'] = '<?xml version="1.0" encoding="utf-8"?>\n<objects>\n' + ''.join(cuts) + '</objects>\n'
    files['Metadata/slice_info.config'] = ('<?xml version="1.0" encoding="UTF-8"?>\n<config>\n  <header>\n    <header_item key="X-BBL-Client-Type" value="slicer"/>\n'
                                           '    <header_item key="X-BBL-Client-Version" value="%s"/>\n  </header>\n</config>\n' % version)
    files['Metadata/filament_sequence.json'] = '{"plate_1":{"nozzle_sequence":[],"optimal_assignment":[],"sequence":[]}}'
    files['_rels/.rels'] = ('<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
                            ' <Relationship Target="/3D/3dmodel.model" Id="rel-1" Type="%s"/>\n</Relationships>\n' % MODEL_REL)
    # Write next to the target, then link it in: a crash leaves no half-written .3mf, and a file that
    # appeared since the check in main() is never overwritten.
    fd, tmp = tempfile.mkstemp(suffix='.3mf.tmp', dir=os.path.dirname(os.path.abspath(a.out)))
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as z:
            for name, data in files.items():
                z.writestr(name, data.encode() if isinstance(data, str) else data)
        os.link(tmp, a.out)
    except FileExistsError:
        sys.exit('%s exists: update its meshes instead of rebuilding it' % a.out)
    finally:
        os.remove(tmp)
    print('saved', a.out)


if __name__ == '__main__':
    main()
