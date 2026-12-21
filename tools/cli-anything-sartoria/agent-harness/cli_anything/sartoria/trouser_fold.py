"""Closed NET measurements for the shaped waist darts on the M01 and M02 panels."""
import cmath
from math import fsum, isfinite

from .skirt_fold import point, reflect, require, segment_distance, unique_index, unit


def wing_distance(points, apex, foot, waist):
    segments = [(start, end) for start, end in zip(waist, waist[1:]) if start != end]
    require(bool(segments), "Pens yanında ölçülebilir bel kenarı bulunamadı.")
    folded = [reflect(apex, foot, vertex) for vertex in points]
    return max(min(segment_distance(vertex, start, end) for start, end in segments) for vertex in folded)


def _cross(a, b):
    return (a.conjugate()*b).imag


def _ray_station(path, stations, apex, foot):
    """First outline hit beyond this NET point; distances along the digitized CUT."""
    ray = unit(foot-apex)
    hits = []
    for index, (a, b) in enumerate(zip(path, path[1:])):
        edge = b-a
        denominator = _cross(ray, edge)
        if abs(denominator) < 1e-11:
            continue
        distance = _cross(a-apex, edge)/denominator
        t = _cross(a-apex, ray)/denominator
        if distance > abs(foot-apex) and -1e-9 <= t <= 1+1e-9:
            t = min(1, max(0, t))
            hits.append((distance, stations[index]+t*abs(edge), a+t*edge))
    require(bool(hits), "Pens uzantısı kesim payına ulaşmıyor.")
    _, station, hit = min(hits, key=lambda row: row[0])
    return station, hit


def _cut_observation(piece, apex, a, cap, b, rotation):
    ring = [point(q) for q in piece["cut"]]
    require(ring[0] == ring[-1], "Pantolon kesim hattı açık.")
    stations = [0.]
    for first, last in zip(ring, ring[1:]):
        stations.append(stations[-1]+abs(last-first))
    # Rotate the closed ring to put the measured sector away from the serialization seam.
    # The trouser crotch/hem lies outside the waist sector on both panels.
    seam = max(range(len(ring)-1), key=lambda i: ring[i].imag)
    origin = stations[seam]
    total = stations[-1]
    require(total > 0, "Kesim hattının uzunluğu sıfır.")
    cuts = [_ray_station(ring, stations, apex, q) for q in (a, cap, b)]
    (s1,A),(s2,C),(s3,B) = [((s-origin)%total,q) for s,q in cuts]
    require(s1 < s2 < s3, "Kesim hattında pens kanatları yerel sırada bulunamadı.")
    return dict(mouthResidualMm=abs(A-apex-rotation*(B-apex)),
                crownResidualMm=abs(reflect(apex,A,C) - (apex+rotation*(C-apex))),
                centreWingLengthMm=s2-s1, sideWingLengthMm=s3-s2,
                centreMouth=[A.real,A.imag], cap=[C.real,C.imag], sideMouth=[B.real,B.imag],
                acceptanceToleranceMm=None)


def measure_panel(piece):
    code = piece["id"]
    darts = piece.get("darts", [])
    marks = [m for m in piece["marks"] if m.get("role") == "dart"]
    require(len(darts) == len(marks) == 1, f"{code} üzerinde bir dikilecek bel pensi gerekli.")
    dart, mark = darts[0], marks[0]
    require(dart["id"] == mark["id"] == "BEL-PENS" and mark["points"] == dart["points"]
            and mark.get("plot", True) is True and mark.get("copyScope") is None,
            f"{code} bel pensi her kesim kopyasına aktarılmalıdır.")
    require(dart["pressTo"] == {"M01":"ön orta", "M02":"arka orta"}[code],
            f"{code} pens yatış yönü farklı.")
    edges = [e for e in piece["edges"] if e["id"] == "waist"]
    require(len(edges) == 1, f"{code} bel kenarı eksik veya yinelenmiş.")
    waist = [point(v) for v in edges[0]["points"]]
    a, apex, b = map(point, dart["points"])
    i, j = unique_index(waist, a), unique_index(waist, b)
    require(0 < i < j < len(waist)-1, "Pantolon pens ayakları bel hattında sırasız.")
    roof = waist[i:j+1]
    cap = point(dart["cap"])
    cap_indices = [n for n,p in enumerate(roof) if abs(cap-p) < 0.001]
    require(len(cap_indices) == 1 and 0 < cap_indices[0] < len(roof)-1,
            "Gerçek bel noktalarında tekil pens tepesi bulunamadı.")
    n = cap_indices[0]
    rotation = unit(a-apex) / unit(b-apex)
    leg = abs(a-apex-rotation*(b-apex))
    tangent = 10 * abs(cmath.phase(rotation * unit(waist[j+1]-b) / unit(a-waist[i-1])))
    left = wing_distance(roof[:n+1], apex, a, waist[:i+1])
    right = wing_distance(roof[n:], apex, b, waist[j:])
    # agprova.panel verifies both NET wings and the closed tangent over 10 mm.
    require(max(leg, tangent, left, right) < 0.001, f"{code} kapalı NET pens kapağı veya bel teğeti farklı.")
    return dict(piece=code, id=dart["id"], netCentreResidualMm=left, netSideResidualMm=right,
                legResidualMm=leg, tangentAt10Mm=tangent, netToleranceMm=0.001,
                centreSamples=n+1, sideSamples=len(roof)-n,
                cutObservation=_cut_observation(piece, apex, a, roof[n], b, rotation))


