// The 3D view: renderer, camera, light, grid and the mouse controls.
// Sizes are mm, Z is up. The camera is orthographic: what it shows is set by `target` (the middle
// of the view), the camera's turn (`camera.quaternion`) and `half` (half the view's height, in mm).
// The camera's position is worked out from those each frame, outside the model.
import * as THREE from 'three';
import { MAC } from './keys.js';

THREE.Object3D.DEFAULT_UP.set(0, 0, 1);
const Z = new THREE.Vector3(0, 0, 1);
const TURN_PER_PX = 0.008;          // radians
const LOOK_TIME = 300;              // ms for a view change from the cube
const GRID_PX = 30;                 // the grid's squares are at least this many px across
const GRID_CELLS = 120;             // squares along each side: wider than the view at any zoom

export function niceStep(x) {       // 1, 2 or 5 times a power of ten, at least x
  const p = 10 ** Math.floor(Math.log10(x));
  return [1, 2, 5, 10].find((m) => m * p >= x) * p;
}

export class View3D {
  constructor(host) {
    this.host = host;
    this.renderer = new THREE.WebGLRenderer({ antialias: true, stencil: true });     // the stencil fills cut faces (section.js)
    this.renderer.localClippingEnabled = true;
    this.renderer.setPixelRatio(window.devicePixelRatio);
    this.renderer.setClearColor(0xffffff);
    this.canvas = this.renderer.domElement;
    host.prepend(this.canvas);
    this.canvas.addEventListener('webglcontextrestored', () => { this.renderer.setClearColor(0xffffff); this.dirty = true; });

    this.scene = new THREE.Scene();
    this.camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 1000);
    this.scene.add(new THREE.HemisphereLight(0xffffff, 0x8a8f96, 1.6));
    const sun = new THREE.DirectionalLight(0xffffff, 1.8);
    sun.position.set(0.5, 1, 1);
    this.camera.add(sun);
    this.scene.add(this.camera);
    this.model = new THREE.Group();          // one child per part, made by parts.js
    this.scene.add(this.model);

    this.target = new THREE.Vector3();
    this.half = 50;
    this.keepZUp = false;
    this.pivot = null;                       // the point the mouse turns the view about
    this.bounds = new THREE.Box3();          // every loaded part, shown or not
    this.grid = null;
    this.gridKey = '';                       // the step and place the grid was made for
    this.look = null;                        // a view change in progress
    this.raycaster = new THREE.Raycaster();
    this.dirty = true;                       // the scene changed: draw on the next frame
    this.drawn = '';                         // the camera as last drawn
    // Locked while a picture has marks on it: nothing moves the view, and each try calls
    // onBlocked(steady), steady for the 3D mouse's stream of moves.
    this.locked = false;
    this.onBlocked = null;
    this.cut = null;                         // Section view (section.js puts itself here)

