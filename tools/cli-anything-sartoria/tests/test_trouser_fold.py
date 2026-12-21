"""Independent NET and CUT observations for the EUR 36 trouser study."""
import copy
import json
import math
import os
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agent-harness"))
from cli_anything.sartoria import marker_quality

PATTERN = Path(os.environ.get(
    "SARTORIA_TEST_TROUSER_PATTERN",
    ROOT.parents[1] / "work/photo-journey/fold-pantolon/EUR-36/kalip.json",
))


def wing_error(wing, pivot, foot, waist):
    """Reflect each measured vertex across the dart leg and project onto the seam."""
    x, y = pivot
    u, v = foot[0]-x, foot[1]-y

    def gap(point, a, b):
        dx, dy = b[0]-a[0], b[1]-a[1]
        if dx == dy == 0:
            return math.dist(point, a)
        t = ((point[0]-a[0])*dx + (point[1]-a[1])*dy) / (dx*dx + dy*dy)
        t = min(1., max(0., t))
        return math.dist(point, (a[0]+t*dx, a[1]+t*dy))

    errors = []
    for px, py in wing:
        t = ((px-x)*u + (py-y)*v) / (u*u + v*v)
        reflected = (2*(x+t*u)-px, 2*(y+t*v)-py)
        errors.append(min(gap(reflected,a,b) for a,b in zip(waist, waist[1:])))
    return max(errors)


def waist_data(piece):
    edge, = [e for e in piece["edges"] if e["id"] == "waist"]
    mark, = [m for m in piece["marks"] if m["id"] == "BEL-PENS" and m["role"] == "dart"]
    dart, = piece["darts"]
    a, pivot, b = mark["points"]
    path = edge["points"]
    left, right = path.index(a), path.index(b)
    # The cap annotation is rounded. Fold the actual vertex in the NET path.
    peak = min(range(left+1, right), key=lambda i: math.dist(path[i], dart["cap"]))
    return path, left, peak, right, pivot


def cut_hit(ring, pivot, through):
    """Intersect a positive ray and the actual CUT. Return point and walked station."""
    # Express the ray in a local frame where the NET reference is (1, 0).
    direction = through - pivot
    hits = []
    walked = 0.
    for a,b in zip(ring, ring[1:]):
        p, q = (a-pivot)/direction, (b-pivot)/direction
        if p.imag != q.imag:
            fraction = p.imag / (p.imag-q.imag)
            if 0 <= fraction <= 1:
                distance = p.real + fraction*(q.real-p.real)
                if distance > 0:
                    hits.append((distance, walked+fraction*abs(b-a)))
        walked += abs(b-a)
    first, station = min(hits)
    return pivot + first*direction, station


