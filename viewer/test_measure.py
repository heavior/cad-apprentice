"""Browser tests for the measure tool (measure-core.js, measure.js): faces, edges and corners found from a part's
triangles, the sizes of one pick, the distance between two, the panel, the marks, and how it lives beside
comments and the Customizer.

Run from this folder (needs uv):

    uv run -q --with playwright==1.61.0 python -m unittest test_measure

The math is checked on the fixtures in test_data/measure/ (part.scad and fillet.scad made them), in the
page, the way the viewer runs it. The rest uses test_viewer.py's sample project: plate (-40, -25, 0)–(40, 25,
6); post, a cylinder r 8 from z 6 to 50 at (-20, 0); bar (-20, -5, 38)–(30, 5, 46); hook (24, -5, 22)–(30, 5,
38).
"""
import json
import math
import unittest

import test_viewer as tv
from test_viewer import Base, HERE, PLATE, POST, BAR, HOOK, step_view


def setUpModule():
    tv.setUpModule()


def tearDownModule():
    tv.tearDownModule()


DATA = HERE / 'test_data' / 'measure'

# The probe's checks of one pick and of two (check-pair.js), as a page script: each row is
# { name, got, want, ok }. The last rows build their own shapes.
CHECK_PAIR = r'''async (url) => {
  const { analyse, pick, between, placed, stlSoup } = await import(new URL('measure-core.js', location.href).href);
  const m = analyse(stlSoup(await (await fetch(url)).arrayBuffer()));
  const rows = [];
  const row = (name, got, want, tol = 1e-4) => { const ok = typeof want === 'number' ? Math.abs(got - want) <= tol : got === want; rows.push({ name, got: got ?? null, want: want ?? null, ok }); };
  const near = (a, b, t = 0.01) => Math.abs(a - b) < t;
  const face = (test) => pick(m, 'face', m.faces.findIndex(test)), edge = (test) => pick(m, 'edge', m.edges.findIndex(test));
  const P = (v) => [m.pos[3 * v], m.pos[3 * v + 1], m.pos[3 * v + 2]];
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const corner = (x, y, z) => pick(m, 'corner', m.corners.findIndex((v) => near(P(v)[0], x) && near(P(v)[1], y) && near(P(v)[2], z)));
  const hole = face((f) => f.kind === 'cylinder' && near(f.radius, 4)), post = face((f) => f.kind === 'cylinder' && near(f.radius, 6)), ball = face((f) => f.kind === 'sphere');
  const flat = (n, at) => face((f) => f.kind === 'plane' && near(Math.abs(dot(f.normal, n)), 1, 1e-6) && near(dot(f.point, n), at));
  const bottom = flat([0, 0, 1], 0), top = flat([0, 0, 1], 6), postTop = flat([0, 0, 1], 20), cubeTop = flat([0, 0, 1], 10), cubeSide = flat([1, 0, 0], 30), cubeFront = flat([0, 1, 0], 60);
  const rim = edge((e) => e.kind === 'circle' && near(e.radius, 4) && near(e.centre[2], 6)), postRim = edge((e) => e.kind === 'circle' && near(e.radius, 6) && near(e.centre[2], 20));
  const cubeEdge = edge((e) => e.kind === 'line' && e.verts.every((v) => near(P(v)[2], 10) && near(P(v)[0], 20)));
  row('post: radius', post.rows.radius, 6); row('post: area', post.rows.area, 2 * Math.PI * 6 * 14); row('post: loop length', post.rows.loop, 2 * 2 * Math.PI * 6);
  row('post top (a disc): area', postTop.rows.area, Math.PI * 36); row('post top: centre z', postTop.rows.centre[2], 20);
  row('hole rim: length', rim.rows.length, 2 * Math.PI * 4); row('hole rim: centre x', rim.rows.centre[0], 15);
  row('ball: area', ball.rows.area, 4 * Math.PI * 64, 0.01); row('plate top: area marked as from facets', top.approx.includes('area'), true);
  row('cube top: area', cubeTop.rows.area, 100); row('cube top: loop length', cubeTop.rows.loop, 40); row('cube edge: length', cubeEdge.rows.length, 10);
  let r = between(hole, post); row('hole wall to post wall', r.distance, 17, 1e-6); row('  from facets', r.approx, false); row('  centre distance', r.centre.distance, 27); row('  centre min', r.centre.min, 17); row('  centre max', r.centre.max, 37);
  r = between(post, ball); row('post wall to ball', r.distance, 26, 1e-6); row('  from facets', r.approx, false);
  r = between(bottom, top); row('plate bottom to top', r.distance, 6, 1e-6); row('  from facets', r.approx, false); row('  no angle', r.angle, undefined);
  r = between(cubeTop, cubeSide); row('cube top to cube side: distance', r.distance, 0); row('  angle', r.angle, 90);
  r = between(cubeTop, top); row('cube top to plate top (parallel, not facing): between the planes', r.planes, 4); row('  least distance', r.distance, Math.hypot(20, 4), 1e-4); row('  from facets', r.approx, false);
  r = between(corner(20, 60, 10), corner(30, 70, 0)); row('cube corner to corner', r.distance, Math.hypot(10, 10, 10)); row('  delta x', r.delta[0], 10); row('  delta z', r.delta[2], 10);
  r = between(corner(20, 60, 10), ball); row('cube corner to ball', r.distance, Math.hypot(22, 0, 2) - 8, 1e-6); row('  from facets', r.approx, false);
  r = between(cubeEdge, cubeFront); row('cube edge (along y) to cube front: angle', r.angle, 90); r = between(cubeEdge, cubeTop); row('cube edge to cube top: no angle', r.angle, undefined);
  r = between(rim, postRim); row('hole rim to post rim: centre distance', r.centre.distance, Math.hypot(27, 14)); row('  from facets', r.approx, true);
  r = between(ball, cubeSide); row('ball to cube side', r.distance, 4, 1e-6); row('  from facets', r.approx, false);
  r = between(ball, top); row('ball to plate top (the ball is beside the plate: no formula fits)', r.distance, Math.hypot(20, 2) - 8, 0.02); row('  from facets', r.approx, true);
  r = between(post, top); row('post wall to plate top (they touch)', r.distance, 0); row('  from facets', r.approx, false);
  // the part turned 90 degrees about z and moved by (100, 0, 5): (x, y, z) goes to (100 - y, x, z + 5)
  const turn = [0, 1, 0, 0, -1, 0, 0, 0, 0, 0, 1, 0, 100, 0, 5, 1], at = (p) => placed(p, turn);
  row('placed: hole rim centre x', at(rim).rows.centre[0], 100 - 20); row('placed: hole rim centre y', at(rim).rows.centre[1], 15); row('placed: hole rim centre z', at(rim).rows.centre[2], 11);
  r = between(at(hole), at(post)); row('placed: hole wall to post wall', r.distance, 17, 1e-6); row('  from facets', r.approx, false);
  r = between(at(cubeTop), at(cubeSide)); row('placed: cube top to cube side, angle', r.angle, 90);
  r = between(at(post), post); row('one part placed, one not: post wall to post wall', r.distance, Math.hypot(100 - 20 - 42, 42 - 20) - 12, 1e-6); row('  from facets', r.approx, false);
  // shapes made here, not read from the part: a ball of r 10 cut flat at z = z0 (n sides around, k rings), and two crossing cylinders of r 2
  const soup = (tris) => Float32Array.from(tris.flat(2));
  function dome(R, z0, n, k) {
    const top = Math.acos(z0 / R), ring = (i) => Array.from({ length: n }, (_, j) => { const t = top * (1 - i / k), p = 2 * Math.PI * j / n; return [R * Math.sin(t) * Math.cos(p), R * Math.sin(t) * Math.sin(p), R * Math.cos(t)]; });
    const tris = [], base = ring(0);
    for (let i = 0; i < k; i++) { const a = ring(i), b = ring(i + 1); for (let j = 0; j < n; j++) { const j1 = (j + 1) % n; if (i === k - 1) tris.push([a[j], a[j1], [0, 0, R]]); else tris.push([a[j], a[j1], b[j1]], [a[j], b[j1], b[j]]); } }
    for (let j = 0; j < n; j++) tris.push([[0, 0, z0], base[(j + 1) % n], base[j]]);
    return tris;
  }
  function rod(n, R, z0, z1, map) {
    const tris = [];
    for (let j = 0; j < n; j++) { const a = 2 * Math.PI * j / n, b = 2 * Math.PI * ((j + 1) % n) / n, A = [R * Math.cos(a), R * Math.sin(a)], C = [R * Math.cos(b), R * Math.sin(b)];
      tris.push([[...A, z0], [...C, z0], [...C, z1]], [[...A, z0], [...C, z1], [...A, z1]], [[0, 0, z0], [...C, z0], [...A, z0]], [[0, 0, z1], [...A, z1], [...C, z1]]); }
    return tris.map((t) => t.map(map));
  }
  const round = (tris, kind) => { const x = analyse(soup(tris)); return x.faces.map((f, i) => (f.kind === kind ? pick(x, 'face', i) : null)).filter(Boolean); };
  const half = round(dome(10, 0, 48, 12), 'sphere')[0], cap = round(dome(10, 5, 64, 12), 'sphere')[0];
  row('half a ball: area', half.rows.area, 2 * Math.PI * 100); row('  area not marked as from facets', half.approx.includes('area'), false);
  row('a ball cut off centre: area, near the true one', cap.rows.area, 2 * Math.PI * 10 * 5, 0.5); row('  area marked as from facets', cap.approx.includes('area'), true);
  const rods = round([...rod(64, 2, 0, 40, (p) => p), ...rod(64, 2, -30, 30, ([x, y, z]) => [z, y, x + 10])], 'cylinder');
  r = between(rods[0], rods[1]); row('two crossing cylinders: distance', r.distance, 0); row('  no centre distance', r.centre, undefined);
  return { rows, faces: m.faces.length, ball: ball.rows.area, ballApprox: ball.approx };
}'''

