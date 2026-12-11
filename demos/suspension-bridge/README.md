# Suspension bridge

## What it is

A parametric suspension bridge in Fusion. The towers follow the Golden Gate Bridge's towers as
closely as the sources allow: portal struts with fluted faces, legs that step narrower toward the
top, X-bracing below the road, and a rounded cable saddle on each leg. The Golden Gate is the
inspiration only; its name is not used in the Fusion design. The deck is an open truss with floor
ribs, sidewalks and railing lips. Two main cables hang from the towers, with a hanger every 50 ft
along each cable and a cable band at the top of each, as on the real bridge.

![The whole bridge, one tower, the road, the deck side and the deck from below](pictures/gallery/suspension_bridge.png)

*Top: the whole bridge, iso view from above and to one side. Bottom, left to right: one tower from
below; looking along the road; the deck's side; the deck from below. Z is up in every view. No
scale. Taken 2026-11-16 at round 4, towers 150 mm; round 5 turned the details into shares after
that, so the current defaults may look a little different (not checked).*

**Spec** (rule BASIC-8): a display model of a suspension bridge whose towers read as the Golden Gate's,
for looks; every size scales from the five favorites; the room under the first strut fits a toy
train (`road_clearance`). At towers 150 mm the bridge is 1 : 1430: the road is 19 mm wide, the main
span 0.90 m and the suspended bridge 1.38 m long (arithmetic from the defaults). How it gets printed
is not decided yet (see [Printing](#printing)).

**Setup** (rule DESIGN-19): sizes in mm in the parameters. X runs across the road with the road's
centre at X = 0, Y runs along the bridge, Z is up with the pier top at Z = 0. The first tower stands
at Y = 0 and the second at Y = `main_span_length`. No printer or plate face is set, since it isn't
prepared for print; the thin-part watch uses a 0.4 mm nozzle.

## Where it stands

Stage: build rounds (rule BASIC-8). Round 5 is built and passed a parameter test on 2026-11-30, but
the person hasn't given a verdict on it yet; not printed. Next: the person's verdict on round 5, then
how it gets printed (see [Printing](#printing)).

## How to change it

The five favorites, in this order in Fusion's Change Parameters. Each meaning is the parameter's
comment in [build_bridge.py](scripts/fusion/BuildSuspensionBridge/build_bridge.py), shortened.

| Parameter | What it changes | Default | Range | Unit | Low end | High end |
|---|---|---|---|---|---|---|
| `tower_height` | Pier top to the top of the saddle. Every height, the leg size and the cable sag follow from it at the real bridge's ratios | 150 | 133–781 | mm | not taken | not taken |
| `road_width` | The deck width. The legs and the cables sit this far apart, so a wider road gives wider portals | 19.2 | 16–100 | mm | not taken | not taken |
| `main_span_length` | Tower to tower, centre to centre. The side spans and the road arc follow from it | 897 | 300–1800 | mm | not taken | not taken |
| `road_clearance` | Free height above the road inside each tower, up to the first strut: room for a toy train. The struts above squeeze or stretch to fit | 27.3 | 10–150 | mm | not taken | not taken |
| `leg_thickness_share` | Leg width at its base, as a share of the tower height. Higher for a lower, bulkier tower | 0.045 | 0.03–0.085 | share | not taken | not taken |
| Small settings | 22 more `..._share` parameters in `RANGES`, each a detail's size as a share of its parent part (flutes, ledges, corbels, truss members, slab, ribs, railing lip, curb, anchor block, hangers), plus `side_span_share` (0.268 of the main span) | | in `RANGES` | share | | |

No picture at either end of a range yet: the parameter test builds each end but takes no pictures
(see [Not done or not checked](#not-done-or-not-checked)).

Why the ranges stop where they do: below `tower_height` 133 mm the tower comes apart (at 116 mm it
splits into separate pieces, and at 82 mm the side-span hangers lose their cuts). The other ends are
the ends the test ran.

**Limits built into the formulas** (Fusion applies them itself, without the script):

- The leg is never wider than the road width / 1.4, so the legs always leave the road free.
- `road_clearance` never takes more than 0.6 of the height from the road to the leg top.
- The railing lip never takes more than 0.6 of the room between the road and the cable bands at
  mid-span. A taller lip met the cable there, and the right half of the main span lost its hangers
  (found with every value at its top end).
- The anchor block is never longer than a quarter of the side span.
- The corbel step-out is capped at a sixth of the gap between the legs, so the two corbels of a strut
  never meet. The flute spacing is capped so at least three flutes fit between the legs.

## How it's built

**Everything is a share of its parent part,** not a size in mm. Each detail has a `..._share`
parameter: flute spacing and the ledge follow the strut height, the slab and the floor ribs follow
the truss depth, the hangers follow the cable diameter, and so on. The mm parameters are formulas
over these shares, so the bridge keeps its look at any size. The real bridge's numbers, and which
sizes are design choices, are in [sources.md](sources.md).

**Towers.** Each leg is four tiers of square cells, 9 cells across at the base and 3 at the top,
stepping in right above each strut. Four portal struts above the road: the lower three have fluted
faces, a ledge and stepped corbels where they meet the legs; the top one is plain. Below the road, two stacked X's with struts between them.
A balcony runs round the legs at road level. A rounded saddle sits on each leg. At its top size,
781 mm, the tower and each cable are still one body.

![One tower, from below and to one side, Z up, round 4 (towers 150 mm), no scale](pictures/gallery/02_one_tower.png)

**Deck.** An open truss on each side, with diagonals and verticals every 25 ft at real scale, floor
ribs under the slab, sidewalks with curbs, and a railing lip. A road block between the tower legs
closes the gap in the road there. In the side spans the truss panels are stretched a little so whole
panels fill the span.

**Cables and hangers.** Two main cables, each hanging from the saddles to the anchor blocks. Hangers
every 50 ft at real scale, each with a cable band at the top. The hangers and bands of a span are
trimmed by one comb body each (rule FUSION-28), then joined to their cable.

**Piers and anchor blocks.** A plain pier under each tower and a block at each end of the bridge.

No slice: nothing inside the parts matters to the look.

**The sketch confirmed before the first build** (rule BASIC-2), one tower looking along the road, with
the sizes in mm marked on it:

![Sketch: one tower looking along the road, Z up, sizes in mm at towers 150 mm](sketches/1-tower-front.png)

**Rounds:**

1. The first build of the whole bridge.
2. Tower and deck details: fluted struts, corbels, open truss sides, floor ribs, sidewalks.
3. A road block between the tower legs fills a gap in the road; plainer parameter names.
4. Side-span truss panels stretched a little so whole panels fill the span; hangers and cable bands.
5. Every size a share of its parent part; five favorites (adds main span, road clearance, leg
   thickness) with limits built into the formulas; thin parts watched. Rebuilt clean. The truss
   holes and floor ribs are now one symmetric pattern each, set to Identical: the clean build takes
   102 s, down from a 295 s step alone. Then the top of the tower range, 781 mm, was made to build:
   the corbel cap, a saddle cover sized in leg cells so its round fits and stays joined, the comb
   bodies for hangers and bands, and the flute-spacing cap. Without that cap no whole flute fit, the
   row's start dimension went to 0, and back at 150 mm the row started at the wrong end.

### Build it yourself

After [setup](../../SETUP.md), copy `BuildSuspensionBridge.py` and `BuildSuspensionBridge.manifest`
from [scripts/fusion/BuildSuspensionBridge/](scripts/fusion/BuildSuspensionBridge/) into a new
folder, `BuildSuspensionBridge`, in Fusion's Scripts folder
(`~/Library/Application Support/Autodesk/Autodesk Fusion 360/API/Scripts/`). Then build it once,
saved as "Suspension bridge" in the open project:

```
python3 <kit>/fusion/tools/fusion_outputs.py run BuildSuspensionBridge --mode new
```

Later runs use `--mode saved`. To turn its values with sliders, copy the build's STLs and
`params.json` into this folder, then open the viewer and its **Customize** panel:

```
python3 <kit>/fusion/tools/fusion_outputs.py collect BuildSuspensionBridge <this folder>
python3 <kit>/viewer/serve.py <this folder>
```

A first preview builds the whole bridge in a new unsaved tab, in about 40 s. Or ask your agent to
build the demo. How the agent works in Fusion is
in [fusion/rules.md](../../fusion/rules.md).

### Files

| File | What |
|---|---|
| [build_bridge.py](scripts/fusion/BuildSuspensionBridge/build_bridge.py) | The build script: every part, every size a Fusion user parameter |
| [BuildSuspensionBridge.py](scripts/fusion/BuildSuspensionBridge/BuildSuspensionBridge.py) | The small entry file Fusion runs |
| [scripts/sketch.py](scripts/sketch.py), [scripts/sketch_details.py](scripts/sketch_details.py) | Draw the 2D sketches to confirm before a build |
| [sources.md](sources.md) | Where the real bridge's numbers come from |
| [pictures/gallery/](pictures/gallery/), [sketches/](sketches/) | The pictures above |

This demo keeps its pictures and scripts where they already were (rule DOC-1).

## Why it's like this

Choices the agent made, each with its reason. The person's own decisions log (rule BASIC-9) is not
published yet.

- **The defaults follow the real bridge** at towers 150 mm: road 19.2 mm (the 90 ft cable spacing),
  main span 897 mm (4,200 ft), road clearance 27.3 mm (road to the first strut, about 128 ft), leg
  0.045 of the tower (9 cells of 3 ft 6 in), side spans 0.268 of the main span (1,125 ft). All
  arithmetic from [sources.md](sources.md) at 702 ft to 150 mm.
- **Towers 150 mm and the parts for looks only** were the agent's proposals, approved by the person.
- **The legs narrow in four steps**, one right above each strut above the road. The sources say cells
  are left off at varying heights but give no list; Plate VIII shows a step above a strut
  ([sources.md](sources.md#strut-heights)). Approved with the sketches.
- **Strut heights are read from a photo**, because Plate V, the tower elevation, is missing from the
  scan ([sources.md](sources.md#strut-heights)).
- **Flute depth, ledges, corbel steps, the railing lip and the sidewalks round the legs** have no
  source: they are sized to read at this scale and to print, each a share of its parent part (rule
  DESIGN-4). Not checked by a print.
- **A road block between the tower legs** closes the gap in the road.
- **The side-span truss panels are stretched** so whole panels fill the span, instead of a solid stub
  at each end. Whether the person asked for this is not known.
- **The favorites' order:** the two from the first request, then the three the person added.
- **Range ends:** the agent picks them and the person reviews. `tower_height`
  stops at 133 mm because the tower splits at 116 mm; its top, 781 mm, and the 100 mm road are the
  person's. The other ends are where
  the parameter test ran (rule TEST-4); why the road stops at 16 mm is not recorded.
- **The limits built into the formulas** (leg, clearance, railing lip, anchor block, corbels, flutes)
  keep each range end building (rule TEST-5). The railing-lip cap came from the all-high pictures,
  the corbel and flute caps from the 781 mm tower.
- **Thin parts are logged, not fixed** (rule DESIGN-5).
- **Plain parameter names**, renamed in round 3 after a check as an outsider (rule DESIGN-10).
- **"Golden Gate" is not in the Fusion design's name** (rule DESIGN-11).

## Printing

Not printed yet, and not prepared for print: no STL, no `.3mf`. How it would be split into printable
parts is an open question for the person. The round 1 proposals had the towers lying flat and the
deck in sections up to 240 mm, printed upright; a 781 mm tower would need to print in parts (the X1C
prints up to 256 mm tall: not verified, Bambu's X1C spec page no longer loads).

## Tests

**Night run, 2026-11-30, 18:30–19:15,** in a new tab, never saved (rule FUSION-13). From the run's log, which stays in Fusion's
Scripts folder and isn't kept in the repo:

| Check | Result |
|---|---|
| Sketches | every sketch fully constrained |
| Clean build | 136 steps created |
| Rerun, which should change nothing | 136 same, 0 created, updated, replaced or removed: pass |
| Parameter test (rule TEST-4): each range end alone, steps, then all low and all high, over the 28 parameters in `RANGES` | 0 of 114 trials failed: pass |
| Thin parts under 0.4 mm | 112 of 115 checks found some. At the defaults: `hanger_diameter` 0.30 mm, `deck_sidewalk_curb_height` 0.30 mm, `tower_portal_strut_panel_top_bottom_border_height` 0.31 mm. Thinnest of all: the corbel step-out, 0.04 mm, with every parameter at its low end. Logged, not a failure |

Since that run only comments and parameter descriptions in the script changed (rule-ID citations,
the pointers to [sources.md](sources.md) and two descriptions reworded), so the script hash below is newer than the run. That the run's script
matches the commit after it (3be99ad) is inferred from the times, not checked.

`precheck.py` on the script, 2026-12-07: no problems found.

## Not done or not checked

- **Pictures at the ends of the ranges** (rule DOC-3): none. Settle it with a run that builds each
  favorite at its low and high end and saves a picture of each.
- **A scale on the pictures** (rule DOC-4): the renders have none; only the sketch has sizes. Settle
  it by retaking them with a mm grid or a scale bar.
- **Thin parts at the defaults:** hangers, curbs and panel borders are 0.30–0.31 mm, under one
  0.4 mm line. Rule DESIGN-5 makes them a warning, not a failure, but rule PRINT-4 says to fix a thin
  wall at the default sizes when the fix changes nothing the person picked. Not fixed, because how
  the bridge gets printed isn't decided: if the cables and hangers stay look-only, the hangers drop
  out of it. Settle it once the person decides what gets printed.
- **Printing:** nothing printed, so no detail size is checked by a print ([sources.md](sources.md#detail-sizes)).
- **The road crown at the towers** reads el. 248.08 ft from a blurry scan, maybe 246.08
  ([sources.md](sources.md#heights-and-spans)).
- **Round 5 has no verdict** from the person (rule BASIC-5).
- **A broken build still ends in DONE** (rule BASIC-7): in a build run, loose pieces, a broken cable
  or a deck in several pieces are only logged, and `colour()` swallows its errors. Only the parameter
  test counts them as failures. Settle it by making those checks stop the run, then a Fusion run.
- **Patterns use the slow default:** 13 feature patterns don't set `compute=`, though a test on this
  design found Identical gave the same part (rule FUSION-34). Settle it by switching them and comparing
  volume, face and body counts in a Fusion run.
- **Parameter names after round 5** haven't had an outside check (rule DESIGN-10).
- **Strut heights** are read from a photo, good to about ±10 ft
  ([sources.md](sources.md#strut-heights)).

---

Script hash: `f54d3a908a96` (the first 12 characters of `shasum -a 256` on
[build_bridge.py](scripts/fusion/BuildSuspensionBridge/build_bridge.py)). Update this document after
editing the script.
