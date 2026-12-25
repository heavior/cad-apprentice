// The parts: the tree in the panel and the meshes in the view.
// Each part is shown, see-through or hidden. A part's mesh loads the first time it isn't hidden,
// and again when its file changes (the server's "v"). A file that won't load keeps the old mesh.
// A STEP file is one row until it's read (in step-worker.js), then a group of the parts inside it.
// "at" and "turn" in view.json move and turn a part or a group: turned about x, then y, then z
// (degrees, about the origin), then moved by at (mm).
// A design with joints adds its joint table (joints, moving, drivers, not_together; rule SCAD-34): its view
// STLs are drawn at the zero pose, and each moving part is posed here at its drivers' values.
// Decals (decals.json, given in scene.json) are pictures laid on a part's skin: each is a row of its
// own in a "Decals" group at the end of the tree, and a mesh that is a child of its part's mesh.
import * as THREE from 'three';
import { STLLoader } from 'three/addons/loaders/STLLoader.js';
import { DecalGeometry } from 'three/addons/geometries/DecalGeometry.js';
import { httpWhy, humanNames } from './words.js';
import { MAC } from './keys.js';
import { openMenu } from './menu.js';
import { PartColors } from './part-color.js';

const PALETTE = [0xb9bec4, 0x6f8fb3, 0xd9a441, 0x7fa66a, 0xa77bb0, 0xc77b5c];
const EDGE = 0x1d232a;
const DIM = 0.25, DIM_EDGE = 0.15;     // while a row is hovered, every other part fades to this
const GLOW = 0.25;                     // how much of its blue the part a click would choose shows in the shade
const NEXT = { shown: 'ghost', ghost: 'hidden', hidden: 'shown', mixed: 'shown' };
const SAY = { shown: 'Shown', ghost: 'See-through', hidden: 'Hidden', mixed: 'Some shown' };
const EYE = {
  shown: '<svg viewBox="0 0 20 20"><path d="M1 10s3.5-6 9-6 9 6 9 6-3.5 6-9 6-9-6-9-6z" fill="none" stroke="currentColor" stroke-width="1.6"/><circle cx="10" cy="10" r="3" fill="currentColor"/></svg>',
  ghost: '<svg viewBox="0 0 20 20"><path d="M1 10s3.5-6 9-6 9 6 9 6-3.5 6-9 6-9-6-9-6z" fill="none" stroke="currentColor" stroke-width="1.6" stroke-dasharray="2.5 2"/><circle cx="10" cy="10" r="3" fill="none" stroke="currentColor" stroke-width="1.4"/></svg>',
  hidden: '<svg viewBox="0 0 20 20"><path d="M1 10s3.5-6 9-6 9 6 9 6-3.5 6-9 6-9-6-9-6z" fill="none" stroke="currentColor" stroke-width="1.6" opacity=".35"/><path d="M3 17L17 3" stroke="currentColor" stroke-width="1.8"/></svg>',
};
EYE.mixed = EYE.ghost;

const POSE_EVERY = 100;               // ms between two fits of the grid to parts the sliders move
const PEEK_WAIT = 400;                 // ms a row stays hovered before its hidden, unloaded parts load
const BIG = 50 * 2 ** 20;              // bytes; serve.py's BIG_STL: a hidden part this big shows its size
const hex = (c) => `#${c.toString(16).padStart(6, '0')}`;
const loader = new STLLoader();
const byName = new Intl.Collator(undefined, { numeric: true }).compare;    // R2 before R10
const DECALS = 'Decals';               // the group of decals at the end of the tree
const PX_PER_MM = 8, PX_MIN = 256, PX_MAX = 2048;     // a decal's picture, along its longer side
const FACING = Math.cos(THREE.MathUtils.degToRad(80));  // a face takes a decal when it faces out this much
const fileUrl = (rel, v) => `project/${rel.split('/').map(encodeURIComponent).join('/')}?v=${encodeURIComponent(v)}`;

// A broken file can have a triangle with a corner that is no number, and one of those is enough to
// blank the whole view: it's drawn as a single point. The others keep their numbers in the file.
function mend(geom) {
  const p = geom.attributes.position?.array ?? [], n = geom.attributes.normal?.array;
  const bad = [];
  let good = -1;
  for (let i = 0; i < p.length; i += 9) {
    let sum = 0;
    for (let k = 0; k < 9; k++) sum += p[i + k];
    if (!Number.isFinite(sum)) bad.push(i); else if (good < 0) good = i;
  }
  if (bad.length && good < 0) throw new Error('its corners are not numbers');
  for (const i of bad) {
    for (let k = 0; k < 9; k++) p[i + k] = p[good + k % 3];
    n?.fill(0, i, i + 9);
  }
}

// A part's own move and turn, after its group's.
function place(p, outer) {
  if (!p.at && !p.turn) return outer;
  const [x, y, z] = (p.turn ?? [0, 0, 0]).map(THREE.MathUtils.degToRad);
  const m = new THREE.Matrix4().compose(new THREE.Vector3(...(p.at ?? [0, 0, 0])),
    new THREE.Quaternion().setFromEuler(new THREE.Euler(x, y, z, 'ZYX')), new THREE.Vector3(1, 1, 1));
  return outer ? outer.clone().multiply(m) : m;
}

// A joint's angle or travel at driver value x: its curve read straight between points and held at its
// ends, as scad_parts.curve_at() and OpenSCAD's lookup() do.
export function curveAt(curve, x) {
  if (x <= curve[0][0]) return curve[0][1];
  for (let i = 1; i < curve.length; i++) {
    const [x0, y0] = curve[i - 1], [x1, y1] = curve[i];
    if (x <= x1) return y0 + (y1 - y0) * (x - x0) / (x1 - x0);
  }
  return curve[curve.length - 1][1];
}

// One joint at its driver's value, as scad_parts.joint_matrix(): T(pivot)·R(axis, degrees)·T(−pivot) for a
// hinge, T(axis·travel) for a slide. A joint with no curve stays put.
function jointMatrix(row, value) {
  const m = new THREE.Matrix4();
  if (!Array.isArray(row.curve)) return m;
  const q = curveAt(row.curve, value), k = new THREE.Vector3(...row.axis).normalize();
  if (row.kind === 'prismatic') return m.makeTranslation(k.multiplyScalar(q));
  const p = new THREE.Vector3(...row.pivot);
  return m.makeTranslation(p).multiply(new THREE.Matrix4().makeRotationAxis(k, THREE.MathUtils.degToRad(q)))
    .multiply(new THREE.Matrix4().makeTranslation(p.negate()));
}

// The matrix that moves a part from its zero pose to the pose of the drivers' values, as
// scad_parts.part_pose(): its joint's matrix after those of the joints it hangs on, outermost first.
// values: {driver: value}, each driver not in it at its value in the table. null for a part on no joint.
export function poseOf(table, part, values = {}) {
  const on = table?.moving?.[part];
  if (!on) return null;
  const rows = new Map(table.joints.map((r) => [r.name, r])), chain = [];
  for (let j = on.joint; rows.has(j) && !chain.includes(j); j = rows.get(j).parent) chain.push(j);
  const m = new THREE.Matrix4();
  for (const j of chain.reverse()) {
    const r = rows.get(j);
    let v = values?.[r.by];
    if (!Number.isFinite(v)) v = table.drivers[r.by]?.value;    // a box still being typed in: the table's
    if (Number.isFinite(v)) m.multiply(jointMatrix(r, v));
  }
  return m;
}

// Reads a STEP file in a worker, one file at a time: each takes hundreds of MB while it reads.
let stepQueue = Promise.resolve();
function readStep(url) {
  const job = stepQueue.then(async () => {
    const r = await fetch(url);
    if (!r.ok) throw new Error(httpWhy(r.status));
    const buf = await r.arrayBuffer();
    if (!buf.byteLength) throw new Error('the file is empty');
    const w = new Worker('step-worker.js');
    try {
      return await new Promise((ok, fail) => {
        w.onmessage = (e) => (e.data.error ? fail(new Error(e.data.error)) : ok(e.data));
        w.onerror = (e) => { e.preventDefault(); fail(new Error(e.message || 'the STEP reader crashed')); };
        w.postMessage(buf, [buf]);
      });
    } finally { w.terminate(); }
  });
  stepQueue = job.catch(() => {});
  return job;
}

// A STEP file's tree as parts. A CAD program's file keeps its tree as the program has it, in its
// order, each part under its own name ("Wheel:1"). A board's file, or any flat file, has no tree
// to follow, so it is grouped to read: parts placed more than once (R1, R2…) in a folded group
// named for their model, the rest named "U1 · SOIC-8", sorted by name. A footprint with parts of
// its own keeps them under it.
function stepParts(nodes, color) {
  while (nodes.length === 1 && nodes[0].children && !nodes[0].ref) nodes = nodes[0].children;   // the file's top assembly is the part itself
  nodes = nodes.map(placement);
  return isBoard(nodes) || !nodes.some((n) => n.children) ? boardList(nodes, color) : cadTree(nodes, color);
}

