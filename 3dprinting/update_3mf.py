"""Swap new STLs into a Bambu-format .3mf and keep everything the person set up in it.

The person tunes the project in their slicer: settings, orientation, copies, plates. So
a design round changes only the meshes. Each part whose source_file is the STL's name gets the new
mesh; transforms, settings, filaments and plates stay. See 3dprinting/rules.md.

Usage:
  python3 <kit>/3dprinting/update_3mf.py PROJECT.3mf --approved "<their words>" [--down PART=-y ...]
      [--seams seams.json] [--heights PART:OLD=NEW ...] a.stl b.stl ...

--approved "..."  the person's OK on the changed design, in their words, as in build_3mf.py. Required.

--custom-approved "..."  the person's words asking for G-code or a filament preset of their own.
                  Without it, a save that would add one is refused; what the project already has is
                  kept (3dprinting/rules.md, rule BAMBU-19).

--down PART=FACE  for a new part only: the face that goes on the plate, as in build_3mf.py. A part
                  already in the project keeps the turn it was given. PART must be one of the STLs.

--seams FILE      paint the seams the design asks for, as in build_3mf.py, in place of the seam paint
                  the parts in the file have now. Without it, every part keeps its own.

--heights PART:OLD=NEW   the end of PART's height range that was at OLD mm is at NEW mm now, worked out
                  from the design. For the ends this script warns about, in the same run or in one after
                  it. Both ends of a range at one height take it out.

- A changed part keeps its height ranges (colour bands, a finer stretch) and all their settings. Their
  ends move with the shape; one it can't place for sure gets a warning (heights_3mf.py).
- Layer heights set by hand stay as they are. Only their end moves to the part's new top, or the slicer
  would drop them all.
- A pause or a filament change on a changed part's plate stays at its height, with a warning.
- A changed part keeps its spot: the middle of its outline stays put and its bottom stays on the plate.
- A changed part keeps what is painted on it (seams, supports, color, fuzzy skin). Paint on a face
  that is gone, or moved more than 2 mm, is lost, with a warning (paint_3mf.py).
- An STL that matches no part becomes a new object on a new plate, named after it, on filament 1.
- A part that now sticks out over its plate's edge, or is bigger than the bed, gets a warning.
- On a plate that prints by object (the template does, on purpose), parts closer
  than the print head's clearance (extruder_clearance_max_radius, 68 mm) get a warning. A plate's own
  print order, set in the slicer, wins over the project's.
- When a new plate gives the plate grid a new column, every part moves with its plate.
- A part with no STL given is left alone and listed. So is an STL whose mesh hasn't changed.
- When no STL changed, the file is not written at all.
- Refuses while a slicer is running (any the kit knows, and the saved one; it may have the file
  open). When it can't tell (slicer.py), it updates anyway and says so. Backs the file up first.
- Refuses two STLs with the same file name: parts are matched by file name.
- Reads back every file it changed before saving, and refuses to save if one doesn't parse or the
  count of objects, parts, copies or plates isn't the one expected.
"""
import contextlib, json, math, os, re, shutil, stat, sys, tempfile, time, unicodedata, uuid, zipfile
import xml.parsers.expat
import xml.etree.ElementTree as ET

import heights_3mf
import paint_3mf
import slicer
from build_3mf import DOWN, GAP, approved, no_custom, zip_entries, bed_size, box, fmt, new_mesh, part_names, xml_attr, xml_text

IDENTITY = '1 0 0 0 1 0 0 0 1 0 0 0'


def attrs(tag):
    return dict(re.findall(r'([\w:]+)="([^"]*)"', tag))


def plain(name):
    """A name to compare: a Mac may write an accent as a letter of its own."""
    return unicodedata.normalize('NFC', name)


def file_name(path):
    return plain(os.path.basename(path))


def part_name(path):
    return os.path.splitext(file_name(path))[0]


def apply(m, p, move=True):
    """A point times a 3MF transform (12 numbers, rows of a 4x3 matrix)."""
    t = m[9:12] if move else (0, 0, 0)
    return tuple(p[0] * m[k] + p[1] * m[3 + k] + p[2] * m[6 + k] + t[k] for k in range(3))


def mesh_verts(text, mid):
    body = re.search(r'<object id="%s"[^>]*>\s*<mesh>(.*?)</mesh>' % mid, text, re.S).group(1)
    return [tuple(map(float, m)) for m in re.findall(r'<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"', body)]


def mesh_tris(body):
    """The triangles of a mesh's XML, each as three points."""
    v = [tuple(map(float, m)) for m in re.findall(r'<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"', body)]
    return [(v[int(a)], v[int(b)], v[int(c)]) for a, b, c in re.findall(r'<triangle v1="(\d+)" v2="(\d+)" v3="(\d+)"', body)]


