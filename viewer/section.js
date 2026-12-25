// Section view: one plane cuts the shown model open, and the cut faces are filled (README § Section
// view). It starts through a part the person clicks. Unlocked, a drag that turns and the 3D mouse
// move the plane and the model stays. Locked, they move the model, and the plane with it.
// The controls are in section-bar.js; view.cut is this, for picking and pictures.
//
// The plane is a turn (a quaternion) and a distance from the model's origin along its normal, the
// turn's Z. The normal points to the removed side: a point p is cut away when normal · p > distance.
import * as THREE from 'three';
import { niceStep } from './view3d.js';
import { Puddle, free } from './puddle.js';

const LIVE = 12;                    // ms: measuring the parts may take this long in each frame of a move; longer, and it waits for the end
const MOVE_END = 150;              // ms without a change that end a move of the plane
const NEAR = -0.02, FAR = 1.02;    // the slider's ends, as shares of the depth: just clear of the model on both sides
const ROOM = 1.05;                 // the plane's travel, as a share of the ball around the shown parts: the same however it's turned
const AROUND = 28;                 // px from what the plane cuts to its border
const INSET = 14;                  // px from the view's edge, or a panel, to the plane's square edge at least, so it's in sight
const STRIP = 50;                  // px: the square edge goes at least this far into the view
const EDGE = 12;                   // px between the border around a cut and the plane's square edge
const DROP = 45;                   // px, the size of the spot that shows a plane that cuts nothing
const TOUCH = 1e-4;                // mm: a part no more than this past the plane isn't cut by it
const SAME = 1e4;                  // points closer than 1/SAME mm are one point
const NEXT = 0.45;                 // a point this far from the middle of its cell may match one in the next cell
const AT_ONCE = 60000;             // a mesh with more corners is checked in slices, not in one go
const SLICE = 8, BUDGET = 50;      // ms a frame gives to the slices, and to the checks made in one go
const MANY = 2 ** 23;             // unmatched edges: past this the mesh is taken as open (a Map holds 2 ** 24)
const FAR_OFF = 1e20;              // mm: past any model
const PIECE = 160;                 // px of each side of the plane's square edge to have in sight
const REGROW = 1.5;                // zoomed this much while turning, the plane's square edge is fitted to the view again
const HATCH = 8;                   // px between the hatch lines of a cut face
const SQUARE = 30;                 // px a square of the plane's grid is at least
const GONE = 0.04, GONE_EDGE = 0.07;    // how much the cut-away half shows: its faces and its lines
const PUSH = 0.3;                  // how far a zoom step moves the plane: this share of what the same step would zoom
const HOW = 'Drag turns the plane, the slider moves it. Lock it to turn the model';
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
// The plane as people see it, on a quad: what is inside its border (puddle.js), and not past its square edge (rim: min, max).
const SHEET_VERTEX = `varying vec2 on;
  void main() { on = position.xy; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`;
// border(): px of the screen from the border, less than 0 inside.
const SHEET = `uniform sampler2D puddle; uniform float dpr; uniform vec4 rim; uniform vec3 color; varying vec2 on;
  float border() {
    float d = texture2D(puddle, on + 0.5).r - 1.0;
    d /= max(fwidth(d), 1e-4) * dpr;
    return any(lessThan(on, rim.xy)) || any(greaterThan(on, rim.zw)) ? 1.0 : d;
  }`;
// A light tint, and the border: twice as wide when locked.
const FACE_FRAGMENT = `${SHEET} uniform float wide;
  void main() {
    float d = border();
    if (d > 0.0) discard;
    float line = smoothstep(-wide - 0.5, -wide + 0.5, d);
    gl_FragColor = vec4(color, mix(0.1, 0.85, line));
    #include <colorspace_fragment>
  }`;
// The plane's grid: lines one pixel of the screen wide, counted from the plane's mark, so they stay on the plane.
// They fade where the plane is so steep to the view that they would run together.
const LINES = `
  float lines(vec2 at) {
    vec2 px = fwidth(at), off = abs(at - floor(at + 0.5)) / px;
    vec2 on = (1.0 - smoothstep(0.0, 1.0, off)) * (1.0 - smoothstep(0.08, 0.25, px));
    return max(on.x, on.y);
  }`;
const GRID_FRAGMENT = `${SHEET} ${LINES} uniform float squares; uniform vec2 from;
  void main() {
    float a = lines(on * squares + from) * 0.3;
    if (border() > 0.0 || a < 0.01) discard;
    gl_FragColor = vec4(color, a);
    #include <colorspace_fragment>
  }`;
// The same grid all over the plane's square, fainter; and the square's edge, drawn over the cut faces too.
const REST_FRAGMENT = `uniform vec3 color; uniform vec2 squares; uniform vec2 from; varying vec2 on; ${LINES}
  void main() {
    float a = lines(on * squares + from) * 0.2;
    if (a < 0.01) discard;
    gl_FragColor = vec4(color, a);
    #include <colorspace_fragment>
  }`;
const EDGE_FRAGMENT = `uniform float dpr; uniform vec3 color; varying vec2 on;
  void main() {
    vec2 p = (abs(on) - 0.5) / max(fwidth(on), 1e-6) / dpr;      // px from the edge, less than 0 inside
    float a = smoothstep(-1.5, -0.5, max(p.x, p.y)) * 0.5;
    if (a < 0.01) discard;
    gl_FragColor = vec4(color, a);
    #include <colorspace_fragment>
  }`;
