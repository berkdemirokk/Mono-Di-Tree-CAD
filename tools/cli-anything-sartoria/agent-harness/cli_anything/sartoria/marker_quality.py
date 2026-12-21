"""Read-only, schema-1 paper-marker evidence. No inference of physical approval."""
from collections import Counter
import hashlib
import json
import math
from pathlib import Path

from . import settings
from .sheet import fold_cut_span


class _Issue(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


def _check(ok, message):
    if not ok:
        raise _Issue("failed", message)


def _need(ok, message):
    if not ok:
        raise _Issue("blocked", message)


def _read(folder, name, digest):
    path = folder / name
    _check(path.resolve().parent == folder and path.name == name, "Dosya iş klasörü dışında.")
    _need(path.is_file() and digest, f"{name} veya kaynak özeti eksik.")
    raw = path.read_bytes()
    _check(hashlib.sha256(raw).hexdigest() == digest, f"{name} kaynak kaydıyla uyuşmuyor.")
    return raw


def _path_length(path):
    return sum(math.dist(a, b) for a, b in zip(path, path[1:]))


def _station(path, point):
    """Locate an actual NET vertex or its interior projection, in path order."""
    walked, best = 0., (math.inf, 0.)
    for a, b in zip(path, path[1:]):
        length = math.dist(a, b)
        if length:
            t = max(0., min(1., sum((v-u)*(w-u) for u,v,w in zip(a,b,point))/length**2))
            q = [u+t*(v-u) for u,v in zip(a,b)]
            best = min(best, (math.dist(q, point), walked+t*length))
            walked += length
    _check(best[0] <= 1e-5, "İşaret kaynak NET yoluna bağlı değil.")
    return best[1]


def _tolerance(pattern, name):
    rows = [c for c in pattern["checks"] if c["name"] == name]
    _need(len(rows) == 1, f"{name} kabul ölçütü eksik.")
    tol = rows[0]["tolerance"]
    _check(math.isfinite(tol) and tol >= 0, f"{name} toleransı geçersiz.")
    return tol


def _transfer(piece, source, path):
    """Independent rigid map inferred from grain and requested copy number."""
    (x,y),(u,v) = source["grain"]
    start, end = piece["grain"]
    length = math.hypot(u-x,v-y)
    _check(length > 0 and abs(start[0]-end[0]) < 1e-6 and abs(end[1]-start[1]-length) < 1e-6,
           "Düz boy ipliğinin uzunluğu veya yönü değişmiş.")
    turn = complex(v-y,u-x) / length
    sign = -1 if source["mirror"] and piece["copy"] == 2 else 1
    result = []
    for a,b in path:
        z = complex(a-x,b-y)*turn
        result.append((start[0]+sign*z.real, start[1]+z.imag))
    return result


def _same(a, b):
    # Floating-point rigid-transfer check only, not a sewing tolerance.
    return len(a) == len(b) and all(math.dist(p,q) <= 1e-6 for p,q in zip(a,b))


def _plot(folder, layout):
    """Parse only the absolute PU/PD dialect emitted for these paper jobs."""
    raw = _read(folder, layout["plt"], layout.get("pltSha256"))
    commands = raw.decode("ascii").split(";")
    _check(commands[:3] == ["IN","SP1","PA"] and commands[-2:] == ["SP0",""], "PLT komut sırası geçersiz.")
    paths, line = [], []
    for cmd in commands[3:-2]:
        if cmd == "PU":
            _check(len(line) >= 2, "PLT yolu eksik.")
            paths.append(tuple(line))
            line = []
            continue
        _check(cmd[:2] == ("PD" if line else "PU"), "PLT kalem durumu geçersiz.")
        x,y = map(int, cmd[2:].split(","))
        _check(0 <= x <= layout["widthMm"]*40 and 0 <= y <= layout["lengthMm"]*40,
               "PLT noktası sayfa dışında.")
        line.append((x,y))
    _check(paths and not line, "PLT boş veya son çizgi açık.")
    return paths


def _units(path, layout):
    return tuple((round(x*40),round((layout["lengthMm"]-y)*40)) for x,y in path)


def _label_inside(piece, page, paths):
    """Identify the actual font strokes by translation, without reusing the placement algorithm."""
    from .paper_output import label
    cut = _units(piece["cut"],page)
    _need(cut in paths, "PLT kesim çevresi bulunamadı.")
    text = f"{piece['code']}-{piece['set']}-{piece['copy']}" + (" KAT" if piece["fold"] else "")
    glyphs = list(label(text,0,0))
    start = paths.index(cut)+1
    stop = next((n for n in range(start,len(paths)) if len(paths[n]) >= 4
                 and paths[n][0] == paths[n][-1]), len(paths))
    found = []
    for vertical in (False,True):
        pattern = [[(round(40*y),round(40*x)) if vertical else (round(40*x),-round(40*y))
                    for x,y in line] for line in glyphs]
        for i in range(start,stop-len(pattern)+1):
            x,y = paths[i][0]
            dx,dy = x-pattern[0][0][0],y-pattern[0][0][1]
            if all(((a+dx,b+dy),(u+dx,v+dy)) == paths[i+j]
                   for j,((a,b),(u,v)) in enumerate(pattern)):
                found.append(paths[i:i+len(pattern)])
    _need(found, f"{text} PLT yazı yolları tanınmadı.")
    _check(len(found) == 1, f"{text} etiketi yinelenmiş.")
    xs,ys = zip(*(point for line in found[0] for point in line))
    x,y,right,top = min(xs),min(ys),max(xs),max(ys)
    # One interior point and no overlap with any edge's bounding box proves
    # the entire text rectangle is strictly inside this sampled CUT.
    inside = False
    for (a,b),(u,v) in zip(cut,cut[1:]):
        if min(b,v) <= y < max(b,v) and x < a+(y-b)*(u-a)/(v-b):
            inside = not inside
        _need(max(a,u)<x or min(a,u)>right or max(b,v)<y or min(b,v)>top,
              f"{text} etiketinin kenar boşluğu doğrulanamadı.")
    _check(inside, f"{text} etiketi CUT çevresi dışında.")


def _closure(pattern, evidence):
    model = pattern["kind"]
    _need(model in ("olcupantolon", "duzetek"), "Bu model için pens kapanış kanıtı yok.")
    closed = 0.
    darts = 0
    leg_error = 0.
    for p in pattern["pieces"]:
        waist = next((e for e in p["edges"] if e["id"] in ("waist","bel")), None)
        if not waist:
            continue
        path = waist["points"]
        intervals = []
        for dart in p["darts"]:
            a, tip, b = dart["points"]
            diff = abs(math.dist(a,tip)-math.dist(b,tip))
            key = (p["id"]+" kapalı pens bacak ucu" if model == "olcupantolon"
                   else dart["id"]+" pens bacak uzunluğu")
            _check(diff <= _tolerance(pattern,key), f"{p['id']} pens bacakları eşit değil.")
            leg_error = max(leg_error, diff)
            intervals.append(sorted((_station(path,a), _station(path,b))))
            darts += 1
        end = 0.
        for a,b in sorted(intervals):
            _check(end <= a < b, "Pens alım aralıkları çakışıyor.")
            end = b
        net = _path_length(path)-sum(b-a for a,b in intervals)
        closed += net * p["quantity"] * (2 if p["method"] == "kat" else 1)
    target = pattern["body"]["waistCm"]*10 + pattern["params"]["waistEaseMm"]
    tol = _tolerance(pattern, "Kapalı bel" if model == "olcupantolon" else "Dört kapalı bel ve kemer")
    evidence.update(darts=darts, closedWaistMm=closed, targetMm=target, toleranceMm=tol, maxLegDeltaMm=leg_error)
    _need(darts, "Pens ağızları eksik.")
    _check(abs(closed-target) <= tol, "Pens alımları sonrası NET bel hedefi tutmuyor.")
    return "blocked", f"{darts} pens ve {closed:.1f} mm bel ölçüldü. Katlı CUT dönüşü açık."


def _seams(pattern, evidence):
    """Walk each side/inseam interval independently. Inseams start at the crotch."""
    trousers = pattern["kind"] == "olcupantolon"
    _need(trousers or pattern["kind"] == "duzetek", "Bu modelin yönlü dikiş planı eksik.")
    pieces = {p["id"]:p for p in pattern["pieces"]}
    front, back = (("M01","M02") if trousers else ("D01","D02"))
    rows = pattern["sewnSegments"]["trouser"] if trousers else []
    count = paired = 0
    worst = 0.
    for key, start, end in ([("side","BEL","PACA"),("inseam","AG-UCU","PACA")] if trousers
                            else [("yan","BEL","ETEK")]):
        stations = []
        for code in (front, back):
            p = pieces[code]
            path = next(e["points"] for e in p["edges"] if e["id"] == key)
            length = _path_length(path)
            marks = {start:0., end:length}
            for n in p["notches"]:
                if n["edge"] == key:
                    d = _station(path,n["netXY"])
                    _check(abs(d-n["netStationMm"]) <= 1e-5 and n["id"] not in marks,
                           f"{code} {n['id']} NET çıt konumu değişmiş.")
                    marks[n["id"]] = length-d if key == "inseam" else d
            stations.append(marks)
        a,b = stations
        _check(a.keys() == b.keys(), f"{key} karşı çıt kimlikleri eksik.")
        order = sorted(a,key=a.get)
        _check(order == sorted(b,key=b.get), f"{key} çıt sırası uyuşmuyor.")
        paired += len(order)-2
        for i,(left,right) in enumerate(zip(order,order[1:])):
            da,db = a[right]-a[left], b[right]-b[left]
            if trousers:
                matched = [r for r in rows if (r["pieceA"], r["pieceB"], r["segmentA"], r["segmentB"],
                           r["startNotchPair"], r["endNotchPair"]) == (front,back,key,key,left,right)]
                _need(len(matched) == 1, f"{key} dikiş hedefi eksik.")
                row = matched[0]
                tol = row["allowedResidualMm"]
                planned = row["plannedDifferenceAminusBmm"]
                _check(row["size"] == pattern["size"] and max(abs(da-row["lengthAmm"]),abs(db-row["lengthBmm"])) <= tol,
                       f"{left} ve {right} arasındaki NET uzunluğu kaynaktan farklı.")
            else:
                tol = _tolerance(pattern, ("Belden basene ön ve arka","Basenden etek ucuna ön ve arka")[i])
                planned = 0
            error = abs(da-db-planned)
            _check(error <= tol, f"{left} ile {right} dikiş farkı toleransı aşıyor.")
            worst = max(worst,error)
            count += 1
    evidence.update(segments=count, pairedNotches=paired, maxResidualMm=worst)
    _need(count == (7 if trousers else 2), "Dikiş aralıkları eksik.")
    return "blocked", f"{count} NET aralığı ve {paired} çıt çifti uyumlu. Tam montaj açık."

def _allowance_support(pieces, evidence):
    """Measure signed normal offsets in source mm, before any marker transform.

    Each chord of a sampled NET curve has its own outward normal. Corner
    extensions may lengthen the parallel CUT edge; V mouths may split it.
    Use overlapping positively oriented segments only. An absent unique
    witness is unresolved, never a substitute for measured seam allowance.
    """
    eps = 1e-5  # arithmetic noise of serialized source coordinates only
    proved = total = unresolved = 0
    maximum = 0.0
    rows = []
    for piece in pieces:
        path = [complex(*pt) for pt in piece["net"]]
        cut = [complex(*pt) for pt in piece["cut"]]
        area = sum((a.conjugate()*b).imag for a,b in zip(path, path[1:]+path[:1]))
        _check(math.isfinite(area) and abs(area) > eps, "NET yönü belirlenemedi.")
        outward = -1 if area > 0 else 1
        spans = [(a, b-a) for a,b in zip(cut, cut[1:]+cut[:1]) if abs(b-a)>eps]
        for edge in piece["edges"]:
            source = [complex(*p) for p in edge["points"]]
            target = edge["sa"]
            count = 0
            _check(len(source) > 1, "NET kenar noktaları eksik.")
            for a,b in zip(source,source[1:]):
                total += 1
                length = abs(b-a)
                if length <= eps:
                    unresolved += 1
                    continue
                axis = ((b-a)/length).conjugate()
                candidates = []
                for origin,delta in spans:
                    projection = delta * axis
                    if projection.real <= eps or abs(projection.imag) > eps:
                        continue
                    at = (origin - a) * axis
                    if min(length, at.real+projection.real) - max(0.0,at.real) <= eps:
                        continue
                    distance = outward * at.imag
                    if distance >= -eps:
                        candidates.append(distance)
                if not candidates or max(candidates)-min(candidates) > eps:
                    unresolved += 1
                    continue
                error = max(abs(v-target) for v in candidates)
                maximum = max(maximum,error)
                if error > eps:
                    evidence.update(piece=piece["id"], edge=edge["id"], declaredMm=target,
                                    measuredMm=round(candidates[0],6))
                    _check(False, f"{piece['id']} / {edge['id']} payı NET ile CUT arasında {candidates[0]:g} mm, kayıtta {target:g} mm.")
                count += 1
                proved += 1
            rows.append(dict(piece=piece["id"], edge=edge["id"], allowanceMm=target,
                             matched=count, chords=len(source)-1))
    evidence.update(normalChords=total, measuredChords=proved, unresolvedChords=unresolved,
                    maxResidualMm=round(maximum,8), measuredEdges=rows)
    return proved, total


def _series_geometry(pattern, review, document, size):
    """Compare each CAD template and its actual NET helper in the source frame."""
    cad = document[1]["Pieces"]
    by_id = {p["Id"]:p for p in cad}
    pieces = pattern["pieces"]
    rows = review["pieces"]
    _check(len(cad) == len(by_id) and len(rows) == len(pieces) > 0 and
           sorted(r["sourceIndex"] for r in rows) == list(range(len(pieces))) and
           len({p["id"] for p in pieces}) == len(pieces), "Seride parça kimliği yineleniyor veya eksik.")
    geometry = {"net":{}, "cut":{}}
    for row in rows:
        piece = pieces[row["sourceIndex"]]
        _check(row["id"] == piece["id"], "Seride şablon kimliği farklı.")
        lines = [by_id[key] for key in row["helperIds"] if by_id[key]["Name"] == piece["id"]+" · NET"]
        _check(len(lines) == 1, "Her şablonda bir NET hattı gerekli.")
        dx,dy = row["translationMm"]
        for key,path in (("net",lines[0]),("cut",by_id[row["tcadId"]])):
            _check(path["Metadata"]["Size"] == str(size) and path["Closed"] is (key == "cut"),
                   f"EUR {size} CAD beden veya hat türü farklı.")
            pts = [(p["X"]-dx,p["Y"]-dy) for p in path["Points"]]
            if path["Closed"]:
                pts.append(pts[0])
            _check(len(pts) >= 4 and len(pts) == len(piece[key]) and
                   all(math.dist(a,b) <= 1e-6 for a,b in zip(pts,piece[key])),
                   f"EUR {size} / {piece['id']} {key.upper()} CAD çizgisi kaynakla farklı.")
            x,y = pts[0]
            geometry[key][row["id"]] = [(round((u-x)*1e6),round((v-y)*1e6)) for u,v in pts]
    return {k: hashlib.sha256(json.dumps(v, sort_keys=True, separators=(",",":")).encode()).hexdigest()
            for k,v in geometry.items()}


def series_evidence(jobs):
    """Read back each independent body row and both geometries, not grade increments."""
    try:
        sizes = [j["size"] for j in jobs]
        _check(2 <= len(sizes) <= 16 and len(set(sizes)) == len(sizes)
               and all(type(s) is int and s in range(32,63,2) for s in sizes), "Seri bedenleri geçersiz.")
        _need(settings.CONFIGURED, "Seri için onaylı beden tablosu gerekli.")
        table_name = "NEW_MODEL_BODY_STANDARD.json"
        raw = (settings.WORKSPACE / table_name).read_bytes()
        standard = json.loads(raw)
        table_digest = hashlib.sha256(raw).hexdigest()
        _check(standard["id"] == "user-eur-body-20261112" and standard["unit"] == "cm" and
               standard["measurementKind"] == "full-body-circumferences", "EUR tablosu tanınmadı.")
        rows = []
        for item in jobs:
            folder = Path(item["folder"]).resolve(strict=True)
            size = item["size"]
            job = json.loads((folder/"marker.json").read_bytes())
            keys = ("model","photoSha256","lengthMm","sets","widthMm")
            _check(all(job[k] == item[k] == jobs[0][k] for k in keys), "Seri girdileri uyuşmuyor.")
            sources = job["sources"]
            def load(name):
                return json.loads(_read(folder,name,sources[name]))
            record = load("kayit.json")
            pattern = load("kalip.json")
            study = load("fotograf.json")
            _read(folder,"kalip.dxf",sources["kalip.dxf"])
            for name in ("kalip.json","kalip.dxf","fotograf.json"):
                _check(record["files"][name] == sources[name], f"Seride {name} değişti.")
            refs = [v for k,v in record["dependencies"].items() if k.replace(chr(92),"/").split("/")[-1] == table_name]
            _check(refs == [table_digest] and job["size"] == pattern["size"] == record["size"] == size and
                   study["decision"]["size"] == size and study["decision"]["bodyFromImage"] is False and
                   [r for r in standard["sizes"] if r["eur"] == size] == [pattern["body"]] == [study["decision"]["row"]],
                   f"EUR {size} için kullanılan ölçü satırı değişti.")
            _check(pattern["studyId"] == study["drawingId"] == record["drawingId"] and
                   pattern["kind"] == job["model"] and study["trace"]["inputSha256"] == job["photoSha256"],
                   "Seride fotoğraf veya çizim kimliği farklı.")
            review = json.loads((folder/"review.json").read_bytes())
            _check(review["size"] == size and review["manifestSha256"] == sources["kayit.json"] and
                   review["sha256"]["json"] == sources["kalip.json"] and review["sha256"]["dxf"] == sources["kalip.dxf"],
                   "Seride CAD kaynağı değişti.")
            cad = json.loads(_read(folder,"review.tcad",review["reviewSha256"]))
            geometry = _series_geometry(pattern,review,cad,size)
            rows.append(dict(size=size, body=pattern["body"], templates=len(pattern["pieces"]),
                             tcadSha256=review["reviewSha256"], geometry=geometry))
        for key in ("net","cut"):
            _check(len({r["geometry"][key] for r in rows}) == len(sizes),
                   f"Seride farklı bedenlere aynı {key.upper()} geometrisi verilmiş.")
        return dict(schema=1,sizes=sizes,independentRows=len(rows),uniqueGeometry=len(rows),rows=rows,
                    tableSha256=table_digest,productionApproved=False)
    except _Issue as exc:
        raise ValueError(str(exc)) from exc
    except (IndexError,KeyError,OSError,TypeError,OverflowError) as exc:
        raise ValueError("Beden serisi kanıtı okunamadı.") from exc


def build_report(job, folder):
    """Build checked evidence without writing files or trusting earlier status flags."""
    folder = Path(folder).resolve()
    checks = []
    status_counts = dict.fromkeys(("pass","blocked","failed","not_run"),0)
    sources = {}
    plots = {}
    layouts = job.get("layouts") or []

    def source(name):
        if name not in sources:
            raw = _read(folder,name,job.get("sources",{}).get(name))
            sources[name] = json.loads(raw)
        return sources[name]

    def plot(page):
        if id(page) not in plots:
            plots[id(page)] = _plot(folder,page)
        return plots[id(page)]

    def inspect(key,name,fn):
        evidence = {}
        try:
            _need(job.get("schema") == 1 and layouts, "Pafta kaydı veya sayfaları eksik.")
            pattern = source("kalip.json")
            templates = {p["id"]:p for p in pattern["pieces"]}
            _need(templates and pattern["units"] == "mm", "Milimetre cinsinden kaynak şablon eksik.")
            items = [(p,templates.get(p["code"]),page) for page in layouts for p in page["pieces"]]
            if key == "inventory":
                _check(items and all(t for _,t,_ in items), "Pastal boş veya bilinmeyen şablon içeriyor.")
            _need(items and all(t for _,t,_ in items), "Yerleşim kopyası veya kaynak şablonu eksik.")
            state, message = fn(pattern,items,evidence)
        except _Issue as err:
            state, message = err.status, str(err)
        except (KeyError, IndexError, StopIteration, OSError, TypeError, AttributeError):
            state, message = "blocked","Kaynakta bu denetimin zorunlu alanı eksik veya okunamıyor."
        except (ValueError, ArithmeticError):
            state, message, evidence = "failed","Geçersiz geometri veya veri biçimi.",{}
        try:
            json.dumps(evidence, allow_nan=False)
        except (ValueError,TypeError):
            state, message, evidence = "failed","Sayısal kanıt geçersiz.",{}
        checks.append(dict(id=key,name=name,status=state,message=message,evidence=evidence))
        status_counts[state] += 1

    def design(pattern, items, e):
        photo = source("fotograf.json")
        decision = photo["decision"]
        _check(job["photoSha256"] == photo["trace"]["inputSha256"] and
               pattern["studyId"] == photo["drawingId"] and pattern["kind"] == decision["kind"] == job["model"] and
               pattern["params"]["lengthMm"] == decision["inputs"]["lengthMm"] == job["lengthMm"],
               "Fotoğraf, model veya ürün boyu kaynakla uyuşmuyor.")
        count = deferred = 0
        for p,src,page in items:
            _check(len(p["marks"]) == len(src["marks"]), f"{p['code']} işaret sayısı değişmiş.")
            for mark,ref in zip(p["marks"],src["marks"]):
                _check(mark["role"] == ref["role"] and
                       _same(mark["path"],_transfer(p,src,ref["points"])), f"{p['code']} işaret aktarımı değişmiş.")
                count += 1
                if ref.get("copyScope") == "wearer-left-only" or ref["role"] == "left-copy-zip-stop":
                    _check(mark.get("copyScope") == "wearer-left-only" and mark.get("plot") is False,
                           "Sol fermuar için kumaş yüzü belirlenmeden işaret etkinleştirilmiş.")
                    line = _units(mark["path"],page)
                    _check(line not in plot(page) and line[::-1] not in plot(page),
                           "Sol fermuar konumu PLT üzerine erken çizilmiş.")
                    deferred += 1
        e.update(label=decision["label"], lengthMm=job["lengthMm"], marks=count, deferredMarks=deferred)
        return "blocked", f"{count} işaret aktarıldı. Fotoğraftaki ayrıntıların tamamı doğrulanmadı."

    def body(pattern, items, e):
        decision = source("fotograf.json")["decision"]
        size, row = job["size"],pattern["body"]
        _check(size == pattern["size"] == row["eur"] == decision["size"] and row == decision["row"] and
               decision["bodyFromImage"] is False, "Beden veya vücut ölçüsü kayıtları tutarsız.")
        e.update(size=size, bustCm=row["bustCm"],waistCm=row["waistCm"],hipCm=row["hipCm"])
        name = "NEW_MODEL_BODY_STANDARD.json"
        hashes = [v for k,v in source("kayit.json")["dependencies"].items()
                  if k.replace(chr(92),"/").split("/")[-1] == name]
        _need(len(hashes) == 1 and settings.CONFIGURED, "Onaylı EUR tablosunun kaynağı eksik.")
        ref = json.loads(_read(settings.WORKSPACE.resolve(),name,hashes[0]))
        _check(ref["id"] == "user-eur-body-20261112" and ref["unit"] == "cm" and
               ref["measurementKind"] == "full-body-circumferences" and
               [r for r in ref["sizes"] if r["eur"] == size] == [row], "Onaylı EUR satırıyla ölçüler uyuşmuyor.")
        e.update(tableSha256=hashes[0])
        return "pass", f"EUR {size} göğüs, bel ve basen çevreleri tabloyla aynı."

    def fabric(pattern, items, e):
        materials = set()
        for p,src,page in items:
            _need(src.get("material") and src["material"].strip(), "Kumaş bilgisi eksik.")
            _check(src["material"] == p["material"] == page["material"], "Kopya farklı kumaş sayfasında.")
            materials.add(p["material"])
        e.update(materials=sorted(materials), decision=source("fotograf.json")["decision"]["material"])
        _need(e["decision"] and pattern.get("finished"), "Kumaş kararı veya bitmiş ölçü kaydı eksik.")
        for part,names in (("waist",("waistMm","closedWaistMm")),("hip",("hipMm","hipLevelMm"))):
            ease = pattern["params"][part+"EaseMm"]
            actual = next(pattern["finished"][n] for n in names if n in pattern["finished"])
            e[part+"EaseMm"] = ease
            _check(abs(pattern["body"][part+"Cm"]*10 + ease - actual) <= 1e-5,
                   "Bitmiş çevre ile vücut ve bolluk toplamı farklı.")
        return "pass", "Kumaş kaydı ayrı. Bel ve basen bollukları çevrelerle tutarlı. Kumaş deneyi açık."

    def folds(pattern, items, e):
        expected = set(pattern["totals"]["foldPieces"])
        count = 0
        for p,src,page in items:
            folded = [edge for edge in src["edges"] if edge.get("fold")]
            active = src["id"] in expected
            _check(len(folded) == int(active) and (src["method"] == "kat") == active and
                   p["method"] == src["method"] and bool(p["fold"]) == active == page["fold"],
                   f"{p['code']} kumaş katı türü veya sayfası tutarsız.")
            if active:
                span = fold_cut_span(src,folded[0])
                _check(folded[0]["sa"] == 0 and not p["mirror"] and len(page["pieces"]) == 1 and
                       _same(p["fold"],_transfer(p,src,span)) and all(abs(x-12)<1e-5 for x,y in p["fold"]),
                       f"{p['code']} katı sıfır paylı sol sınıra oturmuyor.")
                count += 1
        e.update(foldCopies=count, templates=sorted(expected))
        _check(count == job["sets"]*len(expected), "Kumaş katı kopya sayısı farklı.")
        return "pass", f"{count} kumaş katı kopyası. Katlı ve açık kenarlar kaynakla aynı."

    def allowance(pattern, items, e):
        edges = [edge for p in pattern["pieces"] for edge in p["edges"]]
        _need(edges, "Kenar payları yok.")
        _check(all(math.isfinite(edge["sa"]) and edge["sa"] >= 0 for edge in edges), "Negatif veya geçersiz kenar payı.")
        for p,src,page in items:
            _check(_same(p["cut"],_transfer(p,src,src["cut"])), "Yerleşimde CUT değişmiş veya ikinci pay eklenmiş.")
        e.update(edges=len(edges), allowancesMm=sorted({edge["sa"] for edge in edges}), rigidCopies=len(items))
        proved,total = _allowance_support(pattern["pieces"], e)
        return "blocked", (f"{proved}/{total} NET doğrultusunda pay ölçüldü. Pastalda ikinci pay yok. "
                           "Köşe ve kat dönüşleri ayrıca kontrol edilmeli.")

    def inventory(pattern, items, e):
        counts = Counter((p["code"],p["set"],p["copy"]) for p,src,page in items)
        wanted = Counter((s["id"],n,c) for s in pattern["pieces"] for n in range(1,job["sets"]+1)
                         for c in range(1,s["quantity"]+1))
        e.update(copies=len(items), sets=job["sets"], expected=sum(wanted.values()),
                 byTemplate=dict(Counter(p["code"] for p,src,page in items)))
        _check(counts == wanted and len(items) == job["quantity"] == job["sets"]*pattern["totals"]["units"] and
               len({p["copyId"] for p,src,page in items}) == len(items) and
               len({s["id"] for s in pattern["pieces"]}) == pattern["totals"]["templates"] == job["templates"] and
               all(p["mirror"] is (src["mirror"] and p["copy"] == 2) for p,src,page in items),
               "Şablon, set, ayna veya kopya adedi farklı.")
        return "pass", f"{job['sets']} sette {len(items)} kopyanın kimliği ve adedi doğru."

    def export(pattern, items, e):
        checked = 0
        for page in layouts:
            paths = plot(page)
            actual = Counter(line for line in paths if len(line)>=4 and line[0] == line[-1])
            expected = Counter()
            for p,src,layout in items:
                if layout is page:
                    _check(_same(p["cut"],_transfer(p,src,src["cut"])), "Kaynak CUT yerleşimde değişmiş.")
                    expected[_units(p["cut"],page)] += 1
                    checked += 1
            _check(actual == expected, "PLT kesim çevresi veya nokta dizisi değişmiş.")
        e.update(contours=checked, plotUnitsPerMm=40, pages=len(layouts))
        return "pass", f"{checked} örneklenmiş CUT çevresi gerçek PLT noktalarıyla eşleşti."

    def labels(pattern, items, e):
        e["inside"] = 0
        for p,src,page in items:
            _label_inside(p,page,plot(page))
            e["inside"] += 1
        return "pass", f"{e['inside']} PLT etiketi kendi CUT çevresinin içinde."

    def plotter(pattern, items, e):
        for page in layouts:
            horizontal, vertical = set(), set()
            for line in plot(page):
                if len(line) == 2:
                    dx,dy = (abs(x-y) for x,y in zip(*line))
                    if (dx,dy) == (4000,0):
                        horizontal.update(line)
                    if (dx,dy) == (0,4000):
                        vertical.update(line)
            _check(page["plotUnitsPerMm"] == 40 and horizontal & vertical, "PLT cetveli veya birimi hatalı.")
        e.update(rulers=len(layouts), axisMm=100, deviceSent=job["deviceSent"])
        return "blocked", "PLT iki eksende 100 mm. Cihaz profili ve fiziksel ölçek açık."

    inspect("design","Fotoğraf ve tasarım ayrıntıları",design)
    inspect("body","Onaylı vücut ölçüleri",body)
    inspect("fabric-ease","Kumaş ve bolluk",fabric)
    inspect("closure","Kapalı pens ve drape ölçüleri",lambda p,i,e: _closure(p,e))
    inspect("seams-notches","Karşılıklı dikiş ve çıtlar",lambda p,i,e: _seams(p,e))
    inspect("fold","Arka orta, pervaz ve kumaş katı",folds)
    inspect("allowance","Kenar payı tekrarı",allowance)
    inspect("all-sizes","Beden serisi",lambda p,i,e: ("not_run","Bu iş tek bedene ait. Seri sınanmadı."))
    inspect("inventory","Pastal kopya adedi",inventory)
    inspect("labels","Parça içi yazılar",labels)
    inspect("export","Dışa aktarılan kesim eğrileri",export)
    inspect("plotter","Plotter ölçeği ve profili",plotter)
    inspect("fit","Fiziksel prova",lambda p,i,e: ("not_run","Bu işte fiziksel prova kaydı yok."))
    return dict(schema=1,productionApproved=False,checks=checks,counts=status_counts)
