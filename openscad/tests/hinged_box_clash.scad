// The kit's test of joints (rule SCAD-34): the template's box assembled, with every kind of joint in
// Variant: the stay arm has a stop that the lid hits only near lid_angle 110 (a clash at an end pose).
// small. A lid on a hinge with a stay arm that follows it and a knob on top; a drawer on a slide with
// a handle; two doors over the drawer, the right one following the left. Used by the tests only.
// Axes: X across the front, Y away from you, Z up. Sizes in mm.

/* [Moving parts] */
// How far the lid is open, degrees
lid_angle = 0; // [0:110]
// How far the knob on the lid is turned, degrees
knob_angle = 0; // [0:90]
// How far the drawer is pulled out, mm
drawer_slide = 0; // [0:35]
// How far the doors over the drawer are open, degrees
flap_angle = 0; // [0:90]

/* [Size] */
// Outside width of the box, left to right
width = 60; // [50:5:90]
// Outside depth of the box, front to back
depth = 40; // [40:5:70]
// Outside height of the box without its lid
height = 30; // [30:1:50]

/* [Fit] */
// How far the lid's lip presses into the box's front wall, so the lid snaps shut, mm
squeeze = 0.2; // [0.1:0.05:0.3]

/* [Hidden] */
part = "all";      // which printable part: "all" or one of parts
parts = ["box", "lid", "stay", "knob", "drawer", "handle", "door_l", "door_r"];
colors = [["box", ["white"]], ["lid", ["white"]], ["stay", ["white"]], ["knob", ["red"]],
          ["drawer", ["white"]], ["handle", ["red"]], ["door_l", ["white"]], ["door_r", ["white"]]];
$color_only = "";  // "" = every color; set by the kit to export one filament at a time
$part_only = "";   // "" = every part; set by the kit to show one part where it sits in "all"

wall = 2;          // range 2:0.5:3  side and floor thickness, mm
lid_t = 2;         // range 2:0.5:3  the lid's plate, mm
lip = 4;           // range 3:1:6  how far the lid's lip reaches into the box, mm
gap = 0.5;         // range 0.3:0.1:1  room around each moving part, mm
drawer_w = 32;     // range 24:2:36  the drawer, left to right, mm
drawer_d = 30;     // range 20:2:30  the drawer, front to back, mm
drawer_h = 11;     // range 8:1:12  the drawer's height, mm
drawer_t = 1.5;    // range 1.2:0.1:2  the drawer's walls, mm
handle_l = 4;      // range 3:1:6  how far the handle stands out, mm
door_t = 1.5;      // range 1.2:0.1:2  the doors' thickness, mm
arm_l = 20;        // range 15:1:25  the stay arm's length, mm
arm_t = 2;         // range 2:0.5:3  the stay arm's thickness, mm
knob_l = 12;       // range 8:1:16  the knob's bar, mm
knob_h = 3;        // range 2:1:5  the knob's height, mm
handle_w = 12;     // range 8:1:16  the handle, left to right, mm
eps = 0.01;        // fixed-ok: a cut reaches this far past a face so it cuts cleanly
$fa = 6; $fs = 0.4;

echo("WALL", "wall", wall);
echo("WALL", "lid plate", lid_t);
echo("WALL", "drawer", drawer_t);
echo("WALL", "door", door_t);
echo("FIT", "lid", "box", squeeze);

// Where things sit, worked out from the sizes.
hole_w = drawer_w + 2 * gap;                      // the opening in the box's front for the drawer
hole_z = wall + gap;                              // its bottom
hole_h = drawer_h + 2 * gap;
front = -depth / 2;                               // the box's front face
door_y = front - handle_l - 2 * gap - door_t / 2; // the doors' middle plane, clear of the handle
hinge_x = hole_w / 2 + 2 * wall;                  // the doors' hinges, either side of the middle
arm_x = width / 2 + gap + arm_t / 2;              // the stay arm's middle, beside the box's right side
arm_pivot = [arm_x, depth / 2 - 6, height - 6];   // fixed-ok: where the arm's pin sits, back and down from the top corner

