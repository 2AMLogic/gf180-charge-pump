"""Rebuild the fixed-orientation routed variant and verify its geometry and connectivity."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from xml.etree import ElementTree

from klayout import db
from attach_routes import attach
from route_placement import HERE, design, pdk_path
from search import Placement, envelope, projection, units
import run_drc
import run_taps
from erc import run_erc as erc
from lvs import run_lvs as lvs

ROUTED = HERE / "routed"
STREAM = ROUTED / "charge_pump.gds"
RECORD = ROUTED / "record.json"
PLAN = ROUTED / "route-plan.json"
DEF = ROUTED / "routed.def"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_stream(path):
    layout = db.Layout()
    layout.read(str(path))
    return layout


def geometry(source, layout, devices):
    names = {u["cell"] for u in json.loads(design.RECORD.read_text())["unit_pcells"]}
    owners = {d.cell_name for d in devices}

    def inventory(stream):
        top = stream.top_cell()
        leaves = list(units(Placement(top, db.Trans(), top.name), names))
        owned = Counter()
        for leaf in leaves:
            path = [s.split("[")[0] for s in leaf.path.split("/")]
            (owner,) = owners.intersection(path)
            owned[
                owner,
                leaf.cell.name,
                leaf.transform.rot,
                leaf.transform.is_mirror(),
                leaf.box.width(),
                leaf.box.height(),
            ] += 1
        return leaves, owned

    original, before = inventory(source)
    moved, after = inventory(layout)
    require(
        len(original) == len(moved) == 564 and before == after,
        "Device owner, size, orientation or count changed",
    )
    require(layout.dbu == source.dbu == 0.001, "Unexpected database unit")
    for name in names:
        old, new = source.cell(name), layout.cell(name)
        for layer in set(source.layer_infos()) | set(layout.layer_infos()):
            a = db.Region(old.begin_shapes_rec(source.layer(layer)))
            b = db.Region(new.begin_shapes_rec(layout.layer(layer)))
            require((a ^ b).is_empty(), f"{name} changed on layer {layer}")
    require(design.off_grid_vertices(layout) == design.off_grid_placements(layout) == 0, "Off-grid geometry")

    def measure(stream, leaves):
        box = envelope(p.box for p in leaves)
        top = stream.top_cell()
        return {
            "device_bounds_um": [
                round(v * stream.dbu, 3) for v in (box.left, box.bottom, box.right, box.top)
            ],
            "device_rectangle_um2": box.area() * stream.dbu**2,
            "all_polygons": projection(stream, top, box),
            "conducting_layers": projection(stream, top, box, conductors_only=True),
            "whole_stream": projection(stream, top, top.bbox()),
        }

    current = measure(layout, moved)
    require(current["conducting_layers"]["open_fraction"] < 0.10, "Functional open area exceeds goal")
    return {
        "native_instances": len(moved),
        "logical_device_owners": len(owners),
        "native_masters": len(names),
        "source": measure(source, original),
        "routed": current,
    }


def compare_cells(stream, scratch, source_text):
    reference, _ = lvs.reference_netlist(source_text)
    cell_reference, cells = lvs.cell_netlist(source_text)
    require(
        reference == lvs.REFERENCE.read_text() and cell_reference == lvs.CELL_REFERENCE.read_text(),
        "LVS references differ from schematic",
    )
    digest = design.file_sha256(stream)

    def compare(name):
        whole = name == design.TOP_CELL
        ref = lvs.REFERENCE if whole else lvs.CELL_REFERENCE
        request = (
            lvs.canonical_request(str(stream), str(ref))
            if whole
            else lvs.cell_request(name, str(stream), str(ref))
        )
        path = scratch / (name + ".json")
        path.write_text(json.dumps(request))
        report = lvs.klt_lvs(path, scratch / (name + ".report.json"))
        problems = lvs.binding_problems(report, digest, design.file_sha256(ref))
        require(
            not problems and report["status"] == "match" and report["error_count"] == 0,
            f"LVS {name}: {problems or report['status']}",
        )
        counts = {key: value["matched"] for key, value in report["counts"].items()}
        require(
            all(
                value["layout"] == value["reference"] == value["matched"]
                for value in report["counts"].values()
            ),
            f"Unmatched objects in {name}",
        )
        if whole:
            require(
                counts == {"devices": 564, "nets": 39, "pins": 5}
                and report["body_verification"]["status"] == "verified",
                "Incomplete block LVS",
            )
        else:
            require(counts["devices"] == cells[name]["units"], f"Wrong number of devices in {name}")
        return name, counts

    with ThreadPoolExecutor(6) as pool:
        results = dict(pool.map(compare, [design.TOP_CELL, *cells]))
    return {
        "whole": results.pop(design.TOP_CELL),
        "body_verification": "verified",
        "subcircuits": results,
        "reference_sha256": design.file_sha256(lvs.REFERENCE),
        "cells_spice_sha256": design.file_sha256(lvs.CELL_REFERENCE),
    }


def check_supplies(stream, layout, scratch, deck):
    spec = json.loads((design.ROOT / erc.SPEC).read_text())
    report = erc.run_erc(stream, deck)
    cov = report["erc_coverage"]
    require(
        report["erc_status"] == "clean"
        and not (cov["skipped"] or cov["unknown"] or cov["layers_in_stream_without_declaration"]),
        "Incomplete or failing supply ERC",
    )
    erc.verify_wells(db, layout, spec, report)
    counts = {net["name"]: net["matched_islands"] for net in report["nets"]}
    require(all(counts[n] == 1 for n in erc.SUPPLIES), "Split supply")

    # The VDD interface uses a redundant array. Cut all physical Via4s under that pad.
    top, _, label = lvs.supply_pin_label(layout, "vdd")
    point = label.text.trans.disp
    (pad,) = [
        s.box for s in top.shapes(layout.layer(*design.METAL5)).each() if s.is_box() and s.box.contains(point)
    ]
    vias = top.shapes(layout.layer(*design.VIA4))
    cuts = [s for s in vias.each() if s.is_box() and pad.contains(s.box.center())]
    require(len(cuts) == 16, "Unexpected VDD pad via array")
    for via in cuts:
        vias.erase(via)
    opened = scratch / "vdd-open.gds"
    design.write_stream(db, layout, opened)
    damaged = erc.run_erc(opened, deck)
    damaged_counts = {n["name"]: n["matched_islands"] for n in damaged["nets"]}
    findings = [(f["rule"], f["net"]) for f in damaged["erc_findings"]]
    require(
        damaged["erc_status"] == "violations"
        and damaged_counts == {**counts, "vdd": 2}
        and findings == [("erc.unconnected_net", "vdd")],
        "ERC missed the physical VDD open",
    )
    return {
        "status": "clean",
        "supply_islands": counts,
        "well_assignments": "verified",
        "vdd_open_control": {
            "removed_via4_cuts": len(cuts),
            "vdd_islands": damaged_counts["vdd"],
            "findings": findings,
        },
    }


def project_drc(stream, scratch, pins):
    rec = {"stream": {"path": run_drc.rel(stream), "sha256": design.file_sha256(stream)}}
    args = run_drc.drc_argv(("klt",), run_drc.CONTROL, scratch / "drc.json")
    args[-1] = rec["stream"]["path"]
    proc = subprocess.run(args, cwd=design.ROOT, capture_output=True, text=True)
    require(proc.returncode == 0, f"DRC failed: {proc.stderr or proc.stdout[:600]}")
    report = json.loads(proc.stdout)
    run_drc.verify(report, rec, pins, run_drc.deck_rules(("klt",)))
    require(report["violation_count"] == 0, "Project DRC violations")
    return {
        "deck_sha256": pins["drc_deck_hash"],
        "violations": report["violation_count"],
        "checked_rules": len(report["coverage"]["rules_checked"]),
        "negative_control": report["negative_control"]["status"],
    }


def native_drc(stream, scratch, binary):
    output = scratch / "native.lyrdb"
    deck = pdk_path() / "libs.tech/klayout/tech/drc/gf180mcu.drc"
    command = [binary, "-b", "-r", str(deck)]
    for option in [
        f"input={stream}",
        f"report={output}",
        "variant=gf180mcuD",
        "decks=mim,metaltop",
        "threads=2",
        "workers=1",
        "run_mode=flat",
    ]:
        command.extend(["-rd", option])
    with (scratch / "native.log").open("w") as log:
        subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=True)
    database = ElementTree.parse(output)
    rules = sorted(c.findtext("name") for c in database.findall("./categories/category"))
    require(
        len(rules) == 16 and not database.findall("./items/item"),
        "Native MIM or top-metal checks failed or omitted",
    )
    return {"decks": ["mim", "metaltop"], "rules": rules, "markers": 0}


def verify(stream, scratch, binary):
    pins, pdk = design.toolchain_pin.require_pinned()
    deck = design.toolchain_pin.require_deck(pins)["content_hash"]
    source_text = design.NETLIST.read_text()
    _, devices, _, _ = design.flatten(source_text)
    layout = read_stream(stream)
    material = geometry(read_stream(design.STREAM), layout, devices)
    drc = project_drc(stream, scratch, pins)
    with ThreadPoolExecutor(3) as pool:
        cells = pool.submit(compare_cells, stream, scratch, source_text)
        native = pool.submit(native_drc, stream, scratch, binary)
        taps = pool.submit(run_taps.measure, stream, devices)
        supplies = check_supplies(stream, layout, scratch, deck)
        tap = taps.result()
        require(tap["status"] == "pass", "Ring or tap spacing checks failed")
        return {
            "stream_sha256": design.file_sha256(stream),
            "source_sha256": design.file_sha256(design.STREAM),
            "route_plan_sha256": design.file_sha256(PLAN),
            "routed_def_sha256": design.file_sha256(DEF),
            "klayout": pins["klayout_package_exact"],
            "klayout_tools": pins["klt_version"],
            "pdk": pdk["version"],
            "geometry": material,
            "project_drc": drc,
            "native_drc": native.result(),
            "lvs": cells.result(),
            "erc": supplies,
            "taps": {
                "status": tap["status"],
                "mos_rings": len(tap["rings"]),
                "distance_rules": [x["rule"] for x in tap["tap_distances"]],
            },
            "power_route_sizing": json.loads((scratch / "power-routes.json").read_text()),
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="compare a fresh GDS and verification record to the committed variant",
    )
    parser.add_argument(
        "--klayout",
        default=os.environ.get("KLAYOUT_BIN", "klayout"),
        help="native KLayout executable for the GF180 MIM and MetalTop decks",
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(dir=ROUTED) as tmp:
        scratch = Path(tmp)
        shutil.copyfile(PLAN, scratch / PLAN.name)
        stream = scratch / STREAM.name
        attach(scratch, DEF, stream)
        if args.check:
            require(
                stream.read_bytes() == STREAM.read_bytes(), "Replayed GDS differs from the committed stream"
            )
        record = json.dumps(verify(stream, scratch, args.klayout), indent=2) + "\n"
        if args.check:
            require(record == RECORD.read_text(), "Measurements differ from the committed record")
        else:
            stream.replace(STREAM)
            RECORD.write_text(record)
    print(
        f"{100 * json.loads(record)['geometry']['routed']['all_polygons']['open_fraction']:.4f}% open; whole-block and subcircuit verification passed"
    )


if __name__ == "__main__":
    main()
