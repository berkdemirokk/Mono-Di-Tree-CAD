"""A paper marker for the one photographed blouse bound to the local EUR 36 study."""
from __future__ import annotations

from collections import Counter
import os
from pathlib import Path
import shutil
import tempfile

from . import core, settings
from .photo_source import _local, _read
from .sheet import require


# Routing must not fall back to a different garment when this photo is known
# but the catalogue or its supporting files have been moved or altered.
_PHOTO = "c630c1f0ab699eea714ba52fd9f61be4b22865e6f3c4800a960d63042e45877a"
_COPIES = {"B01": 2, "B02": 1, "S01": 2, "L01": 2, "L02": 1, "T01": 4, "C01": 2}


def is_blouse(photo):
    return core.digest(_local(photo, limit=36)) == _PHOTO


def _copy_study(batch, stage, folder, body, stamp):
    """Keep the exact sheet bytes and CAD identifiers produced by run_reference."""
    require(batch["match"] == "exact_sha256" and batch["photoSha256"] == stamp
            and batch["body"] == body and len(batch["jobs"]) == 1,
            "Çizim, kayıtlı bluz fotoğrafıyla eşleşmiyor.")
    row = batch["jobs"][0]
    sheet = _local(row["folder"], folder=True)
    require(sheet.parent == stage and row["model"] == "bluz" and row["size"] == 36
            and row["lengthMm"] == 700 and row["status"] == "review_only",
            "Kayıtlı bluz paftası beklenen model ve ölçülerden farklı.")
    record = _read(sheet / "kayit.json", row["manifestSha256"])
    sources = {"kayit.json": row["manifestSha256"]}
    for name in ("kalip.json", "kalip.dxf", "kalip.pdf", "yontemler.json", "olcu.csv"):
        sources[name] = record["files"][name]
    review_dir = _local(sheet / "inceleme", folder=True)
    hashes = {**sources, "review.tcad": row["reviewSha256"],
              "review.json": core.digest(_local(review_dir / "review.json"))}
    for name, expected in hashes.items():
        source = review_dir if name.startswith("review.") else sheet
        shutil.copyfile(_local(source / name, limit=64), folder / name)
        require(core.digest(folder / name) == expected, f"Bluz kaynağı değişti: {name}")

    pattern, review = _read(folder / "kalip.json"), _read(folder / "review.json")
    require(pattern["studyId"] == row["studyId"] and pattern["body"] == body
            and review["reviewSha256"] == row["reviewSha256"]
            and review["manifestSha256"] == row["manifestSha256"]
            and review["sha256"] == {"json": sources["kalip.json"], "dxf": sources["kalip.dxf"]}
            and (review["templates"], review["quantity"], review["declaredNotches"]) == (7, 14, 22)
            and {p["id"]: p["quantity"] for p in pattern["pieces"]} == _COPIES,
            "Bluzun kesim listesi ve CAD inceleme dosyası aynı kayda ait olmalı.")
    return pattern, review, sources, hashes


def _photo_record(entry, body, stamp, revision, catalogue):
    # Carry the evidence identities, not private paths or paths into the temporary study.
    return dict(schema=1, match="exact_sha256", photoSha256=stamp, catalogSha256=catalogue,
                reference=entry["reference"], body=body, drawingId=revision,
                evidenceRecords=[dict(field=e["field"], sha256=e["sha256"]) for e in entry["evidenceRecords"]],
                measurements=entry["measurements"], details=entry["details"], limits=entry["limits"],
                trace=dict(inputSha256=stamp),
                decision=dict(kind="bluz", label="Dantelli bağlamalı bluz", size=36, row=body,
                              inputs=dict(lengthMm=700), lengthSource="registered",
                              bodyFromImage=False, fitApproved=False),
                physicalFit=False, nativeVerified=False, productionApproved=False, deviceSent=False)


