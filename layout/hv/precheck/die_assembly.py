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


ROUTE_CELL = "PAD_ROUTING"
PUMP_CELL = "CHARGE_PUMP_HV"
UNROUTED_PIN = "vout"
UNROUTED_PIN_REASON = (
    "Deliberately unrouted: VOUT (8-9 V) would forward-bias the "
    "pad-to-DVDD diode (D3) of gf180mcu_fd_io__asig_5p0 at 3.3 V DVDD; "
    "HV pad path stays open under #210/#147."
)

# Pad-side landing, all offsets from the pad cell's inner edge (its bbox bottom).
LANDING_MIN_WIDTH_UM = 8.0
LANDING_HEIGHT_UM = 7.5
LANDING_INSET_UM = 0.5
BAR_DROP_UM = 9.0
BAR_OVERLAP_UM = 0.4

# Minimum spacing kept between different nets on a shared route layer.
ROUTE_SPACE_UM = 2.0

# Named wafer.space slot_0p5x0p5 NORTH pad assignments for CHARGE_PUMP_HV.
# Each entry locates its pad by cell type and by the x centre of its opening;
# the macro pin, the route start and the M4 jog band are derived from the
# placed CHARGE_PUMP_HV cell at compose time. VOUT stays unrouted.
PAD_ASSIGNMENTS = [
    {
        "macro_pin": "en",
        "top_label": "EN",
        "slot_pad": "analog[2].pad",
        "side": "north",
        "north_index": 1,
        "pad_cell": "gf180mcu_fd_io__asig_5p0",
        "pad_terminal": "ASIG5V",
        "pad_opening_center_x_um": 552.0,
        "trace_width_um": 6.0,
        "bar_width_um": 44.32,
        "landing_offset_x_um": 0.0,
        "macro_trace_offset_x_um": 4.0,
        "jog_clearance_above_macro_um": 78.0,
    },
    {
        "macro_pin": "vss",
        "top_label": "VSS",
        "slot_pad": "dvss_pads[2].pad",
        "side": "north",
        "north_index": 2,
        "pad_cell": "gf180mcu_fd_io__dvss",
        "pad_terminal": "DVSS",
        "pad_opening_center_x_um": 656.0,
        "trace_width_um": 20.0,
        "bar_width_um": 72.28,
        "landing_offset_x_um": -10.0,
        "macro_trace_offset_x_um": 0.0,
        "jog_clearance_above_macro_um": 18.0,
    },
    {
        "macro_pin": "vdd",
        "top_label": "VDD",
        "slot_pad": "dvdd_pads[2].pad",
        "side": "north",
        "north_index": 3,
        "pad_cell": "gf180mcu_fd_io__dvdd",
        "pad_terminal": "DVDD",
        "pad_opening_center_x_um": 760.0,
        "trace_width_um": 20.0,
        "bar_width_um": 72.28,
        "landing_offset_x_um": 0.0,
        "macro_trace_offset_x_um": 0.0,
        "jog_clearance_above_macro_um": 118.0,
    },
    {
        "macro_pin": "pgood",
        "top_label": "PGOOD",
        "slot_pad": "analog[1].pad",
        "side": "north",
        "north_index": 4,
        "pad_cell": "gf180mcu_fd_io__asig_5p0",
        "pad_terminal": "ASIG5V",
        "pad_opening_center_x_um": 864.0,
        "trace_width_um": 6.0,
        "bar_width_um": 44.32,
        "landing_offset_x_um": 0.0,
        "macro_trace_offset_x_um": 0.0,
        "jog_clearance_above_macro_um": 178.0,
    },
]

ROUTE_LAYERS = {
    "m2": LY_M2,
    "via2": LY_VIA2,
    "m3": LY_M3,
    "via3": LY_VIA3,
    "m4": LY_M4,
    "via4": LY_VIA4,
    "m5": LY_M5,
}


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


def _um_box(box: db.Box, dbu: float) -> list[float]:
    return [
        round(box.left * dbu, 4),
        round(box.bottom * dbu, 4),
        round(box.right * dbu, 4),
        round(box.top * dbu, 4),
    ]


