"""One isolated photo study, one copy manifest, no machine transport."""
from __future__ import annotations
import json
import math
import os
from pathlib import Path
import shutil
import tempfile
import uuid

from . import core, review
from .photo_source import resolve_photo
from .sheet import fold_cut_span, require


def _write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=1), encoding="utf8")


def _copy(p, row, set_no, instance):
    code = p["id"]
    a, b = p["grain"]
    length = math.dist(a,b)
    require(length > 1e-6, f"{code} düz boy ipliği eksik.")
    vx, vy = (b[0]-a[0])/length, (b[1]-a[1])/length
    mirror = instance["mirroredFromTemplate"]
    require(not p["mirror"] or p["quantity"] == 2, "Ayna kopyası belirsiz.")
    def xy(pt):
        x,y = pt[0]-a[0],pt[1]-a[1]
        return [(x*vy-y*vx)*(-1 if mirror else 1),x*vx+y*vy]
    folded = [e for e in p["edges"] if e.get("fold")]
    require(len(folded) == int(p["method"]=="kat"), "Kumaş katı uyuşmuyor.")
    cut = list(map(xy,p["cut"]))
    require(cut[0] == cut[-1], "Kesim çevresi açık.")
    fold = list(map(xy,fold_cut_span(p,folded[0]))) if folded else []
    if fold:
        require(not mirror and all(abs(q[0]-min(v[0] for v in cut))<1e-5 for q in fold),
                "Kat ekseni ipliğe paralel ve sol sınırda olmalıdır.")
    marks=[]
    for m in p["marks"]:
        if m.get("text"):
            from .paper_output import label
            height = {"S01":6, "J05":5, "J06":5, "J07":5}.get(code)
            require(height is not None and m.get("type") == "text" and m["text"] == m.get("role") == "ÖN"
                    and len(m["points"]) == 1 and m.get("heightMm") == height and not m.get("copyScope"),
                    "Desteklenmeyen parça yazısı.")
            # Reflect the sleeve and its anchor. Both printed words read left to right.
            anchor = xy(m["points"][0])
            for stroke in label(m["text"], *anchor, m["heightMm"]/4):
                marks.append(dict(role=m["role"], text=m["text"], path=[point.copy() for point in stroke]))
            continue
        require(len(m.get("points",()))>=2, "Desteklenmeyen işaret var.")
        role=m.get("role","mark")
        mark=dict(role=role,path=list(map(xy,m["points"])))
        scope=m.get("copyScope")
        # Reflection describes geometry, not which face is up on the table.
        # Keep both transformed locations for review, never plot either one.
        if scope == "wearer-left-only" or role == "left-copy-zip-stop":
            require(code in ("M01", "M02", "T01", "T02") and role == "left-copy-zip-stop"
                    and scope in (None, "wearer-left-only"), "Yalnız pantolon fermuarı tek kopyaya ayrılabilir.")
            mark.update(copyScope="wearer-left-only",plot=False)
        else:
            require(scope is None, f"{code} işaretinin kopya yönü bilinmiyor.")
            if "plot" in m:
                require(type(m["plot"]) is bool, f"{code} işaretinin çizim durumu geçersiz.")
                mark["plot"]=m["plot"]
        marks.append(mark)
    return dict(code=code, set=set_no, copy=instance["number"], mirror=mirror,
                copyId=str(uuid.uuid5(uuid.UUID(instance["id"]),str(set_no))), sourceId=row["tcadId"],
                name=p["name"],material=p["material"],method=p["method"],
                grain=[xy(a),xy(b)],cut=cut,fold=fold,marks=marks,notches=len(p["notches"]))


