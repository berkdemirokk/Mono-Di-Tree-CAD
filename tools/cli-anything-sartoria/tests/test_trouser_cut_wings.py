"""Independent, two-way checks on actual mirrored trouser CUTs; no sewing limit."""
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

SERIES = Path(os.environ.get("SARTORIA_TEST_TROUSER_SERIES",
                             ROOT.parents[1] / "work/photo-journey/teslim35-pantolon"))


def source_observation(pattern, code):
    evidence = {}
    state, _ = marker_quality._closure_report(pattern, evidence)
    assert state == "blocked"
    return next(q["cutObservation"] for q in evidence["foldedWaist"]["darts"] if q["piece"] == code)


def closure(job, folder):
    report = marker_quality.build_report(job, folder)
    return next(q for q in report["checks"] if q["id"] == "closure")


def projected(point, path):
    """Orthogonal projections on the measured polyline, with endpoints."""
    def hit(a, b):
        dx, dy = b[0]-a[0], b[1]-a[1]
        t = ((point[0]-a[0])*dx + (point[1]-a[1])*dy)/(dx*dx + dy*dy)
        t = min(1., max(0., t))
        return a[0]+t*dx, a[1]+t*dy

    return min((math.dist(point, q), i, q) for i, (a, b) in enumerate(zip(path, path[1:]))
               for q in (hit(a, b),))


def actual_wings(placed):
    mark, = [m for m in placed["marks"] if m["role"] == "dart"]
    first, pivot, last = mark["path"]
    ring = placed["cut"]

    def unit(foot):
        return [(b-a)/math.dist(foot, pivot) for a, b in zip(pivot, foot)]

    def reflect(q, axis):
        d = sum((x-y)*u for x, y, u in zip(q, pivot, axis))
        return [2*(a+d*u)-x for a, u, x in zip(pivot, axis, q)]

    def vertex(axis):
        x, y = pivot
        u, v = axis
        # In the original series all three support rays hit actual CUT vertices.
        candidates = [i for i, (px, py) in enumerate(ring)
                      if (px-x)*u + (py-y)*v > 0 and abs((px-x)*v - (py-y)*u) < 1e-7]
        i, = candidates
        return i

    a, b = unit(first), unit(last)
    i, j = vertex(a), vertex(b)
    crown = vertex([u+v for u, v in zip(a, b)])
    assert i < crown < j
    for label, roof, waist, axis in (
        ("centreWing", ring[i:crown+1], ring[:i+1][::-1], a),
        ("sideWing", ring[crown:j+1][::-1], ring[j:], b),
    ):
        folded = [reflect(q, axis) for q in roof]
        _, end, hit = projected(folded[-1], waist)
        waist = waist[:end+1] + [hit]
        yield label, max(projected(q, waist)[0] for q in folded), max(projected(q, folded)[0] for q in waist)


