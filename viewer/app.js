// The page: puts the view, the parts tree, the cube, the 3D mouse and the notes together, and keeps
// the parts in step with the project on disk.
import * as THREE from 'three';
import { View3D, niceStep } from './view3d.js';
import { Parts } from './parts.js';
import { Cube } from './cube.js';
import { Annotate, commentTool } from './annotate.js';
import { MEASURE_LOCKED, NO_ANSWER, SECTION_LOCKED, SERVER_OLD, VALUES_LOCKED, VIEW_LOCKED, httpWhy, humanNames } from './words.js';
import { TOAST_FOR, postNote, saved } from './post-note.js';
import { KEYS, MAC, isKey, keyName, fillTips } from './keys.js';
import { openMenu, menuOpen } from './menu.js';
import { startSpaceMouse } from './spacemouse.js';
import { Customize } from './customize.js';
import { Measure } from './measure.js';
import { Move } from './move.js';
import { Section } from './section.js';
import { SectionBar } from './section-bar.js';
import { startUnseen } from './unseen.js';
import { pages } from './pages.js';

const $ = (id) => document.getElementById(id);
const POLL = 2000;                 // ms between looks at the project
const MAX_PICTURE = 1600;          // px on the picture's long side

const view = new View3D($('stage'));
let sectionBar = null;
const parts = new Parts(view, $('parts'), { changed: () => { fitOnce(); scrollList(); if (sectionBar) { section.recount(); sectionBar.show(); } }, toast });
const cube = new Cube($('cube'), view);
const notes = new Annotate($('annotate'), $('layer'), {
  save: saveNote,
  capture: noteState,
  nav: { grab: (e, move) => view.grab(e, move), drag: (e) => view.drag(e), letGo: () => view.letGo(), wheel: (e) => view.wheel(e) },
  lock: lockView,
  closed: closeComments,
  decorate: (g) => {     // the saved picture gets the cube and the scale; the screen has its own
    const k = notes.W / view.width;      // picture px per screen px, as when the picture was taken
    cube.frame(true);
    const [x, y, w, h] = view.locked ? cubeAt : cubeOnView();    // where it was when the picture was taken
    g.drawImage($('cube'), x * k, y * k, w * k, h * k);
    paintScaleBar(g, k);
  },
});
const nav = startSpaceMouse(view, $('mouse-dot'), $('mouse-pop'));
// The values change while commenting too, until the first mark locks the view: then the parts
// under the marks must stay as they are.
const custom = new Customize($('cz'), $('t-custom'), { sceneNow: () => readScene(true), toast, commenting: () => view.locked,
  pose: (values) => { parts.pose(values); modelChanged(); } });
const measure = new Measure(view, parts, { button: $('t-measure'), panel: $('measure'), layer: $('measure-layer') });
measure.onToggle = (on) => { custom.setDocked(on); if (on) { move.end(false); move.hover(null); if (section.asking) tipAt ??= mouseAt; } };
// Moving parts by dragging them (README § What the person can do, Move parts): always, except while
// measuring, when a drag turns the view so the picks stay, commenting, or while the mouse has Section
// view's plane.
const move = new Move(view, parts, {
  drive: (name, v, end, exact) => custom.slide(name, v, end, exact),
  about: (name) => custom.rows.get(name)?.p,
  tip: (text, x, y) => {
    if (text == null) { hideTip(); return; }
    tip.hidden = false;
    tip.textContent = text;
    placeTip(x, y);
  },
  free: () => !measure.on && !section.holds && !section.asking,
});
measure.onGrow = () => custom.fitMeasure();
fillTips();
// Section view: a plane that cuts the model open (README § Section view).
const section = new Section(view, parts, { toast, changed: modelChanged, write: () => keep(true), busy: () => notes.isOpen });
section.onAsk = (on) => { move.hover(null); parts.light(null); if (measure.on && !on) hideTip(); else tipAt ??= mouseAt; };          // the pointer over a part changes
measure.still = () => section.asking;      // a click answers Section view then, and picks nothing
parts.onRow = (leaves) => section.through(leaves);
sectionBar = new SectionBar(section, view, { dock: (on) => custom.setSection(on),
  turned: () => { measure.paint(); hideTip(); }, blocked: () => notes.nudge(false, null, SECTION_LOCKED) });      // the picked faces are cut with their parts
// Measure alone floats over the model on a wide window: it ends above the view cube.
new ResizeObserver(() => document.documentElement.style.setProperty('--cube', `${$('cubebox').offsetHeight}px`)).observe($('cubebox'));
window.viewer = { view, parts, cube, notes, nav, custom, measure, move, section };     // for the browser tests and for looking around in the console

