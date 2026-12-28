"""Build a capacitance-only circuit from matching foundry and project extractions."""

import argparse
import gzip
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import generate as hv
from routed_capacitance import (
    check_terminals,
    read_caps,
    read_matched_extraction,
    schematic_devices,
    schematic_nets,
)
from simulate_extracted import foundry_device_cards


def verify_terminals(devices, netmap, components):
    check_terminals(devices, netmap, components, 448)


def write_circuit(work):
    components = schematic_devices(hv)
    spice, extract, netmap = read_matched_extraction(
        work,
        work / "charge_pump_hv.gds",
        lambda devices, netmap: verify_terminals(devices, netmap, components),
        schematic_nets(components),
    )
    caps, totals = read_caps(spice, extract["parasitics"], netmap)
    calls = list(foundry_device_cards(work).values())
    text = "\n".join(
        [
            "* Native foundry devices with actual routed capacitance and ideal conductors.",
            ".subckt charge_pump_hv vdd vss en vout pgood",
            *calls,
            *[
                f"Cwire{i} {a} {b} {v:.12g}"
                for i, ((a, b), v) in enumerate(sorted(caps.items()))
            ],
            ".ends charge_pump_hv",
            "",
        ]
    )
    (work / "capacitance.spice.gz").write_bytes(gzip.compress(text.encode(), mtime=0))
    print(
        f"{len(caps)} distinct capacitances, {totals['ground'] * 1e12:.6f} pF to substrate, {totals['coupling'] * 1e12:.6f} pF coupling"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    write_circuit(parser.parse_args().work)