const PUSHED = { polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 4 };    // as the parts' own faces (parts.js)

// The stencil's part in filling a cut: every back face the cut leaves adds one, every front face
// takes one, so what isn't zero is inside the part where the plane crosses it.
const counter = (planes, side, op) => new THREE.MeshBasicMaterial({ side, clippingPlanes: planes, colorWrite: false, depthWrite: false, depthTest: false,
  stencilWrite: true, stencilFunc: THREE.AlwaysStencilFunc, stencilFail: op, stencilZFail: op, stencilZPass: op });
const BEHIND = { depthWrite: false, polygonOffset: true, polygonOffsetFactor: 2, polygonOffsetUnits: 16 };     // the sheet: behind a cut face on it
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
  frame.set(x, y, Math.ceil(px(right, port.z)) + 1 - x, Math.ceil(px(high, port.w)) + 1 - y);
  renderer.state.scissor(frame);
  renderer.state.setScissorTest(true);
}
const onlyThere = (cap, k) => {
  cap.onBeforeRender = (renderer, scene, camera) => within(renderer, camera, k.box);
  cap.onAfterRender = (renderer) => renderer.state.setScissorTest(false);
};

export class Section {
  // changed: called when the plane or what it cuts changed. toast(text). write(): puts the page's memory
  // in the browser's store now; false when the browser refuses. busy(): a comment is open.
  constructor(view, parts, { changed = () => {}, toast = () => {}, write = () => true, busy = () => false } = {}) {
    Object.assign(this, { view, parts, changed, toast, write, busy });
    this.mode = 'off';               // 'off', 'unlocked' or 'locked'
    this.saved = null;               // the plane kept in the project's memory: { distance, turn, mark, edge }
    this.asking = false;             // turned on with no plane yet: a click on a part gives it one
    this.lo = this.hi = 0;           // where the shown parts start and end along the normal
    this.onShow = null;              // the bar's update
    this.onAsk = null;               // it started or stopped asking for a part
    this.live = null;                // after a reload with a comment open: the plane its picture shows
    this.turnAt = new THREE.Quaternion();
    this.distance = 0;
    this.markAt = new THREE.Vector3();
    this.along = null;               // the normal its lo and hi were measured along

    this.clip = new THREE.Plane();   // three.js keeps the side its normal points to: the other way round
    this.planes = [this.clip];
    this.keep = [new THREE.Plane(Z.clone(), FAR_OFF)];     // cuts nothing off, and…
    this.drop = [new THREE.Plane(Z.clone(), -FAR_OFF)];    // …everything: for the parts on one side of the plane
    this.over = new THREE.Plane();
    this.overlay = [this.over];      // a hair on the removed side: for what is drawn on the parts' faces (measure.js)
    this.slack = 0;                  // mm: how far short of the plane the cut is drawn, for the graphics card's rounding
    this.spent = 0;                  // ms this frame gave to checks made in one go
    this.known = new Map();          // leaf → what was last measured and drawn of it
    this.news = {};                  // what look() found since the last frame
    this.checks = new WeakMap();     // geometry → its ClosedCheck
    this.waiting = [];
    this.key = '';
    this.version = 0;                // one more with each change of the parts
    this.movedAt = 0;                // when the plane last moved; 0: at rest
    this.stale = false;
    this.took = 0;                   // ms: what measuring the parts takes, lately
    this.loose = false;              // a hand moved the plane, and may not have let go yet

    this.group = new THREE.Group();
    this.group.visible = false;
    view.scene.add(this.group);
    this.quad = new THREE.PlaneGeometry(1, 1);
    this.countBack = counter(this.planes, THREE.BackSide, THREE.IncrementWrapStencilOp);
    this.countFront = counter(this.planes, THREE.FrontSide, THREE.DecrementWrapStencilOp);
    this.away = [this.clip.clone()];    // keeps only the cut-away half
    this.sheet = this.makeSheet();
    this.group.add(this.sheet, this.frame);
    this.size = 1;
    this.paper = null;               // the plane's square edge, from its mark; null: to be fitted to the parts
    this.held = null;                // the part of it that shows, and the view it was fitted to
    this.covered = { left: 0, right: 0, top: 0, bottom: 0 };       // px of the view under the panels (section-bar.js)
    this.middle = new THREE.Vector3();
    view.cut = this;
  }

