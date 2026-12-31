"""Build the experimental macro or reconstruct its capacitance model from matched extractions."""

import argparse
from collections import Counter
from dataclasses import replace
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from xml.etree import ElementTree

HERE = Path(__file__).resolve().parent
HV = HERE.parents[1]
sys.path.insert(0, str(HV))
import generate as hv
import verify
from routed_capacitance import check_terminals, read_caps, read_matched_extraction, schematic_nets
from simulate_extracted import native_netlist, pdk_device_cards


class WellTrackingBuilder(hv.HVBuilder):
    def oriented(self, name, build):
        # Keep the new precharge N-LDMOS in the same world orientation
        # as the output clamp. The shuttle's MDN.10d deck is axis sensitive.
        if name.startswith(("XPRIMEWELL", "XPRIMETAP", "XPRIMEA", "XPRIMEB", "XDISC")):
            self.planned_rotation[name] = False
        return super().oriented(name, build)

    def pack_children(self, children, gap, top):
        if not top:
            return super().pack_children(children, gap, top)
        # Keep the north pad row and west VOUT inside the quarter-slot width.
        rows = []
        widths = []

        def size(name):
            box = children[name].bbox()
            return (box.height(), box.width()) if children[name].name in self.rotated else (box.width(), box.height())

        for name in sorted(children, key=lambda key: (-size(key)[1], -size(key)[0], key)):
            width, _ = size(name)
            for index, used in enumerate(widths):
                if used + gap[0] + width <= hv.g.to_dbu(935):
                    rows[index].append(name)
                    widths[index] += gap[0] + width
                    break
            else:
                rows.append([name])
                widths.append(width)
        return hv.g.floorplan_rows(self.db, {"rows": rows, "span": {}, "rotate": []}, children,
                                   self.cell_pins, self.rotated, gap)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def foundry(work, tech):
    work, tech = work.resolve(), tech.resolve()
    if (tech.parents[2] / "SOURCES").read_text().strip() != "open_pdks " + verify.SHUTTLE_PDK:
        raise ValueError("shuttle PDK revision differs")
    stream, reference = work / "charge_pump_hv.gds", work / "foundry-reference.spice"
    record = json.loads((work / "record.json").read_text())
    if digest(stream) != record["gds_sha256"]:
        raise ValueError("GDS differs from the generated record")

    def run(directory, name, runset, options):
        args = ["klayout", "-b", "-r", str(tech / runset)]
        for option in options:
            args.extend(["-rd", option])
        log = directory / (name + ".log")
        with log.open("w") as handle:
            subprocess.run(args, cwd=directory, env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
                           stdout=handle, stderr=subprocess.STDOUT, check=True)
        return log.read_text()

    run(work, "drc", "drc/gf180mcu.drc", [
        f"input={stream}", f"report={work / 'drc.lyrdb'}", "variant=gf180mcuD",
        "decks=all,-antenna,-density,-cup", "workers=1", "threads=2",
    ])
    items = ElementTree.parse(work / "drc.lyrdb").findall("./items/item")
    rules = Counter(i.findtext("category").strip("'") for i in items)
    published = json.loads((HV / "deck-comparison.json").read_text())
    if {item.findtext("cell") for item in items} != set(published["published_marker_cells"]):
        raise ValueError("DRC markers fall outside the disclosed PCell")
    intact = verify.compare(work, "lvs", stream, runner=run, schematic=reference, report_directory=work)
    opened = work / "vout-open.gds"
    verify.disconnect_vout(opened, source=stream)
    control = verify.compare(work, "vout-open", opened, runner=run, schematic=reference, report_directory=work)
    ldmos = {model: count for model, count in record["instances_by_model"].items() if "10v0_asym" in model}
    geometry = verify.ldmos_junctions(work / "lvs.spice", ldmos)
    result = {
        "gds_sha256": digest(stream), "reference_sha256": digest(reference),
        "shuttle_pdk": verify.SHUTTLE_PDK, "deck_image": verify.IMAGE,
        "host_klayout": subprocess.check_output(["klayout", "-v"], text=True).strip(),
        "native_drc": {"markers": len(items), "rule_counts": rules}, "native_lvs": intact,
        "native_ldmos_junctions": geometry, "native_vout_open": control,
        "artifacts": {name: digest(work / name) for name in
                      ("drc.lyrdb", "lvs.log", "lvs.lvsdb", "lvs.spice", "vout-open.gds", "vout-open.lvsdb")},
    }
    (work / "foundry.json").write_text(json.dumps(result, indent=2) + "\n")
    if (intact["status"] != "match" or intact["devices"] != {"Match": record["instances"]}
            or intact["pins"] != {"Match": 5} or control["status"] != "mismatch"
            or geometry["status"] != "match" or rules != {"DF.13_MV": 3, "MDN.17": 3}):
        raise ValueError("physical checks differ from the expected limits; see foundry.json")


