"""Directed NET-to-CUT checks for the workshop's D, M and E recipes, in mm."""
from collections import Counter
import math

from .circle_skirt import CUT_EPS, _walk
from .marker_quality import _check, _FLAT, _same, _transfer
from .seam_v_notches import EDGES, _forward_subdivision
from .sheet import fold_cut_span
from .waistband_fold import EPS, STATIONS, _cross, _point, _path_residual


def _check_marks(piece, paths):
    code = piece["id"]
    roles = {}
    if code in STATIONS:
        band = code == "D03"
        outer, inner = ("dış", "iç") if band else ("attachOuter", "attachInner")
        order = {outer:STATIONS[code], inner:STATIONS[code][::-1]}
        if band:
            roles = dict.fromkeys(STATIONS[code],"Kemer ve etek")
    elif code in ("M01", "M02"):
        order = EDGES["olcupantolon"]
    else:
        darts = ("F1A","F1B") if code == "D01" else ("B1A","B1B","B2A","B2B")
        order = {"yan":("BASEN",), "bel":darts}
        roles = {"BASEN":"Basen", **dict.fromkeys(darts,"Pens ağzı")}
        if code == "D02":
            order["orta"] = ("YIRTMAC","FERMUAR")
            roles.update(YIRTMAC="Yırtmaç başlangıcı", FERMUAR="Fermuar sonu")
    marks = piece["notches"]
    _check(all(m["edge"] in paths and m["role"]==roles.get(m["id"],m["id"]) and
               type(m["s"]) in (float,int) and math.isfinite(m["s"]) and 0<m["s"]<1 for m in marks),
           f"{code} V istasyonu, yönlü kenarı veya işlevi farklı.")
    for edge in paths:
        names = tuple(m["id"] for m in sorted(marks,key=lambda n:n["s"]) if m["edge"]==edge)
        _check(names==order.get(edge,()), f"{code} / {edge} yönlü V sırası farklı.")


def _offset(paths, edges, sign):
    lines = []
    for path, edge in zip(paths, edges):
        # A harmless subdivision close to a curved junction must not introduce
        # a reversed offset chord. Work on the maximal original straight spans.
        simple = [path[0]]
        for p, b in zip(path[1:], path[2:]):
            if not _forward_subdivision(simple[-1], p, b):
                simple.append(p)
        simple.append(path[-1])
        for a,b in zip(simple, simple[1:]):
            axis = (b-a)/abs(b-a)
            lines.append((a, axis, edge["sa"]))
    ring = []
    for i, (p,v,w) in enumerate(lines):
        _,u,h = lines[i-1]
        old, new = -1j*sign*u*h, -1j*sign*v*w
        det = _cross(u,v)
        if abs(det) < 1e-7 and (u.conjugate()*v).real > 0 and h == w:
            join = -1j*sign*w*(u+v)/(1+(u.conjugate()*v).real)
        elif abs(det) < 1e-7:
            ring.append(p+old)
            if abs(old-new) > 1e-7:
                ring.append(p+new)
            continue
        else:
            join = old + u*_cross(new-old,v)/det
        if abs(join) <= 5*max(1,w,h):
            ring.append(p+join)
        else:
            ring.extend((p+old, p+new))
    return ring


def _turn_hem(ring, hem, width, sign, net):
    """Cut the two side paths at fold depth zero and at minus one allowance.
    Mirror those side paths into the return, then join their free endpoints.
    """
    origin = hem[0]
    axis = (hem[-1]-origin)/abs(hem[-1]-origin)
    normal = -sign*1j*axis
    def depth(p):
        return ((p-origin)/normal).real
    _check(all(abs(depth(p)) <= EPS for p in hem), "Pantolon paça katı düz değil.")
    _check(max(map(depth,net)) <= .04, "Paça çizgisi NET çevresinin dış desteği değil.")
    # Preserve the order around the polygon. A single supporting hem yields
    # two crossings at each level and one uninterrupted garment body.
    split = []
    for a,b in zip(ring, ring[1:]+ring[:1]):
        da,db = depth(a), depth(b)
        split.append((a, da))
        inner = []
        for level in (0., -width):
            if min(da,db) < level < max(da,db):
                t = (level-da)/(db-da)
                q = a+t*(b-a)
                if q != a and q != b:
                    inner.append((t,q,level))
        split.extend((q,level) for _,q,level in sorted(inner))
    start, = [i for i,(_,d) in enumerate(split) if d <= 0 and split[i-1][1] > 0]
    body = []
    for p,d in split[start:]+split[:start]:
        if d > 0:
            break
        body.append((p,d))
    hits = [i for i,(_,d) in enumerate(body) if d == -width]
    _check(len(hits)==2 and abs(body[0][1])+abs(body[-1][1]) <= EPS,
           "Paça dönüşünde iki pay kanadı belirlenemedi.")
    first, last = hits
    _check(all(d < -width for _,d in body[first+1:last]), "Paça dönüşü tek bir yerel şerit değil.")
    reflect = lambda p,d: p-2*d*normal
    return ([p for p,_ in body] + [reflect(p,d) for p,d in reversed(body[last:-1])] +
            [reflect(p,d) for p,d in reversed(body[1:first+1])])


