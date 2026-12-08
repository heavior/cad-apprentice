---
name: cad-apprentice
description: Design parts in Autodesk Fusion (Fusion 360) with the person, from a Python build script, with cad-apprentice's workflow, rules and library. Use for any CAD, Fusion 360, 3D model or 3D-print design task. Its sibling skills cover setup, the parameter test, print prep, gallery pictures and fixing a failed run.
---

# cad-apprentice: CAD in Autodesk Fusion

Every CAD and Fusion 360 task uses cad-apprentice: its design workflow, its rules and its library.
You design parts with the person from a Python build script. Fusion and the kit run on the person's
Mac, so you need a shell and Python there.

## Speed comes first

Full rules: `fusion/rules.md` § Speed, at the top of the rules.

- **Every step has a 2 s limit.** A step over it stops the run, with "X: over its time limit".
  Moving the timeline marker isn't counted. On a slow computer, raise it for the whole script with
  `Builder(..., step_seconds=N)`.
- **Review a step over its limit at once.** Read § Speed again and the rules it points to, and look
  for a quick way to make the step cheaper before any other work.
- **More time only when there is no faster way:** `with b.allow(seconds, why):`, as little as it
  needs, with `why` saying what makes it slow.
- **Look at the slowest step after every run.** The log's `slowest step:` line names it. Over half
  the step limit, look for a faster way even under its limit.

## Find the kit

The kit is the folder this skill came in: `${CLAUDE_PLUGIN_ROOT}`. If that shows as a name, not a
folder, the kit is two folders up from this file (`skills/cad-apprentice/SKILL.md`). If the person's
guidelines name their own copy of the kit, use that copy instead. The docs write the kit's folder as
`<kit>`; put the real folder in its place.

A folder is the kit only if it has `fusion/tools/fusion_outputs.py`. Some installers copy the
skills alone, without the kit (for example `npx skills add`). If the folder above isn't the kit:

1. Read `~/Library/Application Support/cad-apprentice/kit.txt`. If it names a folder that is the
   kit, use it. Setup writes it.
2. If not, tell the person the skills came without the kit, the folder with the rules, library and
   tools they need. Ask to download it from https://github.com/heavior/cad-apprentice and where to
   put it (`~/cad-apprentice` if they don't mind). Only with their OK:
   `git clone https://github.com/heavior/cad-apprentice <folder>`. Then use the cad-apprentice-setup skill.

- **Once per session,** check that Fusion uses this kit:
  `python3 <kit>/fusion/tools/fusion_outputs.py setup --check`. It changes nothing. If it says
  Fusion isn't set up for this kit (the first time, or after the plugin was updated and moved),
  use the cad-apprentice-setup skill.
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
   ask for a clean audit by the cad-apprentice-auditor agent (`rules/audit.md`).

Give a project folder as a full path. Keep the person's design projects outside the kit folder.

The `demos/` are full design projects made with the kit. You don't need to read them to work.

## The other skills

- **cad-apprentice-setup:** set up the kit for Fusion, or check that it still works. Use it before the first design.
- **cad-apprentice-test:** run the parameter test and fix what fails.
- **cad-apprentice-print:** get an approved design ready to 3D print.
- **cad-apprentice-fix:** find and fix why a run failed or never started.
- **cad-apprentice-pictures:** take gallery pictures and close-ups of a finished design.

## Start and run a design

- **Start a new design with `new`:**
  `python3 <kit>/fusion/tools/fusion_outputs.py new NAME PROJECT_DIR --doc "Design name"`.
  It writes the entry file, its manifest and a starter `build.py` (a rounded block with every mode)
  into `PROJECT_DIR/scripts/fusion/NAME/`, and copies the entry file into Fusion's Scripts folder.
  Then replace the block with the real design.
- **Run designs with the runner,** in a background shell:
  `python3 <kit>/fusion/tools/fusion_outputs.py run NAME --mode saved`. It checks the
  script first and stops on a problem. `collect` copies the pictures and STLs into the project.
  Every tool and its options: `fusion/tools/README.md`.

## How a design goes

Follow the workflow in the kit's README.md and the rules:

1. Show your understanding first: a picture of the idea and your questions, before any CAD.
2. After the person confirms, start the design with `fusion_outputs.py new` and build it.
3. Iterate with pictures. Each iteration is a saved version. Keep the person's own edits.
4. When the person asks for the parameter test, use the cad-apprentice-test skill.

## Evolving the library

The library grows with each design. When a design needs something the library lacks, it belongs in
the library, not in the design script.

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
- **A run that cost time in a new way:** add the fix to Faster iterations in `fusion/lib/README.md`.

To send a library change to the kit, follow `CONTRIBUTING.md`.
