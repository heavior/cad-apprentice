// Suspension bridge: two red towers with stepped legs and fluted portal struts, an open truss deck, two
// main cables with a hanger every 50 ft (scaled), side spans and anchor blocks. A display model, not a print.
// Axes: X across the road, centred. Y along the bridge: the first tower at y = 0, the second at
// main_span_length. Z up from the pier tops. Sizes in mm.
// Sizes in feet of the real bridge are scaled by ft (tower_height / 702): ../suspension-bridge/sources.md.
include <BOSL2/std.scad>

/* [Bridge] */
// Tower height, pier top to the top of the cable saddle (mm)
tower_height = 150; // [133:1:781]
// Road width: the tower legs and the main cables are this far apart, centre to centre (mm)
road_width = 19.2; // [16:0.2:100]
// Main span: tower centre to tower centre (mm)
main_span_length = 897; // [300:1:1800]
// Free height over the road inside each tower, up to the first strut (mm; capped at 0.6 of the room from the road to the leg tops, about 61 at the default tower height)
road_clearance = 27.3; // [10:0.1:150]
// Tower leg width across the road at its base, as a share of the tower height (capped so the legs fit the road)
leg_thickness_share = 0.045; // [0.03:0.005:0.085]

/* [Hidden] */
part = "all";      // which part: "all" or one of parts
parts = ["towers", "deck", "cables"];
colors = [["towers", ["red"]], ["deck", ["gray"]], ["cables", ["black"]]];
// towers: 2 towers. deck: main deck, 2 side decks each with its anchor block, 2 piers. cables: 2 cables,
// each with its hangers and bands.
pieces = [["towers", 2], ["deck", 5], ["cables", 2]];
$color_only = "";  // set by the kit when it exports one color; empty draws every color
$part_only = "";   // set by the kit when it pictures one part inside "all"; empty draws every part

side_span_share = 0.268;               // range 0.2:0.001:0.4  side span, tower centre to the outer end of its anchor block, as a share of the main span
tier_1_to_3_middle_bar_share = 0.6;    // range 0.4:0.05:0.8  leg tiers 1-3, cross-shaped in plan with 3 bars: the middle bar's length along the bridge, share of the tier length
tier_1_to_3_widest_bar_share = 0.27;   // range 0.15:0.01:0.4  leg tiers 1-3: the widest (shortest) bar's length along the bridge, share of the tier length
tier_4_widest_bar_share = 0.5;         // range 0.3:0.05:0.8  leg tier 4, cross-shaped with 2 bars: the widest bar's length along the bridge, share of the tier length
flute_spacing_share = 0.19;            // range 0.09:0.01:0.44  portal strut flutes: spacing, share of the strut height
flute_depth_share = 0.31;              // range 0.1:0.01:0.6  portal strut flutes: depth, share of the flute spacing
ledge_share = 0.09;                    // range 0.03:0.005:0.15  plain ledge along the top and bottom of a portal strut face, share of the strut height
fluted_height_share = 0.65;            // range 0.3:0.05:0.75  portal strut face: height of the fluted band, share of the face between the ledges, from the top
panel_side_border_share = 0.07;        // range 0.03:0.005:0.2  portal strut: plain border at each end of the recessed panel under the flutes, share of the strut height
panel_top_bottom_border_share = 0.045; // range 0.015:0.005:0.06  portal strut: plain border above and below the recessed panel, share of the strut height
bracket_step_height_share = 0.09;      // range 0.03:0.005:0.15  stepped bracket under each portal strut end: height of each of its 3 steps, share of the strut height
bracket_step_out_share = 0.67;         // range 0.2:0.01:0.8  stepped bracket: how far each step sticks out from the leg, share of the step height
balcony_edge_share = 0.28;             // range 0.1:0.01:0.7  balcony on each leg's outer face at road level: height of its upright outer edge, share of how far it sticks out
truss_bottom_bar_share = 0.15;         // range 0.08:0.01:0.2  deck truss bottom bar height, share of the truss depth
truss_member_share = 0.11;             // range 0.06:0.01:0.22  deck truss verticals and diagonals: width, share of the truss panel spacing
truss_wall_share = 0.15;               // range 0.08:0.01:0.37  deck side wall thickness across the road, share of the truss depth
slab_share = 0.19;                     // range 0.1:0.01:0.25  deck slab under the road: thickness, share of the truss depth
rib_height_share = 0.28;               // range 0.1:0.01:0.35  floor rib under the slab: depth, share of the truss depth
rib_along_share = 1;                   // range 0.5:0.1:2.5  floor rib thickness along the bridge, share of a truss vertical's width
railing_height_share = 0.8;            // range 0.4:0.05:2  railing: the deck side wall's top above the road, share of the slab thickness
sidewalk_height_share = 0.3;           // range 0.1:0.05:0.35  sidewalk: its top above the road, share of the slab thickness (stays under the railing)
anchor_length_share = 0.73;            // range 0.37:0.01:1.8  anchor block length along the bridge, share of the pier's (pier_along); capped at a quarter of the side span
hanger_thickness_share = 0.46;         // range 0.31:0.01:0.77  hanger thickness (square), share of the main cable diameter

