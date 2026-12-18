---
name: cad-apprentice-pictures
description: Take gallery pictures of a finished cad-apprentice design in Autodesk Fusion (Fusion 360) or OpenSCAD. It takes views of the whole model plus close-ups of its details, cropped tight, for a README, a model listing or a post. The saved design is never changed. Use when the person asks for good pictures, renders, a gallery, close-ups or a picture of the design's settings. The quick pictures that come with every run need no skill.
---

# Take gallery pictures

Find the kit as the cad-apprentice skill's [Find the kit](../cad-apprentice/SKILL.md#find-the-kit)
says. If it isn't set up yet, use the cad-apprentice-setup skill first.

## Steps

1. **Agree on the shots.** If the person didn't say which, offer a short list (see What to show).
   Use the names the design uses for its parts.
2. **The design must be saved and open in Fusion.** The pictures are taken of its last saved
   version.
3. **Take them with [gallery_shots.py](../../fusion/tools/gallery_shots.py)** through the runner
   add-in: a request with `doc` (the saved design's tab), `out`, and a list of shots, each an eye
   and a target point in mm. How to send a request is in `fusion/tests/README.md`; the tool's
   options are in `fusion/tools/README.md`. It inserts the design as a linked part into a new tab,
   takes the pictures there and closes that tab unsaved. Check that its result says
   `"source modified": false`.
4. **Crop each picture** with [trim_picture.py](../../fusion/tools/trim_picture.py), ratio `0`, so
   each one keeps its own shape and is cropped tight.
5. **Save them in the project's `pictures/gallery/`,** named for what they show, without the
   `view_` prefix, so `collect` doesn't count them as stale. The suspension bridge demo is the
   example.
6. **Show the person every picture.** Retake the ones they want changed.

## Camera

- **The whole model:** an orthographic camera with `fit`. A perspective fit cuts off the near end.
  Edges off.
- **Close-ups:** perspective, with the eye about 50–150 mm away. Edges on.
- **One part top to bottom** (a tower): shoot a tall picture (`size` [1600, 2400]) and crop it.
- Hiding the origin in the design's own tab marks the tab as changed. That's why the tool works in a
  new tab.

## What to show

- **A few views that explain the idea,** not one of every part.
- **A picture for what's special** about the design, the same thing its description says in words.
  If there's a test print of that detail, show it next to the render.
- **To show a shape inside a part, cut it open in 3D,** never a flat 2D drawing. Cut copies of the
  bodies in a new tab that you close unsaved, never the saved design, and add a few short labels.
- **One idea per picture, big labels, a few words.** No paragraphs of text and no four-panel sheets.
  The explaining goes in the text next to the picture.
- **Plain words on public pictures,** not parameter names, and no trademarks.
- **A render must match the printed model closely.** Retake old renders after the design changes.

## Pictures of the settings

When the design is shared with its settings (a listing's sliders, for example), make pictures that
show what each setting changes, in the order a maker goes through them:

1. **Measure:** what they measure on their own thing (the bike, the shelf), drawn on that thing in
   views they'd recognise: the whole thing or a plain crop of it, not a close-up cut. Show each
   size in the view where they'd measure it (a hole and its height from the side it's drilled
   from, an offset at the point it's measured from). When a size is printed on the thing (a tire's
   54-406), show where to read it and which number goes in which setting.
2. **Choose:** what they pick to taste (length, width, how far off, the gaps).
3. **Fine-tune:** the rest (bolt and nut sizes, rounds, test pieces). Mark it optional when the
   defaults fit the common hardware, and say which hardware that is and how to check the fit
   first (a test piece). Settings with nothing to point at can go in a plain list at the bottom.

Two or three pictures are fine when one would be crowded; group by step, never one per setting.

- **Start from the maker, not the parameter list.** Each picture answers "what do I do now?", with a
  one-line heading that says it.
- **Real renders of the model,** cut where the setting is hidden, and in the same views the maker
  will see on their own part.
- **A big bold label for each setting:** its plain name, its default and its range, and a short
  note on where to measure. Labels go in columns beside the view, each with a thin leader to its
  dimension, never on top of the model or of each other. Pick the label order so leaders cross as
  little as they can.
- **Put them in the gallery,** after the renders, not only in the text.
- Take the views from the model's mesh or from Fusion, then add the labels with an image library
  such as Pillow.

## OpenSCAD

The steps above are for Fusion. For an OpenSCAD design, What to show and Pictures of the settings
hold as they are; the camera is `scad_pictures.py`:

- **Run a round first.** It writes `out/scene.scad`: the round's STLs in place, in the design's
  colors. Shoot that file, not the design: pictures of meshes have no speckles where faces meet.
- Whole-model views:
  `python3 <kit>/openscad/tools/scad_pictures.py out/scene.scad pictures/gallery --views iso,front`.
- A close-up: add `--camera ex,ey,ez,tx,ty,tz` (the eye and the point it looks at, in mm) and
  `--name` for the file.
- `--save-shot` keeps each picture's camera and size in `pictures/shots.json`.
- `--shot-from-note notes/<note>.json --name gallery/<name>` makes the view in a viewer note (its
  camera, crop and hidden parts) a saved shot.
- `--shots pictures/shots.json [NAME ...]` takes the saved shots again: all of them, or the ones named.
  After a change, retake the gallery with `--shots`.
- At other values: run a round with `-D name=value` first, then shoot the scene. The design file is
  never changed.
