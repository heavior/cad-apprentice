// test part with known sizes: plate 60 x 40 x 6 with corners rounded r 5, hole r 4 at (15, 20), post r 6 height 14 at (42, 20) on the plate, and beside the plate a cube 10 at (20..30, 60..70, 0..10) and a ball r 8 at (42, 60, 8)
$fn = 64;
difference() {
  hull() for (x = [5, 55], y = [5, 35]) translate([x, y, 0]) cylinder(r = 5, h = 6);
  translate([15, 20, -1]) cylinder(r = 4, h = 8);
}
translate([42, 20, 6]) cylinder(r = 6, h = 14);
translate([20, 60, 0]) cube([10, 10, 10]);
translate([42, 60, 8]) sphere(r = 8);
