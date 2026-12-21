"""Closed NET measurements for the shaped waist darts on the M01 and M02 panels."""
import cmath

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
