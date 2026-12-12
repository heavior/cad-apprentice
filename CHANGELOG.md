# Changes

What changed in each version, newest first. Each version is also a
[GitHub Release](https://github.com/heavior/cad-apprentice/releases). Versions before 0.6.0 are in
the git history.

## Unreleased

- **Live notes to the agent:** in Claude Code, your agent gets each note as one line the moment
  you save it, and hears when the viewer stops.
- **Save rebuilds the parts:** after Save in the parameters customizer, the viewer builds the parts
  from the saved values itself. The status line counts the seconds while it builds. Your agent gets
  a note when the build ends, with the error if it failed.
- **Measure:** click faces, edges or corners of the model in the viewer to see their sizes, and the
  distance or angle between two of them, as in Fusion. A note you draw keeps the picks, so your
  agent gets the numbers. Keep clicking to measure something else: the third
  click replaces the first pick. Length, radius, distance and angle show at once; Advanced holds the
  rest. The distance line is white with a black outline and arrows, so it shows on any color. The
  panel sits on top of Customize, in the same place, so it never covers the model's tools.
- **Dark parts show their shape:** in OpenSCAD pictures and the viewer, a part printed in black or
  another dark color shows lifted to dark grey. Before, it came out as a flat black shape with no
  edges, slots or holes. `"lighten": false` in `view-style.json` keeps a part's dark colors.
- **Clicks reach the model under the tool column:** the empty part of the column at the bottom left
  no longer catches clicks and drags meant for the model.
- **Sharper OpenSCAD pictures:** each picture is a full render at 4 times the size, shrunk, on
  white. Before, it was OpenSCAD's quick preview: thin cables had gaps, dark specks showed where
  faces met, and edges were jagged. They need Pillow and OpenSCAD's Manifold backend; without
  Manifold they're the quick preview, as before.
- **Notes for any agent:** agents that can't wait in the background for a note, such as Codex, take
  your notes with `serve.py --unread` at the start of each turn. Each OpenSCAD build, and
  `fusion_outputs.py collect`, ends with a list of the notes your agent hasn't read and the command
  that takes them. When your agent hasn't taken a note after 8 seconds, a badge shows in the viewer.
  Click it for a sentence to send your agent: it names the cad-apprentice skill, which tells the
  agent how to read your notes and keep listening. Your agent also writes the `--unread` command
  into the project's `AGENTS.md` or `GEMINI.md`, so it keeps taking your notes in a long chat.
- **Marks that go together:** draw an arrow from your words to a part, or a box around both, and
  the agent knows which words go with which part. A pen line drawn round something and back to its
  start counts as round it, like a box.

## 0.6.1 2026-12-12

- **Parameters customizer:** tune the design's parameters inside the 3D viewer and see the model
  change live. Save writes the values back into the design. Works for OpenSCAD and Fusion designs.
- **Part references in drawing notes:** a note you draw on the model now lists the parts each mark
  touches, so the agent picks up your feedback faster and reads less from the picture.
- **Hotkeys following OpenSCAD:** ⇧⌘V fits the model in the window; ⌘4 to ⌘9 turn it to the top,
  bottom, left, right, front and back views (Ctrl instead of ⌘ on Windows and Linux). Each button's
  tooltip shows its key. The old keys F, I and 0 are gone.
- **Part colors:** in the viewer's parts list, give a part its own color, make it see-through or
  hide it. The viewer keeps the choice for each design.
- **Viewer UX improvements:** clearer button names, hints and error messages.
- **Fusion resources cleanup:** each test run now closes its design tab. Before, the tabs piled up
  until Fusion ran out of memory.
- **Fixes:** a copied part that was moved or turned in Fusion now exports where you put it; the view
  cube in the viewer's corner lights up the side you're looking at.

## 0.6.0

- **OpenSCAD support:** a new skill for designing in OpenSCAD with the agent. Each round checks the
  design before rendering, saves the parts, finds walls too thin to print and parts that overlap,
  takes pictures, and tries every parameter at its smallest and largest value. Comes with a
  one-page guide and a demo, a suspension bridge.
- **CAD program detection in setup:** setup looks for Fusion and OpenSCAD on your computer and asks
  which one to use.
- **Install for Codex and other agents:** one command,
  `uvx --from git+https://github.com/heavior/cad-apprentice cad-apprentice install`
- **Bambu Studio project export:** the kit writes a ready-to-print Bambu Studio `.3mf` itself, and
  checks that each filament slot holds the filament you picked.
- **New rules:** printing large threads (PRINT-18, SCAD-33), and keeping your own edits to the
  build script when the agent builds again (FUSION-23).
- **Viewer before "done":** the agent opens the viewer before it reports a round finished.
- **Fixes:** the 3D mouse no longer makes the model jump in the viewer; the viewer recognizes a
  circuit board's STEP file by its part names.
