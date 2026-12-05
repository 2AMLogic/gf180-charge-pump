"""Reference bypass on the routed pump (issue #260): the variant circuit, its probes and its fleet record."""

import contextlib
import gzip
import importlib.util
import io
import json
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "sim"
HV = ROOT / "layout/hv"
BYPASS = HV / "probes/reference-decap"
ROUTED = HV / "probes/routed-corners"
INTERCONNECT = HV / "probes/interconnect"
BOUND_V = 6.0
MARGIN_V = 0.1


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_bypass():
    """The bench with the routed bench and the HV `compare` it imports, apart from other screens' modules."""
    with patch.dict(sys.modules), patch.object(sys, "path", list(sys.path)):
        # A cached topology-compare/compare.py would mask the bench's hv-variant/compare.py.
        for stem in ("compare", "routed_corners_bench", "bench"):
            sys.modules.pop(stem, None)
        return load("reference_bypass", BYPASS / "bench.py")


def probes():
    return json.loads((BYPASS / "probes.json").read_text())


def peak(measurements):
    return max(measurements["c1a"]["max"], measurements["c1b"]["max"])


class VariantCircuit(unittest.TestCase):
    def setUp(self):
        self.bypass = load_bypass()
        self.routed_text = gzip.decompress((INTERCONNECT / "capacitance.spice.gz").read_bytes()).decode()

    def test_only_the_reference_bypass_changes(self):
        bypass = self.bypass
        self.assertEqual(bypass.circuit_text(0), self.routed_text)
        self.assertEqual(self.routed_text.splitlines().count(bypass.ROUTED_BYPASS), 1)
        self.assertEqual(bypass.circuit_text(), self.routed_text.replace(
            bypass.ROUTED_BYPASS, "XC436 ref vss cap_mim_2f0_m4m5_noshield c_length=40u c_width=40u m=8"))
        self.assertEqual(len(bypass.circuit_text().splitlines()), len(self.routed_text.splitlines()))
        for units in (1, 3, bypass.UNITS):
            self.assertEqual(bypass.circuit_text(units), self.routed_text.replace(
                bypass.ROUTED_BYPASS, "XC436 ref vss cap_mim_2f0_m4m5_noshield c_length=40u c_width=40u"
                                      + ("" if units == 1 else f" m={units}")))
        self.assertEqual(bypass.circuit_text(0, "untied"), "\n".join(
            line for line in self.routed_text.splitlines()
            if tuple(line.split()[:3]) not in bypass.MOVING_COUPLING) + "\n")
        with self.assertRaises(ValueError):
            bypass.circuit_text(0, "short")

    def test_committed_circuit_is_the_derivation(self):
        self.assertEqual(gzip.decompress((BYPASS / "capacitance.spice.gz").read_bytes()).decode(),
                         self.bypass.circuit_text())

    def test_a_stale_circuit_is_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            stale = Path(temp) / "stale.spice.gz"
            stale.write_bytes(gzip.compress(b"* stale\n"))
            with patch.object(self.bypass, "CIRCUIT", stale), self.assertRaises(ValueError):
                self.bypass.adopt()


class SameBench(unittest.TestCase):
    def test_the_decks_and_the_request_are_the_routed_bench_s(self):
        bypass = load_bypass()
        record = json.loads((ROUTED / "results/measurements.json").read_text())
        with patch.object(bypass.compare, "verify_pdk"), tempfile.TemporaryDirectory() as temp:
            bypass.render(Path(temp) / "variant")
            with patch.dict(sys.modules), patch.object(sys, "path", list(sys.path)):
                sys.modules.pop("compare", None)
                plain = load("routed_bench_plain", ROUTED / "bench.py")
            with patch.object(plain.compare, "verify_pdk"):
                plain.render(Path(temp) / "routed")
            variant = json.loads((Path(temp) / "variant/request.json").read_text())
            decks = Path(temp) / "variant/decks"
            self.assertEqual((Path(temp) / "variant/request.json").read_bytes(),
                             (Path(temp) / "routed/request.json").read_bytes())
            self.assertEqual({deck["id"] for deck in variant["decks"]}, record["results"].keys())
            for uid, row in record["results"].items():
                with self.subTest(case=uid):
                    self.assertEqual(sha256((decks / f"{uid}.cir").read_bytes()).hexdigest(), row["deck_sha256"])
            self.assertNotEqual((decks / "charge_pump_hv.spice").read_bytes(),
                                (Path(temp) / "routed/decks/charge_pump_hv.spice").read_bytes())
        self.assertEqual(bypass.input_hashes()["device_and_capacitance_netlist_sha256"],
                         sha256(bypass.circuit_text().encode()).hexdigest())


