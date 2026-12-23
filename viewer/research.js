// The research page as the viewer's server sends it (D2, D11, D12, D19, D20 of the research viewer's
// plan). The server sends the file version's HTML with this script and, in #research-data, what it
// needs to know of each part. The script puts in what only a page with a server can do: the switch to
// the 3D page, Print, the filter chips, Sketch and Confirm, a pen on each picture, the note box under
// each block's notes, Tell my agent beside the problems, and the notes badge. A click on a photo or a
// render opens it in the 2D viewer (photo2d.js), where the person draws. After each note the page
// fetches itself again, so the block shows the note at once; and it looks at /research.json every
// 2 s, so a match or a check the agent writes shows without a reload (D14).
//
// The design page of a part made from scratch (tools/design_page.py) runs on it too, with no tracing:
// the switch, Print, Sketch, a pen on each picture, one note box under Your notes, and Tell my agent.
// Its notes carry a "design" block, and it looks at /design.json.

import { startUnseen } from './unseen.js';
import { TOAST_FOR, postNote, saved } from './post-note.js';
import { pages } from './pages.js';
import { NO_ANSWER, SERVER_OLD } from './words.js';

const $ = (s, root = document) => root.querySelector(s);
const $$ = (s, root = document) => [...root.querySelectorAll(s)];
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
const ICON = {
  pen: 'M3 17c3-1 4-6 7-9s5-4 7-5',
  sketch: 'M3 17l2-6 9-9 4 4-9 9zM12 4l4 4',
  check: 'M4 10l4 4 8-9',
  print: 'M5 8V3h10v5M5 14H3V8h14v6h-2M6 11h8v6H6z',
  cube: 'M10 2l7 4v8l-7 4-7-4V6zM3 6l7 4 7-4M10 10v8',
};
const svgi = (d) => `<svg viewBox="0 0 20 20"><path d="${d}" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
const FILTERS = {
  'All': () => true,
  'Moving': (p) => p.moving,
  'Not confirmed': (p) => !p.confirmed,
  'With notes': (p) => p.notes > 0,
};
const ANSWER_IN = 30_000;              // ms a request may take: one that never ends would stop the looks for good
const POLL = 2000;                     // ms between looks at /research.json, as the 3D page's at scene.json

let data = read();
const DESIGN = !!data.design;
const BASE = DESIGN ? '/design' : '/research';   // the page, and its state at BASE + '.json'
const KEY = DESIGN ? 'design' : 'research';      // the notes' block
let filter = 'All';
let viewer = null;                     // the 2D viewer, made on first use
let seen = null;                       // /research.json as the page shows it

function read() { return JSON.parse($('#research-data').textContent); }
const partOf = (id) => (data.parts ?? []).find((p) => p.id === id) ?? null;

// ----- what the served page adds to the file version's HTML -----
function inject() {
  const top = $('#top');
  $('.ttl', top).insertAdjacentHTML('afterend',
    '<div class="seg" title="One server shows both">' + ('noModel' in document.body.dataset
      ? '<a aria-disabled="true" class="off" title="No model yet: your agent builds it after the research">3D model</a>'
      : '<a href="/">3D model</a>') + `<a class="on" href="${BASE}">Project</a></div>`);
  // With a model, a quick way into the 3D viewer, beside Print.
  if (!('noModel' in document.body.dataset))
    top.insertAdjacentHTML('beforeend', `<a class="plain" id="go3d" href="/" title="The model your agent built, in the 3D viewer">${svgi(ICON.cube)}<span class="print-label">Open in 3D</span></a>`);
  top.insertAdjacentHTML('beforeend', `<button class="plain" id="printbtn" title="Print, or save as a PDF (⌘P)">${svgi(ICON.print)}<span class="print-label">Print</span></button>`);
  const toc = $('#toc');
  if (toc) toc.insertAdjacentHTML('afterbegin', `<div class="filters">${Object.keys(FILTERS).map((f) =>
    `<button class="chip${f === filter ? ' on' : ''}" data-filter="${esc(f)}">${esc(f)}</button>`).join('')}</div>`);
  if (DESIGN) injectDesign();
  const blocks = DESIGN ? [] : (data.parts ?? []).map((p) => [p, document.getElementById(p.id)]);
  for (const [p, sec] of blocks) {
    if (!sec) continue;
    const id = p ? p.id : '';
    const acts = $('.bhead .acts', sec);
    acts.insertAdjacentHTML('beforeend', `<button class="plain" data-sketch="${esc(id)}" title="Draw this part on blank paper or over the model">${svgi(ICON.sketch)}Sketch</button>`
      + (p ? `<button class="plain" data-confirm="${esc(id)}" title="Mark it right: the model matches the photos">${svgi(ICON.check)}Confirm</button>` : ''));
    const compose = `<div class="compose" data-part="${esc(id)}"><textarea placeholder="${p ? `A note about ${esc(p.name)} for your agent` : 'A note for your agent'}"></textarea><button class="primary">Send</button></div>`;
    const real = $('.po.real', sec);
    if (real) real.insertAdjacentHTML('beforebegin', compose); else sec.insertAdjacentHTML('beforeend', compose);
    if (!p) continue;
    // A pen on each photo, its lines, the model beside it and each render, in the order the data lists them.
    $$('.pp', sec).forEach((pp, i) => {
      for (const pic of $$('.pair > .pic:not(.none)', pp))
        addPen(pic, id, i, pic.classList.contains('traced') ? 'lines' : pic.classList.contains('model') ? 'model' : 'photo');
    });
    $$('.pic.render', sec).forEach((pic, i) => addPen(pic, id, p.photos.length + i, 'render'));
  }
  const problems = $('details[data-fold="problems"] summary');
  if (problems) problems.insertAdjacentHTML('beforeend', '<button class="plain" data-tell>Tell my agent</button>');
  if (!$('#toast')) {
    document.body.insertAdjacentHTML('beforeend', `<div id="banner" class="card" role="status" hidden></div>
