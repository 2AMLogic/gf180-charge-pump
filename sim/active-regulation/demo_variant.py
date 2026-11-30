"""Size the minimum demo pump and compare on-die with off-die capacitors (issue #86).

Every electrical figure this script derives beyond the committed records is a
first-order scaling or analytic estimate. Nothing here ran a simulator.
"""

import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
import struct
import sys

HERE = Path(__file__).resolve().parent
SIM = HERE.parent
RECORDS = HERE / "records"
ORIGINAL = SIM / "clock-cap-screen" / "candidate.spice"
REGULATORS = HERE / "regulators.spice"
COUPON = RECORDS / "capacitors.gds"
CAPACITANCE = SIM / "clock-cap-screen" / "records" / "capacitance.json"
TERMINAL = SIM / "clock-cap-screen" / "records" / "terminal-stress.json"
OUTPUT = RECORDS / "demo-variant.json"

PRECHECK = {
    "repo": "wafer-space/gf180mcu-precheck",
    "commit": "493be696a6573dc3ff0431f2c5eca061cdbe3733",
    "files": {
        "precheck.py": "ffdc8da31a2ec69eee95d18190a044957d148d7ed217ab553726e0c2825cc4d8",
        "scripts/klayout/check_size.py": "c2c7e0ed1d946371aa34580b7a106036fef8b34ae2a0b2b3035abb5167002bdb",
    },
}
TEMPLATE = {
    "repo": "wafer-space/gf180mcu-project-template",
    "commit": "01a69b1d2581e11bb1fa3cdd433ccd70d85929be",
    "files": {
        "README.md": "f96eeee64b42501b10a4b236048f261e14ad93e66e0a88c330c8137b48dd8284",
        "librelane/slots/slot_0p5x0p5.yaml": "683e070cbd1137c4f3673aaa0eee92de97e749c71a5c51f42e56d0185c1a5a69",
    },
}
PDK = {
    "variant": "gf180mcuD",
    "upstream": "fossi-foundation/open-pdks",
    "commit": "f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7",
}

CHECK_SIZE = {
    "USER_PROJECT_WIDTH": 3880,
    "USER_PROJECT_HEIGHT": 5070,
    "SEAL_RING_SIZE": 26,
    "SAW_STREET_MINIMUM": 60,
    "slots": {"1x1": (1, 1), "0p5x1": (2, 1), "1x0p5": (1, 2), "0p5x0p5": (2, 2)},
    "dbu_um": 0.001,
    "required": {"GUARD_RING_MK": [167, 5]},
    "forbidden": {
        "Via5": [82, 0],
        "MetalTop": [53, 0],
        "ESD": [24, 0],
        "FuseWindow_D": [96, 0],
        "POLYFUSE": [96, 0],
    },
}
SLOT = {
    "DIE_AREA": [0, 0, 1936, 2531],
    "CORE_AREA": [442, 442, 1494, 2089],
    "PAD_SOUTH": ["clk_pad", "rst_n_pad", "dvss_pads[0].pad", "dvdd_pads[0].pad"]
    + [f"bidir[{i}].pad" for i in range(7)],
    "PAD_EAST": [f"bidir[{i}].pad" for i in range(7, 15)]
    + ["dvss_pads[1].pad", "dvdd_pads[1].pad"]
    + [f"bidir[{i}].pad" for i in range(15, 22)],
    "PAD_NORTH": ["analog[3].pad", "analog[2].pad", "dvss_pads[2].pad", "dvdd_pads[2].pad",
                  "analog[1].pad", "analog[0].pad"]
    + [f"bidir[{i}].pad" for i in range(26, 21, -1)],
    "PAD_WEST": [f"bidir[{i}].pad" for i in range(37, 26, -1)]
    + ["inputs[3].pad", "inputs[2].pad", "vss_pads[0].pad", "vdd_pads[0].pad",
       "inputs[1].pad", "inputs[0].pad"],
}
PAD_KIND = {
    "clk_pad": "clk", "rst_n_pad": "rst_n", "dvss_pads": "dvss", "dvdd_pads": "dvdd",
    "vss_pads": "vss", "vdd_pads": "vdd", "bidir": "bidir", "inputs": "inputs", "analog": "analog",
}
PAD_LEF = {
    "gf180mcu_fd_io__asig_5p0": [75.0, 350.0],
    "gf180mcu_fd_io__in_s": [75.0, 350.0],
    "gf180mcu_fd_io__in_c": [75.0, 350.0],
    "gf180mcu_fd_io__bi_t": [75.0, 350.0],
    "gf180mcu_fd_io__bi_24t": [75.0, 350.0],
    "gf180mcu_fd_io__dvdd": [75.0, 350.0],
    "gf180mcu_fd_io__dvss": [75.0, 350.0],
    "gf180mcu_ef_io__bi_t": [75.0, 350.0],
    "gf180mcu_fd_io__cor": [355.0, 355.0],
    "gf180mcu_fd_io__fill10": [10.0, 350.0],
    "gf180mcu_fd_io__fill5": [5.0, 350.0],
    "gf180mcu_fd_io__fill1": [1.0, 350.0],
    "gf180mcu_fd_io__fillnc": [0.1, 350.0],
    "gf180mcu_fd_io__brk2": [2.0, 350.0],
    "gf180mcu_fd_io__brk5": [5.0, 350.0],
}
GUARD_RING = {
    "deck": "libs.tech/klayout/tech/drc/rule_decks/guard_ring.rb",
    "GR.6": {"rule": "Min PCOMP width", "um": 16},
    "GR.4": {"rule": "Minimum metal-n width (n=1 to 6)", "um": 12},
    "GR.2": {"rule": "Min GUARD_RING_MK space to prime die COMP, NWELL, Poly2, Metal 1-5 and metal Top", "um": 10},
}
ASIG_5P0 = {
    "file": "libs.ref/gf180mcu_fd_io/cdl/gf180mcu_fd_io.cdl",
    "subckt": "gf180mcu_fd_io__asig_5p0 ASIG5V DVDD DVSS VDD VSS",
    "devices": [
        ["D0", "DVSS", "DVDD", "diode_nd2ps_06v0"],
        ["C1", "DVDD", "DVSS", "$[cap_nmos_06v0]"],
        ["D2", "DVSS", "ASIG5V", "diode_nd2ps_06v0"],
        ["D3", "ASIG5V", "DVDD", "diode_pd2nw_06v0"],
    ],
}

