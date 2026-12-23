// The 2D viewer of the research page (D9 and D10 of the research viewer's plan): a photo, a render or
// paper, with the 3D viewer's comment bar over it. It is annotate.js as it is: the picture goes into its
// canvas, and until the first mark the wheel and a right or middle drag zoom and pan the picture
// instead of a view. After the first mark the picture stays: the modes, next and previous and the
// filmstrip are grey until the marks are saved or discarded.
//
// A photo shows four ways: beside the model from its camera (one picture, the two side by side), the
// model over it at half strength, with the lines read off it (tools/curves.py, rule DESIGN-33), or alone. A render shows alone. Paper is blank, grid, or a render or
// photo faded under the pen. Save sends the picture with the marks, the note box's words and what it
// was drawn on (the research block of D3) to the server, as the 3D viewer sends its notes.
//
// On the design page (tools/design_page.py, a part made from scratch) the pictures are the person's and
// the agent's sketches: each shows alone, paper is blank, grid or a picture faded under the pen, and
// the note carries a "design" block instead.

import { Annotate, commentTool } from './annotate.js';
import { KEYS, isKey, tip } from './keys.js';
import { postNote, saved } from './post-note.js';
import { VIEW_LOCKED } from './words.js';

const MAX_SIDE = 1600;                 // px on a picture's long side, each half of side by side too
const PAPER = [1600, 1000];            // blank and grid paper
const GRID = 20;                       // px between grid lines
const GAP = 24;                        // px between the photo and the model side by side
const OVER = 0.5;                      // the model over the photo
const FADED = 0.35;                    // a picture under a sketch
const TRUST_WORDS = { 1: 'the maker', 2: 'an encyclopedia', 3: 'press', 4: 'a photo or video', 5: 'a guess' };
const MODES = [['side', 'Side by side'], ['over', 'Model over the photo'], ['lines', 'Photo with its lines'],
  ['photo', 'Photo only']];
const LOADING = 'The picture is still loading';
const PAPERS = [['blank', 'Blank'], ['grid', 'Grid'], ['render', 'Over a render'], ['photo', 'Over a photo']];
const NO_MATCH = 'No model from this camera yet';
const NO_LINES = 'No lines read off this photo yet';

// Whether a photo can show in a mode: the model's modes need its match, the lines mode its lines.
function usable(it, mode) {
  return mode === 'photo' || (mode === 'lines' ? !!it.lines : !!it.match);
}
// What a photo opens in when the asked view isn't there: beside its model when it has one.
function fallback(it) { return it.match ? 'side' : 'photo'; }
const NO_UNDER = { render: 'No render to draw over yet', photo: 'No photo to draw over yet' };
// The design page: no renders, and its pictures are drawings as much as photos.
const DESIGN_PAPERS = [['blank', 'Blank'], ['grid', 'Grid'], ['photo', 'Over a picture']];
const DESIGN_HINT = {
  blank: 'Blank paper, the same pens as everywhere. It goes to your agent like any note.',
  photo: 'The picture is faded under your pen so you can draw how the part should be. The sketch keeps which picture it was drawn over.',
};
const FROM = { you: 'From you', agent: "Your agent's sketches" };
const HINT = {
  blank: 'A sketch of a part from nothing: blank or grid paper, the same pens as everywhere. It goes to your agent like any note, filed under the part.',
  grid: 'Grid squares are not millimetres: write the sizes you mean.',
  render: 'The render is faded under your pen so you can draw how the part should be. The sketch keeps which render it was drawn over.',
  photo: 'The photo is faded under your pen so you can draw how the part should be. The sketch keeps which photo it was drawn over.',
};

const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
const base = (f) => String(f).split('/').pop();
// The decoded pictures, one per file: a picture drawn again comes with a new ?v=, and takes the old
// one's place, so the page holds no more pictures than the research has.
export const loaded = new Map();       // src without its ?v= → { src, img: Promise of the decoded image }
function load(src) {
  const file = src.replace(/\?.*$/, '');
  if (loaded.get(file)?.src !== src) {
    const img = new Image();
    img.src = src;
    loaded.set(file, { src, img: img.decode().then(() => img, () => {
      if (loaded.get(file)?.src === src) loaded.delete(file);
      throw new Error(`${base(file)} didn't load`);
    }) });
  }
  return loaded.get(file).img;
}
// A photo's lines as data (renders/lines/<photo>.json, which tools/curves.py writes): fetched once per
// address, as the pictures are, and read as numbers and words only. -> Promise of {size, lines} or null.
// A path on this page's own server, as a picture kept over a reload must be: '/research/a.png', not
// '//host/a.png', '/\\host' or '/\t/host', which a browser reads as another server.
export function localPath(v) {
  if (typeof v !== 'string' || !v.startsWith('/') || location.origin === 'null') return false;
  try { return new URL(v, location.href).origin === location.origin; } catch { return false; }
}

// A kept picture as recall takes it back: each of its paths on this server, or null.
export function keptLoose(l) {
  const str = (v) => typeof v === 'string';
  return l && str(l.kind) && str(l.file) && localPath(l.src)
    && ['match', 'lines', 'traces'].every((k) => l[k] == null || localPath(l[k])) ? l : null;
}