const ISO = new THREE.Vector3(1, -1, 1);     // from the front, the right and above
// OpenSCAD's view keys (Z up, the front seen from -Y): ⌘4 top … ⌘9 back.
const VIEWS = { top: [0, 0, 1], bottom: [0, 0, -1], left: [-1, 0, 0], right: [1, 0, 0], front: [0, -1, 0], back: [0, 1, 0] };
$('cube').title = `Click a face, an edge or a corner to look from there. Keys: ${
  Object.keys(VIEWS).map((v) => `${v} ${keyName(KEYS[v])}`).join(', ')}`;
$('zup').onchange = (e) => {
  if (view.locked) { e.target.checked = view.keepZUp; view.onBlocked(); return; }   // it would turn the view
  view.keepZUp = e.target.checked;
};
$('fit').onclick = () => view.fit();
// Double-click a part to fill the view with it. A click then a drag isn't one: the drag turned the view.
let downAt = [0, 0], answers = [false, false];      // whether the last click, and the one before, chose the part to look inside
view.canvas.addEventListener('pointerdown', (e) => { downAt = [e.clientX, e.clientY]; });
view.canvas.addEventListener('dblclick', (e) => {
  if (answers[1]) return;          // its first click chose the part to look inside
  if (measure.on) return;          // measuring, a double-click is two picks (D15)
  if (Math.hypot(e.clientX - downAt[0], e.clientY - downAt[1]) > 4) return;
  const r = view.canvas.getBoundingClientRect();
  const h = view.hit(e.clientX - r.left, e.clientY - r.top);
  if (h) view.fitTo([h.leaf.obj]);
});
$('iso').onclick = () => view.setLook(ISO);
// Measure picks, and Section view gets the part to look inside, on a plain left click: never 4 px from the press before the release, no modifier key.
let measureAt = null;
view.canvas.addEventListener('pointerdown', (e) => {
  measureAt = e.button === 0 && !e.shiftKey && !e.ctrlKey && !e.altKey && !e.metaKey ? { x: e.clientX, y: e.clientY } : null;
});
view.canvas.addEventListener('pointermove', (e) => {      // gone that far, it's a drag, wherever it ends
  const far = (at) => at && Math.hypot(e.clientX - at.x, e.clientY - at.y) >= 4;
  if (far(measureAt)) measureAt = null;
  if (far(menuAt)) menuAt = null;
});
view.canvas.addEventListener('pointerup', (e) => {
  const at = measureAt;
  measureAt = null;
  if (e.button === 0) answers = [false, answers[0]];
  if (e.button !== 0 || !at || Math.hypot(e.clientX - at.x, e.clientY - at.y) >= 4) return;
  const r = view.canvas.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
  if (section.asking) {
    const h = view.hit(x, y) ?? view.hit(x, y, true);      // a see-through part, when there's no other
    if (h && section.through([h.leaf], h.point)) answers[0] = true;
  } else if (measure.on && !measure.paused) measure.pickAt(x, y);
});
// Right-click a part for Isolate, as in Fusion (R22), and Hide: a press that never goes 4 px before the
// release, so a right-drag still moves the view. On a Mac a Ctrl-click is a right-click. See-through parts count.
let menuAt = null, touched = false;
view.canvas.addEventListener('pointerdown', (e) => {
  touched = e.pointerType !== 'mouse' && e.button === 0;
  menuAt = e.button === 2 || (MAC && e.button === 0 && e.ctrlKey) ? { x: e.clientX, y: e.clientY } : null;
});
view.canvas.addEventListener('pointerup', (e) => {
  const at = menuAt;
  menuAt = null;
  if (at && Math.hypot(e.clientX - at.x, e.clientY - at.y) < 4) openViewMenu(e);
});
// A long press by touch or pen, in the browsers that send one.
view.canvas.addEventListener('contextmenu', (e) => {
  if (!touched) return;
  touched = false;
  move.end(true);
  view.letGo();
  openViewMenu(e);
});
function openViewMenu(e) {
  if (document.body.classList.contains('commenting')) return;
  const r = view.canvas.getBoundingClientRect();
  const h = view.hit(e.clientX - r.left, e.clientY - r.top, true);
  hideTip();
  move.hover(null);
  openMenu(e.clientX, e.clientY, parts.viewMenu(h?.leaf ?? null));
}
// The tooltips have no place while measuring: the panel says what's under the pointer (D16).
$('t-measure').addEventListener('click', () => { if (measure.on) hideTip(); });
// The parts list ends above the tool bar and the scale, whatever their height.
new ResizeObserver(() => document.documentElement.style.setProperty('--corner', `${$('corner').offsetHeight}px`)).observe($('corner'));
// The Comment tool turns commenting on and off (D33).
const showComment = commentTool($('t-comment'), notes, () => notes.isOpen, () => openComments());
$('fold-all').onclick = () => foldList($('parts').hidden);
function foldList(open) {
  $('parts').hidden = !open;
  $('fold-all').textContent = open ? '▾' : '▸';
  $('fold-all').title = open ? 'Fold the list' : 'Open the list';
}
// The view keys, OpenSCAD's (README § Keys). Each does what its button does, so a view locked by a
// comment's marks says so as it does for the button. Not while typing (⇧⌘V pastes there); a ticked
// checkbox keeps the focus, and the keys still work then. Once a comment locks the view, the
// comment tool takes Fit for its picture.
addEventListener('keydown', (e) => {
  if (e.target.closest('textarea, select, [contenteditable], input:not([type=checkbox]):not([type=range])')) return;
  if (document.getElementById('ask')?.open || document.querySelector('dialog[open]')) return;
  // S turns Section view on and off, while commenting too, until the first mark.
  if (isKey(e, KEYS.section)) {
    e.preventDefault();
    if (e.repeat) return;
    if (view.locked) notes.nudge(false, null, SECTION_LOCKED); else section.toggle();
    return;
  }
  // D (OpenSCAD's Measure Distance) turns Measure on and off; Esc clears the picks, then turns it
  // off. Never while commenting: the comment tool has its own Esc, and one Esc does one thing.
  // Nor while the Customizer renders or stops: its Esc stops the render.
  if (!e.defaultPrevented && !document.body.classList.contains('commenting')) {
    // Esc lets go of the rows picked to isolate together, before anything else, if one is in sight.
    // Not while the Customizer renders: its Esc stops the render.
    if (isKey(e, KEYS.stop) && [...document.querySelectorAll('#parts .row.picked')].some((r) => r.offsetParent)
        && !['rendering', 'busy', 'stopping'].includes(custom.status?.state)) { e.preventDefault(); parts.unpick(); return; }
    if (isKey(e, KEYS.stop) && section.asking && !['rendering', 'busy', 'stopping'].includes(custom.status?.state)) { e.preventDefault(); section.off(); return; }
    if (isKey(e, KEYS.measure) && !e.repeat) { e.preventDefault(); measure.setOn(!measure.on); if (measure.on && !section.asking) hideTip(); return; }
    if (isKey(e, KEYS.stop) && measure.on && !['rendering', 'busy', 'stopping'].includes(custom.status?.state)) {
      e.preventDefault();
      if (measure.state().picks.length) measure.clear(); else measure.setOn(false);
      return;
    }
  }
  let go = null;
  if (isKey(e, KEYS.fit)) go = notes.isOpen && view.locked ? null : () => view.fit();
  else if (isKey(e, KEYS.iso)) go = () => view.setLook(ISO);
  else for (const [v, d] of Object.entries(VIEWS)) if (isKey(e, KEYS[v])) go = () => view.setLook(new THREE.Vector3(...d));
  if (!go) return;
  e.preventDefault();         // ⌘0 would reset the page zoom, ⌘4… switch tabs
  go();
});

