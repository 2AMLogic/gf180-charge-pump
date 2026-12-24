"""Forward body-junction current and charge of the landed HV pump macro (issue #368).

The nine-corner screen counts forward body-junction exceedances by voltage and cannot say how much current
flows. This bench runs the screen's own 24 us load decks again on the same routed circuit, with the junction
current of every 6 V and 10 V MOSFET saved, and measures, per device class and junction, the forward current
and the charge it carries: its peak, its average over each microsecond of the transient and its running total.

ngspice's `ibd` and `ibs` instance currents are the junction's conduction current alone, positive forward and
negative reverse: the capacitive current of the junction stays in the terminal currents and in no figure here
(`test_hv_junction_charge.py` checks that on a single device).

The cases are the nine corners of spec/0004 D3 at the 250 uA the screen holds and at 10 uA. A 250 uA deck is
the screen's deck with its `save` line extended and the junction measurements added before its last line, so
every voltage figure it prints is the screen's own; a 10 uA deck is the same with the load source replaced and
the load named in its title.

`render` writes the fleet request; `collect` binds a fleet run, or one single-unit run per case from the
submitting host, to the GDS, the circuit, the decks and the logs, carries an earlier record's cases over
unchanged when one is named, and refuses a run whose voltage screen names a forward exceedance on a junction
this bench does not measure; `check` replays the record against them.
`figures`, `session` and `report` read a case's classes: their peaks, charges and settled rates, the charge over
the programming session of issue #366, and the record's tables.
"""

import argparse
import gzip
import importlib.util
import json
import math
import re
import sys
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
_SPEC = importlib.util.spec_from_file_location("shunt_repair_macro_bench", HERE.parents[1] / "experiments" / "shunt-repair" / "bench.py")
repair = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = repair
_SPEC.loader.exec_module(repair)

routed, compare = repair.routed, repair.compare
SCREEN = repair.RESULTS

RESULTS = HERE / "results"
#: The MOSFET families whose junctions are measured: the 6 V and 10 V classes, the ones the screen finds forward.
FAMILIES = ("nfet_06v0", "nfet_10v0_asym", "pfet_06v0", "pfet_10v0_asym")
#: The ngspice instance current of each junction: the drain-body and the source-body diode.
CURRENT = {"db": "ibd", "sb": "ibs"}
#: The nine corners at the screen's 250 uA and at 10 uA.
LOADS = {"i250u": None, "i10u": "10u"}
CASES = {f"{tag}-{corner}" for tag in LOADS for corner in repair.SCREENED}
#: The screen record the 250 uA cases must reproduce, by case.
SCREENED = {f"i250u-{corner}": f"load-{corner}" for corner in repair.SCREENED}
#: The transient's 24 one-microsecond windows: average, peak and running charge are read in each.
WINDOWS = tuple((k, k + 1) for k in range(24))
#: Per junction: the peak forward current before the load, during the hold and anywhere, the settled average
#: and the largest reverse current (a `MIN`, so negative).
JUNCTION_MEASURES = (("max0", "MAX", (0, 10)), ("max10", "MAX", (10, 20)), ("max", "MAX", (0, 24)),
                     ("avg18", "AVG", (18, 20)), ("rmin", "MIN", (0, 24)))
#: Three jobs of six decks: each deck gets its own worker and the set takes one round of the longest deck.
FLEET = {"timeout_s": 3600, "job_timeout_s": 3600, "max_concurrent_jobs": 3, "max_units_per_job": 6,
         "max_workers": 6, "interrupted_grace_s": 180}
MODEL_SHA = compare.ALL_MODEL_SHA
#: The junction classes the nine-corner screen fails at 250 uA (its 1017 exceedances), the classes the tables carry.
FAILING = ("pfet_10v0_asym_db", "pfet_10v0_asym_sb", "pfet_06v0_db", "nfet_06v0_db", "pfet_06v0_sb")
#: The programming session of issue #366 the charge is totalled over: one cell at a time, 11,264 cells, a pulse of
#: 1 us, 1 ms or 1 s each (11.3 ms to 3.13 h of pumping), in a session of eight hours or a week, the pump enabled
#: throughout or once per pulse. The deck gives an enable 10 us at zero load before its load edge.
SESSION = {"cells": 11264, "pulse_s": (1e-6, 1e-3, 1.0), "duration_s": (8 * 3600, 7 * 86400), "enable_delay_s": 10e-6,
           "schemes": ("once per session", "once per pulse")}
