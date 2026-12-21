"""Run with python -I -B scripts/TestHandoffPdf.py. No files or external programs."""
import importlib.util
from pathlib import Path
import struct
import unittest
import zlib


spec = importlib.util.spec_from_file_location("handoff", Path(__file__).with_name("TestWorkshopHandoff.py"))
handoff = importlib.util.module_from_spec(spec)
spec.loader.exec_module(handoff)


def pdf(packed, *, extra=b"", adjustment=0, terminator=b"\nendstream"):
    objects = [
        b"<</Type/Catalog/Pages 2 0 R" + extra + b">>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 10 10]/Contents 4 0 R>>",
        b"<</Length %d/Filter/FlateDecode>>\nstream\n" % (len(packed) + adjustment) + packed + terminator,
    ]
    raw = bytearray(b"%PDF-1.7\n")
    xref = bytearray(b"xref\n0 5\n0000000000 65535 f \n")
    for number, obj in enumerate(objects, 1):
        xref.extend(b"%010d 00000 n \n" % len(raw))
        raw.extend(b"%d 0 obj\n" % number + obj + b"\nendobj\n")
    xref.extend(b"trailer\n<</Size 5/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % len(raw))
    return bytes(raw + xref)


class PdfAcceptance(unittest.TestCase):
    def test_compressed_bytes_are_not_pdf_names_or_delimiters(self):
        # Construct a stored DEFLATE block whose NLEN bytes are '/J' and
        # whose first payload byte is S. The decoded operator is only S.
        length = 0xffff - 0x4a2f
        clear = b"S\n% endstream\n".ljust(length)
        packed = (b"\x78\x01\x01" + struct.pack("<HH", length, 0x4a2f) + clear
                  + struct.pack(">I", zlib.adler32(clear)))
        self.assertIn(b"/JS\n", packed)
        self.assertNotIn(b"/JS", zlib.decompress(packed))
        handoff.check_pdf(pdf(packed))

    def test_real_keys_and_decoded_private_text_still_fail(self):
        for name in (b"/JS(test)", b"/J#53(test)", b"/EmbeddedFiles 1 0 R", b"/Subtype/Image"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                handoff.check_pdf(pdf(zlib.compress(b"q Q"), extra=name))
        for text in (b"BT (user@example.invalid) Tj ET", b"(C:/Users/private)", b"<</JS(test)>>"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                handoff.check_pdf(pdf(zlib.compress(text)))

    def test_exact_length_stream_boundary_and_eof(self):
        data = zlib.compress(b"q Q")
        for bad in (pdf(data, adjustment=-1), pdf(data, adjustment=1), pdf(data + b"x"),
                    pdf(data, terminator=b"\nendstreamX"), pdf(data) + b"trailing"):
            with self.assertRaises(ValueError):
                handoff.check_pdf(bad)


if __name__ == "__main__":
    unittest.main()
