"""Render fleet requests and replay the HV6 stress screen on the named circuit."""

import argparse
import gzip
import hashlib
import importlib.util
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
HV = HERE.parents[1]
HV_COMPARE = HV.parents[1] / "sim/hv-variant/compare.py"


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


compare = load_module("well_tracking_compare", HV_COMPARE)
# The historical routed script imports a module named "compare". A caller
# can already have the unrelated 5 V harness under that name.
with patch.dict(sys.modules, {"compare": compare}):
    routed = load_module("routed_corners", HV / "probes/routed-corners/bench.py")

CORNERS = (*compare.SENTINELS, *routed.ADDED)
CASES = {
    f"hv-{corner}-i{amps * 1000:g}".replace(".", "p"): (corner, "load", amps)
    for corner in CORNERS for amps in (0, *compare.LOADS_A)
}
CASES.update({f"hv-{corner}-disable": (corner, "disable", 0.0) for corner in compare.SENTINELS})

# A short falsification probe at the corner of the largest December 16 miss.
# It has its own ID and time windows and never counts toward the fleet grid.
STARTUP_ID = "startup-high_cold"
POWERUP_ID = "powerup-nominal"
PROBES = {**CASES, STARTUP_ID: ("high_cold", "load", 0.00025), POWERUP_ID: ("nominal", "en_low", 0.0)}
STARTUP_TIMELINE = {
    "en_edge_s": (100e-9, 102e-9), "load_on_s": 1.4e-6, "load_off_s": 2.3e-6,
    "tstop_s": 2.7e-6, "idle_window_s": (0.8e-6, 1.4e-6), "settle_window_s": (1.9e-6, 2.3e-6),
}


def sha(content):
    return hashlib.sha256(content).hexdigest()


def circuit_bytes(path):
    data = path.read_bytes()
    return gzip.decompress(data) if path.suffix == ".gz" else data


def bench(uid, circuit):
    corner, mode, load = PROBES[uid]
    timeline = compare.DISABLE_TIMELINE if mode == "disable" else compare.FULL_TIMELINE
    if uid == STARTUP_ID:
        timeline = STARTUP_TIMELINE
    elif uid == POWERUP_ID:
        timeline = {**compare.EN_LOW_TIMELINE, "tstop_s": 10e-6}
    point = routed.corner_point(corner)
    if mode == "disable":
        pairs = compare.well_pairs(compare.TerminalPairs.of(circuit.decode(), routed.DUT, reverse_pnp=True))
        deck = routed.deck(corner, "shutdown", point=point, pairs=pairs, shutdown_stress=True)
        required, optional = {"all_max", "end_time"} | pairs.keys, set()
    else:
        # The archived renderer reads its circuit from DESIGN_NETLIST. Give
        # this invocation a private module and file so concurrent callers can
        # render different circuits and the pinned historical script can replay.
        with tempfile.TemporaryDirectory() as tmp:
            harness = load_module("well_tracking_load", HV_COMPARE)
            harness.DESIGN_NETLIST = Path(tmp) / "charge_pump_hv.spice"
            harness.DESIGN_NETLIST.write_bytes(circuit)
            deck, pairs, required, optional = harness.build_deck(corner, mode, load, timeline, point)
            if uid == POWERUP_ID:
                cold = load_module("well_tracking_cold_start", HV / "probes/cold-start/bench.py")
                cold.compare = harness
                deck = cold.build_deck("ramp")
                # The historical cold-start deck ends before EN rises.
                required = set(cold.MEASURED) | pairs.keys | {"all_max", "standby_input_a"}
    # ngspice 47 rejects a single save command with thousands of arguments.
    # Consecutive save commands accumulate the same terminal vectors.
    lines = []
    for line in deck.splitlines(keepends=True):
        if line.startswith("save ") and len(fields := line.split()[1:]) > 256:
            lines.extend("save " + " ".join(fields[i:i + 256]) + "\n" for i in range(0, len(fields), 256))
        else:
            lines.append(line)
    title, body = "".join(lines).split("\n", 1)
    title += f" | {uid} | circuit={sha(circuit)} deck_body={sha(body.encode())}"
    return title + "\n" + body, pairs, required, optional, timeline


