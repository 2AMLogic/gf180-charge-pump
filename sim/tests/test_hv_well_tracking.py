"""HV6 grid coverage and rejection of truncated, incomplete or cross-circuit measurements."""

import gzip
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

from sim.tests.support import load

ROOT = Path(__file__).resolve().parents[2]
STUDY = ROOT / "layout/hv/experiments/well-tracking"
bench = load("hv_well_tracking", STUDY / "screen.py")
SCHEMATIC = STUDY / "charge_pump_hv.spice"


class WellTrackingTests(unittest.TestCase):
    def test_patch_reproduces_the_measured_circuit(self):
        baseline = ROOT / "layout/hv/probes/shunt-repair/repair.spice"
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / SCHEMATIC.name
            subprocess.run(["patch", "--batch", "--fuzz=0", "-s", "-o", str(out),
                            str(baseline), str(STUDY / "repair.patch")], check=True)
            self.assertEqual(out.read_bytes(), SCHEMATIC.read_bytes())

    def test_grid_includes_every_load_and_charged_shutdown(self):
        cases = list(bench.CASES.values())
        self.assertEqual(len(cases), 50)
        self.assertNotIn(bench.STARTUP_ID, bench.CASES)
        self.assertNotIn(bench.POWERUP_ID, bench.CASES)
        deck, pairs, required, _, _ = bench.bench(bench.POWERUP_ID, SCHEMATIC.read_bytes())
        self.assertIn("vinput vdd 0 pwl(0 0 1e-07 3.3)", deck)
        self.assertIn("tran 0.2n 1e-05 0 0.2n", deck)
        self.assertTrue({"end_time", "idle_min", "idle_max", "vout_9p5us"} | pairs.keys <= required)
        for corner in bench.CORNERS:
            self.assertEqual({amps for name, mode, amps in cases if (name, mode) == (corner, "load")},
                             {0, 0.0001, 0.00025, 0.0005, 0.001})
        self.assertEqual({name for name, mode, _ in cases if mode == "disable"}, set(bench.compare.SENTINELS))

    def test_grid_summary_preserves_zero_load_and_shutdown_failures(self):
        cases = []
        for uid, (_, mode, _) in bench.CASES.items():
            cases.append({
                "id": uid, "mode": mode, "worst_forward": {"value_v": 0.1}, "exceedances": [],
                "derived": {"shutdown_pass": True},
                "measurements": {"hold_min": 8.1, "hold_max": 8.9, "all_max": 9.0,
                                 "settled_min": 8.2, "settled_max": 8.3},
            })
        by_id = {c["id"]: c for c in cases}
        by_id["hv-high_cold-i0"]["measurements"]["all_max"] = 9.51
        by_id["hv-low_line-i0p25"]["measurements"]["hold_min"] = 7.99
        by_id["hv-low_line-disable"].update(worst_forward={"value_v": 0.31}, exceedances=[{"metric": "db_forward"}])
        summary = bench.grid_summary(cases)
        self.assertFalse(summary["hv2_pass"])
        self.assertFalse(summary["hv3_pass"])
        self.assertEqual(summary["corners"]["high_cold"]["zero_load_peak_v"], 9.51)
        self.assertEqual(summary["worst_forward"]["id"], "hv-low_line-disable")
        self.assertEqual(summary["forward_exceedances"], 1)
        self.assertEqual(len(summary["corners"]["nominal"]["hv5_settled_v"]), 4)
        with self.assertRaisesRegex(ValueError, "every load"):
            bench.grid_summary(cases[:-1])

    def test_incomplete_fleet_run_is_not_published(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            (run / "report.json").write_text(json.dumps({"mode": "decks", "backend": "batch", "units": []}))
            output = run / "results"
            result = subprocess.run([sys.executable, str(STUDY / "screen.py"), "collect", str(SCHEMATIC),
                                     str(output), str(run)], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("incomplete fleet grid", result.stderr)
            self.assertFalse(output.exists())

    def test_resistance_screen_saves_every_segmented_terminal(self):
        circuit = bench.circuit_bytes(STUDY / "layout/resistance.spice.gz")
        for uid in (bench.STARTUP_ID, "hv-nominal-disable"):
            deck, pairs, _, _, _ = bench.bench(uid, circuit)
            chunks = [line.split()[1:] for line in deck.splitlines() if line.startswith("save ")]
            self.assertGreater(len(chunks), 1)
            self.assertLessEqual(max(map(len, chunks)), 256)
            saved = {vector for chunk in chunks for vector in chunk}
            self.assertTrue({f"v({n})" for n in pairs.nodes} <= saved)
            self.assertIn("i(vinput)", saved)

    def test_segmented_well_exceedances_include_each_affected_instance(self):
        circuit = bench.circuit_bytes(STUDY / "layout/resistance.spice.gz")
        folder = STUDY / "results/resistance-cold-startup"
        raw = gzip.decompress((folder / (bench.STARTUP_ID + ".log.gz")).read_bytes())
        row = bench.score(bench.STARTUP_ID, circuit, raw)
        wells = [e for e in row["exceedances"] if e["metric"] == "well_reverse"]
        self.assertEqual(48, len({e["instance"] for e in wells}))
        self.assertTrue(all(e["value_v"] > e["bound_v"] == 3.63 for e in wells))
        peak = max(wells, key=lambda e: e["value_v"])
        self.assertEqual([peak["value_v"], peak["instance"]], row["well_v"]["03v3"])
        self.assertEqual(json.loads((folder / "measurements.json").read_bytes())["cases"][0]["exceedances"], wells)

    def test_extraction_replay_rejects_a_different_circuit(self):
        gds = STUDY / "layout/charge_pump_hv.gds"
        with self.assertRaisesRegex(ValueError, "differs from the stream"):
            bench.document(SCHEMATIC.read_bytes(), {}, "local", gds)

    def test_shutdown_probes_both_junctions_and_all_stress_classes(self):
        uid = "hv-nominal-disable"
        circuit = SCHEMATIC.read_bytes()
        deck, pairs, required, _, _ = bench.bench(uid, circuit)
        self.assertIn("tran 0.5n 151.002u 0 1n", deck)
        self.assertTrue(pairs.keys <= required)
        self.assertTrue(pairs.caps)
        self.assertTrue(pairs.bipolar)
        pair_set = set(pairs.pairs)
        for _, nets in pairs.devices.values():
            for terminal in (0, 2):
                if nets[terminal] != nets[3]:
                    self.assertIn((nets[terminal], nets[3]), pair_set)
        folder = STUDY / "results/schematic-shutdown"
        raw = gzip.decompress((folder / (uid + ".log.gz")).read_bytes())
        record = bench.score(uid, circuit, raw)
        stored = json.loads((folder / "measurements.json").read_bytes())["cases"][0]
        self.assertEqual(stored, json.loads(json.dumps(record)))
        peak = record["worst_forward"]
        self.assertIn(peak["metric"], bench.compare.FORWARD_METRICS)
        self.assertIn(peak["instance"], pairs.devices)
        self.assertAlmostEqual(peak["value_v"], max(group[m][0] for group in record["mos_v"].values()
                                                   for m in bench.compare.FORWARD_METRICS))
        with self.assertRaisesRegex(ValueError, "different circuit"):
            bench.score(uid, circuit + b"* another revision\n", raw)
        with self.assertRaisesRegex(ValueError, "Missing"):
            bench.score(uid, circuit, re.sub(rb"^pair0_max = [^\n]+\n", b"", raw, flags=re.M))
        with self.assertRaisesRegex(ValueError, "incomplete transient"):
            bench.score(uid, circuit, re.sub(rb"^end_time\s*=\s*[^\n]+", b"end_time = 0.0001", raw, flags=re.M))
        with self.assertRaisesRegex(ValueError, "incomplete ngspice"):
            bench.score(uid, circuit, raw.replace(b"ngspice-47 done", b""))