  // The plane as people see it: a square edge around the model with a faint grid, and in it a
  // see-through puddle around what the plane cuts, with a border, wider when locked. Drawn after
  // the parts; it lies behind the cut faces, so they keep their color.
  makeSheet() {
    const accent = getComputedStyle(document.documentElement).getPropertyValue('--accent').trim() || '#1971c2';
    this.puddle = new Puddle(this.view.renderer);
    this.view.canvas.addEventListener('webglcontextrestored', () => { this.puddle.key = ''; });      // its picture is lost: drawn again
    this.shape = { puddle: { value: this.puddle.texture }, dpr: { value: 1 }, rim: { value: new THREE.Vector4() }, color: { value: new THREE.Color(accent) },
      wide: { value: 1 }, squares: { value: 1 }, from: { value: new THREE.Vector2() } };
    const g = new THREE.Group();
    const drawn = (fragmentShader, uniforms = this.shape, where = BEHIND) => {
      const o = new THREE.Mesh(this.quad, new THREE.ShaderMaterial({ vertexShader: SHEET_VERTEX, fragmentShader, uniforms, transparent: true, side: THREE.DoubleSide, ...where }));
      o.renderOrder = 3; o.frustumCulled = false;
      return o;
    };
    this.grid = drawn(GRID_FRAGMENT);
    g.add(drawn(FACE_FRAGMENT), this.grid);
    this.edge = { dpr: this.shape.dpr, color: this.shape.color, squares: { value: new THREE.Vector2() }, from: { value: new THREE.Vector2() } };
    this.frame = new THREE.Group();
    this.frame.add(drawn(REST_FRAGMENT, this.edge), drawn(EDGE_FRAGMENT, this.edge, { depthWrite: false }));
    g.matrixAutoUpdate = this.frame.matrixAutoUpdate = false;
    return g;
  }

  // ----- the plane -----
  get on() { return this.mode !== 'off'; }
  get holds() { return this.mode === 'unlocked'; }    // a turn and the 3D mouse are the plane's
  get turned() { return this.turnAt.clone(); }
  get normal() { return Z.clone().applyQuaternion(this.turned); }
  get depth() { return this.hi - this.distance; }     // from the near end of the removed side, mm
  get span() { return this.hi - this.lo; }
  get flat() { return !(this.span > 2 * TOUCH); }     // nothing to go through: a flat sheet seen square on

  // The point of the plane its grid is counted from: it moves and turns with the plane, so the lines show how the plane moves.
  get mark() { return this.markAt.clone(); }

  // Puts the plane at a turn and a distance in the model. mark: where its mark goes; else to the
  // nearest point of the plane.
  put(turn, distance, mark = this.mark) {
    const n = Z.clone().applyQuaternion(turn);
    this.markAt.copy(mark).addScaledVector(n, distance - n.dot(mark));
    this.turnAt.copy(turn);
    this.distance = distance;
  }

  // ----- what the person does -----
  get ready() { return this.parts.leaves.size > 0 && [...this.parts.leaves.values()].some((l) => l.obj); }

  // straight: without asking for a part, for a hand on the keyboard, which has no way to click one.
  toggle(straight = false) {
    if (this.on || this.asking) this.off();
    else if (this.ready) this.start(straight);
  }

  // What a hand did to the plane, taken now and not when it rests: what is set or saved next counts
  // from where the model starts and ends this way round.
  rest() {
    if (!this.on) return;
    if (!this.stale && !this.loose && this.planeKey() === this.key) return;
    this.look();
    this.range();
  }

  // On again: the saved plane, locked; else a new one.
  start(straight = false) {
    if (this.saved) {
      this.mode = 'locked';
      this.back(this.saved);
      this.toast('Saved plane back');
      this.refresh();
    } else this.ask(straight);
  }

  // Asks for the part to look inside. With one part in sight there's nothing to ask, once it's loaded. Nor is there over
  // a comment, whose layer takes the clicks: that plane goes through the middle of what's in sight.
  ask(straight = false) {
    this.look();
    const seen = this.seen();
    if (straight || !seen.length || (seen.length === 1 && seen[0].obj) || this.busy()) return this.fresh();
    this.mode = 'off';
    this.undress();
    this.setAsking(true);
    this.refresh();
  }

  // The parts in sight, and those on their way: not one whose file can't be opened.
  seen() { return [...this.parts.leaves.values()].filter((l) => l.state !== 'hidden' && (l.obj || l.loading || !l.error)); }

  setAsking(on) {
    if (this.asking === on) return;
    this.asking = on;
    this.onAsk?.(on);
  }

  // A part was shown or hidden. With one left in sight there's nothing more to ask: that's the one.
  recount() {
    if (!this.asking) return;
    const seen = this.seen();
    if (seen.length === 1 && seen[0].obj) this.fresh();
  }

  // The answer: these parts. false when none of them is in sight. The plane goes through their middle,
  // or, clicked in the view (raycaster: the line of sight there), through the middle of the part at
  // that spot: a part may be long, or in pieces far from each other.
  through(leaves, raycaster = null) {
    if (!this.asking) return false;
    this.look();
    const cut = leaves.map((l) => this.known.get(l)).filter((k) => k && k.state !== 'hidden');
    if (cut.length) this.fresh(cut, raycaster && this.inside(cut[0], raycaster));
    return cut.length > 0;
  }

  // The point of a part halfway between where a line of sight goes in and where it last comes out; null when it only grazes it.
  inside(k, raycaster) {
    const both = new THREE.Mesh(k.mesh.geometry, new THREE.MeshBasicMaterial({ side: THREE.DoubleSide }));
    both.matrixWorld.copy(k.matrix);
    const hits = raycaster.intersectObject(both, false), last = hits.at(-1);
    return hits.length && last.distance - hits[0].distance > 2 * TOUCH ? hits[0].point.clone().lerp(last.point, 0.5) : null;
  }

  // A move may not have come to rest yet: the saved plane goes where it got to.
  catchUp() {
    this.rest();
    if (this.mode === 'unlocked') this.keepSaved();
  }

  off() {
    this.catchUp();
    this.setAsking(false);
    this.mode = 'off';
    this.live = null;
    this.undress();
    this.refresh();
  }

