// The measure tool's math: faces, edges and corners found again from a part's triangles, the sizes of one pick,
// and the distance, angle and centre distance between two. No three.js and no page in here: plain numbers in, plain
// numbers out. Used by measure.js; checked by test_measure.py.
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];

const COS_FLAT = Math.cos(1 * Math.PI / 180), COS_SMOOTH = Math.cos(40 * Math.PI / 180), RATIO = 3;

function weld(soup, grid) {                 // Float32Array, 9 numbers a triangle; grid (mm): points this close are one point
  for (let i = 0; i < soup.length; i++) if (soup[i] === 0) soup[i] = 0;      // -0 → 0
  const n = soup.length / 3, bits = grid ? Int32Array.from(soup, (x) => Math.round(x / grid)) : new Int32Array(soup.buffer, soup.byteOffset, soup.length);
  let cap = 1; while (cap < n * 2) cap <<= 1;
  const table = new Int32Array(cap).fill(-1), idx = new Uint32Array(n), first = new Uint32Array(n);
  let count = 0;
  for (let v = 0; v < n; v++) {
    const a = bits[3 * v], b = bits[3 * v + 1], c = bits[3 * v + 2];
    let h = (Math.imul(a, 73856093) ^ Math.imul(b, 19349663) ^ Math.imul(c, 83492791)) & (cap - 1);
    for (;;) {
      const t = table[h];
      if (t < 0) { table[h] = count; first[count] = v; idx[v] = count++; break; }
      const u = first[t];
      if (bits[3 * u] === a && bits[3 * u + 1] === b && bits[3 * u + 2] === c) { idx[v] = t; break; }
      h = (h + 1) & (cap - 1);
    }
  }
  const pos = new Float64Array(count * 3);
  for (let i = 0; i < count; i++) { const u = first[i]; pos[3 * i] = soup[3 * u]; pos[3 * i + 1] = soup[3 * u + 1]; pos[3 * i + 2] = soup[3 * u + 2]; }
  return { pos, idx };
}

function analyse(soup, given) {             // given: { face: a face number for each triangle, grid } when the file says which face is which (STEP)
  const { pos, idx } = weld(soup, given?.grid);
  const T = idx.length / 3, V = pos.length / 3;
  const nrm = new Float64Array(T * 3), area = new Float64Array(T);
  for (let t = 0; t < T; t++) {
    const a = 3 * idx[3 * t], b = 3 * idx[3 * t + 1], c = 3 * idx[3 * t + 2];
    const ux = pos[b] - pos[a], uy = pos[b + 1] - pos[a + 1], uz = pos[b + 2] - pos[a + 2];
    const vx = pos[c] - pos[a], vy = pos[c + 1] - pos[a + 1], vz = pos[c + 2] - pos[a + 2];
    const x = uy * vz - uz * vy, y = uz * vx - ux * vz, z = ux * vy - uy * vx, l = Math.hypot(x, y, z);
    area[t] = l / 2;
    if (l > 0) { nrm[3 * t] = x / l; nrm[3 * t + 1] = y / l; nrm[3 * t + 2] = z / l; }
  }
  // neighbours across each triangle edge
  const adj = new Int32Array(T * 3).fill(-1);
  let cap = 1; while (cap < T * 6) cap <<= 1;
  const slot = new Int32Array(cap).fill(-1);
  const lo = (t, j) => Math.min(idx[3 * t + j], idx[3 * t + (j + 1) % 3]), hi = (t, j) => Math.max(idx[3 * t + j], idx[3 * t + (j + 1) % 3]);
  for (let t = 0; t < T; t++) for (let j = 0; j < 3; j++) {
    const a = lo(t, j), b = hi(t, j);
    if (a === b) continue;
    let h = (Math.imul(a, 73856093) ^ Math.imul(b, 19349663)) & (cap - 1);
    for (;;) {
      const s = slot[h];
      if (s < 0) { slot[h] = 3 * t + j; break; }
      const t2 = (s / 3) | 0, j2 = s % 3;
      if (lo(t2, j2) === a && hi(t2, j2) === b) { if (adj[s] < 0) { adj[s] = t; adj[3 * t + j] = t2; } break; }
      h = (h + 1) & (cap - 1);
    }
  }
  const faces = [], faceOf = new Int32Array(T).fill(-1); let F = 0;
  if (given) {
    const ids = new Map();
    for (let t = 0; t < T; t++) { if (area[t] === 0) continue; let f = ids.get(given.face[t]); if (f === undefined) { ids.set(given.face[t], (f = faces.length)); faces.push({ tris: [], area: 0 }); } faces[f].tris.push(t); faces[f].area += area[t]; faceOf[t] = f; }
    for (const f of faces) Object.assign(f, nameTris(pos, idx, f.tris));
  } else {
  // flats: neighbours whose normal is within 1 degree of the seed's
  const flat = new Int32Array(T).fill(-1), fseed = [], farea = [];
  const stack = [];
  for (let s = 0; s < T; s++) {
    if (flat[s] >= 0 || area[s] === 0) continue;
    const f = fseed.length; fseed.push(s); let A = 0;
    flat[s] = f; stack.push(s);
    while (stack.length) {
      const t = stack.pop(); A += area[t];
      for (let j = 0; j < 3; j++) {
        const u = adj[3 * t + j];
        if (u < 0 || flat[u] >= 0 || area[u] === 0) continue;
        if (nrm[3 * s] * nrm[3 * u] + nrm[3 * s + 1] * nrm[3 * u + 1] + nrm[3 * s + 2] * nrm[3 * u + 2] < COS_FLAT) continue;
        flat[u] = f; stack.push(u);
      }
    }
    farea.push(A);
  }
  F = fseed.length;
  // how much border two flats share, and the angle between them
  const share = new Map();
  const elen = (t, j) => { const a = 3 * idx[3 * t + j], b = 3 * idx[3 * t + (j + 1) % 3]; return Math.hypot(pos[a] - pos[b], pos[a + 1] - pos[b + 1], pos[a + 2] - pos[b + 2]); };
  for (let t = 0; t < T; t++) for (let j = 0; j < 3; j++) {
    const u = adj[3 * t + j];
    if (u < 0 || flat[u] <= flat[t] || flat[t] < 0) continue;
    const k = flat[t] * F + flat[u];
    share.set(k, (share.get(k) ?? 0) + elen(t, j));
  }
  const par = new Int32Array(F); for (let i = 0; i < F; i++) par[i] = i;
  const find = (x) => { while (par[x] !== x) { par[x] = par[par[x]]; x = par[x]; } return x; };
  for (const [k, len] of share) {
    const a = Math.floor(k / F), b = k % F, sa = fseed[a], sb = fseed[b];
    const dot = nrm[3 * sa] * nrm[3 * sb] + nrm[3 * sa + 1] * nrm[3 * sb + 1] + nrm[3 * sa + 2] * nrm[3 * sb + 2];
    if (dot < COS_SMOOTH) continue;
    const wa = farea[a] / len, wb = farea[b] / len;
    if (Math.max(wa, wb) > RATIO * Math.min(wa, wb)) continue;
    par[find(a)] = find(b);
  }
  // faces
  const rid = new Int32Array(F).fill(-1);
  for (let t = 0; t < T; t++) {
    if (flat[t] < 0) continue;
    const r = find(flat[t]);
    if (rid[r] < 0) { rid[r] = faces.length; faces.push({ tris: [], flats: new Set(), area: 0 }); }
    const f = faces[rid[r]]; f.tris.push(t); f.flats.add(flat[t]); f.area += area[t]; faceOf[t] = rid[r];
  }
  for (const f of faces) classify(f, pos, idx, nrm, fseed, farea);
  }
  // edges: mesh edges between two faces, grouped by the pair, then by touching
  const groups = new Map();
  for (let t = 0; t < T; t++) for (let j = 0; j < 3; j++) {
    const u = adj[3 * t + j], a = faceOf[t], b = u < 0 ? -1 : faceOf[u];
    if (a < 0 || a === b || (b >= 0 && b < a)) continue;
    const k = a + ':' + b;
    if (!groups.has(k)) groups.set(k, []);
    groups.get(k).push(idx[3 * t + j], idx[3 * t + (j + 1) % 3]);
  }
  const edges = [];
  for (const [k, segs] of groups) {
    const p = new Map(); const fd = (x) => { let r = x; while (p.get(r) !== r) r = p.get(r); p.set(x, r); return r; };
    for (const v of segs) if (!p.has(v)) p.set(v, v);
    for (let i = 0; i < segs.length; i += 2) p.set(fd(segs[i]), fd(segs[i + 1]));
    const comp = new Map();
    for (let i = 0; i < segs.length; i += 2) { const r = fd(segs[i]); if (!comp.has(r)) comp.set(r, []); comp.get(r).push(segs[i], segs[i + 1]); }
    for (const s of comp.values()) edges.push(edge(s, pos, k.split(':').map(Number)));
  }
  const cornerCount = new Map();
  edges.forEach((e) => { for (const v of e.verts) cornerCount.set(v, (cornerCount.get(v) ?? 0) + 1); });
  const corners = [...cornerCount].filter(([, n]) => n >= 2).map(([v]) => v);
  // each face's border edges and the corners on them, for picking and for pick()
  const faceEdges = faces.map(() => []), faceCorners = faces.map(() => []), isCorner = new Set(corners);
  edges.forEach((e, i) => { for (const f of e.faces) if (f >= 0) faceEdges[f].push(i); });
  faceEdges.forEach((list, f) => { const s = new Set(); for (const i of list) for (const v of edges[i].verts) if (isCorner.has(v)) s.add(v); faceCorners[f] = [...s]; });
  return { pos, idx, T, V, faceOf, faces, edges, corners, flats: F, faceEdges, faceCorners };
}

