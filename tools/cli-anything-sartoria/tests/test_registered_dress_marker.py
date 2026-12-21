"""End-to-end paper review for the registered one-shoulder EUR 36 dress.

Only file outputs are inspected. A face is a cutting instruction, never a
physical observation. All source and output coordinates below are in mm.
"""
from collections import Counter
import importlib.util
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


# Reuse the independent HPGL reader and two-point grain transform, including
# under python -I. Importing the module does not add its TestCase to this suite.
spec = importlib.util.spec_from_file_location(
    "blouse_acceptance", Path(__file__).with_name("test_registered_blouse_marker.py"))
common = importlib.util.module_from_spec(spec)
spec.loader.exec_module(common)
read, digest, ROOT = common.read, common.digest, common.ROOT
PHOTO_SHA = "08b9af54d835f332fbafd1232eb1edb8d2f5259bb901b67b1519f3869ba6b1a5"
# elbise.py check_cut, elbise_dosya.py prepare/label_check and ALD1 R02 sewing notes.
NOTCHES = dict(P01=17, P02=3, P03=8, P04=11, P05=6, P06=3, P07=3,
               L01=11, L02=3, L03=8, L04=5, L05=6, L06=3, L07=3)
PAIRS = {"P06", "L06"}
MATERIAL = {"P": "Ana kumaş", "L": "Astar"}
FACE = {"P": "up", "L": "down"}
FOLDS = {"P01": ("U", [25, 25, 30]), "P04": ("S", [20, 20, 25])}


def registered_photo():
    override = os.environ.get("SARTORIA_TEST_DRESS_PHOTO")
    if override:
        return Path(override).resolve()
    workspace = os.environ.get("SARTORIA_WORKSPACE")
    config = ROOT / "runtime/workspace.txt"
    if not workspace and config.is_file():
        workspace = config.read_text(encoding="utf-8-sig").strip()
    if not workspace:
        raise unittest.SkipTest("Set SARTORIA_WORKSPACE or SARTORIA_TEST_DRESS_PHOTO")
    catalog = read(Path(workspace) / "work/kalip-ustalik/foto-kaynak/baglar.json")
    entry, = [r for r in catalog["items"] if r["kinds"] == ["elbise"]]
    if entry["sha256"] != PHOTO_SHA or not entry["evidenceRecords"]:
        raise AssertionError("The ALD1 R02 reference is missing")
    for item in entry["evidenceRecords"]:
        if digest(Path(item["path"])) != item["sha256"]:
            raise AssertionError("Dress source changed: " + Path(item["path"]).name)
    return Path(entry["path"]).resolve()


def controls(src):
    return {p["key"]: p["p"] for p in src["controls"]}


def snapshot(folder):
    return {p.relative_to(folder): digest(p) if p.is_file() else None for p in folder.rglob("*")}


