"""Added clock drive as the stage-1 shunt repair (issue #271): the record replays and carries its figures."""

from collections import Counter
import contextlib
import io
import json
import re
import sys
import tempfile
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
                     "shunt_knee", "shunt_drive", "shunt_probe"):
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
        rows = json.loads((module.RESULTS / "measurements.json").read_text())["probes"]
        self.assertIn(f"Verified {len(rows)} local probes", out.getvalue())
        for row in rows:
            m = row["measurements"]
            self.assertAlmostEqual(m["stage1_plate_peak_v"], max(m["c1max_all"], m["c1bmax_all"]),
                                   delta=1e-5, msg=row["id"])
            self.assertAlmostEqual(m["tap_peak_v"], m["v1max_all"], delta=1e-5, msg=row["id"])

    def test_diode_crosses_the_class_at_cold_start_up(self):
        m = figures("diode-fs_m40c-start")
        self.assertGreater(m["stage1_plate_peak_v"], PLATE_CLASS_V)

    def test_sixteen_copies_clear_low_line_and_still_miss_fast_hot(self):
        landed = figures("landed-ff_125c")["hold_min"]
        driven = figures("drive-ff_125c")["hold_min"]
        self.assertLess(landed, driven)
        self.assertLess(driven, HV2_FLOOR_V)
        self.assertLess(figures("landed-low_line")["hold_min"], HV2_FLOOR_V)
        self.assertGreater(figures("drive-low_line")["hold_min"], HV2_FLOOR_V)

    def test_diode_with_sixteen_copies_exceeds_the_cold_start_limit(self):
        self.assertLess(figures("diode_drive-ff_125c-start")["stage1_plate_peak_v"], PLATE_CLASS_V)
        self.assertGreater(figures("diode_drive-fs_m40c-start")["stage1_plate_peak_v"], PLATE_CLASS_V)

    def test_drive_keeps_the_plates_under_the_class(self):
        rows = json.loads((DRIVE / "probes/measurements.json").read_text())["probes"]
        for row in rows:
            if row["circuit"] == "drive":
                self.assertLess(row["measurements"]["stage1_plate_peak_v"], PLATE_CLASS_V, row["id"])

    def test_copies_per_polarity_and_clock(self):
        module = bench()
        for circuit, copies in (("landed", 12), ("diode", 12), ("drive", 16), ("diode_drive", 16)):
            devices = module.deck("ff_125c", circuit)[1].devices.values()
            actual = Counter((model, *pins) for model, pins in devices if pins[2] in ("xdut.clka", "xdut.clkb")
                             and pins[1] in ("xdut.xosc_a1", "xdut.xosc_b1"))
            expected = {(model, supply, f"xdut.xosc_{phase}1", f"xdut.clk{phase}", supply): copies
                        for phase in "ab" for model, supply in (("pfet_03v3", "xdut.vr"), ("nfet_03v3", "0"))}
            self.assertEqual(actual, expected, circuit)

    def test_startup_saves_stress_nodes_and_only_measures_its_interval(self):
        module = bench()
        deck, pairs = module.deck("fs_m40c", "diode_drive", "start")
        saved = next(line.split() for line in deck.splitlines() if line.startswith("save "))
        self.assertTrue({f"v({n})" for n in pairs.nodes}.issubset(saved))
        self.assertIn("iload out 0 0", deck.splitlines())
        self.assertNotIn("meas tran hold", deck)
        self.assertNotIn("_late ", deck)
        for start, stop in re.findall(r" from=(\S+) to=(\S+)", deck):
            self.assertEqual(float(start), 0)
            self.assertEqual(float(stop), module.TIMELINES["start"][0])

    def test_swapped_circuit_and_timeline_logs_are_refused(self):
        module = bench()
        text, circuit, _ = module.archived(module.RESULTS, "drive-ff_125c")
        for uid in ("landed-ff_125c", "drive-ff_125c-start"):
            raw = module.archived(module.RESULTS, uid)[2]
            with self.subTest(uid=uid), self.assertRaisesRegex(ValueError, "log does not name the deck"):
                module.verified("ff_125c", "drive", "load", circuit, text, raw)

    def test_failed_evaluations_missing_extrema_and_short_transients_are_refused(self):
        module = bench()
        text, circuit, raw = module.archived(module.RESULTS, "drive-ff_125c")
        for bad, reason in (
                (raw + b'\nError: RHS "0 - v(xdut.clkb)" invalid\n', "failed evaluation"),
                (re.sub(rb"^pair2_min = .*", b"", raw, flags=re.M), "Missing or non-finite"),
                (re.sub(rb"^hold_min[^\n]*", b"", raw, flags=re.M), "Missing or non-finite"),
                (re.sub(rb"^end_time = .*", b"end_time = 7e-07", raw, flags=re.M), "incomplete transient")):
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                module.verified("ff_125c", "drive", "load", circuit, text, bad)

    def test_landed_input_hashes_are_verified(self):
        module = bench()
        for field in ("landed_gds_sha256", "landed_device_and_capacitance_netlist_sha256"):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as temp:
                record = json.loads((module.RESULTS / "measurements.json").read_text())
                record[field] = "0" * 64
                (Path(temp) / "measurements.json").write_text(json.dumps(record))
                with self.assertRaisesRegex(ValueError, "recorded inputs differ"):
                    module.check(temp)

    def test_readme_table_uses_both_plates_and_the_measured_hold(self):
        module = bench()
        readme = (DRIVE / "README.md").read_text().replace("**", "")
        for corner in module.screen.SCREENED:
            landed = figures(f"landed-{corner}")
            drive = figures(f"drive-{corner}")
            holds = [f"{m['hold_min']:.5f}–{m['hold_max']:.5f}" for m in (landed, drive)]
            peaks = [f"{m['stage1_plate_peak_v']:.5f}" for m in (landed, drive)]
            label = f"`{corner}`"
            if corner in module.screen.CORNERS:
                pt = module.point(corner)
                label = f"`{pt.mos}`, {pt.temp:g} °C".replace("-", "−")
            self.assertIn(" | ".join([label, *holds, *peaks]) + " |", readme, corner)

    def test_a_tampered_log_is_refused(self):
        module = bench()
        archived = module.archived

        def tampered(directory, uid):
            text, circuit, raw = archived(directory, uid)
            if uid == "drive-ff_125c":
                raw += b"\n"
            return text, circuit, raw

        with patch.object(module, "archived", tampered), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(ValueError, "archived deck, circuit or log differs"):
                module.check()


if __name__ == "__main__":
    unittest.main()
