# cad-apprentice

Turn your agent into a human-friendly CAD environment.

Give it paper sketches and a general description → preview the result, draw your notes and share
feedback in the built-in viewer → get a turn-key project for 3D printing.

- It knows CAD best practices and 3D printing design tricks, so you don't have to explain every
  detail.
- It writes down your specs and decisions, and tracks version history, so you can pick up your work
  anytime in the future.
- It tests designs and optimizes them for CAD performance, to create robust, future-proof designs.

**Supported CAD systems:** [OpenSCAD](openscad/README.md), Autodesk Fusion 360.

**Contents:** [Key features](#key-features) · [Built-in 3D viewer](#built-in-3d-viewer) · [How to start](#how-to-start) · [Demos](#demo-golden-gate-bridge-in-fusion-360) · [What's in it](#whats-in-it) ·
[3D printing](#3d-printing) · [Supported Fusion 360 steps](#supported-fusion-360-steps) · [Known limits](#known-limits) ·
[Testing your design](#testing-your-design) ·
[Prerequisites, permissions and data](#prerequisites-permissions-and-data) · [Uninstall](#uninstall) ·
[Contributing](#contributing) · [License and notices](#license-and-notices)

## Key features

### User-friendly CAD

- **Quick sketch first.** Send your sketches (photos of paper drawings work well) and your
  thoughts. The agent renders quick pictures to confirm the idea with you.
- **Automatic documentation.** For each design project the agent keeps track of its purpose,
  description, parameters, parts and your decisions.
  - Pick up your work anytime in a fresh agentic session.
- **Version history.** In Fusion each iteration is a saved version with a note on what changed. In
  OpenSCAD each round that passes keeps a copy, and the agent can show what changed since.

### Built-in 3D viewer

A page that shows your design in 3D, in a panel beside the agent's chat or in your browser
([viewer](viewer/README.md)).

- **View and hide parts.** Spin, pan and zoom the model with the mouse, the keyboard or a 3D mouse.
  Show, fade or hide each part or group in the parts list.
- **Comment and draw.** Draw arrows, boxes and text right on the view and save it as a note. An
  arrow or a box ties your words to a part. Your agent reads the note and makes the change: in
  Claude Code the moment you save it, in Codex and other agents at the start of their next turn.
- **Customize.** Tune the design's parameters with sliders and see the model update. Save the
  values you like into the design, and the viewer builds the parts from them.
- **Measure.** Click faces, edges or corners to see their sizes and the distance or angle between
  two of them, as in Fusion.

![The viewer: a comment drawn on a tower, Measure giving the distance between two picks on the cables, and the Customize panel under it with the tower height changed](pictures/viewer.png)

### Robust and fast parametric designs

- **Parametric.** Every size is a named parameter or an expression, so you change any number in one
  place and the design will get updated.
- **Tests for parameters.** The agent tries each parameter across its range and checks that the
  design still builds, with no warnings ([Testing your design](#testing-your-design)).
- **Fast checks before the slow work.** Scripts read the design in seconds and stop a run on a mistake
  that would fail it halfway.
- **Designs optimized for fast rendering.** The agent follows best practices for creating fast
  features, times each operation and reworks the slow steps, so iterations and tests run faster.

### No-hassle 3D printing

- **Best practices built in.** The rules cover overhangs, supports, thin walls, fits and assembly,
  so you don't have to explain every detail ([rules/printing.md](rules/printing.md)).
- **Test prints.** The agent helps you make small test parts that check a fit, a tolerance or a
  thin wall before the full print.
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
- **You can edit the Fusion design directly.** The agent keeps your features, parameter values,
  names and joints on its next run.
- **Fast iterations.** The agent redoes only the steps that changed, or rebuilds from scratch when
  that is faster.
- **Runs automatically.** A runner add-in starts each run in Fusion, even behind a locked
  screen. The agent takes over the screen only to click in Fusion, and gives it back right away.

## How to start

You need one of the [supported CAD systems](#cad-apprentice), and an AI coding agent that can run
commands: Claude Code, Codex or another.

The skill was tested on a Mac only. The logic should work anywhere, so you can ask your agent to
tune it for Windows. If you do, please consider contributing back ([Contributing](#contributing)).

Give your agent these prompts in order. Each one works in plain words with any agent. In Claude
Code, with the plugin installed, you can call a skill by its short name instead, as each step shows.

1. **Set up the skill, once.**

   **Claude Code:** install the skill as a plugin, straight from this GitHub repository. Claude
   Code then uses it for every CAD task.

   ```bash
   claude plugin marketplace add heavior/cad-apprentice
   claude plugin install cad-apprentice@cad-apprentice
   ```

   Then:

   ```
   Set up cad-apprentice for [OpenSCAD | Fusion 360] and check that it works.
   ```

   Name one or both. The agent checks that it's installed and remembers your choice.

   Or call the skill:

   ```
   /cad-apprentice:setup
   ```

   **Codex and other agents:** run the installer in a terminal. It needs
   [uv](https://docs.astral.sh/uv/) and `git`.

   ```bash
   uvx --from git+https://github.com/heavior/cad-apprentice@v0.7.0 cad-apprentice install
   ```

   It clones the kit into `~/cad-apprentice` (`--dir` picks another folder) at its newest release,
   not at whatever the main branch holds that day, and links its skills into the skills folder of
   each agent it finds: `~/.agents/skills` for Codex (also when it finds none), and
   `~/.claude/skills` for Claude Code without the plugin. If Fusion is already set up with another
   copy of the kit, that copy stays the one in use. Then, in your agent:

   ```
   Set up cad-apprentice for [OpenSCAD | Fusion 360] and check that it works.
   ```

   The same command with `update` moves the kit to the newest release, and never over files you
   changed; take the command from this README, which names the newest release. `status` says what
   is installed where, and `uninstall` removes the links.

   **Or with [`npx skills add`](https://github.com/vercel-labs/skills)**, the skills installer for
   Codex, Claude Code, Cursor and dozens more agents:

   ```bash
   npx skills add -g heavior/cad-apprentice
   ```

   `-g` installs them for all your projects; without it, only for the folder you're in.

   It installs the skills only. The first time you ask for a design, the agent offers to download
   the kit, the rules and tools the skills need.

   **Or in plain words,** with any agent:

   ```
   Clone https://github.com/heavior/cad-apprentice and read all the .md files in it. Add to your
   main guidelines that every CAD task uses this skill's workflow, rules and tools. Then follow
   skills/cad-apprentice-setup/SKILL.md to set it up for [OpenSCAD | Fusion 360], and check that it
   works.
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
   Now create the design for me.
   ```

   The agent builds the design and opens the viewer. Before the first run it may ask once to
   control the screen and to keep the laptop awake: click Allow
   ([permissions](#prerequisites-permissions-and-data)).

4. **Iterate.** Each run comes with pictures and the [viewer](viewer/README.md), where you turn
   the model and draw your notes on it. The viewer opens in a panel beside the chat when your agent
   app has one, else in your browser, and shows each new round by itself. You can also reply with
   what to change, draw on a picture, or edit the design yourself. Each iteration is saved as a
   new version. The agent makes no print files and prints nothing until you say the design is right.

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

   The agent takes them without touching your saved design, and crops them tight.

## Demo: Golden Gate bridge in Fusion 360

![The suspension bridge: the whole bridge, one tower, the road, the hangers and cable bands, and the deck from below](demos/suspension-bridge/pictures/gallery/suspension_bridge.png)

A parametric suspension bridge with towers after the Golden Gate's. Notes and all iterations are in
the [project README](demos/suspension-bridge/README.md).

| | |
| --- | --- |
| Agent | Claude Code, Opus 5.5, high reasoning effort |
| Agent's working time | about 3.4 h for the first 4 iterations |
| Without the skill | 2 days of intensive work with an agent to reach the same level of result |
| Iterations | 5 |
| Design | 35 sketches, 80 features, 76 user parameters, 6 unique components, 8 in all |

## Demo: Golden Gate bridge in OpenSCAD

![The OpenSCAD suspension bridge: red towers, grey deck, dark cables](demos/suspension-bridge-openscad/pictures/suspension_bridge_iso.png)

The bridge above, rebuilt as one `.scad` file by a fresh agent that had only the kit and the
OpenSCAD skill. Its own calls are in its [decisions](demos/suspension-bridge-openscad/decisions.md),
waiting for a person's verdict. Notes are in the
[project README](demos/suspension-bridge-openscad/README.md).

| | |
| --- | --- |
| Agent | Claude Code, Opus 5.5 |
| Agent's working time | about 65 min in all, one fresh agent with only the skill |
| · Reading the kit and the Fusion demo, planning | about 18 min |
| · Writing the model | about 1 min |
| · First 3 rounds: build, pictures, small fixes | about 5 min |
| · Parameter tests and fixing what they found | about 38 min, 28 of them waiting for test runs |
| · Project README | about 3 min |
| Design | one `.scad` file; 3 parts (towers, deck, cables); 5 main sliders and 23 hidden settings |
| Each change | about 30 s to check the design, make the print files and take the pictures |
| Full test | 375 sets of slider values, all built without errors, in about 21 min |

Both times are from a Mac that was busy with other work.

## What the skill gains you in OpenSCAD (measured)

We gave fresh agents the same request, with and without the skill, for two designs:

- **Cable clip:** one small part that slides onto a desk edge and holds cables. 5 sliders.

  <img src="pictures/openscad-cable-clips.png" width="380" alt="Three cable clips made with the skill">

- **Bridge:** the suspension bridge above, with towers, deck and cables as separate parts. 5 sliders.

Each design was built 3 times with the skill and 3 times without. Then:

- **Another agent pick-up:** a new agent with no memory of the build answered 3 questions from the
  files and made one change, the way you or a fresh session would come back to a design later.
- **Test:** a check written before the builds rendered every design at 43 sets of slider values.

The runs shared one busy computer, so the times are rough.

| | With the skill | Without |
|---|---|---|
| Cable clip: build time, average (range) | 18 min (6–27) | **9 min** (7–10) |
| Bridge: build time, average (range) | **48 min** (42–54) | 59 min (30–107) |
| Notes left for the next session | **6 of 6** | 0 of 6 |
| Another agent pick-up: questions answered from the files | **17 of 18** | 8 of 18 |
| Another agent pick-up: time, average | **11 min** | 21 min |
| Cable clip: build + another agent pick-up | 31 min | **27 min** |
| Bridge: build + another agent pick-up | **58 min** | 82 min |
| Designs with a fault the other agent found at pick-up | **3 of 6**, small ones | 5 of 6 |
| Bridge: slowest part to render | **0.3–0.6 s** | 0.5–2.7 s |
| Designs that failed to render in the test | 0 | 0 |

- **Small one-off parts:** the skill takes about 10 minutes extra. The time goes into reasoning,
  checks and documentation.
- **Bigger design:** about the same build time, but the next session picks it up twice as fast.
  That keeps a large design going over many rounds of changes.

## Demo: LEGO® train bridge in Fusion 360

![The train bridge in Fusion: two levels of arch frames with side beams and a truss on top](pictures/lego-train-bridge.png)

Brick Train Bridge on [MakerWorld](https://makerworld.com/en/models/3613953-brick-train-bridge-stackable-and-customizable)
and [Thingiverse](https://www.thingiverse.com/thing:7447168).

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
| Rules for print prep | which parts to print, STLs, a filament for each, the print project and which slicer opens it | [3dprinting/rules.md](3dprinting/rules.md) |
| Auditor agent | a fresh agent that checks a finished design against every rule and changes nothing; the plugin installs it in Claude Code | [cad-apprentice-auditor](agents/cad-apprentice-auditor.md) |
| Runner add-in | lets the agent start a Fusion script without clicking ▶ for you | [fusion/runner/](fusion/runner/) |
| `fusion_outputs.py` | starts a new design from the template, checks a script, runs it, prints the log as it grows, collects pictures and STLs | [fusion_outputs.py](fusion/tools/fusion_outputs.py) |
| Checks | `precheck.py` reads a script before Fusion does | [precheck.py](fusion/lib/cad_apprentice/precheck.py) |
| `cad.py` | sees whether Fusion and OpenSCAD are installed and keeps the program you chose | [tools/cad.py](tools/cad.py) |
| `slicer.py` | finds the slicers on your Mac, says which ones open the print project, keeps the one you chose, opens the project in it and quits it on your yes | [3dprinting/slicer.py](3dprinting/slicer.py) |
| Installer | `cad-apprentice install`, `update`, `status` and `uninstall`, run with `uvx` straight from GitHub: clones the kit and links its skills for Codex and Claude Code | [tools/cad_apprentice_install.py](tools/cad_apprentice_install.py) |
| Viewer | a page where you turn the model, show or hide parts, use a 3D mouse, and draw notes on pictures for the agent; in the agent app's panel beside the chat, or in the browser | [viewer/](viewer/README.md) |
| Picture tools | gallery pictures of a saved design, and trimming them | [gallery_shots.py](fusion/tools/gallery_shots.py), [trim_picture.py](fusion/tools/trim_picture.py) |
| 3MF tools | make the print project, put new meshes into it, and add colour bands by height | [build_3mf.py](3dprinting/build_3mf.py), [update_3mf.py](3dprinting/update_3mf.py), [ranges_3mf.py](3dprinting/ranges_3mf.py) |
| OpenSCAD tools | the same round for a `.scad` design: a check before any render, part and color STLs with mesh checks, pictures, the viewer's parts list, the parameter test, the project document, one file to publish on MakerWorld or Thingiverse; rules SCAD-1–33 | [openscad/](openscad/README.md) |
| Skill files | tell the agent to use the kit for every CAD task in Fusion 360 or OpenSCAD: designing, setup, the parameter test, print prep, gallery pictures and fixing a failed run; the plugin installs them in Claude Code | [cad-apprentice](skills/cad-apprentice/SKILL.md), [cad-apprentice-setup](skills/cad-apprentice-setup/SKILL.md), [cad-apprentice-test](skills/cad-apprentice-test/SKILL.md), [cad-apprentice-print](skills/cad-apprentice-print/SKILL.md), [cad-apprentice-pictures](skills/cad-apprentice-pictures/SKILL.md), [cad-apprentice-fix](skills/cad-apprentice-fix/SKILL.md), and [cad-apprentice-openscad](skills/cad-apprentice-openscad/SKILL.md) for OpenSCAD |
| Design rules server | the Fusion and 3D printing rules for agents that don't have the kit installed, over MCP, read-only; optional. The OpenSCAD rules aren't on it yet: they come with the kit | [mcp.json](mcp.json) |

Every tool, its commands and options: [fusion/tools/README.md](fusion/tools/README.md).

## 3D printing

Once you approve the design, the agent can build a 3D print project for it, a
[3MF](https://3mf.io/) file in Bambu Studio's format. So far the skill has been tested only with
Bambu Studio. Which slicers open it:

- **All of it** (plates, a filament per part, your settings): Bambu Studio and OrcaSlicer. Likely
  OrcaSlicer's forks too, not tried: ElegooSlicer, Snapmaker Orca, Creality Print and Anycubic
  Slicer Next.
- **The shapes only:** PrusaSlicer 2.7.3 and later, UltiMaker Cura 5.11 and later.
- **Not at all:** older PrusaSlicer and Cura, and SuperSlicer.

The agent finds the slicers on your Mac. With one that opens all of it, it uses that one; with
several, it asks you once and remembers.

Under Claude Code's sandbox, the agent can't save your choice or read the list of running apps. It
uses your slicer for that session and, if you chose among several, gives you a command to keep
the choice. Before it opens or changes a print project, it asks your OK to run outside the
sandbox, since it can't see whether your slicer is already open. If your sandbox settings also block reading the Applications folders or the
kit's data folder, the agent can't find your slicers and asks you which one, each session.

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

## Supported Fusion 360 steps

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

- **Tested on a Mac only.** Nothing here was run on Windows or Linux yet. All the scripting is
  cross-platform, though, so your agent should be able to set up the right environment easily.
  One thing needs a Mac: the tools that change a print project after you edit the design check
  that no slicer has it open, and that check works on a Mac only. Elsewhere they refuse, so make
  those changes in the slicer.

## Testing your design

Each parameter that is a plain value, not a formula, gets a range and a step in the build script:
the lowest and highest values it is meant to take, and how far apart the values are. The agent
guesses each range when it makes the parameter, on the wide side, and keeps working. When the
iteration is ready, it shows you the new ranges to review. Set a range yourself if you need the
design to reach certain values.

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

The kit sends nothing anywhere itself ([PRIVACY.md](PRIVACY.md)). The exceptions are the optional
design rules server, only if you connect it, and the viewer's two optional downloads from jsDelivr
([What the viewer downloads](#what-the-viewer-downloads-and-why-its-safe)). Your agent runs
everything below on your computer, and only for the design you asked for.

**Prerequisites:** Autodesk Fusion or OpenSCAD (and BOSL2, only for a design that includes
it), `git`, `python3`, and an AI coding agent that can run commands: Claude Code, Codex or another. [Pillow](https://python-pillow.org/), the
common free picture library for Python: the kit's scripts use it to crop the design's pictures
to the model and to shrink OpenSCAD's, which it draws four times too big so the edges come out
smooth. Without it, OpenSCAD designs get no pictures and Fusion's stay uncropped; everything
else works. Install it with `brew install pillow`
if your `python3` is Homebrew's, else `python3 -m pip install pillow`
(`python3 openscad/tools/scad.py` prints the one for your computer). A slicer that opens Bambu Studio projects, only to open and print the 3D print project: Bambu Studio or OrcaSlicer (the kit writes the `.3mf` itself). What the agent
sets up: [SETUP.md](SETUP.md).

**Authentication:** the kit has no account and no sign-in. Fusion uses your Autodesk account, and
your agent uses its own.

**Commands the agent runs**

- None to update the kit. You install it, and you update it the same way; the agent never updates
  it on its own. To get it: `git clone`, then `git checkout` of the newest release, only on your
  yes, when the skills came without the kit (as with `npx skills add`).
- `python3 tools/cad.py`, to see whether Fusion and OpenSCAD are installed, and to save which one
  you chose.
- `python3 3dprinting/slicer.py`, to find your slicers and save which one you chose; with `--open`,
  to open the print project in it (`open -a`); with `--quit`, only on your yes, to quit it before
  the agent changes a project it may have open (`osascript`). It reads the list of running apps
  (`ps`, or `pgrep` when `ps` is refused or its list looks cut short) to see whether a slicer is open.
- `python3` on the kit's tools: `fusion_outputs.py setup`, on your yes, to point Fusion at the kit;
  `fusion_outputs.py` to start, check, run and collect a design; the 3MF tools; and the tests.
- For OpenSCAD: `python3` on `openscad/tools/`: `scad.py` to find OpenSCAD and BOSL2, `scad_run.py`
  for each round and the parameter test, `project_doc.py`, `scad_pictures.py` and `scad_bundle.py`.
  They call OpenSCAD from the command line; nothing is installed inside it.
- `osascript`, to bring Fusion to the front when a run needs it there, and `pgrep -x 'Autodesk Fusion'`,
  to see whether Fusion is open.
- `viewer/serve.py`, to show the design in the viewer, and your agent app's own preview panel or
  `open` to open its page. It runs a small web server on your own computer only (`127.0.0.1`,
  port 8770, or the next free one up to 8790); nothing outside your computer can reach it. The page also asks 3Dconnexion's driver, on your computer
  (`127.51.68.120:8181`), whether a 3D mouse is there.
- Your design's build script, inside Fusion, through the runner add-in or the Scripts dialog.

**Permissions it asks you for once:** control of the screen, to start a run from Fusion's Scripts dialog
when the runner add-in doesn't answer, and keeping the laptop awake during runs. These are your agent's own permissions; the kit doesn't hold them. Runs stop when the laptop sleeps; if your agent can't keep it awake, do it yourself.

**Permissions needed for Fusion.** Fusion runs only what sits in its own folders, so the Fusion
side works outside your project folder. If your agent limits where its commands may write or what
they may run, it asks you to allow these, or you allow them ahead in its settings:

- writing to Fusion's `~/Library/Application Support/Autodesk/Autodesk Fusion 360/API/` folder: the
  runner add-in in `AddIns/`, at setup, and each design's entry file, log and pictures in `Scripts/`;
- writing to `~/Library/Application Support/cad-apprentice/`: `kit.txt` and the run requests and
  results the runner add-in reads;
- running `osascript`, to bring Fusion to the front, and `pgrep`, to see whether Fusion is open.

Without them, setup and runs stop with an error such as "Operation not permitted", and the agent
says which one it needs. OpenSCAD needs none of these: its tools write in your project folder and
the system's temporary folder.

**Where it writes**

| Place | What |
| --- | --- |
| `~/Library/Application Support/Autodesk/Autodesk Fusion 360/API/AddIns/CadApprenticeRunner` | a copy of the runner add-in's two small files, made at setup |
| `~/cad-apprentice/` (or the folder you named) | only if you ran the installer or the agent downloaded the kit: the kit, a git clone |
| `~/.agents/skills/`, `~/.claude/skills/` | only if you ran the installer: a link to each of the kit's skills |
| `~/Library/Application Support/cad-apprentice/` | `kit.txt`, the kit's folder for Fusion and the skills, written at setup or by the installer; `preferences.json`, the program you chose (Fusion, OpenSCAD or both) and your slicer (`cad.txt` from an older kit is still read); `run/`, run requests, results and the runner's log |
| `~/Library/Application Support/Autodesk/Autodesk Fusion 360/API/Scripts/<Name>/` | the design's entry file, its manifest and `mode.txt`; each run's log, pictures and STLs. A new run first deletes the last run's `*.log`, `*.png`, `*.stl` and `probe_*.py` there |
| your project folder | the build script or `.scad` file, pictures, STLs and the 3MF project; for OpenSCAD also `out/` (the run log, the last run and test, the picture scene, the passed versions), `stl/`, `README.md` (the project document) and `publish/`; for the viewer, `view.json` and `notes/` (your notes' pictures and marks; `.had`, the notes your agent has read; `.told.json`, the messages the page already showed you; `.server-<pid>`, while a viewer runs. Keep the dot files out of git.) |
| `~/Library/Application Support/cad-apprentice/viewer/vendor/occt-import-js@0.0.23/dist/` (on Linux under `~/.local/share/`) | the offline copy of the STEP reader, only if you set up [offline use](#offline-or-behind-a-firewall) |
| `~/Library/Application Support/cad-apprentice/viewer/vendor/@3dconnexion/3dconnexionjs@0.8.1/build/` (on Linux under `~/.local/share/`) | the offline copy of the 3D mouse library, only if you set it up |
| `.claude/launch.json` in the folder your agent works in | in the Claude desktop app, an entry named `cad-apprentice viewer` that tells its preview pane how to start the viewer; your other entries are kept |
| the clipboard | the picture of a note, when you click Save in the viewer (not in the Claude desktop app's panel, which doesn't let pages use the clipboard) |
| your Autodesk cloud | the saved versions of the design the agent works on, saved by Fusion |

**What the runner add-in does.** It runs inside Fusion and watches
`~/Library/Application Support/cad-apprentice/run/requests/`. Each request file names a Python file,
and the add-in runs it in Fusion. Anything that can write to that folder, or to the kit folder, can
run code in Fusion, so keep both yours.

**What it doesn't do without asking:** edit or save any Fusion design other than the one it is
building, run a `clean` rebuild (it deletes what the script doesn't make, so the agent first writes your hand
edits into the script; old versions stay in the history), or export STLs for printing and the 3MF project before you approve the design.

**When something fails**

- A check reads the build script before Fusion runs it and stops the run in seconds on a mistake
  that would fail it halfway.
- A step that runs past its time limit (2 seconds unless the script allows more) stops the run and
  is named in the log. A preview in the viewer's Customizer goes on and names the step for the agent. On a slow computer, `Builder(step_seconds=...)` raises every limit at once.
- `fusion_outputs.py run` exits 0 only when the log ends in `DONE` and no check after it failed.
- If a feature breaks, the design goes back to the last saved version, so the next run starts from a
  good design.
- When the log gets no new line for 30 minutes, `run` stops waiting, and the agent tells you the step
  and the Fusion call it got stuck in.
- When the runner add-in doesn't answer, the agent starts the run from Fusion's Scripts dialog
  itself, with the screen permission above.
- When Fusion hangs inside a run, the agent tells you and asks before it quits Fusion.

## What the viewer downloads, and why it's safe

Two files the viewer uses aren't in the kit. Each is optional, loads only when it's needed, and
makes the viewer much better to use: the STEP reader shows a STEP file's parts with their names
and colors, and the 3D mouse library lets you turn the model with a SpaceMouse. Without them the
rest of the viewer works.

Both come from [jsDelivr](https://www.jsdelivr.com/), a public CDN that serves the files of npm
packages, unless you keep [offline copies](#offline-or-behind-a-firewall). Your agent doesn't
download them; the viewer's page does, in your browser.

**The STEP reader,** `occt-import-js.wasm`, 7.6 MB.
- **What it is:** [Open CASCADE Technology](https://dev.opencascade.org/), the open-source CAD
  kernel, built for the browser by [occt-import-js](https://github.com/kovacsv/occt-import-js)
  0.0.23. Both are under the GNU Lesser General Public License 2.1. Their licenses and source
  links: [viewer/occt/](viewer/occt/README.md).
- **When it loads:** when the viewer opens a STEP file. A design with only STL parts never loads it.
- **Why it isn't in the kit:** it's over 5 MiB, the largest file Claude's plugin directory takes.
- **What it can reach:** it runs in a web worker. A STEP file's bytes go in and shapes come out.
  It can't open files and makes no network requests.
- **The file:** https://cdn.jsdelivr.net/npm/occt-import-js@0.0.23/dist/occt-import-js.wasm,
  SHA-256 `33391fc9d94ea5c869a6718488bf0a9a464222bac9bdc764dfe1690cef281952`.

**The 3D mouse library,** `3dconnexion.module.min.js`, 44 KB.
- **What it is:** 3DconnexionJS 0.8.1, 3Dconnexion's own library for web pages. It talks to their
  driver, which reads the 3D mouse.
- **When it loads:** when 3Dconnexion's driver answers on your computer. The page asks the driver
  at its loopback address (127.51.68.120, which never leaves the computer) every 5 seconds for a
  minute, then every 30 seconds. No driver, no download.
- **Why it isn't in the kit:** [3Dconnexion's license](https://cdn.jsdelivr.net/npm/@3dconnexion/3dconnexionjs@0.8.1/LicenseAgreementSDK.txt)
  lets you "distribute in object code form", but the license is "personal" and
  "non-transferable", and you agree "to maintain the confidentiality" of its source code. A
  JavaScript file is its source. So each person gets it from 3Dconnexion's own npm package, under
  that license.
- **What it can reach:** it runs in the page, like the viewer's own code. The version pinned here
  talks only to the driver on your computer.
- **The file:** https://cdn.jsdelivr.net/npm/@3dconnexion/3dconnexionjs@0.8.1/build/3dconnexion.module.min.js,
  SHA-384 `7ee71851e4ffb1758ccd382f22113a34bc8c217077a3f6d5c9d8307b2f7d8aec10992b0ee4f4070475db9bfed068fcbc`.

**Why it's that file and no other.** Each address names the version, and npm never lets a name and
version be published twice: once used, it "can never be reused"
([npm's docs](https://docs.npmjs.com/cli/v11/commands/npm-unpublish)). The kit holds each file's
hash, in [viewer/pins.js](viewer/pins.js). Before anything runs, the page checks the bytes against
that hash, from jsDelivr and from an offline copy alike, and refuses a file that doesn't match.

**What leaves your computer.** One request to cdn.jsdelivr.net for each file, the first time it's
needed. After that the browser's cache answers, for up to a year. The request carries no cookies
and no page address, only that it came from a page on your own computer. jsDelivr sees your IP address and your browser's name, as any
website does ([jsDelivr's privacy policy](https://www.jsdelivr.com/terms/privacy-policy)). Nothing
about your design goes with it. With an offline copy in place, nothing goes to jsDelivr.

When a file can't be had, the viewer names it and says what to do: ask your agent to set up
offline use, or follow the next section.

## Offline or behind a firewall

With no network, or when a firewall blocks jsDelivr, keep a copy of each file in the viewer's
offline folder. The page looks there first. `python3 viewer/serve.py --lib-folder` prints the
folder: `~/Library/Application Support/cad-apprentice/viewer/vendor` on macOS,
`~/.local/share/cad-apprentice/viewer/vendor` on Linux, `%LOCALAPPDATA%\cad-apprentice\viewer\vendor`
on Windows.

Run these in the kit's folder, on macOS or Linux. Skip the 3D mouse lines if you have none.

```bash
D="$(python3 viewer/serve.py --lib-folder)"
curl -fL --create-dirs -o "$D/occt-import-js@0.0.23/dist/occt-import-js.wasm" \
  https://cdn.jsdelivr.net/npm/occt-import-js@0.0.23/dist/occt-import-js.wasm
shasum -a 256 "$D/occt-import-js@0.0.23/dist/occt-import-js.wasm"
# must print 33391fc9d94ea5c869a6718488bf0a9a464222bac9bdc764dfe1690cef281952
curl -fL --create-dirs -o "$D/@3dconnexion/3dconnexionjs@0.8.1/build/3dconnexion.module.min.js" \
  https://cdn.jsdelivr.net/npm/@3dconnexion/3dconnexionjs@0.8.1/build/3dconnexion.module.min.js
shasum -a 384 "$D/@3dconnexion/3dconnexionjs@0.8.1/build/3dconnexion.module.min.js"
# must print 7ee71851e4ffb1758ccd382f22113a34bc8c217077a3f6d5c9d8307b2f7d8aec10992b0ee4f4070475db9bfed068fcbc
```

Behind a firewall, download the two files on a computer that can reach jsDelivr and copy them into
the same paths. On Windows, `certutil -hashfile <file> SHA256` (or `SHA384`) prints the hash.

You run these, or ask your agent to. Under Claude Code's sandbox, writing into that folder needs
your OK to run outside the sandbox. A copy whose hash doesn't match is refused: the viewer names
the file and doesn't fall back to jsDelivr. To go back to jsDelivr, delete the copies.

## Uninstall

1. **The skills,** the way you added them:
   - The plugin in Claude Code: `claude plugin uninstall cad-apprentice@cad-apprentice`, then
     `claude plugin marketplace remove cad-apprentice`.
   - The installer: `uvx --from git+https://github.com/heavior/cad-apprentice@v0.7.0 cad-apprentice uninstall`
     removes the skill links, `kit.txt` and `preferences.json` (a `cad.txt` from an older kit
     stays until step 3). Then delete the kit folder (`~/cad-apprentice` unless you
     picked another).
   - `npx skills add`: `npx skills remove -g` and pick the cad-apprentice skills. Delete the kit folder
     too, if the agent downloaded it.
   - Another agent: remove it the way you added it.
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

Bambu Studio, OrcaSlicer, ElegooSlicer, Snapmaker Orca, Creality Print, Anycubic Slicer Next,
PrusaSlicer, SuperSlicer and UltiMaker Cura are named only to say which slicers can open the 3D
print project. cad-apprentice is independent of their makers, who don't sponsor or
endorse it. Their names belong to their owners. The 3D print template
(`3dprinting/template_3mf/`) holds printer, print and filament settings saved by Bambu Studio,
with Bambu Lab's profile names.

The viewer ships with [three.js](https://threejs.org/) 0.170.0 (MIT License), in `viewer/three/`
with its license. It reads STEP files with
[occt-import-js](https://github.com/kovacsv/occt-import-js) 0.0.23, built on
[Open CASCADE Technology](https://dev.opencascade.org/) (OCCT), both under the GNU Lesser General
Public License 2.1. Its loader is in `viewer/occt/`, unchanged, with their licenses and a link to
their source ([viewer/occt/README.md](viewer/occt/README.md)); the library itself comes from
jsDelivr as a separate file you can replace with your own build
([What the viewer downloads](#what-the-viewer-downloads-and-why-its-safe)). The rest of the kit
stays under the MIT License. Its 3D mouse support uses 3Dconnexion's 3DconnexionJS, which isn't in
the kit: the viewer gets it from jsDelivr when the driver answers, under
[3Dconnexion's SDK license](https://cdn.jsdelivr.net/npm/@3dconnexion/3dconnexionjs@0.8.1/LicenseAgreementSDK.txt):
3D input device development tools and related
technology are provided under license from 3Dconnexion. © 3Dconnexion 1992 - 2025. All rights
reserved.

LEGO® is a trademark of the LEGO Group of companies, which does not sponsor, authorize or endorse
this project. Other names are the trademarks of their owners.
