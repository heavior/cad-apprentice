"""Checks a design's folder and writes its page: the page of a part made from scratch (rule BASIC-2).

  python3 <kit>/tools/design_page.py <project folder>

A part made from scratch, not copied from a real object, has no research and nothing to trace. Its
page shows, in this order:

1. the pictures and sketches the person gave: design/from-you/, then the sketches they draw on the
   page itself (Sketch, in the viewer), oldest first;
2. the agent's sketches of how it understands the part: design/sketches/;
3. the person's notes: their own words as they gave them (design/brief.md), then the notes they leave
   on the page, each with the agent's answers.

Pictures show in the order of their names. A picture's caption is the text file beside it with the
same name: sketches/01-side.png and sketches/01-side.txt. The page is written to design/index.html,
one self-contained file, no scripts, no web requests, pictures by relative path, ready to read and
print. The viewer's server sends the same page at /design with its script: a pen on each picture,
Sketch, and a note box (build(project, served=True)).

Problems: no brief.md, or one with no words (the person's words aren't written down); no sketch of
the agent's yet; a sketch with no caption; a file the page can't show (not a picture, an SVG, a link
that leads out of its folder, or a folder). The page is written even when there are problems. Exit 0
clean, 1 problems found, 2 no project folder. Plain Python, standard library only.
"""
import html, importlib.util, os, pathlib, sys

sys.dont_write_bytecode = True