class ProposedChange(unittest.TestCase):
    """`reference-bypass.patch`, and the verification receipt of the macro it regenerates."""

    def setUp(self):
        self.macro = load("reference_macro", BYPASS / "macro.py")
        self.receipt = json.loads((BYPASS / "macro.json").read_text())

    def test_patch_moves_only_the_hv_bandgap_bypass(self):
        with tempfile.TemporaryDirectory() as temp:
            shutil.copytree(ROOT / "design", Path(temp) / "design", ignore=shutil.ignore_patterns("__pycache__"))
            subprocess.run(["git", "apply", str(BYPASS / "reference-bypass.patch")], cwd=temp, check=True)
            committed, patched = self.macro.regenerated_netlists(temp, sys.executable)
        self.assertEqual([line for line in committed.splitlines() if line.startswith("xdec ref vss")],
                         ["xdec ref vss cap_mim_2f0_m4m5_noshield c_length=26u c_width=26u"])
        self.assertEqual(patched.replace(self.macro.BYPASS, "xdec ref vss cap_mim_2f0_m4m5_noshield"
                                                         " c_length=26u c_width=26u"), committed)
        self.assertEqual(self.receipt["design_netlist_sha256"], sha256(patched.encode()).hexdigest())

    def test_receipt_binds_the_patch_to_a_verified_macro(self):
        receipt, macro = self.receipt, self.macro
        self.assertEqual(receipt["patch_sha256"], sha256((BYPASS / "reference-bypass.patch").read_bytes()).hexdigest())
        self.assertEqual(receipt["committed_design_netlist_sha256"],
                         sha256((ROOT / "design/charge_pump_hv.spice").read_bytes()).hexdigest())
        record, verification = receipt["record"], receipt["verification"]
        self.assertEqual((record["instances"], record["instances_by_model"]["cap_mim_2f0_m4m5_noshield"]), (455, 151))
        self.assertEqual((verification["gds_sha256"], record["netlist_sha256"]),
                         (record["gds_sha256"], receipt["design_netlist_sha256"]))
        self.assertEqual(verification["native_lvs"], {"devices": {"Match": 455}, "nets": {"Match": 56},
                                                      "pins": {"Match": 5}, "status": "match"})
        self.assertEqual(verification["klt_lvs"]["status"], "match")
        self.assertEqual(verification["klt_lvs"]["counts"]["devices"],
                         {"layout": 455, "reference": 455, "matched": 455})
        self.assertEqual(verification["klt_drc"]["violations"], 0)
        self.assertEqual((verification["native_vout_open"]["status"], verification["klt_vout_open"]["status"]),
                         ("mismatch", "mismatch"))
        committed = json.loads((HV / "verification.json").read_text())
        self.assertEqual(receipt["entries_equal_to_the_committed_macro"], sorted(macro.UNCHANGED))
        for entry in macro.UNCHANGED:
            self.assertEqual(verification[entry], committed[entry])


