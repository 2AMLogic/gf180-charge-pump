"""HV8 cold start from an unpowered circuit, on the December 16 schematic (nominal corner, EN low, no load).

The five-sentinel ``en_low`` units start from a DC operating point with VIN already at its final value.
This probe keeps their devices, corner and 0.2 ns step and changes only the initial supply condition:

* ``ramp``: DC operating point at VIN = 0 V, then VIN rises linearly to 3.3 V in 100 ns.
* ``uic``: VIN is 3.3 V from t = 0 and the transient starts from ``uic`` initial conditions.

``python3 bench.py run`` simulates the two cases locally, one at a time, and archives their logs.
``python3 bench.py check`` replays the archived logs against ``measurements.json``.
"""

import gzip
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "sim"))
from sim.tests.support import FORMER, PRIOR, load, sha256_hex  # noqa: E402

compare = load("hv_cold_compare", ROOT / "sim/hv-variant/compare.py", register=True)

NETLIST = FORMER / "charge_pump_hv.spice"
# The archived decks used the pre-#422 renderer probes. The simulator received
# the December 16 NETLIST as its include, and the record uses only VOUT and time.
compare.DESIGN_NETLIST = PRIOR / NETLIST.name
RECORD = HERE / "measurements.json"
RAMP_S = 1e-7
TSTOP_S = 1e-5
CASES = ("ramp", "uic")
MEASURED = ("end_time", "idle_min", "idle_max", "vout_9p5us")


def build_deck(case):
    """The committed nominal ``en_low`` deck, cut at 10 us, with the supply's initial condition replaced."""
    timeline = {**compare.EN_LOW_TIMELINE, "tstop_s": TSTOP_S}
    deck, *_ = compare.build_deck("nominal", "en_low", 0.0, timeline)
    vin = compare.Point(*compare.SENTINELS["nominal"]).vin
    supply = f"vinput vdd 0 {vin:g}\n"
    tran = f"tran 0.2n {TSTOP_S:g} 0 0.2n"
    sample = "meas tran vout_9p5us FIND v(out) AT=9.5u\n"
    if deck.count(supply) != 1 or deck.count(tran) != 1 or deck.count("quit\n") != 1:
        raise ValueError("the en_low deck no longer has the lines this probe replaces")
    if case == "ramp":
        deck = deck.replace(supply, f"vinput vdd 0 pwl(0 0 {RAMP_S:g} {vin:g})\n")
    elif case == "uic":
        deck = deck.replace(tran, f"{tran} uic")
    else:
        raise ValueError(f"unknown case {case}")
    return deck.replace("quit\n", f"{sample}quit\n")


def read(case, log):
    values = compare.read_measurements(log, set(MEASURED))
    if values["end_time"] < TSTOP_S * (1 - 1e-6):
        raise ValueError(f"{case}: the transient stopped at {values['end_time']:g} s")
    return {"deck_sha256": sha256_hex(build_deck(case).encode()), "log_sha256": sha256_hex(log.encode()),
            "measurements": values}


def record_of(logs):
    return {"design_netlist_sha256": sha256_hex(NETLIST.read_bytes()), "corner": "nominal",
            "window_s": list(compare.EN_LOW_TIMELINE["idle_window_s"]), "bound_v": compare.OFF_MAX_V,
            "cases": {case: read(case, logs[case]) for case in CASES}}


def run():
    logs = {}
    for case in CASES:
        logs[case] = compare.probe_unit(build_deck(case), NETLIST, NETLIST.name, compare.ALL_MODEL_SHA,
                                        label=f"cold start {case}")
        (HERE / f"{case}.log.gz").write_bytes(gzip.compress(logs[case].encode(), mtime=0))
        print(case, read(case, logs[case])["measurements"], flush=True)
    RECORD.write_text(json.dumps(record_of(logs), indent=2) + "\n")


def check():
    logs = {case: gzip.decompress((HERE / f"{case}.log.gz").read_bytes()).decode() for case in CASES}
    if record_of(logs) != json.loads(RECORD.read_text()):
        raise SystemExit("measurements.json does not match the archived logs and decks")


if __name__ == "__main__":
    {"run": run, "check": check}[sys.argv[1]]()
