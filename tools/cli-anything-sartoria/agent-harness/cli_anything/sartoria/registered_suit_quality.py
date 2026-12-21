"""Measured paper evidence for the registered jacket and trouser components."""
from collections import Counter
import math

from .marker_quality import (_bind_edges, _check, _path_length, _same, _station,
                             _text_inside, _transfer, _units)

PHOTO = "fc6104ebd27192993804a580e9b1fd1fb5b988bcbfa49d00fb169d4eb381880a"
REVISIONS = {"ceket":"149ca77634b8d3520db22d3c466c49ed501b3c1fbe62219521ab40c4afe5a0f3",
             "pantolon":"218ee4618feafa0c1c5c8ff34d500285281aec9ad010b16e449475de93c16103"}
# Per-edge decisions from the registered components. Interfacing uses zero on every edge.
def _edges(names, **specific):
    return {name:specific.get(name,10) for name in names.split()}


JACKET = {
    "J01":("Ön orta kup",_edges("shoulder princess hem opening closure neck", hem=30)),
    "J02":("Ön yan kup",_edges("shoulder armhole side hem princess", hem=30)),
    "J03":("Arka orta kup",_edges("neck shoulder princess hem centre",hem=30,centre=0)),
    "J04":("Arka yan kup",_edges("shoulder armhole side hem princess",hem=30)),
    "J05":("Opak üst kol",_edges("frontCap backCap backUnder band frontUnder")),
    "J06":("Uzun dantel kol",_edges("band backUnder wrist frontUnder")),
    "J07":("Geniş katlı manşet",_edges("attach tab end tabIn inner start")),
    "J08":("Ön V ve kapama pervazı",_edges("shoulder inner hem opening closure neck",hem=30)),
    "J09":("Arka yaka pervazı",_edges("neck shoulder inner centre",centre=0)),
    "J10":("Ön V ve kapama pervazı telası",dict.fromkeys("shoulder inner hem opening closure neck".split(),0)),
    "J11":("Arka yaka pervazı telası",dict.fromkeys("neck shoulder inner centre".split(),0)),
    "J12":("Manşet dış kat telası",dict.fromkeys("top end wrist start".split(),0)),
}
TROUSERS = {"T01":("Pantolon ön",_edges("waist side hem inseam rise",hem=30)),
            "T02":("Pantolon arka",_edges("waist side hem inseam rise",hem=30)),
            "T03":("Pantolon kemeri",_edges("attachOuter frontEnd attachInner backEnd"))}
PIECES = {**JACKET, **TROUSERS}
FOLDS = {"J03","J09","J11"}
TEXT = {"J05","J06","J07"}


def identity(job, pattern, photo, record):
    from .reference_photo import _CATALOG
    kind = job["model"]
    jacket = kind=="ceket"
    options = (dict(lengthMm=620,sleeveLengthMm=620) if jacket else
               dict(lengthMm=1120,hemFlatMm=340,calfFlatMm=240,waistEaseMm=20))
    revision = REVISIONS[kind]
    _check(job["component"]==photo["component"]==photo["decision"]["kind"]==record["kind"]==pattern["kind"]==kind and
           job["inputMode"]=="saved" and job["size"]==record["size"]==pattern["size"]==36 and
           job["catalogSha256"]==photo["catalogSha256"]==_CATALOG and job["referenceMatch"]==photo["match"]=="exact_sha256" and
           job["photoSha256"]==photo["photoSha256"]==photo["trace"]["inputSha256"]==PHOTO and
           photo["drawingId"]==pattern["studyId"] and photo["decision"]["inputs"]==options and
           photo["manifestSha256"]==job["sources"]["kayit.json"] and job["lengthMm"]==options["lengthMm"] and
           record["options"]==pattern["params"]==options and record["sources"][f"tools/kalip_atolye/{kind}.py"]==revision and
           all(record["files"][key]==job["sources"][key] for key in ("kalip.json","kalip.dxf")), "Takım fotoğrafı, bileşeni veya kalıp sürümü farklı.")
    measurements = photo["measurements"][kind]
    if jacket:
        _check(measurements["sampleTargetsCm"]["verticalLength"]==62, "Ceket boy kaynağı uyuşmuyor.")
    else:
        _check(measurements["userValues"]==[34,24,112] and measurements["interpretedCm"]==
               dict(hemFlatOneLeg=34,calfFlatOneLeg=24,sideAlongSeamIncludingBand=112), "Pantolon ölçü tanımı farklı.")