def score(uid, circuit, raw):
    deck, pairs, required, optional, timeline = bench(uid, circuit)
    title = deck.splitlines()[0].lower()
    log = raw.decode()
    if re.findall(r"^Circuit: (.+)$", log, re.M) != [title]:
        raise ValueError(f"{uid}: log belongs to a different circuit or stimulus")
    if len(re.findall(r"^ngspice-47 done$", log, re.M)) != 1 or re.search(
        r"fatal error|timestep too small|save: too many args", log, re.I
    ):
        raise ValueError(f"{uid}: incomplete ngspice 47 log")
    values = compare.read_measurements(log, set(required), set(optional))
    values, deck_hash = compare.finish_record(values, timeline, compare.CURRENT_KEYS, uid, deck=deck)
    # The shared screen reports the worst well per family. Retain the affected
    # physical instances too when distinct wire terminals cross the same bound.
    well_peaks = {a: max(abs(values[f"pair{i}_min"]), abs(values[f"pair{i}_max"]))
                  for i, (a, b) in enumerate(pairs.pairs) if b == "0"}
    stress = compare.stress(pairs, values)
    if any(e["metric"] == "well_reverse" for e in stress["exceedances"]):
        stress["exceedances"] = [e for e in stress["exceedances"] if e["metric"] != "well_reverse"]
        for device, (model, nodes) in sorted(pairs.devices.items()):
            bulk = nodes[3]
            bound = compare.WELL_BOUND[model[5:]]
            if bulk != "0" and well_peaks[bulk] > bound:
                stress["exceedances"].append({
                    "instance": device, "model": model, "metric": "well_reverse", "node": bulk,
                    "value_v": well_peaks[bulk], "bound_v": bound,
                })
    value, instance, terminal = max(
        (peak, instance, metric)
        for family in stress["mos_v"].values()
        for metric, (peak, instance) in family.items()
        if metric in compare.FORWARD_METRICS
    )
    corner, mode, load = PROBES[uid]
    row = {
        "id": uid, "point": routed.corner_point(corner).key(), "load_a": load, "mode": mode,
        "deck_sha256": deck_hash, "log_sha256": sha(raw),
        "measurements": values, "timeline": timeline, **stress,
        "inventory": {"mos": len(pairs.devices), "mim": len(pairs.caps), "pnp": len(pairs.bipolar)},
        "worst_forward": {"value_v": value, "instance": instance, "metric": terminal,
                          "model": pairs.devices[instance][0]},
    }
    if uid == STARTUP_ID:
        row["diagnostic"] = "shortened startup, engagement and release"
    if mode == "disable":
        discharge = routed.read_case(corner, "shutdown", log)
        row["measurements"].update(discharge.pop("measurements"))
        row["derived"] = discharge
    else:
        row["derived"] = compare.derive(row)
        if uid == POWERUP_ID:
            row["diagnostic"] = "EN low with VIN ramped from 0 to 3.3 V in 100 ns"
            row["derived"]["hv8_pass"] = row["measurements"]["idle_max"] <= compare.OFF_MAX_V
    return row


def render(destination, circuit, units, *, workers=8):
    folder = destination / "decks"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "charge_pump_hv.spice").write_bytes(circuit)
    entries = [
        {"id": uid, "text": bench(uid, circuit)[0], "inputs": [], "outputs": [], "timeout_s": 3600}
        for uid in units
    ]
    compare.render_deck_request(destination, entries, model_sha=compare.ALL_MODEL_SHA, timeout_s=3600,
                                job_timeout_s=3600, max_concurrent_jobs=6, max_workers=workers, max_units_per_job=workers)


def grid_summary(cases):
    """Report each ratified row only once the fifty expected cases have been scored."""
    by_id = {case["id"]: case for case in cases}
    if len(cases) != len(CASES) or by_id.keys() != CASES.keys():
        raise ValueError("a grid summary requires every load, zero-load and shutdown case")
    corners = {}
    for corner in CORNERS:
        loads = {amps: by_id[uid]["measurements"] for uid, (name, mode, amps) in CASES.items()
                 if (name, mode) == (corner, "load")}
        hold = loads[0.00025]
        corners[corner] = {
            "hv2_hold_v": [hold["hold_min"], hold["hold_max"]],
            "hv7_settled_ripple_mv": 1000 * (hold["settled_max"] - hold["settled_min"]),
            "hv2_pass": hold["hold_min"] >= compare.BAND[0] and hold["hold_max"] <= compare.BAND[1],
            "hv3_peak_v": max(m["all_max"] for amps, m in loads.items() if amps <= 0.00025),
            "zero_load_peak_v": loads[0.0]["all_max"],
            "all_load_peak_v": max(m["all_max"] for m in loads.values()),
            "hv5_settled_v": {f"{amps * 1e3:g}mA": [loads[amps]["settled_min"], loads[amps]["settled_max"]]
                              for amps in compare.LOADS_A},
        }
    worst = max(cases, key=lambda case: case["worst_forward"]["value_v"])
    ceiling = max(cases, key=lambda case: case["measurements"]["all_max"])
    return {
        "cases": len(cases), "worst_forward": {"id": worst["id"], **worst["worst_forward"]},
        "forward_exceedances": sum(e["metric"] in compare.FORWARD_METRICS for c in cases for e in c["exceedances"]),
        "all_stress_exceedances": sum(len(c["exceedances"]) for c in cases),
        "largest_vout": {"id": ceiling["id"], "value_v": ceiling["measurements"]["all_max"]},
        "all_transients_within_ceiling": ceiling["measurements"]["all_max"] <= compare.CEILING_V,
        "hv2_pass": all(c["hv2_pass"] for c in corners.values()),
        "hv3_pass": all(c["hv3_peak_v"] <= compare.CEILING_V for c in corners.values()),
        "charged_shutdown_pass": all(c["derived"]["shutdown_pass"] for c in cases if c["mode"] == "disable"),
        "corners": corners,
    }


