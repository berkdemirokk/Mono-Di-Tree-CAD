"""Read-only desktop acceptance of Telefon-katalog.pdf against both delivered phone ZIPs.

Run: python -I -B scripts/TestPhoneCatalog.py DELIVERY_FOLDER (or --self-test)
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/cli-anything-sartoria/runtime/pdf-site"))
import pymupdf as pdf


def require(test, message):
    if not test:
        raise ValueError(message)


def normalized(text):
    return " ".join(text.casefold().replace("i\u0307", "i").split())


def records():
    for model in ("Etek", "Pantolon"):
        for size in range(32, 63, 2):
            yield model, size, "Telefon.zip", f"{model}/EUR-{size}/telefon.pdf"
    for model, folder in [("Bluz", "Bluz"), ("Elbise", "Elbise"), ("Ceket", "Ceket"),
                          ("Kloş pantolon", "Klospantolon")]:
        yield model, 36, "Kayitli-modeller.zip", f"{folder}/telefon.pdf"


def page_matches(original, published):
    require(original.mediabox == published.mediabox and original.cropbox == published.cropbox and
            original.rotation == published.rotation, "PDF sayfa boyutu, kırpma alanı veya dönüşü değişti")
    require(original.get_text("dict") == published.get_text("dict"),
            "Özgün yazı, yazı konumu veya biçimi değişti")
    vectors = original.get_drawings(extended=True)
    require(vectors and published.get_drawings(extended=True) == vectors,
            "Özgün vektör yolları, konumları veya çizim biçimi değişti")
    require(not original.get_image_info() and not published.get_image_info(),
            "Pafta veya denetim sayfasında raster görsel bulundu")
    require(original.get_pixmap(annots=False).digest == published.get_pixmap(annots=False).digest,
            "İçerik sayfasının çizimi kaynak görünümünden farklı")


def identifies(text, model, size):
    text = normalized(text)
    return (re.search(rf"\b{re.escape(normalized(model))}\b", text) and
            re.search(rf"\beur\s*[-·:]?\s*{size}\b", text) and
            (model != "Pantolon" or "kloş" not in text))


def navigation(doc, index_pages, targets):
    """Verify the clickable *printed card*, its destination and the corresponding outline."""
    observed = Counter()
    for i in range(index_pages):
        page = doc[i]
        for link in page.get_links():
            require(link.get("kind") == pdf.LINK_GOTO and link.get("page") in targets,
                    "Dizin bağlantısı beklenen modelin ilk sayfasına gitmiyor")
            model, size = targets[link["page"]]
            box = link["from"]
            require(not box.is_empty and page.rect.contains(box), "Tıklanabilir alan sayfa dışında")
            require(identifies(page.get_textbox(box), model, size),
                    f"Dizin bağlantısının etiketi ve hedefi farklı: {model} EUR {size}")
            observed[link["page"]] += 1
    require(observed == Counter(targets.keys()), "Model/beden bağlantısı eksik veya yinelenmiş")
    bookmarks = Counter()
    for level, title, number, dest in doc.get_toc(simple=False):
        target = number - 1
        require(dest["kind"] == pdf.LINK_GOTO and dest.get("page") == target and target in targets,
                "Yer imi katalog dışına veya yanlış sayfaya gidiyor")
        require(identifies(title, *targets[target]), "Yer iminin metni ve hedefi farklı")
        bookmarks[target] += 1
    require(bookmarks == Counter(targets.keys()), "Model/beden yer imi eksik veya yinelenmiş")


def public_document(doc, index_pages):
    private = re.compile(r"(?i)(?:\b[a-z]:[\\/]|file:/{1,3}|/(?:users|home|mnt|private|volumes|projects)/|\\\\[\w.-]+\\)")
    texts = [str(doc.metadata), doc.get_xml_metadata()]
    require(doc.is_pdf and not doc.needs_pass and not doc.is_repaired and not doc.embfile_count(),
            "Katalog şifreli, onarılmış veya ek dosya içeriyor")
    for page in doc:
        texts.append(page.get_text())
        require(not list(page.annots() or ()) and not list(page.widgets() or ()),
                "Katalogda beklenmeyen açıklama, ek veya form alanı var")
        if page.number >= index_pages:
            require(not page.get_links(), "Özgün içerik sayfasına bağlantı eklenmiş")
    for n in range(1, doc.xref_length()):
        obj = doc.xref_object(n)
        require(not re.search(r"/(?:EmbeddedFile|Filespec|JavaScript|Launch|GoToR|GoToE|URI)\b", obj),
                "Katalogda ek dosya veya harici eylem var")
        texts.append(obj)
    require(not any(private.search(t) for t in texts), "Katalogda özel mutlak depolama yolu var")
    intro = normalized(" ".join(doc[i].get_text() for i in range(index_pages)))
    require(("ölçeksiz" in intro or "1:1 değildir" in intro) and "üretim onayı yok" in intro and
            "numune" in intro, "Dizinde ölçek, numune veya üretim sınırı belirtilmemiş")


def audit(folder):
    catalog = folder / "Telefon-katalog.pdf"
    require(catalog.is_file(), f"{catalog.name} eksik")
    jobs = list(records())
    with pdf.open(catalog) as doc, ZipFile(folder / "Telefon.zip") as flat, ZipFile(folder / "Kayitli-modeller.zip") as saved:
        archives = {"Telefon.zip": flat, "Kayitli-modeller.zip": saved}
        for name, archive in archives.items():
            expected = Counter(member for _, _, src, member in jobs if src == name)
            require(Counter(p for p in archive.namelist() if p.endswith("/telefon.pdf")) == expected,
                    f"{name}: kaynak telefon PDF listesi farklı")
        sources = []
        content_pages = 0
        for model, size, src, member in jobs:
            data = archives[src].read(member)
            with pdf.open(stream=data, filetype="pdf") as original:
                content_pages += len(original)
            sources.append((model, size, data))
        index_pages = len(doc) - content_pages
        require(index_pages >= 1, "Dizin veya özgün sayfalar eksik")
        targets = {}
        current = index_pages
        sheets = checks = 0
        for model, size, data in sources:
            targets[current] = model, size
            with pdf.open(stream=data, filetype="pdf") as original:
                for page in original:
                    text = page.get_text()
                    if re.search(r"(?m)^Pastal \d+\s*$", text):
                        sheets += 1
                    else:
                        require("13 denetim" in text, "Kaynak sayfa türü tanınmadı")
                        checks += 1
                    try:
                        page_matches(page, doc[current])
                    except ValueError as error:
                        raise ValueError(f"{model} EUR {size}, kaynak sayfa {page.number + 1}: {error}") from error
                    current += 1
        require((len(targets), sheets, checks, current) == (36, 75, 108, len(doc)), "Kaynak kapsamı farklı")
        navigation(doc, index_pages, targets)
        public_document(doc, index_pages)
        return dict(models=len(targets), sheetPages=sheets, qualityPages=checks, indexPages=index_pages,
                    bookmarks=len(doc.get_toc()), pages=len(doc))


def self_test():
    def rejects(action, expected):
        try:
            action()
        except ValueError as error:
            require(expected in str(error), str(error))
        else:
            raise AssertionError("Bozuk örnek kabul edildi")

    # A drawing translated by one point retains identical text and page dimensions.
    with pdf.open() as a, pdf.open() as b:
        for doc, x in [(a, 30), (b, 31)]:
            page = doc.new_page()
            page.insert_text((50, 50), "Etek EUR 36")
            page.draw_line((x, 100), (x + 120, 180))
        page_matches(a[0], a[0])
        rejects(lambda: page_matches(a[0], b[0]), "vektör")
    # Correct destination set and bookmark count, but the two tappable cards are swapped.
    for swapped in [False, True]:
        with pdf.open() as temp:
            for _ in range(3):
                temp.new_page()
            page = temp[0]
            for i, model in enumerate(("Etek", "Pantolon")):
                y = 60 + 55 * i
                page.insert_text((30, y), model + " EUR 36")
                page.insert_link({"kind": pdf.LINK_GOTO, "page": 2 - i if swapped else 1 + i,
                                  "from": pdf.Rect(20, y - 24, 150, y + 9)})
            temp.set_toc([[1, "Etek EUR 36", 2], [1, "Pantolon EUR 36", 3]])
            with pdf.open(stream=temp.tobytes(), filetype="pdf") as doc:
                if swapped:
                    rejects(lambda: navigation(doc, 1, {1: ("Etek", 36), 2: ("Pantolon", 36)}), "etiketi")
                else:
                    navigation(doc, 1, {1: ("Etek", 36), 2: ("Pantolon", 36)})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        print("PASS: geçerli örnekler, kaydırılmış vektör ve çapraz bağlanmış dizin kartları")
    elif args.folder:
        print(json.dumps(audit(args.folder), ensure_ascii=False))
    else:
        parser.error("Teslim klasörü veya --self-test gerekli")