export const tracesLoaded = new Map();     // src without its ?v= → { src, data: Promise }
function traces(src) {
  const file = src.replace(/\?.*$/, '');
  if (tracesLoaded.get(file)?.src !== src) {
    const data = fetch(src).then((r) => (r.ok ? r.json() : null)).then(readTraces, () => null);
    tracesLoaded.set(file, { src, data });
  }
  return tracesLoaded.get(file).data;
}
const num = (v) => typeof v === 'number' && Number.isFinite(v);
// Only what can be drawn: a line with a name or id, a colour as #rrggbb, runs of [x, y] numbers.
function readTraces(d) {
  if (!d || !Array.isArray(d.lines) || !Array.isArray(d.size) || !d.size.every((v) => num(v) && v > 0)) return null;
  const lines = [];
  for (const l of d.lines) {
    if (!l || !Array.isArray(l.runs)) continue;
    const runs = l.runs.filter((r) => Array.isArray(r) && r.length > 1 && r.every((p) => Array.isArray(p) && num(p[0]) && num(p[1])));
    if (!runs.length) continue;
    lines.push({ name: String(l.name || l.id || ''), kind: String(l.kind || ''), dashed: !!l.dashed,
      confidence: num(l.confidence) ? l.confidence : null, status: String(l.status || 'open'),
      colour: /^#[0-9a-f]{6}$/i.test(l.colour) ? l.colour : '#969696', runs,
      length: runs.reduce((s, r) => s + r.length, 0) });
  }
  return { size: d.size, lines };
}
// How far p is from the polyline run, both in the same pixels.
function away(p, run) {
  let best = Infinity;
  for (let i = 1; i < run.length; i++) {
    const [ax, ay] = run[i - 1], [bx, by] = run[i], dx = bx - ax, dy = by - ay, n = dx * dx + dy * dy;
    const t = n ? Math.max(0, Math.min(1, ((p[0] - ax) * dx + (p[1] - ay) * dy) / n)) : 0;
    best = Math.min(best, Math.hypot(p[0] - ax - t * dx, p[1] - ay - t * dy));
  }
  return best;
}

// A picture's size scaled down to at most MAX_SIDE on its long side, never up.
function fit(w, h, most = MAX_SIDE) {
  const k = Math.min(1, most / Math.max(w, h));
  return [Math.max(1, Math.round(w * k)), Math.max(1, Math.round(h * k))];
}

