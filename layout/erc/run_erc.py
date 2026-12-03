"""Reproduce the 5 V pump's supply ERC and the physical VDD-pad open control."""

import argparse
import json
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

LAYOUT = Path(__file__).resolve().parents[1]
ROOT = LAYOUT.parent
sys.path.insert(0, str(LAYOUT))
import generate_layout as design
import toolchain_pin
from lvs import run_lvs

SPEC = Path("layout/erc/supply-spec.json")
REPORT = LAYOUT / "erc/report.json"
CONTROL = LAYOUT / "erc/vdd-open.json"
SUPPLIES = {"vdd", "vss", "vout", "xcore_vr"}


def digest(path):
    return "sha256:" + design.file_sha256(path)


def run_erc(stream, deck_hash):
    args = [
        "klt",
        "erc",
        str(stream),
        str(SPEC),
        "--top",
        design.TOP_CELL,
        "--deck",
        toolchain_pin.DRC_DECK,
        "--findings-only",
        "--compact",
        "--format",
        "json",
    ]
    proc = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, check=False)
    # ERC findings exit 3. A clean --findings-only run leaves antenna unchecked (exit 4).
    if proc.returncode not in (3, 4):
        raise ValueError(f"klt erc exited {proc.returncode}: {proc.stderr or proc.stdout}")
    report = json.loads(proc.stdout)
    provenance = report["provenance"]
    if (
        provenance["deck"]["content_hash"],
        provenance["input"]["content_hash"],
        provenance["spec"]["content_hash"],
    ) != (deck_hash, digest(ROOT / stream), digest(ROOT / SPEC)):
        raise ValueError("ERC provenance differs from the pinned deck, input stream or supply spec")
    return report


def verify_wells(db, layout, spec, report):
    """Check the spec's well selections against the placed SPICE instances, including shared PCells."""
    top = layout.cell(design.TOP_CELL)
    for number in (12, 204):  # DNwell and LVPwell, absent from these devices
        layer = layout.find_layer(number, 0)
        if layer is not None and not top.begin_shapes_rec(layer).at_end():
            raise ValueError(f"drawn {number}/0 needs an isolated-body declaration")
    well = layout.find_layer(21, 0)
    if well is None:
        raise ValueError("missing Nwell layer 21/0")
    _, devices, _, _ = design.flatten(design.NETLIST.read_text())
    expected = {}
    for device in devices:
        kind = design.MODELS[device.model][0]
        if kind == "pnp":
            collector, base, _ = device.nets
            expected[device.cell_name] = base
            substrate = collector
        elif device.model.startswith("pfet"):
            expected[device.cell_name] = design.label_of(device.nets[3])
            continue
        elif kind == "mos" or kind == "res":
            substrate = device.nets[-1]
        else:
            continue  # MIM has two plates and no bulk terminal
        if substrate != "vss":
            raise ValueError(f"{device.path}: source substrate terminal is on {substrate}")

    # Collect the drawn wells of each source device at its actual top-cell transform.
    by_net = defaultdict(db.Region)
    for inst in top.begin_instances_rec().each():
        cell = inst.inst_cell()
        if cell.name in expected:
            shapes = db.Region(cell.begin_shapes_rec(well))
            if shapes.is_empty():
                raise ValueError(f"{cell.name}: source body has no drawn Nwell")
            by_net[expected.pop(cell.name)] += shapes.transformed(inst.trans() * inst.inst_trans())
    if expected:
        raise ValueError(f"missing layout instances for source bodies: {sorted(expected)}")

    def well_ids(region):
        # klt identifies a merged well by its bounding box in integer DBU.
        result = set()
        for polygon in region.merged().each():
            box = polygon.bbox()
            result.add(f"{box.left},{box.bottom},{box.right},{box.top}")
        return result

    source_wells = {(key, net) for net, shapes in by_net.items() for key in well_ids(shapes)}
    all_wells = well_ids(db.Region(top.begin_shapes_rec(well)))
    tie_nets = {tie["name"]: tie["net"] for tie in spec["ties"]}
    measured_wells = {
        (body["id"], tie_nets[tie])
        for body in report["provenance"]["substrate_bodies"]
        if body["kind"] == "well"
        for tie in body["ties"]
    }
    if {key for key, _ in source_wells} != all_wells or source_wells != measured_wells:
        raise ValueError("drawn Nwell islands, source bulk assignments and ERC well selections disagree")
    substrates = [body["ties"] for body in report["provenance"]["substrate_bodies"] if body["kind"] == "substrate"]
    if substrates != [["substrate"]] or tie_nets["substrate"] != "vss":
        raise ValueError("source VSS bulk domain has no corresponding substrate ERC")