// Scale and heights. Real elevations less the pier top (el. 44 ft): sources.md "Heights and spans",
// "Strut heights". The road at the anchor, the anchor top and the cable at the anchor are the Fusion
// demo's design choices.
ft = tower_height / 702;                     // mm per foot of the real bridge: the real tower is 702 ft, pier top to top
side_span = side_span_share * main_span_length;
// Leg width at the base. Capped twice: 1.4 legs fit across the road (Fusion demo), and 13 cells along
// (the leg at the road) fit in half a side span, so every mix of the ranges keeps a side deck.
leg_base = min(leg_thickness_share * tower_height, road_width / 1.4, side_span * 9 / 26);
cell = leg_base / 9;                         // one steel cell: the real legs are 9 cells across at the base
// The three plain struts below the road: the top of the lowest, then bottom and top of the other two.
pier_strut_top = 16 * ft;
middle_strut = [88 * ft, 100 * ft];
road_strut = [166 * ft, 181 * ft];
road_at_tower = 204.08 * ft;
road_at_middle = 222.7 * ft;
road_at_anchor = 174 * ft;
leg_top = 683 * ft;                          // top of the legs, under the saddles; tower_height is the saddle top
anchor_top = 216 * ft;                       // top of the anchor blocks
pier_height = 44 * ft;                       // the pier from its base to its top (z = 0)
// Above the road: the first strut road_clearance over the road (capped at 0.6 of the room), the rest
// keeping the real spacing from it to the leg top, 351 ft on the real bridge (sources.md "Strut heights").
strut1_bottom = road_at_tower + min(road_clearance, 0.6 * (leg_top - road_at_tower));
upper_ft = (leg_top - strut1_bottom) / 351;  // one foot above the first strut, squeezed or stretched to fit
portal = [[strut1_bottom, strut1_bottom + 32 * upper_ft], [strut1_bottom + 112 * upper_ft, strut1_bottom + 146 * upper_ft],
          [strut1_bottom + 224 * upper_ft, strut1_bottom + 256 * upper_ft], [strut1_bottom + 330 * upper_ft, leg_top]];
strut_h = portal[0][1] - portal[0][0];       // the strut face details are shares of it

// Legs: 5 tiers, 9 x 15 cells at the base to 3 x 7 at the top (sources.md "Towers"); the steps between
// are the Fusion demo's. Each tier ends at the top of a strut.
tier_across = cell * [9, 7.5, 6, 4.5, 3];
tier_along = cell * [15, 13, 11, 9, 7];
tier_top = [road_strut[1], portal[0][1], portal[1][1], portal[2][1], leg_top];
// Struts and bracing bars along the bridge: 5 cells (Fusion demo) plus a hair (0.02, two eps), so their
// faces never lie in the plane of a leg bar's end: the bars round to half cells, and a bar of exactly 5
// cells left points 1e-9 mm apart that a binary STL merges into broken edges (decision 21).
strut_along = 5 * cell + 0.02;               // fixed-ok: two eps, the hair above
brace_end = 3 * cell;                        // how far up (or down) the leg a bracing bar's end reaches past the strut (Fusion demo)

