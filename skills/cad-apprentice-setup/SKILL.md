---
name: cad-apprentice-setup
description: Set up cad-apprentice for Autodesk Fusion (Fusion 360) or OpenSCAD on the person's computer, or check that it still works. It finds which of the two is installed, asks the person which to use and saves the choice. For Fusion it points Fusion at the kit, adds the runner add-in to Fusion and checks that the runner answers; for OpenSCAD it checks OpenSCAD (and BOSL2, which a design needs only when it includes it) with `scad.py`. Use when the person asks to set up or check cad-apprentice, or when another cad-apprentice skill finds Fusion isn't set up for the kit. To design a part, use the cad-apprentice skill.
---

# Set up cad-apprentice

The CAD program and the kit run on the person's Mac, so you need a shell and Python there.

## Pick the program

1. **Find the kit,** as the cad-apprentice skill's [Find the kit](../cad-apprentice/SKILL.md#find-the-kit)
   says.
2. **See what is installed:** `python3 <kit>/tools/cad.py`. It names the Fusion app and the
   OpenSCAD the tools would run, or says one isn't found, and shows the saved choice. It changes
   nothing.
3. **Ask the person which to use,** unless they named one in this request: Fusion, OpenSCAD or both.
   A request that still says `[OpenSCAD | Fusion 360]`, copied from the README as it is, names
   none: ask.
   Say what you found. In one line each: Fusion is professional CAD software, where the kit is about
   speed and a tidy design you can keep editing by hand; OpenSCAD is free, the design is a script,
   and the kit is about a design that explains itself and a Customize page on MakerWorld or
   Thingiverse. If one isn't installed, say so: OpenSCAD's needs are in `openscad/README.md` § What
   you need, and Fusion comes from Autodesk. Installing is their call.
4. **Save the answer:** `python3 <kit>/tools/cad.py --use fusion` (or `openscad`, or `both`). The
   design skills read it when a request names no program. With `both`, they ask once per design.
   If it prints `not saved:` (as under an agent's command limits), use the answer for this session and give the
   person, once, the command it printed, to run in Terminal or approve when you ask.
5. **Set up each program they picked,** below. Then tell the person what you set up and whether the
   checks passed, and offer to start a design.

## Fusion

1. **Read the kit's `SETUP.md`.** It says what setup writes and where.
2. **Tell the person what setup does, and ask first.** It writes the kit's folder to
   `~/Library/Application Support/cad-apprentice/kit.txt` and copies the runner add-in into Fusion's
   AddIns folder as `CadApprenticeRunner`. The add-in starts with Fusion and runs the Python files
   that requests in `~/Library/Application Support/cad-apprentice/run/requests/` name. Go on only on
   their yes.
3. **Run setup:** `python3 <kit>/fusion/tools/fusion_outputs.py setup`. If it says an older add-in
   is in the AddIns folder, tell the person. If it stops with "Operation not permitted" or a
   permission error, your agent app keeps commands from writing outside the project: ask the person
   to allow the command, and name the folders from the README's "Permissions needed for Fusion".
4. **Ask the person to restart Fusion,** so the add-in loads the kit.
5. **Check the runner with `tests/ping.py`.** The request and where its result lands are in
   `fusion/tests/README.md`. It changes nothing.

## OpenSCAD

Nothing is installed inside OpenSCAD, so there is no add-in and nothing to ask first.

1. **Check it:** `python3 <kit>/openscad/tools/scad.py`. It names OpenSCAD, its version, its
   backend and BOSL2. BOSL2 is needed only by a design that includes it.
2. **If something is missing,** tell the person what and how to get it, as `openscad/README.md`
   § What you need says: an OpenSCAD build with the Manifold backend and Pillow, plus BOSL2 in a
   library folder when a design includes it. Installing is the person's call: ask before you install anything.
   When you install OpenSCAD or BOSL2, take the tested versions that README names (OpenSCAD
   2026.10.11 checked against its checksum, BOSL2 tag v2.0.791). A newer one the person already
   has, or updates to later, is fine: don't replace it.
3. **Check it renders:** copy `<kit>/openscad/template/design.scad` into a scratch folder and run
   `python3 <kit>/openscad/tools/scad_run.py design.scad`. Its log ends in `DONE`.
