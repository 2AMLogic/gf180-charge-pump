"""Prepare the fixed-orientation floorplan and its terminal geometry for detailed routing."""

from collections import defaultdict
from dataclasses import dataclass
from functools import cache
import json
from pathlib import Path
import sys
from klayout import db
from search import Placement, blocks, instances, envelope, units

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import generate_layout as design

HERE = Path(__file__).resolve().parent
METALS = (34, 36, 42)
CUTS = (35, 38)


@cache
def pdk_path():
    _, report = design.toolchain_pin.require_pinned()
    return Path(report["root"]) / report["variant"]


@dataclass
class Macro:
    name: str
    cell: object
    trans: object
    terminals: list


def metal(cell, layer, box):
    cell.shapes(cell.layout().layer(layer, 0)).insert(box)


def cuts(cell, layer, x, y, cols, rows):
    for col in range(cols):
        for row in range(rows):
            cx = x + 600 * col - 300 * (cols - 1)
            cy = y + 600 * row - 300 * (rows - 1)
            metal(cell, layer, db.Box(cx - 130, cy - 130, cx + 130, cy + 130))


def cap_ports(cell, nets):
    """A lands below its extended bottom electrode. B descends outside the bottom electrode."""
    pins = []
    for term, net, x, y in zip(("A", "B"), nets, (11000, 4000), (41660, -3000), strict=True):
        rows = 1 if term == "A" else 2
        dy = 350 + 300 * (rows - 1)
        pad = db.Box(x - 1250, y - dy, x + 1250, y + dy)
        for layer in (36, 42, 46):
            metal(cell, layer, pad)
        for layer in (38, 40):
            cuts(cell, layer, x, y, 4, rows)
        if term == "B":
            metal(cell, 81, db.Box(x - 1250, pad.bottom, x + 1250, 1000))
            cuts(cell, 41, x, y, 4, rows)
        pins.append((term, net, 1, db.Point(x, y)))
    return pins


