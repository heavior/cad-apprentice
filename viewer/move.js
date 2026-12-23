// Moving parts (README § What the person can do, Move parts): drag a part that moves to turn or slide
// it on its joints. Always on, except while Measure or Comment is. Grabbing a part moves its grip driver,
// the driver of the outermost joint in its chain, and every part that moves with that driver follows. A
// drag anywhere else turns the view, and so does an Option-drag (Alt on a PC) that starts on such a part.
// A press moves nothing until the mouse has gone START px, so a click or a double-click leaves the part be.
//
// One method for every joint: the point grabbed stays in the part's own frame, and each move of the
// mouse looks for the driver value that puts that point, posed (the part's place · pose), closest to
// the mouse on screen. Where the point hardly moves on screen as the value changes (a hinge seen
// edge-on, a slide seen end-on), the value changes by one step per 4 px of mouse travel instead. A step here
// is the slider's, or a hundredth of the range if that's more: a fine step alone moves next to nothing.
// The page hands over drive(driver, value, end, exact), which moves the driver as its slider does and
// gives back the value as shown (exact: put it back at that value, not rounded to the slider's step);
// about(driver), the panel's parameter for it; tip(text, x, y), null text hiding it; and free(),
// whether a drag may move a part (not while Measure is on).
import * as THREE from 'three';
import { poseOf } from './parts.js';

const EDGE_ON = 0.3;        // px the grabbed point moves on screen per step, under which the drag goes by travel
const PX_PER_STEP = 4;      // px of mouse travel per step when it does
const START = 4;            // px from the press before the part moves, as for a click elsewhere on the view
const REFINE = 30;          // rounds narrowing in between the best step's neighbors
const LIGHT = 0x1c3f66;     // the glow of the mechanism under the mouse, and of the one being dragged

export class Move {
  constructor(view, parts, { drive, about, tip, free }) {
    Object.assign(this, { view, parts, drive, about, tip, free });
    this.paused = false;            // while commenting
    this.grab = null;               // the drag in progress
    this.lit = new Set();           // the parts lit: the mechanism under the mouse, or being dragged
    view.onPress = (e) => this.press(e);
    const c = view.canvas;
    c.addEventListener('pointermove', (e) => this.drag(e));
    c.addEventListener('pointerup', (e) => this.letGo(e));
    // A lost pointer (the browser took it, a touch turned into a scroll) ends the drag where it is: each
    // step already went out as a slider move, and only Esc undoes one.
    c.addEventListener('pointercancel', (e) => this.letGo(e));
    c.addEventListener('pointerleave', () => { if (!this.grab) this.hover(null); });
    // Esc during a drag puts the value back. Heard before anything else, and marked taken, so the same
    // Esc doesn't also stop the Customizer's render or the agent's round.
    addEventListener('keydown', (e) => {
      if (e.key !== 'Escape' || !this.grab) return;
      e.preventDefault();
      this.cancel();
    }, true);
  }

  get table() { return this.parts.table; }

  // Commenting: a drag in progress goes back to where it began.
  pause(paused) {
    this.paused = paused;
    if (paused) { this.cancel(); this.hover(null); }
  }

  // The joint table changed (a new scene): a drag goes on in the driver's new range, or ends if the
  // part no longer moves with it.
  tableChanged() {
    if (this.grab) {
      const g = this.gripOf(this.grab.leaf);
      if (g && g.name === this.grab.grip.name && !g.rebuild) this.grab.grip = g; else this.cancel();
    }
    if (!this.grab) this.hover(null);
  }

  // The driver a part's drag moves, and whether it may: null for a part on no joint.
  gripOf(leaf) {
    const on = this.table?.moving?.[leaf?.part];
    const d = on && this.table.drivers[on.grip];
    return d ? { name: on.grip, ...d } : null;
  }

