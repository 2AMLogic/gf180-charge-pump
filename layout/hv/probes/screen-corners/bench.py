"""Fleet screen of the routed pump at the four 3.63 V corners outside the sentinel set.

Issue #266: the HV6 stress screen runs five sentinel corners, but the start-up
probes of `../reference-decap` show four more 3.63 V corners peaking higher as
routed than either failing sentinel: `ff` at 25 C and at 125 C, `fs` and `sf`
at -40 C. This bench runs the routed bench's load deck, with its six terminal
pairs per MOSFET, every MIM plate, both PNP polarities and every PMOS well, at
those corners as routed, with the reference bypass as it was sized on the
sentinels, and with the count the added corners size (`render` and `collect`),
and renders the 1.2 us start-up probes that re-check the count at every
screened corner (`sweep` and `collect-sweep`). Both run as `klt sim` deck
lists on the batch fleet. The west-port record uses the same probes locally
on a new extraction, with the eight installed units and two larger bypass substitutions.
The west-hold case uses the installed eight units and the full 24 us load deck at low_line.
"""

import argparse
import gzip
import importlib.util
import json
import os
import re
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
_SPEC = importlib.util.spec_from_file_location(
    "reference_bypass_bench", HERE.parent / "reference-decap" / "bench.py")
bypass = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = bypass
_SPEC.loader.exec_module(bypass)

routed, compare = bypass.routed, bypass.compare

RESULTS = HERE / "results"
SWEEP_RESULTS = HERE / "sweep"
WEST_RESULTS = HERE / "west-vout"
WEST_HOLD = HERE / "west-hold"
WEST_UNITS = (8, 32, 64)
#: The west-port stream and the routed-capacitance circuit of its one extraction. The device cards alone do
#: not tell routings apart, so both are pinned together: a new stream needs a new extraction and new pins.
WEST_GDS_SHA256 = "f80a1a6afe1ef7aade727f9c6a3eab79654a336ee2fb80c1beb32aeb3c04f3ad"
WEST_CIRCUIT_SHA256 = "ad38daa5f8b2515854380ba9bef1e7f73c80031e91c2e13e8633658e82a1b389"
#: The west-port stream with its records, frozen when issue #425 raised the reference bypass to 64 units.
WEST_LAYOUT = HERE.parent / "bypass8-west-vout"
#: The four 3.63 V corners outside the sentinel set, as `../reference-decap` probes them.
CORNERS = bypass.EXTRA_CORNERS
#: The circuits the screen records: as routed, with the bypass sized on the sentinels, and with the count
#: that keeps its 100 mV rule on the nine screened corners (`sweep/measurements.json`).
RECORD_UNITS = (0, bypass.UNITS, 64)
#: 40 x 40 um units on `ref` that the sweep probes at every screened corner.
SWEEP_UNITS = (0, 3, 4, 6, 8, 16, 32, 64)
#: The corners HV6 screens once the added four join the five sentinels.
SCREENED = {**compare.SENTINELS, **CORNERS}
#: The fleet settings of the routed bench: one unit per job, each under the 3600 s whole-job ceiling.
FLEET = {"timeout_s": 3600, "job_timeout_s": 3600, "max_concurrent_jobs": 3, "max_units_per_job": 1,
         "interrupted_grace_s": 180}
#: A 1.2 us probe takes about a minute, so five share one job and stay under the same ceiling.
SWEEP_FLEET = {**FLEET, "timeout_s": 600, "max_units_per_job": 5}
CASES = {f"load-{corner}-bypass{units}" for corner in CORNERS for units in RECORD_UNITS}
PROBES = {bypass.probe_id(corner, units) for corner in SCREENED for units in SWEEP_UNITS}
MODEL_SHA = compare.ALL_MODEL_SHA


def pairs(units):
    """The routed bench's screened terminal pairs of the circuit with `units` 40 x 40 um units on `ref` (0: as routed)."""
    return routed.circuit_pairs(bypass.circuit_text(units), bypass.AS_ROUTED_INVENTORY)


def point(corner):
    return compare.Point(*SCREENED[corner])


def deck(corner, units):
    """The routed bench's load deck at an added corner, on the circuit with `units`."""
    return routed.deck(corner, "load", point=point(corner), pairs=pairs(units))


