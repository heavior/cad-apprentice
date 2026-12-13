---
name: cad-apprentice-setup
description: Set up cad-apprentice for Autodesk Fusion (Fusion 360) or OpenSCAD on the person's computer, or check that it still works. It checks everything the kit needs in one report (python3, git, Pillow, Fusion, OpenSCAD and BOSL2, slicers, the viewer's offline copies), asks once and fixes the list. It asks the person which program to use and saves the choice. For Fusion it points Fusion at the kit, adds the runner add-in to Fusion and checks that the runner answers; for OpenSCAD it checks OpenSCAD (and BOSL2, which a design needs only when it includes it) with `scad.py`. Use when the person asks to set up or check cad-apprentice, or when another cad-apprentice skill finds Fusion isn't set up for the kit. To get started (the check, how a design goes and a first design), use the cad-apprentice-start skill; to design a part, the cad-apprentice skill.
---

# Set up cad-apprentice

The CAD program and the kit run on the person's Mac, so you need a shell and Python there.

## Check everything, then fix it all at once

1. **Find the kit,** as the cad-apprentice skill's [Find the kit](../cad-apprentice/SKILL.md#find-the-kit)
   says.
2. **Check:** `python3 <kit>/tools/check.py`. It reports python3, git, Pillow, Fusion (and whether
   Fusion uses this kit), OpenSCAD with its backend and BOSL2, the slicers, the viewer's offline
   copies and the saved choice of program. It ends with "to fix:", one line per thing with its fix,
   or "nothing to fix". It changes nothing.
3. **Pick the program,** if the report says `choice: not set`, before anything else: see below.
   Then run the check again: what needs fixing depends on the choice.
4. **Show the person the report and the list, and ask once** whether to fix it all. Say in a few
   words what each fix does, above all the Fusion setup, which adds an add-in to Fusion. Lines marked
   "(optional)" are their pick. On their yes, do the whole list; leave out what they said no to.
   Install nothing they didn't agree to. How to do each fix is in the sections below. Something
   only the person can do, like installing Fusion, goes in one short note at the end.
5. **Check again** with `tools/check.py`. After a Fusion setup, ask the person to restart Fusion
   first. Then run each program's own check below. Tell the person what you set up and whether the
   checks passed. Then offer to start a design, unless the cad-apprentice-start skill sent you here:
   go back to it instead.

## Pick the program

1. **Ask the person which to use,** unless they named one in this request: Fusion, OpenSCAD or both.
   A request that still says `[OpenSCAD | Fusion 360]`, copied from the README as it is, names
   none: ask.
   Say what the report found. In one line each: Fusion is professional CAD software, where the kit
   is about speed and a tidy design you can keep editing by hand; OpenSCAD is free, the design is a
   script, and the kit is about a design that explains itself and a Customize page on MakerWorld or
   Thingiverse. If one isn't installed, say so: OpenSCAD's needs are in `openscad/README.md` § What
   you need, and Fusion comes from Autodesk. Off a Mac, say the kit runs Fusion on a Mac only.
2. **Save the answer:** `python3 <kit>/tools/cad.py --use fusion` (or `openscad`, or `both`). The
   design skills read it when a request names no program. With `both`, they ask once per design.
   If it prints `not saved:` (as under an agent's command limits), use the answer for this session and give the
   person, once, the command it printed, to run in Terminal themselves, or to approve when you run it.

## Fusion

How to do the Fusion fix from the list, and its check.

1. **Read the kit's `SETUP.md`.** It says what setup writes and where.
2. **What setup does,** to say when you ask (step 4 above): it writes the kit's folder to
   `~/Library/Application Support/cad-apprentice/kit.txt` and copies the runner add-in into Fusion's
   AddIns folder as `CadApprenticeRunner`. The add-in starts with Fusion and runs the Python files
   that requests in `~/Library/Application Support/cad-apprentice/run/requests/` name.
3. **Run setup:** `python3 <kit>/fusion/tools/fusion_outputs.py setup`. If it says an older add-in
   is in the AddIns folder, tell the person. If it stops with "Operation not permitted" or a
   permission error, your agent app keeps commands from writing outside the project: ask the person
   to allow the command, and name the folders from SETUP.md's "Permissions needed for Fusion".
4. **Ask the person to restart Fusion,** so the add-in loads the kit.
5. **Check the runner with `tests/ping.py`.** The request and where its result lands are in
   `fusion/tests/README.md`. It changes nothing.

## OpenSCAD

How to do the OpenSCAD fixes from the list, and its check. Nothing is installed inside OpenSCAD,
so there is no add-in.

1. **Installing,** when the list has it: take the tested versions `openscad/README.md` § What you
   need names (OpenSCAD 2026.10.11 checked against the kit's checksum, BOSL2 tag v2.0.791, in a library
   folder). A newer one the person already has, or updates to later, is fine: don't replace it.
   BOSL2 is needed only by a design that includes it.
2. **Check it renders:** copy `<kit>/openscad/template/design.scad` into a scratch folder and run
   `python3 <kit>/openscad/tools/scad_run.py design.scad`. Its log ends in `DONE`.
