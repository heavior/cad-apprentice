# OpenSCAD with the kit, on one page

The only page to read before an OpenSCAD design. Build the design your own way; the kit's tools
check what you build. The full rules ([rules.md](rules.md), SCAD-1 to SCAD-34) are for looking up a
rule ID that a tool names, not for reading first. Where each number below comes from:
[sources/openscad.md](../sources/openscad.md).

## What your file needs, so the tools can split and check it

1. **Parameters at the top, before the first module or `{`,** in tabs (`/* [Size] */`). Each one a
   plain number or word, with a comment line above it (its help text) and its range after it:
   `wall = 2.4; // [1.6:0.2:4]`. A sum like `12 + 0.5` never reaches the Customizer. Details a
   person may tune go in visible tabs named "(optional)" after the favorites (rule SCAD-1); only the
   kit's switches and fixed values go in `/* [Hidden] */`, each with `// range low:step:high` (the
   parameter test tries it) or `// fixed-ok: why` (it leaves it alone). Fits a person sets from a test print (a gap around a
   cable, a squeeze, a clearance) are favorites in a `/* [Fit] */` tab after the others, never Hidden.
2. **The kit's switches in the Hidden tab,** copied as they are:

   ```
   part = "all";                                  // which part to render
   parts = ["clip"];                              // every printable part
   colors = [["clip", ["white"]]];                // each part's filaments
   $color_only = "";
   $part_only = "";
   module paint(c) if ($color_only == "" || $color_only == c) color(c) children();
   module in_part(p) if (part == p || (part == "all" && ($part_only == "" || $part_only == p))) children();
   ```

   Draw each part inside `in_part("name")` and each color inside `paint("color")`; never call
   `color()` anywhere else. With `part = "all"` the parts lie side by side, flat side down. Add
   `pieces = [["name", 2]];` for a part meant to print as 2 bodies. When the request says a person
   picks or exports parts one at a time, move `part` to a visible tab as
   `part = "all"; // [all, towers, deck]`.
3. **`$fa = 6; $fs = 0.4;` at the top,** not a big `$fn`.
4. **An `assert()` for each relation that must hold at every slider value,** with a message that
   names the values. **`echo("WALL", "name", mm)` for each thin wall,** so the log can flag it.

[template/design.scad](template/design.scad) is a working example of all four.

A part that moves stands on a `hinge()` or a `slide()`, with one driver for each mechanism: paste
[template/joints.scad](template/joints.scad) whole after the Hidden tab's values (rule SCAD-34).

## Traps the kit measured

- **Speed decides how long every check takes.** The parameter test renders each part once per set
  (dozens to a couple hundred sets in `check`, 175 plus 12 random for the 3-part bridge demo, and 200 more in `night`), so keep each part under about 2 s. OpenSCAD's own `offset()`, `hull()` and
  extrudes: 0.1 s for a cable clip. BOSL2's point-list functions (`offset()`, `union()` on regions,
  `offset_sweep()`) for the same clip: 10.4 s. No `minkowski()` (0.07 s to 3.5 s in a test). Round a
  flat outline with `offset(r = R) offset(delta = -R)`, then extrude. Use BOSL2 only for what
  OpenSCAD lacks: threads, gears, rounded 3D edges. BOSL2 threads count the gap in four different
  ways; a nut gets none until `$slop` is set (rule SCAD-33).
- **Binary STL breaks meshes that look fine.** Two faces a hair apart (1e-9 mm) in OpenSCAD's
  output merge when saved as 32-bit numbers, and their edges break. Faces that only touch do the
  same: make a cutter poke through by `eps = 0.01` on each open side, and make bodies that join
  overlap by `eps`. The kit tests every part as binary STL. A sliver triangle that only falls flat,
  where two faces cross at a shallow angle, is left out of the file, as a slicer would, and logged
  as `slivers`: OpenSCAD's own export and a Customize site's STL keep it.
- **An unknown name is only a warning,** and the run still writes a wrong shape. The tools run with
  `--hardwarnings`, so every warning fails; don't call OpenSCAD around them.
- **A name assigned twice keeps its last value everywhere in the scope,** and a value set inside
  `if () { }` never leaves the braces: write `h = tall ? 20 : 10;`.
- **A circle is a polygon inside the true circle,** so a hole comes out small:
  `r = r_true / cos(180 / n)` for `n` sides.
- **Choices are dropdowns of words** (`style = "round"; // [round, square]`, `// [yes, no]`), so
  the Customize sites show them.
- **`!`, `*` and `%` change what gets exported.** The check stops on them.
- **Hulls of a few slabs look low-poly on a curved body.** A plane's fuselage built as hulls of
  ovals with 48 sides showed facets and steps in the viewer (a jet trainer, 2026-12-17). Loft it instead:
  one `polyhedron()` through 100 or more sections of 96 or more points, the stations smoothed
  between with a spline, and the same for wings with an airfoil and a rounded tip (rule DESIGN-34).
  It renders fast with `--backend=manifold`.