def same_mesh(a, b, tol=1e-4):
    """Two lists of triangles are the same mesh, in any order, within tol mm. Bambu Studio keeps
    32-bit numbers, so a mesh read back from its file differs from the STL in the last digits."""
    if len(a) != len(b):
        return False

    def order(tris):
        out = []
        for t in tris:
            r = [tuple(round(x, 3) for x in p) for p in t]
            i = r.index(min(r))  # start at the smallest corner, keep the winding
            out.append((r[i:] + r[:i], tuple(t[i:]) + tuple(t[:i])))
        return [t for _, t in sorted(out)]
    return all(abs(x - y) <= tol for ta, tb in zip(order(a), order(b)) for pa, pb in zip(ta, tb) for x, y in zip(pa, pb))


def spacing_check(settings, blocks, plate_of, boxes, items, names, world, old_meshes):
    """Printing by object, the head prints one part to the top before the next, so parts on one plate
    need the head's clearance between them. The check uses outlines (boxes), which are never smaller
    than the part, so it may warn where Bambu Studio's own check would pass, but never misses one."""
    seq = re.search(r'"print_sequence":\s*"([^"]*)"', settings)
    seq = seq.group(1) if seq else 'by layer'  # Bambu Studio's default
    # A plate's own print order (set in Bambu Studio) wins over the project's: a plate can be
    # "by layer" in a "by object" project.
    by_object = set()
    for k, body in enumerate(blocks):
        own = re.search(r'key="print_sequence" value="([^"]*)"', body)
        if (own.group(1) if own else seq) == 'by object':
            by_object.add(k)
    if not by_object:
        return
    r = re.search(r'"extruder_clearance_max_radius":\s*"([^"]*)"', settings) or re.search(r'"extruder_clearance_radius":\s*"([^"]*)"', settings)
    if not r:
        print('WARNING: printing by object, but the project has no extruder clearance setting, so part spacing was not checked')
        return
    clear = float(r.group(1))
    seen, on_plate = {}, {}
    for _, a in items:
        oid = a['objectid']
        n = seen[oid] = seen.get(oid, -1) + 1
        k = plate_of.get((oid, n))
        if k not in by_object or oid not in names:
            continue
        if (oid, n) not in boxes:
            boxes[(oid, n)] = world(oid, list(map(float, a.get('transform', IDENTITY).split())), old_meshes(oid))
        on_plate.setdefault(k, []).append((oid, n))
    for k, copies in sorted(on_plate.items()):
        for i, c1 in enumerate(copies):
            for c2 in copies[i + 1:]:
                (l1, h1), (l2, h2) = boxes[c1], boxes[c2]
                gap = math.hypot(*(max(0, l2[j] - h1[j], l1[j] - h2[j]) for j in range(2)))
                if gap < clear:
                    print('WARNING: plate %d: %s and %s are %.0f mm apart; printing by object needs %.0f mm. '
                          'Move them apart in the slicer' % (k + 1, names[c1[0]], names[c2[0]], gap, clear))


def local(el):
    return el.tag.rsplit('}', 1)[-1]


def counts(model, ms):
    """How many objects, parts, copies (build items) and plates the project holds, read as XML."""
    m, c = ET.fromstring(model.encode()), ET.fromstring(ms.encode())
    return {'objects': sum(1 for e in c if local(e) == 'object'),
            'parts': sum(1 for e in c.iter() if local(e) == 'part'),
            'copies': sum(1 for e in m.iter() if local(e) == 'item'),
            'plates': sum(1 for e in c if local(e) == 'plate')}


def check_xml(files, orig, new_names):
    """Every changed XML file parses, and the counts are the old ones plus one of each per new part.
    Returns the problems; the caller refuses to save on any."""
    out = []
    for n, text in files.items():
        if isinstance(text, str) and text != orig.get(n) and n != 'Metadata/project_settings.config':
            try:
                ET.fromstring(text.encode())
            except ET.ParseError as e:
                out.append('%s does not parse: %s' % (n, e))
    if out:
        return out
    before = counts(orig['3D/3dmodel.model'], orig['Metadata/model_settings.config'])
    after = counts(files['3D/3dmodel.model'], files['Metadata/model_settings.config'])
    for k in before:
        if after[k] != before[k] + len(new_names):
            out.append('%d %s, expected %d' % (after[k], k, before[k] + len(new_names)))
    names = [e.get('value') for o in ET.fromstring(files['Metadata/model_settings.config'].encode())
             if local(o) == 'object' for e in o if local(e) == 'metadata' and e.get('key') == 'name']
    out += ['no object named %s' % n for n in new_names if n not in names]
    return out


