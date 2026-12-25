# 3MF scripts: test plan

What the automatic tests for the 3MF scripts must cover, written as plain scenarios. Built
in the same overnight session as the
[cad_apprentice test plan](../fusion/tests/upsert-test-scenarios.md). How the scripts are
meant to work is in [3dprinting/rules.md](rules.md).

The scripts:
- **`build_3mf.py`** (this folder): STLs in, a Bambu Studio project out, one plate per object (a part, or parts joined with `--object`),
  settings copied from one of the person's projects. Exists.
- **`update_3mf.py`** (this folder): swaps new meshes into a project the person has tuned,
  keeping everything else (3dprinting/rules.md § Updating the 3MF). Built after this plan was
  written, so group U tests it as it is; it isn't rewritten.
- **`ranges_3mf.py`** (this folder): colour bands by height in a project that exists.
- **`paint_3mf.py`** (this folder): the seams a design asks for and the paint on the meshes, for the two
  above.
- **`heights_3mf.py`** (this folder): where height ranges and layer heights set by hand go when a part changes,
  for `update_3mf.py`.
- **The STL export** in a design's build script. Here it only matters as the input to
  `build_3mf.py`.

## 1. How the tests run

- **No Fusion, no screen.** Plain Python (stdlib `unittest`), and numpy for the tests that move paint or height ranges:
  without it they are skipped. Bambu Studio's command line only
  slices the results (below). Nothing is opened in Bambu Studio, and no screenshots are
  taken (3dprinting/rules.md: do it all in the background). So these tests can run any time, not
  only at night.
- **Test files, made by the test.** Small STLs written by the test itself, binary and ASCII:
  - a 20 mm cube
  - an L-shaped block with one big flat face, so it is clear which face is down
  - a long bar bigger than the bed
  - a part with a hole and an overhang
  - two STLs with the same file name in different folders
  - a broken STL (open mesh, or an empty file)
- **Reference settings.** The default, the folder `<kit>/3dprinting/template_3mf/`,
  as the docs say. Tests that need it as one file use `tests/run/template.3mf`, which
  `make_template.py` packs from the folder. B11 also uses a copy of your own `.3mf` with other
  printer settings, named by the `B11_REF_3MF` environment variable; if it is unset or missing,
  that part of B11 is skipped and listed, not failed.
- **Where it writes.** Only in `<kit>/3dprinting/tests/run/`. Never in a project
  folder. Every test runs the scripts with `TMPDIR` set to `run/tmp/`, and checks they leave nothing
  there. `update_3mf.py` backs up into `.backups/` next to the project, which in a test is
  inside `run/`. A check at the
  start and the end of the run: every `.3mf` under the `CAD_PROJECTS` folder (your design projects) is byte for byte the same as at the
  start. The tests' own
  `run/` folder is left out of it. A file the person saved during the run shows up here too.
- **How a result is read.** Every check opens the output `.3mf` as a zip and reads the XML and mesh
  files inside, as the scripts do. A helper turns a project into a plain summary:
  - plates, with names and which objects are on each
  - each object's name, filament, `source_file`, and transform
  - each object's mesh after its transform: size, volume, lowest point, and the area of triangles
    lying on z = 0
  - the global settings file

  Most checks compare two summaries.
