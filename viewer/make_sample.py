# Makes the viewer's sample: a plate, a post and an arm of two bars, as ASCII STLs in mm.
# Run: python3 make_sample.py sample
# step_assembly() writes a STEP assembly of colored boxes, like a circuit board's export; the tests use it.
import json, math, sys
from pathlib import Path

def write(path, tris):
    # ASCII, so the sample is readable text in the repository; the viewer reads ASCII and binary STLs.
    out = ['solid cad-apprentice-viewer-sample']
    for a, b, c in tris:
        u = [b[i] - a[i] for i in range(3)]; v = [c[i] - a[i] for i in range(3)]
        n = [u[1]*v[2]-u[2]*v[1], u[2]*v[0]-u[0]*v[2], u[0]*v[1]-u[1]*v[0]]
        l = math.sqrt(sum(x*x for x in n)) or 1
        out.append('  facet normal %r %r %r' % tuple(x/l for x in n))
        out.append('    outer loop')
        out += ['      vertex %r %r %r' % tuple(p) for p in (a, b, c)]
        out += ['    endloop', '  endfacet']
    out.append('endsolid cad-apprentice-viewer-sample')
    Path(path).write_bytes(('\n'.join(out) + '\n').encode('ascii'))

def box(x0, y0, z0, x1, y1, z1):
    p = lambda i: (x1 if i & 1 else x0, y1 if i & 2 else y0, z1 if i & 4 else z0)
    quads = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    return [t for q in quads for t in ((p(q[0]), p(q[1]), p(q[2])), (p(q[0]), p(q[2]), p(q[3])))]

def cylinder(cx, cy, z0, z1, r, n=64):
    ring = [(cx + r*math.cos(2*math.pi*i/n), cy + r*math.sin(2*math.pi*i/n)) for i in range(n)]
    tris = []
    for i in range(n):
        (ax, ay), (bx, by) = ring[i], ring[(i+1) % n]
        tris += [((ax, ay, z0), (bx, by, z0), (bx, by, z1)), ((ax, ay, z0), (bx, by, z1), (ax, ay, z1)),
                 ((cx, cy, z0), (bx, by, z0), (ax, ay, z0)), ((cx, cy, z1), (ax, ay, z1), (bx, by, z1))]
    return tris