// Portal strut face details: shares of the strut height (Fusion demo, sources.md "Detail sizes").
flute_pitch = min(flute_spacing_share * strut_h, (road_width - tier_across[1]) / 3.2);
// Capped at 0.3 of the strut's thickness: the depth follows the tower height and the thickness the
// leg width, so thin legs with deep flutes would cut through from both faces (decision 19).
flute_depth = min(flute_depth_share * flute_pitch, 0.3 * strut_along);
ledge_h = ledge_share * strut_h;
side_border = panel_side_border_share * strut_h;
panel_tb_border = panel_top_bottom_border_share * strut_h;
bracket_step_h = bracket_step_height_share * strut_h;
bracket_step_out = min(bracket_step_out_share * bracket_step_h, (road_width - tier_across[1]) / 12);
balcony_out = 10 * ft;                       // 10 ft past the leg's outer face (sources.md "Detail sizes")
balcony_edge = balcony_edge_share * balcony_out;
saddle_cover_h = 3.25 * cell;                // saddle cover height on the leg top, in cells (Fusion demo)
saddle_round_r = 1.28 * cell;                // radius of the cover's rounded top edges
pier_across = road_width + 12 * cell;        // pier sizes: Fusion demo, a plinth
pier_along = 22 * cell;

// Deck (sources.md "Cables, hangers, deck"): truss 25 ft deep, a vertical every 25 ft, sidewalks 10 ft.
deck_depth = 25 * ft;
truss_panel = 25 * ft;                       // truss panel: the spacing of the verticals
truss_member_w = truss_member_share * truss_panel;
bottom_bar = truss_bottom_bar_share * deck_depth;
truss_wall = truss_wall_share * deck_depth;
slab_h = slab_share * deck_depth;
rib_h = rib_height_share * deck_depth;
rib_along = rib_along_share * truss_member_w;
sidewalk_h = sidewalk_height_share * slab_h;   // sidewalk top above the road
sidewalk_width = 10 * ft;

// Cables: 36 3/8 in across, centre at el. 276 ft at mid-span (sources.md); the bands are the Fusion demo's.
cable_d = 36.375 / 12 * ft;
cable_mid = 232 * ft;                        // cable centre at mid-span: el. 276 ft less the pier top's 44 ft
cable_anchor = 206 * ft;                     // cable centre where it enters the anchor block
hanger_d = hanger_thickness_share * cable_d;
band_len = 2 * cable_d;
band_d = 1.4 * cable_d;
// The saddle block the cable lies in: the ball plus a wall each side. The legs stop growing at
// road_width / 1.4 while the cable grows with the tower, so a tall tower on a narrow road had a block
// narrower than its cable, and the socket cut its top into loose slivers (decision 23).
saddle_wall = 0.4;                     // range 0.2:0.1:1  the saddle block's wall each side of the cable ball (mm)
saddle_top_across = max(tier_across[4] / 2, band_d + 2 * saddle_wall);  // fixed-ok: tier 5, the top
// The railing top above the road, capped at 0.6 of the room under the bands at mid-span so the middle hangers keep a length.
railing_h = min(railing_height_share * slab_h, 0.6 * (cable_mid - band_d / 2 - road_at_middle));

// Spans. The decks end on the faces of the leg at the road (tier 2).
anchor_len = min(anchor_length_share * pier_along, side_span / 4);
deck_end = tier_along[1] / 2;
main_half = (main_span_length - tier_along[1]) / 2;
arc_rise = road_at_middle - road_at_tower;
arc_r = (main_half * main_half + arc_rise * arc_rise) / (2 * arc_rise);
arc_centre = [main_span_length / 2, road_at_middle - arc_r];
arc_steps = 4 * ceil(main_half / truss_panel);
main_units = floor((main_half / truss_panel - 1) / 2) + 1;      // two-panel truss units each way from mid-span
main_ribs = floor((main_half - rib_along / 2) / truss_panel) + 1;  // floor ribs each way from mid-span, one per panel
side_run = side_span - anchor_len - deck_end;              // side deck, tower face to anchor face
side_units = floor(side_run / (4 * truss_panel)) + 1;            // two-panel units each way from the side deck middle
side_truss_panel = side_run / (4 * side_units - 2);              // panels stretched so whole units fill the side deck
side_slope = (road_at_tower - road_at_anchor) / side_run;
side_middle = -(deck_end + side_run / 2);
main_hangers = floor((main_span_length / 2 - (deck_end + truss_panel / 2)) / (2 * truss_panel)) + 1;
eps = 0.01;                                  // fixed-ok: a cut or a join reaches this far past a face
$fa = 6; $fs = 0.4;

