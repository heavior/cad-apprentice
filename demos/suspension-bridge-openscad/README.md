# Suspension bridge

## What it is

<!-- hand: about -->
A parametric suspension bridge in OpenSCAD, made from one file, `suspension_bridge.scad`. It is the
OpenSCAD twin of the Fusion demo, [../suspension-bridge/](../suspension-bridge/README.md), and a test of
the kit's OpenSCAD skill. The towers follow the Golden Gate Bridge's towers as closely as the Fusion
demo's sources allow; the Golden Gate is the inspiration only, and its name is not in the model, the
file or the part names. It is a model for looks, not a print.
<!-- /hand -->

![suspension_bridge, iso view, Z up](pictures/suspension_bridge_iso.png)

*Iso view, Z up. Overall 29.1 × 1377.8 × 159.9 mm (from the last render).*

**Spec and setup:**

<!-- hand: spec -->
The Fusion demo's spec (rule BASIC-8), taken as the person's earlier approved spec
([decisions.md](decisions.md) § 1): a display model of a suspension bridge whose towers read as the
Golden Gate's; every size scales from the five values in the Bridge tab; the room under the first strut fits a toy
train (`road_clearance`). At towers 150 mm the scale is about 1 : 1430 (the real tower is 702 ft, or
214.0 m, from the pier top: 214 000 / 150 = 1427). One foot of the real bridge is `tower_height` / 702 mm.

**Setup:** sizes in mm. X runs across the road, centred on it; Y runs along the bridge, the first tower
at Y = 0 and the second at Y = `main_span_length`; Z is up from the pier tops. No printer or build
plate is set, as it is not prepared for print ([decisions.md](decisions.md) § 7); the thin-part watch
uses a 0.4 mm nozzle.
<!-- /hand -->

## Where it stands

