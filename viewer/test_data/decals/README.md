# Test model for decals

`viewer/test_parts_list.py` (`DecalsTest`, `DecalsChangesTest`) opens this project in the viewer and
checks the decals in `decals.json`: a "10" on the front of a tube laid along x, its mirror copy on
the back, and a "10" on the top of a plate. The tube is turned (`turn [0, 90, 0]`), so the tests
also check that a decal follows its part's turn. The STL files are ASCII, so the kit holds no binary file.

| File | Made from |
|---|---|
| `stl/tube.stl` | `tube.scad` |
| `stl/plate.stl` | `plate.scad` |
| `decals/ten.svg` | by hand: a blue disc with a white "10", the "1"'s flag top left so a flipped picture shows |

To make one again: `openscad -q -o stl/tube.stl --export-format asciistl tube.scad`.

The tube's decals have `"depth": 12`: the tube curves 4 mm away within the decal's 16 mm, and the
default depth of 6 mm would cut the picture off at its top and bottom.
