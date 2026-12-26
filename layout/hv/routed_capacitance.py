"""Shared device-terminal, routed-capacitance and matched-extraction gates for the HV writers."""

import hashlib
import json
import math
from collections import Counter, defaultdict


def check_terminals(
    devices,
    netmap,
    components,
    expected_count,
    *,
    extra_rules=(),
    mismatch="Device terminal mismatch",
):
    rules = dict(extra_rules)
    paths = {device.cell_name.lower(): device for device in components}

    # Parallel fingers sharing all device attributes may be combined into one PCell.
    def signature(part):
        return part.model, part.width, part.length, part.nets

    checked = Counter()
    for device in devices:
        path = device["instance_path"][-2]["cell"].lower()
        part = paths[path]
        nets = tuple(n.replace(".", "_").lower() for n in part.nets)
        actual = {pin: netmap[net] for pin, net in device["nets"].items()}
        if part.model in rules:
            check, _ = rules[part.model]
            valid = check(device, actual, nets)
        elif part.model.startswith(("nfet", "pfet")):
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
            raise ValueError(f"{mismatch} at {path}")
        checked[signature(part)] += 1
    expected = Counter()
    for part in components:
        _, factor = rules.get(part.model, (None, 1))
        expected[signature(part)] += part.m * factor
    if checked != expected:
        extra, missing = checked - expected, expected - checked
        raise ValueError(f"Unexpected physical multiplicity: {extra}, {missing}")
    if len(devices) != expected_count:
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


def schematic_devices(hv):
    """Flatten the writer's design netlist once: the one device list that counts the nets and binds the terminal check."""
    return hv.g.flatten(
        hv.NETLIST.read_text(), "charge_pump_hv", allow_ldmos=True
    )[1]


def schematic_nets(devices):
    """Every net a matched extraction must map: the distinct terminal nets of the flattened schematic."""
    return {net for device in devices for net in device.nets}


def read_matched_extraction(work, gds_path, verify_terminals, nets):
    def record(name):
        return json.loads((work / name).read_bytes())

    lvs = record("project-lvs.json")
    extract = record("extract.json")
    digest = hashlib.sha256(gds_path.read_bytes()).hexdigest()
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
        len(netmap) != len(nets)
        or len(set(netmap.values())) != len(nets)
        or {n["name"]: i for i, n in enumerate(ordered)}
        != {n["layout"]: n["layout_id"] for n in rows}
        or {n["name"] for n in ordered if n["pin"]}
        != {"vss", "vdd", "en", "pgood", "vout"}
    ):
        raise ValueError(
            f"Project LVS and extraction disagree on the {len(nets)} nets or five ports"
        )
    verify_terminals(extract["devices"], netmap)
    spice = (work / "devices.spice").read_bytes()
    if (
        hashlib.sha256(spice).hexdigest() != extract["netlist_sha256"]
        or extract["provenance"]["deck"]["options"]["metal_top"] != "11K"
    ):
        raise ValueError("Require the reported SPICE file and the 11K top metal stack")
    return spice, extract, netmap
