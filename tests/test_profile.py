"""Profiles: areas, loops and corners, against what geometry says they must be."""
import math
import unittest

import sand3d as s3d
from mathutils import Vector
from sand3d.edit import strict
from sand3d.profile import Path, _centripetal
from test_solids import edges


def corners(p):
    return sum(p.mesh()[1])


def joint(p, q):
    """How many points `p`'s outline has at `q`, and how many of them are corners."""
    here = [sharp for loop in p.loops for r, sharp in zip(loop.pts, loop.sharp) if math.dist(r, q) < 1e-3]
    return len(here), sum(here)


#: Where the runs of an outline meet. The first fits in single precision, which curves are worked out in;
#: the others come back from it 1.5e-6 mm wider, 6.1e-6 mm narrower and 1.5e-6 mm higher.
JOINTS = ((57.375, 50), (57.4, 50), (457.4, 50), (60, 49.9))


class Profiles(unittest.TestCase):

    def assertArea(self, p, expected, rel=0.01):
        self.assertAlmostEqual(p.area(), expected, delta=abs(expected) * rel)

    def test_rect_and_its_corners(self):
        self.assertArea(s3d.rect(40, 20), 800, rel=1e-12)
        self.assertEqual(corners(s3d.rect(40, 20)), 4)
        self.assertArea(s3d.rect(40, 20, r=4), 800 - (4 - math.pi) * 16)
        self.assertEqual(corners(s3d.rect(40, 20, r=4)), 0)
        self.assertArea(s3d.rect(40, 20, chamfer=3), 800 - 4 * 4.5, rel=1e-12)

    def test_round_shapes(self):
        self.assertArea(s3d.circle(20), math.pi * 100)
        self.assertArea(s3d.ellipse(40, 20), math.pi * 200)
        self.assertArea(s3d.slot(50, 10), 400 + math.pi * 25)
        self.assertArea(s3d.polygon(6, 20), 1.5 * math.sqrt(3) * 100, rel=1e-12)
        self.assertEqual(corners(s3d.circle(20)), 0)

    def test_union_difference_and_holes(self):
        washer = s3d.circle(30) - s3d.circle(10)
        self.assertEqual(len(washer.loops), 2)
        self.assertArea(washer, math.pi * (225 - 25))
        self.assertArea(s3d.rect(40, 10) + s3d.rect(10, 40), 700, rel=1e-12)
        split = s3d.rect(40, 40) - s3d.rect(20, 80)
        self.assertArea(split, 800, rel=1e-12)
        self.assertEqual(len(split.loops), 2, "a strip right across leaves two pieces")

    def test_placed_profiles_combine_in_their_plane(self):
        frame = s3d.rect(70, 70) - s3d.at(s3d.circle(6), x=-30) - s3d.at(s3d.circle(6), x=30)
        self.assertEqual(len(frame.loops), 3)
        self.assertArea(frame, 4900 - 2 * math.pi * 9)
        turned = s3d.rect(10, 10) + s3d.at(s3d.rect(10, 10), rz=45)
        self.assertArea(turned, 200 - 8 * 25 * math.tan(math.pi / 8), rel=1e-9)  # minus the octagon they share
        self.assertRaises(ValueError, lambda: s3d.rect(10, 10) - s3d.at(s3d.circle(4), z=3))

    def test_arcs_inside_poly(self):
        expected = 400 + math.pi * 100 / 2
        for run in (s3d.arc((20, 10), 10, -90, 90), s3d.arc(through=(30, 10), to=(20, 20)),
                    s3d.tangent_arc((20, 20))):
            p = s3d.poly([(0, 0), (20, 0), run, (0, 20)])
            self.assertArea(p, expected)
            self.assertEqual(corners(p), 2, "the arc meets its lines tangent: only (0, 0) and (0, 20) are corners")

    def test_fillet_and_chamfer_corners(self):
        ell = [(0, 0), (30, 0), (30, 10), (10, 10), (10, 30), (0, 30)]
        self.assertEqual(corners(s3d.poly(ell, fillet=2)), 0)
        inner = s3d.poly(ell, fillet=[0, 0, 0, 3, 0, 0])
        self.assertEqual(corners(inner), 5)
        self.assertArea(inner, 500 + (1 - math.pi / 4) * 9)
        with strict():      # too large for a side: an error in strict mode, clamped otherwise (test_clamped_radius)
            self.assertRaises(ValueError, s3d.poly, ell, fillet=12)

    def test_offset(self):
        self.assertArea(s3d.offset(s3d.rect(40, 20), 2), 800 + 2 * 120 + math.pi * 4)
        self.assertArea(s3d.offset(s3d.rect(40, 20), -2), 36 * 16, rel=1e-9)
        grown = s3d.offset(s3d.circle(30) - s3d.circle(10), 2)
        self.assertArea(grown, math.pi * (17 ** 2 - 3 ** 2))

    def test_mirror_completes_a_half(self):
        half = s3d.poly([(0, 0), (20, 0), (20, 5), (5, 20), (0, 20)])
        whole = s3d.mirror(half)
        self.assertArea(whole, 2 * half.area(), rel=1e-9)
        self.assertEqual(corners(whole), 6, "the points on the axis are no corners")

    def test_crossing_outline_is_resolved(self):
        self.assertArea(s3d.poly([(0, 0), (20, 20), (20, 0), (0, 20)]), 200, rel=1e-9)

    def test_spline_leaves_and_reaches_along_its_tangents(self):
        pts = [(0, 0), (20, 10), (40, 0)]
        for t0, t1 in (((1, 0), (1, 0)), ((0, 1), (1, -1)), ((3, 1), (0, -2))):
            # Sampled finely, the first and last pieces are the tangent itself.
            p = _centripetal(pts, False, steps=1000, tangents=(t0, t1))
            for (a, b), t in (((p[0], p[1]), t0), ((p[-2], p[-1]), t1)):
                d = Vector((b[0] - a[0], b[1] - a[1])).normalized()
                self.assertGreater(d.dot(Vector(t).normalized()), 0.9999, (t0, t1))
        # Through the same points whatever the tangents, and the default is untouched.
        self.assertEqual(s3d.spline(pts, tangents=((0, 1), None)).points[12], (20.0, 10.0, 0.0))
        self.assertEqual(s3d.spline(pts).points, s3d.spline(pts, False, (None, None)).points)
        self.assertNotEqual(s3d.spline(pts).points, s3d.spline(pts, tangents=((0, 1), None)).points)
        with self.assertRaises(ValueError):
            s3d.spline(pts, tangents=((-1, 0), None))       # back across the curve
        with self.assertRaises(ValueError):
            s3d.spline(pts + [(0, 0)], closed=True, tangents=(None, (1, 0)))

    def test_spline_loop_is_a_smooth_closed_path(self):
        pts = [(0, 0, 40), (60, 0, 50), (60, 40, 60), (0, 40, 50)]
        rim = s3d.spline(pts, loop=True)
        self.assertTrue(rim.closed)
        for i, p in enumerate(pts):                       # through every point, z kept
            self.assertEqual(rim.points[12 * i], tuple(map(float, p)))
        q = [Vector(p) for p in rim.points]
        turns = [math.degrees((q[i] - q[i - 1]).angle(q[(i + 1) % len(q)] - q[i])) for i in range(len(q))]
        self.assertLess(max(turns), 25, "no kink where the loop closes (an open spline closed by a line: 90°)")
        ring = s3d.wire("rim", rim, d=6)
        names = {a.name for a in ring.data.attributes}
        self.assertNotIn("s3d_face:start", names, "a ring has no ends")
        self.assertEqual(len(s3d.spline([(0, 0), (10, 0), (5, 8)], loop=True).points), 36)
        with self.assertRaises(ValueError):
            s3d.spline(pts, closed=True, loop=True)
        with self.assertRaises(ValueError):
            s3d.spline(pts[:2], loop=True)
        with self.assertRaises(ValueError):
            s3d.spline(pts, loop=True, tangents=((1, 0, 0), None))

    def test_a_point_off_the_plane_is_refused_not_flattened(self):
        """Three programs whose points lost their z without a word."""
        s3d.empty_scene()
        pull = [(-100, -8, 160), (-100, 60, 160), (100, 60, 160), (100, -8, 160)]          # a cabinet's pull
        with self.assertRaisesRegex(ValueError, r"poly: the point \(-100, -8, 160\) is off the plane .*z = 160"
                                                r".*s3d\.wire\(name, points, d\)"):
            s3d.wire("pull", s3d.poly(pull), d=14)
        strut = [(0, -30, 130), (0, 100, 280), (0, 130, 550)]                             # a fighter's tail strut
        with self.assertRaisesRegex(ValueError, "poly: the point"):
            s3d.wire("tail_strut", s3d.poly(strut), d=10)
        rim = [(0, 0, 400), (100, 0, 450), (100, 100, 500), (0, 100, 450)]               # a bathtub's rim
        with self.assertRaisesRegex(ValueError, r"spline: .*z = 400.*s3d\.spline\(points, loop=True\)"):
            s3d.spline(rim, closed=True)
        z = [co.z for co in (v.co for v in s3d.wire("c", s3d.spline(rim), d=14).data.vertices)]
        self.assertAlmostEqual(min(z), 400 - 7, delta=7)           # an open spline was a path in space already
        self.assertGreater(max(z), 500)
        self.assertGreater(min(co.z for co in (v.co for v in s3d.wire("u", pull, d=14).data.vertices)), 150,
                           "the list itself is the path in space the message points to")
        # z = 0 written out is in the plane; runs leaving it are refused like points
        self.assertArea(s3d.poly([(0, 0, 0), (10, 0, 0), (10, 10, 0)]), 50, rel=1e-12)
        self.assertArea(s3d.spline([(0, 0, 0), (20, 0, 0), (10, 15, 0)], closed=True), 200, rel=0.3)
        with self.assertRaisesRegex(ValueError, "poly: the point"):
            s3d.poly([(0, 0), (30, 0), s3d.spline([(30, 0, 0), (35, 10, 4), (30, 20, 0)])])
        with self.assertRaisesRegex(ValueError, "poly: the point"):
            s3d.poly([(0, 0), s3d.arc((20, 0, 5), 10, 180, 0)])
        with self.assertRaisesRegex(ValueError, "poly: the point"):
            s3d.poly([(0, 0), (20, 0), s3d.tangent_arc((20, 20, 3))])

    def test_a_curve_going_straight_on_makes_no_corner(self):
        """The start of a curve run was a second point, a rounding away from the one written before it, and
        a corner was marked on the gap: one more edge on the solid, for `fillet` and `chamfer` to cut."""
        for x, y in JOINTS:
            on = s3d.spline([(x, y), (x - 1, y + 10), (x - 5, y + 20)], tangents=((0, 1), None))
            pts = [(0, 0), (x, 0), (x, y), on, (0, y + 20)]
            outline = s3d.poly(pts)
            self.assertEqual((joint(outline, (x, y)), corners(outline)), ((1, 0), 4))
            self.assertIn((x, y), outline.loops[0].pts, "at the numbers written, not at the curve's")
            s3d.empty_scene()
            self.assertEqual(edges(s3d.extrude("post", outline, 5), "side"), 4, (x, y))
            with strict():                       # a side 1.5e-6 mm long had no room for either
                self.assertEqual(corners(s3d.poly(pts, fillet=3)), 1, "the curve's far end stays")
                self.assertEqual(corners(s3d.poly(pts, chamfer=2)), 7)
            band = s3d.stroke(pts[1:4], 4)       # its sides ran out to a spike on the gap
            self.assertEqual(corners(band), 4, (x, y))
            self.assertArea(band, 4 * (y + sum(map(math.dist, on.points, on.points[1:]))), rel=1e-3)

    def test_runs_meet_in_one_point_a_corner_only_where_they_turn(self):
        """First or last in the outline, and wherever it lies."""
        for x, y in JOINTS:
            p = (x, y)
            into = s3d.spline([(x - 9, y - 20), (x - 3, y - 11), p], tangents=(None, (0, 1)))
            low, high, bend = (0, y - 20), (0, y + 20), (x - 10, y - 10)       # a quarter circle from `bend` to p
            through = s3d.arc(through=(x - 10 + 10 * math.sin(1), y - 10 * math.cos(1)), to=p)
            for turns in (False, True):
                on = (s3d.spline([p, (x - 20, y + 5), (x - 30, y + 20)]) if turns else
                      s3d.spline([p, (x - 1, y + 10), (x - 5, y + 20)], tangents=((0, 1), None)))
                after = (x - 20, y + 5) if turns else (x, y + 20)
                for name, run in (("a point, a curve", [low, (x, y - 20), p, on, high]),
                                  ("a curve, a point", [low, into, p, after, high]),
                                  ("a curve, its end not written again", [low, into, after, high]),
                                  ("two curves", [low, into, on, high]),
                                  ("an arc, a curve", [(0, y - 10), bend, through, on, high]),
                                  ("a tangent arc, a curve", [(0, y - 10), bend, s3d.tangent_arc(p), on, high]),
                                  ("an arc by its centre, a curve", [bend, s3d.arc((x - 10, y), 10, -90, 0), on, high]),
                                  ("a curve, a point to close it", [on, high, low, (x, y - 20), p]),
                                  ("a point, a curve to close it", [p, after, high, low, into])):
                    outline = s3d.poly(run)
                    self.assertEqual(joint(outline, p), (1, int(turns)), f"{name} at {p}, turning: {turns}")
                    if p in run:
                        self.assertIn(p, outline.loops[0].pts, f"{name}: at the numbers written")
            for name, arc in (("an arc by its centre", s3d.arc((x - 10, y), 10, 0, 90)),
                              ("an arc through a point", s3d.arc(through=(x - 4, y + 8), to=(x - 10, y + 10))),
                              ("a tangent arc", s3d.tangent_arc((x - 10, y + 10)))):
                self.assertEqual(joint(s3d.poly([low, into, arc, (0, y + 10)]), p), (1, 0), f"a curve, {name}")

    def test_a_curve_goes_straight_on_from_a_side_between_two(self):
        """Its first chord leans off the side by a few degrees, which makes no corner after a side that starts at
        another curve's end, written again or not. `at` moves an arc as the points it has."""
        for x, y in JOINTS:
            p, low = (x, y), (x, y - 10)
            under = s3d.spline([(x - 9, y - 30), (x - 3, y - 21), low], tangents=(None, (0, 1)))
            on = s3d.spline([p, (x - 8, y + 12), (x - 25, y + 20)], tangents=((0, 1), None))
            for between in ([p], [low, p]):
                pts = [(0, y - 30), under, *between, on, (0, y + 20)]
                for k in range(len(pts)):            # drawn from any of its points
                    self.assertEqual(joint(s3d.poly(pts[k:] + pts[:k]), p), (1, 0), (between, k))
        for w, d, r in ((60, 50, 10), (57.4, 50.3, 10.1), (90.7, 31.1, 8.3)):
            right, left = (s3d.at(s3d.arc((0, 0), r, turned, turned + 90), x=mid, y=d - r)
                           for turned, mid in ((0, w - r), (90, r)))
            round_top = [(w, 0), right, (w - r, d), (r, d), left]
            self.assertEqual(corners(s3d.poly([(0, 0), *round_top])), 2, (w, d, r))
            self.assertEqual(corners(s3d.stroke([*round_top, (0, 0)], 2)), 4, (w, d, r))

    def test_a_moved_run_meets_the_points_written_beside_it(self):
        """It comes back a few roundings off them: of where it is, and of where it has been."""
        def up(x, y, way=1):
            return s3d.spline([(x, y), (x - 1, y + 10 * way), (x - 5, y + 20 * way)], tangents=((0, way), None))
        for x, y in JOINTS:
            p, end = (x, y), (x - 5, y + 20)
            down = s3d.spline([end, (x - 1, y + 10), p], tangents=(None, (0, -1)))
            down.points.reverse()                # a program may turn the list round, write into it, or cut it
            mended, doubled, longer = up(x, y), up(x, y), s3d.spline([(x - 1, y - 10), p, (x - 1, y + 10), end])
            mended.points[0] = p
            doubled.points.append(doubled[-1])
            del longer.points[:12]
            back = s3d.transform(s3d.transform(up(0, 0), x=x + 3006.5), x=-3006.5)
            for name, run in (("moved", s3d.at(up(0, 0), x=x, y=y)),
                              ("from afar", s3d.at(up(x + 9000.7, y), x=-9000.7)),
                              ("turned", s3d.at(up(0, 0), x=x, y=y, rz=360)),
                              ("turned over from afar", s3d.at(up(x, 9000.7 - y, -1), y=9000.7, rx=180)),
                              ("moved twice", s3d.at(s3d.at(up(0, 0), x=x), y=y)),
                              ("on a frame", s3d.at(up(0, 0), y=y, on=s3d.Frame((x, 0, 0)))),
                              ("on a frame far off", s3d.at(up(0, 0), x=x - 3006.5, y=y, on=s3d.Frame((3006.5, 0, 0)))),
                              ("transformed", s3d.transform(up(0, 0), x=x, y=y)),
                              ("transformed from afar", s3d.transform(up(x + 9000.7, y), x=-9000.7)),
                              ("mirrored", s3d.transform(up(x, -y, -1), mirror="y")),
                              ("out and back", s3d.transform(back, y=y)),
                              ("out, back and moved", s3d.at(back, y=y)),
                              ("drawn the other way", down),
                              ("its start written in", mended),
                              ("its end given twice", doubled),
                              ("cut short", longer),
                              ("points alone", Path(up(x, y).points))):
                outline = s3d.poly([(0, 0), (x, 0), p, run, end, (0, y + 20)])
                self.assertEqual((joint(outline, p), joint(outline, end)), ((1, 0), (1, 1)), f"{name} to {p}")
                self.assertEqual(joint(s3d.poly([run, end, (0, y + 20), (0, 0), (x, 0), p]), p), (1, 0), name)
                step = s3d.poly([(0, 0), (x, 0), (x, y - 0.01), (x + 0.01, y - 0.01), (x + 0.01, y), run, (0, y + 20)])
                self.assertEqual(corners(step), 8, "a hundredth of a millimetre is a side")
                over = s3d.spline([end, (x - 15, y + 30), (x - 30, y + 20)])
                self.assertEqual(joint(s3d.poly([(0, 0), p, run, over]), end)[0], 1, f"{name}, then a curve")

    def test_a_curve_meets_its_end_read_off_something(self):
        """Its own `points` have it in single precision, a frame too, and a part that `at` put there may be a step
        off that. A program may write any of them beside the curve, start the next one there, or have it both ways."""
        def up(x, y):
            return s3d.spline([(x, y), (x - 1, y + 10), (x - 5, y + 20)], tangents=((0, 1), None))
        for x, y in JOINTS:
            p, end, foot = (x, y), (x - 5, y + 20), [(0, 0), (x, 0)]
            part = s3d.bbox(s3d.at(s3d.box("block", 20.6, 30.2, 5), x=x - 10.3, y=y - 15.1), "+X+Y").origin[:2]
            s3d.empty_scene()
            for name, run in (("as drawn", up(x, y)), ("moved", s3d.at(up(x - 20.3, y - 4.7), x=20.3, y=4.7)),
                              ("transformed", s3d.transform(up(x - 20.3, y - 4.7), x=20.3, y=4.7))):
                for beside in (run[0], s3d.Frame((x, y, 0)).origin, Vector(p), part):
                    self.assertEqual(corners(s3d.poly([*foot, beside, run, (0, y + 20)])), 4, f"{name}: {beside}")
                    self.assertEqual(corners(s3d.poly([run, (0, y + 20), *foot, beside])), 4, f"{name}: {beside}, last")
                    with strict():
                        self.assertEqual(corners(s3d.poly([*foot, beside, run, (0, y + 20)], chamfer=2)), 7, name)
                    self.assertEqual(corners(s3d.stroke([(x, 0), beside, run], 4)), 4, f"{name}: {beside}")
                self.assertEqual(corners(s3d.poly([p, run, (0, y + 20), *foot, run[0]])), 4, f"{name}: first and last")
                self.assertEqual(corners(s3d.poly([end, (0, y + 20), *foot, p, run, run[-1]])), 4, f"{name}: last")
                for start in (end, run[-1][:2]):
                    with self.assertRaisesRegex(ValueError, "stroke: the path ends where it starts"):
                        s3d.stroke([start, (0, y + 20), *foot, p, run], 3)
                for there in (run[-1][:2], end):
                    over = s3d.spline([there, (x - 15, y + 30), (x - 30, y + 20)])
                    for between in ([], [end], [run[-1]], [run[-1], end]):
                        outline = s3d.poly([*foot, p, run, *between, over, (0, y + 20)])
                        self.assertEqual(corners(outline), 5, (name, between, there))
                bend = s3d.arc(through=(x - 10 + 10 * math.sin(1), y - 10 * math.cos(1)), to=run[0][:2])
                self.assertEqual(corners(s3d.poly([(0, y - 10), (x - 10, y - 10), bend, run, (0, y + 20)])), 3, name)
            given = s3d.spline([Vector(p), (x - 1, y + 10), (x - 5, y + 20)], tangents=((0, 1), None))
            self.assertEqual(corners(s3d.poly([*foot, p, given, (0, y + 20)])), 4, "single precision in the curve")
        block = s3d.at(s3d.box("block", 73.8, 10.3, 5), x=101.3, y=130.95)       # its corner reads 1.8e-5 mm off
        self.assertEqual(corners(s3d.poly([(0, 0), (138.2, 0), s3d.bbox(block, "+X+Y").origin[:2], up(138.2, 136.1),
                                           (0, 156.1)])), 4)

    def test_an_arc_round_a_centre_read_off_a_frame(self):
        """Its ends are off the points written there by the rounding of its centre, which may lie much farther out."""
        for x, y, r in ((57.375, 50, 8.25), (57.4, 50, 8.3), (10.3, 5.4, 99.4)):
            p, q, bay = (x, y), (x + r, y + r), s3d.arc(s3d.Frame((x + r, y, 0)).origin, r, 180, 90)
            outline = s3d.poly([(0, 0), (x, 0), p, bay, q, (q[0] + 9, q[1]), (q[0] + 9, q[1] + 9), (0, q[1] + 9)])
            self.assertEqual((joint(outline, p), joint(outline, q), corners(outline)), ((1, 0), (1, 0), 5), (x, y, r))
        shallow = s3d.arc(s3d.Frame((1004.7, 5.4, 0)).origin, 994.4, 180, 179)
        self.assertEqual(joint(s3d.poly([(0, 0), (10.3, 0), (10.3, 5.4), shallow, (0, 30)]), (10.3, 5.4)), (1, 0))

    def test_points_written_apart_stay_apart(self):
        """Far from the origin too, where a curve's points are rounded by as much as centimetres."""
        e, n = 530123.4, 180456.7                # metres on a national grid
        plinth = [(e, n), (e + 12, n), (e + 12, n + 0.1), (e + 12.1, n + 0.1), (e + 12.1, n + 10), (e, n + 10)]
        for cuts, turns in (({}, 6), (dict(fillet=[2, 0, 0, 0, 0, 0]), 5), (dict(chamfer=[0, 0, 0, 0, 0, 2]), 7)):
            self.assertEqual(corners(s3d.poly(plinth, **cuts)), turns, f"with no curve near, steps of 0.1, {cuts}")
        across, along = s3d.spline([(0.2, 0), (2, 2), (0.2, 4)]), s3d.spline([(0, -0.2), (2, -2), (4, -0.2)])
        for bay, turns in ((s3d.spline([(e + 12.2, n + 3), (e + 14, n + 5), (e + 12.2, n + 7)]), 8),   # steps of 0.2
                           (s3d.at(across, x=e + 12, y=n + 3), 8),
                           (s3d.at(along, x=e + 12, y=n + 3, rz=90), 8),
                           (s3d.at(across, on=s3d.Frame((e + 12, n + 3, 0))), 8),
                           (s3d.transform(across, x=e + 12, y=n + 3), 8),
                           (s3d.at(s3d.arc((0.2, 2), 2, -90, 90), x=e + 12, y=n + 3), 6)):  # going on from the step
            house = s3d.poly([(e, n), (e + 12, n), (e + 12, n + 3), bay,
                              (e + 12, n + 7), (e + 12, n + 10), (e, n + 10)])
            self.assertEqual((corners(house), len(house.loops[0].pts)), (turns, len(bay.points) + 6))
        slot = s3d.poly([(1e6, 0), s3d.arc((1e6 + 40, 0.2), 0.2, -90, 90), (1e6, 0.4)])
        self.assertArea(slot, 40 * 0.4 + math.pi * 0.02, rel=1e-3)
        self.assertEqual(corners(s3d.rect(1e5, 0.04)), 4)
        for x in (e, e + 0.1, e + 0.2, e + 0.3):   # points of one arc that single precision does not tell apart
            peg = s3d.poly([(x, n), s3d.arc((x + 3, n + 0.1), 0.1, -90, 90), (x, n + 0.2)])
            self.assertEqual(corners(peg), 2)
        hook = s3d.spline([(0, 0), (0.4, 0.3), (0.2, 0.9)])       # its steps are finer than a frame is held at 1e5
        for far in (s3d.at(hook, x=1e5), s3d.transform(hook, x=1e5)):
            sill = s3d.poly([(1e5 - 9, 0), far, (1e5 + 0.2, 0.9), (1e5 + 0.15, 0.9), (1e5 - 9, 0.9)])
            self.assertEqual(len(sill.loops[0].pts), len(hook.points) + 3)
        ring = [(1e5 + math.cos(a) / 2, math.sin(a) / 2) for a in (0, 1, 2, 3, 4, 5)]
        self.assertEqual(len(s3d.spline(ring, closed=True).loops[0].pts), len(_centripetal(ring, True)))

    def test_a_slight_turn_after_a_curve_is_a_corner(self):
        """Five degrees after a side drawn from a written point, or after an arc, whatever curve ends there; a
        curve that leans off a line or an arc by ten. After a curve whose end is left out it takes twelve, as
        before: a corner more would change how a loft through such outlines pairs the corners of its sections."""
        def off(q, d, a):
            return q[0] + d * math.cos(math.radians(a)), q[1] + d * math.sin(math.radians(a))
        for x, y in JOINTS:
            p, turn, last, top = (x, y), (x, y + 30), (x - 2.6, y + 60), (0, y + 90)
            into = s3d.spline([(x + 12, 0), (x + 5, 28), p], tangents=(None, (0, 1)))
            low = [(0, 0), (x + 12, 0), into]
            bent = s3d.arc(off(turn, -60, 5), 60, 5, 45)            # leaves `turn` at 95 degrees
            short = s3d.arc((x - 200, y), 200, 0, 5)                # in one piece, and ends at 95 degrees
            end = tuple(short.points[-1][:2])
            for name, q, pts, turns in (("two lines", turn, low + [p, turn, last, top], 1),
                                        ("a line, an arc", turn, low + [p, turn, bent, top], 1),
                                        ("an arc in one piece, a line", end, low + [short, off(end, 20, 100), top], 1),
                                        ("two lines, the curve's end left out", turn, low + [turn, last, top], 0)):
                self.assertEqual(joint(s3d.poly(pts), q), (1, turns), f"{name} at {q}")
                self.assertEqual(corners(s3d.stroke(pts[2:-1], 4)), 4 + 2 * turns, f"{name}: the ends, and both sides")
            for kind, size in (("fillet", 200), ("chamfer", 5)):
                cut = s3d.poly(low + [p, turn, last, top], **{kind: [0, 0, 0, 0, size, 0, 0]})
                self.assertEqual(joint(cut, turn), (0, 0), f"{kind} at {turn}")
            arc = [(0, y - 10), (x - 10, y - 10), s3d.tangent_arc(p), p, (x - 2.6, y + 30), (0, y + 30)]
            self.assertEqual(joint(s3d.poly(arc), p), (1, 1), "an arc, its end written again")
            leaning = s3d.spline([p, (x - 2, y + 10), (x - 8, y + 20)])
            for before, turns in ([(0, 0), (x, 0), p], 2), ([(0, y - 10), (x - 10, y - 10), s3d.tangent_arc(p)], 1):
                for pts in (before + [leaning, (0, y + 20)], [leaning, (0, y + 20)] + before):
                    self.assertEqual(joint(s3d.poly(pts), p), (1, 1), "a leaning curve, in the middle or first")
                self.assertEqual(corners(s3d.stroke(before + [leaning], 4)), 4 + 2 * turns, "a leaning curve")

    def test_a_tangent_arc_ends_in_the_point_it_goes_to(self):
        """It landed a rounding or more of its own size off it: up to 4e-6 mm here, 4e-4 where it hardly bends."""
        for w, h in ((57.375, 20.25), (57.4, 20.3), (90.7, 31.1)):
            path = [(0, 0), (w, h), (w + 9.3, h + 30.1), s3d.tangent_arc((0, 0))]
            self.assertEqual((joint(s3d.poly(path), (0, 0)), corners(s3d.poly(path))), ((1, 1), 2), (w, h))
            with self.assertRaisesRegex(ValueError, "stroke: the path ends where it starts"):
                s3d.stroke(path, 4)
        end = (0.5, 399.5)
        on = s3d.spline([end, (-3, 420), (-20, 440)], tangents=((0.4, 319.6), None))
        nearly_straight = s3d.poly([(-20, 0), (0, 0), (0.1, 79.9), s3d.tangent_arc(end), on])
        self.assertEqual(joint(nearly_straight, end), (1, 0))
        self.assertIn(end, nearly_straight.loops[0].pts)
        half = s3d.poly([(0, 0), (27.8, 0), (27.8, 18.4), s3d.tangent_arc((0, 32.1)), (0, 32.1)])
        arch = s3d.mirror(half)                  # its two halves meet on x = 0, up to the last point
        self.assertEqual((len(arch.loops), corners(arch)), (1, 3))

    def test_cuts_that_meet_mid_side_leave_one_point(self):
        """Two cut corners that use up a side meet in one point of it, with one flag."""
        for w, d in ((40, 20), (57.4, 20.2), (61.3, 20.2), (30, 12.1)):
            hexagon = s3d.rect(w, d, chamfer=d / 2)
            self.assertEqual([(len(loop.pts), loop.sharp) for loop in hexagon.loops], [(6, [True] * 6)], (w, d))
            pierced = hexagon - s3d.circle(5)       # a flag too many moved every flag after it round by one
            self.assertEqual([sum(loop.sharp) for loop in pierced.loops], [6, 0], (w, d))
            stadium = s3d.rect(w, d, r=d / 2).loops[0].pts
            self.assertGreater(min(map(math.dist, stadium, stadium[1:] + stadium[:1])), 0.1, (w, d))
            box, one, other = [(0, 0), (w, 0), (w, d), (0, d)], [d / 2, 0, 0, 0], [0, 0, 0, d / 2]
            for rounded, cut in ((one, other), (other, one)):       # the second starts from the point the first left
                both = s3d.poly(box, fillet=rounded, chamfer=cut)
                self.assertEqual((joint(both, (0, d / 2))[0], corners(both)), (1, 4), (w, d))
        twice = [(0, 0), (40, 0), (40, 0), (40, 20), (0, 20)]
        self.assertEqual(corners(s3d.poly(twice, fillet=[0, 3, 0, 0, 0])), 3, "a point written twice: the first one's")
        steep = [(102.7, 77.2), (-83.1, -99.2), (-0.5, 0.1)]
        half = math.dist(*steep[:2]) / 2
        self.assertEqual(corners(s3d.poly(steep, chamfer=[half, half, 0])), 4)

    def test_a_cut_along_a_whole_side_ends_in_its_point(self):
        """A round top as wide as the pin ran up to its axis and stopped a rounding short: a needle along it."""
        for r, h in ((3.75, 37.25), (3.7, 37.3), (27.8, 32.1)):
            pts, cuts = [(0, 0), (r, 0), (r, h), (0, h)], [0, 0, r, 0]
            for way in (1, -1):                      # drawn either way round, from any of its points
                for k in range(4):
                    half = s3d.poly((pts[k:] + pts[:k])[::way], fillet=(cuts[k:] + cuts[:k])[::way])
                    self.assertEqual(joint(half, (0, h))[0], 1, (r, h, way, k))
                    self.assertIn((0, h), half.loops[0].pts)
            s3d.empty_scene()
            pin = s3d.revolve("pin", half).data
            on_axis = [f for f in pin.polygons if all(math.hypot(*pin.vertices[i].co.xy) < 1e-3 for i in f.vertices)]
            self.assertEqual(on_axis, [], (r, h))

    def test_a_cut_may_use_up_a_side_read_off_a_curve_or_a_part(self):
        """In single precision the side may be a few roundings shorter than the cut: `fillet` warned that it was too
        large by nothing, and `chamfer` refused."""
        for y in (10.25, 10.2, 14.4, 49.9):
            def up(x):
                return s3d.spline([(20 - x, 0), (12 - x, 4.3), (10 - x, y)], tangents=(None, (0, 1)))
            for run in (up(0), s3d.at(up(10), x=10), s3d.transform(up(100.3), x=100.3)):
                for x, foot in (run[-1][:2], (10, y)):
                    for kind, turns in (("fillet", 3), ("chamfer", 5)):
                        with strict():
                            cut = s3d.poly([(0, 0), run, (x, foot + 2.5), (0, foot + 2.5)], **{kind: [0, 0, 2.5, 0]})
                        self.assertEqual((joint(cut, (10, y))[0], corners(cut)), (1, turns), (kind, y, x, foot))
        for x, y in ((31.7, 12.3), (231.7, 212.3)):  # a plate on a part's corners, with two cuts of c on a side of 2 c
            for c in (2.25, 2.3, 2.4, 8.1):          # the side comes out longer than the two, or shorter
                low, high = Vector((x, y)), Vector((x + 90, y + 2 * c))
                plate, a, b = [low, (high.x, low.y), high, (low.x, high.y)], [c, 0, 0, 0], [0, 0, 0, c]
                for cuts in (dict(fillet=a, chamfer=b), dict(chamfer=a, fillet=b), dict(chamfer=[c, 0, 0, c])):
                    with strict():
                        self.assertEqual(joint(s3d.poly(plate, **cuts), (x, y + c))[0], 1, (x, y, c, cuts))

    def test_a_closed_spline_may_be_given_a_point_twice(self):
        """Its first again at the end, or the one where two lists of points meet. Between the two there is nothing to
        draw: the points there, roundings apart, tied knots in the outline, and the spans beside them went astray."""
        def blob(x, y, order=(0, 1, 2, 3)):
            pts = [(x, y), (x + 30.25, y + 4.125), (x + 21.75, y + 33.875), (x - 6.125, y + 20.25)]
            return [pts[k] for k in order]
        for order in ((0, 1, 2, 3, 0), (0, 0, 1, 2, 3), (0, 1, 1, 2, 3, 0)):
            by_the_origin = s3d.spline(blob(0, 0, order), closed=True).area()
            for x, y in (*JOINTS, (5000.4, 3000.3)):
                closed = s3d.spline(blob(x, y, order), closed=True)
                self.assertEqual([len(loop.pts) for loop in closed.loops], [48], (x, y, order))
                self.assertEqual(corners(closed), 0)
                self.assertArea(closed, by_the_origin, rel=1e-4)
        for x, y in (*JOINTS, (57.4, 3.8)):          # the last so near an axis that the part's size rounds it more
            part = s3d.bbox(s3d.at(s3d.box("block", 20.6, 90.8, 5), x=x - 10.3, y=y - 45.4), "+X+Y").origin[:2]
            s3d.empty_scene()
            for again in (s3d.Frame((x, y, 0)).origin, part):       # the first point, read off something
                closed = s3d.spline(blob(x, y) + [again], closed=True)
                self.assertEqual([len(loop.pts) for loop in closed.loops], [48], again)
            hoop = [(*q, 5) for q in blob(x, y, (0, 1, 2, 3, 0))]
            self.assertEqual(len(s3d.spline(hoop, loop=True).points), 48, "a ring in space")
        ring = [(16.3 * math.cos(math.radians(a)), 16.3 * math.sin(math.radians(a))) for a in range(0, 361, 45)]
        self.assertEqual([len(loop.pts) for loop in s3d.spline(ring, closed=True).loops], [96], "0 to 360 degrees")
        mixed = s3d.spline([(57.4, 50), *((*q, 0) for q in blob(57.4, 50)[1:]), (57.4, 50, 0)], closed=True)
        self.assertEqual(len(mixed.loops[0].pts), 48, "some points with their z")
        near, far = (s3d.spline([(x, y), (x + 10.3, y + 5.1), (x + 10.3, y + 5.1), (x + 20.7, y)]).points
                     for x, y in ((0, 0), (5000.4, 3000.3)))
        for p, q in zip(near, far):              # the spans beside one in an open curve
            self.assertLess(math.dist((p[0] + 5000.4, p[1] + 3000.3), q[:2]), 0.005)

    def test_stroke_thickens_an_open_path(self):
        """A line drawn with a pen t wide, centred on it: square ends, mitred sharp corners."""
        bar = s3d.stroke([(0, 0), (100, 0)], 10)
        self.assertArea(bar, 1000, rel=1e-12)
        self.assertEqual(bar.bounds(), ((0.0, -5.0), (100.0, 5.0)))
        self.assertEqual(corners(bar), 4)
        sector = s3d.stroke(s3d.arc((0, 0), 50, 0, 90), 10)          # an annular sector
        self.assertArea(sector, math.pi / 4 * (55 ** 2 - 45 ** 2), rel=0.002)
        (x0, y0), (x1, y1) = sector.bounds()
        for got, want in ((x0, 0), (y0, 0), (x1, 55), (y1, 55)):
            self.assertAlmostEqual(got, want, delta=1e-9)
        self.assertEqual(corners(sector), 4, "the arc runs smooth between its square ends")
        bracket = s3d.stroke([(0, 0), (50, 0), (50, 50)], 10)       # an L: mitred, its corner sharp both sides
        self.assertArea(bracket, 10 * 100, rel=1e-12)
        self.assertEqual(corners(bracket), 6)
        self.assertEqual(bracket.bounds(), ((0.0, -5.0), (55.0, 50.0)))
        hook = s3d.stroke([(0, 0), (40, 0), s3d.tangent_arc((60, 20)), (60, 60)], 6)     # runs as poly takes them
        self.assertEqual(corners(hook), 4)
        plate = s3d.extrude("fender", s3d.stroke(s3d.arc((0, 0), 480, 180, 40), 18), 300, both=True)
        self.assertIn("s3d_edge:side", plate.data.attributes)
        with self.assertRaisesRegex(ValueError, r"stroke: the band 10 wide crosses itself .*tighter than t / 2 = 5"):
            s3d.stroke(s3d.arc((0, 0), 3, 0, 180), 10)
        with self.assertRaisesRegex(ValueError, "stroke: the band 10 wide crosses itself"):
            s3d.stroke([(0, 0), (100, 0), (50, 50), (50, -50)], 10)
        with self.assertRaisesRegex(ValueError, r"stroke: the path is closed .*s3d\.offset\(p, t\)"):
            s3d.stroke(s3d.circle(20), 2)
        with self.assertRaisesRegex(ValueError, r"stroke: the path ends where it starts"):
            s3d.stroke([(0, 0), (10, 0), (10, 10), (0, 0)], 2)
        with self.assertRaisesRegex(ValueError, "stroke: the point"):
            s3d.stroke([(0, 0, 0), (10, 0, 5)], 2)

    def test_wrap_is_the_convex_outline_round_profiles(self):
        """The outline a belt makes round its wheels."""
        def polygon_area(d):          # a circle is a polygon: what a disc of it covers
            n = len(s3d.circle(d).loops[0].pts)
            return n / 2 * math.sin(2 * math.pi / n) * d * d / 4
        pair = s3d.wrap(s3d.at(s3d.circle(40), x=-50), s3d.at(s3d.circle(40), x=50))      # a stadium
        self.assertArea(pair, 100 * 40 + polygon_area(40), rel=1e-3)
        self.assertEqual(corners(pair), 0)
        self.assertEqual(len(pair.loops), 1)
        (cx0, _), (cx1, _) = s3d.circle(40).bounds()
        (x0, y0), (x1, y1) = pair.bounds()
        self.assertAlmostEqual(x0, cx0 - 50, delta=1e-4)          # the wheels' own extremes
        self.assertAlmostEqual(x1, cx1 + 50, delta=1e-4)
        r, a, b, c = 15, (0, 0), (120, 0), (40, 70)                           # three wheels
        tri = abs((b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])) / 2
        perimeter = sum(math.dist(p, q) for p, q in ((a, b), (b, c), (c, a)))
        three = s3d.wrap([s3d.at(s3d.circle(2 * r), x=x, y=y) for x, y in (a, b, c)])     # a list is its elements
        self.assertArea(three, tri + perimeter * r + polygon_area(2 * r), rel=2e-3)
        self.assertEqual(corners(three), 0)
        horn = s3d.wrap(s3d.at(s3d.circle(40), x=-50), s3d.at(s3d.circle(40), x=50), (0, 80))   # a point keeps its corner
        self.assertEqual(corners(horn), 1)
        self.assertIn((0.0, 80.0), horn.loops[0].pts)
        inner = s3d.wrap(s3d.circle(100), s3d.at(s3d.circle(20), x=10))             # inside: it adds nothing
        self.assertEqual(sorted(inner.loops[0].pts), sorted(s3d.circle(100).loops[0].pts))
        belt = s3d.offset(three, 6) - three
        self.assertEqual(len(belt.loops), 2)
        self.assertArea(s3d.wrap(s3d.rect(40, 20), (0, 30)), 800 + 40 * 20 / 2, rel=1e-12)
        with self.assertRaisesRegex(ValueError, "wrap: the profiles and points given lie in a line"):
            s3d.wrap((0, 0), (10, 0), (20, 0))
        with self.assertRaisesRegex(ValueError, "wrap: the point"):
            s3d.wrap(s3d.circle(10), (0, 30, 5))

    def test_spline_and_text(self):
        self.assertEqual(corners(s3d.spline([(0, 0), (20, 5), (30, 20), (10, 30), (-5, 15)], closed=True)), 0)
        path = s3d.spline([(0, 0, 0), (10, 5, 3), (20, 0, 6)])
        self.assertEqual(path.points[0], (0.0, 0.0, 0.0))
        self.assertEqual(path.points[-1], (20.0, 0.0, 6.0))
        letters = s3d.text("A8", 10)
        self.assertEqual(len(letters.loops), 5, "A: outline and counter; 8: outline and two counters")


if __name__ == "__main__":
    unittest.main()
