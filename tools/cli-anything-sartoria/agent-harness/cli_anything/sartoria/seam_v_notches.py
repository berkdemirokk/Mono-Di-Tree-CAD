"""D01/D02 side and M01/M02 side/inseam V readback in source millimetres."""
import math

from .circle_skirt import _walk
from .marker_quality import _check
from .waistband_fold import _cross, _point


EPS = 1e-5  # Serialization only. The seam's sewing tolerance is applied separately.
EDGES = {"duzetek": {"yan": ("BASEN",)},
         "olcupantolon": {"side": ("YAN-BASEN", "YAN-UYLUK", "YAN-DIZ"),
                          "inseam": ("IC-DIZ", "IC-UYLUK")}}  # ankle to crotch in source NET


def _forward_subdivision(a, p, b):
    """A strictly forward sample on one chord, to floating-point roundoff only."""
    if ((p-a).conjugate()*(b-p)).real <= 0:
        return False
    unit = (b-a)/abs(b-a)
    # Different evaluations of the interpolation can round the coordinates
    # of p by one ULP. The model's millimetre acceptance epsilon is much larger.
    rounding = max(math.ulp(z.real)*abs(unit.imag) + math.ulp(z.imag)*abs(unit.real)
                   for z in (a,p,b))
    return abs(_cross(unit, p-a)) <= rounding


def _offset(path, width, sign):
    """Intersect adjacent equal-width offsets along these smooth source edges."""
    corners = [path[0]]
    for p, b in zip(path[1:], path[2:]):
        if not _forward_subdivision(corners[-1], p, b):
            corners.append(p)
    path = corners + [path[-1]]
    directions = [(b-a)/abs(b-a) for a,b in zip(path,path[1:])]
    outward = -1j*sign*width
    out = [path[0] + outward*directions[0]]
    for p, a, b in zip(path[1:-1], directions, directions[1:]):
        divisor = 1 + (a.conjugate()*b).real
        _check(divisor > 0, "Dikiş doğrultusu ofsette tersine dönüyor.")
        join = outward*(a+b)/divisor
        _check(abs(join) <= 5*width, "Çıt kenarı yerel düz pay yönteminin dışında.")
        out.append(p+join)
    out.append(path[-1]+outward*directions[-1])
    _check(all(abs(b-a) > 0 for a,b in zip(out,out[1:])), "Çıt payında sıfır uzunlukta kenar.")
    return out


def _hit(source, normal, offset, stations, width):
    hits = []
    for i, (a,b) in enumerate(zip(offset, offset[1:])):
        leg = b-a
        det = _cross(normal, leg)
        if abs(det) <= 1e-12*abs(leg):
            continue
        t = _cross(a-source, normal)/det
        depth = _cross(a-source, leg)/det
        if -1e-12 <= t <= 1+1e-12 and 0 < depth <= max(35, 3*width):
            hits.append(stations[i]+max(0., min(1., t))*abs(leg))
    # Adjacent chords can report the same vertex at the same directed station.
    _check(hits and max(hits)-min(hits) <= EPS, "NET dış normalinde tekil bir pay kesişimi bulunamadı.")
    return min(hits)


def _cut_vertex(ring, expected, label):
    hits = [i for i,p in enumerate(ring) if abs(p-expected) <= EPS and
            not _forward_subdivision(ring[i-1], p, ring[(i+1) % len(ring)])]
    _check(len(hits) == 1, f"{label}: gerçek CUT üzerinde tekil V noktası yok.")
    return hits[0]


def _leg(ring, start, stop, lengths):
    distance = lengths[stop]-lengths[start]
    if stop <= start:
        distance += lengths[-1]
    chord = ring[stop]-ring[start]
    _check(abs(chord) > EPS and abs(distance-abs(chord)) <= EPS, "CUT üzerinde V bacağı kopuk veya ters.")
    # Arc length alone barely changes under a small perpendicular displacement.
    # Check every intermediate corner; extra points on the straight leg are OK.
    unit = chord/abs(chord)
    previous = 0.
    for i in range(1, (stop-start) % len(ring)):
        p = ring[(start+i) % len(ring)]-ring[start]
        along = (unit.conjugate()*p).real
        _check(previous < along < abs(chord) and abs(_cross(unit, p)) <= EPS,
               "V bacağı düz değil veya geri yürüyor.")
        previous = along


