"""K09 acceptance through the public CLI and its Windows ProjectStorage reader."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from uuid import UUID


HARNESS = Path(__file__).resolve().parents[1] / "agent-harness"
FIRST = "b66d236a-b04b-4211-9aad-9abbfa87ae01"
SECOND = "52d8c1c8-ee99-4ca6-80ae-54728e83cc12"


def piece(name, vertices, closed=True):
    return dict(Name=name, Closed=closed, Points=[dict(X=x, Y=y) for x, y in vertices])


def selection():
    front = piece("Ön", [(0, 0), (72, 0), (60, 90)])
    back = piece("Arka", [(7, 4), (33, 83)], closed=False)
    back.update(Metadata=dict(Role="Kesim", Size="M", Material="Pamuk", Quantity=2),
                Grainline=dict(Start=dict(X=8, Y=9), End=dict(X=8, Y=55), NeedsReview=True))
    return [5, dict(Name="İki parça", Pieces=[front, back])]


def aline(mixed=False):
    panel = piece("Deneme", [(0, 0), (40, 0), (40, 60), (0, 60)])
    panel.update(Id=FIRST, ExperimentalALine=dict(
        Algorithm="A-04.lower-section.experimental.v1", SourceSha256="B" * 64, Side="front"))
    pieces = [panel]
    if mixed:
        plain = piece("Normal", [(80, 0), (107, 0), (87, 30)])
        plain["Id"] = SECOND
        pieces.insert(0, plain)
    return [10, dict(Name="Etek denemesi", Pieces=pieces, GradingRules=[])]


class LegacyCopyTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.source = self.root / "eski çalışma.tcad"
        self.target = self.root / "inceleme kopyası"

    def invoke(self, command, *args, success=True):
        original = self.source.read_bytes()
        try:
            result = subprocess.run(
                [sys.executable, "-m", "cli_anything.sartoria", "--json", command, *map(str, args)],
                cwd=HARNESS, capture_output=True, timeout=90, check=False)
        finally:
            self.assertEqual(self.source.read_bytes(), original, "Legacy source changed")
        info = f"exit={result.returncode}, stderr={result.stderr[:500]!r}"
        try:
            response = json.loads(result.stdout)
        except (ValueError, UnicodeError):
            self.fail(f"Expected one JSON response, got {result.stdout[:500]!r}, {info}")
        self.assertIsInstance(response, dict)
        self.assertIs(response["ok"], success, f"{info} {response.get('error', '')}")
        if not success:
            self.assertNotEqual(result.returncode, 0, info)
            self.assertTrue(response["error"])
            return
        self.assertEqual(result.returncode, 0, info)
        self.assertIs(response["productionApproved"], False)
        return response["data"]

    def write(self, document):
        # Preserve formatting, Unicode and trailing whitespace in the archive too.
        raw = (json.dumps(document, ensure_ascii=False, indent=3) + "\r\n ").encode("utf-8")
        self.source.write_bytes(raw)
        return raw

    def recover(self, document):
        original = self.write(document)
        pieces = document[1]["Pieces"]
        data = self.invoke("recover-copy", self.source, self.target)
        self.assertEqual({p.name for p in self.target.iterdir()},
                         {"review.tcad", "original.tcad", "review.json"})
        self.assertEqual((self.target / "original.tcad").read_bytes(), original)
        report = json.loads((self.target / "review.json").read_bytes())
        for key, expected in (("version", document[0]), ("pieceCount", len(pieces)),
                              ("status", "review_only"),
                              ("sourceSha256", hashlib.sha256(original).hexdigest())):
            self.assertEqual(data[key], expected)
            self.assertEqual(report[key], expected)
        self.assertIs(type(data["version"]), int)
        self.assertIsInstance(data["changes"], list)
        self.assertTrue(data["changes"])
        self.assertEqual(report["changes"], data["changes"])

        review = self.target / "review.tcad"
        copied = review.read_bytes()
        opened = self.invoke("inspect", "--coordinates", review)["pieces"]
        self.assertEqual(review.read_bytes(), copied)
        self.assertEqual(len(opened), len(pieces))
        self.assertEqual(len({UUID(p["id"]) for p in opened}), len(pieces))
        for expected, actual in zip(pieces, opened):
            self.assertEqual(actual["name"], expected["Name"])
            self.assertIs(actual["closed"], expected["Closed"])
            self.assertEqual(actual["xy"], [[p["X"], p["Y"]] for p in expected["Points"]])
            if "Id" in expected:
                self.assertEqual(UUID(actual["id"]), UUID(expected["Id"]))
        return opened

    def test_v5_selection_preserves_open_path_metadata_and_grain(self):
        _, back = self.recover(selection())
        self.assertEqual((back["role"], back["size"], back["material"], back["quantity"]),
                         ("Kesim", "M", "Pamuk", 2))
        self.assertIs(back["grain"], True)
        self.assertIs(back["grainNeedsReview"], True)

    def test_v10_experimental_panel(self):
        self.recover(aline())

    def test_v10_plain_and_experimental_panels_keep_their_ids(self):
        self.recover(aline(mixed=True))

    def test_existing_destination_is_never_reused(self):
        self.write(aline())
        self.target.mkdir()
        self.invoke("recover-copy", self.source, self.target, success=False)
        self.assertEqual(list(self.target.iterdir()), [])
        saved = self.target / "review.tcad"
        saved.write_bytes(b"keep prior work")
        self.invoke("recover-copy", self.source, self.target, success=False)
        self.assertEqual(list(self.target.iterdir()), [saved])
        self.assertEqual(saved.read_bytes(), b"keep prior work")
        self.invoke("recover-copy", self.source, self.source, success=False)

    def reject(self, document):
        self.write(document)
        self.invoke("recover-copy", self.source, self.target, success=False)
        self.assertEqual(list(self.root.iterdir()), [self.source], "Partial recovery left on disk")

    def test_reject_unknown_fields_instead_of_silently_discarding_them(self):
        for level in ("project", "piece", "point", "extension"):
            with self.subTest(level=level):
                document = aline()
                project = document[1]
                panel = project["Pieces"][0]
                node = dict(project=project, piece=panel, point=panel["Points"][0],
                            extension=panel["ExperimentalALine"])[level]
                node["UnrecognizedData"] = 7
                self.reject(document)

    def test_reject_ambiguous_or_partially_missing_ids(self):
        partial = selection()
        partial[1]["Pieces"][0]["Id"] = FIRST
        self.reject(partial)
        duplicate = aline(mixed=True)
        duplicate[1]["Pieces"][0]["Id"] = FIRST
        self.reject(duplicate)

    def test_current_v10_dart_project_is_not_a_legacy_document(self):
        document = aline()
        panel = document[1]["Pieces"][0]
        del panel["ExperimentalALine"]
        panel["Darts"] = [dict(EdgeIndex=0, StartFraction=.35, EndFraction=.65, DepthMm=16)]
        self.write(document)
        self.assertEqual(self.invoke("inspect", self.source)["pieces"][0]["darts"], 1)
        self.reject(document)


if __name__ == "__main__":
    unittest.main()
