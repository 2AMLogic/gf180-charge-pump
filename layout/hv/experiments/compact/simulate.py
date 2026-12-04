"""Reproduce the compact pump's load, charged shutdown and external VPP measurements."""

import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PROBES = HERE.parents[1] / "probes"
sys.path.insert(0, str(PROBES / "routed-corners"))
import bench

bench.NETLIST = HERE / "capacitance.spice.gz"
RESULTS = HERE / "results"
BACKFEED_KEYS = {
    "i_backfeed_10v_ss", "i_backfeed_10v_pk", "i_backfeed_6v_ss",
    "i_backfeed_6v_pk", "vout_en_low_idle", "idd_en_low",
}


def input_hashes():
    verification = json.loads((HERE / "verification.json").read_text())
    stream = sha256((HERE / "charge_pump_hv.gds").read_bytes()).hexdigest()
    model = sha256(gzip.decompress(bench.NETLIST.read_bytes())).hexdigest()
    if (verification["gds_sha256"] != stream
            or verification["interconnect"]["input_sha256"] != model):
        raise ValueError("Compact layout and model differ from extraction record")
    return {"gds_sha256": stream, "device_and_capacitance_netlist_sha256": model}


def deck(case):
    if case == "external":
        original = (PROBES / "external-vpp/disabled.cir").read_text()
        return original.replace("../../extracted.spice", "charge_pump_hv.spice")
    mode, corner = case.split("-", 1)
    return bench.deck(corner, mode)


def case_record(uid, spec, log):
    """Return one case's record of the deck bytes its run was validated against and its raw log."""
    if uid == "external":
        return {"deck_sha256": sha256(spec).hexdigest(), "log_sha256": sha256(log).hexdigest(),
                "measurements": bench.compare.read_measurements(log.decode(), BACKFEED_KEYS)}
    mode, corner = uid.split("-", 1)
    return {**bench.read_case(corner, mode, log.decode()), "deck_sha256": sha256(spec).hexdigest(),
            "log_sha256": sha256(log).hexdigest()}


NO_COMPATIBILITY = b"No compatibility mode selected!"


def batch_log(run, uid, spec, model_sha):
    """Return the log of one passed fleet unit after binding it to the deck and model."""
    record = json.loads((run / uid / "unit.json").read_text())
    key, result = record["key"], record["result"]
    if (result["id"] != uid or result["status"] != "pass" or result["exit_code"] != 0
            or key["engine"] != "ngspice"
            or str(key["engine_version"]) != "47" or str(result["engine_version"]) != "47"
            or key["deck_sha256"] != sha256(spec).hexdigest()
            or result["deck_sha256"] != key["deck_sha256"]
            or key["includes"] != {"charge_pump_hv.spice": model_sha}
            or (run / uid / key["deck"]).read_bytes() != spec):
        raise ValueError(f"{uid}: fleet unit does not bind this deck, model and ngspice 47")
    return (run / uid / "stdout.bin").read_bytes() + (run / uid / "stderr.bin").read_bytes()


def local_log(directory, uid, spec):
    """Return the log of one run made here with `ngspice -n -b bench.cir`."""
    if (directory / "bench.cir").read_bytes() != spec:
        raise ValueError(f"{uid}: local deck differs")
    if "ngspice-47" not in (directory / "version.txt").read_text():
        raise ValueError(f"{uid}: local simulator is not ngspice 47")
    return (directory / "stdout.bin").read_bytes() + (directory / "stderr.bin").read_bytes()


def archive(batch_runs, local_runs):
    """Write results/ from completed fleet units and local runs of the same decks."""
    inputs = input_hashes()
    model = gzip.decompress(bench.NETLIST.read_bytes())
    models = {**bench.compare.MODEL_SHA, **bench.compare.HV_MODEL_SHA}
    bench.compare.verify_pdk(models)
    logs, backends, records = {}, {}, {}
    for uid in sorted(bench.CASES | {"external"}):
        spec = deck(uid).encode()
        if uid in local_runs:
            directory = local_runs[uid]
            if (directory / "charge_pump_hv.spice").read_bytes() != model:
                raise ValueError(f"{uid}: simulated model differs")
            logs[uid], backends[uid] = local_log(directory, uid, spec), "local"
        else:
            owners = [run for run in batch_runs if (run / uid / "unit.json").exists()]
            if len(owners) != 1:
                raise ValueError(f"{uid}: expected exactly one completed run")
            logs[uid] = batch_log(owners[0], uid, spec, inputs["device_and_capacitance_netlist_sha256"])
            if (owners[0] / uid / "charge_pump_hv.spice").read_bytes() != model:
                raise ValueError(f"{uid}: simulated model differs")
            backends[uid] = "batch"
        records[uid] = case_record(uid, spec, logs[uid])
    document = {**inputs, "wire_resistance": "ideal", "wire_capacitance_corner": "nominal",
                "engine": "ngspice 47", "pdk_model_hashes_on_submit_host": models,
                "backend_by_case": backends,
                "results": {uid: row for uid, row in records.items() if uid != "external"},
                "external": records["external"]}
    RESULTS.mkdir()
    for uid, raw in logs.items():
        (RESULTS / f"{uid}.log.gz").write_bytes(gzip.compress(raw, mtime=0))
    (RESULTS / "measurements.json").write_text(json.dumps(document, indent=2, allow_nan=False) + "\n")
    check()


def check():
    bench.check(RESULTS, expected_inputs=input_hashes())
    recorded = json.loads((RESULTS / "measurements.json").read_text())
    if set(recorded["backend_by_case"]) != bench.CASES | {"external"}:
        raise ValueError("Recorded backends do not cover every case")
    for uid in recorded["backend_by_case"]:
        raw = gzip.decompress((RESULTS / f"{uid}.log.gz").read_bytes())
        if NO_COMPATIBILITY not in raw:
            raise ValueError(f"{uid}: run used an ngspice compatibility mode")
        if uid != "external" and b"ngspice-47 done" not in raw:
            raise ValueError(f"{uid}: log is not a completed ngspice 47 run")
    log = gzip.decompress((RESULTS / "external.log.gz").read_bytes())
    if case_record("external", deck("external").encode(), log) != recorded["external"]:
        raise ValueError("External VPP deck, log or measurements differ")
    print("Verified the compact pump's disabled external VPP measurement.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    maker = commands.add_parser("deck")
    maker.add_argument("case", choices=sorted(bench.CASES | {"external"}))
    commands.add_parser("check")
    archiver = commands.add_parser("archive")
    archiver.add_argument("--batch", type=Path, action="append", default=[],
                          help="fleet run directory holding one subdirectory per unit")
    archiver.add_argument("--local", action="append", default=[], metavar="CASE=DIR",
                          help="directory of a local `ngspice -n -b bench.cir` run")
    args = parser.parse_args()
    if args.command == "deck":
        print(deck(args.case), end="")
    elif args.command == "archive":
        archive(args.batch, {case: Path(directory) for case, directory in
                             (item.split("=", 1) for item in args.local)})
    else:
        check()