// A board, whichever program wrote it: at least two of its parts, and at least half of the named
// ones, are named like a board's parts (R12, U1, J3, TP1). A CAD program names its copies "Wheel:1".
const PART_REF = /^[A-Z]{1,3}\d+$/;
function isBoard(nodes) {
  const refs = nodes.filter(named).map((n) => n.ref);
  const hits = refs.filter((r) => PART_REF.test(r)).length;
  return hits >= 2 && hits * 2 >= refs.length;
}

// A placement and the unnamed wrappers under it, as one part; "=>[0:1:1:23]" is a label, not a name.
function placement(n) {
  while (n.children?.length === 1 && !named(n.children[0])) n = { ...n.children[0], ref: n.ref };
  return /^=>\[/.test(n.ref ?? '') ? { ...n, ref: null } : n;
}
const named = (n) => n.ref && !/^=>\[/.test(n.ref);
const label = (n) => (!n.ref || n.ref === n.name ? n.name : `${n.ref} · ${n.name}`);

function cadTree(nodes, color) {
  return nodes.map((n) => (n.children
    ? { name: n.ref ?? n.name, children: cadTree(n.children.map(placement), color) }
    : { name: n.ref ?? n.name, shape: n.shape, color }));
}

function boardList(nodes, color) {
  const many = new Map();
  for (const n of nodes) if (n.ref) many.set(n.name, (many.get(n.name) ?? 0) + 1);
  const out = [], groups = new Map();
  for (const n of nodes) {
    const part = n.children ? { children: cadTree(n.children.map(placement), color) } : { shape: n.shape, color };
    if (n.ref && many.get(n.name) > 1) {
      if (!groups.has(n.name)) { groups.set(n.name, { name: n.name, children: [], fold: true }); out.push(groups.get(n.name)); }
      groups.get(n.name).children.push({ ...part, name: n.ref });
    } else out.push({ ...part, name: label(n) });
  }
  for (const g of groups.values()) g.children.sort((a, b) => byName(a.name, b.name));
  return out.sort((a, b) => byName(a.name, b.name));
}

function shapeGeometry(s) {
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(s.position, 3));
  g.setAttribute('color', new THREE.BufferAttribute(s.color, 3));
  g.setIndex(new THREE.BufferAttribute(s.index, 1));
  if (s.normal) g.setAttribute('normal', new THREE.BufferAttribute(s.normal, 3)); else g.computeVertexNormals();
  return g;
}

// A decal's mesh, in the part's STL coordinates: the part's faces that face out near the decal's box
// (so a thin plate's back face stays bare, and a big part stays fast), cut to the box by three.js's
// DecalGeometry. The box's z is the decal's normal, its y the picture's top. null when no face takes it.
function decalGeometry(geom, e) {
  const V = THREE.Vector3;
  const z = new V(...e.normal).normalize();
  const x = new V(...e.up).cross(z).normalize();
  const y = z.clone().cross(x);
  const at = new V(...e.at);
  const [w, h] = e.size, depth = e.depth ?? 6;
  const r = Math.hypot(w, h, depth) / 2;
  const pos = geom.attributes.position, idx = geom.index;
  const count = idx ? idx.count : pos.count;
  const keep = [], normals = [];
  const a = new V(), b = new V(), c = new V(), f = new V(), ca = new V(), near = new V(), tri = new THREE.Triangle(a, b, c);
  for (let i = 0; i + 2 < count; i += 3) {
    a.fromBufferAttribute(pos, idx ? idx.getX(i) : i);
    b.fromBufferAttribute(pos, idx ? idx.getX(i + 1) : i + 1);
    c.fromBufferAttribute(pos, idx ? idx.getX(i + 2) : i + 2);
    if (Math.min(a.x, b.x, c.x) > at.x + r || Math.max(a.x, b.x, c.x) < at.x - r
      || Math.min(a.y, b.y, c.y) > at.y + r || Math.max(a.y, b.y, c.y) < at.y - r
      || Math.min(a.z, b.z, c.z) > at.z + r || Math.max(a.z, b.z, c.z) < at.z - r) continue;
    f.subVectors(b, a).cross(ca.subVectors(c, a));
    const len = f.length();
    if (!len || f.dot(z) / len <= FACING) continue;
    if (tri.closestPointToPoint(at, near).distanceToSquared(at) > r * r) continue;
    f.divideScalar(len);
    keep.push(a.x, a.y, a.z, b.x, b.y, b.z, c.x, c.y, c.z);
    normals.push(f.x, f.y, f.z, f.x, f.y, f.z, f.x, f.y, f.z);
  }
  if (!keep.length) return null;
  const near3 = new THREE.BufferGeometry();
  near3.setAttribute('position', new THREE.Float32BufferAttribute(keep, 3));
  near3.setAttribute('normal', new THREE.Float32BufferAttribute(normals, 3));
  const turn = new THREE.Euler().setFromRotationMatrix(new THREE.Matrix4().makeBasis(x, y, z));
  const out = new DecalGeometry(new THREE.Mesh(near3), at, turn, new V(w, h, depth));    // a mesh at the origin: its matrixWorld is the identity
  near3.dispose();
  if (out.attributes.position.count) return out;
  out.dispose();
  return null;
}

export class Parts {
  constructor(view, list, { changed, toast }) {
    this.view = view;
    this.list = list;                  // the panel element the tree goes in
    // A row made new under the mouse never hears it leave, and nor does the list then: the page does.
    const off = () => { if (this.hotSet) { this.hotRow = null; this.hover([], false); } };
    addEventListener('mousemove', (e) => {
      this.mouse = list.contains(e.target) ? [e.clientX, e.clientY] : null;
      if (!e.target.closest?.('.row')) off();
    });
    document.documentElement.addEventListener('mouseleave', () => { this.mouse = null; off(); });
    this.lit = null;                   // the leaf a click would choose, while Section view asks for one (light)
    this.blue = new THREE.Color(getComputedStyle(document.documentElement).getPropertyValue('--accent').trim() || '#1971c2');
    this.changed = changed;            // called after a mesh loads or a part's state changes
    this.tree = [];
    this.leaves = new Map();           // path → leaf
    this.decals = new Map();           // a decal's path → its leaf; kept apart, as a decal is not a part
    this.decalsOn = new Map();         // a part's path → the decals that name it
    this.pictures = new Map();         // a picture's key → its texture, shared by the decals that use it
    this.folded = new Set();           // paths of folded groups
    this.seen = new Set();             // groups seen before, so one folded at the start stays as the person left it
    this.seenRead = new Set();         // STEP parts seen read, which start folded: a board has hundreds of parts
    this.files = new Map();            // a STEP part's path → { v, tree, busy, triedV, error }
    this.table = null;                 // the joint table, when the design has moving parts
    this.values = {};                  // the drivers' values the parts are posed at (the Customizer's)
    this.kept = new Map();             // path → state for a part not here: from before a reload (recall), or as it was when it went (apply)
    this.fromMemory = new Set();       // parts the last apply() gave their state from kept
    // Fusion's Isolate (R22): the paths isolated, and each part it changed: [state before, state it set].
    this.isolation = null;             // { targets: [path], changed: Map path → [before, after], away: true while no target is in the tree }
    this.looks = new Map();              // parts set with Hide or See Through in the menu, for Unisolate All: path → [before, after]
    this.picks = new Set();            // rows picked with ⌘-click (Ctrl-click on a PC), to isolate together
    this.colors = new PartColors({ paint: (key) => this.recolor(key), toast });     // colors picked in the list
    // The panel outside the rows and its controls: a click there lets go of the picks.
    (list.parentElement ?? list).addEventListener('click', (e) => { if (!e.target.closest('.row, button, a')) this.unpick(); });
    // The panel outside the rows, its title above all: Unisolate All while isolated or something is set with
    // Hide or See Through, as the top of Fusion's tree. Not on its links, which keep the browser's own menu.
    (list.parentElement ?? list).addEventListener('contextmenu', (e) => {
      if (e.target.closest('.row, a') || !this.canUnisolateAll()) return;
      e.preventDefault();
      this.unpick();
      openMenu(e.clientX, e.clientY, [{ label: 'Unisolate All', run: () => this.unisolateAll() }]);
    });
  }

  // What a reload should bring back: each part's and decal's state, the folded groups and the groups seen.
  // Only paths still in the list, and those inside a STEP file not read yet: its parts come later.
  memory() {
    const groups = new Map(), unread = [];
    const walk = (nodes) => { for (const n of nodes) if (n.children) { groups.set(n.path, n); walk(n.children); } };
    walk(this.tree);
    for (const l of this.leaves.values()) if (l.step) unread.push(`${l.path} / `);
    // A Customizer preview may leave parts out, or have a STEP part as one STL: they come back after it.
    const here = (path) => this.data?.preview || groups.has(path) || this.leaves.has(path) || this.decals.has(path) || unread.some((u) => path.startsWith(u));
    const states = new Map();
    for (const [path, state] of this.kept) if (here(path)) states.set(path, state);
    for (const l of this.leaves.values()) states.set(l.path, l.state);
    for (const d of this.decals.values()) states.set(d.path, d.state);
    // A STEP file read: hidden if all its parts are, so it isn't read again; else shown, so it's
    // read, whatever the project says, and its parts take their own states.
    const leavesOf = (node) => (node.children ? node.children.flatMap(leavesOf) : [node]);
    for (const [path, f] of this.files) {
      const node = groups.get(path);
      if (f.tree && node) states.set(path, leavesOf(node).every((l) => l.state === 'hidden') ? 'hidden' : 'shown');
    }
    // The isolation as a whole: a target or a part it hid may be inside a STEP file not read yet.
    const isolation = this.isolation && { targets: [...this.isolation.targets], changed: Object.fromEntries(this.isolation.changed),
      ...(this.isolation.away && { away: true }) };
    return { states: Object.fromEntries(states), folded: [...this.folded].filter(here), seen: [...this.seen].filter(here), seenRead: [...this.seenRead].filter(here), isolation, looks: Object.fromEntries(this.looks) };
  }

  // Before the first parts: what memory() kept. A part keeps its state when it comes back.
  recall(m) {
    const paths = (a) => (Array.isArray(a) ? a.filter((p) => typeof p === 'string') : []);
    for (const [path, state] of Object.entries(m?.states ?? {})) if (['shown', 'ghost', 'hidden'].includes(state)) this.kept.set(path, state);
    for (const p of paths(m?.folded)) this.folded.add(p);
    for (const p of paths(m?.seen)) this.seen.add(p);
    for (const p of paths(m?.seenRead)) this.seenRead.add(p);
    const iso = m?.isolation, ok = (v) => ['shown', 'ghost', 'hidden'].includes(v);
    const records = (o) => new Map(Object.entries(o).filter(([, r]) => Array.isArray(r) && r.length === 2 && ok(r[0]) && ok(r[1])).map(([path, r]) => [path, [...r]]));
    const targets = paths(iso?.targets);
    if (targets.length && iso.changed && typeof iso.changed === 'object') this.isolation = { targets, changed: records(iso.changed), away: iso.away === true };
    if (m?.looks && typeof m.looks === 'object') this.looks = records(m.looks);
  }

  // A new part's state: as before the reload or as it was when it went, else what the project says.
  first(path, state) {
    const kept = this.kept.get(path);
    this.kept.delete(path);
    if (kept) this.fromMemory.add(path);
    return kept ?? state;
  }

  // The state a new row takes from the row it replaces: a STEP part a Customizer preview makes one STL, or
  // back. From the parts inside it: theirs when they agree, else shown. null: nothing was here.
  replaced(old, path) {
    if (old.has(path)) return old.get(path).state;
    const inner = [...old.values()].filter((l) => l.path.startsWith(`${path} / `)).map((l) => l.state);
    return !inner.length ? null : inner.every((s) => s === inner[0]) ? inner[0] : 'shown';
  }

  // Takes the server's parts tree. Parts already here keep their state and mesh.
  apply(data) {
    this.data = data;
    const old = this.leaves;
    this.leaves = new Map();
    const reread = [];
    const fresh = [];                  // parts new to the tree, not from a STEP file read just now
    this.fromMemory.clear();
    let n = 0;
    // hidden / ghost: the group starts hidden / see-through; start: the state of a STEP part's row before it was read.
    // top: the name of the top-level part it is in, the part the joint table names. A group of parts
    // (view.json's "group": true, from a design's groups) is no part: each part in it is one of its own.
    // memo: a STEP file read for the first time since a reload brought back its parts' states: a part
    // with none is new to the file, as a part new to the tree.
    const walk = (parts, prefix, hidden, outer, file, start, ghost, top, memo) => {
      // Twins get "(2)", "(3)"…, skipping a label a sibling already has as its own name.
      const own = new Set(parts.map((p) => p.name)), taken = new Set();
      return parts.map((p) => {
        let name = p.name;
        for (let k = 2; taken.has(name); k++) {
          name = `${p.name} (${k})`;
          if (own.has(name)) name = p.name;
        }
        taken.add(name);
        const path = prefix ? `${prefix} / ${name}` : name;
        const hide = hidden || !!p.hidden;
        const see = ghost || !!p.see_through;    // hidden wins over see-through
        const first = hide ? 'hidden' : see ? 'ghost' : 'shown';
        const at = place(p, outer);
        const part = p.group && top == null ? null : top ?? p.name;
        const head = top == null && !p.group;    // a part's own row: its fits show there
        if (p.fold && !this.seen.has(path)) this.folded.add(path);
        this.seen.add(path);
        if (p.step) {
          const f = this.files.get(path);
          if (f?.tree) {           // read: a group of its parts, folded the first time
            if (!this.seenRead.has(path)) { this.folded.add(path); this.seenRead.add(path); }
            const color = typeof p.color === 'string' ? p.color : null;
            const memo = !!old.get(path)?.step && [...this.kept.keys()].some((k) => k.startsWith(`${path} / `));
            // Its parts take the row's state from before it was read. One hidden or see-through while it was a single STL gives them that too.
            const prev = old.get(path), was = prev?.step || (prev && prev.state !== 'shown' && !this.isolation) ? prev.state : null;
            const node = { path, name, children: walk(stepParts(f.tree, color), path, hide, at, { rel: p.step, v: f.v, colors: p.colors, labels: p.labels }, was, see, part, memo),
              loading: f.busy && 'reading STEP…', error: f.error, head, label: p.label };
            f.size = p.size;
            if (f.v !== p.v) reread.push([path, p.step, p.v, node]);
            else f.later = null;
            return node;
          }
          const was = old.get(path)?.step ? null : this.replaced(old, path);
          if (!old.get(path)?.step && start == null && !was) fresh.push(path);
          const leaf = old.get(path)?.step ? old.get(path) : { path, name, state: was ?? this.first(path, first), obj: null };
          Object.assign(leaf, { said: first, step: p.step, v: p.v, size: p.size, color: PALETTE[n++ % PALETTE.length], loading: f?.busy && 'reading STEP…', error: f?.error, head, label: p.label });
          this.leaves.set(path, leaf);
          return leaf;
        }
        // view-style.json's color for a part inside a STEP file, or for a group of them: the nearer one wins.
        const inner = file?.colors?.[path], label = p.label ?? file?.labels?.[path];
        if (p.children) return { path, name, children: walk(p.children, path, hide, at, inner ? { ...file, color: inner } : file, start, see, part, memo), head, label };
        let color, vcol = false;
        const given = inner ?? file?.color ?? p.color;
        if (typeof given === 'string') {
          color = new THREE.Color(given).getHex();
          if (p.palette) n++;          // only view-style.json colors it: the parts after it keep their colors
        }
        else if (p.shape) { color = new THREE.Color().setRGB(...p.shape.main, THREE.LinearSRGBColorSpace).getHex(); vcol = true; }
        else color = PALETTE[n++ % PALETTE.length];
        // loadedV: the last version tried; meshV: the one the mesh came from.
        const prev = old.get(path);
        const was = (prev && !prev.step) || start != null ? null : this.replaced(old, path);
        if (!(prev && !prev.step) && !was && (start == null || (memo && !this.kept.has(path)))) fresh.push(path);
        const leaf = prev && !prev.step ? prev : { path, name, state: was ?? this.first(path, start ?? first), obj: null, loadedV: null, meshV: null };
        leaf.said = first;             // what the project says, so a part the person never touched isn't kept
        Object.assign(leaf, file ? { shape: p.shape, file: file.rel, v: file.v } : { stl: p.stl, v: p.v, size: p.size });
        // key: the part's path in view-style.json; none for a part only the Customizer's preview has.
        const key = data.preview ? p.saved_as ?? null : path;
        Object.assign(leaf, { base: { color, vcol }, key, styled: file ? !!inner : !!p.styled, place: at ?? null, part, head, label });
        Object.assign(leaf, this.colors.look(key) ?? leaf.base);
        if (leaf.obj) { leaf.obj.userData.leaf = leaf; this.put(leaf); }
        this.leaves.set(path, leaf);
        return leaf;
      });
    };
    this.table = data.moving && Object.keys(data.moving).length ? data : null;
    this.tree = walk(data.parts, '', false, null, null, null, false, null);
    const nodes = this.nodes();
    for (const [path, leaf] of old) {
      if (this.leaves.get(path) === leaf) continue;
      this.drop(leaf);
      // Gone for one scene, as in a Customizer preview without it: it comes back as the person left it.
      if (!nodes.has(path) && (this.isolation || leaf.state !== leaf.said)) this.kept.set(path, leaf.state);
    }
    this.applyDecals(data.decals ?? []);
    this.nameAll();
    if (this.isolation) this.keepIsolated(fresh);
    this.splitRecords(this.looks);
    for (const d of this.nodes().values()) if (!nodes.has(d.path)) nodes.set(d.path, d);     // the decals' rows
    for (const p of this.picks) if (!nodes.has(p)) this.picks.delete(p);
    const leavesOf = (node) => (node.children ? node.children.flatMap(leavesOf) : [node]);
    // A file changed while every part of it is hidden is read again when one of them is shown or
    // hovered (load).
    for (const [path, rel, v, node] of reread) {
      if (leavesOf(node).some((l) => l.state !== 'hidden')) this.read(path, rel, v);
      else this.files.get(path).later = [rel, v];
    }
    for (const leaf of this.leaves.values()) { this.paint(leaf); this.load(leaf); }
    for (const d of this.decals.values()) this.build(d);
    this.draw();
    this.view.partsChanged();
  }

  // The names the page shows, from each part's own: says on the node, calls by path, heads by a part's name.
  nameAll() {
    this.calls = new Map();
    this.heads = new Map();
    const go = (nodes, prefix) => {
      const says = humanNames(nodes.map((n) => n.name), nodes.map((n) => n.label));
      nodes.forEach((n, i) => {
        n.says = says[i];
        this.calls.set(n.path, prefix ? `${prefix} / ${n.says}` : n.says);
        if (n.head) this.heads.set(n.name, n.says);
        if (n.children) go(n.children, this.calls.get(n.path));
      });
    };
    go(this.tree, '');
  }

  // A part's path as the person reads it: "Body / Glass".
  called(path) { return this.calls?.get(path) ?? path; }

  // The decals as leaves of a group at the end of the tree. A decal keeps its state and mesh while
  // its name stays. The group is "Decals", or "Decals (2)" if a part has that name.
  applyDecals(list) {
    const old = this.decals;
    this.decals = new Map();
    this.groups = new Set();
    const groups = (nodes) => { for (const n of nodes) if (n.children) { this.groups.add(n.path); groups(n.children); } };
    groups(this.tree);
    if (list.length) {
      const top = new Set(this.tree.map((n) => n.name));
      let name = DECALS;
      for (let k = 2; top.has(name); k++) name = `${DECALS} (${k})`;
      const kids = list.map(({ v, error, ...entry }) => {
        const path = `${name} / ${entry.name}`;
        const d = old.get(path) ?? { path, name: entry.name, decal: true, state: this.first(path, 'shown'), obj: null };
        Object.assign(d, { entry, part: entry.part, image: entry.image, v, given: error ?? null });
        this.decals.set(path, d);
        return d;
      });
      this.tree.push({ path: name, name, children: kids });
    }
    for (const [path, d] of old) if (!this.decals.has(path)) this.dropDecal(d);
    this.decalsOn = new Map();
    for (const d of this.decals.values()) {
      if (!this.decalsOn.has(d.part)) this.decalsOn.set(d.part, []);
      this.decalsOn.get(d.part).push(d);
    }
  }

  // Lays a decal on its part, once the part's mesh is here; again when its entry, its picture or the
  // part's mesh changes. A missing part, a group, or a missing picture is an error on its row only.
  async build(d) {
    const part = this.leaves.get(d.part);
    const why = d.given ?? (part ? null : this.groups.has(d.part)
      ? `"${d.part}" is a group: a decal goes on one part, by its full path, such as "${[...this.leaves.keys()].find((p) => p.startsWith(`${d.part} / `)) ?? `${d.part} / Lid`}"`
      : `No part "${d.part}" in the parts list`);
    if (why) {
      if (why !== d.error) { d.error = why; d.blocked = true; d.job = null; this.clearDecal(d); this.drawSoon(); }
      return;
    }
    if (d.blocked) { d.blocked = false; d.error = null; this.drawSoon(); }
    const moved = d.obj && d.obj.parent !== part.obj;
    // Its part changed (decals.json): it leaves the old one at once, even if the new one has no mesh yet.
    if (moved) this.clearDecal(d);
    const mesh = part.obj?.children[0];
    if (!mesh) {                       // the old part's error doesn't belong to the new one
      d.job = null;
      if (d.error) { d.error = null; this.drawSoon(); }
      return;
    }     // laid when the part's mesh comes (decorate)
    const key = JSON.stringify([d.entry, d.v]);
    if ((d.key === key && d.on === mesh) || (d.job && d.job.key === key && d.job.on === mesh)) return;
    const job = d.job = { key, on: mesh };
    let tex;
    try {
      tex = await this.picture(d);
      if (d.job !== job || this.decals.get(d.path) !== d) { this.release(tex); return; }
      if (part.obj?.children[0] !== mesh) { this.release(tex); d.job = null; return; }     // the part's mesh changed meanwhile: decorate() builds again
      const geom = decalGeometry(mesh.geometry, d.entry);
      // In a Customizer preview the part has the preview's shape, and the decal is placed for the saved one.
      if (!geom) throw new Error(this.data?.preview
        ? `No face of ${d.part} faces out inside the decal's box in the Customizer preview, which may have changed the part's shape. If the saved part shows the decal, leave its "at" and "normal"`
        : `No face of ${d.part} faces out inside the decal's box: check its "at" and "normal"`);
      this.clearDecal(d);
      d.obj = new THREE.Mesh(geom, new THREE.MeshStandardMaterial({ map: tex.texture, transparent: true, depthWrite: false,
        roughness: 0.75, metalness: 0.05, polygonOffset: true, polygonOffsetFactor: -4 }));
      d.obj.userData.decal = d;
      part.obj.add(d.obj);
      if (d.tex) this.release(d.tex);
      d.tex = tex;
      d.key = key;
      d.on = mesh;
      d.error = null;
    } catch (e) {
      if (tex) this.release(tex);
      if (d.job !== job) return;
      d.error = `${e.message}${d.obj ? '. Showing the last version.' : ''}`;
      d.key = key;                     // don't try this version again; a new one will be
      d.on = mesh;
    }
    d.job = null;
    this.paint(d);
    this.drawSoon();                   // many decals finishing at once: the list is drawn once
    this.view.dirty = true;
  }

  // A decal's picture as a texture, stretched to its size; 8 px per mm of the longer side. Decals with
  // the same picture, version and size share one texture: each call holds it until release().
  async picture(d) {
    const [w, h] = d.entry.size;
    const key = JSON.stringify([d.image, d.v, w, h]);
    let pic = this.pictures.get(key);
    if (!pic) {
      pic = { key, users: 0, texture: null, stretch: null };
      pic.ready = this.paintPicture(d.image, d.v, w, h).then((made) => {
        Object.assign(pic, made);
      }, (e) => { if (this.pictures.get(key) === pic) this.pictures.delete(key); throw e; });
      this.pictures.set(key, pic);
    }
    pic.users++;
    try { await pic.ready; } catch (e) { this.release(pic); throw e; }
    return pic;
  }

  release(pic) {                       // a decal lets go of its picture; the last one frees it
    if (--pic.users > 0) return;
    if (this.pictures.get(pic.key) === pic) this.pictures.delete(pic.key);
    pic.texture?.dispose();
  }

  async paintPicture(image, v, w, h) {
    const img = new Image();
    img.src = fileUrl(image, v);
    try { await img.decode(); } catch { throw new Error(`Can't open ${image}: not a picture the browser can read`); }
    const side = Math.min(PX_MAX, Math.max(PX_MIN, PX_PER_MM * Math.max(w, h)));
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(side * w / Math.max(w, h)));
    canvas.height = Math.max(1, Math.round(side * h / Math.max(w, h)));
    canvas.getContext('2d').drawImage(img, 0, 0, canvas.width, canvas.height);
    const texture = new THREE.CanvasTexture(canvas);
    texture.colorSpace = THREE.SRGBColorSpace;
    texture.anisotropy = 4;
    const [iw, ih] = [img.naturalWidth, img.naturalHeight];
    const stretch = iw && ih && Math.abs((iw / ih) / (w / h) - 1) > 0.02
      ? `The picture is ${iw} × ${ih} but the decal is ${w} × ${h} mm: it is stretched to fit` : null;
    return { texture, stretch };
  }

  clearDecal(d) {                      // takes the decal's mesh off its part; keeps its picture
    if (!d.obj) return;
    d.obj.parent?.remove(d.obj);
    d.obj.geometry.dispose();
    d.obj.material.dispose();
    d.obj = null;
    d.key = d.on = null;
    this.view.dirty = true;
  }

  dropDecal(d) {
    d.job = null;
    this.clearDecal(d);
    if (d.tex) this.release(d.tex);
    d.tex = null;
  }

  // Drawn when its row and its part are shown (the part's mesh holds it); see-through with its part,
  // or by its own eye; faded with the rest while another row is hovered.
  paintDecal(d) {
    if (!d.obj) return;
    const part = this.leaves.get(d.part);
    const hot = this.isHot(d) || (!!part && this.isHot(part));
    const faint = !!this.hotSet && !hot;
    const ghost = d.state === 'ghost' || part?.state === 'ghost';
    const peek = this.peeks(d) || (!!part && this.peeks(part));
    d.obj.visible = d.state !== 'hidden' || this.peeks(d);
    d.obj.material.opacity = ghost ? (hot ? 0.45 : 0.2) : faint ? DIM : peek ? 0.4 : 1;
    d.obj.renderOrder = 2;             // after its part, see-through or not
    this.view.dirty = true;
  }

  // Reads a STEP part's file, then builds the tree again with the parts inside it.
  async read(path, rel, v) {
    const f = this.files.get(path) ?? {};
    this.files.set(path, f);
    if (f.busy || f.triedV === v) return;
    f.later = null;
    f.busy = true;
    f.triedV = v;
    for (const leaf of this.leaves.values()) if (leaf.path === path) leaf.loading = 'reading STEP…';
    this.draw();
    try {
      ({ tree: f.tree } = await readStep(`project/${rel.split('/').map(encodeURIComponent).join('/')}?v=${encodeURIComponent(v)}`));
      f.v = v;
      f.error = null;
    } catch (e) {
      f.error = `Can't open ${rel}: ${e.message}${f.tree ? '. Showing the last version.' : ''}`;
    }
    f.busy = false;
    if (this.files.get(path) === f && this.data) this.apply(this.data);
    this.changed();
  }

  // ----- meshes -----
  async load(leaf) {
    if (leaf.decal) return this.build(leaf);
    // A hidden part waits until it's shown, or until its row is hovered (if its file isn't too big).
    if (leaf.state === 'hidden' && (!this.peeks(leaf) || leaf.size > BIG)) return;
    if (leaf.step) { if (leaf.v) this.read(leaf.path, leaf.step, leaf.v); else { leaf.error = 'File not found'; this.draw(); } return; }
    if (leaf.shape) {                  // a part of a STEP file that has been read
      const [path, f] = this.later(leaf) ?? [];
      if (f && !(leaf.state === 'hidden' && f.size > BIG)) this.read(path, ...f.later);
      if (leaf.meshV === leaf.v && leaf.obj) return;
      this.drop(leaf);
      leaf.obj = this.dress(shapeGeometry(leaf.shape), leaf, leaf.shape.edges);
      this.put(leaf);
      this.view.model.add(leaf.obj);
      leaf.loadedV = leaf.meshV = leaf.v;
      this.paint(leaf);
      this.decorate(leaf);
      this.view.partsChanged();
      this.changed();
      return;
    }
    if (leaf.loading || leaf.loadedV === leaf.v) return;
    if (!leaf.v) { leaf.error = 'File not found'; this.draw(); return; }
    const v = leaf.v;
    leaf.loading = true;
    this.draw();
    try {
      const r = await fetch(`project/${leaf.stl.split('/').map(encodeURIComponent).join('/')}?v=${encodeURIComponent(v)}`);
      if (!r.ok) throw new Error(httpWhy(r.status));
      const data = await r.arrayBuffer();
      if (!data.byteLength) throw new Error('the file is empty');
      let geom;
      try { geom = loader.parse(data); } catch (e) { throw new Error(`not a valid STL file (${e.message})`); }
      mend(geom);
      // A file may leave a triangle's direction as 0 0 0, for the reader to work out, or have one that's
      // no number; drawn as it is, it's black.
      const n = geom.attributes.normal?.array;
      if (n) for (let i = 0; i < n.length; i += 9) if (!(Math.abs(n[i]) + Math.abs(n[i + 1]) + Math.abs(n[i + 2]) > 0)) { geom.computeVertexNormals(); break; }
      if (this.leaves.get(leaf.path) !== leaf) { geom.dispose(); return; }   // the part left the list meanwhile
      if (!geom.attributes.position?.count) { geom.dispose(); throw new Error('no shapes in the file'); }
      this.drop(leaf);
      leaf.obj = this.dress(geom, leaf);
      this.put(leaf);
      this.view.model.add(leaf.obj);
      leaf.loadedV = leaf.meshV = v;
      leaf.error = null;
    } catch (e) {
      leaf.error = `Can't open ${leaf.stl}: ${e.message}${leaf.obj ? '. Showing the last version.' : ''}`;
      leaf.loadedV = v;                // don't try this version again; a new one will be
    }
    leaf.loading = false;
    this.paint(leaf);
    this.decorate(leaf);
    this.draw();
    this.view.partsChanged();
    this.changed();
    if (leaf.loadedV !== leaf.v) this.load(leaf);    // the file changed again while loading
  }

  // A part's look: lit faces and its sharp edges as dark lines. A STEP part brings its own lines:
  // where two of its faces meet.
  dress(geom, leaf, lines) {
    const obj = new THREE.Group();
    obj.userData.leaf = leaf;
    const mesh = new THREE.Mesh(geom, new THREE.MeshStandardMaterial({ color: leaf.color, vertexColors: !!leaf.vcol,
      roughness: 0.75, metalness: 0.05, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 4 }));   // keeps the edge lines in front, even face-on
    mesh.userData.solid = true;
    let eg;
    if (lines) { eg = new THREE.BufferGeometry(); eg.setAttribute('position', new THREE.BufferAttribute(lines, 3)); }
    else eg = new THREE.EdgesGeometry(geom, 30);
    const edges = new THREE.LineSegments(eg, new THREE.LineBasicMaterial({ color: EDGE, transparent: true, opacity: 0.55 }));
    obj.add(mesh, edges);
    return obj;
  }

  decorate(leaf) {                     // the part's mesh is new: its decals go on it again
    for (const d of this.decalsOn.get(leaf.path) ?? []) this.build(d);
  }

  // Where view.json's "at" and "turn" put the part, and a moving part's pose after them: place · pose.
  // Its world matrix too, so a hit() right after it finds the part where it's drawn.
  put(leaf) {
    leaf.obj.matrixAutoUpdate = false;
    if (leaf.place) leaf.obj.matrix.copy(leaf.place); else leaf.obj.matrix.identity();
    const pose = poseOf(this.table, leaf.part, this.values);
    if (pose) leaf.obj.matrix.multiply(pose);
    leaf.obj.matrixWorldNeedsUpdate = true;
    leaf.obj.updateMatrixWorld(true);
  }

  // Poses the moving parts at these driver values ({name: value}; a driver not in it at the table's
  // value). The camera stays; the grid and the bounds follow, at most every POSE_EVERY ms.
  pose(values) {
    this.values = { ...values };
    if (!this.table) return;
    let moved = false;
    for (const leaf of this.leaves.values()) {
      if (!leaf.obj || !(leaf.part in this.table.moving)) continue;
      const was = leaf.obj.matrix.clone();
      this.put(leaf);
      moved ||= !was.equals(leaf.obj.matrix);
    }
    if (!moved) return;
    this.view.dirty = true;
    if (this.poseWait) { this.posePending = true; return; }
    this.view.partsChanged();
    const after = () => {
      if (!this.posePending) { this.poseWait = null; return; }
      this.posePending = false;
      this.view.partsChanged();
      this.poseWait = setTimeout(after, POSE_EVERY);
    };
    this.poseWait = setTimeout(after, POSE_EVERY);
  }

  drop(leaf) {
    if (!leaf.obj) return;
    for (const d of this.decals.values()) if (d.obj?.parent === leaf.obj) this.clearDecal(d);
    this.view.model.remove(leaf.obj);
    leaf.obj.traverse((o) => { o.geometry?.dispose(); o.material?.dispose(); });
    leaf.obj = null;
  }

  // Shown, see-through or hidden. While a row is hovered, its parts keep their own colors and every
  // other part fades, so one part stands out among hundreds; a hidden one shows see-through.
  paint(leaf) {
    if (leaf.decal) return this.paintDecal(leaf);
    if (!leaf.obj) return;
    const [mesh, edges] = leaf.obj.children;
    const ghost = leaf.state === 'ghost';
    const hot = this.isHot(leaf);
    const faint = !!this.hotSet && !hot;
    const peek = this.peeks(leaf);
    const lit = this.lit === leaf;
    leaf.obj.visible = leaf.state !== 'hidden' || peek;
    const see = ghost || faint || peek;
    const vcol = leaf.vcol && !lit;
    if (mesh.material.vertexColors !== vcol || mesh.material.transparent !== see) mesh.material.needsUpdate = true;   // these change the shader
    mesh.material.vertexColors = vcol;
    mesh.material.color.setHex(vcol ? 0xffffff : leaf.color);
    mesh.material.transparent = see;
    mesh.material.opacity = ghost ? (hot || lit ? 0.45 : 0.2) : faint ? DIM : peek ? 0.4 : 1;
    mesh.material.depthWrite = !(ghost || faint || peek);
    mesh.material.emissive.setHex(0);
    if (lit) { mesh.material.color.copy(this.blue); mesh.material.emissive.copy(this.blue).multiplyScalar(GLOW); }
    mesh.renderOrder = ghost || faint || peek ? 1 : 0;
    edges.material.color.setHex(EDGE);
    edges.material.opacity = faint ? DIM_EDGE : ghost ? 0.18 : peek ? 0.3 : 0.55;
    edges.renderOrder = mesh.renderOrder;
    for (const d of this.decalsOn.get(leaf.path) ?? []) this.paintDecal(d);
    this.view.dirty = true;
  }

  // The part kept under this path in view-style.json has another color (part-color.js).
  recolor(key) {
    for (const leaf of this.leaves.values()) {
      if (leaf.key !== key) continue;
      Object.assign(leaf, this.colors.look(key) ?? leaf.base);
      this.paint(leaf);
      // By its square: a part named "A / B" has the path of a part or group B in a group A.
      const square = [...this.list.children].find((r) => r.dataset.path === leaf.path && r.querySelector('.swatch'))?.querySelector('.swatch');
      if (square) this.dye(square, leaf);
    }
  }

  dye(square, leaf) {
    square.style.background = hex(leaf.color);
    if (leaf.key != null) square.title = `Color ${hex(leaf.color)}. Click: change it.`;
  }

  // The paths in this map of parts inside this one that aren't here now: it's a STEP file not read yet, or a
  // STEP part a preview made one STL. A part here whose own name starts the same is no part of it.
  within(leaf, map) { return [...map.keys()].filter((p) => p.startsWith(`${leaf.path} / `) && !this.leaves.has(p)); }

  set(leaves, state) {
    // Parts hidden with the eye stay hidden while the mouse is still on their row.
    this.justHid = state === 'hidden' ? new Set(leaves.map((l) => l.path)) : null;
    // The parts to come inside one take its new state, not the ones they had.
    for (const leaf of leaves) for (const p of this.within(leaf, this.kept)) this.kept.delete(p);
    // The eye has the last word: what the menu did to these parts before is no longer there to undo.
    // Nor what Isolate did: a part hidden by hand stays hidden at Unisolate.
    for (const records of [this.looks, this.isolation?.changed]) if (records) for (const leaf of leaves)
      for (const p of [leaf.path, ...this.within(leaf, records)]) records.delete(p);
    // All of them first: a part drawn at once tells the page how many are in sight.
    for (const leaf of leaves) leaf.state = state;
    for (const leaf of leaves) { this.paint(leaf); this.load(leaf); }
    this.draw();
    this.changed();
  }

  // The part a click would choose turns blue, one at a time; null: none.
  light(leaf) {
    if (this.lit === leaf) return;
    const was = this.lit;
    this.lit = leaf;
    if (was) this.paint(was);
    if (leaf) this.paint(leaf);
  }

  hover(leaves, on) {
    // By path: a hidden STEP file read on hover brings new parts that count as hovered too.
    this.hotSet = on && leaves.length ? new Set(leaves.map((l) => l.path)) : null;
    if (!on) this.justHid = null;
    for (const leaf of this.leaves.values()) this.paint(leaf);
    clearTimeout(this.peekWait);
    if (on && leaves.some((l) => l.state === 'hidden' && (!l.obj || this.later(l))))
      this.peekWait = setTimeout(() => { for (const leaf of leaves) if (leaf.state === 'hidden' && this.hotSet) this.load(leaf); }, PEEK_WAIT);
  }

  // The file of a STEP file's part, as [path, file], if a new version of it waits to be read.
  later(leaf) {
    if (!leaf.shape) return null;
    for (const [path, f] of this.files) if (f.later && leaf.path.startsWith(`${path} / `)) return [path, f];
    return null;
  }

  // A hidden part in the hovered row shows see-through, unless the eye hid it a moment ago.
  peeks(leaf) { return leaf.state === 'hidden' && this.isHot(leaf) && !this.justHid?.has(leaf.path); }

  // The part, or the STEP file it was read from, is in the hovered row.
  isHot(leaf) {
    if (!this.hotSet) return false;
    for (let p = leaf.path; p; p = p.includes(' / ') ? p.slice(0, p.lastIndexOf(' / ')) : '') if (this.hotSet.has(p)) return true;
    return false;
  }

  // ----- Isolate, Unisolate, Unisolate All (Fusion's, R22) -----
  // Isolate hides every part outside the targets with the real eye states, as Fusion does, and keeps
  // what it changed. Unisolate puts back what it changed, unless the eye changed it since: a part hidden
  // before stays hidden. One isolation at a time; a new one replaces it. Kept across a reload.
  // Unisolate All also brings back what Hide and See Through in the menu changed, and is there while either has something to undo.

  // Every row's node by path: groups, parts and decals.
  nodes() {
    const out = new Map();
    const walk = (list) => { for (const n of list) { out.set(n.path, n); if (n.children) walk(n.children); } };
    walk(this.tree);
    return out;
  }

  // A decal, or the group of decals: not a part, so nothing to isolate.
  isDecal(node) { return !node || !!node.decal || !!node.children?.some((c) => c.decal); }

  inTarget(path) { return !!this.isolation?.targets.some((t) => path === t || path.startsWith(`${t} / `)); }

  // This part stands for a target inside it: a STEP file not read yet, or a STEP part a preview made one STL.
  holdsTarget(path) { return !!this.isolation?.targets.some((t) => t.startsWith(`${path} / `)); }

  // These are what's isolated, and nothing else shows: Isolate would change nothing.
  wholeIsolation(paths) {
    const t = this.isolation?.targets;
    return !!t && t.length === new Set(paths).size && paths.every((p) => t.includes(p))
      && [...this.leaves.values()].every((l) => l.state === 'hidden' || this.inTarget(l.path) || this.holdsTarget(l.path));
  }

  // The STEP file not read yet that this path is a part of.
  unreadFileOf(path) {
    for (const l of this.leaves.values()) if (l.step && path.startsWith(`${l.path} / `)) return l;
    return null;
  }

  // The part that stands for this one while a preview has its whole STEP part as one STL.
  wholeOf(path) {
    for (const l of this.leaves.values()) if (!l.step && path.startsWith(`${l.path} / `)) return l;
    return null;
  }

  // What undoing these records (path → [before, after]) would set: { states: path → state for parts here, kept: path → state for parts
  // not here: inside a STEP file not read yet or drawn as one STL, or gone for a while, to apply when they come }.
  undoPlan(changed) {
    const states = new Map(), kept = new Map(), files = new Map();
    for (const [path, [before, after]] of changed) {
      const leaf = this.leaves.get(path);
      if (leaf) { if (leaf.state === after && before !== after) states.set(path, before); continue; }
      const f = this.unreadFileOf(path) ?? this.wholeOf(path);
      if (f) { if (!files.has(f)) files.set(f, []); files.get(f).push([path, before, after]); continue; }
      if (this.kept.get(path) === after) kept.set(path, before);
    }
    for (const [f, list] of files) {
      // A file shown, still being read or failed: its parts take back their states when it's read,
      // unless the eye changed one since (on the file itself, it dropped what was kept for its parts).
      if (f.state !== 'hidden') {
        for (const [p, before, after] of list) if (this.kept.get(p) === after) kept.set(p, before);
        continue;
      }
      // A file still hidden: its parts get their states back when it's read, and it's read if one was on.
      // Shown, its parts would all take its state: the ones Isolate left alone keep theirs too.
      for (const p of this.within(f, this.kept)) kept.set(p, this.kept.get(p));
      for (const [p, before] of list) kept.set(p, before);
      if (list.some(([, b]) => b !== 'hidden') && (states.get(f.path) ?? 'hidden') === 'hidden')
        states.set(f.path, !f.step && list.every(([, b]) => b === 'ghost') ? 'ghost' : 'shown');
    }
    return { states, kept };
  }

  // Sets these states at once (path → state), and the states kept for parts not read yet.
  change(states, keep = new Map()) {
    this.justHid = null;
    for (const leaf of this.setStates(states, keep)) { this.paint(leaf); this.load(leaf); }
    this.draw();
    this.changed();
  }

  // The states alone; the parts that changed come back, to be painted and loaded.
  setStates(states, keep) {
    const moved = [];
    for (const [path, state] of states) {
      const leaf = this.leaves.get(path);
      if (!leaf || leaf.state === state) continue;
      // The parts to come inside it take its new state, as with the eye (set()).
      for (const p of this.within(leaf, this.kept)) this.kept.delete(p);
      leaf.state = state;
      moved.push(leaf);
    }
    for (const [p, state] of keep) this.kept.set(p, state);
    return moved;
  }

  isolate(paths) {
    const nodes = this.nodes();
    const leavesOf = (node) => (node.children ? node.children.flatMap(leavesOf) : [node]);
    const targets = [...new Set(paths)].filter((p) => nodes.has(p) && !this.isDecal(nodes.get(p)) && leavesOf(nodes.get(p)).length);
    this.picks.clear();
    if (!targets.length) { this.draw(); return; }
    const { states, kept } = this.startIsolation(targets);
    this.change(states, kept);
  }

  // The isolation of these rows, and the states it sets (as undoPlan's).
  startIsolation(targets) {
    const nodes = this.nodes();
    const leavesOf = (node) => (node.children ? node.children.flatMap(leavesOf) : [node]);
    // Worked out from the states as Unisolate would leave them, and set once: a part in both the old
    // isolation and the new one never shows for a moment, and a hidden STEP file isn't read for nothing.
    const undo = this.isolation ? this.undoPlan(this.isolation.changed) : { states: new Map(), kept: new Map() };
    const base = (l) => undo.states.get(l.path) ?? l.state;
    const states = new Map(undo.states), changed = new Map(), inside = new Set();
    for (const t of targets) {
      const ls = leavesOf(nodes.get(t));
      for (const l of ls) inside.add(l);
      // A target with every part hidden is shown, so each target shows.
      // A STEP file not read yet shows all its parts, not the hidden states kept for them.
      if (ls.every((l) => base(l) === 'hidden')) for (const l of ls) {
        states.set(l.path, 'shown');
        changed.set(l.path, ['hidden', 'shown']);
        for (const p of this.within(l, undo.kept)) undo.kept.delete(p);
      }
    }
    const kept = new Map([...this.kept, ...undo.kept]);
    for (const l of this.leaves.values()) {
      if (inside.has(l) || base(l) === 'hidden') continue;
      states.set(l.path, 'hidden');
      changed.set(l.path, [base(l), 'hidden']);
      // Hidden, it drops the states kept for the parts to come inside it: they go in the record.
      for (const p of this.within(l, kept)) { changed.set(p, [kept.get(p), 'hidden']); undo.kept.delete(p); }
    }
    // A part gone for a while comes back hidden, unless it's in a target.
    for (const [p, s] of kept) {
      if (s === 'hidden' || changed.has(p) || this.unreadFileOf(p) || targets.some((t) => p === t || p.startsWith(`${t} / `))) continue;
      changed.set(p, [s, 'hidden']);
      undo.kept.set(p, 'hidden');
    }
    this.isolation = { targets, changed };
    return { states, kept: undo.kept };
  }

  unisolate() {
    if (!this.isolation) return;
    const undo = this.undoPlan(this.isolation.changed);
    this.isolation = null;
    this.picks.clear();
    this.change(undo.states, undo.kept);
  }

  canUnisolateAll() {
    if (this.isolation) return true;
    const { states, kept } = this.undoPlan(this.looks);
    return states.size + kept.size > 0;
  }

  // The isolation first: a part hidden with Hide and then isolated goes back to hidden, and then shows.
  unisolateAll() {
    this.unisolate();
    const undo = this.undoPlan(this.looks);
    this.looks.clear();
    this.picks.clear();
    this.change(undo.states, undo.kept);
  }

  // After apply(): a STEP file was read, so what was recorded for it goes to its parts, which took its state.
  splitRecords(changed) {
    const nodes = this.nodes();
    const leavesOf = (node) => (node.children ? node.children.flatMap(leavesOf) : [node]);
    for (const [path, r] of [...changed]) {
      const node = nodes.get(path);
      if (!node?.children || this.leaves.has(path)) continue;
      // A part with a state of its own kept from before has none of this: it was so already.
      for (const l of leavesOf(node)) if (!changed.has(l.path) && !this.fromMemory.has(l.path)) changed.set(l.path, [...r]);
      changed.delete(path);
    }
  }

  // After apply(), while isolated. A part new to the tree outside the targets is hidden too, or hidden again if
  // it was before (a Customizer preview dropped it for a while). Parts back from a reload keep the
  // states they were saved with. A target not here is waited for, never dropped: while none is in the tree
  // the other parts show as before the isolation, not an empty view, and once one is back it's isolated again.
  keepIsolated(fresh) {
    const iso = this.isolation, { changed } = iso;
    this.splitRecords(changed);
    const nodes = this.nodes(), here = iso.targets.filter((t) => nodes.has(t));
    if (iso.away) {
      if (!here.length) return;
      const { states, kept } = this.startIsolation(here);
      this.isolation.targets = iso.targets;
      this.setStates(states, kept);
      return;
    }
    if (!here.length && ![...this.leaves.keys()].some((p) => this.holdsTarget(p))) {
      const undo = this.undoPlan(changed);
      this.setStates(undo.states, undo.kept);
      Object.assign(iso, { changed: new Map(), away: true });
      return;
    }
    for (const path of fresh) {
      const leaf = this.leaves.get(path);
      if (!leaf || this.fromMemory.has(path)) continue;
      const r = changed.get(path);
      if (r) leaf.state = r[1];          // a target too: one the project hides comes back as Isolate showed it
      else if (!this.inTarget(path) && !this.holdsTarget(path) && leaf.state !== 'hidden') { changed.set(path, [leaf.state, 'hidden']); leaf.state = 'hidden'; }
    }
  }

  unpick() { if (this.picks.size) { this.picks.clear(); this.draw(); } }

  // Hidden by Isolate: by its record, or for a STEP file not read yet or drawn as one STL, by the records of its parts.
  // A record of a part hidden before ([hidden, hidden]) doesn't count.
  hiddenByIsolate(l) {
    if (l.state !== 'hidden') return false;
    const { changed } = this.isolation;
    const by = (r) => r[0] !== 'hidden' && r[1] === 'hidden';
    if (changed.has(l.path)) return by(changed.get(l.path));
    return [...changed].some(([p, r]) => p.startsWith(`${l.path} / `) && by(r));
  }

  // Hide and See Through in the right-click menus: what the eye does, straight to that state, with
  // the eye's picture of it. The eye in the list brings a part back, and so does Unisolate All.
  // See Through only changes parts that are shown: one hidden in a group stays hidden. No item when it would change nothing.
  lookItems(paths) {
    const leaves = () => {
      const nodes = this.nodes();
      const leavesOf = (node) => (node.children ? node.children.flatMap(leavesOf) : [node]);
      return [...new Set(paths.flatMap((p) => (nodes.has(p) ? leavesOf(nodes.get(p)) : [])))];
    };
    const now = leaves(), items = [];
    if (now.some((l) => l.state !== 'hidden')) items.push({ label: 'Hide', icon: EYE.hidden, run: () => this.look(leaves(), 'hidden') });
    if (now.some((l) => l.state === 'shown')) items.push({ label: 'See Through', icon: EYE.ghost, run: () => this.look(leaves().filter((l) => l.state === 'shown'), 'ghost') });
    return items;
  }

  // Sets these parts to a state from the menu, and records what Unisolate All goes back to.
  look(leaves, to) {
    this.picks.clear();
    const was = new Map();
    // inner: a part to come inside one set: it takes the new state, so its own is noted even when it's the same.
    const record = (path, state, inner = false) => {
      const old = this.looks.get(path);
      const before = old?.[1] === state ? old[0] : state;      // made see-through, then hidden: back to how it was first
      if (inner || before !== to) was.set(path, [before, to]);
    };
    for (const l of leaves) {
      const r = this.isolation?.changed.get(l.path);
      if (l.state === to) {
        // One Isolate hid is hidden by Hide from now on, so it stays hidden at Unisolate.
        if (r?.[1] === to) record(l.path, r[0]);
        else if (this.looks.has(l.path)) was.set(l.path, this.looks.get(l.path));
        const { changed } = this.isolation ?? {};
        if (changed) for (const p of this.within(l, changed)) record(p, changed.get(p)[0], true);
        continue;
      }
      // A part only Isolate shows goes back to hidden with it.
      record(l.path, r?.[1] === l.state ? r[0] : l.state);
      // Set, it drops the states kept for the parts to come inside it.
      for (const p of this.within(l, this.kept)) record(p, this.kept.get(p), true);
    }
    this.set(leaves, to);
    for (const [p, r] of was) this.looks.set(p, r);
    this.changed();
  }

  // The commands for a row's right-click. The paths are looked up when one is clicked: the rows are
  // drawn again on each load.
  rowMenu(path) {
    const node = this.nodes().get(path);
    const part = !this.isDecal(node);
    const paths = part && this.picks.has(path) ? [...this.picks] : [path];
    const items = [];
    if (part && !this.wholeIsolation(paths)) items.push({ label: 'Isolate', run: () => this.isolate(paths) });
    if (part) items.push(...this.lookItems(paths));
    if (part && this.inTarget(path)) items.push({ label: 'Unisolate', run: () => this.unisolate() });
    if (this.canUnisolateAll()) items.push({ label: 'Unisolate All', run: () => this.unisolateAll() });
    return items;
  }

  // The commands for a right-click in the 3D view, on this part or on empty space (null).
  viewMenu(leaf) {
    const items = [];
    if (leaf && this.leaves.get(leaf.path) === leaf && !this.wholeIsolation([leaf.path])) items.push({ label: 'Isolate', run: () => this.isolate([leaf.path]) });
    if (leaf) items.push(...this.lookItems([leaf.path]));
    if (this.canUnisolateAll()) items.push({ label: 'Unisolate All', run: () => this.unisolateAll() });
    return items;
  }

  // ----- what the note needs -----
  states() {
    const out = { shown: [], see_through: [], hidden: [] };
    for (const leaf of this.leaves.values()) out[leaf.state === 'ghost' ? 'see_through' : leaf.state].push(leaf.path);
    return out;
  }

  versions() {          // the file version each mesh on screen came from
    const out = {};
    for (const leaf of this.leaves.values()) if (leaf.obj) out[leaf.stl ?? leaf.file] = leaf.meshV;
    return out;
  }

  // ----- the tree in the panel -----
  // The part under the mouse in the 3D view: its row and the rows of the groups it's in get a dotted
  // underline, so its place in the tree shows. A folded group is as far as it goes. null clears it.
  trace(path) {
    if (path === this.traced) return;
    this.traced = path;
    this.markTraced();
  }

  markTraced() {
    const p = this.traced;
    for (const r of this.list.children) r.classList.toggle('traced', !!p && (p === r.dataset.path || p.startsWith(`${r.dataset.path} / `)));
  }

  drawSoon() {                         // draw() once, before the next frame
    this.drawWait ||= requestAnimationFrame(() => this.draw());
  }

  draw() {
    cancelAnimationFrame(this.drawWait);
    this.drawWait = 0;
    const rows = [];
    const hotLeaves = new Map();
    const leavesOf = (node) => (node.children ? node.children.flatMap(leavesOf) : [node]);
    const stateOf = (leaves) => (leaves.every((l) => l.state === leaves[0].state) ? leaves[0].state : 'mixed');
    const row = (node, depth) => {
      const el = document.createElement('div');
      el.className = 'row';
      el.style.paddingLeft = `${depth * 16}px`;
      const leaves = leavesOf(node);
      const state = stateOf(leaves);
      const eye = document.createElement('button');
      eye.className = `eye ${state}`;
      eye.innerHTML = EYE[state];
      eye.title = `${SAY[state]}. Click: ${SAY[NEXT[state]].toLowerCase()}.`;
      eye.onclick = () => this.set(leaves, NEXT[state]);
      el.append(eye);
      if (node.decal) {                // a decal shows its picture where a part shows its colour
        const pic = Object.assign(document.createElement('img'), { className: 'thumb', alt: '' });
        if (!node.given) pic.src = fileUrl(node.image, node.v);
        el.append(pic);
      } else if (!node.children) {
        // A STEP file not read yet has no color to change: the parts inside it have their own.
        const sw = document.createElement(node.key != null ? 'button' : 'span');
        sw.className = 'swatch';
        this.dye(sw, node);
        if (node.key != null) sw.onclick = (e) => { if (!(MAC ? e.metaKey : e.ctrlKey)) this.colors.open(node, sw); };
        el.append(sw);
      }
      const name = document.createElement('span');
      // A decal's row greys out while its part is hidden: it isn't drawn then.
      const partHidden = node.decal && this.leaves.get(node.part)?.state === 'hidden';
      name.className = `name ${state}${partHidden ? ' hidden' : ''}`;
      name.textContent = node.children ? `${node.says} (${leaves.length})` : node.decal ? `${node.says} · on ${this.called(node.part)}` : node.says;
      const isolated = !node.decal && this.isolation && leaves.length > 0 && leaves.every((l) => this.hiddenByIsolate(l));
      const called = this.called(node.path);         // its own name too, when it differs: the one in the files
      name.title = [called, called !== node.path && node.path, partHidden && `${this.called(node.part)} is hidden, so its decal is too`, node.decal && node.tex?.stretch, isolated && 'Hidden by Isolate'].filter(Boolean).join('\n');
      el.append(name);
      if (node.decal) el.append(Object.assign(document.createElement('span'), { className: 'note', textContent: 'decal' }));
      if (node.children) {             // after the name, so the list needs no empty column on the left
        const fold = document.createElement('button');
        fold.className = 'fold';
        fold.textContent = this.folded.has(node.path) ? '▸' : '▾';
        fold.title = this.folded.has(node.path) ? 'Open the group' : 'Fold the group';
        fold.onclick = () => {
          if (this.folded.has(node.path)) this.folded.delete(node.path);
          else {
            this.folded.add(node.path);
            for (const p of this.picks) if (p.startsWith(`${node.path} / `)) this.picks.delete(p);     // out of sight, not picked
          }
          this.draw();
        };
        el.append(fold);
      }
      // A declared fit: two parts drawn pressing into each other on purpose (a press fit, arms that bend
      // round a post), so the overlap in the view is the design, not a clash.
      if (node.head) for (const f of this.data?.fits ?? []) {
        const other = f.parts?.[0] === node.name ? f.parts[1] : f.parts?.[1] === node.name ? f.parts[0] : null;
        if (other != null) el.append(Object.assign(document.createElement('span'), { className: 'note', textContent: `fits ${this.heads.get(other) ?? other}`,
          title: `Drawn ${f.mm} mm into ${this.heads.get(other) ?? other} on purpose: a press fit, or a part that bends when they go together` }));
      }
      if (node.loading) el.append(Object.assign(document.createElement('span'), { className: 'note', textContent: typeof node.loading === 'string' ? node.loading : 'loading…' }));
      if (node.error) el.append(Object.assign(document.createElement('span'), { className: 'bad', textContent: '!', title: node.error }));
      if (!node.children && node.state === 'hidden' && node.size > BIG && !node.obj)
        el.append(Object.assign(document.createElement('span'), { className: 'note', textContent: `${Math.round(node.size / 1e6)} MB`, title: `Big file (${Math.round(node.size / 1e6)} MB): click to show` }));
      el.dataset.path = node.path;
      el.classList.toggle('picked', this.picks.has(node.path));
      // ⌘-click (Ctrl-click on a PC) picks rows to isolate together, as in Fusion; a plain click lets go.
      el.onclick = (e) => {
        const add = MAC ? e.metaKey : e.ctrlKey;
        if (e.target.closest(add ? 'button:not(.swatch)' : 'button')) return;
        this.answers = [this.answers?.[1], false];      // whether the last click, and this one, chose the part to look inside
        if (!add && this.onRow?.(node.decal ? [this.leaves.get(node.part)] : leaves)) { this.answers[1] = true; return; }
        if (!add || this.isDecal(node)) { this.unpick(); return; }
        if (this.picks.has(node.path)) this.picks.delete(node.path); else this.picks.add(node.path);
        this.draw();
      };
      el.oncontextmenu = (e) => {
        e.preventDefault();
        if (!this.picks.has(node.path)) this.unpick();
        openMenu(e.clientX, e.clientY, this.rowMenu(node.path));
      };
      el.onmouseenter = () => { this.hotRow = node.path; this.hover(leaves, true); };
      el.onmouseleave = () => { this.hotRow = null; this.hover(leaves, false); };
      el.ondblclick = (e) => {          // fills the view with the part, or with all the parts in a group
        if (e.target.closest('button') || (MAC ? e.metaKey : e.ctrlKey)) return;      // two picks, not a double-click
        getSelection().removeAllRanges();
        if (this.answers?.[0]) return;     // its first click chose the part to look inside
        this.view.fitTo(leaves.map((l) => l.obj).filter(Boolean));
      };
      rows.push(el);
      hotLeaves.set(node.path, leaves);
      if (node.children && !this.folded.has(node.path)) for (const c of node.children) row(c, depth + 1);
    };
    for (const node of this.tree) row(node, 0);
    this.list.replaceChildren(...rows);
    this.markTraced();
    // The new rows never heard the mouse come in. Keep the hover if the mouse is still on the same
    // row, with its parts as they are now (a STEP file read brings new ones); else drop it.
    if (!this.hotSet) return;
    const under = this.mouse && document.elementFromPoint(...this.mouse)?.closest('.row');
    const keep = under && under.dataset.path === this.hotRow && hotLeaves.get(this.hotRow);
    if (keep) this.hover(keep, true);
    else { this.hotRow = null; this.hover([], false); }
  }
}
