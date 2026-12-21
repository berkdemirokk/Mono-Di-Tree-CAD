"""Read-only acceptance of the four additional registered sample handoffs.

python -I -B scripts/TestRegisteredHandoff.py OUTPUT_DIR PHOTO_JOURNEY_DIR
The second argument is the directory containing the current WPF accept.json.
"""
from collections import Counter
from html.parser import HTMLParser
from importlib.util import module_from_spec, spec_from_file_location
from io import BytesIO
import json
from pathlib import Path
import re
import stat
import subprocess
import sys
from urllib.parse import unquote, urlsplit
from uuid import NAMESPACE_URL, uuid5
from zipfile import ZipFile


# Load by absolute sibling path under -I, without importing the handoff writer.
spec = spec_from_file_location("handoff_checks", Path(__file__).with_name("TestWorkshopHandoff.py"))
checks = module_from_spec(spec)
spec.loader.exec_module(checks)
require, digest = checks.require, checks.digest

ARCHIVE = "Kayitli-modeller.zip"
APPLE = "iPhone-kaynak.zip"
CATALOG = "Apple/TekstilCADViewer/RegisteredMarkers.json"
SUIT = "fc6104ebd27192993804a580e9b1fd1fb5b988bcbfa49d00fb169d4eb381880a"
# WPF key, model, photo, length, templates, copies, template notches, placed notches, CAD paths
MODELS = {
    "Bluz": ("blouse", "bluz", "c630c1f0ab699eea714ba52fd9f61be4b22865e6f3c4800a960d63042e45877a",
             700, 7, 14, 22, 34, 17),
    "Elbise": ("dress", "elbise", "08b9af54d835f332fbafd1232eb1edb8d2f5259bb901b67b1519f3869ba6b1a5",
               1100, 14, 16, 90, 96, 92),
    "Ceket": ("ceket", "ceket", SUIT, 620, 12, 21, 35, 66, 37),
    "Klospantolon": ("pantolon", "pantolon", SUIT, 1120, 3, 5, 18, 28, 19),
}


def local(path, base):
    require(path.is_absolute() and path.is_relative_to(base) and path.resolve(strict=True) == path
            and not path.is_symlink(), "kabul klasörü dışında veya yönlendirilmiş dosya")
    return path


def read(path):
    local(path, path.parent)
    require(path.is_file() and 0 < path.stat().st_size <= 16 * checks.MIB, "dosya eksik veya büyük")
    return path.read_bytes()


class Links(HTMLParser):
    def __init__(self, output):
        super().__init__()
        self.paths = Counter()
        self.output = output

    def handle_starttag(self, tag, attrs):
        require(tag != "base", "HTML bağlantı kökü değiştirilemez")
        for name, value in attrs:
            if not value or name not in ("href", "src", "action"):
                continue
            value = unquote(value.strip())
            checks.public(value)
            url = urlsplit(value)
            require(not url.scheme and not url.netloc and not url.path.startswith("/")
                    and "\\" not in value, "harici bağlantı")
            if tag == "a" and name == "href" and url.path:
                self.paths[(self.output / url.path).resolve()] += 1


def verify_quality(job, counts, cad_count):
    report = job["quality"]
    rows = report["checks"]
    require(report["schema"] == 1 and report["productionApproved"] is False
            and tuple(r["id"] for r in rows) == checks.CHECKS, "13 denetim bekleniyor")
    states = Counter(r["status"] for r in rows)
    require(states.keys() <= checks.STATES and not states["failed"]
            and report["counts"].keys() == checks.STATES
            and all(type(n) is int and n == states[k] for k, n in report["counts"].items()),
            "denetim sayıları veya sonuçları hatalı")
    by_id = {r["id"]: r for r in rows}
    require(all(by_id[k]["status"] == "pass" for k in ("body", "inventory", "export"))
            and all(by_id[k]["status"] in ("blocked", "not_run") for k in ("design", "all-sizes"))
            and by_id["fit"]["status"] == "not_run" and by_id["plotter"]["status"] == "blocked"
            and by_id["plotter"]["evidence"]["deviceSent"] is False, "kanıtsız onay veya eksik denetim")
    body = by_id["body"]["evidence"]
    inventory = by_id["inventory"]["evidence"]
    export = by_id["export"]["evidence"]
    require([body[k] for k in ("size", "bustCm", "waistCm", "hipCm")] == [36, 84, 68, 92]
            and inventory["byTemplate"] == counts
            and inventory["copies"] == inventory["expected"] == export["contours"] == job["quantity"]
            and export["pages"] == export["pdfPages"] == len(job["layouts"])
            and export["tcadPaths"] == cad_count and export["plotUnitsPerMm"] == 40,
            "denetim kanıtı, beden veya pafta sayısı farklı")