class RegisteredDressTests(unittest.TestCase):
    def setUp(self):
        original = registered_photo()
        self.assertEqual(digest(original), PHOTO_SHA)
        temp = tempfile.TemporaryDirectory(prefix="tek omuz ", dir=ROOT)
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name).resolve()
        self.photo = self.directory / ("yeniden adlandırıldı" + original.suffix)
        shutil.copyfile(original, self.photo)
        self.out = self.directory / "pastal"
        self.addCleanup(lambda: self.assertEqual(digest(original), PHOTO_SHA))
        self.addCleanup(lambda: self.assertEqual(digest(self.photo), PHOTO_SHA))

    def cli(self, *args, success=True):
        proc = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", "-m", "cli_anything.sartoria", "--json", *map(str, args)],
            cwd=ROOT / "agent-harness", capture_output=True, timeout=420, check=False)
        reply = json.loads(proc.stdout)
        self.assertIs(reply["productionApproved"], False)
        self.assertIs(reply["ok"], success, (proc.returncode, proc.stdout[:500], proc.stderr[:500]))
        if not success:
            self.assertNotEqual(proc.returncode, 0)
            self.assertTrue(reply["error"])
            self.assertFalse(reply.get("data"))
            return
        self.assertEqual(proc.returncode, 0, proc.stderr[:500])
        return reply["data"]

    def marker(self, size=36, length=1100, success=True):
        return self.cli("photo-marker", self.photo, "--size", size, "--length-mm", length,
                        "--width-mm", 1500, "--sets", 1, "--out", self.out, success=success)

    def test_wrong_size_or_length_cannot_fall_back_to_lower_garments(self):
        for size, length in [(38, 1100), (36, 1080)]:
            with self.subTest(size=size, length=length):
                before = snapshot(self.directory)
                self.marker(size, length, success=False)
                self.assertEqual(snapshot(self.directory), before)

    def test_registered_one_shoulder_dress_paper_job(self):
        result = self.marker()
        self.assertEqual(Path(result["folder"]).resolve(), self.out)
        files = {k: Path(v).resolve() for k, v in result["files"].items()}
        for key, name in dict(report="marker.json", tcad="review.tcad", dxf="kalip.dxf", pdf="pastal.pdf",
                              mobile="telefon.pdf", preview="pastal.png", plt="pastal-01.plt").items():
            self.assertEqual(files[key], self.out / name)
            self.assertGreater(files[key].stat().st_size, 0)
        job = read(files["report"])
        for data in (result, job):
            self.assertEqual((data["model"], data["size"], data["lengthMm"], data["widthMm"], data["sets"]),
                             ("elbise", 36, 1100, 1500, 1))
            self.assertEqual((data["templates"], data["quantity"], data["photoSha256"]), (14, 16, PHOTO_SHA))
            self.assertIs(data["productionApproved"], False)
            self.assertIs(data["deviceSent"], False)
        self.assertEqual((job["schema"], job["status"], job["inputMode"]), (1, "paper_review", "saved"))
        self.assertIs(job["physicalFit"], False)
        self.assertIs(job["physicalFaceVerified"], False)
        for key, stamp in [("pdf", "pdfSha256"), ("mobile", "mobileSha256"), ("preview", "previewSha256")]:
            self.assertEqual(digest(files[key]), job[stamp])
            self.assertTrue(files[key].read_bytes().startswith(b"\x89PNG" if key == "preview" else b"%PDF-"))
        pattern = self.out / "kalip.json"
        for path in (pattern, files["dxf"]):
            self.assertEqual(digest(path), job["sources"][path.name])
        sheet = read(pattern)
        self.assertEqual(sheet["body"], dict(eur=36, bustCm=84, waistCm=68, hipCm=92))
        self.assertEqual(sheet["params"], dict(lengthMm=1100, slitMm=250, upperMm=80, skirtMm=65, flounceMm=160))
        for key in ("productionApproved", "nativeVerified", "physicalFit"):
            self.assertIs(sheet[key], False)
        self.assertCountEqual([p["id"] for p in sheet["pieces"]], NOTCHES.keys())
        sources = {p["id"]: p for p in sheet["pieces"]}
        self.check_source(sources)
        self.check_cad(sources, files, job)
        self.check_layouts(sources, job, result)
        quality = job["quality"]
        self.assertIs(quality["productionApproved"], False)
        self.assertEqual(tuple(row["id"] for row in quality["checks"]), common.CHECKS)
        states = {r["id"]: r["status"] for r in quality["checks"]}
        self.assertTrue(all(r["name"] and r["message"] for r in quality["checks"]))
        self.assertLessEqual(set(states.values()), {"pass", "blocked", "not_run"})
        self.assertEqual(set(quality["counts"]), {"pass", "failed", "blocked", "not_run"})
        self.assertEqual(Counter(states.values()), Counter(quality["counts"]))
        for key in ("body", "inventory", "export"):
            self.assertEqual(states[key], "pass", key)
        for key in ("design", "all-sizes", "plotter", "fit"):
            self.assertIn(states[key], ("blocked", "not_run"), key)
        before = snapshot(self.directory)
        self.marker(success=False)
        self.assertEqual(snapshot(self.directory), before)

    def check_source(self, sources):
        for code, src in sources.items():
            self.assertIs(src["mirror"], code in PAIRS)
            self.assertEqual(src["quantity"], 2 if code in PAIRS else 1)
            self.assertEqual(src["material"], MATERIAL[code[0]])
            self.assertEqual(len(src["notches"]), NOTCHES[code])
            self.assertEqual(len({n["id"] for n in src["notches"]}), NOTCHES[code])
            self.assertEqual(src["cut"][0], src["cut"][-1])
            ring = src["cut"][:-1]
            for notch in src["notches"]:
                a, b = notch["mouthMm"]
                tip = notch["tipMm"]
                i = ring.index(tip)
                self.assertCountEqual([ring[i-1], ring[(i+1) % len(ring)]], [a, b], (code, notch["id"]))
                midpoint = [(x+y)/2 for x, y in zip(a, b)]
                self.assertAlmostEqual(math.dist(midpoint, tip), 4, delta=1e-5)
                self.assertIs(notch["pointsInward"], True)
            if code in PAIRS:
                pts = controls(src)
                self.assertGreater(pts["HIP"][0], pts["CB_HIP"][0])
                self.assertGreater(pts["SH"][0], pts["CB_H"][0])
            self.check_folds(src)
        self.assertEqual(sum(len(p["notches"]) for p in sources.values()), 90)
        for layer in "PL":
            front, right, left, main, panel = (controls(sources[f"{layer}0{i}"]) for i in range(1, 6))
            self.assertLess(front["RS"][0], front["HPS"][0])
            self.assertLess(front["HPS"][0], front["LU"][0])
            self.assertIn("HPS", right)
            self.assertNotIn("HPS", left)
            self.assertLess(left["SW"][0], 0)
            self.assertGreater(right["SW"][0], 0)
            self.assertAlmostEqual(math.dist(main["SLIT"], main["LH"]), 250, delta=1e-5)
            self.assertAlmostEqual(math.dist(panel["SLIT"], panel["INNER_H"]), 250, delta=1e-5)
            self.assertEqual(panel["SLIT"][0], 110)
            self.assertIn("LEFT_SIDE", controls(sources[layer+"07"]))

    def check_folds(self, src):
        code = src["id"]
        marks = {m["id"]: m for m in src["marks"]}
        self.assertEqual(len(marks), len(src["marks"]))
        bastes = {m["id"] for m in src["marks"] if m["role"] == "baste"}
        prefix = {"L01": "F", "L04": "S"}.get(code)
        self.assertEqual(bastes, {f"{prefix}{i}_Q" for i in (1, 2, 3)} if prefix else set())
        for name in bastes:
            triangle = marks[name]["points"]
            self.assertEqual(len(triangle), 4)
            self.assertEqual(triangle[0], triangle[-1])
            self.assertNotIn(name, {n["id"] for n in src["notches"]})
        if code not in FOLDS:
            self.assertEqual(src["folds"], [])
            self.assertFalse(any(m["role"].startswith("fold_") for m in src["marks"]))
            return
        prefix, openings = FOLDS[code]
        pts = controls(src)
        self.assertEqual([r["id"] for r in src["folds"]], [prefix+str(i) for i in (1, 2, 3)])
        for fold, mm in zip(src["folds"], openings, strict=True):
            k = fold["id"]
            pivot = pts[fold["pivotKey"]]
            a, b = pts[k+"_A"], pts[k+"_B"]
            self.assertAlmostEqual(math.dist(a, b), mm, delta=1e-6)
            self.assertEqual(marks[k+"_legA"]["points"], [pivot, a])
            self.assertEqual(marks[k+"_legB"]["points"], [pivot, b])
            start, end = marks[k+"_fold"]["points"]
            self.assertEqual(marks[k+"_arrowhead"]["points"][1], end)
            direction = (complex(*end) - complex(*start)) / (complex(*b) - complex(*a))
            self.assertGreater(direction.real, 0)
            self.assertAlmostEqual(direction.imag, 0, delta=1e-6)
            self.assertGreater(a[0], pivot[0])

    def check_cad(self, sources, files, job):
        before = snapshot(self.out)
        paired = self.cli("match", self.out / "kalip.json", files["dxf"])
        self.assertIs(paired["matched"], True)
        self.assertIs(paired["hashesMatched"], True)
        self.assertEqual((paired["pairs"], paired["declaredNotches"]), (16, 90))
        review_path = self.out / "review.json"
        review = read(review_path)
        self.assertEqual(digest(review_path), job["reviewMetadataSha256"])
        self.assertEqual(digest(files["tcad"]), review["reviewSha256"])
        actual = self.cli("inspect", "--coordinates", files["tcad"])["pieces"]
        self.assertEqual(snapshot(self.out), before)
        by_id = {p["id"]: p for p in actual}
        self.assertEqual(len(by_id), len(actual))
        self.assertCountEqual([p["id"] for p in actual if p["closed"]], [p["tcadId"] for p in review["pieces"]])
        self.assertCountEqual([p["id"] for p in actual if not p["closed"]],
                              [uid for p in review["pieces"] for uid in p["helperIds"]])
        self.assertCountEqual([row["id"] for row in review["pieces"]], sources.keys())
        for row in review["pieces"]:
            src = sources[row["id"]]
            self.assertEqual(row["marks"], src["marks"])
            self.assertEqual(row["notches"], src["notches"])
            dx, dy = row["translationMm"]
            cut = by_id[row["tcadId"]]
            self.assertEqual(cut["xy"], [[x+dx, y+dy] for x,y in src["cut"][:-1]])
            self.assertEqual(by_id[row["helperIds"][0]]["xy"], [[x+dx, y+dy] for x,y in src["net"]])
            self.assertEqual([cut["xy"][i] for i in cut["notchIndices"]],
                             [[n["tipMm"][0]+dx, n["tipMm"][1]+dy] for n in src["notches"]])

    def check_layouts(self, sources, job, result):
        ids = {row["id"]: row["tcadId"] for row in read(self.out / "review.json")["pieces"]}
        pages = job["layouts"]
        self.assertEqual({p["material"] for p in pages}, set(MATERIAL.values()))
        self.assertEqual([Path(p).resolve() for p in result["plotFiles"]], [self.out / p["plt"] for p in pages])
        seen, unique = [], set()
        for i, page in enumerate(pages, 1):
            self.assertIs(page["fold"], False)
            self.assertEqual((page["widthMm"], page["plotUnitsPerMm"]), (1500, 40))
            self.assertEqual(page["plt"], f"pastal-{i:02}.plt")
            plot = self.out / page["plt"]
            self.assertEqual(digest(plot), page["pltSha256"])
            self.assertEqual(digest(self.out / f"pafta-{i:02}.png"), page["previewSha256"])
            paths = Counter(common.RegisteredBlouseTests.paths(self, plot, page))
            height = page["lengthMm"]
            for piece in page["pieces"]:
                code, copy = piece["code"], piece["copy"]
                src = sources[code]
                seen.append((code, copy))
                unique.add(piece["copyId"])
                self.assertEqual(piece["set"], 1)
                self.assertEqual(piece["sourceId"], ids[code])
                self.assertEqual(piece["notches"], NOTCHES[code])
                self.assertEqual((piece["material"], page["material"]), (src["material"],)*2)
                self.assertEqual((piece["face"], page["face"]), (FACE[code[0]],)*2)
                self.assertIs(piece["mirror"], code in PAIRS and copy == 2)
                if code in PAIRS:
                    self.assertEqual(piece["cutLabel"], code + ("-R" if copy == 1 else "-L"))
                    self.assertEqual(piece["wearerSide"], "right" if copy == 1 else "left")
                self.assertEqual(piece["fold"], [])
                (x,y),(u,v) = piece["grain"]
                self.assertAlmostEqual(x, u, delta=1e-6)
                self.assertAlmostEqual(v-y, math.dist(*src["grain"]), delta=1e-6)
                for point, actual in zip(src["cut"], piece["cut"], strict=True):
                    self.assertLessEqual(abs(common.transfer(piece, src, point)-complex(*actual)), 1e-6)
                for mark, source in zip(piece["marks"], src["marks"], strict=True):
                    self.assertEqual(mark["role"], source["role"])
                    self.assertIs(mark.get("plot", True), True)
                    for point, actual in zip(source["points"], mark["path"], strict=True):
                        self.assertLessEqual(abs(common.transfer(piece, src, point)-complex(*actual)), 1e-6)
                # Consume all paths, including six sewn-on basting triangles. They are
                # deliberately closed, but never additional CUT copies or V notches.
                for line in [piece["cut"], piece["grain"]] + [m["path"] for m in piece["marks"]]:
                    encoded = tuple((round(40*x), round(40*(height-y))) for x,y in line)
                    self.assertGreater(paths[encoded], 0, (code, copy, len(line)))
                    paths[encoded] -= 1
        self.assertCountEqual(seen, [(code, i) for code in NOTCHES for i in range(1, sources[code]["quantity"]+1)])
        self.assertEqual(len(unique), 16)
        self.assertEqual(sum(NOTCHES[code] for code, _ in seen), 96)


if __name__ == "__main__":
    unittest.main()
