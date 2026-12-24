"""Nine-corner output and stress screen, and the charged-shutdown cases, of the stage-1 shunt repair macro (issue #271).

The macro is the `repair` circuit of layout/hv/probes/shunt-repair, generated and laid out (README.md).
This bench runs the landed routed bench's own decks on the macro's own extraction: the 24 us load deck
at the five sentinels and the four added 3.63 V corners of spec/0004 D3, and the charged-shutdown deck
at the five sentinels. The circuit carries the macro's 549 foundry device cards and its routed
capacitance matrix with ideal conductors. It covers six terminal pairs per MOSFET, every MIM plate, both
PNP polarities and every raised well.

HV5 reports the load line beside it: the same load deck with 0.1, 0.5 and 1.0 mA in place of the 250 uA
the nine-corner screen holds, at the five sentinels HV5 names. The added corners join it once spec/0004 D3
is ratified. Their twelve cases are a set of their own, `added-loads`, and have run nowhere: it renders on
request and publishes a record only when every case binds.

The fast-hot corner alone, `load-ff_125c`, is also a set of its own, `fast-hot`: a corner the macro before
the repair misses, and the one the operator's ruling asks for. A single unit may run on the submitting host, so this set takes a
`klt sim --backend local` run and records that it did. Its deck and circuit are the nine-corner screen's.

The records here were measured on the stream before issue #374 moved `vout` to the west edge, which stays in
`layout/hv/probes/north-vout`; the landed stream differs from it in the metal of two ports alone.

`render` writes the fleet request; `collect` binds one or more fleet runs to the GDS, the circuit, the decks
and the logs; `check` replays the record against them. `--set loads` selects the HV5 cases and `loads/`,
`--set added-loads` their twelve at the four added corners and `added-loads/`, and `--set fast-hot` the single
corner and `fast-hot/`; the default is the nine-corner screen and `corners/`.
"""

import argparse
import gzip
import importlib.util
import json
import re
import sys
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
HV = HERE.parents[1]

_SPEC = importlib.util.spec_from_file_location("screen_corners_bench", HERE.parents[1] / "probes" / "screen-corners" / "bench.py")
screen = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = screen
_SPEC.loader.exec_module(screen)

routed, compare = screen.routed, screen.compare

#: The stream the macro's routed capacitance was extracted from, that circuit and the netlist the stream was
#: generated from. The stream is the one before issue #374 moved `vout` to the west edge, frozen in probes/north-vout:
#: the archived runs were simulated against it and were not repeated on the landed one.
STREAM = HV / "probes/north-vout/charge_pump_hv.gds"
CIRCUIT = HV / "capacitance.spice.gz"
NETLIST = HV / "probes/shunt-repair/repair.spice"
RESULTS = HERE / "corners"
#: Foundry MOS, MIM and PNP cards the circuit must carry: the former macro's 267, 40 diode fingers, 48 inverter copies
#: and 8 PMOS switch fingers added, 2 MIM units dropped.
INVENTORY = (363, 149, 10)
#: The nine corners spec/0004 D3 screens, and the five sentinels its HV4 and HV8 keep.
SCREENED = screen.SCREENED
SENTINELS = tuple(compare.SENTINELS)
ADDED = tuple(routed.ADDED)
CASES = ({f"load-{corner}" for corner in SCREENED}
         | {f"shutdown-{corner}" for corner in SENTINELS})
#: HV5's load points beside the 250 uA the screen holds, by the tag of their unit ids.
HV5_LOADS = {"i0p1": "100u", "i0p5": "500u", "i1": "1000u"}
LOAD_CASES = {f"{tag}-{corner}" for tag in HV5_LOADS for corner in SENTINELS}
ADDED_LOAD_CASES = {f"{tag}-{corner}" for tag in HV5_LOADS for corner in ADDED}
#: The routed bench's load source: 250 uA from 10 to 20 us with 1 ns edges.
SIZING_SOURCE = "iload out 0 pwl(0 0 10u 0 10.001u 250u 20u 250u 20.001u 0)"
#: Each record's cases and directory.
SETS = {"corners": (CASES, RESULTS), "loads": (LOAD_CASES, HERE / "loads"),
        "added-loads": (ADDED_LOAD_CASES, HERE / "added-loads"),
        "fast-hot": ({"load-ff_125c"}, HERE / "fast-hot")}