#: Each phase's windows: the enable's zero load, the loaded hold and the enabled idle after the release.
PHASES = {"idle": (0, 9), "hold": (10, 19), "after": (21, 23)}
#: A phase's average has settled when its last two windows agree within five per cent, or within a picoampere.
SETTLED_REL, SETTLED_A = 0.05, 1e-12


def junctions():
    """Every `(instance, model, kind)` measured: both junctions of every MOSFET of `FAMILIES`, by instance number."""
    found = [(name, model, kind) for name, (model, _) in repair.pairs().devices.items() if model in FAMILIES
             for kind in ("db", "sb")]
    return sorted(found, key=lambda row: (int(re.search(r"xm(\d+)$", row[0]).group(1)), row[2]))


def classes():
    """The junction classes `{model_kind: [(instance, expression)]}`, in the order the decks measure them."""
    groups = {}
    for instance, model, kind in junctions():
        groups.setdefault(f"{model}_{kind}", []).append((instance, f"@m.{instance}.m0[{CURRENT[kind]}]"))
    return groups


def case(uid):
    """The load tag and the corner of case `uid`: `i250u` or `i10u`, then the corner's name."""
    return uid.split("-", 1)


def junction_lines():
    """The control-block lines that measure the junction currents once the transient has run."""
    lines = []
    for instance, model, kind in junctions():
        short = instance.removeprefix("xdut.")
        for suffix, operation, (low, high) in JUNCTION_MEASURES:
            lines.append(f"meas tran jc_{short}_{kind}_{suffix} {operation} @m.{instance}.m0[{CURRENT[kind]}]"
                         f" from={low}u to={high}u")
    groups = classes()
    for name, members in groups.items():
        forward = " + ".join(f"max({expression}, 0)" for _, expression in members)
        reverse = " + ".join(f"max(-({expression}), 0)" for _, expression in members)
        lines += [f"let jc_f_{name} = {forward}", f"let jc_r_{name} = {reverse}",
                  f"let jc_q_{name} = integ(jc_f_{name})",
                  f"meas tran jc_{name}_rmax MAX jc_r_{name} from=0 to=24u"]
        lines += class_windows(name)
    lines += ["let jc_f_all = " + " + ".join(f"jc_f_{name}" for name in groups),
              "let jc_q_all = integ(jc_f_all)", *class_windows("all")]
    return lines


def class_windows(name):
    """The average, the peak and the running charge of class `name`'s forward current in every window."""
    return [line for low, high in WINDOWS
            for line in (f"meas tran jc_{name}_avg{low} AVG jc_f_{name} from={low}u to={high}u",
                         f"meas tran jc_{name}_max{low} MAX jc_f_{name} from={low}u to={high}u",
                         f"meas tran jc_{name}_q{high} FIND jc_q_{name} at={high}u")]


def deck(uid):
    """The nine-corner load deck of case `uid` with every monitored junction current saved and measured."""
    tag, corner = case(uid)
    text = repair.deck(f"load-{corner}")
    lines = text.split("\n")
    save = next(line for line in lines if line.startswith("save "))
    currents = " ".join(f"@m.{instance}.m0[{CURRENT[kind]}]" for instance, _, kind in junctions())
    end = "let end_time=vecmax(time)"
    if text.count(save) != 1 or text.count(end) != 1:
        raise ValueError("the routed load deck does not carry one save line and one end line")
    text = text.replace(save, f"{save} {currents}").replace(end, "\n".join([*junction_lines(), end]))
    load = LOADS[tag]
    if load is None:
        return text
    if text.count(repair.SIZING_SOURCE) != 1:
        raise ValueError("the routed load deck does not carry the 250 uA source once")
    title, body = text.replace(repair.SIZING_SOURCE, repair.SIZING_SOURCE.replace("250u", load)).split("\n", 1)
    return f"{title} | junction charge load {load}A\n{body}"


def input_hashes():
    """The stream and routed circuit the runs were simulated against, bound to the record of that stream."""
    return repair.input_hashes()


