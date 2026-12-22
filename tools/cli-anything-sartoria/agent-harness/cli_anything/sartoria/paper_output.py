"""Vector paper proof. HP-GL files stay in the job folder; there is no spooler."""
import math
import sys
from . import BASE
from .sheet import require
from .core import digest

MM = 72/25.4
UNIT = 40
# Stroke digits and lettering, in a 2 x 4 cell. No printer font dependency.
GLYPH = dict(zip("0123456789", [
 "0020240400","011014 0424","002022020424","00202404 0222","000222 2024",
 "200002222404","200004242202","002004","02002024040222","2420000222"]))
GLYPH.update({"-":"0222","/":"0420","M":"0400122024","D":"04001021231404","E":"20000424 0222",
              "K":"0400 200224","A":"0401102124 0222","T":"0020 1014","S":"200002222404",
              "P":"0400202202","N":"04002420","U":"00042420","L":"000424","R":"0400202202 0224",
              "B":"0400202112222404 0212","O":"0020240400","F":"040020 0222",
              "I":"0020 1014 0424","Z":"00200424","Y":"001220 1214"," ":"",
              "C":"20000424","G":"200004242212","H":"0004 2024 0222","J":"20241403",
              "V":"001420","W":"0004122420","X":"0024 0420","Q":"0020240400 1324",
              "Ç":"20000424 141505","Ş":"200002222404 141505",
              ".":"1314",",":"1305","+":"0222 1113","(":"20010414",")":"00212414",
              "%":"0420 0010110100 1323241413",":":"1011 1314","×":"0123 0321"})

def label(text,x,y,u=1):
    for ch in text:
        if ch in "ÖÜİ":
            for i in ((1,) if ch=="İ" else (0,2)):
                yield [[x+i*u,y-1.1*u],[x+i*u,y-.8*u]]
        if ch=="Ğ":
            yield [[x,y-1.3*u],[x+u,y-.8*u],[x+2*u,y-1.3*u]]
        ch={"Ö":"O","Ü":"U","İ":"I","Ğ":"G"}.get(ch,ch)
        require(ch in GLYPH, f"Kâğıt yazısında desteklenmeyen karakter {ch!r}.")
        for part in GLYPH[ch].split():
            points=[[x+u*int(a),y+u*int(b)] for a,b in zip(part[::2],part[1::2])]
            # Avoid PDF readers interpreting closed letter strokes as quads.
            for a,b in zip(points,points[1:]):
                yield [a,b]
        x+=3.5*u


def _marks(piece):
    return (m for m in piece["marks"] if m.get("plot",True) and
            m.get("copyScope") != "wearer-left-only" and m["role"] != "left-copy-zip-stop")


def _left_zip(layout):
    return any(m["role"] == "left-copy-zip-stop" for p in layout["pieces"] for m in p["marks"])


def _free_bands(cut,obstacles,y,pad,*,clip=True):
    """Intervals inside CUT, clear throughout the full height of the label."""
    hits=sorted(x+(y-a)*(u-x)/(b-a) for (x,a),(u,b) in zip(cut,cut[1:]) if min(a,b)<=y<max(a,b))
    occupied = []
    for poly in [cut] + obstacles:
        for (x,a),(u,b) in zip(poly,poly[1:]):
            if max(a,b) < y-pad or min(a,b) > y+pad:
                continue
            # Only the part crossing the text's height can cover its width.
            # A bias strip may have a long diagonal edge beside the label.
            if clip and a != b:
                t0,t1 = sorted(((y-pad-a)/(b-a), (y+pad-a)/(b-a)))
                x,u = x+(u-x)*max(0,t0), x+(u-x)*min(1,t1)
            occupied.append((min(x,u),max(x,u)))
    occupied.sort()
    for left,right in zip(hits[::2],hits[1::2]):
        for a,b in occupied+[(right,right)]:
            if a>left:
                yield left,min(right,a)
            left=max(left,b)
            if left>=right:
                break