export class Viewer2D {
  // saved(words): called after a save, with the words for the toast; the page reloads its blocks.
  // gone(words): the picture open went from the research, and the viewer closed; words for the toast.
  // key: the note's block, 'research', or 'design' on the design page.
  constructor({ saved, gone, key = 'research' }) {
    this.saved = saved;
    this.gone = gone;
    this.key = key;
    this.design = key === 'design';
    this.page = this.design ? 'design' : 'research';
    this.box = el('div', { id: 'v2d', hidden: true });
    this.bar = el('div', { className: 'v2bar' });
    this.layer = el('div');
    this.where = el('span', { className: 'where' });
    this.modes = el('div', { className: 'papers' });
    this.prev = el('button', { className: 'navbtn prev', title: 'Previous (←)', textContent: '‹' });
    this.next = el('button', { className: 'navbtn next', title: 'Next (→)', textContent: '›' });
    this.prev.onclick = () => this.step(-1);
    this.next.onclick = () => this.step(1);
    this.zoomChip = el('span', { className: 'chip' });
    const fitButton = el('button', { className: 'plain', textContent: 'Fit', title: tip('Show the whole picture', KEYS.fit) });
    fitButton.onclick = () => { this.ann.fitPaper(); this.ann.draw(); };
    // The lines' names, on or off; any line under the pointer shows its name either way.
    this.names = true;
    this.namesButton = el('button', { className: 'plain names', hidden: true });
    this.namesButton.onclick = () => { this.names = !this.names; this.relabel(); };
    this.film = el('div', { className: 'film' });
    this.stage = el('div', { className: 'vstage' }, this.layer, this.prev, this.next,
      el('div', { className: 'zoom' }, this.namesButton, this.zoomChip, fitButton), this.film);
    this.side = el('aside', { className: 'side' });
    this.text = el('textarea');
    this.note = el('div', { className: 'note' }, el('b', { textContent: 'Your note' }), this.text);
    this.side.append(this.note);
    this.notReady = LOADING;               // why there is no picture to draw on yet; '' when there is one
    this.box.append(this.bar, el('div', { className: 'vbody' }, this.stage, this.side));
    document.body.append(this.box);

    const ann = this.ann = new Annotate(this.bar, this.layer, {
      save: (r, s) => this.send(r, s),
      capture: () => ({ time: new Date().toISOString(), [this.key]: this.block(), text: this.text.value }),
      nav: {         // until the first mark: the picture pans and zooms, as it does after it
        grab: (e) => { this.pan = { x: e.clientX, y: e.clientY }; },
        drag: (e) => {
          if (!this.pan) return;
          ann.ox += e.clientX - this.pan.x; ann.oy += e.clientY - this.pan.y;
          this.pan = { x: e.clientX, y: e.clientY };
          ann.place();
        },
        letGo: () => { this.pan = null; },
        wheel: (e) => ann.wheel(e),
      },
      lock: (locked) => this.lock(locked),
      // Discard and Save end the comment and leave the picture open, as on the 3D page; paper has
      // nothing to look at without the pens, so it closes.
      closed: () => {
        if (this.leaving || this.on === 'paper') { this.leaving = false; this.box.hidden = true; this.token++; }
        else this.again();
      },
      off: () => this.notReady,
      dirty: () => !!this.text.value.trim(),
      keepZoom: true,
      decorate: () => {},             // the saved picture is the painted one, nothing on top
    });
    // The bar as the mockup has it: where you are and the way out on top; the pens and what you draw on under it.
    const [row1, row2] = this.bar.querySelector('.abar').children;
    row2.prepend(row1.firstElementChild);
    row1.prepend(this.where);
    row2.append(this.modes);
    // Until Comment: the picture alone, and an easy way out (Close, Esc, a click beside the picture).
    this.closeButton = el('button', { className: 'plain vclose', textContent: 'Close', title: 'Close the picture (Esc)' });
    this.closeButton.onclick = () => this.leave();
    row1.append(this.closeButton);
    // The tools as on the 3D page: a card with Comment, which turns the pens on and off.
    this.commentButton = el('button', { className: 'tb', type: 'button', title: 'Draw and comment on the picture',
      innerHTML: '<svg viewBox="0 0 20 20"><path d="M13.5 3.5l3 3L7 16H4v-3z M11.5 5.5l3 3" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/></svg>Comment' });
    this.showComment = commentTool(this.commentButton, ann, () => this.commenting, () => this.comment());
    this.showComment(false);
    const tools = el('div', { className: 'vtools' }, this.commentButton);
    tools.setAttribute('role', 'toolbar');
    tools.setAttribute('aria-label', 'Tools');
    this.stage.append(tools);
    this.stage.addEventListener('pointerdown', (e) => {
      this.beside = !this.commenting && e.button === 0 && (e.target === this.stage || e.target === this.layer) ? [e.clientX, e.clientY] : null;
    });
    this.stage.addEventListener('pointerup', (e) => {
      const b = this.beside;
      this.beside = null;
      if (b && Math.hypot(e.clientX - b[0], e.clientY - b[1]) < 5) this.leave();
    });
    // What waits for the marks says so where it was pressed, as the view does on the 3D page.
    this.box.addEventListener('pointerdown', (e) => {
      if (ann.locked && e.target.closest?.('.papers, .navbtn, .film')) ann.nudge(false, { x: e.clientX, y: e.clientY });
    }, true);
    // The line under the pointer, drawn on a layer of its own over the picture: the saved picture never has it.
    this.hover = el('canvas', { className: 'hover' });
    this.hover.style.pointerEvents = 'none';
    ann.paper.insertBefore(this.hover, ann.svg);
    this.layer.addEventListener('pointermove', (e) => { if (!e.buttons) this.point(e); });
    this.layer.addEventListener('pointerleave', () => this.highlight(null));
    const place = ann.place.bind(ann);
    ann.place = () => { place(); this.zoomChip.textContent = `${Math.round(ann.fitScale * ann.zoom * 100)}%`; };
    this.token = 0;
    window.addEventListener('keydown', (e) => {
      if (e.defaultPrevented) return;              // the comment took it: Esc that dropped a text or a pick doesn't close the picture too
      if (this.box.hidden || ann.locked || document.querySelector('dialog[open]')) return;
      if (e.target.closest?.('textarea, input')) return;
      if (isKey(e, KEYS.fit)) { e.preventDefault(); ann.fitPaper(); ann.draw(); return; }    // as the 3D page's; with marks, Annotate's own
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === 'Escape' && !this.commenting) { e.preventDefault(); this.leave(); return; }
      if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { e.preventDefault(); this.step(e.key === 'ArrowLeft' ? -1 : 1); }
    });
  }

  get isOpen() { return !this.box.hidden; }

  // The part's pictures in the filmstrip's order: its photos, then its renders. A picture opened on its
  // own (one()) is the only one.
  items(part) {
    if (this.loose) return [this.loose];
    return part ? [...part.photos.map((p) => ({ ...p, kind: 'photo' })), ...part.renders.map((r) => ({ ...r, kind: 'render' }))] : [];
  }

  // Opens a photo (mode side, over, lines or photo) or a render; i is its place in items(part).
  // comment: with the pens on (its pen on the page); otherwise to look at, until Comment.
  show(part, i, mode = 'side', comment = false) {
    this.loose = null;
    const it = this.items(part)[i];
    if (!it) return;
    this.part = part;
    this.at = i;
    this.on = it.kind;
    this.mode = it.kind === 'photo' ? (usable(it, mode) ? mode : fallback(it)) : null;
    this.paper = null;
    this.start(comment);
  }

  // Any other picture of the page on its own, as every picture opens (his rule: each preview the same):
  // it = {kind, src, label, caption} and what it is: a note's picture (kind note, note: its name), a
  // research file (kind photo, file) or a decal's picture (kind decal, file). A note drawn on it says so.
  one(part, it, comment = false) {
    this.loose = it;
    this.part = part;
    this.at = 0;
    this.on = it.kind;
    this.mode = it.kind === 'photo' ? 'photo' : null;
    this.paper = null;
    this.start(comment);
  }

  // Opens paper for part (null: a sketch filed under no part): blank, grid, or over the picture i of items(part).
  sketch(part, paper = 'blank', i = null) {
    this.loose = null;
    this.part = part;
    this.on = 'paper';
    this.mode = null;
    this.paper = paper;
    this.at = i;
    this.start(true);
  }

  start(comment) {
    this.fresh = undefined;
    this.text.value = '';
    this.box.hidden = false;
    this.ann.open((x, y) => this.locate(x, y));
    this.setComment(comment);
    if (comment) this.ann.setTool(this.on === 'paper' ? 'pen' : this.ann.tool);
    return this.paint();
  }

  // After Discard or Save the picture stays as it was, zoom and all, to look at; what came in while the
  // marks held it shows now.
  again() {
    const { W, H } = this.ann, fresh = this.fresh;
    this.fresh = undefined;
    this.text.value = '';
    this.ann.open((x, y) => this.locate(x, y));
    Object.assign(this.ann, { W, H });
    this.setComment(false);
    this.ann.draw();
    if (fresh !== undefined) this.update(fresh);
  }

  // A comment not saved yet, for the page to keep over a reload: null when there is nothing to lose.
  memory() {
    if (!this.isOpen || !this.commenting) return null;
    const notes = this.ann.memory(), text = this.text.value, it = this.items(this.part)[this.at];
    if (!notes.marks.length && !notes.crop && !text.trim()) return null;
    return { part: this.part?.id ?? null, on: this.on, mode: this.mode, paper: this.paper, loose: this.loose,
      item: it ? { kind: it.kind, file: it.file } : null, text, notes };
  }

  // Opens it again as memory() left it; false when its picture is gone.
  async recall(part, m) {
    const it = m.item, str = (v) => typeof v === 'string';
    this.loose = keptLoose(m.loose);
    const at = it ? this.items(part).findIndex((x) => x.kind === it.kind && x.file === it.file) : null;
    if (at === -1 || (at == null && m.on !== 'paper')) { this.loose = null; return false; }
    Object.assign(this, { part, at, on: m.on === 'paper' ? 'paper' : it.kind, mode: null, paper: null });
    if (this.on === 'paper') this.paper = PAPERS.some(([id]) => id === m.paper) ? m.paper : 'blank';
    else if (this.on === 'photo') this.mode = usable(this.items(part)[at], m.mode) && MODES.some(([id]) => id === m.mode) ? m.mode : 'photo';
    const painted = this.start(true), token = this.token;
    await painted;
    if (token !== this.token || this.box.hidden) return true;   // the person opened another one, or closed it
    this.ann.recall(m.notes ?? {});
    if (str(m.text)) this.text.value = m.text;
    return true;
  }

  get commenting() { return !this.ann.viewing; }

  setComment(on) {
    this.ann.viewing = !on;
    this.box.classList.toggle('viewing', !on);
    this.showComment(on);
    this.ann.stage.style.cursor = 'default';
    // The pens' bar changes the stage's size: a picture shown whole stays whole.
    if (this.ann.W && this.ann.fitButton.hidden) { this.ann.fitPaper(); this.ann.draw(); }
  }

  // Comment: the pens, Discard and Save, and the note box; the picture stays where it is.
  comment() {
    this.setComment(true);
    this.ann.root.focus({ preventScroll: true });
  }

  // Closes the viewer, whatever is open in it.
  leave() {
    if (this.box.hidden) return;
    this.leaving = true;
    this.ann.close();
  }

  // The research block of the note (D3); on the design page, its design block: what it was drawn on.
  block() {
    const it = this.items(this.part)[this.at];
    if (this.loose && this.on === 'note') {
      return this.design ? { on: 'note', note: it.note } : { part: this.part ? this.part.id : null, on: 'note', note: it.note };
    }
    if (this.design) {
      const out = { on: this.on };
      if (this.on === 'paper') out.paper = this.paper;
      if (it && (this.on !== 'paper' || this.paper === 'photo')) out.file = it.file;
      return out;
    }
    const out = { part: this.part ? this.part.id : null, on: this.on };
    if (this.on === 'paper') {
      out.paper = this.paper;
      if (it && (this.paper === 'render' || this.paper === 'photo')) out.file = it.file;
    } else if (it) {
      out.file = it.file;
      if (this.on === 'photo') {
        out.mode = this.mode;
        if (it.camera && typeof it.camera === 'object') out.camera = it.camera;
      }
    }
    return out;
  }

  // Where a point of the picture is, in the research file's own pixels: {file, px} or null on paper.
  locate(x, y) {
    for (const r of this.regions ?? []) {
      if (x >= r.x && x <= r.x + r.w && y >= r.y && y <= r.y + r.h)
        return { file: r.file, px: [Math.round(((x - r.x) / r.w) * r.nw), Math.round(((y - r.y) / r.h) * r.nh)] };
    }
    return null;
  }

  // Paints the picture into annotate.js's canvas, then the bar, the filmstrip and the side.
  async paint() {
    const token = ++this.token;
    this.notReady = LOADING;
    this.ann.paintSave();
    if (this.ann.msg.classList.contains('bad')) { this.ann.msg.textContent = ''; this.ann.msg.className = 'amsg'; }
    this.paintBar();
    this.paintFilm();
    this.paintSide();
    const it = this.items(this.part)[this.at];
    let W, H, draw, regions = [], traced = null, failed = '';
    try {
      if (this.on === 'paper' && (this.paper === 'blank' || this.paper === 'grid' || !it)) {
        [W, H] = PAPER;
        draw = (g) => {
          g.fillStyle = '#fff';
          g.fillRect(0, 0, W, H);
          if (this.paper !== 'grid') return;
          g.fillStyle = '#e7edf3';
          for (let x = 0; x < W; x += GRID) g.fillRect(x, 0, 1, H);
          for (let y = 0; y < H; y += GRID) g.fillRect(0, y, W, 1);
        };
      } else if (this.on === 'paper') {
        const img = await load(it.src);
        [W, H] = fit(img.naturalWidth, img.naturalHeight);
        regions = [{ x: 0, y: 0, w: W, h: H, file: it.file, nw: img.naturalWidth, nh: img.naturalHeight }];
        draw = (g) => {
          g.fillStyle = '#fff';
          g.fillRect(0, 0, W, H);
          g.globalAlpha = FADED;
          g.filter = 'grayscale(1)';
          g.drawImage(img, 0, 0, W, H);
        };
      } else if (this.on === 'render' || this.on === 'note' || this.on === 'decal' || this.mode === 'photo') {
        const img = await load(it.src);
        [W, H] = fit(img.naturalWidth, img.naturalHeight);
        regions = [{ x: 0, y: 0, w: W, h: H, file: it.file, nw: img.naturalWidth, nh: img.naturalHeight }];
        draw = (g) => { g.fillStyle = '#fff'; g.fillRect(0, 0, W, H); g.drawImage(img, 0, 0, W, H); };
      } else if (this.mode === 'lines') {
        // The lines as data (renders/lines/<photo>.json), drawn here so their names can hide and the line under
        // the pointer can stand out; without the data, the clear picture of them (renders/lines/<photo>.png).
        const [img, data] = await Promise.all([load(it.src), it.traces ? traces(it.traces) : null]);
        [W, H] = fit(img.naturalWidth, img.naturalHeight);
        regions = [{ x: 0, y: 0, w: W, h: H, file: it.file, nw: img.naturalWidth, nh: img.naturalHeight }];
        if (data) {
          traced = { data, k: W / data.size[0], W, H, labels: [] };
          draw = (g) => { g.drawImage(img, 0, 0, W, H); this.drawLines(g, traced); };
        } else {
          const lines = await load(it.lines);
          draw = (g) => { g.drawImage(img, 0, 0, W, H); g.drawImage(lines, 0, 0, W, H); };
        }
      } else {
        const [img, model] = await Promise.all([load(it.src), load(it.match)]);
        const modelFile = it.match.replace(/^\/research\//, '').replace(/\?.*$/, '');   // without the served ?v=
        const [pw, ph] = fit(img.naturalWidth, img.naturalHeight);
        if (this.mode === 'over') {
          [W, H] = [pw, ph];
          regions = [{ x: 0, y: 0, w: W, h: H, file: it.file, nw: img.naturalWidth, nh: img.naturalHeight }];
          draw = (g) => {
            g.drawImage(img, 0, 0, W, H);
            g.globalAlpha = OVER;
            g.drawImage(model, 0, 0, W, H);
          };
        } else {
          // The model as tall as the photo, within MAX_SIDE too.
          let [mw, mh] = fit(model.naturalWidth * (ph / model.naturalHeight), ph);
          [W, H] = [pw + GAP + mw, Math.max(ph, mh)];
          const my = Math.round((H - mh) / 2), py = Math.round((H - ph) / 2);
          regions = [{ x: 0, y: py, w: pw, h: ph, file: it.file, nw: img.naturalWidth, nh: img.naturalHeight },
            { x: pw + GAP, y: my, w: mw, h: mh, file: modelFile, nw: model.naturalWidth, nh: model.naturalHeight }];
          draw = (g) => {
            g.fillStyle = '#e9ecef';
            g.fillRect(0, 0, W, H);
            g.drawImage(img, 0, py, pw, ph);
            g.fillStyle = '#fff';
            g.fillRect(pw + GAP, my, mw, mh);
            g.drawImage(model, pw + GAP, my, mw, mh);
            caption(g, 'photo', 0, py, W);
            caption(g, 'the model, same camera', pw + GAP, my, W);
          };
        }
      }
    } catch (e) {
      if (token !== this.token) return;
      [W, H] = PAPER;
      draw = (g) => { g.fillStyle = '#fff'; g.fillRect(0, 0, W, H); };
      failed = e.message;
      this.ann.msg.className = 'amsg bad';
      this.ann.msg.textContent = failed;
    }
    if (token !== this.token || this.box.hidden) return;     // another picture was asked for meanwhile
    this.regions = regions;
    this.traced = traced;
    this.hot = null;
    this.namesButton.hidden = !traced;
    this.namesButton.textContent = this.names ? 'Hide names' : 'Show names';
    this.hover.width = W; this.hover.height = H;
    const c = this.ann.img;
    c.width = W; c.height = H;
    const g = c.getContext('2d');
    this.redraw = () => { g.save(); draw(g); g.restore(); };
    this.redraw();
    this.notReady = failed;
    this.ann.paintSave();
    this.ann.setSize(W, H);
    this.ann.fitPaper();
    // The same picture painted anew, its file or its match changed: a crop stays, as when the 3D view moves.
    const shown = this.items(this.part)[this.at];
    const on = JSON.stringify([this.part?.id, this.on, shown?.kind, shown?.file, this.mode, this.paper, W, H]);
    if (on === this.painted) this.ann.viewMoved(); else this.ann.newPicture();
    this.painted = on;
  }

  // The photo's lines in their colours, and each one's name beside it where it covers no other name: the
  // longest lines name themselves first. Names off, none. traced.labels: where each name went.
  drawLines(g, traced) {
    const { data, k, W, H } = traced, width = Math.max(1.5, Math.max(W, H) / 700);
    g.lineCap = g.lineJoin = 'round';
    for (const l of data.lines) {
      g.strokeStyle = l.colour;
      g.lineWidth = width;
      g.setLineDash(l.dashed ? [6 * width, 5 * width] : []);
      for (const r of l.runs) {
        g.beginPath();
        r.forEach(([x, y], i) => (i ? g.lineTo(x * k, y * k) : g.moveTo(x * k, y * k)));
        g.stroke();
      }
    }
    g.setLineDash([]);
    traced.labels = [];
    if (!this.names) return;
    const size = Math.max(11, Math.round(Math.max(W, H) / 95));
    g.font = `600 ${size}px Helvetica, Arial, sans-serif`;
    const order = data.lines.map((l, i) => i).sort((a, b) => data.lines[b].length - data.lines[a].length);
    for (const i of order) {
      const l = data.lines[i];
      if (!l.name) continue;
      const run = l.runs.reduce((a, b) => (b.length > a.length ? b : a));
      const w = g.measureText(l.name).width + 6;
      for (const at of [0.5, 0.3, 0.7, 0.15, 0.85]) {
        const [x, y] = run[Math.floor((run.length - 1) * at)];
        const box = { x: x * k + 4, y: y * k - size - 6, w, h: size + 4, i };
        if (box.x + w > W) box.x = W - w;
        if (box.y < 0) box.y = y * k + 4;
        if (traced.labels.some((o) => box.x < o.x + o.w && o.x < box.x + w && box.y < o.y + o.h && o.y < box.y + box.h)) continue;
        traced.labels.push(box);
        label(g, l.name, box, l.colour, size);
        break;
      }
    }
  }

  // Names on or off: the picture drawn again where it is, the zoom kept.
  relabel() {
    this.namesButton.textContent = this.names ? 'Hide names' : 'Show names';
    if (!this.traced || !this.redraw) return;
    this.redraw();
    this.highlight(this.hot, true);
  }

  // The line under the pointer: its name, or the nearest line within 8 px on screen.
  point(e) {
    const t = this.traced;
    if (!t || this.box.hidden) return;
    const r = this.ann.img.getBoundingClientRect();
    if (!r.width) return;
    const s = t.W / r.width, p = [(e.clientX - r.left) * s, (e.clientY - r.top) * s];
    const named = t.labels.find((b) => p[0] >= b.x && p[0] <= b.x + b.w && p[1] >= b.y && p[1] <= b.y + b.h);
    let hot = named ? named.i : null;
    if (hot == null) {
      let best = 8 * s;
      const q = [p[0] / t.k, p[1] / t.k];
      t.data.lines.forEach((l, i) => {
        for (const run of l.runs) {
          const d = away(q, run) * t.k;
          if (d < best) { best = d; hot = i; }
        }
      });
    }
    this.highlight(hot);
  }

  // Line i stands out: the rest of the picture fades a little, the line is drawn over it thicker, its
  // name, kind and confidence beside it.
  highlight(i, again = false) {
    if (i === this.hot && !again) return;
    this.hot = i;
    const t = this.traced, g = this.hover.getContext('2d');
    g.clearRect(0, 0, this.hover.width, this.hover.height);
    this.hover.title = '';
    if (i == null || !t || !t.data.lines[i]) return;
    const l = t.data.lines[i], { k, W, H } = t, width = Math.max(3, Math.max(W, H) / 300);
    g.fillStyle = 'rgba(255,255,255,.45)';
    g.fillRect(0, 0, W, H);
    g.lineCap = g.lineJoin = 'round';
    for (const [colour, w] of [['#fff', width * 2.2], [l.colour, width]]) {
      g.strokeStyle = colour;
      g.lineWidth = w;
      for (const r of l.runs) {
        g.beginPath();
        r.forEach(([x, y], j) => (j ? g.lineTo(x * k, y * k) : g.moveTo(x * k, y * k)));
        g.stroke();
      }
    }
    const size = Math.max(12, Math.round(Math.max(W, H) / 80));
    g.font = `700 ${size}px Helvetica, Arial, sans-serif`;
    const words = [l.name, l.kind, l.confidence != null ? `confidence ${l.confidence}` : '', l.status === 'false' ? 'false line' : '']
      .filter(Boolean).join(' · ');
    const run = l.runs.reduce((a, b) => (b.length > a.length ? b : a));
    const [x, y] = run[Math.floor((run.length - 1) / 2)];
    const w = g.measureText(words).width + 10;
    const box = { x: Math.max(0, Math.min(x * k + 6, W - w)), y: y * k - size - 10, w, h: size + 6 };
    if (box.y < 0) box.y = y * k + 8;
    g.fillStyle = 'rgba(255,255,255,.92)';
    g.fillRect(box.x, box.y, box.w, box.h);
    label(g, words, box, l.colour, size);
  }

  paintBar() {
    const part = this.part, items = this.items(part), it = items[this.at];
    const name = part && part.id ? `${esc(part.id)} ${esc(part.name)}` : '';
    if (this.on === 'paper') {
      const what = this.paper === 'blank' ? 'on blank paper' : this.paper === 'grid' ? 'on grid paper'
        : it ? `over the ${this.paper} ${esc(it.kind === 'render' ? it.view : base(it.file).replace(/\.[^.]+$/, ''))}, faded` : '';
      this.where.innerHTML = `Sketch${name ? ` · ${name}` : ''} <span>· ${what}</span>`;
    } else if (this.loose) {
      this.where.innerHTML = `${name ? `${name} ` : ''}<span>${name ? '· ' : ''}${esc(it.label)}</span>`;
    } else {
      const same = items.filter((x) => x.kind === it.kind);
      if (this.design) {
        const mine = items.filter((x) => x.from === it.from);
        this.where.innerHTML = `${esc(FROM[it.from] ?? '')} <span>· ${mine.indexOf(it) + 1} of ${mine.length}</span>`;
      } else this.where.innerHTML = `${name} <span>· ${it.kind} ${same.indexOf(it) + 1} of ${same.length}</span>`;
    }
    this.modes.replaceChildren();
    this.modes.title = 'What you draw on';
    if (this.on === 'photo' && !this.design && !this.loose) {
      for (const [id, label] of MODES) {
        const b = el('button', { textContent: label, className: id === this.mode ? 'on' : '' });
        b.dataset.mode = id;
        if (!usable(it, id)) { b.disabled = true; b.title = id === 'lines' ? NO_LINES : NO_MATCH; }
        b.onclick = () => { if (this.mode !== id) { this.mode = id; this.paint(); } };
        this.modes.append(b);
      }
    } else if (this.on === 'paper') {
      for (const [id, label] of this.design ? DESIGN_PAPERS : PAPERS) {
        const b = el('button', { textContent: label, className: id === this.paper ? 'on' : '' });
        b.dataset.paper = id;
        const under = items.filter((x) => x.kind === id);
        if ((id === 'render' || id === 'photo') && !under.length) {
          b.disabled = true;
          b.title = this.design ? 'No picture to draw over yet' : NO_UNDER[id];
        }
        b.onclick = () => {
          if (this.paper === id) return;
          this.paper = id;
          if (id === 'render' || id === 'photo') this.at = it && it.kind === id ? this.at : items.indexOf(under[0]);
          this.paint();
        };
        this.modes.append(b);
      }
    }
    this.modes.hidden = !this.modes.childElementCount;
    const walk = this.on !== 'paper' && items.length > 1;
    this.prev.hidden = this.next.hidden = !walk;
    this.prev.disabled = this.next.disabled = false;
    this.prev.title = 'Previous (←)';
    this.next.title = 'Next (→)';
    this.film.classList.remove('locked');
    this.film.title = '';
    if (this.ann.locked) this.greyed();
  }

  paintFilm() {
    const items = this.items(this.part);
    this.film.replaceChildren();
    const under = this.on !== 'paper' || this.paper === 'render' || this.paper === 'photo';
    items.forEach((it, i) => {
      if (this.design ? !i || it.from !== items[i - 1].from : !i || it.kind !== items[i - 1].kind)
        this.film.append(el('span', { className: 'lbl', textContent: this.design ? FROM[it.from] ?? ''
          : it.kind === 'photo' ? 'Photos' : 'Model' }));
      const img = el('img', { src: it.src, title: it.file, alt: '', className: under && i === this.at ? 'on' : '' });
      img.dataset.i = i;
      img.onclick = () => this.pick(i);
      // The picture shown scrolls into the middle of the strip once its width is known.
      if (img.className === 'on')
        img.onload = () => { this.film.scrollLeft = img.offsetLeft - (this.film.clientWidth - img.offsetWidth) / 2; };
      this.film.append(img);
    });
    this.film.hidden = !items.length || !!this.loose;
    this.stage.classList.toggle('filmed', !this.film.hidden);
  }

  // A picture picked in the filmstrip: shown as it is, or, on paper, under the sketch.
  pick(i) {
    const it = this.items(this.part)[i];
    if (this.ann.locked || !it) return;
    if (this.on === 'paper') { this.paper = it.kind; this.at = i; this.paint(); return; }
    this.at = i;
    this.on = it.kind;
    if (it.kind === 'photo') {
      this.mode = this.mode && this.mode !== 'photo' && usable(it, this.mode) ? this.mode : fallback(it);
    } else this.mode = null;
    this.paint();
  }

  step(d) {
    const n = this.items(this.part).length;
    if (this.on === 'paper' || this.ann.locked || n < 2) return;
    this.pick((this.at + d + n) % n);
  }

  paintSide() {
    const part = this.part, it = this.items(part)[this.at], s = this.side;
    // The note box stays where it is and the rest changes round it: whoever is typing in it goes on.
    for (const c of [...s.children]) if (c !== this.note) c.remove();
    const fill = (...above) => { this.note.before(...above); this.note.after(savehint); };
    const hint = (t) => el('div', { className: 'hint', textContent: t });
    const save = `Save sends the ${this.on === 'paper' ? 'sketch' : this.design || this.loose ? 'picture' : this.on} with your marks and this note to your agent${
      part && part.id ? `, filed under ${part.id}` : ''}. It shows ${this.design ? 'under Your notes' : 'on the block'} until your agent answers.`;
    const savehint = el('div', { className: 'hint savehint', textContent: save });
    if (this.on === 'paper') {
      fill(el('h4', { textContent: part && part.id ? `Sketch for ${part.id}` : 'Sketch' }),
        hint((this.design && DESIGN_HINT[this.paper]) || HINT[this.paper]));
      return;
    }
    const rows = [];
    const row = (k, v) => rows.push(`<dt>${esc(k)}</dt><dd>${v}</dd>`);
    if (this.loose) {
      if (it.caption) row('Says', esc(it.caption));
      fill(el('h4', { textContent: it.label }), el('dl', { innerHTML: rows.join('') }));
      return;
    }
    if (this.design) {
      row('From', esc(it.from === 'agent' ? 'your agent' : 'you'));
      if (it.caption) row('Says', esc(it.caption));
    } else if (it.kind === 'photo') {
      const src = it.source;
      if (src) {
        const title = /^https?:\/\//.test(src.link ?? '') ? `<a href="${esc(src.link)}" target="_blank" rel="noopener">${esc(src.title || src.link)}</a>` : esc(src.title);
        row('Source', `${esc(src.id)}: ${title}`);
        const t = parseInt(src.trust, 10);
        row('Trust', `${esc(src.trust)}${TRUST_WORDS[t] ? `, ${TRUST_WORDS[t]}` : ''}`);
        if (src.read) row('Read', esc(src.read));
      } else row('Source', 'source unknown');
      if (it.used) row('Used for', esc(it.used));
      const cam = it.camera;
      const how = !cam ? 'No camera yet' : cam.method ?? (cam.by_eye ? 'by_eye' : cam.fit ? 'fit' : '');
      row('Camera', esc(how) + (it.score != null ? `, score ${esc(it.score)}` : ''));
      if (it.pose) row('Pose', esc(it.pose.replace(/^Pose: /, '')));
      if (it.check) row('Check', esc(it.check));
    } else {
      row('View', esc(it.view));
      row('Rendered', esc(it.time));
    }
    fill(el('h4', { textContent: base(it.file) }), el('dl', { innerHTML: rows.join('') }));
  }

  // The first mark keeps the picture: the modes, next and previous and the filmstrip wait for Save or
  // Discard. Unlocked, the bar is painted afresh, each button as the picture allows.
  lock(locked) {
    if (locked) { this.greyed(); return; }
    this.paintBar();
    // What came in while the marks held the picture shows now, after this click is done.
    if (this.fresh !== undefined && this.ann.isOpen) setTimeout(() => { if (this.fresh !== undefined) this.update(this.fresh); });
  }

  // The page fetched itself again: part is the open part's new data, or null when it is gone. Its
  // pictures may be new (a match, lines or a render drawn again), more or fewer. Marks stay on the
  // picture they were drawn on: until Save or Discard nothing changes but a line saying what is gone.
  update(part) {
    if (!this.isOpen || !this.part) return;
    const old = this.items(this.part)[this.at], items = this.items(part);
    let at = old ? items.findIndex((x) => x.kind === old.kind && x.file === old.file) : this.at;
    const what = !part ? this.part.id : old && at < 0 ? base(old.file) : null;
    const msg = this.ann.msg, said = msg.classList.contains('gone');
    if (said) { msg.textContent = ''; msg.className = 'amsg'; }
    if (this.ann.locked) {
      this.fresh = part;
      if (what && (said || !msg.textContent)) {
        msg.className = 'amsg bad gone';
        msg.textContent = `${what} is no longer in the ${this.page}, so this note can't be saved.`;
      }
      return;
    }
    this.fresh = undefined;
    if (what && this.on !== 'paper' || !part) {
      this.leave();
      this.gone?.(`${what} is no longer in the ${this.page}, so the 2D viewer closed.`);
      return;
    }
    if (JSON.stringify(part) === JSON.stringify(this.part)) { this.part = part; return; }
    let again = false;
    if (at < 0) {                    // the paper's picture went: another of its kind, or blank paper
      const under = items.find((x) => x.kind === old.kind);
      at = under ? items.indexOf(under) : null;
      if (!under) this.paper = 'blank';
      again = true;
    }
    const it = items[at];
    if (it && old && (it.src !== old.src || it.match !== old.match || it.lines !== old.lines || it.traces !== old.traces)) again = true;
    if (this.on === 'photo' && !usable(it, this.mode)) { this.mode = fallback(it); again = true; }
    this.part = part;
    this.at = at;
    if (again) this.paint();
    else { this.paintBar(); this.paintFilm(); this.paintSide(); }
  }

  // The marks lock the view. Nothing here may change the bar's height: the picture would jump under the pen.
  greyed() {
    for (const b of [...this.modes.children, this.prev, this.next]) { b.disabled = true; b.title = VIEW_LOCKED; }
    this.film.classList.add('locked');
    this.film.title = VIEW_LOCKED;
  }

  async send(r, s) {
    await postNote({ time: s.time, image: { width: r.width, height: r.height }, crop: r.crop, marks: r.marks,
      text: s.text, [this.key]: s[this.key], png: r.png, svg: r.svg });
    r.copied.then((copied) => this.saved(saved(copied)));       // the comment closes now: a reload can't bring a sent one back
  }
}

// A line's name in its colour, haloed in white so it reads over any photo, in the box given.
function label(g, text, box, colour, size) {
  g.textBaseline = 'middle';
  g.lineWidth = Math.max(3, size / 4);
  g.strokeStyle = '#fff';
  g.lineJoin = 'round';
  g.strokeText(text, box.x + 3, box.y + box.h / 2);
  g.fillStyle = colour;
  g.fillText(text, box.x + 3, box.y + box.h / 2);
}

// A label in the top left corner of one side of the picture, about as big on screen at any picture
// size: the pair is fitted by its width W.
function caption(g, text, x, y, W) {
  const size = Math.max(12, Math.round(W / 100));
  g.font = `700 ${size}px Helvetica, Arial, sans-serif`;
  const w = g.measureText(text).width + size;
  g.fillStyle = 'rgba(27,42,74,.82)';
  g.fillRect(x + size / 2, y + size / 2, w, size * 1.5);
  g.fillStyle = '#fff';
  g.textBaseline = 'middle';
  g.fillText(text, x + size, y + size * 1.25);
}
