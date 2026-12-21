"""Read the material pages from the finished phone ZIPs and measure their vectors."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import sys
from zipfile import ZipFile

# Use the independently maintained PDF reader; never render the expected PDF here.
TESTS = Path(__file__).resolve().parents[1] / "tools/cli-anything-sartoria/tests"
sys.path.insert(0, str(TESTS))
from test_mobile_sheet_frame import check_mobile_pdf


def verify(archives):
    jobs = []
    for archive in archives:
        with ZipFile(archive) as bundle:
            names = bundle.namelist()
            records = sorted(name for name in names if PurePosixPath(name).name == "marker.json")
            if len(names) != len(set(names)) or not records:
                raise ValueError(f"Missing or ambiguous marker records in {archive.name}")
            for record in records:
                prefix = PurePosixPath(record).parent
                marker = json.loads(bundle.read(record))
                pdf = bundle.read(str(prefix / "telefon.pdf"))
                digest = hashlib.sha256(pdf).hexdigest()
                if digest != marker["mobileSha256"]:
                    raise ValueError(f"PDF belongs to a different marker: {prefix}")
                try:
                    sheets = check_mobile_pdf(pdf, marker)
                except AssertionError as error:
                    raise ValueError(f"{archive.name}/{prefix}: {error}") from error
                jobs.append({"archive": archive.name, "folder": str(prefix), "model": marker["model"],
                             "size": marker["size"], "pdfSha256": digest, "sheets": sheets})
    sheets = [sheet for job in jobs for sheet in job["sheets"]]
    return {"jobs": jobs, "jobCount": len(jobs), "sheetCount": len(sheets),
            "cutCount": sum(sheet["cuts"] for sheet in sheets),
            "grainCount": sum(sheet["grain"] for sheet in sheets),
            "units": {"frame": "PDF point", "scale": "PDF point per mm", "margins": "PDF point"},
            "deviceTested": False, "physicalScaleTested": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", nargs="+", type=Path)
    result = verify(parser.parse_args().archives)
    print(json.dumps(result, allow_nan=False, ensure_ascii=True))
