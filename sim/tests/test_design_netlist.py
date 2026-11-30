"""Selected design netlist: regeneration, sentinel simulation and the comparison record (issue #53)."""

import gzip
import hashlib
import json
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "sim"
sys.path.insert(0, str(SIM))
sys.path.insert(0, str(SIM / "topology-compare"))
import compare
from harness import pdk
from harness.simgate import requires_sim
from harness.strict_json import no_duplicate_keys
from harness.terminal_stress import inventory

DESIGN = ROOT / "design"
GENERATOR = DESIGN / "generate_netlist.py"
NETLIST = DESIGN / "charge_pump.spice"
RECORD = SIM / "topology-compare/records/comparison.json"
SELECTION = DESIGN / "topology-selection.md"
SHUNT_LINE = "xsh ref vr vout vss regshunt"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def record():
    return json.loads(RECORD.read_text(), object_pairs_hook=no_duplicate_keys)


def _can_simulate():
    try:
        pdk.find_pdk(SIM)
    except (pdk.PdkNotFound, pdk.PdkConfigError):
        return False
    return shutil.which("ngspice") is not None


def run_generator(*argv, cwd=ROOT):
    return subprocess.run([sys.executable, str(GENERATOR), *argv], cwd=cwd,
                          capture_output=True, text=True, check=False)