<div id="toast" class="card" hidden></div>
<div id="unseen" class="card" role="status" hidden>
  <button id="unseen-btn" type="button" aria-expanded="false" aria-controls="unseen-pop"></button>
  <div id="unseen-pop" hidden>
    <p>To have your agent read them, send it this:</p>
    <div id="unseen-cmd"></div>
    <button id="unseen-copy" type="button">Copy</button>
  </div>
</div>`);
    startUnseen();
  }
  applyFilter();
  hold();
}

// The design page: Sketch on the person's block, a pen on each picture, the note box under the notes.
function injectDesign() {
  const acts = $('#from-you .bhead .acts');
  if (acts) acts.insertAdjacentHTML('beforeend', `<button class="plain" data-sketch="" title="Draw the part on blank paper or over a picture">${svgi(ICON.sketch)}Sketch</button>`);
  for (const pic of $$('.pic[data-i]')) addPen(pic, '', +pic.dataset.i, 'picture');
  const notes = $('#notes');
  if (notes) notes.insertAdjacentHTML('beforeend', '<div class="compose" data-part=""><textarea placeholder="A note for your agent"></textarea><button class="primary">Send</button></div>');
}

// Each picture opens the 2D viewer as it looks on the page: the lines over the photo in "Photo with its
// lines", a photo or its model side by side, a render alone.
const PENS = {
  photo: ['side', 'Draw on this photo'],
  lines: ['lines', 'Draw on the photo with its lines'],
  model: ['side', 'Draw on the photo and the model, side by side'],
  render: ['', 'Draw on this render'],
  picture: ['', 'Draw on this picture'],
};
function addPen(pic, part, i, kind) {
  const [mode, title] = PENS[kind];
  pic.dataset.part = part;
  pic.dataset.i = i;
  if (mode) pic.dataset.mode = mode;
  pic.insertAdjacentHTML('beforeend', `<button class="pen" title="${title}">${svgi(ICON.pen)}</button>`);
}

function applyFilter() {
  const keep = FILTERS[filter] ?? FILTERS.All;
  for (const b of $$('#toc .filters button')) b.classList.toggle('on', b.dataset.filter === filter);
  for (const p of data.parts ?? []) {
    const show = keep(p);
    const sec = document.getElementById(p.id);
    if (sec) sec.hidden = !show;
    for (const row of $$(`#toc a.row[href="#${CSS.escape(p.id)}"]`)) row.hidden = !show;
  }
}

