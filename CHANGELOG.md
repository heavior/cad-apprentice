# Changes

What changed in each version, newest first. Each version is also a
[GitHub Release](https://github.com/heavior/cad-apprentice/releases). Versions before 0.6.0 are in
the git history.

## Unreleased

## 1.2.1 2026-12-24

### The 3D viewer

- **Section view:** the new Section button (or S) cuts the model open with a flat plane so you can
  look inside. Click the part you want to see into, then drag to turn the plane, move it with the
  slider, or flip it to see the other half. Lock it to turn the model again and to save the cut for
  next time. Your comments tell the agent where the cut was.
- **Measure, sizes on the model:** click one edge, hole or post, and its length, diameter or radius
  is drawn right on it, as well as in the panel.
- **Measure, center to center:** a round edge, such as the rim of a hole, is now measured from its
  center, so clicking two rims gives the distance between their centers. Click the wall of the hole
  to measure from its side.
- **Fixes:**
  - In a design with no Customize panel, a lid or a drawer you drag now stays where you leave it,
    also after a reload, and your comments tell the agent where it is. It used to go back.
  - An STL file with some broken triangles no longer blanks the viewer. It skips them and draws the
    rest.
  - For one circle inside another, Measure's Minimum Distance, under Advanced, is now the narrowest
    gap between them. It used to be too large.
  - Customize now works on a design with an extra part that isn't in the main view, such as a fit
    test. It used to refuse every value and say the part came out empty.
  - With Keep Z up on, a view from below no longer turns slowly by itself.
  - A 3D mouse now turns the model from the top and bottom views too. It used to only move and zoom
    it there.
  - In a short window, the tools sit in a row and the view cube is smaller, so they no longer crowd
    out the parts list.

### Print projects for Bambu Studio

- **Seams (BAMBU-20):** a seam is the thin line up a printed part where each layer starts and ends.
  When it would show, the agent now paints it in a better place, such as the back of a display part,
  or asks you. Before, the slicer chose the place.
- **Painted seams, supports and colors:** what you painted in the slicer, fuzzy skin too, now stays
  on the part when its design changes. Paint is lost where a face is gone or has moved more than 2 mm,
  and the agent tells you which part lost some.
- **Height range modifiers:** each one gives a stretch of a part's height its own color or layer
  height. When the part changes, it now moves with the feature it's on and keeps its settings. Before,
  it stayed at the old height. If its new place isn't clear, the agent works it out from the design
  or asks you.
- **Layer heights set by hand:** they are now kept when a part gets taller or shorter.
- **Pauses, filament changes and brim ears:** these stay where you put them when a part changes, and
  the agent now tells you to check them.
- **Fixes:**
  - A new height range modifier in another color prints at the part's own layer height. It used to
    take the project's.
  - A part whose name has an accent is found again when its design changes.
  - An STL file with broken triangles no longer goes into the print project. The agent exports it
    again instead.

## 1.2.0 2026-12-23

### The viewers and the parts list

- **Groups in the parts list:** ask the agent to put an OpenSCAD design's parts in named groups,
  such as all the chassis parts under "Chassis". The group's eye switches all its parts at once, and
  each part still moves on its own joint.
- **Readable part names:** the 3D viewer shows a part called `main_shell` as "Main shell", and
  `fender_r` beside `fender_l` as "Right fender", in the parts list, the tooltips and Measure, and
  the design's name above the list reads the same way. The tooltip on a row adds the name used in
  the design.
- **Isolate:** right-click a part, in the view or in the parts list, and choose Isolate to hide
  every other part, as in Fusion. Unisolate, in an isolated row's menu in the parts list, undoes
  that one.
- **Hide and See Through:** the same menu hides a part or makes it see-through. In the parts list,
  ⌘-click (Ctrl-click on a PC) rows to pick several, then right-click one to Isolate, Hide or See
  Through them all. Unisolate All, in any right-click menu, undoes all three, and all of it stays in
  this browser after a reload.
- **Part colors in the 3D viewer:** click the colored square in a part's row and pick a color. It's
  saved with the project and doesn't change the color the part prints in. A double-click on the
  square no longer fits the view to the part; on its name it still does.
- **Dragging parts that move:** the Move tool and its key M are gone. Drag a lid or a drawer to move
  it, anything else to turn the view, or Option-drag (Alt-drag) to turn the view over a lid; parts
  that would move light up under the pointer.
- **Customize panel:** values you only try there no longer go to the agent on their own after 30
  seconds. They go when you press Save in Customize, or Tell my agent, a button that shows when only
  the agent can fix a problem.
- **Switching between 3D model and Project:** neither page reloads, so the camera, the scroll and a
  half-typed comment stay as you left them.
- **Pinned top of the parts list:** the 3D model / Project switch, the parts list's title and its
  fold arrow stay at the top while a long list scrolls.
- **Fixes in the 3D viewer:** a color set for one part no longer shifts the colors the viewer gives
  the others. An STL without normals, the direction each face points, shows in its color instead of
  black. Seen from below, the grid isn't drawn over the model.

### Comments on pictures

- **Copying a comment's picture:** with no text selected, ⌘C (Ctrl+C) copies the comment's picture
  with its marks to the clipboard, the same picture Save keeps with the comment.
- **Text on a comment's picture:** with the Text tool on, drag a text to move it, or drag its
  handles to change its size or its width. Its lines break at the picture's right edge, or the
  crop's, and near the edge its box moves left as you type, unless you set its width. A double-click
  on a text opens it to type in, whatever tool is on, with the caret where you clicked, and with a
  text selected, ⌘C (Ctrl+C) copies its words.
- **Unsaved comments in the project viewer:** words and marks not saved yet survive a reload, as
  they already did in the 3D viewer. They're kept in your browser only.
- **Commenting in both viewers:** the 3D viewer and the project viewer have the same tools, buttons
  and messages. In the project viewer, Esc ends the comment, a second Esc closes the picture, Fit,
  which shows the whole picture, has the key ⇧⌘V (Ctrl+Shift+V), and the picture no longer jumps
  down at your first mark.
- **Selecting boxes and ellipses:** a click selects one only on its edge, so you can write or draw
  inside a big box.
- **Fixes in comments:** a text stays where you typed it when its box closes, ⌘Z (Ctrl+Z) brings
  back words lost to Esc, a click inside the text being typed puts the caret there, and on a zoomed
  picture its letters keep their usual size on screen.

### How the agent designs and checks

- **One part, one module or component (DESIGN-43):** the agent says what each physical part is and
  how such a part is made before drawing it, and fixes a fault in that part's own shape instead of
  hiding it with an extra piece or a cut.
- **Looking at each version first (TEST-8):** before showing you the model, the agent looks at it
  from every side, from below, inside and up close, for anything not meant to be there. A body meant
  to be closed is also checked for gaps you can see through.
- **Fixing your comments (BASIC-11):** the agent reads all your open comments together, each from
  the angle you drew it from, before and after the change. What you say should hold everywhere goes
  into the project's spec and is checked on every version.
- **Approved parts (BASIC-12):** a part you approve is written down and checked after work near it.
  The agent asks you before changing one.
- **Shared sizes (DESIGN-44):** when two parts share a size or a joint, it's defined once and both
  are built from it.
- **Small hinges on a pin (PRINT-19):** a small printed hinge turns on a piece of filament, a metal
  rod or a screw, since a thin printed pin breaks. A fit gauge, a small test print with holes in
  steps, shows which hole sizes to use, and the agent offers a hinge test print cut from the parts.
- **Things a part works with (DESIGN-27):** one that moves, such as a wheel or a lever the part must
  clear, is now checked in every position it can take.
- **Quick and slow checks (TEST-1):** quick checks now run after each edit, and slower ones, such as
  parts running into each other, once before you see a version, only on the parts that changed.
- **A design's own checks (TEST-7):** a fix that must stay true, such as a gap you asked for,
  becomes one of the checks the design runs on every build.
- **Print plan first (DESIGN-19):** for a print, how each part lies on the bed and how the parts
  join go into the project's spec before the details.
- **Model checks:** the check for two parts in the same space says where they meet, and in OpenSCAD
  the check for unused parameters reads the design's included files too.

### Print projects for Bambu Studio

- **No custom G-code or made-up filaments (BAMBU-19):** the agent doesn't add custom G-code, or a
  filament slot built on another filament's preset, to a print project unless you ask. What you save
  in the project yourself stays through every update the agent makes.
- **Filaments from Bambu Studio's presets (BAMBU-14):** a new print project gets one slot for each
  filament the parts print in, each from Bambu Studio's installed preset, in the part's color. Purge
  amounts are worked out the way Bambu Studio does, and settings come from another project only when
  you name it.
- **Fixes for print projects:** new print projects get the cost and temperatures of Bambu Studio's
  PLA Basic and PETG HF presets; in 1.1.0 they differed from those presets.

## 1.1.0 2026-12-18

- **Research skill:** before modelling a real object, the agent searches official sources first and
  then the rest, ranks each by trust, saves pictures and still frames from videos, and estimates
  sizes from things of known size. It then writes a numbered list of the object's parts (moving,
  lit, textures, close-ups) that the build starts from. A research page shows each picture with its
  source. In Claude Code: `/cad-apprentice:research`.
