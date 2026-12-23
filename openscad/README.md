# OpenSCAD with cad-apprentice

The kit's second tool. A design is one `.scad` file that the agent writes and the person tunes in
OpenSCAD's Customizer. The tools in `openscad/tools/` do what the runner does for Fusion: a check
before any render, every part and color to STL, mesh checks, pictures, the viewer's parts list and
the parameter test. They are plain Python 3 and call OpenSCAD from the command line, so nothing has
to be installed inside OpenSCAD.

Start with [quick.md](quick.md), one page: what a file needs, the traps, the tools, the hand-over.
The rules are in [rules.md](rules.md) (SCAD-1 to SCAD-34), for looking up; the shared rules in
`rules/` hold for OpenSCAD too. [template/design.scad](template/design.scad) is a working example.

## What you need

- **OpenSCAD with the Manifold backend.** The 2021.01 release is too old. The kit was tested with
  the development snapshot **2026.10.11**, so a new install takes that one from openscad.org's
  snapshot folder and checks it against the checksum below. A newer snapshot is
  fine too, so updating later is up to you:

  | System | File | SHA-256 |
  |---|---|---|
  | Mac | [OpenSCAD-2026.10.11.dmg](https://files.openscad.org/snapshots/OpenSCAD-2026.10.11.dmg) | `79fe93d09169c1f6d1fbb68320a8f1cdded2383d504088ad241a435ffd3431df` |
  | Linux | [OpenSCAD-2026.10.11-x86_64.AppImage](https://files.openscad.org/snapshots/OpenSCAD-2026.10.11-x86_64.AppImage) | `35b7248e033563cbb6dc0dbe562ef37deeca13bc98de27f64ec9126f13ecad0c` |

  `shasum -a 256 <file>` prints the file's checksum; check it against this table. On a mismatch,
  delete the download, install nothing and tell the person. Homebrew's `openscad@snapshot` gives
  the newest snapshot instead. The tools find OpenSCAD on the `PATH` or at
  `/Applications/OpenSCAD.app`; set `OPENSCAD=/path/to/openscad` to pick another.
  `python3 openscad/tools/scad.py` prints the one it found, its version, its backend and BOSL2, and
  says when a version is older than the tested one.
- **BOSL2, only for a design that includes it.** The kit was tested with **v2.0.791**; a new install
  takes that tag, and a newer BOSL2 is fine too. The agent puts tag v2.0.791 of
  [BOSL2](https://github.com/BelfrySCAD/BOSL2) in an OpenSCAD library folder (on a Mac,
  `~/Documents/OpenSCAD/libraries/BOSL2`) with `git clone`, after you say yes.

  The template uses plain OpenSCAD; a design that needs threads, gears or rounded 3D edges adds
  `include <BOSL2/std.scad>` (rule SCAD-23). MakerWorld and Thingiverse both have it.
- **[Pillow](https://python-pillow.org/)**, Python's common picture library, for the pictures: it crops them
  and shrinks OpenSCAD's oversized drawings so the edges are smooth. `brew install pillow` with Homebrew's `python3` (it refuses a plain
  `pip install`), else `python3 -m pip install "pillow>=10,<13"`. `scad.py` prints the one for your computer.

## How a design is laid out

```
<project>/
  design.scad      the design: parameters at the top, in tabs; modules below
  README.md        the project document, written by project_doc.py (rules/project-doc.md)
  decisions.md     the person's decisions
  pictures/        written by each round
  stl/             one binary STL per part, one per color of a part with more than one, and stl/view/ for the viewer
  view.json        the viewer's parts list
  out/             run.log (the parameter test too), last-run.json, last-test.json, scene.scad,
                   shown.scad and shown.json (the built copy of the design), the passed versions
  publish/         the one-file copy for a Customize site (scad_bundle.py)
```

The Hidden tab of every design holds the kit's switches (rules SCAD-4 to SCAD-6):

```
/* [Hidden] */
part = "all";                                          // which part to render
parts = ["box", "lid"];                                // every printable part
colors = [["box", ["white", "red"]], ["lid", ["white"]]];  // each part's filaments
pieces = [["lid", 2]];                                 // optional: a part that prints as 2 pieces
groups = [["stand-ins", ["motor", "battery"]]];        // optional: parts listed under one name in the viewer
$color_only = "";                                      // set by the tools, one filament at a time
$part_only = "";                                       // set by the tools, one part in place
module paint(c) if ($color_only == "" || $color_only == c) color(c) children();
module in_part(p) if (part == p || (part == "all" && ($part_only == "" || $part_only == p))) children();
```

Each part is drawn inside `in_part("name")`, each color inside `paint("color")`. With `part = "all"`
the parts lie side by side on one plate, flat side down (rules SCAD-5 and SCAD-25); with one part's
name, that part sits on the plate as it prints. That one file gives the print STLs, the colored pictures and the viewer's parts.
`groups` only sorts the viewer's parts list: the parts in a group show under its name, one eye
switches them all, and each still moves on its own joint. A part goes in one group at most, and a
group's name is not a part's. The view colors in `view-style.json` and the parts named
in `decals.json` then go by the group's path (`"stand-ins / motor"`).

## A round

```
python3 <kit>/openscad/tools/scad_run.py <project>/design.scad
```

One round, in this order. A step that fails stops the round, after it lists all its problems, and the log says why.

1. **The fail-fast check,** `scad_lint.py`, in about a second: the parameters, the tabs, the
   ranges, the switches, numbers that should be parameters, debug marks, slow settings, the files it
   reads. ERROR stops the round; WARNING and NOTE are printed.
2. **Every part and every color to STL,** at once, as many as the computer has cores. Each must be
   a clean solid with the right number of pieces (rule SCAD-15). The colors of a part must add up to
   the part (rule SCAD-8), and no two colors may fill the same space (rule SCAD-7): the tools
   intersect each pair. A color that is switched off (a stripe set to "no") renders empty, and
   that's fine. Walls echoed with `echo("WALL", name, mm)` under 0.4 mm are reported as THIN.
3. **Each part where it sits in "all",** one STL per color, for the pictures and the viewer.
4. **The hinge test,** for a design with parts that move (rule SCAD-34): each moving part is drawn at
   its driver's ends and compared with its zero-pose mesh moved by the joint table. Each part a
   driver doesn't move is drawn at that driver's ends and compared with its own mesh. No two parts
   may clash with the drivers at their ends, alone or in pairs. A clash fails the round once
   `view.json` is written, so the viewer shows it. What it tried and found is in `out/hinges.md`.
5. **Pictures** from those STLs: iso, front, top and side, cropped, on white, with a scale bar on
   the flat views (rule SCAD-21). With the Manifold backend each is a full render, drawn at 4 times
   the size and shrunk, so thin parts come out smooth. Without Manifold it's OpenSCAD's quick preview,
   which can show specks where faces meet. A dark color shows lifted to dark grey, so a black
   part's edges and holes show.
6. **`view.json`** for the viewer (`viewer/README.md`), with the favorites' values.
7. **The parameter test,** when the mode asks for it.

The log is `out/run.log`. Its last line is `DONE`, `CHECK FAILED` with each reason above it, or
`STOPPED` when `out/stop` was made during the parameter test (that run is not saved as passed).
A round that passes keeps a copy of the design in `out/.versions/`, so the next round says how many
lines changed and `changed` mode shows them. The copies keep every old name and comment, so the folder
has its own `.gitignore`; never share it (rule SCAD-26).

### Modes

| Mode | What it does |
|---|---|
| `round` (the default) | The round above, no parameter test |
| `check` | A round, then the parameter test: ends, steps, extremes, and 12 random sets with seed 1 (half between the slider steps, except whole-number parameters), so a check that passed passes again |
| `check:width,height` | The test for these parameters only |
| `check:extremes` | Only these stages; also `random=N` and `seed=S` |
| `night` | A round, then the three stages and 200 random sets, that stage held to 15 minutes |
| `stl` | Parts and colors with their checks, no pictures and no part-overlap check (that runs in a round); prints the command that builds the `.3mf` print project |
| `live` | The viewer's STLs (`stl/view`) and `view.json` only, at the design's own detail: no checks, no pictures, no print STLs, and not a round that passed. Its log is `out/live.log` |
| `live:box,lid` | The viewer's STLs of these parts only; the rest of the view stays. After each improvement, in the background, so the person watches the work live (rule BASIC-4). Each file is moved in whole, so the viewer never loads half of one, and a part that fails keeps its last good STL. A round already running makes it stop at once |
| `hinges` | A round whose hinge test also tries 9 values inside each driver's range and each pair of drivers on a 3 × 3 grid, for a design with moving parts (rule SCAD-34). Run it after changing a moving part, before saying it's done |
| `changed` | What changed in the design since the last round that passed |

Values for one round: `-D width=80 -D 'corners="sharp"'`. They aren't saved in the design. In a
`check` or `night` run the parameter test steps around them instead of the file's values.
`--jobs N` sets how many OpenSCAD runs go at once; `--timeout S` is the limit for one render
(600 s by default, the same in every tool). `--quiet` keeps the screen to the summary; run.log
still gets every line. `--no-pictures` skips the pictures, for quick fix rounds; the round's old
pictures are still removed, so none passes for the new design.

### The parameter test

The same stages and log words as the Fusion test (`fusion/lib/README.md`, The parameter test), so
one way of reading covers both. One change: extremes adds each-against-the-rest sets and skips "all
low, then all high", since every trial starts fresh. Every trial is a fresh OpenSCAD run with `-D` values.

- **ends:** each parameter alone at the low and the high end of its range. When an end fails, the
  test halves the gap to find the edge: `RANGE TOO WIDE: name works from A to B`.
- **steps:** each parameter alone one step either side of its value.
- **extremes:** every parameter at its low end at once, then all at the high end, then each one at one end with the rest at the other. A tall tower over a narrow road breaks where neither all low nor all high looks.
- **random=N:** N sets of random values, the seed logged. Every second set takes values between the slider steps too, since a typed value can land there; a whole-number parameter stays on its steps. Only when the person asks.

Each trial renders every part and fails on any warning, a failed `assert()`, an empty part, a time
limit, or a mesh that isn't watertight, has the wrong number of pieces, or breaks once read as binary
STL (32-bit numbers, what slicers read). Create the file `out/stop` to stop a long test after the
trial that is running.

A driver of parts that move (rule SCAD-34) stays at its file value in every trial, since the hinge
test moves it.

Each trial renders every part on its own. So how the parts fit together (none digging into
another) and how the colors line up are checked only at the round's values, not in every trial. On
a design with several parts or colors, check a few other mixes with a round at those values before
you publish it, since buyers pick their own.

## When a run fails

Read the last lines of `out/run.log`. Every failure has its own line above `CHECK FAILED`.

| The log says | What it means, what to do |
|---|---|
| `ERROR line N: ...` then "nothing was rendered" | The fail-fast check. The message names the rule; fix the line |
| `part X: ... FAILED` and a `WARNING:` from OpenSCAD | OpenSCAD warned. Every warning fails a run (rule SCAD-10). Fix it, don't hide it |
| `assert failed` | One of the design's own checks. The values broke a limit the design knows about |
| `the model is empty` | A part drew nothing: an `in_part` name not in `parts`, or a switch that removes it all |
| `open edges`, `edges used the same way twice` or `the faces point inward` | Not a clean solid. Usually a cutter that ends on a face: make it poke through (rule SCAD-18) |
| `2 separate pieces, expected 1` | Bodies that should touch don't, or a cut split the part. Overlap by `eps`. A part meant to print apart, or a sealed hollow (its inside surface counts as a piece), goes in `pieces` |
| `its colors add up to ... but the part is ...` | Something is not inside `paint()`, or is painted in a color not in `colors` |
| `X and Y share N mm³` | Two colors overlap. Cut one from the other (rule SCAD-7) |
| `parts X and Y share N mm³, about D mm deep` | One part sits inside another where they are in "all". Cut a socket in one for the other, or move it clear. If they press together on purpose, declare the fit: `echo("FIT", "X", "Y", squeeze)` (rules SCAD-7, DESIGN-29) |
| `parts X and Y are a declared fit … but no longer press into each other` | A declared fit lost its grip: something shrank or moved a part. Put the squeeze back; never clear a fit to pass (rule DESIGN-29) |
| `deeper than their declared fit` | More than the fit presses in: find what else of one part sits in the other |
| `took over its time limit` | Too slow. Rule SCAD-13: `$fa`/`$fs`, no `minkowski()`, `render()` on repeated pieces |
| `SLOW FOR TESTS: part X takes N s` | Over about 2 s a part. Not a failure, but the parameter test renders the part once per set, so `check` takes minutes. Make it quicker first (rule SCAD-13) |
| `SLOW: part X takes N s` | Over 10 s a part. Not a failure, but a Customize site may give up: one MakerWorld design timed out at about 16 s (rule SCAD-13). Make it quicker before publishing |
| `thin check on X: tried N of M faces` | The part has more faces than the thin check tries, so it measured a sample and a thin spot can slip past. Not a failure. Lower `$fn` or raise `thin.RAYS` |
| `RANGE TOO WIDE` | The design breaks inside its range. Fix the design for values a person would pick, or narrow the range |
| `REBUILD: <part> ...` | The hinge test drew a moving part posed, and it isn't its zero-pose mesh moved by the joint table, or a part a driver doesn't move, drawn at that driver's end, isn't its own mesh. Not a failure: the viewer builds the design for that driver as its slider moves. Fine for a part whose shape changes with its driver; otherwise its pivot or axis is wrong, or a transform sits around the joint (rule SCAD-34) |
| `PROBLEM: at <values> (the other drivers at the file's values) parts X and Y share N mm³, about D mm deep: they clash as the mechanism moves ...` | Two parts clash when the drivers sit at those values. Give them room, move a pivot or fix a shape. The close-up is in `out/hinges/`. A pose the object never takes is declared with `NOT_TOGETHER` (rules SCAD-34, DESIGN-39) |
| `PROBLEM: the pose check could not draw ...`, `the still check could not draw ...` or `could not check whether parts X and Y clash ...` | OpenSCAD failed on a posed drawing, so that check did not run. Fix what it says |
| `hinges: no clash; every moving part posed by the table; pairs of drivers: ... (out/hinges.md)` | The hinge test's summary line, `hinges: 1 clash; ...` when parts clash. `hinges: the design has no joints ...` is `hinges` mode on a design with nothing that moves |

To try one failed trial by hand, the log prints the command: `try it: openscad --hardwarnings -D ...`.

## The other tools

| Tool | What it does |
|---|---|
| `scad_lint.py design.scad [--publish]` | The fail-fast check alone. `--publish` adds the rules for a Customize site |
| `scad_params.py design.scad` | Every parameter: value, tab, range, favorite or not |
| `scad_parts.py design.scad OUTDIR [-D name=value]` | Parts and colors to STL, with the checks and the 3MF command |
| `scad_pictures.py out/scene.scad OUTDIR [--views iso,front] [--camera ... --name close_x] [--part P] [--size 1600x1200] [--timeout S] [-D name=value]` | Pictures, or a close-up from a camera point. Final pictures come from the round's `out/scene.scad` (its STLs, in color); a quick try before a round can shoot the design itself. `--part` and `-D` work only on the design: `scene.scad` holds the round's meshes as they are |
| `scad_trials.py design.scad [--mode check:...] [-D name=value] [--skip a,b] [--jobs N] [--timeout S] [--log FILE] [--stop FILE]` | The parameter test alone, logged to `out/trials.log`. `--mode` takes `check`, `check:...` or `night` |
| `scad_preview.py design.scad --params` and `scad_preview.py design.scad OUTDIR --values JSON` | The viewer's Customizer runs it: the parameters as its controls, then each part built with the person's values (viewer/README.md, Customize). You rarely run it yourself |
| `scad_keepout.py keepout.scad stl/view [--hide GLOB] [-D name=value] [--json OUT]` | The keep-out check (rule DESIGN-27): builds the keep-out body to `out/keepout.stl` only when its files or values changed, then intersects each part's STL with it; each clash with its part, size and x, y, z |
| `scad_bundle.py design.scad` | The one file a Customize site takes: own files copied in, then checked to make the same model |
| `project_doc.py design.scad [--check] [--no-pictures] [--view iso] [--jobs N] [--timeout S]` | Writes the project document, or says whether it is stale |
| `mesh.py part.stl` | Watertight, faces, pieces, size and volume of an STL, and whether it stays whole as binary STL |
| `thin.py part.stl` | Thin walls and small details under 0.32 mm, measured on the mesh, with where each one is, and apart from them the spots from 0.32 mm up to the 0.4 mm nozzle ("near"). Every round runs it; the README's Printing table shows the thinnest |

## The project document

`project_doc.py design.scad` writes `README.md` next to the design, in the order and with the
sections `rules/project-doc.md` asks for. It fills in what it can read from the design and the last
runs: the parameter table with each parameter's comment from the script, pictures at both ends of
the ranges for the parameters that change the shape (it renders each end and compares sizes and
volume), the parts with pictures and colors, the print table, the tests and the footer hash. The
rest the agent writes by hand between `<!-- hand: NAME -->` and `<!-- /hand -->` marks; those are
kept each time the tool writes the document again. A block still saying "Not written yet" is listed
when the tool finishes.

Run it after a round (and after a test, so Tests shows it). `--check` exits 1 when the footer's
hash doesn't match the script or a section is missing; `--no-pictures` skips the renders.

## Printing

`scad_run.py design.scad stl` checks the parts and prints the `build_3mf.py` command for the
`.3mf` print project, one object per part, one filament slot per color. It renders at print detail,
`$fa = 1; $fs = 0.1`, in place of the design's fast `$fa = 6; $fs = 0.4`: a 100 mm circle gets 360
sides, not 60, and the STL is about 5 times larger. `-D '$fs=…'` or `-D '$fa=…'` sets your own. A
round writes the fast STLs again, so build the `.3mf` right after `stl`. Then follow
`3dprinting/rules.md` as for any design.

## Publishing on MakerWorld or Thingiverse

Both sites run the `.scad` in their own Customize page, so the person's buyers tune the favorites.
Before upload (rule SCAD-26):

1. `scad_lint.py design.scad --publish` passes.
2. `scad_run.py design.scad check` passes, and the slowest part takes well under a minute.
3. `scad_bundle.py design.scad` writes `publish/design.scad`, one file with BOSL2 kept as an
   include, and checks it makes the same model. Upload that file.
4. On GitHub, or anywhere files go up as they are, ship every helper library the design includes or
   uses beside it, or the bundled copy, so the published files render on their own (rule SCAD-24).

## The viewer

The viewer (`viewer/README.md`) works the same way: each round writes `stl/view/` and `view.json`,
and `python3 <kit>/viewer/serve.py <project>` shows them. The person's notes come back in `notes/`.
