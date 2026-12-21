"""Acceptance against real marker output. Every edit stays in a private copy."""
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agent-harness"))
from cli_anything.sartoria import BASE, marker_quality, settings

SAMPLES = Path(os.environ.get("SARTORIA_QUALITY_SAMPLES", ROOT.parents[1] / "work/photo-journey"))


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf8")
    return digest(path)


def series_path():
    explicit = os.environ.get("SARTORIA_TEST_SERIES")
    if explicit:
        path = Path(explicit).resolve()
        return path / "series.json" if path.is_dir() else path
    for pattern in ("wpf*/*/series.json", "*/jobs/*/series.json", "*/*/series.json", "*/series.json"):
        for path in sorted(SAMPLES.glob(pattern), reverse=True):
            if (read(path).get("sizes") == [36, 38]
                    and all((path.parent / f"EUR-{n}" / "marker.json").is_file() for n in (36, 38))):
                return path
    return None


def renew(folder, job, review, *changed):
    """Refresh the whole hash chain. A stale digest must not explain a geometry failure."""
    if changed:
        record = read(folder / "kayit.json")
        for name in changed:
            stamp = digest(folder / name)
            job["sources"][name] = record["files"][name] = review["sha256"][name.split(".")[-1]] = stamp
        job["sources"]["kayit.json"] = review["manifestSha256"] = save(folder / "kayit.json", record)
    review["reviewSha256"] = digest(folder / "review.tcad")
    job["reviewMetadataSha256"] = save(folder / "review.json", review)
    save(folder / "marker.json", job)


class MarkerOutputTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="çıktı ", dir=ROOT)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def fixture(self):
        source = SAMPLES / "runA-1088"
        if not (source / "marker.json").is_file():
            series = series_path()
            if series is None:
                self.skipTest("Provide SARTORIA_QUALITY_SAMPLES or a two-size trouser series")
            source = series.parent / "EUR-36"
        self.folder = shutil.copytree(source, self.root / "job")
        self.job = read(self.folder / "marker.json")
        self.review = read(self.folder / "review.json")
        # Earlier archived jobs predate the outer metadata stamp.
        self.job.setdefault("reviewMetadataSha256", digest(self.folder / "review.json"))
        self.assertEqual(self.job["model"], "olcupantolon")
        self.pieces = {(p["code"], p["copy"]): p for page in self.job["layouts"]
                       for p in page["pieces"] if p["set"] == 1}
        result = self.report()
        self.assertEqual([k for k,v in result.items() if v == "failed"], [])
        self.assertEqual(result["inventory"], "pass")
        self.assertEqual(result["export"], "pass")

    def report(self):
        save(self.folder / "marker.json", self.job)
        report = marker_quality.build_report(self.job, self.folder)
        self.assertIs(report["productionApproved"], False)
        self.assertEqual(len(report["checks"]), 13)
        return {c["id"]: c["status"] for c in report["checks"]}

    def rejected(self, *checks):
        try:
            result = self.report()
        except ValueError:
            return
        self.assertTrue(any(result[key] == "failed" for key in checks),
                        f"Expected rejection or a measured failure in {checks}, got {result}")

    def test_source_identity_swap_preserves_all_totals(self):
        self.fixture()
        front, back = self.pieces["M01", 1], self.pieces["M02", 1]
        self.assertNotEqual(front["sourceId"], back["sourceId"])
        front["sourceId"], back["sourceId"] = back["sourceId"], front["sourceId"]
        self.rejected("inventory")

    def test_mirrored_copy_identity_swap_still_has_unique_ids(self):
        self.fixture()
        a, b = self.pieces["M01", 1], self.pieces["M01", 2]
        self.assertNotEqual(a["mirror"], b["mirror"])
        self.assertNotEqual(a["copyId"], b["copyId"])
        a["copyId"], b["copyId"] = b["copyId"], a["copyId"]
        self.rejected("inventory")

    def test_correct_instance_uuid_from_another_set_is_wrong(self):
        self.fixture()
        piece = self.pieces["M01", 1]
        row = next(r for r in self.review["pieces"] if r["tcadId"] == piece["sourceId"])
        instance = next(c for c in row["copies"] if c["number"] == piece["copy"])
        namespace = uuid.UUID(instance["id"])
        self.assertEqual(piece["copyId"], str(uuid.uuid5(namespace, "1")))
        other_set = self.job["sets"] + 1
        piece["copyId"] = str(uuid.uuid5(namespace, str(other_set)))
        self.rejected("inventory")

    def remove_plt_path(self, piece, points):
        page = next(page for page in self.job["layouts"] if any(p is piece for p in page["pieces"]))
        path = self.folder / page["plt"]
        # Decode the physical page origin independently of the producer.
        token = "".join(("PD" if i else "PU") + f"{round(x*40)},{round((page['lengthMm']-y)*40)};"
                        for i,(x,y) in enumerate(points)) + "PU;"
        raw = path.read_text(encoding="ascii")
        self.assertEqual(raw.count(token), 1)
        path.write_text(raw.replace(token, "", 1), encoding="ascii")
        page["paths"] -= 1
        page["pltSha256"] = digest(path)

    def test_plt_must_contain_the_required_dart_even_with_a_new_digest(self):
        self.fixture()
        p = self.pieces["M01", 1]
        dart = next(m for m in p["marks"] if m["role"] == "dart")
        self.assertTrue(dart.get("plot", True))
        self.remove_plt_path(p, dart["path"])
        self.rejected("design", "export")

    def test_layout_cannot_silence_a_required_source_mark(self):
        self.fixture()
        p = self.pieces["M01", 1]
        dart = next(m for m in p["marks"] if m["role"] == "dart")
        src = next(t for t in read(self.folder / "kalip.json")["pieces"] if t["id"] == p["code"])
        original = next(m for m in src["marks"] if m["role"] == "dart")
        self.assertTrue(original.get("plot", True))
        self.assertIsNone(original.get("copyScope"))
        dart["plot"] = False
        self.remove_plt_path(p, dart["path"])
        self.rejected("design", "export")

    def test_plt_grain_is_a_real_stroke_not_just_layout_coordinates(self):
        self.fixture()
        p = self.pieces["M02", 2]
        self.remove_plt_path(p, p["grain"])
        self.rejected("design", "export", "fold")

    def test_dxf_cut_moved_with_updated_source_and_manifest_hashes(self):
        self.fixture()
        path = self.folder / "kalip.dxf"
        lines = path.read_bytes().splitlines(keepends=True)
        # Change only the first X value on a CUT polyline. Preserve DXF group
        # codes, vertex counts, closure flags and line endings.
        first = next(i for i in range(0, len(lines)-1, 2)
                     if lines[i].strip() == b"0" and lines[i+1].strip() == b"LWPOLYLINE")
        layer = next(i for i in range(first+2, len(lines), 2) if lines[i].strip() == b"8")
        self.assertEqual(lines[layer+1].strip(), b"CUT")
        pos = next(i for i in range(layer+2, len(lines), 2) if lines[i].strip() == b"10") + 1
        old = lines[pos].strip()
        lines[pos] = lines[pos].replace(old, str(float(old)+3).encode("ascii"))
        path.write_bytes(b"".join(lines))
        renew(self.folder, self.job, self.review, path.name)
        self.rejected("export", "design")

    def test_tcad_cut_moved_with_updated_review_hashes(self):
        self.fixture()
        path = self.folder / "review.tcad"
        document = read(path)
        piece = self.pieces["M01", 1]
        cut = next(p for p in document[1]["Pieces"] if p["Id"] == piece["sourceId"])
        self.assertIs(cut["Closed"], True)
        cut["Points"][0]["X"] += 3
        save(path, document)
        renew(self.folder, self.job, self.review)
        self.rejected("export", "design", "inventory")

    def test_pdf_shifted_vectors_with_original_page_size_and_updated_digest(self):
        self.fixture()
        lib = BASE / "runtime" / "pdf-site"
        if lib.is_dir() and str(lib) not in sys.path:
            sys.path.insert(0, str(lib))
            self.addCleanup(sys.path.remove, str(lib))
        import pymupdf as fitz
        path = self.folder / "pastal.pdf"
        with fitz.open(path) as doc:
            page = doc[0]
            bounds = page.rect
            original = max(page.get_drawings(), key=lambda d: len(d["items"]))["rect"].x0
            page.clean_contents()
            stream, = page.get_contents()
            doc.update_stream(stream, b"q\n1 0 0 1 10 0 cm\n" + doc.xref_stream(stream) + b"\nQ\n")
            raw = doc.tobytes(deflate=True)
        path.write_bytes(raw)
        with fitz.open(path) as doc:
            self.assertEqual(doc[0].rect, bounds)
            moved = max(doc[0].get_drawings(), key=lambda d: len(d["items"]))["rect"].x0
            self.assertAlmostEqual(moved-original, 10, delta=.01)
        self.job["pdfSha256"] = digest(path)
        self.rejected("export", "design")

    @unittest.skipUnless(settings.CONFIGURED, "Set SARTORIA_WORKSPACE for the approved EUR table")
    def test_relabelled_series_cannot_reuse_the_same_contour_from_another_start(self):
        path = series_path()
        if path is None:
            self.skipTest("Provide SARTORIA_TEST_SERIES with EUR 36 and 38")
        jobs = read(path)["jobs"]
        self.assertEqual([job["size"] for job in jobs], [36, 38])
        for job in jobs:
            name = f"EUR-{job['size']}"
            folder = shutil.copytree(path.parent / name, self.root / name)
            job["folder"] = str(folder)
            job["files"] = {k: str(folder / Path(v).name) for k,v in job["files"].items()}
            job["plotFiles"] = [str(folder / Path(v).name) for v in job["plotFiles"]]
        self.assertEqual(marker_quality.series_evidence(jobs)["uniqueGeometry"], 2)

        small = read(self.root / "EUR-36/kalip.json")
        by_id = {p["id"]: p for p in small["pieces"]}
        large = self.root / "EUR-38"
        originals = {name: read(large / name) for name in
                     ("kalip.json", "review.json", "review.tcad", "marker.json")}
        for key in ("net", "cut"):
            for offset in (0, 1):
                with self.subTest(path=key, start=offset):
                    data = copy.deepcopy(originals)
                    pattern, review = data["kalip.json"], data["review.json"]
                    cad = {p["Id"]: p for p in data["review.tcad"][1]["Pieces"]}
                    for row in review["pieces"]:
                        p = pattern["pieces"][row["sourceIndex"]]
                        self.assertEqual(row["id"], p["id"])
                        original = by_id[p["id"]][key]
                        self.assertEqual(original[0], original[-1])
                        ring = original[:-1]
                        ring = ring[offset:] + ring[:offset]
                        p[key] = ring + [ring[0]]
                        # Also change the CAD geometry. Otherwise the existing
                        # point-by-point source comparison alone catches this.
                        if key == "net":
                            shape, = [cad[k] for k in row["helperIds"] if cad[k]["Name"] == p["id"]+" · NET"]
                        else:
                            shape = cad[row["tcadId"]]
                        dx, dy = row["translationMm"]
                        shape["Points"] = [{"X": x+dx, "Y": y+dy}
                                           for x,y in (ring if shape["Closed"] else p[key])]
                    save(large / "kalip.json", pattern)
                    save(large / "review.tcad", data["review.tcad"])
                    renew(large, data["marker.json"], review, "kalip.json")
                    with self.assertRaises(ValueError):
                        marker_quality.series_evidence(jobs)


if __name__ == "__main__":
    unittest.main()