def run_blouse(photo, size, length_mm, width_mm, sets, out):
    from .marker import _layouts, _new_output, _write
    from .marker_quality import build_report
    from .mobile_paper import make_mobile_pdf
    from .paper_output import render
    from .reference_photo import _CATALOG, _resolve, run_reference

    require(type(size) is int and size == 36 and type(length_mm) is int and length_mm == 700,
            "Kayıtlı bluz yalnız EUR 36 ve 700 mm numune boyuna bağlı.")
    require(type(width_mm) is int and 300 <= width_mm <= 3200 and type(sets) is int and 1 <= sets <= 10,
            "Bluz pastalı için kumaş eni veya takım sayısı geçersiz.")
    require(settings.CONFIGURED, "Kayıtlı yerel atölye gerekli.")
    root = _local(settings.WORKSPACE, folder=True)
    photo = _local(photo, limit=36)
    entry, body, dependencies, stamp, catalog = _resolve(photo, size, root)
    require(stamp == _PHOTO and entry["kinds"] == ["bluz"]
            and entry["measurements"]["bluz"]["sampleTargetsCm"]["length"] * 10 == length_mm,
            "Yalnız kayıtlı bluzun özgün fotoğrafı ve numune ölçüsü kullanılabilir.")
    target = Path(out).expanduser()
    _local(target.parent, folder=True)
    require(":" not in target.name and not target.name.endswith((" ", ".")) and not target.is_reserved(),
            "Geçersiz çıktı klasörü.")
    out = _new_output(target)
    require(not out.is_relative_to(root) and
            not any(out.is_relative_to(Path(r["path"]).parent) for r in catalog["items"]),
            "Kaynak arşivi dışında yeni bir çıktı klasörü seçin.")

    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".bluz-") as tmp:
        base = Path(tmp)
        stage, folder = base / "r", base / "m"
        batch = run_reference(photo, size, stage)
        folder.mkdir()
        pattern, review, sources, verified = _copy_study(batch, stage, folder, body, stamp)
        manifest = _read(folder / "kayit.json", sources["kayit.json"])
        for name, expected in manifest["sources"].items():
            path = _local(root / name, limit=64)
            require(path.is_relative_to(root) and dependencies.setdefault(path, expected) == expected,
                    "Bluz çizimi için kullanılan kaynaklar tutarsız.")
        _write(folder / "fotograf.json", _photo_record(entry, body, stamp, pattern["studyId"], _CATALOG))
        sources["fotograf.json"] = core.digest(folder / "fotograf.json")

        layouts = _layouts(pattern, review, sets, width_mm, folder, base)
        copies = [p for page in layouts for p in page["pieces"]]
        expected = Counter({code: qty * sets for code, qty in _COPIES.items()})
        require(Counter(p["code"] for p in copies) == expected and
                len({p["copyId"] for p in copies}) == len(copies),
                "Bluzun şablon, takım veya kesim kopyası eksik ya da yinelenmiş.")
        job = dict(schema=1, status="paper_review", model="bluz", size=size, lengthMm=length_mm,
                   widthMm=width_mm, sets=sets, templates=7, quantity=len(copies), layouts=layouts,
                   inputMode="saved", sourceLength="registered", referenceMatch="exact_sha256",
                   catalogSha256=_CATALOG, photoSha256=stamp, sources=sources,
                   reviewMetadataSha256=verified["review.json"], physicalFit=False,
                   nativeVerified=False, productionApproved=False, deviceSent=False)
        render(folder, job)
        job["previewSha256"] = core.digest(folder / "pastal.png")
        job["quality"] = build_report(job, folder)
        checks = job["quality"]["checks"]
        defects = [c["name"] for c in checks if c["status"] == "failed"]
        require(not defects, "Bluz pastalı denetiminde uyuşmazlık bulundu. " + ", ".join(defects))
        states = {c["id"]: c["status"] for c in checks}
        require(job["quality"]["productionApproved"] is False and len(checks) == len(states) == 13 and
                all(states.get(k) == "pass" for k in ("body", "inventory", "export")) and
                all(states.get(k) in ("blocked", "not_run") for k in ("design", "all-sizes", "plotter", "fit")) and
                set(states.values()) <= {"pass", "blocked", "not_run"} and
                Counter(states.values()) == Counter(job["quality"]["counts"]),
                "Bluz pastalının denetim kaydı eksik.")
        job["mobileSha256"] = core.digest(make_mobile_pdf(job, folder))
        _write(folder / "marker.json", job)

        verified.update({"pastal.pdf": job["pdfSha256"], "telefon.pdf": job["mobileSha256"],
                         "pastal.png": job["previewSha256"]})
        for i, page in enumerate(layouts, 1):
            require(page["plt"] == f"pastal-{i:02}.plt", "Bluz pafta sırası farklı.")
            verified[page["plt"]] = page["pltSha256"]
            verified[f"pafta-{i:02}.png"] = page["previewSha256"]
        require(all(core.digest(_local(path, limit=64)) == sha for path, sha in dependencies.items()) and
                all(core.digest(_local(folder / name, limit=64)) == sha
                    for name, sha in {**verified, **sources}.items()),
                "Bluz fotoğrafı, kaynak veya CAD kaydı işlem sırasında değişti.")
        require(not os.path.lexists(out), "Çıktı klasörü artık kullanımda.")
        folder.rename(out)

    outputs = dict(pdf="pastal.pdf", mobile="telefon.pdf", plt=layouts[0]["plt"],
                   preview="pastal.png", dxf="kalip.dxf", tcad="review.tcad", report="marker.json")
    return dict(folder=str(out), model="bluz", size=size, lengthMm=length_mm, widthMm=width_mm,
                sets=sets, templates=7, quantity=len(copies), photoSha256=stamp, mode=job["inputMode"],
                files={k: str(out / v) for k, v in outputs.items()},
                plotFiles=[str(out / page["plt"]) for page in layouts],
                lengthsMm=[page["lengthMm"] for page in layouts], productionApproved=False, deviceSent=False)
