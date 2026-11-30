"""The sim toolchain pin guard (issue #41): sim/toolchain.json is live and check() sees drift.

Pure Python: no simulator or PDK install is needed, so nothing here skips.
"""

from __future__ import annotations

import contextlib
import io
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

SIM = Path(__file__).resolve().parent.parent
REPO_ROOT = SIM.parent
sys.path.insert(0, str(SIM))

from harness import cli, report, toolchain  # noqa: E402
from tests import test_corners_mimcap  # noqa: E402

CI_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "sim-tests.yml"

#: What `ngspice --version` prints, after runner.ngspice_version() strips the "* ".
NGSPICE_45_2 = "ngspice-45.2 : Circuit level simulation program"
NGSPICE_47 = "ngspice-47 : Circuit level simulation program"


class Check(unittest.TestCase):
    """check() compares one resolved toolchain against explicit pins."""

    PINS = {"pdk_version": "open_pdks pinnedrev", "ngspice_min_major": 45, "python_min": "3.12"}
    PINNED_PDK = "open_pdks pinnedrev"

    def drifts(self, pdk, ngspice, python, pins=None):
        return toolchain.check(pdk, ngspice, python, self.PINS if pins is None else pins)

    def test_conforming_toolchain_has_no_drift(self):
        self.assertEqual(self.drifts(self.PINNED_PDK, NGSPICE_47, "3.12.3"), [])

    def test_pdk_revision_mismatch_is_drift(self):
        (drift,) = self.drifts("open_pdks otherrev", NGSPICE_47, "3.12.3")
        self.assertEqual(
            (drift.tool, drift.pinned, drift.found),
            ("pdk", "open_pdks pinnedrev", "open_pdks otherrev"),
        )

    def test_pdk_without_revision_marker_is_drift(self):
        (drift,) = self.drifts("unknown", NGSPICE_47, "3.12.3")
        self.assertEqual((drift.tool, drift.pinned, drift.found),
                         ("pdk", "open_pdks pinnedrev", "unknown"))

    def test_ngspice_below_floor_is_drift(self):
        (drift,) = self.drifts(self.PINNED_PDK, "ngspice-44 : Circuit level simulation program", "3.12.3")
        self.assertEqual((drift.tool, drift.pinned, drift.found), ("ngspice", ">= 45", "44"))

    def test_ngspice_at_or_above_floor_is_allowed(self):
        for banner in (NGSPICE_45_2, NGSPICE_47, "ngspice-48 : Circuit level simulation program"):
            with self.subTest(banner=banner):
                self.assertEqual(self.drifts(self.PINNED_PDK, banner, "3.12.3"), [])

    def test_ngspice_banner_without_version_is_drift(self):
        for banner in ("unknown", "", "Circuit level simulation program"):
            with self.subTest(banner=banner):
                (drift,) = self.drifts(self.PINNED_PDK, banner, "3.12.3")
                self.assertEqual((drift.tool, drift.found), ("ngspice", banner or "unknown"))

    def test_python_below_floor_is_drift(self):
        (drift,) = self.drifts(self.PINNED_PDK, NGSPICE_47, "3.11.9")
        self.assertEqual((drift.tool, drift.pinned, drift.found), ("python", ">= 3.12", "3.11.9"))

    def test_python_at_or_above_floor_is_allowed(self):
        for version in ("3.12", "3.12.0", "3.13"):
            with self.subTest(version=version):
                self.assertEqual(self.drifts(self.PINNED_PDK, NGSPICE_47, version), [])

    def test_unpinned_tools_are_not_checked(self):
        self.assertEqual(toolchain.check("unknown", "", "2.7.18", {}), [])

    def test_every_drift_is_reported_in_pin_order(self):
        drifts = self.drifts("open_pdks otherrev", "ngspice-44 : Circuit level simulation program", "3.11.9")
        self.assertEqual([d.tool for d in drifts], ["pdk", "ngspice", "python"])

    def test_explicit_pins_are_validated(self):
        for pins in ({"ngspice_min_major": 0}, {"pdk_versoin": "typo"}, {"python_min": 3}):
            with self.subTest(pins=pins), self.assertRaises(toolchain.PinsError):
                toolchain.check(self.PINNED_PDK, NGSPICE_47, "3.12.3", pins)

    def test_summary_records_pins_conformance_and_drift(self):
        drifts = self.drifts("open_pdks otherrev", NGSPICE_47, "3.12.3")
        self.assertEqual(
            toolchain.summary(drifts, self.PINS, allowed=True),
            {
                "pins": self.PINS,
                "pinned": True,
                "conforms": False,
                "drift_allowed": True,
                "drift": [drifts[0].as_dict()],
            },
        )


