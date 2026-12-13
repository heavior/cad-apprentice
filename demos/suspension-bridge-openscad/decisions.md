# Suspension bridge (OpenSCAD): decisions

This design was built while the person was asleep. Every entry below is **the agent's call**, made
where the skill says to ask or wait, so none of them is the person's own decision yet. Each one says
what came up, the options, and why this one was picked. Where a choice was measured, the numbers
are in its options; the ones with no numbers were picked by how they look in the pictures. The person can keep, change or replace any of
them; a change gets a new entry that says which one it replaces.

The spec is the Fusion demo, [../suspension-bridge/README.md](../suspension-bridge/README.md), taken as
the person's earlier approved spec. Its numbers and sources are in
[../suspension-bridge/sources.md](../suspension-bridge/sources.md).

## 1. The spec is the Fusion demo (2026-12-08 23:20, agent's call)

- **Context:** the skill asks for the spec in the person's words and an OK before any build.
- **Options:** wait for the person; or take the Fusion demo's README as the approved spec.
- **Reason:** the task names the Fusion README as the earlier approved spec. The same five favorites,
  the same ranges and the same real-bridge sizes keep the two demos comparable.
- **Decision:** the Fusion demo's spec, with its favorites in its order: `tower_height`, `road_width`,
  `main_span_length`, `road_clearance`, `leg_thickness_share`.

## 2. No sketch from the person (2026-12-08 23:20, agent's call)

- **Context:** the skill asks for a sketch the person checks before the build. The kit has no
  OpenSCAD tool that draws one.
- **Options:** draw one by hand and wait; or use the Fusion demo's sketch
  ([1-tower-front.png](../suspension-bridge/sketches/1-tower-front.png)) and its gallery as the reference.
- **Reason:** the Fusion sketch and pictures already show the shape the person approved.
- **Decision:** the Fusion sketch and gallery are the reference. Each round's pictures are compared
  with them.

## 3. Three parts, one color each (2026-12-08 23:20, agent's call)

- **Context:** the template wants `parts` and `colors` in the Hidden tab. The Fusion demo has one
  model with three colors: red towers, black cables and hangers, grey for the rest.
- **Options:**
  1. one part, `all`, in three colors: the kit then checks that the colors add up and don't overlap,
     and the hangers, which end on the deck, would have to be cut to fit.
  2. three parts, one color each: `towers` (red), `deck` (gray: decks, anchor blocks and piers),
     `cables` (black: cables, hangers and bands).
- **Reason:** option 2 keeps each color a part of its own, so no color overlap checks are needed, the
  STLs come out one per color, and a part can be rendered and timed alone.
- **Decision:** option 2. The piers sit in `deck`, as they are grey. `pieces` says how many separate
  pieces each part has: towers 2, deck 5 (main deck, two side decks each joined to its anchor block,
  two piers), cables 2 (each cable joined to its hangers and bands).

## 4. Square hangers (2026-12-08 23:20, agent's call)

- **Context:** real hangers are round ropes. The Fusion demo draws them square, `hanger_diameter` wide.
- **Options:** round or square. Measured on the cables part at the defaults (2026-12-09 00:52, two
  runs each): square 2.2 s and 69,680 triangles; round 1.9 s and 74,680 triangles (7% more). At
  0.3 mm OpenSCAD gives a round hanger its fewest sides, 5, so it costs almost nothing.
- **Reason:** speed doesn't decide it, though the first version of this entry said a square one was
  quicker; the measurement above shows it isn't. At 0.3 mm a round and a square hanger look the same
  in the pictures, and square keeps the model the same as its Fusion twin.
- **Decision:** square, `hanger_thickness_share` × cable diameter wide, to match the Fusion demo.

## 5. A cap on the leg so every mix of the ranges keeps a side deck (2026-12-08 23:20, agent's call)

- **Context:** the parameter test's random stage mixes the ranges. A tall tower with a thick leg on a
  short span (for example 781 mm tower, `leg_thickness_share` 0.085, 300 mm span, side share 0.2)
  makes the leg at the road (13 cells along) longer than the side span, so the side deck has no room.
