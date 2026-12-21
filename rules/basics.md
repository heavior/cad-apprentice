# Rules: Basics

Every CAD job, in any CAD tool: working with the person, pictures, the person's verdict, the stages
of a job, the person's decisions, sourced numbers and no silent failures. The index, the rules that win and the map of rule IDs are in [rules.md](../rules.md).

## Working with the person

- BASIC-1. **Be autonomous.** Work out what you can and write down your assumptions. The person can
  confirm them later. Don't ask about the obvious next step of a request. Do it. Asked to check where
  the original has fillets, add them too.
  - **Don't stop for a go-ahead on your own plan.** When the person asks for a change and you've
    worked out how, build it, test it and show the results. Pictures and a proposal come with the
    work, not instead of it.
- BASIC-2. **Sketch before CAD.** Before building anything, show a picture of how you understand the
  task and ask only the most important questions. A part made from scratch, not a copy of a real
  object, starts on its design page, with no research and no tracing: the person's pictures in
  `design/from-you/` and their words, as they gave them, in `design/brief.md`; your sketches in
  `design/sketches/`, each with a caption beside it (`01-side.png`, `01-side.txt`).
  `python3 <kit>/tools/design_page.py PROJECT_DIR` checks the folder and writes the page; the viewer
  shows it at `/design`, where the person looks at each picture, comments on it, sketches and writes
  notes. The first build waits until `design_page.py` passes and the person has seen the page and
  said the sketches are right.
- BASIC-3. **Never edit or save another design without being asked.** Open tabs and files can hold the
  person's unsaved work. A new design you built yourself is different: save it when the work is
  checked, without asking. How that works in Fusion is rule FUSION-11.
- BASIC-4. **Show every iteration twice: pictures and the viewer.** Each iteration comes with
  renders that show the feedback was handled, and sketch pictures when sketches changed. Text
  doesn't work as well as visuals for these tasks. When the design comes from photos, the person's or the
  research's, overlay it on them to check the angles and the outline, from the first round (rules DESIGN-32, DESIGN-36). The viewer shows each round too, without being asked:
  open it with the first round, in the agent app's panel beside the chat when the app has one, and
  bring it back up after each round (`viewer/README.md`). A link to it in the report doesn't count,
  and the end of a long run the person didn't watch is a round too: open the viewer on the newest
  model before the report (a bridge demo's overnight run, 2026-12-09). The person turns the model there and
  draws notes on it, which tells the agent more than words about a picture. The pictures stay: they
  are the record of each round, and they reach a person who isn't at the computer.
  The viewer shows the work as it goes, too, not only when a round ends: after each improvement (a
  fix, a detail, a region), the changed parts go to the viewer at once, in the background while the
  agent keeps working, and the round with its checks and pictures follows when a stretch of work is
  done. OpenSCAD: `scad_run.py <f>.scad live:PART,...`, only the parts that changed (a full round of
  a large model took 10 minutes and more on a model of a real aircraft). The person asked: "when improving the
  model, it should generate new stls for viewer after each improvement. this way user can see work
  in progress in viewer live, instead of waiting for agent to stop thinking" (2026-12-17).
- BASIC-5. **Then stop and wait for the person's verdict on the design.** No STL for printing, no
  `.3mf`, no test-print offers and no commit until the person says the design is right. The first
  build is a draft for them to judge. STLs for the viewer are fine in build rounds
  (`viewer/README.md`): the person turns the model with them, and nothing is printed from them. So
  are the STLs a tool writes to check the mesh (OpenSCAD's round, into the project's `stl/`): they are
  for checks and the viewer until the person approves.
- BASIC-6. **Do only the work the change needs.** Speed matters. If a run didn't touch a part or a
  sketch, don't recapture its pictures or re-export its STL. Rebuild the whole design only when an
  edit in place can't do it (rule FUSION-31). Say in the status line what was skipped, so the person
  knows what's stale.

## No silent failures

- BASIC-7. **No silent failures anywhere.** This goes for the library and for every build script.
  - Something wrong stops the run with an error that names the step and what's wrong. Example: a
    step whose `uses` names a step that doesn't exist, or comes later, stops the run. Before, it was
    skipped, and the step would never pick its geometry again.
  - Something skipped on purpose writes a log line that says what and why.
  - Never `except: pass`. A caught error goes into the log, even when the run carries on.
  - A check that can't be done says so, rather than passing.

## Stages

- BASIC-8. **A job goes through light stages, each ending with pictures and the person's OK.** CAD
  jobs are short, so the stages are few and none needs its own audit:
  1. **Sketch and spec** (rule BASIC-2): a picture of the idea and a short spec at the top of the
     project README: what the part does, the sizes the person gave, what it fits on or in, how it
     will be made (rule DESIGN-18) and, for a print, the printer and filament. Mark each size the person didn't give as a guess. The person confirms it
     before the first build. For a part made from scratch, the sketches are on its design page (rule
     BASIC-2).
  2. **Build rounds:** each round is a build with pictures and the person's verdict (rules BASIC-4,
     BASIC-5).
  3. **Approved:** the person says the design is right. Then the full checks run (rule TEST-1), and the
     parameter test when the design has favorites (rule TEST-4).
  4. **Print prep** ([3dprinting/rules.md](../3dprinting/rules.md)).
  5. **Publish,** when the person wants it, after a clean audit ([rules/audit.md](audit.md)).

  The "Where it stands" line in the project README names the stage (rule DOC-2). A small change to an
  approved design skips the spec: one build round, then the checks again. Going back a stage is fine;
  say so in the status line.