<!-- hand: stage -->
Stage: build rounds (rule BASIC-8). Built while the person was asleep, so every choice is the agent's
call, logged in [decisions.md](decisions.md), and the person has given no verdict yet. Not printed.
One fresh agent with only the skill built it in about 65 min, 2026-12-08 23:01 to 2026-12-09 00:06
(from the session's message times).
The latest `night` run, 2026-12-10 11:36, passed with 0 of 375 trials failed in about 21 min (see
Tests). The names were made clearer twice ([decisions.md](decisions.md) § 17 and § 18) and `check`
ran again after each.

Next: the person's verdict on the pictures and on decisions 1–24, then whether it gets printed
(and if so, how: [decisions.md](decisions.md) § 16).
<!-- /hand -->

## How to change it

Open `suspension_bridge.scad` in OpenSCAD and change these in the Customizer, or with `-D name=value`.

| Parameter | What it changes | Default | Range | Unit | Pictures at the ends |
|---|---|---|---|---|---|
| `tower_height` | Tower height, pier top to the top of the cable saddle (mm) | 150 | 133 to 781, step 1 | mm | low (28.0 × 1377.8 × 141.7 mm):<br><img src="pictures/range/tower_height_low_iso.png" alt="tower_height low" width="220"><br>high (52.9 × 1377.8 × 832.3 mm):<br><img src="pictures/range/tower_height_high_iso.png" alt="tower_height high" width="220"> |
| `road_width` | Road width: the tower legs and the main cables are this far apart, centre to centre (mm) | 19.2 | 16 to 100, step 0.2 | mm | low (25.9 × 1377.8 × 159.9 mm):<br><img src="pictures/range/road_width_low_iso.png" alt="road_width low" width="220"><br>high (109.9 × 1377.8 × 159.9 mm):<br><img src="pictures/range/road_width_high_iso.png" alt="road_width high" width="220"> |
| `main_span_length` | Main span: tower centre to tower centre (mm) | 897 | 300 to 1800, step 1 | mm | low (29.1 × 460.8 × 159.9 mm):<br><img src="pictures/range/main_span_length_low_iso.png" alt="main_span_length low" width="220"><br>high (29.1 × 2764.8 × 159.9 mm):<br><img src="pictures/range/main_span_length_high_iso.png" alt="main_span_length high" width="220"> |
| `road_clearance` | Free height over the road inside each tower, up to the first strut (mm; capped at 0.6 of the room from the road to the leg tops, about 61 at the default tower height) | 27.3 | 10 to 150, step 0.1 | mm | low (29.1 × 1377.8 × 159.9 mm):<br><img src="pictures/range/road_clearance_low_iso.png" alt="road_clearance low" width="220"><br>high (29.1 × 1377.8 × 159.9 mm):<br><img src="pictures/range/road_clearance_high_iso.png" alt="road_clearance high" width="220"> |
| `leg_thickness_share` | Tower leg width across the road at its base, as a share of the tower height (capped so the legs fit the road) | 0.045 | 0.03 to 0.085, step 0.005 | share | low (27.2 × 1377.8 × 159.9 mm):<br><img src="pictures/range/leg_thickness_share_low_iso.png" alt="leg_thickness_share low" width="220"><br>high (36.2 × 1377.8 × 159.9 mm):<br><img src="pictures/range/leg_thickness_share_high_iso.png" alt="leg_thickness_share high" width="220"> |

*Pictures: iso view, Z up; the size under each is the whole design's box.*

## How it's built

### towers

<!-- hand: part:towers -->
Two towers. Each has two legs that get narrower in steps, from 9 × 15 cells at the base to 3 × 7 at
the top (across × along the bridge; [sources.md](../suspension-bridge/sources.md) "Towers"). A cell is
`leg_base` / 9. The tier sizes come from the Fusion demo, which counts four tiers above the road; this
file adds the part below the road strut as a fifth entry in its list. Seen from above, each tier is a
cross of bars that stands for the cells. The leg steps in right above each portal strut, with a sloped step that sits a hair
inside the tiers round it ([decisions.md](decisions.md) § 15). Four portal struts above the road:
the lower three have V-shaped flutes ([decisions.md](decisions.md) § 8), a plain ledge at the top and
bottom and stepped corbels where they meet the legs; the top one is plain. Below the road, two
stacked X's with struts between them. A balcony runs round the legs at road level. A rounded saddle
cover sits on each leg top ([decisions.md](decisions.md) § 13 and § 14).

![One tower, close-up, iso view, Z up](pictures/close_tower.png) ![The tower alone, same camera](pictures/part_towers_close.png)

*Close-ups for scale: at the defaults the tower is 150 mm tall and its legs are 19.2 mm apart, centre
to centre.*

Two settings change only the towers, so they are shown here from the same camera, at the ends of
their ranges:

| | low | high |
|---|---|---|
| `road_clearance` (10 to 150; capped, about 61 at the default tower height) | ![road_clearance low](pictures/close_tower_road_clearance_low.png) | ![road_clearance high](pictures/close_tower_road_clearance_high.png) |
| `leg_thickness_share` (0.03 to 0.085) | ![leg_thickness_share low](pictures/close_tower_leg_thickness_share_low.png) | ![leg_thickness_share high](pictures/close_tower_leg_thickness_share_high.png) |
<!-- /hand -->

![towers](pictures/part_towers_iso.png)

*Iso view, Z up. 29.1 × 908.2 × 150.0 mm.*

Colors: red.

### deck

<!-- hand: part:deck -->
The main deck and two side decks. Each deck is an open truss on both sides, with verticals and
diagonals, a slab under the road between the side walls, floor ribs under the slab
([decisions.md](decisions.md) § 10), sidewalks, and a side wall that rises above the road as the railing. Each side deck is joined
to its anchor block at the bridge's end. The two piers under the towers are in this part too, as they
are grey ([decisions.md](decisions.md) § 3). The sidewalks go round the legs on the balconies, in the
towers part, as in the Fusion demo ([decisions.md](decisions.md) § 25).

![The truss, close-up](pictures/close_truss.png) ![Along the road](pictures/close_road.png)
![An anchor block](pictures/close_anchor.png)

*Close-ups for scale, at the defaults: the truss is 5.3 mm deep with a vertical every 5.3 mm, the
hangers are 10.7 mm apart, and the anchor block's top is 46.2 mm above the pier tops.*
<!-- /hand -->

![deck](pictures/part_deck_iso.png)

*Iso view, Z up. 28.2 × 1377.8 × 57.8 mm.*

Colors: gray.

### cables

<!-- hand: part:cables -->
Two main cables. Each runs from one anchor block over both saddles to the other anchor block; the side
cable ends inside the block ([decisions.md](decisions.md) § 9). Over the main span the cable runs
straight from band to band, as a real cable does between its hangers ([decisions.md](decisions.md)
§ 12). A square hanger hangs every 50 ft (scaled) down to the deck ([decisions.md](decisions.md) § 4),
with a cable band round the cable at its top. Each cable is one piece with its hangers and bands.

This is the slowest part: about 2.2 s at the defaults.
<!-- /hand -->

![cables](pictures/part_cables_iso.png)

*Iso view, Z up. 20.1 × 1377.1 × 112.3 mm.*

Colors: black.

**How they go together:**

<!-- hand: assembly -->
The three parts sit where they belong on the bridge, so together they make the whole model
(`part = "all"`). There is no hardware: it is a display model, and it has not been split for print.
<!-- /hand -->

## Why it's like this

<!-- hand: why -->
Each choice is in [decisions.md](decisions.md), numbered, with its reason. § 25 and § 26 are the
person's calls; the rest are the agent's, made while the person was asleep.

- **The spec, favorites, ranges and real-bridge sizes are the Fusion demo's** (§ 1), so the two demos
  can be compared. The sizes come from [../suspension-bridge/sources.md](../suspension-bridge/sources.md).
- **Three parts, one color each** (§ 3): red towers, grey deck, black cables.
- **The road arches up toward mid-span** like the real bridge's: on the 1937 drawings the road is el.
  248.08 ft at the towers and 266.70 ft at mid-span ([the Fusion demo's sources](../suspension-bridge/sources.md), Plate I), so 4 mm at the default
  150 mm tower. The rise follows the tower height, not the span, so a tall tower over a short span
  arches steeply. The Fusion demo has the same arc.
- **A cap on the leg** (§ 5) so every mix of the ranges keeps a side deck.
- **The detail shares in optional groups by part** (§ 26, which replaces § 6): Bridge first with the
  five main sizes, then Towers, Portal struts, Deck and Cables, each marked "(optional)", so each
  group is short, says where its values act, and none is hidden.
- **No build plate** (§ 7): the parts stay in place on the bridge.
- **Fixes for a clean solid at every size** (§ 10, 12, 13, 14, 15, 19, 20, 21): each came from a failed
  parameter trial or review and is described there. § 19 caps the flute depth so thin legs with deep
  flutes keep a solid strut; the Fusion demo has the same formula with no cap. § 20 moves two faces
  0.01 mm off the leg, so the towers are clean as binary STL too, the kind slicers write. § 21 does
  the same for the struts and the cable tops when one parameter sits at one end and the rest at the other.
- **The cable sits in sockets** (§ 22): the towers and the deck cut out the cable's ends, so the three
  parts touch without sharing space (rule SCAD-7). The saddle's top block is always wider than the
  cable, with a groove open on top, so a tall tower on a narrow road keeps its saddle in one piece (§ 23).
- **Names an outsider could read** (rule DESIGN-10, § 17 and § 18): the detail names it misread are
  renamed, and so are the short inner names; the model renders the same.
- **Sharp edges everywhere but the saddle** (rule DESIGN-16): it is a model to look at, and at this
  scale a rounded edge on a 2 mm step would not show; the saddle cover is the one place a round reads
  as the real bridge's shape. An `assert` keeps its round smaller than the cover (§ 18).
- **Thin parts are reported, not fixed** (rule SCAD-16, § 16): 18 sizes are watched, the Fusion demo's
  17 plus the cable band. At the defaults four are under a 0.4 mm nozzle: the cable bands 0.13 mm round
  the cable, the hangers 0.30 mm, the sidewalk 0.30 mm above the road and the portal strut panel's top
  and bottom border 0.31 mm. The Fusion demo has the same three of these it watches.
<!-- /hand -->

## Printing

| Part | Filament | Size (mm) | Volume (cm³) | Pieces | Thinnest, measured |
|---|---|---|---|---|---|
| towers | red | 29.1 × 908.2 × 150.0 | 26.1 | 2 | detail 0.01 mm, wall 0.31 mm |
| deck | gray | 28.2 × 1377.8 × 57.8 | 84.9 | 5 | wall 0.29 mm, detail 0.30 mm |
| cables | black | 20.1 × 1377.1 × 112.3 | 2.0 | 2 | detail 0.14 mm, wall 0.30 mm |

*From the last run, 2026-12-10 11:36. "Thinnest" is measured on each exported mesh (`thin.py`: walls by a ray straight in, details by the width of each flat face), not taken from the script's numbers; "none under 0.32 mm" is all it can say above that. Grams and time come from a slicer, not from here.*

<!-- hand: printing -->
Not printed and not prepared for print: no `.3mf` (the task asked for none). The round's STLs in
`stl/` are not kept in git. At towers 150 mm the bridge is 1378 mm long, longer than a print bed, so a
print would need the deck in sections; that is not designed.
<!-- /hand -->

## Tests

- **Last run:** 2026-12-10 11:36, `night` mode, passed, 1318 s, script `19049f3b9c24`, OpenSCAD 2026.10.11, BOSL2 2.0.791.
  - Parameter test: stages ends, steps, extremes, random; 375 trials, 0 failed.

Every run checks: the fail-fast lint, a clean solid for each part and color (binary STL too), the colors adding up to the part, no two colors or parts sharing space, thin spots on each mesh, and the pictures. Details in `out/run.log`.

**Without the kit:** these checks and this document come from the cad-apprentice kit (`openscad/tools/`: `scad_run.py`, `project_doc.py`, `thin.py`), which is not copied into this folder. Plain OpenSCAD can still render a part, `openscad -D 'part="NAME"' -o NAME.stl suspension_bridge.scad`, and show it. It can't rerun the parameter test, the overlap check between parts and colors, the binary-STL check or the thin-spot measure, and it can't rewrite this document. After a change made without the kit, the numbers here describe the old script (its hash is at the bottom): say which of them were not checked again.

## Not done or not checked

<!-- hand: open -->
- The person's verdict on the pictures and on every entry in [decisions.md](decisions.md).
- No sketch was drawn before the build; the Fusion demo's sketch and gallery were the reference
  ([decisions.md](decisions.md) § 2).
- Thin parts: the cable bands (0.13 mm), hangers (0.30 mm), sidewalk (0.30 mm) and strut panel
  border (0.31 mm) at the defaults are under a 0.4 mm nozzle; the ways to print them are in
  [decisions.md](decisions.md) § 16. Over the ranges the thinnest is a portal strut bracket step out, 0.02 mm, with `road_clearance` high and the rest low. In the side view some hangers drop out, as they are under a pixel wide.
- Not printed; no `.3mf`, no publish bundle.
<!-- /hand -->

From the design and its runs:

- Part towers has spots thinner than 0.32 mm, measured on its mesh: 132 wall spots, thinnest 0.31 mm at (-7.15, -1.75, 121.22), 0.31 mm at (-7.15, 1.75, 121.22), 0.31 mm at (-7.15, 895.25, 121.22); 320 detail spots, thinnest 0.01 mm at (-10.98, -2.22, 102.12), 0.01 mm at (-10.98, 2.22, 102.12), 0.01 mm at (-10.98, 894.78, 102.12). A nozzle of 0.4 mm may skip them (rule SCAD-16).
- Part deck has spots thinner than 0.32 mm, measured on its mesh: 9 wall spots, thinnest 0.29 mm at (-9.73, -5.02, 42.37), 0.29 mm at (-9.73, 902.02, 41.58), 0.29 mm at (-9.47, -5.02, 40.59); 6 detail spots, thinnest 0.30 mm at (-7.06, -116.61, 40.55), 0.30 mm at (-7.06, 1013.61, 40.55), 0.30 mm at (7.06, 1013.61, 40.55). A nozzle of 0.4 mm may skip them (rule SCAD-16).
- Part cables has spots thinner than 0.32 mm, measured on its mesh: 504 wall spots, thinnest 0.30 mm at (-9.73, 266.88, 59.66), 0.30 mm at (-9.73, 330.98, 53.4), 0.30 mm at (-9.71, 384.4, 49.74); 1062 detail spots, thinnest 0.14 mm at (-9.6, 844.4, 127.82), 0.14 mm at (9.6, 844.4, 127.82), 0.14 mm at (-9.6, 52.6, 127.82). A nozzle of 0.4 mm may skip them (rule SCAD-16).

---

Script hash: `19049f3b9c24` (first 12 characters of `shasum -a 256 suspension_bridge.scad`). Update this document after editing the script: `project_doc.py suspension_bridge.scad`.