def _notched(piece, paths, ring, sign, folded, *, fractions=None, eps=EPS):
    lengths, at = _walk(ring+ring[:1])
    perimeter = lengths[-1]
    positions, forced, events = [], [], []
    # Sector stations are independently derived from the side length and band
    # divisions by circle_skirt. D and M use their own directed V definitions.
    if fractions is None:
        _check_marks(piece, paths)
        fractions = [m["s"] for m in piece["notches"]]
    phase = None
    for m, fraction in zip(piece["notches"], fractions, strict=True):
        edge = m["edge"]
        width, path = paths[edge]
        stops, along = _walk(path)
        station = fraction*stops[-1]
        foot = along(station)
        tangent = along(min(station+.10,stops[-1]))-along(max(station-.10,0.))
        normal = -sign*1j*tangent/abs(tangent)
        # For a complete polygon a ray can also exit the opposite leg of a
        # concavity. The source uses the first outward intersection.
        pos = _first_hit(foot, normal, ring, lengths, width)
        center = at(pos)
        distance = (center-foot)/normal
        peak = center-3.2*normal
        supplied = m["cutStationMm"]
        _check(all(type(m[k]) in (int,float) and math.isfinite(m[k]) for k in ("netStationMm","cutStationMm"))
               and 0 <= supplied < perimeter and abs(station-m["netStationMm"]) <= eps and
               distance.real > 3.2 and abs(distance.imag) <= eps and
               abs(foot-_point(m["netXY"])) <= eps and abs(center-_point(m["center"])) <= eps and
               abs(peak-_point(m["tip"])) <= eps, "V ayağı, pay merkezi veya iç ucu farklı.")
        # GEOS can rotate the pre-notch ring during a turnback. Its arbitrary
        # origin must be one actual offset vertex and common to every V.
        if phase is None:
            phase = ((pos-supplied) % perimeter) if folded else 0.
            _check(min(abs(at(phase)-p) for p in ring) <= eps, "V istasyonlarının paça dönüş başlangıcı geçersiz.")
        delta = (pos-phase-supplied+perimeter/2)%perimeter-perimeter/2
        _check(abs(delta) <= eps, "Yönlü CUT çıt istasyonu farklı.")
        _check(all(abs((pos-p+perimeter/2)%perimeter-perimeter/2) >= 3 for p in positions),
               "İki V ağzı üst üste biniyor.")
        positions.append(pos)
        for shift in (-1.25, 0., 1.25):
            loc = (pos+shift)%perimeter
            point = at(loc) if shift else peak
            events.append((loc,point))
            forced.append(point)
    for s,p in zip(lengths,ring):
        if all(abs((s-pos+perimeter/2)%perimeter-perimeter/2) > 1.25+1e-7 for pos in positions):
            events.append((s,p))
    return [p for _,p in sorted(events,key=lambda event:event[0])], forced


def _first_hit(foot, normal, ring, stations, width):
    hits = []
    for i, a in enumerate(ring):
        b = ring[(i+1)%len(ring)]
        leg = b-a
        det = _cross(normal,leg)
        if abs(det) <= 1e-12*abs(leg):
            continue
        t = _cross(a-foot,normal)/det
        dist = _cross(a-foot,leg)/det
        if -1e-12 <= t <= 1+1e-12 and 0 < dist <= max(35,3*width):
            hits.append((dist, stations[i]+max(0,min(1,t))*abs(leg)))
    _check(hits, "NET normalinde dış pay kesişimi bulunamadı.")
    return min(hits)[1]


