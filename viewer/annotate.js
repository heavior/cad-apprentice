// Notes on a picture of the view: pen, line, arrow, box, ellipse, text and crop, in a few colors and
// widths, with undo (⌘Z). Marks are kept in the picture's own pixels and drawn as SVG, so the same SVG
// goes on screen, into the saved PNG and into the note's .svg file.
//
// Any mark can be changed later, with any tool on, the way the Mac's own markup works: press a mark
// and drag to move it, drag its handles to change its size or ends, double-click a text to change its
// words. A box or an ellipse catches the press only near its stroke, so you can draw or write inside one.
// While the Crop tool is on, the crop box moves from anywhere inside it. A double-click elsewhere finishes: it
// drops the pick, and leaves Crop. The wheel zooms the picture (not the toolbar); right or middle drag
// moves it.
//
// The marks go on a layer right over the 3D view, and the picture under them stays live: the page
// paints the view into it each time the view draws. Until the first mark (a crop doesn't count) the
// view still moves: the wheel and a right or middle drag go to the view, and so does a drag on empty
// space with Select. After it the view is locked, the wheel and the drag move the picture instead,
// and trying to move the view makes Discard and Save glow. The parts can be shown and hidden all along.
//
// The page hands over a `locate(x, y)` that says which part (if any) is under a point of the
// picture, and a `nav` that moves the view; this file knows nothing about three.js.

const COLORS = ['#e03131', '#f08c00', '#1971c2', '#2f9e44', '#212529'];
const COLOR_NAMES = ['Red', 'Orange', 'Blue', 'Green', 'Black'];
const WIDTH_NAMES = ['Thin', 'Medium', 'Thick'];
const WIDTHS = [2, 4, 8];                  // screen px; text sizes go with them
const TEXT = { 2: 14, 4: 18, 8: 24 };
const SMOOTH = 0.4;                         // how far the pen's tip moves toward the pointer each step
import { KEYS, isKey, tip } from './keys.js';
import { NO_CLIPBOARD, VIEW_LOCKED, clean } from './words.js';
import { CSS } from './annotate-css.js';

const ACCENT = '#1971c2';
const GLOW = 1800;                          // ms Discard and Save glow after a try to move a locked view
const PUSHED = 300;                         // ms of 3D mouse push before they glow
const SAID = 3000;                          // ms a passing word stays in the bar
const LOCKED = VIEW_LOCKED;
const SAVE_TITLE = 'Save the picture and notes for your agent';
// What a key belongs to while it has the focus: a field for words. A tick box or a color isn't one.
const TYPED = 'textarea, input:not([type=checkbox], [type=radio], [type=range], [type=color], [type=button])';
const MAX_ZOOM = 10;
const READ = 8;                            // px: letters smaller than this in the picture make the saved one larger,
const SAVE_SIDE = 4000;                    // up to this on the whole picture's long side
const TOOLS = [
  ['select', 'Select', 'M5 2l10 9-5 1 3 6-2 1-3-6-3 4z', 'Click a mark to select it, then drag it or its handles'],
  ['pen', 'Pen', 'M3 17c3-1 4-6 7-9s5-4 7-5', 'Draw freehand'],
  ['line', 'Line', 'M3 17L17 3', 'Drag to draw a line'],
  ['arrow', 'Arrow', 'M3 17L16 4M9 4h7v7', 'Draw an arrow'],
  ['box', 'Box', 'M3 5h14v10H3z', 'Drag to draw a box'],
  ['ellipse', 'Ellipse', 'M10 4c4.4 0 8 2.7 8 6s-3.6 6-8 6-8-2.7-8-6 3.6-6 8-6z', 'Drag to draw an ellipse'],
  ['text', 'Text', 'M4 5h12M10 5v11', 'Click to type. Click a text to edit it.'],
  ['crop', 'Crop', 'M5 1v14h14M1 5h14v14', 'Draw to crop. Drag the frame or corners to adjust'],
];
const RECT_HANDLES = ['nw', 'n', 'ne', 'e', 'se', 's', 'sw', 'w'];
const CURSORS = { nw: 'nwse-resize', se: 'nwse-resize', ne: 'nesw-resize', sw: 'nesw-resize', n: 'ns-resize', s: 'ns-resize', e: 'ew-resize', w: 'ew-resize', from: 'move', to: 'move' };

const esc = (s) => clean(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
const r1 = (v) => Math.round(v * 10) / 10;
const r2 = (v) => Math.round(v * 100) / 100;     // a text's place: on a small photo a tenth of a picture px is a whole one on screen
const clamp = (v, a, b) => Math.min(Math.max(v, a), b);
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
document.head.append(el('style', { textContent: CSS }));
const FONT = (size) => `600 ${size}px Helvetica, Arial, sans-serif`;
const measure = document.createElement('canvas').getContext('2d');
// Text is measured at one size and scaled: at a few px, as on a small photo, the browser's measure is
// rough.
const REF = 100;
measure.font = FONT(REF);
const widthOf = (t, size) => measure.measureText(t.replace(/\t/g, ' ')).width * size / REF;   // a tab is as wide as a space, in the box too
function textWidth(text, size) { return Math.max(...String(text).split('\n').map((l) => widthOf(l, size))); }
const LINE = 1.15;   // a text's line height, in letter heights
const LEAST = 15;    // letters: a text breaks its lines at the picture's edge, but never narrower than this or its longest word

// A text's lines: its own line breaks, and a break where a line would pass `wrap` picture px (none if
// it has no wrap). The box it's typed in is laid out by the browser (pre-wrap, the same width), and
// the rules for where a line may break are many (spaces, dashes, no-break spaces, Chinese, long
// words), so the browser lays out the saved lines too, in a hidden copy of the box, and they break
// where the box did. The copy has the box's size before any zoom: k, the text's picture px per screen
// px then (some letters, as Chinese or emoji, don't grow in step with the size, so a copy at another
// size would break them elsewhere). Spaces at a line's end hang past it, as in the box, and are dropped.
let ruler, foot;
const wrapped = new Map();       // the lines of the texts seen last: asked for on every draw, key and hover
function rule(px, width, text) {
  makeRuler();
  ruler.style.font = FONT(px);
  ruler.style.lineHeight = String(LINE);
  ruler.style.width = width;
  ruler.firstChild.data = text;
  return ruler;
}
// Not in the body: the project page rebuilds that after each save (research.js, refresh), and a ruler that
// is out of the page measures nothing, so no line would break.
function makeRuler() {             // before a box is typed in: put in while typing, it ends Chrome's undo step
  if (!ruler) {
    ruler = el('div', { ariaHidden: 'true' });
    Object.assign(ruler.style, { position: 'fixed', left: '-100000px', top: '0', visibility: 'hidden', pointerEvents: 'none',
      whiteSpace: 'pre-wrap', tabSize: '1', overflowWrap: 'break-word', padding: '0', border: '0', margin: '0', boxSizing: 'content-box' });
    ruler.append('');                             // one text node, its words changed in place: a node taken out or put in
    document.documentElement.append(ruler);       // while typing ends Chrome's undo step, so ⌘Z took back one letter
    // One line of the box, with a mark of no size standing on the line its letters stand on.
    foot = el('div', { ariaHidden: 'true', textContent: 'x' }, el('span'));
    foot.style.cssText = ruler.style.cssText;
    foot.lastChild.style.display = 'inline-block';
    document.documentElement.append(foot);
  }
}
// How far under a line's top its letters stand, in picture px. Asked of the browser, which sets the
// box's letters by rules of its own (whole px, the font's own heights), so a kept text stands exactly
// where it was typed.
const feet = new Map();          // by size on screen, and by the browser's own zoom
function footOf(size, k) {
  const px = k > 0 ? size / k : 18;
  const key = `${px} ${window.devicePixelRatio}`;
  if (feet.has(key)) return feet.get(key) * size / px;
  makeRuler();
  foot.style.font = FONT(px);
  foot.style.lineHeight = String(LINE);
  const down = foot.lastChild.getBoundingClientRect().bottom - foot.getBoundingClientRect().top;
  if (feet.size > 200) feet.clear();
  feet.set(key, down);
  return down * size / px;
}
function wrapLines(text, size, wrap, k) {
  const px = k > 0 ? size / k : 18;
  const key = `${px} ${wrap / size} ${text}`;
  if (wrapped.has(key)) return wrapped.get(key);
  const out = [];
  for (const para of String(text).split('\n')) {
    if (!(wrap > 0) || !para) { out.push(para); continue; }
    rule(px, `${wrap * px / size}px`, para);
    if (ruler.offsetHeight < px * LINE * 1.5) { out.push(para); continue; }
    const node = ruler.firstChild, range = document.createRange();
    let start = 0, top = null;
    for (let i = 0; i < para.length; i++) {      // a line starts at the first letter below the one before
      const c = para.charCodeAt(i);
      if (c >= 0xdc00 && c <= 0xdfff) continue;  // the second half of a letter past U+FFFF
      range.setStart(node, i);
      range.setEnd(node, Math.min(para.length, i + (c >= 0xd800 && c <= 0xdbff ? 2 : 1)));
      const box = range.getClientRects()[0];
      if (!box) continue;
      if (top == null) top = box.top;
      else if (box.top > top + px * LINE / 2) { out.push(para.slice(start, i).replace(/[ \t]+$/, '')); start = i; top = box.top; }
    }
    out.push(para.slice(start));
  }
  if (wrapped.size >= 200) wrapped.delete(wrapped.keys().next().value);
  wrapped.set(key, out);
  return out;
}

// The room a text wants on its line, in picture px: as wide as it is, but no more than the least width
// its lines may break at, LEAST letters or its longest word if wider. Both measured by the copy of the
// box, unbroken and as narrow as it goes, at a px over (at the exact width the box broke the word).
const rooms = new Map();         // in the copy's px, at its size
function roomFor(text, size, k) {
  const px = k > 0 ? size / k : 18, key = `${px} ${text}`;
  if (!rooms.has(key)) {
    if (rooms.size >= 200) rooms.delete(rooms.keys().next().value);
    const t = text.replace(/[ \t]+$/gm, ''), w = (width) => Math.ceil(rule(px, width, t).getBoundingClientRect().width) + 1;
    rooms.set(key, t.trim() ? [w('max-content'), w('min-content')] : [0, 0]);
  }
  const [full, word] = rooms.get(key);
  return Math.min(full * size / px, Math.max(widthOf('n'.repeat(LEAST), size), word * size / px));
}

// A mark's SVG, in picture pixels.
function markSvg(m) {
  const c = m.color, w = r1(m.width);
  const line = `fill="none" stroke="${c}" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round"`;
  if (m.type === 'pen') {
    const p = m.points;
    if (p.length < 3) return `<path d="M${p.map((q) => q.map(r1).join(' ')).join('L')}" ${line}/>`;
    let d = `M${r1(p[0][0])} ${r1(p[0][1])}`;
    for (let i = 1; i < p.length - 1; i++)       // curves through the midpoints: smooth, and still on the stroke
      d += `Q${r1(p[i][0])} ${r1(p[i][1])} ${r1((p[i][0] + p[i + 1][0]) / 2)} ${r1((p[i][1] + p[i + 1][1]) / 2)}`;
    const q = p[p.length - 1];
    return `<path d="${d}L${r1(q[0])} ${r1(q[1])}" ${line}/>`;
  }
  const [x1, y1] = m.from ?? [0, 0], [x2, y2] = m.to ?? [0, 0];
  if (m.type === 'line') return `<path d="M${r1(x1)} ${r1(y1)}L${r1(x2)} ${r1(y2)}" ${line}/>`;
  if (m.type === 'arrow') {
    // A sharp head, no stroke round it. Its size: 95% of the old head, which had a rounded edge w/4 wide.
    const a = Math.atan2(y2 - y1, x2 - x1), L = 0.95 * (Math.max(m.width * 4, m.width + 10 * m.k) + 0.55 * m.width);
    const wing = (s) => `${r1(x2 - L * Math.cos(a + s))} ${r1(y2 - L * Math.sin(a + s))}`;
    return `<path d="M${r1(x1)} ${r1(y1)}L${r1(x2 - L * 0.7 * Math.cos(a))} ${r1(y2 - L * 0.7 * Math.sin(a))}" ${line}/>`
      + `<path d="M${r1(x2)} ${r1(y2)}L${wing(0.45)}L${wing(-0.45)}Z" fill="${c}"/>`;
  }
  const x = Math.min(x1, x2), y = Math.min(y1, y2), bw = Math.abs(x2 - x1), bh = Math.abs(y2 - y1);
  if (m.type === 'box') return `<rect x="${r1(x)}" y="${r1(y)}" width="${r1(bw)}" height="${r1(bh)}" rx="${r1(w)}" ${line}/>`;
  if (m.type === 'ellipse') return `<ellipse cx="${r1(x + bw / 2)}" cy="${r1(y + bh / 2)}" rx="${r1(bw / 2)}" ry="${r1(bh / 2)}" ${line}/>`;
  if (m.type === 'text') {
    // A white edge keeps the words readable over any part. Spaces count as typed, a tab as in widthOf.
    return `<text xml:space="preserve" x="${r2(m.at[0])}" y="${r2(m.at[1] + footOf(m.size, m.k))}" font-family="Helvetica, Arial, sans-serif" font-weight="600" font-size="${r1(m.size)}" fill="${c}" stroke="#fff" stroke-width="${r1(m.size * 0.18)}" paint-order="stroke">${wrapLines(m.text, m.size, m.wrap, m.k).map((l, i) => `<tspan x="${r2(m.at[0])}" dy="${i ? r2(m.size * LINE) : 0}">${esc(l.trim() ? l.replace(/\t/g, ' ') : '\u00a0')}</tspan>`).join('')}</text>`;
  }
  return '';
}

// The box around a mark, in picture px.
export function bbox(m) {
  if (m.type === 'text') {
    const lines = wrapLines(m.text, m.size, m.wrap, m.k);
    const w = m.fixed && m.wrap > 0 ? m.wrap : textWidth(lines.map((l) => l.trimEnd()).join('\n'), m.size);   // a width the person set: all of it
    return { x: m.at[0], y: m.at[1], w, h: m.size * LINE * lines.length };
  }
  const pts = m.type === 'pen' ? m.points : [m.from, m.to];
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
  return { x: Math.min(...xs), y: Math.min(...ys), w: Math.max(...xs) - Math.min(...xs), h: Math.max(...ys) - Math.min(...ys) };
}

// Where a mark points: an arrow at its tip, a line at its middle, the rest at the middle of their box.
function anchor(m) {
  if (m.type === 'arrow') return m.to;
  if (m.type === 'line') return [(m.from[0] + m.to[0]) / 2, (m.from[1] + m.to[1]) / 2];
  if (m.type === 'text') return m.at;
  const b = bbox(m);
  return [b.x + b.w / 2, b.y + b.h / 2];
}

function toSegment([px, py], [ax, ay], [bx, by]) {
  const dx = bx - ax, dy = by - ay, L = dx * dx + dy * dy;
  const t = L ? clamp(((px - ax) * dx + (py - ay) * dy) / L, 0, 1) : 0;
  return Math.hypot(px - ax - t * dx, py - ay - t * dy);
}

// Is a pen stroke a loop, drawn round and back to near its start? Then what it goes round is inside
// it, as with a box or an ellipse. Its ends may stay up to 20 px apart (at the zoom it was drawn at)
// or a fifth of its size. A stroke that only goes back and forth, or crosses itself like an 8,
// encloses little of its box: it stays a stroke.
export function closedLoop(m) {
  if (m.type !== 'pen' || m.points.length < 8) return false;
  const pts = m.points, b = bbox(m), [ax, ay] = pts[0], [zx, zy] = pts[pts.length - 1];
  if (Math.min(b.w, b.h) < 24 * (m.k ?? 1)) return false;   // a dot, a tick or a flat stroke is no loop
  if (Math.hypot(zx - ax, zy - ay) > Math.max(20 * (m.k ?? 1), 0.2 * Math.hypot(b.w, b.h))) return false;
  let twice = 0;                                        // the shoelace sum: twice the area it goes round
  for (let i = 0; i < pts.length; i++) {
    const [x0, y0] = pts[i], [x1, y1] = pts[(i + 1) % pts.length];
    twice += x0 * y1 - x1 * y0;
  }
  return Math.abs(twice) / 2 >= 0.3 * b.w * b.h;
}

// Is p inside the polygon pts (its last point back to its first), by the even-odd rule?
function inPolygon(pts, [px, py]) {
  let inside = false;
  for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) {
    const [xi, yi] = pts[i], [xj, yj] = pts[j];
    if (yi > py !== yj > py && px < xj + ((py - yj) * (xi - xj)) / (yi - yj)) inside = !inside;
  }
  return inside;
}