function eig3(m) {                          // symmetric 3×3, Jacobi: values and vectors (columns)
  const a = m.map((r) => r.slice()), v = [[1, 0, 0], [0, 1, 0], [0, 0, 1]];
  for (let s = 0; s < 50; s++) {
    let p = 0, q = 1, big = Math.abs(a[0][1]);
    if (Math.abs(a[0][2]) > big) { big = Math.abs(a[0][2]); q = 2; }
    if (Math.abs(a[1][2]) > big) { big = Math.abs(a[1][2]); p = 1; q = 2; }
    if (big < 1e-15) break;
    const th = 0.5 * Math.atan2(2 * a[p][q], a[q][q] - a[p][p]), c = Math.cos(th), sn = Math.sin(th);
    for (let k = 0; k < 3; k++) { const x = a[k][p], y = a[k][q]; a[k][p] = c * x - sn * y; a[k][q] = sn * x + c * y; }
    for (let k = 0; k < 3; k++) { const x = a[p][k], y = a[q][k]; a[p][k] = c * x - sn * y; a[q][k] = sn * x + c * y; }
    for (let k = 0; k < 3; k++) { const x = v[k][p], y = v[k][q]; v[k][p] = c * x - sn * y; v[k][q] = sn * x + c * y; }
  }
  return [0, 1, 2].map((i) => ({ val: a[i][i], vec: [v[0][i], v[1][i], v[2][i]] })).sort((x, y) => x.val - y.val);
}
function solve(A, b) {                      // small linear system, Gauss with pivoting
  const n = b.length, M = A.map((r, i) => [...r, b[i]]);
  for (let c = 0; c < n; c++) {
    let p = c; for (let r = c + 1; r < n; r++) if (Math.abs(M[r][c]) > Math.abs(M[p][c])) p = r;
    [M[c], M[p]] = [M[p], M[c]];
    if (Math.abs(M[c][c]) < 1e-14) return null;
    for (let r = 0; r < n; r++) if (r !== c) { const f = M[r][c] / M[c][c]; for (let k = c; k <= n; k++) M[r][k] -= f * M[c][k]; }
  }
  return M.map((r, i) => r[n] / r[i]);
}
function circle2(pts) {                     // [[x,y]…] → centre, radius, worst miss
  let sx = 0, sy = 0; for (const [x, y] of pts) { sx += x; sy += y; }
  const mx = sx / pts.length, my = sy / pts.length;
  const A = [[0, 0, 0], [0, 0, 0], [0, 0, 0]], b = [0, 0, 0];
  for (const [X0, Y0] of pts) { const x = X0 - mx, y = Y0 - my, r = [x, y, 1], z = -(x * x + y * y); for (let i = 0; i < 3; i++) { b[i] += r[i] * z; for (let j = 0; j < 3; j++) A[i][j] += r[i] * r[j]; } }
  const s = solve(A, b); if (!s) return null;
  const cx = -s[0] / 2, cy = -s[1] / 2, r2 = cx * cx + cy * cy - s[2]; if (r2 <= 0) return null;
  const r = Math.sqrt(r2); let miss = 0;
  for (const [x, y] of pts) miss = Math.max(miss, Math.abs(Math.hypot(x - mx - cx, y - my - cy) - r));
  return { c: [cx + mx, cy + my], r, miss };
}
const basis = (n) => { const a = Math.abs(n[0]) < 0.9 ? [1, 0, 0] : [0, 1, 0]; const u = cross(n, a); const l = Math.hypot(...u); const U = u.map((x) => x / l); return [U, cross(n, U)]; };

