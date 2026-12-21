"""The fail-fast check for a .scad design: reads the text (and OpenSCAD's Customizer export) in about a
second, before any slow render, and finds what the kit's rules forbid (openscad/rules.md).

ERROR lines stop the runner; WARNING lines are printed and the run goes on; NOTE lines are advice.
A line can carry `// fixed-ok: <why>` to allow a bare number on it (rule SCAD-12).

Usage: scad_lint.py design.scad [--publish]     exit 1 when there is an ERROR
  --publish  also the rules for a file going to MakerWorld or Thingiverse (rules SCAD-23 to SCAD-26, 28 and 32)
"""
import argparse, os, re, sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scad, scad_params, scad_parts

# Numbers that are not sizes: zero, one, two, a half, right angles and their halves, a whole turn,
# a hundred (percent), and the small overlaps that keep faces from touching.
PLAIN = {0, 1, 2, -1, 0.5, 90, 180, 270, 360, -90, -180, 45, 0.01, 0.001, 100}
NUM = re.compile(r'(?<![\w.$])(-?\d+\.?\d*(?:e-?\d+)?)(?![\w.])')
LIBS_BOTH = ('BOSL2/',)  # libraries both Customize sites bundle (rule SCAD-23); anything else must be copied in
MAX_FN = 64
# A Hidden value named or described like these is a fit (rule SCAD-1). Not "gap" alone: ring_gap, the space
# that lets two rings flex apart, is a design size.
# Not "press" or "play" alone either: press_height is a size. A press fit is caught by its help text.
FIT_NAMES = {'fit', 'clearance', 'tolerance', 'tol', 'slop', 'squeeze', 'interference', 'slack'}
FIT_TEXT = re.compile(r'\b(clearance|tolerance|squeez\w*|press[- ]fit|test print)\b', re.I)


def fixed(p):
    # A value marked // fixed-ok: <why> is a constant on purpose (a tolerance, a standard size): no range.
    return 'fixed-ok' in (p.get('comment') or '')


def strip(line):
    # The line without its // comment and without strings, so numbers inside them don't count.
    out, q, i = [], False, 0
    while i < len(line):
        c = line[i]
        if q:
            if c == '\\':
                i += 2
                continue
            if c == '"':
                q = False
            out.append(' ')
        elif c == '"':
            q = True
            out.append(' ')
        elif line.startswith('//', i):
            break
        else:
            out.append(c)
        i += 1
    return ''.join(out)


def no_comments(text):
    # The text with // and /* */ comments blanked out (newlines kept, so line numbers stay) and strings
    # kept: in_part("lid") and paint("black") count only in code, and a "//" inside a string is no comment.
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c == '"':
            j = i + 1
            while j < n and text[j] != '"' and text[j] != '\n':
                j += 2 if text[j] == '\\' else 1
            out.append(text[i:j + 1])
            i = j + 1
        elif text.startswith('//', i):
            j = text.find('\n', i)
            i = n if j < 0 else j
        elif text.startswith('/*', i):
            j = text.find('*/', i + 2)
            j = n if j < 0 else j + 2
            out.append(''.join(ch if ch == '\n' else ' ' for ch in text[i:j]))
            i = j
        else:
            out.append(c)
            i += 1
    return ''.join(out)


def code_lines(text):
    # (line number, code without comments or strings, the raw line, depth of braces at its start),
    # skipping block comments.
    out, depth, block = [], 0, False
    for no, raw in enumerate(text.splitlines(), 1):
        line = raw
        if block:
            if '*/' not in line:
                continue
            line = line.split('*/', 1)[1]
            block = False
        while '/*' in strip(line):
            a, b = line.split('/*', 1)
            if '*/' in b:
                line = a + ' ' + b.split('*/', 1)[1]
            else:
                line, block = a, True
        code = strip(line)
        out.append((no, code, raw, depth))
        depth += code.count('{') - code.count('}')
    return out


ASSIGN_EQ = re.compile(r'(?<![=<>!])=(?!=)')


