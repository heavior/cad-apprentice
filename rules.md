# Rules

These rules are for designing parts with an agent, and for 3D printing them when they will be printed. Most hold in any CAD tool; where
one says how to do it in one tool, the kit supports two: Fusion 360 and OpenSCAD. This file is the index: the
rules that win, where each rule lives and which file to read for what.

Each rule's ID is its file's prefix and a number, like DESIGN-5, and code cites it ("rule DESIGN-5"). Look a
prefix up in the table below. The old rule numbers (rule 1–32 in `fusion/rules.md`) and the old unnumbered
rules and sections are mapped to the new IDs in [rule-id-map.csv](rule-id-map.csv).

Each rule's sources are in [sources/](sources/README.md), one file per rule file; the rules carry no
links to outside pages. "Not verified" means no source backs a number; "arithmetic" and "inference"
mean it was worked out, not looked up or measured (rule BASIC-10). Rules with no outside source come
from building designs with a person, and each sources file says which.

When adding a rule, first read the older rules on the same topic and the files that repeat them (the
skills, the template, `fusion/lib/README.md`). Change or merge any the new rule clashes with in the
same edit, so no two rules say different things. How to add one is in
[CONTRIBUTING.md](CONTRIBUTING.md).

## Rules that win

When two rules pull apart, the one higher in this list wins.

1. **The person's work and decisions stand.** Never edit or save another design without being asked,
   keep the person's own edits, and never ask again what `decisions.md` decides (rules BASIC-3, BASIC-9,
   FUSION-23, DOC-8).
2. **Sourced numbers only.** No source means "not verified"; never invent one (rule BASIC-10).
3. **No silent failures.** Something wrong stops the run with an error that names the step (rule
   BASIC-7).
4. **The person sees the design before any print file.** No STL, `.3mf` or commit until they say it's
   right (rules BASIC-5, BAMBU-2).
5. **Speed.** A step over its limit is fixed at once: in Fusion the 2 s time limit, in OpenSCAD a part
   over 10 s. Tuning under those limits waits for the parameter test (rules FUSION-1–8, SCAD-13).
   Speed makes a check cheaper; it never drops one, so rules 6–8 still hold.
6. **Never guess a tolerance** (rule DESIGN-13).
7. **Ranges tested before a design is called done** (rule TEST-4).
8. **A clean audit by a fresh agent before publishing** ([rules/audit.md](rules/audit.md)).

## Files

| File | What's in it | Rules |
|---|---|---|
| [rules/basics.md](rules/basics.md) | working with the person, pictures, the person's verdict, no silent failures, the stages of a job, the person's decisions, sourced numbers, fixing a note where it was drawn, approved parts frozen, notes planned before building, each part's note history, finding where the time went | BASIC-1–15 |
| [rules/design.md](rules/design.md) | names, parameters, favorites, details, edges, joints, how it will be made, the setup, parts that go together, the things a part works with, copying a real object from photos as a software project (research, make sense, trace, lines with their confidence, final build first, check early), markings as decals, parts that move, every photo matched to the model and checked, the feature's tests and the full test, the research keeping every detail, each part built and fixed as the real thing, a skeleton and a file per part, one keep-out body | DESIGN-1–45 |
| [rules/printing.md](rules/printing.md) | design for 3D printing, read only when the part will be printed: build-plate edges, overhangs and supports, pegs on their side, fixing print problems yourself, strength, fits, joining parts (screws, inserts, nuts, pins, snaps, splits, glue, magnets), text, large threads, hinges | PRINT-1–19 |
| [rules/testing.md](rules/testing.md) | how much to check, test prints, ranges and the parameter test, judging a build, a design's own checks, looking at a round as the person will | TEST-1–8 |
| [rules/project-doc.md](rules/project-doc.md) | the project folder and its README, so a person or a fresh session can pick a design up | DOC-1–8 |
| [rules/audit.md](rules/audit.md) | the clean audit by a fresh agent: a verdict on every rule, and the report | AUDIT-1–10 |
| [fusion/rules.md](fusion/rules.md) | Fusion only: speed, components, sketches, build scripts, features that survive changes, running a script, Fusion facts | FUSION-1–55 |
| [openscad/rules.md](openscad/rules.md) | OpenSCAD only: parameters and the Customizer, parts and colors, checks, speed, geometry traps, publishing to the Customize sites, BOSL2, threads, moving parts | SCAD-1–34 |
| [3dprinting/rules.md](3dprinting/rules.md) | Print prep only: from a finished design to a print project (a Bambu-format `.3mf`) and which slicer opens it: parts, STLs, filaments, orientation, updates, publishing | BAMBU-1–19 |

## Steps

| Step | Read |
|---|---|
| Any CAD job | BASIC, DESIGN, TEST and DOC, then FUSION while designing in Fusion or SCAD while designing in OpenSCAD |
| The part will be 3D printed (rule DESIGN-18) | PRINT too, from the first design round |
| Picking up an existing design | Its `README.md`, `decisions.md` and script first (rule DOC-7) |
| The design is approved and ready to print | BAMBU |
| Before publishing or a batch print | AUDIT, run by the auditor agent ([agents/cad-apprentice-auditor.md](agents/cad-apprentice-auditor.md)), or by the [cad-apprentice-audit](skills/cad-apprentice-audit/SKILL.md) skill where the app can't start that agent |