const round = (v, d = 1) => Math.round(v * 10 ** d) / 10 ** d;
// A length in mm, said in mm, m or km, whichever reads shortest.
const length = (v) => {
  const [n, unit] = v >= 1e6 ? [v / 1e6, 'km'] : v >= 1000 ? [v / 1000, 'm'] : [v, 'mm'];
  return `${n >= 100 ? Math.round(n) : +n.toPrecision(3)} ${unit}`;
};
const vec = (v, d = 2) => v.toArray().map((x) => round(x, d));

// ----- the project on disk -----
// The page asks for the parts every 2 s and takes a change once it reads the same twice, so a file
// still being written doesn't get loaded half done. No reloads once a mark locks the view: the marks
// go on these parts (hiding and showing them still works). Before the first mark the picture is the
// live view, so new parts are fine.
// params aren't shown: they go into each note, so the agent knows which values the picture shows.
let title = '', params = {}, applied = null, pending = null, fitted = false;
let shownValues = null;   // the Customizer values the scene on screen was built with; null: the saved parts

async function poll() {
  await readScene(false);
  setTimeout(poll, POLL);
}

// now: take the scene at once, not on the second look that reads the same. The Customizer asks for
// this when its preview is done: its files are whole before the scene lists them.
async function readScene(now) {
  if (view.locked) return;
  try {
    const asked = performance.now();
    const r = await fetch('scene.json', { cache: 'no-store' });
    const text = await r.text();
    // The kit's viewer changed under a running server (serve.py's server_old): its agent has a note.
    const old = r.headers.get('X-Server-Old') ? SERVER_OLD : '';
    if (view.locked) { /* a mark came meanwhile: take it next time */ }
    else if (!r.ok) {
      let why = httpWhy(r.status);
      try { why = JSON.parse(text).error ?? why; } catch { /* not JSON: the status says enough */ }
      banner(`Can't load the project: ${why}. Showing the last version.${old && ` ${old}`}`);
    } else {
      banner(old);
      if (text === applied) { pending = null; parts.colors.settle(asked); }
      else if (now || applied === null || text === pending) { apply(text); parts.colors.settle(asked); }
      else pending = text;
    }
  } catch {
    banner('The viewer stopped. Ask your agent to restart it; this tab picks up where it left off.');
  }
}

