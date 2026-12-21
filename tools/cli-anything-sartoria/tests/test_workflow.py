"""Black-box acceptance tests for the read-only Sartoria CLI."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import unittest.mock


ROOT = Path(__file__).resolve().parents[1]
HARNESS = ROOT / "agent-harness"
TCAD = ROOT.parent / "saha/mobile-asymmetric.tcad"


def fixture(directory):
    # Analytical rectangular swatch, no production measurements or workshop code.
    source = directory / "kalip.json"
    drawing = directory / "kalip.dxf"
    outer = [[0,0],[120,0],[120,100],[0,100],[0,0]]
    net = [[0,10],[110,10],[110,90],[0,90],[0,10]]
    grain = [[40,20],[40,70]]
    data = dict(units="mm", size=36, kind="fixture", pieces=[
        dict(id="N1", name="test", method="kat", mirror=False, quantity=1,
             net=net, cut=outer, grain=grain, marks=[], notches=[],
             edges=[dict(fold=True, points=[net[3], net[0]], sa=0)])],
        totals=dict(templates=1, units=1, foldPieces=["N1"], notches=0))
    source.write_text(json.dumps(data), "utf8")
    lines = [0,"SECTION",2,"HEADER",9,"$INSUNITS",70,4,0,"ENDSEC",0,"SECTION",2,"ENTITIES"]
    def add(layer, points, closed=False):
        lines.extend([0,"LWPOLYLINE",8,layer,90,len(points),70,int(closed)])
        for x,y in points:
            lines.extend([10,x,20,y-100])
    add("CUT",[(0,100),(120,100),(120,0),(0,0)],True)
    add("NET",[(0,90),(110,90),(110,10),(0,10)],True)
    add("GRAIN",[(40,80),(40,30)])
    add("FOLD",[(0,0),(0,100)])
    for x in (38.15288329783407,41.84711670216593):
        add("GRAIN",[(x,33.54797969111714),(40,30)])
    lines.extend([0,"ENDSEC",0,"EOF"])
    drawing.write_text("\n".join(map(str,lines))+"\n","ascii")
    return source, drawing


class WorkflowTests(unittest.TestCase):
    def invoke(self, command, *paths, success=True):
        originals = {path: path.read_bytes() for path in paths}
        try:
            result = subprocess.run(
                [sys.executable, "-m", "cli_anything.sartoria", "--json", command,
                 *map(str, paths)],
                cwd=HARNESS,
                capture_output=True,
                timeout=60,
                check=False,
            )
        finally:
            for path, original in originals.items():
                self.assertTrue(path.is_file(), f"Removed input: {path}")
                self.assertTrue(path.read_bytes() == original, f"Modified input: {path}")

        diagnostic = f"exit={result.returncode}, stderr={result.stderr[:500]!r}"
        try:
            response = json.loads(result.stdout)
        except (ValueError, UnicodeError):
            self.fail(f"Expected one JSON object, got {result.stdout[:500]!r}, {diagnostic}")
        self.assertIsInstance(response, dict)
        self.assertIs(response["ok"], success, diagnostic + str(response.get("error", "")))
        if not success:
            self.assertNotEqual(result.returncode, 0, diagnostic)
            self.assertTrue(response["error"])
            return
        self.assertEqual(result.returncode, 0, diagnostic)
        self.assertIs(response["productionApproved"], False)
        self.assertIsInstance(response["data"], dict)
        return response["data"]

    @unittest.skipUnless(os.getenv("SARTORIA_WORKSPACE"), "Optional trusted workshop engine")
    def test_models(self):
        models = self.invoke("models")["models"]
        self.assertEqual(len(models), 18)

    def test_inspect_asymmetric_piece_and_open_line(self):
        pieces = self.invoke("inspect", TCAD)["pieces"]
        self.assertIsInstance(pieces, list)
        self.assertEqual(len(pieces), 2)
        for piece in pieces:
            self.assertIsInstance(piece["closed"], bool)
        self.assertCountEqual(
            [(p["widthMm"], p["heightMm"], p["closed"]) for p in pieces],
            [(140, 80, True), (50, 0, False)],
        )

    def test_catalog_free_match_and_hash_binding(self):
        with tempfile.TemporaryDirectory() as folder:
            src, dxf = fixture(Path(folder))
            result = self.invoke("match", src, dxf)
            self.assertEqual(result["manifest"], "no_manifest")
            self.assertFalse(result["identityVerified"])
            self.assertFalse(result["hashesMatched"])
            self.assertEqual(result["quantity"], 1)
            self.assertEqual(result["folds"], ["N1"])
            key = src.with_name("kayit.json")
            record = {"files": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (src, dxf)}}
            key.write_text(json.dumps(record))
            result = self.invoke("match", src, dxf)
            self.assertTrue(result["hashesMatched"])
            self.assertFalse(result["identityVerified"])
            self.assertEqual(result["manifest"], "paired_hashes")
            key.write_text("{}")
            self.invoke("match", src, dxf, success=False)
            key.write_text(json.dumps(record))
            src.write_bytes(src.read_bytes() + b" ")
            self.invoke("match", src, dxf, success=False)

    def test_matching_sheet_distinguishes_templates_from_quantity(self):
        with tempfile.TemporaryDirectory() as folder:
            src, dxf = fixture(Path(folder))
            value = json.loads(src.read_text())
            item = value["pieces"][0]
            item.update(method="çift", quantity=2, mirror=True, edges=[])
            value["totals"].update(units=2, foldPieces=[])
            src.write_text(json.dumps(value))
            lines = dxf.read_text().splitlines()
            fold = lines.index("FOLD") - 3
            end = next(i for i in range(fold+2, len(lines), 2) if lines[i]=="0")
            dxf.write_text("\n".join(lines[:fold]+lines[end:])+"\n")
            result = self.invoke("match", src, dxf)
            self.assertEqual((result["templates"],result["quantity"],result["pairs"]), (1,2,1))
            item.update(quantity=1)
            src.write_text(json.dumps(value))
            self.invoke("match", src, dxf, success=False)

    def test_rejects_moved_cut_vertex(self):
        with tempfile.TemporaryDirectory() as folder:
            src, dxf = fixture(Path(folder))
            self.invoke("match", src, dxf)
            dxf.write_text(dxf.read_text().replace("120\n20\n0\n", "120\n20\n-5\n", 1))
            self.invoke("match", src, dxf, success=False)

    def test_rejects_unrelated_dxf(self):
        with tempfile.TemporaryDirectory() as folder:
            src, dxf = fixture(Path(folder))
            dxf.write_text(dxf.read_text().replace("GRAIN","ALT"))
            self.invoke("match", src, dxf, success=False)

    def test_fold_conflict_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            src, dxf = fixture(Path(folder))
            src.write_text(src.read_text().replace('"kat"', '"tam"'))
            self.invoke("match", src, dxf, success=False)

    def test_no_workshop_or_personal_paths_required(self):
        with unittest.mock.patch.dict(os.environ, {"SARTORIA_WORKSPACE": "unconfigured"}):
            self.assertTrue(self.invoke("doctor")["cadAvailable"])
            self.invoke("models", success=False)
            self.assertEqual(self.invoke("demo")["pathCount"], 2)
            self.invoke("saha", TCAD, success=False)
            with tempfile.TemporaryDirectory() as folder:
                result_path = Path(folder) / "return.tcad"
                data = json.loads(TCAD.read_text("utf8"))
                data["Pieces"].reverse()
                result_path.write_text(json.dumps(data), "utf8")
                self.assertFalse(self.invoke("saha", result_path)["physicalTest"])

    def test_unknown_command_is_a_json_error(self):
        self.invoke("unknown-command", success=False)


if __name__ == "__main__":
    unittest.main()
