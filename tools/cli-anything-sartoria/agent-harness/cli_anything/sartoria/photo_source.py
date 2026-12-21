"""Resolve an exact local photo study, or run the installed flat-lay engine."""
from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import subprocess

from . import settings
from .atolye import _validate
from .core import _strict_object, digest
from .sheet import require


def _local(path: Path, *, folder=False, limit=32) -> Path:
    path = Path(path).expanduser()
    require(not str(path).startswith(("//", "\\\\")) and
            not any(":" in part for part in path.parts if part != path.anchor),
            "Yalnız yerel dosya veya klasör seçin.")
    path = Path(os.path.abspath(path))
    if os.name == "nt":
        import ctypes
        require(ctypes.windll.kernel32.GetDriveTypeW(path.anchor) in (2, 3, 6)
                and not path.is_reserved(), "Yerel bir sürücü seçin.")
    for part in (*reversed(path.parents), path):
        require(not part.is_symlink() and not getattr(part, "is_junction", lambda: False)(),
                "Yönlendirilmiş dosya veya klasör kullanılamaz.")
    require(path.resolve(strict=True) == path, "Kaynak yolu yönlendirilmiş.")
    if folder:
        require(path.is_dir(), "Fotoğraf kaydı için bir klasör seçin.")
    else:
        require(path.is_file() and 0 < path.stat().st_size <= limit * 1024**2,
                f"{path.name} geçersiz, boş veya {limit} MB sınırını aşıyor.")
    return path


def _read(path, expected=None):
    raw = _local(path).read_bytes()
    if expected is not None:
        require(hashlib.sha256(raw).hexdigest() == expected, f"{path.name} içeriği değişmiş.")
    try:
        data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_strict_object)
    except ValueError as error:
        raise ValueError(f"{path.name} geçerli ve tekil alanlı bir JSON kaydı değil.") from error
    require(isinstance(data, dict), "Fotoğraf kaydı okunamadı.")
    return data


def _photo_identity(path):
    # Match gorsel.photo/pixels, including EXIF rotation and alpha on white.
    # A rewritten file stamp alone must not bind a different image to a study.
    from PIL import Image, ImageOps
    raw = path.read_bytes()
    try:
        with Image.open(io.BytesIO(raw), formats=("JPEG", "PNG", "WEBP", "BMP")) as source:
            require(source.width * source.height <= 32_000_000 and min(source.size) >= 64
                    and getattr(source, "n_frames", 1) == 1, "Tek kareli bir ürün fotoğrafı seçin.")
            image = ImageOps.exif_transpose(source)
            if "A" in image.getbands() or "transparency" in image.info:
                image = Image.alpha_composite(Image.new("RGBA", image.size, "white"), image.convert("RGBA"))
            stamp = hashlib.sha256(str(image.size).encode("ascii"))
            stamp.update(image.convert("RGB").tobytes())
            return hashlib.sha256(raw).hexdigest(), stamp.hexdigest(), list(image.size)
    except (Image.DecompressionBombError, SyntaxError, OSError) as error:
        raise ValueError("Fotoğraf okunamadı veya boyut sınırını aşıyor.") from error


