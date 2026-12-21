"""The photograph shown to the cutter must have the same orientation and background as analysis."""
import base64
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, PngImagePlugin


ROOT = Path(__file__).resolve().parents[1]


class PhotoPreviewTests(unittest.TestCase):
    def invoke(self, path, success):
        run = subprocess.run([sys.executable, "-B", "-X", "utf8", "-m", "cli_anything.sartoria",
                              "--json", "photo-preview", str(path)],
                             cwd=ROOT / "agent-harness", capture_output=True, timeout=30)
        self.assertEqual(run.returncode == 0, success, (run.stderr + run.stdout)[:250])
        result = json.loads(run.stdout)
        self.assertIs(result["ok"], success)
        self.assertIs(result["productionApproved"], False)
        return result.get("data")

    def test_xmp_and_transparency_match_the_original_orientation(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            source = Path(directory) / "önden ürün.png"
            picture = Image.new("RGBA", (160, 96), (13, 31, 71, 0))
            picture.paste((240, 80, 20, 255), (0, 48, 160, 96))
            info = PngImagePlugin.PngInfo()
            info.add_itxt("XML:com.adobe.xmp", '<rdf:Description tiff:Orientation="6" />')
            picture.save(source, pnginfo=info)
            raw = source.read_bytes()
            data = self.invoke(source, True)
            self.assertEqual(data["sourceSha256"], hashlib.sha256(raw).hexdigest())
            self.assertEqual((data["widthPx"], data["heightPx"]), (96, 160))
            with Image.open(io.BytesIO(base64.b64decode(data["previewPngBase64"], validate=True))) as thumb:
                self.assertEqual((thumb.format, thumb.size), ("PNG", (96, 160)))
                self.assertEqual(thumb.convert("RGB").getpixel((4, 4)), (240, 80, 20))
                self.assertEqual(thumb.convert("RGB").getpixel((91, 4)), (255, 255, 255))
                self.assertNotIn("XML:com.adobe.xmp", thumb.info)
            self.assertEqual(list(Path(directory).iterdir()), [source])
            self.assertEqual(source.read_bytes(), raw)

    def test_large_photo_reports_analysis_size_and_returns_small_preview(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            source = Path(directory) / "boy.png"
            Image.new("RGB", (1700, 102), "green").save(source)
            data = self.invoke(source, True)
            self.assertEqual((data["widthPx"], data["heightPx"]), (1700, 102))
            with Image.open(io.BytesIO(base64.b64decode(data["previewPngBase64"], validate=True))) as thumb:
                self.assertEqual(thumb.size, (850, 51))

    def test_unusable_source_returns_no_preview(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            source = Path(directory) / "bozuk.png"
            source.write_bytes(b"missing image pixels")
            self.assertFalse(self.invoke(source, False))
            Image.new("RGB", (160, 63)).save(source)
            self.assertFalse(self.invoke(source, False))


if __name__ == "__main__":
    unittest.main()
