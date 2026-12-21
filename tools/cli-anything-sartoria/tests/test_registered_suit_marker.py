"""One registered ALDO1 photo, two independently selected, length-bound paper jobs."""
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


# Keep the existing independent HPGL reader, grain transform and ÖN glyph
# recognition usable from discovery and an isolated (-I) direct invocation.
spec = importlib.util.spec_from_file_location(
    "blouse_acceptance", Path(__file__).with_name("test_registered_blouse_marker.py"))
common = importlib.util.module_from_spec(spec)
spec.loader.exec_module(common)
read, digest, ROOT = common.read, common.digest, common.ROOT
PHOTO_SHA = "fc6104ebd27192993804a580e9b1fd1fb5b988bcbfa49d00fb169d4eb381880a"
BODY = dict(eur=36, bustCm=84, waistCm=68, hipCm=92)
# Reference study defaults, not dimensions inferred from the image.
LENGTH = {"ceket": 620, "pantolon": 1120}
VS = {
    "ceket": dict(J01=4, J02=8, J03=4, J04=9, J05=5, J06=3,
                  J07=2, J08=0, J09=0, J10=0, J11=0, J12=0),
    "pantolon": dict(T01=5, T02=5, T03=8),
}
FOLDS = {"J03", "J09", "J11"}
SLEEVES = {"J05", "J06", "J07"}
INVENTORY = {"ceket": (12, 21, 35, 66), "pantolon": (3, 5, 18, 28)}
MATERIALS = {"ceket": {"Ana dokuma": 14, "Desenli dantel": 2, "İnce dokuma tela": 5},
             "pantolon": {"ana kumaş": 5}}


def source_photo():
    override = os.environ.get("SARTORIA_TEST_SUIT_PHOTO")
    if override:
        return Path(override).resolve()
    workspace = os.environ.get("SARTORIA_WORKSPACE")
    config = ROOT / "runtime/workspace.txt"
    if not workspace and config.is_file():
        workspace = config.read_text(encoding="utf-8-sig").strip()
    if not workspace:
        raise unittest.SkipTest("Set SARTORIA_WORKSPACE or SARTORIA_TEST_SUIT_PHOTO")
    records = read(Path(workspace) / "work/kalip-ustalik/foto-kaynak/baglar.json")["items"]
    entry, = [item for item in records if item["kinds"] == ["ceket", "pantolon"]]
    if entry["sha256"] != PHOTO_SHA or not entry["evidenceRecords"]:
        raise AssertionError("Expected the registered ALDO1 two-component photograph")
    for item in entry["evidenceRecords"]:
        if digest(Path(item["path"])) != item["sha256"]:
            raise AssertionError("Source changed: " + Path(item["path"]).name)
    return Path(entry["path"]).resolve()


def snapshot(root):
    return {p.relative_to(root): digest(p) if p.is_file() else None for p in root.rglob("*")}


def material(code):
    if code.startswith("T"):
        return "ana kumaş"
    if code == "J06":
        return "Desenli dantel"
    return "İnce dokuma tela" if code in {"J10", "J11", "J12"} else "Ana dokuma"


