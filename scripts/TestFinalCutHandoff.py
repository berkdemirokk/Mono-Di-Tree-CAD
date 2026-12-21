"""Read-only final CUT acceptance. Run after the receipt has been written.

    python -I -B scripts/TestFinalCutHandoff.py STAGING --geometry GEOMETRY.json
    python -I -B scripts/TestFinalCutHandoff.py HISTORIC_STAGING --legacy-circle

The archives contain review.tcad, not kalip.json. Cross-check the independent
hem ledger's source digest, then count and map actual CAD contours to both ZIPs.
"""
import argparse
from collections import Counter
import hashlib
from html.parser import HTMLParser
import json
import math
from pathlib import Path
import re
import sys
from zipfile import BadZipFile, ZipFile


BASE = {(model, size): f"{name}/EUR-{size}" for model, name in
        (("duzetek", "Etek"), ("olcupantolon", "Pantolon")) for size in range(32, 63, 2)}
CIRCLE = {("etek", size): f"Klosetek/EUR-{size}" for size in (36, 38)}
REGISTERED = {("bluz", 36): "Bluz", ("elbise", 36): "Elbise",
              ("ceket", 36): "Ceket", ("pantolon", 36): "Klospantolon"}
CHECKS = set("design body fabric-ease closure seams-notches fold allowance all-sizes "
             "inventory labels export plotter fit".split())
DISPLAY = {"pass": "Geçti", "blocked": "Kanıt eksik", "not_run": "Yapılmadı"}
RECIPES = {
    "D01": dict(bel=10, yan=12, etek=15, orta=0),
    "D02": dict(bel=10, yan=12, etek=15, orta=20),
    "D03": {"dış": 10, "sağ": 20, "iç": 10, "sol": 20},
    "M01": dict(waist=10, side=10, hem=30, inseam=10, rise=10),
    "M02": dict(waist=10, side=10, hem=30, inseam=10, rise=10),
    "M03": dict(attachOuter=10, frontEnd=10, attachInner=10, backEnd=10),
    "E01": dict(waist=10, side=10, hem=0, centre=0),
    "E02": dict(waist=10, side=10, hem=0, centre=15),
    "E03": dict(attach=10, zipA=15, inside=10, zipB=15),
}
QUANTITIES = {"duzetek": {"D01": 1, "D02": 2, "D03": 1},
              "olcupantolon": {"M01": 2, "M02": 2, "M03": 1},
              "etek": {"E01": 1, "E02": 2, "E03": 1}}
CIRCLE_NOTCHES = {"E01": 2, "E02": 3, "E03": 7}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def unique(pairs):
    rows = {}
    for key, item in pairs:
        require(key not in rows, f"Yinelenen kayıt {key}")
        rows[key] = item
    return rows


def decode(data):
    return json.loads(data, object_pairs_hook=unique)


def digest(data):
    return hashlib.sha256(data).hexdigest()


class Index(HTMLParser):
    """Read actual table decisions, excluding headings, links and other rows."""
    def __init__(self, page):
        super().__init__()
        self.rows = {}
        self.notes = []
        self.active = None
        self.summary = None
        self.feed(page.decode("utf-8-sig"))
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "tr" and "data-model" in attrs:
            key = (attrs["data-model"], int(attrs["data-size"]))
            require(key not in self.rows, f"Yinelenen HTML satırı {key}")
            self.active = []
            self.rows[key] = (attrs["data-tcad-sha256"], self.active, [])
            self.row = key
        elif tag == "summary" and self.active is not None:
            self.summary = self.rows[self.row][2]
        elif self.active is not None and tag == "li":
            self.active.append([])
        elif self.active is not None and tag == "b" and self.active:
            self.active[-1].append(attrs.get("class", ""))

    def handle_endtag(self, tag):
        if tag == "tr":
            self.active = None
        if tag == "summary":
            self.summary = None

    def handle_data(self, data):
        if self.active is None:
            self.notes.append(data)
        elif self.summary is not None:
            self.summary.append(data)
        elif self.active and data.strip():
            self.active[-1].append(data.strip())


def decisions(job, key):
    require((job["model"], job["size"]) == key and type(job["size"]) is int
            and job["status"] == "paper_review", f"{key} yanlış numune")
    require(all(job[f] is False for f in ("productionApproved", "physicalFit", "deviceSent")),
            f"{key} beklenmeyen fiziksel onay")
    quality = job["quality"]
    checks = unique((c["id"], c) for c in quality["checks"])
    counts = Counter(c["status"] for c in checks.values())
    require(quality["productionApproved"] is False and set(checks) == CHECKS
            and set(quality["counts"]) == {"pass", "blocked", "failed", "not_run"}
            and all(type(v) is int and v >= 0 for v in quality["counts"].values())
            and counts == Counter(quality["counts"]) and not counts["failed"]
            and checks["fit"]["status"] == "not_run"
            and checks["plotter"]["status"] in ("not_run", "blocked"), f"{key} 13 karar veya prova")
    return checks


