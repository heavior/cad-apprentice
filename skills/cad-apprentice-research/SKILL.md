---
name: cad-apprentice-research
description: Research a real object before modelling it with cad-apprentice, official sources first, then the rest, each ranked by trust; pictures, video frames, sizes (from sources, or estimated from things of known size), and a numbered list of parts and features (moving, lit, effects, textures, close-ups). Then traces the shape from the square-on photos into a shape spec (profiles, sections, wing and fin outlines, in mm, checked by overlays on the photos). Writes the technical spec and the shape spec a builder works from, and a research page the person can look at. Reads curved surfaces as lines with how sure each is, and checks the model against each photo from that photo's camera. Use when the person asks to replicate, copy or model a real object, prop, vehicle or building from pictures, or to research one first.
---

# Research an object before modelling it

Find the kit as the cad-apprentice skill's [Find the kit](../cad-apprentice/SKILL.md#find-the-kit)
says. This skill needs no CAD app: only the web, Python 3 with Pillow, `uv` for the tracing and
lines tools (they run with numpy and scipy), for videos `yt-dlp` and `ffmpeg`, and OpenSCAD for
the photo checks (`trace.py match`).

What you write is **the technical spec**: the task a builder starts from. The person may look at
the research page or not; nothing waits for them. Never make up a fact: a size, a color or a part
no source shows is "unknown" or "guess", never a number dressed as a fact.

A copy of a real object runs like a software project (rule DESIGN-30), in three passes:

1. **Research** (§ Steps): the sources, pictures, frames and sizes, the parts and features, on the
   research page.
2. **Make sense** (§ Steps step 8, § Trace the shape, § Read the surface): the object taken apart
   into its parts and small parts, what each does, how it is made and what is mirrored (rule
   DESIGN-31), and every reference photo read for its outlines, sections and lines. Its outcome is
   `shape.md`, the review spec the builder works from, split into tasks.
3. **Build and test** (§ The model beside the photos): `shape.md`'s tasks in order, one at a time,
   each tested as it lands by matching and checking its own photos; when the work and the feedback
   in hand are done, the full test of every photo (rule DESIGN-41).

## The folder

Everything goes in `<project>/research/`:

| File | What |
|---|---|
| `sources.md` | one entry per source, ranked by trust (format below) |
| `spec.md` | what the object is, its parts, features, sizes and gaps (format below) |
| `references/` | the pictures, named `S03-01-side.jpg` (source id, number, view), and video frames as the frame tool names them (`S07-f03-1m24s.jpg`) |
| `shape.md` | the shape spec: traced profiles, sections and outlines, and the detail positions (§ Trace the shape) |
| `trace/` | the tool's settings (`config.json`), the trace (`trace.json`), its tables (`shape.scad`), the edges `curves.py` finds and the overlays of the trace on each photo; the overlays hold the photo, so they are git-ignored like `references/` |
| `lines/` | the lines read off each photo, with their confidence, `lines/S03-01-side.svg` (§ Read the surface) |
| `renders/` | the latest renders of each part from the model, `P01-side.png` (part id, view), written by the builder (§ The model beside the photos); `renders/match/` holds the model drawn from each photo's camera, and `renders/lines/` each photo's lines alone, which the page lays over the photo |
| `cameras.json` | each photo's airframe, camera, pose and checks (§ The model beside the photos) |
| `figures/` and notes | your own pictures (a drawn curve, a marked-up crop) and any research note beside `spec.md` (`tail.md`), shown on the page under Research notes |
| `index.html` | the research page, written by the page tool |

**Pictures and frames are other people's work.** Before you save the first one, add
`research/references/` to the project's `.gitignore` (or put a `.gitignore` holding `*` inside
`references/`). They never go in a commit, a listing or a post. Someone else's model of the same
object is a reference to look at, never a file you load into the build.

## Steps

1. **Pin down the object.** Its name and every other name (other languages and scripts, model
   numbers, nicknames), the maker, the year, how many were made, and which one or which version
   the person means. Ask the person what it's for (a display model, a printable toy, a prop with
   lights) when they haven't said; their answer goes in `spec.md` as `purpose`.
