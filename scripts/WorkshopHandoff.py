"""Produce an offline operator index and two allowlisted, read-back-checked sample archives."""
import argparse
import ast
from collections import Counter
import hashlib
from html import escape as h
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

WORK = Path(__file__).resolve().parents[1] / "work"
STATUS = {"pass":"Geçti", "blocked":"Kanıt eksik", "failed":"Başarısız", "not_run":"Yapılmadı"}
SIZES = tuple(range(32, 63, 2))
CIRCLE_SIZES = (36, 38)
CIRCLE_PHOTO = "31cbc7bac108ade9c4d9c7bbb2823db93bdda4afba50c2d32bf592daaeafe1d2"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def cut_evidence_version(engine, filename, constant):
    """Identify capability in the archived kit without executing its modules."""
    path = engine / filename
    need(path.is_file(), f"Paketteki kalıp modülü eksik: {filename}")
    module = ast.parse(path.read_text(encoding="utf-8-sig"))
    values = [node.value for node in module.body if isinstance(node, ast.Assign)
              and any(isinstance(target, ast.Name) and target.id == constant for target in node.targets)]
    if not values:
        return 0
    need(len(values) == 1 and isinstance(values[0], ast.Constant)
         and type(values[0].value) is int and values[0].value == 1,
         f"{filename} içindeki {constant} kanıt sürümü desteklenmiyor.")
    return 1


def need(condition, text):
    if not condition:
        raise ValueError(text)


def checked(path, stamp):
    need(path.is_file() and not path.is_symlink() and path.resolve().parent==path.parent, str(path))
    data = path.read_bytes()
    need(digest(data) == stamp.lower(), "Dosya değişti " + path.name)
    return data


def child(name, exists=True):
    p = WORK / name
    need(not Path(name).is_absolute() and p.resolve().is_relative_to(WORK) and p.resolve()==p,
         "Çalışma alanı dışında yol.")
    if exists:
        need(p.exists(), "Kaynak bulunamadı " + name)
    return p


def rel(folder):
    return h("../" + folder.relative_to(WORK).as_posix(), quote=True)


def circle_source(value):
    source = Path(value)
    if source.is_absolute() or source.parts[:1] == ("work",):
        source = source.absolute().relative_to(WORK)
    elif source.parts[:1] != ("photo-journey",) and not (WORK / source).is_dir():
        source = Path("photo-journey") / source
    return child(str(source))


def tr_num(x):
    return f"{x:.1f}".replace(".",",")


def verify_kit(folder, kit):
    app = folder / "KalipAtolyesi"
    need(kit["scope"] == "local-only" and (app/"COMMIT.txt").read_text().strip() == kit["commit"],
         "Windows paketi yanlış sürümde.")
    paths = {x.relative_to(folder).as_posix(): x for x in app.rglob("*") if x.is_file()}
    with ZipFile(folder / "KalipAtolyesi-YEREL.zip") as bundle:
        files = [i for i in bundle.infolist() if not i.is_dir()]
        need(len(files) == len(paths) and {i.filename for i in files} == paths.keys(),
             "Arşivdeki dosyalar sınanan kurulumla uyuşmuyor.")
        for info in files:
            path = paths[info.filename]
            need(path.resolve() == path and path.stat().st_size == info.file_size,
                 "Sınanan uygulamanın dosya boyutu değişti.")
            with path.open("rb") as left, bundle.open(info) as right:
                need(hashlib.file_digest(left, "sha256").digest() == hashlib.file_digest(right, "sha256").digest(),
                     "Arşivdeki dosya değişti " + info.filename)


