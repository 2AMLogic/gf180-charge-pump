"""Unit-test the shared terminal-stress inventory and prove every screen binds it instead of a copy."""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
SIM = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(SIM))
from harness import terminal_stress  # noqa: E402
from sim.tests.test_ngspice_screen import load_script  # noqa: E402

ACTIVE = SIM / "active-regulation"
TOPOLOGY = SIM / "topology-compare"
CLOCK = SIM / "clock-cap-screen"
HV = SIM / "hv-variant"
SCREENS = ((ACTIVE, "screen.py"), (TOPOLOGY, "compare.py"), (HV, "compare.py"))
RUNNERS = ((ACTIVE, "host_pulses.py"), (ACTIVE, "cold_start.py"))
PRODUCERS = ((CLOCK, "terminal_stress.py"),)
COPIES = (r"(?m)^(def (inventory|voltage|extrema_pairs|score_stress|_?max_metric)\(|class TerminalPairs\b"
          r"|TERMINALS = |MOS_MODELS = |S6 = |FORWARD_METRICS = )")
BODY = ".subckt n6 d g s b\nxm d g s b nfet_06v0\n.ends\n"
DECK = """* one hierarchy level and every classified device family
.subckt n6 d g s b params: w=1u l=0.6u
xm d g s b nfet_06v0 w={w} l={l} m=1
.ends
.subckt p3 d g s b
xm d g s b pfet_03v3
.ends
.subckt switch out en vss
xsw out en vss vss n6 w=2u
.ends
xtop a en 0 switch
xc a 0 cap_mim_2f0_m4m5_noshield c_length=1u
xq 0 0 a pnp_05p00x05p00 m=1
xq2 0 b b pnp_05p00x05p00
xr a 0 ppolyf_u rs=l=1u
* xghost a b c d n6
"""


class Inventory(unittest.TestCase):
    def test_resolves_nested_terminals_and_classifies_every_device_family(self):
        mos, caps, bipolar = terminal_stress.inventory(DECK.upper())
        self.assertEqual(mos, {"xtop.xsw.xm": ("nfet_06v0", ["a", "en", "0", "0"])})
        self.assertEqual(caps, {"xc": ["a", "0"]})
        self.assertEqual(bipolar, {"xq": ["0", "0", "a"], "xq2": ["0", "b", "b"]})

    def test_reads_fragments_in_order_and_stops_at_each_control_block(self):
        tail = ".control\nxghost a b c d n6\nlet x = 1\n"
        mos, _, _ = terminal_stress.inventory(BODY + "x1 a b c d n6\n" + tail, "x2 e f g h n6\n")
        self.assertEqual(list(mos), ["x1.xm", "x2.xm"])
        self.assertEqual(mos["x2.xm"], ("nfet_06v0", ["e", "f", "g", "h"]))

    def test_refuses_a_subcircuit_defined_twice(self):
        with self.assertRaises(ValueError) as failure:
            terminal_stress.inventory(BODY, BODY)
        self.assertEqual(str(failure.exception), "Duplicate subcircuit n6")

    def test_refuses_a_call_with_the_wrong_port_count(self):
        two = ".subckt two a b\n.ends\n"
        terminal_stress.inventory(two, "x1 p q two\n")
        with self.assertRaisesRegex(ValueError, "Port-count mismatch on x1"):
            terminal_stress.inventory(two, "x1 p q r two\n")

    def test_refuses_an_unclassified_device(self):
        with self.assertRaisesRegex(ValueError, "Unclassified device res_high on x1"):
            terminal_stress.inventory("x1 a 0 res_high")


