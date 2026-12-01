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


class StripPins(unittest.TestCase):
    """strip_pins(): the key-shape half of validate_pins, shared with a sibling pin file (#168)."""

    def test_returns_the_pins_without_commentary_keys(self):
        pins = {"pdk_version": "open_pdks x", "_comment": ["why"], "_": 1}
        self.assertEqual(toolchain.strip_pins(pins, "pins", toolchain.PIN_KEYS), {"pdk_version": "open_pdks x"})

    def test_non_object_and_non_string_keys_are_refused(self):
        for pins, needle in (([45], "pins must contain a JSON object"), ({1: "x"}, "pins: pin key 1 must be a string")):
            with self.subTest(pins=pins), self.assertRaisesRegex(toolchain.PinsError, needle):
                toolchain.strip_pins(pins, "pins", toolchain.PIN_KEYS)

    def test_unknown_key_is_refused_naming_the_allowed_keys(self):
        with self.assertRaisesRegex(toolchain.PinsError, "unknown pin key 'ngspice'.*expected one of pdk_version, "
                                                         "ngspice_min_major, python_min"):
            toolchain.strip_pins({"ngspice": 45}, "pins", toolchain.PIN_KEYS)

    def test_the_keys_argument_decides_what_is_known(self):
        """A sibling pin file reuses the skeleton with its own key set rather than a copy of it."""
        layout_keys = ("klt_version", "drc_deck_hash")
        self.assertEqual(toolchain.strip_pins({"klt_version": "0.9.2", "_comment": []}, "layout", layout_keys),
                         {"klt_version": "0.9.2"})
        with self.assertRaisesRegex(toolchain.PinsError, "layout: unknown pin key 'pdk_version'"):
            toolchain.strip_pins({"pdk_version": "open_pdks x"}, "layout", layout_keys)

    def test_validate_pins_is_strip_pins_plus_the_field_checks(self):
        pins = {"pdk_version": "open_pdks x", "_comment": []}
        self.assertEqual(toolchain.validate_pins(pins), toolchain.strip_pins(pins, "pins", toolchain.PIN_KEYS))
        with self.assertRaisesRegex(toolchain.PinsError, "must contain a JSON object"):
            toolchain.validate_pins([45])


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

    def test_unreadable_pin_file_is_a_pins_error_naming_the_file(self):
        """The OSError arm a sibling pin file (layout/toolchain.json) inherits through the shared loader (#168)."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / toolchain.PINS_FILENAME
            path.write_text('{"pdk_version": "open_pdks x"}')
            path.chmod(0o000)
            with self.assertRaisesRegex(toolchain.PinsError, f"{path} cannot be read"):
                toolchain.load_pins(Path(tmp))

    def test_validate_hook_lets_a_sibling_pin_file_reuse_the_loader(self):
        """#168: another pin file loads through the same reader with its own key set and field checks."""
        calls = []

        def validate(pins, source="pins"):
            calls.append((pins, source))
            return toolchain.strip_pins(pins, source, ("klt_version",))

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / toolchain.PINS_FILENAME
            path.write_text('{"klt_version": "0.9.2", "_comment": ["why"]}')
            self.assertEqual(toolchain.load_pins(Path(tmp), validate=validate), {"klt_version": "0.9.2"})
            self.assertEqual(calls, [({"klt_version": "0.9.2", "_comment": ["why"]}, str(path))])
            with self.assertRaisesRegex(toolchain.PinsError, "unknown pin key 'klt_version'"):
                toolchain.load_pins(Path(tmp))

    def test_validate_hook_sees_neither_an_absent_nor_a_malformed_file(self):
        def validate(pins, source="pins"):
            self.fail("an absent or malformed file is settled before any validator runs")

        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(toolchain.load_pins(Path(tmp), validate=validate), {})
            (Path(tmp) / toolchain.PINS_FILENAME).write_text("{")
            with self.assertRaisesRegex(toolchain.PinsError, "is not valid JSON"):
                toolchain.load_pins(Path(tmp), validate=validate)

    def test_validate_hook_errors_pass_through_as_the_default_ones_do(self):
        def validate(pins, source="pins"):
            raise toolchain.PinsError(f"{source}: refused by the hook")

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / toolchain.PINS_FILENAME
            path.write_text('{"pdk_version": "open_pdks x"}')
            with self.assertRaisesRegex(toolchain.PinsError, f"{path}: refused by the hook"):
                toolchain.load_pins(Path(tmp), validate=validate)


class VersionTuple(unittest.TestCase):
    """version_tuple(): the one dotted-version parser, shared with the layout pin instead of a second copy (#168)."""

    def test_dotted_versions_parse_to_int_tuples(self):
        for text, expected in (("3", (3,)), ("3.12", (3, 12)), ("0.30.14", (0, 30, 14)), (46, (46,))):
            with self.subTest(text=text):
                self.assertEqual(toolchain.version_tuple(text), expected)

    def test_suffixes_do_not_raise_where_the_layout_copy_did(self):
        """Layout only ever passes _DOTTED strings, so sharing this parser changes nothing there; the
        pre-existing semantics (every digit of a chunk, not just its leading run) are pinned here regardless."""
        for text, expected in (("3.12.0rc1", (3, 12, 1)), ("0.30.14.dev5", (0, 30, 14, 5))):
            with self.subTest(text=text):
                self.assertEqual(toolchain.version_tuple(text), expected)

    def test_the_private_name_is_kept_as_an_alias(self):
        self.assertIs(toolchain._version_tuple, toolchain.version_tuple)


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
