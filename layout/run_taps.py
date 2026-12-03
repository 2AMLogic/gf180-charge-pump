"""Check MOS guard rings and tap distances on the committed layout (#115).

Run with the signoff Python requirements. --check repeats the measurements
and compares them with layout/reports/taps.json.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import generate_layout as gen
import toolchain_pin

REPORT = Path(__file__).resolve().parent / "reports/taps.json"
NET_SPEC = gen.HERE / "tap_stack.json"
RULE_SOURCE = "gf180mcuD libs.tech/klayout/tech/drc/rule_decks/comp.rb (pinned open_pdks)"
# Source/drain and opposite-doping tap expressions are evaluated left to right.
# DF.13 measures within each connected Nwell island. DF.14 measures in substrate.
TAP_RULES = (
    ("DF.13", "22/0 & 31/0 & 21/0", "22/0 & 32/0 & 21/0", "21/0"),
    ("DF.14", "22/0 & 32/0 - 21/0", "22/0 & 31/0 - 21/0", None),
)


def measure(stream: Path, devices: list[gen.Device]) -> dict:
    from klayout import db
    from klayout_tools.ring_check import run_ring_check
    from klayout_tools.tap_distance import run_tap_distance

    layout = db.Layout()
    layout.read(str(stream))
    comp = layout.layer(*gen.COMP)
    rings = []
    rails = {"DF.13": set(), "DF.14": set()}
    for device in devices:
        if gen.MODELS[device.model][0] == "pnp":
            # The PNP collector taps substrate; its base taps its own well.
            rails["DF.14"].add(gen.label_of(device.nets[0]))
            rails["DF.13"].add(gen.label_of(device.nets[1]))
        if gen.MODELS[device.model][0] != "mos":
            continue
        body = gen.label_of(device.nets[3])
        rails["DF.14" if device.model.startswith("nfet") else "DF.13"].add(body)
        cell = layout.cell(device.cell_name)
        if cell is None:
            raise ValueError(f"{device.cell_name}: missing MOS device cell")
        # Only the ring's COMP is local to the array cell. Clip out boundary
        # pin pads, keeping the entire ring and all of the enclosed unit shapes.
        box = cell.bbox_per_layer(comp)
        window = tuple(gen.um(v) for v in (box.left, box.bottom, box.right, box.top))
        row = {"cell": cell.name, "units": device.m, "body": body, "region_um": window}
        for name, layer in (("COMP", gen.COMP), ("Metal1", gen.METAL1)):
            check = run_ring_check(str(stream), [layer], top=cell.name, region_um=window, ignore_enclosed=True)
            row[name] = check["status"]
            if check["violations"]:
                row.setdefault("violations", []).extend(check["violations"])
        rings.append(row)

    distances = []
    for rule, active, taps, island in TAP_RULES:
        for voltage, selector, bound in (("LV", " - 55/0 - 112/1", 20), ("MV", " & 55/0", 15)):
            check = run_tap_distance(str(stream), active + selector, taps, bound, top=gen.TOP_CELL, island=island,
                                     net_spec=str(NET_SPEC), tap_nets=sorted(rails[rule]))
            row = {key: check[key] for key in ("subject", "taps", "island", "tap_nets", "max_distance_um", "status",
                                               "violation_count", "violations")}
            row.update(rule=f"{rule}_{voltage}", measurement=check.get("measurement"), reason=check.get("reason"))
            distances.append(row)
    passed = (bool(rings) and all(row["COMP"] == row["Metal1"] == "continuous" for row in rings)
              and all(row["status"] == "pass" for row in distances))
    return {"stream_sha256": gen.file_sha256(stream), "rule_source": RULE_SOURCE,
            "tap_stack": NET_SPEC.name, "rings": rings, "tap_distances": distances, "status": "pass" if passed else "fail"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        # Use the same installation for the identity check and the two
        # in-process klt checks, including when PATH has a separate klt.
        pins, pdk = toolchain_pin.require_pinned((sys.executable, "-m", "klayout_tools.cli"))
        _, devices, _, _ = gen.flatten(gen.NETLIST.read_text())
        report = measure(gen.STREAM, devices)
    except (toolchain_pin.PinsError, toolchain_pin.ToolchainDrift) as exc:
        print(exc, file=sys.stderr)
        return 3
    report["toolchain"] = {"klt": pins["klt_version"], "klayout": pins["klayout_package_exact"], "pdk": pdk["version"]}
    data = json.dumps(report, indent=2) + "\n"
    if args.check:
        if not REPORT.is_file():
            print(f"{REPORT}: missing", file=sys.stderr)
            return 2
        if REPORT.read_text() != data:
            print(f"{REPORT}: differs from a fresh check", file=sys.stderr)
            return 3
    else:
        REPORT.write_text(data)
    print(f"{len(report['rings'])} MOS rings, {len(report['tap_distances'])} tap-distance rules: {report['status']}")
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
