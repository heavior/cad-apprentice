# Changes

What changed in each version, newest first. Each version is also a
[GitHub Release](https://github.com/heavior/cad-apprentice/releases). Versions before 0.6.0 are in
the git history.

## Unreleased

- **Groups in the 3D viewer's parts list for an OpenSCAD design:** a line in its Hidden tab, such as
  `groups = [["chassis", ["tire_fl", "tire_fr", "arm_fl"]]];`, lists those parts under "chassis".
  One eye switches them all, and each part in it still moves on its own joint and
  keeps its fit. Their view colors in `view-style.json` and the parts named in `decals.json` then go by
  the group's path (`"chassis / tire_fl"`), so an entry under the part's old name needs moving.
- **The parts list reads as words:** a part the design calls `main_shell` shows as "Main shell", and
  `fender_r` beside `fender_l` as "Right fender", in the list, the title, the tips and Measure. The
  tooltip on a row adds the name in the files. The agent can give a part a clearer name for the list
  with `"label"` in `view-style.json`.
- **The switch, the title and its arrow stay in place while a long parts list scrolls**, so the list
  can be folded from anywhere in it.
- **Isolate:** in the 3D viewer, right-click a part, in the view or in the parts list, and choose
  Isolate to hide every other part, as in Fusion. Unisolate and Unisolate All bring them back, and a
  part you hid with its eye stays hidden. ⌘-click (Ctrl-click on a PC) rows in the list to isolate
  several parts together. The isolation is kept when the page reloads.
- **Hide and Make Transparent:** the same menu hides a part that's in the way or makes it see-through,
  or every row picked in the list. Its eye in the list brings it back, and so does Unisolate All, which
  is in the menu while anything is changed this way. Unisolate leaves it as it is.
- **Parts that move can always be dragged:** the Move tool and its key M are gone. Drag a lid or a
  drawer and it moves; drag anything else and the view turns. Option-drag (Alt-drag) now turns the
  view, also over a part that moves. While Measure is on, every drag turns the view. The parts that
  would move light up under the pointer.
- **An STL that leaves out its triangles' directions is drawn in its color**, not black.
- **No grid from below:** seen from below, the 3D viewer doesn't draw the grid over the model.
- **Switching between 3D model and Project no longer reloads them:** each page loads once, at the first
  switch to it, and stays in memory. The parts, the camera, the scroll and a note half typed are as
  you left them. A reload of the tab opens the page you were on.
- **Text typed on a zoomed picture** has letters of the usual size on screen, in both viewers, not
  enlarged with the picture. When they'd be too small to read in the saved picture, it is saved larger.
- **Change a part's color in the 3D viewer:** click the colored square in its row and pick one. The
  part changes as you pick, and the color is saved in the project's `view-style.json`, so it's there
  after a reload. It doesn't change the color the part prints in. A double-click on the square no
  longer fits the part in the view; a double-click on its name still does.
- **Two parts with one name have their own entries in `view-style.json`:** `Lid` and `Lid (2)`, as
  the parts list shows them. Before, an entry for `Lid` colored or hid both, so a project that
  counted on that needs a second entry.
- **A color in `view-style.json` no longer changes the colors of other parts.** A part with no color
  of its own takes the viewer's next one, and now keeps it when another part gets an entry. In a
  project with both kinds of parts, those without a color change once with this update.
- **Text on a picture breaks its lines at the picture's right edge**, in the 3D viewer and in the
  project viewer, while you type and in the saved note. Close to the edge the box starts where you
  click, and as you type it moves left so it still ends at the edge, until it is fifteen letters
  wide, or as wide as its longest word. Before, a line ran on past the edge and the picture slid
  sideways to follow it. Zoomed in, the lines break at the edge of the view; in a crop, at the crop's
  edge. A line breaks at a space, after a dash or between Chinese or Japanese characters, never at a
  no-break space. A text written before keeps its breaks until its words change.
- **With Text on, a text can be moved and resized.** Drag a text to move it, or drag its handle to
  resize it. A click, let go without moving, opens it to type in, as before.
- **A text's width can be set by hand.** A picked text has a second handle, on its right side: drag
  it to make the text wider or narrower, even narrower than fifteen letters. Its height follows its
  lines. The width stays with the text when you type in it later, and the box no longer moves left.
- **A double-click on a text opens it to type in, whatever the tool**, Crop included. The caret goes
  where you clicked, and no words are picked, so you change the text instead of typing over it. A
  double-click inside the open box picks all its words.
- **A text stays where you typed it.** Before, its words moved up a little when the box closed.
- **In the project viewer the picture no longer moves at your first mark.** A yellow line about the
  locked view came up in the bar and pushed the picture down, under the pen. The line is gone.
- **Commenting is the same in the 3D viewer and the project viewer:** one set of tools, looks and
  messages for both, so a change to one is a change to both. The project viewer's Fit has its key
  too, ⇧⌘V (Ctrl+Shift+V). There, Esc ends the comment and leaves the picture open; a second Esc
  closes it. The zoom stays when a comment ends.
- **Words not saved yet survive a reload of the project page**, a comment's marks and the note boxes
  included, as they already did in the 3D viewer. They are kept in your browser only.
- **Esc in a text box no longer loses the words for good:** ⌘Z (Ctrl+Z) brings them back.
- **⌘C (Ctrl+C) copies the picture with all its marks**, as Save makes it, cropped if there is a
  crop and without the pick's handles. With a text picked, it copies the text's words.
- **A box or an ellipse is picked only by its edge, whatever the tool.** Inside a big box you can
  write, draw or pick the marks in it. Before, with Select or Text, a click anywhere inside picked
  the box.
- **A click inside the text box being typed in places the caret there.** Before, it closed the box.
- **Each part as the real thing (DESIGN-43):** the agent says what each part is as a physical object
  before drawing it, one module or component per real part, and fixes a fault by changing that part's
  own shape, not with a filler or a cut that hides one spot.
- **Look at a round as you will (TEST-8):** before a round is shown, the agent looks at it from every
  side, from below, inside and up close, for anything that isn't meant to be there. A new tool,
  `tools/holes.py`, finds the gaps you can see through on the model's STLs from 26 sides and says
  where each is and which parts are round it. You can list the holes that are meant.
- **Notes fixed where you drew them (BASIC-11):** the agent reads all your open notes together, looks
  from each note's own camera before changing anything, and shows the same view before and after. What
  you say holds everywhere goes in the README's spec and is checked every round.
- **What you approved stays (BASIC-12):** a part you approve is noted in `decisions.md` and compared
  after work near it. The agent asks before it changes one for another fix.
- **Parts that meet share one definition (DESIGN-44):** the sizes, outlines and joints two parts share
  are defined once and read there by both. A design too large to keep in mind gets a file per part. In
  OpenSCAD the lint now reads the design's own included files, so a parameter or color used only
  there counts as used.
- **A keep-out body for things that move (DESIGN-27):** when a part must clear a wheel or a lever, all
  its poses are joined into one shape and the part is checked against that. A new tool,
  `scad_keepout.py`, builds it, again only when a measurement changes, and checks each part. The
  round's check of two parts sharing space now says where they meet.
- **Quick and slow checks (TEST-1):** in each round, quick checks run after every edit, slower ones
  once before you see it, on the parts that changed.
- **Print plan first (DESIGN-19):** for a print, how each part lies on the bed, which parts print
  apart and how they join are settled in the spec before the details.
- **No G-code of its own in a print project (BAMBU-19):** the agent never adds custom G-code or a
  made-up filament to a `.3mf` unless you ask, and the kit's scripts refuse to. What you saved in the
  project yourself stays through every update. `settings_3mf.py --standard` puts Bambu Studio's
  presets back and keeps your colours. `--custom-approved` lets in what you asked
  for.
- **Filament slots from the slicer's presets, not your old projects (BAMBU-14):** `build_3mf.py
  --slots "PLA Basic=#C12E1F,PETG HF=#D6EEFF"` builds from the kit's template with exactly the
  filaments the parts print in, each Bambu Studio's preset as installed with its colour, and a purge
  table worked out from the colours the way Bambu Studio does it, measured tables included. The
  agent no longer copies filaments in from your other projects. `make_template.py --slots` sets the
  template's own filaments the same way. A colour changed with `ranges_3mf.py` gets its purges
  worked out again. The template's PLA Basic and PETG HF hold their presets' cost and temperatures
  again; they had drifted.
- **A kit update no longer breaks a viewer that's already open:** the viewer's server sends any of
  the page's scripts that are in its folder now, so a module added by an update loads. When the
  server's own code changes while it runs, the page asks you to have it restarted and reload, and
  the agent gets a note to restart it. This holds from this version on: a viewer left open from
  1.1.0 needs one restart after the update.
- **No false 404 for the 3D mouse library:** with no offline copy, the viewer now goes straight to
  jsDelivr, so the browser's console no longer shows a red 404 that looks like a fault.
- **Small hinges on a separate pin (PRINT-19):** a small printed hinge turns on a piece of filament, a
  metal rod or a screw, since a thin printed pin breaks. The pin turns free in one part and is held in
  the other, each part lies so the load runs along its layers, and the fit gauge picks the holes and
  gaps. The agent offers a hinge test print cut from the real parts.
- **Values you only try in Customize no longer reach the agent.** Before, the viewer noted them for it
  after 30 seconds, and each preview that failed too. Now the agent gets them when you press Save, in
  the note of a drawing you save over them, or when you press **Tell my agent**, which shows when only
  the agent can fix a problem and now sends the values that failed too, when a preview failed.
- **The rules for copying a real object are shorter (DESIGN-30 to DESIGN-42):** the same steps, without
  the stories of the projects they came from.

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
