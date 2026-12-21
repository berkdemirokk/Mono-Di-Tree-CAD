"""Offline black-box acceptance for the 32 released basic skirt and trouser jobs."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve().parent
SERIES = HERE.parent / "work" / "photo-journey"
SIZES = range(32, 63, 2)
CODES = {"duzetek": ("D01", "D02"), "olcupantolon": ("M01", "M02")}


def require(condition, detail):
    if not condition:
        raise AssertionError(detail)


def near(value, expected, name):
    # Precision of the digital measurement, not a manufacturing tolerance.
    require(type(value) in (float, int) and math.isclose(value, expected, rel_tol=0, abs_tol=1e-6),
            f"{name}: expected {expected!r}, got {value!r}")


def contour(piece, hem):
    # Isolate the bottom run by ordinate, independent of perimeter indexing and size.
    low = min(q[1] for q in hem) - 1
    run = [q for q in piece["cut"] if q[1] > low]
    for path, segment in ((piece["net"], hem), (piece["cut"], run)):
        require(len(segment) >= 2 and any(path[i:i + len(segment)] == segment
                                          for i in range(len(path) - len(segment) + 1)),
                f"{piece['id']} missing directed hem")
    return run


def measure(piece):
    code = piece["id"]
    edges = {e["id"]: e for e in piece["edges"]}
    skirt = code.startswith("D")
    hem = edges["etek" if skirt else "hem"]
    net = hem["points"]
    cut = contour(piece, net)
    width = 15 if skirt else 30
    near(hem["sa"], width, code)
    net_length = sum(map(math.dist, net, net[1:]))
    result = dict(widthMm=width, netMm=net_length, maxResidualMm=0)
    if skirt:
        fold = code == "D01"
        center = 0 if fold else 20
        require(edges["orta"]["fold"] is fold, f"{code} center role")
        near(edges["orta"]["sa"], center, code)
        require(len(cut) == len(net) > 2, f"{code} incomplete curved CUT")
        # Project both ends of each actual CUT segment onto the local NET normal.
        # The reflected inner parallel has the opposite signed offset.
        for i, (a, b) in enumerate(zip(net, net[1:])):
            dx, dy = b[0] - a[0], b[1] - a[1]
            for x, y in cut[i:i + 2]:
                distance = ((x - a[0]) * dy - (y - a[1]) * dx) / math.dist(a, b)
                near(distance, width, f"{code} segment {i}")
        # The CUT includes a side return and (back only) the center-back allowance.
        for a, b, q, extension in ((net[0], net[1], cut[0], 12),
                                    (net[-1], net[-2], cut[-1], center)):
            along = sum((a[k] - q[k]) * (b[k] - a[k]) for k in (0, 1)) / math.dist(a, b)
            near(along, extension, f"{code} return")
        outer = sum(map(math.dist, cut, cut[1:])) - 12 - center
        inner = 2 * net_length - outer
        result.update(cutMm=outer, innerMm=inner, extraMm=outer - inner,
                      centerRole="fold" if fold else "back-center", centerAllowanceMm=center)
    else:
        require(hem["turnback"] is True and len(net) == 2 and len(cut) == 4, f"{code} turnback")
        (x1, y), (x2, end_y) = net
        near(y, end_y, code)
        expected = [(x1 + 10, y), (x1 + 10, y + width), (x2 - 10, y + width), (x2 - 10, y)]
        for q, target in zip(cut, expected):
            near(math.dist(q, target), 0, f"{code} turned corner")
        # After folding, both lower CUT corners must meet the existing side contours.
        inside = y - width
        path = piece["cut"]
        crossings = sorted(ax + (bx - ax) * (inside - ay) / (by - ay)
                           for (ax, ay), (bx, by) in zip(path, path[1:] + path[:1])
                           if min(ay, by) <= inside < max(ay, by))
        require(len(crossings) == 2, f"{code} missing inner section")
        near(crossings[0], cut[2][0], f"{code} inside inseam")
        near(crossings[1], cut[1][0], f"{code} inside side seam")
        full = math.dist(cut[1], cut[2])
        result.update(foldY=y, cutMm=full - 20, fullCutMm=full)
    return result


def originals(roots):
    evidence = {}
    for model, root in roots.items():
        for size in SIZES:
            path = root / f"EUR-{size}" / "kalip.json"
            raw = path.read_bytes()
            job = json.loads(raw)
            require((job["kind"], job["size"], job["units"]) == (model, size, "mm")
                    and job["physicalFit"] is False and job["productionApproved"] is False,
                    f"{path} source identity or approval")
            pieces = [p for p in job["pieces"] if p["id"] in CODES[model]]
            require(sorted(p["id"] for p in pieces) == list(CODES[model]), f"{path} source pieces")
            evidence[model, size] = (path, hashlib.sha256(raw).hexdigest(),
                                     {p["id"]: measure(p) for p in pieces})
    return evidence


def invoke(roots, case, valid):
    command = [sys.executable, "-B", "-X", "utf8", str(HERE / "HemEvidence.py"),
               "--skirt", str(roots["duzetek"]), "--pants", str(roots["olcupantolon"])]
    proc = subprocess.run(command, capture_output=True, timeout=60)
    try:
        result = json.loads(proc.stdout)
    except ValueError as exc:
        raise AssertionError(f"{case}: no JSON response, exit {proc.returncode}, "
                             f"{proc.stderr[:280]!r}") from exc
    require((proc.returncode == 0) == valid and result["ok"] is valid,
            f"{case}: unexpected exit {proc.returncode}, {proc.stdout[:240]!r}")
    return result


def check_report(report, evidence):
    for key in ("productionApproved", "physicalFitVerified", "allAllowancesVerified"):
        require(report[key] is False, f"unsupported claim {key}")
    pending = dict(evidence)
    for job in report["jobs"]:
        key = job["model"], job["size"]
        require(key in pending, f"unknown or repeated job {key}")
        _, digest, expected = pending.pop(key)
        require(job["sourceSha256"] == digest, f"{key} wrong source")
        require(sorted(p["id"] for p in job["pieces"]) == sorted(expected), f"{key} wrong pieces")
        for p in job["pieces"]:
            for name, value in expected[p["id"]].items():
                label = f"{key} {p['id']} {name}"
                if isinstance(value, str):
                    require(p[name] == value, label)
                else:
                    near(p[name], value, label)
    require(not pending, f"missing jobs {list(pending)}")


def corruptions(evidence):
    with tempfile.TemporaryDirectory(prefix="hem-test-") as folder:
        roots = {model: Path(folder) / model for model in CODES}
        for (model, size), (source, _, _) in evidence.items():
            dest = roots[model] / f"EUR-{size}" / "kalip.json"
            dest.parent.mkdir(parents=True)
            dest.write_bytes(source.read_bytes())
        # Establish that the isolated copies alone pass before changing one fact at a time.
        check_report(invoke(roots, "isolated baseline", True), evidence)
        for model, size, code, case in (("duzetek", 36, "D01", "curved CUT"),
                                        ("olcupantolon", 62, "M02", "trouser CUT"),
                                        ("olcupantolon", 32, "M01", "inner trouser CUT"),
                                        ("duzetek", 32, "D02", "back center marked fold"),
                                        ("olcupantolon", 36, "M01", "missing source")):
            path = roots[model] / f"EUR-{size}" / "kalip.json"
            data = path.read_bytes()
            doc = json.loads(data)
            part = next(p for p in doc["pieces"] if p["id"] == code)
            if case == "missing source":
                path.unlink()
            else:
                edges = {e["id"]: e for e in part["edges"]}
                if code == "D02":
                    edges["orta"]["fold"] = True
                else:
                    run = contour(part, edges["etek" if code == "D01" else "hem"]["points"])
                    if code == "M01":
                        part["cut"][part["cut"].index(run[0]) - 1][0] += 3
                    else:
                        run[len(run) // 2][1] += 3
                path.write_text(json.dumps(doc, ensure_ascii=False, allow_nan=False), encoding="utf-8")
            invoke(roots, case, False)
            path.write_bytes(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skirt", type=Path, default=SERIES / "teslim20-etek")
    parser.add_argument("--pants", type=Path, default=SERIES / "teslim20-pantolon")
    args = parser.parse_args()
    roots = {"duzetek": args.skirt.resolve(), "olcupantolon": args.pants.resolve()}
    evidence = originals(roots)
    try:
        check_report(invoke(roots, "released jobs", True), evidence)
        corruptions(evidence)
    finally:
        for path, digest, _ in evidence.values():
            require(hashlib.sha256(path.read_bytes()).hexdigest() == digest, f"changed source {path}")
    print(json.dumps(dict(ok=True, jobs=len(evidence), templates=sum(len(p) for _, _, p in evidence.values()),
                          rejected=5, originalSourcesUnchanged=True)))


if __name__ == "__main__":
    main()
