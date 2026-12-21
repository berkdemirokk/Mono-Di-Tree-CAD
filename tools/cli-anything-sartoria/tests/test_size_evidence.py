"""Independent EUR rows, NET and CUT evidence for check 8 of a real photo series."""
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
HARNESS = HERE.parent / "agent-harness"
sys.path.insert(0, str(HARNESS))
from cli_anything.sartoria import marker_quality, settings

SIZES = [36, 38]
PHOTO = os.environ.get("SARTORIA_TEST_PHOTO")


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf8")
    return digest(path)


def recorded_series():
    """Use sibling EUR folders, never absolute paths in an earlier manifest."""
    explicit = os.environ.get("SARTORIA_TEST_SERIES")
    if explicit:
        path = Path(explicit).resolve()
        return path / "series.json" if path.is_dir() else path
    root = HERE.parents[2] / "work/photo-journey"
    for pattern in ("*/jobs/*/series.json", "*/*/series.json", "*/series.json"):
        for path in sorted(root.glob(pattern)):
            if (read(path).get("sizes") == SIZES
                    and all((path.parent / f"EUR-{n}" / "marker.json").is_file() for n in SIZES)):
                return path
    return None


@unittest.skipUnless(settings.CONFIGURED, "Set SARTORIA_WORKSPACE for the approved body table")
class SizeEvidenceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="beden kanıtı ", dir=HERE)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.table = settings.WORKSPACE / "NEW_MODEL_BODY_STANDARD.json"
        standard = read(self.table)
        self.assertEqual(standard["id"], "user-eur-body-20261112")
        self.rows = {row["eur"]:row for row in standard["sizes"]}

    def assert_summary(self, summary):
        self.assertEqual(summary["schema"], 1)
        self.assertEqual(summary["sizes"], SIZES)
        self.assertEqual(summary["independentRows"], 2)
        self.assertEqual(summary["uniqueGeometry"], 2)
        self.assertIs(summary["productionApproved"], False)

    def assert_digital_copy(self, job, size):
        folder = Path(job["folder"])
        marker = read(folder / "marker.json")
        pattern = read(folder / "kalip.json")
        study = read(folder / "fotograf.json")
        record = read(folder / "kayit.json")
        review = read(folder / "review.json")
        for value in (job, marker, pattern, record, study["decision"]):
            self.assertEqual(value["size"], size)
        self.assertEqual(pattern["body"], self.rows[size])
        self.assertEqual(study["decision"]["row"], self.rows[size])
        self.assertEqual(pattern["studyId"], record["drawingId"])
        self.assertEqual(study["drawingId"], record["drawingId"])
        self.assertEqual(marker["photoSha256"], digest(Path(PHOTO)))
        for name in ("kalip.json", "kalip.dxf", "fotograf.json", "kayit.json"):
            stamp = digest(folder / name)
            self.assertEqual(marker["sources"][name], stamp)
            if name != "kayit.json":
                self.assertEqual(record["files"][name], stamp)
        self.assertEqual(review["sha256"]["json"], marker["sources"]["kalip.json"])
        self.assertEqual(review["sha256"]["dxf"], marker["sources"]["kalip.dxf"])
        self.assertEqual(review["manifestSha256"], marker["sources"]["kayit.json"])
        self.assertEqual(review["reviewSha256"], digest(folder / "review.tcad"))

        checks = marker["quality"]["checks"]
        self.assertEqual(len(checks), 13)
        self.assertEqual(checks[7]["id"], "all-sizes")
        self.assertEqual(checks[7]["evidence"]["seriesSizes"], SIZES)
        self.assertIn(checks[7]["status"], ("blocked", "not_run"),
                      "Separate digital sizes alone cannot certify all grading rules")
        self.assertIs(marker["productionApproved"], False)

        # Read the actual CAD paths. Undo only the sheet translation. A helper
        # preserves the repeated endpoint, while a closed CAD CUT implies it.
        cad = read(folder / "review.tcad")[1]["Pieces"]
        by_id = {path["Id"]:path for path in cad}
        self.assertEqual(len(by_id),len(cad))
        self.assertCountEqual([row["id"] for row in review["pieces"]],
                              [p["id"] for p in pattern["pieces"]])
        geometry = {"net":{}, "cut":{}}
        for row in review["pieces"]:
            p = pattern["pieces"][row["sourceIndex"]]
            self.assertEqual(row["id"], p["id"])
            dx,dy = row["translationMm"]
            helpers = [by_id[key] for key in row["helperIds"]]
            lines = [h for h in helpers if h["Name"] == p["id"]+" · NET"]
            self.assertEqual(len(lines), 1)
            for key,path in (("net",lines[0]), ("cut",by_id[row["tcadId"]])):
                self.assertEqual(path["Metadata"]["Size"], str(size))
                self.assertIs(path["Closed"], key == "cut")
                points = [(q["X"]-dx,q["Y"]-dy) for q in path["Points"]]
                if path["Closed"]:
                    points.append(points[0])
                with self.subTest(size=size, code=p["id"], path=key):
                    self.assertEqual(len(points), len(p[key]))
                    for (x,y),(u,v) in zip(points,p[key],strict=True):
                        self.assertAlmostEqual(x,u,delta=1e-6)
                        self.assertAlmostEqual(y,v,delta=1e-6)
                # Compare actual millimetre coordinates, ignoring translation,
                # names, file digests, random IDs and body-size labels.
                x0,y0 = points[0]
                geometry[key][p["id"]] = [(round(x-x0,6),round(y-y0,6)) for x,y in points]
        return geometry

    @unittest.skipUnless(PHOTO, "Set SARTORIA_TEST_PHOTO for public CLI acceptance")
    def test_public_series_binds_each_size_to_its_body_and_both_cad_paths(self):
        out = self.root / "numune"
        args = [sys.executable,"-B","-X","utf8","-m","cli_anything.sartoria","--json",
                "photo-series",str(Path(PHOTO).resolve()),"--sizes","36,38","--length-mm","1080",
                "--width-mm","1500","--sets","1","--out",str(out)]
        result = subprocess.run(args,cwd=HARNESS,capture_output=True,check=False,timeout=480)
        self.assertEqual(result.returncode,0,(result.stdout[:500],result.stderr[:500]))
        reply = json.loads(result.stdout)
        self.assertIs(reply["ok"],True)
        self.assertIs(reply["productionApproved"],False)
        series = read(out / "series.json")
        self.assertEqual(series,reply["data"])
        self.assert_summary(series["sizeEvidence"])
        self.assertEqual(series["sizes"],SIZES)
        geometry = []
        for item,size in zip(series["jobs"],SIZES,strict=True):
            self.assertEqual(Path(item["folder"]).resolve(),out / f"EUR-{size}")
            geometry.append(self.assert_digital_copy(item,size))
        for key in ("net","cut"):
            self.assertNotEqual(geometry[0][key],geometry[1][key],key)
        self.assert_summary(marker_quality.series_evidence(series["jobs"]))

    def copied_jobs(self):
        path = recorded_series()
        if path is None:
            self.skipTest("Set SARTORIA_TEST_SERIES to a recorded two-size series")
        jobs = read(path)["jobs"]
        self.assertEqual([r["size"] for r in jobs],SIZES)
        for job in jobs:
            name = f"EUR-{job['size']}"
            folder = self.root / name
            shutil.copytree(path.parent / name, folder)
            job["folder"] = str(folder)
            job["files"] = {k:str(folder / Path(v).name) for k,v in job["files"].items()}
            job["plotFiles"] = [str(folder / Path(v).name) for v in job["plotFiles"]]
        # Negative cases must start from readable, correctly rebound fixtures.
        self.assert_summary(marker_quality.series_evidence(jobs))
        return jobs

    @staticmethod
    def rebind(folder, pattern, study):
        # Renew the file stamps in the sandbox. Keep the genuine CAD and
        # marker geometry untouched so the comparator has independent evidence.
        record = read(folder / "kayit.json")
        marker = read(folder / "marker.json")
        review = read(folder / "review.json")
        for name,data in (("fotograf.json",study),("kalip.json",pattern)):
            marker["sources"][name] = record["files"][name] = save(folder / name,data)
        review["sha256"]["json"] = marker["sources"]["kalip.json"]
        review["manifestSha256"] = marker["sources"]["kayit.json"] = save(folder / "kayit.json",record)
        save(folder / "review.json",review)
        save(folder / "marker.json",marker)

    def test_repeated_or_incorrect_size_is_rejected(self):
        jobs = self.copied_jobs()
        with self.assertRaises(ValueError):
            marker_quality.series_evidence([jobs[0],copy.deepcopy(jobs[0])])
        jobs[1]["size"] = 40
        with self.assertRaises(ValueError):
            marker_quality.series_evidence(jobs)

    def test_matching_series_and_marker_lengths_must_match_both_sources(self):
        jobs = self.copied_jobs()
        length = jobs[0]["lengthMm"]
        for job in jobs:
            folder = Path(job["folder"])
            marker = read(folder / "marker.json")
            pattern = read(folder / "kalip.json")
            study = read(folder / "fotograf.json")
            self.assertEqual(job["lengthMm"], length)
            self.assertEqual(marker["lengthMm"], length)
            self.assertEqual(pattern["params"]["lengthMm"], length)
            self.assertEqual(study["decision"]["inputs"]["lengthMm"], length)
            job["lengthMm"] = marker["lengthMm"] = length + 10
            save(folder / "marker.json", marker)
        with self.assertRaises(ValueError):
            marker_quality.series_evidence(jobs)

    def test_correct_eur_number_cannot_use_another_body_row(self):
        jobs = self.copied_jobs()
        folder = Path(jobs[1]["folder"])
        pattern = read(folder / "kalip.json")
        study = read(folder / "fotograf.json")
        pattern["body"] = study["decision"]["row"] = dict(self.rows[36],eur=38)
        self.rebind(folder, pattern, study)
        with self.assertRaises(ValueError):
            marker_quality.series_evidence(jobs)

    def test_reusing_another_sizes_net_or_cut_is_rejected(self):
        jobs = self.copied_jobs()
        folder = Path(jobs[1]["folder"])
        small = read(Path(jobs[0]["folder"]) / "kalip.json")
        by_code = {p["id"]:p for p in small["pieces"]}
        large = read(folder / "kalip.json")
        study = read(folder / "fotograf.json")
        for paths in (("net",),("cut",),("net","cut")):
            with self.subTest(paths=paths):
                changed = copy.deepcopy(large)
                for p in changed["pieces"]:
                    for key in paths:
                        p[key] = by_code[p["id"]][key]
                self.rebind(folder,changed,study)
                with self.assertRaises(ValueError):
                    marker_quality.series_evidence(jobs)


if __name__ == "__main__":
    unittest.main()
