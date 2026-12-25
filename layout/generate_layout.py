"""Generate layout/charge_pump.gds, the placed and routed layout of the selected charge pump (#54, #116, #117).

Reads design/charge_pump.spice (the #53 design), flattens its on-die
``charge_pump`` subcircuit to the devices that are drawn, and places one pinned
GF180D PCell per unit device in a hierarchy that mirrors the netlist: every
subcircuit instance is a cell (``CHARGE_PUMP`` -> ``XCORE`` -> ``XCORE_XREF``
-> ``XCORE_XREF_XCTL`` ...), every device instance is a cell of ``m`` unit
PCells, and one unit geometry is shared by every device of the same model and
size. The top cell carries the five interface pins as MET5 pads with labels on
the PDK's Metal5/LABEL layer, wired down through continuous metal and vias to
the top-cell routing.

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
- every cell below the top is routed inside itself (#116): the ``m`` units of a
  device cell are wired in parallel per terminal, and every subcircuit cell
  draws each net of its subcircuit between the pins of its children and exposes
  its ports as labelled pins on its own boundary (``Builder.route``). Each pin
  is labelled with the design's flattened net it connects to, so a net carries
  one name at every level. ``CHARGE_PUMP`` routes the inter-tile nets between
  ``XCORE``, ``XCA``, ``XCB`` and ``XCO`` and connects the five interface nets
  up to their labelled Metal5 pads (``Builder.route_pads``, #117). A contacted
  guard ring surrounds each MOS array and joins its routed body rail (#115).
- every placement origin sits on the 0.005 um manufacturing grid and the
  cells are spaced by ``UNIT_GAP``/``CELL_GAP``/``BLOCK_GAP`` (um, converted
  to database units); the generator refuses a stream with an off-grid vertex
  or an off-grid instance origin (#55). DRC (#55) runs on the stream
  (layout/run_drc.py; the evidence is layout/reports/drc.json).
- ``nfet_10v0_asym`` is not used (CLAUDE.md); the generator refuses it.

Exit codes: 0 written or verified; 2 a committed file is missing; 3 drift
(a committed file differs from a fresh generation) or a layout toolchain drift
(layout/toolchain.json, checked before anything is drawn).
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import heapq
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

#: Spacing (um) between unit devices of one device cell and between the child
#: cells of a subcircuit cell. The y gap is the routing channel above a row: it
#: is never smaller than these values and grows with the number of nets a cell
#: routes (``channel``).
UNIT_GAP = 1.0
MIM_GAP = 1.2
FLY_NETS = {"cfa", "cfb", "cfa_clk", "cfb_clk"}
BANK_SYMBOL = {"XCA": "A", "XCB": "B", "XCO": "O"}
CELL_GAP = (2.0, 8.0)
BLOCK_GAP = (2.0, 2.0)
UNITS_PER_ROW = 20
PAD = (20.0, 20.0)
PAD_PITCH = 40.0
PAD_LAYER = (81, 0)       # Metal5
LABEL_LAYER = (81, 10)    # Metal5/LABEL: the top cell's interface pads
#: The gf180mcu manufacturing grid (dbu): every vertex the stream places must
#: sit on it (the deck's *.ongrid.1 rules, #55). The PCells are drawn on it, so
#: it holds as soon as every placement origin does.
GRID = 5
#: The intra-cell routing stack (gf180mcuD layer numbers from the PDK's gf180mcu.lyp).
METAL1, VIA1, METAL2, VIA2, METAL3, VIA3, METAL4, VIA4, METAL5 = (34, 0), (35, 0), (36, 0), (38, 0), (42, 0), (40, 0), (46, 0), (41, 0), (81, 0)
PIN_LABEL_LAYER = (34, 10)  # Metal1/LABEL: every cell's boundary pins (the gf180mcu LVS deck's label layer)
COMP, POLY2, CONTACT, NPLUS, PPLUS = (22, 0), (30, 0), (33, 0), (32, 0), (31, 0)
NWELL = (21, 0)
SAB = (49, 0)
#: SB.13, the minimum salicide-block area (um2) of the PDK's sab.rb. The poly
#: resistor PCell draws less than this on a short resistor (#384).
SAB_MIN_AREA = 2.0
#: Guard-ring dimensions (um). CO.1 specifies a 0.22 cut. Keeping the CO.2b
#: array spacing of 0.28 even for a single row gives a minimum pitch of 0.50.
RING_GAP, RING_WIDTH, IMPLANT_ENC = 1.0, 0.60, 0.16
CONTACT_SIZE, CONTACT_MIN_PITCH = 0.22, 0.50
#: Wire width, wire pitch and via cut side (um) of the routing stack: the deck's
#: gf180mcu rules are 0.28 for Metal2..Metal5 width and space and 0.26 for a via.
WIRE, PITCH, VIA = 0.4, 0.8, 0.26
#: A cell's boundary pin is a Metal1 pad of this side, labelled at its centre; at the wire pitch
#: it keeps 0.3 um to its neighbour.
PIN = 0.5
#: Clear space between the leftmost spine and the children, and between a channel's
#: first/last trunk and the row it routes (um).
CLEAR, MARGIN = 1.0, 0.6

# model -> (kind, PCell function, PCell-specific arguments)
MODELS = {
    "nfet_10v0_asym": ("ldmos", "draw_nfet_10v0_asym"),
    "pfet_10v0_asym": ("ldmos", "draw_pfet_10v0_asym"),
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
#: The terminals of each device kind, in the order the netlist card names their nets
#: (``xm d g s b ...``, ``xc a b ...``, ``xr a b vss``, ``xq c b e``) and the order
#: the gf180mcu LVS deck's extracted device classes carry them.
TERMINALS = {"ldmos": ("D", "G", "S", "B"), "mos": ("D", "G", "S", "B"), "mim": ("A", "B"), "res": ("A", "B", "W"), "pnp": ("C", "B", "E")}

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


class Nets(dict):
    """A subcircuit instance's formal net name -> the flattened net it is bound to.

    A name the call site does not bind is internal to the instance, so the
    flattened net is the name qualified by the instance's path.
    """

    def __init__(self, prefix: str):
        super().__init__()
        self.prefix = prefix

    def __missing__(self, name: str) -> str:
        return f"{self.prefix}{name}" if self.prefix else name


@dataclass(frozen=True)
class Device:
    """One drawn primitive instance: ``m`` unit devices of one model and size."""

    path: str      # "xcore.xref.xctl.xp1.xm"
    model: str
    width: float   # MOS width; MIM c_width; resistor r_width (um); 0 for the PNP
    length: float  # MOS length; MIM c_length; resistor r_length (um); 0 for the PNP
    m: int
    nets: tuple[str, ...] = ()  # the flattened net of each terminal, in ``TERMINALS`` order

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
    nets: tuple[str, ...] = ()  # the flattened net of each port, in the subcircuit's port order

    @property
    def cell_name(self) -> str:
        return self.model.upper() if not self.path else self.path.replace(".", "_").upper()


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


def flatten(text: str, top: str = TOP_SUBCKT, *, allow_ldmos: bool = False):
    """Resolve ``top`` to ``(node tree, devices in netlist order, its pins, undrawn lines)``.

    Every node and device also records the flattened net of each of its ports
    or terminals (``Node.nets``, ``Device.nets``): the nets at its call site,
    bound through the calling subcircuits the way the LVS reference binds them.
    """
    lines, ports, params, undrawn = parse(text)
    if top not in lines:
        raise DesignError(f"no .subckt {top} in the netlist")
    devices: list[Device] = []

    def walk(path: str, model: str, scope: dict, nets: Nets) -> Node:
        node = Node(path, model)
        scope = {**{k: evaluate(v, {}) for k, v in params[model].items()}, **scope}
        for inst in lines[model]:
            sub_path = f"{path}.{inst.name}" if path else inst.name
            actual = tuple(nets[net] for net in inst.nets)
            if inst.model in lines:
                if len(inst.nets) != len(ports[inst.model]):
                    raise DesignError(
                        f"{sub_path}: {len(inst.nets)} nets for {len(ports[inst.model])} ports of {inst.model}")
                bound = Nets(f"{sub_path}.")
                bound.update({formal: net for formal, net in zip(ports[inst.model], actual, strict=True)})
                sub = walk(sub_path, inst.model, {k: evaluate(v, scope) for k, v in inst.params.items()}, bound)
                sub.nets = actual
                node.subs.append(sub)
                continue
            if inst.model in REFUSED_MODELS and not allow_ldmos:
                raise DesignError(f"{inst.model} on {sub_path} is refused: it needs a decision record (CLAUDE.md)")
            if inst.model not in MODELS:
                raise DesignError(f"unclassified device {inst.model} on {sub_path}")
            if len(inst.nets) != len(TERMINALS[MODELS[inst.model][0]]):
                raise DesignError(f"{sub_path}: {len(inst.nets)} nets for the {len(TERMINALS[MODELS[inst.model][0]])} "
                                  f"terminals of {inst.model}")
            given = {k: evaluate(v, scope) for k, v in inst.params.items()}
            kind, _, *extra = MODELS[inst.model]
            if kind in ("mos", "ldmos"):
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
            device = Device(sub_path, inst.model, width, length, int(m), actual)
            node.devices.append(device)
            devices.append(device)
        return node

    root = walk("", top, {}, Nets(""))
    root.nets = tuple(ports[top])
    return root, devices, ports[top], undrawn


def label_of(net: str) -> str:
    """The pin label of a flattened net: ``.`` becomes ``_``, the spelling klt writes LVS net names in."""
    return net.replace(".", "_")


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


def spaced(first: int, last: int, min_pitch: int) -> list[int]:
    """Distribute contact centres between grid-aligned endpoints using a grid-aligned minimum pitch (dbu)."""
    span = last - first
    intervals = span // min_pitch
    if not intervals:
        return [on_grid((first + last) // 2)]
    return [first + (span // GRID * i // intervals) * GRID for i in range(intervals + 1)]


def gap_dbu(gap: tuple[float, float]) -> tuple[int, int]:
    """An (x, y) gap in um as database units on the manufacturing grid."""
    return on_grid(to_dbu(gap[0])), on_grid(to_dbu(gap[1]))


def channel(nets: int) -> int:
    """Height (dbu) of a routing channel that carries one trunk per net."""
    return 2 * to_dbu(MARGIN) + nets * to_dbu(PITCH)


def box_um(box) -> list[float]:
    return [um(box.left), um(box.bottom), um(box.width()), um(box.height())]


@dataclass
class Pin:
    """A cell's boundary pin: where the next level lands a via, and what it connects to."""

    name: str   # the subcircuit's port, or the device terminal
    net: str    # the flattened net
    x: int
    y: int

    @property
    def label(self) -> str:
        return label_of(self.net)


