"""Bind the written per-terminal wire network to the matched foundry devices and report its coverage."""

import argparse
from collections import Counter, defaultdict
import math
import gzip
import hashlib
import json
from pathlib import Path
import re

from physical import digest, hv, native_netlist, pdk_device_cards, check_terminals


def read(work, name):
    return json.loads((work / name).read_bytes())


def adapt(work, schematic):
    record = read(work, "record.json")
    stream = digest(work / "charge_pump_hv.gds")
    if record["gds_sha256"] != stream or record["netlist_sha256"] != digest(schematic):
        raise ValueError("expected the generated GDS and its own schematic")
    receipt = read(work, "foundry.json")
    if receipt["gds_sha256"] != stream or receipt["native_lvs"]["status"] != "match":
        raise ValueError("a matched foundry extraction of this layout is required")
    for name in ("lvs.log", "lvs.spice", "lvs.lvsdb"):
        if digest(work / name) != receipt["artifacts"][name]:
            raise ValueError(f"foundry extraction differs: {name}")

    pex, extracted, lvs = (read(work, n) for n in ("pex.json", "graph-devices.json", "graph-lvs.json"))
    provenance = pex["provenance"]
    if (provenance["klayout_version_mismatch"] or provenance["deck"]["options"]["metal_top"] != "11K"
            or pex["extraction"]["unsupported_devices"] or pex["extraction"]["device_count"] != record["instances"]):
        raise ValueError("expected the supported KLayout engine, the 11K stack and every physical device")
    for report in (pex, extracted, lvs):
        prov = report["provenance"]
        if (prov["input"]["content_hash"] != "sha256:" + stream
                or any(prov[k] != provenance[k] for k in ("klt_git_commit", "klayout_version"))):
            raise ValueError("physical wire reports are from different GDS files or tool versions")
    graph = pex["extraction"]["resistance_graph"]
    if not graph["resistance_network"] or lvs["status"] != "match" or lvs["error_count"]:
        raise ValueError("expected a written resistance network and a matched project LVS")
    path = work / "network/charge_pump_hv_pex.spice"
    if digest(path) != pex["extraction"]["netlist_sha256"]:
        raise ValueError("written network differs from its report")
    names = {row["layout"]: row["reference"].lower() for row in lvs["net_correspondence"]}
    if (len(names) != pex["extraction"]["net_count"] or len(set(names.values())) != len(names)
            or set(names) != set(pex["extraction"]["critical_nets"])
            or set(names) != {r["net"] for r in graph["nets"]}
            or set(names) != {r["name"] for r in extracted["nets"]}):
        raise ValueError("resistance graph does not cover the matched layout nets")
    parts = hv.g.flatten(schematic.read_text(), "charge_pump_hv", allow_ldmos=True)[1]
    check_terminals(extracted["devices"], names, parts, record["instances"])

    source, matched = native_netlist(work)
    foundry = defaultdict(set)
    for call in pdk_device_cards(source).values():
        name, *fields = call.split()
        number = "$" + name[2:]
        cell = matched[number].rsplit("_", 1)[0]
        foundry[cell].add(tuple(fields))
    devices = {device["name"]: device for device in extracted["devices"]}
    terminal_nodes = defaultdict(list)
    wires = defaultdict(list)
    connected = defaultdict(set)
    rows = []

    def mapped(node):
        if node in ("vsubs", "0"):
            return node
        base, sep, suffix = node.partition("__")
        return names[base] + sep + suffix

    for line in path.read_text().replace("\n+ ", " ").splitlines():
        if not line or line[0] in ".*":
            continue
        card, *fields = line.split()
        if re.fullmatch(r"[MQCX]\$\d+", card):
            device = devices.pop(card[1:])
            cell = device["instance_path"][-2]["cell"].lower()
            # A parallel group can use one foundry template only when every
            # finger has identical terminals, PDK model and native geometry.
            if len(foundry[cell]) != 1:
                raise ValueError(f"ambiguous native geometry or terminals: {cell}")
            template, = foundry[cell]
            order = {"M": "dgsb", "Q": "cbe", "C": "ab", "X": "abw"}[card[0]]
            raw_nodes = fields[:len(order)]
            bases = [node.split("__")[0] for node in raw_nodes]
            if bases != [device["nets"][key] for key in order]:
                raise ValueError(f"{card}: split network does not follow the project device terminals")
            nodes = [mapped(n) for n in raw_nodes]
            base_names = [names[n] for n in bases]
            for base, node in zip(base_names, nodes):
                terminal_nodes[base].append(node)
            if tuple(base_names) != template[:len(order)]:
                # Source and drain may be interchanged only for symmetric MOS.
                # The two ends of a passive may be reciprocally identified by LVS.
                if card[0] == "M" and "10v0_asym" not in template[4]:
                    a, b = 0, 2
                elif card[0] in ("C", "X"):
                    a, b = 0, 1
                else:
                    raise ValueError(f"{card}: foundry terminal mismatch at {cell}")
                base_names[a], base_names[b] = base_names[b], base_names[a]
                nodes[a], nodes[b] = nodes[b], nodes[a]
                if tuple(base_names) != template[:len(order)]:
                    raise ValueError(f"{card}: foundry terminal mismatch at {cell}")
            rows.append(" ".join(["Xwire" + card[1:].removeprefix("$"), *nodes, *template[len(order):]]))
        else:
            if card[0] not in "RC" or len(fields) != 3:
                raise ValueError(f"unexpected wire card: {line}")
            a, b, value = fields
            if card[0] == "R" and a != "vsubs":
                net = names[a.split("__")[0]]
                ohms = float(value)
                if net != names[b.split("__")[0]] or not math.isfinite(ohms) or ohms <= 0:
                    raise ValueError(f"invalid intra-net resistance: {line}")
                wires[net].append(ohms)
                connected[mapped(a)].add(mapped(b))
                connected[mapped(b)].add(mapped(a))
            rows.append(" ".join([card, mapped(a), mapped(b), value]))
    if devices:
        raise ValueError(f"missing {len(devices)} device cards in the PEX network")

    circuit = "\n".join(["* Matched foundry devices with the written KLayout resistance network.",
                         ".subckt charge_pump_hv vdd vss en vout pgood", *rows, ".ends charge_pump_hv", ""]).encode()
    nets = {}
    for row in graph["nets"]:
        name = names[row["net"]]
        nodes = terminal_nodes[name]
        seen, pending = {name}, [name]
        while pending:
            neighbours = connected[pending.pop()] - seen
            seen.update(neighbours)
            pending.extend(neighbours)
        if set(nodes) - seen:
            raise ValueError(f"{name}: a device terminal has no wire path to its net")
        nets[name] = {
            "written": row["network"]["written"], "fallback_reason": row["network"]["fallback_reason"],
            "diagnostics": row["diagnostics"], "wire_resistors": len(wires[name]),
            "wire_element_range_ohm": [min(wires[name]), max(wires[name])] if wires[name] else [],
            "device_terminals": len(nodes),
            "distinct_device_nodes": len(set(nodes)), "terminals_on_base_node": nodes.count(name),
            "terminal_pairs_on_same_node": sum(n * (n - 1) // 2 for n in Counter(nodes).values()),
        }
    result = {
        "gds_sha256": stream, "schematic_sha256": digest(schematic),
        "circuit_sha256": hashlib.sha256(circuit).hexdigest(), "wire_resistance": "KLayout graph with reported fallbacks",
        "pex_spice_sha256": digest(path), "inputs": {n: digest(work / n) for n in
                                                     ("foundry.json", "pex.json", "graph-lvs.json", "graph-devices.json")},
        "graph_derived_nets": graph["graph_derived_nets"], "legacy_nets": graph["legacy_nets"],
        "nets": dict(sorted(nets.items())),
    }
    (work / "resistance.spice.gz").write_bytes(gzip.compress(circuit, mtime=0))
    (work / "resistance.json").write_text(json.dumps(result, indent=2) + "\n")
    print(f"{len(nets)} nets, {graph['graph_derived_nets']} graph derived and {graph['legacy_nets']} legacy")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("schematic", type=Path)
    parser.add_argument("work", type=Path)
    args = parser.parse_args()
    adapt(args.work, args.schematic)
