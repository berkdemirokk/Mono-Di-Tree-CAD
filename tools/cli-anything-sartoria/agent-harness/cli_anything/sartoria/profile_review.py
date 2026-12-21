"""Offline comparison of the paper exporter's absolute HP-GL and declared digital limits."""
from hashlib import sha256
import json
import math
from pathlib import Path

from . import marker_quality, paper_output
from .core import _point, _strict_object
from .photo_source import _local
from .sheet import require


OFFLINE = dict(deviceQualified=False, physicalSendEnabled=False, deviceSent=False, productionApproved=False)
FORMATS = ("HPGL", "HP-GL", "HP/GL")
LIMITS = ("unitsPerMillimeter", "mediaWidthMm", "maximumJobLengthMm")


def _number(token):
    value = float(token)
    require(math.isfinite(value), "JSON içinde sonlu bir sayı gerekli.")
    return value


def _record(path):
    raw = _local(path).read_bytes()
    data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_strict_object,
                      parse_constant=_number, parse_float=_number)
    require(isinstance(data, dict), "Bir JSON nesnesi gerekli.")
    return data, sha256(raw).hexdigest()


def _capabilities(profile):
    require(type(profile["profileVersion"]) is int and profile["profileVersion"] == 1
            and isinstance(profile["capabilities"], dict), "Profil sürümü veya yetenek alanı geçersiz.")
    caps = profile["capabilities"]
    names = caps.get("formats")
    if names is None:
        names = []
    require(isinstance(names, list) and all(isinstance(f, str) and f.strip() for f in names),
            "Profilde dosya biçimlerini liste halinde belirtin.")
    limits = dict(formats=[name.strip().upper() for name in names])
    for key in LIMITS:
        value = caps.get(key)
        require(value is None or (type(value) in (int, float) and math.isfinite(value) and value > 0),
                f"{key} sonlu ve pozitif bir sayı olmalı. Bilinmiyorsa boş bırakın.")
        limits[key] = value
    unknowns = [key for key, value in limits.items() if not value]
    for key in ("origin", "axes", "paperFeed"):
        value = caps.get(key)
        if not value or (isinstance(value, str) and value.strip().casefold() in ("", "unknown", "bilinmiyor")):
            unknowns.append(key)
    return limits, unknowns


def _overall(states):
    states = set(states)
    return "mismatch" if "mismatch" in states else "unknown" if "unknown" in states else "matches"


def _compare(limits, width, length):
    def state(key, predicate):
        value = limits[key]
        return "unknown" if not value else "matches" if predicate(value) else "mismatch"
    return dict(formats=state("formats", lambda names: any(f in FORMATS for f in names)),
                unitsPerMillimeter=state("unitsPerMillimeter", lambda n: n == paper_output.UNIT),
                mediaWidthMm=state("mediaWidthMm", lambda n: width <= n),
                maximumJobLengthMm=state("maximumJobLengthMm", lambda n: length <= n))


