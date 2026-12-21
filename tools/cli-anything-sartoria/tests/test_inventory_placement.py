"""R31 EUR 36 inventory must reject intersecting or off-paper rigid copies."""
import copy
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agent-harness"))
from cli_anything.sartoria import marker_quality


def source(key, default):
    series = Path(os.environ.get(f"SARTORIA_TEST_{key}_SERIES", ROOT.parents[1] / "work/photo-journey" / default))
    return Path(os.environ.get(f"SARTORIA_TEST_{key}_PATTERN", series / "EUR-36/kalip.json"))


SAMPLES = {
    "D02": ("duzetek", source("SKIRT", "teslim31-etek")),
    "M01": ("olcupantolon", source("TROUSER", "teslim31-pantolon")),
}


def interior_interval(cut, y):
    # This horizontal scan meets each released panel twice, away from vertices.
    # Overlap of actual interiors matters, not overlap of enclosing boxes.
    left, right = sorted(x + (y-v)*(u-x)/(w-v) for (x, v), (u, w) in zip(cut, cut[1:])
                         if min(v, w) < y < max(v, w))
    return left, right


def paths(piece):
    return [piece["cut"], piece["grain"], piece["fold"], *(m["path"] for m in piece["marks"])]


@unittest.skipUnless(all(path.is_file() for _, path in SAMPLES.values()), "Set both EUR 36 series paths")
class InventoryPlacementTests(unittest.TestCase):
    def test_original_and_rigidly_displaced_second_copies(self):
        for code, (model, path) in SAMPLES.items():
            raw = path.read_bytes()
            job = json.loads(path.with_name("marker.json").read_bytes())
            self.assertEqual((job["model"], job["size"], job["sets"]), (model, 36, 1))
            self.assertEqual(job["sources"]["kalip.json"], hashlib.sha256(raw).hexdigest())
            job.pop("quality", None)
            with tempfile.TemporaryDirectory() as folder:
                # Only the inventory check is under test. Its original source and
                # IDs are retained, with no dependency on the stale PDF or PLT.
                (Path(folder)/"kalip.json").write_bytes(raw)
                for variant in ("original", "intersecting", "outside"):
                    with self.subTest(code=code, placement=variant):
                        trial = copy.deepcopy(job)
                        page, = [s for s in trial["layouts"] if any(p["code"] == code for p in s["pieces"])]
                        pieces = {p["copy"]: p for p in page["pieces"] if p["code"] == code}
                        first, second = pieces[1], pieces[2]
                        self.assertEqual(first["sourceId"], second["sourceId"])
                        self.assertNotEqual(first["copyId"], second["copyId"])
                        if variant != "original":
                            before = copy.deepcopy(second)
                            if variant == "intersecting":
                                dx, dy = (a-b for a, b in zip(first["grain"][0], second["grain"][0]))
                            else:
                                dx, dy = page["widthMm"] + 1 - max(x for x, _ in second["cut"]), 0
                            for points in paths(second):
                                for point in points:
                                    point[0] += dx
                                    point[1] += dy
                            for a, b in zip(paths(before), paths(second), strict=True):
                                for (x, y), (u, v) in zip(a, b, strict=True):
                                    self.assertLess(math.dist((u-x, v-y), (dx, dy)), 1e-8)
                            if variant == "intersecting":
                                scan = first["grain"][0][1] + 10
                                a, b = interior_interval(first["cut"], scan)
                                c, d = interior_interval(second["cut"], scan)
                                self.assertGreater(min(b, d)-max(a, c), 0)
                            else:
                                self.assertGreater(max(x for x, _ in second["cut"]), page["widthMm"])
                        result = marker_quality.build_report(trial, folder)
                        self.assertIs(result["productionApproved"], False)
                        row, = [c for c in result["checks"] if c["id"] == "inventory"]
                        self.assertEqual(row["status"], "pass" if variant == "original" else "failed", row)


if __name__ == "__main__":
    unittest.main()
