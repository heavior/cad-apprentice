# Changes

Each version that reaches `main` is a [GitHub Release](https://github.com/heavior/cad-apprentice/releases),
made from its section below when the version in `.claude-plugin/plugin.json` changes. Versions
before 0.6.0 are in the git history.

## Unreleased

## 0.6.1 2026-12-12

- **Change a design's sizes right in the viewer.** Press Customize and the design's parameters
  appear next to the model. Change a number and a preview shows up a moment later. Save writes your
  numbers back into the design. Works for OpenSCAD and Fusion designs.
- **Notes say which part you mean.** When you draw an arrow, a line or a box on the model, the note
  tells your agent which parts it touches, so the agent doesn't have to guess from the picture.
- **The same keys as OpenSCAD.** For example, ⇧⌘V fits the model in the window, and ⌘4 to ⌘9 turn
  it to the top, bottom, left, right, front and back views (Ctrl instead of ⌘ on a PC). Hover over
  a button to see its key. The old one-letter keys F, I and 0 are gone.
- **Pick how each part looks.** Give a part its own color, make it see-through, or hide it. The
  viewer remembers it for that design.
- **Clearer words** on the viewer's buttons and in its error messages.
- **Fusion no longer fills up with open tabs.** Test runs now close the tabs they opened. Before,
  the tabs piled up until Fusion ran out of memory.
- **Fixes:** a moved or turned copy of a Fusion part now exports in the right place, and the view
  cube lights up the right side as it turns.

## 0.6.0

- **OpenSCAD support.** A new skill builds an OpenSCAD design with you. Each round it checks the
  design before rendering, exports the parts, finds walls too thin to print and parts that overlap,
  takes pictures, and tries the design at the ends of every slider. It comes with a one-page guide
  and a demo, a suspension bridge.
- **Setup finds your CAD program.** It looks for Fusion and OpenSCAD and asks which one to use.
- **One command installs the kit for Codex and other agents:**
  `uvx --from git+https://github.com/heavior/cad-apprentice cad-apprentice install`
- **Bambu Studio print files without Bambu Studio.** The kit writes the print project itself, and
  checks that each filament slot holds the filament you picked.
- **New rules** for printing large threads (PRINT-18, SCAD-33) and for keeping your own edits in
  the build script, so the next build doesn't lose them (FUSION-23). The agent now opens the viewer
  before it reports.
- **Viewer fixes:** the 3D mouse no longer makes the model jump, and a circuit board's STEP file is
  recognized by its part names.
