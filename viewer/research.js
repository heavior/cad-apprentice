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
import { httpWhy } from './words.js';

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
const SAVED = 'Note saved for your agent.';
const TOAST_FOR = 12000;               // ms, as on the 3D page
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
    document.body.insertAdjacentHTML('beforeend', `<div id="toast" class="card" hidden></div>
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
  t.timer = setTimeout(() => { t.hidden = true; }, TOAST_FOR);
}

// A note with no picture (D3): the block's words, Confirm, or Tell my agent.
async function sendWords(body) {
  const res = await fetch('/notes', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ time: new Date().toISOString(), ...body }) });
  const answer = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(answer.error ?? httpWhy(res.status));
}

async function words(body, done) {
  try {
    await sendWords(body);
  } catch (e) {
    toast(`Not saved: ${e.message}`, true);
    return;
  }
  done?.();
  await refresh();
  toast(SAVED);
}

// The page again from the server, so the blocks show the new note, match or check. What the person
// has in hand stays: the boxes' words, the caret in the one being typed in, the filter, the notes
// opened with "more", the folds and the scroll. /research.json is read first, so the page is never
// older than what the next look compares with.
async function refresh() {
  let state, text;
  try {
    const s = await fetch(BASE + '.json', { cache: 'no-store' });
    if (s.ok) state = await s.text();
    const res = await fetch(BASE, { cache: 'no-store' });
    if (!res.ok) return;
    text = await res.text();
  } catch { return; }
  const kept = new Map($$('.compose').map((c) => [c.dataset.part, $('textarea', c).value]));
  const box = document.activeElement?.closest?.('.compose') ? document.activeElement : null;
  const caret = box && [box.closest('.compose').dataset.part, box.selectionStart, box.selectionEnd, box.scrollTop];
  const more = new Set($$('input.more:checked').map((i) => i.id));
  const folds = new Map($$('details.fold').map((d) => [d.dataset.fold, d.open]));
  const y = scrollY;
  const fresh = new DOMParser().parseFromString(text, 'text/html');
  const stay = new Set([$('#v2d'), $('#toast'), $('#unseen'), $('#ask'), ...$$('.abubble')]);
  for (const n of [...document.body.childNodes]) if (!stay.has(n)) n.remove();
  const first = document.body.firstChild;
  for (const n of [...fresh.body.childNodes]) document.body.insertBefore(document.adoptNode(n), first);
  $('#research-data').textContent = $('#research-data', fresh).textContent;
  data = read();
  inject();
  // The open 2D viewer takes its part's new pictures too, or closes when they are gone.
  if (viewer?.isOpen && viewer.part) viewer.update(partOf(viewer.part.id));
  for (const c of $$('.compose')) if (kept.has(c.dataset.part)) $('textarea', c).value = kept.get(c.dataset.part);
  for (const i of $$('input.more')) i.checked = more.has(i.id);
  for (const d of $$('details.fold')) if (folds.has(d.dataset.fold)) d.open = folds.get(d.dataset.fold);
  if (caret) {
    const t = $(`.compose[data-part="${CSS.escape(caret[0])}"] textarea`);
    if (t) { t.focus({ preventScroll: true }); t.setSelectionRange(caret[1], caret[2]); t.scrollTop = caret[3]; }
  }
  scrollTo(0, y);
  if (state !== undefined) seen = state;
}

// The agent's trace.py match and verdict write each file whole (write_atomic), so a change is taken
// at first sight, not on the second look as the 3D page does. Not while a picture is open large: its
// box would close; the change shows when it is closed.
async function look() {
  try {
    if (!$('input.pick:checked') && !$('#big')) {
      const res = await fetch(BASE + '.json', { cache: 'no-store' });
      if (res.ok) {
        const text = await res.text();
        if (seen === null) seen = text;
        else if (text !== seen) await refresh();
      }
    }
  } catch { /* the server stopped: the page stays as it was */ }
  setTimeout(look, POLL);
}

async function open2d() {
  if (!viewer) {
    const { Viewer2D } = await import('./photo2d.js');
    viewer = new Viewer2D({ saved: async (said) => { await refresh(); toast(said); }, gone: (said) => toast(said), key: KEY });
    window.research.viewer = viewer;
  }
  return viewer;
}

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
      text: `Problems ${DESIGN ? 'on the design page' : 'in the research'} (${list.length}):\n${list.map((x) => `- ${x}`).join('\n')}` });
    return;
  }
  // A part is looked up when it is used: the page may have fetched itself again meanwhile, without it.
  const sk = t.closest('[data-sketch]');
  if (sk) {
    const v = await open2d(), id = sk.dataset.sketch, p = id || DESIGN ? partOf(id) : null;
    if (!id || p) v.sketch(p);
    return;
  }
  const ok = t.closest('[data-confirm]');
  if (ok) {
    const p = partOf(ok.dataset.confirm);
    if (!p) return;
    const box = $(`.compose[data-part="${CSS.escape(p.id)}"] textarea`);
    const body = { research: { part: p.id }, confirm: true, text: box ? box.value.trim() : '' };
    if (p.checks && p.checks.of > 0) body.checks = p.checks;
    words(body, () => { if (box) box.value = ''; });
    return;
  }
  const send = t.closest('.compose .primary');
  if (send) {
    const c = send.closest('.compose'), box = $('textarea', c), text = box.value.trim();
    if (!text) return;
    words({ ...(DESIGN ? { design: {} } : { research: { part: c.dataset.part || null } }), text }, () => { box.value = ''; });
    return;
  }
  // A photo, the model beside it or a render opens in the 2D viewer to look at; its pen opens it to draw on.
  const pic = t.closest('.pic[data-i]');
  if (pic) {
    e.preventDefault();               // not the large view: the viewer is the large view here
    const v = await open2d(), p = partOf(pic.dataset.part);
    if (p) v.show(p, +pic.dataset.i, pic.dataset.mode || 'side', !!t.closest('.pen'));
    return;
  }
  // Every other picture of the page opens in the 2D viewer too, on its own (his rule: every preview the
  // same, each with Comment): a note's picture, a source's, a document's figure, a decal's.
  const label = t.closest('label[for^="see-"]');
  const it = label && !label.closest('.box') && loose(label);
  if (it) {
    e.preventDefault();
    const v = await open2d(), sec = label.closest('section.block');
    v.one(DESIGN ? partOf('') : sec && sec.id !== 'loose' ? partOf(sec.id) : null, it, !!t.closest('.pen'));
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
  const src = img.getAttribute('src') ?? '', path = decodeURIComponent(src.replace(/[?#].*$/, ''));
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
