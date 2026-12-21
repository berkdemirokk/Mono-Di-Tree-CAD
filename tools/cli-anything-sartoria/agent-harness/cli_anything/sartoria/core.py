"""Real CAD services, plus the local pattern sheet convention. Never opens a GUI."""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
from collections import Counter

from . import BASE
from .sheet import geos, layouts
from .settings import DOTNET, WORKSPACE, UPSTREAM, SAHA
DLL = BASE / "runtime" / "dotnet-app" / "SartoriaBridge.dll"
EPS_MM = 1e-6  # for the native digital sheet serialization comparison only


def local_file(name, suffixes, max_mb=64):
    path = Path(name).expanduser().resolve(strict=True)
    if not path.is_file() or path.suffix.lower() not in suffixes:
        raise ValueError("Beklenen dosya uzantıları " + ", ".join(suffixes))
    if not 0 < path.stat().st_size <= max_mb * 1024 ** 2:
        raise ValueError(f"Dosya boş veya {max_mb} MB sınırını aşıyor.")
    return path


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def backend(action, path, *args):
    if action not in ("inspect", "report", "preview", "paper-layout"):
        raise ValueError("Desteklenmeyen işlem.")
    if not DLL.is_file() or not DOTNET.is_file():
        raise RuntimeError("SartoriaBridge veya .NET kurulumu eksik.")
    stamp = digest(path)
    run = subprocess.run([str(DOTNET), str(DLL), action, str(path), *args],
                         encoding="utf-8-sig", capture_output=True, timeout=65, cwd=BASE,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                         env={**os.environ, "DOTNET_CLI_TELEMETRY_OPTOUT":"1",
                              "DOTNET_ROOT":str(DOTNET.parent), "DOTNET_NOLOGO":"1"})
    if digest(path) != stamp:
        raise ValueError("Dosya işlem sırasında değişti.")
    try:
        result = json.loads(run.stdout)
    except ValueError:
        raise RuntimeError("CAD çekirdeğinin çıktısı okunamadı. " + run.stderr[:240]) from None
    if run.returncode or result.get("error"):
        raise ValueError(result.get("error", "CAD veriyi reddetti."))
    result["fileHash"] = stamp
    return result


def inspect(path, unit=None, coordinates=False):
    path = local_file(path, (".tcad", ".dxf"))
    if unit and path.suffix.lower() != ".dxf":
        raise ValueError("Birim seçimi yalnız DXF içindir.")
    result = backend("inspect", path, *([unit] if unit else []))
    for piece in result["pieces"]:
        points = piece["xy"]
        if points:
            xs, ys = zip(*points)
            piece.update(widthMm=max(xs)-min(xs), heightMm=max(ys)-min(ys))
        else:
            piece.update(widthMm=None, heightMm=None)
        piece["vertexCount"] = len(points)
        if not coordinates:
            del piece["xy"]
            piece.pop("grainXY",None)
            piece.pop("notchIndices",None)
    result["pathCount"] = len(result["pieces"])
    result["closedCount"] = sum(bool(x["closed"]) for x in result["pieces"])
    result["boundsType"] = "vertices_only"
    result["layers"] = dict(Counter(p.get("layer") or "—" for p in result["pieces"]))
    return result


def _check(condition, message):
    if not condition:
        raise ValueError(message)


def _strict_object(items):
    obj = dict(items)
    _check(len(obj) == len(items), "Tekrarlanan JSON anahtarı.")
    return obj


def _point(pt):
    return (isinstance(pt, (list,tuple)) and len(pt) == 2 and
            all(type(t) in (float,int) and math.isfinite(t) and abs(t)<1e8 for t in pt))