class ExtremaPairs(unittest.TestCase):
    def test_reverse_pnp_is_a_required_choice(self):
        devices = {"m": ("nfet_06v0", ["d", "g", "s", "0"])}
        with self.assertRaises(TypeError):
            terminal_stress.extrema_pairs(devices, {}, {})
        with self.assertRaises(TypeError):
            terminal_stress.TerminalPairs.of(DECK)

    def test_reverse_pnp_adds_exactly_the_base_emitter_pairs(self):
        devices = {"m": ("nfet_06v0", ["d", "g", "s", "0"])}
        caps = {"c": ["d", "s"]}
        bipolar = {"q": ["0", "b", "e"], "tie": ["0", "b", "b"]}
        forward = terminal_stress.extrema_pairs(devices, caps, bipolar, reverse_pnp=False)
        both = terminal_stress.extrema_pairs(devices, caps, bipolar, reverse_pnp=True)
        self.assertEqual(forward, (("d", "0"), ("d", "s"), ("e", "b"), ("g", "0"), ("g", "d"), ("g", "s"), ("s", "0")))
        self.assertEqual(both, (("b", "e"), *forward))
        self.assertEqual(set(both) - set(forward), {("b", "e")})

    def test_committed_netlists_differ_only_in_the_reverse_pnp_pairs(self):
        regulators = (ACTIVE / "regulators.spice").read_text()
        integrated = load_script(ACTIVE / "screen.py")["integrated"]()
        forward = terminal_stress.TerminalPairs.of(regulators, integrated, reverse_pnp=False)
        both = terminal_stress.TerminalPairs.of(regulators, integrated, reverse_pnp=True)
        self.assertEqual((both.devices, both.caps, both.bipolar), (forward.devices, forward.caps, forward.bipolar))
        reverse = {(nets[1], nets[2]) for nets in forward.bipolar.values()} - set(forward.pairs)
        self.assertGreater(len(reverse), 0)
        self.assertEqual(set(both.pairs) - set(forward.pairs), reverse)
        design = (SIM.parent / "design" / "charge_pump.spice").read_text()
        screened = terminal_stress.TerminalPairs.of(
            design, "xdut vdd 0 en out pgood charge_pump", reverse_pnp=True
        )
        for emitter, base in ((2, 1), (1, 2)):
            pairs = {(nets[emitter], nets[base]) for nets in screened.bipolar.values()}
            self.assertLessEqual({pair for pair in pairs if pair[0] != pair[1]}, set(screened.pairs))


class TerminalPairs(unittest.TestCase):
    def test_keys_nodes_and_control_lines_follow_the_sorted_pairs(self):
        pairs = terminal_stress.TerminalPairs.of(DECK, reverse_pnp=False)
        self.assertEqual(pairs.pairs, (("a", "0"), ("en", "0"), ("en", "a")))
        self.assertEqual(pairs.keys, {f"pair{i}_{op}" for i in range(3) for op in ("min", "max")})
        self.assertEqual(pairs.nodes, ["a", "en"])
        self.assertEqual(pairs.lines, [
            "let delta_v = v(a) - 0", "let pair0_min = vecmin(delta_v)", "print pair0_min",
            "let pair0_max = vecmax(delta_v)", "print pair0_max",
            "let delta_v = v(en) - 0", "let pair1_min = vecmin(delta_v)", "print pair1_min",
            "let pair1_max = vecmax(delta_v)", "print pair1_max",
            "let delta_v = v(en) - v(a)", "let pair2_min = vecmin(delta_v)", "print pair2_min",
            "let pair2_max = vecmax(delta_v)", "print pair2_max",
        ])
        self.assertEqual(terminal_stress.TerminalPairs.of(DECK, reverse_pnp=True).pairs,
                         (("0", "a"), ("a", "0"), ("en", "0"), ("en", "a")))

    def test_extrema_removes_the_pair_keys_and_leaves_the_other_measurements(self):
        pairs = terminal_stress.TerminalPairs.of(DECK, reverse_pnp=False)
        result = {"end_time": 24e-6, "pair0_min": -1.0, "pair0_max": 2.0, "pair1_min": -3.0,
                  "pair1_max": 3.3, "before_out_min": 4.9, "pair2_min": 0.5, "pair2_max": 5.5}
        self.assertEqual(pairs.extrema(result),
                         {("a", "0"): (-1.0, 2.0), ("en", "0"): (-3.0, 3.3), ("en", "a"): (0.5, 5.5)})
        self.assertEqual(list(result), ["end_time", "before_out_min"])