def xy(point):
    return complex(point["X"], point["Y"])


def vertices(cad):
    """Count distinct >=12 degree turns and mandatory V mouth/tip indices."""
    pts = [xy(p) for p in cad["Points"]]
    turns = set()
    for i, v in enumerate(pts):
        a, b = v - pts[i-1], pts[(i+1) % len(pts)] - v
        require(abs(a) > 0 and abs(b) > 0, "Sıfır CAD kenarı")
        z = a.conjugate() * b
        if math.degrees(math.atan2(abs(z.imag), z.real)) >= 12:
            turns.add(i)
    indices = set()
    for notch in cad["Notches"]:
        i = notch["VertexIndex"]
        require(type(i) is int and 0 <= i < len(pts) and i not in indices
                and abs(pts[i] - xy(notch["Position"])) < 1e-6, "CAD çıt ucu")
        indices.add(i)
        turns.add(i)
        for step in (-1, 1):
            j = (i + step) % len(pts)
            while True:
                k = (j + step) % len(pts)
                a, b = pts[j] - pts[i], pts[k] - pts[j]
                dot = a.conjugate() * b
                # Collinear forward samples along a V leg are not additional corners.
                if dot.real <= 0 or abs(dot.imag) > 1e-10 * abs(a + b):
                    break
                j = k
            turns.add(j)
    return pts, len(turns)


def match_copy(placed, cad, pts, eps):
    """Use grain endpoints to recover the isometry without re-running nesting."""
    grain = cad["Grainline"]
    a, b = xy(grain["Start"]), xy(grain["End"])
    start, end = [complex(*pt) for pt in placed["grain"]]
    mirror = placed["mirror"]
    require(abs(b-a) > 0 and abs(end-start) > 0 and abs(abs(b-a)-abs(end-start)) <= eps,
            "Değişen düz boy ipliği")
    u, v = (b-a)/abs(b-a), (end-start)/abs(end-start)
    cut = [complex(*pt) for pt in placed["cut"]]
    require(len(cut) == len(pts)+1 and cut[0] == cut[-1] and placed["sourceId"] == cad["Id"]
            and placed["notches"] == len(cad["Notches"]), "CAD kopya bağı")
    for src, target in zip(pts, cut):
        p = (src - a) / u
        expected = start + v * (p.conjugate() if mirror else p)
        require(abs(expected - target) <= eps, f'{placed["code"]} CAD ve pafta kesim noktası')


def copy_ids(rows):
    return Counter((p["code"], p["set"], p["copy"]) for p in rows)


