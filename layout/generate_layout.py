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
- every MOS device cell ties its bodies to a rail (#115): a guard ring of the
  body's doping around the cell's units, strapped on Metal1 to every unit's own
  bulk tie and labelled with the cell's body net from the netlist. The PNP's
  collector (substrate) and base (Nwell) rings carry their nets too. Nothing
  else is routed: there is no interconnect between devices, no fill, and the
  rails do not reach the interface pads or each other across cells (#113).
  DRC (#55), LVS (#56), extraction (#59) and the supply/well check (#61)
  consume this stream; ``layout/taps/report.json`` holds the guard-ring and
  tap-distance checks (#115), and no area, density or signal-connectivity
  claim is made.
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

#: The body rails (#115). Every MOS device cell carries a guard ring of its body's
#: doping -- P+ in the p-substrate for an NMOS cell, N+ inside one solid Nwell for a
#: PMOS cell -- with one row of contacts and Metal1 over it, a Metal1 strap from every
#: unit's own bulk tie down its column to the ring, and the body net's name on
#: Metal1/LABEL. The ring's Metal1 is the cell's rail. Sizes in um, each at or above
#: the gf180mcu DRM rule it quotes (libs.tech/klayout/tech/drc/rule_decks/*.rb).
LAYERS = {"nwell": (21, 0), "comp": (22, 0), "pplus": (31, 0), "nplus": (32, 0),
          "contact": (33, 0), "metal1": (34, 0), "rail_label": (34, 10)}
RING_GAP = 1.0            # unit array to ring diffusion; DF.3a (COMP space) is 0.36 at most
RING_WIDTH = 0.6          # the ring's diffusion and its Metal1; DF.1a (COMP width) 0.30, M1.1 (Metal1 width) 0.23
RING_CONTACT = 0.22       # CO.1
RING_CONTACT_PITCH = 0.5  # at most; CO.2b (contact space in arrays) 0.28, and 0.19 of diffusion beyond each
RING_IMPLANT_ENC = 0.16   # implant beyond the ring's diffusion; PP.5d/NP.5d for a well that overlaps the implant by under 0.43
NWELL_ENC = 0.16          # Nwell beyond the ring's N+; DF.4d (Nwell overlap of a well tap) 0.16 at 5/6 V
GRID = 5                  # dbu: the PDK's grid, which the ring's contacts are snapped to

#: The tap-distance bound (#115): gf180mcu DRM 7.5 Comp, DF.13 (an Nwell tap, NCOMP
#: inside Nwell, within reach of every PCOMP inside Nwell) and DF.14 (a substrate tap,
#: PCOMP outside Nwell, within reach of every NCOMP outside Nwell) -- 20 um for 3.3 V
#: diffusion and 15 um for 5/6 V diffusion. layout/taps/run_taps.py asserts it.
TAP_DISTANCE_UM = {"3.3V": 20.0, "5/6V": 15.0}
TAP_DISTANCE_SOURCE = ("gf180mcu DRM 7.5 Comp DF.13 (Nwell tap to PCOMP inside Nwell) and DF.14 (substrate tap to "
                       "NCOMP outside Nwell): 20 um for 3.3 V diffusion, 15 um for 5/6 V diffusion; "
                       "libs.tech/klayout/tech/drc/rule_decks/comp.rb at the pinned open_pdks revision")

#: The BJT PCell labels its own terminals inside the fixed cell (``I1_default_B/C/E`` on
#: Metal1/LABEL). Its collector ring is a substrate tie and its base ring a well tie, so
#: the generator replaces those two with the instance's own nets (#115); the emitter
#: label belongs to a signal terminal and stays for the routing (#113).
PNP_TIE_LABELS = {"I1_default_C": 0, "I1_default_B": 1}

# model -> (kind, PCell function, PCell-specific arguments)
MODELS = {
    "nfet_03v3": ("mos", "draw_nfet", "3.3V"),
    "nfet_06v0": ("mos", "draw_nfet", "6V"),
    "pfet_03v3": ("mos", "draw_pfet", "3.3V"),
    "pfet_06v0": ("mos", "draw_pfet", "6V"),
    "cap_mim_2f0_m4m5_noshield": ("mim", "draw_cap_mim", MIM_OPTION, MIM_LEVEL),
    "ppolyf_u_1k": ("res", "draw_ppolyf_u_high_Rs_res", "3.3V"),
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
    """One drawn primitive instance: ``m`` unit devices of one model and size.

    ``nets`` are the instance's nets as the netlist names them at the top level:
    a formal port of a wrapper is bound to the net at its call site, and a node
    internal to an instance is qualified by the instance's path, so the body of
    ``xcore.xref.xctl.xp1.xt`` (``vin`` of the ``ota`` it sits in) is ``vdd``.
    For a MOS that is ``d g s b``; for the PNP ``c b e``.
    """

    path: str      # "xcore.xref.xctl.xp1.xm"
    model: str
    width: float   # MOS width; MIM c_width; resistor r_width (um); 0 for the PNP
    length: float  # MOS length; MIM c_length; resistor r_length (um); 0 for the PNP
    m: int
    nets: tuple[str, ...] = ()

    @property
    def cell_name(self) -> str:
        return self.path.replace(".", "_").upper()

    @property
    def kind(self) -> str:
        return MODELS[self.model][0]

    @property
    def body_net(self) -> str:
        """The net the bodies of this MOS device tie to (its fourth net)."""
        return self.nets[3]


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


class Nets(dict):
    """Formal net name -> actual net for one subcircuit instance; names local to it are qualified by ``prefix``."""

    def __init__(self, prefix: str):
        super().__init__()
        self.prefix = prefix

    def __missing__(self, name: str) -> str:
        return f"{self.prefix}{name}" if self.prefix else name


def rail_label(net: str) -> str:
    """A body net's rail label: the net in upper case.

    Upper case is the spelling klt's own supply nets use (``VDD``, ``VSS``). It
    also differs on purpose from the lower-case labels of the interface pads:
    klt 0.9.2's ``top_cell_pins`` keeps a net that is named only below the top
    cell internal only while its label string is not also drawn in the top
    cell, so a rail island labelled ``vdd`` would be promoted to a second
    ``vdd`` port of the block. The compare is case-insensitive, so ``VDD`` still
    pairs with the reference's ``vdd``.
    """
    return net.upper()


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

    def walk(path: str, model: str, scope: dict, nets: Nets) -> Node:
        node = Node(path, model)
        scope = {**{k: evaluate(v, {}) for k, v in params[model].items()}, **scope}
        for inst in lines[model]:
            sub_path = f"{path}.{inst.name}" if path else inst.name
            if inst.model in lines:
                if len(inst.nets) != len(ports[inst.model]):
                    raise DesignError(
                        f"{sub_path}: {len(inst.nets)} nets for {len(ports[inst.model])} ports of {inst.model}")
                bound = Nets(f"{sub_path}.")
                bound.update({formal: nets[actual] for formal, actual in zip(ports[inst.model], inst.nets, strict=True)})
                node.subs.append(walk(sub_path, inst.model, {k: evaluate(v, scope) for k, v in inst.params.items()}, bound))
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
            device = Device(sub_path, inst.model, width, length, int(m), tuple(nets[net] for net in inst.nets))
            node.devices.append(device)
            devices.append(device)
        return node

    return walk("", top, {}, Nets("")), devices, ports[top], undrawn


# ---------------------------------------------------------------- placement


def fmt(value: float) -> str:
    return f"{value:g}".replace(".", "P")


def um(dbu: int) -> float:
    return round(dbu * DBU, 4)


def to_dbu(value: float) -> int:
    return round(value / DBU)


def snap(value: float) -> int:
    return round(value / GRID) * GRID


def spaced(first: int, last: int, pitch: int) -> list[int]:
    """Positions from ``first`` to ``last`` inclusive, no two further apart than ``pitch``, on the PDK grid."""
    count = max(1, math.ceil((last - first) / pitch))
    return [snap(first + (last - first) * step / count) for step in range(count + 1)]


def box_um(box) -> list[float]:
    return [um(box.left), um(box.bottom), um(box.width()), um(box.height())]


def place_trans(db, box, x: int, y: int, rotate: bool):
    """Transform placing ``box``'s lower-left (after an optional R90) at ``(x, y)``."""
    if rotate:  # R90 maps (px, py) to (-py, px)
        return db.Trans(db.Trans.R90, x + box.top, y - box.left)
    return db.Trans(x - box.left, y - box.bottom)


def shelf(db, cell, children: dict[str, object], gap: tuple[int, int]) -> None:
    """Place ``children`` (cell name -> Cell) in rows no wider than the widest placed child.

    A child taller than wide is rotated 90 degrees, so every row is a
    horizontal band and the long poly resistors and the wide devices lie flat.
    Children are visited tallest first, so each row's height is fixed by its
    first item; rows grow upward and the first row sits on y = 0.
    """
    items = []
    for name, child in sorted(children.items()):
        box = child.bbox()
        wide = box.height() > box.width()
        items.append((name, child, box, wide, (box.height(), box.width()) if wide else (box.width(), box.height())))
    width = max(size[0] for *_, size in items)
    x = y = row_h = 0
    for _, child, box, wide, (w, h) in sorted(items, key=lambda item: (-item[4][1], -item[4][0], item[0])):
        if x and x + w > width:
            x = 0
            y += row_h + gap[1]
            row_h = 0
        cell.insert(db.CellInstArray(child.cell_index(), place_trans(db, box, x, y, wide)))
        x += w + gap[0]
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
        from draw_res import draw_ppolyf_u_high_Rs_res  # noqa: PLC0415

        self.draw = {
            "draw_nfet": draw_nfet,
            "draw_pfet": draw_pfet,
            "draw_cap_mim": draw_cap_mim,
            "draw_ppolyf_u_high_Rs_res": draw_ppolyf_u_high_Rs_res,
            "draw_bjt": draw_bjt,
        }
        self.layout = db.Layout()
        self.layout.dbu = DBU
        self.units: dict[tuple, str] = {}
        self.unit_info: OrderedDict[str, dict] = OrderedDict()
        self.unit_instances: Counter = Counter()
        self.pin_boxes: list = []
        self.rails: list[dict] = []        # one row per MOS device cell: its guard ring and body rail
        self.pnp_ties: list[dict] = []     # one row per PNP device cell: the nets its tie rings carry
        self.tie_labels: dict[str, list] = {}  # unit cell -> [(net index, x, y)] of the PDK tie labels it lost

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
            params = {"l": device.length, "w": device.width, "deepnwell": False, "pcmpgr": False, "volt": extra[0]}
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
        if kind == "pnp":
            self.tie_labels[name] = self.relabel_pnp_ties(cell)
        self.units[key] = name
        self.unit_info[name] = {"cell": name, "model": device.model, "pcell": function, "params": params}
        return name

    def relabel_pnp_ties(self, unit) -> list[tuple[int, int, int]]:
        """Take the PDK's placeholder tie labels off a BJT unit; return where each sat, with its terminal.

        The fixed cell names its collector ring (a substrate tie) ``I1_default_C`` and its
        base ring (a well tie) ``I1_default_B``; each PNP device cell then labels those
        rings with its own nets (``device_cell``). The emitter keeps its label.
        """
        shapes = unit.shapes(self.layout.layer(*LAYERS["rail_label"]))
        lost = [(PNP_TIE_LABELS[shape.text.string], shape.text.x, shape.text.y)
                for shape in shapes.each() if shape.is_text() and shape.text.string in PNP_TIE_LABELS]
        missing = {"collector", "base"} - {("collector", "base")[index] for index, _, _ in lost}
        if missing:
            raise DesignError(f"the BJT PCell labels no {', '.join(sorted(missing))} ring on Metal1/LABEL: {sorted(PNP_TIE_LABELS)}")
        for shape in list(shapes.each()):
            if shape.is_text() and shape.text.string in PNP_TIE_LABELS:
                shapes.erase(shape)
        return lost

    def device_cell(self, device: Device) -> str:
        """One device instance: ``m`` unit cells on a deterministic grid, and its body rail."""
        unit = self.cell(self.unit(device))
        self.unit_instances[unit.name] += device.m
        cell = self.layout.create_cell(device.cell_name)
        box = unit.bbox()
        if MODELS[device.model][0] == "mim":
            # The capacitor coupon's clean pitch (sim/clock-cap-screen): 1.2 um between outlines.
            cols = math.ceil(math.sqrt(device.m))
            pitch = (box.width() + to_dbu(MIM_GAP), box.height() + to_dbu(MIM_GAP))
            place = [((i % cols) * pitch[0], (i // cols) * pitch[1]) for i in range(device.m)]
        else:
            rows = math.ceil(device.m / UNITS_PER_ROW)
            per_row = math.ceil(device.m / rows)
            pitch = (box.width() + to_dbu(UNIT_GAP[0]), box.height() + to_dbu(UNIT_GAP[1]))
            place = [((i % per_row) * pitch[0], (i // per_row) * pitch[1]) for i in range(device.m)]
        for x, y in place:
            cell.insert(self.db.CellInstArray(unit.cell_index(), self.db.Trans(x - box.left, y - box.bottom)))
        if device.kind == "mos":
            self.body_rail(cell, device, unit, place, per_row)
        elif device.kind == "pnp":
            self.pnp_tie_labels(cell, device, unit, place)
        return cell.name

    def pnp_tie_labels(self, cell, device: Device, unit, place: list[tuple[int, int]]) -> None:
        """Label a PNP's collector and base rings with the instance's own nets where the PDK's placeholders sat."""
        box, label = unit.bbox(), self.layout.layer(*LAYERS["rail_label"])
        for x, y in place:
            for terminal, tx, ty in self.tie_labels[unit.name]:
                cell.shapes(label).insert(self.db.Text(rail_label(device.nets[terminal]), x - box.left + tx, y - box.bottom + ty))
        self.pnp_ties.append({"cell": cell.name, "model": device.model, "units": device.m,
                              "collector_net": device.nets[0], "base_net": device.nets[1],
                              "collector_label": rail_label(device.nets[0]), "base_label": rail_label(device.nets[1])})

    def bulk_tie(self, unit, nmos: bool):
        """The Metal1 over a unit PCell's own bulk tie: the diffusion of the body's doping, at the unit's left."""
        db = self.db
        comp = db.Region(unit.shapes(self.layout.layer(*LAYERS["comp"])))
        doping = db.Region(unit.shapes(self.layout.layer(*LAYERS["pplus" if nmos else "nplus"])))
        tie = comp & doping
        if tie.count() != 1:
            raise DesignError(f"unit {unit.name} has {tie.count()} bulk-tie diffusions, expected one")
        metal = db.Region(unit.shapes(self.layout.layer(*LAYERS["metal1"]))) & tie
        if metal.count() != 1 or metal.bbox() != tie.bbox():
            raise DesignError(f"unit {unit.name}: the Metal1 over its bulk tie does not match the tie")
        return tie.bbox()

    def body_rail(self, cell, device: Device, unit, place: list[tuple[int, int]], per_row: int) -> None:
        """The guard ring and body rail of one MOS device cell (#115).

        The ring runs ``RING_GAP`` outside the array of units on the body's doping, one
        contact row centred in it, Metal1 over it, and -- for a PMOS cell -- one solid
        Nwell over ring and array alike. Every unit's own bulk tie is strapped on Metal1
        down its column to the unit below and, in the bottom row, to the ring, so the
        ring's label reaches every unit's body. The label sits on the ring's Metal1.
        """
        db = self.db
        nmos = device.model.startswith("nfet")
        layer = {name: self.layout.layer(*pair) for name, pair in LAYERS.items()}
        box = unit.bbox()
        left, bottom = min(x for x, _ in place), min(y for _, y in place)
        right, top = max(x for x, _ in place) + box.width(), max(y for _, y in place) + box.height()
        gap, width, enc = to_dbu(RING_GAP), to_dbu(RING_WIDTH), to_dbu(RING_IMPLANT_ENC)
        inner = db.Box(left - gap, bottom - gap, right + gap, top + gap)
        outer = inner.enlarged(width, width)
        ring = db.Region(outer) - db.Region(inner)
        cell.shapes(layer["comp"]).insert(ring)
        cell.shapes(layer["pplus" if nmos else "nplus"]).insert(db.Region(outer.enlarged(enc, enc)) - db.Region(inner.enlarged(-enc, -enc)))
        cell.shapes(layer["metal1"]).insert(ring)
        if not nmos:
            cell.shapes(layer["nwell"]).insert(db.Box(outer).enlarged(enc + to_dbu(NWELL_ENC), enc + to_dbu(NWELL_ENC)))
        # One contact row centred in the ring, snapped to the PDK grid, on all four sides.
        half, size, pitch = width // 2, to_dbu(RING_CONTACT), to_dbu(RING_CONTACT_PITCH)
        xs, ys = spaced(outer.left + half, outer.right - half, pitch), spaced(outer.bottom + half, outer.top - half, pitch)
        contacts = [db.Box(x - size // 2, y - size // 2, x - size // 2 + size, y - size // 2 + size)
                    for x in xs for y in (outer.bottom + half, outer.top - half)]
        contacts += [db.Box(x - size // 2, y - size // 2, x - size // 2 + size, y - size // 2 + size)
                     for y in ys[1:-1] for x in (outer.left + half, outer.right - half)]
        for contact in contacts:
            cell.shapes(layer["contact"]).insert(contact)
        # Every unit's bulk tie, strapped on Metal1 to the unit below and -- in the bottom row -- to the ring.
        tie = self.bulk_tie(unit, nmos)
        for index, (x, y) in enumerate(place):
            below = place[index - per_row] if index >= per_row else None
            floor = below[1] - box.bottom + tie.top if below else inner.bottom - half
            cell.shapes(layer["metal1"]).insert(
                db.Box(x - box.left + tie.left, floor, x - box.left + tie.right, y - box.bottom + tie.bottom))
        label = rail_label(device.body_net)
        cell.shapes(layer["rail_label"]).insert(db.Text(label, (outer.left + outer.right) // 2, outer.bottom + half))
        self.rails.append({"cell": cell.name, "model": device.model, "units": device.m, "body_net": device.body_net,
                           "label": label, "ring": "p-substrate" if nmos else "n-well", "bbox_um": box_um(outer)})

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
        y0 = top.bbox().top + to_dbu(BLOCK_GAP[1]) if top.child_instances() else 0
        size = (to_dbu(PAD[0]), to_dbu(PAD[1]))
        metal, label = self.layout.layer(*PAD_LAYER), self.layout.layer(*LABEL_LAYER)
        self.pin_boxes = []
        for index, name in enumerate(pins):
            x0 = to_dbu(index * PAD_PITCH)
            box = self.db.Box(x0, y0, x0 + size[0], y0 + size[1])
            top.shapes(metal).insert(box)
            top.shapes(label).insert(self.db.Text(name, box.center().x, box.center().y))
            self.pin_boxes.append((name, box))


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
    rails: dict[str, dict] = {}
    for row in builder.rails:
        summary = rails.setdefault(row["label"], {"body_net": row["body_net"], "cells": 0, "units": 0})
        summary["cells"] += 1
        summary["units"] += row["units"]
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
        "body_rails": {
            "issue": 115,
            "label_layer": list(LAYERS["rail_label"]),
            "labels": ("the body net as layout/lvs/reference.spice names it (design/charge_pump.spice, every "
                       "subcircuit's formal ports bound at its call site and internal nodes qualified by the "
                       "instance path), in upper case so klt keeps the rail islands internal under top_cell_pins"),
            "ring": {
                "nmos": "P+ diffusion in the p-substrate, Pplus, one contact row, Metal1",
                "pmos": "N+ diffusion inside one solid Nwell over ring and array, Nplus, one contact row, Metal1",
                "layers": {"nmos": [list(LAYERS[name]) for name in ("comp", "pplus", "contact", "metal1")],
                           "pmos": [list(LAYERS[name]) for name in ("nwell", "comp", "nplus", "contact", "metal1")]},
                "gap_um": RING_GAP,
                "width_um": RING_WIDTH,
                "contact_um": RING_CONTACT,
                "contact_pitch_um": RING_CONTACT_PITCH,
                "implant_enclosure_um": RING_IMPLANT_ENC,
                "nwell_enclosure_um": NWELL_ENC,
                "strap": "every unit's own bulk tie is strapped on Metal1 down its column to the ring; the label sits on the ring's Metal1",
            },
            "tap_distance": {"bound_um": TAP_DISTANCE_UM, "source": TAP_DISTANCE_SOURCE},
            "rails": rails,
            "cells": builder.rails,
            "pnp_ties": builder.pnp_ties,
            "pnp_placeholders": sorted(PNP_TIE_LABELS),
            "checks": ("layout/taps/report.json (#115): klt ring-check on every ring's diffusion and Metal1, and "
                       "klt tap-distance at the DF.13/DF.14 bounds counting only taps wired to a rail"),
        },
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
            "connectivity": ("body rails only (#115): every MOS device cell carries a guard ring of its body's doping "
                             "(P+ in the p-substrate for NMOS, N+ in one solid Nwell for PMOS) strapped on Metal1 to "
                             "every unit's own bulk tie and labelled on Metal1/LABEL (34/10) with its body net from "
                             "design/charge_pump.spice (NMOS: VSS; PMOS: VDD, VOUT, XCORE.VR); the PNP collector and "
                             "base rings are relabelled with their design nets. Nothing else is drawn between devices: "
                             "no signal interconnect, no fill, and the rails are not routed to the interface pads or "
                             "to each other across cells (#113)"),
            "drc": "not run on this stream (#55)",
            "lvs": ("mismatch on this stream (#56): nothing is routed, so the compare against the design netlist "
                    "(layout/lvs/report.json) matches no device; every body resolves to a named rail "
                    "(body_verification: verified) and no connectivity is claimed beyond that"),
            "wells": ("klt ring-check on every guard ring (diffusion and Metal1) and klt tap-distance at the "
                      "DF.13/DF.14 bounds pass on this stream (layout/taps/report.json, #115)"),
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
