"""The phone proof must be readable independently of the full-scale Windows PDF."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unicodedata
import unittest


ROOT = Path(__file__).resolve().parents[1]
PHOTO = os.environ.get("SARTORIA_TEST_PHOTO")


def normalized(text):
    text = unicodedata.normalize("NFC", text).translate(str.maketrans("İI", "iı")).lower()
    return " ".join(text.split())


@unittest.skipUnless(PHOTO, "Set SARTORIA_TEST_PHOTO to the registered trouser photograph")
class MobilePaperTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="telefon önizlemesi ", dir=ROOT)
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name).resolve() / "paylaşılabilir iş"
        self.photo = Path(PHOTO).resolve()
        self.assertTrue(self.photo.is_file())
        runtime = ROOT / "runtime" / "pdf-site"
        if runtime.is_dir():
            sys.path.insert(0, str(runtime))
            self.addCleanup(sys.path.remove, str(runtime))
        import pymupdf
        self.pdf = pymupdf

    def invoke(self, command, *selection):
        args = [sys.executable, "-B", "-X", "utf8", "-m", "cli_anything.sartoria",
                "--json", command, str(self.photo), *selection, "--length-mm", "1080",
                "--width-mm", "1500", "--sets", "1", "--out", str(self.out)]
        result = subprocess.run(args, cwd=ROOT / "agent-harness", capture_output=True,
                                check=False, timeout=480)
        self.assertEqual(result.returncode, 0, (result.stdout[:500], result.stderr[:500]))
        reply = json.loads(result.stdout)
        self.assertIs(reply["ok"], True)
        self.assertIs(reply["productionApproved"], False)
        self.assertEqual(reply["command"], command)
        return reply["data"]

    def check_mobile(self, job, folder, size):
        proof = Path(job["files"]["mobile"]).resolve()
        self.assertEqual(proof, folder / "telefon.pdf")
        self.assertEqual(Path(job["files"]["pdf"]).resolve(), folder / "pastal.pdf")
        self.assertIs(job["deviceSent"], False)
        self.assertIs(job["productionApproved"], False)
        marker = json.loads((folder / "marker.json").read_bytes())
        self.assertEqual(marker["size"], size)
        names = {row["name"] for row in marker["quality"]["checks"]}
        self.assertEqual(len(names), 13)
        materials = [sheet["material"] for sheet in marker["layouts"]]
        self.assertCountEqual(materials, ["Pantolonluk dokuma", "ana kumaş"])

        pages = []
        with self.pdf.open(proof) as doc:
            self.assertTrue(doc.is_pdf)
            self.assertFalse(doc.needs_pass or doc.is_repaired)
            self.assertEqual(doc.embfile_count(), 0)
            self.assertGreaterEqual(doc.page_count, len(materials))
            for i, page in enumerate(doc):
                self.assertGreater(page.rect.height, page.rect.width, f"Landscape page {i + 1}")
                self.assertFalse(page.get_links(), f"Unexpected link on page {i + 1}")
                text = normalized(page.get_text())
                self.assertIn("önizleme", text, f"Missing preview warning on page {i + 1}")
                self.assertIn("1:1 değildir", text, f"Missing scale warning on page {i + 1}")
                pages.append(text)
            metadata = json.dumps(doc.metadata, ensure_ascii=False)
        self.assertRegex(pages[0], rf"\beur\s*{size}\b")
        text = " ".join(pages)
        for label in materials + sorted(names):
            self.assertIn(normalized(label), text, f"Missing phone label {label}")
        shared = text + "\n" + normalized(metadata)
        self.assertNotRegex(shared, re.compile(r"(?i)[a-z]:[\\/]|file:/{1,3}|\\\\[^\\]+\\|/(?:users|home|tmp)/"))
        for source in (self.photo, folder, ROOT):
            self.assertNotIn(normalized(str(source)), shared)

    def test_phone_proof_is_separate_from_full_scale_paper(self):
        data = self.invoke("photo-marker", "--size", "36")
        self.check_mobile(data, self.out, 36)

    def test_each_size_publishes_its_own_mobile_proof(self):
        series = self.invoke("photo-series", "--sizes", "36,38")
        self.assertEqual([job["size"] for job in series["jobs"]], [36, 38])
        for job in series["jobs"]:
            size = job["size"]
            with self.subTest(size=size):
                self.check_mobile(job, self.out / f"EUR-{size}", size)


if __name__ == "__main__":
    unittest.main()