def document(circuit, logs, backend, gds, wire_model="capacitance"):
    source = {"circuit_sha256": sha(circuit), "gds_sha256": None}
    if gds is not None:
        receipt = json.loads((gds.parent / (wire_model + ".json")).read_text())
        layout = json.loads((gds.parent / "record.json").read_text())
        stream_hash = sha(gds.read_bytes())
        if (stream_hash != layout["gds_sha256"] or stream_hash != receipt["gds_sha256"]
                or receipt["schematic_sha256"] != layout["netlist_sha256"]
                or receipt["circuit_sha256"] != source["circuit_sha256"]):
            raise ValueError("simulated circuit differs from the stream's extraction")
        source.update(gds_sha256=stream_hash, wire_resistance=receipt["wire_resistance"],
                      schematic_sha256=layout["netlist_sha256"])
    cases = [score(uid, circuit, logs[uid]) for uid in sorted(logs)]
    if backend == "batch":
        source["grid"] = grid_summary(cases)
    return {
        **source,
        "model_sha256": compare.ALL_MODEL_SHA, "pdk": compare.pdk_pin(), "ngspice": "47",
        "backend": backend, "cases": cases,
    }


def check(output, circuit, units, backend, gds, wire_model="capacitance"):
    record = json.loads((output / "measurements.json").read_text())
    if {path.name for path in output.glob("*.log.gz")} != {uid + ".log.gz" for uid in units}:
        raise ValueError("log inventory differs from the requested case set")
    logs = {uid: gzip.decompress((output / (uid + ".log.gz")).read_bytes()) for uid in units}
    fresh = document(circuit, logs, backend, gds, wire_model)
    if record != json.loads(json.dumps(fresh, allow_nan=False)):
        raise ValueError("measured record differs from its inputs and replayed logs")
    misses = sum(len(case["exceedances"]) for case in fresh["cases"])
    print(f"Verified {len(units)} {backend} case(s) for {sha(circuit)} with {misses} stress exceedance(s)")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("render", "collect", "check", "probe"))
    p.add_argument("circuit", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("runs", type=Path, nargs="*")
    p.add_argument("--gds", type=Path, help="physical stream of the named extraction")
    p.add_argument("--wire-model", choices=("capacitance", "resistance"), default="capacitance",
                   help="layout extraction receipt used to verify the simulated circuit")
    p.add_argument("--unit", choices=sorted(PROBES), help="single development probe, or one fleet request")
    args = p.parse_args()
    if args.wire_model == "resistance" and args.gds is None:
        p.error("resistance requires --gds to bind the network to its layout")
    units = (args.unit,) if args.unit else CASES
    circuit = circuit_bytes(args.circuit)
    if args.action == "render":
        render(args.output, circuit, units, workers=1 if args.wire_model == "resistance" else 8)
        return
    if args.action == "check":
        check(args.output, circuit, units, "local" if args.unit else "batch", args.gds, args.wire_model)
        return
    if args.action == "probe":
        if not args.unit or args.runs:
            p.error("probe requires one --unit")
        if args.output.exists():
            p.error(f"output already exists: {args.output}")
        pdk = compare.verify_pdk(compare.ALL_MODEL_SHA)
        deck = bench(args.unit, circuit)[0]
        with tempfile.TemporaryDirectory(dir=args.output.parent) as scratch:
            work = Path(scratch)
            (work / "charge_pump_hv.spice").write_bytes(circuit)
            log = compare.run_spice(deck, work, "ngspice", label=args.unit,
                                    env={**os.environ, "PDK_ROOT": str(pdk.path.parent)})
        backend, logs = "local", {args.unit: log.encode()}
    else:
        if args.unit or not args.runs:
            p.error("collect requires fleet runs covering the entire grid")
        backend, logs = "batch", {}
        for run in args.runs:
            for unit in routed.read_report(run, CASES):
                uid = unit["id"]
                raw = routed.read_unit(run, unit, bench(uid, circuit)[0].encode(), circuit, sha(circuit))
                if uid in logs and logs[uid] != raw:
                    raise ValueError(f"conflicting completed runs for {uid}")
                logs[uid] = raw
        if set(logs) != set(CASES):
            raise ValueError(f"incomplete fleet grid, missing {sorted(set(CASES) - logs.keys())}")
    record = document(circuit, logs, backend, args.gds, args.wire_model)
    encoded = json.dumps(record, indent=2, allow_nan=False) + "\n"
    routed.publish(args.output, logs, encoded, lambda stage: check(stage, circuit, units, backend, args.gds, args.wire_model))


if __name__ == "__main__":
    main()