def _place(group, width, job, base, index):
    # Rigid transformations only. No fitted scaling, no automatic rotation.
    req=base/f"layout-{index}.json"
    _write(req,dict(width=width,copies=[dict(id=x["copyId"],points=x["cut"][:-1]) for x in group]))
    plan=core.backend("paper-layout",req)
    places={x["id"]:x for x in plan["placements"]}
    require(len(places)==len(group), "Pastalda eksik veya fazla kopya.")
    boxes=[]
    for x in group:
        placement=places.pop(x["copyId"])
        dx,dy=placement["dx"],placement["dy"]+42
        for path in [x["cut"],x["grain"],x["fold"]]+[m["path"] for m in x["marks"]]:
            for pt in path:
                pt[0]+=dx
                pt[1]+=dy
        xs,ys=zip(*x["cut"])
        rect=(min(xs),min(ys),max(xs),max(ys))
        require(rect[0]>=11.999 and rect[1]>=53.999 and rect[2]<=width-11.999, "Pastal sınırı aşıldı.")
        for r in boxes:
            require(max(rect[0]-r[2],r[0]-rect[2],rect[1]-r[3],r[1]-rect[3])>=7.9999,
                    "Kopyalar arası boşluk yetersiz.")
        boxes.append(rect)
        require(abs(x["grain"][0][0]-x["grain"][1][0])<1e-5 and x["grain"][0][1]<x["grain"][1][1],
                "İplik yönü değişti.")
        if x["fold"]:
            require(all(abs(q[0]-12)<1e-5 for q in x["fold"]), "Kat ekseni kenardan ayrıldı.")
    length=math.ceil(max(r[3] for r in boxes)+142)
    require(length <= 4990 or len(group)>1, "Bu kâğıt parçası çok uzun.")
    area=sum(abs(sum(a[0]*b[1]-a[1]*b[0] for a,b in zip(x["cut"],x["cut"][1:])))/2 for x in group)
    return dict(widthMm=width,lengthMm=length,material=group[0]["material"],fold=bool(group[0]["fold"]),
                pieces=group,usedPercent=100*area/(length*width),plt=f"pastal-{index:02}.plt")


def _layouts(data, review_data, sets, width, folder, work):
    groups={}
    for number in range(1,sets+1):
        for piece,row in zip(data["pieces"],review_data["pieces"],strict=True):
            require(row["id"]==piece["id"], "Şablon kimliği değişti.")
            for ins in row["copies"]:
                x=_copy(piece,row,number,ins)
                # Templates on a fold share a single straight edge. Never
                # place them free in the middle of a full-width roll.
                key=(x["material"],x["copyId"] if x["fold"] else "")
                groups.setdefault(key,[]).append(x)
    result=[]
    for group in groups.values():
        while group:
            n=len(group)
            while True:
                layout=_place(group[:n],width,folder,work,len(result)+1)
                if layout["lengthMm"]<=4990:
                    break
                n//=2
                require(n>0,"Kâğıt sayfası sınırı aşıldı.")
            result.append(layout)
            group=group[n:]
    return result


def _new_output(out):
    out=Path(out).expanduser()
    require(not str(out).startswith(("//",chr(92)*2)) and out.name not in ("", ".", ".."), "Yerel yeni klasör seçin.")
    out=out.parent.resolve(strict=True)/out.name
    for root in ("C:/WearCadfe","C:/HPGL","C:/Nester","C:/Nester1","C:/NST"):
        require(not out.is_relative_to(Path(root)), "Makine ve WearCAD dizinlerine çıktı verilemez.")
    require(not os.path.lexists(out),"Sonuç klasörü zaten var.")
    return out


