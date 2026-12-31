"""Render or collect routed-capacitance load and charged-shutdown simulations.

`render`, `collect` and `check` are the five sentinels' ten cases, under `results/`.
`render-added`, `collect-added` and `check-added` are the load case at the four 3.63 V
corners outside the sentinel set, on the same landed circuit and deck, under `added/`.
"""

import argparse
from hashlib import sha256
import math
import gzip
import json
from pathlib import Path
import re
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[3] / "sim/hv-variant"))
import compare


DUT = "xdut vdd 0 en out pgood charge_pump_hv"
NETLIST = HERE.parent / "interconnect/capacitance.spice.gz"
#: The macro this circuit was extracted from, frozen when the stage-1 shunt repair replaced it (issue #271).
FORMER = HERE.parent / "former-macro"
RESULTS = HERE / "results"
CASES = {f"{mode}-{corner}" for mode in ("load", "shutdown") for corner in compare.SENTINELS}
#: The four 3.63 V corners outside the sentinel set, `mos/mim/res/bjt` with the temperature and input
#: (spec/0004, D3). Every bench that screens them reads them here.
ADDED = {
    "ff_25c": ("ff", "ff", "ff", "ff", 25, 3.63),
    "ff_125c": ("ff", "ff", "ff", "ff", 125, 3.63),
    "fs_m40c": ("fs", "typical", "typical", "typical", -40, 3.63),
    "sf_m40c": ("sf", "ss", "ss", "ss", -40, 3.63),
}
ADDED_RESULTS = HERE / "added"
ADDED_CASES = {f"load-{corner}" for corner in ADDED}
#: Foundry MOS, MIM and PNP cards the circuit must carry.
INVENTORY = (267, 151, 10)
WIRE_MODEL = {"wire_resistance": "ideal", "wire_capacitance_corner": "nominal"}


def corner_point(corner):
    """The corner `corner` names: a sentinel, or one of the four outside the sentinel set."""
    return compare.Point(*(compare.SENTINELS.get(corner) or ADDED[corner]))


def added_environment():
    """The corners the added record names, as `../screen-corners` spells them."""
    return {"corners": {name: list(values) for name, values in ADDED.items()}}


def physical_pairs():
    return circuit_pairs(gzip.decompress(NETLIST.read_bytes()).decode(), INVENTORY)


def circuit_pairs(netlist, inventory):
    """Screen the terminal pairs of this specific circuit and check its device counts."""
    pairs = compare.well_pairs(compare.TerminalPairs.of(netlist, DUT, reverse_pnp=True))
    if (len(pairs.devices), len(pairs.caps), len(pairs.bipolar)) != inventory:
        raise ValueError("unexpected foundry MOS, MIM or PNP inventory")
    return pairs


def deck(corner, mode, point=None, pairs=None, *, shutdown_stress=False):
    """The load or charged-shutdown deck at `corner`, a sentinel or one of the four added ones, or at `point`
    when a bench screens another corner; `pairs` screens a circuit other than the landed one (the load case's)."""
    point = point or corner_point(corner)
    lines = [*compare.header(point, mode), '.include "charge_pump_hv.spice"',
             DUT, f"vinput vdd 0 {point.vin:g}"]
    if mode == "load":
        pairs = pairs or physical_pairs()
        lines.extend([
            f"ven en 0 pwl(0 0 100n 0 102n {point.vin:g})",
            "iload out 0 pwl(0 0 10u 0 10.001u 250u 20u 250u 20.001u 0)",
            ".control", "set num_threads=1", "set numdgt=10",
            "save " + " ".join(sorted({f"v({n})" for p in pairs.pairs for n in p if n != "0"})),
            "tran 0.2n 24u 0 0.2n",
            "meas tran hold_min MIN v(out) from=10u to=20u",
            "meas tran hold_max MAX v(out) from=10u to=20u",
            "meas tran settled_min MIN v(out) from=18u to=20u",
            "meas tran settled_max MAX v(out) from=18u to=20u",
            "meas tran release_peak MAX v(out) from=20u to=21u",
            "meas tran all_max MAX v(out) from=0 to=24u",
            *pairs.lines,
        ])
    elif mode == "shutdown":
        saved = "save v(out) v(en) i(vinput)"
        if shutdown_stress:
            if pairs is None:
                raise ValueError("shutdown stress requires the circuit's terminal pairs")
            saved += " " + " ".join(f"v({node})" for node in pairs.nodes if node not in {"en", "out"})
        lines.extend([
            f"ven en 0 pwl(0 0 100n 0 102n {point.vin:g} 1u {point.vin:g} 1.002u 0)",
            ".control", "set num_threads=1", "set numdgt=10",
            saved,
            "tran 0.5n 151.002u 0 1n",
            "meas tran charged_v FIND v(out) at=1u",
            "meas tran off_0p5us FIND v(out) at=1.502u",
            "meas tran off_1us FIND v(out) at=2.002u",
            "meas tran off_10us FIND v(out) at=11.002u",
            "meas tran off_50us FIND v(out) at=51.002u",
            "meas tran off_100us FIND v(out) at=101.002u",
            "meas tran last_crossing_s WHEN v(out)=0.1 FALL=LAST TD=1.002u",
            "meas tran end_hold_max MAX v(out) from=101.002u to=151.002u",
            "meas tran end_supply_current AVG i(vinput) from=101.002u to=151.002u",
        ])
        if shutdown_stress:
            lines.extend(["meas tran all_max MAX v(out) from=0 to=151.002u", *pairs.lines])
    else:
        raise ValueError(mode)
    return "\n".join([*lines, "let end_time=vecmax(time)", "print end_time", "quit", ".endc", ".end", ""])


