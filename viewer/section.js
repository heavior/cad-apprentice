// Section view: one plane cuts the shown model open, and the cut faces are filled (README § Section
// view). Unlocked, the plane stays on the screen and the model turns under it (or, with "Move the
// plane" ticked, a turn moves the plane and the model stays). Locked, it belongs to the model.
// The controls are in section-bar.js; view.cut is this, for picking and pictures.
//
// The plane is a turn (a quaternion) and a distance from the model's origin along its normal, the
// turn's Z. The normal points to the removed side: a point p is cut away when normal · p > distance.
import * as THREE from 'three';

const MOVE_END = 150;              // ms without a change that end a move of the plane
const NEAR = 0.005, FAR = 0.995;   // how much of the depth the slider reaches
const TOUCH = 1e-4;                // mm: a part no more than this past the plane isn't cut by it
const SAME = 1e4;                  // points closer than 1/SAME mm are one point
const NEXT = 0.45;                 // a point this far from the middle of its cell may match one in the next cell
const AT_ONCE = 60000;             // a mesh with more corners is checked in slices, not in one go
const SLICE = 8, BUDGET = 50;      // ms a frame gives to the slices, and to the checks made in one go
const MANY = 2 ** 23;             // unmatched edges: past this the mesh is taken as open (a Map holds 2 ** 24)
const FAR_OFF = 1e20;              // mm: past any model
const HATCH = 8;                   // px between the hatch lines of a cut face
const Z = new THREE.Vector3(0, 0, 1);
const OVER = new THREE.Quaternion(1, 0, 0, 0);     // half a turn about X: the plane seen from its other side
const HERE = [0];
const nums = (a, n) => Array.isArray(a) && a.length === n && a.every(Number.isFinite);
// Whether a part's ends are measured along this normal, but for the last digits a slider step changes.
const along = (k, n) => !!k.along && k.along.distanceToSquared(n) < 1e-24;
const solidOf = (leaf) => leaf.obj?.children.find((o) => o.userData.solid);

// Whether a mesh is closed: with its points matched, as many triangles run along each edge one way as
// the other, so none is missing and none faces the wrong way. Only a closed part has an inside, so only
// that one gets a filled cut face. step(ms) works that long at most; closed is null until it's done.
class ClosedCheck {
  constructor(geom) {
    this.pos = geom.attributes.position.array;
    this.index = geom.index?.array ?? null;
    this.n = this.index ? this.index.length : this.pos.length / 3;
    this.n -= this.n % 3;
    this.closed = null;
    this.points = this.pos.length / 3;
    let size = 16;
    while (size < this.points * 2) size *= 2;
    this.table = new Int32Array(size).fill(-1);    // a hash table of the points, by their place
    this.id = new Int32Array(this.points);
    this.odd = new Map();                          // edge → how many more triangles so far run along it one way than the other
    this.at = 0;
    this.t = 0;
  }

  step(ms) {
    const end = performance.now() + ms, { pos, table, id } = this, mask = table.length - 1;
    const r = (i) => Math.round(pos[i] * SAME);
    // The slot of the point in a cell, or the free one it would go to.
    const slot = (x, y, z) => {
      let h = (Math.imul(x | 0, 73856093) ^ Math.imul(y | 0, 19349663) ^ Math.imul(z | 0, 83492791)) & mask;
      for (let j; (j = table[h]) >= 0; h = (h + 1) & mask) if (r(3 * j) === x && r(3 * j + 1) === y && r(3 * j + 2) === z) break;
      return h;
    };
    // Two corners a hair apart can lie on both sides of a cell's edge.
    const near = (i, c) => { const v = pos[i] * SAME - c; return v > NEXT ? [0, 1] : v < -NEXT ? [0, -1] : HERE; };
    while (this.at < this.points) {
      for (let k = 0; k < 4096 && this.at < this.points; k++, this.at++) {
        const i = this.at, x = r(3 * i), y = r(3 * i + 1), z = r(3 * i + 2);
        const own = slot(x, y, z);
        let j = table[own];
        if (j < 0) {
          const nx = near(3 * i, x), ny = near(3 * i + 1, y), nz = near(3 * i + 2, z);
          for (const a of nx) for (const b of ny) for (const c of nz) if (j < 0 && (a || b || c)) j = table[slot(x + a, y + b, z + c)];
          if (j < 0) j = table[own] = i;
        }
        id[i] = id[j] = j === i ? i : id[j];
      }
      if (performance.now() > end) return;
    }
    const p = (k) => id[this.index ? this.index[k] : k];
    while (this.t < this.n) {
      for (let k = 0; k < 4096 && this.t < this.n; k++, this.t += 3) {
        const v = [p(this.t), p(this.t + 1), p(this.t + 2)];
        for (let e = 0; e < 3; e++) {
          const a = v[e], b = v[(e + 1) % 3];
          if (a === b) continue;
          const key = Math.min(a, b) * this.points + Math.max(a, b), sum = (this.odd.get(key) ?? 0) + (a < b ? 1 : -1);
          if (sum) this.odd.set(key, sum); else this.odd.delete(key);
        }
      }
      if (this.odd.size > MANY) break;
      if (performance.now() > end) return;
    }
    this.closed = this.n > 0 && !this.odd.size;
    this.pos = this.index = this.table = this.id = this.odd = null;
  }
}

