"""Paper evidence for the registered ALD1 r02 dress in its source mm frame."""
from collections import Counter
from cmath import phase
import math

from .marker_quality import (_bind_edges, _check, _same, _transfer, _units)

PHOTO = "08b9af54d835f332fbafd1232eb1edb8d2f5259bb901b67b1519f3869ba6b1a5"
SOURCES = {
    "elbise": "1fc6994a33fd04d7bce5592d3d71131afc3de7c272a42b62cf3937f934e72817",
    "elbise_yapi": "ce1def6313d5d85bd7a9651a1863f149c41843d421bac0fb689c95dd3deb20e2",
    "elbise_pay": "7e152205e5ce43ce5e31a6bdf76aac26a8a08e7a882b8162b420c605254fd560",
}
NAMES = ("Ön beden","Sağ arka beden","Sol arka beden","Ana ön etek","Sol ön etek paneli","Arka etek","Sol bel volanı")
PIECES = {}
for prefix,material in (("P","Ana kumaş"),("L","Astar")):
    for i,name in enumerate(NAMES,1):
        edges = {"Etek ucu":20,"Diğer kenarlar":10} if i in (4,5,6) else {"Tüm çevre":10}
        PIECES[f"{prefix}0{i}"] = (name,"çift" if i==6 else "tam",material,2 if i==6 else 1,edges)
NOTCHES = dict(zip(PIECES,(17,3,8,11,6,3,3,11,3,8,5,6,3,3)))


def identity(job, pattern, photo, record):
    from .reference_photo import _CATALOG
    _check(job["model"] == pattern["kind"] == record["kind"] == photo["decision"]["kind"] == "elbise" and
           job["size"] == pattern["size"] == record["size"] == 36 and job["inputMode"] == "saved" and
           job["physicalFaceVerified"] is False and job["facePlan"]["physicalFaceVerified"] is False and
           job["facePlan"]["printedSide"] == "up" and job["sourceLength"] == "registered" and job["referenceMatch"] == photo["match"] == "exact_sha256" and
           job["photoSha256"] == photo["trace"]["inputSha256"] == photo["photoSha256"] == PHOTO and
           job["catalogSha256"] == photo["catalogSha256"] == _CATALOG and photo["drawingId"] == pattern["studyId"] and
           photo["measurements"]["elbise"]["approvedLengthCm"] == 110 and
           photo["decision"]["inputs"]["lengthMm"] == job["lengthMm"] == 1100 and
           record["options"] == pattern["params"] == dict(lengthMm=1100,slitMm=250,upperMm=80,skirtMm=65,flounceMm=160)
           and all(record["files"][key] == job["sources"][key] for key in ("kalip.json","kalip.dxf")) and
           all(record["sources"]["tools/kalip_atolye/"+module+".py"] == sha for module,sha in SOURCES.items()),
           "Tek omuz modelinin fotoğraf, boy veya kalıp sürümü farklı.")


def construction(pattern, evidence):
    _check(Counter(p["id"] for p in pattern["pieces"]) == Counter(PIECES.keys()) and
           pattern["totals"]["foldPieces"] == [], "14 açık şablon gerekli.")
    for p in pattern["pieces"]:
        name,method,material,qty,edges = PIECES[p["id"]]
        _check((p["name"],p["method"],p["material"],p["quantity"]) == (name,method,material,qty)
               and p["mirror"] is (qty==2) and [x["id"] for x in p["edges"]] == list(edges)
               and all(not x.get("fold") for x in p["edges"]), "Elbise şablonunun kimliği veya kesim yöntemi farklı.")
        _bind_edges(p)
    evidence.update(sourceRevision="ALD1 r02",templates=14)


