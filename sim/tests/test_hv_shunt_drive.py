"""Added clock drive as the stage-1 shunt repair (issue #271): the record replays and carries its figures."""

import contextlib
import io
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
DRIVE = ROOT / "layout/hv/probes/shunt-drive"
sys.path.insert(0, str(ROOT))
from sim.tests.support import load

PLATE_CLASS_V = 6.0
HV2_FLOOR_V = 8.0


def bench():
    """The bench with the benches it imports, apart from other screens' cached modules."""
    with patch.dict(sys.modules), patch.object(sys, "path", list(sys.path)):
        for stem in ("compare", "routed_corners_bench", "reference_bypass_bench", "bench", "screen_corners_bench",
                     "shunt_knee", "shunt_drive"):
            sys.modules.pop(stem, None)
        return load("shunt_drive", DRIVE / "bench.py")


def figures(uid):
    """One probe's figures from the record."""
    row = next(r for r in json.loads((DRIVE / "probes/measurements.json").read_text())["probes"] if r["id"] == uid)
    return row["measurements"]


class ShuntDrive(unittest.TestCase):
    def test_record_replays(self):
        module = bench()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            module.check()
        self.assertRegex(out.getvalue(), r"Verified \d+ local probes")

    def test_diode_crosses_the_class_at_cold_start_up(self):
        m = figures("diode-fs_m40c-start")
        self.assertGreater(m["stage1_plate_peak_v"], PLATE_CLASS_V)

    def test_drive_clears_fast_hot_and_landed_does_not(self):
        module = bench()
        self.assertLess(figures("landed-ff_125c")["hold_min"], HV2_FLOOR_V)
        self.assertGreater(figures("drive-ff_125c")["hold_min"], HV2_FLOOR_V)
        self.assertLess(figures("drive-high_cold")["hold_min"], HV2_FLOOR_V)

    def test_drive_keeps_the_plates_under_the_class(self):
        module = bench()
        for uid in ("drive-ff_125c", "drive-high_hot", "drive-fs_m40c-start", "drive-sf_m40c"):
            self.assertLess(figures(uid)["stage1_plate_peak_v"], PLATE_CLASS_V, uid)

    def test_a_tampered_log_is_refused(self):
        module = bench()
        archived = module.archived

        def tampered(directory, uid):
            text, circuit, raw = archived(directory, uid)
            return text, circuit, raw + b"\n" if uid == "drive-ff_125c" else (text, circuit, raw)

        with patch.object(module, "archived", tampered), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(ValueError, "archived deck, circuit or log differs"):
                module.check()


if __name__ == "__main__":
    unittest.main()
