"""Digital allowance acceptance on real released EUR 36 pattern and marker pairs.

Set SARTORIA_TEST_SKIRT_SERIES and SARTORIA_TEST_TROUSER_SERIES to the respective
series directories. Only detached temporary copies are changed.
"""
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


def source(key, default):
    series = Path(os.environ.get(f"SARTORIA_TEST_{key}_SERIES", ROOT.parents[1] / "work/photo-journey" / default))
    return Path(os.environ.get(f"SARTORIA_TEST_{key}_PATTERN", series / "EUR-36/kalip.json"))


FAMILIES = {
    "duzetek": (source("SKIRT", "teslim31-etek"), ("D01", "D02", "D03")),
    "olcupantolon": (source("TROUSER", "teslim31-pantolon"), ("M01", "M02", "M03")),
}


def xy(point):
    return [point.real, point.imag]


def change_cut(job, piece, edit):
    """Rebind every placed copy, including the mirror, to the changed source CUT."""
    original = [complex(*p) for p in piece["cut"]]
    points = original[:-1]
    edit(piece, points)
    closed = points + points[:1]
    piece["cut"] = list(map(xy, closed))
    piece["cutAreaMm2"] = abs(sum((a.conjugate()*b).imag for a, b in zip(closed, closed[1:]))) / 2
    for page in job["layouts"]:
        for p in page["pieces"]:
            if p["code"] != piece["id"]:
                continue
            # These fixtures lay out each panel vertically and rotate the bands 90 degrees.
            turn = 1j if piece["id"].endswith("03") else 1
            def place(z):
                w = turn*(z-original[0])
                return origin + (-w.conjugate() if p["mirror"] else w)
            origin = complex(*p["cut"][0])
            if not all(abs(place(a)-complex(*b)) < 1e-7 for a, b in zip(original, p["cut"], strict=True)):
                raise AssertionError("Unexpected original sheet orientation")
            p["cut"] = [xy(place(z)) for z in closed]


def nick(piece, points):
    # Remove 0.10 x 0.10 mm at a hem corner. The original offset lines and
    # nearly their entire lengths survive, as do all NET vertices.
    i = max(piece["corners"], key=lambda j: points[j].imag)
    p = points[i]
    u, v = (0.10*(q-p)/abs(q-p) for q in (points[i-1], points[(i+1) % len(points)]))
    points[i:i+1] = [p+u, p+u+v, p+v]
    piece["corners"] = sorted([j if j <= i else j+2 for j in piece["corners"]] + [i+1, i+2])


def split(piece, points, intrusion=0):
    # An unbroken line may legitimately be sampled more densely. A single
    # point shifted off that line is a real geometric change.
    count = len(points)
    i = max(range(count), key=lambda j: abs(points[(j+1) % count]-points[j]))
    u, v = points[i], points[(i+1) % count]
    points.insert(i+1, (u+v)/2 + intrusion*1j*(v-u)/abs(v-u))
    piece["corners"] = [j if j <= i else j+1 for j in piece["corners"]]


def double_band_end(piece, points):
    # Extend an entire short end by another declared allowance.
    width = piece["edges"][1]["sa"]
    last_x = max(p.real for p in points)
    points[:] = [p+width if p.real == last_x else p for p in points]


def short_v(piece, points):
    mark = piece["notches"][0]
    center = complex(*mark["center"])
    tip = complex(*mark["tip"])
    i, = (i for i, p in enumerate(points) if abs(p-tip) < 1e-7)
    points[i] = (center+tip)/2
    mark["tip"] = xy(points[i])