ASSUME = {
    "demo_load_ma": 1.0,
    "base_load_ma": 10.0,
    "vin_min_v": 2.97,
    "vin_max_v": 3.63,
    "s2_low_v": 4.5,
    "s4_limit_us": 10.0,
    "s5_limit_mv": 100.0,
    "s8_limit_v": 5.5,
    "mim_min_ff_um2": 1.791,
    "pitch_um": 42.4,
    "pcell_margin_um": 0.6,
    "block_gap_um": 10.0,
    "active_utilization": 0.35,
    "mos_pitch_um": {"0.28": 3.0, "0.7": 4.3, "1.0": 4.6, "2.0": 5.6},
    "resistor_width_um": 1.0,
    "resistor_factor": 1.5,
    "resistor_overhead_um2": 30.0,
    "pnp_um2": 400.0,
    "guard_ring_um": 26.0,
    "bond_esl_nh": 3.0,
    "bond_esr_ohm": 0.1,
    "hf_retained_fraction": 0.5,
    "ext_cout_nf": 1.0,
    "delivery_edge_ns": 0.3,
    "delivery_peak_factor": 2.0,
    "s7_margin": 1.25,
    "s7_step_mm2": 0.05,
}
DEVICE_GROUPS = [
    ("oscillator_enable", False, {"n6": [(24.0, 0.7)], "p6": [(32.0, 0.7)]}, 0.0, 0, 0, 0.0, 0),
    ("clock_drivers", True, {"n3": [(720.0, 0.28)], "p3": [(1440.0, 0.28)]}, 0.0, 0, 0, 0.0, 0),
    ("pump_switches", True, {"n6": [(800.0, 0.7)], "p6": [(1600.0, 0.7)]}, 0.0, 0, 0, 0.0, 0),
    ("bandgap", False,
     {"n3": [(60.0, 2.0), (8.0, 1.0)], "p3": [(120.0, 2.0), (8.0, 1.0), (24.0, 2.0)]}, 763.0, 4, 10, 0.0, 0),
    ("clock_rail_ldo", True,
     {"n3": [(72.0, 1.0)], "p3": [(120.0, 1.0), (1600.0, 0.28)]}, 25.25, 3, 0, 0.0, 0),
    ("output_shunt", True,
     {"n3": [(72.0, 1.0)], "p3": [(120.0, 1.0)], "n6": [(1200.0, 0.7)]}, 0.8, 1, 0, 42.0, 2),
]
SCALED_INSTANCES = {
    "clock_drivers": ("copies", ["xtrueout", "xcompout", "xtrue", "xcomp2"]),
    "pump_switches": ("fingers", ["xn1", "xn2", "xp1", "xp2"]),
    "clock_rail_ldo": ("copies", ["xpass"]),
    "output_shunt": ("copies", ["xclamp"]),
}
MIM_ROLES = {
    "xca": "flying", "xcb": "flying", "xco": "reservoir",
    "xtime0": "timing", "xtime1": "timing", "xtime2": "timing",
    "bandgap": "bandgap", "regdriver": "clock_rail_ldo", "regshunt": "output_shunt",
}
OPTIONS = [
    ("on_die", "All on-die", False, False),
    ("ext_reservoir", "Off-die reservoir", False, True),
    ("ext_flying", "Off-die flying", True, False),
    ("ext_both", "Flying and reservoir off-die", True, True),
]
RECOMMENDED = "on_die"
PADS_ON_DIE = [
    ("VIN", "supply", "frame vdd (fixed power pad); DVDD = VDD = VIN under gf180mcu_fd_io"),
    ("VSS", "supply", "frame vss (fixed power pad); DVSS = VSS"),
    ("EN", "input", "3.3 V logic; frame inputs/bidir position"),
    ("LOAD_EN", "input", "on-die switched load control; frame inputs/bidir position"),
    ("VOUT_SENSE", "analog", "divided VOUT, pad voltage <= VDD; frame analog position"),
]
PADS_RESERVOIR = [
    ("VOUT", "analog_5v", "5 V reservoir node off-die"),
    ("VSS_RET", "supply", "low-inductance return next to VOUT; frame dvss position"),
]
PADS_FLYING = [
    ("CA_TOP", "analog_5v", "boosted plate of flying bank A"),
    ("CA_CLK", "analog", "clock plate of flying bank A"),
    ("CB_TOP", "analog_5v", "boosted plate of flying bank B"),
    ("CB_CLK", "analog", "clock plate of flying bank B"),
]
NOT_PUBLIC = [
    "Any standalone slot smaller than 0p5x0p5: check_size.py and precheck.py accept exactly "
    "1x1, 0p5x1, 1x0p5 and 0p5x0p5, and no smaller slot is defined.",
    "A shared multi-project sub-slot allocation rule: neither the project template README nor "
    "the precheck defines how a die is split between projects.",
    "A custom bondpad pitch: every slot fixes pad positions through PAD_SOUTH/EAST/NORTH/WEST, "
    "and the README says not to change the pad count or any power or ground pad.",
    "The gf180mcu_ocd_io pad-cell schematic: it is not in the pinned open_pdks install and no "
    "public repository with its cells was found, so its 5 V pad ESD structure is unverified.",
    "A block-level guard-ring rule: guard_ring.rb is the seal-ring deck, so the block ring here "
    "reuses GR.6 plus GR.2 as its floor.",
]


def r(value, digits):
    return round(value + 0.0, digits)


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def subckts(text):
    """Instance words grouped by enclosing subckt; the top level is the key ''."""
    blocks = {"": []}
    current = ""
    for line in text.splitlines():
        words = line.split()
        if not words or words[0].startswith("*"):
            continue
        if words[0].lower() == ".subckt":
            current = words[1]
            blocks[current] = []
        elif words[0].lower() == ".ends":
            current = ""
        else:
            blocks[current].append(words)
    return blocks


def blocks():
    for path in (ORIGINAL, REGULATORS):
        yield from subckts(path.read_text()).items()


def mim_units():
    units = {role: Counter() for role in MIM_ROLES.values()}
    for name, lines in blocks():
        for words in lines:
            if not words[0].startswith("x") or "cap_mim_2f0_m4m5_noshield" not in words:
                continue
            params = dict(w.split("=", 1) for w in words if "=" in w)
            side = 8 if params["c_length"] == "{delay_side}" else int(params["c_length"].removesuffix("u"))
            units[MIM_ROLES[words[0] if name == "" else name]][side] += int(params.get("m", 1))
    return units


def scaled_instances():
    """The copies or fingers count of every power-path instance that scales with the load."""
    found = {}
    for _, lines in blocks():
        for words in lines:
            params = dict(w.split("=", 1) for w in words if "=" in w)
            for group, (param, names) in SCALED_INSTANCES.items():
                if words and words[0] in names and param in params:
                    found.setdefault(group, {})[words[0]] = int(params[param])
    return found


def gds_records(data):
    i = 0
    while i < len(data):
        length, kind, _ = struct.unpack(">HBB", data[i:i + 4])
        yield kind, data[i + 4:i + length]
        i += length


