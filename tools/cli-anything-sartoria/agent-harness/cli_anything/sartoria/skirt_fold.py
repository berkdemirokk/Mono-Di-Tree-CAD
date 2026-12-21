"""Planar closure of the three centre-pressed darts in the straight skirt construction."""
import math


def require(condition, message):
    if not condition:
        raise ValueError(message)


def point(value):
    x, y = value
    require(math.isfinite(x) and math.isfinite(y), "Pens koordinatı geçersiz.")
    return complex(x, y)


def unit(vector):
    require(abs(vector) > 1e-9, "Pens doğrultusu tanımsız.")
    return vector / abs(vector)


def reflect(apex, foot, vertex):
    axis = unit(foot-apex)
    return apex + axis * axis * (vertex-apex).conjugate()


def segment_distance(vertex, start, end):
    relative = (vertex-start) / (end-start)
    return abs(vertex - (start + max(0, min(1, relative.real)) * (end-start)))


def unique_index(points, target):
    matches = [i for i, p in enumerate(points) if abs(p-target) < 1e-6]
    require(len(matches) == 1, "Pens geometrisinde tekil nokta bulunamadı.")
    return matches[0]


def mouth(piece, ring, label, foot):
    marks = [n for n in piece["notches"] if n["id"] == label and n["edge"] == "bel"]
    require(len(marks) == 1, "Pens çıtı eksik veya yinelenmiş.")
    mark = marks[0]
    index = unique_index(ring, point(mark["tip"]))
    require(2 <= index < len(ring)-1, "Pens çıtı bel kesim hattında bulunamadı.")
    centre = (ring[index-1] + ring[index+1])/2
    require(abs(centre-point(mark["center"])) <= 0.025 and abs(point(mark["netXY"])-foot) <= 0.001
            and abs(ring[index]-foot) < abs(centre-foot), "Pens çıtının ağzı veya yönü farklı.")
    return index, centre


def measure_fold(piece, dart):
    label = dart["id"]
    waist = next(edge for edge in piece["edges"] if edge["id"] == "bel")
    path = [point(v) for v in waist["points"]]
    ring = [point(v) for v in piece["cut"]]
    require(ring[0] == ring[-1], "Kesim hattı açık.")
    ring.pop()
    a, apex, b = map(point, dart["points"])
    i, j = unique_index(path, a), unique_index(path, b)
    require(0 < i and j == i+2 and j+1 < len(path), "Pens ayaklarının sırası farklı.")
    left, right = mouth(piece, ring, label+"A", a), mouth(piece, ring, label+"B", b)
    u, A = left
    v, B = right
    require(v == u+4, "Pens kesim kapağı iki çıt arasında bulunamadı.")
    crown, cap = path[i+1], ring[u+2]
    require(abs(crown-point(dart["crown"])) <= 1e-6 and abs(cap.real-apex.real) < 1e-5
            and cap.imag < crown.imag < a.imag < apex.imag and a.real < apex.real < b.real,
            "Pens çatısı veya yönü farklı.")
    require(waist["sa"] == 10, "Etek bel payı kaynak modelle farklı.")
    rotation = unit(a-apex) / unit(b-apex)
    net_tip, cut_tip = reflect(apex, a, crown), reflect(apex, A, cap)
    require(net_tip.real < a.real and cut_tip.real < A.real, "Pens ortaya kapanmıyor.")
    require(abs(path[i-1]-a)>0 and abs(ring[u-2]-ring[u-1])>0, "Komşu bel kenarı eksik.")
    net_error = segment_distance(net_tip, path[i-1], a)
    cut_error = segment_distance(cut_tip, ring[u-2], ring[u-1])
    opposite = abs(cut_tip - (apex + rotation*(cap-apex)))
    lip_delta = abs(reflect(apex, A, ring[u+1]) - (apex + rotation*(ring[v-1]-apex)))
    # Both straight CUT flaps are images of the same segment. This is
    # numerical equality in mm, not a sewing tolerance.
    require(lip_delta <= 1e-6, "Katlı pay kanatlarının iç dudakları çakışmıyor.")
    tangent = (unit(a-path[i-1]).conjugate()*rotation*unit(path[j+1]-b)).real
    # duzprova.waist_tools uses 0.001 mm and 1e-7 for the tangent cosine.
    limit = 0.001
    residual = max(net_error, cut_error, opposite, abs(a-apex-rotation*(b-apex)),
                   abs(A-apex-rotation*(B-apex)), abs(abs(cap-A)-abs(cap-B)),
                   abs(abs(A-a)-waist["sa"]), abs(abs(B-b)-waist["sa"]))
    require(residual <= limit and abs(1-tangent) <= 1e-7, f"{piece['id']} {label} kapalı pens geometrisi farklı.")
    return dict(piece=piece["id"], id=label, netResidualMm=net_error, cutResidualMm=cut_error,
                oppositeResidualMm=opposite, innerLipDeltaMm=lip_delta, maxResidualMm=residual, toleranceMm=limit)