SCORE_DECK = """xa o1 g 0 0 nfet_03v3
xb o2 g 0 0 nfet_06v0
xc o1 0 cap_mim_2f0_m4m5_noshield c_length=1u
xq 0 b o1 pnp_05p00x05p00
"""
#: Two MOSFETs of different families, each with its own raised body, beside a MIM and a PNP.
WELL_DECK = """xn d g 0 b nfet_06v0
xp e g s w pfet_10v0_asym
xc c 0 cap_mim_2f0_m4m5_noshield
xq 0 0 q pnp_05p00x05p00
"""


class ScoreStress(unittest.TestCase):
    def pairs(self):
        return terminal_stress.TerminalPairs.of(SCORE_DECK, reverse_pnp=True)

    def result(self, pairs, lo, hi):
        out = {}
        for i in range(len(pairs.pairs)):
            out[f"pair{i}_min"], out[f"pair{i}_max"] = lo, hi
        return out

    def test_extrema_are_consumed_once_and_maxima_are_tuples(self):
        pairs = self.pairs()
        result = {"end_time": 1.0, **self.result(pairs, -0.1, 0.2)}
        scored = terminal_stress.score_stress(pairs, result, {})
        self.assertEqual(list(result), ["end_time"])
        for key in ("max_mim_v", "max_pnp_eb_v", "max_pnp_be_v"):
            self.assertIsInstance(scored[key], tuple)
        self.assertEqual(scored["exceedances"], [])

    def test_families_prepopulate_and_only_present_families_otherwise(self):
        pairs = terminal_stress.TerminalPairs.of("xa o1 g 0 0 nfet_03v3\nxc o1 0 cap_mim_2f0_m4m5_noshield\n"
                                                 "xq 0 b o1 pnp_05p00x05p00\n", reverse_pnp=True)
        bare = terminal_stress.score_stress(pairs, self.result(pairs, 0.0, 0.0), {})
        self.assertEqual(list(bare["mos_v"]), ["03v3"])
        full = terminal_stress.score_stress(pairs, self.result(pairs, 0.0, 0.0), {}, families=("03v3", "06v0"))
        self.assertEqual(full["mos_v"]["06v0"], {})

    def test_reverse_only_bounds_score_only_the_pnp_junction(self):
        pairs = self.pairs()
        only = terminal_stress.score_stress(pairs, self.result(pairs, -9.0, 9.0), {"pnp_reverse": 3.63})
        self.assertEqual([e["metric"] for e in only["exceedances"]], ["eb_reverse"])
        full = terminal_stress.score_stress(pairs, self.result(pairs, -9.0, 9.0), terminal_stress.S6)
        metrics = {e["metric"] for e in full["exceedances"]}
        self.assertLessEqual({"eb_reverse", "plate", "gs", "db_forward"}, metrics)

    def test_sort_devices_picks_the_tie_break_winner(self):
        deck = "xz o1 g 0 0 nfet_03v3\nxa o1 g 0 0 nfet_03v3\nxc o1 0 cap_mim_2f0_m4m5_noshield\nxq 0 b o1 pnp_05p00x05p00\n"
        pairs = terminal_stress.TerminalPairs.of(deck, reverse_pnp=True)
        unsorted = terminal_stress.score_stress(pairs, self.result(pairs, 0.0, 1.0), {}, sort_devices=False)
        ordered = terminal_stress.score_stress(pairs, self.result(pairs, 0.0, 1.0), {}, sort_devices=True)
        self.assertEqual(unsorted["mos_v"]["03v3"]["gs"][1], "xz")
        self.assertEqual(ordered["mos_v"]["03v3"]["gs"][1], "xa")

    def test_label_bounds_rate_one_family_per_terminal(self):
        pairs = terminal_stress.TerminalPairs.of(WELL_DECK, reverse_pnp=True)
        bounds = {"10v0_asym": 6.0}
        family_only = terminal_stress.score_stress(pairs, self.result(pairs, 0.0, 9.0), bounds)
        per_label = terminal_stress.score_stress(pairs, self.result(pairs, 0.0, 9.0), bounds,
                                                 label_bounds={"10v0_asym": {"ds": 10.0, "db": 10.0}})
        self.assertEqual([e["metric"] for e in family_only["exceedances"]], ["gs", "gd", "gb", "ds", "db", "sb"])
        self.assertEqual([(e["metric"], e["bound_v"]) for e in per_label["exceedances"]],
                         [("gs", 6.0), ("gd", 6.0), ("gb", 6.0), ("sb", 6.0)])
        self.assertEqual(per_label["mos_v"], family_only["mos_v"])
        self.assertEqual(per_label["mos_v"]["10v0_asym"]["ds"], [9.0, "xp"])

    def well_pairs(self, deck=WELL_DECK):
        """``deck``'s screen with every raised body paired to ground, as the HV variant screens its wells."""
        pairs = terminal_stress.TerminalPairs.of(deck, reverse_pnp=True)
        bodies = {(nets[3], "0") for _, (_, nets) in pairs.devices.items() if nets[3] != "0"}
        return terminal_stress.TerminalPairs(pairs.devices, pairs.caps, pairs.bipolar,
                                             tuple(sorted(set(pairs.pairs) | bodies)))

    def test_well_bounds_add_a_well_pass_between_the_terminal_pairs_and_the_plates(self):
        pairs = self.well_pairs()
        bounds = {"06v0": 6.0, "10v0_asym": 6.0, "mim": 6.0, "pnp_reverse": 3.63}
        spans = {pair: (0.0, 0.0) for pair in pairs.pairs}
        for pair, span in {("g", "0"): (0.0, 7.0), ("g", "s"): (0.0, 7.0), ("g", "w"): (0.0, 7.5),
                           ("b", "0"): (-1.0, 4.0), ("w", "0"): (0.0, 7.5), ("c", "0"): (-0.5, 6.5),
                           ("0", "q"): (0.0, 4.0)}.items():
            spans[pair] = span
        result = {f"pair{i}_{op}": value for i, pair in enumerate(pairs.pairs)
                  for op, value in zip(("min", "max"), spans[pair])}
        plain = terminal_stress.score_stress(pairs, dict(result), bounds)
        wells = terminal_stress.score_stress(pairs, dict(result), bounds,
                                             well_bounds={"06v0": 3.63, "10v0_asym": 10.0})
        self.assertNotIn("well_v", plain)
        self.assertEqual(list(wells), ["mos_v", "well_v", "max_mim_v", "max_pnp_eb_v", "max_pnp_be_v", "exceedances"])
        self.assertEqual(wells["well_v"], {"06v0": [4.0, "xn"], "10v0_asym": [7.5, "xp"]})
        well = wells["exceedances"].pop(3)
        self.assertEqual(well, {"instance": "xn", "model": "06v0", "metric": "well_reverse",
                                "value_v": 4.0, "bound_v": 3.63})
        self.assertEqual([(e["instance"], e["metric"]) for e in wells["exceedances"]],
                         [("xn", "gs"), ("xp", "gs"), ("xp", "gb"), ("xc", "plate"), ("xq", "eb_reverse")])
        for key in ("mos_v", "max_mim_v", "max_pnp_eb_v", "max_pnp_be_v", "exceedances"):
            self.assertEqual(wells[key], plain[key], key)

    def test_per_instance_comparison_keeps_every_well_and_pnp_failure(self):
        deck = ("xa d g 0 b nfet_06v0\nxb d g 0 b nfet_06v0\n"
                "xc d 0 cap_mim_2f0_m4m5_noshield\n"
                "xq1 0 0 q pnp_05p00x05p00\nxq2 0 0 q pnp_05p00x05p00\n")
        pairs = self.well_pairs(deck)
        scored = terminal_stress.score_stress(pairs, self.result(pairs, 0.0, 7.0),
                                              {"pnp_reverse": 3.63}, well_bounds={"06v0": 6.0},
                                              all_instances=True)
        self.assertCountEqual([(e["instance"], e["metric"]) for e in scored["exceedances"]],
                              [("xa", "well_reverse"), ("xb", "well_reverse"),
                               ("xq1", "eb_reverse"), ("xq2", "eb_reverse")])

    def test_the_well_peaks_follow_sort_devices(self):
        deck = "xz d g 0 b nfet_06v0\nxa e g 0 c nfet_06v0\nxc p 0 cap_mim_2f0_m4m5_noshield\nxq 0 0 q pnp_05p00x05p00\n"
        pairs = self.well_pairs(deck)
        ordered = terminal_stress.score_stress(pairs, self.result(pairs, 0.0, 5.0), {}, well_bounds={"06v0": 6.0})
        unsorted = terminal_stress.score_stress(pairs, self.result(pairs, 0.0, 5.0), {}, well_bounds={"06v0": 6.0},
                                                sort_devices=False)
        self.assertEqual(ordered["well_v"]["06v0"], [5.0, "xa"])
        self.assertEqual(unsorted["well_v"]["06v0"], [5.0, "xz"])

    def test_max_metric_takes_the_peak_over_the_records_that_have_the_family_and_metric(self):
        thin = {"mos_v": {"03v3": {"gs": [3.1, "a"], "ds": [2.0, "a"]}, "06v0": {"gs": [5.0, "b"]}}}
        ten_volt = {"mos_v": {"03v3": {"gs": [3.5, "c"]}, "10v0_asym": {"ds": [9.0, "d"], "db": [8.0, "d"]}}}
        metric = terminal_stress.max_metric
        self.assertEqual(metric([thin, ten_volt], "03v3", ["gs", "ds"]), 3.5)
        self.assertEqual(metric([thin, ten_volt], "06v0", ["gs"]), 5.0)
        self.assertEqual(metric([ten_volt], "10v0_asym", ["db", "ds"]), 9.0)
        self.assertIsNone(metric([ten_volt], "06v0", ["gs"]))
        self.assertIsNone(metric([thin], "03v3", ["db_forward"]))
        self.assertIsNone(metric([], "03v3", ["gs"]))