def gds_real8(body):
    """One GDSII 8-byte excess-64 real."""
    exponent = (body[0] & 0x7F) - 64
    mantissa = int.from_bytes(body[1:8], "big")
    return (-1 if body[0] & 0x80 else 1) * mantissa * 16.0 ** exponent / (1 << 56)


def gds_path_outline(points, width, begin, end):
    """Outline of a GDSII PATH in database units, mirrored from KLayout 0.30.12 (db::Path::update_bbox).

    KLayout drops repeated and collinear points, then offsets the polyline once per side: the
    end extensions push the first and last points, interior vertices are mitred (cut off where
    the miter would exceed the offset, looped where the path doubles back) and every offset is
    rounded to whole database units. A lone point becomes a horizontal zero-length segment.
    """
    epsilon = 1e-10

    def rounded(value):
        return int(value + 0.5) if value > 0 else int(value - 0.5)

    def scaled(x, y, factor):
        if abs(x) < epsilon or abs(y) < epsilon:
            factor = float(rounded(factor))
        elif abs(abs(x) - abs(y)) < epsilon:
            factor = math.sqrt(2) * rounded(factor * math.sqrt(0.5))
        return x * factor, y * factor

    def on_edge(a, b, p):
        if a == b:
            return a == p
        dx, dy = float(b[0] - a[0]), float(b[1] - a[1])
        if abs((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])) / math.sqrt(dx * dx + dy * dy) >= 0.5:
            return False
        return ((b[0] - a[0]) * (p[0] - a[0]) + (b[1] - a[1]) * (p[1] - a[1]) >= 0
                and (b[0] - a[0]) * (p[0] - b[0]) + (b[1] - a[1]) * (p[1] - b[1]) <= 0)

    real = []
    i = 0
    while i < len(points):
        real.append(points[i])
        j = i + 1
        while j < len(points) and points[j] == real[-1]:
            j += 1
        if j < len(points):
            k = j + 1
            while k < len(points) and points[k] == points[j]:
                k += 1
            while k < len(points) and on_edge(real[-1], points[k], points[j]):
                j = k
                k += 1
                while k < len(points) and points[k] == points[j]:
                    k += 1
        i = j

    def side(start, finish, forward):
        vertices = real if forward else real[::-1]
        half = width * 0.5
        if len(vertices) == 1:
            (x, y), = vertices
            dx, dy = (1.0 if forward else -1.0), 0.0
            yield (x + rounded(dx * -start - dy * half), y + rounded(dy * -start + dx * half))
            yield (x + rounded(dx * finish - dy * half), y + rounded(dy * finish + dx * half))
            return
        p, pp, first = 0, 1, True
        while pp < len(vertices):
            ppp = pp + 1
            ux, uy = float(vertices[pp][0] - vertices[p][0]), float(vertices[pp][1] - vertices[p][1])
            length = math.sqrt(ux * ux + uy * uy)
            ex, ey = ux * (1.0 / length), uy * (1.0 / length)
            nx, ny = scaled(-ey, ex, half)
            if first:
                first = False
                ax, ay = scaled(ex, ey, -start)
                yield (vertices[p][0] + rounded(ax + nx), vertices[p][1] + rounded(ay + ny))
            if ppp == len(vertices):
                ax, ay = scaled(ex, ey, finish)
                yield (vertices[pp][0] + rounded(ax + nx), vertices[pp][1] + rounded(ay + ny))
            else:
                vx, vy = float(vertices[ppp][0] - vertices[pp][0]), float(vertices[ppp][1] - vertices[pp][1])
                length2 = math.sqrt(vx * vx + vy * vy)
                fx, fy = vx * (1.0 / length2), vy * (1.0 / length2)
                mx, my = scaled(-fy, fx, half)
                l1max, l2max = math.sqrt(nx * nx + ny * ny), math.sqrt(mx * mx + my * my)
                turn = ex * fy - ey * fx
                if abs(turn) > epsilon:
                    l1 = ((mx - nx) * fy - (my - ny) * fx) / turn
                    l2 = ((nx - mx) * ey - (ny - my) * ex) / turn
                    if l1 < -length - l1max - epsilon or l2 < -length2 - l2max - epsilon:
                        yield (vertices[pp][0] + rounded(nx), vertices[pp][1] + rounded(ny))
                        yield vertices[pp]
                        yield (vertices[pp][0] + rounded(mx), vertices[pp][1] + rounded(my))
                    elif l1 < l1max + epsilon and l2 < l2max + epsilon:
                        yield (vertices[pp][0] + rounded(nx + ex * l1), vertices[pp][1] + rounded(ny + ey * l1))
                    else:
                        yield (vertices[pp][0] + rounded(nx + ex * min(l1max, l1)),
                               vertices[pp][1] + rounded(ny + ey * min(l1max, l1)))
                        yield (vertices[pp][0] + rounded(mx - fx * min(l2max, l2)),
                               vertices[pp][1] + rounded(my - fy * min(l2max, l2)))
                    p = pp
                elif ex * fx + ey * fy < -epsilon:
                    ax, ay = scaled(ex, ey, half)
                    bx, by = scaled(fx, fy, half)
                    yield (vertices[pp][0] + rounded(nx + ax), vertices[pp][1] + rounded(ny + ay))
                    yield (vertices[pp][0] + rounded(mx - bx), vertices[pp][1] + rounded(my - by))
                    p = pp
            pp = ppp

    yield from side(begin, end, True)
    yield from side(end, begin, False)