def faces(items, evidence):
    for p,src,page in items:
        code = src["id"]
        face = "up" if code.startswith("P") else "down"
        label = code
        if code.endswith("06"):
            q = {v["key"]:v["p"] for v in src["controls"]}
            _check(q["HIP"][0]>q["CB_HIP"][0] and q["SH"][0]>q["CB_H"][0], "Arka eteğin kaynak tarafı farklı.")
            right = p["copy"]==1
            label += "-R" if right else "-L"
            _check(p["wearerSide"] == ("right" if right else "left") and
                   p["pairedUpperBack"]==code[0]+("02" if right else "03"), "Arka eteğin sağ/sol veya üst beden eşlemesi farklı.")
        _check(label==p["cutLabel"] and page["face"]==p["face"]==face, "Paftada yüz veya kesim etiketi farklı.")
    evidence.update(patternWrittenFace="up", outerFabricRightFace="up", liningFabricRightFace="down",
                    physicalFaceVerified=False)


def _points(piece):
    controls = piece["controls"]
    points = [q["p"] for q in controls]
    ring = piece["net"][:-1]
    at = ring.index(points[0])
    _check(_same(points,ring[at:]+ring[:at]) and len({q["key"] for q in controls}) == len(controls),
           "Yönlü NET kontrol listesi şablondan ayrılmış.")
    return {q["key"]:complex(*q["p"]) for q in controls}


def _keys(q,start,end):
    keys = list(q)
    i = keys.index(start)
    seq = keys[i:]+keys[:i]
    return seq[:seq.index(end)+1]


def _walk(q,start,end,*mouths):
    keys = _keys(q,start,end)
    skip = {frozenset((m+"_A",m+"_B")) for m in mouths}
    length = 0.
    for a,b in zip(keys,keys[1:]):
        pair = frozenset((a,b))
        if pair in skip:
            skip.remove(pair)
        else:
            length += abs(q[a]-q[b])
    _check(not skip, "Yürütülen dikiş yolunda alım eksik.")
    return length


def _geometry(pattern):
    pieces = {p["id"]:p for p in pattern["pieces"]}
    net = {code:_points(p) for code,p in pieces.items()}
    folds = []
    for code,prefix,plan in (("P01","U",(25,25,30)),("P04","S",(20,20,25))):
        src = pieces[code]["folds"]
        tags = [prefix+str(i) for i in (1,2,3)]
        _check([f["id"] for f in src]==tags,"Elbise drape sırası farklı.")
        q = net[code]
        marks = {m["id"]:m for m in pieces[code]["marks"]}
        for idx,tag in enumerate(tags):
            key = ("RS","RA20","RA46")[idx] if code=="P01" else tag+"_P"
            c,a,b = q[key],q[tag+"_A"],q[tag+"_B"]
            for suffix,mouth in (("A",a),("B",b)):
                leg = marks[tag+"_leg"+suffix]
                _check(leg["role"]=="fold_leg" and [complex(*p) for p in leg["points"]]==[c,mouth],
                       "Drape bacağı NET menteşesi veya ağız noktasından ayrılmış.")
            tail,tip = (complex(*p) for p in marks[tag+"_fold"]["points"])
            left,head,right = (complex(*p) for p in marks[tag+"_arrowhead"]["points"])
            axis = (tip-tail)/(b-a)
            wings = [(v-head)/(tip-tail) for v in (left,right)]
            _check(axis.real>0 and abs(axis.imag)<1e-6 and tip==head and
                   all(v.real<0 for v in wings) and wings[0].imag*wings[1].imag<0,
                   "Drape okunun başı veya kapanış yönü farklı.")
        for i in (2,1,0):
            f,tag = src[i],tags[i]
            pivot = ("RS","RA20","RA46")[i] if code=="P01" else tag+"_P"
            original = ("F"+str(i+1) if code=="P01" else tag)+"_Q"
            a,b = tag+"_A", tag+"_B"
            keys = _keys(q,b,pivot)
            _check(f["movedKeys"]==keys and _keys(q,a,b)==[a,b] and f["originalMouthKey"]==original and
                   f["pivotKey"]==pivot,"Drape kanadı veya menteşesi farklı.")
            c = q[pivot]
            opening = abs(q[a]-q[b])
            turn = (q[a]-c)/(q[b]-c)
            _check(abs(opening-plan[i])<1e-6 and abs(abs(turn)-1)<1e-8 and
                   abs(math.degrees(phase(turn))+f["rotationDeg"])<1e-6 and
                   (phase(turn)>0 if code=="P01" else phase(turn)<0) and q[a].real>c.real,
                   "Drapenin açılımı, dönme merkezi veya yönü farklı.")
            for key in keys:
                q[key] = c + (q[key]-c)*turn
            residual = abs(q[a]-q[b])
            q = {original if k==a else k:v for k,v in q.items() if k!=b}
            ref = {p["key"]:complex(*p["p"]) for p in f["closedControls"]}
            shift = list(q).index(next(iter(ref)))
            _check(list(q)[shift:]+list(q)[:shift]==list(ref),
                   "Kapalı NET kimlikleri farklı.")
            residual = max(residual,max(abs(q[k]-v) for k,v in ref.items()))
            _check(residual<=1e-6,"Ters dönüş sonrası NET sınırı açık.")
            folds.append(dict(id=tag,openingMm=opening,netResidualMm=residual))
        net[code] = q
    return net,folds


