"""Read-only, schema-1 paper-marker evidence. No inference of physical approval."""
from collections import Counter
import hashlib
import json
import math
import uuid
from pathlib import Path

from . import settings
from .sheet import fold_cut_span


class _Issue(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


def _check(ok, message):
    if not ok:
        raise _Issue("failed", message)


def _need(ok, message):
    if not ok:
        raise _Issue("blocked", message)


def _read(folder, name, digest):
    path = folder / name
    _check(path.resolve().parent == folder and path.name == name, "Dosya iş klasörü dışında.")
    _need(path.is_file() and digest, f"{name} veya kaynak özeti eksik.")
    raw = path.read_bytes()
    _check(hashlib.sha256(raw).hexdigest() == digest, f"{name} kaynak kaydıyla uyuşmuyor.")
    return raw


def _path_length(path):
    return sum(math.dist(a, b) for a, b in zip(path, path[1:]))


def _station(path, point):
    """Locate an actual NET vertex or its interior projection, in path order."""
    walked, best = 0., (math.inf, 0.)
    for a, b in zip(path, path[1:]):
        length = math.dist(a, b)
        if length:
            t = max(0., min(1., sum((v-u)*(w-u) for u,v,w in zip(a,b,point))/length**2))
            q = [u+t*(v-u) for u,v in zip(a,b)]
            best = min(best, (math.dist(q, point), walked+t*length))
            walked += length
    _check(best[0] <= 1e-5, "İşaret kaynak NET yoluna bağlı değil.")
    return best[1]


def _tolerance(pattern, name):
    rows = [c for c in pattern["checks"] if c["name"] == name]
    _need(len(rows) == 1, f"{name} kabul ölçütü eksik.")
    _need(rows[0].get("tolerance") is not None, f"{name} kabul toleransı eksik.")
    tol = rows[0]["tolerance"]
    _check(math.isfinite(tol) and tol >= 0, f"{name} toleransı geçersiz.")
    return tol


def _transfer(piece, source, path):
    """Independent rigid map inferred from grain and requested copy number."""
    (x,y),(u,v) = source["grain"]
    start, end = piece["grain"]
    length = math.hypot(u-x,v-y)
    _check(length > 0 and abs(start[0]-end[0]) < 1e-6 and abs(end[1]-start[1]-length) < 1e-6,
           "Düz boy ipliğinin uzunluğu veya yönü değişmiş.")
    turn = complex(v-y,u-x) / length
    sign = -1 if source["mirror"] and piece["copy"] == 2 else 1
    result = []
    for a,b in path:
        z = complex(a-x,b-y)*turn
        result.append((start[0]+sign*z.real, start[1]+z.imag))
    return result


def _same(a, b):
    # Floating-point rigid-transfer check only, not a sewing tolerance.
    return len(a) == len(b) and all(math.dist(p,q) <= 1e-6 for p,q in zip(a,b))


def _plot(folder, layout):
    """Parse only the absolute PU/PD dialect emitted for these paper jobs."""
    raw = _read(folder, layout["plt"], layout.get("pltSha256"))
    commands = raw.decode("ascii").split(";")
    _check(commands[:3] == ["IN","SP1","PA"] and commands[-2:] == ["SP0",""], "PLT komut sırası geçersiz.")
    paths, line = [], []
    for cmd in commands[3:-2]:
        if cmd == "PU":
            _check(len(line) >= 2, "PLT yolu eksik.")
            paths.append(tuple(line))
            line = []
            continue
        _check(cmd[:2] == ("PD" if line else "PU"), "PLT kalem durumu geçersiz.")
        x,y = map(int, cmd[2:].split(","))
        _check(0 <= x <= layout["widthMm"]*40 and 0 <= y <= layout["lengthMm"]*40,
               "PLT noktası sayfa dışında.")
        line.append((x,y))
    _check(paths and not line, "PLT boş veya son çizgi açık.")
    return paths


def _units(path, layout):
    return tuple((round(x*40),round((layout["lengthMm"]-y)*40)) for x,y in path)


def _label_inside(piece, page, paths):
    """Identify the actual font strokes by translation, without reusing the placement algorithm."""
    from .paper_output import label
    cut = _units(piece["cut"],page)
    _need(cut in paths, "PLT kesim çevresi bulunamadı.")
    text = f"{piece.get('cutLabel',piece['code'])}-{piece['set']}-{piece['copy']}" + (" KAT" if piece["fold"] else "")
    glyphs = list(label(text,0,0))
    start = paths.index(cut)+1
    contours = {_units(p["cut"],page) for p in page["pieces"]}
    stop = next((n for n in range(start,len(paths)) if paths[n] in contours), len(paths))
    found = []
    for vertical in (False,True):
        pattern = [[(round(40*y),round(40*x)) if vertical else (round(40*x),-round(40*y))
                    for x,y in line] for line in glyphs]
        for i in range(start,stop-len(pattern)+1):
            x,y = paths[i][0]
            dx,dy = x-pattern[0][0][0],y-pattern[0][0][1]
            if all(((a+dx,b+dy),(u+dx,v+dy)) == paths[i+j]
                   for j,((a,b),(u,v)) in enumerate(pattern)):
                found.append(paths[i:i+len(pattern)])
    _need(found, f"{text} PLT yazı yolları tanınmadı.")
    _check(len(found) == 1, f"{text} etiketi yinelenmiş.")
    _text_inside(found[0], cut, text)


def _text_inside(strokes, cut, text):
    """Require the complete plotted text rectangle strictly inside its CUT."""
    xs,ys = zip(*(point for line in strokes for point in line))
    left,right,low,high = min(xs),max(xs),min(ys),max(ys)
    inside = False
    for (x,y),(a,b) in zip(cut,cut[1:]):
        if min(y,b) <= low < max(y,b) and left < x+(low-y)*(a-x)/(b-y):
            inside = not inside
        if max(y,b)<low or min(y,b)>high:
            continue
        if y==b:
            lo,hi = sorted((x,a))
        else:
            t0,t1 = sorted(((low-y)/(b-y),(high-y)/(b-y)))
            lo,hi = sorted((x+max(0,t0)*(a-x),x+min(1,t1)*(a-x)))
        _check(hi<left or lo>right, f"{text} yazısı CUT kenarına değiyor.")
    _check(inside, f"{text} yazısı CUT çevresi dışında.")


# Explicit flat-photo recipes only, not defaults for other designs.
# Local sources: duzfoto/fotokalip.py decision, etek.py sectors, duzetek.py panel/band,
# olcupantolon.py panel and pantolon.py band_piece. A new construction needs
# its own mapping even when the generator happens to reuse a piece code.
_FLAT = {
    "etek": {
        "E01": ("Ön etek","kat","ana", {"waist":10,"side":10,"hem":0,"centre":0}),
        "E02": ("Arka etek","çift","ana", {"waist":10,"side":10,"hem":0,"centre":15}),
        "E03": ("Düz kemer","tam","ana", {"attach":10,"zipA":15,"inside":10,"zipB":15}),
    },
    "duzetek": {
        "D01": ("Ön etek","kat","Dokuma", {"bel":10,"yan":12,"etek":15,"orta":0}),
        "D02": ("Arka etek","çift","Dokuma", {"bel":10,"yan":12,"etek":15,"orta":20}),
        "D03": ("Arkadan fermuarlı düz kemer","tam","Dokuma", {"dış":10,"sağ":20,"iç":10,"sol":20}),
    },
    "olcupantolon": {
        "M01": ("Ön pantolon","çift","Pantolonluk dokuma", {"waist":10,"side":10,"hem":30,"inseam":10,"rise":10}),
        "M02": ("Arka pantolon","çift","Pantolonluk dokuma", {"waist":10,"side":10,"hem":30,"inseam":10,"rise":10}),
        "M03": ("Pantolon kemeri","tam","ana kumaş", {"attachOuter":10,"frontEnd":10,"attachInner":10,"backEnd":10}),
    },
}


def _recipe(pattern):
    model = pattern["kind"]
    _need(model in _FLAT, "Bu konstrüksiyon için parça eşleştirmesi yok.")
    recipe = _FLAT[model]
    _check(Counter(p["id"] for p in pattern["pieces"]) == Counter(recipe.keys()),
           "Bu modeldeki ön, arka ve kemer kimlikleri uyumsuz.")
    return recipe


def _bind_edges(piece):
    """No detached edge list can act as a seam, dart or allowance reference."""
    net = piece["net"]
    _check(len(net) >= 4 and math.dist(net[0],net[-1]) <= 1e-6,
           "Kaynak NET çevresi açık.")
    start = 0
    for edge in piece["edges"]:
        path = edge["points"]
        _check(len(path) >= 2 and _same(path, net[start:start+len(path)]),
               f"{piece['id']} / {edge['id']} yönlü NET sınırı çizimden kopuk.")
        start += len(path)-1
    _check(start == len(net)-1, "NET sınırında ölçülmeyen veya yinelenen bölüm var.")


def _check_construction(pattern, e, *, sector_rows=None):
    recipe = _recipe(pattern)
    pieces = {p["id"]:p for p in pattern["pieces"]}
    for code,(name,method,material,edges) in recipe.items():
        p = pieces[code]
        _bind_edges(p)
        _check(p["name"] == name and p["method"] == method and
               p["quantity"] == (2 if method=="çift" else 1) and p["mirror"] is (method=="çift"),
               f"{code} parça rolü veya kesim yöntemi değişmiş.")
        _check([x["id"] for x in p["edges"]] == list(edges), f"{code} dikiş hattı eşleşmiyor.")
        fold_edge = {"D01":"orta", "E01":"centre"}.get(code)
        _check(all((x.get("fold") is True) == (x["id"] == fold_edge) for x in p["edges"]),
               f"{code} kat kenarı hatalı.")
        if pattern["kind"] == "etek":
            _check(p["material"] == material and type(p["quantity"]) is int and
                   all(type(x["fold"]) is bool and type(x["sa"]) in (int,float) and
                       x["sa"] == edges[x["id"]] for x in p["edges"]),
                   f"{code} kloş etek kumaşı veya pay yönü farklı.")
    e.update(pieceMethods={k:p["method"] for k,p in pieces.items()},
             facing="Bu modelde ayrı pervaz yok. Tam kemer var.")
    if pattern["kind"] == "etek":
        from .circle_skirt import measure
        e.update(sector=measure(pattern, pieces, cut_rows=sector_rows))
    elif pattern["kind"] == "duzetek":
        back = pieces["D02"]
        centre = back["edges"][-1]
        _check(centre["sa"] == recipe["D02"][3]["orta"], "Arka orta fermuar payı uyumsuz.")
        total = _path_length(centre["points"])
        f = pattern["finished"]
        targets = {"FERMUAR":total - (f["zipMm"]-f["bandMm"]), "YIRTMAC":f["slitMm"]}
        marks = [n for n in back["notches"] if n["edge"]=="orta"]
        _check(Counter(n["id"] for n in marks) == Counter(targets.keys()), "Arka orta işaretleri eksik.")
        for n in marks:
            pos = _station(centre["points"], n["netXY"])
            _check(abs(pos - targets[n["id"]]) <= 1e-5 and abs(pos-n["netStationMm"])<=1e-5,
                   "Arka orta fermuar veya yırtmaç konumu farklı.")
        e.update(backCentreFromHemMm=targets)
    elif pattern["kind"] == "olcupantolon":
        back = pieces["M02"]
        _check(back["edges"][-1]["sa"] == recipe["M02"][3]["rise"],
               "Arka orta ağ dikişi payı uyuşmuyor.")
        band = pieces["M03"]
        centres = [n for n in band["notches"] if n["id"]=="ARKA-ORTA"]
        _check(sorted(x["edge"] for x in centres) == ["attachInner","attachOuter"],
               "Kemerin arka orta çıtları eksik.")
        seam = next(x for x in back["edges"] if x["id"]=="waist")
        width = _path_length(seam["points"])
        for dart in back["darts"]:
            a,_,b = dart["points"]
            width -= abs(_station(seam["points"],a) - _station(seam["points"],b))
        for n in centres:
            path = next(x["points"] for x in band["edges"] if x["id"] == n["edge"])
            actual = _station(path, n["netXY"])
            _check(abs(actual - n["netStationMm"]) <= 1e-5 and
                   abs(n["netXY"][0]-width) <= _tolerance(pattern,"Kapalı bel"),
                   "Kemer arka orta konumu kapalı arka bele uymuyor.")
        e.update(backCentreFromBandOriginMm=width)


def _hip_sections(pattern, e):
    y = pattern["params"]["hipDepthMm"]
    _check(y == pattern["finished"]["hipDepthMm"] and y>0, "Basen derinliği farklı.")
    measured = {}
    for p in pattern["pieces"]:
        _bind_edges(p)
        if not any(x["id"] in ("yan","side") for x in p["edges"]):
            continue
        vertices = p["net"]
        # Half-open intervals count a vertex on the line exactly once.
        xs = [x0+(y-y0)*(x1-x0)/(y1-y0) for (x0,y0),(x1,y1) in zip(vertices,vertices[1:])
              if min(y0,y1)<=y<max(y0,y1)]
        _need(len(xs)==2 and all(max(b for a,b in dart["points"]) < y for dart in p["darts"]),
              "Basen kesiti tek aralık değil veya pensle kesişiyor.")
        measured[p["id"]] = (max(xs)-min(xs))*p["quantity"]*(2 if p["method"]=="kat" else 1)
    _check(len(measured)==2, "Ön ve arka basen kesiti gerekli.")
    tol = _tolerance(pattern,"Basen" if pattern["kind"]=="olcupantolon" else "Tam basen")
    for code,arc in measured.items():
        half = "front" if code in ("M01","D01") else "back"
        _check(abs(arc-pattern["finished"][half+"HipArcMm"])<=tol,
               f"{code} NET basen yayı ile kayıt farklı.")
    e.update(hipSectionMm=y,hipArcsMm=measured,netHipMm=sum(measured.values()),hipToleranceMm=tol)
    return sum(measured.values()), tol


def _closure(pattern, evidence):
    model = pattern["kind"]
    _need(model in ("olcupantolon", "duzetek"), "Bu model için pens kapanış kanıtı yok.")
    closed = 0.
    darts = 0
    leg_error = 0.
    for p in pattern["pieces"]:
        _bind_edges(p)
        waist = next((e for e in p["edges"] if e["id"] in ("waist","bel")), None)
        if not waist:
            continue
        path = waist["points"]
        intervals = []
        for dart in p["darts"]:
            a, tip, b = dart["points"]
            diff = abs(math.dist(a,tip)-math.dist(b,tip))
            key = (p["id"]+" kapalı pens bacak ucu" if model == "olcupantolon"
                   else dart["id"]+" pens bacak uzunluğu")
            _check(diff <= _tolerance(pattern,key), f"{p['id']} pens bacakları eşit değil.")
            leg_error = max(leg_error, diff)
            intervals.append(sorted((_station(path,a), _station(path,b))))
            darts += 1
        end = 0.
        for a,b in sorted(intervals):
            _check(end <= a < b, "Pens alım aralıkları çakışıyor.")
            end = b
        net = _path_length(path)-sum(b-a for a,b in intervals)
        closed += net * p["quantity"] * (2 if p["method"] == "kat" else 1)
    target = pattern["body"]["waistCm"]*10 + pattern["params"]["waistEaseMm"]
    tol = _tolerance(pattern, "Kapalı bel" if model == "olcupantolon" else "Dört kapalı bel ve kemer")
    evidence.update(darts=darts, closedWaistMm=closed, targetMm=target, toleranceMm=tol, maxLegDeltaMm=leg_error)
    _need(darts, "Pens ağızları eksik.")
    _check(abs(closed-target) <= tol, "Pens alımları sonrası NET bel hedefi tutmuyor.")
    return "blocked", f"{darts} pens ve {closed:.1f} mm bel ölçüldü. Katlı CUT dönüşü açık."


def _skirt_fold(pattern):
    """Close each marked waist dart in the flat pattern's native millimetre frame."""
    from .skirt_fold import measure_fold

    _need(pattern["kind"] == "duzetek" and pattern["units"] == "mm", "Ölçülü etek kaynağı gerekli.")
    expected = {"D01": {"F1"}, "D02": {"B1", "B2"}, "D03": set()}
    _check(len(pattern["pieces"]) == len(expected) and {p["id"] for p in pattern["pieces"]} == expected.keys(),
           "Etek parçaları eksik veya yinelenmiş.")
    measured = []
    for piece in pattern["pieces"]:
        _bind_edges(piece)
        darts = piece.get("darts", [])
        marks = [m for m in piece["marks"] if m.get("role") == "sewn_dart"]
        wanted = expected[piece["id"]]
        _check(len(marks) == len(darts) == len(wanted) and
               {d["id"] for d in darts} == {m["id"] for m in marks} == wanted,
               "Dikilecek etek pensleri uyuşmuyor.")
        for dart in darts:
            mark = next(m for m in marks if m["id"] == dart["id"])
            _check(mark.get("copyScope") is None and mark.get("plot", True) is True,
                   "Dikilecek etek pensi her kopyada çizilmelidir.")
            _check(dart["points"] == mark["points"] and dart["turn"] == "centre",
                   "Etek pens işareti veya katlama yönü farklı.")
            try:
                measured.append(measure_fold(piece, dart))
            except ValueError as exc:
                raise _Issue("failed", str(exc)) from exc
    return dict(darts=measured, maxResidualMm=max(d["maxResidualMm"] for d in measured))


def _closure_report(pattern, evidence):
    state, _ = _closure(pattern, evidence)
    if pattern["kind"] == "olcupantolon":
        from .trouser_fold import measure_panel

        panels = {p["id"]: p for p in pattern["pieces"]}
        _check(len(panels) == len(pattern["pieces"]) == 3 and panels.keys() == {"M01", "M02", "M03"},
               "Pantolon parçaları eksik veya yinelenmiş.")
        try:
            darts = [measure_panel(panels[code]) for code in ("M01", "M02")]
        except ValueError as exc:
            raise _Issue("failed", str(exc)) from exc
        evidence["foldedWaist"] = dict(darts=darts, physicalFit=False, closedCutVerified=False)
        return state, "İki pantolon pensinin NET kanatları kapandı. Kesim payının ağız, tepe ve iki kanat boyu ölçüldü. CUT kabul toleransı açık."
    folded = _skirt_fold(pattern)
    evidence["foldedWaist"] = folded
    return "pass", f"Üç etek pensi ortaya kapatıldı. Katlanan çatılar ve pens bacaklarında en büyük fark {folded['maxResidualMm']:.4f} mm."


def _skirt_assembly(pattern, pieces):
    """Walk the four closed waist quarters and the hem-to-waist back opening in mm."""
    from .skirt_fold import reflect

    front, back, band = (pieces[k] for k in ("D01", "D02", "D03"))
    edges = {p["id"]: {e["id"]: e["points"] for e in p["edges"]} for p in (front, back, band)}

    def close_enough(error, name):
        _check(abs(error) <= _tolerance(pattern, name), f"{name} kaynak geometrisiyle uyuşmuyor.")

    def closed_waist(piece):
        path = edges[piece["id"]]["bel"]
        length = _path_length(path)
        for dart in piece["darts"]:
            first, _, last = dart["points"]
            length -= abs(_station(path, last) - _station(path, first))
        return length

    def v_notch(piece, edge, label):
        matches = [n for n in piece["notches"] if n["id"] == label and n["edge"] == edge]
        _check(len(matches) == 1, f"{label} için tek bir {edge} çıtı gerekli.")
        mark = matches[0]
        route = edges[piece["id"]][edge]
        station = _station(route, mark["netXY"])
        _check(abs(station - mark["netStationMm"]) <= 1e-5, f"{label} NET istasyonu farklı.")
        ring = piece["cut"][:-1]
        indices = [i for i, v in enumerate(ring) if math.dist(v, mark["tip"]) < 1e-6]
        _check(len(indices) == 1, f"{label} gerçek kesim ucunda bulunamadı.")
        i = indices[0]
        midpoint = (complex(*ring[i-1]) + complex(*ring[(i+1) % len(ring)])) / 2
        net = complex(*mark["netXY"])
        close_enough(abs(midpoint-complex(*mark["center"])), f"{piece['id']} {edge} {label} ağız merkez farkı")
        _check(abs(complex(*ring[i])-net) < abs(midpoint-net), f"{label} çıt ucu içeri yönelmiyor.")
        return station, net, midpoint

    F, B = closed_waist(front), closed_waist(back)
    outer, inner = (edges["D03"][key] for key in ("dış", "iç"))
    total = _path_length(outer)
    close_enough(total - 2*(F+B), "Kemer dışı")
    close_enough(_path_length(inner) - 2*(F+B), "Kemer içi")
    folds = [m["points"] for m in band["marks"] if m["role"] == "fold"]
    _check(len(folds) == 1 and len(folds[0]) == 2, "Tek kemer kat çizgisi gerekli.")
    axis = [complex(*pt) for pt in folds[0]]
    _check(abs(axis[1]-axis[0]) > 0, "Kemer kat izi uçları çakışıyor.")
    for fold_end, a, b in zip(axis, (outer[0], outer[-1]), (inner[-1], inner[0])):
        close_enough(abs(fold_end - (complex(*a)+complex(*b))/2), "Kemer kat izi uçları")
    stations = [0.]
    for name, quarter in zip(("YAN_1", "ÖN_ORTA", "YAN_2"), (B, F, F)):
        s, outer_net, outer_mouth = v_notch(band, "dış", name)
        t, inner_net, inner_mouth = v_notch(band, "iç", name)
        close_enough(abs(reflect(*axis, inner_net) - outer_net), name+" katlı kemer dikiş çıtı")
        close_enough(abs(reflect(*axis, inner_mouth) - outer_mouth), name+" katlı kemer kesim çıtı")
        close_enough(s - stations[-1] - quarter, name+" kapalı bel aralığı")
        close_enough(s + t - total, name+" katlı kemer dikiş çıtı")
        stations.append(s)
    close_enough(total-stations[-1]-B, "Son arka bel ve kemer")
    stations.append(total)
    f = pattern["finished"]
    hem_to_slit, _, _ = v_notch(back, "orta", "YIRTMAC")
    hem_to_zip, _, _ = v_notch(back, "orta", "FERMUAR")
    zip_section = _path_length(edges["D02"]["orta"]) - hem_to_zip
    band_height = _path_length(edges["D03"]["sol"]) / 2
    close_enough(band_height-f["bandMm"], "Bitmiş kemer eni")
    close_enough(zip_section + band_height - f["zipMm"], "Fermuar ve kemer")
    close_enough(hem_to_slit - f["slitMm"], "Yırtmaç açıklığı")
    _check(hem_to_zip > hem_to_slit > 0 and zip_section > 0, "Arka orta dikim sırası farklı.")
    return dict(bandStationsMm=stations, quarterRoles=["back", "front", "front", "back"], foldedNotchPairs=3,
                backCenterMm=dict(vent=hem_to_slit, sewnMiddle=hem_to_zip-hem_to_slit, zipBelowWaist=zip_section),
                physicalFitVerified=False)


def _seams(pattern, evidence, *, sector=None):
    """Walk each side/inseam interval independently. Inseams start at the crotch."""
    if pattern["kind"] == "etek":
        if sector is None:
            _check_construction(pattern, evidence)
        else:
            sector(pattern, evidence)
        return "blocked", "Yanlar, bel yayları, kemer ve 12 şablon çıtı ölçüldü. Dikili eşleşme provada kontrol edilmeli."
    trousers = pattern["kind"] == "olcupantolon"
    _need(trousers or pattern["kind"] == "duzetek", "Bu modelin yönlü dikiş planı eksik.")
    pieces = {p["id"]:p for p in pattern["pieces"]}
    front, back = (("M01","M02") if trousers else ("D01","D02"))
    for piece in pattern["pieces"]:
        _bind_edges(piece)
    from .seam_v_notches import measure as measure_v_notches
    measure_v_notches(pattern, pieces, front, back, evidence)
    rows = pattern["sewnSegments"]["trouser"] if trousers else []
    if not trousers:
        evidence["skirtSideTargets"] = []
    count = paired = 0
    worst = 0.
    for key, start, end in ([("side","BEL","PACA"),("inseam","AG-UCU","PACA")] if trousers
                            else [("yan","BEL","ETEK")]):
        stations = []
        for code in (front, back):
            p = pieces[code]
            path = next(e["points"] for e in p["edges"] if e["id"] == key)
            length = _path_length(path)
            marks = {start:0., end:length}
            for n in p["notches"]:
                if n["edge"] == key:
                    d = _station(path,n["netXY"])
                    _check(abs(d-n["netStationMm"]) <= 1e-5 and n["id"] not in marks,
                           f"{code} {n['id']} NET çıt konumu değişmiş.")
                    marks[n["id"]] = length-d if key == "inseam" else d
            stations.append(marks)
        a,b = stations
        _check(a.keys() == b.keys(), f"{key} karşı çıt kimlikleri eksik.")
        order = sorted(a,key=a.get)
        _check(order == sorted(b,key=b.get), f"{key} çıt sırası uyuşmuyor.")
        paired += len(order)-2
        for i,(left,right) in enumerate(zip(order,order[1:])):
            da,db = a[right]-a[left], b[right]-b[left]
            if trousers:
                matched = [r for r in rows if (r["pieceA"], r["pieceB"], r["segmentA"], r["segmentB"],
                           r["startNotchPair"], r["endNotchPair"]) == (front,back,key,key,left,right)]
                _need(len(matched) == 1, f"{key} dikiş hedefi eksik.")
                row = matched[0]
                tol = row["allowedResidualMm"]
                planned = row["plannedDifferenceAminusBmm"]
                _check(row["size"] == pattern["size"] and max(abs(da-row["lengthAmm"]),abs(db-row["lengthBmm"])) <= tol,
                       f"{left} ve {right} arasındaki NET uzunluğu kaynaktan farklı.")
            else:
                name = ("Belden basene ön ve arka", "Basenden etek ucuna ön ve arka")[i]
                refs = [c for c in pattern["checks"] if c["name"] == name]
                _need(len(refs) == 1 and all(refs[0].get(k) is not None for k in ("target", "tolerance")),
                      f"{name} için tekil hedef ve tolerans gerekli.")
                target, tol = refs[0]["target"], refs[0]["tolerance"]
                _check(all(type(n) in (int, float) and math.isfinite(n) for n in (target, tol))
                       and target > 0 and tol >= 0, f"{name} hedefi veya toleransı geçersiz.")
                evidence["skirtSideTargets"].append(dict(
                    size=pattern["size"], edge=key, start=left, end=right, sourceCheck=name,
                    frontPiece=front, backPiece=back, frontMm=da, backMm=db, targetMm=target,
                    frontResidualMm=da-target, backResidualMm=db-target, toleranceMm=tol))
                planned = 0
            error = abs(da-db-planned)
            _check(error <= tol, f"{left} ile {right} dikiş farkı toleransı aşıyor.")
            worst = max(worst,error)
            count += 1
    evidence.update(segments=count, pairedNotches=paired, maxResidualMm=worst)
    _need(count == (7 if trousers else 2), "Dikiş aralıkları eksik.")
    if not trousers:
        for segment in evidence["skirtSideTargets"]:
            _check(max(abs(segment["frontResidualMm"]), abs(segment["backResidualMm"])) <= segment["toleranceMm"],
                   f"{segment['start']}–{segment['end']}: D01 {segment['frontMm']:.3f} mm, "
                   f"D02 {segment['backMm']:.3f} mm, kaynak hedefi {segment['targetMm']:.3f} mm.")
        evidence["skirtAssembly"] = _skirt_assembly(pattern, pieces)
        return "blocked", "Yan dikiş, kemerin dört bel aralığı, üç katlı çıt çifti ve arka orta eşleşti. Dikim provası açık."
    from .trouser_assembly import measure
    evidence["trouserAssembly"] = measure(pattern, pieces)
    return "blocked", "Yedi bacak ve sekiz kemer dikiş aralığı, katlı kemer çıtları ve sol fermuar konumu ölçüldü. Dikim provası açık."

def _allowance_support(pieces, evidence):
    """Measure signed normal offsets in source mm, before any marker transform.

    Each chord of a sampled NET curve has its own outward normal. Corner
    extensions may lengthen the parallel CUT edge; V mouths may split it.
    Use overlapping positively oriented segments only. An absent unique
    witness is unresolved, never a substitute for measured seam allowance.
    """
    eps = 1e-5  # arithmetic noise of serialized source coordinates only
    proved = total = unresolved = 0
    maximum = 0.0
    rows = []
    for piece in pieces:
        path = [complex(*pt) for pt in piece["net"]]
        cut = [complex(*pt) for pt in piece["cut"]]
        area = sum((a.conjugate()*b).imag for a,b in zip(path, path[1:]+path[:1]))
        _check(math.isfinite(area) and abs(area) > eps, "NET yönü belirlenemedi.")
        outward = -1 if area > 0 else 1
        spans = [(a, b-a) for a,b in zip(cut, cut[1:]+cut[:1]) if abs(b-a)>eps]
        for edge in piece["edges"]:
            source = [complex(*p) for p in edge["points"]]
            target = edge["sa"]
            count = 0
            _check(len(source) > 1, "NET kenar noktaları eksik.")
            for a,b in zip(source,source[1:]):
                total += 1
                length = abs(b-a)
                if length <= eps:
                    unresolved += 1
                    continue
                axis = ((b-a)/length).conjugate()
                candidates = []
                for origin,delta in spans:
                    projection = delta * axis
                    if projection.real <= eps or abs(projection.imag) > eps:
                        continue
                    at = (origin - a) * axis
                    if min(length, at.real+projection.real) - max(0.0,at.real) <= eps:
                        continue
                    distance = outward * at.imag
                    if distance >= -eps:
                        candidates.append(distance)
                if not candidates or max(candidates)-min(candidates) > eps:
                    unresolved += 1
                    continue
                error = max(abs(v-target) for v in candidates)
                maximum = max(maximum,error)
                if error > eps:
                    evidence.update(piece=piece["id"], edge=edge["id"], declaredMm=target,
                                    measuredMm=round(candidates[0],6))
                    _check(False, f"{piece['id']} / {edge['id']} payı NET ile CUT arasında {candidates[0]:g} mm, kayıtta {target:g} mm.")
                count += 1
                proved += 1
            rows.append(dict(piece=piece["id"], edge=edge["id"], allowanceMm=target,
                             matched=count, chords=len(source)-1))
    evidence.update(normalChords=total, measuredChords=proved, unresolvedChords=unresolved,
                    maxResidualMm=round(maximum,8), measuredEdges=rows)
    return proved, total


def _waistband_fold(piece, evidence=None):
    from .waistband_fold import measure
    _bind_edges(piece)
    try:
        return measure(piece, evidence)
    except ValueError as err:
        raise _Issue("failed", str(err)) from err


def _review_bytes(folder, job):
    if "reviewMetadataSha256" in job:
        return _read(folder, "review.json", job["reviewMetadataSha256"])
    # Pre-stamp samples must still match the complete CAD and the generated rows.
    _need("previewSha256" not in job, "CAD kayıt özeti eksik.")
    path = folder/"review.json"
    _check(path.resolve().parent == folder, "CAD kaydı klasör dışında.")
    return path.read_bytes()


def _reopen_outputs(folder, job, pattern, evidence):
    from . import core, paper_output, review
    sources = job["sources"]
    raw = _read(folder, "pastal.pdf", job["pdfSha256"])
    try:
        errors = paper_output.verify_pdf(raw, job)
    except (ValueError, RuntimeError, TypeError, AttributeError) as exc:
        raise _Issue("failed", "Gerçek PDF pafta boyutu veya çizgileri uyuşmuyor.") from exc
    evidence.update(pdfPages=len(errors), maxPdfMm=max(errors))
    _read(folder, "kalip.dxf", sources["kalip.dxf"])
    _read(folder, "kayit.json", sources["kayit.json"])
    match = core.match(folder/"kalip.json", folder/"kalip.dxf")
    _check(match["hashesMatched"] and match["sha256"] == {"json":sources["kalip.json"],"dxf":sources["kalip.dxf"]}
           and match["manifestSha256"] == sources["kayit.json"], "DXF ve kaynak kalıp sürümü uyuşmuyor.")
    evidence["dxfScope"] = match["scope"]
    meta = json.loads(_review_bytes(folder, job))
    doc = json.loads(_read(folder,"review.tcad",meta["reviewSha256"]))
    expected, rows = review._project(pattern, sources["kalip.json"])
    _check(doc==expected and meta["pieces"]==rows and meta["size"]==job["size"] and
           meta["model"]==job["model"] and meta["manifestSha256"]==match["manifestSha256"] and
           meta["sha256"]==match["sha256"], "CAD geometrisi, işaretleri veya kayıt kimliği farklı.")
    evidence["tcadPaths"] = len(doc[1]["Pieces"])


def _shape_key(pts):
    """Translation, starting point, collinear subdivisions and winding do not grade a piece."""
    _check(len(pts)>=4 and math.dist(pts[0],pts[-1])<=1e-6,"Seride açık parça.")
    # Strip only points on the chord, never actual corners or retracings.
    ring = pts[:-1]
    def redundant(a,b,c):
        if math.dist(a,b)<1e-8 or math.dist(b,c)<1e-8:
            return True
        u,v = b[0]-a[0], b[1]-a[1]
        x,y = c[0]-b[0], c[1]-b[1]
        return u*x+v*y>0 and abs(u*y-v*x)<=1e-8*math.dist(a,c)
    ring = [v for i,v in enumerate(ring) if not redundant(ring[i-1],v,ring[(i+1)%len(ring)])]
    _check(len(ring)>=3, "Seride kapalı alan yok.")
    xmin,ymin = min(x for x,y in ring),min(y for x,y in ring)
    points = [(round((x-xmin)*1e6),round((y-ymin)*1e6)) for x,y in ring]
    first = min(points)
    return min(seq[i:]+seq[:i] for seq in (points,points[::-1]) for i,v in enumerate(seq) if v==first)


def _series_geometry(pattern, review, document, size, dart_paths):
    """Compare each CAD template and its actual NET helper in the source frame."""
    cad = document[1]["Pieces"]
    by_id = {p["Id"]:p for p in cad}
    pieces = pattern["pieces"]
    rows = review["pieces"]
    _check(len(cad) == len(by_id) and len(rows) == len(pieces) > 0 and
           sorted(r["sourceIndex"] for r in rows) == list(range(len(pieces))) and
           len({p["id"] for p in pieces}) == len(pieces), "Seride parça kimliği yineleniyor veya eksik.")
    listed = Counter(key for r in rows for key in (r["tcadId"], *r["helperIds"]))
    _check(Counter(p["Id"] for p in cad) == listed,
           f"EUR {size} CAD dosyasında kayıt dışı, eksik veya yinelenen yol var.")
    dart_role = {"duzetek": "sewn_dart", "olcupantolon": "dart"}.get(pattern["kind"])
    if dart_role or pattern["kind"] == "etek":
        from .review import _project
        # Rebuild the expected IDs and mark records from the bound pattern.
        # Listing an extra CAD path in the review must not make it legitimate.
        projected, expected_rows = _project(pattern, review["sha256"]["json"])
        if pattern["kind"] == "etek":
            _check(document == projected, f"EUR {size} kloş etek CAD kopyası veya işaretleri değişti.")
        _check(rows == expected_rows, f"EUR {size} CAD işaret kaydı kaynak kalıpla farklı.")
        _check(all(by_id[p["Id"]]["Name"] == p["Name"] for p in projected[1]["Pieces"]),
               f"EUR {size} CAD çizgi kimliği kaynak parça veya işaretiyle eşleşmiyor.")
        _check(all(by_id[p["Id"]].get("Notches", []) == p.get("Notches", [])
                   for p in projected[1]["Pieces"]), f"EUR {size} CAD çıtları CUT noktalarıyla farklı.")
    geometry = {"net":{}, "cut":{}}
    for row in rows:
        piece = pieces[row["sourceIndex"]]
        _check(row["id"] == piece["id"], "Seride şablon kimliği farklı.")
        lines = [by_id[key] for key in row["helperIds"] if by_id[key]["Name"] == piece["id"]+" · NET"]
        _check(len(lines) == 1, "Her şablonda bir NET hattı gerekli.")
        dx,dy = row["translationMm"]
        if dart_role:
            marks = {f"{piece['id']} · {i} · {dart_role}": m
                     for i, m in enumerate(piece["marks"], 1) if m["role"] == dart_role}
            paths = [by_id[k] for k in row["helperIds"] if by_id[k]["Name"].endswith(" · "+dart_role)]
            _check(Counter(p["Name"] for p in paths) == Counter(marks.keys()),
                   f"EUR {size} / {piece['id']} CAD pens işaretleri eksik veya yinelenmiş.")
            for path in paths:
                pts = [(p["X"]-dx, p["Y"]-dy) for p in path["Points"]]
                mark = marks[path["Name"]]
                _check(path["Metadata"]["Size"] == str(size) and path["Metadata"]["Role"] == "Yardımcı"
                       and path["Closed"] is False and len(pts) == 3 and _same(pts, mark["points"]),
                       f"EUR {size} / {piece['id']} CAD pens ayakları veya ucu farklı.")
                dart_paths[piece["id"], mark["id"]] = pts
        for key,path in (("net",lines[0]),("cut",by_id[row["tcadId"]])):
            _check(path["Metadata"]["Size"] == str(size) and path["Closed"] is (key == "cut"),
                   f"EUR {size} CAD beden veya hat türü farklı.")
            pts = [(p["X"]-dx,p["Y"]-dy) for p in path["Points"]]
            if path["Closed"]:
                pts.append(pts[0])
            _check(len(pts) >= 4 and len(pts) == len(piece[key]) and
                   all(math.dist(a,b) <= 1e-6 for a,b in zip(pts,piece[key])),
                   f"EUR {size} / {piece['id']} {key.upper()} CAD çizgisi kaynakla farklı.")
            geometry[key][row["id"]] = _shape_key(pts)
    return {k: hashlib.sha256(json.dumps(sorted(v.values()), separators=(",",":")).encode()).hexdigest()
            for k,v in geometry.items()}


def _grade_source(pattern, construction=None):
    """Read the ordered NET path from each independent size. Never pair by vertex index."""
    _check(pattern["units"] == "mm", "Seri NET birimi mm olmalı.")
    if construction is None:
        construction = {}
    _check_construction(pattern, construction)
    if pattern["kind"] == "etek":
        closed_waist = 2 * construction["sector"]["waistFlatMm"]
        hip = None  # No finished hip section is measured on a hanging sector.
    else:
        waist = {}
        _closure(pattern, waist)
        closed_waist = waist["closedWaistMm"]
        hip, _ = _hip_sections(pattern, {})
    parts = {}
    for part in pattern["pieces"]:
        edges = {}
        start = 0
        for e in part["edges"]:
            count = len(e["points"])
            points = part["net"][start:start+count]
            start += count-1
            length = _path_length(points)
            _check(math.isfinite(length) and length > 0, "Seri kenar uzunluğu geçersiz.")
            edges[e["id"]] = (points[0], points[-1], length)
        parts[part["id"]] = edges
    return pattern["body"], closed_waist, hip, parts


def _grade_walk(sources):
    """Measured differences, not grade rules or acceptance tolerances."""
    def offset(a, b):
        return [b[0]-a[0], b[1]-a[1]]

    sizes = sorted(sources)
    steps = []
    for before, after in zip(sizes, sizes[1:]):
        a, waist_a, hip_a, left = sources[before]
        b, waist_b, hip_b, right = sources[after]
        _check(left.keys() == right.keys(), "Seride parça listesi değişti.")
        parts = []
        for code, original in left.items():
            _check(tuple(original) == tuple(right[code]), f"{code} yönlü kenar sırası farklı.")
            edges = []
            for key, (start, end, length) in original.items():
                first, last, new_length = right[code][key]
                edges.append(dict(id=key, startDeltaMm=offset(start, first), endDeltaMm=offset(end, last),
                                  lengthDeltaMm=new_length-length))
            parts.append(dict(id=code, edges=edges))
        steps.append(dict(fromSize=before, toSize=after,
                          waistBodyDeltaMm=(b["waistCm"]-a["waistCm"])*10,
                          hipBodyDeltaMm=(b["hipCm"]-a["hipCm"])*10,
                          waistNetDeltaMm=waist_b-waist_a,
                          hipNetDeltaMm=None if hip_a is None and hip_b is None else hip_b-hip_a, parts=parts))
    return dict(steps=steps, allControlPointsVerified=False, frame="source-net-mm")


def _dart_grade_row(pattern, grade, source_hash, dart_paths):
    """Measure each sewn dart independently of the vertex count in other sizes."""
    body, closed_waist, hip, _ = grade
    size = body["eur"]
    trousers = pattern["kind"] == "olcupantolon"
    targets = {}
    for region, measured, field, criterion in (
            ("waist", closed_waist, "closedWaistMm" if trousers else "waistMm",
             "Kapalı bel" if trousers else "Dört kapalı bel ve kemer"),
            ("hip", hip, "hipLevelMm" if trousers else "hipMm", "Basen" if trousers else "Tam basen")):
        target = body[region+"Cm"]*10 + pattern["params"][region+"EaseMm"]
        _check(abs(target-pattern["finished"][field]) <= 1e-6 and
               abs(target-measured) <= _tolerance(pattern, criterion),
               f"EUR {size} serisinde vücut, bolluk ve NET çevresi farklı.")
        targets[region] = target
    pieces = {p["id"]: p for p in pattern["pieces"]}
    if trousers:
        from .trouser_fold import measure_grade
        _check(set(dart_paths) == {("M01", "BEL-PENS"), ("M02", "BEL-PENS")},
               f"EUR {size} pantolon CAD pens kimlikleri farklı.")
        _seams(pattern, {})  # actual side, inseam and waistband notches, separate from dart feet
        darts = [measure_grade(pieces[code], targets["waist"], targets["hip"], dart_paths[code, "BEL-PENS"])
                 for code in ("M01", "M02")]
        return dict(size=size, sourceSha256=source_hash, darts=darts)
    _skirt_fold(pattern)  # includes the centre fold, the actual CUT lips and their link to NET feet
    difference = (targets["hip"]-targets["waist"])/2
    _check(difference > 0, "Etek pensleri için pozitif yarım basen–bel farkı gerekli.")
    # duzetek.waistline / solve_width: centre-to-side axis fraction, share of
    # the half-circumference difference, depth and waist ordinate in source mm.
    plan = (("D01", "F1", .48, .145, 90, -2),
            ("D02", "B1", .34, .14, 135, -1),
            ("D02", "B2", .655, .10, 110, -3))
    darts = []
    for code, name, fraction, share, depth, y in plan:
        p = pieces[code]
        path = p["net"][:len(p["edges"][0]["points"])]
        _check(path[0] == [0, 0] and path[-1][0] > 0 and path[-1] == pieces["D01"]["edges"][0]["points"][-1],
               f"EUR {size} / {code} bel hattı merkezden yana yürümüyor.")
        dart, = [d for d in p["darts"] if d["id"] == name]
        left, apex, right = dart["points"]
        indices = []
        for foot in (left, right):
            matches = [i for i, v in enumerate(path) if math.dist(v, foot) <= 1e-6]
            _check(len(matches) == 1, f"EUR {size} / {name} pens ayağı NET üzerinde tekil değil.")
            indices.append(matches[0])
        i, j = indices
        _check(j == i+2, f"EUR {size} / {name} pens yönü farklı.")
        a, b = path[i], path[j]
        axis, level = [(u+v)/2 for u, v in zip(a, b)]
        target_x = path[-1][0]*fraction
        mouth = difference*share
        half = mouth/2
        expected = [(target_x-half, y), (target_x, y+depth), (target_x+half, y),
                    (target_x, y-half*half/depth)]
        measured = [a, apex, b, path[i+1]]
        # Same numerical coordinate precision as the source-to-CAD comparison.
        # No physical grade tolerance or fit decision is inferred from this.
        _check(_same(measured, expected), f"EUR {size} / {name} pensi etek kuruluş kuralıyla uyuşmuyor.")
        stations = []
        for index, suffix in ((i, "A"), (j, "B")):
            mark, = [n for n in p["notches"] if n["edge"] == "bel" and n["id"] == name+suffix]
            station = _path_length(path[:index+1])
            _check(math.dist(path[index], mark["netXY"]) <= 1e-6 and
                   abs(mark["netStationMm"]-station) <= 1e-6 and
                   abs(mark["s"]*_path_length(path)-station) <= 1e-6,
                   f"EUR {size} / {name+suffix} bel çıtı yönlü NET ayağında değil.")
            stations.append(station)
        darts.append(dict(piece=code, id=name, mouthMm=math.dist(a,b), targetMouthMm=mouth,
                          axisXmm=axis, targetAxisXmm=target_x, lengthMm=math.dist((axis,level),apex),
                          targetLengthMm=depth, turn=dart["turn"], footStationsMm=stations,
                          maxResidualMm=max(map(math.dist, measured, expected))))
    return dict(size=size, sourceSha256=source_hash, differenceMm=difference, darts=darts)


def _dart_grade(rows, rules):
    rows.sort(key=lambda row: row["size"])
    trousers = "olcupantolon.py" in rules
    steps = []
    for before, after in zip(rows, rows[1:]):
        deltas = []
        for a, b in zip(before["darts"], after["darts"], strict=True):
            _check((a["piece"], a["id"]) == (b["piece"], b["id"]), "Seride pens kimliği değişti.")
            delta = dict(piece=a["piece"], id=a["id"], mouthDeltaMm=b["mouthMm"]-a["mouthMm"],
                         lengthDeltaMm=b["lengthMm"]-a["lengthMm"])
            if trousers:
                delta["pointDeltasMm"] = [[x2-x1, y2-y1] for (x1,y1),(x2,y2) in
                                          zip(a["pointsMm"], b["pointsMm"], strict=True)]
            else:
                delta["axisDeltaMm"] = b["axisXmm"]-a["axisXmm"]
            deltas.append(delta)
        steps.append(dict(fromSize=before["size"], toSize=after["size"], darts=deltas))
    measured = [d for row in rows for d in row["darts"]]
    rule_source = "olcupantolon.py:87-98,132-169 / pantolon.py:112-178" if trousers else "duzetek.py:39-59,68-78"
    return dict(rows=rows, steps=steps, dartCount=len(measured), ruleSource=rule_source,
                ruleSha256=rules["olcupantolon.py" if trousers else "duzetek.py"], ruleHashes=rules,
                maxResidualMm=max(d["maxResidualMm"] for d in measured),
                gradeToleranceMm=None, allControlPointsVerified=False, physicalFitVerified=False,
                productionApproved=False)


def series_evidence(jobs):
    """Measure grade changes only after binding source and CAD to the same EUR row."""
    try:
        sizes = [j["size"] for j in jobs]
        _check(2 <= len(sizes) <= 16 and len(set(sizes)) == len(sizes)
               and all(type(s) is int and s in range(32,63,2) for s in sizes), "Seri bedenleri geçersiz.")
        _need(settings.CONFIGURED, "Seri için onaylı beden tablosu gerekli.")
        table_name = "NEW_MODEL_BODY_STANDARD.json"
        raw = (settings.WORKSPACE / table_name).read_bytes()
        standard = json.loads(raw)
        table_digest = hashlib.sha256(raw).hexdigest()
        _check(standard["id"] == "user-eur-body-20261112" and standard["unit"] == "cm" and
               standard["measurementKind"] == "full-body-circumferences", "EUR tablosu tanınmadı.")
        rows = []
        grades = {}
        dart_rows = []
        sector_inputs = set()
        model = jobs[0]["model"]
        rule_names = {"duzetek": ("duzetek.py",), "olcupantolon": ("olcupantolon.py", "pantolon.py"),
                      "etek": ("etek.py", "pay.py")}
        rules = {name: hashlib.sha256((settings.WORKSPACE/"tools/kalip_atolye"/name).read_bytes()).hexdigest()
                 for name in rule_names.get(model, ())}
        for item in jobs:
            folder = Path(item["folder"]).resolve(strict=True)
            size = item["size"]
            job = json.loads((folder/"marker.json").read_bytes())
            keys = ("model","photoSha256","lengthMm","sets","widthMm")
            _check(all(job[k] == item[k] == jobs[0][k] for k in keys), "Seri girdileri uyuşmuyor.")
            sources = job["sources"]
            def load(name):
                return json.loads(_read(folder,name,sources[name]))
            record = load("kayit.json")
            pattern = load("kalip.json")
            study = load("fotograf.json")
            _read(folder,"kalip.dxf",sources["kalip.dxf"])
            for name in ("kalip.json","kalip.dxf","fotograf.json"):
                _check(record["files"][name] == sources[name], f"Seride {name} değişti.")
            _check(job["lengthMm"] == pattern["params"]["lengthMm"] == study["decision"]["inputs"]["lengthMm"],
                   f"EUR {size} ürün boyu kalıp ve fotoğraf kararıyla farklı.")
            refs = [v for k,v in record["dependencies"].items() if k.replace(chr(92),"/").split("/")[-1] == table_name]
            _check(refs == [table_digest] and job["size"] == pattern["size"] == record["size"] == size and
                   study["decision"]["size"] == size and study["decision"]["bodyFromImage"] is False and
                   [r for r in standard["sizes"] if r["eur"] == size] == [pattern["body"]] == [study["decision"]["row"]],
                   f"EUR {size} için kullanılan ölçü satırı değişti.")
            _check(pattern["studyId"] == study["drawingId"] == record["drawingId"] and
                   pattern["kind"] == job["model"] and study["trace"]["inputSha256"] == job["photoSha256"],
                   "Seride fotoğraf veya çizim kimliği farklı.")
            review = json.loads(_review_bytes(folder,job))
            _check(review["size"] == size and review["manifestSha256"] == sources["kayit.json"] and
                   review["sha256"]["json"] == sources["kalip.json"] and review["sha256"]["dxf"] == sources["kalip.dxf"],
                   "Seride CAD kaynağı değişti.")
            cad = json.loads(_read(folder,"review.tcad",review["reviewSha256"]))
            dart_paths = {}
            geometry = _series_geometry(pattern,review,cad,size,dart_paths)
            construction = {}
            grades[size] = _grade_source(pattern, construction)
            for name, digest in rules.items():
                matches = [v for k, v in record["dependencies"].items()
                           if k.replace(chr(92), "/").split("/")[-1] == name]
                _check(matches == [digest], f"EUR {size} kuruluş kaynağı değişti: {name}")
            if model == "etek":
                from .circle_skirt import check_photo
                check_photo(pattern, study, record, job, construction["sector"])
                sector_inputs.add((study["trace"]["pixelSha256"], study["trace"]["ratio"], pattern["params"]["arcDeg"]))
                _check(len(sector_inputs) == 1, "Seride kloş fotoğrafı veya seçilen açı değişti.")
            elif rules:
                dart_rows.append(_dart_grade_row(pattern, grades[size], sources["kalip.json"], dart_paths))
            rows.append(dict(size=size, body=pattern["body"], templates=len(pattern["pieces"]),
                             tcadSha256=review["reviewSha256"], geometry=geometry))
            if model == "etek":
                rows[-1].update(sector=construction["sector"], sourceSha256=sources["kalip.json"], ruleHashes=rules)
        for key in ("net","cut"):
            _check(len({r["geometry"][key] for r in rows}) == len(sizes),
                   f"Seride farklı bedenlere aynı {key.upper()} geometrisi verilmiş.")
        evidence = dict(schema=1,sizes=sizes,independentRows=len(rows),uniqueGeometry=len(rows),rows=rows,
                        tableSha256=table_digest,gradeWalk=_grade_walk(grades),productionApproved=False)
        if dart_rows:
            evidence["trouserDartGrade" if model == "olcupantolon" else "skirtDartGrade"] = _dart_grade(dart_rows, rules)
        return evidence
    except _Issue as exc:
        raise ValueError(str(exc)) from exc
    except (IndexError,KeyError,OSError,TypeError,OverflowError) as exc:
        raise ValueError("Beden serisi kanıtı okunamadı.") from exc


def build_report(job, folder):
    """Build checked evidence without writing files or trusting earlier status flags."""
    folder = Path(folder).resolve()
    checks = []
    status_counts = dict.fromkeys(("pass","blocked","failed","not_run"),0)
    sources = {}
    plots = {}
    layouts = job.get("layouts") or []

    from . import registered_quality as blouse
    from . import registered_dress_quality as dress
    from . import registered_suit_quality as suit
    registered = {"bluz":blouse,"elbise":dress,"ceket":suit,"pantolon":suit}.get(job.get("model"))
    circle = job.get("model") == "etek"
    circle_data = {}
    sector_rows = []

    def sector(pattern, output=None):
        if not circle_data:
            from .circle_skirt import check_photo
            evidence = {}
            _check_construction(pattern, evidence, sector_rows=sector_rows)
            check_photo(pattern, source("fotograf.json"), source("kayit.json"), job, evidence["sector"])
            circle_data.update(evidence)
        if output is not None:
            output.update(circle_data)
        return circle_data["sector"]

    def source(name):
        if name not in sources:
            raw = _read(folder,name,job.get("sources",{}).get(name))
            sources[name] = json.loads(raw)
        return sources[name]

    def plot(page):
        if id(page) not in plots:
            plots[id(page)] = _plot(folder,page)
        return plots[id(page)]

    def inspect(key,name,fn):
        evidence = {}
        try:
            _need(job.get("schema") == 1 and layouts, "Pafta kaydı veya sayfaları eksik.")
            pattern = source("kalip.json")
            if registered:
                registered.identity(job,pattern,source("fotograf.json"),source("kayit.json"))
            templates = {p["id"]:p for p in pattern["pieces"]}
            _need(templates and pattern["units"] == "mm", "Milimetre cinsinden kaynak şablon eksik.")
            items = [(p,templates.get(p["code"]),page) for page in layouts for p in page["pieces"]]
            if key == "inventory":
                _check(items and all(t for _,t,_ in items), "Pastal boş veya bilinmeyen şablon içeriyor.")
            _need(items and all(t for _,t,_ in items), "Yerleşim kopyası veya kaynak şablonu eksik.")
            state, message = fn(pattern,items,evidence)
        except _Issue as err:
            state, message = err.status, str(err)
        except (KeyError, IndexError, StopIteration, OSError, TypeError, AttributeError):
            state, message = "blocked","Kaynakta bu denetimin zorunlu alanı eksik veya okunamıyor."
        except (ValueError, ArithmeticError):
            state, message, evidence = "failed","Geçersiz geometri veya veri biçimi.",{}
        try:
            json.dumps(evidence, allow_nan=False)
        except (ValueError,TypeError):
            state, message, evidence = "failed","Sayısal kanıt geçersiz.",{}
        checks.append(dict(id=key,name=name,status=state,message=message,evidence=evidence))
        status_counts[state] += 1

    def design(pattern, items, e):
        if registered:
            return registered.design(pattern, items, e, plot)
        photo = source("fotograf.json")
        decision = photo["decision"]
        _check(job["photoSha256"] == photo["trace"]["inputSha256"] and
               pattern["studyId"] == photo["drawingId"] and pattern["kind"] == decision["kind"] == job["model"] and
               pattern["params"]["lengthMm"] == decision["inputs"]["lengthMm"] == job["lengthMm"],
               "Fotoğraf, model veya ürün boyu kaynakla uyuşmuyor.")
        count = deferred = 0
        for p,src,page in items:
            _check(len(p["marks"]) == len(src["marks"]), f"{p['code']} işaret sayısı değişmiş.")
            for mark,ref in zip(p["marks"],src["marks"]):
                _check(mark["role"] == ref["role"] and
                       _same(mark["path"],_transfer(p,src,ref["points"])), f"{p['code']} işaret aktarımı değişmiş.")
                count += 1
                if ref.get("copyScope") == "wearer-left-only" or ref["role"] == "left-copy-zip-stop":
                    _check(pattern["kind"] == "olcupantolon" and ref["role"] == "left-copy-zip-stop"
                           and ref.get("copyScope") in (None, "wearer-left-only")
                           and mark.get("copyScope") == "wearer-left-only" and mark.get("plot") is False,
                           "Sol fermuar için kumaş yüzü belirlenmeden işaret etkinleştirilmiş.")
                    line = _units(mark["path"],page)
                    _check(line not in plot(page) and line[::-1] not in plot(page),
                           "Sol fermuar konumu PLT üzerine erken çizilmiş.")
                    deferred += 1
                else:
                    _check(ref.get("plot",True) is True and mark.get("plot",True) is True and
                           mark.get("copyScope") is None and _units(mark["path"],page) in plot(page),
                           "Zorunlu iç işaret PLT içinde eksik.")
        e.update(label=decision["label"], lengthMm=job["lengthMm"], marks=count, deferredMarks=deferred)
        if circle:
            angle = sector(pattern)["arcDeg"]
            e.update(arcDeg=angle, warning=decision.get("warning", ""))
            return "blocked", f"Kloş açısı {angle:g}° önerildi. Yan ve etek ucu açısını kâğıt provada karşılaştırın."
        return "blocked", f"{count} işaret aktarıldı. Fotoğraftaki ayrıntıların tamamı doğrulanmadı."

    def body(pattern, items, e):
        decision = source("fotograf.json")["decision"]
        size, row = job["size"],pattern["body"]
        _check(size == pattern["size"] == row["eur"] == decision["size"] and row == decision["row"] and
               decision["bodyFromImage"] is False, "Beden veya vücut ölçüsü kayıtları tutarsız.")
        e.update(size=size, bustCm=row["bustCm"],waistCm=row["waistCm"],hipCm=row["hipCm"])
        name = "NEW_MODEL_BODY_STANDARD.json"
        hashes = [v for k,v in source("kayit.json")["sources" if registered else "dependencies"].items()
                  if k.replace(chr(92),"/").split("/")[-1] == name]
        _need(len(hashes) == 1 and settings.CONFIGURED, "Onaylı EUR tablosunun kaynağı eksik.")
        ref = json.loads(_read(settings.WORKSPACE.resolve(),name,hashes[0]))
        _check(ref["id"] == "user-eur-body-20261112" and ref["unit"] == "cm" and
               ref["measurementKind"] == "full-body-circumferences" and
               [r for r in ref["sizes"] if r["eur"] == size] == [row], "Onaylı EUR satırıyla ölçüler uyuşmuyor.")
        e.update(tableSha256=hashes[0])
        return "pass", f"EUR {size} göğüs, bel ve basen çevreleri tabloyla aynı."

    def fabric(pattern, items, e):
        if registered:
            return registered.fabric(pattern,items,e)
        recipe = _recipe(pattern)
        materials = set()
        for p,src,page in items:
            _need(src.get("material") and src["material"].strip(), "Kumaş bilgisi eksik.")
            _check(src["material"] == p["material"] == page["material"], "Kopya farklı kumaş sayfasında.")
            _check(recipe[src["id"]][2] == src["material"], "Kumaş türü ile kaynak yöntem uyuşmuyor.")
            materials.add(p["material"])
        e.update(materials=sorted(materials), decision=source("fotograf.json")["decision"]["material"])
        _need(e["decision"] and (circle or pattern.get("finished")), "Kumaş kararı veya bitmiş ölçü kaydı eksik.")
        _check(e["decision"] == "Esnemeyen dokuma denemesi. Kumaş testi yok.",
               "Fotoğrafın kumaş kararı ile dokuma yöntemi uyuşmuyor.")
        if circle:
            e.update(netClosedWaistMm=2*sector(pattern)["waistFlatMm"],
                     waistEaseMm=pattern["params"]["waistEaseMm"], netHipMm=None, physicalFabricTest=False)
            return "blocked", "Bel bolluğu 20 mm. Kloş eteğin basen kesiti ve kumaş dökümü provada ölçülmeli."
        waist = {}
        _closure(pattern, waist)
        hip, hip_tol = _hip_sections(pattern, e)
        e.update(netClosedWaistMm=waist["closedWaistMm"],waistToleranceMm=waist["toleranceMm"],
                 physicalFabricTest=False)
        for part,names in (("waist",("waistMm","closedWaistMm")),("hip",("hipMm","hipLevelMm"))):
            ease = pattern["params"][part+"EaseMm"]
            actual = next(pattern["finished"][n] for n in names if n in pattern["finished"])
            e[part+"EaseMm"] = ease
            measured, tol = (waist["closedWaistMm"],waist["toleranceMm"]) if part == "waist" else (hip,hip_tol)
            _check(abs(measured-actual) <= tol, "Ölçülen NET çevresi bitmiş hedeften farklı.")
            _check(abs(pattern["body"][part+"Cm"]*10 + ease - actual) <= 1e-5,
                   "Bitmiş çevre ile vücut ve bolluk toplamı farklı.")
        return "pass", "Kumaş kaydı ayrı. Bel ve basen bollukları çevrelerle tutarlı. Kumaş deneyi açık."

    def folds(pattern, items, e):
        if registered:
            registered.construction(pattern,e)
        elif circle:
            sector(pattern, e)
        else:
            _check_construction(pattern,e)
        expected = set(pattern["totals"]["foldPieces"])
        count = 0
        for p,src,page in items:
            folded = [edge for edge in src["edges"] if edge.get("fold")]
            active = src["id"] in expected
            _check(len(folded) == int(active) and (src["method"] == "kat") == active and
                   p["method"] == src["method"] and bool(p["fold"]) == active == page["fold"],
                   f"{p['code']} kumaş katı türü veya sayfası tutarsız.")
            if active:
                span = fold_cut_span(src,folded[0])
                _check(folded[0]["sa"] == 0 and not p["mirror"] and len(page["pieces"]) == 1 and
                       _same(p["fold"],_transfer(p,src,span)) and all(abs(x-12)<1e-5 for x,y in p["fold"]),
                       f"{p['code']} katı sıfır paylı sol sınıra oturmuyor.")
                count += 1
        e.update(foldCopies=count, templates=sorted(expected))
        _check(count == job["sets"]*len(expected), "Kumaş katı kopya sayısı farklı.")
        if registered is dress:
            dress.faces(items,e)
            return "blocked", "Kalıbın yazılı yüzü yukarıdır. Ana kumaşın düz yüzü yukarı, astarın düz yüzü aşağı yerleştirilir. Gerçek kumaş serimi bekliyor."
        return "pass", f"{count} kumaş katı kopyası. Katlı ve açık kenarlar kaynakla aynı."

    def check_copy_identity(pattern, items):
        indices = {s["id"]: i for i,s in enumerate(pattern["pieces"])}
        for p,src,page in items:
            origin = uuid.uuid5(uuid.NAMESPACE_URL, f"sheet:{job['sources']['kalip.json']}/{indices[p['code']]}")
            copy = uuid.uuid5(origin, f"copy/{p['copy']-1}")
            _check(str(origin)==p["sourceId"] and str(uuid.uuid5(copy,str(p["set"])))==p["copyId"] and
                   p["name"]==src["name"] and p["method"]==src["method"] and
                   p["notches"]==len(src["notches"]) and p["material"]==src["material"]==page["material"],
                   "Beden, şablon, set ya da kopya kimliği değiştirilmiş.")

    def allowance(pattern, items, e):
        for piece in pattern["pieces"]:
            _bind_edges(piece)
        edges = [edge for p in pattern["pieces"] for edge in p["edges"]]
        _need(edges, "Kenar payları yok.")
        _check(all(math.isfinite(edge["sa"]) and edge["sa"] >= 0 for edge in edges), "Negatif veya geçersiz kenar payı.")
        for p,src,page in items:
            _check(_same(p["cut"],_transfer(p,src,src["cut"])), "Yerleşimde CUT değişmiş veya ikinci pay eklenmiş.")
        e.update(edges=len(edges), allowancesMm=sorted({edge["sa"] for edge in edges}), rigidCopies=len(items))
        band_id = {"duzetek":"D03", "olcupantolon":"M03"}.get(job.get("model"))
        if band_id and job["model"] == pattern.get("kind"):
            for piece in pattern["pieces"]:
                if piece["id"] == band_id and piece.get("name") == _FLAT[job["model"]][band_id][0]:
                    e["waistbandFold"] = {"piece":band_id}
                    _waistband_fold(piece, e["waistbandFold"])
        proved,total = _allowance_support(pattern["pieces"], e)
        # A partial geometric test coupon has no pattern identity. Its measured
        # offset still matters, but a recipe cannot be inferred from a reused id.
        _need(all(piece.get("name") for piece in pattern["pieces"]), "Pay kararı için parça işlevi eksik.")
        recipe = registered.PIECES if registered else _recipe(pattern)
        for piece in pattern["pieces"]:
            name,*_,expected = recipe[piece["id"]]
            _check(name == piece["name"] and {a["id"]:a["sa"] for a in piece["edges"]} == expected,
                   "Kenar payı bu modelin kaynak kararı ile uyuşmuyor.")
        if circle:
            from .final_cut import measure
            sector(pattern)
            check_copy_identity(pattern, items)
            e.update(hemAllowanceMm=0, frontFoldMm=0, backCenterMm=15)
            measure(job, pattern, items, e, sector_rows=sector_rows)
            return "pass", (f"{proved}/{total} NET doğrultusunda pay ölçüldü. Üç şablonun çıtlı CUT çevresi eşleşti. "
                            "Etek ucu ve ön kat paysız. Arka orta 15 mm. Biye ve kat dönüşünü numunede kontrol edin.")
        if "waistbandFold" in e:
            from .final_cut import measure
            measure(job, pattern, items, e)
            return "pass", (f"{proved}/{total} NET doğrultusunda pay ölçüldü. Üç şablonun çıtlı CUT çevresi eşleşti. "
                            f"{band_id} kemerinin kat dönüşü ölçüldü.")
        return "blocked", (f"{proved}/{total} NET doğrultusunda pay ölçüldü. Pastalda ikinci pay yok. "
                           "Köşe ve kat dönüşleri ayrıca kontrol edilmeli.")

    def inventory(pattern, items, e):
        if registered:
            registered.construction(pattern,e)
            if registered is dress:
                dress.faces(items,e)
        elif circle:
            sector(pattern, e)
        else:
            _check_construction(pattern,e)
        # These paper jobs all come from marker._place, with the same margins and gap.
        blouse.layout_bounds(job,e)
        check_copy_identity(pattern, items)
        counts = Counter((p["code"],p["set"],p["copy"]) for p,src,page in items)
        wanted = Counter((s["id"],n,c) for s in pattern["pieces"] for n in range(1,job["sets"]+1)
                         for c in range(1,s["quantity"]+1))
        e.update(copies=len(items), sets=job["sets"], expected=sum(wanted.values()),
                 byTemplate=dict(Counter(p["code"] for p,src,page in items)))
        _check(counts == wanted and len(items) == job["quantity"] == job["sets"]*pattern["totals"]["units"] and
               len({p["copyId"] for p,src,page in items}) == len(items) and
               len({s["id"] for s in pattern["pieces"]}) == pattern["totals"]["templates"] == job["templates"] and
               all(p["mirror"] is (src["mirror"] and p["copy"] == 2) for p,src,page in items),
               "Şablon, set, ayna veya kopya adedi farklı.")
        return "pass", f"{job['sets']} sette {len(items)} kopyanın kimliği ve adedi doğru."

    def export(pattern, items, e):
        from . import paper_output
        checked = strokes = 0
        for index,page in enumerate(layouts,1):
            paths = plot(page)
            wanted = [_units(path,page) for _,path in paper_output.paths(job,page,index)]
            _check(paths == wanted, "PLT iplik oku, kat, işaret veya çizgi dizisi değişmiş.")
            strokes += len(paths)
            actual = Counter(line for line in paths if len(line)>=4 and line[0] == line[-1])
            expected = Counter()
            for p,src,layout in items:
                if layout is page:
                    _check(_same(p["cut"],_transfer(p,src,src["cut"])), "Kaynak CUT yerleşimde değişmiş.")
                    expected[_units(p["cut"],page)] += 1
                    checked += 1
            if registered is dress:
                # Closed lining basting triangles are pen marks. Their role,
                # vertices and copy transformation come from the source template.
                for p,src,layout in items:
                    if layout is not page:
                        continue
                    for ref in src["marks"]:
                        if ref["role"]=="baste":
                            _check(p["code"] in ("L01","L04") and len(ref["points"])==4 and
                                   ref["points"][0]==ref["points"][-1], "Kapalı astar teyeli geçersiz.")
                            path = _transfer(p,src,ref["points"])
                            mark, = [m for m in p["marks"] if m["role"]=="baste" and _same(m["path"],path)]
                            expected[_units(mark["path"],page)] += 1
            _check(actual == expected, "PLT kesim çevresi veya nokta dizisi değişmiş.")
        e.update(contours=checked, strokes=strokes, plotUnitsPerMm=40, pages=len(layouts))
        _reopen_outputs(folder,job,pattern,e)
        return "pass", f"{checked} CUT çevresi ve {strokes} PLT yolu eşleşti. PDF, DXF ve TCAD yeniden okundu."

    def labels(pattern, items, e):
        e["inside"] = 0
        for p,src,page in items:
            _label_inside(p,page,plot(page))
            e["inside"] += 1
        return "pass", f"{e['inside']} PLT etiketi kendi CUT çevresinin içinde."

    def plotter(pattern, items, e):
        for page in layouts:
            horizontal, vertical = set(), set()
            for line in plot(page):
                if len(line) == 2:
                    dx,dy = (abs(x-y) for x,y in zip(*line))
                    if (dx,dy) == (4000,0):
                        horizontal.update(line)
                    if (dx,dy) == (0,4000):
                        vertical.update(line)
            _check(page["plotUnitsPerMm"] == 40 and horizontal & vertical, "PLT cetveli veya birimi hatalı.")
        e.update(rulers=len(layouts), axisMm=100, deviceSent=job["deviceSent"])
        return "blocked", "PLT iki eksende 100 mm. Cihaz profili ve fiziksel ölçek açık."

    def closure(pattern, items, evidence):
        if circle:
            sector(pattern)
            return "not_run", "Kloş etekte dikilecek pens veya drape tanımlı değil."
        if registered in (dress,suit):
            return registered.closure(pattern,items,evidence)
        if registered is blouse:
            return "not_run","Bluzda dikilen pens veya drape tanımlı değil. Lastikli kanalın toplanması provada ölçülür."
        state, message = _closure_report(pattern,evidence)
        if pattern["kind"] == "olcupantolon":
            from .trouser_fold import measure_copies

            _check(job["model"] == pattern["kind"] and job["size"] == pattern["size"],
                   "Pantolon pensleri farklı bir modele veya bedene bağlı.")
            check_copy_identity(pattern, items)
            copies = measure_copies(items, job["sets"])
            evidence["foldedWaist"]["copies"] = copies
            maximum = max(row["cutObservation"][wing][direction] for row in copies
                          for wing in ("centreWing", "sideWing")
                          for direction in ("wingToWaistMm", "waistToWingMm"))
            message = (f"{len(copies)} pensin katlı kesim kanatlarında en büyük ölçülen fark "
                       f"{maximum:.4f} mm. CUT kabul toleransı açık.")
        return state, message

    inspect("design","Fotoğraf ve tasarım ayrıntıları",design)
    inspect("body","Onaylı vücut ölçüleri",body)
    inspect("fabric-ease","Kumaş ve bolluk",fabric)
    inspect("closure","Kapalı pens ve drape ölçüleri",closure)
    inspect("seams-notches","Karşılıklı dikiş ve çıtlar",
            registered.seams if registered else lambda p,i,e: _seams(p,e,sector=sector if circle else None))
    inspect("fold","Arka orta, pervaz ve kumaş katı",folds)
    inspect("allowance","Kenar payı tekrarı",allowance)
    inspect("all-sizes","Beden serisi",lambda p,i,e: ("not_run","Bu iş tek bedene ait. Seri sınanmadı."))
    inspect("inventory","Pastal kopya adedi",inventory)
    inspect("labels","Parça içi yazılar",labels)
    inspect("export","Dışa aktarılan kesim eğrileri",export)
    inspect("plotter","Plotter ölçeği ve profili",plotter)
    inspect("fit","Fiziksel prova",lambda p,i,e: ("not_run","Bu işte fiziksel prova kaydı yok."))
    return dict(schema=1,productionApproved=False,checks=checks,counts=status_counts)
