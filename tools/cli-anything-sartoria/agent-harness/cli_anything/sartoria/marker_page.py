"""Open a verified paper page in CAD without replacing the source study."""
from collections import Counter
import json
import os
from pathlib import Path
import tempfile
import uuid

from . import core, marker, marker_quality, paper_output, review
from .photo_source import _local, _read
from .sheet import require


def _verify_files(folder, stamps):
    for name, stamp in stamps.items():
        require(core.digest(_local(folder / name, limit=64)) == stamp,
                f"Paftanın bağlı olduğu dosya değişti: {name}")


def _inputs(folder, page, *, verify_body_record=False):
    stamp = core.digest(_local(folder / "marker.json"))
    job = _read(folder / "marker.json", stamp)
    sheets = job["layouts"]
    require(job["schema"] == 1 and job["status"] == "paper_review" and
            job["inputMode"] in ("generated", "saved") and
            all(job[k] is False for k in ("productionApproved", "deviceSent", "physicalFit")) and
            job.get("physicalFaceVerified", False) is False and job.get("nativeVerified", False) is False,
            "Yalnız onaysız kâğıt numune pastalı açılabilir.")
    require(type(page) is int and 1 <= page <= len(sheets) <= job["quantity"] and
            type(job["sets"]) is int and 1 <= job["sets"] <= 10 and
            type(job["widthMm"]) is int and 300 <= job["widthMm"] <= 3200, "Pafta numarası veya ölçü geçersiz.")
    # Validate names before any code follows a path taken from the marker.
    names = {"kalip.json", "kalip.dxf", "kayit.json", "fotograf.json"}
    if job["model"] in ("bluz", "elbise", "ceket", "pantolon"):
        names.update(("kalip.pdf", "yontemler.json", "olcu.csv"))
    if job["model"] == "elbise":
        names.add("pafta-kontrol.json")
    require(job["sources"].keys() == names, "Kaynak dosya listesi farklı.")
    stamps = dict(job["sources"])
    stamps.update({"marker.json": stamp, "pastal.pdf": job["pdfSha256"], "pastal.png": job["previewSha256"],
                   "telefon.pdf": job["mobileSha256"], "review.json": job["reviewMetadataSha256"]})
    for index, sheet in enumerate(sheets, 1):
        require(sheet["plt"] == f"pastal-{index:02}.plt" and sheet["pieces"] and
                sheet["plotUnitsPerMm"] == 40 and sheet["widthMm"] == job["widthMm"]
                and type(sheet["lengthMm"]) is int and 0 < sheet["lengthMm"] <= 4990,
                "Paftanın sırası veya ölçeği farklı.")
        stamps[sheet["plt"]] = sheet["pltSha256"]
        stamps[f"pafta-{index:02}.png"] = sheet["previewSha256"]
    metadata = _read(folder / "review.json", stamps["review.json"])
    stamps["review.tcad"] = metadata["reviewSha256"]
    _verify_files(folder, stamps)
    source = _read(folder / "kalip.json", stamps["kalip.json"])
    photo = _read(folder / "fotograf.json", stamps["fotograf.json"])
    receipt = _read(folder / "kayit.json", stamps["kayit.json"])
    require(source["kind"] == job["model"] == photo["decision"]["kind"]
            and source["size"] == job["size"] == photo["decision"]["size"]
            and source["params"]["lengthMm"] == job["lengthMm"] == photo["decision"]["inputs"]["lengthMm"]
            and source["studyId"] == photo["drawingId"] and photo["trace"]["inputSha256"] == job["photoSha256"]
            and metadata["status"] == "review_only" and metadata["productionApproved"] is False
            and all(receipt["files"].get(k) == v for k, v in job["sources"].items()
                    if k not in ("kayit.json", "fotograf.json")),
            "Pafta, fotoğraf ve kaynak çizim aynı işe bağlı değil.")

    # A digest alone cannot validate a replaced TCAD or a shifted printed label.
    # Reopen the PDF, PLTs, DXF and review project through the normal paper checks.
    fresh = marker_quality.build_report(job, folder)
    mandatory = {"body", "inventory", "labels", "export"}
    if job["model"] == "etek":
        mandatory.add("fold")
    for audit in (job["quality"], fresh):
        rows = audit["checks"]
        states = {r["id"]: r["status"] for r in rows}
        require(audit["schema"] == 1 and audit["productionApproved"] is False
                and len(rows) == len(states) == 13 and states.keys() == {r["id"] for r in fresh["checks"]}
                and Counter(states.values()) == Counter(audit["counts"])
                and set(states.values()) <= {"pass", "blocked", "not_run"}
                and all(states[k] == "pass" for k in mandatory)
                and states["fit"] == "not_run" and states["plotter"] == "blocked",
                "Pafta, kopyalar veya dışa aktarılan çizimler yeniden doğrulanamadı.")
    # Earlier reports may have narrower coverage. In particular, a series
    # records blocked grading while this single-folder audit cannot run it.
    # Only positive claims must be reproduced, by check ID, on this page job.
    passed = {row["id"] for row in job["quality"]["checks"] if row["status"] == "pass"}
    unsupported = [row["name"] for row in fresh["checks"]
                   if row["id"] in passed and row["status"] != "pass"]
    require(not unsupported, "Kayıtlı onay güncel denetimde doğrulanamadı. " + ", ".join(unsupported))
    if verify_body_record:
        recorded = next(r for r in job["quality"]["checks"] if r["id"] == "body")
        measured = next(r for r in fresh["checks"] if r["id"] == "body")
        require(recorded.get("evidence") == measured["evidence"],
                "Kaynak işin beden kaydı güncel onaylı EUR tablosuyla uyuşmuyor.")
    return job, source, metadata, stamps


