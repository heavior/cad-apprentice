# Changes

Each version that reaches `main` is a [GitHub Release](https://github.com/heavior/cad-apprentice/releases),
made from its section below when the version in `.claude-plugin/plugin.json` changes. Versions
before 0.6.0 are in the git history.

## Unreleased

- **Fusion runs clean up after themselves.** When a run ends, pass or fail, the runner closes,
  unsaved, every tab it opened and never saved (a failed build, a crashed script, a probe), and
  `fusion_outputs.py run` lists them. `--keep-tabs` keeps them. Test tabs left open had piled up
  until Fusion ran low on memory (FUSION-13).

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