def gds_bbox(path):
    """Top-cell bounding box of a GDSII file in database units, its dbu in µm and element counts."""
    boundary, path_rec, box, sref, aref = 0x08, 0x09, 0x2D, 0x0A, 0x0B
    cells, order, referenced, element, cell, dbu_um = {}, [], set(), None, None, None
    for kind, body in gds_records(path.read_bytes()):
        if kind == 0x03:
            dbu_um = gds_real8(body[8:16]) * 1e6
        elif kind == 0x06:
            cell = body.rstrip(b"\0").decode()
            order.append(cell)
            cells[cell] = []
        elif kind in (boundary, path_rec, box, sref, aref):
            element = {"kind": kind, "xy": None, "width": 0, "sname": None, "pathtype": 0,
                       "bgnextn": 0, "endextn": 0, "mag": 1.0, "angle": 0.0, "reflect": False, "colrow": (1, 1)}
        elif kind == 0x10:
            element["xy"] = struct.unpack(f">{len(body) // 4}i", body)
            cells[cell].append(element)
        elif kind == 0x0F:
            element["width"] = struct.unpack(">i", body)[0]
        elif kind == 0x21:
            element["pathtype"] = struct.unpack(">h", body)[0]
        elif kind == 0x30:
            element["bgnextn"] = struct.unpack(">i", body)[0]
        elif kind == 0x31:
            element["endextn"] = struct.unpack(">i", body)[0]
        elif kind == 0x12:
            element["sname"] = body.rstrip(b"\0").decode()
            referenced.add(element["sname"])
        elif kind == 0x13:
            element["colrow"] = struct.unpack(">hh", body)
        elif kind == 0x1A:
            element["reflect"] = bool(struct.unpack(">H", body)[0] & 0x8000)
        elif kind == 0x1B:
            element["mag"] = struct.unpack(">d", body)[0]
        elif kind == 0x1C:
            element["angle"] = struct.unpack(">d", body)[0]
    (top,) = [c for c in order if c not in referenced]
    memo = {}

    def place(x, y, e):
        if e["reflect"]:
            y = -y
        a = math.radians(e["angle"])
        return (e["mag"] * (x * math.cos(a) - y * math.sin(a)),
                e["mag"] * (x * math.sin(a) + y * math.cos(a)))

    def bbox(name):
        if name not in memo:
            xs, ys = [], []
            for e in cells[name]:
                pts = list(zip(e["xy"][0::2], e["xy"][1::2], strict=True))
                if e["kind"] in (sref, aref):
                    x0, y0, x1, y1 = bbox(e["sname"])
                    origins = [pts[0]]
                    if e["kind"] == aref:
                        cols, rows = e["colrow"]
                        # GDSII: points 2 and 3 are the displaced reference points
                        # origin + cols*col_step and origin + rows*row_step.
                        cx, cy = ((pts[1][0] - pts[0][0]) / cols, (pts[1][1] - pts[0][1]) / cols)
                        rx, ry = ((pts[2][0] - pts[0][0]) / rows, (pts[2][1] - pts[0][1]) / rows)
                        origins = [(pts[0][0] + c * cx + q * rx, pts[0][1] + c * cy + q * ry)
                                   for c in range(cols) for q in range(rows)]
                    for ox, oy in origins:
                        for px, py in ((x0, y0), (x1, y0), (x0, y1), (x1, y1)):
                            dx, dy = place(px, py, e)
                            xs.append(ox + dx)
                            ys.append(oy + dy)
                elif e["kind"] == path_rec:
                    cap = int(e["width"] / 2)
                    begin, end = ((e["bgnextn"], e["endextn"]) if e["pathtype"] == 4
                                  else (cap, cap) if e["pathtype"] in (1, 2) else (0, 0))
                    for x, y in gds_path_outline(pts, abs(e["width"]), begin, end):
                        xs.append(x)
                        ys.append(y)
                else:
                    for px, py in pts:
                        xs.append(px)
                        ys.append(py)
            memo[name] = (min(xs), min(ys), max(xs), max(ys))
        return memo[name]

    return dbu_um, top, bbox(top), {c: len(cells[c]) for c in order}


def load(name):
    return json.loads((RECORDS / f"{name}.json").read_text())


def measured_anchors():
    pvt = load("pvt")["records"] + load("mim-cross")["records"]
    m = [row["measurements"] for row in pvt]
    fsw = [20 / max(x["twenty_clk"], x["twenty_clkb"]) for x in m]
    swing = max((x["load_out_max"] - x["load_out_min"], row["point"]) for x, row in zip(m, pvt, strict=True))
    cold = [row for row in load("cold-start")["records"] if row["discharge_fixture"]]
    cap = json.loads(CAPACITANCE.read_text())["records"]
    grid = [row for row in json.loads(TERMINAL.read_text())["records"] if row["suite"] == "grid"]

    def span(key):
        return [r(min(row["terminal_extrema_v"][key][0] for row in grid), 3),
                r(max(row["terminal_extrema_v"][key][1] for row in grid), 3)]

    nominal = next(row for row in load("host-pulses")["records"]
                   if row["point"] == "typical/typical/typical/typical/25C/3.3V")
    return {
        "records": ["pvt.json (65 cases)", "mim-cross.json (70 cases)", "cold-start.json",
                    "clock-cap-screen/records/capacitance.json", "host-pulses.json",
                    "clock-cap-screen/records/terminal-stress.json (135-case grid, ideal shunt)"],
        "cases": len(pvt),
        "flying_node_ranges_v": {"CA_TOP": span("a-0"), "CB_TOP": span("b-0"),
                                 "CA_CLK": span("clk-0"), "CB_CLK": span("clkb-0")},
        "fsw_min_mhz": r(min(fsw) / 1e6, 2),
        "fsw_max_mhz": r(max(fsw) / 1e6, 2),
        "vout_floor_min_v": r(min(x["load_out_min"] for x in m), 5),
        "vout_floor_min_point": min(pvt, key=lambda row: row["measurements"]["load_out_min"])["point"],
        "hold_swing_max_mv": r(swing[0] * 1e3, 2),
        "hold_swing_max_point": swing[1],
        "release_100ns_max_v": r(max(x["release_out_max"] for x in m), 5),
        "unloaded_shunt_a_max_ma": r(max(x["unloaded_shunt_a"] for x in m) * 1e3, 3),
        "unloaded_shunt_w_max_mw": r(max(x["unloaded_shunt_w"] for x in m) * 1e3, 3),
        "en_entry_us": [r(min(row["last_band_entry_us"] for row in cold), 5),
                        r(max(row["last_band_entry_us"] for row in cold), 5)],
        "release_1ns_max_v": r(max(row["release_peak_v"] for row in cold), 5),
        "no_load_setpoint_v": r(nominal["measurements"]["before_first_pulse_v"], 5),
        "unit_40um_pf": {row["mim"]: r(row["capacitance_pf"]["xunit"], 6) for row in cap},
    }


