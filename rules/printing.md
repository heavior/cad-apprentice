# Rules: Design for 3D printing

How to shape a part so it prints well: the edges on the build plate, overhangs and supports, the
print problems the agent fixes on its own, strength, fits, joining parts, small details, large threads and hinges. Read
this file only when the part will be 3D printed (rule DESIGN-18). Every rule in [design.md](design.md) still holds. Getting a finished design into a slicer
project is a separate step: [3dprinting/rules.md](../3dprinting/rules.md), for the slicer. Each
rule's ID is PRINT and a number. The index, the rules that win and the map of rule IDs are in
[rules.md](../rules.md).

## Edges

- PRINT-1. **Print-ready edges.** An edge that sits on the build plate gets a 45° chamfer, not a
  round. A round there starts as a flat overhang. Put the chamfer in the timeline before the fillets.
  Rounds on vertical edges print fine.
  - This is good practice, not a rule. After the chamfer, round its upper edge, where it meets the
    wall, with a small fillet so the edge feels soft. Leave the edge on the plate side sharp: a round
    there is the flat overhang the chamfer was for. Pick the edges by the chamfer feature's own faces
    (`feature.faces`) and the wall faces they meet, not by position. Where the chamfer chain stops at
    another feature, leave the end edges out, or the fillet fails at the chain's ends.

## Overhangs and supports

- PRINT-2. **Look for overhangs and places that need support on every design round,** not only when
  the STL is exported:
  - Pick the build-plate face first (rules DESIGN-19, PRINT-1), then check every face that points
    down in that orientation.
  - Flag each spot that would need support: a flat ceiling, a ledge or hook sticking out, an overhang
    steeper than about 45° from vertical, a bridge longer than about 10 mm (under 5 mm rarely
    sags), a hole lying on its side, a round bottom edge.
  - A hole that must be exact (a shaft, a bearing, a pin) prints roundest with its axis vertical.
    One that has to lie on its side gets the teardrop or diamond top below.
  - **Reduce supports by redesign, then by orientation.** Common fixes: a 45° chamfer under a ledge
    instead of a flat underside, a teardrop or diamond top on a sideways hole, splitting the part
    into pieces that each print flat, a sacrificial layer over a counterbore, a shorter bridge.
  - Say which spots are left that still need support and why, so the person can decide. Don't change
    the part's shape or function without their OK; offer the fix with what it changes.
- PRINT-3. **A round peg printed lying on its side droops on the bed side.** Give it a flat cut there,
  at a shallow angle, and a base a little narrower than its top. A cut of about 10° and an inset of
  0.2 mm worked; 45° took too much off.

## Fixes

- PRINT-4. **Fix a print problem yourself when the fix changes nothing the person picked.** At the
  default sizes, a wall thinner than one printed line where nothing asks for thin (rule DESIGN-5), a
  hole too small to print round, or an overhang a chamfer removes (rule PRINT-2): fix it, then say
  what changed in the status line. "Picked" means anything in the spec, a size the person gave, the
  looks they approved and the logged decisions (rule BASIC-9). Bring the person only a real trade-off,
  a fix that costs something they care about. This never covers a fit: a clearance is never guessed
  (rule DESIGN-13). At the ends of a range, a thin wall stays a warning (rule DESIGN-5), and a range that
  fails is narrowed or the design fixed (rule TEST-4).

## Strength

- PRINT-5. **Lay the part so its layers run along the load.** A print is weakest between its layers:
  in one test a PLA bar printed lying flat held 63 MPa, the same bar standing up 31 MPa. So when
  picking the build-plate face (rule DESIGN-19), also ask where the part gets pulled, bent or
  clamped, and lay it so those forces run along the layers, not across them. A hook, clip or arm
  lies flat; a pin or axle lies on its side. When the face that saves supports (rule PRINT-2) and
  the face for strength differ, show both and let the person pick. A part loaded two ways can be
  split into pieces that each print their strong way.
- PRINT-6. **A part that carries load gets thick walls, not pockets.** A print's strength is in its
  walls; inside them is sparse infill. A wall that carries load gets at least about 1.2 mm, three
  printed lines on a 0.4 mm nozzle (1.35 mm). Don't pocket or hollow it to save plastic: the walls
  around a pocket can cost more than the infill they replace (one test: the pocketed box came out
  heavier). Like rule DESIGN-5, a thinner wall is a warning, not a block.

## Fits

