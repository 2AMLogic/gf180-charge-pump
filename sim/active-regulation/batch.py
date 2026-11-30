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
import gzip
from hashlib import sha256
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
from harness import pdk, toolchain  # noqa: E402
from harness.ngspice_screen import digest  # noqa: E402
from harness.strict_json import no_duplicate_keys  # noqa: E402
from harness.terminal_stress import TerminalPairs  # noqa: E402

RECORDS = HERE / "records"
LATER = RECORDS / "reverse-pnp"
LOGS = LATER / "logs"
PDK_VARIANT = "gf180mcuD"
NGSPICE_LIB = "libs.tech/ngspice"
MODELS = f"$PDK_ROOT/{PDK_VARIANT}/{NGSPICE_LIB}"
TRACE = "trace.txt"
SCREEN_SUITES = ("pvt", "mim-cross", "controls", "isolation", "smoke")
SUITES = (*SCREEN_SUITES, "host-pulses", "cold-start")
#: Per-unit wall-clock budgets: a 24 us transient, a 119 us one, and a job of four units.
UNIT_TIMEOUT_S = 3000
LONG_TIMEOUT_S = 9000
JOB_TIMEOUT_S = LONG_TIMEOUT_S + 400
MAX_CONCURRENT_JOBS = 10


def slug(point, *tags):
    return "_".join([point.key().replace("/", "_"), *tags])


def later(parse, *args):
    """Adapt a runner's ``parse(*args, log)`` to the deck list's ``(folder, log)``."""
    return lambda folder, log: parse(*args, log)


def with_trace(parse, point, fixture, pairs):
    """The cold-start parser, which also reads the trace the deck wrote into ``folder``."""
    return lambda folder, log: parse(point, fixture, pairs, folder / TRACE, log)


