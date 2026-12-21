"""Verify a completed full handoff against its source kit, WPF run, geometry report and Git history."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

REPO = Path(__file__).resolve().parents[1]
FULL = {"Telefon.zip", "Numune.zip", "Kayitli-modeller.zip", "Telefon-katalog.pdf", "BASLA.html",
        "iPhone-kaynak.zip", "apple-kaynak.json", "telefon-konum.json", "commitler.txt"}


def need(condition, message):
    if not condition:
        raise ValueError(message)


def unique(pairs):
    data = {}
    for key, value in pairs:
        need(key not in data, f"Yinelenen JSON alanı: {key}")
        data[key] = value
    return data


def read(path):
    return json.loads(path.read_bytes().decode("utf-8-sig"), object_pairs_hook=unique)


def git(repo, *args):
    return subprocess.check_output(["git", "-c", "i18n.logOutputEncoding=UTF-8", *args], cwd=repo)


def hash_file(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check_hash(value, actual, label):
    need(isinstance(value, str) and value.lower() == actual, f"SHA-256 uyuşmuyor: {label}")


def check_files(folder, declared, required):
    entries = list(folder.iterdir())
    need(all(p.is_file() and not p.is_symlink() for p in entries), "Teslimde normal dosyalar bekleniyor")
    files = {p.name for p in entries if p.name != "kayit.json"}
    need(required <= files and files == set(declared), "Teslim dosya listesi eksik veya farklı")
    for name in files:
        check_hash(declared[name], hash_file(folder / name), name)


def history_text(repo, base, delivery, path):
    expected = git(repo, "log", "--format=%h %s", f"{base}..{delivery}").decode("utf-8").splitlines()
    actual = path.read_text(encoding="utf-8-sig").splitlines()
    need(actual == expected, "commitler.txt satırları Git geçmişiyle uyuşmuyor")
    return len(actual)


def revision(repo, value):
    need(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{40}", value), "Tam Git kimliği gerekli")
    need(git(repo, "rev-parse", "--verify", value + "^{commit}").decode().strip() == value,
         f"Commit bulunamadı: {value}")


def ancestry(repo, older, newer):
    need(git(repo, "merge-base", older, newer).decode().strip() == older, "Git revizyon sırası uyuşmuyor")


def check_history(folder, rec, kit, apple):
    delivery, binary, apple_source = rec["deliveryRecord"], rec["binarySource"], rec["appleSource"]
    for value in (delivery, binary, apple_source, rec["historyBase"]):
        revision(REPO, value)
    need(binary == kit["commit"] and apple_source == apple["sourceCommit"], "Windows veya Apple kaynak sürümü farklı")
    branch = git(REPO, "branch", "--show-current").decode().strip()
    need(branch and branch == rec["branch"], "Teslim dalı farklı")
    ancestry(REPO, delivery, "HEAD")
    ancestry(REPO, binary, delivery)
    ancestry(REPO, apple_source, delivery)
    base = git(REPO, "merge-base", "origin/main", delivery).decode().strip()
    need(base == rec["historyBase"] and rec["commits"] == "commitler.txt", "Geçmişin başlangıcı veya dosya adı farklı")
    count = history_text(REPO, base, delivery, folder / "commitler.txt")
    need(rec["commitCount"] == count, "Git commit sayısı farklı")
    with ZipFile(folder / "iPhone-kaynak.zip") as source:
        need(source.comment.decode("ascii") == apple_source, "Apple Git arşivi farklı commit için oluşturulmuş")
        catalog = source.read("Apple/TekstilCADViewer/RegisteredMarkers.json")
        check_hash(apple["catalogSha256"], hashlib.sha256(catalog).hexdigest(), "Apple katalog kaynağı")
    check_hash(apple["archiveSha256"], hash_file(folder / "iPhone-kaynak.zip"), "Apple kaynak ZIP")
    return count


def check_windows(rec, kit_folder, kit, acceptance):
    archive = kit_folder / "KalipAtolyesi-YEREL.zip"
    need(kit["scope"] == "local-only", "Yerel Windows kiti gerekli")
    digest = hash_file(archive)
    check_hash(kit["sha256"], digest, "kit.json")
    check_hash(rec["kitSha256"], digest, "Windows ZIP")
    with ZipFile(archive) as z:
        need(z.read("KalipAtolyesi/COMMIT.txt").decode().strip() == rec["binarySource"], "ZIP sürümü farklı")
    installer = read(kit_folder / "kurulum.json")
    outer = hash_file(kit_folder / "KalipAtolyesi-Kurulum.zip")
    need(installer["commit"] == kit["commit"] and installer["scope"] == "local-only", "Kurulumun sürümü farklı")
    check_hash(installer["payloadSha256"], digest, "Kurulum içeriği")
    check_hash(installer["bundleSha256"], outer, "Kurulum doğrulama kaydı")
    check_hash(rec["installer"]["bundleSha256"], outer, "Teslimdeki kurulum")
    result_file, capture_file = acceptance / "result.json", acceptance / "accept.json"
    result, capture = read(result_file), read(capture_file)
    binary = kit_folder / "KalipAtolyesi/TekstilCAD.Studio.exe"
    need(Path(result["executable"]).resolve() == binary.resolve() and
         Path(result["report"]).resolve() == capture_file.resolve(), "WPF kanıtı bu kit veya koşuya ait değil")
    need(result["status"] == "PASS" and result["productionApproved"] is False and result["physicalOutput"] is False and
         capture["ok"] is True and capture["productionApproved"] is False, "WPF sonucu uygun değil")
    wpf = rec["WPF"]
    executable = hash_file(binary)
    check_hash(result["sha256"], executable, "WPF kaynağı")
    check_hash(wpf["executableSha256"], executable, "WPF çalıştırılabilir dosyası")
    check_hash(wpf["captureReportSha256"], hash_file(capture_file), "WPF yakalama kaydı")
    check_hash(wpf["resultReportSha256"], hash_file(result_file), "WPF özet kaydı")
    jobs = list((acceptance / "jobs").rglob("marker.json"))
    need(wpf["checks"] == result["checks"] == len(capture["checks"]) > 0 and
         wpf["jobs"] == result["jobs"] == len(jobs) > 0, "WPF denetim veya iş sayısı farklı")


def check_page_metrics(summary, pages):
    closed_paths = 0
    deltas = []
    for page in pages:
        paths, delta = page["closedMarkPaths"], page["maxDeltaMm"]
        need(type(paths) is int and paths >= 0, "Geçersiz kapalı işaret yolu adedi")
        need(type(delta) in (int, float) and math.isfinite(delta) and delta >= 0, "Geçersiz pafta sapması")
        closed_paths += paths
        deltas.append(delta)
    need(type(summary["closedBastingPaths"]) is int and summary["closedBastingPaths"] == closed_paths,
         "Kapalı işaret yollarının toplam adedi farklı")
    need(deltas and type(summary["maxDeltaMm"]) in (int, float) and summary["maxDeltaMm"] == max(deltas),
         "Paftalardaki en büyük sapma farklı")


def check_geometry(folder, rec, geometry_file, circle_series=None):
    geo, measured = read(geometry_file), read(folder / "telefon-konum.json")
    check_hash(rec["geometry"]["reportSha256"], hash_file(geometry_file), "Geometri raporu")
    check_hash(rec["phone"]["reportSha256"], hash_file(folder / "telefon-konum.json"), "Telefon konum raporu")
    need(geo["ok"] is True and geo["productionApproved"] is False and geo["physicalFitVerified"] is False and
         measured["deviceTested"] is False and measured["physicalScaleTested"] is False, "Geometri onay kapsamı farklı")
    phone = {(row["model"], row["size"]): row for row in measured["jobs"]}
    original = {(row["model"], row["size"]): row for row in geo["jobs"]}
    expected = {(model, size) for model in ("duzetek", "olcupantolon") for size in range(32, 63, 2)}
    expected.update((model, 36) for model in ("bluz", "elbise", "ceket", "pantolon"))
    need(("circleSeries" in rec) == bool(circle_series), "Kloş etek teslim kapsamı farklı")
    if circle_series:
        expected.update({("etek", 36), ("etek", 38)})
        circle = rec["circleSeries"]
        check_hash(circle["seriesSha256"], hash_file(circle_series / "series.json"), "Kloş etek seri kaydı")
        need(circle["model"] == "etek" and circle["sizes"] == [36, 38] and
             set(circle["sources"]) == {"36", "38"} and circle["physicalFitVerified"] is False and
             circle["productionApproved"] is False, "Kloş etek numune kapsamı farklı")
    need(len(measured["jobs"]) == len(geo["jobs"]) == len(expected) and
         phone.keys() == original.keys() == expected, "Telefon ve geometri raporlarında model/beden listesi farklı")
    check_page_metrics(rec["geometry"], (page for job in geo["jobs"] for page in job["pages"]))
    sheets = cuts = grains = 0
    with (ZipFile(folder / "Telefon.zip") as flat, ZipFile(folder / "Kayitli-modeller.zip") as registered,
          ZipFile(folder / "Numune.zip") as samples):
        for identity, row in phone.items():
            g = original[identity]
            z = {"Telefon.zip": flat, "Kayitli-modeller.zip": registered}[row["archive"]]
            raw = z.read(row["folder"] + "/marker.json")
            job = json.loads(raw, object_pairs_hook=unique)
            need((job["model"], job["size"]) == identity and g["ok"] is True and job["deviceSent"] is False,
                 "Marker/geometri kimliği veya cihaz durumu farklı")
            check_hash(g["markerSha256"], hashlib.sha256(raw).hexdigest(), row["folder"] + "/marker.json")
            if identity[0] == "etek":
                size = identity[1]
                source = circle_series / f"EUR-{size}"
                prefix = f"Klosetek/EUR-{size}/"
                need(z is flat and row["folder"] + "/" == prefix and
                     raw == samples.read(prefix + "marker.json") == (source / "marker.json").read_bytes() and
                     job["physicalFit"] is False and job["productionApproved"] is False,
                     "Kloş etek arşiv, pafta ve kaynak kaydı farklı")
                source_sha = hash_file(source / "kalip.json")
                for value in (circle["sources"][str(size)], g["patternSha256"], job["sources"]["kalip.json"]):
                    check_hash(value, source_sha, "Kloş etek kalıp kaynağı")
                for name in ("review.tcad", "kalip.dxf", "pastal.pdf", "pastal-01.plt", "pastal-02.plt"):
                    check_hash(hashlib.sha256(samples.read(prefix + name)).hexdigest(),
                               hash_file(source / name), prefix + name)
            digest = hashlib.sha256(z.read(row["folder"] + "/telefon.pdf")).hexdigest()
            check_hash(row["pdfSha256"], digest, "Konum raporundaki PDF")
            check_hash(job["mobileSha256"], digest, "Marker içindeki PDF")
            for paper, screen, plot in zip(job["layouts"], row["sheets"], g["pages"], strict=True):
                qty = len(paper["pieces"])
                need(qty == screen["cuts"] == screen["grain"] == plot["contours"] and
                     all(len(p["grain"]) == 2 for p in paper["pieces"]), "Paftadaki kesim veya iplik adedi farklı")
                sheets += 1
                cuts += qty
                grains += screen["grain"]
    counts = (len(phone), sheets, cuts, grains)
    target = (38, 79, 208, 208) if circle_series else (36, 75, 200, 200)
    need(counts == target == tuple(measured[k] for k in ("jobCount", "sheetCount", "cutCount", "grainCount")),
         "Kaynak konum ölçümlerinin toplamları farklı")
    need(counts == tuple(rec["phone"][k] for k in ("jobs", "sheets", "cutContours", "grainLines")) and
         counts[:3] == tuple(rec["geometry"][k] for k in ("jobs", "sheets", "cutContours")), "Teslimdeki konum sayıları farklı")
    if circle_series:
        catalog = read(folder / "telefon-katalog-kontrol.json")
        need((catalog["models"], catalog["bookmarks"], catalog["sheetPages"], catalog["qualityPages"]) ==
             (counts[0], counts[0], counts[1], counts[0] * 3) and
             catalog["pages"] == catalog["sheetPages"] + catalog["qualityPages"] + catalog["indexPages"],
             "Katalog ve aktarım kaydında farklı sayfalar var")
    return counts


def verify(args):
    folder = args.folder
    rec = read(folder / "kayit.json")
    need(all(rec[k] is False for k in ("realIPhoneTested", "physicalPlotter", "productionApproved")),
         "Cihaz, plotter veya üretim onayı doğrulanmamış")
    check_files(folder, rec["packagesAndIndex"], FULL)
    kit = read(args.kit / "kit.json")
    apple = read(folder / "apple-kaynak.json")
    need(apple["deviceTested"] is False, "Apple kaynağı fiziksel cihaz onayı içeriyor")
    count = check_history(folder, rec, kit, apple)
    check_windows(rec, args.kit, kit, args.acceptance)
    counts = check_geometry(folder, rec, args.geometry, args.circle_series)
    print(json.dumps({"status": "PASS", "files": len(rec["packagesAndIndex"]), "commits": count,
                      "wpfChecks": rec["WPF"]["checks"], "wpfJobs": rec["WPF"]["jobs"],
                      "phone": counts}))


def self_test():
    def rejects(action):
        try:
            action()
        except ValueError:
            return
        raise AssertionError("Bozuk kayıt kabul edildi")

    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        data = root / "pafta.txt"
        data.write_text("Ön pafta", encoding="utf-8")
        good = {data.name: hash_file(data)}
        check_files(root, good, {data.name})
        rejects(lambda: check_files(root, {data.name: "0" * 64}, {data.name}))
        git(root, "init", "-q")
        commits = []
        for message in ("Başlangıç", "Ölçü ve iplik yönü"):
            git(root, "-c", "user.name=Test", "-c", "user.email=test@localhost.invalid", "-c",
                "commit.gpgSign=false", "commit", "--allow-empty", "-qm", message)
            commits.append(git(root, "rev-parse", "HEAD").decode().strip())
        base, delivery = commits
        history = root / "commitler.txt"
        subject = git(root, "log", "-1", "--format=%h %s").decode("utf-8")
        history.write_text(subject, encoding="utf-8")
        need(history_text(root, base, delivery, history) == 1, "Geçerli UTF-8 kaydı okunamadı")
        history.write_text(subject.replace("iplik", "yanlış"), encoding="utf-8")
        rejects(lambda: history_text(root, base, delivery, history))
    pages = [{"closedMarkPaths": 1, "maxDeltaMm": 0.017}, {"closedMarkPaths": 2, "maxDeltaMm": 0.012}]
    valid = {"closedBastingPaths": 3, "maxDeltaMm": 0.017}
    check_page_metrics(valid, pages)
    rejects(lambda: check_page_metrics({**valid, "closedBastingPaths": 2}, pages))
    rejects(lambda: check_page_metrics({**valid, "maxDeltaMm": math.nextafter(0.017, 0.0)}, pages))
    print("PASS: UTF-8 Git geçmişi, SHA-256, kapalı işaret yolu toplamı ve en büyük pafta sapması")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("folder", "kit", "acceptance", "geometry"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--circle-series", type=Path)
    args = parser.parse_args()
    if args.self_test:
        self_test()
    elif all((args.folder, args.kit, args.acceptance, args.geometry)):
        verify(args)
    else:
        parser.error("--folder, --kit, --acceptance, --geometry veya --self-test gerekli")
