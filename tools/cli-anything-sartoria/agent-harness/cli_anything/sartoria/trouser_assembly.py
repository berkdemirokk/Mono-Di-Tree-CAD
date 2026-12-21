"""Walk the measured woven trouser block in its construction frame (millimetres).

The four quarters, band dimensions and zipper transfer belong to the
olcupantolon/pantolon.band_piece recipe. Never apply them to a saved suit.
"""
import math

from .marker_quality import _check, _need, _path_length, _station, _tolerance
from .skirt_fold import reflect


def _one(rows, **keys):
    matches = [row for row in rows if all(row.get(k) == v for k, v in keys.items())]
    _need(matches, f"Montaj kaydı eksik: {keys}")
    _check(len(matches) == 1, f"Montaj kaydı birden fazla: {keys}")
    return matches[0]


def _edge(piece, name):
    return _one(piece["edges"], id=name)["points"]


def _close(pattern, name, error):
    _check(abs(error) <= _tolerance(pattern, name), f"{name} ölçüsü kaynak dikişle uyuşmuyor.")


def _marked_line(piece, name, role):
    mark = _one(piece["marks"], id=name)
    points = mark["points"]
    _check(len(points) == 2 and mark["role"] == role,
           f"{name} işaretinin çizgisi veya görevi değişti.")
    return [complex(*v) for v in points]


def _closed_panel(pattern, piece):
    waist = _edge(piece, "waist")
    dart = _one(piece["darts"], id="BEL-PENS")
    _check(len(piece["darts"]) == 1, "Ölçülü pantolon panelinde bir bel pensi bekleniyor.")
    a, _, b = dart["points"]
    length = _path_length(waist) - abs(_station(waist, a) - _station(waist, b))
    _close(pattern, piece["id"]+" kapalı bel kaydı", length-piece["waistStudy"]["closedMm"])
    return length


def _zipper(pattern, piece):
    stop = piece["zip"]
    _check(stop["copy"] == "giyenin solu" and stop["edge"] == "side",
           "Fermuar giyenin sol yanına bağlı olmalı.")
    reference = piece["id"]+" fermuar sonu"
    station = _station(_edge(piece, "side"), stop["stopNet"])
    _close(pattern, reference, station-200)
    _close(pattern, reference, station-stop["sewnStationFromWaistMm"])
    line = _marked_line(piece, "FERMUAR-SOL", "left-copy-zip-stop")
    _check(_one(piece["marks"], id="FERMUAR-SOL").get("copyScope") == "wearer-left-only",
           "Fermuar işareti yalnızca giyenin sol kopyasına aittir.")
    x, y = stop["stopNet"]
    _close(pattern, piece["id"]+" fermuar aktarma", max(abs(q.imag-y) for q in line))
    # Both endpoints must mark the inside of the same panel. Ordered offsets
    # are written by olcupantolon.panel in the panel's native coordinate frame.
    _check(all(abs(q.real-(x-offset)) <= 1e-5 for q, offset in zip(line, (8, 20))),
           "Fermuar aktarım çizgisi paneldeki kaynak konumunda değil.")
    return station


def _band_notch(pattern, band, edge, label, path, waist_station):
    notch = _one(band["notches"], id=label, edge=edge)
    prefix = f"M03 {label} {edge} "
    net = complex(*notch["netXY"])
    station = _station(path, notch["netXY"])
    _close(pattern, prefix+"NET", station-notch["netStationMm"])
    expected_net = complex(waist_station, path[0][1])
    _close(pattern, prefix+"NET", abs(net-expected_net))
    ring = band["cut"][:-1]
    tip = complex(*notch["tip"])
    indices = [i for i,v in enumerate(ring) if abs(complex(*v)-tip) <= 1e-6]
    _check(len(indices) == 1, f"{label} kesim çıtı tekil değil.")
    i = indices[0]
    left, right = complex(*ring[i-1]), complex(*ring[(i+1) % len(ring)])
    mouth = (left+right)/2
    tangent = complex(*path[-1])-complex(*path[0])
    tangent /= abs(tangent)
    sa = _one(band["edges"], id=edge)["sa"]
    expected = net - 1j*tangent*sa
    _close(pattern, prefix+"V ekseni", abs(expected-complex(*notch["center"])))
    _close(pattern, prefix+"V ağzı", max(abs(left-(expected-1.25*tangent)), abs(right-(expected+1.25*tangent))))
    depth = _one(pattern["checks"], name=prefix+"V boyu")
    _need(depth.get("target") is not None, "V boyu hedefi eksik.")
    _close(pattern, prefix+"V boyu", abs(tip-mouth)-depth["target"])
    _close(pattern, prefix+"pay yönü", abs(tip-(expected+3.2j*tangent)))
    return station, (net, mouth, tip)