## The tools

All in `<kit>/openscad/tools/`, all with `python3`. Run the slow ones in a background shell and let
it tell you when it ends. Don't wait in `sleep` loops: write the README meanwhile.

| Command | What it does, what it writes |
|---|---|
| `scad_run.py <f>.scad` | A round, about 30 s for the 3-part bridge demo: the check, every part to `stl/<part>.stl` and, for a part with more than one color, `stl/<part>_<color>.stl` (binary STL, what slicers use), mesh checks, the hinge test for a design with moving parts, pictures in `pictures/` (iso, front, top, side, with a scale bar), `view.json` for the viewer. The log is `out/run.log`; its last line is `DONE` or `CHECK FAILED` |
| `scad_run.py <f>.scad -D name=value` | The same at other values, without changing the file. Strings: `-D 'part="lid"'` |
| `scad_pictures.py <f>.scad <dir> --views iso -D name=value` | One picture, to try a change before a round: quicker than a round, since it draws one view. Final pictures come from the round (rule SCAD-21) |
| `scad_run.py <f>.scad check` | The parameter test: each range's ends and steps (not a driver of moving parts: the hinge test moves it), all low, all high, each one against the rest, and 12 random sets (seed 1, half between the slider steps, except whole-number parameters). Run it before you call a design done |
| `scad_run.py <f>.scad night` | `check` plus 200 random sets (15-minute limit), half of them between the slider steps (not for whole numbers) |
| `scad_run.py <f>.scad live:box,lid` | Only these parts' STLs for the viewer, no checks or pictures: after each improvement, in the background, so the person watches the work live (rule BASIC-4). Plain `live` redraws every part and `view.json` |
| `scad_run.py <f>.scad hinges` | For a design with moving parts: the round's hinge test at more poses, 9 inside each driver's range and each pair on a 3 × 3 grid. Run it after changing a moving part, before you call the design done (rule SCAD-34) |
| `scad_run.py <f>.scad changed` | Lines changed since the last round that passed: the person's own edits, which you keep |
| `project_doc.py <f>.scad` | Writes `README.md` from the file and the last runs; prints the blocks left "to write by hand" |

**Reading the log.** Each failure has its own line above `CHECK FAILED`; the table in
[README.md § When a run fails](README.md#when-a-run-fails) says what each means. The ones you'll
meet most:

- `TRIAL FAILED: <values>` and `try it: openscad ...`: a set of values that breaks the design.
  After a fix, rerun only that set with its `-D` values, and the whole `check` once after the last
  fix. Add `--no-pictures` between fixes.
- `RANGE TOO WIDE: name works from A to B`: fix the design for values a person would pick, or
  narrow the range.
- `THIN (under 0.4 mm)`: a `WALL` echo under the nozzle width.
- `fit: A and B press … as designed`: a declared fit holds. A fit that `no longer press`es in is a
  problem: put its squeeze back, never clear a fit to pass (rule DESIGN-29).
- `THIN (measured, under 0.32 mm)`: a spot on the part's mesh that thin, echo or not. The README's
  Printing table gives these measured sizes; never claim a minimum size by hand.
- `near the nozzle (measured, 0.32 to 0.40 mm)`: spots under the nozzle width but over the THIN
  limit. Look at them; a 0.4 mm round rod lands here too, so they don't fail the round.
- `parts X and Y share N mm³`: one part sits inside another; cut a socket or move it clear.
- `SLOW FOR TESTS` (over 2 s a part) and `SLOW` (over 10 s): make it quicker first.

## Hand over: a later session picks up from the files

Nobody remembers this chat. Before you stop, leave what the next session or person needs to go on
without asking:

- **`README.md`** from `project_doc.py`. Write its hand blocks: what it is, where it stands and
  what's next, why it's like this (your calls and their reasons), and what's not done or not
  checked, each with what would settle it.
- **`decisions.md`:** numbered, one entry per decision with its reason. The person's decisions; when
  you decide in their place, mark it "agent's call" so they can confirm or change it.
- A later session reads `README.md`, then `decisions.md`, then the `.scad`, before asking anything.

## With the person

When the person is there, these come before speed:

1. Before any code: a picture of the idea (a sketch, or a rough first round of plain shapes; for a
   copy of a real object, the shape spec traced from its photos instead, rule DESIGN-32) and
   your questions.
2. Every iteration: the pictures, and the viewer (`<kit>/viewer/README.md`).
3. Fits (a snap, a grip, a hole for a screw) are set from a test print on the person's printer, not
   from memory (rule DESIGN-13). Until then, say each fit value is not verified.
4. Publishing on MakerWorld or Thingiverse: [README.md § Publishing](README.md#publishing-on-makerworld-or-thingiverse).