class PinFile(unittest.TestCase):
    """load_pins(): absent or comment-only is unpinned (reported, never a pass); malformed is fatal."""

    def load(self, tmp, text):
        (Path(tmp) / toolchain.PINS_FILENAME).write_text(text)
        return toolchain.load_pins(Path(tmp))

    def test_absent_pin_file_is_unpinned(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(toolchain.load_pins(Path(tmp)), {})
        summary = toolchain.summary([], {})
        self.assertEqual((summary["pinned"], summary["conforms"], summary["drift"]), (False, True, []))

    def test_comment_only_pin_file_is_unpinned(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.load(tmp, '{"_comment": ["nothing is pinned"]}'), {})

    def test_malformed_pin_file_is_a_pins_error_naming_the_file(self):
        cases = {
            "duplicate key": '{"ngspice_min_major": 45, "ngspice_min_major": 46}',
            "unknown key": '{"ngspice": 45}',
            "bad field": '{"python_min": "three.twelve"}',
            "not an object": "[45]",
            "not json": "{",
        }
        for case, text in cases.items():
            with self.subTest(case=case), tempfile.TemporaryDirectory() as tmp:
                with self.assertRaises(toolchain.PinsError) as caught:
                    self.load(tmp, text)
                self.assertIn(toolchain.PINS_FILENAME, str(caught.exception))


class RepoPins(unittest.TestCase):
    """The tracked sim/toolchain.json is well-formed and names the toolchain CI runs."""

    def setUp(self):
        self.pins = toolchain.load_pins(SIM)
        self.pinned_pdk = self.pins.get("pdk_version", "unknown")

    def test_repo_pin_file_is_pinned(self):
        self.assertEqual(sorted(self.pins), ["ngspice_min_major", "pdk_version", "python_min"])
        self.assertIsInstance(self.pins.get("ngspice_min_major"), int)
        self.assertTrue(toolchain.summary([], self.pins)["pinned"])

    def test_pdk_pin_names_the_ci_open_pdks_revision(self):
        revs = re.findall(r"^\s*OPEN_PDKS_REV:\s*([0-9a-f]{40})\s*$", CI_WORKFLOW.read_text(), re.M)
        self.assertEqual(len(revs), 1, "expected one OPEN_PDKS_REV in sim-tests.yml")
        self.assertEqual(self.pinned_pdk, f"open_pdks {revs[0]}")

    def test_ci_and_committed_evidence_toolchains_conform(self):
        self.assertTrue(self.pins, "sim/toolchain.json pins nothing, so 'no drift' would be vacuous")
        for banner in (NGSPICE_45_2, NGSPICE_47):
            for python in ("3.12", sys.version.split()[0]):
                with self.subTest(banner=banner, python=python):
                    self.assertEqual(toolchain.check(self.pinned_pdk, banner, python), [])


class PreflightAndRecord(unittest.TestCase):
    """The cli preflight and the record renderer act on the repo pins."""

    def setUp(self):
        self.pins = toolchain.load_pins(SIM)
        self.pinned_pdk = self.pins.get("pdk_version", "unknown")

    def preflight(self, pdk_version, allow_drift=False):
        banner = f"** {NGSPICE_47}"
        pdk = types.SimpleNamespace(version=pdk_version)
        with mock.patch.object(cli, "ngspice_version", return_value=banner), \
                contextlib.redirect_stderr(io.StringIO()):
            return cli._toolchain_preflight(pdk, allow_drift)

    def test_preflight_reports_the_repo_pins_as_satisfied(self):
        ngspice, summary = self.preflight(self.pinned_pdk)
        self.assertEqual(ngspice, f"** {NGSPICE_47}")
        self.assertEqual(summary["pins"], self.pins)
        self.assertEqual((summary["pinned"], summary["conforms"], summary["drift"]), (True, True, []))

    def test_preflight_refuses_drift_with_exit_3(self):
        self.assertEqual(self.preflight("open_pdks otherrev"), 3)

    def test_allowed_drift_is_recorded_in_the_summary(self):
        _, summary = self.preflight("open_pdks otherrev", allow_drift=True)
        self.assertEqual((summary["pinned"], summary["conforms"], summary["drift_allowed"]),
                         (True, False, True))
        self.assertEqual([d["tool"] for d in summary["drift"]], ["pdk"])

    def test_record_renders_the_pin_state(self):
        helper = test_corners_mimcap.MimcapReporting("test_matrix_conformance_requires_all_mimcap_corners")
        _, _, rec = helper._make_record(["mos_mimcap"])

        def render(summary):
            env = dict(rec["environment"], toolchain=summary)
            return report.render_markdown(dict(rec, environment=env))

        satisfied = toolchain.summary([], self.pins)
        drifts = toolchain.check("open_pdks otherrev", NGSPICE_47, "3.12", self.pins)
        drifted = toolchain.summary(drifts, self.pins, allowed=True)
        self.assertIn("- Toolchain pins: **satisfied**", render(satisfied))
        self.assertIn("- Toolchain pins: **DRIFTED**", render(drifted))
        self.assertNotIn("Toolchain pins", render({}))


if __name__ == "__main__":
    unittest.main()
