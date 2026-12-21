"""Open one real paper layout as editable millimetre vectors, never as a print request."""

from collections import Counter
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
JOURNEY = ROOT.parents[1] / "work/photo-journey"
TROUSERS = Path(os.environ.get("SARTORIA_TEST_TROUSER_SERIES", JOURNEY / "teslim16-pantolon"))
SKIRTS = Path(os.environ.get("SARTORIA_TEST_SKIRT_SERIES", JOURNEY / "teslim16-etek"))


def read(path):
    return json.loads(path.read_bytes())


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf8")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot(root):
    return {f.relative_to(root): digest(f) if f.is_file() else None for f in root.rglob("*")}


def hpgl_paths(path):
    # Independent of the renderer: compare every physical stroke, including
    # labels, rulers, fold symbols and grain arrows, in the actual PLT frame.
    commands = path.read_text("ascii").split(";")
    if commands[:3] != ["IN", "SP1", "PA"] or commands[-2:] != ["SP0", ""]:
        raise AssertionError("Unexpected HPGL protocol")
    strokes = Counter()
    current = []
    for token in commands[3:-2]:
        if token == "PU":
            if len(current) < 2:
                raise AssertionError("Empty or incomplete polyline")
            strokes[tuple(current)] += 1
            current = []
            continue
        if token[:2] != ("PD" if current else "PU"):
            raise AssertionError("Wrong drawing mode")
        x, y = map(int, token[2:].split(","))
        current.append((x, y))
    if current:
        raise AssertionError("Unterminated polyline")
    return strokes


def path_key(points):
    return tuple(tuple(point) for point in points)