function apply(text) {
  const data = JSON.parse(text);
  applied = text;
  pending = null;
  title = data.title;
  const said = humanNames([title])[0];
  params = data.params ?? {};
  shownValues = data.preview ? data.customizer_values ?? null : null;
  pages.title(`${said} · viewer`);
  // The agent's latest version doesn't render (serve.py's behind, D7): the parts are the last that did.
  const b = data.behind;
  $('title').replaceChildren(said, data.preview ? Object.assign(document.createElement('span'), {
    className: 'preview-tag', textContent: 'preview',
    title: 'The view shows customized unsaved parameters' }) : '', b ? Object.assign(document.createElement('span'), {
    className: 'preview-tag older', textContent: 'older',
    title: `The latest version failed at ${b.at.slice(11, 16)}, so this is the version from ${b.shown.slice(11, 16)}. Why: ${b.why}` }) : '');
  $('title').title = said;
  // The project viewer: a part made from scratch has the design page beside its model, not research.
  const side = document.querySelector('#panel .seg a:not(.on)');
  if (side) side.setAttribute('href', data.design ? '/design' : '/research');
  parts.apply(data);
  section.recount();               // a part may have left the list
  custom.joints(parts.table);      // the moving parts at the panel's values
  move.tableChanged();
  modelChanged();
  if (!recalled) recallLate();
}

// The values the saved parts were built with. A design with nothing to customize still has its drivers'.
function builtValues() {
  const drivers = Object.entries(parts.table?.drivers ?? {}).map(([k, d]) => [k, d?.value]);
  return { ...Object.fromEntries(drivers), ...custom.status?.baseline };
}

// The Customizer values of the scene the picture shows: the preview's, with the drivers at the values
// the parts are posed at (a driver moves the parts without a build); null: the saved parts at the file's pose.
function sceneValues() {
  const base = builtValues();
  const posed = Object.fromEntries(Object.keys(parts.table?.drivers ?? {})
    .filter((k) => Number.isFinite(parts.values[k])).map((k) => [k, parts.values[k]]));
  if (shownValues) return { ...shownValues, ...posed };
  if (Object.entries(posed).every(([k, v]) => v === base[k])) return null;
  return { ...base, ...posed };
}

// The values in the picture that aren't the ones the design was built with: what the person changed.
function changedValues() {
  const values = sceneValues();
  if (!values || (shownValues && !custom.status?.baseline)) return null;
  const base = builtValues();
  return Object.fromEntries(Object.entries(values).filter(([k, v]) => JSON.stringify(v) !== JSON.stringify(base[k])));
}

// Fits the view to the parts once, when the first ones have loaded.
function fitOnce() {
  // Not while a row is hovered: the parts in the view may be a hidden one shown by the hover.
  if (fitted === true || parts.hotSet || view.bounds.isEmpty() || [...parts.leaves.values()].some((l) => l.loading)) return;
  // A camera kept from before a reload stays, unless the parts have moved out of it since.
  if (fitted !== 'kept' || !inView(view.visibleBox())) view.fit(false);
  fitted = true;
}

// Whether a box shows at least in part, with the camera as it is.
function inView(box) {
  const c = box.getCenter(new THREE.Vector3()).sub(view.target), r = box.getSize(new THREE.Vector3()).length() / 2;
  const right = view.axis(0), up = view.up();
  return Math.abs(c.dot(right)) < view.half * (view.width / view.height) + r && Math.abs(c.dot(up)) < view.half + r;
}

function banner(text) {
  $('banner').textContent = text;
  $('banner').hidden = !text;
}

function toast(text) {
  const t = $('toast');
  t.textContent = text;
  t.hidden = false;
  clearTimeout(t.timer);
  pages.whenShown(() => { clearTimeout(t.timer); t.timer = setTimeout(() => { t.hidden = true; }, TOAST_FOR); });
}

// ----- the scale bar -----
function scale() {
  const k = view.mmPerPx();
  const len = niceStep(80 * k);
  return { len, px: len / k, grid: view.grid?.visible ? ` · grid ${length(view.gridStep)}` : '' };
}

let shownScale = '';
function drawScaleBar() {
  const s = scale();
  const key = `${s.len}|${s.px.toFixed(1)}|${s.grid}`;
  if (key === shownScale) return;
  shownScale = key;
  $('bar').style.width = `${s.px}px`;
  $('bar-len').replaceChildren(length(s.len), Object.assign(document.createElement('span'), { textContent: s.grid }));
}

