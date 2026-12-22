# Rules: Design

Every design, in any CAD tool: names, parameters, the favorites people tune, details, edges,
fits, and parts that go together. Where a rule says how to do it in Fusion, the Fusion-only
rules are in [fusion/rules.md](../fusion/rules.md), and the OpenSCAD way is in
[openscad/rules.md](../openscad/rules.md), How the shared rules read in OpenSCAD. Design for 3D printing is in
[printing.md](printing.md), read only when the part will be printed (rule DESIGN-18). The index, the
rules that win and the map of rule IDs are in [rules.md](../rules.md).

## Names

- DESIGN-1. **Name everything.** Sketches, extrusions, fillets, bodies, components, and everything else
  in the timeline get a name a person can read, like "Mouth corner round", not "Fillet3". Rename the
  person's features only if they ask.
  Every name you make (parts, bodies, components, modules, parameters, files) says what the thing
  does, in words a person reads at a glance: "Lid band clip", not "Pink ring" or "part_b". Never
  name a part after its color or filament: colors change between prints, the job doesn't.
  A color's own name is fine where it names the color: the `colors` list, `paint("red")`, a Fusion
  appearance, and the per-color STL the kit makes from them (`lid_red.stl`: the part, then its
  color). The part's own name still says its job.

## Parameters

- DESIGN-2. **Use named parameters.** Thicknesses, dimensions, and angles are named parameters whenever
  possible, not numbers typed into a feature.
- DESIGN-3. **What people tune is a favorite, and a favorite is a plain value, never a formula.**
  The favorites are the finished model's controls: a customizer (a tool that resizes the model from
  its saved file, without running the script) shows the favorites first (the viewer's Customizer
  puts the other plain values that have a range under More), and a formula there doesn't work. So a size like
  `16 * step_h` gets its own count, `step_count = 16` (a favorite), and
  `total_height = step_count * step_h` stays a formula. Fixed standards, like a thread pitch, are not
  favorites. Use `b.param(..., favorite=True)`; a favorite with a formula stops the run before
  anything changes.
- DESIGN-4. **A detail scales with its parent; tune its share, not its size.** A curb is a share of the
  slab it sits on, a flute a share of the strut it's cut in. Then a bigger tower doesn't keep tiny
  fixed-mm details. Only the overall sizes the person picks (height, width, length, clearance) are in
  mm.
- DESIGN-5. **Watch for parts that get too thin, don't block them.** Shares times small parents can end
  up thinner than the process makes well (for a 3D print, about one printed line: about 0.45 mm on a
  0.4 mm nozzle; the log warns below 0.4 mm). That can be fine, so log it as a warning after each build and test trial, with
  the thinnest size per trial, and don't fail the run.
- DESIGN-6. **Keep a derived value off 0 with `max(1; …)`,** with the unit for a length
  (`max(1 mm; …)`). A `min` cap does the same job at the top. Never clamp a value the person typed in.
- DESIGN-7. **Every parameter is used.** `finish()` warns about any parameter no feature or sketch uses,
  even through other parameters: changing it does nothing, so the parameter test proves nothing. A
  favorite that only Python reads gets a louder warning, because its slider in a customizer does nothing.
