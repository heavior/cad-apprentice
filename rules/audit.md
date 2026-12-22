# Rules: The clean audit

A clean audit of a finished design, by a fresh agent that didn't design it, so it isn't anchored on
the designer's choices. Run it before a design is published, before a batch print of many copies, and
whenever the person asks for an audit or a review. The kit's auditor agent is
[agents/cad-apprentice-auditor.md](../agents/cad-apprentice-auditor.md); where the app can't start
that agent, the [cad-apprentice-audit](../skills/cad-apprentice-audit/SKILL.md) skill runs the same
audit. The index, the rules that win and the map of rule IDs are in [rules.md](../rules.md).

Give the auditor only the project folder and the kit's folder, never the designer's conclusions.

**What the auditor reads:**
- the project folder: `README.md`, `decisions.md`, the build script or `.scad` file, `pictures/`, the STL and `.3mf`
  files, and the last run's log and test results if they are there;
- every rule file in the [index](../rules.md)'s Files table: each rule is judged, the audit's own
  rules included. That table is the full list. A file in it that the verdict list below doesn't name
  still gets a row for each of its rules, and the report says the verdict list is behind.

## The audit's own rules

- AUDIT-1. **The auditor never invents a number.** Every finding points to a file and line, a
  picture, or a number the auditor measured with a read-only tool and says how. What it can't check
  is "not checked", with the reason.
