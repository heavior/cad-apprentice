// The shape of the section plane (section.js): a puddle around what it cuts, so its border shows the
// cut and changes as the plane moves. Made on the graphics card for each new place of the plane. The
// cut is drawn looking straight at the plane, and the distance to it, smoothed, gives the border.
import * as THREE from 'three';

const N = 512;                     // points across the picture of the cut
const LEAST = 8;                   // the puddle goes at least this many points past the cut, or its border would look stepped
const FAR = 1.6;                   // distances are kept up to this many times that
const SMOOTH = 5;                  // points the smoothing takes on each side
const ALL = `${Math.log2(N)}.0`;   // the mipmap that is one point: the average of all

const half = { type: THREE.HalfFloatType, depthBuffer: false };
const PASS = 'varying vec2 at; void main() { at = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }';
const pass = (fragmentShader, uniforms) => new THREE.ShaderMaterial({ vertexShader: PASS, fragmentShader, depthTest: false, depthWrite: false, uniforms });

// Both add up in one picture: red, the outline of the cut; green, 1 inside a part.
const add = { side: THREE.DoubleSide, depthTest: false, depthWrite: false, blending: THREE.CustomBlending, blendEquation: THREE.AddEquation,
  blendSrc: THREE.OneFactor, blendDst: THREE.OneFactor };
// From a point inside a closed part, one more face shows its back than its front.
const INSIDE = new THREE.ShaderMaterial({ ...add, vertexShader: 'void main() { gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
  fragmentShader: 'void main() { gl_FragColor = vec4(0.0, gl_FrontFacing ? -1.0 : 1.0, 0.0, 0.0); }' });
// Each triangle that goes through the plane, as the line where it does, wide enough that the thinnest wall is there.
const OUTLINE = new THREE.ShaderMaterial({ ...add, vertexShader: `attribute vec3 a, b, c;
  vec2 cross0(vec3 p, vec3 q) { return mix(p.xy, q.xy, p.z / (p.z - q.z)); }
  void main() {
    mat4 m = viewMatrix * modelMatrix;
    vec3 p = (m * vec4(a, 1.0)).xyz, q = (m * vec4(b, 1.0)).xyz, r = (m * vec4(c, 1.0)).xyz;
    bool u = p.z > 0.0, v = q.z > 0.0, w = r.z > 0.0;
    if (u == v && v == w) { gl_Position = vec4(2.0, 2.0, 2.0, 1.0); return; }
    vec2 s, e;
    if (u == v) { s = cross0(p, r); e = cross0(q, r); } else if (v == w) { s = cross0(p, q); e = cross0(p, r); } else { s = cross0(q, p); e = cross0(q, r); }
    float k = projectionMatrix[0][0] * ${N / 2}.0;
    s *= k; e *= k;
    vec2 way = e - s;
    way = length(way) > 1e-3 ? normalize(way) : vec2(1.0, 0.0);
    vec2 at = mix(s - 0.75 * way, e + 0.75 * way, position.x) + position.y * 0.75 * vec2(-way.y, way.x);
    gl_Position = vec4(at / ${N / 2}.0, 0.0, 1.0);
  }`, fragmentShader: 'void main() { gl_FragColor = vec4(1.0, 0.0, 0.0, 0.0); }' });

// A part's triangles, one instance each.
const made = new WeakMap();
function triangles(geom) {
  let g = made.get(geom);
  if (g) return g;
  const flat = geom.index ? geom.toNonIndexed() : geom, corners = new THREE.InstancedInterleavedBuffer(flat.attributes.position.array, 9, 1);
  g = new THREE.InstancedBufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute([0, -1, 0, 1, -1, 0, 1, 1, 0, 0, 1, 0], 3));
  g.setIndex([0, 1, 2, 0, 2, 3]);
  ['a', 'b', 'c'].forEach((name, i) => g.setAttribute(name, new THREE.InterleavedBufferAttribute(corners, 3, 3 * i)));
  g.instanceCount = corners.count;
  made.set(geom, g);
  geom.addEventListener('dispose', gone);
  return g;
}
const gone = (e) => free(e.target);
// Takes them off the graphics card again.
export function free(geom) {
  made.get(geom)?.dispose();
  made.delete(geom);
}