// The drawer pulled out to where it collides with the doors shut. The real box never sits so: the
// doors open first (the gear-and-door case, rule SCAD-34).
echo("NOT_TOGETHER", "drawer_slide", [1, 35], "flap_angle", [0, 80]);

// Joints: paste this whole block into a design with moving parts, after its Hidden tab's values, in
// place of its in_part() module (rule SCAD-34). Keep it word for word: the lint checks the copy.
// hinge() turns its children, slide() moves them; each names the driver parameter that moves it.
/* [Hidden] */
$unposed = false;   // set by the kit: draw moving parts at their zero pose
$drivers = [];      // set by the kit: [["driver", min, max], ...]
$joint = "";        // the joint the children hang on, for in_part()
$part_skip = [];    // set by the kit: parts "all" leaves out, for the still check

// Shows its children when part is p, or when part is "all" (and the kit isn't asking for another part
// nor leaving this one out), and tells the kit which joint the part hangs on.
module in_part(p) if (part == p || (part == "all" && ($part_only == "" || $part_only == p)
                                    && len([for (q = $part_skip) if (q == p) q]) == 0)) {
    echo("ON_JOINT", p, $joint);
    children();
}

// Turns its children about axis through pivot. With no angle it is its driver's driving joint and
// turns by t degrees; with angle, a function, it follows the driver and turns by angle(t).
module hinge(name, axis, pivot, by, t, angle = undef) {
    a = is_undef(angle) ? t : angle(t);
    joint_echo("revolute", name, axis, pivot, by, t, angle);
    if ($unposed || part != "all") let($joint = name) children();
    else translate(pivot) rotate(a = a, v = axis) translate(-pivot) let($joint = name) children();
}

// Slides its children along axis (any length) by t mm, or by distance(t) for a follower.
module slide(name, axis, by, t, distance = undef) {
    d = is_undef(distance) ? t : distance(t);
    joint_echo("prismatic", name, axis, [0, 0, 0], by, t, distance);
    if ($unposed || part != "all") let($joint = name) children();
    else translate(d * axis / norm(axis)) let($joint = name) children();
}

// For the kit: the joint's row of the joint table. Echo keeps 6 digits, so each number goes out in
// three pieces, [i, j, k] for i + j / 1e6 + k / 1e12.
module joint_echo(kind, name, axis, pivot, by, t, f) {
    assert(norm(axis) > 0, str("joint ", name, ": its axis is zero"));
    c = joint_curve(by, f);
    echo("JOINT", kind, name, $joint, joint_splits(axis / norm(axis)), joint_splits(pivot), by, is_undef(f), t,
         joint_split(is_undef(f) ? t : f(t)), is_string(c) ? c : [for (p = c) joint_splits(p)]);
}
function joint_split(x) = let(i = floor(x), f = (x - i) * 1e6, j = floor(f)) [i, j, (f - j) * 1e6];
function joint_splits(v) = [for (x = v) joint_split(x)];
// The joint's angle or travel at 41 values of its driver, or the two ends for a driving joint.
function joint_curve(by, f) =
    let(r = [for (d = $drivers) if (d[0] == by) d])
    len(r) == 0 ? "no range"
    : let(lo = r[0][1], hi = r[0][2])
      is_undef(f) ? [[lo, lo], [hi, hi]] : [for (k = [0:40]) let(x = lo + (hi - lo) * k / 40) [x, f(x)]];

// Paints its children in one filament color, or leaves them out when the kit exports another color.
module paint(c) if ($color_only == "" || $color_only == c) color(c) children();

// The box: walls and floor, with an opening in the front for the drawer.
module box() paint("white") difference() {
    translate([-width / 2, front, 0]) cube([width, depth, height]);
    translate([-width / 2 + wall, front + wall, wall]) cube([width - 2 * wall, depth - 2 * wall, height]);
    translate([-hole_w / 2, front - eps, hole_z]) cube([hole_w, wall + 2 * eps, hole_h]);
}

