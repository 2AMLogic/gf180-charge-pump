"""Prove the shared ngspice screen helpers reproduce the two copies they replaced."""

import gzip
import json
import math
from pathlib import Path
import re
import runpy
import sys
import unittest
from unittest.mock import patch

SIM = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM))
from harness import ngspice_screen  # noqa: E402

CLOCKS = SIM / "clock-cap-screen"
ACTIVE = SIM / "active-regulation"
RUNNERS = ((CLOCKS, "terminal_stress.py"), (ACTIVE, "host_pulses.py"), (ACTIVE, "cold_start.py"), (ACTIVE, "impedance.py"))
PERIODS = {"twenty_clk", "twenty_clkb"}
ROWS = (
    "  Measurements for Transient Analysis\n"
    "\n"
    "period20_a          =  8.531235e-09 at=  2.034500e-05\n"
    "a_ground_min        = -9.91000e-01 at=  1.10000e-06\n"
    "before_first_pulse_v=  5.01614e+00\n"
    "twenty_clk           =  1.9999900000e-08\n"
    "pair0_min = -7.354191973e-01\n"
    "pair0_max = 5.5058211864e+00\n"
    "unrelated           =  1.00000e+00 at=  1.99949e-05\n"
    "end_time = 1.1900000000e-04\n"
)
REQUIRED = {
    "period20_a", "a_ground_min", "before_first_pulse_v", "pair0_min", "pair0_max", "end_time",
}


def clock_cap_screen_parser(output, required):
    """``clock-cap-screen/screen.py::read_measurements`` as of d4a0676, before #87."""
    values = {}
    for key, value in re.findall(r"(?m)^([a-z_0-9]+)[ \t]*=[ \t]*([-+0-9.eE]+)", output):
        if key in required:
            if key in values:
                raise ValueError(f"Duplicate ngspice measurement {key}")
            values[key] = float(value)
    unusable = sorted(required - values.keys()) + sorted(
        key for key, value in values.items() if not math.isfinite(value)
    )
    if unusable:
        raise ValueError(f"Missing or non-finite ngspice measurements {unusable}:\n{output[-700:]}")
    return values


def active_regulation_parser(output, required, optional=frozenset()):
    """``active-regulation/screen.py::read_measurements`` as of d4a0676, before #87."""
    values = {}
    for key, value in re.findall(
        r"(?m)^([a-z][a-z0-9_]*)[ \t]*=[ \t]*([-+.Ee0-9]+)", output
    ):
        if key in required or key in optional:
            if key in values:
                raise ValueError(f"Duplicate ngspice measurement {key}")
            values[key] = float(value)
    missing = required - values.keys()
    if missing or not all(math.isfinite(v) for v in values.values()):
        raise ValueError(
            f"Missing or nonfinite ngspice measurements: {sorted(missing)}\n"
            f"{output[-700:]}"
        )
    for key in sorted(optional - values.keys()):
        values[key] = None
    return values


def outcome(parse, *args):
    """A parser's result: its items in output order, or the text of its ValueError."""
    try:
        return "returns", list(parse(*args).items())
    except ValueError as exc:
        return "raises", str(exc)


def samples():
    """Synthetic rows in both screens' formats, then the committed ngspice 46 logs."""
    every = REQUIRED | PERIODS | {"unrelated"}
    twenty = "twenty_clk           =  1.9999900000e-08\n"
    cases = [
        (ROWS, REQUIRED, set()),
        (ROWS, every, set()),
        (ROWS, REQUIRED | {"release_peak"}, set()),
        ("", REQUIRED, set()),
        (ROWS + ROWS, REQUIRED, set()),
        (ROWS.replace("5.5058211864e+00", "1e400"), REQUIRED, set()),
        (ROWS.replace("-9.91000e-01", "-1e400"), REQUIRED, set()),
        (ROWS, dict.fromkeys(every).keys(), set()),
        ("\n".join(reversed(ROWS.splitlines())) + "\n", every, set()),
        (ROWS, REQUIRED, PERIODS),
        (ROWS.replace(twenty, ""), REQUIRED, PERIODS),
        (ROWS, REQUIRED, PERIODS | {"unrelated"}),
        (ROWS + ROWS, REQUIRED, PERIODS),
        (ROWS.replace("1.9999900000e-08", "1e400"), REQUIRED, PERIODS),
        (ROWS.replace(twenty, ""), REQUIRED | {"twenty_clkb"}, PERIODS),
    ]
    for log in sorted((ACTIVE / "records/host-pulses").glob("*.log.gz")):
        with gzip.open(log, "rt") as stream:
            output = stream.read()
        printed = set(re.findall(r"(?m)^([a-z][a-z0-9_]*)[ \t]*=", output))
        even = {key for key in printed if key.startswith("pair") and int(key[4:].split("_")[0]) % 2 == 0}
        cases += [
            (output, printed, set()),
            (output, printed | {"never_printed"}, set()),
            (output + output, printed, set()),
            (output, printed - even, even),
            (output, printed, PERIODS),
            (output, printed - even, even | PERIODS),
        ]
    return cases


