# Changes

Each version that reaches `main` is a [GitHub Release](https://github.com/heavior/cad-apprentice/releases),
made from its section below when the version in `.claude-plugin/plugin.json` changes. Versions
before 0.6.0 are in the git history.

## Unreleased

## 0.6.1 2026-12-12

- **A Customizer in the viewer**, for OpenSCAD and Fusion designs. Customize opens the design's
  parameters beside the model (a sheet on a phone). A changed value renders a preview after a short
  pause; a newer change or Esc stops the running one. A value of the wrong kind turns red and never
  renders; one outside the design's limits turns amber and builds after you say yes. Save writes the parameters you pick into the design file (OpenSCAD's top-level
  assignments, Fusion's `PARAMS` rows); any it can't write go to your agent as a note. The panel
  can be resized.
- **Notes name the parts each mark points at:** an arrow's from and to part, the parts a line
  touches, the parts inside a box or ellipse. Your agent no longer guesses from the picture.
- **Viewer keys follow OpenSCAD:** ⇧⌘V fit, ⌘0 corner view, ⌘4–⌘9 top, bottom, left, right,
  front, back, F5 update in the Customizer, Esc stop; Ctrl instead of ⌘ on a PC. Each tooltip ends
  with its key, and a greyed-out button says why. The bare F, I and 0 keys are gone. New viewer
  features copy OpenSCAD first, then Fusion.
- **Viewer colors:** `view-style.json` gives each part a fixed view color, or makes it see-through or
  hidden; `"see_through"` in `view.json` does the same for one part. Imported parts keep their own
  STEP. Comment and Customize sit in one tool bar; the viewer asks its questions on the page, never
  in a browser pop-up.
- **Plainer words** in the viewer's tooltips and errors. The Comment bar's long help line is gone.
- **Fusion runs clean up after themselves.** When a run ends, pass or fail, the runner closes,
  unsaved, every tab it opened and never saved (a failed build, a crashed script, a probe), and
  `fusion_outputs.py run` lists them. `--keep-tabs` keeps them. Test tabs left open had piled up
  until Fusion ran low on memory (FUSION-13).
- **Fixes:** a moved or turned copy of a Fusion part exports its STL where it sits; the view cube's
  lit face follows the cube as it turns.

## 0.6.0

- **OpenSCAD.** A new skill, `cad-apprentice-openscad`, builds one parametric `.scad` file with you:
  rules SCAD-1–33, a template, and tools for each round (a check before any render, part and color
  STLs with mesh checks, thin walls measured on the mesh, parts that overlap, pictures, the viewer's
  parts list), the parameter test across the sliders, the project document, and one file to publish
  on MakerWorld or Thingiverse. A one-page guide, `openscad/quick.md`, and a demo,
  the suspension bridge in OpenSCAD. What the skill gains, measured: README § What the skill gains
  you in OpenSCAD.
- **Setup** finds Fusion and OpenSCAD and asks which to use (`tools/cad.py`).
- **An installer for Codex and other agents:** `uvx --from git+https://github.com/heavior/cad-apprentice cad-apprentice install`
  clones the kit, links its skills and tells Fusion and the skills where the kit is.
- **3MF:** `build_3mf.py` writes the whole Bambu Studio project in plain Python; Bambu Studio is no
  longer needed to make it. BAMBU-18: each filament slot is checked against the written choice.
- **Rules:** large printed threads (PRINT-18, SCAD-33); speed rules in one shape for Fusion and
  OpenSCAD; hand edits go into the build script (FUSION-23); BASIC-4, open the viewer before the report.
- **Viewer:** the 3D mouse jump fixed, a board's STEP file spotted by its part names, and its tests
  grew from 129 to 1083.