def shuttle_floor():
    w, h = CHECK_SIZE["USER_PROJECT_WIDTH"], CHECK_SIZE["USER_PROJECT_HEIGHT"]
    seal, street = CHECK_SIZE["SEAL_RING_SIZE"], CHECK_SIZE["SAW_STREET_MINIMUM"]
    user_die = (w + 2 * seal, h + 2 * seal)
    slots = {}
    for name, (dx, dy) in CHECK_SIZE["slots"].items():
        sw = (user_die[0] - (dx - 1) * street) / dx
        sh = (user_die[1] - (dy - 1) * street) / dy
        slots[name] = {"die_um": [r(sw, 1), r(sh, 1)], "die_mm2": r(sw * sh / 1e6, 6)}
    die = [SLOT["DIE_AREA"][2] - SLOT["DIE_AREA"][0], SLOT["DIE_AREA"][3] - SLOT["DIE_AREA"][1]]
    core = [SLOT["CORE_AREA"][2] - SLOT["CORE_AREA"][0], SLOT["CORE_AREA"][3] - SLOT["CORE_AREA"][1]]
    assert die == slots["0p5x0p5"]["die_um"], (die, slots["0p5x0p5"])
    pads = [p for side in ("PAD_SOUTH", "PAD_EAST", "PAD_NORTH", "PAD_WEST") for p in SLOT[side]]
    kinds = Counter(PAD_KIND[re.sub(r"\[\d+\]\.pad$", "", p)] for p in pads)
    cell = PAD_LEF["gf180mcu_fd_io__asig_5p0"]
    corner = PAD_LEF["gf180mcu_fd_io__cor"]
    return {
        "slot": "0p5x0p5",
        "slots": slots,
        "die_um": die,
        "die_mm2": r(die[0] * die[1] / 1e6, 6),
        "core_um": core,
        "core_mm2": r(core[0] * core[1] / 1e6, 6),
        "seal_ring_um": seal,
        "saw_street_um": street,
        "pad_frame": {
            "count": len(pads),
            "by_type": dict(sorted(kinds.items())),
            "cell_um": cell,
            "cell_mm2": r(cell[0] * cell[1] / 1e6, 6),
            "cells_mm2": r(len(pads) * cell[0] * cell[1] / 1e6, 6),
            "corner_um": corner,
            "corners_mm2": r(4 * corner[0] * corner[1] / 1e6, 6),
        },
        "stack": {"dbu_um": CHECK_SIZE["dbu_um"], "required": CHECK_SIZE["required"],
                  "forbidden": CHECK_SIZE["forbidden"]},
    }


def scaled_units(units, k, flying_off, reservoir_off):
    out = {}
    for role, counts in units.items():
        out[role] = Counter()
        for side, n in counts.items():
            if role == "flying":
                keep = 0.0 if flying_off else k
            elif role == "reservoir":
                keep = k * (ASSUME["hf_retained_fraction"] if reservoir_off else 1.0)
            elif role == "clock_rail_ldo" and side == 40:
                keep = k
            else:
                keep = 1.0
            if keep:
                out[role][side] = math.ceil(n * keep)
    return out


def capacitance_pf(counts):
    """Minimum-corner (1.791 fF/µm²) plate capacitance of a size→count mapping, in pF."""
    return sum(side * side * n for side, n in counts.items()) * ASSUME["mim_min_ff_um2"] * 1e-3


def coupon_outline(units):
    count = sum(sum(c.values()) for c in units.values())
    if count == 0:
        return [0.0, 0.0]
    cols = math.ceil(math.sqrt(count))
    rows = math.ceil(count / cols)
    largest = max(side for c in units.values() for side in c) + 2 * ASSUME["pcell_margin_um"]
    return [(cols - 1) * ASSUME["pitch_um"] + largest, (rows - 1) * ASSUME["pitch_um"] + largest]


def core(k, units, coupon_um):
    total = sum(sum(c.values()) for c in units.values())
    plates = sum(side * side * n for c in units.values() for side, n in c.items())
    devices = 0.0
    for _, scaled, fets, poly, poly_count, pnps, hpoly, hpoly_count in DEVICE_GROUPS:
        factor = k if scaled else 1.0
        devices += sum(w * factor * ASSUME["mos_pitch_um"][str(length)] for entries in fets.values()
                       for w, length in entries)
        square = ASSUME["resistor_width_um"] ** 2 * ASSUME["resistor_factor"]
        devices += poly * square + poly_count * ASSUME["resistor_overhead_um2"]
        devices += hpoly * square + hpoly_count * ASSUME["resistor_overhead_um2"]
        devices += pnps * ASSUME["pnp_um2"]
    block = devices / ASSUME["active_utilization"]
    side = math.sqrt(block)
    width, height = max(coupon_um[0], side), coupon_um[1] + ASSUME["block_gap_um"] + side
    ring = ASSUME["guard_ring_um"]
    outline = (width + 2 * ring, height + 2 * ring)
    return {
        "mim_units": total,
        "mim_plates_mm2": r(plates / 1e6, 6),
        "mim_coupon_um": [r(x, 1) for x in coupon_um],
        "mim_coupon_mm2": r(coupon_um[0] * coupon_um[1] / 1e6, 6),
        "active_devices_um2": r(devices, 1),
        "active_block_mm2": r(block / 1e6, 6),
        "core_inner_mm2": r(width * height / 1e6, 6),
        "core_outline_um": [r(x, 1) for x in outline],
        "core_outline_mm2": r(outline[0] * outline[1] / 1e6, 6),
        "guard_ring_um": ring,
    }


def pads_for(flying_off, reservoir_off):
    return (PADS_ON_DIE + (PADS_RESERVOIR if reservoir_off else [])
            + (PADS_FLYING if flying_off else []))


def esd_for(flying_off, reservoir_off, anchors):
    nodes = []
    if reservoir_off:
        nodes.append({"node": "VOUT",
                      "range_v": ["0 (EN low)", f"{anchors['release_1ns_max_v']} (1 ns release, cold-start.json)"],
                      "d3": "D3 forward-biased into DVDD = 3.3 V under gf180mcu_fd_io"})
    if flying_off:
        for node in ("CA_TOP", "CB_TOP"):
            nodes.append({"node": node, "range_v": anchors["flying_node_ranges_v"][node],
                          "d3": "D3 clamps the boosted plate near DVDD + 0.6 V = 3.9 V; D2 clamps the undershoot"})
        for node in ("CA_CLK", "CB_CLK"):
            nodes.append({"node": node, "range_v": anchors["flying_node_ranges_v"][node],
                          "d3": "within the 3.3 V domain; D3 and D2 stay reverse-biased"})
    if not nodes:
        resolution = ("No node above VDD leaves the die: VOUT is observed through an on-die divider and the "
                      "load is switched on-die, so gf180mcu_fd_io with DVDD = VDD = 3.3 V applies.")
    else:
        resolution = ("gf180mcu_ocd_io ring with DVDD >= 5.5 V supplied from the board (DVDD >= VDD), as the "
                      "project template README describes; gf180mcu_fd_io ties DVDD to VDD and cannot carry "
                      "these nodes.")
        if flying_off:
            resolution += (" The boosted plates still peak at 5.945 V, above a 5.5 V ring domain, so no pad "
                           "resolution exists for the flying-cap top plates on either library.")
    return {"nodes_over_3v3": nodes, "resolution": resolution}


