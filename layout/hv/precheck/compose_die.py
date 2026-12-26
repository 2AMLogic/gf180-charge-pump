# /// script
# dependencies = ["klayout==0.30.13"]
# ///
"""Place CHARGE_PUMP_HV in the wafer.space slot_0p5x0p5 frame for full-die precheck."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from klayout import db

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import die_assembly  # noqa: E402

PUMP_GDS = HERE.parent / "probes" / "north-vout" / "charge_pump_hv.gds"

TOP_CELL = "charge_pump_hv_quarter"
PUMP_CELL = "CHARGE_PUMP_HV"
DIE_EXTENT_UM = (0.0, 0.0, 1936.0, 2531.0)
CORE_AREA_UM = (442.0, 442.0, 1494.0, 2089.0)
# The macro is centered on the core window and the translation truncated to whole microns.
PLACEMENT_DX_UM = 569.0
PLACEMENT_DY_UM = 748.0

# Accepted frame inputs:
# - S18 0p5x0p5_5v template chip_top.gds from wafer-space/gf180mcu-project-template@01a69b1d
# - Stripped frame-only OASIS derived from that same chip_top.gds (top cell demo_quarter)
# - Committed frame_only.oas in this directory (top cell charge_pump_hv_quarter)
TEMPLATE_GDS_SHA256 = "02e8be71bef73b4cd4beb5eeccb375a32bda9332e04c23e1f8fd0fb66c218c4a"
SOURCE_FRAME_OAS_SHA256 = "cb5752e9528a2d300628ce06dcf242bca2f2bb30ff55359fefd31c59276ece60"
COMMITTED_FRAME_OAS_SHA256 = "bc5ffc942b2a49320c36a3e9395181ba86a47da926d11008c1e3eedc28fe0307"
PUMP_GDS_SHA256 = "9d74d6aeea82f53370cc8d9a6424ed6f8cedec31234d56c6269a5360c1fbd3ae"


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_pinned(path: Path, allowed_digests: set[str]) -> tuple[db.Layout, str]:
    digest = file_sha256(path)
    if digest not in allowed_digests:
        raise ValueError(
            f"Unexpected layout revision for {path}: got {digest}, "
            f"expected one of {sorted(allowed_digests)}"
        )
    layout = db.Layout()
    layout.read(str(path))
    return layout, digest


def verify_macro_geometry(
    composed: db.Layout,
    top: db.Cell,
    pump_src: db.Layout,
    frame_layout: db.Layout,
    frame_top: db.Cell,
) -> dict:
    """Verify placement bounds, frame non-overlap, and per-layer polygon XOR."""
    macro_cell = composed.cell(PUMP_CELL)
    if macro_cell is None:
        raise ValueError(f"Missing placed subcell {PUMP_CELL}")

    placed_insts = [i for i in top.each_inst() if i.cell.name == PUMP_CELL]
    if len(placed_insts) != 1:
        raise ValueError(f"Expected 1 {PUMP_CELL} instance, found {len(placed_insts)}")
    placed_box = placed_insts[0].dbbox()

    core = db.DBox(*CORE_AREA_UM)
    if not placed_box.inside(core):
        raise ValueError(
            f"Placed macro {placed_box} extends outside slot_0p5x0p5 core {core}"
        )

    # Confirm zero frame polygons overlap the translated macro extent (except layer 0/0 outline).
    macro_dbu_box = db.Box(
        round(placed_box.left / frame_layout.dbu),
        round(placed_box.bottom / frame_layout.dbu),
        round(placed_box.right / frame_layout.dbu),
        round(placed_box.top / frame_layout.dbu),
    )
    frame_overlaps = []
    for li in frame_layout.layer_indexes():
        info = frame_layout.get_info(li)
        if info == db.LayerInfo(0, 0):
            continue
        inter = db.Region(frame_top.begin_shapes_rec(li)) & db.Region(macro_dbu_box)
        if not inter.is_empty():
            frame_overlaps.append(f"{info.layer}/{info.datatype}")
    if frame_overlaps:
        raise ValueError(
            f"Frame polygons overlap placed macro extent on layers: {frame_overlaps}"
        )

    # Per-layer polygon XOR between placed subcell and standalone GDS.
    src_top = pump_src.top_cell()
    if abs(composed.dbu - pump_src.dbu) > 1e-12:
        raise ValueError(f"DBU mismatch: {composed.dbu} vs {pump_src.dbu}")

    src_layers = {pump_src.get_info(li): li for li in pump_src.layer_indexes()}
    xor_mismatches = {}
    checked_layers = 0
    for info, src_li in sorted(src_layers.items(), key=lambda kv: (kv[0].layer, kv[0].datatype)):
        dst_li = composed.find_layer(info)
        src_reg = db.Region(src_top.begin_shapes_rec(src_li))
        dst_reg = (
            db.Region(macro_cell.begin_shapes_rec(dst_li))
            if dst_li >= 0
            else db.Region()
        )
        diff = src_reg ^ dst_reg
        checked_layers += 1
        if not diff.is_empty():
            xor_mismatches[f"{info.layer}/{info.datatype}"] = diff.count()
    if xor_mismatches:
        raise ValueError(f"Per-layer polygon XOR mismatch: {xor_mismatches}")

    return {
        "top_cell": top.name,
        "macro_cell": PUMP_CELL,
        "dbu_um": composed.dbu,
        "die_extent_um": [
            top.dbbox().left,
            top.dbbox().bottom,
            top.dbbox().right,
            top.dbbox().top,
        ],
        "core_area_um": list(CORE_AREA_UM),
        "placement_transform": {
            "dx_um": PLACEMENT_DX_UM,
            "dy_um": PLACEMENT_DY_UM,
            "rotation_deg": 0,
            "mirror": False,
            "scale": 1.0,
        },
        "placed_macro_extent_um": [
            round(placed_box.left, 4),
            round(placed_box.bottom, 4),
            round(placed_box.right, 4),
            round(placed_box.top, 4),
        ],
        "core_clearances_um": {
            "left": round(placed_box.left - core.left, 4),
            "right": round(core.right - placed_box.right, 4),
            "bottom": round(placed_box.bottom - core.bottom, 4),
            "top": round(core.top - placed_box.top, 4),
        },
        "xor_layers_checked": checked_layers,
        "xor_diff_polygons": 0,
        "frame_overlap_layers": [],
    }


def compose(
    frame_path: Path,
    output: Path,
    *,
    frame_only: bool = False,
    extra_frame_digests: set[str] | None = None,
) -> dict:
    allowed = {TEMPLATE_GDS_SHA256, SOURCE_FRAME_OAS_SHA256, COMMITTED_FRAME_OAS_SHA256}
    if extra_frame_digests:
        allowed |= extra_frame_digests
    template, frame_digest = read_pinned(frame_path, allowed)
    chip = template.top_cell()

    # Keep only the wafer.space padframe, seal ring, ID/logo cells, and (0/0) die outline.
    frame_insts = [
        i.cell_inst
        for i in chip.each_inst()
        if i.cell.name.startswith(("gf180mcu_fd_io__", "gf180mcu_ws_ip__"))
        or i.cell.name == "sealring"
    ]
    chip.clear_insts()
    for inst in frame_insts:
        chip.insert(inst)
    for layer in template.layer_indexes():
        if template.get_info(layer) != db.LayerInfo(0, 0):
            chip.shapes(layer).clear()

    layout = db.Layout()
    layout.dbu = template.dbu
    top = layout.create_cell(TOP_CELL)
    top.copy_tree(chip)

    summary: dict = {
        "frame_input_sha256": frame_digest,
        "frame_instances": len(frame_insts),
        "frame_only": frame_only,
    }

    if not frame_only:
        pump_src, pump_digest = read_pinned(PUMP_GDS, {PUMP_GDS_SHA256})
        block = layout.create_cell(PUMP_CELL)
        block.copy_tree(pump_src.top_cell())
        top.insert(
            db.DCellInstArray(
                block.cell_index(), db.DTrans(PLACEMENT_DX_UM, PLACEMENT_DY_UM)
            )
        )
        summary["pump_gds_sha256"] = pump_digest
        summary.update(verify_macro_geometry(layout, top, pump_src, template, chip))
        summary["pad_routing"] = die_assembly.route_pads(layout, top)
        summary["dummy_fill"] = die_assembly.generate_dummy_fill(layout, top, PUMP_CELL)
    else:
        summary.update(
            {
                "top_cell": top.name,
                "dbu_um": layout.dbu,
                "die_extent_um": [
                    top.dbbox().left,
                    top.dbbox().bottom,
                    top.dbbox().right,
                    top.dbbox().top,
                ],
            }
        )

    expected_die = db.DBox(*DIE_EXTENT_UM)
    if top.dbbox() != expected_die:
        raise ValueError(f"Unexpected die extent: {top.dbbox()} != {expected_die}")
    if output.suffix != ".oas":
        raise ValueError("Use an OASIS output (.oas)")

    options = db.SaveLayoutOptions()
    options.format = "OASIS"
    layout.write(str(output), options)
    summary["output"] = output.name
    summary["output_sha256"] = file_sha256(output)
    summary["output_bytes"] = output.stat().st_size
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "frame",
        type=Path,
        help="Pinned template chip_top.gds or stripped frame_only.oas",
    )
    parser.add_argument("output", type=Path, help="Output OASIS path (.oas)")
    parser.add_argument(
        "--frame-only",
        action="store_true",
        help="Omit CHARGE_PUMP_HV to build the frame-only attribution control",
    )
    parser.add_argument(
        "--allow-frame-sha256",
        action="append",
        default=[],
        help="Additional allowed frame SHA-256 digest (e.g. committed frame_only.oas)",
    )
    args = parser.parse_args()
    summary = compose(
        args.frame,
        args.output,
        frame_only=args.frame_only,
        extra_frame_digests=set(args.allow_frame_sha256),
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