function classify(f, pos, idx, nrm, fseed, farea) {
  const s0 = fseed[[...f.flats][0]];
  if (f.flats.size === 1) { f.kind = 'plane'; f.normal = [nrm[3 * s0], nrm[3 * s0 + 1], nrm[3 * s0 + 2]]; f.point = [0, 1, 2].map((k) => pos[3 * idx[3 * s0] + k]); return; }
  const M = [[0, 0, 0], [0, 0, 0], [0, 0, 0]]; let W = 0;
  for (const fl of f.flats) { const s = fseed[fl], n = [nrm[3 * s], nrm[3 * s + 1], nrm[3 * s + 2]], w = farea[fl]; W += w; for (let i = 0; i < 3; i++) for (let j = 0; j < 3; j++) M[i][j] += w * n[i] * n[j]; }
  const e = eig3(M);
  const vs = new Set(); for (const t of f.tris) for (let j = 0; j < 3; j++) vs.add(idx[3 * t + j]);
  const P = [...vs].map((v) => [pos[3 * v], pos[3 * v + 1], pos[3 * v + 2]]);
  {
    const c = fitCylinder(P, [...f.flats].map((fl) => { const q = fseed[fl]; return [[nrm[3 * q], nrm[3 * q + 1], nrm[3 * q + 2]], farea[fl]]; }));
    if (c && c.miss < Math.max(0.005, 1e-3 * c.r)) {
      const ax = c.axis; let lo = Infinity, hi = -Infinity; for (const p of P) { const h = dot(p, ax); lo = Math.min(lo, h); hi = Math.max(hi, h); }
      f.kind = 'cylinder'; f.radius = c.r; f.axis = ax; f.miss = c.miss; f.height = hi - lo;
      f.centre = [0, 1, 2].map((k) => c.u[k] * c.c2[0] + c.v[k] * c.c2[1] + ax[k] * (lo + hi) / 2);
      return;
    }
  }
  // sphere: |p|² + D·p + E = 0
  const A = Array.from({ length: 4 }, () => [0, 0, 0, 0]), b = [0, 0, 0, 0];
  for (const p of P) { const r = [p[0], p[1], p[2], 1], z = -dot(p, p); for (let i = 0; i < 4; i++) { b[i] += r[i] * z; for (let j = 0; j < 4; j++) A[i][j] += r[i] * r[j]; } }
  const s = solve(A, b);
  if (s) {
    const c = [-s[0] / 2, -s[1] / 2, -s[2] / 2], r2 = dot(c, c) - s[3];
    if (r2 > 0) { const r = Math.sqrt(r2); let miss = 0; for (const p of P) miss = Math.max(miss, Math.abs(Math.hypot(p[0] - c[0], p[1] - c[1], p[2] - c[2]) - r));
      if (miss < Math.max(0.005, 1e-3 * r) && P.length >= 8) { f.kind = 'sphere'; f.radius = r; f.centre = c; f.miss = miss; return; } }
  }
  f.kind = 'curved';
}

function edge(segs, pos, faces) {
  const deg = new Map(); let length = 0;
  for (let i = 0; i < segs.length; i += 2) {
    const a = segs[i], b = segs[i + 1];
    deg.set(a, (deg.get(a) ?? 0) + 1); deg.set(b, (deg.get(b) ?? 0) + 1);
    length += Math.hypot(pos[3 * a] - pos[3 * b], pos[3 * a + 1] - pos[3 * b + 1], pos[3 * a + 2] - pos[3 * b + 2]);
  }
  const verts = [...deg.keys()], closed = verts.every((v) => deg.get(v) === 2);
  const P = verts.map((v) => [pos[3 * v], pos[3 * v + 1], pos[3 * v + 2]]);
  const out = { faces, verts, length, closed, segs: segs.length / 2, pairs: segs };
  const m = [0, 1, 2].map((k) => P.reduce((s, p) => s + p[k], 0) / P.length);
  const C = [[0, 0, 0], [0, 0, 0], [0, 0, 0]];
  for (const p of P) for (let i = 0; i < 3; i++) for (let j = 0; j < 3; j++) C[i][j] += (p[i] - m[i]) * (p[j] - m[j]);
  const e = eig3(C), size = Math.sqrt(e[2].val / P.length) || 1;
  if (P.length === 2 || Math.sqrt(Math.max(e[1].val, 0) / P.length) < 1e-6 * size + 1e-7) { out.kind = 'line'; return out; }
  if (Math.sqrt(Math.max(e[0].val, 0) / P.length) < 1e-5 * size + 1e-6 && P.length >= 4) {
    const n = e[0].vec, [u, v] = basis(n), c = circle2(P.map((p) => [dot(p, u), dot(p, v)]));
    if (c && c.miss < Math.max(0.005, 1e-3 * c.r)) {
      out.kind = closed ? 'circle' : 'arc'; out.radius = c.r; out.miss = c.miss; out.axis = n;
      out.centre = [0, 1, 2].map((k) => u[k] * c.c[0] + v[k] * c.c[1] + n[k] * dot(m, n));
      const step = 2 * Math.asin(Math.min(1, (length / out.segs) / (2 * c.r)));
      out.exactLength = closed ? 2 * Math.PI * c.r : c.r * step * out.segs;
      return out;
    }
  }
  out.kind = 'curve';
  return out;
}

