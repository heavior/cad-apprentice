# Decals demo

A model rocket in OpenSCAD, made from one file, `rocket.scad`, to show decals in the viewer.
Its markings are pictures laid on the skin, not modelled (rule DESIGN-35 in the kit's
`rules/design.md`). It is a model for looks,
not a print.

![The rocket in the viewer, its decals as rows of their own under Decals](pictures/viewer.png)

- `rocket.scad`: the body and three fins, one white part, `rocket`.
- `decals/roundel.svg` and `decals/number.svg`: the markings.
- `decals.json`: a roundel on the body at z = 70 and a number on a fin, each with `"mirror": "y"`,
  so the other side gets its own. Their `at` and `normal` came from the placing tool, run after the
  build below:

```
python3 ../../tools/decals.py place stl/view/rocket.stl --from 0,-80,70 --dir 0,1,0
python3 ../../tools/decals.py place stl/view/rocket.stl --from 21,-80,8 --dir 0,1,0
```

- `view-style.json`: the view color.

To see it: `python3 ../../openscad/tools/scad_run.py rocket.scad`, then
`python3 ../../viewer/serve.py .` from this folder.
