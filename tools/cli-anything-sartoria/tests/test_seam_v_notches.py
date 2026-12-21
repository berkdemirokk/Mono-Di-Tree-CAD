"""Read the real V cuts at paired skirt and trouser seams, in source mm.

Set SARTORIA_TEST_SKIRT_SERIES and SARTORIA_TEST_TROUSER_SERIES to the
released series folders. Mutations below affect in-memory copies only.
"""
import copy
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agent-harness"))
from cli_anything.sartoria import marker_quality


def source(key, default):
    series = Path(os.environ.get(f"SARTORIA_TEST_{key}_SERIES", ROOT.parents[1] / "work/photo-journey" / default))
    return Path(os.environ.get(f"SARTORIA_TEST_{key}_PATTERN", series / "EUR-36/kalip.json"))


SAMPLES = {
    "duzetek": (source("SKIRT", "teslim30-etek"), ("D01", "D02"), {"yan": ("BASEN",)}),
    "olcupantolon": (source("TROUSER", "teslim30-pantolon"), ("M01", "M02"),
                     {"side": ("YAN-BASEN", "YAN-UYLUK", "YAN-DIZ"), "inseam": ("IC-UYLUK", "IC-DIZ")}),
}


def locate(pattern, code, edge, name):
    piece, = (p for p in pattern["pieces"] if p["id"] == code)
    mark, = (n for n in piece["notches"] if n["edge"] == edge and n["id"] == name)
    i, = (i for i, p in enumerate(piece["cut"][:-1]) if math.dist(p, mark["tip"]) < 1e-8)
    return piece, mark, i


def point_at(points, station):
    for a, b in zip(points, points[1:]):
        if station <= abs(b-a):
            return a + (b-a) * (station/abs(b-a))
        station -= abs(b-a)
    raise AssertionError("Station beyond the NET edge")


def split_leg(piece, tip, fractions):
    a, b = piece["cut"][tip:tip+2]
    points = [[x + t*(y-x) for x, y in zip(a, b)] for t in fractions]
    piece["cut"][tip+1:tip+1] = points
    piece["corners"] = [j if j <= tip else j+len(points) for j in piece["corners"]]


def move_hip_to_vertex_57(piece, mark, i):
    """Move the complete V from NET vertex 55 to 57 on the released skirt."""
    path = next(e["points"] for e in piece["edges"] if e["id"] == "yan")
    net = [complex(*p) for p in path]
    cut = [complex(*p) for p in piece["cut"]]
    old = complex(*mark["center"])
    # The next two uncut mitres are still present in the original ring.
    before, center, after = cut[i+2:i+5]
    if min(abs(before-center), abs(after-center)) < 1.35:
        raise AssertionError("Missing uncut shoulder witnesses")
    a = center + 1.25*(before-center)/abs(before-center)
    b = center + 1.25*(after-center)/abs(after-center)
    tip = center + 3.2*(net[57]-center)/abs(net[57]-center)
    cut[i-1:i+4] = [old, before, a, tip, b]
    piece["cut"] = [[p.real, p.imag] for p in cut]
    piece["cutAreaMm2"] = abs(sum((a.conjugate()*b).imag for a, b in zip(cut, cut[1:]))) / 2
    piece["corners"] = [j+2 if i-1 <= j <= i+1 else j for j in piece["corners"]]
    lengths = [abs(b-a) for a, b in zip(net, net[1:])]
    station = sum(lengths[:57])
    mark.update(netXY=path[57].copy(), netStationMm=station, s=station/sum(lengths),
                center=[center.real, center.imag], tip=[tip.real, tip.imag],
                cutStationMm=mark["cutStationMm"] + abs(before-old) + abs(center-before))