// closest distance between two triangles' worth of mesh: every corner of one against every triangle of the other
function ptTri(p, a, b, c) {               // Ericson, Real-Time Collision Detection 5.1.5
  const ab = sub(b, a), ac = sub(c, a), ap = sub(p, a);
  const d1 = dot(ab, ap), d2 = dot(ac, ap); if (d1 <= 0 && d2 <= 0) return a;
  const bp = sub(p, b), d3 = dot(ab, bp), d4 = dot(ac, bp); if (d3 >= 0 && d4 <= d3) return b;
  const vc = d1 * d4 - d3 * d2; if (vc <= 0 && d1 >= 0 && d3 <= 0) return add(a, ab, d1 / (d1 - d3));
  const cp = sub(p, c), d5 = dot(ab, cp), d6 = dot(ac, cp); if (d6 >= 0 && d5 <= d6) return c;
  const vb = d5 * d2 - d1 * d6; if (vb <= 0 && d2 >= 0 && d6 <= 0) return add(a, ac, d2 / (d2 - d6));
  const va = d3 * d6 - d5 * d4; if (va <= 0 && d4 - d3 >= 0 && d5 - d6 >= 0) return add(b, sub(c, b), (d4 - d3) / (d4 - d3 + d5 - d6));
  const dn = 1 / (va + vb + vc); return [0, 1, 2].map((k) => a[k] + ab[k] * vb * dn + ac[k] * vc * dn);
}
const add = (a, d, t) => [a[0] + d[0] * t, a[1] + d[1] * t, a[2] + d[2] * t];
function segSeg(p1, q1, p2, q2) {          // Ericson 5.1.9 → [distance, the point on the first, the point on the second]
  const d1 = sub(q1, p1), d2 = sub(q2, p2), r = sub(p1, p2), a = dot(d1, d1), e = dot(d2, d2), f = dot(d2, r);
  let s = 0, t = 0;
  if (a <= 1e-18 && e <= 1e-18) { /* two points */ }
  else if (a <= 1e-18) t = Math.min(1, Math.max(0, f / e));
  else { const c = dot(d1, r);
    if (e <= 1e-18) s = Math.min(1, Math.max(0, -c / a));
    else { const b = dot(d1, d2), den = a * e - b * b; s = den > 1e-18 ? Math.min(1, Math.max(0, (b * f - c * e) / den)) : 0; t = (b * s + f) / e;
      if (t < 0) { t = 0; s = Math.min(1, Math.max(0, -c / a)); } else if (t > 1) { t = 1; s = Math.min(1, Math.max(0, (b - c) / a)); } } }
  const x = add(p1, d1, s), y = add(p2, d2, t);
  return [Math.hypot(...sub(x, y)), x, y];
}
function pierces(p, q, a, b, c) {         // where the segment p-q passes through the triangle, or null (Möller-Trumbore)
  const d = sub(q, p), e1 = sub(b, a), e2 = sub(c, a), h = cross(d, e2), det = dot(e1, h);
  if (Math.abs(det) < 1e-18) return null;                  // parallel, or a triangle with no area: the edge tests cover it
  const s = sub(p, a), u = dot(s, h) / det; if (u < 0 || u > 1) return null;
  const qv = cross(s, e1), v = dot(d, qv) / det; if (v < 0 || u + v > 1) return null;
  const t = dot(e2, qv) / det; return t >= 0 && t <= 1 ? add(p, d, t) : null;
}
// The least distance between two triangles and the two points it is between. A triangle may have no area:
// [p, q, q] is the segment p-q and [p, p, p] is the point p, so edges and corners go through the same code.
function closestTri(a, b) {
  for (let i = 0; i < 3; i++) { const x = pierces(a[i], a[(i + 1) % 3], ...b) ?? pierces(b[i], b[(i + 1) % 3], ...a); if (x) return { d: 0, p: x, q: x }; }
  let best = { d: Infinity };
  const take = (d, p, q) => { if (d < best.d) best = { d, p, q }; };
  for (let i = 0; i < 3; i++) { let x = ptTri(a[i], ...b); take(Math.hypot(...sub(a[i], x)), a[i], x); x = ptTri(b[i], ...a); take(Math.hypot(...sub(b[i], x)), x, b[i]); }
  for (let i = 0; i < 3; i++) for (let j = 0; j < 3; j++) take(...segSeg(a[i], a[(i + 1) % 3], b[j], b[(j + 1) % 3]));
  return best;
}
const triTri = (a, b) => closestTri(a, b).d;
const faceTris = (m, f) => m.faces[f].tris.map((t) => [0, 1, 2].map((j) => { const v = 3 * m.idx[3 * t + j]; return [m.pos[v], m.pos[v + 1], m.pos[v + 2]]; }));
function meshDistance(m, fa, fb) {         // brute force: every triangle pair
  const A = faceTris(m, fa), B = faceTris(m, fb); let best = Infinity;
  for (const a of A) for (const b of B) best = Math.min(best, triTri(a, b));
  return best;
}
function fitCylinder(P, nrm) {            // P points, nrm [[unit normal, weight]…] → { r, axis, centre2, u, v, miss, spots } or null
  const Mx = [[0, 0, 0], [0, 0, 0], [0, 0, 0]]; let W = 0;
  for (const [n, w] of nrm) { W += w; for (let i = 0; i < 3; i++) for (let j = 0; j < 3; j++) Mx[i][j] += w * n[i] * n[j]; }
  const e = eig3(Mx); if (e[0].val / W > 1e-6) return null;
  const ax = e[0].vec, [u, v] = basis(ax), c = circle2(P.map((p) => [dot(p, u), dot(p, v)]));
  if (!c) return null;
  // evidence: the points sit at 4 or more places round the circle, so 3 or more facets; 3 places fit any circle
  const spots = new Set(P.map((p) => Math.round(Math.atan2(dot(p, v) - c.c[1], dot(p, u) - c.c[0]) * 360 / Math.PI)));
  if (spots.size < 4) return null;
  return { r: c.r, axis: ax, c2: c.c, u, v, miss: c.miss, spots: spots.size };
}
function nameTris(pos, idx, tris, tol = 1e-4) {   // one face given as its triangles: what the file's own face is, by a fit to its mesh points
  const vs = new Set(), nrm = []; let area = 0;
  for (const t of tris) {
    const [a, b, c] = [0, 1, 2].map((j) => { const v = 3 * idx[3 * t + j]; vs.add(idx[3 * t + j]); return [pos[v], pos[v + 1], pos[v + 2]]; });
    const n = cross(sub(b, a), sub(c, a)), l = Math.hypot(...n); area += l / 2; if (l > 0) nrm.push([n.map((x) => x / l), l / 2]);
  }
  const P = [...vs].map((v) => [pos[3 * v], pos[3 * v + 1], pos[3 * v + 2]]);
  if (!nrm.length) return { kind: 'empty' };
  const n0 = nrm[0][0];
  if (nrm.every(([n]) => dot(n, n0) > 0.999999)) return { kind: 'plane', normal: n0, point: P[0] };
  const c = fitCylinder(P, nrm);
  if (c && c.miss < Math.max(tol, tol * c.r)) {
    const ax = c.axis; let lo = Infinity, hi = -Infinity; for (const p of P) { const h = dot(p, ax); lo = Math.min(lo, h); hi = Math.max(hi, h); }
    return { kind: 'cylinder', radius: c.r, axis: ax, miss: c.miss, height: hi - lo, centre: [0, 1, 2].map((k) => c.u[k] * c.c2[0] + c.v[k] * c.c2[1] + ax[k] * (lo + hi) / 2) };
  }
  const A = Array.from({ length: 4 }, () => [0, 0, 0, 0]), b = [0, 0, 0, 0];
  for (const p of P) { const r = [p[0], p[1], p[2], 1], z = -dot(p, p); for (let i = 0; i < 4; i++) { b[i] += r[i] * z; for (let j = 0; j < 4; j++) A[i][j] += r[i] * r[j]; } }
  const s = solve(A, b);
  if (s) { const ce = [-s[0] / 2, -s[1] / 2, -s[2] / 2], r2 = dot(ce, ce) - s[3]; if (r2 > 0) { const r = Math.sqrt(r2); let miss = 0; for (const p of P) miss = Math.max(miss, Math.abs(Math.hypot(...sub(p, ce)) - r)); if (miss < Math.max(tol, tol * r) && P.length >= 8) return { kind: 'sphere', radius: r, centre: ce, miss }; } }
  return { kind: 'curved' };
}
function nameFace(pos, idx, first, last) {   // the same for a triangle range of an indexed mesh
  const tris = []; for (let t = first; t <= last; t++) tris.push(t);
  return nameTris(pos, idx, tris);
}

