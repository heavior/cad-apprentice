# Changes

What changed in each version, newest first. Each version is also a
[GitHub Release](https://github.com/heavior/cad-apprentice/releases). Versions before 0.6.0 are in
the git history.

## Unreleased

## 1.1.0 2026-12-18

- **A part made from scratch has a design page (BASIC-2, BASIC-8):** no research and no tracing, just
  what the design is: the pictures and sketches the person gave, then the agent's sketches with their
  captions, then the person's notes, their words as they gave them first. `tools/design_page.py`
  checks `design/` and writes the page; the viewer shows it at `/design`, with the switch reading 3D
  model | Project, and the first build waits until the page passes and the person has seen it. It
  replaces the research page's sketches page for a design from nothing. Each picture opens in the 2D
  viewer, Sketch draws on paper, and a box takes words; each is a note on the `--watch` line, `(design,
  …)`, answered with `--answer` like any other.
- **The 2D viewer opens a picture to look at:** Comment, in a card like the 3D page's, brings the
  pens, and Discard or Save goes back to looking, as on the 3D page; the pen on a picture still opens
  it with the pens. Close, Esc or a click beside the picture closes it. The research page's large
  views have a close button too, and Esc closes them.
- **The project viewer:** the research page and the design page are the project viewer, and the
  switch reads 3D model | Project on both and on the 3D page. With a model, **Open in 3D** beside
  Print goes to the 3D viewer.
- **Every picture opens the same way:** on the research and design pages, every picture opens in the
  2D viewer and takes a note, the person's own sketches, a document's figures, the sources' pictures
  and the decals included; a note on one names it on the `--watch` line, `(design, note NAME)` or
  `(research, P01, decal roundel.svg)`. Discard leaves the pens at once, with no question; Esc still
  asks first when there are marks.
- **The 3D viewer's notes on the project viewer:** the notes the person left in the 3D viewer, a
  drawing on the model or what they did in the Customizer, show on the design page among their
  notes, and on the research page in a block of their own, From the 3D viewer, with the agent's
  answers. Their pictures open in the 2D viewer and take a note. The viewer's own notes (a rebuild,
  a driver that hangs) stay off.
- **A copy of a real object runs like a software project (DESIGN-30, DESIGN-33, DESIGN-41):**
  research, then making sense of the object as a pass of its own (its parts and small parts, what
  each does, and every photo traced), then the build one task at a time, each tested as it lands,
  and a full test of every photo at the end. A curved surface is read off the photos as lines, each
  with how sure it is and why: `tools/curves.py` finds the photo's edges, soft ones too, fits the
  lines you write in `research/lines/<photo>.svg`, and marks a line held at another photo's angle,
  lowered or false; a false line stays, grey, so no one draws it again. Every picture is traced,
  close-ups, the inside and renders too, and every long edge it shows: `fit` counts each one traced
  or left, an edge that isn't the object's (the background, a person) is skipped with why, and
  `curves.py check research/` fails until every picture is done. The research page shows each
  picture's counts, skipped ones too, so a picture traced in passing stands out. A line's colour
  comes from its part, name and side, so one edge has one colour in every picture of it. A picture
  whose lines look copied off its edges, not read (many lines with one name, names that hedge,
  nearly every line with one confidence), isn't done until they are fixed or the lines file says why
  they stand; neither is one where fit refused a line, or whose lines, skips or edges changed since
  it was fitted, whatever the file times say. On the research page each photo then stands as three
  pictures: the photo, the photo with its lines, and the model from its camera, with the time it was
  drawn; under them, whether they match, how sure the check is (`trace.py verdict --confidence 0.6
  "why"`) and what differs. The viewer's 2D view shows a photo with its lines too. `trace.py match
  --part P09` matches only that part's photos while it is built; `match` alone is the full test. A
  render that changed keeps the one its last check was made on, `renders/match/<photo>.before.png`,
  to judge the new one against: better, worse or only different. A line is labelled with its name
  on its part, not its id. An edge no one way along can fit, one that turns back or a ring, is one
  line in pieces (`data-chains="16@box | 16@box"`), which fit joins end to end; fit names the lines
  that look like pieces of one edge (named as pieces, ends that meet and run on, or one line drawn
  on another), and `curves.py join research/ PHOTO L04 L05` makes them one.
  In the 2D view, the line under the pointer, or under its name, stands out with its name, kind
  and confidence, and Hide names clears the names off the photo. The rules on copying a real
  object were put in the order the work runs.

- **A research viewer with notes (DESIGN-31, DESIGN-40, DESIGN-42):** the research page opens in the
  viewer too, a Research switch beside 3D model: each part is a block with its photos, the model
  beside each photo, its sketches, its renders and what the sources say. A click on a photo or a
  render opens it in a 2D viewer with the 3D viewer's pens (a sketch you drew opens large), and a
  word or a drawing goes to your agent as a note on that part; its answer shows under your note. A
  sketch for a part goes on blank or squared paper, or over a faded render or photo. The Print
  button lays the page out for paper. Opened as a file, the page still works, with no scripts. Every
  photo gets the model drawn from that photo's own camera, in the configuration it shows (a canopy
  open, the gear down), and the agent checks the two side by side, one photo at a time, fixes each
  difference and checks again; the page shows each pair with its check, so you can see what was
  checked and confirm the part. Before tracing or modelling, the agent first makes sense of the
  object, what each part does and how it is made, joined and held, and looks at each finished part
  with an engineer's common sense. Each new detail the build finds or a note brings goes back into
  the research, with a close-up of it, so later renders are checked against every detail. Every
  picture on the page opens full size on a click, a picture added by hand too: the agent's own
  figures and research notes beside the spec show under Research notes. A traced outline has a notch
  only where the background shows through it, never along a shadow inside the body. A traced edge is
  a straight line where the part is straight and otherwise a smooth spline through the points; an
  arc only on a part made round, such as a hole or a dome. Under each pair the page shows every
  difference still to fix or to ask you about, with its part. A picture whose name has a `#`, `?` or
  `%` opens too, and an SVG picture or one no source lists is named as a problem, not left off
  without a word.

