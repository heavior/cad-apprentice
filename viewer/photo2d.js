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

import { Annotate } from './annotate.js';
import { VIEW_LOCKED, httpWhy } from './words.js';

const MAX_SIDE = 1600;                 // px on a picture's long side, each half of side by side too
const PAPER = [1600, 1000];            // blank and grid paper
const GRID = 20;                       // px between grid lines
const GAP = 24;                        // px between the photo and the model side by side
const OVER = 0.5;                      // the model over the photo
const FADED = 0.35;                    // a picture under a sketch
const TRUST_WORDS = { 1: 'the maker', 2: 'an encyclopedia', 3: 'press', 4: 'a photo or video', 5: 'a guess' };
const MODES = [['side', 'Side by side'], ['over', 'Model over the photo'], ['lines', 'Photo with its lines'],
  ['photo', 'Photo only']];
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
// A picture's size scaled down to at most MAX_SIDE on its long side, never up.
function fit(w, h, most = MAX_SIDE) {
  const k = Math.min(1, most / Math.max(w, h));
  return [Math.max(1, Math.round(w * k)), Math.max(1, Math.round(h * k))];
}

export class Viewer2D {
  // saved(words): called after a save, with the words for the toast; the page reloads its blocks.
  // gone(words): the picture open went from the research, and the viewer closed; words for the toast.
  constructor({ saved, gone }) {
    this.saved = saved;
    this.gone = gone;
    this.box = el('div', { id: 'v2d', hidden: true });
    this.bar = el('div', { className: 'v2bar' });
    this.layer = el('div');
    this.where = el('span', { className: 'where' });
    this.modes = el('div', { className: 'papers' });
    this.lockNote = el('span', { className: 'vlock', textContent: VIEW_LOCKED, hidden: true });
    this.prev = el('button', { className: 'navbtn prev', title: 'Previous (←)', textContent: '‹' });
    this.next = el('button', { className: 'navbtn next', title: 'Next (→)', textContent: '›' });
    this.prev.onclick = () => this.step(-1);
    this.next.onclick = () => this.step(1);
    this.zoomChip = el('span', { className: 'chip' });
    const fitButton = el('button', { className: 'plain', textContent: 'Fit', title: 'Show the whole picture' });
    fitButton.onclick = () => { this.ann.fitPaper(); this.ann.draw(); };
    this.film = el('div', { className: 'film' });
    this.stage = el('div', { className: 'vstage' }, this.layer, this.prev, this.next,
      el('div', { className: 'zoom' }, this.zoomChip, fitButton), this.film);
    this.side = el('aside', { className: 'side' });
    this.text = el('textarea');
    this.box.append(this.bar, el('div', { className: 'vbody' }, this.stage, this.side));
    document.body.append(this.box);

    const ann = this.ann = new Annotate(this.bar, this.layer, {
      save: (r, s) => this.send(r, s),
      capture: () => ({ time: new Date().toISOString(), research: this.block(), text: this.text.value }),
      nav: {         // until the first mark: the picture pans and zooms, as it does after it
        grab: (e) => { this.pan = { x: e.clientX, y: e.clientY }; },
        drag: (e) => {
          if (!this.pan) return;
          ann.ox += e.clientX - this.pan.x; ann.oy += e.clientY - this.pan.y;
          this.pan = { x: e.clientX, y: e.clientY };
          ann.place();
        },
        letGo: () => { this.pan = null; },
        wheel: (e) => {
          const r = this.layer.getBoundingClientRect();
          ann.zoomAt(e.clientX - r.left, e.clientY - r.top, Math.exp(-e.deltaY * (e.deltaMode === 1 ? 16 : 1) * (e.ctrlKey ? 0.01 : 0.0015)));
        },
      },
      lock: (locked) => this.lock(locked),
      closed: () => { this.box.hidden = true; this.token++; },
      decorate: () => {},             // the saved picture is the painted one, nothing on top
    });
    // The bar as the mockup has it: where you are and the way out on top; the pens and what you draw on under it.
    const [row1, row2] = this.bar.querySelector('.abar').children;
    row2.prepend(row1.firstElementChild);
    row1.prepend(this.where);
    row2.append(this.modes, this.lockNote);
    // Discard asks first once there are marks, as Esc does.
    ann.exit.firstElementChild.onclick = () => ann.cancel(true);
    const place = ann.place.bind(ann);
    ann.place = () => { place(); this.zoomChip.textContent = `${Math.round(ann.fitScale * ann.zoom * 100)}%`; };
    this.token = 0;
    window.addEventListener('keydown', (e) => {
      if (this.box.hidden || ann.locked || document.querySelector('dialog[open]')) return;
      if (e.target.closest?.('textarea, input') || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { e.preventDefault(); this.step(e.key === 'ArrowLeft' ? -1 : 1); }
    });
  }

  get isOpen() { return !this.box.hidden; }

  // The part's pictures in the filmstrip's order: its photos, then its renders.
  items(part) {
    return part ? [...part.photos.map((p) => ({ ...p, kind: 'photo' })), ...part.renders.map((r) => ({ ...r, kind: 'render' }))] : [];
  }

  // Opens a photo (mode side, over, lines or photo) or a render; i is its place in items(part).
  show(part, i, mode = 'side') {
    const it = this.items(part)[i];
    if (!it) return;
    this.part = part;
    this.at = i;
    this.on = it.kind;
    this.mode = it.kind === 'photo' ? (usable(it, mode) ? mode : fallback(it)) : null;
    this.paper = null;
    this.start();
  }

  // Opens paper for part (null: a sketch filed under no part): blank, grid, or over the picture i of items(part).
  sketch(part, paper = 'blank', i = null) {
    this.part = part;
    this.on = 'paper';
    this.mode = null;
    this.paper = paper;
    this.at = i;
    this.start();
  }

  start() {
    this.fresh = undefined;
    this.text.value = '';
    this.box.hidden = false;
    this.ann.open((x, y) => this.locate(x, y));
    this.ann.setTool(this.on === 'paper' ? 'pen' : this.ann.tool);
    this.paint();
  }

  // The research block of the note (D3).
  block() {
    const it = this.items(this.part)[this.at];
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
    if (this.ann.msg.classList.contains('bad')) { this.ann.msg.textContent = ''; this.ann.msg.className = 'amsg'; }
    this.paintBar();
    this.paintFilm();
    this.paintSide();
    const it = this.items(this.part)[this.at];
    let W, H, draw, regions = [];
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
      } else if (this.on === 'render' || this.mode === 'photo') {
        const img = await load(it.src);
        [W, H] = fit(img.naturalWidth, img.naturalHeight);
        regions = [{ x: 0, y: 0, w: W, h: H, file: it.file, nw: img.naturalWidth, nh: img.naturalHeight }];
        draw = (g) => { g.fillStyle = '#fff'; g.fillRect(0, 0, W, H); g.drawImage(img, 0, 0, W, H); };
      } else if (this.mode === 'lines') {
        // The lines are a clear picture the photo's size (renders/lines/), drawn over it whole.
        const [img, lines] = await Promise.all([load(it.src), load(it.lines)]);
        [W, H] = fit(img.naturalWidth, img.naturalHeight);
        regions = [{ x: 0, y: 0, w: W, h: H, file: it.file, nw: img.naturalWidth, nh: img.naturalHeight }];
        draw = (g) => { g.drawImage(img, 0, 0, W, H); g.drawImage(lines, 0, 0, W, H); };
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
      this.ann.msg.className = 'amsg bad';
      this.ann.msg.textContent = e.message;
    }
    if (token !== this.token || this.box.hidden) return;     // another picture was asked for meanwhile
    this.regions = regions;
    const c = this.ann.img;
    c.width = W; c.height = H;
    const g = c.getContext('2d');
    g.save();
    draw(g);
    g.restore();
    this.ann.setSize(W, H);
    this.ann.fitPaper();
    this.ann.draw();
  }

