"""Re-run the active-regulation suites on the batch fleet with both PNP emitter-base polarities.

The committed records under ``records/`` screen the forward PNP emitter-base
pair alone, and #99 left them unchanged: they are append-only evidence and the
reverse pairs renumber every ``pair{i}`` key. This module renders every deck
of the seven affected suites with ``reverse_pnp=True`` as one ``klt sim`` deck
list, for the batch fleet and never a local loop:

    python3 sim/active-regulation/batch.py render /tmp/pump-active
    klt sim /tmp/pump-active/request.json --backend batch \\
        --wait-for-capacity 600 --max-units-per-job 4 \\
        -o /tmp/pump-active/run --report-out /tmp/pump-active/run/report.json
    python3 sim/active-regulation/batch.py collect /tmp/pump-active/run

``collect`` writes a later record per suite under ``records/reverse-pnp/``:
it keeps the committed record's header, states why it supersedes it, and
replays from the raw log committed beside it. Nothing committed under
``records/`` today is edited or deleted.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
SIM = HERE.parent
sys.path.insert(0, str(HERE))
import cold_start  # noqa: E402
import host_pulses  # noqa: E402
import screen  # noqa: E402
sys.path.insert(0, str(SIM))
from harness.ngspice_screen import (  # noqa: E402
    FLEET_MODELS, collect_unit_provenance, fleet_environment, load_deck_report, pdk_pin,
    render_deck_request, single_fleet_engine,
)
from harness.strict_json import no_duplicate_keys  # noqa: E402
from harness.terminal_stress import TerminalPairs  # noqa: E402

RECORDS = HERE / "records"
LATER = RECORDS / "reverse-pnp"
LOGS = LATER / "logs"
MODELS = FLEET_MODELS
TRACE = "trace.txt"
SCREEN_SUITES = ("pvt", "mim-cross", "controls", "isolation", "smoke")
SUITES = (*SCREEN_SUITES, "host-pulses", "cold-start")
#: Per-unit wall-clock budgets: a 24 us transient, a 119 us one, and a job of four units.
UNIT_TIMEOUT_S = 3000
LONG_TIMEOUT_S = 9000
JOB_TIMEOUT_S = LONG_TIMEOUT_S + 400
MAX_CONCURRENT_JOBS = 10


def later(parse, *args):
    """Adapt a runner's ``parse(*args, log)`` to the deck list's ``(folder, log)``."""
    return lambda folder, log: parse(*args, log)


def with_trace(parse, point, fixture, pairs):
    """The cold-start parser, which also reads the trace the deck wrote into ``folder``."""
    return lambda folder, log: parse(point, fixture, pairs, folder / TRACE, log)


def plan():
    """Every unit in record order: id, suite, position, deck text, parser, inputs, outputs, timeout.

    The parser takes the unit's collected directory and its log, and returns
    the record row the suite's local runner would have produced.
    """
    units = []
    for suite in SCREEN_SUITES:
        for position, (point, step_ns, ramp, variant) in enumerate(screen.cases(suite)):
            text, pairs, required, optional = screen.deck(point, MODELS, step_ns, ramp, variant)
            tags = [t for t in (variant, f"{step_ns}ns" if step_ns != 0.2 else None,
                                "ramp" if ramp else None) if t]
            units.append({
                "id": f"{suite}-{position:03d}-{point.slug(*tags)}", "suite": suite, "position": position,
                "text": text,
                "parse": later(screen.parse, point, step_ns, ramp, variant, pairs, required, optional),
                "inputs": [], "outputs": [], "timeout_s": UNIT_TIMEOUT_S,
            })
    for position, point in enumerate(host_pulses.POINTS):
        text, pairs, measurements = host_pulses.deck(point, MODELS)
        units.append({
            "id": f"host-pulses-{position:03d}-{point.slug()}", "suite": "host-pulses", "position": position,
            "text": text, "parse": later(host_pulses.parse, point, pairs, measurements),
            "inputs": [], "outputs": [], "timeout_s": LONG_TIMEOUT_S,
        })
    pilots = [(p, True) for p in cold_start.PILOT] + [(p, False) for p in cold_start.PILOT]
    for position, (point, fixture) in enumerate(pilots):
        text, pairs = cold_start.deck(point, fixture, MODELS)
        units.append({
            "id": f"cold-start-{position:03d}-{point.slug('discharged' if fixture else 'free')}",
            "suite": "cold-start", "position": position, "text": text,
            "parse": with_trace(cold_start.parse, point, fixture, pairs),
            "inputs": [], "outputs": [TRACE], "timeout_s": UNIT_TIMEOUT_S,
        })
    return units


def render(destination):
    """Write every deck and the ``klt sim`` deck-list request into ``destination``."""
    return render_deck_request(destination, plan(), timeout_s=UNIT_TIMEOUT_S, job_timeout_s=JOB_TIMEOUT_S,
                              max_concurrent_jobs=MAX_CONCURRENT_JOBS)


def committed(suite):
    return json.loads((RECORDS / f"{suite}.json").read_text(), object_pairs_hook=no_duplicate_keys)


STRESS = ("mos_v", "max_mim_v", "max_pnp_eb_v")


def max_delta(old, new):
    """Largest absolute difference between two equally shaped rows of numbers; names are ignored."""
    if isinstance(old, (int, float)) and not isinstance(old, bool):
        return abs(old - new)
    if isinstance(old, dict):
        return max((max_delta(v, new[k]) for k, v in old.items() if k in new), default=0.0)
    if isinstance(old, list):
        return max((max_delta(a, b) for a, b in zip(old, new)), default=0.0)
    return 0.0


def agreement(suite, rows):
    """How closely the later rows reproduce the committed ones.

    The circuit, stimulus and measurements are unchanged; the engine is not:
    the fleet ran its ngspice where the committed record ran the local one.
    Every scalar field of a committed row is compared, and the retained
    forward-pair groups apart, in the units of their fields (volts, amps, seconds).
    """
    prior = committed(suite)
    scalars = extrema = 0.0
    for old, new in zip(prior["records"], rows):
        for key, value in old.items():
            if key in STRESS:
                extrema = max(extrema, max_delta(value, new[key]))
            else:
                scalars = max(scalars, max_delta(value, new[key]))
    return {"committed_ngspice": prior["ngspice"],
            "max_delta": {"scalars": scalars, "terminal_extrema": extrema}}


def supersession(suite):
    """Why the later record replaces the committed one, and what the screen now covers."""
    texts = (screen.REGULATORS.read_text(), screen.integrated())
    forward = TerminalPairs.of(*texts, reverse_pnp=False)
    both = TerminalPairs.of(*texts, reverse_pnp=True)
    return {
        "supersedes": f"records/{suite}.json",
        "supersedes_because": (
            "Adds the reverse PNP emitter-base polarity to the terminal screen (#105): the three "
            "bandgap junctions with grounded bases now carry a base-emitter pair, scored against "
            "the proposed S6 pnp_reverse bound. Every row gains max_pnp_be_v and exceedances, and "
            "every pair{i} key in the raw log is renumbered. Circuit, stimulus and measurements are "
            "unchanged; the engine is not (see agreement). The committed record and its raw logs "
            "stand as they were."
        ),
        "screen": {"reverse_pnp": True, "pairs": len(both.pairs), "committed_pairs": len(forward.pairs),
                   "added_pairs": [list(p) for p in sorted(set(both.pairs) - set(forward.pairs))],
                   "pnp_reverse_bound_v": screen.PNP_REVERSE_MAX_V},
    }


def collect(run_dir):
    """Turn a completed deck-list run into one superseding record per suite; returns the suites written."""
    base = Path(run_dir)
    report = load_deck_report(base)
    planned = {u["id"]: u for u in plan()}
    if [ran["id"] for ran in report["units"]] != list(planned):
        raise SystemExit("the report's units differ from the rendered plan")
    LOGS.mkdir(parents=True, exist_ok=True)
    rows, engines = defaultdict(dict), set()
    for ran in report["units"]:
        u = planned[ran["id"]]
        log, provenance = collect_unit_provenance(base, ran, u["text"], LOGS)
        if any(name not in ran.get("outputs", []) for name in u["outputs"]):
            raise SystemExit(f"{ran['id']}: declared outputs missing {ran.get('missing_outputs')}")
        row = u["parse"](base / ran["id"], log.decode())
        row.update(provenance)
        engines.add(provenance["fleet_engine_version"])
        rows[u["suite"]][u["position"]] = row
    engine = single_fleet_engine(engines)
    environment = fleet_environment(report, screen.MODEL_SHA, pdk_revision=pdk_pin())
    written = []
    for suite in SUITES:
        if not rows[suite]:
            continue
        ordered = [rows[suite][i] for i in sorted(rows[suite])]
        document = {
            **{k: v for k, v in committed(suite).items() if k != "records"},
            "ngspice": engine, **supersession(suite), "agreement": agreement(suite, ordered),
            "environment": environment, "records": ordered,
        }
        (LATER / f"{suite}.json").write_text(json.dumps(document, indent=2, allow_nan=False) + "\n")
        written.append(suite)
    return written


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("render", "collect"))
    parser.add_argument("path", type=Path,
                        help="render: output directory; collect: the klt sim run directory")
    args = parser.parse_args(argv)
    if args.command == "render":
        request = render(args.path)
        print(f"{len(request['decks'])} decks in {Path(args.path) / 'decks'}")
    else:
        for suite in collect(args.path):
            print(f"records/reverse-pnp/{suite}.json")


if __name__ == "__main__":
    main()
