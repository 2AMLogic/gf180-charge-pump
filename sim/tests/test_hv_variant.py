"""High-voltage variant (issue #147): regeneration, interface, inventory, sentinel simulation and the record."""

import gzip
import hashlib
import importlib.util
import json
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "sim"
sys.path.insert(0, str(SIM))
_COMPARE_SPEC = importlib.util.spec_from_file_location("hv_compare", SIM / "hv-variant/compare.py")
compare = importlib.util.module_from_spec(_COMPARE_SPEC)
sys.modules[_COMPARE_SPEC.name] = compare
_COMPARE_SPEC.loader.exec_module(compare)
from harness import pdk
from harness.simgate import requires_sim
from harness.strict_json import no_duplicate_keys
from harness.terminal_stress import MOS_MODELS, inventory

DESIGN = ROOT / "design"
GENERATOR = DESIGN / "generate_netlist.py"
NETLIST = DESIGN / "charge_pump_hv.spice"
NETLIST_5V = DESIGN / "charge_pump.spice"
RECORD = SIM / "hv-variant/records/hv-variant.json"
SELECTION = DESIGN / "topology-selection-hv.md"
RECORD_SPEC = ROOT / "spec/hv-variant.md"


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
    def test_check_passes_on_both_committed_netlists(self):
        self.assertEqual(run_generator("--check").returncode, 0)
        self.assertEqual(run_generator("--hv", "--check").returncode, 0)

    def test_hv_check_fails_on_a_mutated_copy(self):
        with tempfile.TemporaryDirectory() as temp:
            copy = Path(temp) / "design"
            shutil.copytree(DESIGN, copy, ignore=shutil.ignore_patterns("__pycache__"))
            mutated = copy / "charge_pump_hv.spice"
            text = mutated.read_text()
            self.assertEqual(text.count("xlo fb vss vss hpoly units=10\n"), 2)
            mutated.write_text(text.replace("xlo fb vss vss hpoly units=10\n", "xlo fb vss vss hpoly units=11\n"))
            result = subprocess.run([sys.executable, str(copy / "generate_netlist.py"), "--hv", "--check"],
                                    capture_output=True, text=True, check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("charge_pump_hv.spice", result.stderr)
            self.assertIn("differs", result.stderr)

    def test_hv_check_fails_when_the_netlist_is_missing(self):
        with tempfile.TemporaryDirectory() as temp:
            copy = Path(temp) / "design"
            shutil.copytree(DESIGN, copy, ignore=shutil.ignore_patterns("__pycache__"))
            (copy / "charge_pump_hv.spice").unlink()
            result = subprocess.run([sys.executable, str(copy / "generate_netlist.py"), "--hv", "--check"],
                                    capture_output=True, text=True, check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("missing", result.stderr)
            self.assertIn("--hv", result.stderr)

    def test_generator_rewrites_byte_identical_hv_netlist(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "out.spice"
            self.assertEqual(run_generator("--hv", "--output", str(target)).returncode, 0)
            self.assertEqual(target.read_bytes(), NETLIST.read_bytes())
            module = runpy.run_path(str(GENERATOR))
            self.assertEqual(module["hv_netlist"](), NETLIST.read_text())
            # the 5 V generation is untouched by the HV mode
            self.assertEqual(module["netlist"](), NETLIST_5V.read_text())

    def test_target_sets_the_physical_output_divider(self):
        for target, hi in ((8.5, 60), (8.0, 56)):
            with self.subTest(target=target), patch.dict(compare.HV, target_v=target):
                text = compare.generate_netlist.hv_netlist()
                shunt = text.split(".subckt regshunt2 ", 1)[1].split(".ends", 1)[0]
                self.assertIn(f"xhi vout fb vss hpoly2 units={hi}\n", shunt)
                self.assertIn("xlo fb vss vss hpoly units=10\n", shunt)

    def test_netlist_has_no_timestamp_or_host_path(self):
        text = NETLIST.read_text()
        for needle in ("/home/", "/tmp/", "/Users/", "2026-", "Generated on"):
            self.assertNotIn(needle, text)


class NetlistInterface(unittest.TestCase):
    def test_top_level_pins_and_device_tiers(self):
        text = NETLIST.read_text()
        self.assertIn(".subckt charge_pump_hv vdd vss en vout pgood\n", text)
        self.assertIn("pfet_10v0_asym", text)
        self.assertIn("nfet_10v0_asym", text)
        self.assertNotIn("10v0", NETLIST_5V.read_text())
        self.assertIsNone(re.search(r"(?m)^\.(include|lib|control)\b", text))
        self.assertIsNone(re.search(r"(?m)^(vinput|ven|iload|bsoft|rkeep)\s", text))

    def test_every_subcircuit_takes_ground_as_a_pin(self):
        wrappers = {"n6", "p6", "n10", "p10", "mn3", "mp3", "n6reg"}
        for line in NETLIST.read_text().splitlines():
            tokens = line.split()
            if not tokens or tokens[0].startswith("*"):
                continue
            self.assertNotIn("0", tokens, line)
            if tokens[0] == ".subckt" and tokens[1] not in wrappers:
                self.assertIn("vss", tokens, line)

    def test_ten_volt_devices_stay_inside_the_model_bin(self):
        # the nfet_10v0_asym / pfet_10v0_asym cards are binned to 4-50 um per instance
        text = NETLIST.read_text()
        for name, model, count in (
            ("p10", "pfet_10v0_asym", compare.HV["hv_fingers"]),
            ("n10", "nfet_10v0_asym", compare.HV["clamp_fingers"]),
        ):
            header = f".subckt {name} d g s b params: w=40u"
            cards = text.split(header + "\n", 1)[1].split(".ends", 1)[0].splitlines()
            self.assertEqual(len({line.split()[0] for line in cards}), count)
            self.assertEqual(len(cards), count)
            for line in cards:
                self.assertEqual(line.split()[1:], ["d", "g", "s", "b", model, "w={w}", "l=0.6u"])
            calls = [line.split() for line in text.splitlines() if line.split()[5:6] == [name]]
            self.assertTrue(calls)
            for call in calls:
                self.assertEqual(call[6:], ["w=40u"])

    def test_primitive_inventory(self):
        mos, caps, bipolar = inventory(NETLIST.read_text(), "xdut vdd 0 en out pgood charge_pump_hv")
        self.assertEqual({model for model, _ in mos.values()}, set(MOS_MODELS))
        self.assertEqual(len(bipolar), 10)
        stages = {name: model for name, (model, _) in mos.items() if name.startswith(("xdut.xp", "xdut.xn"))}
        self.assertEqual(stages["xdut.xp3.xm"], "pfet_10v0_asym")
        self.assertEqual(stages["xdut.xp10.xm"], "pfet_10v0_asym")
        self.assertEqual(stages["xdut.xp1.xm"], "pfet_06v0")
        self.assertEqual(stages["xdut.xn1.xm"], "nfet_06v0")
        self.assertEqual(mos["xdut.xsh2.xclamp_lo.xm"][0], "nfet_10v0_asym")
        self.assertEqual(mos["xdut.xsh2.xclamp_hi.xm"][0], "nfet_10v0_asym")
        self.assertEqual(mos["xdut.xsh1.xclamp.xt"][0], "nfet_06v0")
        self.assertEqual(mos["xdut.xsh2.xclamp_hi.xm"][1], ["out", "xdut.v1", "xdut.xsh2.cas", "0"])
        # every upper-stage PMOS well sits on its stage output, never on ground or vss
        for name in ("xdut.xp3.xm", "xdut.xp4.xm", "xdut.xp5.xm", "xdut.xp6.xm"):
            self.assertEqual(mos[name][1][3], "xdut.v2", name)
        for name in ("xdut.xp7.xm", "xdut.xp8.xm", "xdut.xp9.xm", "xdut.xp10.xm"):
            self.assertEqual(mos[name][1][3], "out", name)  # vout is `out` in the deck
        # the stacked banks: two MIM in series each on the v2 reservoir, stage 3 and the output reservoir
        for prefix, top, bottom in (("v2", "xdut.v2", "0"), ("c3a", "xdut.c3a", "xdut.clka"),
                                    ("c3b", "xdut.c3b", "xdut.clkb"), ("co", "out", "0")):
            self.assertEqual(caps[f"xdut.x{prefix}a"], [top, f"xdut.{prefix}m"])
            self.assertEqual(caps[f"xdut.x{prefix}b"], [f"xdut.{prefix}m", bottom])

    def test_well_pairs_are_screened(self):
        _, pairs, *_ = compare.build_deck("nominal", "load", 0.25e-3)
        wells = {pair for pair in pairs.pairs if pair[1] == "0"}
        self.assertIn(("out", "0"), wells)  # the vout pin is `out` in the deck
        self.assertIn(("xdut.v2", "0"), wells)
        self.assertIn(("xdut.v1", "0"), wells)
        self.assertIn(("xdut.xsh2.gate", "0"), wells)  # the clamp gate stays a 3 V-class node
        self.assertIn(("xdut.xsh2.cas", "0"), wells)  # the cascode node is pinned by its bleed

    def test_open_clamp_deck_has_no_output_shunt(self):
        deck, pairs, *_ = compare.build_deck("high_cold", "open_clamp", 0.25e-3)
        self.assertNotIn(compare.SHUNT2_LINE, deck)
        self.assertNotIn('.include "charge_pump_hv.spice"', deck)  # the edited design is inlined
        self.assertEqual([name for name in pairs.devices if ".xsh2." in name], [])
        self.assertEqual(sorted(name for name in pairs.devices if ".xsh1." in name),
                         ["xdut.xsh1.xclamp.xt", "xdut.xsh1.xerr.xn1.xt", "xdut.xsh1.xerr.xn2.xt",
                          "xdut.xsh1.xerr.xp1.xt", "xdut.xsh1.xerr.xp2.xt"])
        self.assertIn('.include "charge_pump_hv.spice"', compare.build_deck("high_cold", "load", 0.25e-3)[0])
        self.assertIn(compare.SHUNT2_LINE, NETLIST.read_text())

    def test_load_line_and_sizing_load(self):
        ids = [uid for uid, *_ in compare.unit_ids()]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(compare.LOADS_A, (0.1e-3, 0.25e-3, 0.5e-3, 1.0e-3))
        self.assertEqual(compare.parse_unit("hv-low_line-i0p25"), ("low_line", "load", 0.25e-3))
        self.assertEqual(compare.parse_unit("hv-low_line-i1"), ("low_line", "load", 1.0e-3))
        self.assertEqual(compare.SIZING_LOAD_A, 0.25e-3)
        self.assertEqual(compare.parse_unit("hv-release-open_clamp"), ("release", "open_clamp", 0.25e-3))
        with self.assertRaises(ValueError):
            compare.parse_unit("hv-nominal-i2")
        for uid, sentinel, variant, amps in compare.unit_ids():
            deck, pairs, required, _ = compare.build_deck(sentinel, variant, amps)
            point = compare.Point(*compare.SENTINELS[sentinel])
            self.assertIn(f'.lib "{compare.FLEET_MODELS}/{compare.HV_MODELS}" {point.mos}', deck)
            if variant != "open_clamp":
                self.assertIn(f'.include "{NETLIST.name}"', deck)
            self.assertTrue(set(required) >= {"end_time", *pairs.keys}, uid)
            if variant == "load":
                self.assertIn(f"{compare.FULL_TIMELINE['load_on_s']:g} 0 {compare.FULL_TIMELINE['load_on_s'] + 1e-9:g} {amps:g} ", deck)


class SentinelSimulation(unittest.TestCase):
    @requires_sim(_can_simulate)
    def test_variant_simulates_at_nominal(self):
        row, _ = compare.run_unit("hv-nominal-i0p25", compare.SHORT_TIMELINE)
        m = row["measurements"]
        self.assertAlmostEqual(m["end_time"], compare.SHORT_TIMELINE["tstop_s"])
        self.assertTrue(all(compare.math.isfinite(v) for v in m.values() if v is not None))
        self.assertGreaterEqual(m["hold_min"], compare.BAND[0])
        self.assertLessEqual(m["hold_max"], compare.BAND[1])
        self.assertTrue(row["derived"]["checks"]["loaded_band"])
        self.assertGreater(m["ref_v"], 1.0)
        self.assertEqual(row["derived"]["reverse_pass"], True, row["exceedances"])
        for fam in compare.FAMILIES:
            group = row["mos_v"][fam]
            self.assertEqual(set(group), {"gs", "gd", "gb", "ds", "db", "sb", "db_forward", "sb_forward"})
        self.assertLessEqual(row["well_v"]["10v0_asym"][0], compare.WELL_BOUND["10v0_asym"])
        self.assertLessEqual(row["max_mim_v"][0], compare.S6["mim"])

    @requires_sim(_can_simulate)
    def test_forced_nominal_output_engages_the_shunt(self):
        row, _ = compare.run_unit("clamp_dc-nominal")
        self.assertAlmostEqual(row["derived"]["divider_ratio"], 7.0, delta=0.15)
        self.assertAlmostEqual(row["measurements"]["clamp_sink_v"], compare.TARGET_V, delta=0.25)
        self.assertEqual(row["exceedances"], [])

    @requires_sim(_can_simulate)
    def test_pgood_comparator_trips_above_the_program_floor(self):
        row, _ = compare.run_unit("pgood_dc-nominal")
        self.assertGreaterEqual(row["derived"]["pgood_fall_v"], compare.BAND[0] - 0.6)
        self.assertGreaterEqual(row["derived"]["pgood_rise_v"], row["derived"]["pgood_fall_v"])
        self.assertEqual(row["exceedances"], [])


class Record(unittest.TestCase):
    def test_forced_clamp_measurements_at_every_sentinel(self):
        rows = {r["sentinel"]: r for r in record()["records"] if r["variant"] == "clamp_dc"}
        self.assertEqual(set(rows), set(compare.SENTINELS))
        for sentinel, row in rows.items():
            with self.subTest(sentinel=sentinel):
                m = row["measurements"]
                self.assertAlmostEqual(row["derived"]["divider_ratio"], 7.0, delta=0.15)
                self.assertTrue(compare.BAND[0] < m["clamp_sink_v"] < compare.CEILING_V)
                self.assertLess(abs(m["clamp_balance_v"] - m["clamp_sink_v"]), 0.25)

    def test_record_binds_the_committed_inputs(self):
        data = record()
        self.assertEqual(data["inputs"]["design_netlist_sha256"], digest(NETLIST.read_bytes()))
        self.assertEqual(data["inputs"]["generator_sha256"], digest(GENERATOR.read_bytes()))
        self.assertEqual(data["inputs"]["compare_sha256"], digest(Path(compare.__file__).read_bytes()))
        self.assertEqual(data["inputs"]["model_sha256"], {**compare.MODEL_SHA, **compare.HV_MODEL_SHA})
        self.assertEqual(data["inputs"]["hv_design"], compare.HV)
        self.assertEqual(data["spec"]["s6_bounds_v"], compare.S6)
        self.assertEqual(data["spec"]["target_v"], compare.TARGET_V)
        self.assertEqual(data["spec"]["ceiling_v"], compare.CEILING_V)
        self.assertEqual(data["sentinels"], {k: compare.Point(*v).key() for k, v in compare.SENTINELS.items()})

    def test_every_unit_has_a_record_and_the_deck_hash_matches_the_renderer(self):
        data = record()
        self.assertEqual([row["id"] for row in data["records"]], [u for u, *_ in compare.unit_ids()])
        for row in data["records"]:
            sentinel, variant, amps = compare.parse_unit(row["id"])
            self.assertEqual((row["sentinel"], row["variant"], row["load_a"]), (sentinel, variant, amps))
            deck, *_ = compare.build_deck(sentinel, variant, amps)
            self.assertEqual(row["deck_sha256"], digest(deck.encode()), row["id"])
            self.assertEqual(row["point"], data["sentinels"][sentinel])

    def test_committed_logs_replay_every_record(self):
        for row in record()["records"]:
            with self.subTest(unit=row["id"]):
                with gzip.open(SIM / f"hv-variant/records/logs/{row['id']}.log.gz", "rb") as log:
                    raw = log.read()
                self.assertEqual(row["log_sha256"], digest(raw))
                replayed = compare.record_from_log(row["id"], raw.decode())
                committed = {k: v for k, v in row.items() if k not in ("fleet_engine_version", "log_sha256")}
                self.assertEqual(replayed, committed)

    def test_hv2_whole_hold_at_every_sentinel(self):
        for row in record()["records"]:
            if row["variant"] == "load" and row["load_a"] == compare.SIZING_LOAD_A:
                with self.subTest(sentinel=row["sentinel"]):
                    self.assertGreaterEqual(row["measurements"]["hold_min"], compare.BAND[0])
                    self.assertLessEqual(row["measurements"]["hold_max"], compare.BAND[1])

    def test_summary_conclusions(self):
        data = record()
        summary = data["summary"]
        holds = [r["measurements"] for r in data["records"]
                 if r["variant"] == "load" and r["load_a"] == compare.SIZING_LOAD_A]
        within_band = sum(m["hold_min"] >= compare.BAND[0] and m["hold_max"] <= compare.BAND[1] for m in holds)
        self.assertEqual(len(holds), len(compare.SENTINELS))
        self.assertEqual(summary["sizing_band_pass_sentinels"], within_band)
        self.assertGreaterEqual(summary["loaded_min_v"], compare.BAND[0])
        self.assertLessEqual(summary["loaded_max_v"], compare.BAND[1])
        self.assertLessEqual(summary["zero_load_max_v"], compare.BAND[1])
        self.assertLessEqual(summary["release_peak_v"], compare.CEILING_V)
        self.assertLessEqual(summary["all_max_v"], compare.CEILING_V)
        self.assertLessEqual(summary["all_max_v"], compare.S6["10v0_asym_drain"])
        self.assertEqual(summary["reverse_exceedances"], 0)
        self.assertLessEqual(summary["thin_oxide_max_v"], compare.S6["03v3"])
        self.assertLessEqual(summary["six_v_max_v"], compare.S6["06v0"])
        self.assertLessEqual(summary["ten_v_drain_max_v"], compare.S6["10v0_asym_drain"])
        self.assertLessEqual(summary["ten_v_gate_max_v"], compare.S6["10v0_asym_gate"])
        self.assertLessEqual(summary["max_mim_plate_v"], compare.S6["mim"])
        self.assertLessEqual(summary["max_well_v"]["10v0_asym"], compare.WELL_BOUND["10v0_asym"])
        self.assertLessEqual(summary["max_well_v"]["06v0"], compare.WELL_BOUND["06v0"])
        self.assertGreater(summary["forward_exceedances"], 0)  # the 5 V design's open gap, reported
        self.assertEqual(summary["sizing_load_ma"], 0.25)
        self.assertEqual(len(summary["load_line_v"]), len(compare.SENTINELS) * len(compare.LOADS_A))
        # the load line falls with current at every sentinel, and the 8.0 V floor is held to 0.25 mA
        for sentinel in compare.SENTINELS:
            line = [summary["load_line_v"][f"{sentinel} @ {ma:g} mA"] for ma in (0.1, 0.25, 0.5, 1.0)]
            self.assertEqual(line, sorted(line, reverse=True), sentinel)
            self.assertGreaterEqual(line[1], compare.BAND[0], sentinel)
            self.assertAlmostEqual(summary["output_impedance_kohm"][sentinel], (line[0] - line[3]) / 0.9, places=3)
            self.assertLess(summary["output_impedance_kohm"][sentinel], 2.0)
        # The nominal 1 mA midpoint is above 8 V, but the whole hold crosses below it.
        full_load = [r for r in data["records"] if r["variant"] == "load" and r["load_a"] == 1e-3]
        self.assertEqual({r["sentinel"] for r in full_load}, set(compare.SENTINELS))
        for row in full_load:
            self.assertLess(row["measurements"]["hold_min"], compare.BAND[0], row["id"])
        self.assertLess(summary["pgood_dc"]["fall_v"][0], compare.BAND[0])
        self.assertGreater(summary["pgood_dc"]["fall_v"][0], compare.BAND[0] - 1.0)
        self.assertEqual(summary["open_clamp_reverse_exceedances"],
                         {uid: 0 for uid in summary["open_clamp_vout_max_v"]})
        self.assertGreater(summary["open_clamp_vout_max_v"]["hv-release-open_clamp"], summary["all_max_v"])
        # EN low: the ungated 5 V bias (0.608 mA there), the output discharged, a recovery into band
        standby = summary["en_low_by_corner"]
        self.assertEqual(set(standby), set(compare.SENTINELS))
        self.assertEqual(standby["nominal"], summary["en_low"])
        for corner, values in standby.items():
            measurements = next(row["measurements"] for row in data["records"]
                                if row["id"] == f"hv-{corner}-en_low")
            self.assertEqual(values["standby_input_a"], measurements["standby_input_a"])
            self.assertEqual(values["out_max_v"], measurements["standby_out_max"])
        self.assertGreater(summary["en_low"]["standby_input_a"], 0.5e-3)
        self.assertLess(summary["en_low"]["standby_input_a"], 2e-3)
        self.assertLess(summary["en_low"]["out_max_v"], 0.1)
        self.assertGreater(summary["en_low"]["recovery_out_v"][1], compare.BAND[0])
        # the area model says the variant does not fit the antifuse demo core
        area = compare.area()
        self.assertGreater(area["pump_total_mm2"], 4 * area["antifuse_core_mm2"])
        self.assertEqual(area["mim_units_by_bank"]["c3aa"], compare.HV["stage3_flying_units"])
        self.assertEqual(area["mos_width_um"]["pfet_10v0_asym"], 8 * 40 * compare.HV["hv_fingers"])  # 8 switches
        self.assertIn(f"{area['pump_total_mm2']:.6f} mm²", RECORD_SPEC.read_text())
        self.assertIn(f"{summary['all_max_v']:.3f} V", RECORD_SPEC.read_text())

    def test_key_figures_are_quoted_in_the_selection_record(self):
        text = SELECTION.read_text()
        for line in compare.key_figures(record()):
            self.assertIn(line, text)
        self.assertIn("Status: proposed", RECORD_SPEC.read_text())
        self.assertIn("unconfirmed", SELECTION.read_text())


if __name__ == "__main__":
    unittest.main()
