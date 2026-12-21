"""Checks for the registered EUR 36 blouse from the reviewed bluz.py revision."""
from collections import Counter
import math

from .marker_quality import (_bind_edges, _check, _path_length, _same, _station, _text_inside,
                             _tolerance, _transfer, _units)

_SOURCE = "4bb0c4388a4dab5828cbf62c7c2f1fb1ebe5c7a8c02309bf604470749b3af9ff"
_PHOTO = "c630c1f0ab699eea714ba52fd9f61be4b22865e6f3c4800a960d63042e45877a"
# name, cutting method, material, quantity, directed edges and allowances (mm)
PIECES = {
    "B01": ("Ön beden", "çift", "Dokuma", 2, {"shoulder":10,"arm":10,"side":10,"hem":20,"lace":10}),
    "B02": ("Arka beden tam açık", "tam", "Dokuma", 1,
            {"lace":10,"shoulder":10,"arm":10,"side":10,"hem":20,"hem_L":20,"side_L":10,"arm_L":10,"shoulder_L":10,"lace_L":10}),
    "S01": ("Kol, lastik kanallı", "çift", "Dokuma", 2,
            {"frontCap":10,"backCap":10,"backUnder":10,"wrist":20,"frontUnder":10}),
    "L01": ("Ön şekilli dantel", "çift", "Dantel", 2, {"shoulder":10,"body":10,"motif":0,"free":0}),
    "L02": ("Arka yaka danteli tam açık", "tam", "Dantel", 1,
            {"free":0,"shoulder":10,"body":10,"body_L":10,"shoulder_L":10,"free_L":0}),
    "T01": ("Verev bağ", "4", "Dokuma", 4, {"top":10,"end":10,"bottom":10,"start":10}),
    "C01": ("Lastik kanalı", "2", "Dokuma", 2, {"top":10,"end":10,"bottom":10,"start":10}),
}


def identity(job, pattern, photo, manifest):
    from .reference_photo import _CATALOG
    digest = photo.get("photoSha256", photo.get("trace", {}).get("inputSha256"))
    _check(job["inputMode"] == "saved" and job["photoSha256"] == digest == _PHOTO and
           photo["match"] == job["referenceMatch"] == "exact_sha256" and photo["catalogSha256"] == job["catalogSha256"] == _CATALOG and
           photo["drawingId"] == pattern["studyId"] and photo["decision"]["kind"] == "bluz" and
           photo["trace"]["inputSha256"] == digest and photo["decision"]["inputs"]["lengthMm"] == 700 and
           manifest["kind"] == pattern["kind"] == job["model"] == "bluz" and
           manifest["size"] == pattern["size"] == job["size"] == 36 and
           manifest["options"] == pattern["params"] and job["lengthMm"] == pattern["params"]["lengthMm"] == 700 and
           manifest["sources"]["tools/kalip_atolye/bluz.py"] == _SOURCE and
           all(manifest["files"][key] == job["sources"][key] for key in ("kalip.json","kalip.dxf")),
           "Fotoğraf, bluz çizim sürümü, beden veya boy kaydı farklı.")


def construction(pattern, e):
    _check(Counter(p["id"] for p in pattern["pieces"]) == Counter(PIECES.keys()), "Bluz şablon listesi farklı.")
    for p in pattern["pieces"]:
        name,method,material,qty,edges = PIECES[p["id"]]
        _bind_edges(p)
        _check((p["name"],p["method"],p["material"],p["quantity"]) == (name,method,material,qty) and
               p["mirror"] is (method == "çift") and [x["id"] for x in p["edges"]] == list(edges) and
               all(not x.get("fold") for x in p["edges"]), "Bluz parça işlevi veya kesim yöntemi farklı.")
    _check(pattern["totals"]["foldPieces"] == [], "Bluzun tüm şablonları açık kesime ait.")
    e.update(sourceRevision=_SOURCE, templates=7)


def layout_bounds(job, evidence):
    for page in job["layouts"]:
        boxes = []
        _check(page["widthMm"] == job["widthMm"] and page["lengthMm"] <= 4990,
               "Kâğıt sayfasının eni veya boyu geçersiz.")
        for piece in page["pieces"]:
            xs,ys = zip(*piece["cut"])
            left,top,right,bottom = min(xs),min(ys),max(xs),max(ys)
            _check(left>=12-1e-6 and top>=54-1e-6 and right<=page["widthMm"]-12+1e-6 and
                   bottom<=page["lengthMm"]-142+1e-6, "Kesim konturu kâğıt yerleşim sınırını aşıyor.")
            _check(all(max(left-x1,x0-right,top-y1,y0-bottom)>=8-1e-6 for x0,y0,x1,y1 in boxes),
                   "Kesim kopyaları arasındaki 8 mm boşluk sağlanmadı.")
            boxes.append((left,top,right,bottom))
    evidence.update(pagesWithinBounds=len(job["layouts"]), requiredGapMm=8)


