---
name: cad-apprentice-audit
description: The cad-apprentice clean audit of a finished design in Autodesk Fusion (Fusion 360) or OpenSCAD, for agents that can't start the cad-apprentice-auditor agent. It gives every rule in the kit a verdict from the project's README, decisions, build script or .scad file, pictures and print files, changes nothing, and returns a scorecard, a table of findings and the verdict for each rule. Use before a design is published or batch printed, or when the person asks for a design audit or review.
---

# Audit a design

If you didn't design this part (you were given the folders, or the person asked for the audit in a
new thread), you are the fresh agent: do the audit below, and don't hand it on.

If you designed it, the audit isn't clean in this thread. Where your app can start a fresh agent or
a new thread, start one and give it this skill, the design's project folder and the kit's folder,
nothing else; in Claude Code that agent is cad-apprentice-auditor. Where it can't, tell the person
to open a new thread and ask for the audit there, with the project folder's full path. Run it
yourself in the thread that designed the part only if the person says so, and write at the top of
the report that it isn't a clean audit.

**Find the kit:** the folder you were given; else the folder the person's guidelines name; else
`${CLAUDE_PLUGIN_ROOT}`, or two folders up from this file; else the folder named in
`~/Library/Application Support/cad-apprentice/kit.txt`. A folder is the kit only if it has
`rules.md` and `rules/audit.md`. If none is, say so and stop: don't download the kit or run setup.

Read the kit's `rules.md`, then `rules/audit.md` whole, and follow it. It lists what to read, the
audit's own rules (AUDIT-1–10), the verdict list and the report's form. Then read every rule file the
index's Files table lists, the ones the verdict list doesn't name included.

- **For the design, use only its project folder.** Don't ask the designer what they meant or read
  their conclusions. The project's files and the kit's rules are the evidence.
- **Change nothing** (rule AUDIT-3). No edits, no files written outside a temporary folder, no runs
  in Fusion, no `scad_run.py` in the project folder (a copy in a temporary folder is fine), no saves
  in the slicer.
- **Never invent a number** (rule AUDIT-1). Every finding points to a file and line, a picture, or a
  number you measured, and says how.
- **A verdict for every rule in the kit** (rule AUDIT-2), one row each, in the verdict list's order.
  Count your rows against the IDs in the rule files.
- **Count the person's decisions** (rule AUDIT-4): read `decisions.md` before judging.
- **Look at the pictures** (rule AUDIT-5), not only the text.

Return the report as your final message, in the five parts of rule AUDIT-10.
