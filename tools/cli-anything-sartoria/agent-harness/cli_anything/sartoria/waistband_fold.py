"""Folded CUT readback for the rectangular D03 and M03 waistbands, in source mm."""
from bisect import bisect_right
from itertools import accumulate
import math

from .sheet import require


EPS = 1e-5  # Coordinate arithmetic only; no material or sewing tolerance.
STATIONS = {"D03": ("YAN_1", "ÖN_ORTA", "YAN_2"),
            "M03": ("ARKA-ORTA", "SAG-YAN", "ON-ORTA", "SOL-ON-YAN")}


def _point(xy):
    require(len(xy) == 2 and all(type(v) in (float, int) and math.isfinite(v) for v in xy),
            "Kemer koordinatı geçersiz.")
    return complex(*xy)


def _cross(a, b):
    return (a.conjugate() * b).imag


def _distance(point, a, b):
    t = min(1., max(0., ((point-a)/(b-a)).real))
    return abs(point - (a + t*(b-a)))


def _path_residual(first, second):
    """Continuous comparison: both walks are linear between joint breakpoints."""
    def walk(points):
        lengths = list(accumulate((abs(b-a) for a, b in zip(points, points[1:])), initial=0.))
        require(lengths[-1] > EPS and all(b > a for a,b in zip(lengths, lengths[1:])),
                "Kemer yolunda boş parça var.")
        stops = [s / lengths[-1] for s in lengths]

        def at(t):
            i = min(bisect_right(stops, t)-1, len(stops)-2)
            return points[i] + (points[i+1]-points[i])*((t-stops[i])/(stops[i+1]-stops[i]))

        return stops, at

    u, left = walk(first)
    v, right = walk(second)
    return max(abs(left(t)-right(t)) for t in sorted(set(u+v)))


def _wings(ring, start, unit):
    """Insert both finite CUT/axis intersections, then walk each wing between them."""
    split, hits = [], []
    for a, b in zip(ring, ring[1:]):
        ya, yb = _cross(unit, a-start), _cross(unit, b-start)
        split.append(a)
        if ya == 0:
            hits.append(len(split)-1)
        elif (ya < 0 < yb) or (yb < 0 < ya):
            # Use the crossing itself, even when two subdivisions straddle
            # the axis within EPS. Do not split if interpolation rounds to
            # either existing vertex, including the closing vertex.
            crossing = a+(b-a)*(ya/(ya-yb))
            if crossing == a:
                hits.append(len(split)-1)
            else:
                hits.append(len(split))
                if crossing != b:
                    split.append(crossing)
    hits = sorted({i % len(split) for i in hits})
    require(len(hits) == 2, "Kat doğrusu CUT çevresinin iki kısa ucunu kesmeli.")
    i, j = hits
    first = split[i:j+1]
    second = (split[j:] + split[:i+1])[::-1]
    return first, second


def _notched_outline(piece, corners, starts, units, normals, reflect, evidence):
    """Reconstruct the directed CUT using pay.py's 2.5 mm mouth and 3.2 mm inward tip."""
    edges = piece["edges"]
    names = STATIONS[piece["id"]]
    expected = {(i, name) for i in (0, 2) for name in names}
    groups, centers, worst = [[], [], [], []], {}, 0.
    for notch in piece["notches"]:
        index = next((i for i in (0, 2) if edges[i]["id"] == notch["edge"]), None)
        key = (index, notch["id"])
        require(key in expected and key not in centers, "Kemer çıtı yönlü takma kenarı veya eşiyle uyuşmuyor.")
        run = abs(starts[(index+1) % 4] - starts[index])
        s = notch["s"]
        require(type(s) in (float, int) and math.isfinite(s) and 0 < s < 1, "Kemer çıt istasyonu geçersiz.")
        net = starts[index] + units[index]*s*run
        center = net + normals[index]*edges[index]["sa"]
        tip = center - normals[index]*3.2
        # pay.py's cutStationMm walks the offset rectangle before inserting Vs.
        base = sum(abs(corners[i+1]-corners[i]) for i in range(index))
        cut_station = base + ((center-corners[index])/units[index]).real
        require(all(type(notch[k]) in (float, int) and math.isfinite(notch[k])
                    for k in ("netStationMm", "cutStationMm")), "Kemer çıt istasyonu sonlu olmalı.")
        worst = max(worst, abs(net-_point(notch["netXY"])), abs(center-_point(notch["center"])),
                    abs(tip-_point(notch["tip"])), abs(s*run-notch["netStationMm"]),
                    abs(cut_station-notch["cutStationMm"]))
        groups[index].append((s, notch["id"], center, tip))
        centers[key] = center
    require(centers.keys() == expected, "Kemerin karşılıklı V çıtları eksik.")
    for name in names:
        worst = max(worst, abs(reflect(centers[0, name])-centers[2, name]))
    outline = []
    for i, group in enumerate(groups):
        outline.append(corners[i])
        ordered = sorted(group, key=lambda entry: entry[0])
        if ordered:
            require(tuple(entry[1] for entry in ordered) == (names if i == 0 else names[::-1]),
                    "Kemer katında çıt kimliklerinin yönlü sırası değişmiş.")
        for _, _, center, tip in ordered:
            half_mouth = 1.25*units[i]
            outline.extend((center-half_mouth, tip, center+half_mouth))
    evidence.update(pairedNotches=len(names), maxNotchResidualMm=worst)
    return outline + outline[:1]


