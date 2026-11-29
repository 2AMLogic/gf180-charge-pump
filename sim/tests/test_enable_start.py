"""Check that the published EN-to-output measurements cite the simulated circuit."""
from hashlib import sha256
import json
from pathlib import Path
import unittest


class EnableStartTests(unittest.TestCase):
    def test_discharged_and_free_sentinels_share_each_declared_corner(self):
        root = Path(__file__).resolve().parents[1]
        active = root / "active-regulation"
        report = json.loads((active / "records/cold-start.json").read_text())
        self.assertEqual(report["ngspice"], 46)
        self.assertFalse(report["pgood_implemented"])
        self.assertEqual(report["core_sha256"], sha256((root / "clock-cap-screen/candidate.spice").read_bytes()).hexdigest())
        self.assertEqual(report["regulator_sha256"], sha256((active / "regulators.spice").read_bytes()).hexdigest())
        parent = json.loads((active / "records/pvt.json").read_text())
        self.assertEqual(report["model_sha256"], parent["model_sha256"])
        points = {"typical/typical/typical/typical/25C/3.3V", "ss/ff/ss/ss/125C/2.97V", "ss/ss/ss/ss/25C/2.97V"}
        rows = report["records"]
        self.assertEqual(len(rows), 6)
        self.assertEqual({(r["point"], r["discharge_fixture"]) for r in rows},
                         {(p, f) for p in points for f in (True, False)})
        for row in rows:
            self.assertAlmostEqual(row["en_half_s"], 1.001e-6, places=13)
            self.assertLessEqual(row["max_recorded_step_ns"], 0.201)
            self.assertGreater(row["zero_load_hold_us"], 10)
            self.assertGreater(row["last_band_entry_us"], max(row["first_clk_transition_us"], row["first_clkb_transition_us"]))
            self.assertAlmostEqual(row["last_band_entry_us"] + row["zero_load_hold_us"], 20.999, places=6)
            self.assertEqual(row["preedge_clamp_a"] is None, not row["discharge_fixture"])
