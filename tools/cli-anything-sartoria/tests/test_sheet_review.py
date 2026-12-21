"""K07/K08/K38 acceptance via the public sheet commands and Windows TCAD reader."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

if __package__:
    from .test_workflow import HARNESS, fixture
else:
    from test_workflow import HARNESS, fixture


class SheetReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source, self.dxf = fixture(self.root)
        self.sheet = json.loads(self.source.read_bytes())
        self.key = self.root / "kayit.json"
        self.target = self.root / "pafta incelemesi"

    def bind(self, **changes):
        self.source.write_text(json.dumps(self.sheet), encoding="utf8")
        record = {k: self.sheet[k] for k in ("kind", "size", "totals")}
        record["files"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                           for p in (self.source, self.dxf)}
        record.update(changes)
        self.key.write_text(json.dumps(record), encoding="utf8")

    def invoke(self, command, *args, success=True):
        inputs = (self.source, self.dxf, self.key)
        before = {p: p.read_bytes() for p in inputs if p.exists()}
        try:
            result = subprocess.run(
                [sys.executable, "-m", "cli_anything.sartoria", "--json", command, *map(str, args)],
                cwd=HARNESS, capture_output=True, timeout=90, check=False)
        finally:
            self.assertEqual({p: p.read_bytes() for p in inputs if p.exists()}, before,
                             "Source sheet, DXF or manifest changed")
        diagnostic = f"exit={result.returncode}, stderr={result.stderr[:500]!r}"
        try:
            response = json.loads(result.stdout)
        except (ValueError, UnicodeError):
            self.fail(f"Expected one JSON object, got {result.stdout[:500]!r}, {diagnostic}")
        self.assertIs(response["ok"], success, f"{diagnostic} {response.get('error', '')}")
        if not success:
            self.assertNotEqual(result.returncode, 0, diagnostic)
            self.assertTrue(response["error"])
            return
        self.assertEqual(result.returncode, 0, diagnostic)
        self.assertIs(response["productionApproved"], False)
        return response["data"]

    def review(self):
        self.bind()
        self.invoke("sheet-review", self.source, self.dxf, self.target)
        report = json.loads((self.target / "review.json").read_bytes())
        self.assertEqual(report["status"], "review_only")
        totals = self.sheet["totals"]
        self.assertEqual(report["templates"], totals["templates"])
        self.assertEqual(report["quantity"], totals["units"])
        self.assertEqual(report["folds"], totals["foldPieces"])

        # Read the written document through ProjectStorage. Template count must
        # not increase with physical copies, NET outlines or other helper paths.
        tcad = self.target / "review.tcad"
        snapshot = tcad.read_bytes()
        pieces = self.invoke("inspect", "--coordinates", tcad)["pieces"]
        self.assertEqual(tcad.read_bytes(), snapshot)
        cut, = [p for p in pieces if p["closed"]]
        self.assertEqual(cut["role"], "Kesim")
        self.assertEqual(cut["size"], "36")
        self.assertEqual(cut["quantity"], totals["units"])
        self.assertIs(cut["grain"], True)
        self.assertIs(cut["grainNeedsReview"], True)
        helpers = [p for p in pieces if not p["closed"]]
        self.assertTrue(all(p["role"] == "Yardımcı" for p in helpers))
        net, = [p for p in helpers if (p["widthMm"], p["heightMm"]) == (110, 80)]

        # A layout may translate a template. Its handedness and the NET offset
        # from CUT must both survive, including the closing segment of the NET.
        x, y = cut["xy"][0]
        source, = self.sheet["pieces"]
        self.assertEqual(cut["xy"], [[x+a, y+b] for a, b in source["cut"][:-1]])
        self.assertEqual(net["xy"], [[x+a, y+b] for a, b in source["net"]])
        item, = report["pieces"]
        self.assertEqual(item["id"], source["id"])
        self.assertEqual(item["tcadId"], cut["id"])
        self.assertEqual(item["method"], source["method"])
        ids = [copy["id"] for copy in item["copies"]]
        self.assertTrue(all(ids))
        self.assertEqual(len(ids), source["quantity"])
        self.assertEqual(len(set(ids)), len(ids))
        return item

    def test_fold_edge_links_to_the_source_net_and_only_one_cut_template(self):
        item = self.review()
        fold, = item["foldEdges"]
        self.assertEqual(fold["sa"], 0)
        self.assertEqual(fold["points"], self.sheet["pieces"][0]["edges"][0]["points"])

    def test_mirror_pair_retains_two_copy_ids_on_one_cut_template(self):
        self.sheet["pieces"][0].update(method="çift", quantity=2, mirror=True, edges=[])
        self.sheet["totals"].update(units=2, foldPieces=[])
        lines = self.dxf.read_text("ascii").splitlines()
        start = lines.index("FOLD") - 3
        end = next(i for i in range(start + 2, len(lines), 2) if lines[i] == "0")
        self.dxf.write_text("\n".join(lines[:start] + lines[end:]) + "\n", encoding="ascii")
        self.assertEqual(self.review()["foldEdges"], [])

    def test_review_cannot_replace_a_previous_copy(self):
        self.review()
        saved = {p: p.read_bytes() for p in self.target.iterdir()}
        self.invoke("sheet-review", self.source, self.dxf, self.target, success=False)
        self.assertEqual({p: p.read_bytes() for p in self.target.iterdir()}, saved)

    def refuse_review(self):
        before = set(self.root.iterdir())
        self.invoke("sheet-review", self.source, self.dxf, self.target, success=False)
        self.assertEqual(set(self.root.iterdir()), before, "Partial review left on disk")

    def refuse_both(self):
        self.invoke("match", self.source, self.dxf, success=False)
        self.refuse_review()

    def test_unbound_sheet_can_match_geometry_but_cannot_create_a_review(self):
        match = self.invoke("match", self.source, self.dxf)
        self.assertTrue(match["matched"])
        self.assertFalse(match["identityVerified"])
        self.refuse_review()
        self.bind()
        files = json.loads(self.key.read_bytes())["files"]
        self.key.write_text(json.dumps({"files": files}), encoding="utf8")
        self.assertTrue(self.invoke("match", self.source, self.dxf)["hashesMatched"])
        self.refuse_review()

    def test_conflicting_manifest_rejected_even_with_matching_hashes(self):
        for change in (dict(size=38), dict(kind="other"),
                       dict(totals={**self.sheet["totals"], "units": 2})):
            with self.subTest(change=change):
                self.bind(**change)
                self.refuse_both()

    def test_changed_source_invalidates_the_bound_review(self):
        self.bind()
        self.source.write_bytes(self.source.read_bytes() + b" ")
        self.refuse_both()

    def test_nonzero_fold_allowance_rejected_even_when_geometry_matches(self):
        self.sheet["pieces"][0]["edges"][0]["sa"] = 10
        self.bind()
        self.refuse_both()

    def test_displaced_cut_vertex_rejected_even_with_fresh_hashes(self):
        original = self.dxf.read_text("ascii")
        changed = original.replace("120\n20\n0\n", "120\n20\n-5\n", 1)
        self.assertNotEqual(original, changed)
        self.dxf.write_text(changed, encoding="ascii")
        self.bind()
        self.refuse_both()

    def test_skipped_curved_cut_cannot_be_counted_as_a_complete_sheet(self):
        # This valid extra contour is skipped by the ordinary linear DXF reader.
        # Every path the reader kept still agrees with the sheet.
        text = self.dxf.read_text("ascii")
        end = "0\nENDSEC\n0\nEOF\n"
        self.assertTrue(text.endswith(end))
        extra = ("0\nLWPOLYLINE\n8\nCUT\n90\n3\n70\n1\n"
                 "10\n150\n20\n0\n42\n0.5\n10\n180\n20\n0\n10\n165\n20\n-40\n")
        self.dxf.write_text(text[:-len(end)] + extra + end, encoding="ascii")
        self.bind()
        self.refuse_both()

    def test_fold_endpoints_do_not_prove_a_continuous_zero_allowance_net_edge(self):
        # The CUT and FOLD lines stay at x=0. Both JSON and DXF agree that the
        # NET takes a 12 mm detour between the otherwise correct fold endpoints.
        self.sheet["pieces"][0]["net"].insert(-1, [12, 50])
        lines = self.dxf.read_text("ascii").splitlines()
        layer = lines.index("NET")
        self.assertEqual(lines[layer+1:layer+5], ["90", "4", "70", "1"])
        lines[layer+2] = "5"
        end = layer + 5 + 4 * 4
        self.assertEqual(lines[end:end+2], ["0", "LWPOLYLINE"])
        lines[end:end] = ["10", "12", "20", "-50"]
        self.dxf.write_text("\n".join(lines) + "\n", encoding="ascii")
        self.bind()
        self.refuse_both()


if __name__ == "__main__":
    unittest.main()