// least distance between two triangle sets with a box tree on each (dual walk, prune by box-to-box distance)
function build(tris) {                      // tris: array of [a,b,c] points
  const n = tris.length, lo = new Float64Array(n * 3), hi = new Float64Array(n * 3), mid = new Float64Array(n * 3);
  tris.forEach((t, i) => { for (let k = 0; k < 3; k++) { lo[3 * i + k] = Math.min(t[0][k], t[1][k], t[2][k]); hi[3 * i + k] = Math.max(t[0][k], t[1][k], t[2][k]); mid[3 * i + k] = (lo[3 * i + k] + hi[3 * i + k]) / 2; } });
  const order = Array.from({ length: n }, (_, i) => i);
  const node = (a, b) => {
    const bl = [Infinity, Infinity, Infinity], bh = [-Infinity, -Infinity, -Infinity];
    for (let i = a; i < b; i++) for (let k = 0; k < 3; k++) { bl[k] = Math.min(bl[k], lo[3 * order[i] + k]); bh[k] = Math.max(bh[k], hi[3 * order[i] + k]); }
    if (b - a <= 4) return { bl, bh, items: order.slice(a, b) };
    const ax = [0, 1, 2].reduce((m, k) => (bh[k] - bl[k] > bh[m] - bl[m] ? k : m), 0);
    const part = order.slice(a, b).sort((x, y) => mid[3 * x + ax] - mid[3 * y + ax]);
    for (let i = a; i < b; i++) order[i] = part[i - a];
    const m = (a + b) >> 1;
    return { bl, bh, l: node(a, m), r: node(m, b) };
  };
  return node(0, n);
}
const boxDist = (p, q) => { let s = 0; for (let k = 0; k < 3; k++) { const d = Math.max(p.bl[k] - q.bh[k], q.bl[k] - p.bh[k], 0); s += d * d; } return Math.sqrt(s); };
function distance(A, B) {
  const ta = build(A), tb = build(B); let best = Infinity, tested = 0, from = null, to = null;
  const walk = (p, q) => {
    if (boxDist(p, q) >= best) return;
    if (p.items && q.items) { for (const i of p.items) for (const j of q.items) { tested++; const c = closestTri(A[i], B[j]); if (c.d < best) { best = c.d; from = c.p; to = c.q; } } return; }
    const splitP = !p.items && (q.items || (p.bh[0] - p.bl[0] + p.bh[1] - p.bl[1] + p.bh[2] - p.bl[2]) > (q.bh[0] - q.bl[0] + q.bh[1] - q.bl[1] + q.bh[2] - q.bl[2]));
    const pairs = splitP ? [[p.l, q], [p.r, q]] : [[p, q.l], [p, q.r]];
    pairs.sort((x, y) => boxDist(...x) - boxDist(...y)); for (const [x, y] of pairs) walk(x, y);
  };
  walk(ta, tb); return { best, tested, from, to };
}