@unittest.skipUnless(all(row[0].is_file() for row in FAMILIES.values()), "Set both EUR 36 series paths")
class FinalCutTests(unittest.TestCase):
    def report(self, model, code=None, edit=None):
        path, ids = FAMILIES[model]
        raw = path.read_bytes()
        job = json.loads(path.with_name("marker.json").read_bytes())
        self.assertEqual(hashlib.sha256(raw).hexdigest(), job["sources"]["kalip.json"])
        pattern = json.loads(raw)
        self.assertEqual((pattern["kind"], pattern["units"], pattern["size"]), (model, "mm", 36))
        pieces = {p["id"]: p for p in pattern["pieces"]}
        self.assertCountEqual(pieces.keys(), ids)
        if edit:
            change_cut(job, pieces[code], edit)
            self.assertEqual([p["net"] for p in pattern["pieces"]],
                             [p["net"] for p in json.loads(raw)["pieces"]])
            raw = json.dumps(pattern, ensure_ascii=False).encode("utf-8")
            job["sources"]["kalip.json"] = hashlib.sha256(raw).hexdigest()
        job.pop("quality", None)
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder)/"kalip.json").write_bytes(raw)
            report = marker_quality.build_report(job, folder)
        self.assertIs(report["productionApproved"], False)
        self.assertEqual(len(report["checks"]), 13)
        check, = [c for c in report["checks"] if c["id"] == "allowance"]
        return check, pieces, job

    def require_complete(self, check, pieces, job):
        self.assertEqual(check["status"], "pass", check["message"])
        evidence = check["evidence"]
        self.assertEqual(evidence["normalChords"], sum(len(p["net"])-1 for p in pieces.values()))
        self.assertEqual(evidence["measuredChords"], evidence["normalChords"])
        self.assertEqual(evidence["unresolvedChords"], 0)
        self.assertEqual(evidence["rigidCopies"], job["quantity"])
        self.assertIs(evidence["waistbandFold"]["physicalFitVerified"], False)
        final = evidence["finalCut"]
        self.assertEqual(final["sourceSha256"], job["sources"]["kalip.json"])
        self.assertIs(final["physicalFitVerified"], False)
        self.assertIs(final["productionApproved"], False)
        eps = final["arithmeticEpsilonMm"]
        self.assertTrue(0 < eps <= 1e-5)
        self.assertCountEqual([r["piece"] for r in final["pieces"]], pieces.keys())
        for row in final["pieces"]:
            p = pieces[row["piece"]]
            self.assertEqual(row["netSegments"], len(p["net"])-1)
            self.assertEqual(row["cutSegments"], len(p["cut"])-1)
            self.assertEqual(row["corners"], len(p["corners"]))
            self.assertEqual(row["notches"], len(p["notches"]))
            self.assertIn(type(row["maxResidualMm"]), (float, int))
            self.assertTrue(math.isfinite(row["maxResidualMm"]) and 0 <= row["maxResidualMm"] <= eps)

    def test_real_unchanged_panels_and_band_require_complete_evidence(self):
        for model in FAMILIES:
            with self.subTest(model=model):
                self.require_complete(*self.report(model))

    def test_small_hem_corner_indent_with_matching_copies_fails(self):
        for model, (_, ids) in FAMILIES.items():
            with self.subTest(model=model):
                check, _, _ = self.report(model, ids[0], nick)
                self.assertEqual(check["status"], "failed", check["message"])

    def test_collinear_cut_subdivision_is_still_the_same_outline(self):
        for model, (_, ids) in FAMILIES.items():
            for code in ids:
                with self.subTest(piece=code):
                    self.require_complete(*self.report(model, code, split))

    def test_rebound_panel_or_band_change_must_fail_in_the_allowance_check(self):
        for model, (_, ids) in FAMILIES.items():
            for code, edit in ((ids[0], short_v), (ids[1], lambda p, pts: split(p, pts, 0.25)),
                               (ids[2], double_band_end), (ids[2], short_v)):
                with self.subTest(piece=code, change=edit.__name__):
                    check, _, _ = self.report(model, code, edit)
                    self.assertEqual(check["status"], "failed", check["message"])

    def test_detached_piece_identity_cannot_inherit_a_family_pass(self):
        for model, (_, ids) in FAMILIES.items():
            with self.subTest(model=model):
                check, _, _ = self.report(model, ids[0], lambda p, pts: p.pop("name"))
                self.assertIn(check["status"], ("blocked", "failed"))


if __name__ == "__main__":
    unittest.main()