- **Project viewer:** each project has a page beside the 3D viewer, with a 3D model | Project switch
  at the top. For a design made from scratch, it shows the pictures and sketches you gave, the
  agent's sketches and your notes, and the agent shows it to you before the first build (BASIC-2,
  BASIC-8). For a real object, it shows the research, part by part. With a model, Open in 3D goes to
  the 3D viewer. Print lays the page out for paper.
- **Notes on any picture:** a click on a picture in the project viewer opens it large, with the 3D
  viewer's pens. A drawing or a few words on it reach your agent as a note, and its answer shows
  under your note. Sketch draws on blank or squared paper, or over a faded photo. The notes you left
  in the 3D viewer show in the project viewer too.
- **Joints / moving parts (DESIGN-39, SCAD-34):** in an OpenSCAD design, a lid, a door, a drawer or
  landing gear moves on one slider for each mechanism. In the viewer the slider or the Move tool (M)
  moves the parts right away, with no new render. Each round tries the parts at the ends of their
  sliders, so two parts that only meet when open fail the round.
- **Decals (DESIGN-38):** paint, stickers, numbers, logos, flat screens and instrument faces are
  pictures laid on a part's surface, flat or curved, not thin colored bodies, which flicker in the
  view and print as slivers. The parts list shows them in a Decals group, each with an eye. A
  marking that must show on the print, such as a logo in another filament, stays a colored part.