def keys_read_today():
    """Every measurement key the two screens' decks ask ngspice for."""
    keys = {"full_t", "release_peak", "hold_min", "xunit_pf", "operating_v"}
    for directory in (CLOCKS, ACTIVE):
        for path in directory.glob("records/*.json"):
            for row in json.loads(path.read_text()).get("records", []):
                if isinstance(row.get("measurements"), dict):
                    keys.update(row["measurements"])
                keys.update(name + "_pf" for name in row.get("capacitance_pf", {}))
                for pair in row.get("terminal_extrema_v", {}):
                    keys.update(f"t_{pair.replace('-', '_')}_{op}" for op in ("lo", "hi"))
    clock = runpy.run_path(str(CLOCKS / "screen.py"))
    regulation = runpy.run_path(str(ACTIVE / "screen.py"))
    keys.update(clock["measures"](True, 2.8))
    keys.update(clock["measures"](False, 2.8))
    keys.update(f"steady_{name}_{op}" for name in ("body1", "body2", "driver") for op in ("min", "max"))
    keys.update(f"z_{int(f)}" for f in regulation["FREQ_HZ"])
    return keys


class NgspiceScreen(unittest.TestCase):
    def test_shared_parser_reproduces_the_clock_cap_screen_parser(self):
        read = ngspice_screen.read_measurements
        for index, (output, required, optional) in enumerate(samples()):
            if not optional:
                with self.subTest(sample=index):
                    self.assertEqual(
                        outcome(read, output, required),
                        outcome(clock_cap_screen_parser, output, required),
                    )

    def test_shared_parser_reproduces_the_active_regulation_parser(self):
        read = ngspice_screen.read_measurements
        for index, (output, required, optional) in enumerate(samples()):
            with self.subTest(sample=index):
                shared = outcome(read, output, required, optional)
                legacy = outcome(active_regulation_parser, output, required, optional)
                self.assertEqual(shared[0], legacy[0])
                if shared[0] == "returns":
                    self.assertEqual(shared, legacy)

    def test_every_key_both_screens_read_is_accepted(self):
        keys = keys_read_today()
        self.assertGreater(len(keys), 100)
        output = "".join(f"{key} = 1.0\n" for key in sorted(keys))
        self.assertEqual(list(ngspice_screen.read_measurements(output, keys)), sorted(keys))

    def test_both_screens_and_their_runners_bind_the_shared_helpers(self):
        for name in ("preflight", "run_spice", "read_measurements"):
            for directory in (CLOCKS, ACTIVE):
                with self.subTest(screen=directory.name, helper=name):
                    screen = runpy.run_path(str(directory / "screen.py"))
                    self.assertIs(screen[name], getattr(ngspice_screen, name))
                    self.assertNotRegex((directory / "screen.py").read_text(), rf"(?m)^def {name}\(")
                    self.assertEqual(ngspice_screen.SIM, screen["HERE"].parent)
            for directory, runner in RUNNERS:
                with self.subTest(runner=runner, helper=name):
                    with (
                        patch.object(sys, "path", [str(directory), *sys.path]),
                        patch.dict(sys.modules),
                    ):
                        sys.modules.pop("screen", None)
                        namespace = runpy.run_path(str(directory / runner))
                    bound = namespace[name] if name in namespace else getattr(namespace["screen"], name)
                    self.assertIs(bound, getattr(ngspice_screen, name))


if __name__ == "__main__":
    unittest.main()
