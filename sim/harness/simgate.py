"""Gate for tests that need ngspice and the PDK.

Locally, a box without ngspice or the PDK skips those tests. In CI the
workflow sets ``REQUIRE_SIM=1``: a missing tool then *fails* the test, so a
run that could not simulate never reports ``OK (skipped=N)``.
"""

from __future__ import annotations

import functools
import importlib.util
import inspect
import os
import shutil
import unittest
from pathlib import Path

from . import pdk

SIM = Path(__file__).resolve().parent.parent
REQUIRE_ENV = "REQUIRE_SIM"
MESSAGE = "needs ngspice and the gf180mcu PDK"
LAYOUT_MESSAGE = "needs klayout and klt"
PDK_MESSAGE = "needs the gf180mcu PDK"


def require_sim_enabled() -> bool:
    return os.environ.get(REQUIRE_ENV, "") not in ("", "0")


def can_find_pdk(sim_dir: Path = SIM) -> bool:
    try:
        pdk.find_pdk(sim_dir)
    except (pdk.PdkNotFound, pdk.PdkConfigError):
        return False
    return True


def can_simulate(sim_dir: Path = SIM) -> bool:
    return can_find_pdk(sim_dir) and shutil.which("ngspice") is not None


def can_run_layout() -> bool:
    return importlib.util.find_spec("klayout") is not None and shutil.which("klt") is not None


def _requires(probe, gate, what: str, message: str):
    """Skip when ``probe()`` is false, or fail if REQUIRE_SIM is set.

    ``probe`` must be callable with no arguments. A bare ``@requires_pdk``
    passes the test method itself as ``probe``. Reject a required argument
    at declaration. A variadic wrapper can only be distinguished from a
    probe when unittest calls the decorator as a bound test method.
    """
    name = gate.__name__
    if not callable(probe):
        raise TypeError(f"@{name} needs a zero-argument probe")
    try:
        signature = inspect.signature(probe)
    except (TypeError, ValueError):
        pass  # Some callables have no inspectable signature. Evaluate them at test time.
    else:
        try:
            signature.bind()
        except TypeError:
            raise TypeError(
                f"@{name} needs a zero-argument probe. A bare @{name} takes the test method as its "
                f"probe, so the test body never runs: write @{name}()"
            ) from None

    def decorate(fn):
        if isinstance(fn, unittest.TestCase):
            # Bare gate: fn is the test instance and probe is the test method.
            gated_method = gate()(probe)
            return gated_method(fn)

        @functools.wraps(fn)
        def wrapper(self, *args, **kwargs):
            if not probe():
                if require_sim_enabled():
                    self.fail(f"{REQUIRE_ENV} is set but {what} is unavailable: {message}")
                raise unittest.SkipTest(message)
            return fn(self, *args, **kwargs)

        return wrapper

    return decorate


def requires_sim(can_simulate=can_simulate):
    """Decorator: skip when unable to simulate, or fail if REQUIRE_SIM is set.

    ``can_simulate`` is a zero-argument callable evaluated at call time.
    """
    return _requires(can_simulate, requires_sim, "the simulator", MESSAGE)


def requires_layout(can_run=can_run_layout):
    """Decorator: skip without the layout toolchain, or fail if REQUIRE_SIM is set."""
    return _requires(can_run, requires_layout, "the layout toolchain", LAYOUT_MESSAGE)


def requires_pdk(can_find=can_find_pdk):
    """Decorator: skip without the PDK, or fail if REQUIRE_SIM is set."""
    return _requires(can_find, requires_pdk, "the PDK", PDK_MESSAGE)