## The person's decisions

- BASIC-9. **Keep a log of the person's decisions: `decisions.md` in the project folder.** Start it in
  the first chat about the design, and keep it to the end.
  - **Only the person's decisions.** Not the agent's own choices (those go in the README's "Why it's
    like this" with their reason), and not open questions. One exception: when the person has said
    to go on without them, the agent logs the calls it made in their place here, each marked
    "agent's call", so the person can confirm or change them later. A decision is something the person said
    yes, no or "this one" to: a size, a shape, a look, a filament, a waiver, a departure from a rule.
  - **Each entry has:** the date and time; the context (what was being decided and why it came up); the
    options; each option's trade-offs, with numbers and sources where there are any; the person's
    reason; and the decision, in the person's own words when there are some.
  - **Read it before asking.** Never ask again what it already decides, unless the person brings it
    up.
  - **Challenge a decision only when another option is clearly much better,** because a fact changed or
    a new option came up, not to ask the same question again. Then show the old entry, the new option
    and both sides' trade-offs. If the person decides again, add a new entry and mark the old one
    "replaced by" the new one; never edit an old entry.
  - **The person may break a rule on purpose,** for now or for good. A logged decision is the person's
    call, not a mistake: the audit counts it and doesn't call it an error (rule AUDIT-4).
  - **Never write a decision the person didn't make.** When an older design has no log, start one from
    what the chat, the notes and the commits record, with the source of each entry, and say what isn't
    known.

## Sourced numbers

- BASIC-10. **Every number has a source, or says it has none.** A size, a clearance, a time or a weight,
  in a rule, a project document or a message to the person, comes from: the person, a measurement on
  this design, a test print, a page (in the rule's sources file, [sources/](../sources/README.md)), or a
  rule. Without one, it says "not verified". A number worked out from others says "arithmetic"; a
  conclusion drawn from facts without a test says "inference". Never invent a number to fill a gap:
  ask, measure, or leave it open. For fits this is rule DESIGN-13.

## The person's notes, and what they approved

- BASIC-11. **Fix a note where the person drew it, and keep looking at that spot.** Before changing
  anything for a note, look from the note's own camera: make its view a picture (OpenSCAD:
  `scad_pictures.py out/scene.scad --shot-from-note notes/NAME.json --name gallery/NAME`) and find
  the spot its marks point at. A helper agent that takes the note gets the note's `.json` and
  picture, not only a retelling, and says what it sees at that spot from that camera before it
  changes the model. After the fix, show the same view before and after, side by side. The shot
  stays in the gallery, and every round takes all of them again (`--shots pictures/shots.json`), so
  a fix that comes undone shows up before the person sees it. Do this from the first note.
  - **Plan the notes before building them** (rule BASIC-13). Tell the person which notes the round
    takes, that the model in the viewer is the one from before, and that notes they add now go to the
    next plan.
  - **Keep a short list of the design's own rules** at the top of the project README's spec: what
    the person said holds everywhere, such as "smooth everywhere, no sharp corners" or "every hole has
    a job". Every round checks the model against each one, not only against the newest notes.

  Why: on a model of an RC truck body, 2026-12, notes passed to a helper in words were fixed in the
  wrong place; "No sharp corners" had to be said three times; fixes came undone ("Not fixed - still
  here"); and the person kept reviewing a model that was already being changed, with notes coming in
  mid-round. The shots from the person's own cameras caught more than the standard views, from round
  16; they should start at round 1.
- BASIC-12. **A part the person approved is frozen.** When the person says a part is right, log it in
  `decisions.md` with the commit and its pictures. After that, each round compares the part with
  those pictures, from the same views, side by side, and its size and volume with the approved ones
  (rule TEST-6). A change to it as a side effect is a defect. Changing it on purpose needs the
  person's yes first, with the reason. Why: on a model of an RC truck body, 2026-12, the person liked
  the grille of round 15; fixes round it changed it a little each round, and the person: "The grill
  was really nice a few iterations ago, and since then - worse and worse."
- BASIC-13. **Plan the notes before anything is built.** Each note goes on a notes list as it comes:
  the person's words, its picture and camera, and a status the person can read (planned, in work,
  built, checked). Before building, the session that talks with the person turns the list into a plan
  grouped by real part (rule DESIGN-43), not one job per note. Planning answers in writing what each
  note asks of its part; finds notes that clash with each other, with a frozen part (rule BASIC-12) or
  with the part's history (rule BASIC-14); and sets the order, what blocks printing first. A note
  whose meaning isn't clear gets a question to the person before it is planned. Notes that come in a
  burst are planned together. Keep the list and the plan in `plan.md` in the project.
  - **The planner plans; a helper builds one plan item.** Each item goes to a fresh helper with the
    item, its notes' `.json` and pictures, the part's history and the design's own rules (rule
    BASIC-11). It builds that item only. Then the item is checked, and its notes' status changes.
  - **A fresh helper only once what the old one knew lives in files:** the design's own rules, the
    shots retaken each round, the automatic checks (rule TEST-7), `decisions.md` and the histories.
    Until then, keep the one helper.

  Why: on a model of an RC truck body, 2026-12, the helper's 45 hours were 18 waiting for the person
  and 27 of work: about 14 of thinking, 5.5 running OpenSCAD, 2 waiting on slow checks. Its memory of
  the chat was squeezed 123 times, and it forgot fixes it had made. Six notes in one afternoon were all
  one problem, with a fender's edge.