def verify_row(job, row, record, body, meta, directory, series, inputs):
    need(Path(job["folder"]).resolve() == directory and job["mode"] == record["inputMode"] in ("saved", "generated")
         and all(job[k] == record[k] for k in ("model","size","lengthMm","widthMm","sets","quantity",
                                              "templates","deviceSent","productionApproved","photoSha256"))
         and all(record[k] == inputs[k] for k in ("lengthMm","widthMm","sets","photoSha256")),
         "Ana serideki girdi veya kesim adedi değişti.")
    need(row["size"] == meta["size"] == record["size"] == body["size"] and meta["model"] == record["model"]
         and row["templates"] == record["templates"] and row["tcadSha256"] == meta["reviewSha256"]
         and body["tableSha256"] == series["tableSha256"]
         and row["body"] == dict(eur=body["size"], **{k:body[k] for k in ("bustCm","waistCm","hipCm")}),
         "Seri, beden ve CAD bağı doğrulanamadı.")


def build(args, output):
    archive = child(args.kit)
    kit = json.loads((archive / "kit.json").read_bytes())
    checked(archive/"KalipAtolyesi-YEREL.zip",kit["sha256"])
    photos = child("photo-journey/" + args.acceptance)
    acceptance = json.loads((photos/"result.json").read_text(encoding="utf-8-sig"))
    need(acceptance["status"]=="PASS" and acceptance["checks"]>=35 and
         Path(acceptance["executable"]).resolve() == archive/"KalipAtolyesi/TekstilCAD.Studio.exe",
         "Paket kabulü gerekli.")
    checked(Path(acceptance["executable"]), acceptance["sha256"].lower())
    verify_kit(archive, kit)
    proof = json.loads(child(args.geometry).read_text(encoding="utf-8-sig"))
    need(proof["ok"] and not proof["productionApproved"],"Bağımsız okuma başarısız.")
    jobs = {Path(x["folder"]).resolve():x for x in proof["jobs"]}
    rows, panels = [], []
    totals = Counter()
    inputs = [("Etek", "duzetek", child("photo-journey/" + args.skirt), SIZES),
              ("Pantolon", "olcupantolon", child("photo-journey/" + args.pants), SIZES)]
    if args.circle_series:
        inputs.append(("Klosetek", "etek", args.circle_series, CIRCLE_SIZES))
    with ZipFile(output/"Telefon.zip","x",ZIP_DEFLATED) as phone, ZipFile(output/"Numune.zip","x",ZIP_DEFLATED) as paper:
        for section, kind, series, selection in inputs:
            sizes = list(selection)
            title = "Kloş etek" if kind == "etek" else section
            master = json.loads((series/"series.json").read_bytes())
            need(master["sizes"]==sizes and master["sizeEvidence"]["uniqueGeometry"]==len(sizes) and
                 not master["productionApproved"] and not master["deviceSent"],"Bedenlerin tamamı gerekli.")
            proof_rows = master["sizeEvidence"]
            need(Path(master["folder"]).resolve() == series and proof_rows["independentRows"] == len(sizes)
                 and proof_rows["sizes"] == sizes and not proof_rows["productionApproved"]
                 and [j["size"] for j in master["jobs"]] == [r["size"] for r in proof_rows["rows"]] == sizes,
                 "Beden sırası veya seri kaydı farklı.")
            for size, job, row in zip(sizes, master["jobs"], proof_rows["rows"], strict=True):
                d = series / f"EUR-{size}"
                independent = jobs[d]
                need(independent["ok"], "Bağımsız çizim kontrolü geçmedi.")
                raw = checked(d/"marker.json",independent["markerSha256"])
                record = json.loads(raw)
                need(record["model"]==kind and record["size"]==size and not record["physicalFit"] and
                     not record["productionApproved"] and not record["deviceSent"],"Numune sürümü gerekli.")
                quality = record["quality"]
                checks = quality["checks"]
                status = Counter(x["status"] for x in checks)
                need(len(checks)==len({r["id"] for r in checks})==13 and status==Counter(quality["counts"]) and
                     not status["failed"] and not quality["productionApproved"],"Denetim kaydı eksik.")
                evidence = {r["id"]:r["evidence"] for r in checks}
                need(evidence["all-sizes"]["seriesSizes"]==sizes and evidence["all-sizes"]["independentRows"]==len(sizes),
                     "Eksik seri kanıtı.")
                meta = json.loads(checked(d/"review.json", record["reviewMetadataSha256"]))
                verify_row(job, row, record, evidence["body"], meta, d, proof_rows, master["jobs"][0])
                fit = evidence["fabric-ease"]
                if kind == "etek":
                    pattern = json.loads(checked(d/"kalip.json", record["sources"]["kalip.json"]))
                    need(record["photoSha256"] == CIRCLE_PHOTO and
                         (record["lengthMm"], record["widthMm"], record["sets"]) == (680, 1500, 1) and
                         (record["templates"], record["quantity"]) == (3, 4) and
                         (pattern["kind"], pattern["size"], pattern["params"]["arcDeg"]) == (kind, size, 142) and
                         abs(evidence["design"]["arcDeg"] - 142) < 1e-6 and fit["netHipMm"] is None and
                         abs(fit["netClosedWaistMm"] - 10*row["body"]["waistCm"] - 20) <= .01 and
                         meta["sha256"]["json"] == independent["patternSha256"] == record["sources"]["kalip.json"],
                         "Kloş etek fotoğrafı, açısı, bel çevresi veya kaynak çizimi farklı.")
                hip = "Prova bekliyor" if kind == "etek" else tr_num(fit["netHipMm"]/10)
                prefix = f"{section}/EUR-{size}/"
                phone.writestr(prefix+"marker.json",raw)
                paper.writestr(prefix+"marker.json",raw)
                phone.writestr(prefix+"telefon.pdf",checked(d/"telefon.pdf",record["mobileSha256"]))
                hashes = {"pastal.pdf":record["pdfSha256"],"kalip.dxf":record["sources"]["kalip.dxf"],
                          "review.tcad":meta["reviewSha256"]}
                for i,page in enumerate(record["layouts"],1):
                    name = f"pastal-{i:02d}.plt"
                    need(name==page["plt"] and independent["pages"][i-1]["sha256"]==page["pltSha256"],
                         "Pafta bağı kopuk.")
                    hashes[name] = page["pltSha256"]
                for file, stamp in hashes.items():
                    paper.writestr(prefix+file,checked(d/file,stamp))
                totals.update(jobs=1, pieces=record["quantity"], sheets=len(record["layouts"]))
                a = rel(d)
                if size==36:
                    checked(d/"pastal.png",record["previewSha256"])
                    panels.append(f'<figure><img alt="{title} pastalı" src="{a}/pastal.png"><figcaption>{title} · EUR 36 · {record["lengthMm"]} mm</figcaption></figure>')
                steps = "".join(f'<li><b class="{x["status"]}">{STATUS[x["status"]]}</b><span>{h(x["name"])}<small>{h(x["message"])}</small></span></li>' for x in checks)
                rows.append(f"""<tr data-model="{kind}" data-size="{size}" data-tcad-sha256="{meta['reviewSha256']}">
<td>{title}</td><td><strong>{size}</strong></td><td>{tr_num(fit['netClosedWaistMm']/10)}</td><td>{hip}</td>
<td><details><summary>{status['pass']} geçti · {status['blocked']} eksik · {status['not_run']} yapılmadı</summary><ol>{steps}</ol></details></td>
<td class="links"><a href="{a}/telefon.pdf">Telefon</a><a href="{a}/pastal.pdf">1:1 PDF</a><a href="{a}/review.tcad">CAD</a><a href="{a}/kalip.dxf">DXF</a></td></tr>""")
    need(totals["jobs"] == sum(len(group[-1]) for group in inputs), "Beklenmeyen örnek sayısı.")
    registered = registered_models(output, photos) if args.include_registered else ""
    if args.edited_samples:
        registered += edited_samples(output, args)
    if args.include_registered:
        subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).with_name("PhoneCatalog.py")),
                        "--handoff", str(output), "--pdf-site",
                        str(archive / "KalipAtolyesi/Sartoria/runtime/pdf-site"), *args.circle_options], check=True)
    write_index(output, archive, photos, kit["commit"], totals, panels, rows, registered)