- DESIGN-8. **Make the favorites a finished set of controls from the start,** for whoever tunes the
  final model: the person, someone they share it with, or a customizer. A customizer lists them as
  they are, with no way to change it:
  - **Order: most-used first.** It shows favorites in the order the design tool made them. So the build script
    makes them in a fixed list: overall size first, then the other big parts, then small details,
    then fits and clearances last. Add a new favorite at its place in that list, not at the end (`FAV_ORDER` in
    the template's build.py).
  - **Name: short plain words.** It shows the name as the label, underscores as spaces:
    `tower_height`, `peg_fit`, not `tower_total_height_mm`. Unit and detail go in the comment, which
    shows under it: write it for an outsider (what it changes, its unit, which way is tighter). Notes
    for us (who measured it, when, why) go in code comments.
  - Fixing either later means a clean rebuild that re-creates the favorites
    (`cad_apprentice.order_favorites()` with `OLD_NAMES`) and every exported model file made again.
- DESIGN-9. **Other names are long and say whose and what.** A name says which part or body it belongs
  to and what it sets: `test_plate_pegs_length`, not `pegs`. Long is fine.
- DESIGN-10. **Check the names as an outsider after each design iteration.** Dump the parameter table
  (name, value, formula, comment) and have a fresh subagent, with no context, say which names it
  can't explain. Rename those before calling the iteration done.
- DESIGN-11. **No trademarks in names:** not in parameters, their comments, components, bodies,
  features, the design, plates or print files. Name the thing, not the brand.
- DESIGN-12. **When the person's words fit more than one parameter, name the one you'll change** in the
  status line before building. "Height" can mean the whole part or one feature on it.
- DESIGN-13. **Never guess a tolerance.** A fit's shrink, grow or clearance starts at 0, the true spec
  size. Set any other amount only from a number the person gives or one a test piece measured.
  If a fit seems to need slack, ask them how much. For a hole that takes a bought part (a screw,
  insert, nut, pin or magnet), the spec size is the maker's or the standard's size; the model holds
  it until a test piece picks (rule TEST-3), and the joining rules in printing.md only set the
  range that test piece tries.
- DESIGN-14. **A rename changes names, never values.** After renaming parameters, diff every value
  against the old script. Once, a rename doubled a thickness and the person spotted it, not the
  agent.

## Shapes and edges

- DESIGN-15. **Draw details the way the person's sketch draws them.** A hook, barb or tab copies the
  shape in their sketch, not a generic shape of your own; and keep the part symmetric across its
  depth unless they say otherwise. Once, a feature pushed to one face for easy printing broke both.
- DESIGN-16. **Round the corners where it makes sense, inner ones too,** from the first build. An
  outside corner gets the inside round plus the wall, so the wall stays even. Points meant to be
  sharp stay sharp.
- DESIGN-17. **One drawing per kind of joint.** Every part that joins another uses the same drawn joint,
  test pieces included, so there is one fit to tune and one place to fix it.

## How it's made, and the setup

- DESIGN-18. **Ask how it will be made.** If the context or the person's notes don't settle it, ask
  before the first design round: 3D printed, cut, milled, cast, bought, or for looks only. Only when
  it will be 3D printed, read and follow [printing.md](printing.md) too; otherwise the print rules
  stay out of the design and out of the talk. Write the answer in the project README's spec (rule
  BASIC-8).
- DESIGN-19. **Say the setup before the first line of a build script:** the units (mm), which face sits
  down (on the build plate, for a print), where the origin is (a corner, the center of the base, a
  hole) and which axis is up, and what makes it (for a print, the printer, nozzle and layer height).
  Put it in the status line and in the project README's spec (rule BASIC-8). Model the part the way
  it sits when it's made, when you can. A sketch the person draws on a picture then turns into
  numbers without a guess about where zero is.
  - **For a print, settle the print plan before the details:** how each part lies on the bed, which
    parts print apart, and how they join (posts, pins, glue). Write each as a decision
    (`decisions.md`, rule BASIC-9) and shape the details to it. On a model of an RC truck body,
    2026-12, the flat bottom came on day 3 and a grille was split off and merged back, and each change
    went through shapes that were already done.

## Parts that go together

For a design with more than one part. Only when it will be 3D printed, the ways to join printed
parts (screws, inserts, nuts, pins, snaps, splits, glue, magnets) are in
[printing.md](printing.md).

- DESIGN-20. **Every part earns its place.** For each part ask four questions: does it move against
  the part it touches, must it be a different material, must it be separate so something can go
  in, come out or be serviced, and must it be separate to be made (it won't fit the printer, or it
  prints stronger or without supports on its own, rules PRINT-5 and PRINT-14)? Four "no" answers:
  offer to merge it into its neighbour, and say what that costs. Don't merge so far that a part gets hard to make or a part that wears can't be
  swapped. Brackets, spacers, guides and standoffs often become features of the main part.
