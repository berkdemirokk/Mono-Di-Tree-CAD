"""Read a saved, edited D/M review through the native CAD reader for a new paper job."""
import hashlib
import json
import math
from pathlib import Path

from . import core, marker_page, marker_quality, review
from .final_cut import _simple_ring
from .photo_source import _local
from .sheet import fold_cut_span, require
from .skirt_fold import segment_distance


_EPS = 1e-6  # CAD coordinate identity, not an allowance or sewing tolerance.


def _snapshot(path, expected):
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    version, project = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=core._strict_object)
    require(type(version) is int and version == expected[0] and
            project.keys() == expected[1].keys() and project["GradingRules"] == [],
            "Yalnız özgün inceleme şablonunun aynı sürümü kullanılabilir.")
    original = {p["Id"]:p for p in expected[1]["Pieces"]}
    saved = {p["Id"]:p for p in project["Pieces"]}
    require(len(project["Pieces"]) == len(saved) and original.keys() == saved.keys(),
            "Kesim veya yardımcı parça kimliği eksik, fazla ya da yinelenmiş.")
    for key, old in original.items():
        p = saved[key]
        require(p.keys() == old.keys() and p["Metadata"].keys() <= {"Size","Role","Quantity","Material"}
                and all(q.keys() <= {"X","Y","IsFinite"} and q.get("IsFinite",True) is True for q in p["Points"]),
                "Parçada yeni veya desteklenmeyen bir CAD alanı var.")
        require(len(p["Points"]) == len(old["Points"]),
                f"{old['Name']} nokta sayısı değişti. Kenar ve çıt eşleşmesi belirsiz.")

    # This validates the saved notch Position at its vertex, including WPF's
    # optional IsFinite fields and the null metadata on auxiliary paths.
    native = core.inspect(path, coordinates=True)
    current = {p["id"]:p for p in native["pieces"]}
    require(native["fileHash"] == digest and len(current) == native["pathCount"]
            and current.keys() == original.keys(), "CAD okunurken kayıt veya kimlik değişti.")
    for key, old in original.items():
        p = current[key]
        require(p["name"] == old["Name"] and p["closed"] is old["Closed"] and
                all(p[k.lower()] == old["Metadata"].get(k) for k in ("Role","Size","Quantity","Material"))
                and p["grain"] is old["Closed"] and not p["curves"] and not p["darts"],
                f"{old['Name']} adı, rolü, malzemesi, bedeni veya kesim bilgisi değişti.")
        require(sorted(p["notchIndices"] or []) == sorted(n["VertexIndex"] for n in old.get("Notches", ())),
                f"{old['Name']} çıt bağlantıları değişti.")
    return current, digest


def _cross(a, b):
    return (a.conjugate()*b).imag


def _ring(points, label):
    ring = [complex(*q) for q in points]
    _simple_ring(ring, label)
    require(sum(_cross(a,b) for a,b in zip(ring,ring[1:])) > 0,
            f"{label} yönü ters veya alanı sıfır.")
    return ring


def _inside(cut, paths):
    """No detached NET or helper outside the current paper outline."""
    sides = list(zip(cut, cut[1:]))
    for path in paths:
        for p in path:
            inside = False
            for x,y in sides:
                if (x.imag > p.imag) != (y.imag > p.imag):
                    if p.real < x.real+(p.imag-x.imag)*(y.real-x.real)/(y.imag-x.imag):
                        inside = not inside
            require(inside or min(segment_distance(p,x,y) for x,y in sides) <= _EPS,
                    "NET, işaret veya iplik noktası kesim dışında.")
        for a,b in zip(path,path[1:]):
            require(a != b, "Yardımcı çizginin iki ucu çakışıyor.")
            for x,y in sides:
                if (max(x.real,y.real) < min(a.real,b.real) or min(x.real,y.real) > max(a.real,b.real)
                        or max(x.imag,y.imag) < min(a.imag,b.imag) or min(x.imag,y.imag) > max(a.imag,b.imag)):
                    continue
                require(_cross(b-a,x-a)*_cross(b-a,y-a) >= 0 or _cross(y-x,a-x)*_cross(y-x,b-x) >= 0,
                        "NET veya yardımcı çizgi kesim sınırını aşıyor.")