# A fixture's faces in the page: their kinds and radii.
FACES = r'''async (url) => {
  const { analyse, stlSoup } = await import(new URL('measure-core.js', location.href).href);
  const m = analyse(stlSoup(await (await fetch(url)).arrayBuffer()));
  return { faces: m.faces.map((f) => ({ kind: f.kind, radius: f.radius ?? null })), edges: m.edges.length, corners: m.corners.length };
}'''


class CoreTest(Base):
    """The math on the fixtures, in the page."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        (cls.shared.dir / 'measure').mkdir()
        for f in DATA.glob('*.stl'):
            cls.shared.touch('measure/' + f.name, f.read_bytes())

    def setUp(self):
        super().setUp()
        self.open()

    def faces(self, name):
        return self.ev(FACES, 'project/measure/' + name)

    def test_1_part64_faces_edges_corners(self):
        m = self.faces('part64.stl')
        kinds = [f['kind'] for f in m['faces']]
        self.assertEqual((len(kinds), kinds.count('plane'), kinds.count('cylinder'), kinds.count('sphere')), (20, 13, 6, 1))
        self.assertEqual((m['edges'], m['corners']), (40, 24))

    def test_2_every_check_of_the_probe(self):
        r = self.ev(CHECK_PAIR, 'project/measure/part64.stl')
        self.assertEqual(len(r['rows']), 56)
        for row in r['rows']:
            self.assertTrue(row['ok'], '%s: got %s, want %s' % (row['name'], row['got'], row['want']))

    def test_3_part24_loses_the_balls_poles(self):
        self.assertEqual(len(self.faces('part24.stl')['faces']), 22)
        r = self.ev(CHECK_PAIR, 'project/measure/part24.stl')
        bad = [row['name'] for row in r['rows'] if not row['ok']]
        self.assertEqual(bad, ['ball: area'])
        self.assertNear(r['ball'], 797.44, 0.01)
        self.assertIn('area', r['ballApprox'])

    def test_4_a_fillet_of_two_pieces_has_no_radius_of_three(self):
        two = self.faces('fillet2.stl')['faces']
        self.assertEqual([f['kind'] for f in two].count('curved'), 1)
        self.assertFalse([f for f in two if f['radius'] and abs(f['radius'] - 3) < 0.01])
        three = [f['radius'] for f in self.faces('fillet3.stl')['faces'] if f['kind'] == 'cylinder']
        self.assertTrue(any(abs(r - 3) < 1e-4 for r in three), three)
        self.assertTrue(any(abs(r - 2.5) < 1e-4 for r in three), three)


if __name__ == '__main__':
    unittest.main()