def probe(corner, units):
    """The 1.2 us start-up probe of `../reference-decap` at a screened corner."""
    return bypass.probe_deck(corner, units)[0]


def write_request(destination, circuit_text, decks, settings):
    (destination / "decks").mkdir(parents=True, exist_ok=True)
    (destination / "decks/charge_pump_hv.spice").write_text(circuit_text)
    entries = [{"id": name, "text": text, "inputs": [], "outputs": [], "timeout_s": settings["timeout_s"]}
               for name, text in decks]
    compare.render_deck_request(destination, entries, model_sha=MODEL_SHA, **settings)


def render(destination):
    """Write `destination/bypass<N>/request.json`, the four added corners' load request per recorded circuit."""
    for units in RECORD_UNITS:
        write_request(destination / f"bypass{units}", bypass.circuit_text(units),
                      [(f"load-{corner}", deck(corner, units)) for corner in CORNERS], FLEET)


def render_sweep(destination):
    """Write `destination/bypass<N>/request.json`, the nine screened corners' probe request per swept count."""
    for units in SWEEP_UNITS:
        write_request(destination / f"bypass{units}", bypass.circuit_text(units),
                      [(f"probe-{corner}", probe(corner, units)) for corner in SCREENED], SWEEP_FLEET)


def read_run(run, units, prefix, spec_of, corners):
    """Yield `(corner, raw log)` for every passed unit of the batch `run` on the circuit with `units`.

    Each unit's deck, its include and its engine must be the ones this bench renders.
    """
    model = bypass.circuit_text(units).encode()
    sha = sha256(model).hexdigest()
    for unit in routed.read_report(run, {prefix + corner for corner in corners}):
        corner = unit["id"].removeprefix(prefix)
        yield corner, routed.read_unit(run, unit, spec_of(corner).encode(), model, sha)


# ------------------------------------------------------------------ fleet records


def input_hashes():
    """The GDS, the routed circuit both circuits derive from, and each screened circuit."""
    hashes = bypass.input_hashes()
    return {"gds_sha256": hashes["gds_sha256"],
            "routed_device_and_capacitance_netlist_sha256": hashes["routed_device_and_capacitance_netlist_sha256"],
            "device_and_capacitance_netlist_sha256": {
                f"bypass{units}": sha256(bypass.circuit_text(units).encode()).hexdigest()
                for units in RECORD_UNITS}}


def environment():
    return {"wire_resistance": "ideal", "wire_capacitance_corner": "nominal", "engine": "ngspice 47",
            "pdk_model_hashes_on_submit_host": MODEL_SHA,
            "corners": {name: list(values) for name, values in CORNERS.items()},
            "screened_corners": list(SCREENED)}


def score(uid, raw):
    """The routed bench's reading of one load log, with the hashes of its deck and circuit."""
    corner, units = uid.removeprefix("load-").split("-bypass")
    return {**routed.read_case(corner, "load", raw.decode(), pairs=pairs(int(units))),
            "deck_sha256": sha256(deck(corner, int(units)).encode()).hexdigest(),
            "log_sha256": sha256(raw).hexdigest()}


def collect(runs, output):
    """Collect one fleet run per recorded circuit, `{units: run directory}`, into `output`.

    The directory is published only after `check` accepts it as staged.
    """
    logs = {}
    for units, run in sorted(runs.items()):
        if units not in RECORD_UNITS:
            raise ValueError(f"no record is screened at {units} units")
        for corner, raw in read_run(run, units, "load-", lambda corner: deck(corner, units), CORNERS):
            logs[f"load-{corner}-bypass{units}"] = raw
    if logs.keys() != CASES:
        raise ValueError(f"incomplete cases: {sorted(CASES - logs.keys())}")
    document = {**input_hashes(), **environment(), "screen": "load",
                "results": {uid: score(uid, raw) for uid, raw in sorted(logs.items())}}
    routed.publish(output, logs, json.dumps(document, indent=2) + "\n", verify=check)


