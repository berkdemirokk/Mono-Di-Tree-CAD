"""Düz etek EUR 36. Independent measurements on the actual waist and cut ring."""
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
    "SARTORIA_TEST_SKIRT_PATTERN",
    ROOT.parents[1] / "work/photo-journey/delivery-etek/EUR-36/kalip.json",
))


def reflect(point, pivot, leg):
    # Mirror through the foot of the orthogonal projection onto the leg.
    vector = leg - pivot
    projection = pivot + vector * ((point-pivot)*vector.conjugate()).real / abs(vector)**2
    return 2*projection - point


def distance(point, path):
    def gap(a, b):
        direction = b-a
        if not direction:
            return abs(point-a)
        t = ((point-a)/direction).real
        return abs(point-(a+max(0, min(1, t))*direction))
    return min(gap(a,b) for a,b in zip(path, path[1:]))


def locations(piece, dart):
    ring = piece["cut"][:-1]
    tips = []
    for side in ("A", "B"):
        notch, = [n for n in piece["notches"] if n["edge"] == "bel" and n["id"] == dart["id"]+side]
        tip, = [i for i,p in enumerate(ring) if math.dist(p, notch["tip"]) < 1e-6]
        tips.append(tip)
    # The two V tips flank one roof vertex between their inner mouth ends.
    roof, = range(tips[0]+2, tips[1]-1)
    return tips[0], roof, tips[1]


def residuals(piece, dart):
    # No use of source check results, closedDarts or precomputed notch centres.
    mark, = [m for m in piece["marks"] if m["id"] == dart["id"] and m["role"] == "sewn_dart"]
    net = [complex(*p) for p in piece["net"]]
    cut = [complex(*p) for p in piece["cut"]]
    a, pivot, b = (complex(*p) for p in mark["points"])
    i = net.index(a)
    assert net[i+2] == b
    left, roof, _ = locations(piece, dart)
    mouth = (cut[left-1] + cut[left+1])/2
    folded_net = reflect(net[i+1], pivot, a)
    folded_cut = reflect(cut[roof], pivot, mouth)
    rotation = (a-pivot) / (b-pivot)
    turned = pivot + (cut[roof]-pivot) * (rotation/abs(rotation))
    return {"netResidualMm": distance(folded_net, net[:i+1]),
            "cutResidualMm": distance(folded_cut, cut),
            "oppositeResidualMm": abs(turned-folded_cut)}


@unittest.skipUnless(PATTERN.is_file(), "Set SARTORIA_TEST_SKIRT_PATTERN to the EUR 36 skirt kalip.json")
class FoldedSkirtTests(unittest.TestCase):
    def setUp(self):
        self.pattern = json.loads(PATTERN.read_bytes())
        self.assertEqual((self.pattern["kind"], self.pattern["size"], self.pattern["units"]),
                         ("duzetek", 36, "mm"))
        self.darts = {(p["id"], d["id"]): (p,d) for p in self.pattern["pieces"] for d in (p.get("darts") or [])}
        self.assertEqual(set(self.darts), {("D01","F1"), ("D02","B1"), ("D02","B2")})

    def test_three_folded_roofs_match_the_real_net_cut_and_opposite_flap(self):
        before = copy.deepcopy(self.pattern)
        result = marker_quality._skirt_fold(self.pattern)
        self.assertEqual(self.pattern, before)
        rows = {(r["piece"], r["id"]): r for r in result["darts"]}
        self.assertEqual(len(result["darts"]), 3)
        self.assertEqual(rows.keys(), self.darts.keys())
        worst = 0.
        for key, (piece, dart) in self.darts.items():
            with self.subTest(dart=key):
                for name, expected in residuals(piece, dart).items():
                    self.assertLessEqual(expected, .001)
                    self.assertAlmostEqual(rows[key][name], expected, delta=1e-8)
                    worst = max(worst, expected)
        self.assertAlmostEqual(result["maxResidualMm"], worst, delta=1e-8)

    def rejected(self):
        with self.assertRaises((marker_quality._Issue, ValueError)):
            marker_quality._skirt_fold(self.pattern)

    def test_front_sewn_dart_cannot_be_left_only_or_suppressed(self):
        for field, value in (("copyScope", "wearer-left-only"), ("plot", False)):
            with self.subTest(field=field):
                pattern = copy.deepcopy(self.pattern)
                front, = [p for p in pattern["pieces"] if p["id"] == "D01"]
                mark, = [m for m in front["marks"] if m["id"] == "F1" and m["role"] == "sewn_dart"]
                self.assertIsNone(mark.get("copyScope"))
                self.assertIs(mark.get("plot", True), True)
                mark[field] = value
                with self.assertRaises((marker_quality._Issue, ValueError)):
                    marker_quality._skirt_fold(pattern)

    def test_cut_roof_moved_but_the_two_notches_are_intact(self):
        piece, dart = self.darts["D01", "F1"]
        _, roof, _ = locations(piece, dart)
        piece["cut"][roof][1] -= 1
        self.assertGreater(residuals(piece,dart)["cutResidualMm"], .001)
        self.rejected()

    def test_v_mouth_changed_without_moving_its_recorded_tip(self):
        piece, dart = self.darts["D02", "B1"]
        left, _, _ = locations(piece, dart)
        piece["cut"][left-1][0] += 1
        self.assertGreater(residuals(piece,dart)["oppositeResidualMm"], .001)
        self.rejected()

    def test_net_roof_moved_in_both_contour_and_waist_edge(self):
        piece, dart = self.darts["D02", "B2"]
        waist, = [e for e in piece["edges"] if e["id"] == "bel"]
        for path in (piece["net"], waist["points"]):
            path[path.index(dart["crown"])][1] -= 1
        dart["crown"][1] -= 1
        self.assertGreater(residuals(piece,dart)["netResidualMm"], .001)
        self.rejected()


if __name__ == "__main__":
    unittest.main()
