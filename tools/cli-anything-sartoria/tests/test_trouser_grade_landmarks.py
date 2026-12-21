"""Read both trouser darts independently in each real EUR drawing and its bound CAD."""
from collections import Counter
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
from cli_anything.sartoria import marker, marker_quality


SERIES = Path(os.environ.get("SARTORIA_TEST_TROUSER_SERIES",
                             ROOT.parents[1] / "work/photo-journey/teslim20-pantolon"))
SIZES = list(range(32, 63, 2))
PRESS = {"M01": "ön orta", "M02": "arka orta"}
EPS = 1e-6  # Digital coordinate precision only. No grade or sewing tolerance.


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stamp(path, obj):
    path.write_bytes(json.dumps(obj, ensure_ascii=False).encode("utf-8"))
    return digest(path)


class TrouserGradeLandmarksTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if "SARTORIA_TEST_TROUSER_SERIES" not in os.environ and not SERIES.exists():
            raise unittest.SkipTest("Set SARTORIA_TEST_TROUSER_SERIES to the complete EUR 32–62 archive.")
        cls.jobs = {r["size"]: r for r in read(SERIES / "series.json")["jobs"]}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="trouser-grade-")
        self.addCleanup(tmp.cleanup)
        self.temp = Path(tmp.name)
        self.assertEqual(sorted(self.jobs), SIZES)

    def copy_job(self, size, out):
        # Re-render the phone proof. A stale PDF must never satisfy the test.
        shutil.copytree(SERIES / f"EUR-{size}", out, ignore=shutil.ignore_patterns("telefon.pdf"))
        return dict(self.jobs[size], folder=str(out))

    def points(self, actual, expected):
        self.assertEqual(len(actual), len(expected))
        for point, target in zip(actual, expected):
            self.assertLessEqual(math.dist(point, target), EPS, (point, target))

    def measure(self, folder, size):
        source = read(folder / "kalip.json")
        review = read(folder / "review.json")
        self.assertEqual((source["kind"], source["units"], source["size"], source["body"]["eur"]),
                         ("olcupantolon", "mm", size, size))
        self.assertEqual(review["reviewSha256"], digest(folder / "review.tcad"))
        self.assertEqual(review["sha256"]["json"], digest(folder / "kalip.json"))
        paths = read(folder / "review.tcad")[1]["Pieces"]
        by_id = {p["Id"]: p for p in paths}
        self.assertEqual(len(paths), len(by_id))
        expected = {}
        for code, press in PRESS.items():
            panel, = [p for p in source["pieces"] if p["id"] == code]
            row, = [p for p in review["pieces"] if p["id"] == code]
            mark, = [m for m in panel["marks"] if m["role"] == "dart"]
            dart, = panel["darts"]
            self.assertEqual((mark["id"], dart["id"], dart["pressTo"]), ("BEL-PENS", "BEL-PENS", press))
            self.assertEqual(mark["points"], dart["points"])
            self.assertEqual([m for m in row["marks"] if m["role"] == "dart"], [mark])
            self.assertIs(mark.get("plot", True), True)
            self.assertIsNone(mark.get("copyScope"))

            def unshift(suffix):
                path, = [by_id[k] for k in row["helperIds"] if by_id[k]["Name"].endswith(suffix)]
                self.assertTrue(path["Name"].startswith(code + " · "))
                self.assertEqual((path["Metadata"]["Size"], path["Metadata"]["Role"]), (str(size), "Yardımcı"))
                self.assertIs(path["Closed"], False)
                x, y = row["translationMm"]
                return [[p["X"] - x, p["Y"] - y] for p in path["Points"]]

            self.points(unshift(" · NET"), panel["net"])
            cad = unshift(" · dart")
            self.points(cad, mark["points"])
            # Locate the two feet independently on the directed NET, never by a
            # fixed vertex index or by matching a neighbouring size's point count.
            edge = panel["edges"][0]
            self.assertEqual(edge["id"], "waist")
            waist = panel["net"][:len(edge["points"])]
            self.assertEqual(waist, edge["points"])
            self.assertLess(waist[0][0], waist[-1][0])
            i, j = [next_index for foot in (cad[0], cad[2])
                    for next_index, point in enumerate(waist) if math.dist(point, foot) <= EPS]
            self.assertLess(i, j)
            a, apex, b = waist[i], cad[1], waist[j]
            self.assertGreater((b[0]-a[0])*(apex[1]-a[1]) - (b[1]-a[1])*(apex[0]-a[0]), 0)
            mid = [(u+v)/2 for u, v in zip(a, b)]
            stations = [math.fsum(map(math.dist, waist[:k], waist[1:k+1])) for k in (i, j)]
            expected[code] = dict(pointsMm=[a, apex, b], footStationsMm=stations,
                                  mouthMm=math.dist(a, b), lengthMm=math.dist(mid, apex))
        return expected

    def check_published(self, folder, row, expected):
        import pymupdf
        record = read(folder / "marker.json")
        self.assertIs(record["productionApproved"], False)
        self.assertIs(record["deviceSent"], False)
        checks = record["quality"]["checks"]
        self.assertEqual(len(checks), 13)
        self.assertEqual(len({c["id"] for c in checks}), 13)
        self.assertEqual(Counter(c["status"] for c in checks), Counter(record["quality"]["counts"]))
        item = checks[7]
        self.assertEqual((item["id"], item["status"]), ("all-sizes", "blocked"))
        evidence = item["evidence"]
        self.assertIs(evidence["allControlPointsVerified"], False)
        self.assertEqual((evidence["seriesSizes"], evidence["gradeStepCount"]), (SIZES, 15))
        public = evidence["trouserDartGrade"]
        for k in ("size", "sourceSha256", "darts"):
            self.assertEqual(public[k], row[k])
        self.assertEqual((public["dartCount"], public["stepCount"]), (32, 15))
        self.assertIsNone(public["gradeToleranceMm"])
        self.assertIs(public["physicalFitVerified"], False)
        self.assertIs(public["productionApproved"], False)
        self.assertIn("32", item["message"])
        for data in expected.values():
            text = f"{data['mouthMm']:.3f}".rstrip("0").rstrip(".").replace(".", ",")
            self.assertIn(text, item["message"])
        self.assertEqual(record["mobileSha256"], digest(folder / "telefon.pdf"))
        with pymupdf.open(folder / "telefon.pdf") as doc:
            proof = " ".join(" ".join(page.get_text() for page in doc).split())
        for check in checks:
            self.assertIn(check["name"], proof)
        self.assertIn(" ".join(item["message"].split()), proof)

    def test_real_cli_series_reports_both_darts_all_steps_and_new_phone_pages(self):
        from cli_anything.sartoria.cli import cli
        from click.testing import CliRunner

        # Only the original photo-to-single-size drawing stage is replayed from
        # the archive. Use the real CLI, series verification, publisher and PDF.
        def replay(photo, size, length, width, sets, sheet, out, **kwargs):
            self.assertTrue(kwargs["_in_series"])
            return self.copy_job(size, out)

        first = self.jobs[32]
        out = self.temp / "published"
        args = ["--json", "photo-series", "archived.jpg", "--sizes", ",".join(map(str, SIZES)),
                "--length-mm", str(first["lengthMm"]), "--width-mm", str(first["widthMm"]),
                "--sets", str(first["sets"]), "--out", str(out)]
        with patch.object(marker, "run_marker", side_effect=replay):
            reply = CliRunner().invoke(cli, args, catch_exceptions=False)
        self.assertEqual(reply.exit_code, 0, reply.output[:300])
        result = json.loads(reply.output)
        self.assertIs(result["ok"], True)
        self.assertIs(result["productionApproved"], False)
        series = read(out / "series.json")
        self.assertEqual(result["data"], series)
        expected = {s: self.measure(out / f"EUR-{s}", s) for s in SIZES}
        evidence = series["sizeEvidence"]
        self.assertIn("trouserDartGrade", evidence.keys())
        grade = evidence["trouserDartGrade"]
        self.assertEqual(grade["dartCount"], 32)
        self.assertIsNone(grade["gradeToleranceMm"])
        for flag in ("allControlPointsVerified", "physicalFitVerified", "productionApproved"):
            self.assertIs(grade[flag], False)
        self.assertEqual([r["size"] for r in grade["rows"]], SIZES)
        for row in grade["rows"]:
            size = row["size"]
            folder = out / f"EUR-{size}"
            self.assertEqual(row["sourceSha256"], digest(folder / "kalip.json"))
            self.assertEqual([d["piece"] for d in row["darts"]], list(PRESS))
            for dart in row["darts"]:
                code = dart["piece"]
                ref = expected[size][code]
                self.assertEqual((dart["id"], dart["pressTo"]), ("BEL-PENS", PRESS[code]))
                self.points(dart["pointsMm"], ref["pointsMm"])
                self.points([dart["footStationsMm"]], [ref["footStationsMm"]])
                for key in ("mouthMm", "lengthMm"):
                    self.assertAlmostEqual(dart[key], ref[key], delta=EPS)
            self.check_published(folder, row, expected[size])

        self.assertEqual([(s["fromSize"], s["toSize"]) for s in grade["steps"]], list(zip(SIZES, SIZES[1:])))
        for step in grade["steps"]:
            start, end = step["fromSize"], step["toSize"]
            self.assertEqual([d["piece"] for d in step["darts"]], list(PRESS))
            for delta in step["darts"]:
                code = delta["piece"]
                self.assertEqual(delta["id"], "BEL-PENS")
                a, b = expected[start][code], expected[end][code]
                changes = [[x2-x1, y2-y1] for (x1,y1),(x2,y2) in zip(a["pointsMm"], b["pointsMm"])]
                self.points(delta["pointDeltasMm"], changes)
                for field in ("mouth", "length"):
                    value = b[field+"Mm"] - a[field+"Mm"]
                    self.assertAlmostEqual(delta[field+"DeltaMm"], value, delta=EPS)
                self.assertGreater(math.hypot(*changes[1]), EPS)
                if end <= 46:
                    self.assertAlmostEqual(delta["mouthDeltaMm"], 0, delta=EPS)
                else:
                    self.assertLess(delta["mouthDeltaMm"], 0)
        for size, mouths in ((46, (14.015, 26.074)), (48, (13.474, 25.069))):
            for code, mouth in zip(PRESS, mouths):
                self.assertEqual(round(expected[size][code]["mouthMm"], 3), mouth)

    def test_changed_cad_foot_or_apex_rejected_even_when_metadata_is_restamped(self):
        for code, index in (("M01", 0), ("M02", 1)):
            with self.subTest(piece=code, point=index):
                folder = self.temp / f"{code}-46"
                job = self.copy_job(46, folder)
                other = self.copy_job(48, self.temp / f"{code}-48")
                self.assertEqual(marker_quality.series_evidence([job, other])["independentRows"], 2)
                doc = read(folder / "review.tcad")
                dart, = [p for p in doc[1]["Pieces"] if p["Name"] == f"{code} · 1 · dart"]
                dart["Points"][index]["X"] += 2
                review = read(folder / "review.json")
                review["reviewSha256"] = stamp(folder / "review.tcad", doc)
                manifest = read(folder / "marker.json")
                manifest["reviewMetadataSha256"] = stamp(folder / "review.json", review)
                stamp(folder / "marker.json", manifest)
                with self.assertRaises(ValueError):
                    marker_quality.series_evidence([job, other])

    def test_front_dart_and_knee_ids_cannot_be_interchanged(self):
        folder = self.temp / "EUR-46"
        job = self.copy_job(46, folder)
        other = self.copy_job(48, self.temp / "EUR-48")
        self.assertEqual(marker_quality.series_evidence([job, other])["independentRows"], 2)
        doc = read(folder / "review.tcad")
        front = {p["Name"]: p for p in doc[1]["Pieces"] if p["Name"].startswith("M01 · ")}
        dart, knee = front["M01 · 1 · dart"], front["M01 · 2 · level"]
        self.assertNotEqual(dart["Id"], knee["Id"])
        # The same coordinates, names and set of IDs remain. Only which
        # helper the documented dart ID actually identifies has changed.
        dart["Id"], knee["Id"] = knee["Id"], dart["Id"]
        review = read(folder / "review.json")
        review["reviewSha256"] = stamp(folder / "review.tcad", doc)
        manifest = read(folder / "marker.json")
        manifest["reviewMetadataSha256"] = stamp(folder / "review.json", review)
        stamp(folder / "marker.json", manifest)
        with self.assertRaises(ValueError):
            marker_quality.series_evidence([job, other])

    def test_wrong_press_direction_rejected_with_current_source_hashes(self):
        folder = self.temp / "EUR-46"
        job = self.copy_job(46, folder)
        other = self.copy_job(48, self.temp / "EUR-48")
        self.assertEqual(marker_quality.series_evidence([job, other])["independentRows"], 2)
        pattern = read(folder / "kalip.json")
        front, = [p for p in pattern["pieces"] if p["id"] == "M01"]
        front["darts"][0]["pressTo"] = PRESS["M02"]
        manifest = read(folder / "marker.json")
        sources = manifest["sources"]
        sources["kalip.json"] = stamp(folder / "kalip.json", pattern)
        record = read(folder / "kayit.json")
        record["files"]["kalip.json"] = sources["kalip.json"]
        sources["kayit.json"] = stamp(folder / "kayit.json", record)
        review = read(folder / "review.json")
        review["sha256"]["json"] = sources["kalip.json"]
        review["manifestSha256"] = sources["kayit.json"]
        manifest["reviewMetadataSha256"] = stamp(folder / "review.json", review)
        stamp(folder / "marker.json", manifest)
        with self.assertRaises(ValueError):
            marker_quality.series_evidence([job, other])


if __name__ == "__main__":
    unittest.main()
