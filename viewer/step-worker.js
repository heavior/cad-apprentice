// Reads one STEP file off the page's thread: the page sends the file's bytes, this sends back its
// parts tree with each part's triangles, colors and edge lines. A new worker per file, ended after,
// since the library keeps the memory it took (about 700 MB for a 7 MB board).
//
// occt-import-js turns the file into triangles. Three things it leaves out, this reads from the file:
// - each placed part's own name, such as R12, which a board's file keeps on each placement
//   (NEXT_ASSEMBLY_USAGE_OCCURRENCE); the library names parts by their model, such as R_0603;
// - the colors on faces of parts placed more than once, which it loses (its issue #68);
// - the levels below the first: the library hands back a sub-assembly (a CAD program's component
//   with components inside) as one part holding all their solids. This splits them again.
/* global occtimportjs */
importScripts('occt/occt-import-js.js');

const GREY = [0.48, 0.51, 0.55];       // linear light, as the library's colors and three.js's vertex colors are
const linear = (c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);   // the file's colors are sRGB
const PARAMS = { linearUnit: 'millimeter', linearDeflectionType: 'bounding_box_ratio', linearDeflection: 0.001, angularDeflection: 0.5 };

onmessage = async (e) => {
  try {
    const occt = await occtimportjs({ locateFile: (f) => `occt/${f}` });
    const bytes = new Uint8Array(e.data);
    const r = occt.ReadFile('step', bytes, PARAMS);
    if (!r.success) throw new Error('not a readable STEP file');
    const file = readFile(new TextDecoder('latin1').decode(bytes));
    const buffers = [];
    const tree = (r.root.children ?? []).map((n) => build(n, null, r, file, buffers)).filter(Boolean);
    if (!buffers.length) throw new Error('no shapes in the file');
    postMessage({ tree, board: file.board }, buffers);
  } catch (err) {
    postMessage({ error: err?.message ?? String(err) });
  }
};