def _fold_symbols(piece,obstacles):
    """Point to the verified full-length fold without drawing over the CUT edge."""
    if not piece["fold"]:
        return []
    (x,lo),(_,hi)=sorted(piece["fold"],key=lambda p:p[1])
    arrows=[]
    for fractions in ((.25,.35,.15,.4),(.75,.65,.85,.6)):
        for f in fractions:
            y=lo+(hi-lo)*f
            if any(left<=x+1e-5 and right>=x+14 for left,right in
                   _free_bands(piece["cut"],obstacles,y,5,clip=False)):
                arrows.extend([[[x+12,y],[x+2,y]],[[x+6,y-2.5],[x+2,y],[x+6,y+2.5]]])
                break
        else:
            raise ValueError("Kumaş katı oku için boşluk bulunamadı: "+piece["code"])
    return arrows


def _tag(piece,obstacles):
    code = piece.get("cutLabel",piece["code"])
    text=f"{code}-{piece['set']}-{piece['copy']}" + (" KAT" if piece["fold"] else "")
    # Preserve established label positions before searching narrow bias strips.
    for clip,vertical in ((False,False),(False,True),(True,False),(True,True)):
        cut=piece["cut"]
        reserved=obstacles
        if vertical:
            cut,*reserved=[[(-y,x) for x,y in path] for path in [cut]+obstacles]
        ys=[p[1] for p in cut]
        w=3.5*len(text)-1.5
        for frac in (.48,.31,.6,.25,.7,.4,.15,.84,.53,.35,.74,.19):
            y=min(ys)+(max(ys)-min(ys))*frac
            for left,right in _free_bands(cut,reserved,y,5,clip=clip):
                if right-left>=w+5:
                    lines=list(label(text,(left+right-w)/2,y-2))
                    return [[(y,-x) for x,y in path] for path in lines] if vertical else lines
    raise ValueError("İç etiket için güvenli boşluk bulunamadı: "+piece["code"])


def paths(job,layout,index):
    length=layout["lengthMm"]
    material=layout["material"].replace("i","İ").upper()
    title=(f"NUMUNE / EUR {job['size']} / {job['sets']} SET / SAYFA {index}/{len(job['layouts'])}"
           f" / {len(layout['pieces'])} PARÇA")
    length_label = "CAD NUMUNESİ / HEDEF BOY" if job.get("kind") == "edited-marker" else "ÜRÜN BOYU"
    paper=f"PASTAL {layout['widthMm']} × {length} MM / {length_label} {job['lengthMm']} MM"
    note="KUMAŞ / "+material
    if job["model"] == "elbise":
        face = {"up":"YUKARI", "down":"AŞAĞI"}[layout["face"]]
        note += " / NUMUNE PLANI / DÜZ YÜZ "+face+" / KALIP YAZISI ÜSTTE"
    if layout["fold"]:
        note+=" / SOL KENAR KUMAŞ KATI / KESME"
    if _left_zip(layout):
        note+=" / FERMUAR SOL / ÖNCE KUMAŞ YÜZÜNÜ KONTROL ET"
    for text,y,unit in ((title,14,1.6),(paper,27,1.25),(note,39,1.25)):
        unit=min(unit,(layout["widthMm"]-28)/(3.5*len(text)))
        require(unit>=.7,"Pastal başlığı sayfaya sığmıyor.")
        for p in label(text,14,y,unit):
            yield "text",p
    for piece in layout["pieces"]:
        yield "cut",piece["cut"]
        (x,a),(_,b)=piece["grain"]
        arrow=[[x-1.6,b-3.5],[x,b],[x+1.6,b-3.5]]
        yield "grain",piece["grain"]
        yield "grain",arrow
        obstacles=[piece["grain"],arrow]
        for mark in _marks(piece):
            obstacles.append(mark["path"])
            yield "mark",mark["path"]
        symbols=_fold_symbols(piece,obstacles)
        for p in symbols:
            yield "fold",p
        for p in _tag(piece,obstacles+symbols):
            yield "text",p
    y=length-18
    for a,b in [((18,y),(118,y)),((18,y-100),(18,y)),((15,y-100),(21,y-100)),
                ((118,y-3),(118,y+3)),((15,y),(21,y)),((18,y-3),(18,y+3))]:
        yield "ruler",[a,b]
    for p in label("100 × 100 MM",35,y-13,1.4):yield "ruler",p
    for p in label("1:1 / %100",35,y-30,1.4):yield "ruler",p