class StartUpProbes(unittest.TestCase):
    def setUp(self):
        self.bypass = load_bypass()
        self.document = probes()
        self.rows = {row["id"]: row for row in self.document["probes"]}

    def test_every_probe_binds_its_circuit_and_deck(self):
        bypass = self.bypass
        self.assertEqual(len(set(self.rows)), len(bypass.probe_plans()))
        self.assertEqual(set(self.rows), {bypass.probe_id(*plan) for plan in bypass.probe_plans()})
        for row in self.document["probes"]:
            with self.subTest(probe=row["id"]):
                deck, keys = bypass.probe_deck(row["corner"], row["units"], row["control"])
                self.assertEqual(row["deck_sha256"], sha256(deck.encode()).hexdigest())
                self.assertEqual(row["circuit_sha256"],
                                 sha256(bypass.circuit_text(row["units"], row["control"]).encode()).hexdigest())
                self.assertEqual(row["id"], bypass.probe_id(row["corner"], row["units"], row["control"]))
                self.assertEqual(set(row["measurements"]), {*keys, "out"})
                for node, values in row["measurements"].items():
                    self.assertLessEqual(values["late_max"], values["max"])
        self.assertEqual(self.document["engine"], "ngspice 47")
        self.assertEqual(self.document["routed_device_and_capacitance_netlist_sha256"], bypass.routed_hash())

    def test_the_peak_is_a_start_up_excursion_of_the_reference(self):
        for corner in self.bypass.FAILING:
            with self.subTest(sentinel=corner):
                base = self.rows[f"{corner}-bypass0-plain"]["measurements"]
                self.assertGreater(peak(base), BOUND_V)
                self.assertLess(max(base["ref"]["at"], base["c1b"]["at"]), 1e-6)
                # The settled plates stay under the bound: the excursion belongs to the first microsecond.
                self.assertLess(max(base["c1a"]["late_max"], base["c1b"]["late_max"]), BOUND_V - 0.2)
                # The bandgap's own emitter node barely moves while its output is kicked up.
                self.assertGreater(base["ref"]["max"] - base["ref"]["late_max"], 0.05)
                self.assertLess(base["xref_vf"]["max"] - base["xref_vf"]["late_max"], 0.01)
                self.assertGreater(base["vr"]["max"] - base["vr"]["late_max"], 0.15)
                # An ideal source on `ref` removes the excursion; dropping the routed coupling
                # from `v1`, `pgood`, `vout` and `vr` removes most of it.
                ideal = self.rows[f"{corner}-bypass{self.bypass.UNITS}-ideal_ref"]["measurements"]
                self.assertLess(ideal["ref"]["max"] - ideal["ref"]["late_max"], 0.005)
                self.assertLess(peak(ideal), peak(base) - 0.15)
                untied = self.rows[f"{corner}-bypass0-untied"]["measurements"]
                self.assertLess(untied["ref"]["max"] - untied["ref"]["late_max"],
                                (base["ref"]["max"] - base["ref"]["late_max"]) / 2)
                self.assertLess(peak(untied), peak(base) - 0.16)
                self.assertGreater(peak(untied), peak(ideal))

    def test_eight_units_are_the_smallest_sweep_size_100_mV_under_the_bound(self):
        passing = [units for units in self.bypass.SWEEP if all(
            peak(self.rows[self.bypass.probe_id(c, units)]["measurements"]) <= BOUND_V - MARGIN_V
            for c in self.bypass.FAILING)]
        self.assertEqual(passing, [self.bypass.UNITS, 16])
        for corner in self.bypass.FAILING:
            base = self.rows[f"{corner}-bypass0-plain"]["measurements"]
            for units in (3, 4, 6, self.bypass.UNITS, 16):
                fixed = self.rows[f"{corner}-bypass{units}-plain"]["measurements"]
                self.assertLess(peak(fixed), peak(base))
                self.assertLess(fixed["ref"]["max"], base["ref"]["max"])

    def test_the_bypass_lowers_every_3p63v_corner_and_leaves_the_low_ones_alone(self):
        for corner, (mos, _, _, _, _, vin) in {**self.bypass.compare.SENTINELS, **self.bypass.EXTRA_CORNERS}.items():
            if corner in self.bypass.FAILING:
                continue
            base = self.rows[f"{corner}-bypass0-plain"]["measurements"]
            fixed = self.rows[f"{corner}-bypass{self.bypass.UNITS}-plain"]["measurements"]
            with self.subTest(corner=corner):
                self.assertLess(peak(fixed), peak(base) + 0.01)
                if vin > 3.6:
                    self.assertLess(peak(fixed), BOUND_V - 0.04)
                else:
                    self.assertAlmostEqual(peak(fixed), peak(base), delta=0.25)


