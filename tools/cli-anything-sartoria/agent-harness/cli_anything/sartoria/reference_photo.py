"""Exact registered photos only. Produce isolated local paper studies and CAD reviews."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from . import core, review, settings
from .atolye import _validate
from .marker import _new_output, _write
from .photo_source import _local, _read
from .sheet import require


# Reviewed version 1 of the three photo-to-design bindings. The catalogue also
# pins the original photo and every supporting design/construction document.
_CATALOG = "e627929ba63360ff18d2c70df96248342c795f5cbeeb17b19f124e398855985b"
_FAMILIES = {("bluz",), ("elbise",), ("ceket","pantolon")}
# Templates, physical copies, V notches and the registered study length (mm).
_TARGETS = {"bluz":(7,14,22,700), "elbise":(14,16,90,1100),
            "ceket":(12,21,35,620), "pantolon":(3,5,18,1120)}
_FLAGS = dict(productionApproved=False, nativeVerified=False, physicalFit=False, deviceSent=False)


def _resolve(photo, size, root):
    require(type(size) is int and size == 36, "Bu üç tasarım yalnız EUR 36 bedenine bağlı.")
    photo = _local(photo, limit=36)
    require(photo.suffix.lower() in (".png",".jpg",".jpeg",".webp",".bmp"), "Yerel ürün fotoğrafı seçin.")
    stamp = core.digest(photo)
    catalog = root / "work/kalip-ustalik/foto-kaynak/baglar.json"
    book = _read(catalog, _CATALOG)
    families = [tuple(r["kinds"]) for r in book["items"]]
    require(book["version"] == 1 and len(families)==3 and set(families)==_FAMILIES,
            "Referans kataloğu beklenen üç çizim ailesini içermiyor.")
    matches = [r for r in book["items"] if r["sha256"] == stamp]
    require(len(matches)==1, "Fotoğraf üç kayıtlı tasarımdan biriyle birebir eşleşmiyor.")
    entry = matches[0]
    require(entry["reference"] and entry["evidenceRecords"] and entry["details"] and entry["limits"]
            and set(entry["measurements"])==set(entry["kinds"]), "Tasarım veya ölçü dayanağı eksik.")
    sources = {photo:stamp, catalog:_CATALOG}
    for item in [entry,*entry["evidenceRecords"]]:
        path = _local(Path(item["path"]),limit=64)
        require(core.digest(path)==item["sha256"], f"Referans dosyası değişmiş. {path.name}")
        sources[path] = item["sha256"]
    tools = root / "tools/kalip_atolye"
    for name in ("atolye","referans","cizim","pay","pafta","gorsel","foto_esle","foto_kart"):
        path = _local(tools / (name+".py"))
        sources[path] = core.digest(path)
    table = _local(root / "NEW_MODEL_BODY_STANDARD.json")
    sources[table] = core.digest(table)
    rows = [r for r in _validate(root) if r["eur"]==size]
    require(rows==[book["bodyReferenceCm"]], "Referans ile güncel EUR 36 satırı farklı.")
    return entry, rows[0], sources, stamp, book


# Never invoke referans.build, the default output directory or archive search.
# Only the trusted registry can select a kind. All worker outputs go to stage.
_WORKER = """
import json, sys
from pathlib import Path
tools, stage = map(Path, sys.argv[1:3])
body = json.loads(sys.argv[3])
kinds = sys.argv[4:]
if body["eur"] != 36 or kinds not in (["bluz"],["elbise"],["ceket","pantolon"]):
    raise ValueError("Tanımsız çizim ailesi.")
sys.path.insert(0, str(tools))
import atolye, referans
for module in (atolye,referans):
    if Path(module.__file__).resolve() != tools/(module.__name__+".py"):
        raise ValueError("Beklenmeyen atölye modülü.")
results=[]
for kind in kinds:
    sub=atolye.draw(kind,36,{},base=stage)
    if sub.resolve(strict=True).parent!=stage:
        raise ValueError("Geçersiz çizim klasörü.")
    drawing, evidence=referans.verify(sub, body)
    if drawing["kind"]!=kind or evidence["folder"]!=sub.name:
        raise ValueError("Çizim ile tasarım bağı farklı.")
    results.append(evidence)