// ----- notes -----
function toast(text, bad = false) {
  const t = $('#toast');
  t.textContent = text;
  t.classList.toggle('bad', bad);
  t.hidden = false;
  clearTimeout(t.timer);
  pages.whenShown(() => { clearTimeout(t.timer); t.timer = setTimeout(() => { t.hidden = true; }, TOAST_FOR); });
}

const composeOf = (part) => $(`.compose[data-part="${CSS.escape(part)}"]`);

// The blocks a note is on its way from: their buttons wait, so a second click sends no second note.
const TELL = '\n';                     // Tell my agent's own, no part's id
const going = new Set();
function hold() {
  for (const b of $$('.compose .primary')) b.disabled = going.has(b.closest('.compose').dataset.part);
  for (const b of $$('[data-confirm]')) b.disabled = going.has(b.dataset.confirm);
  for (const b of $$('[data-tell]')) b.disabled = going.has(TELL);
}

// A note with no picture (D3): the block's words, Confirm, or Tell my agent. The words sent leave their
// box, looked up again as the page may have been made anew; words typed in it meanwhile stay.
async function words(body, from) {
  if (going.has(from)) return;
  going.add(from);
  hold();
  let failed = null;
  try {
    await postNote({ time: new Date().toISOString(), ...body });
    const box = from === TELL ? null : $('textarea', composeOf(from) ?? document.createElement('div'));
    if (box && box.value.trim() === body.text) box.value = '';
  } catch (e) { failed = `Not saved: ${e.message}`; }
  try {
    if (!failed) await refresh();        // the buttons wait for the new page as well: the old one still asks
    toast(failed ?? saved(), !!failed);
  } finally {
    going.delete(from);
    hold();
  }
}

// The page again from the server, so the blocks show the new note, match or check. What the person
// has in hand stays: the boxes' words, the very box being typed in (its undo too), the filter, the notes
// opened with "more", the folds and the scroll. /research.json is read first, so the page is never
// older than what the next look compares with.
const get = (url) => fetch(url, { cache: 'no-store', signal: AbortSignal.timeout(ANSWER_IN) });
async function refresh() {
  let state, text;
  try {
    const s = await get(BASE + '.json');
    if (s.ok) state = await s.text();
    const res = await get(BASE);
    if (!res.ok) return;
    text = await res.text();
  } catch { return; }
  const kept = new Map($$('.compose').map((c) => [c.dataset.part, $('textarea', c).value]));
  const box = document.activeElement?.closest?.('.compose') ? document.activeElement : null;
  const caret = box && [box.closest('.compose'), box.selectionStart, box.selectionEnd, box.scrollTop];
  const more = new Set($$('input.more:checked').map((i) => i.id));
  const folds = new Map($$('details.fold').map((d) => [d.dataset.fold, d.open]));
  const y = scrollY;
  const fresh = new DOMParser().parseFromString(text, 'text/html');
  const stay = new Set([$('#v2d'), $('#toast'), $('#banner'), $('#unseen'), $('#ask'), ...$$('.abubble')]);
  for (const n of [...document.body.childNodes]) if (!stay.has(n)) n.remove();
  const first = document.body.firstChild;
  for (const n of [...fresh.body.childNodes]) document.body.insertBefore(document.adoptNode(n), first);
  $('#research-data').textContent = $('#research-data', fresh).textContent;
  // What the page says of itself, as whether there is a model yet: the switch goes by it.
  for (const k of Object.keys(document.body.dataset)) if (!(k in fresh.body.dataset)) delete document.body.dataset[k];
  Object.assign(document.body.dataset, fresh.body.dataset);
  data = read();
  inject();
  hold();                              // the new buttons of a note still on its way wait too
  // The open 2D viewer takes its part's new pictures too, or closes when they are gone.
  if (viewer?.isOpen && viewer.part) viewer.update(partOf(viewer.part.id));
  for (const c of $$('.compose')) if (kept.has(c.dataset.part)) $('textarea', c).value = kept.get(c.dataset.part);
  for (const i of $$('input.more')) i.checked = more.has(i.id);
  for (const d of $$('details.fold')) if (folds.has(d.dataset.fold)) d.open = folds.get(d.dataset.fold);
  const now = caret && composeOf(caret[0].dataset.part);
  if (now) {
    now.replaceWith(caret[0]);
    hold();
    box.focus({ preventScroll: true });
    if (box.matches('textarea')) { box.setSelectionRange(caret[1], caret[2]); box.scrollTop = caret[3]; }
  }
  scrollTo(0, y);
  if (state !== undefined) seen = state;
}

