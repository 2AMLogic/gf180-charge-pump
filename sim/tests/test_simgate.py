"""REQUIRE_SIM turns a missing simulator, layout toolchain or PDK from a skip into a failure (issues #21, #179)."""

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

SIM = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SIM.parent))
sys.path.insert(0, str(SIM))
from harness import pdk, simgate  # noqa: E402


def _run(decorator, env):
    class Case(unittest.TestCase):
        @decorator
        def test_x(self):
            pass

    with mock.patch.dict(os.environ, env, clear=False):
        os.environ.pop("REQUIRE_SIM", None)
        os.environ.update(env)
        result = unittest.TestResult()
        Case("test_x").run(result)
    return result


def _counts(decorator, env):
    r = _run(decorator, env)
    return len(r.skipped), len(r.failures), len(r.errors)


def _skip_reason(decorator, env):
    return _run(decorator, env).skipped[0][1]


def _failure_text(decorator, env):
    return _run(decorator, env).failures[0][1]


def _failing_case(decorator):
    """A test whose body fails, so an ``ok`` result proves the body never ran."""

    class Case(unittest.TestCase):
        @decorator
        def test_body(self):
            self.fail("the body ran")

    return Case("test_body")


def _failing_counts(decorator):
    """``(skipped, failures, errors)`` for a test whose body fails if it runs."""
    r = unittest.TestResult()
    _failing_case(decorator).run(r)
    return len(r.skipped), len(r.failures), len(r.errors)


class SimGate(unittest.TestCase):
    def test_missing_sim_skips_without_env(self):
        r = _run(simgate.requires_sim(lambda: False), {})
        self.assertEqual((len(r.skipped), len(r.failures)), (1, 0))

    def test_missing_sim_fails_with_env(self):
        r = _run(simgate.requires_sim(lambda: False), {"REQUIRE_SIM": "1"})
        self.assertEqual((len(r.skipped), len(r.failures)), (0, 1))

    def test_zero_is_not_enabled(self):
        r = _run(simgate.requires_sim(lambda: False), {"REQUIRE_SIM": "0"})
        self.assertEqual(len(r.skipped), 1)

    def test_available_sim_runs(self):
        r = _run(simgate.requires_sim(lambda: True), {"REQUIRE_SIM": "1"})
        self.assertEqual((r.testsRun, len(r.skipped), len(r.failures), len(r.errors)), (1, 0, 0, 0))

    def test_messages_are_unchanged(self):
        self.assertEqual(_skip_reason(simgate.requires_sim(lambda: False), {}), "needs ngspice and the gf180mcu PDK")
        self.assertIn("REQUIRE_SIM is set but the simulator is unavailable: needs ngspice and the gf180mcu PDK",
                      _failure_text(simgate.requires_sim(lambda: False), {"REQUIRE_SIM": "1"}))


class LayoutGate(unittest.TestCase):
    def test_missing_layout_skips_without_env(self):
        self.assertEqual(_counts(simgate.requires_layout(lambda: False), {}), (1, 0, 0))

    def test_missing_layout_fails_with_env(self):
        self.assertEqual(_counts(simgate.requires_layout(lambda: False), {"REQUIRE_SIM": "1"}), (0, 1, 0))

    def test_zero_is_not_enabled(self):
        self.assertEqual(_counts(simgate.requires_layout(lambda: False), {"REQUIRE_SIM": "0"}), (1, 0, 0))

    def test_available_layout_runs(self):
        self.assertEqual(_counts(simgate.requires_layout(lambda: True), {"REQUIRE_SIM": "1"}), (0, 0, 0))

    def test_messages_are_unchanged(self):
        self.assertEqual(_skip_reason(simgate.requires_layout(lambda: False), {}), "needs klayout and klt")
        self.assertIn("REQUIRE_SIM is set but the layout toolchain is unavailable: needs klayout and klt",
                      _failure_text(simgate.requires_layout(lambda: False), {"REQUIRE_SIM": "1"}))