def construction(pattern, evidence):
    jacket = pattern["kind"]=="ceket"
    recipe = JACKET if jacket else TROUSERS
    _check(Counter(p["id"] for p in pattern["pieces"])==Counter(recipe.keys()), "Takım bileşeni şablon listesi farklı.")
    _check(set(pattern["totals"]["foldPieces"])==(FOLDS if jacket else set()), "Kat kesim listesi farklı.")
    for p in pattern["pieces"]:
        _bind_edges(p)
        code = p["id"]
        material = "ana kumaş"
        if jacket:
            material = {"J06":"Desenli dantel","J10":"İnce dokuma tela","J11":"İnce dokuma tela","J12":"İnce dokuma tela"}.get(code,"Ana dokuma")
        method = "kat" if code in FOLDS else "tam" if code=="T03" else "çift"
        name,edges = recipe[code]
        _check((p["name"],p["method"],p["material"])==(name,method,material) and
               p["mirror"] is (method=="çift") and p["quantity"]==(2 if method=="çift" else 1) and
               list(edges)==[e["id"] for e in p["edges"]] and
               all(bool(e.get("fold"))==(code in FOLDS and e["id"]=="centre") for e in p["edges"]),
               f"{code} işlevi, kenar yönü veya kesim yöntemi farklı.")
    evidence.update(component=pattern["kind"], sourceRevision=REVISIONS[pattern["kind"]])


def _edge(p, key):
    edge, = [e for e in p["edges"] if e["id"]==key]
    return edge["points"]


def _at_y(path, y):
    hits = []
    for (x,a),(v,b) in zip(path,path[1:]):
        if a!=b and min(a,b)<=y<=max(a,b):
            hits.append(x+(y-a)*(v-x)/(b-a))
    _check(hits and max(hits)-min(hits)<1e-5, "NET kesitinde tek nokta bulunamadı.")
    return hits[0]


def _note(piece, src, ref):
    _check(src["id"] in TEXT and ref["text"]==ref["role"]=="ÖN" and ref["type"]=="text" and
           ref["heightMm"]==5 and len(ref["points"])==1,"Ceket ön notu kaynakla farklı.")
    (x,y), = _transfer(piece,src,ref["points"])
    scale = ref["heightMm"]/4
    polylines = [((0,-1.1),(0,-.8)),((2,-1.1),(2,-.8)),((0,0),(2,0),(2,4),(0,4),(0,0)),((3.5,4),(3.5,0),(5.5,4),(5.5,0))]
    return [[(x+a*scale,y+b*scale) for a,b in (start,end)] for line in polylines for start,end in zip(line,line[1:])]


def _zip(src,ref):
    z = src["zip"]
    _check(src["id"] in ("T01","T02") and ref["id"]=="FERMUAR-SOL" and z["copy"]=="giyenin solu" and
           z["edge"]=="side" and z["sewnStationFromWaistMm"]==200 and abs(_station(_edge(src,"side"),z["stopNet"])-200)<=.05,
           "Fermuar sonu belden 200 mm yönlü NET konumuna bağlı değil.")
    x,y = z["stopNet"]
    _check(_same(ref["points"],[(x-8,y),(x-20,y)]),"Sol fermuar çizgisi kaynak noktadan ayrılmış.")