// The same bar, painted into a picture (k = picture px per screen px).
function paintScaleBar(g, k) {
  const s = scale(), x = 16 * k, y = g.canvas.height - 16 * k;
  const text = length(s.len) + s.grid;
  g.font = `600 ${12 * k}px Helvetica, Arial, sans-serif`;
  const w = Math.max(s.px * k, g.measureText(text).width);
  g.fillStyle = 'rgba(255,255,255,.85)';
  g.fillRect(x - 6 * k, y - 30 * k, w + 12 * k, 36 * k);
  g.fillStyle = '#2b3138';
  g.fillText(text, x, y - 14 * k);
  g.fillRect(x, y - 8 * k, s.px * k, 2 * k);
  g.fillRect(x, y - 12 * k, 2 * k, 8 * k);
  g.fillRect(x + s.px * k - 2 * k, y - 12 * k, 2 * k, 8 * k);
}

// ----- the part's name under the mouse -----
const tip = $('tip');
let tipAt = null;
// Where the mouse rests on the view: what's under it is looked up again when the view moves by itself (a
// view key, Fit, the 3D mouse), the cut changes, or a key that changes what a drag does goes down or up.
let mouseAt = null, seenFrom = '';
const HELD = { Alt: 'altKey', Shift: 'shiftKey', Meta: 'metaKey', Control: 'ctrlKey' };
for (const kind of ['keydown', 'keyup']) addEventListener(kind, (e) => {
  if (mouseAt && HELD[e.key] && !e.repeat) tipAt = mouseAt = { clientX: mouseAt.clientX, clientY: mouseAt.clientY, keyed: Object.values(HELD).some((k) => e[k]) };
});
// Its rows in the parts list get a dotted underline while the tip shows.
function hideTip() { tip.hidden = true; parts.trace(null); parts.light(null); }
view.canvas.addEventListener('pointermove', (e) => {
  tipAt = mouseAt = e.buttons ? null : { clientX: e.clientX, clientY: e.clientY, keyed: Object.values(HELD).some((k) => e[k]) };
  if (!tipAt && !move.grab) { hideTip(); move.hover(null); }
});
view.canvas.addEventListener('pointerleave', () => { tipAt = mouseAt = null; if (!move.grab) hideTip(); });
function drawTip() {
  const from = `${view.drawn}|${section.on ? section.planeKey() : ''}`;
  if (from !== seenFrom && !move.grab) tipAt ??= mouseAt;
  seenFrom = from;
  if (!tipAt) return;
  const e = tipAt;
  tipAt = null;
  if (menuOpen()) { move.hover(null); return hideTip(); }  // the menu names what it's for; a tip beside it is in the way
  const r = view.canvas.getBoundingClientRect();
  const x = e.clientX - r.left, y = e.clientY - r.top;
  const h = view.hit(x, y) ?? (section.asking ? view.hit(x, y, true) : null);      // asking, a see-through part answers too
  const moving = move.hover(h, e.keyed);      // over a part to drag: the hand, and the tip names its driver
  if (h && section.asking) view.canvas.style.cursor = 'pointer';
  if (!h) return hideTip();
  parts.light(section.asking ? h.leaf : null);      // the part a click would choose
  tip.hidden = false;
  parts.trace(h.leaf.path);
  tip.textContent = moving ?? parts.called(h.leaf.path);
  placeTip(e.clientX, e.clientY);
}
const clamp = (v, a, b) => Math.min(Math.max(v, a), b);
// The tip goes below and right of the pointer, kept 8 px inside the window: on a narrow window it
// slides left rather than wrap or go off the edge, and near the bottom it goes above the pointer.
// A drag holds the pointer, so it may be outside the window; the tip stays inside.
function placeTip(x, y) {
  tip.style.left = tip.style.top = '0px';      // measured where nothing squeezes it
  const { width: w, height: h } = tip.getBoundingClientRect();
  tip.style.left = `${clamp(x + 14, 8, innerWidth - w - 8)}px`;
  tip.style.top = `${clamp(y + 14 + h <= innerHeight - 8 ? y + 14 : y - 14 - h, 8, innerHeight - h - 8)}px`;
}

// ----- comments -----
// "Add comments" puts the toolbar over the top and a layer for the marks over the view. The picture
// under the marks is the view itself, painted in each time it draws, so the view can still move
// until the first mark, and parts can be hidden or shown all along. The camera, the parts and the
// picture are taken at Save.

// Which way the view looks, in words, from the direction toward the person.
function looking(b) {
  const side = [b.y < -0.35 ? 'front' : b.y > 0.35 ? 'back' : '', b.x > 0.35 ? 'right' : b.x < -0.35 ? 'left' : ''].filter(Boolean).join('-');
  const height = b.z > 0.35 ? 'above' : b.z < -0.35 ? 'below' : '';
  return `from ${[side, height].filter(Boolean).join(', ') || 'the side'}`;
}

