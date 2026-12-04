"""Replay the fixed top-level placement and route just the nets used in each row."""

import argparse
from collections import defaultdict
import json
import os
from pathlib import Path
import sys

from klayout import db
from rows import find_rows

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import generate as hv

g = hv.g


class CompactBuilder(hv.HVBuilder):
    search = False

    def build(self, root, ports):
        children = {d.cell_name: self.cell(self.device_cell(d)) for d in root.devices}
        children.update({s.cell_name: self.cell(self.node_cell(s)) for s in root.subs})
        plan = {
            "rows": json.loads((HERE / "placement.json").read_text()),
            "rotate": [],
            "span": {},
        }
        if self.search:
            observed = find_rows(
                children,
                self.cell_pins,
                self.rotated,
                g.to_dbu(g.BLOCK_GAP[0]),
                g.channel,
            )
            if observed != plan["rows"]:
                raise ValueError("Search result differs from placement.json")
        rows = g.floorplan_rows(
            self.db,
            plan,
            children,
            self.cell_pins,
            self.rotated,
            (g.to_dbu(g.BLOCK_GAP[0]), 0),
        )
        top = self.layout.create_cell(root.cell_name)
        half = g.to_dbu(g.WIRE) // 2
        pitch = g.to_dbu(g.PITCH)
        net_names = sorted(
            {p.net for name in children for p in self.cell_pins[name]} | set(ports)
        )
        left = -g.to_dbu(g.CLEAR) - len(net_names) * pitch + pitch // 2
        spines = {net: left + i * pitch for i, net in enumerate(net_names)}
        levels = defaultdict(list)
        y = 0
        for row in rows:
            pins = defaultdict(list)
            shift = db.Trans(0, y - row.bottom)
            for item in row.items:
                trans = shift * item.trans
                top.insert(db.CellInstArray(item.cell.cell_index(), trans))
                for net, x_local, y_local in item.pins:
                    pins[net].append(trans * db.Point(x_local, y_local))
            active = set(pins)
            if row is rows[-1]:
                active.update(ports)
            ceiling = y + row.top - row.bottom
            tracks = {
                net: ceiling + g.to_dbu(g.MARGIN) + (2 * i + 1) * pitch // 2
                for i, net in enumerate(sorted(active))
            }
            for net, points in sorted(pins.items()):
                x, track = spines[net], tracks[net]
                self._put(
                    top,
                    g.METAL3,
                    db.Box(
                        x - half,
                        track - half,
                        max(p.x for p in points) + half,
                        track + half,
                    ),
                )
                self._via(top, g.VIA2, x, track)
                for p in points:
                    self._via(top, g.VIA1, p.x, p.y)
                    self._put(
                        top,
                        g.METAL2,
                        db.Box(
                            p.x - half,
                            min(p.y, track) - half,
                            p.x + half,
                            max(p.y, track) + half,
                        ),
                    )
                    self._via(top, g.VIA2, p.x, track)
                levels[net].append(track)
            y = ceiling + g.channel(len(active))
        for net in ports:
            x, track = spines[net], tracks[net]
            self._via(top, g.VIA2, x, track)
            self.top_pins.append(g.Pin(net, net, x, track))
            levels[net].append(track)
        for net in [*ports, *(n for n in net_names if n not in ports)]:
            x, ys = spines[net], levels[net]
            self._put(
                top,
                g.METAL2,
                db.Box(x - half, min(ys) - half, x + half, max(ys) + half),
            )
        self.pin_pads(top, ports)


def check_devices(output):
    """Compare each placed PCell to its hierarchical owner in the baseline."""
    baseline = HERE.parents[1]
    names = {
        r["cell"]
        for r in json.loads((baseline / "record.json").read_text())["unit_pcells"]
    }

    def read(directory):
        layout = db.Layout()
        layout.read(str(directory / "charge_pump_hv.gds"))
        top = layout.top_cell()
        leaves = hv.units(hv.Placement(top, db.Trans(), top.name), names)
        by_path = {p.path: (p.cell.name, p.transform.rot) for p in leaves}
        if len(by_path) != 412:
            raise ValueError("Unexpected PCell placement count")
        return layout, by_path

    reference, expected = read(baseline)
    current, actual = read(output)
    if actual != expected or current.dbu != reference.dbu:
        raise ValueError("PCell identity, world orientation or database unit changed")
    for name in names:
        original, regenerated = reference.cell(name), current.cell(name)
        for layer in set(reference.layer_infos()) | set(current.layer_infos()):
            a = db.Region(original.begin_shapes_rec(reference.layer(layer)))
            b = db.Region(regenerated.begin_shapes_rec(current.layer(layer)))
            if not (a ^ b).is_empty():
                raise ValueError(f"Geometry changed inside {name} on {layer}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument(
        "--pdk-root",
        type=Path,
        default=Path(os.environ.get("PDK_ROOT", "~/.ciel")).expanduser(),
    )
    parser.add_argument(
        "--check-search", action="store_true", help="repeat the 6,000 placement trials"
    )
    args = parser.parse_args()
    CompactBuilder.search = args.check_search
    hv.generate(args.out, args.pdk_root / "gf180mcuD", builder_type=CompactBuilder)
    check_devices(args.out)