- **Saved shots for OpenSCAD pictures:** `scad_pictures.py --save-shot` keeps each picture's
  camera and size in `pictures/shots.json`, and `--shots pictures/shots.json` takes them all
  again after a change, or the ones named. `--shot-from-note` turns the view in a viewer note (its
  camera, crop, hidden and see-through parts and values) into a saved shot, drawn by OpenSCAD with
  the note's framing and roll. A note's crop now records the whole picture's size. A `--camera`
  close-up keeps the camera's whole frame, and `-D` or `--part` on a scene file is refused instead
  of doing nothing. A note keeps the values you changed apart from the rest, so a shot taken
  from it follows later changes to the design's other values.
- **A viewer that always answers:** the Customizer's preview builds the design as it was when
  the parts on screen were built, so for an OpenSCAD design it never waits for the agent's round or
  for the viewer's own rebuild after a Save. A round keeps `stl/view` until its new parts all
  rendered and passed their checks, then moves them in all at once and writes `out/shown.scad` and
  `out/shown.json`: the built copy of the design, with its time, run mode and SHA-1. For a one-part
  design, whose view is `stl/all*.stl`, `stl` mode does the same. Each run reads the design once, so
  an edit saved during a round goes into none of it. When the agent's latest version fails, the
  title gets an amber "older" tag that says when and why, and the line at the bottom of the panel
  says "as built at 14:32" when the file has changed since. A preview that waits for your agent's
  build says since when, and a Save during the agent's round says its rebuild starts once that ends.

- **Moving parts (DESIGN-39, SCAD-34):** a lid, a door, a drawer or landing gear moves in an
  OpenSCAD design on one slider for each mechanism, and each round tries the parts at the ends of
  their sliders, so two parts that only meet when open fail the round. In the viewer the slider or
  the Move tool (M) moves the parts at once, with no build.

- **Decals (DESIGN-38):** paint, stickers, numbers, stripes, logos, printed text, flat screens and
  instrument faces are pictures laid on a part's skin, not thin colored bodies, which flicker in the
  view and print as slivers. A seam, a panel line or a rivet is part of how the object is built:
  geometry, or left out, never a decal. On a copy of a real object the markings are found, sized
  and drawn while making sense of it, before the model; only their place waits for the model. The viewer
  draws them on curved parts, moves them with their part, lists them in a Decals group with an eye
  each, and redraws one when its picture changes. A marking that must show on the print, such as a
  logo in another filament, stays a colored part. The agent finds where a decal goes on a part with
  the kit's placing tool.
- **Needs work:** a design with paint layers modelled as thin bodies fails the audit's DESIGN-38
  row; ask the agent to turn them into decals.
- **A project with research and no model yet** opens the viewer on its research page, with the 3D
  model switch greyed, instead of an empty scene.