// A cut face: the part's color with diagonal lines, one screen px wide, so it reads as a cut.
const CAP_FRAGMENT = `uniform vec3 color; uniform vec3 line; uniform float dpr;
  void main() {
    float h = mod(gl_FragCoord.x + gl_FragCoord.y, ${HATCH}.0 * dpr);
    gl_FragColor = vec4(h < dpr ? line : color, 1.0);
    #include <colorspace_fragment>
  }`;
const PLAIN_VERTEX = 'void main() { gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }';
const PUSHED = { polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 4 };    // as the parts' own faces (parts.js)

// The stencil's part in filling a cut: every back face the cut leaves adds one, every front face
// takes one, so what isn't zero is inside the part where the plane crosses it.
const counter = (planes, side, op) => new THREE.MeshBasicMaterial({ side, clippingPlanes: planes, colorWrite: false, depthWrite: false, depthTest: false,
  stencilWrite: true, stencilFunc: THREE.AlwaysStencilFunc, stencilFail: op, stencilZFail: op, stencilZPass: op });
const FILL = { side: THREE.DoubleSide, stencilWrite: true, stencilRef: 0, stencilFunc: THREE.NotEqualStencilFunc,
  stencilFail: THREE.ReplaceStencilOp, stencilZFail: THREE.ReplaceStencilOp, stencilZPass: THREE.ReplaceStencilOp };

// Draws what comes next only where the box is on the screen: the sheet that fills a part's cut is as
// big as the whole model, and hundreds of them would be as many full screens to paint.
const port = new THREE.Vector4(), frame = new THREE.Vector4(), corner = new THREE.Vector3();
function within(renderer, camera, box) {
  renderer.getCurrentViewport(port);
  let left = Infinity, low = Infinity, right = -Infinity, high = -Infinity;
  for (let i = 0; i < 8; i++) {
    corner.set(i & 1 ? box.max.x : box.min.x, i & 2 ? box.max.y : box.min.y, i & 4 ? box.max.z : box.min.z).project(camera);
    left = Math.min(left, corner.x); right = Math.max(right, corner.x);
    low = Math.min(low, corner.y); high = Math.max(high, corner.y);
  }
  const px = (v, size) => ((THREE.MathUtils.clamp(v, -1, 1) + 1) / 2) * size;
  const x = Math.floor(px(left, port.z)) - 1, y = Math.floor(px(low, port.w)) - 1;       // a pixel more on each side
  frame.set(port.x + x, port.y + y, Math.ceil(px(right, port.z)) + 1 - x, Math.ceil(px(high, port.w)) + 1 - y);
  renderer.state.scissor(frame);
  renderer.state.setScissorTest(true);
}
const onlyThere = (cap, k) => {
  cap.onBeforeRender = (renderer, scene, camera) => within(renderer, camera, k.box);
  cap.onAfterRender = (renderer) => renderer.state.setScissorTest(false);
};