def prepare(output, search=None, columns=None):
    layout = db.Layout()
    layout.read(str(HERE.parent / "charge_pump.gds"))
    record = json.loads((HERE.parent / "record.json").read_text())
    witness = json.loads((HERE / "results/matched.json").read_text())
    digest = design.file_sha256(HERE.parent / "charge_pump.gds")
    # The witness names the stream its search ran on. A later stream is accepted only when
    # replay-binding.json names both hashes; the witness itself stays as recorded.
    binding = json.loads((HERE / "replay-binding.json").read_text())
    bound = (binding["witness_source_sha256"], binding["source_sha256"]) == (witness["source_sha256"], digest)
    if digest != record["stream"]["sha256"] or not (digest == witness["source_sha256"] or bound):
        raise ValueError("The matched placement must be replayed against its recorded or bound source stream")
    pins = {row["cell"]: row["pins"] for row in record["routing"]["cells"]}
    names = {u["cell"] for u in record["unit_pcells"]}
    root, devices, ports, _ = design.flatten(design.NETLIST.read_text())
    devs = {d.cell_name: d for d in devices}
    top = layout.top_cell()
    initial = Placement(top, db.Trans(), top.name)
    plan_path = output / "route-plan.json"
    spec = json.loads(plan_path.read_text()) if plan_path.exists() and not search else {}
    pieces = blocks(layout, initial, names, "matched", columns or spec.get("columns", 2), 300)
    owner = {}

    def index(p, current):
        if p.cell.name in devs:
            current = p.cell.name
        if current:
            owner[(p.cell.name, p.transform.to_s())] = current
        if p.cell.name not in names:
            for c in instances(p.cell, p.transform, p.path):
                index(c, current)

    index(initial, None)

    native = design.Builder(pdk_path(), design.parse(design.NETLIST.read_text())[1])
    placements = defaultdict(list)
    ready = []
    for (p, halo), (path, dx, dy) in zip(pieces, witness["translations_nm"], strict=True):
        if path != p.path:
            raise ValueError(path)
        c = p.cell
        if c.name.startswith("PACK_"):
            bank = c.name.split("_")[1]
            contacts = cap_ports(c, devs[bank].nets)
            members = [(bank, c, p.transform, contacts)]
        else:
            members = []
            for m in list(instances(c, p.transform, p.path)) if c.name.startswith("PAIR_") else [p]:
                dev = owner[m.cell.name, m.transform.to_s()]
                if m.cell.name in names:
                    d = devs[dev]
                    u = native.unit(d)
                    contacts = [
                        (term, net, 0, db.Point(*native.unit_pins[u][term]))
                        for term, net in zip(design.TERMINALS[design.MODELS[d.model][0]], d.nets, strict=True)
                    ]
                else:
                    assert m.cell.name == dev, (dev, m.cell.name)
                    contacts = [
                        (term, net, 0, db.Point(round(x * 1000), round(y * 1000)))
                        for term, net, _, x, y in pins[dev]
                    ]
                members.append((dev, m.cell, m.transform, contacts))
        delta = db.Trans(dx, dy)
        ready.append((delta * p.box.enlarged(halo), members, dx, dy))
    if search:
        search(ready, names, output)
        return
    plan = spec.get("translations", {})
    # Keep the MaxRects x coordinates and resolve the added breakout area along y.
    fixed = []
    for b, members, dx, dy in sorted(ready, key=lambda row: row[0].bottom):
        lift = max([0] + [r.top - b.bottom for r in fixed if b.left < r.right and b.right > r.left])
        fixed.append(b.moved(0, lift))
        for name, cell, trans, terms in members:
            key = cell.name if cell.name.startswith("PACK_") else name
            tx, ty = plan[key] if plan else (dx, dy + lift)
            placements[name].append((cell, db.Trans(tx, ty) * trans, terms))

    if plan:
        keys = {
            cell.name if cell.name.startswith("PACK_") else name
            for name, children in placements.items()
            for cell, _, _ in children
        }
        if keys != plan.keys():
            raise ValueError("Route plan must contain exactly one translation per fixed macro")

    def clear(cell):
        for inst in list(cell.each_inst()):
            inst.delete()
        for layer in layout.layer_indexes():
            cell.shapes(layer).clear()

    macros = []

    def populate(node):
        parent = layout.cell(node.cell_name)
        clear(parent)
        for sub in node.subs:
            populate(sub)
            parent.insert(db.CellInstArray(layout.cell(sub.cell_name).cell_index(), db.Trans()))
        for d in node.devices:
            name = d.cell_name
            children = placements.pop(name)
            if len(children) == 1 and children[0][0].name == name:
                c, tr, terms = children[0]
                parent.insert(db.CellInstArray(c.cell_index(), tr))
                macros.append(Macro(name, c, tr, terms))
            else:
                wrapper = layout.cell(name)
                clear(wrapper)
                parent.insert(db.CellInstArray(wrapper.cell_index(), db.Trans()))
                for c, tr, terms in children:
                    wrapper.insert(db.CellInstArray(c.cell_index(), tr))
                    macros.append(Macro(c.name if c.name.startswith("PACK_") else name, c, tr, terms))

    populate(root)
    assert not placements, placements
    bounds = envelope(p.box for p in units(initial, names))
    pad_y = bounds.top + 12500
    pad_pts = {}
    for i, name in enumerate(ports):
        x = bounds.left + 12000 + 40000 * i
        for layer in (42, 46):
            metal(top, layer, db.Box(x - 1400, pad_y - 1400, x + 1400, pad_y + 1400))
        metal(top, 81, db.Box(x - 10000, pad_y - 10000, x + 10000, pad_y + 10000))
        for layer in (40, 41):
            cuts(top, layer, x, pad_y, 4, 4)
        top.shapes(layout.layer(81, 10)).insert(db.Text(name, x, pad_y))
        pad_pts[name] = (x, pad_y)
    return layout, top, macros, pad_pts


def rectangles(region):
    return [s.bbox() for s in region.decompose_trapezoids().each()]


def abstract(macro, layout):
    b = macro.trans * macro.cell.bbox()
    origin = db.Trans(-b.left, -b.bottom) * macro.trans

    def region(layer):
        return db.Region(macro.cell.begin_shapes_rec(layout.layer(layer, 0))).merged().transformed(origin)

    metals = [region(layer) for layer in METALS]
    vias = [region(layer) for layer in CUTS]
    # Find all accessible metal on each terminal. Existing via cuts join local pin shapes.
    pins = []
    for term, net, z, pos in macro.terminals:
        local = origin * pos
        probe = db.Region(db.Box(local, local).enlarged(5))
        owned = [db.Region() for _ in METALS]
        owned[z] = metals[z].interacting(probe)
        if owned[z].is_empty():
            raise ValueError((macro.name, term, local))
        while True:
            old = sum(r.area() for r in owned)
            for j, via in enumerate(vias):
                owned[j + 1] = (owned[j + 1] + metals[j + 1].interacting(via.interacting(owned[j]))).merged()
                owned[j] = (owned[j] + metals[j].interacting(via.interacting(owned[j + 1]))).merged()
            if old == sum(r.area() for r in owned):
                break
        for _, other, previous in pins:
            if any(not (a & b).is_empty() for a, b in zip(owned, previous)):
                if net != other:
                    raise ValueError((macro.name, net, other))
                break
        else:
            pins.append((term, net, owned))
    obs = list(metals)
    for _, _, owned in pins:
        obs = [a - b for a, b in zip(obs, owned)]
    return b, pins, obs, vias


