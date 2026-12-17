# Parts meant to press into each other as modeled: a press fit, arms that bend round a post. The
# design declares each as {('arms', 'post'): mm}, mm being how deep they press in (the squeeze), and
# the overlap check turns round for that pair: it must overlap, about that deep. Clearing it is a
# problem, so an agent never "fixes" a fit away. Plain Python, no Fusion: helpers.part_overlaps measures.
# TOUCH_MM and FIT_DEEP match the OpenSCAD side's (openscad/tools/scad_parts.py).
TOUCH_MM = 0.05     # shared space less deep than this on average is a touch, not an overlap
FIT_DEEP = 1.5      # a fit's shared space may run this many times its declared depth (+ TOUCH_MM)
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
    return None, ('fit: %s and %s press %.2f mm into each other on average, declared %.2f mm, as designed'
                  % (a, b, deep, fit))


def check(shared, fits, names):
    """shared: (name, name, mm3, deep) for every pair of parts, 0, 0 where they don't meet. fits:
    {(name, name): mm}, either order. names: every part. Returns (problems, notes)."""
    fits = {tuple(sorted(k)): v for k, v in (fits or {}).items()}
    probs, notes = [], []
    for k, v in sorted(fits.items()):
        if k[0] == k[1] or not isinstance(v, (int, float)) or isinstance(v, bool) or v <= 0:
            probs.append('fit %s and %s: %r is not a fit; give two different parts and how deep they press '
                         'in, in mm, above 0' % (k[0], k[1], v))
        elif not set(k) <= set(names):
            probs.append("the fit of %s and %s can't be checked: no part named %s"
                         % (k[0], k[1], ' or '.join(sorted(set(k) - set(names)))))
    for a, b, mm3, deep in shared:
        key = tuple(sorted((a, b)))
        fit = fits.get(key)
        if fit is not None and (not isinstance(fit, (int, float)) or isinstance(fit, bool) or fit <= 0):
            continue
        p, n = judge(key[0], key[1], mm3, deep, fit)
        probs += [p] if p else []
        notes += [n] if n else []
    return probs, notes