export class Section {
  // changed: called when the plane or what it cuts changed. toast(text). write(): puts the page's memory
  // in the browser's store now; false when the browser refuses.
  constructor(view, parts, { changed = () => {}, toast = () => {}, write = () => true } = {}) {
    Object.assign(this, { view, parts, changed, toast, write });
    this.mode = 'off';               // 'off', 'unlocked' or 'locked'
    this.saved = null;               // the plane kept in the project's memory: { distance, turn }
    this.moveOn = false;             // "Move the plane": unlocked, a turn moves the plane and not the view
    this.lo = this.hi = 0;           // where the shown parts start and end along the normal
    this.onShow = null;              // the bar's update
    this.live = null;                // after a reload with a comment open: the plane its picture shows
    // The plane while it follows the camera: its turn and distance as seen from the view's middle…
    this.turnIn = new THREE.Quaternion();
    this.offset = 0;
    // …and while it belongs to the model.
    this.turnAt = new THREE.Quaternion();
    this.distanceAt = 0;

    this.clip = new THREE.Plane();   // three.js keeps the side its normal points to: the other way round
    this.planes = [this.clip];
    this.keep = [new THREE.Plane(Z.clone(), FAR_OFF)];     // cuts nothing off, and…
    this.drop = [new THREE.Plane(Z.clone(), -FAR_OFF)];    // …everything: for the parts on one side of the plane
    this.over = new THREE.Plane();
    this.overlay = [this.over];      // a hair on the removed side: for what is drawn on the parts' faces (measure.js)
    this.slack = 0;                  // mm: how far short of the plane the cut is drawn, for the graphics card's rounding
    this.spent = 0;                  // ms this frame gave to checks made in one go
    this.known = new Map();          // leaf → what was last measured and drawn of it
    this.checks = new WeakMap();     // geometry → its ClosedCheck
    this.waiting = [];
    this.key = '';
    this.movedAt = 0;                // when the plane last moved with the view; 0: at rest
    this.stale = false;
    this.loose = false;              // the view or a turn moved the plane, which may have left the model

    this.group = new THREE.Group();
    this.group.visible = false;
    view.scene.add(this.group);
    this.quad = new THREE.PlaneGeometry(1, 1);
    this.countBack = counter(this.planes, THREE.BackSide, THREE.IncrementWrapStencilOp);
    this.countFront = counter(this.planes, THREE.FrontSide, THREE.DecrementWrapStencilOp);
    this.sheet = this.makeSheet();
    this.group.add(this.sheet);
    this.size = 1;
    this.middle = new THREE.Vector3();
    view.cut = this;
  }

  // The plane as people see it: a see-through square with an outline, solid when locked and dashed
  // when not. Drawn after the parts; its face lies behind the cut faces, so they keep their color.
  makeSheet() {
    const accent = getComputedStyle(document.documentElement).getPropertyValue('--accent').trim() || '#1971c2';
    const g = new THREE.Group();
    const face = new THREE.Mesh(this.quad, new THREE.MeshBasicMaterial({ color: accent, transparent: true, opacity: 0.1, side: THREE.DoubleSide,
      depthWrite: false, polygonOffset: true, polygonOffsetFactor: 2, polygonOffsetUnits: 16 }));
    const line = new THREE.BufferGeometry().setFromPoints([[-1, -1], [1, -1], [1, 1], [-1, 1], [-1, -1]].map(([x, y]) => new THREE.Vector3(x / 2, y / 2, 0)));
    this.solid = new THREE.Line(line, new THREE.LineBasicMaterial({ color: accent }));
    this.dashed = new THREE.Line(line, new THREE.LineDashedMaterial({ color: accent, dashSize: 0.025, gapSize: 0.018 }));
    this.dashed.computeLineDistances();
    g.add(face, this.solid, this.dashed);
    for (const o of g.children) o.renderOrder = 3;
    g.matrixAutoUpdate = false;
    return g;
  }

  // ----- the plane -----
  get on() { return this.mode !== 'off'; }
  get follows() { return this.mode === 'unlocked' && !this.moveOn; }     // it stays on the screen
  get holdsTurns() { return this.mode === 'unlocked' && this.moveOn; }   // a turn is the plane's
  get turned() { return this.follows ? this.view.camera.quaternion.clone().multiply(this.turnIn) : this.turnAt.clone(); }
  get normal() { return Z.clone().applyQuaternion(this.turned); }
  get distance() { return this.follows ? this.normal.dot(this.view.target) + this.offset : this.distanceAt; }
  get depth() { return this.hi - this.distance; }     // from the near end of the removed side, mm
  get span() { return this.hi - this.lo; }
  get flat() { return !(this.span > 2 * TOUCH); }     // nothing to go through: a flat sheet seen square on

  // Puts the plane at a turn and a distance in the model, whichever way it is kept now.
  put(turn, distance) {
    if (this.follows) {
      this.turnIn.copy(this.view.camera.quaternion).invert().multiply(turn);
      this.offset = distance - Z.clone().applyQuaternion(turn).dot(this.view.target);
    } else {
      this.turnAt.copy(turn);
      this.distanceAt = distance;
    }
  }

  // Changes how the plane is held (change()) without moving it.
  hold(change) {
    this.view.endLook();
    const turn = this.turned, distance = this.distance;
    change();
    this.put(turn, distance);
  }

  // The view's middle is about to go from one point to another with the picture unchanged (along the
  // line of sight, or with the canvas): the plane stays where it is in the model.
  slide(from, to) { if (this.follows) this.offset -= this.normal.dot(to.clone().sub(from)); }

