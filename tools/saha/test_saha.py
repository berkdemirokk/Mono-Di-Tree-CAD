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
        # Each altered inner line still crosses x=52 mm at y=67 mm.
        intact = [(10, 60)]
        detached = [(9.90, 60.10)]
        for scale, ruler, inner, bar in [
            (1, 50, None, intact), (0.97, 50, None, intact), (1, 48, None, [(10, 58)]),
            (1, 50, [(42, 62)], intact),             # shortened
            (1, 50, [(37, 87)], intact),             # shifted by 5 mm
            (1, 50, [(32.2, 81.8)], intact),         # length outside tolerance
            (1, 50, [(32, 62), (67, 82)], intact),   # gap away from the vertical scan
            (1, 50, None, detached),                 # end ticks do not reach the bar
            (1, 50, None, []),                       # both ticks, no ruler line
            (1, 50, None, [(10, 24), (26, 60)]),     # gap away from the midpoint
            (1, 50, None, [(10, 57)]),               # detached right tick
        ]:
            with self.subTest(scale=scale, ruler=ruler, inner=inner, bar=bar):
                path = self.root / "output.pdf"
                u = 72 / 25.4
                with pdf.open() as doc:
                    page = doc.new_page(width=210*u, height=297*u)
                    for p in json.loads(REFERENCE.read_text(encoding="utf8"))["Pieces"]:
                        if not p["Closed"] and inner is not None:
                            for start, end in inner:
                                page.draw_line((start*u, 67*u), (end*u, 67*u))
                            continue
                        page.draw_polyline([((32+pt["X"])*u*scale, (27+pt["Y"])*u*scale)
                                            for pt in p["Points"]], closePath=p["Closed"])
                    # PatternBriefPDF.swift places the ruler 14 pt below the tile.
                    y = 282*u + 14
                    bottom = y-1.25 if bar == detached else y+3
                    for x in (10, 10+ruler):
                        page.draw_line((x*u, y-3), (x*u, bottom), width=0.7)
                    for start, end in bar:
                        page.draw_line((start*u, y), (end*u, y), width=0.7)
                    doc.save(path)
                if scale == 1 and ruler == 50 and inner is None and bar == intact:
                    check_pdf(path)
                else:
                    with self.assertRaises(ValueError):
                        check_pdf(path)
