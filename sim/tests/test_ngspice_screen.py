"""Unit-test the shared ngspice screen helpers and prove the parser reproduces the two copies it replaced."""

import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import re
import runpy
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

SIM = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM))
from harness import ngspice_screen  # noqa: E402

CLOCKS = SIM / "clock-cap-screen"
ACTIVE = SIM / "active-regulation"
COMPARE = SIM / "topology-compare"
RUNNERS = ((CLOCKS, "terminal_stress.py"), (ACTIVE, "host_pulses.py"), (ACTIVE, "cold_start.py"), (ACTIVE, "impedance.py"))
PERIODS = {"twenty_clk", "twenty_clkb"}
CURRENTS = ("idle_input_a", "loaded_input_a", "post_input_a", "standby_input_a")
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
TOOLS_NGSPICE = "/tools/ngspice"
BANNER_46 = "** ngspice-46 : Circuit level simulation program"
BANNER_47 = "** ngspice-47 : Circuit level simulation program"
NGSPICE_OUTPUT = {
    "ok": (
        "  Measurements for Transient Analysis\n"
        "\n"
        "short_name          =  1.00000e+00 at=  1.99949e-05\n"
        "a_very_long_measure_name=  2.00000e+00 at=  1.99949e-05\n"
    ),
    "step": "Error: timestep too small: 1.000000e-12 at 1.000000e-06\n",
    "fatal": "Fatal error: no such vector v(out)\n",
    "fail": "Error: incomplete or empty netlist\n",
}
MODEL_FILES = ("design.ngspice", "sm141064.ngspice", "sm141064.spice", "sm141064_mim.spice")


def fake_ngspice(folder, banner, mode="ok"):
    """A stand-in ``ngspice`` on ``PATH``: it prints ``banner`` for ``--version`` and, for ``-b``,
    records its arguments, working directory and deck beside itself before answering ``mode``."""
    folder.mkdir()
    (folder / "ngspice").write_text(
        "#!/bin/sh\n"
        'case "$1" in\n'
        f"  --version) printf '%s\\n' '{banner}';;\n"
        "  -b)\n"
        f"    printf '%s\\n' \"$@\" > '{folder}/calls'\n"
        f"    pwd > '{folder}/cwd'\n"
        f"    cat \"$2\" >> '{folder}/calls'\n"
        f"    printf '%s' '{NGSPICE_OUTPUT[mode]}'{' >&2' if mode != 'ok' else ''}\n"
        f"    exit {int(mode == 'fail')};;\n"
        "esac\n"
    )
    (folder / "ngspice").chmod(0o755)
    return folder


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


def topology_compare_parser(output, required, optional=()):
    """``topology-compare/compare.py::read_measurements`` as of c006c0b, before #101."""
    values = {}
    for key, value in re.findall(r"(?m)^([a-z][a-z0-9_]*)[ \t]*=[ \t]*([-+.Ee0-9]+)", output):
        if key in required or key in optional:
            if key in values:
                raise ValueError(f"Duplicate ngspice measurement {key}")
            values[key] = float(value)
    missing = set(required) - values.keys()
    if missing or not all(math.isfinite(v) for v in values.values()):
        raise ValueError(f"Missing or non-finite ngspice measurements: {sorted(missing)}\n{output[-700:]}")
    for key in sorted(set(optional) - values.keys()):
        values[key] = None
    for key in CURRENTS:
        if key in values:
            values[key] = -values[key]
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


def delivered(output, required, optional=frozenset()):
    """The shared parser with the sign flip ``compare.record_from_log`` applies."""
    values = ngspice_screen.read_measurements(output, required, optional)
    for key in CURRENTS:
        if key in values:
            values[key] = -values[key]
    return values