def final_cut(job, key, tcad, source, check):
    qty = QUANTITIES[key[0]]
    total = sum(qty.values())
    require(job["templates"] == 3 and job["quantity"] == total and job["sets"] == 1,
            f"{key} parça sayısı")
    evidence = check["evidence"]
    require(check["status"] == "pass" and "finalCut" in evidence, f"{key} dijital pay veya finalCut eksik")
    final = evidence["finalCut"]
    require(final["sourceSha256"] == source == job["sources"]["kalip.json"]
            and re.fullmatch("[0-9a-f]{64}", source), f"{key} kalip.json bağı")
    eps = final["arithmeticEpsilonMm"]
    require((final["model"], final["size"]) == key and type(eps) in (float, int)
            and 0 < eps <= 1e-5 and final["productionApproved"] is False and final["physicalFitVerified"] is False,
            f"{key} aritmetik sınır veya prova")
    if key not in CIRCLE:
        require(evidence["waistbandFold"]["physicalFitVerified"] is False, f"{key} kemer prova kapsamı")
    pieces = decode(tcad)[1]["Pieces"]
    cuts = unique((p["Name"].split()[0], p) for p in pieces if p["Closed"])
    nets = unique((p["Name"].split()[0], p) for p in pieces if p["Name"].endswith(" · NET"))
    rows = unique((p["piece"], p) for p in final["pieces"])
    require(cuts.keys() == nets.keys() == rows.keys() == qty.keys()
            and len({p["Id"] for p in cuts.values()}) == 3, f"{key} CAD/NET/son CUT parçaları")
    edges = unique(((e["piece"], e["edge"]), e) for e in evidence["measuredEdges"])
    allowed = {(code, edge): sa for code in qty for edge, sa in RECIPES[code].items()}
    require(edges.keys() == allowed.keys() and evidence["edges"] == len(edges)
            and evidence["rigidCopies"] == total, f"{key} pay kenarları veya kopyalar")
    copies = [p for sheet in job["layouts"] for p in sheet["pieces"]]
    require(Counter(p["code"] for p in copies) == Counter(qty)
            and len({p["copyId"] for p in copies}) == total, f"{key} kesim kopyaları")
    chords = 0
    for code, count in qty.items():
        cad, row = cuts[code], rows[code]
        md = cad["Metadata"]
        label = f"{key} {code}"
        require(md["Role"] == "Kesim" and md["Quantity"] == count and md["Size"] == str(key[1]),
                f"{label} CAD bilgileri")
        pts, turns = vertices(cad)
        net = [xy(v) for v in nets[code]["Points"]]
        residual = row["maxResidualMm"]
        require(len(net) > 3 and net[0] == net[-1] and row["netSegments"] == len(net)-1
                and row["cutSegments"] == len(pts) and row["corners"] == turns
                and row["notches"] == len(cad["Notches"]) > 0
                and type(residual) in (int, float) and 0 <= residual <= eps, f"{label} son CUT ölçüleri")
        if key in CIRCLE:
            require(len(cad["Notches"]) == CIRCLE_NOTCHES[code], f"{label} V çıt sayısı")
        measured = 0
        for edge, allowance in RECIPES[code].items():
            e = edges[code, edge]
            require(e["allowanceMm"] == allowance and e["matched"] == e["chords"] > 0,
                    f"{label} {edge} payı")
            measured += e["chords"]
        require(measured == len(net)-1, f"{label} NET sayısı")
        chords += measured
        selected = sorted((p for p in copies if p["code"] == code), key=lambda p: p["copy"])
        for i, placed in enumerate(selected, 1):
            require(placed["set"] == 1 and placed["copy"] == i and placed["mirror"] is (i == 2),
                    f"{label} kopya yönü")
            match_copy(placed, cad, pts, eps)
    require(chords == evidence["normalChords"] == evidence["measuredChords"]
            and evidence["unresolvedChords"] == 0, f"{key} eksik pay ölçümü")


def check_index(index, key, raw, checks):
    sha, items, summary = index.rows[key]
    require(digest(raw) == sha and len(items) == 13, f"{key} HTML/CAD bağı")
    counts = Counter(c["status"] for c in checks.values())
    require([int(n) for n in re.findall(r"\d+", "".join(summary))] == [counts[k] for k in DISPLAY],
            f"{key} HTML özeti")
    for item, c in zip(items, checks.values()):
        require(item[:2] == [c["status"], DISPLAY[c["status"]]] and c["name"] in item and c["message"] in item,
                f'{key} sayfada farklı karar {c["id"]}')


