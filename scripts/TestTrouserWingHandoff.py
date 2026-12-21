"""Read back trouser dart wings from Numune.zip. Run with a handoff directory.

--self-test exercises rejected records in memory using that archive's EUR 36 CUT.
"""
import argparse
from collections import Counter
from copy import deepcopy
from hashlib import file_digest
import json
import math
from pathlib import Path
from uuid import UUID, uuid5
from zipfile import ZipFile, BadZipFile


SIZES = list(range(32, 63, 2))
PRESS = {"M01": "ön orta", "M02": "arka orta"}
WINGS = ("centreWing", "sideWing")
METRICS = ("wingToWaistMm", "waistToWingMm")
EPS = 1e-7  # calculation/read-back agreement in mm, not a garment tolerance


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"Yinelenen anahtar {key}")
        result[key] = value
    return result


def number(v):
    require(type(v) in (int, float) and math.isfinite(v), "Sayısal kanat kaydı geçersiz")
    return v


def point(pair):
    x, y = pair
    return complex(number(x), number(y))


def cross(a, b):
    return (a.conjugate() * b).imag


def hit(ring, apex, ray, beyond):
    hits = []
    for i, (a, b) in enumerate(zip(ring, ring[1:])):
        edge = b - a
        det = cross(ray, edge)
        if abs(det) < 1e-12:
            continue
        distance = cross(a - apex, edge) / det
        fraction = cross(a - apex, ray) / det
        if distance > beyond and -1e-10 <= fraction <= 1+1e-10:
            hits.append((distance, i + min(1, max(0, fraction))))
    require(hits, "Pens ışını CUT'a ulaşmadı")
    distance, station = min(hits)
    return station % (len(ring)-1), apex + distance * ray


def arc(ring, start, end):
    i, a = start
    j, b = end
    n = len(ring)-1
    if j <= i:
        j += n
    return [a, *(ring[k % n] for k in range(math.floor(i)+1, math.ceil(j))), b]


def closest(q, path):
    candidates = []
    for i, (a, b) in enumerate(zip(path, path[1:])):
        v = b - a
        if v == 0:
            continue
        t = min(1, max(0, ((q-a)/v).real))
        p = a + t*v
        candidates.append((abs(q-p), i, p))
    require(candidates, "Ölçülebilir kanat kenarı bulunamadı")
    return min(candidates, key=lambda row: row[:2])


def measure(placed):
    ring = [point(p) for p in placed["cut"]]
    require(len(ring) >= 4 and ring[0] == ring[-1], "Açık CUT")
    mark, = [m for m in placed["marks"] if m["role"] == "dart"]
    require(mark.get("plot", True) is True and mark.get("copyScope") is None,
            "Her kesim kopyasında çizilecek pens işareti gerekli")
    a, apex, b = map(point, mark["path"])
    left, right = (a-apex)/abs(a-apex), (b-apex)/abs(b-apex)
    mid = (left+right)/abs(left+right)
    first, cap, last = [hit(ring, apex, ray, beyond) for ray, beyond in
                        ((left, abs(a-apex)), (mid, 0), (right, abs(b-apex)))]
    n = len(ring)-1
    require(0 < (cap[0]-first[0]) % n < (last[0]-first[0]) % n, "CUT üzerinde ters pens sırası")
    adjacent = arc(ring, last, first)
    result = dict(centreMouth=first[1], cap=cap[1], sideMouth=last[1])
    for name, axis, away, sector in (
            ("centreWing", left, adjacent[::-1], arc(ring, first, cap)),
            ("sideWing", right, adjacent, arc(ring, cap, last)[::-1])):
        reflected = [apex + axis * ((p-apex)/axis).conjugate() for p in sector]
        _, i, projected = closest(reflected[-1], away)
        waist = [*away[:i+1], projected]
        result[name] = {METRICS[0]: max(closest(p, waist)[0] for p in reflected),
                        METRICS[1]: max(closest(p, reflected)[0] for p in waist)}
    return result


