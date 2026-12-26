"""The start-up delay of the opt-in EN-low cut, measured on ``compare.py``'s own decks (#152).

With the cut of ``design/generate_netlist_en_low_cut.py`` in place of the committed
netlist, the ``cross_coupled`` rows of ``sim/topology-compare/compare.py`` fail
``s4_entry_and_hold``: the load arrives before the output has risen on the short timeline,
and the idle window of the full timeline opens before the band entry. This bench measures
that regression rather than restating it. It runs the same decks ``compare.build_deck``
builds for the committed design, unchanged, at the five sentinels on both timelines, for the
committed netlist and for the option's. The option's decks alone carry the sequencing
timeline: when the inverted EN has discharged far enough to release the ring, when the gated
rail, the reference and the driver rail are up, and how far the pass gate, the dead driver
amplifier's output and the shunt gate move before the load. Every deck keeps compare.py's
limits and windows: the rows are scored by ``compare.derive`` and no limit moves here.

One deck may run locally as a probe; the set goes to the batch fleet, one request per circuit:

    python3 sim/active-regulation/entry_hold.py probe --circuit cut --sentinel nominal --timeline full
    python3 sim/active-regulation/entry_hold.py render DIR --circuit cut
    klt sim DIR/request.json --backend batch --wait-for-capacity 600 --max-units-per-job 4 \\
        -o DIR/run --report-out DIR/run/report.json
    python3 sim/active-regulation/entry_hold.py collect DIR/run OTHER/run

A ``batch_no_capacity`` refusal is retried without losing the units that ran: copy ``DIR/run``
aside, re-run the same ``klt sim`` line with ``--resume`` from the same ``-o`` (the reused units
are reported ``resumed``), and give ``collect`` every copy in which a unit ran on the fleet.

``collect`` writes the append-only ``records/entry-hold.json`` and ``records/entry-hold-logs/``.
"""

from __future__ import annotations

import argparse
import fcntl
import gzip
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM = HERE.parent
ROOT = SIM.parent
sys.path.insert(0, str(SIM))
sys.path.insert(0, str(SIM / "topology-compare"))
sys.path.insert(0, str(ROOT / "design"))
import compare  # noqa: E402
import generate_netlist_en_low_cut as option  # noqa: E402
from harness.ngspice_screen import (  # noqa: E402
    MODEL_SHA, SENTINEL_POINTS, collect_unit_provenance, digest, fleet_environment, fleet_provenance,
    load_deck_report, pdk_pin, probe_unit, read_measurements, render_deck_request, single_fleet_engine,
)

RECORDS = HERE / "records"
OUTPUT = RECORDS / "entry-hold.json"
LOGS = RECORDS / "entry-hold-logs"
TIMELINES = {"short": compare.SHORT_TIMELINE, "full": compare.FULL_TIMELINE}
CIRCUITS = {"committed": compare.DESIGN_NETLIST.read_text, "cut": option.netlist}
CORE = "xdut.xcore"
#: The cut's sequencing nodes, all inside the core.
VBG, EN_N, EN_D, VR, REF = (f"{CORE}.{n}" for n in ("vbg", "en_n", "en_d", "vr", "ref"))
PG, APG, SHG = f"{CORE}.xdrv.pg", f"{CORE}.xdrv.apg", f"{CORE}.xsh.gate"
#: Nets whose minimum and maximum are kept before the load and over the whole run.
EXCURSION_NETS = (("en_n", EN_N), ("en_d", EN_D), ("vbg", VBG), ("ref", REF),
                  ("vr", VR), ("pg", PG), ("apg", APG), ("shunt_gate", SHG))
#: When a node first reaches a fixed level after the EN edge (s): the ring release, the gated rail,
#: the driver rail and the reference rising, and the shunt turning on. Levels are absolute volts.
RISE_KEYS = (("en_d", EN_D, "half"), ("vbg_0v5", VBG, 0.5), ("vbg_1v5", VBG, 1.5), ("vbg_2v5", VBG, 2.5),
             ("vr_1v", VR, 1.0), ("ref_1v", REF, 1.0), ("shunt_gate_0v5", SHG, 0.5))
UNIT_TIMEOUT_S, JOB_TIMEOUT_S = 3000, 3400


