"""Build a capacitance-only circuit from matching foundry and project extractions."""

import argparse
import gzip
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import generate as hv
from routed_capacitance import check_terminals, read_caps
from simulate_extracted import foundry_device_cards


def verify_terminals(devices, netmap):
    _, components, _, _ = hv.g.flatten(
        hv.NETLIST.read_text(), "charge_pump_hv", allow_ldmos=True
    )
    check_terminals(devices, netmap, components, 448)


def write_circuit(work):
    def record(name):
        return json.loads((work / name).read_bytes())

    lvs = record("project-lvs.json")
    extract = record("extract.json")
    digest = hashlib.sha256((work / "charge_pump_hv.gds").read_bytes()).hexdigest()
    for report in (lvs, extract):
        if report["provenance"]["input"]["content_hash"] != "sha256:" + digest:
            raise ValueError("Input GDS and extractor report disagree")
    if (
        lvs["status"] != "match"
        or lvs["error_count"]
        or extract["status"] != "extracted"
    ):
        raise ValueError("Require matching project LVS and a complete extraction")
    rows = lvs["net_correspondence"]
    netmap = {n["layout"]: n["reference"].lower() for n in rows}
    ordered = sorted(extract["nets"], key=lambda n: n["net_id"])
    if (
        len(netmap) != 56
        or len(set(netmap.values())) != 56
        or {n["name"]: i for i, n in enumerate(ordered)}
        != {n["layout"]: n["layout_id"] for n in rows}
        or {n["name"] for n in ordered if n["pin"]}
        != {"vss", "vdd", "en", "pgood", "vout"}
    ):
        raise ValueError(
            "Project LVS and extraction disagree on the 56 nets or five ports"
        )
    verify_terminals(extract["devices"], netmap)
    spice = (work / "devices.spice").read_bytes()
    if (
        hashlib.sha256(spice).hexdigest() != extract["netlist_sha256"]
        or extract["provenance"]["deck"]["options"]["metal_top"] != "11K"
    ):
        raise ValueError("Require the reported SPICE file and the 11K top metal stack")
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