def run_marker(photo, size, length_mm, width_mm, sets, sheet, out, *, component=None, _in_series=False):
    from .paper_output import render
    require(type(size) is int and size in range(32,63,2) and type(sets) is int and 1<=sets<=10 and
            type(width_mm) is int and 300<=width_mm<=3200, "Beden, adet veya en geçersiz.")
    from .registered_marker import registered_kind, run_registered
    if registered_kind(Path(photo)):
        require(not _in_series, "Kayıtlı model yalnız EUR 36 bedenindedir. Seri kaydedilmedi.")
        require(sheet is None, "Kayıtlı modelin pastalı kendi doğrulanmış kalıp kaydını kullanır.")
        return run_registered(photo, size, length_mm, width_mm, sets, out, component=component)
    require(component is None, "Bileşen seçimi yalnız kayıtlı takım fotoğrafında kullanılabilir.")
    out = _new_output(out)
    with tempfile.TemporaryDirectory(dir=out.parent,prefix=".pastal-") as tmp:
        base=Path(tmp)
        folder=base/"result"
        src=resolve_photo(Path(photo),size,length_mm,Path(sheet) if sheet else None,base)
        files=["kalip.json","kalip.dxf","kayit.json","fotograf.json"]
        stamps={f:core.digest(src/f) for f in files}
        source=core.digest(Path(photo))
        study=json.loads((src/"fotograf.json").read_text("utf-8-sig"))
        require(study["trace"]["inputSha256"]==source,"Fotoğraf kaynağı değişti.")
        review.create(src/"kalip.json",src/"kalip.dxf",folder)
        meta=json.loads((folder/"review.json").read_text("utf-8"))
        data=json.loads((src/"kalip.json").read_text("utf-8-sig"))
        require(data["size"]==size and meta["sha256"]["json"]==stamps["kalip.json"]
                and meta["sha256"]["dxf"]==stamps["kalip.dxf"],"Kaynak sürümü değişti.")
        layouts=_layouts(data,meta,sets,width_mm,folder,base)
        count=sum(len(l["pieces"]) for l in layouts)
        require(count==sets*meta["quantity"],"Kesim adedi ile kopyalar farklı.")
        for name in files:
            shutil.copyfile(src/name,folder/name)
        job=dict(schema=1, status="paper_review",model=data["kind"],size=size,lengthMm=length_mm,
                 sets=sets,widthMm=width_mm,templates=meta["templates"],quantity=count,photoSha256=source,
                 sources=stamps,productionApproved=False,physicalFit=False,deviceSent=False,
                 inputMode="generated" if src.is_relative_to(base) else "saved",
                 sourceLength=study["decision"]["lengthSource"],layouts=layouts)
        job["reviewMetadataSha256"] = core.digest(folder/"review.json")
        render(folder,job)
        from .marker_quality import build_report
        job["quality"] = build_report(job, folder)
        defects = [row["name"] for row in job["quality"]["checks"] if row["status"] == "failed"]
        require(not defects, "Pastal denetiminde uyuşmazlık bulundu. " + ", ".join(defects))
        if data["kind"] == "etek":
            passed = {r["id"] for r in job["quality"]["checks"] if r["status"] == "pass"}
            require({"body", "fold", "inventory", "labels", "export"} <= passed,
                    "Kloş etek bedeni, katı, kopyaları veya sayfa çizimleri doğrulanamadı.")
        if not _in_series:
            from .mobile_paper import make_mobile_pdf
            job["mobileSha256"] = core.digest(make_mobile_pdf(job, folder))
        job["previewSha256"] = core.digest(folder/"pastal.png")
        _write(folder/"marker.json",job)
        outputs={"pdf":"pastal.pdf","mobile":"telefon.pdf","plt":layouts[0]["plt"],"preview":"pastal.png",
                 "dxf":"kalip.dxf","tcad":"review.tcad","report":"marker.json"}
        require(all(core.digest(src/f)==h==core.digest(folder/f) for f,h in stamps.items())
                and core.digest(Path(photo))==source,"Kaynak işlem sırasında değişti.")
        require(not os.path.lexists(out),"Sonuç klasörü kullanımda.")
        folder.rename(out)
    return dict(folder=str(out),templates=job["templates"],quantity=count,size=size,model=job["model"],photoSha256=source,
                lengthMm=length_mm,sets=sets,widthMm=width_mm,mode=job["inputMode"],
                files={k:str(out/v) for k,v in outputs.items()},plotFiles=[str(out/l["plt"]) for l in layouts],
                lengthsMm=[l["lengthMm"] for l in layouts],productionApproved=False,deviceSent=False)


