"""Check the iPhone paper drawing commands against R27 or R28 Windows placements.

python -I -B scripts/TestSwiftMarkerLettering.py --handoff work/teslim-saha27 \
    --geometry work/geometry-teslim27.json --swiftc swiftc --report work/lettering.json

The unchanged Canvas closure runs against a command recorder, not SwiftUI.
The released R27 markers can also be used against a newer checkout of the two
affected Swift files. Report this separately from testing the published source.
"""
import argparse
from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
from zipfile import ZipFile

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
from TestSwiftPaperMarker import APP, SOURCES, MODELS, compare_points, digest, require, run_command

VIEW = "MarkerPaperPreview.swift"
REVIEW = "MarkerReview.swift"
R27 = {
    "PaperMarker.swift": "473cffd673b771d8832ce18598f3406b0f6ac047f7fff10f7d53d6315684a398",
    VIEW: "b4ed9b03a289b6336ef56a25b701d08e2d2d30fa2820e5b0e197bd822b42200d",
    REVIEW: "ad00f4b4e1e9cf2502973c23a01300b79a3c270150d65db0da504e115c8a5391",
}


def inputs(handoff, geometry, folder):
    receipt = json.loads((handoff / "kayit.json").read_bytes())
    require(digest(geometry) == receipt["geometry"]["reportSha256"], "Geometry report differs from receipt")
    proof = json.loads(geometry.read_bytes())
    rows = {(j["model"], j["size"]): j for j in proof["jobs"]}
    expected = {(name, size) for name, spec in MODELS.items() for size in spec[3]}
    require(proof["ok"] is True and len(proof["jobs"]) == 38 and set(rows) == expected, "Release inventory")
    for name in ("iPhone-kaynak.zip", "Telefon.zip", "Kayitli-modeller.zip"):
        require(digest(handoff / name) == receipt["packagesAndIndex"][name], f"Archive changed: {name}")
    hashes = {}
    with ZipFile(handoff / "iPhone-kaynak.zip") as source:
        for name in (*SOURCES, VIEW, REVIEW):
            published = source.read("Apple/TekstilCADViewer/" + name).replace(b"\r\n", b"\n")
            current = (APP / name).read_bytes().replace(b"\r\n", b"\n")
            original = hashlib.sha256(published).hexdigest()
            require(published == current or original == R27.get(name), f"Unexpected source mismatch: {name}")
            hashes[name] = dict(published=original, tested=hashlib.sha256(current).hexdigest())
    jobs = {}
    with ZipFile(handoff / "Telefon.zip") as general, ZipFile(handoff / "Kayitli-modeller.zip") as registered:
        for (model, size), row in sorted(rows.items()):
            group, _, _, sizes = MODELS[model]
            if len(sizes) == 1:
                raw = registered.read(f"{group}/marker.json")
            else:
                raw = general.read(f"{group}/EUR-{size}/marker.json")
            require(row["ok"] is True and hashlib.sha256(raw).hexdigest() == row["markerSha256"],
                    f"Windows evidence mismatch: {model} {size}")
            job = json.loads(raw)
            require((job["model"], job["size"]) == (model, size), group)
            path = folder / f"{model}-{size}.json"
            path.write_bytes(raw)
            jobs[path] = job
    return jobs, hashes


def row_value():
    source = (APP / REVIEW).read_text(encoding="utf-8")
    require(r'\(document.displayName) · EUR \(document.size)' in source, "Missing model/size heading")
    row = source.split(r"ForEach(sheet.pieces, id: \.copyId) { piece in", 1)[1].split("\n            }", 1)[0]
    require(".accessibilityElement(children: .combine)" in row and ".accessibilityLabel(" not in row
            and ".accessibilityHidden(" not in row, "Piece row must keep its combined content label")
    for token in ("piece.cutLabel ?? piece.code", "piece.name", "piece.set", "piece.copy", "piece.notches",
                  "piece.wearerSide", "piece.mirror", "sheet.fold", "Aynalı", "Kumaş katında"):
        require(token in row, f"Missing existing piece row information: {token}")
    # Bind the recorder to the value on the combined production row. On the old
    # UI the value is empty and the original marked sleeves must fail the check.
    binding = re.search(r"\.accessibilityElement\(children:\s*\.combine\)\s*"
                        r"\.accessibilityValue\(Text\(verbatim:\s*(piece\.\w+)\)\)", row)
    return binding[1] if binding else '""'