- **Options:** narrow the ranges; or cap the leg.
- **Reason:** narrowing the ranges would take room from every favorite. A cap only acts in those rare
  mixes: 13 cells along the leg at the road fit in half a side span, so the leg base is at most
  9/26 of the side span. At the defaults the cap is 83 mm (arithmetic: 0.268 × 897 × 9 / 26) and the
  leg is 6.75 mm, so it does nothing there.
- **Decision:** `leg_base = min(leg_thickness_share × tower_height, road_width / 1.4, side_span × 9 / 26)`.
  The first cap (1.4 legs across the road) is the Fusion demo's.

## 6. Detail shares in the Hidden tab (2026-12-08 23:20, agent's call)

*Replaced by § 26.*

- **Context:** the task allows the smaller shares in a later tab or in Hidden.
- **Options:** a visible "Details" tab after the favorites; or Hidden with `// range`.
- **Reason:** 24 detail shares in a visible tab would crowd the five favorites in the Customizer. In
  Hidden they keep their ranges, so the parameter test still tries them.
- **Decision:** Hidden, with the Fusion demo's ranges, each with a one-line reason in its comment.

## 7. The parts stay where they sit on the bridge, no build plate (2026-12-08 23:30, agent's call)

- **Context:** rule SCAD-25 lays the parts out on one build plate. The task says no `.3mf` and no
  print bundle, and the Fusion demo is a model for looks, not a print.
- **Options:** lay the three parts out flat side by side; or keep them where they are on the bridge.
- **Reason:** the parts are one bridge cut by color. Laid out flat, the cables would lose the shape
  they hang in and the pictures would no longer show a bridge.
- **Decision:** every part stays in place on the bridge. The STLs are for the mesh checks, not for
  printing.

## 8. V-shaped flutes (2026-12-08 23:30, agent's call)

- **Context:** the Fusion demo cuts the flutes as a sawtooth. OpenSCAD pictures have no edge lines,
  and in round 2 the sawtooth flutes on the strut face did not show at all.
- **Options:** keep the sawtooth and accept flat-looking struts; or cut each flute as a V, so each
  one has two faces that catch the light differently.
- **Reason:** the flutes are there to be seen. A V with the same pitch and depth shows in the
  close-up ([close_tower.png](pictures/close_tower.png)).
- **Decision:** V flutes, same pitch and depth shares as the Fusion demo.

## 9. The side cable ends inside the anchor block (2026-12-08 23:30, agent's call)

- **Context:** the cable is drawn as balls joined in a line. In round 2 the last ball stuck half a
  cable out of the anchor block's outer face.
- **Options:** end the cable at the block's face; or end it one cable width short, inside the block.
- **Reason:** a real cable goes into its anchor; nothing of it shows past the block.
- **Decision:** the side cable runs `side_span − cable diameter` from the tower, so its end ball sits
  inside the block.

## 10. The slab runs between the side walls; the floor ribs stop short of them (2026-12-08 23:30, agent's call)

- **Context:** round 1's deck failed the mesh check: 532 edges used the same way twice, where faces of
  the slab, the walls, the ribs and the truss holes lay in the same plane.
- **Options:** move the faces apart by a hair (0.01 mm, `eps`); or join the pieces another way.
- **Reason:** a 0.01 mm shift can't be seen and makes each body overlap the next or stay clear of it.
- **Decision:** the truss holes start 0.01 mm under the slab, the slab runs 0.01 mm into each wall,
  and the floor ribs stop 0.01 mm short of the walls.

## 11. No sidewalk round the legs (2026-12-08 23:30, agent's call; replaced by § 25)

- **Context:** the Fusion demo runs the sidewalks round the legs. Here the decks end on the faces of
  the leg at the road, and a flat road block fills the gap between the legs.
- **Options:** add sidewalks round the legs; or leave the road block flat.
- **Reason:** the balcony at road level already runs round each leg, and at 150 mm a sidewalk round
  the leg would sit almost on top of it. The Fusion README says these sidewalks have no source.
- **Decision:** no sidewalk round the legs. The person may want it back.

## 12. The main cable runs straight from band to band (2026-12-08 23:30, agent's call)

