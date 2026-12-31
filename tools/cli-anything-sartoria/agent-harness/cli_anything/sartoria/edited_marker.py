"""Make a new paper marker from an identifiable edited template in a photo job."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

from . import core, marker, marker_page, marker_quality, paper_output, settings
from .photo_source import _local
from .sheet import require


def _drawing_libraries():
    runtime = (settings.WORKSPACE / "work/kalip-ustalik/runtime").resolve(strict=True)
    if str(runtime) not in sys.path:
        sys.path.insert(0, str(runtime))
    import ezdxf
    import shapely
    for module in (ezdxf, shapely):
        require(Path(module.__file__).resolve().is_relative_to(runtime),
                "Pafta çizim kitaplığı atölye ortamıyla eşleşmiyor.")
    return ezdxf, shapely


def _dxf(ezdxf, path, job, page, number):
    """Write one drawing in mm, then read back every ordered path in sheet coordinates."""
    roles = {"cut":"CUT", "fold":"FOLD", "mark":"MARK", "grain":"GRAIN", "text":"TEXT", "ruler":"RULER"}
    lines = list(paper_output.paths(job, page, number))
    drawing = ezdxf.new("R2010", units=4)
    for layer in roles.values():
        drawing.layers.add(layer)
    drawing.header["$MEASUREMENT"] = 1
    space = drawing.modelspace()
    height = page["lengthMm"]
    for role, points in lines:
        closed = role == "cut"
        vertices = points[:-1] if closed else points
        space.add_lwpolyline([(x, height-y) for x, y in vertices], close=closed,
                             dxfattribs={"layer":roles[role]})
    drawing.saveas(path)
    read = ezdxf.readfile(path)
    require(read.units == 4, "Pafta DXF birimi mm olmalı.")
    delta = 0.0
    for entity, (role, points) in zip(read.modelspace(), lines, strict=True):
        closed = role == "cut"
        require(entity.dxftype() == "LWPOLYLINE" and entity.dxf.layer == roles[role]
                and entity.closed == closed, "Pafta DXF katmanı veya yol kapanışı farklı.")
        vertices = points[:-1] if closed else points
        for (x,y), (a,b) in zip(entity.get_points("xy"), vertices, strict=True):
            delta = max(delta, abs(x-a), abs(height-y-b))
    require(delta < 1e-6, "Pafta DXF noktası düzenlenmiş CAD yerleşiminden ayrıldı.")
    page.update(dxf=path.name, dxfSha256=core.digest(path), maxDxfAxisMm=delta)


def _measure_layouts(folder, job):
    ezdxf, shapely = _drawing_libraries()
    copies = []
    for index, page in enumerate(job["layouts"], 1):
        _dxf(ezdxf, folder/f"pastal-{index:02}.dxf", job, page, index)
        plotted = marker_quality._plot(folder, page)
        for part in page["pieces"]:
            ring = shapely.Polygon(part["cut"])
            require(ring.is_valid and ring.area > 0, "Düzenlenmiş kesim çevresi geçersiz.")
            # Allow numerical transforms on a shared boundary, not an allowance or fit tolerance.
            inside = ring.buffer(1e-6)
            for line in [part["grain"], *[m["path"] for m in paper_output._marks(part)]]:
                require(inside.covers(shapely.LineString(line)), "İplik veya iç işaret kesim sınırından taşıyor.")
            marker_quality._label_inside(part, page, plotted)
            copies.append(part["copyId"])
    require(len(set(copies)) == len(copies) == job["quantity"], "Pastal kopya kimlikleri uyuşmuyor.")


def _quality(original, job):
    size = job["size"]
    body = job["bodyReference"]
    measured = {
        "body": (f"EUR {size} · Vücut referansı · Göğüs {body['bustCm']:g}, bel {body['waistCm']:g}, "
                 f"basen {body['hipCm']:g} cm. Kalıbın ve iç çizgilerin beden etiketleri doğrulandı."),
        "inventory": f"{job['quantity']} kesim kopyası güncel yerleşimde ayrı sayıldı.",
        "labels": "Çizilecek iç işaretler, iplik ve PLT etiketleri güncel kesim sınırında.",
        "export": "PDF, PLT ve DXF yeniden okundu. Noktalar güncel kesim yerleşimiyle eşleşti.",
    }
    messages = {
        "plotter": "Cihaz profili, kâğıt ve basılı cetvel kontrolü bekliyor.",
        "fit": "Düzenlenmiş kalıp kumaşta denenmedi.",
        "all-sizes": "Bu düzenleme yalnız seçilen beden için ölçüldü.",
        "allowance": "Düzenleme sonrası NET–CUT kenar payları yeniden doğrulanmalı.",
        "closure": "Yeni geometri için pens ve katlı kapanış kontrolü bekliyor.",
    }
    rows = []
    for source in original["quality"]["checks"]:
        code = source["id"]
        state = "pass" if code in measured else "not_run" if code in ("fit", "all-sizes") else "blocked"
        row = dict(id=code, name=source["name"], status=state,
                   message=measured.get(code) or messages.get(code, "Düzenlenmiş kalıpta bu kontrol yeniden yapılmalı."))
        if code == "body":
            changes = job["changes"]
            require(changes["checkedTemplates"] == job["templates"], "Beden denetiminde şablon adedi uyuşmuyor.")
            row["evidence"] = dict(source["evidence"], checkedPaths=changes["checkedPaths"],
                                   checkedTemplates=changes["checkedTemplates"], editedCadSha256=job["editedCadSha256"],
                                   sourceMarkerSha256=job["sourceMarkerSha256"])
        rows.append(row)
    require(len(rows) == 13 and set(measured) <= {r["id"] for r in rows}, "13 denetim kaydı gerekli.")
    return dict(schema=1, productionApproved=False, counts={s:sum(r["status"] == s for r in rows) for s in ("pass", "blocked", "failed", "not_run")}, checks=rows)


def create(job_folder, edited_tcad, out):
    from .edited_geometry import read_edited
    from .mobile_paper import make_mobile_pdf
    source = _local(job_folder, folder=True)
    edited = _local(edited_tcad, limit=64)
    require(edited.suffix.lower() == ".tcad", "Düzenlenmiş TCAD dosyasını seçin.")
    raw_out = Path(out).expanduser()
    _local(raw_out.parent, folder=True)
    require(":" not in raw_out.name and not raw_out.name.endswith((" ", ".")) and not raw_out.is_reserved(),
            "Yeni bir yerel çıktı klasörü gerekli.")
    output = marker._new_output(raw_out)
    require(not output.is_relative_to(source), "Özgün fotoğraf işinin dışında yeni bir klasör seçin.")
    inputs = marker_page._inputs(source, 1, verify_body_record=True)
    original, original_pattern, _, stamps = inputs
    require(original["model"] in ("olcupantolon","duzetek"), "Temel etek veya ölçülü pantolon şablonunu seçin.")
    edited_hash = core.digest(edited)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".cad-pastal-") as stage:
        work = Path(stage)
        folder = work/"result"
        folder.mkdir()
        snapshot = folder/"saved.tcad"
        shutil.copyfile(edited, snapshot)
        require(core.digest(snapshot) == edited_hash, "TCAD kopyalanırken değişti.")
        data, review, changes = read_edited(source, snapshot, inputs=inputs)
        require(bool(changes["changedPieces"]), "Kalıpta anlamlı bir CAD değişikliği bulunamadı.")
        layouts = marker._layouts(data, review, original["sets"], original["widthMm"], folder, work)
        job = dict(schema=1, kind="edited-marker", status="edited_paper_review", inputMode="edited-cad",
                   model=original["model"], size=original["size"], sets=original["sets"],
                   widthMm=original["widthMm"], lengthMm=original["lengthMm"], lengthSource="source_order_target",
                   bodyReference=original_pattern["body"],
                   templates=review["templates"], quantity=review["quantity"]*original["sets"], layouts=layouts,
                   sourceMarkerSha256=stamps["marker.json"], editedCadSha256=edited_hash, changes=changes,
                   physicalFit=False, deviceSent=False, productionApproved=False)
        paper_output.render(folder, job)
        _measure_layouts(folder, job)
        job["quality"] = _quality(original, job)
        make_mobile_pdf(job, folder)
        job["files"] = {f.name:core.digest(f) for f in sorted(folder.iterdir())}
        marker._write(folder/"edited-marker.json", job)
        manifest_digest = core.digest(folder/"edited-marker.json")
        marker_page._verify_files(source, stamps)
        require(core.digest(edited) == edited_hash and not os.path.lexists(output),
                "TCAD değişti veya yeni klasör kullanımda.")
        folder.rename(output)
    return dict(folder=str(output), marker=str(output/"edited-marker.json"), markerSha256=manifest_digest,
                editedCadSha256=edited_hash,
                sourceMarkerSha256=job["sourceMarkerSha256"], productionApproved=False, deviceSent=False)
