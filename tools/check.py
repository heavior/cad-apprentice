"""Checks everything the kit needs on this computer and prints one report, with what to fix.

  python3 <kit>/tools/check.py

It looks at python3, git, Pillow, Fusion (and whether Fusion uses this kit), OpenSCAD (its version,
backend and BOSL2), the slicers, the viewer's offline copies and the saved choice of program. The
report ends with "to fix:" and one line per thing, each with the command or step that fixes it, or
"nothing to fix". The setup skill shows it to the person and fixes the list on one yes.
Plain Python, standard library only. Changes nothing and goes online for nothing.
"""
import hashlib, base64, os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(HERE)
MAC = sys.platform == 'darwin'
MIN_PYTHON = (3, 9)
PINS = os.path.join(KIT, 'viewer', 'pins.js')


def _module(folder, name):
    """Import one of the kit's tools. Its folder stays on sys.path: the tools import their neighbours
    when they run (scad.py imports nocrash.py)."""
    d = os.path.join(KIT, folder)
    if d not in sys.path:
        sys.path.append(d)
    return __import__(name)


def pins(path=PINS):
    """The viewer's pinned downloads from pins.js: a list of (name, jsDelivr path, integrity)."""
    text = open(path, encoding='utf-8').read()
    return re.findall(r"name:\s*'([^']+)',\s*path:\s*'([^']+)',\s*integrity:\s*'([^']+)'", text)


def copy_state(folder, path, integrity):
    """'missing', 'ok' or 'wrong': the offline copy of one pinned file, checked against its hash."""
    p = os.path.join(folder, *path.split('/'))
    if not os.path.isfile(p):
        return 'missing'
    algo, want = integrity.split('-', 1)
    got = base64.b64encode(hashlib.new(algo, open(p, 'rb').read()).digest()).decode()
    return 'ok' if got == want else 'wrong'