def check(directory):
    """Replay the archived load logs of `directory` against the GDS, the circuits, the decks and the logs."""
    expected_inputs = input_hashes()
    document = json.loads((directory / "measurements.json").read_text())
    if (any(document.get(k) != v for k, v in {**expected_inputs, **environment()}.items())
            or document["engine"] != "ngspice 47"
            or set(document["results"]) != CASES):
        raise ValueError("recorded inputs or case list differ")
    for uid, recorded in document["results"].items():
        measured = score(uid, gzip.decompress((directory / f"{uid}.log.gz").read_bytes()))
        if measured != recorded:
            raise ValueError(f"{uid}: archived log, deck or measurements differ")
    print(f"Verified {len(CASES)} routed simulations against the GDS, model, decks and logs.")


# --------------------------------------------------------------------- bypass sweep


def score_probe(corner, units, raw):
    """`../reference-decap`'s reading of one probe log, with the hashes of its deck, circuit and log."""
    deck, keys = bypass.probe_deck(corner, units)
    return bypass.score_probe(corner, units, None, bypass.circuit_text(units), deck, keys, raw)


def collect_sweep(runs, output):
    """Collect one fleet run per swept count, `{units: run directory}`, into `output`.

    The directory is published only after `check_sweep` accepts it as staged.
    """
    logs = {}
    for units, run in sorted(runs.items()):
        if units not in SWEEP_UNITS:
            raise ValueError(f"{units} units are not swept")
        for corner, raw in read_run(run, units, "probe-", lambda corner: probe(corner, units), SCREENED):
            logs[bypass.probe_id(corner, units)] = raw
    if logs.keys() != PROBES:
        raise ValueError(f"incomplete probes: {sorted(PROBES - logs.keys())}")
    document = {"engine": "ngspice 47", "pdk_model_hashes": MODEL_SHA,
                "routed_device_and_capacitance_netlist_sha256": bypass.routed_hash(),
                "tstop_s": bypass.PROBE_STOP_S, "late_window_s": [bypass.PROBE_LATE_S, bypass.PROBE_STOP_S],
                "probes": [score_probe(corner, units, logs[bypass.probe_id(corner, units)])
                           for units in SWEEP_UNITS for corner in SCREENED]}
    routed.publish(output, logs, json.dumps(document, indent=2) + "\n", verify=check_sweep)


def check_sweep(directory):
    """Replay the archived probe logs of `directory` against the circuits and the decks."""
    document = json.loads((directory / "measurements.json").read_text())
    if (document["engine"] != "ngspice 47" or document["pdk_model_hashes"] != MODEL_SHA
            or document["routed_device_and_capacitance_netlist_sha256"] != bypass.routed_hash()
            or document["tstop_s"] != bypass.PROBE_STOP_S
            or document["late_window_s"] != [bypass.PROBE_LATE_S, bypass.PROBE_STOP_S]
            or {row["id"] for row in document["probes"]} != PROBES):
        raise ValueError("recorded inputs or probe list differ")
    for row in document["probes"]:
        raw = gzip.decompress((directory / f"{row['id']}.log.gz").read_bytes())
        if score_probe(row["corner"], row["units"], raw) != row:
            raise ValueError(f"{row['id']}: archived log, deck or measurements differ")
    print(f"Verified {len(PROBES)} start-up probes against the circuits, decks and logs.")


def west_model(circuit, units):
    """Keep the west-port wiring fixed and add only the extra reference MIM cards."""
    if units == 8:
        return circuit
    if units not in WEST_UNITS or circuit.count(".ends charge_pump_hv") != 1:
        raise ValueError("expected a single charge pump and a swept bypass count")
    # The eight physical units are explicit cards. Preserve them and the extracted wires.
    # Keep the additional instance numbers distinct from the 549 extracted devices.
    first = 552
    cards = "".join(f"XC{i} ref vss cap_mim_2f0_m4m5_noshield c_length=40u c_width=40u\n"
                    for i in range(first, first + units - 8))
    return circuit.replace(".ends charge_pump_hv", cards + ".ends charge_pump_hv")


