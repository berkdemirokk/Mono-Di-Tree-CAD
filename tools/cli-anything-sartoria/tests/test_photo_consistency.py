"""Acceptance for saved photo decisions and the straight hem's NET-to-CUT distance.

The arithmetic cases need no UI, photograph, workshop installation or CAD build.
The public-command case also exercises the registered EUR 36 trouser journey.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
HARNESS = ROOT / "agent-harness"
sys.path.insert(0, str(HARNESS))
from cli_anything.sartoria import marker_quality, photo_source

PHOTO = os.environ.get("SARTORIA_TEST_PHOTO")
SHEET = os.environ.get("SARTORIA_TEST_SHEET")


def save(path, value):
    raw = json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf8")
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


def replace_stamp(folder, name, data):
    # Keep the manifest correct. A hash mismatch would not exercise semantics.
    manifest = folder / "kayit.json"
    record = json.loads(manifest.read_bytes())
    record["files"][name] = save(folder / name, data)
    save(manifest, record)


class PhotoConsistencyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="paça kontrol ", dir=ROOT)
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()

    def synthetic_study(self):
        folder = self.folder
        body = dict(eur=36, bustCm=84, waistCm=68, hipCm=92)
        table = folder / "NEW_MODEL_BODY_STANDARD.json"
        table_hash = save(table, dict(id="user-eur-body-20261112", unit="cm",
                                      measurementKind="full-body-circumferences", sizes=[body]))
        identity = ("1"*64, "2"*64, [800,1200])
        classifier = "3"*64
        flags = dict(productionApproved=False, nativeVerified=False, physicalFit=False)
        inputs = dict(lengthMm=1080, flareMm=-42)
        params = dict(inputs, kneeFlatMm=210)
        totals = dict(templates=1, units=2, notches=0, foldPieces=[])
        readings = [.798,.8,.801]
        trace = dict(inputSha256=identity[0], pixelSha256=identity[1], sourceResolution=identity[2],
                     classifierSha256=classifier, choice="auto", kind="pantolon", ratio=.8,
                     modelClass=dict(code="pantolon", score=.12, margin=.04, next="tulum"),
                     legs=[dict(midPx=200, endPx=160, ratio=.8) for _ in range(2)],
                     readings=readings, spread=max(readings)-min(readings), thresholds=[23,25,27],
                     physicalScale=False, units="oran")
        decision = dict(kind="olcupantolon", size=36, row=body, lengthSource="girilen", inputs=inputs,
                        label="Daralan paça", referenceWidthMm=210, geometricProposal=168.,
                        adopted=168, roundedBy=0., unit="mm", bodyFromImage=False,
                        sourcePatternCopied=False, extraDetailsVerified=False, fitApproved=False)
        photo = dict(trace=trace, decision=decision, drawingId="test-36", **flags)
        pattern = dict(kind="olcupantolon", size=36, body=body, units="mm", params=params,
                       studyId="test-36", totals=totals, pieces=[dict(id="M01", quantity=2)], **flags)
        # _verify checks binding. DXF rendering belongs to the public-path test.
        dxf = b"0\nSECTION\n2\nENTITIES\n0\nENDSEC\n0\nEOF\n"
        (folder / "kalip.dxf").write_bytes(dxf)
        files = {"fotograf.json": save(folder / "fotograf.json", photo),
                 "kalip.json": save(folder / "kalip.json", pattern),
                 "kalip.dxf": hashlib.sha256(dxf).hexdigest()}
        save(folder / "kayit.json", dict(kind="olcupantolon", size=36, studyOnly=True, basis="study_only",
             drawingId="test-36", photoSha256=identity[0], options=params, files=files, totals=totals,
             dependencies={str(table):table_hash, "vision_model_quantized.onnx":classifier},
             request=dict(model="olcupantolon", size=36, inputs=inputs), **flags))
        return identity

    def test_saved_trace_and_derived_trouser_decision_agree(self):
        identity = self.synthetic_study()
        original = (self.folder / "fotograf.json").read_bytes()
        with patch.multiple(photo_source.settings, CONFIGURED=True, WORKSPACE=self.folder):
            self.assertEqual(photo_source._verify(self.folder, identity, 36, 1080), self.folder)
            for group, key, changed in (
                ("trace", "ratio", .9),
                ("trace", "readings", [.798,.9,.801]),
                ("trace", "spread", .25),
                ("trace", "classifierSha256", "4"*64),
                ("decision", "adopted", 179),
                ("decision", "geometricProposal", 189.),
                ("decision", "referenceWidthMm", 225),
                ("decision", "roundedBy", 12.),
            ):
                with self.subTest(field=key):
                    photo = json.loads(original)
                    photo[group][key] = changed
                    replace_stamp(self.folder, "fotograf.json", photo)
                    with self.assertRaises(ValueError):
                        photo_source._verify(self.folder, identity, 36, 1080)

    def test_new_readings_and_proposal_cannot_keep_an_old_flare(self):
        identity = self.synthetic_study()
        photo = json.loads((self.folder / "fotograf.json").read_bytes())
        # All readings, the ratio and rounded result agree. 189 - 210 = -21,
        # but the pattern and request still have the previous -42 mm flare.
        photo["trace"].update(ratio=.9, readings=[.9]*3, spread=0.,
                              legs=[dict(midPx=200, endPx=180, ratio=.9) for _ in range(2)])
        photo["decision"].update(geometricProposal=189., adopted=189, roundedBy=0.)
        replace_stamp(self.folder, "fotograf.json", photo)
        with patch.multiple(photo_source.settings, CONFIGURED=True, WORKSPACE=self.folder):
            with self.assertRaises(ValueError):
                photo_source._verify(self.folder, identity, 36, 1080)

    def test_straight_hem_cannot_be_double_its_actual_distance(self):
        # Straight, unnotched 150 mm hem. Midpoint normal from y=200 hits y=230.
        net = [[0,0],[150,0],[150,200],[0,200],[0,0]]
        cut = [[-10,-10],[160,-10],[160,230],[-10,230],[-10,-10]]
        edges = [dict(id=name,points=net[k:k+2],sa=30 if k==2 else 10,turnback=k==2)
                 for k,name in enumerate(("waist","side","hem","inseam"))]
        source = dict(id="M01", method="tam", quantity=1, mirror=False, material="Dokuma",
                      edges=edges, cut=cut, net=net, notches=[], marks=[], grain=[[60,30],[60,170]])
        pattern = dict(kind="olcupantolon",size=36, units="mm", pieces=[source], checks=[],
                       totals=dict(templates=1, units=1, foldPieces=[]))
        placed = dict(code="M01", copy=1, set=1, copyId="single", method="tam", material="Dokuma",
                      mirror=False, cut=[[x+30,y+70] for x,y in cut], grain=[[90,100],[90,240]],
                      fold=[], marks=[], notches=0)
        job = dict(schema=1, model="olcupantolon",size=36,templates=1,quantity=1,sets=1,sources={},
                   layouts=[dict(pieces=[placed],material="Dokuma",fold=False,widthMm=300,lengthMm=500)])
        def check():
            job["sources"]["kalip.json"] = save(self.folder / "kalip.json", pattern)
            report = marker_quality.build_report(job, self.folder)
            return next(c for c in report["checks"] if c["id"] == "allowance")
        clean = check()
        self.assertIn(clean["status"], ("pass","blocked"), clean)
        edges[2]["sa"] = 60
        result = check()
        self.assertEqual(result["status"], "failed", result)

    @unittest.skipUnless(PHOTO and SHEET, "Set SARTORIA_TEST_PHOTO and SARTORIA_TEST_SHEET for public CLI")
    def test_photo_marker_refuses_rehashed_inconsistent_registered_studies(self):
        photo = self.folder / ("ürün"+Path(PHOTO).suffix)
        shutil.copyfile(PHOTO, photo)
        source = self.folder / "numune"
        source.mkdir()
        originals = {name:(Path(SHEET)/name).read_bytes()
                     for name in ("kayit.json","fotograf.json","kalip.json","kalip.dxf")}

        def invoke(case, ok):
            out = self.folder / case
            command = [sys.executable,"-B","-X","utf8","-m","cli_anything.sartoria","--json",
                       "photo-marker",str(photo),"--sheet",str(source),"--size","36",
                       "--length-mm","1080","--width-mm","1500","--sets","1","--out",str(out)]
            proc = subprocess.run(command, cwd=HARNESS, capture_output=True, timeout=120, check=False)
            response = json.loads(proc.stdout)
            self.assertIs(response["ok"], ok, str(response.get("error", "")))
            self.assertIs(response["productionApproved"], False)
            if ok:
                self.assertEqual(proc.returncode, 0)
                self.assertTrue((out / "marker.json").is_file())
            else:
                self.assertNotEqual(proc.returncode, 0)
                self.assertTrue(response["error"])
                self.assertFalse(response.get("data"))
                self.assertFalse(out.exists())

        for case in ("valid", "ratio", "adopted", "pay"):
            with self.subTest(case=case):
                for name,contents in originals.items():
                    (source / name).write_bytes(contents)
                if case == "pay":
                    data = json.loads(originals["kalip.json"])
                    front = next(p for p in data["pieces"] if p["id"] == "M01")
                    hem = next(e for e in front["edges"] if e["id"] == "hem")
                    self.assertEqual(hem["sa"], 30)
                    self.assertAlmostEqual(max(y for x,y in front["cut"])-hem["points"][0][1],30)
                    hem["sa"] = 60
                    replace_stamp(source, "kalip.json", data)
                elif case != "valid":
                    data = json.loads(originals["fotograf.json"])
                    if case == "ratio":
                        data["trace"]["ratio"] += .1
                    else:
                        data["decision"]["adopted"] += 20
                    replace_stamp(source, "fotograf.json", data)
                invoke(case, case == "valid")


if __name__ == "__main__":
    unittest.main()
