// A starting file for an OpenSCAD design (openscad/rules.md). A small box with a lid and a red stripe:
// copy it, rename it, and replace the parts with your own.
// Axes: X across the front, Y away from you, Z up from the build plate. Sizes in mm.
include <BOSL2/std.scad>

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

/* [Hidden] */
part = "all";      // which printable part: "all" or one of parts
parts = ["box", "lid"];
colors = [["box", ["white", "red"]], ["lid", ["white"]]];
$color_only = "";  // "" = every color; set by the kit to export one filament at a time
$part_only = "";   // "" = every part; set by the kit to show one part where it sits in "all"

wall = 2;              // range 1.2:0.4:4  side and floor thickness, mm. wall
lid_thickness = 2;     // range 1.2:0.4:4  thickness of the lid's top plate, mm. wall
lid_lip = 4;           // range 2:1:8  how far the lid's lip reaches into the box, mm
fit_gap = 0.2;         // range 0.1:0.05:0.4  gap between the lip and the box wall, mm
corner_share = 0.15;   // range 0:0.05:0.3  corner rounding as a share of the shorter side
stripe_share = 0.15;   // range 0.05:0.05:0.3  stripe height as a share of the box height
part_gap = 10;         // range 5:5:30  space between the box and the lid in the "all" view, mm

// Sizes worked out from the ones above.
rounding = corners == "round" ? corner_share * min(width, depth) : 0;
stripe_h = stripe_share * height;
bottom_chamfer = min(0.6, wall / 2);  // keeps the first layer from spreading (rule PRINT-1)
$fa = 6; $fs = 0.4;   // smooth enough to print, quick to render (rule SCAD-12)

echo("WALL", "wall", wall);
echo("WALL", "lid_thickness", lid_thickness);
echo("WALL", "lid lip", wall - fit_gap);
assert(rounding < min(width, depth) / 2 - wall, "corners rounder than the box is wide");
assert(stripe_h < height - 2 * bottom_chamfer, "the stripe is taller than the box");

// Paints its children in one filament color, or leaves them out when the kit exports another color.
module paint(c) if ($color_only == "" || $color_only == c) color(c) children();
// Shows its children when part is p, or when part is "all" (and the kit isn't asking for another part).
module in_part(p) if (part == p || (part == "all" && ($part_only == "" || $part_only == p))) children();

// The outside shape of the box, rounded on its upright edges, chamfered at the build plate.
module shell(w, d, h) {
    cuboid([w, d, h], rounding = rounding, edges = "Z", anchor = BOT);
}

// The box: walls and floor in white, a red band around its outside.
module box() {
    band_z = (height - stripe_h) / 2;
    paint("white") difference() {
        shell(width, depth, height);
        up(wall) shell(width - 2 * wall, depth - 2 * wall, height);
        if (stripe == "yes") up(band_z) difference() {
            shell(width + 1, depth + 1, stripe_h);
            down(1) shell(width - wall, depth - wall, stripe_h + 2);
        }
    }
    if (stripe == "yes") paint("red") up(band_z) intersection() {
        shell(width, depth, stripe_h);
        difference() {
            shell(width + 1, depth + 1, stripe_h);
            down(1) shell(width - wall, depth - wall, stripe_h + 2);
        }
    }
}

// The lid, printed top down: a plate with a lip that fits inside the box.
module lid() {
    paint("white") {
        shell(width, depth, lid_thickness);
        up(lid_thickness - 0.01) difference() {
            shell(width - 2 * wall - 2 * fit_gap, depth - 2 * wall - 2 * fit_gap, lid_lip);
            shell(width - 4 * wall, depth - 4 * wall, lid_lip + 1);
        }
    }
}

// Each part where it prints; "all" lays them side by side.
in_part("box") box();
in_part("lid") right(part == "all" ? width + part_gap : 0) lid();