  // ----- what the person does -----
  get ready() { return this.parts.leaves.size > 0 && [...this.parts.leaves.values()].some((l) => l.obj); }

  toggle() {
    if (this.on) this.off();
    else if (this.ready) this.start();
  }

  // What a turn or a view key did to the plane, taken now and not when the view rests: what is set or
  // saved next counts from where the model starts and ends this way round.
  rest() {
    if (!this.on) return;
    const over = this.loose || this.planeKey() !== this.key;
    if (!over && !this.stale) return;
    this.look();
    this.range();
    if (over) this.stay();
  }

  // On again: the saved plane, locked; else a new one, facing the person, through the middle.
  start() {
    if (this.saved) {
      this.mode = 'locked';
      this.back(this.saved);
      this.toast('Saved plane back');
      this.refresh();
    } else this.fresh();
  }

  // A move may not have come to rest yet: the saved plane goes where it got to.
  catchUp() {
    this.rest();
    if (this.mode === 'unlocked') this.keepSaved();
  }

  off() {
    this.catchUp();
    this.mode = 'off';
    this.live = null;
    this.undress();
    this.refresh();
  }

  fresh() {
    this.view.endLook();
    this.mode = 'unlocked';
    this.put(this.view.camera.quaternion, 0);
    this.look();
    this.range();
    this.put(this.view.camera.quaternion, (this.lo + this.hi) / 2);
    this.refresh();
  }

  lock() {
    if (this.mode !== 'unlocked') return;
    const first = !this.saved;
    this.view.endLook();
    this.rest();
    this.hold(() => { this.mode = 'locked'; });
    this.store();
    this.refresh();
    if (first) this.toast(this.write() ? 'Plane saved' : "Plane locked. This browser won't keep it after a reload");
  }

  unlock() {
    if (this.mode !== 'locked') return;
    this.hold(() => { this.mode = 'unlocked'; });
    this.refresh();
  }

  // The other side goes. The cut stays in place.
  flip() {
    if (!this.on) return;
    this.rest();
    this.put(this.turned.multiply(OVER), -this.distance);
    this.keepSaved();
    this.refresh();
  }

  // Forgets the saved plane and starts a new one, facing the person.
  reset() {
    if (!this.on) return;
    this.saved = null;
    this.fresh();
    this.toast('New plane, not saved');
  }

  // How deep the cut goes, mm from the near end.
  setDepth(mm) {
    this.rest();
    if (!this.on || this.flat || !Number.isFinite(mm)) return;
    const depth = THREE.MathUtils.clamp(mm, NEAR * this.span, FAR * this.span);
    this.put(this.turned, this.hi - depth);
    this.keepSaved();
    this.refresh();
  }

  // The slider's place, 0 to 1, and back.
  get slider() { return this.span > 0 ? THREE.MathUtils.clamp((this.depth / this.span - NEAR) / (FAR - NEAR), 0, 1) : 0; }
  setSlider(v) { this.rest(); this.setDepth((NEAR + (FAR - NEAR) * v) * this.span); }

  // "Move the plane" on or off: the plane stays where it is.
  setMove(on) {
    this.hold(() => { this.moveOn = on; });
    this.onShow?.();
  }

  // A turn of the plane by itself, about the sheet's middle; one move turns about one point.
  turn(q) {
    this.pin ??= this.sheetMiddle();
    const turn = this.turned.premultiply(q);
    this.put(turn, Z.clone().applyQuaternion(turn).dot(this.pin));
    this.view.dirty = true;
  }

  // ----- what the page remembers -----
  store() { this.saved = { distance: this.distance, turn: this.turned.toArray() }; }
  keepSaved() { if (this.saved) this.store(); }

  // The plane from the page's memory.
  back(m) { this.put(new THREE.Quaternion().fromArray(m.turn).normalize(), m.distance); }

  // commenting: its picture shows the plane, so an unsaved one is kept too until the comment closes.
  memory(commenting) {
    if (!this.on && !this.saved) return undefined;
    const live = commenting && this.on ? { turn: this.turned.toArray(), distance: this.distance, locked: this.mode === 'locked' } : undefined;
    return { on: this.on, saved: this.saved, live };
  }

  recall(m) {
    const plane = (p) => (p && nums(p.turn, 4) && Math.hypot(...p.turn) > 0.5 && Number.isFinite(p.distance) ? p : null);
    if (!m || typeof m !== 'object') return;
    const s = plane(m.saved);
    if (s) this.saved = { distance: s.distance, turn: new THREE.Quaternion().fromArray(s.turn).normalize().toArray() };
    this.live = m.on === true ? plane(m.live) : null;
    if (this.live) { this.mode = this.live.locked === true ? 'locked' : 'unlocked'; this.back(this.live); }
    else if (m.on === true && this.saved) { this.mode = 'locked'; this.back(this.saved); }
    this.refresh();
  }

