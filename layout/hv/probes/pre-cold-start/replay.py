"""Compatibility entry point for studies replayed against the frozen pre-#422 design."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
STUDIES = {
    "standby": ROOT / "sim/hv-variant/standby.py",
    "set-point": ROOT / "sim/hv-variant/experiments/set-point-9v5/bench.py",
    "west-port": ROOT / "layout/hv/probes/screen-corners/bench.py",
}


if __name__ == "__main__":
    raise SystemExit(subprocess.call([sys.executable, str(STUDIES[sys.argv[1]]), "check"]))