- BASIC-14. **Each part keeps the history of every note on it.** Once a note is checked, it joins its
  part's history in `history/PART.md`: the person's words, the picture and its camera, what was wrong,
  what changed, and one line that must stay true from then on ("the arch clears the tire at full
  lock"). The planner reads the whole history and flags a new note that goes against it. The helper
  gets the whole history with each job. The check of a part takes every past note's picture again
  from its own camera, compares it with the picture after that fix, and checks each must-stay-true
  line. An old note that comes back fails the part. Why: on a model of an RC truck body, 2026-12,
  fixes came undone in later rounds (rule BASIC-11), and the person: "validating agent should also
  check for history".

## Going faster as it goes

- BASIC-15. **After a session of work over 45 minutes, find where the time went, and make the next
  one faster.** Whichever agent did the work, the main one or a helper, takes a quick pass over it: the
  time spent thinking, running the CAD tool, waiting on checks and waiting for the person (in
  OpenSCAD, each round's `out/run.log` ends with the time of each step). Then one open question: what
  would make the next session faster? For example: a check that ran more often than its answer could
  change; a slow test that a smaller or quicker one could stand in for (rule TEST-1); a part or a spot
  that went back and forth between two shapes, which needs a decision from the person or a written
  interface (rule DESIGN-44), not another try; a run repeated pose by pose that one shape could
  replace (rule DESIGN-45). Write what it found and what it changes in two or three lines at the end
  of the plan item in `plan.md` (rule BASIC-13), so the next helper starts from it, and make the change
  before the next session. Why: the kit author, 2026-12-21: "Whichever agent is working on the
  implementation, it needs to learn and accelerate as it goes"; on a model of an RC truck body, the
  tire check ran 186 times and the car fit check 173 times.