def verify_copies(job, pattern, review, cad_ids):
    sources = pattern["pieces"]
    counts = {p["id"]: p["quantity"] for p in sources}
    require(len(counts) == len(sources) == job["templates"] and sum(counts.values()) == job["quantity"]
            and sum(len(p["notches"]) for p in sources) == review["declaredNotches"],
            "şablon, adet veya çıt sayısı farklı")
    expected, paths = {}, []
    for i, (source, row) in enumerate(zip(sources, review["pieces"], strict=True)):
        origin = uuid5(NAMESPACE_URL, f"sheet:{job['sources']['kalip.json']}/{i}")
        require(row["id"] == source["id"] and row["tcadId"] == str(origin)
                and len(row["copies"]) == source["quantity"], "inceleme şablonu farklı")
        paths.extend([row["tcadId"], *row["helperIds"]])
        for j, copy in enumerate(row["copies"]):
            instance = uuid5(origin, f"copy/{j}")
            mirror = source["mirror"] and j == 1
            require(copy["id"] == str(instance) and copy["number"] == j + 1
                    and copy["mirroredFromTemplate"] is mirror, "kopya kimliği veya yönü farklı")
            expected[str(uuid5(instance, "1"))] = (row["id"], str(origin), j + 1, mirror,
                                                    source["material"], source["method"], len(source["notches"]))
    require(Counter(paths) == Counter(cad_ids), "CAD içinde eksik veya fazladan yardımcı yol")
    for page in job["layouts"]:
        require(page["pieces"] and page["plotUnitsPerMm"] == 40 and page["widthMm"] == job["widthMm"],
                "boş veya yanlış ölçekli pafta")
        for part in page["pieces"]:
            require(part["set"] == 1 and part["material"] == page["material"]
                    and expected.pop(part["copyId"], None) ==
                    tuple(part[k] for k in ("code", "sourceId", "copy", "mirror", "material", "method", "notches")),
                    "pastaldaki kopya yanlış, yinelenmiş veya başka modele ait")
    require(not expected, "pastalda eksik kopya")
    verify_quality(job, counts, len(cad_ids))


def distributed_catalog(output, links):
    path = output / APPLE
    require(links[path] > 0, "iPhone kaynak arşivi bağlantısı eksik")
    receipt = checks.parse_record(read(output / "apple-kaynak.json"))
    commit = receipt["sourceCommit"]
    require(re.fullmatch("[0-9a-f]{40}", commit) and receipt["xcodeBuilt"] is False
            and receipt["deviceTested"] is False, "Apple sürüm kaydı veya cihaz doğrulaması hatalı")
    raw = read(path)
    require(digest(raw) == receipt["archiveSha256"], "iPhone kaynak arşivi SHA-256 farklı")
    # Compare the tracked files at the declared revision, including Git's
    # checkout conversions. Never extract or run code from the delivered ZIP.
    expected = subprocess.run(["git", "archive", "--format=zip", commit, "Apple"],
                              cwd=Path(__file__).resolve().parents[1], capture_output=True,
                              check=True, timeout=30).stdout
    with ZipFile(BytesIO(raw)) as source, ZipFile(BytesIO(expected)) as tracked:
        require(source.comment == tracked.comment == commit.encode("ascii"), "Apple Git sürüm bağı farklı")
        names = source.namelist()
        require(len(names) == len({s.casefold() for s in names}) and set(names) == set(tracked.namelist()),
                "Apple arşivinde eksik, fazla veya yinelenmiş kaynak")
        require({CATALOG, "Apple/project.yml", "Apple/TekstilCADViewer/RegisteredMarkerCatalog.swift",
                 "Apple/TekstilCADViewer/PaperMarker.swift", "Apple/UnitTests/PaperMarkerFaceTests.swift",
                 "Apple/Tests/MarkerReviewUITests.swift"} <= set(names), "Apple okuyucu veya test dosyası eksik")
        for item in source.infolist():
            name = item.filename
            require(name == item.orig_filename and name.startswith("Apple/") and not item.comment
                    and not (item.flag_bits & 1) and not re.search(r"[:\\]", name)
                    and not set(name.rstrip("/").split("/")).intersection(("", ".", ".."))
                    and stat.S_IFMT(item.external_attr >> 16) in (0, stat.S_IFDIR if item.is_dir() else stat.S_IFREG)
                    and item.file_size == tracked.getinfo(name).file_size
                    and source.read(item) == tracked.read(name), "Apple kaynağı güvenli değil veya sürümden farklı")
        project = source.read("Apple/project.yml").decode("utf-8-sig")
        require(re.search(r"(?m)^[ \t]*- path: TekstilCADViewer/RegisteredMarkers\.json\r?\n"
                          r"[ \t]+buildPhase: resources[ \t]*\r?$", project), "Katalog kaynaklara bağlanmamış")
        catalog = source.read(CATALOG)
        require(digest(catalog) == receipt["catalogSha256"], "iPhone kataloğunun SHA-256 değeri farklı")
        return checks.parse_record(catalog)