- **Audit fixes:**
  - **Research page:**
    - A marking shows its picture, colours, size, station, side and photos.
    - An answer the agent did not write on this computer is not labelled "Your agent".
    - Only pictures the viewer will send are shown, and a file that is not a picture is shown as its
      name.
    - An open 2D viewer takes the new pictures when the research changes, and keeps the note being
      typed.
    - Each pen opens its picture as the page shows it.
    - The decal rows remember their state across a reload.
    - The page is never written through a link: a project from elsewhere can't use it to overwrite
      one of your files. The design page works the same way. A spec that isn't UTF-8 text is named,
      with no error trace.
  - **`trace.py` and `curves.py`:**
    - Photos are read upright from their EXIF.
    - Saves to `cameras.json` are atomic and locked, so two runs at once lose nothing.
    - A name with a folder in it, two photos that differ only by extension, and an option the
      command doesn't read are each refused.
    - A refused line is not drawn.
    - `--fixed N model` needs the model itself to have changed.
  - **OpenSCAD:**
    - A part that changes shape as it moves is checked for clashes as drawn at each pose.
    - Values OpenSCAD can't read back are refused before a run.
    - A note's saved shot follows its list's design.
    - `--jobs 0` is one run per processor in every tool.
    - A scene in a subfolder still shows and saves its part's parameters, but a file it includes
      from outside the project is never read or written.
    - A design that isn't UTF-8 is refused with words, before anything renders.
    - An `include` inside a `/* */` comment that opens mid-line is not read.
    - A view asked for twice in `--views` is drawn once.
    - A pair of parts given two different fit depths is a problem.
  - **Viewer:** Save that writes into several files writes all of them or none.
  - **Printing:** `settings_3mf.py --filament N` never changes the other filaments' values.
  - **Fusion:** a fit of NaN or infinity is refused.
  - **Videos:** `research_frames.py` takes a local file, or a link that starts with http:// or
    https://, which it passes to yt-dlp as a link.

- **Research page: a picture opens large in the Claude app's file pane too:** a click on a
  thumbnail opens it through a hidden checkbox, not a `#pic` link, which does nothing on a page
  the file pane shows from a `data:` URL. The page still has no scripts.

- **The viewer remembers its state across a reload:** the parts list (folded, each group's fold, its
  scroll) and each part's shown, see-through or hidden state, the camera and Keep Z up, Measure and
  its picks, commenting with its tools and the marks not saved yet, and the Customizer's values not
  sent yet. Kept in the browser per project; marks land on the same spots of the model in a window of
  another size.

- **The model beside the photos (DESIGN-40, research skill):** the research page shows each part's
  latest renders from `research/renders/` beside its reference photos, each stamped with the time it
  was made, and a part's `confirmed:` date. It also says when the model changed after that date. The
  builder renders a part again after each change, so the person confirms the parts one by one.

- **Watching the work live (rule BASIC-4):** after each improvement the agent sends the changed parts
  to the viewer at once, in the background, not only when a round ends. OpenSCAD's runner has a
  `live` mode for it: `live:box,lid` redraws only those parts' viewer STLs, with no checks or
  pictures, and plain `live` redraws every part and `view.json`.

- **Real-object rules (DESIGN-32, DESIGN-36) and skills:** from building a model of a real aircraft.
  The scale is checked before tracing (camera distance, centreline anchors, two features agreeing
  across views), photos are tagged by airframe, the trace ends at its last station, and a noted
  disagreement blocks modelling. Each region is checked in rear and 3/4 views too, cuts and paint
  against their face, details from two views, using fast per-region close-ups before the full
  export.

- **`tools/trace.py`:** the tracing for a real object (rules DESIGN-32, DESIGN-36) is a kit tool. A
  small `trace/config.json` per project holds the photo scales; `trace` masks and traces the outlines
  in mm, `tables` writes smooth section tables for the model, `check` lays them over the photos, and
  `model` lays the rendered model over them and scores the match. The research and OpenSCAD skills
  point to it.

- **Research skill (`cad-apprentice-research`):** before modelling a real object, the agent
  searches official sources first and then the rest, ranks each by trust and tags its kind, saves
  pictures (git-ignored: they are other people's), estimates sizes from things of known size, and
  writes a numbered list of parts and features (moving, lit, effects, textures, close-ups) as the
  spec a builder starts from. `tools/research_frames.py` turns a video link into still frames and
  captions and deletes the video; `tools/research_page.py` checks the research and writes a
  research page, where every picture names its source and opens large on a click. Videos are
  searched for the angles photos miss.
- **Declared fits, both ways:** the squeeze is per side and at least 0.1 mm, and a fit drawn far
  shallower than declared (under a third) fails like one drawn too deep. Fusion's fit check refuses
  a body still named `Body1` or two bodies with one name (rule DESIGN-1).
- **Viewer notes:** the agent settles every unread note before it starts or stops the viewer.
- **DESIGN-1:** a color's name is fine where it names the color (`colors`, `paint()`, the per-color
  STL).
