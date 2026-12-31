"""Replay the records measured on the 8-unit reference bypass macro against its frozen design.

Issue #425 raised the HV reference bypass from 8 to 64 units. The records named below were measured
before that, and several hash their own bench sources, so the benches are unchanged: this script points
their design inputs at the copies frozen here and runs them. ``design/compare.py`` is the comparison code
those records hash; it runs here in place of the live ``sim/hv-variant/compare.py``, whose record and log paths
belong to the live revision.

    python3 layout/hv/probes/bypass8-west-vout/replay.py standby check
    python3 layout/hv/probes/bypass8-west-vout/replay.py set-point check
    python3 layout/hv/probes/bypass8-west-vout/replay.py variant figures
"""

import importlib.abc
import importlib.util
import sys
from pathlib import Path
from runpy import run_path
from unittest.mock import patch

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


class FrozenCompare(importlib.abc.Loader):
    """Execute the frozen comparison code as if it sat at the live path, so its relative paths resolve.

    ``__file__`` then names the frozen copy, so the digest a collector records is that of the code that ran.
    """

    def exec_module(self, module):
        module.__file__ = str(LIVE_COMPARE)
        exec(compile(COMPARE.read_bytes(), str(COMPARE), "exec"), module.__dict__)
        module.__file__ = str(COMPARE)


def load(name, path):
    """Load a bench with every load of the live comparison, its own included, served by the frozen copy."""
    original = importlib.util.spec_from_file_location

    def spec_for(module_name, location, *args, **kwargs):
        if Path(location).resolve() == LIVE_COMPARE:
            return importlib.util.spec_from_loader(module_name, FrozenCompare())
        return original(module_name, location, *args, **kwargs)

    with patch.object(importlib.util, "spec_from_file_location", spec_for):
        spec = importlib.util.spec_from_file_location(name, path)
        bench = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = bench
        sys.path.insert(0, str(path.parent))
        spec.loader.exec_module(bench)
    return pin(bench)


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
    return load("frozen_bench", path).main(rest)


if __name__ == "__main__":
    raise SystemExit(main())
