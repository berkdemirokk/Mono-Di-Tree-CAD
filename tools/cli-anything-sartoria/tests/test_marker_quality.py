"""Read actual photo-marker fixtures; mutate private copies only."""
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agent-harness"))
from cli_anything.sartoria import marker_quality

SAMPLES = Path(os.environ.get("SARTORIA_QUALITY_SAMPLES", ROOT.parents[1] / "work/photo-journey"))
IDS = ("design", "body", "fabric-ease", "closure", "seams-notches", "fold", "allowance",
       "all-sizes", "inventory", "labels", "export", "plotter", "fit")


class QualityTests(unittest.TestCase):
    def report(self, job, folder):
        data = marker_quality.build_report(job, folder)
        json.dumps(data, allow_nan=False)
        self.assertFalse(data["productionApproved"])
        self.assertEqual([c["id"] for c in data["checks"]], list(IDS))
        for status in ("pass", "failed", "not_run", "blocked"):
            self.assertEqual(data["counts"][status], sum(c["status"] == status for c in data["checks"]))
        self.assertEqual(sum(data["counts"].values()), 13)
        for check in data["checks"]:
            self.assertTrue(check["name"] and check["message"])
            self.assertIsInstance(check["evidence"], dict)
        return {c["id"]: c for c in data["checks"]}

    def fixture(self, length, clone=False):
        folder = SAMPLES / f"runA-{length}"
        if not (folder / "marker.json").is_file():
            self.skipTest("Set SARTORIA_QUALITY_SAMPLES to run the recorded journeys")
        if clone:
            temp = tempfile.TemporaryDirectory(dir=ROOT)
            self.addCleanup(temp.cleanup)
            folder = shutil.copytree(folder, Path(temp.name) / "copy")
        return json.loads((folder / "marker.json").read_bytes()), folder

    def test_no_files_give_no_success(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            checks = self.report({}, Path(tmp))
            self.assertNotIn("pass", {c["status"] for c in checks.values()})
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_real_jobs_are_read_only_and_narrowly_scoped(self):
        for length, qty, fold, darts, waist, segments in ((650, 4, 1, 3, 700, 2), (1088, 5, 0, 2, 740, 7)):
            with self.subTest(length=length):
                job, folder = self.fixture(length)
                def snapshot():
                    return {p.name: hashlib.sha256(p.read_bytes()).digest() for p in folder.iterdir() if p.is_file()}
                before = snapshot(), copy.deepcopy(job)
                checks = self.report(job, folder)
                self.assertEqual((snapshot(), job), before)
                self.assertEqual([k for k,v in checks.items() if v["status"] == "failed"], [])
                for key in ("inventory", "fold", "export", "fabric-ease"):
                    self.assertEqual(checks[key]["status"], "pass", checks[key])
                self.assertEqual(checks["inventory"]["evidence"]["copies"], qty)
                self.assertEqual(checks["fold"]["evidence"]["foldCopies"], fold)
                self.assertEqual(checks["closure"]["evidence"]["darts"], darts)
                self.assertAlmostEqual(checks["closure"]["evidence"]["closedWaistMm"], waist, places=3)
                self.assertEqual(checks["seams-notches"]["evidence"].get("segments"), segments, checks["seams-notches"])
                self.assertEqual(checks["plotter"]["evidence"]["rulers"], len(job["layouts"]))
                self.assertEqual(checks["export"]["evidence"]["contours"], qty)
                self.assertEqual(checks["design"]["evidence"]["deferredMarks"], 4 if length == 1088 else 0)
                for key in ("design", "all-sizes", "plotter", "fit"):
                    self.assertIn(checks[key]["status"], ("blocked", "not_run"))

    def test_recorded_sizes_and_actual_plot_labels(self):
        for length in (650,1088,710,1030,1090):
            with self.subTest(length=length):
                job, folder = self.fixture(length)
                checks = self.report(job,folder)
                self.assertEqual([v for v in checks.values() if v["status"] == "failed"], [])
                if marker_quality.settings.CONFIGURED:
                    self.assertEqual(checks["body"]["status"], "pass", checks["body"])
                self.assertEqual(checks["labels"]["status"], "pass", checks["labels"])
                self.assertEqual(checks["labels"]["evidence"]["inside"], job["quantity"])

    def test_unknown_template_is_a_failure(self):
        job, folder = self.fixture(650)
        job["layouts"][0]["pieces"][0]["code"] = "UNKNOWN"
        self.assertEqual(self.report(job, folder)["inventory"]["status"], "failed")

    def test_inventory_uses_exact_template_and_set_identity(self):
        job, folder = self.fixture(1088)
        pieces = job["layouts"][0]["pieces"]
        pieces[1]["copy"] = pieces[0]["copy"]
        self.assertEqual(self.report(job, folder)["inventory"]["status"], "failed")
        job, folder = self.fixture(650)
        job["layouts"][0]["pieces"][0]["set"] = 2
        self.assertEqual(self.report(job, folder)["inventory"]["status"], "failed")

    def test_do_not_accept_left_mark_or_lost_fold(self):
        job, folder = self.fixture(1088)
        marks = job["layouts"][0]["pieces"][0]["marks"]
        next(m for m in marks if m.get("copyScope"))["plot"] = True
        self.assertEqual(self.report(job, folder)["design"]["status"], "failed")
        job, folder = self.fixture(650)
        job["layouts"][0]["pieces"][0]["fold"] = []
        self.assertEqual(self.report(job, folder)["fold"]["status"], "failed")

    def test_wrong_body_dart_allowance_and_notch_are_detected_even_with_new_digest(self):
        job, folder = self.fixture(650, clone=True)
        file = folder / "kalip.json"
        source = json.loads(file.read_bytes())
        source["body"]["waistCm"] += 1
        front = source["pieces"][0]
        front["darts"][0]["points"][1][0] += 6
        front["edges"][0]["sa"] = -10
        front["notches"][0]["netStationMm"] += 2
        file.write_text(json.dumps(source), encoding="utf8")
        job["sources"][file.name] = hashlib.sha256(file.read_bytes()).hexdigest()
        checks = self.report(job, folder)
        for k in ("body", "closure", "allowance", "seams-notches"):
            self.assertEqual(checks[k]["status"], "failed", checks[k])

    def test_edited_plt_with_updated_digest_does_not_pass(self):
        job, folder = self.fixture(650, clone=True)
        layout = job["layouts"][0]
        path = folder / layout["plt"]
        x,y = layout["pieces"][0]["cut"][0]
        token = f"PU{round(40*x)},{round(40*(layout['lengthMm']-y))};"
        data = path.read_text("ascii")
        self.assertIn(token, data)
        path.write_text(data.replace(token, "PU1,1;", 1), encoding="ascii")
        layout["pltSha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        self.assertEqual(self.report(job, folder)["export"]["status"], "failed")

    def test_missing_table_never_becomes_a_pass(self):
        job, folder = self.fixture(1088)
        with patch.object(marker_quality.settings, "WORKSPACE", folder / "missing"):
            self.assertEqual(self.report(job, folder)["body"]["status"], "blocked")

    def test_missing_plt_is_unverified(self):
        job, folder = self.fixture(1088, clone=True)
        (folder / job["layouts"][0]["plt"]).unlink()
        checks = self.report(job, folder)
        for k in ("export", "plotter"):
            self.assertEqual(checks[k]["status"], "blocked")


if __name__ == "__main__":
    unittest.main()