def rows(i_load, k, units, nominal_flying_pf, flying_off, reservoir_off, anchors):
    vin = ASSUME["vin_min_v"]
    base_i = ASSUME["base_load_ma"] * 1e-3
    fsw = anchors["fsw_min_mhz"] * 1e6
    r_total = (2 * vin - anchors["vout_floor_min_v"]) / base_i
    r_ssl = 1 / (fsw * nominal_flying_pf * 1e-12)
    r_fsl = (r_total - 1 / (fsw * capacitance_pf({40: 112}) * 1e-12)) / k
    r_ext = (2 * (ASSUME["bond_esr_ohm"] + 2 * math.pi * fsw * ASSUME["bond_esl_nh"] * 1e-9)
             if flying_off else 0.0)
    floor = 2 * vin - i_load * (r_ssl + r_fsl + r_ext)
    s2 = {
        "r_out_measured_ohm": r(r_total, 3),
        "r_ssl_ohm": r(r_ssl, 3),
        "r_fsl_ohm": r(r_fsl, 3),
        "r_ext_ohm": r(r_ext, 3),
        "vout_floor_v": r(floor, 5),
        "margin_to_s2_low_mv": r((floor - ASSUME["s2_low_v"]) * 1e3, 2),
        "meets_s2": floor >= ASSUME["s2_low_v"],
        "basis": "first-order: R_SSL = 1/(f_sw C_fly) and R_FSL both scale as 1/k at constant f_sw, so the "
                 "recorded 4.62248 V floor carries over; the off-die flying path adds 2(ESR + 2 pi f_sw ESL) "
                 "per phase, which does not scale",
    }
    c_base = capacitance_pf({40: 109})
    q_base = c_base * 1e-12 * ASSUME["s2_low_v"]
    i_chg_base = (2 * vin - ASSUME["s2_low_v"] / 2) / r_total
    c_on = capacitance_pf(units["reservoir"])
    c_ext = ASSUME["ext_cout_nf"] * 1e3 if reservoir_off else 0.0
    i_chg = i_chg_base * k
    t_chg = (c_on + c_ext) * 1e-12 * ASSUME["s2_low_v"] / i_chg
    t_fixed = [e * 1e-6 - q_base / i_chg_base for e in anchors["en_entry_us"]]
    t_en = [t + t_chg for t in t_fixed]
    c_max = i_chg * (ASSUME["s4_limit_us"] * 1e-6 - t_fixed[1]) / ASSUME["s2_low_v"]
    s4 = {
        "c_out_total_pf": r(c_on + c_ext, 3),
        "i_chg_ma": r(i_chg * 1e3, 3),
        "t_en_us": [r(t * 1e6, 5) for t in t_en],
        "c_out_max_for_s4_nf": r(c_max * 1e9, 3),
        "meets_s4": t_en[1] <= ASSUME["s4_limit_us"] * 1e-6,
        "basis": "first-order: t_EN = t_fixed + C_out 4.5 V / I_chg with I_chg = (2 VIN - 2.25 V)/R_out scaled "
                 "by k; t_fixed is the measured EN entry minus the baseline charge term and does not scale",
    }
    f_edge = 1 / (math.pi * ASSUME["delivery_edge_ns"] * 1e-9)
    z_l = 2 * math.pi * f_edge * ASSUME["bond_esl_nh"] * 1e-9
    esl_pf = 1 / ((2 * math.pi * fsw) ** 2 * ASSUME["bond_esl_nh"] * 1e-9) * 1e12

    def ripple(current, c_res, external):
        c_eff = c_res + (esl_pf if external else 0.0)
        at_edge = 1 / (2 * math.pi * f_edge * c_res * 1e-12) if c_res else float("inf")
        if external:
            at_edge = at_edge * z_l / (at_edge + z_l) if math.isfinite(at_edge) else z_l
        return (current / (2 * fsw * c_eff * 1e-12) * 1e3,
                ASSUME["delivery_peak_factor"] * current * at_edge * 1e3)

    base_f, base_e = ripple(base_i, c_base, False)
    loop_factor = anchors["hold_swing_max_mv"] / (base_f + base_e)
    fsw_term, edge_term = ripple(i_load, c_on, reservoir_off)
    total = loop_factor * (fsw_term + edge_term)
    s5 = {
        "ripple_fsw_mv": r(loop_factor * fsw_term, 2),
        "ripple_edge_mv": r(loop_factor * edge_term, 2),
        "ripple_total_mv": r(total, 2),
        "meets_s5": total <= ASSUME["s5_limit_mv"],
        "loop_factor": r(loop_factor, 4),
        "esl_equivalent_pf": r(esl_pf, 1),
        "basis": "first-order: I/(2 f_sw C_eff) plus the delivery-edge spike I_peak |Z_C || 2 pi f_edge ESL|, "
                 "with C_eff = C_on + 1/(omega^2 ESL) for an off-die reservoir; the sum is scaled by the "
                 "ratio that reproduces the recorded 40.19 mV hold swing at the baseline",
    }
    peak = anchors["no_load_setpoint_v"] + (anchors["release_1ns_max_v"] - anchors["no_load_setpoint_v"]) \
        * k * c_base / (c_on + c_ext)
    s8 = {
        "no_load_shunt_ma": r(anchors["unloaded_shunt_a_max_ma"] * k, 3),
        "release_1ns_peak_v": r(peak, 5),
        "margin_to_s8_mv": r((ASSUME["s8_limit_v"] - peak) * 1e3, 2),
        "meets_s8": peak <= ASSUME["s8_limit_v"],
        "basis": "first-order: the shunt current and the release charge both scale with k, so the recorded "
                 "5.50468 V 1 ns release peak carries over; an off-die reservoir lowers it in proportion to "
                 "total C, unverified against a loop compensated for the on-die reservoir",
    }
    return {"S2": s2, "S4": s4, "S5": s5, "S8": s8}


