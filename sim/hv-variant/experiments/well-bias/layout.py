"""Generate the well-bias experiment from the simulated circuit and its fixed placement."""

import argparse
from collections import Counter
from dataclasses import replace
import json
import math
import os
from pathlib import Path
import sys

from klayout import db
import klayout_tools.gf180mcu_ldmos as ldmos

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT / "layout/hv"))
import generate as hv

g = hv.g
SOURCE = HERE / "charge_pump_hv.spice"


def physical_circuit(text):
    """Associate each modelled isolation diode with the actual Schottky's deep well."""
    rows = []
    schottkys = {}
    substrate = {}
    for line in text.splitlines():
        fields = line.split()
        if not fields or not fields[0].startswith("d"):
            rows.append(line)
            continue
        name, anode, cathode, model = fields[:4]
        parameters = dict(v.split("=") for v in fields[4:])
        area = g.evaluate(parameters["area"], {}) * 1e12
        perimeter = g.evaluate(parameters["pj"], {}) * 1e6
        if model == "sc_diode":
            unit_area, unit_perimeter = 49.6, 164.96
        elif model == "diode_dw2ps" and anode == "vss":
            unit_area, unit_perimeter = 183.312, 61.68
        else:
            raise g.DesignError(f"Unsupported diode {line}")
        count = round(area / unit_area)
        if (
            count < 1
            or not math.isclose(area, count * unit_area)
            or not math.isclose(perimeter, count * unit_perimeter)
        ):
            raise g.DesignError(f"Geometry does not match a four-anode unit in {line}")
        if model == "sc_diode":
            schottkys[name] = (cathode, count)
            rows.append(f"x{name} {anode} {cathode} vss sc_diode m={count}")
        else:
            substrate[name.removeprefix("dsub_")] = (cathode, count)
    if not schottkys or schottkys != substrate:
        raise g.DesignError(
            "Schottky cathodes and their modeled isolation wells differ"
        )
    return "\n".join(rows) + "\n"


class WellBuilder(hv.HVBuilder):
    def unit(self, device):
        if device.model != "sc_diode":
            return super().unit(device)
        key = ("sc_diode", 0.62, 20, 4, True)
        if key in self.units:
            return self.units[key]
        from draw_diode import draw_sc_diode

        cell = draw_sc_diode(self.layout, 20, 0.62, 4, True)
        cell.flatten(-1)
        cell.name = "SC_4X_W062_L20_GUARDED"
        cathode, anode = sorted(
            self._region(cell, g.METAL1).merged().each(), key=lambda p: p.bbox().bottom
        )
        (guard,) = [p for p in self._region(cell, g.COMP).merged().each() if p.holes()]
        self._put(cell, g.METAL1, guard)
        centres = guard.bbox().enlarged(-180)
        xs = g.spaced(centres.left, centres.right, g.to_dbu(g.CONTACT_MIN_PITCH))
        ys = g.spaced(centres.bottom, centres.top, g.to_dbu(g.CONTACT_MIN_PITCH))
        cuts = {(x, y) for x in xs for y in (centres.top, centres.bottom)}
        cuts = cuts | {(x, y) for y in ys[1:-1] for x in (centres.left, centres.right)}
        for x, y in cuts:
            self._put(cell, g.CONTACT, db.Box(x - 110, y - 110, x + 110, y + 110))
        points = {
            "A": (4100, anode.bbox().top + 800),
            "K": (2300, cathode.bbox().bottom - 800),
            "SUB": (centres.left, 2000),
        }
        for terminal, stripe in (("A", anode), ("K", cathode)):
            x, y = points[terminal]
            start = (
                stripe.bbox().top - 110
                if terminal == "A"
                else stripe.bbox().bottom + 110
            )
            if not stripe.inside(db.Point(x, start)):
                raise g.DesignError(f"Missing Metal1 landing for {terminal}")
            self._put(
                cell, g.METAL1, db.Box(x - 160, min(y, start), x + 160, max(y, start))
            )
        for x, y in points.values():
            self._put(cell, g.METAL1, db.Box(x - 275, y - 275, x + 275, y + 275))
        self.unit_pins[cell.name] = points
        self.units[key] = cell.name
        return cell.name

    def node_cell(self, node):
        if not node.path:
            devices = list(node.devices)
            # Two mirrored LDMOS PCells implement each group of four explicit clamp fingers.
            for prefix in ("xwc2u", "xwc3u"):
                bank = [d for d in devices if d.path.startswith(prefix)]
                if len(bank) != 4 or any(
                    replace(d, path=bank[0].path) != bank[0] for d in bank
                ):
                    raise g.DesignError(f"Unexpected clamp bank {prefix}")
                devices = [d for d in devices if d not in bank]
                devices.append(replace(bank[0], m=sum(d.m for d in bank)))
            node = replace(node, devices=devices)
        return super().node_cell(node)

    def pack_children(self, children, gap, top):
        if not top:
            return super().pack_children(children, gap, top)
        plan = {
            "rows": json.loads((HERE / "placement.json").read_text()),
            "rotate": [],
            "span": {},
        }
        return g.floorplan_rows(
            self.db, plan, children, self.cell_pins, self.rotated, gap
        )