def _hpgl(path,layout,lines):
    h=layout["lengthMm"]
    w=layout["widthMm"]
    contours=[points for role,points in lines if role=="cut"]
    require(contours==[p["cut"] for p in layout["pieces"]] and
            all(p[0]==p[-1] and len(p)>=4 for p in contours),"PLT kesim çevresi eksik veya açık.")
    commands=["IN","SP1","PA"]
    for role,poly in lines:
        require(len(poly)>1, "Tek noktalı çizgi.")
        for i,(x,y) in enumerate(poly):
            require(0<=x<=w and 0<=y<=h, "Kâğıt sınırı aşıldı.")
            commands.append(("PD" if i else "PU")+f"{round(UNIT*x)},{round(UNIT*(h-y))}")
        commands.append("PU")
    commands.append("SP0")
    path.write_bytes((";".join(commands)+";").encode("ascii"))
    # Re-parse the generated absolute paths. Limit is one half-unit per axis.
    read=path.read_text("ascii").split(";")
    require(read[:3]==["IN","SP1","PA"] and read[-2:]==["SP0",""], "PLT başlığı veya sonu hatalı.")
    stream=iter(read[3:-2])
    delta=0
    for role,poly in lines:
        for i,(x,y) in enumerate(poly):
            token=next(stream,"")
            require(token[:2]==("PU" if i==0 else "PD"),"PLT kalem durumu yanlış.")
            a,b=map(int,token[2:].split(","))
            require((a,b)==(round(UNIT*x),round(UNIT*(h-y))),"PLT noktası kaynakla uyuşmuyor.")
            delta=max(delta, math.hypot(a/UNIT-x,h-b/UNIT-y))
        require(next(stream,None)=="PU","PLT çizgi sonu yok.")
    require(next(stream,None) is None and delta<=math.sqrt(2)/(2*UNIT)+1e-8, "PLT konum farkı çok büyük.")
    layout.update(maxPltMm=delta,pltSha256=digest(path),paths=len(lines),plotUnitsPerMm=UNIT)


def pdf_runtime():
    lib=BASE/"runtime"/"pdf-site"
    if lib.is_dir() and str(lib) not in sys.path:
        sys.path.insert(0,str(lib))
    try:
        import pymupdf as fitz
    except ImportError:
        raise RuntimeError("Kâğıt pastalı için PyMuPDF gereken PDF bileşenini kurun.") from None
    return fitz