def circuit(unit_id):
    """``(circuit, sentinel, timeline name)`` of a unit id."""
    prefix, circuit_name, sentinel, timeline = unit_id.split("-")
    if prefix != "entry" or circuit_name not in CIRCUITS or timeline not in TIMELINES:
        raise ValueError(f"unknown unit {unit_id}")
    return circuit_name, sentinel, timeline


def unit_id(circuit_name, sentinel, timeline):
    return f"entry-{circuit_name}-{sentinel}-{timeline}"


def extra_lines(point, timeline):
    """The sequencing measurements added to the option's deck, and their keys as ``(required, optional)``."""
    en_edge = timeline["en_edge_s"][0]
    tstop, load_on = timeline["tstop_s"], timeline["load_on_s"]
    lines, required, optional = [], [], []

    def window(key, op, vector, span):
        required.append(key)
        lines.append(f"meas tran {key} {op} {vector} from={span[0]:g} to={span[1]:g}")

    for key, node, level in RISE_KEYS:
        value = point.vin / 2 if level == "half" else level
        optional.append(f"t_{key}")
        lines.append(f"meas tran t_{key} WHEN v({node})={value:g} RISE=1 TD={en_edge:g}")
    for name, node in EXCURSION_NETS:
        window(f"preload_{name}_min_v", "min", f"v({node})", (en_edge, load_on))
        window(f"preload_{name}_max_v", "max", f"v({node})", (en_edge, load_on))
        window(f"all_{name}_min_v", "min", f"v({node})", (0, tstop))
        window(f"all_{name}_max_v", "max", f"v({node})", (0, tstop))
    return lines, required, optional


def deck(circuit_name, sentinel, timeline_name):
    """One of compare.py's ``cross_coupled`` decks on ``circuit_name``'s netlist: ``(text, pairs, required, optional)``.

    The committed deck is the one ``compare.build_deck`` writes, byte for byte. Its terminal
    screen already saves the option's sequencing nodes. Only the measurements are added.
    """
    point = SENTINEL_POINTS[sentinel]
    timeline = TIMELINES[timeline_name]
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / compare.DESIGN_NETLIST.name
        path.write_text(CIRCUITS[circuit_name]())
        committed, compare.DESIGN_NETLIST = compare.DESIGN_NETLIST, path
        try:
            text, pairs, required, optional = compare.build_deck("cross_coupled", point, "shunt", timeline)
        finally:
            compare.DESIGN_NETLIST = committed
    required = set(required)
    if circuit_name == "cut":
        lines, extra_required, extra_optional = extra_lines(point, timeline)
        text = text.replace("\nquit\n", "\n" + "\n".join(lines) + "\nquit\n", 1)
        required |= set(extra_required)
        optional = [*optional, *extra_optional]
    return text, pairs, required, optional


def row(unit, log, rendered=None):
    """One run's log as its record row: compare.py's measurements, stress screen and derived checks."""
    circuit_name, sentinel, timeline_name = circuit(unit)
    timeline = TIMELINES[timeline_name]
    text, pairs, required, optional = rendered or deck(circuit_name, sentinel, timeline_name)
    measurements = read_measurements(log, required, set(optional))
    measurements, deck_sha256 = compare.finish_record(measurements, timeline, compare.CURRENT_KEYS, unit, deck=text)
    record = {"id": unit, "circuit": circuit_name, "candidate": "cross_coupled", "sentinel": sentinel,
              "variant": "shunt", "timeline": timeline_name, "point": SENTINEL_POINTS[sentinel].key(),
              "deck_sha256": deck_sha256, "measurements": measurements,
              **compare.stress(pairs, measurements)}
    record["derived"] = compare.derive(record, timeline)
    record["sequencing"] = sequencing(record)
    return record