def write_request(destination, decks):
    """Write the landed circuit and the `decks` as a four- or ten-case fleet request into `destination`."""
    folder = destination / "decks"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "charge_pump_hv.spice").write_bytes(gzip.decompress(NETLIST.read_bytes()))
    entries = [{"id": uid, "text": text, "inputs": [], "outputs": [], "timeout_s": 3600} for uid, text in decks]
    compare.render_deck_request(destination, entries, model_sha=compare.ALL_MODEL_SHA,
                                timeout_s=3600, job_timeout_s=3600, max_concurrent_jobs=3,
                                max_units_per_job=1, interrupted_grace_s=180)


def render(destination, units=()):
    decks = []
    for mode in ("load", "shutdown"):
        for corner in compare.SENTINELS:
            name = f"{mode}-{corner}"
            if not units or name in units:
                decks.append((name, deck(corner, mode)))
    if units and {uid for uid, _ in decks} != set(units):
        raise ValueError("unknown case name")
    write_request(destination, decks)


def render_added(destination):
    """Write the fleet request of the load case at the four corners outside the sentinel set."""
    write_request(destination, [(f"load-{corner}", deck(corner, "load")) for corner in ADDED])


def read_case(corner, mode, log, pairs=None):
    """Read one log of `mode` at `corner`, on the landed circuit's pairs unless `pairs` screens another circuit."""
    if mode == "load":
        pairs = pairs or physical_pairs()
        required = {"hold_min", "hold_max", "settled_min", "settled_max", "release_peak", "all_max"}
        values = compare.read_measurements(log, {"end_time", *required, *pairs.keys})
        stresses = compare.stress(pairs, values)
        forward = [e for e in stresses["exceedances"] if e["metric"] in compare.FORWARD_METRICS]
        reverse = [e for e in stresses["exceedances"] if e["metric"] not in compare.FORWARD_METRICS]
        result = {
            "measurements": {key: values[key] for key in sorted(required)},
            "forward_exceedances": len(forward),
            "reverse_exceedances": len(reverse), "reverse_failures": reverse,
            "worst_forward": max(forward, key=lambda e: e["value_v"], default=None),
        }
        end = 24e-6
    else:
        required = {"end_time", "charged_v", "off_0p5us", "off_1us", "off_10us", "off_50us",
                    "off_100us", "end_hold_max", "end_supply_current"}
        values = compare.read_measurements(log, required, {"last_crossing_s"})
        crossing = values.get("last_crossing_s")
        if values["charged_v"] > 0.1 and values["end_hold_max"] <= 0.1 and crossing is None:
            raise ValueError(f"{corner}: missing discharge crossing")
        discharge_us = None if crossing is None else (crossing - 1.002e-6) * 1e6
        result = {
            "measurements": dict(values), "discharge_to_0p1_us": discharge_us,
            "shutdown_pass": (values["charged_v"] >= 8 and discharge_us is not None
                              and 0 <= discharge_us <= 100 and values["end_hold_max"] <= 0.1),
        }
        end = 151.002e-6
    if not math.isclose(values["end_time"], end, rel_tol=0, abs_tol=1e-14):
        raise ValueError(f"{corner} {mode}: incomplete transient")
    return result