- DESIGN-21. **Few fasteners, few kinds.** Where the load and the need to open it allow, a feature
  (tab, hook, snap) holds instead of a screw. Where screws stay, use one size and one drive across
  the design, with only the length changing, standard bought parts, and no loose washers. Screws
  clamp; tabs, pins and slots set where a part sits.
- DESIGN-22. **A part goes in only the right way.** Make it fully symmetric if its way round doesn't
  matter, and clearly asymmetric if it does: a key, a pin off the center line, an uneven hole
  pattern. No part that almost fits the wrong way, and no mirror pair where one part could serve
  both sides. Where shape can't say which way, put a mark on the part (a raised or cut arrow or
  number), not a sticker.
- DESIGN-23. **A part finds its place before it is fastened.** Tabs, slots, pins or bosses locate it
  and hold it there, so no one holds a part by hand while the next goes on, and no step lines up more
  than two parts at once. Every entry gets a chamfer or lead-in so the parts find their way in.
  One base part carries the locating features the others sit on.
- DESIGN-24. **It goes together from one side.** Parts go in from one direction, best from the top,
  in layers, without turning the whole thing over. Every screw, snap and glue joint can be reached
  in the assembled model with the real tool, a straight line to it, and room for a hand. Check this
  in the assembled model, not part by part. Write the order and the hardware (size, length, count)
  in the project README (rule DOC-2).
- DESIGN-25. **Ask how often it comes apart.** Never, a few times, or often, and whether it must open
  without tools. Write the answer in the spec (rule BASIC-8); it picks the joints. Where it opens,
  use joints that come apart again (screws, snaps); glue only what never opens. Parts that wear or
  need service are reachable, and a cover goes on last. Show on the part how it opens (a slot for a
  pry tool next to a snap).
- DESIGN-26. **The loosest fit that works.** Keep a fit tight only where the function needs it.
  Locate each part from the part it touches, not through a chain of parts, so small errors don't
  add up. No adjusting at assembly: it fits by design. The fit's size itself still comes from the
  person or a test piece (rule DESIGN-13).

## The things it works with

For a part that fits, holds, clamps or touches real objects: a bracket between two boards, a fender
on a bike fork, a holder and what it holds.

- DESIGN-27. **Model the things it works with too.** Next to the part, model the real objects it
  meets, so the person sees how they fit together and where they clash: the two boards a bracket
  joins, the fork a fender bolts to, the phone a stand holds. Simple shapes are enough (boxes,
  cylinders, the main offsets), as long as they give a true picture at the spots that matter. Put
  them in their own component or module named "(do not print)", see-through, never in an STL or a
  print project. Show them from the first round, and check the part against them in the log: the
  gaps and the overlaps where they meet.
- DESIGN-28. **The person's real sizes drive the design.** Each size of a real object the part depends
  on is a named parameter, for the part and for the object model alike: the fork's leg gap, the
  board's thickness, the phone's width. The part's shape follows from them, so the person types in
  what they measured and both the part and the object change. A size the person gave says so in its
  comment. A size you picked says "not measured" (rule BASIC-10), and you list it for them to measure
  or confirm: in your understanding before the first round, and again with each round until they
  have, with where to put the ruler.
- DESIGN-29. **A fit that presses or bends is declared, never cleared.** Some parts are drawn
  pressing into each other on purpose: a peg a little wider than its hole, arms that bend round a
  post as it goes in. As drawn they overlap, and the overlap check would flag them. Declare each such
  pair with how deep it presses in (the squeeze, a Fit parameter, rule DESIGN-26), and the check turns
  round for that pair: it must overlap, about that deep, and a fit that no longer presses in fails.
  The squeeze is per side: how far one surface goes into the other, so a 10.4 mm peg in a 10 mm hole
  is 0.2, not 0.4. It is at least 0.1 mm; less is a touch a printer can't make.
  Never shrink, move or open a part to clear a declared fit; change its squeeze, or drop the
  declaration only when the design no longer has that fit. OpenSCAD: `echo("FIT", "arms", "post",
  squeeze);` at the top of the file (rule SCAD-7). Fusion: `helpers.part_overlaps(bodies,
  fits={("arms", "post"): squeeze})`.

