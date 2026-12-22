"""Exercise one or more sets in each of two real, single-size photo jobs.

python -I -B scripts/TestEditedMarkerJourney.py --engine KIT/Sartoria --pants JOB --skirt JOB
"""
import argparse
from copy import deepcopy
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import UUID, uuid5


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from CheckPaperGeometry import UNITS, plot_key, read_contours
from TestFinalCutHandoff import QUANTITIES, match_copy, unique
sys.path.insert(0, str(HERE.parent / "tools/cli-anything-sartoria/tests"))
from test_mobile_sheet_frame import _same_outline, _vertices, check_mobile_pdf


def need(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def stamp(path):
    return sha256(path.read_bytes()).hexdigest()


def snapshot(path):
    return {p.relative_to(path): stamp(p) for p in path.rglob("*") if p.is_file()}


def invoke(engine, job, saved, target, want=True):
    env = {**os.environ, "PYTHONPATH": str(engine / "agent-harness"), "PYTHONNOUSERSITE": "1",
           "PYTHONDONTWRITEBYTECODE": "1"}
    cmd = [(engine / "runtime/python.txt").read_text(encoding="utf-8-sig").strip(),
           "-P", "-B", "-X", "utf8", "-m", "cli_anything.sartoria", "--json",
           "edited-marker", str(job), str(saved), "--out", str(target)]
    p = subprocess.run(cmd, cwd=engine, env=env, capture_output=True, timeout=300)
    answer = json.loads(p.stdout.decode("utf-8"), object_pairs_hook=unique)
    need((p.returncode == 0) == want and answer.get("ok") is want, f"edited-marker: {answer.get('error')}")
    if want:
        need(answer["command"] == "edited-marker" and answer["productionApproved"] is False,
             "Unexpected CLI command or production approval")
        return answer["data"]
    need(not target.exists(), "Rejected edit left an output folder")


def dxf_cuts(path):
    # Only semantic CUT polylines count. Ignore page frame and internal marks.
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    need(len(lines) % 2 == 0, "Incomplete DXF group")
    groups = [(int(k), v.strip()) for k, v in zip(lines[::2], lines[1::2])]
    units = next(i for i, row in enumerate(groups) if row == (9, "$INSUNITS"))
    need(groups[units+1] == (70, "4"), "DXF is not in mm")
    entities = [i for i, (k, _) in enumerate(groups) if k == 0] + [len(groups)]
    cuts = []
    for i, end in zip(entities, entities[1:]):
        entity = groups[i:end]
        if entity[0] != (0, "LWPOLYLINE") or (8, "CUT") not in entity:
            continue
        count = int(next(v for k, v in entity if k == 90))
        pts = list(zip((float(v) for k, v in entity if k == 10),
                       (float(v) for k, v in entity if k == 20), strict=True))
        need(len(pts) == count and int(next(v for k, v in entity if k == 70)) & 1, "Open/invalid DXF CUT")
        cuts.append([*pts, pts[0]] if pts[0] != pts[-1] else pts)
    return cuts


def verify_files(folder, m, engine):
    sys.path.insert(0, str(engine / "runtime/pdf-site"))
    import pymupdf
    pages = m["layouts"]
    with pymupdf.open(folder / "pastal.pdf") as pdf:
        need(len(pdf) == len(pages) and not pdf.is_repaired, "Missing paper PDF sheets")
        for n, (page, layout) in enumerate(zip(pdf, pages, strict=True), 1):
            width, height = layout["widthMm"], layout["lengthMm"]
            mm = 72/25.4
            need(abs(page.rect.width - width*mm) < .03 and abs(page.rect.height - height*mm) < .03,
                 "Paper PDF page is not 1:1")
            drawn = [_vertices(d) for d in page.get_drawings() if d.get("color") is not None]
            paths, plot = read_contours((folder / f"pastal-{n:02}.plt").read_bytes(), width, height)
            need(layout["plotUnitsPerMm"] == UNITS and layout["paths"] == paths, "PLT units or path count")
            vectors = dxf_cuts(folder / f"pastal-{n:02}.dxf")
            for p in layout["pieces"]:
                cut = p["cut"]
                need(sum(_same_outline(s, [(x*mm, y*mm) for x, y in cut]) for s in drawn if s) == 1,
                     f"{p['code']} paper PDF differs from edited CUT")
                key = plot_key(cut, height)
                need(plot[key] == 1, f"{p['code']} PLT differs from edited CUT")
                plot[key] -= 1
                expected = [(x, height-y) for x, y in cut]
                found = [i for i, points in enumerate(vectors) if _same_outline(points, expected)]
                need(len(found) == 1, f"{p['code']} DXF differs from edited CUT")
                vectors.pop(found[0])
            need(not vectors and not +plot, "Extra DXF CUT or closed PLT contours")
    mobile = check_mobile_pdf((folder/"telefon.pdf").read_bytes(), m)
    need(len(mobile) == len(pages) and all(s["scale"] < 72/25.4 for s in mobile), "Phone sheet scope/scale")


def inventory(job, templates):
    """Bind every member to the correct CAD template, copy index and set, independently of ordering."""
    qty = QUANTITIES[job["model"]]
    sets = job["sets"]
    need(type(sets) is int and 1 <= sets <= 10 and templates.keys() == qty.keys(),
         "Unsupported set count or source templates")
    expected = {(code, copy, group) for code, count in qty.items()
                for group in range(1, sets+1) for copy in range(1, count+1)}
    rows = unique(((p["code"], p["copy"], p["set"]), p) for page in job["layouts"] for p in page["pieces"])
    need(rows.keys() == expected and job["quantity"] == len(expected) and
         len({p["copyId"] for p in rows.values()}) == len(expected), "Missing, repeated or extra set member")
    for (code, copy, group), p in rows.items():
        template = templates[code]
        source_id = template["Id"]
        instance = uuid5(UUID(source_id), f"copy/{copy-1}")
        need(type(group) is int and type(copy) is int and template["Metadata"]["Quantity"] == qty[code]
             and p["sourceId"] == source_id and p["copyId"] == str(uuid5(instance, str(group)))
             and p["mirror"] is (copy == 2), f"{code} copy {copy} set {group}: wrong source, ID or mirror")
    return rows


def journey(engine, source, work, model, code):
    source = source.resolve(strict=True)
    before = snapshot(source)
    job = read(source / "marker.json")
    need(job["model"] == model, f"Wrong {model} test job")
    cad = read(source / "review.tcad")
    templates = unique((p["Name"].split()[0], p) for p in cad[1]["Pieces"] if p["Closed"])
    original = inventory(job, templates)
    piece = templates[code]
    notch = piece["Notches"][0]
    i = notch["VertexIndex"]
    tip = piece["Points"][i]
    need(tip == notch["Position"], "Original CAD notch is already off the CUT")
    # Deepen an existing V by 0.5 mm on its original axis; keep both mouth ends fixed.
    a, b = (piece["Points"][j % len(piece["Points"])] for j in (i-1, i+1))
    axis = complex(tip["X"]-(a["X"]+b["X"])/2, tip["Y"]-(a["Y"]+b["Y"])/2)
    need(abs(axis) > .5, "Notch V of insufficient depth")
    shift = .5 * axis/abs(axis)
    tip["X"] += shift.real
    tip["Y"] += shift.imag
    saved = work / "edited.tcad"
    def write():
        saved.write_text(json.dumps(cad, ensure_ascii=False), encoding="utf-8")
    notch["Position"] = dict(tip)
    write()
    saved_sha = stamp(saved)
    target = work / "new"
    answer = invoke(engine, source, saved, target)
    marker = target / "edited-marker.json"
    m = read(marker)
    need(answer["markerSha256"] == stamp(marker), "CLI receipt did not identify these manifest bytes")
    for record in (job, m, answer):
        need(record["productionApproved"] is False and record["deviceSent"] is False,
             "Unexpected approval or device delivery")
    for record in (m, answer):
        need(record["editedCadSha256"] == saved_sha and record["sourceMarkerSha256"] == before[Path("marker.json")],
             "Output not bound to the original job and saved edit")
    need(Path(answer["folder"]).resolve() == target and Path(answer["marker"]).resolve() == marker and
         m["kind"] == "edited-marker" and m["schema"] == 1 and m["model"] == model and
         all(m[k] == job[k] for k in ("size", "sets", "widthMm")) and
         job["physicalFit"] is False and m["physicalFit"] is False and stamp(target/"saved.tcad") == saved_sha,
         "Edited output identity, CAD or production status")
    exported = {"saved.tcad", "pastal.pdf", "telefon.pdf"} | {
        f"pastal-{n:02}.{ext}" for n in range(1,len(m["layouts"])+1) for ext in ("dxf","plt")}
    need(exported <= m["files"].keys() and all(m["files"][name] == stamp(target/name) for name in exported),
         "Missing published file or digest")
    actual = inventory(m, templates)
    need(actual.keys() == original.keys(), "Missing or extra template copy")
    for ident, p in actual.items():
        src = templates[p["code"]]
        old = original[ident]
        need(p["method"] == old["method"] and p["mirror"] is old["mirror"] and
             p["material"] == old["material"] and len(p["fold"]) == len(old["fold"]),
             "Changed cutting method, fold, material or mirror")
        if old["fold"]:
            a, b = (complex(*v) for v in old["grain"])
            c, d = (complex(*v) for v in p["grain"])
            for prior, current in zip(old["fold"], p["fold"], strict=True):
                need(abs(c+(d-c)*(complex(*prior)-a)/(b-a)-complex(*current)) < 1e-6,
                     "Fold line moved relative to grain")
        match_copy(p, src, [complex(q["X"], q["Y"]) for q in src["Points"]], 1e-6)
    checks = unique((c["id"], c["status"]) for c in m["quality"]["checks"])
    need(set(checks) == {c["id"] for c in job["quality"]["checks"]} and len(checks) == 13 and
         all(checks[k] in ("blocked","not_run") for k in
             ("design","fabric-ease","seams-notches","closure","allowance","all-sizes","fit","plotter"))
         and m["quality"]["productionApproved"] is False
         and all(checks[k] == "pass" for k in ("inventory", "labels", "export")),
         "Prior construction or fit approval was copied")
    verify_files(target, m, engine)
    # Retain both the successful output and the old job after a bad edit.
    after = snapshot(target)
    bad = work / "bad.tcad"
    invalid = deepcopy(cad)
    altered = next(p for p in invalid[1]["Pieces"] if p["Id"] == piece["Id"])
    altered["Notches"][0]["Position"]["X"] += 2
    bad.write_text(json.dumps(invalid), encoding="utf-8")
    invoke(engine, source, bad, work / "invalid", want=False)
    need(snapshot(source) == before and snapshot(target) == after and stamp(saved) == saved_sha, "Input or prior output changed")
    return dict(model=model, size=m["size"], sets=m["sets"], copies=len(actual), sheets=len(m["layouts"]),
                distinctCopyIds=len({p["copyId"] for p in actual.values()}),
                mirroredCopies=sum(p["mirror"] for p in actual.values()), markerSha256=stamp(marker),
                physicalFit=False, deviceSent=False, productionApproved=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("engine", "skirt", "pants"):
        parser.add_argument("--"+key, required=True, type=Path)
    parser.add_argument("--report-directory", type=Path, help="Retain the tested outputs in a new local directory")
    args = parser.parse_args()
    from contextlib import nullcontext
    if args.report_directory:
        args.report_directory.mkdir(parents=False, exist_ok=False)
    with (nullcontext(args.report_directory.resolve()) if args.report_directory else TemporaryDirectory(prefix="edited-marker-test-")) as tmp:
        results = []
        for model, code, job in (("olcupantolon","M01",args.pants), ("duzetek","D02",args.skirt)):
            directory = Path(tmp) / model
            directory.mkdir()
            results.append(journey(args.engine.resolve(), job, directory, model, code))
        print(json.dumps({"jobs": results, "productionApproved": False}))
