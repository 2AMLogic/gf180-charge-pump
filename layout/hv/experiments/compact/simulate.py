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


def external_result(log):
    return {
        "deck_sha256": sha256(deck("external").encode()).hexdigest(),
        "log_sha256": sha256(log).hexdigest(),
        "measurements": bench.compare.read_measurements(log.decode(), BACKFEED_KEYS),
    }


def check():
    bench.check(RESULTS, expected_inputs=input_hashes())
    recorded = json.loads((RESULTS / "measurements.json").read_text())
    log = gzip.decompress((RESULTS / "external.log.gz").read_bytes())
    if external_result(log) != recorded["external"]:
        raise ValueError("External VPP deck, log or measurements differ")
    print("Verified the compact pump's disabled external VPP measurement.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    maker = commands.add_parser("deck")
    maker.add_argument("case", choices=sorted(bench.CASES | {"external"}))
    commands.add_parser("check")
    args = parser.parse_args()
    if args.command == "deck":
        print(deck(args.case), end="")
    else:
        check()
