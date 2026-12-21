"""Compare a declared profile with one or more local paper-marker folders, without sending."""
import argparse
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/cli-anything-sartoria/agent-harness"))
from cli_anything.sartoria.profile_review import OFFLINE, review_profile


class Arguments(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def main():
    parser = Arguments(description=__doc__)
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--job", type=Path, action="append", required=True)
    try:
        args = parser.parse_args()
        result = review_profile(args.profile, args.job)
    except ValueError as exc:
        result = dict(ok=False, error=str(exc), **OFFLINE)
    print(json.dumps(result, allow_nan=False, separators=(",", ":")))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
