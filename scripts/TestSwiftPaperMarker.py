"""Read all 38 R27 handoff markers using the iOS app's actual Swift reader.

python scripts/TestSwiftPaperMarker.py --handoff work/teslim-saha27 \
    --geometry work/geometry-teslim27.json --swiftc swiftc --report swift-r27.json

Requires Python 3.10+ and a native Swift toolchain. On Windows run in the Swift
developer environment (including its runtime DLLs). No Xcode, UIKit, simulator,
security-scoped picker or iPhone interaction is exercised.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "Apple" / "TekstilCADViewer"
SOURCES = ("PaperMarker.swift", "RegisteredMarkerCatalog.swift", "RegisteredMarkers.json")
MODELS = {
    # marker code: (hand-off directory, display name, length mm, size rows)
    "duzetek": ("Etek", "Evaze etek", 650, range(32, 63, 2)),
    "olcupantolon": ("Pantolon", "Ölçülü pantolon · Düz paça", 1090, range(32, 63, 2)),
    "etek": ("Klosetek", "Kloş etek", 680, (36, 38)),
    "bluz": ("Bluz", "Dantel detaylı bluz", 700, (36,)),
    "elbise": ("Elbise", "Tek omuz drapeli elbise", 1100, (36,)),
    "ceket": ("Ceket", "Dantel kollu ceket", 620, (36,)),
    "pantolon": ("Klospantolon", "Kloş pantolon", 1120, (36,)),
}
# Printed labels in this handoff, independent of the internal recipe code.
RELEASE_LABELS = {"duzetek": "Evaze etek", "olcupantolon": "Düz paça", "etek": "Kloş etek"}
CHECKS = ("design", "body", "fabric-ease", "closure", "seams-notches", "fold", "allowance",
          "all-sizes", "inventory", "labels", "export", "plotter", "fit")
SERIALIZATION_EPSILON_MM = 1e-8


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def run_command(command):
    result = subprocess.run(command, capture_output=True, timeout=180)
    if result.returncode:
        raise ValueError(f"{Path(command[0]).name} exited {result.returncode}: "
                         + result.stderr.decode("utf-8", errors="replace").strip())
    return result.stdout.decode("utf-8")


def design_label(job):
    design = next(check for check in job["quality"]["checks"] if check["id"] == "design")
    return (design.get("evidence") or {}).get("label")


def released_inputs(handoff, geometry, directory):
    receipt = json.loads((handoff / "kayit.json").read_bytes())
    require(digest(geometry) == receipt["geometry"]["reportSha256"], "Unbound geometry report")
    geometry_data = json.loads(geometry.read_bytes())
    require(geometry_data["ok"] is True, "Unverified geometry report")
    rows = geometry_data["jobs"]
    expected = {(model, size) for model, spec in MODELS.items() for size in spec[3]}
    index = {(row["model"], row["size"]): row for row in rows}
    require(len(rows) == 38 and set(index) == expected, "Wrong release model/size inventory")
    for name in ("Telefon.zip", "Kayitli-modeller.zip", "iPhone-kaynak.zip"):
        require(digest(handoff / name) == receipt["packagesAndIndex"][name], f"Unbound {name}")
    with ZipFile(handoff / "iPhone-kaynak.zip") as source_zip:
        for name in (*SOURCES, "PhotoRequest.swift"):
            local = (APP / name).read_bytes().replace(b"\r\n", b"\n")
            published = source_zip.read("Apple/TekstilCADViewer/" + name).replace(b"\r\n", b"\n")
            require(local == published, f"Checkout differs from published Apple source: {name}")

    results = []
    for archive, registered in (("Telefon.zip", False), ("Kayitli-modeller.zip", True)):
        with ZipFile(handoff / archive) as package:
            paths = []
            for (model, size), row in sorted(index.items()):
                folder, display, length, sizes = MODELS[model]
                if registered != (len(sizes) == 1):
                    continue
                member = f"{folder}/marker.json" if registered else f"{folder}/EUR-{size}/marker.json"
                raw = package.read(member)
                require(row["ok"] is True and hashlib.sha256(raw).hexdigest() == row["markerSha256"],
                        f"Marker differs from measured Windows geometry: {member}")
                job = json.loads(raw)
                require((job["model"], job["size"], job["lengthMm"]) == (model, size, length), member)
                require((job["quantity"], job["templates"]) == (row["quantity"], row["templates"]), member)
                require([c["id"] for c in job["quality"]["checks"]] == list(CHECKS), f"13 checks: {member}")
                require(design_label(job) == RELEASE_LABELS.get(model), f"Unexpected design label: {member}")
                for sheet, page in zip(job["layouts"], row["pages"], strict=True):
                    require(all(sheet[k] == page[k] for k in ("material", "widthMm", "lengthMm")), member)
                    identity = ("code", "set", "copy")
                    pick = lambda p: tuple(p[k] for k in identity)
                    require([pick(p) for p in sheet["pieces"]] == [pick(p) for p in page["copies"]], member)
                path = directory / f"{model}-{size}.json"
                path.write_bytes(raw)
                results.append((path, display, job, row["markerSha256"]))
                paths.append(member)
            require(sorted(n for n in package.namelist() if n.endswith("/marker.json")) == sorted(paths),
                    f"Duplicate or unexpected marker in {archive}")
    return results


def expected_review(job, display):
    keys = ("model", "size", "lengthMm", "templates", "quantity", "sets", "widthMm",
            "status", "productionApproved", "physicalFit", "deviceSent")
    result = {k: job[k] for k in keys}
    result.update(displayName=display, layouts=[], retainedMarkTexts=[], checks=[
        {k: item[k] for k in ("id", "status", "name", "message")} for item in job["quality"]["checks"]
    ])
    for raw in job["layouts"]:
        sheet = {k: raw[k] for k in ("material", "fold", "widthMm", "lengthMm")}
        sheet.update(face=raw.get("face") or "", pieces=[])
        for p in raw["pieces"]:
            piece = {k: p[k] for k in ("code", "method", "material", "set", "copy", "mirror", "cut",
                                        "grain", "fold", "notches")}
            piece.update(sourceId=p["sourceId"].lower(), copyId=p["copyId"].lower(),
                         wearerSide=p.get("wearerSide") or "", face=p.get("face") or "",
                         cutLabel=p.get("cutLabel") or "", pairedUpperBack=p.get("pairedUpperBack") or "", marks=[])
            for index, mark in enumerate(p["marks"]):
                plotted = (mark.get("plot") is not False and mark.get("copyScope") is None
                           and mark["role"] != "left-copy-zip-stop")
                piece["marks"].append(dict(role=mark["role"], path=mark["path"], plot=mark.get("plot"),
                                           copyScope=mark.get("copyScope") or "", appearsOnPaper=plotted))
                if mark.get("text") is not None:
                    result["retainedMarkTexts"].append(dict(copyId=piece["copyId"], markIndex=index, text=mark["text"]))
            sheet["pieces"].append(piece)
        result["layouts"].append(sheet)
    return result


def compare_points(actual, expected, label):
    require(len(actual) == len(expected), f"{label}: wrong number of points")
    for i, (point, target) in enumerate(zip(actual, expected)):
        require(len(point) == len(target) == 2 and all(
            type(value) in (int, float) and math.isfinite(value) and abs(value - coord) <= SERIALIZATION_EPSILON_MM
            for value, coord in zip(point, target)), f"{label}[{i}]: coordinates differ")


def compare_review(actual, expected, label):
    # Check every ordered path independently; only coordinates get a tolerance.
    # Pull paths out of shallow comparison copies to keep the exact metadata test.
    def without(data, *keys):
        return {k: v for k, v in data.items() if k not in keys}

    require(actual.get("displayName") == expected["displayName"],
            f"{label}: expected title {expected['displayName']!r}, Swift returned {actual.get('displayName')!r}")
    require(without(actual, "layouts") == without(expected, "layouts"), f"{label}: job metadata or stored text")
    for sheet, ref in zip(actual["layouts"], expected["layouts"], strict=True):
        require(without(sheet, "pieces") == without(ref, "pieces"), f"{label}: sheet")
        for p, target in zip(sheet["pieces"], ref["pieces"], strict=True):
            where = f"{label}/{target['code']}({target['copy']})"
            paths = ("cut", "grain", "fold")
            require(without(p, *paths, "marks") == without(target, *paths, "marks"), f"{where}: piece metadata")
            for key in paths:
                compare_points(p[key], target[key], where + "/" + key)
            for i, (m, orig) in enumerate(zip(p["marks"], target["marks"], strict=True)):
                require(without(m, "path") == without(orig, "path"), f"{where}: mark {i}")
                compare_points(m["path"], orig["path"], f"{where}/marks[{i}]/path")


def check_display_names(exe, inputs, directory):
    # Synthetic label controls are separate from the 38 original archive reads.
    fixtures = {job["model"]: path for path, _, job, _ in inputs if job["size"] == 36}
    cases = [
        ("duzetek", "Düz etek", "Düz etek"),
        ("duzetek", "Evaze etek", "Evaze etek"),
        ("olcupantolon", "Düz paça", "Ölçülü pantolon · Düz paça"),
        ("olcupantolon", "Açılan paça", "Ölçülü pantolon · Açılan paça"),
        ("olcupantolon", "Daralan paça", "Ölçülü pantolon · Daralan paça"),
        ("duzetek", "Düz paça", "Etek"),
        ("duzetek", "Kloş etek", "Etek"),
        ("olcupantolon", "Evaze etek", "Ölçülü pantolon"),
        ("olcupantolon", "Kloş pantolon", "Ölçülü pantolon"),
        ("etek", "Evaze etek", "Kloş etek"),
        ("pantolon", "Açılan paça", "Kloş pantolon"),
        ("bluz", "Düz etek", "Dantel detaylı bluz"),
    ]
    for model, fallback in (("duzetek", "Etek"), ("olcupantolon", "Ölçülü pantolon")):
        cases.extend((model, value, fallback) for value in (None, "", "Bilinmeyen"))
    files = []
    for i, (model, value, _) in enumerate(cases):
        job = json.loads(fixtures[model].read_bytes())
        checks = {check["id"]: check for check in job["quality"]["checks"]}
        evidence = checks["design"].setdefault("evidence", {})
        if value is None:
            evidence.pop("label", None)
            # A valid-looking label on an unrelated check must not leak into the title.
            checks["body"].setdefault("evidence", {})["label"] = RELEASE_LABELS[model]
        else:
            evidence["label"] = value
        path = directory / f"title-{i}-{model}.json"
        path.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
        files.append(path)
    opened = json.loads(run_command([exe, *files]))
    rows = []
    for result, path, (model, value, title) in zip(opened, files, cases, strict=True):
        compare_review(result, expected_review(json.loads(path.read_bytes()), title), path.name)
        rows.append(dict(model=model, designLabel=value, displayName=result["displayName"]))
    return rows


def check_swapped_cuts(exe, circle, directory):
    source = json.loads(circle.read_bytes())
    expected = expected_review(source, MODELS["etek"][1])
    pair = [piece for piece in source["layouts"][1]["pieces"] if piece["code"] == "E02"]
    require(len(pair) == 2 and {p["mirror"] for p in pair} == {True, False}
            and all(len(p["cut"]) == 145 for p in pair) and pair[0]["cut"] != pair[1]["cut"],
            "Expected two distinct E02 placements on circle skirt EUR 36 sheet 2")
    pair[0]["cut"], pair[1]["cut"] = pair[1]["cut"], pair[0]["cut"]
    swapped = directory / "swapped-cuts.json"
    swapped.write_text(json.dumps(source, ensure_ascii=False), encoding="utf-8")
    # Both closed paths still fit this sheet. The Windows/Swift per-copy
    # comparison (not the phone's standalone geometry validator) must reject it.
    result, = json.loads(run_command([exe, swapped]))
    try:
        compare_review(result, expected, "swapped")
    except ValueError as error:
        require("/E02(" in str(error) and "/cut[" in str(error), f"Unexpected swap diagnosis: {error}")
        return
    raise ValueError("Swapping two equal-length CUT paths between copies was accepted")


def verify(handoff, geometry, swiftc, directory):
    inputs = released_inputs(handoff, geometry, directory)
    exe = directory / ("reader.exe" if os.name == "nt" else "reader")
    version = run_command([swiftc, "--version"]).strip()
    run_command([swiftc, *(APP / n for n in SOURCES[:2]), ROOT / "scripts/swift-marker/main.swift", "-o", exe])
    resource = Path(run_command([exe, "--resources"]).strip()).resolve()
    require(resource.is_relative_to(directory.resolve()), "Refusing to write outside the isolated test bundle")
    resource.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(APP / SOURCES[2], resource / SOURCES[2])
    catalog = json.loads((APP / "RegisteredMarkers.json").read_bytes())
    suit, blouse = (catalog[key]["photoSha256"] for key in ("ceket", "bluz"))
    require(suit == catalog["pantolon"]["photoSha256"], "Expected a shared outfit reference")
    require(run_command([exe, "--registered-choices", suit, blouse]).strip() == "passed",
            "Ambiguous registered photo did not require an explicit component")
    opened = json.loads(run_command([exe, *(p for p, *_ in inputs)]))
    rows = []
    for result, (path, display, job, sha) in zip(opened, inputs, strict=True):
        compare_review(result, expected_review(job, display), path.name)
        pieces = [piece for layout in result["layouts"] for piece in layout["pieces"]]
        marks = [mark for p in pieces for mark in p["marks"]]
        rows.append(dict(model=result["model"], size=result["size"], lengthMm=result["lengthMm"],
                         designLabel=design_label(job), displayName=result["displayName"],
                         pages=len(result["layouts"]), pieces=result["quantity"],
                         cutContours=len(pieces), cutPoints=sum(len(p["cut"]) for p in pieces),
                         notches=sum(p["notches"] for p in pieces), marks=len(marks),
                         markPoints=sum(len(m["path"]) for m in marks),
                         retainedTexts=len(result["retainedMarkTexts"]), checks=len(result["checks"]), markerSha256=sha))
    counts = (len(rows), sum(r["pages"] for r in rows), sum(r["pieces"] for r in rows))
    require(counts == (38, 79, 208), f"Wrong R27 review coverage: {counts}")
    circle = next(path for path, _, job, _ in inputs if (job["model"], job["size"]) == ("etek", 36))
    for reason in ("status", "inventory", "geometry"):
        changed = json.loads(circle.read_bytes())
        if reason == "status":
            changed["physicalFit"] = True
        elif reason == "inventory":
            piece = changed["layouts"][0]["pieces"][0]
            piece["mirror"] = not piece["mirror"]
        else:
            changed["layouts"][0]["pieces"][0]["grain"].reverse()
        bad = directory / f"invalid-{reason}.json"
        bad.write_text(json.dumps(changed, ensure_ascii=False), encoding="utf-8")
        require(run_command([exe, "--reject", reason, bad]).strip() == reason, f"Expected {reason} rejection")
    check_swapped_cuts(exe, circle, directory)
    title_controls = check_display_names(exe, inputs, directory)
    totals = {k: sum(row[k] for row in rows)
              for k in ("cutContours", "cutPoints", "notches", "marks", "markPoints", "retainedTexts")}
    return dict(status="PASS", swift=version, jobs=counts[0], pages=counts[1], pieces=counts[2], **totals,
                serializationEpsilonMm=SERIALIZATION_EPSILON_MM, markTextSource="validated Snapshot.bytes",
                checksCompared=13 * counts[0], rejected=["physicalFit", "mirror", "reversedGrain"],
                comparisonRejected=["swappedE02Cuts"], models=rows, titleControls=title_controls,
                registeredComponentChoice="passed",
                geometrySha256=digest(geometry), realIPhoneTested=False, xcodeTested=False,
                securityScopedPickerTested=False, physicalPlotter=False, productionApproved=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--handoff", type=Path, required=True)
    parser.add_argument("--geometry", type=Path, required=True)
    parser.add_argument("--swiftc", default="swiftc")
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    require(not args.report.exists(), "Use a new report file")
    with tempfile.TemporaryDirectory(prefix="swift-paper-marker-") as tmp:
        result = verify(args.handoff, args.geometry, args.swiftc, Path(tmp))
    with args.report.open("x", encoding="utf-8") as out:
        json.dump(result, out, ensure_ascii=False, indent=2)
    print(f"PASS 38 Swift reads, {result['cutPoints']} CUT points, {result['marks']} internal marks, "
          f"494 quality rows, {len(result['titleControls'])} title controls, "
          "3 reader rejections, swapped CUT comparison rejected")


if __name__ == "__main__":
    main()