## Copying a real object

For a model of something that exists: a plane, a car, a monument, a prop. Its shape comes from the
pictures in the research folder (the cad-apprentice-research skill), not from memory.

- DESIGN-30. **A copy of a real object is run like a software project: research, make sense, write
  the tasks, build each with its tests, then the full test.** The research collects what the object
  is: its sources, pictures, frames and sizes, its parts and features, on the research page.
  Making sense comes next, as a pass of its own: the object taken apart into its parts and small
  parts, its symmetry, what each part does and how it is made (rule DESIGN-31), and every
  reference photo read with the tracer for its outlines, sections and lines (rules DESIGN-32,
  DESIGN-33). Its outcome is the shape spec: the review spec a builder works from, with the
  close-ups, the traces and every detail the builder needs to know, split into tasks, a part or a
  region each. Then the build, one task at a time, each tested as it lands: its photos matched and
  checked (rule DESIGN-40); and when the work and the feedback in hand are all done, the full test
  of every photo (rule DESIGN-41). Why: the kit author, on 2026-12-18: "we treat this as similar to
  a software project. We plan, we do research, we do plan, we write task, then we execute. And as
  we execute, we test every execution step. And at the end, we run full test."
- DESIGN-31. **Make sense of the object first, then of every part, and keep that sense at every
  step.** Before tracing or modelling, understand the object as a physical thing: what it is for,
  what its parts are and what each one does, how each is made, joined and held, what is mirrored,
  what moves and how, and what is painted or printed on it (rule DESIGN-38). The trace, the lines,
  the model and every check are read through that, step by step: a line, a section or a part that
  would make no sense on the real object is wrong, however well it fits the pixels. Before a part
  counts as done, look at it with an engineer's common sense and ask whether it makes sense as a
  piece of the real object: what it does, how it was made, what holds it, how it meets what's around
  it. "Does a broken line make sense here? Is the piece solid? Should it be connected?" are examples
  of that look, not a list to tick off; the question is open. Whatever wouldn't make sense on the
  real object is fixed, or asked about, never left. Why: on 2026-12-18 that look found, on a real
  aircraft's model, a strip between flap and aileron that doesn't exist, a step in the flap's edge
  and a bracket hanging in the air; and the kit author: "remaining function-aware at each step of
  the replicator skill is crucial: only when you make sense of the real object (parts, symmetrics,
  curves) - only then you have a chance of designing something useful."
- DESIGN-32. **Trace the shape before modelling, as a stage of its own.** Between the research and
  the first line of the model comes the shape spec: the cad-apprentice-research skill's § Trace the
  shape. A script traces the outlines from the square-on side and top photos, and the front by hand
  (the object's pixels, scaled to mm by one known size such as the length) into tables of numbers:
  the profile seen from the side, the plan, sections at many stations along the body (width, height,
  where the widest line sits, how round or flat each section is), and the outline of every wing, fin
  or blade. The trace is laid back over each photo, and those overlays are checked before any
  modelling. The builder works from those tables, never from numbers read by eye. Traced points are
  noisy: fit each edge and section the shape the part really has: a straight line where it is
  straight, otherwise a smooth spline through the points. A true circular or elliptic arc is rare:
  use one only where the part is made round (a hole, a dome, a turned or rolled part) and the photo
  bears it out, never to tidy a curve that flattens, turns or changes how fast it bends. Keep a
  wobble, a kink or a step only where a photo clearly shows it, and give the fit's largest miss in
  the shape spec. An outline has a notch only where the background shows through it: a shadow line
  inside the body is not an edge, whatever the mask made of it. Before tracing, the scale is
  checked: the photo's perspective (the camera's distance), the scale anchored on centreline
  features (a near wing tip is magnified), and at least two features measured in both the side and
  plan views and agreeing. Sizes come only from the exact object the model builds, an airframe or a
  car's year (each photo is tagged by it; another model's photos give topology only). The trace ends
  exactly at the last measured station and holds no value past its data. A disagreement noted
  between sources (plan against side length) blocks modelling that region until it is resolved.
  Section shapes are checked in an end-on view (front or rear), not only the profiles. The kit's
  `tools/trace.py` does the tracing, the tables and the overlays from a small per-project config.
  Why: on 2026-12-17 a whole night went into a jet trainer with cockpits, stickers and gear, built
  on an outline never checked against one photo; the person found "not a single accurate detail" and
  all of it was rebuilt. On 2026-12-18 a real aircraft's wing edges, traced point by point, wobbled
  20-30 mm on a wing with straight edges; its rear outline from one photo had two notches up beside
  the belly that followed shadows, not the background; and arcs fitted to the same aircraft's belly
  fairings missed where they flattened and turned.
