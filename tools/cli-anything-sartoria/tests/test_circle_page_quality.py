"""A saved circle-skirt page must not present unmeasured checks as passed."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SERIES = Path(os.environ.get("SARTORIA_TEST_CIRCLE_SERIES",
                             ROOT.parents[1] / "work/photo-journey/teslim26-klos"))


class CirclePageQualityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if "SARTORIA_TEST_CIRCLE_SERIES" not in os.environ and not SERIES.exists():
            raise unittest.SkipTest("Set SARTORIA_TEST_CIRCLE_SERIES to the 2005 circle-skirt series")

    def test_each_unmeasured_pass_is_rejected_by_marker_page_cad(self):
        original = SERIES / "EUR-36"
        raw = (original / "marker.json").read_bytes()
        with tempfile.TemporaryDirectory(prefix="kloş pafta ") as temp:
            job = shutil.copytree(original, Path(temp) / "iş")

            def open_page(out):
                return subprocess.run([sys.executable, "-B", "-X", "utf8", "-m", "cli_anything.sartoria",
                                       "--json", "marker-page-cad", str(job), "--page", "1", "--out", str(out)],
                                      cwd=ROOT / "agent-harness", capture_output=True, timeout=120, check=False)

            baseline = open_page(Path(temp) / "özgün")
            self.assertEqual(baseline.returncode, 0, baseline.stdout[:600])
            self.assertIs(json.loads(baseline.stdout)["ok"], True)
            for key in ("fabric-ease", "seams-notches", "all-sizes"):
                with self.subTest(check=key):
                    marker = json.loads(raw)
                    self.assertEqual((marker["model"], marker["size"], marker["lengthMm"]), ("etek", 36, 680))
                    quality = marker["quality"]
                    row, = [r for r in quality["checks"] if r["id"] == key]
                    self.assertEqual(row["status"], "blocked")
                    row["status"] = "pass"
                    quality["counts"]["blocked"] -= 1
                    quality["counts"]["pass"] += 1
                    (job / "marker.json").write_text(json.dumps(marker, ensure_ascii=False), encoding="utf-8")
                    out = Path(temp) / key
                    result = open_page(out)
                    self.assertNotEqual(result.returncode, 0, f"Unsubstantiated pass accepted: {key}")
                    self.assertIs(json.loads(result.stdout)["ok"], False)
                    self.assertFalse(out.exists(), "A rejected request created a drawing directory")
        self.assertEqual((original / "marker.json").read_bytes(), raw)


if __name__ == "__main__":
    unittest.main()
