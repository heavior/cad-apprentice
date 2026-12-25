// The measure tool (README § Measure), a copy of Fusion's Measure in Fusion's words: click a corner,
// an edge or a face of a part to see its sizes, and a second one for the distance and angle between
// the two. The math is in measure-core.js; this file is the pointer, the panel and the marks.
import * as THREE from 'three';
import { analyse, pick, placed, between, mainSize } from './measure-core.js';

const CORNER_PX = 8, EDGE_PX = 6;            // how near the pointer a corner or a border edge is picked instead of the face
const BLUE = '#1a73e8', LIT = '#4dabf7', INK = '#212529';
const NOTE = { none: 'Click a corner, an edge or a face.', one: 'Click another to see the distance.', changed: 'The part changed. Pick again.' };
const KIND = { corner: 'Vertex', edge: 'Edge', face: 'Face' };
const ROWS = {                               // key → [the row's name, its unit]
  x: ['X Position', 'mm'], y: ['Y Position', 'mm'], z: ['Z Position', 'mm'],
  length: ['Length', 'mm'], radius: ['Radius', 'mm'], diameter: ['Diameter', 'mm'], area: ['Area', 'mm²'],
  loop: ['Loop Length', 'mm'], centre: ['Center Position', 'mm'],
};
const RESULTS = {
  distance: ['Distance', 'mm'], angle: ['Angle', '°'], planes: ['Distance between planes', 'mm'], centre: ['Center Distance', 'mm'],
  min: ['Minimum Distance', 'mm'], max: ['Maximum Distance', 'mm'], dx: ['X Delta', 'mm'], dy: ['Y Delta', 'mm'], dz: ['Z Delta', 'mm'],
};
const PRECISION = 'measure-precision';       // the browser's store: decimals shown, 0 to 8
const ALL = 'measure-all';                   // the browser's store: '1' while every row shows
const MAIN = new Set(['length', 'radius', 'distance', 'angle']); // the rows always shown; Advanced shows the rest and Precision
// A whole circle (a round edge, a hole's or a post's wall) leads with its diameter, the size it's made to; a part of one, its radius.
const FULL = new Set(['length', 'diameter']);

// A number as shown: never "-0.000" (a value that rounds to zero has no sign).
const fmt = (v, p) => { const t = v.toFixed(p); return Number(t) === 0 ? (0).toFixed(p) : t; };
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
const v3 = (p) => new THREE.Vector3(p[0], p[1], p[2]);


// A line from a to b with a sharp arrowhead at each end, tips on the points. Too short for both heads
// between them, the heads sit outside, pointing in, as on a drawing. edge: stroke the outline only
// (a white edge drawn under the line).
function arrow(ctx, a, b, width, edge = false) {
  const dx = b[0] - a[0], dy = b[1] - a[1], d = Math.hypot(dx, dy);
  if (d < 1) return;
  const ux = dx / d, uy = dy / d, len = 7 + 2 * width, half = 2 + width;
  const out = d < 2 * len + 4;                 // no room between the points: heads outside
  const head = ([x, y], s) => {                // s: 1 points back along the line from the tip, -1 the other way
    const bx = x - s * ux * len, by = y - s * uy * len;
    ctx.moveTo(x, y); ctx.lineTo(bx - uy * half, by + ux * half); ctx.lineTo(bx + uy * half, by - ux * half); ctx.closePath();
  };
  const sa = out ? 1 : -1, sb = -sa, rim = edge ? ctx.lineWidth : 0;   // rim: the outline's width
  ctx.save();
  ctx.lineCap = 'butt';
  ctx.lineWidth = width + 2 * rim;
  ctx.beginPath();
  if (out) { ctx.moveTo(a[0] - ux * 2 * len, a[1] - uy * 2 * len); ctx.lineTo(b[0] + ux * 2 * len, b[1] + uy * 2 * len); }
  else { ctx.moveTo(a[0] + ux * len, a[1] + uy * len); ctx.lineTo(b[0] - ux * len, b[1] - uy * len); }
  ctx.stroke();
  ctx.beginPath(); head(a, sa); head(b, sb);
  // A head's outline is the rim's width with round corners, so its tip sits on the point, not past it.
  if (edge) { ctx.lineJoin = 'round'; ctx.lineWidth = 2 * rim; ctx.stroke(); } else ctx.fill();
  ctx.restore();
}