class PdkGate(unittest.TestCase):
    def test_missing_pdk_skips_without_env(self):
        self.assertEqual(_counts(simgate.requires_pdk(lambda: False), {}), (1, 0, 0))

    def test_missing_pdk_fails_with_env(self):
        self.assertEqual(_counts(simgate.requires_pdk(lambda: False), {"REQUIRE_SIM": "1"}), (0, 1, 0))

    def test_zero_is_not_enabled(self):
        self.assertEqual(_counts(simgate.requires_pdk(lambda: False), {"REQUIRE_SIM": "0"}), (1, 0, 0))

    def test_available_pdk_runs(self):
        self.assertEqual(_counts(simgate.requires_pdk(lambda: True), {"REQUIRE_SIM": "1"}), (0, 0, 0))

    def test_messages(self):
        self.assertEqual(_skip_reason(simgate.requires_pdk(lambda: False), {}), "needs the gf180mcu PDK")
        self.assertIn("REQUIRE_SIM is set but the PDK is unavailable: needs the gf180mcu PDK",
                      _failure_text(simgate.requires_pdk(lambda: False), {"REQUIRE_SIM": "1"}))


class DefaultProbes(unittest.TestCase):
    def test_can_find_pdk_is_false_without_a_usable_pdk(self):
        for error in (pdk.PdkNotFound("none"), pdk.PdkConfigError("misconfigured")):
            with self.subTest(error=type(error).__name__), mock.patch.object(pdk, "find_pdk", side_effect=error):
                self.assertFalse(simgate.can_find_pdk())

    def test_can_find_pdk_is_true_with_a_pdk(self):
        with mock.patch.object(pdk, "find_pdk", return_value=object()):
            self.assertTrue(simgate.can_find_pdk())

    def test_can_find_pdk_does_not_swallow_unrelated_errors(self):
        with mock.patch.object(pdk, "find_pdk", side_effect=PermissionError("unreadable")):
            with self.assertRaises(PermissionError):
                simgate.can_find_pdk()

    def test_can_simulate_needs_both_pdk_and_ngspice(self):
        cases = ((True, "/bin/ngspice", True), (True, None, False), (False, "/bin/ngspice", False))
        for found, which, expected in cases:
            with (
                self.subTest(found=found, which=which),
                mock.patch.object(simgate, "can_find_pdk", return_value=found),
                mock.patch("shutil.which", return_value=which),
            ):
                self.assertEqual(simgate.can_simulate(), expected)

    def test_can_run_layout_needs_both_klayout_and_klt(self):
        cases = ((object(), "/bin/klt", True), (object(), None, False), (None, "/bin/klt", False))
        for spec, which, expected in cases:
            with (
                self.subTest(spec=spec, which=which),
                mock.patch("importlib.util.find_spec", return_value=spec),
                mock.patch("shutil.which", return_value=which),
            ):
                self.assertEqual(simgate.can_run_layout(), expected)


class DefaultGates(unittest.TestCase):
    """The zero-argument decorators gate on the shared probes, so no test file needs a local helper."""

    def test_requires_sim_without_arguments(self):
        with mock.patch.object(pdk, "find_pdk", side_effect=pdk.PdkNotFound("none")):
            self.assertEqual(_counts(simgate.requires_sim(), {}), (1, 0, 0))
            self.assertEqual(_counts(simgate.requires_sim(), {"REQUIRE_SIM": "1"}), (0, 1, 0))
        with (
            mock.patch.object(pdk, "find_pdk", return_value=object()),
            mock.patch("shutil.which", return_value="/bin/ngspice"),
        ):
            self.assertEqual(_counts(simgate.requires_sim(), {"REQUIRE_SIM": "1"}), (0, 0, 0))

    def test_requires_layout_without_arguments(self):
        with mock.patch("importlib.util.find_spec", return_value=None):
            self.assertEqual(_counts(simgate.requires_layout(), {}), (1, 0, 0))
            self.assertEqual(_counts(simgate.requires_layout(), {"REQUIRE_SIM": "1"}), (0, 1, 0))
        with (
            mock.patch("importlib.util.find_spec", return_value=object()),
            mock.patch("shutil.which", return_value="/bin/klt"),
        ):
            self.assertEqual(_counts(simgate.requires_layout(), {"REQUIRE_SIM": "1"}), (0, 0, 0))

    def test_requires_pdk_without_arguments(self):
        with mock.patch.object(pdk, "find_pdk", side_effect=pdk.PdkNotFound("none")):
            self.assertEqual(_counts(simgate.requires_pdk(), {}), (1, 0, 0))
            self.assertEqual(_counts(simgate.requires_pdk(), {"REQUIRE_SIM": "1"}), (0, 1, 0))
        with mock.patch.object(pdk, "find_pdk", return_value=object()):
            self.assertEqual(_counts(simgate.requires_pdk(), {"REQUIRE_SIM": "1"}), (0, 0, 0))


