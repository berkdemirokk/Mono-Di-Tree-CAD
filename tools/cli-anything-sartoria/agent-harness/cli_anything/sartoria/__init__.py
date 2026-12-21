"""Yerel Sartoria / Kalıp Atölyesi komutları."""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[3]
LIB = BASE / "runtime" / "python-site"
if LIB.is_dir():
    sys.path.insert(0, str(LIB))
__version__ = "0.1.0"