- **Context:** the first parameter test found the cables in 6 or 10 pieces at tower heights from
  630 to 781 mm. The cable was drawn as straight pieces at even steps along the span, so between the
  steps it sagged off the curve, and some bands and hangers no longer touched it.
- **Options:** more steps (slower); or put a corner of the cable at every band.
- **Reason:** a real cable is pulled into a corner at each hanger, so it runs straight between bands.
  With a corner at each band, every hanger meets the cable at any size, and there are no extra steps.
- **Decision:** the cable's corners are the tower tops and the band points.

## 13. The saddle cover is a hair wider than the leg top (2026-12-08 23:30, agent's call)

- **Context:** the first parameter test failed the towers at 133 and 137 mm: edges used the same way
  twice where the saddle cover's sides lay in the same plane as the leg's sides.
- **Options:** shrink the cover; or widen it by 0.01 mm each side.
- **Reason:** 0.01 mm can't be seen, and the cover sits on the leg the same way at every size.
- **Decision:** the cover is 0.02 mm longer and wider than the leg top. For the same reason the
  balcony stops 0.01 mm short of each end of the leg.

## 14. The saddle round has a fixed number of flat faces (2026-12-08 23:55, agent's call)

- **Context:** the night test's random set 17 (tower 715 mm, leg share 0.04, and 26 other values)
  failed the towers: where the saddle block cuts through the cover's round, the mesh came out with
  edges used the same way twice. A sweep of tower heights from 690 to 740 mm failed only at 715 mm.
  OpenSCAD picks the number of flat faces on a round from its size, so the place where the block cuts
  the round moved with every size, and at one size it landed badly.
- **Options:** shift the block by a hair (fixes this size, may break another); or give the round a
  fixed number of faces, 32 for a full circle, so the cover is the same shape at every size.
- **Reason:** with a fixed count the cover only grows or shrinks, and the block, also sized in cells,
  cuts it in the same places every time. The same sweep, and a grid of 14 tower heights × 4 leg
  shares, then passed.
- **Decision:** `$fn = 32` on the saddle cover round.

## 15. Each leg step sits a hair inside the tiers round it (2026-12-09 00:10, agent's call)

- **Context:** a later night test's random set 20 (tower 253 mm, road 16.2 mm, leg share 0.05, and
  25 other values) failed the towers: 16 edges used the same way twice. The sloped step on top of the
  fourth tier shared a corner edge with that tier's widest bar, in the 0.01 mm where the two overlap.
- **Options:** change the bar lengths so their corners never line up (they line up at the defaults
  too, as half a cell); or pull the step 0.01 mm inside the tier below and the tier above, on every
  side.
- **Reason:** 0.01 mm can't be seen, and it fixes every size at once, not one set of values.
- **Decision:** the four steps are 0.01 mm smaller than the tiers round them on every side. That set,
  set 17 from decision 14, and the 14 × 4 grid of tower heights and leg shares pass. So do 150 more
  random sets of all 28 ranges, run by hand on all three parts (one render failed once with no
  message and passed when run again; not counted).

## 16. Thin parts stay thin, and no print prep, until the person decides to print (2026-12-09 00:35, agent's call)

- **Context:** at the defaults the hangers are 0.30 mm thick and the cable bands 0.13 mm round the
  cable, under a 0.4 mm nozzle. The bridge is 1378 mm long, longer than any print bed. A second pass
  asked for everything in perfect shape.
- **Options:** (a) keep the model for looks and leave both as they are; (b) give hangers and bands a
  floor of one nozzle width, which makes the bands at small sizes about three times as thick as now;
  (c) a print switch that leaves out the hangers and bands; (d) print at a larger tower height: the
  hangers reach 0.4 mm from a tower height of 202 mm, the bands from 464 mm.
- **Reason:** rule BASIC-5 makes no print files before the person's verdict, and rules SCAD-16 and
  PRINT-4 ask for a fix at the defaults only in a design meant to print. At 1378 mm this one is for
  looks, and a fix changes the look. Which of (b), (c) or (d) fits
  depends on how and at what size the person wants it printed, and the deck would also need sections
  (§ 7).
- **Decision:** (a) for now. The first question when the person wants a print is which of (b)–(d).

## 17. Hidden names an outsider could not read are renamed (2026-12-09 00:39, agent's call)

