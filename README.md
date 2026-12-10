# cad-apprentice

**Human-friendly CAD for your AI agent.** cad-apprentice turns Claude Code, Codex or another
coding agent into a CAD designer you can talk to. Describe your idea, look at each result in the
built-in 3D viewer, draw your notes on it, and go from a first sketch to a part ready to print.

It knows 3D printing best practices, so you don't have to explain every detail. It aims for a part
that prints well even where you didn't say how.

It works with two programs:

- **Autodesk Fusion,** professional CAD software. Here the skill is about speed and a tidy design:
  runs go in the background, quick checks catch mistakes before Fusion's slow work, every sketch
  and feature has a name, and every iteration is a saved version, so you can keep editing by hand.
- **OpenSCAD,** a free CAD program where the design is a script. Here the skill is about a design
  that explains itself: sliders you can tune, and its reasons, limits and changes written down next
  to it ([openscad/README.md](openscad/README.md)). Another session, or another person, can pick it
  up. In our test, a new session found 17 of 18 answers in the files with the skill and 8 without,
  and picked the design up in about half the time ([measured](#what-the-skill-gains-you-in-openscad-measured)).

With both you get the viewer, the parameter test and a project file for your slicer.

**Contents:** [Key features](#key-features) · [How to start](#how-to-start) · [Demos](#demo-golden-gate-bridge) · [What the skill gains](#what-the-skill-gains-you-in-openscad-measured) · [What's in it](#whats-in-it) ·
[3D printing](#3d-printing) · [Supported steps](#supported-steps) · [Known limits](#known-limits) ·
[Testing your design](#testing-your-design) ·
[Prerequisites, permissions and data](#prerequisites-permissions-and-data) · [Uninstall](#uninstall) ·
[Contributing](#contributing) · [License and notices](#license-and-notices)

## Key features

### User-friendly CAD

- **Sketch first.** Before building anything, the agent shows a quick picture of how it understands
  your idea and asks only the questions that matter. Then it works longer on its own and comes back
  with pictures for your feedback.
- **A 3D viewer beside the chat.** Turn the model, hide parts and draw notes on it for the agent,
  in a panel beside the chat when your agent app has one, else in your browser. It shows each new
  round by itself and works with a 3D mouse ([viewer](viewer/README.md)).
- **Documentation.** Every design keeps a project document: what it is, its parameters, parts,
  print settings and tests, with your decisions in a file of their own.
- **Version history.** In Fusion each iteration is a saved version with a note on what changed. In
  OpenSCAD each round that passes keeps a copy, and the agent can show what changed since.

### Robust parametric designs

- **Parametric.** Every size is a named parameter or an expression, and your favorites are marked.
- **Tests for parameters.** The agent tries each parameter across its range and checks that the
  design still builds, with no warnings ([Testing your design](#testing-your-design)).
- **Checks before the slow work.** Scripts read the design in seconds and stop a run on a mistake
  that would fail it halfway.
- **Speed.** In Fusion the library times every call, so the agent sees what is slow and reworks the
  slowest steps. In OpenSCAD the check flags slow settings.

### No-hassle 3D printing

- **Best practices built in.** The rules cover overhangs, supports, thin walls, fits and test
  prints, so you don't have to explain every detail ([rules/printing.md](rules/printing.md)).
- **Automatic updates.** The agent builds a 3MF project for your slicer and swaps in the new parts
  after each change. Your own settings in the slicer stay.
- **Multicolor prints.** Each color is its own part with its own filament, checked so no two colors
  overlap.
- **Height range modifiers.** Bands across the part's height in another color, with no split part.

More in [3D printing](#3d-printing).

### Fast and readable Fusion 360 designs

- **Tidy timeline.** Every sketch, feature and body has a name. Each part is its own component with
  its own timeline group.
- **Fully constrained sketches.** Constraints tie sketch objects to each other where they can.
- **Your hand edits stay.** You can edit the design in Fusion between runs. The agent keeps your
  features, parameter values, names and joints.
- **Fast features.** The rules say how to build features that survive parameter changes and
  recompute fast ([rules.md](rules.md)). The agent redoes only the steps that changed, or rebuilds
  from scratch when that is faster.
- **Runs in the background.** A runner add-in starts each run in Fusion, even behind a locked
  screen. The agent takes over the screen only to click in Fusion, and gives it back right away.

### Human-friendly OpenSCAD

- **Documentation written for you.** A tool writes the project document from the design and the
  last runs, with pictures at both ends of each range, and says when it is out of date.
- **Hand-over between sessions.** A new session picks the design up from its files. In our test it
  found 17 of 18 answers with the skill and 8 without, in about half the time
  ([measured](#what-the-skill-gains-you-in-openscad-measured)).
- **Mesh checks.** Every part and color must be a clean solid, the colors must add up to the part,
  and walls too thin to print are flagged.
- **Customizer.** One `.scad` file with sliders in tabs, for OpenSCAD's Customizer and the
  Customize pages on MakerWorld and Thingiverse. One command makes the file to upload and checks it
  gives the same model ([openscad/README.md](openscad/README.md)).

## How to start

You need Autodesk Fusion or OpenSCAD, and an AI coding agent that can run commands: Claude Code,
Codex or another.

The skill was tested on a Mac only. The logic should work anywhere, so you can ask your agent to
tune it for Windows. If you do, please consider contributing back ([Contributing](#contributing)).

Give your agent these prompts in order. Each one works in plain words with any agent. In Claude
Code, with the plugin installed, you can call a skill by its short name instead, as each step shows.

1. **Set up the skill, once.**

   **Claude Code:** install the skill as a plugin, straight from this GitHub repository. Claude
   Code then uses it for every CAD task in Fusion 360 or OpenSCAD.

   ```bash
   claude plugin marketplace add heavior/cad-apprentice
   claude plugin install cad-apprentice@cad-apprentice
   ```

   Then:

   ```
   Set up cad-apprentice for my CAD program and check that it works.
   ```

   The agent looks for Fusion and OpenSCAD, asks which one you want to use, or both, and remembers
   your answer.

   Or call the skill:

   ```
   /cad-apprentice:setup
   ```

   **Codex and other agents:**

   ```
   Clone https://github.com/heavior/cad-apprentice and read all the .md files in it. Add to your
   main guidelines that every CAD task, in Fusion 360 or OpenSCAD, uses this skill's workflow, rules
   and tools. Then follow skills/cad-apprentice-setup/SKILL.md to set it up for my CAD program, and
   check that it works.
   ```

2. **Describe the design.** Attach photos of a hand-drawn sketch, notes or reference pictures.

   ```
   Using the attached images, design me a <what it is, what it holds or fits, its main sizes>.
   Follow the design workflow and show me your understanding first.
   ```

   Or, in Claude Code, call the skill:

   ```
   /cad-apprentice:cad-apprentice Using the attached images, design me a <what it is, what it
   holds or fits, its main sizes>. Show me your understanding first.
   ```

3. **Confirm the agent understood.** It sends a picture of its idea and its questions, before any
   CAD. Answer the questions and correct the picture until it matches what you want. Then:

   ```
   Now create the Fusion 360 design for me.
   ```

   Before the first run, an agent that can control the screen asks once for that and to keep the
   laptop awake. Click Allow. The runner add-in starts runs without the screen. The agent needs the
   screen only when the add-in doesn't answer, to start the run from Fusion's Scripts dialog itself.
   The laptop has to stay awake for runs to go on; if your agent can't keep it awake, do it yourself.
   The agent writes a build script, runs it in Fusion in the background and sends you pictures of
   the saved design.

4. **Iterate.** Each run comes with pictures and the [viewer](viewer/README.md), where you turn
   the model and draw your notes on it. The viewer opens in a panel beside the chat when your agent
   app has one, else in your browser, and shows each new round by itself. You can also reply with
   what to change, draw on a picture, or edit the design in Fusion yourself. Each iteration is
   saved as a new version. The
   agent makes no print files and prints nothing until you say the design is right.

   If a run fails and the agent doesn't fix it on its own:

   ```
   Find out why the run failed and fix it.
   ```

   Or, in Claude Code, call the skill:

   ```
   /cad-apprentice:fix
   ```

5. **Optional: make the design robust.**

   ```
   Follow the parameter testing guidelines, run the test, and debug the design as needed.
   ```

   Or, in Claude Code, call the skill:

   ```
   /cad-apprentice:test
   ```

   The agent fixes what breaks, or narrows a range no one will use, and shows you what it chose
   ([Testing your design](#testing-your-design)).

6. **Optional: get it ready to print.**

   ```
   Make the 3D print project. Follow the 3D printing guidelines.
   ```

   Or, in Claude Code, call the skill:

   ```
   /cad-apprentice:print
   ```

   The agent builds a 3MF project for your slicer and keeps it up to date after later changes
   ([3D printing](#3d-printing)).

7. **Optional: take gallery pictures** for a README, a model listing or a post.

   ```
   Take gallery pictures of my finished design: the whole model, plus close-ups of the details.
   ```

   Or, in Claude Code, call the skill:

   ```
   /cad-apprentice:pictures
   ```

   The agent takes them in a new tab that links to your design, so your saved design isn't
   touched, and crops them tight.

**In OpenSCAD** the steps are the same, with OpenSCAD in place of Fusion 360 in the prompts: "Set
up cad-apprentice for OpenSCAD and check that it works", then "Now create the OpenSCAD design for
me." Nothing is installed inside OpenSCAD; setup checks OpenSCAD and BOSL2. The design is one
`.scad` file that you can tune in OpenSCAD's Customizer or publish on a Customize page. In Claude
Code the skill is `/cad-apprentice:openscad`. Details: [openscad/README.md](openscad/README.md).

## Demo: Golden Gate bridge

![The suspension bridge: the whole bridge, one tower, the road, the hangers and cable bands, and the deck from below](demos/suspension-bridge/pictures/gallery/suspension_bridge.png)

A parametric suspension bridge with towers after the Golden Gate's. Notes and all iterations are in
the [project README](demos/suspension-bridge/README.md).

| | |
| --- | --- |
| Agent | Claude Code, Opus 5.5, high reasoning effort |
| Agent's working time | about 3.4 h for the first 4 iterations |
| Iterations | 5 |
| Design | 35 sketches, 80 features, 76 user parameters, 6 unique components, 8 in all |

## Demo: the same bridge in OpenSCAD

![The OpenSCAD suspension bridge: red towers, grey deck, black cables](demos/suspension-bridge-openscad/pictures/suspension_bridge_iso.png)

The bridge above, rebuilt as one `.scad` file by a fresh agent that had only the kit and the
OpenSCAD skill. Its own calls are in its [decisions](demos/suspension-bridge-openscad/decisions.md),
waiting for a person's verdict. Notes are in the
[project README](demos/suspension-bridge-openscad/README.md).

| | |
| --- | --- |
| Agent | Claude Code, Opus 5.5 |
| Agent's working time | about 65 min (one fresh agent with only the skill) |
| Design | one `.scad` file, BOSL2; 3 parts (towers, deck, cables), 5 favorites, 23 hidden shares |
| Round | about 30 s for lint, parts, thin check, view and pictures; the `night` parameter test passes all 375 trials in about 21 min (both on a busy Mac) |

## What the skill gains you in OpenSCAD (measured)

We tested the OpenSCAD skill against no skill on two jobs: a desk-edge cable clip (one part, 5 sliders) and
a suspension bridge (towers, deck and cables as separate parts, 5 sliders). Each job was built
3 times with the skill and 3 times without, by fresh agents on the same model with the same request.
Then a fresh session with no memory of the build picked up each design: it answered 3 questions
from the files alone, then made a change. A hidden check, written before the builds, rendered every
result at 43 sets of values. A blind judge scored each same-task pair without knowing which was which.
Most runs went in same-task pairs on one shared computer, and its load changed a lot, so a
single time is rough; look at the ranges.

### Build time and tool calls (mean of 3 builds)

| | Clip, skill | Clip, no skill | Bridge, skill | Bridge, no skill |
|---|---|---|---|---|
| Build time | 18 min (6–27) | **9 min** (7–10) | **48 min** (42–54) | 59 min (30–107) |
| Tool calls | 62 | **25** | 117 | 112 |
| README and decisions written | 3 of 3 | 0 of 3 | 3 of 3 | 0 of 3 |

The skill costs time on a small part: a clip took about twice as long. The extra time goes into
design reasoning, the kit's checks and the write-up. On the bridge the times are close: the skill
builds were steadier (42–54 min), and the no-skill builds ranged from 30 to 107 min.

### Picking the design up later

| | With the skill | Without |
|---|---|---|
| Answers found in the files (of 18) | **17** | 8 |
| Pick-up time, mean of 6 | **11 min** | 21 min |
| Build + pick-up, clip | 31 min | **27 min** |
| Build + pick-up, bridge | **58 min** | 82 min |

Without the skill, a new session had to rebuild the reasons from the code, and often couldn't.
With it, the reasons, the limits and what is untested sat in `README.md` and `decisions.md`.

### Quality

| | Skill | No skill |
|---|---|---|
| Blind judge wins | **6 of 6** | 0 of 6 |
| Judge score, clip (of 100) | 84 | 79 |
| Judge score, bridge (of 100) | **83** | 65 |
| Failed renders in the hidden check | 0 | 0 |
| Bridge renders with zero-area triangles (of 387) | 18 | 16 |
| Slowest bridge part at the defaults | **0.3–0.6 s** | 0.5–2.7 s |
| Parts that clash (deeper than 0.05 mm) | 0 | 0 |

- **Bridges:** the skill builds won each pair by 16–22 points, mostly on docs, thin walls and
  being ready to pick up. Two no-skill bridges looked a little closer to the reference.
- **Clips:** the skill builds won on the docs. Without the docs score the parts were even, and in
  one pair the judge would print the no-skill clip first, for its better-sized snap.
- **Faults the pick-up sessions found in the originals:** without the skill, 5 of 6 designs had a
  hidden fault inside the slider ranges (asserts failing, broken meshes at random mixes). With the
  skill, 3 of 6 had a smaller one (a wrong number in the notes, one failing assert, a claim of no
  shared space that was off by a 0.01 mm film).
- **Not clean either way:** one skill bridge passed its own check but showed zero-area triangles
  in the deck at 18 of 30 random mixes in the hidden check.

**In short:** for a multi-part model, or anything you or another session will come back to, the
skill costs about the same build time and roughly halves the time to pick the design up later.

## Demo: LEGO® train bridge

![The train bridge in Fusion: two levels of arch frames with side beams and a truss on top](pictures/lego-train-bridge.png)

[Brick Train Bridge on MakerWorld](https://makerworld.com/en/models/3613953-brick-train-bridge-stackable-and-customizable).

| | |
| --- | --- |
| Design | 56 sketches, 151 features, 96 user parameters, 19 components |

## What's in it

| Part | What it gives the agent | Where |
| --- | --- | --- |
| The library | builds the design from a script on the first run and updates it step by step on later runs ("upsert": update a step if it exists, insert it if it doesn't); names everything, saves versions, checks every feature | [fusion/lib/cad_apprentice/](fusion/lib/cad_apprentice/) |
| Rules for any design | the index and the rules that win, working with you, names and parameters, testing, the project document, the clean audit; each rule has an ID like DESIGN-5 | [rules.md](rules.md), [rules/](rules/) |
| Rules for designing in Fusion | Working with you, sketches, parameters, the timeline, best practices from Autodesk and its forums, lessons from designs that broke | [fusion/rules.md](fusion/rules.md) |
| Rules for designing for 3D printing | edges on the build plate, overhangs and supports, print problems the agent fixes itself, strength, fits, joining parts (screws, inserts, nuts, pins, snaps, splits, glue, magnets), text; read only for a part that will be printed | [rules/printing.md](rules/printing.md) |
| Rules for Bambu Studio print prep | which parts to print, STLs, a filament for each, the Bambu Studio project | [3dprinting/rules.md](3dprinting/rules.md) |
| Auditor agent | a fresh agent that checks a finished design against every rule and changes nothing; the plugin installs it in Claude Code | [cad-apprentice-auditor](agents/cad-apprentice-auditor.md) |
| Runner add-in | lets the agent start a Fusion script without clicking ▶ for you | [fusion/runner/](fusion/runner/) |
| `fusion_outputs.py` | starts a new design from the template, checks a script, runs it, prints the log as it grows, collects pictures and STLs | [fusion_outputs.py](fusion/tools/fusion_outputs.py) |
| Checks | `precheck.py` reads a script before Fusion does | [precheck.py](fusion/lib/cad_apprentice/precheck.py) |
| `cad.py` | sees whether Fusion and OpenSCAD are installed and keeps the program you chose | [tools/cad.py](tools/cad.py) |
| Viewer | a page where you turn the model, show or hide parts, use a 3D mouse, and draw notes on pictures for the agent; in the agent app's panel beside the chat, or in the browser | [viewer/](viewer/README.md) |
| Picture tools | gallery pictures of a saved design, and trimming them | [gallery_shots.py](fusion/tools/gallery_shots.py), [trim_picture.py](fusion/tools/trim_picture.py) |
| 3MF tools | make the Bambu Studio project, put new meshes into it, and add colour bands by height | [build_3mf.py](3dprinting/build_3mf.py), [update_3mf.py](3dprinting/update_3mf.py), [ranges_3mf.py](3dprinting/ranges_3mf.py) |
| OpenSCAD tools | the same round for a `.scad` design: a check before any render, part and color STLs with mesh checks, pictures, the viewer's parts list, the parameter test, the project document, one file for a Customize site; rules SCAD-1–33 | [openscad/](openscad/README.md) |
| Skill files | tell the agent to use the kit for every CAD task in Fusion 360 or OpenSCAD: designing, setup, the parameter test, print prep, gallery pictures and fixing a failed run; the plugin installs them in Claude Code | [cad-apprentice](skills/cad-apprentice/SKILL.md), [cad-apprentice-setup](skills/cad-apprentice-setup/SKILL.md), [cad-apprentice-test](skills/cad-apprentice-test/SKILL.md), [cad-apprentice-print](skills/cad-apprentice-print/SKILL.md), [cad-apprentice-pictures](skills/cad-apprentice-pictures/SKILL.md), [cad-apprentice-fix](skills/cad-apprentice-fix/SKILL.md), and [cad-apprentice-openscad](skills/cad-apprentice-openscad/SKILL.md) for OpenSCAD |
| Design rules server | the Fusion and 3D printing rules for agents that don't have the kit installed, over MCP, read-only; optional. The OpenSCAD rules aren't on it yet: they come with the kit | [mcp.json](mcp.json) |

Every tool, its commands and options: [fusion/tools/README.md](fusion/tools/README.md).

## 3D printing

Once you approve the design, the agent can build a 3D print project for it, a
[3MF](https://3mf.io/) file. Bambu Studio,
OrcaSlicer, PrusaSlicer and UltiMaker Cura all open 3MF, but so far the skill has been tested only with
Bambu Studio.

- **Creates the project.** Every part goes in with its count, filament and orientation.
- **Keeps it up to date.** After each design change the agent swaps in the new parts, so you never
  export and re-import them by hand.
- **Keeps your changes.** Change settings, scale, rotation or copies in your slicer. The agent keeps
  all of it on every update.
- **Printer-aware design: fewer supports.** On every design round the agent looks for flat
  ceilings, ledges, steep overhangs and sideways holes. It changes the design first, then turns the
  part, and asks before changing the shape.
- **Printer-aware design: test prints.** The agent helps you create test parts that check a fit, a
  tolerance or a thin wall before the full print, and calibration pieces that try several values side
  by side. You decide which to print.
- **Multicolor prints, easy to create.** Each color is exported as a single part (even multi-body)
  or multiple parts (if you ask). The agent checks for no overlaps/collisions between different
  colors.
- **Height range modifiers, easy to create and update.** Bands across the part's height, printed in
  the same plastic in another color, with no split part.

The agent's steps are in [rules/printing.md](rules/printing.md) and [3dprinting/rules.md](3dprinting/rules.md).

## Supported steps

- **Objects:** parameter, component, timeline group, sketch.
- **Construction:** plane, offset plane, plane at an angle, midplane, axis, point.
- **Features:** extrude (also thin), revolve, sweep, pipe, loft, hole (simple, counterbore,
  countersink), combine, fillet (also chord and variable), chamfer, shell, split body, remove,
  base feature.
- **Moving and copying:** move, rotate, copy, scale, rectangular pattern, circular pattern, pattern
  along a path, mirror.
- **Joints:** joint (rigid, revolute, slider), as-built joint.
- **Bought parts:** STEP import (a circuit board, a motor), swapped in when the file changes.
- **Anything else:** a custom step, and taking over a feature you made by hand.

The full list with every option is in [lib/README.md](fusion/lib/README.md).

## Known limits

- **A key used twice** is caught by the read-ahead check when it's written in the source. A key
  built at run time is caught by `step()` at its second use, after the first one ran. The run then
  stops and goes back, so nothing in the design changes (scenario A5 tests this).
- **No-change runs and groups:** opening and closing groups can leave the tab marked as changed, so
  the next run that changes something saves one extra restore point.
- **Split tool bodies:** when a cut splits a Combine's tool body into pieces, the Combine breaks for
  good once a parameter changes the pieces. Putting the value back doesn't heal it.
  [Rules FUSION-26 and FUSION-27](fusion/rules.md) say how to keep tools whole.
- **Big updates are slow.** Editing most steps of a big design in place takes longer than a
  rebuild. Use `clean` mode for those iterations.
- **Tested on a Mac only.** Nothing here was run on Windows yet.

## Testing your design

Each parameter that is a plain value, not a formula, gets a range and a step in the build script:
the lowest and highest values it is meant to take, and how far apart the values are. The agent
guesses each range when it makes the parameter, on the wide side, and keeps working. When the
iteration is ready, it shows you the new ranges to review. Set a range yourself if you need the
design to reach certain values. The same ranges and steps are the slider limits in a customizer
that resizes the finished model.

The parameter test sets parameters to values from their ranges and checks that the design still
builds with no errors or warnings. Then it puts the values back and checks the design comes back
the same.

The test is built to fail fast. It runs in stages, quick ones first, and stops after the first
stage that fails, so a broken design shows up in a few trials, not at the end of a long test.

1. **Ends:** each parameter alone at its lowest and its highest value. When an end fails, the test
   finds the last value that works, so you learn which values each parameter survives.
2. **Steps:** each parameter one step up and one step down from its current value.
3. **Extremes:** all parameters at their lowest values at once, then all at their highest.
4. **Random sets,** when you ask: each run picks a random value for every parameter at once. This
   finds mixes the other stages never try. The agent offers it once the first three pass.

In OpenSCAD the test has the same stages. Its extremes also put each parameter at one end with the
rest at the other, and a `night` run adds 200 random sets
([openscad/README.md](openscad/README.md#the-parameter-test)).

A full test can take a while. Ask your agent to run it, so it can find what breaks and improve the
design:

```
Run the parameter test on my design and fix what fails.
```

To test only some parameters: "Test the `wall` and `height` parameters now."

After the first three stages pass: "Run 50 random sets of parameters."

When an end of a range fails, the agent decides. Values you would reasonably pick must work, so it
fixes the design for those. For edge cases no one will use, it narrows the range rather than make
the design more complex. A range you set yourself it doesn't narrow without asking. Either way it
shows you what it chose with the next iteration.

## Prerequisites, permissions and data

The kit sends nothing anywhere itself ([PRIVACY.md](PRIVACY.md)). The exception is the optional
design rules server, only if you connect it. Your agent runs everything below on your Mac, and
only for the design you asked for.

**Prerequisites:** a Mac, Autodesk Fusion or OpenSCAD (and BOSL2, only for a design that includes
it), `git`, `python3`, and an AI coding agent that can run commands: Claude Code, Codex or another. Pillow for `python3`, only to crop pictures
(`python3 -m pip install Pillow`). Bambu Studio, only for the 3D print project. What the agent
sets up: [SETUP.md](SETUP.md).

**Authentication:** the kit has no account and no sign-in. Fusion uses your Autodesk account, and
your agent uses its own.

**Commands the agent runs**

- None to get or update the kit. You install it, and you update it the same way; the agent never
  updates it on its own.
- `python3 tools/cad.py`, to see whether Fusion and OpenSCAD are installed, and to save which one
  you chose.
- `python3` on the kit's tools: `fusion_outputs.py setup`, on your yes, to point Fusion at the kit;
  `fusion_outputs.py` to start, check, run and collect a design; the 3MF tools; and the tests.
- For OpenSCAD: `python3` on `openscad/tools/`: `scad.py` to find OpenSCAD and BOSL2, `scad_run.py`
  for each round and the parameter test, `project_doc.py`, `scad_pictures.py` and `scad_bundle.py`.
  They call OpenSCAD from the command line; nothing is installed inside it.
- `osascript`, to bring Fusion to the front when a run needs it there.
- `viewer/serve.py`, to show the design in the viewer, and your agent app's own preview panel or
  `open` to open its page.
- On your yes only: `viewer/serve.py --add-3d-mouse`, to install 3Dconnexion's 3D mouse library
  from npm for the viewer. The agent asks when a 3D mouse is plugged in and the library is missing.
- Your design's build script, inside Fusion, through the runner add-in or the Scripts dialog.

**Permissions it asks you for once:** control of the screen, to start a run from Fusion's Scripts dialog
when the runner add-in doesn't answer, and keeping the laptop awake during runs. These are your agent's own permissions; the kit doesn't hold them.

**Where it writes**

| Place | What |
| --- | --- |
| `~/Library/Application Support/Autodesk/Autodesk Fusion 360/API/AddIns/CadApprenticeRunner` | a copy of the runner add-in's two small files, made at setup |
| `~/Library/Application Support/cad-apprentice/` | `kit.txt`, the kit's folder for Fusion, written at setup; `cad.txt`, the program you chose (Fusion, OpenSCAD or both); `run/`, run requests, results and the runner's log |
| `~/Library/Application Support/Autodesk/Autodesk Fusion 360/API/Scripts/<Name>/` | the design's entry file, its manifest and `mode.txt`; each run's log, pictures and STLs. A new run first deletes the last run's `*.log`, `*.png`, `*.stl` and `probe_*.py` there |
| your project folder | the build script or `.scad` file, pictures, STLs and the 3MF project; for OpenSCAD also `out/` (the run log, the last run and test, the picture scene, the passed versions), `stl/`, `README.md` (the project document) and `publish/`; for the viewer, `view.json` and `notes/` (your notes' pictures and marks, and `.had` and `.told.json`, what the agent and you were already shown) |
| `~/Library/Application Support/cad-apprentice/viewer/` (on Linux `~/.local/share/cad-apprentice/viewer/`) | 3Dconnexion's 3D mouse library, only if you asked for it |
| `.claude/launch.json` in the folder your agent works in | in the Claude desktop app, an entry named `cad-apprentice viewer` that tells its preview pane how to start the viewer; your other entries are kept |
| the clipboard | the picture of a note, when you click Save in the viewer (not in the Claude desktop app's panel, which doesn't let pages use the clipboard) |
| your Autodesk cloud | the saved versions of the design the agent works on, saved by Fusion |

**What the runner add-in does.** It runs inside Fusion and watches
`~/Library/Application Support/cad-apprentice/run/requests/`. Each request file names a Python file,
and the add-in runs it in Fusion. Anything that can write to that folder, or to the kit folder, can
run code in Fusion, so keep both yours.

**What it doesn't do without asking:** edit or save any Fusion design other than the one it is
building, run a `clean` rebuild (it deletes hand edits in the timeline; old versions stay in the
history), or export STLs for printing and the 3MF project before you approve the design.

**When something fails**

- A check reads the build script before Fusion runs it and stops the run in seconds on a mistake
  that would fail it halfway.
- A step that runs past its time limit (2 seconds unless the script allows more) stops the run and
  is named in the log. On a slow computer, `Builder(step_seconds=...)` raises every limit at once.
- `fusion_outputs.py run` exits 0 only when the log ends in `DONE` and no check after it failed.
- If a feature breaks, the design goes back to the last saved version, so the next run starts from a
  good design.
- When the log gets no new line for 30 minutes, `run` stops waiting, and the agent tells you the step
  and the Fusion call it got stuck in.
- When the runner add-in doesn't answer, the agent starts the run from Fusion's Scripts dialog
  itself, with the screen permission above.
- When Fusion hangs inside a run, the agent tells you and asks before it quits Fusion.

## Uninstall

1. **The plugin,** if you installed it in Claude Code:
   `claude plugin uninstall cad-apprentice@cad-apprentice`, then
   `claude plugin marketplace remove cad-apprentice`. In another agent, remove it the way you added it.
2. **The runner add-in:** in Fusion, open Utilities > Add-Ins, stop CadApprenticeRunner, then delete
   the folder `~/Library/Application Support/Autodesk/Autodesk Fusion 360/API/AddIns/CadApprenticeRunner`.
3. **The kit's data folder,** `~/Library/Application Support/cad-apprentice/`.
4. **The design folders:** delete each `<Name>` folder the kit made in
   `~/Library/Application Support/Autodesk/Autodesk Fusion 360/API/Scripts/`.
5. **Your own copy of the kit,** if you made one.

Your project folders and your designs in Fusion are yours. The kit leaves them; keep or delete them.

## Contributing

The agent is told to improve the library as it works on your design: a new step type or a helper
that other designs could use goes into the library, not into your design's script. If your agent
added something useful, please consider contributing it back to this repository; how is in
[CONTRIBUTING.md](CONTRIBUTING.md). Give your agent this prompt:

```
Open a pull request to the cad-apprentice repository with the library changes you made for my design:
the new steps and helpers in fusion/lib/cad_apprentice/ and their tests. Leave out anything specific to my
project. In the description, say what each change does and which design needed it.
```

## License and notices

cad-apprentice is free to use under the [MIT License](LICENSE). Privacy: [PRIVACY.md](PRIVACY.md).

cad-apprentice is made for use with Autodesk Fusion. It is independent of Autodesk, Inc., and is not
made, endorsed or supported by Autodesk. Autodesk, Autodesk Fusion and Fusion 360 are registered
trademarks or trademarks of Autodesk, Inc., and/or its subsidiaries and/or affiliates in the USA
and/or other countries.

Bambu Studio, OrcaSlicer, PrusaSlicer and UltiMaker Cura are named only to say which slicers can
open the 3D print project. cad-apprentice is independent of their makers, who don't sponsor or
endorse it. Their names belong to their owners. The 3D print template
(`3dprinting/template_3mf/`) holds printer, print and filament settings saved by Bambu Studio,
with Bambu Lab's profile names.

The viewer ships with [three.js](https://threejs.org/) 0.170.0 (MIT License), in `viewer/three/`
with its license. It reads STEP files with
[occt-import-js](https://github.com/kovacsv/occt-import-js) 0.0.23, built on
[Open CASCADE Technology](https://dev.opencascade.org/) (OCCT), both under the GNU Lesser General
Public License 2.1. They ship unchanged in `viewer/occt/`, as separate
files you can replace with your own build, with their licenses and a link to their source
([viewer/occt/README.md](viewer/occt/README.md)). The rest of the kit stays under the MIT License. Its 3D
mouse support uses 3Dconnexion's 3DconnexionJS, which isn't in the kit: your agent fetches it only
on your yes, under 3Dconnexion's SDK license (see the
[viewer's README](viewer/README.md#the-3d-mouse)): 3D input device development tools and related
technology are provided under license from 3Dconnexion. © 3Dconnexion 1992 - 2025. All rights
reserved.

LEGO® is a trademark of the LEGO Group of companies, which does not sponsor, authorize or endorse
this project. Other names are the trademarks of their owners.
