"""Halved-timestep convergence record for the S6/S8 peaks that sit within 50 mV of a limit.

Spec §4 requires any peak within ``50 mV`` of its S6 limit to be re-simulated
at a halved maximum timestep, and S6 fails if the refined peak exceeds the
limit or if ``|V(dt/2) - V(dt)|`` exceeds half the absolute distance from the
refined peak to the limit. The same refinement tests the sensitivity of the S8
release peak to timestep. Collect publishes the record, logs and S8 waveforms under
``records/convergence/<record SHA-256>/``. Grade recomputes the per-step
assessment from any record, including the original fleet run:

    python3 sim/active-regulation/convergence.py grade sim/active-regulation/records/convergence.json
    python3 sim/active-regulation/convergence.py render /tmp/pump-conv
    klt sim /tmp/pump-conv/request.json --backend batch \\
        --wait-for-capacity 600 --max-units-per-job 4 \\
        -o /tmp/pump-conv/run --report-out /tmp/pump-conv/run/report.json
    python3 sim/active-regulation/convergence.py collect /tmp/pump-conv/run

Peaks and the corner that sets each come from the committed records
(``records/pvt.json`` for S6, ``records/cold-start.json`` for S8). Every case
is re-run at the committed ``0.2 ns`` step on the same engine as its refinements
so the comparison is like for like.
"""

from __future__ import annotations

import argparse
import errno
from functools import partial
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import zipfile

HERE = Path(__file__).resolve().parent
SIM = HERE.parent
sys.path.insert(0, str(HERE))
import cold_start  # noqa: E402
import screen  # noqa: E402
from screen import Point  # noqa: E402
sys.path.insert(0, str(SIM))
from harness.ngspice_screen import (  # noqa: E402
    NGSPICE_LIB, PDK_VARIANT, archive_unit_log, fleet_environment, load_deck_report, load_unit_completion, pdk_pin,
    verify_pdk, write_deck_request,
)

RECORDS = HERE / "records"
MODELS = f"$PDK_ROOT/{PDK_VARIANT}/{NGSPICE_LIB}"
TRACE = "trace.txt"
UNIT_TIMEOUT_S = 3000
JOB_TIMEOUT_S = 9400
MAX_CONCURRENT_JOBS = 10
#: Committed step first, then each halving (the spec's dt and dt/2), then one further.
STEPS_NS = (0.2, 0.1, 0.05, 0.025)

#: S6 thin-oxide peaks near the 3.63 V bound: (name, S6 limit V, corner of the peak in records/pvt.json).
S6_CASES = (
    ("thin_gd", 3.63, Point("sf", "ff", "typical", "typical", 125, 3.63)),
    ("thin_ds", 3.63, Point("ss", "ff", "ss", "ss", 125, 3.63)),
    ("thin_db_rev", 3.63, Point("sf", "ss", "typical", "typical", 125, 3.63)),
)
#: S8: VOUT after the 1 ns 10 mA -> 0 release, limit 5.5 V, at the worst pilot corner of records/cold-start.json.
S8_POINT = Point("ss", "ss", "ss", "ss", 25, 2.97)
S8_LIMIT_V = 5.5


def cold_deck(point, fixture, step_ns):
    text, pairs = cold_start.deck(point, fixture, MODELS)
    old = "tran 0.2n 24u 0 0.2n"
    if text.count(old) != 1:
        raise ValueError("cold-start tran line not found exactly once")
    return text.replace(old, f"tran {step_ns}n 24u 0 {step_ns}n"), pairs


def parse_release(folder, log, *, fixture, pairs, step_ns):
    return cold_start.parse(S8_POINT, fixture, pairs, folder / TRACE, log, step_ns=step_ns)