def verify_pdf(raw, job):
    """Read back the exact PDF bytes supplied by the caller. Never mutate evidence."""
    fitz = pdf_runtime()
    errors = []
    with fitz.open(stream=raw, filetype="pdf") as doc:
        if "pdfPrintScaling" in job:
            scaling = doc.xref_get_key(doc.pdf_catalog(), "ViewerPreferences/PrintScaling")
            require(job["pdfPrintScaling"] == "None" and scaling == ("name", "/None"),
                    "Kesim PDF'sindeki gerçek boyut yazdırma tercihi iş kaydıyla uyuşmuyor.")
        require(len(doc)==len(job["layouts"]), "PDF sayfa adedi uyuşmuyor.")
        for i,(page,layout) in enumerate(zip(doc,job["layouts"]),1):
            delta=max(abs(page.rect.width/MM-layout["widthMm"]),abs(page.rect.height/MM-layout["lengthMm"]))
            for d,(role,poly) in zip(page.get_drawings(),paths(job,layout,i),strict=True):
                items = d["items"]
                if role == "cut" and len(items) == 1 and items[0][0] in ("qu","re"):
                    require(len(poly) == 5 and poly[0] == poly[-1], "PDF dörtgeni kesim çevresinden farklı.")
                    shape = items[0][1]
                    corners = [(pt.x/MM,pt.y/MM) for pt in (shape.ul,shape.ur,shape.lr,shape.ll)]
                    # PDF readers may canonicalize a closed four-line path.
                    # Compare cyclic edges, allowing a different start or traversal.
                    difference = min(max(math.dist(q, ring[(i+j)%4]) for j,q in enumerate(poly[:4]))
                                     for ring in (corners,corners[::-1]) for i in range(4))
                    delta = max(delta,difference)
                    continue
                require(len(d["items"])==len(poly)-1,f"PDF çizgi sayısı değişti. {role} {len(poly)} {len(d['items'])} {str(d['items'][0])[:90]}")
                for (op,a,b),q,r in zip(d["items"],poly,poly[1:]):
                    require(op=="l","PDF çizgi türü değişti.")
                    delta=max(delta, math.dist((a.x/MM,a.y/MM),q), math.dist((b.x/MM,b.y/MM),r))
            require(delta<.01,"PDF çizgi sapması 0,01 mm veya üstünde.")
            errors.append(delta)
    return errors


def render(folder,job):
    fitz = pdf_runtime()
    colors={"cut":(.06,.10,.14),"ruler":(.04,.28,.3),"text":(.08,.16,.21),
            "grain":(.02,.31,.32),"mark":(.35,.15,.35),"fold":(.6,.22,.06)}
    pdf=folder/"pastal.pdf"
    with fitz.open() as doc:
        for i,layout in enumerate(job["layouts"],1):
            width=layout["widthMm"]
            height=layout["lengthMm"]
            lines=list(paths(job,layout,i))
            _hpgl(folder/layout["plt"],layout,lines)
            page=doc.new_page(width=width*MM,height=height*MM)
            for role,pts in lines:
                page.draw_polyline([(x*MM,y*MM) for x,y in pts],color=colors[role],
                                   width=(.26 if role=="cut" else .20)*MM)
            page.insert_text((135*MM,(height-55)*MM),"Her iki eksende 100 mm kontrol edin.",fontsize=13)
            page.insert_text((135*MM,(height-45)*MM),"Etiket düzeni    /    Parça kodu - Set - Kopya",fontsize=11)
            if _left_zip(layout):
                page.insert_text((135*MM,(height-35)*MM),"Sol fermuar için iki kopyada da konum çizilmedi.",fontsize=11)
        # ISO 32000-1 Table 150. Readers can still let the operator select a different scale.
        doc.xref_set_key(doc.pdf_catalog(), "ViewerPreferences", "<< /PrintScaling /None >>")
        doc.save(pdf,deflate=True,garbage=3)
    job["pdfPrintScaling"] = "None"
    for layout, delta in zip(job["layouts"], verify_pdf(pdf.read_bytes(),job), strict=True):
        layout["maxPdfMm"]=delta
    _preview(fitz,folder,job)
    job["pdfSha256"]=digest(pdf)


