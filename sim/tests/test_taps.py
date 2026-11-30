"""Guard-ring and tap-distance checks of the #115 body rails: the committed report, its binding, and the runner (issue #115).

Pure Python for the committed report and the runner's rule table (nothing here
skips). The check and control tests need the pinned ``klayout`` package and
``klt``: they skip without them and fail under ``REQUIRE_SIM=1`` (CI), like the
simulator-gated tests.
"""

import functools
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "sim"
LAYOUT = ROOT / "layout"
TAPS = LAYOUT / "taps"
sys.path.insert(0, str(SIM))
sys.path.insert(0, str(LAYOUT))
sys.path.insert(0, str(TAPS))
import generate_layout  # noqa: E402
import run_taps  # noqa: E402
import toolchain_pin  # noqa: E402
from harness import simgate  # noqa: E402
from harness.strict_json import no_duplicate_keys  # noqa: E402

from sim.tests.test_layout import fake_klt  # noqa: E402

RUNNER = TAPS / "run_taps.py"
REPORT = TAPS / "report.json"
STREAM = LAYOUT / "charge_pump.gds"
RECORD = LAYOUT / "record.json"
REQUIREMENTS = ROOT / "signoff/requirements.txt"
COMMIT = "046ba74652fc096bd97071fc3237f7159dd40183"
MOS_CELLS = 49


def load(path):
    return json.loads(path.read_text(), object_pairs_hook=no_duplicate_keys)


def requirement(name):
    matches = re.findall(r"(?m)^%s==(.+)$" % re.escape(name), REQUIREMENTS.read_text())
    assert len(matches) == 1, matches
    return matches[0]


def run_runner(*argv, root=ROOT, env=None):
    return subprocess.run([sys.executable, str(root / "layout/taps/run_taps.py"), *argv], cwd=root, env=env,
                          capture_output=True, text=True, check=False)


def ring_of(region):
    """The one polygon of a merged region that has a hole: a guard ring."""
    merged = region.merged()
    rings = [p for p in merged.each() if p.holes() == 1]
    assert len(rings) == 1, [p.holes() for p in merged.each()]
    return rings[0]


def copy_tree(temp):
    """A clean-checkout copy of everything the runner reads."""
    for folder in ("layout", "design", "sim/harness"):
        shutil.copytree(ROOT / folder, Path(temp) / folder, ignore=shutil.ignore_patterns("__pycache__"))
    return Path(temp)


def _can_run():
    return importlib.util.find_spec("klayout") is not None and shutil.which("klt") is not None


def requires_layout(can_run):
    """Skip without the layout toolchain; fail when REQUIRE_SIM (CI) is set."""

    def decorate(fn):
        @functools.wraps(fn)
        def wrapper(self, *args, **kwargs):
            if not can_run():
                if simgate.require_sim_enabled():
                    self.fail("REQUIRE_SIM is set but the layout toolchain is unavailable: needs klayout and klt")
                raise unittest.SkipTest("needs klayout and klt")
            return fn(self, *args, **kwargs)

        return wrapper

    return decorate


