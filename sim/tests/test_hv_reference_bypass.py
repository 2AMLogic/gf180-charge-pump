"""Reference bypass on the routed pump (issue #260): the study that sized it, and the landed pump."""

import contextlib
import gzip
import io
import json
from hashlib import sha256
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "sim"
HV = ROOT / "layout/hv"
BYPASS = HV / "probes/reference-decap"
ATTRIBUTION = HV / "probes/low-line-attribution"
#: The pump as routed before the bypass landed: its circuit and its ten fleet cases, frozen beside the study.
AS_ROUTED_CIRCUIT = BYPASS / "as-routed.capacitance.spice.gz"
AS_ROUTED = BYPASS / "as-routed"
#: The landed pump: the re-extracted circuit and its ten fleet cases.
ROUTED = HV / "probes/routed-corners"
INTERCONNECT = HV / "probes/interconnect"
sys.path.insert(0, str(ROOT))
from sim.tests.support import FORMER, load  # noqa: E402

BOUND_V = 6.0
MARGIN_V = 0.1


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
        self.routed_text = gzip.decompress(AS_ROUTED_CIRCUIT.read_bytes()).decode()

    def test_the_frozen_circuit_is_the_one_the_study_ran_on(self):
        bypass = self.bypass
        self.assertEqual(sha256(self.routed_text.encode()).hexdigest(), bypass.AS_ROUTED_CIRCUIT_SHA256)
        self.assertEqual(bypass.routed_hash(), bypass.AS_ROUTED_CIRCUIT_SHA256)
        self.assertEqual(bypass.input_hashes()["gds_sha256"], bypass.AS_ROUTED_GDS_SHA256)
        self.assertNotEqual(bypass.AS_ROUTED_GDS_SHA256, sha256((HV / "charge_pump_hv.gds").read_bytes()).hexdigest())
        with patch.object(bypass, "ROUTED_CIRCUIT", INTERCONNECT / "capacitance.spice.gz"), self.assertRaises(ValueError):
            bypass.routed_hash()

    def test_the_landed_circuit_carries_the_bypass(self):
        landed = gzip.decompress((INTERCONNECT / "capacitance.spice.gz").read_bytes()).decode()
        self.assertNotIn(self.bypass.ROUTED_BYPASS, landed.splitlines())
        cards = [line.split() for line in landed.splitlines()
                 if line.split()[1:4] == ["ref", "vss", "cap_mim_2f0_m4m5_noshield"]]
        self.assertEqual(len(cards), self.bypass.UNITS)
        for card in cards:
            self.assertEqual(card[4:], ["c_length=40u", "c_width=40u"])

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


