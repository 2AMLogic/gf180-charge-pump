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
turn the collected run into a record's provenance.
:func:`render_deck_request` and :func:`collect_unit_provenance` pair those for
the batch scripts that render and collect the same way, and
:func:`single_fleet_engine` refuses a run split over engine versions. The
collect helpers refuse with ``SystemExit``: both collect commands always did,
and they end a collection rather than return to one.

``topology-compare`` and ``hv-variant`` also share the step around one
unit's record: :func:`probe_unit` runs one deck locally, as a probe and
never as the matrix, and :func:`finish_record` signs a unit's source
currents as its record states them, refuses a transient that stopped short
and stamps the deck.

The corner vocabulary is here too, once: :data:`MODEL_SHA` are the pinned
model hashes, :data:`FLEET_MODELS` is where the fleet resolves them,
:class:`Point` is the 6-axis corner every record key names, :data:`SENTINELS`
and :func:`s9_points` are the two grids the screens share and
:func:`corner_header` is the deck header that selects a point's model sections.

Not ``runner.py``: that core composes ``tb.json`` benches and reads
``m_``-prefixed ``print`` lines.
"""

from __future__ import annotations

from dataclasses import dataclass
import gzip
import hashlib
from itertools import product
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from . import pdk, toolchain
from .strict_json import no_duplicate_keys

#: ``sim/``, the directory ``pdk.find_pdk`` resolves ``pdk.json`` from.
SIM = Path(__file__).resolve().parent.parent
PDK_VARIANT = "gf180mcuD"
NGSPICE_LIB = "libs.tech/ngspice"
#: The four pinned GF180D model files, each by the SHA-256 of its contents. Every
#: screen includes these, and the committed records under ``clock-cap-screen``
#: and ``active-regulation`` carry this mapping as their ``model_sha256``.
MODEL_SHA = {
    "design.ngspice": "7e222f050318388f37543a64fbd0be55cc15e4b93f57501a09f7c159c4c9e561",
    "sm141064.ngspice": "f6f4a96e18fc5ad11270ad3451aaecc7ac37fc81eb61e15b0d7d94c7bc594a24",
    "sm141064.spice": "f6f4a96e18fc5ad11270ad3451aaecc7ac37fc81eb61e15b0d7d94c7bc594a24",
    "sm141064_mim.spice": "9b85cd009968d9aeb6b61046b24a63f39d6a463c4e4aee3949c8fd183c06666f",
}
#: The model directory as a deck on the batch fleet names it: the request's
#: ``models.pdk`` selects the image, and the runner exports ``PDK_ROOT`` there.
FLEET_MODELS = f"$PDK_ROOT/{PDK_VARIANT}/{NGSPICE_LIB}"
#: The batch fleet's whole-job ceiling in seconds, the fleet's own
#: ``BATCH_MAX_JOB_SECONDS``: a job still running at it is killed and every
#: unit it holds is reported ``batch_job_timeout``. ``klt sim`` refuses a
#: ``batch.job_timeout_s`` above it before submission, so
#: :func:`write_deck_request` refuses one at the render.
FLEET_JOB_CEILING_S = 3600
#: The S9 corner axes: MOS and MIM model sections, temperatures in degrees C and input volts.
MOS = ("typical", "ff", "ss", "fs", "sf")
MIM = ("typical", "ff", "ss")
TEMPS = (-40, 25, 125)
VINS = (2.97, 3.30, 3.63)

#: Sentinel corners, named by what they bound. ``Point.key`` matches the
#: committed ``sim/active-regulation`` records so a baseline is read, not rerun.
SENTINELS = {
    "nominal": ("typical", "typical", "typical", "typical", 25, 3.30),
    "low_line": ("ss", "ff", "ss", "ss", 125, 2.97),
    "release": ("ss", "ss", "ss", "ss", 25, 2.97),
    "high_cold": ("ff", "ff", "ff", "ff", -40, 3.63),
    "high_hot": ("sf", "ss", "typical", "typical", 125, 3.63),
}


@dataclass(frozen=True)
class Point:
    """One 6-axis corner: the MOS, MIM, resistor and bipolar model sections, temperature and input.

    ``key`` is the ``mos/mim/res/bjt/<temp>C/<vin>V`` string the records name a
    corner by, with ``vin`` in ``:g`` so ``3.30``, ``8.0`` and ``8`` each spell
    one way; :meth:`parse` reads a key back. ``slug`` is the key as one
    path-safe token, for unit ids, log names and work directories.
    """

    mos: str
    mim: str
    res: str
    bjt: str
    temp: int
    vin: float

    def key(self):
        return f"{self.mos}/{self.mim}/{self.res}/{self.bjt}/{self.temp}C/{self.vin:g}V"

    @classmethod
    def parse(cls, key):
        mos, mim, res, bjt, temp, vin = key.split("/")
        return cls(mos, mim, res, bjt, int(temp[:-1]), float(vin[:-1]))

    def sections(self):
        """The four ``sm141064.ngspice`` sections a deck selects with ``.lib`` for this corner."""
        return (self.mos, "mimcap_" + self.mim, "res_" + self.res, "bjt_" + self.bjt)

    def slug(self, *tags):
        return "_".join([self.key().replace("/", "_"), *tags])


SENTINEL_POINTS = {name: Point(*values) for name, values in SENTINELS.items()}


def s9_points():
    """All 135 S9 corners, MOS then MIM then temperature then input; the resistor and bipolar sections follow MOS."""
    for mos, mim, temp, vin in product(MOS, MIM, TEMPS, VINS):
        passive = mos if mos in ("ff", "ss") else "typical"
        yield Point(mos, mim, passive, passive, temp, vin)


def corner_header(title, point, models=FLEET_MODELS, *, params=()):
    """The GF180D deck header every screen writes, as lines: ``title``, the model
    includes for ``point``'s sections, ``.temp``, a ``.param`` of ``params`` when
    there are any, and the Gear-2 options.

    ``models`` is the ngspice model directory the includes name: the fleet's
    ``$PDK_ROOT`` path by default, or a local path for a probe. ``params`` are
    ``name=value`` strings joined by one space.
    """
    return [
        title,
        f'.include "{models}/design.ngspice"',
        *(f'.lib "{models}/sm141064.ngspice" {section}' for section in point.sections()),
        f".temp {point.temp}",
        *((f".param {' '.join(params)}",) if params else ()),
        ".options method=gear maxord=2",
    ]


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


def finish_record(measurements, timeline, current_keys, unit_id, *, deck):
    """Finish one unit's parsed ``measurements`` and return them with the ``deck``'s hash.

    A record states each key of ``current_keys`` as the current the VIN
    source delivers, the negative of what ngspice prints, so every one that
    is present is negated in place and an absent one stays absent. The
    transient must have reached ``timeline``'s ``tstop_s``: one that stopped
    short raises ``ValueError`` naming ``unit_id``. The hash is of ``deck``,
    the text the unit was rendered from.
    """
    for key in current_keys:
        if key in measurements:
            measurements[key] = -measurements[key]
    if not math.isclose(measurements["end_time"], timeline["tstop_s"], abs_tol=1e-15):
        raise ValueError(f"{unit_id}: incomplete transient, end_time {measurements['end_time']}")
    return measurements, hashlib.sha256(deck.encode()).hexdigest()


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


def probe_unit(deck, design_netlist, copy_name, model_sha, label):
    """Run one deck locally, as a probe and never as the matrix, and return its log.

    ``verify_pdk`` refuses an unpinned install first and supplies the
    ``PDK_ROOT`` the run inherits. ``design_netlist`` is copied beside the
    deck as ``copy_name``, the name a deck's ``.include`` asks for, and both
    leave with the scratch folder. ``label`` names the probe in the
    ``ValueError`` a failed run raises.
    """
    install = verify_pdk(model_sha)
    env = dict(os.environ, PDK_ROOT=str(install.path.parent))
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copyfile(design_netlist, Path(tmp) / copy_name)
        return run_spice(deck, Path(tmp), "ngspice", label=label, env=env)


def write_deck_request(destination, decks, *, timeout_s, job_timeout_s, max_concurrent_jobs,
                       max_workers=4, max_units_per_job=4, capacity_wait_s=600, interrupted_grace_s=None,
                       variant=PDK_VARIANT):
    """Write the decks as ``decks/<id>.cir`` and the deck-list ``request.json`` into ``destination``.

    Each of ``decks`` names its ``id``, ``text``, the ``inputs`` read and
    ``outputs`` written beside it (relative to the request, as the fleet resolves
    them) and its own ``timeout_s``. ``interrupted_grace_s`` adds the batch's
    interruption grace period to the request when supplied. A ``job_timeout_s``
    above :data:`FLEET_JOB_CEILING_S` raises ``ValueError`` before anything is
    written. Returns the request.
    """
    if job_timeout_s > FLEET_JOB_CEILING_S:
        raise ValueError(
            f"batch.job_timeout_s {job_timeout_s:g}s exceeds the fleet's whole-job "
            f"ceiling of {FLEET_JOB_CEILING_S:g}s"
        )
    destination = Path(destination)
    (destination / "decks").mkdir(parents=True, exist_ok=True)
    manifest = []
    for deck in decks:
        (destination / "decks" / f"{deck['id']}.cir").write_text(deck["text"])
        manifest.append({"id": deck["id"], "deck": f"decks/{deck['id']}.cir", "inputs": deck["inputs"],
                         "outputs": deck["outputs"], "timeout_s": deck["timeout_s"]})
    batch = {"job_timeout_s": job_timeout_s, "capacity_wait_s": capacity_wait_s,
             "max_units_per_job": max_units_per_job, "max_concurrent_jobs": max_concurrent_jobs}
    if interrupted_grace_s is not None:
        batch["interrupted_grace_s"] = interrupted_grace_s
    request = {
        "backend": "batch", "engine": "ngspice", "models": {"pdk": variant},
        "decks": manifest,
        "options": {"max_workers": max_workers, "timeout_s": timeout_s},
        "batch": batch,
    }
    (destination / "request.json").write_text(json.dumps(request, indent=2) + "\n")
    return request


def render_deck_request(destination, decks, *, model_sha=MODEL_SHA, **kwargs):
    """Refuse an unpinned submitting host, then :func:`write_deck_request` the deck list.

    ``verify_pdk`` raises ``RuntimeError``; a render is a command, so that ends
    it as ``SystemExit`` naming the drift. ``kwargs`` are ``write_deck_request``'s.
    """
    try:
        verify_pdk(model_sha)
    except RuntimeError as exc:
        raise SystemExit(str(exc))
    return write_deck_request(destination, decks, **kwargs)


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


def collect_unit_provenance(base, unit, deck_text, logs_dir):
    """Archive a passed unit's log and return ``(raw log, provenance)`` for its record row.

    The provenance is the row stamp ``deck_sha256``, ``log_sha256`` and
    ``fleet_engine_version``: the deck's hash, the archived log's, and the
    engine the fleet reported for the unit, which must name an integer version.
    A unit that did not pass ends the collection in :func:`archive_unit_log`
    before anything is written; an unrecognised engine version ends it here.
    """
    log = archive_unit_log(base, unit, logs_dir)
    try:
        engine = int(unit.get("engine_version"))
    except (TypeError, ValueError):
        raise SystemExit(f"{unit['id']}: unrecognised engine version {unit.get('engine_version')!r}")
    return log, {"deck_sha256": hashlib.sha256(deck_text.encode()).hexdigest(),
                 "log_sha256": hashlib.sha256(log).hexdigest(), "fleet_engine_version": engine}


def single_fleet_engine(engines):
    """The one engine version every collected unit ran, or end the collection naming them all."""
    if len(engines) != 1:
        raise SystemExit(f"the fleet ran more than one engine: {sorted(engines)}")
    return next(iter(engines))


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
    and packing stand, since most rows are still its runs.
    """
    fleet = fleet_provenance(report)
    # The run's own packing; the requests ask for 4 when a report does not list its units and jobs.
    units, jobs = len(report.get("units", ())), len(fleet["job_ids"])
    decks_per_job = -(-units // jobs) if units and jobs else 4
    backend = f"klt sim deck list on the batch fleet (--wait-for-capacity 600, {decks_per_job} decks per job)"
    engine = f"ngspice-{report.get('environment', {}).get('engine_version')}"
    if prior is not None:
        job_ids = list(prior["fleet"].get("job_ids", []))
        for job_id in fleet["job_ids"]:
            if job_id not in job_ids:
                job_ids.append(job_id)
        fleet = {**prior["fleet"], "job_ids": job_ids,
                 "instance_types": sorted(set(prior["fleet"].get("instance_types", []))
                                          | set(fleet["instance_types"]))}
        engine, backend = prior["engine"], prior.get("backend", backend)
    return {
        "engine": engine,
        "pdk": {"variant": variant, "revision": pdk_revision, "model_sha256": model_sha,
                "note": "model hashes verified on the submitting host; the fleet image is selected by "
                        "models.pdk and the runner did not report its model hashes"},
        "backend": backend,
        "fleet": fleet,
    }