// Is p on the mark, give or take tol px? Lines count near their stroke; texts anywhere inside; boxes
// and ellipses anywhere inside too, or only near their stroke when `outline`.
function onMark(m, p, tol, outline = false) {
  if (m.type === 'pen' || m.type === 'line' || m.type === 'arrow') {
    const pts = m.type === 'pen' ? m.points : [m.from, m.to];
    const reach = m.width / 2 + tol;
    if (pts.length === 1) return Math.hypot(p[0] - pts[0][0], p[1] - pts[0][1]) <= reach;
    for (let i = 1; i < pts.length; i++) if (toSegment(p, pts[i - 1], pts[i]) <= reach) return true;
    return false;
  }
  const b = bbox(m);
  const inside = (d) => p[0] >= b.x - d && p[0] <= b.x + b.w + d && p[1] >= b.y - d && p[1] <= b.y + b.h + d;
  outline = outline && m.type !== 'text';
  const reach = m.width / 2 + tol;
  if (m.type === 'ellipse') {
    const rx = b.w / 2, ry = b.h / 2, dx = p[0] - b.x - rx, dy = p[1] - b.y - ry;
    if (!outline) return (dx / (rx + tol)) ** 2 + (dy / (ry + tol)) ** 2 <= 1;
    const o = ring(m, b);                     // the distance to the curve, flat or not
    for (let i = 1; i < o.length; i++) if (toSegment(p, o[i - 1], o[i]) <= reach) return true;
    return false;
  }
  if (!outline) return inside(tol);
  return inside(reach) && !(b.w > 2 * reach && b.h > 2 * reach && inside(-reach));
}

// The pixels of a w × h picture a stroke width px wide covers along pts, as a mask (1 = covered),
// walked half a pixel at a time.
function stroke(pts, width, w, h) {
  const r = Math.max(0.5, width / 2), R = Math.ceil(r);
  const seen = new Uint8Array(w * h);
  const disc = (cx, cy) => {
    for (let Y = Math.max(0, Math.floor(cy - R)); Y <= Math.min(h - 1, cy + R); Y++)
      for (let X = Math.max(0, Math.floor(cx - R)); X <= Math.min(w - 1, cx + R); X++)
        if ((X + 0.5 - cx) ** 2 + (Y + 0.5 - cy) ** 2 <= r * r) seen[Y * w + X] = 1;
  };
  disc(...pts[0]);
  for (let n = 1; n < pts.length; n++) {
    const [ax, ay] = pts[n - 1], [bx, by] = pts[n], steps = Math.ceil(Math.hypot(bx - ax, by - ay) * 2);
    for (let s = 1; s <= steps; s++) disc(ax + ((bx - ax) * s) / steps, ay + ((by - ay) * s) / steps);
  }
  return seen;
}

// The parts a mark meets, read off `map`: the part seen at each pixel of the picture (the page's
// partMap). Its paths go in the note so the agent can tell what the mark is
// about without looking at the picture:
// - an arrow: `from`, the part at its tail, and `to`, the part at its tip (null for empty space;
//   a part a few px off the point counts, as the end of a stroke often stops just short);
// - a line or a pen stroke: `touching`, every part under the stroke;
// - a box, an ellipse or a pen loop (closedLoop): `inside`, the parts seen wholly inside it (its
//   stroke may lie over their edge), and `touching`, the parts its outline crosses or that reach out
//   of it. A loop's outline runs on from its last point back to its first.
// Lists start with the part the mark covers most. Only parts shown count, as seen from the camera:
// one hidden behind another isn't there.
export function markParts(m, map) {
  const { w, h, id, names } = map;
  const ok = (i) => i >= 0 && i < names.length;
  const sorted = (count, keep = () => true) => [...count].filter(([i]) => keep(i)).sort((a, b) => b[1] - a[1]).map(([i]) => names[i]);
  if (m.type === 'arrow') {
    const R = Math.ceil(Math.max(4, m.width));
    const near = ([x, y]) => {
      const cx = Math.floor(x), cy = Math.floor(y);
      let best = -1, bd = Infinity;
      for (let dy = -R; dy <= R; dy++) for (let dx = -R; dx <= R; dx++) {
        const d = dx * dx + dy * dy, X = cx + dx, Y = cy + dy;
        if (d > R * R || d >= bd || X < 0 || Y < 0 || X >= w || Y >= h) continue;
        const i = id[Y * w + X];
        if (ok(i)) { best = i; bd = d; }
      }
      return ok(best) ? names[best] : null;
    };
    return { from: near(m.from), to: near(m.to) };
  }
  const count = new Map();
  const add = (i) => { if (ok(i)) count.set(i, (count.get(i) ?? 0) + 1); };
  const loop = closedLoop(m);
  if (m.type === 'line' || (m.type === 'pen' && !loop)) {
    // Every pixel the stroke covers, walked half a pixel at a time.
    const seen = stroke(m.type === 'pen' ? m.points : [m.from, m.to], m.width, w, h);
    for (let k = 0; k < seen.length; k++) if (seen[k]) add(id[k]);
    return { touching: sorted(count) };
  }
  if (m.type !== 'box' && m.type !== 'ellipse' && !loop) return null;
  // A pixel is within the shape when it's inside the stroke's outer edge, and past the outline
  // when it's also inside the inner edge. A part is inside when all of it that shows is within the
  // shape and some of it is past the outline: a box drawn tight round a part, its stroke over the
  // part's edge, still has it inside. Every other part within the shape is touching.
  const b = bbox(m), reach = m.width / 2, cx = b.x + b.w / 2, cy = b.y + b.h / 2;
  const pad = Math.max(0.5, reach) + 1;
  const x0 = Math.max(0, Math.floor(b.x - pad)), x1 = Math.min(w - 1, Math.ceil(b.x + b.w + pad));
  const y0 = Math.max(0, Math.floor(b.y - pad)), y1 = Math.min(h - 1, Math.ceil(b.y + b.h + pad));
  // An ellipse's outline is its stroke, walked round the curve: the stroke's edge isn't an ellipse,
  // and at the tips of a long thin one it bulges well past any.
  const rx = b.w / 2, ry = b.h / 2;
  let where;
  if (loop) {
    // The stroke with its gap closed is the outline; the pixels it goes round, row by row, are past it.
    const pts = m.points, ring = [...pts, pts[0]], edge = stroke(ring, m.width, w, h), fill = new Uint8Array(w * h);
    for (let Y = y0; Y <= y1; Y++) {
      const py = Y + 0.5, xs = [];
      for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) {
        const [xi, yi] = pts[i], [xj, yj] = pts[j];
        if (yi > py !== yj > py) xs.push(xj + ((py - yj) * (xi - xj)) / (yi - yj));
      }
      xs.sort((a, b) => a - b);
      for (let n = 0; n + 1 < xs.length; n += 2)
        for (let X = Math.max(x0, Math.ceil(xs[n] - 0.5)); X <= Math.min(x1, Math.floor(xs[n + 1] - 0.5)); X++) fill[Y * w + X] = 1;
    }
    where = (k) => (edge[k] ? 1 : fill[k] ? 2 : 0);
  } else if (m.type === 'ellipse') {
    const n = Math.max(16, Math.ceil(Math.PI * (rx + ry)));     // about 2 px a side
    const ring = Array.from({ length: n + 1 }, (_, j) => [cx + rx * Math.cos((j / n) * Math.PI * 2), cy + ry * Math.sin((j / n) * Math.PI * 2)]);
    const edge = stroke(ring, m.width, w, h);
    where = (k, dx, dy) => {
      const inner = rx > 0 && ry > 0 && (dx / rx) ** 2 + (dy / ry) ** 2 <= 1;
      return edge[k] ? 1 : inner ? 2 : 0;
    };
  } else {
    const within = (dx, dy, d) => Math.abs(dx) <= rx + d && Math.abs(dy) <= ry + d;
    where = (k, dx, dy) => (!within(dx, dy, reach) ? 0 : within(dx, dy, -reach) ? 2 : 1);
  }
  const met = new Map(), past = new Set();              // where: 0 outside, 1 on the outline, 2 past it
  for (let Y = y0; Y <= y1; Y++) for (let X = x0; X <= x1; X++) {
    const k = Y * w + X, i = id[k];
    if (!ok(i)) continue;
    const at = where(k, X + 0.5 - cx, Y + 0.5 - cy);
    if (!at) continue;
    met.set(i, (met.get(i) ?? 0) + 1);
    if (at === 2) past.add(i);
  }
  const total = map.totals ??= (() => {             // each part's pixels in the whole picture, once a Save
    const t = new Int32Array(names.length);
    for (let k = 0; k < id.length; k++) if (ok(id[k])) t[id[k]]++;
    return t;
  })();
  const whole = (i) => past.has(i) && met.get(i) === total[i];
  return { touching: sorted(met, (i) => !whole(i)), inside: sorted(met, whole) };
}

