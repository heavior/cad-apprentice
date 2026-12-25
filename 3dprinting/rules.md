# Rules: print prep for a Bambu-format .3mf

How to go from a finished design to a print project that is ready to print: a `.3mf` in Bambu
Studio's format, opened in the person's slicer. Each rule's ID is BAMBU and a number; BAMBU names the
file format, not the app. Designing for printing is in [rules/printing.md](../rules/printing.md), the rest
of designing in the shared rules and [fusion/rules.md](../fusion/rules.md); the index, the rules that
win and the map of rule IDs are in [rules.md](../rules.md).

## The printer

- The scripts and the settings template are set up for a **Bambu Lab X1 Carbon, 0.4 mm nozzle**,
  sliced in **Bambu Studio** (tested with 2.07). The `.3mf` opens in Bambu Studio, OrcaSlicer and
  Orca's forks; PrusaSlicer and Cura get the shapes only (below, "Which slicer").
- The projects so far mix Bambu PLA Matte and Bambu PETG HF.
- BAMBU-1. **Don't ask what's in the AMS.** Give each different filament the next slot, 1, 2, 3 and on, and
  the person matches them to the real spools in the slicer.

## Which slicer

The `.3mf` opens fully in **Bambu Studio** (tested) and **OrcaSlicer** (by its own docs; not yet tried
with the kit), and likely in Orca's forks (ElegooSlicer,
Snapmaker Orca, Creality Print, Anycubic Slicer Next; not tried). **PrusaSlicer 2.7.3** and later
and **Cura 5.11** and later open the shapes only: no plates, no filament per part, no settings.
Older ones don't open it.

- Before the first open, run `python3 <kit>/3dprinting/slicer.py`. It lists the slicers it finds,
  each with its version and whether it opens the file, the saved pick, and what's running.
- **A saved pick:** use it.
- **One compatible slicer:** use it, and save it with no question:
  `python3 <kit>/3dprinting/slicer.py --use <app path>`.
- **Several compatible ones:** ask once which one, then save it the same way.
- **Only a shapes-only one:** say what's lost (plates, a filament per part, the settings) and ask.
- **Only a likely or unknown one:** say it's not tried with the kit and ask before opening it.
- **None:** build the `.3mf` anyway, say where it is, and name Bambu Studio and OrcaSlicer (both
  free).