def design(pattern, items, evidence, plot):
    shown = notes = deferred = 0
    for p,src,page in items:
        expected = []
        for ref in src["marks"]:
            if ref.get("text"):
                strokes = _note(p,src,ref)
                _text_inside([_units(path,page) for path in strokes], _units(p["cut"],page),"ÖN")
                expected.extend((ref,path) for path in strokes)
                notes += 1
            else:
                expected.append((ref,_transfer(p,src,ref["points"])))
        _check(len(p["marks"])==len(expected),"İşaret sayısı farklı.")
        for (ref,path),actual in zip(expected,p["marks"]):
            _check(actual["role"]==ref["role"] and _same(actual["path"],path) and actual.get("text")==ref.get("text"),
                   "İç işaretin yolu veya rolü farklı.")
            encoded = _units(actual["path"],page)
            paths = plot(page)
            if ref["role"]=="left-copy-zip-stop":
                _zip(src,ref)
                _check(actual.get("plot") is False and actual.get("copyScope")==ref.get("copyScope")=="wearer-left-only" and
                       encoded not in paths and encoded[::-1] not in paths, "Sol fermuar işareti serim onayından önce basılmış.")
                deferred += 1
            else:
                _check(actual.get("plot",True) is True and actual.get("copyScope") is None and encoded in paths,
                       "Basılacak işaret PLT içinde eksik.")
                shown += 1
    pieces = {p["id"]:p for p in pattern["pieces"]}
    if pattern["kind"]=="ceket":
        _check(notes==sum(p["code"] in TEXT for p,_,_ in items) and notes>0, "Opak kol, dantel kol veya manşette ÖN eksik.")
        crosses = [m["points"] for m in pieces["J01"]["marks"]]
        expected = [v for y in (265,335,405) for v in ([[-3,y],[3,y]],[[0,y-3],[0,y+3]])]
        _check(crosses==expected, "Düğme/ilik için üç ortak merkez farklı.")
        body = _edge(pieces["J01"],"hem")[0][1]-_edge(pieces["J01"],"shoulder")[0][1]
        sleeve = (_edge(pieces["J06"],"wrist")[0][1]-_edge(pieces["J05"],"backCap")[0][1]
                  + _path_length(_edge(pieces["J07"],"start"))/2)
        _check(abs(body-620)<=.01 and abs(sleeve-620)<=.01,"Ceket boyu veya manşetli kol boyu farklı.")
        evidence.update(verticalBodyMm=body,verticalSleeveWithCuffMm=sleeve,sharedClosureCentres=3)
    else:
        _check(deferred==sum(p["code"] in ("T01","T02") for p,_,_ in items) and deferred>0,"Sol fermuar işareti eksik.")
        front,back = pieces["T01"],pieces["T02"]
        lengths = [_path_length(_edge(p,"side"))+35 for p in (front,back)]
        hem = sum(_path_length(_edge(p,"hem")) for p in (front,back))/2
        calf = sum(_at_y(_edge(p,"side"),765)-_at_y(_edge(p,"inseam"),765) for p in (front,back))/2
        _check(all(abs(v-1120)<=.05 for v in lengths) and abs(hem-340)<=.05 and abs(calf-240)<=.05,
               "Yan boy, tek paça veya baldır düz eni farklı.")
        evidence.update(sideLengthsIncludingBandMm=lengths, hemFlatOneLegMm=hem,calfFlatOneLegMm=calf)
    evidence.update(printedStrokes=shown,printedFrontNotes=notes,deferredZipMarks=deferred)
    return "blocked","Kaynak ölçüler ve pafta işaretleri doğrulandı. Fotoğrafta örtülü ayrıntılar ve giyimdeki görünüm açık."


def _waists(pieces):
    closed = []
    for code,press in (("T01","ön orta"),("T02","arka orta")):
        src = pieces[code]
        dart, = src["darts"]
        mark, = [m for m in src["marks"] if m["role"]=="dart"]
        _check(dart["id"]==mark["id"]=="BEL-PENS" and dart["pressTo"]==press and _same(dart["points"],mark["points"]),
               "Dikilecek pensin bacağı veya katlanma yönü farklı.")
        a,tip,b = dart["points"]
        path = _edge(src,"waist")
        i,j = path.index(a),path.index(b)
        _check(i<j and abs(math.dist(a,tip)-math.dist(b,tip))<=.05,"Pens ağız sırası veya bacak boyu farklı.")
        closed.append(_path_length(path[:i+1])+_path_length(path[j:]))
    return closed


def closure(pattern, items, evidence):
    if pattern["kind"]=="ceket":
        return "not_run","Ceket kup dikişleriyle biçimlendirilir. Bu bileşende dikilen pens veya drape tanımı yok."
    pieces = {p["id"]:p for p in pattern["pieces"]}
    widths = _waists(pieces)
    waist = 2*sum(widths)
    band = _path_length(_edge(pieces["T03"],"attachOuter"))-25
    _check(abs(waist-700)<=.05 and abs(waist-band)<=.05,"Kapalı bel ve kemer takma hattı farklı.")
    evidence.update(closedPanelWaistsMm=widths, closedWaistMm=waist,bandWithoutOverlapMm=band)
    return "blocked","Ön ve arka pens alımları sonrası NET bel ve kemer eşleşti. Katlı CUT kanatları açık."