// Area of a curved face on its true surface, from the mesh points: a cylinder unrolled flat, a ball by spherical triangles.
function areas(r) {
  if (r.areas) return r.areas;
const P=(v)=>[r.pos[3*v],r.pos[3*v+1],r.pos[3*v+2]];
function cylArea(f){ const ax=f.axis, a0=Math.abs(ax[0])<0.9?[1,0,0]:[0,1,0]; let u=cross(ax,a0); const l=Math.hypot(...u); u=u.map(x=>x/l); const v=cross(ax,u);
  // a point on the axis: centre
  let A=0; for(const t of f.tris){ const q=[0,1,2].map(j=>{const p=sub(P(r.idx[3*t+j]),f.centre); return [Math.atan2(dot(p,v),dot(p,u)), dot(p,ax)];});
    const w=(d)=>{while(d>Math.PI)d-=2*Math.PI; while(d<=-Math.PI)d+=2*Math.PI; return d;};
    const x1=f.radius*w(q[1][0]-q[0][0]), y1=q[1][1]-q[0][1], x2=f.radius*w(q[2][0]-q[0][0]), y2=q[2][1]-q[0][1]; A+=Math.abs(x1*y2-x2*y1)/2; } return A; }
function sphArea(f){ let A=0; for(const t of f.tris){ const [a,b,c]=[0,1,2].map(j=>{const p=sub(P(r.idx[3*t+j]),f.centre); const l=Math.hypot(...p); return p.map(x=>x/l);});
    const E=2*Math.atan2(Math.abs(dot(a,cross(b,c))),1+dot(a,b)+dot(b,c)+dot(c,a)); A+=E*f.radius*f.radius; } return A; }
return (r.areas = { cylArea, sphArea });
}

// What the panel shows for one pick and for two: the rows of one face, edge or corner, and the distance, angle and
// centre distance between two picks. Checked by test_measure.py
const len = (a) => Math.hypot(...a), unit = (a) => { const l = len(a); return a.map((x) => x / l); };
const PARALLEL = Math.cos(0.01 * Math.PI / 180);          // directions this close are parallel
const P = (m, v) => [m.pos[3 * v], m.pos[3 * v + 1], m.pos[3 * v + 2]];

// One pick, in the part's own coordinates. kind: 'corner' | 'edge' | 'face'; id: a number in m.corners, m.edges or m.faces.
//   tris   what the distance is measured on: triangles; an edge's segment is [p, q, q], a corner is [p, p, p]
//   shape  'point' | 'line' | 'arc' | 'circle' | 'curve' | 'plane' | 'cylinder' | 'sphere' | 'curved'
//   rows   what the panel shows for it; approx lists the rows that come from facets
function pick(m, kind, id) {
  if (kind === 'corner') { const p = P(m, m.corners[id]); return { kind, id, shape: 'point', tris: [[p, p, p]], point: p, rows: { position: p }, approx: [] }; }
  if (kind === 'edge') {
    const e = m.edges[id], tris = [];
    for (let i = 0; i < e.pairs.length; i += 2) { const p = P(m, e.pairs[i]), q = P(m, e.pairs[i + 1]); tris.push([p, q, q]); }
    const out = { kind, id, shape: e.kind, tris, rows: { length: e.exactLength ?? e.length }, approx: e.kind === 'curve' ? ['length'] : [] };
    if (e.kind === 'line') { const ends = e.verts.filter((v) => e.pairs.filter((x) => x === v).length === 1).map((v) => P(m, v)); out.point = ends[0]; out.dir = unit(sub(ends[1], ends[0])); out.ends = ends; }
    out.full = e.kind === 'circle';   // a whole circle: the panel leads with its diameter
    if (e.kind === 'arc' || e.kind === 'circle') Object.assign(out, { centre: e.centre, radius: e.radius, axis: e.axis, rows: { ...out.rows, radius: e.radius, diameter: 2 * e.radius, centre: e.centre } });
    return out;
  }
  const f = m.faces[id], border = m.faceEdges[id].map((e) => m.edges[e]);
  const out = { kind, id, shape: f.kind, tris: faceTris(m, id), rows: { area: f.area, loop: border.reduce((s, e) => s + (e.exactLength ?? e.length), 0) }, approx: border.some((e) => e.kind === 'curve') ? ['loop'] : [] };
  if (f.kind === 'plane') {
    Object.assign(out, { point: f.point, normal: f.normal });
    if (border.length === 1 && border[0].kind === 'circle') Object.assign(out, { centre: border[0].centre, radius: border[0].radius, rows: { ...out.rows, area: Math.PI * border[0].radius ** 2, centre: border[0].centre } });   // a disc
    else if (border.some((e) => e.kind === 'arc' || e.kind === 'circle' || e.kind === 'curve')) out.approx.push('area');   // a flat face with a round border: the area is the facets'
  } else if (f.kind === 'cylinder') {
    Object.assign(out, { point: f.centre, dir: f.axis, radius: f.radius, sag: sag(m, f, (p) => len(cross(sub(p, f.centre), f.axis))), rows: { radius: f.radius, diameter: 2 * f.radius, area: areas(m).cylArea(f), loop: out.rows.loop } });
    out.full = !border.some((e) => e.kind === 'line' || e.kind === 'arc');   // a whole round wall (a hole, a post), not a fillet's strip
    if (border.some((e) => e.kind === 'curve')) out.approx.push('area');   // a wall cut on a slant or by another round face: the unrolled border is a curve, drawn with straight pieces
  } else if (f.kind === 'sphere') {
    Object.assign(out, { centre: f.centre, radius: f.radius, sag: sag(m, f, (p) => len(sub(p, f.centre))), rows: { radius: f.radius, diameter: 2 * f.radius, area: areas(m).sphArea(f), loop: out.rows.loop } });
    // The area is summed over ball triangles, whose sides are great circles. That is the true area of a whole ball and of a
    // piece whose border runs along great circles (arcs with the ball's own radius). A ball cut any other way comes out a little off.
    if (border.some((e) => !((e.kind === 'arc' || e.kind === 'circle') && Math.abs(e.radius - f.radius) <= 1e-3 * f.radius))) out.approx.push('area');
  } else out.approx.push('area');
  return out;
}
// How far the facets of a round face sit off its true surface: the most over the middles of its triangles' sides.
function sag(m, f, rho) {
  let s = f.miss ?? 0;
  for (const t of f.tris) for (let j = 0; j < 3; j++) { const a = P(m, m.idx[3 * t + j]), b = P(m, m.idx[3 * t + (j + 1) % 3]); s = Math.max(s, Math.abs(rho([0, 1, 2].map((k) => (a[k] + b[k]) / 2)) - f.radius)); }
  return s;
}