class Regeneration(unittest.TestCase):
    def test_check_passes_on_the_committed_netlist(self):
        result = run_generator("--check")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_check_fails_on_a_mutated_copy(self):
        with tempfile.TemporaryDirectory() as temp:
            copy = Path(temp) / "design"
            shutil.copytree(DESIGN, copy, ignore=shutil.ignore_patterns("__pycache__"))
            mutated = copy / "charge_pump.spice"
            text = mutated.read_text()
            self.assertEqual(text.count("c_width=40u m=109"), 1)
            mutated.write_text(text.replace("c_width=40u m=109", "c_width=40u m=108"))
            result = subprocess.run([sys.executable, str(copy / "generate_netlist.py"), "--check"],
                                    capture_output=True, text=True, check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("charge_pump.spice", result.stderr)
            self.assertIn("differs", result.stderr)

    def test_check_fails_when_the_netlist_is_missing(self):
        with tempfile.TemporaryDirectory() as temp:
            copy = Path(temp) / "design"
            shutil.copytree(DESIGN, copy, ignore=shutil.ignore_patterns("__pycache__"))
            (copy / "charge_pump.spice").unlink()
            result = subprocess.run([sys.executable, str(copy / "generate_netlist.py"), "--check"],
                                    capture_output=True, text=True, check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("missing", result.stderr)

    def test_generator_rewrites_byte_identical_netlist(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "out.spice"
            self.assertEqual(run_generator("--output", str(target)).returncode, 0)
            self.assertEqual(target.read_bytes(), NETLIST.read_bytes())
            self.assertEqual(runpy.run_path(str(GENERATOR))["netlist"](), NETLIST.read_text())

    def test_netlist_has_no_timestamp_or_host_path(self):
        text = NETLIST.read_text()
        for needle in ("/home/", "/tmp/", "/Users/", "2026-", "Generated on"):
            self.assertNotIn(needle, text)


class NetlistInterface(unittest.TestCase):
    def test_top_level_pins(self):
        text = NETLIST.read_text()
        self.assertIn(".subckt charge_pump vdd vss en vout pgood\n", text)
        self.assertIn(".subckt charge_pump_core vdd vss en vout pgood cfa cfa_clk cfb cfb_clk\n", text)
        self.assertNotIn("nfet_10v0_asym", text)
        self.assertIsNone(re.search(r"(?m)^\.(include|lib|control)\b", text))
        self.assertIsNone(re.search(r"(?m)^(vinput|ven|iload|bshunt|rkeep)\s", text))

    def test_every_subcircuit_takes_ground_as_a_pin(self):
        wrappers = {"n6", "p6", "mn3", "mp3", "n6reg"}
        for line in NETLIST.read_text().splitlines():
            tokens = line.split()
            if not tokens or tokens[0].startswith("*"):
                continue
            self.assertNotIn("0", tokens, line)
            if tokens[0] == ".subckt" and tokens[1] not in wrappers:
                self.assertIn("vss", tokens, line)

    def test_primitive_inventory(self):
        mos, caps, bipolar = inventory(NETLIST.read_text(),
                                               "xdut vdd 0 en out pgood charge_pump")
        self.assertTrue(mos)
        self.assertEqual({model for model, _ in mos.values()},
                         {"nfet_03v3", "pfet_03v3", "nfet_06v0", "pfet_06v0"})
        self.assertEqual(len(bipolar), 10)
        self.assertEqual([name for name in caps if name.endswith("xco")], ["xdut.xco"])
        self.assertIn("xdut.xcore.xsh.xerr.xp2.xt", mos)
        self.assertIn("xdut.xcore.xn1.xm", mos)
        self.assertIn("xdut.xcore.xpg.xinv.xn", mos)

    def test_measured_changes_against_the_baseline_are_present(self):
        text = NETLIST.read_text()
        self.assertIn("xhi vout fb vss hpoly units=31.5\n", text)
        self.assertIn("xerr fb ref gate vr vss otan tail=.8\n", text)
        self.assertIn("xpg ref vr vout pgood vss pgood\n", text)
        self.assertIn(SHUNT_LINE + "\n", text)  # the shunt lives inside the core
        self.assertIn("xcore vdd vss en vout pgood cfa cfa_clk cfb cfb_clk charge_pump_core\n", text)


class SentinelSimulation(unittest.TestCase):
    @requires_sim(_can_simulate)
    def test_selected_design_simulates_at_nominal(self):
        row, _ = compare.run_unit("cross_coupled-nominal", compare.SHORT_TIMELINE)
        m = row["measurements"]
        self.assertAlmostEqual(m["end_time"], compare.SHORT_TIMELINE["tstop_s"])
        self.assertTrue(all(compare.math.isfinite(v) for v in m.values() if v is not None))
        self.assertGreaterEqual(m["hold_min"], compare.BAND[0])
        self.assertLessEqual(m["hold_max"], compare.BAND[1])
        self.assertGreaterEqual(m["idle_min"], compare.BAND[0])
        self.assertLessEqual(m["idle_max"], compare.BAND[1])
        self.assertTrue(row["derived"]["checks"]["s4_entry_and_hold"])
        self.assertTrue(row["derived"]["checks"]["pgood_low_until_4v5"])
        self.assertGreaterEqual(m["vout_at_pgood"], compare.BAND[0])
        self.assertGreater(m["ref_v"], 1.0)
        for family in ("03v3", "06v0"):
            group = row["mos_v"][family]
            self.assertEqual(set(group), {"gs", "gd", "gb", "ds", "db", "sb", "db_forward", "sb_forward"})
            self.assertTrue(all(value <= compare.S6[family] for metric, (value, _) in group.items()
                                if metric not in compare.FORWARD_METRICS))
        self.assertTrue(all(e["metric"] in compare.FORWARD_METRICS for e in row["exceedances"]))
        self.assertFalse(any("xsh.xerr" in e["instance"] for e in row["exceedances"]))
        self.assertLessEqual(max(v[0] for v in row["mos_v"]["03v3"].values()), compare.S6["03v3"])

    @requires_sim(_can_simulate)
    def test_pgood_comparator_threshold_is_above_the_spec_floor(self):
        row, _ = compare.run_unit("pgood_dc-nominal")
        self.assertGreaterEqual(row["derived"]["pgood_fall_v"], compare.BAND[0])
        self.assertGreaterEqual(row["derived"]["pgood_rise_v"], row["derived"]["pgood_fall_v"])
        self.assertEqual(row["exceedances"], [])


class ComparisonRecord(unittest.TestCase):
    def test_record_binds_the_committed_inputs(self):
        data = record()
        self.assertEqual(data["inputs"]["design_netlist_sha256"], digest(NETLIST.read_bytes()))
        self.assertEqual(data["inputs"]["compare_sha256"], digest(Path(compare.__file__).read_bytes()))
        self.assertEqual(data["inputs"]["model_sha256"], compare.MODEL_SHA)
        self.assertEqual(data["spec"]["s6_bounds_v"], compare.S6)
        self.assertEqual(data["sentinels"], {k: compare.Point(*v).key() for k, v in compare.SENTINELS.items()})

    def test_every_unit_has_a_record_and_the_deck_hash_matches_the_renderer(self):
        data = record()
        ids = [row["id"] for row in data["records"]]
        self.assertEqual(ids, [u for u, *_ in compare.unit_ids()])
        for uid, expected_cand, expected_sent, expected_var in compare.unit_ids():
            self.assertEqual(compare.parse_unit(uid), (expected_cand, expected_sent, expected_var))
        for row in data["records"]:
            candidate, sentinel, variant = compare.parse_unit(row["id"])
            self.assertEqual((row["candidate"], row["sentinel"], row["variant"]),
                             (candidate, sentinel, variant))
            deck, *_ = compare.build_deck(candidate, compare.Point(*compare.SENTINELS[sentinel]), variant)
            self.assertEqual(row["deck_sha256"], digest(deck.encode()), row["id"])
            self.assertEqual(row["point"], data["sentinels"][sentinel])
            self.assertEqual(set(row), {"id", "candidate", "sentinel", "variant", "point", "deck_sha256",
                                        "measurements", "mos_v", "max_mim_v", "max_pnp_eb_v", "max_pnp_be_v",
                                        "exceedances", "derived", "log_sha256", "fleet_engine_version"})

    def test_open_shunt_decks_have_zero_shunt_instances(self):
        open_shunt_units = []
        for uid, candidate, sentinel, variant in compare.unit_ids():
            _, pairs, *_ = compare.build_deck(candidate, compare.Point(*compare.SENTINELS[sentinel]), variant)
            shunt_devices = [name for name in pairs.devices
                             if ".xsh." in name or name.startswith("xsh.")]
            if variant == "open_shunt":
                open_shunt_units.append(uid)
                self.assertEqual(shunt_devices, [], uid)
            elif variant == "shunt":
                self.assertEqual(len(shunt_devices), 5, uid)
        self.assertEqual(len(open_shunt_units),
                         len(compare.CANDIDATES) * len(compare.OPEN_SHUNT_SENTINELS))

    def test_committed_logs_replay_every_record(self):
        data = record()
        for row in data["records"]:
            with self.subTest(unit=row["id"]):
                with gzip.open(SIM / f"topology-compare/records/logs/{row['id']}.log.gz", "rb") as log:
                    raw = log.read()
                self.assertEqual(row["log_sha256"], digest(raw))
                replayed = compare.record_from_log(row["id"], raw.decode())
                committed = {k: v for k, v in row.items() if k not in ("fleet_engine_version", "log_sha256")}
                self.assertEqual(replayed, committed)

    def test_record_from_log_names_a_non_finite_measurement(self):
        with gzip.open(SIM / "topology-compare/records/logs/cross_coupled-nominal.log.gz", "rt") as log:
            corrupted, replaced = re.subn(r"(?m)^(hold_min\s*=\s*)\S+", r"\g<1>1e400", log.read())
        self.assertEqual(replaced, 1)
        with self.assertRaises(ValueError) as failure:
            compare.record_from_log("cross_coupled-nominal", corrupted)
        self.assertIn("Missing or non-finite ngspice measurements ['hold_min']", str(failure.exception))

    def test_summary_key_figures_are_quoted_in_the_selection_record(self):
        text = SELECTION.read_text()
        for line in compare.key_figures(record()):
            self.assertIn(line, text)

    def test_comparison_conclusion(self):
        summary = record()["summary"]
        for candidate in ("dickson1", "dickson2"):
            self.assertEqual(summary[candidate]["s2_pass_sentinels"], 0)
            self.assertLess(summary[candidate]["loaded_min_v"], compare.BAND[0])
        selected = summary["cross_coupled"]
        self.assertEqual(selected["s2_pass_sentinels"], len(compare.SENTINELS))
        self.assertGreaterEqual(selected["loaded_min_v"], compare.BAND[0])
        self.assertLessEqual(selected["loaded_max_v"], compare.BAND[1])
        self.assertLessEqual(selected["thin_oxide_max_v"], compare.S6["03v3"])
        self.assertLessEqual(selected["thick_oxide_max_v"], compare.S6["06v0"])
        self.assertLessEqual(selected["ripple_max_v"], compare.RIPPLE_MAX_V)
        self.assertGreater(selected["forward_junction_max_v"], compare.S6["forward"])
        self.assertIn("pgood_dc", summary)
        self.assertEqual(set(summary["pgood_dc"]), {"rise_v", "fall_v", "ref_v"})
        self.assertGreaterEqual(summary["pgood_dc"]["fall_v"][0], compare.BAND[0])
        self.assertGreaterEqual(summary["pgood_dc"]["rise_v"][0], summary["pgood_dc"]["fall_v"][0])
        self.assertGreater(summary["open_shunt_vout_max_v"]["dickson2-high_cold-open_shunt"],
                           summary["dickson2"]["release_peak_v"])

    def test_baseline_figures_come_from_the_committed_records(self):
        data = record()
        self.assertEqual(data["baseline"], compare.baseline_figures())
        self.assertEqual(set(data["baseline"]), set(compare.SENTINELS))
        for figures in data["baseline"].values():
            self.assertGreater(figures["thin_oxide_max_v"], 0)


if __name__ == "__main__":
    unittest.main()