def measure(pattern, pieces):
    panels = [pieces[key] for key in ("M01", "M02")]
    front, back = [_closed_panel(pattern, p) for p in panels]
    zip_stations = [_zipper(pattern, p) for p in panels]
    waist = 2*(front+back)
    _close(pattern, "Kapalı bel", waist - (10*pattern["body"]["waistCm"] + pattern["params"]["waistEaseMm"]))

    band = pieces["M03"]
    closure = band["closure"]
    _check(closure["wearerSide"] == "left", "Kemer kapaması sol yanda olmalı.")
    _close(pattern, "Kemer kapama kaydı", closure["overlapMm"]-25)
    _close(pattern, "Kemer kıvrım kaydı", closure["halfFoldWidthMm"]-35)
    axis = _marked_line(band, "UST-KAT", "fold")
    paths = {edge: _edge(band, edge) for edge in ("attachOuter", "attachInner")}
    lengths = {edge: _path_length(path) for edge, path in paths.items()}
    for edge, length in lengths.items():
        _close(pattern, "Kemer kapama "+edge, length-waist-25)
    outer, inner = paths["attachOuter"], paths["attachInner"]
    for q, p, r in zip(axis, (outer[0], outer[-1]), (inner[-1], inner[0])):
        _close(pattern, "Kemer üst katı", abs(q-(complex(*p)+complex(*r))/2))
        _close(pattern, "Kemer kıvrım kaydı", abs(q-complex(*p))-35)
    _check(len(band["notches"]) == 8, "Kemerin iç ve dış kenarında toplam sekiz çıt gerekli.")
    expected_stops = ("ARKA-ORTA","SAG-YAN","ON-ORTA","SOL-ON-YAN")
    start_label = "SOL-ARKA-YAN"
    previous = dict.fromkeys(paths, 0.)
    stations = [0.]
    waist_station = 0.
    for label, span, code in zip(expected_stops, (back,back,front,front), ("M02","M02","M01","M01")):
        waist_station += span
        features = {}
        for edge, path in paths.items():
            s, features[edge] = _band_notch(pattern, band, edge, label, path, waist_station)
            s = s if edge == "attachOuter" else lengths[edge]-s
            actual_span = s-previous[edge]
            reference = f"Kemer {edge} · {start_label} → {label}"
            _close(pattern, reference, actual_span-span)
            row = _one(pattern["sewnSegments"]["trouser"], pieceA=code, pieceB="M03",
                       segmentA="waist", segmentB=edge, startNotchPair=start_label, endNotchPair=label)
            _check(row["size"] == pattern["size"] and row["plannedDifferenceAminusBmm"] == 0 and
                   row["state"] == "net_after_required_dart_pleat_closure", "Kemer dikişinin bedeni veya kapama evresi farklı.")
            tol = row["allowedResidualMm"]
            _check(math.isfinite(tol) and 0 <= tol and
                   max(abs(actual_span-row["lengthBmm"]), abs(span-row["lengthAmm"])) <= tol,
                   "Kemer aralığı kayıtlı dikişle eşleşmiyor.")
            previous[edge] = s
        for a, b in zip(features["attachOuter"], features["attachInner"]):
            _close(pattern, "Katlı kemer "+label, abs(a-reflect(*axis,b)))
        stations.append(previous["attachOuter"])
        start_label = label

    overlap = lengths["attachOuter"]-stations[-1]
    _close(pattern, "Kemer kapama kaydı", overlap-25)
    closure_line = _marked_line(band, "ON-SOL-UZANTI", "closure-axis")
    _close(pattern, "Kemer kapama çizgisi", max(abs(p.real-waist) for p in closure_line))
    # These nominal endpoints are serialized by pantolon.band_piece. This is
    # source identity to rounding precision, separate from physical tolerances.
    fold_width = abs(axis[0]-complex(*outer[0]))
    _check(max(abs(p.imag-y) for p,y in zip(closure_line,(4,2*fold_width-4))) <= 1e-5,
           "Kemer kapama aktarım çizgisinin uçları farklı.")
    hook = _marked_line(band, "KOPCA-KANCA", "hook")
    eye = _marked_line(band, "KOPCA-GOZ", "eye")
    _close(pattern, "Kemer kopça konumu", max(abs(a-reflect(*axis,b)-waist) for a,b in zip(hook,eye)))
    for line, target, y, field in ((eye, overlap/2, 18, "eyePositionMm"),
                                   (hook, waist+overlap/2, 2*fold_width-18, "hookPositionMm")):
        _check(max(abs(p-complex(target+dx,y)) for p,dx in zip(line,(-2,2))) <= 1e-5,
               "Kopça aktarım çizgisinin kaynaktaki yeri veya boyu değişmiş.")
        _close(pattern, "Kemer kopça konumu", (sum(line)/2).real-target)
        _close(pattern, "Kemer kopça konumu", closure[field]-target)
    return dict(quarterRoles=["back","back","front","front"], bandStationsMm=stations,
                foldedNotchPairs=4, pairedWaistSpans=8, overlapMm=overlap,
                foldWidthMm=fold_width, zipBelowWaistMm=zip_stations[0],
                physicalFitVerified=False)