export class Measure {
  constructor(view, parts, { button, panel, layer }) {
    Object.assign(this, { view, parts, button, panel, layer });
    this.ctx = layer.getContext('2d');
    this.on = false;
    this.paused = false;                     // while commenting: no hover, no pick
    this.picks = [];                         // 0, 1 or 2
    this.turn = 0;                           // once there are two, the pick the next click replaces: 0 or 1
    this.result = null;                      // between() of the two picks
    this.hover = null;                       // what a click would pick now
    this.at = null;                          // the pointer, px inside the canvas; null when it's off the canvas
    this.seenAt = null;                      // the spot the hover was worked out for
    this.note = '';                          // why the picks went, until the next pick
    this.lit = null;                         // the panel row under the pointer: 0 or 1 (a selection), 'distance'
    this.models = new WeakMap();             // a mesh's geometry → its analysed model
    this.need = true;                        // the 2D layer needs drawing
    this.overlay = new THREE.Group();        // the picked and hovered faces; in the scene, not the model, so Fit doesn't see it
    view.scene.add(this.overlay);
    const p = Number(localStorage.getItem(PRECISION));
    this.precision = localStorage.getItem(PRECISION) !== null && Number.isInteger(p) && p >= 0 && p <= 8 ? p : 3;

    const $ = (id) => panel.querySelector(`#${id}`);
    this.noteBox = $('m-note');
    this.sections = [$('m-sel1'), $('m-sel2'), $('m-results')];
    const sel = $('m-precision');
    for (let i = 0; i <= 8; i++) sel.append(el('option', { value: String(i), textContent: (0).toFixed(i) }));
    sel.value = String(this.precision);
    sel.onchange = () => { this.precision = Number(sel.value); localStorage.setItem(PRECISION, sel.value); this.show(); this.need = true; };
    this.resetButton = $('m-clear');
    this.resetButton.onclick = () => { if (!this.paused) this.clear(); };   // a comment in progress keeps its marks
    // Advanced shows the rows past the main ones (positions, diameter, area, deltas…) and Precision. The browser remembers it.
    this.advButton = $('m-adv');
    this.setAll(localStorage.getItem(ALL) === '1');
    this.advButton.onclick = () => { this.setAll(!this.all); localStorage.setItem(ALL, this.all ? '1' : '0'); };
    $('m-close').onclick = () => { if (!this.paused) this.setOn(false); };
    button.onclick = () => this.setOn(!this.on);
    // A value's button copies its number, without the unit and without "≈".
    panel.addEventListener('click', (e) => {
      const b = e.target.closest('.m-val');
      if (b) navigator.clipboard?.writeText(b.dataset.copy).catch(() => {});
    });
    // The row under the pointer brightens its pick's marks, or thickens the distance line.
    panel.addEventListener('pointerover', (e) => {
      const row = e.target.closest('.m-row'), s = row?.closest('section');
      const lit = !row ? null : s === this.sections[0] ? 0 : s === this.sections[1] ? 1 : row.dataset.key === 'distance' ? 'distance' : null;
      if (lit !== this.lit) { this.lit = lit; this.need = true; }
    });
    panel.addEventListener('pointerleave', () => { if (this.lit !== null) { this.lit = null; this.need = true; } });

    const c = view.canvas;
    c.addEventListener('pointermove', (e) => {
      if (e.buttons) return;                 // a drag moves the view: the hover waits for it to end
      const r = c.getBoundingClientRect();
      this.at = { x: e.clientX - r.left, y: e.clientY - r.top };
    });
    c.addEventListener('pointerleave', () => { this.at = null; });
    this.show();
  }

