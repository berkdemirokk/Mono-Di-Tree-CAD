"""Independent NET assembly acceptance on two real olcupantolon studies.

Source: olcupantolon.py:147-169,183, pantolon.py:282-303,
agprova.py:95-99,129-140 and altyay/pantolon_yay.py:210-226,242-264.
No sample or physical sewing approval is inferred here.
"""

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
                             ROOT.parents[1] / "work/photo-journey/teslim14-pantolon"))
STOPS = ("SOL-ARKA-YAN", "ARKA-ORTA", "SAG-YAN", "ON-ORTA", "SOL-ON-YAN")


def load(size):
    path = SERIES / f"EUR-{size}" / "kalip.json"
    if not path.is_file():
        raise FileNotFoundError(f"Set SARTORIA_TEST_TROUSER_SERIES to the series containing {path.parent.name}")
    pattern = json.loads(path.read_bytes())
    if (pattern["kind"], pattern["size"], pattern["units"]) != ("olcupantolon", size, "mm"):
        raise AssertionError("Wrong trouser fixture")
    if [p["id"] for p in pattern["pieces"]] != ["M01", "M02", "M03"]:
        raise AssertionError("Expected the two trouser panels and complete band")
    return pattern


def one(items, **identity):
    row, = [item for item in items if all(item[key] == value for key, value in identity.items())]
    return row


def closed_waist(piece):
    # The two dart feet are NET vertices. Walk the sewn spans without the roof.
    path = one(piece["edges"], id="waist")["points"]
    a, _, b = one(piece["darts"], id="BEL-PENS")["points"]
    i, j = path.index(a), path.index(b)
    if not 0 < i < j < len(path)-1:
        raise AssertionError("Dart feet no longer delimit the waist intake")
    return sum(math.dist(path[k], path[k+1]) for k in range(len(path)-1) if k < i or k >= j)


def move_v(band, mark, dx):
    # Retain V shape, depth, centre, station and metadata. Moving the two
    # corresponding notches together also preserves their folded coincidence.
    index = band["cut"].index(mark["tip"])
    for point in band["cut"][index-1:index+2] + [mark["netXY"], mark["tip"], mark["center"]]:
        point[0] += dx
    start, end = one(band["edges"], id=mark["edge"])["points"]
    mark["netStationMm"] = math.dist(start, mark["netXY"])
    mark["s"] = mark["netStationMm"] / math.dist(start, end)
    mark["cutStationMm"] += dx if end[0] > start[0] else -dx


