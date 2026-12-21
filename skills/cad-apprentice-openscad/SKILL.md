---
name: cad-apprentice-openscad
description: Design parts in OpenSCAD with the person, as one parametric .scad file (BOSL2 only when a shape needs it), with cad-apprentice's workflow, rules and tools (a fail-fast check, part and color STLs, mesh checks, pictures, the parameter test, the viewer, a one-file copy for MakerWorld or Thingiverse Customize). Use for any OpenSCAD or .scad task, a design meant for a Customize page, or any CAD task that names no program when the person's saved choice is OpenSCAD. For Autodesk Fusion, use the cad-apprentice skill.
---

# cad-apprentice: CAD in OpenSCAD

You design parts with the person as one `.scad` file. OpenSCAD and the kit run on the person's
computer, so you need a shell and Python 3 there. Nothing is installed inside OpenSCAD: the tools
call it from the command line.

## Find the kit

As the cad-apprentice skill's [Find the kit](../cad-apprentice/SKILL.md#find-the-kit) says, except
a folder is the kit when it has `openscad/tools/scad_run.py`. The docs write the kit's folder as
`<kit>`.

- **Once per session,** run `python3 <kit>/openscad/tools/scad.py`. It names OpenSCAD, its version,
  its backend and BOSL2, and changes nothing. If it can't find one, or the backend isn't Manifold,
  follow `openscad/README.md` § What you need with the person.

## Read first: one page

`<kit>/openscad/quick.md`. It says what your file needs so the tools can check it, the traps the kit
measured, the tools and what they write, and what to leave for a later session. That page is all
you need to start. Build the design your own way: the template (`openscad/template/design.scad`) is
an example, not a must.

Look things up only when you need them: a rule ID a tool names (SCAD-n in `openscad/rules.md`, the rest
in `rules/*.md`), a log line
in `openscad/README.md` § When a run fails, picking up an existing design (its `README.md`,
`decisions.md` and `.scad` first). The Fusion rules and library don't apply.

## Before you say it's done

1. `scad_run.py <name>.scad check` passes (the cad-apprentice-test skill has the details). After a
   fix, rerun only the failing set with its `-D` values; run the whole `check` once at the end.