class MarkerPageCadTests(unittest.TestCase):
    def fixture(self, series=TROUSERS):
        source = series / "EUR-36"
        if not (source / "marker.json").is_file():
            self.skipTest(f"Supply the real EUR-36 photo-marker folder below {series}")
        temp = tempfile.TemporaryDirectory(prefix="pafta CAD ", dir=ROOT)
        self.addCleanup(temp.cleanup)
        self.job = shutil.copytree(source, Path(temp.name) / "kaynak iş")
        self.out = Path(temp.name) / "yeni pafta"
        self.marker = read(self.job / "marker.json")
        self.assertEqual(self.marker["size"], 36)
        self.assertEqual(self.marker["model"], "duzetek" if series == SKIRTS else "olcupantolon")
        self.assertEqual(len(self.marker["layouts"]), 2)

    def cli(self, *args, success=True):
        before = snapshot(self.job)
        try:
            cmd = [sys.executable, "-B", "-X", "utf8", "-m", "cli_anything.sartoria",
                   "--json", *map(str, args)]
            result = subprocess.run(cmd, cwd=ROOT / "agent-harness", capture_output=True, timeout=120)
        finally:
            self.assertEqual(snapshot(self.job), before, "Original job changed")
        response = json.loads(result.stdout)
        self.assertIs(response["ok"], success, (response.get("error"), result.stderr[:300]))
        self.assertIs(response["productionApproved"], False)
        if success:
            self.assertEqual(result.returncode, 0)
            return response["data"]
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(response["error"])
        self.assertNotIn("No such command", response["error"])
        self.assertFalse(response.get("data"))

    def export(self, number, success=True):
        existing = snapshot(self.out) if self.out.exists() else None
        data = self.cli("marker-page-cad", self.job, "--page", number, "--out", self.out, success=success)
        if not success:
            self.assertEqual(snapshot(self.out) if self.out.exists() else None, existing)
            return
        layout = self.marker["layouts"][number - 1]
        cad = self.out / "pafta.tcad"
        self.assertTrue(Path(data["tcad"]).is_absolute())
        self.assertEqual(Path(data["tcad"]), cad)
        self.assertTrue(cad.is_file())
        for key in ("material", "widthMm", "lengthMm"):
            self.assertEqual(data[key], layout[key])
        self.assertEqual(data["page"], number)
        self.assertEqual(data["quantity"], len(layout["pieces"]))
        self.assertIs(data["productionApproved"], False)
        self.assertIs(data["deviceSent"], False)
        reopened = self.cli("inspect", cad, "--coordinates")
        self.assertEqual((reopened["format"], reopened["units"]), ("tcad", "mm"))
        self.assertEqual(reopened["closedCount"], len(layout["pieces"]))
        self.assertEqual(reopened["fileHash"], digest(cad))
        self.verify_geometry(layout, reopened["pieces"], read(cad)[1]["Pieces"])

    def verify_geometry(self, page, paths, raw):
        width, height = page["widthMm"], page["lengthMm"]
        self.assertEqual(page["plotUnitsPerMm"], 40)
        plt = self.job / page["plt"]
        self.assertEqual(digest(plt), page["pltSha256"])
        actual = hpgl_paths(plt)
        self.assertEqual(actual.total(), page["paths"])
        review = read(self.job / "review.json")
        self.assertEqual(digest(self.job / "review.tcad"), review["reviewSha256"])
        templates = {p["Id"]: p for p in read(self.job / "review.tcad")[1]["Pieces"] if p["Closed"]}
        by_id = {p["Id"]: p for p in raw}
        self.assertEqual(len(by_id), len(paths))
        cuts = {p["id"]: p for p in paths if p["role"] == "Kesim"}
        self.assertEqual(set(cuts), {p["copyId"] for p in page["pieces"]})
        helpers = Counter()
        for line in paths:
            if line["id"] not in cuts:
                self.assertEqual(line["role"], "Yardımcı")
                self.assertIs(line["closed"], False)
                helpers[path_key(line["xy"])] += 1

        def plot(points):
            return tuple((round(40*x), round(40*(height-y))) for x, y in points)

        # Border is the entire sheet, not the bounding rectangle of the pieces.
        corners = [(0, 0), (width, 0), (width, height), (0, height)]
        frame = Counter(frozenset((p, q)) for p, q in zip(corners, corners[1:] + corners[:1]))
        for line in list(helpers):
            if all(q in corners for q in line):
                for a, b in zip(line, line[1:]):
                    frame[frozenset((a, b))] -= helpers[line]
                del helpers[line]
        self.assertTrue(all(n == 0 for n in frame.values()), frame)

        for copy in page["pieces"]:
            line = cuts[copy["copyId"]]
            self.assertIs(line["closed"], True)
            self.assertEqual((line["material"], line["size"], line["quantity"]),
                             (page["material"], "36", 1))
            self.assertEqual(line["xy"], copy["cut"][:-1])
            self.assertEqual(line["grainXY"], copy["grain"])
            source = templates[copy["sourceId"]]
            indices = [m["VertexIndex"] for m in source.get("Notches", [])]
            self.assertEqual(len(indices), copy["notches"])
            self.assertEqual(line.get("notchIndices") or [], indices)
            for mark in by_id[line["id"]].get("Notches", []):
                self.assertEqual(mark["Position"], by_id[line["id"]]["Points"][mark["VertexIndex"]])
            actual[plot(line["xy"] + [line["xy"][0]])] -= 1
            if not helpers[path_key(copy["grain"])]:
                actual[plot(line["grainXY"])] -= 1
            if copy["fold"]:
                fold = path_key(copy["fold"])
                self.assertEqual(helpers[fold] + helpers[fold[::-1]], 1)
                helpers[fold if helpers[fold] else fold[::-1]] -= 1
            for mark in copy["marks"]:
                coords = path_key(mark["path"])
                if not mark.get("plot", True) or mark.get("copyScope") == "wearer-left-only":
                    self.assertEqual(helpers[coords] + helpers[coords[::-1]], 0)
                else:
                    self.assertGreater(helpers[coords], 0)
        for line, count in helpers.items():
            actual[plot(line)] -= count
        self.assertFalse(+actual or -actual, "CAD and PLT contain different or missing print strokes")

    def test_mirrored_panels_and_unprinted_left_only_locations(self):
        self.fixture()
        pieces = self.marker["layouts"][0]["pieces"]
        self.assertEqual(Counter(p["mirror"] for p in pieces), {True: 2, False: 2})
        self.assertTrue(any(m.get("copyScope") == "wearer-left-only" and m.get("plot") is False
                            for p in pieces for m in p["marks"]))
        self.export(1)

    def test_second_material_only_and_occupied_output(self):
        self.fixture()
        self.assertNotEqual(*[p["material"] for p in self.marker["layouts"]])
        self.export(2)
        self.export(1, success=False)

    def test_real_fold_and_visible_dart(self):
        self.fixture(SKIRTS)
        front, = self.marker["layouts"][0]["pieces"]
        self.assertTrue(front["fold"])
        self.assertTrue(front["marks"])
        self.export(1)

    def test_invalid_one_based_page(self):
        self.fixture()
        for n in (0, 3):
            with self.subTest(page=n):
                self.export(n, success=False)

    def test_changed_source_cad_even_if_local_hashes_were_refreshed(self):
        self.fixture()
        cad = self.job / "review.tcad"
        document = read(cad)
        next(p for p in document[1]["Pieces"] if p["Closed"])["Points"][0]["X"] += 3
        save(cad, document)
        meta = self.job / "review.json"
        review = read(meta)
        review["reviewSha256"] = digest(cad)
        save(meta, review)
        self.marker["reviewMetadataSha256"] = digest(meta)
        save(self.job / "marker.json", self.marker)
        self.export(1, success=False)

    def test_moved_cut_vertex_with_unchanged_print(self):
        self.fixture()
        self.marker["layouts"][0]["pieces"][0]["cut"][8][0] += 3
        save(self.job / "marker.json", self.marker)
        self.export(1, success=False)

    def test_shifted_label_in_actual_plot_even_with_updated_digest(self):
        self.fixture()
        page = self.marker["layouts"][0]
        path = self.job / page["plt"]
        tokens = path.read_text("ascii").split(";")
        self.assertTrue(tokens[4].startswith("PD"))
        x, y = tokens[4][2:].split(",")
        tokens[4] = f"PD{int(x)+40},{y}"
        path.write_bytes(";".join(tokens).encode("ascii"))
        page["pltSha256"] = digest(path)
        save(self.job / "marker.json", self.marker)
        self.export(1, success=False)


if __name__ == "__main__":
    unittest.main()