def edited_samples(output, args):
    """Ship the two tested revisions without including test folders or original photographs."""
    package = output / "Duzenlenmis-kaliplar.zip"
    with ZipFile(package, "x", compression=ZIP_DEFLATED) as archive:
        for model, prefix, series in (("duzetek", "Etek", args.skirt), ("olcupantolon", "Pantolon", args.pants)):
            folder = child(args.edited_samples) / model / "new"
            data = (folder / "edited-marker.json").read_bytes()
            job = json.loads(data)
            source = child("photo-journey/" + series) / "EUR-36/marker.json"
            need(job["sourceMarkerSha256"] == digest(source.read_bytes()) and job["kind"] == "edited-marker"
                 and job["model"] == model and job["size"] == 36 and job["productionApproved"] is False
                 and job["deviceSent"] is False and job["physicalFit"] is False
                 and job["files"]["saved.tcad"] == job["editedCadSha256"], "Düzenlenmiş numune kaynağı farklı.")
            names = {"saved.tcad", "pastal.pdf", "telefon.pdf", "pastal.png"}
            for n in range(1, len(job["layouts"])+1):
                names.update((f"pastal-{n:02}.plt", f"pastal-{n:02}.dxf", f"pafta-{n:02}.png"))
            need(names == set(job["files"]), "Düzenlenmiş pafta dosya listesi farklı.")
            archive.writestr(prefix + "/edited-marker.json", data)
            for name in sorted(names):
                raw = (folder / name).read_bytes()
                need(digest(raw) == job["files"][name], "Düzenlenmiş paftanın dosyası değişti.")
                archive.writestr(prefix + "/" + name, raw)
                if name == "telefon.pdf":
                    (output / f"Duzenlenmis-{prefix}.pdf").write_bytes(raw)
    with ZipFile(package) as readback:
        need(readback.testzip() is None, "Düzenlenmiş kalıp paketi geri okunamadı.")
    return ('<h2>CAD’de düzenlenmiş numuneler</h2>'
            '<p>36 beden örneklerinde bir V çıtının derinliği 0,5 mm değiştirildi. '
            'Kumaş katı ve aynalı kopyalar yeni paftalarda gösterilir.</p>'
            '<nav><a href="Duzenlenmis-kaliplar.zip">Düzenlenmiş TCAD, pastal ve çizimler</a>'
            '<a href="Duzenlenmis-Etek.pdf">iPhone · etek</a>'
            '<a href="Duzenlenmis-Pantolon.pdf">iPhone · pantolon</a></nav>')