- **The save fails** (`not saved:`, as under an agent's command limits): use the pick for the rest of the session
  with `--app <app path>` on each open. Write it nowhere else. If the person chose among several,
  give them once, in one line, the command the script printed, to run in Terminal themselves, or
  to approve when the agent runs it. With one compatible slicer, say nothing: next time it's picked again. A
  pick that is neither saved nor a slicer the script knows is invisible to its running check: ask
  the person to quit it before a `.3mf` edit.
- **It can't tell what's running** (off a Mac, the process list can't be read, or
  `preferences.json` is broken): `--open` and the scripts that change a `.3mf` go on and print a
  note. Pass its advice to the person once: if a slicer has the project open, don't save there, open
  the file again; when the note says so, fix or delete `preferences.json`.
- **Without the kit's scripts,** ask the person which slicer they use.

## The job

- BAMBU-2. **First, the person sees the design** (rule BASIC-5). Unless they say otherwise, show them
  the finished design (pictures from the CAD tool) and wait for their OK before any STL for printing,
  `.3mf` or test-print offer. STLs the viewer showed during build rounds don't count. That holds after every design change too, not only the first one. Both `.3mf`
  scripts refuse to run without `--approved "<their words>"`: their OK on the design as it is now, or
  their words saying to skip the look.

Then rules BAMBU-3–7, in order:

- BAMBU-3. **Find the printable parts.** Every body that gets printed is a part. Leave out look-only bodies
  (like a stand-in for a bought part) and preview copies (a second copy placed only for the
  picture). Print one of each unique part, and write down how many the person needs of each.
- BAMBU-4. **Export each part as its own STL,** named after the part (`frame.stl`), in the project's
  `stl/` folder. Empty it first: STLs left from the viewer may be from parts that are gone. One body per STL. A multicolor part gets one STL per color, holding all the
  bodies of that color. Export with the library's `write_stl`, which always uses Fusion's
  High mesh refinement; the code check stops any other way.
- BAMBU-5. **Give each part a filament, by its job or its color.** Examples:
  - A part that takes load or heat (a holder, a clip) may want PETG; a show part, matte PLA.
  - A multicolor part is one STL per color. In the `.3mf` they become one object, a part per color,
    each with its own filament: `build_3mf.py --object badge=white,black --filament black=2`.
    The colors must not overlap (rule FUSION-17). `update_3mf.py`
    on such an object is untested: a new color STL may come in as an object of its own on filament 1.
  - Fit-test pieces print in the same filament as the real parts, or the test tells nothing.
  - Before the full print, suggest test prints for what's risky: fits, tolerances, thin or tricky
    features. The person decides whether to design them (rule TEST-2). When a value isn't known
    yet, offer a calibration piece (rule TEST-3).

  Write the choice down in the project README as a small table: part, count, filament, why.
- BAMBU-6. **Orient each part for the build plate.** The face that was designed to lie on the plate goes down:
  the face with the 45° build-plate chamfer (rule PRINT-1).
  This step is optional: sometimes the person says how to turn a part, sometimes they
  turn it in the slicer themselves. Either way, **a turn must be kept between runs**: the update
  below never changes a part's orientation.
  - A round peg lying on its side gets its flat cut in the design (rule PRINT-3), not here.
  - **A long part turned corner to corner must stay out of the bed's keepout.** Bambu beds keep a
    corner clear (`bed_exclude_area` in the project's settings, 18 × 28 mm at 0,0 on the X1C).
    Of the two diagonals, pick the one whose ends miss that corner (a rear fender, 2026-12-04).
- BAMBU-7. **Build the `.3mf` project** with all parts, their counts, filaments and orientation, and the seams
  you decided on (rule BAMBU-20), then open it
  in the slicer for the person to look at (rule BAMBU-11). They send it to the printer themselves. Use the script below.
  - **Group parts onto plates by judgement:** one part per plate, similar parts
    together, or everything on one plate, whatever suits the parts and the print. `build_3mf.py`
    puts one part on each plate; regroup after it when another layout fits better.
  - Name each plate after what's on it.
  - Save it in the project folder, next to `stl/`, named after the project (`<project>.3mf`), with
    no trademarks in the name (rule DESIGN-11).
- BAMBU-8. **Every print setting the person names goes into the `.3mf` the same turn** (infill,
  walls, supports, layer height, a pause at a layer for a magnet or nut: rules PRINT-11,
  PRINT-16), not only into a README or a listing. Set a project setting with `settings_3mf.py`,
  never by editing `Metadata/project_settings.config` by hand: Bambu Studio keeps only the settings
  marked changed in that file's `different_settings_to_system` (one entry for the process, one per
  filament, one for the printer) and puts the preset's value back for the rest when it opens the
  file. The script writes the value and the mark, and reads both back. A rear fender came out at 15%
  infill after the person asked for 100%, because the 100% was only written down (2026-12-04); a
  brim, speeds and accelerations written into the file without the mark never showed in the slicer
  (2026-12-16).

```
python3 <kit>/3dprinting/settings_3mf.py <project>/<p>.3mf      # what is changed from the presets
python3 <kit>/3dprinting/settings_3mf.py <project>/<p>.3mf --approved "<their words>" brim_width=5 outer_wall_speed=150
python3 <kit>/3dprinting/settings_3mf.py <project>/<p>.3mf --approved "<their words>" --filament 2 hot_plate_temp=65
```

  A filament setting without `--filament` goes to every filament. Like `update_3mf.py`, it refuses
  while a slicer is running and backs the file up first. It ends with the values to expect in the
  slicer, by where they show (process, filament N with its preset name, printer): pass those lines
  on when the file is reopened, so the person can check each one without having to ask.

## Updating the 3MF after the design changes

- BAMBU-9. **After the first build, never rebuild the `.3mf` from scratch. Change only the
  meshes.** The person tunes the project in the slicer: global, part and plate settings,
  orientation, extra copies and more. A new design iteration must swap in the new STLs without losing
  any of that. The steps are below.

What a Bambu `.3mf` holds (it is a zip):

| File inside | What it holds |
|---|---|
| `3D/Objects/object_N.model` | the mesh of each object, with what's painted on it (one object can hold several parts, like modifiers) |
| `3D/3dmodel.model` | where each object sits on the plate (a transform per part and per copy) |
| `Metadata/model_settings.config` | object and part names, per-object and per-part settings, the filament (`extruder`), `source_file` (the STL it came from) and `source_offset`, and the plate list: name, locked, which objects are on it |
| `Metadata/project_settings.config` | the global printer, filament and print settings |
| `Metadata/layer_config_ranges.xml` | height ranges: colour bands, and stretches with their own settings |
| `Metadata/layer_heights_profile.txt` | layer heights set by hand |
| `Metadata/custom_gcode_per_layer.xml` | pauses and filament changes by height |
| `Metadata/plate_N.png`, `top_N.png` | plate pictures |

The update, step by step:

1. **Quit the slicer** first, as in rules BAMBU-16 and BAMBU-17. Writing under an open,
   unsaved project loses the person's newest changes.
2. **Back up the old file** before writing: the script copies it to a `.backups/` folder next to
   the project, named with the date and time. The backups stay until the person
   deletes them.
3. **Match each new STL to its parts by `source_file`.** Every copy of that part matches too.
4. **Swap only the mesh** in its `object_N.model`. Keep every transform, setting, filament and plate.
   Use `source_offset` so the new mesh sits where the old one did and doesn't jump on the plate.
   What's painted on the old mesh (seams, supports, colors, fuzzy skin) moves to the new one, and its
   height ranges move with the feature they're on (§ Colour bands by height).
5. **A new part** gets its own new plate. **A part that's gone** is only reported; never delete the person's
   objects or plates.
6. Open the result in the slicer (rule BAMBU-11) and say what changed: which parts got a new mesh, any new
   plate, any part that's gone, any paint that was lost, any height range that moved.

The script: `<kit>/3dprinting/update_3mf.py`. It does steps 2–5; you do 1 and 6.

```
python3 <kit>/3dprinting/update_3mf.py <project>/<p>.3mf --approved "<their words>" [--down new_part=-y] [--seams <file with only the parts to change>] [--heights PART:OLD=NEW] <project>/stl/a.stl <project>/stl/b.stl ...
```

- `--down PART=FACE` turns a **new** part onto that face, like `build_3mf.py`. A part already in the
  project keeps its turn. PART is an STL's name without `.stl`; a name that matches none of the STLs given
  stops it, with the list of names.

- It refuses while a slicer runs (any the kit knows, and the saved one: a slicer doesn't show its
  open file in its command line, so any one could hold it). When it can't tell, it updates anyway
  with a note. It backs the old file up to `.backups/` next to it first (step 2).
- It refuses two STLs with the same file name: parts are matched by file name.
- Before it saves, it reads back every file it changed and checks the part count. On a mismatch it
  stops and leaves the project as it was.
- A changed part keeps the middle of its outline where it was and its bottom on the plate. It
  prints each part's old and new size.
- Paint stays where it was on the part. On a face that is gone, or moved more than 2 mm, it's lost,
  with a warning: pass that on, and say what needs painting again. Moving paint to a changed mesh
  needs numpy: when the script asks for it, run it again as `uv run --no-project --with numpy python3 ...`.
- `--seams` paints seams from the design in place of the ones in the file (rule BAMBU-20).
- `--heights PART:OLD=NEW` says where the end of a height range goes, when the script can't tell
  (§ Colour bands by height).
- BAMBU-10. **Parts on one plate need about 70 mm between them when the plate prints by object.** The
  template prints by object on purpose: the head finishes one
  part before the next, and `extruder_clearance_max_radius` (68 mm) is the room the head needs. The
  script warns when two parts on such a plate are closer, by their outlines. A plate's own print
  order, set in the slicer, wins: a plate that prints by layer can pack its parts close.
- `build_3mf.py` refuses to overwrite an existing `.3mf`, so a rebuild can't happen by accident.
- BAMBU-11. **Open the file with `python3 <kit>/3dprinting/slicer.py --open <file>`.** A plain
  `open -a` starts a new window every time: once, three Bambu Studio windows were left open on the
  same file. The script opens it in the saved slicer, and refuses while a slicer runs; then ask
  to quit it (rule BAMBU-16). Without the kit's scripts, look at the running apps first, and if
  none is the slicer, run `open -a "<slicer app>" <file>`.

## Colour bands by height

A part printed on its side can get stripes across its print height: the slicer's height range
modifiers print one stretch of the part's height with another filament. Like the
update, this changes the person's tuned project in place, so the slicer must be quit first.

```
python3 <kit>/3dprinting/ranges_3mf.py <project>/<p>.3mf
python3 <kit>/3dprinting/ranges_3mf.py <project>/<p>.3mf --approved "<their words>" \
    --filament 1=#FFFFFF --filament 2=#F5A9C8:like=1 \
    --range rear_fender:14.4-29.4=2 --range rear_fender:70.6-85.6=2
```

- With no change asked, it lists the filament slots and each part's height and bands.
- `--range PART:MIN-MAX=N`: heights in mm from the plate up. All bands of one part are given in one
  run; they replace that part's old ones. `--clear PART` takes them away.
- `--filament N=#RRGGBB:like=M` makes slot N the same filament as slot M in another colour, so a
  stripe prints in the same plastic as the rest. Only filament settings are copied, as the
  slicer's own filament profiles name them (Bambu Studio's first): some printer and process lists
  (the bed outline, the per-nozzle speeds) have as many values as there are filaments and were once
  copied by mistake, which left a bed Bambu Studio couldn't slice on.
