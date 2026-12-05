"""Reproduce the HV pump's supply and well-tie ERC, its VDD pad open control and the well-tie evidence."""

import argparse
import json
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
HV = HERE.parent
ROOT = HV.parents[1]
sys.path.insert(0, str(ROOT / "layout"))
import toolchain_pin

STREAM = HV / "charge_pump_hv.gds"
REFERENCE = HV / "foundry-reference.spice"
RECORD = HV / "record.json"
VERIFICATION = HV / "verification.json"
SPEC = HERE / "supply-spec.json"
REPORT = HERE / "report.json"
CONTROL = HERE / "vdd-open.json"
WELL_TIES = HERE / "well-ties.json"
TOP_CELL = "CHARGE_PUMP_HV"
PORT_LABEL, PAD_VIA, METAL1_LABEL = (81, 10), (41, 0), (34, 10)
NWELL, DNWELL, NPLUS, CONTACT = (21, 0), (12, 0), (32, 0), (33, 0)
SUPPLIES = ("vdd", "vss", "vout")
UNLABELLED = ("vr_wells", "v1_wells", "v2_wells")
WELL_TAP = {"tap_layer": "22/0", "tap_requires": ["32/0", "33/0"], "connect_to": "metal1"}


def digest(path):
    return "sha256:" + sha256(Path(path).read_bytes()).hexdigest()


def write_stream(layout, path):
    from klayout import db

    options = db.SaveLayoutOptions()
    options.gds2_write_timestamps = False
    options.gds2_libname = TOP_CELL
    layout.write(str(path), options)