def _verify(folder, identity, size, length_mm, record=None):
    fingerprint, pixels, resolution = identity
    folder = _local(folder, folder=True)
    manifest = _local(folder / "kayit.json")
    manifest_hash = digest(manifest)
    verified = _read(manifest, manifest_hash)
    require(record is None or record == verified, "Seçilen fotoğraf kaydı değişmiş.")
    record = verified
    files = record["files"]
    require(all(isinstance(files.get(f), str) for f in ("fotograf.json", "kalip.json", "kalip.dxf")),
            "Fotoğraf ve kalıp dosyalarının doğrulama bilgisi eksik.")
    photo = _read(folder / "fotograf.json", files["fotograf.json"])
    pattern = _read(folder / "kalip.json", files["kalip.json"])
    require(digest(_local(folder / "kalip.dxf", limit=64)) == files["kalip.dxf"],
            "Kayıtlı kalıp çizimi değişmiş.")
    trace, decision, request = photo["trace"], photo["decision"], record["request"]
    require(fingerprint == record["photoSha256"] == trace["inputSha256"]
            and pixels == trace["pixelSha256"] and resolution == trace["sourceResolution"],
            "Fotoğraf seçilen kalıp kaydıyla eşleşmiyor.")
    require(record["studyOnly"] is True and record["basis"] == "study_only"
            and decision["bodyFromImage"] is False and decision["fitApproved"] is False
            and decision["lengthSource"] in ("girilen", "örnek")
            and all(d[k] is False for d in (record, photo, pattern)
                    for k in ("productionApproved", "nativeVerified", "physicalFit")),
            "Numune kaydının ölçü veya onay bilgileri geçersiz.")
    require(isinstance(photo["drawingId"], str) and photo["drawingId"]
            and photo["drawingId"] == record["drawingId"] == pattern["studyId"],
            "Fotoğraf ve çizim kimlikleri eşleşmiyor.")
    kind = pattern["kind"]
    expected = {"olcupantolon": "pantolon", "duzetek": "etek", "etek": "etek"}
    # Same category/outline agreement as siluel.analyse. Its viewHint is only
    # a suggestion and does not establish which side of the garment is visible.
    margin = trace["modelClass"]["margin"]
    require(kind in expected and kind == record["kind"] == decision["kind"] == request["model"]
            and expected[kind] == trace["kind"] == trace["modelClass"]["code"]
            and trace["choice"] in ("auto", trace["kind"])
            and type(margin) in (int, float) and (.007 if trace["choice"] == "auto" else .002) <= margin < float("inf")
            and (kind == "etek") is trace.get("sector", False),
            "Giysi türü belirsiz veya kalıpla uyuşmuyor.")
    require(all(type(d["size"]) is int and d["size"] == size for d in
                (pattern, record, decision, request))
            and pattern["body"] == decision["row"] and pattern["body"]["eur"] == size,
            "Kayıt seçilen EUR bedeniyle eşleşmiyor.")
    require(settings.CONFIGURED, "EUR doğrulaması için kayıtlı SARTORIA_WORKSPACE gerekli.")
    table = _local(settings.WORKSPACE / "NEW_MODEL_BODY_STANDARD.json")
    expected_hashes = [v for k, v in record["dependencies"].items() if Path(k).name == table.name]
    require(len(expected_hashes) == 1 and isinstance(expected_hashes[0], str),
            "Kalıbın EUR tablosu kaydı eksik veya belirsiz.")
    standard = _read(table, expected_hashes[0])
    require(standard["id"] == "user-eur-body-20261112" and standard["unit"] == "cm"
            and standard["measurementKind"] == "full-body-circumferences"
            and [r for r in standard["sizes"] if r["eur"] == size] == [pattern["body"]],
            "Kalıp, güncel EUR vücut ölçüleriyle uyuşmuyor.")
    lo, hi = (980, 1190) if kind == "olcupantolon" else (560, 850)
    require(lo <= length_mm <= hi and pattern["units"] == "mm" and pattern["params"]["lengthMm"] == length_mm
            and decision["inputs"]["lengthMm"] == length_mm,
            "Kayıt girilen bitmiş boyla eşleşmiyor.")
    require(record["options"] == pattern["params"] and request["inputs"] == decision["inputs"]
            and all(pattern["params"][k] == v for k, v in decision["inputs"].items())
            and pattern["totals"] == record["totals"], "Kalıp parametreleri veya adetleri uyuşmuyor.")
    pieces = pattern["pieces"]
    require(len(pieces) == len({p["id"] for p in pieces}) == pattern["totals"]["templates"] > 0
            and all(type(p["quantity"]) is int and p["quantity"] > 0 for p in pieces)
            and sum(p["quantity"] for p in pieces) == pattern["totals"]["units"],
            "Kalıp şablonları ve kesim adetleri uyuşmuyor.")
    stamps = {f: files[f] for f in ("fotograf.json", "kalip.json", "kalip.dxf")}
    stamps["kayit.json"] = manifest_hash
    if os.path.lexists(folder / "marker.json"):
        marker = _read(folder / "marker.json")
        require(marker["sources"] == stamps and marker["photoSha256"] == fingerprint
                and marker["model"] == kind and marker["size"] == size and marker["lengthMm"] == length_mm,
                "Pastal kopyasının kaynakları veya ölçüleri değişmiş.")
    require(all(digest(_local(folder / name, limit=64)) == stamp for name, stamp in stamps.items()),
            "Fotoğraf kaydı doğrulama sırasında değişti.")
    return folder


