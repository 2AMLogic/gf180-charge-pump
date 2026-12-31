# /// script
# dependencies = ["klayout==0.30.13"]
# ///
"""Verify full-die foundry LVS of charge_pump_hv_quarter.oas through its four pad connections."""

from __future__ import annotations

import argparse
import hashlib
import json
from runpy import run_path
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

from klayout import db

HERE = Path(__file__).resolve().parent
HV_DIR = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import die_assembly  # noqa: E402

_pin = run_path(str(HV_DIR / "shuttle_pin.py"))
IMAGE = _pin["IMAGE"]
LVS_DECK = "/workspace/gf180mcu/gf180mcuD/libs.tech/klayout/tech/lvs/gf180mcu.lvs"
TOP_CELL = "charge_pump_hv_quarter"
PUMP_CELL = "CHARGE_PUMP_HV"
DIE_OAS = HERE / "charge_pump_hv_quarter.oas"
# The archived north-port die shares the eight-unit west-port schematic.
FOUNDRY_REF = HV_DIR / "probes/bypass8-west-vout/foundry-reference.spice"
RESULTS_PATH = HERE / "lvs_results.json"

EXPECTED_PAD_MAP = {
    "vdd": "VDD",
    "vss": "VSS",
    "en": "EN",
    "pgood": "PGOOD",
}


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_die_schematic(path: Path) -> None:
    ref_text = FOUNDRY_REF.read_text()
    wrapper = (
        "\n.subckt charge_pump_hv_quarter VDD VSS EN PGOOD\n"
        "XCHARGE_PUMP_HV VDD VSS EN vout_unrouted PGOOD CHARGE_PUMP_HV\n"
        ".ends\n"
    )
    path.write_text(ref_text.rstrip() + "\n" + wrapper)


def _cut_en_route(src: Path, dst: Path) -> None:
    """Negative control: remove the EN M4 horizontal jog in PAD_ROUTING."""
    layout = db.Layout()
    layout.read(str(src))
    route_cell = layout.cell(die_assembly.ROUTE_CELL)
    if route_cell is None:
        raise RuntimeError(f"Missing {die_assembly.ROUTE_CELL} cell")
    m4_li = layout.find_layer(die_assembly.LY_M4)
    if m4_li is None:
        raise RuntimeError("Missing M4 layer")
    top = layout.cell(TOP_CELL)
    target_box = next(
        plan["m4_jog"]
        for plan in die_assembly.plan_routes(layout, top, PUMP_CELL)
        if plan["net"] == "en"
    )
    removed = 0
    for shape in list(route_cell.shapes(m4_li).each()):
        if shape.bbox() == target_box:
            shape.delete()
            removed += 1
    if removed != 1:
        raise RuntimeError(f"Expected to remove 1 EN M4 jog, removed {removed}")
    options = db.SaveLayoutOptions()
    options.format = "OASIS"
    layout.write(str(dst), options)


def _pair_summary(xref: db.LayoutToNetlist.CrossReference, cp) -> dict:
    """Return the status and per-object pair statuses of one circuit pair."""
    summary = {
        "status": "match" if str(cp.status()) == "Match" else str(cp.status()).lower()
    }
    for key, pairs in (
        ("devices", xref.each_device_pair(cp)),
        ("nets", xref.each_net_pair(cp)),
        ("pins", xref.each_pin_pair(cp)),
    ):
        summary[key] = dict(sorted(Counter(str(p.status()) for p in pairs).items()))
    return summary