def export(output):
    layout, top, macros, pads = prepare(output)
    output.mkdir(parents=True, exist_ok=True)
    opts = db.SaveLayoutOptions()
    opts.select_cell(top.cell_index())
    opts.gds2_write_timestamps = False
    layout.write(str(output / "placed.gds"), opts)
    defs = [
        "VERSION 5.8 ;",
        'DIVIDERCHAR "/" ;',
        'BUSBITCHARS "[]" ;',
        "DESIGN CHARGE_PUMP ;",
        "UNITS DISTANCE MICRONS 1000 ;",
    ]
    bbox = top.bbox().enlarged(8000)
    defs.append(f"DIEAREA ( {bbox.left} {bbox.bottom} ) ( {bbox.right} {bbox.top} ) ;")
    for layer in range(1, 6):
        pitch = 560 if layer < 5 else 900
        for axis, start, end in [("X", bbox.left, bbox.right), ("Y", bbox.bottom, bbox.top)]:
            begin = (start // pitch + 1) * pitch
            defs.append(
                f"TRACKS {axis} {begin} DO {(end - begin) // pitch + 1} STEP {pitch} LAYER Metal{layer} ;"
            )
    lef = ["VERSION 5.8 ;", 'BUSBITCHARS "[]" ;', 'DIVIDERCHAR "/" ;']
    comp = []
    nets = defaultdict(list)

    def rect(box):
        return (
            "    RECT "
            + " ".join(f"{n / 1000:.3f}" for n in (box.left, box.bottom, box.right, box.top))
            + " ;"
        )

    for i, m in enumerate(macros):
        b, pins, obs, vias = abstract(m, layout)
        name = f"P{i}_{m.name}"
        lef.extend(
            [
                f"MACRO {name}",
                "  CLASS BLOCK ;",
                "  ORIGIN 0 0 ;",
                f"  SIZE {b.width() / 1000:.3f} BY {b.height() / 1000:.3f} ;",
            ]
        )
        comp.append(f"- {name} {name} + FIXED ( {b.left} {b.bottom} ) N ;")
        for term, net, owned in pins:
            lef.extend([f"  PIN {term}", "   DIRECTION INOUT ;", "   USE SIGNAL ;", "   PORT"])
            for j, reg in enumerate(owned):
                if not reg.is_empty():
                    lef.append(f"    LAYER Metal{j + 1} ;")
                    lef.extend(rect(r) for r in rectangles(reg))
            lef.extend(["   END", f"  END {term}"])
            nets[design.label_of(net)].append(f"( {name} {term} )")
        lef.append("  OBS")
        for j, reg in enumerate(obs):
            if not reg.is_empty():
                lef.append(f"    LAYER Metal{j + 1} ;")
                lef.extend(rect(r) for r in rectangles(reg))
        for j, reg in enumerate(vias):
            if not reg.is_empty():
                lef.append(f"    LAYER Via{j + 1} ;")
                lef.extend(rect(r) for r in rectangles(reg))
        lef.extend(["  END", f"END {name}"])
    lef.append("END LIBRARY")
    defs.extend([f"COMPONENTS {len(comp)} ;", *comp, "END COMPONENTS", f"PINS {len(pads)} ;"])
    for name, (x, y) in pads.items():
        defs.append(
            f"- {name} + NET {name} + DIRECTION INOUT + USE SIGNAL + LAYER Metal3 ( -1400 -1400 ) ( 1400 1400 ) + FIXED ( {x} {y} ) N ;"
        )
        nets[name].append(f"( PIN {name} )")
    defs.extend(["END PINS", f"NETS {len(nets)} ;"])
    for net, terms in sorted(nets.items()):
        defs.append(f"- {net} " + " ".join(terms) + " + USE SIGNAL ;")
    defs.extend(["END NETS", "END DESIGN"])
    (output / "pins.lef").write_text("\n".join(lef) + "\n")
    (output / "input.def").write_text("\n".join(defs) + "\n")
    print(
        f"{len(macros)} hard macros, {len(nets)} physical nets, {sum(len(v) for v in nets.values())} terminals",
        flush=True,
    )


if __name__ == "__main__":
    export(Path(sys.argv[1]))