def driver(folder):
    source = (APP / VIEW).read_text(encoding="utf-8")
    opening = "Canvas { context, size in"
    require(source.count(opening) == 1 and "canvas.frame(" in source, "Expected one live marker Canvas")
    body, end, tail = source.split(opening)[1].partition("\n        }\n    }\n}")
    require(end and not tail.strip(), "Canvas shape changed, inspect the recorder binding")
    template = (SCRIPTS / "swift-lettering" / "main.swift").read_text(encoding="utf-8")
    file = folder / "main.swift"
    file.write_text(template.replace("// INSERT_UNMODIFIED_CANVAS_BODY", body)
                    .replace("ROW_ACCESSIBILITY_VALUE", row_value()), encoding="utf-8")
    return file


def add_cases(jobs, folder):
    # Independent negative controls. The real hidden lines set all three
    # exclusions together, so they cannot catch a missing individual guard.
    source = next(path for path, job in jobs.items() if job["model"] == "bluz")
    blouse = json.loads(source.read_bytes())
    sleeve = next(p for s in blouse["layouts"] for p in s["pieces"] if p["code"] == "S01" and p["mirror"])
    marks = sleeve["marks"]
    letter = next(m for m in marks if m.get("text") == "ÖN")
    for i, fields in enumerate((
        {}, {"text": ""}, {"text": "ARKA"}, {"role": "GİZLİ", "text": "GİZLİ", "plot": False},
        {"role": "SOLDA", "text": "SOLDA", "copyScope": "wearer-left-only"},
        {"role": "left-copy-zip-stop", "text": "left-copy-zip-stop"},
        {"text": "ÖN", "plot": True},
    ), 1):
        marks.append({"role": "ÖN", "path": [[x + i / 10, y] for x, y in letter["path"]], **fields})
    path = folder / "stroke-cases.json"
    path.write_text(json.dumps(blouse, ensure_ascii=False), encoding="utf-8")
    jobs[path] = blouse


def compare_sheet(sheet, result, label, original, counts, sleeves):
    commands = iter(result["strokes"])

    def take(where):
        stroke = next(commands, None)
        require(stroke and stroke["width"] > 0, f"{where}: missing stroke")
        return stroke

    # Derive the transform from the actual paper rectangle, independently of
    # the viewport margins. Never reflect the Windows coordinates a second time.
    frame = take(label)
    (x, y), (right, bottom) = frame["points"]
    sx, sy = (right - x) / sheet["widthMm"], (bottom - y) / sheet["lengthMm"]
    require(frame["closed"] and sx > 0 and math.isclose(sx, sy), f"{label}: paper frame")

    def check_path(cmd, path, where):
        recovered = [[(a - x) / sx, (b - y) / sy] for a, b in cmd["points"]]
        compare_points(recovered, path, where)

    metadata, accessible = [], []
    for piece in sheet["pieces"]:
        pid = f"{label}/{piece['code']}#{piece['copy']}"
        cut = take(pid)
        require(cut["closed"], f"{pid}: open outline")
        check_path(cut, piece["cut"], pid + "/cut")
        lettering_on_piece = []
        for index, mark in enumerate(piece["marks"]):
            where = f"{pid}/marks[{index}] {mark['role']}"
            visible = (mark.get("plot") is not False and mark.get("copyScope") is None
                       and mark["role"] != "left-copy-zip-stop")
            text = mark.get("text") or ""
            lettering = visible and text == mark["role"] and bool(text)
            kind = "lettering" if lettering else "guide"
            metadata.append(dict(id=piece["copyId"].lower(), index=index, role=mark["role"],
                                 text=text, visible=visible, stroke=kind))
            if not visible:
                counts["hidden"] += 1
                continue
            stroke = take(where)
            require(not stroke["closed"], f"{where}: internal path closed")
            check_path(stroke, mark["path"], where)
            dash = stroke["dash"]
            if lettering:
                if text not in lettering_on_piece:
                    lettering_on_piece.append(text)
                require(not dash, f"{where}: lettering must be continuous, got dash {dash}")
                require(text == "ÖN", f"{where}: unexpected released lettering")
                sleeves[(piece["code"], piece["copy"], piece["mirror"])] += 1
            else:
                require(len(dash) >= 2 and all(d > 0 for d in dash), f"{where}: guide must be dashed")
            counts[kind] += 1
        accessible.append({"id": piece["copyId"].lower(), "value": ", ".join(lettering_on_piece)})
        if piece["fold"]:
            check_path(take(pid), piece["fold"], pid + "/fold")
        grain = take(pid)
        check_path({"points": grain["points"][:2]}, piece["grain"], pid + "/grain")
    require(next(commands, None) is None, f"{label}: extra command or hidden path drawn")
    if not original:
        require(result["marks"] == metadata, f"{label}: Swift Mark.text, visibility or paperStroke mismatch")
        require(result["accessibilityValues"] == accessible,
                f"{label}: expected one visible inscription per copy in its accessibility value: {accessible}")