def environment():
    """The engine, conductor and model settings every case ran under; where each came from is `backends`."""
    return {"wire_resistance": "ideal", "wire_capacitance_corner": "nominal", "engine": "ngspice 47",
            "pdk_model_hashes_on_submit_host": MODEL_SHA,
            "corners": {corner: list(values) for corner, values in repair.SCREENED.items()}, "loads_a": LOADS}


def render(destination, uids=None):
    """Write `destination/request.json`: the cases `uids` (every case by default) on the macro's routed circuit."""
    destination = Path(destination)
    (destination / "decks").mkdir(parents=True, exist_ok=True)
    (destination / "decks/charge_pump_hv.spice").write_bytes(repair.circuit_text())
    uids = sorted(CASES if uids is None else set(uids))
    unknown = set(uids) - CASES
    if unknown:
        raise ValueError(f"unknown case {sorted(unknown)}")
    entries = [{"id": uid, "text": deck(uid), "inputs": [], "outputs": [], "timeout_s": FLEET["timeout_s"]}
               for uid in uids]
    compare.render_deck_request(destination, entries, model_sha=MODEL_SHA, **FLEET)


def score(uid, raw):
    """One log's screen readings, with the hashes of its deck and circuit and every junction measurement."""
    _, corner = case(uid)
    return {**routed.read_case(corner, "load", raw.decode(), pairs=repair.pairs()),
            "deck_sha256": sha256(deck(uid).encode()).hexdigest(), "log_sha256": sha256(raw).hexdigest(),
            "forward": forward_exceedances(raw.decode()), "junctions": read_junctions(raw.decode())}


def forward_exceedances(log):
    """The forward exceedances of one log's voltage screen, each with its instance, model and junction."""
    values = compare.read_measurements(log, repair.pairs().keys)
    return [{**e, "junction": e["metric"].removesuffix("_forward")}
            for e in compare.stress(repair.pairs(), values)["exceedances"] if e["metric"] in compare.FORWARD_METRICS]


def read_junctions(log):
    """Every `jc_` measurement of one log, `{key: value}`, refusing a missing, duplicated or non-finite one."""
    keys = set(re.findall(r"(?m)^meas tran (jc_\S+)", "\n".join(junction_lines())))
    return compare.read_measurements(log, keys)


def unmonitored(row):
    """The forward exceedances of one reading whose junction this bench does not measure."""
    measured = {(instance, model, kind) for instance, model, kind in junctions()}
    return [e for e in row["forward"] if (e["instance"], e["model"], e["junction"]) not in measured]


def read_run(run, cases, backend="batch"):
    """Yield the unit id and raw log for each passed unit of the `backend` run `run`, bound to its deck and circuit."""
    model = repair.circuit_text()
    sha = sha256(model).hexdigest()
    for unit in routed.read_report(run, cases, backend):
        yield unit["id"], routed.read_unit(run, unit, deck(unit["id"]).encode(), model, sha)


def archived(directory):
    """The archived logs and backends of the record in `directory`, once `check` has verified that record."""
    document = json.loads((directory / "measurements.json").read_text())
    check(directory, document)
    return ({uid: gzip.decompress((directory / f"{uid}.log.gz").read_bytes()) for uid in document["results"]},
            dict(document["backends"]))


def collect(runs, output, runs_by_case=(), earlier=None):
    """Collect the `runs` into `output`, after every deck binding and measurement verifies.

    `runs` are fleet deck-list reports; `runs_by_case` are `(run, case)` pairs of single-unit runs of the
    submitting host; `earlier` is a record whose verified cases and archived logs are carried over unchanged,
    so the runs add to it. A later run retries what an earlier one could not place. A case two runs both
    passed is refused rather than chosen between, and so is a forward exceedance on a junction this bench does
    not measure.
    """
    logs, backends = archived(earlier) if earlier is not None else ({}, {})
    for run in runs:
        for uid, raw in read_run(run, CASES):
            if uid in logs:
                raise ValueError(f"{uid}: passed in more than one run")
            logs[uid] = raw
            backends[uid] = "batch"
    for run, uid in runs_by_case:
        for found, raw in read_run(run, {uid}, "local"):
            if found in logs:
                raise ValueError(f"{found}: passed in more than one run")
            logs[found] = raw
            backends[found] = "local"
    if not logs:
        raise ValueError("no case passed")
    document = {**input_hashes(), **environment(), "backends": dict(sorted(backends.items())),
                "results": {uid: score(uid, raw) for uid, raw in sorted(logs.items())}}
    routed.publish(output, logs, json.dumps(document, indent=2) + "\n",
                   verify=lambda staged: check(staged, document))