def git_version():
    exe = shutil.which('git')
    if not exe:
        return None
    try:
        out = subprocess.run([exe, '--version'], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.search(r'\d+(\.\d+)+', out)   # Apple's git with no developer tools prints none
    return m.group(0) if m else None


def gather():
    """What is on this computer, as plain values for report()."""
    cad, scad, slicer = _module('tools', 'cad'), _module('openscad/tools', 'scad'), _module('3dprinting', 'slicer')
    f = {'python': sys.version_info[:3], 'git': git_version(), 'pillow_install': scad.pillow_install(),
         'choice': cad.choice(), 'fusion': cad.fusion(), 'fusion_ready': None,
         'openscad': cad.openscad(), 'mac': MAC}
    try:
        import PIL
        f['pillow'] = PIL.__version__
    except ImportError:
        f['pillow'] = None
    if f['fusion']:
        fo = _module('fusion/tools', 'fusion_outputs')
        f['fusion_ready'] = fo.set_up_for(*fo.setup_state())
    if f['openscad']:
        f['openscad_version'] = scad.version()
        f['manifold'] = scad.manifold()
        f['bosl2'] = scad.bosl2_version()
    f['tested'] = (scad.TESTED_OPENSCAD, scad.TESTED_BOSL2)
    found = slicer.find()
    f['slicers'] = [s.name + (' ' + s.version if s.version else '') for s in found]
    p, _ = slicer.saved()
    f['slicer_saved'] = p if p and os.path.exists(p) else None
    serve = _module('viewer', 'serve')
    folder = str(serve.LIBS[0])
    f['offline'] = folder
    f['copies'] = [(name, copy_state(folder, path, integ), os.path.join(folder, *path.split('/')))
                   for name, path, integ in pins()]
    return f


def older(found, tested):
    nums = lambda s: tuple(int(n) for n in re.findall(r'\d+', s or ''))
    return bool(nums(found)) and nums(found) < nums(tested)


def report(f, kit=KIT):
    """(lines, fixes): the report's lines, and one line per thing to fix."""
    lines, fixes = [], []
    tool = lambda *p: 'python3 ' + os.path.join(kit, *p)
    v = '.'.join(map(str, f['python']))
    if tuple(f['python']) >= MIN_PYTHON:
        lines.append('python3: %s' % v)
    else:
        lines.append('python3: %s, too old' % v)
        fixes.append('python3: install Python 3.9 or newer (python.org, or brew install python)')
    lines.append('git: %s' % (f['git'] or 'not found'))
    if not f['git']:
        fixes.append('git: install it (on a Mac: xcode-select --install); it gets and updates the kit')
    lines.append('Pillow: %s' % (f['pillow'] or 'not found'))
    if not f['pillow']:
        fixes.append('Pillow: %s; it takes pictures from OpenSCAD and crops pictures from Fusion' % f['pillow_install'])

    choice = f['choice']
    lines.append('choice: %s' % (choice or 'not set'))
    want_fusion, want_scad = choice in ('fusion', 'both'), choice in ('openscad', 'both')
    if not choice:
        fixes.append('choice: ask which program to use, then %s --use fusion (or openscad, or both)' % tool('tools', 'cad.py'))

    if f['fusion']:
        lines.append('Fusion: %s, %s' % (f['fusion'], 'uses this kit' if f['fusion_ready'] else 'not set up for this kit'))
        if not f['fusion_ready'] and choice != 'openscad':
            fixes.append('Fusion: %s setup, then restart Fusion (ask first: it adds the runner add-in to Fusion)'
                         % tool('fusion', 'tools', 'fusion_outputs.py'))
    else:
        lines.append('Fusion: not found')
        if want_fusion:
            fixes.append('Fusion: the person installs it from Autodesk' + ('' if f['mac'] else '; the kit runs Fusion on a Mac only'))

    scad_v, bosl = f.get('openscad_version'), f.get('bosl2')
    t_scad, t_bosl = f['tested']
    if f['openscad']:
        note = ', older than %s, the tested version' % t_scad if older(scad_v, t_scad) else ''
        lines.append('OpenSCAD: %s, version %s%s, %s backend' % (
            f['openscad'], scad_v, note, 'Manifold' if f['manifold'] else 'CGAL only (slow)'))
        if want_scad and not f['manifold']:
            fixes.append('OpenSCAD: install %s, which has the Manifold backend (openscad/README.md, What you need)' % t_scad)
        elif want_scad and note:
            fixes.append('OpenSCAD (optional): update to %s (openscad/README.md, What you need)' % t_scad)
        note = ', older than %s, the tested version' % t_bosl if older(bosl, t_bosl) else ''
        lines.append('BOSL2: %s' % ((bosl + note) if bosl else 'not found; needed only by a design that includes it'))
        if want_scad and (not bosl or note):
            fixes.append('BOSL2 (optional): v%s into an OpenSCAD library folder (openscad/README.md, What you need)' % t_bosl)
    else:
        lines.append('OpenSCAD: not found')
        if want_scad:
            fixes.append('OpenSCAD: install %s, checked against its checksum, and BOSL2 v%s '
                         '(openscad/README.md, What you need)' % (t_scad, t_bosl))

    if f['slicers']:
        lines.append('slicers: %s%s' % (', '.join(f['slicers']),
                                       '; saved: %s' % f['slicer_saved'] if f['slicer_saved'] else ''))
    elif f['mac']:
        lines.append('slicers: none found; needed only to print, and the person picks one')
    else:
        lines.append("slicers: can't look off a Mac; needed only to print, saved with "
                     + tool('3dprinting', 'slicer.py') + ' --use <path>')

    for name, state, path in f['copies']:
        if state == 'ok':
            lines.append('viewer: %s, offline copy' % name)
        elif state == 'missing':
            lines.append('viewer: %s, from jsDelivr when needed' % name)
        else:
            lines.append("viewer: %s, offline copy doesn't match its hash: %s" % (name, path))
            fixes.append("viewer: download %s again, or delete it to use jsDelivr (README.md, Running skill offline)" % path)
    return lines, fixes


def main():
    lines, fixes = report(gather())
    print('\n'.join(lines))
    print('\nto fix:' if fixes else '\nnothing to fix')
    for x in fixes:
        print('- ' + x)


if __name__ == '__main__':
    main()
