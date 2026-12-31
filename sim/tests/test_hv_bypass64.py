"""The 64-unit reference bypass (issue #425): the landed design, its nine-corner screen and its schematic matrix."""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "sim"))
from sim.tests.support import load  # noqa: E402

HERE = ROOT / "layout/hv/probes/bypass64"
# The routed bench imports the HV comparison as `compare`, a name other benches also use.
with patch.dict(sys.modules), patch.object(sys, "path", list(sys.path)):
    sys.modules.pop("compare", None)
    bench = load("bypass64_bench", HERE / "bench.py", register=True)


class Bypass64(unittest.TestCase):
    def test_screen_and_matrix_replay_from_their_logs(self):
        bench.check()
        bench.check_schematic()

    def test_every_corner_keeps_the_d2_margin_and_the_output_rows(self):
        results = json.loads((bench.RESULTS / "measurements.json").read_text())["results"]
        self.assertEqual(set(results), bench.CASES)
        for uid, row in results.items():
            with self.subTest(uid):
                m = row["measurements"]
                self.assertGreaterEqual(row["plate_margin_v"], bench.MARGIN_V)
                self.assertGreaterEqual(m["hold_min"], 8.0)
                self.assertLessEqual(m["hold_max"], 9.0)
                self.assertLessEqual(m["all_max"], 9.5)
                self.assertEqual(row["reverse_exceedances"], 0)

    def test_ideal_conductor_evidence_does_not_read_as_a_pass(self):
        self.assertEqual(bench.WIRE["wire_resistance"], "ideal")
        self.assertFalse(json.loads((HERE / "wire-resistance.json").read_text())["usable"])
        spec = (ROOT / "spec/hv-variant.md").read_text()
        (row,) = [line for line in spec.splitlines() if line.startswith("| D2 reference bypass |")]
        self.assertIn("NOT PASS", row)


if __name__ == "__main__":
    unittest.main()
