"""Exercise real PDF readback for a diagonal bias-strip CUT."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agent-harness"))
from cli_anything.sartoria import paper_output as paper


class BiasPaperTests(unittest.TestCase):
    def test_quad_readback_preserves_individual_edges(self):
        fitz = paper.pdf_runtime()
        points = [(30,10),(85,65),(75,75),(20,20),(30,10)]
        job = {"layouts":[{"widthMm":100, "lengthMm":110}]}
        with fitz.open() as doc:
            page = doc.new_page(width=100*paper.MM,height=110*paper.MM)
            page.draw_polyline([(x*paper.MM,y*paper.MM) for x,y in points])
            raw = doc.tobytes()
        with patch.object(paper, "paths", return_value=[("cut",points)]):
            self.assertLess(paper.verify_pdf(raw,job)[0],.01)
        for invalid in (points[:1]+points[2:3]+points[1:2]+points[3:], points[:2]+[(76,75)]+points[3:]):
            with patch.object(paper, "paths", return_value=[("cut",invalid)]):
                with self.assertRaises(ValueError):
                    paper.verify_pdf(raw,job)

    def test_diagonal_space_reserves_full_label_height(self):
        cut = [(0,0),(100,100),(100,130),(0,30),(0,0)]
        obstruction = [[(24,48),(27,52)]]
        bands = list(paper._free_bands(cut,obstruction,50,2))
        self.assertEqual(bands, [(22,24),(27,48)])