def verify(handoff, geometry, swiftc, folder):
    jobs, hashes = inputs(handoff, geometry, folder)
    add_cases(jobs, folder)
    # Only the published R27 reader predates Mark.text and paperStroke. Allow
    # its original Canvas to demonstrate the dashed-lettering regression.
    # Never let the pre-API reader produce a successful acceptance result.
    old = hashes["PaperMarker.swift"]["tested"] == R27["PaperMarker.swift"]
    exe = folder / ("drawing.exe" if os.name == "nt" else "drawing")
    version = run_command([swiftc, "--version"]).strip()
    flags = ["-D", "ORIGINAL_R27"] if old else []
    run_command([swiftc, *flags, *(APP / name for name in SOURCES[:2]), driver(folder), "-o", exe])
    resource = Path(run_command([exe, "--resources"]).strip()).resolve()
    require(resource.is_relative_to(folder.resolve()), "Resource directory outside isolated test")
    resource.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(APP / SOURCES[2], resource / SOURCES[2])
    opened = json.loads(run_command([exe, *jobs]))
    counts, sleeves = Counter(), Counter()
    pages = 0
    for (path, job), drawn in zip(jobs.items(), opened, strict=True):
        synthetic = path.name == "stroke-cases.json"
        for i, (sheet, result) in enumerate(zip(job["layouts"], drawn, strict=True), 1):
            compare_sheet(sheet, result, f"{path.name}/page-{i}", old,
                          Counter() if synthetic else counts, Counter() if synthetic else sleeves)
            pages += not synthetic
    require(not old, "Missing Swift Mark.text and paperStroke")
    require(sleeves == {(code, copy, copy == 2): 9 for code in ("S01", "J05", "J06", "J07")
                        for copy in (1, 2)}, f"Wrong ÖN copies: {sleeves}")
    require(pages == 79 and counts == dict(lettering=72, guide=432, hidden=68), f"Wrong coverage: {counts}")
    return dict(status="PASS", swift=version, jobs=len(jobs) - 1, pages=pages, **counts, syntheticCases=7,
                geometrySha256=digest(geometry), sourceHashes=hashes, canvasCommandsRecorded=True,
                accessibilityValuesCompared=True, labeledSleeveCopies=len(sleeves), voiceOverTested=False,
                swiftUITested=False, pixelsTested=False, realIPhoneTested=False, productionApproved=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--handoff", type=Path, required=True)
    parser.add_argument("--geometry", type=Path, required=True)
    parser.add_argument("--swiftc", default="swiftc")
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    require(not args.report.exists(), "Use a new report path")
    with tempfile.TemporaryDirectory(prefix="swift-marker-strokes-") as tmp:
        report = verify(args.handoff, args.geometry, args.swiftc, Path(tmp))
    with args.report.open("x", encoding="utf-8") as output:
        json.dump(report, output, indent=2, ensure_ascii=False)
    print("PASS recorded Canvas commands: 72 solid ÖN, 432 dashed guides, 68 hidden, 7 controls. No SwiftUI.")