class FleetRecord(unittest.TestCase):
    def setUp(self):
        self.bypass = load_bypass()
        self.fixed = json.loads((BYPASS / "results/measurements.json").read_text())
        self.routed = json.loads((ROUTED / "results/measurements.json").read_text())
        self.corners = list(self.bypass.compare.SENTINELS)

    def plate_peak(self, directory, corner):
        pairs = self.bypass.routed.physical_pairs()
        raw = gzip.decompress((directory / f"load-{corner}.log.gz").read_bytes()).decode()
        extrema = pairs.extrema(self.bypass.compare.read_measurements(raw, pairs.keys))
        return max(extrema[pair][1] for pair in (("xdut.c1a", "0"), ("xdut.c1b", "0")))

    def test_results_replay(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.bypass.routed.check(BYPASS / "results", self.bypass.input_hashes())
        self.assertIn("Verified 10 routed simulations", out.getvalue())
        self.assertEqual(self.fixed["device_and_capacitance_netlist_sha256"],
                         sha256(self.bypass.circuit_text().encode()).hexdigest())
        self.assertEqual(self.fixed["routed_device_and_capacitance_netlist_sha256"],
                         sha256(gzip.decompress((INTERCONNECT / "capacitance.spice.gz").read_bytes())).hexdigest())
        self.assertEqual(self.fixed["reference_bypass_units"], self.bypass.UNITS)
        for key in ("gds_sha256", "wire_resistance", "wire_capacitance_corner", "engine",
                    "pdk_model_hashes_on_submit_host"):
            self.assertEqual(self.fixed[key], self.routed[key])
        self.assertEqual(set(self.fixed["results"]), set(self.routed["results"]))

    def test_no_reverse_exceedance_and_the_same_decks(self):
        for uid, row in self.fixed["results"].items():
            with self.subTest(case=uid):
                self.assertEqual(row["deck_sha256"], self.routed["results"][uid]["deck_sha256"])
                if uid.startswith("load-"):
                    self.assertEqual((row["reverse_exceedances"], row["reverse_failures"]), (0, []))
        self.assertEqual({c: self.routed["results"][f"load-{c}"]["reverse_exceedances"] for c in self.corners},
                         {"nominal": 0, "low_line": 0, "release": 0, "high_cold": 8, "high_hot": 4})

    def test_the_plate_peaks_over_the_whole_transient_match_the_start_up_probes(self):
        rows = {row["id"]: row for row in probes()["probes"]}
        for corner in self.corners:
            for label, directory, suffix in (("routed", ROUTED / "results", "bypass0"),
                                             ("bypass", BYPASS / "results", f"bypass{self.bypass.UNITS}")):
                with self.subTest(sentinel=corner, circuit=label):
                    probe = rows[f"{corner}-{suffix}-plain"]["measurements"]
                    self.assertAlmostEqual(self.plate_peak(directory, corner),
                                           max(probe["c1a"]["max"], probe["c1b"]["max"]), delta=5e-4)
        for corner in self.bypass.FAILING:
            self.assertLess(self.plate_peak(BYPASS / "results", corner), BOUND_V - MARGIN_V)
            self.assertGreater(self.plate_peak(ROUTED / "results", corner), BOUND_V)

    def test_the_sizing_row_is_unchanged(self):
        for corner in self.corners:
            fixed, base = (record[f"load-{corner}"] for record in (self.fixed["results"], self.routed["results"]))
            with self.subTest(sentinel=corner):
                for key, tolerance in (("hold_min", 0.01), ("hold_max", 0.01), ("settled_min", 0.001),
                                       ("settled_max", 0.001), ("release_peak", 0.006)):
                    self.assertAlmostEqual(fixed["measurements"][key], base["measurements"][key], delta=tolerance)
                self.assertLessEqual(fixed["measurements"]["all_max"], base["measurements"]["all_max"] + 0.002)
                # The same disclosed forward-junction miss on the same device, and nothing new over 0.30 V.
                self.assertEqual({k: v for k, v in fixed["worst_forward"].items() if k != "value_v"},
                                 {k: v for k, v in base["worst_forward"].items() if k != "value_v"})
                self.assertAlmostEqual(fixed["worst_forward"]["value_v"], base["worst_forward"]["value_v"], delta=0.001)
                self.assertLessEqual(fixed["forward_exceedances"], base["forward_exceedances"])
                off, before = (record[f"shutdown-{corner}"] for record in (self.fixed["results"], self.routed["results"]))
                self.assertTrue(off["shutdown_pass"])
                self.assertAlmostEqual(off["discharge_to_0p1_us"], before["discharge_to_0p1_us"], delta=0.1)


if __name__ == "__main__":
    unittest.main()
