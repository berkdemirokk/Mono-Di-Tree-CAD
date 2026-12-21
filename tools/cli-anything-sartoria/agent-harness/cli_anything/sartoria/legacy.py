"""Recover only recognized older dialects into an isolated, reversible review folder."""
import hashlib
import json
import re
import tempfile
import uuid
from pathlib import Path

from .core import _check, _strict_object, digest, inspect, local_file


def _decode(raw):
    def invalid_number(_):
        raise ValueError("Sayısal alan geçersiz.")
    value = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_strict_object,
                       parse_constant=invalid_number)
    _check(isinstance(value, list) and len(value) == 2 and type(value[0]) is int and
           value[0] in (5, 10, 11) and type(value[1]) is dict, "Tanınmayan eski proje biçimi.")
    return value


def _prepare(version, document, stamp):
    pieces = document["Pieces"]
    _check(isinstance(pieces, list) and 0 < len(pieces) <= 10000 and
           all(type(p) is dict for p in pieces), "Geçersiz parça listesi.")
    changes = []
    if version == 5:
        _check(set(document) == {"Name", "Pieces"} and all("Id" not in p for p in pieces),
               "Yalnız tüm kimlikleri eksik eski seçimler kopyalanabilir.")
        document["GradingRules"] = []
        for i, p in enumerate(pieces):
            p["Id"] = str(uuid.uuid5(uuid.NAMESPACE_URL, f"tcad:{stamp}:Pieces/{i}"))
            changes.append(dict(path=f"Pieces[{i}].Id", action="new_review_id", id=p["Id"]))
    else:
        _check(document.get("GradingRules") == [] and all("Id" in p for p in pieces),
               "Serileme veya kimlikler bu kopya türüne uygun değil.")
        _check("NestingSnapshot" not in document or type(document["NestingSnapshot"]) is dict,
               "Pastal geçmişi boş veya geçersiz.")
        nesting = document.pop("NestingSnapshot", None)
        if nesting is not None:
            # Keep the entire historical layout (including untrusted text) only in
            # the byte-for-byte archive. It must not become an active work order.
            expected = "WorkOrderHistory" if version == 11 else "RotationTrace"
            _check(type(nesting) is dict and type(nesting.get(expected)) is dict and
                   set(nesting) <= {"FabricWidth", "UsedLength", "Gap", "EdgeMargin",
                                    "Algorithm", "LayoutFingerprint", "Placements", expected},
                   "Desteklenmeyen pastal geçmişi.")
            if version == 11:
                _check(set(nesting[expected]) == {"ModelCode", "SourceText", "SizeQuantities",
                                                  "PieceQuantities", "Source"},
                       "Tanınmayan iş emri.")
            changes.append(dict(path="NestingSnapshot", action="archive_only",
                                fields=sorted(nesting), history=expected))
        if version == 11:
            _check(nesting is not None, "Eski iş emri bulunamadı.")
        else:
            panels = [("Pieces", pieces)]
            if nesting is not None:
                trace = nesting["RotationTrace"]
                for key in ("SourcePieces", "LayoutPieces"):
                    panels.append((f"NestingSnapshot.RotationTrace.{key}", trace[key]))
            found = False
            for path, group in panels:
                for i, p in enumerate(group):
                    _check("Darts" not in p, "Pensli v10 için standart açma yolunu kullanın.")
                    if "ExperimentalALine" not in p:
                        continue
                    ext = p.pop("ExperimentalALine")
                    _check(type(ext) is dict and set(ext) == {"Algorithm", "Side", "SourceSha256"}
                           and ext["Algorithm"] == "A-04.lower-section.experimental.v1"
                           and ext["Side"] in ("front", "back")
                           and re.fullmatch("[0-9a-fA-F]{64}", ext["SourceSha256"]),
                           "Tanımsız deneysel kalıp kaydı.")
                    found = True
                    changes.append(dict(path=f"{path}[{i}].ExperimentalALine", action="archive_only"))
            _check(found, "Eski A-04 kaydı bulunamadı.")
    _check(all(set(p) <= {"Name", "Id", "Points", "Metadata", "Closed", "Grainline"} and
               {"Name", "Closed", "Points"} <= set(p) for p in pieces) and
           set(document) == {"Name", "Pieces", "GradingRules"},
           "Bu dönüştürücünün koruyamadığı alan var.")
    # Only the explicitly supported active fields survive in review.tcad.
    target = 4 if any("Grainline" in p for p in pieces) else 2 if any("Metadata" in p for p in pieces) else 1
    return target, changes


def recover_copy(source, destination):
    source = local_file(source, (".tcad",))
    out = Path(destination).expanduser().absolute()
    _check(out.parent.is_dir() and not out.exists() and not out.is_symlink(),
           "Mevcut klasöre yazılmaz. Yeni bir klasör adı belirtin.")
    raw = source.read_bytes()
    stamp = hashlib.sha256(raw).hexdigest()
    version, document = _decode(raw)
    target, changes = _prepare(version, document, stamp)
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".tcad-review-") as staging:
        folder = Path(staging) / "copy"
        folder.mkdir()
        archive = folder / "original.tcad"
        archive.write_bytes(raw)
        review = folder / "review.tcad"
        review.write_text(json.dumps([target, document], allow_nan=False, ensure_ascii=False), "utf8")
        # The Windows reader is the authority. No alternate load path in the editor.
        loaded = inspect(review, coordinates=True)
        pieces = document["Pieces"]
        _check(len(loaded["pieces"]) == len(pieces), "Parça sayısı farklı.")
        for p, observed in zip(pieces, loaded["pieces"]):
            _check(str(uuid.UUID(p["Id"])) == observed["id"] and p["Name"] == observed["name"]
                   and p["Closed"] is observed["closed"]
                   and [[v["X"], v["Y"]] for v in p["Points"]] == observed["xy"],
                   "Kimlik, yön veya koordinat değişti.")
        result = dict(status="review_only", productionApproved=False, sourceSha256=stamp,
                      reviewSha256=loaded["fileHash"], version=version, reviewVersion=target,
                      pieceCount=len(pieces), changes=changes,
                      notice="Sadece inceleme. Geçmiş ve kaynak alanları original.tcad içinde korunur. Kesim onayı yok.")
        (folder / "review.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), "utf8")
        _check(digest(source) == digest(archive) == stamp and digest(review) == loaded["fileHash"],
               "İşlem sırasında dosya değişti.")
        _check(not out.exists() and not out.is_symlink(), "Hedef klasör artık mevcut.")
        folder.rename(out)
    return result