  paintBar() {
    const part = this.part, items = this.items(part), it = items[this.at];
    const name = part ? `${esc(part.id)} ${esc(part.name)}` : '';
    if (this.on === 'paper') {
      const what = this.paper === 'blank' ? 'on blank paper' : this.paper === 'grid' ? 'on grid paper'
        : it ? `over the ${this.paper} ${esc(it.kind === 'render' ? it.view : base(it.file).replace(/\.[^.]+$/, ''))}, faded` : '';
      this.where.innerHTML = `Sketch${name ? ` · ${name}` : ''} <span>· ${what}</span>`;
    } else {
      const same = items.filter((x) => x.kind === it.kind);
      this.where.innerHTML = `${name} <span>· ${it.kind} ${same.indexOf(it) + 1} of ${same.length}</span>`;
    }
    this.modes.replaceChildren();
    this.modes.title = 'What you draw on';
    if (this.on === 'photo') {
      for (const [id, label] of MODES) {
        const b = el('button', { textContent: label, className: id === this.mode ? 'on' : '' });
        b.dataset.mode = id;
        if (!usable(it, id)) { b.disabled = true; b.title = id === 'lines' ? NO_LINES : NO_MATCH; }
        b.onclick = () => { if (this.mode !== id) { this.mode = id; this.paint(); } };
        this.modes.append(b);
      }
    } else if (this.on === 'paper') {
      for (const [id, label] of PAPERS) {
        const b = el('button', { textContent: label, className: id === this.paper ? 'on' : '' });
        b.dataset.paper = id;
        const under = items.filter((x) => x.kind === id);
        if ((id === 'render' || id === 'photo') && !under.length) { b.disabled = true; b.title = NO_UNDER[id]; }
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
    this.lockNote.hidden = true;
    if (this.ann.locked) this.greyed();
  }

  paintFilm() {
    const items = this.items(this.part);
    this.film.replaceChildren();
    const under = this.on !== 'paper' || this.paper === 'render' || this.paper === 'photo';
    items.forEach((it, i) => {
      if (!i || it.kind !== items[i - 1].kind)
        this.film.append(el('span', { className: 'lbl', textContent: it.kind === 'photo' ? 'Photos' : 'Model' }));
      const img = el('img', { src: it.src, title: it.file, alt: '', className: under && i === this.at ? 'on' : '' });
      img.dataset.i = i;
      img.onclick = () => this.pick(i);
      // The picture shown scrolls into the middle of the strip once its width is known.
      if (img.className === 'on')
        img.onload = () => { this.film.scrollLeft = img.offsetLeft - (this.film.clientWidth - img.offsetWidth) / 2; };
      this.film.append(img);
    });
    this.film.hidden = !items.length;
    this.stage.classList.toggle('filmed', !!items.length);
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
    // The note box moves into the new side: whoever is typing in it goes on where they were.
    const t = this.text, typing = document.activeElement === t && [t.selectionStart, t.selectionEnd, t.scrollTop];
    s.replaceChildren();
    if (typing) queueMicrotask(() => { t.focus({ preventScroll: true }); t.setSelectionRange(typing[0], typing[1]); t.scrollTop = typing[2]; });
    const hint = (t) => el('div', { className: 'hint', textContent: t });
    const save = `Save sends the ${this.on === 'paper' ? 'sketch' : this.on} with your marks and this note to your agent${
      part ? `, filed under ${part.id}` : ''}. It shows on the block until your agent answers.`;
    const note = el('div', {}, el('b', { textContent: 'Your note' }), this.text);
    if (this.on === 'paper') {
      s.append(el('h4', { textContent: part ? `Sketch for ${part.id}` : 'Sketch' }), hint(HINT[this.paper]), note, hint(save));
      return;
    }
    const rows = [];
    const row = (k, v) => rows.push(`<dt>${esc(k)}</dt><dd>${v}</dd>`);
    if (it.kind === 'photo') {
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
    s.append(el('h4', { textContent: base(it.file) }), el('dl', { innerHTML: rows.join('') }), note, hint(save));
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
        msg.textContent = `${what} is no longer in the research, so this note can't be saved.`;
      }
      return;
    }
    this.fresh = undefined;
    if (what && this.on !== 'paper' || !part) {
      this.ann.close();
      this.gone?.(`${what} is no longer in the research, so the 2D viewer closed.`);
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
    if (it && old && (it.src !== old.src || it.match !== old.match || it.lines !== old.lines)) again = true;
    if (this.on === 'photo' && !usable(it, this.mode)) { this.mode = fallback(it); again = true; }
    this.part = part;
    this.at = at;
    if (again) this.paint();
    else { this.paintBar(); this.paintFilm(); this.paintSide(); }
  }

  greyed() {
    for (const b of [...this.modes.children, this.prev, this.next]) { b.disabled = true; b.title = VIEW_LOCKED; }
    this.film.classList.add('locked');
    this.film.title = VIEW_LOCKED;
    this.lockNote.hidden = false;
  }

  async send(r, s) {
    const body = { time: s.time, image: { width: r.width, height: r.height }, crop: r.crop, marks: r.marks,
      text: s.text, research: s.research, png: r.png, svg: r.svg };
    const res = await fetch('/notes', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    const answer = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(answer.error ?? httpWhy(res.status));
    this.saved(r.copied ? 'Note saved for your agent. The picture is on the clipboard too.' : 'Note saved for your agent.');
  }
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
