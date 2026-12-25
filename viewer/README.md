# The viewer

A page in the browser that shows a project's parts in 3D. The person turns the model around, takes
a picture, draws on it and saves a note. The agent is woken by the note, reads it and changes the
model. The page reloads the parts on its own when their files change.

```text
agent: STLs, STEPs + view.json ──► serve.py ──► page (asks for scene.json every 2 s, loads changed files)
                                            │ person draws, clicks Save
agent ◄── serve.py --watch ◄────── notes/ ◄─┘ POST /notes: .png + .svg + .json
```

```bash
python3 viewer/serve.py PROJECT_DIR
```

It prints the address (`http://127.0.0.1:8770/`, or the next free port). Open it in the browser,
or in the agent app's panel (below).
The server listens on this computer only. From the project it sends the page
only the model's files, the decals, the research and design pages with their pictures, and the notes.
It writes into `PROJECT_DIR/notes/`, `PROJECT_DIR/view-style.json` (a color the person picks for a
part) and, for the Customizer's previews, `PROJECT_DIR/out/preview/`. The design file changes only
when the person saves values in Customize and confirms it. It stops after an hour
with no request (`--idle MINUTES` changes that). It needs Python 3.9 or newer and nothing else.
three.js, the 3D library the page draws with, ships with the viewer (`three/`, MIT License), and
works offline. The STEP reader and the 3D mouse library come from jsDelivr when needed, or from
offline copies ([Running offline](#running-offline)). When
there are no parts or `view.json` is wrong, the server doesn't start and prints why. When the kit is updated while the server runs, both pages
say so in a banner, and the agent gets a `server_old` note: restart the server, then reload the page.

## In the agent app's panel

The page can show in a panel beside the chat instead of the browser, so the person sees each
round next to the agent's message. Each agent app does it its own way; the skill tells the agent
which to use (`skills/cad-apprentice-viewer/SKILL.md`).

- **Apps that start servers from `.claude/launch.json`** (the Claude desktop app's preview pane):
  `python3 viewer/serve.py PROJECT_DIR --launch-json FOLDER` adds an entry named
  `cad-apprentice viewer` to `FOLDER/.claude/launch.json`, keeping the other entries. The app then
  starts the server and opens the page in its pane. It may move the server to a free port: the
  server takes the port from `--port` or from `$PORT`, whichever the app sets. With
  `--attach URL` the entry only points at a server the agent already started, for when the app
  can't start it itself. A `launch.json` that isn't valid JSON is left alone. Leave the entry in
  place after the session: the pane keeps its tab and starts it again by name, and without the
  entry it says it couldn't start the viewer.
- **Apps whose agent has a tool to open a page in its own browser panel** (VS Code's
  `openBrowserPage`, and others): the agent starts the server and opens the address with that tool.
- **Others:** the agent opens the address in the person's browser.

No app we checked lets a plugin declare a panel on its own, so the entry goes into the folder the
agent works in. MCP Apps, the shared way for an MCP server to show a page inside a chat, can't
point at a local server yet: the page has to come from the MCP server itself.

Try it on the sample: `python3 viewer/serve.py viewer/sample`. Rebuild the sample with
`python3 viewer/make_sample.py viewer/sample`.

## What the person can do

- **Turn:** drag. The model turns about the point under the mouse.
- **Pan:** right drag, middle drag or shift drag.
- **Zoom:** the wheel or a trackpad pinch, toward the mouse.
- **Views:** the box at the bottom right. Click a face, edge or corner of the cube; the face, edge
  or corner under the mouse lights up first. **Fit** fits the shown parts, **ISO** looks from the
  front right corner, above. Keys for these and the six faces are under **Keys** below. Double-click a shown part, or a row in the parts list, to fill the
  view with it; a group's row fits all its parts.
- **Keep Z up:** a checkbox in the same box, off at the start. When on, Z points up on the screen at
  every moment, while dragging and with the 3D mouse.
- **Parts:** the list at the top left follows the project's tree; the arrow by the title folds it.
  The eye next to each part or group switches it from shown to see-through to hidden. Hovering a
  row fades every other part to 25%, so its parts stand out among hundreds in their own colors; a
  hidden part shows see-through while its row is hovered. One that hasn't loaded yet loads once the
  mouse rests on its row a moment (a STEP file is read then), unless its file is over 50 MB.
  Hovering a part in the view names it and puts a dotted underline under its row and the rows of
  the groups it's in (a folded group is as far as it goes). A long list scrolls under its title,
  so the **3D model | Project** switch, the title and its arrow stay in reach.
- **Isolate, Hide, See Through:** right-click a part, in the view or in the list. **Isolate**
  hides every other part, **Hide** takes this one out of the way, **See Through** fades it so you can
  look through it. ⌘-click rows in the list (Ctrl-click on a PC) to pick several, then right-click one of
  them. **Unisolate** ends the isolation; **Unisolate All** also brings back what the menu hid or
  made see-through. A part hidden with its eye stays hidden.
- **Part colors:** click the colored square in a part's row to change its color. The part changes
  as you move in the color picker, and the color is saved in the project (`view-style.json`, below),
  so it's there after a reload. It's the color in the view, not the color it prints in. A part
  inside a STEP file takes one color for all its faces. In a preview, a part the saved design
  doesn't have can't be colored yet.
- **Decals:** the pictures laid on the parts (`decals.json`, below) sit in a group of their own at
  the end of the list, **Decals**, one row each with a small picture, a "decal" tag and the part it
  is on: `Roundel left · on Body / Red`. Its eye switches it from shown to see-through to hidden,
  as for a part; the group's eye switches them all. A decal shows only while its part does: hiding
  the part hides it and greys its row. It is see-through with its part and fades with it while
  another row is hovered. Double-click its row to fill the view with it. A click on a decal in the
  view picks the part under it. A row with `!` says what is wrong with that decal; the others still
  draw.
- **Scale:** the line at the bottom left, with the grid's step next to its length. The grid is
  right under the lowest part, and its step follows the zoom. Seen from below it isn't drawn, as it
  would lie over the model. Lengths read in mm, then m
  from 1 m, then km from 1 km: the view zooms out to about 20 km.
- **3D mouse (SpaceMouse):** connects by itself through the 3Dconnexion driver. The dot in the view
  box is green when it works; click it to see what is wrong when it isn't. See below.
- **Tools:** a column of buttons above the scale, at the bottom left: **Comment**, **Measure**
  (below), **Customize** (when the design has one, below) and **Section** (below). Each turns its tool on
  and off; the one that's on is blue. In a low window they sit in a row, or in two beside Customize.
- **Add comments:** the Comment tool. Opens the drawing tools in a bar over the top; the
  marks go right on the view. The tools: select, pen (smoothed, picked at the start), line, arrow,
  box, ellipse, text and crop. Five colors and a custom one, three widths, undo with ⌘Z (Ctrl+Z on a PC).
  - Any tool changes marks already drawn, as in the Mac's own Markup: press on a mark to pick it,
    drag it, pull its handles. Whatever the tool, a box or ellipse is grabbed by its line, so you
    can still draw and write inside it. Double-click a text to retype it; Delete removes the picked mark. A
    new color or width goes to the picked mark. A double-click elsewhere lets go of it.
  - **Crop** draws a box, or drags the one already there by its body or corners; a 3 × 3 grid shows
    while it changes. Double-click when done: it goes back to the tool you had.
  - Until the first mark the view still moves: the wheel, a right drag, a drag on empty space with
    Select, the cube, Fit, ISO, their keys and the 3D mouse. A crop doesn't count. The first mark locks
    the view from the moment it starts, and so does a text being typed: the cube and its buttons
    grey out, and trying to move the view makes Discard and Save glow while a note under them says
    "Save or discard your marks to move the view". A click on the grey box, or a click or drag on
    empty space with Select, shows the same words next to the pointer. Undo every mark and it moves again; once it has moved, undo no longer
    brings back marks drawn before, since they would point at the wrong spot. Parts can be hidden
    and shown all along.
  - Once locked, the wheel zooms the picture, right drag pans it, **Fit** (⇧⌘V) shows it whole.
  - The note keeps the camera, the parts shown and the marks as they are at the click on Save, and
    the picture as it was when the view locked. A window resized after that changes nothing in it.
  - **Save** saves the note and copies its picture to the clipboard. A panel that doesn't let the
    page use the clipboard (the Claude desktop app's pane) gets the note saved anyway, and the page
    says the copy failed; the agent reads the note from `notes/` either way. **Discard** leaves without
    saving. Esc closes a text being typed, then lets go of a picked mark; after that it leaves too,
    but asks first when something is drawn, cropped or written. A second click on the Comment tool does the same as Esc.
- **Move parts:** when the design has parts that move (a lid, a door, a drawer), drag one to turn it
  on its hinge or slide it on its rail. No tool to turn on. Over such a part the pointer is a hand,
  the tip names the part and its slider's value, and every part that will move with it lights up. They
  follow the drag, and the value stays inside its range. A part on a joint that
  stands on another moving part (a knob on a lid) moves the outer one. Esc during a drag puts the
  value back. A drag on a part that doesn't move, or on empty space, turns the view, and so
  does an Option-drag (Alt on a PC) that starts on a part that moves; Linux desktops often take
  Alt-drag to move the window. While Measure is on every drag turns the view, and nothing moves while
  a comment is open, while Section view asks for a part, or while its plane is unlocked. Nothing is built: the slider in Customize moves with the part
  (below). In a design with nothing to customize, the part stays where you leave it. A part whose
  shape changes as it moves says so in its tip and moves on its slider only.

## Keys

New features follow OpenSCAD's keys and words; where OpenSCAD has nothing, Fusion's, and a key of
the viewer's own where neither has one. ⌘ is Ctrl on a PC, and each button's tooltip ends with its
key the way that computer writes it (⇧⌘V on a Mac, Ctrl+Shift+V on a PC). The keys don't work while typing in a box or with a dialog open, except the Customizer's F5
and Esc, which work in its boxes too. A letter key
is the key in that place on a US keyboard, so ⇧⌘V stays where it is on any layout.

| Key | Does | From |
|---|---|---|
| ⇧⌘V | Fit: all shown parts; once a comment is locked, its whole picture | OpenSCAD View All |
| ⌘0 | ISO, the corner view | OpenSCAD Diagonal |
| ⌘4 … ⌘9 | Top, bottom, left, right, front, back | OpenSCAD |
| F5 | Update the view, while the Customizer is open | OpenSCAD Preview |
| Esc | Stop a render; in a comment, let go of a mark or leave; in Measure, drop the picks, then close it; leave Section view while it asks for a part | Fusion |
| D | Measure on and off | OpenSCAD Measure Distance |
| S | Section view on and off | the viewer's own |
| ⌘Z | Undo a mark | both |

Not taken: OpenSCAD's ⌘[ and ⌘] zoom (Chrome's back and forward on a Mac) and F6 (there is no
separate full render). A browser may keep some keys for itself, as Chrome's ⌘1–⌘9 switch tabs: the
page asks for them first, and the buttons always work.

## Measure: sizes and distances

Works like Fusion's Measure and uses its names, such as Selection and Precision. The **Measure** tool (or D) opens its panel;
click the tool again, D, or × to close it. Closing drops the picks.

- **Where.** In the Customize panel's place, on top of Customize when both are open: at the side
  on a wide window, in the sheet at the bottom on a narrow one. With Customize closed it keeps the
  same place and width, so nothing jumps when Customize opens.
- **Height.** Measure is as tall as its rows, so it grows with each pick. Drag the line under it to
  set the most it takes; a pick that needs more room drops that limit, and so does a double-click on
  the line. Measure takes at most 45% of the panel until you drag it. On a narrow window, dragging
  the sheet's top shrinks Measure first, then Customize, so Customize is never pushed off the
  screen.

- **Pick:** click a face of a shown part. Near one of its corners (8 px) the click picks the
  corner; near one of its border edges (6 px), the edge. What a click would pick lights up under
  the pointer. Drag, right drag and the wheel still move the view; a double-click doesn't zoom to the part here; it counts as two picks.
- **Rows.** Each pick takes one row: `1) Edge · deck ........ Length 6 mm`, the part's name cut
  short when it doesn't fit. A second size that goes with the first, like an arc's radius, gets a
  row under it. Two picks add `Result: ........ Distance 1 mm`.
- **One pick** shows an edge's length, an arc's radius, and a whole circle's diameter: a round
  edge that closes, or the wall of a hole or a post. The tag 1 marks it on the model, and the size is
  drawn there too, as a line with its label: ⌀ for a diameter, R for a radius. With Advanced
  open: a corner's X, Y and Z, the other of radius and diameter, an arc's center, a face's area and
  loop length (the length of its border).
- **Two picks** show the shortest distance between them, drawn as a line on the model, and the
  angle between two flat faces or straight edges. A round edge, a circle or an arc, is measured from
  its center, so two of them give the distance center to center. To measure from the side of a hole
  or a post, click its wall. With Advanced open: the distance between two
  parallel planes, the least and the most distance between two round things, their center distance
  when it isn't the Distance above, and the X, Y and Z deltas between two points (corners or centers). Keep clicking to measure something else, with no need to clear: the third click
  replaces the first pick, the fourth the second, and so on.
- **The distance line** is white with a black outline and ends in an arrow at each pick, so it
  shows on a dark part, a light part and the white page. Fusion's plain white line gets lost on a
  light part. When the picks are close, the arrows point in from outside and the label moves off
  the line.
- **≈** before a value means it's close, not exact: the part is made of flat triangles there (a
  ball's area, the distance to a round wall made of flat strips).
- **Advanced** shows the full list under a "Selection 1" heading for each pick, with the sizes
  above and **Precision**, the decimals from 0 to 8. Length, radius (diameter for a whole
  circle), distance and angle always show. The browser remembers Advanced and Precision. Click a value to copy it.
- **↺** next to × (or Esc) drops the picks, like Customize's ↺; Esc again closes the tool.
- A part that changes on disk, moves, or is hidden or made see-through drops the picks: "The part
  changed. Pick again." A scaled part can't be measured.
- While you comment, the picks stay and go into the picture and the note (its `measure` entry: each
  pick's part, kind and sizes, and the result), but you can't pick new ones.

## Section view: look inside

The **Section** tool (or S) cuts the model open with a flat plane. The half nearer you is taken away
and stays as a very faint shadow you can click through. Each cut part is filled with its own color and
thin slanted lines, so it reads as solid. Nothing is built and no file changes.

A blue bar asks which part you want to look inside, and stays until you answer. The part under the pointer turns blue. Click one, in the view or in the parts list, and the plane
goes through its middle, parallel to the origin plane (XY, XZ or YZ) that faces you most. Seen from a corner, where all three face you the same, it's XZ. Where the
middle of a part is empty, between pieces far from each other, the plane goes through the piece you clicked. Esc, S or × leaves without a cut. It doesn't ask when only one part is
shown, when a comment is open, or when you press the Section button from the keyboard: the plane then
goes through the middle of the shown parts. If you hide parts until one is left, that one is the answer.

- **Where.** A bar along the bottom of the view, between the tools and the view cube, or below them
  when it doesn't fit there: the tools, the scale and the cube then move up. On a narrow window it's in the sheet at the bottom, above Measure and
  Customize. When the view gets narrow, the bar drops words and keeps its name and every control.
  It stays where it is while you zoom.
- **Moving the plane.** Unlocked, a drag that turns the view turns the plane instead, and the model
  stays. It turns about the middle of the part you clicked; once you've pushed the plane away, about the point of the plane nearest to it. A 3D mouse turns and pushes the plane; its zoom brings the plane nearer you or takes it away.
  A twist of the plane in place, which would cut the same, does nothing.
  The wheel, a pinch and a right drag still zoom and move the view, and so do ISO, Fit, the view cube
  and the camera keys. To turn the model with a drag, lock the plane.
- **How far it goes:** past everything shown, on both sides, however the plane is turned. The part you
  clicked only sets where it starts. The plane stays where you leave it, also off the model.
- **The plane's shape** is a rectangle around the model with a grid, and in it an outlined patch around
  what the plane cuts. The rectangle and the grid are fixed to the plane, so they show how it moves: the
  squares keep one size, and a line always goes through the same point of the plane. The patch
  changes as the plane goes through the model, and shows on every cut in the view, also past the
  rectangle. With no cut there's no patch. Close up, the rectangle is only a part of the plane, and its
  edges may be out of the view. It stays where it is on the plane until a zoom or a pan makes it too large
  for the view, or leaves too little of it there; then it's drawn again at a middle size, around the cut
  you see. The patch's border is a little wider when locked.
- **Lock** fixes the plane to the model and saves it, so it turns with the model. Click it again to
  unlock. A saved plane comes back without asking.
- **Depth:** the slider, or the number in mm. 0 is the end of the model on the side that's taken
  away. The slider goes from just before the model to just past it; the number shows less than 0, or
  more than the model's depth, when the plane is off the model.
- **Flip** takes away the other half. **Reset** (↺) drops the plane, a saved one too, and asks for a
  part again.
- **Saved or not.** The first Lock saves the plane; one that was never locked is gone when you turn
  Section off. A saved one keeps what you change later, and comes back locked when you turn
  Section on again. A reload, also on another day, brings the plane back as you left it, locked or
  not. Each project has its own. If the plane can't be saved, because the browser stores
  nothing for the page or the viewer's server doesn't answer, Lock says so.
- **See-through parts** are cut but not filled. A part whose mesh isn't closed, or has triangles
  facing the wrong way, isn't filled either: you see its inside walls. Each part is cut on its own.
  Where two overlap, the cut shows the one lower in the parts list.
- Clicks, tips, the right-click menu, moving parts and marks work on what's left: the cut face
  belongs to its part. **Measure** works on the parts' own faces, edges and corners that are left;
  a cut face can't be measured.
- **While you comment**, from the first mark on, the cut can't be changed, like the view. The note
  says where the plane is (`section`, below).

## Customize: change the parameters and see the model

When the project has a design the viewer can build, a **Customize** panel shows its parameters,
like MakerWorld's and Thingiverse's Customizer. The person changes a value; the model on screen is
built again with it. Until the person presses **Save**, the design file, the saved STLs and
`view.json` never change: a preview is built into `out/preview/` and shown in place of the saved
parts until the values are back to the built ones.

- **Which design.** One `.scad` file in the project folder, or one Fusion script in
  `scripts/fusion/NAME/` whose build code (`build.py`, or any other `.py` beside the entry file) has
  the preview mode (below). With more than one, name it
  in `view.json`: `"customize": {"openscad": "box.scad"}` or `"customize": {"fusion": "box"}`.
  `"built_with"` there lists values the saved STLs were built with, when they differ from the file's.
  No design: no panel.
- **Where.** A panel 340 px wide on the right when the window is 700 px wide or more; narrower, a
  sheet over the bottom of the view. The Customize tool opens and closes it; closed, the model gets
  the whole window, and the tool shows the state: a dot when values are changed, a spinner while it
  builds, a red dot on an error. Open or closed is kept for the next visit. The Measure panel, when
  open, sits on top of it ([Measure](#measure-sizes-and-distances)). Drag the panel's left
  edge, or the handle on top of the sheet, to give the model more room; a double-click on it brings
  back the usual size.
- **The head.** The title with **Discard** and **Save** on its right, as in the comments bar, and
  under it the state chip, how many values are changed ("2 changed") and ↺ **Reset** right after
  it. Save is the only blue button. Under the head, the **Update live** switch, then **Update**
  (only while it's off); the row stays on top while the values scroll.
- **The values.** One long list of groups that fold. OpenSCAD: a group per Customizer tab, in file
  order, then the Hidden values that have a range under **More**. A design that includes files of
  its own (a fit scene that pulls in the part, `include <../part.scad>`) shows their parameters too,
  each in its place, as if they were its own; Save writes each value into the file that sets it. OpenSCAD's own Customizer leaves an included file's out; libraries such as BOSL2 never show. Fusion: the favorites in
  **Parameters**, the rest in **More**. A group starts open unless it is More or its name says
  "optional" (`/* [Deck (optional)] */`); the person's own fold or unfold is kept for the next
  visit to that project, and a folded group's head says how many of its values were changed. Each value gets its control: a slider with a
  box for a number with a range, a box with − and + for one without, a list for choices, a switch
  for a yes/no or true/false, a text box, a hex box with a color swatch that opens the system's
  picker, a box per number for a vector. The unit sits right of the box, in a column that keeps the
  boxes lined up: Fusion's own, or for OpenSCAD the one the comment names ("(mm)", "in degrees"),
  never a guess. The help under each is the design's own comment, and a dot beside the name marks a
  value that isn't the built one.
- **When it builds.** 200 ms after a slider, list or switch stops moving; 700 ms after typing stops,
  or at once on Enter or leaving the box. A change while a build runs stops it and starts the new
  one: the newest values always win. Esc or **Stop** stops a build. **Update live** starts on for
  OpenSCAD and off for Fusion, where each build takes seconds and holds Fusion; with it off, nothing
  builds until **Update**, F5 or Enter in a box. The person's choice is kept per project, like the folded
  groups (every project is served on the same port, so the browser store is shared).
- **What a preview builds from.** An OpenSCAD preview builds from the built copy of the design
  (`out/shown.scad`), the design as it was when the parts on screen were built (`out/shown.json`
  names it and gives the time). The panel's values are that copy's, so every one moves something the
  preview can build, and a preview never waits for your agent's build or the viewer's own rebuild.
  When the design file has changed since, the line at the bottom of the panel reads "OpenSCAD ·
  rocket.scad as built at 14:32". When the agent's latest version fails, the title gets an amber
  **older** tag, whose tooltip says when it failed, which version is on screen and why. A project
  with no built copy builds from the design file and waits for your agent's build, as below.
- **Moving parts.** A design with parts that move has a first group, Moving parts, with one slider
  per mechanism: a lid's angle, a drawer's travel. Moving one builds nothing; the page turns or
  slides the parts at once, and dragging a part moves the same slider. Their values still count
  as changed, for Save and for the agent's note. When the values sit in a state the object
  never takes, a line under the values names the two and says they "never sit like this together
  on the object"; nothing stops the values. A part whose shape changes with its slider builds a
  preview, as any other value does.
- **Wrong values.** A box that isn't a number, or a value of the wrong kind, turns red with what it
  must be. Nothing is changed for the person and nothing builds until it's fixed.
- **Outside the limits.** A value past its range is allowed, to test how far the design holds: the
  row turns amber and says what the design wants. Before it builds, a dialog lists those values
  and asks **Build anyway** or **Go back**; a value said yes to isn't asked again. With Update live
  on, an out-of-range value waits for Enter in its box or F5 (off, for Update or F5, as any change). The design file's own value never asks,
  even when it is out of range: ↺ brings that one back as it is. Save writes them too, with a note
  on each row, and the agent's note lists them under `outside`.
- **Back.** ↺ beside a changed value puts it back; ↺ **Reset** after "2 changed" puts all of them back and leaves the
  panel open; **Discard** puts them all back and closes it. Values back at the built ones show the
  saved parts again, with no build.
- **Save** writes the person's values into the design file as its new defaults. A dialog first lists
  each value that differs from the file, the file's value then theirs (`150 → 160 mm`), each ticked;
  they untick the ones to leave and press **Save N values**. It warns, but never refuses, when the
  agent is building now or the model on screen isn't built with these values yet. If the file
  changed since the dialog read it, nothing is written: the dialog shows the file's values now and
  they save again. Only a plain value on its own line is written (a number, true or false, text, a
  list of numbers; for Fusion the value in its `PARAMS` row, unit kept, `viewer/save_values.py`); a
  formula, a value over several lines or one set twice says why on its row and goes to the agent to
  change. The file is written whole and read back; a check that fails puts the old text back. Then
  the panel closes and the viewer builds the saved parts again on its own, so they match the file:
  for OpenSCAD the round (`scad_run.py … round --quiet`), for Fusion a run in saved mode and then
  `collect`, waiting while the agent's own run of the design holds it. The chip says
  **Rebuilding the parts… 12 s** (for OpenSCAD, **Saved. The parts rebuild once your agent's build
  ends** while it waits for your agent's build), then **Parts rebuilt · 12 s** for a few seconds; a
  failed rebuild shows its error. Fusion's chip says **Rebuilding the parts…** also while its
  rebuild waits for your agent's build. With no built copy of the design, previews wait for the
  rebuild. If the design file changed while it ran (a second Save, or the agent), the viewer builds
  once more. If the viewer stops mid-rebuild, a `rebuild` note with `interrupted` tells the agent to
  run a round. A `customizer` note with `saved` (and `not_written`) tells the agent what was saved, and a `rebuild` note says how the
  rebuild went (its log's last lines when it failed). When a value wasn't written, nothing builds:
  the agent changes that value and runs a round.
- **The state** is a chip in the head: **Saved design**, **Not updated yet**, **Rendering… 4 s** (with
  a bar), **Waiting** (your agent's build holds the design; the preview starts when it ends. An
  OpenSCAD design with no built copy yet waits the same way), **Preview · 2.7 s** (your values, and
  how long they took), an error or **Stopped**. **Viewer stopped** when its server is gone. An error's chip
  says what to do in a few words; hovering it shows the whole message. The model stays at the last
  values that built. When the person can fix it (other values, open Fusion, try again), the box
  under the head says how. When only the agent can (a missing entry file, a script that crashed or
  doesn't compile, a broken `view.json`), the chip says **Needs your agent** and the box says what to do, with a **Tell my agent** button (the only place it shows) that writes a `customizer` note holding the fix, the full
  error and, when a preview failed, the values it failed with. A Fusion step over its time limit doesn't stop a preview: the model shows, and the
  box says "A step is slow in Fusion.", whose note names the slow steps and the
  values that made them slow. Stopping a Fusion build says
  "Finishing the last Fusion build first": Fusion can't stop mid-build, so the next one waits for it.
- **A Fusion build shows where it is.** The chip says **Waiting for Fusion… 3 s** until the runner
  add-in takes the request, then **Building in Fusion… 12 s**, and the box under it the step Fusion
  is on now (the last line of the build's log). Waiting over 15 s turns it yellow and asks whether
  Fusion is open with the CadApprenticeRunner add-in running. If the runner drops the request
  without an answer, the chip says so at once instead of waiting out the 10 minutes. While the
  agent's own run holds Fusion, the box says "Waiting for your agent's build to finish, since 14:32
  (3 min). Then the preview starts." and the warning that asks whether Fusion is open stays off.
- **While commenting,** the values are locked. A note saved over a preview says so and lists the
  values (`customizer_values` in its `.json`).
- **The agent hears only what the person sends.** Values the person tries and doesn't save write no
  note, and neither does a preview that fails. The agent gets a note when the person presses **Save**
  (a `customizer` note with what it saved), saves a drawing (its note carries the values on screen) or
  presses **Tell my agent**. It gets them from `--next-note` like any note (the cad-apprentice-viewer
  skill).

**OpenSCAD** builds with `openscad/tools/scad_preview.py`: each part and color as in a round, with the
values given as `-D`, up to 2 minutes per part, several parts at a time.

**Fusion** builds with `fusion/tools/fusion_preview.py`, through the runner add-in (Fusion must be
open). The first preview opens a new unsaved tab; later ones build in that same tab and change only
what the values changed. The person's own tab comes back to the front after each. The tab is never
saved, and it closes when the values go back to the built ones or the viewer stops. The parameters
come from `stl/params.json`, which `collect` copies after a normal round: until a round writes it, the
panel says to build the design once in Fusion. A script with no preview mode yet gets a panel that
says to add one. A preview and the agent's own run never build the same design at once: the
one that comes second waits (the agent's run up to 12 minutes, then it stops and says why). The
viewer stops waiting on a Fusion preview after 10 minutes.

A Fusion script made before this version has no preview mode: copy `fusion/template/Entry.py`'s
new lines into its entry file (`PREVIEW_READY` marks them), copy that file to Fusion's Scripts
folder again, and add the template `build.py`'s `MODE == 'preview'` lines. The panel says which part
is missing.

## What the agent writes: view.json

`PROJECT_DIR/view.json` names the parts and how they nest. Paths are relative to the project.
For an OpenSCAD design, each round of `openscad/tools/scad_run.py` writes it, one entry per part
with its colors as children when it has more than one (`openscad/README.md`).

```json
{
  "title": "Bracket, round 3",
  "parts": [
    { "name": "Base", "stl": "stl/base.stl", "color": "#b9bec4" },
    { "name": "Arm", "children": [
      { "name": "Bar", "stl": "stl/arm/bar.stl" },
      { "name": "Hook", "stl": "stl/arm/hook.stl", "hidden": true }
    ]}
  ],
  "params": { "arm_length": 50 }
}
```

- **The tree copies the design's own tree.** For a Fusion design that's its component tree:
  the same names, nesting and order as Fusion's browser, and no groups made up. Only when the
  design has no tree (loose STL files, a board) group the parts the way a person reads them best.
- Each part has a `name` and one of `stl`, `step` or `children`; a group needs at least one part.
  The children of a part are its pieces (an OpenSCAD part's colors), which move with it; with
  `"group": true` they are parts of their own, each named on its own in `moving` and `fits`.
  An OpenSCAD round writes those from the design's `groups`.
- **Copies of one component** (Button 2, 3, 4 placed from Button 1) each need their STL in their
  own place. Export each copy through its occurrence (`helpers.write_stl` takes one). If two
  copies' STL files come out the same, the export took the component and every copy sits at the
  first one's spot: export them again, each through its occurrence.
- `color` is optional; parts without one get colors in turn, which move when a part is added: set
  each part's color in `view-style.json` instead (below). A STEP part keeps the colors in its file
  unless it has one.
- `at` and `turn` (optional) move a part or a whole group: `"at": [x, y, z]` in mm and
  `"turn": [x, y, z]` in degrees. It turns about the origin, about x, then y, then z, and then
  moves by `at`. A group's move carries its parts, and a part's own comes on top. Use them when a
  file sits away from the others, as a file from another program often does.
- `hidden: true` starts a part, or a whole group, hidden.
- `see_through: true` starts a part, or a whole group, see-through (a window, a cover over the
  works). `hidden` wins when both are set.
- `fits` (optional) are pairs drawn pressing into each other on purpose, as
  `[{"parts": ["arms", "post"], "mm": 0.3}]`: each part's row says `fits post`, so the overlap in the
  view reads as the design. OpenSCAD rounds write them from the design's `FIT` echoes (rule DESIGN-29).
- `joints`, `moving`, `drivers` and `not_together` (optional) let the page move the parts. An
  OpenSCAD round writes them for a design with moving parts (rule SCAD-34): each joint (`kind`
  revolute or prismatic, its `parent` joint, `axis`, `pivot`, the driver it goes `by`, `driving`,
  and a follower's `curve`), each moving part's `joint` and `grip` (the driver a drag on it moves), each driver's `min`, `max`,
  `step`, `value` and driving `joint`, with `rebuild` when the part changes shape with it, and the
  pairs of driver ranges the object never takes together. The part files are built unposed,
  each joint at zero, and the page poses them. The server refuses a `view.json` whose table doesn't
  hold together.
- `params` (optional) are the design's key values. The page doesn't show them; each note carries
  them, so you know which version the person drew on.

### View colors: `view-style.json`

**Every design gets fixed view colors, picked by you and kept in `PROJECT_DIR/view-style.json`.** The
person can change a part's color in the page, and the server writes it to the same file, one part
per line.
A runner makes `view.json` again each round; no runner touches `view-style.json`, so the colors stay
the same from round to round and the parts never change color under the person's eyes. Keep it in
git with the design.

```json
{
  "Case": { "color": "#b9bec4" },
  "Case / Lines": { "color": "#c77b5c" },
  "Window": { "color": "#6f8fb3", "see_through": true },
  "Buttons": { "color": "#7fa66a" }
}
```

- Each key is a part's path in `view.json`: names joined by ` / `, and the second of two
  parts with one name is `Lid (2)`. The tooltip on a part's row shows it. Each entry has any of
  `color`, `label`, `see_through`, `hidden` and `lighten`. The server lays it over `view.json` (or over `stl/` when
  there's no `view.json`); the nearer entry wins.
- **The list shows names people read.** A name written for code reads as words: `main_shell` is "Main
  shell", and `fender_r` beside `fender_l` is "Right fender". When that still doesn't tell a person
  what the part is, give it a `"label"`, up to 80 characters: `"cvr_2": { "label": "Battery door" }`.
  The notes keep the part's own name.
- A group's `color` goes to each part under it that has no entry of its own: one entry colors a
  part with several print colors. `see_through` and `hidden` start the group's parts that way.
- **Pick colors for seeing the shapes, not the print's filaments:** black and white hide the edges.
  Neighbors that touch get colors that differ. Same kind of part, same color.
- **Windows, glass, clear covers and other see-through parts get `"see_through": true`,** so the
  person sees what's behind them from the start.
- **Don't ask about colors and don't bring them up.** Write them once, when the design first shows
  in the viewer, and give each new part a color when it's added. Change one only when the person
  asks; then change it in `view-style.json`, so it stays.
- **Keep the colors the person picked.** Read the file again right before you change it, and change
  only the entries you mean to: a color you didn't write there is theirs.
- A part from another program (a board, a bought module) shown from its STEP file keeps the
  file's own colors: give it no `color`. A color the person picks for one part inside it is kept
  under that part's own path (`Board / PCB / Socket`), and goes with that name when the file changes.
- **The OpenSCAD runner lifts dark print colors** in `view.json` and in the pictures, so a part
  printed in black shows dark grey (`#4c4c4c`) with its edges, slots and holes. White shows a little
  grey, so it stands out from the white page. `"lighten": false` on a part, or on a group for all its
  colors, keeps its dark colors as they print. A `color` you set here is shown as you set it.

With no `view.json` the server lists `PROJECT_DIR/stl/`. The files at the top start shown. Each
subfolder is a group that starts hidden, since subfolders often hold other sizes of the same parts.
A file at the top over 50 MB starts hidden too, with its size in the list: a big file takes a moment
to load.

### Decals: `decals.json`

**Paint, stickers, numbers, stripes, logos, printed text, flat screens and instrument faces are
decals** ([rules/design.md](../rules/design.md)): an SVG file in `PROJECT_DIR/decals/`, its text
turned into paths, laid on a part's skin by an entry in `PROJECT_DIR/decals.json`. Like
`view-style.json`, no runner writes it. Keep both in git with the design.

![The decals demo in the viewer: a roundel on each side of the body and a number on a fin, each a row of its own under Decals](../demos/decals-openscad/pictures/viewer.png)

*The demo in [demos/decals-openscad/](../demos/decals-openscad/README.md).*

```json
[
  {"name": "Roundel left", "image": "decals/roundel.svg", "part": "Body / Red",
   "at": [120, -14.2, 30], "normal": [0, -1, 0], "up": [0, 0, 1], "size": [24, 24], "mirror": "y"},
  {"name": "Number", "image": "decals/number.svg", "part": "Tail", "at": [0, 0, 55],
   "normal": [0, 0, 1], "up": [1, 0, 0], "size": [30, 12], "depth": 8}
]
```

- `name`: shown in the list; no two decals share one. `image`: an `.svg` (or a `.png`, a photo of a
  real sticker) in `decals/`. `part`: the full path of one part (`"Group / Part"`, by the names
  in `view.json`), not a group.
- `at`, `normal` and `up` are in **the part's STL file coordinates, in mm**, before its `at` and
  `turn` in `view.json`: the decal moves and turns with its part. `at` is a point on the skin,
  `normal` points out of the skin there, `up` is the way the picture's top points. Seen from outside,
  the picture reads left to right.
- `size` is the width and height in mm. The picture is stretched to it; when its own shape differs,
  the row's tooltip says so.
- `depth` (mm, 6 if left out) is how far the decal reaches out of and into the skin from `at`, half
  each way. On a curved skin it must cover the curve: a 16 mm decal on a 20 mm tube needs about 12,
  or its top and bottom are cut off. Faces turned more than 80° from `normal` get none of it, so a
  decal on a thin plate stays off its back.
- `"mirror": "y"` adds a copy, `"<name> (mirror)"`, reflected across the part's `y = 0` plane, its
  picture not reflected, so text reads right on both sides. `"x"` and `"z"` work the same way.
- **To find `at`, `normal` and `up`,** cast a ray at the part's STL with the kit's tool and paste
  what it prints:
  `python3 <kit>/tools/decals.py place stl/view/body.stl --from 120,-80,30 --dir 0,1,0`.
  The suggested `up` is the part's +z laid on the skin (+x on a skin that faces up or down); give
  `--up` for another.
- A broken `decals.json` (not JSON, a key missing or of the wrong kind) stops the view with a message
  naming the decal, as a bad `view.json` does. A missing picture, a missing part or a group as `part`
  only marks that decal's row with `!`.
- A decal is a projection along `normal`, not a wrap: where the skin turns more than about 60° away
  from it, the picture stretches. A stripe all the way around a body is one decal per side.
- Change the SVG or the entry and the view follows within a few seconds (two polls), as it does for a part.

### STEP files

A `step` part (`.step` or `.stp`) shows as a group of the parts inside the file, folded at the
start, since a board holds hundreds of parts. Each part keeps the colors in the file, face by face.
Inside, the parts follow the file:

- **A file with sub-assemblies,** as Fusion and other CAD programs export, keeps its tree: every
  level, in the file's order, each part under the name the program gave it (`Wheel:1`).
- **A flat file,** as a board's is, has no tree to follow, so it's grouped to read: each part named
  by its reference, such as `U1 · SOIC-8`, sorted by it, and parts placed more than once (R1, R2,
  R3…) in a folded group named for their model.
- **A file whose parts are named like a board's** (R12, U1, J3: at least two of them, and at least
  half of the named parts) is grouped the same way, even when a module on it has parts of its own.

The page reads the file itself, in the background, with
[occt-import-js](https://github.com/kovacsv/occt-import-js) (`occt/`, below). Its 7.6 MB library
comes from this computer's offline copy or from jsDelivr, hash-checked; when neither works, the
file's row shows "!" and says what to do. The file stays one
row with "reading STEP…" until it's read. That takes a while: a 200-part board took about 8 s, a
950-part board about 15 s (on an M1 Max, in Node). A file that changes is read again; until
then the old parts stay. Moving a part with `at` or `turn` reads nothing again.

When `view.json` goes wrong while the server runs, the page shows why, and so does
`GET /scene.json`. The page waits until
it reads the same file twice in a row before it reloads, so it doesn't catch a file half-written.

## What the agent reads: notes/

Each saved note is three files in `PROJECT_DIR/notes/`, named by time, such as
`2026-12-08_123612`:

- `.json`: read this first. It holds:
  - the camera (where it looked from, in words and numbers);
  - the scale (`mm_per_px`);
  - which parts were shown, see-through or hidden;
  - `section`, while Section view is on: the plane that cuts the picture, in the model's coordinates.
    Every point `p` with `normal·p = distance_mm` is on it, and `normal` points to the half that is
    cut away, as `removed` says in words. `cuts` lists the parts the plane goes through; `cut_away`
    lists the parts that are wholly gone from the picture, though `parts` still lists them as shown
    or see-through. `locked` and `saved` are the plane's state in the viewer. For a mark on a cut
    face, the point in `on` lies on that face, inside the part;
  - `params`;
  - the version of each file on screen;
  - each mark: its type, color, place in pixels, its text (the person's words are in the text
    marks), and `on`, the part and the point in mm that the mark points at (`null` when it points
    at empty space). A mark whose point is outside the crop has `clipped: true`; a mark wholly
    outside the crop is left out;
  - each mark's `parts`, the paths of the parts it meets, so you can tell what it is about without
    opening the picture. An arrow has `from` and `to`, the part at its tail and at its tip (`null`
    for empty space); it lists nothing for the parts its shaft crosses. A line or a pen stroke has
    `touching`, every part under it. A box or an ellipse has `inside`, the parts seen wholly inside
    it (its stroke may lie over their edge), and `touching`, the parts its outline crosses or that
    reach out of it. So does a pen stroke drawn round something and back to near its start (a gap
    up to 20 screen px, or a fifth of its size): it is a loop, closed from its last point to its
    first. A pen stroke that only goes back and forth, or crosses itself like an 8, stays a stroke. Lists start with the part the mark covers most. Only parts shown count, as
    seen in the picture: a part hidden behind another isn't listed. The parts are read off the
    whole view, so with a crop a mark's parts can include some outside the crop. (An arrow or
    line's own `from` and `to` are its ends in pixels);
  - each mark's `marks`, the other marks of the note it meets, under the same keys as `parts` (`from` and `to`,
    `touching`, `inside`), so
    an arrow from a text to a part, or a box round a text, tells you which words go with which
    part. Each is `{"index": 2, "type": "text", "text": "too thin"}`: its place in the note's
    list of marks, counting from 0, its type, and for a text its words. An arrow names only the
    marks at its two ends. An end is at the nearest mark whose ink is within 4 screen px of it;
    a thick stroke, or a view zoomed out while drawing, gets more. A text gets 0.6 of its
    letter height. An end with no mark that near, inside a box, an ellipse or a pen loop, is at
    that one. A box, an ellipse or a pen loop lists in `inside` the marks wholly inside it, and in
    `touching` only the texts, boxes, ellipses and loops its outline crosses: a line or a pen
    stroke that crosses it names it instead. A text names nothing; the marks round it or pointing at it name it. A mark
    that meets no other mark has no `marks`. A mark the crop leaves out isn't named, but two kept
    marks that meet only outside the crop still name each other;
  - the crop, when there is one, with the whole picture's `full_width` and `full_height`.
- `.svg`: the marks alone, small. Read it when the JSON isn't enough.
- `.png`: the picture with the marks, drawn larger when the letters of a text typed zoomed in would be too small to read.
  The JSON's pixels are this picture's. Open it only when you need to see the model.

The viewer marks each note it writes. `viewer_mark` in the JSON is a code made from the note, its
picture, its SVG, its name and the project's folder, with a key kept only on this computer
(`notes.key` in the viewer's data folder, made when the first note is saved). A note with no mark,
or with one that no longer matches (it came with a project, was changed by hand, or was copied from
another project), is not the person's word. Its `--watch` and `--unread` line says
`not made on this computer: show the person and ask first` after the kind; `--next-note` prints
that on a line of its own after its path, starting with two spaces; and it never folds into the
Customizer's line. The mark says who wrote the note, not that what it holds is safe to run.

To hear of each note as it comes, watch the project after opening the viewer:

```bash
python3 viewer/serve.py PROJECT_DIR --watch
```

It starts no server. It prints one line for each new note, `note notes/NAME.json (KIND): SUMMARY`,
where the summary is the note's text or what it says happened, cut at 200 characters. It keeps
running while a viewer server for the project is running. When the last one stops, it prints
`stopped: no viewer server runs for this project` and exits. Run it where each printed line reaches the agent at once (Claude Code's Monitor
tool). Each server leaves `notes/.server-<pid>` with its port while it runs, and the watch asks it
`/alive` every 5 s; the server stops by itself an hour after the last page closes; the watch's checks don't keep it running. When no
server is running yet, the watch waits for one for 10 minutes (`--wait MINUTES`), then exits with 1.

Where nothing can stream lines to the agent, wait for one batch of notes instead:

```bash
python3 viewer/serve.py PROJECT_DIR --next-note
```

It starts no server. It waits for notes you haven't read yet, prints their paths and exits, which
wakes you. Read them, act, and run it again. Notes saved while it wasn't running come out next
time; the notes already there when the server first started count as already handed out (the
list is in `notes/.had`). Two watchers at once never get the same note. It exits with 1 when no note comes
within an hour (`--wait MINUTES`): run it again then too. The server also prints each new note.

Some agents, such as Codex, can't be woken by a printed line or a finished background shell.
They check for notes at the start of each turn:

```bash
python3 viewer/serve.py PROJECT_DIR --unread
```

It starts no server and doesn't wait. It prints the `--watch` line of each note no listener has
handed out yet, hands them out, then lists the ones handed out earlier that you haven't marked read,
and exits; `no new note` when there are none. The automatic values
notes that version 1.1 and older wrote fold into one line for each design, since only the newest
values still count. The agent runs it at the
start of each of its turns while the viewer is open. It ends with `stopped: …` when no viewer
runs for the project.

Given a folder that isn't a project, or none (the current folder), `--unread` looks for the
projects in it where a viewer has run, up to 4 folders down. With one, it takes that project's
notes under a `project PATH:` line. With several it takes none, since another agent may be working
on one of them: it lists each project, how many notes it has unread and the command that takes them.

So the agent doesn't forget to run it in a long chat, it offers to write it into the instruction
file it reads each turn (`AGENTS.md` for Codex and most others, `GEMINI.md` for Gemini CLI):

```bash
python3 viewer/serve.py PROJECT_DIR --remember-in PROJECT_DIR/AGENTS.md
```

It adds a short block with the `--unread` command between two `cad-apprentice viewer notes`
comment lines, or replaces the block if the file has one; the rest of the file stays as it was,
line endings too. The block holds the project's full path, so a copy of the file on another
computer points at a folder that isn't there; run `--remember-in` again there.

Any agent also sees notes in two other places:

- Each OpenSCAD round's log, and `fusion_outputs.py collect` after a Fusion build, ends with the
  notes no agent has had and the `--unread` command that takes them, then the notes handed out but
  not marked read and the `--read` command for them. They list the notes but don't mark them; the
  agent still runs the commands.
- A note no agent takes within 8 s puts a badge at the bottom of the page: "2 notes your agent
  hasn't seen". Clicking it shows a sentence with a Copy button, for the person to send the agent:
  "Use the cad-apprentice-viewer skill: read my notes in the 3D viewer for the project in PATH, and keep
  listening for new ones." The skill tells each agent its own way to keep listening (`--watch`, or
  `--unread` each turn). When an agent takes them, the badge
  says "Your agent has them" and goes. The page reads the count from `/notes-status`.

`--watch`, `--next-note` and `--unread` share one list of handed-out notes (`notes/.had`), so a
listener hands a note out once, whichever it runs. Handed out isn't read: a listener left running
with `&`, or into a file nobody reads, takes a note the agent never sees. So the agent marks each
note read itself once it has acted on it:

```bash
python3 viewer/serve.py PROJECT_DIR --read 2026-12-16_165534 2026-12-16_165602
```

The list is `notes/.read`. Until a note is on it, every round's log and `--unread` list it again,
and once it has waited 10 minutes the page's badge counts it too. A project from before `.read`
starts it from `.had`: what was handed out then counts as read.

## The project viewer: research

The project viewer is the page beside the 3D one: the research of a copied object, or the design of a
part made from scratch. When the project has a `research/` folder, a switch at the top, **3D model |
Project**, opens its research page on the same server, at `/research`: each part is a block with its
photos, the model drawn from each photo's camera, its sketches, its renders and what the sources say.
With a model, **Open in 3D** beside Print goes to the 3D page too. A project with research and no
model yet opens straight on the research, with the 3D model switch greyed. The cad-apprentice-research
skill writes the research and says what the page shows.

Both pages stay loaded in the tab once they have been opened. The first switch to a page loads it, and
after that a switch only shows it, as it was left: the parts, the camera, an open comment, the scroll,
a note half typed. While the project page is shown, the 3D page goes on loading parts the agent
changes, and the 3D mouse doesn't move it. The project page looks for changes when it is shown again.
The address goes with the page shown, so a reload or a copied link opens that page, and Back goes to
the one before. A reload loads the shown page again and drops the other until the next switch.

Every picture on the page opens large in the same 2D viewer, to look at: a photo, a render, a
document's figure, a decal, a sketch the person drew. Its **Comment** button, as on the 3D page,
brings the pens, and the pen on a picture opens it with them. Close, Esc or a click beside the picture
closes it; Discard leaves the pens at once, and Esc asks first when there are marks. After a comment
ends the picture stays open, so a second Esc closes it. A word or a
drawing left there is a research note, filed by part, in `notes/` like any other. On the `--watch`
line its kind says what it is about: `(research, P09, photo S15-01.jpg)` for a note on a picture,
`(research, P09, note 2026-12-18_101500)` on the picture of an earlier note, `(research, decal
roundel.svg)` on a decal, `(research, P04)` for words on a part, `(research, P04, confirm)` for the
Confirm button. The agent answers each in its part's thread, the answer on stdin:

```bash
python3 viewer/serve.py PROJECT_DIR --answer 2026-12-18_101500
```

The answer is `notes/NAME.answer.json` (a second one `NAME.answer-2.json`, never written over), and
the page shows it under the note. Then the agent marks the note read with `--read`, as above.

The notes the person left in the 3D viewer show on the page too, in a block of their own, **From the
3D viewer**, with the agent's answers: a drawing on the model, and what the person did in the
Customizer (values saved into the design, or a fix they asked for). The viewer's own
notes don't: a rebuild, a 3D mouse driver that hangs, the values version 1.1 and older noted on their own.

## The project viewer: design

A part made from scratch has a `design/` folder and a design page, at `/design`
(`tools/design_page.py`, rule BASIC-2); the switch reads **3D model | Project**, and a project with a
design and no model yet opens straight on it. The page shows the person's pictures and sketches, then
the agent's sketches with their captions, then the person's notes. Each picture opens in the same 2D
viewer; **Sketch** draws on blank or grid paper or over a picture, and a box at the end takes words.
On the `--watch` line a note's kind says what it is on: `(design, photo sketches/01-side.png)`,
`(design, paper blank)`, `(design, note 2026-12-18_101500)` on a sketch the person drew, or `(design)` for words. The agent answers with `--answer NAME`, as above.
The person's notes from the 3D viewer show among their notes, each in its place in time, as on the
research page.

## The 3D mouse

The page talks to the 3Dconnexion driver (3DxWare) through 3Dconnexion's own browser library,
3DconnexionJS 0.8.1. It isn't in the kit: when the driver answers, the page gets it from this
computer's offline copy, or else from jsDelivr, and checks its hash first. More, and how to keep an offline copy:
[Online libraries](#online-libraries).

The page asks the driver every 5 seconds for a minute, then every 30 seconds. Until it answers there
is no dot and no download; someone with no 3D mouse never sees either. Once it answers, the page
gets the library once per page load. If it can't, the dot shows "!", and its tip and note name the
file and say what to do; a reload tries again. The rest of the page works. Tested with 3DxWare
10.8.14 for macOS (its NLServer is 1.5.1). On Linux, 3Dconnexion's newest driver is 3DxWare 1.8.0
from 2014, and nothing says it can talk to a web page, so the 3D mouse likely doesn't work there
(not tested).

The dot shows once the driver answers, even with no 3D mouse plugged in: the library can't tell.
Each state leads with what to do: update the driver, restart the computer, or set up the library.
A driver that is running but takes no connection (its port neither refuses nor answers, as after days
of running) can't be told from no driver by the page: both fail to load. The page asks the viewer's
server, `GET /driver-state`, which tries the driver's port from this computer in a second: a
refused port or an address this computer doesn't have is no driver; a port that takes no
connection shows "driver not responding, restart your computer".
An out-of-date driver opens its note on its own, once per version; the others wait for a click on
the dot. The server keeps what was shown in the project's `notes/.told.json`. Driver versions and
reasons go to the browser's console, not the note.

The library reads the view once, when a move starts, and then sends where it has taken that view,
frame after frame, until the move ends. A 3D mouse that drifts a little, untouched, never ends its
move. So the page takes each view it sends as a step from the one before, not as the whole view: a
fit from the parts list, a key or the cube stays put while the 3D mouse moves, and its moves carry
on from there. (Taken whole, a double-click on a part framed it and then jumped back.)

The page names no construction plane to the library. Given one, the library stops turning in a flat
view that looks straight at it, so with the floor as that plane nothing turned from the top or the bottom.

When the view moves wrong with the 3D mouse, `viewer.nav.log` in the browser's console holds the
last 300 moves the library asked for.

3Dconnexion's credit line is in the kit's README, under
[License and notices](../README.md#license-and-notices).

## Online libraries

The viewer gets two optional libraries from [jsDelivr](https://www.jsdelivr.com/), a public CDN,
the first time it needs each, and checks it against the hash in [pins.js](pins.js).
jsDelivr sees your IP address and browser, as any website does; nothing about your design is sent.
Without them the rest of the viewer works.

| Library | What it does | Loads when |
|---|---|---|
| [occt-import-js](https://github.com/kovacsv/occt-import-js) 0.0.23, 7.6 MB, LGPL 2.1 ([licenses](occt/README.md)) | reads STEP files, with each part's name and color | the viewer opens a STEP file |
| 3DconnexionJS 0.8.1, 44 KB, [3Dconnexion's license](https://cdn.jsdelivr.net/npm/@3dconnexion/3dconnexionjs@0.8.1/LicenseAgreementSDK.txt) | turns the model with a 3D mouse | 3Dconnexion's driver answers on your computer |

### Running offline

Ask your agent:

```
Set up cad-apprentice to work offline.
```

It keeps a copy of each library in the viewer's offline folder; the page looks there first.

To do it by hand, find the offline folder: `~/Library/Application Support/cad-apprentice/viewer/vendor`
on macOS, `~/.local/share/cad-apprentice/viewer/vendor` on Linux,
`%LOCALAPPDATA%\cad-apprentice\viewer\vendor` on Windows. Then:

- Download
  [occt-import-js.wasm](https://cdn.jsdelivr.net/npm/occt-import-js@0.0.23/dist/occt-import-js.wasm)
  into `occt-import-js@0.0.23/dist/` in that folder.
- Download
  [3dconnexion.module.min.js](https://cdn.jsdelivr.net/npm/@3dconnexion/3dconnexionjs@0.8.1/build/3dconnexion.module.min.js)
  into `@3dconnexion/3dconnexionjs@0.8.1/build/` in that folder, only if you have a 3D mouse.

Behind a firewall, download them on a computer that can reach jsDelivr and copy them in. A copy with
the wrong hash is refused:

- `occt-import-js.wasm`, SHA-256:
  `33391fc9d94ea5c869a6718488bf0a9a464222bac9bdc764dfe1690cef281952`
- `3dconnexion.module.min.js`, SHA-384:
  `7ee71851e4ffb1758ccd382f22113a34bc8c217077a3f6d5c9d8307b2f7d8aec10992b0ee4f4070475db9bfed068fcbc`

To go back to jsDelivr, delete the copies.

## Files

| File | What it does |
| --- | --- |
| `serve.py` | The server: page, parts list, part files, notes, the research page and its pictures, `--answer` |
| `customize.py`, `customize.js` | The Customizer: which design, its parameters, the builds and their notes; the panel |
| `save_values.py` | Writes the Customizer's saved values into the design file |
| `measure.js`, `measure-core.js` | The Measure tool: the pointer, panel and marks; its math, with no page (faces, edges, corners, sizes, distances) |
| `test_measure.py` | Browser tests of Measure, run in `viewer/`: `uv run -q --no-project --with playwright==1.61.0 python -m unittest test_measure` |
| `section.js`, `puddle.js`, `section-bar.js` | Section view: the plane, the cut faces and what a note says of them; the plane's shape around the cuts; its bar |
| `test_section.py` | Browser tests of Section view, run in `viewer/`: `uv run -q --no-project --with playwright==1.61.0 python -m unittest test_section` |
| `keys.js`, `words.js` | The keys and their names, Mac or PC; words the page says in more than one place |
| `test_customize.py` | Its tests, with fake workers and a fake Fusion runner: `python3 -m unittest test_customize`. `test_customize_page.py` tests the panel in the browser, run like `test_viewer` |
| `test_serve.py`, `test_serve_more.py` | Its tests, run in `viewer/`: `python3 -m unittest test_serve test_serve_more`. The second file covers every route, refused paths, bad `view.json` files, notes, `told.json`, the offline copies and the command line |
| `testkey.py` | Imported by the viewer's tests: the notes key goes in a temporary home, so a test run never makes or reads yours |
| `test_viewer.py` | Browser tests of everything the person can see or use, run in `viewer/`: `uv run -q --no-project --with playwright==1.61.0 python -m unittest test_viewer`. The first run needs `uv run -q --no-project --with playwright==1.61.0 playwright install chromium`. The browser tests never reach jsDelivr: they answer it from a cache in `viewer/.test-cache/` (git-ignored, about 8 MB, kept between runs; delete it any time), filled once from jsDelivr and hash-checked; with no cache and no network, the tests that need the real files skip and say why |
| `test_view_camera.py`, `test_parts_list.py`, `test_spacemouse.py`, `test_notes.py` | More browser tests, run the same way (`… python -m unittest test_view_camera test_parts_list test_spacemouse test_notes`): the camera, fits, the cube, the mouse and the grid; the parts list and live reloads; the 3D mouse model and its dot; the notes' marks, crop, undo, zoom and save |
| `test_isolate.py` | Browser tests of the parts menu, run the same way (`… python -m unittest test_isolate`): Isolate, Hide, See Through, picked rows and what a reload keeps |
| `test_part_color.py` | Browser tests of a part's color picked in the parts list, run the same way (`… python -m unittest test_part_color`): the pick, the file, a reload, a failed save, STEP files and the Customizer's preview |
| `test_remember.py` | Browser tests of what the page remembers across a reload, run the same way |
| `test_research_page.py`, `test_research_more.py` | Browser tests of the research page, run the same way with `--with pypdf --with pillow` added: in print, and as the server sends it, with its notes, pens and the 2D viewer |
| `test_pages.py` | Browser tests of the switch between the 3D page and the project page, run as `test_research_page` is |
| `index.html` | The page and its styles, but for commenting's |
| `app.js` | Wires the parts together: the poll, the scale bar, the picture, saving a note |
| `view3d.js` | The 3D view, the camera and the mouse controls |
| `move.js` | Moving parts: drag a part that moves to turn or slide it on its joints |
| `parts.js` | The parts tree: loading STLs and STEPs, the list, shown / see-through / hidden, `at` and `turn`, a moving part's pose, the decals |
| `part-color.js` | The color picked from a part's square in the list: the picker, the save and what happens when a save fails |
| `step-worker.js` | Reads a STEP file in the background with occt-import-js: the parts, their names and colors, the edges |
| `menu.js` | The menu a right-click opens on a part, a row or the view |
| `cube.js` | The view cube |
| `annotate.js`, `annotate-css.js` | Commenting, the same for the 3D page and the 2D viewer: the drawing tools and marks, and how they look |
| `post-note.js` | Sends a note to the agent, and the words once it's saved, for every page |
| `research.js` | The research page as the server sends it: the switch to the 3D page, the filters, a pen on each picture, the note boxes |
| `photo2d.js` | The 2D viewer of the research and design pages: a picture or paper to look at, and Comment for the pens |
| `unseen.js` | The notes badge on both pages: notes no agent has taken yet |
| `pages.js` | The switch between the 3D page and the project page: keeps both loaded, one shown |
| `spacemouse.js` | The 3D mouse |
| `three/` | three.js 0.170.0, MIT License, shipped unchanged; its README says how to update it |
| `pins.js` | The two files the page gets from jsDelivr, each with its version and hash, and how it gets them: the offline copy first, then jsDelivr |
| `occt/` | occt-import-js 0.0.23's loader, LGPL-2.1, shipped unchanged; the library itself comes from jsDelivr. Its README says where its source is and how to swap in your own build |
| `make_sample.py` | Builds `sample/`; also writes a small STEP board for the tests |
| `test_data/` | Small projects the browser tests open: `measure/` for Measure, `decals/` for decals; each README says how its files were made |

**The page asks its own questions.** Never the browser's `confirm()`, `alert()` or `prompt()`: a browser
built into an agent app answers them by itself, with Cancel, and the person never sees them. Ask in a
`<dialog>` on the page, as "Discard your marks?" does (`annotate.js`, `askDiscard`). A test in
`test_serve_more.py` fails if any of the three is called.