def package_apple_sources(output):
    repo = Path(__file__).resolve().parents[1]
    pending = subprocess.check_output(["git", "status", "--porcelain", "--", "Apple"], cwd=repo)
    need(not pending.strip(), "iPhone kaynağı paketlenmeden önce değişiklikleri commit edin.")
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True, cwd=repo).strip()
    path = output / "iPhone-kaynak.zip"
    subprocess.run(["git", "archive", "--format=zip", f"--output={path}", commit, "Apple"], check=True, cwd=repo)
    with ZipFile(path) as source:
        catalog_hash = digest(source.read("Apple/TekstilCADViewer/RegisteredMarkers.json"))
    receipt = {"sourceCommit": commit, "archiveSha256": digest(path.read_bytes()),
               "catalogSha256": catalog_hash, "xcodeBuilt": False, "deviceTested": False}
    (output / "apple-kaynak.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf8")


def registered_models(output, photos):
    package_apple_sources(output)
    capture = json.loads((photos / "accept.json").read_text(encoding="utf-8-sig"))
    need(capture["ok"] and not capture["productionApproved"], "Windows model kabulü eksik.")
    cards = []
    models = (("Bluz", "Bluz", "blouse", "bluz"), ("Elbise", "Tek omuz elbise", "dress", "elbise"),
              ("Ceket", "Dantel kollu ceket", "ceket", "ceket"),
              ("Klospantolon", "Kloş pantolon", "pantolon", "pantolon"))
    with ZipFile(output / "Kayitli-modeller.zip", "x", ZIP_DEFLATED) as archive:
        for prefix, title, key, kind in models:
            folder = Path(capture[key + "Folder"])
            need(folder.resolve() == folder and folder.parent == photos / "jobs", "Model iş klasörü uyuşmuyor.")
            raw = (folder / "marker.json").read_bytes()
            job = json.loads(raw)
            need(job["model"] == kind and job["size"] == 36 and not job["deviceSent"]
                 and not job["productionApproved"] and not job["physicalFit"], "Numune kimliği farklı.")
            review = json.loads(checked(folder / "review.json", job["reviewMetadataSha256"]))
            need(job["mobileSha256"] == capture[key + "MobileSha256"].lower(), "Telefon PDF kaydı farklı.")
            hashes = {"telefon.pdf": job["mobileSha256"], "pastal.pdf": job["pdfSha256"],
                      "review.tcad": review["reviewSha256"], "kalip.dxf": job["sources"]["kalip.dxf"]}
            for i, page in enumerate(job["layouts"], 1):
                name = f"pastal-{i:02d}.plt"
                need(page["plt"] == name, "Pafta sırası farklı.")
                hashes[name] = page["pltSha256"]
            archive.writestr(prefix + "/marker.json", raw)
            for name, stamp in hashes.items():
                archive.writestr(prefix + "/" + name, checked(folder / name, stamp))
            base = rel(folder)
            links = [f'<a href="{base}/{name}">{label}</a>' for name, label in
                     (("telefon.pdf","Telefon"), ("pastal.pdf","1:1 PDF"), ("review.tcad","CAD"), ("kalip.dxf","DXF"))]
            if capture.get(key + "Screenshot"):
                shot = Path(capture[key + "Screenshot"])
                need(shot.resolve() == shot and shot.is_relative_to(photos), "Ekran görüntüsü kabul dışında.")
                links.append(f'<a href="{rel(shot)}">Windows ekranı</a>')
            cards.append(f'<section><h3>{title}</h3><p>EUR 36 · {job["templates"]} şablon · '
                         f'{job["quantity"]} kesim parçası · {len(job["layouts"])} pafta</p>'
                         f'<p class="links">{" ".join(links)}</p></section>')
    return ('<h2>Kayıtlı modeller</h2><p><a href="Kayitli-modeller.zip">Dört modelin dosyaları</a>. iPhone’da arşivi Dosyalar ile açın ve model klasöründeki telefon.pdf dosyasına dokunun.</p>'
            + "".join(cards) + '<p><a href="iPhone-kaynak.zip">SwiftUI uygulama kaynağı</a> · <a href="apple-kaynak.json">Kaynak sürümü</a></p>')


