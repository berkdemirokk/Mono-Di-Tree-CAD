"""Read-only digital hem checks for the two EUR 32–62 paper series. Python stdlib only."""
import argparse
from bisect import bisect_right
from hashlib import sha256
from itertools import accumulate, pairwise
import json
import math
from pathlib import Path
import sys


# Digital residuals in duzprova.check and agprova.recover, not sewing tolerances.
LIMIT = .001
ANGLE_COS = 1e-7


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def dot(a, b):
    return (a.conjugate() * b).real


def points(raw):
    path = [complex(x, y) for x, y in raw]
    require(len(path) >= 2 and all(math.isfinite(abs(p)) for p in path) and
            all(a != b for a, b in pairwise(path)), "Invalid polyline")
    return path


class Walk:
    """Directed polyline with stations in source mm, including partial terminal segments."""

    def __init__(self, path):
        self.path = path
        self.stations = list(accumulate((abs(b-a) for a, b in pairwise(path)), initial=0.0))
        self.length = self.stations[-1]
        require(self.length > 0, "Empty interval")

    def at(self, station):
        i = max(0, min(len(self.path)-2, bisect_right(self.stations, station)-1))
        t = (station-self.stations[i]) / (self.stations[i+1]-self.stations[i])
        return self.path[i] + (self.path[i+1]-self.path[i])*t

    def project(self, point):
        def candidate(i, a, b):
            d = b-a
            t = min(1, max(0, dot(point-a, d) / dot(d, d)))
            return abs(a + d*t - point), self.stations[i] + abs(d)*t
        return min(candidate(i, a, b) for i, (a, b) in enumerate(pairwise(self.path)))

    def between(self, a, b):
        da, start = self.project(a)
        db, end = self.project(b)
        require(max(da, db) <= LIMIT, "CUT misses a return or seam axis")
        if end < start and self.path[0] == self.path[-1]:
            return Walk(self.path + self.path[1:]).clip(start, end + self.length)
        return self.clip(start, end)

    def clip(self, start, end):
        require(start < end, "CUT traversal reversed")
        inner = [p for p, s in zip(self.path, self.stations) if start < s < end]
        return Walk([self.at(start), *inner, self.at(end)])

    def residual(self, other):
        # Between consecutive breakpoints both walks are affine, so the endpoint
        # maximum bounds separation over the entire synchronized segment.
        fractions = {s / w.length for w in (self, other) for s in w.stations}
        return max(abs(self.length-other.length),
                   max(abs(self.at(t*self.length)-other.at(t*other.length)) for t in fractions))


def parallels(hem, width):
    # Intersect the two incident chord offsets using their common normal bisector.
    normals = [-1j*(b-a)/abs(b-a) for a, b in pairwise(hem)]
    offsets = [width*normals[0]]
    offsets.extend(width*(a+b)/(1+dot(a, b)) for a, b in pairwise(normals))
    offsets.append(width*normals[-1])
    outer, inner = ([p + sign*d for p, d in zip(hem, offsets)] for sign in (1, -1))
    for line in (hem, outer, inner):
        require(all(a.real > b.real for a, b in pairwise(line)), "Hem doubles back")
    # Compare the linear graphs over their common x-domain at every change in slope.
    def height(line, x):
        return next(a.imag + (x-a.real)*(b.imag-a.imag)/(b.real-a.real)
                    for a, b in pairwise(line) if b.real <= x <= a.real)
    for p in hem + inner:
        if inner[-1].real <= p.real <= inner[0].real:
            require(height(inner, p.real) < height(hem, p.real), "Inner return crosses NET hem")
    return outer, inner