def project_lvs(destination, devices, ports):
    """Use the anode measurements of the four unimplanted fingers in each unit."""
    rows = [
        "* Well-bias circuit, foundry model dimensions per unimplanted finger.",
        ".subckt charge_pump_hv " + " ".join(ports),
    ]
    for device in devices:
        if device.model == "sc_diode":
            anode, cathode, _ = device.nets
            for unit in range(device.m):
                for stripe in range(4):
                    rows.append(
                        f"D{device.path}_{unit}_{stripe} {anode} {cathode} sc_diode A=12.4P P=41.24U"
                    )
        else:
            card = hv.lvs.device_card(device)
            if g.MODELS[device.model][0] == "pnp":
                card = hv.lvs.bjt_card(card, label=lambda n: n)
            rows.append(card)
    (destination / "reference.spice").write_text(
        "\n".join([*rows, ".ends charge_pump_hv", ""])
    )
    request = json.loads((ROOT / "layout/hv/lvs.json").read_text())
    request["options"]["compare_parameters"]["sc_diode"] = ["A", "P"]
    (destination / "lvs.json").write_text(json.dumps(request, indent=2) + "\n")


def generate(destination, pdk):
    if (
        pdk / "SOURCES"
    ).read_text().strip() != "open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7":
        raise g.DesignError(f"Unexpected PDK revision at {pdk}")
    sys.path.insert(0, str(pdk / "libs.tech/klayout/tech/pymacros/klayout_api_cells"))
    g.MODELS["sc_diode"] = ("schottky", "draw_sc_diode")
    g.TERMINALS["schottky"] = ("A", "K", "SUB")
    physical = physical_circuit(SOURCE.read_text())
    root, devices, ports, omitted = g.flatten(
        physical, "charge_pump_hv", allow_ldmos=True
    )
    if len(omitted) != 5 or any(not card.startswith("c") for _, card in omitted):
        raise g.DesignError(f"Unimplemented circuit elements {omitted}")
    builder = WellBuilder(pdk, g.parse(physical)[1])
    builder.build(root, ports)
    for cell in builder.layout.each_cell():
        cell.shapes(builder.layer(g.PIN_LABEL_LAYER)).clear()
    if g.off_grid_vertices(builder.layout) or g.off_grid_placements(builder.layout):
        raise g.DesignError("Experimental layout has off-grid geometry")
    destination.mkdir(parents=True, exist_ok=True)
    stream = destination / "charge_pump_hv.gds"
    options = db.SaveLayoutOptions()
    options.gds2_write_timestamps = False
    options.gds2_libname = root.cell_name
    builder.layout.write(str(stream), options)
    base = [d for d in devices if d.model != "sc_diode"]
    lines = hv.foundry_reference(base, ports, root.cell_name).splitlines()
    # The foundry deck emits five cathode stripes per four-anode PCell. Compare topology
    # in that convention and independently measure the parameter discrepancy from GDS.
    stripe_reference = lines[:-1]
    for d in devices:
        if d.model == "sc_diode":
            a, k, _ = map(g.label_of, d.nets)
            for unit in range(d.m):
                for stripe in range(5):
                    stripe_reference.append(
                        f"D{d.cell_name}_{unit}_{stripe} {a} {k} sc_diode A=7.2p P=40.72u"
                    )
    (destination / "foundry-reference.spice").write_text(
        "\n".join(stripe_reference + lines[-1:]) + "\n"
    )
    project_lvs(destination, devices, ports)
    inventory = Counter()
    for device in devices:
        inventory[device.model] += device.m
    top = builder.layout.top_cell()
    leaves = hv.units(
        hv.Placement(top, db.Trans(), top.name), set(builder.units.values())
    )
    box = hv.envelope(leaf.box for leaf in leaves)
    record = {
        "source_sha256": g.file_sha256(SOURCE),
        "gds_sha256": g.file_sha256(stream),
        "ldmos_source_sha256": g.file_sha256(Path(ldmos.__file__)),
        "inventory": inventory,
        "cell": top.name,
        "unit_pcells": [
            {"cell": name, "instances": count}
            for name, count in sorted(builder.unit_instances.items())
        ],
        "omitted_wire_estimates": omitted,
        "outline_xywh_um": g.box_um(top.bbox()),
        "device_xywh_um": g.box_um(box),
        "functional_projection": hv.projection(builder.layout, top, box),
    }
    (destination / "record.json").write_text(json.dumps(record, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument(
        "--pdk-root",
        type=Path,
        default=Path(os.environ.get("PDK_ROOT", "~/.ciel")).expanduser(),
    )
    args = parser.parse_args()
    generate(args.destination, args.pdk_root / "gf180mcuD")