def folded(job):
    row, = [r for r in job["quality"]["checks"] if r["id"] == "closure"]
    evidence = row["evidence"]["foldedWaist"]
    require(row["status"] == "blocked" and evidence["closedCutVerified"] is False and
            evidence["physicalFit"] is False and job["productionApproved"] is False and
            job["physicalFit"] is False, "Pens ölçümüne onay verilmiş")
    return evidence


def check_dart_placement(cut, dart, placed):
    def xy(p):
        return point((p["X"], p["Y"]))

    a, b = (xy(cut["Grainline"][key]) for key in ("Start", "End"))
    u, v = map(point, placed["grain"])
    require(abs(b-a) > 0 and abs(abs(v-u) - abs(b-a)) <= EPS, "CAD ve pafta iplik doğrultusu")
    mark, = [m for m in placed["marks"] if m["role"] == "dart"]
    for q, result in zip(dart["Points"], mark["path"], strict=True):
        local = (xy(q)-a) / (b-a)
        expected = u + (v-u) * (local.conjugate() if placed["mirror"] else local)
        require(abs(point(result)-expected) <= EPS, "CAD pens ayakları veya tepe pafta kopyasına ait değil")


def inspect(job, cad, size):
    require(job["model"] == "olcupantolon" and job["size"] == size and job["sets"] == 1,
            "Teslimde pantolon beden kimliği farklı")
    evidence = folded(job)
    require("copies" in evidence, "Fiziksel pens kopyalarının kanat ölçü kaydı eksik")
    templates = unique((r["piece"], r) for r in evidence["darts"])
    proofs = unique((r["copyId"], r) for r in evidence["copies"])
    actual = unique((p["copyId"], p) for sheet in job["layouts"] for p in sheet["pieces"] if p["code"] in PRESS)
    require(templates.keys() == PRESS.keys() and actual.keys() == proofs.keys() and len(actual) == 4,
            "Pens kopyaları eksik veya yanlış kimliğe bağlı")
    copies = Counter((p["code"], p["copy"]) for p in actual.values())
    require(copies == Counter((code, i) for code in PRESS for i in (1, 2)), "Pens seti veya kopya adedi")
    sources = unique((p["Name"].split()[0], p) for p in cad[1]["Pieces"] if p["Closed"])
    marks = unique((p["Name"].split()[0], p) for p in cad[1]["Pieces"] if p["Name"].endswith(" · dart"))
    for guid, p in actual.items():
        code, i = p["code"], p["copy"]
        r, template = proofs[guid], templates[code]
        expected_guid = uuid5(uuid5(UUID(sources[code]["Id"]), f"copy/{i-1}"), "1")
        require(all(type(n) is int for n in (i, p["set"], r["copy"], r["set"])) and
                p["sourceId"] == sources[code]["Id"] and str(expected_guid) == guid and
                p["set"] == r["set"] == 1 and r["piece"] == code and r["copy"] == i and
                r["mirror"] is p["mirror"] and p["mirror"] is (i == 2) and
                template["id"] == r["id"] == "BEL-PENS" and r["pressTo"] == PRESS[code],
                f"{code}/{i} şablon, pens kimliği veya ayna farklı")
        check_dart_placement(sources[code], marks[code], p)
        measured = measure(p)
        obs = r["cutObservation"]
        require(obs["acceptanceToleranceMm"] is None and template["cutObservation"]["acceptanceToleranceMm"] is None,
                "Kaynakta olmayan kabul toleransı")
        for end in ("centreMouth", "cap", "sideMouth"):
            require(abs(point(obs[end]) - measured[end]) <= EPS, f"{code}/{i} CUT konumu {end}")
        for wing in WINGS:
            for metric, value in measured[wing].items():
                for observed in (obs, template["cutObservation"]):
                    require(abs(number(observed[wing][metric])-value) <= EPS,
                            f"{code}/{i}/{wing} yeniden ölçüm farklı {metric}")
            yield dict(size=size, piece=code, copy=i, mirror=p["mirror"], wing=wing, **measured[wing])


def read(z, name):
    return json.loads(z.read(name), object_pairs_hook=unique)


