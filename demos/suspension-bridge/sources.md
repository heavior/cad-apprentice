# Suspension bridge: sources

Where the bridge's numbers come from. The build script's comments point here by section name. Each
model size is a real size times `real_bridge_foot_model_length` (`tower_height / 702`, 702 ft being
the real tower from the pier top to the top). Sizes the sources don't give are design choices, listed
in [Detail sizes](#detail-sizes).

All heights are elevations in feet above mean lower low water, as on the 1937 drawings. "Read" means
read off a scanned drawing or photo, not printed as a number in the source.

## The sources

- **[GGB]** Golden Gate Bridge district,
  [design and construction stats](https://www.goldengate.org/bridge/history-research/statistics-data/design-construction-stats/).
- **[STR]** J. B. Strauss, *The Golden Gate Bridge: Report of the Chief Engineer*, 1938:
  [full text](https://archive.org/stream/goldengatebridge1970gold/goldengatebridge1970gold_djvu.txt)
  and [page scans](https://archive.org/details/goldengatebridge1970gold/page/n285/mode/1up). Plates used:
  [I](https://archive.org/download/goldengatebridge1970gold/page/n255.jpg) (plan and elevation),
  [VI](https://archive.org/download/goldengatebridge1970gold/page/n272.jpg) (leg sections),
  [VII](https://archive.org/download/goldengatebridge1970gold/page/n277.jpg) (tower base),
  [VIII](https://archive.org/download/goldengatebridge1970gold/page/n281.jpg) (strut No. 3),
  [IX](https://archive.org/download/goldengatebridge1970gold/page/n285.jpg) (tower tops). Plate V, the
  tower elevation, is missing from this scan.
- **[TXT]** Golden Gate Bridge district,
  [exhibit text, statistics](https://www.goldengate.org/assets/1/6/ggb-exhibit-chapter-statistics3.pdf).
- **[HANG]** Golden Gate Bridge district,
  [Hanging the roadway deck](https://www.goldengate.org/exhibits/hanging-the-roadway-deck/).
- **[DECO]** Golden Gate Bridge district,
  [Art Deco and the Golden Gate Bridge](https://www.goldengate.org/assets/1/6/art_deco_ggb.pdf).
- **[HAER]** Historic American Engineering Record CA-31,
  [photos at the Library of Congress](https://www.loc.gov/item/ca1355/). Photo 24: the south tower from
  above. Photo 12: the portal struts from the deck.
- **[1:400]** [Golden Gate Bridge Tower 1:400](https://makerworld.com/en/models/392123), a printable
  model someone else made (CC BY), looked at for which details print well. Others looked at:
  [HUGE! Golden Gate Bridge](https://www.thingiverse.com/thing:5229824),
  [Golden Gate Bridge on GrabCAD](https://grabcad.com/library/golden-gate-bridge-2).

## The real bridge

### Heights and spans

| What | Value | Source |
|---|---|---|
| Tower top | el. 746 ft | GGB, STR Plate I |
| Pier top (tower base) | el. 44 ft | Plate I |
| Top of the leg steel, under the saddle | el. 727 ft (read) | Plate IX |
| Road crown at the towers | el. 248.08 ft (scan blurry, maybe 246.08) | Plate I |
| Road crown at mid-span | el. 266.70 ft | Plate I |
| Main span, pier to pier | 4,200 ft | GGB, Plate I |
| Each side span | 1,125 ft | GGB, Plate I |

### Cables, hangers, deck

| What | Value | Source |
|---|---|---|
| Main cables | 2, each 36⅜ in across | GGB, STR |
| Cable spacing | 90 ft centre to centre, the same as the two deck trusses | STR, Plate I |
| Cable sag in the main span | 470 ft; low point at el. 276 | STR, Plate I |
| Hangers | 250 pairs, 50 ft apart | GGB, STR |
| Floor beams | every 25 ft | STR |
| Sidewalks | 10 ft each | GGB |
| Stiffening truss depth | 25 ft | HANG, STR |

### Towers

| What | Value | Source |
|---|---|---|
| Leg build | steel cells 3 ft 6 in square | STR, Plate VIII |
| Leg at the base | 15 cells along the bridge × 9 across, a stepped cross in plan | STR, Plate VI |
| Leg at the top | 3 cells across × 7 along | STR |
| How the legs narrow | outside cells left off at varying heights; no list of the heights | STR |
| Portal struts above the road | 4, closer together toward the top | STR |
| Strut faces | vertical V-fluting; stepped corbels where a strut meets a leg | HAER photo 12, DECO |
| Below the road | two stacked X's with horizontal struts | STR, HAER photo 24 |
| Saddles | one per leg, on top, centred, rounded | STR, Plate IX |

### Strut heights

No source prints the strut heights, and Plate V is missing. They were read from HAER photo 24,
scaled so the tower top is el. 746 and the pier top el. 44, then checked against strut No. 3 on
Plate VIII. The photo is taken from above at an angle, so they are good to about ±10 ft. The model
uses the rounded values; above the road it then squeezes or stretches them to fit `road_clearance`.

| Strut | Photo reading (el. ft) | Model (el. ft) |
|---|---|---|
| Top strut | 716–736 | 706–727 (flush with the leg top) |
| Third | 604–640 | 600–632 |
| Second (Plate VIII's No. 3) | 496–536 | 488–522 |
| First | 376–408 | 376–408 |
| Road strut, under the deck | 230–260 | 210–225 |
| Middle of the X-bracing | about 140 | 132–144 |
| Bottom strut, on the pier | none | 44–60 |

The leg steps sit right above each strut (Plate VIII shows this for strut No. 3). The model narrows
each leg in four steps, from 9 cells across at the base to 3 at the top. That count is a design
choice, not a measured fact.

## Detail sizes

At towers 150 mm.

| Detail | Size | Source |
|---|---|---|
| Strut flutes | 1.3 mm apart | 1:400 model, read (4.8 mm there; arithmetic) |
| Fluted part of the strut face | upper 65 % | HAER photo 12, read roughly |
| Balcony at road level | 10 ft past the leg's outer face | STR |
| Truss panels and floor ribs | every 25 ft | STR (floor beams) |
| Truss depth | 25 ft | HANG, STR |
| Sidewalks | 10 ft each | GGB |
| Flute depth, ledges, corbel steps, panel borders, truss members, walls, slab, ribs, railing lip, curb | 0.3–1.5 mm | design choice, sized to print; not checked by a print |
| Hanger diameter, cable band length and thickness | 0.3 mm and up | design choice, for looks (real hangers would be 0.05 mm at this size: arithmetic) |
| Sidewalks around the legs on the balconies | | design choice, not read from a source |