// Points every `step` px along a polyline, both ends included.
function along(pts, step = 2) {
  const out = [pts[0]];
  for (let n = 1; n < pts.length; n++) {
    const [ax, ay] = pts[n - 1], [bx, by] = pts[n], steps = Math.max(1, Math.ceil(Math.hypot(bx - ax, by - ay) / step));
    for (let s = 1; s <= steps; s++) out.push([ax + ((bx - ax) * s) / steps, ay + ((by - ay) * s) / steps]);
  }
  return out;
}

// A box or an ellipse's outline as a closed polyline, a corner every 6 px or so on an ellipse.
function ring(m, b) {
  if (m.type === 'box') return [[b.x, b.y], [b.x + b.w, b.y], [b.x + b.w, b.y + b.h], [b.x, b.y + b.h], [b.x, b.y]];
  const rx = b.w / 2, ry = b.h / 2, cx = b.x + rx, cy = b.y + ry, n = Math.max(16, Math.ceil(Math.PI * (rx + ry) / 6));
  return Array.from({ length: n + 1 }, (_, j) => [cx + rx * Math.cos((j / n) * Math.PI * 2), cy + ry * Math.sin((j / n) * Math.PI * 2)]);
}

// A mark's box, its ink as a polyline (a pen loop's closed) and the points that stand for it, worked out once a mark for
// each markLinks: a Save measures many points against the same marks.
let shapes = new WeakMap();
function geo(m) {
  let g = shapes.get(m);
  if (!g) {
    const b = bbox(m);
    const loop = closedLoop(m);
    g = { b, loop, ink: m.type === 'text' ? null : loop ? [...m.points, m.points[0]] : m.type === 'pen' ? m.points : isShape(m) ? ring(m, b) : [m.from, m.to] };
    shapes.set(m, g);
  }
  return g;
}

// How far p is from a box, 0 inside it.
const boxDistance = (b, p) => Math.hypot(Math.max(b.x - p[0], 0, p[0] - b.x - b.w), Math.max(b.y - p[1], 0, p[1] - b.y - b.h));
// Do two boxes overlap, the first grown by `grow` px?
const overlap = (a, b, grow) => a.x - grow <= b.x + b.w && b.x <= a.x + a.w + grow && a.y - grow <= b.y + b.h && b.y <= a.y + a.h + grow;

// How far p is from a mark's ink, in px (0 on it): a stroke, a box or ellipse's outline, or
// anywhere in a text's box. Past `limit` it may give any distance over the limit, found from the
// mark's box alone.
function inkDistance(m, p, limit = Infinity) {
  const g = geo(m), { b, ink } = g, out = boxDistance(b, p), half = m.width / 2;
  if (!ink) return out;
  if (out - half > limit) return out - half;
  let d = ink.length === 1 ? Math.hypot(p[0] - ink[0][0], p[1] - ink[0][1]) : Infinity;
  if (ink.length > 32 && limit < Infinity) {     // a long stroke: only the pieces in cells near p
    const grid = (g.grid ??= cells(ink)), r = limit + half;
    for (let X = Math.floor((p[0] - r) / CELL); X <= Math.floor((p[0] + r) / CELL); X++)
      for (let Y = Math.floor((p[1] - r) / CELL); Y <= Math.floor((p[1] + r) / CELL); Y++)
        for (const i of grid.get(X + ',' + Y) ?? []) d = Math.min(d, toSegment(p, ink[i - 1], ink[i]));
    return d === Infinity ? limit + 1 : Math.max(0, d - half);
  }
  for (let i = 1; i < ink.length; i++) d = Math.min(d, toSegment(p, ink[i - 1], ink[i]));
  return Math.max(0, d - half);
}

// A polyline's pieces by the CELL px squares they pass through, so a point looks only at nearby ones.
const CELL = 16;
function cells(ink) {
  const grid = new Map();
  for (let i = 1; i < ink.length; i++) {
    const [ax, ay] = ink[i - 1], [bx, by] = ink[i];
    for (let X = Math.floor(Math.min(ax, bx) / CELL); X <= Math.floor(Math.max(ax, bx) / CELL); X++)
      for (let Y = Math.floor(Math.min(ay, by) / CELL); Y <= Math.floor(Math.max(ay, by) / CELL); Y++) {
        const key = X + ',' + Y;
        if (!grid.has(key)) grid.set(key, []);
        grid.get(key).push(i);
      }
  }
  return grid;
}

// Is p past a box, ellipse or pen loop's outline, inside it?
function within(m, p) {
  const { b, loop, ink } = geo(m);
  if (loop) return inPolygon(ink, p);
  const rx = b.w / 2, ry = b.h / 2, dx = p[0] - b.x - rx, dy = p[1] - b.y - ry;
  if (m.type === 'box') return Math.abs(dx) < rx && Math.abs(dy) < ry;
  return rx > 0 && ry > 0 && (dx / rx) ** 2 + (dy / ry) ** 2 < 1;
}

const isShape = (m) => m.type === 'box' || m.type === 'ellipse';
const encloses = (m) => isShape(m) || geo(m).loop;    // has an inside
const isStroke = (m) => m.type === 'line' || m.type === 'arrow' || m.type === 'pen';
const area = (m) => { const { b } = geo(m); return b.w * b.h; };
// How far from a mark's ink still counts as on it: words get more room, as people start and end an
// arrow a little away from them and underline a little below.
const reachOf = (o, tol) => (o.type === 'text' ? Math.max(tol, o.size * 0.6) : tol);

// The mark at p, of `marks` but not `self`: the one whose ink is nearest within reach (the smaller
// one on a tie); else the smallest box, ellipse or pen loop p is inside of; else -1.
function markAt(marks, self, p, tol) {
  let best = -1, bd = Infinity, ba = Infinity;
  marks.forEach((o, i) => {
    if (o === self) return;
    const reach = reachOf(o, tol), d = inkDistance(o, p, reach);
    if (d > reach) return;
    const a = area(o);
    if (d < bd - 0.5 || (Math.abs(d - bd) <= 0.5 && a < ba)) { best = i; bd = d; ba = a; }
  });
  if (best >= 0) return best;
  marks.forEach((o, i) => {
    if (o === self || !encloses(o) || !within(o, p)) return;
    const a = area(o);
    if (a < ba) { best = i; ba = a; }
  });
  return best;
}

