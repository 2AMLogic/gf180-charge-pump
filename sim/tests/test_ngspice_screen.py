"""Test the shared ngspice helpers and their use by the simulation screens.

Exercise measurement parsing, simulator invocation and deck-list handling
directly, and verify that the screen scripts bind the shared helpers.
"""

import contextlib
import gzip
import hashlib
import importlib
from itertools import product
import json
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
from harness import ngspice_screen, pdk  # noqa: E402

CLOCKS = SIM / "clock-cap-screen"
ACTIVE = SIM / "active-regulation"
COMPARE = SIM / "topology-compare"
HV = SIM / "hv-variant"
LATER = ACTIVE / "records/reverse-pnp"
LATER_LOGS = LATER / "logs"
COMPARE_LOGS = COMPARE / "records/logs"
ROUTED = SIM.parent / "layout/hv/probes/routed-corners"
WELL = SIM / "hv-variant/experiments/well-bias"
RUNNERS = ((CLOCKS, "terminal_stress.py"), (ACTIVE, "host_pulses.py"), (ACTIVE, "cold_start.py"), (ACTIVE, "impedance.py"))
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
PIN = "open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
MODEL_SHA = {name: hashlib.sha256(name.encode()).hexdigest() for name in MODEL_FILES}
#: The deck-list helpers each batch script binds: ``batch.py`` renders and collects through the
#: paired wrappers, ``compare.py`` keeps its own collect and still calls the pieces directly.
DECK_LIST_HELPERS = {
    "batch.py": ("pdk_pin", "load_deck_report", "fleet_environment", "FLEET_MODELS", "render_deck_request",
                 "collect_unit_provenance", "single_fleet_engine"),
    "compare.py": ("pdk_pin", "write_deck_request", "load_deck_report", "archive_unit_log", "fleet_environment"),
}
LOCAL_COPIES = r'(?m)^(class Point|MODEL_SHA = |MODELS = f"|SENTINELS = |SENTINEL_POINTS = |@dataclass)|replace\("/", "_"\)'
PER_UNIT_COPIES = r"(?m)^def _?max_metric\(|= -measurements\[|incomplete transient|TemporaryDirectory\(\) as tmp"


def fake_pdk(folder, variant="gf180mcuD", version=PIN, files=MODEL_FILES):
    """An install whose SOURCES first line is ``version`` and whose model files each hold their own name."""
    root = folder / variant
    models = root / "libs.tech/ngspice"
    models.mkdir(parents=True)
    (root / "SOURCES").write_text(version + "\n")
    for name in files:
        (models / name).write_text(name)
    return pdk.Pdk(name="gf180", path=root, variant=variant, source="test",
                   model_lib_rel="libs.tech/ngspice/sm141064.ngspice")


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


@contextlib.contextmanager
def script_context(path):
    """Run the script at ``path`` as its CLI does: its own folder first on ``sys.path`` and no sibling cached.

    The screen folders are hyphenated, so their runners are loaded with ``runpy.run_path`` instead of
    imported, and both ``clock-cap-screen`` and ``active-regulation`` hold a ``screen.py`` their siblings
    import by name. Dropping every sibling stem from ``sys.modules`` first makes each such import resolve
    from ``path.parent``, whichever screen an earlier load left cached; ``patch`` then puts ``sys.path`` and
    ``sys.modules`` back on exit, so nothing the load imported outlives the ``with``.
    """
    path = Path(path).resolve()
    with (
        patch.dict(sys.modules),
        patch.object(sys, "path", [str(path.parent), *sys.path]),
    ):
        for stem in {p.stem for p in path.parent.glob("*.py")}:
            sys.modules.pop(stem, None)
        yield runpy.run_path(str(path))


def load_script(path):
    """The namespace of the script at ``path``, read out once :func:`script_context` has put the interpreter back."""
    with script_context(path) as namespace:
        return namespace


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
    clock = load_script(CLOCKS / "screen.py")
    regulation = load_script(ACTIVE / "screen.py")
    keys.update(clock["measures"](True, 2.8))
    keys.update(clock["measures"](False, 2.8))
    keys.update(f"steady_{name}_{op}" for name in ("body1", "body2", "driver") for op in ("min", "max"))
    keys.update(f"z_{int(f)}" for f in regulation["FREQ_HZ"])
    return keys


