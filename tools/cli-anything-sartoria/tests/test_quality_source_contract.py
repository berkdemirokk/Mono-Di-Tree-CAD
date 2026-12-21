"""Independent source/geometry checks on the recorded skirt and trousers journeys."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agent-harness"))
from cli_anything.sartoria import marker_quality

SAMPLES = Path(os.environ.get("SARTORIA_QUALITY_SAMPLES", ROOT.parents[1] / "work/photo-journey"))

# Fixture-specific expectations, not defaults for other photos or sizes.
CASES = {
    650: ("duzetek", 36, 700, 960, {"D01": "kat", "D02": "çift", "D03": "tam"}),
    1088: ("olcupantolon", 38, 740, 1000, {"M01": "çift", "M02": "çift", "M03": "tam"}),
}


def piece(pattern, code):
    return next(p for p in pattern["pieces"] if p["id"] == code)


def edge(template, key):
    return next(e for e in template["edges"] if e["id"] == key)


def front_side(pattern):
    code, key = ("D01", "yan") if pattern["kind"] == "duzetek" else ("M01", "side")
    front = piece(pattern, code)
    return front["net"], edge(front, key)["points"]


class QualitySourceContractTests(unittest.TestCase):
    def report(self, length, edit=None):
        source = SAMPLES / f"runA-{length}"
        if not (source / "marker.json").is_file():
            self.skipTest("Set SARTORIA_QUALITY_SAMPLES to the recorded photo journeys")
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            folder = shutil.copytree(source, Path(tmp) / "copy")

            def read(name):
                return json.loads((folder / name).read_bytes())

            def write(name, data):
                raw = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf8")
                (folder / name).write_bytes(raw)
                return hashlib.sha256(raw).hexdigest()

            job, pattern, photo = read("marker.json"), read("kalip.json"), read("fotograf.json")
            model, size, waist, hip, _ = CASES[length]
            self.assertEqual((job["model"], job["size"], job["lengthMm"]), (model, size, length))
            finished = pattern["finished"]
            self.assertAlmostEqual(finished.get("waistMm", finished.get("closedWaistMm")), waist)
            self.assertAlmostEqual(finished.get("hipMm", finished.get("hipLevelMm")), hip)
            if edit is not None:
                edit(pattern, photo, job)
                # Keep both file manifests consistent. A stale hash must not mask a bad measurement.
                log = read("kayit.json")
                for name, data in (("kalip.json", pattern), ("fotograf.json", photo)):
                    if data != read(name):
                        job["sources"][name] = log["files"][name] = write(name, data)
                job["sources"]["kayit.json"] = write("kayit.json", log)
                write("marker.json", job)
            report = marker_quality.build_report(job, folder)
            self.assertIs(report["productionApproved"], False)
            return {check["id"]: check for check in report["checks"]}

    def test_real_sources_keep_their_own_measurements_and_cutting_methods(self):
        for length, (_, _, waist, _, methods) in CASES.items():
            with self.subTest(length=length):
                checks = self.report(length)
                self.assertFalse([r for r in checks.values() if r["status"] == "failed"])
                self.assertAlmostEqual(checks["closure"]["evidence"]["closedWaistMm"], waist, places=3)
                self.assertEqual(checks["fabric-ease"]["status"], "pass")
                fold = checks["fold"]
                self.assertEqual(fold["status"], "pass", fold)
                self.assertEqual(fold["evidence"]["foldCopies"], 1 if length == 650 else 0)
                self.assertEqual(fold["evidence"]["pieceMethods"], methods)

    def test_interior_net_and_edge_samples_must_match_in_both_directions(self):
        for length in CASES:
            for changed in ("net", "edge"):
                with self.subTest(length=length, changed=changed):
                    def edit(pattern, photo, job):
                        net, side = front_side(pattern)
                        sample = side[len(side) // 2]
                        self.assertEqual(net.count(sample), 1)
                        point = net[net.index(sample)] if changed == "net" else sample
                        point[0] += 5

                    row = self.report(length, edit)["allowance"]
                    self.assertEqual(row["status"], "failed", row)

    def test_matching_paper_totals_and_ease_cannot_override_measured_geometry(self):
        for length in CASES:
            for part, skirt_key, trouser_key in (("waist", "waistMm", "closedWaistMm"),
                                                  ("hip", "hipMm", "hipLevelMm")):
                with self.subTest(length=length, part=part):
                    def edit(pattern, photo, job):
                        pattern["params"][part + "EaseMm"] += 12
                        finished = pattern["finished"]
                        finished[skirt_key if length == 650 else trouser_key] += 12
                        for half in ("front", "back"):
                            finished[half + part.title() + "ArcMm"] += 6
                            if length == 1088:
                                finished[half][part] += 3
                            elif part == "waist":
                                finished[half + "HalfWaistMm"] += 3

                    row = self.report(length, edit)["fabric-ease"]
                    self.assertEqual(row["status"], "failed", row)

    def test_hip_is_measured_on_net_even_when_all_reported_numbers_are_unchanged(self):
        for length in CASES:
            with self.subTest(length=length):
                def edit(pattern, photo, job):
                    net, side = front_side(pattern)
                    hip = pattern["params"]["hipDepthMm"]
                    sample = next(pt for pt in side if abs(pt[1] - hip) < 1e-5)
                    net[net.index(sample)][0] += 8
                    sample[0] += 8

                row = self.report(length, edit)["fabric-ease"]
                self.assertEqual(row["status"], "failed", row)

    def test_fabric_decision_must_agree_with_actual_cutting_materials(self):
        for length in CASES:
            for changed in ("decision", "all-pieces", "missing"):
                with self.subTest(length=length, changed=changed):
                    def edit(pattern, photo, job):
                        if changed == "decision":
                            photo["decision"]["material"] = "Esnek örme. Enine %45 uzama."
                        elif changed == "missing":
                            del photo["decision"]["material"]
                        else:
                            for src in pattern["pieces"]:
                                src["material"] = "Esnek örme"
                            for page in job["layouts"]:
                                page["material"] = "Esnek örme"
                                for copy in page["pieces"]:
                                    copy["material"] = page["material"]

                    row = self.report(length, edit)["fabric-ease"]
                    self.assertIn(row["status"], ("failed", "blocked"), row)

    def test_centre_and_back_opening_roles_cannot_be_inferred_from_fold_count(self):
        for role in ("D01", "D02", "FERMUAR", "YIRTMAC"):
            with self.subTest(role=role):
                def edit(pattern, photo, job):
                    if role in ("D01", "D02"):
                        edge(piece(pattern, role), "orta")["id"] = "yan-panel"
                    else:
                        marks = piece(pattern, "D02")["notches"]
                        marks.remove(next(m for m in marks if m["id"] == role))

                row = self.report(650, edit)["fold"]
                self.assertIn(row["status"], ("failed", "blocked"), row)

    def test_consistent_but_wrong_cutting_methods_do_not_pass(self):
        for length, code in ((650, "D01"), (1088, "M02")):
            with self.subTest(code=code):
                def edit(pattern, photo, job):
                    template = piece(pattern, code)
                    template["method"] = "tam"
                    if code == "D01":
                        edge(template, "orta")["fold"] = False
                        pattern["totals"]["foldPieces"].remove(code)
                    for page in job["layouts"]:
                        for copy in page["pieces"]:
                            if copy["code"] == code:
                                copy.update(method="tam", fold=[])
                                page["fold"] = False

                row = self.report(length, edit)["fold"]
                self.assertIn(row["status"], ("failed", "blocked"), row)


if __name__ == "__main__":
    unittest.main()
