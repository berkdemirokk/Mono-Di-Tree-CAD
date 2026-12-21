"""Read the unaltered single-page Windows PdfTiledFormat asymmetric fixture only."""
import sys, math
from pathlib import Path
import pymupdf as pdf

U=72/25.4

def check(path):
    with pdf.open(path) as doc:
        if not doc.is_pdf or len(doc)!=1:
            raise ValueError("Tek A4 sayfası gerekli.")
        page=doc[0]
        if page.rotation or max(abs(page.rect.width/U-210),abs(page.rect.height/U-297))>.05:
            raise ValueError("Dikey A4 olmalı.")
        if "50 MM KONTROL" not in page.get_text():
            raise ValueError("Windows cetvel etiketi bulunamadı.")
        paths=page.get_drawings()
        # Windows PdfTiledFormat: 10 / 20 mm frame plus 1 mm outer padding.
        expected=[[(10,282),(60,282)],[(11,21),(46,21),(46,41),(151,41),(151,101),(11,101),(11,21)],[(31,71),(81,71)]]
        if len(paths)!=4 or len(paths[0]['items'])!=1 or paths[0]['items'][0][0]!='re':
            raise ValueError("Windows deneme sayfası bekleniyor.")
        for group,ref in zip(paths[1:],expected):
            items=group["items"]
            if len(items)!=len(ref)-1 or group["type"]!="s" or group["stroke_opacity"]<.5:
                raise ValueError("Eksik veya farklı çizgi.")
            for index,item in enumerate(items):
                if item[0]!='l':
                    raise ValueError("Düz çizgi bekleniyor.")
                a,b=[(pt.x/U,pt.y/U) for pt in item[1:]]
                if max(math.dist(a,ref[index]),math.dist(b,ref[index+1]),abs(math.dist(a,b)-math.dist(ref[index],ref[index+1])))>.25:
                    raise ValueError("Windows deneme çizgisi konum veya uzunluk farkı.")
                if index and math.dist(a,previous)>0.01:
                    raise ValueError("Kopuk gövde çizgisi.")
                previous=b
        # Check rendered ink covering the interior of each horizontal 50 mm line.
        for x,y in [(10,282),(31,71)]:
            pix=page.get_pixmap(matrix=pdf.Matrix(10/U,10/U),clip=pdf.Rect(x*U,(y-.4)*U,(x+50)*U,(y+.4)*U),colorspace=pdf.csGRAY)
            ink=pix.samples
            if any(min(ink[i::pix.width])>160 for i in range(2,pix.width-2)):
                raise ValueError("Cetvel veya iç çizgi eksik.")

if __name__ == "__main__":
    try:
        check(Path(sys.argv[1]))
        print("Windows A4 örneğinin vektörleri ve iki 50 mm çizgisi doğrulandı.")
    except Exception as exc:
        print(str(exc))
        sys.exit(1)