  setOn(on) {
    if (!on && this.panel.contains(document.activeElement)) this.button.focus();   // closing gives the focus back to the tool
    this.on = on;
    this.button.classList.toggle('on', on);
    this.button.setAttribute('aria-pressed', String(on));
    this.panel.hidden = !on;
    this.onToggle?.(on);                     // the side panel shows for it (README § Measure)
    document.body.classList.toggle('measuring', on);
    // Off drops everything; on starts empty (D17).
    this.picks = []; this.turn = 0; this.result = null; this.hover = null; this.note = ''; this.lit = null; this.seenAt = null;
    this.waiting = null;
    this.paint();
    this.ctx.clearRect(0, 0, this.layer.width, this.layer.height);
    this.need = true;
    this.show();
  }

  pause(paused) {
    this.paused = paused;
    this.resetButton.disabled = this.panel.querySelector('#m-close').disabled = paused;
    if (paused && this.hover) { this.hover = null; this.paint(); this.need = true; }
    this.seenAt = null;
  }

  // The part's faces, edges and corners, worked out the first time and kept until its mesh is replaced.
  model(leaf) {
    const mesh = leaf?.obj?.children.find((o) => o.userData.solid);
    if (!mesh) return null;
    const g = mesh.geometry;
    let m = this.models.get(g);
    if (m) return m;
    const pos = g.attributes.position.array, idx = g.index?.array;
    let soup;
    if (idx) {                               // a STEP part: triangle by triangle in the index's order
      soup = new Float32Array(idx.length * 3);
      for (let i = 0; i < idx.length; i++) { const v = 3 * idx[i]; soup[3 * i] = pos[v]; soup[3 * i + 1] = pos[v + 1]; soup[3 * i + 2] = pos[v + 2]; }
    } else soup = pos.slice();               // an STL part: analyse writes into its soup, so a copy
    m = leaf.shape?.face ? analyse(soup, { face: leaf.shape.face, grid: 1e-4 }) : analyse(soup);
    m.cornerOf = new Map(m.corners.map((v, i) => [v, i]));    // a point number → its number among the corners
    this.models.set(g, m);
    return m;
  }

  // A part's own point on the canvas, in px.
  toScreen(p, matrix) {
    const v = v3(p).applyMatrix4(matrix).project(this.view.camera);
    return [(v.x + 1) / 2 * this.view.width, (1 - v.y) / 2 * this.view.height];
  }

  // What a click at (x, y), px inside the canvas, would pick: the face under the pointer, or one of
  // its corners within 8 px, or one of its border edges within 6 px (D5).
  target(x, y) {
    if (!this.on || this.paused) return null;
    const h = this.view.hit(x, y);
    if (!h || h.tri === undefined) return null;
    const leaf = h.leaf, m = this.model(leaf);
    const f = m?.faceOf[h.tri];
    if (f === undefined || f < 0 || m.faces[f].kind === 'empty') return null;
    const M = leaf.obj.matrix, P = (v) => [m.pos[3 * v], m.pos[3 * v + 1], m.pos[3 * v + 2]];
    // Section view: a corner, or the piece of an edge, that's cut away can't be seen, so it isn't picked.
    const gone = (p) => !!this.view.cut?.removes(v3(p).applyMatrix4(M));
    let best = null, near = CORNER_PX;
    for (const v of m.faceCorners[f]) {
      const [sx, sy] = this.toScreen(P(v), M), d = Math.hypot(sx - x, sy - y);
      if (d <= near && !gone(P(v))) { near = d; best = { kind: 'corner', id: m.cornerOf.get(v), point: P(v) }; }
    }
    if (!best) {
      near = EDGE_PX;
      for (const e of m.faceEdges[f]) {
        const pairs = m.edges[e].pairs;
        for (let i = 0; i < pairs.length; i += 2) {
          const [ax, ay] = this.toScreen(P(pairs[i]), M), [bx, by] = this.toScreen(P(pairs[i + 1]), M);
          const dx = bx - ax, dy = by - ay, l2 = dx * dx + dy * dy;
          const t = l2 ? Math.min(1, Math.max(0, ((x - ax) * dx + (y - ay) * dy) / l2)) : 0;
          const d = Math.hypot(ax + t * dx - x, ay + t * dy - y);
          if (d > near) continue;
          const a = P(pairs[i]), b = P(pairs[i + 1]), at = [0, 1, 2].map((k) => a[k] + t * (b[k] - a[k]));
          if (!gone(at)) { near = d; best = { kind: 'edge', id: e, at }; }
        }
      }
      if (best) {                            // its tag goes at the middle of its middle segment
        const pairs = m.edges[best.id].pairs, i = 2 * Math.floor(pairs.length / 4), a = P(pairs[i]), b = P(pairs[i + 1]);
        best.point = [0, 1, 2].map((k) => (a[k] + b[k]) / 2);
        if (gone(best.point)) best.point = best.at;
        delete best.at;
      }
    }
    if (!best) best = { kind: 'face', id: f, point: h.point.clone().applyMatrix4(M.clone().invert()).toArray() };
    return { leaf, model: m, ...best };
  }