2. **Pass 1: official sources.** The maker's own pages, drawings and documents; an encyclopedia
   article (read it in the object's own language too); a museum's page; for a film prop, frames
   from the film or its official clips, and the maker's own videos. Search in every name from
   step 1, for pictures and for videos separately.
3. **Pass 2: everything else.** Owners' and visitors' photos, show and museum photos, forum
   threads, news and trade press, videos, other people's replicas and models. Keep going until
   each part has pictures from at least two sides, or the searches stop turning up new pictures.
   A site that refuses automated reading stays unread: list it in the gaps, never work around it.
   **Search videos too, not only photos:** walk-arounds, show and museum footage, test runs or
   flights, news reports, reviews. They show angles photos miss, often the only ones of a cockpit,
   an inside, the back or a moving part in motion.
4. **Record every source** in `sources.md` as you read it, with its pass, kind and trust (the
   scale is below), the link, the date read and what it gives. A source that only repeats another
   adds nothing: skip it. The same picture often turns up in several places: keep one copy, under
   the source closest to whoever took it. An official page read from a web archive keeps its trust;
   its `gives` line names the capture date.
5. **Save pictures** into `references/`. Download the image file itself, open it to check it is a
   real picture (Pillow opens it, it isn't a thumbnail under 300 px), and look at it. Note its view
   (front, side, top, three-quarter, close-up) and whether it is square-on from far away: only those
   are good for measuring ratios. Some image hosts refuse a browser's User-Agent from a script and
   want a plain client name instead; try that before giving up on a picture. As you save each photo,
   write its airframe (§ Trace the shape, step 0), its camera by eye and its pose into
   `research/cameras.json` (§ The model beside the photos).
6. **Videos:** for every part with fewer than two sides in pictures, or no close-up, look for a
   video that shows it, and pull frames at the times it is on screen. Run the frame tool on the link. It keeps still frames and captions and deletes the
   video:

   ```
   python3 <kit>/tools/research_frames.py <video link> --out <project>/research/references --id S07 [--at 0:12,1:30] [--scenes 0.35] [--max 40]
   ```

   It picks frames at scene changes, plus any times you give (read the captions file and the
   scene frames first, then run it again with `--at` on the moments that show the part you need), and prints one line per frame for
   `sources.md`. Look at the frames, keep the useful ones, delete the rest. One video is one
   source entry: its `files` list holds the frames you kept, and `time` the time of the first.
   Run the tool rather than checking for `yt-dlp` yourself: it also finds it through `uvx`, and
   when neither works it says so. Ask the person before installing anything.
7. **Sizes.** A size a source states beats any estimate. With none, estimate from something of
   known size in the same picture: a person (about 1.7 m tall), a hand, a door, a car's wheel, a
   curb, a ladder's rungs. Measure in pixels on a square-on picture, say which object and which
   picture, and check it a second way when you can. An estimate's trust is never better than 4.
   With one source for the sizes, check its ratios on a square-on picture (span to length, height to
   length) and write the result in that size's `how`.
8. **Parts and features.** Break the object into parts: one per piece that looks different,
   moves or has its own color. Make sense of each before any tracing (rule DESIGN-31): its entry
   says what it does on the object (`does:`) and how it is made, joined and held (`made:`).
   Then number the features, each with its kind (below) and a level:
   1 the overall shape, 2 the large features, 3 small detail. Give every part a close-up where
   one exists. **Every part that moves on the real object moves in the model,** set by its own
   parameter (an angle for a hinge, a distance for a slide): doors, lids, a canopy, control
   surfaces, landing gear and its doors, wheels that steer. Its `moving` feature says what moves,
   the hinge axis and where it sits, the direction, the range (from a source, else "unknown"), a
   proposed parameter name (`canopy_angle`), and pictures of it in two or more positions where
   they exist. Look for those in videos: they show the motion. The `moving` feature also gives the
   order things move in, from the videos, as "the door opens, then the gear comes down". The builder
   declares from it the states the real object never takes (rule SCAD-34).
   A lit part says the light's color and whether it blinks. A `marking` is decorative or
   informative (paint, a sticker, a number, a stripe, a logo, a warning or service text, a flat
   screen or an instrument's face) and becomes a decal in the build (rule DESIGN-38). A seam, a
   panel line or a rivet is not a marking: it belongs to how its part is made. Markings are part of
   making sense, before any model: find each one on the photos, then give its feature `image` (its
   SVG file in `decals/`, drawn now from the most square-on photo, text as paths), `colors`,
   `size_mm` (width and height), `station` (where along the object), `side` and `photos`. Only its
   place in `decals.json` waits for the model's skin.
9. **Check the angles, then the gaps.** For each part, list the views you have (front, side,
   top, back, three-quarter, close-up, inside). A part short of two sides or a close-up sends you
   back to step 3 or 6 once more. Then list what no source shows: a hidden side, an inside, a size with no source and
   nothing to estimate it from. The builder guesses those, and the spec says so.
10. **Write `spec.md`,** then the page:

    ```
    python3 <kit>/tools/research_page.py <project>/research
    ```

    It checks the two files (ids, references, files that exist) and writes `index.html`. Fix what
    it reports. **Every picture on the page names its source,** and a click opens it large with
    that source and a link to the page it came from. So every picture belongs to a source: it is
    in that source's `files`, or its name starts with the source's id. The tool reports a picture
    that comes from no source. Offer the page in the app's preview pane, as the cad-apprentice-viewer skill opens
    the viewer, and go on without waiting.
11. **Make sense of it and trace it** (§ Trace the shape and § Read the surface below). The
    research isn't done until the shape spec is: the builder starts from it, not from the photos.
12. **Tell the person** in a few lines: how many sources and pictures, the overall sizes and how
    sure they are, the biggest gaps, and the trace overlays (side and top, and the front where you
    traced it by hand).

## Trace the shape

The stage between research and modelling (rule DESIGN-32). Its output is `shape.md`: what a
builder needs to make the final model on the first try, smooth and accurate (rule DESIGN-36). A
builder never reads a body size off a photo by eye.

0. **Tag each picture by airframe** (the exact object the person wants). Sizes come only from that
   one; photos of another variant or a mockup show topology only.
1. **Pick the tracing pictures:** the most square-on side, top (or bottom) and front pictures,
   the least perspective, longest lens. For each, a known size to scale it (the length, the span, a
   wheel), and its pixels at both ends. Anchor on centreline features, not a near wing tip that
   perspective magnifies, estimate the camera's distance, and measure at least two features in
   both views: they must agree before tracing.
2. **Trace with the kit's tool**, `tools/trace.py`, run as `uv run --with numpy --with pillow --with
   scipy python3 <kit>/tools/trace.py COMMAND research/`. Write `trace/config.json` first (the
   header of the tool says every field): the two photos, each one's nose and tail pixels and ground
   or centre line, the real length, the mask colour, what to clear or bridge, and the wings and fins
   to trace. Then `trace` (masks and `trace/trace.json`: look at the masks), `tables`
   (`trace/shape.scad`, the tables a model includes) and `check` (the tables laid back over each
   photo). Overlays are git-ignored. The tool traces the side and the plan; trace the front by hand.
   By hand, the same steps: mask the object's pixels (by colour, or by hand-marked points where the
   background fights the mask), and clear what isn't the object (a stand, a person, a ladder). Per
   column of the side view: the top and bottom lines; per column of the plan: the half width; the
   same for the front. Bridge what's not the body's skin (an antenna, a wheel, an open door) with a
   straight line, and say so in the table. Scale to mm.
3. **Turn the outlines into sections.** At stations every few percent of the length (closer where
   the shape changes fast): top, bottom, half width, the height of the widest line, and how round or
   flat the section is (a superellipse exponent, or the front photo's outline at that station). Where
   a body splits (an intake, a pod, a nacelle), trace each piece as its own section, not one fat
   section around both.
4. **Lifting surfaces and canopies:** wing, fin, tailplane and blade outlines as leading and
   trailing edge per station, the thickness and airfoil kind (symmetric, cambered, about how
   thick), the tip's shape. A canopy or a window gets its own top line and width.
5. **Details:** each detail named in the spec (a panel, an intake lip, a hatch, a gauge) gets its
   position and size measured on its close-up, against a known size, with the picture's name. What
   no picture shows is "guess".
6. **Check the trace:** draw the traced outlines back over each photo, and look at every overlay
   yourself. A line off the photo's edge is fixed in the script, never by hand in the table.
   Note where the photos disagree with each other (perspective, a bank, a lens) and which one won;
   a disagreement left open blocks modelling that region. Check the sections in a front or rear
   view too. The trace ends at the last measured station and holds nothing past it.
   Traced points are noisy (rule DESIGN-32): fit each edge and section the shape the part really
   has: a straight line where it is straight (`tables.straighten` in `trace/config.json` straightens a wing or fin outline), otherwise a
   smooth spline through the points. A true circular or elliptic arc is rare: use one only where
   the part is made round (a hole, a dome, a turned or rolled part) and the photo bears it out.
   Keep a wobble, a kink or a step only where a photo clearly shows it, and give
   the fit's largest miss in `shape.md`. Then ask of each traced edge whether it makes sense on the real
   object. An outline has a notch only where the background shows through it: a shadow line
   inside the body is not an edge, however the mask took it. Look at a notch in the photo itself:
   can you see sky, ground or hangar through it? One aircraft's rear outline had two notches
   up beside the belly that followed shadows; they were wrong.
7. **Write `shape.md`:** the tables (or a pointer to `trace/shape.scad` and the config that made
   it), the scale of each picture, what was bridged or guessed, the overlays' file names, the lines
   of each curved region (§ Read the surface) and the close-ups. It is the review spec: every detail
   the builder needs, so the builder never goes back to the photos to guess. End it with **the
   tasks**, a part or a region each, in build order, each naming its part ids and the photos that
   will test it. Offer the overlays to the person with the research page; nothing waits for them,
   but the builder shows them again with the first build.

## Read the surface

A curved region (a fairing, a canopy, a nose, a blended wing root) is read off the photos as lines
before it is modelled (rule DESIGN-33): its outlines, creases, blends and turns, its panel and paint
lines. Each line is an edge of a named part, and none is certain. Every picture in `references/`
gets its lines, not only the curved regions' or the outside views': close-ups, the inside, drawings
and renders of the real object, and pictures with no camera yet, each with every edge it shows (an
underside's panels and doors as much as its outline). Make sense isn't done until
`curves.py check research/` passes: every picture traced, each of its long edges traced or skipped
with why; the research page shows each picture's counts. Run
`uv run --with numpy --with pillow --with scipy python3 <kit>/tools/curves.py COMMAND research/ PHOTO`
(PHOTO is the photo's file name in `references/`; the header of the tool says every field):

1. **Find the edges:** `edges research/ PHOTO [--crop X0 Y0 X1 Y1] [--mirror]`. It finds the
   photo's edges, soft ones too, joins them into numbered chains and writes
   `trace/edges_<photo>.png` and numbered close-ups. Look at every close-up. `--mirror`, for a
   photo square-on to the mirror plane, finds the axis and how much of each chain has a twin.
2. **Write the lines** in `research/lines/<photo>.svg`, one `<path>` each: its part, its name on
   the part, its kind (outline, crease, blend, inflection, panel, paint, highlight, shadow), its
   side and twin, the chains it comes from, and its confidence, 0 to 1, with why. Name the line
   from what the part is, not from the chain: a chain that crosses two parts is split, and two
   chains of one edge are joined. An edge no one way along can fit (one that turns back, a ring) is
   still one line, in pieces: `data-chains="16@X0,Y0,X1,Y1 | 16@X0,Y0,X1,Y1"`, a `data-along` for
   each piece; fit joins them end to end. Lines fit names as pieces of one edge ("flap edge —
   inner", "piece 2") are joined into one: `join research/ PHOTO L04 L05`. Fit also asks about lines
   whose ends meet and run on, and lines drawn on another: one edge is joined under one name
   (`--name`), a copy is dropped, and two edges that meet at a corner stay two. One edge keeps its part, name and side in every picture that
   shows it: fit colours a line by them, so the same edge reads as one from every angle. Each side of a mirrored part gets its own lines from its own
   edges; a side the photo hides gets a mirrored line, with a guess's confidence. Each line is
   read, not copied off the chains: its own name (not "piece 2" of another), what it most likely
   is (the doubt goes in its confidence), and a confidence weighed on its own. fit and check ask
   about lines that share a name, hedge it, or nearly all carry one confidence: fix them, or say
   why they stand in `data-looked` on the `<svg>`, which the person reads on the page.
3. **Fit them:** `fit research/ PHOTO`. It fits each line (rule DESIGN-32's straight line or spline,
   an ellipse only for a part made round), writes how much of it the photo shows and its largest
   miss, and draws `trace/lines_<photo>.png` and `renders/lines/<photo>.png`. Look at the picture
   and ask of each line whether it makes sense on the real object (rule DESIGN-31). A line on a
   shadow, a reflection or another part's seam is false: `mark research/ PHOTO L07 --false "the
   shadow of the canopy frame"`. It stays in the file, grey, so no one draws it again. fit also
   counts the photo's long edges: each is traced (a line on it, a false one too) or left, and it
   names the ones left. Trace each one that is the object's, an edge inside it as much as its
   outline; skip only what isn't the object (the background, a person, the ground), in a
   `<g data-skip="12 14" data-why="the hangar wall behind"/>`, never an edge of the object to save
   the work: the person sees how many each picture skipped. Fit again until none is left.
4. **Check every picture:** `check research/` (no PHOTO) prints each picture's state and exits 1
   while one is left; make sense ends only when it passes.
5. **Show the person** the lines with the research page before the region is modelled; nothing
   waits for them, but what they say is a note like any other.
6. **The builder challenges them.** Weigh each line by its confidence. When the region's model is
   matched to the other photos, at their angles: a line that holds is `--held OTHER_PHOTO`, one
   that doesn't is moved, lowered (`--confidence 0.4 "missed the side photo by 6 px"`) or marked
   false, never forced into the model.

## When the builder asks for more

The spec is not the last word. While modelling, the builder (you later, or another agent) hits
things the spec doesn't settle: a part seen from one side only, a hinge nobody shows, a size with
nothing to estimate it from, the layout of an instrument panel. Ask for a research round on those
items instead of guessing: name each item (its part or feature id), what's missing (a view, a
size, how it moves) and why the build needs it. When the research ran as another agent, send it
the list; when it's the same session, run steps 3, 6 and 9 for just those items. Either way the
answers go into `spec.md` and its pictures into `references/`, rerun the page tool, and the gaps
list shrinks. A guess is still fine when a round finds nothing: the spec says so.

**Keep the research up with the model** (rule DESIGN-42). Whenever the build finds a new detail
or gets new feedback (a close-up that settles a shape, a size read off another photo, a person's
note, a part seen for the first time), go back and record it in the research: the part's entry
in `spec.md`, the photo or a close-up of it in `references/` and the part's `closeup`, its source,
then rebuild the page. Every detail, however small: the research is what each later render is
checked against, and a new photo or close-up gets its camera and match like the others.

**A picture you add by hand** (a curve you drew, a crop you marked up) goes in
`research/figures/` as a PNG, JPEG, WebP or GIF, and a research note beside `spec.md` names it,
`![the curves across the body](figures/curves.png)`; one no note names is shown under Research
notes on its own. Every picture on the page opens full size when clicked, whoever put it there;
the page tool reports a picture it can't show (one from the web, an SVG, one missing), so fix
those.

## The model beside the photos

Once the building starts, the research page is where the person confirms the model part by part:
each part shows its reference photos and, beside them, the latest renders of that part, stamped
with the time they were made. The person asked for it: "together with each part reference photos,
we need a column with latest render (timestamped) of the same part. this way user can go through
the researched spec and confirm one by one" (2026-12-17).

- **After each change to a part,** render that part again into `research/renders/`, named by its
  part id and view (`P01-side.png`, `P01-3q.png`), with the camera of its main reference photo where
  you can (OpenSCAD: `scad_pictures.py <f>.scad research/renders --camera ... --name P01-side -D
  '$part_only="wing"'`, the part in place), and rerun the page tool. The page takes the time from
  the file and shows the newest render first; a render whose name starts with no part id is reported.
- **When the person confirms a part,** add `confirmed: <date>` to its entry in `spec.md`. The page
  shows it, and says "the model has changed since" when a render is newer.

Build `shape.md`'s tasks in order. A part task is tested with `--part` and its id; a region task,
with `--part` for each part id it names.

Every photo of the object gets a render of the model from the same camera, of the same thing, in
the same configuration, and you check the two side by side, one photo at a time, and fix every
inconsistency (rule DESIGN-40). Until there is a model, steps 1 and 2 only.

1. **What the photo shows and from where,** as you save it, in `research/cameras.json`. Its
   `airframe`: which of `spec.md`'s `## Airframes` it shows, from your tags (§ Trace the shape, step
   0); a photo of another airframe is filed and not checked, and its line says why. Its camera by
   eye: from outside, `by_eye` with `az`, `el` and `roll`; taken inside the object (a cockpit, a
   cabin, looking down over a sill), `"inside": true` and `by_eye` with `eye` and `look` in mm in
   the model's frame. A lens that bends straight lines (a helmet or action camera): `"lens_kind":
   "wide"`. A close-up cut from a bigger photo: `"crop": true`. A photo with nothing of the model in
   it (a test rig, a hangar, the real object's inside structure): `"method": "none"` and `why`. A
   drawing: `"method": "drawing"` and its `view`, with the scale from its scale bar or a size it
   states.
2. **Its configuration:** `pose`, each moving part's parameter as the photo shows it (`{"canopy_angle":
   40, "gear_nose_angle": 90}`), and `pose_from`, a few words on what in the photo shows it. Leave
   out what the photo doesn't show.
3. **Fit the camera:** `tools/trace.py fit research/ --project .`. It needs the object's colour in
   `trace/config.json`'s `mask` (and a photo's own entry when a box must be cleared, such as a tow
   bar). A photo taken inside, or with no clean outline, needs `points` first: 6 or more (8 for a
   close-up cut from a bigger photo) things you can name in the photo and in the model, their pixel
   read off `trace.py grid research/ PHOTO` (it writes `trace/grid_<photo>.png`), their mm from the
   posed model (the part's placement in the design, or the posed STL), never from a size read off
   the same photo, 2 or more off the plane the rest share. Look at `trace/fit_<photo>.png`; a camera
   left `by_eye` gets a better start or more points.
4. **Render the match:** `tools/trace.py match research/ --project .`. It draws each stale photo's
   render from its camera in its pose, into `research/renders/match/`, and for you
   `trace/pair_<photo>.png`, the photo and the render side by side, and `trace/over_<photo>.png`,
   one laid over the other. **While a part is built or fixed,** run it with `--part P09`: only that
   part's photos, the feature's test (rule DESIGN-41). A render that didn't change keeps its check.
   One that changed starts a new check and keeps the picture the last one was made on as
   `renders/match/<photo>.before.png`: look at the two and the photo, and say whether it got
   better, worse or only different. A worse one is fixed like any difference.
5. **Check, one photo at a time.** Open `trace/pair_<photo>.png` (the overlay, or `trace.py match
   research/ --crop PHOTO X0 Y0 X1 Y1` for a close-up, when a detail is small) and compare: the
   outline, the proportions, each modelled part's place and size, the moving parts' positions, the
   colours by name, the markings. Record each difference: `trace.py verdict research/ PHOTO
   --difference "the canopy frame is twice as thick as in the photo"`; add `--part P02` when it is
   in one part, so it holds back only that part. None: `--passed`. Each part the pair shows also
   gets the look of rule DESIGN-31: would it make sense as a piece of the real object? Say how sure
   the check is, with the record or on its own: `--confidence 0.6 "a small photo, the fin half
   hidden"`; the page shows it under the pair.
6. **Settle what isn't an inconsistency,** with no question. Ask of each difference whether it is in
   the object the model builds, or only in this photo or this preview. Some examples: shades and
   light (a preview has flat colours), a wide lens's bending near the edges, people, stands, tow
   bars, ground equipment and props, wear, dirt, seams and rivets the model leaves out, detail under
   4 px in the pair, colours and markings on the same airframe in other paint, and what `spec.md`'s
   `## Left out` lists once the person has answered on it: propose that list to them before your
   first check, and until they answer, record what it would cover as `--open N "waits on your answer
   about ## Left out"`. Settle with `--settled 2 "a person in the seat"`, or record and settle it in
   one go with `--settled new "a person in the seat"`.
7. **Fix every inconsistency,** in the model, or in the camera or the pose if they are what's wrong;
   match again (the new check carries the difference over with its number), check again, and record
   what fixed it: `--fixed 1 model "frame from 40 to 20 mm"`. Fixing or settling the last one
   doesn't pass the photo: look at the pair again, then `--passed`. Mark fixed only what your change
   touched: the tool checks that the picture changed, not where. If it is still there after the
   redraw, record the try all the same (`--fixed 1 model "what you tried"`), then `--difference "…"
   --again 1`; one that comes back later is recorded the same way, and `--again` finds its number in
   the photo's checks since it last passed. Ask the person instead (`--open 1 "why"`) when the
   sources disagree, the photo is unclear, the fix would change a size or a colour a trusted source
   or `decisions.md` gives, the same one comes back after two fixes (the tool then refuses a third),
   or a part still has one after three rounds. Their answer is a decision (`--fixed 1 decision "…"`
   and a line in `decisions.md`).
8. **A part is done** when every photo of it (its `refs` and `closeup`, and its features' `refs`)
   has passed on the current model (a photo of another airframe doesn't count): `trace.py verdict
   research/ --part P09` says so, or what is left; `trace.py verdict research/ PHOTO` alone shows
   one photo's check and each difference. After a change to a part, match and check its photos
   before you say it's done.
9. **The full test.** When the work and the feedback in hand are all done, before you call the
   model ready, run `match` with no `--part`: every stale photo is drawn again and checked, the
   changed ones against their `.before.png`. Any old difference that is back is fixed first.
10. **Watch the cost.** Read a pair only when its check is old or missing. Before a pass (all the
   pairs one change made stale) would read more than 120 pictures, tell the person and ask.
11. **Rebuild the page.** Each photo stands as the photo, the photo with its lines when it has
   them, and its render with the time it was drawn; under them its pose and its check, how sure
   it is and what differs, so the person can see what you checked and confirm the part, at any
   time.

## The person's notes

The person can write on the research page in the viewer (its Research side): a note on a photo, a
render or a sketch, words for a part, or Confirm. Each is a research note in `notes/`, filed by its
part id, and you hear it through the cad-apprentice-viewer skill's `--watch` like any note: `note
notes/NAME.json (research, P09, photo S15-01.jpg): …`. Act on it, then answer it in the part's
thread, the answer on stdin: `python3 <kit>/viewer/serve.py PROJECT_DIR --answer NAME`. The page
shows it under the note. Then tell the person in a line in chat. A Confirm note, `(research, P04,
confirm)`, means writing `confirmed: <date>` in that part's entry in `spec.md`. A note that decides
something (a size, a colour, a part confirmed) also goes into `decisions.md` (rule BASIC-9); one
that only points at a mistake doesn't. A difference you can't fix and the person settles is a
decision too.

**A design from nothing** has no photos to research: write `research/spec.md` from the person's
description, with `object`, `purpose` and `## Parts`, no `refs`, and a `sources.md` with its
heading only. Their sketches on the research page are notes on those parts.

## Trust and kinds

Trust: 1 is highest.

| Trust | Source |
|---|---|
| 1 | the maker: drawings, specifications, official photos; for a film prop, the film itself |
| 2 | an encyclopedia article that cites a source for the fact, a museum's own page or plaque |
| 3 | news or trade press with its own photos, a well-known book, an encyclopedia fact with no citation |
| 4 | owners', visitors' and forum photos; anything estimated |
| 5 | other people's replicas and models; claims with no source |

Kinds of source: `official`, `encyclopedia`, `museum`, `film-frame`, `video-frame`, `photo`,
`forum`, `news`, `drawing`, `replica`.

Kinds of feature: `shape`, `moving`, `lit`, `effect`, `texture`, `color`, `marking`.

## The formats

Both files hold entries like the ones below: a line `- id: …`, then `key: value` lines indented
two spaces. Lists are `[a, b]`. The page tool reads only these entries and the `key: value` lines
at the top of `spec.md`; other text is for people.

`sources.md`:

```
# Sources: <object>

- id: S01
  pass: 1
  kind: official
  trust: 1
  title: What the page is
  link: https://...
  read: 2026-12-17
  gives: three-view drawing, wingspan and length
  files: [references/S01-01-top.jpg]
```

A video frame's entry adds `time: 1:24`, and its link points at that time.

`spec.md`:

```
# Spec: <object>

object: name used in the build
also_called: other names
purpose: what the person wants it for
units: mm
axes: x forward, y left, z up; origin at ... (your proposal when no source gives one)

## Parts

- id: P01
  name: fuselage
  color: white with a blue stripe
  does: carries the wing, the tail and the cockpit
  made: a moulded shell in two halves, bonded along the top; the wing bolts through it
  refs: [references/S01-01-top.jpg]
  closeup: [references/S04-02-nose.jpg]

## Features

- id: F01
  part: P01
  name: nose cone
  kind: shape
  level: 1
  refs: [references/S04-02-nose.jpg]
  says: pointed, about a fifth of the fuselage

## Sizes

- id: Z01
  what: wingspan
  value: 7.9 m
  mm: 7900
  from: S01
  trust: 1
  how: stated on the maker's page

## Gaps

- the cockpit inside: no picture
```

A part may also have `confirmed: 2026-12-17`, the day the person said its renders match the
photos (§ The model beside the photos). `mm` is for lengths only; an angle or a weight has `value` alone. A size estimated from a known
object has `from: estimate` and says in `how` which object, which
picture and what it measured.

Once the model exists, a part also has `model: [Airframe / Wing left, Airframe / Wing right]`, the
model's parts that make it, as `view.json`'s groups name them, joined with ` / `; a part with none
counts any change to the model. A `moving` feature may also have `slider: [canopy_angle]`, the
parameter that moves it, and `range: 0-45°` (from a source, else left out).

When the research shows more than one airframe or look of the object, `spec.md` lists them, and its
header names the one the model builds (`builds:` is for people: no tool reads it; the tools go by
`differs:`, below). `## Left out` lists what the model leaves out on purpose,
proposed to the person (§ The model beside the photos):

```
builds: A1

## Airframes

- **A1 N123AB, red 2016-17.**
- **A2 N123AB, primer 2015.** differs: paint
- **A3 The first mock-up.** differs: mock wing, gear and cockpit; black paint

## Left out

- the antenna
```

`differs: paint` is the one value the tools read: those photos are checked but for colours and
markings. Any other `differs:` makes another airframe, whose photos aren't checked. A research with
no `## Airframes` has one, the build, and its photos need no `airframe`.

`cameras.json`, one entry per picture, by file name:

```json
{
  "S02-04-side.jpg": {"airframe": "A1", "by_eye": {"az": 90, "el": 3, "roll": 0},
                      "pose": {"canopy_angle": 0}, "pose_from": "canopy shut"},
  "S15-01-cockpit.jpg": {"airframe": "A1", "inside": true,
                         "by_eye": {"eye": [0, 2400, 1350], "look": [0, 1500, 1100], "roll": 0},
                         "points": [{"name": "stick top", "px": [812, 640], "mm": [0, 1720, 980]}],
                         "pose": {"canopy_angle": 40}, "pose_from": "canopy open"}
}
```

`az` turns the camera round the object, 0 in front and 90 on its left side; `el` is its height and
`roll` the picture's turn, in degrees; `eye` and `look` are in mm in the model's frame. From
outside, `by_eye` may also give `distance`, the camera's distance from the model's middle in mm,
which `match` uses while there is no fit. A fit's `lens` is the picture's vertical angle of view
in degrees; outside 2 to 120 it is no real camera's, and the photo stays `by_eye`. You write
`airframe`, `by_eye`, `inside`, `points`, `pose`, `pose_from`, `lens_kind`, `crop`, `view`, `why`
and, for a drawing or a photo with nothing of the model, `method`. `trace.py fit` writes `fit` and
`method`, `match` writes `match`, and `verdict` writes `check`, with the earlier checks in `past`.

`trace/config.json` for the fit: `mask` is the object's colour in every photo, and `photos` gives a
photo its own (`trace.py`'s header says the fields). `hue` is 0 to 255, and a first number above
the second wraps round red (`[236, 16]`); `min_sat` and `min_val` (0 to 255) drop grey and dark
pixels; `min_blob` drops specks under that many pixels; or `"png"` names a black and white mask
drawn by hand where colour fails:

```json
{"mask": {"hue": [236, 16], "min_sat": 70, "min_val": 18},
 "photos": {"S02-04-side.jpg": {"mask": {"hue": [230, 20], "min_sat": 50, "min_val": 18},
                                "clear": [[440, 305, 640, 427]]}}}
```