def _find(identity, size, length_mm):
    if not settings.CONFIGURED:
        return None
    root = settings.WORKSPACE / "outputs/kalip-atolyesi/Foto-numuneleri"
    if not root.exists():
        return None
    matches = []
    for item in sorted(_local(root, folder=True).iterdir()):
        if item.name.startswith("."):
            continue
        try:
            rec = _read(item / "kayit.json")
            wanted = (rec["photoSha256"], rec["size"], rec["options"]["lengthMm"])
        except (OSError, KeyError, TypeError, ValueError, RecursionError):
            continue
        if wanted == (identity[0], size, length_mm):
            matches.append(_verify(item, identity, size, length_mm, rec))
    require(len(matches) <= 1, "Birden fazla eşleşme var. Kayıt klasörünü --sheet ile seçin.")
    return matches[0] if matches else None


# The engine's standalone CLI defaults to its own archive. Bind dest explicitly
# and load code exclusively from the configured installation in an isolated child.
_WORKER = """
import json, sys
from pathlib import Path
engine, photo, size, length, dest = sys.argv[1:]
sys.path.insert(0, str(Path(engine).parent))
import fotokalip
if Path(fotokalip.__file__).resolve() != Path(engine):
    raise RuntimeError('Beklenmeyen fotoğraf motoru.')
try:
    result = fotokalip.run(Path(photo), int(size), 'auto', int(length), dest=Path(dest))
except ValueError as error:
    result = {'ok': False, 'message': str(error)[:350]}
print(json.dumps(result))
"""


def _generate(photo, size, length_mm, work):
    require(settings.CONFIGURED, "Eşleşen kayıt bulunamadı. Yerel fotoğraf motoru kurulu değil.")
    root = _local(settings.WORKSPACE, folder=True)
    _validate(root)
    engine = _local(root / "tools/kalip_atolye/duzfoto/fotokalip.py")
    dest = _local(work, folder=True) / "foto-numune"
    protected = (root / "tools", root / "outputs/kalip-atolyesi/Foto-numuneleri",
                 *(Path("C:/") / name for name in ("WearCadfe", "Hpgl", "Nester", "Nester1", "NST")))
    require(not any(dest.is_relative_to(p) for p in protected),
            "Kaynak veya makine klasöründe yeni fotoğraf çalışması oluşturulamaz.")
    dest.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PYTHON")}
    env.update(TEMP=str(dest), TMP=str(dest), TMPDIR=str(dest), PYTHONDONTWRITEBYTECODE="1",
               PYTHONNOUSERSITE="1", PYTHONSAFEPATH="1")
    result = subprocess.run(
        [str(settings.PYTHON), "-I", "-B", "-X", "utf8", "-c", _WORKER,
         str(engine), str(photo), str(size), str(length_mm), str(dest)],
        cwd=dest, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=190,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    require(result.returncode == 0, "Fotoğraf okunamadı veya yerel tanıma motoru çalıştırılamadı.")
    reply = json.loads(result.stdout)
    require(reply["ok"] is True, reply.get("message") or "Giysi güvenle tanınamadı.")
    folder = _local(Path(reply["folder"]), folder=True)
    require(folder.parent == dest, "Fotoğraf motoru beklenmeyen klasör döndürdü.")
    return folder


def resolve_photo(photo: Path, size: int, length_mm: int, sheet: Path | None, work: Path) -> Path:
    """Return a validated study directory. An explicit sheet never falls back."""
    try:
        require(settings.CONFIGURED, "EUR doğrulaması için kayıtlı SARTORIA_WORKSPACE gerekli.")
        _local(settings.WORKSPACE, folder=True)
        photo = _local(photo, limit=36)
        require(photo.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp", ".bmp"},
                "JPEG, PNG, WebP veya BMP fotoğrafı seçin.")
        require(type(size) is int and size in range(32, 63, 2), "32–62 arası çift EUR bedeni seçin.")
        require(type(length_mm) is int and (560 <= length_mm <= 850 or 980 <= length_mm <= 1190),
                "Kemer dahil yan boy etekte 560–850 mm, pantolonda 980–1190 mm olmalı.")
        identity = _photo_identity(photo)
        folder = _find(identity, size, length_mm) if sheet is None else None
        if folder is None:
            source = sheet if sheet is not None else _generate(photo, size, length_mm, work)
            folder = _verify(source, identity, size, length_mm)
        require(digest(photo) == identity[0], "Fotoğraf işlem sırasında değişti.")
        return folder
    except subprocess.TimeoutExpired as error:
        raise ValueError("Yerel fotoğraf motoru süre sınırını aştı.") from error
    except (OSError, AttributeError, ImportError, KeyError, TypeError, UnicodeError, json.JSONDecodeError,
            RuntimeError, OverflowError) as error:
        raise ValueError("Yerel fotoğraf, kalıp kaydı veya motor dosyaları eksik ya da geçersiz.") from error
