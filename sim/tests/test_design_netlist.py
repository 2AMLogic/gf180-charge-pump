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
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "sim"
sys.path.insert(0, str(SIM))
sys.path.insert(0, str(SIM / "topology-compare"))
import compare
import pulse_energy
from harness import voltage_grading as grading
from harness.simgate import requires_sim
from harness.strict_json import no_duplicate_keys
from harness.terminal_stress import inventory

DESIGN = ROOT / "design"
GENERATOR = DESIGN / "generate_netlist.py"
NETLIST = DESIGN / "charge_pump.spice"
RECORD = compare.RECORD
SELECTION = DESIGN / "topology-selection.md"
SHUNT_LINE = "xsh ref vr vout vss regshunt"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def record():
    return json.loads(RECORD.read_text(), object_pairs_hook=no_duplicate_keys)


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
    @requires_sim()
    def test_selected_design_simulates_at_nominal(self):
        row, _ = compare.run_unit("cross_coupled-nominal", compare.SHORT_TIMELINE)
        self.assertTrue(all(not group["missing"] for group in row["poly_substrate"].values()))
        m = row["measurements"]
        self.assertAlmostEqual(m["end_time"], compare.SHORT_TIMELINE["tstop_s"])
        self.assertTrue(all(compare.math.isfinite(v) for v in m.values() if v is not None))
        self.assertGreaterEqual(m["hold_min"], compare.BAND[0])
        self.assertLessEqual(m["hold_max"], compare.BAND[1])
        self.assertGreaterEqual(m["idle_min"], compare.BAND[0])
        self.assertLessEqual(m["idle_max"], compare.BAND[1])
        self.assertIsNone(row["derived"]["checks"]["s4_entry_and_hold"])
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

    @requires_sim()
    def test_nominal_pgood_ramp_reproduces_the_measured_trips(self):
        row, _ = compare.run_unit("pgood_dc-nominal")
        archived = next(r for r in record()["records"] if r["id"] == row["id"])
        for trip in ("pgood_rise_v", "pgood_fall_v"):
            self.assertAlmostEqual(row["derived"][trip], archived["derived"][trip], places=3)
        self.assertEqual(row["exceedances"], [])