def verify_installer(archive, commit):
    bundle = archive / "KalipAtolyesi-Kurulum.zip"
    if not bundle.exists():
        return False
    receipt = json.loads((archive / "kurulum.json").read_text(encoding="utf-8-sig"))
    local_kit = json.loads((archive / "kit.json").read_bytes())
    with bundle.open("rb") as stream:
        outer_hash = hashlib.file_digest(stream, "sha256").hexdigest()
        need(receipt["scope"] == "local-only" and receipt["commit"] == commit
             and outer_hash == receipt["bundleSha256"].lower(),
             "Kurulum ZIP'i bağımsız paket testinden sonra değişmiş.")
        stream.seek(0)
        with ZipFile(stream) as package:
            members = [row.filename for row in package.infolist()]
            need(sorted(members) == sorted(["kit.json", "InstallWorkshop.ps1", "Kur.cmd",
                                            "KalipAtolyesi-YEREL.zip"]), "Kurulum paketi eksik.")
            manifest = json.loads(package.read("kit.json"))
            with package.open("KalipAtolyesi-YEREL.zip") as embedded:
                embedded_hash = hashlib.file_digest(embedded, "sha256").hexdigest()
            need(manifest["scope"] == "local-only" and manifest["commit"] == commit == local_kit["commit"]
                 and embedded_hash == manifest["sha256"].lower() == local_kit["sha256"].lower()
                 == receipt["payloadSha256"].lower(), "Kurulum paketi sınanan sürümle uyuşmuyor.")
    return True


