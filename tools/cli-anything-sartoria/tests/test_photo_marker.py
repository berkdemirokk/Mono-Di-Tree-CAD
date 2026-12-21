"""Public photo-marker journey. The registered trouser fixture is EUR 36, 1080 mm."""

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
PHOTO = os.environ.get("SARTORIA_TEST_PHOTO")
SHEET = os.environ.get("SARTORIA_TEST_SHEET")


def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class PhotoMarkerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="fotoğraf kabul ", dir=ROOT)
        self.addCleanup(temp.cleanup)
        self.workspace = Path(temp.name)
        self.out = self.workspace / "yeni pastal"
        self.photo = self.workspace / "eksik fotoğraf.png"

    def registered_inputs(self):
        if not (PHOTO and SHEET):
            self.skipTest("Set SARTORIA_TEST_PHOTO and SARTORIA_TEST_SHEET to use the registered trousers")
        self.photo = Path(PHOTO).resolve()
        self.sheet = Path(SHEET).resolve()
        self.assertTrue(self.photo.is_file(), self.photo)
        self.assertTrue(self.sheet.is_dir(), self.sheet)

    def invoke(self, *, success, size=36, length=1080, width=1500, sets=1, sheet=None):
        args = [sys.executable, "-B", "-X", "utf8", "-m", "cli_anything.sartoria",
                "--json", "photo-marker", str(self.photo), "--size", str(size),
                "--width-mm", str(width), "--sets", str(sets), "--out", str(self.out)]
        if length is not None:
            args.extend(["--length-mm", str(length)])
        if sheet is not None:
            args.extend(["--sheet", str(sheet)])

        def snapshot():
            files = [self.photo] if self.photo.exists() else []
            if hasattr(self, "sheet"):
                files.extend(f for f in self.sheet.rglob("*") if f.is_file())
            return {f: fingerprint(f) for f in files}

        before = snapshot()
        try:
            result = subprocess.run(args, cwd=ROOT / "agent-harness", capture_output=True,
                                    check=False, timeout=120)
        finally:
            self.assertEqual(snapshot(), before, "Source photograph or cached sheet changed")
        diagnostic = f"exit={result.returncode}, stderr={result.stderr[:500]!r}"
        try:
            response = json.loads(result.stdout)
        except ValueError:
            self.fail(f"Expected one JSON response, got {result.stdout[:500]!r}, {diagnostic}")
        self.assertIs(response["ok"], success, f"{diagnostic} {response.get('error')}")
        self.assertIs(response["productionApproved"], False)
        if not success:
            self.assertNotEqual(result.returncode, 0, diagnostic)
            self.assertTrue(response["error"])
            self.assertFalse(response.get("data"), "Failed job advertised an older result")
            return

        self.assertEqual(result.returncode, 0, diagnostic)
        data = response["data"]
        self.assertEqual(Path(data["folder"]).resolve(), self.out)
        self.assertEqual(data["templates"], 3)
        self.assertEqual(data["quantity"], 5 * sets)
        files = {name: Path(data["files"][name]).resolve()
                 for name in ("pdf", "plt", "dxf", "tcad", "preview")}
        self.assertEqual(len(set(files.values())), len(files))
        for key, path in files.items():
            self.assertIn(self.out, path.parents)
            self.assertTrue(path.is_file(), path)
            self.assertGreater(path.stat().st_size, 0)
            if key != "preview":
                self.assertEqual(path.suffix.lower(), "." + key)
        self.assertTrue(files["pdf"].read_bytes().startswith(b"%PDF-"))
        self.assertIn(b"ENTITIES", files["dxf"].read_bytes())
        self.check_marker(files["plt"], width, sets)

    def check_transfer(self, piece, original, layout):
        """Only a rigid placement and the requested reflection may alter this CUT."""
        self.assertEqual(piece["material"], original["material"])
        self.assertEqual(piece["material"], layout["material"])
        self.assertIs(piece["mirror"], original["mirror"] and piece["copy"] == 2)
        (ax, ay), (bx, by) = original["grain"]
        (x0, y0), (x1, y1) = piece["grain"]
        self.assertAlmostEqual(x0, x1, delta=1e-6)
        self.assertAlmostEqual(y1 - y0, math.hypot(bx - ax, by - ay), delta=1e-6)
        angle = math.pi / 2 - math.atan2(by - ay, bx - ax)
        turn = complex(math.cos(angle), math.sin(angle))
        points = zip(original["cut"], piece["cut"], strict=True)
        worst = 0
        for (x, y), (u, v) in points:
            aligned = complex(x - ax, y - ay) * turn
            if piece["mirror"]:
                aligned = -aligned.conjugate()
            worst = max(worst, abs(aligned - complex(u - x0, v - y0)))
        self.assertLessEqual(worst, 1e-6, piece["code"])

    def check_marker(self, first_plot, width, sets):
        """Read the actual HP-GL files without using the writer or its audit code."""
        marker = json.loads((self.out / "marker.json").read_bytes())
        source = json.loads((self.sheet / "kalip.json").read_bytes())
        for key in ("productionApproved", "deviceSent", "physicalFit"):
            self.assertIs(marker[key], False)
        self.assertEqual(marker["photoSha256"], fingerprint(self.photo))
        self.assertEqual(marker["size"], 36)
        self.assertEqual(marker["lengthMm"], 1080)
        self.assertEqual(marker["inputMode"], "saved")
        templates = {p["id"]: p for p in source["pieces"]}
        expected_counts = Counter({key: p["quantity"] for key, p in templates.items()})
        self.assertEqual(expected_counts, {"M01": 2, "M02": 2, "M03": 1})
        if sets == 1:
            self.assertCountEqual([page["material"] for page in marker["layouts"]],
                                  ["Pantolonluk dokuma", "ana kumaş"])
        seen_plots, copies, by_set = set(), set(), {}
        for layout in marker["layouts"]:
            paper_width = layout["widthMm"]
            length = layout["lengthMm"]
            self.assertTrue(0 < paper_width <= width)
            self.assertTrue(math.isfinite(length) and length > 0)
            plot = (self.out / layout["plt"]).resolve()
            self.assertIn(self.out, plot.parents)
            self.assertNotIn(plot, seen_plots)
            seen_plots.add(plot)
            commands = [s.strip().upper() for s in plot.read_text("ascii").split(";") if s.strip()]
            self.assertEqual(commands[:3], ["IN", "SP1", "PA"])
            self.assertEqual(commands[-1], "SP0")
            paths, path = [], []
            for command in commands[3:-1]:
                op, args = command[:2], command[2:]
                self.assertIn(op, ("PU", "PD"), command)
                if op == "PU":
                    if path:
                        paths.append(path)
                    path = []
                    if not args:
                        continue
                else:
                    self.assertTrue(path, "PD needs an absolute starting point")
                values = list(map(int, args.split(",")))
                self.assertEqual(len(values) % 2, 0, command)
                for x, y in zip(values[::2], values[1::2]):
                    self.assertTrue(0 <= x <= round(40 * paper_width), (plot, x))
                    self.assertTrue(0 <= y <= round(40 * length), (plot, y))
                    path.append((x, y))
            if path:
                paths.append(path)

            # The 100 mm horizontal and vertical scales must share an origin.
            horizontal, vertical = set(), set()
            for p in paths:
                if len(p) == 2:
                    dx, dy = (abs(a - b) for a, b in zip(*p))
                    if (dx, dy) == (4000, 0):
                        horizontal.update(p)
                    if (dx, dy) == (0, 4000):
                        vertical.update(p)
            self.assertTrue(horizontal & vertical, f"Missing 100 mm axes in {plot}")

            # The registered trouser contours have more than 20 edges. Require
            # every vertex in order, including closure, not just a matching box.
            contours = [p for p in paths if len(p) > 21 and p[0] == p[-1]]
            self.assertEqual(len(contours), len(layout["pieces"]), plot)
            for piece in layout["pieces"]:
                identity = (piece["code"], piece["copy"], piece["set"])
                self.assertNotIn(identity, copies)
                copies.add(identity)
                by_set.setdefault(piece["set"], Counter())[piece["code"]] += 1
                self.assertTrue(1 <= piece["copy"] <= expected_counts[piece["code"]])
                original = templates[piece["code"]]
                self.check_transfer(piece, original, layout)
                # The source specifies the wearer's left, but does not identify
                # which mirrored copy is on that side. Keep the instruction in
                # the job record and out of both physical pen paths.
                left_only = [m for m in original["marks"] if m.get("copyScope") == "wearer-left-only"]
                observations = [m for m in piece["marks"] if m.get("copyScope") == "wearer-left-only"]
                self.assertCountEqual([m["role"] for m in observations], [m["role"] for m in left_only])
                if piece["code"] in ("M01", "M02"):
                    self.assertEqual(len(observations), 1)
                for mark in observations:
                    self.assertIs(mark["plot"], False)
                    witness = [(round(40*x), round(40*(length-y))) for x, y in mark["path"]]
                    self.assertFalse(witness in paths or witness[::-1] in paths,
                                     f"Left-side instruction was plotted on {identity!r}")
                expected = [(round(40*x), round(40*(length-y))) for x, y in piece["cut"]]
                if expected[0] != expected[-1]:
                    expected.append(expected[0])
                if expected not in contours:
                    matching = [p for p in contours if p[0] == expected[0]]
                    if matching:
                        actual = matching[0]
                        point = next((i for i, pair in enumerate(zip(actual, expected))
                                      if pair[0] != pair[1]), min(len(actual), len(expected)))
                        self.fail(f"{identity!r} PLT vertex {point} differs, "
                                  f"expected {expected[point:point+1]}, got {actual[point:point+1]}")
                    self.fail(f"{identity!r} PLT start {expected[0]} absent from {plot}")
                contours.remove(expected)
        self.assertIn(first_plot, seen_plots)
        self.assertEqual(len({code for code, _, _ in copies}), 3)
        self.assertEqual(len(by_set), sets)
        for counts in by_set.values():
            self.assertEqual(counts, expected_counts)

    def test_missing_photo_is_a_json_error_without_output(self):
        self.invoke(success=False)
        self.assertFalse(self.out.exists())

    def test_registered_photo_creates_one_set_then_preserves_that_job(self):
        self.registered_inputs()
        self.invoke(success=True)
        before = {p: fingerprint(p) for p in self.out.rglob("*") if p.is_file()}
        self.invoke(success=False)
        self.assertEqual(before, {p: fingerprint(p) for p in self.out.rglob("*") if p.is_file()})

    def test_matched_sheet_two_sets_keep_three_templates(self):
        self.registered_inputs()
        copy = self.workspace / ("adı değişen ürün" + self.photo.suffix)
        shutil.copyfile(self.photo, copy)
        self.photo = copy
        self.invoke(success=True, sheet=self.sheet, sets=2)

    def test_sheet_rejects_mismatched_or_missing_measurements_and_impossible_width(self):
        self.registered_inputs()
        cases = (dict(size=38), dict(length=1090), dict(length=None), dict(width=50), dict(sets=0))
        for index, case in enumerate(cases):
            with self.subTest(**case):
                self.out = self.workspace / f"ölçü {index}"
                self.invoke(success=False, sheet=self.sheet, **case)
                self.assertFalse(self.out.exists(), case)

    def test_missing_explicit_sheet_does_not_fall_back_to_the_registered_job(self):
        self.registered_inputs()
        self.invoke(success=False, sheet=self.workspace / "kayıp kaynak")
        self.assertFalse(self.out.exists())

    def test_explicit_sheet_must_match_the_actual_photo(self):
        self.registered_inputs()
        # Keep the registered filename and image bytes, change the file hash.
        # A corrupt fixture alone could fail on decoding before checking its binding.
        copy = self.workspace / self.photo.name
        shutil.copyfile(self.photo, copy)
        with copy.open("ab") as stream:
            stream.write(b"unregistered-marker-fixture")
        self.photo = copy
        self.invoke(success=False, sheet=self.sheet)
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
