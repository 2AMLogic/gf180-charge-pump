"""Committed DRC evidence, runner checks and stream freshness for the pinned GF180 deck."""

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "layout"))
import run_drc  # noqa: E402
import toolchain_pin  # noqa: E402
from sim.harness import simgate  # noqa: E402
from sim.harness.strict_json import no_duplicate_keys  # noqa: E402
from sim.tests.test_layout import LAYOUT, STREAM, record  # noqa: E402
from sim.tests.test_layout_toolchain import DECK_HASH, OTHER_DECK_HASH, fake_klt  # noqa: E402

REPORT = LAYOUT / "reports/drc.json"
CONTROL = LAYOUT / "reports/negative_control.gds"
BEFORE_FIX = LAYOUT / "reports/drc-54-stream-before-fix.json"


def report(path=REPORT):
    return json.loads(path.read_text(), object_pairs_hook=no_duplicate_keys)


class DrcReport(unittest.TestCase):
    """The committed T1 item 3 evidence binds the committed stream and the pinned deck, and states its gaps."""

    def test_report_binds_the_record_stream_and_the_pinned_deck_and_tools(self):
        data, rec, pins = report(), record(), toolchain_pin.load_pins()
        self.assertEqual(data["file"], {"path": rec["stream"]["path"], "scope": "repo"})
        self.assertEqual(data["provenance"]["input"]["content_hash"], "sha256:" + rec["stream"]["sha256"])
        self.assertEqual(data["provenance"]["deck"],
                         {"name": "gf180mcu", "content_hash": pins["drc_deck_hash"], "released": True})
        self.assertEqual(data["provenance"]["klt_version"], pins["klt_version"])
        self.assertEqual(data["provenance"]["klt_git_commit"], pins["klt_last_verified_commit"])
        self.assertEqual(data["provenance"]["klayout_version"], pins["klayout_package_exact"])
        self.assertIs(data["provenance"]["klayout_version_mismatch"], True)
        for needle in ("/home/", "/tmp/", "2026-"):
            self.assertNotIn(needle, REPORT.read_text())

    def test_report_is_clean_without_a_waiver_after_passing_its_negative_control(self):
        data = report()
        self.assertEqual((data["status"], data["violation_count"], data["rule_counts"], data["violations"]),
                         ("clean", 0, {}, []))
        control = data["negative_control"]
        self.assertEqual((control["file"], control["status"]), ("layout/reports/negative_control.gds", "passed"))
        self.assertEqual(control["expected_categories"], list(run_drc.CONTROL_CATEGORIES))
        self.assertTrue(set(run_drc.CONTROL_CATEGORIES) <= set(control["rules_found"]), control)
        self.assertEqual(control["violation_count"], len(control["rules_found"]))
        self.assertNotIn("waivers", data["provenance"])

    def test_report_states_the_decks_coverage_gaps(self):
        coverage = report()["coverage"]
        self.assertEqual(len(coverage["rules_checked"]) + len(coverage["rules_skipped"]), 126)
        self.assertEqual(coverage["inapplicable"],
                         [{"id": rule, "reason": "no_applicable_geometry"} for rule in coverage["rules_skipped"]])
        self.assertEqual(coverage["layers_in_stream_without_rules"], ["34/10", "81/10", "118/5"])
        self.assertEqual(len(coverage["unmodeled_rules"]), 210)
        self.assertEqual(sum(rule.endswith("_MV") for rule in coverage["unmodeled_rules"]), 35)
        self.assertEqual([warning["marker"] for warning in coverage["voltage_domain_warnings"]], ["55/0"])
        self.assertEqual(len(coverage["deck_scope"]), 19)
        self.assertFalse(coverage["nothing_checked"])
        # the intra-cell routing (#116) gives the Metal2-Metal5 and Via rules geometry; MetalTop and PAD stay unjudged
        self.assertTrue({"metaltop.width.1", "metaltop.space.1", "pad.ongrid.1", "pad.enclosing.metal5.1"}
                        <= set(coverage["rules_skipped"]))
        self.assertTrue({"metal2.width.1", "metal3.space.1", "via1.width.1"} <= set(coverage["rules_checked"]))
        self.assertEqual((len(coverage["rules_checked"]), len(coverage["rules_skipped"])), (89, 37))
        # the deck carries no density or antenna rule at all
        self.assertFalse([rule for rule in coverage["rules_checked"] + coverage["rules_skipped"] + coverage["unmodeled_rules"]
                          if "dens" in rule or "ant" in rule])

    def test_before_fix_record_is_the_superseded_verdict_on_the_54_stream(self):
        before, data = report(BEFORE_FIX), report()
        self.assertEqual((before["status"], before["violation_count"]),
                         ("violations", sum(before["rule_counts"].values())))
        self.assertEqual(before["provenance"]["input"]["content_hash"],
                         "sha256:fd759bc880feb087894c4bc50ae132da4f24dc219d311f84d1748f7036ba17ed")
        self.assertNotEqual(before["provenance"]["input"]["content_hash"], data["provenance"]["input"]["content_hash"])
        self.assertEqual((before["deck"], before["provenance"]["deck"]), (data["deck"], data["provenance"]["deck"]))
        ongrid = {rule: count for rule, count in before["rule_counts"].items() if rule.endswith(".ongrid.1")}
        spacing = {rule: count for rule, count in before["rule_counts"].items() if not rule.endswith(".ongrid.1")}
        self.assertEqual((len(ongrid), sum(ongrid.values())), (17, 1418580))
        self.assertEqual((len(spacing), sum(spacing.values())), (12, 265))
        self.assertEqual(set(before["rule_counts"]) & set(data["rule_counts"]), set())
        self.assertNotIn("negative_control", before)

    @simgate.requires_layout()
    def test_committed_drc_report_is_fresh_and_a_changed_stream_is_rejected(self):
        import klayout.db as db  # noqa: PLC0415

        self.assertEqual(run_drc.check(), [])
        with tempfile.TemporaryDirectory() as temp:
            copy = Path(temp)
            (copy / "report.json").write_bytes(REPORT.read_bytes())
            shutil.copy(STREAM, copy / "same.gds")
            layout = db.Layout()
            layout.read(str(STREAM))
            layout.cell("CHARGE_PUMP").shapes(layout.layer(34, 0)).insert(db.Box(0, 0, 1000, 1000))
            layout.write(str(copy / "changed.gds"))
            for name, status, line in (("same.gds", 0, "[OK] provenance.input.content_hash"),
                                       ("changed.gds", 3, "[DRIFTED] provenance.input.content_hash"),
                                       ("missing.gds", 3, "actual:   None")):
                with self.subTest(name=name):
                    result = subprocess.run(["klt", "drc", "--check", str(copy / "report.json"), str(copy / name)],
                                            cwd=ROOT, text=True, capture_output=True, check=False)
                    self.assertEqual(result.returncode, status, result.stdout + result.stderr)
                    self.assertIn(line, result.stdout)
                    self.assertIn("[OK] provenance.deck.content_hash", result.stdout)
        self.assertEqual(run_drc.drc_argv(("klt",), CONTROL), [
            "klt", "drc", "--deck", "gf180mcu", "--top", "CHARGE_PUMP",
            "--negative-control", "layout/reports/negative_control.gds",
            "--negative-control-categories", "comp.width.1,metal1.width.1", "--format", "json",
            "layout/charge_pump.gds",
        ])


