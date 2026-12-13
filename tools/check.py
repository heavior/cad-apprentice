"""Checks everything the kit needs on this computer and prints one report, with what to fix.

  python3 <kit>/tools/check.py

It looks at python3, git, Pillow, Fusion (and whether Fusion uses this kit), OpenSCAD (its version,
backend and BOSL2), the slicers, the viewer's offline copies and the saved choice of program. The
report ends with "to fix:" and one line per thing, each with the command or step that fixes it, or
"nothing to fix". The setup skill shows it to the person and fixes the list on one yes.
Plain Python, standard library only. Changes nothing and goes online for nothing.
"""
import hashlib, base64, os, re, shutil, subprocess, sys

sys.dont_write_bytecode = True   # importing the kit's tools leaves no __pycache__ behind
HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(HERE)
MAC = sys.platform == 'darwin'
MIN_PYTHON = (3, 9)
PINS = os.path.join(KIT, 'viewer', 'pins.js')
OPENSCAD_WAIT = 60   # seconds for one OpenSCAD start
# Where an older kit kept its copy of the 3D mouse library, in the viewer's data folder.
OLD_MOUSE = os.path.join('3dconnexionjs', 'build', '3dconnexion.module.min.js')


def _module(folder, name):
    """Import one of the kit's tools. Its folder goes first on sys.path and stays there: the tools
    import their neighbours when they run (scad.py imports nocrash.py), and a module of the same name
    installed elsewhere (there is a "slicer" on PyPI) must not win."""
    d = os.path.join(KIT, folder)
    if d in sys.path:
        sys.path.remove(d)
    sys.path.insert(0, d)
    mod = sys.modules.get(name)
    if mod is not None and os.path.dirname(os.path.abspath(getattr(mod, '__file__', '') or '')) != d:
        del sys.modules[name]
    return __import__(name)


def pins(path=PINS):
    """The viewer's pinned downloads from pins.js: a list of (name, jsDelivr path, integrity)."""
    with open(path, encoding='utf-8') as f:
        text = f.read()
    return re.findall(r"name:\s*'([^']+)',\s*path:\s*'([^']+)',\s*integrity:\s*'([^']+)'", text)


def copy_state(folder, path, integrity):
    """'missing', 'ok', 'wrong', 'outside' or "can't read": the offline copy of one pinned file,
    checked against its hash. 'outside': a link to a file out of the folder, which the viewer's
    server won't send."""
    p = os.path.join(folder, *path.split('/'))
    if not os.path.isfile(p):
        return 'missing'
    real, top = os.path.realpath(p), os.path.realpath(folder)
    if os.path.commonpath([real, top]) != top:
        return 'outside'
    algo, want = integrity.split('-', 1)
    try:
        with open(p, 'rb') as f:
            got = base64.b64encode(hashlib.new(algo, f.read()).digest()).decode()
    except OSError:
        return "can't read"
    return 'ok' if got == want else 'wrong'