def match(pattern, dxf):
    """Verify only ordered local sheets. Never guess unknown layer or export layouts."""
    pat = local_file(pattern, (".json",), 32)
    drawing = local_file(dxf, (".dxf",))
    raw = pat.read_bytes()
    hs = hashlib.sha256(raw).hexdigest()
    data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_strict_object)
    _check(data["units"]=="mm" and type(data["size"]) is int, "Kalıp ölçü birimi veya beden geçersiz.")
    _check(isinstance(data["kind"],str) and data["kind"].isascii() and data["kind"].isalnum(), "Geçersiz model kodu.")
    items, totals = data["pieces"], data["totals"]
    _check(isinstance(items,list) and 0 < len(items) <= 500 and type(totals["templates"]) is int and len(items)==totals["templates"], "Şablon toplamı uyuşmuyor.")
    # Validate the local sheet producer's own cutting conventions before expanding a pair.
    methods = {"tam":(1,False),"kat":(1,False),"çift":(2,True),"2":(2,False),"4":(4,False)}
    folds, seen = [], set()
    for item in items:
        pid = item["id"]
        _check(isinstance(pid,str) and pid and pid not in seen, "Şablon kimliği yinelenmiş veya eksik.")
        seen.add(pid)
        _check(type(item["quantity"]) is int and type(item["mirror"]) is bool and
               methods.get(item["method"]) == (item["quantity"],item["mirror"]),
               f"{pid} kesim adedi veya ayna bilgisi tutarsız.")
        _check(all(type(e.get("fold",False)) is bool for e in item["edges"]), "Kat işareti geçersiz.")
        fold = any(e.get("fold") for e in item["edges"])
        _check(fold == (item["method"]=="kat"), f"{pid} kat kenarı ve kesim yöntemi uyuşmuyor.")
        if fold:
            edge, = [e for e in item["edges"] if e.get("fold")]
            _check(type(edge.get("sa")) in (float,int) and edge["sa"] == 0,
                   f"{pid} kumaş katında pay sıfır olmalı.")
            _check(len(edge["points"]) >= 2 and all(_point(v) for v in edge["points"])
                   and edge["points"][0] in item["net"] and edge["points"][-1] in item["net"],
                   f"{pid} kat kenarı NET ile uyuşmuyor.")
            folds.append(pid)
        for key in ["net","cut"]:
            xy=item[key]
            _check(4<=len(xy)<=100000 and all(_point(q) for q in xy) and xy[0]==xy[-1],
                   f"{pid} {key} açık veya geçersiz.")
    qty = sum(p["quantity"] for p in items)
    n = sum(len(p["notches"]) for p in items)
    _check(type(totals["units"]) is int and type(totals["notches"]) is int, "Toplamlar tam sayı olmalı.")
    _check(qty==totals["units"] and sorted(folds)==sorted(totals["foldPieces"]) and n==totals["notches"],
           "Kesim, kat veya çıt toplamı kaynakla uyuşmuyor.")
    observed = inspect(drawing,coordinates=True)
    # The paired sheet writer emits model-space LWPOLYLINEs and optional TEXT.
    # Compare the source inventory too, before relying on the imported paths.
    skips = observed["skippedGeometry"]
    geometry = observed["sourceGeometry"]
    _check(observed["skippedInserts"] is False and observed["importedBlockDefinitions"] is False
           and skips and not skips["truncated"] and set(skips["kinds"]) <= {"TEXT"}
           and geometry and not geometry["truncated"]
           and geometry["entities"] == {"LWPOLYLINE":observed["pathCount"]}
           and all(p["sourceSection"]=="ENTITIES" and p["entityType"]=="LWPOLYLINE"
                   for p in observed["pieces"]),
           "DXF içinde atlanan veya tam olarak doğrulanamayan geometri var.")
    run_key = pat.with_name("kayit.json")
    binding = "no_manifest"
    record_digest = None
    if run_key.exists() or run_key.is_symlink():
        _check(pat.name=="kalip.json", "Kayıt bağı için kalip.json gerekli.")
        record_bytes = local_file(run_key,(".json",),8).read_bytes()
        record_digest = hashlib.sha256(record_bytes).hexdigest()
        record = json.loads(record_bytes.decode("utf-8-sig"),
                            object_pairs_hook=_strict_object)
        files=record.get("files",{})
        _check({"kalip.json","kalip.dxf"} <= files.keys(), "Kaynak kaydı eksik.")
        _check(files["kalip.json"].lower()==hs and files["kalip.dxf"].lower()==observed["fileHash"],
                   "Dosya içeriği bu kalıbın kayit.json kaydıyla uyuşmuyor.")
        for field in ("kind","size","totals","studyId"):
            if field in record:
                _check(field in data and json.dumps(record[field],sort_keys=True,allow_nan=False) ==
                       json.dumps(data[field],sort_keys=True,allow_nan=False),
                       f"Kaynak kaydının {field} alanı kalıptan farklı.")
        binding = "paired_hashes"
    pages = layouts(data)
    cursor, xoff, worst, vertices = 0, 0.0, 0.0, 0
    roles = []
    for sheet in pages:
        pid = sheet["id"]
        a = min(pt[0] for pt in sheet["cut"])
        b = min(pt[1] for pt in sheet["cut"])
        u = max(pt[0] for pt in sheet["cut"])
        first = cursor
        for key, pts in geos(sheet):
            closed = key in ("NET","CUT")
            target = pts[:-1] if closed else pts
            _check(cursor < observed["pathCount"], f"{pid} {key} eksik.")
            actual = observed["pieces"][cursor]
            _check(actual["layer"]==key and actual["closed"]==closed and len(target)==len(actual["xy"]),
                   f"{pid} {key} katmanı, kapanışı, sırası veya nokta sayısı farklı.")
            for j,(q,pt) in enumerate(zip(target,actual["xy"])):
                _check(_point(q) and _point(pt), f"{pid} {key} geçersiz nokta.")
                err=math.dist((xoff+q[0]-a,b-q[1]),pt)
                if err>EPS_MM:
                    raise ValueError(f"{pid} {key} nokta {j+1} sapması {err:.8g} mm.")
                worst=max(worst,err)
            cursor+=1
            vertices+=len(target)
        roles.append(dict(id=pid,cutPath=first+1,netPath=first+2,paths=cursor-first))
        xoff+=max(u-a+60,310)
    _check(cursor==observed["pathCount"],"DXF içinde fazladan yol var.")
    _check(not observed.get("curvePieces"), "Örneklenmemiş eğri mevcut.")
    _check(digest(pat)==hs and digest(drawing)==observed["fileHash"], "Dosyalar okuma sırasında değişti.")
    if record_digest is not None:
        _check(digest(run_key)==record_digest, "Kaynak kaydı değişti.")
    else:
        _check(not run_key.exists() and not run_key.is_symlink(), "Karşılaştırma sırasında kayıt değişti.")
    return dict(model=data["kind"], size=data["size"], templates=len(items),quantity=qty,
                pairs=len(pages),matched=True,identityVerified=False,hashesMatched=binding=="paired_hashes", paths=cursor,vertices=vertices,folds=folds,
                declaredNotches=n, layers=observed["layers"],maxDeltaMm=worst,
                serializationEpsilonMm=EPS_MM,manifest=binding,manifestSha256=record_digest,sha256={"json":hs,"dxf":observed["fileHash"]},
                scope="ordered_sheet_geometry",copies=roles, warnings=observed.get("warnings",[]),
                cutList=[{k:p.get(k) for k in ("id","name","quantity","method","mirror","material")} for p in items],
                limits="Yalnız katman geometrisi eşleşti. Kimlik ve üretim onayı verilmedi. DXF metni, çıt istasyonları, dikim, fiziksel prova ve WearCAD bağımsızdır.")