// The view moves down under the toolbar, keeping its scale and its place on screen: nothing jumps.
let barPx = 0;
function setBar(px) {
  if (px === barPx || view.locked) return;
  const k = view.mmPerPx();
  view.target.addScaledVector(view.up(), -((px - barPx) / 2) * k);   // the middle moves down by half the bar
  barPx = px;
  $('stage').style.top = `${px}px`;
  document.documentElement.style.setProperty('--bar', `${px}px`);
  view.resize();
  view.half = (k * view.height) / 2;
}
new ResizeObserver(() => { if (notes.isOpen) setBar($('annotate').offsetHeight); }).observe($('annotate'));

function openComments() {
  if (notes.isOpen) return;
  if (section.asking) section.off();     // the marks take the clicks now
  document.body.classList.add('commenting');
  showComment(true);
  hideTip();
  // Measure keeps its picks and marks for the picture, but picks nothing more (D13).
  measure.pause(true);
  $('t-measure').disabled = true;
  $('t-measure').title = MEASURE_LOCKED;
  move.pause(true);
  notes.open((x, y) => {
    const hit = view.hitNdc(new THREE.Vector2((x / notes.W) * 2 - 1, -(y / notes.H) * 2 + 1));
    return hit ? { part: hit.leaf.path, point: vec(hit.point) } : null;
  }, (w, h) => {
    const m = view.partMap(w, h);
    return { w, h, id: m.id, names: m.leaves.map((l) => l.path) };
  });
  setBar($('annotate').offsetHeight);
  paintPicture(true);
  custom.show();
}

function closeComments() {
  document.body.classList.remove('commenting');
  showComment(false);
  setBar(0);
  custom.resume();
  measure.pause(false);
  const b = $('t-measure');
  b.disabled = false;
  b.title = `${b.dataset.tip} (${keyName(KEYS.measure)})`;
  move.pause(false);
}

// The cube's place on the view, in screen px. Kept at the lock: a window resized later moves the
// box but not the picture.
let cubeAt = null;
function cubeOnView() {
  const at = view.canvas.getBoundingClientRect(), c = $('cube').getBoundingClientRect();
  return [c.left - at.left, c.top - at.top, c.width, c.height];
}

function lockView(locked) {
  if (locked) cubeAt = cubeOnView();
  view.locked = locked;
  view.stopLook();             // a turn from the cube stops where the first mark found it
  view.letGo();
  $('cubebox').classList.toggle('locked', locked);
  // Greyed out, each says why (his rule: anything greyed out has a hint saying why).
  for (const e of [$('cube'), $('fit'), $('iso'), $('zup').parentElement]) {
    e.dataset.title ??= e.title;
    e.title = locked ? VIEW_LOCKED : e.dataset.title;
  }
  if (!locked) { view.resize(); setBar($('annotate').offsetHeight); }    // the window may have changed meanwhile
  sectionBar.show();
  $('cz').classList.toggle('locked', locked);
  if (locked) custom.show(); else custom.resume();     // values held back by the marks go out now
}
view.onBlocked = (steady) => notes.nudge(steady);
// A press anywhere in the greyed view box says why it's grey, right where it landed. (The 3D mouse
// dot still works.) The cube, Fit, ISO and Keep Z up glow through onBlocked too; once is enough.
$('cubebox').addEventListener('pointerdown', (e) => {
  if (view.locked && !e.target.closest('#mouse')) notes.nudge(false, { x: e.clientX, y: e.clientY });
}, true);
// The same for the Customizer's values: they're grey once a mark is down, and a press on them says
// why: Discard and Save in its head too. The Customize tool still opens and closes the panel.
$('cz').addEventListener('pointerdown', (e) => {
  if (view.locked && e.target.closest('#cz-set, #cz-head .exit'))
    notes.nudge(false, { x: e.clientX, y: e.clientY }, VALUES_LOCKED);
}, true);

// And for Section view: its tool and its bar.
for (const id of ['t-section', 'secbar']) $(id).addEventListener('pointerdown', (e) => {
  if (view.locked) notes.nudge(false, { x: e.clientX, y: e.clientY }, SECTION_LOCKED);
}, true);

// The picture's pixels per screen px: sharp, but at most MAX_PICTURE on its long side.
const pictureScale = () => Math.min(devicePixelRatio, MAX_PICTURE / Math.max(view.width, view.height));