  // The view got the place its comment was drawn at: the plane goes back to its own place in the model.
  settle() {
    if (this.live && this.on) this.back(this.live);
    this.live = null;
    this.refresh();
  }

  // ----- what it cuts -----
  // Takes the parts as they are: which are here, shown or see-through, and where. true when
  // something changed since the last time; moved: only their places did.
  look() {
    let changed = false, moved = false;
    for (const leaf of this.known.keys()) if (!leaf.obj || this.parts.leaves.get(leaf.path) !== leaf) { this.forget(leaf); changed = true; }
    let order = 0;
    for (const leaf of this.parts.leaves.values()) {
      order++;
      const mesh = solidOf(leaf);
      if (!mesh) continue;
      let k = this.known.get(leaf);
      if (!k || k.mesh !== mesh) {
        const drawn = k?.drawn ?? null;            // a new version of the part: as the last one until it's checked
        if (k) this.forget(leaf);
        this.known.set(leaf, k = { mesh, drawn, state: leaf.state, matrix: mesh.matrixWorld.clone(), along: null, box: null, lo: 0, hi: 0 });
        changed = true;
      }
      k.order = order;               // of cut faces in one place, the last in the list is the one in sight
      if (k.state !== leaf.state) { k.state = leaf.state; changed = true; }
      if (!k.matrix.equals(mesh.matrixWorld)) { k.matrix.copy(mesh.matrixWorld); k.along = k.box = null; moved = true; }
      if (!k.box) {
        if (!mesh.geometry.boundingBox) mesh.geometry.computeBoundingBox();
        k.box = mesh.geometry.boundingBox.clone().applyMatrix4(k.matrix);
      }
    }
    if (changed || moved) this.place();
    return { changed, moved };
  }

  // The parts with a say in the cut: shown and see-through ones, or every part when none is.
  counted() {
    const all = [...this.known.values()], seen = all.filter((k) => k.state !== 'hidden');
    return seen.length ? seen : all;
  }

  // The sheet's size and the point it stays level with.
  place() {
    const box = new THREE.Box3();
    for (const k of this.counted()) box.union(k.box);
    if (box.isEmpty()) return;
    const ball = box.getBoundingSphere(new THREE.Sphere());
    this.size = Math.max(2.2 * ball.radius, 1e-3);
    this.middle.copy(ball.center);
  }

  // Where a part starts and ends along the normal, from its mesh's own corners.
  reach(k, n = this.normal) {
    if (along(k, n)) return k;
    const m = k.matrix.elements, p = k.mesh.geometry.attributes.position.array;
    const [a, b, c, d] = [0, 4, 8, 12].map((i) => n.x * m[i] + n.y * m[i + 1] + n.z * m[i + 2]);
    let lo = Infinity, hi = -Infinity;
    for (let i = 0; i < p.length; i += 3) {
      const v = a * p[i] + b * p[i + 1] + c * p[i + 2];
      if (v < lo) lo = v;
      if (v > hi) hi = v;
    }
    return Object.assign(k, { along: n.clone(), lo: lo + d, hi: hi + d });
  }

  range() {
    const n = this.normal;
    let lo = Infinity, hi = -Infinity;
    for (const k of this.counted()) { this.reach(k, n); lo = Math.min(lo, k.lo); hi = Math.max(hi, k.hi); }
    if (lo <= hi) { this.lo = lo; this.hi = hi; }
    this.stale = false;
  }

  // Where a part is: 'kept' or 'removed' whole, or 'cut'. One that only touches the plane isn't cut.
  // From its corners once they are measured this way round, before that (the plane moves) from its box.
  side(k, n = this.normal, d = this.distance) {
    let { lo, hi } = k;
    if (!along(k, n)) {
      const c = k.box.getCenter(new THREE.Vector3()), s = k.box.getSize(new THREE.Vector3());
      const r = (Math.abs(n.x) * s.x + Math.abs(n.y) * s.y + Math.abs(n.z) * s.z) / 2;
      lo = n.dot(c) - r; hi = n.dot(c) + r;
    }
    return hi <= d + TOUCH ? 'kept' : lo >= d - TOUCH ? 'removed' : 'cut';
  }

