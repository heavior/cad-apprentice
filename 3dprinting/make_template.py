"""Make the empty Bambu-format template project from one of the person's tuned projects.

The person tunes the printer, print and filament settings in a project, then wants them as the start
of every new one. The template keeps only the global settings, one empty plate and
no parts, so per-part settings (a brim on one part, no supports on another) don't carry over.
build_3mf.py takes its settings from the template unless --settings-from names another project.

The template is kept unpacked, as the folder 3dprinting/template_3mf/: the files of a .3mf without
the zip around them, so the kit holds no binary file. FROM and OTHER can be a .3mf or such a folder.

Usage:
  python3 <kit>/3dprinting/make_template.py <project>/<p>.3mf [OUT] [--slots "NAME=#RRGGBB,..."]
OUT defaults to 3dprinting/template_3mf/. An OUT ending in .3mf gets a zipped project instead, so
  python3 <kit>/3dprinting/make_template.py <kit>/3dprinting/template_3mf template.3mf
packs the template back into one file. --slots sets the template's filaments, for when FROM has
the wrong ones: each the slicer's preset as installed and its colour, as build_3mf.py --slots does
("PLA Basic=#000000,PETG HF=#FFFFFF": filament 1 is Bambu PLA Basic, filament 2 Bambu PETG HF).
--filament N=OTHER.3mf:M puts filament M of OTHER.3mf into slot N (both counted from 1); only for a
project the person names for it, never one of their older projects picked for its filaments
(rule BAMBU-14).
A template holds only the slicer's own presets: settings with changed G-code, or a filament built on
another preset than the one it is named after, are refused (rule BAMBU-19) unless
--custom-approved "<the person's words asking for them>" is given.
"""
import glob, json, os, re, shutil, sys, zipfile

import slicer
from build_3mf import no_custom, plain_file, zip_entries

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(HERE, 'template_3mf')
# The model file Bambu Studio writes, with no objects in it.
EMPTY = '<resources>\n </resources>\n <build/>'
PLATE = ('<config>\n  <plate>\n    <metadata key="plater_id" value="1"/>\n    <metadata key="plater_name" value=""/>\n'
         '    <metadata key="locked" value="false"/>\n    <metadata key="filament_map_mode" value="Auto For Flush"/>\n'
         '    <metadata key="gcode_file" value=""/>\n  </plate>\n</config>\n')
# Per-filament values that belong to the slot, not the filament: the spool colour and the nozzle it
# feeds. A swapped filament keeps them. The flush (purge) table goes by colour, and it is one value
# per pair of filaments, not per filament: copied as rows, its columns would no longer line up.
SLOT_KEYS = {'filament_colour', 'filament_multi_colour', 'filament_colour_type', 'default_filament_colour',
             'filament_nozzle_map', 'filament_map', 'filament_self_index', 'filament_volume_map',
             'flush_volumes_matrix'}


# Bambu Studio's own filament profiles name every filament setting. Its profiles come first, then
# the saved slicer's (OrcaSlicer keeps them in the same place; whether the layout matches is not checked).
PROFILES = os.path.join('Contents', 'Resources', 'profiles')
_FILAMENT_KEYS = None


def profile_folders():
    """The profiles folders to read: every Bambu Studio found, then the saved slicer."""
    apps = [s.path for s in slicer.find() if s.name == 'Bambu Studio']
    p = slicer.saved()[0]
    if p and p not in apps:
        apps.append(p)
    return [os.path.join(a, PROFILES) for a in apps if os.path.isdir(os.path.join(a, PROFILES))]


def filament_keys():
    """Every setting a filament profile can hold. The length of a list doesn't tell: the bed outline
    (printable_area, 4 points) and the per-nozzle speeds are as long as a project's filament list
    when it has 2 or 4 filaments. Copied as filament settings, they broke the bed (seen 2026-12-04).
    Without a slicer's profiles, only the settings named filament_*."""
    global _FILAMENT_KEYS
    if _FILAMENT_KEYS is None:
        _FILAMENT_KEYS = set()
        folders = profile_folders()
        for folder in folders:
            for f in glob.glob(os.path.join(folder, '*', 'filament', '**', '*.json'), recursive=True):
                try:
                    with open(f) as fh:
                        _FILAMENT_KEYS |= set(json.load(fh))
                except (OSError, ValueError, TypeError):
                    pass
            if _FILAMENT_KEYS:
                break
        if not _FILAMENT_KEYS:
            print('note: no slicer filament profiles found (%s); copying only the filament_* settings'
                  % (', '.join(folders) or 'no Bambu Studio and no saved slicer with a profiles folder'))
        # A profile names its id filament_id; a project keeps them as filament_ids. Left out, a pink PLA
        # copied over a PETG slot kept the PETG id (2026-12-04).
        _FILAMENT_KEYS.add('filament_ids')
    return _FILAMENT_KEYS


