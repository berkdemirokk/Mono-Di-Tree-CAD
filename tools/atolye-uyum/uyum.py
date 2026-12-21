"""Stage corrected copies of two known workshop modules. Never edit the source tree."""
import argparse
import ast
import hashlib
from pathlib import Path

EXPECTED = {
    "ustolcu/ustpaket.py": "d8cd3a775dd528ea0069a052f37b2b7b739383b78445d6efe578986c6dc58007",
    "bazkesim/bazkoru.py": "03707fd792dbe09c33960575b24a80ff922719914616f6b8edf63343d2594ac1",
}
STAGING = Path(__file__).resolve().parents[2] / "work" / "atolye-uyum"


def save_request(items):
    # Keep the batch schema when any size needs a distinct option.
    if len({(k, band) for k, _, _, band in items}) != 1:
        return dict(items=[dict(model=k, size=n, inputs=o, band=b) for k, n, o, b in items])
    return dict(model=items[0][0], band=items[0][3],
                rows=[dict(size=n, inputs=o) for _, n, o, _ in items])


def evaluate_checks(rows, geometry):
    """Scope limited to this retained trouser block, measurements in mm."""
    import math
    fields = set(("waistMm hipMm frontWaistMm frontHipMm lengthMm insideMm frontArcMm backArcMm "
                  "frontRiseMm backRiseMm hipDepthMm zipMm kneeDepthMm calfDepthMm kneeFlatMm "
                  "calfFlatMm hemFlatMm bandClosedMm bandMm").split())
    expected = [("side", "WAIST", "YAN-BASEN"), ("side", "YAN-BASEN", "YAN-DIZ"),
                ("side", "YAN-DIZ", "YAN-BALDIR"), ("side", "YAN-BALDIR", "HEM"),
                ("inside", "RISE", "IC-DIZ"), ("inside", "IC-DIZ", "IC-BALDIR"),
                ("inside", "IC-BALDIR", "HEM")]

    def positive(v):
        return type(v) in (int, float) and math.isfinite(v) and v > 0

    def measures(group):
        return set(group) == fields and all(positive(group[key]) for key in fields)

    # The retained base can have paired thigh stations before the calf is added.
    source = geometry.get("source", {}).get("segments", [])
    source_stations = expected.copy()
    if any("UYLUK" in str(x.get("start")) for x in source):
        expected[4:5] = [("inside", "RISE", "IC-UYLUK"), ("inside", "IC-UYLUK", "IC-DIZ")]
        expected[1:2] = [("side", "YAN-BASEN", "YAN-UYLUK"), ("side", "YAN-UYLUK", "YAN-DIZ")]
        source_stations = expected.copy()
        source_stations[7:9] = [("inside", "IC-DIZ", "HEM")]
        source_stations[3:5] = [("side", "YAN-DIZ", "HEM")]
    draft = geometry["draft"]
    target, measured = draft["targets"], draft["measured"]
    evidence = {}
    if measures(target) and measures(measured):
        if any(abs(target[k] - measured[k]) > .005 for k in fields):
            raise ValueError("Bitmiş ölçü sınırı aşıldı.")
        evidence["finished-targets"] = ["kontrol.json/draft/targets", "kontrol.json/draft/measured"]
        # Require both file rereads, never reuse the drafting result for a missing export.
        for fmt in ("pdf", "dxf"):
            actual = geometry.get("reread", {}).get(fmt, {}).get("measured", {})
            if not measures(actual):
                break
            if any(max(abs(actual[k]-target[k]), abs(actual[k]-measured[k])) > .005 for k in fields):
                raise ValueError("Geri okunan ölçü sınırı aşıldı.")
        else:
            evidence["units-export"] = ["kontrol.json/reread/pdf", "kontrol.json/reread/dxf"]
    segments = draft.get("segments", [])
    def stations(items):
        return [(x.get("edge"), x.get("start"), x.get("end")) for x in items]

    if (stations(source) == source_stations and stations(segments) == expected
            and all(positive(x.get(k)) for x in segments for k in ("a", "b"))):
        if any(abs(x["a"] - x["b"]) > .005 for x in segments):
            raise ValueError("Eş NET dikiş ölçüsü sınırı aşıldı.")
        for fmt in ("pdf", "dxf"):
            paths = geometry.get("reread", {}).get(fmt, {}).get("segments", [])
            if stations(paths) != expected or any(not positive(x.get(k)) for x in paths for k in ("a","b")):
                break
            if any(abs(x[k]-y[k]) > .005 for x,y in zip(segments, paths) for k in ("a","b")):
                raise ValueError("Çıktının NET dikişi farklı.")
        else:
            evidence["seam-segments"] = ["kontrol.json/draft/segments", "kontrol.json/reread"]
    for row in rows:
        key = row["id"]
        if key in ("native-curve", "physical-fit"):
            row.update(status="not_run", evidence=[])
        elif key in evidence:
            row.update(status="pass", evidence=evidence[key])
        else:
            row.update(status="blocked", evidence=[])


def adapt(name, raw):
    if hashlib.sha256(raw).hexdigest() != EXPECTED[name]:
        raise ValueError("Kaynak değişmiş. Yeniden inceleyin. " + name)
    text = raw.decode("utf-8-sig")
    # Insert a self-contained helper, without adding runtime import paths.
    import inspect
    if name.startswith("ustolcu/"):
        helper = save_request
        start = text.index("        request=dict(items=")
        end = text.index("\n", start)
        patch = "        request=save_request(items)"
    else:
        helper = evaluate_checks
        start = text.index("    for row in r['checks']:")
        end = text.index("    r['delivery'].update", start)
        patch = "    evaluate_checks(r['checks'], g)\n"
    output = text[:start] + patch + text[end:]
    position = output.index("def ")
    output = output[:position] + inspect.getsource(helper) + "\n\n" + output[position:]
    ast.parse(output)
    return output


def stage(source):
    payload = {name: adapt(name, (source / name).read_bytes()) for name in EXPECTED}
    build = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    folder = STAGING / build
    folder.mkdir(parents=True, exist_ok=False)
    for name, text in payload.items():
        target = folder / name
        target.parent.mkdir()
        target.write_text(text, encoding="utf8", newline="")
        print(name, hashlib.sha256(target.read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path, help="Yerel tools/kalip_atolye klasörü")
    stage(parser.parse_args().source)