// The "core" of a pick for the exact formulas: a point (corner, ball centre), a line (straight edge, cylinder axis) or a plane (flat face).
const core = (a) => (a.shape === 'point' ? { point: a.point } : a.shape === 'sphere' ? { point: a.centre, r: a.radius } : a.shape === 'line' ? { point: a.point, dir: a.dir }
  : a.shape === 'cylinder' ? { point: a.point, dir: a.dir, r: a.radius } : a.shape === 'plane' ? { point: a.point, normal: a.normal } : null);
// The distance between two cores, when it is one number: undefined when the cores cross or run at an angle.
function coreDistance(a, b) {
  if (a.normal && !b.normal) return coreDistance(b, a);
  if (a.dir && !b.dir && !b.normal) return coreDistance(b, a);
  const d = sub(b.point, a.point);
  if (!a.dir && !a.normal) return b.normal ? Math.abs(dot(d, b.normal)) : b.dir ? len(cross(d, b.dir)) : len(d);          // a point to a plane, a line, a point
  if (a.dir) { if (b.normal) return Math.abs(dot(a.dir, b.normal)) < Math.sin(0.01 * Math.PI / 180) ? Math.abs(dot(d, b.normal)) : undefined;   // a line along a plane
    return Math.abs(dot(a.dir, b.dir)) > PARALLEL ? len(cross(d, a.dir)) : undefined; }                                   // two parallel lines
  return Math.abs(dot(a.normal, b.normal)) > PARALLEL ? Math.abs(dot(d, a.normal)) : undefined;                            // two parallel planes
}

// A round edge is measured from its centre, so two of them give the distance centre to centre. The wall of a
// hole or a post is a surface, and stays one: that is how the gap from it is measured.
const measured = (x) => (x.kind === 'edge' && x.centre ? { ...x, shape: 'point', ofRound: true, point: x.centre, tris: [[x.centre, x.centre, x.centre]] } : x);

// Is a spot in a flat face's plane shut in by the face on every side, as the centre of a hole through it is?
// Each side of each triangle covers a range of directions from the spot; together they must go all the way round.
function shutIn(p, f) {
  const [u, v] = basis(f.normal), spans = [];
  for (const t of f.tris) for (let j = 0; j < 3; j++) {
    const x = sub(t[j], p), y = sub(t[(j + 1) % 3], p), a = Math.atan2(dot(x, v), dot(x, u));
    let turn = Math.atan2(dot(y, v), dot(y, u)) - a;
    if (turn > Math.PI) turn -= 2 * Math.PI; else if (turn < -Math.PI) turn += 2 * Math.PI;
    const lo = turn < 0 ? a + turn : a, hi = lo + Math.abs(turn);
    for (const k of [0, 2, 4]) spans.push([lo + k * Math.PI, hi + k * Math.PI]);
  }
  spans.sort((x, y) => x[0] - y[0]);
  let end = Math.PI;                                        // the directions from half a turn on, for one whole turn
  for (const [lo, hi] of spans) { if (hi <= end) continue; if (lo > end + 1e-6) return false; end = hi; if (end >= 3 * Math.PI - 1e-6) return true; }
  return false;
}