def is_filament_key(k):
    keys = filament_keys()
    # filament_ids is always in the set, so only a bigger set means profiles were found.
    return k in keys if len(keys) > 1 else k.startswith('filament_')


def swap_filament(cfg, n, other, m):
    """Puts filament m of the other project's settings into slot n. Lists are one value per filament,
    or a fixed number per filament (two for X1C nozzle variants)."""
    count, other_count = len(cfg['filament_settings_id']), len(other['filament_settings_id'])
    if not (1 <= n <= count and 1 <= m <= other_count):
        sys.exit('--filament %d=...:%d: this project has %d filaments, the other %d' % (n, m, count, other_count))
    changed, skipped = [], []
    for k, v in cfg.items():
        o = other.get(k)
        if k in SLOT_KEYS or not is_filament_key(k) or not isinstance(v, list) or not v or not isinstance(o, list) or not o:
            continue
        if len(v) % count or len(o) % other_count or len(v) // count != len(o) // other_count:
            if k.startswith('filament_') and len(v) != len(o):
                skipped.append(k)  # Looks like a filament value but doesn't line up: say so.
            continue
        w = len(v) // count
        new = o[(m - 1) * w:m * w]
        if v[(n - 1) * w:n * w] != new:
            v[(n - 1) * w:n * w] = new
            changed.append(k)
    # One entry for the process, one per filament, one for the printer.
    d, od = cfg.get('different_settings_to_system'), other.get('different_settings_to_system')
    if d and od and len(d) == count + 2 and len(od) == other_count + 2:
        d[n] = od[m]
    else:
        skipped.append('different_settings_to_system')
    # The preset each entry is built on: the slot now holds the other project's filament.
    g, og = cfg.get('inherits_group'), other.get('inherits_group')
    if isinstance(g, list) and len(g) == count + 2:
        g[n] = og[m] if isinstance(og, list) and len(og) == other_count + 2 else ''
    return changed, skipped


def main():
    args, swaps, words, slot_text = sys.argv[1:], [], '', ''
    if '--slots' in args:
        i = args.index('--slots')
        if i + 1 >= len(args):
            sys.exit(__doc__)
        slot_text = args[i + 1]
        del args[i:i + 2]
    if '--custom-approved' in args:
        i = args.index('--custom-approved')
        if i + 1 >= len(args):
            sys.exit(__doc__)
        words = args[i + 1]
        del args[i:i + 2]
    while '--filament' in args:
        i = args.index('--filament')
        m = re.fullmatch(r'(\d+)=(.+):(\d+)', args[i + 1] if i + 1 < len(args) else '')
        if not m:
            sys.exit(__doc__)
        swaps.append((int(m.group(1)), m.group(2), int(m.group(3))))
        del args[i:i + 2]
    if len(args) not in (1, 2):
        sys.exit(__doc__)
    src, out = args[0], args[1] if len(args) == 2 else TEMPLATE
    # Settings the person changed but hasn't saved are not in the file yet.
    try:
        busy = slicer.running()
    except slicer.CannotCheck:
        busy = None
    if busy is None:
        print("note: can't tell whether a slicer is running; unsaved changes would not be in %s" % src)
    elif busy:
        print('note: %s is running; unsaved changes are not in %s' % (slicer.show_running(busy), src))
    z = read_3mf(src)  # All read before writing: OUT may be FROM.
    model, rels = text_of(z, src, '3D/3dmodel.model'), text_of(z, src, '_rels/.rels')
    needed(z, src, '[Content_Types].xml')
    model = re.sub(r'<resources>.*</build>', EMPTY, model, flags=re.S)
    model = re.sub(r'\s*<metadata name="Thumbnail_\w+">[^<]*</metadata>', '', model)
    # The Bambu account that saved the project, so it never goes into the template.
    model = re.sub(r'(<metadata name="(?:Designer|DesignerUserId)">)[^<]*(</metadata>)', r'\1\2', model)
    rels = re.sub(r'\s*<Relationship [^>]*Target="/Metadata/[^"]*"[^>]*/>', '', rels)
    files = {
        '[Content_Types].xml': z['[Content_Types].xml'],
        '_rels/.rels': rels.encode(),
        '3D/3dmodel.model': model.encode(),
        'Metadata/project_settings.config': settings(z, src, swaps, words, slot_text),
        'Metadata/model_settings.config': ('<?xml version="1.0" encoding="UTF-8"?>\n' + PLATE).encode(),
    }
    if 'Metadata/slice_info.config' in z:
        files['Metadata/slice_info.config'] = z['Metadata/slice_info.config']
    write_3mf(files, out)
    print('saved %s: settings from %s, one empty plate, no parts' % (out, src))