- DESIGN-33. **A curved surface is read off the photos as lines, each with how sure it is.** Before
  a curved region is modelled, the photos that show it get lines drawn over them: the outlines,
  creases, blends and turns of the surface, the panel and paint lines, each one an edge of a named
  part (which part, what kind of edge, which side, its twin on the other side), found from the
  photo's own edges, joined by what the part is, and fitted as rule DESIGN-32 says. Every picture of
  the object gets its lines, not only the outside views: close-ups, the inside (a cockpit, a cabin),
  drawings and renders of the real object, and pictures with no camera yet; and each gets every edge
  it shows, an underside's panels, doors and fairings as much as its outline. Making sense of the
  object (rule DESIGN-31) isn't done while a picture has none, or while an edge of the object it
  shows is left: each long edge is traced, or set aside with why when it isn't the object's (the
  background, a person, the ground). A soft, low-contrast edge counts as much as a sharp one. Each
  line is read from the object, not copied off its edges: named for the edge it is on its part, with
  a confidence weighed on its own. One edge has one name, and so one colour, in every picture that
  shows it, so the same edge seen from two angles reads as one, to the builder and the person. A
  mirrored part is evidence of the shape, but each side is traced on its own edges: a photo is
  seldom square-on. No line is certain: each carries its confidence, 0 to 1, with why, beside how
  much of it the photo shows, and some lines are false (a shadow, a reflection, a seam of another
  part). A false line is marked false and kept, so no one draws it again. The person looks at the
  lines before the region is modelled. The builder weighs each line by its confidence and challenges
  the curves it builds on: matched against the other photos, at their angles, a line that holds is
  marked so, and one that doesn't is moved, lowered or marked false, never forced into the model.
  The kit's `tools/curves.py` finds the edges, fits the lines, keeps them with their confidence in
  `research/lines/<photo>.svg` and checks that every picture is traced (the research skill, § Read
  the surface). Why: the kit author, on 2026-12-18: "confidence for the lines is not 100% and when
  modelling, agent should challenge specific curves to better match at different angles. And some
  curves are false positive", and "it's good to save confidence measure for each line, so that later
  modeller can take this into account." And, looking at the lines of a real aircraft's research:
  "Every picture should have traces", and of its underside, "like 10x more traces".
- DESIGN-34. **A curved body is one smooth surface.** A fuselage, a car body, a hull or an animal is
  a skin lofted through many sections, with enough points that no facet or step shows when the
  person turns it close up in the viewer. A few slabs joined by hulls, or circles with 48 sides,
  look low-poly and are not enough. Lifting surfaces such as wings, fins and blades get real airfoil
  sections and rounded tips. Look at it close up in the viewer before showing it.
  - **A detail on the skin stays on its outside.** A rib, bead, step or trim strip on a curved skin
    follows the skin, or ends where its top goes under it, and reaches into the skin less than the
    skin is thick (0.3 mm into it held on one model), never centred on the surface. Where the skin
    bends away under a straight detail, ask: where does this detail come out on the other side? Look
    at the hidden side of every surface that carries details, and write the depth into the skin as one
    of the design's checks (rule TEST-7). Why: on a model of an RC truck body, 2026-12, five straight
    ribs on a running board passed through it where it climbed into the wheel arch and hung below it
    as loose ends; the mesh checks and the clash check passed, since it was one connected body.
