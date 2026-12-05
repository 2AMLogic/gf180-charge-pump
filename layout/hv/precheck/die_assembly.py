"""Pad hookup routing and whole-chip dummy fill for the HV quarter-slot die."""

from __future__ import annotations

from klayout import db

GRID_DBU = 5  # 0.005 um manufacturing grid at 0.001 um DBU

# Layer definitions (GF180MCU 5LM)
LY_COMP = db.LayerInfo(22, 0)
LY_COMP_DUMMY = db.LayerInfo(22, 4)
LY_DNWELL = db.LayerInfo(12, 0)
LY_NWELL = db.LayerInfo(21, 0)
LY_LVPWELL = db.LayerInfo(204, 0)
LY_DUALGATE = db.LayerInfo(55, 0)
LY_POLY2 = db.LayerInfo(30, 0)
LY_POLY2_DUMMY = db.LayerInfo(30, 4)
LY_M1 = db.LayerInfo(34, 0)
LY_M1_DUMMY = db.LayerInfo(34, 4)
LY_M2 = db.LayerInfo(36, 0)
LY_M2_DUMMY = db.LayerInfo(36, 4)
LY_VIA2 = db.LayerInfo(38, 0)
LY_M3 = db.LayerInfo(42, 0)
LY_VIA3 = db.LayerInfo(40, 0)
LY_M4 = db.LayerInfo(46, 0)
LY_VIA4 = db.LayerInfo(41, 0)
LY_M5 = db.LayerInfo(81, 0)
LY_M5_LABEL = db.LayerInfo(81, 10)
LY_PAD = db.LayerInfo(37, 0)
LY_RES_MK = db.LayerInfo(110, 5)
LY_NDMY = db.LayerInfo(111, 5)
LY_PMNDMY = db.LayerInfo(152, 5)
LY_IND_MK = db.LayerInfo(151, 5)
LY_DRC_BJT = db.LayerInfo(127, 5)
LY_LVS_BJT = db.LayerInfo(118, 5)
LY_LDMOS_XTOR = db.LayerInfo(226, 0)
LY_GUARD_RING_MK = db.LayerInfo(167, 5)

# Via geometry: 0.26 x 0.26 um exact (V*.1), 0.40 um space > 0.36 um (V*.2b)
VIA_SIZE_UM = 0.26
VIA_PITCH_UM = 0.66
VIA_ENCLOSURE_UM = 0.30

