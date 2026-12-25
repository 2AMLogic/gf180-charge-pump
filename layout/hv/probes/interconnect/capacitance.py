"""Build the routed-capacitance circuit from matching foundry and project extractions.

The work directory holds the foundry LVS run of ``layout/hv/verify.py --work``
(``lvs.lvsdb``, ``lvs.log``, ``lvs.spice``), the project LVS report
(``klt lvs lvs.json --format json > project-lvs.json``) and the parasitic
extraction of the same stream (``klt extract ... --critical-net-all
--critical-net-pattern '\\$*' --distributed-rc --substrate-tie-ohms 1e-3
--report-parasitics slim --deck-option metal_top=11K``, writing
``devices.spice``, ``extract.json`` and ``wires.spef``), all under the
klayout-tools build ``measurements.json`` names.
"""

import argparse
import gzip
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import generate as hv
from routed_capacitance import (
    check_terminals,
    read_caps,
    read_matched_extraction,
    schematic_nets,
)
from simulate_extracted import foundry_device_cards


def schematic():
    """The flattened design netlist's devices: they bind the terminal check and count its nets."""
    return hv.g.flatten(
        hv.NETLIST.read_text(), "charge_pump_hv", allow_ldmos=True
    )[1]


def verify_terminals(devices, netmap):
    instances = json.loads((hv.HERE / "record.json").read_text())["instances"]
    check_terminals(devices, netmap, schematic(), instances)


def write_circuit(work):
    spice, extract, netmap = read_matched_extraction(
        work, hv.HERE / "charge_pump_hv.gds", verify_terminals, schematic_nets(schematic())
    )
    caps, totals = read_caps(spice, extract["parasitics"], netmap)
    calls = list(foundry_device_cards(work).values())
    text = "\n".join(
        [
            "* Foundry device cards with the KLayout interconnect capacitance matrix.",
            ".subckt charge_pump_hv vdd vss en vout pgood",
            *calls,
            *[
                f"Croute{i} {a} {b} {v:.16g}"
                for i, ((a, b), v) in enumerate(sorted(caps.items()))
            ],
            ".ends charge_pump_hv",
            "",
        ]
    )
    (work / "capacitance.spice").write_text(text)
    print(
        f"{len(caps)} distinct capacitances, {totals['ground'] * 1e12:.6f} pF to substrate, {totals['coupling'] * 1e12:.6f} pF coupling"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("work", type=Path)
    write_circuit(parser.parse_args().work)