def build_report():
    anchors = measured_anchors()
    units = mim_units()
    dbu, top, bbox, cells = gds_bbox(COUPON)
    coupon_um = [(bbox[2] - bbox[0]) * dbu, (bbox[3] - bbox[1]) * dbu]
    assert [r(x, 1) for x in coupon_um] == [804.4, 550.0], coupon_um
    k = ASSUME["demo_load_ma"] / ASSUME["base_load_ma"]
    cell = PAD_LEF["gf180mcu_fd_io__asig_5p0"]
    pad_mm2 = cell[0] * cell[1] / 1e6
    inventory = {
        "baseline": {
            "units": {role: sum(c.values()) for role, c in units.items()},
            "by_size": {role: {str(s): n for s, n in sorted(c.items())} for role, c in units.items()},
            "plates_mm2": r(sum(s * s * n for c in units.values() for s, n in c.items()) / 1e6, 6),
        },
    }
    demo_units = scaled_units(units, k, False, False)
    inventory["demo_scale_k"] = k
    inventory["demo_units_rule"] = (
        "flying and reservoir units become ceil(n k); the 16-unit clock-rail bypass becomes ceil(16 k); "
        "timing, bandgap, bypass-cross and shunt compensation units do not change")
    inventory["demo"] = {
        "units": {role: sum(c.values()) for role, c in demo_units.items()},
        "by_size": {role: {str(s): n for s, n in sorted(c.items())} for role, c in demo_units.items()},
        "plates_mm2": r(sum(s * s * n for c in demo_units.values() for s, n in c.items()) / 1e6, 6),
    }
    options = []
    for oid, name, flying_off, reservoir_off in OPTIONS:
        entry = {"id": oid, "name": name, "flying_off_die": flying_off, "reservoir_off_die": reservoir_off}
        for label, scale in (("demo", k), ("baseline_10ma", 1.0)):
            u = scaled_units(units, scale, flying_off, reservoir_off)
            c = core(scale, u, coupon_um if (scale == 1.0 and not flying_off and not reservoir_off)
                     else coupon_outline(u))
            pads = pads_for(flying_off, reservoir_off)
            nominal_flying = capacitance_pf({40: math.ceil(112 * scale)})
            i_load = ASSUME["demo_load_ma"] if scale == k else ASSUME["base_load_ma"]
            dedicated = sum(1 for p in pads if p[1] != "supply" or p[0] == "VSS_RET")
            entry[label] = {
                "load_ma": i_load,
                "scale_k": scale,
                **c,
                "mim_units_by_role": {role: sum(v.values()) for role, v in u.items()},
                "pads": {
                    "count": len(pads),
                    "dedicated_count": dedicated,
                    "area_mm2": r(len(pads) * pad_mm2, 6),
                    "marginal_area_in_shared_subslot_mm2": r(dedicated * pad_mm2, 6),
                    "marginal_area_in_fixed_frame_mm2": 0.0,
                },
                "esd": esd_for(flying_off, reservoir_off, anchors),
                "rows": rows(i_load * 1e-3, scale, u, nominal_flying, flying_off, reservoir_off, anchors),
                "electrical_basis": "first-order scaling / analytic estimate; not simulated",
            }
        options.append(entry)
    demo = next(o for o in options if o["id"] == RECOMMENDED)
    floor = shuttle_floor()
    s7_outline = demo["demo"]["core_outline_mm2"]
    s7 = math.ceil(s7_outline * ASSUME["s7_margin"] / ASSUME["s7_step_mm2"] - 1e-9) * ASSUME["s7_step_mm2"]
    pad_area = floor["pad_frame"]["cell_mm2"]
    pitch_mm2 = ASSUME["pitch_um"] ** 2 / 1e6
    by_id = {o["id"]: o for o in options}
    reservoir_units = by_id["on_die"]["demo"]["mim_units_by_role"]["reservoir"]
    reservoir_removed = reservoir_units - by_id["ext_reservoir"]["demo"]["mim_units_by_role"]["reservoir"]
    flying_units = by_id["on_die"]["demo"]["mim_units_by_role"]["flying"]
    on_die_pads = by_id[RECOMMENDED]["demo"]["pads"]["count"]
    base_reservoir = by_id[RECOMMENDED]["baseline_10ma"]["mim_units_by_role"]["reservoir"]
    report = {
        "schema": "gf180-charge-pump/demo-variant/1",
        "issue": 86,
        "basis": {
            "netlists": {p.name: sha256(p) for p in (ORIGINAL, REGULATORS)},
            "coupon_gds": {"file": "sim/active-regulation/records/capacitors.gds", "sha256": sha256(COUPON),
                           "dbu_um": dbu, "top_cell": top, "bbox_um": [r(x, 1) for x in coupon_um],
                           "cells": cells},
            "record_sha256": {n: sha256(RECORDS / f"{n}.json") for n in
                              ("pvt", "mim-cross", "cold-start", "host-pulses")},
            "clock_cap_screen_sha256": {n: sha256(SIM / "clock-cap-screen" / "records" / f"{n}.json")
                                        for n in ("capacitance", "terminal-stress")},
        },
        "sources": {
            "precheck": PRECHECK, "template": TEMPLATE, "pdk": PDK,
            "check_size": CHECK_SIZE, "slot_0p5x0p5": SLOT, "pad_lef_um": PAD_LEF,
            "guard_ring": GUARD_RING, "asig_5p0": ASIG_5P0,
        },
        "not_public": NOT_PUBLIC,
        "assumptions": {
            **ASSUME,
            # Option 3 and 4 flying path: the S2 R_SSL term uses the on-die-equivalent capacitance
            # of the removed flying bank; no larger discrete part is assumed (biases against off-die).
            "ext_cfly_pf": r(capacitance_pf({40: math.ceil(112 * k)}), 3),
        },
        "scaled_devices": scaled_instances(),
        "measured_anchors": anchors,
        "shuttle_floor": floor,
        "mim_inventory": inventory,
        "options": options,
        "recommendation": {
            "option": RECOMMENDED,
            "name": demo["name"],
            "reasons": {
                "on_die": "Smallest core with every node above VDD kept on-die; no ESD-domain change.",
                "ext_reservoir": (
                    f"Removes {reservoir_removed} of {reservoir_units} on-die reservoir units "
                    f"({reservoir_removed * pitch_mm2:.6f} mm² at pitch) for one VOUT pad cell ({pad_area:.6f} mm²) "
                    "plus its return, a net area increase, and the 5 V VOUT pad needs the gf180mcu_ocd_io ring "
                    "at DVDD >= 5.5 V."),
                "ext_flying": (
                    f"Four pad cells ({4 * pad_area:.6f} mm²) against {flying_units} on-die units "
                    f"({flying_units * pitch_mm2:.6f} mm² at pitch); gf180mcu_fd_io__asig_5p0 D3 clamps the "
                    "boosted plate near 3.9 V, and the plates peak at 5.945 V, above a 5.5 V ring domain."),
                "ext_both": "Combines the pad area and the unresolved ESD path of both off-die options.",
            },
            "scale_up_note": (
                f"At the 10 mA scale the reservoir trade flips: the {base_reservoir}-unit reservoir is "
                f"{base_reservoir * pitch_mm2:.3f} mm² at pitch inside the "
                f"{by_id[RECOMMENDED]['baseline_10ma']['mim_coupon_mm2']:.6f} mm² committed coupon, against "
                f"one {pad_area:.6f} mm² pad, so the scale-up record should evaluate an off-die reservoir "
                "first."),
            "on_die_pads": on_die_pads,
        },
        "pad_budget": {
            "per_option": {
                o["id"]: {
                    "list": [{"name": n, "class": cls, "placement": note}
                             for n, cls, note in pads_for(o["flying_off_die"], o["reservoir_off_die"])],
                    "count": o["demo"]["pads"]["count"],
                    "delta_vs_on_die": o["demo"]["pads"]["count"] - on_die_pads,
                }
                for o in options
            },
            "minimum_active_pads_on_die": [{"name": n, "class": cls, "placement": note}
                                           for n, cls, note in PADS_ON_DIE],
            "dvdd_dvss_domain": {
                "gf180mcu_fd_io": "DVDD = VDD = VIN and DVSS = VSS; no extra pads.",
                "gf180mcu_ocd_io": "DVDD >= 5.5 V from the board on the frame dvdd pads, VDD = VIN 3.3 V on "
                                   "the frame vdd pad, DVSS = VSS; an extra board supply, not an extra pad.",
            },
        },
        "s7_restatement": {
            "status": "proposed",
            "withdrawn": "PR #6 S7 core area <= 0.50 mm², withdrawn by operator ruling r21-ws6 (2026-11-29)",
            "proposed_s7_mm2": s7,
            "basis": (f"first-order core outline {s7_outline:.6f} mm² (PCell-pitch MIM coupon, first-order "
                      "active allowance and 26 µm block guard ring) times a 1.25 margin, rounded up to "
                      "0.05 mm²"),
            "includes": "all on-die capacitors and the block guard ring; excludes the pad ring and the seal ring",
            "baseline_reference_core_mm2": by_id[RECOMMENDED]["baseline_10ma"]["core_outline_mm2"],
            "baseline_coupon_plus_active_mm2": r(by_id[RECOMMENDED]["baseline_10ma"]["mim_coupon_mm2"]
                                                 + by_id[RECOMMENDED]["baseline_10ma"]["active_block_mm2"], 6),
            "companion_rows": {
                "S3": f">= {ASSUME['demo_load_ma']:g} mA continuous for >= 10 µs (was >= 10 mA)",
                "S2": f"4.5-5.5 V at {ASSUME['demo_load_ma']:g} mA instead of 10 mA; the window is unchanged",
                "S4": "<= 10 µs unchanged; an off-die reservoir is bounded by c_out_max_for_s4_nf",
                "S5": "<= 100 mV p-p unchanged at the demo load",
                "S8": "<= 5.5 V unchanged; the recorded 5.50468 V 1 ns release peak is inherited",
            },
        },
        "scope_delta": {
            "demonstrates": [
                "3.3 V to about 5.0 V closed-loop regulated step-up with bandgap-referenced shunt regulation",
                "Unloaded limiting at <= 5.5 V (S8), with the recorded 5.50468 V 1 ns release peak inherited",
                "EN startup from a discharged reservoir (S4)",
                "Pulsed-load response from an on-die switched load at 1 mA host-style pulses",
                "Terminal voltages within 3.3 V / 6.0 V ratings (S6) as a goal: the candidate fails S6 as "
                "recorded on PR #6, and RC scaling preserves every terminal voltage, so the demo inherits that",
            ],
            "cut_or_deferred": [
                "The on-die 10 mA MIM bank (112 flying and 109 reservoir units) and its 0.442420 mm² coupon",
                "Optional CLK_EXT and TRIM[1:0] pins",
                "The stretch programmable output and the >= 20 mA stretch",
                "Full on-die scaling to the 10 mA target; a routed core, DRC and LVS",
                "A PGOOD comparator: status is the divided VOUT on VOUT_SENSE",
            ],
        },
    }
    d = demo["demo"]
    report["headline"] = {
        "slot_die": f"{floor['die_um'][0]:g} × {floor['die_um'][1]:g} µm",
        "slot_die_mm2": f"{floor['die_mm2']:.6f} mm²",
        "slot_core": f"{floor['core_um'][0]:g} × {floor['core_um'][1]:g} µm",
        "slot_core_mm2": f"{floor['core_mm2']:.6f} mm²",
        "slot_pads": f"{floor['pad_frame']['count']} fixed pad positions",
        "pad_cell": f"{floor['pad_frame']['cell_um'][0]:g} × {floor['pad_frame']['cell_um'][1]:g} µm",
        "pad_cell_mm2": f"{pad_area:.6f} mm²",
        "demo_core_outline": f"{d['core_outline_um'][0]:.1f} × {d['core_outline_um'][1]:.1f} µm",
        "demo_core_mm2": f"{d['core_outline_mm2']:.6f} mm²",
        "demo_mim_units": f"{d['mim_units']} MIM units",
        "demo_mim_plates": f"{d['mim_plates_mm2']:.6f} mm²",
        "demo_coupon": f"{d['mim_coupon_um'][0]:.1f} × {d['mim_coupon_um'][1]:.1f} µm",
        "demo_active_block": f"{d['active_block_mm2']:.6f} mm²",
        "demo_pads": f"{on_die_pads} active pads",
        "s7_proposed": f"≤ {s7:.2f} mm²",
        "demo_load": f"{ASSUME['demo_load_ma']:g} mA",
        "recommended": "All on-die",
        "baseline_coupon": f"{coupon_um[0]:.1f} × {coupon_um[1]:.1f} µm",
    }
    return report