# A STEP file (AP214) of an assembly of boxes, written by hand: each product is one or more boxes,
# each in its own color, or an assembly of its own, and the top assembly places named copies of them.
def step_assembly(name, products, placed, program='make_sample.py'):
    """products: {product name: [(x0, y0, z0, x1, y1, z1, (r, g, b)), ...] for a part,
                  or {'placed': [...]} for a sub-assembly, listed after the products it places}
    placed: [(instance name, product name, (dx, dy, dz)), ...] in the assembly.
    program: the program the header says wrote the file."""
    lines, n = [], [0]

    def add(text):
        n[0] += 1
        lines.append('#%d=%s;' % (n[0], text))
        return '#%d' % n[0]

    num = lambda v: ('%.6f' % v).rstrip('0')
    pt = lambda p: add("CARTESIAN_POINT('',(%s))" % ','.join(num(v) for v in p))
    dr = lambda d: add("DIRECTION('',(%s))" % ','.join(num(v) for v in d))
    ax = lambda p=(0, 0, 0), z=(0, 0, 1), x=(1, 0, 0): add("AXIS2_PLACEMENT_3D('',%s,%s,%s)" % (pt(p), dr(z), dr(x)))

    app = add("APPLICATION_CONTEXT('automotive design')")
    add("APPLICATION_PROTOCOL_DEFINITION('international standard','automotive_design',2000,%s)" % app)
    pctx = add("PRODUCT_CONTEXT('',%s,'mechanical')" % app)
    dctx = add("PRODUCT_DEFINITION_CONTEXT('part definition',%s,'design')" % app)
    mm = add('(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT(.MILLI.,.METRE.))')
    rad = add('(NAMED_UNIT(*)PLANE_ANGLE_UNIT()SI_UNIT($,.RADIAN.))')
    sr = add('(NAMED_UNIT(*)SI_UNIT($,.STERADIAN.)SOLID_ANGLE_UNIT())')
    unc = add("UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(1.E-07),%s,'distance_accuracy_value','confusion accuracy')" % mm)
    ctx = add("(GEOMETRIC_REPRESENTATION_CONTEXT(3)GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT((%s))"
              "GLOBAL_UNIT_ASSIGNED_CONTEXT((%s,%s,%s))REPRESENTATION_CONTEXT('',''))" % (unc, mm, rad, sr))
    styled = []

    def product(pname):
        p = add("PRODUCT('%s','%s','',(%s))" % (pname, pname, pctx))
        f = add("PRODUCT_DEFINITION_FORMATION('','',%s)" % p)
        return add("PRODUCT_DEFINITION('design','',%s,%s)" % (f, dctx))

    def box(x0, y0, z0, x1, y1, z1, rgb):
        c = [(x1 if i & 1 else x0, y1 if i & 2 else y0, z1 if i & 4 else z0) for i in range(8)]
        v = [add("VERTEX_POINT('',%s)" % pt(p)) for p in c]
        edges = {}
        def edge(a, b):                      # one EDGE_CURVE per pair, used both ways
            if (b, a) in edges:
                return add("ORIENTED_EDGE('',*,*,%s,.F.)" % edges[(b, a)])
            d = [c[b][i] - c[a][i] for i in range(3)]
            L = sum(x * x for x in d) ** 0.5
            line = add("LINE('',%s,%s)" % (pt(c[a]), add("VECTOR('',%s,%s)" % (dr([x / L for x in d]), num(L)))))
            edges[(a, b)] = add("EDGE_CURVE('',%s,%s,%s,.T.)" % (v[a], v[b], line))
            return add("ORIENTED_EDGE('',*,*,%s,.T.)" % edges[(a, b)])
        # Each face counter-clockwise seen from outside, with its outward normal.
        quads = [((0, 2, 3, 1), (0, 0, -1)), ((4, 5, 7, 6), (0, 0, 1)), ((0, 1, 5, 4), (0, -1, 0)),
                 ((2, 6, 7, 3), (0, 1, 0)), ((0, 4, 6, 2), (-1, 0, 0)), ((1, 3, 7, 5), (1, 0, 0))]
        faces = []
        for q, nrm in quads:
            loop = add("EDGE_LOOP('',(%s))" % ','.join(edge(q[i], q[(i + 1) % 4]) for i in range(4)))
            bound = add("FACE_OUTER_BOUND('',%s,.T.)" % loop)
            ref = [c[q[1]][i] - c[q[0]][i] for i in range(3)]
            L = sum(x * x for x in ref) ** 0.5
            plane = add("PLANE('',%s)" % ax(c[q[0]], nrm, [x / L for x in ref]))
            faces.append(add("ADVANCED_FACE('',(%s),%s,.T.)" % (bound, plane)))
        shell = add("CLOSED_SHELL('',(%s))" % ','.join(faces))
        brep = add("MANIFOLD_SOLID_BREP('',%s)" % shell)
        col = add("COLOUR_RGB('',%s)" % ','.join(num(x) for x in rgb))
        fill = add("FILL_AREA_STYLE('',(%s))" % add("FILL_AREA_STYLE_COLOUR('',%s)" % col))
        side = add("SURFACE_SIDE_STYLE('',(%s))" % add("SURFACE_STYLE_FILL_AREA(%s)" % fill))
        psa = add("PRESENTATION_STYLE_ASSIGNMENT((%s))" % add("SURFACE_STYLE_USAGE(.BOTH.,%s)" % side))
        styled.append(add("STYLED_ITEM('color',(%s),%s)" % (psa, brep)))
        return brep

    reps, uses = {}, [0]

    def assembly(pname, placed):
        pd = product(pname)
        origin = ax()
        spots = [ax(off) for _, _, off in placed]
        rep = add("SHAPE_REPRESENTATION('',(%s),%s)" % (','.join([origin] + spots), ctx))
        add("SHAPE_DEFINITION_REPRESENTATION(%s,%s)" % (add("PRODUCT_DEFINITION_SHAPE('','',%s)" % pd), rep))
        for (iname, child, _), spot in zip(placed, spots):
            cpd, crep, corigin = reps[child]
            uses[0] += 1
            nauo = add("NEXT_ASSEMBLY_USAGE_OCCURRENCE('%d','%s','',%s,%s,$)" % (uses[0], iname, pd, cpd))
            t = add("ITEM_DEFINED_TRANSFORMATION('','',%s,%s)" % (corigin, spot))
            rel = add("(REPRESENTATION_RELATIONSHIP('','',%s,%s)REPRESENTATION_RELATIONSHIP_WITH_TRANSFORMATION(%s)"
                      "SHAPE_REPRESENTATION_RELATIONSHIP())" % (crep, rep, t))
            add("CONTEXT_DEPENDENT_SHAPE_REPRESENTATION(%s,%s)" % (rel, add("PRODUCT_DEFINITION_SHAPE('','',%s)" % nauo)))
        reps[pname] = (pd, rep, origin)

    for pname, boxes in products.items():
        if isinstance(boxes, dict):
            assembly(pname, boxes['placed'])
            continue
        pd = product(pname)
        origin = ax()
        rep = add("ADVANCED_BREP_SHAPE_REPRESENTATION('',(%s),%s)" % (','.join([origin] + [box(*b) for b in boxes]), ctx))
        add("SHAPE_DEFINITION_REPRESENTATION(%s,%s)" % (add("PRODUCT_DEFINITION_SHAPE('','',%s)" % pd), rep))
        reps[pname] = (pd, rep, origin)
    assembly(name, placed)
    add("MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION('',(%s),%s)" % (','.join(styled), ctx))
    return '\n'.join(["ISO-10303-21;", "HEADER;", "FILE_DESCRIPTION(('%s'),'2;1');" % name,
                      "FILE_NAME('%s.step','2026-01-01T00:00:00',(''),(''),'%s','','');" % (name, program),
                      "FILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'));", "ENDSEC;", "DATA;",
                      *lines, "ENDSEC;", "END-ISO-10303-21;", ""])