def distort(piece, mark, i, variant):
    cut = [complex(*p) for p in piece["cut"]]
    center = complex(*mark["center"])
    if variant == "outward":
        cut[i] = 2*center - cut[i]  # Same length, opposite direction.
    elif variant == "shallow":
        cut[i] = (cut[i]+center)/2
    elif variant == "narrow":
        for j in (i-1, i+1):
            cut[j] = (cut[j]+center)/2
    elif variant == "off-axis":
        # Move the entire V along the local tangent, along with its CUT records.
        # Mouth, depth and direction stay unchanged. NET feet stay authentic.
        tangent = (cut[i+1]-cut[i-1])/abs(cut[i+1]-cut[i-1])
        for j in (i-1, i, i+1):
            cut[j] += 0.75*tangent
        center += 0.75*tangent
        mark["center"] = [center.real, center.imag]
        mark["cutStationMm"] += 0.75
    elif variant == "detached-tip":
        cut[i] = (cut[i]+center)/2  # Leave the metadata intact.
    else:
        raise AssertionError(variant)
    if variant != "detached-tip":
        mark["tip"] = [cut[i].real, cut[i].imag]
    piece["cut"] = [[p.real, p.imag] for p in cut]
    piece["cutAreaMm2"] = abs(sum((a.conjugate()*b).imag for a, b in zip(cut, cut[1:]))) / 2