def verify_pdk(root):
    """Names of embedded PDK constants that disagree with an installed gf180mcuD variant directory."""
    mismatches = []
    lef = root / "libs.ref/gf180mcu_fd_io/lef"
    for cell, size in PAD_LEF.items():
        found = re.search(r"^\s*SIZE\s+([\d.]+)\s+BY\s+([\d.]+)", (lef / f"{cell}.lef").read_text(), re.M)
        if not found or [float(found[1]), float(found[2])] != size:
            mismatches.append(cell)
    deck = (root / GUARD_RING["deck"]).read_text()
    for rule, info in GUARD_RING.items():
        if rule == "deck":
            continue
        found = re.search(rf"^  # Rule {re.escape(rule)}: [^\n]*?(\d+)\s*$", deck, re.M)
        if not found or int(found[1]) != info["um"]:
            mismatches.append(rule)
    cdl = (root / ASIG_5P0["file"]).read_text()
    if ASIG_5P0["subckt"] not in cdl or not all(" ".join(d) in cdl for d in ASIG_5P0["devices"]):
        mismatches.append("asig_5p0")
    return mismatches


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true",
                        help="compare with the committed report instead of writing it")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args(argv)
    text = json.dumps(build_report(), indent=2, ensure_ascii=False) + "\n"
    if args.check:
        if args.output.read_text() != text:
            print(f"{args.output} is stale; run python3 sim/active-regulation/demo_variant.py",
                  file=sys.stderr)
            return 1
        print(f"{args.output} matches")
        return 0
    args.output.write_text(text)
    print(f"wrote {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
