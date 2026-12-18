# Parts meant to press into each other as modeled: a press fit, arms that bend round a post. The
# design declares each as {('arms', 'post'): mm}, mm being how deep they press in (the squeeze, per
# side: how far one surface goes into the other, so a peg in a hole is the radius difference), and
# the overlap check turns round for that pair: it must overlap, about that deep. Clearing it is a
# problem, so an agent never "fixes" a fit away. Plain Python, no Fusion: helpers.part_overlaps measures.
# TOUCH_MM, FIT_DEEP, FIT_SHALLOW and FIT_MIN match the OpenSCAD side's (openscad/tools/scad_parts.py).
import math

TOUCH_MM = 0.05     # shared space less deep than this on average is a touch, not an overlap
FIT_DEEP = 1.5      # a fit's shared space may run this many times its declared depth (+ TOUCH_MM)
# ...and no shallower than its depth over this: the average of a sliver (arm tip in a post) is about
# 2/3 of its deepest point, so 3 leaves room for that and still catches a fit that slipped out, or one
# declared across the diameter (twice the per-side depth) on a shape that shows it.
FIT_SHALLOW = 3.0
FIT_MIN = 0.1       # a squeeze below this is a touch: under what a printer makes, and the check can't see it
OVERLAP_MM3 = 0.01


def judge(a, b, mm3, deep, fit):
    """One pair of parts: (problem or None, note or None). mm3: shared volume; deep: its average depth in
    mm (2 x volume / surface); fit: the declared depth in mm, or None for parts that must not overlap."""
    clash = mm3 > OVERLAP_MM3 and deep > TOUCH_MM
    if fit is None:
        if clash:
            return ('parts %s and %s share %.2f mm³, about %.2f mm deep: printed apart they would not fit. '
                    'Cut a socket in one for the other, or move it clear. If they are meant to press together '
                    '(a press fit, arms that bend round a post), declare it in fits' % (a, b, mm3, deep)), None
        return None, None
    if not clash:
        return ('parts %s and %s are a declared fit (%.2f mm) but no longer press into each other: the grip '
                'is gone. Never clear a declared fit to pass a check; set its depth' % (a, b, fit)), None
    if deep > FIT_DEEP * fit + TOUCH_MM:
        return ('parts %s and %s share %.2f mm³, about %.2f mm deep: deeper than their declared fit of %.2f mm, '
                'so more than the fit presses in' % (a, b, mm3, deep, fit)), None
    if deep < fit / FIT_SHALLOW:
        return ('parts %s and %s press only about %.2f mm into each other, far less than their declared fit of '
                '%.2f mm: the grip is mostly gone, or the squeeze was given across the diameter (it is per side). '
                'Set the depth they really press in' % (a, b, deep, fit)), None
    return None, ('fit: %s and %s press %.2f mm into each other on average, declared %.2f mm, as designed'
                  % (a, b, deep, fit))


def a_fit(v):
    """A depth a fit can have: a plain number, at least FIT_MIN. Not NaN (any comparison with it is
    False, so it got past v < FIT_MIN), infinity, or a whole number too big for a float."""
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        return False
    try:
        return math.isfinite(v) and v >= FIT_MIN
    except OverflowError:
        return False


def check(shared, fits, names):
    """shared: (name, name, mm3, deep) for every pair of parts, 0, 0 where they don't meet. fits:
    {(name, name): mm}, either order. names: every part. Returns (problems, notes)."""
    fits = {tuple(sorted(k)): v for k, v in (fits or {}).items()}
    probs, notes = [], []
    # Pairs and fits go by body name, so two bodies with one name, or Fusion's own "Body1", can't be
    # told apart: every body gets a name of its own that says what it does (rule DESIGN-1).
    import re
    seen = set()
    for x in names:
        if re.fullmatch(r'Body\d*', x or ''):
            probs.append('a body is still named %r, Fusion\'s default: name every body for what it does '
                         '(rule DESIGN-1), so the overlap and fit lines say which part' % x)
        elif x in seen:
            probs.append('two bodies are named %r: give each its own name (rule DESIGN-1), or the overlap '
                         'and fit lines can\'t say which one' % x)
        seen.add(x)
    for k, v in sorted(fits.items()):
        if k[0] == k[1] or not a_fit(v):
            probs.append('fit %s and %s: %r is not a fit; give two different parts and how deep they press '
                         'in per side, in mm, at least %g (less is a touch a printer can\'t make)'
                         % (k[0], k[1], v, FIT_MIN))
        elif not set(k) <= set(names):
            gone = sorted(set(k) - set(names))
            probs.append("the fit of %s and %s can't be checked: %s"
                         % (k[0], k[1], 'no part named %s' % gone[0] if len(gone) == 1
                            else 'neither is the name of a part'))
    for a, b, mm3, deep in shared:
        key = tuple(sorted((a, b)))
        fit = fits.get(key)
        if fit is not None and not a_fit(fit):
            continue
        p, n = judge(key[0], key[1], mm3, deep, fit)
        probs += [p] if p else []
        notes += [n] if n else []
    return probs, notes
