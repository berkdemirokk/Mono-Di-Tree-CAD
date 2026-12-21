"""Read the local Atölye catalog and request paper studies from its existing CLI."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import re
import subprocess


from .settings import WORKSPACE, PYTHON, CONFIGURED
_TOOLS = WORKSPACE / "tools/kalip_atolye"
_OUTPUT = WORKSPACE / "outputs/kalip-atolyesi/cizimler"
_POLICIES = {
    "NEW_MODEL_BODY_STANDARD.json": "user-eur-body-20261112",
    "FABRIC_PATTERN_POLICY.json": "fabric-pattern-policy-20261112",
    "BOOK_PATTERN_POLICY.json": "book-pattern-policy-20261114",
}

# OPTIONS and TARGETS are constructed dynamically by several garment families.
# Read only the trusted engine's registry, never a module named by a CLI argument.
_REGISTRY = """
import importlib, json, sys
from pathlib import Path
here = Path.cwd() / 'tools/kalip_atolye'
sys.path.insert(0, str(here))
import atolye
models = []
for code, label in atolye.TYPES.items():
    source = here / (code + '.py')
    if not code.isidentifier() or source.resolve(strict=True) != source:
        raise ValueError('Geçersiz model kaynağı')
    module = importlib.import_module(code)
    if Path(module.__file__) != source:
        raise ValueError('Beklenmeyen model modülü')
    models.append([code, label, code in atolye.GRADED, module.OPTIONS, getattr(module, 'TARGETS', {})])
