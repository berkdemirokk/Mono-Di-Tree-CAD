"""Public CLI acceptance for the 142-degree skirt, including the real two-size series."""
from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = os.environ.get("SARTORIA_WORKSPACE")
PHOTO = os.environ.get("SARTORIA_TEST_CIRCLE_PHOTO")
PHOTO_SHA = "31cbc7bac108ade9c4d9c7bbb2823db93bdda4afba50c2d32bf592daaeafe1d2"
EPS = 1e-6  # Digital coordinate comparison only.
# etek.py: the 680 mm includes the 35 mm band. The hem uses binding, not a turnback.
RECIPE = {
    "E01": ("kat", 1, [("waist", 10), ("side", 10), ("hem", 0), ("centre", 0)]),
    "E02": ("çift", 2, [("waist", 10), ("side", 10), ("hem", 0), ("centre", 15)]),
    "E03": ("tam", 1, [("attach", 10), ("zipA", 15), ("inside", 10), ("zipB", 15)]),
}


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def length(points):
    return math.fsum(map(math.dist, points, points[1:]))


def has_offset(a, b, cut, sa):
    """Require a real CUT segment on the outward parallel with positive directed overlap."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    span = math.hypot(dx, dy)

    def offset(p):
        return ((p[0] - a[0]) * dy - (p[1] - a[1]) * dx) / span

    def along(p):
        return ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / span

    return any(abs(offset(u) - sa) < EPS and abs(offset(v) - sa) < EPS and
               min(span, along(v)) - max(0, along(u)) > EPS for u, v in zip(cut, cut[1:]))


@unittest.skipUnless(PHOTO and WORKSPACE, "Set SARTORIA_TEST_CIRCLE_PHOTO and SARTORIA_WORKSPACE")
class CirclePhotoWorkflow(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="circle-photo-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.photo = self.root / "photo.jpg"
        self.assertEqual(digest(Path(PHOTO)), PHOTO_SHA)
        shutil.copyfile(PHOTO, self.photo)
        table = Path(WORKSPACE) / "NEW_MODEL_BODY_STANDARD.json"
        self.rows = {r["eur"]: r for r in read(table)["sizes"]}
        self.addCleanup(lambda: self.assertEqual(digest(self.photo), PHOTO_SHA))

    def invoke(self, out, selection, *, series=False, mm=680, success=True):
        command = "photo-series" if series else "photo-marker"
        args = [sys.executable, "-B", "-X", "utf8", "-m", "cli_anything.sartoria", "--json", command,
                str(self.photo), "--sizes" if series else "--size", selection, "--length-mm", str(mm),
                "--width-mm", "1500", "--sets", "1", "--out", str(out)]
        result = subprocess.run(args, cwd=ROOT / "agent-harness", capture_output=True, timeout=480)
        reply = json.loads(result.stdout)
        self.assertEqual(result.returncode == 0, success, result.stdout[:350])
        self.assertIs(reply["ok"], success)
        self.assertIs(reply["productionApproved"], False)
        if not success:
            self.assertNotIn("data", reply)
            return
        self.assertEqual(reply["command"], command)
        data = reply["data"]
        self.assertEqual(Path(data["folder"]), out)
        self.assertIs(data["productionApproved"], False)
        self.assertIs(data["deviceSent"], False)
        return data

    def geometry(self, pattern, size):
        self.assertEqual((pattern["kind"], pattern["size"], pattern["units"]), ("etek", size, "mm"))
        self.assertEqual(pattern["body"], self.rows[size])
        params = pattern["params"]
        self.assertEqual([params[k] for k in ("lengthMm", "bandMm", "arcDeg", "waistEaseMm")], [680, 35, 142, 20])
        waist = 10 * self.rows[size]["waistCm"] + params["waistEaseMm"]
        angle = math.radians(142)
        radius = waist / angle
        height = 680 - params["bandMm"]
        pieces = {p["id"]: p for p in pattern["pieces"]}
        self.assertCountEqual([p["id"] for p in pattern["pieces"]], RECIPE.keys())
        for code, piece in pieces.items():
            method, count, allowances = RECIPE[code]
            self.assertEqual((piece["method"], piece["quantity"], piece["mirror"]), (method, count, code == "E02"))
            self.assertFalse(piece.get("darts"))
            self.assertEqual([(e["id"], e["sa"]) for e in piece["edges"]], allowances)
            self.assertEqual([e["id"] for e in piece["edges"] if e["fold"]], ["centre"] if code == "E01" else [])
            self.assertEqual(piece["net"], [p for e in piece["edges"] for p in e["points"][:-1]] + [piece["net"][0]])
            self.assertEqual(piece["cut"][0], piece["cut"][-1])
            for edge in piece["edges"]:
                for a, b in zip(edge["points"], edge["points"][1:]):
                    self.assertTrue(has_offset(a, b, piece["cut"], edge["sa"]), (size, code, edge["id"], a))
            for n in piece["notches"]:
                self.assertIn(n["tip"], piece["cut"])
                self.assertAlmostEqual(math.dist(n["center"], n["tip"]), 3.2, delta=EPS)
            edges = {e["id"]: e["points"] for e in piece["edges"]}
            if code == "E03":
                self.assertEqual(piece["marks"], [{"role": "fold", "points": [[0, 35], [waist, 35]]}])
                self.assertEqual([n["netStationMm"] for n in piece["notches"]], [waist * i / 8 for i in range(1, 8)])
                self.assertEqual((length(edges["attach"]), length(edges["inside"]), length(edges["zipA"])),
                                 (waist, waist, 70))
                continue
            self.assertEqual(piece["marks"], [])
            for name, r in (("waist", radius), ("hem", radius + height)):
                arc = edges[name]
                self.assertGreater(len(arc), 2)
                for x, y in arc:
                    self.assertAlmostEqual(math.hypot(x, y + radius), r, delta=EPS)
                sweep = abs(math.atan2(arc[-1][0], arc[-1][1] + radius) -
                            math.atan2(arc[0][0], arc[0][1] + radius))
                self.assertAlmostEqual(math.degrees(sweep) * 4, 142, delta=EPS)
                # The source construction allows 0.01 mm on each full four-quarter arc.
                self.assertAlmostEqual(length(arc) * 4, r * angle, delta=.01)
            self.assertAlmostEqual(length(edges["side"]) + 35, 680, delta=EPS)
            self.assertEqual(edges["centre"], [[0, height], [0, 0]])
            marks = {n["edge"]: n for n in piece["notches"]}
            self.assertAlmostEqual(marks["side"]["netStationMm"], 200, delta=EPS)
            self.assertAlmostEqual(marks["waist"]["netStationMm"], length(edges["waist"]) / 2, delta=EPS)
            if code == "E02":
                self.assertEqual(marks["centre"]["role"], "Fermuar bitişi")
                self.assertAlmostEqual(marks["centre"]["netStationMm"], height - 200, delta=EPS)
        return pieces

    def check_layouts(self, folder, job, pieces, review):
        pages = job["layouts"]
        self.assertCountEqual([page["fold"] for page in pages], [True, False])
        placed = [p for page in pages for p in page["pieces"]]
        self.assertEqual(len({p["copyId"] for p in placed}), 4)
        self.assertCountEqual([(p["code"], p["copy"], p["mirror"]) for p in placed],
                              [("E01", 1, False), ("E02", 1, False), ("E02", 2, True), ("E03", 1, False)])
        for page in pages:
            self.assertEqual((page["widthMm"], page["plotUnitsPerMm"]), (1500, 40))
            raw = (folder / page["plt"]).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), page["pltSha256"])

            def plotted(points):
                xy = [(round(40*x), round(40*(page["lengthMm"]-y))) for x, y in points]
                path = "".join(f"{'PD' if i else 'PU'}{x},{y};" for i, (x, y) in enumerate(xy))
                self.assertIn((path + "PU;").encode("ascii"), raw)

            for copy in page["pieces"]:
                code = copy["code"]
                src = pieces[code]
                self.assertEqual((copy["method"], copy["notches"]), (src["method"], len(src["notches"])))
                self.assertEqual(copy["sourceId"], review[code]["tcadId"])
                self.assertEqual(page["fold"], code == "E01")
                self.assertEqual(bool(copy["fold"]), code == "E01")
                # E03 has a horizontal grain rotated to vertical. Both skirt
                # panels stay upright, with only the second back reflected.
                x0, y0 = src["grain"][0]
                gx, gy = copy["grain"][0]
                def check_path(original, actual):
                    self.assertEqual(len(original), len(actual))
                    for (x, y), q in zip(original, actual):
                        u, v = (y0-y, x-x0) if code == "E03" else (x-x0, y-y0)
                        self.assertLessEqual(math.dist([gx + (-u if copy["mirror"] else u), gy + v], q), EPS)
                    plotted(actual)
                check_path(src["cut"], copy["cut"])
                check_path(src["grain"], copy["grain"])
                if code == "E01":
                    fold = [p for p in copy["cut"][:-1] if abs(p[0]-12) < EPS]
                    self.assertEqual(len(fold), 2)
                    self.assertEqual(len(copy["fold"]), 2)
                    for recorded, actual in zip(sorted(copy["fold"]), sorted(fold)):
                        self.assertLessEqual(math.dist(recorded, actual), EPS)
                if code == "E03":
                    mark, = copy["marks"]
                    self.assertEqual(mark["role"], "fold")
                    check_path(src["marks"][0]["points"], mark["path"])

    def check_job(self, folder, result, size, series):
        self.assertEqual((result["model"], result["size"], result["templates"], result["quantity"]),
                         ("etek", size, 3, 4))
        self.assertEqual(Path(result["folder"]), folder)
        job = read(folder / "marker.json")
        self.assertEqual((job["model"], job["size"], job["lengthMm"], job["sets"]), ("etek", size, 680, 1))
        self.assertEqual((job["status"], job["photoSha256"]), ("paper_review", PHOTO_SHA))
        for key in ("deviceSent", "physicalFit", "productionApproved"):
            self.assertIs(job[key], False)
        for name in ("kalip.json", "kalip.dxf", "fotograf.json", "kayit.json"):
            self.assertEqual(digest(folder / name), job["sources"][name])
        study = read(folder / "fotograf.json")
        self.assertEqual(study["trace"]["inputSha256"], PHOTO_SHA)
        self.assertIs(study["trace"]["sector"], True)
        self.assertEqual(study["decision"]["row"], self.rows[size])
        self.assertEqual(study["decision"]["inputs"]["arcDeg"], 142)
        self.assertIs(study["decision"]["bodyFromImage"], False)
        pieces = self.geometry(read(folder / "kalip.json"), size)
        review = read(folder / "review.json")
        self.assertEqual(digest(folder / "review.tcad"), review["reviewSha256"])
        self.assertEqual(digest(folder / "pastal.pdf"), job["pdfSha256"])
        self.assertEqual(digest(folder / "telefon.pdf"), job["mobileSha256"])
        self.check_layouts(folder, job, pieces, {p["id"]: p for p in review["pieces"]})
        quality = job["quality"]
        checks = {row["id"]: row for row in quality["checks"]}
        self.assertEqual((len(quality["checks"]), len(checks)), (13, 13))
        self.assertEqual(Counter(r["status"] for r in checks.values()), Counter(quality["counts"]))
        self.assertNotIn("failed", [r["status"] for r in checks.values()])
        for name in ("body", "fold", "inventory", "labels", "export"):
            self.assertEqual(checks[name]["status"], "pass", checks[name]["message"])
        self.assertEqual(checks["closure"]["status"], "not_run")
        self.assertEqual(checks["fit"]["status"], "not_run")
        self.assertEqual(checks["plotter"]["status"], "blocked")
        self.assertEqual(checks["all-sizes"]["status"], "blocked" if series else "not_run")
        self.assertNotIn("Bu konstrüksiyon için parça eşleştirmesi yok", str(checks))
        self.assertNotIn("trouserAssembly", str(checks))
        self.assertNotIn("DartGrade", str(checks))
        if series:
            evidence = checks["all-sizes"]["evidence"]
            self.assertEqual((evidence["seriesSizes"], evidence["gradeStepCount"]), ([36, 38], 1))
            self.assertIs(evidence["allControlPointsVerified"], False)
        return pieces

    def test_one_size_and_failed_requests_never_reuse_the_result(self):
        out = self.root / "single"
        result = self.invoke(out, "36")
        before = {p.name: digest(p) for p in out.iterdir() if p.is_file()}
        self.invoke(out, "38", success=False)
        self.assertEqual(before, {p.name: digest(p) for p in out.iterdir() if p.is_file()})
        for selection, mm, series in (("36", 1080, False), ("37", 680, False), ("36,36", 680, True)):
            invalid = self.root / "invalid"
            self.invoke(invalid, selection, series=series, mm=mm, success=False)
            self.assertFalse(invalid.exists())
        self.check_job(out, result, 36, False)

    def test_each_body_row_drives_a_distinct_graded_sector(self):
        out = self.root / "series"
        response = self.invoke(out, "36,38", series=True)
        self.assertEqual(read(out / "series.json"), response)
        self.assertEqual(response["sizes"], [36, 38])
        items = {size: self.check_job(out / f"EUR-{size}", row, size, True)
                 for size, row in zip((36, 38), response["jobs"], strict=True)}
        evidence = response["sizeEvidence"]
        self.assertEqual((evidence["independentRows"], evidence["uniqueGeometry"]), (2, 2))
        self.assertNotIn("DartGrade", str(evidence))
        walk = evidence["gradeWalk"]
        self.assertIs(walk["allControlPointsVerified"], False)
        step, = walk["steps"]
        self.assertEqual((step["fromSize"], step["toSize"]), (36, 38))
        for field in ("hip", "waist"):
            delta = (self.rows[38][field+"Cm"] - self.rows[36][field+"Cm"]) * 10
            self.assertEqual(step[field+"BodyDeltaMm"], delta)
        self.assertIsNone(step["hipNetDeltaMm"])  # No measured, draped hip section.
        self.assertAlmostEqual(step["waistNetDeltaMm"], step["waistBodyDeltaMm"], delta=.01)
        self.assertCountEqual([p["id"] for p in step["parts"]], RECIPE.keys())
        for part in step["parts"]:
            code = part["id"]
            for edge, a, b in zip(part["edges"], items[36][code]["edges"], items[38][code]["edges"], strict=True):
                self.assertEqual(edge["id"], a["id"])
                self.assertAlmostEqual(edge["lengthDeltaMm"], length(b["points"]) - length(a["points"]), delta=EPS)


if __name__ == "__main__":
    unittest.main()