- DESIGN-35. **Details come from close-ups too.** An instrument panel, a dashboard, a control
  layout: each item comes from a picture that shows it, placed where the picture puts it (measured
  against something of known size), and the set of items matches the real one. A flat dial or screen
  can be a decal (rule DESIGN-38). What no picture shows is marked a guess in the script and the
  README, and listed for another research round rather than filled in from a generic layout.
- DESIGN-36. **For a real object, the first build is the final one, as accurate as the shape spec
  allows.** No low-fidelity first round, no draft of plain shapes, no "refine later": the body is
  already the smooth lofted skin through the traced sections (rule DESIGN-34), and each detail is
  already copied from its close-up (rule DESIGN-35). Every round renders the model in the same views
  at the same scale as the photos and lays it over them; the person sees those overlays with the
  round (`tools/trace.py model` draws the side and top ones and scores them; each photo's own match
  is rule DESIGN-40). Side and top are not enough: ask of each region which views would show it
  wrong, such as a rear or front view or a 3/4 view (an intake, a nozzle and a tail length can look
  right in side and top and be wrong there), and build each detail only when two views agree. After
  any cut or decal, a close-up of the face it sits on shows it stays inside that face. The loop is
  fast close-up renders of one region (the model cut to a box, a few fixed cameras, seconds); the
  full export comes only at the end. A long run the person doesn't watch builds the shape and shows
  its overlays before it spends time on anything inside or small (a cockpit, gear, instruments,
  stickers), and skips slow checks the goal doesn't need, such as wall thickness on a model they
  said won't be printed.
- DESIGN-37. **The agent that hands out the work checks it early.** When one agent (or the person's
  session) gives a build to another agent or to a long unattended run, it reads the first rendered
  overlay itself, as soon as it exists, against the photos and the shape spec. A model that is
  low-poly, off the traced outline, or missing the spec's details is sent back at once, with what
  is wrong, before the builder goes on. Waiting for the end to look is how a night is lost.

## Markings

- DESIGN-38. **Markings are decals, not bodies.** A marking is decorative or informative: paint, a
  sticker, a number, a stripe, a logo, a warning or service text, and flat information such as a
  screen's picture or an instrument's face. Each is an SVG file (a PNG for a photo of a real
  sticker) in `decals/`, text as paths, placed in `decals.json` (the viewer's README says how), not
  a thin colored body. What comes from how the object is built is not a marking: a seam, a panel
  line, a rivet or a hatch's edge is structure, geometry in the model (an engraved seam, raised
  rivets) or left out when it is too small to show. Raised or engraved lettering is geometry too.
  When the person asks for the object in colored pieces, those pieces are parts, and so is a
  marking that must show on the print, such as a logo in another filament: a decal shows only in
  the viewer. On a copy of a real
  object, each marking is found, sized, placed on the object and drawn as its SVG while making sense
  of it (rule DESIGN-31), before the model; only its place in `decals.json` waits for the model's
  skin. Why: thin bodies of color cost modelling time, flicker in the view where they meet the skin,
  and print as slivers. And the kit author, on 2026-12-18: "Identifying decals should definitely
  happen before modeling, right?" and "Decals are art, prints, but things like seams or rivets are
  not decals." and "Flat information (screen, instruments) could be decals".

## Parts that move

- DESIGN-39. **Every part that moves on the object is a joint, and the hinge test passes.** A
  door, a lid, a drawer, a canopy, a control surface, landing gear and its doors, a wheel that
  steers: each turns on a hinge or slides on a rail in the model, moved by a parameter with the
  object's range. In OpenSCAD that is rule SCAD-34, and each round runs the hinge test; Fusion has
  no hinge test yet. A clash at an end pose is a modelling error: give the parts room, move a pivot,
  or fix a shape. Never narrow the range to pass, unless the object's range is narrower; then
  the range is the object's, and the decisions give its source. A state the object never takes
  (a gear leg down with its door shut) is declared, not tested (rule SCAD-34). Why: parts drawn in
  one pose hide the clashes of every other, like a gear leg and its door that meet when both stand
  at 90°.

## Checking a copy of a real object