// Paints the view into the picture under the marks, at the screen's own pixels. Runs right after
// the view draws: a WebGL canvas can be copied only in the task it was drawn in.
function paintPicture(force = false) {
  if (force) view.frame(performance.now(), true);
  cube.frame();
  if (!view.locked) {
    const k = pictureScale();
    notes.setSize(Math.round(view.width * k), Math.round(view.height * k));
  }
  const img = notes.img, src = view.canvas;
  if (img.width !== src.width || img.height !== src.height) { img.width = src.width; img.height = src.height; }
  const g = img.getContext('2d');
  g.drawImage(src, 0, 0);
  if (measure.on) measure.draw(g, src.width / src.clientWidth);     // the marks go in the picture too
}

// The camera and the parts as they are when Save is clicked, before the picture is made.
function noteState() {
  return {
    time: new Date().toISOString(),
    mm_per_px: round(view.mmPerPx() / (notes.W / view.width), 5),
    camera: {
      looking: looking(view.back()),
      position: vec(view.camera.position), target: vec(view.target), up: vec(view.up(), 3),
      view_height_mm: round(2 * view.half, 2),
    },
    parts: parts.states(),
    title, params, values: sceneValues(), changed: changedValues(),
    geometry: parts.versions(),
    measure: measure.state().picks.length ? measure.state() : undefined,
    section: section.note(),
  };
}

async function saveNote(r, s) {
  await postNote({
    time: s.time,
    title: s.title,
    image: { width: r.width, height: r.height, mm_per_px: round(s.mm_per_px / r.scale, 5) },
    crop: r.crop,
    camera: s.camera,
    parts: s.parts,
    params: s.params,
    customizer_values: s.values,
    customizer_changed: s.changed,
    geometry: s.geometry,
    marks: r.marks,
    measure: s.measure,
    section: s.section,
    png: r.png,
    svg: r.svg,
  });
  r.copied.then((copied) => toast(saved(copied)));      // the comment closes now: a reload can't bring a sent one back
}

// The camera as a string, to tell when the free view moved while commenting.
let lastCamera = '';
function cameraMoved() {
  const c = [...view.camera.position.toArray(), ...view.camera.quaternion.toArray(), view.half].map((x) => x.toFixed(4)).join();
  if (c !== lastCamera && lastCamera && !view.locked) notes.viewMoved();
  lastCamera = c;
}

// New parts or values under an open comment with no marks: the marks undo would bring back belong to the model before.
function modelChanged() { if (notes.isOpen && !view.locked) notes.viewMoved(); }

// ----- each frame -----
function tick(now) {
  const drew = view.frame(now);
  measure.frame(drew);
  if (notes.isOpen) { if (drew) { paintPicture(); cameraMoved(); } } else cube.frame();
  drawScaleBar();
  move.frame();
  if (!notes.isOpen && (!measure.on || section.asking)) drawTip();
  requestAnimationFrame(tick);
}

// ----- what the page remembers -----
// A reload, or the viewer opened again, picks up where the page was: the parts list and each part,
// the camera and Keep Z up, Measure and its picks, Section view and its plane, commenting with its marks not saved yet, and the
// Customizer's values not sent yet. Kept in the browser, one entry per project (the server's key for
// its folder), written once something changed. The Customizer keeps its panel's size and folds
// itself, and Measure its Precision and Advanced.
const MEMORY = 1;                  // the entry's version: another one is ignored
const KEEP_EVERY = 500;            // ms between looks for a change
let memoryKey = null, kept = null, keptText = '', recalled = false, recalling = false, askedKey = 0;

// The entry's name, from the server's key for the project's folder.
async function askKey() {
  askedKey = Date.now();
  const { project } = await (await fetch('alive', { cache: 'no-store' })).json();
  if (typeof project === 'string' && /^[0-9a-f]{1,40}$/.test(project)) memoryKey = `view:${project}`;
}

// The entry, read before the first parts come.
async function recall() {
  try {
    await askKey();
    const m = memoryKey && JSON.parse(localStorage.getItem(memoryKey));
    kept = m?.v === MEMORY ? m : null;
  } catch { kept = null; }       // no key, no storage or a broken entry: the page starts fresh
  if (!kept) return;
  parts.recall(kept.parts);
  if (kept.listOpen === false) foldList(false);
  const c = kept.camera, nums = (a, n) => Array.isArray(a) && a.length === n && a.every(Number.isFinite);
  if (c && nums(c.target, 3) && nums(c.quaternion, 4) && Number.isFinite(c.half) && c.half > 0) {
    view.target.fromArray(c.target);
    view.camera.quaternion.fromArray(c.quaternion).normalize();
    view.half = c.half;
    view.stopLook();
    view.dirty = true;
    fitted = 'kept';               // the view stays where it was, unless the parts are out of it (fitOnce)
  } else kept.notes &&= { ...kept.notes, marks: [], crop: null };   // marks need their camera
  if (typeof kept.zup === 'boolean') $('zup').checked = view.keepZUp = kept.zup;
  measure.recall(kept.measure);
  section.recall(kept.section);
  if (kept.custom) custom.recall(kept.custom);
}