@dataclass
class Placed:
    """A child cell placed in its parent: its transform and its pins in its own coordinates."""

    name: str
    cell: object
    trans: object
    pins: list[tuple[str, int, int]]


@dataclass
class Row:
    """One routing row. A child spanning earlier rows can extend below its nominal bottom."""

    bottom: int
    top: int
    items: list[Placed]


def pack(db, children: dict[str, object], pins: dict[str, list[Pin]], gap: tuple[int, int], rotated: set[str] = frozenset(),
         square: bool = False) -> list[Row]:
    """Place ``children`` (cell name -> Cell) in rows no wider than the widest placed child.

    Children are visited tallest first, so each row's height is fixed by its
    first item; rows grow upward and the first row sits on y = 0. A child in
    ``rotated`` is turned 90 degrees, so the tall cells lie flat; such a child
    is built with its pins on its right edge, which the turn puts on top, where
    the routing channel above the row reaches the pins of every child. With
    ``square`` (used for a top cell without a prescribed floorplan) the row width is
    chosen among the widths a row of the first k children would need: the one
    whose packing has the shortest long side, then the smallest area.
    """
    items = []
    for name, child in sorted(children.items()):
        box = child.bbox()
        turn = name in rotated
        items.append((name, child, box, (box.height(), box.width()) if turn else (box.width(), box.height()), turn))
    items.sort(key=lambda item: (-item[3][1], -item[3][0], item[0]))
    widths = [max(item[3][0] for item in items)]
    if square:
        widths = sorted({sum(item[3][0] for item in items[:k]) + (k - 1) * gap[0] for k in range(1, len(items) + 1)})
    best = None
    for width in widths:
        rows = shelves(db, items, pins, gap, width)
        key = (max(width, rows[-1].top), width * rows[-1].top)
        if best is None or key < best[0]:
            best = (key, rows)
    return best[1]


def shelves(db, items: list, pins: dict[str, list[Pin]], gap: tuple[int, int], width: int) -> list[Row]:
    """Fill rows no wider than ``width`` with ``items`` in the given order (next fit)."""
    rows: list[Row] = []
    current: list[Placed] = []
    x = y = height = 0
    for name, child, box, size, turn in items:
        if current and x + size[0] > width:
            rows.append(Row(y, y + height, current))
            x = 0
            y = on_grid(y + height + gap[1])
            current, height = [], 0
        trans = place_trans(db, box, x, y, turn)
        current.append(Placed(name, child, trans, [(pin.net, pin.x, pin.y) for pin in pins.get(name, [])]))
        x = on_grid(x + size[0] + gap[0])
        height = max(height, size[1])
    if current:
        rows.append(Row(y, y + height, current))
    return rows


def place_trans(db, box, x: int, y: int, rotate: bool):
    """Transform placing ``box``'s lower-left (after an optional R90) at ``(x, y)``."""
    if rotate:  # R90 maps (px, py) to (-py, px)
        return db.Trans(db.Trans.R90, x + box.top, y - box.left)
    return db.Trans(x - box.left, y - box.bottom)