def write_index(output, archive, photos, commit, totals, panels, rows, registered):
    installer_link = ""
    circle = totals["jobs"] == 34
    scope = "Etek ve pantolon için EUR 32–62 aralığında 16’şar beden"
    if circle:
        scope += ", kloş etek için EUR 36 ve 38 hazır"
    circle_note = ("<p><strong>Kloş etek</strong> · Kemer dâhil boy 68 cm. Fotoğraftan önerilen 142° açılımı "
                   "kâğıt provada kontrol edin. Ön ortayı kumaş katına yerleştirin. Basen oturuşu kumaş provası bekliyor. "
                   "Etek ucu biye ile temizlenir. Aşağıdaki kıvırma raporu yalnız temel etek ve pantolon serilerini kapsar.</p>"
                   if circle else "")
    if verify_installer(archive, commit):
        installer_link = f'<a href="{rel(archive)}/KalipAtolyesi-Kurulum.zip">Windows kurulumu</a>'
    page = """<!doctype html>
<html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src 'self' file:; style-src 'unsafe-inline'">
<title>Kalıp Atölyesi · Numune dosyaları</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f3f6fa;color:#112338;font:16px/1.48 'Segoe UI',system-ui,sans-serif}
main{max-width:1180px;margin:auto;padding:36px 4% 70px}header,nav,article,footer{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
header,footer{justify-content:space-between;color:#40546a;font-size:14px}header b{letter-spacing:2px;color:#14365e}
header span{padding:6px 12px;background:#fceccf;border-radius:20px;color:#824806;font-weight:600}
h1,h2{letter-spacing:-.03em;line-height:1.1}h1{font-size:clamp(35px,5vw,54px);margin:32px 0 10px}h2{margin:34px 0 8px}
p{max-width:84ch;margin:10px 0 17px;color:#354860}nav{margin:25px 0 28px}a{color:#094dbb;text-underline-offset:3px}
nav a{background:white;text-decoration:none;padding:11px 17px;border:1px solid #c9d6e7;border-radius:9px;font-weight:600}
nav a:first-child{background:#174fc9;color:white;border-color:#174fc9}a:focus-visible,summary:focus-visible{outline:3px solid #087c70}
a:hover{text-decoration:underline}figure{flex:1 1 295px;margin:0;border-radius:16px;padding:12px;background:white;border:1px solid #dee6f1}
img{width:100%;display:block;border-radius:8px}figcaption{padding:12px 6px 4px;font-weight:600}
.table{overflow:auto;border-radius:12px;border:1px solid #dbe4f0;background:white}
table{border-collapse:collapse;width:100%;font-size:14px;font-variant-numeric:tabular-nums;text-align:left}
th,td{padding:12px 14px;vertical-align:top;border-bottom:1px solid #e5ebf3}th{background:#e9eff7;font-weight:600;white-space:nowrap}
summary{cursor:pointer;font-weight:600;color:#394d65;white-space:nowrap}.links a{margin-right:14px}.links{white-space:nowrap}
ol{padding:0;min-width:285px;max-width:490px}li{display:flex;gap:10px;padding:10px 0;border-bottom:1px solid #dae4ea}
li b{color:#8a4d00;flex:0 0 82px;font-size:12px}li .pass{color:#086457}li .failed{color:#ab1429}li .not_run{color:#475469}
small{display:block;font-size:13px;color:#42546e;margin-top:3px}footer{margin-top:24px}
@media(max-width:720px){main{padding-top:18px}table,tbody,tr,td{display:block}thead{display:none}td{border:none;padding:3px 12px}tr{border-bottom:1px solid #d1ddec;padding:12px 0}td:first-child,td:nth-child(2){display:inline-block;font-size:17px}td:nth-child(2):before{content:'EUR '}td:nth-child(3):before{content:'Bitmiş bel (cm)  '}td:nth-child(4):before{content:'Bitmiş basen (cm)  '}summary{white-space:normal}.links{white-space:normal;line-height:2}nav a{flex:auto;text-align:center}}
</style></head>"""
    page += f"""<body><main>
<header><b>MONO DI TREE &nbsp; / &nbsp; KALIP ATÖLYESİ</b><span>Numune · Üretim onayı yok</span></header>
<h1>{"Kalıp ve pastal dosyaları" if registered else "Etek ve pantolon kalıpları"}</h1>
<p>{scope}. Bu seriler toplam {totals['jobs']} düzenlenebilir kalıp, {totals['sheets']} pafta ve {totals['pieces']} kesim parçası içeriyor. Her beden ayrı pastallandı.</p>
<p>Bu sayfanın bağlantıları bu bilgisayardaki çalışma klasörünü kullanır. {("Telefona tek dosya taşımak için iPhone kataloğunu seçin." if registered else "Telefonda incelemek için istediğiniz modelin telefon.pdf dosyasını taşıyın.")} Windows paketi bu bilgisayarın yerel motorunu kullanır.</p>
<nav>{installer_link}{'<a href="Telefon-katalog.pdf">iPhone · Tüm paftaları aç</a>' if registered else ''}<a href="{rel(archive)}/KalipAtolyesi-YEREL.zip">Taşınabilir Windows paketi</a><a href="Telefon.zip">Etek ve pantolon · iPhone</a><a href="Numune.zip">CAD ve paftalar</a><a href="{rel(photos)}/accept.png">Windows ekranı</a></nav>
<article>{''.join(panels)}</article>
{registered}
<h2>Bedene göre dosyalar</h2>
{circle_note}
<p><a href="kivirma-kontrol.json">Etek ve paça kıvırma ölçüleri</a> her bedendeki ön ve arka kesim parçalarının kıvrıldığında hangi hatta oturduğunu gösterir. Ölçüler milimetredir.</p>
<p>Tablodaki bel ve basen, kalıptaki dikiş hattından hesaplanan bitmiş giysi çevreleridir. Ölçü birimi cm. Yatay ve dikey cetvellerin ikisi de kâğıt üzerinde 100 mm ölçülmelidir. Telefon PDF’si ölçekli kesim için kullanılamaz.</p>
<p>Model ve bedeni seçip kontrol özetini açın. Kesim payının, dikiş eşleşmesinin ve diğer kontrollerin sonucu her model ve beden için ayrı gösterilir. Fiziksel prova yapılmadı.</p>
<section class="table"><table><thead><tr><th>Model</th><th>EUR</th><th>Bel · cm</th><th>Basen · cm</th><th>Kontrol özeti</th><th>Dosyalar</th></tr></thead><tbody>
{''.join(rows)}
</tbody></table></section>
<h2>Kullanım</h2>
<p>{("Kurulum ZIP’ini bu bilgisayarda tümüyle ayıklayıp Kur.cmd dosyasını açın. " if installer_link else "")}Taşınabilir pakette TekstilCAD.Studio.exe ile başlayın. Fotoğrafı seçtikten sonra boyu ve kullanılabilir eni milimetre cinsinden girin. Hazır CAD kopyasını düzenledikten sonra eski pastalı yeniden kullanmayın.</p>
<p>{("iPhone kataloğunda model ve bedene dokunarak paftaya ve ardından denetim sayfalarına ulaşabilirsiniz. " if registered else "")}Ayrı belgeler için Telefon.zip dosyasını Dosyalar’da açın. Her model ve beden klasöründe telefon.pdf bulunur. marker.json, uyumlu SwiftUI sürümünde açılabilir. Apple derlemesi ve fiziksel cihaz doğrulaması bekliyor.</p>
<p>Tablodaki temel etek ve temel pantolon dokuma denemeleridir. Etekte ön ortayı kumaş katına yerleştirin. Pantolonda giyenin sol fermuar tarafını kumaş yüzünde doğrulayın. PLT çıktısı deneme dosyasıdır. Plottera iş gönderilmedi.</p>
<footer>Yerel Windows paketi · {h(commit[:12])}<a href="{rel(photos)}/result.json">Paket kontrol kaydı</a></footer>
</main></body></html>"""
    import re
    for link in re.findall(r'(?:href|src)="([^"]+)"', page):
        target = (WORK / "index" / link if link.startswith("../") else output / link).resolve()
        need(target.is_relative_to(WORK) and target.is_file(), "Teslim bağlantısı geçersiz " + link)
    (output/"BASLA.html").write_text(page, encoding="utf8")


