"""Read the actual catalog and mm vectors in a newly rendered cutting PDF."""
import copy
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agent-harness"))
from cli_anything.sartoria import mobile_paper, paper_output as paper


# Asymmetric, positioned five-edge CUT. No private pattern or photograph.
CUT = [[30, 75], [147, 83], [162, 145], [143, 183], [32, 168], [30, 75]]
PT_TO_MM = 25.4 / 72


class PrintScalingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fitz = paper.pdf_runtime()
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.folder = Path(temp.name)
        piece = dict(code="D01", name="Ön", copy=1, set=1, cut=copy.deepcopy(CUT),
                     fold=[], grain=[[95, 99], [95, 137]], marks=[])
        sheet = dict(material="Dokuma", fold=False, widthMm=500, lengthMm=430,
                     pieces=[piece], plt="pastal-01.plt")
        cls.job = dict(model="duzetek", lengthMm=650, size=36, sets=1, layouts=[sheet])
        paper.render(cls.folder, cls.job)
        cls.raw = (cls.folder / "pastal.pdf").read_bytes()

    def changed_pdf(self, preferences, *, indirect=False):
        with self.fitz.open(stream=self.raw, filetype="pdf") as doc:
            # A valid-looking preference on a page is irrelevant to the catalog.
            doc.xref_set_key(doc[0].xref, "ViewerPreferences", "<< /PrintScaling /None >>")
            if indirect:
                ref = doc.get_new_xref()
                doc.update_object(ref, preferences)
                preferences = f"{ref} 0 R"
            doc.xref_set_key(doc.pdf_catalog(), "ViewerPreferences", preferences)
            return doc.tobytes(garbage=3, deflate=True)

    @staticmethod
    def scaling(doc):
        # Resolve the active catalog. PDF dictionaries may be direct or indirect.
        return doc.xref_get_key(doc.pdf_catalog(), "ViewerPreferences/PrintScaling")

    def test_new_cutting_pdf_has_a_name_preference(self):
        with self.subTest("job declaration"):
            self.assertEqual(self.job.get("pdfPrintScaling"), "None", "New job omitted its print contract")
        self.assertEqual(hashlib.sha256(self.raw).hexdigest(), self.job["pdfSha256"].lower())
        with self.fitz.open(stream=self.raw, filetype="pdf") as doc:
            self.assertEqual(self.scaling(doc), ("name", "/None"))
        self.assertLess(paper.verify_pdf(self.raw, self.job)[0], .01)

    def test_printed_size_cut_position_and_both_rulers(self):
        with self.fitz.open(stream=self.raw, filetype="pdf") as doc:
            self.assertEqual(len(doc), 1)
            page = doc[0]
            self.assertAlmostEqual(page.rect.width * PT_TO_MM, 500, delta=.01)
            self.assertAlmostEqual(page.rect.height * PT_TO_MM, 430, delta=.01)
            drawings = [d["items"] for d in page.get_drawings()]
            outline, = [items for items in drawings if len(items) == len(CUT) - 1]
            for (op, start, end), a, b in zip(outline, CUT, CUT[1:]):
                self.assertEqual(op, "l")
                for point, target in ((start, a), (end, b)):
                    self.assertAlmostEqual(point.x * PT_TO_MM, target[0], delta=.01)
                    self.assertAlmostEqual(point.y * PT_TO_MM, target[1], delta=.01)
            lines = []
            for items in drawings:
                if len(items) == 1 and items[0][0] == "l":
                    _, a, b = items[0]
                    lines.append((a.x, a.y, b.x, b.y))
            for ruler in ((18, 412, 118, 412), (18, 312, 18, 412)):
                self.assertTrue(any(all(abs(v * PT_TO_MM - target) < .01 for v, target in zip(line, ruler))
                                    for line in lines), f"Missing full-scale control at {ruler}")

    def test_new_contract_validates_catalog_not_page_or_spelling(self):
        current = dict(self.job, pdfPrintScaling="None")
        for indirect in (False, True):
            with self.subTest(indirect=indirect):
                raw = self.changed_pdf("<< /PrintScaling /None >>", indirect=indirect)
                with self.fitz.open(stream=raw, filetype="pdf") as doc:
                    self.assertEqual(self.scaling(doc), ("name", "/None"))
                self.assertLess(paper.verify_pdf(raw, current)[0], .01)
        for label, prefs, indirect in (
            ("no preferences", "null", False),
            ("missing key", "<< /HideToolbar false >>", True),
            ("viewer default", "<< /PrintScaling /AppDefault >>", True),
            ("string instead of name", "<< /PrintScaling (None) >>", False),
            ("wrong dictionary type", "[ /PrintScaling /None ]", False),
        ):
            with self.subTest(label=label):
                with self.assertRaises(ValueError):
                    paper.verify_pdf(self.changed_pdf(prefs, indirect=indirect), current)

    def test_both_new_and_legacy_jobs_still_check_cut_position(self):
        for historic in (True, False):
            with self.subTest(historic=historic):
                job = copy.deepcopy(self.job)
                if historic:
                    job.pop("pdfPrintScaling", None)
                    raw = self.changed_pdf("null")
                else:
                    job["pdfPrintScaling"] = "None"
                    raw = self.changed_pdf("<< /PrintScaling /None >>")
                self.assertLess(paper.verify_pdf(raw, job)[0], .01)
                job["layouts"][0]["pieces"][0]["cut"][1][0] += 2
                with self.assertRaises(ValueError):
                    paper.verify_pdf(raw, job)

    @unittest.skipUnless(os.name == "nt", "Windows Segoe UI is required by the actual phone PDF writer")
    def test_phone_companion_remains_an_unscaled_preview(self):
        job = dict(self.job, pdfPrintScaling="None", quality={"checks": [
            dict(name=f"Denetim {n}", message="Numune bekliyor.", status="blocked") for n in range(1, 14)
        ]})
        path = mobile_paper.make_mobile_pdf(job, self.folder)
        with self.fitz.open(path) as doc:
            self.assertNotEqual(self.scaling(doc), ("name", "/None"))
            for page in doc:
                self.assertIn("1:1 değildir", " ".join(page.get_text().split()))