def _research_page():
    """tools/research_page.py, loaded by its path (as the viewer's server loads it: tools/ on sys.path
    would let the kit's trace.py stand in for Python's own). The page's look, its large views and the
    notes are shared with the research page."""
    if 'research_page' in sys.modules:
        return sys.modules['research_page']
    spec = importlib.util.spec_from_file_location(
        'research_page', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'research_page.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


rp = _research_page()       # the viewer's server sets it to the copy it loaded

FOLDER = 'design'
FROM_YOU, SKETCHES, BRIEF = 'from-you', 'sketches', 'brief.md'
SHOWN = (FROM_YOU, SKETCHES)      # the folders the page and the viewer's server show pictures from
CAPTION = '.txt'
CAPTION_MAX = 4000                # characters of a caption the page shows
BRIEF_MAX = 1 << 20               # bytes of brief.md the page reads

CSS = '''.brief{white-space:pre-wrap;background:#fff;border:1px solid var(--line);border-radius:8px;padding:10px 12px;margin-top:10px}
.gallery{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:12px;margin-top:10px}
.gallery figure{margin:0}.gallery .pic{aspect-ratio:4/3;background:#fff}.gallery .pic img{object-fit:contain}
.gallery figcaption{font-size:13px;margin-top:4px;white-space:pre-wrap}.gallery figcaption .when{display:block}
.bhead .step{font-weight:700;color:var(--soft);font-size:13px;padding-top:3px}
'''


def e(x):
    return html.escape(str(x), quote=True)


def folder_of(project):
    return os.path.join(str(project), FOLDER)


def inside(project):
    """True when design/ leads inside the project (not to the project itself)."""
    try:
        root = pathlib.Path(project).resolve()
        top = (root / FOLDER).resolve()
    except (ValueError, OSError, RuntimeError):
        return False
    return top.is_relative_to(root) and top != root


def sends(project, rel):
    """True when the viewer's server sends rel (a path inside design/) to the page: a picture inside
    design/from-you/ or design/sketches/ (links followed), each folder leading inside design/, and
    design/ inside the project. serve.py's design_file uses it, so both pages show the same pictures."""
    if not isinstance(rel, str) or not rel:
        return False
    try:
        root = pathlib.Path(project).resolve()
        top = (root / FOLDER).resolve()
        f = (top / rel).resolve()
        subs = [(top / n).resolve() for n in SHOWN]
    except (ValueError, OSError, RuntimeError):
        return False
    return (top.is_relative_to(root) and top != root and f.suffix.lower() in rp.IMAGES
            and any(f.parent == s and s.is_relative_to(top) and s != top for s in subs))


def caption_of(path):
    """The text file beside a picture with its name (01-side.png: 01-side.txt), or None."""
    cap = os.path.splitext(path)[0] + CAPTION
    if not rp.plain(cap):
        return None
    try:
        with open(cap, encoding='utf-8', errors='replace') as f:
            return f.read(CAPTION_MAX).strip()
    except OSError:
        return None


def pictures(project, sub, bad):
    """The pictures in design/<sub>/ the page shows, in the order of their names: [{file, path, caption,
    mtime}]. What it can't show goes into bad."""
    d = os.path.join(folder_of(project), sub)
    if not os.path.isdir(d):
        return []
    if not sends(project, sub + '/x.png'):
        bad.append('design/%s/ leads out of the design folder, so the viewer shows nothing in it' % sub)
        return []
    out = []
    for n in sorted(os.listdir(d), key=lambda n: (n.lower(), n)):
        if n.startswith('.'):
            continue
        p, rel = os.path.join(d, n), '%s/%s' % (sub, n)
        ext = os.path.splitext(n)[1].lower()
        if ext == CAPTION and rp.plain(p):
            continue                                        # a caption, shown under its picture
        if not sends(project, rel) or not os.path.isfile(p):
            why = ('an SVG can hold a script; save it as a PNG' if ext == '.svg'
                   else 'a folder' if os.path.isdir(p)
                   else 'a link that leads out of its folder' if ext in rp.IMAGES
                   else 'not a picture (%s)' % ', '.join(rp.IMAGES))
            bad.append('design/%s isn\'t shown: %s' % (rel, why))
            continue
        try:
            mtime = os.stat(p).st_mtime_ns
        except OSError:
            continue
        out.append({'file': rel, 'path': p, 'caption': caption_of(p), 'mtime': mtime})
    return out


def brief_of(project):
    """design/brief.md's words, or None when there's no such plain file."""
    p = os.path.join(folder_of(project), BRIEF)
    if not rp.plain(p):
        return None
    try:
        with open(p, 'rb') as f:
            return f.read(BRIEF_MAX).decode('utf-8', errors='replace')
    except OSError:
        return None


def notes(project, notes_dir=None):
    """The notes left on the design page, oldest first (research_page.notes_of with the design block).
    A project with no research/ also shows its research notes that name no part: the page of a project
    with no research was the sketches page before, and its sketches stay the person's. The notes left
    in the 3D viewer show here too, each in its place in time."""
    d = notes_dir if notes_dir is not None else os.path.join(str(project), 'notes')
    out = rp.notes_of('', d, key='design') + rp.notes_of('', d, key='model')
    if not os.path.lexists(os.path.join(str(project), 'research')):
        out += [x for x in rp.notes_of('', d) if x['part'] is None]
    out.sort(key=lambda x: x['order'])
    return out


def state(project, notes_dir=None):
    """What the page shows, as plain data: each picture with its time, the brief's and the notes'.
    The viewer's server sends it at /design.json; the page asks for it every few seconds and fetches
    itself again when it changes."""
    bad = []
    pics = [[x['file'], x['mtime'], x['caption']] for sub in SHOWN for x in pictures(project, sub, bad)]
    brief = os.path.join(folder_of(project), BRIEF)
    d = pathlib.Path(notes_dir if notes_dir is not None else os.path.join(str(project), 'notes'))
    seen = []
    if d.is_dir() and not d.is_symlink():
        for n in sorted(os.listdir(d)):
            if n.endswith('.json') or n == '.had':
                try:
                    seen.append([n, os.stat(d / n).st_mtime_ns])
                except OSError:
                    pass
    try:
        brief_t = os.stat(brief).st_mtime_ns if rp.plain(brief) else None
    except OSError:
        brief_t = None
    return {'design': True, 'pictures': pics, 'brief': brief_t, 'notes': seen, 'problems': bad}


def src_of(x, served):
    return '/%s/%s?v=%d' % (FOLDER, x['file'], x['mtime']) if served else x['file']


def figure(x, href, boxes, who, i=None):
    """A picture with its caption under it; i, its place in the 2D viewer's list (served only)."""
    cap = x['caption']
    words = e(cap) if cap else '<span class="when">%s</span>' % e(os.path.basename(x['file']))
    extra = ' data-part="" data-i="%d"' % i if i is not None else ''
    img = rp.pic(href, '%s, %s' % (who, e(cap or os.path.basename(x['file']))), boxes)
    if extra:
        img = img.replace('><img ', extra + '><img ', 1)
    return '<figure>%s<figcaption>%s</figcaption></figure>' % (img, words)


def block(sid, step, title, desc, body):
    return ('<section class="block card" id="%s"><div class="bhead"><span class="step">%s</span><div><h2>%s</h2>'
            '<div class="desc">%s</div></div><div class="acts"></div></div>%s</section>' % (sid, step, e(title), desc, body))


def build(project, served=False, notes_dir=None, model=None, research=False):
    """-> (page, problems). The page as served (with the viewer's script and data) or as a file.
    model: whether the project has a model yet, for the served page's switch (None: unknown); research:
    whether it has a research page too."""
    bad = []
    yours, mine = pictures(project, FROM_YOU, bad), pictures(project, SKETCHES, bad)
    brief = brief_of(project)
    if brief is None:
        bad.append('no design/brief.md: write down the person\'s words, as they gave them, before the first sketch')
    elif not brief.strip():
        bad.append('design/brief.md has no words: write down the person\'s words, as they gave them')
    if not mine:
        bad.append('no sketch of yours in design/sketches/: draw how you understand the part before the first '
                   'build (rule BASIC-2)')
    bad += ['design/%s has no caption: write what it shows in %s' % (x['file'], os.path.splitext(
        os.path.basename(x['file']))[0] + CAPTION) for x in mine if not x['caption']]
    said = notes(project, notes_dir)
    boxes = rp.Boxes()
    notes_root = '/notes/' if served else '../notes/'
    items, i = [], 0

    figs = []
    for x in yours:
        figs.append(figure(x, src_of(x, served), boxes, 'from you', i if served else None))
        items.append({'file': x['file'], 'src': rp.url(src_of(x, True)), 'caption': x['caption'] or '', 'from': 'you'})
        i += 1
    drawn = [x for x in said if x['on'] == 'paper' and x['picture']]
    for x in drawn:
        t = e(rp.note_time(x['name']))
        figs.append('<figure>%s<figcaption><span class="when">your sketch, %s</span>%s</figcaption></figure>' % (
            rp.pic(notes_root + x['picture'], 'your sketch, %s' % t, boxes, 'pic sketchpic', 'your sketch'), t,
            e(x['text'])))
    one = ('<div class="gallery">%s</div>' % ''.join(figs) if figs else
           '<p class="when">None yet. Pictures you give your agent go in design/from-you/; Sketch opens blank paper.</p>')

    figs = []
    for x in mine:
        figs.append(figure(x, src_of(x, served), boxes, 'your agent\'s sketch', i if served else None))
        items.append({'file': x['file'], 'src': rp.url(src_of(x, True)), 'caption': x['caption'] or '', 'from': 'agent'})
        i += 1
    two = ('<div class="gallery">%s</div>' % ''.join(figs) if figs else
           '<p class="when">None yet. Your agent sketches how it understands the part before it builds it.</p>')

    three = ('<div class="brief">%s</div>' % e(brief.strip()) if brief and brief.strip() else
             '<p class="when">Your words aren\'t written down yet.</p>')
    if said:
        three += '<div class="notes">%s</div>' % ''.join(rp.note_html(x, boxes, notes_root) for x in said)

    name = os.path.basename(os.path.abspath(str(project)))
    main = (block('from-you', '1', 'Your pictures and sketches', 'What you gave your agent to go on.', one)
            + block('sketches', '2', 'Your agent\'s sketches', 'How your agent understands the part, before it builds it. '
                    'Draw on any of them to correct it.', two)
            + block('notes', '3', 'Your notes', 'What you said, and the notes you leave on this page and in the 3D '
                    'viewer, with your agent\'s answers.', three))
    if bad:
        main += ('<details class="fold card" data-fold="problems"><summary>Problems (%d)</summary><ul>%s</ul></details>'
                 % (len(bad), ''.join('<li>%s</li>' % e(b) for b in bad)))
    data = {'design': True, 'research': research, 'model': model, 'problems': bad,
            'parts': [{'id': '', 'name': '', 'photos': items, 'renders': []}]}
    head = rp.served_head(data) if served else ''
    bar = '' if served else '<div id="filebar">%s</div>' % e(rp.FILEBAR)
    page = ('<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1"><title>%s · design</title>'
            '<style>%s%s</style>%s</head><body%s>\n%s<header id="top"><div class="ttl"><h1>%s</h1>'
            '<div class="sub">A part made from scratch</div></div><div class="grow"></div></header>\n'
            '<div id="wrap" class="alone"><main>%s</main></div>\n%s\n</body></html>\n') % (
        e(name), rp.CSS, CSS, head, ' data-no-model' if model is False else '', bar, e(name), main, '\n'.join(boxes.html))
    return page, bad


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print('usage: design_page.py <project folder>')
        return 2
    project = argv[0]
    if not os.path.isdir(project):
        print('%s is not a folder' % project)
        return 2
    if os.path.islink(folder_of(project)) or (os.path.exists(folder_of(project)) and not inside(project)):
        print('%s is a link or leads out of the project, so nothing is written there' % folder_of(project))
        return 2
    os.makedirs(folder_of(project), exist_ok=True)
    page, bad = build(project)
    path = os.path.join(folder_of(project), 'index.html')
    rp.write_page(path, page)
    for b in bad:
        print('problem: ' + b)
    st = state(project)
    print('wrote %s' % path)
    print('%d pictures from the person, %d sketches of yours, %d notes, %d problems' % (
        sum(1 for p in st['pictures'] if p[0].startswith(FROM_YOU + '/')),
        sum(1 for p in st['pictures'] if p[0].startswith(SKETCHES + '/')), len(notes(project)), len(bad)))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
