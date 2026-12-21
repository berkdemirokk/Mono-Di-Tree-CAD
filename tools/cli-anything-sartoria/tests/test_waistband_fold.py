"""Independent EUR 36 D03/M03 folded CUT acceptance, in source millimetres.

Set SARTORIA_TEST_SKIRT_PATTERN and SARTORIA_TEST_TROUSER_PATTERN to the
respective kalip.json files beside their original marker.json. All changes
are to in-memory copies or the temporary allowance-report input only.
"""
import copy
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agent-harness"))
from cli_anything.sartoria import marker_quality


def fixture(key, default):
    base = ROOT.parents[1] / "work/photo-journey" / default
    series = Path(os.getenv(f"SARTORIA_TEST_{key}_SERIES", base))
    return Path(os.getenv(f"SARTORIA_TEST_{key}_PATTERN", series / "EUR-36/kalip.json"))


BANDS = {
    "D03": (fixture("SKIRT", "teslim23-etek"), "duzetek", [10, 20, 10, 20], 6),
    "M03": (fixture("TROUSER", "teslim25b-pantolon"), "olcupantolon", [10, 10, 10, 10], 8),
}


def axis(piece):
    mark, = (m for m in piece["marks"] if m["role"] == "fold")
    return mark["points"]


def corners(piece):
    """Intersect adjacent rectangular NET offsets, without trusting any CUT extent."""
    net = [complex(*p) for p in piece["net"]]
    offsets = []
    for i, edge in enumerate(piece["edges"]):
        a, b = net[i:i+2]
        if [complex(*p) for p in edge["points"]] != [a, b]:
            raise AssertionError("Detached NET edge")
        offsets.append(-1j * (b-a) / abs(b-a) * edge["sa"])
    return [vertex + offsets[i-1] + offsets[i] for i, vertex in enumerate(net[:-1])]


def measurements(piece):
    """Bidirectional reflection on the same closed ring, using finite segments."""
    cut = [complex(*p) for p in piece["cut"]]
    a, b = (complex(*p) for p in axis(piece))

    def distance(p):
        def segment(u, v):
            t = max(0, min(1, ((p-u)/(v-u)).real))
            return abs(p - (u + t*(v-u)))
        return min(segment(u, v) for u, v in zip(cut, cut[1:]) if u != v)

    reflected = (a + (b-a)*((p-a)/(b-a)).conjugate() for p in cut)
    return max(map(distance, reflected)), max(map(distance, corners(piece)))


def update_cut(piece, points):
    piece["cut"] = [[p.real, p.imag] for p in points + points[:1]]
    pairs = list(zip(points, points[1:] + points[:1]))
    piece["cutAreaMm2"] = abs(sum((p.conjugate()*q).imag for p, q in pairs)) / 2
    piece["corners"] = [i for i, (p, q) in enumerate(pairs)
                        if abs(((p-points[i-1]).conjugate()*(q-p)).imag) > 1e-8]


def chamfer(piece, indices):
    ring = [complex(*p) for p in piece["cut"][:-1]]
    selected = {corners(piece)[i] for i in indices}
    out = []
    for i, vertex in enumerate(ring):
        if vertex in selected:
            for neighbor in (ring[i-1], ring[(i+1) % len(ring)]):
                out.append(vertex + 3*(neighbor-vertex)/abs(neighbor-vertex))
        else:
            out.append(vertex)
    update_cut(piece, out)


@unittest.skipUnless(all(row[0].is_file() for row in BANDS.values()),
                     "Set the skirt and trouser EUR 36 pattern paths")