def input_hashes():
    extraction = json.loads(NETLIST.with_name("measurements.json").read_text())
    stream = FORMER / "charge_pump_hv.gds"
    gds_sha = sha256(stream.read_bytes()).hexdigest()
    model_sha = sha256(gzip.decompress(NETLIST.read_bytes())).hexdigest()
    if (extraction["gds_sha256"] != gds_sha
            or extraction["results"]["capacitance"]["dut_sha256"] != model_sha):
        raise ValueError("GDS or routed capacitance circuit differs from the extraction record")
    return {"gds_sha256": gds_sha, "device_and_capacitance_netlist_sha256": model_sha}


def verified_case(corner, mode, spec, raw, pairs=None):
    """Bind the measurements to the rendered deck using ngspice's lower-case title."""
    header = b"Circuit: " + spec.partition(b"\n")[0].lower()
    if re.findall(rb"^Circuit:[^\r\n]*", raw, re.MULTILINE) != [header]:
        raise ValueError(f"{mode}-{corner}: expected log title {header.decode()!r}")
    return {
        **read_case(corner, mode, raw.decode(), pairs=pairs),
        "deck_sha256": sha256(spec).hexdigest(),
        "log_sha256": sha256(raw).hexdigest(),
    }


def check(directory, expected_inputs=None, cases=CASES):
    expected = input_hashes() if expected_inputs is None else expected_inputs
    document = json.loads((directory / "measurements.json").read_text())
    if (any(document.get(k) != v for k, v in expected.items())
            or document["engine"] != "ngspice 47"
            or document["pdk_model_hashes_on_submit_host"] != compare.ALL_MODEL_SHA
            or set(document["results"]) != cases):
        raise ValueError("recorded inputs or case list differ")
    misstated = [field for field, value in WIRE_MODEL.items() if document.get(field) != value]
    if misstated:
        raise ValueError(f"recorded wire model differs: {' '.join(misstated)}")
    for uid, recorded in document["results"].items():
        mode, corner = uid.split("-", 1)
        raw = gzip.decompress((directory / f"{uid}.log.gz").read_bytes())
        measured = verified_case(corner, mode, deck(corner, mode).encode(), raw)
        if measured != recorded:
            raise ValueError(f"{uid}: archived log, deck or measurements differ")
    print(f"Verified {len(cases)} routed simulations against the GDS, model, decks and logs.")


def check_added(directory=ADDED_RESULTS):
    """Replay the four added corners' archived load logs against the GDS, the circuit, the decks and the logs."""
    check(directory, {**input_hashes(), **added_environment()}, ADDED_CASES)


def publish(output, logs, document, verify):
    """Expose the compressed `logs` as `<uid>.log.gz` and `document` as `output` by one rename, after `verify` accepts
    the staged directory."""
    publish_files(output, {f"{uid}.log.gz": raw for uid, raw in logs.items()}, document, verify)


def publish_files(output, files, document, verify):
    """Expose the compressed `files` under their own names and `document` as `output` by one rename, after `verify`
    accepts the staged directory: the one writer behind every collector's archive."""
    output = Path(output)
    if output.exists():
        raise ValueError(f"output already exists: {output}")
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        staged = Path(tmp) / "results"
        staged.mkdir()
        for name, blob in files.items():
            (staged / name).write_bytes(gzip.compress(blob, mtime=0))
        (staged / "measurements.json").write_text(document)
        verify(staged)
        staged.rename(output)


def read_unit(run, unit, spec, model, sha):
    """The stdout-then-stderr log of the passed fleet `unit` of `run`, bound to the deck `spec` and the circuit `model`.

    `sha` is `model`'s digest. The deck the fleet reports, the include the unit recorded, the two files in its folder
    and its engine must all be those, or the unit is refused by name before its log is read.
    """
    uid = unit["id"]
    record = json.loads((run / uid / "unit.json").read_text())
    if (unit["deck_sha256"] != sha256(spec).hexdigest()
            or record["key"]["includes"].get("charge_pump_hv.spice") != sha
            or (run / uid / unit["deck"]).read_bytes() != spec
            or (run / uid / "charge_pump_hv.spice").read_bytes() != model
            or str(unit["engine_version"]) != "47"):
        raise ValueError(f"{uid}: deck, device model or engine differs")
    return (run / unit["stdout"]).read_bytes() + (run / unit["stderr"]).read_bytes()


