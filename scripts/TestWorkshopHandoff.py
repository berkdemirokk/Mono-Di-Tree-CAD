"""Read-only acceptance of the local workshop handoff (standard library only).

Usage: python -I -B scripts/TestWorkshopHandoff.py DELIVERY_DIRECTORY

The checks target this exporter's formats. They compare delivered bytes, not
physical fit, and detect common private fields and paths, not arbitrary PII.
"""
import argparse
from collections import Counter
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import stat
import sys
from zipfile import ZipFile
import zlib


MODELS = {"duzetek": "Etek", "olcupantolon": "Pantolon"}
SIZES = list(range(32, 63, 2))
RECORDS = {(model, size): f"{name}/EUR-{size}/"
           for model, name in MODELS.items() for size in SIZES}
CIRCLE = {("etek", size): f"Klosetek/EUR-{size}/" for size in (36, 38)}
PHONE = ("marker.json", "telefon.pdf")
SAMPLE = ("marker.json", "pastal.pdf", "kalip.dxf", "review.tcad", "pastal-01.plt", "pastal-02.plt")
CHECKS = ("design", "body", "fabric-ease", "closure", "seams-notches", "fold",
          "allowance", "all-sizes", "inventory", "labels", "export", "plotter", "fit")
STATES = {"pass", "blocked", "failed", "not_run"}
MIB = 1024 * 1024
PRIVATE = re.compile(
    r"(?i)(?:\b[a-z]:[\\/]|\\\\[^\\\s]+\\|/(?:users|home|mnt|private|volumes)/|file://"
    r"|\+90[ (.-]*\d{3}[ ).-]*\d{3}[ .-]*\d{2}[ .-]*\d{2}"
    r"|data:image/|/9j/|iVBORw0KGgo|UklGR[A-Za-z0-9+/]{5,}V0VCUA)"
)
EMAIL = re.compile(r"(?i)[\w.+-]{1,64}@[\w.-]{1,255}\.[a-z]{2,}\b")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def public(text):
    require(not PRIVATE.search(text) and not ("@" in text and EMAIL.search(text)),
            "özel yol, iletişim bilgisi veya gömülü görsel belirtisi")


def digest(data):
    return sha256(data).hexdigest()


def fields(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "yinelenen JSON alanı")
    for key in obj:
        public(key)
        require(key.casefold() not in {"base64", "imagedata", "photo", "photobytes", "exif", "gps",
                                        "username", "email", "phone", "address", "author"},
                "özel JSON alanı")
    return obj


def parse_record(data):
    result = json.loads(data.decode("utf-8-sig"), object_pairs_hook=fields)
    # Reserialize decoded strings so escaped paths and Unicode escapes are inspected too.
    public(json.dumps(result, ensure_ascii=False, allow_nan=False))
    return result