  // Which shown and see-through parts the plane cuts, and which are cut away whole, by path.
  cuts() {
    const cuts = [], removed = [];
    if (!this.on) return { cuts, removed };
    this.look();
    const n = this.normal, d = this.distance;
    for (const leaf of this.parts.leaves.values()) {
      const k = this.known.get(leaf);
      if (!k || k.state === 'hidden') continue;
      const side = this.side(this.reach(k, n), n, d);
      if (side === 'removed') removed.push(leaf.path); else if (side === 'cut') cuts.push(leaf.path);
    }
    return { cuts, removed };
  }

  // Whether a point of the model is on the removed side.
  removes(p) { return this.on && this.normal.dot(p) > this.distance + TOUCH; }

  get anyShown() { return [...this.parts.leaves.values()].some((l) => l.obj && l.state !== 'hidden'); }
  // Everything in sight is on the removed side.
  get allGone() {
    if (!this.on || !this.anyShown) return false;
    const n = this.normal, d = this.distance;
    return [...this.known.values()].every((k) => k.state === 'hidden' || this.side(this.reach(k, n), n, d) === 'removed');
  }

  // For a comment's note (README § The notes): undefined when off.
  note() {
    if (!this.on) return undefined;
    const round = (v, d) => Math.round(v * 10 ** d) / 10 ** d + 0;
    const { cuts, removed } = this.cuts();
    const fine = Math.max(2, 3 - Math.floor(Math.log10(this.size)));      // decimals: more on a tiny model
    return { normal: this.normal.toArray().map((v) => round(v, 7)), distance_mm: round(this.distance, fine),
      removed: 'the side the normal points to', locked: this.mode === 'locked', saved: !!this.saved, cuts, cut_away: removed };
  }

  // ----- each frame -----
  // Something the person did, or a part that came or went: measured and shown at once.
  refresh() {
    this.view.dirty = true;
    this.pin = null;
    this.movedAt = 0;
    this.loose = false;
    if (this.on) {
      this.look();
      this.range();
      this.key = this.planeKey();
    }
    this.onShow?.();
    this.changed();
  }

  planeKey() { return [...this.turned.toArray(), this.distance].map((v) => v.toFixed(6)).join(); }

  // Called by the view before it draws, with the camera in place.
  update(now) {
    if (!this.on) return;
    this.spent = 0;
    const { changed, moved } = this.view.dirty ? this.look() : {};
    const key = this.planeKey();
    if (key !== this.key) {          // the view turned over it, or it was turned: measured once it rests
      this.key = key;
      this.movedAt = now;
      this.stale = this.loose = true;
      this.view.dirty = true;
      this.changed();
    }
    if (moved) { this.stale = true; this.movedAt ||= now; }
    if (changed) { this.range(); this.onShow?.(); this.changed(); }
    const over = this.loose && !this.view.dragging && !this.view.locked;
    if ((this.stale || over) && now - this.movedAt >= MOVE_END) {
      this.movedAt = 0;
      if (!this.view.dragging) this.pin = null;
      this.range();
      if (over) this.stay();
      this.view.dirty = true;        // each part's side is known for sure now
      if (this.mode === 'unlocked') this.keepSaved();
      this.onShow?.();
      this.changed();
    }
    this.check();
    if (this.view.dirty) this.draw();
  }

  // A turn, or a view key, that left an unlocked plane past the model's end brings it back to that end.
  stay() {
    this.loose = false;
    if (this.mode !== 'unlocked' || this.flat || (this.depth >= 0 && this.depth <= this.span)) return;
    this.put(this.turned, this.hi - THREE.MathUtils.clamp(this.depth, NEAR * this.span, FAR * this.span));
    this.key = this.planeKey();
  }

  // Takes the next slice of the closed checks of the parts being cut.
  check() {
    let left = SLICE;
    for (const k of this.waiting) {
      const c = this.checks.get(k.mesh.geometry);
      if (!c || c.closed !== null || left <= 0) continue;
      const t = performance.now();
      c.step(left);
      left -= performance.now() - t;
      if (c.closed !== null) this.view.dirty = true;
    }
  }

  // Whether a part is closed: 'cap', its cut can be filled, 'open', or 'checking'.
  kindOf(k) {
    const g = k.mesh.geometry;
    let c = this.checks.get(g);
    if (!c) this.checks.set(g, c = new ClosedCheck(g));
    if (c.closed === null && c.points <= AT_ONCE && this.spent < BUDGET) {
      const t = performance.now();
      c.step(Infinity);
      this.spent += performance.now() - t;
    }
    return c.closed === null ? 'checking' : c.closed ? 'cap' : 'open';
  }

