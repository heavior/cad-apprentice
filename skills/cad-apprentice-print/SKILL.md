---
name: cad-apprentice-print
description: Get a finished cad-apprentice design in Autodesk Fusion (Fusion 360) or OpenSCAD ready to 3D print. Picks the printable parts, exports STLs, gives each part a filament, and builds or updates the .3mf print project for the person's slicer (Bambu Studio, OrcaSlicer and others). Use when the person approves a design for printing, or asks for STLs, a 3MF project or test prints. To change the design, use the cad-apprentice skill.
---

# Get a design ready to print

Find the kit as the cad-apprentice skill's [Find the kit](../cad-apprentice/SKILL.md#find-the-kit)
says. If it isn't set up yet, use the cad-apprentice-setup skill first.

Read `rules/printing.md` (design for printing) and `3dprinting/rules.md` (the print project steps) in
the kit folder and follow them. In short:

- **The person sees the design first.** Show pictures of the finished design and wait for their OK
  before any STL, `.3mf` or test-print offer. Both `.3mf` scripts refuse to run without
  `--approved "<their words>"`.
- **One STL per printable part,** each with a filament chosen by its job or its color. A multicolor
  part is one STL per color, joined in the `.3mf` with `--object` and `--filament`. Write the
  choice down in the project README.
- **After the first build, update the `.3mf`, never rebuild it.** The person's own settings in the
  slicer must survive a new design iteration.
- **Seams:** decide for each part whether the seam needs a place of its own, such as the back of a show
  part. Paint it with `--seams` when the place is clear, ask when it isn't (rule BAMBU-20).
- **Print settings through `settings_3mf.py`** (rule BAMBU-8), never by editing
  `project_settings.config`: a setting not marked changed from the preset goes back to the preset
  when Bambu Studio opens the file.
- **Which slicer:** `python3 <kit>/3dprinting/slicer.py` lists the slicers on the Mac and the saved
  pick; the rules' "Which slicer" section says when to ask.
- **Do it all from the shell.** Open the `.3mf` once at the end with
  `python3 <kit>/3dprinting/slicer.py --open <file>`, so the person can look (without the kit's
  scripts: `open -a "<slicer app>" <file>`). They send it to the printer themselves.

The 3MF tools are listed in `fusion/tools/README.md` § 3MF tools.

## The viewer

When the person asks to see the design, or has the viewer open (or a note from it), use the
[cad-apprentice-viewer](../cad-apprentice-viewer/SKILL.md) skill: it opens the viewer and hears the
notes they leave there. Read what they left before you export or build the print project.

## OpenSCAD

- `python3 <kit>/openscad/tools/scad_run.py <name>.scad stl` writes one STL per part and one per
  color in `stl/`, checks them, and prints the `build_3mf.py` command for the `.3mf` print project.
  Run it with the person's words in `--approved`. It renders at print detail (`$fa = 1; $fs = 0.1`,
  so a large circle gets 360 sides, not the round's 60), and a round after it writes coarse STLs
  again: build the `.3mf` right after `stl`, never from a round's STLs.
- The filaments are the design's `colors` list. A part that prints as more than one piece is in
  its `pieces` list.