- AUDIT-2. **Every rule in the kit gets a verdict, with no exceptions:** pass, error, warning,
  advice, decision (rule AUDIT-4), n/a or not checked, with what was looked at. "n/a" names what in this design makes the rule
  not apply. "Not checked" is for what leaves no trace in the files (how the agent worked in a
  session it can't see) or what needs something the auditor can't have (Fusion, a print). Count the
  rows against the [verdict list](#verdict-list).
  - **A missing run file** (`out/run.log`, `out/last-test.json`, a Fusion log): when the README says
    the run happened, the missing trace is a warning on the rule that asks for it. When nothing says
    so, the rule is "not checked", unless the auditor ran it on a copy (rule AUDIT-3): then it judges
    from that run and says where the result came from.
- AUDIT-3. **The auditor changes nothing.** It doesn't edit, write or delete a file in the project
  or the kit, doesn't run a build in Fusion (every run saves a version) and doesn't save in the
  slicer. It may run read-only tools, with any output in a temporary folder:
  `python3 <kit>/fusion/lib/cad_apprentice/precheck.py <build.py>`,
  `python3 <kit>/openscad/tools/scad_lint.py <design.scad> --publish`, OpenSCAD itself with its
  output in the temporary folder, reading STL and `.3mf` files with its own short scripts, and
  looking at pictures. It never runs `scad_run.py` in the project, which writes there; to check an
  OpenSCAD design's runs, it copies the project folder to a temporary folder and runs `scad_run.py`
  (a round, or `check`) on the copy, and says so in the report.
- AUDIT-4. **Count the person's decisions** (rule BASIC-9). Read `decisions.md` before judging. A rule
  the person chose to break, with a logged decision, is "decision", not an error; name the entry. A
  decision whose reason no longer holds (a fact changed) is advice, with both sides' trade-offs.
- AUDIT-5. **Look at the design, not only its files.** Open the pictures and judge each as the person
  would: does it match the spec and the person's sketches, does any part look wrong, misplaced,
  floating, too thin to print or upside down? Where the pictures don't show something the rules ask
  about, say so.
- AUDIT-6. **Check the numbers against each other.** Sizes in the README, the script's parameters,
  the spec and the STL bounding boxes must agree. A size with no source and no "not verified" label
  is a finding (rule BASIC-10).
- AUDIT-7. **Check the project document** (rules DOC-1–8): the files are there, the sections in
  order, the footer's hash matches the script, nothing under "Tests" that didn't run, and every open
  item says what would settle it.
- AUDIT-8. **Check it prints,** when it will be 3D printed (rule DESIGN-18). With no README to say,
  a design with build-plate chamfers, STLs, a `.3mf` or a print section counts as one that will be
  printed, and the report says that was inferred: from the pictures, the
  STL and `.3mf` files and the print rules (rules PRINT-1–19, BAMBU-1–19, DESIGN-5, DESIGN-16): the
  face on the plate, its edges, overhangs and spots that need support, walls under one printed line,
  parts that should be one, filaments, and the publish settings when it is going to be published
  (rule BAMBU-13). A design that won't be printed gets n/a here, naming what the README says about how
  it will be made.
- AUDIT-9. **Before publishing, check names and words:** no trademark in a name or a file (rule
  DESIGN-11), favorites a finished set of controls (rules DESIGN-3, DESIGN-8), and no text copied from a source in the
  README or the description.
- AUDIT-10. **The report has five parts, in this order:**
  1. **Coverage:** how many rules the kit's rule files hold, how many got a verdict, and "every rule
     considered: yes" or the ones missed.
  2. **Scorecard:** the count of each verdict (pass, error, warning, advice, decision, n/a, not
     checked), in total and per rule file.
  3. **Findings:** a table with severity (blocker, should fix, nice to have), where, what's wrong,
     the evidence and what to do. Blockers first. An error is a blocker when the design can't be
     printed, published or used as it is, else should fix; a warning is should fix; advice is nice
     to have.
  4. **The verdict for every rule,** in the verdict list's order.
  5. **What wasn't checked,** and what would check it.

## Verdict list

Every rule ID in these files gets its own row, in this order. List the IDs with
`grep -ohE '^ *- [A-Z]+-[0-9]+\.' <file>`, and count them against the coverage line.

| Rules | File | What to look at |
|---|---|---|
| BASIC-1–7 | [basics.md](basics.md) | Traces in the folder: pictures for each iteration, the person's verdicts and the spec in the README, errors in the logs. How the agent behaved in a chat it can't see is "not checked" |
| BASIC-8–10 | [basics.md](basics.md) | The "Where it stands" line, `decisions.md` and its entries, a source or label on each number |
| BASIC-11 | [basics.md](basics.md) | For a design the person left notes on: a gallery shot from each note's camera, retaken in the last round; the design's own rules at the top of the README's spec. How the agent took the notes in a chat it can't see is "not checked". n/a with that reason when there are no notes |
| BASIC-12 | [basics.md](basics.md) | Each part the person approved is in `decisions.md` with its commit and pictures, and the last round's pictures of it match them, or a later entry says the person agreed to the change. n/a with that reason when nothing was approved part by part |
| BASIC-13 | [basics.md](basics.md) | For a design the person left notes on: `plan.md` with each note, its status, and the plan grouped by part, with the clashes it found and the questions asked. How the work was handed to helpers in a chat the auditor can't see is "not checked". n/a with that reason when the person left no notes |
| BASIC-14 | [basics.md](basics.md) | For a design the person left notes on: `history/PART.md` for each part with checked notes, each entry with the words, the picture, what was wrong, what changed and a line that must stay true; the last round's check took every past note's picture again. n/a with that reason when the person left no notes |
| BASIC-15 | [basics.md](basics.md) | For work that ran over 45 minutes: `plan.md` has, after each long session, where the time went and what was changed to speed up the next one. A session in a chat the auditor can't see is "not checked". n/a with that reason when no session ran that long |
| DESIGN-1–14 | [design.md](design.md) | The script's names and parameters, favorites, comments, `max()` guards, clearances (DESIGN-13 with its source) |
| DESIGN-15–19 | [design.md](design.md) | Pictures against the person's sketches, rounds in the pictures and the script, one joint drawing, how it will be made and the setup in the README |
| DESIGN-20–26 | [design.md](design.md) | For a design with more than one part, in the assembled model and the README: parts that could merge, the kinds and count of fasteners, parts that go in only one way or are fully symmetric, locating features and lead-ins, one assembly direction with tool reach to every joint, how often it comes apart in the spec with joints to match, fits located part to part. A one-part design gets n/a for all seven, with that reason |
| DESIGN-27–28 | [design.md](design.md) | For a part that meets real objects: those objects modelled beside it, kept out of every STL and print project, the log's gaps and overlaps against them, each real size a parameter that drives both, and each size not measured marked so and listed for the person. A part that meets nothing gets n/a for both, with that reason |
| DESIGN-29 | [design.md](design.md) | Each pair drawn pressing into each other (a press fit, arms that bend round a post) is declared with its squeeze, and the log says the fit holds. No declared fit was cleared by shrinking or moving a part. A design with no such fit gets n/a |
| DESIGN-30–31 | [design.md](design.md) | For a model of a real object: research, then making sense, then the tasks, then the build with each task's photos checked as it lands and the full test at the end; each part's function and how it is made, joined and held in `spec.md`, and no part that wouldn't make sense on the real object, judged by looking at each part, not by a fixed list. A design that copies nothing gets n/a for both, with that reason |
| DESIGN-32 | [design.md](design.md) | For a model of a real object: a shape spec traced by a script (profiles, sections, wing and fin outlines) with its overlays on the photos, written before the model; each traced edge and section fitted to the shape the part really has (a straight line, otherwise a smooth spline, an arc only on a part made round) with its largest miss in the shape spec, and a wobble kept only with the photo that shows it. n/a for a design that copies nothing, with that reason |
| DESIGN-33 | [design.md](design.md) | For a model of a real object: lines in `research/lines/` on every picture of it (close-ups, the inside, drawings and renders of the real object too), `tools/curves.py check` passing: every long edge traced or skipped with why, only what isn't the object skipped; its part, kind, confidence and why; false lines marked, not deleted; each line the model builds on challenged against the other photos. n/a with that reason when nothing is copied |
| DESIGN-34–37 | [design.md](design.md) | For a model of a real object: a smooth body with no visible facets in the pictures, details on the skin that stop inside it (none showing on its hidden side), airfoils with rounded tips on wings, fins and blades, each detail item tied to a picture or marked a guess, overlay pictures of the model on the square-on photos in the project from the first round, and a handed-out build's first overlay read by the agent that handed it out. A design that copies nothing gets n/a for all four, with that reason |
| DESIGN-38 | [design.md](design.md) | For a model with markings (decorative or informative: paint, stickers, text, flat screens and instrument faces): they are decals in `decals.json` with SVG or PNG files, text as paths, none modelled as thin colored bodies; a seam, a panel line or a rivet is geometry or left out, never a decal. On a copy of a real object, each marking is in `spec.md` with its SVG, drawn before the model. n/a with that reason when there are none, the person asked for colored pieces, or a marking must show on the print |
| DESIGN-39 | [design.md](design.md) | For a design with parts that move: each one on a joint with the object's range (a range narrower than the object's has its source in `decisions.md`), and the last round's `out/hinges.md` with no clash. n/a with that reason when nothing moves, or for a Fusion design, which has no hinge test yet |
| DESIGN-40 | [design.md](design.md) | For a model of a real object: every photo in `research/cameras.json` of the exact object (the airframe) the model builds has a match and a check that passed on the current model, or `none` with why; a photo of another airframe says which; no inconsistency left open without a question to the person. n/a for a design that copies nothing, with that reason, or for a Fusion design, which has no photo match yet |
| DESIGN-41 | [design.md](design.md) | For a model of a real object: when the work is called done, every photo matched on the current model; each render that changed since its last check looked at beside the one before, and none worse. n/a for a design that copies nothing, with that reason, or for a Fusion design, which has no photo match yet |
| DESIGN-42 | [design.md](design.md) | For a model of a real object: every detail the model has (a shape, a size, a part, a marking, a change a person's note asked for) is in the research, in `spec.md` with the photo or close-up that shows it, and the page is rebuilt; a detail only in the model is a finding. A design that copies nothing gets n/a, with that reason |
| DESIGN-43 | [design.md](design.md) | Each part's module (in Fusion, component) opens with what it is as a physical object, one per real part; no filler block, wedge or one-spot cut that hides a defect; the notes' fixes, where written, change a part's own definition |
| DESIGN-44 | [design.md](design.md) | For a model too large for one file: a skeleton and a file per real part, each place where two parts meet written as an interface (the two parts, one shared function, the joint, who owns which side, checks that must stay true) and those checks run. Whether one file is too large is judgement: say why. n/a for a model in one part, with that reason |
| DESIGN-45 | [design.md](design.md) | For parts that must clear things that move or stand beside them: one keep-out body with every pose and the room round each, built from the measured sizes, shown see-through, and the last round's check of every printed part against it with no clash. n/a with that reason when nothing must be cleared |
| PRINT-1–19 | [printing.md](printing.md) | Build-plate chamfers in the pictures and the script, overhangs and support spots in the pictures and the STLs, pegs lying on their side, fixes said (rule PRINT-4: in the README, else "not checked"), the layer direction against the loads, wall thickness on parts that carry load, fits drawn to forgive the printer with a fit gauge behind each clearance and per side or on the diameter said, the joint picked by how often it comes apart, pilot holes, bosses, insert and nut pockets and clearance holes against their rules, pins lying down, snap arms, split pieces with keyed joints and the cut face down, the glue named, magnet pockets with the pause layer in the README, text and pin sizes, large threads (the thread angle read from the script or a cut view, pitch and turns, blunt starts and chamfers, the layer direction for fit or load, which face a buttress thread loads, walls behind the root, the clearance gauge, a seal that is not the thread), hinges (a bought pin, its hole's room and crush rib, teardrop holes pointing up as each part prints, knuckles wide along the pin and loaded along their layers, room to slide the pin in, a stop, the checks and a hinge test print). A design that won't be 3D printed (rule DESIGN-18) gets n/a for all nineteen, with that reason; a one-part design gets n/a for PRINT-8, 14 and 15, and a joint the design doesn't use (pins, snaps, magnets, large threads, hinges…) gets n/a naming it |
| TEST-1–7 | [testing.md](testing.md) | The README's "Tests" section, test logs, ranges in the script, the design's own checks |
| TEST-8 | [testing.md](testing.md) | The last round's pictures from every side, below and inside, and the hole check (`tools/holes.py`) run on its STLs with no hole left that has no plug; every plug in `holes.json` with its why. A look that found nothing is fine; one that wasn't done is a finding |
| DOC-1–8 | [project-doc.md](project-doc.md) | The project folder and its README, section by section |
| AUDIT-1–10 | this file | The audit's own rules. The auditor can't grade its own report, so each is "not checked: graded by whoever reads the report", unless a rule failed in a way the auditor saw (a number it couldn't measure, a tool it could not run) |
| FUSION-1–55 | [fusion/rules.md](../fusion/rules.md) | The build script (precheck, step names, keys, patterns, sketches), the run logs and their times. Rules on how a session ran Fusion (FUSION-9–14, FUSION-35) are "not checked" unless a log shows them. For a design not built in Fusion, all are n/a |
| SCAD-1–34 | [openscad/rules.md](../openscad/rules.md) | The `.scad` file (tabs, ranges, favorites, the Hidden tab, `paint()` and `in_part()`, `$fa`/`$fs`, debug marks, the thread gap and `$slop` or `tolerance`, the pasted joint helpers, the drivers and each `NOT_TOGETHER` with its reason), `scad_lint.py --publish`, `out/run.log`, `out/last-run.json` and `out/last-test.json` and their times, `out/hinges.md`, the bundle in `publish/`. For a design not built in OpenSCAD, all are n/a |
| BAMBU-1–19 | [3dprinting/rules.md](../3dprinting/rules.md) | The STL and `.3mf` files, the README's "Printing" section. A design not yet prepared for print gets "not checked" for BAMBU-1–2 (no `.3mf` or OK to judge yet) and n/a for BAMBU-3–19, with that reason; one that won't be printed, or is sliced in another tool, gets n/a for all |
