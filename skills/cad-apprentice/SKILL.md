---
name: cad-apprentice
description: Design parts in Autodesk Fusion (Fusion 360) with the person, from a Python build script, with cad-apprentice's workflow, rules and library. Use for any Fusion 360 task, and for any CAD, 3D model or 3D-print design task that names no program. It checks the person's saved choice and hands OpenSCAD work to the cad-apprentice-openscad skill. Its sibling skills cover getting started, setup, the parameter test, print prep, the viewer and its notes, gallery pictures, fixing a failed run and the clean audit. For OpenSCAD or a .scad file, use the cad-apprentice-openscad skill.
---

# cad-apprentice: CAD in Autodesk Fusion

Each design here follows cad-apprentice's workflow, rules and library.
You design parts with the person from a Python build script. Fusion and the kit run on the person's
Mac, so you need a shell and Python there.

## Which program

When the request names Fusion, stay here. When it names OpenSCAD or a `.scad` file, use the
cad-apprentice-openscad skill. When it names neither, run `python3 <kit>/tools/cad.py` (Find the
kit is below):

- **choice: fusion** — stay here.
- **choice: openscad** — use the cad-apprentice-openscad skill.
- **choice: both** — ask the person which to use for this design.
- **choice: not set** — use the cad-apprentice-setup skill's Pick the program first.

## Speed

Full rules: `fusion/rules.md` § Speed, at the top of the rules. A step over its limit gets fixed at
once; the tuning under the limit waits for the parameter test.

- **Every step has a 2 s limit.** A step over it stops the run, with "X: over its time limit".
  Moving the timeline marker isn't counted. On a slow computer, raise it for the whole script with
  `Builder(..., step_seconds=N)`.
- **Review a step over its limit at once.** Read § Speed again and the rules it points to, and look
  for a quick way to make the step cheaper before any other work.
- **More time only when there is no faster way:** `with b.allow(seconds, why):`, as little as it
  needs, with `why` saying what makes it slow.
- **In the parameter test stage, look at the slowest step.** The log's `slowest step:` line names it.
  Over half the step limit, look for a faster way even under its limit.

## Find the kit

The kit is the folder this skill came in: `${CLAUDE_PLUGIN_ROOT}`. If that shows as a name, not a
folder, the kit is two folders up from this file (`skills/cad-apprentice/SKILL.md`). If the person's
guidelines name their own copy of the kit, use that copy instead. The docs write the kit's folder as
`<kit>`; put the real folder in its place.

A folder is the kit only if it has `fusion/tools/fusion_outputs.py`. Some installers copy the
skills alone, without the kit (for example `npx skills add`). If the folder above isn't the kit:

1. Read `~/Library/Application Support/cad-apprentice/kit.txt`. If it names a folder that is the
   kit, use it. Setup, the installer and a download write it.