@unittest.skipUnless(all(s[0].is_file() for s in SAMPLES.values()), "Set both EUR 36 series paths")
class SeamVNotchTests(unittest.TestCase):
    def sources(self):
        for model, (path, codes, edges) in SAMPLES.items():
            job = json.loads(path.with_name("marker.json").read_bytes())
            raw = path.read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), job["sources"]["kalip.json"])
            pattern = json.loads(raw)
            self.assertEqual((pattern["kind"], pattern["size"], pattern["units"]), (model, 36, "mm"))
            yield pattern, codes, edges

    def test_real_cut_notches_on_directed_net_edges(self):
        for pattern, codes, edges in self.sources():
            with self.subTest(model=pattern["kind"]):
                before = copy.deepcopy(pattern)
                evidence = {}
                state, _ = marker_quality._seams(pattern, evidence)
                self.assertEqual(state, "blocked")  # A digital match does not establish sewn fit.
                self.assertEqual(pattern, before)
                self.assertIn("seamVNotches", evidence)
                measured = evidence["seamVNotches"]
                self.assertIs(measured["physicalFitVerified"], False)
                self.assertEqual(measured["pairCount"], sum(map(len, edges.values())))
                keys = [(p, e, n) for p in codes for e in edges for n in edges[e]]
                rows = measured["rows"]
                self.assertCountEqual([(r["piece"], r["edge"], r["id"]) for r in rows], keys)
                for row in rows:
                    piece, mark, i = locate(before, row["piece"], row["edge"], row["id"])
                    edge, = (e for e in piece["edges"] if e["id"] == row["edge"])
                    points = [complex(*p) for p in edge["points"]]
                    station = mark["s"] * sum(abs(a-b) for a, b in zip(points, points[1:]))
                    self.assertAlmostEqual(row["netStationMm"], station, delta=1e-6)
                    self.assertLess(abs(point_at(points, station)-complex(*mark["netXY"])), 1e-6)
                    t = point_at(points, station+0.10) - point_at(points, station-0.10)
                    a, tip, b = (complex(*p) for p in piece["cut"][i-1:i+2])
                    vector = tip - complex(*mark["center"])
                    self.assertLess(abs(vector - 3.2j*t/abs(t)), 1e-6)
                    self.assertIs(row["inward"], True)
                    self.assertAlmostEqual(row["tipDepthMm"], abs(vector), delta=1e-6)
                    # The 2.5 mm pre-notch walk is not necessarily the straight chord.
                    self.assertAlmostEqual(row["mouthChordMm"], abs(b-a), delta=1e-6)

    def test_knee_subdivisions_keep_the_same_net_and_cut_measurements(self):
        pattern = next(p for p, _, _ in self.sources() if p["kind"] == "olcupantolon")
        original = {}
        self.assertEqual(marker_quality._seams(pattern, original)[0], "blocked")
        for variant in ("net", "cut"):
            with self.subTest(split=variant):
                changed = copy.deepcopy(pattern)
                piece, mark, i = locate(changed, "M01", "side", "YAN-DIZ")
                if variant == "net":
                    points = next(e["points"] for e in piece["edges"] if e["id"] == "side")
                    a, b = points[110:112]
                    self.assertLess(math.dist(a, mark["netXY"]), 1e-6)
                    j = piece["net"].index(a)
                    self.assertEqual(piece["net"][j+1], b)
                    t = 0.01/math.dist(a, b)
                    mid = [x + t*(y-x) for x, y in zip(a, b)]
                    points.insert(111, mid)
                    piece["net"].insert(j+1, mid.copy())
                else:
                    split_leg(piece, i, [1e-6])
                evidence = {}
                self.assertEqual(marker_quality._seams(changed, evidence)[0], "blocked")
                measured = evidence["seamVNotches"]
                self.assertEqual(measured["pairCount"], 5)
                self.assertIs(measured["physicalFitVerified"], False)
                for row, ref in zip(measured["rows"], original["seamVNotches"]["rows"], strict=True):
                    for field in ("piece", "edge", "id", "inward"):
                        self.assertEqual(row[field], ref[field])
                    for field in ("tipDepthMm", "mouthChordMm", "netStationMm"):
                        self.assertAlmostEqual(row[field], ref[field], delta=1e-6)

    def assert_seam_failure(self, pattern):
        try:
            state, _ = marker_quality._seams(pattern, {})
        except marker_quality._Issue as error:
            state = error.status
        except ValueError:
            state = "failed"  # Same mapping as build_report's inspect().
        self.assertEqual(state, "failed")

    def test_collinear_backtracking_is_not_a_subdivision(self):
        pattern = next(p for p, _, _ in self.sources() if p["kind"] == "olcupantolon")
        for second in (0.25, 0.5-1e-6):
            with self.subTest(second=second):
                changed = copy.deepcopy(pattern)
                piece, _, i = locate(changed, "M01", "side", "YAN-DIZ")
                split_leg(piece, i, [0.5, second])
                self.assert_seam_failure(changed)

    def test_matching_moved_hip_notches_still_miss_the_original_seam_targets(self):
        pattern = next(p for p, _, _ in self.sources() if p["kind"] == "duzetek")
        targets = [next(r for r in pattern["checks"] if r["name"] == name)
                   for name in ("Belden basene ön ve arka", "Basenden etek ucuna ön ve arka")]
        moved = []
        for code in ("D01", "D02"):
            piece, mark, i = locate(pattern, code, "yan", "BASEN")
            path = next(e["points"] for e in piece["edges"] if e["id"] == "yan")
            self.assertLess(math.dist(path[55], mark["netXY"]), 1e-6)
            lengths = [math.dist(a, b) for a, b in zip(path, path[1:])]
            for target, length in zip(targets, (sum(lengths[:55]), sum(lengths[55:]))):
                self.assertAlmostEqual(length, target["target"], delta=target["tolerance"])
            move_hip_to_vertex_57(piece, mark, i)
            moved.append((sum(lengths[:57]), sum(lengths[57:])))
            for target, length in zip(targets, moved[-1]):
                self.assertGreater(abs(length-target["target"]), target["tolerance"])
        for front, back in zip(*moved):
            self.assertAlmostEqual(front, back, delta=1e-8)
        self.assert_seam_failure(pattern)

    def test_invalid_v_is_failed_even_with_unchanged_net_pairs(self):
        for pattern, codes, edges in self.sources():
            for code in codes:
                for edge, names in edges.items():
                    name = names[-1]
                    for variant in ("outward", "shallow", "narrow", "off-axis", "detached-tip"):
                        with self.subTest(piece=code, edge=edge, notch=name, change=variant):
                            changed = copy.deepcopy(pattern)
                            distort(*locate(changed, code, edge, name), variant)
                            self.assert_seam_failure(changed)


if __name__ == "__main__":
    unittest.main()