def _via_boxes(box: db.Box, dbu: float) -> list[db.Box]:
    """Return the via array centred on `box`, keeping VIA_ENCLOSURE_UM of metal around it."""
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
    ox = box.left + ((box.width() - span_x) // 2 // GRID_DBU) * GRID_DBU
    oy = box.bottom + ((box.height() - span_y) // 2 // GRID_DBU) * GRID_DBU
    vias = []
    for ix in range(nx):
        x = ox + ix * pitch
        for iy in range(ny):
            y = oy + iy * pitch
            vias.append(db.Box(x, y, x + sz, y + sz))
    return vias


def _pump_instance(top: db.Cell, pump_cell_name: str = PUMP_CELL) -> db.Instance:
    insts = [i for i in top.each_inst() if i.cell.name == pump_cell_name]
    if len(insts) != 1:
        raise ValueError(f"Expected 1 {pump_cell_name} instance, found {len(insts)}")
    return insts[0]


def macro_pin_boxes(
    layout: db.Layout, top: db.Cell, pump_cell_name: str = PUMP_CELL
) -> dict[str, db.Box]:
    """Return the placed M5 box of every macro pin, read from the placed cell.

    A pin is the M5 shape of the macro's top cell carrying an M5 label.
    """
    inst = _pump_instance(top, pump_cell_name)
    m5 = layout.find_layer(LY_M5)
    m5_label = layout.find_layer(LY_M5_LABEL)
    if m5 is None or m5_label is None:
        raise ValueError(f"{pump_cell_name} lacks its M5 or M5 label layer")
    plates = [s.bbox() for s in inst.cell.shapes(m5).each() if not s.is_text()]
    pins: dict[str, db.Box] = {}
    for shape in inst.cell.shapes(m5_label).each():
        if not shape.is_text():
            continue
        label = shape.text
        at = db.Point(label.trans.disp.x, label.trans.disp.y)
        hits = [plate for plate in plates if plate.contains(at)]
        if len(hits) != 1:
            raise ValueError(f"Pin label {label.string} lies on {len(hits)} M5 shapes")
        if label.string in pins:
            raise ValueError(f"Duplicate pin label {label.string}")
        pins[label.string] = hits[0].transformed(inst.trans)
    if not pins:
        raise ValueError(f"{pump_cell_name} carries no M5 pin label")
    return pins


def north_pad(
    layout: db.Layout, top: db.Cell, pad_cell_name: str, opening_center_x_um: float
) -> tuple[db.Instance, db.Box]:
    """Return the north-ring instance of `pad_cell_name` whose pad opening is centred on `x`."""
    pad = layout.find_layer(LY_PAD)
    if pad is None:
        raise ValueError("Frame lacks the PAD layer")
    target = _to_dbu(opening_center_x_um, layout.dbu)
    die_mid_y = top.bbox().center().y
    found = []
    for inst in top.each_inst():
        if inst.cell.name != pad_cell_name:
            continue
        opening = db.Region(inst.cell.begin_shapes_rec(pad)).merged()
        if opening.count() != 1:
            continue
        box = opening.bbox().transformed(inst.trans)
        if box.center().x == target and box.center().y > die_mid_y:
            found.append((inst, box))
    if len(found) != 1:
        raise ValueError(
            f"Expected 1 north {pad_cell_name} with its opening centred at x={opening_center_x_um} um, found {len(found)}"
        )
    return found[0]


def plan_route(
    layout: db.Layout, top: db.Cell, spec: dict, pins: dict[str, db.Box], macro_top: int
) -> dict:
    """Derive one net's hookup from its placed macro pin and its north pad.

    M5 runs north from the pin centre, M4 jogs horizontally clear of the macro
    extent, and M5 runs north again to a via landing on the pad's inner M2 bar.
    """
    dbu = layout.dbu
    pin = pins[spec["macro_pin"]]
    pad_inst, opening = north_pad(
        layout, top, spec["pad_cell"], spec["pad_opening_center_x_um"]
    )
    inner = pad_inst.bbox().bottom
    width = _to_dbu(spec["trace_width_um"], dbu)
    landing_width = max(width, _to_dbu(LANDING_MIN_WIDTH_UM, dbu))

    jog_bottom = macro_top + _to_dbu(spec["jog_clearance_above_macro_um"], dbu)
    jog_top = jog_bottom + width
    if width == pin.width():
        trace_left, trace_right = pin.left, pin.right
    else:
        trace_center = pin.center().x + _to_dbu(spec["macro_trace_offset_x_um"], dbu)
        trace_left, trace_right = trace_center - width // 2, trace_center + width // 2
        if not (pin.left <= trace_left and trace_right <= pin.right):
            raise ValueError(f"Trace for {spec['macro_pin']} leaves its pin {pin}")

    landing_center = opening.center().x + _to_dbu(spec["landing_offset_x_um"], dbu)
    landing_left = landing_center - landing_width // 2
    landing_right = landing_left + landing_width
    bar_half = _to_dbu(spec["bar_width_um"], dbu) // 2
    stack_bottom = inner - _to_dbu(BAR_DROP_UM, dbu) + _to_dbu(LANDING_INSET_UM, dbu)
    stack_top = stack_bottom + _to_dbu(LANDING_HEIGHT_UM, dbu)

    plan = {
        "net": spec["macro_pin"],
        "top_label": spec["top_label"],
        "slot_pad": spec["slot_pad"],
        "pad_cell": spec["pad_cell"],
        "pad_terminal": spec["pad_terminal"],
        "pad_opening": opening,
        "pad_inner_edge": inner,
        "pin": pin,
        "trace_width": width,
        "m2_bar": db.Box(
            opening.center().x - bar_half,
            inner - _to_dbu(BAR_DROP_UM, dbu),
            opening.center().x + bar_half,
            inner + _to_dbu(BAR_OVERLAP_UM, dbu),
        ),
        "landing_stack": db.Box(landing_left, stack_bottom, landing_right, stack_top),
        "m5_south": db.Box(trace_left, pin.center().y, trace_right, jog_top),
        "m4_jog": db.Box(
            min(trace_left, landing_left),
            jog_bottom,
            max(trace_right, landing_right),
            jog_top,
        ),
        "m5_north": db.Box(
            landing_center - width // 2,
            jog_bottom,
            landing_center - width // 2 + width,
            stack_top,
        ),
        "jog_clearance_above_macro": jog_bottom - macro_top,
    }
    plan["via4_turns"] = [
        db.Box(trace_left, jog_bottom, trace_right, jog_top),
        db.Box(plan["m5_north"].left, jog_bottom, plan["m5_north"].right, jog_top),
    ]
    return plan


def route_shapes(plan: dict, dbu: float) -> dict[str, list[db.Box]]:
    """Return every box of one planned route, per drawn layer."""
    stack = plan["landing_stack"]
    return {
        "m2": [plan["m2_bar"]],
        "m3": [stack],
        "m4": [stack, plan["m4_jog"]],
        "m5": [stack, plan["m5_south"], plan["m5_north"]],
        "via2": _via_boxes(stack, dbu),
        "via3": _via_boxes(stack, dbu),
        "via4": [
            *_via_boxes(stack, dbu),
            *(via for turn in plan["via4_turns"] for via in _via_boxes(turn, dbu)),
        ],
    }


def plan_routes(
    layout: db.Layout, top: db.Cell, pump_cell_name: str = PUMP_CELL
) -> list[dict]:
    """Plan every pad route against the placed macro."""
    pins = macro_pin_boxes(layout, top, pump_cell_name)
    macro_top = _pump_instance(top, pump_cell_name).bbox().top
    routed = {spec["macro_pin"] for spec in PAD_ASSIGNMENTS}
    missing = routed - pins.keys()
    if missing:
        raise ValueError(f"Macro lacks pins {sorted(missing)}")
    return [plan_route(layout, top, spec, pins, macro_top) for spec in PAD_ASSIGNMENTS]


def check_routes(
    plans: list[dict], pins: dict[str, db.Box], macro_extent: db.Box, dbu: float
) -> dict[str, int]:
    """Refuse a route set that touches another net, another pin or the macro body."""
    space = _to_dbu(ROUTE_SPACE_UM, dbu)
    by_net = {plan["net"]: route_shapes(plan, dbu) for plan in plans}
    for net, shapes in by_net.items():
        for layer, boxes in shapes.items():
            if layer == "via4":
                others = ("m4", "m5")
            elif layer == "via2":
                others = ("m2", "m3")
            elif layer == "via3":
                others = ("m3", "m4")
            else:
                others = (layer,)
            own = db.Region(boxes)
            for other_net, other_shapes in by_net.items():
                if other_net == net:
                    continue
                for other_layer in others:
                    if not (
                        own.sized(space) & db.Region(other_shapes[other_layer])
                    ).is_empty():
                        raise ValueError(
                            f"Route {net}/{layer} comes within {ROUTE_SPACE_UM} um of route {other_net}/{other_layer}"
                        )
            for pin_name, pin in pins.items():
                if pin_name == net:
                    continue
                if not (own.sized(space) & db.Region(pin)).is_empty():
                    raise ValueError(
                        f"Route {net}/{layer} comes within {ROUTE_SPACE_UM} um of pin {pin_name}"
                    )

    jogs = [plan["jog_clearance_above_macro"] for plan in plans]
    if min(jogs) <= 0:
        raise ValueError("An M4 jog enters the macro extent")
    for layer in ("m2", "via2", "m3", "via3", "m4", "via4"):
        if not (
            db.Region([box for shapes in by_net.values() for box in shapes[layer]])
            & db.Region(macro_extent)
        ).is_empty():
            raise ValueError(f"Route layer {layer} enters the macro extent")
    for plan in plans:
        net, pin = plan["net"], plan["pin"]
        south = plan["m5_south"]
        if (
            south.bottom < pin.bottom
            or south.bottom >= pin.top
            or not (south.left < pin.right and south.right > pin.left)
        ):
            raise ValueError(f"M5 trace for {net} does not start on its pin")
        if plan["m5_north"].top >= plan["pad_inner_edge"]:
            raise ValueError(f"M5 trace for {net} reaches into its pad cell")
    return {
        "min_jog_clearance_above_macro_um": round(min(jogs) * dbu, 4),
        "cross_net_violations": 0,
    }


def route_pads(layout: db.Layout, top: db.Cell) -> dict:
    """Add the M2-M5 hookup of every PAD_ASSIGNMENTS net, leaving VOUT unrouted."""
    dbu = layout.dbu
    layers = {key: layout.layer(info) for key, info in ROUTE_LAYERS.items()}
    m5_label = layout.layer(LY_M5_LABEL)
    pins = macro_pin_boxes(layout, top)
    macro_extent = _pump_instance(top).bbox()
    plans = plan_routes(layout, top)
    checks = check_routes(plans, pins, macro_extent, dbu)

    route_cell = layout.create_cell(ROUTE_CELL)
    records = []
    for plan in plans:
        shapes = route_shapes(plan, dbu)
        for layer, boxes in shapes.items():
            for box in boxes:
                route_cell.shapes(layers[layer]).insert(box)
        label_at = plan["pad_opening"].center()
        top.shapes(m5_label).insert(
            db.Text(plan["top_label"], db.Trans(label_at.x, label_at.y))
        )
        records.append(
            {
                "macro_pin": plan["net"],
                "top_label": plan["top_label"],
                "slot_pad": plan["slot_pad"],
                "pad_cell": plan["pad_cell"],
                "pad_terminal": plan["pad_terminal"],
                "pad_opening_box_um": _um_box(plan["pad_opening"], dbu),
                "macro_pin_box_um": _um_box(plan["pin"], dbu),
                "trace_width_um": plan["trace_width"] * dbu,
                "m2_bar_um": _um_box(plan["m2_bar"], dbu),
                "landing_stack_um": _um_box(plan["landing_stack"], dbu),
                "m5_south_um": _um_box(plan["m5_south"], dbu),
                "m4_jog_um": _um_box(plan["m4_jog"], dbu),
                "m5_north_um": _um_box(plan["m5_north"], dbu),
                "via4_turns_um": [_um_box(turn, dbu) for turn in plan["via4_turns"]],
                "jog_clearance_above_macro_um": round(
                    plan["jog_clearance_above_macro"] * dbu, 4
                ),
                "via_counts": {
                    "via2_pad": len(shapes["via2"]),
                    "via3_pad": len(shapes["via3"]),
                    "via4_pad": len(_via_boxes(plan["landing_stack"], dbu)),
                    "via4_turns": len(shapes["via4"])
                    - len(_via_boxes(plan["landing_stack"], dbu)),
                },
            }
        )
    top.insert(db.CellInstArray(route_cell.cell_index(), db.Trans()))

    vout = pins.get(UNROUTED_PIN)
    if vout is None:
        raise ValueError(f"Macro lacks the {UNROUTED_PIN} pin that must stay unrouted")
    return {
        "cell": route_cell.name,
        "placed_macro_extent_um": _um_box(macro_extent, dbu),
        "checks": checks,
        "routed_pins": records,
        "unrouted_pins": [
            {
                "macro_pin": UNROUTED_PIN,
                "macro_pin_box_um": _um_box(vout, dbu),
                "reason": UNROUTED_PIN_REASON,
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
        elif cname == ROUTE_CELL:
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