  pickAt(x, y) {
    const t = this.target(x, y);
    if (t) this.add(t);
  }

  // Takes a target (see target()) as the next pick. false when its part is scaled.
  add(t) {
    const matrix = t.leaf.obj.matrix.clone(), e = matrix.elements;
    // The viewer's "at" and "turn" only move and turn. A scaled part would show wrong sizes: no pick.
    if ([0, 4, 8].some((i) => Math.abs(Math.hypot(e[i], e[i + 1], e[i + 2]) - 1) > 1e-6)) { this.note = 'This part is scaled: it can\'t be measured.'; this.show(); return false; }
    const mesh = t.leaf.obj.children.find((o) => o.userData.solid);
    const p = { leaf: t.leaf, path: t.leaf.path, kind: t.kind, id: t.id, point: t.point, model: t.model, geometry: mesh.geometry, matrix,
      info: placed(pick(t.model, t.kind, t.id), e) };
    // With two picks the clicks take turns: the third replaces Selection 1, the fourth Selection 2, and on (D6).
    if (this.picks.length < 2) this.picks.push(p); else { this.picks[this.turn] = p; this.turn = 1 - this.turn; }
    this.picked = (this.picked || 0) + 1;    // each new pick may need more rows, even the third and later
    this.note = '';
    this.changed();
    return true;
  }

  // What a reload should bring back: on or off, and the picks, each with its part's file version.
  memory() {
    if (this.waiting) return { on: this.on, ...this.waiting };     // still waiting for their parts
    return { on: this.on, turn: this.turn, picks: this.picks.map((p) => ({ path: p.path, kind: p.kind, id: p.id, point: p.point, v: p.leaf.v })) };
  }

  // After a reload: on as it was, and the picks once their parts have loaded (frame() takes them).
  recall(m) {
    if (!m?.on) return;
    this.setOn(true);
    const ok = (p) => p && typeof p.path === 'string' && ['face', 'edge', 'corner'].includes(p.kind) && Number.isInteger(p.id) && p.id >= 0
      && Array.isArray(p.point) && p.point.length === 3 && p.point.every(Number.isFinite);
    const picks = Array.isArray(m.picks) ? m.picks.slice(0, 2) : [];
    if (picks.length && picks.every(ok)) this.waiting = { picks, turn: m.turn === 1 ? 1 : 0 };
  }

