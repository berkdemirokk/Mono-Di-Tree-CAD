"""Directed, source-mm audit of etek.py's two quarter sectors and straight band."""
from bisect import bisect_right
from itertools import accumulate
import math

from .marker_quality import _check, _path_length, _same
from .photo_source import _verify_decision


def check_photo(pattern, photo, record, job, measured):
    """Reconcile the selected angle with the photo and the measured NET."""
    trace, decision = photo["trace"], photo["decision"]
    request = record["request"]
    _check(trace["sector"] is True and trace["kind"] == trace["modelClass"]["code"] == "etek"
           and trace["inputSha256"] == job["photoSha256"] == record["photoSha256"]
           and decision["kind"] == record["kind"] == pattern["kind"] == job["model"] == request["model"] == "etek"
           and job["size"] == decision["size"] == pattern["size"] == record["size"] == request["size"]
           and request["inputs"] == decision["inputs"] and decision["row"] == pattern["body"]
           and decision["inputs"]["lengthMm"] == job["lengthMm"] == pattern["params"]["lengthMm"]
           and decision["bodyFromImage"] is False and decision["fitApproved"] is False
           and all(v[k] is False for v in (pattern, photo, record)
                   for k in ("productionApproved", "nativeVerified", "physicalFit"))
           and record["options"] == pattern["params"] and record["totals"] == pattern["totals"]
           and record["drawingId"] == photo["drawingId"] == pattern["studyId"]
           and all(record["files"][key] == job["sources"][key]
                   for key in ("kalip.json", "kalip.dxf", "fotograf.json")),
           "Kloş fotoğrafı, açılımı veya kalıp kaydı farklı.")
    _verify_decision(trace, decision, pattern, record)
    # duzfoto/fotokalip.py:prove uses half-circumferences. Limits apply to
    # sampled NET geometry only, never to a worn skirt or the photographed angle.
    validation = photo["validation"]
    half = (pattern["body"]["waistCm"] * 10 + 20) / 2
    angle = decision["adopted"]
    targets = dict(arcDeg=angle, bandMm=35, waistFlatMm=half, bandClosedFlatMm=half,
                   hemArcFlatMm=half + math.radians(angle) * (job["lengthMm"]-35) / 2,
                   sideSeamWithBandMm=job["lengthMm"])
    for key, target in targets.items():
        limit = .004 if key.endswith("FlatMm") else .00001
        error = abs(measured[key] - target)
        _check(error <= limit and validation["numericLimits"][key] == limit
               and abs(validation["target"][key] - target) <= 1e-6
               and abs(validation["measured"][key] - measured[key]) <= 1e-6
               and abs(validation["residual"][key] - error) <= 1e-6,
               f"Kloş etek NET ölçümü ve fotoğraf kaydı farklı ({key}).")


def _walk(vertices):
    """Measure and interpolate a directed polyline in the original coordinate frame."""
    stops = list(accumulate((abs(b-a) for a,b in zip(vertices, vertices[1:])), initial=0.))

    def at(s):
        _check(0 <= s <= stops[-1], "Çıt, kenar uzunluğunun dışında.")
        i = min(bisect_right(stops, s)-1, len(stops)-2)
        return vertices[i] + (vertices[i+1]-vertices[i]) * ((s-stops[i])/(stops[i+1]-stops[i]))

    return stops, at


def _cut(piece, stations):
    """Check pay.py's signed offsets, local mitres and V mouths on the actual CUT.

    Only for these counterclockwise sectors and rectangular band. The original
    cutStationMm is measured *before* cutting V notches. A V straddling two
    chords of a waist arc need not have its midpoint exactly on the arc.
    """
    code = piece["id"]
    lines = []
    paths = {}
    for edge in piece["edges"]:
        pts = [complex(*p) for p in edge["points"]]
        paths[edge["id"]] = _walk(pts)
        for a,b in zip(pts, pts[1:]):
            axis = (b-a)/abs(b-a)
            lines.append((a - 1j * axis * edge["sa"], axis))
    vertices = []
    for i, (q,v) in enumerate(lines):
        p,u = lines[i-1]
        vertices.append(p + u * ((q-p)/v).imag / (u/v).imag)
    stops, at = _walk(vertices + vertices[:1])
    located = []
    mouths = []
    _check(len(piece["notches"]) == len(stations), f"{code} çıt sayısı uyuşmuyor.")
    for i, (n, (edge, role, fraction)) in enumerate(zip(piece["notches"], stations), 1):
        lengths, net = paths[edge]
        pos = lengths[-1] * fraction
        center_at = n["cutStationMm"]
        center = at(center_at)
        tangent = net(pos+.10) - net(pos-.10)
        normal = -1j*tangent/abs(tangent)
        distance = (center-net(pos))/normal
        tip = center - 3.2*normal
        _check(n["edge"] == edge and n["role"] == role and n["id"] == f"{code}-N{i}"
               and abs(n["s"]-fraction) <= 1e-9 and abs(pos-n["netStationMm"]) <= 1e-6
               and abs(complex(*n["netXY"])-net(pos)) <= 1e-6
               and distance.real > 3.2 and abs(distance.imag) <= 1e-6
               and abs(complex(*n["center"])-center) <= 1e-6 and abs(complex(*n["tip"])-tip) <= 1e-6,
               f"{code} {role} çıtının NET istasyonu veya kesim yönü yanlış.")
        mouths.append(center_at)
        located.extend([(center_at-1.25, at(center_at-1.25)), (center_at, tip),
                        (center_at+1.25, at(center_at+1.25))])
    located.extend((s,v) for s,v in zip(stops, vertices) if min(abs(s-m) for m in mouths) > 1.25+1e-7)
    ring = [pt for _,pt in sorted(located, key=lambda item:item[0])]
    _check(len(piece["cut"]) == len(ring)+1 and
           all(abs(complex(*q)-p) <= 1e-6 for q,p in zip(piece["cut"], ring+ring[:1])),
           f"{code} kesim yolu, yönlü pay veya çıt ağzı NET ile eşleşmiyor.")