- **Review fixes:** Save writes a name two included files set into the later one, the value OpenSCAD
  uses. `settings_3mf.py` refuses one value for a list of different values (a bed outline), a marks
  list of an unknown shape (it used to start it fresh and drop every mark), and running without
  Bambu Studio's profiles; `filament_colour` counts as a filament setting. Print-detail rounds give
  the overlap check the longer timeout and skip the SLOW warnings, which are about fast renders.
- **`settings_3mf.py` sets print settings Bambu Studio keeps:** it writes the value and marks the
  setting changed from the preset (`different_settings_to_system`, in the process, filament or
  printer entry), then reads both back. A value written without the mark goes back to the preset
  when the file opens. Rule BAMBU-8 now says to use it.
- **Print STLs at print detail:** `scad_run.py … stl`, the step before the `.3mf`, renders with
  `$fa = 1; $fs = 0.1`, so a large circle gets 360 sides, not 60. Rounds and the viewer keep the
  design's fast `$fa = 6; $fs = 0.4`. `-D '$fs=…'` sets your own.
- **Measure shows a whole circle's diameter:** a round edge that closes, or the wall of a hole or a
  post, leads with its diameter; an arc or a fillet keeps its radius. The other one is under Advanced.
- **The Customizer shows every part's parameters:** a design that includes files of its own (a fit
  scene that pulls in the part) shows their parameters too, and Save writes each value into the file
  that sets it. Before, OpenSCAD's own Customizer dropped them, and agents copied the parameters
  into the scene, two copies to keep the same.
- **Declared fits:** parts drawn pressing into each other on purpose (a press fit, arms that bend
  round a post) no longer fail the overlap check and get "fixed" away. Declare each with its squeeze,
  `echo("FIT", "arms", "post", squeeze)` in OpenSCAD or `helpers.part_overlaps(bodies, fits=...)` in
  Fusion: that pair must then overlap about that deep, and a fit that no longer presses in fails. The
  viewer marks each part's fit (rule DESIGN-29).
- **The agent marks viewer notes read itself:** `serve.py PROJECT --read NAME…`. Handed out by a listener isn't read any more: until the agent marks a note, every round's log and `--unread` list it again, and after 10 minutes the page's badge counts it. A `--next-note` started with `&` into a file had taken the person's note, and the agent never saw it. The viewer skill now also says: one listener, and only one you hear. Projects from before keep what they had as read.
- **Names say what a part does, never its color:** "Lid band clip", not "Pink ring" (rule
  DESIGN-1).

- **Faster first rounds:** until you approve the shape, a round builds at the default sizes and
  at most quick-checks the changed size across a narrow range, with no full parameter test, so the
  pictures come back sooner. A part made for one thing you measured
  gets a narrow range around your size instead of a wide one (rule TEST-4).

- **The things a part works with are modelled too:** a bracket comes with the two pieces it joins,
  a fender with the bike's fork, a holder with what it holds, as simple see-through shapes kept out
  of every print. You see how they fit and where they clash. Their real sizes are parameters that
  drive both the part and the objects, and the agent lists the sizes it needs you to measure or
  confirm (rules DESIGN-27, DESIGN-28).

- **The viewer is its own skill:** `cad-apprentice-viewer` opens the viewer for "show me", "a preview"
  or "let me see it", and starts the command that hears the notes you leave there. The other skills
  send your agent to it, so a print session listens for notes too. In Claude Code:
  `/cad-apprentice:viewer`. The "send your agent this sentence" badge names it.
- **Text notes can have several lines:** Shift+Enter in a text box breaks the line; Enter keeps it.
- **A stuck 3D mouse driver is handled:** a 3Dconnexion driver that is running but not answering used
  to hide the 3D mouse dot. The viewer now leaves your agent a note, and the dot turns amber. The
  agent asks before restarting the driver (on a Mac, with no reboot). After 3 minutes with no fix, the
  viewer tells you what to do: the command to paste in Terminal on a Mac, restart your computer
  elsewhere.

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