def refuse_if_slicer_open(path):
    """Stops the run while any slicer is running: every known one, and the saved pick (slicer.py).
    Writing under an open project loses the person's newest changes when they save it again. Any
    running slicer counts: one they opened the file in has no path in its command line. When it
    can't tell (off a Mac, or the process list can't be read), it goes on and says so."""
    try:
        busy = slicer.running()
    except slicer.CannotCheck as e:
        print("note: can't tell whether a slicer is running (%s). Updating %s anyway, after a backup. "
              "Tell the person: if a slicer has it open, don't save there; open the file again.%s"
              % (e, path, ' To check next time: %s.' % e.fix if e.fix else ''))
        return
    if busy:
        sys.exit('%s is running and may have %s open. Ask the person to save and quit it first.'
                 % (slicer.show_running(busy), path))


def read_3mf(path):
    """The zip's file names in order, and each file: text for the XML and config files, else bytes."""
    try:
        if not stat.S_ISREG(os.stat(path).st_mode):   # a FIFO would hold the tool until something writes to it
            sys.exit("%s isn't a file, so it isn't a .3mf. Not opened" % path)
    except OSError as e:
        sys.exit('%s: %s. Not opened' % (path, e.strerror or e))
    try:
        with zipfile.ZipFile(path) as z:
            order = [i.filename for i in zip_entries(z, path)]
            files = {n: z.read(n).decode() if n.endswith(('.model', '.config', '.xml', '.rels')) else z.read(n) for n in order}
    except (zipfile.BadZipFile, UnicodeDecodeError) as e:   # not a zip, one that lies about its files, or not UTF-8
        sys.exit('%s is not a .3mf a slicer wrote (%s). Not opened' % (path, e))
    missing = [n for n in NEEDED if n not in files]
    if missing:
        sys.exit('%s is not a .3mf Bambu Studio wrote: it has no %s. Not opened' % (path, ', '.join(missing)))
    for n, text in files.items():
        problem = text_problem(n, text) if isinstance(text, str) else None
        if problem:
            sys.exit('%s is not a .3mf Bambu Studio wrote: its %s %s. Not opened' % (path, n, problem))
    return order, files


def text_problem(name, text):
    """What is wrong with one text file of the project, or None. The tools find what they need in the
    XML by pattern, so every tag must close and no "<" may hide in a comment, CDATA or a declaration:
    a .3mf made to break that could hold a tool for hours, or expand one entity into gigabytes."""
    if name == 'Metadata/project_settings.config':
        try:
            return None if isinstance(json.loads(text), dict) else "isn't a JSON object"
        except (ValueError, RecursionError):    # RecursionError: nested too deep to read
            return "isn't JSON"
    body = text.lstrip('\ufeff \t\r\n')
    if not body.startswith('<'):
        return None    # a config file Bambu Studio writes as plain text
    if '<!' in body or '<?' in body[2:]:
        return 'holds a comment, a declaration or an instruction, which Bambu Studio never writes'
    try:
        xml.parsers.expat.ParserCreate().Parse(body, True)
    except (xml.parsers.expat.ExpatError, ValueError) as e:
        return "isn't XML that reads (%s)" % e
    return None


@contextlib.contextmanager
def bambu_only(path):
    """Stops with a plain message, not a traceback, when a file of the project doesn't hold what
    Bambu Studio writes there: a missing name, a number that isn't one, a part that isn't listed."""
    try:
        yield
    except (ValueError, AttributeError, KeyError, IndexError, TypeError) as e:
        sys.exit('%s is not a .3mf Bambu Studio wrote (%s: %s), so it is left as is'
                 % (path, type(e).__name__, e))


NEEDED = ('3D/3dmodel.model', 'Metadata/model_settings.config', 'Metadata/project_settings.config')