def measure(piece, evidence=None):
    result = {} if evidence is None else evidence
    result.update(piece=piece["id"], arithmeticEpsilonMm=EPS, physicalFitVerified=False)
    edges = piece["edges"]
    require(piece["id"] in STATIONS and len(edges) == 4, "Bu kemerin dört yönlü NET kenarı gerekli.")
    paths = [[_point(p) for p in edge["points"]] for edge in edges]
    starts = [path[0] for path in paths]
    vectors = [starts[(i+1) % 4] - p for i, p in enumerate(starts)]
    require(all(abs(v) > EPS for v in vectors), "Kemer NET kenarı sıfır uzunlukta.")
    units = [v/abs(v) for v in vectors]
    for i, path in enumerate(paths):
        require(abs(path[-1]-starts[(i+1)%4]) <= EPS
                and _path_residual(path, [starts[i], starts[(i+1)%4]]) <= EPS
                and abs((vectors[i] / units[i-1]).real) <= EPS,
                "Kemer NET kenarları bağlı, düz ve dik olmalı.")
    orientation = 1 if _cross(units[0], units[1]) > 0 else -1
    normals = [-orientation*1j*u for u in units]
    offsets = [n*edge["sa"] for n, edge in zip(normals, edges)]
    # Intersect each pair of adjacent offset lines, using their local directions.
    corners = []
    for i, p in enumerate(starts):
        t = _cross(offsets[i]-offsets[i-1], units[i]) / _cross(units[i-1], units[i])
        corners.append(p + offsets[i-1] + t*units[i-1])
    ring = [_point(p) for p in piece["cut"]]
    require(len(ring) >= 5 and abs(ring[0]-ring[-1]) <= EPS and
            all(a != b for a, b in zip(ring, ring[1:])), "Kemer CUT çevresi açık veya kenarı boş.")
    result["maxCornerResidualMm"] = max(min(_distance(p, a, b) for a,b in zip(ring,ring[1:])) for p in corners)
    folds = [mark["points"] for mark in piece["marks"] if mark["role"] == "fold"]
    require(len(folds) == 1 and len(folds[0]) == 2, "Kemerin tek bir kat ekseni gerekli.")
    a, b = map(_point, folds[0])
    require(abs(b-a) > EPS, "Kemer kat ekseni sıfır uzunlukta.")
    unit = (b-a)/abs(b-a)

    def reflect(p):
        return a + unit*((p-a)/unit).conjugate()

    ends = [(starts[0]+starts[3])/2, (starts[1]+starts[2])/2]
    cut_ends = [(corners[0]+corners[3])/2, (corners[1]+corners[2])/2]
    result["maxNetAxisResidualMm"] = max(abs(a-ends[0]), abs(b-ends[1]))
    left, right = _wings(ring, a, unit)
    hits = sorted((left[0], left[-1]), key=lambda p: ((p-a)/unit).real)
    result["maxCutAxisResidualMm"] = max(abs(x-y) for x,y in zip(hits,cut_ends))
    result["maxFoldResidualMm"] = _path_residual([reflect(p) for p in left], right)
    outline = _notched_outline(piece, corners, starts, units, normals, reflect, result)
    # Align the two directed, closed paths by their first theoretical corner.
    # This also rejects a symmetric, undocumented bite or bulge on both wings.
    i = min(range(len(ring)-1), key=lambda k: abs(ring[k]-corners[0]))
    result["maxOutlineResidualMm"] = _path_residual(ring[i:-1]+ring[:i+1], outline)
    for name in ("maxCornerResidualMm", "maxNetAxisResidualMm", "maxCutAxisResidualMm",
                 "maxNotchResidualMm", "maxFoldResidualMm", "maxOutlineResidualMm"):
        require(math.isfinite(result[name]) and result[name] <= EPS,
                f"{piece['id']} kemer katı {name}: {result[name]:.6g} mm.")
    return result
