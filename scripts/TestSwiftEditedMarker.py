"""Compile the actual Apple reader and check edited-marker.json without an Apple SDK.

Pass --edited for a Windows output (repeatable), or --fixture-from for an explicitly
synthetic schema example. --standard is an unchanged Windows marker.json.
"""
import argparse
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
from TestSwiftPaperMarker import (APP, ROOT, SOURCES, compare_review, expected_review,
                                  require, run_command)


def fixture(source):
    raw = json.loads(source.read_bytes())
    job = {k: raw[k] for k in ("schema", "model", "size", "widthMm", "lengthMm", "sets", "quantity",
                               "templates", "layouts", "quality", "physicalFit", "deviceSent", "productionApproved")}
    job.update(kind="edited-marker", status="edited_paper_review", inputMode="edited-cad",
               lengthSource="source_order_target", sourceMarkerSha256="a"*64, editedCadSha256="b"*64,
               files={"saved.tcad": "b"*64})
    for row in job["quality"]["checks"]:
        row["status"] = "pass" if row["id"] in ("inventory", "labels", "export") else "blocked"
        row["evidence"] = {}
    recount(job)
    return job


def recount(job):
    rows = job["quality"]["checks"]
    job["quality"]["counts"] = {s: sum(r["status"] == s for r in rows)
                                for s in ("pass", "failed", "blocked", "not_run")}


def exercise_body(reader, directory, job, source_tcad, standard):
    """Exercise a genuine record or an explicitly constructed body-proof example."""
    table = json.loads(standard.read_bytes())
    table_sha = hashlib.sha256(standard.read_bytes()).hexdigest()
    row, = [r for r in table["sizes"] if r["eur"] == job["size"]]
    paths = json.loads(source_tcad.read_bytes())[1]["Pieces"]
    require(hashlib.sha256(source_tcad.read_bytes()).hexdigest() == job["editedCadSha256"], "Unrelated edited CAD")
    expected = dict(size=row["eur"], **{k: row[k] for k in ("bustCm", "waistCm", "hipCm")},
                    tableSha256=table_sha, checkedPaths=len(paths), checkedTemplates=sum(p["Closed"] for p in paths),
                    editedCadSha256=job["editedCadSha256"], sourceMarkerSha256=job["sourceMarkerSha256"])
    job = deepcopy(job)
    body = next(r for r in job["quality"]["checks"] if r["id"] == "body")
    if body["status"] == "pass":
        require(job["bodyReference"] == row and all(body["evidence"][k] == v for k, v in expected.items()),
                "Windows body evidence disagrees with the standard or saved CAD")
    else:
        job["bodyReference"] = row
        body.update(status="pass", evidence=expected)
        recount(job)
    candidate = directory/"body-proof.json"
    candidate.write_text(json.dumps(job), encoding="utf-8")
    read, = json.loads(run_command([reader, candidate]))
    require(next(r for r in read["checks"] if r["id"] == "body")["status"] == "pass", "Body result lost")
    for key in [*expected, "bodyReference", "missingEvidence"]:
        bad = deepcopy(job)
        e = next(r for r in bad["quality"]["checks"] if r["id"] == "body")["evidence"]
        if key == "bodyReference":
            bad["bodyReference"]["eur"] += 2
        elif key == "missingEvidence":
            e.clear()
        else:
            e[key] = ("0"*64 if isinstance(e[key], str) else e[key]+1)
        # Matching a fabricated circumference in two places must not suffice.
        if key in ("bustCm", "waistCm", "hipCm"):
            bad["bodyReference"][key] = e[key]
        candidate.write_text(json.dumps(bad), encoding="utf-8")
        reject = subprocess.run([reader, candidate], capture_output=True)
        require(reject.returncode == 1 and not reject.stdout, f"Changed body proof accepted: {key}")