def west_inputs(circuit):
    """Accept only the west-port GDS and the circuit of its own extraction; return the GDS hash."""
    hv = WEST_LAYOUT
    gds_hash = sha256((hv / "charge_pump_hv.gds").read_bytes()).hexdigest()
    layout = json.loads((hv / "record.json").read_text())
    if layout["gds_sha256"] != gds_hash:
        raise ValueError("west-port stream differs from the layout record")
    if (gds_hash, sha256(circuit.encode()).hexdigest()) != (WEST_GDS_SHA256, WEST_CIRCUIT_SHA256):
        raise ValueError("west-port stream and circuit are not the pair of one extraction")
    cards = [line for line in circuit.splitlines() if line.startswith("X")]
    foundry = (hv / "extracted.spice").read_text().splitlines()
    if cards != [line for line in foundry if line.startswith("X")]:
        raise ValueError("west-port model differs from the foundry device cards")
    bypass_card = " ref vss cap_mim_2f0_m4m5_noshield c_length=40u c_width=40u"
    if len(cards) != 549 or sum(line.endswith(bypass_card) for line in cards) != 8:
        raise ValueError("expected 549 devices and eight reference bypass units")
    return gds_hash


def west_record(circuit, logs):
    """Bind every start-up probe to the west-port GDS, foundry cards and routed capacitance."""
    gds_hash = west_inputs(circuit)
    if len(logs) != len(WEST_UNITS) * len(SCREENED):
        raise ValueError("incomplete west-port probe set")
    probes = []
    for units in WEST_UNITS:
        model = west_model(circuit, units)
        for corner in SCREENED:
            deck, keys = bypass.probe_deck(corner, units)
            uid = bypass.probe_id(corner, units)
            raw = logs[uid]
            title = b"Circuit: " + deck.partition("\n")[0].lower().encode()
            if re.findall(rb"^Circuit:[^\r\n]*", raw, re.MULTILINE) != [title]:
                raise ValueError(f"{uid}: wrong probe title")
            probes.append(bypass.score_probe(corner, units, None, model, deck, keys, raw))
    return {"gds_sha256": gds_hash, "engine": "ngspice 47", "wire_resistance": "ideal",
            "wire_capacitance_corner": "nominal", "pdk_model_hashes": MODEL_SHA,
            "tstop_s": bypass.PROBE_STOP_S,
            "probes": probes}


def run_west_deck(circuit, deck, label, env):
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "charge_pump_hv.spice").write_text(circuit)
        return compare.run_spice(deck, work, "ngspice", label=label, env=env).encode()


def run_west(directory, jobs=1):
    """Repeat the local probes on the archived west-port extraction with the pinned models."""
    install = compare.verify_pdk(MODEL_SHA)
    env = dict(os.environ, PDK_ROOT=str(install.path.parent))
    circuit = gzip.decompress((WEST_RESULTS / "capacitance.spice.gz").read_bytes()).decode()
    west_inputs(circuit)

    def run(case):
        corner, units = case
        deck = probe(corner, units)
        uid = bypass.probe_id(corner, units)
        return uid, run_west_deck(west_model(circuit, units), deck, uid, env)

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        logs = dict(pool.map(run, [(corner, units) for corner in SCREENED for units in WEST_UNITS]))
    document = west_record(circuit, logs)
    files = {f"{uid}.log.gz": raw for uid, raw in logs.items()}
    files["capacitance.spice.gz"] = circuit.encode()
    routed.publish_files(directory, files, json.dumps(document, indent=2) + "\n", verify=check_west)


def check_west(directory):
    circuit = gzip.decompress((directory / "capacitance.spice.gz").read_bytes()).decode()
    logs = {path.name.removesuffix(".log.gz"): gzip.decompress(path.read_bytes())
            for path in directory.glob("*.log.gz")}
    if west_record(circuit, logs) != json.loads((directory / "measurements.json").read_text()):
        raise ValueError("west-port probe inputs or measurements differ")
    print(f"Verified {len(logs)} west-port start-up probes against the GDS, circuits, decks and logs.")


def west_hold_inputs():
    """Build the 250 uA load deck and stress pairs from the installed west-port circuit."""
    circuit = gzip.decompress((WEST_RESULTS / "capacitance.spice.gz").read_bytes()).decode()
    west_inputs(circuit)
    pairs = routed.circuit_pairs(circuit, (363, 149, 10))
    title, body = routed.deck("low_line", "load", pairs=pairs).split("\n", 1)
    # ngspice echoes the title. The north-port run has the same corner and device cards.
    deck = f"{title} | west-port circuit {WEST_CIRCUIT_SHA256}\n{body}"
    return circuit, pairs, deck


