"""Browser tests for the measure tool (measure-core.js, measure.js): faces, edges and corners found from a part's
triangles, the sizes of one pick, the distance between two, the panel, the marks, and how it lives beside
comments and the Customizer.

Run from this folder (needs uv):

    uv run -q --no-project --with playwright==1.61.0 python -m unittest test_measure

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
  const { analyse, pick, between, mainSize, placed, stlSoup } = await import(new URL('measure-core.js', location.href).href);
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
  row('post: a whole circle', post.full, true); row('hole: a whole circle', hole.full, true); row('hole rim: a whole circle', rim.full, true);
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
  r = between(rim, postRim); row('hole rim to post rim: centre to centre', r.distance, Math.hypot(27, 14)); row('  from facets', r.approx, false); row('  delta x', r.delta[0], 27); row('  delta z', r.delta[2], 14);
  row('  the least between the rims', r.centre.min, Math.hypot(17, 14)); row('  the most', r.centre.max, Math.hypot(37, 14));
  const holeLow = edge((e) => e.kind === 'circle' && near(e.radius, 4) && near(e.centre[2], 0)), postLow = edge((e) => e.kind === 'circle' && near(e.radius, 6) && near(e.centre[2], 6));
  r = between(rim, holeLow); row('hole rim to its other rim: the depth', r.distance, 6); row('  the least between them', r.centre.min, 6);
  r = between(rim, bottom); row('hole rim to plate bottom: the thickness', r.distance, 6, 1e-6); row('  from facets', r.approx, false); row('  the line goes straight down', r.to[0], 15);
  row('hole rim to its own face', between(top, rim).distance, 0); row('hole rim to a face beside it', between(rim, cubeTop).distance, Math.hypot(5, 40, 4));
  r = between(post, rim); row('post wall to hole rim: to its centre', r.distance, 21, 1e-6); row('  from facets', r.approx, false); row('  the line ends on the centre', r.to[0], 15);
  r = between(corner(20, 60, 10), rim); row('corner to hole rim: to its centre', r.distance, Math.hypot(5, 40, 4));
  const ring = placed(postLow, [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, -27, 0, 0, 1]);
  r = between(rim, ring); row('one circle inside another: centres', r.distance, 0); row('  the least is the ring', r.centre.min, 2);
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
  // the size drawn for one pick: from above, from the front, and for each kind
  const down = [0, 0, -1], back = [0, 1, 0], right = [1, 0, 0], span = (s) => Math.hypot(s.to[0] - s.from[0], s.to[1] - s.from[1], s.to[2] - s.from[2]);
  for (const [name, way] of [['above', down], ['the front', back]]) {
    const s = mainSize(rim, [19, 20, 6], way, right);
    row('drawn, hole rim from ' + name, s.key, 'diameter'); row('  value', s.value, 8); row('  as long as it says', span(s), 8); row('  left to right', s.from[0], 11); row('  through the centre', (s.from[1] + s.to[1]) / 2, 20);
  }
  let one = mainSize(post, [42, 14, 13], back, right); row('drawn, post wall', one.key, 'diameter'); row('  level with the spot', one.from[2], 13); row('  as long as it says', span(one), 12);
  one = mainSize(ball, [42, 52, 8], back, right); row('drawn, ball', one.key, 'radius'); row('  along the screen', one.to[0], 50);
  one = mainSize(cubeEdge, [20, 65, 10], back, right); row('drawn, cube edge', one.key, 'length'); row('  as long as it says', span(one), 10);
  const bend = edge((e) => e.kind === 'arc' && near(e.radius, 5) && near(e.centre[0], 5) && near(e.centre[1], 5) && near(e.centre[2], 6));
  one = mainSize(bend, [5 - 5 * Math.SQRT1_2, 5 - 5 * Math.SQRT1_2, 6], down, right); row('drawn, arc', one.key, 'radius'); row('  from its centre', one.from[0], 5); row('  as long as it says', span(one), 5);
  one = mainSize(at(rim), [80, 19, 11], down, right); row('drawn, a rim on a turned part', one.from[0], 76); row('  through its centre', one.from[1], 15);
  row('drawn, a flat face: nothing', mainSize(cubeTop, [25, 65, 10], down, right), null); row('drawn, a corner: nothing', mainSize(corner(20, 60, 10), [20, 60, 10], down, right), null);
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
        self.assertEqual(len(r['rows']), 100)
        for row in r['rows']:
            self.assertTrue(row['ok'], '%s: got %s, want %s' % (row['name'], row['got'], row['want']))

    def test_3_part24_loses_the_balls_poles(self):
        self.assertEqual(len(self.faces('part24.stl')['faces']), 22)
        r = self.ev(CHECK_PAIR, 'project/measure/part24.stl')
        bad = {row['name']: row['got'] for row in r['rows'] if not row['ok']}
        self.assertEqual(list(bad), ['ball: area', '  along the screen'])
        self.assertNear(bad['  along the screen'], 42, 1e-6)      # it has a border now, so its radius runs to the spot picked
        self.assertNear(r['ball'], 797.44, 0.01)
        self.assertIn('area', r['ballApprox'])

    def test_4_a_fillet_of_two_pieces_has_no_radius_of_three(self):
        two = self.faces('fillet2.stl')['faces']
        self.assertEqual([f['kind'] for f in two].count('curved'), 1)
        self.assertFalse([f for f in two if f['radius'] and abs(f['radius'] - 3) < 0.01])
        three = [f['radius'] for f in self.faces('fillet3.stl')['faces'] if f['kind'] == 'cylinder']
        self.assertTrue(any(abs(r - 3) < 1e-4 for r in three), three)
        self.assertTrue(any(abs(r - 2.5) < 1e-4 for r in three), three)
        # The fillet is a strip of a round wall, so it leads with its radius; the hole is a whole one, its diameter.
        full = self.ev('''async (url) => {
          const { analyse, stlSoup, pick } = await import(new URL('measure-core.js', location.href).href);
          const m = analyse(stlSoup(await (await fetch(url)).arrayBuffer()));
          return m.faces.map((f, i) => f.kind === 'cylinder' ? [Math.round(f.radius * 10) / 10, pick(m, 'face', i).full] : null).filter(Boolean).sort(); }''',
                       'project/measure/fillet3.stl')
        self.assertEqual(full, [[2.5, True], [3, False]])


# ---------------------------------------------------------------------------------------------
# The viewer's own parts, and the tool in the page.

# A selection's rows as the panel shows them: { key: [numbers…], text }.
PANEL = r'''(i) => {
  const s = document.querySelector(['#m-sel1', '#m-sel2', '#m-results'][i]);
  if (s.hidden || !s.children.length) return null;
  const rows = {};
  for (const r of s.querySelectorAll('.m-row')) { const b = r.querySelector('.m-val'); rows[r.dataset.key] = { value: b.dataset.value.split(',').map(Number), text: b.textContent }; }
  return { title: s.querySelector('.m-title')?.textContent ?? '', rows };
}'''

# The 2D layer's alpha at a page spot, and whether it has anything painted at all.
LAYER = r'''([x, y]) => {
  const c = document.querySelector('#measure-layer'), r = c.getBoundingClientRect(), g = c.getContext('2d');
  return g.getImageData(Math.round((x - r.left) * c.width / r.width), Math.round((y - r.top) * c.height / r.height), 1, 1).data[3];
}'''
LAYER_EMPTY = r'''() => {
  const c = document.querySelector('#measure-layer'), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
  for (let i = 3; i < d.length; i += 4) if (d[i] > 0) return false;
  return true;
}'''
FRAMES = '() => new Promise((ok) => requestAnimationFrame(() => requestAnimationFrame(() => requestAnimationFrame(ok))))'


class Tool(Base):
    """Helpers: where to click, the tool's state and its panel."""

    def screen(self, p, part=None):
        """Page px of a point: in the view's coordinates, or in a part's own (moved by its matrix)."""
        if part:
            return self.ev('''([p, path]) => { const l = viewer.parts.leaves.get(path); const v = new T.V(...p).applyMatrix4(l.obj.matrix);
              return T.screen(v.toArray()); }''', [p, part])
        return self.ev('(p) => T.screen(p)', p)

    def near(self, a, b, part=None):
        """3 px from point a toward point b on screen: on the face, inside the 8 px and 6 px of a
        corner and an edge."""
        (ax, ay), (bx, by) = self.screen(a, part), self.screen(b, part)
        d = math.hypot(bx - ax, by - ay)
        self.assertGreater(d, 20, 'the face is seen nearly edge-on')
        return ax + 3 * (bx - ax) / d, ay + 3 * (by - ay) / d

    def on(self):
        if not self.ev('() => viewer.measure.on'):
            self.page.click('#t-measure')
        self.assertTrue(self.ev('() => viewer.measure.on'))

    def click(self, spot, part=None, **kw):
        """Clicks a page spot, after checking which part is under it."""
        if part:
            self.assertEqual(self.ev('([x, y]) => T.hitAt(x, y)?.path', list(spot)), part, 'the part under the pointer')
        self.page.mouse.click(*spot, **kw)

    def pick(self, p, part=None, toward=None, own=None):
        """Picks a face at the point p, or (with toward) the corner or the edge at p. own: p and toward
        are the part's own points; part is then the part's path."""
        before = len(self.picks())
        spot = self.near(p, toward, own and part) if toward else self.screen(p, own and part)
        self.click(spot, part)
        self.assertEqual(len(self.picks()), min(before + 1, 2), 'a pick at %s' % (p,))

    def picks(self):
        return self.ev('() => viewer.measure.state().picks')

    def mstate(self):
        return self.ev('() => viewer.measure.state()')

    def panel(self, i):
        return self.ev(PANEL, i)

    def value(self, i, key):
        rows = self.panel(i)['rows']
        self.assertIn(key, rows, 'the row %s of %s' % (key, ['Selection 1', 'Selection 2', 'Results'][i]))
        v = rows[key]['value']
        return v if len(v) > 1 else v[0]

    def no_approx(self, i):
        for k, r in self.panel(i)['rows'].items():
            self.assertNotIn('≈', r['text'], 'row %s' % k)

    def frames(self):
        self.ev(FRAMES)


