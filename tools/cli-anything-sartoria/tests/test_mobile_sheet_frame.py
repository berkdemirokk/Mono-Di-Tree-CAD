"""Measure the full paper sheet and CUT paths in an independently reopened phone PDF."""

from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
EPS = 0.03  # PDF points, for vector serialization and readback only


def _near(a, b):
    return abs(a[0] - b[0]) <= EPS and abs(a[1] - b[1]) <= EPS


def _vertices(drawing):
    """PyMuPDF can encode a four-sided polyline as a rectangle or quadrilateral."""
    items = drawing["items"]
    if not items:
        return []
    if len(items) == 1 and items[0][0] == "qu":
        # Quad stores upper and lower rows. Walk the outline in perimeter order.
        q = items[0][1]
        return [q.ul, q.ur, q.lr, q.ll, q.ul]
    if len(items) == 1 and items[0][0] == "re":
        r = items[0][1]
        return [r.tl, r.tr, r.br, r.bl, r.tl]
    if any(item[0] != "l" for item in items):
        return []
    points = [items[0][1]]
    for _, start, end in items:
        if not _near(start, points[-1]):
            return []
        points.append(end)
    if drawing.get("closePath") and not _near(points[0], points[-1]):
        points.append(points[0])
    return points


def _same_outline(actual, expected):
    if len(actual) != len(expected) or not _near(actual[0], actual[-1]):
        return False
    # Equivalent closed contours may start on a different vertex or run backwards.
    n = len(expected) - 1
    for start, vertex in enumerate(actual[:-1]):
        if _near(vertex, expected[0]):
            for direction in (1, -1):
                if all(_near(actual[(start + direction*i) % n], p) for i, p in enumerate(expected)):
                    return True
    return False


def _check_contents(frame, scale, paths, layout):
    def projected(points):
        return [(frame.x0 + x*scale, frame.y0 + y*scale) for x, y in points]

    remaining = dict(paths)
    pieces = layout["pieces"]
    if not pieces:
        raise AssertionError("No source pieces")
    cut_points = []
    for piece in pieces:
        expected = projected(piece["cut"])
        if len(expected) < 4 or not _near(expected[0], expected[-1]):
            raise AssertionError(f"Open source CUT for {piece['code']}")
        matches = [key for key, path in remaining.items() if _same_outline(path, expected)]
        if len(matches) != 1:
            raise AssertionError(f"{piece['code']} has {len(matches)} CUT paths at its paper coordinates")
        cut_points.extend(remaining.pop(matches[0]))
        a, b = projected(piece["grain"])
        matches = [key for key, path in remaining.items()
                   if len(path) == 2 and _near(path[0], a) and _near(path[1], b)]
        if len(matches) != 1:
            raise AssertionError(f"{piece['code']} has {len(matches)} grain lines at its paper coordinates")
        remaining.pop(matches[0])

    xs, ys = zip(*cut_points)
    gaps = [min(xs) - frame.x0, min(ys) - frame.y0, frame.x1 - max(xs), frame.y1 - max(ys)]
    if min(gaps) < -EPS:
        raise AssertionError(f"CUT extends beyond paper: {gaps}")
    return dict(frame=list(frame), scale=scale, cuts=len(pieces), grain=len(pieces), margins=gaps)


def check_sheet_frame(page, layout):
    """Return the measured frame and margins in PDF points, with a single pt/mm scale."""
    width, length = layout["widthMm"], layout["lengthMm"]
    if min(width, length) <= 0:
        raise AssertionError("Invalid paper dimensions")
    drawings = page.get_drawings()
    paths = {i: _vertices(d) for i, d in enumerate(drawings)
             if d.get("color") is not None and d.get("stroke_opacity", 1) > 0}
    candidates, errors = [], []
    for key, outline in paths.items():
        if len(outline) != 5:
            continue
        r = drawings[key]["rect"]
        if r.is_empty or not page.rect.contains(r) or not _same_outline(outline, [r.tl, r.tr, r.br, r.bl, r.tl]):
            continue
        scale = r.width / width if width >= length else r.height / length
        if abs(r.width - width*scale) > EPS or abs(r.height - length*scale) > EPS:
            continue
        try:
            candidates.append(_check_contents(r, scale, {i: p for i, p in paths.items() if i != key}, layout))
        except AssertionError as error:
            errors.append(str(error))
    if len(candidates) != 1:
        detail = "; ".join(errors) or "No unique visible rectangle of the required aspect ratio"
        raise AssertionError(f"Page {page.number+1}, {width} × {length} mm: {detail}")
    return candidates[0]