def _measure_edge(piece, edge, names, sign, ring, ring_walk, rows):
    key = edge["id"]
    marks = sorted((n for n in piece["notches"] if n["edge"] == key), key=lambda n: n["s"])
    _check(tuple(n["id"] for n in marks) == names, f"{piece['id']} / {key}: yönlü V kimlikleri değişmiş.")
    path = [_point(p) for p in edge["points"]]
    width = edge["sa"]
    _check(width == (12 if key == "yan" else 10) and len(path) >= 2 and
           all(abs(b-a) > 0 for a,b in zip(path,path[1:])), "V çıtının NET kenarı veya payı geçersiz.")
    net_lengths, at_net = _walk(path)
    offset = _offset(path, width, sign)
    lengths, at_cut = _walk(offset)
    ring_lengths, at_ring = ring_walk
    for mark in marks:
        tag = f"{piece['id']} / {key} / {mark['id']}"
        row = dict(piece=piece["id"], edge=key, id=mark["id"])
        rows.append(row)
        _check(mark["role"] == ("Basen" if key == "yan" else mark["id"]), tag+" çıtın kaynak işlevi farklı.")
        _check(type(mark["s"]) in (float, int) and math.isfinite(mark["s"]), tag+" NET istasyonu geçersiz.")
        station = mark["s"]*net_lengths[-1]
        _check(.10 <= station <= net_lengths[-1]-.10 and abs(station-mark["netStationMm"]) <= EPS,
               tag+" NET istasyonu kaynakla eşleşmiyor.")
        foot = at_net(station)
        _check(abs(foot-_point(mark["netXY"])) <= EPS, tag+" NET ayağı farklı.")
        tangent = at_net(station+.10)-at_net(station-.10)
        _check(abs(tangent) > EPS, tag+" NET doğrultusu okunamıyor.")
        normal = -sign*1j*tangent/abs(tangent)
        position = _hit(foot, normal, offset, lengths, width)
        # The remote end/hem mitres do not participate in these local witnesses.
        _check(1.35 < position < lengths[-1]-1.35, tag+" uç birleşimine çok yakın.")
        center = at_cut(position)
        tip = center-3.2*normal
        _check(abs(center-_point(mark["center"])) <= EPS and abs(tip-_point(mark["tip"])) <= EPS,
               tag+" V merkezi veya içe derinliği kaynak payıyla eşleşmiyor.")
        left, peak, right = [_cut_vertex(ring, p, tag) for p in (at_cut(position-1.25), tip, at_cut(position+1.25))]
        _leg(ring, left, peak, ring_lengths)
        _leg(ring, peak, right, ring_lengths)
        # Bind both mouth vertices to continuing CUT, not just three isolated points.
        for index, delta in ((left, -1.35), (right, 1.35)):
            step = -.10 if index == left else .10
            witness = at_ring((ring_lengths[index]+step) % ring_lengths[-1])
            _check(abs(witness-at_cut(position+delta)) <= EPS, tag+" V ağzında pay hattı kopuk.")
        depth = ((center-ring[peak])/normal).real
        _check(depth > 0 and ((ring[peak]-foot)/normal).real >= 1.5-EPS, tag+" V dikiş payının içinde değil.")
        row.update(netStationMm=station, tipDepthMm=depth, mouthChordMm=abs(ring[right]-ring[left]), inward=True)


def measure(pattern, pieces, front, back, evidence):
    targets = EDGES[pattern["kind"]]
    rows = []
    result = dict(rows=rows, pairCount=0, physicalFitVerified=False)
    evidence["seamVNotches"] = result
    for code in (front, back):
        _check(sum(p["id"] == code for p in pattern["pieces"]) == 1, f"{code}: parça kimliği tekil değil.")
        piece = pieces[code]
        edges = {e["id"]: e for e in piece["edges"]}
        expected_edges = {name:key for key,names in targets.items() for name in names}
        _check(len(edges) == len(piece["edges"]) and targets.keys() <= edges.keys()
               and all(n["edge"] in edges and expected_edges.get(n["id"], n["edge"]) == n["edge"]
                       for n in piece["notches"]), f"{code}: çıt ile yönlü kaynak kenarı uyuşmuyor.")
        net = [_point(p) for p in piece["net"]]
        cut = [_point(p) for p in piece["cut"]]
        _check(len(cut) >= 4 and abs(cut[0]-cut[-1]) <= EPS and
               all(a != b for a,b in zip(cut,cut[1:])), f"{code}: gerçek CUT açık veya kenarı boş.")
        area = sum(_cross(a-net[0], b-net[0]) for a,b in zip(net,net[1:]))
        cut_area = sum(_cross(a-cut[0], b-cut[0]) for a,b in zip(cut,cut[1:]))
        _check(abs(area) > EPS and area*cut_area > 0, f"{code}: NET ve CUT çevre yönleri uyuşmuyor.")
        ring_walk = _walk(cut)
        for key, names in targets.items():
            _measure_edge(piece, edges[key], names, 1 if area > 0 else -1, cut[:-1], ring_walk, rows)
    result["pairCount"] = sum(map(len,targets.values()))
