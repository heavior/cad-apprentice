# Tests for fits.py. Plain Python, no Fusion needed:
#   python3 fusion/lib/cad_apprentice/test_fits.py
import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fits

fails = []


def expect(ok, what):
    print('%s  %s' % ('ok  ' if ok else 'FAIL', what))
    if not ok:
        fails.append(what)


names = ['arms', 'post', 'base']
# Arms that bend round a post press 0.3 mm in, declared: that's the design.
p, n = fits.check([('arms', 'post', 12.0, 0.28), ('arms', 'base', 0, 0), ('base', 'post', 0, 0)],
                  {('post', 'arms'): 0.3}, names)
expect(p == [] and len(n) == 1 and n[0].startswith('fit: arms and post press 0.28 mm'), 'a declared fit passes, with a note')
# The agent shrank the post until nothing overlapped: the grip is gone, which fails.
p, n = fits.check([('arms', 'post', 0, 0)], {('arms', 'post'): 0.3}, names)
expect(len(p) == 1 and 'no longer press into each other' in p[0] and n == [], 'a fit cleared to pass the check fails')
# A touch (an eps of contact) isn't a fit either.
p, _ = fits.check([('arms', 'post', 0.5, 0.01)], {('arms', 'post'): 0.3}, names)
expect(len(p) == 1 and 'no longer press' in p[0], 'a fit that only touches fails')
# Far deeper than declared: something more than the fit presses in.
p, _ = fits.check([('arms', 'post', 90.0, 1.2)], {('arms', 'post'): 0.3}, names)
expect(len(p) == 1 and 'deeper than their declared fit of 0.30 mm' in p[0], 'a fit far deeper than declared fails')
# Undeclared, the same overlap is a clash, and says how to declare it.
p, _ = fits.check([('arms', 'post', 12.0, 0.28)], None, names)
expect(len(p) == 1 and 'declare it in fits' in p[0], 'an undeclared overlap fails and says how to declare it')
expect(fits.check([('arms', 'post', 0.005, 0.01)], None, names) == ([], []), 'parts that only touch pass')
# A fit that names no part, or gives no depth.
p, _ = fits.check([], {('arms', 'pin'): 0.3}, names)
expect(len(p) == 1 and 'no part named pin' in p[0], 'a fit naming no part fails')
p, _ = fits.check([('arms', 'post', 12.0, 0.28)], {('arms', 'post'): 0}, names)
expect(len(p) == 1 and 'is not a fit' in p[0], 'a fit 0 mm deep fails')
# Far shallower than declared: the fit slipped mostly out, or was declared across the diameter.
p, _ = fits.check([('arms', 'post', 0.8, 0.06)], {('arms', 'post'): 1.0}, names)
expect(len(p) == 1 and 'far less than their declared fit of 1.00 mm' in p[0], 'a fit far shallower than declared fails')
# A sliver (an arm tip in a post) averages about 2/3 of its deepest point: that passes.
p, _ = fits.check([('arms', 'post', 4.0, 0.2)], {('arms', 'post'): 0.3}, names)
expect(p == [], 'a sliver fit at 2/3 of its declared depth passes')
# A squeeze under 0.1 mm is a touch, not a fit: said as such, not as "the grip is gone".
p, _ = fits.check([('arms', 'post', 0.5, 0.05)], {('arms', 'post'): 0.05}, names)
expect(len(p) == 1 and 'at least 0.1' in p[0], 'a squeeze under 0.1 mm is refused as a fit')
# Not a number, or an endless one: never a fit, and never a pass for the overlap it covers.
for bad in (float('nan'), float('inf'), 10 ** 400):
    p, n = fits.check([('arms', 'post', 90.0, 1.2)], {('arms', 'post'): bad}, names)
    expect(len(p) == 1 and 'is not a fit' in p[0] and n == [], 'a fit of %s is refused' % str(bad)[:8])
# Bodies go by name: Fusion's default name, or one name twice, is a problem.
p, _ = fits.check([], None, ['Body1', 'post'])
expect(len(p) == 1 and "Fusion's default" in p[0], 'a body still named Body1 is a problem')
p, _ = fits.check([], None, ['arm', 'arm', 'post'])
expect(len(p) == 1 and "two bodies are named 'arm'" in p[0], 'two bodies with one name is a problem')

print('%d failed' % len(fails) if fails else 'all passed')
sys.exit(1 if fails else 0)