def plan():
    """Every unit in record order: id, suite, position, deck text, parser, declared outputs, timeout.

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
                "id": f"{suite}-{position:03d}-{slug(point, *tags)}", "suite": suite, "position": position,
                "text": text,
                "parse": later(screen.parse, point, step_ns, ramp, variant, pairs, required, optional),
                "outputs": [], "timeout_s": UNIT_TIMEOUT_S,
            })
    for position, point in enumerate(host_pulses.POINTS):
        text, pairs, measurements = host_pulses.deck(point, MODELS)
        units.append({
            "id": f"host-pulses-{position:03d}-{slug(point)}", "suite": "host-pulses", "position": position,
            "text": text, "parse": later(host_pulses.parse, point, pairs, measurements),
            "outputs": [], "timeout_s": LONG_TIMEOUT_S,
        })
    pilots = [(p, True) for p in cold_start.PILOT] + [(p, False) for p in cold_start.PILOT]
    for position, (point, fixture) in enumerate(pilots):
        text, pairs = cold_start.deck(point, fixture, MODELS)
        units.append({
            "id": f"cold-start-{position:03d}-{slug(point, 'discharged' if fixture else 'free')}",
            "suite": "cold-start", "position": position, "text": text,
            "parse": with_trace(cold_start.parse, point, fixture, pairs),
            "outputs": [TRACE], "timeout_s": UNIT_TIMEOUT_S,
        })
    return units


def render(destination):
    """Write every deck and the ``klt sim`` deck-list request into ``destination``."""
    destination = Path(destination)
    decks = destination / "decks"
    decks.mkdir(parents=True, exist_ok=True)
    install = pdk.find_pdk(SIM)
    if (install.variant, install.version) != (PDK_VARIANT, toolchain.load_pins(SIM)["pdk_version"]):
        raise SystemExit(
            f"expected {PDK_VARIANT} at the pinned open_pdks revision, found {install.provenance()}"
        )
    if {n: digest(install.model_lib.parent / n) for n in screen.MODEL_SHA} != screen.MODEL_SHA:
        raise SystemExit("GF180D model hashes differ from the pinned models")
    manifest = []
    for u in plan():
        (decks / f"{u['id']}.cir").write_text(u["text"])
        manifest.append({"id": u["id"], "deck": f"decks/{u['id']}.cir", "inputs": [],
                         "outputs": u["outputs"], "timeout_s": u["timeout_s"]})
    request = {
        "backend": "batch", "engine": "ngspice", "models": {"pdk": PDK_VARIANT},
        "decks": manifest,
        "options": {"max_workers": 4, "timeout_s": UNIT_TIMEOUT_S},
        "batch": {"job_timeout_s": JOB_TIMEOUT_S, "capacity_wait_s": 600, "max_units_per_job": 4,
                  "max_concurrent_jobs": MAX_CONCURRENT_JOBS},
    }
    (destination / "request.json").write_text(json.dumps(request, indent=2) + "\n")
    return request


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


def fleet_environment(report):
    environment = report.get("environment", {})
    remote = environment.get("remote") or {}
    shards = remote.get("shards") or remote.get("fleet") or ([remote] if remote.get("job_id") else [])
    return {
        "engine": f"ngspice-{environment.get('engine_version')}",
        "pdk": {"variant": PDK_VARIANT, "revision": toolchain.load_pins(SIM)["pdk_version"],
                "model_sha256": screen.MODEL_SHA,
                "note": "model hashes verified on the submitting host; the fleet image is selected "
                        "by models.pdk and the runner did not report its model hashes"},
        "backend": "klt sim deck list on the batch fleet (--wait-for-capacity 600, 4 decks per job)",
        "fleet": {
            "provider": remote.get("provider"), "image_profile": remote.get("image_profile"),
            "job_ids": [s.get("job_id") for s in shards if s.get("job_id")],
            "instance_types": sorted({s.get("instance_type") for s in shards if s.get("instance_type")}),
            "runner_klt_version": remote.get("runner_klt_version") or environment.get("klt_version"),
            "models_lib_comparison": remote.get("models_lib_comparison"),
        },
    }


def collect(run_dir):
    """Turn a completed deck-list run into one superseding record per suite; returns the suites written."""
    base = Path(run_dir)
    report = json.loads((base / "report.json").read_text(), object_pairs_hook=no_duplicate_keys)
    if report.get("mode") != "decks":
        raise SystemExit("not a klt sim deck-list report")
    planned = {u["id"]: u for u in plan()}
    if [ran["id"] for ran in report["units"]] != list(planned):
        raise SystemExit("the report's units differ from the rendered plan")
    LOGS.mkdir(parents=True, exist_ok=True)
    rows, engines = defaultdict(dict), set()
    for ran in report["units"]:
        u = planned[ran["id"]]
        if ran["status"] != "pass":
            raise SystemExit(f"{ran['id']}: {ran['status']} {ran.get('diagnostics')}")
        if any(name not in ran.get("outputs", []) for name in u["outputs"]):
            raise SystemExit(f"{ran['id']}: declared outputs missing {ran.get('missing_outputs')}")
        log = (base / ran["stdout"]).read_bytes() + (base / ran["stderr"]).read_bytes()
        # mtime=0 keeps the archive bytes reproducible across collections
        with open(LOGS / f"{ran['id']}.log.gz", "wb") as raw, \
                gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as handle:
            handle.write(log)
        row = u["parse"](base / ran["id"], log.decode())
        try:
            engine = int(ran.get("engine_version"))
        except (TypeError, ValueError):
            raise SystemExit(f"{ran['id']}: unrecognised engine version {ran.get('engine_version')!r}")
        row.update(deck_sha256=sha256(u["text"].encode()).hexdigest(),
                   log_sha256=sha256(log).hexdigest(), fleet_engine_version=engine)
        engines.add(engine)
        rows[u["suite"]][u["position"]] = row
    if len(engines) != 1:
        raise SystemExit(f"the fleet ran more than one engine: {sorted(engines)}")
    engine = engines.pop()
    environment = fleet_environment(report)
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