def debug_marks(lines):
    """[(line, mark)] for the debug marks ! * % # at the start of a statement or right after a transform.
    A line that goes on with an expression from the line before (an unfinished assignment, or open ( or [)
    is maths, not a mark, and * or % after ) counts only where no assignment is going on."""
    out, going_on = [], False
    for no, code, raw, depth in lines:
        bare = re.sub(r'"[^"]*"', '""', code)
        if not bare.strip():
            continue
        # Walk the line, keeping where each statement starts and how deep in ( and [ it is.
        start, level, i = 0, 0, 0
        stmt_open = going_on
        while i < len(bare):
            c = bare[i]
            if c in '([':
                level += 1
            elif c in ')]':
                level = max(0, level - 1)
            elif c in ';{}' and level == 0:
                start, stmt_open = i + 1, False
            elif c in '!*%#' and level == 0 and not stmt_open:
                before = bare[start:i]
                after = bare[i + 1:].lstrip()
                head = before.strip()
                if after[:1].isalpha() or after[:1] == '_':
                    if head == '' or (head.endswith(')') and not ASSIGN_EQ.search(re.sub(r'\([^()]*\)', '', head))
                                      and c in '!*%#'):
                        out.append((no, c))
            if c == '=' and level == 0 and ASSIGN_EQ.match(bare, i) and not (i and bare[i - 1] in '=<>!'):
                stmt_open = True
            i += 1
        tail = bare.rstrip()
        going_on = level > 0 or (stmt_open and not tail.endswith((';', '{', '}')))
        if level == 0 and not stmt_open and tail.endswith((';', '{', '}')):
            going_on = False
    return out


JOINTS = Path(__file__).resolve().parents[1] / 'template' / 'joints.scad'
JOINT_ARGS = {'hinge': ('name', 'axis', 'pivot', 'by', 't', 'angle'), 'slide': ('name', 'axis', 'by', 't', 'distance')}
QUIET = ('if', 'else', 'for', 'let')   # statement words that move nothing: a joint may stand after them
WORD = re.compile(r'[A-Za-z_$][\w$]*')
MODULE = re.compile(r'([A-Za-z_$][\w$]*)\s*(\()')   # a module definition's name and its (


def blank_strings(text):
    # The text with each string's insides blanked (quotes and length kept), so a brace in one doesn't count.
    return re.sub(r'"(?:\\.|[^"\\\n])*"', lambda m: '"' + ' ' * (len(m.group(0)) - 2) + '"', text)


def close_of(s, i):
    # The index just past the bracket that closes the one at s[i], counting ( [ {.
    depth = 0
    for k in range(i, len(s)):
        depth += {'(': 1, '[': 1, '{': 1, ')': -1, ']': -1, '}': -1}.get(s[k], 0)
        if depth == 0:
            return k + 1
    return len(s)


def statements(bare):
    """Every module call of the file (comments out, strings kept), as dicts: name, at (its offset), args
    (the text in its brackets), stmt (the calls of its statement, in order, itself among them) and
    opened (the statement of each brace it stands in, outermost first). A module definition is a call
    named "module" with its name in args; if, for, let and else are calls too."""
    s = blank_strings(bare)
    calls, stack, stmt, i, n = [], [], [], 0, len(s)
    while i < n:
        c = s[i]
        m = WORD.match(s, i)
        if m:
            word, j = m.group(0), m.end()
            while j < n and s[j] in ' \t\n':
                j += 1
            if word in ('include', 'use') and j < n and s[j] == '<':
                i = s.find('>', j) + 1 or n
                continue
            if word == 'function' or (not stmt and j < n and s[j] == '=' and s[j + 1:j + 2] != '='):
                # A function definition or an assignment: skip to its ; outside brackets.
                k = j
                while k < n and s[k] != ';':
                    k = close_of(s, k) if s[k] in '([{' else k + 1
                i = k + 1
                continue
            call = {'name': word, 'at': i, 'args': '', 'stmt': stmt, 'opened': list(stack)}
            if word == 'module':
                d = MODULE.match(s, j)
                if d:
                    call['args'] = d.group(1)
                    j = close_of(s, d.start(2))
            elif j < n and s[j] == '(':
                e = close_of(s, j)
                call['args'] = bare[j + 1:e - 1]
                j = e
            stmt.append(call)
            calls.append(call)
            i = j
        elif c == '{':
            stack.append(stmt)
            stmt = []
            i += 1
        elif c == '}':
            stack = stack[:-1]
            stmt = []
            i += 1
        elif c == ';':
            stmt = []
            i += 1
        elif c == '"':
            i = s.find('"', i + 1) + 1 or n
        elif c in '([':
            i = close_of(s, i)
        else:
            i += 1
    return calls