def sequencing(record):
    """The option's timeline after the EN edge, in microseconds; ``None`` for a node that never got there."""
    m = record["measurements"]
    if not any(k.startswith("preload_") for k in m):
        return None
    origin = m["t_en_half"]

    def after(key):
        return None if m.get(key) is None else (m[key] - origin) * 1e6

    return {
        "en_half_s": origin,
        "rise_after_en_us": {key: after(f"t_{key}") for key, _, _ in RISE_KEYS},
        "band_entry_us": record["derived"]["band_entry_us"],
        "pgood_after_en_us": after("t_pgood"),
        "preload": {name: [m[f"preload_{name}_min_v"], m[f"preload_{name}_max_v"]] for name, _ in EXCURSION_NETS},
        "whole_run": {name: [m[f"all_{name}_min_v"], m[f"all_{name}_max_v"]] for name, _ in EXCURSION_NETS},
    }


def cases(circuit_name):
    return [(circuit_name, sentinel, timeline) for timeline in TIMELINES for sentinel in SENTINEL_POINTS]


def units(circuit_name):
    return [{"id": unit_id(*case), "text": deck(*case)[0],
             "inputs": ["decks/charge_pump.spice"], "outputs": [], "timeout_s": UNIT_TIMEOUT_S}
            for case in cases(circuit_name)]


def render(destination, circuit_name):
    """Write one circuit's deck list for ``klt sim --backend batch`` into ``destination``."""
    (Path(destination) / "decks").mkdir(parents=True, exist_ok=True)
    (Path(destination) / "decks" / compare.DESIGN_NETLIST.name).write_text(CIRCUITS[circuit_name]())
    return render_deck_request(destination, units(circuit_name), timeout_s=UNIT_TIMEOUT_S, job_timeout_s=JOB_TIMEOUT_S,
                               max_concurrent_jobs=3)


def probe(circuit_name, sentinel, timeline_name):
    """Run one deck locally (a probe, never the set) and return ``(row, folder)``."""
    text, *_ = deck(circuit_name, sentinel, timeline_name)
    with tempfile.TemporaryDirectory() as folder:
        netlist = Path(folder) / compare.DESIGN_NETLIST.name
        netlist.write_text(CIRCUITS[circuit_name]())
        log = probe_unit(text, netlist, compare.DESIGN_NETLIST.name, MODEL_SHA,
                         label=f"probe {unit_id(circuit_name, sentinel, timeline_name)}")
    return row(unit_id(circuit_name, sentinel, timeline_name), log), None


def collect(run_dirs):
    """Stage a complete set of verified fleet results, then publish its record."""
    run_dirs = [run_dirs] if isinstance(run_dirs, (str, Path)) else run_dirs
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=OUTPUT.parent) as folder:
        stage = Path(folder)
        document = read_runs(run_dirs, stage)
        return publish(document, stage)


def collect_row(base, ran, rendered, netlist_sha, stage):
    uid = ran["id"]
    staged = base / uid / f"{uid}.cir"
    expected = hashlib.sha256(rendered[0].encode()).hexdigest()
    if ran.get("deck_sha256") != expected:
        raise SystemExit(f"{uid}: reported deck hash differs from the rendered deck")
    if not staged.is_file() or digest(staged) != expected:
        raise SystemExit(f"{uid}: staged deck differs from the rendered deck")
    netlist = staged.with_name(compare.DESIGN_NETLIST.name)
    if not netlist.is_file() or digest(netlist) != netlist_sha:
        raise SystemExit(f"{uid}: staged {netlist.name} differs from the expected circuit")
    for stream in ("stdout", "stderr"):
        relative = f"{uid}/{stream}.bin"
        path = base / relative
        if ran.get(stream) != relative or not path.is_file() or path.resolve() != path:
            raise SystemExit(f"{uid}: expected {stream} at {relative} in the staged unit")
    log, provenance = collect_unit_provenance(base, ran, rendered[0], stage)
    return {**row(uid, log.decode(), rendered), **provenance,
            "log_file": f"{uid}.{provenance['log_sha256']}.log.gz"}


def fleet_jobs_by_unit(report):
    """Map units to their reported jobs, retaining overlaps so collection can reject them."""
    remote = report.get("environment", {}).get("remote") or {}
    shards = remote.get("shards") or remote.get("fleet")
    if not shards and not remote.get("split"):
        return {unit["id"]: [remote.get("job_id")] for unit in report["units"]}
    jobs = {}
    for shard in shards or ():
        for uid in shard.get("unit_ids") or ():
            jobs.setdefault(uid, []).append(shard.get("job_id"))
    return jobs