def _restore(src, row, current):
    tag = src["id"]
    part = current[row["tcadId"]]
    dx, dy = row["translationMm"]
    helpers = iter(current[k] for k in row["helperIds"])
    changes = set()
    shifts = []

    def path(kind, coords, initial):
        require(len(coords) == len(initial) and all(core._point(q) for q in coords),
                f"{tag} {kind} nokta bağlantısı kayıp.")
        result = [[x-dx, y-dy] for x,y in coords]
        offsets = [complex(a-x,b-y) for (a,b),(x,y) in zip(result, initial)]
        shifts.extend(offsets)
        if any(abs(v) > _EPS for v in offsets):
            changes.add(kind)
        return result

    item = {k:src[k] for k in ("id","name","material","method","mirror","quantity")}
    cut = path("cut", part["xy"], src["cut"][:-1])
    item["cut"] = cut + [cut[0]]
    item["grain"] = path("grain", part["grainXY"], src["grain"])
    item["net"] = path("net", next(helpers)["xy"], src["net"])
    outline = _ring(item["cut"], tag+" CUT")
    net = _ring(item["net"], tag+" NET")
    a,b = map(lambda q: complex(*q), item["grain"])
    old_a,old_b = map(lambda q: complex(*q), src["grain"])
    require(abs(b-a) > _EPS and ((b-a)/(old_b-old_a)).real > 0,
            f"{tag} düz boy ipliği ters veya eksik.")

    edges = []
    start = 0
    for source in src["edges"]:
        end = start + len(source["points"])-1
        edges.append(dict(id=source["id"], points=item["net"][start:end+1],
                          fold=source.get("fold",False)))
        start = end
    item["edges"] = edges
    marker_quality._bind_edges(item)
    folds = [e for e in edges if e["fold"]]
    require(len(folds) == int(item["method"] == "kat"), f"{tag} kumaş katı kayıp.")
    for old, edge in zip(row["foldEdges"], folds, strict=True):
        span = path("fold", next(helpers)["xy"], fold_cut_span(src, old))
        require(marker_quality._same(span, fold_cut_span(item,edge)) and
                abs(_cross((b-a)/abs(b-a), complex(*span[1])-complex(*span[0]))) <= _EPS,
                f"{tag} KAT çizgisi güncel kesime veya ipliğe bağlı değil.")

    item["notches"] = []
    for old in src["notches"]:
        i = src["cut"].index(old["tip"])
        left,tip,right = outline[i-1],outline[i],outline[i+1]
        require(_cross(tip-left,right-tip) < 0 and 0 < ((tip-left)/(right-left)).real < 1,
                f"{tag} / {old['id']} içeri yönelen V çıtı kayıp.")
        if math.dist(cut[i],old["tip"]) > _EPS:
            changes.add("notches")
        # Keep the semantic ID and edge, never the old station or tip.
        item["notches"].append(dict(id=old["id"], role=old["role"], edge=old["edge"],
                                    tip=cut[i], center=[(x+y)/2 for x,y in zip(cut[i-1],cut[i+1])]))

    item["marks"] = []
    for old in src["marks"]:
        require(not old.get("text"), "Metin işareti bu kalıpta desteklenmiyor.")
        points = path("marks", next(helpers)["xy"], old["points"])
        if old["role"] in ("sewn_dart","dart"):
            for idx in (0, -1):
                origin = src["net"].index(old["points"][idx])
                require(math.dist(points[idx],item["net"][origin]) <= _EPS,
                        f"{tag} pens ayağı NET belden ayrıldı.")
        elif old["role"] == "fold":
            require(len(net) == 5 and len(points) == 2 and
                    all(abs(complex(*q)-(net[i]+net[j])/2) <= _EPS
                        for q,(i,j) in zip(points,((0,3),(1,2)))), f"{tag} kemer katı kenarlardan ayrıldı.")
        item["marks"].append(dict(old, points=points))
    require(next(helpers, None) is None, "Bağlanmamış yardımcı çizgi var.")
    _inside(outline, [net, [a,b]] + [[complex(*q) for q in m["points"]] for m in item["marks"]])
    # Moving a template and all its helpers together changes only the workspace.
    if all(abs(v-shifts[0]) <= _EPS for v in shifts):
        changes.clear()
    live = {k:row[k] for k in ("id","tcadId","copies","method","sourceIndex","translationMm","helperIds")}
    live.update(marks=item["marks"], notches=item["notches"], foldEdges=folds)
    return item, live, sorted(changes)