def split_args(args):
    # The arguments of a call, split at the commas outside brackets and strings.
    s, out, at, k = blank_strings(args), [], 0, 0
    while k < len(s):
        if s[k] in '([{':
            k = close_of(s, k)
            continue
        if s[k] == ',':
            out.append(args[at:k].strip())
            at = k + 1
        k += 1
    if args[at:].strip():
        out.append(args[at:].strip())
    return out


def named_args(call):
    # {parameter: text} of a hinge() or slide() call, by place or by name.
    out = {}
    for k, a in enumerate(split_args(call['args'])):
        m = re.match(r'^([A-Za-z_$][\w$]*)\s*=(?!=)\s*(.*)$', a, re.S)
        if m:
            out[m.group(1)] = m.group(2).strip()
        elif k < len(JOINT_ARGS[call['name']]):
            out[JOINT_ARGS[call['name']][k]] = a
    return out


def helpers_differ(text):
    """(line, what) where the design's copy of the joint helpers first differs from
    openscad/template/joints.scad, or None when it is the same word for word (rule SCAD-34)."""
    want = [x.rstrip() for x in JOINTS.read_text(encoding='utf8').strip('\n').splitlines()]
    have = [x.rstrip() for x in text.splitlines()]
    anchor = next(k for k, w in enumerate(want) if w.startswith('module hinge('))
    at = next((k for k, h in enumerate(have) if h.startswith('module hinge(')), None)
    if at is None:
        return 0, 'it calls hinge() or slide() but has no module hinge()'
    start = at - anchor
    for k, w in enumerate(want):
        if not 0 <= start + k < len(have) or have[start + k] != w:
            return max(1, min(start + k + 1, len(have))), 'the joint helpers should read "%s" here' % w.strip()
    return None


