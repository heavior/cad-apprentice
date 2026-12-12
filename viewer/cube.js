// The orientation cube: turns with the view and shows the X, Y and Z axes. Clicking a face, an edge
// or a corner looks at the model from there; the part under the mouse lights up first, so the person
// sees which view a click gives. FRONT looks along +Y, as in Fusion and OpenSCAD.
import * as THREE from 'three';

const SIZE = 140;                       // CSS px
const AXES = [[0xd03b3b, 'X'], [0x3b9d3b, 'Y'], [0x3b6fd0, 'Z']];

function label(text, color = '#2b3138', bg = '#eef1f4') {
  const c = document.createElement('canvas');
  c.width = c.height = 128;
  const g = c.getContext('2d');
  g.fillStyle = bg; g.fillRect(0, 0, 128, 128);
  g.strokeStyle = '#9aa3ac'; g.lineWidth = 4; g.strokeRect(2, 2, 124, 124);
  g.fillStyle = color; g.font = `600 ${text.length > 5 ? 22 : 26}px system-ui, sans-serif`;
  g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(text, 64, 66);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

function letter(text, color) {
  const c = document.createElement('canvas');
  c.width = c.height = 64;
  const g = c.getContext('2d');
  g.fillStyle = color; g.font = '700 44px system-ui, sans-serif';
  g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(text, 32, 34);
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(c), depthTest: false }));
  s.scale.setScalar(0.55);
  s.renderOrder = 2;
  return s;
}

export class Cube {
  constructor(canvas, view) {
    this.view = view;
    this.canvas = canvas;
    this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
    this.renderer.setPixelRatio(window.devicePixelRatio);
    this.renderer.setSize(SIZE, SIZE);
    this.scene = new THREE.Scene();
    this.camera = new THREE.OrthographicCamera(-2.5, 2.5, 2.5, -2.5, 0.1, 20);

    // BoxGeometry's faces are +X, -X, +Y, -Y, +Z, -Z with their text upright along +Y. Turned a
    // quarter round X, its +Y becomes our +Z (up) and its +Z our -Y (front).
    const names = ['RIGHT', 'LEFT', 'TOP', 'BOTTOM', 'FRONT', 'BACK'];
    this.cube = new THREE.Mesh(new THREE.BoxGeometry(2, 2, 2),
      names.map((n) => new THREE.MeshBasicMaterial({ map: label(n) })));
    this.cube.rotation.x = Math.PI / 2;
    this.scene.add(this.cube);

    const o = new THREE.Vector3(-1.05, -1.05, -1.05);
    AXES.forEach(([color, name], i) => {
      const dir = new THREE.Vector3().setComponent(i, 1);
      this.scene.add(new THREE.ArrowHelper(dir, o, 2.75, color, 0.32, 0.18));
      const s = letter(name, `#${color.toString(16).padStart(6, '0')}`);
      s.position.copy(o).addScaledVector(dir, 3.05);
      this.scene.add(s);
    });

    // The lit patch under the mouse: a thin box just over the cube's skin, sized to the face, edge or
    // corner a click there would pick.
    this.glow = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1),
      new THREE.MeshBasicMaterial({ color: 0x1971c2, transparent: true, opacity: 0.45, depthWrite: false }));
    this.glow.visible = false;
    this.scene.add(this.glow);

    this.raycaster = new THREE.Raycaster();
    canvas.addEventListener('click', (e) => {
      const dir = this.pick(e);
      if (dir) view.setLook(dir);
    });
    // The mouse's last spot over the cube: when the cube turns under a still mouse, the lit patch
    // follows what's under it now.
    canvas.addEventListener('pointermove', (e) => { this.mouse = { clientX: e.clientX, clientY: e.clientY }; this.hover(this.pick(e)); });
    canvas.addEventListener('pointerleave', () => { this.mouse = null; this.hover(null); });
  }

  // draw: false when frame() is about to draw anyway.
  hover(dir, draw = true) {
    this.canvas.style.cursor = dir ? 'pointer' : 'default';
    const key = dir ? dir.toArray().join() : '';
    if (key === this.lit) return;
    this.lit = key;
    this.glow.visible = !!dir;
    if (dir) {
      // Along an axis the pick is 1 or -1: the patch spans the outer band from 0.6 to the skin.
      // Along an axis where it is 0: the middle, -0.6 to 0.6.
      const size = dir.toArray().map((v) => (v ? 0.42 : 1.2));
      this.glow.scale.fromArray(size);
      this.glow.position.fromArray(dir.toArray().map((v) => v * 0.81));
    }
    if (draw) this.frame(true);
  }

  // The look direction for a click: each of x, y, z is -1, 0 or 1 by where on the cube it landed.
  pick(e) {
    const r = this.canvas.getBoundingClientRect();
    const ndc = new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    this.raycaster.setFromCamera(ndc, this.camera);
    const h = this.raycaster.intersectObject(this.cube)[0];
    if (!h) return null;
    const p = h.point;          // the cube spans -1..1 on each axis
    const s = (v) => (v > 0.6 ? 1 : v < -0.6 ? -1 : 0);
    return new THREE.Vector3(s(p.x), s(p.y), s(p.z));
  }

  // Draws when the view turned. force: draw anyway (a picture copies the canvas right after).
  frame(force = false) {
    const key = this.view.camera.quaternion.toArray().map((v) => v.toFixed(6)).join();
    if (!force && key === this.drawn) return;
    this.drawn = key;
    this.camera.quaternion.copy(this.view.camera.quaternion);
    this.camera.position.copy(this.view.back()).multiplyScalar(8);
    this.camera.updateMatrixWorld();
    if (this.mouse) this.hover(this.pick(this.mouse), false);
    this.renderer.render(this.scene, this.camera);
  }
}