class NgspiceScreen(unittest.TestCase):
    def test_every_key_both_screens_read_is_accepted(self):
        keys = keys_read_today()
        self.assertGreater(len(keys), 100)
        output = "".join(f"{key} = 1.0\n" for key in sorted(keys))
        self.assertEqual(list(ngspice_screen.read_measurements(output, keys)), sorted(keys))

    def test_both_screens_and_their_runners_bind_the_shared_helpers(self):
        for name in ("preflight", "run_spice", "read_measurements"):
            for directory in (CLOCKS, ACTIVE):
                with self.subTest(screen=directory.name, helper=name):
                    screen = load_script(directory / "screen.py")
                    self.assertIs(screen[name], getattr(ngspice_screen, name))
                    self.assertNotRegex((directory / "screen.py").read_text(), rf"(?m)^def {name}\(")
                    self.assertEqual(ngspice_screen.SIM, screen["HERE"].parent)
            for directory, runner in RUNNERS:
                with self.subTest(runner=runner, helper=name):
                    namespace = load_script(directory / runner)
                    bound = namespace[name] if name in namespace else getattr(namespace["screen"], name)
                    self.assertIs(bound, getattr(ngspice_screen, name))

    def test_topology_compare_and_demo_variant_bind_the_shared_helpers(self):
        for directory, runner, names in ((COMPARE, "compare.py", ("read_measurements", "digest")),
                                         (ACTIVE, "demo_variant.py", ("digest",))):
            namespace = load_script(directory / runner)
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
        expected = [("before_first_pulse_v", 5.01614), ("end_time", 119e-6)]
        printed = dict(reversed(expected)).keys()
        output = "before_first_pulse_v=  5.01614e+00\nend_time = 1.19e-4\n"
        self.assertEqual(list(read(output, printed).items()), expected)
        with self.assertRaises(ValueError) as failure:
            read(rows + rows, required)
        self.assertEqual(str(failure.exception), "Duplicate ngspice measurement period20_a")
        for output, needed, unusable in (
            ("", printed, "['before_first_pulse_v', 'end_time']"),
            (rows, required | {"release_peak"}, "['release_peak']"),
            (rows.replace("4.76400e+00", "1e400"), required, "['hold_min']"),
            (rows.replace("-9.91000e-01", "-1e400"), required, "['a_ground_min']"),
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


class CornerVocabulary(unittest.TestCase):
    """The 6-axis corner, model pin and deck header every screen shares, defined once."""

    def test_model_sha_is_what_every_committed_record_carries(self):
        self.assertEqual(set(ngspice_screen.MODEL_SHA), set(MODEL_FILES))
        for path, where in ((CLOCKS / "records/capacitance.json", ()),
                            (ACTIVE / "records/standby.json", ()),
                            (LATER / "pvt.json", ()),
                            (COMPARE / "records/comparison.json", ("inputs",))):
            carried = json.loads(path.read_text())
            for key in where:
                carried = carried[key]
            with self.subTest(record=str(path.relative_to(SIM))):
                self.assertEqual(carried["model_sha256"], ngspice_screen.MODEL_SHA)

    def test_fleet_models_is_the_pinned_library_under_the_runner_pdk_root(self):
        self.assertEqual(ngspice_screen.FLEET_MODELS, f"$PDK_ROOT/{ngspice_screen.PDK_VARIANT}/{ngspice_screen.NGSPICE_LIB}")
        self.assertEqual(ngspice_screen.FLEET_MODELS, "$PDK_ROOT/gf180mcuD/libs.tech/ngspice")

    def test_point_key_spells_the_input_one_way_and_round_trips(self):
        for vin, spelled in ((2.97, "2.97"), (3.30, "3.3"), (3.63, "3.63"), (8.0, "8"), (10.0, "10"), (8.5, "8.5")):
            with self.subTest(vin=vin):
                point = ngspice_screen.Point("ff", "ss", "ff", "ff", -40, vin)
                self.assertEqual(point.key(), f"ff/ss/ff/ff/-40C/{spelled}V")
                self.assertEqual(ngspice_screen.Point.parse(point.key()), point)
        self.assertEqual(ngspice_screen.Point.parse("ss/ff/ss/ss/125C/2.97V"),
                         ngspice_screen.Point("ss", "ff", "ss", "ss", 125, 2.97))

    def test_point_sections_and_slug_name_the_corner_for_a_deck_and_a_path(self):
        point = ngspice_screen.Point("fs", "ff", "typical", "typical", 125, 3.63)
        self.assertEqual(point.sections(), ("fs", "mimcap_ff", "res_typical", "bjt_typical"))
        self.assertEqual(point.slug(), "fs_ff_typical_typical_125C_3.63V")
        self.assertEqual(point.slug("ramp", "0.1ns"), "fs_ff_typical_typical_125C_3.63V_ramp_0.1ns")
        self.assertEqual(ngspice_screen.Point("t", "t", "t", "t", 25, 8.0).slug(), "t_t_t_t_25C_8V")

    def test_s9_points_is_the_135_corner_grid_in_canonical_order(self):
        points = list(ngspice_screen.s9_points())
        self.assertEqual(len(points), 135)
        self.assertEqual(len({p.key() for p in points}), 135)
        self.assertEqual(points[0], ngspice_screen.Point("typical", "typical", "typical", "typical", -40, 2.97))
        self.assertEqual(points[1], ngspice_screen.Point("typical", "typical", "typical", "typical", -40, 3.30))
        self.assertEqual(points[-1], ngspice_screen.Point("sf", "ss", "typical", "typical", 125, 3.63))
        for point in points:
            passive = point.mos if point.mos in ("ff", "ss") else "typical"
            self.assertEqual((point.res, point.bjt), (passive, passive), point.key())
        self.assertEqual([(p.mos, p.mim, p.temp, p.vin) for p in points],
                         [c for c in product(ngspice_screen.MOS, ngspice_screen.MIM, ngspice_screen.TEMPS, ngspice_screen.VINS)])

    def test_sentinels_are_the_five_named_corners_the_records_key(self):
        self.assertEqual(list(ngspice_screen.SENTINELS), ["nominal", "low_line", "release", "high_cold", "high_hot"])
        self.assertEqual({name: point.key() for name, point in ngspice_screen.SENTINEL_POINTS.items()}, {
            "nominal": "typical/typical/typical/typical/25C/3.3V", "low_line": "ss/ff/ss/ss/125C/2.97V",
            "release": "ss/ss/ss/ss/25C/2.97V", "high_cold": "ff/ff/ff/ff/-40C/3.63V",
            "high_hot": "sf/ss/typical/typical/125C/3.63V",
        })
        self.assertEqual(json.loads((COMPARE / "records/comparison.json").read_text())["sentinels"],
                         {name: point.key() for name, point in ngspice_screen.SENTINEL_POINTS.items()})

    def test_corner_header_selects_the_points_sections_with_and_without_params(self):
        point = ngspice_screen.Point("ss", "ff", "ss", "ss", 125, 2.97)
        fleet = "$PDK_ROOT/gf180mcuD/libs.tech/ngspice"
        self.assertEqual(ngspice_screen.corner_header("* topology comparison: x", point), [
            "* topology comparison: x",
            f'.include "{fleet}/design.ngspice"',
            f'.lib "{fleet}/sm141064.ngspice" ss',
            f'.lib "{fleet}/sm141064.ngspice" mimcap_ff',
            f'.lib "{fleet}/sm141064.ngspice" res_ss',
            f'.lib "{fleet}/sm141064.ngspice" bjt_ss',
            ".temp 125",
            ".options method=gear maxord=2",
        ])
        self.assertEqual(ngspice_screen.corner_header("* t", point, "/models", params=("input_v=2.97", "wire_c=5f")), [
            "* t",
            '.include "/models/design.ngspice"',
            '.lib "/models/sm141064.ngspice" ss',
            '.lib "/models/sm141064.ngspice" mimcap_ff',
            '.lib "/models/sm141064.ngspice" res_ss',
            '.lib "/models/sm141064.ngspice" bjt_ss',
            ".temp 125",
            ".param input_v=2.97 wire_c=5f",
            ".options method=gear maxord=2",
        ])
        self.assertEqual(ngspice_screen.corner_header("* t", point)[2:-2],
                         [f'.lib "{fleet}/sm141064.ngspice" {section}' for section in point.sections()])

    def test_screens_bind_the_shared_corner_vocabulary(self):
        runners = {runner: load_script(ACTIVE / runner)
                   for runner in ("screen.py", "standby.py", "cold_start.py", "batch.py")}
        compare = load_script(COMPARE / "compare.py")
        clock = load_script(CLOCKS / "screen.py")
        shared = ngspice_screen
        for name in ("MODEL_SHA", "MOS", "MIM", "TEMPS", "VINS", "Point", "corner_header"):
            self.assertIs(runners["screen.py"][name], getattr(shared, name), name)
        for name in ("MODEL_SHA", "Point", "SENTINELS", "corner_header"):
            self.assertIs(compare[name], getattr(shared, name), name)
        self.assertIs(clock["MODEL_SHA"], shared.MODEL_SHA)
        standby, cold, batch = runners["standby.py"], runners["cold_start.py"], runners["batch.py"]
        for name in ("Point", "SENTINEL_POINTS", "corner_header", "render_deck_request",
                     "collect_unit_provenance", "single_fleet_engine", "s9_points"):
            self.assertIs(standby[name], getattr(shared, name), name)
        self.assertIs(standby["MODELS"], shared.FLEET_MODELS)
        self.assertIs(batch["MODELS"], shared.FLEET_MODELS)
        self.assertIs(cold["SENTINEL_POINTS"], shared.SENTINEL_POINTS)
        self.assertIs(cold["Point"], shared.Point)
        self.assertIs(cold["s9_points"], shared.s9_points)

    def test_the_two_former_point_classes_are_now_one_and_agree_on_the_committed_supplies(self):
        regulation = load_script(ACTIVE / "screen.py")
        compare = load_script(COMPARE / "compare.py")
        self.assertIs(regulation["Point"], compare["Point"])
        for vin in (2.97, 3.30, 3.63):
            self.assertEqual(regulation["Point"]("t", "t", "t", "t", 25, vin).key(),
                             compare["Point"]("t", "t", "t", "t", 25, vin).key())

    def test_the_pilot_and_the_standby_grid_derive_from_the_shared_tables(self):
        standby = load_script(ACTIVE / "standby.py")
        cold = load_script(ACTIVE / "cold_start.py")
        self.assertEqual(cold["PILOT"], tuple(ngspice_screen.SENTINEL_POINTS[name]
                                              for name in ("nominal", "low_line", "release")))
        self.assertEqual([p.key() for p in standby["points"]()], [p.key() for p in ngspice_screen.s9_points()])
        self.assertEqual(standby["NOMINAL"], ngspice_screen.SENTINEL_POINTS["nominal"])
        for step_ns, tail in ((standby["STEP_NS"], ""), (standby["REFINED_NS"], "_0.1ns")):
            point = ngspice_screen.SENTINEL_POINTS["low_line"]
            self.assertEqual(standby["slug"](point, step_ns), f"ss_ff_ss_ss_125C_2.97V{tail}")

    def test_each_screen_header_delegates_to_the_shared_corner_header(self):
        for path in (ACTIVE / "screen.py", ACTIVE / "standby.py", COMPARE / "compare.py"):
            with self.subTest(screen=str(path.relative_to(SIM))):
                self.assertNotRegex(path.read_text(), r'\.lib "|\.options method=gear|\.include "[^"]*design\.ngspice"')
        for path in (CLOCKS / "screen.py", ACTIVE / "screen.py", ACTIVE / "cold_start.py", ACTIVE / "host_pulses.py",
                     ACTIVE / "batch.py", ACTIVE / "standby.py", COMPARE / "compare.py"):
            with self.subTest(screen=str(path.relative_to(SIM))):
                self.assertNotRegex(path.read_text(), LOCAL_COPIES)


class DeckList(unittest.TestCase):
    """The ``klt sim`` deck-list helpers ``active-regulation/batch.py`` and ``topology-compare/compare.py`` share."""

    def test_pdk_pin_is_the_committed_open_pdks_line(self):
        self.assertRegex(ngspice_screen.pdk_pin(), r"open_pdks [0-9a-f]{40}")
        self.assertEqual(ngspice_screen.pdk_pin(), ngspice_screen.toolchain.load_pins()["pdk_version"])

    def test_verify_pdk_returns_the_pinned_install_and_names_each_drift(self):
        with tempfile.TemporaryDirectory() as temp:
            pinned = fake_pdk(Path(temp) / "pinned")
            other_variant = fake_pdk(Path(temp) / "other_variant", variant="gf180mcuC")
            other_revision = fake_pdk(Path(temp) / "other_revision", version="open_pdks " + "0" * 40)
            edited = fake_pdk(Path(temp) / "edited")
            (edited.model_lib.parent / "sm141064_mim.spice").write_text("edited")
            pins = {"pdk_version": PIN}
            with (patch.object(ngspice_screen.pdk, "find_pdk", return_value=pinned) as find,
                  patch.object(ngspice_screen.toolchain, "load_pins", return_value=pins)):
                self.assertIs(ngspice_screen.verify_pdk(MODEL_SHA), pinned)
                for install, message in (
                    (other_variant, "expected gf180mcuD at the pinned open_pdks revision, "
                                    f"found {other_variant.provenance()}"),
                    (other_revision, "expected gf180mcuD at the pinned open_pdks revision, "
                                     f"found {other_revision.provenance()}"),
                    (edited, "GF180D model hashes differ from the pinned models"),
                ):
                    with self.subTest(install=install.path):
                        find.return_value = install
                        with self.assertRaises(RuntimeError) as failure:
                            ngspice_screen.verify_pdk(MODEL_SHA)
                        self.assertEqual(str(failure.exception), message)

    def test_write_deck_request_writes_the_decks_and_the_request(self):
        decks = [{"id": "a", "text": "* a\n", "inputs": [], "outputs": ["trace.txt"], "timeout_s": 3000},
                 {"id": "b", "text": "* b\n", "inputs": ["decks/charge_pump.spice"], "outputs": [],
                  "timeout_s": 9000}]
        with tempfile.TemporaryDirectory() as temp:
            request = ngspice_screen.write_deck_request(temp, decks, timeout_s=3000, job_timeout_s=3400,
                                                        max_concurrent_jobs=3)
            self.assertEqual(request, {
                "backend": "batch", "engine": "ngspice", "models": {"pdk": "gf180mcuD"},
                "decks": [{"id": "a", "deck": "decks/a.cir", "inputs": [], "outputs": ["trace.txt"],
                           "timeout_s": 3000},
                          {"id": "b", "deck": "decks/b.cir", "inputs": ["decks/charge_pump.spice"],
                           "outputs": [], "timeout_s": 9000}],
                "options": {"max_workers": 4, "timeout_s": 3000},
                "batch": {"job_timeout_s": 3400, "capacity_wait_s": 600, "max_units_per_job": 4,
                          "max_concurrent_jobs": 3},
            })
            self.assertEqual((Path(temp) / "request.json").read_text(), json.dumps(request, indent=2) + "\n")
            self.assertEqual({path.name: path.read_text() for path in (Path(temp) / "decks").iterdir()},
                             {"a.cir": "* a\n", "b.cir": "* b\n"})
            tuned = ngspice_screen.write_deck_request(temp, decks, timeout_s=1, job_timeout_s=2,
                                                      max_concurrent_jobs=3, max_workers=5, max_units_per_job=6,
                                                      capacity_wait_s=7, interrupted_grace_s=180)
            self.assertEqual(tuned["options"], {"max_workers": 5, "timeout_s": 1})
            self.assertEqual(tuned["batch"], {"job_timeout_s": 2, "capacity_wait_s": 7, "max_units_per_job": 6,
                                              "max_concurrent_jobs": 3, "interrupted_grace_s": 180})
            self.assertEqual(tuned["decks"], request["decks"])
            self.assertEqual((Path(temp) / "request.json").read_text(), json.dumps(tuned, indent=2) + "\n")

    def test_write_deck_request_refuses_a_job_bound_above_the_fleet_ceiling_before_writing_anything(self):
        decks = [{"id": "a", "text": "* a\n", "inputs": [], "outputs": [], "timeout_s": 3000}]
        ceiling = ngspice_screen.FLEET_JOB_CEILING_S
        self.assertEqual(ceiling, 3600)
        with tempfile.TemporaryDirectory() as temp:
            destination = Path(temp) / "refused"
            for bound in (ceiling + 1, 4000, 9400):
                with self.subTest(job_timeout_s=bound):
                    with self.assertRaises(ValueError) as failure:
                        ngspice_screen.write_deck_request(destination, decks, timeout_s=3000, job_timeout_s=bound,
                                                          max_concurrent_jobs=3)
                    self.assertEqual(str(failure.exception),
                                     f"batch.job_timeout_s {bound:g}s exceeds the fleet's whole-job ceiling of "
                                     f"{ceiling:g}s")
            self.assertFalse(destination.exists())
            request = ngspice_screen.write_deck_request(temp, decks, timeout_s=3600, job_timeout_s=ceiling,
                                                        max_concurrent_jobs=3, max_units_per_job=1,
                                                        interrupted_grace_s=180)
            self.assertEqual(request["batch"], {"job_timeout_s": ceiling, "capacity_wait_s": 600,
                                                "max_units_per_job": 1, "max_concurrent_jobs": 3,
                                                "interrupted_grace_s": 180})

    def test_routed_bench_writes_one_fleet_request_holding_both_of_its_batch_settings(self):
        """The routed bench's only ``request.json`` write carries its own unit limit and grace period."""
        # A cached topology-compare/compare.py would mask the bench's hv-variant/compare.py.
        with patch.dict(sys.modules):
            sys.modules.pop("compare", None)
            bench = load_script(ROUTED / "bench.py")
        writes, plain = [], Path.write_text

        def spy(self, data, *args, **kwargs):
            if self.name == "request.json":
                writes.append(json.loads(data))
            return plain(self, data, *args, **kwargs)

        with (tempfile.TemporaryDirectory() as temp,
              patch.object(ngspice_screen, "verify_pdk"),
              patch.object(Path, "write_text", spy)):
            bench["render"](Path(temp))
            written = (Path(temp) / "request.json").read_text()
        self.assertEqual([request["batch"] for request in writes], [{
            "job_timeout_s": 3600, "capacity_wait_s": 600, "max_units_per_job": 1,
            "max_concurrent_jobs": 3, "interrupted_grace_s": 180}])
        self.assertEqual(written, json.dumps(writes[0], indent=2) + "\n")

    def test_well_bias_bench_writes_one_fleet_request_in_each_mode_holding_both_of_its_batch_settings(self):
        """Each well-bias mode's CLI writes ``request.json`` once, carrying its unit limit and grace period.

        A cached topology-compare/compare.py would mask the bench's hv-variant/compare.py.
        """
        writes, plain, ids = [], Path.write_text, {}

        def spy(self, data, *args, **kwargs):
            if self.name == "request.json":
                writes.append(json.loads(data))
            return plain(self, data, *args, **kwargs)

        for circuit in ("schematic", "native", "routed"):
            writes.clear()
            with (self.subTest(circuit=circuit), tempfile.TemporaryDirectory() as temp,
                  patch.object(ngspice_screen, "verify_pdk"),
                  patch.object(Path, "write_text", spy),
                  patch.object(sys, "argv", ["bench.py", "--circuit", circuit, "render", temp]),
                  patch.dict(sys.modules), patch.object(sys, "path", [str(WELL), *sys.path])):
                sys.modules.pop("compare", None)
                runpy.run_path(str(WELL / "bench.py"), run_name="__main__")
                written = (Path(temp) / "request.json").read_text()
            self.assertEqual([request["batch"] for request in writes], [{
                "job_timeout_s": 3600, "capacity_wait_s": 600, "max_units_per_job": 1,
                "max_concurrent_jobs": 3, "interrupted_grace_s": 180}])
            self.assertEqual(written, json.dumps(writes[0], indent=2) + "\n")
            self.assertEqual({deck["timeout_s"] for request in writes for deck in request["decks"]}, {3600})
            ids[circuit] = [deck["id"] for deck in writes[0]["decks"]]
        for circuit in ("native", "routed"):
            self.assertLess(set(ids[circuit]), set(ids["schematic"]))

    def test_load_deck_report_refuses_anything_but_a_deck_list_report(self):
        with tempfile.TemporaryDirectory() as temp:
            report = Path(temp) / "report.json"
            report.write_text('{"mode": "decks", "units": []}')
            self.assertEqual(ngspice_screen.load_deck_report(temp), {"mode": "decks", "units": []})
            report.write_text('{"mode": "bench"}')
            with self.assertRaises(SystemExit) as failure:
                ngspice_screen.load_deck_report(temp)
            self.assertEqual(failure.exception.code, "not a klt sim deck-list report")
            report.write_text('{"mode": "decks", "mode": "decks"}')
            with self.assertRaises(ValueError) as failure:
                ngspice_screen.load_deck_report(temp)
            self.assertEqual(str(failure.exception), "duplicate JSON object key 'mode'")

    def test_archive_unit_log_refuses_a_unit_that_did_not_pass_before_writing_anything(self):
        with tempfile.TemporaryDirectory() as temp:
            for status, diagnostics in (("fail", "timestep too small"), ("error", None)):
                with self.subTest(status=status):
                    unit = {"id": "u", "status": status, "diagnostics": diagnostics}
                    with self.assertRaises(SystemExit) as failure:
                        ngspice_screen.archive_unit_log(Path(temp), unit, Path(temp))
                    self.assertEqual(failure.exception.code, f"u: {status} {diagnostics}")
            self.assertEqual(list(Path(temp).iterdir()), [])

    def test_archive_unit_log_writes_a_reproducible_mtime_zero_archive_and_returns_the_log(self):
        with tempfile.TemporaryDirectory() as temp:
            base, logs = Path(temp) / "run", Path(temp) / "logs"
            (base / "u").mkdir(parents=True)
            (base / "u/stdout.txt").write_bytes(b"out\n")
            (base / "u/stderr.txt").write_bytes(b"err\n")
            logs.mkdir()
            unit = {"id": "u", "status": "pass", "stdout": "u/stdout.txt", "stderr": "u/stderr.txt"}
            self.assertEqual(ngspice_screen.archive_unit_log(base, unit, logs), b"out\nerr\n")
            archive = (logs / "u.log.gz").read_bytes()
            self.assertEqual(archive[:8], b"\x1f\x8b\x08\x08\x00\x00\x00\x00")
            with gzip.open(logs / "u.log.gz", "rb") as stream:
                self.assertEqual(stream.read(), b"out\nerr\n")
            ngspice_screen.archive_unit_log(base, unit, logs)
            self.assertEqual((logs / "u.log.gz").read_bytes(), archive)

    def test_archive_unit_log_rearchives_every_committed_log_to_its_committed_bytes(self):
        committed = sorted(LATER_LOGS.glob("*.log.gz")) + sorted(COMPARE_LOGS.glob("*.log.gz"))
        self.assertEqual(len(committed), 154 + 28)
        with tempfile.TemporaryDirectory() as temp:
            base, logs = Path(temp) / "run", Path(temp) / "logs"
            base.mkdir()
            logs.mkdir()
            (base / "empty").write_bytes(b"")
            for path in committed:
                unit_id = path.name[:-len(".log.gz")]
                (base / unit_id).write_bytes(gzip.decompress(path.read_bytes()))
                with self.subTest(unit=unit_id):
                    ngspice_screen.archive_unit_log(
                        base, {"id": unit_id, "status": "pass", "stdout": unit_id, "stderr": "empty"}, logs)
                    self.assertEqual((logs / path.name).read_bytes(), path.read_bytes())

    def test_fleet_provenance_reads_a_single_shard_or_a_shard_list(self):
        remote = {"provider": "aws-batch-fleet", "image_profile": "sim", "runner_klt_version": "0.9.0",
                  "models_lib_comparison": {"status": "not_comparable", "reason": "runner_hash_unavailable"}}
        shard = {"job_id": "klt-sim-2", "instance_type": "c7i.2xlarge"}
        provenance = ngspice_screen.fleet_provenance
        self.assertEqual(provenance({"environment": {"remote": {**remote, **shard}}}), {
            "provider": "aws-batch-fleet", "image_profile": "sim", "job_ids": ["klt-sim-2"],
            "instance_types": ["c7i.2xlarge"], "runner_klt_version": "0.9.0",
            "models_lib_comparison": {"status": "not_comparable", "reason": "runner_hash_unavailable"},
        })
        shards = [shard, {"job_id": "klt-sim-1", "instance_type": "m7i.4xlarge"}, {}]
        for key in ("shards", "fleet"):
            with self.subTest(key=key):
                self.assertEqual(
                    provenance({"environment": {"remote": {**remote, key: shards}}})["job_ids"],
                    ["klt-sim-2", "klt-sim-1"],
                )
                self.assertEqual(
                    provenance({"environment": {"remote": {**remote, key: shards}}})["instance_types"],
                    ["c7i.2xlarge", "m7i.4xlarge"],
                )
        self.assertEqual(provenance({}), {"provider": None, "image_profile": None, "job_ids": [],
                                         "instance_types": [], "runner_klt_version": None,
                                         "models_lib_comparison": None})
        self.assertEqual(provenance({"environment": {"klt_version": "0.8.0", "remote": {}}})["runner_klt_version"],
                         "0.8.0")

    def test_fleet_environment_builds_the_record_block_from_the_report(self):
        report = {"environment": {"engine_version": "47", "remote": {
            "provider": "aws-batch-fleet", "image_profile": "sim", "job_id": "klt-sim-1",
            "instance_type": "m7i.4xlarge"}}}
        block = ngspice_screen.fleet_environment(report, MODEL_SHA, pdk_revision=PIN)
        self.assertEqual(block, {
            "engine": "ngspice-47",
            "pdk": {"variant": "gf180mcuD", "revision": PIN, "model_sha256": MODEL_SHA,
                    "note": "model hashes verified on the submitting host; the fleet image is selected by "
                            "models.pdk and the runner did not report its model hashes"},
            "backend": "klt sim deck list on the batch fleet (--wait-for-capacity 600, 4 decks per job)",
            "fleet": {"provider": "aws-batch-fleet", "image_profile": "sim", "job_ids": ["klt-sim-1"],
                      "instance_types": ["m7i.4xlarge"], "runner_klt_version": None,
                      "models_lib_comparison": None},
        })
        self.assertEqual(list(block), ["engine", "pdk", "backend", "fleet"])

    def test_fleet_environment_states_how_the_run_packed_its_decks(self):
        """The record names the packing that ran: the committed sweeps' 42 decks in 11 jobs, and a denser one."""
        def packed(units, jobs):
            report = {"units": [{"id": f"u{n}"} for n in range(units)], "environment": {"engine_version": "47", "remote": {
                "provider": "aws-batch-fleet", "shards": [{"job_id": f"klt-sim-{n}"} for n in range(jobs)]}}}
            return ngspice_screen.fleet_environment(report, MODEL_SHA, pdk_revision=PIN)["backend"]

        for units, jobs, decks in ((42, 11, 4), (42, 3, 14), (14, 1, 14)):
            with self.subTest(units=units, jobs=jobs):
                self.assertEqual(packed(units, jobs), "klt sim deck list on the batch fleet "
                                                      f"(--wait-for-capacity 600, {decks} decks per job)")

    def test_fleet_environment_merges_a_partial_rerun_into_the_prior_record(self):
        prior = ngspice_screen.fleet_environment({"environment": {"engine_version": "47", "remote": {
            "provider": "aws-batch-fleet", "image_profile": "sim", "runner_klt_version": "0.9.0",
            "shards": [{"job_id": "a", "instance_type": "m7i.4xlarge"},
                       {"job_id": "b", "instance_type": "m7i.4xlarge"}]}}}, MODEL_SHA, pdk_revision=PIN)
        rerun = {"environment": {"engine_version": "46", "remote": {
            "provider": "other", "image_profile": "other",
            "shards": [{"job_id": "b", "instance_type": "m7i.4xlarge"},
                       {"job_id": "c", "instance_type": "c7i.2xlarge"}]}}}
        merged = ngspice_screen.fleet_environment(rerun, MODEL_SHA, pdk_revision=PIN, prior=prior)
        self.assertEqual(merged["engine"], "ngspice-47")
        self.assertEqual(merged["fleet"], {
            "provider": "aws-batch-fleet", "image_profile": "sim", "job_ids": ["a", "b", "c"],
            "instance_types": ["c7i.2xlarge", "m7i.4xlarge"], "runner_klt_version": "0.9.0",
            "models_lib_comparison": None,
        })
        self.assertEqual({k: v for k, v in merged.items() if k != "fleet"},
                         {k: v for k, v in prior.items() if k != "fleet"})
        self.assertEqual(ngspice_screen.fleet_environment({}, MODEL_SHA, pdk_revision=PIN, prior=prior), prior)

    def test_fleet_environment_reproduces_the_committed_environment_blocks(self):
        """What the two scripts wrote before the helpers were shared is what the helpers write from the same run."""
        for path, revision in ((COMPARE / "records/comparison.json", PIN.removeprefix("open_pdks ")),
                               (LATER / "pvt.json", PIN)):
            environment = json.loads(path.read_text())["environment"]
            fleet = environment["fleet"]
            remote = {key: fleet[key] for key in ("provider", "image_profile", "runner_klt_version",
                                                  "models_lib_comparison")}
            types = fleet["instance_types"]
            remote["shards"] = [{"job_id": job, **({"instance_type": types[i % len(types)]} if types else {})}
                                for i, job in enumerate(fleet["job_ids"])]
            report = {"environment": {"engine_version": environment["engine"].removeprefix("ngspice-"),
                                      "remote": remote}}
            with self.subTest(record=str(path.relative_to(SIM))):
                built = ngspice_screen.fleet_environment(report, environment["pdk"]["model_sha256"],
                                                         pdk_revision=revision)
                self.assertEqual(json.dumps(built), json.dumps(environment))

    def test_batch_and_compare_bind_the_shared_deck_list_helpers(self):
        for runner, helpers in DECK_LIST_HELPERS.items():
            directory = ACTIVE if runner == "batch.py" else COMPARE
            namespace = load_script(directory / runner)
            for name in helpers:
                with self.subTest(runner=runner, helper=name):
                    self.assertIs(namespace.get(name), getattr(ngspice_screen, name))
            self.assertNotRegex(
                (directory / runner).read_text(),
                r'(?m)^def (fleet_environment|verify_pdk|render_deck_request|collect_unit_provenance'
                r'|single_fleet_engine|archive_unit_log)\(|GzipFile\(|"shards"|open_pdks [0-9a-f]{40}'
                r'|^(PDK_VARIANT|NGSPICE_LIB) = |^PDK_REV = "|int\(ran\.get\("engine_version"\)\)',
            )
            if runner == "compare.py":
                self.assertEqual(namespace["PDK_REV"], PIN.removeprefix("open_pdks "))
                compare = namespace
            else:
                self.assertNotRegex((directory / runner).read_text(), r"(?m)^def slug\(")
        self.assertEqual(compare["PDK_REV"], ngspice_screen.pdk_pin().removeprefix("open_pdks "))

    def test_render_deck_request_verifies_the_pinned_models_then_writes_the_deck_list(self):
        decks = [{"id": "a", "text": "* a\n", "inputs": [], "outputs": ["trace.txt"], "timeout_s": 3000}]
        with (patch.object(ngspice_screen, "verify_pdk") as verify,
              patch.object(ngspice_screen, "write_deck_request", return_value={"decks": []}) as write):
            ngspice_screen.render_deck_request("/tmp/req", decks, timeout_s=3000, job_timeout_s=3400,
                                               max_concurrent_jobs=3)
            verify.assert_called_once_with(ngspice_screen.MODEL_SHA)
            write.assert_called_once_with("/tmp/req", decks, timeout_s=3000, job_timeout_s=3400,
                                          max_concurrent_jobs=3)
            other = dict.fromkeys(MODEL_FILES, "0" * 64)
            ngspice_screen.render_deck_request("/tmp/req", decks, model_sha=other, timeout_s=1, job_timeout_s=2,
                                               max_concurrent_jobs=3, max_workers=5)
            verify.assert_called_with(other)
            write.assert_called_with("/tmp/req", decks, timeout_s=1, job_timeout_s=2, max_concurrent_jobs=3,
                                     max_workers=5)
        with tempfile.TemporaryDirectory() as temp:
            pinned = fake_pdk(Path(temp) / "pinned")
            other_variant = fake_pdk(Path(temp) / "other_variant", variant="gf180mcuC")
            with (patch.object(ngspice_screen.pdk, "find_pdk", return_value=pinned),
                  patch.object(ngspice_screen.toolchain, "load_pins", return_value={"pdk_version": PIN})):
                request = ngspice_screen.render_deck_request(Path(temp) / "out", decks, model_sha=MODEL_SHA,
                                                             timeout_s=3000, job_timeout_s=3400,
                                                             max_concurrent_jobs=3)
                self.assertEqual(request, ngspice_screen.write_deck_request(Path(temp) / "again", decks, timeout_s=3000,
                                                                            job_timeout_s=3400, max_concurrent_jobs=3))
                self.assertEqual((Path(temp) / "out/decks/a.cir").read_text(), "* a\n")
                with patch.object(ngspice_screen.pdk, "find_pdk", return_value=other_variant):
                    with self.assertRaises(SystemExit) as failure:
                        ngspice_screen.render_deck_request(Path(temp) / "refused", decks, model_sha=MODEL_SHA,
                                                           timeout_s=3000, job_timeout_s=3400,
                                                           max_concurrent_jobs=3)
                self.assertEqual(failure.exception.code, f"expected gf180mcuD at the pinned open_pdks revision, "
                                                         f"found {other_variant.provenance()}")
                self.assertFalse((Path(temp) / "refused").exists())

    def test_collect_unit_provenance_archives_the_log_and_stamps_the_row(self):
        with tempfile.TemporaryDirectory() as temp:
            base, logs = Path(temp) / "run", Path(temp) / "logs"
            (base / "u").mkdir(parents=True)
            (base / "u/stdout.txt").write_bytes(b"out\n")
            (base / "u/stderr.txt").write_bytes(b"err\n")
            logs.mkdir()
            unit = {"id": "u", "status": "pass", "stdout": "u/stdout.txt", "stderr": "u/stderr.txt",
                    "engine_version": "47"}
            log, provenance = ngspice_screen.collect_unit_provenance(base, unit, "* deck\n", logs)
            self.assertEqual(log, b"out\nerr\n")
            self.assertEqual(provenance, {"deck_sha256": hashlib.sha256(b"* deck\n").hexdigest(),
                                          "log_sha256": hashlib.sha256(b"out\nerr\n").hexdigest(),
                                          "fleet_engine_version": 47})
            with gzip.open(logs / "u.log.gz", "rb") as stream:
                self.assertEqual(stream.read(), b"out\nerr\n")
            self.assertEqual(ngspice_screen.collect_unit_provenance(
                base, {**unit, "engine_version": 46}, "* deck\n", logs)[1]["fleet_engine_version"], 46)
            for bad in (None, "", "ngspice-47", "4.7", "47.0"):
                with self.subTest(engine_version=bad):
                    with self.assertRaises(SystemExit) as failure:
                        ngspice_screen.collect_unit_provenance(base, {**unit, "engine_version": bad}, "* deck\n", logs)
                    self.assertEqual(failure.exception.code, f"u: unrecognised engine version {bad!r}")
            for status, diagnostics in (("fail", "timestep too small"), ("error", None)):
                with self.subTest(status=status):
                    failed = {**unit, "id": "v", "status": status, "diagnostics": diagnostics}
                    with self.assertRaises(SystemExit) as failure:
                        ngspice_screen.collect_unit_provenance(base, failed, "* deck\n", logs)
                    self.assertEqual(failure.exception.code, f"v: {status} {diagnostics}")
            self.assertFalse((logs / "v.log.gz").exists())

    def test_single_fleet_engine_returns_the_one_engine_or_names_them_all(self):
        self.assertEqual(ngspice_screen.single_fleet_engine({47}), 47)
        engines = {46, 47}
        for given in (set(), engines):
            with self.subTest(engines=given):
                with self.assertRaises(SystemExit) as failure:
                    ngspice_screen.single_fleet_engine(given)
                self.assertEqual(failure.exception.code, f"the fleet ran more than one engine: {sorted(given)}")
        self.assertEqual(engines, {46, 47})

    def test_topology_compare_collect_without_a_run_directory_reproduces_the_committed_record(self):
        compare = load_script(COMPARE / "compare.py")
        collect = compare["collect"]
        committed = compare["RECORD"].read_text()
        with tempfile.TemporaryDirectory() as temp:
            record = Path(temp) / "comparison.json"
            record.write_text(committed)
            with patch.dict(collect.__globals__, RECORD=record):
                document = collect(None)
            self.assertEqual(record.read_text(), committed)
        self.assertEqual(document, json.loads(committed))


class PerUnit(unittest.TestCase):
    """The per-unit helpers ``topology-compare/compare.py`` and ``hv-variant/compare.py`` share."""

    def test_finish_record_flips_the_source_currents_and_stamps_the_deck(self):
        timeline, keys = {"tstop_s": 24e-6}, ("idle_input_a", "loaded_input_a", "post_input_a")
        measurements = {"end_time": 24e-6, "idle_input_a": -1.5e-3, "hold_min": 4.9, "post_input_a": -2e-4}
        finished, deck_sha256 = ngspice_screen.finish_record(measurements, timeline, keys, "u", deck="* deck\n")
        self.assertEqual(list(finished), ["end_time", "idle_input_a", "hold_min", "post_input_a"])
        self.assertEqual(finished, {"end_time": 24e-6, "idle_input_a": 1.5e-3, "hold_min": 4.9, "post_input_a": 2e-4})
        self.assertEqual(deck_sha256, hashlib.sha256(b"* deck\n").hexdigest())
        late = ngspice_screen.finish_record({"end_time": 24e-6 + 5e-16}, timeline, keys, "u", deck="")[0]
        self.assertEqual(list(late.items()), [("end_time", 24e-6 + 5e-16)])
        with self.assertRaises(ValueError) as failure:
            ngspice_screen.finish_record({"end_time": 20e-6}, timeline, keys, "u", deck="")
        self.assertEqual(str(failure.exception), "u: incomplete transient, end_time 2e-05")

    def test_probe_unit_verifies_the_models_then_runs_the_deck_beside_its_netlist(self):
        seen = {}

        def spy(deck, folder, ngspice, *, label, env):
            seen.update(folder=folder, files=sorted(p.name for p in folder.iterdir()),
                        netlist=(folder / "charge_pump.spice").read_text(), label=label, env=env,
                        pdk_root=env["PDK_ROOT"])
            return "log"

        with tempfile.TemporaryDirectory() as temp:
            pinned = fake_pdk(Path(temp) / "pinned")
            source = Path(temp) / "elsewhere" / "charge_pump_hv.spice"
            source.parent.mkdir()
            source.write_text("* design\n")
            with (patch.object(ngspice_screen.pdk, "find_pdk", return_value=pinned),
                  patch.object(ngspice_screen.toolchain, "load_pins", return_value={"pdk_version": PIN}),
                  patch.dict(os.environ, {"PDK_ROOT": "/somewhere else"}),
                  patch.object(ngspice_screen, "run_spice", side_effect=spy) as run):
                self.assertEqual(ngspice_screen.probe_unit("* deck\n", source, "charge_pump.spice", MODEL_SHA,
                                                          label="probe u"), "log")
                self.assertEqual(run.call_args.args[::2], ("* deck\n", "ngspice"))
                inherited = {k: v for k, v in seen.pop("env").items() if k != "PDK_ROOT"}
                self.assertEqual(inherited, {k: v for k, v in os.environ.items() if k != "PDK_ROOT"})
                drift = patch.object(ngspice_screen.pdk, "find_pdk",
                                     return_value=fake_pdk(Path(temp) / "drift", variant="gf180mcuC"))
                with drift, self.assertRaises(RuntimeError):
                    ngspice_screen.probe_unit("* deck\n", source, "charge_pump.spice", MODEL_SHA, label="probe u")
                self.assertEqual(run.call_count, 1)
        self.assertFalse(seen.pop("folder").exists())
        self.assertEqual(seen, {"files": ["charge_pump.spice"], "netlist": "* design\n", "label": "probe u",
                                "pdk_root": str(pinned.path.parent)})

    def test_run_unit_probes_through_the_shared_helper_with_its_own_netlist_and_models(self):
        """Each driver's ``run_unit`` hands ``probe_unit`` its netlist, its copy name and its model hashes."""
        baseline = SIM.parent / "layout/hv/probes/bypass64"
        for directory, unit, model_key, copy_name in (
            (COMPARE, "cross_coupled-nominal", "MODEL_SHA", "charge_pump.spice"),
            (HV, "hv-nominal-i0p25", "ALL_MODEL_SHA", "charge_pump_hv.spice"),
        ):
            with self.subTest(driver=directory.name), contextlib.ExitStack() as stack:
                compare = load_script(directory / "compare.py")
                record = compare["RECORD"]
                logs = COMPARE_LOGS
                if directory == HV:
                    # Exercise the live driver using the exact input whose measurements the spy returns.
                    record = baseline / "schematic/hv-variant.json"
                    logs = record.parent / "logs"
                    stack.enter_context(patch.dict(compare["run_unit"].__globals__,
                                                   DESIGN_NETLIST=baseline / "design" / copy_name))
                row = next(r for r in json.loads(record.read_text())["records"] if r["id"] == unit)
                with gzip.open(logs / row.get("log_file", f"{unit}.log.gz"), "rt") as log:
                    archived = log.read()
                seen = {}

                def spy(deck, folder, ngspice, *, label, env):
                    seen.update(deck_sha256=hashlib.sha256(deck.encode()).hexdigest(),
                                copies=[p.name for p in folder.iterdir()], label=label)
                    if directory == HV:
                        self.assertEqual((folder / copy_name).read_bytes(), (baseline / "design" / copy_name).read_bytes())
                    return archived

                no_simulator = patch.object(ngspice_screen.subprocess, "run", side_effect=AssertionError("real run"))
                with (tempfile.TemporaryDirectory() as temp,
                      patch.object(ngspice_screen, "verify_pdk", return_value=fake_pdk(Path(temp) / "pinned"))
                      as verify,
                      patch.object(ngspice_screen, "run_spice", side_effect=spy), no_simulator):
                    replayed, log = compare["run_unit"](unit)
                verify.assert_called_once_with(compare[model_key])
                self.assertEqual(seen["deck_sha256"], row["deck_sha256"])
                self.assertEqual(seen["copies"], [copy_name])
                self.assertEqual(seen["label"], f"probe {unit}")
                self.assertIs(log, archived)
                self.assertEqual(replayed, {k: v for k, v in row.items()
                                            if k not in ("fleet_engine_version", "log_sha256", "log_file")})

    def test_both_drivers_bind_the_shared_per_unit_helpers_and_keep_no_copy(self):
        """Both drivers bind the per-unit helpers; hv-variant's module is also where ``layout/hv/*`` and
        ``test_hv_variant`` reach ``run_spice`` and ``verify_pdk`` from."""
        for directory in (COMPARE, HV):
            namespace = load_script(directory / "compare.py")
            for name in ("probe_unit", "finish_record", "read_measurements"):
                with self.subTest(runner=f"{directory.name}/compare.py", helper=name):
                    self.assertIs(namespace.get(name), getattr(ngspice_screen, name))
            self.assertNotRegex((directory / "compare.py").read_text(), PER_UNIT_COPIES)
        hv = load_script(HV / "compare.py")
        for name in ("run_spice", "verify_pdk"):
            self.assertIs(hv[name], getattr(ngspice_screen, name))


class ScriptLoading(unittest.TestCase):
    """The one loader every screen test binds: a sibling import resolves from the script's own folder, nothing leaks."""

    SIBLINGS = (*RUNNERS, (ACTIVE, "standby.py"), (ACTIVE, "batch.py"))
    OTHERS = ((COMPARE, "compare.py"), (ACTIVE, "check_coupon.py"), (ACTIVE, "demo_variant.py"))

    def test_a_cached_screen_never_stands_in_for_the_one_beside_the_script(self):
        for cached in (CLOCKS, ACTIVE):
            with self.subTest(cached=cached.name), script_context(cached / "screen.py"):
                importlib.import_module("screen")
                for directory, runner in self.SIBLINGS:
                    with self.subTest(runner=f"{directory.name}/{runner}"):
                        with script_context(directory / runner):
                            bound = Path(sys.modules["screen"].__file__).resolve()
                        self.assertEqual(bound, directory / "screen.py", runner)
                self.assertEqual(Path(sys.modules["screen"].__file__).resolve(), cached / "screen.py")

    def test_loading_leaves_sys_path_and_sys_modules_as_it_found_them(self):
        path, modules = sys.path, dict(sys.modules)
        for directory, runner in (*self.SIBLINGS, *self.OTHERS):
            with self.subTest(runner=f"{directory.name}/{runner}"):
                load_script(directory / runner)
                self.assertIs(sys.path, path)
                self.assertEqual(sys.modules, modules)
        load_script(ACTIVE / "standby.py")["area_delta"]()
        self.assertIs(sys.path, path)
        self.assertEqual(sys.modules, modules)


if __name__ == "__main__":
    unittest.main()
