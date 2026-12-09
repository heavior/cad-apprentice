---
name: cad-apprentice-openscad
description: Design parts in OpenSCAD with the person, as one parametric .scad file (BOSL2 only when a shape needs it), with cad-apprentice's workflow, rules and tools (a fail-fast check, part and color STLs, mesh checks, pictures, the parameter test, the viewer, a one-file copy for MakerWorld or Thingiverse Customize). Use for any OpenSCAD or .scad task, or a design meant for a Customize page. For Autodesk Fusion, use the cad-apprentice skill.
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

## Read before any OpenSCAD work

In the kit folder, in this order:

1. `README.md`: what the kit does and how a design goes.
2. `openscad/README.md`: how a design is laid out, how a round runs, the modes, and how to read a
   failed run.
3. `rules.md`: the index of the rules and the ones that win when two pull apart.
4. The shared rules: `rules/basics.md`, `rules/design.md`, `rules/testing.md` and
   `rules/project-doc.md`. Add `rules/printing.md` when the part will be 3D printed.
5. `openscad/rules.md` (SCAD-1 to SCAD-31). Follow them.
6. Picking up an existing design: its `README.md`, `decisions.md` and `.scad` first (rule DOC-7).
7. The parts of the cad-apprentice skill this one points to (how to work with the person, the
   project document), and the cad-apprentice-test skill before the parameter test.

The Fusion rules (`fusion/rules.md`) and the Fusion library don't apply to OpenSCAD.

## Speed

- **Keep every part under about 2 s.** The parameter test renders each part once in each of its
  20 to 60 sets, so a 10 s part makes a check of several minutes. The log's `slowest part:` line
  names the slowest; over 2 s the round says SLOW FOR TESTS, over 60 s SLOW, and a Customize site
  may give up (rule SCAD-12).
- **Plain OpenSCAD first.** The template has no library. Use OpenSCAD's own `offset()`, `hull()`
  and extrudes; include BOSL2 only for what OpenSCAD lacks (threads, gears, rounded 3D edges), and
  not its functions that work on point lists (`offset()`, `union()`, `offset_sweep()`): in the
  kit's test, a clip built with them took 10.4 s a part (rule SCAD-12).
- **Look at the slowest part after every round,** and make it quicker before adding more: `$fa` and
  `$fs` instead of a big `$fn`, no `minkowski()`, `render()` around a piece that repeats.
- **Try a small change with one picture, not a round.** `scad_pictures.py <name>.scad <dir>
  --views iso -D name=value` takes a second or two; a round renders, checks and draws everything.
  Run a round once the change looks right.
- **Wait without polling.** Run rounds and tests in a background shell and let it tell you when it
  ends. Don't wait in `sleep` loops; write the decisions or the README meanwhile.

## Start and run a design

- **Start from the template:** copy `<kit>/openscad/template/design.scad` into the project folder,
  rename it, and replace the box and lid with the real design. Keep its Hidden tab: `part`,
  `parts`, `colors`, `$color_only`, `$part_only`, `paint()` and `in_part()` (rules SCAD-4 to SCAD-6).
- **Run a round** in a background shell:
  `python3 <kit>/openscad/tools/scad_run.py <project>/<name>.scad`. The last line of
  `out/run.log` is `DONE` or `CHECK FAILED`. Send the pictures in `pictures/` with each iteration
  (rule BASIC-4).
- **Each iteration is a round that passed.** The round keeps a copy, so the next one says how many
  lines changed. Before you change a design, run `scad_run.py <name>.scad changed`: lines you
  didn't write are the person's edits. Keep them (rule DOC-8).
- **Values for one try** go with `-D name=value`, never into a saved parameter set (rule SCAD-29).

## Show the design in the viewer

Every round writes `stl/view/` and `view.json`, so the viewer works as in the cad-apprentice
skill's [Show the design in the viewer](../cad-apprentice/SKILL.md#show-the-design-in-the-viewer).
Open it after the first round that passes, without being asked, and send the pictures too (rule
BASIC-4).
`view.json` is written by the round: don't edit it by hand, since the next round writes it again.

## Test, document, print, publish

- **The parameter test:** use the cad-apprentice-test skill. It runs `scad_run.py <name>.scad check`.
- **The project document:** after a round, `python3 <kit>/openscad/tools/project_doc.py <name>.scad`
  writes `README.md`. Write the blocks it lists as "to write by hand", between their
  `<!-- hand: ... -->` marks; it keeps them the next time.
- **Printing:** use the cad-apprentice-print skill. It starts from `scad_run.py <name>.scad stl`.
- **Pictures for a gallery:** use the cad-apprentice-pictures skill.
- **Publishing on MakerWorld or Thingiverse:** `openscad/README.md` § Publishing, and rule SCAD-25.
  Ask for a clean audit by the cad-apprentice-auditor agent first (`rules/audit.md`).
- **A run that fails or never starts:** use the cad-apprentice-fix skill.

## How a design goes

The same as with Fusion:

1. Show your understanding first: a picture of the idea and your questions, before any code. In
   OpenSCAD the picture is a hand sketch, or the pictures of a first rough round with plain shapes
   and no detail, shown as a draft.
2. After the person confirms, start from the template and build it.
3. Iterate with pictures and the viewer, both every round. Keep the person's own edits.
4. When the person asks for the parameter test, use the cad-apprentice-test skill.
