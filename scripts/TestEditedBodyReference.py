"""Verify the reference body, not a finished garment, in real edited D/M jobs.

python -I -B scripts/TestEditedBodyReference.py --engine KIT/Sartoria \
    --skirt SKIRT_SERIES --pants TROUSER_SERIES [--report-directory NEW_FOLDER]
"""
import argparse
from collections import Counter
from contextlib import nullcontext
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
from TestEditedMarkerJourney import invoke, need, read, snapshot, stamp, unique


TABLE = "NEW_MODEL_BODY_STANDARD.json"
CHECKS = set("design body fabric-ease closure seams-notches fold allowance all-sizes "
             "inventory labels export plotter fit".split())


def edited_copy(job, code, output):
    cad = read(job / "review.tcad")
    panel, = [p for p in cad[1]["Pieces"] if p["Closed"] and p["Name"].split()[0] == code]
    notch = panel["Notches"][0]
    i = notch["VertexIndex"]
    a, tip, b = panel["Points"][i-1:i+2]
    need(tip == notch["Position"], "Unbound original notch")
    # Deepen one real V without changing its material, identity or copy count.
    for key in ("X", "Y"):
        tip[key] += .04*(tip[key]-(a[key]+b[key])/2)
    notch["Position"] = tip.copy()
    output.write_text(json.dumps(cad, ensure_ascii=False), encoding="utf-8")
    return cad


def verify(marker, table_row, table_sha, saved, source_sha):
    doc = read(marker)
    size = table_row["eur"]
    rows = unique((row["id"], row) for row in doc["quality"]["checks"])
    need(set(rows) == CHECKS and rows["body"]["status"] == "pass",
         f"body={rows['body']['status']} for EUR {size}, expected verified reference body")
    need(doc["kind"] == "edited-marker" and doc["size"] == size == doc["changes"]["sourceSize"]
         and doc["bodyReference"] == table_row, "Wrong order body or size")
    need(doc["quality"]["productionApproved"] is False and doc["productionApproved"] is False
         and doc["physicalFit"] is False and doc["deviceSent"] is False
         and doc["changes"]["netCutVerified"] is False, "Unsupported approval")
    counts = Counter(r["status"] for r in rows.values())
    need(counts == {"pass":4, "blocked":7, "not_run":2} and
         doc["quality"]["counts"] == dict(counts, failed=0), "Wrong 13-check totals")
    need({k for k, r in rows.items() if r["status"] == "pass"} == {"body", "inventory", "labels", "export"}
         and {k for k, r in rows.items() if r["status"] == "not_run"} == {"fit", "all-sizes"},
         "Unmeasured properties marked as verified")

    cad_path = marker.parent / "saved.tcad"
    paths = read(cad_path)[1]["Pieces"]
    closed = [p for p in paths if p["Closed"] is True]
    need(len(paths) > len(closed) == doc["templates"] == 3 and
         all(p["Metadata"]["Size"] == str(size) for p in paths), "Saved CAD has unbound sizes")
    edited_sha = stamp(cad_path)
    need(edited_sha == stamp(saved) == doc["files"]["saved.tcad"] == doc["editedCadSha256"]
         and source_sha == doc["sourceMarkerSha256"], "Edited CAD or source digest mismatch")
    expected = dict(size=size, tableSha256=table_sha, checkedPaths=len(paths),
                    checkedTemplates=len(closed), editedCadSha256=edited_sha, sourceMarkerSha256=source_sha)
    expected.update({field:table_row[field] for field in ("bustCm","waistCm","hipCm")})
    evidence = rows["body"]["evidence"]
    for key,value in expected.items():
        need(evidence.get(key) == value and not isinstance(evidence[key], bool), f"Wrong body proof: {key}")
    return expected