// Each part's thin walls, logged when that part is rendered.
if (part == "cables" || part == "all") {
    echo("WALL", "hanger", hanger_d);
    echo("WALL", "cable band around the cable", (band_d - cable_d) / 2);
}
if (part == "deck" || part == "all") {
    echo("WALL", "deck side wall", truss_wall);
    echo("WALL", "deck truss vertical and diagonal", truss_member_w);
    echo("WALL", "deck slab", slab_h);
    echo("WALL", "deck truss bottom bar", bottom_bar);
    echo("WALL", "deck floor rib depth", rib_h);
    echo("WALL", "deck floor rib along the bridge", rib_along);
    echo("WALL", "sidewalk top above the road", sidewalk_h);
    echo("WALL", "railing top above the sidewalk", railing_h - sidewalk_h);
}
if (part == "towers" || part == "all") {
    echo("WALL", "portal strut behind its panels", strut_along - 2 * flute_depth);
    echo("WALL", "portal strut flute and panel depth", flute_depth);
    echo("WALL", "portal strut ledge", ledge_h);
    echo("WALL", "saddle wall beside the cable", (saddle_top_across - band_d) / 2);
    echo("WALL", "portal strut panel side border", side_border);
    echo("WALL", "portal strut panel top and bottom border", panel_tb_border);
    echo("WALL", "portal strut bracket step height", bracket_step_h);
    echo("WALL", "portal strut bracket step out", bracket_step_out);
    echo("WALL", "balcony upright edge", balcony_edge);
}
strut_panel_h = (strut_h - 2 * ledge_h) * (1 - fluted_height_share) - 2 * panel_tb_border;
hole_h = deck_depth - slab_h - eps - bottom_bar;
assert(side_run > 0, str("the side span (", side_span, " mm) is too short for the tower and the anchor block"));
assert(saddle_round_r < min(tier_across[4], tier_along[4]) / 2 && saddle_round_r < saddle_cover_h,  // fixed-ok: tier 5, the top
       str("the saddle cover's round (", saddle_round_r, " mm) is too big for the cover"));
assert(strut_panel_h > 0, str("the portal strut panel has no room (", strut_panel_h, " mm) under the flutes and ledges"));
assert(hole_room(truss_panel) > 0 && hole_room(side_truss_panel) > 0, "the truss diagonals close the truss holes");
assert(sidewalk_h < railing_h, str("the sidewalk (", sidewalk_h, " mm) rises above the railing top (", railing_h, " mm)"));
assert(main_units >= 1 && main_hangers >= 1, "the main span is too short for one truss unit and one hanger");
assert(strut_along > 2 * flute_depth, "the flutes cut through the portal strut");
assert(tower_height > leg_top + saddle_cover_h / 2, "the saddle block has no height");

// Paints its children in one filament color, or leaves them out when the kit exports another color.
module paint(c) if ($color_only == "" || $color_only == c) color(c) children();
// Shows its children when part is p, or when part is "all" (and the kit isn't asking for another part).
module in_part(p) if (part == p || (part == "all" && ($part_only == "" || $part_only == p))) children();

// The road surface height along the main span (an arc) and along the first side span (a straight slope).
function main_road_z(y) = arc_centre[1] + sqrt(arc_r * arc_r - (y - arc_centre[0]) * (y - arc_centre[0]));
function side_road_z(y) = road_at_tower + side_slope * (y + deck_end);
// The main cable's centre: a parabola over the main span, straight down to the anchor over a side span.
function cable_main_z(y) = cable_mid + (tower_height - cable_mid) * pow((y - main_span_length / 2) / (main_span_length / 2), 2);
function cable_main_slope(y) = 2 * (tower_height - cable_mid) * (y - main_span_length / 2) / pow(main_span_length / 2, 2);
// The side cable ends one cable width inside the anchor block's outer face, so its round end stays hidden.
cable_run = side_span - cable_d;
function cable_side_z(y) = tower_height + (tower_height - cable_anchor) * y / cable_run;
// Room left in a truss hole between a vertical and a diagonal, for panels p apart.
function hole_room(p) = p - truss_member_w / 2 - truss_member_w / 2 * sqrt(hole_h * hole_h + p * p) / hole_h;
// Rounds to half a cell, as the real legs are built of whole and half cells.
function half_cells(v) = floor(v / (cell / 2) + 0.5) * cell / 2;
// Points along the main deck arc at radius r, from one deck end to the other.
function arc_pts(r) = [for (i = [0:arc_steps]) let(a = asin(main_half / r) * (2 * i / arc_steps - 1))
                       arc_centre + r * [sin(a), cos(a)]];