  // A new plane, facing the person, through a point, or the middle of these parts: all in sight when none is given.
  fresh(cut = null, point = null) {
    this.setAsking(false);
    this.view.endLook();
    this.mode = 'unlocked';
    this.paper = null;
    this.put(this.view.camera.quaternion, 0);
    this.look();
    this.range();
    const ends = cut ?? [this];
    this.put(this.view.camera.quaternion, point ? this.normal.dot(point) : (Math.min(...ends.map((k) => k.lo)) + Math.max(...ends.map((k) => k.hi))) / 2, this.middle);
    this.fit();
    this.refresh();
    this.toast(HOW);
  }

  lock() {
    if (this.mode !== 'unlocked') return;
    const first = !this.saved;      // kept, it's said once; not kept, each time
    this.rest();
    this.mode = 'locked';
    this.store();
    this.refresh();
    const kept = this.write();
    if (first || kept !== true) this.toast(kept ? 'Plane saved' : kept === false ? "Plane locked. This browser won't keep it after a reload"
      : "Plane locked. It isn't saved yet: the viewer's server doesn't answer");
  }

  unlock() {
    if (this.mode !== 'locked') return;
    this.mode = 'unlocked';
    this.refresh();
    this.toast(HOW);
  }

  // The other side goes. The cut stays in place.
  flip() {
    if (!this.on) return;
    this.rest();
    this.put(this.turned.multiply(OVER), -this.distance);
    if (this.paper) this.paper.setFromPoints([this.paper.min, this.paper.max].map((p) => new THREE.Vector3(p.x, p.y, 0).applyQuaternion(OVER)));
    this.keepSaved();
    this.refresh();
  }

  // Forgets the plane, a saved one too, and starts again.
  reset(straight = false) {
    if (!this.on) return;
    this.saved = null;
    this.ask(straight);
  }

  // How deep the cut goes, mm from the near end.
  setDepth(mm) {
    this.rest();
    if (!this.on || this.flat || !Number.isFinite(mm)) return;
    this.put(this.turned, THREE.MathUtils.clamp(this.hi - mm, ...this.travel()));
    this.keepSaved();
    this.refresh();
  }

  // The slider's place, 0 to 1, and back.
  get slider() { return this.span > 0 ? THREE.MathUtils.clamp((this.depth / this.span - NEAR) / (FAR - NEAR), 0, 1) : 0; }
  setSlider(v) { this.rest(); this.setDepth((NEAR + (FAR - NEAR) * v) * this.span); }

  // A turn of the plane by itself, about the sheet's middle; one move turns about one point.
  turn(q) {
    this.pin ??= this.sheetMiddle();
    const turn = this.turned.premultiply(q);
    this.put(turn, Z.clone().applyQuaternion(turn).dot(this.pin), this.mark.sub(this.pin).applyQuaternion(q).add(this.pin));
    this.view.dirty = true;
  }

  // How far the plane goes along its normal, [least, most]: clear of everything in sight on both sides.
  // The ball around the parts gives it, so a turn doesn't change it and the plane never has to jump back.
  travel(n = this.normal) {
    const c = n.dot(this.middle), r = ROOM * this.size / 2.2;
    return [c - r, c + r];
  }

  // Moves the plane along its normal, mm. One already out of its travel (the parts changed) can only come nearer.
  push(mm) {
    if (!Number.isFinite(mm)) return;
    const n = this.normal, was = this.distance, [lo, hi] = this.travel(n);
    this.put(this.turned, THREE.MathUtils.clamp(was + mm, Math.min(lo, was), Math.max(hi, was)));
    this.pin?.addScaledVector(n, this.distance - was);
    this.view.dirty = true;
    if (along(this, n)) this.onShow?.();      // else the depth isn't known yet
  }

  // The 3D mouse's zoom by a factor of e^-step: zooming in brings the plane nearer the person, as far
  // as it faces them; zoomed in on a detail, in finer steps.
  zoom(step) {
    this.push(step * this.normal.dot(this.view.back()) * PUSH * Math.min(this.size, 2 * this.view.half));
  }

  // ----- what the page remembers -----
  get here() {
    const e = this.paper;
    return { distance: this.distance, turn: this.turned.toArray(), mark: this.mark.toArray(), edge: e ? [e.min.x, e.min.y, e.max.x, e.max.y] : undefined };
  }
  store() { this.saved = this.here; }
  keepSaved() { if (this.saved) this.store(); }

  // The plane from the page's memory.
  back(m) {
    this.paper = m.edge ? new THREE.Box2(new THREE.Vector2(m.edge[0], m.edge[1]), new THREE.Vector2(m.edge[2], m.edge[3])) : null;
    this.put(new THREE.Quaternion().fromArray(m.turn).normalize(), m.distance, m.mark ? new THREE.Vector3().fromArray(m.mark) : this.middle);
  }

  // live: the plane as it is, while it's unlocked. commenting: its picture shows the plane, so a locked one is kept as drawn too.
  memory(commenting) {
    if (!this.on && !this.saved) return undefined;
    const live = this.on && (commenting || this.mode === 'unlocked') ? { ...this.here, locked: this.mode === 'locked' } : undefined;
    return { on: this.on, saved: this.saved, live };
  }