def run_erc(stream, deck_hash, spec=SPEC, klt=toolchain_pin.KLT):
    stream, spec = Path(stream).resolve(), Path(spec).resolve()

    def shown(path):
        # klt echoes the paths it is given into the report, so a file inside the repository is named as
        # the repository names it.
        return path.relative_to(ROOT) if path.is_relative_to(ROOT) else path

    proc = subprocess.run(
        [*klt, "erc", str(shown(stream)), str(shown(spec)), "--top", TOP_CELL, "--deck", toolchain_pin.DRC_DECK,
         "--findings-only", "--compact", "--format", "json"],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    # ERC findings exit 3. A clean --findings-only run leaves antenna unchecked (exit 4).
    if proc.returncode not in (3, 4):
        raise ValueError(f"klt erc exited {proc.returncode}: {proc.stderr or proc.stdout}")
    report = json.loads(proc.stdout)
    provenance = report["provenance"]
    if (
        provenance["deck"]["content_hash"],
        provenance["input"]["content_hash"],
        provenance["spec"]["content_hash"],
    ) != (deck_hash, digest(stream), digest(spec)):
        raise ValueError("ERC provenance differs from the pinned deck, input stream or supply spec")
    return report


def well_id(box):
    # klt identifies a merged well by its bounding box in integer DBU.
    return f"{box.left},{box.bottom},{box.right},{box.top}"


def well_box(identity):
    return [int(value) for value in identity.split(",")]


def missing_tie(net, name, identity):
    return ("erc.missing_tie", net, name, *well_box(identity))


def findings(report):
    return sorted(
        (f["rule"], f["net"], f["layer"], f["bbox"]["left"], f["bbox"]["bottom"], f["bbox"]["right"], f["bbox"]["top"])
        for f in report["erc_findings"]
    )


def island_counts(report):
    return {row["name"]: row["matched_islands"] for row in report["nets"]}


def source_wells(layout, top):
    """Every Nwell and DNwell island with the net it must be tied to.

    The net is the bulk terminal of the devices the foundry reference places in the island.
    Returns ``(classes, islands)``: ``classes[layer][island id] = net``, ``islands[layer][island id] = box``.
    """
    from klayout import db

    bulk = defaultdict(set)
    for line in REFERENCE.read_text().splitlines():
        fields = line.split()
        # "M<cell>_<n> d g s b model" and "Q<cell>_<n> c b e model" name the placed cell after the prefix.
        if fields and fields[0][0] in "MQ":
            bulk[fields[0][1:].rsplit("_", 1)[0]].add(fields[4 if fields[0][0] == "M" else 2])
    layers = {pair: layout.find_layer(*pair) for pair in (NWELL, DNWELL)}
    if any(index is None for index in layers.values()):
        raise ValueError("the stream draws no Nwell 21/0 or DNwell 12/0")
    placed = [(inst.inst_cell(), inst.trans() * inst.inst_trans()) for inst in top.begin_instances_rec().each()]
    classes = {pair: {} for pair in layers}
    islands = {pair: {} for pair in layers}
    for pair, index in layers.items():
        drawn = []
        for cell, trans in placed:
            if cell.name in bulk:
                region = db.Region(cell.begin_shapes_rec(index)).transformed(trans).merged()
                if not region.is_empty():
                    drawn.append((cell.name, region))
        for polygon in db.Region(top.begin_shapes_rec(index)).merged().each():
            identity = well_id(polygon.bbox())
            nets = {
                net
                for name, region in drawn
                if not region.interacting(db.Region(polygon)).is_empty()
                for net in bulk[name]
            }
            if len(nets) != 1:
                raise ValueError(
                    f"{pair[0]}/{pair[1]} island {identity} holds devices whose bulk terminals are {sorted(nets)}"
                )
            classes[pair][identity], islands[pair][identity] = nets.pop(), polygon.bbox()
    return classes, islands


def class_nets(spec):
    """Every well class the spec names and the net its wells are biased at."""
    nets = {tie["name"]: tie["net"] for tie in spec["ties"] if tie["well_layer"]}
    for name in (spec.get("ties_disclosure") or {}).get("undeclared_classes", []):
        nets[name] = name.removesuffix("_wells")
    return nets


def source_classes(spec, classes):
    """``{class: {net, layer, wells}}`` for every class the spec names, each well placed by its bulk terminal."""
    nets = class_nets(spec)
    owners = defaultdict(list)
    for name, net in nets.items():
        owners[net].append(name)
    out = {name: {"net": net, "layer": None, "wells": []} for name, net in nets.items()}
    for pair, islands in classes.items():
        layer = f"{pair[0]}/{pair[1]}"
        for identity, net in islands.items():
            if len(owners[net]) != 1:
                raise ValueError(f"well {layer} {identity} is biased at {net}, which {len(owners[net])} classes name")
            entry = out[owners[net][0]]
            if entry["layer"] not in (None, layer):
                raise ValueError(f"{owners[net][0]} holds islands on {entry['layer']} and {layer}")
            entry["layer"] = layer
            entry["wells"].append(identity)
    for name, entry in out.items():
        if not entry["wells"]:
            raise ValueError(f"{name} names no well in the stream")
        entry["wells"].sort()
    return out


def tied_wells(report):
    """``{tie name: [island ids]}`` for the wells klt tied to a named supply, and those it graded without one."""
    tied, unnamed = defaultdict(list), []
    for body in report["provenance"]["substrate_bodies"]:
        if body["kind"] == "well":
            if len(body["ties"]) > 1:
                raise ValueError(f"well {body['id']} is tied to {body['ties']}")
            (tied[body["ties"][0]] if body["ties"] else unnamed).append(body["id"])
    return {name: sorted(ids) for name, ids in tied.items()}, sorted(unnamed)


def box_from_um(values, dbu):
    from klayout import db

    left, bottom, right, top = (round(value / dbu) for value in values)
    return db.Box(left, bottom, right, top)


def um_box(box, dbu):
    return [box.left * dbu, box.bottom * dbu, box.right * dbu, box.top * dbu]


def verify_intact(spec, report, expected, dbu):
    """The report of record: supplies, coverage, and every well island tied or disclosed by name."""
    if {net["name"] for net in spec["nets"]} != set(SUPPLIES) or island_counts(report) != dict.fromkeys(SUPPLIES, 1):
        raise ValueError(f"expected one labelled island per supply, observed {island_counts(report)}")
    coverage = report["erc_coverage"]
    if (
        report["erc_status"] != "clean"
        or report["erc_findings"]
        or coverage["skipped"]
        or coverage["unknown"]
        or coverage["layers_in_stream_without_declaration"]
    ):
        raise ValueError(f"intact ERC {report['erc_status']}: {report['erc_findings']}, coverage {coverage}")
    declared = [tie["name"] for tie in spec["ties"]]
    unchecked = {f"erc.missing_tie:{json.dumps([name])}" for name in declared} - set(coverage["checked"])
    if unchecked:
        raise ValueError(f"missing ERC tie coverage for {sorted(unchecked)}")
    disclosed = sorted((spec.get("ties_disclosure") or {}).get("undeclared_classes", []))
    if disclosed != sorted(UNLABELLED) or coverage["inapplicable"] != [
        {"id": f"erc.missing_tie:{json.dumps([name])}", "reason": "ties_disclosed_unexpressible"}
        for name in disclosed
    ]:
        raise ValueError(f"disclosed classes {disclosed} are not recorded as inapplicable: {coverage['inapplicable']}")
    tied, unnamed = tied_wells(report)
    if unnamed:
        raise ValueError(f"wells graded against no named supply: {unnamed}")
    if sorted(tied) != sorted(tie["name"] for tie in spec["ties"] if tie["well_layer"]):
        raise ValueError(f"ERC tied wells to {sorted(tied)}")
    substrate = [
        (body["id"], body["ties"]) for body in report["provenance"]["substrate_bodies"] if body["kind"] == "substrate"
    ]
    for tie in spec["ties"]:
        if not tie["well_layer"]:
            if tie["net"] != "vss" or substrate != [("vsubs", [tie["name"]])]:
                raise ValueError("the substrate is not covered by exactly one ERC body tied to vss")
            continue
        entry = expected[tie["name"]]
        selected = sorted(well_id(box_from_um(values, dbu)) for values in tie.get("well_requires_boxes", []))
        if tied[tie["name"]] != entry["wells"]:
            raise ValueError(
                f"{tie['name']}: {len(tied[tie['name']])} wells tied, "
                f"the source bulk terminals place {len(entry['wells'])}"
            )
        if tie["well_layer"] != entry["layer"]:
            raise ValueError(
                f"{tie['name']} is declared on {tie['well_layer']}, its wells are drawn on {entry['layer']}"
            )
        if selected and selected != entry["wells"]:
            raise ValueError(f"{tie['name']}: well_requires_boxes no longer names the wells the source assigns to it")


def bind_stream(report):
    """The ERC stream is the stream record.json binds and both LVS runs matched."""
    record, verification = json.loads(RECORD.read_text()), json.loads(VERIFICATION.read_text())
    stream = report["provenance"]["input"]["content_hash"]
    if (
        record["cell"] != TOP_CELL
        or not set(SUPPLIES) < set(record["ports"])
        or f"sha256:{record['gds_sha256']}" != stream
        or f"sha256:{verification['gds_sha256']}" != stream
        or verification["native_lvs"]["status"] != "match"
        or verification["klt_lvs"]["status"] != "match"
    ):
        raise ValueError("ERC stream is not the stream record.json and the matched LVS runs bind")


def tap_contacts(layout, top, island):
    """The contact cuts that tap ``island``: those inside it which land on N+."""
    from klayout import db

    nplus = db.Region(top.begin_shapes_rec(layout.find_layer(*NPLUS))).merged()
    return sorted(
        (
            polygon.bbox()
            for polygon in db.Region(top.begin_shapes_rec(layout.find_layer(*CONTACT))).merged().each()
            if polygon.bbox().inside(island) and not (nplus & db.Region(polygon.bbox())).is_empty()
        ),
        key=lambda box: (box.left, box.bottom),
    )


def open_taps(layout, top, layer, island):
    """Delete every tap contact inside ``island`` and return how many were removed."""
    from klayout import db

    placed = [(inst.inst_cell(), inst.trans() * inst.inst_trans()) for inst in top.begin_instances_rec().each()]
    once = Counter(cell.cell_index() for cell, _ in placed)
    owners = []
    for cell, trans in placed:
        if once[cell.cell_index()] != 1:
            continue
        drawn = db.Region(cell.begin_shapes_rec(layer)).transformed(trans).merged()
        if not drawn.covering(db.Region(island)).is_empty():
            owners.append((cell.hierarchy_levels(), cell.name, cell, trans))
    if not owners:
        raise ValueError(f"no once-placed cell draws the well {island}")
    # The owner nearest the leaves is flattened so its device cells can be edited alone. The cells it
    # absorbed stay in the layout: klt reads only the top cell, and KLayout's prune calls delete the
    # instances of the cells they prune, not only cells no longer reachable.
    cell, trans = min(owners)[2:]
    children = top.child_cells()
    cell.flatten(-1)
    nplus = db.Region(cell.begin_shapes_rec(layout.find_layer(*NPLUS))).merged()
    cuts = [
        shape
        for shape in cell.shapes(layout.find_layer(*CONTACT)).each()
        if shape.bbox().transformed(trans).inside(island) and not (nplus & db.Region(shape.bbox())).is_empty()
    ]
    if not cuts:
        raise ValueError(f"the well {island} has no tap contact")
    for shape in cuts:
        shape.delete()
    if top.child_cells() != children:
        raise ValueError("opening one well's taps changed the top cell's children")
    return len(cuts)


def supply_open_control(layout, top, intact, expected, deck_hash, klt=toolchain_pin.KLT):
    """Take the VDD pad off its via: the pad keeps the label and the vdd well taps lose it."""
    (label,) = [
        shape
        for shape in top.shapes(layout.layer(*PORT_LABEL)).each()
        if shape.is_text() and shape.text.string == "vdd"
    ]
    point = label.text.trans.disp
    (via,) = [
        shape
        for shape in top.shapes(layout.layer(*PAD_VIA)).each()
        if shape.is_box() and shape.box.contains(point)
    ]
    box = via.box
    via.delete()
    with tempfile.TemporaryDirectory() as scratch:
        stream = Path(scratch) / "vdd-open.gds"
        write_stream(layout, stream)
        damaged = run_erc(stream, deck_hash, klt=klt)
    intact_tied, _ = tied_wells(intact)
    open_tied, _ = tied_wells(damaged)
    predicted = sorted(missing_tie("vdd", "vdd_wells", identity) for identity in expected["vdd_wells"]["wells"])
    if (
        damaged["erc_status"] != "violations"
        or findings(damaged) != predicted
        or island_counts(damaged) != island_counts(intact)
        or open_tied != {name: ids for name, ids in intact_tied.items() if name != "vdd_wells"}
    ):
        raise ValueError("physical VDD pad open did not produce the predicted missing vdd well ties")
    return {
        "top": TOP_CELL,
        "removed": {
            "net": "vdd",
            "layer": f"{PAD_VIA[0]}/{PAD_VIA[1]}",
            "bbox_dbu": [box.left, box.bottom, box.right, box.top],
        },
        "reference_sha256": digest(REFERENCE),
        "spec_sha256": intact["provenance"]["spec"]["content_hash"],
        "deck_hash": deck_hash,
        "_comment": (
            "The stream labels each supply once, on its pad. erc.unconnected_net counts labelled islands, "
            "so the orphaned pad keeps the count at one. The vdd well taps leave the labelled island and "
            "raise erc.missing_tie."
        ),
        "intact": {
            "stream_sha256": intact["provenance"]["input"]["content_hash"],
            "erc_status": intact["erc_status"],
            "islands": island_counts(intact),
            "tied_wells": {name: len(ids) for name, ids in intact_tied.items()},
        },
        "open": {
            "stream_sha256": damaged["provenance"]["input"]["content_hash"],
            "erc_status": damaged["erc_status"],
            "islands": island_counts(damaged),
            "tied_wells": {name: len(ids) for name, ids in open_tied.items()},
            "findings": damaged["erc_findings"],
        },
    }


def anchored_spec(spec, expected, islands, dbu):
    """The committed spec plus one declared tie per unlabelled class, selected by its source-assigned islands."""
    ties, supplies = [], []
    for name in UNLABELLED:
        entry = expected[name]
        pair = tuple(int(value) for value in entry["layer"].split("/"))
        ties.append({
            "name": name,
            "well_layer": entry["layer"],
            "well_requires_boxes": [um_box(islands[pair][identity], dbu) for identity in entry["wells"]],
            **WELL_TAP,
            "net": entry["net"],
        })
        supplies.append({"name": entry["net"], "kind": "supply", "islands": 1})
    stackup = [
        dict(entry, label_layer=f"{METAL1_LABEL[0]}/{METAL1_LABEL[1]}") if entry["name"] == "metal1" else dict(entry)
        for entry in spec["stackup"]
    ]
    return {"stackup": stackup, "vias": spec["vias"], "nets": spec["nets"] + supplies, "ties": spec["ties"] + ties}


def well_tie_evidence(spec, intact, expected, islands, dbu, deck_hash, klt=toolchain_pin.KLT):
    """Grade the unlabelled classes on copies that name one well tap of each class.

    A clean ``anchored`` run means every other well of the class is strapped to the same conductor as that
    anchor. The two controls show the run is not vacuous: an opened tap and a foreign anchor are reported.
    """
    from klayout import db

    layer_of = {name: tuple(int(value) for value in expected[name]["layer"].split("/")) for name in UNLABELLED}
    # The open-tap control opens the second well, so the first one, the anchor, must not be the only well.
    if any(len(expected[name]["wells"]) < 2 for name in UNLABELLED):
        raise ValueError(
            f"an unlabelled class has fewer than two wells: {[expected[name]['wells'] for name in UNLABELLED]}"
        )
    layout = db.Layout()
    layout.read(str(STREAM))
    top = layout.cell(TOP_CELL)
    anchors = {}
    for name in UNLABELLED:
        contacts = tap_contacts(layout, top, islands[layer_of[name]][expected[name]["wells"][0]])
        center = contacts[len(contacts) // 2].center()
        anchors[expected[name]["net"]] = (center.x, center.y)
    own = {name: name for name in UNLABELLED}
    # Each label moves onto the next class's anchor, so every class is graded against a foreign conductor.
    rotated = {name: UNLABELLED[(index + 1) % len(UNLABELLED)] for index, name in enumerate(UNLABELLED)}
    second = [(name, expected[name]["wells"][1]) for name in UNLABELLED]
    intact_tied, _ = tied_wells(intact)
    nets = [net["name"] for net in spec["nets"]] + list(anchors)
    with tempfile.TemporaryDirectory() as scratch:
        scratch = Path(scratch)
        spec_path = scratch / "anchored-spec.json"
        spec_path.write_text(json.dumps(anchored_spec(spec, expected, islands, dbu), indent=1))
        results = {}
        for variant, labels, cut in (
            ("anchored", own, []),
            ("anchored_tap_open", own, second),
            ("anchored_wrong_anchor", rotated, []),
        ):
            copy = db.Layout()
            copy.read(str(STREAM))
            head = copy.cell(TOP_CELL)
            positions = {}
            for name, source in labels.items():
                net = expected[name]["net"]
                x, y = anchors[expected[source]["net"]]
                head.shapes(copy.layer(*METAL1_LABEL)).insert(db.Text(net, x, y))
                positions[net] = [x, y]
            removed = []
            for name, identity in cut:
                pair = layer_of[name]
                removed.append({
                    "class": name,
                    "well_dbu": well_box(identity),
                    "contacts": open_taps(copy, head, copy.find_layer(*pair), islands[pair][identity]),
                })
            stream = scratch / f"{variant}.gds"
            write_stream(copy, stream)
            report = run_erc(stream, deck_hash, spec=spec_path, klt=klt)
            tied, unnamed = tied_wells(report)
            if {name: ids for name, ids in tied.items() if name not in UNLABELLED} != intact_tied:
                raise ValueError(f"{variant}: the declared classes changed")
            if variant == "anchored_wrong_anchor":
                struck = {name: set(expected[name]["wells"]) for name in UNLABELLED}
                # A tapped well that reaches a foreign conductor is listed with no named tie.
                loose = sorted(identity for ids in struck.values() for identity in ids)
            else:
                # A well with no tap left is reported as a finding and leaves the body list.
                struck = {name: {identity for cut_name, identity in cut if cut_name == name} for name in UNLABELLED}
                loose = []
            predicted = sorted(
                missing_tie(expected[name]["net"], name, identity) for name, ids in struck.items() for identity in ids
            )
            survivors = {
                name: [identity for identity in expected[name]["wells"] if identity not in ids]
                for name, ids in struck.items()
            }
            if (
                report["erc_status"] != ("violations" if any(struck.values()) else "clean")
                or findings(report) != predicted
                or {name: tied.get(name, []) for name in UNLABELLED} != survivors
                or unnamed != loose
                or island_counts(report) != dict.fromkeys(nets, 1)
            ):
                raise ValueError(
                    f"{variant}: {report['erc_status']}, {report['erc_findings']}, tied {dict(tied)}, unnamed {unnamed}"
                )
            results[variant] = {
                "labels": positions,
                "stream_sha256": report["provenance"]["input"]["content_hash"],
                "spec_sha256": report["provenance"]["spec"]["content_hash"],
                "erc_status": report["erc_status"],
                "tied_wells": {name: len(ids) for name, ids in sorted(tied.items())},
                "findings": report["erc_findings"],
            }
            if removed:
                results[variant]["removed"] = removed
    return {
        "top": TOP_CELL,
        "reference_sha256": digest(REFERENCE),
        "spec_sha256": intact["provenance"]["spec"]["content_hash"],
        "deck_hash": deck_hash,
        "_comment": (
            "report.json cannot grade vr, v1 and v2: the stream labels no internal net. Each run below adds "
            "one Metal1 text per class on a tap contact of that class's first well and declares the class at "
            "that net. A clean anchored run means every other well of the class is strapped to the same "
            "conductor as its anchor. It does not name the conductor; each net comes from the foundry "
            "reference's bulk terminals. anchored_tap_open deletes the tap contacts of each class's second "
            "well. anchored_wrong_anchor moves every label onto the next class's anchor."
        ),
        "intact": {
            "stream_sha256": intact["provenance"]["input"]["content_hash"],
            "erc_status": intact["erc_status"],
            "findings": len(intact["erc_findings"]),
            "classes": {name: expected[name] for name in sorted(expected)},
        },
        **results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="rerun every stream and compare with the committed evidence"
    )
    args = parser.parse_args()
    pins, _ = toolchain_pin.require_pinned()
    deck_hash = toolchain_pin.require_deck(pins)["content_hash"]
    from klayout import db

    layout = db.Layout()
    layout.read(str(STREAM))
    if [cell.name for cell in layout.top_cells()] != [TOP_CELL]:
        raise ValueError(f"expected {TOP_CELL} as the only top cell")
    top = layout.cell(TOP_CELL)
    spec = json.loads(SPEC.read_text())
    intact = run_erc(STREAM, deck_hash)
    classes, islands = source_wells(layout, top)
    expected = source_classes(spec, classes)
    verify_intact(spec, intact, expected, layout.dbu)
    bind_stream(intact)
    control = supply_open_control(layout, top, intact, expected, deck_hash)
    well_ties = well_tie_evidence(spec, intact, expected, islands, layout.dbu, deck_hash)
    fresh = ((REPORT, intact), (CONTROL, control), (WELL_TIES, well_ties))
    if args.check:
        for path, data in fresh:
            if json.loads(path.read_text()) != data:
                raise ValueError(f"{path.name} differs from a fresh measurement")
    else:
        for path, data in fresh:
            path.write_text(json.dumps(data, indent=2) + "\n")
    declared = {name: len(entry["wells"]) for name, entry in expected.items() if name not in UNLABELLED}
    unlabelled = sum(len(expected[name]["wells"]) for name in UNLABELLED)
    print(
        "HV supply ERC clean: vdd, vss and vout resolve to one labelled island each; "
        + ", ".join(f"{count} {name}" for name, count in declared.items())
        + f" tied to their nets, 0 findings. VDD pad open raises {len(control['open']['findings'])} missing ties. "
        + f"Under anchor labels the {unlabelled} "
        + ", ".join(name.removesuffix("_wells") for name in UNLABELLED)
        + " wells share one conductor per class."
    )


if __name__ == "__main__":
    try:
        main()
    except (toolchain_pin.PinsError, toolchain_pin.ToolchainDrift) as exc:
        print(exc, file=sys.stderr)
        sys.exit(3)
    except (ValueError, OSError, RuntimeError) as exc:
        sys.exit(str(exc))
