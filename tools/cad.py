"""Which CAD program to use: finds Autodesk Fusion and OpenSCAD, and keeps the person's choice.

  python3 <kit>/tools/cad.py                 what is installed, and the saved choice
  python3 <kit>/tools/cad.py --use openscad  save the choice: fusion, openscad or both

The choice is one word in ~/Library/Application Support/cad-apprentice/cad.txt. The skills read it
when a request doesn't name a program. With "both", or no choice saved, the agent asks once per design.
Plain Python, changes nothing but cad.txt, and only with --use.
"""
import argparse, os, sys

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.expanduser('~/Library/Application Support/cad-apprentice')
CHOICE_FILE = os.path.join(DATA, 'cad.txt')
CHOICES = ('fusion', 'openscad', 'both')
# Fusion installs itself in the person's own Applications folder; older installs used the 360 name.
FUSION_APPS = [os.path.join(d, n) for d in (os.path.expanduser('~/Applications'), '/Applications')
               for n in ('Autodesk Fusion.app', 'Autodesk Fusion 360.app')]
FUSION_DATA = os.path.expanduser('~/Library/Application Support/Autodesk/Autodesk Fusion 360')


def fusion():
    """The Fusion app's path, or None."""
    return next((p for p in FUSION_APPS if os.path.isdir(p)), None)


def openscad():
    """The OpenSCAD the OpenSCAD tools would run, or None. Same search as openscad/tools/scad.py."""
    sys.path.insert(0, os.path.join(KIT, 'openscad', 'tools'))
    try:
        import scad
        return scad.binary()
    except SystemExit:
        return None
    finally:
        sys.path.pop(0)


def choice():
    """The saved choice, or None."""
    try:
        word = open(CHOICE_FILE, encoding='utf-8').read().strip()
    except OSError:
        return None
    return word if word in CHOICES else None


def save(word):
    os.makedirs(DATA, exist_ok=True)
    with open(CHOICE_FILE + '.tmp', 'w', encoding='utf-8') as f:
        f.write(word + '\n')
    os.replace(CHOICE_FILE + '.tmp', CHOICE_FILE)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--use', choices=CHOICES, help='save the person\'s choice')
    a = ap.parse_args()
    if a.use:
        was = choice()
        save(a.use)
        print('choice: %s (was %s), in %s' % (a.use, was or 'not set', CHOICE_FILE))
        return
    f = fusion()
    if f:
        print('Fusion: %s' % f)
    elif os.path.isdir(FUSION_DATA):
        print('Fusion: not found, but its data folder is there (%s); it may be installed somewhere else' % FUSION_DATA)
    else:
        print('Fusion: not found')
    s = openscad()
    print('OpenSCAD: %s' % (s or 'not found'))
    print('choice: %s' % (choice() or 'not set'))


if __name__ == '__main__':
    main()