#: The sets whose runs came from the submitting host; every other set takes batch fleet reports only.
LOCAL_SETS = {"fast-hot"}
#: One job of eight decks at a time: a set needs one 16 vCPU instance, not one per deck. `max_workers` is explicit
#: because a job without it ran about two decks at a time and hit the job limit. Two rounds of the longest deck
#: seen on the fleet (1386 s) fit that limit.
FLEET = {"timeout_s": 3600, "job_timeout_s": 3600, "max_concurrent_jobs": 1, "max_units_per_job": 15,
         "max_workers": 8, "interrupted_grace_s": 180}
MODEL_SHA = compare.ALL_MODEL_SHA


def circuit_text():
    return gzip.decompress(CIRCUIT.read_bytes())


def pairs():
    """The routed bench's screened terminal pairs of the macro's routed-capacitance circuit."""
    return routed.circuit_pairs(circuit_text().decode(), INVENTORY)


def point(corner):
    return screen.point(corner)


def case(uid):
    """The routed bench's mode, the corner and the load of case `uid`; the load is None for the sizing load."""
    tag, corner = uid.split("-", 1)
    if tag in HV5_LOADS:
        return "load", corner, HV5_LOADS[tag]
    return tag, corner, None


def deck(uid):
    """The routed bench's own load or charged-shutdown deck of case `uid` on the macro's routed circuit.

    An HV5 case replaces the load source's current and names its load in the title ngspice echoes, so its log
    cannot be read as another load's.
    """
    mode, corner, load = case(uid)
    text = routed.deck(corner, mode, point=point(corner), pairs=pairs())
    if load is None:
        return text
    if text.count(SIZING_SOURCE) != 1:
        raise ValueError("the routed load deck does not carry the 250 uA source once")
    title, body = text.replace(SIZING_SOURCE, SIZING_SOURCE.replace("250u", load)).split("\n", 1)
    return f"{title} | hv5 load {load}A\n{body}"


def input_hashes():
    """The stream and routed circuit the archived runs were simulated against, bound to the record of that stream."""
    record = json.loads(STREAM.with_name("record.json").read_text())
    gds_sha = sha256(STREAM.read_bytes()).hexdigest()
    if record["gds_sha256"] != gds_sha or record["netlist_sha256"] != sha256(NETLIST.read_bytes()).hexdigest():
        raise ValueError("stream or source netlist differs from the record")
    return {"gds_sha256": gds_sha, "device_and_capacitance_netlist_sha256": sha256(circuit_text()).hexdigest()}


def environment(name="corners"):
    """The engine, conductor and model settings of set `name`; a set run on the submitting host says so."""
    host = {"backend": "local"} if name in LOCAL_SETS else {}
    return {**host, "wire_resistance": "ideal", "wire_capacitance_corner": "nominal", "engine": "ngspice 47",
            "pdk_model_hashes_on_submit_host": MODEL_SHA,
            "corners": {corner: list(values) for corner, values in SCREENED.items()}}


def render(destination, name="corners"):
    """Write `destination/request.json`: the cases of set `name` on the macro's routed circuit."""
    destination = Path(destination)
    (destination / "decks").mkdir(parents=True, exist_ok=True)
    (destination / "decks/charge_pump_hv.spice").write_bytes(circuit_text())
    entries = [{"id": uid, "text": deck(uid), "inputs": [], "outputs": [], "timeout_s": FLEET["timeout_s"]}
               for uid in sorted(SETS[name][0])]
    compare.render_deck_request(destination, entries, model_sha=MODEL_SHA, **FLEET)


