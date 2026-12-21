"""Read-only second reader for a local paper marker, independent of the CAD CLI.

python -I -B scripts/CheckPaperGeometry.py --runtime TRUSTED_LIB_DIR JOB [JOB ...]
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import redirect_stdout
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import sys
import uuid


EPS_MM = 1e-6  # digital sheet serialization and rigid mapping only
UNITS = 40
PLT_LIMIT_MM = math.sqrt(2) / (2 * UNITS) + 1e-8
METHODS = {"kat": (1, False), "tam": (1, False), "çift": (2, True),
           "2": (2, False), "4": (4, False)}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def read_only(event, args):
    # ezdxf may try to build a per-user font cache on first import.
    if event == "open" and (args[2] or 0) & (os.O_CREAT | os.O_RDWR | os.O_WRONLY | os.O_TRUNC | os.O_APPEND):
        raise PermissionError("Read-only geometry check")
    if event in {"os.mkdir", "os.remove", "os.rename", "os.rmdir", "os.link", "os.symlink"}:
        raise PermissionError("Read-only geometry check")


def libraries(runtime):
    root = runtime.resolve(strict=True)
    for name in ("ezdxf", "shapely"):
        require((root / name / "__init__.py").is_file(), f"Missing {name} under --runtime")
    sys.path.insert(0, str(root))
    import ezdxf
    import shapely
    for module in (ezdxf, shapely):
        require(Path(module.__file__).resolve().is_relative_to(root), f"Unexpected {module.__name__} location")
    return ezdxf, shapely


def distinct(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "Duplicate JSON key")
    return result


def decode(raw):
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=distinct)


def read(folder, name, digest=None):
    path = folder / name
    require(path.is_file() and path.resolve().parent == folder and not path.is_symlink(),
            f"Missing or linked input: {name}")
    raw = path.read_bytes()
    actual = hashlib.sha256(raw).hexdigest()
    if name != "marker.json":
        require(isinstance(digest, str) and actual == digest.lower(), f"SHA-256 mismatch: {name}")
    return raw, actual


def points(path, label, closed=False):
    require(isinstance(path, list) and len(path) >= (4 if closed else 2) and
            all(isinstance(p, list) and len(p) == 2 and
                all(type(x) in (int, float) and math.isfinite(x) and abs(x) < 1e8 for x in p)
                for p in path), f"Invalid coordinates: {label}")
    if closed:
        require(path[0] == path[-1], f"Open contour: {label}")
    return path


def compare(actual, expected, label, limit=EPS_MM):
    require(len(actual) == len(expected), f"Vertex count mismatch: {label}")
    worst = 0.0
    for i, (a, b) in enumerate(zip(actual, expected), 1):
        delta = math.dist(a, b)
        require(delta <= limit, f"{label} vertex {i}: {delta:.9g} mm exceeds {limit:.9g} mm")
        worst = max(worst, delta)
    return worst


def check_dxf(ezdxf, raw, pattern):
    drawing = ezdxf.read(io.StringIO(raw.decode("utf-8-sig"), newline=None))
    require(drawing.header.get("$INSUNITS") == 4, "DXF units must be millimetres")
    contours = []
    for entity in drawing.modelspace():
        if entity.dxftype() == "TEXT":
            continue
        require(entity.dxftype() == "LWPOLYLINE", f"Unexpected DXF entity {entity.dxftype()}")
        if entity.dxf.layer in ("CUT", "NET"):
            contours.append(entity)

    cursor, offset, worst, vertices = 0, 0.0, 0.0, 0
    for template in pattern["pieces"]:
        # The dress sheet alone expands mirrored pairs into separate R/L drawings.
        sides = (1, -1) if pattern["kind"] == "elbise" and template["mirror"] else (1,)
        for side in sides:
            cut = points(template["cut"], template["id"] + " CUT", True)
            lo, hi = min(side*x for x, _ in cut), max(side*x for x, _ in cut)
            top = min(y for _, y in cut)
            for layer in ("CUT", "NET"):
                label = f"DXF {template['id']} {layer}"
                require(cursor < len(contours), f"Missing {label}")
                entity = contours[cursor]
                cursor += 1
                require(entity.dxf.layer == layer and entity.closed and entity.dxf.elevation == 0
                        and tuple(entity.dxf.extrusion) == (0, 0, 1) and entity.dxf.const_width == 0
                        and entity.dxf.thickness == 0, f"Invalid layer, closure or plane: {label}")
                xy = []
                for x, y, start, end, bulge in entity.get_points("xyseb"):
                    require(start == end == bulge == 0, f"Curved or wide DXF segment: {label}")
                    xy.append((float(x), float(y)))
                source = points(template[layer.lower()], label, True)
                target = [(offset + side*x - lo, top - y) for x, y in source[:-1]]
                worst = max(worst, compare(xy, target, label))
                vertices += len(xy)
            offset += max(hi - lo + 60, 310)
    require(cursor == len(contours), "Unexpected additional DXF CUT/NET geometry")
    return {"layers": ["CUT", "NET"], "pairs": cursor // 2, "vertices": vertices, "maxDeltaMm": worst}


def read_contours(raw, width, height):
    sequence = raw.decode("ascii").split(";")
    require(sequence[:3] == ["IN", "SP1", "PA"] and sequence[-2:] == ["SP0", ""],
            "Expected absolute HPGL paper dialect")
    line, paths, closed = [], 0, Counter()
    for token in sequence[3:-2]:
        if token == "PU":
            require(len(line) >= 2, "Incomplete PLT path")
            if len(line) >= 4 and line[0] == line[-1]:
                closed[tuple(line)] += 1
            paths += 1
            line = []
            continue
        match = re.fullmatch(r"(PU|PD)(\d+),(\d+)", token)
        require(match and match[1] == ("PD" if line else "PU"), "Unexpected PLT command or pen state")
        x, y = int(match[2]), int(match[3])
        require(x <= width * UNITS and y <= height * UNITS, "PLT coordinate outside page")
        line.append((x, y))
    require(not line and closed, "Missing PLT contours or unfinished path")
    return paths, closed


def placed_points(source, copy, path, label):
    (a, b), (c, d) = points(source["grain"], label)
    (x0, y0), (x1, y1) = points(copy["grain"], label)
    length = math.hypot(c-a, d-b)
    require(length > 0 and abs(x1-x0) < EPS_MM and abs(y1-y0-length) < EPS_MM,
            f"Changed grain length or direction: {label}")
    mirror = source["mirror"] and copy["copy"] == 2
    require(copy["mirror"] is mirror, f"Wrong mirror: {label}")
    cos, sin = (d-b)/length, (c-a)/length
    expected = []
    for x, y in path:
        u, v = (x-a)*cos - (y-b)*sin, (x-a)*sin + (y-b)*cos
        expected.append((x0 - u if mirror else x0 + u, y0 + v))
    return expected


def plot_key(path, height):
    return tuple((round(x * UNITS), round((height - y) * UNITS)) for x, y in path)


def consume_closed_marks(source, copy, closed, polygon, height, shapely, label):
    # Basting triangles on the lining are closed pen paths inside a piece.
    # Account for each one against the source-frame mark and the actual PLT.
    source_marks = [m for m in source["marks"] if m["role"] == "baste"]
    placed_marks = [m["path"] for m in copy["marks"] if m["role"] == "baste"]
    require(len(source_marks) == len(placed_marks), f"Basting mark count changed: {label}")
    for mark in source_marks:
        triangle = points(mark["points"], label, True)
        require(len(triangle) == 4 and len(set(map(tuple, triangle))) == 3, f"Invalid basting triangle: {label}")
        expected_path = placed_points(source, copy, triangle, label)
        candidates = [p for p in placed_marks if len(p) == len(expected_path) and
                      all(math.dist(a, b) <= EPS_MM for a, b in zip(p, expected_path))]
        require(len(candidates) == 1, f"Unmatched or duplicate basting mark: {label}")
        path = placed_marks.pop(placed_marks.index(candidates[0]))
        key = plot_key(path, height)
        require(closed[key] > 0, f"Missing PLT basting mark: {label}")
        actual = [(x / UNITS, height - y / UNITS) for x, y in key]
        compare(actual, expected_path, label, PLT_LIMIT_MM)
        triangle_on_paper = shapely.Polygon(actual)
        require(triangle_on_paper.is_valid and triangle_on_paper.area > 0 and polygon.contains(triangle_on_paper),
                f"Basting mark outside its piece: {label}")
        closed[key] -= 1
    return len(source_marks)


def check_page(folder, index, page, job, expected, shapely):
    filename = f"pastal-{index:02}.plt"
    width, height = page["widthMm"], page["lengthMm"]
    require(page["plt"] == filename and page["plotUnitsPerMm"] == UNITS and
            width == job["widthMm"] and type(height) is int and 0 < height <= 4990,
            f"Unexpected scale, name or dimensions: {filename}")
    raw, digest = read(folder, filename, page["pltSha256"])
    strokes, closed = read_contours(raw, width, height)
    require(page["paths"] == strokes,
            f"Wrong path or CUT count: {filename}")
    # Consume actual parsed paths by exact ordered integer coordinates. Geometry
    # below uses those PLT coordinates, not the floating-point marker outlines.
    measured = {line: [(x / UNITS, height - y / UNITS) for x, y in line] for line in closed}
    polygons, boxes, copies = [], [], []
    worst = rigid = intersection = 0.0
    closed_mark_paths = 0
    for copy in page["pieces"]:
        label = f"{filename} {copy['code']} set {copy['set']} copy {copy['copy']}"
        entry = expected.pop(copy["copyId"], None)
        require(entry is not None, f"Duplicate or unknown copy: {label}")
        src, origin, group, number = entry
        require(copy["sourceId"] == origin and copy["code"] == src["id"] and
                copy["set"] == group and copy["copy"] == number and copy["method"] == src["method"]
                and copy["material"] == src["material"] == page["material"], f"Copy or material mismatch: {label}")
        expected_cut = placed_points(src, copy, src["cut"], label)
        rigid = max(rigid, compare(points(copy["cut"], label, True), expected_cut, label))
        path = copy["cut"]
        key = plot_key(path, height)
        require(closed[key] > 0, f"PLT contour does not match marker: {label}")
        closed[key] -= 1
        actual = measured[key]
        worst = max(worst, compare(actual, path, label, PLT_LIMIT_MM))
        poly = shapely.Polygon(actual)
        require(poly.is_valid and not poly.is_empty and poly.area > 0, f"Invalid PLT polygon: {label}")
        require(shapely.box(0, 0, width, height).covers(poly), f"CUT outside page: {label}")
        xs, ys = zip(*path)
        box = (min(xs), min(ys), max(xs), max(ys))
        require(box[0] >= 11.999 and box[1] >= 53.999 and box[2] <= width - 11.999,
                f"Marker edge margin violated: {label}")
        folded = src["method"] == "kat"
        require(page["fold"] is folded and bool(copy["fold"]) == folded, f"Wrong fold page: {label}")
        if folded:
            require(len(page["pieces"]) == 1 and abs(poly.bounds[0] - 12) < EPS_MM and
                    all(abs(x - 12) < EPS_MM for x, _ in points(copy["fold"], label)),
                    f"Fold is not at the left margin: {label}")
        for other, prior in zip(polygons, boxes):
            area = poly.intersection(other).area
            require(area == 0, f"PLT overlap {area:.9g} mm2: {label}")
            intersection += area
            gap = max(box[0]-prior[2], prior[0]-box[2], box[1]-prior[3], prior[1]-box[3])
            require(gap >= 7.9999, f"Insufficient marker spacing: {label}")
        closed_mark_paths += consume_closed_marks(src, copy, closed, poly, height, shapely, label)
        boxes.append(box)
        polygons.append(poly)
        copies.append({"code": src["id"], "set": group, "copy": number, "areaMm2": poly.area})
    require(not any(closed.values()) and height == math.ceil(max(b[3] for b in boxes) + 142),
            f"Unmatched polygon or page length mismatch: {filename}")
    return {"file": filename, "sha256": digest, "material": page["material"],
            "widthMm": width, "lengthMm": height, "copies": copies, "contours": len(copies), "closedMarkPaths": closed_mark_paths,
            "pairsCompared": len(copies)*(len(copies)-1)//2, "intersectionMm2": intersection,
            "maxDeltaMm": worst, "maxRigidDeltaMm": rigid}


def check_job(directory, ezdxf, shapely):
    folder = directory.resolve(strict=True)
    marker_raw, marker_hash = read(folder, "marker.json")
    job = decode(marker_raw)
    require(job["schema"] == 1 and job["status"] == "paper_review" and
            all(job[k] is False for k in ("productionApproved", "physicalFit", "deviceSent")),
            "Expected a paper review without physical approval or dispatch")
    stamps = job["sources"]
    data, source_hash = read(folder, "kalip.json", stamps["kalip.json"])
    dxf, dxf_hash = read(folder, "kalip.dxf", stamps["kalip.dxf"])
    manifest, _ = read(folder, "kayit.json", stamps["kayit.json"])
    files = decode(manifest)["files"]
    require(files["kalip.json"].lower() == source_hash and files["kalip.dxf"].lower() == dxf_hash,
            "Pattern and DXF do not match the source manifest")
    pattern = decode(data)
    require(pattern["units"] == "mm" and job["model"] == pattern["kind"] and
            job["size"] == pattern["size"] and job["lengthMm"] == pattern["params"]["lengthMm"],
            "Pattern identity, length or units mismatch")
    sets, width = job["sets"], job["widthMm"]
    require(type(sets) is int and 1 <= sets <= 10 and type(width) is int and 300 <= width <= 3200,
            "Unexpected marker width or set count")
    expected, codes = {}, set()
    for i, src in enumerate(pattern["pieces"]):
        code = src["id"]
        require(code and code not in codes and src["material"].strip() and
                type(src["quantity"]) is int and type(src["mirror"]) is bool and
                METHODS.get(src["method"]) == (src["quantity"], src["mirror"]),
                f"Invalid template, material, quantity or handedness: {code}")
        codes.add(code)
        origin = uuid.uuid5(uuid.NAMESPACE_URL, f"sheet:{source_hash}/{i}")
        for n in range(1, src["quantity"] + 1):
            instance = uuid.uuid5(origin, f"copy/{n-1}")
            for group in range(1, sets + 1):
                expected[str(uuid.uuid5(instance, str(group)))] = (src, str(origin), group, n)
    require(0 < len(codes) == pattern["totals"]["templates"] == job["templates"] and
            len(expected) == pattern["totals"]["units"] * sets == job["quantity"],
            "Template or copy totals mismatch")
    geometry = check_dxf(ezdxf, dxf, pattern)
    pages = [check_page(folder, i, page, job, expected, shapely)
             for i, page in enumerate(job["layouts"], 1)]
    require(not expected, f"Missing {len(expected)} marker copies")
    return {"ok": True, "folder": str(folder), "model": job["model"], "size": job["size"],
            "markerSha256": marker_hash, "patternSha256": source_hash, "dxfSha256": dxf_hash,
            "templates": len(codes), "quantity": job["quantity"], "dxf": geometry, "pages": pages}


class Arguments(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def main():
    sys.dont_write_bytecode = True
    sys.addaudithook(read_only)
    results = []
    report = {"ok": False, "scope": "DXF CUT/NET and PLT CUT geometry only", "jobs": results,
              "textVerified": False, "physicalFitVerified": False, "productionApproved": False,
              "serializationEpsilonMm": EPS_MM, "plotUnitsPerMm": UNITS, "plotLimitMm": PLT_LIMIT_MM}
    try:
        parser = Arguments(description=__doc__)
        parser.add_argument("--runtime", required=True, type=Path)
        parser.add_argument("jobs", nargs="+", type=Path)
        args = parser.parse_args()
        with redirect_stdout(sys.stderr):
            ezdxf, shapely = libraries(args.runtime)
            report.update(ezdxf=ezdxf.__version__, shapely=shapely.__version__)
            for folder in args.jobs:
                try:
                    results.append(check_job(folder, ezdxf, shapely))
                except Exception as exc:
                    results.append({"ok": False, "folder": str(folder), "error": f"{type(exc).__name__}: {exc}"})
        report["ok"] = all(r["ok"] for r in results)
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
    print(json.dumps(report, allow_nan=False, separators=(",", ":")))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
