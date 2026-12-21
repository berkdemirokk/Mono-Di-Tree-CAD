"""Measure graded skirt darts from real, individually saved source-size jobs."""
from copy import deepcopy
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agent-harness"))
from cli_anything.sartoria import marker, marker_quality, mobile_paper


SERIES = Path(os.environ.get("SARTORIA_TEST_SKIRT_SERIES",
                             ROOT.parents[1] / "work/photo-journey/teslim20-etek"))
SIZES = list(range(32, 63, 2))
DARTS = (("D01", "F1"), ("D02", "B1"), ("D02", "B2"))
EPS_MM = 1e-6  # Numerical precision of the digital files.


def read(path):
    return json.loads(path.read_bytes())


def write(path, record):
    data = json.dumps(record, ensure_ascii=False).encode("utf-8")
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


class SkirtGradeLandmarksTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if "SARTORIA_TEST_SKIRT_SERIES" not in os.environ and not SERIES.exists():
            raise unittest.SkipTest("Local skirt archive unavailable. Set SARTORIA_TEST_SKIRT_SERIES to run all sizes.")

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="etek seri ")
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.jobs = {j["size"]: j for j in read(SERIES / "series.json")["jobs"]}
        self.assertEqual(sorted(self.jobs), SIZES)

    def copy_job(self, size, destination):
        shutil.copytree(SERIES / f"EUR-{size}", destination)
        return dict(self.jobs[size], folder=str(destination))

    def measured(self, pattern):
        self.assertEqual((pattern["kind"], pattern["units"]), ("duzetek", "mm"))
        pieces = {p["id"]: p for p in pattern["pieces"]}
        found = {}
        for code, name in DARTS:
            piece = pieces[code]
            mark, = [m for m in piece["marks"] if (m["id"], m["role"]) == (name, "sewn_dart")]
            left, apex, right = mark["points"]
            # The sewn-leg endpoints coincide with vertices on this template's NET.
            a, b = (min(piece["net"], key=lambda p: math.dist(p, end)) for end in (left, right))
            self.assertLess(math.dist(a, left), EPS_MM)
            self.assertLess(math.dist(b, right), EPS_MM)
            midpoint = [(u + v) / 2 for u, v in zip(a, b)]
            found[code, name] = (math.dist(a, b), midpoint[0], math.dist(midpoint, apex))
        return found

    def test_grade_evidence_is_remeasured_and_published_without_full_grade_approval(self):
        # Replay the real single-size jobs at the normal series publication boundary.
        # Photo recognition and rendering were done when the original jobs were made.
        def replay(photo, size, length, width, sets, sheet, out, **kwargs):
            return self.copy_job(size, out)

        out = self.temp / "review"
        first = self.jobs[SIZES[0]]
        with patch.object(marker, "run_marker", side_effect=replay), patch.object(
                mobile_paper, "make_mobile_pdf", side_effect=lambda job, folder: folder / "telefon.pdf"):
            marker.run_series(None, SIZES, first["lengthMm"], first["widthMm"], first["sets"], out)
        series = read(out / "series.json")
        evidence = series["sizeEvidence"]
        grade = evidence["skirtDartGrade"]
        for flag in ("allControlPointsVerified", "physicalFitVerified", "productionApproved"):
            self.assertIs(grade[flag], False)
        self.assertEqual([r["size"] for r in grade["rows"]], SIZES)
        self.assertLessEqual(grade["maxResidualMm"], EPS_MM)

        expected = {}
        for row in grade["rows"]:
            size = row["size"]
            folder = out / f"EUR-{size}"
            expected[size] = self.measured(read(folder / "kalip.json"))
            self.assertEqual([(d["piece"], d["id"]) for d in row["darts"]], list(DARTS))
            for dart in row["darts"]:
                mouth, axis, length = expected[size][dart["piece"], dart["id"]]
                for key, value in (("mouthMm", mouth), ("targetMouthMm", mouth),
                                   ("axisXmm", axis), ("lengthMm", length)):
                    self.assertAlmostEqual(dart[key], value, delta=EPS_MM, msg=(size, dart["id"], key))
            checks = read(folder / "marker.json")["quality"]["checks"]
            self.assertEqual(len(checks), 13)
            check, = [c for c in checks if c["id"] == "all-sizes"]
            self.assertEqual(check["status"], "blocked")
            self.assertIs(check["evidence"]["allControlPointsVerified"], False)
            summary = check["evidence"]["skirtDartGrade"]
            self.assertEqual((summary["size"], summary["dartCount"], summary["stepCount"]), (size, 48, 15))
            self.assertEqual(summary["darts"], row["darts"])
            self.assertIs(summary["physicalFitVerified"], False)
            self.assertIs(summary["productionApproved"], False)

        adjacent = list(zip(SIZES, SIZES[1:]))
        self.assertEqual([(s["fromSize"], s["toSize"]) for s in grade["steps"]], adjacent)
        for (a, b), step in zip(adjacent, grade["steps"], strict=True):
            self.assertEqual([(d["piece"], d["id"]) for d in step["darts"]], list(DARTS))
            for key, d in zip(DARTS, step["darts"], strict=True):
                for i, field in enumerate(("mouthDeltaMm", "axisDeltaMm")):
                    self.assertAlmostEqual(d[field], expected[b][key][i] - expected[a][key][i], delta=EPS_MM)
        transition, = [s for s in evidence["gradeWalk"]["steps"] if (s["fromSize"], s["toSize"]) == (46, 48)]
        self.assertEqual((transition["hipBodyDeltaMm"], transition["waistBodyDeltaMm"]), (50, 60))
        for size, mouths in ((46, (18.85, 18.2, 13)), (48, (18.125, 17.5, 12.5))):
            for key, mouth in zip(DARTS, mouths, strict=True):
                self.assertAlmostEqual(expected[size][key][0], mouth, delta=EPS_MM)

    def rejected(self, changed, unchanged):
        with self.assertRaises(ValueError):
            marker_quality.series_evidence([changed, unchanged])

    def test_cad_leg_changed_with_current_file_hashes_rejects_the_series(self):
        folder = self.temp / "EUR-46"
        job = self.copy_job(46, folder)
        other = self.copy_job(48, self.temp / "EUR-48")
        doc = read(folder / "review.tcad")
        dart, = [p for p in doc[1]["Pieces"] if p["Name"] == "D01 · 1 · sewn_dart"]
        dart["Points"][0]["X"] += 2  # still the same open three-point helper and piece ID
        review = read(folder / "review.json")
        review["reviewSha256"] = write(folder / "review.tcad", doc)
        manifest = read(folder / "marker.json")
        manifest["reviewMetadataSha256"] = write(folder / "review.json", review)
        write(folder / "marker.json", manifest)
        self.rejected(job, other)

    def test_source_dart_mark_shifted_while_net_and_cad_stay_put_rejects_the_series(self):
        folder = self.temp / "EUR-46"
        job = self.copy_job(46, folder)
        other = self.copy_job(48, self.temp / "EUR-48")
        pattern = read(folder / "kalip.json")
        back, = [p for p in pattern["pieces"] if p["id"] == "D02"]
        dart, = [m for m in back["marks"] if (m["id"], m["role"]) == ("B2", "sewn_dart")]
        dart["points"][-1][0] -= 2
        manifest = read(folder / "marker.json")
        sources = manifest["sources"]
        sources["kalip.json"] = write(folder / "kalip.json", pattern)
        record = read(folder / "kayit.json")
        record["files"]["kalip.json"] = sources["kalip.json"]
        sources["kayit.json"] = write(folder / "kayit.json", record)
        review = read(folder / "review.json")
        review["sha256"]["json"] = sources["kalip.json"]
        review["manifestSha256"] = sources["kayit.json"]
        manifest["reviewMetadataSha256"] = write(folder / "review.json", review)
        write(folder / "marker.json", manifest)
        self.rejected(job, other)


    def grade_pair(self):
        folder = self.temp / "EUR-46"
        job = self.copy_job(46, folder)
        other = self.copy_job(48, self.temp / "EUR-48")
        # Prove the unmodified subset is accepted independently before each mutation.
        grade = marker_quality.series_evidence([job, other])["skirtDartGrade"]
        self.assertEqual([r["size"] for r in grade["rows"]], [46, 48])
        self.assertEqual((grade["dartCount"], len(grade["steps"])), (6, 1))
        return folder, job, other

    def test_extra_visible_dart_outside_review_helper_ids_rejects_the_series(self):
        folder, job, other = self.grade_pair()
        doc = read(folder / "review.tcad")
        paths = doc[1]["Pieces"]
        original, = [p for p in paths if p["Name"] == "D01 · 1 · sewn_dart"]
        extra = deepcopy(original)
        extra["Id"] = "34a56ce1-90f1-4c24-9398-45e19cd75559"
        self.assertNotIn(extra["Id"], {p["Id"] for p in paths})
        for point in extra["Points"]:
            point["X"] += 2
        paths.append(extra)
        # All listed helpers still match. The extra line is only in the actual CAD.
        review = read(folder / "review.json")
        review["reviewSha256"] = write(folder / "review.tcad", doc)
        manifest = read(folder / "marker.json")
        manifest["reviewMetadataSha256"] = write(folder / "review.json", review)
        write(folder / "marker.json", manifest)
        self.rejected(job, other)

    def test_review_only_dart_apex_shift_rejects_the_series(self):
        folder, job, other = self.grade_pair()
        review = read(folder / "review.json")
        back, = [p for p in review["pieces"] if p["id"] == "D02"]
        dart, = [m for m in back["marks"] if (m["id"], m["role"]) == ("B2", "sewn_dart")]
        dart["points"][1][0] += 2
        # NET, source marks and CAD are unchanged. Only the bound review row disagrees.
        manifest = read(folder / "marker.json")
        manifest["reviewMetadataSha256"] = write(folder / "review.json", review)
        write(folder / "marker.json", manifest)
        self.rejected(job, other)


if __name__ == "__main__":
    unittest.main()