print(json.dumps(models, ensure_ascii=False, allow_nan=False))
"""


def _read(path: Path) -> dict:
    if not path.is_file() or path.resolve() != path:
        raise ValueError(f"Atölye dosyası eksik veya yönlendirilmiş: {path.name}")
    record = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(record, dict):
        raise ValueError(f"Geçersiz Atölye kaydı: {path.name}")
    return record


def _validate(root: Path) -> list[dict]:
    if not CONFIGURED:
        raise ValueError("Yerel üretim için SARTORIA_WORKSPACE gerekli.")
    if Path(root).resolve() != WORKSPACE or WORKSPACE.resolve() != WORKSPACE:
        raise ValueError("Yalnız kayıtlı CAD çalışma klasörü kullanılabilir.")
    for source in (PYTHON, _TOOLS / "atolye.py", _TOOLS / "seri.py", _TOOLS / "Atolye.cs"):
        if not source.is_file() or source.resolve() != source:
            raise ValueError(f"Atölye kaynağı bulunamadı veya yönlendirilmiş: {source.name}")
    runtime = WORKSPACE / "work/kalip-ustalik/runtime"
    if not runtime.is_dir() or runtime.resolve() != runtime:
        raise ValueError("Atölye çalışma kitaplığı bulunamadı.")
    docs = {name: _read(WORKSPACE / name) for name in _POLICIES}
    if any(docs[name].get("id") != ref for name, ref in _POLICIES.items()):
        raise ValueError("Atölye politika kimlikleri uyuşmuyor.")
    book = docs["BOOK_PATTERN_POLICY.json"]
    for field, path in (("modelRecordTemplate", "PATTERN_METHOD_RECORD_TEMPLATE.json"),
                        ("sourceRegistry", "work/book-methods-20261114/source-registry.json")):
        if book.get(field) != path or _read(WORKSPACE / path).get("policyId") != book["id"]:
            raise ValueError("Kitap yöntemi ve kaynak kaydı uyuşmuyor.")
    body = docs["NEW_MODEL_BODY_STANDARD.json"]
    rows = body.get("sizes")
    if (body.get("unit") != "cm" or body.get("measurementKind") != "full-body-circumferences"
            or not isinstance(rows, list) or not rows):
        raise ValueError("EUR vücut ölçüsü tablosu geçersiz.")
    seen = set()
    for row in rows:
        if (not isinstance(row, dict) or type(row.get("eur")) is not int
                or row["eur"] not in range(32, 63, 2) or row["eur"] in seen
                or any(type(row.get(k)) not in (int, float) or not 0 < row[k] < math.inf
                       for k in ("bustCm", "waistCm", "hipCm"))):
            raise ValueError("EUR ölçü satırı geçersiz veya tekrarlı.")
        seen.add(row["eur"])
    return rows


def _run(args: list[str], timeout: int):
    # The engine invokes a second interpreter. Do not pass ambient Python paths to it.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PYTHON")}
    env.update(PYTHONNOUSERSITE="1", PYTHONSAFEPATH="1")
    try:
        proc = subprocess.run(
            [str(PYTHON), "-I", "-X", "utf8", "-B", *args], cwd=WORKSPACE, env=env,
            stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Atölye süre sınırını aştı.") from exc
    if proc.returncode:
        raise RuntimeError(proc.stderr.strip()[-1200:] or "Atölye çalıştırılamadı.")
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError("Atölye geçerli JSON döndürmedi.") from exc


def catalog(root: Path) -> dict:
    """Return supported EUR sizes and inclusive input ranges, without drafting."""
    rows = _validate(root)
    sizes = sorted(row["eur"] for row in rows)
    # Three optional trouser targets only have their labels in the desktop client.
    labels = dict(re.findall(r'new Option\("(\w+)","([^"]+)"',
                             (_TOOLS / "Atolye.cs").read_text(encoding="utf-8-sig")))
    models = []
    for code, label, graded, options, targets in _run(["-c", _REGISTRY], 30):
        fields = {}
        for key, spec in {**options, **targets}.items():
            unit = {"arcDeg": "degree", "backEasePct": "%", "shoulderSplitPct": "%"}.get(key)
            if not key.isidentifier() or (not unit and not key.endswith("Mm")):
                raise RuntimeError(f"Ölçü birimi tanımsız: {key}")
            fields[key] = {
                "label": spec[0] if len(spec) > 2 else labels.get(key, key),
                "unit": unit or "mm", "min": spec[-2], "max": spec[-1],
                # seri.py permits these shared --olcu keys. Personal targets are separate.
                "series": graded and (key in options or code == "olcupantolon"),
            }
        models.append({"code": code, "label": label, "series": graded,
                       "sizes": sizes if graded else [s for s in sizes if s == 36],
                       "options": fields})
    return {"basis": "study_only", "models": models, "bodyRowsCm": rows}


def _measurements(entry: dict, values: list[str], series: bool) -> dict[str, float]:
    parsed = {}
    for item in values:
        if not isinstance(item, str) or item.count("=") != 1:
            raise ValueError("Ölçü biçimi ad=sayı olmalı.")
        key, text = item.split("=")
        spec = entry["options"].get(key)
        if spec is None or key in parsed:
            raise ValueError(f"Bilinmeyen veya tekrarlı ölçü: {key}")
        if series and not spec["series"]:
            raise ValueError(f"Bu ölçü ortak seri girdisi olamaz: {key}")
        try:
            number = float(text.replace(",", "."))
        except ValueError as exc:
            raise ValueError(f"Sayısal değer bekleniyor: {key}") from exc
        if not math.isfinite(number) or not spec["min"] <= number <= spec["max"]:
            raise ValueError(f"{key} için aralık {spec['min']}–{spec['max']} {spec['unit']}.")
        parsed[key] = number
    if entry["code"] == "olcupantolon":
        for arc, height in (("frontArcMm", "frontDropMm"), ("backArcMm", "backLiftMm")):
            if arc in parsed and height in parsed:
                raise ValueError(f"{arc} ve {height} aynı anda girilemez.")
    return parsed


def sample(root: Path, model: str, sizes: list[int], values: list[str], python: str = "") -> dict:
    """Run the installed study generator once. Its new folder and summary are returned unchanged."""
    if python and Path(python).resolve() != PYTHON:
        raise ValueError("Yalnız kayıtlı Atölye Python yorumlayıcısı kullanılabilir.")
    info = catalog(root)
    entry = next((m for m in info["models"] if m["code"] == model), None)
    if entry is None:
        raise ValueError("Bilinmeyen Atölye modeli.")
    if (not sizes or any(type(s) is not int or s not in entry["sizes"] for s in sizes)
            or len(set(sizes)) != len(sizes)):
        raise ValueError("Bu model için farklı, desteklenen EUR bedenleri seçin.")
    series = len(sizes) > 1
    measures = _measurements(entry, values, series)
    args = [str(_TOOLS / "atolye.py"), model, "--seri" if series else "--beden",
            *map(str, sorted(sizes))]
    for key, number in measures.items():
        args.extend(["--olcu", f"{key}={number}"])
    if _OUTPUT.resolve() != _OUTPUT:
        raise ValueError("Atölye çıktı dizini yönlendirilmiş.")
    existing = set(_OUTPUT.iterdir()) if _OUTPUT.exists() else set()
    result = _run(args, 195)  # atolye.py supervises its worker with a 180-second limit.
    folder = Path(result["folder"])
    if (folder in existing or folder.parent != _OUTPUT or folder.resolve() != folder
            or not folder.is_dir() or folder.name.startswith(".")):
        raise RuntimeError("Yeni numune klasörü doğrulanamadı.")
    record = _read(folder / "kayit.json")
    if record.get("kind") != model or result.get("summary") != record.get("totals"):
        raise RuntimeError("Numune kaydı ve sonuç uyuşmuyor.")
    if series and record.get("sizes") != sorted(sizes):
        raise RuntimeError("Numune serisi istenen bedenlerden farklı.")
    rows = {row["eur"]: row for row in info["bodyRowsCm"]}
    for size in sizes:
        part = folder / str(size) if series else folder
        draft = _read(part / "kalip.json")
        if (draft.get("kind") != model or draft.get("size") != size or draft.get("body") != rows[size]
                or any(draft.get(k) is not False for k in ("productionApproved", "nativeVerified", "physicalFit"))):
            raise RuntimeError("Numune kimliği, beden satırı veya etüt kapsamı doğrulanamadı.")
    return result