// A block from corner lo to corner hi.
module box(lo, hi) translate(lo) cube(hi - lo, center = false);
// Its children and their mirror image across the plane through the origin with normal v.
module both_sides(v) { children(); mirror(v) children(); }
// A 2D shape drawn in (y, z), stood up and stretched across the road from x0, w wide.
module yz(x0, w) translate([x0, 0, 0]) rotate([90, 0, 90]) linear_extrude(w, center = false) children();
// A 2D shape drawn in (x, z), stood up and stretched along the bridge, centred on y = 0.
module xz(len) rotate([90, 0, 0]) linear_extrude(len, center = true) children();

// ---------- Towers ----------

// A leg tier's plan: a stepped cross, each bar one cell narrower across for each step out along
// (sources.md "Towers", Plate VI). The bar lengths round to half a cell.
module leg_plan(k) {
    across = tier_across[k];
    along = tier_along[k];
    if (k < 3) {         // fixed-ok: tiers 1 to 3 (9, 7.5 and 6 cells across) get 3 bars
        square([across - 4 * cell, along], center = true);
        square([across - 2 * cell, half_cells(tier_1_to_3_middle_bar_share * along)], center = true);
        square([across, half_cells(tier_1_to_3_widest_bar_share * along)], center = true);
    } else if (k == 3) { // fixed-ok: tier 4 (4.5 cells across) gets 2 bars
        square([across - 2 * cell, along], center = true);
        square([across, half_cells(tier_4_widest_bar_share * along)], center = true);
    } else square([across, along], center = true);
}

// One leg, centred on x = 0: each tier from the one below's top to its own, with a 45-degree step
// across the road at the top of each tier and a plain step along the bridge.
module leg() {
    for (k = [0:4]) {  // fixed-ok: the 5 tiers
        z0 = k == 0 ? 0 : tier_top[k - 1] - eps;
        translate([0, 0, z0]) linear_extrude(tier_top[k] - z0, center = false) leg_plan(k);
    }
    for (k = [0:3]) {  // fixed-ok: the 4 steps between tiers
        step_h = (tier_across[k] - tier_across[k + 1]) / 2;
        // The step sits a hair (eps) inside the tier below and the tier above on every side, so it never
        // shares a face or an edge with either of them.
        intersection() {
            translate([0, 0, tier_top[k] - eps]) linear_extrude(step_h + eps, center = false) offset(delta = -eps) intersection() {
                leg_plan(k);
                square([tier_across[k], tier_along[k + 1]], center = true);
            }
            xz(tier_along[k]) polygon([[-tier_across[k] / 2 + eps, tier_top[k] - eps], [tier_across[k] / 2 - eps, tier_top[k] - eps],
                                       [tier_across[k + 1] / 2 - eps, tier_top[k] + step_h], [-tier_across[k + 1] / 2 + eps, tier_top[k] + step_h]]);
        }
    }
}

// A plain strut from leg centre to leg centre.
module strut(z0, z1) box([-road_width / 2, -strut_along / 2, z0], [road_width / 2, strut_along / 2, z1]);

// Two crossing bars between a lower strut's top (z1) and an upper strut's bottom (z3).
module brace(z1, z3) both_sides([1, 0, 0]) xz(strut_along)
    polygon([[-road_width / 2, z1 - eps], [-road_width / 2, z1 + brace_end], [road_width / 2, z3 + eps], [road_width / 2, z3 - brace_end]]);