class DrcRunner(unittest.TestCase):
    """layout/run_drc.py issues one pinned invocation and refuses any report that is not bound."""

    tempdir = None

    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=self.tempdir)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.report_path, self.control = self.root / "drc.json", self.root / "negative_control.gds"
        self.control.write_bytes(b"control")
        # the report the stand-in serves: the committed one, naming this test's control path
        self.served = {**report(), "negative_control": {**report()["negative_control"], "file": run_drc.rel(self.control)}}
        for name, replacement in (("write_negative_control", lambda path: path.write_bytes(b"control")),
                                  ("fresh_control", lambda: b"control")):
            patcher = patch.object(run_drc, name, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)

    @staticmethod
    def text(served):
        return json.dumps(served, indent=2) + "\n"

    def klt(self, served=None, *, again=None, deck_hash=DECK_HASH, released=True, rules_count=126,
            check_exit=0, run_exit=0):
        """Extend the pin checks with rule listing, report checking and a canned negative-control run."""
        branches = f'''elif "--list-rules" in args:
    print(json.dumps({{"rule_count": {rules_count}, "provenance": {{"deck": {{"content_hash": {deck_hash!r}}}}}}}))
elif "--check" in args:
    print("status: " + {("match" if check_exit == 0 else "drifted")!r})
    sys.exit({check_exit})
elif "--negative-control" in args:
    runs = Path(__file__).with_name("runs")
    text = {self.text(self.served if served is None else served)!r}
    if runs.exists() and {again is not None!r}:
        text = {self.text(again)!r}
    runs.touch()
    Path(args[args.index("-o") + 1]).write_text(text)
    print(text, end="")
    sys.exit({run_exit})
'''
        script = fake_klt(self.root, deck_hash=deck_hash, released=released, log_calls=True, extra_branches=branches)
        return (sys.executable, str(script))

    def calls(self):
        log = self.root / "calls.log"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def test_run_issues_one_invocation_with_the_negative_control_then_verifies_it(self):
        found = run_drc.run(self.klt(), self.report_path, self.control)
        self.assertEqual(found, self.served)
        self.assertEqual(json.loads(self.report_path.read_text()), self.served)
        self.assertEqual(self.calls()[4], ["deck", "hash", "--deck", "gf180mcu", "--format", "json"])
        self.assertEqual(self.calls()[-3:], [
            ["drc", "--deck", "gf180mcu", "--top", "CHARGE_PUMP", "--negative-control", run_drc.rel(self.control),
             "--negative-control-categories", "comp.width.1,metal1.width.1", "--format", "json",
             "-o", run_drc.rel(self.report_path), "layout/charge_pump.gds"],
            ["drc", "--deck", "gf180mcu", "--list-rules", "--format", "json"],
            ["drc", "--check", run_drc.rel(self.report_path)],
        ])

    def test_another_deck_stops_before_any_drc_runs(self):
        for label, knobs, needle in (("other deck", dict(deck_hash=OTHER_DECK_HASH), "pinned " + DECK_HASH),
                                     ("unreleased deck", dict(released=False), "released deck")):
            with self.subTest(label=label), self.assertRaisesRegex(toolchain_pin.ToolchainDrift, needle):
                run_drc.run(self.klt(**knobs), self.report_path, self.control)
        self.assertFalse([call for call in self.calls() if "--negative-control" in call])

    def test_a_report_not_bound_to_the_stream_deck_control_or_rule_list_is_refused(self):
        cases = {
            "provenance.input.content_hash": lambda r: r["provenance"]["input"].update(content_hash="sha256:" + "0" * 64),
            "provenance.deck": lambda r: r["provenance"]["deck"].update(content_hash=OTHER_DECK_HASH),
            "provenance.klt_version": lambda r: r["provenance"].update(klt_version="0.9.3.dev1"),
            "provenance.klayout_version": lambda r: r["provenance"].update(klayout_version="0.30.13"),
            "negative_control.status": lambda r: r["negative_control"].update(status="failed"),
            "negative_control.expected_categories": lambda r: r["negative_control"].update(expected_categories=[]),
            "negative_control.rules_found": lambda r: r["negative_control"].update(rules_found=["comp.width.1"]),
            "negative_control.file": lambda r: r["negative_control"].update(file="elsewhere.gds"),
            "coverage.rules_checked + rules_skipped": lambda r: r["coverage"]["rules_skipped"].pop(),
            "coverage.nothing_checked": lambda r: r["coverage"].update(nothing_checked=True),
            "rule_counts within coverage.rules_checked": lambda r: r.update(rule_counts={"metaltop.width.1": 1}, violation_count=1),
            "violation_count": lambda r: r.update(violation_count=3),
            "not on layout/charge_pump.gds": lambda r: r.update(file={"path": "other.gds", "scope": "repo"}),
        }
        for needle, change in cases.items():
            with self.subTest(needle=needle):
                served = json.loads(self.text(self.served))
                change(served)
                with self.assertRaisesRegex(run_drc.DrcError, re.escape(needle)):
                    run_drc.run(self.klt(served=served), self.report_path, self.control)
        with self.assertRaisesRegex(run_drc.DrcError, re.escape("coverage.rules_checked + rules_skipped is 126, expected 125")):
            run_drc.run(self.klt(rules_count=125), self.report_path, self.control)

    def test_a_violating_report_is_still_written_and_a_failed_tool_is_an_error(self):
        served = {**self.served, "status": "violations", "violation_count": 1, "rule_counts": {"metal1.width.1": 1},
                  "violations": [{"rule": "metal1.width.1"}]}
        found = run_drc.run(self.klt(served=served, run_exit=3), self.report_path, self.control)
        self.assertEqual((found["status"], json.loads(self.report_path.read_text())["violation_count"]), ("violations", 1))
        with self.assertRaisesRegex(RuntimeError, "klt drc exited 1"):
            run_drc.run(self.klt(run_exit=1), self.report_path, self.control)
        with self.assertRaisesRegex(run_drc.DrcError, "does not pass `klt drc --check`"):
            run_drc.run(self.klt(check_exit=3), self.report_path, self.control)

    def test_check_names_each_drift(self):
        run_drc.run(self.klt(), self.report_path, self.control)
        self.assertEqual(run_drc.check(self.klt(), self.report_path, self.control), [])
        self.assertEqual(run_drc.check(self.klt(), self.report_path, self.control, rerun=True), [])
        self.assertEqual(self.calls()[-1][:4], ["drc", "--deck", "gf180mcu", "--top"])
        self.control.write_bytes(b"tampered")
        self.assertEqual(run_drc.check(self.klt(), self.report_path, self.control),
                         [f"{self.control}: differs from the control layout/run_drc.py draws"])
        self.control.write_bytes(b"control")
        stale = json.loads(self.text(self.served))
        stale["provenance"]["input"]["content_hash"] = "sha256:" + "1" * 64
        self.report_path.write_text(self.text(stale))
        with self.assertRaisesRegex(run_drc.DrcError, "provenance.input.content_hash"):
            run_drc.check(self.klt(), self.report_path, self.control)
        self.report_path.write_text(self.text(self.served))
        self.assertEqual(run_drc.check(self.klt(check_exit=3), self.report_path, self.control),
                         [f"{self.report_path}: no longer consistent with the stream or deck it names (`klt drc --check`)"])
        dirty = json.loads(self.text(self.served))
        dirty["status"], dirty["violation_count"], dirty["rule_counts"] = "violations", 1, {dirty["coverage"]["rules_checked"][0]: 1}
        self.report_path.write_text(self.text(dirty))
        self.assertEqual(run_drc.check(self.klt(), self.report_path, self.control),
                         [f"{self.report_path}: status 'violations' with 1 violations, not clean"])
        self.report_path.write_text(self.text(self.served))
        again = json.loads(self.text(self.served))
        again["coverage"]["rules_skipped"] = []
        self.assertEqual(run_drc.check(self.klt(again=again), self.report_path, self.control, rerun=True),
                         [f"{self.report_path}: differs from a fresh run of the same deck on the same stream"])
        missing = self.root / "missing.json"
        self.assertEqual(run_drc.check(self.klt(), missing, self.control), [f"{missing}: missing (run python3 layout/run_drc.py)"])
        self.assertEqual(run_drc.check(self.klt(), self.report_path, self.root / "missing.gds"),
                         [f"{self.root / 'missing.gds'}: missing (run python3 layout/run_drc.py)"])


class DrcRunnerInCheckout(DrcRunner):
    """The same runner from a temporary directory inside the checkout, where the control and the report are named repo-relative."""

    tempdir = ROOT


if __name__ == "__main__":
    unittest.main()