def verify_phone_catalog(job, study):
    require(study["photoSha256"] == job["photoSha256"], "iPhone kataloğunda kaynak fotoğraf farklı")
    codes = set()
    for sheet in job["layouts"]:
        for part in sheet["pieces"]:
            codes.add(part["code"])
            require(study["pieces"].get(part["code"]) == {"material": sheet["material"], "method": part["method"]}
                    and part["material"] == sheet["material"], "iPhone kataloğu ile kesim veya malzeme farklı")
    require(codes == set(study["pieces"]), "iPhone kataloğunda eksik veya fazla şablon")


def verify_model(prefix, journey, report, links, archive, catalog):
    key, model, photo, length, templates, quantity, notches, cut_notches, cad_count = MODELS[prefix]
    folder = local(Path(report[key + "Folder"]), journey)
    require(folder.is_dir() and links[folder / "telefon.pdf"] >= 1, "telefon PDF bağlantısı eksik")
    if report.get(key + "Screenshot"):
        screenshot = local(Path(report[key + "Screenshot"]), journey)
        require(read(screenshot).startswith(b"\x89PNG\r\n\x1a\n") and links[screenshot] >= 1,
                "ekran görüntüsü veya bağlantısı eksik")

    raw = read(folder / "marker.json")
    job = checks.parse_record(raw)
    verify_phone_catalog(job, catalog[model])
    require(job["schema"] == 1 and job["status"] == "paper_review" and job["inputMode"] == "saved"
            and job["referenceMatch"] == "exact_sha256" and job["photoSha256"] == photo
            and (job["model"], job["lengthMm"], job["templates"], job["quantity"]) ==
            (model, length, templates, quantity) and (job["size"], job["widthMm"], job["sets"]) == (36, 1500, 1)
            and all(job[k] is False for k in ("productionApproved", "deviceSent", "physicalFit", "nativeVerified"))
            and job.get("physicalFaceVerified", False) is False, "yanlış model, fotoğraf, ölçü veya onay")
    sources = job["sources"]
    names = {"kayit.json", "kalip.json", "kalip.pdf", "kalip.dxf", "olcu.csv", "yontemler.json", "fotograf.json"}
    if model == "elbise":
        names.add("pafta-kontrol.json")
        require(job["physicalFaceVerified"] is False, "fiziksel yüz onayı verilemez")
    require(sources.keys() == names, "kaynak dosya listesi değişmiş")
    data = {name: read(folder / name) for name in names}
    require(all(digest(data[name]) == sources[name] for name in names), "kaynak dosya özeti değişmiş")
    receipt, pattern, origin = (json.loads(data[name]) for name in ("kayit.json", "kalip.json", "fotograf.json"))
    meta = read(folder / "review.json")
    review = json.loads(meta)
    require(digest(meta) == job["reviewMetadataSha256"] and review["manifestSha256"] == sources["kayit.json"]
            and review["sha256"] == {"json": sources["kalip.json"], "dxf": sources["kalip.dxf"]}
            and receipt["files"] == {n: sources[n] for n in names - {"kayit.json", "fotograf.json"}}
            and receipt["kind"] == pattern["kind"] == review["model"] == origin["decision"]["kind"] == model
            and receipt["size"] == pattern["size"] == review["size"] == origin["decision"]["size"] == 36
            and receipt["options"] == pattern["params"] and pattern["params"]["lengthMm"] == length
            and origin["drawingId"] == pattern["studyId"] and origin["photoSha256"] == photo
            and origin["catalogSha256"] == job["catalogSha256"] and review["productionApproved"] is False
            and (review["templates"], review["quantity"], review["declaredNotches"]) ==
            (templates, quantity, notches), "kanıt, pafta veya CAD bağı yanlış")
    if photo == SUIT:
        require(job["component"] == origin["component"] == model
                and origin["manifestSha256"] == sources["kayit.json"], "takım bileşeni karışmış")
    require(job["mobileSha256"] == report[key + "MobileSha256"].lower()
            and sum(p["notches"] for page in job["layouts"] for p in page["pieces"]) == cut_notches,
            "WPF telefon kaydı veya yerleştirilmiş çıt sayısı farklı")
    hashes = {"marker.json": digest(raw), "telefon.pdf": job["mobileSha256"], "pastal.pdf": job["pdfSha256"],
              "kalip.dxf": sources["kalip.dxf"], "review.tcad": review["reviewSha256"]}
    for i, page in enumerate(job["layouts"], 1):
        require(page["plt"] == f"pastal-{i:02}.plt", "PLT sayfa sırası farklı")
        hashes[page["plt"]] = page["pltSha256"]
    for name, stamp in hashes.items():
        payload = archive.read(f"{prefix}/{name}")
        require(digest(payload) == stamp and payload == read(folder / name), f"{name} içeriği farklı")
        if name.endswith(".pdf"):
            checks.check_pdf(payload)
        elif name == "review.tcad":
            checks.check_cad(payload, job)
            ids = [p["Id"] for p in checks.parse_record(payload)[1]["Pieces"]]
            require(ids == report[key + "PieceIds"] and len(set(ids)) == len(ids) == cad_count,
                    "WPF içinde açılan CAD yolları farklı")
            verify_copies(job, pattern, review, ids)
        elif name.endswith(".dxf"):
            checks.public(payload.decode("utf-8-sig"))
            require(payload.rstrip().endswith(b"EOF") and not re.search(rb"(?im)^(IMAGE|IMAGEDEF|OLE2FRAME)\s*$",
                                                                         payload), "DXF yapısı geçersiz")
        elif name.endswith(".plt"):
            require(payload.startswith(b"IN;SP1;PA;") and payload.endswith(b"PU;SP0;") and b";PD" in payload
                    and all(re.fullmatch(rb"PU|P[UD]\d+,\d+", item) for item in payload[10:-5].split(b";")),
                    "PLT komutları geçersiz")
    return {f"{prefix}/{name}" for name in hashes}