class Rules(unittest.TestCase):
    """The rule table: one tap-distance row per PDK rule, the ring on diffusion and on Metal1."""

    def test_tap_rules_are_the_four_pdk_rules_with_the_voltage_selectors(self):
        self.assertEqual([(row[0], row[1], row[4]) for row in run_taps.TAP_RULES],
                         [("DF.14_LV", "3.3V", None), ("DF.14_MV", "5/6V", None), ("DF.13_LV", "3.3V", "21/0"), ("DF.13_MV", "5/6V", "21/0")])
        for rule, voltage, subject, taps, island in run_taps.TAP_RULES:
            self.assertEqual(voltage in generate_layout.TAP_DISTANCE_UM, True, rule)
            # NMOS diffusion is N+ outside Nwell (DF.14); PMOS diffusion is P+ inside Nwell, each well an island (DF.13)
            nmos = rule.startswith("DF.14")
            self.assertEqual(("32/0" in subject, "31/0" in taps), (nmos, nmos), rule)
            self.assertEqual(("31/0" in subject, "32/0" in taps), (not nmos, not nmos), rule)
            self.assertEqual(subject.count("55/0"), 1, rule)
            self.assertEqual(("112/1" in subject), voltage == "3.3V", rule)
            self.assertEqual(("- 55/0" in subject), voltage == "3.3V", rule)
            self.assertEqual(("& 55/0" in subject), voltage == "5/6V", rule)

    def test_ring_layers_are_the_diffusion_and_the_metal(self):
        self.assertEqual(run_taps.RING_LAYERS, (("diffusion", (22, 0)), ("metal", (34, 0))))

    def test_net_spec_reads_metal1_labels_and_the_pin_requires_both_commands(self):
        self.assertEqual(run_taps.NET_SPEC, {"stackup": [{"name": "metal1", "layer": "34/0", "label_layer": "34/10"}],
                                             "vias": [], "tap_connect_to": "metal1"})
        body = load(RECORD)["body_rails"]
        self.assertEqual(run_taps.tap_nets(body), {"substrate": ("VSS",), "well": ("VDD", "VOUT", "VSS", "XCORE.VR")})
        required = toolchain_pin.load_pins()["klt_required_commands"]
        self.assertTrue({"ring-check", "tap-distance", "extract", "lvs"} <= set(required), required)
        self.assertIn("#115", (LAYOUT / "toolchain.json").read_text()[-2500:])


class Report(unittest.TestCase):
    """The committed report is bound to the committed stream, the record and the pinned toolchain."""

    @classmethod
    def setUpClass(cls):
        cls.report = load(REPORT)
        cls.record = load(RECORD)

    def test_report_binds_the_committed_stream_and_the_pinned_toolchain(self):
        self.assertEqual(self.report["stream"], {"path": "layout/charge_pump.gds", "sha256": self.record["stream"]["sha256"]})
        self.assertEqual(self.report["stream"]["sha256"], generate_layout.hashlib.sha256(STREAM.read_bytes()).hexdigest())
        self.assertEqual(self.report["toolchain"], {"klt": {"version": requirement("klayout-tools"), "git_commit": COMMIT},
                                                    "klayout": requirement("klayout")})
        self.assertEqual((self.report["kind"], self.report["issue"], self.report["schema_version"]),
                         ("gf180-charge-pump-taps-report", 115, 1))
        for needle in ("/home/", "/tmp/", "2026-"):
            self.assertNotIn(needle, REPORT.read_text())

    def test_every_ring_is_continuous_on_diffusion_and_on_metal(self):
        rings = self.report["rings"]
        cells = self.record["body_rails"]["cells"]
        self.assertEqual(rings["cells"], MOS_CELLS)
        self.assertEqual(len(rings["results"]), 2 * MOS_CELLS)
        expected = {(row["cell"], on): (row["label"], row["ring"]) for row in cells for on in ("diffusion", "metal")}
        self.assertEqual({(row["cell"], row["on"]): (row["label"], row["ring"]) for row in rings["results"]}, expected)
        for row in rings["results"]:
            self.assertEqual((row["status"], row["violation_count"], row["violations"]), ("continuous", 0, []), row["cell"])
            self.assertEqual(row["layer"], [22, 0] if row["on"] == "diffusion" else [34, 0])
        self.assertEqual(rings["continuous"], 2 * MOS_CELLS)

    def test_tap_distance_passes_every_rule_at_the_pdk_bound_with_only_rail_wired_taps(self):
        taps = self.report["tap_distance"]
        self.assertEqual((taps["bound_um"], taps["source"]),
                         (generate_layout.TAP_DISTANCE_UM, generate_layout.TAP_DISTANCE_SOURCE))
        self.assertEqual([row["rule"] for row in taps["results"]], ["DF.14_LV", "DF.14_MV", "DF.13_LV", "DF.13_MV"])
        for row, (rule, voltage, subject, tap_layer, island) in zip(taps["results"], run_taps.TAP_RULES, strict=True):
            self.assertEqual((row["rule"], row["voltage"], row["subject"], row["taps"], row["island"]),
                             (rule, voltage, subject, tap_layer, island))
            self.assertEqual(row["max_distance_um"], generate_layout.TAP_DISTANCE_UM[voltage])
            self.assertEqual(row["tap_nets"], ["VSS"] if rule.startswith("DF.14") else ["VDD", "VOUT", "VSS", "XCORE.VR"])
            self.assertEqual((row["status"], row["violation_count"], row["violations"]), ("pass", 0, []), rule)
            self.assertGreater(row["island_count"], 0, rule)
            self.assertLessEqual(row["measured_max_distance_um"], row["max_distance_um"], rule)
            self.assertLessEqual(row["lower_bound_um"], row["measured_max_distance_um"], rule)
            self.assertGreater(row["error_bound_um"], 0, rule)
        self.assertEqual(self.report["status"], "pass")

    def test_record_points_at_the_report(self):
        self.assertIn("layout/taps/report.json", self.record["body_rails"]["checks"])
        self.assertIn("#115", (LAYOUT / "README.md").read_text())
        self.assertIn("layout/taps", (LAYOUT / "README.md").read_text())


