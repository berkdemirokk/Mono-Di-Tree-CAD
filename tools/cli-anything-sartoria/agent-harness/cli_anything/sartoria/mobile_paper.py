"""A self-contained, deliberately unscaled Turkish phone proof for paper review."""
from collections import Counter
import math
import os
from pathlib import Path
import re
import sys

from . import BASE
from .sheet import require


WIDTH, HEIGHT = 420, 760
INK = (.075,.16,.25)
SLATE = (.26,.34,.44)
TEAL = (.02,.38,.35)
MINT = (.63,.95,.87)
LINE = (.84,.88,.91)
WHITE = (1,1,1)
COLORS = (((.75,.90,.92),(.02,.38,.41)), ((.79,.84,.99),(.22,.30,.63)),
          ((1,.87,.71),(.58,.27,.03)), ((.87,.81,.97),(.43,.24,.63)))
STATUSES = {
    "pass": ("Geçti", TEAL),
    "blocked": ("Kanıt eksik", (.57,.29,.01)),
    "not_run": ("Yapılmadı", SLATE),
    "failed": ("Uyuşmazlık", (.68,.12,.16)),
}
PRIVATE = re.compile(r"(?i)[a-z]:[\\/]|(?:file|https?):|www\.|\\\\|(?:^|\s)/[^\s/]+/")


class _Page:
    """All text is selectable. The two fonts are subset once for the document."""
    def __init__(self, doc, fonts, number, total):
        self.fonts = fonts
        self.page = page = doc.new_page(width=WIDTH,height=HEIGHT)
        for path, font, key in fonts:
            page.insert_font(fontname=key, fontfile=str(path))
        page.draw_rect((0,0,WIDTH,56),color=None,fill=INK)
        # Stylised stitch and needle eye.
        page.draw_polyline([(21,35),(28,22),(35,35),(42,22)],color=MINT,width=2.6,lineJoin=1)
        page.draw_circle((42,22),2.6,color=MINT,fill=MINT)
        self.text(54,35,"Ölçeksiz önizleme",19,WHITE,True)
        self.text(398,34,"1:1 değildir",16,MINT,True,right=True)
        page.draw_line((22,710),(398,710),color=LINE,width=1)
        self.text(22,739,"Numune   /   Üretim onayı yok",14,SLATE)
        self.text(398,739,f"{number:02}  /  {total:02}",14,INK,True,right=True)

    def text(self,x,y,value,size=15,color=INK,bold=False,*,right=False,limit=None):
        require(not PRIVATE.search(value) and value.isprintable(), "Önizleme metni paylaşım için uygun değil.")
        _,font,key = self.fonts[int(bold)]
        span = font.text_length(value,fontsize=1)
        size = min(size,(limit or WIDTH-44)/span) if span else size
        if right:
            x -= size*span
        require(size >= 12 and x >= 15 and x+size*span <= WIDTH-15,
                "Telefon önizlemesi metin sınırını aşıyor.")
        self.page.insert_text((x,y),value,fontname=key,fontsize=size,color=color)

    def paragraph(self,x,y,text,width,*,size=15,color=SLATE):
        font = self.fonts[0][1]
        lines = [""]
        for word in text.split():
            current = (lines[-1]+" "+word).strip()
            if font.text_length(current,fontsize=size) <= width:
                lines[-1] = current
            else:
                lines.append(word)
        for row,line in enumerate(lines):
            self.text(x,y+row*(size+4),line,size,color,limit=width)
        return y+(len(lines)-1)*(size+4)


