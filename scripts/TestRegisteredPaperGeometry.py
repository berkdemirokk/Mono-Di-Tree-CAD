"""Exercise the independent PLT reader on the registered dress and temporary variants.

python -I -B scripts/TestRegisteredPaperGeometry.py --runtime TRUSTED_LIB_DIR [DRESS_JOB]
Omitting DRESS_JOB uses the localpack11 WPF acceptance record.
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


CHECKER = Path(__file__).with_name("CheckPaperGeometry.py").resolve()
ACCEPTANCE = CHECKER.parents[1] / "work/photo-journey/localpack11/accept.json"
PHOTO = "08b9af54d835f332fbafd1232eb1edb8d2f5259bb901b67b1519f3869ba6b1a5"


def require(value, message):
    if not value:
        raise AssertionError(message)


def snapshot(folder):
    return {p.name: sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()
            if p.is_file() and not p.is_symlink()}


def run(runtime, folders, success):
    proc = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(CHECKER),
                           "--runtime", str(runtime), *map(str, folders)],
                          capture_output=True, timeout=180, check=False)
    result = json.loads(proc.stdout)
    require((proc.returncode == 0) is success and result["ok"] is success,
            f"Unexpected geometry result: {result.get('jobs', [])[:1]}")
    require(all(result[name] is False for name in ("physicalFitVerified", "productionApproved", "textVerified")),
            "The geometry check must not approve fit, production or lettering")
    require(result["plotUnitsPerMm"] == 40 and len(result["jobs"]) == len(folders),
            "Geometry reader failed before examining all jobs")
    for folder, row in zip(folders, result["jobs"], strict=True):
        require(Path(row["folder"]) == folder and row["ok"] is success,
                f"Wrong verdict for {folder.name}")
        if not success:
            reason = row.get("error", "")
            require(reason.startswith("ValueError:"), f"{folder.name} hit an unrelated error: {reason}")
            require(("SHA-256" in reason) == (folder.name == "stale-digest"),
                    f"{folder.name} did not exercise the intended validation: {reason}")
    return result["jobs"]


def encode(path, height):
    # The installed paper dialect has absolute 40-unit/mm coordinates, +Y up.
    commands = [f"{'PD' if i else 'PU'}{round(x * 40)},{round((height - y) * 40)};"
                for i, (x, y) in enumerate(path)]
    return ("".join(commands) + "PU;").encode("ascii")


def bastes(page):
    return [(piece, mark) for piece in page["pieces"] for mark in piece["marks"] if mark["role"] == "baste"]


def check_original(runtime, folder, original):
    job = json.loads((folder / "marker.json").read_bytes())
    require(job["photoSha256"] == PHOTO and job["model"] == "elbise" and job["size"] == 36
            and job["lengthMm"] == 1100 and job["sets"] == 1, "Expected the exact EUR 36 registered dress")
    shell, lining = job["layouts"]
    require(not bastes(shell) and Counter(p["code"] for p, _ in bastes(lining)) == {"L01": 3, "L04": 3},
            "Expected six basting marks, all on lining")
    data = (folder / "pastal-02.plt").read_bytes()
    for _, mark in bastes(lining):
        path = mark["path"]
        require(len(path) == 4 and path[0] == path[-1] and len(set(map(tuple, path))) == 3
                and data.count(encode(path, lining["lengthMm"])) == 1, "Missing or invalid original triangle")
    row, = run(runtime, [folder], True)
    require((row["templates"], row["quantity"], row["dxf"]["pairs"]) == (14, 16, 16)
            and row["dxf"]["layers"] == ["CUT", "NET"], "Wrong template, CUT copy or DXF count")
    for key, name in (("markerSha256", "marker.json"), ("patternSha256", "kalip.json"),
                      ("dxfSha256", "kalip.dxf")):
        require(row[key] == original[name], f"Unbound geometry result for {name}")
    for page, checked, helper_count in zip(job["layouts"], row["pages"], (0, 6), strict=True):
        require(checked["file"] == page["plt"] and checked["sha256"] == original[page["plt"]]
                and checked["material"] == page["material"] and checked["intersectionMm2"] == 0
                and checked["contours"] == 8 and checked["closedMarkPaths"] == helper_count,
                "Closed basting marks must be counted separately from the eight CUT polygons per material")
        require(Counter((c["code"], c["copy"]) for c in checked["copies"]) ==
                Counter((p["code"], p["copy"]) for p in page["pieces"]), "Incorrect physical copy assignment")


def variant(source, target):
    # Copy only regular files. Never hard-link mutable bytes to the real job.
    target.mkdir()
    for path in source.iterdir():
        if path.is_file() and not path.is_symlink():
            shutil.copyfile(path, target / path.name)
    marker = target / "marker.json"
    job = json.loads(marker.read_bytes())
    page = job["layouts"][1]
    hpgl = target / "pastal-02.plt"
    raw = hpgl.read_bytes()
    piece, mark = bastes(page)[0]
    line = encode(mark["path"], page["lengthMm"])
    translated = [[x + 1, y] for x, y in mark["path"]]
    moved = encode(translated, page["lengthMm"])
    require(raw.count(line) == 1 and moved not in raw, "Triangle mutation would be ambiguous")
    case = target.name
    if case == "missing":
        raw = raw.replace(line, b"")
    elif case in ("moved", "moved-with-marker"):
        raw = raw.replace(line, moved)
        if case == "moved-with-marker":
            mark["path"] = translated
    elif case == "extra":
        raw = raw.replace(line, line + moved)
    elif case == "cut-replaced":
        cut = encode(piece["cut"], page["lengthMm"])
        require(raw.count(cut) == 1, "Missing original CUT path")
        raw = raw.replace(cut, moved)
    elif case == "stale-digest":
        page["pltSha256"] = "0" * 64
    else:
        raise AssertionError(case)
    # Reconcile every digital stroke counter and digest for the geometry
    # cases. The pattern, DXF, source receipt and their bindings stay intact.
    hpgl.write_bytes(raw)
    if case != "stale-digest":
        page["pltSha256"] = sha256(raw).hexdigest()
    page["paths"] = raw.count(b";PU;")
    export = next(c for c in job["quality"]["checks"] if c["id"] == "export")
    export["evidence"]["strokes"] = sum(p["paths"] for p in job["layouts"])
    marker.write_text(json.dumps(job, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    require(all(sha256((target / name).read_bytes()).hexdigest() == stamp
                for name, stamp in job["sources"].items()), "A source changed in the test copy")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", required=True, type=Path)
    parser.add_argument("dress", nargs="?", type=Path)
    args = parser.parse_args()
    folder = args.dress
    if folder is None:
        report = json.loads(ACCEPTANCE.read_bytes())
        require(report["ok"] is True, "WPF acceptance did not pass")
        folder = Path(report["dressFolder"])
    folder = folder.resolve(strict=True)
    runtime = args.runtime.resolve(strict=True)
    original = snapshot(folder)
    try:
        check_original(runtime, folder, original)
        cases = ("missing", "moved", "extra", "moved-with-marker", "cut-replaced", "stale-digest")
        with TemporaryDirectory(prefix="paper-dress-") as sandbox:
            variants = [Path(sandbox).resolve() / case for case in cases]
            for path in variants:
                variant(folder, path)
            run(runtime, variants, False)
    finally:
        require(snapshot(folder) == original, "The source dress job changed")
    print("14 templates, 16 physical CUT contours, 6 closed basting paths. All six invalid variants rejected.")


if __name__ == "__main__":
    main()