// ----- what the file says that the library doesn't pass on -----
function readFile(text) {
  const ents = new Map();
  for (const m of text.matchAll(/#(\d+)\s*=\s*([A-Z_0-9]*)\s*\(([\s\S]*?)\)\s*;/g)) ents.set(m[1], [m[2], m[3]]);
  const refs = (a) => [...a.matchAll(/#(\d+)/g)].map((m) => m[1]);
  const first = (a) => (a.match(/'((?:[^']|'')*)'/) ?? [])[1]?.replace(/''/g, "'");
  const nameOf = new Map();            // PRODUCT_DEFINITION → its product's name
  for (const [id, [ty, a]] of ents) {
    if (ty !== 'PRODUCT_DEFINITION') continue;
    const f = ents.get(refs(a)[0]);
    const p = f && ents.get(refs(f[1])[0]);
    if (p?.[0] === 'PRODUCT') nameOf.set(id, first(p[1]));
  }
  const pdOf = new Map();              // product name → its PRODUCT_DEFINITION (the first one)
  for (const [pd, name] of nameOf) if (!pdOf.has(name)) pdOf.set(name, pd);

  // Placements, in the file's order: the library lists a part's children in the same order.
  const placed = new Map();            // parent PD → [[the placement's name, the child's product name]]
  for (const [, [ty, a]] of ents) {
    if (ty !== 'NEXT_ASSEMBLY_USAGE_OCCURRENCE') continue;
    const m = a.match(/^\s*'(?:[^']|'')*'\s*,\s*'((?:[^']|'')*)'\s*,\s*(?:'(?:[^']|'')*'|\$)\s*,\s*#(\d+)\s*,\s*#(\d+)/);
    if (!m) continue;
    if (!placed.has(m[2])) placed.set(m[2], []);
    placed.get(m[2]).push([m[1].replace(/''/g, "'"), nameOf.get(m[3]), m[3]]);
  }

  // Colors set on faces and on whole solids.
  const rgb = (id, depth = 0) => {
    const e = ents.get(id);
    if (!e || depth > 8) return null;
    if (e[0] === 'COLOUR_RGB') { const c = e[1].split(',').slice(1).map(Number); return c.length === 3 && c.every(Number.isFinite) ? c.map(linear) : null; }
    for (const r of refs(e[1])) { const c = rgb(r, depth + 1); if (c) return c; }
    return null;
  };
  const color = new Map();
  for (const [, [ty, a]] of ents) {
    if (ty !== 'STYLED_ITEM' && ty !== 'OVER_RIDING_STYLED_ITEM') continue;
    const rs = refs(a);
    const item = rs.pop();
    if (color.has(item)) continue;
    const c = rs.map((x) => rgb(x)).find(Boolean);
    if (c) color.set(item, c);
  }

  // A product's solids, each with its faces in order: the library makes one mesh per solid and
  // lists its faces in that order. Its shape can sit in another representation linked to it.
  const pdsOf = new Map(), repOf = new Map(), linked = new Map();
  const link = (a, b) => { if (!linked.has(a)) linked.set(a, []); linked.get(a).push(b); };
  for (const [id, [ty, a]] of ents) {
    if (ty === 'PRODUCT_DEFINITION_SHAPE') pdsOf.set(refs(a)[0], id);
    else if (ty === 'SHAPE_DEFINITION_REPRESENTATION') { const [pds, rep] = refs(a); repOf.set(pds, rep); }
    else if (ty === 'SHAPE_REPRESENTATION_RELATIONSHIP') { const [x, y] = refs(a); link(x, y); link(y, x); }
  }
  const solidsIn = (rep, seen = new Set()) => {
    if (seen.has(rep)) return [];
    seen.add(rep);
    const out = [];
    for (const r of refs(ents.get(rep)?.[1] ?? '')) {
      const t = ents.get(r)?.[0];
      if (t === 'MANIFOLD_SOLID_BREP' || t === 'BREP_WITH_VOIDS') out.push(r);
    }
    for (const o of linked.get(rep) ?? []) out.push(...solidsIn(o, seen));
    return out;
  };
  const facesOf = (solid) => {
    const shell = ents.get(refs(ents.get(solid)[1])[0]);
    return shell ? refs(shell[1]) : [];
  };
  // A product's solids as the library lists them: its own, then each placed part's, in the file's
  // order. Each solid is its face count, the check that the library's meshes are the same ones.
  const layout = (pd, depth = 0) => {
    if (!pd || depth > 30) return null;
    const rep = repOf.get(pdsOf.get(pd));
    const own = rep ? solidsIn(rep).map((sd) => facesOf(sd).length) : [];
    const kids = [];
    for (const [ref, name, child] of placed.get(pd) ?? []) {
      const k = layout(child, depth + 1);
      if (!k) return null;
      kids.push({ ref, name, ...k });
    }
    return { own, kids };
  };

  return {
    // KiCad wrote the file: a board, its parts named for their footprints (the header's FILE_NAME).
    board: /FILE_NAME\s*\([^;]*kicad/i.test(text.slice(0, 4000)),
    // A sub-assembly the library gave as one part: its meshes (indexes) dealt out to the parts
    // placed in it, as a tree shaped like the library's, or null when the solids don't match.
    split(product, meshes, faceCount) {
      const t = layout(pdOf.get(product));
      if (!t?.kids.length) return null;
      let at = 0, ok = true;
      const deal = (n, name, ref) => {
        const own = n.own.map((faces) => { const m = meshes[at++]; if (m === undefined || faceCount(m) !== faces) ok = false; return m; });
        const children = n.kids.map((k) => deal(k, k.name, k.ref));
        return { name, ref, meshes: own, children: children.length ? children : undefined };
      };
      const tree = deal(t, product, null);
      return ok && at === meshes.length ? tree : null;
    },
    // The placements' names for a part's children, or null when they don't match the library's.
    names(product, children) {
      const list = placed.get(pdOf.get(product));
      if (!list || list.length !== children.length || list.some(([, p], i) => p !== children[i])) return null;
      return list.map(([n]) => n);
    },
    // Each solid's face colors, for a product whose solids match the library's meshes.
    faceColors(product, meshes) {
      const pd = pdOf.get(product);
      const rep = pd && repOf.get(pdsOf.get(pd));
      if (!rep) return null;
      const solids = solidsIn(rep);
      if (solids.length !== meshes.length) return null;
      const faces = solids.map(facesOf);
      if (meshes.some((m, i) => (m.brep_faces?.length ?? 0) !== faces[i].length)) return null;
      return solids.map((s, i) => faces[i].map((f) => color.get(f) ?? color.get(s) ?? null));
    },
  };
}

// ----- the tree -----
function build(node, ref, r, file, buffers) {
  if (!node.children?.length && node.meshes?.length > 1 && !node.split) {
    const sub = file.split(node.name, node.meshes, (i) => r.meshes[i].brep_faces?.length ?? 0);
    if (sub) node = { ...sub, split: true };
  }
  const kids = node.children ?? [];
  const out = { name: node.name || 'part', ref };
  if (kids.length) {
    const names = node.split ? kids.map((k) => k.ref) : file.names(node.name, kids.map((k) => k.name)) ?? [];
    out.children = kids.map((k, i) => build(node.split ? { ...k, split: true } : k, names[i] ?? null, r, file, buffers));
  }
  if (out.children) out.children = out.children.filter(Boolean);
  if (!out.children?.length) delete out.children;
  if (!node.meshes?.length && !out.children) return null;      // an empty component: nothing to show
  if (node.meshes?.length) {
    const shape = merge(node.meshes.map((i) => r.meshes[i]), file.faceColors(node.name, node.meshes.map((i) => r.meshes[i])));
    buffers.push(...Object.values(shape).filter((v) => v?.buffer).map((v) => v.buffer));
    if (!out.children) out.shape = shape;
    else out.children.unshift({ name: node.name || 'part', ref: null, shape });   // a part with its own shape and parts
  }
  return out;
}

// One part's meshes as one shape: triangles, a color per corner, and its edges: the lines between
// two faces of the model, not the ones between the triangles inside a face.
function merge(meshes, fileColors) {
  let nv = 0, ni = 0;
  for (const m of meshes) { nv += m.attributes.position.array.length / 3; ni += m.index.array.length; }
  const position = new Float32Array(nv * 3), normal = new Float32Array(nv * 3), color = new Float32Array(nv * 3);
  const index = new Uint32Array(ni);
  const face = new Uint32Array(ni / 3);            // each triangle's face, counted over the whole part
  const counts = new Map();                        // color → triangles, for the swatch
  let v0 = 0, i0 = 0, f0 = 0;
  meshes.forEach((m, mi) => {
    const p = m.attributes.position.array, n = m.attributes.normal?.array, ix = m.index.array;
    position.set(p, v0 * 3);
    if (n) normal.set(n, v0 * 3);
    const own = m.color ?? GREY;
    for (let k = 0; k < p.length / 3; k++) color.set(own, (v0 + k) * 3);
    for (let k = 0; k < ix.length; k++) index[i0 + k] = ix[k] + v0;
    const tris = ix.length / 3;
    const bf = m.brep_faces ?? [];
    for (let t = 0; t < tris; t++) face[i0 / 3 + t] = f0 + bf.length;   // triangles outside any face
    bf.forEach((b, k) => {
      const c = fileColors?.[mi][k] ?? b.color ?? own;
      for (let t = b.first; t <= b.last; t++) {
        face[i0 / 3 + t] = f0 + k;
        for (let j = 0; j < 3; j++) color.set(c, (ix[3 * t + j] + v0) * 3);
      }
      const key = c.join(',');
      counts.set(key, (counts.get(key) ?? 0) + b.last - b.first + 1);
    });
    if (!bf.length) counts.set(own.join(','), (counts.get(own.join(',')) ?? 0) + tris);
    v0 += p.length / 3;
    i0 += ix.length;
    f0 += bf.length + 1;
  });
  const main = [...counts].sort((a, b) => b[1] - a[1])[0]?.[0].split(',').map(Number) ?? GREY;
  return { position, normal: meshes.every((m) => m.attributes.normal) ? normal : null, color, index, edges: edges(position, index, face), main };
}

function edges(position, index, face) {
  const id = new Map(), vid = new Uint32Array(position.length / 3);
  for (let v = 0; v < vid.length; v++) {           // corners at the same spot are one point
    const k = `${Math.round(position[3 * v] * 1e4)},${Math.round(position[3 * v + 1] * 1e4)},${Math.round(position[3 * v + 2] * 1e4)}`;
    let n = id.get(k);
    if (n === undefined) id.set(k, (n = id.size));
    vid[v] = n;
  }
  const seen = new Map();                          // edge → [its face, a corner, the other corner, keep]
  for (let t = 0; t < index.length / 3; t++) {
    for (let j = 0; j < 3; j++) {
      const a = index[3 * t + j], b = index[3 * t + (j + 1) % 3];
      const qa = vid[a], qb = vid[b];
      if (qa === qb) continue;
      const key = qa < qb ? qa * 2 ** 26 + qb : qb * 2 ** 26 + qa;
      const e = seen.get(key);
      if (!e) seen.set(key, [face[t], a, b, true]);            // kept unless a triangle of its face shares it
      else if (e[0] === face[t]) e[3] = false;
      else e[0] = -1;                                           // two faces meet here: kept for good
    }
  }
  const out = [];
  for (const [f, a, b, keep] of seen.values()) {
    if (f !== -1 && !keep) continue;
    out.push(position[3 * a], position[3 * a + 1], position[3 * a + 2], position[3 * b], position[3 * b + 1], position[3 * b + 2]);
  }
  return new Float32Array(out);
}