print(json.dumps(results, ensure_ascii=False, allow_nan=False))
"""


def _draw(root, temp, stage, body, kinds):
    env = {k:v for k,v in os.environ.items() if not k.upper().startswith("PYTHON")}
    env.update(TEMP=str(temp),TMP=str(temp),TMPDIR=str(temp),PYTHONDONTWRITEBYTECODE="1",
               PYTHONNOUSERSITE="1",PYTHONSAFEPATH="1")
    args = [str(settings.PYTHON),"-I","-B","-X","utf8","-c",_WORKER,
            str(root / "tools/kalip_atolye"),str(stage),json.dumps(body),*kinds]
    try:
        proc = subprocess.run(args, cwd=temp, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                              encoding="utf-8", timeout=300, check=False,
                              creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    except subprocess.TimeoutExpired as exc:
        raise ValueError("Referans çizimi süre sınırını aştı.") from exc
    if proc.returncode:
        reason = proc.stderr.strip().splitlines()
        raise ValueError("Referans çizimi doğrulanamadı. " + (reason[-1][:250] if reason else ""))
    results = json.loads(proc.stdout,object_pairs_hook=core._strict_object)
    require(isinstance(results,list) and [r["kind"] for r in results]==kinds
            and sorted(p.name for p in stage.iterdir())==sorted(r["folder"] for r in results),
            "Çizim ailesi eksik veya beklenmeyen bir çıktı var.")
    return results


def _review_one(root, stage, out, body, result, sources):
    kind, name = result["kind"],result["folder"]
    require(re.fullmatch(kind+r"-36-\d{8}-\d{6}-[0-9a-f]{6}",name), "Çizim adı beklenen modele ait değil.")
    sub = _local(stage/name,folder=True)
    record = _read(sub/"kayit.json",result["sha256"])
    files = record["files"]
    required = {"kalip.json","kalip.dxf","kalip.pdf","yontemler.json","olcu.csv"}
    require(required <= files.keys() and set(files)|{"kayit.json"} == {p.name for p in sub.iterdir()},
            "Çizim dosyaları eksik veya kayıttan farklı.")
    for filename, stamp in files.items():
        path = _local(sub/filename,limit=64)
        require(path.parent==sub and core.digest(path)==stamp, "Pafta dosyası doğrulanamadı.")
        sources[path] = stamp
    sources[sub/"kayit.json"] = result["sha256"]
    for filename, stamp in record["sources"].items():
        path = _local(root/filename,limit=64)
        require(path.is_relative_to(root) and sources.setdefault(path,stamp)==stamp,
                "Çizim kaynakları tutarsız.")
    pattern = _read(sub/"kalip.json",files["kalip.json"])
    totals = pattern["totals"]
    require(record["kind"]==kind==pattern["kind"] and record["size"]==pattern["size"]==36
            and record["basis"]=="study_only" and record["options"]==pattern["params"]
            and record["totals"]==result["totals"]==totals and pattern["body"]==body
            and pattern["units"]=="mm" and all(pattern[k] is False for k in ("nativeVerified","physicalFit","productionApproved"))
            and (totals["templates"],totals["units"],totals["notches"],pattern["params"]["lengthMm"])==_TARGETS[kind],
            "Şablon, beden, boy veya kesim adedi referanstan farklı.")
    methods = _read(sub/"yontemler.json",files["yontemler.json"])
    require(methods["model"]["name"]==kind and methods["model"]["revision"]==pattern["studyId"]
            and methods["bodyReference"]["selectedRows"]==[body], "Yöntem kaydı çizime bağlı değil.")

    # This rechecks every ordered DXF path and reopens the CAD project with
    # coordinates. Keep the two review files separate from the original sheet.
    cad = sub/"inceleme"
    report = review.create(sub/"kalip.json",sub/"kalip.dxf",cad)
    actual = core.inspect(cad/"review.tcad")
    closed = [p for p in actual["pieces"] if p["closed"]]
    require(report["model"]==kind and report["size"]==36 and report["status"]=="review_only"
            and report["reviewSha256"]==actual["fileHash"] and report["manifestSha256"]==result["sha256"]
            and report["sha256"]=={"json":files["kalip.json"],"dxf":files["kalip.dxf"]}
            and len(closed)==totals["templates"] and sum(p["quantity"] for p in closed)==totals["units"]
            and sum(p["notches"] for p in closed)==totals["notches"],
            "Yeniden açılan CAD dosyası referansla uyuşmuyor.")
    sources[cad/"review.tcad"] = actual["fileHash"]
    sources[cad/"review.json"] = core.digest(cad/"review.json")
    target = out/name
    paths = dict(pattern="kalip.json",dxf="kalip.dxf",pdf="kalip.pdf",methods="yontemler.json",
                 measurements="olcu.csv",record="kayit.json",tcad="inceleme/review.tcad",review="inceleme/review.json")
    return dict(folder=str(target),model=kind,size=36,templates=totals["templates"],quantity=totals["units"],
                declaredNotches=totals["notches"],lengthMm=pattern["params"]["lengthMm"],
                status="review_only",details=result["details"],studyId=pattern["studyId"],
                manifestSha256=result["sha256"],reviewSha256=actual["fileHash"],
                files={k:str(target/v) for k,v in paths.items()},**_FLAGS)


def run_reference(photo, size, out):
    """Publish a complete registered study or leave the new destination absent."""
    require(settings.CONFIGURED, "Kayıtlı yerel atölye gerekli.")
    root = _local(settings.WORKSPACE,folder=True)
    target = Path(out).expanduser()
    _local(target.parent,folder=True)
    require(":" not in target.name and not target.name.endswith((" ",".")) and not target.is_reserved(),
            "Geçersiz çıktı klasörü.")
    out = _new_output(target)
    entry, body, sources, stamp, catalog = _resolve(photo,size,root)
    protected = [root,*(Path(r["path"]).parent for r in catalog["items"])]
    require(not any(out.is_relative_to(p) for p in protected),
            "Kaynak arşivi dışında yeni bir çıktı klasörü seçin.")

    with tempfile.TemporaryDirectory(dir=out.parent,prefix=".referans-") as scratch:
        temp = Path(scratch)
        stage = temp/"result"
        stage.mkdir()
        results = _draw(root,temp,stage,body,entry["kinds"])
        jobs = [_review_one(root,stage,out,body,row,sources) for row in results]
        data = dict(schema=1,status="review_only",folder=str(out),size=size,body=body,photoSha256=stamp,
                    reference=entry["reference"],match="exact_sha256",catalogSha256=_CATALOG,
                    evidenceRecords=entry["evidenceRecords"],measurements=entry["measurements"],
                    limits=entry["limits"],details=entry["details"],jobs=jobs,
                    templates=sum(j["templates"] for j in jobs),quantity=sum(j["quantity"] for j in jobs),
                    **_FLAGS)
        _write(stage/"reference.json",data)
        require(all(core.digest(_local(path,limit=64))==sha for path,sha in sources.items()),
                "Referans, çizim veya dayanak işlem sırasında değişti.")
        require(not os.path.lexists(out),"Çıktı klasörü artık kullanımda.")
        stage.rename(out)
    return data
