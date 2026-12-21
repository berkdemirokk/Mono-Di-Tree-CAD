"""Record source revisions and evidence for the local photo workshop handoff."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess


REPO = Path(__file__).resolve().parents[1]


def git(*args):
    return subprocess.check_output(["git", *args], cwd=REPO).decode("utf-8").strip()


def sha(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_receipt(folder, kit, acceptance, geometry, circle_series=None):
    head = git("rev-parse", "HEAD")
    base = git("merge-base", "origin/main", head)
    history = git("log", "--format=%h %s", f"{base}..{head}")
    with (folder / "commitler.txt").open("x", encoding="utf-8", newline="\n") as output:
        output.write(history + "\n")

    metadata = read(kit / "kit.json")
    installer = read(kit / "kurulum.json")
    window = read(acceptance / "result.json")
    geometry_jobs = read(geometry)["jobs"]
    pages = [page for job in geometry_jobs for page in job["pages"]]
    phone = read(folder / "telefon-konum.json")
    apple = read(folder / "apple-kaynak.json")
    packages = {entry.name: sha(entry) for entry in sorted(folder.iterdir()) if entry.is_file()}
    receipt = {
        "binarySource": metadata["commit"],
        "deliveryRecord": head,
        "appleSource": apple["sourceCommit"],
        "branch": git("branch", "--show-current"),
        "historyBase": base,
        "commits": "commitler.txt",
        "commitCount": len(history.splitlines()),
        "kitSha256": sha(kit / "KalipAtolyesi-YEREL.zip"),
        "installer": {"bundleSha256": sha(kit / "KalipAtolyesi-Kurulum.zip")},
        "packagesAndIndex": packages,
        "WPF": {"checks": window["checks"], "jobs": window["jobs"],
                "executableSha256": sha(Path(window["executable"])),
                "captureReportSha256": sha(acceptance / "accept.json"),
                "resultReportSha256": sha(acceptance / "result.json")},
        "geometry": {"jobs": len(geometry_jobs), "sheets": len(pages),
                     "cutContours": sum(page["contours"] for page in pages),
                     "closedBastingPaths": sum(page["closedMarkPaths"] for page in pages),
                     "maxDeltaMm": max(page["maxDeltaMm"] for page in pages),
                     "reportSha256": sha(geometry)},
        "phone": {"jobs": phone["jobCount"], "sheets": phone["sheetCount"],
                  "cutContours": phone["cutCount"], "grainLines": phone["grainCount"],
                  "reportSha256": sha(folder / "telefon-konum.json")},
        "realIPhoneTested": False, "physicalPlotter": False, "productionApproved": False,
    }
    if circle_series:
        receipt["circleSeries"] = {
            "model": "etek", "sizes": [36, 38], "seriesSha256": sha(circle_series / "series.json"),
            "sources": {str(size): sha(circle_series / f"EUR-{size}" / "kalip.json") for size in (36, 38)},
            "physicalFitVerified": False, "productionApproved": False,
        }
    if metadata["sha256"].lower() != receipt["kitSha256"] or installer["bundleSha256"].lower() != receipt["installer"]["bundleSha256"]:
        raise ValueError("Kurulum özeti paketle uyuşmuyor.")
    with (folder / "kayit.json").open("x", encoding="utf-8", newline="\n") as output:
        json.dump(receipt, output, ensure_ascii=False, indent=2)
        output.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("folder", "kit", "acceptance", "geometry"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--circle-series", type=Path)
    args = parser.parse_args()
    write_receipt(args.folder, args.kit, args.acceptance, args.geometry, args.circle_series)
