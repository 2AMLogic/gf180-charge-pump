"""Build the Run 3 charge pump from the HV SPICE and the patched GF180D LDMOS PCells.

``vout``, the only port above 3.3 V, leaves the macro alone on the west edge, ``VOUT_CLEAR`` from
the core and ``VOUT_SOUTH`` from the south edge. ``vdd``, ``vss``, ``en`` and ``pgood`` keep the
base builder's row on the north edge.
"""

import argparse
import json
import math
import os
import sys
import tempfile
from collections import Counter
from dataclasses import replace
from pathlib import Path

from klayout import db
from klayout_tools.gf180mcu_ldmos import draw_nfet_10v0_asym, draw_pfet_10v0_asym

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import generate_layout as g
from lvs import run_lvs as lvs
from packing.search import Placement, envelope, projection, units

NETLIST = HERE.parents[1] / "design" / "charge_pump_hv.spice"
VOUT_CLEAR, VOUT_SOUTH = 5.0, 20.0
#: HV9: the outline must fit the 1052 um wide standalone core. The top rows are capped so that the routing
#: spines and the west-edge ``vout`` port added around them stay inside it.
MAX_ROW_WIDTH = 950.0


class HVBuilder(g.Builder):
    def __init__(self, pdk, ports):
        super().__init__(pdk, ports, floorplan={})
        self.pdk_root = str(pdk.parent)

    def pack_children(self, children, gap, top):
        """The base packing, with the top cell's candidate row widths capped at ``MAX_ROW_WIDTH``.

        The same choice as ``g.pack`` with ``square``: shortest long side, then smallest area.
        """
        if not top:
            return super().pack_children(children, gap, top)
        items = []
        for name, child in sorted(children.items()):
            box = child.bbox()
            turn = name in self.rotated
            size = (box.height(), box.width()) if turn else (box.width(), box.height())
            items.append((name, child, box, size, turn))
        items.sort(key=lambda item: (-item[3][1], -item[3][0], item[0]))
        widths = sorted({sum(item[3][0] for item in items[:k]) + (k - 1) * gap[0] for k in range(1, len(items) + 1)})
        widest = max(item[3][0] for item in items)
        limit = max(g.to_dbu(MAX_ROW_WIDTH), widest)
        best = None
        for width in [w for w in widths if w <= limit] or [widest]:
            rows = g.shelves(self.db, items, self.cell_pins, gap, width)
            key = (max(width, rows[-1].top), width * rows[-1].top)
            if best is None or key < best[0]:
                best = (key, rows)
        return best[1]

    def _widen_sab(self, cell):
        # A folded resistor carries one serpentine salicide block that already meets SB.13; the base
        # method accepts rectangles only.
        region = self._region(cell, (49, 0))
        if region.count() == 1 and region.area() >= 2_000_000:
            return
        super()._widen_sab(cell)

    def pin_pads(self, top, pins):
        """The 3.3 V ports in one row on the north edge, then ``vout`` alone on the west edge."""
        super().pin_pads(top, tuple(name for name in pins if name != "vout"))
        self.vout_pad(top)

    def vout_pad(self, top):
        """A Metal5 port flush with the west edge, on the ``vout`` spine extended down to its own height."""
        db = self.db
        (pin,) = [pin for pin in self.top_pins if pin.name == "vout"]
        size, wire = g.to_dbu(g.PAD[0]), g.to_dbu(g.WIRE)
        half, pad = wire // 2, 300
        core = db.Box()
        for inst in top.each_inst():
            core += inst.bbox()
        right = core.left - g.to_dbu(VOUT_CLEAR)
        bottom = core.bottom + g.to_dbu(VOUT_SOUTH)
        box = db.Box(right - size, bottom, right, bottom + size)
        sx = pin.x - half
        (spine,) = [
            shape.box
            for shape in top.shapes(self.layer(g.METAL2)).each()
            if shape.is_box() and (shape.box.left, shape.box.right) == (sx, sx + wire)
        ]
        cx, cy = box.center().x, box.center().y
        # The router leaves a Via2 at the north end of every port spine. Where ``vout`` has no trunk in
        # the top row, nothing covers that via with Metal3 (V2.4a).
        cap = db.Box(sx, pin.y - half, sx + wire, pin.y + half)
        if (db.Region(top.begin_shapes_rec(self.layer(g.METAL3))) & db.Region(cap)).is_empty():
            self._put(top, g.METAL3, cap)
        self._put(top, g.METAL2, db.Box(sx, cy - half, sx + wire, spine.bottom + half))
        self._via(top, g.VIA2, pin.x, cy)
        self._put(
            top,
            g.METAL3,
            db.Box(min(pin.x, cx) - half, cy - half, max(pin.x, cx) + half, cy + half),
        )
        self._via(top, g.VIA3, cx, cy)
        self._put(top, g.METAL4, db.Box(cx - pad, cy - pad, cx + pad, cy + pad))
        self._via(top, g.VIA4, cx, cy)
        self._put(top, g.PAD_LAYER, box)
        top.shapes(self.layer(g.LABEL_LAYER)).insert(db.Text("vout", cx, cy))
        self.pin_boxes.append(("vout", box))

    def unit(self, device):
        if g.MODELS[device.model][0] != "ldmos":
            return super().unit(device)
        key = (device.model, device.width, device.length)
        if key in self.units:
            return self.units[key]
        where = {"root": self.pdk_root, "variant": "gf180mcuD"}
        args = (self.layout, device.length, device.width)
        if device.model.startswith("n"):
            cell = draw_nfet_10v0_asym(*args, **where)
        else:
            cell = draw_pfet_10v0_asym(*args, dgr_en=True, **where)
        cell.flatten(-1)
        cell.name = f"{device.model.upper()}_PAIR_W{g.fmt(device.width)}_L{g.fmt(device.length)}"
        self.unit_pins[cell.name] = self.land_ldmos(cell)
        self.units[key] = cell.name
        return cell.name

    def land_ldmos(self, cell):
        # Each PCell contains mirrored transistors with a shared drain. Collect both
        # sources and both gates. The inner contacted ring is their common body.
        metal = list(self._region(cell, g.METAL1).each())
        rings = sorted(
            (p.bbox() for p in metal if p.holes()), key=lambda box: box.width()
        )
        solids = [p.bbox() for p in metal if not p.holes()]
        source, drain, mirror = sorted(
            (b for b in solids if b.height() > b.width()), key=lambda b: b.left
        )
        left_gate, right_gate = sorted(
            (b for b in solids if b.width() > b.height()), key=lambda b: b.left
        )
        y = left_gate.center().y
        self._put(
            cell,
            g.METAL1,
            db.Box(left_gate.center().x, y - 190, right_gate.center().x, y + 190),
        )
        for pin in (source, mirror):
            x = pin.center().x
            for metal_layer in (g.METAL1, g.METAL2, g.METAL3):
                self._put(cell, metal_layer, db.Box(x - 275, -275, x + 275, 275))
            for via in (g.VIA1, g.VIA2):
                self._via(cell, via, x, 0)
        self._put(
            cell, g.METAL3, db.Box(source.center().x, -200, mirror.center().x, 200)
        )
        inner = rings[0]
        bx = inner.right + 470
        self._put(cell, g.METAL1, db.Box(inner.right - 300, 700, bx + 300, 1300))
        return {
            "D": (drain.center().x, 0),
            "G": (left_gate.center().x, y),
            "S": (source.center().x, 0),
            "B": (bx, 1000),
        }

    def node_cell(self, node):
        if node.model in ("p10", "n10"):
            # The netlist lists individual fingers. Each array is drawn with
            # mirrored PCell pairs sharing the drain and a contacted well.
            first, *rest = node.devices
            if node.subs or any(replace(d, path=first.path, m=first.m) != first for d in rest):
                raise g.DesignError(f"{node.path}: 10 V array members differ in size, model or nets")
            bank = replace(first, m=sum(d.m for d in node.devices))
            node = replace(node, devices=[bank])
        return super().node_cell(node)

    def device_cell(self, device):
        if g.MODELS[device.model][0] == "ldmos":
            if device.m % 2:
                raise g.DesignError(
                    f"{device.path}: asymmetric PCell needs an even finger count, got {device.m}"
                )
            device = replace(device, m=device.m // 2)
        return super().device_cell(device)

    def _land_mos(self, cell, model):
        pins = super()._land_mos(cell, model)
        if model.endswith("06v0"):
            # Enclose the added gate contact in the actual medium-voltage process region (DV.8).
            dualgate = (55, 0)
            body = self._region(cell, dualgate).bbox()
            poly = self._region(cell, g.POLY2).bbox()
            self._put(
                cell,
                dualgate,
                db.Box(
                    body.left, body.bottom, body.right, max(body.top, poly.top + 400)
                ),
            )
        return pins

    def _land_res(self, cell, model):
        marker = self._region(cell, (110, 5)).bbox()
        if marker.width() > g.to_dbu(120):
            self.fold_resistor(cell, marker)
        sab = self._region(cell, (49, 0)).bbox()
        if sab.area() < 2_000_000:
            # Widen the silicide block across the resistor without moving either contact head.
            half = g.on_grid(math.ceil(1_000_000 / sab.width()) + g.GRID)
            self._put(
                cell,
                (49, 0),
                db.Box(
                    sab.left, sab.center().y - half, sab.right, sab.center().y + half
                ),
            )
        return super()._land_res(cell, model)

    def fold_resistor(self, cell, marker):
        """Preserve the native resistor heads and the length, width and end enclosures of every body layer."""
        length = marker.width()
        pitch = g.to_dbu(4)
        lanes = 2 * math.ceil((length / g.to_dbu(65) - 1) / 2) + 1
        horizontal = length - (lanes - 1) * pitch
        run = horizontal // (lanes * g.GRID) * g.GRID
        points = [db.Point(marker.left, marker.center().y)]
        for lane in range(lanes):
            x = marker.left + (run if lane % 2 == 0 else 0)
            if lane == lanes - 1:
                x += horizontal - lanes * run
            y = marker.center().y + lane * pitch
            points.append(db.Point(x, y))
            if lane < lanes - 1:
                points.append(db.Point(x, y + pitch))
        shift = db.Trans(points[-1].x - marker.right, points[-1].y - marker.center().y)
        for layer in self.layout.layer_indices():
            shapes = cell.shapes(layer)
            pieces = list(db.Region(shapes).merged().each())
            shapes.clear()
            for polygon in pieces:
                box = polygon.bbox()
                if box.left <= marker.left and box.right >= marker.right:
                    if (
                        polygon.area() != box.area()
                        or box.center().y != marker.center().y
                    ):
                        raise g.DesignError(
                            f"unexpected resistor geometry on {self.layout.get_info(layer)}"
                        )
                    shapes.insert(
                        db.Path(
                            points,
                            box.height(),
                            marker.left - box.left,
                            box.right - marker.right,
                        ).polygon()
                    )
                elif box.left >= marker.right:
                    shapes.insert(
                        shift * box
                        if polygon.area() == box.area()
                        else polygon.transformed(shift)
                    )
                elif box.right <= marker.left:
                    shapes.insert(box if polygon.area() == box.area() else polygon)
                else:
                    raise g.DesignError(
                        f"unclassified resistor head on {self.layout.get_info(layer)}"
                    )


def foundry_reference(devices, ports, top):
    """Render the same flattened instance list in the foundry runset's SPICE reader dialect."""
    rows = [
        "* GF180D native LVS reference from design/charge_pump_hv.spice",
        f".subckt {top} {' '.join(ports)}",
    ]
    for device in devices:
        nets = " ".join(g.label_of(net) for net in device.nets)
        kind = g.MODELS[device.model][0]
        size = f"L={device.length:g}u W={device.width:g}u"
        for index in range(device.m):
            name = f"{device.cell_name}_{index}"
            if kind in ("mos", "ldmos"):
                card = f"M{name} {nets} {device.model} {size}"
            elif kind == "res":
                resistance = device.length / device.width * 1000
                card = f"R{name} {nets} {device.model} {size} R={resistance:g}"
            elif kind == "mim":
                capacitance = device.width * device.length * 2e-15
                card = f"C{name} {nets} cap_mim_2f0fF {size} C={capacitance:.10g}"
            elif kind == "pnp":
                card = f"Q{name} {nets} {device.model}"
            else:
                raise g.DesignError(f"no foundry reference card for {device.model}")
            rows.append(card)
    return "\n".join([*rows, f".ends {top}", ""])


def generate(destination, pdk, *, builder_type=HVBuilder, netlist=None):
    from klayout_tools import gf180mcu_ldmos

    pdk_revision = (pdk / "SOURCES").read_text().strip()
    if pdk_revision != "open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7":
        raise g.DesignError(f"unexpected layout PDK revision: {pdk_revision}")
    netlist = NETLIST if netlist is None else netlist
    text = netlist.read_text()
    root, devices, ports, omitted = g.flatten(text, "charge_pump_hv", allow_ldmos=True)
    builder = builder_type(pdk, g.parse(text)[1])
    builder.build(root, ports)
    if g.off_grid_vertices(builder.layout) or g.off_grid_placements(builder.layout):
        raise g.DesignError("HV layout has off-grid geometry")
    # The native deck promotes every named net to an interface pin. Keep the
    # five real Metal5 labels and use physical connectivity for internal nets.
    for cell in builder.layout.each_cell():
        cell.shapes(builder.layer(g.PIN_LABEL_LAYER)).clear()
    destination.mkdir(parents=True, exist_ok=True)
    stream = destination / "charge_pump_hv.gds"
    options = db.SaveLayoutOptions()
    options.gds2_write_timestamps = False
    options.gds2_libname = root.cell_name
    builder.layout.write(str(stream), options)
    reference = destination / "reference.spice"
    cards = []
    inventory = Counter()
    for device in devices:
        card = lvs.device_card(device)
        if g.MODELS[device.model][0] == "pnp":
            card = lvs.bjt_card(card, label=lambda n: n)
        cards.append(card)
        inventory[device.model] += device.m
    reference.write_text(
        "\n".join(
            [
                "* Flattened design/charge_pump_hv.spice",
                f".subckt {root.model} {' '.join(ports)}",
                *cards,
                f".ends {root.model}",
                "",
            ]
        )
    )
    (destination / "foundry-reference.spice").write_text(
        foundry_reference(devices, ports, root.cell_name)
    )
    request = lvs._lvs_request(root.cell_name, root.model, stream.name, reference.name)
    request["reference"]["device_map"]["ppolyf_u_1k_6p0"]["class"] = "ppolyf_u_1k_6p0"
    request["options"]["compare_parameters"] = {
        "ppolyf_u_1k": ["L", "W"],
        "ppolyf_u_1k_6p0": ["L", "W"],
        "cap_mim_2f0_m4m5_noshield": ["A", "P"],
    }
    (destination / "lvs.json").write_text(json.dumps(request, indent=2) + "\n")
    stream_readback = db.Layout()
    stream_readback.read(str(stream))
    top = stream_readback.top_cell()
    if top.name != root.cell_name:
        raise g.DesignError(f"unexpected top cell {top.name}")
    leaves = units(Placement(top, db.Trans(), top.name), set(builder.units.values()))
    device_bounds = envelope(leaf.box for leaf in leaves)
    record = {
        "layout_pdk": pdk_revision,
        "cell": top.name,
        "ports": list(ports),
        "netlist_sha256": g.file_sha256(netlist),
        "gds_sha256": g.file_sha256(stream),
        "unit_pcells": [
            {"cell": name, "instances": count}
            for name, count in sorted(builder.unit_instances.items())
        ],
        "reference_sha256": g.file_sha256(reference),
        "ldmos_source_sha256": g.file_sha256(Path(gf180mcu_ldmos.__file__)),
        "instances_by_model": dict(sorted(inventory.items())),
        "instances": sum(inventory.values()),
        "outline_xywh_um": g.box_um(top.bbox()),
        "device_rectangle_xywh_um": g.box_um(device_bounds),
        "device_rectangle_um2": device_bounds.area() * stream_readback.dbu**2,
        "functional_projection": projection(stream_readback, top, device_bounds),
        "conducting_projection": projection(
            stream_readback, top, device_bounds, conductors_only=True
        ),
        "omitted_parasitics": omitted,
    }
    (destination / "record.json").write_text(json.dumps(record, indent=2) + "\n")
    return record


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="directory containing the build products (default: layout/hv)")
    parser.add_argument("--netlist", type=Path, help="build an experimental schematic into --out")
    parser.add_argument(
        "--pdk-root",
        type=Path,
        default=Path(os.environ.get("PDK_ROOT", "~/.ciel")).expanduser(),
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="regenerate and compare every build product",
    )
    args = parser.parse_args()
    if args.netlist is not None and (args.out is None or args.out.resolve() == HERE):
        parser.error("--netlist requires an --out directory separate from the release macro")
    if args.out is None:
        args.out = HERE
    if args.check:
        with tempfile.TemporaryDirectory() as scratch:
            generate(Path(scratch), args.pdk_root / "gf180mcuD", netlist=args.netlist)
            for output in sorted(Path(scratch).iterdir()):
                if (
                    not (args.out / output.name).is_file()
                    or output.read_bytes() != (args.out / output.name).read_bytes()
                ):
                    raise SystemExit(f"drift in {output.name}")
        print("HV stream, references, LVS request and record reproduce.")
    else:
        print(json.dumps(generate(args.out, args.pdk_root / "gf180mcuD", netlist=args.netlist), indent=2))
