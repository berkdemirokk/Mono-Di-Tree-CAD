"""Editable TCAD -> live paper geometry, using protected originals and private edits."""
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
from cli_anything.sartoria import edited_geometry, marker, marker_page


SAMPLES = Path(os.environ.get("SARTORIA_QUALITY_SAMPLES", ROOT.parents[1] / "work/photo-journey"))
BASES = {"M": SAMPLES/"teslim36-pantolon/EUR-36", "D": SAMPLES/"teslim35-etek/EUR-36"}


def read(path):
    return json.loads(path.read_bytes().decode("utf-8-sig"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def move_notch(part):
    notch = part["Notches"][0]
    i = notch["VertexIndex"]
    a, b = part["Points"][i-1], part["Points"][i+1]
    tip = part["Points"][i]
    for field in "XY":
        tip[field] += (tip[field]-(a[field]+b[field])/2)*.04
    notch["Position"] = tip.copy()
    return i


@unittest.skipUnless(all((p/"review.tcad").exists() for p in BASES.values()),
                     "Set SARTORIA_QUALITY_SAMPLES to the R36 photo-journey archive")
class EditedGeometryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = {k: marker_page._inputs(folder, 1) for k, folder in BASES.items()}
        cls.documents = {k: read(folder/"review.tcad") for k, folder in BASES.items()}

    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="tcad-edit-")
        self.addCleanup(scratch.cleanup)
        self.tmp = Path(scratch.name)
        self.saved = self.tmp/"saved.tcad"

    def load(self, kind, doc):
        self.saved.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        stamp = digest(self.saved)
        checked = self.inputs[kind]
        previous = copy.deepcopy(checked)
        try:
            return edited_geometry.read_edited(BASES[kind], self.saved, inputs=checked)
        finally:
            self.assertEqual(stamp, digest(self.saved))
            self.assertEqual(previous, checked)

    def test_wpf_save_as_changes_a_single_real_cut_vertex(self):
        sample = SAMPLES/"installed36-edit/edited-cad"
        if not (sample/"duzeltilmis.tcad").is_file():
            self.skipTest("No installed WPF save-as example")
        folder, = list((sample/"jobs").glob("*"))
        data, rows, proof = edited_geometry.read_edited(folder, sample/"duzeltilmis.tcad")
        source = read(folder/"kalip.json")
        self.assertEqual(proof["changedPieces"], ["M01"])
        self.assertAlmostEqual(data["pieces"][0]["cut"][1][0], source["pieces"][0]["cut"][1][0]+1)
        self.assertEqual(rows["quantity"], 5)

    def test_mirrored_updates_reach_the_real_layout_and_fold_stays_on_edge(self):
        for kind, code, quantity in (("D", "D02", 4), ("M", "M01", 5)):
            with self.subTest(template=code):
                doc = copy.deepcopy(self.documents[kind])
                part = next(p for p in doc[1]["Pieces"] if p["Closed"] and p["Name"].startswith(code))
                index = move_notch(part)
                doc[1]["Pieces"].reverse()  # The stable IDs, not list order, bind the helpers.
                data, rows, proof = self.load(kind, doc)
                self.assertEqual((proof["sourceModel"], proof["sourceSize"]), (data["kind"], 36))
                self.assertEqual(proof["changedPieces"], [code])
                for key, file in (("editedTcadSha256", self.saved),
                                  ("sourceReviewSha256", BASES[kind]/"review.tcad"),
                                  ("sourcePatternSha256", BASES[kind]/"kalip.json")):
                    self.assertEqual(proof[key], digest(file))
                for key in ("netCutVerified", "productionApproved", "physicalFit"):
                    self.assertIs(proof[key], False)
                self.assertNotIn("checks", data)
                src = next(p for p in data["pieces"] if p["id"] == code)
                row = next(p for p in rows["pieces"] if p["id"] == code)
                tip = [part["Points"][index][k]-s for k,s in zip("XY", row["translationMm"])]
                self.assertLess(math.dist(src["cut"][index], tip), 1e-8)
                self.assertEqual(src["notches"][0]["tip"], src["cut"][index])
                self.assertEqual(row["notches"], src["notches"])
                layouts = marker._layouts(data, rows, 1, 1500, self.tmp, self.tmp)
                templates = [p for page in layouts for p in page["pieces"]]
                self.assertEqual(len(templates), quantity)
                self.assertEqual({p["material"] for p in templates},
                                 {p["material"] for p in data["pieces"]})
                pair = [p for p in templates if p["code"] == code]
                self.assertEqual([p["mirror"] for p in pair], [False, True])
                for placed in pair:
                    self.assertAlmostEqual(math.dist(placed["grain"][0], placed["cut"][index]),
                                           math.dist(src["grain"][0], tip), delta=1e-8)
                if kind == "D":
                    folded, = [p for p in templates if p["fold"]]
                    self.assertEqual(folded["code"], "D01")
                    self.assertTrue(all(abs(x-12)<1e-6 for x,_ in folded["fold"]))

    def test_current_net_grain_and_helper_replace_current_geometry_only(self):
        doc = copy.deepcopy(self.documents["M"])
        cut, net, dart, level = doc[1]["Pieces"][:4]
        cut["Grainline"]["Start"]["X"] += 1.
        net["Points"][40]["Y"] += .05
        dart["Points"][1]["Y"] += .25
        level["Points"][0]["X"] += 1.
        data, meta, proof = self.load("M", doc)
        self.assertEqual(proof["changedPieces"], ["M01"])
        src, cur = self.inputs["M"][1]["pieces"][0], data["pieces"][0]
        self.assertAlmostEqual(cur["grain"][0][0]-src["grain"][0][0], 1.)
        self.assertAlmostEqual(cur["net"][40][1]-src["net"][40][1], .05)
        self.assertEqual(cur["edges"][0]["points"][40], cur["net"][40])
        self.assertAlmostEqual(cur["marks"][0]["points"][1][1]-src["marks"][0]["points"][1][1], .25)
        self.assertAlmostEqual(cur["marks"][1]["points"][0][0]-src["marks"][1]["points"][0][0], 1.)
        self.assertEqual(meta["pieces"][0]["marks"], cur["marks"])

    def test_no_change_or_mere_workspace_translation_is_not_a_new_pattern(self):
        doc = copy.deepcopy(self.documents["M"])
        with self.assertRaises(ValueError):
            self.load("M", doc)
        for p in doc[1]["Pieces"]:
            for q in p["Points"] + list(n["Position"] for n in p.get("Notches", [])):
                q["X"] += 23.
            if p["Closed"]:
                for key in ("Start", "End"):
                    p["Grainline"][key]["X"] += 23.
        with self.assertRaises(ValueError):
            self.load("M", doc)

    def test_changed_metadata_broken_topology_and_disconnected_notches_are_rejected(self):
        for bad in ("size", "quantity", "material", "role", "name", "id", "duplicate", "missing",
                    "new_vertex", "lost_notch", "stale_notch", "reversed_v", "cross", "grain",
                    "mirror", "kat", "net", "outside", "unknown"):
            with self.subTest(fault=bad):
                doc = copy.deepcopy(self.documents["D"])
                paths = doc[1]["Pieces"]
                cut, net, fold = paths[:3]
                i = move_notch(cut)
                if bad in ("size", "quantity", "material", "role"):
                    cut["Metadata"][bad.title()] = dict(size="38", quantity=2, material="Astar",
                                                        role="Yardımcı")[bad]
                elif bad == "name":
                    cut["Name"] += " TAM"
                elif bad == "id":
                    net["Id"] = self.documents["M"][1]["Pieces"][1]["Id"]
                elif bad == "duplicate":
                    paths.append(copy.deepcopy(net))
                elif bad == "missing":
                    paths.remove(net)
                elif bad == "new_vertex":
                    net["Points"].insert(2, {"X":55, "Y":22})
                elif bad == "lost_notch":
                    cut["Notches"].pop()
                elif bad == "stale_notch":
                    cut["Notches"][0]["Position"]["Y"] -= .2
                elif bad == "reversed_v":
                    cut["Points"][i]["X"] += 8.
                    cut["Notches"][0]["Position"] = cut["Points"][i].copy()
                elif bad == "cross":
                    cut["Points"][10], cut["Points"][11] = cut["Points"][11], cut["Points"][10]
                elif bad == "grain":
                    g = cut["Grainline"]
                    g["End"], g["Start"] = g["Start"], g["End"]
                elif bad == "mirror":
                    cut["Points"].reverse()
                elif bad == "kat":
                    fold["Points"][0]["X"] += .1
                elif bad == "net":
                    net["Points"][-1]["Y"] += .1
                elif bad == "outside":
                    paths[3]["Points"][1]["X"] -= 1000
                else:
                    cut["Curves"] = [{"unsupported": True}]
                with self.assertRaises(ValueError):
                    self.load("D", doc)


if __name__ == "__main__":
    unittest.main()
