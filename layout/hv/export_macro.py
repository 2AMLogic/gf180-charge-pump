"""Export pad-free, origin-(0,0) LibreLane macro views for CHARGE_PUMP_HV and 5V fallbacks."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import sys
import tempfile

from klayout import db

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from layout import generate_layout as g  # noqa: E402
from layout.hv.port_spacing import vout_spacing  # noqa: E402

PORTS = ("vdd", "vss", "en", "vout", "pgood")
LOW_VOLTAGE = tuple(port for port in PORTS if port != "vout")

PIN_SPECS = {
    "vdd": {"lef_dir": "INOUT", "lef_use": "POWER", "verilog_dir": "inout"},
    "vss": {"lef_dir": "INOUT", "lef_use": "GROUND", "verilog_dir": "inout"},
    "en": {"lef_dir": "INPUT", "lef_use": "SIGNAL", "verilog_dir": "input"},
    "vout": {"lef_dir": "INOUT", "lef_use": "SIGNAL", "verilog_dir": "inout"},
    "pgood": {"lef_dir": "OUTPUT", "lef_use": "SIGNAL", "verilog_dir": "output"},
}

# Metal thicknesses (um) from gf180mcu_fd_sc_mcu7t5v0__nom.tlef (5LM 11K variant D).
METAL_THICKNESS_UM = {
    "Metal1": 0.54,
    "Metal2": 0.54,
    "Metal3": 0.54,
    "Metal4": 0.54,
    "Metal5": 1.19,
}

WIDE_METAL5_HALO_UM = 0.600  # Rule MT.2b spacing around 20x20 um Metal5 boundary pins


@dataclass(frozen=True)
class VariantSpec:
    """A source stream and the macro views drawn from it.

    ``vout_port_gap_um`` is set only where ``vout`` leaves alone, at least that far (um) from every
    other port: a design choice where the deck has no voltage-dependent spacing, never a foundry rating.
    """

    key: str
    default_macro_name: str
    source_gds: Path
    expected_source_sha256: str
    source_spice: Path
    top_subckt: str
    allow_ldmos: bool
    rotate_90_ccw: bool
    patch_5v_drc: bool
    respace_pad_vias: bool
    expected_size_um: tuple[float, float]
    vout_port_gap_um: float | None = None


VARIANTS: dict[str, VariantSpec] = {
    "hv": VariantSpec(
        key="hv",
        default_macro_name="charge_pump_hv_macro",
        source_gds=HERE / "charge_pump_hv.gds",
        expected_source_sha256="f80a1a6afe1ef7aade727f9c6a3eab79654a336ee2fb80c1beb32aeb3c04f3ad",
        source_spice=ROOT / "design" / "charge_pump_hv.spice",
        top_subckt="charge_pump_hv",
        allow_ldmos=True,
        rotate_90_ccw=False,
        patch_5v_drc=False,
        respace_pad_vias=False,
        expected_size_um=(838.710, 1034.250),
        vout_port_gap_um=20.0,
    ),
    "5v_compact": VariantSpec(
        # Physically routed 5V compact pump (layout/charge_pump.gds is label-connected only).
        key="5v_compact",
        default_macro_name="charge_pump_5v_compact_macro",
        source_gds=ROOT / "layout" / "packing" / "routed" / "charge_pump.gds",
        expected_source_sha256="5a7c23c048486cb10b6fca64fbe919bac8d6420779778a1fc03fe6dddcc15c38",
        source_spice=ROOT / "design" / "charge_pump.spice",
        top_subckt="charge_pump",
        allow_ldmos=False,
        rotate_90_ccw=True,
        patch_5v_drc=True,
        respace_pad_vias=True,
        expected_size_um=(558.430, 978.120),
    ),
}


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _grid_um(value: float) -> float:
    return round(round(float(value) / 0.005) * 0.005, 3)


def subtract_boxes_to_rects(
    outer: tuple[float, float, float, float],
    cutouts: list[tuple[float, float, float, float]],
) -> list[tuple[float, float, float, float]]:
    """Partition ``outer - union(cutouts)`` into minimal non-overlapping axis-aligned rectangles."""
    ox0, oy0, ox1, oy1 = (_grid_um(v) for v in outer)
    clipped: list[tuple[float, float, float, float]] = []
    for cx0, cy0, cx1, cy1 in cutouts:
        x0 = max(ox0, _grid_um(min(cx0, cx1)))
        y0 = max(oy0, _grid_um(min(cy0, cy1)))
        x1 = min(ox1, _grid_um(max(cx0, cx1)))
        y1 = min(oy1, _grid_um(max(cy0, cy1)))
        if x0 < x1 and y0 < y1:
            clipped.append((x0, y0, x1, y1))

    xs = sorted({ox0, ox1, *(b[0] for b in clipped), *(b[2] for b in clipped)})
    ys = sorted({oy0, oy1, *(b[1] for b in clipped), *(b[3] for b in clipped)})

    active_by_col: dict[tuple[float, float], tuple[float, float]] = {}
    finished: list[tuple[float, float, float, float]] = []

    for yi in range(len(ys) - 1):
        y0, y1 = ys[yi], ys[yi + 1]
        ym = 0.5 * (y0 + y1)
        row_runs: list[tuple[float, float]] = []
        run_start: float | None = None
        for xi in range(len(xs) - 1):
            x0, x1 = xs[xi], xs[xi + 1]
            xm = 0.5 * (x0 + x1)
            in_cut = any(
                cx0 < xm < cx1 and cy0 < ym < cy1 for cx0, cy0, cx1, cy1 in clipped
            )
            if not in_cut:
                if run_start is None:
                    run_start = x0
            elif run_start is not None:
                row_runs.append((run_start, x0))
                run_start = None
        if run_start is not None:
            row_runs.append((run_start, xs[-1]))

        next_active: dict[tuple[float, float], tuple[float, float]] = {}
        row_set = set(row_runs)
        for xspan, (ay0, ay1) in active_by_col.items():
            if xspan in row_set and abs(ay1 - y0) < 1e-9:
                next_active[xspan] = (ay0, y1)
            else:
                finished.append((xspan[0], ay0, xspan[1], ay1))
        for xspan in row_runs:
            if xspan not in next_active:
                next_active[xspan] = (y0, y1)
        active_by_col = next_active

    for xspan, (ay0, ay1) in active_by_col.items():
        finished.append((xspan[0], ay0, xspan[1], ay1))

    return sorted(finished, key=lambda r: (r[1], r[0], r[3], r[2]))


def _apply_5v_drc_fixes(layout: db.Layout, *, respace_pad_vias: bool) -> None:
    """Apply unit-cell Dualgate/SAB fixes and clear internal M1 pin labels for native 90e033b DRC/LVS."""
    li_poly = layout.find_layer(30, 0)
    li_dg = layout.find_layer(55, 0)
    li_sab = layout.find_layer(49, 0)
    li_res_mk = layout.find_layer(110, 5)
    li_m1_lbl = layout.find_layer(34, 10)

    for cell in layout.each_cell():
        if li_m1_lbl is not None:
            cell.shapes(li_m1_lbl).clear()
        if "_06V0_" in cell.name and li_dg is not None and li_poly is not None:
            dg_shapes = cell.shapes(li_dg)
            poly_shapes = cell.shapes(li_poly)
            if not dg_shapes.is_empty() and not poly_shapes.is_empty():
                dg_box = db.Region(dg_shapes).bbox()
                poly_box = db.Region(poly_shapes).bbox()
                dg_shapes.insert(
                    db.Box(
                        min(dg_box.left, poly_box.left - 400),
                        min(dg_box.bottom, poly_box.bottom - 400),
                        max(dg_box.right, poly_box.right + 400),
                        max(dg_box.top, poly_box.top + 400),
                    )
                )
        if li_sab is not None and li_res_mk is not None:
            sab_shapes = cell.shapes(li_sab)
            res_shapes = cell.shapes(li_res_mk)
            if not sab_shapes.is_empty() and not res_shapes.is_empty():
                sab_box = db.Region(sab_shapes).bbox()
                if sab_box.area() < 2_000_000:
                    half = g.on_grid(math.ceil(1_000_000 / sab_box.width()) + g.GRID)
                    sab_shapes.insert(
                        db.Box(
                            sab_box.left,
                            sab_box.center().y - half,
                            sab_box.right,
                            sab_box.center().y + half,
                        )
                    )

    if respace_pad_vias:
        top = layout.top_cell()
        li_m5_lbl = layout.find_layer(81, 10)
        pad_centers = [
            (s.text.x, s.text.y)
            for s in top.shapes(li_m5_lbl).each()
            if s.is_text() and s.text.string in PORTS
        ]
        # Replace 0.60 um-pitch (0.34 um space < Vn.2b 0.36 um) 4x4 pad via clusters
        # with 0.62 um-pitch (0.36 um space) 4x4 clusters centered on each pad landing.
        offsets = (-930, -310, 310, 930)  # Centers for 260 nm cuts at 620 nm pitch
        for ln, dt in ((40, 0), (41, 0)):
            li_via = layout.find_layer(ln, dt)
            if li_via is None:
                continue
            shapes = top.shapes(li_via)
            for cx, cy in pad_centers:
                window = db.Box(cx - 2000, cy - 2000, cx + 2000, cy + 2000)
                to_delete = [
                    s
                    for s in shapes.each_overlapping(window)
                    if s.bbox().inside(window)
                ]
                if len(to_delete) == 16:
                    for s in to_delete:
                        shapes.erase(s)
                    for dx in offsets:
                        for dy in offsets:
                            shapes.insert(
                                db.Box(
                                    cx + dx - 130,
                                    cy + dy - 130,
                                    cx + dx + 130,
                                    cy + dy + 130,
                                )
                            )


def _extract_boundary_pins(layout: db.Layout, top: db.Cell) -> list[dict]:
    """Read and validate the five Metal5 boundary pins in port order."""
    dbu = layout.dbu
    outline = top.bbox()
    li_m5 = layout.find_layer(81, 0)
    li_m5_lbl = layout.find_layer(81, 10)
    if li_m5 is None or li_m5_lbl is None:
        raise g.DesignError(
            "Macro layout is missing Metal5 (81/0) or Metal5/LABEL (81/10)"
        )

    m5_merged = db.Region(top.begin_shapes_rec(li_m5)).merged()
    labels_by_name: dict[str, db.Point] = {}
    for shape in top.shapes(li_m5_lbl).each():
        if shape.is_text():
            name = shape.text.string
            if name in labels_by_name:
                raise g.DesignError(f"Duplicate Metal5/LABEL text for {name!r}")
            labels_by_name[name] = db.Point(shape.text.x, shape.text.y)

    if set(labels_by_name) != set(PORTS):
        raise g.DesignError(
            f"Expected Metal5/LABEL pins {list(PORTS)}, got {sorted(labels_by_name)}"
        )

    pins: list[dict] = []
    for name in PORTS:
        pt = labels_by_name[name]
        containing = [
            poly
            for poly in m5_merged.each()
            if poly.bbox().contains(pt) and poly.inside(pt)
        ]
        if len(containing) != 1:
            raise g.DesignError(
                f"Pin {name!r} at {pt} matched {len(containing)} Metal5 polygons"
            )
        poly = containing[0]
        if not poly.is_box():
            raise g.DesignError(
                f"Pin {name!r} Metal5 landing is not rectangular: {poly}"
            )
        box = poly.bbox()
        touches_boundary = (
            box.left == outline.left
            or box.right == outline.right
            or box.bottom == outline.bottom
            or box.top == outline.top
        )
        if not touches_boundary:
            raise g.DesignError(
                f"Pin {name!r} box {box} is not flush with macro boundary {outline}"
            )

        edges = []
        if box.top == outline.top:
            edges.append("north")
        if box.bottom == outline.bottom:
            edges.append("south")
        if box.left == outline.left:
            edges.append("west")
        if box.right == outline.right:
            edges.append("east")

        pins.append(
            {
                "name": name,
                "layer": "Metal5",
                "gds_layer": [81, 0],
                "label_layer": [81, 10],
                "direction": PIN_SPECS[name]["lef_dir"],
                "use": PIN_SPECS[name]["lef_use"],
                "verilog_dir": PIN_SPECS[name]["verilog_dir"],
                "label_xy_um": [round(pt.x * dbu, 3), round(pt.y * dbu, 3)],
                "rect_um": [
                    round(box.left * dbu, 3),
                    round(box.bottom * dbu, 3),
                    round(box.right * dbu, 3),
                    round(box.top * dbu, 3),
                ],
                "box_dbu": box,
                "boundary_edges": edges,
            }
        )
    return pins


def _flat_netlist(layout: db.Layout, top: db.Cell):
    """Flatten ``top``'s device and conductor materials and extract its connectivity.

    Returns ``(l2n, circuit, layers)``: the netlist tracer, its top circuit, and each registered
    material as a layer of the flat layout.
    """
    dbu = layout.dbu

    def flat_region(layer: int, datatype: int) -> db.Region:
        idx = layout.find_layer(layer, datatype)
        if idx is None:
            return db.Region()
        return db.Region(top.begin_shapes_rec(idx)).merged()

    comp = flat_region(22, 0)
    dnwell = flat_region(12, 0)
    nwell = flat_region(21, 0)
    lvpwell = flat_region(204, 0)
    dualgate = flat_region(55, 0)
    poly2 = flat_region(30, 0)
    nplus = flat_region(32, 0)
    pplus = flat_region(31, 0)
    res_mk = flat_region(110, 5)
    fusetop = flat_region(75, 0)
    contact = flat_region(33, 0)
    m1 = flat_region(34, 0)
    v1 = flat_region(35, 0)
    m2 = flat_region(36, 0)
    v2 = flat_region(38, 0)
    m3 = flat_region(42, 0)
    v3 = flat_region(40, 0)
    m4 = flat_region(46, 0)
    v4_all = flat_region(41, 0)
    v4_con = (
        v4_all - fusetop
    )  # Exclude MIM capacitor top-plate Via4 from M4<->M5 shorting
    m5 = flat_region(81, 0)

    all_nwell = (dnwell - lvpwell) | nwell
    ncomp = comp & nplus
    pcomp = comp & pplus
    tgate = (poly2 & comp) - res_mk
    nom_gate = tgate - dualgate
    thick_gate = tgate & dualgate
    poly_con = poly2 - res_mk
    n_diode = (ncomp - poly2) - all_nwell - res_mk
    p_diode = ((pcomp - poly2) & nwell) - res_mk
    ntap = (ncomp & nwell) - res_mk

    flat_ly = db.Layout()
    flat_ly.dbu = dbu
    flat_top = flat_ly.create_cell(top.name)
    next_layer_no = 1

    def insert_flat(region: db.Region) -> int:
        nonlocal next_layer_no
        li = flat_ly.layer(next_layer_no, 0)
        next_layer_no += 1
        flat_top.shapes(li).insert(region)
        return li

    li_nom_gate = insert_flat(nom_gate)
    li_thick_gate = insert_flat(thick_gate)
    li_poly_con = insert_flat(poly_con)
    li_n_diode = insert_flat(n_diode)
    li_p_diode = insert_flat(p_diode)
    li_ntap = insert_flat(ntap)
    li_nwell = insert_flat(nwell)
    li_contact = insert_flat(contact)
    li_m1 = insert_flat(m1)
    li_v1 = insert_flat(v1)
    li_m2 = insert_flat(m2)
    li_v2 = insert_flat(v2)
    li_m3 = insert_flat(m3)
    li_v3 = insert_flat(v3)
    li_m4 = insert_flat(m4)
    li_v4 = insert_flat(v4_con)
    li_m5 = insert_flat(m5)

    li_lbl_src = layout.find_layer(81, 10)
    li_lbl_dst = flat_ly.layer(next_layer_no, 0)
    for s in top.shapes(li_lbl_src).each():
        if s.is_text():
            flat_top.shapes(li_lbl_dst).insert(s.text)

    l2n = db.LayoutToNetlist(db.RecursiveShapeIterator(flat_ly, flat_top, []))

    def reg_layer(li: int, name: str):
        return l2n.make_layer(li, name)

    l_nom_gate = reg_layer(li_nom_gate, "nom_gate")
    l_thick_gate = reg_layer(li_thick_gate, "thick_gate")
    l_poly_con = reg_layer(li_poly_con, "poly_con")
    l_n_diode = reg_layer(li_n_diode, "n_diode")
    l_p_diode = reg_layer(li_p_diode, "p_diode")
    l_ntap = reg_layer(li_ntap, "ntap")
    l_nwell = reg_layer(li_nwell, "nwell")
    l_contact = reg_layer(li_contact, "contact")
    l_m1 = reg_layer(li_m1, "m1")
    l_v1 = reg_layer(li_v1, "v1")
    l_m2 = reg_layer(li_m2, "m2")
    l_v2 = reg_layer(li_v2, "v2")
    l_m3 = reg_layer(li_m3, "m3")
    l_v3 = reg_layer(li_v3, "v3")
    l_m4 = reg_layer(li_m4, "m4")
    l_v4 = reg_layer(li_v4, "v4")
    l_m5 = reg_layer(li_m5, "m5")
    l_m5_lbl = l2n.make_text_layer(li_lbl_dst, "m5_lbl")

    l2n.connect(l_poly_con, l_nom_gate)
    l2n.connect(l_poly_con, l_thick_gate)
    l2n.connect(l_poly_con, l_contact)
    l2n.connect(l_n_diode, l_contact)
    l2n.connect(l_p_diode, l_contact)
    l2n.connect(l_ntap, l_contact)
    l2n.connect(l_ntap, l_nwell)
    l2n.connect(l_contact, l_m1)
    l2n.connect(l_m1, l_v1)
    l2n.connect(l_v1, l_m2)
    l2n.connect(l_m2, l_v2)
    l2n.connect(l_v2, l_m3)
    l2n.connect(l_m3, l_v3)
    l2n.connect(l_v3, l_m4)
    l2n.connect(l_m4, l_v4)
    l2n.connect(l_v4, l_m5)
    l2n.connect(l_m5, l_m5_lbl)
    l2n.extract_netlist()

    circuit = l2n.netlist().circuit_by_name(flat_top.name)
    materials = [
        ("nom_gate", l_nom_gate), ("thick_gate", l_thick_gate), ("n_diode", l_n_diode),
        ("p_diode", l_p_diode), ("Metal1", l_m1), ("Via1", l_v1), ("Metal2", l_m2), ("Via2", l_v2),
        ("Metal3", l_m3), ("Via3", l_v3), ("Metal4", l_m4), ("Via4", l_v4), ("Metal5", l_m5),
    ]
    return l2n, circuit, dict(materials)


def _extract_antenna_metrics(l2n, circuit, layers: dict, dbu: float) -> dict[str, dict]:
    """Extract flat GDS gate-oxide, diffusion-diode, metal-perimeter, and via-cut areas per pin."""
    metals = [(name, layers[name]) for name in ("Metal1", "Metal2", "Metal3", "Metal4", "Metal5")]
    cuts = [(name, layers[name]) for name in ("Via1", "Via2", "Via3", "Via4")]

    metrics: dict[str, dict] = {}
    for pin_name in PORTS:
        net = circuit.net_by_name(pin_name)
        if net is None:
            raise g.DesignError(f"Failed to trace antenna net for pin {pin_name!r}")
        nom_a = l2n.shapes_of_net(net, layers["nom_gate"], True).merged().area() * dbu**2
        thick_a = l2n.shapes_of_net(net, layers["thick_gate"], True).merged().area() * dbu**2
        nd_a = l2n.shapes_of_net(net, layers["n_diode"], True).merged().area() * dbu**2
        pd_a = l2n.shapes_of_net(net, layers["p_diode"], True).merged().area() * dbu**2

        metal_side_areas: dict[str, float] = {}
        for m_name, m_lyr in metals:
            reg = l2n.shapes_of_net(net, m_lyr, True).merged()
            if not reg.is_empty():
                perim_um = reg.perimeter() * dbu
                metal_side_areas[m_name] = round(
                    perim_um * METAL_THICKNESS_UM[m_name], 6
                )

        cut_areas: dict[str, float] = {}
        for c_name, c_lyr in cuts:
            reg = l2n.shapes_of_net(net, c_lyr, True).merged()
            if not reg.is_empty():
                cut_areas[c_name] = round(reg.area() * dbu**2, 6)

        metrics[pin_name] = {
            "nom_gate_area_um2": round(nom_a, 6),
            "thick_gate_area_um2": round(thick_a, 6),
            "gate_area_um2": round(nom_a + thick_a, 6),
            "diff_area_um2": round(nd_a + pd_a, 6),
            "partial_metal_side_area_um2": metal_side_areas,
            "partial_cut_area_um2": cut_areas,
        }
    return metrics


def _extract_vout_separation(
    l2n, top_name: str, layers: dict, pins: list[dict], gap_um: float, dbu: float
) -> dict:
    """``vout`` alone on its edge and ``gap_um`` from every other port, with its distances to
    the 3.3 V ports.

    The tracer is extracted again with abutting shapes of one layer joined, so a net split at a
    touched edge in the antenna extraction is one island here.
    """
    edges = {pin["name"]: pin["boundary_edges"] for pin in pins}
    if len(edges["vout"]) != 1:
        raise g.DesignError(f"vout is flush with {len(edges['vout'])} edges: {edges}")
    vout_edge = edges["vout"][0]
    other_edges = {tuple(edges[name]) for name in LOW_VOLTAGE}
    if len(other_edges) != 1 or vout_edge in next(iter(other_edges)):
        raise g.DesignError(
            f"vout shares its {vout_edge} edge with a 3.3 V port, or the 3.3 V ports span "
            f"several edges: {edges}"
        )
    for layer in layers.values():
        l2n.connect(layer, layer)
    l2n.extract_netlist()
    circuit = l2n.netlist().circuit_by_name(top_name)
    spacing = vout_spacing(l2n, circuit, layers, pins, LOW_VOLTAGE, dbu)
    if spacing["port_gap_um"] < gap_um:
        raise g.DesignError(
            f"vout is {spacing['port_gap_um']} um from {spacing['nearest_port']}, under the "
            f"{gap_um} um kept between them"
        )
    return spacing


def _compute_lef_obs(
    layout: db.Layout,
    top: db.Cell,
    width_um: float,
    height_um: float,
    pins: list[dict],
) -> dict[str, list[tuple[float, float, float, float]]]:
    """Build full M1-M4 OBS and M5 OBS minus verified wide-metal pin access windows."""
    dbu = layout.dbu
    full = (0.0, 0.0, width_um, height_um)
    m5_region = db.Region(top.begin_shapes_rec(layout.find_layer(81, 0))).merged()

    m5_cutouts: list[tuple[float, float, float, float]] = []
    for pin in pins:
        x0, y0, x1, y1 = pin["rect_um"]
        cut = (
            max(0.0, _grid_um(x0 - WIDE_METAL5_HALO_UM)),
            max(0.0, _grid_um(y0 - WIDE_METAL5_HALO_UM)),
            min(width_um, _grid_um(x1 + WIDE_METAL5_HALO_UM)),
            min(height_um, _grid_um(y1 + WIDE_METAL5_HALO_UM)),
        )
        cut_box_dbu = db.Box(
            round(cut[0] / dbu),
            round(cut[1] / dbu),
            round(cut[2] / dbu),
            round(cut[3] / dbu),
        )
        stray_m5 = (m5_region & db.Region(cut_box_dbu)) - db.Region(pin["box_dbu"])
        if not stray_m5.is_empty():
            raise g.DesignError(
                f"Non-pin Metal5 intrudes into {WIDE_METAL5_HALO_UM} um halo of pin {pin['name']!r}"
            )
        m5_cutouts.append(cut)

    return {
        "Metal1": [full],
        "Metal2": [full],
        "Metal3": [full],
        "Metal4": [full],
        "Metal5": subtract_boxes_to_rects(full, m5_cutouts),
    }


def render_lef(
    macro_name: str,
    width_um: float,
    height_um: float,
    pins: list[dict],
    antenna: dict[str, dict],
    obs_by_layer: dict[str, list[tuple[float, float, float, float]]],
) -> str:
    lines = [
        "VERSION 5.7 ;",
        "  NOWIREEXTENSIONATPIN ON ;",
        '  DIVIDERCHAR "/" ;',
        '  BUSBITCHARS "[]" ;',
        f"MACRO {macro_name}",
        "  CLASS BLOCK ;",
        f"  FOREIGN {macro_name} 0.000 0.000 ;",
        "  ORIGIN 0.000 0.000 ;",
        f"  SIZE {width_um:.3f} BY {height_um:.3f} ;",
        "  SYMMETRY X Y R90 ;",
    ]
    for pin in pins:
        name = pin["name"]
        ant = antenna[name]
        lines.append(f"  PIN {name}")
        lines.append(f"    DIRECTION {pin['direction']} ;")
        lines.append(f"    USE {pin['use']} ;")
        if pin["direction"] == "INPUT" or ant["gate_area_um2"] > 0.0:
            lines.append(f"    ANTENNAGATEAREA {ant['gate_area_um2']:.6f} ;")
            for m_layer, side_area in ant["partial_metal_side_area_um2"].items():
                lines.append(
                    f"    ANTENNAPARTIALMETALSIDEAREA {side_area:.6f} LAYER {m_layer} ;"
                )
            for c_layer, cut_area in ant["partial_cut_area_um2"].items():
                lines.append(
                    f"    ANTENNAPARTIALCUTAREA {cut_area:.6f} LAYER {c_layer} ;"
                )
        if pin["use"] == "SIGNAL" and ant["diff_area_um2"] > 0.0:
            lines.append(f"    ANTENNADIFFAREA {ant['diff_area_um2']:.6f} ;")
        x0, y0, x1, y1 = pin["rect_um"]
        lines.extend(
            [
                "    PORT",
                f"      LAYER {pin['layer']} ;",
                f"        RECT {x0:.3f} {y0:.3f} {x1:.3f} {y1:.3f} ;",
                "    END",
                f"  END {name}",
            ]
        )

    lines.append("  OBS")
    for layer_name in ("Metal1", "Metal2", "Metal3", "Metal4", "Metal5"):
        lines.append(f"    LAYER {layer_name} ;")
        for x0, y0, x1, y1 in obs_by_layer[layer_name]:
            lines.append(f"      RECT {x0:.3f} {y0:.3f} {x1:.3f} {y1:.3f} ;")
    lines.extend(
        [
            "  END",
            f"END {macro_name}",
            "END LIBRARY",
        ]
    )
    return "\n".join(lines) + "\n"


def render_verilog(macro_name: str, pins: list[dict]) -> str:
    pwr_pins = [p for p in pins if p["use"] in ("POWER", "GROUND")]
    sig_pins = [p for p in pins if p["use"] == "SIGNAL"]
    lines = [
        "// SPDX-License-Identifier: Apache-2.0",
        f"// Pad-free {macro_name} blackbox for LibreLane / OpenROAD integration.",
        "`default_nettype none",
        "",
        "(* blackbox *)",
        f"module {macro_name} (",
        "`ifdef USE_POWER_PINS",
    ]
    for p in pwr_pins:
        lines.append(f"    {p['verilog_dir']:<6s} wire {p['name']},")
    lines.append("`endif")
    for idx, p in enumerate(sig_pins):
        comma = "," if idx < len(sig_pins) - 1 else ""
        lines.append(f"    {p['verilog_dir']:<6s} wire {p['name']}{comma}")
    lines.extend(
        [
            ");",
            "endmodule",
            "",
            "`default_nettype wire",
        ]
    )
    return "\n".join(lines) + "\n"


def render_liberty(
    macro_name: str, width_um: float, height_um: float, pins: list[dict]
) -> str:
    area = round(width_um * height_um, 3)
    lib_dir = {"INPUT": "input", "OUTPUT": "output", "INOUT": "inout"}
    lines = [
        "/* SPDX-License-Identifier: Apache-2.0 */",
        f"library ({macro_name}) {{",
        "  delay_model : table_lookup ;",
        "  time_unit : 1ns ;",
        "  voltage_unit : 1V ;",
        "  current_unit : 1mA ;",
        "  capacitive_load_unit (1, pf) ;",
        "  pulling_resistance_unit : 1ohm ;",
        "  leakage_power_unit : 1uW ;",
        "  input_threshold_pct_fall : 50.0 ;",
        "  input_threshold_pct_rise : 50.0 ;",
        "  output_threshold_pct_fall : 50.0 ;",
        "  output_threshold_pct_rise : 50.0 ;",
        "  slew_lower_threshold_pct_fall : 30.0 ;",
        "  slew_lower_threshold_pct_rise : 30.0 ;",
        "  slew_upper_threshold_pct_fall : 70.0 ;",
        "  slew_upper_threshold_pct_rise : 70.0 ;",
        "  nom_process : 1.0 ;",
        "  nom_temperature : 25.0 ;",
        "  nom_voltage : 5.0 ;",
        "  voltage_map (vdd, 5.0) ;",
        "  voltage_map (vss, 0.0) ;",
        "",
        f"  cell ({macro_name}) {{",
        f"    area : {area:.3f} ;",
        "    dont_touch : true ;",
        "    dont_use : true ;",
        "    pg_pin (vdd) {",
        "      pg_type : primary_power ;",
        '      voltage_name : "vdd" ;',
        "    }",
        "    pg_pin (vss) {",
        "      pg_type : primary_ground ;",
        '      voltage_name : "vss" ;',
        "    }",
    ]
    for pin in pins:
        if pin["use"] in ("POWER", "GROUND"):
            continue
        lines.append(f"    pin ({pin['name']}) {{")
        lines.append(f"      direction : {lib_dir[pin['direction']]} ;")
        if pin["direction"] in ("INPUT", "INOUT"):
            lines.append("      capacitance : 0.020 ;")
        lines.append("    }")
    lines.extend(["  }", "}"])
    return "\n".join(lines) + "\n"


def foundry_reference(devices, ports, top: str, source_rel: str) -> str:
    """Render flattened SPICE instances in the GF180D foundry LVS runset dialect."""
    rows = [
        f"* GF180D native LVS reference from {source_rel}",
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


def render_spice(spec: VariantSpec, macro_name: str) -> tuple[str, int]:
    text = spec.source_spice.read_text()
    _root, devices, ports, _omitted = g.flatten(
        text, spec.top_subckt, allow_ldmos=spec.allow_ldmos
    )
    if tuple(ports) != PORTS:
        raise g.DesignError(f"Unexpected SPICE ports {ports}, expected {list(PORTS)}")
    total_instances = sum(d.m for d in devices)
    rel = spec.source_spice.relative_to(ROOT).as_posix()
    return foundry_reference(devices, ports, macro_name, rel), total_instances


def export_macro(
    destination: Path,
    *,
    variant: str = "hv",
    macro_name: str | None = None,
) -> dict:
    """Export ``<macro_name>.{gds,lef,v,lib,spice}`` into ``destination`` and return metadata."""
    if variant not in VARIANTS:
        raise ValueError(f"Unknown variant {variant!r}; choose from {sorted(VARIANTS)}")
    return export_views(destination, VARIANTS[variant], macro_name=macro_name)


def export_views(destination: Path, spec: VariantSpec, *, macro_name: str | None = None) -> dict:
    """Export a pinned source stream, schematic and boundary using one consistent macro name."""
    target_name = macro_name or spec.default_macro_name

    src_sha = file_sha256(spec.source_gds)
    if src_sha != spec.expected_source_sha256:
        raise g.DesignError(
            f"Source GDS {spec.source_gds} sha256 {src_sha} != expected {spec.expected_source_sha256}"
        )

    src_layout = db.Layout()
    src_layout.read(str(spec.source_gds))
    work_layout = db.Layout()
    work_layout.read(str(spec.source_gds))

    if abs(work_layout.dbu - 0.001) > 1e-12:
        raise g.DesignError(f"Expected 1 nm DBU (0.001), got {work_layout.dbu}")

    if spec.patch_5v_drc:
        _apply_5v_drc_fixes(work_layout, respace_pad_vias=spec.respace_pad_vias)

    top = work_layout.top_cell()
    top.name = target_name

    # Verify zero passivation pad openings (37/0) anywhere in the macro hierarchy.
    li_pad = work_layout.find_layer(37, 0)
    if li_pad is not None and not db.Region(top.begin_shapes_rec(li_pad)).is_empty():
        raise g.DesignError("Macro contains forbidden 37/0 passivation pad openings")

    # Apply optional 90-degree CCW rotation, then shift lower-left corner to (0, 0).
    pre_rot = db.Trans(1, False, 0, 0) if spec.rotate_90_ccw else db.Trans()
    if spec.rotate_90_ccw:
        top.transform(pre_rot)

    raw_bbox = top.bbox()
    dx_dbu = -raw_bbox.left
    dy_dbu = -raw_bbox.bottom
    shift_trans = db.Trans(dx_dbu, dy_dbu)
    if dx_dbu or dy_dbu:
        top.transform(shift_trans)
    total_trans = shift_trans * pre_rot

    shifted_bbox = top.bbox()
    if shifted_bbox.left != 0 or shifted_bbox.bottom != 0:
        raise g.DesignError(f"Shifted bbox origin is not (0, 0): {shifted_bbox}")

    # Insert explicit PR_bndry (0/0) matching the exact shifted bounding box.
    li_pr = work_layout.layer(0, 0)
    top.shapes(li_pr).clear()
    top.shapes(li_pr).insert(shifted_bbox)

    if g.off_grid_vertices(work_layout) or g.off_grid_placements(work_layout):
        raise g.DesignError(f"Exported {target_name} has off-grid geometry")

    # For unpatched variants (HV), prove 0 polygon XOR across all physical layers.
    if not spec.patch_5v_drc:
        src_top = src_layout.top_cell()
        for li in src_layout.layer_indices():
            info = src_layout.get_info(li)
            if (info.layer, info.datatype) == (0, 0):
                continue
            src_reg = db.Region(src_top.begin_shapes_rec(li)).transformed(total_trans)
            dst_li = work_layout.find_layer(info.layer, info.datatype)
            dst_reg = (
                db.Region(top.begin_shapes_rec(dst_li))
                if dst_li is not None
                else db.Region()
            )
            if (src_reg ^ dst_reg).count() != 0:
                raise g.DesignError(
                    f"Polygon XOR mismatch after origin shift on layer {info.layer}/{info.datatype}"
                )

    width_um = round(shifted_bbox.width() * work_layout.dbu, 3)
    height_um = round(shifted_bbox.height() * work_layout.dbu, 3)
    if (width_um, height_um) != spec.expected_size_um:
        raise g.DesignError(
            f"Macro size ({width_um}, {height_um}) != expected {spec.expected_size_um}"
        )

    pins = _extract_boundary_pins(work_layout, top)
    l2n, circuit, layers = _flat_netlist(work_layout, top)
    antenna = _extract_antenna_metrics(l2n, circuit, layers, work_layout.dbu)
    if antenna["en"]["gate_area_um2"] <= 0.0:
        raise g.DesignError(
            "Failed to extract non-zero gate oxide area on input pin 'en'"
        )
    obs_by_layer = _compute_lef_obs(work_layout, top, width_um, height_um, pins)
    separation = None
    if spec.vout_port_gap_um is not None:
        separation = _extract_vout_separation(
            l2n, top.name, layers, pins, spec.vout_port_gap_um, work_layout.dbu
        )

    destination.mkdir(parents=True, exist_ok=True)
    gds_path = destination / f"{target_name}.gds"
    lef_path = destination / f"{target_name}.lef"
    v_path = destination / f"{target_name}.v"
    lib_path = destination / f"{target_name}.lib"
    spice_path = destination / f"{target_name}.spice"

    save_opts = db.SaveLayoutOptions()
    save_opts.gds2_write_timestamps = False
    save_opts.gds2_libname = target_name
    work_layout.write(str(gds_path), save_opts)

    lef_text = render_lef(target_name, width_um, height_um, pins, antenna, obs_by_layer)
    v_text = render_verilog(target_name, pins)
    lib_text = render_liberty(target_name, width_um, height_um, pins)
    spice_text, device_count = render_spice(spec, target_name)

    lef_path.write_text(lef_text)
    v_path.write_text(v_text)
    lib_path.write_text(lib_text)
    spice_path.write_text(spice_text)

    public_pins = [{k: v for k, v in pin.items() if k != "box_dbu"} for pin in pins]
    return {
        "variant": spec.key,
        "macro_name": target_name,
        "source_gds": str(spec.source_gds.relative_to(ROOT)),
        "source_gds_sha256": src_sha,
        "source_spice": str(spec.source_spice.relative_to(ROOT)),
        "source_spice_sha256": file_sha256(spec.source_spice),
        "origin_shift_um": [
            round(dx_dbu * work_layout.dbu, 3),
            round(dy_dbu * work_layout.dbu, 3),
        ],
        "rotated_90_ccw": spec.rotate_90_ccw,
        "bbox_um": [0.0, 0.0, width_um, height_um],
        "size_um": {"width": width_um, "height": height_um},
        "passivation_37_0_shapes": 0,
        "device_instances": device_count,
        "pins": public_pins,
        "antenna": antenna,
        "vout_separation": separation,
        "obs_rect_counts": {k: len(v) for k, v in obs_by_layer.items()},
        "outputs": {
            "gds": {"file": gds_path.name, "sha256": file_sha256(gds_path)},
            "lef": {"file": lef_path.name, "sha256": file_sha256(lef_path)},
            "verilog": {"file": v_path.name, "sha256": file_sha256(v_path)},
            "liberty": {"file": lib_path.name, "sha256": file_sha256(lib_path)},
            "spice": {"file": spice_path.name, "sha256": file_sha256(spice_path)},
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--variant",
        choices=["all", *sorted(VARIANTS)],
        default="all",
        help="pump variant to export (default: all — exports both hv and 5v_compact)",
    )
    parser.add_argument(
        "--macro-name",
        help="override exported macro/cell/module/subckt name (single variant only)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=HERE,
        help="output directory (default: layout/hv)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="regenerate in a scratch directory and verify byte-for-byte identity",
    )
    args = parser.parse_args()

    selected = ("hv", "5v_compact") if args.variant == "all" else (args.variant,)
    if args.macro_name and len(selected) > 1:
        raise SystemExit("--macro-name requires a single --variant (hv or 5v_compact)")

    if args.check:
        names: list[str] = []
        with tempfile.TemporaryDirectory() as scratch:
            for var in selected:
                summary = export_macro(
                    Path(scratch), variant=var, macro_name=args.macro_name
                )
                for entry in summary["outputs"].values():
                    fname = entry["file"]
                    committed = args.out / fname
                    fresh = Path(scratch) / fname
                    if (
                        not committed.is_file()
                        or committed.read_bytes() != fresh.read_bytes()
                    ):
                        raise SystemExit(f"drift in {committed}")
                names.append(summary["macro_name"])
        print(
            f"{', '.join(names)} GDS, LEF, Verilog, Liberty and SPICE views reproduce."
        )
    else:
        results = [
            export_macro(args.out, variant=var, macro_name=args.macro_name)
            for var in selected
        ]
        payload = results[0] if len(results) == 1 else {"macros": results}
        print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
