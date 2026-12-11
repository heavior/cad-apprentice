// A starting file for an OpenSCAD design (openscad/rules.md). A small box with a lid and a red stripe:
// copy it, rename it, and replace the parts with your own.
// Axes: X across the front, Y away from you, Z up from the build plate. Sizes in mm.
// Plain OpenSCAD, no library: add include <BOSL2/std.scad> only when a shape needs it (rule SCAD-23).

/* [Size] */
// Outside width of the box, left to right
width = 60; // [30:5:120]
// Outside depth of the box, front to back
depth = 40; // [30:5:100]
// Outside height of the box without its lid
height = 30; // [15:1:80]

/* [Look] */
// Corner shape of the box
corners = "round"; // [round, sharp]
// A red stripe around the box
stripe = "yes"; // [yes, no]

/* [Fit] */
// Space on each side between the lid's lip and the box, mm. Starts at 0, the true size: set it from a test print on your printer
fit_gap = 0; // [0:0.05:0.4]

/* [Hidden] */
part = "all";      // which printable part: "all" or one of parts
parts = ["box", "lid"];
colors = [["box", ["white", "red"]], ["lid", ["white"]]];
$color_only = "";  // "" = every color; set by the kit to export one filament at a time
$part_only = "";   // "" = every part; set by the kit to show one part where it sits in "all"

wall = 2;              // range 1.2:0.4:4  side and floor thickness, mm
lid_thickness = 2;     // range 1.2:0.4:4  thickness of the lid's top plate, mm
lid_lip = 4;           // range 2:1:8  how far the lid's lip reaches into the box, mm
corner_share = 0.15;   // range 0:0.05:0.3  corner rounding as a share of the shorter side
stripe_share = 0.15;   // range 0.05:0.05:0.3  stripe height as a share of the box height
part_gap = 10;         // range 5:5:30  space between the box and the lid in the "all" view, mm

// Sizes worked out from the ones above.
rounding = corners == "round" ? corner_share * min(width, depth) : 0;
stripe_h = stripe_share * height;
lip_wall = wall - fit_gap;                  // the lid lip's own thickness
plate_chamfer = min(0.6, wall / 2);         // 45 degrees at the build plate (rule PRINT-1). fixed-ok: 0.6 mm is about two layers, a design choice
lead_in = min(0.6, lip_wall / 2);           // 45 degrees on the lip's top edge so the lid finds the box. fixed-ok: same choice
eps = 0.01;                                 // fixed-ok: a cut reaches this far past a face so it cuts cleanly
$fa = 6; $fs = 0.4;   // smooth enough to print, quick to render (rule SCAD-13)

// Each thin wall the design makes, for the thin-wall check (rule SCAD-16). A wall that only one part
// has can be echoed inside that part's module instead, and the log then names that part.
echo("WALL", "wall", wall);
echo("WALL", "lid_thickness", lid_thickness);
echo("WALL", "lid lip", lip_wall);
if (stripe == "yes") {
    echo("WALL", "red stripe", wall / 2);
    echo("WALL", "white behind the stripe", wall / 2);
}
assert(min(width, depth) > 4 * wall + 2, str("the box (", min(width, depth), " mm) is too small for walls of ", wall, " mm"));
assert(rounding <= min(width, depth) / 2, str("corners (", rounding, " mm) rounder than half the box"));
assert(stripe_h < height - 2 * plate_chamfer, str("the stripe (", stripe_h, " mm) is taller than the box"));
assert(fit_gap < wall / 2, str("fit_gap (", fit_gap, " mm) leaves the lip thinner than half the wall"));

// Paints its children in one filament color, or leaves them out when the kit exports another color.
module paint(c) if ($color_only == "" || $color_only == c) color(c) children();
// Shows its children when part is p, or when part is "all" (and the kit isn't asking for another part).
module in_part(p) if (part == p || (part == "all" && ($part_only == "" || $part_only == p))) children();

// A w x d rectangle with corners rounded by r, centered on the origin (2D).
module rounded_rect(w, d, r) {
    rr = min(max(r, 0), min(w, d) / 2 - eps);
    if (rr > 0) offset(r = rr) square([w - 2 * rr, d - 2 * rr], center = true);
    else square([w, d], center = true);
}

// A block w x d x h with corners rounded by r on its upright edges, centered on the Z axis, standing on z = 0.
// bottom and top cut a 45 degree chamfer of that size round the bottom or top edge.
module shell(w, d, h, r, bottom = 0, top = 0) {
    hull() {
        if (bottom > 0) linear_extrude(eps, center = false) rounded_rect(w - 2 * bottom, d - 2 * bottom, r - bottom);
        translate([0, 0, bottom]) linear_extrude(h - bottom - top, center = false) rounded_rect(w, d, r);
        if (top > 0) translate([0, 0, h - eps]) linear_extrude(eps, center = false) rounded_rect(w - 2 * top, d - 2 * top, r - top);
    }
}

// The ring the stripe sits in: the outer half of the side wall over the stripe's height.
module stripe_ring() {
    difference() {
        translate([0, 0, -eps]) shell(width + 2, depth + 2, stripe_h + 2 * eps, rounding + 1);
        translate([0, 0, -2 * eps]) shell(width - wall, depth - wall, stripe_h + 4 * eps, rounding - wall / 2);
    }
}

// The box: walls and floor in white, a red band around its outside.
module box() {
    band_z = (height - stripe_h) / 2;
    paint("white") difference() {
        shell(width, depth, height, rounding, bottom = plate_chamfer);
        translate([0, 0, wall]) shell(width - 2 * wall, depth - 2 * wall, height, rounding - wall);
        if (stripe == "yes") translate([0, 0, band_z]) stripe_ring();
    }
    if (stripe == "yes") paint("red") translate([0, 0, band_z]) intersection() {
        shell(width, depth, stripe_h, rounding);
        stripe_ring();
    }
}

// The lid, printed top down: a plate with a lip that fits inside the box.
module lid() {
    lip_w = width - 2 * wall - 2 * fit_gap;
    lip_d = depth - 2 * wall - 2 * fit_gap;
    lip_r = rounding - wall - fit_gap;
    paint("white") difference() {
        union() {
            shell(width, depth, lid_thickness, rounding, bottom = plate_chamfer);
            translate([0, 0, lid_thickness - eps]) shell(lip_w, lip_d, lid_lip + eps, lip_r, top = lead_in);
        }
        translate([0, 0, lid_thickness]) shell(lip_w - 2 * lip_wall, lip_d - 2 * lip_wall, lid_lip + 1, lip_r - lip_wall);
    }
}

// Each part where it prints; "all" lays them side by side, along the shorter side so the view stays small.
in_part("box") box();
in_part("lid")
    if (part != "all") lid();
    else if (width <= depth) translate([width + part_gap, 0, 0]) lid();
    else translate([0, depth + part_gap, 0]) lid();