  // The kept picks, once each part is here and loaded. A part gone, hidden, see-through or with another
  // file since drops them all, as a change on the live page does (D2).
  takeKept() {
    const w = this.waiting;
    if (!this.parts.data) return;                 // the parts aren't here yet
    const targets = [];
    for (const k of w.picks) {
      const leaf = this.parts.leaves.get(k.path);
      if (leaf && leaf.state === 'shown' && leaf.v === k.v && (leaf.loading || !leaf.obj) && !leaf.error) return;   // still loading
      // A part inside a STEP file comes once the file is read.
      if (!leaf && [...this.parts.leaves.values()].some((l) => l.step && !l.error && k.path.startsWith(`${l.path} / `))) return;
      const m = leaf?.obj && leaf.state === 'shown' && leaf.v === k.v && leaf.meshV === k.v ? this.model(leaf) : null;
      const n = !m ? 0 : k.kind === 'face' ? m.faces.length : k.kind === 'edge' ? m.edges.length : m.corners.length;
      if (k.id >= n || (k.kind === 'face' && m.faces[k.id].kind === 'empty')) { this.waiting = null; this.clear(NOTE.changed); return; }
      targets.push({ leaf, model: m, kind: k.kind, id: k.id, point: k.point });
    }
    this.waiting = null;
    for (const t of targets) if (!this.add(t)) { this.clear(NOTE.changed); return; }
    this.turn = w.turn;
  }

  clear(why = '') {
    this.picks = []; this.turn = 0; this.result = null; this.note = why;
    this.changed();
  }

  changed() {
    this.result = this.picks.length === 2 ? between(this.picks[0].info, this.picks[1].info) : null;
    this.paint();
    this.need = true;
    this.view.dirty = true;                  // the comment's picture is painted again only on a frame that drew
    this.show();
  }

  // Plain data for the tests and the notes: no triangles.
  state() {
    const rows = (r) => Object.fromEntries(Object.entries(r).map(([k, v]) => [k, Array.isArray(v) ? [...v] : v]));
    const out = { on: this.on, precision: this.precision, hover: this.hover && { part: this.hover.leaf.path, kind: this.hover.kind }, result: null,
      picks: this.picks.map((p) => ({ part: p.path, kind: p.kind, id: p.id, shape: p.info.shape, rows: rows(p.info.rows), approx: [...p.info.approx] })) };
    if (this.result) { const { exact, ...r } = this.result; out.result = JSON.parse(JSON.stringify(r)); }
    return out;
  }

  // Once per tick, right after the view's frame. drew: the view drew this frame.
  frame(drew) {
    if (!this.on) return;
    if (this.waiting) this.takeKept();
    // Still good? A part rebuilt, moved, hidden, made see-through or gone loses the picks (D2).
    for (const p of this.picks) {
      const obj = p.leaf.obj, mesh = obj?.children.find((o) => o.userData.solid);
      if (!obj || this.parts.leaves.get(p.path) !== p.leaf || mesh?.geometry !== p.geometry || !p.matrix.equals(obj.matrix) || p.leaf.state !== 'shown') {
        this.clear(NOTE.changed);
        break;
      }
    }
    // The hover, worked out again when the pointer moved or the view moved under it.
    if (!this.paused && (this.at !== this.seenAt || drew)) {
      this.seenAt = this.at;
      const h = this.at && !this.still?.() ? this.target(this.at.x, this.at.y) : null;
      const same = (a, b) => (!a && !b) || (a && b && a.leaf === b.leaf && a.kind === b.kind && a.id === b.id);
      if (!same(h, this.hover)) { this.hover = h; this.paint(); this.need = true; this.show(); }
      else if (h) this.hover = h;
    }
    const c = this.view.canvas, L = this.layer;
    if (L.width !== c.width || L.height !== c.height) { L.width = c.width; L.height = c.height; this.need = true; }
    if (this.need || drew) {
      this.ctx.clearRect(0, 0, L.width, L.height);
      this.draw(this.ctx, c.width / (c.clientWidth || 1));
      this.need = false;
    }
  }