def check(directory=None, expected=None):
    """Replay the archived logs in `directory` against the GDS, the circuit, the decks and the logs."""
    directory = RESULTS if directory is None else directory
    if expected is None and not (directory / "measurements.json").is_file():
        raise ValueError(f"no recorded run in {directory}: `collect` publishes one")
    document = json.loads((directory / "measurements.json").read_text()) if expected is None else expected
    if any(document.get(k) != v for k, v in {**input_hashes(), **environment()}.items()) \
            or document["engine"] != "ngspice 47" or not document["results"] \
            or document["results"].keys() != document["backends"].keys() \
            or set(document["backends"].values()) - {"batch", "local"}:
        raise ValueError("recorded inputs or case list differ")
    screened = json.loads((SCREEN / "measurements.json").read_text())["results"]
    for uid, recorded in document["results"].items():
        if uid not in CASES:
            raise ValueError(f"unknown case {uid}")
        raw = gzip.decompress((directory / f"{uid}.log.gz").read_bytes())
        header = b"Circuit: " + deck(uid).partition("\n")[0].lower().encode()
        if re.findall(rb"^Circuit:[^\r\n]*", raw, re.MULTILINE) != [header]:
            raise ValueError(f"{uid}: expected log title {header.decode()!r}")
        measured = score(uid, raw)
        if measured != recorded:
            raise ValueError(f"{uid}: archived log, deck or measurements differ")
        if unmonitored(measured):
            raise ValueError(f"{uid}: forward exceedances on unmonitored junctions: {unmonitored(measured)}")
        if uid in SCREENED and screen_of(measured) != screen_of(screened[SCREENED[uid]]):
            raise ValueError(f"{uid}: the screen's readings differ from the nine-corner record")
    print(f"Verified {len(document['results'])} junction-charge simulations against the GDS, model, decks and logs.")


def screen_of(row):
    """The part of a reading the nine-corner screen records: its measurements, counts, failures and worst case."""
    return {key: row[key] for key in ("measurements", "forward_exceedances", "reverse_exceedances",
                                      "reverse_failures", "worst_forward")}


def figures(measured, name):
    """What one case's measurements `measured` say of class `name`: its peaks, its charges, its settled rates and
    whether each phase's average has settled."""
    rate = [measured[f"jc_{name}_avg{k}"] for k in range(len(WINDOWS))]
    peak = [measured[f"jc_{name}_max{k}"] for k in range(len(WINDOWS))]
    charge = [0.0] + [measured[f"jc_{name}_q{k}"] for k in range(1, len(WINDOWS) + 1)]
    # A window's charge is its average times its length: the running total prints to six digits and does not
    # resolve what a nanoampere adds in a microsecond. The start-up charge is read off the total.
    settled = {phase: abs(rate[high] - rate[high - 1]) <= max(SETTLED_REL * max(rate[high], rate[high - 1]), SETTLED_A)
               for phase, (low, high) in PHASES.items()}
    return {"peak_enable_a": max(peak[PHASES["idle"][0]:10]), "peak_hold_a": max(peak[10:20]),
            "peak_release_a": peak[20], "peak_after_a": max(peak[21:]),
            "q_enable_c": charge[10], "q_hold_c": math.fsum(rate[10:20]) * 1e-6, "q_release_c": rate[20] * 1e-6,
            "q_idle_us_c": rate[9] * 1e-6,
            "rate_idle_a": rate[9], "rate_hold_a": rate[19], "rate_after_a": rate[23], "settled": settled}


def worst(measured, name):
    """The member of class `name` whose junction carries the largest peak forward current before the load edge."""
    return max((measured[f"jc_{instance.removeprefix('xdut.')}_{kind}_max0"], instance)
               for instance, model, kind in junctions() if f"{model}_{kind}" == name)