  recall(m) {
    const plane = (p) => (p && nums(p.turn, 4) && Math.hypot(...p.turn) > 0.5 && Number.isFinite(p.distance) ? { distance: p.distance,
      turn: new THREE.Quaternion().fromArray(p.turn).normalize().toArray(), mark: nums(p.mark, 3) ? p.mark : undefined,
      edge: nums(p.edge, 4) && p.edge[0] < p.edge[2] && p.edge[1] < p.edge[3] ? p.edge : undefined } : null);
    if (!m || typeof m !== 'object') return;
    this.saved = plane(m.saved) ?? this.saved;
    this.live = m.on === true ? plane(m.live) : null;
    if (this.live) { this.mode = m.live.locked === true ? 'locked' : 'unlocked'; this.back(this.live); }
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
  // Takes the parts as they are: which are here, shown or see-through, and where. What's new since the
  // last frame goes in news: changed, a part came, went or shows another way; moved, one is in another place.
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
    if (changed || moved) { this.place(); this.version++; }
    this.news = { changed: changed || this.news.changed, moved: moved || this.news.moved };
  }

  // The parts with a say in the cut: shown and see-through ones, or every part when none is.
  counted() {
    const all = [...this.known.values()], seen = all.filter((k) => k.state !== 'hidden');
    return seen.length ? seen : all;
  }