- **Needs work:** a design with paint modelled as thin bodies fails the audit's DESIGN-38 row; ask
  the agent to turn them into decals.
- **Rules for copying a real object (DESIGN-30–37, DESIGN-40–42):** the agent works out what each
  part does and how it is made before modelling. It traces the edges in every photo, with how sure
  it is of each line, and checks the model against each photo from the same camera. The project
  viewer shows each photo, its traced lines and the matching render, with what differs.
- **The things a part works with are modelled too (DESIGN-27, DESIGN-28):** a bracket comes with the
  two pieces it joins, a fender with the bike's fork, a holder with what it holds, as simple
  see-through shapes kept out of every print. You see how they fit and where they clash. Their real
  sizes are parameters that drive both the part and the objects, and the agent lists the sizes it
  needs you to measure or confirm.
- **Declared fits (DESIGN-29):** parts drawn pressing into each other on purpose (a press fit, arms
  that bend round a post) no longer fail the overlap check and get "fixed" away. The agent declares
  each one with how deep it presses in, at least 0.1 mm, and the check makes sure it still does. The
  viewer marks each part's fit.
- **The viewer is its own skill:** the agent opens the viewer when you ask to see the model, and
  listens for the notes you leave there, in a print session too. In Claude Code:
  `/cad-apprentice:viewer`.
- **Watching the work live (BASIC-4):** after each change, the agent sends the changed parts to the
  viewer right away, not only when a round ends.
- **Saved shots:** the agent can keep a picture's camera and size and take the same pictures again
  after a change. A view you saved as a note in the viewer can become one.
- **The Customizer shows every part's parameters:** a design that includes files of its own shows
  their parameters too, and Save writes each value into the file that sets it. Before, the agent
  copied those parameters into the main file, two copies to keep the same.
- **The Customizer's preview never waits:** in an OpenSCAD design, the preview builds from the design
  as it was when the parts on screen were built, so it never waits for the agent's round. When the
  agent's latest version fails, the title shows an amber "older" tag that says when and why.
- **The viewer remembers its state across a reload:** the parts list, which parts are shown,
  see-through or hidden, the camera, Measure, a comment not saved yet, and the Customizer's values
  not sent yet.
- **Measure shows a whole circle's diameter:** a round edge that closes, or the wall of a hole or a
  post, leads with its diameter; an arc or a fillet keeps its radius.
- **Text notes can have several lines:** Shift+Enter in a text box breaks the line; Enter keeps it.
- **A stuck 3D mouse driver is handled:** a 3Dconnexion driver that is running but not answering used
  to hide the 3D mouse dot. Now the dot turns amber and the viewer leaves your agent a note. The
  agent asks before restarting the driver (on a Mac, with no reboot). After 3 minutes with no fix,
  the viewer tells you what to do.
- **No viewer note missed:** a note stays unread until the agent has dealt with it. Each round lists
  it again, and after 10 minutes the viewer's badge counts it. The agent settles every unread note
  before it starts or stops the viewer.