class TrouserAssemblyTests(unittest.TestCase):
    def test_walk_both_band_edges_and_left_opening_at_two_real_sizes(self):
        for size, back, front in [(36, 178, 172), (62, 348, 342)]:
            with self.subTest(size=size):
                source = load(size)
                before = copy.deepcopy(source)
                evidence = {}
                status, _ = marker_quality._seams(source, evidence)
                self.assertIn(status, ("blocked", "pass"))
                self.assertEqual(source, before)
                result = evidence["trouserAssembly"]
                self.assertIs(result["physicalFitVerified"], False)
                self.assertEqual(result["quarterRoles"], ["back", "back", "front", "front"])
                self.assertEqual(result["foldedNotchPairs"], 4)
                stations = result["bandStationsMm"]
                self.assertEqual(len(stations), 5)
                self.assertEqual(stations[0], 0)
                f, b, band = source["pieces"]
                target = 10*source["body"]["waistCm"] + source["params"]["waistEaseMm"]
                self.assertEqual(target, 2*(back+front))
                for key, expected, reference in [
                    ("foldWidthMm", 35, "Kemer kıvrım kaydı"),
                    ("overlapMm", 25, "Kemer kapama kaydı"),
                    ("zipBelowWaistMm", 200, "M01 fermuar sonu"),
                    ("zipBelowWaistMm", 200, "M02 fermuar sonu"),
                ]:
                    self.assertAlmostEqual(result[key], expected,
                                           delta=one(source["checks"], name=reference)["tolerance"])
                self.assertAlmostEqual(stations[-1], target, delta=one(source["checks"], name="Kapalı bel")["tolerance"])
                for edge in ("attachOuter", "attachInner"):
                    seam = one(band["edges"], id=edge)["points"]
                    origin = seam[0] if edge == "attachOuter" else seam[-1]
                    for i, panel in enumerate((b, b, f, f)):
                        start, stop = STOPS[i:i+2]
                        row = one(source["sewnSegments"]["trouser"], pieceA=panel["id"], pieceB="M03",
                                  segmentA="waist", segmentB=edge, startNotchPair=start, endNotchPair=stop)
                        tol = row["allowedResidualMm"]
                        notch = one(band["notches"], edge=edge, id=stop)
                        actual = stations[i+1] - stations[i]
                        self.assertAlmostEqual(stations[i+1], math.dist(origin, notch["netXY"]), delta=tol)
                        self.assertAlmostEqual(actual, closed_waist(panel), delta=tol)
                        self.assertAlmostEqual(actual, back if i < 2 else front, delta=tol)
                        self.assertAlmostEqual(actual, row["lengthBmm"], delta=tol)
                    self.assertAlmostEqual(math.dist(*seam), target + result["overlapMm"],
                                           delta=one(source["checks"], name="Kemer kapama "+edge)["tolerance"])

    def rejected(self, source, status="failed"):
        evidence = {}
        with self.assertRaises(marker_quality._Issue) as caught:
            marker_quality._seams(source, evidence)
        self.assertEqual(caught.exception.status, status)
        self.assertNotIn("trouserAssembly", evidence)

    def test_quarters_must_match_the_actual_dart_closed_waist(self):
        for code in ("M01", "M02"):
            with self.subTest(panel=code):
                source = load(36)
                panel = one(source["pieces"], id=code)
                waist = one(panel["edges"], id="waist")["points"]
                dart = one(panel["darts"], id="BEL-PENS")
                displaced = waist[waist.index(dart["points"][0])-1]
                dart["points"][0] = displaced[:]
                one(panel["marks"], id="BEL-PENS")["points"][0] = displaced[:]
                # Unmodified waistStudy, sewing table and original local success flags.
                self.rejected(source)

    def test_fold_and_quarter_order_are_independent_of_local_notch_shape(self):
        for defect in ("inner-station", "both-stations", "swapped-ids", "cut-tip", "cut-mouth", "fold-axis"):
            with self.subTest(defect=defect):
                source = load(62)
                band = source["pieces"][2]
                inner = one(band["notches"], edge="attachInner", id="SAG-YAN")
                if defect in ("inner-station", "both-stations"):
                    move_v(band, inner, 2)
                    if defect == "both-stations":
                        move_v(band, one(band["notches"], edge="attachOuter", id="SAG-YAN"), 2)
                elif defect == "swapped-ids":
                    for edge in ("attachOuter", "attachInner"):
                        a = one(band["notches"], edge=edge, id="ARKA-ORTA")
                        b = one(band["notches"], edge=edge, id="ON-ORTA")
                        a["id"], b["id"] = b["id"], a["id"]
                elif defect == "fold-axis":
                    one(band["marks"], id="UST-KAT")["points"][1][1] += 2
                else:
                    i = band["cut"].index(inner["tip"])
                    band["cut"][i if defect == "cut-tip" else i-1][0] += 0.5
                self.rejected(source)

    def test_left_extension_closure_and_fastener_are_not_sewn_waist(self):
        for defect in ("side", "overlap", "ON-SOL-UZANTI", "KOPCA-GOZ", "KOPCA-KANCA"):
            with self.subTest(defect=defect):
                source = load(36)
                band = source["pieces"][2]
                if defect == "side":
                    band["closure"]["wearerSide"] = "right"
                elif defect == "overlap":
                    band["closure"]["overlapMm"] += 5
                else:
                    for point in one(band["marks"], id=defect)["points"]:
                        point[0] += 2
                self.rejected(source)

    def test_folded_alignment_cannot_replace_the_original_closure_and_fastener_strokes(self):
        # pantolon.band_piece fixes the axis endpoints at y=4/66 and draws
        # 4 mm horizontal eye/hook strokes at y=18/52. These are source
        # coordinates, not tolerances for sewing on the physical garment.
        for defect in ("axis-collapsed", "axis-truncated", "paired-offset", "paired-shortening"):
            with self.subTest(defect=defect):
                source = load(36)
                marks = source["pieces"][2]["marks"]
                axis = one(marks, id="ON-SOL-UZANTI")["points"]
                eye = one(marks, id="KOPCA-GOZ")["points"]
                hook = one(marks, id="KOPCA-KANCA")["points"]
                self.assertEqual([p[1] for p in axis], [4, 66])
                if defect == "axis-collapsed":
                    axis[1] = axis[0][:]
                elif defect == "axis-truncated":
                    axis[1][1] -= 5
                elif defect == "paired-offset":
                    for a, b in zip(eye, hook, strict=True):
                        a[1] += 5
                        b[1] -= 5
                else:
                    for line in (eye, hook):
                        line[0][0] += 1
                        line[1][0] -= 1
                # Relative alignment, centres in x and the closure x still match.
                for a, b in zip(eye, hook, strict=True):
                    self.assertEqual((b[0]-a[0], a[1]+b[1]), (700, 70))
                self.assertEqual([p[0] for p in axis], [700, 700])
                self.rejected(source)

    def test_both_faces_can_agree_locally_but_miss_the_absolute_front_centre(self):
        source = load(36)
        front, back, band = source["pieces"]
        f, b = closed_waist(front), closed_waist(back)
        for edge in ("attachOuter", "attachInner"):
            # Keep both complete V cuts aligned and the adjacent interval errors
            # individually below their recorded tolerances. The accumulated error
            # at ON-ORTA exceeds its independent NET target (agprova.py:138-139).
            tol = one(source["checks"], name=f"M03 ON-ORTA {edge} NET")["tolerance"]
            previous = 0
            for i, factor in enumerate((0, 0.7, 1.4, 0.7)):
                start, end = STOPS[i:i+2]
                mark = one(band["notches"], edge=edge, id=end)
                move_v(band, mark, factor*tol)
                station = mark["netXY"][0]
                row = one(source["sewnSegments"]["trouser"], pieceB="M03", segmentB=edge,
                          startNotchPair=start, endNotchPair=end)
                self.assertLess(abs(station-previous-row["lengthBmm"]), row["allowedResidualMm"])
                if end == "ON-ORTA":
                    self.assertGreater(abs(station-(2*b+f)), tol)
                previous = station
        self.rejected(source)

    def test_v_depth_requires_its_own_source_measurement_and_limit(self):
        for defect in ("missing-check", "missing-limit", "contradictory-target"):
            with self.subTest(defect=defect):
                source = load(62)
                row = one(source["checks"], name="M03 ON-ORTA attachInner V boyu")
                self.assertEqual(row["target"], 3.2)
                if defect == "missing-check":
                    source["checks"].remove(row)
                elif defect == "missing-limit":
                    del row["tolerance"]
                else:
                    row["target"] += 1
                self.rejected(source, "failed" if defect == "contradictory-target" else "blocked")

    def test_left_zip_must_follow_both_directed_side_seams_and_the_transfer_line(self):
        for code in ("M01", "M02"):
            for defect in ("station", "stop", "copy", "scope", "transfer"):
                with self.subTest(panel=code, defect=defect):
                    source = load(62)
                    panel = one(source["pieces"], id=code)
                    stop = panel["zip"]
                    mark = one(panel["marks"], id="FERMUAR-SOL")
                    if defect == "station":
                        stop["sewnStationFromWaistMm"] += 2
                    elif defect == "stop":
                        stop["stopNet"][0] += 2
                    elif defect == "copy":
                        stop["copy"] = "giyenin sağı"
                    elif defect == "scope":
                        mark["copyScope"] = "both"
                    else:
                        mark["points"][1][1] += 2
                    self.rejected(source)

    def test_each_band_pair_is_bound_to_the_size_and_sewing_table(self):
        for edge in ("attachOuter", "attachInner"):
            for key in ("size", "lengthAmm", "lengthBmm"):
                with self.subTest(edge=edge, key=key):
                    source = load(36)
                    row = one(source["sewnSegments"]["trouser"], pieceB="M03", segmentB=edge, endNotchPair="ON-ORTA")
                    row[key] += 2
                    self.rejected(source)

    def test_missing_source_tolerance_cannot_be_replaced_with_a_default(self):
        for name in ("Katlı kemer ARKA-ORTA", "Kemer kopça konumu", "M01 fermuar sonu", "M02 fermuar aktarma"):
            with self.subTest(missing=name):
                source = load(62)
                source["checks"].remove(one(source["checks"], name=name))
                self.rejected(source, "blocked")


if __name__ == "__main__":
    unittest.main()