def _openscad(scad):
    """(version, manifold, bosl2) of the OpenSCAD found, each start with a time limit. OpenSCAD now
    and then crashes on start, so a start that fails is tried once more. version is None when it
    never answered."""
    def ask(*args):
        for _ in range(2):
            try:
                out = scad.call([scad.binary()] + list(args), timeout=OPENSCAD_WAIT)
            except (OSError, subprocess.TimeoutExpired):
                continue
            if out.returncode == 0:
                return out.stdout + out.stderr
        return None
    text = ask('--version')
    m = re.search(r'version\s+(\S+)', text or '')
    if not m:
        return None, False, None
    help_text = ask('--help') or ''
    info = ask('--info') or ''
    bosl, on = None, False
    for line in info.splitlines():
        if line.startswith('OpenSCAD library path:'):
            on = True
            continue
        if on:
            if not line.startswith('  '):
                break
            p = os.path.join(line.strip(), 'BOSL2', 'version.scad')
            try:
                with open(p, encoding='utf-8') as f:
                    v = re.search(r'BOSL_VERSION\s*=\s*\[(\d+),\s*(\d+),\s*(\d+)\]', f.read())
            except OSError:
                continue
            if v:
                bosl = '.'.join(v.groups())
                break
    return m.group(1), 'manifold' in help_text.lower(), bosl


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
    prefs = _module('tools', 'preferences')
    f = {'python': sys.version_info[:3], 'git': git_version(), 'pillow_install': scad.pillow_install(),
         'choice': cad.choice(), 'prefs_problem': prefs.load()[1], 'prefs_file': prefs.FILE,
         'fusion': cad.fusion(), 'fusion_ready': None, 'fusion_kit': None, 'fusion_problem': None,
         'openscad': None, 'openscad_problem': None, 'mac': MAC}
    try:
        import PIL
        f['pillow'] = PIL.__version__
        f['pillow_too_old'] = scad.pillow_too_old(PIL.__version__)
        if f['pillow_too_old']:
            f['pillow_install'] = scad.pillow_update(f['pillow_install'])
    except ImportError:
        f['pillow'] = None
    if f['fusion']:
        fo = _module('fusion/tools', 'fusion_outputs')
        try:
            kit, used, same = fo.setup_state()
            f['fusion_ready'] = fo.set_up_for(kit, used, same)
            if used and os.path.realpath(used) != os.path.realpath(kit):
                f['fusion_kit'] = used
        except OSError as e:
            f['fusion_problem'] = "can't read %s (%s)" % (e.filename or 'its files', e.strerror or e)
    try:
        f['openscad'] = scad.binary()
    except SystemExit as e:
        if os.environ.get('OPENSCAD'):
            f['openscad_problem'] = str(e)
    if f['openscad']:
        f['openscad_version'], f['manifold'], f['bosl2'] = _openscad(scad)
    f['tested'] = (scad.TESTED_OPENSCAD, scad.TESTED_BOSL2)
    found = slicer.find()
    f['slicers'] = [s.name + (' ' + s.version if s.version else '') for s in found]
    p, _ = slicer.saved()
    f['slicer_saved'] = p
    f['slicer_saved_gone'] = bool(p) and not os.path.exists(p)
    serve = _module('viewer', 'serve')
    folder = str(serve.LIBS[0])
    f['offline'] = folder
    try:
        f['copies'] = [(name, copy_state(folder, path, integ), os.path.join(folder, *path.split('/')))
                       for name, path, integ in pins()]
    except OSError as e:
        f['copies'] = [('the pinned files', "can't read", e.filename or PINS)]
    old = os.path.join(folder, OLD_MOUSE)
    f['old_mouse'] = old if os.path.isfile(old) else None
    f['old_mouse_to'] = next((p for _, _, p in f['copies'] if p.endswith('3dconnexion.module.min.js')), None)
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
    old = f['pillow'] and f.get('pillow_too_old')
    lines.append('Pillow: %s' % (f['pillow'] + (', too old' if old else '') if f['pillow'] else 'not found'))
    if not f['pillow'] or old:
        fixes.append('Pillow: %s; it takes pictures from OpenSCAD and crops pictures from Fusion' % f['pillow_install'])

    choice, problem = f['choice'], f.get('prefs_problem')
    lines.append('choice: %s' % (choice or 'not set'))
    want_fusion, want_scad = choice in ('fusion', 'both'), choice in ('openscad', 'both')
    if problem:
        lines.append('preferences: %s' % problem)
        if problem.startswith("can't read "):
            fixes.append("preferences: with the person's OK, run this check without your command limits; "
                         "if it still can't read %s, ask the person to fix or delete it" % f['prefs_file'])
        else:
            fixes.append('preferences: ask the person to fix or delete %s' % f['prefs_file'])
    elif not choice:
        fixes.append('choice: ask which program to use, then %s --use fusion (or openscad, or both)' % tool('tools', 'cad.py'))

    setup = tool('fusion', 'tools', 'fusion_outputs.py') + ' setup'
    if f['fusion'] and f.get('fusion_problem'):
        lines.append('Fusion: %s, %s' % (f['fusion'], f['fusion_problem']))
        if choice != 'openscad':
            fixes.append("Fusion: with the person's OK, run this check without your command limits")
    elif f['fusion'] and f.get('fusion_kit'):
        lines.append('Fusion: %s, uses another kit: %s' % (f['fusion'], f['fusion_kit']))
        if choice != 'openscad':
            fixes.append('Fusion (ask first: it moves Fusion off %s): to use this kit, %s, then restart Fusion'
                         % (f['fusion_kit'], setup))
    elif f['fusion']:
        lines.append('Fusion: %s, %s' % (f['fusion'], 'uses this kit' if f['fusion_ready'] else 'not set up for this kit'))
        if not f['fusion_ready'] and choice != 'openscad':
            fixes.append('Fusion: %s, then restart Fusion (ask first: it adds the runner add-in to Fusion)' % setup)
    else:
        lines.append('Fusion: not found')
        if want_fusion:
            fixes.append('Fusion: the person installs it from Autodesk' + ('' if f['mac'] else '; the kit runs Fusion on a Mac only'))

    scad_v, bosl = f.get('openscad_version'), f.get('bosl2')
    t_scad, t_bosl = f['tested']
    if f['openscad'] and not scad_v:
        lines.append("OpenSCAD: %s, didn't answer when asked its version" % f['openscad'])
        if want_scad:
            fixes.append('OpenSCAD: run this check again; if it still fails, start OpenSCAD once by hand '
                         'and say what it shows')
    elif f['openscad']:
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
    elif f.get('openscad_problem'):
        lines.append('OpenSCAD: %s' % f['openscad_problem'])
        if want_scad:
            fixes.append('OpenSCAD: fix OPENSCAD or unset it')
    else:
        lines.append('OpenSCAD: not found')
        if want_scad:
            fixes.append('OpenSCAD: install %s, checked against its checksum, and BOSL2 v%s '
                         '(openscad/README.md, What you need)' % (t_scad, t_bosl))

    saved = f.get('slicer_saved')
    saved = ('; saved: %s%s' % (saved, ', moved or removed' if f.get('slicer_saved_gone') else '')) if saved else ''
    if f['slicers']:
        lines.append('slicers: %s%s' % (', '.join(f['slicers']), saved))
    elif saved:
        lines.append('slicers: none found in the app folders' + saved)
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
        elif state == 'wrong':
            lines.append("viewer: %s, offline copy doesn't match its hash: %s" % (name, path))
            fixes.append("viewer: download %s again, or delete it to use jsDelivr (viewer/README.md, Running offline)" % path)
        elif state == 'outside':
            lines.append("viewer: %s, offline copy is a link to a file outside the folder, which the viewer "
                         "won't use: %s" % (name, path))
            fixes.append('viewer: put the file itself at %s, not a link (viewer/README.md, Running offline)' % path)
        else:
            lines.append("viewer: %s, can't read %s" % (name, path))
            fixes.append("viewer: with the person's OK, run this check without your command limits")
    if f.get('old_mouse'):
        lines.append("viewer: an older kit's copy of the 3D mouse library, not used now: %s" % f['old_mouse'])
        fixes.append("viewer (optional): if %s matches its hash in viewer/README.md, Running offline, move "
                     "it to %s; else delete it" % (f['old_mouse'], f.get('old_mouse_to') or 'the offline folder'))
    return lines, fixes


def main():
    lines, fixes = report(gather())
    print('\n'.join(lines))
    print('\nto fix:' if fixes else '\nnothing to fix')
    for x in fixes:
        print('- ' + x)


if __name__ == '__main__':
    main()