def main():
    cli = argparse.ArgumentParser()
    for key in ("kit","acceptance","geometry","skirt","pants","out"):
        cli.add_argument("--"+key, required=True)
    cli.add_argument("--include-registered", action="store_true")
    cli.add_argument("--edited-samples", help="Bağımsız CAD düzenleme kabulünün saklandığı yeni yerel klasör")
    cli.add_argument("--circle-series", type=circle_source, help="EUR 36 ve 38 kloş etek seri klasörü")
    args = cli.parse_args()
    args.circle_options = ["--circle-series", str(args.circle_series)] if args.circle_series else []
    out = child(args.out, False)
    need(out.parent==WORK and not os.path.lexists(out),"Yeni teslim dizini seçin.")
    with tempfile.TemporaryDirectory(dir=WORK,prefix="handoff-") as tmp:
        stage = Path(tmp)
        with (stage / "kivirma-kontrol.json").open("xb") as report:
            subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).with_name("HemEvidence.py")),
                            "--skirt", str(child("photo-journey/" + args.skirt)),
                            "--pants", str(child("photo-journey/" + args.pants))], stdout=report, check=True)
        build(args,stage)
        subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).with_name("TestHemHandoff.py")),
                        str(stage), *args.circle_options], check=True)
        subprocess.run([sys.executable,"-I","-B",str(Path(__file__).with_name("TestWorkshopHandoff.py")),
                        str(stage), *args.circle_options],check=True)
        if args.include_registered:
            subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).with_name("TestRegisteredHandoff.py")),
                            str(stage), str(child("photo-journey/" + args.acceptance))], check=True)
        engine = child(args.kit) / "KalipAtolyesi/Sartoria/agent-harness/cli_anything/sartoria"
        if ((engine / "trouser_fold.py").is_file()
                and cut_evidence_version(engine, "trouser_fold.py", "CUT_WING_EVIDENCE_VERSION")):
            with (stage / "pants-wing-measurements.json").open("xb") as report:
                subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).with_name("TestTrouserWingHandoff.py")),
                                str(stage)], stdout=report, check=True)
        archives = [stage / "Telefon.zip"]
        if args.include_registered:
            archives.append(stage / "Kayitli-modeller.zip")
        # Fail the handoff if the distributed PDFs lose a paper edge or shift a cut.
        with (stage / "telefon-konum.json").open("xb") as report:
            subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).with_name("VerifyPhoneArchive.py")),
                            *map(str, archives)], stdout=report, check=True)
        if args.include_registered:
            with (stage / "telefon-katalog-kontrol.json").open("xb") as report:
                subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).with_name("TestPhoneCatalog.py")),
                                str(stage), *args.circle_options], stdout=report, check=True)
            receipt_args = ["--folder", str(stage), "--kit", str(child(args.kit)),
                            "--acceptance", str(child("photo-journey/" + args.acceptance)),
                            "--geometry", str(child(args.geometry)), *args.circle_options]
            for script in ("WorkshopReceipt.py", "TestHandoffReceipt.py"):
                subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).with_name(script)),
                                *receipt_args], check=True)
            version = cut_evidence_version(engine, "circle_skirt.py", "CUT_EVIDENCE_VERSION") if args.circle_series else 0
            has_base_proof = (engine / "final_cut.py").is_file()
            need(not version or has_base_proof, "Kitte nihai CUT ölçüm modülü eksik.")
            if args.circle_series and has_base_proof:
                scope = ["--geometry", str(child(args.geometry))] if version else ["--legacy-circle"]
                subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).with_name("TestFinalCutHandoff.py")),
                                str(stage), *scope], check=True)
        stage.rename(out)
    print(out/"BASLA.html")


if __name__ == "__main__":
    main()