def measure_grade(piece, finished_waist, finished_hip, cad):
    """Both feet lie on the directed NET waist. These panels have no dart-mouth V notches."""
    measure_panel(piece)  # mark identity, press direction, ordered feet and closed NET wings
    code = piece["id"]
    back = code == "M02"
    dart, = piece["darts"]
    mark, = [m for m in piece["marks"] if m.get("id") == dart["id"]]
    require(mark["type"] == "line", f"{code} pensi çizgi olarak aktarılmalı.")
    expected_notches = {"side": {"YAN-BASEN", "YAN-UYLUK", "YAN-DIZ"},
                        "inseam": {"IC-UYLUK", "IC-DIZ"}}
    require(len(piece["notches"]) == 5 and
            all({n["id"] for n in piece["notches"] if n["edge"] == edge} == labels
                for edge, labels in expected_notches.items()), f"{code} pantolon çıtları farklı.")
    path = [point(p) for p in piece["net"][:len(piece["edges"][0]["points"])]]
    first, apex, last = map(point, dart["points"])
    i, j = unique_index(path, first), unique_index(path, last)
    require(1 < i < j < len(path)-1, f"{code} yönlü bel üzerinde pens ayakları eksik.")
    a, b = path[i], path[j]
    stations = [fsum(abs(path[n+1]-path[n]) for n in range(k)) for k in (i, j)]
    mouth = abs(b-a)
    length = abs(apex-(a+b)/2)

    # olcupantolon.upper sets the nominal intake and depth. Recover the solved
    # half-intake h from the start of the straight 18 mm wing in the waist frame.
    # pantolon.contoured_waist samples its quadratic at t=1/2: both the actual
    # half-mouth and depth grow by the factor 1 + 9*h/(depth²+h²).
    target = finished_waist/4 + (3 if back else -3)
    intake = (finished_hip-finished_waist)/4 * (.40 if back else .215)
    depth = 115 if back else 85
    wing = 18
    side = path[-1].real
    u = unit(path[1]-path[0])
    require(u.real > 0, f"{code} bel hattı ortadan yana yürümüyor.")
    x = side-(target+intake)*(.48 if back else .47)
    origin = complex(x, (x-side+20)*u.imag/u.real)
    support = (origin-path[1])/u
    h = support.real-wing
    require(3 <= h <= 16, f"{code} pens çözümü kaynak aralığının dışında.")
    factor = 1 + (wing/2)*h/(depth*depth+h*h)
    mid = origin + 1j*u*depth*(1-factor)
    expected = [mid-u*h*factor, origin+1j*u*depth, mid+u*h*factor]
    measured = [a, apex, b]
    proof = piece["waistStudy"]
    cad_error = max(abs(q-point(v)) for q, v in zip(measured, cad, strict=True))
    errors = [cad_error, abs(support.imag), abs(proof["originalMouthMm"]-intake),
              abs(proof["originalClosedMm"]-target), abs(proof["solvedMouthMm"]-mouth),
              abs(proof["wingMm"]-wing), max(abs(v-w) for v, w in zip(measured, expected))]
    # Coordinate identity only. There is no independent grading tolerance.
    require(all(isfinite(e) and e <= 1e-6 for e in errors),
            f"{code} pens ölçüsü, CAD veya kaynak kuruluşuyla uyuşmuyor.")
    return dict(piece=code, id=dart["id"], pressTo=dart["pressTo"],
                pointsMm=[[p.real, p.imag] for p in measured], footStationsMm=stations,
                mouthMm=mouth, lengthMm=length, originalIntakeMm=intake, targetClosedWaistMm=target,
                cadResidualMm=cad_error, maxResidualMm=max(errors))
