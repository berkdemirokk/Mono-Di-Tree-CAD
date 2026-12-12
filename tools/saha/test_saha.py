import json
import tempfile
import unittest
from pathlib import Path
import pymupdf as pdf
from saha import REFERENCE, check_pdf, check_tcad


class Acceptance(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_exchange(self):
        data = json.loads(REFERENCE.read_text(encoding="utf8"))
        path = self.root / "return.tcad"
        data["Pieces"].reverse()
        for p in data["Pieces"]:
            p["Points"].reverse()
        path.write_text(json.dumps(data))
        check_tcad(path)
        for p in data["Pieces"]:
            for point in p["Points"]:
                point["Y"] = 60 - point["Y"]
        path.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            check_tcad(path)

    def test_print(self):
        for scale, ruler in [(1, 50), (0.97, 50), (1, 48)]:
            with self.subTest(scale=scale, ruler=ruler):
                path = self.root / "output.pdf"
                u = 72 / 25.4
                with pdf.open() as doc:
                    page = doc.new_page(width=210*u, height=297*u)
                    for p in json.loads(REFERENCE.read_text(encoding="utf8"))["Pieces"]:
                        page.draw_polyline([((32+pt["X"])*u*scale, (27+pt["Y"])*u*scale)
                                            for pt in p["Points"]], closePath=p["Closed"])
                    for x in (10, 10+ruler):
                        page.draw_line((x*u, 286*u), (x*u, 288*u))
                    doc.save(path)
                if scale == 1 and ruler == 50:
                    check_pdf(path)
                else:
                    with self.assertRaises(ValueError):
                        check_pdf(path)
