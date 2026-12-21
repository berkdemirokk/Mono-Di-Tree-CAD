"""Check the published hem report against the markers without modifying the handoff."""
import argparse
from copy import deepcopy
from html.parser import HTMLParser
import json
import math
from pathlib import Path
import re
import sys
from zipfile import BadZipFile, ZipFile


REPORT = "kivirma-kontrol.json"
MODELS = {"duzetek": ("Etek", ("D01", "D02")), "olcupantolon": ("Pantolon", ("M01", "M02"))}
MARKERS = {f"{title}/EUR-{size}/marker.json": (kind, size)
           for kind, (title, _) in MODELS.items() for size in range(32, 63, 2)}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def unique(entries):
    result = {}
    for key, value in entries:
        require(key not in result, f"Repeated JSON field {key}")
        result[key] = value
    return result


def decode(raw):
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.active = False
        self.found = False

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        require(tag != "base" or "href" not in attributes, "External or redirected link base")
        if tag == "a":
            self.active = (attributes.get("href") in (REPORT, "./" + REPORT)
                           and "hidden" not in attributes)

    def handle_data(self, text):
        if self.active and text.strip():
            self.found = True

    def handle_endtag(self, tag):
        if tag == "a":
            self.active = False


def sources(folder, circle_series=None):
    links = Links()
    links.feed((folder / "BASLA.html").read_text(encoding="utf-8-sig"))
    links.close()
    require(links.found, f"BASLA.html must link to {REPORT}")
    hashes = {}
    with ZipFile(folder / "Numune.zip") as archive:
        entries = [name for name in archive.namelist() if name.rsplit("/", 1)[-1] == "marker.json"]
        # The two bias-bound skirts do not have a turned hem. Preserve the 32-job scope.
        extra = {}
        if circle_series:
            extra = {f"Klosetek/EUR-{n}/marker.json": circle_series / f"EUR-{n}" / "marker.json"
                     for n in (36, 38)}
        require(sorted(entries) == sorted([*MARKERS, *extra]), "Missing, repeated or unexpected marker.json")
        for member, original in extra.items():
            require(archive.read(member) == original.read_bytes(), f"Unexpected circle source {member}")
        for name, key in MARKERS.items():
            marker = decode(archive.read(name))
            require((marker["model"], marker["size"]) == key and type(marker["size"]) is int,
                    f"Marker identity differs from {name}")
            require(all(marker[k] is False for k in ("productionApproved", "physicalFit", "deviceSent")),
                    f"Unexpected approval in {name}")
            digest = marker["sources"]["kalip.json"]
            require(re.fullmatch("[a-f0-9]{64}", digest), f"Invalid source hash in {name}")
            hashes[key] = digest
    return hashes


def check_piece(piece, key):
    code = piece["id"]
    width = 15 if code.startswith("D") else 30
    require(piece["widthMm"] == width and piece["returnIntervalMm"] == [-width, width],
            f"{key} {code} wrong fold interval")
    for field in ("netMm", "cutMm", "innerMm", "fullCutMm"):
        value = piece[field]
        require(type(value) in (int, float) and math.isfinite(value) and value > 0,
                f"{key} {code} invalid {field}")
    residual = piece["maxResidualMm"]
    require(type(residual) in (int, float) and 0 <= residual <= 0.001,
            f"{key} {code} excessive digital residual")
    if width == 15:
        target = ("fold", 0) if code == "D01" else ("back-center", 20)
        require((piece["centerRole"], piece["centerAllowanceMm"]) == target,
                f"{key} {code} wrong center")
        require(math.isclose(piece["extraMm"], piece["cutMm"] - piece["innerMm"], abs_tol=1e-6),
                f"{key} {code} inconsistent curved hem")
    else:
        require(residual < 0.001 and math.isclose(piece["innerSectionMm"], piece["fullCutMm"], abs_tol=1e-6),
                f"{key} {code} inconsistent trouser turnback")


def validate(report, hashes):
    require(report["ok"] is True and report["digitalLimitMm"] == 0.001, "Invalid hem result")
    for flag in ("productionApproved", "physicalFitVerified", "allAllowancesVerified"):
        require(report[flag] is False, f"Unsupported claim {flag}")
    seen = set()
    for job in report["jobs"]:
        model, size = key = job["model"], job["size"]
        require(type(size) is int and key in hashes and key not in seen, f"Unexpected or repeated {key}")
        seen.add(key)
        require(job["source"] == f"EUR-{size}/kalip.json" and job["sourceSha256"] == hashes[key],
                f"Source differs from Numune.zip for {key}")
        require(sorted(piece["id"] for piece in job["pieces"]) == list(MODELS[model][1]),
                f"Missing, duplicate or wrong hem pieces for {key}")
        for piece in job["pieces"]:
            check_piece(piece, key)
    require(seen == set(hashes), f"Missing jobs {sorted(set(hashes) - seen)}")


def negative_tests(report, hashes):
    # Each altered example is an independent in-memory copy of the accepted report.
    cases = {
        "changed source": lambda r: r["jobs"][0].update(sourceSha256=r["jobs"][1]["sourceSha256"]),
        "duplicate job": lambda r: r["jobs"].append(r["jobs"][0]),
        "missing job": lambda r: r["jobs"].pop(),
        "overclaim": lambda r: r.update(allAllowancesVerified=True),
        "missing piece": lambda r: r["jobs"][-1]["pieces"].pop(),
    }
    for name, mutate in cases.items():
        altered = deepcopy(report)
        mutate(altered)
        try:
            validate(altered, hashes)
        except ValueError:
            continue
        raise AssertionError(f"Accepted invalid handoff: {name}")
    return len(cases)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("staging", type=Path)
    parser.add_argument("--circle-series", type=Path)
    args = parser.parse_args()
    folder = args.staging
    hashes = sources(folder, args.circle_series)
    report = decode((folder / REPORT).read_bytes())
    validate(report, hashes)
    rejected = negative_tests(report, hashes)
    print(json.dumps(dict(ok=True, jobs=len(hashes), templates=sum(len(j["pieces"]) for j in report["jobs"]),
                          rejected=rejected, allAllowancesVerified=False)))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError, BadZipFile, AssertionError) as error:
        print(json.dumps(dict(ok=False, error=str(error))))
        sys.exit(1)