def verify_intact(db, layout, spec, report):
    declared = {net["name"] for net in spec["nets"] if net.get("kind") == "supply"}
    counts = {row["name"]: row["matched_islands"] for row in report["nets"]}
    if declared != SUPPLIES or any(counts.get(net) != 1 for net in SUPPLIES):
        raise ValueError(f"expected one island per supply, observed {counts}")
    coverage = report["erc_coverage"]
    if (
        report["erc_status"] != "clean"
        or coverage["skipped"]
        or coverage["unknown"]
        or coverage["layers_in_stream_without_declaration"]
    ):
        raise ValueError(f"intact ERC {report['erc_status']}: {report['erc_findings']}, coverage {coverage}")
    for tie in spec["ties"]:
        if "erc.missing_tie:" + json.dumps([tie["name"]]) not in coverage["checked"]:
            raise ValueError(f"missing ERC tie coverage for {tie['name']}")
    verify_wells(db, layout, spec, report)

    reference, _ = run_lvs.reference_netlist(design.NETLIST.read_text())
    if reference != run_lvs.REFERENCE.read_text():
        raise ValueError("item 4 LVS reference differs from the current SPICE source")
    lvs = run_lvs.load_report(run_lvs.REPORT)
    problems = run_lvs.binding_problems(lvs, design.file_sha256(design.STREAM), design.file_sha256(run_lvs.REFERENCE))
    if problems or lvs["status"] != "match" or lvs["body_verification"]["status"] != "verified":
        raise ValueError(f"full-block LVS {lvs['status']}, body {lvs['body_verification']['status']}: {problems}")
    pairs = {(r["layout"], r["reference"], r["pin"]) for r in lvs["net_correspondence"]}
    for net in declared:
        if (net, net.upper(), net != "xcore_vr") not in pairs:
            raise ValueError(f"full-block LVS has no exact source correspondence for {net}")


def open_control(db, layout, intact, deck_hash):
    top, _, label = run_lvs.supply_pin_label(layout, "vdd")
    vias = top.shapes(layout.find_layer(*design.VIA4))
    candidates = [s for s in vias.each() if s.is_box() and s.box.contains(label.text.trans.disp)]
    if len(candidates) != 1:
        raise ValueError(f"expected one Via4 beneath the VDD pad label, found {len(candidates)}")
    box = candidates[0].box
    vias.erase(candidates[0])
    with tempfile.TemporaryDirectory() as scratch:
        stream = Path(scratch) / "vdd-open.gds"
        design.write_stream(db, layout, stream)
        damaged = run_erc(stream, deck_hash)

    intact_counts = {r["name"]: r["matched_islands"] for r in intact["nets"]}
    cut_counts = {r["name"]: r["matched_islands"] for r in damaged["nets"]}
    findings = damaged["erc_findings"]
    if (
        damaged["erc_status"] != "violations"
        or intact_counts["vdd"] != 1
        or cut_counts != {**intact_counts, "vdd": 2}
        or [(f["rule"], f["net"]) for f in findings] != [("erc.unconnected_net", "vdd")]
    ):
        raise ValueError(f"physical VDD open did not produce the predicted isolated pad: {cut_counts}, {findings}")
    return {
        "top": top.name,
        "removed": {"net": "vdd", "layer": "41/0", "bbox_dbu": [box.left, box.bottom, box.right, box.top]},
        "source_sha256": digest(design.NETLIST),
        "spec_sha256": intact["provenance"]["spec"]["content_hash"],
        "deck_hash": deck_hash,
        "intact": {
            "stream_sha256": digest(design.STREAM),
            "erc_status": intact["erc_status"],
            "islands": intact_counts,
        },
        "open": {
            "stream_sha256": damaged["provenance"]["input"]["content_hash"],
            "erc_status": damaged["erc_status"],
            "islands": cut_counts,
            "findings": findings,
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="rerun both streams and compare with committed evidence")
    args = parser.parse_args()
    pins, _ = toolchain_pin.require_pinned()
    deck = toolchain_pin.require_deck(pins)["content_hash"]
    from klayout import db

    layout = db.Layout()
    layout.read(str(design.STREAM))
    intact = run_erc(design.STREAM.relative_to(ROOT), deck)
    verify_intact(db, layout, json.loads((ROOT / SPEC).read_text()), intact)
    control = open_control(db, layout, intact, deck)
    if args.check:
        for path, fresh in ((REPORT, intact), (CONTROL, control)):
            if json.loads(path.read_text()) != fresh:
                raise ValueError(f"{path.name} differs from a fresh measurement")
    else:
        REPORT.write_text(json.dumps(intact, indent=2) + "\n")
        CONTROL.write_text(json.dumps(control, indent=2) + "\n")
    print("Intact supply ERC clean, source wells and LVS supplies agree. VDD pad open detected (1 -> 2 islands).")


if __name__ == "__main__":
    try:
        main()
    except (toolchain_pin.PinsError, toolchain_pin.ToolchainDrift) as exc:
        print(exc, file=sys.stderr)
        sys.exit(3)
    except (ValueError, OSError, RuntimeError) as exc:
        sys.exit(str(exc))