def verify(swiftc, directory, paths, standard, body_standard=None):
    exe = directory / ("reader.exe" if os.name == "nt" else "reader")
    run_command([swiftc, *(APP / n for n in SOURCES[:2]), ROOT/"scripts/swift-marker/main.swift", "-o", exe])
    resources = Path(run_command([exe, "--resources"]).strip()).resolve()
    require(resources.is_relative_to(directory.resolve()), "Unisolated Swift bundle")
    resources.mkdir(exist_ok=True, parents=True)
    shutil.copyfile(APP/SOURCES[2], resources/SOURCES[2])
    body_resource = APP/"ApprovedBodyStandard.json"
    if body_resource.is_file():
        shutil.copyfile(body_resource, resources/body_resource.name)
        if body_standard:
            shipped = json.loads(body_resource.read_bytes())
            require(shipped["sizes"] == json.loads(body_standard.read_bytes())["sizes"] and
                    shipped["tableSha256"] == hashlib.sha256(body_standard.read_bytes()).hexdigest(),
                    "Bundled body table differs from the approved source")
    require(len(json.loads(run_command([exe, standard]))) == 1, "Legacy screen regression")
    results = []
    for path in paths:
        job = json.loads(path.read_bytes())
        name = {"duzetek": "Etek", "olcupantolon": "Ölçülü pantolon"}[job["model"]]
        actual, = json.loads(run_command([exe, path]))
        compare_review(actual, expected_review(job, name), name)
        if body_standard:
            exercise_body(exe, directory, job, path.with_name("saved.tcad"), body_standard)
        results.append(dict(model=job["model"], size=job["size"], copies=job["quantity"],
                            body=next(c["status"] for c in actual["checks"] if c["id"] == "body"),
                            sheets=len(job["layouts"]), checks=len(actual["checks"])))
        for case in ("kind", "status", "mode", "target", "model", "digest", "saved", "quality", "pass", "geometry", "downgrade"):
            bad = deepcopy(job)
            if case == "kind": del bad["kind"]
            if case == "status": bad["status"] = "paper_review"
            if case == "mode": bad["inputMode"] = "generated"
            if case == "target": bad["lengthSource"] = "measured"
            if case == "model": bad["model"] = "ceket"
            if case == "digest": bad["sourceMarkerSha256"] = "?"
            if case == "saved": bad["files"]["saved.tcad"] = "f"*64
            if case == "quality": del bad["quality"]
            if case == "pass":
                next(r for r in bad["quality"]["checks"] if r["id"] == "fabric-ease")["status"] = "pass"
                recount(bad)
            if case == "geometry": bad["layouts"][-1]["pieces"][-1]["cut"].pop()
            if case == "downgrade":
                del bad["kind"]
                bad.update(status="paper_review", inputMode="saved")
            negative = directory/"negative.json"
            negative.write_text(json.dumps(bad), encoding="utf-8")
            reject = subprocess.run([exe, negative], capture_output=True)
            require(reject.returncode == 1 and not reject.stdout, f"Invalid edit accepted: {case}")
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--swiftc", default="swiftc")
    p.add_argument("--standard", required=True, type=Path)
    p.add_argument("--body-standard", type=Path, help="Check body proof and mutations against this approved standard and saved.tcad")
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--edited", action="append", type=Path)
    mode.add_argument("--fixture-from", type=Path)
    args = p.parse_args()
    if args.body_standard and args.fixture_from:
        p.error("--body-standard requires --edited and the corresponding saved.tcad")
    with TemporaryDirectory(prefix="swift-edited-") as temp:
        directory = Path(temp)
        paths = args.edited
        if args.fixture_from:
            path = directory/"edited-marker.json"
            path.write_text(json.dumps(fixture(args.fixture_from)), encoding="utf-8")
            paths = [path]
        print(json.dumps(dict(edited=verify(args.swiftc, directory, paths, args.standard, args.body_standard),
                              synthetic=bool(args.fixture_from), deviceTested=False)))