def joint_lint(text, bare, params, add):
    """The checks of a design that calls hinge() or slide() (rule SCAD-34): the helpers' text, each
    joint's driver, where each joint stands, hand-made hinges and the NOT_TOGETHER echoes."""
    calls = statements(bare)
    line = lambda c: bare.count('\n', 0, c['at']) + 1
    joints = [c for c in calls if c['name'] in JOINT_ARGS]
    if not joints:
        return
    differ = helpers_differ(text)
    if differ:
        add('ERROR', differ[0], '%s: paste openscad/template/joints.scad whole, word for word, in place of '
            'in_part() (rule SCAD-34)' % differ[1])
    by_name = {p['name']: p for p in params}
    tabs = [m.group(1).strip() for m in (scad_params.TAB.match(x) for x in text.splitlines()) if m]
    if tabs and tabs[0].lower() != scad_parts.MOVING_TAB:
        add('ERROR', 0, 'the design has joints, so its first tab is /* [Moving parts] */ with the drivers, '
            'which then top the Customizer (rule SCAD-34)')
    driving = {}
    for c in joints:
        a = named_args(c)
        title = '%s(%s)' % (c['name'], a.get('name', ''))
        by = re.fullmatch(r'"([^"]*)"', a.get('by', ''))
        if not by:
            add('ERROR', line(c), '%s: by is the driver\'s name in quotes, such as "lid_angle" (rule SCAD-34)' % title)
            continue
        d = by.group(1)
        p = by_name.get(d)
        why = None
        if p is None:
            why = 'is no parameter of the design'
        elif not p['favorite'] or (p['tab'] or '').lower() != scad_parts.MOVING_TAB:
            why = 'is not in the /* [Moving parts] */ tab'
        elif p['low'] is None:
            why = 'has no range: its ends are the hinge test\'s poses. Write %s = 0; // [min:max]' % d
        elif not d.endswith(('_angle', '_slide')):
            why = 'needs a name that ends in _angle (degrees) or _slide (mm)'
        if why:
            add('ERROR', line(c), '%s is moved by %s, which %s (rule SCAD-34)' % (title, d, why))
        if a.get('t', '').strip() != d:
            add('ERROR', line(c), '%s: t is %s, but it must be the driver %s itself, the value by names '
                '(rule SCAD-34)' % (title, a.get('t') or 'missing', d))
        f = JOINT_ARGS[c['name']][-1]
        if a.get(f, 'undef').strip() == 'undef':
            driving.setdefault(d, []).append(c)
            want = '_angle' if c['name'] == 'hinge' else '_slide'
            if p is not None and not why and not d.endswith(want):
                add('ERROR', line(c), '%s drives %s, so its name ends in %s: a hinge turns by degrees, a slide '
                    'moves by mm (rule SCAD-34)' % (d, title, want))
        else:
            driving.setdefault(d, [])
    for d, cs in driving.items():
        if len(cs) != 1:
            add('ERROR', line(cs[1]) if cs else 0, '%s has %s: exactly one of its joints takes it straight, with '
                'no angle or distance function, and the others follow it (rule SCAD-34)'
                % (d, 'no driving joint' if not cs else '%d driving joints' % len(cs)))

    # Where a joint stands: at the top level or in a joint's children, so its pivot and axis are in the
    # design's frame (the viewer poses parts in that frame). Anything else on its statement before it, or
    # around it, moves that frame.
    def what(c):
        return 'module %s' % c['args'] if c['name'] == 'module' else '%s()' % c['name']
    for c in joints:
        title = '%s(%s)' % (c['name'], named_args(c).get('name', ''))
        before = c['stmt'][:c['stmt'].index(c)]
        around = [x for st in c['opened'] for x in st] + before
        inside = [x for x in around if x['name'] == 'in_part']
        moved = [x for x in around if x['name'] not in JOINT_ARGS and x['name'] not in QUIET and x['name'] != 'in_part']
        if inside:
            add('ERROR', line(c), '%s stands inside in_part(): in_part() goes inside the joint, never around it '
                '(rule SCAD-34)' % title)
        if moved:
            add('ERROR', line(c), '%s stands inside %s: a joint stands at the file\'s top level or in another '
                'joint\'s children, so its pivot and axis are in the design\'s frame. Put the transform or module '
                'call inside its children (rule SCAD-34)' % (title, what(moved[-1])))

    # A hand-made hinge: a part on a joint turned or moved on its own in_part() statement. Only what stands
    # after the statement's last joint counts: a transform before a joint is the check above's.
    shown = [(c, re.match(r'\s*"([^"]*)"', c['args'])) for c in calls if c['name'] == 'in_part']
    shown = [(c, m.group(1)) for c, m in shown if m]
    on = {p for c, p in shown if any(x['name'] in JOINT_ARGS for x in
                                     [x for st in c['opened'] for x in st] + c['stmt'][:c['stmt'].index(c)])}
    for c, p in shown:
        k = max([i for i, x in enumerate(c['stmt']) if x['name'] in JOINT_ARGS], default=-1)
        hand = [x['name'] for x in c['stmt'][k + 1:] if x['name'] in ('rotate', 'translate')]
        if p in on and hand:
            add('ERROR', line(c), 'in_part("%s") has a %s() on its statement, but the part is on a joint: it moves '
                'only by its hinge() or slide(), and a transform there could turn it by hand, which the viewer and '
                'the hinge test can\'t see. A shape on a joint goes inside the part\'s own module (rule SCAD-34)'
                % (p, hand[0]))

    # NOT_TOGETHER: two drivers, each with a [from, to] range.
    for m in re.finditer(r'\becho\s*(\()\s*"NOT_TOGETHER"', bare):
        args = split_args(bare[m.end(1):close_of(blank_strings(bare), m.start(1)) - 1])
        no = bare.count('\n', 0, m.start()) + 1
        names = [re.fullmatch(r'"([^"]*)"', x) for x in args[1::2]]
        ranges = args[2::2]
        if len(args) != 5 or not all(names) or names[0].group(1) == names[1].group(1) or \
                not all(re.fullmatch(r'\[.*\]', x, re.S) and len(split_args(x[1:-1])) == 2 for x in ranges):
            add('ERROR', no, 'this NOT_TOGETHER is not well formed: write echo("NOT_TOGETHER", "driver", '
                '[from, to], "other_driver", [from, to]) with two different drivers (rule SCAD-34)')
            continue
        for x in names:
            if x.group(1) not in driving:
                add('ERROR', no, 'NOT_TOGETHER names %s, which moves no hinge() or slide(): it names two drivers '
                    '(rule SCAD-34)' % x.group(1))


def own_files(path, text):
    """The code of the design's own include files in the project, nested ones too, comments blanked,
    one after another: a design split into a file per part and a skeleton (rule DESIGN-44) uses its parameters,
    paints its colors and may define paint() and in_part() there. Library files (BOSL2) aren't its own."""
    return '\n'.join(no_comments(scad_params.read_utf8(f)) for f in scad_params.includes(path, text))


