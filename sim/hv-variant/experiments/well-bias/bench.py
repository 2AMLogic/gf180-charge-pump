"""Render the well-bias experiment, bind fleet outputs to the decks, and replay measurements."""

import argparse
from collections import Counter
import gzip
import hashlib
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import compare

SOURCE = HERE / "charge_pump_hv.spice"
RESULTS = HERE / "results"
compare.DESIGN_NETLIST = SOURCE
CASES = {
    uid: (corner, mode, amps)
    for uid, corner, mode, amps in compare.unit_ids()
    if mode in ("load", "en_low", "disable")
}
DIODE_MODELS = {
    corner: "ss" if corner == "high_cold" else "typical" for corner in compare.SENTINELS
}
MODELS = {**compare.MODEL_SHA, **compare.HV_MODEL_SHA}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def diode_cards():
    diodes = []
    substrate = {}
    for line in SOURCE.read_text().splitlines():
        words = line.split()
        if not words or not words[0].startswith("d"):
            continue
        name, anode, cathode, model = words[:4]
        if model == "sc_diode":
            diodes.append((name, anode, cathode))
        elif model == "diode_dw2ps" and anode == "vss":
            substrate[name.removeprefix("dsub_")] = cathode
        else:
            raise ValueError(f"Unrecognized diode {line}")
    if SOURCE == HERE / "charge_pump_hv.spice":
        if not diodes or substrate != {name: cathode for name, _, cathode in diodes}:
            raise ValueError(
                "Each Schottky needs a matching cathode-to-substrate junction"
            )
        return diodes
    # Foundry LVS measures five cathode stripes per physical isolation well.
    wells = Counter(substrate.values())
    if len(substrate) != 27 or Counter(k for _, _, k in diodes) != {
        k: count * 5 for k, count in wells.items()
    }:
        raise ValueError("Physical diode stripes and isolation wells differ")
    pairs = sorted({(a, k) for _, a, k in diodes})
    if len(pairs) != 20:
        raise ValueError("Expected 20 distinct Schottky branches")
    return [(f"d{i}", a, k) for i, (a, k) in enumerate(pairs)]


def voltage(net):
    if net == "vss":
        return "0"
    if net == "vdd":
        return "v(vdd)"
    return f"v(xdut.{net})"


def deck(uid):
    corner, mode, amps = CASES[uid]
    original, *_ = compare.build_deck(corner, mode, amps, waveform_voltages=False)
    diode_lib = (
        f'.lib "{compare.FLEET_MODELS}/sm141064.ngspice" diode_{DIODE_MODELS[corner]}'
    )
    original = original.replace(".temp ", diode_lib + "\n.temp ", 1)
    diodes = diode_cards()
    nodes = sorted({node for _, a, k in diodes for node in (a, k)} - {"vss"})
    original = original.replace(
        "save ", "save " + " ".join(map(voltage, nodes)) + " ", 1
    )
    measurements = []
    for name, a, k in diodes:
        measurements.extend(
            [
                f"let difference={voltage(k)}-{voltage(a)}",
                f"meas tran rev_{name} max difference",
                f"meas tran neg_{name} min difference",
            ]
        )
    for k in sorted({k for _, _, k in diodes}):
        # Preserve the measurement order of archived schematic and physical decks.
        order = (
            ("max", "min")
            if SOURCE == HERE / "charge_pump_hv.spice"
            else ("min", "max")
        )
        measurements.extend(f"meas tran dw_{k}_{op} {op} {voltage(k)}" for op in order)
    return original.replace("\nquit\n", "\n" + "\n".join(measurements) + "\nquit\n")


def render(destination, cases):
    destination.mkdir(parents=True, exist_ok=True)
    decks = destination / "decks"
    decks.mkdir(exist_ok=True)
    shutil.copyfile(SOURCE, decks / SOURCE.name)
    rows = [
        {"id": uid, "text": deck(uid), "inputs": [], "outputs": [], "timeout_s": 3600}
        for uid in cases
    ]
    compare.render_deck_request(
        destination,
        rows,
        model_sha=MODELS,
        timeout_s=3600,
        job_timeout_s=4000,
        max_concurrent_jobs=3,
    )
    path = destination / "request.json"
    request = json.loads(path.read_text())
    request["batch"].update(max_units_per_job=1, interrupted_grace_s=180)
    path.write_text(json.dumps(request, indent=2) + "\n")