  // The parts that move with a driver: any joint in their chain has it as its driver.
  mechanism(driver) {
    const rows = new Map(this.table.joints.map((r) => [r.name, r])), out = new Set();
    for (const [part, on] of Object.entries(this.table.moving)) {
      for (let j = on.joint, seen = 0; rows.has(j) && seen < rows.size; j = rows.get(j).parent, seen++)
        if (rows.get(j).by === driver) { out.add(part); break; }
    }
    return out;
  }

  // ----- the hover -----
  // The page asks with the hit under the mouse (or null): the hand shows over a part to drag, every
  // part that would move with it lights up, and the words for the tip come back (null: the page's own words).
  // keyed: a key that makes a drag turn or move the view is held, so there is no hand.
  hover(hit, keyed = false) {
    const g = hit && !keyed && !this.paused && this.free() ? this.gripOf(hit.leaf) : null;
    const drags = !!g && !g.rebuild;
    this.light(drags ? g.name : null);
    this.view.canvas.style.cursor = drags ? 'grab' : '';
    if (!g) return null;
    if (g.rebuild) return `${this.parts.called(hit.leaf.path)} changes shape with ${this.label(g.name)}, so it moves on the slider only`;
    return `${this.parts.called(hit.leaf.path)} · ${this.label(g.name)}: ${this.say(g.name, this.valueOf(g))}`;
  }

  // The driver's value the parts are posed at.
  valueOf(g) { const v = this.parts.values[g.name]; return Number.isFinite(v) ? v : g.value; }

  label(driver) { return this.about(driver)?.label || driver; }
  say(driver, v) {
    const p = this.about(driver);
    return `${String(+(+v).toPrecision(12))}${p?.unit ? `\u00a0${p.unit}` : ''}`;     // the unit never wraps away from its number
  }

  light(driver) {
    if (!driver && !this.lit.size) return;
    const now = driver ? this.mechanism(driver) : new Set();
    for (const leaf of this.parts.leaves.values()) {
      if (!leaf.obj) continue;
      const was = this.lit.has(leaf.part), on = now.has(leaf.part);
      if (was && !on) { this.parts.paint(leaf); this.view.dirty = true; }
    }
    this.lit = now;
    this.frame();
  }

  // Each frame: the lit parts keep their glow (the parts list's paint() clears it).
  frame() {
    if (!this.lit.size) return;
    for (const leaf of this.parts.leaves.values()) {
      const m = leaf.obj?.children[0].material;
      if (m && this.lit.has(leaf.part) && m.emissive.getHex() !== LIGHT) { m.emissive.setHex(LIGHT); this.view.dirty = true; }
    }
  }

  // ----- the drag -----
  // A press on a part that can move: true takes it, and the view doesn't turn.
  press(e) {
    if (e.button !== 0 || this.paused || this.grab || !this.free()) return false;
    if (e.shiftKey || e.ctrlKey || e.metaKey || e.altKey) return false;
    const r = this.view.canvas.getBoundingClientRect();
    const h = this.view.hit(e.clientX - r.left, e.clientY - r.top);
    const g = h && this.gripOf(h.leaf);
    if (!g || g.rebuild) return false;
    this.view.stopLook();
    const leaf = h.leaf;
    leaf.obj.updateMatrixWorld(true);
    const local = h.point.clone().applyMatrix4(leaf.obj.matrixWorld.clone().invert());
    const value = this.valueOf(g);
    this.grab = { id: e.pointerId, leaf, local, grip: g, start: value, value, at: [e.clientX - r.left, e.clientY - r.top], going: false };
    return true;
  }

  // Where the grabbed point is on the canvas (CSS px) with the grip driver at v, the others as they are.
  screenAt(v) {
    const { leaf, local, grip } = this.grab;
    const m = leaf.place ? leaf.place.clone() : new THREE.Matrix4();
    const pose = poseOf(this.table, leaf.part, { ...this.parts.values, [grip.name]: v });
    if (pose) m.multiply(pose);
    const p = local.clone().applyMatrix4(m).applyMatrix4(this.view.model.matrixWorld).project(this.view.camera);
    return [(p.x + 1) / 2 * this.view.width, (1 - p.y) / 2 * this.view.height];
  }