# Named wafer.space slot_0p5x0p5 NORTH pad assignments for CHARGE_PUMP_HV.
# VOUT is deliberately unrouted pending the Run 3 HV pad-path decision (#210/#147).
PAD_ASSIGNMENTS = [
    {
        "macro_pin": "en",
        "top_label": "EN",
        "slot_pad": "analog[2].pad",
        "side": "north",
        "north_index": 1,
        "pad_cell": "gf180mcu_fd_io__asig_5p0",
        "pad_terminal": "ASIG5V",
        "macro_pin_box_um": [582.0, 1686.73, 602.0, 1706.73],
        "pad_opening_box_um": [522.0, 2443.0, 582.0, 2503.0],
        "pad_label_xy_um": [552.0, 2473.0],
        "m2_bar_um": [529.84, 2146.0, 574.16, 2155.4],
        "landing_stack_um": [548.0, 2146.5, 556.0, 2154.0],
        "m5_south_um": [589.0, 1696.73, 595.0, 1796.0],
        "m4_jog_um": [549.0, 1790.0, 595.0, 1796.0],
        "m5_north_um": [549.0, 1790.0, 555.0, 2154.0],
        "via4_turns_um": [
            [589.0, 1790.0, 595.0, 1796.0],
            [549.0, 1790.0, 555.0, 1796.0],
        ],
        "trace_width_um": 6.0,
    },
    {
        "macro_pin": "vss",
        "top_label": "VSS",
        "slot_pad": "dvss_pads[2].pad",
        "side": "north",
        "north_index": 2,
        "pad_cell": "gf180mcu_fd_io__dvss",
        "pad_terminal": "DVSS",
        "macro_pin_box_um": [542.0, 1686.73, 562.0, 1706.73],
        "pad_opening_box_um": [626.0, 2443.0, 686.0, 2503.0],
        "pad_label_xy_um": [656.0, 2473.0],
        "m2_bar_um": [619.86, 2146.0, 692.14, 2155.4],
        "landing_stack_um": [636.0, 2146.5, 656.0, 2154.0],
        "m5_south_um": [542.0, 1696.73, 562.0, 1750.0],
        "m4_jog_um": [542.0, 1730.0, 656.0, 1750.0],
        "m5_north_um": [636.0, 1730.0, 656.0, 2154.0],
        "via4_turns_um": [
            [542.0, 1730.0, 562.0, 1750.0],
            [636.0, 1730.0, 656.0, 1750.0],
        ],
        "trace_width_um": 20.0,
    },
    {
        "macro_pin": "vdd",
        "top_label": "VDD",
        "slot_pad": "dvdd_pads[2].pad",
        "side": "north",
        "north_index": 3,
        "pad_cell": "gf180mcu_fd_io__dvdd",
        "pad_terminal": "DVDD",
        "macro_pin_box_um": [502.0, 1686.73, 522.0, 1706.73],
        "pad_opening_box_um": [730.0, 2443.0, 790.0, 2503.0],
        "pad_label_xy_um": [760.0, 2473.0],
        "m2_bar_um": [723.86, 2146.0, 796.14, 2155.4],
        "landing_stack_um": [750.0, 2146.5, 770.0, 2154.0],
        "m5_south_um": [502.0, 1696.73, 522.0, 1850.0],
        "m4_jog_um": [502.0, 1830.0, 770.0, 1850.0],
        "m5_north_um": [750.0, 1830.0, 770.0, 2154.0],
        "via4_turns_um": [
            [502.0, 1830.0, 522.0, 1850.0],
            [750.0, 1830.0, 770.0, 1850.0],
        ],
        "trace_width_um": 20.0,
    },
    {
        "macro_pin": "pgood",
        "top_label": "PGOOD",
        "slot_pad": "analog[1].pad",
        "side": "north",
        "north_index": 4,
        "pad_cell": "gf180mcu_fd_io__asig_5p0",
        "pad_terminal": "ASIG5V",
        "macro_pin_box_um": [662.0, 1686.73, 682.0, 1706.73],
        "pad_opening_box_um": [834.0, 2443.0, 894.0, 2503.0],
        "pad_label_xy_um": [864.0, 2473.0],
        "m2_bar_um": [841.84, 2146.0, 886.16, 2155.4],
        "landing_stack_um": [860.0, 2146.5, 868.0, 2154.0],
        "m5_south_um": [669.0, 1696.73, 675.0, 1896.0],
        "m4_jog_um": [669.0, 1890.0, 867.0, 1896.0],
        "m5_north_um": [861.0, 1890.0, 867.0, 2154.0],
        "via4_turns_um": [
            [669.0, 1890.0, 675.0, 1896.0],
            [861.0, 1890.0, 867.0, 1896.0],
        ],
        "trace_width_um": 6.0,
    },
]

UNROUTED_VOUT_PIN_BOX_UM = [622.0, 1686.73, 642.0, 1706.73]


def _to_dbu(val_um: float, dbu: float) -> int:
    v = round(val_um / dbu)
    if v % GRID_DBU != 0:
        raise ValueError(f"Coordinate {val_um} um ({v} dbu) is off the 0.005 um grid")
    return v


def _box_dbu(coords_um: list[float], dbu: float) -> db.Box:
    x0, y0, x1, y1 = (_to_dbu(c, dbu) for c in coords_um)
    if x1 <= x0 or y1 <= y0:
        raise ValueError(f"Degenerate box {coords_um}")
    return db.Box(x0, y0, x1, y1)