// The agent's trace.py match and verdict write each file whole (write_atomic), so a change is taken
// at first sight, not on the second look as the 3D page does. Not while a picture is open large: its
// box would close; the change shows when it is closed. Nor while the 3D page is shown over this one
// (pages.js): the server works the whole research out for each look, so the next is when it shows again.
// Nor while a word is half made with an input method (Japanese, Chinese): a box moved would drop it.
let looking = false, lookTimer = 0, composing = false;
document.addEventListener('compositionstart', () => { composing = true; });
document.addEventListener('compositionend', () => { composing = false; });
async function look() {
  if (looking) return;
  looking = true;
  clearTimeout(lookTimer);
  try {
    if (pages.shown && !composing && !$('input.pick:checked') && !$('#big')) {
      const res = await get(BASE + '.json');
      const old = res.headers.get('X-Server-Old') ? SERVER_OLD : '';
      if ($('#banner').textContent !== old) $('#banner').textContent = old;
      $('#banner').hidden = !old;
      if (res.ok) {
        const text = await res.text();
        if (seen === null) seen = text;
        else if (text !== seen) await refresh();
      }
    }
  } catch { /* the server stopped: the page stays as it was */ }
  looking = false;
  lookTimer = setTimeout(look, POLL);
}
pages.onShow(look);

pages.onFail(() => toast(`The 3D page didn't open: ${NO_ANSWER}`, true));

// The 2D viewer, one for the page however quick the clicks; null (and said so) when it can't be loaded.
let making = null;
async function open2d() {
  making ??= import('./photo2d.js').then(({ Viewer2D }) => {
    window.research.viewer = viewer = new Viewer2D({ saved: async (said) => { await refresh(); toast(said); }, gone: (said) => toast(said), key: KEY });
    return viewer;
  });
  try { return await making; } catch {
    making = null;
    toast(`The picture didn't open: ${NO_ANSWER}`, true);
    return null;
  }
}

// ----- what the page remembers -----
// A reload loses no words: the boxes' and the 2D viewer's comment with its marks, kept in the browser
// until they are sent, cleared or discarded, one entry per project (the server's key for its folder), as
// the 3D page keeps its own (app.js). The entry goes with the last of them.
const MEMORY = 1;                      // the entry's version: another one is ignored
const KEEP_EVERY = 500;                // ms between looks for a change
let memoryKey = null, keptText = '', recalled = false, askedAt = 0;