def _page(folder, job, number, page, limits):
    width, length = page["widthMm"], page["lengthMm"]
    unit = paper_output.UNIT
    require(page["plt"] == f"pastal-{number:02}.plt" and type(width) is int and width == job["widthMm"]
            and type(length) is int and 0 < length <= 4990 and type(page["plotUnitsPerMm"]) is int
            and page["plotUnitsPerMm"] == unit and isinstance(page["material"], str) and page["material"].strip()
            and isinstance(page["pieces"], list) and page["pieces"], "Pafta kaydı, boyutu veya birimi geçersiz.")
    plot = _local(folder / page["plt"], limit=64)
    # Python's int() also accepts whitespace and digit separators outside this dialect.
    with plot.open("rb") as stream:
        for block in iter(lambda: stream.read(65536), b""):
            require(not block.translate(None, b"INSPAUD0123456789,;"), "PLT komut alfabesi geçersiz.")
    # _plot checks the actual bytes against pltSha256, command order, pen state and page bounds.
    paths = marker_quality._plot(folder, page)
    require(type(page["paths"]) is int and len(paths) == page["paths"], "PLT yol sayısı değişti.")
    ruler = []
    for (role, expected), actual in zip(paper_output.paths(job, page, number), paths, strict=True):
        require(all(_point(p) and 0 <= p[0] <= width and 0 <= p[1] <= length for p in expected)
                and marker_quality._units(expected, page) == actual,
                f"Pafta {number} PLT çizgileri ve pastal kaydı uyuşmuyor.")
        if role == "ruler" and len(ruler) < 2:
            ruler.append(actual)
    # Measure the two axes from their actual plotted strokes. An arbitrary
    # 100 mm line elsewhere on the sheet cannot stand in for the ruler.
    ((x, y), (x1, y1)), ((x2, y2), end) = ruler
    axes = [(x1-x)/unit, (y2-y)/unit]
    require(end == (x, y) and y == y1 and x == x2 and axes == [100, 100],
            "PLT yatay ve dikey ölçü cetvelleri geçersiz.")
    xs, ys = zip(*(point for line in paths for point in line))
    checks = _compare(limits, width, length)
    return dict(model=job["model"], size=job["size"], page=number, material=page["material"],
                widthMm=width, lengthMm=length, format="HPGL", unitsPerMillimeter=unit,
                pltSha256=page["pltSha256"], paths=len(paths), rulerMm=axes,
                boundsUnits=[min(xs), min(ys), max(xs), max(ys)],
                checks=checks, status=_overall(checks.values()))


def _job(path, index, limits):
    folder = _local(Path(path), folder=True)
    job, stamp = _record(folder / "marker.json")
    require(type(job["schema"]) is int and job["schema"] == 1 and job["status"] == "paper_review"
            and all(job[k] is False for k in ("deviceSent", "productionApproved", "physicalFit"))
            and job["inputMode"] in ("generated", "saved") and isinstance(job["model"], str) and job["model"]
            and type(job["size"]) is int and job["size"] in range(32, 63, 2)
            and type(job["sets"]) is int and 1 <= job["sets"] <= 10
            and type(job["widthMm"]) is int and 300 <= job["widthMm"] <= 3200
            and type(job["lengthMm"]) is int and job["lengthMm"] > 0,
            "Geçerli bir kâğıt numunesi ve ölçüleri gerekli.")
    pages = job["layouts"]
    require(isinstance(pages, list) and type(job["quantity"]) is int and
            1 <= len(pages) <= job["quantity"] == sum(len(p["pieces"]) for p in pages),
            "Pafta listesi veya parça sayısı geçersiz.")
    return [dict(_page(folder, job, i, page, limits), job=index, markerSha256=stamp)
            for i, page in enumerate(pages, 1)]


def review_profile(profile_path, job_paths):
    """Compare declarations and files only. An invalid file raises ValueError, never a partial match."""
    try:
        profile, stamp = _record(Path(profile_path))
        limits, unknowns = _capabilities(profile)
        pages = [page for i, job in enumerate(job_paths, 1) for page in _job(job, i, limits)]
        require(pages, "En az bir pastal klasörü gerekli.")
    except marker_quality._Issue as exc:
        raise ValueError(str(exc)) from exc
    except (OSError, KeyError, TypeError, UnicodeError, AttributeError, IndexError,
            ArithmeticError, RecursionError, json.JSONDecodeError) as exc:
        raise ValueError("Profil, marker.json veya PLT dosyası eksik ya da geçersiz.") from exc
    return dict(ok=True, status=_overall(p["status"] for p in pages), pages=pages,
                profileSha256=stamp, limits=limits, unknowns=unknowns,
                commands=["IN", "SP1", "PA", "PU", "PD", "SP0"], paperScaleVerified=False,
                scope="Yalnız HP-GL biçimi, birim, pafta eni ve boyu karşılaştırıldı. "
                      "Cihaz, orijin, eksenler, kâğıt besleme ve fiziksel ölçek doğrulanmadı.",
                **OFFLINE)
