"""Check the specification's published device stresses and physical area against the retained records."""

import hashlib
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "sim/active-regulation/records"


def rows(name):
    return json.loads((ART / (name + ".json")).read_bytes())["records"]


class CandidateSpecTest(unittest.TestCase):
    def test_stress_table_and_outlying_controls(self):
        spec = (ROOT / "spec/0001-target-spec.md").read_text()
        pvt = rows("pvt")
        mim = rows("mim-cross")
        self.assertEqual(len({r["point"] for r in pvt}), 65)
        self.assertEqual(len({r["point"] for r in mim}), 70)
        grid = pvt + mim
        self.assertEqual(len({r["point"] for r in grid}), 135)
        for key, label in (("03v3", "3.3 V"), ("06v0", "6 V")):
            fields = ("gs", "gd", "gb", "ds", "db", "sb", "db_forward", "sb_forward")
            numbers = [max(r["mos_v"][key][field][0] for r in grid) for field in fields]
            self.assertIn(
                "| " + " | ".join([label, *(f"{v:.5f}" for v in numbers)]) + " |", spec
            )
        lo_load = min(r["measurements"]["load_out_min"] for r in grid)
        hi_load = max(r["measurements"]["load_out_max"] for r in grid)
        self.assertIn(f"{lo_load:.5f}–{hi_load:.5f} V", spec)
        ripple_mv = max(
            (r["measurements"]["load_out_max"] - r["measurements"]["load_out_min"]) * 1e3
            for r in grid
        )
        self.assertIn(f"{ripple_mv:.2f} mV", spec)
        intact = (
            grid
            + rows("controls")
            + [r for r in rows("isolation") if r["variant"] == "one_ns_load"]
        )
        self.assertEqual(len(intact), 142)
        self.assertIn(
            f"{min(r['measurements']['load_out_min'] for r in intact):.5f} V", spec
        )
        self.assertIn(f"{max(r['max_pnp_eb_v'][0] for r in intact):.5f} V", spec)
        (open_shunt,) = [r for r in rows("isolation") if r["variant"] == "open_shunt"]
        for value in [open_shunt["max_mim_v"][0], open_shunt["mos_v"]["06v0"]["gb"][0]]:
            self.assertIn(f"{value:.5f} V", spec)
        thin_above = sum(
            any(v[0] > 3.3 for v in r["mos_v"]["03v3"].values()) for r in grid
        )
        self.assertEqual(thin_above, 90)
        limit = 3.63
        def exceeding(field):
            return {r["point"] for r in grid if r["mos_v"]["03v3"][field][0] > limit}
        self.assertEqual(exceeding("ds"), exceeding("db"))
        self.assertEqual(len(exceeding("ds")), 45)
        self.assertTrue(all(not exceeding(field) for field in ("gs", "gd", "gb", "sb")))
        self.assertTrue(
            all(
                max(r["mos_v"]["03v3"]["db_forward"][0], r["mos_v"]["03v3"]["sb_forward"][0])
                <= 0.30
                for r in grid
            )
        )
        self.assertIn(f"in **{len(exceeding('ds'))} of {len(grid)}** baseline cases", spec)
        thick_fwd = [r["mos_v"]["06v0"]["db_forward"][0] for r in grid]
        self.assertTrue(all(v > 0.30 for v in thick_fwd))
        self.assertIn(f"{min(thick_fwd):.5f}–{max(thick_fwd):.5f} V", spec)
        self.assertIn("in **135 of 135** baseline cases", spec)

    def test_cold_start_s8_release_and_reported_power_rows(self):
        spec = (ROOT / "spec/0001-target-spec.md").read_text()
        cold = rows("cold-start")
        discharged = [r for r in cold if r["discharge_fixture"]]
        unforced = [r for r in cold if not r["discharge_fixture"]]
        self.assertIn(
            f"{min(r['last_band_entry_us'] for r in discharged):.5f}–"
            f"{max(r['last_band_entry_us'] for r in discharged):.5f} µs",
            spec,
        )
        peak_dis = max(r["release_peak_v"] for r in discharged)
        peak_unf = max(r["release_peak_v"] for r in unforced)
        self.assertGreater(peak_dis, 5.5)
        self.assertGreater(peak_unf, 5.5)
        self.assertIn(f"{peak_dis:.5f} V", spec)
        self.assertIn(f"{peak_unf:.5f} V", spec)
        grid = rows("pvt") + rows("mim-cross")
        idle_ma = [r["measurements"]["unloaded_input_a"] * 1e3 for r in grid]
        self.assertIn(f"{min(idle_ma):.3f}–{max(idle_ma):.3f} mA", spec)

    def test_capacitor_area_measured_on_the_delivered_coupon(self):
        spec = (ROOT / "spec/0001-target-spec.md").read_text()
        coupon = ART / "capacitors.gds"
        report = json.loads((ART / "coupon-economy.json").read_bytes())
        self.assertEqual(
            report["provenance"]["input"]["content_hash"],
            "sha256:" + hashlib.sha256(coupon.read_bytes()).hexdigest(),
        )
        area_mm2 = report["bbox_area_um2"] / 1e6
        self.assertAlmostEqual(area_mm2, 0.442420, places=6)
        self.assertIn(f"{area_mm2:.6f} mm²", spec)
        self.assertIn(f"{0.50 - area_mm2:.6f} mm²", spec)