def validate(folder, geometry_file, legacy_circle):
    receipt = decode((folder/"kayit.json").read_bytes())
    require(receipt["physicalPlotter"] is False and receipt["productionApproved"] is False,
            "Teslim kaydında fiziksel onay")
    for member in ("BASLA.html", "Numune.zip", "Telefon.zip", "Kayitli-modeller.zip",
                   "kivirma-kontrol.json", "telefon-konum.json"):
        require(digest((folder/member).read_bytes()) == receipt["packagesAndIndex"][member],
                f"Teslim özeti farklı {member}")
    index = Index((folder/"BASLA.html").read_bytes())
    require(index.rows.keys() == (BASE | CIRCLE).keys(), "HTML bedenleri")
    hems = decode((folder/"kivirma-kontrol.json").read_bytes())["jobs"]
    sources = unique(((r["model"], r["size"]), r["sourceSha256"]) for r in hems)
    require(sources.keys() == BASE.keys() and len(set(sources.values())) == 32, "32 özgün kaynak")
    sources.update({key: receipt["circleSeries"]["sources"][str(key[1])] for key in CIRCLE})
    require(len(set(sources.values())) == len(sources), "Birden çok bedende aynı kaynak")
    if not legacy_circle:
        raw_geometry = geometry_file.read_bytes()
        require(digest(raw_geometry) == receipt["geometry"]["reportSha256"], "Geometri raporu değişti")
        geometry = decode(raw_geometry)
        require(geometry["ok"] is True and geometry["productionApproved"] is False and
                geometry["physicalFitVerified"] is False, "Geometri raporunun kapsamı farklı")
        circle_geometry = unique(((r["model"], r["size"]), r) for r in geometry["jobs"] if r["model"] == "etek")
        require(circle_geometry.keys() == CIRCLE.keys(), "Kloş etek geometri bedenleri")
    ledger = decode((folder/"telefon-konum.json").read_bytes())["jobs"]
    pdfs = unique(((r["model"], r["size"]), r) for r in ledger)
    require(pdfs.keys() == (BASE | CIRCLE | REGISTERED).keys(), "Telefon kayıtları")
    with ZipFile(folder/"Numune.zip") as paper, ZipFile(folder/"Telefon.zip") as phone, \
            ZipFile(folder/"Kayitli-modeller.zip") as registered:
        for archive, expected in ((paper, BASE | CIRCLE), (phone, BASE | CIRCLE), (registered, REGISTERED)):
            names = archive.namelist()
            require(len(names) == len(set(names)) and
                    {n for n in names if n.endswith("marker.json")} == {f"{n}/marker.json" for n in expected.values()},
                    f"Eksik veya yinelenen kayıt {archive.filename}")
        for key, name in (BASE | CIRCLE | REGISTERED).items():
            path = name + "/"
            drawings, mobile = (registered, registered) if key in REGISTERED else (paper, phone)
            raw = drawings.read(path+"marker.json")
            require(raw == mobile.read(path+"marker.json"), f"{name} iki farklı marker.json")
            job = decode(raw)
            checks = decisions(job, key)
            led = pdfs[key]
            require(led["folder"] == name and led["archive"] == Path(mobile.filename).name
                    and digest(mobile.read(path+"telefon.pdf")) == led["pdfSha256"] == job["mobileSha256"],
                    f"{name} telefon dosyası")
            if key in REGISTERED or (key in CIRCLE and legacy_circle):
                allow = checks["allowance"]
                require(allow["status"] == "blocked" and "finalCut" not in allow["evidence"],
                        f"{name} temel seri kanıtı farklı modele aktarılmış")
                if key in CIRCLE:
                    require(job["sources"]["kalip.json"] == receipt["circleSeries"]["sources"][str(key[1])],
                            f"{name} kloş kaynak bağı")
                continue
            tcad = paper.read(path+"review.tcad")
            require(digest(paper.read(path+"kalip.dxf")) == job["sources"]["kalip.dxf"]
                    and digest(paper.read(path+"pastal.pdf")) == job["pdfSha256"], f"{name} DXF/PDF")
            for i, sheet in enumerate(job["layouts"], 1):
                plt = f"pastal-{i:02d}.plt"
                require(sheet["plt"] == plt and digest(paper.read(path+plt)) == sheet["pltSha256"],
                        f"{name} {plt}")
            final_cut(job, key, tcad, sources[key], checks["allowance"])
            check_index(index, key, tcad, checks)
            if key in CIRCLE:
                g = circle_geometry[key]
                require(g["ok"] is True and g["templates"] == 3 and g["quantity"] == 4
                        and g["markerSha256"] == digest(raw) and g["patternSha256"] == sources[key]
                        and g["dxfSha256"] == job["sources"]["kalip.dxf"] and g["dxf"]["pairs"] == 3,
                        f"{key} bağımsız geometri ve teslim bağı")
                require(len(g["pages"]) == len(job["layouts"]), f"{key} bağımsız pafta sayısı")
                for page, sheet in zip(g["pages"], job["layouts"], strict=True):
                    require(page["file"] == sheet["plt"] and page["sha256"] == sheet["pltSha256"]
                            and copy_ids(page["copies"]) == copy_ids(sheet["pieces"]),
                            f"{key} bağımsız PLT ve kopya bağı")
    notes = " ".join(" ".join(index.notes).lower().split())
    require(not re.search(r"\b(?:tüm|bütün) (?:dikiş )?paylar[^.!?]{0,150}"
                          r"(?:eksik|açık|kanıt yok|doğrulanmadı|geçti|doğrulandı|onaylandı)", notes),
            "BASLA.html bütün paylara aynı sonucu veriyor")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("staging", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--geometry", type=Path, help="Güncel 34 işin denetimi için bağımsız geometri raporu")
    mode.add_argument("--legacy-circle", action="store_true", help="Tarihî kitin özgün 32 iş kapsamı")
    args = parser.parse_args()
    try:
        validate(args.staging, args.geometry, args.legacy_circle)
    except (OSError, BadZipFile, ValueError, KeyError, TypeError, IndexError, ArithmeticError) as exc:
        sys.exit(f"Son CUT teslimi doğrulanamadı. {exc}")
    summary = ("Tarihî kapsamda 32 iş, 96 şablon ve 144 kesim kopyası" if args.legacy_circle
               else "34 iş, 102 şablon ve 152 kesim kopyası")
    print(summary + " doğrulandı. Fiziksel prova açık.")
