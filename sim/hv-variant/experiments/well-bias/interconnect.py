"""Join native device cards to the routed capacitance matrix through both layout netlists."""

import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
import json
import math
from pathlib import Path

import layout

PHYSICAL = Path(__file__).resolve().parent / "physical"
PORTS = {"vdd", "vss", "en", "vout", "pgood"}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def checked_netmap(report, lvs):
    gds = "sha256:" + sha((PHYSICAL / "charge_pump_hv.gds").read_bytes())
    if any(r["provenance"]["input"]["content_hash"] != gds for r in (report, lvs)):
        raise ValueError("Extract or LVS report describes a different GDS")
    if (
        lvs["status"] != "match"
        or lvs["error_count"]
        or report["status"] != "extracted"
    ):
        raise ValueError("Require a completed extraction and matching LVS")
    rows = lvs["net_correspondence"]
    netmap = {n["layout"]: n["reference"].lower() for n in rows}
    # LVS indexes nets densely. The standalone extractor preserves gaps in KLayout IDs.
    ordered = sorted(report["nets"], key=lambda n: n["net_id"])
    if (
        {n["name"]: i for i, n in enumerate(ordered)}
        != {n["layout"]: n["layout_id"] for n in rows}
        or len(set(netmap.values())) != len(rows)
        or len(rows) != 80
        or {n["name"] for n in ordered if n["pin"]} != PORTS
    ):
        raise ValueError(
            "The two extractions do not describe the same eighty nets and five ports"
        )
    return netmap


def verify_terminals(devices, netmap):
    g = layout.g
    g.MODELS["sc_diode"] = ("schottky", "draw_sc_diode")
    g.TERMINALS["schottky"] = ("A", "K", "SUB")
    source = layout.physical_circuit(layout.SOURCE.read_text())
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
        if part.model == "sc_diode":
            valid = (actual["a"], actual["c"]) == nets[:2] and device["params"] == {
                "area_um2": 12.4,
                "perimeter_um": 41.24,
            }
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
            raise ValueError(f"Terminal or Schottky geometry mismatch at {path}")
        checked[signature(part)] += 1
    expected = Counter()
    for part in components:
        expected[signature(part)] += part.m * (4 if part.model == "sc_diode" else 1)
    if checked != expected or len(devices) != 756:
        raise ValueError(
            f"Unexpected physical multiplicity: {checked - Counter(expected)}, {Counter(expected) - checked}"
        )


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


def join(lvs_path, report_path, spice_path, spef_path, destination):
    report = json.loads(report_path.read_text())
    netmap = checked_netmap(report, json.loads(lvs_path.read_text()))
    verify_terminals(report["devices"], netmap)
    spice = spice_path.read_bytes()
    options = report["provenance"]["deck"]["options"]
    if report["netlist_sha256"] != sha(spice) or options["metal_top"] != "11K":
        raise ValueError("Require the reported SPICE and 11K metal stack")
    caps, totals = read_caps(spice, report["parasitics"], netmap)
    native = gzip.decompress((PHYSICAL / "native.spice.gz").read_bytes())
    estimates = {"cr0", "cr1", "cr2", "cpa", "cpb"}
    rows = [
        "* Native device cards with measured routed capacitance and ideal conductors."
    ]
    removed = []
    for line in native.decode().splitlines():
        if line.startswith(("*", ".ends")):
            continue
        if line.split()[0] in estimates:
            removed.append(line.split()[0])
        else:
            rows.append(line)
    if sorted(removed) != sorted(estimates):
        raise ValueError(
            "The native circuit does not contain the five expected wiring estimates"
        )
    rows.extend(
        f"Croute{i} {a} {b} {value:.12g}"
        for i, ((a, b), value) in enumerate(sorted(caps.items()))
    )
    routed = "\n".join([*rows, ".ends charge_pump_hv", ""]).encode()
    summary = {
        "gds_sha256": sha((PHYSICAL / "charge_pump_hv.gds").read_bytes()),
        "tool_commit": report["provenance"]["klt_git_commit"],
        "native_devices_sha256": sha(native),
        "routed_circuit_sha256": sha(routed),
        "nets_mapped": len(netmap),
        "geometry_checked_against_schematic_devices": len(report["devices"]),
        "ground_ff": totals["ground"] * 1e15,
        "coupling_ff": totals["coupling"] * 1e15,
        "caps_written": len(caps),
        "metal_top": options["metal_top"],
        "source_pex_sha256": sha(spice),
        "spef_sha256": sha(spef_path.read_bytes()),
    }
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "capacitance.json").write_text(json.dumps(summary, indent=2) + "\n")
    (destination / "routed.spice.gz").write_bytes(gzip.compress(routed, mtime=0))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("lvs", "report", "spice", "spef", "destination"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    join(args.lvs, args.report, args.spice, args.spef, args.destination)
