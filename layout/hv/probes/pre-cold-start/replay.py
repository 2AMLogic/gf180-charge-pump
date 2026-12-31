"""Replay the archived studies that patch or cite the design as it stood before issue #422.

``sim/hv-variant/standby.py`` and ``sim/hv-variant/experiments/set-point-9v5/bench.py`` patch the generator and
record the hashes of the netlist, the generator and the HV record they were run against. Their records are kept
as they are, so they replay against the frozen copies here; neither script is edited.

    python3 layout/hv/probes/pre-cold-start/replay.py standby
    python3 layout/hv/probes/pre-cold-start/replay.py set-point
    python3 layout/hv/probes/pre-cold-start/replay.py west-port

The west-port bypass probes of ``../screen-corners`` accept only the layout of their own extraction, so they
replay against the frozen stream, layout record and foundry cards.
"""

import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
STUDIES = {"standby": ROOT / "sim/hv-variant/standby.py",
           "set-point": ROOT / "sim/hv-variant/experiments/set-point-9v5/bench.py",
           "west-port": ROOT / "layout/hv/probes/screen-corners/bench.py"}


def pin(bench):
    """Point the loaded study ``bench`` at the frozen design, and return a function that undoes it."""
    targets = [(bench, "GENERATOR", HERE / "generate_netlist.py"),
               (bench.compare, "DESIGN_NETLIST", HERE / "charge_pump_hv.spice"),
               (bench.compare, "RECORD", HERE / "hv-variant.json")]
    if hasattr(bench, "UNGATED"):
        targets.append((bench, "UNGATED", HERE / "hv-variant.json"))
    saved = [(module, name, getattr(module, name)) for module, name, _ in targets]
    for module, name, value in targets:
        setattr(module, name, value)

    def restore():
        for module, name, value in saved:
            setattr(module, name, value)

    return restore


def main(study):
    spec = importlib.util.spec_from_file_location("replayed_study", STUDIES[study])
    bench = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = bench
    spec.loader.exec_module(bench)
    if study == "west-port":
        # The bench reads the layout from two folders above itself.
        archive, bench.HERE = bench.WEST_RESULTS, HERE / "probes/screen-corners"
        bench.check_west(archive)
    else:
        pin(bench)
        bench.check()
    print(f"{study}: the archived record replays against the frozen design")


if __name__ == "__main__":
    main(sys.argv[1])