def run(folder, self_test=False):
    archive = folder / "Numune.zip"
    rows = []
    with archive.open("rb") as stream, ZipFile(stream) as z:
        names = Counter(z.namelist())
        expected = {f"Pantolon/EUR-{size}/marker.json" for size in SIZES}
        require({n for n in names if n.startswith("Pantolon/") and n.endswith("/marker.json")} == expected,
                "Pantolon arşivinde EUR 32–62 seri kapsamı farklı")
        for size in SIZES:
            prefix = f"Pantolon/EUR-{size}/"
            marker, tcad = prefix+"marker.json", prefix+"review.tcad"
            require(names[marker] == names[tcad] == 1, f"EUR {size} eksik veya çift kayıt")
            job, cad = read(z, marker), read(z, tcad)
            if self_test and size == 36:
                return {"negativeCasesRejected": negative_checks(job, cad)}
            if not self_test:
                rows.extend(inspect(job, cad, size))
        stream.seek(0)
        sha = file_digest(stream, "sha256").hexdigest()
    require(len(rows) == 128, "Seride 128 kanat bulunamadı")
    maxima = {name: max(rows, key=lambda r: r[name]) for name in METRICS}
    return dict(sizes=SIZES, copies=64, wings=len(rows), maxWingToWaistMm=maxima[METRICS[0]][METRICS[0]],
                maxWaistToWingMm=maxima[METRICS[1]][METRICS[1]], maxima=maxima, archiveSha256=sha,
                acceptanceToleranceMm=None, physicalFitVerified=False, productionApproved=False)


def negative_checks(job, cad):
    """Build known observations only in memory; this is not acceptance of a historical handoff."""
    proof = folded(job)
    proof["copies"] = []
    for p in (p for sheet in job["layouts"] for p in sheet["pieces"] if p["code"] in PRESS):
        measured = measure(p)
        obs = {k: [v.real, v.imag] if isinstance(v, complex) else v for k, v in measured.items()}
        obs["acceptanceToleranceMm"] = None
        template, = [r for r in proof["darts"] if r["piece"] == p["code"]]
        template["cutObservation"].update({w: measured[w] for w in WINGS})
        proof["copies"].append(dict(piece=p["code"], id="BEL-PENS", pressTo=PRESS[p["code"]],
                                    **{k: p[k] for k in ("copyId", "set", "copy", "mirror")}, cutObservation=obs))
    list(inspect(job, cad, 36))
    cases = ("id", "mirror", "missing", "metric", "hidden", "scoped", "cut")
    for case in cases:
        broken = deepcopy(job)
        copies = folded(broken)["copies"]
        target = next(r for r in copies if r["piece"] == "M02" and r["copy"] == 1)
        if case == "id":
            target["copyId"] = "00000000-0000-0000-0000-000000000000"
        elif case == "mirror":
            target["mirror"] = True
        elif case == "missing":
            del target["cutObservation"]["centreWing"]
        elif case == "metric":
            target["cutObservation"]["centreWing"][METRICS[0]] += 0.25
        else:
            placed = next(p for s in broken["layouts"] for p in s["pieces"] if p["copyId"] == target["copyId"])
            if case in ("hidden", "scoped"):
                mark, = [m for m in placed["marks"] if m["role"] == "dart"]
                if case == "hidden":
                    mark["plot"] = False
                else:
                    mark["copyScope"] = "wearer-left-only"
            else:
                placed["cut"][10][1] += 1.0
                delta = measure(placed)["centreWing"][METRICS[0]] - target["cutObservation"]["centreWing"][METRICS[0]]
                require(abs(delta) > 0.1, "Negatif geometri örneği kanat ölçüsünü değiştirmedi")
        try:
            list(inspect(broken, cad, 36))
        except (ValueError, KeyError):
            continue
        raise ValueError(f"Bozuk örnek kabul edildi: {case}")
    return len(cases)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("handoff", type=Path)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.handoff, args.self_test), ensure_ascii=False, allow_nan=False))
    except (ValueError, OSError, BadZipFile, TypeError, KeyError, ArithmeticError, IndexError) as exc:
        parser.exit(1, f"Pantolon pens kanatları doğrulanamadı. {exc}\n")