export class Puddle {
  constructor(renderer) {
    this.renderer = renderer;
    this.key = '';
    this.across = 1;                 // mm, the whole picture
    this.reach = 1;                  // mm from the cut to the border
    this.cut = new THREE.WebGLRenderTarget(N, N, half);
    this.marks = new THREE.WebGLRenderTarget(N, N, { ...half, generateMipmaps: true, minFilter: THREE.LinearMipmapNearestFilter });
    this.a = new THREE.WebGLRenderTarget(N, N, half);
    this.b = new THREE.WebGLRenderTarget(N, N, half);
    this.scene = new THREE.Scene();
    this.camera = new THREE.OrthographicCamera();
    this.camera.matrixAutoUpdate = false;
    const cut = { value: this.cut.texture }, marks = { value: this.marks.texture }, reach = { value: 1 }, from = { value: null };
    this.shared = { reach, from };
    // Inside only where the points around are inside too: a hairline gap between a part's faces isn't a cut.
    this.seed = pass(`uniform sampler2D cut; varying vec2 at;
      float in1(ivec2 p) { return step(0.5, texelFetch(cut, clamp(p, ivec2(0), ivec2(${N - 1})), 0).g); }
      void main() {
        ivec2 p = ivec2(at * ${N}.0);
        gl_FragColor = vec4(max(step(0.5, texelFetch(cut, p, 0).r),
          in1(p) * in1(p + ivec2(1, 0)) * in1(p - ivec2(1, 0)) * in1(p + ivec2(0, 1)) * in1(p - ivec2(0, 1))));
      }`, { cut });
    // The distance to the cut, along the rows and then along the columns. With no cut there, to the drop: a round spot.
    this.rows = pass(`uniform sampler2D from, marks; uniform float reach; uniform vec3 drop; varying vec2 at;
      void main() {
        if (textureLod(marks, vec2(0.5), ${ALL}).r <= 0.0) {
          gl_FragColor = vec4(clamp((length(at * ${N}.0 - drop.xy) - drop.z) / reach + 1.0, 0.0, ${FAR}));
          return;
        }
        float d = ${FAR} * reach;
        ivec2 p = ivec2(at * ${N}.0);
        int most = int(ceil(d));
        for (int i = 0; i <= most; i++) {
          if ((p.x + i < ${N} && texelFetch(from, p + ivec2(i, 0), 0).r > 0.5) || (p.x >= i && texelFetch(from, p - ivec2(i, 0), 0).r > 0.5)) { d = min(d, float(i)); break; }
        }
        gl_FragColor = vec4(d / reach);
      }`, { from, marks, reach, drop: { value: new THREE.Vector3() } });
    this.columns = pass(`uniform sampler2D from, marks; uniform float reach; varying vec2 at;
      void main() {
        ivec2 p = ivec2(at * ${N}.0);
        float d = texelFetch(from, p, 0).r;
        if (textureLod(marks, vec2(0.5), ${ALL}).r > 0.0) {
          int most = int(ceil(reach * ${FAR}));
          for (int i = -most; i <= most; i++) if (p.y + i >= 0 && p.y + i < ${N}) d = min(d, length(vec2(texelFetch(from, p + ivec2(0, i), 0).r, float(i) / reach)));
        }
        gl_FragColor = vec4(d);
      }`, { from, marks, reach });
    this.smooth = pass(`uniform sampler2D from; uniform vec2 way; varying vec2 at;
      void main() {
        float sum = 0.0, all = 0.0;
        for (int i = -${SMOOTH}; i <= ${SMOOTH}; i++) { float k = exp(-${(3 / SMOOTH ** 2).toFixed(4)} * float(i * i)); sum += k * texture2D(from, at + way * float(i)).r; all += k; }
        gl_FragColor = vec4(sum / all);
      }`, { from, way: { value: new THREE.Vector2() } });
    this.screen = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), this.seed);
    this.screen.frustumCulled = false;
  }

  // At each point the distance to the cut, in reaches: the border is where it's 1.
  get texture() { return this.a.texture; }

  // key: what all this depends on. plane: the plane's matrix, with no scale, at the middle of the picture.
  // w, h: mm it has to show; reach: mm. deep: mm the parts go behind the plane at most.
  // parts: [{ mesh, matrix }], the ones it may cut. drop: { x, y, r }, mm, with no cut there.
  draw(key, plane, w, h, reach, deep, parts, drop) {
    if (key === this.key) return;
    this.key = key;
    const wide = Math.max(w, h);
    this.reach = Math.max(reach, wide / (N / LEAST - 2 * FAR));
    this.across = wide + 2 * FAR * this.reach;
    const { renderer: r, camera, scene, across } = this, texel = across / N;
    camera.left = camera.bottom = -across / 2; camera.right = camera.top = across / 2; camera.near = 0; camera.far = deep;
    camera.updateProjectionMatrix();
    camera.matrix.copy(plane);
    camera.updateMatrixWorld(true);
    scene.clear();
    for (const p of parts) {
      for (const [geom, material] of [[p.mesh.geometry, INSIDE], [triangles(p.mesh.geometry), OUTLINE]]) {
        const m = new THREE.Mesh(geom, material);
        m.frustumCulled = m.matrixAutoUpdate = false;
        m.matrix.copy(p.matrix);
        scene.add(m);
      }
    }
    const was = r.getRenderTarget(), clear = r.getClearColor(new THREE.Color()), alpha = r.getClearAlpha();
    const run = (material, from, to) => {
      this.shared.from.value = from.texture;
      this.screen.material = material;
      r.setRenderTarget(to);
      r.render(this.screen, camera);
    };
    r.setClearColor(0x000000, 0);
    r.setRenderTarget(this.cut);
    r.render(scene, camera);
    this.shared.reach.value = this.reach / texel;
    this.rows.uniforms.drop.value.set(drop.x / texel + N / 2, drop.y / texel + N / 2, drop.r / texel);
    run(this.seed, this.cut, this.marks);
    run(this.rows, this.marks, this.b);
    run(this.columns, this.b, this.a);
    this.smooth.uniforms.way.value.set(1 / N, 0);
    run(this.smooth, this.a, this.b);
    this.smooth.uniforms.way.value.set(0, 1 / N);
    run(this.smooth, this.b, this.a);
    r.setRenderTarget(was);
    r.setClearColor(clear, alpha);
    scene.clear();
  }
}