def plan():
    """Every unit: id, case, step, deck text, parser, outputs."""
    units = []
    for name, _limit, point in S6_CASES:
        for step in STEPS_NS:
            text, pairs, required, optional = screen.deck(point, MODELS, step, False, None)
            units.append({
                "id": f"s6-{name}-{step}ns", "case": name, "step_ns": step, "text": text, "outputs": [],
                "parse": (lambda point, step, pairs, required, optional: lambda folder, log: screen.parse(
                    point, step, False, None, pairs, required, optional, log))(
                        point, step, pairs, required, optional),
            })
    for fixture in (True, False):
        for step in STEPS_NS:
            text, pairs = cold_deck(S8_POINT, fixture, step)
            name = "s8_release_" + ("discharged" if fixture else "free")
            units.append({
                "id": f"{name}-{step}ns", "case": name, "step_ns": step, "text": text, "outputs": [TRACE],
                "parse": partial(parse_release, fixture=fixture, pairs=pairs, step_ns=step),
            })
    return units


def render(destination):
    try:
        verify_pdk(screen.MODEL_SHA)
    except RuntimeError as exc:
        raise SystemExit(str(exc))
    wire = [{k: u[k] for k in ("id", "text", "outputs")} | {"suite": "convergence", "position": i,
                                                           "inputs": [], "parse": None,
                                                           "timeout_s": UNIT_TIMEOUT_S}
            for i, u in enumerate(plan())]
    return write_deck_request(destination, wire, timeout_s=UNIT_TIMEOUT_S, job_timeout_s=JOB_TIMEOUT_S,
                              max_concurrent_jobs=MAX_CONCURRENT_JOBS)


def peak(case, row):
    """The graded voltage of one case and the device or node it belongs to."""
    if case.startswith("s8_release"):
        return row["release_peak_v"], "out"
    key = {"thin_gd": "gd", "thin_ds": "ds", "thin_db_rev": "db"}[case]
    value, where = row["mos_v"]["03v3"][key]
    return value, where


def verdicts(rows):
    """Per case: peak at each step, and the spec's two S6 convergence tests."""
    limits = {name: limit for name, limit, _ in S6_CASES}
    cases = {}
    for r in rows:
        if r["case"].startswith("s8_release"):
            cold_start.check_recorded_step(r["row"]["max_recorded_step_ns"], r["step_ns"])
        value, where = peak(r["case"], r["row"])
        limit = limits.get(r["case"], S8_LIMIT_V)
        case = cases.setdefault(r["case"], {"limit_v": limit, "peaks": {}})
        case["peaks"][str(r["step_ns"])] = {"peak_v": value, "at": where, "exceeds_limit": value > limit}
    for case in cases.values():
        steps = [str(s) for s in STEPS_NS]
        values = [case["peaks"][s]["peak_v"] for s in steps]
        limit = case["limit_v"]
        refined = values[1:]
        # Spec §4 pair: dt = committed 0.2 ns and dt/2 = 0.1 ns, then each further halving.
        tests = []
        for i, (coarse, fine) in enumerate(zip(values, refined)):
            delta = abs(fine - coarse)
            half_margin = abs(limit - fine) / 2
            tests.append({"coarse_ns": STEPS_NS[i], "fine_ns": STEPS_NS[i + 1],
                          "delta_v": delta, "half_remaining_margin_v": half_margin,
                          "within_half_margin": delta <= half_margin})
        case["pairs"] = tests
        case["refined_peak_exceeds_limit"] = max(refined) > limit
        case["delta_within_half_margin"] = all(t["within_half_margin"] for t in tests)
        case["exceedance_v"] = max(max(values) - limit, 0.0)
    return cases


def archive_trace(source, destination, expected_hash):
    """Store the exact KLT output as trace.txt inside a reproducible ZIP."""
    wave_hash = sha256()
    member = zipfile.ZipInfo(TRACE, date_time=(1980, 1, 1, 0, 0, 0))
    member.compress_type = zipfile.ZIP_DEFLATED
    with zipfile.ZipFile(destination, "w") as archive:
        with source.open("rb") as stream, archive.open(member, "w") as saved:
            while chunk := stream.read(1024 * 1024):
                saved.write(chunk)
                wave_hash.update(chunk)
    if wave_hash.hexdigest() != expected_hash:
        raise ValueError(f"{source}: waveform differs from KLT output_sha256 {expected_hash!r}")


