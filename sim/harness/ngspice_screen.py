"""The ngspice plumbing shared by the screen experiments (block-specific; extends, does not fork, the core).

``clock-cap-screen``, ``active-regulation`` and ``topology-compare`` write their
own decks and run them through ``ngspice -b``; this module is the one
implementation of the helpers they used to carry. :func:`preflight` pins ngspice 46
and the GF180 model files before a grid starts, :func:`run_spice` runs one deck,
:func:`read_measurements` reads the ``key = value`` lines back out of the log
and :func:`digest` hashes an input for a record. The screens produce
append-only records through these, so the parser is the union of the copies it
replaced: it reads every key a screen requested, fills absent ``optional`` keys
with ``None`` and refuses a missing, duplicated or non-finite value.

The last two also run a whole matrix as one ``klt sim`` deck list on the batch
fleet, never as a local loop, and collect its logs into a record:
:func:`verify_pdk` pins the submitting host's models before a render,
:func:`write_deck_request` writes the decks and the request, and
:func:`load_deck_report`, :func:`archive_unit_log` and :func:`fleet_environment`
turn the collected run into a record's provenance. The collect helpers refuse
with ``SystemExit``: both collect commands always did, and they end a
collection rather than return to one.

Not ``runner.py``: that core composes ``tb.json`` benches and reads
``m_``-prefixed ``print`` lines.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import subprocess

from . import pdk, toolchain
from .strict_json import no_duplicate_keys

#: ``sim/``, the directory ``pdk.find_pdk`` resolves ``pdk.json`` from.
SIM = Path(__file__).resolve().parent.parent
PDK_VARIANT = "gf180mcuD"
NGSPICE_LIB = "libs.tech/ngspice"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def preflight(parser, jobs, model_sha):
    """Refuse, through ``parser.error``, a run that could not reproduce a record.

    ``model_sha`` maps each pinned model file to the SHA-256 of its contents.
    Returns the model directory and the ngspice 46 executable.
    """
    if jobs < 1:
        parser.error("--jobs must be positive")
    tool = shutil.which("ngspice")
    if not tool or not re.search(
        r"ngspice-46\b", subprocess.check_output([tool, "--version"], text=True)
    ):
        parser.error("Install ngspice 46 on PATH")
    models = pdk.find_pdk(SIM).model_lib.parent
    if {name: digest(models / name) for name in model_sha} != model_sha:
        parser.error("The installed GF180 models differ from open_pdks f6eeac7d")
    return models, tool


def run_spice(deck, folder, ngspice, *, label="ngspice run", env=None):
    """Run ``deck`` through ``ngspice -b`` inside ``folder`` and return its log.

    The deck stays as ``folder/bench.cir`` and is ngspice's working directory,
    so a ``wrdata`` in the deck lands beside it. ``env`` is the child's whole
    environment; ``None`` inherits this one. A nonzero exit, a timestep
    collapse or a fatal error raises ``ValueError`` naming ``label`` with the
    log tail.
    """
    (folder / "bench.cir").write_text(deck)
    run = subprocess.run(
        [ngspice, "-b", "bench.cir"], cwd=folder, capture_output=True, text=True, env=env
    )
    output = run.stdout + "\n" + run.stderr
    if (
        run.returncode
        or "timestep too small" in output.lower()
        or "fatal error" in output.lower()
    ):
        raise ValueError(f"Incomplete {label}:\n{output[-1800:]}")
    return output


def read_measurements(output, required, optional=frozenset()):
    """Read ngspice's ``key = value`` lines, keeping their output order.

    Every ``required`` key must be present and finite; a present but non-finite
    ``optional`` key is refused the same way. Absent ``optional`` keys are filled
    with ``None`` once every present value has been checked.
    """
    values = {}
    for key, value in re.findall(
        r"(?m)^([a-z][a-z0-9_]*)[ \t]*=[ \t]*([-+.Ee0-9]+)", output
    ):
        if key in required or key in optional:
            if key in values:
                raise ValueError(f"Duplicate ngspice measurement {key}")
            values[key] = float(value)
    unusable = sorted(required - values.keys()) + sorted(
        key for key, value in values.items() if not math.isfinite(value)
    )
    if unusable:
        raise ValueError(f"Missing or non-finite ngspice measurements {unusable}:\n{output[-700:]}")
    for key in sorted(optional - values.keys()):
        values[key] = None
    return values


def pdk_pin():
    """The ``open_pdks <commit>`` line ``sim/toolchain.json`` pins, as a SOURCES file spells it."""
    return toolchain.load_pins(SIM)["pdk_version"]


def verify_pdk(model_sha, *, variant=PDK_VARIANT):
    """Refuse, through ``RuntimeError``, anything but ``variant`` at the pin with the pinned models.

    ``model_sha`` maps each model file to its pinned hash. Returns the
    :class:`pdk.Pdk`; a deck run locally reads ``install.path.parent`` as its
    ``PDK_ROOT``.
    """
    install = pdk.find_pdk(SIM)
    if (install.variant, install.version) != (variant, pdk_pin()):
        raise RuntimeError(
            f"expected {variant} at the pinned open_pdks revision, found {install.provenance()}"
        )
    if {name: digest(install.model_lib.parent / name) for name in model_sha} != model_sha:
        raise RuntimeError("GF180D model hashes differ from the pinned models")
    return install


def write_deck_request(destination, decks, *, timeout_s, job_timeout_s, max_concurrent_jobs,
                       max_workers=4, max_units_per_job=4, capacity_wait_s=600, variant=PDK_VARIANT):
    """Write the decks as ``decks/<id>.cir`` and the deck-list ``request.json`` into ``destination``.

    Each of ``decks`` names its ``id``, ``text``, the ``inputs`` read and
    ``outputs`` written beside it (relative to the request, as the fleet resolves
    them) and its own ``timeout_s``. Returns the request.
    """
    destination = Path(destination)
    (destination / "decks").mkdir(parents=True, exist_ok=True)
    manifest = []
    for deck in decks:
        (destination / "decks" / f"{deck['id']}.cir").write_text(deck["text"])
        manifest.append({"id": deck["id"], "deck": f"decks/{deck['id']}.cir", "inputs": deck["inputs"],
                         "outputs": deck["outputs"], "timeout_s": deck["timeout_s"]})
    request = {
        "backend": "batch", "engine": "ngspice", "models": {"pdk": variant},
        "decks": manifest,
        "options": {"max_workers": max_workers, "timeout_s": timeout_s},
        "batch": {"job_timeout_s": job_timeout_s, "capacity_wait_s": capacity_wait_s,
                  "max_units_per_job": max_units_per_job, "max_concurrent_jobs": max_concurrent_jobs},
    }
    (destination / "request.json").write_text(json.dumps(request, indent=2) + "\n")
    return request


def load_deck_report(run_dir):
    """Read a run directory's ``report.json``; anything but a deck-list report ends the collection."""
    report = json.loads((Path(run_dir) / "report.json").read_text(), object_pairs_hook=no_duplicate_keys)
    if report.get("mode") != "decks":
        raise SystemExit("not a klt sim deck-list report")
    return report