def _preview(fitz,folder,job):
    """Screen-only crop of each placement. The real paper bounds stay in the captions."""
    width, height = 1700, 1040
    header_height=88
    ink, slate = (.10,.18,.31), (.27,.36,.49)
    palette = [((.80,.85,1),(.22,.32,.69)), ((.69,.91,.90),(.05,.43,.44)),
               ((.79,.88,1),(.19,.39,.68)), ((.88,.84,1),(.40,.30,.66))]
    codes = sorted({p["code"] for b in job["layouts"] for p in b["pieces"]})
    blocks = []
    for b in job["layouts"]:
        xs, ys = zip(*(pt for p in b["pieces"] for pt in p["cut"]))
        w, h = max(xs)-min(xs), max(ys)-min(ys)
        blocks.append((min(xs), min(ys), w, h, max(.32, min(2.5, w/h))))

    def arrangement(cols):
        # Compare actual visible contour areas. A belt gets a narrow column, not
        # another full roll of unused space. Keep all sheets in their source order.
        rows = math.ceil(len(blocks)/cols)
        u = min(1, 3/rows, 5/cols)
        gap = 24*u
        rh = (height-gap*(rows+1))/rows
        cells = []
        spans = []
        for start in range(0,len(blocks),cols):
            row = blocks[start:start+cols]
            unit = (width-gap*(len(row)+1))/sum(b[4] for b in row)
            left, top = gap, gap+(start//cols)*(rh+gap)
            for x,y,w,h,weight in row:
                cw = weight*unit
                k = min(u, cw/300)
                scale = min((cw-64*k)/w, (rh-(header_height+60)*k)/h)
                cells.append((left,top,cw,rh,k,scale))
                spans.append(math.sqrt(w*h)*scale)
                left += cw+gap
        return sum(spans) * min(spans)**.35, cells

    count = len(blocks)
    _, cells = max((arrangement(c) for c in range(1,count+1)),key=lambda a:a[0])

    main_scale = max((cell[-1] for cell,block in zip(cells,blocks) if block[4]>.32), default=None)

    def piece_label(page,p,cut,internal,font):
        # Fit the code in an empty band inside this piece. Vertical labels
        # follow narrow strips. Never paint over a construction or grain line.
        vertical = max(x for x,y in cut)-min(x for x,y in cut) < font*5
        if vertical:
            cut, *internal = [[(-y,x) for x,y in line] for line in [cut]+internal]
        ys = [y for _,y in cut]
        best = None
        for frac in (.16,.30,.67,.43,.57,.22,.78,.13,.87,.5):
            mid = min(ys)+(max(ys)-min(ys))*frac
            for size in (font,font*.76,font*.55):
                for left,right in _free_bands(cut,internal,mid,size*.72):
                    available=right-left
                    code = p.get("cutLabel",p["code"])
                    for text in (f"{code}-{p['set']}-{p['copy']}",code):
                        length = fitz.get_text_length(text,fontname="hebo",fontsize=size)
                        if available > length+size*.6:
                            score = size*(1 if text==code else 1.16)
                            if not best or score>best[0]:
                                x, y = left+(available-length)/2, mid+size*.35
                                best = score, (y,-x) if vertical else (x,y), text, size
                            break
            if best and best[0]>font:
                break
        if best:
            _,pos,text,size = best
            page.insert_text(pos,text,fontname="hebo",fontsize=size,color=ink,rotate=90 if vertical else 0)

    with fitz.open() as doc:
        page = doc.new_page(width=width,height=height)
        regular=fitz.Font("helv")
        page.draw_rect(page.rect,color=None,fill=(.935,.953,.977))
        for i, (block,bounds,cell) in enumerate(zip(job["layouts"],blocks,cells),1):
            left,top,cw,rh,k,scale = cell
            x0,y0,w,h,_ = bounds
            if bounds[4] == .32 and main_scale:
                scale = min(scale, main_scale)
            dx,dy = left+(cw-w*scale)/2, top+(rh+header_height*k-h*scale)/2

            def pt(xy):
                return dx+(xy[0]-x0)*scale,dy+(xy[1]-y0)*scale

            rect = fitz.Rect(left,top,left+cw,top+rh)
            radius = min(.08,14*k/min(cw,rh))
            page.draw_rect(rect+(0,3*k,0,3*k),fill=(.87,.90,.94),color=None,radius=radius)
            page.draw_rect(rect,fill=(1,1,1),color=(.81,.86,.91),width=1.4*k,radius=radius)
            header = top+header_height*k
            page.draw_line((left,header),(left+cw,header),width=1.3*k,color=(.84,.88,.93))
            n = len(block["pieces"])
            label = f"{i:02}    /    {n} parça" + ("   ·   KAT" if block.get("fold") else "")
            if _left_zip(block):
                label+="   ·   FERMUAR SOL"
            measure = f"{block['widthMm']} × {block['lengthMm']} mm"
            compact = cw < 650*k
            fs = (18 if compact else 23)*k
            title_size=min((21 if compact else 26)*k,
                           (cw-42*k)/fitz.get_text_length(label,fontname="hebo",fontsize=1))
            page.insert_text((left+21*k,top+(26 if compact else 36)*k),label,
                             fontname="hebo",fontsize=title_size,color=ink)
            tx = left+21*k if compact else left+cw-23*k-fitz.get_text_length(measure,fontsize=fs)
            page.insert_text((tx,top+(51 if compact else 36)*k),measure,fontsize=fs,color=slate)
            caption = "CAD numunesi · hedef boy" if job.get("kind") == "edited-marker" else "Ürün boyu"
            info=f"{block['material']}   /   {caption} {job['lengthMm']} mm"
            writer=fitz.TextWriter(page.rect,color=slate)
            writer.append((left+21*k,top+(74 if compact else 68)*k),info,font=regular,
                          fontsize=min(fs,(cw-42*k)/regular.text_length(info,fontsize=1)))
            writer.write_text(page)

            # A quiet drafting grid clipped to the drawing area. Spacing follows
            # the actual XY transform and coarsens as sheets get smaller.
            step = 50*scale
            while step < 31*k:
                step *= 2
            grid = page.new_shape()
            for row in range(1,int((rh-header_height*k)/step)):
                y = header+step*row
                grid.draw_line((left+step*.5,y),(left+cw-step*.5,y))
            grid.finish(color=(.80,.85,.91),dashes=f"[{2*k:.3f} {step-2*k:.3f}] 0",width=2*k)
            grid.commit()
            for axis in (0,1):
                ruler = page.new_shape()
                for tick in range(1,int((cw if axis==0 else rh-header_height*k)/step)):
                    pos = tick*step
                    size = (12 if tick%5==0 else 6)*k
                    if axis==0:
                        ruler.draw_line((left+pos,header),(left+pos,header+size))
                    else:
                        ruler.draw_line((left,header+pos),(left+size,header+pos))
                ruler.finish(width=1.5*k,color=(.64,.72,.81))
                ruler.commit()

            for piece in block["pieces"]:
                fill,edge = palette[codes.index(piece["code"])%len(palette)]
                cut = list(map(pt,piece["cut"]))
                page.draw_polyline(cut,color=edge,width=2.8*k,fill=fill,lineJoin=1)
                grain = list(map(pt,piece["grain"]))
                inside = [grain]
                for mark in _marks(piece):
                    poly = list(map(pt,mark["path"]))
                    inside.append(poly)
                    dashed = mark["role"] in ("fold","press-line","Bilek katlama hattı")
                    page.draw_polyline(poly,color=edge,width=2*k,
                                       dashes=f"[{7*k} {5*k}] 0" if dashed else None)
                if piece.get("fold"):
                    page.draw_polyline(list(map(pt,piece["fold"])),color=ink,width=3*k,
                                       dashes=f"[{9*k} {7*k}] 0")
                (x,a),(_,b) = grain
                arrow = min(10*k,abs(b-a)*.18)
                page.draw_line((x,a),(x,b),color=edge,width=2.5*k)
                head=[(x-arrow*.55,b-arrow),(x,b),(x+arrow*.55,b-arrow)]
                page.draw_polyline(head,color=edge,width=2.5*k,lineJoin=1)
                inside.append(head)
                piece_label(page,piece,cut,inside,26*k)
        # Render each cell from its vectors, preserving detail when the operator zooms in.
        for i, (block, (x,y,w,h,_,_)) in enumerate(zip(job["layouts"], cells), 1):
            ratio = min(6.0, 1760/max(w,h))
            dest = folder / f"pafta-{i:02d}.png"
            page.get_pixmap(matrix=fitz.Matrix(ratio,ratio),
                            clip=fitz.Rect(x,y,x+w,y+h)).save(dest)
            block["previewSha256"] = digest(dest)
        page.get_pixmap().save(folder/"pastal.png")