// A portal strut between legs leg_across wide: V-shaped flutes (a lit half and a shaded half each) in the upper
// band of both faces, a recessed panel below them, and a stepped bracket under each end.
module portal_strut(z0, z1, leg_across) {
    t = strut_along / 2;
    gap = road_width - leg_across;           // between the leg faces
    band = (z1 - z0 - 2 * ledge_h) * fluted_height_share;
    count = max(1, floor(gap / flute_pitch));
    w = gap / 2 - side_border;
    p0 = z0 + ledge_h + panel_tb_border;
    p1 = z1 - ledge_h - band - panel_tb_border;
    difference() {
        strut(z0, z1);
        both_sides([0, 1, 0]) {
            translate([0, 0, z1 - ledge_h - band]) linear_extrude(band, center = false)
                for (i = [0:count - 1]) let(x0 = (i - count / 2) * flute_pitch)
                    polygon([[x0, t + eps], [x0 + flute_pitch / 2, t - flute_depth], [x0 + flute_pitch, t + eps]]);
            if (p1 > p0 && w > 0) box([-w, t - flute_depth, p0], [w, t + eps, p1]);
        }
    }
    both_sides([1, 0, 0]) xz(strut_along) let(xc = -road_width / 2, xf = xc + leg_across / 2, o = bracket_step_out, h = bracket_step_h)
        polygon([[xc, z0 + eps], [xf + 3 * o, z0 + eps], [xf + 3 * o, z0 - h], [xf + 2 * o, z0 - h],
                 [xf + 2 * o, z0 - 2 * h], [xf + o, z0 - 2 * h], [xf + o, z0 - 3 * h], [xc, z0 - 3 * h]]);
}

// A balcony on each leg's outer face at road level, with an upright edge and a 45-degree underside.
// The underside ends a hair (eps) inside the leg, not on its face, for the same reason as the road
// block's ends (decision 20).
module balconies() both_sides([1, 0, 0]) xz(tier_along[1] - 2 * eps)  // a hair short of the leg's ends, so no faces meet edge to edge
    let(xc = -road_width / 2, xf = xc - tier_across[1] / 2, zr = road_at_tower, e = balcony_edge, o = balcony_out)
        polygon([[xc, zr], [xf - o, zr], [xf - o, zr - e], [xf + eps, zr - e - o - eps], [xc, zr - e - o - eps]]);

// The cable saddle on a leg top: a cover rounded along its top edges and a block on it, up to the tower top.
module saddle() {
    translate([0, 0, leg_top - eps])
        // A hair wider than the leg top, so its sides never lie in the same plane as the leg's sides. The
        // round has a fixed count of flat faces, so the cover is the same shape at every size and the
        // block always cuts its round in the same places (a size-dependent count broke it at one size).
        cuboid([max(tier_across[4], saddle_top_across) + 2 * eps, tier_along[4] + 2 * eps, saddle_cover_h + eps],  // fixed-ok: tier 5, the top
               rounding = saddle_round_r, edges = TOP, anchor = BOTTOM, $fn = 32);           // fixed-ok: 8 flat faces per quarter round, a mesh setting
    translate([0, 0, leg_top + saddle_cover_h / 2])
        cuboid([saddle_top_across, tier_along[4] / 2, tower_height - leg_top - saddle_cover_h / 2], anchor = BOTTOM);  // fixed-ok: tier 5
}

// One tower, centred on y = 0, standing on its pier top at z = 0.
module tower() render() {
    both_sides([1, 0, 0]) translate([road_width / 2, 0, 0]) { leg(); saddle(); }
    strut(0, pier_strut_top);
    strut(middle_strut[0], middle_strut[1]);
    strut(road_strut[0], road_strut[1]);
    brace(pier_strut_top, middle_strut[0]);
    brace(middle_strut[1], road_strut[0]);
    // The road through the tower, as long as the leg at the road so the decks end on it, plus a hair (eps)
    // at each end: flush ends lie in the plane of the leg's faces and leave points 1e-9 mm apart, which a
    // binary STL merges into broken edges (decision 20).
    box([-road_width / 2, -deck_end - eps, road_strut[1] - eps], [road_width / 2, deck_end + eps, road_at_tower]);
    for (k = [0:2]) portal_strut(portal[k][0], portal[k][1], tier_across[k + 1]);
    strut(portal[3][0], portal[3][1]);  // fixed-ok: list index: the 4th, plain strut
    balconies();
}

// ---------- Deck ----------

// The truss holes of one two-panel unit, centred on x = 0, with the road at y = 0: a vertical in the
// middle and at each end, diagonals from the middle top down to the ends. p is the panel spacing.
module truss_holes(p) {
    hole_top = -slab_h - eps;   // a hair under the slab, so the slab's underside and the hole tops don't share a face
    hole_bottom = -deck_depth + bottom_bar;
    h = hole_top - hole_bottom;
    diag_half = truss_member_w / 2 * sqrt(h * h + p * p) / h;   // half the diagonal's width, measured along the bridge
    both_sides([1, 0]) {
        polygon([[diag_half, hole_top], [p - truss_member_w / 2, hole_top], [p - truss_member_w / 2, hole_top - (p - truss_member_w / 2 - diag_half) * h / p]]);
        polygon([[truss_member_w / 2, hole_bottom], [p - diag_half, hole_bottom], [truss_member_w / 2, hole_top - (truss_member_w / 2 + diag_half) * h / p]]);
    }
}

