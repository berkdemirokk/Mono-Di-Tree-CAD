"""Only trusted operator configuration selects an optional workshop engine."""
import os
import shutil
import sys
from pathlib import Path

from . import BASE

SAHA = BASE.parent / "saha"
UPSTREAM = "34f519533bc175d2fe287ab8316b0dd99bb9cc43"
def configured(name, filename):
    if name in os.environ:
        return os.environ[name]
    saved = BASE / "runtime" / filename
    return saved.read_text("utf-8-sig").strip() if saved.is_file() else None


_dir = configured("SARTORIA_WORKSPACE", "workspace.txt")
CONFIGURED = bool(_dir and Path(_dir).is_absolute())
WORKSPACE = Path(_dir) if CONFIGURED else BASE / "runtime" / "not-configured"
PYTHON = Path(os.environ.get("SARTORIA_WORKSHOP_PYTHON") or sys.executable)
DOTNET = Path(configured("SARTORIA_DOTNET", "dotnet.txt") or shutil.which("dotnet") or BASE / "runtime" / "missing-dotnet")