def _simple_ring(points, name):
    _check(len(points)>=4 and points[0]==points[-1] and len(set(points[:-1]))==len(points)-1,
           name+" açık, kopuk veya yinelenen köşeli.")
    # Reject retraced segments and crossings even if their dimensions fall
    # below the serialization residual threshold. Test overlapping boxes only.
    spans = []
    for i,(a,b) in enumerate(zip(points,points[1:])):
        previous = points[i-1 if i else -2]
        bend = (b-a)/(a-previous)
        _check(bend.imag != 0 or bend.real > 0, name+" aynı kenarı geri yürüyor.")
        spans.append((min(a.real,b.real),max(a.real,b.real),i,a,b))
    spans.sort(key=lambda span:span[0])
    for k,(_,right,i,a,b) in enumerate(spans):
        for next_index in range(k+1,len(spans)):
            left,_,j,c,d = spans[next_index]
            if left > right:
                break
            if abs(i-j) in (1,len(points)-2):
                continue
            if max(min(a.imag,b.imag),min(c.imag,d.imag)) > min(max(a.imag,b.imag),max(c.imag,d.imag)):
                continue
            apart = (_cross(b-a,c-a)*_cross(b-a,d-a) > 0 or _cross(d-c,a-c)*_cross(d-c,b-c) > 0)
            _check(apart, name+" kendi üzerine kesişiyor.")


def _piece(piece, row):
    code = piece["id"]
    paths = [[_point(p) for p in edge["points"]] for edge in piece["edges"]]
    net = [_point(p) for p in piece["net"]]
    _simple_ring(net, code+" NET")
    area = sum(_cross(a-paths[0][0],b-paths[0][0]) for path in paths for a,b in zip(path,path[1:]))
    _check(math.isfinite(area) and area != 0, f"{code} NET yönü belirsiz.")
    sign = 1 if area > 0 else -1
    ring = _offset(paths,piece["edges"],sign)
    folded = code in ("M01","M02")
    edge_paths = {}
    for path, edge in zip(paths,piece["edges"]):
        is_hem_fold = folded and edge["id"] == "hem"
        _check(edge.get("turnback",False) is is_hem_fold, f"{code} paça dönüş talimatı farklı.")
        if is_hem_fold:
            ring = _turn_hem(ring,path,edge["sa"],sign,net)
        edge_paths[edge["id"]] = edge["sa"], path
    outline, forced = _notched(piece,edge_paths,ring,sign,folded)
    _compare_cut(piece, row, outline, forced)


def _compare_cut(piece, row, outline, forced, *, eps=EPS, fixed_origin=False):
    """Walk both closed contours and check all required corner indices."""
    code = piece["id"]
    cut = [_point(p) for p in piece["cut"]]
    _simple_ring(cut, code+" CUT")
    if fixed_origin:
        # Preserve the sector's first corner and every sampled arc vertex.
        # Additional collinear samples are harmless, not replacements.
        _check(abs(cut[0]-outline[0]) <= eps, f"{code} CUT başlangıç köşesi farklı.")
        index = 0
        for p in cut[:-1]:
            if index < len(outline) and abs(p-outline[index]) <= eps:
                index += 1
        _check(index == len(outline), f"{code} CUT köşesi, yay örneklemesi veya yönü farklı.")
        actual = cut
    else:
        # D/M turnbacks may change the start vertex. Align using a required V tip.
        start = outline.index(forced[1])
        outline = outline[start:]+outline[:start]
        anchor = min(range(len(cut)-1),key=lambda i:abs(cut[i]-outline[0]))
        actual = cut[anchor:-1]+cut[:anchor+1]
    error = _path_residual(outline+outline[:1],actual)
    row.update(netSegments=len(piece["net"])-1,cutSegments=len(cut)-1,notches=len(piece["notches"]),maxResidualMm=error)
    _check(error <= eps, f"{code} bütün CUT çevresinde {error:g} mm sapma.")
    # pay.py marks all turns of 12 degrees or more plus each real V vertex.
    corners = piece["corners"]
    _check(isinstance(corners,list) and all(type(i) is int and 0 <= i < len(cut)-1 for i in corners)
           and len(set(corners))==len(corners),
           f"{code} köşe indeksleri geçersiz.")
    def turns(vertices):
        for i,p in enumerate(vertices):
            bend = (vertices[(i+1)%len(vertices)]-p)/(p-vertices[i-1])
            if math.degrees(math.atan2(abs(bend.imag),bend.real)) >= 12:
                yield i
    design_corners = set(forced) | {outline[i] for i in turns(outline)}
    actual_corners = set(turns(cut[:-1]))
    matched = {min(actual_corners,key=lambda i:abs(cut[i]-p)) for p in design_corners} if actual_corners else set()
    _check(set(corners)==actual_corners==matched and len(corners)==len(design_corners) and
           all(min(abs(cut[i]-p) for i in corners)<=eps for p in design_corners),
           f"{code} zorunlu köşeler veya V çıtı indeksleri farklı.")
    row["corners"] = len(corners)