def topology_compare_samples():
    """Rows carrying the VIN-source currents, then the committed topology-compare logs."""
    currents = ROWS + (
        "idle_input_a        = -4.417190e-02 from=  6.000000e-06\n"
        "loaded_input_a      = -4.423090e-02 from=  1.000000e-05\n"
        "post_input_a        = -4.417660e-02 from=  2.000000e-05\n"
    )
    keys = REQUIRED | {"idle_input_a", "loaded_input_a"}
    cases = [
        (currents, keys, set()),
        (currents, keys, {"post_input_a", "unrelated"}),
        (currents, keys | {"post_input_a"}, set()),
        (currents.replace("-4.417190e-02", "1e400"), keys, set()),
        (currents.replace("5.5058211864e+00", "1e400"), keys, set()),
        (currents + currents, keys, set()),
    ]
    for log in sorted((COMPARE / "records/logs").glob("*.log.gz")):
        with gzip.open(log, "rt") as stream:
            output = stream.read()
        printed = set(re.findall(r"(?m)^([a-z][a-z0-9_]*)[ \t]*=", output))
        cases += [
            (output, printed, set()),
            (output, printed | {"never_printed"}, set()),
            (output + output, printed, set()),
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

    def test_shared_parser_reproduces_the_topology_compare_parser(self):
        logs = list((COMPARE / "records/logs").glob("*.log.gz"))
        self.assertTrue(logs)
        cases = topology_compare_samples()
        self.assertEqual(len(cases), 6 + 3 * len(logs))
        for index, (output, required, optional) in enumerate(cases):
            with self.subTest(sample=index):
                shared = outcome(delivered, output, required, optional)
                legacy = outcome(topology_compare_parser, output, required, optional)
                self.assertEqual(shared[0], legacy[0])
                if shared[0] == "returns":
                    self.assertEqual(shared, legacy)
        rows, keys, _ = cases[0]
        self.assertLess(ngspice_screen.read_measurements(rows, keys)["idle_input_a"], 0)
        self.assertGreater(delivered(rows, keys)["idle_input_a"], 0)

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

    def test_topology_compare_and_demo_variant_bind_the_shared_helpers(self):
        for directory, runner, names in ((COMPARE, "compare.py", ("read_measurements", "run_spice", "digest")),
                                         (ACTIVE, "demo_variant.py", ("digest",))):
            with (
                patch.object(sys, "path", [str(directory), *sys.path]),
                patch.dict(sys.modules),
            ):
                namespace = runpy.run_path(str(directory / runner))
            for name in names:
                with self.subTest(runner=runner, helper=name):
                    self.assertIs(namespace.get(name), getattr(ngspice_screen, name))
            self.assertFalse(re.search(r"(?m)^def (read_measurements|sha256)\(", (directory / runner).read_text()),
                             f"{runner} still defines a local parser or hash helper")

    def test_read_measurements_keeps_output_order_and_rejects_bad_values(self):
        read = ngspice_screen.read_measurements
        rows = (
            "  Measurements for Transient Analysis\n"
            "\n"
            "period20_a          =  8.531235e-09 at=  2.034500e-05\n"
            "period20_b          =  8.531236e-09 at=  2.034500e-05\n"
            "a_ground_min        = -9.91000e-01 at=  1.10000e-06\n"
            "a_very_long_measure_name= -1.00000e+00 at=  1.99949e-05\n"
            "b_ground_max        =  5.94500e+00 at=  1.50000e-05\n"
            "clk_ground_min      = -2.00000e-02 at=  1.20000e-06\n"
            "hold_min            =  4.76400e+00 at=  2.00010e-05\n"
            "unrelated           =  1.00000e+00 at=  1.99949e-05\n"
        )
        required = {
            "hold_min", "a_very_long_measure_name", "period20_a", "period20_b",
            "a_ground_min", "b_ground_max", "clk_ground_min",
        }
        self.assertEqual(
            list(read(rows, required).items()),
            [
                ("period20_a", 8.531235e-9),
                ("period20_b", 8.531236e-9),
                ("a_ground_min", -0.991),
                ("a_very_long_measure_name", -1.0),
                ("b_ground_max", 5.945),
                ("clk_ground_min", -0.02),
                ("hold_min", 4.764),
            ],
        )
        self.assertEqual(read("xca_pf = 1.624000e+02\n", {"xca_pf"}), {"xca_pf": 162.4})
        printed = {"before_first_pulse_v", "end_time"}
        self.assertEqual(
            read("before_first_pulse_v=  5.01614e+00\nend_time = 1.19e-4\n", printed),
            {"before_first_pulse_v": 5.01614, "end_time": 119e-6},
        )
        with self.assertRaises(ValueError) as failure:
            read(rows + rows, required)
        self.assertEqual(str(failure.exception), "Duplicate ngspice measurement period20_a")
        for output, needed, unusable in (
            (rows, required | {"release_peak"}, "['release_peak']"),
            (rows.replace("4.76400e+00", "1e400"), required, "['hold_min']"),
            ("end_time = 1.19e-4\n", printed, "['before_first_pulse_v']"),
        ):
            with self.subTest(unusable=unusable):
                with self.assertRaises(ValueError) as failure:
                    read(output, needed)
                self.assertIn(f"Missing or non-finite ngspice measurements {unusable}", str(failure.exception))

    def test_read_measurements_fills_absent_optional_keys_with_none(self):
        read = ngspice_screen.read_measurements
        periods = {"twenty_clk", "twenty_clkb"}
        rows = (
            "end_time = 2.4000000000e-05\n"
            "before_out_min       =  4.97370e+00 at=  1.92000e-06\n"
            "twenty_clk           =  1.9999900000e-08\n"
            "twenty_clkb          =  2.0000100000e-08\n"
            "pair0_min = -3.30010e+00\n"
            "pair0_max =  3.30010e+00\n"
        )
        required = {"end_time", "before_out_min", "pair0_min"}
        self.assertEqual(
            list(read(rows, required, periods).items()),
            [
                ("end_time", 24e-6),
                ("before_out_min", 4.9737),
                ("twenty_clk", 1.99999e-8),
                ("twenty_clkb", 2.00001e-8),
                ("pair0_min", -3.3001),
            ],
        )
        self.assertEqual(
            list(read("end_time = 2.4000000000e-05\n", {"end_time"}, periods).items()),
            [
                ("end_time", 24e-6),
                ("twenty_clk", None),
                ("twenty_clkb", None),
            ],
        )
        with self.assertRaises(ValueError) as failure:
            read(rows, required | {"all_out_max"}, periods)
        self.assertIn("Missing or non-finite ngspice measurements ['all_out_max']", str(failure.exception))
        with self.assertRaises(ValueError) as failure:
            read(rows + "twenty_clk           =  2.1e-08\n", required, periods)
        self.assertEqual(str(failure.exception), "Duplicate ngspice measurement twenty_clk")
        with self.assertRaises(ValueError) as failure:
            read(rows.replace("1.9999900000e-08", "1e400"), required, periods)
        self.assertIn("Missing or non-finite ngspice measurements ['twenty_clk']", str(failure.exception))

    def test_run_spice_passes_the_deck_to_ngspice_and_rejects_failed_runs(self):
        lines = ["* measurement format probe", ".meas tran short_name max v(1)", ".end"]
        deck = "\n".join(lines) + "\n"
        with tempfile.TemporaryDirectory() as temp:
            for index, mode in enumerate(("ok", "step", "fatal", "fail")):
                with self.subTest(mode=mode):
                    root = Path(temp) / str(index)
                    root.mkdir()
                    tools = fake_ngspice(root / "bin", BANNER_46, mode)
                    folder = root / "work"
                    folder.mkdir()
                    with patch.dict(os.environ, {"PATH": f"{tools}{os.pathsep}{os.environ['PATH']}"}):
                        if mode == "ok":
                            output = ngspice_screen.run_spice(deck, folder, "ngspice", label="probe deck")
                            self.assertEqual(
                                ngspice_screen.read_measurements(output, {"short_name", "a_very_long_measure_name"}),
                                {"short_name": 1.0, "a_very_long_measure_name": 2.0},
                            )
                        else:
                            with self.assertRaises(ValueError) as failure:
                                ngspice_screen.run_spice(deck, folder, "ngspice", label="probe deck")
                            self.assertIn("Incomplete probe deck", str(failure.exception))
                            self.assertIn(NGSPICE_OUTPUT[mode].strip(), str(failure.exception))
                    self.assertEqual((folder / "bench.cir").read_text(), deck)
                    self.assertEqual(Path((tools / "cwd").read_text().strip()), folder.resolve())
                    calls = (tools / "calls").read_text().split("\n")
                    self.assertEqual(calls[0], "-b")
                    self.assertEqual(calls[1], "bench.cir")
                    self.assertEqual(calls[2:], [*lines, ""])

    def test_run_spice_forwards_env_to_ngspice(self):
        run = Mock(return_value=Mock(returncode=0, stdout="", stderr=""))
        with tempfile.TemporaryDirectory() as temp, patch.object(ngspice_screen.subprocess, "run", run):
            folder = Path(temp)
            ngspice_screen.run_spice(".end\n", folder, "ngspice")
            ngspice_screen.run_spice(".end\n", folder, "ngspice", env={"PDK_ROOT": "/pinned"})
        self.assertEqual([call.kwargs.get("env") for call in run.call_args_list],
                         [None, {"PDK_ROOT": "/pinned"}])

    def test_preflight_rejects_bad_arguments_before_looking_up_the_pdk(self):
        preflight, parser = ngspice_screen.preflight, Mock()
        pinned = dict.fromkeys(MODEL_FILES)
        parser.error.side_effect = SystemExit
        with (
            patch("shutil.which", return_value=TOOLS_NGSPICE),
            patch("subprocess.check_output", return_value=BANNER_46) as version,
            patch.object(ngspice_screen.pdk, "find_pdk") as find_pdk,
            self.assertRaises(SystemExit),
        ):
            preflight(parser, 0, pinned)
        find_pdk.assert_not_called()
        version.assert_not_called()
        parser.error.assert_called_once_with("--jobs must be positive")
        for which, banner in ((None, BANNER_46), (TOOLS_NGSPICE, BANNER_47)):
            with self.subTest(which=which, banner=banner):
                parser.reset_mock()
                with (
                    patch("shutil.which", return_value=which),
                    patch("subprocess.check_output", return_value=banner) as version,
                    patch.object(ngspice_screen.pdk, "find_pdk") as find_pdk,
                    self.assertRaises(SystemExit),
                ):
                    preflight(parser, 1, pinned)
                find_pdk.assert_not_called()
                parser.error.assert_called_once_with("Install ngspice 46 on PATH")
                self.assertEqual(version.call_count, int(which is not None))

    def test_preflight_pins_ngspice_46_and_the_model_hashes(self):
        preflight, parser = ngspice_screen.preflight, Mock()
        parser.error.side_effect = SystemExit
        with tempfile.TemporaryDirectory() as temp:
            models = Path(temp)
            hashes = {}
            for name in MODEL_FILES:
                (models / name).write_text(name)
                hashes[name] = hashlib.sha256((models / name).read_bytes()).hexdigest()
            install = Mock(model_lib=models / "sm141064.ngspice")
            with (
                patch.object(ngspice_screen.pdk, "find_pdk", return_value=install),
                patch("shutil.which", return_value=TOOLS_NGSPICE),
                patch("subprocess.check_output", return_value=BANNER_46),
            ):
                self.assertEqual(preflight(parser, 2, hashes), (models, TOOLS_NGSPICE))
                (models / sorted(hashes)[0]).write_text("drifted")
                with self.assertRaises(SystemExit):
                    preflight(parser, 1, hashes)
                parser.error.assert_called_once_with("The installed GF180 models differ from open_pdks f6eeac7d")


if __name__ == "__main__":
    unittest.main()