- BAMBU-12. **Work the heights out from the design**, not by eye: where the part sits on the plate and which
  model axis is the print height. Keep a feature one colour by starting the band past it, and past
  its rounds (the fender's clamp: the ring plus the 2 mm round).
- A new band prints at the part's own layer height. One that takes the place of an old band
  (at least half of it lies there) keeps the old one's other settings.
- The `.3mf` keeps the bands in `Metadata/layer_config_ranges.xml`, numbered from 1 in the order
  of the build items in `3D/3dmodel.model`, not by object id.
- It refuses while a slicer runs (when it can't tell, it goes on with a note), backs the file up to `.backups/`, and reads
  everything back before saving, as `update_3mf.py` does. It refuses bands that overlap, a slot the project doesn't
  have and a part it can't find, and warns on a band outside the part.
- A height range is there for a feature, not for a height. When a part's shape changes, `update_3mf.py`
  moves the ends of its ranges (bands, finer stretches) along with the feature and keeps their settings.
  It prints each move: check it against what the range is for. Where it warns that an end is a guess, or
  stops because a range has no place, work the height out from the design and give it with
  `--heights PART:OLD=NEW`; ask the person when the design doesn't say. This needs numpy
  (`uv run --no-project --with numpy python3 ...`).
- Layer heights the person set by hand stay as they set them. Only their end moves to the part's new top,
  because Bambu Studio drops them all when they end anywhere else.
- Pauses and filament changes stay at their heights. The script warns when a part on
  their plate changed: tell the person to check them.

## Seams

Each layer's outer wall starts and ends at one spot, and those spots stack into a thin line up the
part, the seam. The slicer picks the spot itself and prefers a corner, so a part with a sharp edge
mostly hides its own seam. A smooth round part can't.

- BAMBU-20. **Decide on each part's seam before you build the `.3mf`.** Ask: would a line up this part
  show or get in the way where the slicer may put it, and is there a better place? Examples: a show
  part has a back, or a side that's hidden once it's mounted; a round part has no corner to hide the
  line; a wall slides, fits or seals against another part (not verified); a thin part bends, and the
  seam is a weak spot; the design has a panel line or a groove the seam can run in.
  - **The place is clear:** paint it, and tell the person which parts and where. **It isn't** (no side
    is plainly the back, or every place costs something): ask, and name the places you'd pick from.
    **A corner hides it already, or nobody will see it:** leave it to the slicer.
  - **Run the line up the whole height,** bottom to top as the part prints. On a layer with no paint
    the slicer picks again; both scripts say which heights are bare. A hole has its own wall and its
    own seam, so it needs a line of its own.
  - **Work the points out from the design,** and write them in `seams.json` in the project folder:

```
{"frame": [{"line": [[0, -15, 0], [0, -15, 40]]},
           {"line": [[20, 0, 0], [20, 0, 40]], "width": 4, "block": true}]}
```

  Each part goes by its STL's name, and the points are on its surface, in mm, in the STL's own
  coordinates. `width` is 2 mm when left out. `"block": true` keeps the seam away from that line.
  `build_3mf.py --seams <project>/seams.json` paints them; a line that isn't on the part stops it.
  - **An update keeps the paint without `--seams`.** Pass it only for a new part that needs a
    seam, or when a seam has to move, was lost or no longer covers the height, with only those parts in
    the file: it replaces all the seam paint on
    a part it names, the person's own too. If they painted that part themselves, ask first. An empty
    list takes a part's seam paint off.
  - **The person checks the seams** in the sliced preview, when they look at the project (rule BAMBU-11).

## Getting the 3MF ready to publish

Plates are grouped by judgement, as in rule BAMBU-7.

- BAMBU-13. **Prepare a published `.3mf` for strangers' printers:**
  - **Keep the person's own plates.** Ask which ones they tuned for their printing, and leave those
    as they are.
  - **Drop the calibration and test pieces** they no longer need, unless they want one kept.
  - **Supports only on the parts that need them.** Turn them off on every other part, so a
    stranger's print doesn't fill with them.
  - **A by-object plate keeps its parts 70 mm apart** (rule BAMBU-10).
  - Restructure with a one-off script on the zip, after the backup, like the update script; then
    open it for the person to check (rule BAMBU-11).

## The settings template

`<kit>/3dprinting/template_3mf/` holds the printer, print and filament settings, with no parts: every
new project starts from it. It is a `.3mf` unpacked, its files without the zip around them, so the
kit holds no binary file (a plugin directory sends any release with a binary file, other than
images and fonts, to a person for review). Made from a tuned project: 0.2 mm layers, 2 walls, 5 top and
3 bottom layers, auto brim; filament 1 Bambu PLA Basic, filament 2 Bambu PETG HF, each the
slicer's preset as installed. Never change a project's own filaments to make the template. Per-part settings (a brim on one part, no supports on another) stay in their own
project.

- BAMBU-14. **Build a new project from the kit's template, not from the person's other projects.**
  `build_3mf.py --slots "PLA Basic=#C12E1F,PETG HF=#D6EEFF"` gives it exactly the filaments its parts
  print in, each the slicer's preset with its colour, and works out the purge table from the colours
  as Bambu Studio does. `--slots` needs Bambu Studio installed; without it, leave it out and tell the
  person which filament and colour to pick for each slot. Use `--settings-from` only for a project the person names for it. For a
  printer other than the template's, ask for one they saved for that printer.
  **When the person tunes settings they want kept,** remake the template from that project once they
  have saved and quit the slicer:
  `python3 <kit>/3dprinting/make_template.py <project>/<p>.3mf`
  If that project's filaments aren't PLA Basic and PETG HF, add
  `--slots "PLA Basic=#000000,PETG HF=#FFFFFF"`. It prints what each slot started from.
- **To look at it in the slicer,** pack it into one file:
  `python3 <kit>/3dprinting/make_template.py <kit>/3dprinting/template_3mf template.3mf`.
  It has no parts: it is a settings source for `build_3mf.py`, not a project to print.

## Building the 3MF from the command line

- BAMBU-15. **Do it all in the background: no screen control.** Build and edit the `.3mf` from the
  shell, then open it once at the end so the person can look (rule BAMBU-11). Don't take
  screenshots of the slicer or click in it to check; read the files inside the zip instead.
- BAMBU-16. **When the slicer is in the way, ask, then quit it yourself.** That covers a `.3mf`
  edit, which needs it quit, and the slicer sitting on top of the CAD tool during a build.
  `python3 <kit>/3dprinting/slicer.py` lists what's running. Ask in one line that names every
  running slicer, since the quit closes them all, and on a yes run
  `python3 <kit>/3dprinting/slicer.py --quit`: it quits each running slicer by its app id, with a
  10-second timeout (without one, a quit hangs for 2 minutes), and checks again. Don't ask the
  person to quit it. PrusaSlicer shows an "only geometry was loaded" box on a kit file, so its quit
  may time out (rule BAMBU-17). Without the kit's scripts, ask, then run
  `osascript -e 'with timeout of 10 seconds' -e 'quit app "<slicer app>"' -e 'end timeout'`.
- BAMBU-17. **If Bambu Studio is set to save on its own,** don't ask whether to save; ask only to
  quit it. Other slicers: ask the person to save first. After the quit, check that it's gone
  (`slicer.py --quit` does; without the kit's scripts, look at the running apps). If it's still running, something is waiting on the person: look with a
  screenshot and tell them what's on screen. Don't click it. Once, Bambu Studio's save prompt could
  not be clicked anyway: the prompt is a separate process, and the screen tool refuses clicks on it with a Bambu Studio grant ("belongs to a different process").
  System Events lists no windows or buttons for Bambu Studio either. A timed-out quit doesn't always
  mean a prompt: that day it was on its home page with no project open, and a second quit worked.
- BAMBU-18. **Before handing over a `.3mf`, check each slot's filament against the written choice**
  (the table from rule BAMBU-5): its type (`filament_type`) and colour (`filament_colour`) in
  `Metadata/project_settings.config`. `--settings-from` brings the other project's filaments with
  its settings, and they can contradict the choice: a pendant test print came out in black, green
  and white PLA while its README said white, black and clear PETG (2026-12-09). When they differ,
  build it again with the right presets (`--slots`, rule BAMBU-14), or, if the person has already tuned
  the file, ask them to pick the filament in the slicer; never keep the wrong ones. But filaments the
  person picked and saved in the slicer win over both the table and any
  reference project. Before writing a `.3mf` again, check whether they saved it since the agent last
  wrote it (the file's time, or a diff against the last commit). If they changed a filament, keep
  their choice in the new file and change the table to match; never "correct" their file back to the
  table (the same pendant, 2026-12-09). The per-filament lists that hold two values per filament (a
  standard and a high-flow nozzle, as `filament_extruder_variant` shows) are grouped by filament:
  filament 1's two values, then filament 2's. Bambu Studio has no clear or translucent PETG profile
  for the X1C (not verified), so a clear slot uses PETG HF with a pale colour swatch; say so in the
  table.
- BAMBU-19. **Hard rule: never add G-code or a filament of your own to a `.3mf` unless the person asks
  for it.** G-code moves the machine, and a made-up filament can print too hot or too cold. Every slot
  you set up is one of the slicer's own presets, as installed. What the person saved in their project
  is theirs and stays through every update (rule BAMBU-18).
  - The kit's scripts refuse to add any, and `--settings-from` and `make_template.py` stop to ask when
    the source holds some. When the person asked for it, pass `--custom-approved "<their words>"`.
  - `settings_3mf.py PROJECT.3mf` lists what isn't the slicer's own. `settings_3mf.py PROJECT.3mf
    --standard --approved "<their words>"` puts the presets back and keeps each slot's colour. A slot built on
    another filament loses its own changed settings too. Run it only when the person asks.

The script: `<kit>/3dprinting/build_3mf.py`.

```
python3 <kit>/3dprinting/build_3mf.py <project>/<p>.3mf --approved "<their words>" --down arch_frame=-y <project>/stl/a.stl <project>/stl/b.stl ...
```

Settings come from the template folder (above), with the filaments `--slots` names (rule
BAMBU-14). `--settings-from OTHER.3mf` takes them from a project the person names for it, its
filaments too: check them against the project's choice (rule BAMBU-18). It refuses custom G-code and
filaments until the person's words are passed (rule BAMBU-19).

What it does, and why:

1. Writes every file inside the `.3mf` (a zip) itself, in plain Python, laid out the way Bambu
   Studio writes a new project. A slicer isn't needed to build it, only to open it. Each STL
   becomes one part. The parts named in one `--object` become one object, each part where its STL
   puts it; every other part is an object of its own.
2. Copies `Metadata/project_settings.config` from the template, or from `--settings-from`, as is
   unless `--slots` sets the filaments. Each part uses filament 1 unless `--filament PART=N` says another slot; the settings must hold
   that many filaments.
3. One `<plate>` per object in `Metadata/model_settings.config`, named after the object, and each
   object's `transform` in `3D/3dmodel.model` puts it in the middle of its plate. Plates sit one bed
   plus a fifth apart, in rows of ⌈√n⌉, as Bambu Studio lays them out.
4. `--down OBJECT=FACE` turns an object (a joined one turns as a whole) so that face lies on the plate (rule BAMBU-6).
5. `--seams FILE` paints the seams the design asks for (rule BAMBU-20).

It writes no plate pictures; Bambu Studio draws them when it opens the file (other slicers: not
checked).

Tests: [3mf-test-scenarios.md](3mf-test-scenarios.md), the plan for testing
`build_3mf.py`, `update_3mf.py`, `ranges_3mf.py`, `paint_3mf.py` and `heights_3mf.py`; `settings_3mf.py` has its own,
`tests/test_settings_3mf.py`.

## Open questions

- Does the plate picture in the `.3mf` need redrawing after a mesh swap, or does the slicer redo it
  on open?