async function recall() {
  askedAt = Date.now();
  let m = null;
  try {
    const { project } = await (await get('/alive')).json();
    if (typeof project !== 'string' || !/^[0-9a-f]{1,40}$/.test(project)) return;
    memoryKey = `view:${project}:${KEY}`;
    keptText = localStorage.getItem(memoryKey) ?? '';
    m = JSON.parse(keptText || 'null');
  } catch { /* no server, no storage or a broken entry: the page starts fresh */ }
  if (!memoryKey || recalled) return;
  try {
    if (m?.v !== MEMORY) return;
    for (const [part, text] of Object.entries(m.boxes ?? {})) {
      const box = $('textarea', composeOf(part) ?? document.createElement('div'));
      if (box && !box.value && typeof text === 'string') box.value = text;
    }
    const n = m.viewer, part = n && n.part != null ? partOf(n.part) : null;
    if (!n || viewer?.isOpen) return;
    const v = n.part != null && !part ? null : await open2d();
    if (v?.isOpen || (v && await v.recall(part, n)) || (!v && part)) return;
    // Its picture or its part is gone: the marks have no place, and the words go in the part's box, or are said.
    const words = typeof n.text === 'string' ? n.text.trim() : '', box = part && $('textarea', composeOf(n.part) ?? document.createElement('div'));
    const free = words && box && !box.value.trim();
    if (free) box.value = n.text;
    toast('Your unsaved comment is gone, because its picture is.' + (free ? ' Its words are in the note box.' : words ? ` It said: ${words}` : ''), true);
  } catch { /* an entry that doesn't fit the page any more */ } finally { recalled = true; }
}

function keep() {
  if (!recalled) {                     // the server didn't answer at the start: ask again now and then
    if (!memoryKey && Date.now() - askedAt > 5000) recall();
    return;
  }
  const boxes = Object.fromEntries($$('.compose').map((c) => [c.dataset.part, $('textarea', c).value]).filter(([, t]) => t.trim()));
  const note = viewer?.memory() ?? null;
  const text = note || Object.keys(boxes).length ? JSON.stringify({ v: MEMORY, viewer: note, boxes }) : '';
  if (text === keptText) return;
  try {
    if (text) localStorage.setItem(memoryKey, JSON.stringify({ ...JSON.parse(text), at: Date.now() }));
    else localStorage.removeItem(memoryKey);
    keptText = text;
  } catch { /* no storage, or it is full */ }
}
setInterval(keep, KEEP_EVERY);
addEventListener('pagehide', keep);
document.addEventListener('visibilitychange', keep);

// ----- clicks -----
document.addEventListener('click', async (e) => {
  const t = e.target;
  if (t.closest('#v2d')) return;
  if (t.closest('#printbtn')) { window.print(); return; }
  const f = t.closest('#toc .filters button');
  if (f) { filter = f.dataset.filter; applyFilter(); return; }
  const tell = t.closest('[data-tell]');
  if (tell) {
    e.preventDefault();              // the summary would fold the list
    const list = data.problems ?? [];
    words({ ...(DESIGN ? { design: {} } : { research: { part: data.problems_part ?? null } }),
      text: `Problems ${DESIGN ? 'on the design page' : 'in the research'} (${list.length}):\n${list.map((x) => `- ${x}`).join('\n')}` }, TELL);
    return;
  }
  // A part is looked up when it is used: the page may have fetched itself again meanwhile, without it.
  const sk = t.closest('[data-sketch]');
  if (sk) {
    const v = await open2d(), id = sk.dataset.sketch, p = id || DESIGN ? partOf(id) : null;
    if (v && (!id || p)) v.sketch(p);
    return;
  }
  const ok = t.closest('[data-confirm]');
  if (ok) {
    const p = partOf(ok.dataset.confirm);
    if (!p) return;
    const box = $(`.compose[data-part="${CSS.escape(p.id)}"] textarea`);
    const body = { research: { part: p.id }, confirm: true, text: box ? box.value.trim() : '' };
    if (p.checks && p.checks.of > 0) body.checks = p.checks;
    words(body, p.id);
    return;
  }
  const send = t.closest('.compose .primary');
  if (send) {
    const c = send.closest('.compose'), box = $('textarea', c), text = box.value.trim();
    if (!text) return;
    words({ ...(DESIGN ? { design: {} } : { research: { part: c.dataset.part || null } }), text }, c.dataset.part);
    return;
  }
  // A photo, the model beside it or a render opens in the 2D viewer to look at; its pen opens it to draw on.
  const pic = t.closest('.pic[data-i]');
  if (pic) {
    e.preventDefault();               // not the large view: the viewer is the large view here
    const v = await open2d(), p = partOf(pic.dataset.part);
    if (v && p) v.show(p, +pic.dataset.i, pic.dataset.mode || 'side', !!t.closest('.pen'));
    return;
  }
  // Every other picture of the page opens in the 2D viewer too, on its own (his rule: every preview the
  // same, each with Comment): a note's picture, a source's, a document's figure, a decal's.
  const label = t.closest('label[for^="see-"]');
  const it = label && !label.closest('.box') && loose(label);
  if (it) {
    e.preventDefault();
    const v = await open2d(), sec = label.closest('section.block');
    v?.one(DESIGN ? partOf('') : sec && sec.id !== 'loose' ? partOf(sec.id) : null, it, !!t.closest('.pen'));
    return;
  }
  // Every other picture opens large too (his rule: every image can be enlarged), one the page's own
  // label doesn't open already: say one put in the page by hand.
  const img = t.closest('img');
  if (img && !img.closest('label, .box, #big')) large(img);
  else if (t.closest('#big')) $('#big').remove();
});

