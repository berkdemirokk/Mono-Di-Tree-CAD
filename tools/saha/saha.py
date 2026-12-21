"""Sol omuz deneme dosyasının TCAD ve iPhone PDF çıktılarını denetler."""
import argparse
import json
import math
from pathlib import Path

REFERENCE = Path(__file__).with_name("mobile-asymmetric.tcad")


def geometry(path):
    pieces = json.loads(path.read_text(encoding="utf-8-sig"))["Pieces"]
    result = {}
    for piece in pieces:
        closed = piece["Closed"]
        if type(closed) is not bool or closed in result:
            raise ValueError("Bir kapalı gövde ve bir açık çizgi bekleniyor")
        points = [(p["X"], p["Y"]) for p in piece["Points"]]
        if not all(type(v) in (float, int) and math.isfinite(v)
                   for point in points for v in point):
            raise ValueError("Geçersiz koordinat")
        result[closed] = points
    return result


def check_tcad(path):
    actual = geometry(path)
    reference = geometry(REFERENCE)
    if actual.keys() != reference.keys():
        raise ValueError("Eksik veya farklı parça türü")
    for closed, expected in reference.items():
        points = actual[closed]
        if len(points) != len(expected):
            raise ValueError("Nokta sayısı değişti")
        for order in (points, points[::-1]):
            for i in range(len(order) if closed else 1):
                if all(math.dist(a, b) <= 0.01
                       for a, b in zip(order[i:] + order[:i], expected)):
                    break
            else:
                continue
            break
        else:
            raise ValueError(f"Konum veya geometri değişti (mm): {points}")


def check_pdf(path):
    import pymupdf as pdf
    unit = 72 / 25.4
    with pdf.open(path) as doc:
        if not doc.is_pdf or len(doc) != 1:
            raise ValueError("Tek sayfalı PDF bekleniyor")
        page = doc[0]
        if any(abs(a / unit - b) > 0.05 for a, b in
               zip(page.rect[2:], (210, 297))):
            raise ValueError("Dikey A4 bekleniyor")
        def ink_spans(horizontal, fixed, start, end):
            box = (start, fixed, end, fixed + 0.05)
            if not horizontal:
                box = (box[1], box[0], box[3], box[2])
            pix = page.get_pixmap(matrix=pdf.Matrix(20 / unit, 20 / unit),
                                  clip=pdf.Rect(*(x * unit for x in box)),
                                  colorspace=pdf.csGRAY)
            pixels = pix.samples
            scan = (pixels[:pix.width] if horizontal else pixels[::pix.width])
            offset = pix.x if horizontal else pix.y
            spans = []
            for i, shade in enumerate(scan + b"\xff"):
                if shade < 150 and (not i or scan[i - 1] >= 150):
                    first = i
                if shade >= 150 and i and scan[i - 1] < 150:
                    spans.append(((offset + first) / 20, (offset + i) / 20))
            return spans

        # PatternBriefPDFTests.swift ile aynı kesitler, ayrıca iç ölçü çizgisi.
        for horizontal, fixed, start, end, targets in [
            (True, 27, 11, 154, [12, 47]),
            (True, 57, 11, 154, [12, 152]),
            (False, 22, 16, 99, [17, 97]),
            (False, 92, 16, 99, [37, 97]),
            (True, 286.25, 8, 61, [10, 60]),
            (False, 52, 16, 99, [37, 67, 97]),
        ]:
            marks = [(a + b) / 2 for a, b in ink_spans(horizontal, fixed, start, end)]
            if len(marks) != len(targets) or any(
                    abs(a - b) > 0.25 for a, b in zip(marks, targets)):
                raise ValueError(f"{fixed} mm kesitinde beklenen {targets}, bulunan {marks}")
            if horizontal and fixed == 286.25:
                # Uç tikleri doğru yerde olsa bile aradaki cetvel çizgisi kopuk olabilir.
                mid = ink_spans(False, 35, 285, 289)
                if len(mid) != 1:
                    raise ValueError("Alt cetvelin orta çizgisi eksik veya belirsiz")
                y = sum(mid[0]) / 2
                # PatternBriefPDF.swift: alt kenar 282 mm, cetvel bunun 14 pt altında.
                if abs(y - (282 + 14 / unit)) > 0.25:
                    raise ValueError("Alt cetvelin yüksekliği hatalı")
                bar = ink_spans(True, y, 9, 61)
                if len(bar) != 1 or bar[0][0] > marks[0] or bar[0][1] < marks[1]:
                    raise ValueError("Alt cetvel çizgisi iki uç arasında kesintisiz olmalı")
                for x in marks:
                    tick = ink_spans(False, x, 285, 289)
                    if len(tick) != 1 or not (tick[0][0] <= fixed < y <= tick[0][1]):
                        raise ValueError("Alt cetvelin uç işareti çizgiye bağlı olmalı")
            if not horizontal and fixed == 52:
                # Düşey kesit tek başına kısalmış veya kopuk bir çizgiyi ayıramaz.
                inner = ink_spans(True, marks[1], 16, 148)
                if len(inner) != 1:
                    raise ValueError("İç ölçü çizgisi eksik veya kesintili")
                left, right = inner[0]
                if max(abs(left - 32), abs(right - 82), abs(right - left - 50)) > 0.25:
                    raise ValueError(f"İç çizgi uçları 32 ve 82 mm olmalı, bulunan {left} ve {right}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path)
    errors = 0
    for path in parser.parse_args().files:
        try:
            if path.suffix.lower() == ".pdf":
                check_pdf(path)
            elif path.suffix.lower() == ".tcad" and not path.samefile(REFERENCE):
                check_tcad(path)
            else:
                raise ValueError("Deneme çıktısını seçin (.tcad veya .pdf)")
        except (OSError, ValueError, TypeError, LookupError, RuntimeError, ImportError, OverflowError) as exc:
            print(f"KALDI {path.name} — {exc}")
            errors += 1
        else:
            print(f"GEÇTİ {path.name} — dijital geometri")
    return int(errors > 0)


if __name__ == "__main__":
    raise SystemExit(main())
