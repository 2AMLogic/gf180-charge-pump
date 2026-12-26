"""The sequencing-core bench is the option's own cut at one corner and reports the start-up timeline (#152)."""

import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ACTIVE = Path(__file__).resolve().parents[1] / "active-regulation"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "sim"))
sys.path.insert(0, str(ROOT / "design"))
sys.path.insert(0, str(ACTIVE))
import generate_netlist_en_low_cut as option  # noqa: E402
import sequencing_core as bench  # noqa: E402
from harness.ngspice_screen import SENTINEL_POINTS  # noqa: E402
from harness.simgate import requires_sim  # noqa: E402

MODELS = "$PDK_ROOT/gf180mcuD/libs.tech/ngspice"


class Core(unittest.TestCase):
    def test_the_core_is_the_option_s_own_devices_with_the_rc_as_the_only_parameter(self):
        point = SENTINEL_POINTS["nominal"]
        generated, pairs, required, _ = bench.deck(point, MODELS, 470)
        for prefix in bench.DEVICES:
            line = next(l for l in option.netlist().splitlines() if l.startswith(prefix + " "))
            if prefix == "xrn":
                continue
            self.assertIn(line.replace(" vss", " 0") + "\n", generated, line)
        self.assertIn("xrn en_n0 en_n 0 poly units=470\n", generated)
        self.assertIn("xref vdd vbg ref 0 bandgap\n", generated)
        # Only the core's own instances are at the top level, and their ground pin is node 0.
        top = generated.rsplit(".ends", 1)[1].split("vinput")[0]
        self.assertEqual(len(top.strip().splitlines()), len(bench.DEVICES) + 1)
        self.assertNotIn(" vss", top)
        thin, *_ = bench.deck(point, MODELS, 47)
        self.assertEqual(thin.replace("units=47\n", "units=470\n"), generated)
        for name in bench.BLOCKS:
            self.assertIn(bench.blocks(option.netlist())[name], generated)
        # The cut's bandgap (its OTA and current sources on the gated rail), not the committed one.
        self.assertIn("xctl small ptat err vin vbg vss ota tail=10\n", generated)
        self.assertIn("xp1 small gate vbg vin mp3 width=8u len=2u\n", generated)
        self.assertIn("xtail vbg s vss poly units={tail}\n", generated)
        load = float(re.search(r"(?m)^rl vbg 0 (\S+)$", generated)[1])
        self.assertAlmostEqual(3.3 / load, 182e-6, delta=1e-9)  # spec 0002 §2, driver amplifier alone
        self.assertIn(f"ven en 0 pwl(0 0 {bench.ENABLE_US:g}u 0 {bench.ENABLE_US + 0.002:g}u 3.3)\n", generated)
        self.assertEqual(len(re.findall(r"(?m)^meas tran ", generated)), len(bench.RISES) + len(bench.WINDOWS))
        self.assertIn("meas tran ref_end AVG v(ref) from=11.5u to=12u\n", generated)
        self.assertIn("meas tran vbg_end AVG v(vbg) from=11.5u to=12u\n", generated)
        saved = next(line.split()[1:] for line in generated.splitlines() if line.startswith("save "))
        self.assertEqual(set(saved), {f"v({node})" for node in (*bench.NODES, *pairs.nodes)})
        printed = set(re.findall(r"(?m)^print (pair\d+_(?:min|max))$", generated))
        self.assertEqual(printed, pairs.keys)
        self.assertTrue(printed <= required)

    def test_a_mutated_rc_is_refused(self):
        for units in ("100", "4700"):
            netlist = option.netlist().replace("units=470", f"units={units}")
            with self.subTest(units=units), self.assertRaisesRegex(ValueError, "generated 470 squares"):
                bench.core(netlist, 47)
        with self.assertRaises(ValueError):
            bench.core(option.netlist().replace("xhdr ", "xhdr2 "), 47)

    def test_the_timeline_is_read_after_the_en_edge(self):
        result = {f"t_{key}": None for key, _, _ in bench.RISES}
        result.update(end_time=12e-6, t_en_d=1.5e-6, vbg_min=-0.067, ref_max=2.4, ref_end=1.2082, vbg_end=3.296)
        out = bench.timeline(result)
        self.assertAlmostEqual(out["after_en_us"]["en_d"], 0.5)
        self.assertIsNone(out["after_en_us"]["vbg_0v5"])
        self.assertEqual((out["vbg_min_v"], out["ref_settled_v"], out["vbg_settled_v"]), (-0.067, 1.2082, 3.296))
        self.assertEqual(list(out["after_en_us"]), [key for key, _, _ in bench.RISES])

    def test_a_partial_final_window_is_refused_even_with_averages(self):
        result = {f"t_{key}": None for key, _, _ in bench.RISES}
        result.update(end_time=11.9e-6, vbg_min=-0.067, ref_max=2.4, ref_end=1.2082, vbg_end=3.296)
        with self.assertRaisesRegex(ValueError, "incomplete transient"):
            bench.timeline(result)

    @requires_sim()
    def test_the_ring_follows_the_first_reference_crossing_and_a_fast_edge_deepens_the_undershoot(self):
        with tempfile.TemporaryDirectory() as folder:
            slow, kept = bench.probe(470, keep=Path(folder) / "slow")
            self.assertIn("ref_max", (kept / "ngspice.log").read_text())
            fast, _ = bench.probe(0.01, keep=Path(folder) / "fast")
        self.assertAlmostEqual(slow["ref_settled_v"], 1.2082, delta=0.002)
        self.assertGreater(slow["ref_max_v"], 2.3)
        self.assertAlmostEqual(fast["ref_settled_v"], slow["ref_settled_v"], delta=0.0001)
        a = slow["after_en_us"]
        self.assertLess(a["vbg_0v5"], 1.0)
        self.assertLess(a["ref_1v15"], 1.2)
        self.assertAlmostEqual(a["en_d"], 3.07, delta=0.15)
        self.assertLess(a["ref_1v15"], a["en_d"])
        b = fast["after_en_us"]
        self.assertLess(b["en_d"], 0.05)
        self.assertLess(b["ref_1v15"], 0.1)
        self.assertLess(fast["vbg_min_v"], slow["vbg_min_v"])
        self.assertLess(slow["vbg_min_v"], 0.0)
        self.assertGreater(fast["vbg_min_v"], -0.2)

    @requires_sim()
    def test_the_cold_corner_reports_header_drain_source_overstress_at_both_resistor_values(self):
        with tempfile.TemporaryDirectory() as folder:
            for rc, peak in ((470, 3.63267), (47, 3.65683)):
                with self.subTest(rc=rc):
                    result, _ = bench.probe(rc, vin=3.63, mos="ff", mim="ff", temp=-40,
                                            keep=Path(folder) / str(rc))
                    header = [entry for entry in result["exceedances"]
                              if entry["instance"] == "xhdr.xt" and entry["metric"] == "ds"]
                    self.assertEqual(len(header), 1)
                    self.assertEqual(header[0]["model"], "pfet_03v3")
                    self.assertEqual(header[0]["bound_v"], 3.63)
                    self.assertGreater(header[0]["value_v"], header[0]["bound_v"])
                    self.assertAlmostEqual(header[0]["value_v"], peak, delta=0.005)


if __name__ == "__main__":
    unittest.main()
