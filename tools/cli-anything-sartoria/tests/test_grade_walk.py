"""One public photo-series run. Measure directed NET edges in the source frame."""
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
PHOTO = os.environ.get("SARTORIA_TEST_PHOTO")
WORKSPACE = os.environ.get("SARTORIA_WORKSPACE")
PNT_5036 = "1468e82d969a3813b414e1fed7b8a69efdd8bcc7d2d00cd260267c3de1e10e01"
EPS_MM = 1e-6  # Only serialization and summation noise.


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def length(path):
    return math.fsum(math.hypot(u-x, v-y) for (x,y),(u,v) in zip(path, path[1:]))


@unittest.skipUnless(PHOTO and WORKSPACE, "Set SARTORIA_TEST_PHOTO and SARTORIA_WORKSPACE")
class GradeWalkTests(unittest.TestCase):
    def keyed(self, rows):
        self.assertIsInstance(rows, list)
        self.assertTrue(rows)
        index = {row["id"]: row for row in rows}
        self.assertEqual(len(index), len(rows), "Duplicate part, edge or check ID")
        return index

    def check_mm(self, actual, expected):
        self.assertIn(type(actual), (int, float))
        self.assertTrue(math.isfinite(actual))
        self.assertAlmostEqual(actual, expected, delta=EPS_MM)

    def paths(self, pattern):
        # In PNT-5036 the source edges cover the NET ring in order, sharing
        # one endpoint. Read its actual vertices, not a precomputed length,
        # the page translation or a mirrored CUT copy.
        parts = {}
        for code, piece in self.keyed(pattern["pieces"]).items():
            net = piece["net"]
            self.assertEqual(net[0], net[-1])
            parts[code] = {}
            cursor = 0
            for name, edge in self.keyed(piece["edges"]).items():
                count = len(edge["points"])
                self.assertGreaterEqual(count, 2)
                path = net[cursor:cursor+count]
                for actual, declared in zip(path, edge["points"], strict=True):
                    self.assertLessEqual(math.dist(actual, declared), EPS_MM, (code, name))
                parts[code][name] = path
                cursor += count-1
            self.assertEqual(cursor, len(net)-1, code)
        self.assertEqual(set(parts), {"M01", "M02", "M03"})
        return parts

    def test_reverse_request_reports_one_ascending_step_with_every_net_edge(self):
        photo = Path(PHOTO).resolve()
        table = Path(WORKSPACE).resolve() / "NEW_MODEL_BODY_STANDARD.json"
        self.assertEqual(digest(photo), PNT_5036, "Use the registered PNT-5036.jpg")
        table_hash = digest(table)
        standard = read(table)
        self.assertEqual(standard["id"], "user-eur-body-20261112")
        self.assertEqual(standard["unit"], "cm")
        self.assertEqual(standard["measurementKind"], "full-body-circumferences")
        body = {r["eur"]: r for r in standard["sizes"]}

        temp = tempfile.TemporaryDirectory(prefix="seri adımı ", dir=ROOT)
        self.addCleanup(temp.cleanup)
        out = Path(temp.name).resolve() / "ters sıra"
        command = [sys.executable, "-B", "-X", "utf8", "-m", "cli_anything.sartoria",
                   "--json", "photo-series", str(photo), "--sizes", "38,36",
                   "--length-mm", "1080", "--width-mm", "1500", "--sets", "1", "--out", str(out)]
        try:
            result = subprocess.run(command, cwd=ROOT / "agent-harness", capture_output=True,
                                    timeout=480, check=False)
        finally:
            self.assertEqual((digest(photo), digest(table)), (PNT_5036, table_hash))
        self.assertEqual(result.returncode, 0, (result.stdout[:500], result.stderr[:500]))
        reply = json.loads(result.stdout)
        self.assertIs(reply["ok"], True)
        self.assertEqual(reply["command"], "photo-series")
        self.assertIs(reply["productionApproved"], False)
        series = read(out / "series.json")
        self.assertEqual(reply["data"], series)
        self.assertIs(series["productionApproved"], False)
        self.assertCountEqual(series["sizes"], [36, 38])
        walk = series["sizeEvidence"]["gradeWalk"]
        self.assertIs(walk["allControlPointsVerified"], False)
        self.assertIsInstance(walk["steps"], list)
        self.assertEqual(len(walk["steps"]), 1)
        step = walk["steps"][0]
        self.assertEqual((step["fromSize"], step["toSize"]), (36, 38))

        net, fit = {}, {}
        for size in (36, 38):
            folder = out / f"EUR-{size}"
            marker = read(folder / "marker.json")
            self.assertEqual((marker["size"], marker["photoSha256"]), (size, PNT_5036))
            self.assertIs(marker["productionApproved"], False)
            self.assertEqual(marker["sources"]["kalip.json"], digest(folder / "kalip.json"))
            pattern = read(folder / "kalip.json")
            self.assertEqual((pattern["units"], pattern["size"], pattern["body"]), ("mm", size, body[size]))
            net[size] = self.paths(pattern)
            quality = marker["quality"]
            self.assertIs(quality["productionApproved"], False)
            checks = self.keyed(quality["checks"])
            self.assertEqual(len(checks), 13)
            grading = checks["all-sizes"]
            self.assertIn(grading["status"], ("blocked", "not_run"))
            self.assertEqual(grading["evidence"]["gradeStepCount"], 1)
            self.assertIs(grading["evidence"]["allControlPointsVerified"], False)
            fit[size] = checks["fabric-ease"]["evidence"]

        for region, field in (("waist", "netClosedWaistMm"), ("hip", "netHipMm")):
            body_delta = 10 * (body[38][region+"Cm"] - body[36][region+"Cm"])
            self.check_mm(step[region+"BodyDeltaMm"], body_delta)
            self.check_mm(step[region+"NetDeltaMm"], fit[38][field] - fit[36][field])

        reported = self.keyed(step["parts"])
        self.assertEqual(reported.keys(), net[36].keys())
        self.assertEqual(reported.keys(), net[38].keys())
        for code, part in reported.items():
            edges = self.keyed(part["edges"])
            self.assertEqual(edges.keys(), net[36][code].keys(), code)
            self.assertEqual(edges.keys(), net[38][code].keys(), code)
            for name, edge in edges.items():
                with self.subTest(part=code, edge=name):
                    small, large = net[36][code][name], net[38][code][name]
                    self.check_mm(edge["lengthDeltaMm"], length(large)-length(small))
                    for key, index in (("startDeltaMm", 0), ("endDeltaMm", -1)):
                        delta = edge[key]
                        self.assertIsInstance(delta, list)
                        self.assertEqual(len(delta), 2)
                        for axis in range(2):
                            self.check_mm(delta[axis], large[index][axis]-small[index][axis])


if __name__ == "__main__":
    unittest.main()