def floorplan_rows(db, plan, children, pins, rotated, gap) -> list[Row]:
    """Reserve a channel above each row. A spanning child sits to the right
    of every earlier row it crosses, beyond both its devices and its trunks.
    """
    names = [name for row in plan["rows"] for name in row]
    overrides = set(plan["span"]) | set(plan["rotate"])
    if sorted(names) != sorted(children) or overrides.difference(names) or not all(plan["rows"]):
        raise DesignError(f"floorplan and children disagree: {names}, expected {sorted(children)}")
    rows: list[Row] = []
    widths: list[int] = []
    gx, gy = gap
    for index, names in enumerate(plan["rows"]):
        bottom = on_grid(rows[-1].top + gy) if rows else 0
        row = Row(bottom, bottom, [])
        right = 0
        for name in names:
            child = children[name]
            box = child.bbox()
            turn = child.name in rotated
            width, height = (box.height(), box.width()) if turn else (box.width(), box.height())
            span = plan["span"].get(name, 1)
            if not 1 <= span <= index + 1:
                raise DesignError(f"{child.name}: invalid row span {span} at row {index + 1}")
            first = index + 1 - span
            x = on_grid(right + gx) if row.items else 0
            if first < index:
                x = max(x, on_grid(max(widths[first:]) + gx))
            y = rows[first].bottom if first < index else bottom
            trans = place_trans(db, box, x, y, turn)
            row.items.append(Placed(child.name, child, trans, [(p.net, p.x, p.y) for p in pins[child.name]]))
            right = x + width
            row.top = max(row.top, y + height)
        rows.append(row)
        widths.append(right)
    return rows