def _run_foundry_lvs(
    scratch: Path, name: str, stream_path: Path, sch_path: Path
) -> dict:
    cmd = [
        "docker",
        "run",
        "--rm",
        "--network=none",
        "--platform",
        "linux/amd64",
        "-e",
        "QT_QPA_PLATFORM=offscreen",
        "-v",
        f"{scratch}:/work",
        "--workdir",
        "/tmp",
        "--entrypoint",
        "nix",
        IMAGE,
        "develop",
        "--offline",
        "/nix/var/nix/profiles/dev-profile",
        "--command",
        "klayout",
        "-b",
        "-r",
        LVS_DECK,
        "-rd",
        f"input=/work/{stream_path.name}",
        "-rd",
        f"topcell={TOP_CELL}",
        "-rd",
        f"schematic=/work/{sch_path.name}",
        "-rd",
        "run_mode=deep",
        "-rd",
        f"report=/work/{name}.lvsdb",
        "-rd",
        f"target_netlist=/work/{name}.spice",
        "-rd",
        "metal_level=5LM",
        "-rd",
        "metal_top=11K",
        "-rd",
        "mim_option=B",
        "-rd",
        "mim_cap=2",
    ]
    log = scratch / f"{name}.log"
    with log.open("w") as f:
        subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, check=True)

    lvsdb = db.LayoutVsSchematic()
    lvsdb.read(str(scratch / f"{name}.lvsdb"))
    xref = lvsdb.xref()

    summaries = {}
    pair_statuses = Counter()
    for cp in xref.each_circuit_pair():
        c1 = cp.first()
        c2 = cp.second()
        cname = c1.name if c1 is not None else c2.name
        pair_statuses[str(cp.status())] += 1
        if cname in (PUMP_CELL, TOP_CELL):
            summaries[cname] = _pair_summary(xref, cp)
    if PUMP_CELL not in summaries:
        raise RuntimeError(f"Missing {PUMP_CELL} circuit pair in {name}.lvsdb")
    pump_summary = summaries[PUMP_CELL]
    top_summary = summaries[TOP_CELL]
    top_summary["circuit_pair_statuses"] = dict(sorted(pair_statuses.items()))

    # Parse extracted top-level instance of CHARGE_PUMP_HV and its formal pin list.
    extracted_text = (scratch / f"{name}.spice").read_text().replace("\n+ ", " ")
    formal_pins: list[str] | None = None
    actual_nets: list[str] | None = None
    top_elements_on_signal: dict[str, list[str]] = {"EN": [], "PGOOD": []}
    in_top = False
    for line in extracted_text.splitlines():
        if line.startswith(f".SUBCKT {TOP_CELL}"):
            in_top = True
            continue
        if in_top and line.startswith(".ENDS"):
            in_top = False
            continue
        if line.startswith(f".SUBCKT {PUMP_CELL}"):
            formal_pins = line.split()[2:]
        if in_top:
            toks = line.split()
            if toks and toks[0].startswith("X") and toks[-1] == PUMP_CELL:
                actual_nets = toks[1:-1]
            for sig in ("EN", "PGOOD"):
                if toks and not toks[0].startswith(("*", ".")) and sig in toks[1:-1]:
                    top_elements_on_signal[sig].append(line)

    if formal_pins is None or actual_nets is None:
        raise RuntimeError(
            f"Could not locate {PUMP_CELL} subckt/instance in {name}.spice"
        )
    if len(formal_pins) != len(actual_nets):
        raise RuntimeError(f"Pin/net arity mismatch: {formal_pins} vs {actual_nets}")

    pin_to_top_net = dict(zip(formal_pins, actual_nets))
    pad_connections_match = (
        pin_to_top_net == EXPECTED_PAD_MAP
        and len(set(pin_to_top_net.values())) == len(EXPECTED_PAD_MAP)
        and "vout" not in pin_to_top_net
    )

    return {
        "pump_lvs": pump_summary,
        "top_level": top_summary,
        "macro_pin_to_top_net": dict(sorted(pin_to_top_net.items())),
        "vout_promoted_to_top": "vout" in pin_to_top_net,
        "distinct_routed_nets": len(set(pin_to_top_net.values())),
        "pad_connections_match": pad_connections_match,
        "signal_pad_esd_diodes": {
            sig: sum(1 for ln in lines if "diode_pd2nw_06v0" in ln)
            for sig, lines in sorted(top_elements_on_signal.items())
        },
        "signal_pad_non_esd_elements": {
            sig: [ln for ln in lines if "diode_pd2nw_06v0" not in ln]
            for sig, lines in sorted(top_elements_on_signal.items())
        },
    }


def run_verification() -> dict:
    with tempfile.TemporaryDirectory(prefix="hv-die-lvs-") as tmp:
        scratch = Path(tmp)
        die_copy = scratch / DIE_OAS.name
        die_copy.write_bytes(DIE_OAS.read_bytes())
        sch_path = scratch / "die_reference.spice"
        _write_die_schematic(sch_path)

        main_result = _run_foundry_lvs(scratch, "die_lvs", die_copy, sch_path)

        broken_oas = scratch / "en_open.oas"
        _cut_en_route(DIE_OAS, broken_oas)
        neg_result = _run_foundry_lvs(scratch, "en_open_lvs", broken_oas, sch_path)

    return {
        "shuttle_image": IMAGE,
        "lvs_deck": LVS_DECK,
        "top_cell": TOP_CELL,
        "macro_cell": PUMP_CELL,
        "die_oas_sha256": file_sha256(DIE_OAS),
        "foundry_reference_sha256": file_sha256(FOUNDRY_REF),
        "expected_pad_map": EXPECTED_PAD_MAP,
        "composed_die": main_result,
        "negative_control_en_open": {
            "mutation": "Removed EN M4 horizontal jog in PAD_ROUTING",
            "pump_lvs": neg_result["pump_lvs"],
            "macro_pin_to_top_net": neg_result["macro_pin_to_top_net"],
            "pad_connections_match": neg_result["pad_connections_match"],
            "en_connected_to_pad": neg_result["macro_pin_to_top_net"].get("en") == "EN",
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="Write lvs_results.json")
    mode.add_argument(
        "--check", action="store_true", help="Verify lvs_results.json matches live run"
    )
    args = parser.parse_args()

    result = run_verification()
    text = json.dumps(result, indent=2) + "\n"
    if args.write:
        RESULTS_PATH.write_text(text)
    if args.check:
        if RESULTS_PATH.read_text() != text:
            raise SystemExit("lvs_results.json does not match live verification")
        print("lvs_results.json matches live verification")
    elif not args.write:
        print(text)


if __name__ == "__main__":
    main()