2. If not, tell the person the skills came without the kit, the folder with the rules, library and
   tools they need. Ask to download it from https://github.com/heavior/cad-apprentice and where to
   put it (`~/cad-apprentice` if they don't mind). Only with their OK:
   `git clone https://github.com/heavior/cad-apprentice <folder>`, then put it on the newest
   release: `git -C <folder> tag --list 'v*' --sort=-v:refname` names it first, and
   `git -C <folder> checkout <that tag>` takes it. Write the folder's full path, with `~` expanded,
   as one line, to `~/Library/Application Support/cad-apprentice/kit.txt` (make its folder if
   needed), so the next session finds it. If that's blocked, give the person the command to run in
   Terminal. An installed plugin carries the kit, so this is only for skills that came without it.
   Then go back to the skill that sent you here, or use the cad-apprentice-setup skill if none did.

- **Once per session,** check that Fusion uses this kit:
  `python3 <kit>/fusion/tools/fusion_outputs.py setup --check`. It changes nothing. If it says
  Fusion isn't set up for this kit (the first time, or after the plugin was updated and moved),
  use the cad-apprentice-setup skill.
- **A Fusion command stops with "Operation not permitted"** or a permission error: it writes in
  Fusion's and the kit's folders outside the project, or runs `osascript` or `pgrep`. Ask the person
  to allow it, and name what it needs from SETUP.md's "Permissions needed for Fusion".
- **Never update the kit yourself.** The kit changes only when the person updates it the way they
  installed it. If they ask how, point them to [How to start](../../README.md#how-to-start).

## Read before any CAD work

In the kit folder, read in this order:

1. `README.md`: what the kit does and how a design goes.
2. `fusion/lib/README.md`, before you write or change any script: how a build script is built, every
   step type, how a run works and how to read a failed one.
3. `rules.md`: the index of the rules, the ones that win when two pull apart, and which file to
   read for what.
4. The shared rules, for every CAD job: `rules/basics.md`, `rules/design.md`, `rules/testing.md` and
   `rules/project-doc.md`. Follow them. Add `rules/printing.md` only when the part will be 3D printed
   (rule DESIGN-18 says to ask when that isn't settled).
5. `fusion/rules.md`: the Fusion rules. Follow them. They cover speed, sketches, the timeline, build
   scripts and running them.
6. Picking up an existing design: its `README.md`, `decisions.md` and script first (rule DOC-7).
7. Once a design is approved for printing, use the cad-apprentice-print skill. Before publishing it,
   ask for a clean audit by the cad-apprentice-auditor agent, or with the cad-apprentice-audit skill
   where your app can't start that agent (`rules/audit.md`).

Give a project folder as a full path. Keep the person's design projects outside the kit folder.

The `demos/` are full design projects made with the kit. You don't need to read them to work.

## The other skills

- **cad-apprentice-openscad:** design in OpenSCAD instead of Fusion, as one `.scad` file. Use it for
  any `.scad` design, or one meant for a Customize page on MakerWorld or Thingiverse.
- **cad-apprentice-start:** getting started, with the setup check, how a design goes and a first
  design with a guided example. Use it right after installing.
- **cad-apprentice-setup:** set up the kit for Fusion or OpenSCAD (BOSL2, `scad.py`), or check that
  it still works.
- **cad-apprentice-test:** run the parameter test and fix what fails.
- **cad-apprentice-print:** get an approved design ready to 3D print.
- **cad-apprentice-fix:** find and fix why a run failed or never started.
- **cad-apprentice-viewer:** open the 3D viewer, so the person can see, turn, measure and draw notes
  on the design, and hear their notes. Use it for "show me", a preview, or any note from the viewer.
- **cad-apprentice-pictures:** take gallery pictures and close-ups of a finished design.
- **cad-apprentice-research:** research a real object before modelling it: sources ranked by
  trust, pictures and video frames, sizes, and a numbered list of parts and features, as the spec
  a builder starts from. While modelling, ask it for another round on named items the spec
  doesn't settle rather than guessing.
- **cad-apprentice-audit:** the clean audit of a finished design, where your app can't start the
  cad-apprentice-auditor agent.

## Start and run a design

- **Start a new design with `new`:**
  `python3 <kit>/fusion/tools/fusion_outputs.py new NAME PROJECT_DIR --doc "Design name"`.
  It writes the entry file, its manifest and a starter `build.py` (a rounded block with every mode)
  into `PROJECT_DIR/scripts/fusion/NAME/`, and copies the entry file into Fusion's Scripts folder.
  Then replace the block with the real design.
- **A part made from scratch** (no real object to copy) starts on its design page, not in research
  (rule BASIC-2): the person's pictures in `design/from-you/` and their words in `design/brief.md`,
  your sketches with a caption each in `design/sketches/`. Check it with
  `python3 <kit>/tools/design_page.py PROJECT_DIR` and show it in the viewer, at `/design`. The
  first build waits until it passes and the person says the sketches are right.
- **Run designs with the runner,** in a background shell:
  `python3 <kit>/fusion/tools/fusion_outputs.py run NAME --mode saved`. It checks the
  script first and stops on a problem. `collect` copies the pictures and STLs into the project.
  Every tool and its options: `fusion/tools/README.md`.
- **Clean up after every run, pass or fail** (rule FUSION-13). Test tabs left open pile up until
  Fusion runs out of memory. The runner closes, unsaved, every tab a run opened and never saved, and
  `run` lists them. If it says a tab could not be closed, close it unsaved before the next run. Never
  close a tab the person opened or saved.

## Show the design in the viewer

The viewer lets the person turn the model in the browser and send you notes drawn on pictures of
it. It is the person's best tool for feedback, so every design uses it, along with the pictures
(rule BASIC-4): open it with the first round without being asked. "Show me", "a preview" or "let
me see it" means the viewer, with the pictures. **Use the
[cad-apprentice-viewer](../cad-apprentice-viewer/SKILL.md) skill for all of it:** opening the
viewer, naming and coloring the parts, hearing the person's notes, Customizer notes and offline
use. Open it with the first round, and listen for notes from then on.

## How a design goes

Follow the workflow in the kit's README.md and the rules:

1. Show your understanding first: a picture of the idea and your questions, before any CAD. When
   the part works with real objects, name the ones you'll model beside it and the sizes you need
   them to measure or confirm (rules DESIGN-27, DESIGN-28).
2. After the person confirms, start the design with `fusion_outputs.py new` and build it.
3. Iterate with pictures and the viewer, both every round. Each iteration is a saved version.
   The person watches the work live: after each improvement, a run (in the background) and
   `collect` bring the new STLs to the viewer, not only at the end (rule BASIC-4).
   Until the person approves the shape, a round is a build at the defaults, plus at most a quick
   check of the changed parameter across a narrow range (rule TEST-4).
   Keep the person's own edits.
   Build each part as the real thing it is, and fix a note through that part's own definition (rule
   DESIGN-43). Before a round goes out, look at it from every side, below and inside, as the person
   will; `uv run --with numpy --with scipy --with pillow python3 <kit>/tools/holes.py` on the
   viewer's STLs finds the gaps you can see through (rule TEST-8). A note is fixed where the person
   drew it, and a part they approved stays as it was (rules BASIC-11, BASIC-12).
   Plan the notes before building, grouped by part, and keep each part's note history (rules
   BASIC-13, BASIC-14). A large model is a skeleton and a component per part (rule DESIGN-44); what
   the parts must never enter is one keep-out body (rule DESIGN-45). After a session of work over 45
   minutes, find where the time went and make the next session faster (rule BASIC-15).
4. When the person asks for the parameter test, use the cad-apprentice-test skill.

A model of a real object is run like a software project (rule DESIGN-30): research, make sense of
the object and trace its photos into a shape spec before any modelling (the cad-apprentice-research
skill, § Trace the shape and § Read the surface), build one task at a time with its photos checked
as it lands, and the full test of every photo at the end (rule DESIGN-41). The first build is
already the accurate, smooth final shape, never a low-fidelity draft; every round shows overlays on
the square-on photos; and an agent that hands the build to another checks the first overlay itself
(rules DESIGN-30 to DESIGN-37). After each change to a part, its render goes beside its photos on
the research page, with the time (the research skill, § The model beside the photos), so the person
confirms the parts one by one.

**Markings are decals, not bodies** (rule DESIGN-38): paint, stickers, numbers, stripes, logos,
text painted or stuck on the object, flat screens and instrument faces are SVG files (or PNG) in `decals/`, text as paths,
placed in `decals.json` (`viewer/README.md`, "Decals"), never thin colored bodies. Find each one's
`at`, `normal` and `up` with `python3 <kit>/tools/decals.py place STL --from X,Y,Z --dir DX,DY,DZ`,
where STL is the part's file as `view.json` names it (`stl/view/<part>.stl` in OpenSCAD). Raised or
engraved marks, seams, panel lines and rivets are geometry; when the person asks for the object in
colored pieces, those pieces are parts.

## Evolving the library

The library grows with each design. When a design needs something the library lacks, it belongs in
the library, in the person's own copy of the kit.

- **An installed plugin is read-only.** An update replaces its folder, so a change there would be
  lost. Write the new step or helper in the design's own script for now, tell the person, and offer
  to send it to the kit as `CONTRIBUTING.md` says. Change the library itself only in a copy of the
  kit the person works on, named in their guidelines.

- **What goes in:** a new step type, a helper or a check that other designs can use as is, with no
  project-specific details. Everything project-specific (shapes, sizes, names) stays in the design's
  own script.
- **A new step type:** follow Adding a step type in `fusion/lib/README.md`. In short: put every value
  it sets in `spec`, raise on any refusal, add it to precheck's
  `STEPS`, add a test and run it through the runner, and list it in both READMEs.
- **A change to existing library code:** run the library tests through the runner before you call it
  done (`fusion/tests/README.md`). Never test library changes on a person's saved design.
- **A run that cost time in a new way:** add the fix to Faster iterations in `fusion/lib/README.md`,
  in the person's own copy of the kit.

To send a library change to the kit, follow `CONTRIBUTING.md`.