class FacesTest(Tool):
    """Faces, edges and corners of the sample's STL parts."""

    def test_5_the_sample_parts(self):
        self.open()
        r = self.ev('''(names) => names.map((n) => { const m = viewer.measure.model(T.leaf(n));
          return { faces: m.faces.map((f) => [f.kind, f.radius ?? null]), edges: m.edges.map((e) => e.kind), corners: m.corners.length }; })''', [PLATE, POST])
        plate, post = r
        self.assertEqual((len(plate['faces']), len(plate['edges']), plate['corners']), (6, 12, 8))
        self.assertEqual(sorted(k for k, _ in post['faces']), ['cylinder', 'plane', 'plane'])
        self.assertNear([rad for k, rad in post['faces'] if k == 'cylinder'], [8], 1e-6)
        self.assertEqual((post['edges'], post['corners']), (['circle', 'circle'], 0))


class StepFacesTest(Tool):
    """The faces of a STEP part come from the file (the worker's face numbers)."""
    reads_step = True

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        step_view(cls.shared.dir)

    def setUp(self):
        super().setUp()
        self.open()
        self.until('() => viewer.parts.leaves.get("Board / PCB")?.obj && viewer.parts.leaves.get("Arm / Bar")?.obj')

    def test_6_the_board(self):
        m = self.ev('''() => { const m = viewer.measure.model(viewer.parts.leaves.get('Board / PCB'));
          return [m.faces.length, m.edges.length, m.corners.length]; }''')
        self.assertEqual(m, [6, 12, 8])
        x, y = self.screen([-15, -10, 7.6])
        h = self.ev('''([x, y]) => { const r = viewer.view.canvas.getBoundingClientRect(), h = viewer.view.hit(x - r.left, y - r.top);
          const m = viewer.measure.model(h.leaf), f = m.faces[m.faceOf[h.tri]];
          return { path: h.leaf.path, tri: h.tri, kind: f.kind, normal: f.normal }; }''', [x, y])
        self.assertEqual(h['path'], 'Board / PCB')
        self.assertIsInstance(h['tri'], int)
        self.assertEqual(h['kind'], 'plane')
        self.assertNear(h['normal'], [0, 0, 1], 1e-6)

    def test_12_a_step_face_and_a_turned_corner(self):
        self.on()
        self.pick([-15, -10, 7.6], 'Board / PCB')
        s = self.picks()[0]
        self.assertEqual((s['part'], s['kind']), ('Board / PCB', 'face'))
        self.assertNear(self.value(0, 'area'), 1200, 1e-6)
        self.assertNear(self.value(0, 'loop'), 140, 1e-6)
        self.pick([-20, -5, 46], 'Arm / Bar', toward=[5, 0, 46], own=True)
        s = self.picks()[1]
        self.assertEqual((s['part'], s['kind']), ('Arm / Bar', 'corner'))
        self.assertNear([self.value(1, k) for k in 'xyz'], [5, -20, 56], 1e-6)


