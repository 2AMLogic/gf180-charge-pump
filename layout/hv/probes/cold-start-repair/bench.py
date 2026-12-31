"""HV8 cold start from an unpowered circuit, at the five sentinels (issue #422).

Three circuits run the same ten cases (EN low, zero load, 10 us, 0.2 ns):

* ``baseline``: the schematic before the repair (``baseline.spice``, a frozen copy);
* ``schematic``: ``design/charge_pump_hv.spice``;
* ``extracted``: the foundry device cards and routed capacitance of the changed layout
  (``capacitance.spice.gz``). Its conductors are ideal: no wire resistance is modelled.

Each case is one of two initial supply conditions:

* ``ramp``: DC operating point at VIN = 0 V, then VIN rises linearly to its value in 100 ns;
* ``uic``: VIN is at its value from t = 0 and the transient starts from ``uic`` initial conditions.

Every deck screens every MOS terminal pair, MIM plate, bipolar and well over the whole transient.

    python3 bench.py render DIR
    klt sim DIR/request.json --backend batch --wait-for-capacity 600 -o DIR/run --report-out DIR/run/report.json
    python3 bench.py collect DIR/run
    python3 bench.py check          # replay the archived logs against measurements.json and the netlist hashes

The ``routed`` set re-runs, on the changed layout's extraction, the loaded 250 uA transient at the nine corners
(HV2, HV3 and, from the EN edge, HV4) and the charged-output disable at the five sentinels (HV8), with the decks of
``../routed-corners``; ``render-routed``, ``collect-routed`` and ``check-routed`` are its three commands.
"""

import gzip
import importlib.util
import json
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT / "sim/hv-variant"))
import compare  # noqa: E402

_SPEC = importlib.util.spec_from_file_location("routed_corners_bench", HERE.parent / "routed-corners/bench.py")
routed = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(routed)

RECORD = HERE / "measurements.json"
LOGS = HERE / "logs"
NETLISTS = {
    "baseline": HERE / "baseline.spice",
    "schematic": ROOT / "design/charge_pump_hv.spice",
    "extracted": HERE / "capacitance.spice.gz",
}
CASES = ("ramp", "uic")
RAMP_S = 1e-7
TSTOP_S = 1e-5
MEASURED = ("end_time", "idle_min", "idle_max", "vout_9p5us", "all_max")


def netlist_bytes(circuit):
    data = NETLISTS[circuit].read_bytes()
    return gzip.decompress(data) if NETLISTS[circuit].suffix == ".gz" else data


@contextmanager
def circuit_netlist(circuit):
    """Point the shared deck builder at ``circuit``'s netlist, staged as ``<circuit>.spice``."""
    saved = compare.DESIGN_NETLIST
    with tempfile.TemporaryDirectory() as tmp:
        compare.DESIGN_NETLIST = Path(tmp) / f"{circuit}.spice"
        compare.DESIGN_NETLIST.write_bytes(netlist_bytes(circuit))
        try:
            yield compare.DESIGN_NETLIST
        finally:
            compare.DESIGN_NETLIST = saved


def units():
    for circuit in NETLISTS:
        for sentinel in compare.SENTINELS:
            for case in CASES:
                yield f"{circuit}-{sentinel}-{case}", circuit, sentinel, case