def sample_board():
    """A small circuit board as a STEP file: a green board, a chip, three resistors and an LED, with refs."""
    GREEN, BLACK, TIN, WHITE = (0.1, 0.4, 0.2), (0.1, 0.1, 0.1), (0.8, 0.8, 0.8), (0.95, 0.95, 0.9)
    res = [(-0.8, -0.4, 0, -0.5, 0.4, 0.45, TIN), (-0.5, -0.4, 0, 0.5, 0.4, 0.45, BLACK), (0.5, -0.4, 0, 0.8, 0.4, 0.45, TIN)]
    products = {
        'PCB': [(0, 0, -1.6, 40, 30, 0, GREEN)],
        'R_0603': res,
        'SOIC-8': [(-2.45, -1.95, 0.1, 2.45, 1.95, 1.5, BLACK)] + [(x - 0.2, y, 0, x + 0.2, y + s * 1.05, 0.3, TIN) for x in (-1.905, -0.635, 0.635, 1.905) for y, s in ((-1.95, -1), (1.95, 1))],
        'LED_5050': [(-2.5, -2.5, 0, 2.5, 2.5, 1.6, WHITE)],
    }
    placed = [('PCB', 'PCB', (0, 0, 0)), ('U1', 'SOIC-8', (12, 15, 0)), ('R1', 'R_0603', (24, 10, 0)), ('R2', 'R_0603', (24, 15, 0)),
              ('R3', 'R_0603', (24, 20, 0)), ('D1', 'LED_5050', (32, 15, 0))]
    return step_assembly('sample board', products, placed)

