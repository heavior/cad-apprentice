# Sources: Design for 3D printing

Where the rules in [rules/printing.md](../rules/printing.md) come from, and which rules each source
backs. The rules themselves don't link here or anywhere else; this file is for a person checking a
rule or updating it.

## Sources

- [Fillets vs chamfers for 3D printing](https://www.youtube.com/watch?v=XTvBOGgx48I): Maker's Muse video, a chamfer on the build-plate edge instead of a round, and rounds on vertical edges. Rule PRINT-1.

Read 2026-12-07 for rules PRINT-2, PRINT-5–8, PRINT-10, PRINT-13 and PRINT-17. Where a rule gives a number, at least one source
below gives it; where sources disagree, the rule takes the range most of them share.

Videos:

- [8 Essential Design Rules for Mass Production 3D Printing](https://www.youtube.com/watch?v=1n_R8shlGcs): Slant 3D, no text on the first layer, fat parts over pockets, flex instead of tight sizes. Rules PRINT-6, PRINT-7, PRINT-17.
- [How to Design a Print with Perfect Tolerance EVERY Time](https://www.youtube.com/watch?v=XKrDUnZCmQQ): Slant 3D, fits that don't depend on the printer, grip fins, lead-in chamfers. Rule PRINT-7.
- [The Correct Way to Design Holes for 3D Printing](https://www.youtube.com/watch?v=ip70-Tw6tBE): Slant 3D, sideways holes sag and split, hex holes, slots beside a hole. Rules PRINT-2, PRINT-7.
- [10x The Strength of Your 3D Prints](https://www.youtube.com/watch?v=9-7Ky6kjXkk): Slant 3D, layers along the hook, fewer holes along the layers. Rules PRINT-5, PRINT-8.
- [Stop Printing Flat: The 45 Degree Secret for Stronger Parts](https://www.youtube.com/watch?v=7aJ4dDyyf20): CNC Kitchen, 63 MPa flat against 31 MPa standing. Rule PRINT-5.
- [HELICOIL, Threaded Insert or Embedded Nut in 3D Prints?](https://www.youtube.com/watch?v=2wRc1KbEAU8): CNC Kitchen, heat-set inserts for parts taken apart often. Rule PRINT-8.
- [Don't make these 3D print design mistakes!](https://www.youtube.com/watch?v=KBkqJZ9JPc8): Maker's Muse, a pocketed box came out heavier, teardrop holes, exact holes vertical. Rules PRINT-2, PRINT-6.
- [3 Design Tips for Better 3D Printed Holes](https://www.youtube.com/watch?v=j6508J94VsA): Maker's Muse, a slot in a bore, flexing fingers, a tolerance gauge. Rule PRINT-7.
- [Designing Buckles, Clips and Snaps for 3D Printing](https://www.youtube.com/watch?v=tw4iP0luFVU): Maker's Muse, room to bend and a way to let go. Rule PRINT-13.
- [Designing STRONG parts: tips and tricks](https://www.youtube.com/watch?v=yP7_qZ_Mi78): Teaching Tech, low and wide parts, splitting a bracket, chamfered lead-ins. Rules PRINT-5, PRINT-7.
- [Stronger 3D Prints & Less Supports](https://www.youtube.com/watch?v=vRA776CtTw0): JanTec Engineering, flat up to 3 times stronger than standing. Rule PRINT-5.
- [A better way to add threads to your 3D prints](https://www.youtube.com/watch?v=HgEEtk85rAY): Made with Layers, printed threads only from M6, heat-set inserts. Rules PRINT-8, PRINT-10.

Guides and articles:

- [Modeling with 3D printing in mind](https://help.prusa3d.com/article/modeling-with-3d-printing-in-mind_164135): Prusa, line widths, load along the strong axis, chamfers that help parts slide together. Rules PRINT-5, PRINT-6, PRINT-7.
- [How to design parts for FDM 3D printing](https://www.hubs.com/knowledge-base/how-design-parts-fdm-3d-printing/): Hubs, bridges under 5 mm, holes vertical, pins under 5 mm weak, load in the layer plane. Rules PRINT-2, PRINT-5, PRINT-17.
- [How to design snap-fit joints](https://www.hubs.com/knowledge-base/how-design-snap-fit-joints-3d-printing/): Hubs, root round at least half the arm, width at least 5 mm, taper, not standing in Z, avoid PLA. Rule PRINT-13.
- [Design for FDM 3D printing](https://ultimaker.com/?p=4519): UltiMaker, bridges about 10 mm, strongest along the layers. Rules PRINT-2, PRINT-5.
- [FDM mini guide](https://www.xometry.com/blog/fdm-mini-guide): Xometry, load-bearing walls 1.2–1.5 mm, text at least 1 mm. Rules PRINT-6, PRINT-17.
- [Best practices for FDM 3D printing](https://machinedesign.com/3d-printing/best-practices-fdm-3d-printing): Machine Design, walls 1.2–1.5 mm, text at least 1 mm, holes in the XY plane. Rules PRINT-2, PRINT-6, PRINT-17.
- [How to design 3D models for printing](https://jlc3dp.com/blog/how-to-design-3d-models-for-printing): JLC3DP, walls 1.2 mm, holes up to 0.4 mm small, load in XY. Rules PRINT-5, PRINT-6, PRINT-7.
- [Design for additive manufacturing](https://jlc3dp.com/blog/design-for-additive-manufacturing): JLC3DP, bridges under about 10 mm, and a warning that the layer penalty differs by material. Rules PRINT-2, PRINT-5.
- [3D printing design guideline](https://jlc3dp.com/help/article/3d-printing-design-guideline): JLC3DP, text 1.0 mm deep and wide, posts at least 2 mm. Rule PRINT-17.
- [DfAM and metrology](https://dmccreary.github.io/3d-printing-course/chapters/11-dfam-and-metrology/): Dan McCreary's course, holes 0.2–0.5 mm small, walls 1.2–2.0 mm. Rules PRINT-6, PRINT-7.
- [Design for 3D-printing](https://blog.rahix.de/design-for-3d-printing/): Rahix, strength from walls, hex holes and crush ribs, engraved text sizes, snaps bent in the layer plane. Rules PRINT-5–7, PRINT-13, PRINT-17.
- [Printing a strong part](https://medesignlab.me.wisc.edu/?p=160): UW-Madison design lab, an axle on its side far stronger than standing. Rule PRINT-5.
- [The effect of extrusion width on strength](https://cnckitchen.com/blog/the-effect-of-extrusion-width-on-strength-and-quality-of-3d-prints): CNC Kitchen, more walls made hooks stronger. Rule PRINT-6.
- [Designing for 3D printing tolerances on the MK4 and XL](https://makerspace.uflib.ufl.edu/services/3dprocess/recommended-software-for-3d-printing/designing-for-3d-printing-tolerances-on-the-mk4-and-xl/): University of Florida makerspace, clearances by kind of fit, lead-in chamfers, flex over tight sizes. Rule PRINT-7.
- [Best practices for FDM printing](https://hackaday.com/2025/05/10/best-practices-for-fdm-printing): Hackaday, hex or square holes for press fits. Rule PRINT-7.
- [10 smart 3D printing tips](https://www.digikey.com/en/maker/blogs/2026/10-smart-3d-printing-tips-tolerances-holes-and-slicer-tricks): DigiKey, crush ribs, hex holes, grip fins, test only the fit. Rule PRINT-7.
- [Tolerancing prints](https://ftc-docs.firstinspires.org/manufacturing/3d_printing/designing_and_slicing/tolerancing/tolerancing.html): FIRST Tech Challenge, holes print small, a hole table in 0.1 mm steps. Rule PRINT-7.
- [3D printing tolerances explained](https://www.snapmaker.com/blog/3d-printing-tolerances): Snapmaker, holes print small, clearances by kind of fit, a gauge with 0.1–0.5 mm gaps. Rule PRINT-7.
- [Best clearance for 3D printed snap-fit clips](https://ca.qidi3d.com/blogs/print-lab/3d-printed-snap-fit-joints-clearance-guide): QIDI, clearances by material and a small gauge. Rule PRINT-7.
- [Tips & tricks for heat-set inserts](https://cnckitchen.com/blog/tips-and-tricks-for-heat-set-inserts): CNC Kitchen, blind hole about 1 mm deeper than the insert, straight bore, no chamfer. Rule PRINT-10.
- [Are our heat-set insert datasheets wrong?](https://cnckitchen.com/blog/are-our-heat-set-insert-datasheets-wrong): CNC Kitchen, printed holes about 0.25 mm small, 4.2 mm best for a 4.0 mm M3 spec. Rule PRINT-10.
- [Helicoils, threaded inserts and embedded nuts: strength](https://cnckitchen.com/blog/helicoils-threaded-insets-and-embedded-nuts-in-3d-prints-strength-amp-strength-assessment): CNC Kitchen, pull-out and torque by fastening, more plastic over a nut about twice as strong. Rules PRINT-8, PRINT-11.
- [Intro to FreeCAD part 4: heat-set inserts](https://www.digikey.com/en/maker/tutorials/2025/intro-to-freecad-part-4-how-to-use-heat-set-inserts): DigiKey, depth the insert plus at least 1 mm, wall at least 1.6 mm. Rule PRINT-10.
- [Heat-set inserts for 3D prints: hole sizing](https://qidi3d.com/blogs/guides/heat-set-inserts-3d-prints): QIDI, hole sizes from the insert data, depth the insert plus 1 mm. Rule PRINT-10.
- [How to 3D print snap-fit joints](https://www.wevolver.com/article/how-to-3d-print-snap-fit-joints): Wevolver, print snaps flat, round the root. Rule PRINT-13.
- [FDM design tips for stronger prints](https://www.wevolver.com/article/fdm-3d-printing-design-tips-best-practices-and-techniques-for-stronger-prints): Wevolver, raised and cut text sizes, bold plain fonts. Rule PRINT-17.
- [Top 5 design tips for 3D printing](https://www.onshape.com/en/resource-center/tech-tips/top-5-design-tips-for-3d-printing): Onshape, bold text, text sizes by face. Rule PRINT-17.
- [FDM rules of thumb](https://lab64.stanford.edu/hiddenoutdated-items/fdm-rules-of-thumb): Stanford Lab64, text at least 1 mm, holes and circles flat in XY. Rules PRINT-2, PRINT-17.
- [Design rules for 3D printing](https://www.core77.com/posts/74401/Design-Rules-for-3D-Printing): Core77, small features at least 2 mm, pins 3 mm. Rule PRINT-17.
- [Top 10 tips when designing your FDM part](https://www.amfg.ai/post/designing-for-fdm-3d-printing-top-10-tips): AMFG, pins and columns at least 2 mm. Rule PRINT-17.


Read 2026-12-07 for the joining rules, PRINT-8–16, and PRINT-7's per side or on the diameter. Makers'
own tests are counted once per maker; fastener makers' tables are for molded plastic, so a printed
part only takes them as the gauge's starting range.

Screws, inserts and nuts:

- [How do you assemble 3D-printed parts? Threads and screws](https://www.hubs.com/knowledge-base/how-assemble-3d-printed-parts-threaded-fasteners/): Protolabs Network (Hubs), boss wall at least the screw's diameter, nut pocket about 0.2 mm over. Rules PRINT-9, PRINT-11.
- [No need for inserts if you're prepared to use self-tappers](https://hackaday.com/2025/09/02/no-need-for-inserts-if-youre-prepared-to-use-self-tappers): Hackaday, screws straight into prints, M3 into a 3.0 mm hole, good for a handful of times. Rules PRINT-8, PRINT-9.
- [DELTA PT, a thread-former for plastics](https://www.bulten.com/media/b5eby1nc/deltapt-version-250422.pdf): Bulten, pilot hole 0.8 × d, about 2 × d deep, boss about 2 × d, counterbore at the mouth. Rule PRINT-9.
- [Self-tapping fasteners](https://media.boellhoff.com/files/pdf13/8705-self-tapping-fasteners-en.pdf): Böllhoff, pilot hole tables by plastic, a relief at the mouth, the hole deeper than the tip. Rule PRINT-9.
- [DELTA PT technology](https://semblex.com/EN/technologies/delta-pt/): Semblex, pilot hole 0.8 × d, larger for filled plastic. Rule PRINT-9.
- [Plastite 48-2 thread rolling screws](https://cdn2.shopify.com/s/files/1/0056/7856/3437/files/Stplastite.pdf): Kanebridge, pilot holes about 0.8 × d, larger in brittle plastic. Rule PRINT-9.
- [Plas-Fix 45 installation guide](https://www.trfastenings.com/Knowledge-Base/Fasteners-for-Plastic/Plas-Fix-45-installation): TR Fastenings, at least 2 × d deep, a chamfer on every pilot hole. Rule PRINT-9.
- [How to design the proper hole for heat and ultrasonic inserts](https://www.spirol.com/resources/white-papers/how-to-design-the-proper-hole-for-heat-ultrasonic-inserts/): SPIROL, straight bores, depth past the insert, boss 2–3 × the insert, the mating hole smaller than the insert's face. Rule PRINT-10.
- [How to select a threaded insert for your 3D printed assembly](https://www.spirol.com/assets/files/inserts-for-3d-printed-assemblies-us.pdf): SPIROL, heat-set inserts tested in printed PLA, PETG and PC, walls and infill around them. Rule PRINT-10.
- [Threaded inserts for 3D prints: cheap vs expensive](https://www.cnckitchen.com/blog/threaded-inserts-for-3d-prints-cheap-vs-expensive): CNC Kitchen, an M3 straight into a 2.7 mm hole in PLA held about as well as inserts in pull-out. Rules PRINT-8, PRINT-9.
- [A better way to add threads to your 3D prints](https://toms3d.org/2025/01/14/a-better-way-to-add-threads-to-your-3d-prints/): Thomas Sanladerer, coarse wood screws cut the outer walls, a nut slot runs to the nearest edge. Rules PRINT-9, PRINT-11.
- [How to design screw holes for 3D printing?](https://forum.bambulab.com/t/how-to-design-screw-holes-for-3d-printing/217352): Bambu Lab, printed pilot holes for BT3 self-tappers by direction (2.8–3.0 mm with the axis vertical, 2.40–2.55 mm in a side wall; the guide calls the side-wall hole "vertical"), peaked tops, about 2 × d deep. Rules PRINT-8, PRINT-9.
- [Working with screws](https://ftc-docs.firstinspires.org/manufacturing/3d_printing/designing_and_slicing/working_with_screws/working_with_screws.html): FIRST Tech Challenge, plastic threads wear fast, the load pulls an insert in, nuts sealed in by a pause. Rules PRINT-8, PRINT-10, PRINT-11.
- [How to choose the best fasteners for 3D printed parts](https://www.fictiv.com/articles/how-to-choose-the-best-fasteners-for-3d-printed-parts): Fictiv, self-tappers crack brittle prints, nut pockets 0.13–0.25 mm over, glue behind a nut. Rules PRINT-9, PRINT-11.
- [FDM design guide](https://www.stratasys.com/siteassets/sdm/content---website-storage/design-guides/dg_sdm_fdm_0725a.pdf): Stratasys Direct, ribs or gussets on bosses, 2 mm of wall beyond an insert. Rules PRINT-9, PRINT-10.
- [Support free: inverted counterbores](https://pantheondesign.atlassian.net/wiki/spaces/docs/pages/676069672/Support+Free+Inverted+Counterbores): Pantheon Design, bridge layers over a counterbore that faces the plate. Rules PRINT-2, PRINT-8.
- [How to add screw holes, heat-set inserts and nut traps to a 3D print](https://printago.io/guides/how-to-add-screw-holes-to-a-3d-print): Printago, ISO 273 clearance holes (M3 3.4 mm normal), insert holes 1 mm deeper, nut pockets. Rules PRINT-8, PRINT-10, PRINT-11.
- [M3 socket head cap screws and captive nuts in FDM prints](https://rsmith.mijnweb.site/3d-printing/m3-hexagon-socket-head-cap-screws-and-captive-nuts-in-3d-fdm-prints.html): Roland Smith, nut pockets a little over, the screw pulls the nut in. Rule PRINT-11.
- [Insert pause or custom G-code at layer](https://help.prusa3d.com/article/insert-pause-or-custom-g-code-at-layer_120490): Prusa, the pause comes before the chosen layer, and the part must sit below the nozzle. Rules PRINT-11, PRINT-16.
- [Are you getting your money's worth from threaded inserts?](https://hackaday.com/2019/12/12/are-you-getting-your-moneys-worth-from-threaded-inserts/): Hackaday on CNC Kitchen's test, a cheap press-in insert held less than a screw straight in. Rule PRINT-8.
- [Part interfaces](https://3dprinting.lbl.gov/3d-printing-knowledge-base/part-interfaces): LBL 3D printing knowledge base, printed M5 threads too small, insert holes grown until they work. Rules PRINT-8, PRINT-10.
- [3D printing threads and screws](https://www.sovol3d.com/blogs/news/3d-printing-threads-and-screws-how-to-design-reliable-fdm-fasteners): Sovol, printed threads only from M6, a 0.8–1.5 mm lead-in chamfer, say per side or total. Rules PRINT-7, PRINT-8.

Pins, splits and glue:

- [How to split and join large 3D prints](https://www.digikey.com/en/maker/blogs/2024/how-to-split-and-join-large-3d-prints): DigiKey, split even when it fits, the flat cut face on the bed, keyed joints, printed or bought pins. Rules PRINT-12, PRINT-14.
- [3D printing large models in multiple pieces](https://www.sovol3d.com/blogs/news/3d-printing-large-models-in-multiple-pieces-keys-glue-and-assembly-tips): Sovol, pins lying down with a flat, keyed cuts, glue area, scuff and clamp. Rules PRINT-12, PRINT-14, PRINT-15.
- [Split models and physical joining](https://ms-kb.msd.unimelb.edu.au/next-lab/3d-printing/key-techniques/split-models-rhino-3d-and-physical-joining): University of Melbourne Next Lab, why to split, filament pins for lining up. Rules PRINT-12, PRINT-14.
- [Designing interlocking joints for multi-part prints](https://industrialmonitordirect.com/blogs/knowledgebase/designing-interlocking-joints-for-multi-part-3d-prints-dowel-and-slot-connections): Industrial Monitor Direct, D-shaped pins, epoxy for gaps of 0.5 mm and up. Rules PRINT-12, PRINT-15.
- [Using dowels and connectors for large prints](https://forum.bambulab.com/t/using-dowels-and-connectors-for-large-prints/128276): Bambu Lab forum, pins printed lying down. Rule PRINT-12.
- [Cut tool](https://help.prusa3d.com/article/cut-tool_1779): Prusa, plug, dowel and dovetail connectors, the cut face placed down. Rule PRINT-14.
- [Alternatives to pins and holes for 3D printed assemblies](https://hackaday.com/2023/04/29/alternatives-to-pins-and-holes-for-3d-printed-assemblies): Hackaday on Slant 3D's video, fins in slots instead of round pins, chamfered pins and holes. Rules PRINT-12, PRINT-14.
- [Using filament in the guide holes](https://www.printablescenery.com/2025/09/05/using-filament-in-the-guide-holes/): Printable Scenery, 1.75 mm filament glued into 2 mm holes. Rule PRINT-12.
- [How to adapt dovetail and mortise-and-tenon joints for 3D printing](https://www.positioniseverything.net/how-to-adapt-dovetail-and-mortise-and-tenon-joints-for-3d-printing/): Position Is Everything, per side clearances, a test piece lying as the part will, an off-center key. Rules PRINT-7, PRINT-14.
- [3D printed hinges](https://www.snapmaker.com/blog/3d-printed-hinges/): Snapmaker, pins and hinges printed lying flat, filament as a pin. Rule PRINT-12.
- [How to fix loose hinge pivot points](https://qidi3d.com/en-br/blogs/print-lab/fix-loose-3d-printed-hinge-pivot-points): QIDI, pins lying down, hole oversize by material from a test. Rule PRINT-12.
- [Print-in-place hinge clearance](https://jlc3dp.com/blog/print-in-place-hinge): JLC3DP, a gap per side is half the gap on the diameter. Rule PRINT-7.
- [3D printed joint design](https://www.hp.com/us-en/printers/3d-printers/learning-center/3d-printed-joint-design.html): HP, for powder printing, keyed or dovetail joints for glued splits. Rule PRINT-14.
- [The ultimate guide to gluing and joining 3D prints](https://blog.prusa3d.com/the-ultimate-guide-to-gluing-and-joining-3d-prints_44908/): Prusa, pull tests of glues by plastic, CA weak to peeling, acetone for ABS and ASA, nothing dissolves PETG. Rule PRINT-15.
- [Comparing adhesives for gluing PETG prints](https://hackaday.com/2025/01/30/comparing-adhesives-for-gluing-petg-prints): Hackaday on a video test, CA held past the PETG, wood glue poor. Rule PRINT-15.
- [Stronger 3D prints: glue or carbon fiber?](https://hackaday.com/2019/12/28/stronger-3d-prints-glue-or-carbon-fiber): Hackaday on CNC Kitchen's test, thin CA strongest. Rule PRINT-15.
- [Best glue for PLA 3D printed parts](http://core-electronics.com.au/guides/best-glue-for-pla-3d-printed-ukulele.html): Core Electronics, CA beat solvent cement on PLA, faces sanded and clamped. Rule PRINT-15.

Magnets:

- [How to safely insert magnets into a print](https://forum.prusa3d.com/forum/how-do-i-print-this-printing-help/how-to-safely-insert-magnets-into-a-print): Prusa forum, a 10 mm magnet in a 10.1–10.2 mm pocket, a pause, a drop of CA. Rule PRINT-16.
- [Perfect flush magnet fit](https://forum.bambulab.com/t/perfect-flush-magnet-fit/205491): Bambu Lab forum, pocket 0.2 mm over, depth in whole layers, a chamfered rim, nothing above the top. Rule PRINT-16.
- [How to embed magnets in 3D prints](https://www.positioniseverything.net/how-to-embed-magnets-in-3d-prints-a-safe-pause-and-place-workflow/): Position Is Everything, measure the real magnet, pause before the closing layer, mark which side faces out. Rule PRINT-16.

Large threads:

Read 2026-12-10 for rule PRINT-18. Few sources test threads 25–150 mm across: the pitch, depth and
turns come from the bottle and jar standards as BOSL2 records them, and the clearance from guides
for smaller threads. Where a number in the rule is a conversion (threads per inch to mm, flank
angle from thread angle), it is worked out, not quoted.

- [bottlecaps.scad](https://github.com/BelfrySCAD/BOSL2/wiki/bottlecaps.scad): BOSL2, the "400", "410" and "415" bottle finishes (8 threads per inch from 18 to 24 mm, 6 from 28 to 77 mm, 5 from 83 to 120 mm, one to two turns), mason jars (4 and 5 per inch, 1.8 mm deep, about 370°), two- and three-start necks. The numbers come from the module's tables in the source code. Rule PRINT-18.
- [threading.scad](https://github.com/BelfrySCAD/BOSL2/wiki/threading.scad): BOSL2, a 90° thread "friendly for 3D printing", blunt starts, buttress, teardrop for sideways holes. Rule PRINT-18.
- [Modeling with 3D printing in mind](https://help.prusa3d.com/article/modeling-with-3d-printing-in-mind_164135): Prusa, overhangs to 45–60°, wall widths by perimeter count, a chamfer on the bottom edge. Rule PRINT-18.
- [Printing threads](https://forum.bambulab.com/t/printing-threads/78264): Bambu Lab forum, a slope flatter than 45° is trouble, a 50 mm bolt. Rule PRINT-18.
- [3D printing threads](https://blog.snapmaker.com/blog/3d-printing-threads/): Snapmaker, coarse trapezoid profiles, chamfers on both parts, print threads upright, 3–4 walls. Rule PRINT-18.
- [3D printing threads and screws](https://www.sovol3d.com/blogs/news/3d-printing-threads-and-screws-how-to-design-reliable-fdm-fasteners): Sovol, 0.10–0.20 mm per side, layers 1/6–1/8 of the pitch, 1.6–2.0 mm walls, chamfers 0.8–1.5 mm. No test data shown. Rule PRINT-18.
- [Threads](https://makersmakingchange.github.io/OpenAT_Design_Guide/Design_Elements_For_3D_Printed_Parts/Threads.html): OpenAT design guide, print upright or on the side with a quarter cut flat, trim the first turn. Rule PRINT-18.
- [FDM design guide](https://www.stratasys.com/siteassets/sdm/content---website-storage/design-guides/dg_sdm_fdm_0725a.pdf): Stratasys Direct, ACME threads with rounded roots and crests work well, a radius at the root against cracks, a short dog point. Rule PRINT-18.
- [Trapezoidal thread form](https://en.wikipedia.org/wiki/Trapezoidal_thread_form): Wikipedia, 30° trapezoid and 29° ACME, the standard pitch for each size. Rule PRINT-18.
- [Buttress thread](https://en.wikipedia.org/wiki/Buttress_thread): Wikipedia, a square face for a load from one side. Rule PRINT-18.
- [Torque testing 3D printed screws](https://hackaday.com/2024/12/03/torque-testing-3d-printed-screws): Hackaday, ten screws printed standing all broke along the layers; one printed lying down took about twice the twist. Rule PRINT-18.
- [Putting 3D printed screw threads to the test](https://hackaday.com/2023/11/10/putting-3d-printed-screw-threads-to-the-test): Hackaday, infill changes a printed thread's strength. Rule PRINT-18.
- [Printed metric nuts from ASA](https://www.mmscience.eu/journal/issues/june-2025/articles/analysis-of-3d-printed-metric-nuts-manufactured-by-the-mex-method-from-asa-material): MM Science Journal, nuts printed at a 45° tilt had the highest strength (abstract only read). Rule PRINT-18.
- [Thread tolerances on the MK3S](https://community.prusa3d.com/forum/original-prusa-i3-mk3s-mk3-how-do-i-print-this-printing-help/thread-tolerances-on-prusa-mk3s): Prusa forum, makers' clearances from about 0.1 mm to 1.3 mm on the diameter, coarse 2–3 mm pitch. Rule PRINT-18.
- [CustomThreads](https://github.com/BalzGuenat/CustomThreads): coarse printable thread profiles for Fusion, 8–50 mm, with offsets up to 0.8 mm. Rule PRINT-18.
- [Watertight enclosures and pressure tests](https://formlabs.com/eu/white-papers/3d-printing-watertight-enclosures-and-pressure-testing-results/): Formlabs, filament prints are not watertight, resin prints can be, O-ring grooves. Rule PRINT-18.
- [O-ring gland design](https://www.marcorubber.com/assets/site/userAssets/file/O-Ring_Gland_General_Design_Considerations02.pdf): Marco Rubber, face seal squeeze 20–30%, stretch 0–5% for any O-ring, softer rubber for rough faces. Rule PRINT-18.

Not loaded (blocked or seen only in search results), so no number comes from them: a Printables
wide-mouth mason jar thread, an Onshape forum lid that shook loose, Prusa's pages on elephant's foot
and the seam, all3dp.com and MakerWorld.

- [3D printed hinges: design rules and tolerances](https://www.snapmaker.com/blog/3d-printed-hinges/): Snapmaker, a pin of raw filament, a screw or a printed pin; 0.2–0.3 mm between pin and barrel; a hinge printed standing up snaps along its layers, so lay it flat. Rule PRINT-19.
- [Fix loose pivot points in 3D printed hinges](https://ca.qidi3d.com/blogs/print-lab/fix-loose-3d-printed-hinge-pivot-points): QIDI, a pivot hole about 0.1–0.4 mm over the pin by plastic (0.2 mm for ABS and ASA); ears printed standing up peel apart along their layers. Rule PRINT-19.
- [Snapping parts without breakage](https://hackaday.com/2022/11/11/oh-snap-3d-printing-snapping-parts-without-breakage): Hackaday, a printed snap is only as good as its print orientation and plastic (PLA stretches about 8% before it breaks, PETG 24%). Rules PRINT-13, PRINT-19.

## From practice

Rules PRINT-3 and PRINT-4, and PRINT-2's fixes other than the teardrop top, vertical holes and sacrificial layers, come from building designs with a person, so they have no outside source. Where a
rule gives a number from "once" or a named design, that was seen on that design. Rule PRINT-19's
crush rib, its 7 mm knuckles, its 2.5 mm ring wall, its 0.4 mm gap and its hinge test print come
from one hood hinge, printed and tested in December 2026.
