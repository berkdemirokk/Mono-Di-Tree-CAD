"""Public CLI acceptance for one registered trouser photo and two independent EUR sizes."""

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


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot(folder):
    return {path.relative_to(folder): digest(path) if path.is_file() else None
            for path in folder.rglob("*")}


def area(points):
    """Area in mm² is independent of translation, vertex order and mirror placement."""
    return abs(math.fsum(x * v - y * u for (x, y), (u, v)
                         in zip(points, points[1:] + points[:1]))) / 2


@unittest.skipUnless(PHOTO and WORKSPACE, "Set SARTORIA_TEST_PHOTO and SARTORIA_WORKSPACE")
class PhotoSeriesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="beden serisi ", dir=ROOT)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.out = self.root / "yeni seri"
        self.photo = Path(PHOTO).resolve()
        self.table = Path(WORKSPACE).resolve() / "NEW_MODEL_BODY_STANDARD.json"
        self.assertTrue(self.photo.is_file(), self.photo)
        standard = json.loads(self.table.read_bytes())
        self.assertEqual(standard["id"], "user-eur-body-20261112")
        self.rows = {row["eur"]: row for row in standard["sizes"]}

    def invoke(self, sizes, *, success):
        command = [sys.executable, "-B", "-X", "utf8", "-m", "cli_anything.sartoria",
                   "--json", "photo-series", str(self.photo), "--sizes", sizes,
                   "--length-mm", "1080", "--width-mm", "1500", "--sets", "1",
                   "--out", str(self.out)]
        before = (digest(self.photo), digest(self.table))
        try:
            result = subprocess.run(command, cwd=ROOT / "agent-harness", capture_output=True,
                                    timeout=480, check=False)
        finally:
            self.assertEqual((digest(self.photo), digest(self.table)), before)
        detail = f"exit={result.returncode} stderr={result.stderr[:500]!r}"
        try:
            reply = json.loads(result.stdout)
        except ValueError:
            self.fail(f"Expected one JSON response, got {result.stdout[:500]!r}, {detail}")
        self.assertIs(reply["ok"], success, f"{reply.get('error')} {detail}")
        self.assertIs(reply["productionApproved"], False)
        if not success:
            self.assertNotEqual(result.returncode, 0, detail)
            self.assertTrue(reply["error"])
            self.assertFalse(reply.get("data"), "Failed request advertised an earlier series")
            return reply["error"]
        self.assertEqual(result.returncode, 0, detail)
        self.assertEqual(reply["command"], "photo-series")
        return reply["data"]

    def check_job(self, job, size):
        folder = self.out / f"EUR-{size}"
        self.assertEqual(Path(job["folder"]).resolve(), folder)
        marker = json.loads((folder / "marker.json").read_bytes())
        pattern = json.loads((folder / "kalip.json").read_bytes())
        for source in (job, marker):
            for key, value in dict(size=size, lengthMm=1080, widthMm=1500, sets=1,
                                   templates=3, quantity=5).items():
                self.assertEqual(source[key], value, f"EUR {size} {key}")
            self.assertIs(source["productionApproved"], False)
            self.assertIs(source["deviceSent"], False)
        self.assertEqual(marker["status"], "paper_review")
        self.assertIs(marker["physicalFit"], False)
        self.assertEqual(marker["photoSha256"], digest(self.photo))
        self.assertEqual(pattern["body"], self.rows[size])
        self.assertEqual(pattern["size"], size)
        self.assertEqual(pattern["units"], "mm")
        self.assertEqual(pattern["params"]["lengthMm"], 1080)
        self.assertIs(pattern["productionApproved"], False)
        for name in ("kalip.json", "kalip.dxf", "kayit.json", "fotograf.json"):
            self.assertEqual(marker["sources"][name], digest(folder / name))

        # Every advertised path must still work after the outer directory is published.
        files = job["files"]
        for key, suffix in dict(pdf=".pdf", plt=".plt", dxf=".dxf", tcad=".tcad",
                                preview=".png", report=".json").items():
            path = Path(files[key]).resolve()
            self.assertEqual(path.parent, folder)
            self.assertEqual(path.suffix.lower(), suffix)
            self.assertGreater(path.stat().st_size, 0)
        self.assertEqual(Path(files["report"]).resolve(), folder / "marker.json")
        self.assertEqual(digest(Path(files["pdf"])), marker["pdfSha256"])
        self.assertEqual(len(marker["layouts"]), 2)
        plots = [Path(path).resolve() for path in job["plotFiles"]]
        self.assertEqual(plots, [folder / page["plt"] for page in marker["layouts"]])
        self.assertEqual(plots[0], Path(files["plt"]).resolve())
        for page, plot in zip(marker["layouts"], plots, strict=True):
            self.assertEqual(plot.parent, folder)
            self.assertEqual(digest(plot), page["pltSha256"])

        originals = {piece["id"]: piece for piece in pattern["pieces"]}
        self.assertEqual(set(originals), {"M01", "M02", "M03"})
        copies = [p for page in marker["layouts"] for p in page["pieces"]]
        self.assertCountEqual([p["code"] for p in copies], ["M01", "M01", "M02", "M02", "M03"])
        for placed in copies:
            expected = area(originals[placed["code"]]["cut"])
            self.assertGreater(expected, 0)
            self.assertAlmostEqual(area(placed["cut"]), expected, delta=1e-4)
        return {line: sum(area(originals[code][line]) for code in ("M01", "M02"))
                for line in ("net", "cut")}

    def test_real_series_uses_both_size_rows_and_protects_completed_job(self):
        data = self.invoke("36,38", success=True)
        self.assertEqual(Path(data["folder"]).resolve(), self.out)
        self.assertEqual(data["sizes"], [36, 38])
        self.assertIs(data["productionApproved"], False)
        self.assertIs(data["deviceSent"], False)
        manifest = json.loads((self.out / "series.json").read_bytes())
        self.assertEqual(manifest["sizes"], [36, 38])
        self.assertIs(manifest["productionApproved"], False)
        self.assertEqual([job["size"] for job in data["jobs"]], [36, 38])
        small, large = [self.check_job(job, size)
                        for job, size in zip(data["jobs"], [36, 38], strict=True)]
        for line in ("net", "cut"):
            self.assertNotAlmostEqual(small[line], large[line], delta=0.01,
                                      msg=f"{line} geometry was reused for both sizes")
        before = snapshot(self.root)
        self.invoke("36,38", success=False)
        self.assertEqual(snapshot(self.root), before, "Completed work or its parent changed")

    def test_5036_second_size_outside_hem_range_names_eur_32_and_discards_eur_36(self):
        # Registered PNT-5036.jpg, even when the fixture is renamed. Both
        # sizes are valid EUR rows. The real hem decision rejects the second.
        self.assertEqual(digest(self.photo),
                         "1468e82d969a3813b414e1fed7b8a69efdd8bcc7d2d00cd260267c3de1e10e01",
                         "This acceptance case requires the registered PNT-5036.jpg")
        error = self.invoke("36,32", success=False)
        self.assertEqual(snapshot(self.root), {}, "Partial EUR 36 result or staging directory remained")
        self.assertIn("EUR 32", error)
        self.assertIn("paça", error.casefold())

    def test_invalid_second_size_leaves_no_partial_job_or_staging_directory(self):
        for sizes in ("36,37", "36,36"):
            with self.subTest(sizes=sizes):
                self.invoke(sizes, success=False)
                self.assertEqual(snapshot(self.root), {})


if __name__ == "__main__":
    unittest.main()