// Once the first parts are in the list: its scroll, and commenting with its marks. Writing starts
// only now, so a page still loading never overwrites the entry with an empty list.
function recallLate() {
  if (recalling) return;
  if (!kept) { recalled = true; return; }
  scrollWanted = Number(kept.scroll) || null;
  scrollList();
  const n = kept.notes;
  kept = null;
  if (!n || typeof n !== 'object') { recalled = true; return; }
  openComments();
  // The marks lock the view once the comment bar has its height (setBar waits for no lock).
  recalling = true;
  requestAnimationFrame(() => requestAnimationFrame(() => {
    try {
      setBar($('annotate').offsetHeight);
      // The picture as it was under the marks: its middle and its height in mm, so the marks land
      // on the same spots of the model in a window of another size.
      const p = n.view, nums = (a, k) => Array.isArray(a) && a.length === k && a.every(Number.isFinite);
      if (p && nums(p.target, 3) && Number.isFinite(p.half) && p.half > 0 && !view.locked) {
        view.target.fromArray(p.target);
        view.half = p.half;
        view.dirty = true;
      }
      section.settle();
      if (notes.isOpen) { paintPicture(true); notes.recall(n); }
    } finally { recalled = true; }
  }));
}

// The list's scroll comes back once the list is that long: a STEP file's rows come when it's read.
// A scroll of the person's own ends the wait.
let scrollWanted = null;
function scrollList() {
  const p = $('parts');
  if (scrollWanted == null || p.scrollHeight - p.clientHeight < scrollWanted) return;
  p.scrollTop = scrollWanted;
  scrollWanted = null;
}
for (const e of ['wheel', 'pointerdown', 'keydown', 'touchstart']) $('panel').addEventListener(e, () => { scrollWanted = null; }, { passive: true });

// The camera without the comment bar's shift (setBar), as it would be with the bar gone.
function cameraMemory() {
  const H = view.height;
  return {
    target: view.target.clone().addScaledVector(view.up(), (barPx / 2) * view.mmPerPx()).toArray(),
    quaternion: view.camera.quaternion.toArray(),
    half: (view.half * (H + barPx)) / H,
  };
}

// leaving: the page is going away or out of sight. It writes even with nothing changed, so a reload
// gets this tab's state and not the one another tab of the same project wrote last. false: the browser
// refused.
function keep(leaving = false) {
  if (!recalled) return;
  if (!memoryKey) {                // the server didn't answer at the start: ask again now and then
    if (Date.now() - askedKey > 5000) askKey().catch(() => {});
    return;
  }
  if (leaving && !view.locked) section.catchUp();        // the plane where it is now, not as it last rested
  const state = {
    v: MEMORY, listOpen: !$('parts').hidden, scroll: scrollWanted ?? $('parts').scrollTop, parts: parts.memory(),
    camera: cameraMemory(), zup: view.keepZUp, measure: measure.memory(), section: section.memory(notes.isOpen),
    notes: notes.isOpen ? { ...notes.memory(), view: { target: view.target.toArray(), half: view.half } } : null,
    custom: custom.memory(),
  };
  const text = JSON.stringify(state);
  if (text === keptText && !leaving) return true;
  state.at = Date.now();           // for making room: the oldest entry goes first
  for (let tries = 0; tries < 20; tries++) {
    try { localStorage.setItem(memoryKey, JSON.stringify(state)); keptText = text; return true; } catch (e) {
      if (e?.name !== 'QuotaExceededError' || !dropOldest()) return false;   // blocked, or nothing left to drop
    }
  }
  return false;
}

// The browser's storage is full: the entry of the project seen longest ago goes. false: none left.
function dropOldest() {
  let oldest = null, at = Infinity;
  for (let i = 0; i < localStorage.length; i++) {
    const k = localStorage.key(i);
    if (!k?.startsWith('view:') || k === memoryKey) continue;
    let t = 0;
    try { t = Number(JSON.parse(localStorage.getItem(k))?.at) || 0; } catch { /* broken: goes first */ }
    if (t < at) { at = t; oldest = k; }
  }
  if (oldest) localStorage.removeItem(oldest);
  return !!oldest;
}
setInterval(() => keep(), KEEP_EVERY);
addEventListener('pagehide', () => keep(true));
document.addEventListener('visibilitychange', () => keep(document.visibilityState === 'hidden'));

recall().catch(() => {}).finally(poll);

// Shown again after the project page (pages.js): one new frame, whatever the browser kept of the last.
pages.onShow(() => { hideTip(); move.hover(null); view.dirty = true; });
pages.onFail(() => toast(`The project page didn't open: ${NO_ANSWER}`));

// ----- notes no agent has taken yet (unseen.js) -----
startUnseen();
requestAnimationFrame(tick);