def sample_module_board(cad_names=False):
    """A board as a board program writes it: parts named like R10 and U1, one footprint a module with
    parts of its own, refs that sort wrong as text (R10 before R2), a placement with a label for a
    name, and a footprint with nothing in it."""
    GREEN, BLACK, TIN, WHITE = (0.1, 0.4, 0.2), (0.1, 0.1, 0.1), (0.8, 0.8, 0.8), (0.95, 0.95, 0.9)
    products = {
        'PCB': [(0, 0, -1.6, 40, 30, 0, GREEN)],
        'R_0603': [(-0.8, -0.4, 0, 0.8, 0.4, 0.45, BLACK)],
        'Chip': [(-3, -3, 0, 3, 3, 1, BLACK)],
        'Shield': [(-4, -4, 1, 4, 4, 2, TIN)],
        'ESP32_module': {'placed': [('Chip', 'Chip', (0, 0, 0)), ('Shield', 'Shield', (0, 0, 0))]},
        'Logo': [(-1, -1, 0, 1, 1, 0.1, WHITE)],
        'TestPoint': [],
    }
    placed = [('PCB', 'PCB', (0, 0, 0)), ('R10', 'R_0603', (24, 10, 0)), ('R2', 'R_0603', (24, 20, 0)),
              ('U1', 'ESP32_module', (10, 15, 0)), ('=>[0:1:1:7]', 'Logo', (32, 25, 0)), ('TP1', 'TestPoint', (5, 5, 0))]
    if cad_names:                    # the same board, its copies named as a CAD program names them
        placed = [(r if r.startswith('=>') else r + ':1', p, at) for r, p, at in placed]
    return step_assembly('module board', products, placed)

def sample_machine():
    """An assembly as a CAD program exports it: sub-assemblies, a part placed twice under the names
    the program gave each copy, and the parts in the order they were made, not by name."""
    STEEL, BLUE, RED = (0.7, 0.7, 0.72), (0.2, 0.3, 0.7), (0.7, 0.2, 0.2)
    products = {
        'Frame': [(0, 0, 0, 60, 30, 4, STEEL)],
        'Wheel': [(-5, -2, -5, 5, 2, 5, BLUE)],
        'Bolt': [(-1, -1, 0, 1, 1, 6, STEEL)],
        'Axle': {'placed': [('Wheel:1', 'Wheel', (0, -8, 0)), ('Wheel:2', 'Wheel', (0, 38, 0))]},
        'Cab': [(0, 0, 0, 20, 30, 15, RED)],
    }
    placed = [('Frame:1', 'Frame', (0, 0, 0)), ('Front axle:1', 'Axle', (10, 0, 0)), ('Rear axle:1', 'Axle', (50, 0, 0)),
              ('Cab:1', 'Cab', (35, 0, 4)), ('Bolt:1', 'Bolt', (5, 5, 4)), ('Bolt:2', 'Bolt', (5, 25, 4))]
    return step_assembly('Machine', products, placed)


if __name__ == '__main__':
    out = Path(sys.argv[1]); (out / 'stl' / 'arm').mkdir(parents=True, exist_ok=True)
    write(out / 'stl' / 'plate.stl', box(-40, -25, 0, 40, 25, 6))
    write(out / 'stl' / 'post.stl', cylinder(-20, 0, 6, 50, 8))
    write(out / 'stl' / 'arm' / 'bar.stl', box(-20, -5, 38, 30, 5, 46))
    write(out / 'stl' / 'arm' / 'hook.stl', box(24, -5, 22, 30, 5, 38))
    (out / 'view.json').write_bytes((json.dumps({
        'title': 'Sample: a plate with a post and an arm',
        'parts': [
            {'name': 'Plate 80 × 50 × 6', 'stl': 'stl/plate.stl', 'color': '#b9bec4'},
            {'name': 'Post Ø16', 'stl': 'stl/post.stl', 'color': '#6f8fb3'},
            {'name': 'Arm', 'children': [
                {'name': 'Bar', 'stl': 'stl/arm/bar.stl', 'color': '#d9a441'},
                {'name': 'Hook', 'stl': 'stl/arm/hook.stl', 'color': '#7fa66a'}]}],
        'params': {'post_height': 44, 'arm_length': 50}}, indent=1) + '\n').encode('utf-8'))