- PRINT-7. **Make fits that forgive the printer.** Printed sizes change with the printer, nozzle,
  filament and even its color, and holes come out small (often 0.2–0.5 mm). Where one part takes
  another, prefer a shape that gives a little over one that needs an exact size:
  - A press fit goes in a hex or square hole, or on crush ribs (used once) or grip fins (can come
    apart again), not a plain round hole.
  - A slot beside a bore lets it spread; a thin wall lets it flex.
  - The leading edge of a peg, tab, lid or hole gets a chamfer, so the parts find their way in.
  These change the shape, so offer them first (rule PRINT-2's last point). The fit's size is still
  never guessed (rule DESIGN-13). Offer a fit gauge (rule TEST-3, the person decides): a small
  print of the joint's own drawing (rule DESIGN-17) at several clearances, printed in the real
  filament and lying the way the part will. Guides put working clearances between about 0.1 and
  0.6 mm, so the gauge's coarse row covers that range; the gauge picks the value, not the guides.
  When the person skips the gauge, the model keeps the spec size and the README marks the fit "not
  verified". Every clearance says whether
  it is per side or on the diameter: the guides mix the two.

## Joining parts

How often the part comes apart (rule DESIGN-25) picks the joint. Every hole size below is a starting
range for the fit gauge (rule PRINT-7), never the value itself.

- PRINT-8. **Pick the joint by how often it comes apart.**
  - Never: glue (rule PRINT-15), or a split with a keyed joint (rule PRINT-14).
  - A few times: a screw straight into the plastic (rule PRINT-9) or into a nut in a pocket (rule
    PRINT-11). In tests an M3 straight into PETG took as hard a pull as an insert before it came
    out (118 kg against 119 kg), but it spun loose when turned about a third as hard (1 Nm against
    about 3 Nm).
  - Often: a heat-set insert (rule PRINT-10).
  - By hand, no tools: a snap (rule PRINT-13), magnets (rule PRINT-16) or a large thread (rule
    PRINT-18).
  - Never, but it turns: a hinge on a filament pin (rule PRINT-19).
  - Printed threads only in big sizes (M6 and up); smaller ones strip or split. From 20 mm across,
    rule PRINT-18 takes over.
  - A screw hole runs with its axis vertical when it can, so the layers wrap around it. A hole along
    the layers can split them apart, comes out small at the top, and needs the teardrop or peaked
    top from rule PRINT-2.
  - A screw's clearance hole starts from the standard size (ISO 273 "normal": 3.4 mm for M3, 4.5 mm
    for M4), checked in the gauge. A counterbore that faces the build plate gets the sacrificial
    layers from rule PRINT-2.
- PRINT-9. **A screw straight into the plastic.** Use a screw made for plastic (a thread-forming
  screw for plastics), not a wood or sheet-metal screw, which cuts the outer walls apart.
  - The pilot hole is smaller than the screw. Makers' tables for molded plastic give about 0.8 × the
    screw's diameter; printed holes come out small, so print guides go larger. For M3 the gauge
    covers about 2.4–3.0 mm; a hole in a side wall sits at the low end, one with its axis vertical at
    the high end. Brittle plastic gets a larger hole.
  - The thread grips about 2 × the screw's diameter deep, and the hole runs deeper than the screw's
    tip.
  - The boss around it is at least 2 × the screw's diameter across; one guide for printed parts asks
    3 ×. Ribs tie a tall boss to the nearest wall.
  - A small chamfer or counterbore at the mouth keeps the boss from cracking and guides the screw in.
  - Say in the README that it holds a few times only, and that more walls around the hole in the
    slicer make it stronger.
- PRINT-10. **A heat-set insert.** Take the hole size from the insert maker's table, then check it in
  the gauge: printed holes come out small, so one M3 insert sat best in a hole drawn 4.2 mm for a
  4.0 mm spec.
  - The hole is a straight bore (no taper, unless the insert is tapered), blind, and about 1 mm
    deeper than the insert, so the screw can't push the insert out the bottom. No chamfer at its
    mouth: rule PRINT-7's lead-in chamfer doesn't apply here.
  - At least about 1.6–2 mm of wall around the insert; an insert maker asks for a boss 2–3 × the
    insert's outside diameter across.
  - Put the insert in the far part, the one the screw pulls toward, so pulling presses the insert
    deeper, not out. The screw's hole in the near part is smaller than the insert's face.
- PRINT-11. **A nut in a pocket.** Draw the pocket from the nut's size, across the flats and its
  height, and check it in the gauge (guides start about 0.2 mm over). Put the pocket on the far
  side, so pulling presses the nut into the plastic: there it held about twice as much as a nut
  slid in from the side (166 kg against 86 kg in one test). A slot from the side runs to the nearest edge. Say how the nut
  stays in while the part goes together: a snug pocket, a drop of glue, or sealed in by a print
  pause.
- PRINT-12. **Alignment pins.** A printed pin lies on its side, never standing up, with a flat along
  it (a D or a square) so it prints flat and can't turn; a fin in a slot is a stronger option. A
  bought steel pin, or a piece of 1.75 mm filament glued in (the gauge from about 1.9 mm), works
  when the pin must be thin; under about 2 mm a printed pin breaks (rule PRINT-17). A hinge's pin
  is rule PRINT-19. The pin's tip
  and the hole's mouth get a chamfer (one guide uses the first 1–2 mm). A hole for a pin that must be exact runs with its axis vertical
  (rule PRINT-2).