- **Faster first rounds (TEST-4):** until you approve the shape, a round builds at the default sizes
  with no full parameter test, so the pictures come back sooner. A part made for one thing you
  measured gets a narrow range around your size instead of a wide one.
- **Finer print files:** the parts made for printing are rendered finer, so a large circle gets 360
  sides, not 60. Rounds and the viewer stay at the faster detail.
- **Print settings that stay (BAMBU-8):** a setting the agent changes in the Bambu Studio project
  stays changed when the file opens. Before, some went back to the preset.
- **Part names (DESIGN-1):** a name says what the part does, never its color: "Lid band clip", not
  "Pink ring". A color's name is fine where it names the color.
- **Fixes:**
  - The project viewer's pages are never written through a link, so a project from someone else
    can't use them to overwrite one of your files.
  - A file a design includes from outside the project is never read or written.
  - A design or a spec that isn't UTF-8 text is refused with words, before anything renders.
  - Save in the Customize panel writes into several files all at once or not at all, and a value two
    files set goes into the one OpenSCAD uses.
  - A part that changes shape as it moves is checked for clashes at each position.
  - Values OpenSCAD can't read back are refused before a run.
  - Changing one filament's settings in the print project never changes the others.
  - Photos are read upright, and two tracing runs at once lose nothing.
  - A research picture opens large in the Claude app's file pane too.
  - A video for research must be a file on your computer or a web link.

## 1.0.0 2026-12-12

- **Getting started:** right after installing, ask your agent to get started (in Claude Code,
  `/cad-apprentice:start`). It sets up what your computer is missing, then offers a guided first
  design: a clip that holds a charger cable on the edge of your desk.
- **Kit folder saved after `npx skills add`:** the agent saves where it downloaded the kit, so a new
  session finds it.
- **Clean audit in any agent:** when your agent can't start the auditor agent, it opens a new thread
  for the audit, or asks you to. That thread checks the design against every rule in the kit and
  changes nothing.
- **Your notes are marked:** the viewer marks each note it saves with a key only your computer has.
  The agent shows you any note without your mark, such as one that came with a project from someone
  else or was changed by hand, and asks before acting on it. Any note that asks for more than a
  change to the design, such as a command or a setting, waits for your yes too.
- **Note check in AGENTS.md:** in agents that can't watch the viewer, the agent offers to add a short
  block to your project's `AGENTS.md` or `GEMINI.md` that has it read your viewer notes each turn.
- **Fixes:** when an OpenSCAD download doesn't match the checksum the kit was tested with, the agent
  deletes it and installs nothing.
- **Security:**
  - The viewer page runs only the kit's own scripts and the two libraries from jsDelivr, and
    connects only to jsDelivr and the 3D mouse driver.
  - The print tools won't open a `.3mf` that would write files outside its folder or unzip to more
    than 2 GB.
  - Other users of the Mac can't open the kit's folder in `~/Library/Application Support/`.
  - The agent installs Pillow, the library the kit makes pictures with, in a version the kit was
    tested with (10 to 12). It tells you when yours is older than 10.

## 0.8.0 2026-12-12

- **Any compatible slicer:** the print project opens in the slicer you have. Bambu Studio and
  OrcaSlicer open parts, build plates and settings; PrusaSlicer and UltiMaker Cura open parts only.
  With several slicers, the agent asks which one to use.
- **One setup check:** the agent checks everything the kit needs, shows you one list of what to
  fix, and fixes it all on your yes.
- **Smaller kit:** the STEP reader and the 3D mouse library come from the jsDelivr CDN. An offline
  copy of the 3D mouse library from an older kit is no longer used; the setup check says where it
  goes now.
- **Shorter README:** the commands the agent runs, where the kit writes and what happens when a
  run fails are in SETUP.md; the online libraries in viewer/README.md; licenses in NOTICE.md.
- **Tested OpenSCAD and BOSL2:** the agent installs the versions the kit was tested with, OpenSCAD
  2026.10.11 and BOSL2 v2.0.791, and tells you when yours are older.
- **Installs follow releases:** the installer and its `update` take the newest release instead of
  the main branch, and `update` leaves a kit you changed alone. Older installs switch at the next
  release.
- **Safer print project changes:** the agent won't change a project while a slicer has it open.
  Where it can't check, it changes the project and tells you.
- **No design rules server:** the rules come with the kit, so nothing goes to a rules server.
- **"Operation not permitted" with Fusion:** when your agent blocks a folder or command Fusion
  needs, the agent says what to allow. SETUP.md lists them.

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