- **Context:** rule DESIGN-10. A fresh agent with no part in the build read only the parameter block
  and said what it thought each name meant. It misread 21 names: the `cross_*` bars (a plus sign, or
  a brace?), `corbel_*` (an old word), `lip` and `curb` (which one is the railing?), `fluted_share`
  (count or height?), `hanger_share` (share of what?), `panel` (three different panels), and
  `pier_depth` (it reads as along the bridge, but it is the pier's height). It also found two
  comment words, `thin` and `wall`, that nothing in the kit reads.
- **Options:** rename only the misread names; or rename the favorites too.
- **Reason:** the five favorites read right, and two of them (`road_width`, `leg_thickness_share`) are
  shared with the Fusion twin, so a change there breaks the pair. `road_width` was misread as the deck
  width, though its comment already says it is the spacing of the legs and the cables; the
  `leg_thickness_share` comment now says the share is capped.
- **Decision:** the Hidden names and the inner values are renamed (`tier_1_to_3_middle_bar_share`,
  `bracket_step_height_share`, `railing_height_share`, `sidewalk_height_share`, `fluted_height_share`,
  `hanger_thickness_share`, `pier_height`, `truss_panel`, `strut_panel_h`, `saddle_cover_h` and more);
  comments now say what each share is measured against; the two dead words are gone. The favorites
  keep their names. `check` ran again on the renamed file.

## 18. Short inner names get long ones; the saddle round gets an assert (2026-12-09 00:53, agent's call)

- **Context:** a clean audit of the demo (rule AUDIT) found inner names a fresh reader can't place:
  `ledge`, `tb_border`, `member`, `slab`, `cap`, `A`, `L`, `za`, `zb`, `du`. It also found that the
  saddle cover's round (1.28 cells) had no `assert` against the cover's size (rule SCAD-31).
- **Options:** leave the inner names, as they sit next to their comments; or rename them. For `ft`:
  rename it to something like `mm_per_ft`, or keep it.
- **Reason:** a name has to make sense where it is used, not only where it is set. `ft` stays: every
  use reads as a length in feet (`16 * ft`), and its comment says it is mm per foot of the real bridge.
- **Decision:** `ledge_h`, `panel_tb_border`, `truss_member_w`, `slab_h`, `step_h`, `across` and
  `along` in `leg_plan()`, `leg_across` in `portal_strut()`, `hole_top`, `hole_bottom`, `diag_half`.
  Renamed in code only, never in strings or comments. All three parts render the same before and
  after (towers 6548 triangles, 26044.774 mm³; deck 31180, 84926.808 mm³; cables 69680, 1975.2 mm³).
  A new `assert` stops the build if the saddle round grows past half the cover's width or past its
  height.

## 19. The flute depth is capped at 0.3 of the strut's thickness (2026-12-09 01:30, agent's call)

- **Context:** a run of 200 random sets (seed 9091) failed one: random 159, with the thinnest legs
  (leg share 0.03), wide flutes (spacing share 0.42) and deep ones (depth share 0.55). The towers
  stopped on the `assert` "the flutes cut through the portal strut". The flute depth follows the
  strut height, which follows the tower height; the strut's thickness along the bridge follows the
  leg width. With thin legs the flutes on the two faces met in the middle. The Fusion demo uses the
  same formula with no cap; its tests never drew this mix.
- **Options:** narrow the depth range; tie the depth to the strut's thickness instead of the flute
  spacing; or keep the depth as a share of the spacing and cap it.
- **Reason:** a cap keeps the sawtooth angle wherever there is room for it, and so changes nothing at
  the defaults (depth 0.40 mm, cap 1.12 mm). Narrowing the range would take away looks that work on
  thick legs.
- **Decision:** `flute_depth = min(flute_depth_share * flute_pitch, 0.3 * strut_along)`, so at least
  0.4 of the strut stays solid behind its two faces. The `assert` stays as a guard. Random 159 renders;
  the same 200 sets and 200 more on a new seed were run again (§ Tests in the README).

## 20. The road block and the balcony underside move a hair off the leg's faces (2026-12-09 01:50, agent's call)

- **Context:** an outside review exported the towers as binary STL, the kind slicers and most tools
  write. At 4 of 8 sizes (all lows, all highs and two mixes) the towers had 40 to 104 broken edges and
  16 to 48 flat triangles. The same towers as ASCII STL, the kit's default, were clean. Two spots:
  the road block's ends lay in the plane of the tier-2 leg's faces (both at half the tier's length),
  and the balcony's lower corner sat on the leg's outer face. Where those faces cross, OpenSCAD
  leaves two points 0.000000001 mm apart. ASCII keeps them apart; binary STL stores 32-bit numbers
  and merges them, and the triangles between them fall flat. The kit's mesh check rounds points to
  5 decimals, so it never saw this. (It does now: `mesh.py` also reads every part as a slicer would.)
- **Options:** pull the road block in by `eps`; push it out by `eps`; move the balcony corner off the
  face; or leave it and note that only ASCII STL is clean.
- **Reason:** pulling the block in made it worse (88 broken edges at the defaults), since its ends
  then sat a hair inside the leg's faces. Pushing it out buries the crossing inside the block. Moving
  the balcony's corner `eps` into the leg, along its own 45-degree line, keeps the shape. Both moves
  are 0.01 mm and don't show.
- **Decision:** the road block runs to `deck_end + eps` at each end, and the balcony underside ends at
  `xf + eps`, `eps` lower. The 8 review sizes are clean in binary and ASCII. 40 random sizes of the
  five favorites, 3 parts each, are clean in binary (120 builds).

## 21. Struts a hair longer, side cables drawn where they sit, a ball on each tower top (2026-12-09 14:40, agent's call)

- **Context:** the kit's parameter test now also puts each parameter at one end and the rest at the
  other (extremes, "corners"). 11 of those sets failed in binary STL. Towers: with the leg's middle
  bar at its low share, the bar rounds to exactly 5 cells, the same length as the struts and the
  brackets, so their end faces lay in one plane and left points 1e-9 mm apart. Cables, 14 sets with
  the span at its longest: the far side cable was the near one mirrored, so its ball at the far tower
  top landed 1e-13 mm off the main cable's ball. Once that was gone, two cable pieces meeting at a
  shallow angle on one ball still crossed under 1.2e-4 mm apart, and at y = 1800 that is the
  smallest step a 32-bit number can take, so binary STL merged them.
- **Options:** change the cell rounding; move the struts a hair; draw the cables as one swept tube;
  draw the far cable directly and put a wider ball where the cable bends.
- **Reason:** the struts grow by 0.02 mm (two `eps`), which no one sees, and no bar can land on their
  faces. A swept tube is a rewrite; a ball as wide as the hanger bands, where the cable rests on the
  saddle, takes both cable ends inside it and reads as the saddle's clamp.
- **Decision:** `strut_along = 5 * cell + 0.02`; the side cables are drawn at both ends without
  `mirror()`; a `band_d` ball sits at each tower top. The failing sets now have 0 merged triangles.

## 22. Sockets for the cable in the towers and the deck (2026-12-09 14:40, agent's call)

- **Context:** the kit now intersects each pair of parts where they sit in "all" (rule SCAD-7). The
  cables shared 7.3 mm³ with the deck, about 0.15 mm deep (the cable's ends in the anchor blocks,
  each hanger's foot `eps` into the railing), and 3.2 mm³ with the towers, about 0.26 mm deep (the
  cable on the saddles). Printed together, the slicer gives that space to one color; printed apart,
  the cable would not sit down.
- **Options:** cut sockets for the cable in the towers and the deck; cut the cable short at every
  face; leave it, since it is a display model not split for print.
- **Reason:** sockets keep the cable whole, and one module, `cable_ends()`, draws the pieces that
  sit in other parts, so the cable and its sockets are the same shape by construction.
- **Decision:** the towers and the deck cut `cable_ends()` out; the hangers start on the railing top.
  The parts now share under 0.01 mm³. The towers still stand `eps` into the deck (0.02 mm deep),
  which counts as touching.

## 23. A saddle block wider than the cable, and an open groove on top (2026-12-09 14:42, agent's call)

- **Context:** the night run after § 22 failed 3 random sets, tower height 544, 623 and 781: each
  tower came out in 5 pieces. The legs stop growing at `road_width / 1.4`, but the cable grows with
  the tower, so at those heights the cable (2.35 mm at 544) was wider than the saddle's top block
  (2.28 mm). Where the cable runs down from the tower top, its socket cut under the block's top
  corners and left them loose.
- **Options:** cap the cable at what the saddle holds; widen the block to fit the cable; stop cutting
  sockets in the towers.
- **Reason:** a thinner cable changes the look at every size; without sockets the cable and towers
  share space again (§ 22). A block always wider than the cable changes nothing at the defaults'
  look and only grows where it was too thin.
- **Decision:** the top block is at least the ball (`band_d`) plus a 0.4 mm wall each side, and the
  cover under it widens to match; the towers' socket opens upward into a groove, so nothing of the
  saddle sits over the cable. The towers are 2 pieces at 133, 150, 500, 544, 623 and 781, and at
  781 with the narrowest road and thinnest legs.

## 24. Say that the road clearance is capped, and give the saddle wall a range (2026-12-10, agent's call)

- **Context:** a clean audit found that `road_clearance` is capped at 0.6 of the room from the road
  to the leg tops (about 61 mm at towers 150), so on the default tower the slider's top half does
  nothing, and neither the help text nor this file said so. It also found `saddle_wall` (§ 23) with
  no range, so the parameter test moved it one step only.
- **Options:** narrow the slider; make the clearance a share of the tower; keep the slider and say it
  is capped.
- **Reason:** the cap is what keeps the four portal struts above the first one at every tower height;
  the slider's top end is still reached on tall towers (781 mm gives room for about 320 mm). The 0.6
  is the agent's choice, like the railing's cap, not from a source. A share would change what the
  favorite means.
- **Decision:** the help text says it is capped and where; `saddle_wall` gets a range of 0.2 to 1 mm.

## 25. Nothing less than the Fusion demo; the sidewalks round the legs are the balconies (2026-12-10, the person's call)

- **Context:** the person read § 11 as a missing feature and asked for a full match with the Fusion
  demo: this demo may never do less than it, and may give a slider a wider range.
- **What the check found:**
  - The Fusion demo's sidewalks round the legs are its balconies: its build script says "The
    sidewalks go round the legs on the balconies", and draws no other sidewalk there. This demo's
    balcony has the same shape and sizes (`balconies()`), so § 11 misread the Fusion demo and nothing
    was missing.
  - All 28 sliders of the Fusion demo's `RANGES` are here with the same ranges, and `saddle_wall` is
    one more. Some names are shorter here (§ 17).
  - The road clearance cap at 0.6 of the room is the Fusion demo's own formula for its first portal
    strut, not the agent's choice, as § 24 said.
  - Two caps here have no Fusion twin: the leg base (§ 5) and the flute depth (§ 19). Each acts only
    in a mix of slider ends that the Fusion demo's parameter test never tried (it tries each end alone,
    then all low and all high). How the Fusion build does in those mixes is not checked.
- **Decision:** § 11 is replaced: no new shape, and the README says where the sidewalks go round the
  legs. Any later change keeps every Fusion slider and range here.

## 26. The detail shares in optional groups by part (2026-12-10, the person's call)

- **Context:** the person looked at the bridge in the viewer's Customizer and asked for its values
  grouped: one tab and a long folded list was hard to read. On a published model nothing a person
  may tune should be hidden; the details should only read as optional.
- **Options:** keep § 6 (the 24 detail shares in Hidden); one "Details" tab; a tab per part of the
  bridge.
- **Reason:** a tab per part keeps each list short and says where a value acts. The five main sizes
  stay alone in the first tab, so § 6's worry (details crowding the favorites) no longer holds.
- **Decision:** tabs Bridge (the five main sizes), then Towers (optional) (leg tiers, balcony edge,
  saddle wall), Portal struts (optional) (8), Deck (optional) (10, side span and anchor included)
  and Cables (optional) (hanger thickness). The viewer shows them as one long list of folding
  groups: Bridge open, the optional ones shut until opened. Same values and ranges, so the model
  renders the same; each comment moved to the line above its value as the Customizer's help.