def read_edited(job_folder, edited_tcad, *, inputs=None):
    """Use only the source identities and cutting instructions after Save As."""
    folder = _local(Path(job_folder), folder=True)
    path = _local(Path(edited_tcad))
    require(path.suffix.lower() == ".tcad", "Düzenlenmiş TCAD dosyasını seçin.")
    try:
        job, source, meta, stamps = inputs if inputs is not None else marker_page._inputs(folder, 1)
        model = source["kind"]
        require(model in ("duzetek","olcupantolon") and job["model"] == model and
                source["size"] == job["size"] and source["units"] == "mm",
                "Bu işlem yalnız temel etek veya ölçülü pantolonun aynı bedeninde kullanılabilir.")
        expected, rows = review._project(source, stamps["kalip.json"])
        require(rows == meta["pieces"], "Kaynak ve inceleme kimlikleri uyuşmuyor.")
        current, digest = _snapshot(path, expected)
        require(all(p["size"] == str(job["size"]) for p in current.values()),
                "Düzenlenmiş CAD parçalarının ve iç çizgilerin bedeni siparişle uyuşmuyor.")
        recipe = marker_quality._recipe(source)
        data = {k:source[k] for k in ("kind","size","title","units")}
        review_data = {k:meta[k] for k in ("model","size","templates","quantity")}
        data.update(pieces=[], productionApproved=False, physicalFit=False, netCutVerified=False)
        review_data.update(pieces=[], productionApproved=False)
        changes = {}
        for template,row in zip(source["pieces"],rows,strict=True):
            tag = template["id"]
            name,method,material,_ = recipe[tag]
            require((template["name"],template["method"],template["material"]) == (name,method,material)
                    and template["quantity"] == (2 if method == "çift" else 1)
                    and template["mirror"] is (method == "çift"), f"{tag} kesim kuralı farklı.")
            piece, live, fields = _restore(template, row, current)
            data["pieces"].append(piece)
            review_data["pieces"].append(live)
            if fields:
                changes[tag] = fields
        require(changes, "Anlamlı bir kalıp değişikliği bulunamadı.")
        data["totals"] = dict(templates=len(rows), units=sum(p["quantity"] for p in data["pieces"]))
        evidence = dict(sourceModel=model, sourceSize=source["size"], sourcePatternSha256=stamps["kalip.json"],
                        sourceReviewSha256=stamps["review.tcad"], editedTcadSha256=digest,
                        checkedPaths=len(current), checkedTemplates=sum(p["closed"] for p in current.values()),
                        changedPieces=list(changes), changes=changes, netCutVerified=False,
                        physicalFit=False, productionApproved=False)
        return data, review_data, evidence
    except marker_quality._Issue as exc:
        raise ValueError(str(exc)) from exc
    except (IndexError,KeyError,StopIteration,TypeError,AttributeError,ArithmeticError) as exc:
        raise ValueError("TCAD düzenlemesi ve özgün kalıp eşleştirilemedi.") from exc