  // The picked and hovered faces, as see-through blue meshes over the part's own.
  paint() {
    for (const o of [...this.overlay.children]) { this.overlay.remove(o); o.geometry.dispose(); o.material.dispose(); }
    const face = (t, opacity) => {
      const m = t.model, tris = m.faces[t.id].tris, a = new Float32Array(tris.length * 9);
      tris.forEach((tri, i) => { for (let j = 0; j < 3; j++) { const v = 3 * m.idx[3 * tri + j]; a.set([m.pos[v], m.pos[v + 1], m.pos[v + 2]], 9 * i + 3 * j); } });
      const g = new THREE.BufferGeometry();
      g.setAttribute('position', new THREE.BufferAttribute(a, 3));
      const mesh = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ color: 0x1a73e8, transparent: true, opacity, depthWrite: false, side: THREE.DoubleSide,
        polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -4, clippingPlanes: this.view.cut?.on ? this.view.cut.overlay : null }));
      mesh.matrixAutoUpdate = false;
      mesh.matrix.copy(t.leaf.obj.matrix);
      this.overlay.add(mesh);
    };
    if (this.on) {
      for (const p of this.picks) if (p.kind === 'face') face(p, 0.35);
      if (this.hover?.kind === 'face' && !this.picks.some((p) => p.kind === 'face' && p.leaf === this.hover.leaf && p.id === this.hover.id)) face(this.hover, 0.18);
    }
    this.view.dirty = true;
  }

  // The spot a pick was made at, where its part stands.
  spot(p) { return v3(p.point).applyMatrix4(p.matrix).toArray(); }

  // The size drawn on the model while there is one pick (mainSize() in measure-core.js), or null.
  size() {
    if (this.picks.length !== 1) return null;
    const p = this.picks[0], cam = this.view.camera, e = cam.matrixWorld.elements;
    return mainSize(p.info, this.spot(p), cam.getWorldDirection(new THREE.Vector3()).toArray(), [e[0], e[1], e[2]]);
  }

  // A size on the canvas: the line from a to b with its arrows, and its label. → the label's box
  dimension(ctx, a, b, text, wide) {
    // White with a black outline, so it shows on a dark part, a light part and the white page.
    ctx.save(); ctx.strokeStyle = INK; ctx.lineWidth = 1; arrow(ctx, a, b, wide ? 3 : 1.5, true); ctx.restore();
    ctx.strokeStyle = ctx.fillStyle = '#fff';
    arrow(ctx, a, b, wide ? 3 : 1.5);
    ctx.font = '600 12px system-ui, -apple-system, sans-serif';
    const w = ctx.measureText(text).width + 12;
    // The label sits on the middle of the line; when it would hide the line and its arrows, beside it.
    let mx = (a[0] + b[0]) / 2, my = (a[1] + b[1]) / 2;
    const dx = b[0] - a[0], dy = b[1] - a[1], d = Math.hypot(dx, dy) || 1;
    const across = Math.abs(dx / d) * w + Math.abs(dy / d) * 20;              // the label's length along the line
    if (d < across + 2 * (10 + 2 * (wide ? 3 : 1.5)) + 8) {
      let nx = -dy / d, ny = dx / d;
      if (nx - ny > 0) { nx = -nx; ny = -ny; }                               // away from the tags, up and right of the points
      const off = Math.abs(nx) * w / 2 + Math.abs(ny) * 10 + 8;
      mx += nx * off; my += ny * off;
    }
    ctx.fillStyle = '#fff'; ctx.strokeStyle = INK; ctx.lineWidth = 1;
    ctx.beginPath(); ctx.roundRect(mx - w / 2, my - 10, w, 20, 5); ctx.fill(); ctx.stroke();
    ctx.fillStyle = INK; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    ctx.fillText(text, mx, my + 0.5);
    return [mx - w / 2, my - 10, w, 20];
  }

  // The marks on a 2D canvas: edges, corners, the tags 1 and 2, the distance line, XYZ Delta's legs.
  // Drawn on top of everything. k: the canvas's pixels per CSS px. Clears nothing itself.
  draw(ctx, k) {
    if (!this.on) return;
    ctx.save();
    ctx.scale(k, k);
    ctx.lineCap = ctx.lineJoin = 'round';
    const S = (p) => this.toScreen(p, new THREE.Matrix4());           // a point already where the part stands
    const mark = (t, color, width) => {
      const M = t.leaf.obj?.matrix;
      if (!M) return;
      const m = t.model, P = (v) => [m.pos[3 * v], m.pos[3 * v + 1], m.pos[3 * v + 2]];
      ctx.strokeStyle = ctx.fillStyle = color;
      if (t.kind === 'edge') {
        const pairs = m.edges[t.id].pairs;
        ctx.lineWidth = width;
        ctx.beginPath();
        for (let i = 0; i < pairs.length; i += 2) { ctx.moveTo(...this.toScreen(P(pairs[i]), M)); ctx.lineTo(...this.toScreen(P(pairs[i + 1]), M)); }
        ctx.stroke();
      } else if (t.kind === 'corner') {
        const [x, y] = this.toScreen(t.point, M);
        ctx.beginPath(); ctx.arc(x, y, width + 2, 0, 2 * Math.PI); ctx.fill();
      }
    };
    if (this.hover && !this.paused) mark(this.hover, 'rgba(26,115,232,.55)', 3);
    this.picks.forEach((p, i) => mark(p, this.lit === i ? LIT : BLUE, this.lit === i ? 5 : 3));

    const r = this.result;
    let label = null;                        // the size's label, [x, y, width, height]: the tags keep off it
    if (r && r.distance > 0) {
      const a = S(r.from), b = S(r.to), wide = this.lit === 'distance';
      // XYZ Delta of two points: along X, then Y, then Z, from the first to the second, under the
      // distance line. Along one axis there is only one leg, and it would be the distance line itself.
      if (r.delta) {
        const p = r.from, q = r.to;
        const legs = [[p, [q[0], p[1], p[2]], '#e03131'], [[q[0], p[1], p[2]], [q[0], q[1], p[2]], '#2f9e44'], [[q[0], q[1], p[2]], q, '#1971c2']]
          .filter((_, i) => Math.abs(r.delta[i]) > r.distance * 1e-6);
        ctx.lineWidth = 1.5;
        ctx.setLineDash([5, 4]);
        if (legs.length > 1) for (const [u, v, color] of legs) { ctx.strokeStyle = color; ctx.beginPath(); ctx.moveTo(...S(u)); ctx.lineTo(...S(v)); ctx.stroke(); }
        ctx.setLineDash([]);
      }
      label = this.dimension(ctx, a, b, `${fmt(r.distance, this.precision)} mm`, wide);
    }
    // One pick: its main size, on the model.
    const one = this.size();
    if (one) {
      const at = S(this.spot(this.picks[0])), sign = { radius: 'R ', diameter: '⌀ ' }[one.key] ?? '';
      label = this.dimension(ctx, one.from ? S(one.from) : at, one.to ? S(one.to) : at, `${one.approx ? '≈ ' : ''}${sign}${fmt(one.value, this.precision)} mm`, this.lit === 0);
    }
    // The tags, last, so nothing covers them.
    ctx.font = '700 11px system-ui, -apple-system, sans-serif';
    ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    this.picks.forEach((p, i) => {
      if (!p.leaf.obj) return;
      const [x, y] = this.toScreen(p.point, p.leaf.obj.matrix), tx = x + 6;
      let ty = y - 22;
      if (label && tx < label[0] + label[2] && tx + 16 > label[0] && ty < label[1] + label[3] && ty + 16 > label[1]) ty = label[1] - 19;
      ctx.fillStyle = this.lit === i ? LIT : BLUE;
      ctx.beginPath(); ctx.roundRect(tx, ty, 16, 16, 4); ctx.fill();
      ctx.fillStyle = '#fff';
      ctx.fillText(String(i + 1), tx + 8, ty + 8.5);
    });
    ctx.restore();
  }

  // ----- the panel -----
  setAll(all) {
    this.all = all;
    this.panel.classList.toggle('m-all', all);
    this.show();
  }

  row(key, [name, unit], value, approx, main = MAIN) {
    const p = this.precision, nums = Array.isArray(value) ? value.map((v) => fmt(v, p)).join(', ') : fmt(value, p);
    const b = el('button', { className: 'm-val', type: 'button', textContent: `${approx ? '≈ ' : ''}${nums} ${unit}`, title: 'Copy' });
    b.dataset.value = Array.isArray(value) ? value.join(',') : String(value);
    b.dataset.copy = nums;
    const r = el('div', { className: 'm-row' }, el('span', { textContent: name }), b);
    r.dataset.key = key;
    if (!main.has(key)) r.classList.add('m-extra');
    return r;
  }

  show() {
    this.noteBox.textContent = this.note || (this.picks.length === 0 ? NOTE.none : this.picks.length === 1 ? NOTE.one : '');
    this.noteBox.hidden = !this.noteBox.textContent;
    [0, 1].forEach((i) => {
      const s = this.sections[i], p = this.picks[i];
      s.replaceChildren();
      s.hidden = !p;
      if (!p) return;
      const info = p.info, r = info.rows, ap = (k) => info.approx.includes(k);
      // One line each until Advanced opens: "1) Edge · deck … Length 6 mm"; Advanced uses Fusion's full titles.
      const name = this.all ? `Selection ${i + 1} · ` : `${i + 1}) `;
      s.append(el('div', { className: 'm-title', textContent: `${name}${KIND[p.kind]} · `, title: this.parts.called(p.path) }, el('span', { className: 'm-part', textContent: this.parts.called(p.path) })));
      if (p.kind === 'corner') { ['x', 'y', 'z'].forEach((k, j) => s.append(this.row(k, ROWS[k], r.position[j], ap('position')))); return; }
      const keys = info.full ? ['length', 'diameter', 'radius', 'area', 'loop', 'centre'] : ['length', 'radius', 'diameter', 'area', 'loop', 'centre'];
      for (const k of keys) {
        if (r[k] === undefined || (k === 'loop' && info.shape === 'sphere')) continue;    // a ball has no border
        s.append(this.row(k, ROWS[k], r[k], ap(k), info.full ? FULL : MAIN));
      }
    });
    const s = this.sections[2], r = this.result;
    s.replaceChildren();
    s.hidden = !r;
    if (r) this.results(s, r);
    // The first main size shares the title's line; another one (a radius next to a length) takes a row below.
    for (const t of this.sections) t.querySelector('.m-row:not(.m-extra)')?.classList.add('m-first');
    this.showAdvanced();
    // A new pick, a result or Advanced opening: the panel grows to show the new rows, past a smaller height
    // dragged earlier (the side panel decides how far). Hovering, or rows that already fit, change nothing.
    const what = `${this.picked} ${this.picks.length} ${!!this.result} ${this.all}`;
    if (what !== this.grownFor) { this.grownFor = what; if (this.on) this.onGrow?.(); }
  }

  results(s, r) {
    s.append(el('div', { className: 'm-title', textContent: this.all ? 'Results' : 'Result' }));
    const add = (k, v, approx = false) => { if (v !== undefined) s.append(this.row(k, RESULTS[k], v, approx)); };
    add('distance', r.distance, r.approx);
    add('angle', r.angle);
    add('planes', r.planes);
    if (r.centre) { if (Math.abs(r.centre.distance - r.distance) > 1e-9) add('centre', r.centre.distance); add('min', r.centre.min); add('max', r.centre.max); }
    if (r.delta) { add('dx', r.delta[0]); add('dy', r.delta[1]); add('dz', r.delta[2]); }
  }

  // Advanced shows the other rows and Precision; it waits for a pick. Its tip names how many rows it adds.
  showAdvanced() {
    const n = this.panel.querySelectorAll('section:not([hidden]) .m-extra').length;
    this.advButton.hidden = !this.picks.length;
    this.resetButton.hidden = !this.picks.length;   // ↺, as Customize's reset: shown while there's something to drop
    this.panel.querySelector('#m-prec').hidden = !this.picks.length;   // Precision waits for a pick, as Advanced does
    this.advButton.title = this.all ? 'Hide the other sizes and Precision' : `Show ${n ? `${n} more size${n > 1 ? 's' : ''} and ` : ''}Precision`;
    this.advButton.setAttribute('aria-expanded', String(this.all));
  }
}