def archive_unit_log(base, unit, logs_dir):
    """Archive a passed unit's stdout then stderr as ``logs_dir/<id>.log.gz`` and return the raw log.

    ``mtime=0`` keeps the archive bytes reproducible across collections. A unit
    that did not pass ends the collection here, naming its status.
    """
    if unit["status"] != "pass":
        raise SystemExit(f"{unit['id']}: {unit['status']} {unit.get('diagnostics')}")
    log = (base / unit["stdout"]).read_bytes() + (base / unit["stderr"]).read_bytes()
    with open(logs_dir / f"{unit['id']}.log.gz", "wb") as raw, \
            gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as handle:
        handle.write(log)
    return log


def fleet_provenance(report):
    """The fleet a deck-list report ran on: job ids in run order, instance types sorted.

    ``klt sim`` reports one shard as the remote block itself and several as a
    ``shards`` or ``fleet`` list; a report with no remote block ran nowhere.
    """
    environment = report.get("environment", {})
    remote = environment.get("remote") or {}
    shards = remote.get("shards") or remote.get("fleet") or ([remote] if remote.get("job_id") else [])
    return {
        "provider": remote.get("provider"), "image_profile": remote.get("image_profile"),
        "job_ids": [s.get("job_id") for s in shards if s.get("job_id")],
        "instance_types": sorted({s.get("instance_type") for s in shards if s.get("instance_type")}),
        "runner_klt_version": remote.get("runner_klt_version") or environment.get("klt_version"),
        "models_lib_comparison": remote.get("models_lib_comparison"),
    }


def fleet_environment(report, model_sha, *, pdk_revision, variant=PDK_VARIANT, prior=None):
    """The ``environment`` block of a record collected from a deck-list run on the batch fleet.

    ``model_sha`` were verified on the submitting host, not on the fleet, and
    ``pdk_revision`` is the pinned revision spelled as the record spells it. A
    partial re-run passes the prior record's ``environment`` as ``prior``: the
    new run's jobs and instance types join the prior fleet and the prior engine
    stands, since most rows are still its runs.
    """
    fleet = fleet_provenance(report)
    engine = f"ngspice-{report.get('environment', {}).get('engine_version')}"
    if prior is not None:
        job_ids = list(prior["fleet"].get("job_ids", []))
        for job_id in fleet["job_ids"]:
            if job_id not in job_ids:
                job_ids.append(job_id)
        fleet = {**prior["fleet"], "job_ids": job_ids,
                 "instance_types": sorted(set(prior["fleet"].get("instance_types", []))
                                          | set(fleet["instance_types"]))}
        engine = prior["engine"]
    return {
        "engine": engine,
        "pdk": {"variant": variant, "revision": pdk_revision, "model_sha256": model_sha,
                "note": "model hashes verified on the submitting host; the fleet image is selected by "
                        "models.pdk and the runner did not report its model hashes"},
        "backend": "klt sim deck list on the batch fleet (--wait-for-capacity 600, 4 decks per job)",
        "fleet": fleet,
    }
