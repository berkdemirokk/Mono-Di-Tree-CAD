"""Combine the two handoff archives into one offline, navigable phone proof."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import NamedTuple
from zipfile import ZipFile


DEFAULT_SITE = Path(__file__).resolve().parents[1] / "tools/cli-anything-sartoria/runtime/pdf-site"
PRIVATE = re.compile(r"(?i)[a-z]:[\\/]|(?:file|https?):|www\.|\\\\|(?:^|\s)/[^\s/]+/")
UNSAFE_ACTION = re.compile(r"/(?:EmbeddedFile|Filespec|JavaScript|Launch|GoToR|GoToE|URI|OpenAction|AA)\b")
INK, TEAL, MINT = (.075, .16, .25), (.02, .38, .35), (.63, .95, .87)
SLATE, WHITE = (.26, .34, .44), (1, 1, 1)


class Entry(NamedTuple):
    folder: str
    model: str
    title: str
    size: int
    sheets: int

    @property
    def label(self):
        return f"{self.title}   EUR {self.size}"


SECTIONS = (
    ("Etek", [Entry(f"Etek/EUR-{n}", "duzetek", "Etek", n, 2) for n in range(32, 63, 2)]),
    ("Pantolon", [Entry(f"Pantolon/EUR-{n}", "olcupantolon", "Pantolon", n, 2) for n in range(32, 63, 2)]),
    ("Kayıtlı modeller", [
        Entry("Bluz", "bluz", "Dantelli bluz", 36, 2),
        Entry("Elbise", "elbise", "Tek omuz elbise", 36, 2),
        Entry("Ceket", "ceket", "Dantel kollu ceket", 36, 6),
        Entry("Klospantolon", "pantolon", "Kloş pantolon", 36, 1),
    ]),
)
CIRCLE = ("Kloş etek", [Entry(f"Klosetek/EUR-{n}", "etek", "Kloş etek", n, 2) for n in (36, 38)])


def _append(fitz, doc, path, entries, circle_series=None):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"{path.name} için yerel bir dosya gerekli.")
    with ZipFile(path) as archive:
        names = archive.namelist()
        if (len(names) != len(set(names)) or
                {n for n in names if n.endswith("/telefon.pdf")} != {f"{e.folder}/telefon.pdf" for e in entries}):
            raise ValueError(f"{path.name} içinde beklenen telefon PDF listesi bulunamadı.")
        for entry in entries:
            raw = archive.read(f"{entry.folder}/telefon.pdf")
            marker = archive.read(f"{entry.folder}/marker.json")
            job = json.loads(marker)
            if entry.model == "etek":
                source = circle_series / f"EUR-{entry.size}"
                if ((source / "marker.json").read_bytes() != marker or
                        (source / "telefon.pdf").read_bytes() != raw or job["lengthMm"] != 680 or
                        sha256((source / "kalip.json").read_bytes()).hexdigest() != job["sources"]["kalip.json"]):
                    raise ValueError(f"{entry.label} Windows serisindeki kayıtla uyuşmuyor.")
            if not (job["schema"] == 1 and job["status"] == "paper_review" and
                    job["model"] == entry.model and job["size"] == entry.size and
                    len(job["layouts"]) == entry.sheets and len(job["quality"]["checks"]) == 13 and
                    all(job[k] is False for k in ("productionApproved", "deviceSent", "physicalFit")) and
                    job["mobileSha256"] == sha256(raw).hexdigest()):
                raise ValueError(f"{entry.label} numune kaydı ve telefon PDF dosyası uyuşmuyor.")
            with fitz.open(stream=raw, filetype="pdf") as src:
                if (src.needs_pass or src.is_repaired or src.embfile_count() or
                        len(src) != entry.sheets + 3):
                    raise ValueError(f"{entry.label} PDF yapısı doğrulanamadı.")
                for i, page in enumerate(src):
                    text = " ".join(page.get_text().split())
                    heading = (f"{entry.title} / EUR {entry.size} /" if i < entry.sheets
                               else f"13 denetim EUR {entry.size}")
                    if (heading not in text or "Ölçeksiz önizleme" not in text or PRIVATE.search(text) or
                            (i < entry.sheets and f"Pastal {i + 1:02d}" not in text) or
                            page.get_links() or page.get_images() or page.first_annot or page.first_widget):
                        raise ValueError(f"{entry.label} için {i + 1}. sayfa uygun değil.")
                # Import native page objects, without rendering or transplanting interactive actions.
                doc.insert_pdf(src, links=False, annots=False, widgets=False)


def _index(fitz, doc, sections):
    directory = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    fonts = [("IndexText", directory / "segoeui.ttf"), ("IndexBold", directory / "segoeuib.ttf")]
    if not all(path.is_file() for _, path in fonts):
        raise ValueError("Türkçe dizin için Segoe UI yazı tipi gerekli.")
    targets = []
    start = len(sections)
    for number, (title, entries) in enumerate(sections):
        page = doc.new_page(width=420, height=760)
        for key, path in fonts:
            page.insert_font(fontname=key, fontfile=str(path))

        def text(x, y, value, size, color=INK, bold=False):
            page.insert_text((x, y), value, fontname=fonts[int(bold)][0], fontsize=size, color=color)

        page.draw_rect(page.rect, color=None, fill=(.955, .972, .981))
        page.draw_rect((0, 0, 420, 108), color=None, fill=INK)
        page.draw_polyline([(22, 33), (29, 20), (36, 33), (43, 20)], color=MINT, width=2.6, lineJoin=1)
        page.draw_circle((43, 20), 2.6, color=MINT, fill=MINT)
        text(55, 32, "PASTAL KATALOĞU", 15, MINT, True)
        text(302, 32, f"Dizin   {number + 1} / {len(sections)}", 15, WHITE, True)
        text(21, 81, title, 31, WHITE, True)
        text(22, 138, "İlk paftayı açmak için bir karta dokunun.", 16, SLATE)
        wide = len(entries) <= 4
        for i, entry in enumerate(entries):
            x = 20 if wide else 20 + 196 * (i % 2)
            y = 153 + (125 * i if wide else 62 * (i // 2))
            box = fitz.Rect(x, y, x + (380 if wide else 184), y + (111 if wide else 55))
            page.draw_rect(box, color=(.83, .88, .91), width=.8, fill=WHITE, radius=.12)
            text(x + 12, y + (43 if wide else 22), entry.label, 20 if wide else 15, INK, True)
            text(x + 12, y + (75 if wide else 42), f"{entry.sheets} pafta   ·   s. {start + 1}",
                 16 if wide else 13, TEAL)
            end, mid = box.x1 - 14, (box.y0 + box.y1) / 2
            page.draw_polyline([(end - 5, mid - 6), (end, mid), (end - 5, mid + 6)],
                               color=TEAL, width=2, lineJoin=1)
            targets.append((number, box, entry.label, start))
            start += entry.sheets + 3
        if title == CIRCLE[0]:
            text(22, 443, "142° açılım   ·   Kemer dâhil 68 cm", 18, INK, True)
            text(22, 481, "İlk pafta kumaş katındaki önü gösterir.", 16, SLATE)
            text(22, 510, "İkinci paftada iki arka parça ve kemer var.", 16, SLATE)
            text(22, 571, "Prova notu", 16, TEAL, True)
            text(22, 600, "Basen oturuşunu ve etek ucu dengesini", 16, SLATE)
            text(22, 625, "kumaşı askıda dinlendirdikten sonra kontrol edin.", 16, SLATE)
        text(22, 673, "Her bölümde paftalardan sonra 3 denetim sayfası var.", 14, SLATE)
        page.draw_rect((0, 693, 420, 760), color=None, fill=(1, .954, .866))
        text(22, 719, "Ölçeksiz numune   /   1:1 değildir", 16, INK, True)
        text(22, 743, "Fiziksel prova yapılmadı. Üretim onayı yok.", 15, INK)
    # Only the index fonts may be subset. Original page fonts must stay intact.
    doc.subset_fonts()
    return targets


def _publish(destination, data):
    stream = tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".telefon-", delete=False)
    temp = Path(stream.name)
    try:
        with stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            # Both operations publish in the same directory and refuse an existing name.
            if os.name == "nt":
                os.rename(temp, destination)
            else:
                os.link(temp, destination)
        except FileExistsError:
            if destination.is_symlink() or not destination.is_file() or destination.read_bytes() != data:
                raise FileExistsError("Farklı bir Telefon-katalog.pdf zaten var. Yeni bir teslim klasörü seçin.") from None
    finally:
        temp.unlink(missing_ok=True)


def build_catalog(handoff: Path, pdf_site: Path | None = None, circle_series: Path | None = None) -> Path:
    site = pdf_site or DEFAULT_SITE
    if not (site / "pymupdf/__init__.py").is_file():
        raise ValueError("Projenin PDF bileşeni bulunamadı.")
    sys.path.insert(0, str(site))
    try:
        import pymupdf as fitz
    finally:
        sys.path.pop(0)
    if fitz.__version__ != "1.26.6" or not Path(fitz.__file__).resolve().is_relative_to(site.resolve()):
        raise ValueError("Projenin PyMuPDF 1.26.6 bileşeni gerekli.")
    sections = SECTIONS[:-1] + ((CIRCLE,) if circle_series else ()) + SECTIONS[-1:]
    flat_entries = [e for _, group in sections[:-1] for e in group]
    with fitz.open() as doc:
        targets = _index(fitz, doc, sections)
        _append(fitz, doc, handoff / "Telefon.zip", flat_entries, circle_series)
        _append(fitz, doc, handoff / "Kayitli-modeller.zip", sections[-1][1])
        for index, box, _, start in targets:
            doc[index].insert_link({"kind": fitz.LINK_GOTO, "page": start, "to": fitz.Point(0, 0), "from": box})
        outline = [[1, label, start + 1] for _, _, label, start in targets]
        doc.set_toc([row + [0] for row in outline])
        doc.set_metadata({"title": f"Pastal kataloğu · {len(targets)} numune"})
        data = doc.tobytes(garbage=3, deflate=True, no_new_id=True)
    with fitz.open(stream=data, filetype="pdf") as doc:
        expected_pages = len(sections) + sum(e.sheets + 3 for _, group in sections for e in group)
        if len(doc) != expected_pages or doc.embfile_count() or doc.is_repaired:
            raise ValueError("Katalog eksik veya PDF yapısı bozuk.")
        links = [link for i in range(len(sections)) for link in doc[i].get_links()]
        if (doc.get_toc() != outline or any(link["kind"] != fitz.LINK_GOTO for link in links) or
                [link["page"] for link in links] != [start for _, _, _, start in targets]):
            raise ValueError("Dizin kartları veya yer imleri doğrulanamadı.")
        for n in range(1, doc.xref_length()):
            obj = doc.xref_object(n)
            if UNSAFE_ACTION.search(obj) or PRIVATE.search(obj):
                raise ValueError("Katalogda harici eylem veya özel yol bulundu.")
    destination = handoff / "Telefon-katalog.pdf"
    _publish(destination, data)
    return destination


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--handoff", required=True, type=Path)
    parser.add_argument("--pdf-site", type=Path)
    parser.add_argument("--circle-series", type=Path)
    args = parser.parse_args()
    print(build_catalog(args.handoff, args.pdf_site, args.circle_series).name)
