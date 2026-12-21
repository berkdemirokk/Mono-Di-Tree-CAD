"""Run on a released two-size skirt using SARTORIA_TEST_CIRCLE_SERIES.

Only temporary JSON copies are edited. Source NET, CAD and marker output remain untouched.
"""
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import unittest
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agent-harness"))
from cli_anything.sartoria import marker_quality

SERIES = Path(os.environ.get("SARTORIA_TEST_CIRCLE_SERIES", ROOT.parents[1] / "work/photo-journey/teslim32-klos"))


def packed(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False).encode("utf-8")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


class CircleFinalCutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not SERIES.exists() and "SARTORIA_TEST_CIRCLE_SERIES" not in os.environ:
            raise unittest.SkipTest("Set SARTORIA_TEST_CIRCLE_SERIES to the released EUR 36/38 circle-skirt series")
        cls.series = json.loads((SERIES / "series.json").read_bytes())

    def check_job(self, size, edit=None):
        folder = SERIES / f"EUR-{size}"
        job = json.loads((folder / "marker.json").read_bytes())
        job.pop("quality")
        files = {name: (folder / name).read_bytes() for name in ("kalip.json", "fotograf.json", "kayit.json")}
        for name, raw in files.items():
            self.assertEqual(digest(raw), job["sources"][name])
        pattern = json.loads(files["kalip.json"])
        record = json.loads(files["kayit.json"])
        photo = json.loads(files["fotograf.json"])
        row, = [r for r in self.series["sizeEvidence"]["rows"] if r["size"] == size]
        self.assertEqual(row["sourceSha256"], job["sources"]["kalip.json"])
        self.assertEqual((job["model"], job["size"], job["photoSha256"]),
                         ("etek", size, photo["trace"]["inputSha256"]))
        self.assertEqual((pattern["size"], record["size"], pattern["body"]["eur"]), (size,)*3)
        self.assertEqual({p["id"] for p in pattern["pieces"]}, {"E01", "E02", "E03"})
        pieces = {p["id"]: p for p in pattern["pieces"]}
        if edit:
            original_net = packed([p["net"] for p in pieces.values()])
            edit(pieces, job)
            self.assertEqual(original_net, packed([p["net"] for p in pieces.values()]))
            files["kalip.json"] = packed(pattern)
            stamp = digest(files["kalip.json"])
            record["files"]["kalip.json"] = job["sources"]["kalip.json"] = stamp
            files["kayit.json"] = packed(record)
            job["sources"]["kayit.json"] = digest(files["kayit.json"])
            for page in job["layouts"]:
                for copy in page["pieces"]:
                    origin = uuid.uuid5(uuid.NAMESPACE_URL, f"sheet:{stamp}/{list(pieces).index(copy['code'])}")
                    instance = uuid.uuid5(origin, f"copy/{copy['copy']-1}")
                    copy["sourceId"] = str(origin)
                    copy["copyId"] = str(uuid.uuid5(instance, str(copy["set"])))
        with tempfile.TemporaryDirectory(prefix="klos-cut-") as temp:
            for name, raw in files.items():
                (Path(temp) / name).write_bytes(raw)
            report = marker_quality.build_report(job, temp)
        self.assertIs(report["productionApproved"], False)
        self.assertEqual(len(report["checks"]), 13)
        checks = {r["id"]: r for r in report["checks"]}
        self.assertNotEqual(checks["fit"]["status"], "pass")
        self.assertNotEqual(checks["fabric-ease"]["status"], "pass")
        return checks["allowance"], job, pieces

    def require_complete(self, allowance, job, pieces):
        self.assertEqual(allowance["status"], "pass", allowance["message"])
        evidence = allowance["evidence"]
        self.assertEqual(evidence["rigidCopies"], 4)
        final = evidence["finalCut"]
        self.assertEqual((final["model"], final["size"], final["sourceSha256"]),
                         (job["model"], job["size"], job["sources"]["kalip.json"]))
        self.assertIs(final["physicalFitVerified"], False)
        self.assertIs(final["productionApproved"], False)
        self.assertTrue(0 < final["arithmeticEpsilonMm"] <= 1e-5)
        self.assertCountEqual([r["piece"] for r in final["pieces"]], pieces.keys())
        for r in final["pieces"]:
            p = pieces[r["piece"]]
            self.assertEqual((r["netSegments"], r["cutSegments"], r["corners"], r["notches"]),
                             (len(p["net"])-1, len(p["cut"])-1, len(p["corners"]), len(p["notches"])))
            residual = r["maxResidualMm"]
            self.assertIn(type(residual), (float, int))
            self.assertTrue(math.isfinite(residual) and 0 <= residual <= final["arithmeticEpsilonMm"])

    def tip_index(self, piece):
        notch, = [n for n in piece["notches"] if n["edge"] == "side" and n["role"] == "Basen"]
        i, = [i for i,p in enumerate(piece["cut"][:-1]) if math.dist(p, notch["tip"]) < 1e-8]
        self.assertTrue({i-1,i,i+1}.issubset(piece["corners"]))
        return i

    def test_both_published_sizes_have_independent_whole_cut_evidence(self):
        self.assertEqual(self.series["sizes"], [36, 38])
        self.assertEqual(len({r["sourceSha256"] for r in self.series["sizeEvidence"]["rows"]}), 2)
        for size in self.series["sizes"]:
            with self.subTest(size=size):
                self.require_complete(*self.check_job(size))

    def test_missing_real_hip_v_tip_is_rejected(self):
        def remove(pieces, job):
            front = pieces["E01"]
            front["corners"].remove(self.tip_index(front))
        for size in (36, 38):
            with self.subTest(size=size):
                check, _, _ = self.check_job(size, remove)
                self.assertEqual(check["status"], "failed", check["message"])

    def test_back_hem_corner_cannot_be_replaced_by_a_smooth_arc_sample(self):
        def change(pieces, job):
            back = pieces["E02"]
            ring = [complex(*p) for p in back["cut"][:-1]]
            join = max(range(len(ring)), key=lambda k: ring[k].imag)
            def turn(i):
                ratio = (ring[(i+1) % len(ring)]-ring[i])/(ring[i]-ring[i-1])
                return math.degrees(math.atan2(abs(ratio.imag), ratio.real))
            self.assertGreater(turn(join), 12)
            self.assertLess(turn(join-1), 12)
            self.assertNotIn(join-1, back["corners"])
            back["corners"] = sorted(join-1 if k == join else k for k in back["corners"])
        for size in (36, 38):
            with self.subTest(size=size):
                check, _, _ = self.check_job(size, change)
                self.assertEqual(check["status"], "failed", check["message"])

    def test_extra_sample_on_v_leg_is_allowed_but_cannot_replace_a_mouth_corner(self):
        def midpoint(points, i):
            points.insert(i+1, [(a+b)/2 for a,b in zip(points[i],points[i+1])])

        def change(pieces, job):
            back = pieces["E02"]
            i = self.tip_index(back)
            # Source and both placed copies gain the same collinear V-leg sample.
            midpoint(back["cut"], i)
            back["corners"] = [k if k <= i else k+1 for k in back["corners"]]
            copies = [p for page in job["layouts"] for p in page["pieces"] if p["code"] == "E02"]
            self.assertCountEqual([p["mirror"] for p in copies], [False, True])
            for copy in copies:
                midpoint(copy["cut"], i)
            if replace:
                back["corners"].remove(i+2)
                back["corners"].append(i+1)
                back["corners"].sort()

        for size in (36, 38):
            for replace in (False, True):
                with self.subTest(size=size, replace=replace):
                    check, job, pieces = self.check_job(size, change)
                    if replace:
                        self.assertEqual(check["status"], "failed", check["message"])
                    else:
                        self.require_complete(check, job, pieces)


if __name__ == "__main__":
    unittest.main()