def build_deck(circuit, sentinel, case):
    """The sentinel's ``en_low`` deck, cut at 10 us, with the supply's initial condition replaced."""
    timeline = {**compare.EN_LOW_TIMELINE, "tstop_s": TSTOP_S}
    with circuit_netlist(circuit):
        deck, pairs, *_ = compare.build_deck(sentinel, "en_low", 0.0, timeline)
    vin = compare.Point(*compare.SENTINELS[sentinel]).vin
    supply = f"vinput vdd 0 {vin:g}\n"
    tran = f"tran 0.2n {TSTOP_S:g} 0 0.2n"
    if deck.count(supply) != 1 or deck.count(tran) != 1 or deck.count("quit\n") != 1:
        raise ValueError("the en_low deck no longer has the lines this bench replaces")
    if case == "ramp":
        deck = deck.replace(supply, f"vinput vdd 0 pwl(0 0 {RAMP_S:g} {vin:g})\n")
    else:
        deck = deck.replace(tran, f"{tran} uic")
    # Only the 0.5-10 us window of this deck is read; drop the recovery measures of the longer timeline.
    lines = [line for line in deck.splitlines() if " recovery_out_" not in line]
    deck = "\n".join(lines) + "\n"
    return deck.replace("quit\n", "meas tran vout_9p5us FIND v(out) AT=9.5u\nquit\n"), pairs


def read(circuit, sentinel, case, log):
    deck, pairs = build_deck(circuit, sentinel, case)
    values = compare.read_measurements(log, {*MEASURED, *pairs.keys})
    if values["end_time"] < TSTOP_S * (1 - 1e-6):
        raise ValueError(f"{circuit}-{sentinel}-{case}: the transient stopped at {values['end_time']:g} s")
    scored = compare.stress(pairs, values)
    return {
        "deck_sha256": compare.hashlib.sha256(deck.encode()).hexdigest(),
        "log_sha256": compare.hashlib.sha256(log.encode()).hexdigest(),
        "measurements": {key: values[key] for key in MEASURED},
        "pass": values["idle_max"] <= compare.OFF_MAX_V,
        "exceedances": scored["exceedances"],
    }


def record_of(logs):
    return {
        "netlist_sha256": {name: compare.hashlib.sha256(netlist_bytes(name)).hexdigest() for name in NETLISTS},
        "window_s": list(compare.EN_LOW_TIMELINE["idle_window_s"]),
        "bound_v": compare.OFF_MAX_V,
        "extracted_conductors": "ideal",
        "cases": {uid: read(circuit, sentinel, case, logs[uid]) for uid, circuit, sentinel, case in units()},
    }


def render(destination):
    destination = Path(destination)
    (destination / "decks").mkdir(parents=True, exist_ok=True)
    decks = []
    for circuit in NETLISTS:
        (destination / "decks" / f"{circuit}.spice").write_bytes(netlist_bytes(circuit))
    for uid, circuit, sentinel, case in units():
        deck, _ = build_deck(circuit, sentinel, case)
        decks.append({"id": uid, "text": deck, "inputs": [], "outputs": [], "timeout_s": 3000})
    compare.render_deck_request(destination, decks, model_sha=compare.ALL_MODEL_SHA, timeout_s=3000,
                                job_timeout_s=3400, max_concurrent_jobs=8, max_workers=4, max_units_per_job=4)


def archived():
    return {uid: gzip.decompress((LOGS / f"{uid}.log.gz").read_bytes()).decode() for uid, *_ in units()}


def archive(run_dir, cases, logs_dir):
    """Archive the log of every case of a batch run; a missing or failed case ends the collection."""
    passed = {unit["id"]: unit for unit in routed.read_report(run_dir, cases)}
    if set(passed) != set(cases):
        raise SystemExit(f"cases without a passing run: {sorted(set(cases) - set(passed))}")
    logs_dir.mkdir(exist_ok=True)
    for unit in passed.values():
        compare.archive_unit_log(Path(run_dir), unit, logs_dir)


def collect(run_dir):
    archive(run_dir, [uid for uid, *_ in units()], LOGS)
    RECORD.write_text(json.dumps(record_of(archived()), indent=2) + "\n")
    for uid, row in json.loads(RECORD.read_text())["cases"].items():
        print(uid, f"{row['measurements']['idle_max']:.6f}", row["pass"], len(row["exceedances"]))


