"""Closed NET measurements for the shaped waist darts on the M01 and M02 panels."""
import cmath

from .skirt_fold import point, reflect, require, segment_distance, unique_index, unit


def wing_distance(points, apex, foot, waist):
    segments = [(start, end) for start, end in zip(waist, waist[1:]) if start != end]
    require(bool(segments), "Pens yanında ölçülebilir bel kenarı bulunamadı.")
    folded = [reflect(apex, foot, vertex) for vertex in points]
    return max(min(segment_distance(vertex, start, end) for start, end in segments) for vertex in folded)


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
                centreSamples=n+1, sideSamples=len(roof)-n)