def measure(job, pattern, items, evidence, *, sector_rows=None):
    model = job["model"]
    _check((sector_rows is not None) == (model == "etek"), "Kloş kesim kanıtı yanlış modele bağlı.")
    expected = _FLAT[model]
    _check(model == pattern["kind"] and all(type(v) is int for v in (job["size"],pattern["size"],pattern["body"]["eur"])) and
           job["size"] == pattern["size"] == pattern["body"]["eur"], "Model veya beden kimliği farklı.")
    _check(type(job["sets"]) is int and job["sets"] > 0 and type(job["quantity"]) is int and
           job["templates"] == pattern["totals"]["templates"] == len(expected), "Set veya şablon adedi farklı.")
    counts = {code: 2 if method=="çift" else 1 for code,(_,method,_,_) in expected.items()}
    _check(len(items)==job["quantity"]==job["sets"]*sum(counts.values()) and
           pattern["totals"]["units"]==sum(counts.values()), "Kesim seti adedi veya yerleşim kapsamı farklı.")
    wanted = Counter()
    for code,count in counts.items():
        wanted.update((code,s,c) for s in range(1,job["sets"]+1) for c in range(1,count+1))
    _check(all(type(p[k]) is int for p,_,_ in items for k in ("set","copy","notches")) and
           Counter((p["code"],p["set"],p["copy"]) for p,_,_ in items)==wanted, "Eksik veya yinelenen kesim kopyası.")
    for p,src,page in items:
        name,method,material,widths = expected[src["id"]]
        mirrored = method=="çift"
        edges = src["edges"]
        fold_edge = {"D01":"orta", "E01":"centre"}.get(src["id"])
        fold = next((fold_cut_span(src,edge) for edge in edges if edge["id"]==fold_edge),[])
        _check(p["name"]==src["name"]==name and p["method"]==src["method"]==method and
               p["material"]==src["material"]==page["material"]==material and
               type(src["quantity"]) is int and src["quantity"]==(2 if mirrored else 1) and
               src["mirror"] is mirrored and p["mirror"] is (mirrored and p["copy"]==2) and
               list(widths)==[edge["id"] for edge in edges] and
               all(edge.get("fold",False) is (edge["id"]==fold_edge) for edge in edges) and
               _same(p["fold"],_transfer(p,src,fold)) and p["notches"]==len(src["notches"]),
               f"{src['id']} için yerleşim yüzü, katı veya kesim yöntemi farklı.")
        if sector_rows is not None:
            _check(page["fold"] is bool(fold) and (not fold or
                   (len(page["pieces"]) == 1 and all(abs(x-12) <= CUT_EPS for x,y in p["fold"]))),
                   f"{src['id']} kloş katı paftanın sol kenarında değil.")
            _check(len(p["marks"]) == len(src["marks"]) and
                   all(m["role"] == s["role"] and m.get("plot",True) is True and m.get("copyScope") is None
                       and _same(m["path"],_transfer(p,src,s["points"])) for m,s in zip(p["marks"],src["marks"])),
                   f"{src['id']} kloş parçasının kat izi farklı.")
    rows = sector_rows if sector_rows is not None else []
    evidence["finalCut"] = dict(sourceSha256=job["sources"]["kalip.json"],model=model,size=job["size"],
                                arithmeticEpsilonMm=CUT_EPS if sector_rows is not None else EPS,
                                physicalFitVerified=False,productionApproved=False,pieces=rows)
    if sector_rows is not None:
        _check(Counter(row["piece"] for row in rows)==Counter(expected.keys()), "Kloş CUT kanıtında parça eksik.")
        return
    for piece in pattern["pieces"]:
        row = dict(piece=piece["id"])
        rows.append(row)
        _piece(piece,row)