def exercise(engine, source, model, size, table, work):
    before = snapshot(source)
    original = read(source / "marker.json")
    source_sha = before[Path("marker.json")]
    row, = [q for q in read(table)["sizes"] if q["eur"] == size]
    table_sha = stamp(table)
    refs = [v for k,v in read(source / "kayit.json")["dependencies"].items()
            if k.replace(chr(92), "/").split("/")[-1] == TABLE]
    photo = read(source / "fotograf.json")["decision"]
    need(original["model"] == model and original["size"] == size and refs == [table_sha] and
         photo["bodyFromImage"] is False and row == photo["row"] == read(source / "kalip.json")["body"],
         "Source does not bind the approved table row")
    work.mkdir(parents=True)
    saved, target = work / "edited.tcad", work / "new"
    cad = edited_copy(source, "D02" if model == "duzetek" else "M01", saved)
    saved_sha = stamp(saved)
    try:
        answer = invoke(engine, source, saved, target)
        marker = target / "edited-marker.json"
        need(answer["markerSha256"] == stamp(marker) and answer["editedCadSha256"] == saved_sha
             and answer["sourceMarkerSha256"] == source_sha and answer["deviceSent"] is False
             and read(marker)["model"] == model, "Receipt/source mismatch")
        good = snapshot(target)
        malformed = deepcopy(cad)
        helper = next(p for p in malformed[1]["Pieces"] if not p["Closed"] and p["Metadata"]["Role"] == "Yardımcı")
        helper["Metadata"]["Size"] = "38" if size == 36 else "36"
        bad = work / "wrong-helper-size.tcad"
        bad.write_text(json.dumps(malformed, ensure_ascii=False), encoding="utf-8")
        bad_sha = stamp(bad)
        invoke(engine, source, bad, work / "rejected", want=False)
        need(stamp(bad) == bad_sha and snapshot(target) == good, "Rejection changed prior output or input")
        if model == "olcupantolon" and size == 36:
            duplicate = work / "stale-source"
            shutil.copytree(source, duplicate)
            body, = [q for q in original["quality"]["checks"] if q["id"] == "body"]
            need(body["status"] == "pass" and body["evidence"]["waistCm"] == row["waistCm"],
                 "Original job has no positive waist reference")
            body["evidence"]["waistCm"] += 1
            (duplicate / "marker.json").write_text(json.dumps(original, ensure_ascii=False), encoding="utf-8")
            wrong = snapshot(duplicate)
            try:
                invoke(engine, duplicate, saved, work / "stale-rejected", want=False)
            except ValueError as error:
                raise ValueError("Changed waist under an unchanged source body pass was accepted") from error
            finally:
                need(snapshot(duplicate) == wrong and snapshot(target) == good, "Stale input or prior output changed")
        return verify(marker, row, table_sha, saved, source_sha)
    finally:
        need(before == snapshot(source) and stamp(saved) == saved_sha and table_sha == stamp(table),
             "Original job, edited input or body table changed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("engine","skirt","pants"):
        parser.add_argument("--"+key, required=True, type=Path)
    parser.add_argument("--report-directory", type=Path)
    args = parser.parse_args()
    engine = args.engine.resolve(strict=True)
    workspace = Path((engine/"runtime/workspace.txt").read_text(encoding="utf-8-sig").strip())
    table = workspace / TABLE
    ref = read(table)
    need(ref["id"] == "user-eur-body-20261112" and ref["unit"] == "cm"
         and ref["measurementKind"] == "full-body-circumferences", "Unexpected table type or units")
    os.environ.pop("SARTORIA_WORKSPACE", None)  # Use this kit's own workspace.
    if args.report_directory:
        args.report_directory.mkdir(parents=True, exist_ok=False)
    results, errors = [], []
    with (nullcontext(args.report_directory.resolve()) if args.report_directory else
          TemporaryDirectory(prefix="edited-body-")) as directory:
        for model, root in (("duzetek", args.skirt), ("olcupantolon", args.pants)):
            base = root.parent if root.name.startswith("EUR-") else root
            for size in (36,38):
                source = (base / f"EUR-{size}").resolve(strict=True)
                path = Path(directory) / model / f"EUR-{size}"
                try:
                    evidence = exercise(engine, source, model, size, table, path)
                    results.append(dict(model=model, wrongHelperRejected=True, **evidence))
                except (ValueError, KeyError, TypeError, OSError) as error:
                    errors.append(dict(model=model, size=size, error=str(error)))
    print(json.dumps(dict(ok=not errors, jobs=results, errors=errors, productionApproved=False)))
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