// Two picks → { distance, from, to, approx, exact?, angle?, centre?: { distance, min, max }, delta? }
function between(a, b) {
  a = measured(a); b = measured(b);
  const m = distance(a.tris, b.tris), out = { distance: m.best, from: m.from, to: m.to, approx: false };
  const faceted = (x) => ['arc', 'circle', 'curve', 'cylinder', 'sphere', 'curved'].includes(x.shape);
  const ca = core(a), cb = core(b), d0 = ca && cb ? coreDistance(ca, cb) : undefined;
  if (m.best > 1e-9 && (faceted(a) || faceted(b))) {
    out.approx = true;
    if (d0 !== undefined && (ca.r || cb.r)) {                 // a round face: the candidates are d0 ± r1 ± r2; one counts only if the mesh agrees
      const r1 = ca.r ?? 0, r2 = cb.r ?? 0, tol = (a.sag ?? 0) + (b.sag ?? 0) + 1e-6;
      const best = [d0 - r1 - r2, d0 - r1 + r2, d0 + r1 - r2, d0 + r1 + r2].map(Math.abs).sort((x, y) => Math.abs(x - m.best) - Math.abs(y - m.best))[0];
      if (Math.abs(best - m.best) <= tol) { out.distance = best; out.approx = false; out.exact = 'formula'; }
    }
  }
  // A hole's centre has no material under it: to a face the hole goes through, the distance is to the face's plane, not to the hole's side.
  const [c, f] = a.ofRound ? [a, b] : [b, a];
  if (c.ofRound && f.shape === 'plane' && m.best > d0 + 1e-9) {
    const foot = add(c.point, f.normal, dot(sub(f.point, c.point), f.normal));
    if (shutIn(foot, f)) { out.distance = d0; [out.from, out.to] = c === a ? [c.point, foot] : [foot, c.point]; }
  }
  // angle: two flat faces, two straight edges, or one of each
  const dirOf = (x) => (x.shape === 'line' ? x.dir : null), nOf = (x) => (x.shape === 'plane' ? x.normal : null);
  const deg = (c) => Math.acos(Math.min(1, Math.max(-1, c))) * 180 / Math.PI;
  let angle;
  if (nOf(a) && nOf(b)) angle = 180 - deg(dot(a.normal, b.normal));                    // the angle through the material: a cube's top and side give 90
  else if (dirOf(a) && dirOf(b)) angle = deg(Math.abs(dot(a.dir, b.dir)));             // 0 to 90
  else if ((dirOf(a) && nOf(b)) || (nOf(a) && dirOf(b))) angle = 90 - deg(Math.abs(dot(dirOf(a) ?? dirOf(b), nOf(a) ?? nOf(b))));   // an edge and a face: 0 to 90
  if (angle !== undefined && angle > 0.01 && angle < 179.99) out.angle = angle;
  // parallel flat faces that don't face each other: the gap between their planes is another number than the least distance
  if (nOf(a) && nOf(b) && d0 !== undefined && Math.abs(d0 - m.best) > 1e-6) out.planes = d0;
  // circular things: the distance between centres (to a cylinder: its axis), and the least and most by the radii
  const round = (x) => x.radius !== undefined;
  if (round(a) && round(b)) {
    const la = a.shape === 'cylinder' ? { point: a.point, dir: a.dir } : { point: a.centre }, lb = b.shape === 'cylinder' ? { point: b.point, dir: b.dir } : { point: b.centre };
    const c = coreDistance(la, lb);                           // undefined for two cylinders whose axes aren't parallel: no one number then
    if (c !== undefined) {
      // Two circles in parallel planes: h between the planes, w across them. One inside the other: the least is the ring between them.
      const na = a.axis ?? a.normal, nb = b.axis ?? b.normal, h = na && nb && Math.abs(dot(na, nb)) > PARALLEL ? Math.abs(dot(sub(b.centre, a.centre), na)) : 0;
      const w = Math.sqrt(Math.max(0, c * c - h * h));
      out.centre = { distance: c, min: Math.hypot(h, Math.max(0, w - a.radius - b.radius, Math.abs(a.radius - b.radius) - w)), max: Math.hypot(h, w + a.radius + b.radius) };
    }
  }
  if (a.shape === 'point' && b.shape === 'point') out.delta = sub(b.point, a.point).map(Math.abs);
  return out;
}
// The one size drawn on the model for a single pick, the panel's leading one: a straight or free edge's length, a whole
// circle's diameter, another round thing's radius. → { key, value, approx, from?, to? }, or null for a corner and a flat face.
// at: the spot picked; toward: the way the camera looks; right: the screen's right. A diameter is laid square to the view, so it
// shows at its full width.
function mainSize(a, at, toward, right) {
  if (a.kind === 'edge' && !a.centre) return { key: 'length', value: a.rows.length, approx: a.approx.includes('length'), from: a.ends?.[0], to: a.ends?.[1] };
  if (a.radius === undefined || a.shape === 'plane') return null;
  const n = a.shape === 'cylinder' ? a.dir : a.axis, r = a.radius;
  const c = a.shape === 'cylinder' ? add(a.point, n, dot(sub(at, a.point), n)) : a.centre;       // a wall: on its axis, level with the spot picked
  if (a.full) {
    let d = cross(n, toward);
    if (len(d) < 0.02) d = add(right, n, -dot(right, n));                                         // looked at straight down the axis: along the screen
    d = unit(d); if (dot(d, right) < 0) d = d.map((x) => -x);
    return { key: 'diameter', value: 2 * r, approx: false, from: add(c, d, -r), to: add(c, d, r) };
  }
  const out = a.shape === 'sphere' && a.rows.loop === 0 ? right : unit(sub(at, c));                // a whole ball: along the screen; a part of a round thing: to the spot
  return { key: 'radius', value: r, approx: false, from: c, to: add(c, out, r) };
}
// A pick moved to where its part stands in the project. e: the 16 numbers of the part's matrix, column by column
// (three.js matrix.elements). The matrix may move and turn, never scale: sizes, areas and radii stay as they are.
function placed(a, e) {
  const pt = (p) => [e[0] * p[0] + e[4] * p[1] + e[8] * p[2] + e[12], e[1] * p[0] + e[5] * p[1] + e[9] * p[2] + e[13], e[2] * p[0] + e[6] * p[1] + e[10] * p[2] + e[14]];
  const dir = (d) => [e[0] * d[0] + e[4] * d[1] + e[8] * d[2], e[1] * d[0] + e[5] * d[1] + e[9] * d[2], e[2] * d[0] + e[6] * d[1] + e[10] * d[2]];
  const out = { ...a, tris: a.tris.map((t) => t.map(pt)), rows: { ...a.rows } };
  for (const k of ['point', 'centre']) if (a[k]) out[k] = pt(a[k]);
  for (const k of ['dir', 'normal', 'axis']) if (a[k]) out[k] = dir(a[k]);
  if (a.ends) out.ends = a.ends.map(pt);
  for (const k of ['position', 'centre']) if (a.rows[k]) out.rows[k] = pt(a.rows[k]);
  return out;
}

// A binary STL as a triangle soup: 9 numbers a triangle. Only for the tests: the viewer's own parts come from three.js.
function stlSoup(buf) {
  const d = new DataView(buf), n = d.getUint32(80, true), out = new Float32Array(n * 9);
  for (let t = 0; t < n; t++) for (let k = 0; k < 9; k++) out[9 * t + k] = d.getFloat32(84 + 50 * t + 12 + 4 * k, true);
  return out;
}

export { analyse, pick, placed, between, mainSize, stlSoup, faceTris, closestTri, distance };
