---
name: cad-apprentice-test
description: Run the parameter test on a cad-apprentice design in Autodesk Fusion (Fusion 360) or OpenSCAD and fix what fails. It sets each parameter across its range, checks the design still builds, then checks it comes back the same. Use when the person asks to test a design, check it holds up at every slider value, or test some of its parameters. For a run that fails outside the test, use the cad-apprentice-fix skill.
---

# Test a design

Find the kit as the cad-apprentice skill's [Find the kit](../cad-apprentice/SKILL.md#find-the-kit)
says. If it isn't set up yet, use the cad-apprentice-setup skill first.

## Read first

In the kit folder:

1. `README.md` § Fully parametric, tested design: what the test does and how the person asks for it.
2. `fusion/lib/README.md` § The parameter test: ranges, the stages, and the modes that pick them.
3. `rules/testing.md` and `fusion/rules.md`, before you change the design. Follow them.

## Run it

- Run it in a background shell. A full test can take a while:
  `python3 <kit>/fusion/tools/fusion_outputs.py run NAME --mode check`.
- For some parameters only: `--mode check:width,height`.
- Random sets only after the first three stages pass, and only when the person asks:
  `--mode check:random=50`.

## When it fails

Look up the log's last lines in `fusion/lib/README.md` § When a run fails.

- A value a person would reasonably pick must work: fix the design for it.
- For an edge case no one will use, narrow the range instead of making the design more complex.
- Never narrow a range the person set without asking.
- After a fix, rerun only what failed: in Fusion `--mode check:<the failing parameters>`; in
  OpenSCAD `scad_run.py <name>.scad stl -D name=value ...` with the failing set's values (its
  `TRIAL FAILED` line lists them). Run the whole test once more after the last fix of a batch, not
  after each one: a full test is the slowest step there is. Show the person what you chose with the
  next iteration.

## OpenSCAD

The same stages and log words. Read `openscad/quick.md` instead of the Fusion files; look up a log
line in `openscad/README.md` § When a run fails, and a rule ID in `openscad/rules.md`.

- `python3 <kit>/openscad/tools/scad_run.py <name>.scad check`, in a background shell.
- Some parameters only: `check:width,height`. Random sets, when the person asks:
  `check:random=50`. The night test: `night`.
- The log is `out/run.log`, the trials' details included (`out/trials.log` only when `scad_trials.py` runs alone). Each failed trial prints the
  OpenSCAD command that repeats it.
- Between fixes, add `--no-pictures`: the checks and the test run, the pictures don't. The last run
  before you show the person draws them.
- **A flat part, one outline extruded:** test the outline in 2D first. Write a small file that draws
  the 2D outline and export it as `.svg` for each mix of values (it takes well under a second); in
  the kit's test, 40 mixes took 7 s. Fix what that finds, then run `check`.
- After it passes, run `project_doc.py <name>.scad` so the project document's Tests section shows it.