    new ResizeObserver(() => this.resize()).observe(host);
    this.renderer.setSize(host.clientWidth, host.clientHeight);
    this.setLook(new THREE.Vector3(1, -1.2, 0.9), false);
    this.mouse();
  }

  // Takes the host's size now. Not while locked: the marks are on the picture at this size.
  resize() {
    if (this.locked) return;
    this.renderer.setSize(this.host.clientWidth, this.host.clientHeight);
    this.dirty = true;
  }

  // false, and onBlocked is told, while locked.
  free(steady = false) {
    if (this.locked) this.onBlocked?.(steady);
    return !this.locked;
  }

  // ----- what's where -----
  get width() { return this.canvas.clientWidth || 1; }
  get height() { return this.canvas.clientHeight || 1; }
  mmPerPx() { return (2 * this.half) / this.height; }
  axis(i) { return new THREE.Vector3().setFromMatrixColumn(new THREE.Matrix4().makeRotationFromQuaternion(this.camera.quaternion), i); }
  right() { return this.axis(0); }
  up() { return this.axis(1); }
  back() { return this.axis(2); }            // from the model toward the person

  // Parts that can be clicked on: shown, not see-through.
  // see: see-through parts too (a right-click picks them, as Fusion does).
  solids(see = false) {
    const out = [];
    const ok = (s) => s === 'shown' || (see && s === 'ghost');
    this.model.traverse((o) => { if (o.userData.solid && o.parent.visible && ok(o.parent.userData.leaf?.state)) out.push(o); });
    return out;
  }

  // The point on a shown part under a spot on the canvas (CSS px), and the part.
  hit(x, y, see = false) { return this.hitNdc(new THREE.Vector2((x / this.width) * 2 - 1, -(y / this.height) * 2 + 1), this.camera, this.solids(see)); }

  // The same for a spot given from -1 to 1 across the view, with any camera and parts: a picture
  // asks with the camera and the parts it was taken with.
  hitNdc(ndc, camera = this.camera, solids = this.solids()) {
    this.raycaster.setFromCamera(ndc, camera);
    if (this.cut?.on) return this.cut.first(this.raycaster, solids);
    const h = this.raycaster.intersectObjects(solids, false)[0];
    return h ? { point: h.point, leaf: h.object.parent.userData.leaf, tri: h.faceIndex } : null;
  }

  // Which shown part is seen at each pixel of a w × h picture of the view: one draw with each part in
  // a color of its own, read back. id[y * w + x] is an index into leaves, or -1 for empty space;
  // rows run top down, as on screen.
  partMap(w, h, camera = this.camera, solids = this.solids()) {
    if (this.renderer.getContext().isContextLost()) throw new Error('the WebGL context is lost');
    const scene = new THREE.Scene();
    const leaves = [], made = [], cut = this.cut?.on ? this.cut : null;
    for (const s of solids) {
      const leaf = s.parent.userData.leaf;
      let i = leaves.indexOf(leaf);
      if (i < 0) i = leaves.push(leaf) - 1;
      const n = i + 1;                       // 0 is empty space
      const id = new THREE.Vector3((n & 255) / 255, ((n >> 8) & 255) / 255, ((n >> 16) & 255) / 255);
      const mat = new THREE.ShaderMaterial({
        uniforms: { id: { value: id } },
        vertexShader: `#include <clipping_planes_pars_vertex>
          void main() {
            #include <begin_vertex>
            #include <project_vertex>
            #include <clipping_planes_vertex>
          }`,
        fragmentShader: `#include <clipping_planes_pars_fragment>
          uniform vec3 id;
          void main() {
            #include <clipping_planes_fragment>
            gl_FragColor = vec4(id, 1.0);
          }`,
        side: s.material.side,              // as on screen
        clipping: !!cut,
      });
      const mesh = new THREE.Mesh(s.geometry, mat);
      mesh.matrixAutoUpdate = false;
      s.updateWorldMatrix(true, false);      // a part that loaded since the last frame
      mesh.matrix.copy(s.matrixWorld);
      scene.add(mesh);
      made.push(mat);
      if (cut) Object.assign(mat, cut.map(scene, s, id, made));
    }
    const target = new THREE.WebGLRenderTarget(w, h, { stencilBuffer: !!cut });
    const r = this.renderer, was = r.getRenderTarget(), clear = r.getClearColor(new THREE.Color()), alpha = r.getClearAlpha();
    r.setRenderTarget(target);
    r.setClearColor(0x000000, 1);
    r.clear();
    r.render(scene, camera);
    const px = new Uint8Array(w * h * 4);
    r.readRenderTargetPixels(target, 0, 0, w, h, px);
    r.setRenderTarget(was);
    r.setClearColor(clear, alpha);
    target.dispose();
    for (const m of made) m.dispose();
    const id = new Int32Array(w * h);
    for (let y = 0; y < h; y++) {
      const row = (h - 1 - y) * w;           // the target's rows run bottom up
      for (let x = 0; x < w; x++) {
        const k = (row + x) * 4;
        id[y * w + x] = (px[k] | (px[k + 1] << 8) | (px[k + 2] << 16)) - 1;
      }
    }
    return { w, h, id, leaves };
  }

  // The bounding box of the parts that are shown or see-through, or of all of them if none are.
  visibleBox() {
    const box = new THREE.Box3();
    for (const o of this.model.children) if (o.visible) box.expandByObject(o);
    return box.isEmpty() ? this.bounds.clone() : box;
  }

  partsChanged() {
    this.bounds.makeEmpty();
    for (const o of this.model.children) this.bounds.expandByObject(o);
    this.gridKey = '';
    this.dirty = true;
  }

  // ----- the grid on the plate, just under the lowest part -----
  // Its step follows the zoom (1, 2 or 5 times a power of ten, squares at least GRID_PX across), and
  // it follows the spot where the view's middle line meets the plate (the target's own x, y when
  // looking almost level), so it reaches past the screen's edges at any zoom. Its lines
  // stay on whole steps from the origin, so they don't slide while the view moves.
  // Seen from below it isn't drawn: it would lie over the model. Level counts as above.
  updateGrid() {
    if (this.bounds.isEmpty()) {
      if (this.grid) { this.scene.remove(this.grid); this.grid.dispose(); this.grid = null; this.gridKey = ''; }
      return;
    }
    const step = niceStep(this.mmPerPx() * GRID_PX);
    const hop = step * 10;                   // the grid moves in jumps of 10 squares: no rebuild each frame
    const size = this.bounds.getSize(new THREE.Vector3());
    const z = this.bounds.min.z - Math.max(size.x, size.y, 1) * 0.002;
    const look = new THREE.Vector3(0, 0, -1).applyQuaternion(this.camera.quaternion);
    let mx = this.target.x, my = this.target.y;
    if (Math.abs(look.z) > 0.25) {
      const t = (z - this.target.z) / look.z;
      mx += t * look.x; my += t * look.y;
    }
    const x = Math.round(mx / hop) * hop, y = Math.round(my / hop) * hop;
    const key = [step, x, y, z].join(), above = look.z < 1e-6;
    if (key === this.gridKey) { this.grid.visible = above; return; }
    if (this.grid) { this.scene.remove(this.grid); this.grid.dispose(); }
    this.grid = new THREE.GridHelper(GRID_CELLS * step, GRID_CELLS, 0xdde1e5, 0xdde1e5);
    this.grid.rotation.x = Math.PI / 2;
    this.grid.position.set(x, y, z);
    this.grid.visible = above;
    this.scene.add(this.grid);
    this.gridStep = step;
    this.gridKey = key;
    this.dirty = true;
  }

  // ----- turning the view -----
  // Keeps Z pointing up on the screen: the view's right side stays level.
  level() {
    const q = this.camera.quaternion;
    const fwd = this.back().negate();
    let right = new THREE.Vector3().crossVectors(fwd, Z);
    if (right.lengthSq() < 1e-8) right = this.right().setZ(0);   // looking straight down or up
    if (right.lengthSq() < 1e-8) right.set(1, 0, 0);
    right.normalize();
    const up = new THREE.Vector3().crossVectors(right, fwd).normalize();
    q.setFromRotationMatrix(new THREE.Matrix4().makeBasis(right, up, fwd.negate()));
  }

  turnAbout(point, q) {
    if (!this.free()) return;
    this.camera.quaternion.premultiply(q);
    this.target.sub(point).applyQuaternion(q).add(point);
    if (this.keepZUp) this.level();
  }

  // Looks from a direction (a vector from the model toward the person), fitting the shown parts.
  setLook(from, animate = true) {
    const back = from.clone().normalize();
    const up = Math.abs(back.z) > 0.99 ? new THREE.Vector3(0, 1, 0) : Z.clone();
    const right = new THREE.Vector3().crossVectors(up, back).normalize();
    const q = new THREE.Quaternion().setFromRotationMatrix(
      new THREE.Matrix4().makeBasis(right, new THREE.Vector3().crossVectors(back, right), back));
    this.lookAt(q, animate);
  }

  fit(animate = true) { this.lookAt(this.camera.quaternion.clone(), animate); }

  // Fills the view with some parts (their 3D objects), keeping the way it looks at them.
  fitTo(objs) {
    const box = new THREE.Box3();
    for (const o of objs) box.expandByObject(o);
    if (!box.isEmpty()) this.lookAt(this.camera.quaternion.clone(), true, box);
  }

  lookAt(q, animate, box = this.visibleBox()) {
    if (!this.free()) return;
    const target = box.isEmpty() ? new THREE.Vector3() : box.getCenter(new THREE.Vector3());
    let half = 50;
    if (!box.isEmpty()) {
      const m = new THREE.Matrix4().makeRotationFromQuaternion(q);
      const r = new THREE.Vector3().setFromMatrixColumn(m, 0), u = new THREE.Vector3().setFromMatrixColumn(m, 1);
      let w = 0, h = 0;
      for (let i = 0; i < 8; i++) {
        const p = new THREE.Vector3(i & 1 ? box.max.x : box.min.x, i & 2 ? box.max.y : box.min.y, i & 4 ? box.max.z : box.min.z).sub(target);
        w = Math.max(w, Math.abs(p.dot(r))); h = Math.max(h, Math.abs(p.dot(u)));
      }
      half = Math.max(h, w / (this.width / this.height), 1) * 1.15;
    }
    this.pivot = null;
    // The new middle is nearer or farther along the line of sight, which shows nowhere. That step is
    // taken now, so a cutting plane that stays on the screen doesn't slide through the model with it.
    if (this.cut?.follows) {
      const was = this.target.clone(), b = this.back();
      this.target.addScaledVector(b, target.clone().sub(was).dot(b));
      this.cut.slide(was, this.target);
    }
    if (!animate) { this.camera.quaternion.copy(q); this.target.copy(target); this.half = half; return; }
    this.look = { t0: performance.now(), q0: this.camera.quaternion.clone(), q1: q,
      p0: this.target.clone(), p1: target, h0: this.half, h1: half };
  }

  // The view at a share t of the change in progress.
  lookStep(t) {
    const L = this.look, e = t * t * (3 - 2 * t);
    this.camera.quaternion.slerpQuaternions(L.q0, L.q1, e);
    this.target.lerpVectors(L.p0, L.p1, e);
    this.half = L.h0 * (L.h1 / L.h0) ** e;
    if (t === 1) this.look = null;
  }

  stopLook() { this.look = null; }
  endLook() { if (this.look) this.lookStep(1); }

  // ----- the mouse -----
  // Drag turns about the point under the mouse; right-drag, middle-drag or shift-drag moves;
  // the wheel (or a trackpad pinch) zooms toward the mouse. No glide after letting go.
  // The comment layer over the view hands its presses here too, until the first mark.
  // While Section view's plane is unlocked to move, the turn is the plane's.
  // onPress(e) sees each press first: true when it takes it (a part being moved, move.js).
  mouse() {
    const el = this.canvas;
    el.addEventListener('contextmenu', (e) => e.preventDefault());
    // One pointer at a time: a second finger down during a drag does nothing.
    let down = null;
    const up = (e) => { if (e.pointerId === down) { down = null; this.letGo(); } };
    el.addEventListener('pointerdown', (e) => {
      if (down !== null && down !== e.pointerId) return;
      // A pointer already gone can't be captured; then this press is over before it starts.
      try { el.setPointerCapture(e.pointerId); } catch { return; }
      down = e.pointerId;
      if (!this.onPress?.(e)) this.grab(e);
    });
    el.addEventListener('pointermove', (e) => { if (e.pointerId === down) this.drag(e); });
    el.addEventListener('pointerup', up);
    el.addEventListener('pointercancel', up);
    el.addEventListener('lostpointercapture', up);
    el.addEventListener('wheel', (e) => this.wheel(e), { passive: false });
  }

  // On a Mac a Ctrl-press is a right press: it moves the view, and a Ctrl-click opens the menu (app.js).
  grab(e, move = e.button !== 0 || e.shiftKey || (MAC && e.ctrlKey)) {
    this.stopLook();
    this.dragging = { x: e.clientX, y: e.clientY, move };
    if (!move) {
      const r = this.canvas.getBoundingClientRect();
      this.pivot = this.hit(e.clientX - r.left, e.clientY - r.top)?.point
        ?? this.pivot ?? this.visibleBox().getCenter(new THREE.Vector3());
    }
  }

  drag(e) {
    const d = this.dragging;
    if (!d) return;
    const dx = e.clientX - d.x, dy = e.clientY - d.y;
    d.x = e.clientX; d.y = e.clientY;
    if (d.move) this.pan(dx, dy);
    else this.orbit(dx, dy);
  }

  letGo() { this.dragging = null; }

  wheel(e) {
    e.preventDefault();
    this.stopLook();
    const lines = e.deltaMode === 1 ? 16 : 1;
    const r = this.canvas.getBoundingClientRect();
    this.zoomAt(e.clientX - r.left, e.clientY - r.top, Math.exp(e.deltaY * lines * (e.ctrlKey ? 0.01 : 0.0015)));
  }

  orbit(dx, dy) {
    if (this.cut?.holds) {                   // "Move the plane": the plane follows the hand, the view stays
      if (!this.free()) return;
      const q = new THREE.Quaternion().setFromAxisAngle(this.up(), dx * TURN_PER_PX);
      this.cut.turn(q.premultiply(new THREE.Quaternion().setFromAxisAngle(this.right(), dy * TURN_PER_PX)));
      return;
    }
    const spin = new THREE.Quaternion().setFromAxisAngle(this.keepZUp ? Z : this.up(), -dx * TURN_PER_PX);
    const tilt = new THREE.Quaternion().setFromAxisAngle(this.right(), -dy * TURN_PER_PX);
    const q = spin.clone().multiply(tilt);
    // Don't tip over the top or the bottom: past them the screen's up would point below the horizon,
    // and keeping Z up would then flip the view around.
    if (this.keepZUp && this.up().applyQuaternion(q).z < -1e-6) q.copy(spin);
    this.turnAbout(this.pivot ?? this.target.clone(), q);
  }

  pan(dx, dy) {
    if (!this.free()) return;
    const k = this.mmPerPx();
    this.target.addScaledVector(this.right(), -dx * k).addScaledVector(this.up(), dy * k);
  }

  // Zooms by factor f, keeping the point under (x, y) in place.
  zoomAt(x, y, f) {
    if (!this.free()) return;
    const half = THREE.MathUtils.clamp(this.half * f, 0.05, 1e7);   // 0.1 mm to 20 km tall
    const k = this.mmPerPx();
    const spot = this.target.clone()
      .addScaledVector(this.right(), (x - this.width / 2) * k)
      .addScaledVector(this.up(), -(y - this.height / 2) * k);
    this.target.sub(spot).multiplyScalar(half / this.half).add(spot);
    this.half = half;
  }

  // ----- each frame -----
  // Draws only when the camera moved or the scene changed, so a still view costs nothing.
  // force: draw anyway (a picture copies the canvas right after). true when it drew.
  frame(now, force = false) {
    if (this.look) {
      this.lookStep(Math.min((now - this.look.t0) / LOOK_TIME, 1));
    } else if (this.keepZUp && !this.locked) this.level();

    // The camera sits outside everything, the grid included, so nothing gets cut off however the
    // view has moved.
    this.updateGrid();
    const sphere = (this.bounds.isEmpty() ? new THREE.Box3(new THREE.Vector3(-50, -50, 0), new THREE.Vector3(50, 50, 50)) : this.bounds)
      .getBoundingSphere(new THREE.Sphere());
    const reach = Math.max(sphere.radius, this.grid ? GRID_CELLS * this.gridStep * 0.71 + this.target.distanceTo(this.grid.position) : 0);
    const dist = this.target.distanceTo(sphere.center) + 2 * reach + 1;
    const cam = this.camera;
    cam.position.copy(this.target).addScaledVector(this.back(), dist);
    const aspect = this.width / this.height;
    cam.left = -this.half * aspect; cam.right = this.half * aspect;
    cam.top = this.half; cam.bottom = -this.half;
    cam.near = 0.1; cam.far = 2 * dist;
    cam.updateProjectionMatrix();
    cam.updateMatrixWorld();
    this.cut?.update(now);
    const key = [...cam.quaternion.toArray(), ...this.target.toArray(), this.half, this.width, this.height]
      .map((v) => v.toFixed(6)).join();
    if (!force && !this.dirty && key === this.drawn) return false;
    this.renderer.render(this.scene, cam);
    this.drawn = key;
    this.dirty = false;
    return true;
  }

  // How far the camera is from the middle of the view now (for the 3D mouse's view matrix).
  distance() { return this.camera.position.distanceTo(this.target); }
}