def _glyph_strokes(piece, src, mark):
    # Read direction stays upright on both sleeves. Source positions and
    # height determine the complete nine strokes, independent of the writer.
    _check(piece["code"] == "S01" and mark["role"] == mark["text"] == "ÖN" and
           mark["heightMm"] == 6 and len(mark["points"]) == 1, "Kolun ön yön notu farklı.")
    (x,y), = _transfer(piece,src,mark["points"])
    u = mark["heightMm"]/4
    strokes = (((0,-1.1),(0,-.8)),((2,-1.1),(2,-.8)),((0,0),(2,0)),((2,0),(2,4)),
               ((2,4),(0,4)),((0,4),(0,0)),((3.5,4),(3.5,0)),((3.5,0),(5.5,4)),((5.5,4),(5.5,0)))
    return [[(x+u*a,y+u*b) for a,b in path] for path in strokes]


def design(pattern, items, e, plot):
    words = lines = 0
    for p,src,page in items:
        expected = []
        for ref in src["marks"]:
            if ref.get("text"):
                strokes = _glyph_strokes(p,src,ref)
                _text_inside([_units(s,page) for s in strokes], _units(p["cut"],page), "ÖN")
                expected.extend((ref,path) for path in strokes)
                words += 1
            else:
                expected.append((ref,_transfer(p,src,ref["points"])))
        _check(len(expected)==len(p["marks"]), "Aktarılan bluz işaret adedi farklı.")
        for (ref,path),mark in zip(expected,p["marks"]):
            units = _units(path,page)
            _check(mark["role"] == ref["role"] and mark.get("text") == ref.get("text") and
                   _same(mark["path"],path) and mark.get("plot",True) is True and
                   plot(page).count(units) == 1, "Bluz işaretinin konumu veya PLT çizgisi farklı.")
            lines += 1
        if p["code"]=="T01":
            ring = _units(p["cut"],page)
            a,b = max(zip(ring,ring[1:]), key=lambda pair: math.dist(*pair))
            _check(ring in plot(page) and abs(abs(b[0]-a[0])-abs(b[1]-a[1]))<=2 and
                   abs(math.dist(a,b)/40-370)<=math.sqrt(2)/40, "Verev bağın kesim boyu veya 45° yönü farklı.")
    _check(words == sum(p["code"]=="S01" for p,_,_ in items) and words>0, "Kol ÖN yazısı eksik.")
    e.update(printedSleeveNotes=words, printedMarkStrokes=lines, biasAngleDeg=45)
    return "blocked", f"{words} kolun ÖN yazısı ve verev bağlar PLT üzerinde doğrulandı. Dantelin motif uyumu provada açık."


def fabric(pattern, items, e):
    construction(pattern,e)
    for p,src,page in items:
        _check(page["material"] == p["material"] == src["material"], "Bluz kumaş sayfası farklı.")
    by_id = {p["id"]:p for p in pattern["pieces"]}
    underarm = []
    for code in ("B01","B02"):
        p = by_id[code]
        side, = [x["points"] for x in p["edges"] if x["id"]=="side"]
        arm, = [x["points"] for x in p["edges"] if x["id"]=="arm"]
        _check(side[0] == arm[-1] and side[0][1]==240, "Koltuk altı kesiti farklı.")
        underarm.append(side[0][0])
    measured = 2*sum(underarm)
    ease = pattern["params"]["chestEaseMm"]
    _check(ease == 240 and abs(measured - pattern["body"]["bustCm"]*10 - ease)
           <= _tolerance(pattern,"Koltuk altı nominal tam çevre"), "Nominal koltuk altı bolluğu farklı.")
    e.update(materials=["Dokuma","Dantel"], nominalUnderarmMm=measured, chestEaseMm=ease, physicalFabricTest=False)
    return "blocked", f"Ön ortalar yan yana {measured:.0f} mm. Bağlandığındaki açıklık ve kumaş testi bekliyor."


def seams(pattern, items, e):
    by_id = {p["id"]:p for p in pattern["pieces"]}
    for p in by_id.values():
        _bind_edges(p)
    measured = {}
    for code,cap,reverse,roles in (("B01","frontCap",False,["Ön kol"]),
                                    ("B02","backCap",True,["Arka kol 1","Arka kol 2"])):
        def stations(p, edge, backwards):
            path, = [v["points"] for v in p["edges"] if v["id"]==edge]
            length = _path_length(path)
            result = []
            for role in roles:
                mark, = [m for m in p["notches"] if m["role"]==role and m["edge"]==edge]
                at = _station(path,mark["netXY"])
                _check(abs(at-mark["netStationMm"])<=1e-5, "Kol çıtı yönlü NET yolundan ayrılmış.")
                result.append(length-at if backwards else at)
            return [0,*result,length]
        hole = stations(by_id[code],"arm",True)
        sleeve = stations(by_id["S01"],cap,reverse)
        ease = [(b-a)-(v-u) for a,b,u,v in zip(sleeve,sleeve[1:],hole,hole[1:])]
        for i,value in enumerate(ease):
            target = 5 if i==len(roles) else 0
            label = ("Ön" if code=="B01" else "Arka")+" çıttan omuza yedirme" if target else roles[i]+" çıtına kadar yedirmesiz bölüm"
            _check(abs(value-target)<=_tolerance(pattern,label), "Kol başında çıtlar arası yedirme farklı.")
        measured[cap]=ease
    e.update(capEaseByIntervalMm=measured)
    return "blocked", "Ön ve arka kol başında son çıttan omuza ayrı 5 mm ölçüldü. Diğer montaj hatları açık."