def fabric(pattern, items, evidence):
    construction(pattern,evidence)
    pieces = {p["id"]:p for p in pattern["pieces"]}
    for p,src,page in items:
        _check(p["material"]==src["material"]==page["material"],"Kumaş sayfası uyuşmuyor.")
    if pattern["kind"]=="ceket":
        girths = []
        for y,target in ((255,920),(420,752),(620,1000)):
            def panel(centre,side):
                return (_at_y(_edge(pieces[centre],"princess"),y)+_at_y(_edge(pieces[side],"side"),y)
                        -_at_y(_edge(pieces[side],"princess"),y))
            measured = 2*(panel("J01","J02")+panel("J03","J04"))
            _check(abs(measured-target)<=1,"Ön orta referans çevresi farklı.")
            girths.append(measured)
        hem = 2*sum(_path_length(_edge(pieces[k],"hem")) for k in ("J01","J02","J03","J04"))
        _check(abs(hem-952)<=1, "Gerçek etek yayları farklı.")
        evidence.update(bustMm=girths[0],waistMm=girths[1],hemReferenceMm=girths[2],hemArcsMm=hem)
    else:
        waist = 2*sum(_waists(pieces))
        hip = 2*sum(_at_y(_edge(pieces[k],"side"),170)-_at_y(_edge(pieces[k],"rise"),170) for k in ("T01","T02"))
        _check(abs(waist-700)<=.05 and abs(hip-960)<=.05,"Pantolon çevreleri farklı.")
        evidence.update(waistMm=waist,hipMm=hip)
    evidence.update(physicalFabricTest=False)
    return "blocked","NET çevreleri ve kumaş grupları ölçüldü. Kumaşın gerçek davranışı ve prova bekliyor."


def seams(pattern, items, evidence):
    pcs = {p["id"]:p for p in pattern["pieces"]}
    measured = {}
    def intervals(p,edge,rev,ignored=None):
        path = _edge(p,edge)
        total = _path_length(path)
        stations = []
        for mark in p["notches"]:
            if mark["edge"]==edge and mark["role"]!=ignored:
                at = _station(path,mark["netXY"])
                _check(abs(at-mark["netStationMm"])<=1e-5,"Çıt istasyonu yönlü NET yoluna bağlı değil.")
                stations.append((total-at if rev else at,mark["role"]))
        seq = [0,*[v for v,_ in sorted(stations)],total]
        return [b-a for a,b in zip(seq,seq[1:])], [role for _,role in sorted(stations)]
    if pattern["kind"]=="ceket":
        for body,cap,rev,targets in (("J02","frontCap",False,(0,4)),("J04","backCap",True,(0,0,6))):
            hole,roles = intervals(pcs[body],"armhole",True)
            sleeve,cap_roles = intervals(pcs["J05"],cap,rev,"Kep tepesi / omuz dikişi")
            _check(roles==cap_roles and len(hole)==len(sleeve)==len(targets),"Kol çıt eşlemesi farklı.")
            delta = [s-h for h,s in zip(hole,sleeve)]
            _check(all(abs(v-t)<=.5 for v,t in zip(delta,targets)), "Kol başı yedirme aralıkları farklı.")
            measured[cap] = delta
    else:
        for edge in ("side","inseam"):
            front,roles = intervals(pcs["T01"],edge,edge=="inseam")
            back,other = intervals(pcs["T02"],edge,edge=="inseam")
            _check(roles==other and len(front)==(4 if edge=="side" else 3),"Pantolon karşı çıtları farklı.")
            delta = [a-b for a,b in zip(front,back)]
            _check(all(abs(v)<=.05 for v in delta),"Pantolon çıtlar arası NET dikiş boyları farklı.")
            measured[edge] = delta
    evidence.update(intervalDifferencesMm=measured)
    return "blocked","Seçili dikişler karşı çıtlar arasında NET üzerinde yürütüldü. Tam montaj açık."
