"""Verify that the HV8 collector only publishes complete, input-bound evidence."""

import gzip
import json
import subprocess
import sys
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from sim.tests.support import ROOT, load


with patch.dict(sys.modules), patch.object(sys, "path", list(sys.path)):
    load("compare", ROOT / "sim/hv-variant/compare.py", register=True)
    bench = load("cold_start_repair", ROOT / "layout/hv/probes/cold-start-repair/bench.py")


class ColdStartArchive(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.run = self.root / "run"
        self.run.mkdir()
        self.record = self.root / "measurements.json"
        self.logs = self.root / "logs"
        self.cases = [unit for unit in bench.units() if unit[1:3] == ("baseline", "nominal")]
        units = patch.object(bench, "units", return_value=self.cases)
        units.start()
        self.addCleanup(units.stop)
        self.decks = {}
        # Exercise the collector with the original model for these archived fixture logs.
        fixture = bench.HERE / "pre-keeper"
        inputs = patch.dict(bench.NETLISTS, baseline=fixture / "baseline.spice")
        inputs.start()
        self.addCleanup(inputs.stop)
        model = bench.netlist_bytes("baseline")
        units = []
        for uid, circuit, sentinel, case in self.cases:
            deck = bench.build_deck(circuit, sentinel, case)[0].encode()
            include = f"{circuit}.spice"
            self.decks[uid] = (deck, include, model)
            folder = self.run / uid
            folder.mkdir()
            (folder / "deck.cir").write_bytes(deck)
            (folder / include).write_bytes(model)
            (folder / "unit.json").write_text(
                json.dumps({"key": {"includes": {include: sha256(model).hexdigest()}}}))
            (folder / "stdout").write_bytes(gzip.decompress((fixture / "logs" / f"{uid}.log.gz").read_bytes()))
            (folder / "stderr").write_bytes(b"")
            units.append({"id": uid, "status": "pass", "deck": "deck.cir", "deck_sha256": sha256(deck).hexdigest(),
                          "stdout": f"{uid}/stdout", "stderr": f"{uid}/stderr", "engine_version": 47})
        self.report_path = self.run / "report.json"
        self.report = {"mode": "decks", "backend": "batch", "units": units}
        self.report_path.write_text(json.dumps(self.report))

    def collect(self):
        return bench.archive([self.run], self.decks, self.record, self.logs, bench.record_of, bench.cold_hashes())

    def snapshot(self):
        return self.record.read_bytes(), {path.name: path.read_bytes() for path in self.logs.iterdir()}

    def test_stale_fleet_inputs_are_rejected_before_replacing_evidence(self):
        self.collect()
        original = self.snapshot()
        uid = self.cases[-1][0]
        folder = self.run / uid
        for name in ("deck.cir", "baseline.spice", "unit.json", "../report.json"):
            path = folder / name
            previous = path.read_bytes()
            if name == "unit.json":
                raw = b'{"key":{"includes":{"baseline.spice":"stale"}}}'
            elif name == "../report.json":
                report = json.loads(previous)
                report["units"][-1]["deck_sha256"] = "stale"
                raw = json.dumps(report).encode()
            else:
                raw = b"stale"
            with self.subTest(name=name):
                path.write_bytes(raw)
                with self.assertRaisesRegex(ValueError, f"{uid}: deck, device model or engine differs"):
                    self.collect()
                self.assertEqual(self.snapshot(), original)
            path.write_bytes(previous)

    def test_bad_log_or_failed_unit_preserves_prior_record(self):
        self.collect()
        original = self.snapshot()
        uid = self.cases[-1][0]
        stdout = self.run / uid / "stdout"
        previous = stdout.read_bytes()
        stdout.write_bytes(b"incomplete log")
        with self.assertRaisesRegex(ValueError, "Missing or non-finite"):
            self.collect()
        self.assertEqual(self.snapshot(), original)
        stdout.write_bytes(previous)

        self.report["units"][-1]["status"] = "error"
        self.report_path.write_text(json.dumps(self.report))
        with self.assertRaisesRegex(ValueError, f"cases without a passing run: .*{uid}"):
            self.collect()
        self.assertEqual(self.snapshot(), original)

        self.report["units"][-1]["status"] = "pass"
        self.report_path.write_text(json.dumps(self.report))
        stdout.write_bytes(previous + b"\nnew complete run\n")
        self.collect()
        self.assertTrue(original[1].items() <= self.snapshot()[1].items())
        bench.verify_archive(self.record, self.logs, bench.record_of, bench.cold_hashes(), self.decks.keys())


class PhysicalDeviceComparison(unittest.TestCase):
    def test_replay_prior_grid_and_every_local_probe(self):
        bench.check_prior_grid()
        bench.check_probe(bench.PRIOR_PROBE, archive=bench.PRIOR_PROBE)
        bench.check_probe(bench.HERE / "baseline-high-cold-uic", archive=bench.BASELINE)
        bench.check_probe()

    def test_candidate_and_release_regenerate_the_schematics_of_their_respective_streams(self):
        bench.check_schematic_streams()
        for name in ("baseline", "schematic"):
            path = bench.NETLISTS[name]
            subprocess.run([sys.executable, path.with_name("generate_netlist.py"), "--hv", "--check"],
                           check=True, capture_output=True)
        with patch.dict(bench.NETLISTS, schematic=bench.NETLISTS["baseline"]):
            with self.assertRaisesRegex(ValueError, "schematic and layout differ"):
                bench.check_schematic_streams()
        self.assertEqual(bench.compare.RECORD.parent, bench.HERE / "schematic")
        self.assertEqual(bench.routed.compare.RECORD.parent, bench.BASELINE / "schematic")

    def test_nominal_load_logs_replay_and_cannot_be_rebound_to_an_old_circuit(self):
        bench.check_loaded()
        circuit = "extracted"
        archive = bench.ACTIVE_PROBE / circuit
        raw = gzip.decompress((archive / "ngspice.log.gz").read_bytes())
        deck = bench.active_probe_deck(circuit)[0].encode()
        with tempfile.TemporaryDirectory() as temp:
            destination = Path(temp) / "result"
            with self.assertRaisesRegex(ValueError, "different deck or circuit"):
                bench.publish_active_probe(circuit, destination, raw, deck, bench.netlist_bytes("baseline_extracted"))
            self.assertFalse(destination.exists())

    def test_matching_lvs_names_distinguish_inherited_and_new_violations(self):
        names = bench.extracted_names()
        before = json.loads((bench.HERE / "baseline-high-cold-uic/measurements.json").read_text())["exceedances"]
        after = json.loads((bench.PROBE / "measurements.json").read_text())["exceedances"]
        self.assertEqual((len(before), len(after)), (95, 3))
        self.assertEqual(bench.stress_added(before, after, names), [])
        same_number = {row["instance"] for row in after}
        different_devices = [row for row in before if row["instance"] in same_number]
        self.assertEqual(bench.stress_added(different_devices, after, names), after)

    def test_routed_grid_pairs_load_and_disable_with_the_correct_baseline(self):
        specs = list(bench.routed_specs())
        self.assertEqual(len(specs), 33)
        corners = set(bench.compare.SENTINELS) | set(bench.routed.ADDED)
        for mode, control_corners in (("load", corners), ("shutdown", set(bench.compare.SENTINELS))):
            rows = [row for row in specs if row[1] == mode]
            for baseline in (False, True):
                selected = [row for row in rows if row[0].startswith("baseline-") == baseline]
                self.assertEqual({row[2] for row in selected}, control_corners)
                for _, _, _, _, deck, include, model in selected:
                    self.assertIn(f'.include "{include}"', deck)
                    self.assertEqual(model, bench.netlist_bytes("baseline_extracted" if baseline else "extracted"))
                    if mode == "load":
                        self.assertIn("meas tran input_current AVG i(vinput)", deck)
                        self.assertIn("meas tran a_fall WHEN a50=0", deck)
                        vector = bench.active_load.pullup_vector(bench.netlist_bytes("extracted"))
                        self.assertEqual(vector in deck, not baseline)

    def test_active_load_delivered_power_and_signed_clock_overlap(self):
        log = """input_current = -0.001
output_mean = 8.5
pullup_current = 0.00005
a_high = 1.805e-5
a_fall = 1.8101e-5
b_low = 1.8098e-5
b_rise = 1.8100e-5
b_high = 1.8103e-5
b_fall = 1.8150e-5
a_low = 1.8151e-5
a_rise = 1.8152e-5
a_next_high = 1.8155e-5
"""
        row = bench.active_load.metrics(log, 3.3, gated=True)
        self.assertAlmostEqual(row["efficiency_fraction"], 8.5 * 250e-6 / (3.3 * 1e-3))
        self.assertEqual(row["en_pullup_current_a"], 50e-6)
        for key, expected_ns in (("clka_rise_10_90_s", 4), ("clkb_rise_10_90_s", 5),
                                 ("a_to_b_gap_50_s", -1), ("b_to_a_gap_50_s", 2)):
            self.assertAlmostEqual(row[key] * 1e9, expected_ns)
        with self.assertRaisesRegex(ValueError, "pullup_current"):
            bench.active_load.metrics(log.replace("pullup_current", "missing"), 3.3, gated=True)
        missing = log.replace("a_next_high = 1.8155e-5", "")
        with self.assertRaisesRegex(ValueError, "missing clock measurements"):
            bench.active_load.metrics(missing, 3.3, gated=True)
        stalled = missing + " meas tran a_next_high when a90=0 rise=1 td=1.815e-5 failed!\n"
        self.assertEqual(bench.active_load.metrics(stalled, 3.3, gated=True)["unmeasured_clock_edges"],
                         ["a_next_high"])


class RoutedDecks(unittest.TestCase):
    def test_the_renderer_rejects_a_stale_extraction_before_writing_decks(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "capacitance.source.json"
            data = json.loads(bench.CAPACITANCE_SOURCE.read_text())
            data["gds_sha256"] = "0" * 64
            source.write_text(json.dumps(data))
            output = Path(temp) / "decks"
            with patch.object(bench, "CAPACITANCE_SOURCE", source):
                with self.assertRaisesRegex(ValueError, "do not match the extraction record"):
                    bench.render(output)
            self.assertFalse(output.exists())

    def test_enable_time_runs_at_zero_load_at_each_sentinel(self):
        pairs = bench.routed_pairs()
        sentinels = {corner for _, mode, corner in bench.routed_units() if mode == "entry"}
        self.assertEqual(sentinels, bench.compare.SENTINELS.keys())
        for corner in sentinels:
            with self.subTest(corner=corner):
                deck = bench.routed_deck("entry", corner, pairs)
                loads = [line for line in deck.splitlines() if line.startswith("iload ")]
                self.assertEqual(loads, ["iload out 0 0"])
                self.assertIn(bench.ENTRY.strip(), deck.splitlines())

    def test_shutdown_measures_terminal_stress_through_the_charged_hold(self):
        pairs = bench.routed_pairs()
        deck = bench.routed_deck("shutdown", "nominal", pairs)
        lines = deck.splitlines()
        self.assertEqual(next(line for line in lines if line.startswith("tran ")), "tran 0.5n 151.002u 0 1n")
        self.assertIn("meas tran end_hold_max MAX v(out) from=101.002u to=151.002u", lines)
        self.assertTrue(set(pairs.lines) <= set(lines))
        saved = next(line.split()[1:] for line in lines if line.startswith("save "))
        self.assertTrue({f"v({node})" for node in pairs.nodes if node != "0"} <= set(saved))


if __name__ == "__main__":
    unittest.main()