class Index(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = {}
        self.text = []
        self.hidden = False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.hidden = True
        for key, value in attrs:
            if key in ("href", "src", "action") and value:
                require(not re.match(r"(?i)(?:[a-z][\w+.-]*:|//)", value.strip()), "harici HTML bağlantısı")
        attr = dict(attrs)
        if tag != "tr" or not {"data-model", "data-size", "data-tcad-sha256"}.intersection(attr):
            return
        require(len(attr) == len(attrs), "yinelenen HTML alanı")
        size = attr["data-size"]
        require(re.fullmatch(r"[0-9]{2}", size), "HTML beden biçimi hatalı")
        key = (attr["data-model"], int(size))
        require((key in RECORDS or key in CIRCLE) and key not in self.rows, "HTML model veya beden satırı hatalı")
        checksum = attr["data-tcad-sha256"]
        require(re.fullmatch(r"[0-9a-fA-F]{64}", checksum), "HTML TCAD özeti eksik")
        self.rows[key] = checksum.lower()

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.hidden = False

    def handle_data(self, data):
        if not self.hidden:
            self.text.append(data)


def index(path, records):
    text = path.read_text(encoding="utf-8-sig")
    public(text)
    page = Index()
    page.feed(text)
    page.close()
    require(page.rows.keys() == records.keys(), "Beklenen tekil model ve beden satırları bulunamadı")
    if records.keys() & CIRCLE.keys():
        require("Kloş etek" in text and text.count("<td>Prova bekliyor</td>") == 2,
                "Kloş etek veya açık basen kontrolü belirtilmedi")
    visible = " ".join(" ".join(page.text).split()).lower().replace("\u0307", "")
    public(visible)
    require(re.search(r"üretim.{0,40}(?:onay|onaysız).{0,30}(?:yok|verilme|değil|bulunm|alınma|lanma|sız)", visible),
            "üretim onayının bulunmadığı açıklanmamış")
    return page.rows


def members(archive, names, records):
    expected = {prefix + name for prefix in records.values() for name in names}
    entries = archive.infolist()
    require(not archive.comment and len(entries) == len(expected) and set(archive.namelist()) == expected,
            "ZIP içeriği eksik, fazla veya yinelenmiş")
    for item in entries:
        require(item.filename == item.orig_filename and not item.comment and not (item.flag_bits & 1)
                and stat.S_IFMT(item.external_attr >> 16) in (0, stat.S_IFREG)
                and 0 < item.file_size <= 16 * MIB, "güvensiz ZIP üyesi")


def quality(job):
    audit = job["quality"]
    rows = audit["checks"]
    require(type(audit["schema"]) is int and audit["schema"] == 1 and audit["productionApproved"] is False
            and tuple(row["id"] for row in rows) == CHECKS, "13 denetimin kimliği veya onay durumu hatalı")
    actual = Counter(row["status"] for row in rows)
    counts = audit["counts"]
    require(actual.keys() <= STATES and counts.keys() == STATES
            and all(type(counts[k]) is int and counts[k] == actual[k] for k in STATES),
            "denetim durumları veya toplamları hatalı")
    checks = {row["id"]: row for row in rows}
    require(checks["fit"]["status"] == "not_run" and checks["plotter"]["status"] == "blocked"
            and checks["plotter"]["evidence"]["deviceSent"] is False, "kanıtsız fiziksel sonuç")
    require(checks["body"]["evidence"]["size"] == job["size"], "vücut satırı farklı")
    series = checks["all-sizes"]["evidence"]
    sizes = [36, 38] if job["model"] == "etek" else SIZES
    require(series["seriesSizes"] == sizes and series["independentRows"] == series["uniqueGeometry"] == len(sizes),
            "Bedenlerin ortak seri kaydı eksik")
    if job["model"] == "etek":
        require(checks["fabric-ease"]["evidence"]["netHipMm"] is None and
                checks["all-sizes"]["status"] == "blocked" and series["allControlPointsVerified"] is False and
                series["sourceSha256"] == job["sources"]["kalip.json"] and
                series["sector"]["physicalFitVerified"] is False and
                abs(series["sector"]["arcDeg"] - 142) < 1e-6 and
                checks["closure"]["status"] == "not_run" and actual["failed"] == 0,
                "Kloş etek numune kapsamı veya seri kaydı yanlış")


# The handoff writer emits single-revision, vector PDFs. Its streams have
# direct lengths and Flate compression. /Length1 belongs to embedded fonts.
STREAM = re.compile(rb"(?m)^[ \t]*stream[ \t]*\r?\n")
STREAM_DICT = re.compile(
    rb"<<\s*(?:/Length1\s+([0-9]{1,9})\s*)?/Length\s+([0-9]{1,9})\s*"
    rb"/Filter\s*/FlateDecode\s*>>\s*\Z")
END_STREAM = re.compile(rb"\r?\nendstream[ \t]*\r?\nendobj\b")
BLOCKED_NAME = re.compile(
    rb"/(?:Image|EmbeddedFiles?|Filespec|OpenAction|JavaScript|JS|Launch|URI|Author|Encrypt|ObjStm)\b")


def check_pdf_text(data):
    # PDF names can be spelled with hex escapes, for example /J#53.
    names = re.sub(rb"#([0-9a-fA-F]{2})", lambda m: bytes([int(m[1], 16)]), data)
    require(not BLOCKED_NAME.search(names), "PDF içinde ek dosya, görsel veya özel alan")
    public(data.decode("latin-1"))


def check_pdf(raw):
    tail = re.search(rb"(?m)^startxref\s+([0-9]{1,9})\s+%%EOF\s*\Z", raw)
    require(len(raw) <= 16 * MIB and raw.startswith(b"%PDF-") and tail
            and raw.startswith(b"xref", int(tail[1])), "PDF yapısı geçersiz")
    cursor, remaining, has_page = 0, 64 * MIB, False
    while True:
        # Never search compressed bytes for operators or 'endstream'. Advance by
        # the exact, direct /Length before looking for any more PDF syntax.
        start = STREAM.search(raw, cursor)
        syntax = raw[cursor:start.start() if start else len(raw)]
        check_pdf_text(syntax)
        require(not re.search(rb"\b(?:endstream|stream)\b", syntax), "PDF akış sınırı geçersiz")
        body = syntax if start else raw[cursor:tail.start()]
        require(b"%%EOF" not in body and b"startxref" not in body, "yinelenen PDF sonu")
        has_page |= bool(re.search(rb"/Type\s*/Page\b", syntax))
        if not start:
            require(has_page and cursor <= int(tail[1]), "PDF sayfası veya dizini eksik")
            return
        descriptor = STREAM_DICT.search(syntax)
        require(descriptor, "PDF akış uzunluğu veya sıkıştırması geçersiz")
        end = start.end() + int(descriptor[2])
        boundary = END_STREAM.match(raw, end)
        require(boundary, "PDF akış uzunluğu sonuyla uyuşmuyor")
        reader = zlib.decompressobj()
        try:
            content = reader.decompress(raw[start.end():end], remaining + 1)
        except zlib.error:
            raise ValueError("PDF sıkıştırılmış veri hatası") from None
        remaining -= len(content)
        require(remaining >= 0 and reader.eof and not reader.unused_data and not reader.unconsumed_tail
                and not content.startswith((b"\xff\xd8\xff", b"\x89PNG")), "beklenmeyen PDF akışı")
        if descriptor[1]:
            require(len(content) == int(descriptor[1]) and content.startswith((b"\0\1\0\0", b"OTTO")),
                    "PDF yazı tipi akışı geçersiz")
        else:
            require(b"\0" not in content, "PDF metin akışında ikili veri")
            check_pdf_text(content)
        cursor = boundary.end()


def check_cad(raw, job):
    version, project = parse_record(raw)
    size = str(job["size"])
    require(version == 6 and project["Name"].split(" · ")[-2:] == [job["model"], size],
            "TCAD model veya beden uyuşmuyor")
    copies = Counter(piece["sourceId"] for layout in job["layouts"] for piece in layout["pieces"])
    cuts = {}
    for piece in project["Pieces"]:
        meta = piece["Metadata"]
        require(meta["Size"] == size, "TCAD parça bedeni farklı")
        if piece["Closed"]:
            require(piece["Id"] not in cuts and meta["Role"] == "Kesim", "TCAD kesim kimliği hatalı")
            cuts[piece["Id"]] = meta["Quantity"] * job["sets"]
    require(cuts == dict(copies) and len(cuts) == job["templates"] and sum(cuts.values()) == job["quantity"],
            "TCAD ve pastal kesim adetleri farklı")


def check_pair(key, prefix, tcad_hash, phone, sample):
    raw = phone.read(prefix + "marker.json")
    require(raw == sample.read(prefix + "marker.json"), "iki arşivdeki pastal kayıtları farklı")
    job = parse_record(raw)
    require(type(job["schema"]) is int and job["schema"] == 1 and job["status"] == "paper_review" and (job["model"], job["size"]) == key
            and all(job[k] is False for k in ("productionApproved", "physicalFit", "deviceSent")),
            "model, beden veya onay durumu hatalı")
    quality(job)
    pages = job["layouts"]
    require([page["plt"] for page in pages] == list(SAMPLE[-2:]), "iki PLT ile pafta adları eşleşmiyor")
    hashes = {"telefon.pdf": job["mobileSha256"], "pastal.pdf": job["pdfSha256"],
              "kalip.dxf": job["sources"]["kalip.dxf"], "review.tcad": tcad_hash}
    hashes.update({page["plt"]: page["pltSha256"] for page in pages})
    for name, expected in hashes.items():
        data = (phone if name == "telefon.pdf" else sample).read(prefix + name)
        require(digest(data) == expected.lower(), f"{name} SHA-256 uyuşmuyor")
        if name.endswith(".pdf"):
            check_pdf(data)
        elif name.endswith(".tcad"):
            check_cad(data, job)
        elif name.endswith(".dxf"):
            public(data.decode("utf-8-sig"))
            require(data.rstrip().endswith(b"EOF") and not re.search(rb"(?im)^(IMAGE|IMAGEDEF|OLE2FRAME)\s*$", data),
                    "DXF yapısı veya görsel eki hatalı")
        else:
            require(data.startswith(b"IN;SP1;PA;") and data.endswith(b"PU;SP0;")
                    and b";PD" in data
                    and all(re.fullmatch(rb"PU|P[UD]\d+,\d+", item) for item in data[10:-5].split(b";")),
                    "PLT komutları geçersiz")
    return job["photoSha256"]


def verify(folder, circle_series=None):
    files = [folder / name for name in ("BASLA.html", "Telefon.zip", "Numune.zip")]
    require(all(p.is_file() and not p.is_symlink() for p in files), "teslim dosyaları eksik veya bağlantı")
    records = RECORDS | CIRCLE if circle_series else RECORDS
    rows = index(files[0], records)
    with ZipFile(files[1]) as phone, ZipFile(files[2]) as sample:
        members(phone, PHONE, records)
        members(sample, SAMPLE, records)
        photos = {}
        for key, prefix in records.items():
            try:
                if key in CIRCLE:
                    original = circle_series / f"EUR-{key[1]}"
                    for name in SAMPLE:
                        require(sample.read(prefix + name) == (original / name).read_bytes(),
                                f"{name} özgün kloş etek serisinden farklı")
                    require(phone.read(prefix + "telefon.pdf") == (original / "telefon.pdf").read_bytes(),
                            "Kloş etek telefon PDF dosyası değişti")
                source = check_pair(key, prefix, rows[key], phone, sample)
                require(re.fullmatch(r"[0-9a-fA-F]{64}", source) and photos.setdefault(key[0], source) == source,
                        "aynı seride fotoğraf özeti değişti")
            except Exception as error:
                reason = str(error) if type(error) is ValueError else "okunamayan kayıt"
                raise ValueError(f"{prefix} {reason}") from None


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("folder", type=Path)
    cli.add_argument("--circle-series", type=Path)
    args = cli.parse_args()
    try:
        verify(args.folder, args.circle_series)
    except Exception as error:
        detail = str(error) if type(error) is ValueError else "geçersiz dosya veya arşiv"
        print(f"Teslim denetimi başarısız, {detail}.")
        sys.exit(1)
    total = len(RECORDS) + (len(CIRCLE) if args.circle_series else 0)
    print(f"Teslimde {total} kayıt, {total*len(PHONE)} telefon dosyası ve {total*len(SAMPLE)} numune dosyası doğrulandı.")