// Points that stand for a mark when a box or ellipse asks whether it is inside: along its ink, and
// for a text along a box a little smaller than its own (an ellipse drawn snug round words cuts the
// corners of their box), plus its middle.
function samples(m) {
  const g = geo(m);
  return (g.samples ??= sampled(m, g.b, g));
}
function sampled(m, b, g) {
  if (m.type === 'text') {
    const ix = Math.min(b.w * 0.15, b.h * 0.3), iy = b.h * 0.15;
    const x0 = b.x + ix, y0 = b.y + iy, x1 = b.x + b.w - ix, y1 = b.y + b.h - iy;
    return [...along([[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]), [(x0 + x1) / 2, (y0 + y1) / 2]];
  }
  return along(g.ink);
}

// The other marks each mark meets, by their place in `marks` (the marks the note keeps, as drawn,
// in picture px). One entry per mark, null when it meets none:
// - an arrow: `from` and `to`, the mark at its tail and at its tip (null for none). A box, an
//   ellipse or a pen loop counts there when the end is inside it and no other mark is at the end;
// - a line or a pen stroke: `touching`, the marks its stroke crosses or runs along;
// - a box, an ellipse or a pen loop (closedLoop): `inside`, the marks wholly inside it (they may lie on its outline), and
//   `touching`, the texts, boxes, ellipses and pen loops its outline crosses. A line or a pen stroke that
//   crosses the outline names the shape itself, so it isn't listed twice; an arrow names only
//   the marks at its ends;
// - a text: null. The marks round it or pointing at it name it.
export function markLinks(marks) {
  shapes = new WeakMap();                       // marks move between Saves: measure them afresh
  const sorted = (set) => [...set].sort((a, b) => a - b);
  return marks.map((m) => {
    const tol = Math.max(4 * (m.k ?? 1), m.width);
    if (m.type === 'arrow') {
      const at = (p) => { const i = markAt(marks, m, p, tol); return i < 0 ? null : i; };
      const from = at(m.from), to = at(m.to);
      return from === null && to === null ? null : { from, to };
    }
    if (m.type === 'line' || (m.type === 'pen' && !geo(m).loop)) {
      const pts = along(geo(m).ink), hit = new Set();
      marks.forEach((o, i) => {
        if (o === m) return;
        const reach = reachOf(o, m.width / 2 + 2 * (m.k ?? 1));
        if (overlap(geo(m).b, geo(o).b, reach + o.width / 2) && pts.some((p) => inkDistance(o, p, reach) <= reach)) hit.add(i);
      });
      return hit.size ? { touching: sorted(hit) } : null;
    }
    if (!encloses(m)) return null;
    const inside = new Set(), touching = new Set(), edge = m.width / 2;
    marks.forEach((o, i) => {
      if (o === m || !overlap(geo(m).b, geo(o).b, m.width)) return;   // apart: neither inside nor touching
      let on = 0, past = 0, out = 0;
      for (const p of samples(o)) {
        if (inkDistance(m, p, edge) <= edge) on++;
        else if (within(m, p)) past++;
        else out++;
      }
      if (!out && past) inside.add(i);
      else if ((!isStroke(o) || geo(o).loop) && (on || (past && out))) touching.add(i);
    });
    return inside.size || touching.size ? { inside: sorted(inside), touching: sorted(touching) } : null;
  });
}

function rectHandles(b) {
  const xs = { w: b.x, '': b.x + b.w / 2, e: b.x + b.w }, ys = { n: b.y, '': b.y + b.h / 2, s: b.y + b.h };
  return RECT_HANDLES.map((id) => {
    const v = id.match(/[ns]/)?.[0] ?? '', h = id.match(/[ew]/)?.[0] ?? '';
    return { id, x: xs[h], y: ys[v] };
  });
}

function handles(m) {
  if (m.type === 'line' || m.type === 'arrow') return [{ id: 'from', x: m.from[0], y: m.from[1] }, { id: 'to', x: m.to[0], y: m.to[1] }];
  const b = bbox(m);
  if (m.type === 'text') return [{ id: 'se', x: b.x + b.w, y: b.y + b.h }, { id: 'e', x: b.x + b.w, y: b.y + b.h / 2 }];   // its size; its width
  return rectHandles(b);
}

// The box b with the edges named by handle h moved to p. The corners may cross over.
function dragRect(b, h, [px, py]) {
  let x1 = b.x, y1 = b.y, x2 = b.x + b.w, y2 = b.y + b.h;
  if (h.includes('w')) x1 = px;
  if (h.includes('e')) x2 = px;
  if (h.includes('n')) y1 = py;
  if (h.includes('s')) y2 = py;
  return { x1, y1, x2, y2 };
}

const tidy = ({ x1, y1, x2, y2 }) => ({ x: Math.min(x1, x2), y: Math.min(y1, y2), w: Math.abs(x2 - x1), h: Math.abs(y2 - y1) });

function moved(m, dx, dy) {
  const t = ([x, y]) => [x + dx, y + dy];
  if (m.type === 'pen') return { ...m, points: m.points.map(t) };
  if (m.type === 'text') return { ...m, at: t(m.at) };
  return { ...m, from: t(m.from), to: t(m.to) };
}

// A text's width w at the given size, cut back to reach no further right than x = W.
function roomTo(w, m, size, W) {
  return Math.min(w, Math.max(widthOf('W', size), W - m.at[0]));
}

// Mark m with handle h dragged to p; a text's lines reach no further right than x = W.
function reshaped(m, h, p, W) {
  if (m.type === 'line' || m.type === 'arrow') return { ...m, [h]: p };
  const b = bbox(m);
  if (m.type === 'text' && h === 'e') {      // its width, kept from then on: as narrow as a letter, up to the edge
    const least = widthOf('W', m.size);
    return { ...m, wrap: clamp(p[0] - m.at[0], least, Math.max(least, W - m.at[0])), fixed: true };
  }
  if (m.type === 'text') {
    const s = Math.max((p[0] - b.x) / b.w, (p[1] - b.y) / b.h), size = clamp(m.size * s, 6 * m.k, 200 * m.k);
    return { ...m, size, ...(m.wrap && { wrap: roomTo(m.wrap * size / m.size, m, size, W) }) };   // the lines break where they did, the edge allowing
  }
  const r = dragRect(b, h, p);
  if (m.type === 'pen') {
    const sx = b.w > 1 ? (r.x2 - r.x1) / b.w : 1, sy = b.h > 1 ? (r.y2 - r.y1) / b.h : 1;   // a straight stroke only moves
    return { ...m, points: m.points.map(([x, y]) => [r.x1 + (x - b.x) * sx, r.y1 + (y - b.y) * sy]) };
  }
  return { ...m, from: [r.x1, r.y1], to: [r.x2, r.y2] };
}

// The Comment tool's button: pressed, it turns commenting on, and off again (off with marks asks first,
// as Esc does). Returns what shows it on or off.
export function commentTool(button, notes, isOn, start) {
  button.onclick = () => (isOn() ? notes.cancel(true) : start());
  return (on) => {
    button.classList.toggle('on', on);
    button.setAttribute('aria-pressed', String(on));
  };
}

// Do two boxes meet?
const meets = (b, c) => b.x <= c.x + c.w && b.x + b.w >= c.x && b.y <= c.y + c.h && b.y + b.h >= c.y;

// A crop in whole px, at least `least` px a side, inside a W × H picture.
function fitCrop(b, W, H, least = 1) {
  const side = (v, most) => Math.min(most, Math.max(1, Math.round(Math.max(v, least))));
  const w = side(b.w, W), h = side(b.h, H);
  return { x: clamp(Math.round(b.x), 0, W - w), y: clamp(Math.round(b.y), 0, H - h), w, h };
}

export class Annotate {
  // root: the toolbar's box, over the top of the page. layer: an empty box over the 3D view, under its
  // cards, for the picture and the marks.
  constructor(root, layer, { save, capture, nav, lock, closed, decorate, off = () => '', dirty = () => false, keepZoom = false }) {
    this.root = root;
    this.stage = layer;
    this.onSave = save;                    // async (result, with .copied, a promise; what capture gave); throws on failure
    this.capture = capture;                // () → the camera and the parts as they are at Save
    this.nav = nav;                        // { grab(e, move), drag(e), letGo(), wheel(e) }: moves the view
    this.onLock = lock;                    // (locked) when the first mark comes or the last one goes
    this.onClosed = closed;
    this.decorate = decorate;              // (g, k): paints what the saved picture has on top of the view, k its px per screen px
    this.off = off;                        // () → why there is no picture to draw on or save, '' when there is one
    this.dirty = dirty;                    // () → the page holds words of this note, to ask about before they are dropped
    this.keepZoom = keepZoom;              // unlocked, the picture stays where it is; otherwise it goes back to the view's place
    this.session = 0;                      // one more at each open and close: a save knows if it is still the same comment
    this.saving = false;
    this.tool = 'pen';
    this.prevTool = 'pen';                 // the tool to go back to when Crop is done
    this.viewing = false;                  // the page shows the picture with no pens: a press moves it, the keys are the page's
    this.color = COLORS[0];
    this.width = WIDTHS[1];
    this.build();
    window.addEventListener('resize', () => { if (!root.hidden) { this.fitPaper(); this.layText?.(); this.draw(); } });
  }

  build() {
    // Row 1: the tools, then the way out. Row 2: color and width.
    this.toolButtons = TOOLS.map(([id, name, d, hint]) => {
      const b = el('button', { className: 'tool', title: hint, innerHTML: `<svg viewBox="0 0 20 20"><path d="${d}" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg><span>${name}</span>` });
      b.onclick = () => this.setTool(id);
      b.dataset.tool = id;
      return b;
    });
    this.msg = el('span', { className: 'amsg' });
    const cancel = el('button', { className: 'plain', textContent: 'Discard', title: tip('Close without saving', KEYS.stop) });
    cancel.onclick = () => this.cancel();
    this.saveButton = el('button', { className: 'primary', textContent: 'Save', title: SAVE_TITLE });
    this.saveButton.onclick = () => this.save();
    this.exit = el('span', { className: 'exit' }, cancel, this.saveButton);
    this.bubble = el('div', { className: 'abubble', textContent: LOCKED, hidden: true });
    document.body.append(this.bubble);
    const row1 = el('div', { className: 'arow' }, el('div', { className: 'group' }, ...this.toolButtons),
      el('div', { className: 'grow' }), this.exit);

    this.colorButtons = COLORS.map((c, i) => {
      const b = el('button', { className: 'color', title: COLOR_NAMES[i] });
      b.style.background = c;
      b.onclick = () => this.setColor(c);
      b.dataset.color = c;
      return b;
    });
    this.picker = el('input', { type: 'color', value: '#7048e8', tabIndex: -1 });
    this.picker.onchange = () => this.setColor(this.picker.value);
    this.custom = el('button', { className: 'color custom', title: 'Other color' });
    this.custom.onclick = () => (this.picker.showPicker ? this.picker.showPicker() : this.picker.click());
    this.widthButtons = WIDTHS.map((w, i) => {
      const b = el('button', { className: 'width', title: WIDTH_NAMES[i], innerHTML: `<span style="height:${w}px"></span>` });
      b.onclick = () => this.setWidth(w);
      b.dataset.width = w;
      return b;
    });
    const row2 = el('div', { className: 'arow' }, el('div', { className: 'group' }, ...this.colorButtons, this.custom, this.picker),
      el('div', { className: 'group' }, ...this.widthButtons));
    // Pressed while a text is typed: the text is kept and picked, so the color or width goes to it.
    row2.addEventListener('pointerdown', (e) => {
      if (!this.textInput || !e.target.closest('button')) return;
      const at = this.editing ?? this.marks.length, words = clean(this.textInput.value).trim();
      this.commitText();
      if (words) this.select(at);
    }, true);

    this.img = el('canvas');               // the picture itself
    this.svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    this.paper = el('div', { className: 'paper' }, this.img, this.svg);
    this.fitButton = el('button', { className: 'plain afit', textContent: 'Fit', title: tip('Show the whole picture', KEYS.fit) });
    this.fitButton.onclick = () => { this.fitPaper(); this.draw(); };
    this.stage.className = 'astage';
    this.stage.hidden = true;
    this.stage.append(this.paper, this.fitButton);
    // The bar's messages (the lock, saving, a failed save, a copy) hang under it, below the buttons, so a
    // narrow window never cuts them off.
    this.root.append(el('div', { className: 'abar' }, row1, row2), this.msg);

    const s = this.stage;
    s.addEventListener('pointerdown', (e) => this.down(e));
    s.addEventListener('pointermove', (e) => this.move(e));
    s.addEventListener('pointerup', (e) => this.up(e));
    s.addEventListener('pointercancel', (e) => { if (this.drag && e.pointerId !== this.pointer) return; this.drag = null; this.live = null; this.nav.letGo(); this.draw(); });
    s.addEventListener('contextmenu', (e) => e.preventDefault());
    // A press redraws the marks, so the element pressed is gone by the time the browser moves the
    // focus, and the focus would fall to the page, away from the keys (Esc, Delete, ⌘Z). Keep it here.
    s.addEventListener('mousedown', (e) => {
      if (e.target.closest('button, input, textarea')) return;
      e.preventDefault();
      if (!this.textInput) this.root.focus({ preventScroll: true });
    });
    // The wheel and a trackpad pinch zoom the view until the first mark, then the picture.
    s.addEventListener('wheel', (e) => {
      e.preventDefault();
      this.commitText();
      if (this.locked) this.wheel(e); else this.nav.wheel(e);
    }, { passive: false });
    // The keys work wherever the focus is, a part's eye button included, but never while typing.
    window.addEventListener('keydown', (e) => {
      if (!this.isOpen || this.viewing || document.querySelector('dialog[open]')) return;    // a dialog answers its own keys (ours, the Customizer's)
      this.lastPress = null;        // a press after a key is a new start, never the second of a double-click
      if (e.target === this.textInput || e.target.closest?.(TYPED)) return;
      if (e.key === 'Escape') {
        e.preventDefault();
        if (this.drag) this.drag.edit = false;          // a text held down: let go, it stays shut
        if (this.sel != null) this.select(null); else this.cancel(true);
      }
      else if (isKey(e, KEYS.undo)) { e.preventDefault(); this.undo(); }
      else if (isKey(e, `Shift+${KEYS.undo}`.replace('Shift+Mod', 'Mod+Shift'))) e.preventDefault();   // redo, which there isn't
      else if ((e.key === 'Delete' || e.key === 'Backspace') && !e.metaKey && !e.ctrlKey) { e.preventDefault(); this.remove(); }
      else if (isKey(e, 'Mod+C') && !String(getSelection())) {     // ⌘C, Ctrl+C on a PC
        e.preventDefault();
        if (e.repeat) return;                                       // held down: once
        if (this.marks[this.sel]?.type === 'text') this.copyWords(this.marks[this.sel].text);   // a picked text: its words
        else this.copyPicture();                                                               // else the picture
      }
      else if (isKey(e, KEYS.fit) && this.locked) { e.preventDefault(); this.fitPaper(); this.draw(); }   // unlocked, the view's Fit
    });
  }

  // locate(x, y) → { part, point } or null, for a point in the picture's pixels. partMap(w, h) →
  // { w, h, id, names }: the part seen at each pixel of a w × h picture (see markParts). The page
  // calls setSize next, and paints the view into this.img (any size: it fills the picture).
  open(locate, partMap = null) {
    this.locate = locate;
    this.partMap = partMap;
    Object.assign(this, { W: 0, H: 0, marks: [], crop: null, history: [], live: null, drag: null, sel: null, editing: null, wasLocked: false, saving: false });
    this.session++;
    this.msg.textContent = '';
    this.msg.className = 'amsg';
    this.paintSave();
    getSelection()?.removeAllRanges();      // words picked on the page before are not what ⌘C copies now
    this.root.hidden = false;
    this.stage.hidden = false;
    this.paintBar();
    this.root.tabIndex = -1;
    this.root.focus();
  }

  // The picture's size in its own pixels. It follows the view's size until the first mark; a crop
  // keeps its place on the view.
  setSize(W, H) {
    if (W === this.W && H === this.H) return;
    if (this.W) {
      const sx = W / this.W, sy = H / this.H;
      const turned = (c) => c && fitCrop({ x: c.x * sx, y: c.y * sy, w: c.w * sx, h: c.h * sy }, W, H);
      this.crop = turned(this.crop);
      if (!this.marks.length) this.viewMoved();      // undo's crops keep their places too; its marks can't
      this.history = this.history.map((h) => ({ ...h, crop: turned(h.crop) }));
    }
    this.W = W; this.H = H;
    this.svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
    this.fitPaper();
    this.draw();
  }

  get isOpen() { return !this.root.hidden; }

  // What a reload should bring back: the tools, and the marks and crop on a W × H picture. Words
  // being typed count as typed.
  memory() {
    let marks = this.marks;
    if (this.textInput) {
      const text = clean(this.textInput.value).trim(), m = { ...this.textMark, text }, i = this.editing;
      if (i == null) { if (text) marks = [...marks, m]; }
      else if (!text) marks = marks.filter((_, j) => j !== i);
      else if (text !== marks[i].text) marks = marks.map((x, j) => (j === i ? m : x));   // the same words: kept as they were, breaks and all
    }
    return { tool: this.tool, prevTool: this.prevTool, color: this.color, width: this.width, W: this.W, H: this.H, marks, crop: this.crop };
  }

  // Right after open() and setSize(), with what memory() gave before the reload. The picture may be
  // another size now. Its height shows as much of the model as before (the view keeps its height in
  // mm), so the marks scale with the height and stay centred across: they land on the same spots.
  recall(m) {
    const tools = TOOLS.map((t) => t[0]), num = Number.isFinite, pt = (p) => Array.isArray(p) && p.length === 2 && p.every(num);
    if (tools.includes(m.tool)) this.tool = m.tool;
    if (tools.includes(m.prevTool) && m.prevTool !== 'crop') this.prevTool = m.prevTool;
    if (/^#[0-9a-f]{6}$/i.test(m.color)) this.color = m.color;
    if (WIDTHS.includes(m.width)) this.width = m.width;
    const good = (x) => x && typeof x === 'object' && x.width > 0 && num(x.width) && x.k > 0 && num(x.k) && /^#[0-9a-f]{6}$/i.test(x.color) && (
      x.type === 'pen' ? Array.isArray(x.points) && x.points.length > 0 && x.points.every(pt)
        : x.type === 'text' ? typeof x.text === 'string' && pt(x.at) && x.size > 0 && num(x.size) && (x.wrap === undefined || num(x.wrap))
          : ['line', 'arrow', 'box', 'ellipse'].includes(x.type) && pt(x.from) && pt(x.to));
    const marks = Array.isArray(m.marks) ? m.marks.filter(good) : [];
    const c = m.crop, crop = c && [c.x, c.y, c.w, c.h].every(num) && c.w > 0 && c.h > 0 ? c : null;
    if (this.W && num(m.W) && num(m.H) && m.W > 0 && m.H > 0 && (marks.length || crop)) {
      const k = this.H / m.H, dx = (this.W - m.W * k) / 2, at = ([x, y]) => [x * k + dx, y * k];
      this.marks = marks.map((x) => {
        const y = { ...x, width: x.width * k, k: x.k * k };
        if (x.type === 'pen') y.points = x.points.map(at);
        else if (x.type === 'text') { y.at = at(x.at); y.size = x.size * k; if (x.wrap > 0) y.wrap = x.wrap * k; else delete y.wrap; }
        else { y.from = at(x.from); y.to = at(x.to); }
        return y;
      });
      if (crop) {
        const [x, y] = at([crop.x, crop.y]);
        // Kept inside the picture: a narrower window cuts its sides.
        const x0 = Math.max(0, Math.round(x)), y0 = Math.max(0, Math.round(y));
        const x1 = Math.min(this.W, Math.round(x + crop.w * k)), y1 = Math.min(this.H, Math.round(y + crop.h * k));
        this.crop = x1 - x0 > 0 && y1 - y0 > 0 ? { x: x0, y: y0, w: x1 - x0, h: y1 - y0 } : null;
      }
    }
    this.paintBar();
    this.draw();                            // the marks lock the view
  }

  // A mark on the picture (or one being drawn or typed) locks the view; a crop doesn't.
  get locked() {
    return this.isOpen && (this.marks.length > 0 || !!this.textInput || (!!this.live && this.live.type !== 'crop'));
  }

  // The view moved while free: a mark from before it would land on a different picture, so undo
  // can't bring those back. Crops can come back: they don't point at anything.
  viewMoved() {
    if (this.history.some((h) => h.marks.length)) this.history = this.history.filter((h) => !h.marks.length);
  }

  // Another picture came under a comment with no marks: what was drawn on the one before can't come back.
  newPicture() {
    Object.assign(this, { crop: null, history: [], sel: null });
    this.draw();
  }

  close() {
    this.session++;
    this.saving = false;
    this.commitText(true);
    const ask = document.getElementById('ask');
    if (ask?.open && ask.owner === this) ask.close();
    this.nav.letGo();
    this.root.hidden = true;
    this.stage.hidden = true;
    this.unglow();
    this.checkLock();                      // closed is never locked
    this.onClosed();
  }

  // Someone tried to move the locked view: Discard and Save glow, since one of them is the way on,
  // and the bar says what to do. A click also gets the same words in a bubble where it landed.
  // The 3D mouse sends a stream of moves while pushed, so it glows once it's been pushed a moment.
  nudge(steady = false, at = null, words = LOCKED) {
    if (!this.isOpen) return;
    const now = performance.now();
    if (steady) {
      if (!this.push || now - this.push.last > 250) this.push = { start: now, last: now };
      this.push.last = now;
      if (now - this.push.start < PUSHED) return;
    }
    this.exit.classList.add('glow');
    if (!this.msg.textContent || this.msg.classList.contains('lock') || this.msg.classList.contains('said')) {
      this.msg.textContent = words;
      this.msg.className = 'amsg lock';
    }
    if (at) { this.bubble.textContent = words; this.showBubble(at); }
    clearTimeout(this.glowTimer);
    this.glowTimer = setTimeout(() => this.unglow(), GLOW);
  }

  // A word in the bar that goes by itself, unless something else says more first.
  say(words, bad = false) {
    this.unglow();
    this.msg.textContent = words;
    this.msg.className = bad ? 'amsg bad said' : 'amsg said';
    clearTimeout(this.sayTimer);
    this.sayTimer = setTimeout(() => {
      if (this.msg.classList.contains('said')) { this.msg.textContent = ''; this.msg.className = 'amsg'; }
    }, SAID);
  }

  unglow() {
    clearTimeout(this.glowTimer);
    this.exit.classList.remove('glow');
    this.bubble.hidden = true;
    if (this.msg.classList.contains('lock')) { this.msg.textContent = ''; this.msg.className = 'amsg'; }
  }

  // The bubble sits just above the click, kept inside the window.
  showBubble({ x, y }) {
    const b = this.bubble;
    b.hidden = false;
    const w = b.offsetWidth, h = b.offsetHeight;
    b.style.left = `${clamp(x - w / 2, 8, innerWidth - w - 8)}px`;
    b.style.top = `${y - h - 14 >= 8 ? y - h - 14 : y + 18}px`;
  }

  // Tells the page when the lock changes; unlocked, the picture goes back to the view's own place (keepZoom: it stays).
  checkLock() {
    const locked = this.locked;
    if (locked === this.wasLocked) return;
    this.wasLocked = locked;
    if (!locked) {
      if (!this.keepZoom) {
        if (this.drag?.kind === 'pan') this.drag = null;     // ⌘Z in the middle of a pan: the picture fits the view again
        this.fitPaper();
      }
      this.unglow();
    }
    this.paintBar();
    this.onLock(locked);
  }

  // The Discard button leaves at once. Esc and the Comment tool ask first when there are marks or words (Esc also drops a
  // pick, so a second press too many would lose the work). While a note is being saved nothing leaves.
  cancel(ask = false) {
    if (this.saving) return;
    if (this.textInput) return this.commitText(true);
    if (ask && (this.marks.length || this.crop || this.dirty())) return this.askDiscard();
    this.close();
  }

  // Asked on the page, never with the browser's confirm(): a browser built into an app answers that
  // one by itself, with Cancel. Keep has the focus, so Enter or Esc keeps the marks.
  askDiscard() {
    let d = document.getElementById('ask');
    if (!d) {
      d = el('dialog', { id: 'ask' });
      const keep = el('button', { type: 'button', className: 'primary', textContent: 'Keep' });
      const drop = el('button', { type: 'button', className: 'plain', textContent: 'Discard' });
      keep.onclick = () => d.close();
      drop.onclick = () => { const of = d.owner; d.close(); if (of.isOpen) of.close(); };
      d.append(el('p'), el('div', { className: 'ask-foot' }, drop, keep));
      document.body.append(d);
    }
    d.owner = this;                       // the comment it asks about, of the page's two
    d.querySelector('p').textContent = this.marks.length || this.crop ? 'Discard your marks?' : 'Discard your note?';
    if (!d.open) { d.showModal(); d.querySelector('.primary').focus(); }
  }

  // ----- the picture on screen -----
  // k0: picture px per screen px when the whole picture fits; what's drawn is sized with it, so it
  // comes out the same in the picture at any zoom. k: the same at the zoom now, for the mouse and for
  // a text, whose letters are as large on screen at any zoom.
  fitPaper() {
    if (!this.W) return;
    const sw = this.stage.clientWidth, sh = this.stage.clientHeight;
    this.fitScale = Math.min(sw / this.W, sh / this.H);
    this.k0 = 1 / this.fitScale;
    this.zoom = 1;
    this.ox = (sw - this.W * this.fitScale) / 2;
    this.oy = (sh - this.H * this.fitScale) / 2;
    this.fitAt = [this.ox, this.oy];
    this.place();
  }

  place() {
    const s = this.fitScale * this.zoom;
    this.k = 1 / s;
    Object.assign(this.paper.style, { left: `${this.ox}px`, top: `${this.oy}px`, width: `${this.W * s}px`, height: `${this.H * s}px` });
    this.fitButton.hidden = this.zoom === 1 && this.ox === this.fitAt[0] && this.oy === this.fitAt[1];
  }

  // The wheel, or a pinch on a trackpad, zooms about the pointer.
  wheel(e) {
    const r = this.stage.getBoundingClientRect();
    this.zoomAt(e.clientX - r.left, e.clientY - r.top, Math.exp(-e.deltaY * (e.deltaMode === 1 ? 16 : 1) * (e.ctrlKey ? 0.01 : 0.0015)));
  }

  // Zooms by f about the point (x, y) of the stage, which stays put.
  zoomAt(x, y, f) {
    const zoom = clamp(this.zoom * f, 1, MAX_ZOOM);
    if (zoom === 1) { this.fitPaper(); this.draw(); return; }
    const k = zoom / this.zoom;
    this.ox = x - (x - this.ox) * k;
    this.oy = y - (y - this.oy) * k;
    this.zoom = zoom;
    this.place();
    this.draw();          // handles keep their size on screen
  }

  paintBar() {
    for (const b of this.toolButtons) b.classList.toggle('on', b.dataset.tool === this.tool);
    for (const b of this.colorButtons) b.classList.toggle('on', b.dataset.color === this.color);
    const custom = !COLORS.includes(this.color);
    this.custom.classList.toggle('on', custom);
    this.custom.style.setProperty('--picked', custom ? this.color : 'transparent');
    for (const b of this.widthButtons) b.classList.toggle('on', +b.dataset.width === this.width);
  }

  setTool(id) {
    if (this.saving) return;              // the note is what Save saw
    this.commitText();
    if (id === 'crop' && this.tool !== 'crop') this.prevTool = this.tool;
    this.tool = id;
    if (id === 'crop') this.sel = null;
    this.paintBar();
    this.draw();
  }

  // A color or width change goes to the picked mark too.
  setColor(c) {
    if (this.saving) return;
    this.color = c;
    this.change((m) => ({ ...m, color: c }));
    this.paintBar();
  }

  setWidth(w) {
    if (this.saving) return;
    this.width = w;
    this.change((m) => (m.type !== 'text' ? { ...m, width: w * m.k }
      : { ...m, size: TEXT[w] * m.k, ...(m.wrap && { wrap: roomTo(m.wrap * TEXT[w] * m.k / m.size, m, TEXT[w] * m.k, this.rightOf(m)) }) }));
    this.paintBar();
  }

  // How far right a text starting at m.at may reach: the crop's edge when it starts in the crop, else the picture's.
  rightOf(m) {
    const c = this.crop, [x, y] = m.at || [0, 0];
    return c && x >= c.x && x < c.x + c.w && y >= c.y && y < c.y + c.h ? c.x + c.w : this.W;
  }

  change(f) {
    if (this.sel == null) return;
    const was = this.marks[this.sel], now = f(was);
    if (JSON.stringify(now) === JSON.stringify(was)) return;      // the same color or width again: nothing to undo
    this.remember();
    this.marks = this.marks.map((m) => (m === was ? now : m));
    this.draw();
  }

  select(i) {
    this.sel = i;
    this.draw();
  }

  remove() {
    if (this.saving) return;
    if (this.sel != null) {
      this.remember();
      this.marks = this.marks.filter((_, i) => i !== this.sel);
      this.sel = null;
    } else if (this.tool === 'crop' && this.crop) {
      this.remember();
      this.crop = null;
    }
    this.draw();
  }

  at(e) {
    const r = this.svg.getBoundingClientRect();
    return [clamp((e.clientX - r.left) * this.k, 0, this.W), clamp((e.clientY - r.top) * this.k, 0, this.H)];
  }

  // The mark under p that passes `which`: the smallest one, so a mark inside a big box can be picked.
  // Boxes and ellipses only by their stroke: inside one is room to draw and write, whatever the tool.
  pick(p, which = () => true) {
    let best = -1, area = Infinity;
    this.marks.forEach((m, i) => {
      if (!which(m) || !onMark(m, p, 5 * this.k, true)) return;
      const b = bbox(m), a = b.w * b.h;
      if (a <= area) { best = i; area = a; }
    });
    return best;
  }

  handleAt(list, [x, y], reach = 8) {
    let best = null, near = reach * this.k;  // the nearest handle within reach, not the first
    for (const h of list) {
      const d = Math.hypot(h.x - x, h.y - y);
      if (d <= near) { best = h.id; near = d; }
    }
    return best;
  }

  remember() { this.history.push({ marks: this.marks, crop: this.crop }); }

  undo() {
    if (this.saving) return;
    if (this.textInput) return this.commitText(true);
    const last = this.history.pop();
    if (last) { this.marks = last.marks; this.crop = last.crop; this.sel = null; this.draw(); }
  }

  // A double-click away from a text: the end of what was going on. Drops the pick, leaves Crop.
  finish() {
    this.commitText();
    this.sel = null;
    if (this.tool === 'crop') this.setTool(this.prevTool);
    else this.draw();
  }

  // ----- the mouse -----
  // What a press does: right or middle moves the picture; a double-click on a text retypes it, whatever
  // the tool, elsewhere finishes. With Crop: a handle resizes the crop, inside it moves it, outside draws a new one.
  // Otherwise: a handle of the picked mark reshapes it, the picked mark itself moves; any other mark
  // under the press is picked and moves (a box or an ellipse only by its stroke); Text writes, and a
  // text clicked without moving opens to be typed in;
  // Select drops the pick on empty space; a drawing tool draws there.
  down(e) {
    if (e.target.closest('button, input, textarea')) return;      // the Fit button, the text being typed (a press there places the caret)
    if (this.saving) return;                            // the note is what Save saw
    if (this.drag && e.pointerId !== this.pointer) return;        // a second finger, or the mouse under one: the first goes on
    if (this.textInput) {                               // the first press of a double-click on another text, maybe
      const last = this.lastPress, p = this.at(e), on = e.button === 0 && this.svg.contains(e.target);   // before the redraw takes it
      if (last && e.timeStamp - last.t < 400 && Math.hypot(p[0] - last.p[0], p[1] - last.p[1]) < 6 * this.k) { this.lastPress = null; return; }   // the second press of the double-click that opened it
      this.commitText();
      if (on) this.lastPress = { t: e.timeStamp, p };
      return;
    }
    this.pointer = e.pointerId;
    this.stage.setPointerCapture(e.pointerId);
    if (this.viewing) { this.drag = { kind: 'view' }; this.nav.grab(e); return; }
    if (e.button !== 0 && !this.locked) { this.drag = { kind: 'view' }; this.nav.grab(e); return; }
    if (e.button !== 0) { this.drag = { kind: 'pan', x: e.clientX, y: e.clientY }; return; }
    if (!this.svg.contains(e.target)) { this.select(null); return; }
    const off = this.off();
    if (off) { this.say(off, true); return; }
    getSelection()?.removeAllRanges();                  // words picked elsewhere on the page are not what ⌘C copies now
    const p = this.at(e);
    const start = { p, moved: false };
    // A second press soon after the first: on a text it retypes it, with any tool, elsewhere it finishes.
    // (Each press redraws the marks, so the browser's own dblclick never comes.)
    const last = this.lastPress;
    this.lastPress = { t: e.timeStamp, p };
    if (last && e.timeStamp - last.t < 400 && Math.hypot(p[0] - last.p[0], p[1] - last.p[1]) < 6 * this.k) {
      e.preventDefault();
      this.lastPress = null;
      const i = this.pick(p, (m) => m.type === 'text');
      if (i >= 0) this.editText(i, e); else this.finish();
      return;
    }
    if (this.tool === 'crop') {
      const h = this.crop && this.handleAt(rectHandles(this.crop), p, 14);
      if (h) this.drag = { ...start, kind: 'crop-size', h, orig: this.crop };
      else if (this.crop && onMark({ type: 'box', from: [this.crop.x, this.crop.y], to: [this.crop.x + this.crop.w, this.crop.y + this.crop.h] }, p, 0))
        this.drag = { ...start, kind: 'crop-move', orig: this.crop };
      else { this.drag = { ...start, kind: 'draw' }; this.live = { type: 'crop', from: p, to: p }; }
      return;
    }
    const m = this.sel != null ? this.marks[this.sel] : null;
    const h = m && this.handleAt(handles(m), p);
    if (h) { this.drag = { ...start, kind: 'size', h, orig: m }; return; }
    const write = this.tool === 'text';      // with Text, a text pressed and let go opens to be typed in; dragged, it moves
    if (m && onMark(m, p, 5 * this.k, true)) { this.drag = { ...start, kind: 'move', orig: m, edit: write && m.type === 'text' }; return; }
    const i = this.pick(p);
    if (write && i >= 0 && this.marks[i].type === 'text') {
      e.preventDefault();           // the press would take the focus from the box it opens
      this.select(i);
      this.drag = { ...start, kind: 'move', orig: this.marks[i], edit: true };
      return;
    }
    if (i >= 0 || this.tool === 'select') {
      const had = this.sel != null;        // a click that only drops the pick isn't a try to turn the view
      this.select(i >= 0 ? i : null);
      if (i >= 0) this.drag = { ...start, kind: 'move', orig: this.marks[i] };
      else if (!this.locked) { this.drag = { kind: 'view' }; this.nav.grab(e, e.shiftKey); }    // Select on empty space turns the view
      else this.drag = { kind: 'blocked', x: e.clientX, y: e.clientY, had };      // it would turn the view: say why not
      return;
    }
    if (this.tool === 'text') { e.preventDefault(); this.newText(p); return; }
    this.select(null);
    this.drag = { ...start, kind: 'draw' };
    const base = { type: this.tool, color: this.color, width: this.width * this.k0, k: this.k0 };
    this.live = this.tool === 'pen' ? { ...base, points: [p], tip: p } : { ...base, from: p, to: p };
    this.checkLock();                     // the view stays put under a mark being drawn
  }

  move(e) {
    const d = this.drag;
    if (!d) { this.hover(e); return; }
    if (e.pointerId !== this.pointer) return;
    if (d.kind === 'view') { this.nav.drag(e); return; }
    if (d.kind === 'blocked') {
      if (!d.told && Math.hypot(e.clientX - d.x, e.clientY - d.y) > 4) { d.told = true; this.nudge(false, { x: e.clientX, y: e.clientY }); }
      return;
    }
    if (d.kind === 'pan') {
      this.ox += e.clientX - d.x; this.oy += e.clientY - d.y;
      d.x = e.clientX; d.y = e.clientY;
      this.place();
      return;
    }
    const p = this.at(e);
    if (!d.moved) {
      if (Math.hypot(p[0] - d.p[0], p[1] - d.p[1]) < 3 * this.k) return;    // still a click
      d.moved = true;
      this.lastPress = null;          // a drag, so the next press is a new start, not a double-click
      if (d.kind !== 'draw') this.remember();
    }
    const dx = p[0] - d.p[0], dy = p[1] - d.p[1];
    if (d.kind === 'draw') {
      const m = this.live;
      if (m.type === 'pen') {
        m.tip = [m.tip[0] + (p[0] - m.tip[0]) * SMOOTH, m.tip[1] + (p[1] - m.tip[1]) * SMOOTH];
        const last = m.points[m.points.length - 1];
        if (Math.hypot(m.tip[0] - last[0], m.tip[1] - last[1]) > 1.5 * this.k) m.points.push(m.tip);
      } else m.to = p;
    } else if (d.kind === 'move' || d.kind === 'size') {
      const m = d.kind === 'move' ? moved(d.orig, dx, dy) : reshaped(d.orig, d.h, p, this.rightOf(d.orig));
      this.marks = this.marks.map((x, i) => (i === this.sel ? m : x));
    } else if (d.kind === 'crop-move') {
      const c = d.orig;
      this.crop = { ...c, x: clamp(Math.round(c.x + dx), 0, this.W - c.w), y: clamp(Math.round(c.y + dy), 0, this.H - c.h) };
    } else if (d.kind === 'crop-size') {
      this.crop = this.cropOf(dragRect(d.orig, d.h, p));
    }
    this.draw();
  }

  up(e) {
    const d = this.drag;
    if (!d || e.pointerId !== this.pointer) return;
    this.drag = null;
    if (d.kind === 'view') { this.nav.letGo(); return; }
    if (d.kind === 'blocked') { if (!d.told && !d.had) this.nudge(false, { x: e.clientX, y: e.clientY }); return; }
    if (d.edit && !d.moved) {             // let go where pressed: open it, if it is still there (Esc, Delete, ⌘Z)
      const i = this.marks.indexOf(d.orig);
      if (i >= 0) this.editText(i, e);
      return;
    }
    if (d.kind !== 'draw') { this.draw(); return; }
    const m = this.live;
    this.live = null;
    if (!d.moved) { this.draw(); return; }     // a click on empty space: nothing drawn
    const p = this.at(e);
    if (m.type === 'pen') m.points.push(p); else m.to = p;
    this.remember();
    if (m.type === 'crop') this.crop = this.cropOf({ x1: m.from[0], y1: m.from[1], x2: m.to[0], y2: m.to[1] });
    else { delete m.tip; this.marks = [...this.marks, m]; }
    this.draw();
  }

  cropOf(r) {
    return fitCrop(tidy(r), this.W, this.H, 8 * this.k0);
  }

  // The cursor says what a press would do.
  hover(e) {
    if (this.viewing) { this.stage.style.cursor = this.svg.contains(e.target) ? 'grab' : 'default'; return; }
    if (!this.svg.contains(e.target)) { this.stage.style.cursor = 'default'; return; }
    const p = this.at(e);
    let c = this.tool === 'text' ? 'text' : this.tool === 'select' ? (this.locked ? 'default' : 'grab') : 'crosshair';
    if (this.tool === 'crop' && this.crop) {
      const h = this.handleAt(rectHandles(this.crop), p, 14);
      const b = this.crop;
      if (h) c = CURSORS[h];
      else if (p[0] >= b.x && p[0] <= b.x + b.w && p[1] >= b.y && p[1] <= b.y + b.h) c = 'move';
    } else if (this.tool !== 'crop') {
      const m = this.sel != null ? this.marks[this.sel] : null;
      const h = m && this.handleAt(handles(m), p);
      if (h) c = CURSORS[h];
      else if (m && onMark(m, p, 5 * this.k, true)) c = 'move';
      else {
        const i = this.pick(p);
        if (i >= 0) c = this.tool === 'text' && this.marks[i].type === 'text' ? 'text' : 'move';
      }
    }
    this.stage.style.cursor = c;
  }

  // ----- text -----
  newText(p) {
    this.select(null);
    this.askText({ type: 'text', text: '', at: p, color: this.color, size: TEXT[this.width] * this.k, width: this.width * this.k, k: this.k }, null);
  }

  editText(i, e) {                     // e: the press that opened it; the caret goes there
    this.select(null);
    this.askText(this.marks[i], i, e);
  }

  // A box to type in, over the spot; index: the text mark it replaces, or null for a new one.
  // Its lines break at the picture's right edge, or the view's or the crop's if nearer (zoomed in, the
  // picture's is off the view). The box starts at the spot; should its words want more room than there
  // is (up to LEAST letters, or the longest word), it moves left as they come, so it never passes the
  // edge, and up as its lines come, so the last stays above the bottom. A text typed before keeps its breaks and its place until its words change, so a look at it
  // changes nothing; one whose width was set by its side handle keeps that width and place whatever is typed.
  askText(mark, index, press) {
    this.commitText();
    makeRuler();
    const [x, y] = mark.at, c = this.crop, inCrop = c && x >= c.x && x < c.x + c.w && y >= c.y && y < c.y + c.h;
    const was = mark.text, own = mark.wrap, fixed = mark.fixed && own > 0;           // no wrap on a text from before widths were kept
    mark = { ...mark };
    const input = el('textarea', { className: 'atext', value: mark.text, rows: 1, spellcheck: false });
    // The box is laid out at the size the kept lines are (see wrapLines), and scaled to the zoom, so its
    // lines break where theirs will.
    const k = mark.k > 0 ? mark.k : this.k;
    Object.assign(input.style, { color: mark.color, fontSize: `${mark.size / k}px` });
    // Run at each letter, and again when the window changes its size: everything is measured afresh.
    const fit = () => {
      const r = k / this.k, same = index != null && clean(input.value).trim() === was, [ox, oy] = [this.ox * this.k, this.oy * this.k];
      const edge = Math.min(this.W, this.stage.clientWidth * this.k - ox, inCrop ? c.x + c.w : Infinity);
      const start = Math.min(x, Math.max(0, -ox, inCrop ? c.x : 0));              // the left end of the room
      let at = x;
      if (fixed || same) mark.wrap = own;                                           // a width set by hand stays
      else {
        at = Math.max(start, Math.min(x, edge - roomFor(input.value.trim(), mark.size, mark.k)));
        mark.wrap = edge - at;
      }
      const frame = this.frameText(input, r);
      input.style.left = `${at / this.k}px`;
      input.rows = wrapLines(input.value, mark.size, mark.wrap, mark.k).length;
      input.style.width = `${(fixed ? own : Math.min(textWidth(input.value || 'M', mark.size) + mark.size, mark.wrap || Infinity)) / k}px`;
      while (input.scrollHeight > input.clientHeight && input.rows < 1000) input.rows++;   // should the browser break a line sooner
      let top = y;
      if (!same) {                                                                  // its last line stays above the bottom while there is room over it
        const bottom = Math.min(this.H, this.stage.clientHeight * this.k - oy, inCrop ? c.y + c.h : Infinity);
        top = Math.max(Math.min(y, Math.max(0, -oy, inCrop ? c.y : 0)), Math.min(y, bottom - input.rows * mark.size * LINE));
      }
      input.style.top = `${top / this.k}px`;
      mark.at = [at, top];
      if (frame) Object.assign(frame.style, { left: `${at / this.k - 1}px`, top: `${top / this.k - 1}px`, width: `${input.offsetWidth * r}px`, height: `${input.offsetHeight * r}px` });
    };
    input.oninput = fit;
    input.onkeydown = (ev) => {
      if (ev.isComposing || ev.keyCode === 229) return;      // Enter and Esc pick or drop a word of the keyboard's own (Japanese, Chinese)
      if (ev.key === 'Enter' && ev.shiftKey) { /* a line break, in the box */ }
      else if (ev.key === 'Enter') { ev.preventDefault(); this.commitText(); }
      else if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); this.commitText(true); }
    };
    input.onblur = () => { if (document.hasFocus()) this.commitText(); };      // another window came in front: the box waits
    // The double-click that opened the box may end in it: that press picks no word. Presses that start in
    // the box count on their own, whatever the browser counts: the second of them takes all its words.
    const from = press && { x: press.clientX, y: press.clientY, t: performance.now() };
    const caret = (ev) => {      // the caret where ev was, or after the last word
      const c = ev && document.caretPositionFromPoint?.(ev.clientX, ev.clientY);
      const at = c?.offsetNode === input ? c.offset : input.value.length;
      input.setSelectionRange(at, at);
    };
    let presses = 0;
    input.onmousedown = (ev) => {
      if (ev.button !== 0) return;                        // a right press is for the menu, a middle one for pasting
      const opening = !presses && ev.detail === 2 && from && performance.now() - from.t < 500
        && Math.hypot(ev.clientX - from.x, ev.clientY - from.y) < 6;
      presses = opening ? 0 : ev.detail > 1 && presses ? presses + 1 : 1;
      if (ev.detail > 1) ev.preventDefault();                 // no word the browser would pick
      if (presses === 2) input.select();
      else if (presses === 1 && ev.detail > 1) caret(ev);      // the browser counted the opening press too: a plain click
    };
    this.textInput = input;
    this.layText = fit;
    this.textMark = mark;
    this.editing = index;
    this.paper.append(input);
    fit();
    this.draw();
    input.focus({ preventScroll: true });
    caret(press);                // opened to change, not to type over
  }

  // Scaled by r, the box's border and background are a frame behind it, at screen size (a border under
  // 1 px is drawn as 1 px, then scaled). At no scale they are its own. Returns the frame, or null.
  frameText(input, r) {
    if (Math.abs(r - 1) < 1e-9) {
      this.textFrame?.remove();
      this.textFrame = null;
      Object.assign(input.style, { border: '', margin: '', background: '', transform: '', transformOrigin: '' });
      return null;
    }
    Object.assign(input.style, { border: '0', margin: '0', background: 'transparent', transform: `scale(${r})`, transformOrigin: '0 0' });
    if (!this.textFrame) {
      this.textFrame = el('div', { ariaHidden: 'true' });
      Object.assign(this.textFrame.style, { position: 'absolute', border: '1px dashed var(--accent)',
        background: 'rgba(255,255,255,.85)', boxSizing: 'content-box', pointerEvents: 'none' });
      this.paper.insertBefore(this.textFrame, input.parentNode === this.paper ? input : null);
    }
    return this.textFrame;
  }

  // Keeps the typed words (drop: throws them away, and ⌘Z brings them back). Empty words remove the text.
  commitText(drop = false) {
    const input = this.textInput;
    if (!input) return;
    this.textInput = this.layText = null;
    const text = clean(input.value).trim(), i = this.editing;
    this.editing = null;
    input.remove();
    this.textFrame?.remove();
    this.textFrame = null;
    this.stage.scrollLeft = this.stage.scrollTop = 0;     // slid to follow the caret past the edge: back
    if (text !== this.textMark.text && (text || !drop)) {           // its new breaks come with new words only
      this.remember();
      const m = { ...this.textMark, text }, was = this.marks;
      if (i == null) { if (text) this.marks = [...this.marks, m]; }
      else this.marks = text ? this.marks.map((x, j) => (j === i ? m : x)) : this.marks.filter((_, j) => j !== i);
      if (drop) { this.remember(); this.marks = was; }
    }
    this.draw();
    this.root.focus({ preventScroll: true });
  }

  // ----- drawing -----
  draw() {
    if (!this.W) return;
    this.checkLock();
    const k = this.k;
    let s = this.marks.map((m, i) => (i === this.editing ? '' : markSvg(m))).join('');
    if (this.live && this.live.type !== 'crop') s += markSvg(this.live);
    const live = this.live?.type === 'crop';
    const c = live ? tidy({ x1: this.live.from[0], y1: this.live.from[1], x2: this.live.to[0], y2: this.live.to[1] }) : this.crop;
    const edit = this.tool === 'crop';
    if (c) {
      // Like the Mac's own crop: outside goes dark, a thin white edge, thick white corners while Crop is
      // on, and a 3 × 3 grid while it's drawn, moved or resized. A faint dark rim keeps the white seen
      // on a white picture.
      const shade = 'rgba(0,0,0,.3)';
      s += `<path d="M0 0H${this.W}V${this.H}H0ZM${c.x} ${c.y}v${c.h}h${c.w}v${-c.h}Z" fill="rgba(20,24,28,${edit ? 0.55 : 0.45})" fill-rule="evenodd"/>`
        + `<rect x="${c.x}" y="${c.y}" width="${c.w}" height="${c.h}" fill="none" stroke="${shade}" stroke-width="${r1(3 * k)}"/>`
        + `<rect x="${c.x}" y="${c.y}" width="${c.w}" height="${c.h}" fill="none" stroke="#fff" stroke-width="${r1(1.5 * k)}"/>`;
      const d = this.drag;
      if (live || (d?.moved && (d.kind === 'crop-size' || d.kind === 'crop-move'))) {
        let g = '';
        for (const f of [1 / 3, 2 / 3]) g += `M${r1(c.x + c.w * f)} ${c.y}v${c.h}M${c.x} ${r1(c.y + c.h * f)}h${c.w}`;
        s += `<path d="${g}" fill="none" stroke="${shade}" stroke-width="${r1(2 * k)}"/><path d="${g}" fill="none" stroke="rgba(255,255,255,.85)" stroke-width="${r1(k)}"/>`;
      }
      if (edit) {
        const t = 5 * k, L = Math.min(26 * k, c.w / 2, c.h / 2);
        let g = '';
        for (const [x, y, sx, sy] of [[c.x, c.y, 1, 1], [c.x + c.w, c.y, -1, 1], [c.x, c.y + c.h, 1, -1], [c.x + c.w, c.y + c.h, -1, -1]]) {
          const x0 = x - sx * t / 2, y0 = y - sy * t / 2;     // the corner's inner edge on the crop's edge
          g += `M${r1(x0 + sx * (L + t / 2))} ${r1(y0)}L${r1(x0)} ${r1(y0)}L${r1(x0)} ${r1(y0 + sy * (L + t / 2))}`;
        }
        s += `<path d="${g}" fill="none" stroke="${shade}" stroke-width="${r1(t + 2 * k)}"/><path d="${g}" fill="none" stroke="#fff" stroke-width="${r1(t)}"/>`;
      }
    }
    if (this.sel != null) {
      const m = this.marks[this.sel];
      if (m.type !== 'line' && m.type !== 'arrow') {
        const b = bbox(m), pad = 4 * k;
        s += `<rect x="${r1(b.x - pad)}" y="${r1(b.y - pad)}" width="${r1(b.w + 2 * pad)}" height="${r1(b.h + 2 * pad)}" fill="none" stroke="${ACCENT}" stroke-width="${r1(k)}" stroke-dasharray="${r1(4 * k)} ${r1(3 * k)}"/>`;
      }
      s += this.handlesSvg(handles(m));
    }
    this.svg.innerHTML = s;
  }

  handlesSvg(list) {
    const k = this.k, h = 8 * k;
    return list.map((p) => `<rect x="${r1(p.x - h / 2)}" y="${r1(p.y - h / 2)}" width="${r1(h)}" height="${r1(h)}" fill="#fff" stroke="${ACCENT}" stroke-width="${r1(1.5 * k)}"/>`).join('');
  }

  // ----- saving -----
  async save() {
    if (this.saving || this.saveButton.disabled) return;
    this.saving = true;                   // first thing, so a double click saves one note
    this.paintSave();
    this.unglow();                        // so the glow's timer can't wipe what the save says
    this.msg.className = 'amsg';
    this.msg.textContent = 'Saving…';
    const mine = this.session;            // a comment closed and opened again meanwhile is another one
    try {
      const state = this.capture();       // the camera and the parts at Save, before anything waits
      const made = this.result();
      const copied = this.copy(made);     // starts in the click; the note doesn't wait for it
      const r = await made;
      r.copied = copied;
      await this.onSave(r, state);
      if (mine === this.session) this.close();
    } catch (e) {
      if (mine !== this.session) return;
      this.msg.className = 'amsg bad';
      this.msg.textContent = `Not saved: ${e.message}`;
      this.saving = false;
      this.paintSave();
    }
  }

  // Save is off while a note is being saved, and when there is no picture to save.
  paintSave() {
    const why = this.saving ? 'Saving…' : this.off();
    this.saveButton.disabled = !!why;
    this.saveButton.title = why || SAVE_TITLE;
  }

  // The picture goes on the clipboard too, to paste anywhere. The copy starts inside the Save click (or
  // the ⌘C press), with the picture still being made, since browsers let a page write the clipboard
  // only right after a click or a key. Resolves true or false, and never waits more than 3 s.
  copy(made) {
    try {
      if (!navigator.clipboard?.write || typeof ClipboardItem === 'undefined') return Promise.resolve(false);
      const blob = made.then((r) => fetch(r.png)).then((res) => res.blob());
      const done = navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })]).then(() => true, () => false);
      return Promise.race([done, new Promise((ok) => setTimeout(ok, 3000, false))]);
    } catch {
      return Promise.resolve(false);
    }
  }

  // ⌘C with no text picked: the picture with all its marks, as Save makes it.
  async copyPicture() {
    const off = this.off();
    if (off) { this.sayCopy(off, true); return; }
    let made;
    try { made = this.picture().drawn.then((out) => ({ png: out.toDataURL('image/png') })); } catch (e) { made = Promise.reject(e); }
    const ok = await this.copy(made), drawn = ok || await made.then(() => true, () => false);
    this.sayCopy(ok ? 'Copied the picture with its marks.'
      : drawn ? `The picture wasn\u2019t copied. ${NO_CLIPBOARD}` : 'The picture wasn\u2019t copied, because it couldn\u2019t be made.', !ok);
  }

  // ⌘C with a text picked: its words.
  async copyWords(text) {
    let ok = false;
    try { await navigator.clipboard.writeText(text); ok = true; } catch { /* said below */ }
    this.sayCopy(ok ? 'Copied the text.' : `The text wasn\u2019t copied. ${NO_CLIPBOARD}`, !ok);
  }

  sayCopy(words, bad) {
    if (!this.isOpen || this.saving) return;                   // closed, or saving: the bar says that
    if (this.msg.textContent && !/\b(said|lock)\b/.test(this.msg.className)) return;   // a failed save's reason stays
    this.say(words, bad);
  }

  // The picture as Save makes it: the view with the cube and the scale, cropped, and the marks over it,
  // without the pick's frame and handles. A text typed zoomed in has small letters: the picture is then
  // f times as large, so they can be read. The canvas is made at once; drawn resolves to it once the
  // marks are on it.
  picture() {
    const c = this.crop ?? { x: 0, y: 0, w: this.W, h: this.H };
    const least = Math.min(...this.marks.filter((m) => m.type === 'text' && meets(bbox(m), c)).map((m) => m.size));     // of the texts in it; none: Infinity
    const f = clamp(READ / least, 1, Math.max(1, SAVE_SIDE / Math.max(this.W, this.H))), w = Math.round(c.w * f), h = Math.round(c.h * f);
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${c.x} ${c.y} ${c.w} ${c.h}" width="${w}" height="${h}">${this.marks.map(markSvg).join('')}</svg>`;

    // The whole picture first, with the cube and the scale on it, then the crop out of it.
    const full = document.createElement('canvas');
    full.width = this.W; full.height = this.H;
    const all = full.getContext('2d');
    all.drawImage(this.img, 0, 0, this.W, this.H);
    this.decorate(all);
    const out = document.createElement('canvas');
    out.width = w; out.height = h;
    const g = out.getContext('2d');
    if (f > 1) { g.imageSmoothingQuality = 'high'; g.drawImage(full, c.x, c.y, c.w, c.h, 0, 0, w, h); } else g.drawImage(full, -c.x, -c.y);
    const marks = new Image();
    marks.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
    const drawn = marks.decode().then(() => { g.drawImage(marks, 0, 0, w, h); return out; });
    return { c, f, w, h, svg, drawn };
  }

  // The picture with its marks, cropped, plus the marks as SVG and as a list.
  async result() {
    this.commitText();
    const { c, f, w, h, svg, drawn } = this.picture();
    // The list before the wait, so it is of the marks and the parts as they were at Save.
    const inCrop = ([x, y]) => x >= c.x && x <= c.x + c.w && y >= c.y && y <= c.y + c.h;
    const px = (v) => Math.round(v * f);              // the note's px are the saved picture's
    const rel = (p) => [px(p[0] - c.x), px(p[1] - c.y)];
    const list = [];
    // The part seen at each pixel, for the marks' parts.
    // A map that fails leaves the marks' parts out; the note saves anyway.
    let map = null;
    if (this.partMap && this.marks.some((m) => m.type !== 'text')) {
      try { map = this.partMap(this.W, this.H); } catch (e) { console.warn('no part map:', e); }
    }
    // The marks the note keeps: one wholly cropped away is left out, as the person chose not to send it.
    const kept = this.marks.filter((m) => meets(bbox(m), c));
    // The other kept marks each one meets, by their place in the note's list.
    let links = [];
    try { links = markLinks(kept); } catch (e) { console.warn('no links between marks:', e); }
    const ref = (i) => {
      if (i === null) return null;
      const r = { index: i, type: kept[i].type };
      if (kept[i].type === 'text') r.text = kept[i].text;
      return r;
    };
    kept.forEach((m, n) => {
      const a = anchor(m);
      const item = { type: m.type, color: m.color, px: rel(a) };
      if (!inCrop(a)) item.clipped = true;   // part of it shows in the picture, its anchor doesn't
      if (m.type === 'text') item.text = m.text;
      if (m.from) { item.from = rel(m.from); item.to = rel(m.to); }
      if (m.type === 'box' || m.type === 'ellipse' || m.type === 'pen') {
        const b = bbox(m);
        item.box = [...rel([b.x, b.y]), px(b.w), px(b.h)];
      }
      item.on = this.locate(a[0], a[1]);
      let parts = null;
      try { parts = map && markParts(m, map); } catch (e) { console.warn('no parts for a mark:', e); }
      if (parts) item.parts = parts;
      const l = links[n];
      if (l) item.marks = Object.fromEntries(Object.entries(l).map(([key, v]) => [key, Array.isArray(v) ? v.map(ref) : ref(v)]));
      list.push(item);
    });

    const out = await drawn;
    return {
      png: out.toDataURL('image/png'), svg,
      crop: this.crop ? { x: px(c.x), y: px(c.y), width: w, height: h, full_width: px(this.W), full_height: px(this.H) } : null,
      width: w, height: h, scale: f, marks: list,
    };
  }
}
