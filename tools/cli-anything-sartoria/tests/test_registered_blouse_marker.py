"""Public CLI acceptance for the registered red lace blouse, EUR 36."""
from collections import Counter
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
PHOTO_SHA = "c630c1f0ab699eea714ba52fd9f61be4b22865e6f3c4800a960d63042e45877a"
COUNTS = {"B01":2, "B02":1, "S01":2, "L01":2, "L02":1, "T01":4, "C01":2}
CHECKS = ("design", "body", "fabric-ease", "closure", "seams-notches", "fold",
          "allowance", "all-sizes", "inventory", "labels", "export", "plotter", "fit")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def photo_source():
    override = os.environ.get("SARTORIA_TEST_BLOUSE_PHOTO")
    if override:
        return Path(override).resolve()
    workspace = os.environ.get("SARTORIA_WORKSPACE")
    config = ROOT / "runtime/workspace.txt"
    if not workspace and config.is_file():
        workspace = config.read_text(encoding="utf-8-sig").strip()
    if not workspace:
        raise unittest.SkipTest("Set SARTORIA_WORKSPACE or SARTORIA_TEST_BLOUSE_PHOTO")
    registry = Path(workspace) / "work/kalip-ustalik/foto-kaynak/baglar.json"
    item, = [r for r in read(registry)["items"] if r["kinds"] == ["bluz"]]
    if item["sha256"] != PHOTO_SHA:
        raise AssertionError("Expected the registered red blouse photograph")
    return Path(item["path"]).resolve()


def transfer(piece, src, point):
    """Transfer a source position independently of the CLI's placement code."""
    a,b = (complex(*p) for p in src["grain"])
    start,end = (complex(*p) for p in piece["grain"])
    vector = (complex(*point)-a) * (end-start)/(b-a)
    return start + (-vector.conjugate() if piece["mirror"] else vector)


def inside(x, y, ring):
    return sum((b > y) != (v > y) and x < a+(y-b)*(u-a)/(v-b)
               for (a,b),(u,v) in zip(ring,ring[1:])) % 2 == 1