// The lid where it sits on the box: a plate, and a lip inside the box whose front presses into the
// box's front wall by squeeze (a snap).
module lid_shape() paint("white") {
    translate([-width / 2, front, height]) cube([width, depth, lid_t]);
    lip_x = width / 2 - wall - gap;
    lip_y0 = front + wall - squeeze;
    lip_y1 = depth / 2 - wall - gap;
    difference() {
        translate([-lip_x, lip_y0, height - lip]) cube([2 * lip_x, lip_y1 - lip_y0, lip + eps]);
        translate([-lip_x + wall, lip_y0 + wall, height - lip - eps]) cube([2 * lip_x - 2 * wall, lip_y1 - lip_y0 - 2 * wall, lip + 3 * eps]);
    }
}
// The lid, printed top down (rule SCAD-34: a part's print orientation goes inside its own module).
module lid() if (part == "lid") translate([0, 0, height + lid_t]) rotate([180, 0, 0]) lid_shape();
             else lid_shape();

// A turn-key on the lid.
module knob() paint("red") translate([-knob_l / 2, -depth / 4 - arm_t / 2, height + lid_t]) cube([knob_l, arm_t, knob_h]);

// The stay arm beside the box's right side, its pin at arm_pivot, lying forward when the lid is shut.
// The stay arm, with a stop on a plate forward of it that reaches in over the lid's side: the lid runs
// into it near lid_angle 110.
module stay() paint("white") {
    translate(arm_pivot + [-arm_t / 2, -arm_l, -arm_t / 2]) cube([arm_t, arm_l + arm_t / 2, arm_t]);
    translate([arm_x - arm_t / 2, -24.4, arm_pivot.z - arm_t / 2]) cube([arm_t, 24.4 + arm_pivot.y - arm_l + arm_t, 32.4 - arm_pivot.z + arm_t / 2]);   // fixed-ok: the stop's place, found by search
    translate([28, -24.4, 30.4]) cube([arm_x - 28, 2, 2]);   // fixed-ok: the stop's place, found by search
}

// The drawer: an open tray whose front fills the opening.
module drawer() paint("white") difference() {
    translate([-drawer_w / 2, front, hole_z + gap]) cube([drawer_w, drawer_d, drawer_h]);
    translate([-drawer_w / 2 + drawer_t, front + drawer_t, hole_z + gap + drawer_t]) cube([drawer_w - 2 * drawer_t, drawer_d - 2 * drawer_t, drawer_h]);
}
module handle() paint("red") translate([-handle_w / 2, front - handle_l, hole_z + gap + drawer_h / 2 - arm_t / 2]) cube([handle_w, handle_l + eps, arm_t]);

// A door over the opening: side -1 is the left one, hinged at -hinge_x; 1 the right one.
module door(side) paint("white") translate([side < 0 ? -hinge_x : gap / 2, door_y - door_t / 2, hole_z]) cube([hinge_x - gap / 2, door_t, hole_h]);

in_part("box") box();
// The lid opens about its back top edge, and the knob turns on it.
hinge("lid", [-1, 0, 0], [0, depth / 2, height + lid_t], "lid_angle", lid_angle) {
    in_part("lid") lid();
    hinge("knob", [0, 0, 1], [0, -depth / 4, height + lid_t], "knob_angle", knob_angle) in_part("knob") knob();
}
// The stay arm turns with the lid, less far.
hinge("stay", [-1, 0, 0], arm_pivot, "lid_angle", lid_angle, function(a) lookup(a, [[0, 0], [110, 100]]))
    in_part("stay") stay();
// The drawer and its handle slide out of the front.
slide("drawer", [0, -1, 0], "drawer_slide", drawer_slide) {
    in_part("drawer") drawer();
    in_part("handle") handle();
}
// The doors swing out from either side; the right one follows the left.
hinge("door_l", [0, 0, -1], [-hinge_x, door_y, 0], "flap_angle", flap_angle) in_part("door_l") door(-1);
hinge("door_r", [0, 0, 1], [hinge_x, door_y, 0], "flap_angle", flap_angle, function(a) a) in_part("door_r") door(1);