def _drawing(page, layout, palette, bottom):
    """Place the entire paper and every mark in the same millimetre coordinate system."""
    width, height = layout["widthMm"], layout["lengthMm"]
    require(width > 0 and height > 0, "Pafta ölçüleri geçersiz.")
    top = 193
    scale = min((398 - 22 - 24) / width, (bottom - top - 24) / height)
    left = 210 - width * scale / 2
    paper_top = (top + bottom - height * scale) / 2

    def project(path):
        return [(left + x * scale, paper_top + y * scale) for x, y in path]

    page.draw_rect((22, top, 398, bottom), color=None, fill=(.96, .97, .98), radius=.035)
    page.draw_rect((left, paper_top, left + width * scale, paper_top + height * scale),
                   color=SLATE, fill=WHITE, width=.8)
    for p in layout["pieces"]:
        fill,edge = palette[p["code"]]
        page.draw_polyline(project(p["cut"]),color=edge,fill=fill,width=1,lineJoin=1)
        for m in p["marks"]:
            if not m.get("plot",True) or m.get("copyScope") or m["role"] == "left-copy-zip-stop":
                continue
            dashed = m["role"] in ("fold","press-line","Bilek katlama hattı")
            page.draw_polyline(project(m["path"]),color=edge,width=.8,dashes="[3 2] 0" if dashed else None)
        if p["fold"]:
            page.draw_polyline(project(p["fold"]),color=INK,width=2.5,dashes="[6 4] 0")
        (x,y),(a,b) = project(p["grain"])
        length = math.hypot(a-x,b-y)
        require(length>0,"İplik çizgisi eksik.")
        u,v = (a-x)/length,(b-y)/length
        d = min(5,length*.22)
        page.draw_line((x,y),(a,b),color=INK,width=1.25)
        page.draw_polyline([(a-d*u-s*d*.53*v,b-d*v+s*d*.53*u) if s else (a,b)
                            for s in (-1,0,1)],color=INK,width=1.25,lineJoin=1)


def _material(canvas, job, layout, index, palette):
    pieces = layout["pieces"]
    model = {"olcupantolon":"Pantolon","duzetek":"Etek","etek":"Kloş etek","bluz":"Dantelli bluz","elbise":"Tek omuz elbise","ceket":"Dantel kollu ceket","pantolon":"Kloş pantolon"}.get(job["model"],"Numune")
    canvas.text(22,87,f"{model}   /   EUR {job['size']}   /   {job['sets']} set",16,TEAL,True)
    canvas.text(398,87,f"Pastal {index:02}",14,SLATE,True,right=True)
    canvas.text(22,124,layout["material"],27,INK,True)
    caption = "CAD numunesi · hedef boy" if job.get("kind") == "edited-marker" else "Ürün boyu"
    canvas.text(22,151,f"{caption} {job['lengthMm']} mm",16,INK)
    canvas.text(22,181,f"Pastal {layout['widthMm']} × {layout['lengthMm']} mm",14,SLATE)
    canvas.text(398,181,f"{len(pieces)} parça",14,SLATE,True,right=True)
    counts = Counter(p.get("cutLabel",p["code"]) for p in pieces)
    names = {p.get("cutLabel",p["code"]):p["name"] for p in pieces}
    require(1 <= len(counts) <= 8,"Telefon sayfasındaki parça listesi sığmıyor.")
    step = 18 if len(counts) > 3 else 27
    top = min(514,585-(len(counts)-1)*step) if len(counts) > 3 else 524
    _drawing(canvas.page,layout,palette,min(495,top-18))
    templates = {p.get("cutLabel",p["code"]):p["code"] for p in pieces}
    for row,(code,count) in enumerate(sorted(counts.items())):
        y = top+row*step
        fill,edge = palette[templates[code]]
        canvas.page.draw_rect((23,y-11,35,y+1),color=edge,fill=fill,width=1)
        canvas.text(45,y,code,15,INK,True,limit=49)
        canvas.text(100,y,names[code],15,INK,limit=219)
        canvas.text(398,y,f"{count} adet",15,SLATE,right=True)
    marks = [m for p in pieces for m in p["marks"]]
    if any(m["role"]=="left-copy-zip-stop" for m in marks):
        title = "Fermuar giyenin solunda"
        note = "İki kopyada da fermuar işareti gizli. Sol parçayı kumaş yüzünü kontrol ederek belirleyin."
    elif job["model"] == "elbise":
        title = "Tek kat yerleşim"
        face = {"up":"yukarı", "down":"aşağı"}[layout["face"]]
        note = f"Numune planında düzgün yüz {face}, kalıp yazısı üsttedir. R sağ, L sol kopyayı belirtir. Kesmeden önce kumaş yüzünü kontrol edin."
    elif job["model"] == "bluz" and "T01" in counts:
        title = "Verev bağ ve kol yönü"
        note = "T01 bağlarının uzun kenarı ipliğe 45° açı yapar. ÖN yazısı her iki kolda da okunur."
    elif layout["fold"]:
        title = "Sol kenar kumaş katı"
        note = "Kesikli sol kenarı kumaş katına hizalayın. Bu kenarı kesmeyin."
    elif any(m["role"] == "fold" for m in marks):
        title = "Katlama hattı"
        note = "Kesikli hat kemerin katlama yerini gösterir. Bu hattan kesmeyin."
    else:
        title = "Düz boy ipliği"
        note = "Okların yönünü ve aynalı parçaların kumaş yüzünü kontrol edin."
    canvas.page.draw_rect((22,595,398,691),color=None,fill=(1,.954,.866),radius=.08)
    canvas.text(36,621,title,16,(.46,.24,.04),True)
    last = canvas.paragraph(36,644,note,347,size=14.5,color=INK)
    require(last<=682,"Kat veya yön uyarısı sığmadı.")