def read_runs(run_dirs, stage):
    rows, environment, engines, runs = {}, None, set(), []
    netlist_hashes = {name: hashlib.sha256(netlist().encode()).hexdigest() for name, netlist in CIRCUITS.items()}
    planned = {unit_id(*case): deck(*case) for name in CIRCUITS for case in cases(name)}
    for run_index, run_dir in enumerate(run_dirs, start=1):
        base = Path(run_dir).resolve()
        report = load_deck_report(base)
        if report.get("backend") != "batch":
            raise SystemExit(f"{base}: expected a batch fleet report")
        job_ids = fleet_provenance(report)["job_ids"]
        unit_jobs = fleet_jobs_by_unit(report)
        fresh_jobs = {}
        for ran in report["units"]:
            uid = ran["id"]
            if uid not in planned:
                raise SystemExit(f"{base}: unexpected unit {uid}")
            # A cached result can come from a local output tree. Collect it
            # from its original fleet report, even when this retry ran other jobs.
            if ran["status"] != "pass" or ran.get("resumed"):
                continue
            jobs = unit_jobs.get(uid, ())
            if len(jobs) != 1 or not isinstance(jobs[0], str) or not jobs[0].strip():
                raise SystemExit(f"{base}: {uid} passed without an unambiguous fleet job ID")
            record = collect_row(base, ran, planned[uid], netlist_hashes[circuit(uid)[0]], stage)
            rows[uid] = {**record, "fleet_run": run_index, "fleet_job_id": jobs[0]}
            engines.add(rows[uid]["fleet_engine_version"])
            fresh_jobs[uid] = jobs[0]
        if fresh_jobs:
            environment = fleet_environment(report, MODEL_SHA, pdk_revision=pdk_pin(), prior=environment)
        runs.append({"job_ids": job_ids, "unit_jobs": fresh_jobs,
                     "passed": len(fresh_jobs), "units": len(report["units"])})
    missing = sorted(planned.keys() - rows.keys())
    if missing:
        raise SystemExit(f"{len(missing)} units did not pass, e.g. {missing[:4]}")
    ordered = [rows[uid] for uid in planned]
    return {
        "schema_version": 3,
        "description": "Start-up of the committed design and of the opt-in EN-low cut on compare.py's decks",
        "spec": {"band_v": list(compare.BAND), "startup_max_s": compare.STARTUP_MAX_S,
                 "s6_bounds_v": {k: v for k, v in compare.S6.items()}},
        "environment": environment,
        "ngspice": single_fleet_engine(engines),
        "timelines": {name: {k: (list(v) if isinstance(v, tuple) else v) for k, v in t.items()}
                      for name, t in TIMELINES.items()},
        "load_ma": compare.LOAD_A * 1e3,
        "step_ns": 0.2,
        "sentinels": {name: p.key() for name, p in SENTINEL_POINTS.items()},
        "circuits": {name: {"netlist_sha256": sha} for name, sha in netlist_hashes.items()},
        "inputs": {"committed_file_sha256": digest(compare.DESIGN_NETLIST),
                   "compare_sha256": digest(Path(compare.__file__)),
                   "option_sha256": digest(Path(option.__file__)),
                   "model_sha256": MODEL_SHA},
        "runs": runs,
        "summary": summarize(ordered),
        "records": ordered,
    }


def record_path(revision):
    return OUTPUT if revision == 1 else OUTPUT.with_stem(f"{OUTPUT.stem}-{revision}")


def publish_logs(records, stage):
    missing = []
    for record in records:
        archive = LOGS / record["log_file"]
        if archive.exists():
            with gzip.open(archive, "rb") as log:
                if hashlib.file_digest(log, "sha256").hexdigest() != record["log_sha256"]:
                    raise ValueError(f"{archive.name}: archived log hash mismatch")
        else:
            missing.append((stage / f"{record['id']}.log.gz", archive))
    LOGS.mkdir(exist_ok=True)
    for source, archive in missing:
        source.replace(archive)