- PRINT-13. **A snap fit bends along the layers.** Print the snap arm lying flat, never standing up.
  Give it room to bend (a long, thin arm with nothing solid behind the hook), a round at its root at
  least half the arm's thickness, a taper toward the tip, a width of at least about 5 mm, and a way
  to let go (a tab a finger can push). PLA is brittle for a snap used often; say so when the
  filament is PLA. The gap at the hook is a fit (rule PRINT-7).
- PRINT-14. **Split a part with a keyed joint.** Split a part when that saves supports or puts a
  flat face on the build plate, even when it would fit whole; then a failed print costs one piece.
  Each cut face goes down on the plate. The pieces meet in a keyed joint (pins, a tongue and groove,
  a dovetail), never a flat cut that can slide, and the key is off-center so it goes together only
  one way (rule DESIGN-22). Give a glued joint more glue area (a lap, a deep socket, a tongue).
- PRINT-15. **Glue by plastic, and leave room for it.** Name the glue in the README:
  - Thin superglue (CA) for a close fit in PLA, PETG, ABS or ASA; it is weak to peeling and twisting.
  - Epoxy for gaps of about 0.5 mm and up.
  - Acetone welds ABS and ASA only; nothing a hobbyist has dissolves PETG; model cement doesn't
    hold PLA or PETG.
  - Glued faces are flat, scuffed and clamped. A joint drawn at zero gap traps the glue: leave a
    chamfer or a small channel where it can go.
- PRINT-16. **Magnets.** Draw the pocket from the measured magnet, not its listed size, and check it
  in the gauge (guides start 0.1–0.2 mm over on the diameter for a pressed-in magnet, 0.3 mm for one
  sealed in and glued). A magnet sealed inside needs a print
  pause before the layer that closes the pocket: make the pocket's depth a whole number of layers,
  and nothing may stick up above the top, or the nozzle knocks it out. Name the pause layer in the
  README. An open pocket gets a chamfer at its rim. Where two magnets must attract, mark the side
  that faces out.

## Small details

- PRINT-17. **Make text and small details big enough to print.** Raised or cut letters get strokes
  at least about 1 mm wide and at least about 0.5 mm of height or depth, in a bold plain font. Put
  text on a top face or a side wall, not on the face on the build plate. A pin or post thinner than
  about 2 mm breaks easily: make it thicker or use a bought pin. Like rule DESIGN-5, a smaller
  detail is a warning, not a block.

## Large printed threads