def read_report(run, cases, backend="batch"):
    """Yield the passed units of `run` whose IDs are in `cases`, in report order.

    Anything but a deck-list report that ran on `backend` is refused: the batch fleet, unless a record of a
    single unit asks for `local`, the submitting host. Each unit's ID is checked
    against `cases` before its status, so a unit of another circuit is refused by name even when it
    failed; a known unit that did not pass is skipped, for a later run of the same cases to report.
    """
    report = compare.load_deck_report(run)
    if report["backend"] != backend:
        raise ValueError(f"a {'batch fleet' if backend == 'batch' else backend} report is required")
    for unit in report["units"]:
        if unit["id"] not in cases:
            raise ValueError(f"unknown unit {unit['id']}")
        if unit["status"] == "pass":
            yield unit


def collect(runs, output, cases=CASES, environment=None):
    """Collect the batch `runs` of `cases` into `output`, once `check` accepts it as staged.

    Replay checks the extra fields in `environment` alongside the computed input hashes.
    """
    environment = environment or {}
    model = gzip.decompress(NETLIST.read_bytes())
    sha = sha256(model).hexdigest()
    found = {}
    logs = {}
    for run, modes in runs:
        for unit in read_report(run, cases):
            uid = unit["id"]
            mode, corner = uid.split("-", 1)
            if mode not in modes:
                continue
            spec = deck(corner, mode).encode()
            raw = read_unit(run, unit, spec, model, sha)
            found[uid] = verified_case(corner, mode, spec, raw)
            logs[uid] = raw
    if found.keys() != cases:
        raise ValueError(f"incomplete cases: {sorted(cases - found.keys())}")
    result = {
        **input_hashes(), **WIRE_MODEL, **environment,
        "engine": "ngspice 47", "pdk_model_hashes_on_submit_host": compare.ALL_MODEL_SHA,
        "results": dict(sorted(found.items())),
    }
    # Publish the complete directory only after all the deck bindings and measurements verify.
    publish(output, logs, json.dumps(result, indent=2) + "\n",
            verify=lambda staged: check(staged, {**environment, **input_hashes()}, cases))


def collect_added(runs, output):
    """Collect the added corners' batch `runs` into `output`."""
    collect([(run, ("load",)) for run in runs], output, ADDED_CASES, added_environment())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    maker = commands.add_parser("render")
    maker.add_argument("directory", type=Path)
    maker.add_argument("--unit", action="append", default=[])
    added = commands.add_parser("render-added", help="write the four added corners' load request")
    added.add_argument("directory", type=Path)
    reader = commands.add_parser("collect")
    reader.add_argument("runs", type=Path, nargs="*")
    reader.add_argument("--load-run", type=Path, action="append", default=[])
    reader.add_argument("--shutdown-run", type=Path, action="append", default=[])
    reader.add_argument("--output", type=Path, required=True)
    added_reader = commands.add_parser("collect-added", help="collect the added corners' load runs")
    added_reader.add_argument("runs", type=Path, nargs="*")
    added_reader.add_argument("--output", type=Path, required=True)
    replay = commands.add_parser("check")
    replay.add_argument("directory", type=Path, nargs="?", default=RESULTS)
    added_replay = commands.add_parser("check-added")
    added_replay.add_argument("directory", type=Path, nargs="?", default=ADDED_RESULTS)
    args = parser.parse_args()
    if args.command == "render":
        render(args.directory, args.unit)
    elif args.command == "render-added":
        render_added(args.directory)
    elif args.command == "check":
        check(args.directory)
    elif args.command == "check-added":
        check_added(args.directory)
    elif args.command == "collect":
        collect([(p, ("load", "shutdown")) for p in args.runs]
                + [(p, ("load",)) for p in args.load_run]
                + [(p, ("shutdown",)) for p in args.shutdown_run], args.output)
    else:
        collect_added(args.runs, args.output)