def session(f, scheme, pulse_s, duration_s):
    """The charge one class carries over a session, from its figures `f`: every enable's start-up charge, every
    pulse's release charge, the pumping time at the loaded rate and, for a pump enabled throughout, the rest of
    the session at the idle rate."""
    cells = SESSION["cells"]
    pumping = cells * pulse_s
    enables = 1 if scheme == SESSION["schemes"][0] else cells
    idle = max(0.0, duration_s - pumping - enables * SESSION["enable_delay_s"]) if enables == 1 else 0.0
    parts = {"enables_c": enables * f["q_enable_c"], "releases_c": cells * f["q_release_c"],
             "pumping_c": f["rate_hold_a"] * pumping, "idle_c": f["rate_idle_a"] * idle}
    return {**parts, "total_c": sum(parts.values()), "duty": pumping / duration_s}


def report(document):
    """The record's tables as markdown lines: what each case's classes carried, and the session charge."""
    results = document["results"]
    lines = ["| Case | Run | Class | Peak at enable (mA) | Worst junction | Charge per enable (pC) | Peak in hold (nA) |"
             " Rate, zero load (nA) | Rate, at load (nA) | Release microsecond (fC) | Rate after release (nA) | Settled |",
             "| --- | --- | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |"]
    for uid, row in results.items():
        for name in (*FAILING, "all"):
            f = figures(row["junctions"], name)
            lines.append(f"| `{uid}` | {document['backends'][uid]} | `{name}` | {f['peak_enable_a'] * 1e3:.3g} |"
                         f" {'all' if name == 'all' else '`' + worst(row['junctions'], name)[1] + '`'} |"
                         f" {f['q_enable_c'] * 1e12:.3g} | {f['peak_hold_a'] * 1e9:.3g} | {f['rate_idle_a'] * 1e9:.3g} |"
                         f" {f['rate_hold_a'] * 1e9:.3g} | {f['q_release_c'] * 1e15:.3g} | {f['rate_after_a'] * 1e9:.3g} |"
                         f" {'yes' if all(f['settled'].values()) else 'no'} |")
    lines += ["", "Charge through every measured junction over a session, in µC:", "",
              "| Pulse per cell | Pumping time | Enables | Session | Duty | "
              + " | ".join(f"`{uid}` ({document['backends'][uid]})" for uid in results) + " |",
              "| --- | --- | --- | --- | ---: | " + " | ".join("---:" for _ in results) + " |"]
    for pulse_s in SESSION["pulse_s"]:
        pumping = SESSION["cells"] * pulse_s
        for scheme in SESSION["schemes"]:
            for duration_s in SESSION["duration_s"]:
                totals = [session(figures(row["junctions"], "all"), scheme, pulse_s, duration_s)["total_c"] * 1e6
                          for row in results.values()]
                lines.append(f"| {duration(pulse_s)} | {duration(pumping)} | {scheme} | {duration(duration_s)} |"
                             f" {pumping / duration_s:.1e} | " + " | ".join(f"{total:.3g}" for total in totals) + " |")
    return lines


def duration(seconds):
    """A time span with at most three significant digits, in the largest unit that keeps it at one or more."""
    size, unit = next((size, name) for name, size in (("h", 3600), ("min", 60), ("s", 1), ("ms", 1e-3), ("µs", 1e-6))
                      if seconds >= size)
    return f"{seconds / size:,.3g} {unit}"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    maker = commands.add_parser("render")
    maker.add_argument("directory", type=Path)
    maker.add_argument("--case", action="append", default=[])
    reader = commands.add_parser("collect")
    reader.add_argument("runs", type=Path, nargs="*")
    reader.add_argument("--local", action="append", default=[], metavar="CASE=RUN")
    reader.add_argument("--earlier", type=Path, metavar="DIR",
                        help="a record whose verified cases are carried over unchanged, so the runs add to it")
    reader.add_argument("--output", type=Path, required=True)
    replay = commands.add_parser("check")
    replay.add_argument("directory", type=Path, nargs="?", default=RESULTS)
    tables = commands.add_parser("report", help="the record's tables")
    args = parser.parse_args(argv)
    if args.command == "render":
        render(args.directory, args.case or None)
    elif args.command == "collect":
        local = [(Path(run), case) for case, run in (item.split("=", 1) for item in args.local)]
        collect(args.runs, args.output, local, args.earlier)
    elif args.command == "check":
        check(args.directory)
    else:
        document = json.loads((RESULTS / "measurements.json").read_text())
        check(RESULTS, document)
        print("\n".join(report(document)))


if __name__ == "__main__":
    main()