class WaistbandFoldTests(unittest.TestCase):
    def samples(self):
        for code, (path, kind, allowances, notches) in BANDS.items():
            pattern = json.loads(path.read_bytes())
            self.assertEqual((pattern["kind"], pattern["units"], pattern["size"]), (kind, "mm", 36))
            piece, = (p for p in pattern["pieces"] if p["id"] == code)
            self.assertEqual([e["sa"] for e in piece["edges"]], allowances)
            self.assertEqual(len(piece["notches"]), notches)
            a, b, c, d, close = map(lambda p: complex(*p), piece["net"])
            self.assertEqual(a, close)
            self.assertEqual([complex(*p) for p in axis(piece)], [(a+d)/2, (b+c)/2])
            yield code, path, pattern, piece

    def measured(self, piece, result):
        for field, actual in zip(("maxFoldResidualMm", "maxCornerResidualMm"), measurements(piece)):
            self.assertLess(actual, 1e-8)  # Floating-point arithmetic only.
            self.assertTrue(math.isfinite(result[field]) and result[field] >= 0)
            self.assertAlmostEqual(result[field], actual, delta=1e-8)

    def reject(self, piece):
        with self.assertRaises((ValueError, marker_quality._Issue)):
            marker_quality._waistband_fold(piece)

    def test_original_and_uneven_collinear_subdivision(self):
        for code, _, _, original in self.samples():
            for split in ("original", "uneven", "across-axis"):
                with self.subTest(piece=code, split=split):
                    piece = copy.deepcopy(original)
                    if split == "uneven":
                        # One attachment segment and one short end, no corresponding
                        # vertices on the other wing. The paths still coincide.
                        ring = [complex(*p) for p in piece["cut"][:-1]]
                        end = ring.index(corners(piece)[1])
                        ring.insert(end+1, ring[end] + (ring[end+1]-ring[end])/4)
                        ring.insert(1, ring[0]+(ring[1]-ring[0])/3)
                        update_cut(piece, ring)
                    elif split == "across-axis":
                        # One continuous short end still crosses the fold exactly once.
                        ring = [complex(*p) for p in piece["cut"][:-1]]
                        end = ring.index(corners(piece)[1])
                        u, v = ring[end:end+2]
                        center = (u+v)/2
                        self.assertEqual(center.imag, axis(piece)[1][1])
                        offset = 0.000004 * (v-u)/abs(v-u)
                        ring[end+1:end+1] = [center-offset, center+offset]
                        update_cut(piece, ring)
                        self.assertLess(max(measurements(piece)), 1e-8)
                    before = copy.deepcopy(piece)
                    self.measured(before, marker_quality._waistband_fold(piece))
                    self.assertEqual(piece, before)

    def test_individual_three_by_three_chamfers_and_four_matching_chamfers(self):
        for code, _, _, piece in self.samples():
            for indices in ([0], [1], [2], [3], [0, 1, 2, 3]):
                with self.subTest(piece=code, corners=indices):
                    broken = copy.deepcopy(piece)
                    chamfer(broken, indices)
                    folded, corner = measurements(broken)
                    self.assertAlmostEqual(corner, 3/math.sqrt(2), delta=1e-8)
                    self.assertAlmostEqual(folded, 0 if len(indices) == 4 else corner, delta=1e-8)
                    self.reject(broken)

    def test_whole_edge_between_intact_corners_and_notches(self):
        for code, _, _, piece in self.samples():
            with self.subTest(piece=code):
                ring = [complex(*p) for p in piece["cut"][:-1]]
                ring.insert(1, (ring[0]+ring[1])/2 + 2j)
                update_cut(piece, ring)
                self.assertEqual(measurements(piece), (2, 0))
                self.reject(piece)

    def test_axis_is_bound_at_both_net_ends_not_just_an_infinite_line(self):
        for code, _, _, piece in self.samples():
            for offsets in (((3, 0), (-3, 0)), ((0, 1), (0, 1)), ((0, 1), (0, -1))):
                with self.subTest(piece=code, offsets=offsets):
                    broken = copy.deepcopy(piece)
                    for point, (dx, dy) in zip(axis(broken), offsets):
                        point[0] += dx
                        point[1] += dy
                    if offsets[0][0]:
                        self.assertLess(measurements(broken)[0], 1e-8)
                    self.reject(broken)

    def test_v_tips_must_be_inward_even_if_both_wings_agree(self):
        for code, _, _, piece in self.samples():
            for both in (False, True):
                with self.subTest(piece=code, both=both):
                    broken = copy.deepcopy(piece)
                    ring = [complex(*p) for p in broken["cut"][:-1]]
                    outer, inner = broken["notches"][:2]
                    self.assertEqual(outer["id"], inner["id"])
                    for notch in ([outer, inner] if both else [outer]):
                        old = complex(*notch["tip"])
                        opposite = 2*complex(*notch["center"]) - old
                        ring[ring.index(old)] = opposite
                        notch["tip"] = [opposite.real, opposite.imag]
                    update_cut(broken, ring)
                    folded, corner = measurements(broken)
                    self.assertEqual(corner, 0)
                    self.assertEqual(folded < 1e-8, both)
                    self.reject(broken)

    def test_real_allowance_reports_measured_band_and_rejects_rebound_chamfer(self):
        for code, path, pattern, band in self.samples():
            for broken in (False, True):
                with self.subTest(piece=code, chamfer=broken), tempfile.TemporaryDirectory() as tmp:
                    job = json.loads(path.with_name("marker.json").read_bytes())
                    self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), job["sources"]["kalip.json"])
                    placed, = (p for s in job["layouts"] for p in s["pieces"] if p["code"] == code)
                    # Both released bands turn 90 degrees CCW in xy coordinates.
                    offset = complex(*placed["cut"][0]) - 1j*complex(*band["cut"][0])
                    for src, dst in zip(band["cut"], placed["cut"], strict=True):
                        self.assertLess(abs(1j*complex(*src)+offset-complex(*dst)), 1e-8)
                    if broken:
                        chamfer(band, [0])
                        moved = [1j*complex(*src)+offset for src in band["cut"]]
                        placed["cut"] = [[p.real, p.imag] for p in moved]
                    # The allowance branch reads only kalip.json. Keep the source
                    # hash and rigid placement consistent in this isolated copy.
                    raw = json.dumps(pattern, ensure_ascii=False).encode("utf-8")
                    (Path(tmp)/"kalip.json").write_bytes(raw)
                    job["sources"]["kalip.json"] = hashlib.sha256(raw).hexdigest()
                    job.pop("quality", None)
                    report = marker_quality.build_report(job, tmp)
                    self.assertIs(report["productionApproved"], False)
                    check, = (r for r in report["checks"] if r["id"] == "allowance")
                    self.assertEqual(check["status"], "failed" if broken else "pass", check["message"])
                    if not broken:
                        final = check["evidence"]["finalCut"]
                        self.assertEqual(final["sourceSha256"], job["sources"]["kalip.json"])
                        self.assertIs(final["productionApproved"], False)
                        self.assertIs(final["physicalFitVerified"], False)
                        self.assertCountEqual([r["piece"] for r in final["pieces"]],
                                              [p["id"] for p in pattern["pieces"]])
                        actual = check["evidence"]["waistbandFold"]
                        self.assertEqual(actual["piece"], code)
                        self.measured(band, actual)


if __name__ == "__main__":
    unittest.main()