  drag(e) {
    const G = this.grab;
    if (!G || e.pointerId !== G.id) return;      // a second finger moves nothing
    const r = this.view.canvas.getBoundingClientRect();
    const at = [e.clientX - r.left, e.clientY - r.top];
    if (!G.going) {
      if (Math.hypot(at[0] - G.at[0], at[1] - G.at[1]) < START) return;
      G.going = true;
      this.light(G.grip.name);
      this.view.canvas.style.cursor = 'grabbing';
    }
    const { min, max } = G.grip, step = Math.max(G.grip.step > 0 ? G.grip.step : 0, (max - min) / 100);
    const clamp = (v) => Math.min(max, Math.max(min, v));
    const v0 = G.value;
    // How far the point moves on screen per step here, and which way as the value rises.
    const up = clamp(v0 + step), down = clamp(v0 - step);
    const [ax, ay] = this.screenAt(up), [bx, by] = this.screenAt(down);
    const rate = up > down ? Math.hypot(ax - bx, ay - by) / ((up - down) / step) : 0;
    let v;
    if (rate < EDGE_ON) {
      let dx = ax - bx, dy = ay - by, n = Math.hypot(dx, dy);
      if (n < 1e-12) { dx = 0; dy = -1; n = 1; }       // no way at all: up on screen raises it
      const travel = ((at[0] - G.at[0]) * dx + (at[1] - G.at[1]) * dy) / n;
      v = clamp(v0 + (travel / PX_PER_STEP) * step);
    } else {
      const off = (x) => { const [sx, sy] = this.screenAt(x); return Math.hypot(sx - at[0], sy - at[1]); };
      // Step each way while the point comes nearer the mouse, then refine between the best's neighbors.
      let best = v0, bestOff = off(v0);
      for (const sign of [1, -1]) {
        let x = v0, d = off(v0);
        for (;;) {
          const nx = clamp(x + sign * step);
          if (nx === x) break;
          const nd = off(nx);
          if (nd >= d) break;
          x = nx; d = nd;
        }
        if (d < bestOff) { best = x; bestOff = d; }
      }
      let lo = clamp(best - step), hi = clamp(best + step);
      for (let i = 0; i < REFINE && hi - lo > 1e-9; i++) {
        const a = lo + (hi - lo) / 3, b = hi - (hi - lo) / 3;
        if (off(a) < off(b)) hi = b; else lo = a;
      }
      v = (lo + hi) / 2;
      if (off(best) < off(v)) v = best;
    }
    G.at = at;
    if (v === G.value) { this.showValue(e); return; }
    G.value = v;
    G.shown = this.drive(G.grip.name, v);
    this.showValue(e);
  }

  // The value next to the mouse during the drag: the panel may be closed.
  showValue(e) {
    const G = this.grab;
    this.tip(`${this.label(G.grip.name)}: ${this.say(G.grip.name, G.shown ?? G.value)}`, e.clientX, e.clientY);
  }

  letGo(e) { if (e?.pointerId === this.grab?.id) this.end(false); }

  // Esc, a comment opened, or the part gone: the value goes back to where the drag began,
  // as it was then, not rounded to the slider's step.
  cancel() { this.end(true); }

  end(back) {
    const G = this.grab;
    if (!G) return;
    this.grab = null;
    if (G.shown !== undefined) {         // a click alone moves nothing
      if (back) this.drive(G.grip.name, G.start, true, true);
      else this.drive(G.grip.name, G.value, true);
    }
    const over = !this.paused && this.free();      // still over the part: lit until the mouse goes elsewhere
    if (!over) this.light(null);
    this.view.canvas.style.cursor = over ? 'grab' : '';
    if (G.going) this.tip(null);
  }
}
