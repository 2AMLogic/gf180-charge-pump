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

Not ``runner.py``: that core composes ``tb.json`` benches and reads
``m_``-prefixed ``print`` lines.
"""

from __future__ import annotations

import hashlib
import math
from pathlib import Path
import re
import shutil
import subprocess

from . import pdk

#: ``sim/``, the directory ``pdk.find_pdk`` resolves ``pdk.json`` from.
SIM = Path(__file__).resolve().parent.parent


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
