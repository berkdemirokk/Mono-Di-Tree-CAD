"""Exact photograph -> EUR 36 paper study -> independently reopened CAD geometry."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = os.environ.get("SARTORIA_WORKSPACE")
EXPECTED = {
    # templates, physical copies, declared notches, finished length in mm
    "elbise": (14, 16, 90, 1100),
    "bluz": (7, 14, 22, 700),
    "ceket": (12, 21, 35, 620),
    "pantolon": (3, 5, 18, 1120),
}


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot(root):
    return {path.relative_to(root): sha(path) if path.is_file() else None
            for path in root.rglob("*")}


@unittest.skipUnless(WORKSPACE, "Set SARTORIA_WORKSPACE to the registered reference archive")
class ReferencePhotoTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="foto-referans ", dir=ROOT)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.output = self.root / "yeni çalışma"
        base = Path(WORKSPACE).resolve()
        self.catalog = base / "work/kalip-ustalik/foto-kaynak/baglar.json"
        self.table = base / "NEW_MODEL_BODY_STANDARD.json"
        self.body, = [row for row in read(self.table)["sizes"] if row["eur"] == 36]
        self.assertEqual(self.body, dict(eur=36, bustCm=84, waistCm=68, hipCm=92))
        self.assertEqual(read(self.catalog)["bodyReferenceCm"], self.body)

    def fixture(self, kinds):
        binding, = [item for item in read(self.catalog)["items"] if item["kinds"] == list(kinds)]
        original = Path(binding["path"])
        self.assertEqual(sha(original), binding["sha256"])
        self.assertTrue(binding["evidenceRecords"])
        for item in binding["evidenceRecords"]:
            self.assertEqual(sha(Path(item["path"])), item["sha256"], item["path"])
        # A copy with a new name must resolve by file content alone.
        photo = self.root / ("başka ad" + original.suffix)
        shutil.copyfile(original, photo)
        self.addCleanup(self.assert_source_preserved, original, binding["sha256"])
        return photo

    def assert_source_preserved(self, original, expected):
        self.assertEqual(sha(original), expected)

    def invoke(self, command, *args, success=True):
        result = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", "-m", "cli_anything.sartoria",
             "--json", command, *map(str, args)],
            cwd=ROOT / "agent-harness", capture_output=True, check=False, timeout=420)
        details = f"exit={result.returncode} stderr={result.stderr[:500]!r}"
        try:
            reply = json.loads(result.stdout)
        except ValueError:
            self.fail(f"Expected one JSON response: {result.stdout[:500]!r} {details}")
        self.assertIs(reply["ok"], success, f"{reply.get('error')} {details}")
        self.assertIs(reply["productionApproved"], False)
        if not success:
            self.assertNotEqual(result.returncode, 0)
            self.assertTrue(reply["error"])
            self.assertFalse(reply.get("data"), "Failure exposed an earlier review")
            return
        self.assertEqual(result.returncode, 0, details)
        return reply["data"]

    def review(self, photo, *, size=36, success=True):
        inputs = (photo, self.catalog, self.table)
        before = [sha(path) for path in inputs]
        files = snapshot(self.root) if not success else None
        try:
            return self.invoke("photo-review", photo, "--size", size, "--out", self.output,
                               success=success)
        finally:
            self.assertEqual([sha(path) for path in inputs], before)
            if not success:
                self.assertEqual(snapshot(self.root), files, "Partial output or overwritten study")

    def check_family(self, *kinds):
        photo = self.fixture(kinds)
        result = self.review(photo)
        self.assertEqual(Path(result["folder"]).resolve(), self.output)
        self.assertEqual(result["size"], 36)
        self.assertEqual(result["photoSha256"], sha(photo))
        for key in ("deviceSent", "productionApproved", "physicalFit"):
            self.assertIs(result[key], False)
        jobs = result["jobs"]
        self.assertCountEqual([job["model"] for job in jobs], kinds)
        self.assertEqual(len({Path(job["folder"]).resolve() for job in jobs}), len(kinds))
        for job in jobs:
            self.check_job(job)
        return photo

    def check_job(self, job):
        kind = job["model"]
        templates, copies, notches, length = EXPECTED[kind]
        self.assertEqual((job["templates"], job["quantity"]), (templates, copies))
        folder = Path(job["folder"])
        self.assertTrue(folder.is_absolute() and folder.is_dir())
        self.assertTrue(folder.resolve().is_relative_to(self.output))
        files = job["files"]
        pattern, drawing, tcad = (Path(files[key]) for key in ("pattern", "dxf", "tcad"))
        for path in (pattern, drawing, tcad):
            self.assertTrue(path.is_absolute() and path.is_file(), path)
            self.assertIn(folder.resolve(), path.resolve().parents)
        self.assertEqual(pattern.name, "kalip.json")
        self.assertEqual(drawing, pattern.with_name("kalip.dxf"))
        sheet = read(pattern)
        self.assertEqual((sheet["kind"], sheet["size"], sheet["units"]), (kind, 36, "mm"))
        self.assertEqual(sheet["body"], self.body)
        self.assertEqual(sheet["params"]["lengthMm"], length)
        for key in ("physicalFit", "productionApproved", "nativeVerified"):
            self.assertIs(sheet[key], False)

        # Match ordered CUT / NET paths against the actual DXF, then inspect the
        # actual TCAD with the desktop reader instead of trusting the job totals.
        before = snapshot(folder)
        matched = self.invoke("match", pattern, drawing)
        self.assertIs(matched["matched"], True)
        self.assertIs(matched["hashesMatched"], True)
        self.assertEqual(matched["declaredNotches"], notches)
        self.assertEqual(matched["pairs"], copies if kind == "elbise" else templates)
        self.assertEqual(matched["folds"], ["J03", "J09", "J11"] if kind == "ceket" else [])
        review = read(tcad.with_name("review.json"))
        self.assertEqual(review["status"], "review_only")
        self.assertIs(review["productionApproved"], False)
        self.assertEqual(review["sha256"], {"json": sha(pattern), "dxf": sha(drawing)})
        self.assertEqual(review["manifestSha256"], sha(pattern.with_name("kayit.json")))
        self.assertEqual(review["reviewSha256"], sha(tcad))
        actual = self.invoke("inspect", "--coordinates", tcad)["pieces"]
        self.assertEqual(snapshot(folder), before)
        by_id = {item["id"]: item for item in actual}
        self.assertEqual(len(by_id), len(actual))
        rows = review["pieces"]
        self.assertEqual(len(rows), templates)
        self.assertCountEqual([item["id"] for item in actual if item["closed"]],
                              [row["tcadId"] for row in rows])
        self.assertCountEqual([item["id"] for item in actual if not item["closed"]],
                              [uid for row in rows for uid in row["helperIds"]])
        identities = []
        for index, (source, row) in enumerate(zip(sheet["pieces"], rows, strict=True)):
            self.assertEqual((row["id"], row["method"], row["sourceIndex"]),
                             (source["id"], source["method"], index))
            self.assertEqual(row["marks"], source["marks"])
            self.assertEqual(row["notches"], source["notches"])
            self.assertEqual(row["foldEdges"], [e for e in source["edges"] if e.get("fold")])
            self.assertEqual(len(row["copies"]), source["quantity"])
            for number, copy in enumerate(row["copies"], 1):
                self.assertEqual(copy["number"], number)
                self.assertIs(copy["mirroredFromTemplate"], source["mirror"] and number == 2)
                identities.append(copy["id"])
            dx, dy = row["translationMm"]

            def placed(points):
                return [[x + dx, y + dy] for x, y in points]

            cut = by_id[row["tcadId"]]
            self.assertEqual(cut["quantity"], source["quantity"])
            self.assertEqual(cut["xy"], placed(source["cut"][:-1]))
            self.assertEqual(cut["grainXY"], placed(source["grain"]))
            self.assertIs(cut["grainNeedsReview"], True)
            self.assertEqual(by_id[row["helperIds"][0]]["xy"], placed(source["net"]))
            tips = [n.get("tip", n.get("tipMm")) for n in source["notches"]]
            self.assertEqual([cut["xy"][i] for i in cut["notchIndices"] or []], placed(tips))
        self.assertEqual(len(identities), copies)
        self.assertEqual(len(set(identities)), copies)

    def test_draped_dress_and_no_overwrite(self):
        photo = self.check_family("elbise")
        self.review(photo, success=False)

    def test_lace_blouse(self):
        self.check_family("bluz")

    def test_suit_requires_both_jacket_and_trousers(self):
        self.check_family("ceket", "pantolon")

    def test_unregistered_bytes_and_unbound_size_leave_no_output(self):
        photo = self.fixture(("bluz",))
        self.review(photo, size=38, success=False)
        # Preserve the image and extension, but change its exact file identity.
        with photo.open("ab") as stream:
            stream.write(b"unregistered-photo-review")
        self.review(photo, success=False)


if __name__ == "__main__":
    unittest.main()
