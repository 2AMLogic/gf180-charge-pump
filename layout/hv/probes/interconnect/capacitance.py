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
from collections import Counter, defaultdict
import gzip
import hashlib
import json
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import generate as hv
from simulate_extracted import foundry_device_cards


def verify_terminals(devices, netmap):
    g = hv.g
    source = hv.NETLIST.read_text()
    _, components, _, _ = g.flatten(source, "charge_pump_hv", allow_ldmos=True)
    paths = {device.cell_name.lower(): device for device in components}

    # Parallel fingers sharing all device attributes may be combined into one PCell.
    def signature(part):
        return part.model, part.width, part.length, part.nets

    checked = Counter()
    for device in devices:
        path = device["instance_path"][-2]["cell"].lower()
        part = paths[path]
        nets = tuple(g.label_of(n).lower() for n in part.nets)
        actual = {pin: netmap[net] for pin, net in device["nets"].items()}
        if part.model.startswith(("nfet", "pfet")):
            ends = (actual["d"], actual["s"])
            expected = (nets[0], nets[2])
            valid = (actual["b"], actual["g"]) == (nets[3], nets[1]) and (
                ends == expected
                if "10v0" in part.model
                else sorted(ends) == sorted(expected)
            )
        elif part.model.startswith("pnp"):
            valid = tuple(actual[k] for k in "cbe") == nets
        else:
            valid = sorted(actual[k] for k in "ab") == sorted(nets[:2]) and (
                "w" not in actual or actual["w"] == nets[2]
            )
        if not valid:
            raise ValueError(f"Device terminal mismatch at {path}")
        checked[signature(part)] += 1
    expected = Counter()
    for part in components:
        expected[signature(part)] += part.m
    if checked != expected:
        raise ValueError(
            f"Unexpected physical multiplicity: {checked - Counter(expected)}, {Counter(expected) - checked}"
        )
    if len(devices) != json.loads((hv.HERE / "record.json").read_text())["instances"]:
        raise ValueError(f"Unexpected physical device count: {len(devices)}")


def read_caps(spice, report, netmap):
    def base(node):
        return "vss" if node in ("vsubs", "0") else netmap[node.split("__")[0]]

    caps, totals, counts = defaultdict(float), defaultdict(float), Counter()
    for line in spice.decode().replace("\n+ ", " ").splitlines():
        if not line.startswith("C") or line.startswith("C$"):
            continue
        name, left, right, value = line.split()
        kind = "coupling" if name.startswith("Ccc") else "ground"
        counts[kind] += 1
        totals[kind] += float(value)
        a, b = base(left), base(right)
        if a != b:
            caps[tuple(sorted((a, b)))] += float(value)
    for kind, count, total in (
        ("ground", "c_count", "total_capacitance_ff"),
        ("coupling", "cc_count", "total_coupling_capacitance_ff"),
    ):
        if counts[kind] != report[count] or not math.isclose(
            totals[kind] * 1e15, report[total], rel_tol=5e-6
        ):
            raise ValueError(
                f"SPICE and extraction report disagree on {kind} capacitance"
            )
    return caps, totals


def write_circuit(work):
    def record(name):
        return json.loads((work / name).read_bytes())

    lvs = record("project-lvs.json")
    extract = record("extract.json")
    digest = hashlib.sha256((hv.HERE / "charge_pump_hv.gds").read_bytes()).hexdigest()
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