class Binding(unittest.TestCase):
    def test_screens_runners_and_producers_bind_the_shared_module_and_keep_no_copy(self):
        for directory, name in SCREENS:
            with self.subTest(screen=name):
                self.assertNotRegex((directory / name).read_text(), COPIES)
                screen = load_script(directory / name)
                for helper in ("S6", "TerminalPairs", "score_stress"):
                    self.assertIs(screen[helper], getattr(terminal_stress, helper))
        for directory, runner in RUNNERS:
            with self.subTest(runner=runner):
                namespace = load_script(directory / runner)
                for helper in ("TerminalPairs", "voltage"):
                    self.assertIs(namespace[helper], getattr(terminal_stress, helper))
        for directory, producer in PRODUCERS:
            with self.subTest(producer=producer):
                self.assertNotRegex((directory / producer).read_text(), COPIES)
                namespace = load_script(directory / producer)
                for helper in ("TERMINALS", "inventory"):
                    self.assertIs(namespace[helper], getattr(terminal_stress, helper))
        self.assertFalse(hasattr(terminal_stress.TerminalPairs, "stress"))

    def test_both_compare_drivers_bind_max_metric(self):
        for directory in (TOPOLOGY, HV):
            with self.subTest(screen=f"{directory.name}/compare.py"):
                self.assertIs(load_script(directory / "compare.py")["max_metric"], terminal_stress.max_metric)


if __name__ == "__main__":
    unittest.main()
