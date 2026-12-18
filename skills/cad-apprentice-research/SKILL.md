---
name: cad-apprentice-research
description: Research a real object before modelling it with cad-apprentice, official sources first, then the rest, each ranked by trust; pictures, video frames, sizes (from sources, or estimated from things of known size), and a numbered list of parts and features (moving, lit, effects, textures, close-ups). Then traces the shape from the square-on photos into a shape spec (profiles, sections, wing and fin outlines, in mm, checked by overlays on the photos). Writes the technical spec and the shape spec a builder works from, and a research page the person can look at. Use when the person asks to replicate, copy or model a real object, prop, vehicle or building from pictures, or to research one first. The replicate skill runs it first.
---

# Research an object before modelling it

Find the kit as the cad-apprentice skill's [Find the kit](../cad-apprentice/SKILL.md#find-the-kit)
says. This skill needs no CAD app: only the web, Python 3 with Pillow, and for videos `yt-dlp`
and `ffmpeg`.

What you write is **the technical spec**: the task a builder starts from. The person may look at
the research page or not; nothing waits for them. Never make up a fact: a size, a color or a part
no source shows is "unknown" or "guess", never a number dressed as a fact.

## The folder

Everything goes in `<project>/research/`:

| File | What |
|---|---|
| `sources.md` | one entry per source, ranked by trust (format below) |
| `spec.md` | what the object is, its parts, features, sizes and gaps (format below) |
| `references/` | the pictures, named `S03-01-side.jpg` (source id, number, view), and video frames as the frame tool names them (`S07-f03-1m24s.jpg`) |
| `shape.md` | the shape spec: traced profiles, sections and outlines, and the detail positions (§ Trace the shape) |
| `trace/` | the tracing script, its tables (`trace.json`) and the overlays of the trace on each photo; the overlays hold the photo, so they are git-ignored like `references/` |
| `renders/` | the latest renders of each part from the model, `P01-side.png` (part id, view), written by the builder (§ The model beside the photos) |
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
5. **Save pictures** into `references/`. Download the image file itself, open it to check it is
   a real picture (Pillow opens it, it isn't a thumbnail under 300 px), and look at it. Note its
   view (front, side, top, three-quarter, close-up) and whether it is square-on from far away:
   only those are good for measuring ratios. Some image hosts refuse a browser's User-Agent from a
   script and want a plain client name instead; try that before giving up on a picture.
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
   moves or has its own color. Then number the features, each with its kind (below) and a level:
   1 the overall shape, 2 the large features, 3 small detail. Give every part a close-up where
   one exists. **Every part that moves on the real object moves in the model,** set by its own
   parameter (an angle for a hinge, a distance for a slide): doors, lids, a canopy, control
   surfaces, landing gear and its doors, wheels that steer. Its `moving` feature says what moves,
   the hinge axis and where it sits, the direction, the range (from a source, else "unknown"), a
   proposed parameter name (`canopy_angle`), and pictures of it in two or more positions where
   they exist. Look for those in videos: they show the motion. The `moving` feature also gives the
   order things move in, from the videos, as "the door opens, then the gear comes down". The builder
   declares from it the states the real object never takes (rule SCAD-34).
   A lit part says the light's color and whether it blinks. A `marking` (paint, a sticker, a
   number, a stripe, a logo) becomes a decal in the build (rule DESIGN-35), so its feature also
   gives `image` (the SVG file in `decals/`, or what to draw it from), `colors`, `size_mm` (width
   and height), `station` (where along the object), `side` and `photos`.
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
11. **Trace the shape** (§ Trace the shape below). The research isn't done until the shape spec
    is: the builder starts from it, not from the photos.
12. **Tell the person** in a few lines: how many sources and pictures, the overall sizes and how
    sure they are, the biggest gaps, and the trace overlays (side, top, front).

## Trace the shape

The stage between research and modelling (rule DESIGN-30). Its output is `shape.md`: what a
builder needs to make the final model on the first try, smooth and accurate (rule DESIGN-33). A
builder never reads a body size off a photo by eye.

0. **Tag each picture by airframe** (the exact object the person wants). Sizes come only from that
   one; photos of another variant or a mockup show topology only.
1. **Pick the tracing pictures:** the most square-on side, top (or bottom) and front pictures,
   the least perspective, longest lens. For each, a known size to scale it (the length, the span, a
   wheel), and its pixels at both ends. Anchor on centreline features, not a near wing tip that
   perspective magnifies, estimate the camera's distance, and measure at least two features in
   both views: they must agree before tracing.
2. **Trace with the kit's tool**, `tools/trace.py`, run as
   `uv run --with numpy --with pillow --with scipy python3 <kit>/tools/trace.py COMMAND research/`.
   Write `trace/config.json` first (the header of the tool says every field): the two photos, each
   one's nose and tail pixels and ground or centre line, the real length, the mask colour, what to
   clear or bridge, and the wings and fins to trace. Then `trace` (masks and `trace/trace.json`: look
   at the masks), `tables` (`trace/shape.scad`, the tables a model includes) and `check` (the tables
   laid back over each photo). Overlays are git-ignored. By hand, the same steps: mask the object's pixels (by colour, or by hand-marked
   points where the background fights the mask), and clear what isn't the object (a stand, a
   person, a ladder). Per column of the side view: the top and bottom lines; per column of the
   plan: the half width; the same for the front. Bridge what's not the body's skin (an antenna, a
   wheel, an open door) with a straight line, and say so in the table. Scale to mm.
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
7. **Write `shape.md`:** the tables (or a pointer to `trace/shape.scad` and the config that made
   it), the scale of each picture, what was bridged or guessed, and the overlays' file names.
   Offer the overlays to the person with the research page; nothing waits for them, but the
   builder shows them again with the first build.

## When the builder asks for more

The spec is not the last word. While modelling, the builder (you later, or another agent) hits
things the spec doesn't settle: a part seen from one side only, a hinge nobody shows, a size with
nothing to estimate it from, the layout of an instrument panel. Ask for a research round on those
items instead of guessing: name each item (its part or feature id), what's missing (a view, a
size, how it moves) and why the build needs it. When the research ran as another agent, send it
the list; when it's the same session, run steps 3, 6 and 9 for just those items. Either way the
answers go into `spec.md` and its pictures into `references/`, rerun the page tool, and the gaps
list shrinks. A guess is still fine when a round finds nothing: the spec says so.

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