def measure(uid, log):
    text = log.decode()
    record = compare.record_from_log(uid, text)
    expected = deck(uid)
    required = set(
        re.findall(r"^meas tran ((?:rev_d|neg_d|dw_)\w+)", expected, re.MULTILINE)
    )
    extra = compare.read_measurements(text, required)
    m = record["measurements"]
    output = {
        key: m[key]
        for key in (
            "all_max",
            "pgood_initial",
            "hold_min",
            "hold_max",
            "settled_min",
            "settled_max",
            "release_max",
            "pre_disable_v",
            "t_discharged",
            "disabled_max",
            "standby_input_a",
            "standby_out_max",
            "recovery_out_min",
            "recovery_out_max",
        )
        if key in m
    }
    return {
        "deck_sha256": sha(expected.encode()),
        "log_sha256": sha(log),
        "measurements": output,
        "derived": record["derived"],
        "device_stress_v": record["mos_v"],
        "well_reverse_v": record["well_v"],
        "mim_plate_v": record["max_mim_v"],
        "pnp_reverse_v": record["max_pnp_be_v"],
        "exceedances": record["exceedances"],
        "diode_measurements_v": extra,
    }


def collect(runs):
    received = {}
    for run in runs:
        for unit in sorted(run.glob("*/unit.json")):
            folder = unit.parent
            uid = folder.name
            metadata = json.loads(unit.read_text())
            key, result = metadata["key"], metadata["result"]
            expected = deck(uid).encode()
            if (
                key["engine"] != "ngspice"
                or key["engine_version"] != "47"
                or result["id"] != uid
                or result["status"] != "pass"
                or result["exit_code"] != 0
                or result["deck_sha256"] != key["deck_sha256"]
                or key["deck_sha256"] != sha(expected)
                or (folder / key["deck"]).read_bytes() != expected
                or key["includes"] != {SOURCE.name: sha(SOURCE.read_bytes())}
                or (folder / SOURCE.name).read_bytes() != SOURCE.read_bytes()
            ):
                raise ValueError(f"{uid}: fleet inputs or completion differ")
            log = (folder / "stdout.bin").read_bytes() + (
                folder / "stderr.bin"
            ).read_bytes()
            if uid in received and received[uid] != log:
                raise ValueError(f"conflicting results for {uid}")
            received[uid] = log
    if not received:
        raise ValueError("No completed units")
    # Validate every requested result before updating the archive.
    for uid, log in received.items():
        measure(uid, log)
    RESULTS.mkdir(exist_ok=True)
    for uid, log in received.items():
        (RESULTS / (uid + ".log.gz")).write_bytes(gzip.compress(log, mtime=0))
    (RESULTS / "measurements.json").write_text(replay())


def replay():
    records = {
        p.name.removesuffix(".log.gz"): measure(
            p.name.removesuffix(".log.gz"), gzip.decompress(p.read_bytes())
        )
        for p in sorted(RESULTS.glob("*.log.gz"))
    }
    if not records:
        raise ValueError("No archived measurements")
    summary = {
        "circuit_sha256": sha(SOURCE.read_bytes()),
        "model_sha256": MODELS,
        "engine": "ngspice 47",
        "diode_corners": DIODE_MODELS,
        "pending": sorted(CASES.keys() - records.keys()),
        "cases": records,
    }
    return json.dumps(summary, indent=2, allow_nan=False) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--circuit", choices=("schematic", "native", "routed"), default="schematic"
    )
    subs = parser.add_subparsers(dest="command", required=True)
    renderer = subs.add_parser("render")
    renderer.add_argument("destination", type=Path)
    renderer.add_argument("--case", choices=CASES, action="append")
    collector = subs.add_parser("collect")
    collector.add_argument("runs", nargs="+", type=Path)
    subs.add_parser("check")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as scratch:
        if args.circuit != "schematic":
            SOURCE = Path(scratch) / "charge_pump_hv.spice"
            SOURCE.write_bytes(
                gzip.decompress(
                    (HERE / "physical" / f"{args.circuit}.spice.gz").read_bytes()
                )
            )
            compare.DESIGN_NETLIST = SOURCE
            RESULTS = HERE / "physical" / (args.circuit + "-results")
            CASES = {
                uid: row for uid, row in CASES.items() if row[1:] == ("load", 250e-6)
            }
        if args.command == "render":
            render(args.destination, args.case or CASES)
        elif args.command == "collect":
            collect(args.runs)
        elif (RESULTS / "measurements.json").read_text() != replay():
            raise SystemExit("Archived measurements changed on replay")