def measure(piece):
    code = piece["id"]
    skirt, fold = code.startswith("D"), code == "D01"
    labels = ["bel", "yan", "etek", "orta"] if skirt else ["waist", "side", "hem", "inseam", "rise"]
    edges = piece["edges"]
    require([e["id"] for e in edges] == labels, "NET edges out of order")
    paths = [points(e["points"]) for e in edges]
    require(all(a[-1] == b[0] for a, b in pairwise(paths+[paths[0]])) and
            [p for edge in paths for p in edge[:-1]] + [paths[0][0]] == points(piece["net"]),
            "NET and edge paths differ")
    side, hem, opposite = paths[1:4]
    width = 15 if skirt else 30
    left = (0 if fold else 20) if skirt else 10
    right = 12 if skirt else 10
    require([e["sa"] for e in edges[1:4]] == [right, width, left] and
            edges[2].get("turnback", False) is (not skirt), "Incorrect hem or adjacent allowances")
    require(piece["quantity"] == (1 if fold else 2) and piece["mirror"] is (not fold) and
            piece["method"] == ("kat" if fold else "çift"), "Wrong cutting method")
    require(all(e.get("fold", False) is (fold and e["id"] == "orta") for e in edges),
            "Unexpected fabric fold")
    if skirt:
        require(edges[3]["fold"] is fold and len(opposite) == 2 and
                all(p.real == 0 for p in opposite), "Incorrect centre fold/back seam")
    else:
        require(len(hem) == 2 and hem[0].imag == hem[1].imag and
                side[-2].real == hem[0].real and opposite[1].real == hem[-1].real,
                "A straight trouser turnback is required")

    u, v = hem[0]-side[-2], hem[-1]-opposite[1]
    require(min(u.imag, v.imag) >= width, "Insufficient straight side support")
    u, v = u/abs(u), v/abs(v)
    for axis, chord in ((u, hem[1]-hem[0]), (v, hem[-1]-hem[-2])):
        require(abs(dot(axis, chord)) <= ANGLE_COS*abs(chord), "Hem corner is not square")
    outer, inner = parallels(hem, width)
    require(all(dot(p-hem[0], -1j*u) <= .0001 and dot(p-hem[-1], 1j*v) <= .0001 and
                p.imag >= max(side[-2].imag, opposite[1].imag) for p in inner),
            "Inner return outside lower panel")
    ring = Walk(points(piece["cut"]))
    require(ring.path[0] == ring.path[-1], "Open CUT")
    # Restrict all measurements to the actual directed lower arc, including
    # one return width above each corner and the two adjacent seam allowances.
    a, b = hem[0] - 1j*right*u, hem[-1] + 1j*left*v
    first, last = a-width*u, b-width*v
    ca, cb = a+width*u, b+width*v
    if not skirt:
        # Intersect the original CUT above the crease, before taking the lower
        # arc. A separate branch crossing this strip invalidates the section.
        level = hem[0].imag - width
        crossings = [p + (q-p)*((level-p.imag)/(q.imag-p.imag)) for p, q in pairwise(ring.path)
                     if min(p.imag, q.imag) <= level < max(p.imag, q.imag)]
        require(len(crossings) == 2, "Ambiguous inner trouser section")
        last, first = sorted(crossings, key=lambda p: p.real)
    run = ring.between(first, last)
    full = run.between(ca, cb)
    seam = full.between(outer[0], outer[-1])
    net_mm, inner_mm = Walk(hem).length, Walk(inner).length
    residuals = [
        run.residual(Walk([a-width*u, ca, *outer[1:-1], cb, b-width*v])),
        seam.residual(Walk(outer)),
        abs(full.length - seam.length - left - right),
        abs((seam.length + inner_mm)/2 - net_mm),
    ]
    row = dict(id=code, widthMm=width, netMm=net_mm, cutMm=seam.length, fullCutMm=full.length,
               innerMm=inner_mm, returnIntervalMm=[-width, width], measuredPathMm=run.length,
               sideAllowanceMm=right, cutToInnerRatio=seam.length/inner_mm)
    if skirt:
        # duzprova.py checks seven stations per side and a guard past each end.
        for base, direction in ((a, u), (b, v)):
            residuals.extend(run.project(base+s*direction)[0] for s in range(-15, 16, 5))
            require(ring.project(base+16*direction)[0] > .5, "Return extends past 15 mm")
        row.update(centerRole="fold" if fold else "back-center", centerAllowanceMm=left,
                   extraMm=max(0, seam.length-inner_mm))
    else:
        y = hem[0].imag
        def reflected(walk):
            return Walk([p.conjugate()+2j*y for p in reversed(walk.path)])
        # Both side strips and the closing horizontal edge are compared after
        # folding. The original full CUT, not the producer's turnback score, is used.
        errors = [run.between(first, a).residual(reflected(run.between(a, ca))),
                  run.between(b, last).residual(reflected(run.between(cb, b))),
                  Walk([last, first]).residual(reflected(full)),
                  abs(max(p.imag for p in ring.path)-y-width)]
        residuals.extend(errors)
        row.update(foldY=y, turnResidualMm=max(errors), inseamAllowanceMm=left, innerSectionMm=abs(first-last))
    worst = max(residuals)
    require(worst <= LIMIT if skirt else worst < LIMIT, f"Hem deviation {worst:g} mm")
    row.update(maxResidualMm=worst)
    return row


def read_job(root, model, size):
    relative = f"EUR-{size}/kalip.json"
    raw = (root / relative).read_bytes()
    data = json.loads(raw)
    require(data["kind"] == model and data["size"] == data["body"]["eur"] == size and
            data["units"] == "mm" and data["productionApproved"] is False and data["physicalFit"] is False,
            "Wrong source, size, units or approval")
    rows = []
    for code in (("D01", "D02") if model == "duzetek" else ("M01", "M02")):
        piece, = [p for p in data["pieces"] if p["id"] == code]
        try:
            rows.append(measure(piece))
        except (ValueError, ArithmeticError) as exc:
            raise ValueError(f"{code} {exc}") from exc
    total = sum(p["netMm"] for p in rows)
    finished = total*2 if model == "duzetek" else total/2
    require(abs(finished-data["finished"]["hemMm"]) < LIMIT, "Finished hem does not match NET")
    job = dict(model=model, size=size, source=relative, sourceSha256=sha256(raw).hexdigest(),
               pieces=rows, finishedHemMm=finished)
    if model == "duzetek":
        job["wholeExtraMm"] = 2*sum(p["extraMm"] for p in rows)
    return job


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skirt", type=Path, required=True)
    parser.add_argument("--pants", type=Path, required=True)
    args = parser.parse_args()
    result = dict(ok=False, scope="NET hem, actual CUT lower arc and local returns in source mm only",
                  criteria={"duzetek": "duzprova.py:24-67,97-109", "olcupantolon": "agprova.py:27-29,109-114"},
                  digitalLimitMm=LIMIT, productionApproved=False, physicalFitVerified=False,
                  allAllowancesVerified=False, jobs=[])
    try:
        for root, model in ((args.skirt, "duzetek"), (args.pants, "olcupantolon")):
            for size in range(32, 63, 2):
                result["jobs"].append(read_job(root, model, size))
        result["ok"] = True
    except (OSError, ValueError, TypeError, KeyError, IndexError, ArithmeticError, StopIteration) as exc:
        message = "Source unreadable" if isinstance(exc, OSError) else str(exc)
        result["error"] = f"{model} EUR {size} {message}"
    print(json.dumps(result, allow_nan=False, separators=(",", ":")))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