// A floor rib under the slab at a panel point, centred on x = 0, with the road at y = 0.
module rib_profile() translate([-rib_along / 2, -slab_h - rib_h]) square([rib_along, rib_h + slab_h / 2], center = false);

// The deck's four layers across the road, from 2D (y, z) shapes: band(top, bottom) is the deck between two
// heights over the road, holes() the truss holes, ribs() the floor ribs.
module deck_layers() {
    inner = (road_width - truss_wall) / 2;
    both_sides([1, 0, 0]) {
        yz(inner, truss_wall) difference() { children(0); children(1); }            // side walls with the truss
        yz(inner - sidewalk_width, sidewalk_width + eps) children(2);                            // sidewalks
    }
    yz(-inner - eps, 2 * inner + 2 * eps) children(3);                               // fixed-ok: children index. slab, between the walls
    yz(-inner + eps, 2 * inner - 2 * eps) children(4);                               // fixed-ok: children index. floor ribs, short of the walls' truss holes
}

// Puts a 2D shape drawn with the road at y = 0 at arc length s from mid-span along the main deck.
module on_arc(s) translate(arc_centre) rotate(-s / arc_r * 180 / PI) translate([0, arc_r]) children();
module main_band(top, bottom) polygon(concat(arc_pts(arc_r + top), reverse(arc_pts(arc_r + bottom))));

module main_deck() render() deck_layers() {
    main_band(railing_h, -deck_depth);
    for (i = [1 - main_units:main_units - 1]) on_arc(2 * i * truss_panel) truss_holes(truss_panel);
    main_band(sidewalk_h, -slab_h / 2);
    main_band(0, -slab_h);
    for (i = [1 - main_ribs:main_ribs - 1]) on_arc(i * truss_panel) rib_profile();
}

// The first side deck, drawn flat with the road at z = 0 and then sloped: its verticals stay upright.
// It runs a little into the anchor block so the two join.
module side_deck() {
    y1 = -side_span + anchor_len - anchor_len / 4;
    flat = function(top, bottom) [[y1, bottom], [-deck_end, bottom], [-deck_end, top], [y1, top]];
    multmatrix([[1, 0, 0, 0], [0, 1, 0, 0], [0, side_slope, 1, side_road_z(0)], [0, 0, 0, 1]])
        deck_layers() {
            polygon(flat(railing_h, -deck_depth));
            for (j = [1 - side_units:side_units - 1]) translate([side_middle + 2 * j * side_truss_panel, 0]) truss_holes(side_truss_panel);
            polygon(flat(sidewalk_h, -slab_h / 2));
            polygon(flat(0, -slab_h));
            for (k = [2 - 2 * side_units:2 * side_units - 2]) translate([side_middle + k * side_truss_panel, 0]) rib_profile();
        }
}

// The first side span's deck and anchor block, as one piece.
module side_end() render() {
    side_deck();
    box([-pier_across / 2, -side_span, -pier_height], [pier_across / 2, -side_span + anchor_len, anchor_top]);
}

module pier() box([-pier_across / 2, -pier_along / 2, -pier_height], [pier_across / 2, pier_along / 2, 0]);

// Mirrors its children from the first tower's end of the bridge to the second's.
module far_end() translate([0, main_span_length, 0]) mirror([0, 1, 0]) children();

// ---------- Cables ----------

// Hangers along the bridge: [y, cable centre z, cable slope, railing lip top z].
main_hanger_rows = [for (k = [1 - main_hangers:main_hangers - 1]) let(y = main_span_length / 2 + 2 * k * truss_panel)
                    [y, cable_main_z(y), cable_main_slope(y), main_road_z(y) + railing_h]];
side_hanger_rows = [for (k = [1 - side_units:side_units - 1]) let(y = side_middle + 2 * k * side_truss_panel)
                    [y, cable_side_z(y), (tower_height - cable_anchor) / cable_run, side_road_z(y) + railing_h]];

// A round cable through the points, as hulls of balls.
module cable_line(pts) for (i = [0:len(pts) - 2]) hull() {
    translate(pts[i]) sphere(d = cable_d);
    translate(pts[i + 1]) sphere(d = cable_d);
}