def read_3mf(path):
    """Every file of a .3mf, or of a folder holding one unpacked, by its name inside the zip."""
    if not os.path.isdir(path):
        plain_file(path)
        try:
            with zipfile.ZipFile(path) as z:
                return {i.filename: z.read(i) for i in zip_entries(z, path) if not i.is_dir()}
        except zipfile.BadZipFile as e:   # not a zip, or one whose files don't match what it says of them
            sys.exit('%s is not a .3mf a slicer wrote (%s). Not opened' % (path, e))
    files = {}
    for root, _, names in os.walk(path):
        for n in names:
            if n == '.DS_Store':  # Finder's, once the folder has been opened.
                continue
            p = os.path.join(root, n)
            plain_file(p, inside=True)
            with open(p, 'rb') as f:
                files[os.path.relpath(p, path).replace(os.sep, '/')] = f.read()
    return files


def write_3mf(files, out):
    """A .3mf for an OUT ending in .3mf, else the folder OUT with the same files unpacked.
    [Content_Types].xml goes first in the zip, as 3MF readers expect."""
    if out.lower().endswith('.3mf'):
        with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as w:
            for n in sorted(files, key=lambda n: n != '[Content_Types].xml'):
                w.writestr(n, files[n])
        return
    # read_3mf already refused such names; checked again here, before anything is deleted.
    # Folders compared in any case: on macOS and Windows "Metadata/A" and "metadata/a/b" clash.
    root = os.path.abspath(out)
    folders = {'/'.join(n.split('/')[:i]).casefold() for n in files for i in range(1, n.count('/') + 1)}
    for n in files:
        parts = n.split('/')
        try:
            outside = os.path.commonpath([root, os.path.abspath(os.path.join(out, *parts))]) != root
        except ValueError:                 # Windows: another drive
            outside = True
        if outside or '' in parts or '.' in parts or ':' in n or '\\' in n or n.casefold() in folders:
            sys.exit('%s would land outside %s, or on a folder of another file; nothing written' % (n, out))
    if os.path.exists(out):
        # Only an older template is replaced, so a wrong OUT can't wipe some other folder.
        if not os.path.isfile(os.path.join(out, 'Metadata', 'project_settings.config')):
            sys.exit('%s exists and is not a template folder; nothing written' % out)
        shutil.rmtree(out)  # No file left over from an older template.
    for n, data in files.items():
        p = os.path.join(out, *n.split('/'))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, 'wb').write(data)


def needed(z, path, name):
    """The file name of the .3mf at path; stops with words when it has none (one from elsewhere)."""
    if name not in z:
        sys.exit('%s is not a .3mf a slicer wrote: it has no %s. Not opened' % (path, name))
    return z[name]


def text_of(z, path, name):
    try:
        return needed(z, path, name).decode()
    except UnicodeDecodeError:
        sys.exit("%s is not a .3mf a slicer wrote: its %s isn't UTF-8 text. Not opened" % (path, name))


def settings_of(z, path):
    """The project's settings as a dict, or stop with words for a file made to break the tool."""
    try:
        cfg = json.loads(text_of(z, path, 'Metadata/project_settings.config'))
    except (ValueError, RecursionError):    # not JSON, or nested too deep to read
        cfg = None
    if not isinstance(cfg, dict) or not isinstance(cfg.get('filament_settings_id'), list):
        sys.exit("%s is not a .3mf Bambu Studio wrote: its Metadata/project_settings.config isn't the "
                 "settings Bambu Studio writes. Not opened" % path)
    return cfg


def settings(z, src, swaps, words='', slot_text=''):
    cfg = settings_of(z, src)        # checked even when copied as is: a template the slicer can't read is no template
    if not swaps and not slot_text:
        no_custom(cfg, src + ', no template written', words)
        return z['Metadata/project_settings.config']
    for n, other_path, m in swaps:
        other = settings_of(read_3mf(other_path), other_path)
        try:
            changed, skipped = swap_filament(cfg, n, other, m)
        except (TypeError, IndexError, AttributeError):   # a value of a kind Bambu Studio never writes
            sys.exit("--filament %d=%s:%d: the two projects' filament settings don't line up as Bambu "
                     "Studio writes them. Nothing written" % (n, other_path, m))
        print('filament %d is now %s from %s (filament %d): %d settings changed'
              % (n, cfg['filament_settings_id'][n - 1], other_path, m, len(changed)))
        if skipped:
            print('  not copied, they don\'t line up: %s' % ', '.join(skipped))
    if slot_text:
        import slots    # here, not at the top: slots imports this file
        for line in slots.set_slots(cfg, slots.parse(slot_text)):
            print(line)
    no_custom(cfg, src + ', no template written', words)
    return (json.dumps(cfg, indent=4, ensure_ascii=False) + '\n').encode()


if __name__ == '__main__':
    main()