def _check_placement(part, template, row):
    """Check full-precision marks and fold too, including the ones omitted from PLT."""
    instance = row["copies"][part["copy"] - 1]
    expected = marker._copy(template, row, part["set"], instance)
    dx, dy = part["grain"][0]

    def same(path, original):
        return marker_quality._same(path, [(x + dx, y + dy) for x, y in original])

    require(part["copyId"] == expected["copyId"] and part["sourceId"] == expected["sourceId"]
            and all(same(part[k], expected[k]) for k in ("cut", "grain", "fold"))
            and len(part["marks"]) == len(expected["marks"]),
            f"{part['code']} kopyasının kesim, kat veya iplik yönü değişti.")
    for placed, mark in zip(part["marks"], expected["marks"]):
        require(same(placed["path"], mark["path"])
                and all(placed.get(k) == mark.get(k) for k in ("plot", "copyScope", "role", "text")),
                f"{part['code']} iç işareti kaynakla eşleşmiyor.")


def _project(job, page, stamp, templates):
    sheet = job["layouts"][page-1]
    width, length, material = sheet["widthMm"], sheet["lengthMm"], sheet["material"]
    size = str(job["size"])
    paths = []
    namespace = uuid.uuid5(uuid.NAMESPACE_URL, f"marker:{stamp}/{page}")

    def point(xy):
        return {"X": xy[0], "Y": xy[1]}

    def helper(name, line):
        paths.append(dict(Id=str(uuid.uuid5(namespace, str(len(paths)))), Name=name,
                          Metadata=dict(Role="Yardımcı", Size=size), Closed=False,
                          Points=[point(p) for p in line]))

    helper("PAFTA · Kâğıt sınırı", [(0, 0), (width, 0), (width, length), (0, length), (0, 0)])
    for part in sheet["pieces"]:
        tag = f"{part.get('cutLabel', part['code'])}-{part['set']}-{part['copy']}"
        cut = dict(Id=part["copyId"], Name=f"{tag} · {part['name']}", Closed=True,
                   Metadata=dict(Role="Kesim", Material=material, Size=size, Quantity=1),
                   Grainline=dict(Start=point(part["grain"][0]), End=point(part["grain"][1]), NeedsReview=True),
                   Points=[point(p) for p in part["cut"][:-1]])
        indices = [n["VertexIndex"] for n in templates[part["sourceId"]].get("Notches", [])]
        require(len(indices) == part["notches"], "CAD ve pastal çıt adetleri farklı.")
        if indices:
            cut["Notches"] = [dict(VertexIndex=i, Position=cut["Points"][i]) for i in indices]
        paths.append(cut)
        if part["fold"]:
            helper(f"{tag} · KAT", part["fold"])

    # CUT and the grain shaft already belong to the editable copy. Keep the
    # grain arrowhead and every other printed stroke as a separate open helper.
    names = {"ruler": "Cetvel", "text": "Yazı", "fold": "Kat oku", "grain": "İplik oku", "mark": "İşaret"}
    strokes = list(paper_output.paths(job, sheet, page))
    require(len(strokes) == sheet["paths"], "Paftanın basılı çizgi sayısı değişti.")
    for i, (role, line) in enumerate(strokes, 1):
        if role == "cut" or (role == "grain" and len(line) == 2):
            continue
        helper(f"{names[role]} · {i}", line)
    title = f"PAFTA {page} · {job['model']} · EUR {size} · {material} · {width} × {length} mm"
    # The jacket's J09/J11 pages have a fold and grain, but no V notch.
    # TCAD v6 requires at least one real notch, as in the template review.
    version = 6 if any(p.get("Notches") for p in paths) else 4
    return [version, dict(Name=title, Pieces=paths, GradingRules=[])]


def create(job_folder, page, out):
    source = _local(job_folder, folder=True)
    target = Path(out).expanduser()
    _local(target.parent, folder=True)
    require(":" not in target.name and not target.name.endswith((" ", ".")) and not target.is_reserved(),
            "Geçersiz çıktı klasörü.")
    target = marker._new_output(target)
    require(not target.is_relative_to(source), "Paftayı kaynak iş klasörünün dışında yeni bir klasöre kaydedin.")
    job, pattern, meta, stamps = _inputs(source, page)
    rows = {row["tcadId"]: row for row in meta["pieces"]}
    for sheet in job["layouts"]:
        for copy in sheet["pieces"]:
            row = rows[copy["sourceId"]]
            _check_placement(copy, pattern["pieces"][row["sourceIndex"]], row)
    original = json.loads(marker_quality._read(source, "review.tcad", stamps["review.tcad"]),
                          object_pairs_hook=core._strict_object)
    templates = {p["Id"]: p for p in original[1]["Pieces"] if p["Closed"]}
    document = _project(job, page, stamps["marker.json"], templates)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".pafta-") as temp:
        stage = Path(temp) / "cad"
        stage.mkdir()
        path = stage / "pafta.tcad"
        marker._write(path, document)
        digest = review._verify(path, document[1])
        _verify_files(source, stamps)
        require(not os.path.lexists(target) and core.digest(path) == digest, "Pafta veya hedef işlem sırasında değişti.")
        stage.rename(target)

    selected = job["layouts"][page-1]
    return dict(tcad=str(target / "pafta.tcad"), sha256=digest, sourceMarkerSha256=stamps["marker.json"],
                verifiedFiles=stamps, model=job["model"], size=job["size"], page=page,
                material=selected["material"], widthMm=selected["widthMm"], lengthMm=selected["lengthMm"],
                quantity=len(selected["pieces"]), productionApproved=False, deviceSent=False)