@unittest.skipUnless((SERIES / "EUR-36/kalip.json").is_file(), "Set SARTORIA_TEST_TROUSER_SERIES")
class TrouserCutWingTests(unittest.TestCase):
    def setUp(self):
        self.folder = SERIES / "EUR-36"
        self.pattern = json.loads((self.folder / "kalip.json").read_bytes())
        self.job = json.loads((self.folder / "marker.json").read_bytes())

    def test_one_mm_shift_of_adjacent_cut_changes_the_measured_return_only(self):
        before = source_observation(self.pattern, "M02")
        back = next(p for p in self.pattern["pieces"] if p["id"] == "M02")
        back["cut"][10][1] += 1.
        after = source_observation(self.pattern, "M02")
        for key in ("mouthResidualMm", "crownResidualMm", "centreWingLengthMm", "sideWingLengthMm"):
            self.assertAlmostEqual(before[key], after[key], delta=1e-9)
        self.assertNotEqual(before, after, "The 1 mm return shift is invisible in the CUT evidence")
        self.assertAlmostEqual(before["centreWing"]["wingToWaistMm"], .017046232, delta=1e-8)
        self.assertAlmostEqual(after["centreWing"]["wingToWaistMm"], .692367549, delta=1e-8)
        self.assertAlmostEqual(after["centreWing"]["waistToWingMm"], .996969365, delta=1e-8)
        self.assertAlmostEqual(before["sideWing"]["wingToWaistMm"],
                               after["sideWing"]["wingToWaistMm"], delta=1e-9)
        self.assertIsNone(after["acceptanceToleranceMm"])

    def test_placed_wings_are_measured_per_copy_in_all_sixteen_drawings(self):
        for size in range(32, 63, 2):
            folder = SERIES / f"EUR-{size}"
            job = json.loads((folder / "marker.json").read_bytes())
            self.assertEqual((job["model"], job["size"], job["sets"]), ("olcupantolon", size, 1))
            saved = copy.deepcopy(job)
            status = closure(job, folder)
            self.assertEqual(status["status"], "blocked", status["message"])
            self.assertEqual(job, saved)
            folded = status["evidence"]["foldedWaist"]
            self.assertIs(folded["physicalFit"], False)
            self.assertIs(folded["closedCutVerified"], False)
            rows = folded["copies"]
            panels = [q for page in job["layouts"] for q in page["pieces"] if q["code"] in ("M01", "M02")]
            self.assertEqual(len(panels), 4)
            self.assertEqual(len(rows), 4)
            self.assertEqual({(q["piece"], q["mirror"]) for q in rows},
                             {(k, side) for k in ("M01", "M02") for side in (True, False)})
            for placed in panels:
                with self.subTest(size=size, copy=placed["copyId"]):
                    row, = [q for q in rows if q["copyId"] == placed["copyId"]]
                    self.assertEqual(row["piece"], placed["code"])
                    self.assertEqual(row["id"], "BEL-PENS")
                    self.assertEqual(row["pressTo"], "ön orta" if row["piece"] == "M01" else "arka orta")
                    for key in ("mirror", "set", "copy"):
                        self.assertEqual(row[key], placed[key])
                    actual = row["cutObservation"]
                    self.assertIsNone(actual["acceptanceToleranceMm"])
                    for label, forward, reverse in actual_wings(placed):
                        self.assertAlmostEqual(actual[label]["wingToWaistMm"], forward, delta=1e-8)
                        self.assertAlmostEqual(actual[label]["waistToWingMm"], reverse, delta=1e-8)

    def test_unbound_or_incomplete_placed_data_cannot_reuse_template_proof(self):
        for fault in ("mark", "cut", "missing", "mirror", "disabled", "copyId"):
            with self.subTest(fault=fault):
                job = copy.deepcopy(self.job)
                page, panel = next((page, q) for page in job["layouts"] for q in page["pieces"]
                                   if q["code"] == "M02" and q["mirror"])
                dart = next(m for m in panel["marks"] if m["role"] == "dart")
                if fault == "mark":
                    dart["path"][1][0] += 1.
                elif fault == "cut":
                    panel["cut"][10][1] += 1.
                elif fault == "missing":
                    page["pieces"].remove(panel)
                elif fault == "mirror":
                    panel["mirror"] = False
                elif fault == "disabled":
                    dart["plot"] = False
                else:
                    panel["copyId"] = next(p["copyId"] for p in page["pieces"] if p is not panel)
                result = closure(job, self.folder)
                self.assertEqual(result["status"], "failed", result["message"])
                self.assertNotIn("copies", result["evidence"].get("foldedWaist", {}))

    def test_malformed_or_self_crossing_source_cut_cannot_supply_distances(self):
        for fault in ("open", "repeat", "nonfinite", "cross"):
            with self.subTest(fault=fault):
                pattern = copy.deepcopy(self.pattern)
                ring = pattern["pieces"][0]["cut"]
                if fault == "open":
                    ring.pop()
                elif fault == "repeat":
                    ring[11] = ring[10]
                elif fault == "nonfinite":
                    ring[10][1] = math.inf
                else:
                    ring[10], ring[11] = ring[11], ring[10]
                with self.assertRaises((ValueError, marker_quality._Issue)):
                    source_observation(pattern, "M01")


if __name__ == "__main__":
    unittest.main()