def verify(output, journey):
    output, journey = output.resolve(strict=True), journey.resolve(strict=True)
    report = json.loads(read(journey / "accept.json"))
    require(report["ok"] is True and report["productionApproved"] is False, "WPF kabulü geçersiz")
    html = read(output / "BASLA.html").decode("utf-8-sig")
    checks.public(html)
    links = Links(output)
    links.feed(html)
    links.close()
    path = local(output / ARCHIVE, output)
    require(links.paths[path] >= 1, "kayıtlı modeller arşiv bağlantısı eksik")
    catalog = distributed_catalog(output, links.paths)
    require(set(catalog) == {row[1] for row in MODELS.values()}, "iPhone kataloğu modelleri farklı")
    with ZipFile(path) as archive:
        infos = archive.infolist()
        require(not archive.comment and len(infos) == len(set(archive.namelist())) <= 76, "yinelenen ZIP kaydı")
        for item in infos:
            require(item.filename == item.orig_filename and not item.comment and not (item.flag_bits & 1)
                    and stat.S_IFMT(item.external_attr >> 16) in (0, stat.S_IFREG)
                    and 0 < item.file_size <= 16 * checks.MIB, "güvensiz ZIP üyesi")
        expected = set()
        for prefix in MODELS:
            try:
                expected.update(verify_model(prefix, journey, report, links.paths, archive, catalog))
            except ValueError as exc:
                raise ValueError(f"{prefix} — {exc}") from None
        require(set(archive.namelist()) == expected, "arşivde eksik veya fazladan dosya")
    return len(expected)


if __name__ == "__main__":
    try:
        require(len(sys.argv) == 3, "teslim ve WPF kabul klasörlerini belirtin")
        count = verify(Path(sys.argv[1]), Path(sys.argv[2]))
    except Exception as error:
        reason = str(error) if type(error) is ValueError else "eksik veya okunamayan dosya"
        print(f"Kayıtlı model teslimi doğrulanamadı. {reason}")
        sys.exit(1)
    print(f"4 kayıtlı model ve {count} dosya WPF kabulüyle eşleşti. Fiziksel onay verilmedi.")
