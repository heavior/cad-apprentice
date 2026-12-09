"""Makes the one file a Customizer site takes (rule SCAD-23): the design with its own include and use
files copied in, the BOSL2 include kept as it is (both sites bundle BOSL2), then checks the copy makes
the same model as the original.

The copied files go at the end, each under a comment that names it. Modules and functions can sit
anywhere in an OpenSCAD file, and the Customizer reads parameters only above the first module, so
copying a file in where its include line was would hide every parameter below it.
A used file gives only its modules and functions (that is what use does); a used file that also sets
top-level values is refused, since use keeps those values private and a copy can't. So is a file a
used file includes: use hides its values too.

Then it checks:
  - the Customizer sees the same parameters, tabs and ranges in both files;
  - every part, and each color of a part with more than one, renders to the same size and volume
    (within 0.01 mm and 0.01%);
  - scad_lint.py --publish finds no ERROR.
Usage: scad_bundle.py design.scad [OUT.scad]   (default: publish/<name>.scad next to the design)
Exit 1 when a check fails; the file is still written so you can look at it.
"""
import argparse, json, os, re, sys, tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mesh, scad, scad_lint, scad_params, scad_parts

INC = re.compile(r'^\s*(include|use)\s*<([^>]+)>\s*;?\s*(//.*)?$')
LIBRARY = ('BOSL2/',)


def defs_only(text):
    """The module and function definitions of a file, and the names of its top-level assignments."""
    out, names, depth, keep, buf = [], [], 0, False, []
    for line in text.splitlines():
        code = scad_lint.strip(line)
        if depth == 0:
            if re.match(r'\s*(module|function)\b', code):
                keep = True
            elif re.match(r'\s*[$A-Za-z_]\w*\s*=', code):
                names.append(re.match(r'\s*([$A-Za-z_]\w*)', code).group(1))
            elif re.match(r'\s*(include|use)\s*<', code):
                out.append(line)
                continue
        if keep:
            buf.append(line)
        depth += sum(code.count(c) for c in '{([') - sum(code.count(c) for c in '})]')
        if keep and depth == 0 and (code.rstrip().endswith(('}', ';'))):
            out += buf
            buf, keep = [], False
    return '\n'.join(out), names


def flatten(path, seen=None, tail=None, top=True, private=False):
    """(the design's text with local include and use lines taken out, [(file, text)] to add at the end).
    private: path was reached through a use, so its top-level values are hidden from the design."""
    seen = seen if seen is not None else set()
    tail = tail if tail is not None else []
    here = os.path.dirname(os.path.abspath(path))
    body = []
    for line in Path(path).read_text(encoding='utf8').splitlines():
        m = INC.match(line)
        if not m:
            body.append(line)
            continue
        kind, f = m.group(1), m.group(2)
        full = os.path.join(here, f)
        if f.startswith(LIBRARY) or not os.path.exists(full):
            if top:
                body.append(line)
            elif f.startswith(LIBRARY):
                tail.append((f, line))  # a library include inside a copied file: keep it
            continue
        full = os.path.realpath(full)
        if full in seen:
            continue
        seen.add(full)
        hidden = private or kind == 'use'
        sub, _ = flatten(full, seen, tail, top=False, private=hidden)
        if hidden:
            sub, names = defs_only(sub)
            if names:
                raise SystemExit('%s is %s, and sets %s at its top level. use keeps those '
                                 'private, so a copy would change what they mean. Move them into its modules or '
                                 'functions, or include the file from the design'
                                 % (f, 'used, not included' if kind == 'use' else 'included by a used file',
                                    ', '.join(names)))
        tail.append((os.path.relpath(full, os.path.dirname(os.path.abspath(path))) if top else f, sub))
    text = '\n'.join(body)
    if top:
        libs = sorted({t for f, t in tail if f.startswith(LIBRARY)})
        files = [(f, t) for f, t in tail if not f.startswith(LIBRARY)]
        for l in libs:
            if l.strip() not in text:
                text = l + '\n' + text
        for f, t in files:
            text += '\n\n// ---- copied in from %s by scad_bundle.py ----\n%s\n' % (f, t.strip('\n'))
    return text, tail


def same_params(a, b):
    pa, pb = scad_params.read(a), scad_params.read(b)
    key = lambda p: (p['name'], json.dumps(p['value']), p['tab'], p['favorite'], p['low'], p['high'], p['step'],
                     json.dumps(p['options']))
    ka, kb = [key(p) for p in pa if p['favorite']], [key(p) for p in pb if p['favorite']]
    if ka == kb:
        return []
    return ['the Customizer sees different favorites: %s in the design, %s in the copy'
            % (', '.join(k[0] for k in ka), ', '.join(k[0] for k in kb))]


def same_model(a, b, work):
    lay = scad_parts.layout(a)
    probs = []
    # Each part, then each of its colors when it has more than one: a color can move without the part changing.
    jobs = [(p, None) for p in lay['parts']] + [(p, c) for p in lay['parts'] for c in lay['colors'].get(p, [])
                                                 if len(lay['colors'].get(p, [])) > 1]
    for p, c in jobs:
        d = ([('part', p)] if p != 'all' else []) + ([('$color_only', c)] if c else [])
        out = []
        for src in (a, b):
            stl = os.path.join(work, '%s_%s_%d.stl' % (scad_parts.safe(p), scad_parts.safe(c or 'all'), len(out)))
            r = scad.run(src, stl, defines=d)
            if c and scad_parts.blank(dict(color=c, result=r)):
                out.append((0.0, None))      # that color is switched off at these values (a stripe set to "no")
                continue
            if not r.ok:
                probs.append('%s%s of %s: %s' % (p, ' in %s' % c if c else '', os.path.basename(src), r.why()))
                break
            m = mesh.check(stl)
            out.append((m['volume'], m['size']))
        if len(out) == 2:
            (va, sa), (vb, sb) = out
            if (sa is None) != (sb is None) or abs(va - vb) > max(0.01, 1e-4 * abs(va)) \
                    or any(abs(x - y) > 0.01 for x, y in zip(sa or [], sb or [])):
                probs.append('part %s%s comes out different: %.2f mm³ %s in the design, %.2f mm³ %s in the copy'
                             % (p, ' in %s' % c if c else '', va, sa, vb, sb))
    return probs


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('scad')
    ap.add_argument('out', nargs='?')
    a = ap.parse_args()
    src = os.path.abspath(a.scad)
    out = a.out or os.path.join(os.path.dirname(src), 'publish', os.path.basename(src))
    if os.path.abspath(out) == src:
        raise SystemExit('the copy would overwrite the design; name another file')
    text, _ = flatten(src)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, 'w', encoding='utf8') as f:
        f.write(text.rstrip('\n') + '\n')
    probs = []
    with tempfile.TemporaryDirectory() as work:
        probs += same_params(src, out)
        probs += same_model(src, out, work)
    probs += ['lint: ' + m for lvl, no, m in scad_lint.lint(out, publish=True) if lvl == 'ERROR']
    print('wrote %s' % out)
    for p in probs:
        print('PROBLEM: ' + p)
    print('BUNDLE FAILED' if probs else 'BUNDLE OK: one file, the same parameters and the same parts')
    sys.exit(1 if probs else 0)


if __name__ == '__main__':
    main()
