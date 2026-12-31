"""Replay the records measured on the 8-unit reference bypass macro against its frozen design.

Issue #425 raised the HV reference bypass from 8 to 64 units. The records named below were measured
before that, and several hash their own bench sources, so the benches are unchanged: this script points
their design inputs at the copies frozen here and runs them.

    python3 layout/hv/probes/bypass8-west-vout/replay.py standby check
    python3 layout/hv/probes/bypass8-west-vout/replay.py set-point check
    python3 layout/hv/probes/bypass8-west-vout/replay.py variant figures
"""

import importlib.util
import sys
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
#: Mirror the repository's design paths so compare.collect hashes the frozen
#: generator along with the netlist. The 5 V netlist is used by its --check.
DESIGN = HERE / "design"
NETLIST = DESIGN / "charge_pump_hv.spice"
GENERATOR = DESIGN / "generate_netlist.py"
BENCHES = {"variant": "sim/hv-variant/compare.py", "standby": "sim/hv-variant/standby.py",
           "set-point": "sim/hv-variant/experiments/set-point-9v5/bench.py"}


def pin(bench):
    """Point a loaded bench, and the HV comparison it imports, at the frozen design."""
    compare = getattr(bench, "compare", bench)
    compare.ROOT = HERE
    compare.DESIGN_NETLIST = NETLIST
    compare.HV = run_path(str(GENERATOR))["HV"]
    compare.TARGET_V = float(compare.HV["target_v"])
    if hasattr(bench, "GENERATOR"):
        bench.GENERATOR = GENERATOR
    return bench


def main(argv=None):
    name, *rest = sys.argv[1:] if argv is None else argv
    path = ROOT / BENCHES[name]
    spec = importlib.util.spec_from_file_location("frozen_bench", path)
    bench = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = bench
    sys.path.insert(0, str(path.parent))
    spec.loader.exec_module(bench)
    return pin(bench).main(rest)


if __name__ == "__main__":
    raise SystemExit(main())