def extract(work, schematic):
    stream = work / "charge_pump_hv.gds"
    record = json.loads((work / "record.json").read_text())
    if (record["gds_sha256"], record["netlist_sha256"]) != (digest(stream), digest(schematic)):
        raise ValueError("GDS or schematic differs from the layout record")
    native = json.loads((work / "foundry.json").read_text())
    if (native["gds_sha256"] != digest(stream) or native["reference_sha256"] != digest(work / "foundry-reference.spice")
            or native["native_lvs"]["status"] != "match"
            or any(native["artifacts"][name] != digest(work / name) for name in ("lvs.log", "lvs.spice", "lvs.lvsdb"))):
        raise ValueError("foundry LVS evidence differs from this stream and its device extraction")
    components = hv.g.flatten(schematic.read_text(), "charge_pump_hv", allow_ldmos=True)[1]
    spice, report, netmap = read_matched_extraction(
        work, stream, lambda devices, names: check_terminals(devices, names, components, record["instances"]),
        schematic_nets(components),
    )
    if set(report["parasitics"]["critical_nets"]) != set(netmap):
        raise ValueError("lateral coupling must cover every LVS-matched net")
    if native["native_lvs"]["nets"] != {"Match": len(netmap)}:
        raise ValueError("foundry and project LVS net counts differ")
    caps, totals = read_caps(spice, report["parasitics"], netmap)
    native, matched = native_netlist(work)
    cards = pdk_device_cards(native)
    if len(cards) != record["instances"] or len(matched) != len(cards):
        raise ValueError("foundry LVS did not match every generated device")
    circuit = "\n".join([
        "* Foundry device cards with the KLayout interconnect capacitance matrix.",
        ".subckt charge_pump_hv vdd vss en vout pgood", *cards.values(),
        *(f"Croute{i} {a} {b} {value:.16g}" for i, ((a, b), value) in enumerate(sorted(caps.items()))),
        ".ends charge_pump_hv", "",
    ]).encode()
    (work / "capacitance.spice.gz").write_bytes(gzip.compress(circuit, mtime=0))
    names = ("record.json", "charge_pump_hv.gds", "foundry-reference.spice", "lvs.spice", "lvs.lvsdb",
             "lvs.log", "project-lvs.json", "extract.json", "devices.spice")
    inputs = {name: digest(work / name) for name in names}
    receipt = {
        "inputs": inputs, "schematic_sha256": digest(schematic), "gds_sha256": digest(stream),
        "circuit_sha256": hashlib.sha256(circuit).hexdigest(), "wire_resistance": "ideal",
        "devices": len(cards), "nets": len(netmap), "capacitors": len(caps),
        "ground_pf": totals["ground"] * 1e12, "coupling_pf": totals["coupling"] * 1e12,
    }
    (work / "capacitance.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(f"{len(cards)} devices, {len(netmap)} nets, {len(caps)} routed capacitances")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("layout", "foundry", "capacitance", "export"))
    p.add_argument("schematic", type=Path)
    p.add_argument("work", type=Path)
    p.add_argument("--pdk", type=Path, help="pinned gf180mcuD directory, required for layout")
    p.add_argument("--tech", type=Path, help="shuttle PDK libs.tech/klayout/tech directory")
    args = p.parse_args()
    if args.action == "layout":
        if not args.pdk:
            p.error("layout requires --pdk")
        hv.generate(args.work, args.pdk, builder_type=WellTrackingBuilder, netlist=args.schematic)
    elif args.action == "foundry":
        if not args.tech:
            p.error("foundry requires --tech")
        foundry(args.work, args.tech)
    elif args.action == "export":
        from export_macro import VARIANTS, export_views

        record = json.loads((args.work / "record.json").read_text())
        if record["netlist_sha256"] != digest(args.schematic):
            raise ValueError("macro SPICE differs from the layout source")
        definition = replace(
            VARIANTS["hv"], key="well_tracking", default_macro_name="charge_pump_hv_tracked_wells",
            source_gds=(args.work / "charge_pump_hv.gds").resolve(),
            expected_source_sha256=record["gds_sha256"], source_spice=args.schematic.resolve(),
            expected_size_um=tuple(record["outline_xywh_um"][2:]),
        )
        summary = export_views(args.work / "macro", definition)
        (args.work / "macro/views.json").write_text(json.dumps(summary, indent=2) + "\n")
    else:
        extract(args.work, args.schematic)


if __name__ == "__main__":
    main()
