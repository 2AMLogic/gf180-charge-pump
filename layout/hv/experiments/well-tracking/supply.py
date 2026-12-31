"""Check supply and well ties, including the new internal body rails, against the placed devices."""

import argparse
import json
from pathlib import Path
import sys

from klayout import db

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "erc"))
import run_erc as erc


def verify(work):
    stream, reference = work / "charge_pump_hv.gds", work / "foundry-reference.spice"
    record = json.loads((work / "record.json").read_text())
    if erc.digest(stream) != "sha256:" + record["gds_sha256"]:
        raise ValueError("ERC stream differs from the generated layout")
    pins, _ = erc.toolchain_pin.require_pinned()
    deck = erc.toolchain_pin.require_deck(pins)["content_hash"]

    layout = db.Layout()
    layout.read(str(stream))
    top = layout.top_cell()
    classes, islands = erc.source_wells(layout, top, reference=reference)
    nets = {net for group in classes.values() for net in group.values()}
    internal = sorted(n + "_wells" for n in nets - set(erc.SUPPLIES))

    template = json.loads(erc.SPEC.read_text())
    spec = {k: template[k] for k in ("stackup", "vias", "nets")}
    spec["ties"] = [template["ties"][0]]
    for layer, group in classes.items():
        for net in sorted(set(group.values()) & set(erc.SUPPLIES)):
            boxes = [erc.um_box(islands[layer][i], layout.dbu) for i in sorted(group) if group[i] == net]
            spec["ties"].append({
                "name": net + "_wells", "well_layer": "/".join(map(str, layer)),
                "net": net, "well_requires_boxes": boxes, **erc.WELL_TAP,
            })
    spec["ties_disclosure"] = {
        "kind": "unexpressible", "undeclared_classes": internal,
        "reason": "The five-port stream has no labels on its internal well rails.",
    }
    spec_path = work / "erc-spec.json"
    spec_path.write_text(json.dumps(spec, indent=2) + "\n")
    expected = erc.source_classes(spec, classes)
    intact = erc.run_erc(stream, deck, spec_path)
    erc.verify_intact(spec, intact, expected, layout.dbu, unlabelled=internal)
    opened = erc.supply_open_control(layout, top, intact, expected, deck, spec=spec_path, reference=reference)
    anchors = erc.well_tie_evidence(spec, intact, expected, islands, layout.dbu, deck,
                                    source_stream=stream, reference=reference, unlabelled=internal)
    for name, report in (("erc-report", intact), ("erc-vdd-open", opened), ("erc-anchors", anchors)):
        (work / (name + ".json")).write_text(json.dumps(report, indent=2) + "\n")
    print(f"ERC clean. Verified {sum(len(entry['wells']) for entry in expected.values())} source-assigned wells.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("work", type=Path)
    verify(p.parse_args().work.resolve())
