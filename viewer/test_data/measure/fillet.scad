// a block with one edge rounded r 3 by n facets, and a hole r 2.5 with n*4 sides
n = 3;
difference() { cube([20, 12, 8]); translate([17, -1, 5]) difference() { cube([4, 14, 4]); translate([0, 0, 0]) rotate([-90, 0, 0]) cylinder(r = 3, h = 14, $fn = n * 4); } translate([7, 6, -1]) cylinder(r = 2.5, h = 10, $fn = n * 4); }