def west_hold_record(pairs, deck, raw):
    if re.findall(rb"(?m)^ngspice-(\S+) done\s*$", raw) != [b"47"]:
        raise ValueError("expected a completed ngspice 47 run")
    row = routed.verified_case("low_line", "load", deck.encode(), raw, pairs=pairs)
    hold = row["measurements"]
    floor, ceiling = compare.BAND
    return {"gds_sha256": WEST_GDS_SHA256, "device_and_capacitance_netlist_sha256": WEST_CIRCUIT_SHA256,
            **routed.WIRE_MODEL, "engine": "ngspice 47", "pdk": compare.PDK_VARIANT,
            "pdk_revision": compare.pdk_pin(), "pdk_model_hashes": MODEL_SHA,
            "corner": point("low_line").key(), "load_a": 250e-6, "load_edge_s": 1e-9,
            "hold_s": [10e-6, 20e-6], "tstop_s": 24e-6,
            "floor_margin_mv": round(1000 * (hold["hold_min"] - floor), 5),
            "hv2_corner_pass": floor <= hold["hold_min"] <= hold["hold_max"] <= ceiling,
            "results": {"load-low_line": row}}


def run_west_hold(directory):
    circuit, pairs, deck = west_hold_inputs()
    install = compare.verify_pdk(MODEL_SHA)
    env = dict(os.environ, PDK_ROOT=str(install.path.parent))
    raw = run_west_deck(circuit, deck, "west-port low_line hold", env)
    record = west_hold_record(pairs, deck, raw)
    routed.publish(directory, {"load-low_line": raw}, json.dumps(record, indent=2) + "\n", verify=check_west_hold)


def check_west_hold(directory):
    _, pairs, deck = west_hold_inputs()
    raw = gzip.decompress((directory / "load-low_line.log.gz").read_bytes())
    record = west_hold_record(pairs, deck, raw)
    if record != json.loads((directory / "measurements.json").read_text()):
        raise ValueError("west-port hold inputs or measurements differ")
    hold = record["results"]["load-low_line"]["measurements"]
    print(f"West-port low_line at 250 uA, 10–20 us: {hold['hold_min']:.5f}–{hold['hold_max']:.5f} V, "
          f"{record['floor_margin_mv']:+.2f} mV to the floor.")


def runs_of(paths):
    runs = {}
    for run in paths:
        units = re.fullmatch(r"bypass(\d+)", run.name)
        if units is None:
            raise ValueError(f"run directory {run} is not named bypass<N>")
        runs[int(units.group(1))] = run
    return runs


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    maker = commands.add_parser("render", help="write the three four-case fleet requests")
    maker.add_argument("directory", type=Path)
    sweeper = commands.add_parser("sweep", help="write the bypass-count probe requests")
    sweeper.add_argument("directory", type=Path)
    for name, help_text in (("collect", "collect one run per recorded circuit"),
                            ("collect-sweep", "collect one run per swept count")):
        reader = commands.add_parser(name, help=help_text)
        reader.add_argument("runs", type=Path, nargs="*")
        reader.add_argument("--output", type=Path, required=True)
    west = commands.add_parser("west", help="run the west-port start-up probes locally")
    west.add_argument("directory", type=Path)
    west.add_argument("--jobs", type=int, default=1, help="number of simultaneous ngspice probes (default: 1)")
    hold = commands.add_parser("west-hold", help="run the west-port 250 uA low_line hold locally")
    hold.add_argument("directory", type=Path)
    commands.add_parser("check", help="replay the archived records against the circuits, decks and logs")
    args = parser.parse_args(argv)
    if args.command == "render":
        render(args.directory)
    elif args.command == "sweep":
        render_sweep(args.directory)
    elif args.command == "west":
        if args.jobs < 1:
            west.error("--jobs must be positive")
        run_west(args.directory, args.jobs)
    elif args.command == "west-hold":
        run_west_hold(args.directory)
    elif args.command == "collect":
        collect(runs_of(args.runs), args.output)
    elif args.command == "collect-sweep":
        collect_sweep(runs_of(args.runs), args.output)
    else:
        check(RESULTS)
        check_sweep(SWEEP_RESULTS)
        check_west(WEST_RESULTS)
        check_west_hold(WEST_HOLD)


if __name__ == "__main__":
    main()
