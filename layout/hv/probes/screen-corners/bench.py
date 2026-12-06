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
lists on the batch fleet.
"""

import argparse
from contextlib import contextmanager
from hashlib import sha256
import gzip
import importlib.util
import json
from pathlib import Path
import re
import sys
import tempfile

HERE = Path(__file__).resolve().parent
_SPEC = importlib.util.spec_from_file_location(
    "reference_bypass_bench", HERE.parent / "reference-decap" / "bench.py")
bypass = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = bypass
_SPEC.loader.exec_module(bypass)

routed, compare = bypass.routed, bypass.compare

RESULTS = HERE / "results"
SWEEP_RESULTS = HERE / "sweep"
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
MODEL_SHA = {**compare.MODEL_SHA, **compare.HV_MODEL_SHA}


@contextmanager
def circuit(units):
    """The routed bench on the circuit with `units` 40 x 40 um units on `ref` (0: as routed)."""
    restore = routed.NETLIST, routed.INVENTORY
    with tempfile.TemporaryDirectory() as tmp:
        variant = Path(tmp) / "capacitance.spice.gz"
        variant.write_bytes(gzip.compress(bypass.circuit_text(units).encode(), mtime=0))
        routed.NETLIST, routed.INVENTORY = variant, bypass.AS_ROUTED_INVENTORY
        try:
            yield variant
        finally:
            routed.NETLIST, routed.INVENTORY = restore


def point(corner):
    return compare.Point(*SCREENED[corner])


def deck(corner, units):
    """The routed bench's load deck at an added corner, on the circuit with `units`."""
    with circuit(units):
        return routed.deck(corner, "load", point=point(corner))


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
    report = compare.load_deck_report(run)
    if report["backend"] != "batch":
        raise ValueError("a batch fleet report is required")
    model = bypass.circuit_text(units).encode()
    sha = sha256(model).hexdigest()
    for unit in report["units"]:
        corner = unit["id"].removeprefix(prefix)
        if not unit["id"].startswith(prefix) or corner not in corners:
            raise ValueError(f"unknown unit {unit['id']}")
        if unit["status"] != "pass":
            continue
        spec = spec_of(corner).encode()
        record = json.loads((run / unit["id"] / "unit.json").read_text())
        if (unit["deck_sha256"] != sha256(spec).hexdigest()
                or record["key"]["includes"].get("charge_pump_hv.spice") != sha
                or (run / unit["id"] / unit["deck"]).read_bytes() != spec
                or (run / unit["id"] / "charge_pump_hv.spice").read_bytes() != model
                or str(unit["engine_version"]) != "47"):
            raise ValueError(f"{unit['id']}: deck, device model or engine differs")
        yield corner, (run / unit["stdout"]).read_bytes() + (run / unit["stderr"]).read_bytes()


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
    with circuit(int(units)):
        return {**routed.read_case(corner, "load", raw.decode()),
                "deck_sha256": sha256(deck(corner, int(units)).encode()).hexdigest(),
                "log_sha256": sha256(raw).hexdigest()}


def collect(runs, output):
    """Collect one fleet run per recorded circuit, `{units: run directory}`, into `output`.

    The directory is published only after its replays equal the document.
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
    routed.publish(output, logs, json.dumps(document, indent=2) + "\n",
                   verify=lambda staged: check(staged, input_hashes(), document))


def check(directory, expected_inputs=None, expected=None):
    """Replay the archived load logs of `directory` against the GDS, the circuits, the decks and the logs."""
    expected_inputs = input_hashes() if expected_inputs is None else expected_inputs
    document = json.loads((directory / "measurements.json").read_text()) if expected is None else expected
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
    text, keys = bypass.probe_deck(corner, units)
    log = raw.decode()
    if re.findall(r"(?m)^ngspice-(\d+) done\s*$", log) != ["47"]:
        raise ValueError(f"probe {corner} bypass={units} is not a completed ngspice 47 run")
    return {"id": bypass.probe_id(corner, units), "corner": corner, "units": units, "control": None,
            "circuit_sha256": sha256(bypass.circuit_text(units).encode()).hexdigest(),
            "deck_sha256": sha256(text.encode()).hexdigest(), "log_sha256": sha256(raw).hexdigest(),
            "measurements": bypass.read_probe(log, keys)}


def collect_sweep(runs, output):
    """Collect one fleet run per swept count, `{units: run directory}`, into `output`."""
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
    routed.publish(output, logs, json.dumps(document, indent=2) + "\n",
                   verify=lambda staged: check_sweep(staged, document))


def check_sweep(directory, expected=None):
    """Replay the archived probe logs of `directory` against the circuits and the decks."""
    document = json.loads((directory / "measurements.json").read_text()) if expected is None else expected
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
    commands.add_parser("check", help="replay results/ and sweep/ against the circuits, decks and logs")
    args = parser.parse_args(argv)
    if args.command == "render":
        render(args.directory)
    elif args.command == "sweep":
        render_sweep(args.directory)
    elif args.command == "collect":
        collect(runs_of(args.runs), args.output)
    elif args.command == "collect-sweep":
        collect_sweep(runs_of(args.runs), args.output)
    else:
        check(RESULTS)
        if SWEEP_RESULTS.exists():
            check_sweep(SWEEP_RESULTS)


if __name__ == "__main__":
    main()