def collect_record(base, logs):
    report = load_deck_report(base)
    planned = {u["id"]: u for u in plan()}
    if [ran["id"] for ran in report["units"]] != list(planned):
        raise SystemExit("the report's units differ from the rendered plan")
    rows, engines = [], set()
    for ran in report["units"]:
        u = planned[ran["id"]]
        if ran["status"] != "pass":
            raise SystemExit(f"{ran['id']}: {ran['status']} {ran.get('diagnostics')}")
        # KLT hashes the staged deck that ngspice ran. IDs alone survive
        # changes to solver options between rendering and collection.
        submitted_hash = ran.get("deck_sha256")
        expected_hash = sha256(u["text"].encode()).hexdigest()
        if submitted_hash != expected_hash:
            raise SystemExit(f"{ran['id']}: reported deck_sha256 {submitted_hash!r}, expected {expected_hash}")
        if any(name not in ran.get("outputs", []) for name in u["outputs"]):
            raise SystemExit(f"{ran['id']}: declared outputs missing {ran.get('missing_outputs')}")
        log = archive_unit_log(base, ran, logs)
        folder = base / ran["id"]
        waveform = {}
        if TRACE in u["outputs"]:
            trace_hash = load_unit_completion(base, ran).get("output_sha256", {}).get(TRACE)
            trace_archive = logs / (ran["id"] + ".trace.zip")
            archive_trace(folder / TRACE, trace_archive, trace_hash)
            with zipfile.ZipFile(trace_archive) as archive:
                row = u["parse"](zipfile.Path(archive), log.decode())
            waveform = {"trace_archive": f"logs/{trace_archive.name}", "trace_sha256": trace_hash}
        else:
            row = u["parse"](folder, log.decode())
        engines.add(int(ran["engine_version"]))
        rows.append({"id": u["id"], "case": u["case"], "step_ns": u["step_ns"],
                     "deck_sha256": submitted_hash,
                     "log_sha256": sha256(log).hexdigest(), **waveform, "row": row})
    if len(engines) != 1:
        raise SystemExit(f"the fleet ran more than one engine: {sorted(engines)}")
    return {
        "purpose": "Halved-timestep convergence for the S6 peaks within 50 mV of a limit and the S8 "
                   "1 ns release peak (spec §4 'Timestep convergence'). Append-only; supersedes nothing.",
        "model_sha256": screen.MODEL_SHA,
        "core_sha256": sha256(screen.ORIGINAL.read_bytes()).hexdigest(),
        "regulator_sha256": sha256(screen.REGULATORS.read_bytes()).hexdigest(),
        "fleet_engine_version": engines.pop(),
        "environment": fleet_environment(report, screen.MODEL_SHA, pdk_revision=pdk_pin()),
        "steps_ns": list(STEPS_NS),
        "summary": verdicts(rows),
        "records": rows,
    }


def collect(run_dir):
    archive = RECORDS / "convergence"
    archive.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".pending-", dir=archive) as scratch:
        bundle = Path(scratch) / "bundle"
        logs = bundle / "logs"
        logs.mkdir(parents=True)
        document = collect_record(Path(run_dir), logs)
        data = (json.dumps(document, indent=2, allow_nan=False) + "\n").encode()
        (bundle / "record.json").write_bytes(data)
        destination = archive / sha256(data).hexdigest()
        try:
            bundle.rename(destination)
        except OSError as exc:
            if exc.errno not in (errno.EEXIST, errno.ENOTEMPTY):
                raise
            # A prior or concurrent collector published this identity. Check
            # its record, logs and waveforms before reporting a byte-identical replay.
            for staged in [bundle / "record.json", *logs.iterdir()]:
                published = destination / staged.relative_to(bundle)
                if published.read_bytes() != staged.read_bytes():
                    raise ValueError(f"published evidence differs at {published}") from exc
        return destination / "record.json"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("render", "collect", "grade"))
    parser.add_argument("path", type=Path,
                        help="render: output directory; collect: klt sim run directory; grade: record JSON")
    args = parser.parse_args(argv)
    if args.command == "render":
        request = render(args.path)
        print(f"{len(request['decks'])} decks in {Path(args.path) / 'decks'}")
    elif args.command == "collect":
        print(collect(args.path))
    else:
        source = args.path.read_bytes()
        assessment = {"source_sha256": sha256(source).hexdigest(), "summary": verdicts(json.loads(source)["records"])}
        print(json.dumps(assessment, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