class ComparisonRecord(unittest.TestCase):
    def voltage_control(self, timeline, pwl, keys, crossings, *, pgood="0 0 24u 0"):
        if "ripple_pp" in keys:
            keys = keys | {"settled_min", "settled_max"}
        source, *_ = compare.build_deck("cross_coupled", compare.Point(*compare.SENTINELS["nominal"]),
                                        timeline=timeline)
        measures = [line for line in source.splitlines()
                    if line.startswith(("set numdgt=", "set measureprec=")) or
                    line.startswith(tuple(f"let {k}_window" for k in keys)) or
                    (line.startswith(("let ", "print ")) and line.split()[1] in keys) or
                    ("s5_wave_pp" in keys and line.startswith(("let s5_", "print s5_wave_pp"))) or
                    (line.startswith("meas tran ") and line.split()[2] in keys | crossings)]
        on, off = timeline["en_edge_s"]
        deck = "\n".join(["* inclusive band control", f"vout out 0 pwl({pwl})",
                          f"ven en 0 pwl(0 0 {on:g} 0 {off:g} 3.3)", f"vpg pgood 0 pwl({pgood})", ".control",
                          "tran 0.2n 24u 0 0.2n", *measures, "quit", ".endc", ".end"])
        with tempfile.TemporaryDirectory() as tmp:
            m = compare.read_measurements(compare.run_spice(deck, Path(tmp), "ngspice"), keys, crossings)
        return {**m, "end_time": 24e-6}

    def test_pgood_reports_false_unready_during_an_in_band_pulse(self):
        rows = {r["id"]: r for r in record()["records"]}
        low = rows["cross_coupled-low_line"]
        checks = compare.derive(low, compare.FULL_TIMELINE)["checks"]
        self.assertTrue(checks["pgood_low_until_4v5"])
        self.assertNotIn("pulse_min", low["measurements"])
        self.assertIs(checks["s2_loaded_band"], True)  # Archived crossings bound both edges.
        self.assertEqual(low["measurements"]["hold_min"], 4.61908)
        self.assertEqual(low["measurements"]["hold_pgood_min"], -0.00245195)
        self.assertIs(checks["pgood_high_during_in_band_load"], False)
        self.assertIs(checks["pgood_high_during_in_band_flat_top"], False)
        for unit, expected in (("cross_coupled-nominal", True), ("cross_coupled-release", True),
                               ("cross_coupled-high_cold", True), ("cross_coupled-high_hot", True),
                               ("cross_coupled-nominal-soft_start", True), ("dickson1-nominal", None)):
            with self.subTest(unit=unit):
                grade = compare.derive(rows[unit], compare.FULL_TIMELINE)["checks"]
                self.assertIs(grade["pgood_high_during_in_band_flat_top"], expected)
                self.assertIsNone(grade["pgood_high_during_in_band_load"])

    @requires_sim()
    def test_s5_includes_an_early_dip_only_when_it_is_in_the_grading_window(self):
        row = next(r for r in record()["records"] if r["id"] == "cross_coupled-nominal")
        keys = {"hold_min", "hold_max", "s5_wave_pp", "ripple_pp", "settled_min", "settled_max"}
        for timeline, dip, expected in ((compare.SHORT_TIMELINE, "2.4u 5 2.5u 4.8 2.6u 5", False),
                                        (compare.FULL_TIMELINE, "10.4u 5 10.5u 4.8 10.6u 5", True)):
            with self.subTest(dip=dip):
                m = self.voltage_control(timeline, f"0 5 {dip} 24u 5", keys, set())
                self.assertAlmostEqual(m["ripple_pp"], 0)
                self.assertEqual((m["settled_min"], m["settled_max"]), (5, 5))
                result = compare.derive({**row, "waveform_voltages": True,
                                         "measurements": {**row["measurements"], **m}}, timeline)
                self.assertAlmostEqual(result["s5_ripple_pp_v"], 0 if expected else 0.2, places=4)
                self.assertIs(result["checks"]["s5_ripple"], expected)

    @requires_sim()
    def test_short_s5_resolves_either_side_of_the_inclusive_limit(self):
        timeline = compare.SHORT_TIMELINE
        keys = {"hold_min", "hold_max", "s5_wave_pp", "ripple_pp"}
        row = next(r for r in record()["records"] if r["id"] == "cross_coupled-nominal")
        for dip, ripple, grade in (("4.899996", 0.100004, False), ("4.900000", 0.100000, True),
                                   ("4.900004", 0.099996, True), ("4.89999996", 0.10000004, False),
                                   ("4.90000004", 0.09999996, True), ("4.8999999999999", 0.1000000000001, False)):
            with self.subTest(dip=dip):
                m = self.voltage_control(timeline, f"0 5 2.4u 5 2.5u {dip} 2.6u 5 24u 5", keys, set())
                self.assertEqual((m["hold_max"], m["ripple_pp"]), (5.0, 0.0))
                self.assertAlmostEqual(m["hold_min"], float(dip), places=14)
                measurements = {**row["measurements"], **m}
                result = compare.derive({**row, "waveform_voltages": True, "measurements": measurements}, timeline)
                self.assertAlmostEqual(result["s5_ripple_pp_v"], ripple, places=14)
                # The engine's decimal PWL parser can put the nominal 100 mV
                # control one binary step on either side of the limit.
                if ripple == compare.RIPPLE_MAX_V:
                    grade = m["hold_max"] - m["hold_min"] <= compare.RIPPLE_MAX_V
                self.assertIs(result["checks"]["s5_ripple"], grade)

    def test_archived_short_s5_uses_the_precision_of_both_extrema(self):
        for hi, lo, expected in ((5, 4.89, 0.11), (5, 4.91, 0.09), (5.0, 4.9, None), (10.0, 9.89999, None)):
            with self.subTest(hi=hi, lo=lo):
                m = {"end_time": 4e-6, "hold_max": hi, "hold_min": lo, "ripple_pp": 0.0}
                self.assertEqual(compare.s5_ripple_pp(m, compare.SHORT_TIMELINE), expected)

    @requires_sim()
    def test_s5_includes_both_interpolated_window_endpoints(self):
        timeline = compare.FULL_TIMELINE
        for ramp in ("17.8u 5 17.9u 4.799975 18.1u 4.999975 18.2u 5",
                     "19.8u 5 19.9u 4.999975 20.1u 4.799975 20.2u 5"):
            with self.subTest(ramp=ramp):
                m = self.voltage_control(timeline, f"0 5 {ramp} 24u 5", {"s5_wave_pp"}, set())
                self.assertAlmostEqual(compare.s5_ripple_pp(m, timeline), 0.100025, places=10)

    def test_archived_pp_at_the_limit_is_inconclusive(self):
        for timeline, key in ((compare.SHORT_TIMELINE, "s5_pp"), (compare.FULL_TIMELINE, "ripple_pp")):
            for ripple, expected in ((0.0999999, 0.0999999), (0.1, None), (0.100001, 0.100001)):
                with self.subTest(key=key, ripple=ripple):
                    m = {"end_time": timeline["tstop_s"], key: ripple}
                    self.assertEqual(compare.s5_ripple_pp(m, timeline), expected)

    def test_archived_settled_window_needs_an_independent_upper_bound(self):
        for trough, expected in ((4.89, None), (4.90, None), (4.91, True)):
            m = {"hold_max": 5, "hold_min": trough}
            self.assertIs(compare.ripple_grade(0.09, m, compare.FULL_TIMELINE, rounded=True), expected)

    def test_s5_withholds_grade_when_only_part_of_the_required_window_was_observed(self):
        row = next(r for r in record()["records"] if r["id"] == "cross_coupled-nominal")
        timeline = {**compare.FULL_TIMELINE, "settle_window_s": (19e-6, 20e-6)}
        result = compare.derive(row, timeline)
        self.assertIsNone(result["s5_ripple_pp_v"])
        self.assertIsNone(result["checks"]["s5_ripple"])

    @requires_sim()
    def test_pgood_dropout_on_either_edge_of_an_in_band_pulse(self):
        row = next(r for r in record()["records"] if r["id"] == "cross_coupled-nominal")
        timeline = compare.FULL_TIMELINE
        keys = {"pulse_min", "pulse_max", "hold_min", "hold_max", "pulse_pgood_min", "hold_pgood_min"}
        # PGOOD qualifies well before either edge. Each dip fits inside one 1 ns edge.
        for tail, pulse_min, expected in (("10u 3.3 10.0005u 0 10.001u 3.3", 0, False),
                                          ("20u 3.3 20.0005u 0 20.001u 3.3", 0, False),
                                          ("24u 3.3", 3.3, None)):
            with self.subTest(tail=tail):
                m = self.voltage_control(timeline, "0 5 24u 5", keys, set(),
                                         pgood="0 0 0.2u 0 0.3u 3.3 " + tail)
                self.assertAlmostEqual(m["hold_pgood_min"], 3.3, delta=1e-9)
                self.assertAlmostEqual(m["pulse_pgood_min"], pulse_min, delta=1e-9)
                checks = compare.derive(dict(row, measurements={**row["measurements"], **m}), timeline)["checks"]
                self.assertIs(checks["s2_loaded_band"], True)
                self.assertIs(checks["pgood_high_during_in_band_flat_top"], True)
                self.assertIs(checks["pgood_high_during_in_band_load"], expected)

    @requires_sim()
    def test_s2_measures_touches_dips_and_overshoots_on_either_edge(self):
        timeline = compare.FULL_TIMELINE
        keys = {"pulse_min", "pulse_max", "hold_min", "hold_max", "all_max", "idle_min", "post_max"}
        crossings = {"t_rise_first", "t_rise_last", "t_fall_last", "t_above_5v5"}
        for edge in (timeline["load_on_s"], timeline["load_off_s"]):
            for extreme in (4.4, 4.499999, 4.499999999999, 4.5, 5.0, 5.5, 5.500000000001, 5.500001, 5.6):
                with self.subTest(edge=edge, extreme=extreme):
                    # A second excursion after release makes the whole-run maximum
                    # insufficient to place an upper-limit violation on the edge.
                    # Hold the extreme for 0.5 ns (> the 0.2 ns maximum step)
                    # so a saved sample sees it even if ngspice rounds a breakpoint.
                    edge_ns = round(edge * 1e9)
                    pwl = (f"0 0 1u 5 {edge_ns}n 5 {edge_ns + 0.25}n {extreme} "
                           f"{edge_ns + 0.75}n {extreme} {edge_ns + 1}n 5 22u 5 23u 5.7")
                    m = self.voltage_control(timeline, pwl, keys, crossings)
                    self.assertAlmostEqual(m["hold_min"], 5, places=10)
                    self.assertAlmostEqual(m["hold_max"], 5, places=10)
                    self.assertAlmostEqual(m["pulse_min"], min(5, extreme), places=14)
                    self.assertAlmostEqual(m["pulse_max"], max(5, extreme), places=14)
                    self.assertIs(compare.loaded_band(m, timeline, rounded=False), 4.5 <= extreme <= 5.5)
                    del m["pulse_min"], m["pulse_max"]
                    replay = compare.loaded_band(m, timeline)
                    if extreme in compare.BAND:
                        # Some engines register the touch as a crossing.
                        self.assertIn(replay, (True, None))
                    else:
                        self.assertIs(replay, True if extreme == 5.0 else None)

    def test_s2_replay_requires_evidence_on_both_edges(self):
        m = next(r["measurements"] for r in record()["records"] if r["id"] == "cross_coupled-nominal")
        t = compare.ARCHIVED_TIMELINE
        for edge in (t["load_on_s"], t["load_off_s"]):
            down, up = edge + 0.25e-9, edge + 0.75e-9
            self.assertIsNone(compare.loaded_band(dict(m, t_fall_last=down, t_rise_last=down), t))
            self.assertIsNone(compare.loaded_band(dict(m, t_fall_last=down, t_rise_last=up), t))
            self.assertIsNone(compare.loaded_band(dict(m, t_above_5v5=down, all_max=5.6), t))
        self.assertIsNone(compare.loaded_band(dict(m, t_fall_last=22e-6, t_rise_last=23e-6), t))
        self.assertIsNone(compare.loaded_band(dict(m, all_max=5.6, t_above_5v5=1e-6), t))
        self.assertIsNone(compare.loaded_band(dict(m, all_max=5.5, t_above_5v5=12e-6), t))
        self.assertIsNone(compare.loaded_band(dict(m, pulse_min=4.6, pulse_max=5.2, end_time=t["load_off_s"]), t))
        self.assertIs(compare.loaded_band(m, t), True)

    def test_pgood_provisional_trip_ranges_and_minimum_separation(self):
        row = next(r for r in record()["records"] if r["id"] == "pgood_dc-low_line")
        for rise, fall, rise_ok, fall_ok, separation_ok in (
            (4.700, 4.560, True, True, True),       # minimum allowed separation
            (4.740, 4.520, True, True, True),
            (4.69999, 4.560, False, True, False),
            (4.74001, 4.520, False, True, True),
            (4.700, 4.51999, True, False, True),
            (4.700, 4.56001, True, False, False),
            (4.74902, 4.74445, False, False, False),
        ):
            with self.subTest(rise=rise, fall=fall):
                m = dict(row["measurements"], vout_pgood_rise=rise, vout_pgood_fall=fall)
                derived = compare.derive(dict(row, measurements=m, precise_trip_voltages=True), compare.PGOOD_TIMELINE)
                self.assertEqual((derived["pgood_rise_v"], derived["pgood_fall_v"]), (rise, fall))
                self.assertAlmostEqual(derived["pgood_trip_separation_v"], rise - fall)
                self.assertEqual(derived["pgood_trip_status"], "provisional (spec/0003-pgood.md)")
                checks = derived["checks"]
                self.assertIs(checks["pgood_rising_threshold"], rise_ok)
                self.assertIs(checks["pgood_falling_threshold"], fall_ok)
                self.assertIs(checks["pgood_min_separation"], separation_ok)
                self.assertIsNone(checks["pgood_single_rise_and_fall"])
                self.assertIsNone(checks["pgood_ramp_rate_converged"])

    def test_replay_recognizes_the_previous_waveform_decks_and_trip_precision(self):
        point = compare.Point(*compare.SENTINELS["nominal"])
        load, *_ = compare.build_deck("cross_coupled", point, closed_windows=False)
        ramp, *_ = compare.build_pgood_deck(point, closed_windows=False)
        self.assertEqual(digest(load.encode()), "d7c8cd27d3e093614dc8bb148b6492c24ec8190104ae8c6ff8b9e2de8def2038")
        self.assertEqual(digest(ramp.encode()), "7a4e88a7a9b3840099ba9b5a74c7b319e403bcd92e64b7875e68ac0acc885b95")
        for decimals in (5, 9, 14, 16, 17):
            log = f"vout_pgood_rise = {4.7:.{decimals}e}"
            self.assertEqual(compare.precise_find_output(log, "vout_pgood_rise"), decimals >= 16)

    @requires_sim()
    def test_pgood_trip_precision_uses_the_digits_the_engine_printed(self):
        deck, *_ = compare.build_pgood_deck(compare.Point(*compare.SENTINELS["nominal"]))
        commands = [line for line in deck.splitlines() if line.startswith(("set ", "meas tran vout_pgood_"))]
        names = {"vout_pgood_rise", "vout_pgood_fall"}
        row = next(r for r in record()["records"] if r["id"] == "pgood_dc-nominal")
        for rise, fall, expected in ((4.70000000000001, 4.55999999999999, True), (4.699999, 4.560001, False),
                                     (4.699999999999998, 4.560000000000002, False)):
            with self.subTest(rise=rise), tempfile.TemporaryDirectory() as tmp:
                probe = "\n".join(["* Trip voltage control",
                                   f"vout out 0 pwl(0 {rise} 2u {rise} 3u {fall} 5u {fall})",
                                   "vpg pgood 0 pwl(0 0 1u 0 1.5u 3 3.5u 3 4u 0)",
                                   ".control", "tran 0.1u 5u", *commands, "quit", ".endc", ".end"])
                log = compare.run_spice(probe, Path(tmp), "ngspice")
                m = compare.read_measurements(log, names)
                precise = all(compare.precise_find_output(log, name) for name in names)
                source = dict(row, measurements={**row["measurements"], **m}, precise_trip_voltages=precise)
                checks = compare.derive(source, compare.PGOOD_TIMELINE)["checks"]
                for key in ("pgood_rising_threshold", "pgood_falling_threshold", "pgood_min_separation"):
                    if precise:
                        self.assertIs(checks[key], expected)
                    else:
                        self.assertIn(checks[key], (None, False) if not expected else (None,))

    def test_archived_measurements_that_round_to_a_limit_withhold_the_grade(self):
        row = next(r for r in record()["records"] if r["id"] == "cross_coupled-nominal")
        timeline = {**compare.FULL_TIMELINE, "load_on_s": 22e-6, "load_off_s": 23e-6}
        m = dict(row["measurements"], pulse_min=4.5, pulse_max=5.5, hold_min=4.9, hold_max=5.1,
                 release_max=5.5, all_max=5.5, wake_min=4.5, wake_max=5.0, wake_pre_en=0,
                 vout_at_pgood=4.5, hold_pgood_min=1.5)
        result = compare.derive(dict(row, measurements=m), timeline)["checks"]
        for key in ("s2_loaded_band", "s4_entry_and_hold", "s8_release", "pgood_low_until_4v5",
                    "pgood_high_during_in_band_flat_top"):
            self.assertIsNone(result[key], key)
        self.assertIsNone(compare.wake_hold(dict(m, wake_pre_en=0.001, wake_min=4.8), timeline, None))
        ramp = dict(row, measurements={"vout_pgood_rise": 4.700, "vout_pgood_fall": 4.560, "ref_v": 1.2})
        trips = compare.derive(ramp, compare.PGOOD_TIMELINE)["checks"]
        for key in ("pgood_rising_threshold", "pgood_falling_threshold", "pgood_min_separation"):
            self.assertIsNone(trips[key], key)

    @requires_sim()
    def test_release_and_readiness_resolve_small_excursions_and_exact_touches(self):
        row = next(r for r in record()["records"] if r["id"] == "cross_coupled-nominal")
        timeline = compare.FULL_TIMELINE
        keys = {"all_max", "release_max", "post_max", "hold_min", "hold_max", "hold_pgood_min"}
        # S8 stays open within the solver tolerance term of 5.5 V; PGOOD is graded exactly.
        for peak, logic, grade, s8 in ((5.500001, 1.499999, False, None), (5.5, 1.5, True, None),
                                       (5.500000000001, 1.499999999999, False, None),
                                       (5.49, 1.5, True, True), (5.51, 1.5, True, False)):
            with self.subTest(peak=peak):
                pwl = f"0 5 20u 5 20.0005u {peak} 20.001u 5 24u 5"
                m = self.voltage_control(timeline, pwl, keys, set(), pgood=f"0 {logic} 24u {logic}")
                checks = compare.derive(dict(row, waveform_voltages=True,
                                             release_window_s=timeline["release_window_s"],
                                             measurements={**row["measurements"], **m}), timeline)["checks"]
                self.assertIs(checks["s8_release"], s8)
                self.assertIs(checks["pgood_high_during_in_band_flat_top"], grade)

    def test_s8_withholds_a_grade_within_the_solver_tolerance_of_the_ceiling(self):
        row = next(r for r in record()["records"] if r["id"] == "cross_coupled-nominal")
        timeline = compare.FULL_TIMELINE
        for peak, grade in ((5.490, True), (5.499, None), (5.5, None), (5.501, None), (5.510, False)):
            with self.subTest(peak=peak):
                m = {**row["measurements"], "release_max": peak, "post_max": 5.0, "all_max": peak}
                checks = compare.derive(dict(row, release_window_s=timeline["release_window_s"],
                                             measurements=m), timeline)["checks"]
                self.assertIs(checks["s8_release"], grade)
                self.assertIs(grading.below_ceiling_with_tolerance(peak, 5.5), grade)

    def test_s4_requires_a_full_uninterrupted_hold_after_the_last_entry(self):
        row = next(r for r in record()["records"] if r["id"] == "cross_coupled-nominal")
        m = row["measurements"].copy()
        row = {**row, "measurements": m}
        last = m["t_rise_last"]
        m["wake_pre_en"] = 0.0
        for dwell, passes in [(9e-6, None), (9.999e-6, None), (10e-6, True), (10.001e-6, True)]:
            with self.subTest(dwell=dwell):
                timeline = {**compare.FULL_TIMELINE, "load_on_s": last + dwell}
                self.assertEqual(compare.derive(row, timeline)["checks"]["s4_entry_and_hold"], passes)

    @requires_sim()
    def test_s4_accepts_either_limit_during_the_required_dwell(self):
        row = next(r for r in record()["records"] if r["id"] == "cross_coupled-nominal")
        timeline = {**compare.FULL_TIMELINE, "load_on_s": 12e-6, "idle_window_s": (3e-6, 10e-6)}
        keys = {"wake_pre_en", "wake_min", "wake_max", "t_en_half", "all_max", "idle_min", "idle_max", "hold_max"}
        crossings = {"t_rise_first", "t_rise_last", "t_fall_last", "t_above_5v5"}
        for extreme in (4.4, 4.499999, 4.5, 5.0, 5.5, 5.500001, 5.6):
            with self.subTest(extreme=extreme):
                pwl = f"0 0 0.102u 0 1u 5 9u 5 9.1u {extreme} 9.2u 5 22u 5 23u 5.7"
                m = self.voltage_control(timeline, pwl, keys, crossings)
                self.assertAlmostEqual(m["wake_min"], min(5, extreme), places=14)
                self.assertAlmostEqual(m["wake_max"], max(5, extreme), places=14)
                control = dict(row, measurements={**row["measurements"], **m}, waveform_voltages=True)
                self.assertIs(compare.derive(control, timeline)["checks"]["s4_entry_and_hold"],
                              True if 4.5 <= extreme <= 5.5 else None)
                del control["measurements"]["wake_min"], control["measurements"]["wake_max"]
                # Idle extrema locate either strict excursion in the dwell. A
                # first upper touch or last floor touch cannot locate an exit.
                replay = compare.derive(control, timeline)["checks"]["s4_entry_and_hold"]
                if extreme in compare.BAND:
                    self.assertIn(replay, (True, None))
                else:
                    self.assertIs(replay, True if extreme == 5.0 else None)

    @requires_sim()
    def test_s4_requires_measured_discharge_for_extrema_and_crossing_replay(self):
        row = next(r for r in record()["records"] if r["id"] == "cross_coupled-nominal")
        timeline = {**compare.FULL_TIMELINE, "load_on_s": 22e-6, "load_off_s": 23e-6,
                    "idle_window_s": (2e-6, 22e-6)}
        keys = {"wake_pre_en", "wake_min", "wake_max", "idle_min", "idle_max", "hold_max", "all_max", "t_en_half"}
        crossings = {"t_rise_first", "t_rise_last", "t_fall_last", "t_above_5v5"}
        for initial in (0, 0.001, 0.001000004, -0.001000004, -0.0011, 4.49):
            with self.subTest(initial=initial):
                pwl = f"0 {initial} 0.102u {initial} 1u 5 24u 5"
                m = self.voltage_control(timeline, pwl, keys, crossings)
                control = dict(row, measurements={**row["measurements"], **m}, waveform_voltages=True)
                def grade():
                    return compare.derive(control, timeline)["checks"]["s4_entry_and_hold"]
                expected = True if abs(initial) <= compare.DISCHARGED_MAX_V else None
                self.assertIs(grade(), expected)
                del control["measurements"]["wake_min"], control["measurements"]["wake_max"]
                self.assertIs(grade(), expected)
                del control["measurements"]["wake_pre_en"]
                self.assertIsNone(grade())

    @requires_sim()
    def test_s4_excursion_after_deadline_with_a_shortened_dwell(self):
        timeline = {**compare.FULL_TIMELINE, "load_on_s": 12e-6}
        keys = {"wake_pre_en", "wake_min", "wake_max", "wake_deadline_min", "wake_deadline_max",
                "t_en_half", "all_max"}
        for dip_us, expected in ((9, None), (11, False)):
            with self.subTest(dip_us=dip_us):
                pwl = f"0 0 0.102u 0 1u 5 {dip_us}u 5 {dip_us}.1u 4.4 {dip_us}.2u 5"
                m = self.voltage_control(timeline, pwl, keys, set())
                self.assertIs(compare.wake_hold(m, timeline, None, rounded=False), expected)

    @requires_sim()
    def test_s4_deadline_when_load_allows_more_than_ten_microseconds_of_dwell(self):
        timeline = {**compare.FULL_TIMELINE, "load_on_s": 22e-6, "load_off_s": 23e-6}
        keys = {"wake_pre_en", "wake_min", "wake_max", "all_max", "t_en_half"}
        # The latest entry is EN midpoint + 10 us (10.101 us), even though
        # entry at 11 us would still leave 11 us of dwell before load.
        for plateau, expected in ((4.49, False), (4.499999, False), (4.5, True)):
            with self.subTest(plateau=plateau):
                pwl = f"0 0 0.102u 0 10u {plateau} 11u {plateau} 11.1u 5"
                m = self.voltage_control(timeline, pwl, keys, {"t_rise_first"})
                self.assertIs(compare.wake_hold(m, timeline, None, rounded=False), expected)
        m = self.voltage_control(timeline, "0 0 0.102u 0 10.001u 4.399975 10.201u 4.599975 11u 5 24u 5",
                                 keys, {"t_rise_first"})
        self.assertAlmostEqual(m["wake_min"], 4.499975, places=10)
        self.assertIs(compare.wake_hold(m, timeline, None, rounded=False), False)

    def test_unmeasured_resistor_terminals_preclude_an_s6_pass(self):
        row = next(r for r in record()["records"] if r["id"] == "dickson1-high_cold-open_shunt")
        self.assertTrue(compare.derive(row, compare.FULL_TIMELINE)["s6_pass"])
        row["poly_substrate"] = {"ppolyf_u_1k": {"missing": ["xr:2"]}}
        self.assertIsNone(compare.derive(row, compare.FULL_TIMELINE)["s6_pass"])
        del row["poly_substrate"]
        self.assertIsNone(compare.derive(row, compare.FULL_TIMELINE)["s6_pass"])

    def test_s6_distinguishes_unrefined_peaks_from_verified_passes_and_exceedances(self):
        rows = {r["id"]: r for r in record()["records"]}
        for corner, peak in (("high_hot", 0.29864764622), ("high_cold", 0.25279139539)):
            row = rows["dickson1-" + corner]
            self.assertEqual(row["exceedances"], [])
            self.assertEqual(row["unrefined_peaks"], [
                {"instance": "xdut.xosc.xring2.xp.xm", "model": "pfet_06v0", "metric": "db_forward",
                 "value_v": peak, "bound_v": 0.30}])
            self.assertIsNone(row["derived"]["s6_pass"])
        safe = rows["dickson1-high_cold-open_shunt"]
        self.assertEqual(safe["unrefined_peaks"], [])
        self.assertIs(safe["derived"]["s6_pass"], True)
        failed = rows["cross_coupled-nominal-soft_start"]
        self.assertGreater(len(failed["exceedances"]), 0)
        self.assertIs(failed["derived"]["s6_pass"], False)
        for uid in ("cross_coupled-nominal-soft_start", "dickson1-nominal", "dickson1-low_line"):
            with self.subTest(uid=uid):
                row = rows[uid]
                self.assertIs(row["derived"]["s6_pass"], False)
                self.assertTrue(any(p["metric"] == "db_forward" and p in row["exceedances"]
                                    for p in row["unrefined_peaks"]))

    def test_s6_retains_an_unresolved_dynamic_drain_crossing(self):
        pairs = compare.TerminalPairs.of("xm drain 0 0 0 nfet_03v3", reverse_pnp=True)
        row = next(r for r in record()["records"] if r["id"] == "dickson1-nominal")
        for peak, grade in ((3.6300001, None), (3.633631, None), (3.633632, False), (3.64835, False),
                            (3.68, False), (3.680001, False)):
            with self.subTest(peak=peak):
                voltages = {"0": 0, "drain": peak}
                m = {f"pair{i}_{op}": voltages[a] - voltages[b]
                     for i, (a, b) in enumerate(pairs.pairs) for op in ("min", "max")}
                scored = compare.stress(pairs, m, 3.63)
                crossing = {"instance": "xm", "model": "nfet_03v3", "metric": "ds",
                            "value_v": peak, "bound_v": 3.63}
                self.assertIn(crossing, scored["exceedances"])
                self.assertEqual(crossing in scored["unrefined_peaks"], peak <= 3.68)
                self.assertIs(compare.derive({**row, **scored}, compare.FULL_TIMELINE)["s6_pass"], grade)

    @requires_sim()
    def test_well_to_substrate_controls_grade_both_polarities(self):
        # All PMOS terminals and the PNP emitter/base follow the well. Only
        # the ordinary well and PNP collector junction can exceed a limit.
        dut = ("xm w w w w pfet_03v3 w=2u l=0.5u\n"
               "xhv w w w w pfet_06v0 w=2u l=0.7u\n"
               "xq sub w w pnp_05p00x05p00")
        point = compare.Point(*compare.SENTINELS["nominal"])
        models = compare.verify_pdk(compare.MODEL_SHA).model_lib.parent
        pairs = compare.TerminalPairs.of(dut, reverse_pnp=True, measure_wells=True)
        row = next(r for r in record()["records"] if r["id"] == "dickson1-high_cold")
        for bias, collector, expected in (
                (4.0, 0.0, {("xm", "well_reverse"), ("xq", "well_reverse")}),
                (-0.35, 0.0, {(n, "well_forward") for n in ("xm", "xhv", "xq")}),
                (0.0, 0.35, {("xq", "well_forward")}),
                (3.63, 0.0, set()), (3.50, 0.0, set())):
            with self.subTest(bias=bias, collector=collector), tempfile.TemporaryDirectory() as tmp:
                # The PNP substrate is its collector pin, which has its own source.
                lines = [*compare.corner_header("* well control", point, models), dut,
                         f"vbias w 0 {bias}", f"vsub sub 0 {collector}", ".control", "tran 0.1n 1n",
                         *pairs.lines, "quit", ".endc", ".end"]
                log = compare.run_spice("\n".join(lines), Path(tmp), "ngspice")
                scored = compare.stress(pairs, compare.read_measurements(log, pairs.keys), point.vin)
                self.assertEqual({(e["instance"], e["metric"]) for e in scored["exceedances"]}, expected)
                # The scorer has no ideal-rail binding for w. At 3.63 V the well needs refinement.
                grade = None if bias == 3.63 else not expected
                self.assertIs(compare.derive({**row, **scored}, compare.FULL_TIMELINE)["s6_pass"], grade)

        # Same circuit with the legacy pair inventory has no w/sub or w/0
        # measurement. Zero MOS/PNP terminal differences cannot verify either well.
        legacy = compare.TerminalPairs.of(dut, reverse_pnp=True)
        scored = compare.stress(legacy, dict.fromkeys(legacy.keys, 0.0), point.vin)
        self.assertEqual(scored["well_substrate"]["pfet_03v3"]["missing"], ["xm"])
        self.assertEqual(scored["well_substrate"]["pnp_05p00x05p00"]["missing"], ["xq"])
        self.assertIsNone(compare.derive({**row, **scored}, compare.FULL_TIMELINE)["s6_pass"])

    @requires_sim()
    def test_s8_rejects_peak_only_on_the_falling_load_edge(self):
        point = compare.Point(*compare.SENTINELS["nominal"])
        row = next(r for r in record()["records"] if r["id"] == "cross_coupled-nominal")
        keys = {"all_max", "release_max", "post_max"}
        comparison, *_ = compare.build_deck("cross_coupled", point)
        for source, start in [(comparison, 20e-6), (pulse_energy.deck(), 20.001e-6)]:
            measures = [line for line in source.splitlines() if
                        any(line.startswith((f"meas tran {k} ", f"let {k} =", f"let {k}_window", f"print {k}"))
                            for k in keys)]
            stimulus = f"vrail out 0 pwl(0 5 {start:g} 5 {start+0.5e-9:g} 5.6 {start+1e-9:g} 5)"
            deck = "\n".join(["* falling-edge control", stimulus, ".control", "tran 0.2n 24u",
                               *measures, "quit", ".endc", ".end"])
            with self.subTest(start=start), tempfile.TemporaryDirectory() as tmp:
                log = compare.run_spice(deck, Path(tmp), "ngspice")
                peaks = compare.read_measurements(log, keys)
                self.assertEqual(peaks, {"all_max": 5.6, "release_max": 5.6, "post_max": 5.0})
                timeline = {**compare.FULL_TIMELINE, "load_off_s": start}
                measured = {**row, "release_window_s": [start, 21e-6],
                            "measurements": {**row["measurements"], **peaks}}
                self.assertIs(compare.derive(measured, timeline)["checks"]["s8_release"], False)

        # With a late probe, a high whole-run peak alone cannot place the
        # excursion during release. Both a proved pass and a proved fail survive replay.
        for whole, late, expected in [(5.6, 5.0, None), (5.5, 5.0, None), (5.6, 5.6, False)]:
            m = dict(row["measurements"], all_max=whole, release_max=late, post_max=5.0)
            self.assertIs(compare.derive({**row, "measurements": m}, compare.FULL_TIMELINE)["checks"]["s8_release"],
                          expected)

    def test_record_binds_the_committed_inputs(self):
        data = record()
        self.assertEqual(data["inputs"]["design_netlist_sha256"], digest(NETLIST.read_bytes()))
        self.assertEqual(data["inputs"]["compare_sha256"], digest(Path(compare.__file__).read_bytes()))
        self.assertEqual(data["inputs"]["model_sha256"], compare.MODEL_SHA)
        self.assertEqual(data["inputs"]["terminal_stress_sha256"], digest((SIM / "harness/terminal_stress.py").read_bytes()))
        self.assertEqual(data["spec"]["s6_bounds_v"], compare.S6)
        self.assertEqual(data["spec"]["pgood_trip_status"], "provisional (spec/0003-pgood.md)")
        self.assertEqual(data["spec"]["pgood_rising_range_v"], [4.700, 4.740])
        self.assertEqual(data["spec"]["pgood_falling_range_v"], [4.520, 4.560])
        self.assertEqual(data["spec"]["pgood_min_separation_v"], 0.140)
        selected = [r["poly_substrate"] for r in data["records"]
                    if r["candidate"] == "cross_coupled" and r["variant"] == "shunt"]
        self.assertEqual(len(selected), 5)
        self.assertTrue(all(not g["missing"] for row in selected for g in row.values()))
        self.assertEqual(max(row["ppolyf_u_1k"]["max_v"] for row in selected), 3.63)
        self.assertAlmostEqual(max(row["ppolyf_u_1k_6p0"]["max_v"] for row in selected), 5.36289, places=5)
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
            deck, *_ = compare.build_deck(candidate, compare.Point(*compare.SENTINELS[sentinel]), variant,
                                          compare.ARCHIVED_TIMELINE, measure_poly=False, measure_wells=False,
                                          measure_load_edges=False, measure_discharge=False, measure_s5=False,
                                          waveform_voltages=False)
            self.assertEqual(row["deck_sha256"], digest(deck.encode()), row["id"])
            self.assertEqual(row["point"], data["sentinels"][sentinel])
            windows = {"release_window_s"} if "release_max" in row["measurements"] else set()
            self.assertEqual(set(row), windows | {"id", "candidate", "sentinel", "variant", "point", "deck_sha256",
                                        "measurements", "mos_v", "max_mim_v", "max_pnp_eb_v", "max_pnp_be_v",
                                        "poly_substrate", "well_substrate", "exceedances", "unrefined_peaks", "derived", "log_sha256", "fleet_engine_version"})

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
        original = json.loads((RECORD.parent / "comparison.json").read_bytes())
        for row, old in zip(data["records"], original["records"], strict=True):
            with self.subTest(unit=row["id"]):
                for key in ("id", "deck_sha256", "log_sha256"):
                    self.assertEqual(row[key], old[key])
                measurements = row["measurements"].copy()
                if "vout_at_pgood" in measurements:
                    self.assertLess(measurements.pop("pgood_initial"), compare.PGOOD_LOGIC_V)
                self.assertEqual(measurements, old["measurements"])
                with gzip.open(SIM / f"topology-compare/records/logs/{row['id']}.log.gz", "rb") as log:
                    raw = log.read()
                self.assertEqual(row["log_sha256"], digest(raw))
                replayed = compare.record_from_log(row["id"], raw.decode(), deck_sha256=row["deck_sha256"])
                committed = {k: v for k, v in row.items() if k not in ("fleet_engine_version", "log_sha256")}
                self.assertEqual(replayed, committed)

    def test_record_from_log_names_a_non_finite_measurement(self):
        with gzip.open(SIM / "topology-compare/records/logs/cross_coupled-nominal.log.gz", "rt") as log:
            corrupted, replaced = re.subn(r"(?m)^(hold_min\s*=\s*)\S+", r"\g<1>1e400", log.read())
        self.assertEqual(replaced, 1)
        with self.assertRaises(ValueError) as failure:
            compare.record_from_log("cross_coupled-nominal", corrupted, deck_sha256=next(
                row["deck_sha256"] for row in record()["records"] if row["id"] == "cross_coupled-nominal"))
        self.assertIn("Missing or non-finite ngspice measurements ['hold_min']", str(failure.exception))

    def stage_unit(self, run, row, netlist_hash):
        uid = row["id"]
        folder = run / uid
        folder.mkdir()
        raw_log = gzip.decompress((compare.LOGS / f"{uid}.log.gz").read_bytes())
        (folder / "stdout").write_bytes(raw_log + b"\n")
        (folder / "stderr").touch()
        unit = {"id": uid, "status": "pass", "engine_version": 47, "deck_sha256": row["deck_sha256"],
                "stdout": f"{uid}/stdout", "stderr": f"{uid}/stderr"}
        hashes = {"charge_pump.spice": netlist_hash}
        completion = {"result": unit, "key": {"deck_sha256": row["deck_sha256"], "inputs": hashes, "includes": hashes}}
        (folder / "unit.json").write_text(json.dumps(completion))
        return unit

    def test_partial_fleet_run_is_bound_to_its_deck_and_keeps_the_archive(self):
        row = next(r for r in record()["records"] if r["id"] == "cross_coupled-nominal")
        log = compare.LOGS / (row["id"] + ".log.gz")
        archived = log.read_bytes()
        netlist_hash = digest(NETLIST.read_bytes())
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            unit = self.stage_unit(run, row, netlist_hash)
            report = run / "report.json"
            report.write_text(json.dumps({"mode": "decks", "units": [unit]}))
            result = compare.collect(run)
            output = run / "comparison.json"
            published = output.read_bytes()
            self.assertEqual(result, json.loads(published))
            prior = json.loads((compare.LOGS.parent / "comparison.json").read_bytes())
            self.assertEqual(result["environment"]["pdk"], prior["environment"]["pdk"])
            self.assertEqual(result["inputs"]["model_sha256"], prior["inputs"]["model_sha256"])
            actual = next(r for r in result["records"] if r["id"] == row["id"])
            self.assertEqual(actual["log_sha256"], digest((run / unit["stdout"]).read_bytes()))

            for worker in ({"pdk": {"variant": "gf180mcuA"}},
                           {"pdk": {"stamp_text": "open_pdks other-revision"}},
                           {"pdk_stamp_comparison": {"status": "mismatch"}},
                           {"model_inputs": [{"name": "models/design.ngspice", "sha256": "a" * 64}]}):
                with self.subTest(worker=worker):
                    environment = {"remote": {"fleet": [{}, {"worker_environment": worker}]}}
                    report.write_text(json.dumps({"mode": "decks", "units": [unit], "environment": environment}))
                    with self.assertRaisesRegex(ValueError, "fleet.*PDK"):
                        compare.collect(run)
            report.write_text(json.dumps({"mode": "decks", "units": [unit],
                                          "environment": {"remote": {"runner_models_lib_sha256": "a" * 64}}}))
            with self.assertRaisesRegex(ValueError, "fleet model library"):
                compare.collect(run)
            self.assertEqual(output.read_bytes(), published)
            report.write_text(json.dumps({"mode": "decks", "units": [unit]}))

            sidecar = run / unit["id"] / "unit.json"
            completion = json.loads(sidecar.read_bytes())
            for field in ("inputs", "includes"):
                with self.subTest(field=field):
                    completion["key"][field]["charge_pump.spice"] = digest(NETLIST.read_bytes().replace(
                        b"units=284", b"units=260"))
                    sidecar.write_text(json.dumps(completion))
                    with self.assertRaisesRegex(ValueError, row["id"] + ".*charge_pump.spice"):
                        compare.collect(run)
                    completion["key"][field]["charge_pump.spice"] = netlist_hash
                    self.assertEqual(output.read_bytes(), published)
            sidecar.unlink()
            with self.assertRaisesRegex(ValueError, row["id"] + ".*unit.json"):
                compare.collect(run)

            unit["deck_sha256"] = "0" * 64
            completion["key"]["deck_sha256"] = unit["deck_sha256"]
            completion["result"] = unit
            sidecar.write_text(json.dumps(completion))
            report.write_text(json.dumps({"mode": "decks", "units": [unit]}))
            with self.assertRaisesRegex(ValueError, row["id"] + ".*deck_sha256"):
                compare.collect(run)
            self.assertEqual(output.read_bytes(), published)
            self.assertEqual(log.read_bytes(), archived)

    def test_archive_and_partial_replay_refuse_incompatible_pdk_provenance(self):
        prior = json.loads((compare.LOGS.parent / "comparison.json").read_bytes())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run = root / "run"
            run.mkdir()
            row = prior["records"][0]
            unit = self.stage_unit(run, row, digest(NETLIST.read_bytes()))
            (run / "report.json").write_text(json.dumps({"mode": "decks", "units": [unit]}))
            archive = root / "comparison.json"
            output = root / "comparison-regraded.json"
            output.write_text("previous grade")
            (run / "comparison.json").write_text("previous partial grade")
            with patch.object(compare, "LOGS", root / "logs"), patch.object(compare, "RECORD", output):
                for section, field, replacement in (
                    (prior["inputs"], "model_sha256", {}),
                    (prior["environment"]["pdk"], "model_sha256", {"sm141064.ngspice": "a" * 64}),
                    (prior["environment"]["pdk"], "variant", "gf180mcuA"),
                    (prior["environment"]["pdk"], "revision", "other-revision"),
                ):
                    with patch.dict(section, {field: replacement}):
                        archive.write_text(json.dumps(prior))
                        for source in (None, run):
                            with self.subTest(field=field, source=source), self.assertRaisesRegex(ValueError, "archived PDK"):
                                compare.collect(source)
                self.assertEqual(output.read_text(), "previous grade")
                self.assertEqual((run / "comparison.json").read_text(), "previous partial grade")

    def test_full_run_rejects_a_changed_collector_divider(self):
        original = NETLIST.read_bytes()
        self.assertEqual(original.count(b"units=284"), 1)
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            units = [self.stage_unit(run, row, digest(original)) for row in record()["records"]]
            (run / "report.json").write_text(json.dumps({"mode": "decks", "units": units}))
            result = compare.collect(run)
            self.assertEqual(result["inputs"]["design_netlist_sha256"], digest(original))
            published = (run / "comparison.json").read_bytes()
            changed = run / "charge_pump.spice"
            changed.write_bytes(original.replace(b"units=284", b"units=260"))
            with patch.object(compare, "DESIGN_NETLIST", changed):
                with self.assertRaisesRegex(ValueError, "submitted .*charge_pump.spice"):
                    compare.collect(run)
            self.assertEqual((run / "comparison.json").read_bytes(), published)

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
        self.assertEqual((selected["s2_pass_sentinels"], selected["s2_pass_from_archived_bounds"],
                          selected["s2_unknown_sentinels"]), (5, 5, 0))
        self.assertGreaterEqual(selected["loaded_min_v"], compare.BAND[0])
        self.assertLessEqual(selected["loaded_max_v"], compare.BAND[1])
        self.assertLessEqual(selected["thin_oxide_max_v"], compare.S6["03v3"])
        self.assertLessEqual(selected["thick_oxide_max_v"], compare.S6["06v0"])
        self.assertLessEqual(selected["ripple_max_v"], compare.RIPPLE_MAX_V)
        self.assertGreater(selected["forward_junction_max_v"], compare.S6["forward"])
        self.assertIn("pgood_dc", summary)
        self.assertEqual(set(summary["pgood_dc"]), {"rise_v", "fall_v", "ref_v"})
        self.assertEqual(summary["pgood_dc"]["rise_v"], [4.55727, 4.74902])
        self.assertEqual(summary["pgood_dc"]["fall_v"], [4.55485, 4.74445])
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