def check_mobile_pdf(pdf, marker):
    """Check each sheet in a path or PDF bytes against a separately loaded marker.json."""
    lib = ROOT / "runtime" / "pdf-site"
    if lib.is_dir() and str(lib) not in sys.path:
        sys.path.insert(0, str(lib))
    import pymupdf

    pages = marker["layouts"]
    args = dict(stream=pdf, filetype="pdf") if isinstance(pdf, bytes) else dict(filename=str(pdf))
    with pymupdf.open(**args) as document:
        if not pages or not document.is_pdf or document.is_repaired or document.page_count < len(pages):
            raise AssertionError("Missing or invalid material pages")
        return [check_sheet_frame(document[i], layout) for i, layout in enumerate(pages)]


class MobileSheetFrameTests(unittest.TestCase):
    def test_quad_uses_perimeter_order_without_boxing_or_crossing_diagonals(self):
        lib = str(ROOT / "runtime" / "pdf-site")
        if Path(lib).is_dir() and lib not in sys.path:
            sys.path.insert(0, lib)
            self.addCleanup(sys.path.remove, lib)
        import pymupdf

        ul, ur, ll, lr = (22, 16), (94, 20), (14, 89), (75, 77)
        quad = pymupdf.Quad(ul, ur, ll, lr)
        path = _vertices({"items": [("qu", quad)]})
        self.assertEqual([tuple(p) for p in path], [ul, ur, lr, ll, ul])
        self.assertFalse(_same_outline(path, [ul, ur, ll, lr, ul]))

    def test_asymmetric_piece_keeps_its_position_on_wide_and_tall_paper(self):
        harness = str(ROOT / "agent-harness")
        sys.path.insert(0, harness)
        self.addCleanup(sys.path.remove, harness)
        from cli_anything.sartoria.mobile_paper import make_mobile_pdf

        shape = [(0, 36), (90, 0), (325, 24), (380, 330), (355, 580), (50, 570), (0, 350), (0, 36)]
        examples = [(1500, 900, 92, 78), (1100, 2300, 567, 1503)]
        pages = []
        for i, (w, h, x, y) in enumerate(examples):
            piece = dict(code="P01", name="Ön parça", fold=[], marks=[],
                         cut=[[x+a, y+b] for a, b in shape], grain=[[x+140, y+85], [x+140, y+475]])
            pages.append(dict(widthMm=w, lengthMm=h, material=("Dokuma", "Astar")[i], fold=False, pieces=[piece]))
        checks = [dict(name=f"Denetim {i+1}", status="not_run", message="Numune bekliyor.") for i in range(13)]
        job = dict(model="duzetek", size=36, sets=1, lengthMm=700, layouts=pages, quality=dict(checks=checks))
        with tempfile.TemporaryDirectory(prefix="sheet-frame-", dir=ROOT) as folder:
            path = make_mobile_pdf(job, Path(folder))
            measured = check_mobile_pdf(path, job)
            for result, (w, h, x, y) in zip(measured, examples, strict=True):
                with self.subTest(paper=(w, h), placement=(x, y)):
                    left, top, right, bottom = result["frame"]
                    sx, sy = (right-left)/w, (bottom-top)/h
                    self.assertAlmostEqual(sx, sy, delta=EPS/min(w, h))
                    expected = [x, y, w-x-380, h-y-580]
                    for gap, mm in zip(result["margins"], expected, strict=True):
                        self.assertGreater(gap, 0)
                        self.assertAlmostEqual(gap, mm*result["scale"], delta=EPS)
            # A bounding-box fit is invariant to translation. The PDF must expose this error.
            displaced = dict(pages[0]["pieces"][0])
            displaced["cut"] = [[x+70, y+45] for x, y in displaced["cut"]]
            displaced["grain"] = [[x+70, y+45] for x, y in displaced["grain"]]
            changed = dict(job, layouts=[dict(pages[0], pieces=[displaced]), pages[1]])
            with self.assertRaisesRegex(AssertionError, "Page 1"):
                check_mobile_pdf(path.read_bytes(), changed)


if __name__ == "__main__":
    unittest.main()