// A hanger from the railing lip up to the cable, with a band round the cable at its top.
module hanger(row) {
    // From the railing top, not a hair into it: the railing is another part, and parts never share space (rule SCAD-7).
    box([-hanger_d / 2, row[0] - hanger_d / 2, row[3]], [hanger_d / 2, row[0] + hanger_d / 2, row[1]]);  // fixed-ok: list index into a hanger row
    translate([0, row[0], row[1]]) rotate([atan(row[2]) - 90, 0, 0]) cylinder(d = band_d, h = band_len, center = true);
}

// The first side span's hangers and bands; the cable itself is in cable().
module side_hangers() for (row = side_hanger_rows) hanger(row);

// The cable pieces that sit in the towers and the anchor blocks: the side cables, the main cable's first
// and last pieces, and a band-wide ball where the cable bends over each tower top. The towers and the deck
// cut these out as sockets, so the parts touch without sharing space (rule SCAD-7, decision 22). The side
// cables are drawn where they sit, not mirrored: a mirrored ball at the far tower top lands 1e-13 mm off
// the main cable's ball, and a binary STL merges those points into broken edges. The ball is wider than
// the cable because two cable pieces meeting at a shallow angle on one ball cross so close that float32
// points at the far tower merge; the wider ball takes both ends inside it (decision 21).
module cable_ends() {
    $fs = cable_d / 6;
    first = main_hanger_rows[0];
    last = main_hanger_rows[len(main_hanger_rows) - 1];
    cable_line([[0, -cable_run, cable_anchor], [0, 0, tower_height], [0, first[0], first[1]]]);  // fixed-ok: list index into a hanger row
    cable_line([[0, last[0], last[1]], [0, main_span_length, tower_height],  // fixed-ok: list index into a hanger row
                [0, main_span_length + cable_run, cable_anchor]]);
    for (y = [0, main_span_length]) translate([0, y, tower_height]) sphere(d = band_d);
}

// The towers' socket: cable_ends() opened upward by band_d, a groove the cable lies in, so no corner of
// the saddle is left above the cable where it runs down from the tower top (decision 23). The deck keeps
// the closed socket: nothing of it sits above the cable.
module tower_sockets() {
    $fs = cable_d / 6;
    up = [0, 0, band_d];
    first = main_hanger_rows[0];
    last = main_hanger_rows[len(main_hanger_rows) - 1];
    ends = [[[0, -cable_run, cable_anchor], [0, 0, tower_height], [0, first[0], first[1]]],  // fixed-ok: list index into a hanger row
            [[0, last[0], last[1]], [0, main_span_length, tower_height],  // fixed-ok: list index into a hanger row
             [0, main_span_length + cable_run, cable_anchor]]];
    for (pts = ends, i = [0:len(pts) - 2]) hull()
        for (q = [pts[i], pts[i + 1]], z = [0, 1]) translate(q + z * up) sphere(d = cable_d);
    for (y = [0, main_span_length], z = [0, 1]) hull() translate([0, y, tower_height] + z * up) sphere(d = band_d);
}

// Both cables where they sit: x = 0 moved out to each side of the road.
module cable_places() both_sides([1, 0, 0]) translate([road_width / 2, 0, 0]) children();

// One main cable at x = 0, with its hangers and bands, from anchor to anchor.
module cable() render() {
    $fs = cable_d / 6;
    // Straight from band to band, as a real cable runs: every hanger top sits on a corner of the line.
    cable_line(concat([[0, 0, tower_height]], [for (row = main_hanger_rows) [0, row[0], row[1]]],  // fixed-ok: list index into a hanger row
                      [[0, main_span_length, tower_height]]));
    for (row = main_hanger_rows) hanger(row);
    cable_ends();
    side_hangers();
    far_end() side_hangers();
}

// Every part where it sits on the bridge.
in_part("towers") paint("red") difference() {
    union() {
        tower();
        translate([0, main_span_length, 0]) tower();
    }
    cable_places() tower_sockets();
}
in_part("deck") paint("gray") difference() {
    union() {
        main_deck();
        side_end();
        far_end() side_end();
        pier();
        translate([0, main_span_length, 0]) pier();
    }
    cable_places() cable_ends();
}
in_part("cables") paint("black") cable_places() cable();