class LandedChange(unittest.TestCase):
    """`reference-bypass.patch` is the change that landed, and the macro it landed on is the one it proposed."""

    def setUp(self):
        self.macro = load("reference_macro", BYPASS / "macro.py")
        self.receipt = json.loads((BYPASS / "macro.json").read_text())

    def test_the_patch_is_exactly_the_landed_change(self):
        with tempfile.TemporaryDirectory() as temp:
            former = self.macro.unpatched_netlist(Path(temp) / "scratch", sys.executable)
        landed = (FORMER / "charge_pump_hv.spice").read_text()
        self.assertEqual([line for line in former.splitlines() if line.startswith("xdec ref vss")],
                         [self.macro.FORMER])
        self.assertEqual(landed.replace(self.macro.BYPASS, self.macro.FORMER), former)
        self.assertEqual(len(former.splitlines()), len(landed.splitlines()))
        self.assertEqual(self.receipt["committed_design_netlist_sha256"], sha256(former.encode()).hexdigest())
        self.assertEqual(self.receipt["design_netlist_sha256"], sha256(landed.encode()).hexdigest())

    def test_the_landed_macro_is_the_proposed_one(self):
        receipt, macro = self.receipt, self.macro
        # Eight units are the design that record was followed by; issue #425 raised them to 64.
        self.assertIn(macro.BYPASS, (HV / "probes/bypass8-west-vout/design/charge_pump_hv.spice").read_text().splitlines())
        self.assertEqual(receipt["patch_sha256"], sha256((BYPASS / "reference-bypass.patch").read_bytes()).hexdigest())
        record, verification = receipt["record"], receipt["verification"]
        self.assertEqual(json.loads((FORMER / "record.json").read_text()), record)
        self.assertEqual(json.loads((FORMER / "verification.json").read_text()), verification)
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
        self.assertEqual(receipt["entries_equal_to_the_committed_macro"], sorted(macro.UNCHANGED))
        # The pre-landing macro: the same checks on 448 devices and 144 MIM plates.
        self.assertEqual(receipt["entries_differing_from_the_committed_macro"],
                         ["gds_sha256", "klt_lvs", "native_lvs", "native_vout_open"])
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.macro.main(["--check"])
        self.assertIn("binds the macro that landed the bypass to the patch", out.getvalue())
        with tempfile.TemporaryDirectory() as temp:
            altered = Path(temp) / "macro.json"
            altered.write_text(json.dumps({**self.receipt, "design_netlist_sha256": "0" * 64}))
            with patch.object(self.macro, "RECEIPT", altered), self.assertRaises(SystemExit) as refused:
                self.macro.main(["--check"])
        self.assertIn("['design_netlist_sha256']", str(refused.exception))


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
    """The study's two arms: ten cases as routed, without the bypass, and the same ten with it."""

    def setUp(self):
        self.bypass = load_bypass()
        self.fixed = json.loads((BYPASS / "results/measurements.json").read_text())
        self.routed = json.loads((AS_ROUTED / "measurements.json").read_text())
        self.corners = list(self.bypass.compare.SENTINELS)

    def plate_peak(self, directory, corner, adopt):
        adopt()
        pairs = self.bypass.routed.physical_pairs()
        raw = gzip.decompress((directory / f"load-{corner}.log.gz").read_bytes()).decode()
        extrema = pairs.extrema(self.bypass.compare.read_measurements(raw, pairs.keys))
        return max(extrema[pair][1] for pair in (("xdut.c1a", "0"), ("xdut.c1b", "0")))

    def test_results_replay(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.bypass.main(["check"])
        self.assertEqual(out.getvalue().count("Verified 10 routed simulations"), 2)
        self.assertEqual(self.fixed["device_and_capacitance_netlist_sha256"],
                         sha256(self.bypass.circuit_text().encode()).hexdigest())
        self.assertEqual(self.fixed["routed_device_and_capacitance_netlist_sha256"],
                         sha256(gzip.decompress(AS_ROUTED_CIRCUIT.read_bytes())).hexdigest())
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
            for label, directory, suffix, adopt in (
                ("routed", AS_ROUTED, "bypass0", self.bypass.adopt_as_routed),
                ("bypass", BYPASS / "results", f"bypass{self.bypass.UNITS}", self.bypass.adopt),
            ):
                with self.subTest(sentinel=corner, circuit=label):
                    probe = rows[f"{corner}-{suffix}-plain"]["measurements"]
                    self.assertAlmostEqual(self.plate_peak(directory, corner, adopt),
                                           max(probe["c1a"]["max"], probe["c1b"]["max"]), delta=5e-4)
        for corner in self.bypass.FAILING:
            self.assertLess(self.plate_peak(BYPASS / "results", corner, self.bypass.adopt), BOUND_V - MARGIN_V)
            self.assertGreater(self.plate_peak(AS_ROUTED, corner, self.bypass.adopt_as_routed), BOUND_V)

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


class LowLineAttribution(unittest.TestCase):
    """The 30.6 mV drop of the landed pump's low-line hold is its routing's, not the bypass's."""

    def setUp(self):
        # The probe's bench imports the HV `compare` by name: drop any cached namesake first, as load_bypass does.
        with patch.dict(sys.modules), patch.object(sys, "path", list(sys.path)):
            for stem in ("compare", "routed_corners_bench"):
                sys.modules.pop(stem, None)
            self.probe = load("low_line_attribution", ATTRIBUTION / "bench.py")
        self.record = json.loads((ATTRIBUTION / "measurements.json").read_text())

    @staticmethod
    def is_unit(line):
        parts = line.split()
        return parts[1:5] == ["ref", "vss", "cap_mim_2f0_m4m5_noshield", "c_length=40u"] and parts[5:] == ["c_width=40u"]

    def test_the_probe_is_the_landed_circuit_with_only_the_bypass_reverted(self):
        landed = gzip.decompress((INTERCONNECT / "capacitance.spice.gz").read_bytes()).decode().splitlines()
        reverted = gzip.decompress((ATTRIBUTION / "reverted.capacitance.spice.gz").read_bytes()).decode().splitlines()
        self.assertEqual(len([line for line in landed if self.is_unit(line)]), 8)
        self.assertEqual(len(landed) - len(reverted), 7)
        self.assertEqual([line for line in reverted if line.startswith("XC900 ")], [self.probe.UNIT])
        self.assertEqual(sorted(line for line in landed if not self.is_unit(line)),
                         sorted(line for line in reverted if line != self.probe.UNIT))

    def test_the_archived_log_replays_and_places_the_drop_with_the_routing(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.probe.check()
        routed = json.loads((ROUTED / "results/measurements.json").read_text())
        landed = routed["results"]["load-low_line"]["measurements"]["hold_min"]
        earlier = json.loads((BYPASS / "as-routed/measurements.json").read_text())["results"]["load-low_line"]["measurements"]["hold_min"]
        reverted = self.record["measurements"]["hold_min"]
        self.assertEqual((round(earlier - landed, 4), round(earlier - reverted, 4), round(reverted - landed, 4)),
                         (0.0306, 0.0306, 0.0))
        self.assertEqual((self.record["forward_exceedances"], self.record["reverse_exceedances"]), (104, 0))
        self.assertEqual(self.record["pdk_model_hashes_on_submit_host"], routed["pdk_model_hashes_on_submit_host"])
        self.assertIn(f"{reverted:.5f} V without the bypass, {landed:.5f} V with it.", out.getvalue())


if __name__ == "__main__":
    unittest.main()