def save_3mf(path, order, files, custom=''):
    """Backs the project up, then writes the files in this order. Returns the backup's path.
    The backup is taken just before the file changes, and only when it does. It goes in a
    .backups/ folder next to the project, so it lasts until the person deletes it.
    Every script that changes a .3mf saves through here, so none adds G-code or a custom filament
    the person didn't ask for (custom: their words asking for it; rule BAMBU-19). What the file on
    disk already holds is kept."""
    def settings(held):
        try:
            return json.loads(held.get('Metadata/project_settings.config') or '')
        except (ValueError, RecursionError, TypeError):
            return None
    no_custom(settings(files), path + ', not saved', custom, settings(read_3mf(path)[1]))
    backups = os.path.join(os.path.dirname(os.path.realpath(path)), '.backups')
    if os.path.islink(backups):     # a project from elsewhere could aim the copy at another folder
        sys.exit("%s is a link, so the backup isn't made there and %s isn't changed. Delete the link "
                 "and run this again" % (backups, path))
    try:
        os.makedirs(backups, exist_ok=True)
    except OSError as e:            # a file by that name, say
        sys.exit("can't make the backup folder %s (%s), so %s isn't changed" % (backups, e.strerror or e, path))
    stem = os.path.join(backups, '%s-%s' % (os.path.splitext(os.path.basename(path))[0], time.strftime('%Y%m%d-%H%M%S')))
    # Never over an older backup: two updates in one second, or a file of the same name elsewhere.
    backup, n = stem + '.3mf', 1
    while os.path.lexists(backup):     # a link there, even one to nothing, is taken too
        n += 1
        backup = '%s-%d.3mf' % (stem, n)
    shutil.copy2(path, backup)
    full = os.path.realpath(path)    # a link stays a link, and the file it names gets the update
    # A name of its own, made new: a fixed "<name>.tmp" a project brought as a link would aim the
    # write at another file.
    fd, tmp = tempfile.mkstemp(prefix=os.path.basename(full) + '.', suffix='.tmp', dir=os.path.dirname(full))
    try:
        with os.fdopen(fd, 'wb') as f, zipfile.ZipFile(f, 'w', zipfile.ZIP_DEFLATED) as z:
            for n in order:
                z.writestr(n, files[n])
        os.chmod(tmp, os.stat(full).st_mode & 0o777)
        os.replace(tmp, full)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    return backup


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    path, stls, down, ok, custom, seams, pinned = sys.argv[1], [], {}, '', '', '', {}
    args = iter(sys.argv[2:])
    for a in args:
        if a == '--approved':
            ok = next(args, '')
        elif a == '--custom-approved':
            custom = next(args, '')
        elif a == '--seams':
            seams = next(args, '')
            if not seams:
                sys.exit('--seams: name the seams file after it')
        elif a == '--heights':
            m = re.fullmatch(r'(.+):(-?[\d.]+)=(-?[\d.]+)', next(args, ''))
            try:
                pinned.setdefault(plain(m.group(1)), {})[float(m.group(2))] = float(m.group(3))
            except (AttributeError, ValueError):
                sys.exit('--heights: write it as PART:OLD=NEW, for example rear_fender:29.4=31.4')
        elif a == '--down':
            part, _, face = next(args, '').partition('=')
            if face not in DOWN:
                sys.exit('--down: write it as PART=FACE, where FACE is one of %s' % ' '.join(DOWN))
            down[plain(part)] = face
        else:
            stls.append(a)
    approved(ok)
    known = [plain(x) for x in part_names(stls)]
    for part in down:
        if part not in known:
            sys.exit('--down %s: no part named %s. The parts are: %s' % (part, part, ', '.join(known)))
    lines = {plain(k): v for k, v in paint_3mf.read_seams(seams).items()} if seams else {}
    refuse_if_slicer_open(path)
    order, files = read_3mf(path)
    with bambu_only(path):
        orig = dict(files)
        model, ms = files['3D/3dmodel.model'], files['Metadata/model_settings.config']
        comps = {}  # object id -> its components: (tag, attrs)
        for oid, body in re.findall(r'<object id="(\d+)"[^>]*>\s*<components>(.*?)</components>', model, re.S):
            comps[oid] = [(c, attrs(c)) for c in re.findall(r'<component [^>]*/>', body)]
        items = [(t, attrs(t)) for t in re.findall(r'<item [^>]*/>', model)]
        names = {oid: xml_text(re.search(r'key="name" value="([^"]*)"', body).group(1)) for oid, body in re.findall(r'<object id="(\d+)">(.*?)</object>', ms, re.S)}

        def world(oid, item_m, meshes):
            pts = []
            for tag, a in comps[oid]:
                cm = list(map(float, a.get('transform', IDENTITY).split()))
                pts += [apply(item_m, apply(cm, v)) for v in meshes[a['objectid']]]
            return box(pts)

        def old_meshes(oid):
            return {a['objectid']: mesh_verts(files[a['p:path'].lstrip('/')], a['objectid']) for _, a in comps[oid]}

        def upward(oid, a):
            """The direction in a component's own mesh that points up from the plate, as long as its scale that way."""
            im = next((list(map(float, x.get('transform', IDENTITY).split())) for _, x in items if x['objectid'] == oid), [1, 0, 0, 0, 1, 0, 0, 0, 1])
            cm = list(map(float, a.get('transform', IDENTITY).split()))
            return tuple(sum(cm[3 * k + j] * im[3 * j + 2] for j in range(3)) for k in range(3))

        in_project = [part_name(xml_text(f)) for f in re.findall(r'key="source_file" value="([^"]*)"', ms)]
        for part in lines:
            if part not in known + in_project:
                sys.exit('--seams %s: no part named %s. The parts are: %s' % (seams, part, ', '.join(sorted(set(known + in_project)))))

        for part in lines:
            if part not in known:
                print('no STL given, seams left as they are: %s' % part)

        # Which parts each STL replaces, by the file name in source_file.
        edits, used = {}, set()  # (object id, part id) -> (stl, offset)
        for oid, body in re.findall(r'<object id="(\d+)">(.*?)</object>', ms, re.S):
            for pid, pbody in re.findall(r'<part id="(\d+)"[^>]*>(.*?)</part>', body, re.S):
                sf = re.search(r'key="source_file" value="([^"]*)"', pbody)
                stl = next((s for s in stls if sf and file_name(xml_text(sf.group(1))) == file_name(s)), None)
                if stl:
                    o = [float((re.search(r'key="source_offset_%s" value="([^"]*)"' % k, pbody) or [0, 0])[1]) for k in 'xyz']
                    edits[(oid, pid)] = (stl, o)
                    used.add(stl)
        for oid in dict.fromkeys([a['objectid'] for _, a in items] + [oid for oid, _ in edits]):
            if oid in names and not all('p:path' in a for _, a in comps.get(oid, [('', {})])):
                sys.exit('%s keeps the mesh of %s inside %s, not in a file of its own, so it can\'t be updated. Nothing written. '
                         'Ask the person to open it in Bambu Studio and save it as a project' % (path, names[oid], '3D/3dmodel.model'))
        # An STL whose mesh is already in the project, at the same place in its own frame, changes nothing.
        matched, objs = set(used), {oid for oid, _ in edits}
        meshes = {s: new_mesh(s) for s in used}
        changed = set()  # the objects with a mesh that differs; the others in edits only get new paint
        paints = {}  # (mesh file, part id) -> its new paint and what to say about it. Copies share a mesh.
        for (oid, pid), (stl, o) in list(edits.items()):
            a = next(a for _, a in comps[oid] if a['objectid'] == pid)
            old = re.search(r'<object id="%s"[^>]*>\s*<mesh>(.*?)</mesh>' % pid, files[a['p:path'].lstrip('/')], re.S).group(1)
            xml, verts, c, nf = meshes[stl]
            part = part_name(stl)
            same = all(abs(c[k] - o[k]) < 1e-4 for k in range(3)) and same_mesh(mesh_tris(old), mesh_tris(xml))
            if same and part not in lines:
                del edits[(oid, pid)]
                continue
            if not same:
                changed.add(oid)
            key = (a['p:path'], pid)
            if key not in paints:
                paints[key] = paint_3mf.repaint(part, old, o, xml, c, upward(oid, a), lines.get(part))
            if same and paint_3mf.same_seams(old, xml, paints[key][0]):
                del edits[(oid, pid)]
        used = {stl for stl, _ in edits.values()}
        for s in sorted(matched - used):
            print('unchanged: %s' % os.path.basename(s))
        for oid, name in names.items():
            if oid in comps and oid not in objs:
                print('no STL given, left as is: %s' % name)
        if not edits and not pinned and not [s for s in stls if s not in matched]:
            print('nothing changed: %s is left as is' % path)
            return
        touched = sorted({oid for oid, _ in edits}, key=int)
        before = {oid: [world(oid, list(map(float, a.get('transform', IDENTITY).split())), old_meshes(oid)) for _, a in items if a['objectid'] == oid] for oid in touched}

        faces, said = {}, set()
        for (oid, pid), (stl, o) in edits.items():
            xml, verts, c, nf = meshes[stl]
            d = [c[k] - o[k] for k in range(3)]
            tag, a = next((t, a) for t, a in comps[oid] if a['objectid'] == pid)
            fname = a['p:path'].lstrip('/')
            painted = paints[(a['p:path'], pid)]
            if painted:
                xml = paint_3mf.with_paint(xml, painted[0])
                if (fname, pid) not in said:
                    said.add((fname, pid))
                    for line in painted[1]:
                        print(line if line.startswith('WARNING') else '%s: %s' % (os.path.splitext(os.path.basename(stl))[0], line))
            files[fname] = re.sub(r'(<object id="%s"[^>]*>\s*)<mesh>.*?</mesh>' % pid, lambda g: g.group(1) + xml, files[fname], count=1, flags=re.S)
            # The mesh is re-centred on its own outline, so the component moves by the same amount
            # and the part ends up where the old STL put it.
            cm = list(map(float, a.get('transform', IDENTITY).split()))
            cm[9:12] = [cm[9 + k] + apply(cm, d, move=False)[k] for k in range(3)]
            new_tag = re.sub(r'transform="[^"]*"', 'transform="%s"' % fmt(cm), tag) if 'transform=' in tag else tag.replace('/>', ' transform="%s"/>' % fmt(cm))
            model = model.replace(tag, new_tag)
            comps[oid] = [(new_tag, attrs(new_tag)) if t == tag else (t, x) for t, x in comps[oid]]
            faces[(oid, pid)] = (c, d, nf)

        def fix_part(oid):
            def f(g):
                pid, body = g.group(1), g.group(2)
                if (oid, pid) not in faces:
                    return g.group(0)
                c, d, nf = faces[(oid, pid)]

                def matrix(m):
                    a = list(map(float, m.group(1).split()))
                    for k in range(3):
                        a[4 * k + 3] += sum(a[4 * k + j] * d[j] for j in range(3))
                    return 'key="matrix" value="%s"' % fmt(a)
                body = re.sub(r'key="matrix" value="([^"]*)"', matrix, body)
                for k, axis in enumerate('xyz'):
                    body = re.sub(r'(key="source_offset_%s" value=")[^"]*"' % axis, lambda m: m.group(1) + '%.9g"' % c[k], body)
                body = re.sub(r'(<mesh_stat face_count=")\d+"', lambda m: m.group(1) + '%d"' % nf, body)
                return g.group(0).replace(g.group(2), body)
            return f

        def fix_object(g):
            oid, body = g.group(1), g.group(2)
            if oid not in touched:
                return g.group(0)
            body = re.sub(r'<part id="(\d+)"[^>]*>(.*?)</part>', fix_part(oid), body, flags=re.S)
            # Bambu Studio counts only the model parts here, not modifiers (seen in a project with modifiers).
            total = sum(int(n) for n in re.findall(r'<part id="\d+" subtype="normal_part"[^>]*>.*?<mesh_stat face_count="(\d+)"', body, re.S))
            body = re.sub(r'<metadata face_count="\d+"/>', '<metadata face_count="%d"/>' % total, body, count=1)
            return '<object id="%s">%s</object>' % (oid, body)
        ms = re.sub(r'<object id="(\d+)">(.*?)</object>', fix_object, ms, flags=re.S)

        # Keep each copy's outline centred where it was, with its bottom at the old height.
        bw, bh = bed_size(files['Metadata/project_settings.config'])
        # Which plate each copy is on, to warn when a part grows over its plate's edge.
        plate_of, blocks = {}, re.findall(r'<plate>(.*?)</plate>', ms, re.S)
        for k, body in enumerate(blocks):
            for o, i in re.findall(r'key="object_id" value="(\d+)"/>\s*<metadata key="instance_id" value="(\d+)"', body):
                plate_of[(o, int(i))] = k
        cols0 = math.ceil(math.sqrt(len(blocks) or 1))
        boxes = {}  # (object id, copy) -> its outline on the plate after this run
        for oid in touched:
            copies = [(t, a) for t, a in items if a['objectid'] == oid]
            for n, ((tag, a), (olo, ohi)) in enumerate(zip(copies, before[oid])):
                im = list(map(float, a.get('transform', IDENTITY).split()))
                lo, hi = world(oid, im, {a2['objectid']: meshes[edits[(oid, a2['objectid'])][0]][1] if (oid, a2['objectid']) in edits else old_meshes(oid)[a2['objectid']] for _, a2 in comps[oid]})
                shift = [(olo[0] + ohi[0] - lo[0] - hi[0]) / 2, (olo[1] + ohi[1] - lo[1] - hi[1]) / 2, olo[2] - lo[2]]
                shift = [0 if abs(v) < 1e-6 else v for v in shift]  # float noise when nothing changed
                im[9:12] = [im[9 + k] + shift[k] for k in range(3)]
                new_tag = re.sub(r'transform="[^"]*"', 'transform="%s"' % fmt(im), tag)
                model = model.replace(tag, new_tag)
                size = lambda l, h: 'x'.join('%.1f' % (h[k] - l[k]) for k in range(3))
                if oid in changed:
                    print('new mesh: %-18s %s mm -> %s mm' % (names.get(oid, oid), size(olo, ohi), size(lo, hi)))
                else:
                    print('same mesh, new seam paint: %s' % names.get(oid, oid))
                lo, hi = [lo[k] + shift[k] for k in range(3)], [hi[k] + shift[k] for k in range(3)]
                boxes[(oid, n)] = (lo, hi)
                k = plate_of.get((oid, n))
                if hi[0] - lo[0] > bw or hi[1] - lo[1] > bh:
                    print('WARNING: %s is now bigger than the %.0f x %.0f bed' % (names.get(oid, oid), bw, bh))
                elif k is not None:
                    ox, oy = (k % cols0) * bw * GAP, -(k // cols0) * bh * GAP
                    if lo[0] < ox - 1e-3 or hi[0] > ox + bw + 1e-3 or lo[1] < oy - 1e-3 or hi[1] > oy + bh + 1e-3:
                        print('WARNING: %s now sticks out over the edge of plate %d. Move it in the slicer'
                              % (names.get(oid, oid), k + 1))

        spacing_check(files['Metadata/project_settings.config'], blocks, plate_of, boxes, items, names, world, old_meshes)

        # New STLs: a new object on a new plate each, laid out like build_3mf.py does.
        ids = [int(i) for t in files.values() if isinstance(t, str) for i in re.findall(r'<object id="(\d+)"', t)]
        nums = [int(n) for n in re.findall(r'3D/Objects/object_(\d+)\.model', ' '.join(files))]
        plates = len(re.findall(r'<plate>', ms))
        new = [s for s in stls if s not in matched]
        cols = math.ceil(math.sqrt(plates + len(new)))
        if new and plates and cols != cols0:
            # The grid gets a new column, so Bambu Studio puts plate 2 onwards somewhere else.
            # Each part moves with its plate, so it keeps its spot on the plate.
            count, moved = {}, set()
            for tag in re.findall(r'<item [^>]*/>', model):
                oid = attrs(tag)['objectid']
                n = count[oid] = count.get(oid, -1) + 1
                k = plate_of.get((oid, n))
                if k is None:
                    continue
                dx = (k % cols - k % cols0) * bw * GAP
                dy = -(k // cols - k // cols0) * bh * GAP
                if dx or dy:
                    im = list(map(float, attrs(tag).get('transform', IDENTITY).split()))
                    im[9:11] = [im[9] + dx, im[10] + dy]
                    model = model.replace(tag, re.sub(r'transform="[^"]*"', 'transform="%s"' % fmt(im), tag), 1)
                    moved.add(k + 1)
            if moved:
                print('plates now in %d columns: moved plate %s along with its parts' % (cols, ', '.join(map(str, sorted(moved)))))
        ident = max([int(i) for i in re.findall(r'key="identify_id" value="(\d+)"', ms)] or [100])
        template = next((t for n, t in sorted(files.items()) if re.fullmatch(r'3D/Objects/[^/]+\.model', n) and '<mesh>' in t), None)
        if new and not template:
            sys.exit('%s has no part with a mesh file of its own to add the new ones like. Nothing written. Make the project '
                     'again with build_3mf.py' % path)
        for part in down:
            if part not in [part_name(s) for s in new]:
                print('--down %s: %s is already in the project and keeps its turn' % (part, part))
        for s in new:
            name = part_name(s)
            xml, verts, c, nf = new_mesh(s)
            if lines.get(name):
                r = DOWN[down.get(name, '-z')]
                painted, said = paint_3mf.repaint(name, '', c, xml, c, (r[2], r[5], r[8]), lines[name])
                xml = paint_3mf.with_paint(xml, painted)
                for line in said:
                    print('%s: %s' % (name, line))
            lo, hi = box(verts)
            mid, wid, num, k = max(ids) + 1, max(ids) + 2, max(nums, default=0) + 1, plates
            ids += [mid, wid]
            nums.append(num)
            fname = '3D/Objects/object_%d.model' % num
            files[fname] = re.sub(r'<object id="\d+"([^>]*)>(\s*)<mesh>.*?</mesh>',
                                  lambda g: '<object id="%d"%s>%s%s' % (mid, re.sub(r'p:UUID="[^"]*"', 'p:UUID="%s"' % uuid.uuid4(), g.group(1)).replace('type="other"', 'type="model"'), g.group(2), xml), template, count=1, flags=re.S)
            # The template file can also hold a modifier's mesh. Keep only the new part's object, or the
            # modifier comes along with an id another file already uses.
            files[fname] = re.sub(r'\s*<object id="(\d+)"[^>]*>.*?</object>',
                                  lambda g: g.group(0) if g.group(1) == str(mid) else '', files[fname], flags=re.S)
            order.append(fname)
            px, py = bw / 2 + (k % cols) * bw * GAP, bh / 2 - (k // cols) * bh * GAP
            model = model.replace(' </resources>', '  <object id="%d" p:UUID="%s" type="model">\n   <components>\n    <component p:path="/%s" objectid="%d" p:UUID="%s" transform="%s"/>\n   </components>\n  </object>\n </resources>'
                                  % (wid, uuid.uuid4(), fname, mid, uuid.uuid4(), fmt([1, 0, 0, 0, 1, 0, 0, 0, 1] + c)), 1)
            # The turn works on the part as drawn (mesh plus c); then its outline is centred and its bottom set on the plate.
            r = DOWN[down.get(name, '-z')]
            q = [tuple((x + c[0]) * r[k] + (y + c[1]) * r[3 + k] + (z + c[2]) * r[6 + k] for k in range(3)) for x, y, z in verts]
            qlo, qhi = box(q)
            model = model.replace(' </build>', '  <item objectid="%d" p:UUID="%s" transform="%s" printable="1"/>\n </build>'
                                  % (wid, uuid.uuid4(), fmt(r + [px - (qlo[0] + qhi[0]) / 2, py - (qlo[1] + qhi[1]) / 2, -qlo[2]])), 1)
            lo, hi = qlo, qhi
            rels, rel = files['3D/_rels/3dmodel.model.rels'], num
            while 'Id="rel-%d"' % rel in rels:
                rel += 1
            files['3D/_rels/3dmodel.model.rels'] = rels.replace('</Relationships>', ' <Relationship Target="/%s" Id="rel-%d" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>\n</Relationships>' % (fname, rel))
            part = ('  <object id="%d">\n    <metadata key="name" value="%s"/>\n    <metadata key="extruder" value="1"/>\n    <metadata face_count="%d"/>\n'
                    '    <part id="%d" subtype="normal_part">\n      <metadata key="name" value="%s"/>\n      <metadata key="matrix" value="%s"/>\n'
                    '      <metadata key="source_file" value="%s"/>\n      <metadata key="source_object_id" value="0"/>\n      <metadata key="source_volume_id" value="0"/>\n'
                    '      <metadata key="source_offset_x" value="%.9g"/>\n      <metadata key="source_offset_y" value="%.9g"/>\n      <metadata key="source_offset_z" value="%.9g"/>\n'
                    '      <mesh_stat face_count="%d" edges_fixed="0" degenerate_facets="0" facets_removed="0" facets_reversed="0" backwards_edges="0"/>\n    </part>\n  </object>\n'
                    % (wid, xml_attr(name), nf, mid, xml_attr(os.path.basename(s)), fmt([1, 0, 0, c[0], 0, 1, 0, c[1], 0, 0, 1, c[2], 0, 0, 0, 1]),
                       xml_attr(os.path.basename(s)), c[0], c[1], c[2], nf))
            ident += 11
            plate = ('  <plate>\n    <metadata key="plater_id" value="%d"/>\n    <metadata key="plater_name" value="%s"/>\n    <metadata key="locked" value="false"/>\n'
                     '    <metadata key="filament_map_mode" value="Auto For Flush"/>\n    <metadata key="gcode_file" value=""/>\n    <model_instance>\n'
                     '      <metadata key="object_id" value="%d"/>\n      <metadata key="instance_id" value="0"/>\n      <metadata key="identify_id" value="%d"/>\n'
                     '    </model_instance>\n  </plate>\n' % (k + 1, xml_attr(name), wid, ident))
            ms = ms.replace('  <plate>', part + '  <plate>', 1)
            ms = re.sub(r'(?=  <assemble>|</config>)', lambda g: plate, ms, count=1)
            if 'Metadata/cut_information.xml' in files:
                cut = files['Metadata/cut_information.xml']
                n = len(re.findall(r'<object id=', cut)) + 1
                files['Metadata/cut_information.xml'] = cut.replace('</objects>', ' <object id="%d">\n  <cut_id id="0" check_sum="1" connectors_cnt="0"/>\n </object>\n</objects>' % n)
            plates += 1
            print('new part:  %-18s %s mm, plate %d, filament 1, %s down' % (name, 'x'.join('%.1f' % (hi[j] - lo[j]) for j in range(3)), k + 1, down.get(name, '-z')))

        files['3D/3dmodel.model'], files['Metadata/model_settings.config'] = model, ms
        # Brim ears are points the person put in place, kept as they are.
        ears = files.get('Metadata/brim_ear_points.txt', b'').decode('utf-8', 'replace')
        ears = {int(n) for n, row in re.findall(r'^object_id=(\d+)\|(.*)$', ears, re.M) if row.strip()}
        for n, (oid, name) in enumerate(heights_3mf.objects(orig), 1):
            if n in ears and oid in changed:
                print('WARNING: %s has brim ears put on by hand, left where they were. Tell the person: check them in the slicer' % name)
        # A name the XML can't hold, or an insertion point that wasn't found (Bambu Studio changed its
        # spacing), leaves a file Bambu Studio can't open. Read it all back before anything is written.
        problems = check_xml(files, orig, [part_name(s) for s in new])
        if not problems:
            own = {plain(n): n for n in names.values()}
            said, problems, ranges = heights_3mf.update(files, orig, changed, {own.get(k, k): v for k, v in pinned.items()})
            for line in said:
                print(line)
            if problems:
                sys.exit('not saved, %s is left as is. Work the heights out from the design and pass them with --heights PART:OLD=NEW:\n  %s'
                         % (path, '\n  '.join(problems)))
            problems = heights_3mf.lost(files, orig, ranges)
        if problems:
            sys.exit('not saved, %s is left as is: the updated project does not read back right:\n  %s'
                     % (path, '\n  '.join(problems)))
    backup = save_3mf(path, order, files, custom)
    print('saved %s (backup: %s)' % (path, backup))


if __name__ == '__main__':
    main()
