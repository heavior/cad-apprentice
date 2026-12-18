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