class OnePickTest(Tool):
    """The tool on and off, the hover, and the sizes of one pick."""

    def setUp(self):
        super().setUp()
        self.open()

    def test_7_on_and_off(self):
        pg = self.page
        def is_on(on):
            self.assertEqual(self.ev('() => viewer.measure.on'), on)
            self.assertEqual('on' in pg.get_attribute('#t-measure', 'class').split(), on)
            self.assertEqual(pg.get_attribute('#t-measure', 'aria-pressed'), 'true' if on else 'false')
            self.assertEqual(pg.is_visible('#measure'), on)
        is_on(False)
        self.assertTrue(pg.get_attribute('#t-measure', 'title').endswith('(D)'))
        pg.click('#t-measure')
        is_on(True)
        self.assertEqual(pg.inner_text('#m-note'), 'Click a corner, an edge or a face.')
        pg.click('#t-measure')
        is_on(False)
        pg.mouse.move(640, 760)
        pg.keyboard.press('d')
        is_on(True)
        pg.keyboard.press('d')
        is_on(False)
        pg.keyboard.press('Shift+D')
        is_on(False)
        pg.keyboard.press('Meta+D' if self.ev('() => navigator.platform').startswith('Mac') else 'Control+D')
        is_on(False)

    def test_7_off_picks_nothing(self):
        # With Measure off, faces, edges and corners can't be hovered or picked: a click only
        # turns or picks nothing, and the tip names the whole part.
        self.assertFalse(self.ev('() => viewer.measure.on'))
        for spot in (self.screen([20, -15, 6]), self.near([40, -25, 6], [0, 0, 6]), self.near([0, -25, 6], [0, 0, 6])):
            self.assertEqual(self.ev('([x, y]) => viewer.measure.target(x, y)', list(spot)), None)
            self.click(spot, PLATE)
            self.frames()
            st = self.mstate()
            self.assertEqual((st['hover'], st['picks'], st['result']), (None, [], None))
            self.assertEqual(self.page.inner_text('#tip'), PLATE)
        self.on()
        self.assertEqual(self.picks(), [])

    def test_8_hover(self):
        self.on()
        hover = '(want) => JSON.stringify(viewer.measure.state().hover) === JSON.stringify(want)'
        spot = self.screen([20, -15, 6])
        self.assertEqual(self.ev('([x, y]) => T.hitAt(x, y)?.path', spot), PLATE)
        self.page.mouse.move(*spot)
        self.until(hover, {'part': PLATE, 'kind': 'face'})
        self.page.mouse.move(*self.near([40, -25, 6], [0, 0, 6]))
        self.until(hover, {'part': PLATE, 'kind': 'corner'})
        self.page.mouse.move(*self.near([0, -25, 6], [0, 0, 6]))
        self.until(hover, {'part': PLATE, 'kind': 'edge'})
        self.page.mouse.move(640, 790)
        self.until(hover, None)

    def test_9_a_face(self):
        self.on()
        self.pick([20, -15, 6], PLATE)
        self.assertTrue(self.panel(0)['title'].startswith('1) Face · '))
        self.assertNear(self.value(0, 'area'), 4000, 1e-6)
        self.assertNear(self.value(0, 'loop'), 260, 1e-6)
        self.assertEqual(self.page.inner_text('#m-note'), 'Click another to see the distance.')

    def test_10_a_corner_and_an_edge(self):
        self.on()
        self.pick([40, -25, 6], PLATE, toward=[0, 0, 6])
        self.assertTrue(self.panel(0)['title'].startswith('1) Vertex · '))
        self.assertEqual(list(self.panel(0)['rows']), ['x', 'y', 'z'])
        self.assertNear([self.value(0, k) for k in 'xyz'], [40, -25, 6], 1e-6)
        self.pick([0, -25, 6], PLATE, toward=[0, 0, 6])
        self.assertTrue(self.panel(1)['title'].startswith('2) Edge · '))
        self.assertNear(self.value(1, 'length'), 80, 1e-6)

    def test_11_round_things(self):
        self.on()
        clear = lambda: self.page.click('#m-clear')
        self.pick([-14.3, -5.66, 30], POST)
        # A whole round wall leads with its diameter; the radius waits under Advanced.
        self.assertEqual(self.ev("() => [...document.querySelectorAll('#m-sel1 .m-row:not(.m-extra)')].map((r) => r.dataset.key)"), ['diameter'])
        self.assertNear(self.value(0, 'radius'), 8, 1e-6)
        self.assertNear(self.value(0, 'diameter'), 16, 1e-6)
        self.assertNear(self.value(0, 'area'), 2211.68, 0.01)
        self.assertNear(self.value(0, 'loop'), 100.531, 0.001)
        self.no_approx(0)
        clear()
        self.pick([-12, 0, 50], POST, toward=[-20, 0, 50])
        self.assertEqual(self.picks()[0]['kind'], 'edge')
        self.assertNear(self.value(0, 'length'), 16 * math.pi, 1e-6)
        self.assertNear(self.value(0, 'radius'), 8, 1e-6)
        self.assertNear(self.value(0, 'diameter'), 16, 1e-6)
        self.assertNear(self.value(0, 'centre'), [-20, 0, 50], 1e-6)
        # Length shares the title's line; a whole circle's diameter takes the row below it.
        top = lambda q: self.ev('(q) => Math.round(document.querySelector(q).getBoundingClientRect().top)', q)
        self.assertLess(abs(top('#m-sel1 .m-row[data-key="length"]') - top('#m-sel1 .m-title')), 6)
        self.assertGreater(top('#m-sel1 .m-row[data-key="diameter"]'), top('#m-sel1 .m-title') + 10)
        self.assertEqual(self.ev("() => [...document.querySelectorAll('#m-sel1 .m-row:not(.m-extra)')].map((r) => r.dataset.key)"), ['length', 'diameter'])
        self.no_approx(0)
        clear()
        self.pick([-20, 0, 50], POST)
        self.assertNear(self.value(0, 'area'), 64 * math.pi, 0.001)
        self.assertNear(self.value(0, 'centre'), [-20, 0, 50], 1e-6)
        self.no_approx(0)
        # 25: zero has no minus sign, each number of a Center Position on its own (D18)
        self.assertNotIn('-0', self.panel(0)['rows']['centre']['text'])


