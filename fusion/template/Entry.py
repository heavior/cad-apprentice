# Fusion runs this copy from its Scripts folder. The real code is read from the project, and the
# library from the kit folder named in kit.txt, which `fusion_outputs.py setup` writes, so there's
# nothing else to copy. The log and pictures go next to this file. A mode.txt beside it picks the
# run; fusion_outputs.py writes it. Made by `fusion_outputs.py new`.
# PREVIEW_READY: a run from the viewer's Customizer (fusion/tools/fusion_preview.py, through
# run_design.py) passes {'mode': 'preview', 'out': <folder>, 'values': {...}} as the context. Then the
# mode and values come from it, mode.txt is left alone, and the log and STLs go to that folder.
import os, sys, traceback
HERE = os.path.dirname(os.path.realpath(__file__))
REPO = os.path.expanduser('__REPO__')
CODE = os.path.join(REPO, '__CODE__')
KIT_FILE = os.path.expanduser('~/Library/Application Support/cad-apprentice/kit.txt')
def run(context):
    ctx = context if isinstance(context, dict) else {}
    out = ctx.get('out') or HERE
    try:
        LIB = os.path.join(open(KIT_FILE, encoding='utf-8').read().strip(), 'fusion', 'lib')
        mode_file = os.path.join(HERE, 'mode.txt')
        # No mode.txt means saved: on a first build that stops with "no saved design", where new would
        # save a second copy of a design that exists.
        mode = open(mode_file).read().strip() if os.path.exists(mode_file) else 'saved'
        mode = ctx.get('mode') or mode
        if LIB not in sys.path:
            sys.path.insert(0, LIB)
        # Fusion keeps Python running between scripts, so drop the last run's copy.
        for m in [m for m in sys.modules if m == 'cad_apprentice' or m.startswith('cad_apprentice.')]:
            del sys.modules[m]
        path = os.path.join(CODE, 'build.py')
        # 'probe:<file>' runs a throwaway test script instead, once: mode.txt goes back to saved first,
        # so ▶ later runs the design, not a leftover probe.
        if mode.startswith('probe:') and not ctx.get('mode'):
            path = mode[len('probe:'):]
            open(mode_file, 'w').write('saved\n')
        scope = {'__name__': '__NAME__', '__file__': path, 'OUT_DIR': out, 'MODE': mode, 'CODE': CODE, 'NAME': '__NAME__',
                 'VALUES': ctx.get('values') or {}}
        exec(compile(open(path, encoding='utf-8').read(), path, 'exec'), scope)
        scope['run'](context)
    except:
        # Added at the end, so the lines showing how far the build got stay.
        open(os.path.join(out, '__NAME__.log'), 'a').write(traceback.format_exc())