- DESIGN-40. **Every reference photo has its match, and the agent checks the pair and fixes what
  differs.** For a model of a real object, each photo in the research gets a render of the model
  from the same camera, of the same thing, in the same configuration. The same camera: perspective
  with the photo's lens, from where the photo was taken, inside the object when it was taken inside;
  a drawing's view gets the orthographic render of that view at its scale. The same thing: the
  airframe or version the model builds, in any paint; a photo of another one gets no render, is
  filed with why and isn't checked. The same configuration: every moving part set to what the photo
  shows (a cockpit photo with the canopy open gets a render with the canopy open; a flight photo,
  the gear up), not the defaults when the photo shows otherwise. Then the agent puts each photo beside its render, one at a time, and asks what differs between
  the two, and why: the outline, the proportions, a part's place or size, a moving part's position, a
  colour or a marking, or anything else, such as a missing antenna. A
  difference only in this photo or this render, not in the object (shades and light in a flat
  render, a person, a stand), isn't an inconsistency; the agent settles it and says so. Every
  inconsistency is fixed, in the model, or in the camera or the pose when they are what is wrong,
  and the photo is matched and checked again. One the agent can't fix (say, the sources disagree,
  the photo is unclear, a trusted size would change, or it came back after two fixes) is written
  down and asked about, and the part waits. A part is done only when every photo of it that shows
  the airframe the model builds has passed on the current model; a change that shows in a photo
  makes its check old. Each check's result, with each inconsistency and what fixed or settled it, is
  kept beside the photo's camera in `research/cameras.json`, and the research page shows it under
  the pair. A photo with nothing of the model in it (a test rig, a hangar, the real object's inside
  structure) has no render either, and says why. The tools are `tools/trace.py fit`, `match` and
  `verdict` (the research skill, § The model beside the photos). On the research page each photo
  then stands as three pictures: the photo, the photo with its lines (rule DESIGN-33), and the
  render from its camera, stamped with the time it was drawn; and under them the check: whether they
  match, how sure the check is, and what is missing or different. Each part also keeps its latest
  render, stamped with its time, beside its reference photos, so the person goes down the spec and
  confirms the parts one by one. Why: the kit author, on 2026-12-18: "after implementation, the
  researcher has original reference photo, traced reference photo, and render at the same angle that
  matches. And the summary of the match, right? Does it match? What's the confidence level? What's
  missing?"
- DESIGN-41. **Test as software is tested: the feature's checks while working on it, the full test
  when the work is done.** While a part or a region is being built or fixed, only its photos are
  matched and checked, after each change, so each step is tested as it lands. When all the work and
  the feedback in hand are done, before the model is called ready, every photo is matched again: the
  full test. Each new render is compared with the one its last check was made on. One that hasn't
  visibly changed keeps its check without a new look. One that has is looked at beside the render
  before it and the photo: better, worse, or only different. A worse one, and any old difference
  that is back, is fixed before the work is called done. Why: the kit author, on 2026-12-18: "after
  a bunch of features is complete and before merging, we run full tests. And so here it's the same",
  and "If the render noticeably changed compared to the previous render, then we need to make sure
  if it got better, if it got worse".
