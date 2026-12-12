# Changes

What changed in each version, newest first. Each version is also a
[GitHub Release](https://github.com/heavior/cad-apprentice/releases). Versions before 0.6.0 are in
the git history.

## Unreleased

- **Any compatible slicer:** the print project opens in the slicer you have, not only Bambu
  Studio. OrcaSlicer opens all of it too (by its own docs; not yet tried with the kit); PrusaSlicer and UltiMaker Cura open the shapes only, and
  the agent tells you so. The agent finds the slicers on your Mac and, if more than one opens all
  of it, asks you which to use.
- **One place for your choices:** the program you design in and your slicer are kept in one file
  in the kit's data folder. A choice saved by an older kit still counts, and is kept. Uninstalling
  removes the new file.
- **Safer changes to a print project:** the agent won't change a project while your slicer, or
  any it knows, is open, and when it can't tell whether one is open, it asks you first instead of going ahead.
- **Tested OpenSCAD and BOSL2:** the README names the OpenSCAD snapshot (2026.10.11, with its
  checksum) and the BOSL2 tag (v2.0.791) the kit was tested with, and the agent installs those. A
  newer one is fine; `scad.py` says so only when yours is older.
- **Pillow explained:** the README says what it is and why the pictures need it, and gives the
  install command that works on your computer (`brew install pillow` with Homebrew's Python).

- **Offline use of the viewer:** keep copies of the STEP reader and the 3D mouse library on your
  computer, and the viewer works with no network or behind a firewall. Ask your agent to set it
  up, or follow "Offline or behind a firewall" in the README.
- **What the viewer downloads:** a new README section says what each file is, when it loads, why
  it isn't in the kit, and what leaves your computer.
- **STEP reader from jsDelivr:** the viewer gets its STEP reader from jsDelivr the first time it
  opens a STEP file, and checks it against the hash in the kit before using it. The kit is smaller
  by 7.6 MB. When the reader can't be had, the file's row in the parts list shows "!" and says
  what to do.
- **3D mouse with no install:** the viewer gets 3Dconnexion's library from jsDelivr when the
  3Dconnexion driver answers, and checks it the same way. Nothing to install and no question from
  your agent; the command that installed it is gone. The 3D mouse dot shows once the driver answers, rather than when the server sees a 3D
  mouse plugged in. The old install's copy of the library, the `3dconnexionjs` folder in
  the kit's data folder under `viewer/vendor/`, isn't used any more; you can delete it.
- **Permissions needed for Fusion:** the README says which folders and commands outside your
  project the Fusion side needs, for agents that limit them, and the skills say what to ask when a
  command stops with "Operation not permitted".
- **Test cache in the kit:** the browser tests keep their copy of the jsDelivr files in
  `viewer/.test-cache/` (git-ignored) instead of `~/.cache/cad-apprentice-tests/`, which you can delete.
- **matplotlib pinned** in the suspension bridge demo's sketch scripts.
- **Installs follow releases:** the installer clones the kit at its newest release instead of the
  main branch, and `update` moves it to the next release, never over files you changed. The
  README's installer line names the release (`@v<version>`). An older install that follows `main`
  moves to releases at the next one. The Claude Code plugin already updated only on a new version.

## 0.7.0 2026-12-12

- **Measure:** click faces, edges or corners of the model in the viewer to see their sizes, and the
  distance or angle between two of them, as in Fusion. Length, radius, distance and angle show at
  once; Advanced holds the rest. A third click replaces the first pick, so you can keep measuring.
  A note you draw keeps the picks, so your agent gets the numbers. The panel sits on top of
  Customize, so it never covers the model's tools.
- **Live notes to the agent:** in Claude Code, your agent gets each note the moment you save it,
  and hears when the viewer stops.
- **Notes for any agent:** agents that can't wait in the background for a note, such as Codex, take
  your notes at the start of each turn. Each OpenSCAD and Fusion build ends with the notes your
  agent hasn't read yet. When your agent hasn't taken a note after 8 seconds, a badge shows in the
  viewer: click it for a sentence to send your agent, which tells it how to read your notes. Your
  agent also writes this into the project's instructions for agents, so it keeps taking your notes
  in a long chat.
- **Parts rebuilt on Save:** after Save in the viewer's Customize panel, the viewer builds the parts
  from the new values, so they're ready without asking the agent. The status line counts the
  seconds while it builds, and your agent gets a note when the build ends, with the error if it
  failed.
- **Marks that go together:** draw an arrow from your words to a part, or a box around both, and
  the agent knows which words go with which part. A pen line drawn round something and back to its
  start counts as round it, like a box.
- **Sharper OpenSCAD pictures:** each picture is a full render drawn 4 times bigger, then shrunk.
  Before, it was OpenSCAD's quick preview: thin cables had gaps, dark specks showed where faces met,
  and edges were jagged. They need Pillow and OpenSCAD's Manifold backend; without Manifold they're
  the quick preview, as before.
- **Dark parts show their shape:** in OpenSCAD pictures and the viewer, a part printed in black or
  another dark color shows as dark grey, so its edges, slots and holes show. Before, it was a flat
  black shape. Your agent can keep a part's true color if you ask.
- **Fixes:** the empty part of the viewer's tool column, bottom left, no longer catches clicks and
  drags meant for the model.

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