class BareGates(unittest.TestCase):
    """A bare gate takes the test method as its probe and reports ``ok`` without running the body (#252)."""

    GATES = ("requires_sim", "requires_layout", "requires_pdk")

    def test_bare_gate_is_refused_at_declaration(self):
        for gate in self.GATES:
            with self.subTest(gate=gate):
                with self.assertRaises(TypeError) as refused:
                    _failing_case(getattr(simgate, gate))
                self.assertIn(f"bare @{gate}", str(refused.exception))
                self.assertIn(f"@{gate}()", str(refused.exception))

    def test_parenthesised_gate_with_a_positional_probe_runs_the_failing_body(self):
        for gate in self.GATES:
            decorated = getattr(simgate, gate)(lambda: True)
            with self.subTest(gate=gate):
                self.assertEqual(_failing_counts(decorated), (0, 1, 0))

    def test_bare_gate_on_a_variadic_wrapper_runs_the_gated_body(self):
        def wrap(fn):
            def wrapped(*args, **kwargs):
                return fn(*args, **kwargs)

            return wrapped

        for name in self.GATES:
            gate = getattr(simgate, name)

            class Case(unittest.TestCase):
                @gate
                @wrap
                def test_body(self):
                    self.fail("wrapped body ran")

            with (
                self.subTest(gate=name),
                mock.patch.object(pdk, "find_pdk", return_value=object()) as find_pdk,
                mock.patch("shutil.which", return_value="/bin/tool") as which,
                mock.patch("importlib.util.find_spec", return_value=object()),
            ):
                result = Case("test_body").run()
                self.assertEqual(len(result.failures), 1)
                self.assertIn("AssertionError: wrapped body ran", result.failures[0][1])

                find_pdk.side_effect = pdk.PdkNotFound("missing")
                which.return_value = None
                with mock.patch.dict(os.environ, {"REQUIRE_SIM": "0"}):
                    self.assertEqual(len(Case("test_body").run().skipped), 1)

    def test_positional_mock_probe_is_deferred_until_the_test_runs(self):
        for name in self.GATES:
            with self.subTest(gate=name):
                probe = mock.Mock(spec=lambda: True, return_value=True)
                case = _failing_case(getattr(simgate, name)(probe))
                probe.assert_not_called()
                result = case.run()
                probe.assert_called_once_with()
                self.assertEqual(len(result.failures), 1)
                self.assertIn("AssertionError: the body ran", result.failures[0][1])

    def test_named_probe_is_evaluated_when_the_test_runs(self):
        seen = []

        def _can_simulate():
            seen.append("probe")
            return True

        class Case(unittest.TestCase):
            @simgate.requires_sim(_can_simulate)
            def test_body(self):
                seen.append("body")

        self.assertEqual(seen, [])
        r = unittest.TestResult()
        Case("test_body").run(r)
        self.assertEqual(seen, ["probe", "body"])
        self.assertTrue(r.wasSuccessful())


class DemoVariantPdkTest(unittest.TestCase):
    """The demo-variant PDK test skips, or fails under REQUIRE_SIM, instead of passing without asserting."""

    NAME = "test_embedded_pdk_constants_agree_with_an_installed_pdk"

    def _call(self, env):
        from sim.tests import test_demo_variant
        case = test_demo_variant.DemoVariant(self.NAME)
        with mock.patch.object(pdk, "find_pdk", side_effect=pdk.PdkNotFound("none")):
            with mock.patch.dict(os.environ, env, clear=False):
                os.environ.pop("REQUIRE_SIM", None)
                os.environ.update(env)
                try:
                    getattr(case, self.NAME)()
                except unittest.SkipTest as skip:
                    return "skipped", str(skip)
                except AssertionError as failure:
                    return "failed", str(failure)
        return "ran", ""

    def test_skips_without_env(self):
        self.assertEqual(self._call({}), ("skipped", "needs the gf180mcu PDK"))

    def test_fails_with_env(self):
        outcome, message = self._call({"REQUIRE_SIM": "1"})
        self.assertEqual(outcome, "failed")
        self.assertIn("REQUIRE_SIM is set but the PDK is unavailable", message)


if __name__ == "__main__":
    unittest.main()