class Builder:
    """Build the GDS hierarchy of a flattened design from the PDK's PCells, and route it cell by cell."""

    def __init__(self, pdk: Path, ports: dict[str, tuple[str, ...]], *, floorplan=None):
        import klayout.db as db  # noqa: PLC0415

        self.db = db
        self.ports = ports  # subcircuit -> its formal port names, in order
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
        self.unit_pins: dict[str, dict[str, tuple[int, int]]] = {}  # unit cell -> terminal -> where a via lands (dbu)
        self.cell_pins: dict[str, list[Pin]] = {}  # every routed cell's boundary pins, in port order
        self.cell_nets: dict[str, list[str]] = {}
        self.top_pins: list[Pin] = []  # top cell's routed interface spines, wired to the Metal5 pads
        self.rotated: set[str] = set()  # cells built with their pins on the right edge, placed turned 90 degrees
        self.floorplan = json.loads((HERE / "floorplan.json").read_text()) if floorplan is None else floorplan
        self.planned_rotation = {
            f"{parent}_{name}": name in plan["rotate"]
            for parent, plan in self.floorplan.items() if parent != TOP_CELL for row in plan["rows"] for name in row
        }
        if TOP_CELL in self.floorplan:
            self.planned_rotation["XCORE"] = True
        self.pin_boxes: list = []

    def cell(self, name: str):
        return self.layout.cell(name)

    def layer(self, spec: tuple[int, int]):
        return self.layout.layer(*spec)

    # -- unit cells ---------------------------------------------------------

    def unit(self, device: Device) -> str:
        """The shared unit cell for ``device``'s model and size, drawn once.

        The unit cell is named after the design's ``W``/``L`` (``Device.width``
        / ``Device.length``: for a resistor ``r_width`` / ``r_length``), and
        ``record.json`` ``params`` is the PCell parameter dictionary as the PDK
        declares it. The two axes agree for the MOS and MIM PCells (``l`` is the
        length, ``w`` the width) but not for the resistor PCell:
        ``klayout_api_cells/res.py`` declares ``l`` as "Width" and ``w`` as
        "Length" for every resistor class, so a resistor is drawn with
        ``(l, w) = (r_width, r_length)`` and its current path, ``r_length``,
        lies along x (#130).

        Each terminal gets a landing where the device cell's via goes
        (``self.unit_pins``): the MOS gate, which the PCell leaves as bare
        poly, gets a poly pad, a contact and a Metal1 lead out of the unit;
        the MIM bottom plate gets distributed Via4 contacts to its Metal5 pickup. The BJT PCell's own pin labels
        (``I1_default_B/C/E``) are removed: they would merge with the generator's
        net labels on the LVS deck's label layer.
        """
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
            params = {"l": device.width, "w": device.length, "deepnwell": False, "pcmpgr": False, "volt": extra[0]}
            cell = self.draw[function](self.layout, device.width, device.length, *extra, False, False)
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
        self.unit_pins[name] = getattr(self, f"_land_{kind}")(cell, device.model)
        self.units[key] = name
        self.unit_info[name] = {"cell": name, "model": device.model, "pcell": function, "params": params}
        return name

    def _boxes(self, cell, spec: tuple[int, int]) -> list:
        return [s.box for s in cell.shapes(self.layer(spec)).each() if s.is_box()]

    def _region(self, cell, spec: tuple[int, int]):
        region = self.db.Region()
        for s in cell.shapes(self.layer(spec)).each():
            if s.is_box():
                region.insert(s.box)
            elif s.is_polygon():
                region.insert(s.polygon)
        return region.merged()

    def _put(self, cell, spec: tuple[int, int], shape) -> None:
        cell.shapes(self.layer(spec)).insert(shape)

    def _via(self, cell, spec: tuple[int, int], x: int, y: int) -> None:
        side = to_dbu(VIA) // 2
        self._put(cell, spec, self.db.Box(x - side, y - side, x + side, y + side))

    def _land_mos(self, cell, model: str) -> dict[str, tuple[int, int]]:
        """The D/G/S/B landings of a MOS unit: source, drain and bulk tie on the PCell's own Metal1, the gate on a lead."""
        db = self.db
        metal = self._boxes(cell, METAL1)
        tie = self._region(cell, PPLUS if model.startswith("nfet") else NPLUS)
        bulk = [box for box in metal if not (db.Region(box) & tie).is_empty()]
        if len(metal) != 3 or len(bulk) != 1:
            raise DesignError(f"{cell.name}: expected one bulk tie and two source/drain Metal1 pads, found {len(metal)}")
        source, drain = sorted((box for box in metal if box not in bulk), key=lambda box: box.center().x)
        gate = self._region(cell, POLY2).bbox()
        top = self._region(cell, COMP).bbox().top
        cx = (gate.left + gate.right) // 2
        # Gate landing at the top end of the gate poly: a poly pad over the gate's extension, a contact, and a
        # Metal1 lead running right above the diffusion to a pin pad clear of the drain stub.
        self._put(cell, POLY2, db.Box(min(gate.left, cx - 300), top + 130, max(gate.right, cx + 300), top + 640))
        self._put(cell, CONTACT, db.Box(cx - 110, top + 350, cx + 110, top + 570))
        gx = drain.center().x + 700
        self._put(cell, METAL1, db.Box(cx - 210, top + 300, gx + 300, top + 750))
        self._put(cell, METAL1, db.Box(gx - 300, top + 240, gx + 300, top + 840))
        y = top - 200
        return {"D": (drain.center().x, y), "G": (gx, top + 540), "S": (source.center().x, y), "B": (bulk[0].center().x, y)}

    def _land_mim(self, cell, model: str) -> dict[str, tuple[int, int]]:
        """Contact each separate bottom plate through Via4 beyond FuseTop. Both terminals leave on Metal5."""
        db = self.db
        (top,) = self._boxes(cell, METAL5)
        x, y = top.center().x, top.top + 1660
        self._put(cell, METAL4, db.Box(top.left, top.top, top.right, y + 320))
        # The open section in the strap admits an orthogonal top-plate bridge.
        crossing = top.left + 3 * top.width() // 4
        segments = ((top.left, crossing - 1750), (crossing + 1750, top.right)) if top.width() >= 16000 else ((top.left, top.right),)
        for left, right in segments:
            self._put(cell, METAL5, db.Box(left, y - 400, right, y + 400))
            for cx in spaced(left + 400, right - 400, to_dbu(2)):
                self._via(cell, VIA4, cx, y)
        return {"A": (x, y), "B": (x, top.center().y)}

    def _land_res(self, cell, model: str) -> dict[str, tuple[int, int]]:
        """The two contacted ends (A left, B right) and the body contact (W) of a poly resistor on its own Metal1."""
        comp = self._region(cell, COMP)
        metal = self._boxes(cell, METAL1)
        body = [box for box in metal if not (self.db.Region(box) & comp).is_empty()]
        if len(metal) != 3 or len(body) != 1:
            raise DesignError(f"{cell.name}: expected one body contact and two end contacts, found {len(metal)}")
        left, right = sorted((box for box in metal if box not in body), key=lambda box: box.center().x)

        def mid(box):
            return (box.center().x, box.center().y)

        self._widen_sab(cell)
        return {"A": mid(left), "B": mid(right), "W": mid(body[0])}

    def _widen_sab(self, cell) -> None:
        """Bring a short resistor's salicide block up to SB.13, the minimum area.

        The block grows across the resistor (y) only: its x extent bounds the
        unsalicided current path, so the resistor's length and width stay.
        """
        region = self._region(cell, SAB)
        if region.count() != 1 or region.area() != region.bbox().area():
            raise DesignError(f"{cell.name}: expected one rectangular salicide block, found {region}")
        box = region.bbox()
        area = to_dbu(to_dbu(SAB_MIN_AREA))
        if box.area() >= area:
            return
        half = math.ceil(area / box.width() / (2 * GRID)) * GRID
        y = box.center().y
        self._put(cell, SAB, self.db.Box(box.left, y - half, box.right, y + half))

    def _land_pnp(self, cell, model: str) -> dict[str, tuple[int, int]]:
        """The collector, base and emitter of the BJT, at the PCell's own B/C/E annotations.

        The PCell also writes ``I1_default_*`` texts on Metal1/LABEL; they are removed here because the
        generator's own pin labels name the nets, and KLayout merges differently-named labels on one net.
        """
        cell.shapes(self.layer(PIN_LABEL_LAYER)).clear()
        texts = [(s.text.string, s.text.x, s.text.y) for s in cell.shapes(self.layer(METAL1)).each() if s.is_text()]
        emitters = [(x, y) for tag, x, y in texts if tag == "E"]
        bases = [(x, y) for tag, x, y in texts if tag == "B"]
        collectors = [(x, y) for tag, x, y in texts if tag == "C"]
        if len(emitters) != 1 or len(bases) != 4 or len(collectors) != 4:
            raise DesignError(f"{cell.name}: expected the PCell's E, B and C annotations, found {texts}")
        # The PCell puts B and C on each of four sides; the right-hand B and the left-hand C leave the
        # three stubs at well-separated x positions.
        return {"C": min(collectors), "B": max(bases), "E": emitters[0]}

    # -- cells --------------------------------------------------------------
    def oriented(self, name: str, build) -> str:
        """Use the parent's planned orientation or turn a tall cell for the default shelf packer.

        A cell built for the turn carries its pins on its right edge, which the
        90-degree turn of ``pack`` puts on top, where the parent's channel
        reaches them like those of any upright child.
        """
        if name in self.planned_rotation:
            turn = self.planned_rotation[name]
            if turn:
                self.rotated.add(name)
            build("right" if turn else "top")
            return name
        build("top")
        box = self.cell(name).bbox()
        if box.height() > box.width():
            self.layout.delete_cell(self.cell(name).cell_index())
            build("right")
            self.rotated.add(name)
        return name

    def guard_ring(self, cell, nmos: bool, bulk) -> None:
        """Surround the placed MOS units and join the ring to their routed B conductor."""
        db = self.db
        inner = cell.bbox().enlarged(to_dbu(RING_GAP))
        width, enc = to_dbu(RING_WIDTH), to_dbu(IMPLANT_ENC)
        outer = inner.enlarged(width)
        ring = db.Region(outer) - db.Region(inner)
        self._put(cell, COMP, ring)
        self._put(cell, METAL1, ring)
        self._put(cell, PPLUS if nmos else NPLUS,
                  db.Region(outer.enlarged(enc)) - db.Region(inner.enlarged(-enc)))
        if not nmos:
            self._put(cell, NWELL, outer.enlarged(2 * enc))

        # Share corner contacts between the horizontal and vertical rows.
        centres = outer.enlarged(-width // 2)
        pitch, half_cut = to_dbu(CONTACT_MIN_PITCH), to_dbu(CONTACT_SIZE) // 2
        xs = spaced(centres.left, centres.right, pitch)
        ys = spaced(centres.bottom, centres.top, pitch)
        def contact(x: int, y: int) -> None:
            self._put(cell, CONTACT, db.Box(x - half_cut, y - half_cut, x + half_cut, y + half_cut))

        for y in (centres.bottom, centres.top):
            for x in xs:
                contact(x, y)
        for x in (centres.left, centres.right):
            for y in ys[1:-1]:
                contact(x, y)

        # B is the leftmost Metal1 landing of the first unit. Its existing
        # Via1 and the device's B bus carry this strap to every unit and port.
        half_wire = to_dbu(WIRE) // 2
        self._put(cell, METAL1, db.Box(centres.left, bulk.y - half_wire, bulk.x, bulk.y + half_wire))

    def bank_pin(self, cell, term, net, x, y, px, py):
        """Drop both bank terminals through four cuts per layer and expose a labeled boundary pad."""
        box = self.db.Box
        for spec in (METAL5, METAL4, METAL3, METAL2, METAL1):
            self._put(cell, spec, box(x - 600, y - 600, x + 600, y + 600))
        for vx in (x - 300, x + 300):
            for vy in (y - 300, y + 300):
                for spec in (VIA4, VIA3, VIA2, VIA1):
                    self._via(cell, spec, vx, vy)
        self._put(cell, METAL1, box(min(x, px) - 250, min(y, py) - 250, max(x, px) + 250, max(y, py) + 250))
        self._put(cell, METAL1, box(px - 250, py - 250, px + 250, py + 250))
        cell.shapes(self.layer(PIN_LABEL_LAYER)).insert(self.db.Text(label_of(net), px, py))
        return Pin(term, net, px, py)

    def tiled_bank(self, device, unit, symbol):
        """Join the top plates through adjacent sites and the bottom-plate taps through the intervening gutters."""
        db = self.db
        plan = self.floorplan[TOP_CELL]["slots"]
        if not plan or any(len(row) != len(plan[0]) or set(row) - set(".ABO") for row in plan):
            raise DesignError("capacitor site rows must have equal width and use only A, B, O and .")
        sites = {(x, y) for y, row in enumerate(plan) for x, slot in enumerate(row) if slot == symbol}
        if len(sites) != device.m:
            raise DesignError(f"{device.cell_name}: expected {device.m} capacitor sites, found {len(sites)}")
        cell = self.layout.create_cell(device.cell_name)
        (top,) = self._boxes(unit, (75, 0))  # FuseTop defines the active plate.
        width, height = top.width(), top.height()
        dx, dy = (size + to_dbu(MIM_GAP) for size in (unit.bbox().width(), unit.bbox().height()))
        run_y = self.unit_pins[unit.name]["A"][1]
        boundaries = {i for row in plan for i in range(1, len(row)) if row[i - 1] != row[i] and "." not in row[i-1:i+1]}
        xs = [i * dx + 800 * sum(j <= i for j in boundaries) for i in range(len(plan[0]))]
        last_fly_row = max(i for i, row in enumerate(plan) if "A" in row or "B" in row)
        ys = [i * dy + (4000 if i > last_fly_row else 0) for i in range(len(plan))]
        for x, y in sorted(sites):
            cell.insert(db.CellInstArray(unit.cell_index(), db.Trans(xs[x], ys[y])))

        def line(a, b, half):
            if a[0] != b[0] and a[1] != b[1]:
                raise DesignError(f"non-Manhattan capacitor connection {a} to {b}")
            self._put(cell, METAL5, db.Box(min(a[0], b[0]) - half, min(a[1], b[1]) - half,
                                           max(a[0], b[0]) + half, max(a[1], b[1]) + half))

        flying = symbol in ("A", "B")
        root_row = last_fly_row if flying else 0
        roots = sorted(x for x, y in sites if y == root_row)
        if not roots:
            raise DesignError(f"{cell.name}: no capacitor site faces its access channel")
        root = (roots[len(roots) // 2], root_row)
        seen = {root}
        queue = [root]
        crossings = {(root, (root[0], root_row + (1 if flying else -1)))}
        for x, y in queue:
            for u, v in ((x - 1, y), (x + 1, y), (x, y + 1), (x, y - 1)):
                if (u, v) not in sites or (u, v) in seen:
                    continue
                seen.add((u, v))
                queue.append((u, v))
                crossings.update([((x, y), (u, v)), ((u, v), (x, y))])
                if v == y:
                    bx, by = xs[min(x, u)] + width, ys[y] + height // 2
                    line((bx, by), (xs[max(x, u)], by), 1000)
                else:
                    bx, by = xs[x] + width * 3 // 4, ys[min(y, v)] + height
                    line((bx, by), (bx, ys[max(y, v)]), 1000)
        if seen != sites:
            raise DesignError(f"disconnected capacitor sites in {cell.name}")

        # A top-plate bridge interrupts exactly one gutter. Trace the bottom-plate net around
        # those bridges, keeping only paths from actual plate contacts to the bank terminal.
        graph = {}
        def link(a, b):
            graph.setdefault(a, []).append(b)
            graph.setdefault(b, []).append(a)

        def corners(x, y):
            l = (xs[x - 1] + width + xs[x]) // 2 if (x - 1, y) in sites else xs[x] - 900
            r = (xs[x] + width + xs[x + 1]) // 2 if (x + 1, y) in sites else xs[x] + width + 900
            b, t = ys[y] - 900, ys[y] + run_y
            return [(l, b), (r, b), (r, t), (l, t)]

        taps = []
        plate_links = set()
        for x, y in sorted(sites):
            sw, se, ne, nw = corners(x, y)
            taps.append(nw)
            line(nw, (xs[x] + 500, nw[1]), 250)
            line(ne, (xs[x] + width - 500, ne[1]), 250)
            # Both pickups are connected by the broad Metal4 plate below the bridge.
            link(nw, ne)
            plate_links.update(((nw, ne), (ne, nw)))
            for a, b, neighbor in ((sw, se, (x, y - 1)), (se, ne, (x + 1, y)),
                                   (ne, nw, (x, y + 1)), (nw, sw, (x - 1, y))):
                if ((x, y), neighbor) not in crossings:
                    link(a, b)
            if (x + 1, y) in sites:
                other = corners(x + 1, y)
                link(se, other[0])
                link(ne, other[3])
            if (x, y + 1) in sites:
                other = corners(x, y + 1)
                link(nw, other[0])
                link(ne, other[1])
        start = corners(*root)[3 if flying else 0]
        pending = [(0, start)]
        distance, parent = {start: 0}, {}
        while pending:
            length, point = heapq.heappop(pending)
            if distance[point] != length:
                continue
            for neighbor in graph[point]:
                cost = length + (1000 if (point, neighbor) in plate_links else
                                 abs(neighbor[0] - point[0]) + abs(neighbor[1] - point[1]))
                if cost < distance.get(neighbor, math.inf):
                    distance[neighbor] = cost
                    parent[neighbor] = point
                    heapq.heappush(pending, (cost, neighbor))
        wired = {start}
        for point in taps:
            while point not in wired:
                if point not in parent:
                    raise DesignError(f"{cell.name}: unreachable bottom plate at {point}")
                other = parent[point]
                if (point, other) not in plate_links:
                    corner = (other[0], point[1])
                    line(point, corner, 250)
                    line(corner, other, 250)
                wired.add(point)
                point = other
        pins = []
        for term, net, (px, py) in zip(("A", "B"), device.nets,
                                         (start, (xs[root[0]] + width * 3 // 4, ys[root_row] + (height if flying else 0))), strict=True):
            y = ys[root_row] + height + 4500 if flying else -3000
            line((px, py), (px, y), 350)
            pins.append(self.bank_pin(cell, term, net, px, y, px, y + (1450 if flying else -1450)))
        self.cell_pins[cell.name] = pins
        self.cell_nets[cell.name] = sorted(set(device.nets))
        return cell.name

    def capacitor_bank(self, device: Device, unit, terms) -> str:
        """Two interdigitated Metal5 buses collect the rows. Only the bank ports descend to Metal1."""
        db = self.db
        box = unit.bbox()
        columns = math.ceil(math.sqrt(device.m))
        dx, dy = (on_grid(size + to_dbu(MIM_GAP)) for size in (box.width(), box.height()))

        def build(edge: str) -> None:
            cell = self.layout.create_cell(device.cell_name)
            rows = []
            for start in range(0, device.m, columns):
                count = min(columns, device.m - start)
                y = start // columns * dy - box.bottom
                for column in range(count):
                    cell.insert(db.CellInstArray(unit.cell_index(), db.Trans(column * dx - box.left, y)))
                rows.append((y, (count - 1) * dx - box.left))
            left, right = -2200, cell.bbox().right + 2200
            for y, last in rows:
                ax, ay = terms["A"]
                bx, by = terms["B"]
                self._put(cell, METAL5, db.Box(left - 500, y + ay - 400, last + ax, y + ay + 400))
                self._put(cell, METAL5, db.Box(bx - box.left, y + by - 1000, right + 500, y + by + 1000))
            top = cell.bbox().top + 2000
            pins = []
            for term, net, spine in zip(("A", "B"), device.nets, (left, right), strict=True):
                first = rows[0][0] + terms[term][1]
                last = top if edge == "top" or term == "A" else rows[-1][0] + terms[term][1]
                self._put(cell, METAL5, db.Box(spine - 500, first - 400, spine + 500, last + 500))
                x, y = (spine, last) if edge == "top" else (right + 2000, last)
                if edge == "right":
                    self._put(cell, METAL5, db.Box(spine - 500, y - 500, x + 500, y + 500))
                px, py = (x, y + 1450) if edge == "top" else (x + 1450, y)
                pins.append(self.bank_pin(cell, term, net, x, y, px, py))
            self.cell_pins[cell.name] = pins
            self.cell_nets[cell.name] = sorted(set(device.nets))

        return self.oriented(device.cell_name, build)

    def device_cell(self, device: Device) -> str:
        """One device instance: ``m`` unit cells on a deterministic grid, wired in parallel per terminal."""
        unit = self.cell(self.unit(device))
        self.unit_instances[unit.name] += device.m
        box = unit.bbox()
        terms = self.unit_pins[unit.name]
        names = list(TERMINALS[MODELS[device.model][0]])
        if MODELS[device.model][0] == "mim":
            if TOP_CELL in self.floorplan and device.cell_name in BANK_SYMBOL:
                return self.tiled_bank(device, unit, BANK_SYMBOL[device.cell_name])
            return self.capacitor_bank(device, unit, terms)
        rows_n = math.ceil(device.m / UNITS_PER_ROW)
        per_row = math.ceil(device.m / rows_n)
        pitch = (on_grid(box.width() + to_dbu(UNIT_GAP)), on_grid(box.height() + channel(len(names))))
        shelves: dict[int, list[Placed]] = {}
        for i in range(device.m):
            x, y = (i % per_row) * pitch[0], (i // per_row) * pitch[1]
            shelves.setdefault(y, []).append(
                Placed(unit.name, unit, self.db.Trans(x - box.left, y - box.bottom), [(t, *terms[t]) for t in names]))

        def build(edge: str) -> None:
            cell = self.layout.create_cell(device.cell_name)
            for row in shelves.values():
                for item in row:
                    cell.insert(self.db.CellInstArray(unit.cell_index(), item.trans))
            if MODELS[device.model][0] == "mos":
                bulk = shelves[0][0].trans * self.db.Point(*terms["B"])
                self.guard_ring(cell, device.model.startswith("nfet"), bulk)
            rows = [Row(y, y + box.height(), shelves[y]) for y in sorted(shelves)]
            # One net per terminal: the terminals stay apart inside the device cell whatever nets the call
            # site binds them to, and the pins are labelled with those nets.
            self.cell_pins[cell.name] = self.route(cell, rows, list(zip(names, names, device.nets, strict=True)), edge)
            self.cell_nets[cell.name] = sorted(set(device.nets))

        return self.oriented(device.cell_name, build)

    def build(self, root: Node, pins: tuple[str, ...]) -> None:
        """Create every cell bottom-up, route each one inside itself, then the pin pads on the top cell."""
        self.node_cell(root)
        self.pin_pads(self.cell(root.cell_name), pins)

    def pack_children(self, children, gap, top):
        """Place a hierarchy's direct children using their existing orientations."""
        return pack(self.db, children, self.cell_pins, gap, self.rotated, top)

    def node_cell(self, node: Node) -> str:
        """A subcircuit instance: its child cells shelf-packed and its nets routed between their pins."""
        children = {d.cell_name: self.cell(self.device_cell(d)) for d in node.devices}
        children.update({sub.cell_name: self.cell(self.node_cell(sub)) for sub in node.subs})
        top = not node.path
        nets = {pin.net for name in children for pin in self.cell_pins[name]} | set(node.nets)
        # BLOCK_GAP/CELL_GAP are um: a gap read as database units left the cells 0.005-0.02 um apart (#55).
        block_x, block_y = gap_dbu(BLOCK_GAP)
        gap = (block_x, max(block_y, channel(len(nets)))) if top else (gap_dbu(CELL_GAP)[0], channel(len(nets)))
        if top and node.cell_name in self.floorplan:
            ox, oy = (to_dbu(v) for v in self.floorplan[TOP_CELL]["core_origin"])
            rows = [Row(1000, 1000, []), Row(oy, oy, [])]
            for name, child in children.items():
                core = name == "XCORE"
                tr = place_trans(self.db, child.bbox(), ox, oy, True) if core else self.db.Trans()
                row = rows[int(core)]
                if core:
                    row.top = (tr * child.bbox()).top
                row.items.append(Placed(name, child, tr, [(p.net, p.x, p.y) for p in self.cell_pins[name]]))
        elif node.cell_name in self.floorplan:
            by_instance = {name if top else name.removeprefix(node.cell_name + "_"): cell for name, cell in children.items()}
            rows = floorplan_rows(self.db, self.floorplan[node.cell_name], by_instance, self.cell_pins, self.rotated, gap)
        else:
            rows = self.pack_children(children, gap, top)
        ports = list(zip(self.ports[node.model], node.nets, node.nets, strict=True))

        def build(edge: str) -> str:
            cell = self.layout.create_cell(node.cell_name)
            for row in rows:
                for item in row.items:
                    cell.insert(self.db.CellInstArray(item.cell.cell_index(), item.trans))
            if top and node.cell_name in self.floorplan:
                self.route_flying_pairs(cell, rows)
            pins = self.route(cell, rows, ports, edge, label_pins=not top)
            self.cell_nets[cell.name] = sorted(nets)
            if top:
                self.top_pins = pins
            else:
                self.cell_pins[cell.name] = pins
            return cell.name

        return build("top") if top else self.oriented(node.cell_name, build)

    def route_flying_pairs(self, cell, rows):
        """Connect facing bank and core pads under the reservoir on four independent Metal2 tracks."""
        pairs = {}
        for row in rows:
            for item in row.items:
                for net, x, y in item.pins:
                    if net in FLY_NETS:
                        pairs.setdefault(net, []).append(item.trans * self.db.Point(x, y))
                item.pins = [pin for pin in item.pins if pin[0] not in FLY_NETS]
        for net in sorted(FLY_NETS):
            lower, upper = sorted(pairs[net], key=lambda p: p.y)
            if lower.x != upper.x:
                raise DesignError(f"{net}: bank and core pins are misaligned")
            for point in (lower, upper):
                self._via(cell, VIA1, point.x, point.y)
            # Narrow only at the labelled pads, leaving clearance to the neighboring core conductors.
            box = self.db.Box
            self._put(cell, METAL2, box(lower.x - 200, lower.y - 200, upper.x + 200, upper.y + 200))
            self._put(cell, METAL2, box(lower.x - 2000, lower.y + 2000, upper.x + 2000, upper.y - 2000))

    def route(self, cell, rows: list[Row], ports: list[tuple[str, str, str]], edge: str = "top", *,
              label_pins: bool = True) -> list[Pin]:
        """Draw every net between the pins of the placed children and expose ``ports`` as boundary pins.

        Each child's pins sit on its top edge. Above every row of children lies a
        channel one trunk per net tall: a Metal2 stub rises from each pin (a via
        on the pin's Metal1 pad) to the trunk of its net, a Metal3 wire running
        from the cell's left margin to the rightmost pin of that net in the row.
        In the left margin one Metal2 spine per net joins its trunks across the
        rows. Two wires of different nets therefore cross only as Metal2 over
        Metal3, and no wire of this cell enters a child.

        ``ports`` are ``(port, net, label)`` in port order and the pins come back
        in the same order, as labelled Metal1 pads: on the cell's top edge, one
        above each port's spine (``edge`` "top"), or on its right edge, one at
        the right end of each port's trunk in the top channel ("right", for a
        cell that will be placed turned). A device cell routes one net per
        terminal and labels the pins with the flattened nets its terminals
        bind to, which may coincide. With ``label_pins=False`` (the top cell,
        whose external pins are the labelled Metal5 pads of ``pin_pads``), the
        spines are still routed and returned without Metal1 pads or labels.
        """
        db = self.db
        nets = sorted({net for row in rows for item in row.items for net, _, _ in item.pins} | {net for _, net, _ in ports})
        order = {net: k for k, net in enumerate(nets)}
        wire, pin = to_dbu(WIRE), to_dbu(PIN)
        half = wire // 2
        port_nets = {net for _, net, _ in ports}
        top = rows[-1].top
        pad_y = top + channel(len(nets)) + to_dbu(MARGIN) + pin // 2
        right = cell.bbox().right + to_dbu(CLEAR) + pin // 2

        shared_tracks = not label_pins and TOP_CELL in self.floorplan

        def spine(k: int) -> int:  # left edge of net k's spine, in the left margin
            if shared_tracks:
                return 1200 + k * to_dbu(PITCH)
            return -to_dbu(CLEAR) - (len(nets) - k) * to_dbu(PITCH) + (to_dbu(PITCH) - wire) // 2

        def track(k: int, bottom: int) -> int:  # centre line of net k's trunk in the channel above ``bottom``
            return bottom + to_dbu(MARGIN) + k * to_dbu(PITCH) + to_dbu(PITCH) // 2

        def pad(x: int, y: int, name: str, net: str) -> Pin:
            if label_pins:
                self._put(cell, METAL1, db.Box(x - pin // 2, y - pin // 2, x + pin // 2, y + pin // 2))
                self._via(cell, VIA1, x, y)
                cell.shapes(self.layer(PIN_LABEL_LAYER)).insert(db.Text(label_of(net), x, y))
            return Pin(name, net, x, y)

        facing = FLY_NETS if cell.name == "XCORE" and TOP_CELL in self.floorplan else set()
        spans: dict[str, tuple[int, int]] = {}
        for row in rows:
            placed = [(net, item.trans * db.Point(x, y)) for item in row.items for net, x, y in item.pins]
            # A cell built for the turn lands every port on its top channel's trunk, so a port with no pin in
            # the top row still gets a trunk there, out to its pad.
            needed = {net for net, _ in placed} | ((port_nets - facing) if edge == "right" and row is rows[-1] else set())
            for net in sorted(needed):
                k = order[net]
                ty, sx = track(k, row.top), spine(k)
                end = max([p.x for n, p in placed if n == net] or [sx]) + half
                if edge == "right" and row is rows[-1] and net in port_nets - facing:
                    end = right + half
                self._put(cell, METAL3, db.Box(sx, ty - half, end, ty + half))
                self._via(cell, VIA2, sx + half, ty)
                for n, p in placed:
                    if n == net:
                        self._via(cell, VIA1, p.x, p.y)
                        self._put(cell, METAL2, db.Box(p.x - half, min(p.y, ty) - half, p.x + half, max(p.y, ty) + half))
                        self._via(cell, VIA2, p.x, ty)
                lo, hi = spans.get(net, (ty, ty))
                spans[net] = (min(lo, ty), max(hi, ty))
        pins = []
        for name, net, label in ports:
            if net in facing:
                continue
            k = order[net]
            sx, lo = spine(k), spans.get(net, (pad_y, pad_y))[0]
            if edge == "right":
                ty = track(k, top)
                self._put(cell, METAL2, db.Box(sx, lo - half, sx + wire, ty + half))
                self._put(cell, METAL2, db.Box(right - pin // 2, ty - pin // 2, right + pin // 2, ty + pin // 2))
                self._via(cell, VIA2, right, ty)
                pins.append(pad(right, ty, name, label))
            else:
                port_y = track(k, top) if not label_pins else pad_y
                if not label_pins and not shared_tracks:
                    self._via(cell, VIA2, sx + half, port_y)
                self._put(cell, METAL2, db.Box(sx, lo - half, sx + wire, port_y + half))
                pins.append(pad(sx + half, port_y, name, label))
        for net in nets:
            if net not in port_nets:
                lo, hi = spans[net]
                self._put(cell, METAL2, db.Box(spine(order[net]), lo - half, spine(order[net]) + wire, hi + half))
        if facing:
            # After R90 the cell's left edge faces the banks. Each existing left-margin spine
            # gets an access at the world x of its bank terminal. All other core pins face north.
            ox = to_dbu(self.floorplan[TOP_CELL]["core_origin"][0])
            px = cell.bbox().left - 1500
            bank_x = {pin.net: pin.x for bank in ("XCA", "XCB") for pin in self.cell_pins[bank]}
            for name, net, label in ports:
                if net not in facing:
                    continue
                sx = spine(order[net]) + half
                y = cell.bbox().top + ox - bank_x[net]
                lo, hi = spans[net]
                self._put(cell, METAL2, db.Box(sx - half, min(lo, y) - half, sx + half, max(hi, y) + half))
                self._put(cell, METAL3, db.Box(px - half, y - half, sx + half, y + half))
                self._via(cell, VIA2, sx, y)
                self._via(cell, VIA2, px, y)
                self._put(cell, METAL2, db.Box(px - half, y - half, px + half, y + half))
                pins.append(pad(px, y, name, label))
            by_name = {pin.name: pin for pin in pins}
            return [by_name[name] for name, _, _ in ports]
        return pins

    def pin_pads(self, top, pins: tuple[str, ...]) -> None:
        """One MET5 pad per interface pin along the top edge, labelled on Metal5/LABEL and wired to the top cell's nets."""
        size = (to_dbu(PAD[0]), to_dbu(PAD[1]))
        edge = top.bbox().top
        y0 = edge - size[1]
        keepout = self.db.Region(top.begin_shapes_rec(self.layer(METAL5))).sized(1200)
        pad_row = self.db.Region()
        for i in range(len(pins)):
            left = to_dbu(i * PAD_PITCH)
            pad_row.insert(self.db.Box(left, y0, left + size[0], edge))
        for x_start in range(0, top.bbox().right - pad_row.bbox().width() + 1, to_dbu(1)):
            if (keepout & pad_row.moved(x_start, 0)).is_empty():
                break
        else:
            raise DesignError("no clear Metal5 site for the interface pad row")
        metal, label = self.layout.layer(*PAD_LAYER), self.layout.layer(*LABEL_LAYER)
        self.pin_boxes = []
        for index, name in enumerate(pins):
            x0 = x_start + to_dbu(index * PAD_PITCH)
            box = self.db.Box(x0, y0, x0 + size[0], y0 + size[1])
            top.shapes(metal).insert(box)
            top.shapes(label).insert(self.db.Text(name, box.center().x, box.center().y))
            self.pin_boxes.append((name, box))
        self.route_pads(top)

    def route_pads(self, top) -> None:
        """Connect each top-cell interface spine to its Metal5 pad through Metal2 -> Via2 -> Metal3 -> Via3 -> Metal4 -> Via4."""
        if not self.top_pins:
            return
        db = self.db
        wire = to_dbu(WIRE)
        half = wire // 2
        via4_pad = 300  # 0.6 um Metal4 pad under Via4 inside the 20 x 20 um Metal5 pad
        by_name = {pin.name: pin for pin in self.top_pins}
        for name, box in self.pin_boxes:
            pin = by_name[name]
            px, py = pin.x, pin.y
            cx, cy = box.center().x, box.center().y
            ty = py
            self._put(top, METAL3, db.Box(min(px, cx) - half, ty - half, max(px, cx) + half, ty + half))
            self._via(top, VIA3, cx, ty)
            self._put(top, METAL4, db.Box(cx - half, min(ty - half, cy - via4_pad), cx + half, max(ty + half, cy + via4_pad)))
            self._put(top, METAL4, db.Box(cx - via4_pad, cy - via4_pad, cx + via4_pad, cy + via4_pad))
            self._via(top, VIA4, cx, cy)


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
    builder = Builder(pdk, parse(NETLIST.read_text())[1])
    builder.build(root, interface)
    for count, what in ((off_grid_vertices(builder.layout), "drawn vertices"), (off_grid_placements(builder.layout), "instance origins")):
        if count:
            raise DesignError(f"{count} {what} are off the {GRID * DBU:g} um manufacturing grid")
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
    drawn = builder.db.Region()
    for index in stream.layer_indexes():
        drawn += builder.db.Region(top.begin_shapes_rec(index)).merged()
    outline_area = builder.db.Region(top.bbox()).area()
    open_area = outline_area - drawn.merged().area()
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
        "functional_occupancy": {
            "method": "union of all GDS polygon layers inside the top-cell bounding box",
            "outline_um2": round(outline_area * DBU**2, 6),
            "open_um2": round(open_area * DBU**2, 6),
            "open_fraction": round(open_area / outline_area, 9),
        },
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
        "routing": {
            "scope": "intra-cell (#116) and top-cell inter-tile and interface-pad routing (#117): every cell below the top "
                     "routes its own nets, and CHARGE_PUMP routes every inter-tile net and connects each interface net to its "
                     "labelled Metal5 pad",
            "stack": {"stub": list(METAL2), "trunk": list(METAL3), "spine": list(METAL2), "via1": list(VIA1), "via2": list(VIA2),
                      "via3": list(VIA3), "riser": list(METAL4), "via4": list(VIA4), "pin": list(METAL1),
                      "pin_label": list(PIN_LABEL_LAYER), "pad": list(PAD_LAYER), "pad_label": list(LABEL_LAYER)},
            "wire_um": WIRE, "pitch_um": PITCH, "via_um": VIA, "pin_um": PIN,
            "pin_label": "the pin's flattened net with '.' written as '_', on Metal1/LABEL",
            "pins_on": "XCORE flying nets use the left edge and its interface nets use the right. XCO uses the bottom edge.",
            "top": {
                "cell": TOP_CELL,
                "nets": builder.cell_nets[TOP_CELL],
                "pads": [[name, um(box.center().x), um(box.center().y)] for name, box in builder.pin_boxes],
            },
            "cells": [
                {"cell": name, "pins_on": "bottom" if name == "XCO" else "left/right" if name == "XCORE" else "right" if name in builder.rotated else "top", "nets": builder.cell_nets[name],
                 "pins": [[pin.name, pin.net, pin.label, um(pin.x), um(pin.y)] for pin in cell_pins]}
                for name, cell_pins in builder.cell_pins.items()
            ],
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
            # The stream's inputs plus every file the pin gate executes: toolchain_pin.py imports
            # harness.toolchain, which imports harness.strict_json, so the next import added to that
            # gate is a visible omission here until it has an entry too (#171).
            name: {"path": path.relative_to(ROOT).as_posix(), "sha256": file_sha256(path)}
            for name, path in (
                ("design_netlist", NETLIST),
                ("netlist_generator", ROOT / "design/generate_netlist.py"),
                ("layout_generator", HERE / "generate_layout.py"),
                ("floorplan", HERE / "floorplan.json"),
                ("toolchain_pin", HERE / "toolchain_pin.py"),
                ("layout_toolchain", HERE / "toolchain.json"),
                ("harness_toolchain", ROOT / "sim/harness/toolchain.py"),
                ("harness_strict_json", ROOT / "sim/harness/strict_json.py"),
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
            "area": "functional_occupancy measures projected GDS geometry. Foundry area and density signoff remain separate (#55, #56).",
            "connectivity": "whole-block signal and interface routing (#116, #117): every cell below the top routes its own "
                            "nets -- the m units of each device in parallel, and every net of every subcircuit between the "
                            "pins of its children, with each port a labelled Metal1 pin on the cell boundary (record.json "
                            "routing.cells); CHARGE_PUMP routes every inter-tile net between XCORE, XCA, XCB and XCO "
                            "(including cfa, cfa_clk, cfb and cfb_clk) and connects each interface net (vdd, vss, en, vout, "
                            "pgood) through continuous metal and vias to its labelled Metal5 pad (record.json routing.top); "
                            "each MOS array has a contacted COMP and Metal1 guard ring (#115), P+ substrate tie for NMOS "
                            "or N+ tie in one continuous Nwell for PMOS. A Metal1 strap joins the ring to the array's "
                            "routed B terminal on its labelled design net. No fill is drawn.",
            "drc": "see layout/reports/drc.json (#55): the T1 item 3 evidence, bound to this stream by sha256 and "
                   "to the pinned deck by content hash; the claim is that report's status and coverage, never this text",
            "lvs": "see layout/lvs/report.json (#56, #117): the T1 item 4 evidence on this stream, bound by sha256 to this "
                   "stream, layout/lvs/reference.spice and the pinned deck; the intra-cell routing is also compared cell by "
                   "cell (layout/lvs/cells.json)",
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