class RegisteredSuitTests(unittest.TestCase):
    def setUp(self):
        original = source_photo()
        self.assertEqual(digest(original), PHOTO_SHA)
        temp = tempfile.TemporaryDirectory(prefix="iki bileşen ", dir=ROOT)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.photo = self.root / ("tek fotoğraf" + original.suffix)
        shutil.copyfile(original, self.photo)
        self.addCleanup(lambda: self.assertEqual(digest(original), PHOTO_SHA))
        self.addCleanup(lambda: self.assertEqual(digest(self.photo), PHOTO_SHA))

    def cli(self, *args, success=True):
        proc = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", "-m", "cli_anything.sartoria", "--json", *map(str, args)],
            cwd=ROOT / "agent-harness", capture_output=True, check=False, timeout=420)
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

    def marker(self, kind, length, folder, *, size=36, success=True):
        selection = [] if kind is None else ["--component", kind]
        return self.cli("photo-marker", self.photo, *selection, "--size", size, "--length-mm", length,
                        "--width-mm", 1500, "--sets", 1, "--out", folder, success=success)

    def test_exact_photo_requires_explicit_component_and_matching_length(self):
        # Both correct lengths would also be legal in the generic skirt/trouser path.
        # Neither the filename nor the length can disambiguate this photograph.
        for kind, length, size in [(None, 620, 36), (None, 1120, 36), ("elbise", 620, 36),
                                   ("ceket", 1120, 36), ("pantolon", 620, 36),
                                   ("ceket", 630, 36), ("pantolon", 1100, 36),
                                   ("ceket", 620, 38), ("pantolon", 1120, 38)]:
            with self.subTest(component=kind, length=length, size=size):
                before = snapshot(self.root)
                self.marker(kind, length, self.root / "geçersiz", size=size, success=False)
                self.assertEqual(snapshot(self.root), before)

    def test_independent_jobs_from_the_same_photograph(self):
        jobs = {}
        for kind in ("ceket", "pantolon"):
            folder = self.root / kind
            data = self.marker(kind, LENGTH[kind], folder)
            jobs[kind] = self.check_job(kind, folder, data)
            if kind == "ceket":
                jacket = snapshot(folder)
        self.assertEqual(snapshot(self.root / "ceket"), jacket)
        for key in ("pdfSha256", "mobileSha256", "reviewMetadataSha256", "previewSha256"):
            self.assertNotEqual(jobs["ceket"][key], jobs["pantolon"][key], key)
        for key in ("kalip.dxf", "kalip.json", "kayit.json", "fotograf.json"):
            self.assertNotEqual(jobs["ceket"]["sources"][key], jobs["pantolon"]["sources"][key], key)
        # A different valid selection cannot overwrite an existing component's result.
        before = snapshot(self.root)
        self.marker("pantolon", 1120, self.root / "ceket", success=False)
        self.assertEqual(snapshot(self.root), before)

    def check_job(self, kind, folder, data):
        templates, copies, notches, physical_vs = INVENTORY[kind]
        self.assertEqual(Path(data["folder"]).resolve(), folder)
        files = {k: Path(v).resolve() for k, v in data["files"].items()}
        for key, name in dict(report="marker.json", tcad="review.tcad", dxf="kalip.dxf", pdf="pastal.pdf",
                              mobile="telefon.pdf", preview="pastal.png", plt="pastal-01.plt").items():
            self.assertEqual(files[key], folder / name)
            self.assertGreater(files[key].stat().st_size, 0)
        job = read(files["report"])
        for result in (job, data):
            self.assertEqual((result["model"], result["size"], result["lengthMm"], result["widthMm"],
                              result["sets"], result["templates"], result["quantity"]),
                             (kind, 36, LENGTH[kind], 1500, 1, templates, copies))
            self.assertEqual(result["photoSha256"], PHOTO_SHA)
            self.assertIs(result["productionApproved"], False)
            self.assertIs(result["deviceSent"], False)
        self.assertEqual((job["schema"], job["status"], job["inputMode"], job["component"]),
                         (1, "paper_review", "saved", kind))
        self.assertIs(job["physicalFit"], False)
        for key, stamp in [("pdf", "pdfSha256"), ("mobile", "mobileSha256"), ("preview", "previewSha256")]:
            self.assertEqual(digest(files[key]), job[stamp])
            self.assertTrue(files[key].read_bytes().startswith(b"\x89PNG" if key == "preview" else b"%PDF-"))
        for name in ("kalip.json", "kalip.dxf", "kayit.json", "fotograf.json"):
            self.assertEqual(digest(folder / name), job["sources"][name])
        record = read(folder / "fotograf.json")
        self.assertEqual((record["component"], record["match"], record["photoSha256"]),
                         (kind, "exact_sha256", PHOTO_SHA))
        self.assertEqual(record["decision"]["kind"], kind)
        self.assertEqual(record["decision"]["inputs"]["lengthMm"], LENGTH[kind])
        sheet = read(folder / "kalip.json")
        self.assertEqual((sheet["kind"], sheet["body"], sheet["params"]["lengthMm"]), (kind, BODY, LENGTH[kind]))
        if kind == "ceket":
            self.assertEqual(sheet["params"]["sleeveLengthMm"], 620)
        else:
            self.assertEqual((sheet["params"]["calfFlatMm"], sheet["params"]["hemFlatMm"]), (240, 340))
        self.assertCountEqual([p["id"] for p in sheet["pieces"]], VS[kind].keys())
        sources = {p["id"]: p for p in sheet["pieces"]}
        for code, src in sources.items():
            method = "kat" if code in FOLDS else "tam" if code == "T03" else "çift"
            self.assertEqual((src["method"], src["quantity"], src["material"], len(src["notches"])),
                             (method, 2 if method == "çift" else 1, material(code), VS[kind][code]))
            self.assertIs(src["mirror"], method == "çift")
        self.assertEqual(sum(len(p["notches"]) for p in sources.values()), notches)
        ids = self.check_cad(folder, files, sources, job)
        seen = []
        self.assertEqual([Path(p).resolve() for p in data["plotFiles"]], [folder / p["plt"] for p in job["layouts"]])
        for i, page in enumerate(job["layouts"], 1):
            self.assertEqual(page["plt"], f"pastal-{i:02}.plt")
            self.assertEqual(digest(folder / f"pafta-{i:02}.png"), page["previewSha256"])
            self.check_page(folder, page, sources, seen, ids)
        self.assertCountEqual([(p["code"], p["copy"]) for p in seen],
                              [(k, n) for k, p in sources.items() for n in range(1, p["quantity"]+1)])
        self.assertEqual(len({p["copyId"] for p in seen}), copies)
        self.assertEqual(Counter(p["material"] for p in seen), MATERIALS[kind])
        self.assertEqual(sum(p["notches"] for p in seen), physical_vs)
        audit = job["quality"]
        self.assertIs(audit["productionApproved"], False)
        self.assertEqual(tuple(r["id"] for r in audit["checks"]), common.CHECKS)
        states = {r["id"]: r["status"] for r in audit["checks"]}
        self.assertTrue(all(r["name"] and r["message"] for r in audit["checks"]))
        self.assertLessEqual(set(states.values()), {"pass", "blocked", "not_run"})
        self.assertEqual(set(audit["counts"]), {"pass", "failed", "blocked", "not_run"})
        self.assertEqual(Counter(states.values()), Counter(audit["counts"]))
        for key in ("body", "inventory", "export"):
            self.assertEqual(states[key], "pass", key)
        for key in ("design", "all-sizes", "plotter", "fit"):
            self.assertIn(states[key], ("blocked", "not_run"), key)
        return job

    def check_cad(self, folder, files, sources, job):
        before = snapshot(folder)
        matched = self.cli("match", folder / "kalip.json", files["dxf"])
        self.assertIs(matched["matched"], True)
        self.assertIs(matched["hashesMatched"], True)
        self.assertEqual(matched["declaredNotches"], INVENTORY[job["model"]][2])
        self.assertEqual(matched["pairs"], len(sources))
        self.assertCountEqual(matched["folds"], FOLDS.intersection(sources))
        review = read(folder / "review.json")
        self.assertEqual(digest(folder / "review.json"), job["reviewMetadataSha256"])
        self.assertEqual(review["reviewSha256"], digest(files["tcad"]))
        actual = self.cli("inspect", "--coordinates", files["tcad"])["pieces"]
        self.assertEqual(snapshot(folder), before)
        by_id = {p["id"]: p for p in actual}
        self.assertEqual(len(by_id), len(actual))
        self.assertCountEqual([p["id"] for p in actual if p["closed"]], [r["tcadId"] for r in review["pieces"]])
        self.assertCountEqual([p["id"] for p in actual if not p["closed"]],
                              [uid for r in review["pieces"] for uid in r["helperIds"]])
        self.assertCountEqual([row["id"] for row in review["pieces"]], sources.keys())
        for row in review["pieces"]:
            src = sources[row["id"]]
            self.assertEqual((row["marks"], row["notches"]), (src["marks"], src["notches"]))
            dx, dy = row["translationMm"]
            cut = by_id[row["tcadId"]]
            self.assertEqual(cut["quantity"], src["quantity"])
            self.assertEqual(cut["xy"], [[x+dx, y+dy] for x,y in src["cut"][:-1]])
            self.assertEqual(by_id[row["helperIds"][0]]["xy"], [[x+dx, y+dy] for x,y in src["net"]])
            self.assertEqual([cut["xy"][i] for i in cut["notchIndices"] or []],
                             [[n["tip"][0]+dx, n["tip"][1]+dy] for n in src["notches"]])
        return {row["id"]: row["tcadId"] for row in review["pieces"]}

    def check_page(self, folder, page, sources, seen, ids):
        self.assertEqual((page["widthMm"], page["plotUnitsPerMm"]), (1500, 40))
        plot = folder / page["plt"]
        self.assertEqual(digest(plot), page["pltSha256"])
        lines = common.RegisteredBlouseTests.paths(self, plot, page)
        paths = Counter(lines)
        height = page["lengthMm"]

        def units(points):
            return tuple((round(40*x), round(40*(height-y))) for x,y in points)

        self.assertTrue(page["pieces"])
        for piece in page["pieces"]:
            seen.append(piece)
            code = piece["code"]
            src = sources[code]
            self.assertEqual((piece["set"], piece["sourceId"], piece["method"], piece["notches"]),
                             (1, ids[code], src["method"], len(src["notches"])))
            self.assertEqual((piece["material"], page["material"]), (material(code),)*2)
            self.assertIs(piece["mirror"], src["mirror"] and piece["copy"] == 2)
            self.assertIs(page["fold"], code in FOLDS)
            if code in FOLDS:
                self.assertEqual(len(page["pieces"]), 1)
                edge, = [e for e in src["edges"] if e.get("fold")]
                self.assertEqual(edge["sa"], 0)
                lo, hi = sorted(y for x,y in piece["fold"] if abs(x-12) < 1e-6)
                self.assertGreaterEqual(hi-lo+1e-6, math.dist(edge["points"][0], edge["points"][-1]))
                span = [y for x,y in piece["cut"] if abs(x-12) < 1e-6]
                self.assertAlmostEqual(lo, min(span), delta=1e-6)
                self.assertAlmostEqual(hi, max(span), delta=1e-6)
            else:
                self.assertEqual(piece["fold"], [])
            (x,y),(u,v) = piece["grain"]
            self.assertAlmostEqual(x, u, delta=1e-6)
            self.assertAlmostEqual(v-y, math.dist(*src["grain"]), delta=1e-6)
            for point, actual in zip(src["cut"], piece["cut"], strict=True):
                self.assertLessEqual(abs(common.transfer(piece, src, point)-complex(*actual)), 1e-6)
            for line in (piece["cut"], piece["grain"]):
                self.assertEqual(paths[units(line)], 1)
            text = [m for m in src["marks"] if m.get("text")]
            self.assertEqual([m["text"] for m in text], ["ÖN"] if code in SLEEVES else [])
            if text:
                anchor = common.transfer(piece, src, text[0]["points"][0])
                common.RegisteredBlouseTests.check_front_text(self, lines, piece, anchor, height)
            source_marks = [m for m in src["marks"] if not m.get("text")]
            job_marks = [m for m in piece["marks"] if not m.get("text")]
            if code in ("T01", "T02"):
                self.assertEqual((src["zip"]["copy"], src["zip"]["sewnStationFromWaistMm"]), ("giyenin solu", 200))
                self.assertEqual(sum(m["role"] == "left-copy-zip-stop" for m in source_marks), 1)
            for original, placed in zip(source_marks, job_marks, strict=True):
                self.assertEqual(original["role"], placed["role"])
                for point, target in zip(original["points"], placed["path"], strict=True):
                    self.assertLessEqual(abs(common.transfer(piece, src, point)-complex(*target)), 1e-6)
                line = units(placed["path"])
                if placed["role"] == "left-copy-zip-stop":
                    # No confirmed face. Preserve the location for review without
                    # printing a left-only zipper operation on both cut copies.
                    self.assertEqual(placed["copyScope"], "wearer-left-only")
                    self.assertIs(placed["plot"], False)
                    self.assertEqual(paths[line] + paths[line[::-1]], 0)
                elif original.get("plot", True):
                    self.assertGreater(paths[line] + paths[line[::-1]], 0)


if __name__ == "__main__":
    unittest.main()
