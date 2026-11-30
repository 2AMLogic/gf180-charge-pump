"""Generate layout/charge_pump.gds, the device placement of the selected charge pump (#54).

Reads design/charge_pump.spice (the #53 design), flattens its on-die
``charge_pump`` subcircuit to the devices that are drawn, and places one pinned
GF180D PCell per unit device in a hierarchy that mirrors the netlist: every
subcircuit instance is a cell (``CHARGE_PUMP`` -> ``XCORE`` -> ``XCORE_XREF``
-> ``XCORE_XREF_XCTL`` ...), every device instance is a cell of ``m`` unit
PCells, and one unit geometry is shared by every device of the same model and
size. The top cell carries the five interface pins as MET5 pads with labels on
the PDK's Metal5/LABEL layer.

    python3 layout/generate_layout.py            rewrite layout/charge_pump.gds and layout/record.json
    python3 layout/generate_layout.py --check    exit 0 only when both committed files are
                                                 byte-identical to a fresh in-memory generation

Run it under the pinned toolchain (``python3 -m pip install -r signoff/requirements.txt``
plus the PDK revision from signoff/README.md, or a throwaway environment:
``uv run --no-project --python 3.12 --with 'klayout==0.30.14' --with
'klayout-tools==0.9.2' python layout/generate_layout.py --check``); anything else is
refused before a shape is drawn.

What the stream is, and is not (layout/record.json records the same):

- every drawn device of the design is placed: 6 V and 3.3 V MOS (``m``
  parallel copies become ``m`` unit devices, never one multi-finger device, so
  an extracted multiplicity can match the netlist), MIM-B M4/M5 capacitors,
  unsalicided p+ poly resistors and the 5x5 um PNP. Assumed parasitics (the
  ``cpa``/``cpb`` plate loads and the ``cr0``-``cr2`` wire loads) are not
  devices and are not drawn; the record lists them.
- every placement origin sits on the 0.005 um manufacturing grid and the
  cells are spaced by ``UNIT_GAP``/``CELL_GAP``/``BLOCK_GAP``; the generator
  refuses a stream with an off-grid vertex or an off-grid
  instance origin (#55).
- nothing is routed. There is no interconnect between devices, no guard ring,
  no fill and no well tie beyond each PCell's own. DRC (#55) runs on it
  (layout/run_drc.py; the evidence is layout/reports/drc.json); LVS (#56),
  extraction (#59) and the supply/well check (#61) consume this stream and
  none of them has run, so no area, density or connectivity claim is made.
- ``nfet_10v0_asym`` is not used (CLAUDE.md); the generator refuses it.

Exit codes: 0 written or verified; 2 a committed file is missing; 3 drift
(a committed file differs from a fresh generation) or a layout toolchain drift
(layout/toolchain.json, checked before anything is drawn).
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import math
import re
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter, OrderedDict
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import toolchain_pin  # noqa: E402

STREAM = HERE / "charge_pump.gds"
RECORD = HERE / "record.json"
NETLIST = ROOT / "design/charge_pump.spice"
TOP_SUBCKT = "charge_pump"
TOP_CELL = "CHARGE_PUMP"
DBU = 0.001
PCELL_LIB = "libs.tech/klayout/tech/pymacros/klayout_api_cells"

#: The PCell parameters every unit device is drawn with (the gf180mcuD defaults).
MOS_LD = 0.44
MOS_GRW = 0.36
MOS_BULK = "Bulk Tie"
MIM_OPTION, MIM_LEVEL = "MIM-B", "M5"

#: Spacing (um) between unit devices, between cells inside a subcircuit, and
#: between the top-level blocks. Generous on purpose: the routing that
#: connects these devices is not drawn yet.
UNIT_GAP = (2.0, 4.0)
MIM_GAP = 1.2
CELL_GAP = (5.0, 8.0)
BLOCK_GAP = (20.0, 20.0)
UNITS_PER_ROW = 20
PAD = (20.0, 20.0)
PAD_PITCH = 40.0
PAD_LAYER = (81, 0)       # Metal5
LABEL_LAYER = (81, 10)    # Metal5/LABEL: the gf180mcu LVS deck's label layer
#: The gf180mcu manufacturing grid (dbu): every vertex the stream places must
#: sit on it (the deck's *.ongrid.1 rules, #55). The PCells are drawn on it, so
#: it holds as soon as every placement origin does.
GRID = 5

# model -> (kind, PCell function, PCell-specific arguments)
MODELS = {
    "nfet_03v3": ("mos", "draw_nfet", "3.3V"),
    "nfet_06v0": ("mos", "draw_nfet", "6V"),
    "pfet_03v3": ("mos", "draw_pfet", "3.3V"),
    "pfet_06v0": ("mos", "draw_pfet", "6V"),
    "cap_mim_2f0_m4m5_noshield": ("mim", "draw_cap_mim", MIM_OPTION, MIM_LEVEL),
    "ppolyf_u_1k": ("res", "draw_ppolyf_u_res"),
    "ppolyf_u_1k_6p0": ("res", "draw_ppolyf_u_high_Rs_res", "5/6V"),
    "pnp_05p00x05p00": ("pnp", "draw_bjt"),
}
REFUSED_MODELS = ("nfet_10v0_asym", "pfet_10v0_asym")

SI = {"t": 1e12, "g": 1e9, "meg": 1e6, "k": 1e3, "m": 1e-3, "u": 1e-6, "n": 1e-9, "p": 1e-12, "f": 1e-15}
_NUMBER = re.compile(r"(?<![\w.])(\d*\.?\d+(?:[eE][+-]?\d+)?)([a-z]*)")
_OPS = {"Add": lambda a, b: a + b, "Sub": lambda a, b: a - b, "Mult": lambda a, b: a * b, "Div": lambda a, b: a / b}


class DesignError(ValueError):
    """The netlist is not something this generator can lay out."""


def _scale(number: str, suffix: str) -> float:
    if suffix and suffix not in SI:
        raise DesignError(f"not a SPICE number: {number!r}{suffix}")
    return float(number) * SI.get(suffix, 1.0)


def evaluate(token: str, scope: dict) -> float:
    """A SPICE value: ``40u``, ``1.8004p``, ``{w*0.18u}``, ``{units*wid}``.

    Names inside braces come from ``scope`` (the subcircuit's parameters); the
    expression walker accepts numbers, names, ``+ - * /`` and unary sign only.
    """
    token = token.strip()
    if not (token.startswith("{") and token.endswith("}")):
        match = re.fullmatch(r"(\d*\.?\d+(?:[eE][+-]?\d+)?)([a-z]*)", token)
        if not match:
            raise DesignError(f"not a SPICE value: {token!r}")
        return _scale(*match.groups())
    text = _NUMBER.sub(lambda m: repr(_scale(m.group(1), m.group(2) or "")), token[1:-1])
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError as exc:
        raise DesignError(f"unsupported expression {token}") from exc

    def walk(node):
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id not in scope:
                raise DesignError(f"unknown parameter {node.id!r} in {token}")
            return float(scope[node.id])
        if isinstance(node, ast.BinOp) and type(node.op).__name__ in _OPS:
            return _OPS[type(node.op).__name__](walk(node.left), walk(node.right))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            value = walk(node.operand)
            return -value if isinstance(node.op, ast.USub) else value
        raise DesignError(f"unsupported expression {token}")

    return walk(tree)


@dataclass(frozen=True)
class Device:
    """One drawn primitive instance: ``m`` unit devices of one model and size."""

    path: str      # "xcore.xref.xctl.xp1.xm"
    model: str
    width: float   # MOS width; MIM c_width; resistor r_width (um); 0 for the PNP
    length: float  # MOS length; MIM c_length; resistor r_length (um); 0 for the PNP
    m: int

    @property
    def cell_name(self) -> str:
        return self.path.replace(".", "_").upper()


@dataclass
class Node:
    """A subcircuit instance: its child subcircuits and its drawn devices."""

    path: str
    model: str
    subs: list["Node"] = field(default_factory=list)
    devices: list[Device] = field(default_factory=list)

    @property
    def cell_name(self) -> str:
        return TOP_CELL if not self.path else self.path.replace(".", "_").upper()


@dataclass(frozen=True)
class Instance:
    name: str
    nets: tuple[str, ...]
    model: str
    params: dict[str, str]


def parse(text: str):
    """Split the netlist into subcircuits; return ``(lines, ports, params, undrawn)``."""
    lines: dict[str, list[Instance]] = {}
    ports: dict[str, tuple[str, ...]] = {}
    params: dict[str, dict[str, str]] = {}
    undrawn: list[tuple[str, str]] = []
    current = None
    for raw in text.splitlines():
        tokens = raw.split()
        if not tokens or tokens[0].startswith("*"):
            continue
        if tokens[0] == ".subckt":
            has_params = "params:" in tokens
            stop = tokens.index("params:") if has_params else len(tokens)
            ports[tokens[1]] = tuple(tokens[2:stop])
            params[tokens[1]] = dict(t.split("=", 1) for t in tokens[stop + 1 :]) if has_params else {}
            lines[tokens[1]] = []
            current = tokens[1]
        elif tokens[0] == ".ends":
            current = None
        elif current is None:
            raise DesignError(f"statement outside a subcircuit: {raw.strip()!r}")
        elif tokens[0].startswith("x"):
            end = next((i for i, t in enumerate(tokens) if "=" in t), len(tokens))
            lines[current].append(
                Instance(tokens[0], tuple(tokens[1 : end - 1]), tokens[end - 1], dict(t.split("=", 1) for t in tokens[end:]))
            )
        else:
            undrawn.append((current, raw.strip()))
    return lines, ports, params, undrawn


def flatten(text: str, top: str = TOP_SUBCKT):
    """Resolve ``top`` to ``(node tree, devices in netlist order, its pins, undrawn lines)``."""
    lines, ports, params, undrawn = parse(text)
    if top not in lines:
        raise DesignError(f"no .subckt {top} in the netlist")
    devices: list[Device] = []

    def walk(path: str, model: str, scope: dict) -> Node:
        node = Node(path, model)
        scope = {**{k: evaluate(v, {}) for k, v in params[model].items()}, **scope}
        for inst in lines[model]:
            sub_path = f"{path}.{inst.name}" if path else inst.name
            if inst.model in lines:
                node.subs.append(walk(sub_path, inst.model, {k: evaluate(v, scope) for k, v in inst.params.items()}))
                continue
            if inst.model in REFUSED_MODELS:
                raise DesignError(f"{inst.model} on {sub_path} is refused: it needs a decision record (CLAUDE.md)")
            if inst.model not in MODELS:
                raise DesignError(f"unclassified device {inst.model} on {sub_path}")
            given = {k: evaluate(v, scope) for k, v in inst.params.items()}
            kind, _, *extra = MODELS[inst.model]
            if kind == "mos":
                width, length = given["w"], given["l"]
            elif kind == "mim":
                width, length = given["c_width"], given["c_length"]
            elif kind == "res":
                width, length = given["r_width"], given["r_length"]
            else:
                width = length = 0.0
            # SPICE lengths are SI (metres); the PCells and this record are in um.
            width, length = round(width * 1e6, 6), round(length * 1e6, 6)
            m = given.get("m", 1)
            if not float(m).is_integer() or m < 1:
                raise DesignError(f"{sub_path}: m must be a positive integer, got {m}")
            device = Device(sub_path, inst.model, width, length, int(m))
            node.devices.append(device)
            devices.append(device)
        return node

    return walk("", top, {}), devices, ports[top], undrawn


# ---------------------------------------------------------------- placement


def fmt(value: float) -> str:
    return f"{value:g}".replace(".", "P")


def um(dbu: int) -> float:
    return round(dbu * DBU, 4)


def to_dbu(value: float) -> int:
    return round(value / DBU)


def on_grid(dbu: int) -> int:
    """The nearest vertex of the manufacturing grid."""
    return round(dbu / GRID) * GRID


def box_um(box) -> list[float]:
    return [um(box.left), um(box.bottom), um(box.width()), um(box.height())]


def place_trans(db, box, x: int, y: int, rotate: bool):
    """Transform placing ``box``'s lower-left (after an optional R90) at ``(x, y)``."""
    if rotate:  # R90 maps (px, py) to (-py, px)
        return db.Trans(db.Trans.R90, x + box.top, y - box.left)
    return db.Trans(x - box.left, y - box.bottom)


def shelf(db, cell, children: dict[str, object], gap: tuple[float, float]) -> None:
    """Place ``children`` (cell name -> Cell) in rows no wider than the widest placed child.

    ``gap`` is the (x, y) spacing in um between the children's outlines. A
    child taller than wide is rotated 90 degrees, so every row is a horizontal
    band and the long poly resistors and the wide devices lie flat. Children
    are visited tallest first, so each row's height is fixed by its first
    item; rows grow upward and the first row sits on y = 0. Every origin lands
    on the manufacturing grid.
    """
    items = []
    for name, child in sorted(children.items()):
        box = child.bbox()
        wide = box.height() > box.width()
        items.append((name, child, box, wide, (box.height(), box.width()) if wide else (box.width(), box.height())))
    width = max(size[0] for *_, size in items)
    gap = (on_grid(to_dbu(gap[0])), on_grid(to_dbu(gap[1])))
    x = y = row_h = 0
    for _, child, box, wide, (w, h) in sorted(items, key=lambda item: (-item[4][1], -item[4][0], item[0])):
        if x and x + w > width:
            x = 0
            y = on_grid(y + row_h + gap[1])
            row_h = 0
        cell.insert(db.CellInstArray(child.cell_index(), place_trans(db, box, x, y, wide)))
        x = on_grid(x + w + gap[0])
        row_h = max(row_h, h)


class Builder:
    """Build the GDS hierarchy of a flattened design from the PDK's PCells."""

    def __init__(self, pdk: Path):
        import klayout.db as db  # noqa: PLC0415

        self.db = db
        sys.path.insert(0, str(pdk / PCELL_LIB))
        sys.dont_write_bytecode = True  # the PDK install is read-only input; leave no __pycache__ in it
        from draw_bjt import draw_bjt  # noqa: PLC0415
        from draw_cap_mim import draw_cap_mim  # noqa: PLC0415
        from draw_mos import draw_nfet, draw_pfet  # noqa: PLC0415
        from draw_res import (  # noqa: PLC0415
            draw_ppolyf_u_high_Rs_res,
            draw_ppolyf_u_res,
        )

        self.draw = {
            "draw_nfet": draw_nfet,
            "draw_pfet": draw_pfet,
            "draw_cap_mim": draw_cap_mim,
            "draw_ppolyf_u_res": draw_ppolyf_u_res,
            "draw_ppolyf_u_high_Rs_res": draw_ppolyf_u_high_Rs_res,
            "draw_bjt": draw_bjt,
        }
        self.layout = db.Layout()
        self.layout.dbu = DBU
        self.units: dict[tuple, str] = {}
        self.unit_info: OrderedDict[str, dict] = OrderedDict()
        self.unit_instances: Counter = Counter()
        self.pin_boxes: list = []

    def cell(self, name: str):
        return self.layout.cell(name)

    def unit(self, device: Device) -> str:
        """The shared unit cell for ``device``'s model and size, drawn once."""
        key = (device.model, device.width, device.length)
        if key in self.units:
            return self.units[key]
        kind, function, *extra = MODELS[device.model]
        if kind == "mos":
            params = {"l": device.length, "w": device.width, "ld": MOS_LD, "nf": 1, "grw": MOS_GRW, "bulk": MOS_BULK,
                      "volt": extra[0], "deepnwell": False, "pcmpgr": False}
            cell = self.draw[function](self.layout, device.length, device.width, MOS_LD, 1, MOS_GRW, MOS_BULK, extra[0], False, False)
            name = f"{device.model.upper()}_W{fmt(device.width)}_L{fmt(device.length)}"
        elif kind == "mim":
            params = {"l": device.length, "w": device.width, "mim_option": extra[0], "metal_level": extra[1]}
            cell = self.draw[function](self.layout, device.length, device.width, *extra)
            name = f"MIM_{extra[0].replace('-', '_')}_W{fmt(device.width)}_L{fmt(device.length)}"
        elif kind == "res":
            params = {"l": device.length, "w": device.width, "deepnwell": False, "pcmpgr": False}
            if extra:
                params["volt"] = extra[0]
            cell = self.draw[function](self.layout, device.length, device.width, *extra, False, False)
            name = f"{device.model.upper()}_W{fmt(device.width)}_L{fmt(device.length)}"
        else:
            params = {"device_name": device.model}
            cell = self.draw[function](self.layout, device.model)
            name = device.model.upper()
        # The PCells fold their helper sub-cells (gate, contact, topvia) in
        # themselves; the BJT leaves its body in a child cell. Flatten the
        # unit so it holds every shape directly; flatten drops the emptied child.
        cell.flatten(-1)
        cell.name = name
        self.units[key] = name
        self.unit_info[name] = {"cell": name, "model": device.model, "pcell": function, "params": params}
        return name

    def device_cell(self, device: Device) -> str:
        """One device instance: ``m`` unit cells on a deterministic grid."""
        unit = self.cell(self.unit(device))
        self.unit_instances[unit.name] += device.m
        cell = self.layout.create_cell(device.cell_name)
        box = unit.bbox()
        if MODELS[device.model][0] == "mim":
            # The capacitor coupon's clean pitch (sim/clock-cap-screen): 1.2 um between outlines.
            cols = math.ceil(math.sqrt(device.m))
            pitch = (on_grid(box.width() + to_dbu(MIM_GAP)), on_grid(box.height() + to_dbu(MIM_GAP)))
            place = [((i % cols) * pitch[0], (i // cols) * pitch[1]) for i in range(device.m)]
        else:
            rows = math.ceil(device.m / UNITS_PER_ROW)
            per_row = math.ceil(device.m / rows)
            pitch = (on_grid(box.width() + to_dbu(UNIT_GAP[0])), on_grid(box.height() + to_dbu(UNIT_GAP[1])))
            place = [((i % per_row) * pitch[0], (i // per_row) * pitch[1]) for i in range(device.m)]
        for x, y in place:
            cell.insert(self.db.CellInstArray(unit.cell_index(), self.db.Trans(x - box.left, y - box.bottom)))
        return cell.name

    def build(self, root: Node, pins: tuple[str, ...]) -> None:
        """Create every cell bottom-up, then the pin pads on the top cell."""
        self.node_cell(root)
        self.pin_pads(self.cell(TOP_CELL), pins)

    def node_cell(self, node: Node) -> str:
        """A subcircuit instance: its child cells shelf-packed (subcircuits before devices)."""
        cell = self.layout.create_cell(node.cell_name)
        children = {sub.cell_name: self.cell(self.node_cell(sub)) for sub in node.subs}
        children.update({d.cell_name: self.cell(self.device_cell(d)) for d in node.devices})
        if children:
            shelf(self.db, cell, children, BLOCK_GAP if "." not in node.path else CELL_GAP)
        return cell.name

    def pin_pads(self, top, pins: tuple[str, ...]) -> None:
        """One MET5 pad per interface pin along the top edge, labelled on Metal5/LABEL."""
        y0 = on_grid(top.bbox().top) + to_dbu(BLOCK_GAP[1]) if top.child_instances() else 0
        size = (to_dbu(PAD[0]), to_dbu(PAD[1]))
        metal, label = self.layout.layer(*PAD_LAYER), self.layout.layer(*LABEL_LAYER)
        self.pin_boxes = []
        for index, name in enumerate(pins):
            x0 = to_dbu(index * PAD_PITCH)
            box = self.db.Box(x0, y0, x0 + size[0], y0 + size[1])
            top.shapes(metal).insert(box)
            top.shapes(label).insert(self.db.Text(name, box.center().x, box.center().y))
            self.pin_boxes.append((name, box))


def off_grid_vertices(layout) -> int:
    """How many drawn vertices of ``layout`` miss the manufacturing grid."""
    count = 0
    for cell in layout.each_cell():
        for index in layout.layer_indexes():
            for shape in cell.shapes(index).each():
                if shape.is_box():
                    points = (shape.box.p1, shape.box.p2)
                elif shape.is_polygon():
                    points = tuple(shape.polygon.each_point_hull())
                elif shape.is_path():
                    points = tuple(shape.path.each_point())
                else:
                    continue
                count += sum(1 for point in points if point.x % GRID or point.y % GRID)
    return count


def off_grid_placements(layout) -> int:
    """How many instance origins of ``layout`` miss the manufacturing grid.

    ``off_grid_vertices`` inspects each cell's own shapes only, so an off-grid
    child origin (which moves every vertex inside the child off-grid) is
    invisible to it; this is the placement half of the same invariant.
    """
    return sum(1
               for cell in layout.each_cell()
               for inst in cell.each_inst()
               for trans in inst.cell_inst.each_trans()
               if trans.disp.x % GRID or trans.disp.y % GRID)


def layer_map(layout, pdk: Path) -> list[dict]:
    """Every drawn (layer, datatype) of ``layout`` with its name from the PDK's gf180mcu.lyp."""
    names = {}
    for props in ET.parse(pdk / "libs.tech/klayout/tech/gf180mcu.lyp").getroot().iter("properties"):
        match = re.fullmatch(r"(?:(\S+)\s+)?(\d+)/(\d+)@1", props.findtext("source") or "")
        if match:
            names[(int(match.group(2)), int(match.group(3)))] = match.group(1)
    rows = []
    for index in layout.layer_indexes():
        info = layout.get_info(index)
        drawn = sum(cell.shapes(index).size() for cell in layout.each_cell())
        if drawn:
            rows.append({"layer": info.layer, "datatype": info.datatype,
                         "name": names.get((info.layer, info.datatype)), "shapes": drawn})
    return rows


# ---------------------------------------------------------------- record


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_sha256(path: Path) -> str:
    return sha256(path.read_bytes())


def write_stream(db, layout, path: Path) -> None:
    """Write ``layout`` to ``path`` without timestamps, under a fixed library name."""
    options = db.SaveLayoutOptions()
    options.gds2_write_timestamps = False
    options.gds2_libname = TOP_CELL
    layout.write(str(path), options)


def generate(pdk: Path, pins: dict, pdk_report: dict) -> tuple[bytes, dict]:
    """Build the stream and its record from the committed netlist."""
    import klayout  # noqa: PLC0415

    root, devices, interface, undrawn = flatten(NETLIST.read_text())
    builder = Builder(pdk)
    builder.build(root, interface)
    off_grid = off_grid_vertices(builder.layout)
    if off_grid:
        raise DesignError(f"{off_grid} drawn vertices are off the {GRID * DBU:g} um manufacturing grid")
    off_grid = off_grid_placements(builder.layout)
    if off_grid:
        raise DesignError(f"{off_grid} instance origins are off the {GRID * DBU:g} um manufacturing grid")
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "stream.gds"
        write_stream(builder.db, builder.layout, out)
        data = out.read_bytes()
        # The record describes the committed stream, so it is read back from the bytes.
        stream = builder.db.Layout()
        stream.read(str(out))
    tops = [cell.name for cell in stream.top_cells()]
    if tops != [TOP_CELL]:
        raise DesignError(f"the stream's top cells are {tops}, expected [{TOP_CELL}]")
    top = stream.cell(TOP_CELL)
    layers = layer_map(stream, pdk)
    unit_rows = [
        {**info, "instances": builder.unit_instances[name],
         "outline_um": box_um(stream.cell(name).bbox())}
        for name, info in builder.unit_info.items()
    ]
    counts = Counter(d.model for d in devices)
    library = sorted(p for p in (pdk / PCELL_LIB).rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc")
    library_digest = sha256("".join(f"{p.relative_to(pdk).as_posix()}:{file_sha256(p)}\n" for p in library).encode())
    return data, {
        "schema_version": 1,
        "kind": "gf180-charge-pump-layout-record",
        "issue": 54,
        "cell": TOP_CELL,
        "stream": {
            "path": STREAM.relative_to(ROOT).as_posix(),
            "format": "GDSII",
            "library": TOP_CELL,
            "dbu_um": DBU,
            "write_timestamps": False,
            "bytes": len(data),
            "sha256": sha256(data),
        },
        "outline_um": dict(zip(("left", "bottom", "width", "height"), box_um(top.bbox()), strict=True)),
        "interface": {
            "subckt": TOP_SUBCKT,
            "pins": list(interface),
            "source": "design/charge_pump.spice .subckt charge_pump port list (the #53 interface)",
            "clock": "on die: the oscillator is inside the design, so the interface has no clock pin",
        },
        "pins": [
            {"name": name, "layer": list(PAD_LAYER), "label_layer": list(LABEL_LAYER),
             "bbox_um": box_um(box), "size_um": list(PAD)}
            for name, box in builder.pin_boxes
        ],
        "tiles": [
            {"cell": inst.cell.name, "bbox_um": box_um(inst.bbox())}
            for inst in sorted(top.each_inst(), key=lambda i: i.cell.name)
        ],
        "hierarchy": {
            "cells": stream.cells(),
            "instances": sum(cell.child_instances() for cell in stream.each_cell()),
            "drawn_shapes": sum(row["shapes"] for row in layers),
        },
        "devices": {
            model: {
                "instances": sum(1 for d in devices if d.model == model),
                "units": sum(d.m for d in devices if d.model == model),
            }
            for model in sorted(counts)
        },
        "unit_pcells": unit_rows,
        "layer_map": layers,
        "undrawn": [{"subckt": sub, "line": line} for sub, line in undrawn],
        "inputs": {
            name: {"path": path.relative_to(ROOT).as_posix(), "sha256": file_sha256(path)}
            for name, path in (
                ("design_netlist", NETLIST),
                ("netlist_generator", ROOT / "design/generate_netlist.py"),
                ("layout_generator", HERE / "generate_layout.py"),
                ("toolchain_pin", HERE / "toolchain_pin.py"),
                ("layout_toolchain", HERE / "toolchain.json"),
            )
        },
        "environment": {
            "klt": {"version": pins["klt_version"], "git_commit": pins["klt_last_verified_commit"]},
            "klayout": klayout.__version__,
            # Host-independent PDK identity only: where the PDK was found is a
            # property of the machine, not of the stream.
            "pdk": {
                "variant": pdk_report["variant"],
                "version": pdk_report["version"],
                "has_pcell_library": pdk_report["has_pcell_library"],
                "pcell_library": PCELL_LIB,
                "pcell_library_sha256": library_digest,
            },
        },
        "claims": {
            "area": "none: no area or density claim is made until DRC (#55) and LVS (#56) evidence exists on this stream",
            "connectivity": "none: devices are placed, not routed; no interconnect, guard ring, fill or well tie beyond each PCell's own is drawn",
            "drc": "see layout/reports/drc.json (#55): the T1 item 3 evidence, bound to this stream by sha256 and "
                   "to the pinned deck by content hash; the claim is that report's status and coverage, never this text",
            "lvs": "not run on this stream (#56)",
            "refused_pcells": {name: "not used; needs a decision record (CLAUDE.md)" for name in REFUSED_MODELS},
        },
    }


def render_record(record: dict) -> bytes:
    return (json.dumps(record, indent=2) + "\n").encode()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true",
                        help="compare the committed stream and record with a fresh generation and exit 3 on drift")
    parser.add_argument("--output", type=Path, default=STREAM,
                        help="stream path (default: layout/charge_pump.gds beside this script)")
    parser.add_argument("--record", type=Path, default=RECORD,
                        help="record path (default: layout/record.json beside this script)")
    args = parser.parse_args(argv)
    try:
        pins, pdk_report = toolchain_pin.require_pinned()
        data, record = generate(Path(pdk_report["root"]) / pdk_report["variant"], pins, pdk_report)
    except (toolchain_pin.PinsError, toolchain_pin.ToolchainDrift, DesignError) as exc:
        print(exc, file=sys.stderr)
        return 3
    fresh = ((args.output, data), (args.record, render_record(record)))
    if args.check:
        status = 0
        for path, content in fresh:
            if not path.is_file():
                print(f"{path}: missing (run python layout/generate_layout.py)", file=sys.stderr)
                return 2
            if path.read_bytes() != content:
                print(f"{path}: differs from a fresh generation by layout/generate_layout.py; regenerate it", file=sys.stderr)
                status = 3
        if status:
            return status
    else:
        for path, content in fresh:
            path.write_bytes(content)
            print(f"wrote {path}")
    digest = record["stream"]["sha256"]
    print(f"{TOP_CELL}: {record['outline_um']['width']:g} x {record['outline_um']['height']:g} um, "
          f"{record['hierarchy']['cells']} cells, sha256 {digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