- **Every slicer quit, and the U group alone.** `update_3mf.py` refuses to run while any slicer is
  running (`slicer.py`: a program inside a known slicer's `.app`, or inside the saved one), and when
  the list of running programs can't be read. The person's own window counts, and so does the
  slicing command line that the B tests start. So they quit every slicer before the night, and the
  U tests never run while a B test is running.
- **Slicing as the final check.** Try Bambu Studio's command line to slice every plate of an output
  (`--slice 0`, with output to the test folder). If it slices with no error and no warning about
  parts off the bed or floating, the project is printable. First check that the command line
  supports this on the installed Bambu Studio version; if it doesn't, mark these checks skipped and say so in
  the report. Never send anything to the printer.

## 2. Checks after every build

1. **One plate per part,** in the order the STLs were given, each named after its STL file without
   `.stl`.
2. **Each part sits on its own plate:** centred in that plate's bed, lowest point at z = 0, and
   inside the bed, unless it is bigger than the bed (then a warning was printed).
3. **Mesh kept:** each part's volume and size match its STL (turned, if `--down` was given), within
   0.01 mm and 0.1 % volume.
4. **Settings copied:** `Metadata/project_settings.config` is byte for byte the reference's.
5. **Filament:** every part uses filament 1, unless `--filament` names another slot (B18).
6. **Names:** object names have no `.stl`; plate names match the parts.
7. **Opens:** the zip is valid, and every file that `[Content_Types].xml` and the `_rels` files name
   is there.
8. **Slices** (if supported, see § 1).
9. **Nothing else touched:** the project-files check in § 1.

## 3. Scenarios

**(gap)** marks behavior seen in the code that the plan wants changed. Those run first.

### B. `build_3mf.py`: building a project
- **B1** One STL: one plate, the part in its middle.
- **B2** Six STLs: six plates in rows of 3, one bed plus a fifth apart, the way
  Bambu Studio lays them out.
- **B3** 1, 2, 3, 4, 5, 7, 9 and 10 STLs: rows of ⌈√n⌉ every time.
- **B4** Each `--down` face (`-z`, `+z`, `-x`, `+x`, `-y`, `+y`) on the L-block: the face named
  is the one at z = 0 (its triangle area there matches the face's area), and the volume is
  unchanged.
- **B5** `--down` on one part of several: only that part turns.
- **B6** A part bigger than the bed: a warning naming the part and both sizes, and the file is still
  written.
- **B7** The output file already exists: the script stops with its message and the file is
  untouched (byte for byte). This is what protects the person's tuned projects. Already in the code; kept as
  a regression test.
- **B8** A part with a hole and an overhang: the mesh survives unchanged (no faces lost or merged).
- **B9** Binary and ASCII STLs both work.
- **B10** STL paths with spaces and non-ASCII letters (real folders often have both).
- **B11** Reference settings from a different printer setup (if you have one among your own `.3mf`
  files): copied as is, and the bed size used for the plates is that project's.
- **B12** Running it twice into two new files gives the same plates, transforms and meshes.
- **B13** **(gap)** `--down` naming a part that isn't in the list is ignored with no message.
  Expected: a clear error naming the part.
- **B14** **(gap)** A face that doesn't exist (`--down part=-q`): today a Python `KeyError`. And
  `--down part` with no `=`: today a `ValueError`. Expected: a clear error listing the six faces.
- **B15** **(gap)** Two STLs with the same file name from different folders: their objects collide
  by name. Expected: a clear error, nothing written.
- **B16** A broken STL: an empty file, or one that isn't there. Expected: a clear error naming
  the file, nothing written, no temp file left. An open mesh builds: the script doesn't repair
  meshes, and Bambu Studio says so when it opens the file.
- **B17** Each part's component only moves it to where its STL put it; the turn from `--down` is on
  the object's item in `3D/3dmodel.model`. Expected: no component holds a turn, and the sizes and
  centres after the item's transform are right (§ 2).
- **B18** A multicolor object: `--object badge=frame,inlay,strip` with `--filament inlay=2` and
  `--filament strip=2`, plus a loose cube. Expected: two plates (badge, cube); the badge's parts
  named after their STLs on filaments 1, 2, 2, still placed as their STLs put them; the cube on
  filament 1. Clean errors for a slot the settings don't hold, a part that isn't in the list, and
  `--down` on a part inside an object.
- **B19** **(gap)** A reference `.3mf` with no `project_settings.config` (a plain 3MF from another
  program): once a `KeyError`.
  Expected: the reference is checked first, a clear error, nothing written. The same for a
  reference whose `printable_area` lists the bed corners out of order (Bambu Studio would slice
  plate 1 again in place of every other plate, with no error).
- **B20** No plate pictures: no `.png` in the zip, no plate naming one, and no `_rels` file pointing
  at a missing one. Bambu Studio's slice (§ 1) doesn't complain.
- **B21** No `--approved`, or a blank one: a clear error naming the flag, nothing written (the person sees the design before any `.3mf`).
- **B22** Parts named `a&b` and `c<d"e>`: the project's XML reads back, and the plates carry those
  names.
- **B23** The `.3mf` is written to a temp file next to it and linked in, so a crash leaves no
  half-written project and a file that appeared meanwhile is never overwritten: no `.tmp` is left.
- **B25** A seams file with a part that isn't there, of the wrong shape, or with a line off the part: a clear error, nothing written.
- **B26** `--seams`: a line up the front of one part, and one on a part turned with `--down`. Both are said to
  cover the whole height, a part with no line gets no paint, and in the sliced result every outer wall of both
  starts on its line.
- **B27** An STL with a word for a number, a missing corner or a point that is no number: a clear error, nothing written.
- **B28** A part whose name has an accent, given to `--seams`, `--filament`, `--down` or `--object` with the accent
  written the other way: it's found.

### U. `update_3mf.py`: new meshes into a tuned project
Runs alone, with every slicer quit (§ 1).

Each scenario starts from a project made by `build_3mf.py`, then "tuned" by the test the way a person
would in Bambu Studio: a changed global setting, a per-object setting (infill), a part turned and
moved, a second copy of one part, two parts packed onto one plate, a renamed plate, a locked plate,
a filament change, and a modifier inside one object. Then the STLs change and the update runs.

- **U1** One STL changes: only that object's mesh changes. Every setting, transform, copy, plate,
  name and filament stays, compared field by field with the tuned project.
- **U2** A changed part keeps its spot: it doesn't jump on the plate (`source_offset`).
- **U3** A part with two copies: both get the new mesh.
- **U4** A part that got bigger and no longer fits its plate: a warning, nothing moved.
- **U5** A new STL: a new plate named after it, nothing else moved.
  *Read in the run:* when the new plate gives the grid a new column (4 plates to 5),
  Bambu Studio puts plate 3 onwards somewhere else. So "nothing moved" means each part keeps its
  spot on its own plate. The test checks that, and the script now moves parts with their plate.
- **U6** An STL that's gone: reported. Its object and plate stay.
- **U7** No STL changed: the file is byte for byte the same, and the run says nothing changed.
- **U8** Matching by `source_file`, not by name: a part renamed in Bambu Studio still updates.
- **U9** The modifier inside an object is kept when the object's main mesh changes.
- **U10** A backup is written to `.backups/` next to the project before the file is changed, and
  putting the backup back gives the original byte for byte.
- **U11** A slicer is running: the update stops, names it and asks the person to save and quit it
  first. The script checks each program's path in the process list (`ps … comm=`), not file
  locks, so the stand-in is `/bin/sleep` started with the program name
  `run/tmp/BambuStudio.app/Contents/MacOS/BambuStudio`, which `ps` shows as its path, and stopped
  after. (A copy of `/bin/sleep` at that path is killed by macOS as it starts, exit 137.)
  OrcaSlicer, a saved app off the list and an unreadable process list are in the S group.
- **U12** The result slices (§ 1), and the update of the update (U1 run twice) changes nothing.
- **U13** Spacing when a plate prints by object (the template prints by object on
  purpose). It prints one part to the top before the next, so parts on one plate need the
  head's clearance between them (`extruder_clearance_max_radius`, 68 mm). alpha grows from its
  middle towards delta, which shares plate 1:
  a) alpha 70 mm: a warning naming plate 1, alpha and delta renamed. Nothing moved.
  b) alpha 40 mm, more than 68 mm away: no warning.
  c) alpha 70 mm, but plate 1 set to print by layer (Bambu Studio's per-plate order, the way the
  bridge's plate 1 is): no warning, since a plate's own order wins.
- **U14** No `--approved`: a clear error naming the flag, and the file is byte for byte the same.
- **U15** `--down`: a new part `epsilon=+x` lies on its +x face, and `beta=-y`, a part already in
  the project, keeps its turn with a note saying so. `ghost=-y`, a name with no STL, stops it with
  the list of parts, and the file is byte for byte the same.
- **U16** New parts named `a&b` and `c<d"e>`: the project's XML reads back with those names. Then
  `a&b` changes and is updated in place, found by its file name, not added again.
- **U17** Two STLs named `gamma.stl` in different folders: a clear error, and the file is byte for
  byte the same.
- **U18** The modifier's mesh sits in the lowest-numbered object file, which new parts are built
  from. A new part is added: its file holds only its own object, no object id is used twice,
  alpha keeps its modifier, and the project slices.
- **U19** `--seams`: painted on a part whose mesh didn't change, moved, taken off with an empty list, and on a new
  part. The run doesn't call that a new mesh. The same seams again leave the file byte for byte the same. A part with no STL given keeps its
  paint, with a note.
- **U20** Seam and support paint stay when the part gets taller, and the run says which heights the seam paint
  no longer covers. When the painted face is gone, a warning. Needs numpy; skipped without it.
- **U21** A wrong seams file, or paint to move with no numpy: a clear error, and the file is byte for byte the
  same.
- **U22** A part with two height ranges gets a thicker slab: the ends move with the shape, the settings and the
  other parts' ranges stay. `--heights` in a second run moves one end more and nothing else. Needs numpy.
- **U23** Layer heights set by hand: the same points on a taller, a lower and a wider part, with the end at the
  new top. The sliced G-code has the fine layers. A pause on the plate stays, with a warning.
- **U24** A range with no place on the new shape, a wrong `--heights`, or no numpy: a clear error, and the file is byte for
  byte the same. Both ends given one height: the range goes. Needs numpy.

- **U25** A part on its side, and one scaled to twice its height: seams and ranges use the heights on the plate.
  Needs numpy.
- **U26** The check before saving finds a changed setting, order, layer height curve or range, and stops the save.
- **U27** Mesh files with other names and no `p:UUID`, and a link to the project: updated, and the link stays, with
  the backup beside the project. A mesh kept inside `3D/3dmodel.model`, of any part: a clear error, and the file is byte
  for byte the same. A new part gets a link number no other has.
- **U28** Brim ears put on by hand stay, with a warning when their part changed.
- **U29** A name with an accent finds its part, however the accent is written, also in the seams file and `--heights`.
  Two files with the name written both ways stop the run.
  Needs numpy.

### H. `heights_3mf.py`: height ranges and layer heights
Its functions only, with no slicer and no project, so it runs with a slicer open. H1–H6 and H8–H10 need numpy.
- **H1** A range on a neck between a foot and a head stays on the neck when any of the three gets taller or
  lower, also when the total stays the same.
- **H2** An end 1 mm past a feature stays 1 mm past it. One past the part's top stays past it.
- **H3** A wider part of the same height: nothing moves.
- **H4** An end on a plain wall that got taller is a guess, with one warning for each end that names `--heights`.
- **H5** A feature that is gone is never passed over in silence. Both ends given one height take the range out.
- **H6** A height given wins over the shape. Ranges that would overlap are refused.
- **H7** Layer heights set by hand keep their points, digit for digit; only the end moves to the new top.
- **H8** Two ends that landed at one height: the warning asks for the ranges again, since `--heights` can't tell them
  apart. One that was taken out doesn't count.
- **H9** A range that ends at the part's top still does after the project rounded its numbers.
- **H10** A part as tall as before with another base: the ends stay, with no guess. With a thicker floor, an end on
  its plain wall is a guess.

### P. `paint_3mf.py`: seams and paint
Its functions only, with no slicer and no project, so it runs with a slicer open. P7, P8 and P11–P14 need numpy and
are skipped without it: `uv run --no-project --with numpy python3 3dprinting/tests/run_tests.py` runs them all.
- **P1** Paint codes read back as written, cut triangles too; a broken one is refused.
- **P2** The seams file: lines, width and block; broken files stop with what is wrong.
- **P3, P4** A line paints the skin it lies on, a later one wins where two overlap; one inside the part stops the
  run, one that runs past the part is a warning.
- **P5** The heights the paint leaves to the slicer, also for a part turned over.
- **P6–P8** Paint moved to the same mesh in another order, to one cut up anew, and to one whose face moved 1 mm:
  it stays. A face 5 mm away: lost, and counted.
- **P9** The same seams are recognised, also when only the face differs.
- **P10** The design's seam beside support paint on the same face, with every triangle cut from another corner: both
  at their place.
- **P11** A part drawn somewhere else, and taller too: the paint finds its face, also when a corner of the old
  part is where another one of the new part is.
- **P12** Lost paint is counted: one face of two, a top, half a face, a small pocket, and a face that moved a
  little over 2 mm.
- **P13** Paint that can't be read: one line with the number of triangles, and none when the face didn't change.
  With new seams from the design in its place, nothing is said.
- **P14** A box and a round part made a little larger or smaller where they are: the paint stays.

### R. `ranges_3mf.py`: colour bands by height
Runs with a slicer open too: R1–R5, R7, R10 and R11 call the script's functions and save copies in
`run/`; R6 starts the command line, which then only gets as far as its refusal. The base project:
`tall` (20 × 20 × 40 mm) and `small` (a 10 mm cube), built by `build_3mf.py`.

- **R1** The parts are listed in the order of the build items in `3D/3dmodel.model`, with their heights.
  With `model_settings.config` saved in the other order, `tall` is still range object 1 (R1b).
- **R2** Slot 1 white, slot 2 pink like slot 1, two bands on `tall`: the ranges file holds them
  on range object 1 with filament 2. Slot 2 is slot 1's filament; slot 1 keeps everything but its
  colour; every printer and process setting stays; no other file in the zip changes.
- **R3** A band on `small` goes on range object 2, and `tall`'s stay.
- **R4** Bands that overlap, a slot the project doesn't have, a part with no such name, a
  `--filament` slot past the last: each stops it.
- **R5** `--clear tall` with no other bands: the ranges file goes.
- **R6** The command line: no `--approved` stops it, the file byte for byte the same. With
  a slicer open it refuses the same way; quit, it saves with a backup.
- **R7** The striped project slices, and plate 1's G-code changes to filament 2.
  *Found in the first run:* copying slot 1 into slot 2 copied `printable_area` too (4 points, 2
  filaments), and the bed lost its shape: "One of the plate is empty". `make_template.py` now
  copies only the settings Bambu Studio's filament profiles name.
- **R10** A new band takes the part's own layer height, or the project's when it has none. A band in the place of
  an old one, moved or resized a little too, keeps the old one's other settings.
  Its other settings are named when no new band has them.
- **R11** The check before saving finds a band with another height or layer height than asked.

### T. `make_template.py`: the template's filaments
- **T1** `--filament 1=OTHER.3mf:1` copies one filament slot's settings from another project: every
  `filament_*` setting of slot 1 changes to the other project's, slot 2 and every non-filament
  setting stay, the slot's colour stays, and `print_sequence` is still "by object". Done by hand
  once to make slot 1 PLA Basic, copied from another project: 38 settings changed, 3 empty mixed-filament fields not copied. No automated test yet.
- **T2–T4** Which slicer's filament profiles name the settings to copy: Bambu Studio's first,
  even with another slicer saved (T2); the saved slicer's when there is no Bambu Studio (T3);
  neither, so a note, and only `filament_*` settings count (T4). In `test_slicer.py`.
- **T5–T7** A .3mf made to harm, not by a slicer. A file named to land outside the folder
  (`../`, `./`, an empty part, a leading `/`, a colon as in a drive `C:`, backslashes) stops `make_template.py`, `update_3mf.py` and
  `build_3mf.py` before anything is written; a name with `..` inside it is fine (T5). One that
  unzips to more than the limit (2 GB) stops all three before a file is read (T6). The folder
  writer checks every name before it removes the older template, and refuses one that is also a
  folder of another (T7). In `test_slicer.py`.

### S. `slicer.py`: which slicer, and is one running
No slicer is installed or opened for these: the apps are empty `.app` folders with an
`Info.plist`, in a temporary folder; the data folder is a temporary home; `open`, `osascript`,
`ps` and `pgrep` are fake scripts first on the path where a test needs them; a running slicer is
`/bin/sleep` started under the app's program path, as in U11, with a made-up app id. Every S test
sees the process list without any app outside its own temporary folder, except macOS's own in
`/System` (the Dock, loginwindow). So a slicer the person has open, wherever it lives, doesn't
change the results, and `--quit` only ever reaches the fake `osascript`.
- **S1–S7** Finding: nothing found; Bambu Studio and OrcaSlicer compatible; PrusaSlicer and Cura
  by version (2.7.3, 5.11.0, and 5.11 is 5.11.0), SuperSlicer too old, Orca's forks likely; versions compared as
  numbers; no `Info.plist` or a broken one; one folder deep in `/Applications` only; names match
  ignoring case and spaces.
- **S8–S14** The saved pick: `--use` by name and by path (an app folder only), keeping other keys; an app off the list
  by path; a name not found, a path not there, two copies of one name; a saved path gone; a broken
  `slicer` or a broken file counts as not set, and a set leaves it alone, but the running check
  can't tell then: the update goes on, with a note to fix or delete the file (an unreadable one
  asks for the person's OK to run it instead); a data folder that can't be written prints the
  command to run in Terminal; off a Mac.
- **S15–S19** The running check: names each app, counts an app off the list only when saved or
  asked about; a command line that only mentions a slicer doesn't count; says it can't tell when `ps`
  and `pgrep` both fail, when `ps` has no `/sbin/launchd` as pid 1 (the list may be partial, or
  show bare names), when `pgrep` finds no loginwindow or Dock, and off a Mac; `pgrep` when `ps`
  is refused (it reads whole command lines, so there a command line that names a slicer counts:
  it refuses more, never less); a saved path in another case still counts; `update_3mf.py` and
  `ranges_3mf.py` refuse and leave the file as it was, with OrcaSlicer or the saved app running;
  with no process list they update, with a note.
- **S20–S24** `--open`: the saved slicer, `--app` by path or name, never changing the pick; nothing
  saved: none found, one compatible used (also when the saved one is gone), several asked; refuses
  while a slicer runs, opens with a note when it can't tell; a failed open prints the plain command; a slicer that
  isn't compatible gets a note.
- **S25–S31** `--quit`: nothing running; quit by app id, then checked again; one that won't quit
  is reported; an app with no app id; can't tell; two slicers running, both quit; a quit that
  errors (a timeout) is reported with the slicer still running.
- **S32** `--open --app` with an app off the list that already runs refuses.
- **S33** `--use` on an app off the list warns that `--quit` quits it too; an empty name or path
  is refused.

### W. The words of the rules and skills
- **W1** No rule, skill or README runs Bambu Studio by name: `open -a BambuStudio`, `open -b`, `killall`,
  `pkill` or `pgrep` on Bambu, `quit app "BambuStudio"`, `tell application "BambuStudio"`. They go through `slicer.py`.
- **W2** The check catches those words and passes the new ones.

## 4. Order

1. The summary helper and the § 2 checks, proved on B1.
2. The **(gap)** scenarios B13–B15 and B19. Fix each in `build_3mf.py`, one commit per ID.
3. The rest of B, then R.
4. The U group, alone (§ 1). With a slicer open they can't run, and each is listed as a
   skip, "a slicer is open". A failure is fixed in `update_3mf.py`, one commit per ID.
5. Results in `<kit>/3dprinting/tests/run/results/`, and a short section in the night's morning
   report.

These need no Fusion, so in the overnight session they run while Fusion is busy, or first, if
the Fusion runner isn't ready. One at a time: S, W, P and H, B, R, then U.

## 5. Permissions and questions

Asked at the start of the night, in one list with the
[cad_apprentice plan's](../fusion/tests/upsert-test-scenarios.md) § 6, which repeats the
must-ask ones.

**Permissions:**

| What | Why |
|---|---|
| Run `/Applications/BambuStudio.app/Contents/MacOS/BambuStudio` from the shell (slice only) | Slicing test projects. No window, no printer |
| `python3` on the tests, `build_3mf.py` and `update_3mf.py` | Running them |
| Edit `build_3mf.py` and `update_3mf.py`; create the tests in `3dprinting/tests/` | Fixes and tests |
| Read the `.3mf` that `B11_REF_3MF` names and copy it into the test folder | B11 |
| `mkdir`, `cp`, `rm` in `<kit>/3dprinting/tests/run/` only, and a stand-in `sleep` there (U11) | Test output |

**Questions:**

| Question | Default |
|---|---|
| Which project is the reference for settings? | `template_3mf/`, as in 3dprinting/rules.md; the `B11_REF_3MF` file for B11 |
| Quit Bambu Studio before bed? | Must be quit (§ 1); the person does it |