class Check(unittest.TestCase):
    @requires_layout(_can_run)
    def test_check_reproduces_the_committed_report(self):
        result = run_runner("--check")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("status: pass", result.stdout)

    @requires_layout(_can_run)
    def test_runner_refuses_a_drifted_toolchain_before_any_check(self):
        """A stand-in klt that is a dev build: the shared guard refuses before any check runs."""
        with tempfile.TemporaryDirectory() as temp:
            fake_klt(temp, version="0.9.3.dev1+g" + "0" * 40)
            env = {**os.environ, "PATH": str(Path(temp) / "bin") + os.pathsep + os.environ["PATH"]}
            result = run_runner("--check", env=env)
            self.assertEqual(result.returncode, 3)
            self.assertIn("layout toolchain drift", result.stderr)
            self.assertIn("floating version", result.stderr)
            self.assertEqual(result.stdout, "")

    @requires_layout(_can_run)
    def test_check_fails_when_a_ring_is_broken(self):
        """Control: cut a gap through the Metal1 of one ring on a scratch copy. ring-check reports the break,
        a fresh report fails, and the committed report no longer reproduces."""
        import klayout.db as db  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as temp:
            root = copy_tree(temp)
            layout = db.Layout()
            layout.read(str(root / "layout/charge_pump.gds"))
            name = min(row["cell"] for row in load(RECORD)["body_rails"]["cells"])
            cell = layout.cell(name)
            metal = layout.layer(34, 0)
            rail = ring_of(db.Region(cell.shapes(metal)))
            box = rail.bbox()
            # a 0.1 um gap through the bottom side, clear of the corner and of the first column's strap
            cut = db.Box(box.left + 700, box.bottom - 1, box.left + 800, box.bottom + 600)
            region = db.Region(cell.shapes(metal))
            cell.shapes(metal).clear()
            cell.shapes(metal).insert(region - db.Region(cut))
            layout.write(str(root / "layout/charge_pump.gds"))
            checked = run_runner("--check", root=root)
            self.assertEqual(checked.returncode, 3, checked.stderr)
            self.assertIn("differs from a fresh run", checked.stderr)
            fresh = run_runner(root=root)
            self.assertEqual(fresh.returncode, 1, fresh.stderr)
            self.assertIn("status: fail", fresh.stdout)
            broken = [row for row in load(root / "layout/taps/report.json")["rings"]["results"] if row["status"] != "continuous"]
            self.assertEqual([(row["cell"], row["on"]) for row in broken], [(name, "metal")])
            self.assertEqual({v["kind"] for v in broken[0]["violations"]}, {"fragmented"})

    @requires_layout(_can_run)
    def test_check_fails_when_the_report_is_missing(self):
        with tempfile.TemporaryDirectory() as temp:
            root = copy_tree(temp)
            (root / "layout/taps/report.json").unlink()
            result = run_runner("--check", root=root)
            self.assertEqual(result.returncode, 2)
            self.assertIn("report.json: missing", result.stderr)


if __name__ == "__main__":
    unittest.main()