  // How a part's cut is drawn: 'cap' filled, 'open' with its inside showing, null when there's none.
  // Until it's checked, a part is drawn as its last version was. A see-through part, or one faded
  // while a row is pointed at, is cut but not filled: a solid face in it would hide what it lets through.
  cutOf(k, n = this.normal, d = this.distance) {
    if (!k || k.state !== 'shown' || k.mesh.material.transparent || this.side(k, n, d) !== 'cut') return null;
    const kind = this.kindOf(k);
    if (kind === 'checking') { if (!this.waiting.includes(k)) this.waiting.push(k); } else k.drawn = kind;
    return k.drawn ?? 'open';
  }

  // → path → 'cap' or 'open', in the parts list's order
  get caps() {
    const out = new Map();
    if (this.on) for (const leaf of this.parts.leaves.values()) {
      const kind = this.cutOf(this.known.get(leaf));
      if (kind) out.set(leaf.path, kind);
    }
    return out;
  }

  planesOf(k, n, d) { return { kept: this.keep, removed: this.drop, cut: this.planes }[this.side(k, n, d)]; }

  // three.js's plane, a hair on the kept side of ours: the graphics card's numbers have some seven
  // digits, and a face exactly on the plane would come out in speckles.
  aim() {
    this.slack = 1e-6 * (this.view.distance() + this.middle.length());
    this.clip.normal.copy(this.normal).negate();
    this.clip.constant = this.distance - this.slack;
    this.over.normal.copy(this.clip.normal);
    this.over.constant = this.distance + this.slack;
  }

  sheetMiddle(n = this.normal) { return this.middle.clone().addScaledVector(n, this.distance - n.dot(this.middle)); }

  sheetMatrix(middle, size) { return new THREE.Matrix4().compose(middle, this.turned, new THREE.Vector3(size, size, size)); }

  draw() {
    this.aim();
    this.group.visible = true;
    const n = this.normal, d = this.distance;
    this.waiting = [];               // the parts still to be checked
    this.sheet.matrix.copy(this.sheetMatrix(this.sheetMiddle(n), this.size));
    this.sheet.matrixWorldNeedsUpdate = true;
    for (const leaf of this.parts.leaves.values()) {
      const k = this.known.get(leaf);
      if (!k) continue;
      const planes = this.planesOf(k, n, d);
      for (const o of leaf.obj.children) o.material.clippingPlanes = planes;
      const kind = this.cutOf(k, n, d);
      if (kind || k.pieces) this.dress(leaf, k, kind);
    }
    this.solid.visible = this.mode === 'locked';
    this.dashed.visible = !this.solid.visible;
  }

