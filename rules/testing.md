# Rules: Testing

Every design, in any CAD tool: how much to check and when, how to judge a build, test prints, and
the ranges that the parameter test tries. How the test runs in Fusion is in
[fusion/lib/README.md § The parameter test](../fusion/lib/README.md#the-parameter-test). The index,
the rules that win and the map of rule IDs are in [rules.md](../rules.md).

## How much to check

- TEST-1. **Check lightly each iteration, fully at the end.** During an iteration, check only what the
  iteration changed. When a piece of work ends, run the full set: rerun the script to see nothing
  changes, then try each plain-value parameter and put it back. If the shape shouldn't have changed,
  compare volume, face count and size before and after. Save before the trials, stop at the first
  trial that doesn't come back, and go back to the save then, so a broken trial never gets saved. The
  template's `check` mode does all this in the saved design, and `night` in a fresh build that it
  never saves.
  - **The full set takes a while, so it doesn't run on every iteration.** A normal build only builds,
    saves and exports.
  - **Fast checks after every edit, slow ones once per plan item.** The checks that take seconds run
    after each edit. The slow ones (on a large model: every pair of parts, the keep-out body, the holes,
    all the shots) run once per plan item (rule BASIC-13), before the person sees it, in the background
    while the pictures are made, and only for the parts whose shape changed (after a change to the
    skeleton, rule DESIGN-44, all of them). Why: on a model of an RC truck body, 2026-12, about 2 of the
    helper's 27 hours of work went to waiting on slow checks.

## Test prints

- TEST-2. **Think about test prints while you design.** It's a general rule for modelling and 3D
  printing. Each iteration, look for what could fail on the printer or not fit:
  - fits and tolerances: studs, sockets, slots, snap fits, holes for pins or screws, a part that must
    hold another;
  - thin walls, small ledges, sharp overhangs and long bridges (and see if a redesign removes the
    support they need: rule PRINT-2);
  - small, detailed or unusual features.

  For each one, suggest a small test-print part that prints in minutes and tests only that one thing.
  **Suggest it; the person decides** whether to design it. Test pieces print in the same filament as
  the real part (rule BAMBU-5), and what a test print shows goes into the project README.
- TEST-3. **When the right value isn't known yet, offer a calibration piece:** one print that tries
  several values of one parameter side by side, so a single print picks the value. Mark each value so
  it can be told apart on the print, and keep the parameter in the model until the person picks. Offer
  it when it's relevant, not every iteration; the person decides. For a fit, print it twice: a coarse
  row of offsets, then a fine row around the best one. A two-part fit doubles the error: 0.35 mm on
  each part makes a 0.7 mm overlap.

## Ranges and the parameter test

A design that works at the default sizes can still warn or break when someone changes one value.
These rules come from fixing that.

- TEST-4. **Give every plain value a range, and test across it, but not on every run.** Every
  parameter that is a plain value, not a formula, gets `range=` and `step=`: the values it is meant to
  take. The test changes the values live in the one tab the run built, never by building again from
  scratch: one tab for all of a run's tests. (In OpenSCAD every trial is a fresh run by nature; rule
  SCAD-17.)
  - **Guess the range when you make the parameter,** save it in the script and go on with the design.
    Don't stop to ask. When the iteration is ready, list the new ranges with the pictures and offer the
    person a review.
  - **Size the range to who will use it.** A design for many people (published, a customizer) gets a
    generous range, within reason, unless the design limits it: a wall too thin to print, a part
    bigger than the bed, a count that no longer fits. A part made for one real object the person
    measured (rule DESIGN-28) gets a narrow range around that size: a few steps either side, enough
    to cover the measuring error and a reprint, no more. A narrow range builds and tests fast.
  - **When an end fails, use judgement: fix the design or narrow the range.** Designs should hold up,
    so values a person would reasonably pick must work: fix the design for those. Don't make the
    design more complex for edge cases no one will use: narrow the range to what the test found works
    (`RANGE TOO WIDE` gives it). A range the person set themselves is theirs to narrow. Decide, act,
    then show the person what you chose and why with the iteration.
  - **Check the ranges against the design before a full test.** Work out from the design's sizes
    whether each end fits, alone and with every other range at the same end, at both ends of the
    favorites. Narrow what plainly can't fit, so the test doesn't spend trials on it.
  - **When the person asks for the parameter test, run all of it and see it through.** Don't stop it
    after a few trials or test only the parameter you changed, and don't ask whether to go on: it
    catches design problems fast. Act on each failure as above, then show the results.

  The parameter test runs quick stages first and stops at the first stage that fails, so a broken end
  shows up in a few trials: each parameter at both ends, then one step either side of its value, then
  all low and all high at once
  ([fusion/lib/README.md § The parameter test](../fusion/lib/README.md#the-parameter-test)). It treats
  any warning as a failure, not only an error: Fusion keeps a warned feature in the timeline, so it
  looks fine until someone opens it. A full test takes a while, so pick what fits:
  - The first rounds, until the person approves the shape: only quick checks. The round builds at
    the defaults with its own log checks, plus at most a quick check of the parameter it changed,
    across a narrow range. No full test: the person is waiting on the pictures, and the shape will
    still change.
  - A new or changed parameter, once the shape is approved: try that one alone, `check:name`, when
    it lands.
  - The full test: after a batch of changes has piled up, or before calling a design done.
  - Random sets, `check:random=50`: offer them to the person once the full test passes. They try every
    parameter at once, in mixes no stage reaches.

  A line that flipped can stay flipped after the value goes back, and a step bigger than an offset in
  the sketch can flip it.
  The trials jump on purpose to find that; don't make them smaller. After each put-back the test
  checks every body by name, its volume and box, not only totals, so a part that moved or split shows
  up.
- TEST-5. **Limit every count to what the design survives.** For each favorite, find the value where
  the shape stops making sense (a peg left outside its hole, a gap below zero) and set the range
  inside it. When the test logs `RANGE TOO WIDE`, it has found that edge for you (rule TEST-4). The
  ranges are the favorites' slider limits in a customizer. List each favorite's limit in the project README.

## Judging a build

- TEST-6. **Numbers decide, pictures confirm.** Judge your own build by its numbers first: size,
  volume and body count, against what the design should give. Then look at pictures for what numbers
  miss: a feature on the wrong face, a part upside down, a round on the wrong edge.
  - **The body count means something.** One more body than designed means a piece floats free; one
    fewer means two parts fused and will print as one lump. Say which.
  - This is about the agent's own judgement. The person still gets pictures every iteration (rule
    BASIC-4).
- TEST-7. **A design states its own checks.** Write the relations that must hold into the build
  script: a lid's inside is the box's outside plus two gaps, a peg is shorter than its hole, a wall is
  at least one printed line. Write each in the design's own parameters, never a copied number, so it
  still holds when a value changes. A failed check stops the run with a message that names it (rule
  BASIC-7). In Fusion the checks run on each build, not yet in each trial of the parameter test, which
  changes values without running the script: so set the ranges inside what the checks allow (rule
  TEST-5).
- TEST-8. **Before a round is shown, look at it the way the person will.** The person turns the model
  in the viewer, looks from below, into the open bays and up close, and finds what the standard views
  miss. So before the round goes out, ask: what would the person see from there that isn't meant to
  be? Gaps you can see through, a bottom meant for the bed that isn't on one plane, a part reaching
  into another, facets or sharp edges on a surface meant to be smooth, slivers and steps where two
  shapes almost meet, a detail coming out through the back of the skin it sits on: these are
  examples of that look, not a list to tick off. Fix each through the part it belongs to (rule
  DESIGN-43). The person should only see a round that has had this look.
  - **Gaps you can see through have a tool:** `uv run --with numpy --with scipy --with pillow python3
    <kit>/tools/holes.py STL_FOLDER --plugs holes.json --pictures pictures/holes` looks at the
    viewer's STLs (OpenSCAD: `stl/view`) from 26 sides, names each place with a hole by x, y, z and
    the parts round it, and draws them. In `holes.json`, hide the objects beside the part (rule
    DESIGN-27) and add a pass with each lid, hood or door off, to look inside. A hole that is meant
    gets a plug there with its name and why, the size of its opening: the plugs are the list of every
    hole and its job. The round goes out with no hole
    left that has no plug. It doesn't see pockets with a bottom, steps or a poor fit: those still need
    the look.
  Why: on a model of an RC truck body, 2026-12, most of the person's 111 notes in three days were
  defects of this kind, found from below, inside the engine bay and up close: "another hole in the
  fender", "No corners! make it smooth".