2. The slowest part takes under about 2 s at the defaults (the log's `slowest part:` line). Speed
   work belongs in the parameter test stage, not in the first rounds (rule SCAD-13).
3. `project_doc.py <name>.scad` wrote `README.md`, its hand blocks are filled, and `decisions.md`
   lists each decision with its reason. A later session picks up from these files, not from this
   chat.
4. A design with moving parts: `scad_run.py <name>.scad hinges` passes (§ Parts that move).

Run rounds and tests in a background shell and let it say when it ends. Don't wait in `sleep`
loops.

## With the person

When the person is there, these come first:

1. Show your understanding before any code: a picture of the idea (a hand sketch, or a rough first
   round of plain shapes, shown as a draft; never for a copy of a real object, see below) and your questions;
   for a part made from scratch, the sketches go on its design page (rule BASIC-2). When the part works with real
   objects, name the ones you'll model beside it and the sizes you need them to measure or confirm
   (rules DESIGN-27, DESIGN-28). Parts that press or bend into each other on purpose get an
   `echo("FIT", …)`; never shrink one to pass the overlap check (rule DESIGN-29).
2. Iterate with pictures and the viewer, both every round: the pictures in `pictures/`, and the
   viewer, opened without being asked with the first round that passes (a failed round writes no `view.json`; the last good one stays, so reopen the viewer only after a round passes). Open it with the
   [cad-apprentice-viewer](../cad-apprentice-viewer/SKILL.md) skill, which also starts the command that hears the person's notes;
   `view.json` is written by each round, so don't edit it by hand.
   Between rounds the person watches the work live: after each improvement, start
   `scad_run.py <name>.scad live:PART,...` with the parts you changed in a background shell and keep
   working; the viewer reloads them. Run the round with its checks and pictures when a stretch of
   work is done (rule BASIC-4).
   Until the person approves the shape, a round is a build at the defaults, plus at most a quick
   check of the changed parameter across a narrow range (rule TEST-4).
3. Build each part as the real thing it is, one module per real part with a comment that says what
   it is, and fix a note by changing that part's own definition, never with a filler or a one-spot
   cut (rule DESIGN-43). Before a round goes out, look at it from every side, below and inside, as
   the person will; `uv run --with numpy --with scipy --with pillow python3 <kit>/tools/holes.py
   stl/view --plugs holes.json` finds the gaps you can see through (rule TEST-8). A note is fixed where the person drew it, checked from its own camera and
   kept in the gallery; a part the person approved stays as it was (rules BASIC-11, BASIC-12).
   Plan the notes before building, grouped by part, one plan item to a helper at a time, and keep
   each part's note history, checked every round (rules BASIC-13, BASIC-14). A model too large for one
   file is a skeleton and a file per part (rule DESIGN-44); what the parts must never enter is one
   keep-out body, built once and checked with `scad_keepout.py` (rule DESIGN-45). Fast checks run
   after each edit, slow ones once per plan item (rule TEST-1). After a session of work over 45
   minutes, find where the time went (`out/run.log` ends with each step's time) and make the next
   session faster (rule BASIC-15).
4. Keep the person's own edits: `scad_run.py <name>.scad changed` shows them.
5. Fits come from a test print on their printer.
6. When they ask for the parameter test, use the cad-apprentice-test skill.

**A model of a real object** (a plane, a car, a monument) starts from the research's shape spec:
outlines and sections traced from the photos by a script, before any modelling (the
cad-apprentice-research skill, § Trace the shape). No spec yet: trace first. The first build is the
final one, as accurate as the spec allows: one smooth lofted body through the traced sections,
airfoils with rounded tips on wings and fins, each detail from the picture that shows it. No
low-fidelity round. After each change to a part, its render goes beside its photos on the research
page, with the time (the research skill, § The model beside the photos), so the person confirms the
parts one by one. Each photo's render is from that photo's camera, in the pose the photo shows, a
cockpit photo from inside with the canopy open (rule DESIGN-40): after each change to a part,
`tools/trace.py match research/ --project . --part P09` draws that part's photos, and you compare
each pair, fix every inconsistency in the model, and check again; a render that changed is judged
against the one checked before it, better, worse or only different. The part isn't done until its
photos pass, and the model isn't ready until `match` with no `--part`, the full test, has checked
every photo (rule DESIGN-41). A curved region is built from the lines read off its photos, weighed
by their confidence and challenged at the other photos' angles (rule DESIGN-33). A pose uses the
joints' drivers (§ Parts that move) when the model has them, otherwise a build at the photo's
values. Before a part counts as done, look at it with an engineer's common sense and ask whether it
makes sense as a piece of the real object: what it does, how it was made, what holds it, how it
meets what's around it (rule DESIGN-31). "Does a broken line make sense here? Is the piece solid?
Should it be connected?" are examples of that look, not a list to tick off. Whatever wouldn't make
sense on the real object is fixed, or asked about, never left. A new detail the build finds, or a
person's note, goes back into the research with what shows it, however small (rule DESIGN-42): the
research is what each later render is checked against. Check each region in the views that would
show it wrong (side, top, rear, a 3/4 view) with fast close-up renders (the model cut to a box, a
few fixed cameras), and after any cut or decal a close-up of its face; the full export is last.
Every round shows overlays of the model on the square-on photos (`tools/trace.py model research/
design.scad` draws the side and top ones and scores them), and the shape is approved before time
goes into a cockpit, gear or other small parts. An agent that hands the build to another agent or a
long run reads the first overlay itself and sends back a bad one at once
(rules DESIGN-30 to DESIGN-37, DESIGN-40, DESIGN-41).

**Markings are decals, not bodies** (rule DESIGN-38): paint, stickers, numbers, stripes, logos,
text painted or stuck on the object, flat screens and instrument faces are SVG files (or PNG) in `decals/`, text as paths,
placed in `decals.json` (`viewer/README.md`, "Decals"), never thin colored bodies. Find each one's
`at`, `normal` and `up` with `python3 <kit>/tools/decals.py place stl/view/<part>.stl --from X,Y,Z
--dir DX,DY,DZ`. Raised or engraved marks, seams, panel lines and rivets are geometry; when the
person asks for the object in colored pieces, those pieces are parts.

## Parts that move

Every part that moves on the object moves in the model, on a `hinge()` or a `slide()` (rules
DESIGN-39, SCAD-34). Paste `<kit>/openscad/template/joints.scad` whole after the Hidden tab's
values, in place of the template's `in_part()`. `<kit>/openscad/tests/hinged_box.scad` shows a
driver, a `lookup()` follower, a slide, a mirrored pair, a nested joint and a NOT_TOGETHER.
The drivers are also what a photo's pose sets (rule DESIGN-40), so a model with joints is matched
to its photos with no build.

- **One driver per mechanism, and it is the driving part's own angle or travel:** `lid_angle` is
  the lid's angle in degrees, `drawer_slide` the drawer's travel in mm. It goes in the first tab,
  `/* [Moving parts] */`, with the object's range, and the driving joint takes it straight.
- **Followers** move with it through a function of its value: a `lookup()` curve
  (`function(a) lookup(a, [[0, 0], [110, 100]])`, a stay arm that turns 100° while the lid turns
  110°), or an angle computed from the linkage, as for a folding brace. The kit samples the function
  at 41 values, and the viewer follows them.
- **A slide** takes an axis and the travel in mm: a drawer, a canopy on rails, a strut's inner tube.
- **Mirrored pairs** (two doors, a left and a right gear) are two joints, each with its own pivot
  and axis. The second follows the first with `function(a) a`, its axis the other way round.
- **What moves apart on the object gets its own driver:** a gear door that opens before its
  leg comes down is not a follower of the leg, and neither is the wheel's steering.
- **A joint on a moving part** stands in the children of that part's joint: a knob on a lid turns
  on its own driver and opens with the lid.
- **NOT_TOGETHER only from the object itself:** a video or a manual shows that state never happens
  (the research's `moving` features give the order things move in). Say why in a comment. Never
  write one to hide a clash.

After changing a moving part, and before saying it's done, run `scad_run.py <name>.scad hinges`: it
tries more poses than the round. Read `out/hinges.md`, and look at each clash's close-up in
`out/hinges/`. A REBUILD line means the part changes shape with its driver, or its pivot or axis
is wrong.

## Other jobs

- **Printing:** the cad-apprentice-print skill. It starts from `scad_run.py <name>.scad stl`.
- **Pictures for a gallery:** the cad-apprentice-pictures skill.
- **Publishing on MakerWorld or Thingiverse:** `openscad/README.md` § Publishing, and rule SCAD-26.
  Ask for a clean audit by the cad-apprentice-auditor agent first, or with the cad-apprentice-audit
  skill where your app can't start that agent (`rules/audit.md`).
- **A run that fails or never starts:** the cad-apprentice-fix skill.