def closure(pattern, items, evidence):
    _,folds = _geometry(pattern)
    _check(not any(p["folds"] for p in pattern["pieces"] if p["id"] not in ("P01","P04")),
           "Beklenmeyen drape açılımı.")
    evidence.update(reverseOrder=folds, foldedCutVerified=False)
    return "blocked","Üstte 25/25/30, etekte 20/20/25 mm açılım ters sırada kapandı. Katlı CUT ve dikilmiş pensler açık."


def design(pattern, items, evidence, plot):
    net,_ = _geometry(pattern)
    parts = {p["id"]:p for p in pattern["pieces"]}
    measurements = {}
    for prefix in "PL":
        front,right,left,main,panel,rear,flounce = [net[f"{prefix}0{i}"] for i in range(1,8)]
        shoulder = _walk(front,"HPS","RS")
        _check(abs(shoulder-80)<=.5 and abs(shoulder-_walk(right,"HPS","SH"))<=.5 and "HPS" not in left,
               "Tek sağ omuz yapısı farklı.")
        slit = [_walk(main,"SLIT","LH"),_walk(panel,"INNER_H","SLIT")]
        zip_mm = [_walk(back,"CB_W","CB_TOP")+_walk(rear,"ZIP_END","CB_W") for back in (right,left)]
        arcs = [_walk(flounce,"INNER_0","LEFT_SIDE"), _walk(flounce,"LEFT_SIDE","INNER_96")]
        _check(abs(main["SLIT"].real-110)<1e-6 and abs(main["SLIT"]-panel["SLIT"])<1e-6 and
               all(abs(v-250)<=.5 for v in slit) and all(abs(v-400)<=.5 for v in zip_mm) and
               all(abs(v-t)<=.5 for v,t in zip(arcs,(120,100))), "Yırtmaç, arka fermuar veya sol volan yolu farklı.")
        bp, = [complex(*m["constructionPivotMm"]) for m in parts[prefix+"01"]["construction"] if m["id"]=="G_R"]
        waist = (front["WD_R_A"]+front["WD_R_B"])/2
        hps = abs(front["HPS"]-bp)+abs(bp-waist)+main["RH"].imag-main["RW"].imag
        _check(abs(hps-(1100 if prefix=="P" else 1080))<=.5,"Yüksek omuzdan bitmiş boy farklı.")
        measurements[prefix] = dict(rightShoulderMm=shoulder,frontSlitMm=slit,backZipMm=zip_mm,flounceAttachMm=arcs,hpsMm=hps)
    marks = Counter()
    for p,src,page in items:
        _check(len(src["marks"])==len(p["marks"]), "Elbise iç işaret adedi farklı.")
        for ref,mark in zip(src["marks"],p["marks"]):
            _check(ref["role"]==mark["role"] and mark.get("plot",True) is True and
                   _same(_transfer(p,src,ref["points"]),mark["path"]) and _units(mark["path"],page) in plot(page),
                   "Drape, pens veya teyel işareti aktarılmadı.")
            marks[ref["role"]] += 1
    _check(marks["baste"]==6*sum(p["code"]=="P01" for p,_,_ in items), "Altı astar teyel işareti eksik.")
    evidence.update(netMeasurements=measurements, printedMarks=dict(marks))
    return "blocked","Sağ omuz, sol ön yırtmaç, sol volan, arka fermuar ve bitmiş boy NET üzerinde ölçüldü. Döküm provası açık."


