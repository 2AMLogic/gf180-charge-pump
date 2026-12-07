"""Nine-corner output and stress screen, and the charged-shutdown cases, of the stage-1 shunt repair macro (issue #271).

The macro is the `repair` circuit of layout/hv/probes/shunt-repair, generated and laid out (README.md).
This bench runs the landed routed bench's own decks on the macro's own extraction: the 24 us load deck
at the five sentinels and the four added 3.63 V corners of spec/0004 D3, and the charged-shutdown deck
at the five sentinels. The circuit carries the macro's 549 foundry device cards and its routed
capacitance matrix with ideal conductors. It covers six terminal pairs per MOSFET, every MIM plate, both
PNP polarities and every raised well.

`render` writes the fleet request; `collect` binds a fleet run to the GDS, the circuit, the decks and
the logs; `check` replays `corners/` against them.
"""

import argparse
import gzip
import importlib.util
import json
import sys
import tempfile
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
HV = HERE.parents[1]

_SPEC = importlib.util.spec_from_file_location("screen_corners_bench", HERE.parents[1] / "probes" / "screen-corners" / "bench.py")
screen = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = screen
_SPEC.loader.exec_module(screen)

routed, compare = screen.routed, screen.compare

#: The macro's stream, its routed-capacitance circuit, the netlist it was generated from and the receipts that
#: verified them.
STREAM = HERE / "charge_pump_hv.gds"
CIRCUIT = HERE / "capacitance.spice.gz"
NETLIST = HV / "probes/shunt-repair/repair.spice"
RESULTS = HERE / "corners"
#: Foundry MOS, MIM and PNP cards the circuit must carry: 267 landed, 40 diode fingers, 48 inverter copies
#: and 8 PMOS switch fingers added, 2 MIM units dropped.
INVENTORY = (363, 149, 10)
#: The nine corners spec/0004 D3 screens, and the five sentinels its HV4 and HV8 keep.
SCREENED = screen.SCREENED
SENTINELS = tuple(compare.SENTINELS)
CASES = ({f"load-{corner}" for corner in SCREENED}
         | {f"shutdown-{corner}" for corner in SENTINELS})
FLEET = {"timeout_s": 3600, "job_timeout_s": 3600, "max_concurrent_jobs": 3, "max_units_per_job": 1,
         "interrupted_grace_s": 180}
MODEL_SHA = compare.ALL_MODEL_SHA


def circuit_text():
    return gzip.decompress(CIRCUIT.read_bytes())


@contextmanager
def circuit():
    """The routed bench on the macro's routed-capacitance circuit."""
    restore = routed.NETLIST, routed.INVENTORY
    with tempfile.TemporaryDirectory() as tmp:
        variant = Path(tmp) / "capacitance.spice.gz"
        variant.write_bytes(gzip.compress(circuit_text(), mtime=0))
        routed.NETLIST, routed.INVENTORY = variant, INVENTORY
        try:
            yield variant
        finally:
            routed.NETLIST, routed.INVENTORY = restore


def point(corner):
    return screen.point(corner)


def deck(uid):
    """The routed bench's own load or charged-shutdown deck of case `uid` on the macro's routed circuit."""
    mode, corner = uid.split("-", 1)
    with circuit():
        return routed.deck(corner, mode, point=point(corner))


def input_hashes():
    """The macro's stream and routed circuit, bound to the receipts that verified them."""
    record = json.loads((HERE / "record.json").read_text())
    gds_sha = sha256(STREAM.read_bytes()).hexdigest()
    if record["gds_sha256"] != gds_sha or record["netlist_sha256"] != sha256(NETLIST.read_bytes()).hexdigest():
        raise ValueError("stream or source netlist differs from the record")
    return {"gds_sha256": gds_sha, "device_and_capacitance_netlist_sha256": sha256(circuit_text()).hexdigest()}


def environment():
    return {"wire_resistance": "ideal", "wire_capacitance_corner": "nominal", "engine": "ngspice 47",
            "pdk_model_hashes_on_submit_host": MODEL_SHA,
            "corners": {corner: list(values) for corner, values in SCREENED.items()}}


def render(destination):
    """Write `destination/request.json`: the fourteen cases on the macro's routed circuit."""
    destination = Path(destination)
    (destination / "decks").mkdir(parents=True, exist_ok=True)
    (destination / "decks/charge_pump_hv.spice").write_bytes(circuit_text())
    entries = [{"id": uid, "text": deck(uid), "inputs": [], "outputs": [], "timeout_s": FLEET["timeout_s"]}
               for uid in sorted(CASES)]
    compare.render_deck_request(destination, entries, model_sha=MODEL_SHA, **FLEET)


def score(uid, raw):
    """The routed bench's reading of one log, with the hashes of its deck and circuit."""
    mode, corner = uid.split("-", 1)
    with circuit():
        return {**routed.read_case(corner, mode, raw.decode()),
                "deck_sha256": sha256(deck(uid).encode()).hexdigest(), "log_sha256": sha256(raw).hexdigest()}


def read_run(run):
    """Yield the unit id and raw log for each passed unit of the batch `run`, bound to its deck and circuit."""
    report = compare.load_deck_report(run)
    if report["backend"] != "batch":
        raise ValueError("a batch fleet report is required")
    model = circuit_text()
    sha = sha256(model).hexdigest()
    for unit in report["units"]:
        uid = unit["id"]
        if uid not in CASES:
            raise ValueError(f"unknown unit {uid}")
        if unit["status"] != "pass":
            continue
        yield uid, routed.read_unit(run, unit, deck(uid).encode(), model, sha)


def collect(run, output):
    """Collect the fleet `run` into `output`, after every deck binding and measurement verifies."""
    logs = dict(read_run(run))
    if logs.keys() != CASES:
        raise ValueError(f"incomplete cases: {sorted(CASES - logs.keys())}")
    document = {**input_hashes(), **environment(),
                "results": {uid: score(uid, raw) for uid, raw in sorted(logs.items())}}
    routed.publish(output, logs, json.dumps(document, indent=2) + "\n",
                   verify=lambda staged: check(staged, document))


def check(directory=None, expected=None):
    """Replay the archived logs of `directory` against the GDS, the circuit, the decks and the logs."""
    directory = RESULTS if directory is None else directory
    if expected is None and not (directory / "measurements.json").is_file():
        raise ValueError(f"no recorded run in {directory}: `collect` publishes one only when all {len(CASES)} cases bind")
    document = json.loads((directory / "measurements.json").read_text()) if expected is None else expected
    if (any(document.get(k) != v for k, v in {**input_hashes(), **environment()}.items())
            or document["engine"] != "ngspice 47" or set(document["results"]) != CASES):
        raise ValueError("recorded inputs or case list differ")
    for uid, recorded in document["results"].items():
        measured = score(uid, gzip.decompress((directory / f"{uid}.log.gz").read_bytes()))
        if measured != recorded:
            raise ValueError(f"{uid}: archived log, deck or measurements differ")
    print(f"Verified {len(CASES)} routed simulations against the GDS, model, decks and logs.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    maker = commands.add_parser("render")
    maker.add_argument("directory", type=Path)
    collector = commands.add_parser("collect")
    collector.add_argument("run", type=Path)
    collector.add_argument("--output", type=Path, required=True)
    replay = commands.add_parser("check")
    replay.add_argument("directory", type=Path, nargs="?", default=RESULTS)
    args = parser.parse_args()
    if args.command == "render":
        render(args.directory)
    elif args.command == "check":
        check(args.directory)
    else:
        collect(args.run, args.output)