def score(uid, raw):
    """The routed bench's reading of one log, with the hashes of its deck and circuit."""
    mode, corner, _ = case(uid)
    return {**routed.read_case(corner, mode, raw.decode(), pairs=pairs()),
            "deck_sha256": sha256(deck(uid).encode()).hexdigest(), "log_sha256": sha256(raw).hexdigest()}


def read_run(run, cases=CASES, backend="batch"):
    """Yield the unit id and raw log for each passed unit of the `backend` run `run`, bound to its deck and circuit."""
    model = circuit_text()
    sha = sha256(model).hexdigest()
    for unit in routed.read_report(run, cases, backend):
        yield unit["id"], routed.read_unit(run, unit, deck(unit["id"]).encode(), model, sha)


def collect(runs, output, name="corners"):
    """Collect the `runs` of set `name` into `output`, after every deck binding and measurement verifies.

    A later run retries what an earlier one could not place. A case two runs both passed is refused rather than
    chosen between.
    """
    cases, _ = SETS[name]
    logs = {}
    for run in runs:
        for uid, raw in read_run(run, cases, "local" if name in LOCAL_SETS else "batch"):
            if uid in logs:
                raise ValueError(f"{uid}: passed in more than one run")
            logs[uid] = raw
    if logs.keys() != cases:
        raise ValueError(f"incomplete cases: {sorted(cases - logs.keys())}")
    document = {**input_hashes(), **environment(name),
                "results": {uid: score(uid, raw) for uid, raw in sorted(logs.items())}}
    routed.publish(output, logs, json.dumps(document, indent=2) + "\n",
                   verify=lambda staged: check(staged, document, name))


def check(directory=None, expected=None, name="corners"):
    """Replay the archived logs of set `name` in `directory` against the GDS, the circuit, the decks and the logs."""
    cases, home = SETS[name]
    directory = home if directory is None else directory
    if expected is None and not (directory / "measurements.json").is_file():
        raise ValueError(f"no recorded run in {directory}: `collect` publishes one only when all {len(cases)} cases bind")
    document = json.loads((directory / "measurements.json").read_text()) if expected is None else expected
    if (any(document.get(k) != v for k, v in {**input_hashes(), **environment(name)}.items())
            or document["engine"] != "ngspice 47" or set(document["results"]) != cases):
        raise ValueError("recorded inputs or case list differ")
    for uid, recorded in document["results"].items():
        raw = gzip.decompress((directory / f"{uid}.log.gz").read_bytes())
        # ngspice echoes the deck's title in lower case; it names the corner and, for an HV5 case, the load.
        header = b"Circuit: " + deck(uid).partition("\n")[0].lower().encode()
        if re.findall(rb"^Circuit:[^\r\n]*", raw, re.MULTILINE) != [header]:
            raise ValueError(f"{uid}: expected log title {header.decode()!r}")
        if score(uid, raw) != recorded:
            raise ValueError(f"{uid}: archived log, deck or measurements differ")
    print(f"Verified {len(cases)} routed simulations against the GDS, model, decks and logs.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    maker = commands.add_parser("render")
    maker.add_argument("directory", type=Path)
    collector = commands.add_parser("collect")
    collector.add_argument("runs", type=Path, nargs="+")
    collector.add_argument("--output", type=Path, required=True)
    replay = commands.add_parser("check")
    replay.add_argument("directory", type=Path, nargs="?")
    for command in (maker, collector, replay):
        command.add_argument("--set", dest="name", choices=sorted(SETS), default="corners")
    args = parser.parse_args()
    if args.command == "render":
        render(args.directory, args.name)
    elif args.command == "check":
        check(args.directory, name=args.name)
    else:
        collect(args.runs, args.output, args.name)