def run_series(photo, sizes, length_mm, width_mm, sets, out):
    """Rebuild each size from its own body row. Publish only complete sets."""
    require(2 <= len(sizes) <= 16 and all(type(s) is int and s in range(32, 63, 2) for s in sizes)
            and len(set(sizes)) == len(sizes), "32–62 arası en az iki farklı çift EUR bedenini seçin.")
    out = _new_output(out)
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".seri-") as tmp:
        stage = Path(tmp) / "batch"
        stage.mkdir()
        jobs = []
        for size in sizes:
            name = f"EUR-{size}"
            try:
                row = run_marker(photo, size, length_mm, width_mm, sets, None, stage / name, _in_series=True)
            except ValueError as error:
                raise ValueError(f"EUR {size} · {error} Seri kaydedilmedi.") from error
            if jobs:
                require(row["photoSha256"] == jobs[0]["photoSha256"] and row["model"] == jobs[0]["model"],
                        "Seri sırasında fotoğraf veya model değişti.")
            jobs.append(row)
        from .marker_quality import series_evidence
        from .mobile_paper import make_mobile_pdf
        evidence = series_evidence(jobs)
        for row in jobs:
            directory = Path(row["folder"])
            marker = directory / "marker.json"
            job = json.loads(marker.read_bytes())
            quality = job["quality"]
            check = next(c for c in quality["checks"] if c["id"] == "all-sizes")
            quality["counts"][check["status"]] -= 1
            steps = evidence["gradeWalk"]["steps"]
            check.update(status="blocked", evidence=dict(seriesSizes=sizes, independentRows=len(sizes),
                         uniqueGeometry=len(sizes), tableSha256=evidence["tableSha256"],
                         gradeStepCount=len(steps), allControlPointsVerified=False),
                         message=f"{len(sizes)} beden ve {len(steps)} geçişte NET kenarları ölçüldü. "
                                 "Tüm seri noktaları doğrulanmadı.")
            grade_key = {"olcupantolon":"trouserDartGrade", "duzetek":"skirtDartGrade"}.get(row["model"])
            if row["model"] == "etek":
                current = next(r for r in evidence["rows"] if r["size"] == row["size"])
                sector = current["sector"]
                check["evidence"].update(sector=sector, sourceSha256=current["sourceSha256"])
                check["message"] = (f"{len(sizes)} bedende kloş yayları ölçüldü. EUR {row['size']} "
                                    f"{sector['arcDeg']:g}°. Basen provası ve diğer seri noktaları açık.")
            elif grade := evidence.get(grade_key):
                measured = next(r for r in grade["rows"] if r["size"] == row["size"])
                check["evidence"][grade_key] = dict(
                    measured, dartCount=grade["dartCount"], stepCount=len(grade["steps"]),
                    maxResidualMm=grade["maxResidualMm"], gradeToleranceMm=None,
                    physicalFitVerified=False, productionApproved=False)
                mouths = [f"{d['mouthMm']:.3f}".rstrip("0").rstrip(".").replace(".", ",") for d in measured["darts"]]
                detail = (f"ön pens ağzı {mouths[0]} mm, arka {mouths[1]} mm" if grade_key == "trouserDartGrade"
                          else f"ön pens ağzı {mouths[0]} mm")
                check["message"] = (f"{len(sizes)} bedende {grade['dartCount']} pens ölçüldü. "
                                    f"EUR {row['size']} {detail}. Diğer seri noktaları açık.")
            quality["counts"][check["status"]] += 1
            job["mobileSha256"] = core.digest(make_mobile_pdf(job, directory))
            _write(marker,job)
            target = out / directory.name
            row["folder"] = str(target)
            row["files"] = {key: str(target / Path(path).name) for key, path in row["files"].items()}
            row["plotFiles"] = [str(target / Path(path).name) for path in row["plotFiles"]]
        series = dict(schema=1, folder=str(out), sizes=sizes, jobs=jobs, sizeEvidence=evidence,
                      productionApproved=False, deviceSent=False)
        _write(stage / "series.json", series)
        require(not os.path.lexists(out), "Seri klasörü kullanımda.")
        stage.rename(out)
    return series