def measure(pattern, pieces):
    """Read real edge lengths after binding each edge to its own NET in marker_quality."""
    options = pattern["params"]
    angle, length = options["arcDeg"], options["lengthMm"]
    body = pattern["body"]
    _check(pattern["units"] == "mm" and body["eur"] == pattern["size"] and 120 <= angle <= 360
           and 560 <= length <= 850 and options["waistEaseMm"] == 20
           and options["bandMm"] == 35 and options["hipDepthMm"] == 200
           and pattern["totals"]["foldPieces"] == ["E01"] and pattern["totals"]["notches"] == 12
           and all(not p.get("darts") for p in pieces.values()), "Kloş etek kuruluşu farklı.")
    waist = body["waistCm"]*10 + 20
    height = length - 35
    theta = math.radians(angle)/4
    radius = waist/(4*theta)

    def arc(r, edge):
        # etek.py bounds the total chord loss on all four sectors to .005 mm.
        count = max(32, math.ceil(theta*math.sqrt(4*theta*r/(24*.005))))
        _check(count + 1 == len(pieces["E01"]["edges"][edge]["points"]),
               "Kloş etek yay örneklemesi kuruluşla uyuşmuyor.")
        return [(r*math.sin(theta*i/count), r*math.cos(theta*i/count)-radius) for i in range(count+1)]

    inner, outer = arc(radius, 0), arc(radius+height, 2)
    panel = [inner, [inner[-1],outer[-1]], outer[::-1], [outer[0],inner[0]]]
    waists, hems, sides = [], [], []
    for code in ("E01","E02"):
        piece = pieces[code]
        paths = [edge["points"] for edge in piece["edges"]]
        x = .18*waist/4
        _check(all(_same(path, expected) for path,expected in zip(paths,panel))
               and _same(piece["grain"], [(x,90),(x,height-80)]) and not piece["marks"],
               f"{code} NET bel yayı, yan, etek ucu veya iplik doğrultusu farklı.")
        stations = [("side","Basen",200/height), ("waist","Kemer eşleme",.5)]
        if code == "E02":
            stations.append(("centre","Fermuar bitişi",1-200/height))
        _cut(piece, stations)
        waists.append(_path_length(paths[0]))
        sides.append(_path_length(paths[1]))
        hems.append(_path_length(paths[2]))
    band = pieces["E03"]
    _check(_same(band["net"], [(0,0),(waist,0),(waist,70),(0,70),(0,0)])
           and _same(band["grain"], [(50,19.25),(waist-50,19.25)])
           and len(band["marks"]) == 1 and band["marks"][0]["role"] == "fold"
           and band["marks"][0].get("plot", True) is True and band["marks"][0].get("copyScope") is None
           and _same(band["marks"][0]["points"], [(0,35),(waist,35)]),
           "E03 kemer yönü, uçları veya iç kat izi farklı.")
    _cut(band, [("attach","Etek eşleme",i/8) for i in range(1,8)])
    attach, end, inside, _ = [_path_length(e["points"]) for e in band["edges"]]
    side = pieces["E01"]["edges"][1]["points"]
    arc_deg = 4*math.degrees(math.atan2(side[1][0]-side[0][0], side[1][1]-side[0][1]))
    _check(abs(sides[0]-sides[1]) <= 1e-6 and abs(attach-inside) <= .01
           and abs(2*sum(waists)-attach) <= .01 and abs(sides[0]+end/2-length) <= .01
           and abs(2*sum(hems)-4*theta*(radius+height)) <= .01,
           "Kloş etek bel, kemer, yan veya etek ucu boyu uyuşmuyor.")
    return dict(arcDeg=arc_deg, waistFlatMm=sum(waists), hemArcFlatMm=sum(hems),
                bandMm=end/2, bandClosedFlatMm=attach/2, sideSeamWithBandMm=sides[0]+end/2,
                sideLengthsMm=sides, bandStationsMm=[m["netStationMm"] for m in band["notches"]],
                zipBelowWaistMm=height-pieces["E02"]["notches"][2]["netStationMm"],
                templateNotches=sum(len(p["notches"]) for p in pieces.values()), physicalFitVerified=False)
