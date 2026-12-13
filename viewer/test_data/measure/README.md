# Test models for Measure

`viewer/test_measure.py` opens these in the viewer and checks the faces, edges and sizes Measure
finds. They are binary STL files on purpose: OpenSCAD and slicers write binary STL, and the viewer
must read it.

| File | Made from |
|---|---|
| `part64.stl` | `part.scad` with `$fn = 64` |
| `part24.stl` | `part.scad` with `$fn = 24` |
| `fillet2.stl` | `fillet.scad` with `n = 2` |
| `fillet3.stl` | `fillet.scad` with `n = 3` |

To make one again: `openscad -o part64.stl -D '$fn=64' --export-format binstl part.scad`.