class TwoPicksTest(Tool):
    """The distance and the angle between two picks; the replace rule, Reset, Esc, Precision."""

    def setUp(self):
        super().setUp()
        self.open()
        self.on()

    def test_13_two_faces(self):
        self.pick([20, -15, 6], PLATE)
        self.pick([10, 0, 46], 'Arm / Bar')
        self.assertNear(self.value(2, 'distance'), 40, 1e-6)
        self.assertNotIn('angle', self.panel(2)['rows'])
        self.no_approx(2)
        self.page.click('#m-clear')
        self.pick([20, -15, 6], PLATE)
        self.pick([10, -5, 42], 'Arm / Bar')
        self.assertNear(self.value(2, 'distance'), 32, 1e-6)
        self.assertNear(self.value(2, 'angle'), 90, 1e-6)

    def test_14_a_wall_and_a_face(self):
        self.pick([-14.3, -5.66, 30], POST)
        self.pick([30, 0, 30], 'Arm / Hook')
        self.assertNear(self.value(2, 'distance'), 42, 1e-6)
        self.no_approx(2)

    def test_15_two_corners(self):
        self.pick([40, -25, 6], PLATE, toward=[0, 0, 6])
        self.pick([30, -5, 46], 'Arm / Bar', toward=[5, 0, 46])
        self.assertEqual([p['kind'] for p in self.picks()], ['corner', 'corner'])
        self.assertNear(self.value(2, 'distance'), math.sqrt(2100), 0.001)
        self.assertNear([self.value(2, k) for k in ('dx', 'dy', 'dz')], [10, 20, 40], 1e-6)

    def test_17_replace_clear_esc(self):
        pg = self.page
        self.pick([20, -15, 6], PLATE)
        self.pick([10, 0, 46], 'Arm / Bar')
        self.pick([30, 0, 30], 'Arm / Hook')
        self.assertEqual([p['part'] for p in self.picks()], ['Arm / Hook', 'Arm / Bar'], 'a third click replaces Selection 1')
        self.pick([20, -15, 6], PLATE)
        self.assertEqual([p['part'] for p in self.picks()], ['Arm / Hook', PLATE], 'a fourth click replaces Selection 2')
        self.pick([10, 0, 46], 'Arm / Bar')
        self.assertEqual([p['part'] for p in self.picks()], ['Arm / Bar', PLATE], 'a fifth click replaces Selection 1 again')
        pg.click('#m-clear')
        self.assertEqual(self.picks(), [])
        self.assertIsNone(self.panel(0))
        self.assertIsNone(self.panel(1))
        self.pick([20, -15, 6], PLATE)
        self.pick([10, 0, 46], 'Arm / Bar')
        pg.keyboard.press('Escape')
        self.assertEqual(self.picks(), [])
        self.assertTrue(self.ev('() => viewer.measure.on'))
        pg.keyboard.press('Escape')
        self.assertFalse(self.ev('() => viewer.measure.on'))
        self.on()
        spot = self.screen([20, -15, 6])
        self.click(spot, PLATE, button='right')
        self.assertEqual(self.picks(), [], 'a right click picks nothing')
        pg.keyboard.down('Shift')
        self.click(spot, PLATE)
        pg.keyboard.up('Shift')
        self.assertEqual(self.picks(), [], 'a Shift-click picks nothing')

    def test_18_precision_and_copy(self):
        pg = self.page
        self.pick([20, -15, 6], PLATE)
        pg.click('#m-adv')                         # Precision sits under Advanced
        pg.select_option('#m-precision', '1')
        self.assertEqual(self.panel(0)['rows']['area']['text'], '4000.0 mm²')
        pg.close()
        self.open()
        self.on()
        pg = self.page
        self.pick([20, -15, 6], PLATE)
        self.assertTrue(pg.is_visible('#m-prec'), 'Advanced stays open across a reload')
        self.assertEqual(pg.input_value('#m-precision'), '1')
        self.assertEqual(self.panel(0)['rows']['area']['text'], '4000.0 mm²')
        pg.context.grant_permissions(['clipboard-read', 'clipboard-write'])
        self.addCleanup(pg.context.clear_permissions)
        pg.click('#m-sel1 .m-row[data-key=area] .m-val')
        self.assertEqual(self.ev('() => navigator.clipboard.readText()'), '4000.0')
        pg.select_option('#m-precision', '3')     # the next test's page starts at 3 again
        pg.click('#m-adv')                         # and with Advanced closed

    def test_26_advanced_and_reset(self):
        """Length, radius, distance and angle always show; the rest and Precision wait under Advanced.
        ↺ drops the picks, and shows only while there are some."""
        pg = self.page
        self.assertFalse(pg.is_visible('#m-clear'))
        self.assertFalse(pg.is_visible('#m-adv'))
        self.pick([20, -15, 6], PLATE)
        self.pick([10, 0, 46], 'Arm / Bar')
        shown = lambda: self.ev("() => [...document.querySelectorAll('#measure .m-row')].filter((r) => r.offsetParent).map((r) => r.dataset.key)")
        main = shown()
        self.assertIn('distance', main)
        self.assertNotIn('area', main, 'a face\'s area waits under Advanced')
        self.assertFalse(pg.is_visible('#m-prec'))
        self.assertEqual(pg.get_attribute('#m-adv', 'aria-expanded'), 'false')
        # One line for each pick and the result: the short title on the left, the main size on the right.
        lines = '''() => [...document.querySelectorAll('#measure section:not([hidden])')].map((s) => {
          const t = s.querySelector('.m-title'), r = s.querySelector('.m-first');
          return [t.textContent.split(' ')[0], !r || Math.abs(r.getBoundingClientRect().top - t.getBoundingClientRect().top) < 6]; })'''
        self.assertEqual(self.ev(lines), [['1)', True], ['2)', True], ['Result', True]])
        self.assertRegex(pg.get_attribute('#m-adv', 'title'), r'^Show \d+ more sizes? and Precision$')
        pg.click('#m-adv')
        self.assertEqual(pg.get_attribute('#m-adv', 'aria-expanded'), 'true')
        self.assertIn('area', shown())
        self.assertTrue(set(main) < set(shown()))
        self.assertTrue(pg.is_visible('#m-prec'))
        self.assertEqual([t[0] for t in self.ev(lines)], ['Selection', 'Selection', 'Results'], 'Advanced: Fusion\'s titles')
        pg.click('#m-adv')
        self.assertEqual(shown(), main)
        self.assertEqual(self.ev("() => localStorage.getItem('measure-all')"), '0')
        pg.click('#m-clear')
        self.assertEqual(self.picks(), [])
        self.assertFalse(pg.is_visible('#m-clear'))
        self.assertTrue(self.ev('() => viewer.measure.on'), '↺ keeps the tool on')

    def test_28_every_pick_asks_for_room(self):
        """Measure is as tall as its rows, up to the height the bar was dragged to; each pick asks the
        panel to drop that limit if its rows no longer fit. The third and later picks ask too, though
        the count stays at 2."""
        self.ev("() => { window.grew = 0; const was = viewer.measure.onGrow; viewer.measure.onGrow = () => { grew++; was?.(); }; }")
        self.pick([20, -15, 6], PLATE)
        self.pick([10, 0, 46], 'Arm / Bar')
        self.pick([10, -5, 42], 'Arm / Bar')                         # the third click replaces the first
        self.assertEqual(self.ev('() => grew'), 3)

    def test_27_the_corner_lets_clicks_through(self):
        """The empty part of the tool column, over the model, is the model's: clicks there reach it."""
        hole = self.ev('''() => { const c = document.getElementById('corner'), r = c.getBoundingClientRect();
          const kids = [...c.children].filter((k) => k.offsetParent).map((k) => k.getBoundingClientRect());
          for (let y = r.top + 2; y < r.bottom; y += 4) for (let x = r.left + 2; x < r.right; x += 4)
            if (!kids.some((k) => x >= k.left - 1 && x <= k.right + 1 && y >= k.top - 1 && y <= k.bottom + 1)) return [x, y];
          return null; }''')
        self.assertIsNotNone(hole, 'the column has an empty part to test')
        self.assertEqual(self.ev('([x, y]) => document.elementFromPoint(x, y).tagName', hole), 'CANVAS')


