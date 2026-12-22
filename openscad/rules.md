# Rules: OpenSCAD

These rules apply to every CAD job in OpenSCAD, for any project, on top of the shared rules in
[rules.md](../rules.md) (basics, design, design for 3D printing, testing, the project document, the
audit). A project README can add facts, but it can't drop a rule here. Each rule's ID is SCAD and a
number. Where they come from is in [sources/openscad.md](../sources/openscad.md).

**Before a design, read [quick.md](quick.md),** one page: what a file needs for the tools, the traps,
the tools and the hand-over. These rules are for looking up a rule ID a tool names, and for the
audit. [template/design.scad](template/design.scad) is a working example.

The kit targets OpenSCAD 2026.10.11 with its fast backend (Manifold, the default in that build) and
BOSL2, for printing at home and for the Customize pages on MakerWorld and Thingiverse. Where a rule
gives a time or a size from a test, the test ran on 2026.10.11 with BOSL2 2.0.791 in December 2026.

## Files and parameters

- SCAD-1. **Parameters go at the top, in tabs, before the first module.** The Customizer reads
  parameters only from the main file and stops at the first `{`, so a value below a module never
  shows. A tab starts with `/* [Name] */`; a parameter outside any tab lands in a tab called
  "Parameters". The comment on the line above a parameter is its help text, so every parameter gets
  one. Favorites (rule DESIGN-3) are the visible tabs and come first. Details a person may still
  want to tune (a detail's share, rule DESIGN-4) stay visible too, in tabs after the favorites whose
  names end in "(optional)", one per part of the model: `/* [Deck (optional)] */`. The viewer folds
  those groups shut and keeps the main ones open, so the long list still reads as "these first".
  Only the kit's switches and fixed values go in `/* [Hidden] */`: a hidden value is out of reach
  for anyone who downloads the design. A visible parameter is a promise that the design holds up across its whole range
  (rule TEST-5). Fits a person sets from their own printer's test print (a gap, a clearance, a
  squeeze, a press fit) are favorites too, in a `/* [Fit] */` tab after the others (rules DESIGN-8,
  DESIGN-13): hidden, no one downloading the design can reach them. Lint warns on a favorite with no
  comment above it, after the Hidden tab, or outside any tab, and on a fit in the Hidden tab
  (BOSL2's `$slop` included).
- SCAD-2. **Assign each name once per scope.** A name assigned twice keeps its last value for the
  whole scope, even on the lines above the second assignment: `a = 1; echo(a); a = 2;` prints 2. A
  value set inside `if (...) { }` never reaches the code outside the braces, so write
  `h = tall ? 20 : 10;`. A for loop can't build up a running total; use a function or a list
  comprehension. Lint catches a top-level name set twice; inside a module, OpenSCAD's own warning
  comes back as rule SCAD-2.
- SCAD-3. **Every number has a range written next to it.** A favorite is a plain number with
  `// [low:step:high]`: `wall = 2; // [1:0.2:5]`, and so is a detail in an "(optional)" tab (rule
  SCAD-1). A value written as a sum, even `12 + 0.5`, never reaches the Customizer, and without a
  range it guesses the step. A value left in Hidden (rare: one a downloader must not tune) carries
  `// range low:step:high`; the Customizer ignores it, the parameter test reads it, and the viewer's
  preview lists it under "More". A hidden value that is a constant on purpose (a tolerance like `eps`, a standard size) carries
  `// fixed-ok: <why>` instead of a range, and the test leaves it alone; a value with a range is
  tried even when it carries fixed-ok too. Check what the
  Customizer sees after every change to the parameter block: `scad_params.py` lists it from
  OpenSCAD's own parameter export, and a favorite missing there is a sum or sits below a brace.
- SCAD-4. **The Hidden tab holds the kit's switches:** `part = "all";`, `parts = [...]`,
  `colors = [...]`, `$color_only = "";` and `$part_only = "";`, plus `pieces = [...]` when a part is
  meant to print as more than one body, and `groups = [...]` when the viewer should list some parts
  under one name. The tools set these with `-D`; they are never parameters, so
  the test never tries them. Lint fails a switch that sits in a visible tab. One exception: when the
  request says a person can pick, print or export the parts one at a time, or a person downloading
  the design should get one part at a time, move `part` to a visible tab as a dropdown of "all" and
  then every part, in the order of `parts`: `part = "all"; // [all, box, lid]`. Lint checks the list against `parts`. The parameter test still
  never tries it, and MakerWorld still exports what "all" shows (rule SCAD-25).

## Parts and colors

- SCAD-5. **One module per printed part, picked by `part`.** List the parts in `parts`, and show each
  one inside `in_part("name")`. With `part = "all"` every part shows, laid out side by side
  (`translate([part == "all" ? offset : 0, 0, 0])`); with `part = "lid"` only the lid shows, where it prints. The
  kit exports and measures each part on its own, so its size and body count mean something (rule
  TEST-6). `$part_only` lets the kit show one part where it sits in "all", for the pictures and the
  viewer. Never call a part "all". A design with moving parts is assembled in "all" instead (rule
  SCAD-34).
- SCAD-6. **Every color goes through `paint()`.** The template defines
  `module paint(c) if ($color_only == "" || $color_only == c) color(c) children();`. Never call
  `color()` anywhere else, and list each part's colors in `colors`. With `$color_only = "red"` a run
  outputs only the red bodies, so each filament is exported and checked as its own mesh. A design with
  one color still paints it, so the export and the pictures work the same way. Lint fails `color()`
  outside `paint()` and a color not in `colors`; the export checks that a one-color part is all
  painted its color.
- SCAD-7. **Cut a second color out of the first; colors never overlap.** Where two colors fill the
  same space, the slicer has to pick one. Cut a pocket in the first color with `difference()` and fill
  it with the second. Don't paint a cutter: its color can stay on the cut face and in the 3MF. The kit
  intersects each pair of colors and fails over 0.01 mm³. Parts follow the same rule where they sit
  in "all": a part sunk into another won't fit when they print apart, and when they print together
  the slicer gives the shared space to one of them. Cut a socket in one for the other, or move it
  clear. Parts may touch: the kit intersects each pair of parts once per round, at the round's values, and
  fails shared space deeper than 0.05 mm on average, so an `eps` of contact passes.
  **A fit drawn pressing in on purpose** (a press fit, arms that bend round a post) is declared at the
  top of the file with how deep it presses, per side and at least 0.1 mm:
  `echo("FIT", "arms", "post", squeeze);`. For that pair the
  check turns round: they must share space, no deeper on average than 1.5 times the squeeze (plus
  0.05 mm) and no shallower than a third of it, and the log says `fit: arms and post press … as designed`. A declared fit that no longer
  presses in fails; never clear one to pass the check (rule DESIGN-29).
- SCAD-8. **A part's colors add up to the part.** The kit checks that the volumes of a part's color
  meshes add up to the whole part's volume. A body left unpainted shows in every color's export; a
  color missing from `colors` drops out of the print. For printing at home, the kit loads one STL per
  color as parts of one object; OpenSCAD's own 3MF puts all colors in one object, and a known bug in
  some builds merged them into one color, so check a 3MF from OpenSCAD before trusting it.

## Values and checks

- SCAD-9. **Test for a missing value with `is_undef()`.** An unknown name is only a warning: the run
  goes on with `undef` and can write the wrong shape with exit code 0 (rule SCAD-10).
- SCAD-10. **Every run uses `--hardwarnings`, and the kit reads every warning.** In tests, an unknown
  module, a missing include and an unknown name each gave a warning, wrote the file and exited 0. With
  `--hardwarnings` each stopped with exit 1. A failed `assert()` exits 1 and writes no file, and so
  does an empty model. The kit's `scad.py` does this for every tool; never call OpenSCAD around it.
- SCAD-11. **A crash never interrupts the person; judge it by the retry.** OpenSCAD itself crashes now
  and then (killed by a signal, no message), and on a Mac each crash puts up a "quit unexpectedly" box
  in the middle of the person's work. So on a Mac every call runs inside `tools/nocrash.py`, which holds
  the box back (it needs a python3 that isn't Apple's; without one the call runs plain): one more reason never to call OpenSCAD around `scad.py`. The kit runs a crashed call once
  more, and two crashes in a row fail the run. A crash that passed on the retry is OpenSCAD's fault,
  not the design's: change nothing, and mention it in the report. A call that crashed twice gets one
  more run; if it crashes again, the design sets off an OpenSCAD bug: find the part it crashes on,
  change how that part is built, and tell the person.
- SCAD-12. **Sizes come from the parameters.** A derived size is a formula of the parameters, never a
  number copied by hand: `-D`, the Customizer and an included file can each change a value, and a
  copied number goes stale. A size inside a module is a parameter or a share of one. A scene that
  shows the part with other parts or real objects (a fit check) includes the part's file and never
  copies its parameters: the viewer's Customizer shows the included file's parameters, and Save
  writes them there. A number that
  must stay fixed (a screw's hole, a standard) carries `// fixed-ok: <why>` on its line. The lint
  shows the rest as notes; it doesn't count a list index (`p[3]`) or `children(3)`. It is a reminder,
  not a proof: it lets through the plain numbers (0, ±1, 2, 0.5, 45, the right angles, 360, 100,
  0.01, 0.001), a number next to `*` or `/`, and the top-level lines, where the formulas sit.
- SCAD-13. **Speed: detail from `$fa` and `$fs`, no `minkowski()`, time the heavy end.**
  - Set `$fa = 6; $fs = 0.4;` at the top (lint warns when the top sets none of `$fa`, `$fs`, `$fn`).
    A large `$fn` for the whole file makes a 3 mm hole as heavy as a big ring: in a test, 21 rings
    with holes at `$fn = 200` gave a 7.9 MB STL, and 1.7 MB with
    `$fa = 6; $fs = 0.4`. Set `$fn` only on one shape that needs an exact side count; a multiple of 4
    keeps flats on the axes. These are for the rounds and the viewer; `scad_run.py … stl`, for the
    `.3mf`, renders at print detail (`$fa = 1; $fs = 0.1`). A `$fs` or `$fa` set inside a module
    stays as it is there, so set detail at the top unless a shape needs its own.
  - No `minkowski()`. In a test, a plate with 16 holes rendered in 0.07 s, and in 3.5 s once rounded
    with a 1 mm sphere. Round in 2D with OpenSCAD's `offset()` (rule SCAD-22), or with BOSL2's
    `rounding=` on a 3D edge (rule SCAD-31).
  - No BOSL2 functions that work on point lists (`offset()`, `union()`, `difference()` on regions,
    `offset_sweep()`) where OpenSCAD's own `offset()`, `hull()` and extrudes can do it. They run in
    OpenSCAD's language, not its geometry engine: in the kit's test, a cable clip built with them
    took 10.4 s a part, and another clip with plain `offset()` took 0.1 s.
  - Speed matters most in the parameter test, not in the first rounds. OpenSCAD is much faster than
    Fusion, and a slow step is rarer, so a first round shows the person the result and leaves its speed
    alone, unless a part takes over 10 s (the round says SLOW). In the parameter test stage, time the
    slowest part's pieces one by one, and change a piece only where that saves a lot. The aim is each
    part under about 2 s at the default: the test renders each part once in each of its sets, dozens
    to a couple hundred sets in `check` (175 plus 12 random for the 3-part bridge demo) and 200 more
    in `night`; the round says SLOW FOR TESTS over 2 s.
  - Wrap a heavy piece that repeats in `render()`; it is worked out once.
  - The kit logs each part's time on every run and flags a part over 10 s; the parameter test times
    the heaviest slider values too. MakerWorld publishes no time limit. One user's design worked at about
    10 s locally and timed out at about 16 s, so a design meant for MakerWorld stays under about 10 s
    at its default (not verified beyond that report).
- SCAD-14. **A design states its checks with `assert()`.** Write
  `assert(wall >= 1.2, str("wall too thin: ", wall))` for each relation that must hold for every
  slider value (rule TEST-7). A failed assert names the problem in the parameter test's log, and the
  test finds the edge of the range for you.
- SCAD-15. **Each part is one clean solid, or the number of bodies `pieces` says.** The kit checks
  each exported mesh: no open edges, no faces turned over, the right number of separate bodies, a
  volume above zero. Two bodies means a floating piece; one where two were meant means they fused.
  It also reads each part as binary STL. Edges that break there fail the part. Triangles that only
  collapse to a line (slivers, where two faces cross at a shallow angle) don't: the kit's `stl/` and
  slicers leave them out. OpenSCAD's own export and a Customize site's STL keep them, so the round and
  the parameter test log them as `slivers`; give the faces a clear angle or overlap where they show.
- SCAD-16. **Report walls with `echo("WALL", name, value)`.** The kit reads these lines and logs a
  wall under the nozzle width (0.4 mm) as THIN. A thin wall is reported, not failed (rule DESIGN-5).
  At the default sizes of a design meant to print, a THIN line is a problem to fix (rule PRINT-4):
  floor the derived value, `hanger = max(0.4, share * cable);`, unless the spec asks for thin. At
  the ends of a range it stays a report. A model only for looks says so in its decisions, once, with
  the ways to print its thin parts.
  An echo at the top of the file is logged once for the whole design; one inside a part's module is
  logged with that part's name.
  Every round also measures each part's mesh (`thin.py`) and logs spots under 0.32 mm as
  `THIN (measured)`, echo or not: a band standing 0.13 mm proud of a cable has no WALL line. Spots
  from 0.32 mm up to a hair under the 0.4 mm nozzle get their own line, `near the nozzle` (a wall drawn
  at 0.4 mm isn't one): a slicer may print them
  thinner or leave them out, and a 0.4 mm round rod lands there too, so read them, don't fail on them.
  A part with more faces than the check's 200,000 rays gets an even sample, and the round says so
  (`thin check on <part>: tried N of M faces`). The
  project document's Printing table gives these measured sizes. Never write a size claim such as
  "nothing under 0.4 mm" by hand in the README or `decisions.md`: point to the table instead. A
  measured spot is a report, like a WALL line: fix the ones the print needs (a band, a ledge that
  should show), and say in `decisions.md` why one stays (a chamfer drawn as 0.2 mm layer steps).
  Echo shows 6 significant digits, so don't read finer values from it.
- SCAD-17. **Test the ranges with `scad_run.py design.scad check` before calling a design done** (rule
  TEST-4). It uses the Fusion test's stages and log words, with one change in extremes: the ends of
  each range, one step either side of each value, all low, all high, each one against the rest (no
  "all low, then all high", since every trial starts fresh), and 12 random mixes with a fixed seed,
  half of them between the slider steps (whole-number parameters stay on the steps). Each trial renders every part in a fresh process,
  several at a time; all low and all high render the whole model (`all`) too. `RANGE TOO WIDE` names
  where a range stops working; narrow the range or fix the design.

## Geometry

- SCAD-18. **Cutters poke through, and bodies that join overlap.** Faces that only touch give
  undefined results: missing faces or a mesh that isn't a clean solid. Make a cutter longer than the
  wall by a small `eps` (0.01) on each open side, and make bodies that should join overlap by `eps`.
- SCAD-19. **Say where each shape sits.** `difference()` keeps its first child and removes the rest,
  so wrap a body made of several pieces in `union()` first. Write `center=` or `anchor=` on every
  shape: `cube` sits on its corner, `cylinder` and `linear_extrude` start at z = 0, BOSL2's `cuboid`
  and `cyl` are centered. Name the arguments too: `cylinder(10, 5)` and BOSL2's `cyl(10, 5)` build
  different shapes. Lint lists, as a note, each shape written with neither `center=` nor `anchor=`.
- SCAD-20. **Size round holes from the outer radius, and fits from a test print.** A circle is a
  polygon inside the true circle, so a hole comes out narrower across the flats. For a fit, use
  `r = r_true / cos(180 / n)` with `n` sides, or BOSL2's `cyl(..., circum = true)`. Printed holes
  shrink too, so a fit gap comes from the person's test print (rule DESIGN-13), and BOSL2's `$slop`
  is set from it, never from memory.
- SCAD-21. **Pictures come from the exported meshes, with a scale.** The kit renders each part and
  color to a mesh first, then pictures a small file that imports those meshes with their colors. It
  draws that file as a full render (with the Manifold backend, which keeps the colors) at 4 times
  the size, then shrinks it, so thin cables and edges come out smooth, with none of the preview's
  specks where faces meet. The flat views (front, top, side) are orthographic with a scale bar, so a
  sketch drawn on top turns into numbers (rule DOC-4). Each view fills its frame, even the end of a
  long model. An OpenSCAD without Manifold draws the quick preview instead (a CGAL render would take
  far too long); `python3 tools/scad.py` says which backend you have. A dark print color shows
  lifted to dark grey in the pictures and the viewer, so a black part's edges and holes show;
  `"lighten": false` in the project's `view-style.json` keeps it black (`viewer/README.md`).
- SCAD-22. **Round in 2D, then extrude; know the loop and extrude traps.**
  - `offset(r = R) offset(delta = -R)` rounds the outside corners of a profile, and
    `offset(r = -R) offset(delta = R)` the inside ones, cheaply. Hull 2D outlines, not 3D solids.
  - A `rotate_extrude` profile sits on the positive X side. One that crosses the Y axis is dropped
    with a warning.
  - A for loop joins its pieces into one. `intersection()` around a loop doesn't intersect them; use
    `intersection_for()`. A range stops at the last step that fits: `[0:2:5]` gives 0, 2 and 4.
  - 2D and 3D shapes don't mix in one operation. `mirror()` moves a shape; to keep both sides, place
    the shape and its mirror image.

## Publishing to MakerWorld and Thingiverse

- SCAD-23. **BOSL2 is the only library, and only when a shape needs it.** Both sites supply it;
  nothing else is safe to include. The template uses none. When a shape needs BOSL2 (threads,
  screws, gears, rounded 3D edges), include it as `include <BOSL2/std.scad>` before the parameters,
  plus its extra file for threads, screws or gears. MakerWorld pins one BOSL2 version and Thingiverse another (not verified which),
  while a local copy can be newer, so the kit logs the BOSL2 version on every run, and a feature added
  recently may be missing there.
- SCAD-24. **Publish one file.** `scad_bundle.py` copies the design's own include and use files into
  it, keeps BOSL2's include, and checks that the copy has the same parameters and the same parts. No
  `import()` and no `surface()`: the sites take no extra files. Keep names and comments in plain
  ASCII; a comment with other letters once broke the old Thingiverse parser without a message. Lint
  notes such lines, and fails them under `--publish`. A helper library the design uses goes out with
  it to every place it's published: the bundled file on MakerWorld and Thingiverse, and on GitHub the
  library file next to the design or the bundled copy, so the published files render on their own.
- SCAD-25. **The default and the largest slider values fit one build plate.** An oversized model can
  fail MakerWorld's 3MF; a site worker mentioned about 240 × 235 mm as a working limit (not verified).
  Several parts go side by side on that plate in the "all" view, flat side down. MakerWorld's own
  module names (`mw_plate_1()` and the rest) make a 3MF with one plate per part but remove the STL
  download; use them only when you mean that, and never as helpers. No tool enforces the fit: read
  the sizes the round prints, and a model meant only for looks says so in its decisions. A design
  with moving parts is assembled in "all", not laid out on a plate (rule SCAD-34).
- SCAD-26. **Before uploading, run `scad_lint.py --publish` and the full range test, and time the
  default.** When the site times out, try a one-line `cube(10);` there first: if that fails too, the
  site is down; wait and retry. `out/.versions/` keeps a copy of each design that passed, with every
  name and comment it ever had: a trademark taken out of the title stays there. Its own `.gitignore`
  keeps it out of git; keep it out of a zip or a shared folder too, and delete the folder after taking
  a name out.

## Customizer controls

- SCAD-27. **A choice is a dropdown of words.** Write `style = "round"; // [round, square]` and test
  the word in the code. A number that stands for a style is easy to mix up.
- SCAD-28. **On or off is a `// [yes, no]` dropdown.** OpenSCAD shows `true` as a checkbox, but the
  old Thingiverse Customizer had none, and no source says whether MakerWorld shows one (not verified).
  Use words until a test on each site shows a checkbox works.
- SCAD-29. **A color or a font the person picks has its marker.** A color is a hex string with
  `// color` (`body = "#2F80ED"; // color`) to get MakerWorld's color picker. A font is a string with
  `// font`, and must be one MakerWorld has installed. A picked color can't choose a filament:
  the kit's filaments are the names in `colors` and `paint("name")`, and it can't read a name held in
  a variable (rule SCAD-6). So a picked color changes only how the model looks on the site.
- SCAD-30. **The agent sets values with `-D` only, never with a parameter set.** A value from a
  parameter set file wins over `-D` with no warning: in a test, `-D w=15` with a set holding
  `w = 12` built 12. Strings need shell quotes: `-D 'part="lid"'`.

## BOSL2

- SCAD-31. **Round with the shape's own options first.** `cuboid()` takes `rounding=` or `chamfer=`
  with `edges=` and `except=`, and `teardrop=` keeps bottom edges printable. A rounding over half the
  side it sits on breaks the shape, so tie it to the sides with an `assert()`. In `diff()`, `tag()`
  passes down to every child, so a child can be kept or cut by a tag it inherited; `tag_this()` tags
  one shape only. Check the picture after each new tag.

## Traps

- SCAD-32. **Remove debug marks before any export.** `!` renders only its own piece and drops the
  rest, `*` turns a piece off, `%` shows a ghost that is never exported, and `#` only highlights. A
  forgotten `!` exports a part of the model with no error. Lint fails `!`, `*` and `%`, since they
  change what is exported; `#` is a warning until `--publish`, then it fails too.

## Threads

- SCAD-33. **Threads come from BOSL2, with the gap set.** OpenSCAD has no threads; BOSL2 does
  (rule SCAD-23). Rule PRINT-18 says how to shape a large thread; this is how to draw it.
  - Include `BOSL2/threading.scad` for rods and nuts, and `BOSL2/bottlecaps.scad` for standard necks
    and caps: `sp_neck()` and `sp_cap()` for the "400", "410" and "415" bottle finishes,
    `mason_neck()` and `mason_cap()` for 70, 86 and 89 mm jars, `pco1881_neck()` for soda bottles.
  - 45° flanks: `trapezoidal_threaded_rod()` and `trapezoidal_threaded_nut()` with
    `thread_angle = 90`. `buttress_threaded_rod()` has its square face on top (+Z), so it carries
    a part pushed down onto it (rule PRINT-18). `starts = 2` or more for a quick turn.
  - **The gap is a parameter** that starts at 0 and is set from the fit gauge (rules DESIGN-13,
    SCAD-20, PRINT-7). BOSL2 counts it in four ways:
    - `threaded_nut()`, `trapezoidal_threaded_nut()` and any rod with `internal = true` add
      4 × `$slop` to the diameter (2 × per side). `$slop` is 0 unless set, so these get no gap.
    - `sp_cap()` and `mason_cap()` add 2 × `$slop` plus a fifth of the thread depth, so they have a
      small gap even at 0. `bericap38hf_cap()`, `bericap38cf_cap()` and `bottle4841_cap()` add
      2 × `$slop`.
    - `pco1881_cap()` and `pco1810_cap()` have a fixed bore that `$slop` doesn't change. Resize one
      by hand, or use `generic_bottle_cap()`.
    - `generic_bottle_cap()` ignores `$slop` and takes `tolerance`, per side, 0.2 mm by default.
      Pass it the gauge's number.

    Echo the whole gap on the diameter, so the README and the gauge name the same number.
  - Keep `blunt_start` on (the default): BOSL2 squares off the thread's ends. `bevel = 1` gives
    the 1 mm chamfer of rule PRINT-18; `bevel = true` makes it half the thread depth. On an
    `internal = true` mask, the bevel widens the hole's mouth, which is the hole's chamfer.
  - A thread hole cut sideways gets `teardrop = true`. The point is on the rod's Y+ side before
    `orient`: with `orient = FWD` or `BACK` it points up; with `orient = RIGHT` or `LEFT`, add
    `spin = 90`. The default point has a flat top, which is a bridge on a large hole (rule
    PRINT-2); use `teardrop = "max"` for a full point.
  - An inside thread is a mask with `internal = true`: tagged `"remove"` in `diff()` (rule
    SCAD-31) or the second child of `difference()`, poking through on each open side (rule SCAD-18).
  - Speed: on one machine, at `$fa = 6` and `$fs = 0.4`, each thread from an M8 rod to an 86 mm
    mason neck rendered in 0.4–0.7 s, so a thread needs no special speed work (rule SCAD-13). A fine
    `$fn` on a large thread costs more; leave detail to `$fa` and `$fs`.

## Moving parts

- SCAD-34. **A part that moves stands on a `hinge()` or a `slide()`, moved by one driver.** Paste
  [template/joints.scad](template/joints.scad) whole, word for word, after the Hidden tab's values,
  in place of the design's `in_part()` module; the lint checks the copy. Rule DESIGN-39 says which
  parts move.
  - **One driver per mechanism.** A driver is a visible parameter with a range in the file's first
    tab, `/* [Moving parts] */`: `lid_angle = 0; // [0:110]` in degrees, or `drawer_slide = 0; //
    [0:35]` in mm. Its name ends in `_angle` or `_slide`, and its range is the object's. It is
    the angle or travel of one joint, its driving joint, which takes it straight:
    `hinge("lid", [-1, 0, 0], [0, depth / 2, height + lid_t], "lid_angle", lid_angle)`. Each joint
    has one driver; every other joint of the mechanism follows it through a function of its value:
    `function(a) lookup(a, [[0, 0], [110, 100]])`. `by` is the driver's name in quotes, and `t` is
    the driver itself.
  - **Where a joint stands:** at the file's top level, or right in another joint's children. A
    part's `in_part()` goes inside its joint, never around it. No transform or module call stands
    around a joint or between two: it would put the pivot and axis in another frame than the one the
    kit reads. Put such a transform in the joint's children, and a part's own `rotate()` or
    `translate()` inside the part's module.
  - **Each moving piece is a part of its own,** listed in `parts`: one rigid body on one joint,
    which the viewer turns whole. The round's pose check draws each moving part at its driver's ends
    and compares it with its zero-pose mesh moved by its joints. A part that differs gets a REBUILD
    line, and the viewer builds a preview for that driver instead of turning the parts. That is right
    only for a part whose shape changes with its driver; otherwise its pivot or axis is wrong. Its
    still check draws each part a driver doesn't move at that driver's ends and compares it with its
    own mesh; a part that differs gets a REBUILD line for that driver too.
  - **The design is assembled in "all":** each part sits where it is on the object at the
    file's driver values, not side by side (rule SCAD-5) or on one plate (rule SCAD-25), and its
    decisions say so. A part's print orientation goes inside its own module, for `part == "lid"`.
    The joints move nothing when `part` names one part, so a printed part is never tilted.
  - **A `FIT` holds at the file's values only.** At every other pose its parts must not clash, so a
    fit that holds a door shut keeps that door's driver shut in the file.
  - **Pairs.** Two drivers whose parts can reach each other are tried at their four end
    combinations. A state the object never takes is declared once, as
    `echo("NOT_TOGETHER", "drawer_slide", [1, 35], "flap_angle", [0, 80]);`: the drawer out while the
    doors in front of it are open less than 80°, since the real box opens its doors first. Poses
    inside it aren't tested, and the file's values sit outside it. Write one only from the real
    object, with a comment that says why.
  - **The hinge test** runs in each round: the pose check, and the clash check at each driver's
    min and max (the others at the file's values) and at each pair's ends. A clash fails the round.
    `scad_run.py design.scad hinges` also tries 9 values inside each driver's range and the pairs on
    a 3 × 3 grid. Both write `out/hinges.md`, with a close-up of each clash in `out/hinges/`.

## How the shared rules read in OpenSCAD

Some shared rules say how to do a thing in Fusion. In OpenSCAD they mean this (no new rules here; the
auditor judges the shared rule by this reading):

| Shared rule | In OpenSCAD |
|---|---|
| DESIGN-1, name everything | There is no timeline. Modules and values get names a person can read: `module lid_lip()`, `lip_wall`, never `m2()` or `x3` |
| DESIGN-3, favorites are plain values | A favorite is a parameter in a visible tab (rule SCAD-1). The lint stops a favorite that is a formula. `b.param(...)` is the Fusion way |
| DESIGN-6, keep a value off 0 | `max(1, ...)`, with a comma and no unit: every size is in mm |
| DESIGN-7, every parameter is used | The lint warns on a parameter set but never used |
| DESIGN-8, favorites in a fixed order | The Customizer shows them in file order, so the visible tabs list them in that order. There is no `FAV_ORDER` |
| DESIGN-27, a keep-out body for what moves | A file of its own, `keepout.scad`, joins every pose of the objects the parts must clear, from their measured sizes. `scad_keepout.py keepout.scad stl/view --hide '*do_not_print*'` builds it to `out/keepout.stl`, again only when it or a file it includes changes, and gives each clash with its part, its size and its x, y, z. OpenSCAD's own Customizer doesn't show values set in an included file, so the sizes the person may change stay in the main file |
| PRINT-1, a chamfer on the plate edge | Draw it in the shape: a `hull()` of an inset bottom outline and the full one, or BOSL2's `chamfer=` on the bottom edges. The template's `shell(bottom=)` does it |
| TEST-1, check lightly, fully at the end | A round is the light check, `check` the full one. Every OpenSCAD run starts fresh, so there is nothing to save first or go back to; `changed` shows what an iteration changed |
| TEST-4, test in the one tab, not from scratch | Fusion's reason (a build is slow and saves a version) doesn't hold here: every trial is a fresh OpenSCAD run (rule SCAD-17). Ranges and stages are the same |
| DESIGN-44, parts share one definition | In one file, the shared sizes and outlines are values, functions or modules that both parts use. Split into files, the main file keeps the parameters (rule SCAD-1), the Hidden tab with `paint()` and `in_part()`, and each part's placement; it includes `skeleton.scad` (the shared sizes, outlines, joints and pivots) and then each `parts/NAME.scad`, which hold modules and functions only. The lint reads those files too, so a parameter or a color used only in a part's file counts as used. `scad_bundle.py` copies them back into one file to publish (rule SCAD-24) |