def _insert_via_array(cell: db.Cell, via_layer: int, box: db.Box, dbu: float) -> int:
    sz = _to_dbu(VIA_SIZE_UM, dbu)
    pitch = _to_dbu(VIA_PITCH_UM, dbu)
    enc = _to_dbu(VIA_ENCLOSURE_UM, dbu)
    inner_w = box.width() - 2 * enc
    inner_h = box.height() - 2 * enc
    if inner_w < sz or inner_h < sz:
        raise ValueError(f"Via landing box {box} too small for via enclosure")
    nx = 1 + (inner_w - sz) // pitch
    ny = 1 + (inner_h - sz) // pitch
    span_x = (nx - 1) * pitch + sz
    span_y = (ny - 1) * pitch + sz
    # Snap start onto GRID_DBU centered in box
    ox = box.left + ((box.width() - span_x) // 2 // GRID_DBU) * GRID_DBU
    oy = box.bottom + ((box.height() - span_y) // 2 // GRID_DBU) * GRID_DBU
    shapes = cell.shapes(via_layer)
    for ix in range(nx):
        x = ox + ix * pitch
        for iy in range(ny):
            y = oy + iy * pitch
            shapes.insert(db.Box(x, y, x + sz, y + sz))
    return nx * ny


def route_pads(layout: db.Layout, top: db.Cell) -> dict:
    """Add M2-M5 hookup routes for VDD, VSS, EN, and PGOOD (leaving VOUT unrouted)."""
    dbu = layout.dbu
    m2 = layout.layer(LY_M2)
    v2 = layout.layer(LY_VIA2)
    m3 = layout.layer(LY_M3)
    v3 = layout.layer(LY_VIA3)
    m4 = layout.layer(LY_M4)
    v4 = layout.layer(LY_VIA4)
    m5 = layout.layer(LY_M5)
    m5_lbl = layout.layer(LY_M5_LABEL)

    route_cell = layout.create_cell("PAD_ROUTING")
    route_records = []

    for spec in PAD_ASSIGNMENTS:
        m2_bar = _box_dbu(spec["m2_bar_um"], dbu)
        stack_box = _box_dbu(spec["landing_stack_um"], dbu)
        m5_s = _box_dbu(spec["m5_south_um"], dbu)
        m4_j = _box_dbu(spec["m4_jog_um"], dbu)
        m5_n = _box_dbu(spec["m5_north_um"], dbu)

        route_cell.shapes(m2).insert(m2_bar)
        route_cell.shapes(m3).insert(stack_box)
        route_cell.shapes(m4).insert(stack_box)
        route_cell.shapes(m5).insert(stack_box)

        n_v2 = _insert_via_array(route_cell, v2, stack_box, dbu)
        n_v3 = _insert_via_array(route_cell, v3, stack_box, dbu)
        n_v4_pad = _insert_via_array(route_cell, v4, stack_box, dbu)

        route_cell.shapes(m5).insert(m5_s)
        route_cell.shapes(m4).insert(m4_j)
        route_cell.shapes(m5).insert(m5_n)

        n_v4_turns = 0
        for turn_um in spec["via4_turns_um"]:
            n_v4_turns += _insert_via_array(route_cell, v4, _box_dbu(turn_um, dbu), dbu)

        # Place top-level M5 label on the connected bond pad opening for full-die LVS.
        lx = _to_dbu(spec["pad_label_xy_um"][0], dbu)
        ly = _to_dbu(spec["pad_label_xy_um"][1], dbu)
        top.shapes(m5_lbl).insert(db.Text(spec["top_label"], db.Trans(lx, ly)))

        route_records.append(
            {
                "macro_pin": spec["macro_pin"],
                "top_label": spec["top_label"],
                "slot_pad": spec["slot_pad"],
                "pad_cell": spec["pad_cell"],
                "pad_terminal": spec["pad_terminal"],
                "pad_opening_box_um": spec["pad_opening_box_um"],
                "trace_width_um": spec["trace_width_um"],
                "via_counts": {
                    "via2_pad": n_v2,
                    "via3_pad": n_v3,
                    "via4_pad": n_v4_pad,
                    "via4_turns": n_v4_turns,
                },
            }
        )

    top.insert(db.CellInstArray(route_cell.cell_index(), db.Trans()))

    # Verify routing does not touch the unrouted VOUT pin.
    vout_box = _box_dbu(UNROUTED_VOUT_PIN_BOX_UM, dbu)
    for info in (LY_M2, LY_M3, LY_M4, LY_M5):
        li = layout.find_layer(info)
        if li is not None:
            inter = db.Region(route_cell.begin_shapes_rec(li)) & db.Region(vout_box)
            if not inter.is_empty():
                raise ValueError(
                    f"Routing overlaps unrouted VOUT pin on {info.layer}/{info.datatype}"
                )

    return {
        "cell": route_cell.name,
        "routed_pins": route_records,
        "unrouted_pins": [
            {
                "macro_pin": "vout",
                "macro_pin_box_um": UNROUTED_VOUT_PIN_BOX_UM,
                "reason": (
                    "Deliberately unrouted: VOUT (8-9 V) would forward-bias the "
                    "pad-to-DVDD diode (D3) of gf180mcu_fd_io__asig_5p0 at 3.3 V DVDD; "
                    "HV pad path stays open under #210/#147."
                ),
            }
        ],
    }


def _layer_region(layout: db.Layout, top: db.Cell, info: db.LayerInfo) -> db.Region:
    li = layout.find_layer(info)
    if li is None:
        return db.Region()
    return db.Region(top.begin_shapes_rec(li)).merged()


def _grid_boxes(
    bbox: db.Box,
    w_um: float,
    h_um: float,
    pitch_x_um: float,
    pitch_y_um: float,
    ox_um: float,
    oy_um: float,
    dbu: float,
) -> db.Region:
    w = _to_dbu(w_um, dbu)
    h = _to_dbu(h_um, dbu)
    px = _to_dbu(pitch_x_um, dbu)
    py = _to_dbu(pitch_y_um, dbu)
    ox = _to_dbu(ox_um, dbu)
    oy = _to_dbu(oy_um, dbu)
    x_start = ((bbox.left - ox) // px) * px + ox
    y_start = ((bbox.bottom - oy) // py) * py + oy
    region = db.Region()
    for x in range(x_start, bbox.right, px):
        for y in range(y_start, bbox.top, py):
            region.insert(db.Box(x, y, x + w, y + h))
    return region


def generate_dummy_fill(layout: db.Layout, top: db.Cell, pump_cell_name: str) -> dict:
    """Generate whole-chip dummy COMP, Poly2, Metal1, and Metal2 fill subcells.

    - COMP_FILL (22/4): placed across the full die wherever DCF.* keepouts allow,
      strictly clear of all FEOL devices (COMP, Poly2, NWELL, DNWELL, LVPWELL,
      DUALGATE, RES_MK, BJT, LDMOS), NDMY, IND_MK, pad openings, and GUARD_RING_MK.
    - POLY2_FILL (30/4): placed in open core areas strictly outside CHARGE_PUMP_HV,
      pad cells, ws_ip cells, and >= 2.0 um clear of COMP_FILL (satisfying DCF.5
      after precheck's ReadLayout remaps 30/4 -> 30/0).
    - METAL1_FILL (34/4) and METAL2_FILL (36/4): placed in open core areas strictly
      outside CHARGE_PUMP_HV, pad cells, pad routing, ws_ip cells, PMNDMY, PAD, and
      GUARD_RING_MK.
    """
    dbu = layout.dbu

    def um(v: float) -> int:
        return _to_dbu(v, dbu)

    die_box = top.bbox()
    extent = db.Region(die_box)
    chip_area_um2 = die_box.area() * (dbu**2)

    comp = _layer_region(layout, top, LY_COMP)
    poly2 = _layer_region(layout, top, LY_POLY2)
    nwell = _layer_region(layout, top, LY_NWELL)
    dnwell = _layer_region(layout, top, LY_DNWELL)
    lvpwell = _layer_region(layout, top, LY_LVPWELL)
    dualgate = _layer_region(layout, top, LY_DUALGATE)
    res_mk = _layer_region(layout, top, LY_RES_MK)
    ndmy = _layer_region(layout, top, LY_NDMY)
    pmndmy = _layer_region(layout, top, LY_PMNDMY)
    ind_mk = _layer_region(layout, top, LY_IND_MK)
    drc_bjt = _layer_region(layout, top, LY_DRC_BJT)
    lvs_bjt = _layer_region(layout, top, LY_LVS_BJT)
    ldmos = _layer_region(layout, top, LY_LDMOS_XTOR)
    pad = _layer_region(layout, top, LY_PAD)
    guard_ring_mk = _layer_region(layout, top, LY_GUARD_RING_MK)
    m1 = _layer_region(layout, top, LY_M1)
    m2 = _layer_region(layout, top, LY_M2)

    # Bounding boxes of CHARGE_PUMP_HV, padring cells, ws_ip cells, and routing.
    macro_reg = db.Region()
    frame_cells_reg = db.Region()
    routing_reg = db.Region()
    for inst in top.each_inst():
        cname = inst.cell.name
        if cname == pump_cell_name:
            macro_reg.insert(inst.bbox())
        elif cname == "PAD_ROUTING":
            routing_reg.insert(inst.bbox())
        elif cname.startswith(("gf180mcu_fd_io__", "gf180mcu_ws_ip__")):
            frame_cells_reg.insert(inst.bbox())
    macro_reg.merge()
    frame_cells_reg.merge()
    routing_reg.merge()

    # 1. COMP_FILL (22/4): whole-chip active fill keeping strictly clear of all FEOL devices & pads.
    comp_forbid = (
        comp.sized(um(4.0))
        + poly2.sized(um(2.0))
        + nwell.sized(um(1.8))
        + dnwell.sized(um(4.5))
        + lvpwell.sized(um(1.8))
        + dualgate.sized(um(1.8))
        + res_mk.sized(um(4.0))
        + ndmy.sized(um(4.0))
        + ind_mk.sized(um(3.5))
        + drc_bjt.sized(um(4.0))
        + lvs_bjt.sized(um(4.0))
        + ldmos.sized(um(4.5))
        + pad.sized(um(5.0))
        + guard_ring_mk.sized(um(10.5))
    )
    comp_allowed = (extent - comp_forbid).merged()

    # Primary grid: 4.0 x 4.0 um on 14.0 um pitch (10.0 um gap < 20 um DCF.1a, leaves room for POLY2_FILL).
    comp_tiles = _grid_boxes(die_box, 4.0, 4.0, 14.0, 14.0, 0.0, 0.0, dbu).inside(
        comp_allowed
    )

    # Secondary check for any residual DCF.1a gaps (e.g. narrow 20-28 um channels misaligned with 14 um grid).
    nwell_ring = nwell.sized(um(1.0)) - nwell.sized(um(-1.0))
    dnwell_ring = dnwell.sized(um(2.0)) - dnwell.sized(um(-2.0))
    lvpwell_ring = lvpwell.sized(um(1.0)) - lvpwell.sized(um(-1.0))
    dualgate_ring = dualgate.sized(um(1.0)) - dualgate.sized(um(-1.0))
    dcf1a_keepout = (
        ndmy
        + res_mk
        + pad
        + ind_mk
        + nwell_ring
        + dnwell_ring
        + lvpwell_ring
        + dualgate_ring
    )
    residual = (
        (extent - (comp + comp_tiles) - dcf1a_keepout).sized(um(-10.0)).sized(um(10.0))
    )
    if not residual.is_empty():
        # Add 3.0 x 3.0 um staggered fallback tiles on 7.0 um offset where residual DCF.1a exists.
        fallback_allowed = (comp_allowed - comp_tiles.sized(um(2.5))) & residual.sized(
            um(4.0)
        )
        fallback_tiles = _grid_boxes(
            die_box, 3.0, 3.0, 14.0, 14.0, 7.0, 7.0, dbu
        ).inside(fallback_allowed)
        comp_tiles = (comp_tiles + fallback_tiles).merged()

    # 2. POLY2_FILL (30/4): strictly outside CHARGE_PUMP_HV, frame cells, and >= 2.0 um from COMP_FILL.
    poly_forbid = (
        macro_reg.sized(um(10.0))
        + frame_cells_reg.sized(um(10.0))
        + comp_tiles.sized(um(2.0))
        + comp.sized(um(4.0))
        + poly2.sized(um(6.0))
        + nwell.sized(um(2.0))
        + dnwell.sized(um(3.0))
        + lvpwell.sized(um(2.0))
        + dualgate.sized(um(2.0))
        + res_mk.sized(um(21.0))
        + ndmy.sized(um(31.0))
        + pmndmy.sized(um(10.0))
        + pad.sized(um(10.0))
        + guard_ring_mk.sized(um(11.0))
    )
    poly_allowed = (extent - poly_forbid).merged()
    # 6.0 x 10.0 um tiles at offset (6.0, 0.0) on 14.0 um pitch: 2.0 um clear of [0..4]x[0..4] COMP_FILL.
    poly_tiles = _grid_boxes(die_box, 6.0, 10.0, 14.0, 14.0, 6.0, 0.0, dbu).inside(
        poly_allowed
    )

    # 3. METAL1_FILL (34/4) and METAL2_FILL (36/4): strictly in open core, clear of macro, pads, routes.
    metal_base_forbid = (
        macro_reg.sized(um(6.0))
        + frame_cells_reg.sized(um(6.0))
        + routing_reg.sized(um(6.0))
        + pmndmy.sized(um(8.0))
        + pad.sized(um(10.0))
        + guard_ring_mk.sized(um(11.0))
    )
    m1_allowed = (extent - (metal_base_forbid + m1.sized(um(3.0)))).merged()
    m2_allowed = (extent - (metal_base_forbid + m2.sized(um(3.0)))).merged()

    m1_tiles = _grid_boxes(die_box, 6.0, 6.0, 10.0, 10.0, 0.0, 0.0, dbu).inside(
        m1_allowed
    )
    m2_tiles = _grid_boxes(die_box, 6.0, 6.0, 10.0, 10.0, 2.0, 2.0, dbu).inside(
        m2_allowed
    )

    # Insert each fill layer in its own dedicated cell (COMP_FILL / POLY2_FILL match precheck FLATGLOB).
    fill_specs = [
        ("COMP_FILL", LY_COMP_DUMMY, comp_tiles),
        ("POLY2_FILL", LY_POLY2_DUMMY, poly_tiles),
        ("METAL1_FILL", LY_M1_DUMMY, m1_tiles),
        ("METAL2_FILL", LY_M2_DUMMY, m2_tiles),
    ]
    layer_stats = {}
    for cell_name, layer_info, tiles in fill_specs:
        fc = layout.create_cell(cell_name)
        li = layout.layer(layer_info)
        fc.shapes(li).insert(tiles)
        top.insert(db.CellInstArray(fc.cell_index(), db.Trans()))
        layer_stats[cell_name] = {
            "layer": f"{layer_info.layer}/{layer_info.datatype}",
            "tile_count": tiles.count(),
            "fill_area_um2": round(tiles.area() * (dbu**2), 2),
        }

    # Verify strict keepout assertions before returning.
    feol_devices = (
        comp + poly2 + nwell + dnwell + lvpwell + dualgate + res_mk + drc_bjt + ldmos
    )
    if not (comp_tiles & feol_devices).is_empty():
        raise ValueError("COMP_FILL overlaps FEOL device layers")
    if not (comp_tiles & pad).is_empty():
        raise ValueError("COMP_FILL overlaps PAD openings")
    for name, tiles in (
        ("POLY2_FILL", poly_tiles),
        ("METAL1_FILL", m1_tiles),
        ("METAL2_FILL", m2_tiles),
    ):
        if not (tiles & macro_reg).is_empty():
            raise ValueError(f"{name} overlaps CHARGE_PUMP_HV macro extent")
        if not (tiles & pad).is_empty():
            raise ValueError(f"{name} overlaps PAD openings")

    final_densities = {
        "comp_pct": round(
            100.0 * (comp + comp_tiles).merged().area() * (dbu**2) / chip_area_um2, 2
        ),
        "poly2_pct": round(
            100.0 * (poly2 + poly_tiles).merged().area() * (dbu**2) / chip_area_um2, 2
        ),
        "metal1_pct": round(
            100.0 * (m1 + m1_tiles).merged().area() * (dbu**2) / chip_area_um2, 2
        ),
        "metal2_pct": round(
            100.0 * (m2 + m2_tiles).merged().area() * (dbu**2) / chip_area_um2, 2
        ),
    }

    return {
        "cells": layer_stats,
        "estimated_global_density_pct": final_densities,
        "keepouts_verified": {
            "comp_fill_overlaps_feol_devices": 0,
            "comp_fill_overlaps_pad_openings": 0,
            "poly2_m1_m2_fill_overlaps_macro": 0,
            "poly2_m1_m2_fill_overlaps_pad_openings": 0,
        },
    }