def fabric(pattern, items, evidence):
    net,_ = _geometry(pattern)
    front,main,panel,rear = (net[k] for k in ("P01","P04","P05","P06"))
    pivots = []
    parts = {p["id"]:p for p in pattern["pieces"]}
    for code,k in (("P01","G_R"),("L01","G_L")):
        m, = [v for v in parts[code]["construction"] if v["id"]==k]
        pivots.append(complex(*m["constructionPivotMm"]))
    bust_path = [front["R_BUST"],*pivots,front["L_BUST"]]
    bust = sum(abs(a-b) for a,b in zip(bust_path,bust_path[1:]))+sum(abs(net[k]["BUST"]-net[k]["CB_BUST"]) for k in ("P02","P03"))
    waist = _walk(main,"RW","LW","D_R","D_L")+_walk(panel,"INNER_W","SW")+2*_walk(rear,"CB_W","SW","D")
    hip = abs(main["HIP"]-panel["HIP"])+2*abs(rear["HIP"]-rear["CB_HIP"])
    hem = _walk(main,"LH","RH")+_walk(panel,"SH","INNER_H")+2*_walk(rear,"SH","CB_H")
    _check(all(abs(v-t)<=.5 for v,t in zip((bust,waist,hip,hem),(860,700,940,900))),"Bitmiş NET çevresi farklı.")
    evidence.update(finishedMm=dict(bust=bust,waist=waist,hip=hip,hem=hem),physicalFabricTest=False)
    return "blocked","Numune için NET göğüs/bel/basen 860/700/940 mm. Kumaşın esneme ve geri toplama testi bekliyor."


def _distance_to_net(point, ring):
    z = complex(*point)
    closest = math.inf
    for start,end in zip(ring,ring[1:]):
        origin = complex(*start)
        delta = complex(*end)-origin
        if delta:
            t = max(0,min(1,((z-origin)/delta).real))
            closest = min(closest,abs(z-origin-t*delta))
    return closest


def seams(pattern, items, evidence):
    for src in pattern["pieces"]:
        ring = src["cut"][:-1]
        notches = src["notches"]
        _check(len({n["id"] for n in notches})==len(notches)==NOTCHES[src["id"]], "V çıt kimliği veya adedi farklı.")
        vertices = {tuple(p):i for i,p in enumerate(ring)}
        for n in notches:
            a,b = n["mouthMm"]
            tip = n["tipMm"]
            _check(tuple(tip) in vertices, "V çıtın ucu CUT üzerinde bulunamadı.")
            i = vertices[tuple(tip)]
            flank = [ring[i-1],ring[(i+1)%len(ring)]]
            mid = [(x+y)/2 for x,y in zip(a,b)]
            _check((_same(flank,[a,b]) or _same(flank,[b,a])) and abs(math.dist(tip,mid)-4)<1e-6,
                   "V çıt CUT geometrisi farklı.")
            _check(_distance_to_net(tip,src["net"])<_distance_to_net(mid,src["net"]), "V çıt ucu NET yönüne bakmıyor.")
    for p,src,_ in items:
        _check(_same(p["cut"],_transfer(p,src,src["cut"])), "Çıtlı CUT aktarımı farklı.")
    evidence.update(templateV=sum(NOTCHES.values()), placedV=sum(NOTCHES[p["code"]] for p,_,_ in items))
    return "blocked","90 şablon V çıtı CUT üzerinde ölçüldü. Kapalı montajda karşı çıt istasyonları açık."