class RegisteredBlouseTests(unittest.TestCase):
    def paths(self, plot, page):
        commands = plot.read_text("ascii").split(";")
        self.assertEqual(commands[:3], ["IN","SP1","PA"])
        self.assertEqual(commands[-2:], ["SP0",""])
        result, path = [], []
        for command in commands[3:-2]:
            if command == "PU":
                self.assertGreaterEqual(len(path), 2)
                result.append(tuple(path))
                path = []
                continue
            self.assertEqual(command[:2], "PD" if path else "PU")
            x, y = map(int, command[2:].split(","))
            self.assertTrue(0 <= x <= 40*page["widthMm"] and 0 <= y <= 40*page["lengthMm"])
            path.append((x,y))
        self.assertFalse(path)
        self.assertEqual(len(result), page["paths"])
        return result

    def check_front_text(self, paths, piece, anchor, height):
        # Recover strokes straight from HPGL in page coordinates (y down).
        # The O has two separate diaeresis strokes. The N is on its right
        # with a descending diagonal, including on the mirrored sleeve.
        nearby = []
        for path in paths:
            for first, second in zip(path, path[1:]):
                a,b = [(x, height*40-y) for x,y in (first,second)]
                if math.dist(a, (anchor.real*40,anchor.imag*40)) <= 14*40:
                    nearby.append((a,b))
        glyph = [((0,-1.1),(0,-.8)), ((2,-1.1),(2,-.8)),
                 ((0,0),(2,0)), ((2,0),(2,4)), ((2,4),(0,4)), ((0,4),(0,0)),
                 ((3.5,4),(3.5,0)), ((3.5,0),(5.5,4)), ((5.5,4),(5.5,0))]
        found = []
        for (x,y),(right,bottom) in nearby:
            if bottom != y or right <= x:
                continue
            unit = (right-x)/2
            if not 3*40 <= 4*unit <= 8*40:
                continue

            def matches(actual, expected):
                # Scale and origin are recovered from rounded plot endpoints.
                return abs(actual[0]-x-unit*expected[0]) <= 2 and abs(actual[1]-y-unit*expected[1]) <= 2

            if all(any(matches(a,p) and matches(b,q) for a,b in nearby) for p,q in glyph):
                found.append((x,y,unit))
        self.assertEqual(len(found), 1, f"Expected one readable ÖN on S01 copy {piece['copy']}")
        x,y,unit = found[0]
        for dx in (0,5.5):
            for dy in (-1.1,4):
                self.assertTrue(inside((x+dx*unit)/40, (y+dy*unit)/40, piece["cut"]))

    def check_page(self, folder, page, source, observed):
        self.assertFalse(page["fold"])
        self.assertEqual(page["widthMm"], 1500)
        self.assertEqual(page["plotUnitsPerMm"], 40)
        plot = (folder / page["plt"]).resolve()
        self.assertEqual(plot.parent, folder)
        self.assertEqual(digest(plot), page["pltSha256"])
        paths = self.paths(plot, page)
        contours = Counter(line for line in paths if len(line) >= 4 and line[0] == line[-1])
        height = page["lengthMm"]

        def units(points):
            return tuple((round(40*x), round(40*(height-y))) for x,y in points)

        for piece in page["pieces"]:
            code, number = piece["code"], piece["copy"]
            src = source[code]
            observed.append((code,number,piece["set"],piece["copyId"]))
            self.assertEqual(page["material"], "Dantel" if code in ("L01","L02") else "Dokuma")
            self.assertEqual(piece["material"], page["material"])
            self.assertEqual(src["material"], page["material"])
            self.assertFalse(piece["fold"])
            self.assertIs(piece["mirror"], code in ("B01","S01","L01") and number == 2)
            (x,y),(u,v) = piece["grain"]
            self.assertAlmostEqual(x,u,delta=1e-6)
            self.assertAlmostEqual(v-y,math.dist(*src["grain"]),delta=1e-6)
            self.assertIn(units(piece["grain"]), paths)
            for point, actual in zip(src["cut"], piece["cut"], strict=True):
                self.assertLessEqual(abs(transfer(piece,src,point)-complex(*actual)), 1e-6)
            ring = units(piece["cut"])
            self.assertEqual(contours[ring], 1, (code,number))
            contours[ring] -= 1
            if code == "T01":
                # Use the real longest plotted edge, not the grain metadata.
                a,b = max(zip(ring,ring[1:]), key=lambda pair: math.dist(*pair))
                self.assertAlmostEqual(abs(b[0]-a[0]), abs(b[1]-a[1]), delta=2)
                self.assertAlmostEqual(math.dist(a,b)/40, 370, delta=.04)
            for mark in src["marks"]:
                transformed = [transfer(piece,src,p) for p in mark["points"]]
                if mark.get("text"):
                    self.assertEqual((code,mark["text"]), ("S01","ÖN"))
                    self.check_front_text(paths,piece,transformed[0],height)
                else:
                    expected = units([(z.real,z.imag) for z in transformed])
                    self.assertEqual(paths.count(expected)+paths.count(expected[::-1]), 1,
                                     (code, number, mark["role"]))
        self.assertFalse(+contours)
        return plot

    def test_registered_red_blouse_produces_two_materials_and_readable_sleeves(self):
        photo = photo_source()
        self.assertEqual(digest(photo), PHOTO_SHA)
        temp = tempfile.TemporaryDirectory(prefix="kırmızı bluz ", dir=ROOT)
        self.addCleanup(temp.cleanup)
        out = Path(temp.name).resolve() / "yeni pastal"
        args = [sys.executable, "-B", "-X", "utf8", "-m", "cli_anything.sartoria",
                "--json", "photo-marker", str(photo), "--size", "36", "--length-mm", "700",
                "--width-mm", "1500", "--sets", "1", "--out", str(out)]
        try:
            result = subprocess.run(args, cwd=ROOT / "agent-harness", capture_output=True,
                                    check=False, timeout=240)
        finally:
            self.assertEqual(digest(photo), PHOTO_SHA)
        self.assertEqual(result.returncode, 0, (result.stdout[:500],result.stderr[:500]))
        reply = json.loads(result.stdout)
        self.assertIs(reply["ok"], True)
        self.assertIs(reply["productionApproved"], False)
        data = reply["data"]
        self.assertEqual(Path(data["folder"]).resolve(), out)
        files = {name:Path(data["files"][name]).resolve()
                 for name in ("pdf","mobile","plt","preview","dxf","tcad","report")}
        self.assertEqual(len(set(files.values())), len(files))
        for path in files.values():
            self.assertIn(out, path.parents)
            self.assertGreater(path.stat().st_size, 0)
        self.assertEqual(files["report"], out / "marker.json")
        marker = read(files["report"])
        for job in (data,marker):
            self.assertEqual((job["model"],job["size"],job["lengthMm"]), ("bluz",36,700))
            self.assertEqual((job["templates"],job["quantity"],job["sets"]), (7,14,1))
            self.assertEqual(job["photoSha256"], PHOTO_SHA)
            self.assertIs(job["productionApproved"], False)
            self.assertIs(job["deviceSent"], False)
        self.assertIs(marker["physicalFit"], False)
        for key, field in (("pdf","pdfSha256"), ("mobile","mobileSha256"), ("preview","previewSha256")):
            self.assertEqual(digest(files[key]), marker[field])
        for name in ("pdf","mobile"):
            self.assertTrue(files[name].read_bytes().startswith(b"%PDF-"))
        self.assertTrue(files["preview"].read_bytes().startswith(b"\x89PNG"))
        self.assertEqual(digest(files["dxf"]), marker["sources"]["kalip.dxf"])
        self.assertIn(b"ENTITIES", files["dxf"].read_bytes())
        tcad = [p for p in read(files["tcad"])[1]["Pieces"] if p["Closed"]]
        self.assertEqual(len(tcad), 7)
        self.assertEqual(sum(p["Metadata"]["Quantity"] for p in tcad), 14)
        self.assertEqual(digest(out / "kalip.json"), marker["sources"]["kalip.json"])
        pattern = read(out / "kalip.json")
        self.assertEqual(pattern["body"], dict(eur=36,bustCm=84,waistCm=68,hipCm=92))
        self.assertEqual(pattern["params"]["lengthMm"], 700)
        self.assertEqual(pattern["totals"]["foldPieces"], [])
        source = {p["id"]:p for p in pattern["pieces"]}
        self.assertEqual({code:p["quantity"] for code,p in source.items()}, COUNTS)
        self.assertEqual([m.get("text") for m in source["S01"]["marks"] if m.get("text")], ["ÖN"])
        self.assertCountEqual([m["role"] for m in source["S01"]["marks"]], ["ÖN","Kanal ortası"])
        self.assertCountEqual([m["role"] for m in source["L01"]["marks"]], ["Bağ yeri","Bağ yeri"])
        self.assertEqual({p["material"] for p in marker["layouts"]}, {"Dokuma","Dantel"})
        observed = []
        plots = [self.check_page(out,p,source,observed) for p in marker["layouts"]]
        self.assertEqual(len(set(plots)), len(plots))
        self.assertEqual(plots, [Path(p).resolve() for p in data["plotFiles"]])
        self.assertEqual(plots[0], files["plt"])
        self.assertEqual(len({uid for _,_,_,uid in observed}), 14)
        self.assertCountEqual([(code,n,s) for code,n,s,_ in observed],
                              [(code,n,1) for code,count in COUNTS.items() for n in range(1,count+1)])
        audit = marker["quality"]
        self.assertIs(audit["productionApproved"], False)
        self.assertEqual(tuple(row["id"] for row in audit["checks"]), CHECKS)
        states = {r["id"]:r["status"] for r in audit["checks"]}
        self.assertTrue(all(r["name"] and r["message"] for r in audit["checks"]))
        self.assertLessEqual(set(states.values()), {"pass","blocked","not_run"})
        self.assertEqual(Counter(states.values()), Counter(audit["counts"]))
        for key in ("design","all-sizes","plotter","fit"):
            self.assertIn(states[key], ("blocked","not_run"), key)
        for key in ("body","inventory","export"):
            self.assertEqual(states[key], "pass", key)


if __name__ == "__main__":
    unittest.main()