  // The meshes that draw one part's cut: two that count its faces, the filled face, and the inside of an open part.
  dress(leaf, k, kind) {
    if (!k.pieces) {
      const g = k.mesh.geometry;
      const cap = new THREE.Mesh(this.quad, new THREE.ShaderMaterial({ ...FILL, ...PUSHED, vertexShader: PLAIN_VERTEX, fragmentShader: CAP_FRAGMENT,
        uniforms: { color: { value: new THREE.Color() }, line: { value: new THREE.Color() }, dpr: { value: 1 } } }));
      const inside = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ side: THREE.BackSide, clippingPlanes: this.planes, ...PUSHED }));
      onlyThere(cap, k);
      k.pieces = [new THREE.Mesh(g, this.countBack), new THREE.Mesh(g, this.countFront), cap, inside];
      for (const o of k.pieces) { o.matrixAutoUpdate = false; this.group.add(o); }
    }
    const [back, front, cap, inside] = k.pieces;
    back.visible = front.visible = cap.visible = kind === 'cap';
    inside.visible = kind === 'open';
    if (!kind) return;
    const color = new THREE.Color(leaf.color ?? 0x999999);
    if (kind === 'open') inside.material.color.copy(color).multiplyScalar(0.6);
    else {
      const u = cap.material.uniforms, black = Math.max(color.r, color.g, color.b) < 0.05;
      u.color.value.copy(color);
      u.line.value.copy(color);
      if (black) u.line.value.lerp(new THREE.Color(1, 1, 1), 0.12); else u.line.value.multiplyScalar(0.55);
      u.dpr.value = this.view.renderer.getPixelRatio();
      cap.matrix.copy(this.sheet.matrix);      // the same for all, or two in one place would flicker
      back.renderOrder = front.renderOrder = 10 + k.order;
      cap.renderOrder = 10 + k.order + 0.5;
    }
    for (const o of [back, front, inside]) o.matrix.copy(k.matrix);
    for (const o of k.pieces) o.matrixWorldNeedsUpdate = true;
  }

  forget(leaf) {
    const k = this.known.get(leaf);
    this.known.delete(leaf);
    if (!k?.pieces) return;
    for (const o of k.pieces) this.group.remove(o);
    k.pieces[2].material.dispose();
    k.pieces[3].material.dispose();
    k.pieces = null;
  }

  // Off: the parts are whole again.
  undress() {
    for (const leaf of [...this.known.keys()]) {
      for (const o of leaf.obj?.children ?? []) o.material.clippingPlanes = null;
      this.forget(leaf);
    }
    this.group.visible = false;
    this.waiting = [];
    this.view.dirty = true;
  }

  // ----- what's under the pointer, and pictures of the parts -----
  // The first thing a ray meets with the cut made: a kept face, a cut face (it has no triangle), or the
  // inside of an open part. solids: the parts' meshes; the raycaster is set already.
  first(raycaster, solids) {
    const n = this.normal, d = this.distance, ray = raycaster.ray;
    const faces = solids.map((s) => s.material.side);
    let hits;
    try {
      for (const s of solids) s.material.side = THREE.DoubleSide;
      hits = raycaster.intersectObjects(solids, false);
    } finally { solids.forEach((s, i) => { s.material.side = faces[i]; }); }
    const leafOf = (o) => o.parent.userData.leaf;
    this.look();
    this.aim();
    const known = (o) => this.known.get(leafOf(o)), filled = (o) => this.cutOf(known(o), n, d) === 'cap';
    const sides = new Map(solids.map((s) => [s, known(s) ? this.side(known(s), n, d) : 'kept']));
    const last = new Map();          // a ray through an edge meets both its triangles: that's one hit
    const kept = [];
    for (const h of hits) {
      const side = sides.get(h.object);
      if (side === 'removed' || (side === 'cut' && n.dot(h.point) > d - this.slack)) continue;
      const front = h.face.normal.clone().transformDirection(h.object.matrixWorld).dot(ray.direction) < 0;
      const was = last.get(h.object);
      if (was && was.front === front && h.distance - was.distance < 1e-6 * Math.max(1, this.size)) continue;
      last.set(h.object, { front, distance: h.distance });
      kept.push({ h, front });
    }
    // Looking at the cut from its open side, everything kept is past the plane: a part with more of
    // its backs than of its fronts there is one the ray enters through the cut face.
    const slope = ray.direction.dot(n);
    if (slope < -1e-9 && n.dot(ray.origin) > d) {
      const count = new Map();
      for (const { h, front } of kept) count.set(h.object, (count.get(h.object) ?? 0) + (front ? -1 : 1));
      let on = null;
      for (const o of solids) if ((count.get(o) ?? 0) !== 0 && filled(o) && !(on && known(on).order > known(o).order)) on = o;
      if (on) return { point: ray.at((d - n.dot(ray.origin)) / slope, new THREE.Vector3()), leaf: leafOf(on), tri: undefined };
    }
    for (const { h, front } of kept) {
      if (!front && this.cutOf(known(h.object), n, d) !== 'open') continue;     // a back is in sight only in an open part's cut
      return { point: h.point, leaf: leafOf(h.object), tri: h.faceIndex };
    }
    return null;
  }

  // view3d.js's partMap: how one part's own faces are drawn there (side, clippingPlanes), and the
  // pieces that fill its cut with its id's color. Both sides show on an open part: its inside is in sight.
  map(scene, mesh, id, made) {
    this.look();
    this.aim();
    const k = this.known.get(mesh.parent.userData.leaf), n = this.normal, d = this.distance;
    if (!k) return {};
    const clippingPlanes = this.planesOf(k, n, d), kind = this.cutOf(k, n, d);
    if (kind !== 'cap') return { clippingPlanes, side: kind ? THREE.DoubleSide : THREE.FrontSide };
    const fill = new THREE.ShaderMaterial({ ...FILL, uniforms: { id: { value: id } }, vertexShader: PLAIN_VERTEX,
      fragmentShader: 'uniform vec3 id; void main() { gl_FragColor = vec4(id, 1.0); }' });
    made.push(fill);
    const cap = new THREE.Mesh(this.quad, fill);
    onlyThere(cap, k);
    cap.matrix.copy(this.sheetMatrix(this.sheetMiddle(), this.size));
    const pieces = [new THREE.Mesh(k.mesh.geometry, this.countBack), new THREE.Mesh(k.mesh.geometry, this.countFront)];
    for (const o of pieces) { o.matrix.copy(k.matrix); o.renderOrder = 10 + k.order; }
    cap.renderOrder = 10 + k.order + 0.5;
    for (const o of [...pieces, cap]) { o.matrixAutoUpdate = false; scene.add(o); }
    return { clippingPlanes, side: THREE.FrontSide };
  }
}
