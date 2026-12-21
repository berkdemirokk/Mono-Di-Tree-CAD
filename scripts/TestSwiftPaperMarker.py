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
    "duzetek": ("Etek", "Düz etek", 650, range(32, 63, 2)),
    "olcupantolon": ("Pantolon", "Ölçülü pantolon", 1090, range(32, 63, 2)),
    "etek": ("Klosetek", "Kloş etek", 680, (36, 38)),
    "bluz": ("Bluz", "Dantel detaylı bluz", 700, (36,)),
    "elbise": ("Elbise", "Tek omuz drapeli elbise", 1100, (36,)),
    "ceket": ("Ceket", "Dantel kollu ceket", 620, (36,)),
    "pantolon": ("Klospantolon", "Kloş pantolon", 1120, (36,)),
}
CHECKS = ("design", "body", "fabric-ease", "closure", "seams-notches", "fold", "allowance",
          "all-sizes", "inventory", "labels", "export", "plotter", "fit")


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
        for name in SOURCES:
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
    result.update(displayName=display, layouts=[], checks=[
        {k: item[k] for k in ("id", "status", "name", "message")} for item in job["quality"]["checks"]
    ])
    for raw in job["layouts"]:
        sheet = {k: raw[k] for k in ("material", "fold", "widthMm", "lengthMm")}
        sheet.update(face=raw.get("face") or "", pieces=[])
        for p in raw["pieces"]:
            piece = {k: p[k] for k in ("code", "method", "material", "set", "copy", "mirror", "grain", "fold")}
            piece.update(sourceId=p["sourceId"].lower(), copyId=p["copyId"].lower(),
                         wearerSide=p.get("wearerSide") or "", face=p.get("face") or "")
            sheet["pieces"].append(piece)
        result["layouts"].append(sheet)
    return result


def verify(handoff, geometry, swiftc, directory):
    inputs = released_inputs(handoff, geometry, directory)
    exe = directory / ("reader.exe" if os.name == "nt" else "reader")
    version = run_command([swiftc, "--version"]).strip()
    run_command([swiftc, *(APP / n for n in SOURCES[:2]), ROOT / "scripts/swift-marker/main.swift", "-o", exe])
    resource = Path(run_command([exe, "--resources"]).strip()).resolve()
    require(resource.is_relative_to(directory.resolve()), "Refusing to write outside the isolated test bundle")
    resource.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(APP / SOURCES[2], resource / SOURCES[2])
    opened = json.loads(run_command([exe, *(p for p, *_ in inputs)]))
    rows = []
    for result, (path, display, job, sha) in zip(opened, inputs, strict=True):
        require(result == expected_review(job, display), f"Swift decoded content differs: {path.name}")
        rows.append(dict(model=result["model"], size=result["size"], lengthMm=result["lengthMm"],
                         pages=len(result["layouts"]), pieces=result["quantity"],
                         checks=len(result["checks"]), markerSha256=sha))
    counts = (len(rows), sum(r["pages"] for r in rows), sum(r["pieces"] for r in rows))
    require(counts == (38, 79, 208), f"Wrong R27 review coverage: {counts}")
    circle = next(item[0] for item in inputs if item[2]["model"] == "etek")
    for reason in ("status", "inventory"):
        changed = json.loads(circle.read_bytes())
        if reason == "status":
            changed["physicalFit"] = True
        else:
            piece = changed["layouts"][0]["pieces"][0]
            piece["mirror"] = not piece["mirror"]
        bad = directory / f"invalid-{reason}.json"
        bad.write_text(json.dumps(changed, ensure_ascii=False), encoding="utf-8")
        require(run_command([exe, "--reject", reason, bad]).strip() == reason, f"Expected {reason} rejection")
    return dict(status="PASS", swift=version, jobs=counts[0], pages=counts[1], pieces=counts[2],
                checksCompared=13 * counts[0], rejected=["physicalFit", "mirror"], models=rows,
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
    print("PASS 38 Swift reads, 79 sheets, 208 copies, 494 quality rows, 2 corrupt files rejected")


if __name__ == "__main__":
    main()
