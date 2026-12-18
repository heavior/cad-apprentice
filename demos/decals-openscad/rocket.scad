// Decals demo: a model rocket, its markings (a roundel on each side, a number on a fin) drawn as
// decals in decals.json, not modelled (rule DESIGN-38). A display model, not a print.
// Axes: Z up along the body from its tail, X and Y across. Sizes in mm.

/* [Body] */
// Body length, tail to nose tip
body_length = 120; // [60:1:240]
// Body diameter
body_diameter = 24; // [12:1:60]
// Nose length, a share of the body length
nose_share = 0.3; // [0.15:0.05:0.5]

/* [Fins] */
// How far each fin reaches out from the body
fin_span = 18; // [8:1:40]
// Fin height along the body at its root
fin_root = 34; // [16:1:80]
// Fin thickness
fin_thickness = 2; // [1:0.5:4]

/* [Hidden] */
part = "all";      // which printable part: "all" or one of parts
parts = ["rocket"];
$color_only = "";  // "" = every color; set by the kit to export one filament at a time
$part_only = "";   // "" = every part; set by the kit to show one part where it sits in "all"

fins = 3;          // range 3:1:6  fins round the body
tip_share = 0.45;  // range 0.2:0.05:1  the fin's outer edge, a share of its root
$fa = 4; $fs = 0.4;

r = body_diameter / 2;
nose = nose_share * body_length;
tube = body_length - nose;
tip = tip_share * fin_root;
echo("WALL", "fin_thickness", fin_thickness);
assert(nose < body_length, "the nose is longer than the body");
assert(fin_root < tube, str("the fins (", fin_root, " mm) are longer than the tube (", tube, " mm)"));

// Paints its children in one filament color, or leaves them out when the kit exports another color.
module paint(c) if ($color_only == "" || $color_only == c) color(c) children();
// Shows its children when part is p, or when part is "all" (and the kit isn't asking for another part).
module in_part(p) if (part == p || (part == "all" && ($part_only == "" || $part_only == p))) children();

// The body: a tube with an ogive nose, as one turned profile.
module body() {
    steps = 24;   // fixed-ok: points along the nose curve, smooth enough at any size
    rotate_extrude() polygon(concat([[0, 0], [r, 0], [r, tube]],
        [for (i = [1:steps]) let(t = i / steps) [r * sqrt(1 - t * t), tube + nose * t]], [[0, body_length]]));
}

// One fin in the XZ plane along +X, swept back: root on the body, outer edge shorter and lower.
module fin() {
    rotate([90, 0, 0]) linear_extrude(fin_thickness, center = true)
        polygon([[r / 2, 0], [r + fin_span, 0], [r + fin_span, tip], [r / 2, fin_root]]);
}

in_part("rocket") paint("white") union() {
    body();
    for (i = [0:fins - 1]) rotate([0, 0, 360 / fins * i]) fin();
}