// What a picture the page opens large is, for the 2D viewer: {kind, src, label, caption, and its note
// or file}, from the address the page shows it at; null for one the viewer can't take a note on.
function loose(label) {
  const img = $('img', label);
  if (!img) return null;
  const src = img.getAttribute('src') ?? '';
  let path = src.replace(/[?#].*$/, '');
  try { path = decodeURIComponent(path); } catch { /* a % of its own: as written */ }
  const box = document.getElementById(label.htmlFor.replace(/^see-/, ''));
  // Its caption: the box's last line after the file's name, without "open the file" and "close".
  const nodes = box ? [...($$('p', box).pop()?.childNodes ?? [])] : [];
  const words = nodes.slice(nodes.findIndex((n) => n.nodeName === 'BR') + 1)
    .filter((n) => n.nodeName !== 'A' && n.nodeName !== 'LABEL').map((n) => n.textContent).join('')
    .replace(/[\s·]+$/, '').trim();
  const file = base(path);
  let m;
  if ((m = path.match(/^\/notes\/([^/]+)\.png$/)))
    return { kind: 'note', note: m[1], file: `notes/${m[1]}.png`, src, label: words || 'your note', caption: '' };
  if (!DESIGN && (m = path.match(/^\/research\/(.+)$/)))
    return { kind: 'photo', file: m[1], src, label: file, caption: words };
  if (!DESIGN && (m = path.match(/^\/project\/(decals\/.+)$/)))
    return { kind: 'decal', file: m[1], src, label: file, caption: words };
  return null;
}
const base = (f) => String(f).split('/').pop();

// A picture large, over the page, as the page's own large view; a click or Escape closes it.
function large(img) {
  $('#big')?.remove();
  const box = document.createElement('div'), p = document.createElement('p'), big = document.createElement('img');
  box.id = 'big';
  box.className = 'box';
  box.style.display = 'block';
  box.title = 'close';
  big.src = img.currentSrc || img.src;
  big.alt = img.alt;
  p.append(big);
  box.append(p);
  document.body.append(box);
}
document.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape') return;
  $('#big')?.remove();
  for (const p of $$('input.pick:checked')) p.checked = false;     // the page's own large views
});

window.addEventListener('beforeprint', () => {
  // The cover says when it was printed, not when the server built the page (D12).
  const run = $('#overview .po.run span:last-child');
  if (run) run.textContent = `page made ${new Date().toLocaleDateString('en-CA')}`;
});

window.research = { viewer: null, refresh, get data() { return data; } };
inject();
look();
recall();