@unittest.skipUnless(PATTERN.is_file(), "Set SARTORIA_TEST_TROUSER_PATTERN to the EUR 36 trouser kalip.json")
class TrouserFoldTests(unittest.TestCase):
    def setUp(self):
        self.pattern = json.loads(PATTERN.read_bytes())
        self.assertEqual((self.pattern["kind"], self.pattern["size"], self.pattern["units"]),
                         ("olcupantolon", 36, "mm"))

    def test_two_real_net_wings_per_panel_leave_cut_and_physical_fit_open(self):
        evidence = {}
        original = copy.deepcopy(self.pattern)
        state, _ = marker_quality._closure_report(self.pattern, evidence)
        self.assertEqual(self.pattern, original)
        self.assertEqual(state, "blocked")
        folded = evidence["foldedWaist"]
        self.assertIs(folded["physicalFit"], False)
        self.assertIs(folded["closedCutVerified"], False)
        self.assertEqual(len(folded["darts"]), 2)
        rows = {row["piece"]: row for row in folded["darts"]}
        self.assertEqual(set(rows), {"M01", "M02"})
        for code, row in rows.items():
            with self.subTest(piece=code):
                piece, = [p for p in self.pattern["pieces"] if p["id"] == code]
                path, left, peak, right, pivot = waist_data(piece)
                self.assertEqual(piece["net"][:len(path)], path)
                self.assertLess(math.dist(path[peak], piece["darts"][0]["cap"]), .001)
                expected = {
                    "netCentreResidualMm": wing_error(path[left:peak+1], pivot, path[left], path[:left+1]),
                    "netSideResidualMm": wing_error(path[peak:right+1], pivot, path[right], path[right:]),
                }
                for field, measured in expected.items():
                    self.assertGreaterEqual(row[field], 0.)
                    self.assertLess(row[field], .001)
                    self.assertAlmostEqual(row[field], measured, delta=1e-8)

    def test_cut_mouth_crown_and_both_walked_wings_are_observations_only(self):
        evidence = {}
        state, _ = marker_quality._closure_report(self.pattern, evidence)
        self.assertEqual(state, "blocked")
        folded = evidence["foldedWaist"]
        self.assertIs(folded["closedCutVerified"], False)
        self.assertCountEqual([d["piece"] for d in folded["darts"]], ["M01","M02"])
        for dart in folded["darts"]:
            with self.subTest(piece=dart["piece"]):
                piece, = [p for p in self.pattern["pieces"] if p["id"] == dart["piece"]]
                path, left, peak, right, origin = waist_data(piece)
                pivot = complex(*origin)
                net = [complex(*p) for p in piece["net"]]
                self.assertEqual(piece["net"][:len(path)], path)
                ring = [complex(*p) for p in piece["cut"]]
                self.assertEqual(ring[0], ring[-1])
                a, sa = cut_hit(ring, pivot, net[left])
                crown, sc = cut_hit(ring, pivot, net[peak])
                b, sb = cut_hit(ring, pivot, net[right])
                self.assertLess(sa, sc)
                self.assertLess(sc, sb)
                # Rotate the side onto the centre leg without scaling. Reflect
                # the crown across the centre leg to locate the other flap.
                centre = (net[left]-pivot) / abs(net[left]-pivot)
                side = (net[right]-pivot) / abs(net[right]-pivot)
                rotation = centre * side.conjugate()
                turned_b = pivot + rotation*(b-pivot)
                turned_crown = pivot + rotation*(crown-pivot)
                reflected = pivot + centre**2 * (crown-pivot).conjugate()
                expected = {"mouthResidualMm": abs(a-turned_b),
                            "crownResidualMm": abs(reflected-turned_crown),
                            "centreWingLengthMm": sc-sa,
                            "sideWingLengthMm": sb-sc}
                for field, measured in expected.items():
                    # Compare calculations only. No limit on the physical gap.
                    self.assertAlmostEqual(dart["cutObservation"][field], measured, delta=1e-8)

    def rejected(self, pattern):
        with self.assertRaises((marker_quality._Issue, ValueError)) as error:
            marker_quality._closure_report(pattern, {})
        if isinstance(error.exception, marker_quality._Issue):
            self.assertEqual(error.exception.status, "failed")

    def test_moved_interior_cap_vertex_on_either_wing_is_rejected(self):
        for code, direction in (("M01", -1), ("M02", 1)):
            with self.subTest(piece=code, wing=direction):
                pattern = copy.deepcopy(self.pattern)
                piece, = [p for p in pattern["pieces"] if p["id"] == code]
                path, left, peak, right, pivot = waist_data(piece)
                i = peak + direction
                self.assertTrue(left < i < right)
                # Keep the NET ring and named edge in sync. The cap peak, feet,
                # declared check results and closed waist length remain unchanged.
                self.assertEqual(piece["net"][i], path[i])
                path[i][1] += 1
                piece["net"][i][1] += 1
                if direction < 0:
                    gap = wing_error(path[left:peak+1], pivot, path[left], path[:left+1])
                else:
                    gap = wing_error(path[peak:right+1], pivot, path[right], path[right:])
                self.assertGreater(gap, .001)
                self.rejected(pattern)

    def test_displaced_sewn_mark_cannot_reuse_unchanged_dart_data(self):
        piece, = [p for p in self.pattern["pieces"] if p["id"] == "M02"]
        mark, = [m for m in piece["marks"] if m["id"] == "BEL-PENS" and m["role"] == "dart"]
        self.assertEqual(mark["points"], piece["darts"][0]["points"])
        mark["points"][1][0] += 1
        self.rejected(self.pattern)


if __name__ == "__main__":
    unittest.main()