class PartTest(Tool):
    """A part with holes, a post and a ball: the distance between two round things."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        d = cls.shared.dir / 'measure'
        d.mkdir(exist_ok=True)
        (d / 'part64.stl').write_bytes((DATA / 'part64.stl').read_bytes())
        (cls.shared.dir / 'view.json').write_text(json.dumps({'title': 'Measure part', 'parts': [{'name': 'Part', 'stl': 'measure/part64.stl'}]}))

    def test_16_a_hole_and_a_post(self):
        self.open()
        self.on()
        self.pick([19, 20, 6], 'Part', toward=[22, 20, 6])
        self.assertEqual(self.picks()[0]['kind'], 'edge')
        self.pick([42, 14, 13], 'Part')
        self.assertNear(self.value(2, 'distance'), 21, 1e-6)          # from the hole's center to the post's wall
        self.no_approx(2)
        self.assertNear(self.value(2, 'centre'), 27, 1e-6)
        self.assertNear(self.value(2, 'min'), 17, 1e-6)
        self.assertNear(self.value(2, 'max'), 37, 1e-6)

    def test_29_center_to_center(self):
        self.open()
        self.on()
        self.pick([19, 20, 6], 'Part', toward=[22, 20, 6])
        self.pick([42, 14, 20], 'Part', toward=[42, 20, 20])
        self.assertEqual([p['shape'] for p in self.picks()], ['circle', 'circle'])
        self.assertNear(self.value(2, 'distance'), math.hypot(27, 14), 1e-6)
        self.assertNotIn('centre', self.panel(2)['rows'], 'the same number once, not twice')
        self.assertNear([self.value(2, k) for k in ('dx', 'dy', 'dz')], [27, 0, 14], 1e-6)
        self.frames()
        self.assertGreater(self.ev(LAYER, self.screen([15 + 27 / 2, 20, 13])), 0, 'the line runs between the centers')


class DrawingTest(Tool):
    """The marks: the 2D layer and the face overlay."""

    def setUp(self):
        super().setUp()
        self.open()

    def test_19_the_distance_line(self):
        self.on()
        self.pick([20, -15, 6], PLATE)
        self.pick([10, 0, 46], 'Arm / Bar')
        self.frames()
        r = self.mstate()['result']
        mid = self.screen([(a + b) / 2 for a, b in zip(r['from'], r['to'])])
        self.assertGreater(self.ev(LAYER, mid), 0, 'the distance line is drawn')
        self.page.click('#m-clear')
        self.frames()
        self.assertTrue(self.ev(LAYER_EMPTY), 'Reset takes every mark away')

    def test_30_one_picks_size_on_the_model(self):
        """One pick draws its main size: here an edge's length and a post's diameter. A flat face has none, and
        a second pick puts the distance in its place."""
        self.on()
        texts = '''() => { const m = viewer.measure, g = document.createElement('canvas').getContext('2d'), out = [];
          g.fillText = (t) => out.push(t); m.draw(g, 1); return out; }'''
        self.pick([0, -25, 6], PLATE, toward=[0, 0, 6])
        self.assertEqual(self.ev(texts), ['80.000 mm', '1'])
        self.page.mouse.move(640, 790)
        self.frames()
        self.assertGreater(self.ev(LAYER, self.screen([20, -25, 6])), 0)
        self.page.click('#m-clear')
        self.pick([-14.3, -5.66, 30], POST)
        self.assertEqual(self.ev(texts), ['⌀ 16.000 mm', '1'])
        self.pick([30, 0, 30], 'Arm / Hook')
        self.assertEqual(self.ev(texts), ['42.000 mm', '1', '2'])
        self.page.click('#m-clear')
        self.pick([20, -15, 6], PLATE)
        self.assertEqual(self.ev(texts), ['1'])

    def test_20_a_picked_face_is_blue(self):
        blue = lambda c: c[2] - (c[0] + c[1]) / 2
        before = self.ev('() => T.pixel([20, -15, 6])')
        self.on()
        self.pick([20, -15, 6], PLATE)
        self.page.mouse.move(640, 790)
        self.frames()
        after = self.ev('() => T.pixel([20, -15, 6])')
        self.assertGreater(blue(after), blue(before) + 20, '%s → %s' % (before, after))


# ---------------------------------------------------------------------------------------------
# Beside the comments, the Customizer and parts that change.

COUNT_BLUE = r'''async (data) => {
  const b = await createImageBitmap(await (await fetch('data:image/png;base64,' + data)).blob());
  const c = document.createElement('canvas'); c.width = b.width; c.height = b.height;
  const g = c.getContext('2d'); g.drawImage(b, 0, 0);
  const d = g.getImageData(0, 0, b.width, b.height).data;
  let n = 0;
  for (let i = 0; i < d.length; i += 4) if (Math.abs(d[i] - 26) <= 3 && Math.abs(d[i + 1] - 115) <= 3 && Math.abs(d[i + 2] - 232) <= 3) n++;
  return n;
}'''


class ChangesTest(Tool):
    """Comments, rebuilt and hidden parts, double-click, the Customizer's Esc."""
    fresh_project = True

    def setUp(self):
        super().setUp()
        self.open()

    def comment(self):
        """Opens Comment and draws a box on the picture, away from the parts."""
        self.page.click('#t-comment')
        self.page.locator('#annotate').wait_for(state='visible')
        l, t, w, h = self.ev('() => { const r = viewer.notes.svg.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }')
        self.page.click('#annotate button.tool[data-tool=box]')
        self.drag((l + 0.86 * w, t + 0.06 * h), (l + 0.94 * w, t + 0.14 * h))

    def save(self):
        before = len(self.project.notes())
        self.ev('() => { document.querySelector("#toast").hidden = true; }')   # the last save's toast would end the wait at once
        self.page.locator('#annotate button.primary').click()
        self.page.locator('#toast').wait_for(state='visible')
        files = self.project.notes()
        self.assertEqual(len(files), before + 1)
        return files[-1]

    def blue_in(self, f):
        import base64
        return self.ev(COUNT_BLUE, base64.b64encode(f.with_suffix('.png').read_bytes()).decode())

    def test_21_a_note_keeps_the_picks(self):
        self.on()
        self.pick([20, -15, 6], PLATE)
        self.pick([10, 0, 46], 'Arm / Bar')
        self.page.mouse.move(640, 790)
        self.comment()
        f = self.save()
        note = json.loads(f.read_text())
        self.assertEqual(len(note['measure']['picks']), 2)
        self.assertNear(note['measure']['result']['distance'], 40, 1e-6)
        self.assertGreaterEqual(self.blue_in(f), 20, "the picture has the tags' blue")
        self.page.click('#t-measure')
        self.assertFalse(self.ev('() => viewer.measure.on'))
        self.comment()
        f = self.save()
        self.assertNotIn('measure', json.loads(f.read_text()))
        self.assertEqual(self.blue_in(f), 0, 'with Measure off the picture has no marks')

    def test_22_paused_while_commenting(self):
        pg = self.page
        self.on()
        self.pick([20, -15, 6], PLATE)
        self.pick([10, 0, 46], 'Arm / Bar')
        picks = self.picks()
        pg.click('#t-comment')
        pg.locator('#annotate').wait_for(state='visible')
        self.assertTrue(pg.is_disabled('#t-measure'))
        self.assertEqual(pg.get_attribute('#t-measure', 'title'), 'Save or discard your comment to measure')
        pg.keyboard.press('d')
        self.assertTrue(self.ev('() => viewer.measure.on'))
        x, y = self.screen([0, 15, 6])
        self.ev('''([x, y]) => { const r = viewer.view.canvas.getBoundingClientRect(); viewer.measure.pickAt(x - r.left, y - r.top); }''', [x, y])
        self.assertEqual(self.picks(), picks)
        self.assertIsNone(self.mstate()['hover'])
        pg.keyboard.press('Escape')
        pg.locator('#annotate').wait_for(state='hidden')
        self.assertTrue(self.ev('() => viewer.measure.on'))
        self.assertEqual(self.picks(), picks)
        self.assertTrue(pg.get_attribute('#t-measure', 'title').endswith('(D)'))
        self.assertFalse(pg.is_disabled('#t-measure'))

    def test_23_a_changed_part_drops_the_picks(self):
        self.on()
        self.pick([20, -15, 6], PLATE)
        self.pick([40, -25, 6], PLATE, toward=[0, 0, 6])
        self.project.touch('stl/plate.stl', (self.project.dir / 'stl' / 'plate.stl').read_bytes())
        self.until('() => viewer.measure.state().picks.length === 0', timeout=20000)
        self.assertIsNone(self.panel(0))
        self.assertIsNone(self.panel(1))
        self.assertEqual(self.page.inner_text('#m-note'), 'The part changed. Pick again.')
        self.until('() => T.leaf(%s).obj' % json.dumps(PLATE))
        self.assertFalse(self.page.is_visible('#m-clear'), 'nothing to reset: ↺ shows only with a pick')
        self.pick([20, -15, 6], PLATE)
        self.row(PLATE).locator('.eye').click()
        self.page.mouse.move(640, 790)
        self.until('() => viewer.measure.state().picks.length === 0')
        self.assertEqual(self.page.inner_text('#m-note'), 'The part changed. Pick again.')

    def test_24_double_click_and_hidden_parts(self):
        pg = self.page
        self.on()
        spot = self.screen([20, -15, 6])
        before = self.ev('() => T.state()')
        pg.mouse.dblclick(*spot)
        pg.wait_for_timeout(500)
        self.assertEqual(self.ev('() => T.state()'), before, 'no fit while measuring')
        pg.click('#t-measure')
        pg.mouse.dblclick(*spot)
        self.wait_look()
        self.assertNotEqual(self.ev('() => T.state()'), before, 'double-click fits again')
        self.ev('() => viewer.view.fit(false)')
        self.on()
        self.pick([-10, 0, 46], 'Arm / Bar')
        self.assertNear(self.value(0, 'area'), 500, 1e-6)
        spot = self.screen([-10, 0, 46])
        self.page.click('#m-clear')
        self.row(BAR).locator('.eye').click()
        pg.mouse.move(640, 790)
        self.click(spot, POST)
        self.assertNear(self.value(0, 'radius'), 8, 1e-6)

    def test_25_off_and_on_and_the_customizers_esc(self):
        pg = self.page
        self.on()
        self.pick([20, -15, 6], PLATE)
        pg.click('#t-measure')
        self.on()
        self.assertEqual(self.picks(), [], 'off and on again starts empty')
        self.pick([20, -15, 6], PLATE)
        def rendering(route):
            s = route.fetch().json()
            s.update({'state': 'rendering'})
            route.fulfill(status=200, content_type='application/json', body=json.dumps(s))
        pg.route('**/customize.json*', rendering)
        self.until('() => viewer.custom.status?.state === "rendering"')
        pg.mouse.move(640, 790)
        pg.keyboard.press('Escape')
        self.assertEqual(len(self.picks()), 1, "Esc stops the render, it doesn't clear the picks")
        pg.unroute('**/customize.json*')


if __name__ == '__main__':
    unittest.main()
