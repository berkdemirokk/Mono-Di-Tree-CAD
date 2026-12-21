"""Walk the skirt's waistband and centre back using real, unmodified source files."""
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


SERIES = Path(os.environ.get("SARTORIA_TEST_SKIRT_SERIES",
                             ROOT.parents[1] / "work/photo-journey/teslim11-etek"))


def load(size):
    path = SERIES / f"EUR-{size}" / "kalip.json"
    if not path.is_file():
        raise FileNotFoundError(f"Set SARTORIA_TEST_SKIRT_SERIES to the skirt series containing {path.parent.name}")
    pattern = json.loads(path.read_bytes())
    if (pattern["kind"], pattern["size"], pattern["units"]) != ("duzetek", size, "mm"):
        raise AssertionError("Wrong skirt fixture")
    return pattern


def notch(piece, edge, name):
    result, = [n for n in piece["notches"] if n["edge"] == edge and n["id"] == name]
    return result


def tip_index(piece, mark):
    index, = [i for i, p in enumerate(piece["cut"][:-1]) if math.dist(p, mark["tip"]) < 1e-6]
    return index


def shift_v_and_station(piece, mark, axis):
    # Both the inner band and centre back run toward smaller coordinates.
    # Move the whole mouth and tip, retaining V width/depth and local alignment.
    # Even the reported stations follow the new V. Only its sewing target differs.
    edge, = [e for e in piece["edges"] if e["id"] == mark["edge"]]
    start, stop = edge["points"]
    length = math.dist(start, stop)
    if start[axis] <= stop[axis] or start[1-axis] != stop[1-axis]:
        raise AssertionError("Fixture edge is no longer a descending straight line")
    i = tip_index(piece, mark)
    for p in piece["cut"][i-1:i+2] + [mark["center"], mark["tip"], mark["netXY"]]:
        p[axis] += 2
    mark["netStationMm"] = math.dist(start, mark["netXY"])
    mark["s"] = mark["netStationMm"] / length
    mark["cutStationMm"] -= 2


class SkirtAssemblyTests(unittest.TestCase):
    def assembly(self, pattern):
        before = copy.deepcopy(pattern)
        evidence = {}
        status, _ = marker_quality._seams(pattern, evidence)
        self.assertIn(status, ("blocked", "pass"))
        self.assertEqual(pattern, before)
        result = evidence["skirtAssembly"]
        self.assertIs(result["physicalFitVerified"], False)
        self.assertEqual(result["quarterRoles"], ["back", "front", "front", "back"])
        self.assertEqual(result["foldedNotchPairs"], 3)
        stations = result["bandStationsMm"]
        self.assertEqual(len(stations), 5)
        self.assertTrue(all(a < b for a, b in zip(stations, stations[1:])))
        return stations, result["backCenterMm"]

    def test_eur36_walks_four_closed_waist_sections_and_three_centre_back_intervals(self):
        stations, centre = self.assembly(load(36))
        for value, target in zip(stations, [0, 168.724801, 350, 531.275199, 700], strict=True):
            self.assertAlmostEqual(value, target, delta=1e-6)
        self.assertAlmostEqual(centre["vent"], 187, delta=1e-6)
        self.assertAlmostEqual(centre["zipBelowWaist"], 180, delta=1e-6)
        self.assertAlmostEqual(centre["sewnMiddle"], 237.324773, delta=1e-6)

    def test_eur62_uses_its_own_band_and_back(self):
        pattern = load(62)
        stations, centre = self.assembly(pattern)
        pieces = {p["id"]: p for p in pattern["pieces"]}
        front, back = (pieces[k]["closedWaistMm"] for k in ("D01", "D02"))
        for a, b, expected in zip(stations[:-1], stations[1:], [back, front, front, back], strict=True):
            self.assertAlmostEqual(b - a, expected, delta=.001)
        waist = 10 * pattern["body"]["waistCm"] + pattern["params"]["waistEaseMm"]
        self.assertAlmostEqual(stations[-1], waist, delta=.001)
        start, end = next(e["points"] for e in pieces["D02"]["edges"] if e["id"] == "orta")
        vent = notch(pieces["D02"], "orta", "YIRTMAC")["netXY"]
        zipper = notch(pieces["D02"], "orta", "FERMUAR")["netXY"]
        for name, interval in (("vent", (start, vent)), ("sewnMiddle", (vent, zipper)),
                               ("zipBelowWaist", (zipper, end))):
            self.assertAlmostEqual(centre[name], math.dist(*interval), delta=.001)

    def rejected(self, pattern):
        with self.assertRaises(marker_quality._Issue) as caught:
            marker_quality._seams(pattern, {})
        self.assertEqual(caught.exception.status, "failed")

    def test_inner_band_v_can_be_locally_coherent_but_wrong_when_folded(self):
        pattern = load(36)
        band = next(p for p in pattern["pieces"] if p["id"] == "D03")
        shift_v_and_station(band, notch(band, "iç", "YAN_1"), 0)
        self.rejected(pattern)

    def test_swapping_both_side_ids_preserves_pairs_but_reverses_sewing_order(self):
        pattern = load(36)
        band = next(p for p in pattern["pieces"] if p["id"] == "D03")
        for edge in ("dış", "iç"):
            a, b = notch(band, edge, "YAN_1"), notch(band, edge, "YAN_2")
            a["id"], b["id"] = b["id"], a["id"]
        self.rejected(pattern)

    def test_fold_axis_must_remain_on_the_band_midline(self):
        pattern = load(36)
        band = next(p for p in pattern["pieces"] if p["id"] == "D03")
        fold, = [m for m in band["marks"] if m["role"] == "fold"]
        fold["points"][-1][1] += 2
        self.rejected(pattern)

    def test_back_zip_requires_actual_cut_tip_station_and_correct_identity(self):
        for defect in ("cut-tip", "station", "moved-v", "swapped-ids"):
            with self.subTest(defect=defect):
                pattern = load(36)
                back = next(p for p in pattern["pieces"] if p["id"] == "D02")
                zipper = notch(back, "orta", "FERMUAR")
                if defect == "cut-tip":
                    back["cut"][tip_index(back, zipper)][1] += 0.5
                elif defect == "station":
                    zipper["netStationMm"] += 2
                elif defect == "moved-v":
                    shift_v_and_station(back, zipper, 1)
                else:
                    vent = notch(back, "orta", "YIRTMAC")
                    zipper["id"], vent["id"] = vent["id"], zipper["id"]
                self.rejected(pattern)


if __name__ == "__main__":
    unittest.main()
