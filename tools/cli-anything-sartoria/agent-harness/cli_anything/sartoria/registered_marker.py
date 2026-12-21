"""Paper markers for exact photographed designs bound to local EUR 36 studies."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import tempfile

from . import core, settings
from .photo_source import _local, _read
from .sheet import require


@dataclass(frozen=True)
class _Study:
    kind: str
    label: str
    copies: dict[str, int]
    length_path: tuple[str, ...]

    def length_mm(self, entry):
        value = entry["measurements"][self.kind]
        for key in self.length_path:
            value = value[key]
        return value * 10


# Route by content even if the catalogue has moved. A known photo must fail
# closed if its supporting records can no longer be verified.
_STUDIES = {
    "c630c1f0ab699eea714ba52fd9f61be4b22865e6f3c4800a960d63042e45877a": (
        _Study("bluz", "Dantelli bağlamalı bluz",
               {"B01": 2, "B02": 1, "S01": 2, "L01": 2, "L02": 1, "T01": 4, "C01": 2},
               ("sampleTargetsCm", "length")),
    ),
    "08b9af54d835f332fbafd1232eb1edb8d2f5259bb901b67b1519f3869ba6b1a5": (
        _Study("elbise", "Tek omuzlu elbise",
               {f"{layer}{n:02}": 2 if n == 6 else 1 for layer in "PL" for n in range(1, 8)},
               ("approvedLengthCm",)),
    ),
    "fc6104ebd27192993804a580e9b1fd1fb5b988bcbfa49d00fb169d4eb381880a": (
        _Study("ceket", "Kuplu dantel kollu ceket",
               {f"J{n:02}": 1 if n in (3, 9, 11) else 2 for n in range(1, 13)},
               ("sampleTargetsCm", "verticalLength")),
        _Study("pantolon", "Kloş pantolon", {"T01": 2, "T02": 2, "T03": 1},
               ("interpretedCm", "sideAlongSeamIncludingBand")),
    ),
}
_FACE_PLAN = "cb0b33caffb92848e3a07afdf957f416f1cb7933a2492eadf70650a100ed197b"


def registered_kind(photo):
    family = _STUDIES.get(core.digest(_local(photo, limit=36)))
    if not family:
        return None
    return family[0].kind if len(family) == 1 else "takim"


def is_blouse(photo):
    return registered_kind(photo) == "bluz"


def is_dress(photo):
    return registered_kind(photo) == "elbise"


def _copy_study(batch, stage, folder, body, stamp, study, targets):
    """Keep the exact sheet bytes and CAD identifiers produced by run_reference."""
    require(batch["match"] == "exact_sha256" and batch["photoSha256"] == stamp
            and batch["body"] == body
            and [r["model"] for r in batch["jobs"]] == [s.kind for s in _STUDIES[stamp]],
            "Çizim, kayıtlı fotoğrafla eşleşmiyor.")
    # Both suit studies were verified together. Only the explicitly selected
    # study's own receipt, sheet and CAD review may leave the staging directory.
    row = next(r for r in batch["jobs"] if r["model"] == study.kind)
    sheet = _local(row["folder"], folder=True)
    require(sheet.parent == stage and row["model"] == study.kind and row["size"] == 36
            and row["lengthMm"] == targets[3] and row["status"] == "review_only",
            "Kayıtlı pafta beklenen model ve ölçülerden farklı.")
    record = _read(sheet / "kayit.json", row["manifestSha256"])
    sources = {"kayit.json": row["manifestSha256"]}
    names = ["kalip.json", "kalip.dxf", "kalip.pdf", "yontemler.json", "olcu.csv"]
    if study.kind == "elbise":
        names.append("pafta-kontrol.json")
    for name in names:
        sources[name] = record["files"][name]
    review_dir = _local(sheet / "inceleme", folder=True)
    hashes = {**sources, "review.tcad": row["reviewSha256"],
              "review.json": core.digest(_local(review_dir / "review.json"))}
    for name, expected in hashes.items():
        source = review_dir if name.startswith("review.") else sheet
        shutil.copyfile(_local(source / name, limit=64), folder / name)
        require(core.digest(folder / name) == expected, f"Pafta kaynağı değişti: {name}")

    pattern, review = _read(folder / "kalip.json"), _read(folder / "review.json")
    require(record["kind"] == pattern["kind"] == review["model"] == study.kind
            and record["size"] == pattern["size"] == review["size"] == 36
            and record["options"] == pattern["params"] and pattern["params"]["lengthMm"] == targets[3]
            and pattern["studyId"] == row["studyId"] and pattern["body"] == body
            and review["reviewSha256"] == row["reviewSha256"]
            and review["manifestSha256"] == row["manifestSha256"]
            and review["sha256"] == {"json": sources["kalip.json"], "dxf": sources["kalip.dxf"]}
            and (review["templates"], review["quantity"], review["declaredNotches"]) == targets[:3]
            and len(pattern["pieces"]) == targets[0]
            and {p["id"]: p["quantity"] for p in pattern["pieces"]} == study.copies,
            "Kesim listesi ve CAD inceleme dosyası aynı kayda ait olmalı.")
    if study.kind == "elbise":
        check = _read(folder / "pafta-kontrol.json", sources["pafta-kontrol.json"])
        labels = Counter(code + suffix for code, qty in study.copies.items()
                         for suffix in (("-R", "-L") if qty == 2 else ("",)))
        require(check["studyId"] == pattern["studyId"] and check["folder"] == sheet.name
                and check["files"] == {k: sources[k] for k in ("kalip.json", "kalip.pdf", "kalip.dxf")}
                and all(Counter(p["id"] for p in check[k]) == labels for k in ("pdf", "dxf")),
                "Elbisenin 16 yönlü kopyası PDF ve DXF kaynaklarında eşleşmiyor.")
    return pattern, review, sources, hashes


def _photo_record(entry, body, stamp, pattern, catalogue, study):
    # Carry the evidence identities, not private paths or paths into the temporary study.
    return dict(schema=1, match="exact_sha256", photoSha256=stamp, catalogSha256=catalogue,
                reference=entry["reference"], body=body, drawingId=pattern["studyId"],
                evidenceRecords=[dict(field=e["field"], sha256=e["sha256"]) for e in entry["evidenceRecords"]],
                measurements=entry["measurements"], details=entry["details"], limits=entry["limits"],
                trace=dict(inputSha256=stamp),
                decision=dict(kind=study.kind, label=study.label, size=36, row=body,
                              inputs=pattern["params"], lengthSource="registered",
                              bodyFromImage=False, fitApproved=False),
                physicalFit=False, nativeVerified=False, productionApproved=False, deviceSent=False)


def _face_plan(root, dependencies):
    """Read only the sample instructions. Never reuse a native approval or occurrence ID."""
    base = root / "work/ald1-r02-20261201"
    sources = {}

    def evidence(name, stamp):
        path = _local(base / name)
        require(path.is_relative_to(base) and dependencies.setdefault(path, stamp) == stamp
                and core.digest(path) == stamp, f"Elbise yön kaydı değişti: {path.name}")
        sources[name] = stamp
        return path

    plan = _read(evidence("normalization/cutting-face-plan.json", _FACE_PLAN), _FACE_PLAN)
    directions = evidence("normalization/cutting-face-plan.txt", plan["instructionsSHA256"])
    copy, order = (plan["sources"][key] for key in ("copy", "order"))
    rows = _read(evidence(copy["path"], copy["sha256"]), copy["sha256"])["assignments"]
    pairs = {(r["piece"], r["sideInDocumentedPlane"]): r["pairedUpperBack"] for r in rows}
    require(len(rows) == 4 and pairs == {(k+"06", side): k+upper for k in "PL"
            for side, upper in (("right", "02"), ("left", "03"))}
            and all(r["sidePhysicallyObserved"] is None for r in rows),
            "Arka etek kopyalarının giyen yönü kayıtla uyuşmuyor.")
    # The later face plan distinguishes paper orientation from the two garment faces.
    original = evidence(order["path"], order["sha256"]).read_text("utf-8-sig").splitlines()[21]
    text = directions.read_text("utf-8-sig").splitlines()
    return dict(model=plan["model"], revision=plan["revision"], size=plan["size"],
                phase="single_ply_sample_plan", printedSide="up", physicalFaceVerified=False,
                sources=sources, originalNote=dict(source=order["path"], line=22, text=original),
                instructions=dict(source="normalization/cutting-face-plan.txt",
                                  lines={str(i): text[i-1] for i in (3, 6, 7, 8, 11, 13)}),
                limitation=text[-1]), pairs


def _dress_layouts(pattern, layouts, pairs):
    for p in pattern["pieces"]:
        code = p["id"]
        paired = code in ("P06", "L06")
        require(p["mirror"] is paired and p["material"] == ("Ana kumaş" if code[0] == "P" else "Astar"),
                f"{code} şablonunun malzeme veya ayna yönü farklı.")
        if paired:
            pts = {c["key"]: c["p"] for c in p["controls"]}
            require(pts["HIP"][0] > pts["CB_HIP"][0] and pts["SH"][0] > pts["CB_H"][0],
                    f"{code} şablonu sağ arka etek yönünde olmalı.")
    for page in layouts:
        require(page["fold"] is False and page["material"] in ("Ana kumaş", "Astar"),
                "Elbise tek kat ve malzemeler ayrı serilmelidir.")
        page["face"] = "up" if page["material"] == "Ana kumaş" else "down"
        for p in page["pieces"]:
            code = p["code"]
            paired = code in ("P06", "L06")
            require(p["mirror"] is (paired and p["copy"] == 2) and p["material"] == page["material"],
                    f"{code} kesim kopyasının malzeme veya ayna yönü farklı.")
            p.update(face=page["face"], cutLabel=code)
            if paired:
                side = "left" if p["mirror"] else "right"
                p.update(cutLabel=code + ("-L" if p["mirror"] else "-R"), wearerSide=side,
                         pairedUpperBack=pairs[code, side])


def run_blouse(photo, size, length_mm, width_mm, sets, out):
    return run_registered(photo, size, length_mm, width_mm, sets, out, _expected="bluz")


def run_dress(photo, size, length_mm, width_mm, sets, out):
    return run_registered(photo, size, length_mm, width_mm, sets, out, _expected="elbise")


def run_registered(photo, size, length_mm, width_mm, sets, out, component=None, *, _expected=None):
    from .marker import _layouts, _new_output, _write
    from .marker_quality import build_report
    from .mobile_paper import make_mobile_pdf
    from .paper_output import render
    from .reference_photo import _CATALOG, _TARGETS, _resolve, run_reference

    photo = _local(photo, limit=36)
    stamp = core.digest(photo)
    family = _STUDIES.get(stamp)
    require(family, "Kayıtlı modelin özgün fotoğrafı gerekli.")
    if len(family) > 1:
        study = next((s for s in family if s.kind == component), None)
        require(study, "Bu takım için ceket veya pantolon seçin.")
    else:
        require(component in (None, ""), "Parça seçimi yalnız kayıtlı takım için kullanılabilir.")
        study = family[0]
    require(_expected in (None, study.kind), "Fotoğraf seçilen modele ait değil.")
    kind = study.kind
    selection = {"component": kind} if len(family) > 1 else {}
    targets = _TARGETS[kind]
    require(type(size) is int and size == 36 and type(length_mm) is int and length_mm == targets[3],
            f"Kayıtlı {kind} yalnız EUR 36 ve {targets[3]} mm numune boyuna bağlı.")
    require(type(width_mm) is int and 300 <= width_mm <= 3200 and type(sets) is int and 1 <= sets <= 10,
            "Pastal için kumaş eni veya takım sayısı geçersiz.")
    require(settings.CONFIGURED, "Kayıtlı yerel atölye gerekli.")
    root = _local(settings.WORKSPACE, folder=True)
    entry, body, dependencies, resolved, catalog = _resolve(photo, size, root)
    require(stamp == resolved and entry["kinds"] == [s.kind for s in family],
            "Kayıtlı tasarım fotoğraftan farklı.")
    require(study.length_mm(entry) == length_mm, "Numune boyu kayıtlı ölçüden farklı.")
    if kind == "elbise":
        face_plan, pairs = _face_plan(root, dependencies)
    target = Path(out).expanduser()
    _local(target.parent, folder=True)
    require(":" not in target.name and not target.name.endswith((" ", ".")) and not target.is_reserved(),
            "Geçersiz çıktı klasörü.")
    out = _new_output(target)
    require(not out.is_relative_to(root) and
            not any(out.is_relative_to(Path(r["path"]).parent) for r in catalog["items"]),
            "Kaynak arşivi dışında yeni bir çıktı klasörü seçin.")

    with tempfile.TemporaryDirectory(dir=out.parent, prefix=f".{kind}-") as tmp:
        base = Path(tmp)
        stage, folder = base / "r", base / "m"
        batch = run_reference(photo, size, stage)
        folder.mkdir()
        pattern, review, sources, verified = _copy_study(batch, stage, folder, body, stamp, study, targets)
        manifest = _read(folder / "kayit.json", sources["kayit.json"])
        for name, expected in manifest["sources"].items():
            path = _local(root / name, limit=64)
            require(path.is_relative_to(root) and dependencies.setdefault(path, expected) == expected,
                    "Çizim için kullanılan kaynaklar tutarsız.")
        receipt = _photo_record(entry, body, stamp, pattern, _CATALOG, study)
        if selection:
            receipt.update(selection, manifestSha256=sources["kayit.json"])
        _write(folder / "fotograf.json", receipt)
        sources["fotograf.json"] = core.digest(folder / "fotograf.json")

        layouts = _layouts(pattern, review, sets, width_mm, folder, base)
        copies = [p for page in layouts for p in page["pieces"]]
        expected = Counter((n, code, i) for n in range(1, sets+1) for code, qty in study.copies.items()
                           for i in range(1, qty+1))
        require(Counter((p["set"], p["code"], p["copy"]) for p in copies) == expected and
                len({p["copyId"] for p in copies}) == len(copies),
                "Şablon, takım veya kesim kopyası eksik ya da yinelenmiş.")
        job = dict(schema=1, status="paper_review", model=kind, size=size, lengthMm=length_mm,
                   widthMm=width_mm, sets=sets, templates=targets[0], quantity=len(copies), layouts=layouts,
                   inputMode="saved", sourceLength="registered", referenceMatch="exact_sha256",
                   catalogSha256=_CATALOG, photoSha256=stamp, sources=sources,
                   reviewMetadataSha256=verified["review.json"], physicalFit=False,
                   nativeVerified=False, productionApproved=False, deviceSent=False, **selection)
        if kind == "elbise":
            _dress_layouts(pattern, layouts, pairs)
            job.update(facePlan=face_plan, physicalFaceVerified=False)
        render(folder, job)
        job["previewSha256"] = core.digest(folder / "pastal.png")
        job["quality"] = build_report(job, folder)
        checks = job["quality"]["checks"]
        defects = [c["name"] for c in checks if c["status"] == "failed"]
        require(not defects, "Pastal denetiminde uyuşmazlık bulundu. " + ", ".join(defects))
        states = {c["id"]: c["status"] for c in checks}
        require(job["quality"]["productionApproved"] is False and len(checks) == len(states) == 13 and
                all(states.get(k) == "pass" for k in ("body", "inventory", "export")) and
                all(states.get(k) in ("blocked", "not_run") for k in ("design", "all-sizes", "plotter", "fit")) and
                set(states.values()) <= {"pass", "blocked", "not_run"} and
                Counter(states.values()) == Counter(job["quality"]["counts"]),
                "Pastalın denetim kaydı eksik.")
        job["mobileSha256"] = core.digest(make_mobile_pdf(job, folder))
        _write(folder / "marker.json", job)

        verified.update({"pastal.pdf": job["pdfSha256"], "telefon.pdf": job["mobileSha256"],
                         "pastal.png": job["previewSha256"]})
        for i, page in enumerate(layouts, 1):
            require(page["plt"] == f"pastal-{i:02}.plt", "Pafta sırası farklı.")
            verified[page["plt"]] = page["pltSha256"]
            verified[f"pafta-{i:02}.png"] = page["previewSha256"]
        require(all(core.digest(_local(path, limit=64)) == sha for path, sha in dependencies.items()) and
                all(core.digest(_local(folder / name, limit=64)) == sha
                    for name, sha in {**verified, **sources}.items()),
                "Fotoğraf, kaynak veya CAD kaydı işlem sırasında değişti.")
        require(not os.path.lexists(out), "Çıktı klasörü artık kullanımda.")
        folder.rename(out)

    outputs = dict(pdf="pastal.pdf", mobile="telefon.pdf", plt=layouts[0]["plt"],
                   preview="pastal.png", dxf="kalip.dxf", tcad="review.tcad", report="marker.json")
    return dict(folder=str(out), model=kind, size=size, lengthMm=length_mm, widthMm=width_mm,
                sets=sets, templates=targets[0], quantity=len(copies), photoSha256=stamp, mode=job["inputMode"],
                files={k: str(out / v) for k, v in outputs.items()},
                plotFiles=[str(out / page["plt"]) for page in layouts],
                lengthsMm=[page["lengthMm"] for page in layouts], productionApproved=False, deviceSent=False,
                **selection)