def publish(document, stage):
    """Keep every published manifest and log. A complete manifest is the commit point."""
    directory = os.open(OUTPUT.parent, os.O_RDONLY)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX)
        revision, prior_path = 1, None
        path = record_path(revision)
        while path.exists():
            previous = json.loads(path.read_text())
            if {k: v for k, v in previous.items() if k != "supersedes"} == document:
                publish_logs(document["records"], stage)
                return previous
            prior_path = path
            revision += 1
            path = record_path(revision)
        if prior_path:
            changed = [key for key, value in document.items() if value != previous.get(key)]
            document["supersedes"] = {"record": prior_path.name,
                                      "reason": "New fleet collection differs in " + ", ".join(changed)}
        pending = stage / path.name
        pending.write_text(json.dumps(document, indent=2, allow_nan=False) + "\n")
        publish_logs(document["records"], stage)
        pending.replace(path)
        return document
    finally:
        os.close(directory)


def signature(exceedance):
    return f"{exceedance['model']}:{exceedance['metric']}:{exceedance['instance']}"


def summarize(rows):
    """Per circuit and timeline: compare.py's checks and band entry; the exceedances the cut adds."""
    out = {"by_circuit": {}, "s6_added_by_cut": {}, "sequencing_nominal": None}
    for circuit_name in CIRCUITS:
        for timeline in TIMELINES:
            selected = [r for r in rows if r["circuit"] == circuit_name and r["timeline"] == timeline]
            entries = [r["derived"]["band_entry_us"] for r in selected if r["derived"]["band_entry_us"] is not None]
            out["by_circuit"][f"{circuit_name}-{timeline}"] = {
                "sentinels": len(selected),
                "s4_entry_and_hold_pass": sum(r["derived"]["checks"]["s4_entry_and_hold"] for r in selected),
                "s2_loaded_band_pass": sum(r["derived"]["checks"]["s2_loaded_band"] for r in selected),
                "pgood_low_until_4v5_pass": sum(r["derived"]["checks"]["pgood_low_until_4v5"] for r in selected),
                "band_entry_us": [min(entries), max(entries)] if entries else None,
                "band_entry_none": [r["sentinel"] for r in selected if r["derived"]["band_entry_us"] is None],
                "idle_min_v": min(r["measurements"]["idle_min"] for r in selected),
                "all_max_v": max(r["measurements"]["all_max"] for r in selected),
                "s6_exceedances": sum(len(r["exceedances"]) for r in selected),
                "s6_exceedance_classes": sorted({signature(e) for r in selected for e in r["exceedances"]}),
            }
    for timeline in TIMELINES:
        added = {}
        for cut in (r for r in rows if r["circuit"] == "cut" and r["timeline"] == timeline):
            committed = next(r for r in rows if r["circuit"] == "committed" and r["sentinel"] == cut["sentinel"]
                             and r["timeline"] == timeline)
            listed = {signature(e) for e in committed["exceedances"]}
            for e in cut["exceedances"]:
                if signature(e) not in listed:
                    entry = added.setdefault(signature(e), {"sentinels": [], "peak_v": 0.0})
                    entry["sentinels"].append(cut["sentinel"])
                    entry["peak_v"] = max(entry["peak_v"], e["value_v"])
        out["s6_added_by_cut"][timeline] = added
    nominal = next((r for r in rows if r["circuit"] == "cut" and r["sentinel"] == "nominal" and r["timeline"] == "full"), None)
    if nominal is not None:
        out["sequencing_nominal"] = nominal["sequencing"]
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("probe", "render", "collect"))
    parser.add_argument("paths", type=Path, nargs="*")
    parser.add_argument("--circuit", choices=tuple(CIRCUITS), default="cut")
    parser.add_argument("--sentinel", choices=tuple(SENTINEL_POINTS), default="nominal")
    parser.add_argument("--timeline", choices=tuple(TIMELINES), default="full")
    args = parser.parse_intermixed_args(argv)
    if args.command == "render":
        request = render(args.paths[0], args.circuit)
        print(f"{len(request['decks'])} decks in {args.paths[0] / 'decks'}")
    elif args.command == "collect":
        print(json.dumps(collect(args.paths)["summary"], indent=2))
    else:
        record, _ = probe(args.circuit, args.sentinel, args.timeline)
        print(json.dumps({"derived": record["derived"], "sequencing": record["sequencing"],
                          "exceedances": record["exceedances"]}, indent=2))


if __name__ == "__main__":
    main()
