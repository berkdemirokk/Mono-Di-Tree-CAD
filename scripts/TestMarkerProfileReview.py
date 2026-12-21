"""Black-box file-only profile comparison using four released EUR 36 plot pages."""
import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/MarkerProfileReview.py"
TEMPLATE = ROOT / "docs/audit-2026-10-31/DEVICE_PROFILE_TEMPLATE.json"
JOBS = ROOT / "work/photo-journey"
FLAGS = ("deviceQualified", "deviceSent", "physicalSendEnabled", "productionApproved")
READY = dict(formats=["HPGL"], unitsPerMillimeter=40, mediaWidthMm=1500, maximumJobLengthMm=1316)
HORIZONTAL = b"PU720,720;PD4720,720;PU;"
VERTICAL = b"PU720,4720;PD720,720;PU;"


def require(value, reason):
    if not value:
        raise AssertionError(reason)


def write(path, data):
    path.write_bytes(json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8"))


def fixture(source, target, model):
    """Copy just marker.json and its two plot pages, never photos, drivers or device settings."""
    target.mkdir()
    raw = (source / "marker.json").read_bytes()
    job = json.loads(raw)
    require((job["model"], job["size"], job["status"]) == (model, 36, "paper_review"), source)
    require(len(job["layouts"]) == 2, f"{source} expected two pages")
    (target / "marker.json").write_bytes(raw)
    rows = []
    for page, layout in enumerate(job["layouts"], 1):
        name = f"pastal-{page:02}.plt"
        require(layout["plt"] == name and layout["plotUnitsPerMm"] == 40, name)
        plot = (source / name).read_bytes()
        require(sha256(plot).hexdigest() == layout["pltSha256"], f"{name} archive hash changed")
        require(plot.count(HORIZONTAL) == plot.count(VERTICAL) == 1, f"{name} missing ruler")
        (target / name).write_bytes(plot)
        xs, ys = zip(*[(int(x), int(y)) for x, y in re.findall(rb"P[UD](\d+),(\d+);", plot)])
        rows.append(dict(model=model, size=36, page=page, material=layout["material"],
                         widthMm=layout["widthMm"], lengthMm=layout["lengthMm"],
                         format="HPGL", unitsPerMillimeter=40, pltSha256=layout["pltSha256"],
                         paths=plot.count(b";PU;"), rulerMm=[100, 100],
                         boundsUnits=[min(xs), min(ys), max(xs), max(ys)]))
    return rows


def run(profile, jobs, case, *, invalid=False):
    args = [sys.executable, "-I", "-B", str(SCRIPT), "--profile", str(profile)]
    for job in jobs:
        args.extend(["--job", str(job)])
    result = subprocess.run(args, capture_output=True, timeout=30)
    try:
        report = json.loads(result.stdout)
    except ValueError as exc:
        raise AssertionError(f"{case} no JSON, exit {result.returncode}, {result.stderr[:240]!r}") from exc
    require((result.returncode != 0) == invalid and report["ok"] is (not invalid),
            f"{case} unexpected exit {result.returncode}: {result.stdout[:240]!r}")
    for key in FLAGS:
        require(report[key] is False, f"{case} unsupported {key}")
    if invalid:
        require(report.get("status") != "matches", f"{case} reported a match")
    return report


def compare(template, root, jobs, expected):
    profile = root / "unknown.json"
    profile.write_bytes(template)
    raw = json.loads(template)
    require(raw["physicalSendEnabled"] is False, "The fixture must be offline")
    cases = [
        ("template", None, "unknown", ["unknown"] * 4),
        ("inclusive limits", {}, "matches", ["matches"] * 4),
        ("narrow", {"mediaWidthMm": 1499}, "mismatch", ["mismatch"] * 4),
        ("short", {"maximumJobLengthMm": 935}, "mismatch", ["mismatch", "mismatch", "matches", "mismatch"]),
        ("other units", {"unitsPerMillimeter": 20}, "mismatch", ["mismatch"] * 4),
        ("other format", {"formats": ["DXF"]}, "mismatch", ["mismatch"] * 4),
        ("partial conflict", {"unitsPerMillimeter": None, "mediaWidthMm": 1499},
         "mismatch", ["mismatch"] * 4),
    ]
    for field in READY:
        cases.append((f"unknown {field}", {field: [] if field == "formats" else None},
                      "unknown", ["unknown"] * 4))
    for case, changes, status, statuses in cases:
        if changes is not None:
            profile = root / "synthetic.json"
            trial = deepcopy(raw)
            trial["capabilities"].update({**READY, **changes})
            write(profile, trial)
        before = profile.read_bytes()
        result = run(profile, jobs, case)
        require(profile.read_bytes() == before, f"{case} modified profile")
        require(result["status"] == status and len(result["pages"]) == len(expected), case)
        if case == "inclusive limits":
            single = run(profile, jobs[-1:], "single job")
            require(single["status"] == "matches" and
                    [page["pltSha256"] for page in single["pages"]] ==
                    [p["pltSha256"] for p in expected[-2:]], "single job page order")
        for page, row, wanted in zip(result["pages"], expected, statuses, strict=True):
            for key, value in row.items():
                require(page[key] == value, f"{case} {row['model']} page {row['page']} {key}")
            require(page["status"] == wanted, f"{case} {row['model']} page {row['page']} decision")
            for key in READY:
                state = "matches"
                if changes is None or (key in changes and not changes[key]):
                    state = "unknown"
                elif key in changes:
                    state = ("matches" if key == "maximumJobLengthMm" and row["lengthMm"] <= changes[key]
                             else "mismatch")
                require(page["checks"][key] == state, f"{case} {row['page']} {key} decision")
    return len(cases) + 1


def corruptions(root, jobs):
    # Only the last page of the last job is changed. A first-page shortcut must fail.
    folder = jobs[-1]
    path, marker = folder / "pastal-02.plt", folder / "marker.json"
    plot, original = path.read_bytes(), marker.read_bytes()
    cases = [
        ("missing plot", None),
        ("stale hash", plot.replace(b"PU560,", b"PU561,", 1)),
        ("out of bounds", plot.replace(b"PU560,", b"PU60001,", 1)),
        ("relative mode", plot.replace(b";PA;", b";PR;", 1)),
        ("short horizontal ruler", plot.replace(HORIZONTAL, HORIZONTAL.replace(b"4720", b"4680"))),
        ("short vertical ruler", plot.replace(VERTICAL, VERTICAL.replace(b"4720", b"4680"))),
    ]
    profile = root / "complete.json"
    trial = json.loads((root / "unknown.json").read_bytes())
    trial["capabilities"].update(READY)
    write(profile, trial)
    for case, changed in cases:
        if changed is None:
            path.unlink()
        else:
            require(changed != plot, f"{case} mutation failed")
            path.write_bytes(changed)
            if case != "stale hash":
                job = json.loads(original)
                job["layouts"][-1]["pltSha256"] = sha256(changed).hexdigest()
                write(marker, job)
        run(profile, jobs, case, invalid=True)
        path.write_bytes(plot)
        marker.write_bytes(original)
    fields = ("pltSha256", "widthMm", "lengthMm", "plotUnitsPerMm")
    for key in fields:
        job = json.loads(original)
        del job["layouts"][-1][key]
        write(marker, job)
        run(profile, jobs, f"missing {key}", invalid=True)
    marker.write_bytes(original)
    return len(cases) + len(fields)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pants", type=Path, default=JOBS / "teslim20-pantolon/EUR-36")
    parser.add_argument("--skirt", type=Path, default=JOBS / "teslim20-etek/EUR-36")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="plot-profile-") as temp:
        root = Path(temp)
        jobs = [root / "Pantolon 36", root / "Etek 36"]
        pages = fixture(args.pants, jobs[0], "olcupantolon") + fixture(args.skirt, jobs[1], "duzetek")
        require([p["lengthMm"] for p in pages] == [1316, 941, 841, 936], "Unexpected EUR 36 pages")
        initial = {p: p.read_bytes() for d in jobs for p in d.iterdir()}
        comparisons = compare(TEMPLATE.read_bytes(), root, jobs, pages)
        rejected = corruptions(root, jobs)
        require(initial == {p: p.read_bytes() for d in jobs for p in d.iterdir()}, "Job files changed")
    print(json.dumps(dict(ok=True, pages=len(pages), comparisons=comparisons, rejected=rejected,
                          deviceSent=False, productionApproved=False)))


if __name__ == "__main__":
    main()