def _quality(canvas, job, rows, start):
    counts = Counter(r["status"] for r in job["quality"]["checks"])
    canvas.text(22,92,"13 denetim",25,INK,True)
    canvas.text(398,91,f"EUR {job['size']}",16,TEAL,True,right=True)
    summary = "   /   ".join(f"{counts[k]} {title.lower()}" for k,(title,_) in STATUSES.items())
    canvas.text(22,123,summary,15,SLATE)
    height = 555/len(rows)
    for i,row in enumerate(rows):
        top = 143+i*height
        canvas.page.draw_line((22,top),(398,top),color=LINE,width=.8)
        status,color = STATUSES[row["status"]]
        canvas.text(22,top+22,f"{start+i:02}    /    {status}",14,color,True)
        canvas.text(22,top+46,row["name"],17,INK,True)
        last = canvas.paragraph(22,top+68,row["message"],376)
        require(last < top+height-4,"Denetim açıklaması sayfaya sığmıyor.")


def _verify(fitz, path, job):
    labels = [s["material"] for s in job["layouts"]]+[c["name"] for c in job["quality"]["checks"]]
    with fitz.open(path) as doc:
        require(doc.page_count==len(job["layouts"])+3 and doc.is_pdf and not doc.is_repaired and
                not doc.needs_pass and not doc.embfile_count(),"Telefon PDF yapısı doğrulanamadı.")
        texts = []
        for page in doc:
            text = " ".join(page.get_text().split())
            require("Ölçeksiz önizleme" in text and "1:1 değildir" in text and
                    f"EUR {job['size']}" in text and not PRIVATE.search(text) and
                    not page.get_links() and not page.get_images() and page.rect.height>page.rect.width,
                    "Telefon PDF sayfası veya ölçek uyarısı doğrulanamadı.")
            texts.append(text)
        require(all(label in " ".join(texts) for label in labels),"Telefon PDF başlıkları eksik.")


def make_mobile_pdf(job, folder):
    """Create the standalone, read-only companion to pastal.pdf after quality checks."""
    lib=BASE/"runtime"/"pdf-site"
    if lib.is_dir() and str(lib) not in sys.path:
        sys.path.insert(0,str(lib))
    import pymupdf as fitz

    checks = job["quality"]["checks"]
    pages = job["layouts"]
    require(pages and len(checks)==13,"Telefon önizlemesi için yerleşim ve 13 denetim gerekli.")
    directory = Path(os.environ.get("WINDIR","C:/Windows"))/"Fonts"
    fonts = []
    for name,key in (("segoeui.ttf","GeoRegular"),("segoeuib.ttf","GeoBold")):
        path = directory/name
        require(path.is_file(),"Telefon önizlemesi için Segoe UI gerekli.")
        fonts.append((path,fitz.Font(fontfile=str(path)),key))
    codes = sorted({p["code"] for layout in pages for p in layout["pieces"]})
    palette = {code:COLORS[i%len(COLORS)] for i,code in enumerate(codes)}
    destination = Path(folder)/"telefon.pdf"
    total = len(pages)+3
    with fitz.open() as doc:
        for i,layout in enumerate(pages,1):
            _material(_Page(doc,fonts,i,total),job,layout,i,palette)
        for first,end in ((0,5),(5,9),(9,13)):
            _quality(_Page(doc,fonts,len(doc)+1,total),job,checks[first:end],first+1)
        doc.set_metadata({})
        doc.subset_fonts()
        data = doc.tobytes(deflate=True,garbage=3,no_new_id=True)
        with destination.open("xb") as stream:
            stream.write(data)
    _verify(fitz,destination,job)
    return destination
