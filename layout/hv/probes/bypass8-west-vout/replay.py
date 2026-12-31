"""Replay the records measured on the 8-unit reference bypass macro against its frozen design.

The eight-unit schematic matrix uses the frozen comparison, generator and netlist in ``design/``.
The standby and set-point commands delegate to the same entry points as those individual studies.

    python3 layout/hv/probes/bypass8-west-vout/replay.py standby check
    python3 layout/hv/probes/bypass8-west-vout/replay.py set-point check
    python3 layout/hv/probes/bypass8-west-vout/replay.py variant figures
"""

import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
#: Mirror the repository's design paths so compare.collect hashes the frozen
#: generator along with the netlist. The 5 V netlist is used by its --check.
DESIGN = HERE / "design"
NETLIST = DESIGN / "charge_pump_hv.spice"
GENERATOR = DESIGN / "generate_netlist.py"
COMPARE = DESIGN / "compare.py"
LIVE_COMPARE = ROOT / "sim/hv-variant/compare.py"
BENCHES = {"variant": "sim/hv-variant/compare.py", "standby": "sim/hv-variant/standby.py",
           "set-point": "sim/hv-variant/experiments/set-point-9v5/bench.py"}


sys.path.insert(0, str(ROOT / "sim"))
from harness.archived_hv import load_compare


def load(name, path):
    if path == LIVE_COMPARE:
        return load_compare(HERE, name)
    spec = importlib.util.spec_from_file_location(name, path)
    bench = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bench)
    return bench


def main(argv=None):
    name, *rest = sys.argv[1:] if argv is None else argv
    path = ROOT / BENCHES[name]
    return load("frozen_bench", path).main(rest)


if __name__ == "__main__":
    raise SystemExit(main())