def lint(path, publish=False, text=None):
    """[(level, line, text)] for the design: level is ERROR, WARNING or NOTE; line 0 = the whole file.
    text: the design's text as the run read it, in place of the file's."""
    given = text
    if text is None:
        text = scad_params.read_utf8(path)
    found = []
    add = lambda lvl, no, msg: found.append((lvl, no, msg))
    lines = code_lines(text)
    bare = no_comments(text)
    own = own_files(path, text)      # the design's own included files, for what is used or defined there
    assigns = scad_params.top_level(text)
    names = {}
    for a in assigns:
        if a['name'] in names:
            add('ERROR', a['line'], '%s is set twice (first on line %d). OpenSCAD keeps only the last one, '
                'everywhere in the file (rule SCAD-2)' % (a['name'], names[a['name']]))
        names.setdefault(a['name'], a['line'])

    # The kit's names (rule SCAD-5).
    if 'part' not in names:
        add('ERROR', 0, 'no part = "all"; in the Hidden tab: the kit exports each part with -D part=NAME (rule SCAD-5)')
    if '$color_only' not in names:
        add('ERROR', 0, 'no $color_only = ""; in the Hidden tab: the kit exports each color with it (rule SCAD-6)')
    if not re.search(r'^\s*module\s+paint\s*\(', text + '\n' + own, re.M):
        add('ERROR', 0, 'no paint() module: every color goes through paint("name") so it can be exported alone (rule SCAD-6)')
    try:
        lay = scad_parts.layout(path, given)
    except SystemExit as e:
        add('ERROR', 0, str(e))
        lay = None
    if lay:
        if len(lay['parts']) > 1:
            if '$part_only' not in names:
                add('ERROR', 0, 'more than one part but no $part_only = ""; in the Hidden tab: the kit shows each part '
                    'where it sits in "all" with it (rule SCAD-5)')
            if not re.search(r'^\s*module\s+in_part\s*\(', text + '\n' + own, re.M):
                add('ERROR', 0, 'more than one part but no in_part() module: each part goes in in_part("name") '
                    '(rule SCAD-5, see openscad/template/design.scad)')
            for p in lay['parts']:
                if not re.search(r'in_part\s*\(\s*"%s"\s*\)' % re.escape(p), bare + '\n' + own):
                    add('ERROR', names.get('parts', 0), 'part "%s" is in parts but no in_part("%s") shows it' % (p, p))
            if 'all' in lay['parts']:
                add('ERROR', names.get('parts', 0), '"all" is the whole model, not a part name')
        for no, line in enumerate(bare.splitlines(), 1):
            for q in re.findall(r'in_part\s*\(\s*"([^"]*)"', line):
                if q not in lay['parts'] and q != 'all':
                    add('ERROR', no, 'in_part("%s"): "%s" is not in parts, so it is never exported (rule SCAD-5)'
                        % (q, q))
        used = set(re.findall(r'paint\s*\(\s*"([^"]+)"', bare + '\n' + own))
        for no, code, raw, depth in lines:
            if re.search(r'\bpaint\s*\(\s*[^")\s]', code) and not re.match(r'^\s*module\s+paint\b', code):
                add('WARNING', no, 'paint() of a variable: the kit can only check and export colors written as '
                    'paint("name"). Write the color name (rule SCAD-6)')
        listed = {c for cs in lay['colors'].values() for c in cs}
        if not listed and len(used) > 1:
            add('WARNING', 0, 'paints %d colors (%s) but colors is empty, so every part exports as one filament. '
                'List them: colors = [["part", ["%s", ...]]] (rule SCAD-6)' % (len(used), ', '.join(sorted(used)), sorted(used)[0]))
        for c in sorted(used - listed):
            if listed:
                add('ERROR', 0, 'paint("%s") is used but "%s" is in no part\'s colors, so it would never be exported' % (c, c))
        for c in sorted(listed - used):
            add('WARNING', names.get('colors', 0), 'color "%s" is in colors but nothing is painted "%s"' % (c, c))
    # The body of `module paint` is where color() belongs, on one line or several: it runs from the module
    # line to the end of its first statement (a `;` or the closing `}` back at the module's depth).
    in_paint, paint_lines = None, set()
    for no, code, raw, depth in lines:
        if in_paint is None and re.match(r'^\s*module\s+paint\b', code):
            in_paint = depth
        if in_paint is not None:
            paint_lines.add(no)
            after = depth + code.count('{') - code.count('}')
            if after == in_paint and (';' in code or '}' in code):
                in_paint = None
    for no, code, raw, depth in lines:
        if re.search(r'\bcolor\s*\(', code) and no not in paint_lines:
            add('ERROR', no, 'color() outside paint(): that part shows in every color export and the colors '
                'overlap (rule SCAD-6). Use paint("name")')

    # The kit's switches sit in the Hidden tab (rule SCAD-4): in a visible tab the Customizer would offer them.
    # One exception: part may sit in a visible tab as a dropdown of "all" and every part, so a
    # Customizer user can pick one part to download.
    for a in assigns:
        if a['name'] == 'part' and a['tab'] is not None and a['tab'].lower() != 'hidden':
            m = re.match(r'^\[([^\]:]*)\]$', (a['comment'] or '').strip())
            if m:
                offered = [x.strip().strip('"') for x in m.group(1).split(',') if x.strip()]
                want = ['all'] + (lay['parts'] if lay else [])
                if offered != want:
                    add('ERROR', a['line'], 'part offers [%s] but parts gives [%s]: the dropdown lists "all" and '
                        'then every part, in the same order (rule SCAD-4)' % (', '.join(offered), ', '.join(want)))
                continue
        if a['name'] in scad.SELECTORS and (a['tab'] or '').lower() != 'hidden' and \
                (a['tab'] is not None or a['before_module']):
            # Outside any tab, before the first module, the Customizer shows it under "Parameters".
            where = 'in tab "%s"' % a['tab'] if a['tab'] is not None else 'above every tab (the Customizer shows it)'
            add('ERROR', a['line'], '%s is %s: the kit sets it with -D, so it goes under /* [Hidden] */ '
                '(rule SCAD-4)' % (a['name'], where))

    # Parameters (rules SCAD-1, SCAD-3).
    try:
        params = scad_params.read(path, given)
    except SystemExit as e:
        # Keep going: the checks below (debug marks, includes ...) often name why OpenSCAD failed.
        add('ERROR', 0, str(e))
        params = []
    joint_lint(text, bare, params, add)
    first_module = next((no for no, code, raw, d in lines if d == 0 and re.match(r'\s*(module|function)\b', code)), None)
    for p in params:
        if p['problem']:
            add('ERROR', p['line'], '%s %s' % (p['name'], p['problem']))
            continue
        if p['favorite'] and not p['caption']:
            add('WARNING', p['line'], 'favorite %s has no comment line above it: the Customizer shows a bare name (rule SCAD-1)' % p['name'])
        if scad_params.numeric(p) and p['low'] is None and p['value'] is not None and not fixed(p):
            add('WARNING', p['line'], '%s has no range: the test only tries it a step either side. Add %s (rule SCAD-3)'
                % (p['name'], '// [low:step:high]' if p['favorite'] else '// range low:step:high'))
        if p['favorite'] and isinstance(p['value'], bool):
            add('WARNING' if publish else 'NOTE', p['line'], '%s is true/false: a checkbox in OpenSCAD, but not on every '
                'Customize site. Use %s = "yes"; // [yes, no] (rule SCAD-28)' % (p['name'], p['name']))
        body = '\n'.join([code for no, code, raw, d in lines if no != p['line']] + [own])
        if not re.search(r'(?<![\w$])%s(?!\w)' % re.escape(p['name']), body):
            add('WARNING', p['line'], '%s is set but never used' % p['name'])
    # A fit set from a test print belongs where a person can reach it (rule SCAD-1). By its name, or by its
    # help text. Only a plain number:
    # a value worked out from others (squeeze = min(grip_squeeze, ...)) is not one a person sets.
    for a in assigns:
        if (a['tab'] or '').lower() != 'hidden' or fixed(a) or a['name'] in scad.SELECTORS or \
                not re.fullmatch(r'-?\d+(\.\d*)?|-?\.\d+', a['expr'].strip()):
            continue
        words = set(re.split(r'[_$]+', a['name'].lower()))
        if words & FIT_NAMES or FIT_TEXT.search((a['comment'] or '') + ' ' + (a.get('caption') or '')):
            add('WARNING', a['line'], '%s looks like a fit a person sets from a test print, but it is in the Hidden '
                'tab, so no one downloading the design can change it. Make it a favorite in a /* [Fit] */ tab after '
                'the others, or mark it // fixed-ok: <why> when it is not a fit (rule SCAD-1)' % a['name'])
    visible = [a for a in assigns if a['tab'] is not None and a['tab'].lower() != 'hidden']
    hidden_at = next((a['line'] for a in assigns if (a['tab'] or '').lower() == 'hidden'), None)
    for a in visible:
        if hidden_at and a['line'] > hidden_at:
            add('WARNING', a['line'], 'favorite %s comes after the Hidden tab; favorites go first (rule SCAD-1)' % a['name'])
    loose = [a for a in assigns if a['tab'] is None and a['before_module'] and a['name'] not in scad.SELECTORS
             and not a['name'].startswith('$')]
    for a in loose:
        add('WARNING', a['line'], '%s is above every Customizer tab, so the Customizer shows it as a favorite in a '
            '"Parameters" tab. Put it under a /* [Tab] */ or /* [Hidden] */ line (rule SCAD-1)' % a['name'])

    # Bare sizes inside modules (rule SCAD-12), speed (rule SCAD-13).
    bare = []
    for no, code, raw, depth in lines:
        if depth == 0 and not re.match(r'\s*module\b', code) or 'fixed-ok' in raw:
            continue
        for m in NUM.finditer(code):
            v = float(m.group(1))
            before, after = code[:m.start()].rstrip(), code[m.end():].lstrip()
            factor = before.endswith(('*', '/')) or after.startswith(('*', '/'))
            # A list index (p[3], f(x)[0]) or children(3) counts things, it isn't a size.
            index = (re.search(r'[\w\])]\s*\[\s*$', before) and after.startswith(']')) \
                or (re.search(r'\bchildren\s*\(\s*$', before) and after.startswith(')'))
            if v not in PLAIN and not factor and not index and not re.search(r'\$f[ans]\s*=\s*$', before):
                bare.append((no, m.group(1)))
    if bare:
        add('NOTE', bare[0][0], '%d bare number%s inside modules: %s. A size belongs in a parameter or '
            'a share of one; a fixed one says why with // fixed-ok: <why> (rule SCAD-12)'
            % (len(bare), '' if len(bare) == 1 else 's',
               ', '.join('line %d (%s)' % b for b in bare[:8])))
    if not any(a['name'] in ('$fa', '$fs', '$fn') for a in assigns):
        add('WARNING', 0, 'no $fa and $fs at the top, so curves use OpenSCAD\'s coarse defaults. Add '
            '$fa = 6; $fs = 0.4; (rule SCAD-13)')
    loose_shapes = []
    # The code of all lines joined, so a call whose arguments run on to the next line is read whole.
    starts, joined = [], ''
    for no, code, raw, depth in lines:
        starts.append((len(joined), no))
        joined += code + '\n'
    for m in re.finditer(r'\b(cube|cylinder|square|linear_extrude|cuboid|cyl|rect)\s*\(', joined):
        depth, end = 1, m.end()
        while end < len(joined) and depth:
            depth += {'(': 1, ')': -1}.get(joined[end], 0)
            end += 1
        args = joined[m.end():end - 1]
        # center= by name, anchor= (BOSL2), or center given by place: cube(10, true), square(s, false).
        if not re.search(r'\b(center|anchor)\s*=', args) and not re.search(r'(^|,)\s*(true|false)\s*(,|$)', args):
            no = [n for at, n in starts if at <= m.start()][-1]
            loose_shapes.append((no, m.group(1)))
    if loose_shapes:
        add('NOTE', loose_shapes[0][0], '%d shape%s without center= or anchor=: %s. Say where each one sits '
            '(rule SCAD-19)' % (len(loose_shapes), '' if len(loose_shapes) == 1 else 's',
                                ', '.join('line %d (%s)' % b for b in loose_shapes[:8])))
    for no, code, raw, depth in lines:
        m = re.search(r'\$fn\s*=\s*(\d+)', code)
        if m and depth == 0 and int(m.group(1)) > MAX_FN:
            add('WARNING', no, '$fn = %s for the whole file makes every curve slow. Use $fa and $fs, or $fn on the '
                'one part that needs it (rule SCAD-13)' % m.group(1))
        if re.search(r'\bminkowski\s*\(', code):
            add('WARNING' if publish else 'NOTE', no, 'minkowski() is slow, and can time out on MakerWorld\'s Customize. '
                'BOSL2\'s rounding= or offset() is quicker (rule SCAD-13)')

    # Debug marks left in (rule SCAD-32): ! renders only its piece, * drops one, % and # are preview only.
    by_line = {}
    for no, mk in debug_marks(lines):
        by_line.setdefault(no, set()).add(mk)
    for no, marks in sorted(by_line.items()):
        for mk in sorted(marks, key='!*%#'.index):
            add('ERROR' if mk in '!*%' or publish else 'WARNING', no, 'debug mark %s left in: %s (rule SCAD-32)' % (
                mk, {'!': 'only this piece is exported, the rest is dropped', '*': 'this piece is switched off',
                     '%': 'this piece is a ghost, never exported', '#': 'this piece is only highlighted'}[mk]))

    # Files it reads (rules SCAD-23, SCAD-24).
    for no, code, raw, depth in lines:
        for kind, f in re.findall(r'\b(include|use)\s*<([^>]+)>', raw.split('//')[0]):
            if f.startswith(LIBS_BOTH):
                if kind == 'use' and f.startswith('BOSL2/std'):
                    add('ERROR', no, 'BOSL2 needs include <BOSL2/std.scad>, not use: its constants (BOT, TOP ...) '
                        'come only with include')
                continue
            here = os.path.join(os.path.dirname(os.path.abspath(path)), f)
            if publish:
                add('ERROR', no, '%s <%s>: MakerWorld and Thingiverse take one file plus the libraries they bundle. Run '
                    'scad_bundle.py to inline it (rule SCAD-24)' % (kind, f))
            elif not os.path.exists(here):
                add('NOTE', no, '%s <%s> is not next to the design; it comes from a library folder. Fine here, but it '
                    'must be inlined or bundled before publishing (rule SCAD-24)' % (kind, f))
        if re.search(r'\bimport\s*\(', code) and publish:
            add('ERROR', no, 'import() of a mesh: the Customizer sites take no extra files (rule SCAD-24)')
        if re.search(r'\bsurface\s*\(', code) and publish:
            add('ERROR', no, 'surface() reads a file: the Customizer sites take no extra files (rule SCAD-24)')
    # Plain ASCII in a file going to the sites (rule SCAD-24).
    odd = [no for no, raw in enumerate(text.splitlines(), 1) if any(ord(c) > 127 for c in raw)]
    if odd:
        add('ERROR' if publish else 'NOTE', odd[0], 'letters outside plain ASCII on line%s %s: a published file '
            'keeps names and comments in ASCII (rule SCAD-24)' % ('' if len(odd) == 1 else 's',
                                                                ', '.join(map(str, odd[:8]))))
    if publish:
        kept = os.path.join(os.path.dirname(os.path.abspath(path)), 'out', '.versions')
        n = len([f for f in os.listdir(kept) if f.endswith('.scad')]) if os.path.isdir(kept) else 0
        if n:
            add('NOTE', 0, 'out/.versions holds %d old cop%s of this design, with every name and comment it ever had. '
                'Git leaves it out; keep it out of a zip or a shared folder too, and delete it after taking a name '
                'out (rule SCAD-26)' % (n, 'y' if n == 1 else 'ies'))
    if publish and lay and len(lay['parts']) > 1:
        add('NOTE', 0, 'more than one part: MakerWorld exports what part="all" shows, so lay the parts out '
            'flat on the plate there (rule SCAD-25)')
    return sorted(found, key=lambda x: ({'ERROR': 0, 'WARNING': 1, 'NOTE': 2}[x[0]], x[1]))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('scad')
    ap.add_argument('--publish', action='store_true')
    a = ap.parse_args()
    found = lint(a.scad, a.publish)
    for lvl, no, msg in found:
        print('%s%s: %s' % (lvl, ' line %d' % no if no else '', msg))
    errors = sum(1 for f in found if f[0] == 'ERROR')
    print('LINT FAILED: %d error%s' % (errors, '' if errors == 1 else 's') if errors else 'LINT PASSED')
    sys.exit(1 if errors else 0)


if __name__ == '__main__':
    main()