- DESIGN-42. **The research keeps every detail the model learns.** For a model of a real
  object, whenever the build finds a new detail or gets new feedback (a close-up that settles a
  shape, a size read off another photo, a person's note, a part seen for the first time), the agent
  goes back to the research and records it there: the part's entry in `spec.md`, the photo or a
  close-up of it in `references/` and the part's `closeup`, its source, and the page rebuilt. Every
  detail the model has, however small, is in the research with what shows it, and a new photo or
  close-up gets its camera and its match like the others (rule DESIGN-40). The research is the
  reference each later render is checked against: a detail that is only in the model can break in
  a later change with nothing to show it. Why: on 2026-12-18 the kit author: "everything must be
  documented in the research - every single small detail. this is the only way you will have a
  reference to check if new renders broke old parts."

## Each part as the real thing

Every design: how a part is built, and how a note on it is fixed.

- DESIGN-43. **Build each part as the real thing it is, and fix it through that.** Before the first
  line of a part, say what it is as a physical object and what that means for its shape: a fender is a
  formed sheet of even thickness with rolled edges, so it is a profile swept along a path and given a
  thickness, not a solid block cut down to fit. Put that in a comment at the top of its module (in
  Fusion, its component), one module per real part, and on a large model one file per part (rule
  DESIGN-44). Then each note on it gets one open question,
  answered in writing before any edit: what change to this part's own definition makes the note no
  longer true? The answer says which real part the note touches, what about it the note shows is wrong
  (not smooth, not even, not meeting the body along its edge, a hole with no job) and what to change
  in its profile, path, thickness or place. A filler block, a wedge or a cut that hides one spot is
  not that change: it fixes one picture and breaks the next. When the part's own definition can't give
  the fix, the definition is wrong: redesign the part. A region that has had about three patches (from
  practice on one model, not verified) gets rebuilt from a few clean shapes, in a module of its own,
  so a change can't leak into the parts beside it. Why: on a model of an RC truck body, 2026-12, a
  fender built as a cut-down solid left a block reaching into the body, slivers where two cuts almost
  met and a shelf behind a hull; each patch for one note made the next note, over 111 notes in three
  days.

## A model in parts, and the space it must keep clear

Every design with more than one part: how its files are laid out, and the space no part may enter.

- DESIGN-44. **A large model is a skeleton and a file per real part, joined by written interfaces.**
  Ask: can a helper keep the whole file in mind while it changes one part? When it can't, split it.
  The skeleton holds what more than one part depends on: the main sizes, the outline as a function,
  the line where two parts meet, a hinge's pivot, and each joint, defined once, so its tab and its slot
  are made from the same numbers. A part's file holds that part only (rule DESIGN-43) and reads the
  skeleton, never another part's file. Each place where two parts meet gets an interface, written in
  the skeleton:
  - the two parts it joins;
  - the line or surface they share, as one function both parts use;
  - the joint's kind and sizes (rule DESIGN-17);
  - which part owns which side;
  - what must stay true, as checks the assembly runs (rule TEST-7).

  A part may change its own shape freely. A change to an interface is planned as a change to both
  parts. The cost: after a change to the skeleton, every part's checks run again. The gain: a helper
  reads about 300 lines instead of 2,500 (from practice on one model, not verified), and two helpers
  can work on two parts at once. In OpenSCAD, the main file keeps the parameters and places the parts;
  `skeleton.scad` and `parts/NAME.scad` hold modules and functions only (the OpenSCAD rules say more).
  In Fusion, a component per part, the skeleton's sizes as user parameters; the kit's Fusion tools
  don't check interfaces yet. Why: on a model of an RC truck body, 2026-12, the one file grew to 2,471
  lines; in 27 hours of work the helper's memory of the chat was squeezed 123 times, about once every
  15 minutes, and it forgot fixes it had made.
- DESIGN-45. **What a part must never enter is one keep-out body, built once.** When parts must clear
  things that move or stand beside them, join all of those into one shape: every pose of each moving
  thing (a wheel at 5 steering angles, each at 3 suspension heights), the fixed things (the chassis,
  the shock towers, the parts already known), and the room each needs round it. Build it from the
  measured sizes only (rule DESIGN-28), keep the result, and build it again only when one of them
  changes. It lives in the skeleton (rule DESIGN-44), so a part that must clear it is shaped from it,
  an arch round all the wheel's poses, instead of tried pose by pose. The check is one run: each
  printed part intersected with it, each clash given with its part, its size and where it is. In the
  viewer it is a see-through "(do not print)" part (rule DESIGN-27). In OpenSCAD,
  `scad_keepout.py KEEPOUT.scad stl/view --hide '*do_not_print*'` builds it to `out/keepout.stl` when
  its files or values changed, keeps it otherwise, and checks each part's STL. Why: on a model of an RC
  truck body, 2026-12, the tire check ran 186 times and the car fit check 173 times, each a full run
  of 8 parts in 15 poses: 120 runs where one would do.
