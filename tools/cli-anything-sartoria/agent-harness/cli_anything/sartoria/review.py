"""Materialize a bound Atölye sheet for review, without changing CAD file semantics."""
import hashlib
import json
from pathlib import Path
import tempfile
import uuid

from .core import _check, _point, _strict_object, digest, inspect, local_file, match
from .sheet import fold_cut_span


def _project(data, stamp):
    pieces, rows = [], []
    offset = 0.0
    for index, p in enumerate(data["pieces"]):
        tag = p["id"]
        xy = p["cut"][:-1]
        left = min(x for x, _ in xy)
        shift = [offset - left, -min(y for _, y in xy)]
        offset += max(x for x, _ in xy) - left + 60
        identity = uuid.uuid5(uuid.NAMESPACE_URL, f"sheet:{stamp}/{index}")
        size = str(data["size"])

        def move(pt):
            _check(_point(pt), f"{tag} nokta geçersiz.")
            return {"X": pt[0]+shift[0], "Y": pt[1]+shift[1]}

        def helper(key, path):
            uid = str(uuid.uuid5(identity, key))
            pieces.append(dict(Id=uid, Name=f"{tag} · {key}", Closed=False,
                               Points=[move(q) for q in path], Metadata=dict(Role="Yardımcı",Size=size)))
            return uid

        grain_a, grain_b = p["grain"]
        method = p["method"]
        name = {"kat":"KUMAŞ KATI", "çift":"AYNALI ÇİFT", "tam":"TAM"}.get(method,method+" ADET")
        part = dict(Id=str(identity), Name=f"{tag} · {p['name']} · {name}", Closed=True,
                    Metadata=dict(Role="Kesim", Size=size, Quantity=p["quantity"], Material=p.get("material")),
                    Grainline=dict(Start=move(grain_a), End=move(grain_b), NeedsReview=True),
                    Points=[move(q) for q in xy])
        pieces.append(part)
        indices = {}
        for j,q in enumerate(xy):
            indices.setdefault(tuple(q),[]).append(j)
        marks = []
        for n in p["notches"]:
            tip = n.get("tip", n.get("tipMm"))
            _check(_point(tip) and len(indices.get(tuple(tip),[])) == 1,
                   f"{tag} çıt ucu tek bir kesim köşesine bağlanamadı.")
            vertex = indices[tuple(tip)][0]
            marks.append(dict(VertexIndex=vertex, Position=part["Points"][vertex]))
        if marks:
            part["Notches"] = marks

        helpers = [helper("NET", p["net"])]
        folds = [e for e in p["edges"] if e.get("fold")]
        for e in folds:
            helpers.append(helper("KAT",fold_cut_span(p,e)))
        for j,m in enumerate(p["marks"]):
            if not m.get("text"):
                helpers.append(helper(f"{j+1} · {m.get('role','işaret')}",m["points"]))
        copies = [dict(id=str(uuid.uuid5(identity,f"copy/{j}")), number=j+1,
                       mirroredFromTemplate=bool(p["mirror"] and j == 1))
                  for j in range(p["quantity"])]
        rows.append(dict(id=tag, tcadId=part["Id"], method=method, copies=copies,
                         sourceIndex=index, translationMm=shift, foldEdges=folds, helperIds=helpers,
                         marks=p["marks"], notches=p["notches"], dartData=p.get("dartData",[])))
    return [6 if any(p.get("Notches") for p in pieces) else 4,
            dict(Name=f"İNCELEME · {data['kind']} · {size}",Pieces=pieces,GradingRules=[])], rows


def _verify(path, document):
    check = inspect(path, coordinates=True)
    _check(len(document["Pieces"])==check["pathCount"], "Yol sayısı değişti.")
    for p, read in zip(document["Pieces"],check["pieces"]):
        grain = p.get("Grainline")
        grain_xy = [[grain[k]["X"],grain[k]["Y"]] for k in ("Start","End")] if grain else None
        _check(p["Id"]==read["id"] and p["Name"]==read["name"] and p["Closed"] is read["closed"]
               and [[q["X"],q["Y"]] for q in p["Points"]]==read["xy"]
               and all(read[k.lower()]==v for k,v in p["Metadata"].items())
               and grain_xy==read["grainXY"] and (not grain or read["grainNeedsReview"] is True)
               and [m["VertexIndex"] for m in p.get("Notches",[])]==(read["notchIndices"] or []),
               f"{p['Name']} tekrar açıldığında doğrulanamadı.")
    return check["fileHash"]


def create(pattern, drawing, destination):
    out = Path(destination).expanduser().absolute()
    _check(out.parent.is_dir() and not out.exists() and not out.is_symlink(), "Yeni bir klasör adı belirtin.")
    pat = local_file(pattern, (".json",), 32)
    dxf = local_file(drawing, (".dxf",))
    _check(pat.name=="kalip.json" and dxf==pat.with_name("kalip.dxf"), "Aynı klasördeki özgün ikiliyi seçin.")
    source = match(pat, dxf)
    _check(source["hashesMatched"], "İnceleme için kayit.json gerekli.")
    key = pat.with_name("kayit.json")
    pat_bytes, key_bytes = pat.read_bytes(), key.read_bytes()
    _check(hashlib.sha256(pat_bytes).hexdigest()==source["sha256"]["json"] and
           hashlib.sha256(key_bytes).hexdigest()==source["manifestSha256"], "Kaynak değişti.")
    data = json.loads(pat_bytes.decode("utf-8-sig"), object_pairs_hook=_strict_object)
    record = json.loads(key_bytes.decode("utf-8-sig"), object_pairs_hook=_strict_object)
    # One earlier dress study recorded the study ID, body and parameters instead of a kind.
    by_study = (data["kind"]=="elbise" and bool(record.get("studyId"))
                and record["studyId"]==data.get("studyId") and record.get("params")==data["params"]
                and record.get("body")==data["body"])
    _check("size" in record and "totals" in record and ("kind" in record or by_study),
           "Kayıtta beden, model ve kesim toplamları gerekli.")
    document, rows = _project(data,source["sha256"]["json"])
    report = {k: source[k] for k in ("model","size","templates","quantity","folds","declaredNotches",
                                      "sha256","manifestSha256","identityVerified","warnings")}
    report.update(status="review_only",productionApproved=False, pieces=rows,
                  limits="Kopya numaraları dijitaldir. Kumaş yüzü ve gerçek kesim yönü doğrulanmadı. "
                         "Pensler yardımcı çizgidir. Metinler ek kayıttadır. Bu çıktı kesim pastalı değildir.")
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".sheet-") as tmp:
        folder=Path(tmp)/"copy"
        folder.mkdir()
        path=folder/"review.tcad"
        path.write_text(json.dumps(document,ensure_ascii=False,allow_nan=False),"utf8")
        report["reviewSha256"]=_verify(path,document[1])
        (folder/"review.json").write_text(json.dumps(report,ensure_ascii=False,allow_nan=False,indent=2),"utf8")
        _check(digest(path)==report["reviewSha256"] and digest(pat)==report["sha256"]["json"] and
               digest(key)==report["manifestSha256"] and digest(dxf)==report["sha256"]["dxf"],
               "Dosya kayıttan önce değişti.")
        _check(not out.exists() and not out.is_symlink(),"Hedef artık mevcut.")
        folder.rename(out)
    return {k:v for k,v in report.items() if k!="pieces"}
