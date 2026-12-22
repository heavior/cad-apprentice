# Rules: Fusion 360

These rules apply to every CAD job in Fusion, for any project, on top of the shared rules in
[rules.md](../rules.md) (basics, design, design for 3D printing, testing, the project document, the audit). A project README can add facts, but it
can't drop a rule here. Each rule's ID is FUSION and a number; the old rule numbers are mapped in
[rule-id-map.csv](../rule-id-map.csv).

**Before you write or change a build script, read [lib/README.md](lib/README.md):** the library's
steps, how a run works and how to read a failed one. To add a step or a helper to the library, follow
[the skill's Evolving the library](../skills/cad-apprentice/SKILL.md#evolving-the-library).

## Speed

Speed work has two stages. In Fusion a slow step is easy to make, it costs time on every run
after it, and a run that sits for minutes looks the same as one that hangs. So from the first run,
the time limit catches a step that is far too slow, and the logs show progress (rules FUSION-1–4,
FUSION-7, FUSION-8). Under its limit, a step is left alone in the build rounds: show the person the
result first, with each step written the cheap way from the start (rule FUSION-6). Tuning the steps
under their limit belongs to the parameter test (rules FUSION-5, FUSION-6; stage 3 in rule BASIC-8),
where every step runs again in each trial. These rules come before every other Fusion rule and the
shared ones, except the four above speed in
[rules.md § Rules that win](../rules.md#rules-that-win).

- FUSION-1. **Every step has a time limit.** The library gives each step 2 s
  (`cad_apprentice.STEP_SECONDS`). A step that goes over stops the run at its next Fusion call, with
  an error that names the step and its limit ("Leg extrude: over its time limit of 2 s"), and the run
  goes back like any failed run. A Fusion call that has started can't be stopped, so the run stops
  when that call ends. Fusion calls are watched only while a `LiveLog` is open; without one, a step
  over its limit stops at its end.
  - **A preview is never stopped.** In the viewer's Customizer the person waits for a model, not
    for a fast step, so a step over its limit there only logs "SLOW: <step>: took N s, over its time
    limit of 2 s" and the build goes on. The panel offers to send it to you: make the step faster
    for those values, as for any step over its limit.
  - **Run with nothing heavy beside it.** Another job on the machine (an image render, a router) slows
    Fusion, and a step fails its limit for no fault of its own ("Button notches: over its time limit of
    4 s" passed in 2.3 s once the other job was gone). Start a run only when the machine is free.
  - **Moving the timeline marker doesn't count.** The library moves it before and after some steps,
    and the move costs more the longer the timeline is, whatever the step does. The log still times
    each move ("marker after Leg extrude: done in 4.1 s").
  - **On a slow computer, raise the limit for the whole script,** not step by step:
    `cad_apprentice.Builder(des, doc, out, step_seconds=4)`. Each `b.allow` below scales with it
    (`allow(5, ...)` gives 10 s at `step_seconds=4`), so a script's allowances work on any computer.
- FUSION-2. **A step over its limit gets a review at once,** before any other work. Read these speed
  rules again, then rule FUSION-19 (small sketches), rule FUSION-28 (one fixed body), rule FUSION-32 (3D
  patterns, not sketch copies), rule FUSION-34 (cheap patterns) and
  [lib/README.md § Faster iterations](lib/README.md#faster-iterations), looking for a quick fix. Make
  the step cheaper and run again.
- FUSION-3. **Only a step that can't be made faster gets more time,** and no more than it needs: about
  1.5 times its slowest time in the logs, rounded up. Wrap it in `with b.allow(seconds, why):`. The
  seconds are the time at the default 2 s limit; `step_seconds` scales them. `why` says what makes it
  slow and why no faster way works, for example
  `b.allow(45, 'imports a STEP file of a whole circuit board, every chip its own part: the import alone takes about 30 s')`.
  The log repeats it, so the next person can judge it again.
- FUSION-4. **A script's own slow work gets a limit too.** A check or an export that isn't a step goes in
  `with cad_apprentice.slow(log, 'what', seconds=N, why='...'):`, which stops the run the same way.
  These seconds don't scale with `step_seconds`.
- FUSION-5. **In the parameter test stage, the slowest step gets a look.** The log's `slowest step:`
  line names it with its time and limit on every run. When it took more than half the step limit (1 s
  by default), look for a faster way as above, even under its limit. In the build rounds, leave it.
- FUSION-6. **Build the cheap way from the first round; hunt slow features in the parameter test.**
  Writing a step the cheap way costs nothing extra, and changing it late costs a lot: later steps
  depend on it, and a reorder needs a clean rebuild (rule FUSION-31). So from the first round, give
  Fusion less to do: a smaller sketch (rule FUSION-19), a 3D pattern instead of sketch copies (rule
  FUSION-32), one symmetric row set to Identical (rule FUSION-34), one fixed body instead of a list
  (rule FUSION-28), a cut into a plain block instead of into a part already full of holes. In the
  parameter test stage, read the log's "done in N s" lines (each step and Fusion call that took a
  second or more) and name any feature that takes far longer than others like it, or longer than its
  share of the run. Then ask why Fusion works hard on it, and whether the design can give it less to
  do. Change the design when the shape stays the same, and say what got faster. If the fix would
  change the shape, propose it with the timings instead.
  - **A feature in error is slow too.** Fusion retries it on every compute.
  - **Use the fewest features for the shape.** In one forum thread, 84 features did what 2 would. This
    doesn't override small sketches (rule FUSION-19) or one fillet per radius (rule FUSION-33).
  - **Split into print pieces near the end of the timeline,** one expert's advice. In their ship
    model, 83 of the 87 slowest features were Splits, though most were deck and bulkhead splits, not
    the print sections.
  - **While tuning big sizes, lower the counts of small details** (flutes, bands) with their
    parameters, and put them back before the full test. Don't move features in the timeline for
    this: that clashes with rules PRINT-1 and FUSION-33, and a reorder needs a clean rebuild (rule
    FUSION-31).
- FUSION-7. **Long scripts log as they go.** Write each line to the log file the moment it happens, with
  the time, using `cad_apprentice.LiveLog(path)` as the log list. Then a run can be watched with
  `tail -f` and a slow run told apart from a hung one. A log written only at the end left a 15-minute
  trial run with no way to see progress.
  - **Say what's next before each slow step**, with
    `cad_apprentice.progress(log, 'trial x = 2: starting')`. The library already does this for every
    step it builds. When Fusion freezes or crashes, the last line names the step it died in, and the
    lines above show what got done.
- FUSION-8. **Every Fusion call is timed.** While a log is open, the library times every call into
  Fusion's API, so nobody has to guess which calls are slow. A call that takes a second or more gets a
  line, for example "Fusion Parameter.expression =: done in 4.2 s". The call running right now is kept
  in the log's `.now` file, so when a run hangs, `run` names the exact call it is stuck in. Without
  this, a test row that once sat for 4.7 hours left one line in its log, the row's name at 05:57, and
  nothing told which of its parameter sets Fusion was stuck in.
  - Only the run's own calls are timed, not the runner add-in's. A call made inside another call
    counts as part of the outer one.
  - The timers come off when the log closes, and the runner takes them off after every run.
  - `with cad_apprentice.slow(log, 'what'):` names a stretch of work in the log ("what", then "what:
    done in 4.2 s"), so the timings say what the calls were for. Use it around a group of calls, such
    as one trial or one export. Don't add it inside a step's draw function: that changes the step's
    fingerprint, and the next run would rebuild it.

## Working with the person in Fusion

The shared rules for working with the person are BASIC-1–7 in [rules/basics.md](../rules/basics.md).

- FUSION-9. **Sort out the runner with other sessions yourself.** When another session needs Fusion,
  agree on who goes first. When Fusion hangs inside a run (high CPU, the log stopped for many
  minutes), tell the person and ask before you quit it. Quitting loses every unsaved tab.
- FUSION-10. **Do the work in Fusion yourself.** Run designs through the runner add-in. When something
  needs a click in Fusion, ask the person once to let you control it, then don't ask them to click.
  If Fusion isn't running, start it yourself (`open -a "Autodesk Fusion"`); that needs no asking.
- FUSION-11. **Build a new design once, then iterate in it.** Never edit or save another design without
  being asked (rule BASIC-3). After the first save, every run updates that same saved design (the
  script's `saved` mode) and saves a new version of it. Never make another copy per iteration. The
  full checks of rule TEST-1 run in that saved design too. If the script has moved on too far for an
  update, empty that design and build it again in the same document, once the script makes
  everything in it (rule FUSION-23). The old version stays in its history. The template's `clean` mode does this
  (`cad_apprentice.wipe`): it wipes the whole timeline, builds again and saves a new version, which is
  faster than updating every step.
- FUSION-12. **Suggest a clean run after a large change.** When a change is big or slow to update in
  place (many new or renamed parameters, a step order that moved, a run that hung on an edit), weigh a
  `clean` run. A clean run deletes everything the script didn't make, and its log can't list hand
  edits. So first run `saved` and take the person's hand edits into the script (rule FUSION-23);
  then the clean run builds them again. Suggest it to
  the person. Don't run it without asking, and don't suggest it for small changes or on every
  round.
- FUSION-13. **Editable documents are scarce.** A personal Fusion plan has only a few slots for editable
  documents, so every new saved design uses one up. A test run saves at most one new design and reuses
  it. A `night` run saves none, and it closes its own tab, unsaved, at the end, pass or fail: its
  pictures, STLs and log are on disk, and test tabs left open pile up and slow Fusion down. To keep a
  design, run `saved` or `new`. A `check` run's parameter test closes its tab too, unsaved, once the
  test is done (`back_to_saved()`): the saved design is as it was. **Clean up as you go, after every
  run, pass or fail.** The runner closes, unsaved, every tab a run opened and never saved: a failed
  `new` or `night` build, a crashed script, a probe. `run` lists them ("closed N unsaved tab(s)"). A
  tab it could not close is named in the output: close it unsaved before the next run. Only a run that
  is built again in the same tab keeps its tabs (`--keep-tabs`). Before a long series of runs, list the
  open tabs once, so you can tell yours from the person's. Never close a tab the person opened, and
  never one they saved. Any other unsaved tab stops the next
  run: ask the person to save or close it. Once they say it may be lost, name it in the request's
  `"unsaved_ok"` list (`fusion_outputs.py run --unsaved-ok TAB`).
- FUSION-14. **Keep the screen free.** The person works on the same computer. Use background clicks
  first. If one gets refused, click yourself, then stop acting at once, so the screen is theirs until
  the next click. Don't act while a script runs. Run as few iterations as you can. **Ask for full
  control once, before the first run, and hold it the whole session. Never call
  `release_full_control`.** It clears the approval, so the next click asks Allow again, and the person
  has to click Allow over and over. One approval lasts until the session ends. Once it was released
  mid-session, and a later run then sat 62 minutes behind a locked screen before anyone could click
  ▶. Ask for keep-awake (`request_keep_awake`) at the same time, so the laptop doesn't sleep between
  iterations. Your screenshots also hide other open apps such as chat apps, and they stay hidden, so
  show them again after each iteration.

## The design in Fusion

The shared design rules (names, parameters, favorites, edges, the setup, parts that go together)
are DESIGN-1–44 in [rules/design.md](../rules/design.md); design for 3D printing is PRINT-1–19 in
[rules/printing.md](../rules/printing.md).

- FUSION-15. **A switch is a 0/1 parameter with no unit, used through `if()` inside Fusion expressions
  only.** Python never reads it, because a customizer doesn't run the script. It can't suppress a feature.
- FUSION-16. **One timeline group per component.** Each component's steps sit together in the timeline
  under a group named after it. A long component splits into several groups side by side, named
  `<Component> · <what>` (`Frame · legs`, `Frame · lattice`). Fusion has no group inside a group: the
  API refuses it with `InternalValidationError`, so the prefix does the nesting.
- FUSION-17. **Work in components, and build one component at a time.** Do no work in the top component
  if the design allows subcomponents. Sketches, features and bodies go in a subcomponent, and each
  distinct part gets its own where that makes sense. The library does this with `b.component()`.
  - Finish one component before starting the next, so the timeline reads as a clear sequence: all of
    the frame, then all of the beam, and so on.
  - Place components against each other with joints, not by moving them by numbers. A joint keeps the
    parts together when a size changes.
  - **No part can be dragged.** Every component is grounded or held by a joint, so the relationships
    between parts are defined and a stray drag can't move one. Ground one base part with `b.ground()`
    and join every other part to it, directly or through other parts. A part modelled in place gets a
    rigid `b.as_built_joint()` to the part it sits on. At the end of a run the library lists any part
    still free as `FREE PARTS`; `b.free_parts()` gives the list, so a script can stop on it. A part
    that should move, like a lid on a hinge, gets a joint that lets it move that one way (revolute,
    slider): it counts as held.
  - Make copies of a component with a pattern (rectangular, circular, along a path) where one fits,
    not one by one. The count and spacing are then parameters.
  - **Variants are copies of one base part**, made in the timeline and then changed, not drawn again.
    Tuning the base then reaches every variant. A variant is a `b.copy()` of the base body, made inside
    the target component's `b.component()` block, then changed there; it still follows the base.
    Never make a variant from a second instance of the same component: editing one instance edits them
    all.
    Instances and patterns are only for parts that stay identical.
  - **Model half of a symmetric part and mirror it as the last step of that part's component,** but
    only where a symmetric extrude or pattern doesn't already do it; those are cheaper.
  - **A multicolor print is one component per color,** each with that color's bodies. Model a color
    part, then cut it from the part it sits in with `combine(..., keep_tools=True)`: the cut keeps the
    tool, so the two touch with no gap and never overlap. Where two colors overlap, the slicer picks
    one. Check that `helpers.overlaps(bodies)` returns nothing for bodies of different colors. Export
    one STL per color (rule BAMBU-4).
  - **Parts that print apart don't overlap where they sit, except a declared fit.** Check them with
    `helpers.part_overlaps(bodies, fits={("arms", "post"): squeeze})`, bodies as seen from the top. It
    returns (problems, notes): an undeclared overlap is a problem, and so is a declared fit that no
    longer presses in. Log the notes (rule DESIGN-29). It goes by body name, so every body has a name
    of its own that says what it does: a default `Body1`, or two bodies with one name, is a problem
    too (rule DESIGN-1).
  - Every part that joins another uses the same drawn joint (rule DESIGN-17).

## Sketches

- FUSION-18. **A sketch is fully constrained and says what matters.** Nothing can move by accident, and
  someone reading it sees the design: what's concentric, the distance between the lines and curves
  that count, the thickness. Geometric constraints come first (concentric, tangent, parallel, equal,
  collinear). Then a few dimensions between real lines, each a size a person would name. No position
  formulas like `200 mm + center_u`, and no helper parameters that exist only to place points. A
  dimension that can reach 0 can flip; see rule FUSION-52. For an offset that can be +, 0 or −, measure
  it from the far face as width ± offset, so the dimension never reaches 0.
  - **No sketch fillets.** Round corners with a fillet feature.
  - **A new hand-shaped curve that must scale uses a control-point spline** with evenly spaced points,
    as few as hold the shape (it usually needs more than a fit-point spline). A fit-point spline with
    hand-set handles is hard to keep in shape.
    Existing curves stay as they are.
  - **Pass `profile=` when a sketch has more than one profile.** Without it the library takes the
    first one and logs a warning. Pick by a point inside or by area.
- FUSION-19. **Keep sketches small.** As a rule of thumb, not a hard requirement, a sketch has few
  non-construction elements, ideally one profile or one continuous line. A small sketch is cheap to
  redraw, and parameters cover most changes without any redraw. A build ends with every sketch
  hidden. A nearly flat arc has its centre point far from the model, and a visible sketch with such a
  point makes Fusion zoom out to it and ruins navigation.
- FUSION-20. **Sketches are redrawn whole, not updated piece by piece.** Matching a sketch's lines one by
  one is too hard, so the library doesn't try.
- FUSION-21. **A redraw gives every face after the sketch a new identity,** so a feature the person
  made by hand on those faces would break. Take such features into the script before the change
  (rule FUSION-23); the script then makes them again on the new faces. If one was missed, the run
  stops, closes without saving and reopens the last saved version: take it in, then run again.

## Build scripts

- FUSION-22. **Build scripts use the shared library,** [`lib/cad_apprentice/`](lib/cad_apprentice/). The
  script says what should exist, and the library creates, updates or leaves each thing alone, so this
  logic is written once. How it works is in [lib/README.md](lib/README.md).
  **Improve the library as you go, on every design.** When a design needs a feature type, a helper or
  a check the library doesn't have, add it to the library, not the design script
  ([the skill's Evolving the library](../skills/cad-apprentice/SKILL.md#evolving-the-library)). A
  design script holds only that design's shapes and sizes. How to keep runs fast is in
  [lib/README.md § Faster iterations](lib/README.md#faster-iterations).
- FUSION-23. **Scripts can be rerun safely, and they keep the person's work.** Running a script again on
  the same design gives the same result and leaves anything the person added in place. Why: deleting
  a feature from the middle of the timeline makes later features crumble. So a script changes things
  in this order:
  - change named parameters, which leaves the timeline alone;
  - edit a feature where it is: roll back to it, change it, roll forward;
  - insert a new feature at its spot the same way;
  - delete a feature only when it can't be edited, and only one the script made.

  Afterward it checks every feature, including the person's. If one broke or went missing, it closes
  without saving, reopens the last saved version, and reports what broke. If the person changed a
  parameter by hand, the script keeps that value and says so. No failure is silent (rule BASIC-7).

  **Take the person's edits into the script before the next change.** The person may edit the design
  in Fusion between runs, and their work must survive any change that follows. To find their edits,
  first run the script as it is (`saved` mode, nothing changed). Its log lists them: `changed by
  hand, kept`, `parameter kept, it was changed by hand`, `name kept, it was changed by hand` and
  `left alone, not made by this script`. The log can't see an edit inside a sketch or in a step that
  doesn't read its values back, or a parameter renamed or added by hand: compare the Parameters list
  with the script's `param()` calls, and ask the person what else they changed. A step logged as
  `suppressed`, or logged as `created` when the script didn't add it, means the person turned it off
  or deleted it: ask whether to drop it. For each edit:
  - a value or a name changed by hand: write the new value or name into the script;
  - a feature made by hand: read what kind it is and its values, and add a step at its spot that
    makes the same feature. For a sketch, write a draw function with the same curves and
    constraints; if a curve can't be copied exactly, say so. Pick edges and faces the way the
    script's own steps do, by where they sit, so the step still finds them after a change. When they
    can't be picked that way, tell the person that a change before that feature may break it, and
    ask. When the library has no step for that kind of feature, add one (rule FUSION-22). Tag the
    feature that's there with `take_over(key, name, ent)`, so the run owns it instead of making a
    second one. Pass the name it has now; offer a readable one only for a default name like Fillet3
    (rule DESIGN-1). `take_over` accepts the feature without checking it, so first check the step's
    values against the feature's.

  Run the script once with only these edits taken in: its `steps:` line must show 0 created and 0
  replaced. Then delete the `take_over` lines. The features keep their keys, and a `take_over` left
  in would hide later changes to that step. Then make the change. The script now builds the
  person's work along with its own, so a redraw (rule FUSION-21), a replaced step or a clean run
  (rule FUSION-12) keeps it. If a later log says `the script changed this step, so its values
  replaced yours` with values that differ from theirs, an edit was missed: write it into the script
  and run again. Tell the person what you took in. Ask them only when an edit of theirs clashes with
  the change they asked for.
- FUSION-24. **Read the script ahead for key mistakes.** A cheap check here saves time and tokens. A step
  key mistake stops the run at that step, after Fusion has already done slow work.
  [precheck.py](lib/cad_apprentice/precheck.py) finds these by reading the script, in well under a
  second, with no Fusion:
  - one key written twice in one function, where both calls can run. Calls on two sides of one `if`,
    in different `except` blocks or different `case`s are fine;
  - a `uses=` key that no step has: a typo, or a step that was renamed;
  - a `chamfer()` after a `fillet()` in one function and component: rule PRINT-1 puts the build-plate
    chamfer first. A chamfer that isn't on the build plate says so in a `# round-first-ok: <why>`
    comment on its line;
  - an STL exported straight through Fusion. Export with `helpers.write_stl`, which always uses High
    mesh refinement, so no part is printed from a coarse mesh.

  Run it with `python3 <kit>/fusion/lib/cad_apprentice/precheck.py <file or folder>`, and the tests
  with `python3 <kit>/fusion/lib/cad_apprentice/test_precheck.py`. `Builder.step()` also runs it on the
  first step from each script file, so a mistake stops the run before any step from that file has run.
  - Keys built at run time (`key + '_cut'`, `'hole_%d' % i`, a key passed in a variable) can't be read
    ahead. A `uses=` key that could be one counts as found, and a note says how many such keys there
    are. `step()` still checks every key as it runs.
  - Two calls that can't both run for a reason it can't see, like an early `return`, say why in a
    `# twice-ok: <why>` comment on either line.

## Features that survive parameter changes

A feature that works at the default sizes can still warn or break when someone changes one value.
These rules come from fixing that. The ranges and the parameter test that find these breaks are rules
TEST-4–5 in [rules/testing.md](../rules/testing.md).

- FUSION-25. **The first copy of a patterned cut must hit the part.** Fusion checks the cut on its first
  copy. If that copy misses every body, the feature warns "No target body", even when the other copies
  cut fine. Cut the pattern out of a plain sheet body that is big enough to hold every copy, then
  intersect or subtract the sheet from the part.
- FUSION-26. **Don't put back what a cut took away.** To keep a spot solid, cut it out of the tool body
  before the tool cuts the part. A New body plus a Join that fills it in afterwards can lose its
  profile, or come out loose, after a size change. If cutting the spot out would split the tool, follow
  rule FUSION-27. Joining new material, like studs, is fine.
- FUSION-27. **A tool body must stay one body.** If a later cut splits a tool body in two, any combine
  that uses it loses it on the next recompute ("All tool bodies are lost"). Make the tool bigger than
  the part, for example twice as deep, so a strip in front of and behind the part holds it together.
  The extra cuts nothing.
- FUSION-28. **No lists that grow with a parameter.** A combine whose list of bodies depends on a count
  breaks when the count changes. Pattern the feature instead, and combine one fixed body. Fusion won't
  pattern a combine of a copied body: by then the copy is part of the target. So join one copy, then
  pattern the join's faces (`CombineFeature.faces`). The grid grows and shrinks with the count, and the
  part stays one body. The same goes for edges: a chamfer on an edge of a pattern's last copy loses
  that edge when the count drops, and cuts the wrong edge, with no warning, when it grows. Pattern to
  one short, then put the last copy in a pattern of 2, so it is always the same copy.
  To trim a part into many pieces, intersect it with one "comb" body: a thin core plus a Join tooth at
  each piece, the tooth patterned. The comb stays one body at any count, so the Intersect keeps one
  tool, and the pieces come out as one body (suspension bridge hangers and cable bands). Separate New
  bodies from one sketch (`every_profile`) are a growing list too: when a size change makes two of them
  touch, Fusion merges them, and a combine that names both loses one (suspension bridge corbels at
  towers 781 mm).
- FUSION-29. **Pick the right body after a split.** A cut that splits a part leaves bodies named "Name
  (2)". Use the biggest one, and report the small ones as loose pieces.
- FUSION-30. **Sketch from what's already there.** Put a sketch's points on projected edges and the axes,
  and size it with the same parameters as the part, so it moves with the part. A point placed only by
  numbers stays behind when a size changes. A sketch that is fully constrained this way can't drift.
  - **Stable references, best first:** origin, axes, the layout sketch, tagged sketch geometry, and
    body edges last.
  - **Project a body edge only when the sketch must follow it.** Pick one made early, never a fillet
    or chamfer edge.
  - **Tie each sketch to the origin or the layout sketch,** not to the sketch before it in a chain. A
    chair built as a chain broke on most single-parameter changes.
  - **No tangent or coincident constraint on a projected arc.** Fusion treats it as a full circle, so
    a point can jump to the other side. Draw your own fully defined arc in the same place instead:
    same center, radius from the same parameter expression, ends tied to the projected arc's end
    points. Concentric alone is fine, since it ties only the centers, but a shared center isn't enough
    for the replacement arc: a free radius lets points drift. This is a known Fusion bug.
- FUSION-31. **When many steps are renamed, rebuild.** Editing in place with lots of renamed or swapped
  steps can fail with "multiple target" errors. Suggest a run in clean mode, which wipes the timeline
  and builds it again; take hand edits into the script and ask first, as rule FUSION-12 says.
- FUSION-32. **Repeat a feature in 3D, not in the sketch.** For many copies of one shape (lattice bars,
  holes, ribs), draw one copy, cut or extrude it, and pattern that feature, with the count as a
  parameter. Don't put all the copies in one sketch, whether drawn one by one or with a sketch
  pattern. Where copies overlap, the sketch splits into thousands of closed regions. Fusion works them
  all out again on every change, and a cut that takes every region also cuts the gaps between the
  copies. Copies drawn one by one also can't follow a change in the count (rule FUSION-28).
- FUSION-33. **Edge features before the cuts that change.** Put the build-plate chamfer and the rounds
  before cuts whose shape follows a parameter (a lattice, a pattern of holes). They then pick plain
  edges that stay the same when the cut changes. One fillet feature per radius, biggest first, inside
  corners before outside: each radius can then be turned off on its own, and the other order often
  fails.
- FUSION-34. **Make patterns cheap: the right input, one row, Identical.** In order of what saved the
  most:
  - **One symmetric pattern, not a row each way.** A second row cuts into what the first already cut:
    two rows of truss holes from the middle took 295 s, one symmetric pattern of 2n − 1 copies made the
    same part in 0.1 s (`circular_pattern(..., symmetric=True)`). Its total angle or length covers both
    sides, so double the one-side value, or the copies crowd in and split the part.
    `rect_pattern(..., symmetric=True)` does the same along a line: n copies in total, centered on the
    original, so n copies each way become one pattern of 2n − 1.
  - **Pattern the feature, not sketch geometry.** Draw one copy, make its feature, pattern the
    feature. A sketch pattern makes the solver carry every copy
    (rule FUSION-19).
  - **Pattern the cut or join, not bodies a combine then uses** (rule FUSION-28). In one forum honeycomb,
    patterning bodies and combining them ran 12 minutes and was stopped; patterning faces of one
    feature took 35 s.
    Pattern bodies only when the copies stay separate parts. A pattern of bodies has no compute option.
  - **Pick the compute option.** A pattern or mirror of features works out its copies one of three
    ways:
    - **Identical** repeats the first copy's result. Use it when every copy lands on the part the same
      way: holes through one plate, ribs on a flat face if the body count matches Adjust.
    - **Optimized** repeats faces only. Don't use it: on the suspension bridge it gave a different part
      in 7 of 11 patterns, with no warning, and it was slower as often as faster. Autodesk says it can
      fail on joins and other contact with faces it didn't copy.
    - **Adjust** works each copy out on its own. The slowest, but almost never wrong. Keep it when
      copies land differently: one runs off an edge, hits a hole, or joins a different body. A pattern
      of a join shows it: in the maker's 3×3 example, Optimized made 3 columns. Identical made all 9,
      but only the first joined, and the other 8 came out as separate bodies.

    The API's default is Adjust (the `patternComputeOption` docs in Fusion's `adsk/fusion.py`), so
    every pattern a script makes is the slow kind unless it says otherwise. Pass `compute=` to
    `rect_pattern`, `circular_pattern`, `path_pattern` or `mirror`; a changed option makes the feature
    again.

    On the suspension bridge demo, Identical matched Adjust's volume and face count on all 11 feature
    patterns, joins included, and cut the slowest from 11.7 s to 0.7 s.

  Read the timings: a pattern that takes more than a few seconds is the first place to look. Try
  Identical and check the volume, face count and body count are the same as under Adjust. Keep it only
  if they are.

## Running a script

- FUSION-35. **The runner is the default.** After step 1, run
  `python3 <kit>/fusion/tools/fusion_outputs.py run NAME --mode saved` in a background shell. It does
  steps 2 to 5 with no click on ▶: it preps, has the CadApprenticeRunner add-in run the script, prints
  the log as it grows, and exits 0 only when the log ends in DONE. The add-in starts with Fusion, so
  this also works behind a locked screen. Steps 3 and 4 below are the fallback, for when the add-in
  doesn't answer. Then go on with step 6. More on keeping iterations fast:
  [lib/README.md § Faster iterations](lib/README.md#faster-iterations).

  1. For a new design, run
     `python3 <kit>/fusion/tools/fusion_outputs.py new NAME PROJECT_DIR --doc "Design name"`.
     It writes the entry file, its `.manifest` and a starter `build.py` from [template/](template/),
     and copies the entry file and manifest to a folder of the same name in
     `~/Library/Application Support/Autodesk/Autodesk Fusion 360/API/Scripts/`. The entry file reads
     the real code from the repo, so edits need no new copy.
  2. Clear last run's log, pictures and STLs, so you can't read an old result by mistake:
     `python3 <kit>/fusion/tools/fusion_outputs.py prep NAME --mode saved` (`saved` updates the one
     saved design, rule FUSION-11; `new` only for a first build: run again, it saves a second file under
     the same name, so `--mode` has no default). It also writes `mode.txt` and brings Fusion forward.
     Use it, not hand-written `rm` lines: one allowed command instead of a permission prompt each run.
  3. In the main window, check the tab reads Utilities, since a reopened design starts on Solid, and
     close the Data panel if it is open (its X is at the panel's top right). Click Add-Ins. The icon
     in the same spot on Solid is Revolve, and a wrong click opens Revolve or Move: press their Cancel.
     If Fusion isn't in front, bring it forward first with `open_application "Autodesk Fusion"`; the
     person often has another app in front. In a full-screen Space, see rule FUSION-54. The Data panel on
     the left moves the Add-Ins icon, so take a screenshot before clicking.
  4. The Scripts dialog is a separate window in another process, so a background click on it is
     refused. It can open on either monitor, so list the windows if you don't see it. Zoom to check the
     row, click ▶ for that script with a full-screen click, and stop acting. Don't release the screen
     (rule FUSION-14). A background click on ▶ reports ok but runs nothing, so the person ends up clicking
     for you. A new tab or a log within a few seconds shows it ran.
  5. Show the hidden apps again, only if you hid any. Wait in a background shell loop for the log's
     last line (` DONE`, a traceback, `STOPPED`), without polling. The log grows line by line while it
     runs, so `tail` it to say where a long run is. Read the log and the pictures after.
  6. Copy the outputs into the project with
     `python3 <kit>/fusion/tools/fusion_outputs.py collect NAME <project>`. It lists files this run
     didn't make (a dropped part's STL and pictures); add `--prune` to delete them.

- FUSION-55. **Keep the script ready for the viewer's Customizer.** The person can move the favorites
  in the viewer and see the model change: the viewer runs the script in `preview` mode, in an unsaved
  tab it reuses, and brings the person's tab back after each one. A new design from the template has
  it. An older script needs the template's `preview` parts in its entry file and `build.py`, and one
  normal round, which writes `params.json`; `collect` copies it to the project
  ([lib/README.md § The viewer's Customizer](lib/README.md#the-viewers-customizer)). A preview waits
  while your run holds the design, and your `run` waits up to 12 minutes for a preview. Never save,
  edit or close the preview tab by hand. The panel's **Save** writes the person's values into the
  `PARAMS` rows, so keep each favorite's value plain (`'150 mm'`): one set by a formula comes to you
  to change instead.

## Gallery pictures

- FUSION-36. **When the person asks for good pictures of a finished model, follow the
  [cad-apprentice-pictures skill](../skills/cad-apprentice-pictures/SKILL.md):** which shots, the
  camera, and a picture of the settings.

## Fusion facts that cost time

- FUSION-37. The API works in centimetres.
- FUSION-38. `unitsManager.evaluateExpression(expr, 'mm')` still answers in cm. Starting geometry drawn
  10× too small gets pulled to size by the dimensions, and the solver can flip lines to the wrong side.
- FUSION-39. `floor` is a function name, so Fusion refuses it as a parameter name. Use
  `floor_thickness`.
- FUSION-40. Python stays running between scripts, so a module you edit is ignored until you drop it from
  `sys.modules` or read the file fresh each run.
- FUSION-41. A fillet after a Join can fail, so fillet a body first, then join it.
- FUSION-42. `SketchStop` takes effect only after the script yields. Loop on `adsk.doEvents()` with a
  short sleep, then check the sketch is closed.
- FUSION-43. A Combine whose tools are pieces of a split body breaks for good once a parameter changes
  the pieces, even after the value is put back. See rules FUSION-26 and FUSION-27.
- FUSION-44. Clear old outputs with `fusion_outputs.py prep` (step 2 of rule FUSION-35). In a hand-written
  line, a zsh glob with no match stops the whole command.
- FUSION-45. A step inside a collapsed timeline group can't be rolled to. Open the groups first.
- FUSION-46. `timeline.item(i)` lists a closed group as one item and skips the steps inside it. A probe
  that walks the timeline must call `cad_apprentice.open_groups(tl)` first, or it sees only the 24
  top-level items of a grouped design and finds nothing.
- FUSION-47. A symmetric extrude that is given its bodies (a Cut or Join with `participantBodies`) loses
  "full length": Fusion stores it as half on each side, so the feature comes out twice as thick. The
  library sets it back and stops if it won't stick.
- FUSION-48. `participantBodies` can't be read on a finished feature unless the timeline is rolled back
  to it.
- FUSION-49. A sketch pattern (`sketch.geometricConstraints.createRectangularPatternInput`) takes a plain
  Python list of sketch entities. An `ObjectCollection` raises a TypeError.
- FUSION-50. A save reaches the cloud late, so the version in the log can be one behind the tab.
- FUSION-51. Many short lines in one sketch, each tied to two curves and dimensioned, stall the solver:
  42 suspension bridge hangers drawn that way got "over constrained" refusals, then hung Fusion for
  over 18 minutes. Draw one wall between the two curves instead and cut it into pieces with a
  patterned gap block (rule FUSION-32). A cut that splits a body leaves many bodies, so a later join has
  to take all of them (bridge hangers).
- FUSION-52. A distance dimension has no sign. When a parameter drives it to 0, the point can come back
  on the other side when the value grows again. Every step stays healthy, but the shape is different:
  on the suspension bridge a flute row started at the wrong end after towers 781 mm and back. Keep such
  dimensions above 0 across the whole range, for example with `max(1; floor(...))` in a count.
- FUSION-53. `addTwoPointRectangle` adds no horizontal or vertical constraints through the API. Add them,
  or the rectangle stays loose.
- FUSION-54. While the person is in a full-screen Space, a background click reports ok but does nothing,
  and `open_application` plus a screenshot comes back black. To reach Fusion, run
  `osascript -e 'tell application "System Events" to set frontmost of (first process whose bundle identifier is "com.autodesk.fusion360") to true'`
  and `osascript -e 'tell application id "com.autodesk.fusion360" to activate'`, then take the
  screenshot on the monitor Fusion is on. This pulls them over to Fusion's Space, so tell them.