- PRINT-18. **A large printed thread** (20 mm across and up) holds parts that turn together: a lid
  or cap, two halves of a tube or body, a collar, a knob on a big bolt, a base on a column. Under
  20 mm, rule PRINT-8. Words used here: the pitch is the distance from one ridge to the next; the
  flanks are the two sloped sides of a ridge, and the thread angle is the angle between them; the
  root is the bottom of the groove; a thread with two starts has two ridges wound side by side.
  - **Flanks at least 45° from the build plate.** With the axis vertical, each flank rises from the
    plate at half the thread angle (worked out, not tested by a source). A standard 60° thread
    has 30° flanks and a 30° trapezoid thread 15°, so both overhang on the underside (rule
    PRINT-2). A 90° thread has 45° flanks. Sources disagree: two guides and a printable thread set recommend
    trapezoid threads (ACME is one kind) and report them working, so use one after a test print.
    Round the root a little; a sharp corner there starts cracks.
  - **Coarse pitch, few turns.** Start from the bottle and jar standards. Bottle necks have 8 ridges
    per inch (3.18 mm pitch) from 18 to 24 mm across, 6 per inch (4.23 mm) from 28 to 77 mm, and 5
    per inch (5.08 mm) from 83 to 120 mm; the thread is about 0.9–1.5 mm deep. Mason jars are
    coarser: 4 per inch (6.35 mm) at 70 and 86 mm, 5 per inch at 89 mm, 1.8 mm deep. A lid needs
    1–2 turns: the "400" bottle finish is one turn, "410" one and a half, "415" two, a mason jar
    about one (370°). More turns only add twisting. For a quick turn, give it two or three starts,
    as some bottle necks have. Layers are a small part of the pitch (one guide says 1/6–1/8).
  - **Blunt starts and chamfers.** End each thread square, not in a thin tail that breaks off, and
    give both parts a 45° chamfer of about 1 mm where they meet.
  - **Clearance from a gauge, never guessed** (rules DESIGN-13, PRINT-7, TEST-3). Sources range
    widely: guides say 0.1–0.2 mm per side, a printable thread set offers up to 0.8 mm, one maker
    used 1.3 mm on the diameter, and many don't say per side or on the diameter. No source tested
    how the gap should grow with size. So print a gauge at the real diameter: a short neck stub and
    cap rings one or two turns tall, first at PRINT-7's coarse gaps, then a fine row around the
    best one, lying the way the parts will print.
  - **Lay it for fit or for load.** For fit, the axis is vertical: the body upright, the lid upside
    down on its top. The first layers spread a little on the plate ("elephant's foot"), so the
    thread starts above a chamfer there, not on the plate itself. A vertical-axis thread is weakest
    between its layers: in one test all ten vertical printed screws broke along the layers, and one
    printed lying down took about twice the twist of the best of them. A thread that carries real
    load lies on its side, with one side cut flat (about a quarter of the diameter) or a teardrop
    top (rule PRINT-2), and gets at least 3 walls and dense infill. Sources disagree here too: one
    guide says to print threads upright, and a study of printed nuts found a 45° tilt strongest.
    When the load matters, test the part.
  - **A buttress thread for a load from one side.** One face is square and takes the load; the
    other slopes at 45°. It prints only with the square face on top as printed. On a body printed
    upright, that face carries a part pushed down onto the thread: a collar, a weight on a column.
    A lid pulled down onto a rim, or pressure inside, loads the other face on both parts (the lid
    prints upside down), so a buttress thread doesn't help a lid.
  - **Walls.** At least 3 walls (printed lines around the outside; about 1.35 mm with a 0.4 mm
    nozzle) behind the thread's root; guides ask 1.6–2.0 mm. Grip ridges go on the outside, on top
    of that wall.
  - **A thread from a filament printer never seals.** Such prints leak along their layers (resin
    prints can be watertight). Seal on a flat face with an O-ring or a bought gasket, and let the
    lid stop on that face, not at the end of the thread. A face seal squeezes an O-ring 20–30% of
    its thickness; an O-ring is never stretched more than 0–5%. Printed faces are rough, so pick a
    soft O-ring or gasket and a seal face that lies flat in the layers.
  - **Not tested by any source we found:** where the parts stop when tight, a lock against shaking
    loose, and where the slicer's seam falls. When the design needs one of these, offer a test print
    (rule TEST-3) and mark it "not verified" in the README.

## Hinges

- PRINT-19. **A hinge turns on a bought pin: a piece of filament or a steel rod.** A printed peg or
  a snap-in pin under about 2 mm breaks (rule PRINT-17), and a knuckle loaded across its layers
  splits along them. Before drawing a hinge, ask where it would break and how the pin goes in; the
  points below are starting values, set from a test print.
  - **The pin and its holes.** 1.75 mm filament is the usual pin. The hole is about 0.2 mm over the
    pin on the diameter (1.95 mm for 1.75 mm filament; guides give 0.1–0.4 mm by plastic), so the
    pin turns free in the moving part. In the fixed part a crush rib grips it: a ridge about 0.6 mm
    wide at the bottom of the hole that reaches about 0.15 mm into the pin, in the outer half of
    that part's length only, so the pin pushes in firm and stays put. A hole that lies along the
    layers is a teardrop with its 45° point up as that part prints (rule PRINT-2); two parts that
    print in different poses each get their own point.
  - **Knuckles wide along the pin, and loaded along their layers.** Lay each part so the hinge's
    load runs along its layers (rule PRINT-5): a knuckle or bracket standing on a thin web peels
    apart. Give the bracket a web that leans with the load, a 45° gusset and a short foot, so it
    prints with no support. Make the knuckles wide along the pin: on one design 2.4 mm looked
    weak to the person and 7 mm held. Leave at least about 2.5 mm of ring wall round the hole.
  - **Room to move and to put it together.** Leave a gap between the knuckles (about 0.4 mm; try
    0.2–0.8). The pin is as long as the knuckles it passes plus their gaps, plus about 1 mm. Leave
    room to slide the pin in from its end: at least its length plus 2 mm clear beside the hinge.
    Give the swing a stop that the shapes make, such as one part's round end meeting the other's
    web, and say the angle.
  - **Check it in the model and on the printer.** The design's own checks assert the pin's
    length, the room to slide it in, and the rib against the hole (rule TEST-7); the hinge test
    sweeps the whole swing for clashes (rule DESIGN-39). Offer a hinge test print cut from the real
    parts, not a separate sample, so its hinge is the full print's (rule TEST-2). Its README steps
    say how to cut and push in the pins, what to check (sits flat when shut, swings to its stop with
    no rubbing, the pins stay put), and which setting to change for each fault: the pin hard to push
    in or falling out, the rib; the pin binding, the hole's room; the knuckles rubbing, the gap.
  - A hinge printed in place (pin and barrel in one print) suits a small, light part; its gap
    comes from the gauge (rule PRINT-7), and guides start at 0.2–0.3 mm.
