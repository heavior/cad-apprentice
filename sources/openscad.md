# Sources: OpenSCAD

Where the rules in [openscad/rules.md](../openscad/rules.md) come from, and which rules each source
backs. The rules themselves don't link here or anywhere else; this file is for a person checking a
rule or updating it.

Read 2026-12-07 and 2026-12-08. Every link below loaded when it was read. The OpenSCAD manual pages
describe releases up to the 2025 snapshots; where a rule gives a number from a local test, that test
ran on OpenSCAD 2026.10.11 with BOSL2 2.0.791 (see From practice).

## Sources

### OpenSCAD manual

- [Customizer](https://en.wikibooks.org/wiki/OpenSCAD_User_Manual/Customizer): OpenSCAD user manual. Only main-file values show; values must be literals; the list stops at the first brace and at an empty `__Customizer_Limit__` module; label comment on the line above; dropdown, slider and tab syntax; `[Hidden]` is case-sensitive; ranges are guessed when missing; parameter sets in JSON, hidden values written but not read back, a set value can't be overridden with `-D`; the old Thingiverse Customizer had no checkbox. Rules SCAD-1, SCAD-3, SCAD-4, SCAD-27, SCAD-28 and SCAD-30.
- [General (variables)](https://en.wikibooks.org/wiki/OpenSCAD_User_Manual/General): OpenSCAD user manual. Last assignment wins for the whole scope, with a warning; overrides from include, `-D` and the Customizer are silent and evaluated in place; braces after an operator make a scope; `is_undef()`; numbers are binary floats. Rules SCAD-2, SCAD-9 and SCAD-12.
- [Other language features](https://en.wikibooks.org/wiki/OpenSCAD_User_Manual/Other_Language_Features): OpenSCAD user manual. `$fa`, `$fs`, `$fn` defaults and limits, why a global `$fn` is a poor idea, a multiple of 4 keeps flats on the axes, `$fn` above 128 not advised; `render()`. Rule SCAD-13.
- [Rendering](https://en.wikibooks.org/wiki/OpenSCAD_User_Manual/Rendering): OpenSCAD user manual. Preview against full render, `$preview` true only for PNG on the command line, coarse preview with `$preview`, `$fn` passed per module, convexity affects preview only. Rules SCAD-13 and SCAD-21.
- [Using OpenSCAD in a command line environment](https://en.wikibooks.org/wiki/OpenSCAD_User_Manual/Using_OpenSCAD_in_a_command_line_environment): OpenSCAD user manual. `-o` picks the format, `-D` with shell quoting, `-p`/`-P`, `--hardwarnings`, `--summary` and `--summary-file`, PNG camera flags, `--backend`; exit codes not described. Rules SCAD-10, SCAD-15, SCAD-21 and SCAD-30.
- [Include statement](https://en.wikibooks.org/wiki/OpenSCAD_User_Manual/Include_Statement): OpenSCAD user manual. `include` pastes the file and lets the main file override its values; `use` brings only modules and functions; search order for library folders. Rules SCAD-12, SCAD-23 and SCAD-24.
- [CSG modelling](https://en.wikibooks.org/wiki/OpenSCAD_User_Manual/CSG_Modelling): OpenSCAD user manual. `difference()` keeps the first child; faces that only touch give undefined results; cutters should reach past the faces they cut. Rules SCAD-18 and SCAD-19.
- [Transformations](https://en.wikibooks.org/wiki/OpenSCAD_User_Manual/Transformations): OpenSCAD user manual. `offset()` with `r` and `delta`, the offset fillet, `minkowski()` cost, hull 2D before extruding, `mirror()` moves rather than copies. Its note that colors show only in preview is out of date for 3MF export (see From practice). Rules SCAD-13 and SCAD-22.
- [Primitive solids](https://en.wikibooks.org/wiki/OpenSCAD_User_Manual/Primitive_Solids): OpenSCAD user manual. `cube` and `cylinder` defaults, named parameters after the first named one, circles as inscribed polygons and the outer-radius formula. Rules SCAD-19 and SCAD-20.
- [2D to 3D extrusion](https://en.wikibooks.org/wiki/OpenSCAD_User_Manual/2D_to_3D_Extrusion): OpenSCAD user manual. `linear_extrude` starts at z = 0; a `rotate_extrude` profile must stay on one side of the Y axis, touching it only along a line; no threads from it. Rules SCAD-19 and SCAD-22.
- [Conditional and iterator functions](https://en.wikibooks.org/wiki/OpenSCAD_User_Manual/Conditional_and_Iterator_Functions): OpenSCAD user manual. A for loop builds one branch per value and unions them; `intersection_for()`; values set in an if block don't leak out; `[0:2:5]` stops at 4. Rules SCAD-2 and SCAD-22.
- [User-defined functions and modules](https://en.wikibooks.org/wiki/OpenSCAD_User_Manual/User-Defined_Functions_and_Modules): OpenSCAD user manual. Modules can't return values, last assignment applies to the whole scope, names in plain letters, digits and underscores. Rules SCAD-2 and SCAD-24.
- [Modifier characters](https://en.wikibooks.org/wiki/OpenSCAD_User_Manual/Modifier_Characters): OpenSCAD user manual. What `#`, `%`, `!` and `*` do, all meant for debugging. Rule SCAD-32.
- [Tips and tricks](https://en.wikibooks.org/wiki/OpenSCAD_User_Manual/Tips_and_Tricks): OpenSCAD user manual. Rounding 2D outlines with paired offsets, the slow minkowski fillet that adds points each pass, a mirror-copy module. Rules SCAD-13 and SCAD-22.
- [Export](https://en.wikibooks.org/wiki/OpenSCAD_User_Manual/Export): OpenSCAD user manual. Only the list of export formats, 3MF among them. No rule.

### OpenSCAD project

- [Issue 6159: multi-color 3MF export](https://github.com/openscad/openscad/issues/6159): OpenSCAD issue tracker. A 2025 release wrote two colored cubes as one color; a later comment traces it to the export path used with an older 3MF library and links a fix. Rule SCAD-8.
- [Mailing list: keeping colors for the slicer](https://lists.openscad.org/empathy/thread/XNI57CXWXZKRYCZNASC4RR2SMTRQ2UKZ): OpenSCAD mailing list. The slicer needs one object per filament; lazy union as a stopgap. Rule SCAD-8.
- [Mailing list: `$fn` against `$fa` and `$fs`](https://lists.openscad.org/empathy/thread/6PELHFREJT35JB2WWQW5XDCYQK2Q64IZ): OpenSCAD mailing list. No single global `$fn` suits all sizes; a printing setup of `$fa = 6` and `$fs` at half the line width; details under about 1 mm don't show in print; printed holes come out small. Rules SCAD-13 and SCAD-20.
- [OpenSCAD news](https://openscad.org/news.html): OpenSCAD site. Checked for release notes on the 2026 snapshots; none relevant. No rule.

### BOSL2

- [BOSL2 wiki home](https://github.com/BelfrySCAD/BOSL2/wiki): BOSL2 wiki. Install as a folder named BOSL2, `include <BOSL2/std.scad>`, which parts need their own include. Rule SCAD-23. The links for Writing-Documentation and Tutorial-Attachments-Overview served this same page.
- [shapes3d.scad](https://github.com/BelfrySCAD/BOSL2/wiki/shapes3d.scad): BOSL2 wiki. `cuboid()` and `cyl()` center by default, rounding or chamfer with `edges=` and `except=`, `teardrop=`, positional `cyl()` arguments. Rules SCAD-19 and SCAD-31.
- [rounding.scad](https://github.com/BelfrySCAD/BOSL2/wiki/rounding.scad): BOSL2 wiki. Rounded prisms need a joint under half the side; offset sweeps and their slow validity check. Rule SCAD-31.
- [Tutorial: rounding the cube](https://github.com/BelfrySCAD/BOSL2/wiki/Tutorial-Rounding_the_Cube): BOSL2 wiki. Built-in rounding and chamfer options, edge sets, other ways to round a box. Rules SCAD-13 and SCAD-31.
- [Tutorial: edge profiling](https://github.com/BelfrySCAD/BOSL2/wiki/Tutorial-Attachment-Edge-Profiling): BOSL2 wiki. Edge masks are tagged to cut and need `diff()`; a mask taller than half the next edge leaves a ridge. Rule SCAD-31.
- [Tutorial: attachment tags](https://github.com/BelfrySCAD/BOSL2/wiki/Tutorial-Attachment-Tags): BOSL2 wiki. `tag()` passes down to children, `tag_this()` for one object, `force_tag()` for shapes that aren't attachable, inherited tags keeping or cutting the wrong thing. Rule SCAD-31.
- [Tutorial: attachment color](https://github.com/BelfrySCAD/BOSL2/wiki/Tutorial-Attachment-Color): BOSL2 wiki. A plain `color()` on a parent overrides its children; BOSL2's own recolor works only without it. Rule SCAD-6.
- [Tutorial: basic positioning](https://github.com/BelfrySCAD/BOSL2/wiki/Tutorial-Attachment-Basic-Positioning): BOSL2 wiki. `anchor=`, `spin=`, `orient=` and the direction names. Rule SCAD-19.
- [Tutorial: attachment parts](https://github.com/BelfrySCAD/BOSL2/wiki/Tutorial-Attachment-Parts): BOSL2 wiki. Placing children on the inside of a tube with named parts. No rule; too narrow.
- [constants.scad](https://github.com/BelfrySCAD/BOSL2/wiki/constants.scad): BOSL2 wiki. `$slop` starts at 0, widens holes for fit, and is set after the include from a test print. Rules SCAD-20, SCAD-33.
- [threading.scad](https://github.com/BelfrySCAD/BOSL2/wiki/threading.scad): BOSL2 wiki. Rods, nuts, trapezoid and buttress threads, `starts`, `blunt_start`, `bevel`, `teardrop` on the Y+ side, 4 × `$slop` on an inside thread's diameter. Rule SCAD-33.
- [bottlecaps.scad](https://github.com/BelfrySCAD/BOSL2/wiki/bottlecaps.scad): BOSL2 wiki. Standard necks and caps ("400" bottle finishes, mason jars, PCO 1881). Read in the source code for the gaps: `sp_cap()` and `mason_cap()` add 2 × `$slop` plus a fifth of the thread depth, the bericap and 4841 caps 2 × `$slop`, the PCO caps have a fixed bore, and `generic_bottle_cap()` takes its own `tolerance` per side. Bottle neck pitches from the module's table (8 per inch from 18 to 24 mm). Rules SCAD-33, PRINT-18.
- [CONTRIBUTING.md](https://raw.githubusercontent.com/BelfrySCAD/BOSL2/master/CONTRIBUTING.md): BOSL2 repository. Contribution steps only, no style rules. No rule.

### MakerWorld Parametric Model Maker

These pages are a community-written reference, not the site's own documentation; each item there
says whether it came from a release note, a site worker or users.

- [Unofficial PMM docs, home](https://nelsonjchen.github.io/unofficial-makerworld-parametric-model-maker-openscad-docs/): community reference. Index only. No rule.
- [Compatibility rules](https://nelsonjchen.github.io/unofficial-makerworld-parametric-model-maker-openscad-docs/compatibility-rules/): community reference. Flatten local includes but keep BOSL2, default asset names, hex colors, font marker, multi-plate costs the STL download, oversize risk, no `// preview[...]`, don't call the special modules as helpers. Rules SCAD-24, SCAD-25 and SCAD-29.
- [Gotchas](https://nelsonjchen.github.io/unofficial-makerworld-parametric-model-maker-openscad-docs/gotchas/): community reference. Ten traps, among them the plate size a site worker mentioned (about 240 x 235) and heavy geometry timing out even when it renders locally. Rules SCAD-13, SCAD-24, SCAD-25 and SCAD-29.
- [Feature reference](https://nelsonjchen.github.io/unofficial-makerworld-parametric-model-maker-openscad-docs/feature-reference/): community reference. Color picker, multi-plate and assembly view, font picker, default upload names, the pinned BOSL2 commit, the fast backend on since 2025-03-13. Rules SCAD-23, SCAD-25 and SCAD-29.
- [PMM OpenSCAD API](https://nelsonjchen.github.io/unofficial-makerworld-parametric-model-maker-openscad-docs/pmm-openscad-api/): community reference. The special comments and module names, bundled libraries, font lists. Rules SCAD-23, SCAD-25 and SCAD-29.
- [Agent workflow](https://nelsonjchen.github.io/unofficial-makerworld-parametric-model-maker-openscad-docs/agent-workflow/): community reference. Check includes, imports, colors and fonts first, flatten, then add site parameters. Rules SCAD-24 and SCAD-25.
- [Publishing workflow](https://nelsonjchen.github.io/unofficial-makerworld-parametric-model-maker-openscad-docs/publishing-workflow/): community reference. Render locally with the defaults, pick single or multi-plate, check size, arrange and time risks before upload. Rules SCAD-13 and SCAD-25.
- [Model maker v0.9.0: multi-color](https://forum.bambulab.com/t/paramatric-model-maker-v0-9-0-support-multi-color-modeling/100160): Bambu Lab forum, release post. `color()` sets filament colors; a color the user picks must be hex; a colored cutter can leave its color on the cut. Rules SCAD-6, SCAD-7 and SCAD-29.
- [OpenSCAD multicolor](https://forum.bambulab.com/t/openscad-multicolor/81757): Bambu Lab forum. Modules picked by a color parameter with "all" for everything, one STL per color merged in Bambu Studio, a for loop making one mesh. Rules SCAD-5, SCAD-6, SCAD-8 and SCAD-22.
- [Color support not working in Bambu Studio](https://forum.bambulab.com/t/color-support-for-model-maker-not-working-properly-in-bambu-studio/241443): Bambu Lab forum. Overlapping colored bodies broke the 3MF download. Rules SCAD-7 and SCAD-8.
- [Model times out](https://forum.bambulab.com/t/parametric-model-maker-model-times-out-help/211145): Bambu Lab forum. Default size about 9.7 s locally and worked, larger size about 16 s and timed out; BOSL2 features cost time; per-part `$fn` saved under 1%; `render()` around a many-part difference. Rule SCAD-13.
- [Request timeout](https://forum.bambulab.com/t/parametric-model-maker-request-timeout/244142): Bambu Lab forum. Even a plain cube timed out for hours; test a cube to tell the site from the model; lower `$fn`. Rule SCAD-26.
- [Timeout on simple SCAD](https://forum.bambulab.com/t/parametric-model-maker-timeout-on-simple-scad/188591): Bambu Lab forum. Simple colored models failed during a site fault that staff later fixed. Rule SCAD-26.
- [Can the customizer timeout be increased?](https://forum.bambulab.com/t/can-the-openscad-customizer-timeout-be-increased/172769): Bambu Lab forum, question with no answers. Jobs with large imported meshes failed past about 3 s; meshes under about 500 KB worked. Rules SCAD-13 and SCAD-24.
- [3MF cannot be generated](https://forum.bambulab.com/t/parametric-model-maker-3mf-cannot-be-generated/133844): Bambu Lab forum. Staff confirmed oversized models fail 3MF generation since color support. Rule SCAD-25.

### Thingiverse and other

- [Customizer history](https://modelrift.com/blog/openscad-customizer-history/): blog. The old Thingiverse Customizer needed one file, failed on include and use, and broke on non-ASCII comments without a message. Rules SCAD-24 and SCAD-28.
- [Multi-color 3MF export](https://modelrift.com/blog/multicolor-3mf-export/): blog. One top-level colored shape per part, overlaps make the slicer choose, cut a pocket with `difference()` and a small overlap, lazy union in recent builds. Rules SCAD-7, SCAD-8 and SCAD-18.
- [Usage guide](https://github.com/nophead/NopSCADlib/blob/master/docs/usage.md): a large OpenSCAD library's guide. One module per printed part and per assembly, `render()` to cache differences in preview, assembly only in preview. Rules SCAD-5 and SCAD-13.
- [openscad-design skill](https://github.com/RobertCoop/openscad-mcp/blob/main/skills/openscad-design/SKILL.md): an agent skill for OpenSCAD (downloaded through the repository). Epsilon overlap, difference order, one module per part, read warnings, measure before pictures. Its claim that a failed `assert()` exits 0 did not hold in the 2026.10.11 test. Rules SCAD-5, SCAD-10, SCAD-15, SCAD-18 and SCAD-19. Each of its rules was weighed against these: most are kept, some changed, three left out.

### Not loaded

- Thingiverse Customizer pages (`thingiverse.com/customizer`, `thingiverse.com/app:22/instructions`): refused scripted requests (403).
- `customizer.makerbot.com/docs`: expired certificate. Its archived copy: the archive refused scripted requests.
- A forum mirror of an r/openscad thread on small circles: connection error.
- The Thingiverse Customizer running OpenSCAD 2025.03.25 with BOSL2 2.0.785 comes from the kit's own check; no loaded page confirms it. Not verified. Rule SCAD-23.
- A hackaday article on OpenSCAD colors: the guessed address gave 404.

## From practice

Tests run 2026-12-08 on OpenSCAD 2026.10.11 (fast backend, the default) and on the old backend where
noted, with BOSL2 2.0.791, from the command line:

- `--export-format param` lists only literal parameters above the first module; an expression and a
  value below a module were left out; hidden values were left out; an include above the parameters
  didn't hide them. Rules SCAD-1 and SCAD-3.
- A value reassigned in one scope printed its last value at the first spot, with a warning. Rule SCAD-2.
- `-p` with a set holding `w = 12` plus `-D w=15` built 12. Rule SCAD-30.
- Unknown module, missing include and unknown variable: warning, file written, exit 0. With
  `--hardwarnings`: exit 1, no file. Failed `assert()`: exit 1, no file. An empty top-level result:
  exit 1. Rules SCAD-9, SCAD-10 and SCAD-14.
- OpenSCAD crashed (signal 11) once in about 300 parameter-test trials, each rendering every part.
  The same call then passed six times out of six, and 1250 more runs of those calls, alone and ten at
  a time, never crashed. So the kit tries a crashed render once more. Rule SCAD-11.
- On the Mac, OpenSCAD crashed six times on 2026-12-10 as it started (a segfault in its locale setup),
  and each crash put up macOS's "quit unexpectedly" box. `tools/nocrash.py` holds that box back. It
  can't run under Apple's own `/usr/bin/python3`: macOS kills that one, with a crash report, when it
  takes its crash ports, so `scad.py` runs the wrapper under another python3, or without it. Rule SCAD-11.
- Echo prints 6 significant digits (`0.1234567` shows as `0.123457`). Rule SCAD-16.
- `--summary all --summary-file -` gives JSON with bounding box, facets and `simple`. Two cubes
  touching along one edge: old backend warned the mesh may not be a clean solid and reported
  `simple: false`; the fast backend reported `simple: true`. A cut flush with a top face came out clean
  on both. Rules SCAD-15 and SCAD-18.
- 21 rings with holes: `$fn = 200` wrote a 7.9 MB STL; `$fa = 6; $fs = 0.4;` wrote 1.7 MB. Rule SCAD-13.
- A 40 x 40 x 10 plate with 16 holes: 0.07 s plain, 3.5 s with a minkowski 1 mm sphere at `$fn = 32`.
  A BOSL2 rounded `cuboid` took about 0.25 s including the include. Rule SCAD-13.
- 3MF export: colors were kept; by default one object with colored faces; with
  `--enable=lazy-union` one object per top-level shape; a colored cutter's color stayed in the color
  list though its body was gone; overlapping colored cubes became two meshes sharing space.
  Rules SCAD-7 and SCAD-8.
- BOSL2's local `shapes3d.scad` has `circum=` on `cyl()`. Rule SCAD-20.

Tests run 2026-12-09, same versions, on two cable clips built for the same request:

- `include <BOSL2/std.scad>` alone: 0.21 s. A clip whose outline used BOSL2's region `offset()` and
  `union()` and an `offset_sweep()`: 10.4 s a part. A clip of the same kind built with OpenSCAD's own
  `offset()` and `linear_extrude()`: 0.1 s. Rule SCAD-13.
- The template's parts built with BOSL2 (`cuboid`, `up()`, `right()`): 0.2–0.3 s each. The same
  parts in plain OpenSCAD: 0.1 s each, with the same meshes. Rule SCAD-23.
- `--export-format param` evaluates the whole design: 10.6 s on the slow clip. With `part` set to a
  name the design doesn't have, it built nothing and wrote the same parameter file in 0.2 s. Rule
  SCAD-3.

- BOSL2 threads at `$fa = 6`, `$fs = 0.4`, one part each: an M8 rod 0.42 s, an M8 nut 0.51 s, a
  60 mm inside thread cut in a ring 0.65 s, a 90° trapezoid thread 60 mm across 0.48 s, an 80 mm
  buttress 0.38 s, an 86 mm mason neck 0.7 s and cap 0.46 s, an M10 teardrop hole lying down 0.59 s.
  With `$slop` unset, `get_slop()` returns 0. Rule SCAD-33.

Rules from building designs with a person and from the kit's own tools, with no outside source
beyond those listed for them: SCAD-4 and SCAD-5 (the hidden switches and `in_part()`), SCAD-6 and
SCAD-8 (the `paint()` module and the color volume check), SCAD-12 (sizes from parameters, the
`fixed-ok` note), SCAD-14 (asserts), SCAD-16 (`WALL` echo lines), SCAD-17 (the parameter test, the
same as the Fusion one), SCAD-21 (pictures from the exported meshes: preview speckled where two faces
met in the kit's tests) and the 10 s slow-part line in SCAD-13, which is a guess to revisit.

SCAD-34 comes from the kit's own tools and the kit author's chat of 2026-12-17 (Thu), with no
outside source. Facts it rests on, tested on OpenSCAD 2026.10.11 with Manifold: a function literal
works as a module argument; `lookup()` clamps at both ends; echo prints numbers to 6 significant
digits, so `joint_echo()` splits each number in three; a module body's assignments take effect
before its module calls, so `$joint` is set only for the children; a posed render and the unposed
STL moved by the same matrix differ by about 1e-13 mm³ on a 1151 mm³ part, so turning a part's mesh
gives the part drawn posed.