ROUTED_RECORD = HERE / "routed.json"
ROUTED_LOGS = HERE / "routed-logs"
#: The routed-corners deck has no enable-time reading; these are added to its load case.
ENTRY = ("meas tran t_rise_8v WHEN v(out)=8.0 RISE=1\n"
         "meas tran after_entry_min MIN v(out) from=10.1u to=20u\n")


def routed_units():
    for corner in (*compare.SENTINELS, *routed.ADDED):
        yield f"load-{corner}", "load", corner
    for corner in compare.SENTINELS:
        yield f"shutdown-{corner}", "shutdown", corner


def routed_pairs():
    text = netlist_bytes("extracted").decode()
    record = json.loads((HERE.parents[1] / "record.json").read_text())
    models = record["instances_by_model"]
    inventory = (sum(n for m, n in models.items() if m.startswith(("nfet", "pfet"))),
                 models["cap_mim_2f0_m4m5_noshield"], models["pnp_05p00x05p00"])
    return routed.circuit_pairs(text, inventory)


def routed_deck(mode, corner, pairs):
    deck = routed.deck(corner, mode, pairs=pairs)
    if mode == "load":
        deck = deck.replace("let end_time", ENTRY + "let end_time")
    return deck


def routed_read(mode, corner, log, pairs):
    deck = routed_deck(mode, corner, pairs)
    row = {"deck_sha256": compare.hashlib.sha256(deck.encode()).hexdigest(),
           "log_sha256": compare.hashlib.sha256(log.encode()).hexdigest(),
           **routed.read_case(corner, mode, log, pairs=pairs)}
    if mode == "load":
        entry = compare.read_measurements(log, {"t_rise_8v", "after_entry_min"})
        row["entry_after_en_us"] = (entry["t_rise_8v"] - 101e-9) * 1e6
        row["after_entry_min_v"] = entry["after_entry_min"]
        row.pop("reverse_failures")
        row["reverse_failures"] = routed.read_case(corner, mode, log, pairs=pairs)["reverse_failures"]
    return row


def routed_record(logs):
    pairs = routed_pairs()
    return {"netlist_sha256": compare.hashlib.sha256(netlist_bytes("extracted")).hexdigest(),
            "extracted_conductors": "ideal",
            "cases": {uid: routed_read(mode, corner, logs[uid], pairs) for uid, mode, corner in routed_units()}}


def render_routed(destination):
    destination = Path(destination)
    (destination / "decks").mkdir(parents=True, exist_ok=True)
    (destination / "decks/charge_pump_hv.spice").write_bytes(netlist_bytes("extracted"))
    pairs = routed_pairs()
    decks = [{"id": uid, "text": routed_deck(mode, corner, pairs), "inputs": [], "outputs": [], "timeout_s": 3600}
             for uid, mode, corner in routed_units()]
    compare.render_deck_request(destination, decks, model_sha=compare.ALL_MODEL_SHA, timeout_s=3600,
                                job_timeout_s=3600, max_concurrent_jobs=14, max_units_per_job=1,
                                interrupted_grace_s=180)


def archived_routed():
    return {uid: gzip.decompress((ROUTED_LOGS / f"{uid}.log.gz").read_bytes()).decode()
            for uid, *_ in routed_units()}


def collect_routed(run_dir):
    archive(run_dir, [uid for uid, *_ in routed_units()], ROUTED_LOGS)
    ROUTED_RECORD.write_text(json.dumps(routed_record(archived_routed()), indent=2) + "\n")


def check_routed():
    if routed_record(archived_routed()) != json.loads(ROUTED_RECORD.read_text()):
        raise SystemExit("routed.json does not match the archived logs, decks and netlist")


def check():
    if record_of(archived()) != json.loads(RECORD.read_text()):
        raise SystemExit("measurements.json does not match the archived logs, decks and netlists")


if __name__ == "__main__":
    command, *arguments = sys.argv[1:]
    {"render": render, "collect": collect, "check": check, "render-routed": render_routed,
     "collect-routed": collect_routed, "check-routed": check_routed}[command](*arguments)