  // The size of what fills a cut, and the point it stays level with.
  place() {
    const box = new THREE.Box3();
    for (const k of this.counted()) box.union(k.box);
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
    const n = this.normal, t = along(this, n) ? 0 : performance.now();
    let lo = Infinity, hi = -Infinity;
    for (const k of this.counted()) { this.reach(k, n); lo = Math.min(lo, k.lo); hi = Math.max(hi, k.hi); }
    if (lo <= hi) { this.lo = lo; this.hi = hi; this.along = n; }
    if (t) this.took = 0.75 * this.took + 0.25 * (performance.now() - t);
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
      this.news = {};
    }
    this.onShow?.();
    this.changed();
  }

  planeKey() { return [...this.turned.toArray(), this.distance].map((v) => Math.round(v * 1e6)).join(); }

  // Called by the view before it draws, with the camera in place.
  update(now) {
    if (!this.on) return;
    this.spent = 0;
    if (this.view.dirty) this.look();
    const { changed, moved } = this.news;
    this.news = {};
    const key = this.planeKey();
    if (key !== this.key) {          // a hand moved it
      this.key = key;
      this.movedAt = now;
      if (this.took < LIVE) { this.range(); this.onShow?.(); }      // the bar follows it
      this.stale = this.loose = true;
      this.view.dirty = true;
      this.changed();
    }
    if (moved) { this.stale = true; this.movedAt ||= now; }
    if (changed) { this.range(); this.onShow?.(); this.changed(); }
    const over = this.loose && !this.view.dragging;      // the hand let go
    if ((this.stale || over) && now - this.movedAt >= MOVE_END) {
      this.movedAt = 0;
      if (!this.view.dragging) { this.pin = null; this.loose = false; }
      this.range();
      this.view.dirty = true;        // each part's side is known for sure now
      if (this.mode === 'unlocked') this.keepSaved();
      this.onShow?.();
      this.changed();
    }
    this.check();
    if (this.view.dirty) this.draw();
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
    this.away[0].copy(this.clip).negate();
    this.over.normal.copy(this.clip.normal);
    this.over.constant = this.distance + this.slack;
  }

  sheetMiddle(n = this.normal) { return this.middle.clone().addScaledVector(n, this.distance - n.dot(this.middle)); }

  sheetMatrix(middle, size) { return new THREE.Matrix4().compose(middle, this.turned, new THREE.Vector3(size, size, 1)); }

  // The point of a part farthest along the normal, way 1, or against it, -1; the middle of them when there are more, as on a flat face.
  tip(k, n, way) {
    this.reach(k, n);
    if (k.tip && k.tip.way === way && k.tip.along === k.along) return k.tip.at;
    const m = k.matrix, p = k.mesh.geometry.attributes.position.array, v = new THREE.Vector3(), box = new THREE.Box3();
    const near = way > 0 ? k.hi : -k.lo, room = 1e-5 * this.size;
    for (let i = 0; i < p.length; i += 3) if (way * n.dot(v.fromArray(p, i).applyMatrix4(m)) >= near - room) box.expandByPoint(v);
    k.tip = { way, along: k.along, at: box.getCenter(new THREE.Vector3()) };
    return k.tip.at;
  }

  // The spot on the plane that shows it when it cuts nothing in sight: by the last point it cut, and in the view.
  spot(n, d) {
    let part = null, way = 1, gap = Infinity;
    for (const k of this.counted()) for (const [end, to] of [[k.lo, -1], [k.hi, 1]]) {
      const off = Math.abs(d - end);
      if (off < gap) { gap = off; part = k; way = to; }
    }
    const next = !part ? this.middle : along(this, n) ? this.tip(part, n, way) : part.box.getCenter(new THREE.Vector3());
    const { view } = this, px = view.mmPerPx(), back = view.back(), p = next.clone().addScaledVector(n, d - n.dot(next)), f = n.dot(back);
    if (Math.abs(f) < 0.05) return p;
    const off = p.clone().sub(view.target), q = p.clone();
    for (const [way, size] of [[view.right(), view.width], [view.up(), view.height]]) {
      const at = off.dot(way), most = Math.max(size / 2 - INSET - DROP, 0) * px;
      q.addScaledVector(way, THREE.MathUtils.clamp(at, -most, most) - at);
    }
    return q.addScaledVector(back, (d - n.dot(q)) / f);
  }

  // The part of the plane to look for cuts in: where it goes through the boxes of the parts it cuts, and the view sees it.
  // → [min, max] in the plane's own axes, from its mark; empty when there's none.
  region(cut, plane, reach) {
    const { view } = this, to = plane.clone().invert(), out = new THREE.Box2(), a = new THREE.Vector3(), b = new THREE.Vector3();
    const corner = (box, i, v) => v.set(i & 1 ? box.max.x : box.min.x, i & 2 ? box.max.y : box.min.y, i & 4 ? box.max.z : box.min.z).applyMatrix4(to);
    for (const { box } of cut) {
      for (let i = 0; i < 8; i++) for (const bit of [1, 2, 4]) {
        if (i & bit) continue;
        corner(box, i, a); corner(box, i | bit, b);
        if (a.z * b.z <= 0) out.expandByPoint(a.z === b.z ? a : a.lerp(b, a.z / (a.z - b.z)));
      }
    }
    const back = view.back().transformDirection(to), px = view.mmPerPx();
    if (Math.abs(back.z) > 0.02) {
      const seen = new THREE.Box2();
      for (const x of [-1, 1]) for (const y of [-1, 1]) {
        a.copy(view.target).addScaledVector(view.right(), (x * view.width * px) / 2).addScaledVector(view.up(), (y * view.height * px) / 2).applyMatrix4(to);
        seen.expandByPoint(a.addScaledVector(back, -a.z / back.z));
      }
      out.intersect(seen.expandByScalar(reach));
    }
    return out;
  }

  // The plane's square edge, when the plane is made: around the shown parts, as the plane sees them. From then on it's
  // fixed to the plane, as the lines are.
  fit() {
    const to = this.sheetMatrix(this.mark, 1).invert(), box = new THREE.Box2(), v = new THREE.Vector3();
    for (const { box: b } of this.counted()) {
      for (let i = 0; i < 8; i++) box.expandByPoint(v.set(i & 1 ? b.max.x : b.min.x, i & 2 ? b.max.y : b.min.y, i & 4 ? b.max.z : b.min.z).applyMatrix4(to));
    }
    const room = Math.max((AROUND + EDGE) * this.view.mmPerPx(), 0.05 * this.size);      // the size: when it's made zoomed in
    this.paper = box.isEmpty() ? null : box.expandByScalar(room);
  }

  // The part of the square edge that shows (fitted). It's fixed to the plane: turning or panning the view leaves it as it is
  // while two of its sides are in sight and it's at least half of what the view could show. A zoom or a move of the plane fits it to the view again.
  narrowed() {
    const { view, paper, covered, held } = this, px = view.mmPerPx();
    const as = [this.version, this.distance, ...this.turnAt, ...this.markAt, view.width, view.height].join();
    const facing = [...view.back(), ...view.up()].map((v) => Math.round(v * 1e6)).join();      // a zoom moves the last digits
    // The scale's label gets a little wider or narrower with the zoom: not a panel that opened.
    const same = held && held.paper === paper && held.as === as && Object.keys(covered).every((k) => Math.abs(covered[k] - held.covered[k]) < STRIP) && (held.px === px || held.facing !== facing);
    const edge = this.fitted(), area = (b) => (b.max.x - b.min.x) * (b.max.y - b.min.y);
    if (same && Math.abs(Math.log(px / held.from)) < Math.log(REGROW) && this.sides(held.edge) >= 2 && area(held.edge) > area(edge) / 2) Object.assign(held, { px, facing });
    else this.held = { edge, paper, as, covered: { ...covered }, facing, px, from: px };
    return this.held.edge;
  }

  // How many sides of a part of the plane are in the view, each for a strip's length at least.
  sides(b) {
    const { view } = this, px = view.mmPerPx(), at = (x, y) => {
      const v = new THREE.Vector3(x, y, 0).applyMatrix4(this.sheetMatrix(this.mark, 1)).sub(view.target);
      return [v.dot(view.right()) / px, v.dot(view.up()) / px];
    };
    const c = [at(b.min.x, b.min.y), at(b.max.x, b.min.y), at(b.max.x, b.max.y), at(b.min.x, b.max.y)], half = [view.width / 2, view.height / 2];
    return c.filter((p, i) => {
      const q = c[(i + 1) % 4];
      let from = 0, to = 1;          // the share of the side that is in the view
      for (const a of [0, 1]) {
        const d = q[a] - p[a];
        if (Math.abs(d) < 1e-9) { if (Math.abs(p[a]) > half[a]) return false; continue; }
        const ends = [(-half[a] - p[a]) / d, (half[a] - p[a]) / d];
        from = Math.max(from, Math.min(...ends)); to = Math.min(to, Math.max(...ends));
      }
      const long = Math.hypot(q[0] - p[0], q[1] - p[1]);
      return to > from && (to - from) * long >= Math.min(STRIP, long / 2);
    }).length;
  }

  // All of the square edge when it's in the view; else what the view and, further out, the panels leave of it, with a piece of
  // each side in sight.
  fitted() {
    const { paper, view, covered } = this, px = view.mmPerPx(), axes = [view.right(), view.up()], turn = this.turned, V = THREE.Vector2;
    const across = (v) => axes.map((a) => v.dot(a) / px), [ox, oy] = across(this.mark.sub(view.target));
    const [ux, uy] = across(new THREE.Vector3(1, 0, 0).applyQuaternion(turn)), [vx, vy] = across(new THREE.Vector3(0, 1, 0).applyQuaternion(turn));
    const seen = (b) => {            // where a part of the plane is in the view, px from its middle
      const out = new THREE.Box2();
      for (const x of [b.min.x, b.max.x]) for (const y of [b.min.y, b.max.y]) out.expandByPoint(new V(ox + x * ux + y * vx, oy + x * uy + y * vy));
      return out;
    };
    const W = view.width / 2 - INSET, H = view.height / 2 - INSET, free = new THREE.Box2(new V(-W, -H), new V(W, H));
    const all = seen(paper), det = ux * vy - vx * uy;
    const past = Math.max(all.max.x - W, -W - all.min.x, all.max.y - H, -H - all.min.y);
    if (past <= 0 || Math.abs(det) * px * px < 0.02) return paper;       // or seen from its side
    const k = Math.min(past / (Math.min(W, H) / 2), 1);        // the panels count little by little, so nothing jumps
    free.min.add(new V(k * covered.left, k * covered.bottom));
    free.max.sub(new V(k * covered.right, k * covered.top));
    if (free.isEmpty()) return paper;
    // What the view leaves of a part of the plane: a polygon.
    const inView = (b) => {
      let shape = [b.min.clone(), new V(b.max.x, b.min.y), b.max.clone(), new V(b.min.x, b.max.y)];
      for (const [nx, ny, d] of [[ux, vx, free.max.x - ox], [-ux, -vx, ox - free.min.x], [uy, vy, free.max.y - oy], [-uy, -vy, oy - free.min.y]]) {
        const out = (q) => nx * q.x + ny * q.y - d;
        shape = shape.flatMap((q, i) => {
          const r = shape[(i + 1) % shape.length], a = out(q), b = out(r), cross = a * b < 0 ? [new V().lerpVectors(q, r, a / (a - b))] : [];
          return a <= 0 ? [q, ...cross] : cross;
        });
      }
      return shape;
    };
    let shape = inView(paper);
    const left = new THREE.Box2().setFromPoints(shape).getSize(new V());
    if (Math.min(left.x, left.y) < STRIP * px) {
      // The model is out of the view: the plane goes on from it to a point in the view, a strip from its edge.
      const c = free.getCenter(new V()), dx = c.x - ox, dy = c.y - oy, p = new V(), half = new V(STRIP * px, STRIP * px);
      const middle = new V((dx * vy - dy * vx) / det, (dy * ux - dx * uy) / det), near = paper.clampPoint(middle, new V());
      const good = (m) => free.containsBox(seen(new THREE.Box2().expandByPoint(p.lerpVectors(middle, near, m)).expandByVector(half)));
      if (!good(1)) {
        let lo = 0, hi = 1;
        for (let i = 0; i < 40; i++) { const m = (lo + hi) / 2; if (good(m)) lo = m; else hi = m; }
        p.lerpVectors(middle, near, lo);
      }
      shape = inView(paper.clone().expandByPoint(p));
    }
    if (shape.length < 3) return paper;
    // The rectangle around it, each side moved in until a piece of it shows.
    const shown = new THREE.Box2().setFromPoints(shape), wide = { x: Math.hypot(vx, vy), y: Math.hypot(ux, uy) };      // px in a mm along a side
    for (const [on, along] of [['x', 'y'], ['y', 'x']]) {
      const piece = (v) => {         // px of the side in the view when it's at v
        const ends = shape.flatMap((q, i) => {
          const r = shape[(i + 1) % shape.length], a = q[on] - v, b = r[on] - v;
          return a * b > 0 ? [] : a === b ? [q[along], r[along]] : [q[along] + (r[along] - q[along]) * (a / (a - b))];
        });
        return ends.length ? (Math.max(...ends) - Math.min(...ends)) * wide[on] : 0;
      };
      const best = shape.map((q) => q[on]).reduce((a, b) => (piece(b) > piece(a) ? b : a)), least = Math.min(PIECE, piece(best) / 2);
      for (const end of ['min', 'max']) {
        let out = shown[end][on], good = best;
        if (piece(out) >= least) continue;
        for (let i = 0; i < 40; i++) { const m = (out + good) / 2; if (piece(m) >= least) good = m; else out = m; }
        shown[end][on] = good;
      }
    }
    return shown.isEmpty() ? paper : shown;
  }

  // Puts the square edge there. It grows to take in a cut that comes out of it. → what shows of it, or null.
  surround(plane, cut, step) {
    if (!this.paper) this.fit();
    this.frame.matrixWorldNeedsUpdate = true;
    if (!this.paper) { this.frame.matrix.makeScale(0, 0, 0); return null; }     // nothing to be around: not drawn
    if (cut) this.paper.union(cut);
    const shown = this.narrowed(), at = shown.getCenter(new THREE.Vector2()), size = shown.getSize(new THREE.Vector2());
    this.frame.matrix.compose(new THREE.Vector3(at.x, at.y, 0).applyMatrix4(plane), this.turned, new THREE.Vector3(size.x, size.y, 1));
    this.edge.squares.value.copy(size).divideScalar(step);
    this.edge.from.value.copy(at).divideScalar(step);
    this.edge.from.value.sub(this.edge.from.value.clone().floor());
    return shown;
  }

  // Shapes the plane around what it cuts now, and puts its quad there.
  pour(n, d) {
    const { view, shape, puddle } = this, px = view.mmPerPx(), reach = AROUND * px, plane = this.sheetMatrix(this.mark, 1);
    const cut = [...this.known.values()].filter((k) => k.state !== 'hidden' && this.side(k, n, d) === 'cut');
    const box = this.region(cut, plane, reach), r = DROP * px / 2, spot = new THREE.Vector2(), none = box.isEmpty();
    if (none) {
      const p = this.spot(n, d).applyMatrix4(plane.clone().invert());
      if (!this.paper) this.fit();
      const shown = this.paper && this.narrowed();
      spot.set(p.x, p.y);
      if (shown && shown !== this.paper) shown.clone().expandByScalar(-r).clampPoint(spot, spot);
      box.setFromCenterAndSize(spot, new THREE.Vector2(2 * r, 2 * r));
    }
    const at = box.getCenter(new THREE.Vector2()), size = box.getSize(new THREE.Vector2()), middle = new THREE.Vector3(at.x, at.y, 0).applyMatrix4(plane);
    const there = this.sheetMatrix(middle, 1);
    const key = [this.version, ...there.elements, size.x, size.y, px].map((v) => v.toPrecision(12)).join();
    puddle.draw(key, there, Math.max(size.x, 2 * r), Math.max(size.y, 2 * r), reach, 2 * this.size, none ? [] : cut, { x: 0, y: 0, r });
    this.sheet.matrix.copy(this.sheetMatrix(middle, puddle.across));
    this.sheet.matrixWorldNeedsUpdate = true;
    const step = niceStep(px * SQUARE);
    shape.squares.value = puddle.across / step;
    shape.from.value.copy(at).divideScalar(step);
    shape.from.value.sub(shape.from.value.clone().floor());      // small numbers: the graphics card's have seven digits
    const shown = this.surround(plane, none ? null : box, step), { paper } = this;
    // The puddle may come out of the whole edge a little, never out of a narrowed one.
    const rim = (v, end, middle) => (none || !shown || Math.abs(v - end) < 0.01 * px ? Math.sign(v - middle) : (v - middle) / puddle.across);
    shape.rim.value.set(...(shown ? [rim(shown.min.x, paper.min.x, at.x), rim(shown.min.y, paper.min.y, at.y), rim(shown.max.x, paper.max.x, at.x), rim(shown.max.y, paper.max.y, at.y)] : [-1, -1, 1, 1]));
    shape.wide.value = this.mode === 'locked' ? 2.2 : 1.1;      // px
    shape.dpr.value = view.renderer.getPixelRatio();
  }

  draw() {
    this.aim();
    this.group.visible = true;
    const n = this.normal, d = this.distance;
    this.waiting = [];               // the parts still to be checked
    this.whole = this.sheetMatrix(this.sheetMiddle(n), this.size);
    this.pour(n, d);
    for (const leaf of this.parts.leaves.values()) {
      const k = this.known.get(leaf);
      if (!k) continue;
      const planes = this.planesOf(k, n, d);
      for (const o of leaf.obj.children) o.material.clippingPlanes = planes;
      const kind = this.cutOf(k, n, d);
      if (kind || k.pieces) this.dress(leaf, k, kind);
      this.fade(leaf, k, this.side(k, n, d));
    }
  }

  // The half that is cut away, almost transparent: nothing on it can be clicked.
  fade(leaf, k, side) {
    if (!k.gone) {
      if (side === 'kept') return;
      const look = { transparent: true, depthWrite: false, clippingPlanes: this.away };
      k.gone = [new THREE.Mesh(k.mesh.geometry, new THREE.MeshStandardMaterial({ ...look, opacity: GONE, roughness: 0.75, metalness: 0.05 })),
        new THREE.LineSegments(leaf.obj.children[1].geometry, new THREE.LineBasicMaterial({ ...look, opacity: GONE_EDGE, color: 0x000000 }))];
      for (const o of k.gone) { o.matrixAutoUpdate = false; o.renderOrder = 4; this.group.add(o); }
    }
    k.gone[0].material.color.set(leaf.color ?? 0x999999);
    for (const o of k.gone) { o.visible = side !== 'kept' && k.state !== 'hidden'; o.matrix.copy(k.matrix); o.matrixWorldNeedsUpdate = true; }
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
      cap.matrix.copy(this.whole);      // the same for all, or two in one place would flicker
      back.renderOrder = front.renderOrder = 10 + k.order;
      cap.renderOrder = 10 + k.order + 0.5;
    }
    for (const o of [back, front, inside]) o.matrix.copy(k.matrix);
    for (const o of k.pieces) o.matrixWorldNeedsUpdate = true;
  }

  forget(leaf) {
    const k = this.known.get(leaf);
    this.known.delete(leaf);
    for (const o of k?.gone ?? []) { this.group.remove(o); o.material.dispose(); }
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
      free(this.known.get(leaf).mesh.geometry);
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
