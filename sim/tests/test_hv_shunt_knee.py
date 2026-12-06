"""The fast-hot hold miss of the landed pump (issue #271): the trace, the two repair circuits and their records."""

import contextlib
import gzip
import io
import json
import re
import sys
import unittest
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
HV = ROOT / "layout/hv"
KNEE = HV / "probes/shunt-knee"
SCREEN = HV / "probes/screen-corners"
SPEC = ROOT / "spec/0004-hv-stress-screen-corners.md"
sys.path.insert(0, str(ROOT))
from sim.tests.support import load

ADDED = ("ff_25c", "ff_125c", "fs_m40c", "sf_m40c")
#: The corner whose hold misses the HV2 floor on the landed macro.
MISSING = "ff_125c"
#: The landed macro's cases at the added corners, with its eight-unit reference bypass.
LANDED_UNITS = 8


def bench():
    """The bench with the benches it imports, apart from other screens' cached modules."""
    with patch.dict(sys.modules), patch.object(sys, "path", list(sys.path)):
        # A cached topology-compare/compare.py would mask the bench's hv-variant/compare.py.
        for stem in ("compare", "routed_corners_bench", "reference_bypass_bench", "bench", "screen_corners_bench",
                     "shunt_knee"):
            sys.modules.pop(stem, None)
        return load("shunt_knee", KNEE / "bench.py")


def label(corner):
    """The name the records give a corner in prose and in their tables: `ff`, 125 °C."""
    mos, temp = corner.split("_")
    return f"`{mos}`, {temp.removesuffix('c').replace('m', '\u2212')} °C"


def landed(corner):
    """The landed macro's measurements at an added corner, from the screen-corner record."""
    record = json.loads((SCREEN / "results/measurements.json").read_text())["results"]
    return record[f"load-{corner}-bypass{LANDED_UNITS}"]["measurements"]


def repaired(name):
    """The repair circuits' fleet record, `{unit id: row}`, or `None` before it is collected."""
    if not (KNEE / "results/measurements.json").exists():
        return None
    return json.loads((KNEE / "results/measurements.json").read_text())["results"]


class Circuits(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bench = bench()
        cls.landed = gzip.decompress(cls.bench.LANDED.read_bytes())

    def test_the_landed_circuit_is_returned_unchanged(self):
        bench = self.bench
        self.assertEqual(bench.circuit_text("landed"), self.landed)
        self.assertEqual(bench.inventory("landed"), (267, 151, 10))

    def test_the_diode_takes_each_clamp_finger_s_own_geometry_and_moves_its_return(self):
        bench = self.bench
        lines = self.landed.decode().splitlines()
        clamps = [line for line in lines if re.match(r"^XM\d+ v1 xsh1_gate vss vss nfet_06v0 ", line)]
        diode = bench.circuit_text("diode").decode().splitlines()
        self.assertEqual(len(clamps), 40)
        self.assertEqual(diode[-1], ".ends charge_pump_hv")
        self.assertEqual([line for line in diode if line.startswith("XD")],
                         [f"XD{index} xsh1_cs xsh1_cs vss vss nfet_06v0 {line.split('nfet_06v0 ')[1]}"
                          for index, line in enumerate(clamps)])
        self.assertEqual([line.replace(" xsh1_cs vss nfet_06v0 ", " vss vss nfet_06v0 ") for line in diode
                          if line.startswith("XM") and " xsh1_cs vss nfet_06v0 " in line], clamps)
        self.assertEqual(sorted(line for line in diode if line in lines), sorted(line for line in lines if line not in clamps))
        self.assertEqual(bench.inventory("diode"), (307, 151, 10))

    def test_the_knee_moves_one_square_of_the_tap_divider_and_nothing_else(self):
        bench = self.bench
        diode = bench.circuit_text("diode").decode().splitlines()
        knee = bench.circuit_text("knee").decode().splitlines()
        old = [line for line in diode if line.startswith("XR") and " v1 xsh1_fb vss " in line]
        new = [line for line in knee if line.startswith("XR") and " v1 xsh1_fb vss " in line]
        self.assertEqual((len(old), len(new)), (1, 1))
        self.assertIn("r_length=35U", old[0])
        self.assertIn("r_length=36U", new[0])
        self.assertEqual([line for line in knee if line != new[0]], [line for line in diode if line != old[0]])
        self.assertEqual(bench.inventory("knee"), (307, 151, 10))

    def test_an_unknown_circuit_is_refused(self):
        with self.assertRaises(ValueError):
            self.bench.circuit_text("bypass")

    def test_the_trace_ammeters_are_zero_volt_sources_under_each_shunt_and_stage(self):
        bench = self.bench
        landed = bench.circuit_text("landed", ammeters=True).decode().splitlines()
        sources = [line for line in landed if re.match(r"^V[A-Z0-9]+ \S+ \S+ 0$", line)]
        self.assertEqual(sources, ["VSH2 xsh2_cs vss 0", "VDD1 vdd1 vdd 0", "VV1S v1s v1 0", "VV2S v2s v2 0",
                                   "VSH1 vsh1 vss 0"])
        self.assertEqual(landed[-1], ".ends charge_pump_hv")
        for moved, count in ((" vsh1 vss nfet_06v0", 40), (" xsh2_cs vss nfet_10v0_asym", 4), (" vdd1 vss nfet_06v0", 4),
                             (" v1s v2 pfet_10v0_asym", 16), (" v2s vout pfet_10v0_asym", 16)):
            self.assertEqual(sum(line.startswith(("XM", "XD")) and moved in line for line in landed), count, moved)
        for gone in (" vsh1 vss ", " xsh2_cs ", " vdd1 ", " v1s ", " v2s "):
            self.assertNotIn(gone, self.landed.decode())
        knee = bench.circuit_text("knee", ammeters=True).decode().splitlines()
        self.assertIn("VSH1 xsh1_cs vss 0", knee)
        self.assertNotIn("VSH1 vsh1 vss 0", knee)

    def test_the_routed_bench_screens_each_repair_circuit_and_its_new_devices(self):
        bench = self.bench
        before = bench.routed.NETLIST, bench.routed.INVENTORY
        for name in ("diode", "knee"):
            with self.subTest(circuit=name), bench.circuit(name):
                pairs = bench.routed.physical_pairs()
                self.assertEqual((len(pairs.devices), len(pairs.caps), len(pairs.bipolar)), bench.inventory(name))
                self.assertIn("xdut.xd0", pairs.devices)
                self.assertIn("xdut.xd39", pairs.devices)
                deck = bench.deck(MISSING, name)
                self.assertIn('.include "charge_pump_hv.spice"', deck)
                self.assertIn("iload out 0 pwl(0 0 10u 0 10.001u 250u 20u 250u 20.001u 0)", deck)
                self.assertIn("meas tran hold_min MIN v(out) from=10u to=20u", deck)
                self.assertIn("meas tran all_max MAX v(out) from=0 to=24u", deck)
                self.assertTrue(any("xdut.xsh1_cs" in pair for pair in pairs.pairs))
                self.assertIn("v(xdut.xsh1_cs)", deck)
        self.assertEqual((bench.routed.NETLIST, bench.routed.INVENTORY), before)


class DecisionRecord(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = SPEC.read_text()

    def test_the_record_stays_proposed_with_d3_beside_d1_and_d2(self):
        spec = " ".join(self.spec.split())
        self.assertIn("Status: proposed", spec)
        self.assertIn("| [0004 — HV stress-screen and output-row corner set](0004-hv-stress-screen-corners.md) | proposed |",
                      (ROOT / "spec/README.md").read_text())
        self.assertNotIn("{{", spec)
        self.assertIn("**changes spec rows and no bound**", spec)
        self.assertIn("| proposed |", spec)
        self.assertNotIn("| ratified |", spec.lower())
        self.assertRegex(spec, r"\| D3 \| The output rows — HV2, HV3, HV5 and HV7 in \[`hv-variant\.md`\]\(hv-variant\.md\) — "
                               r"screen the same nine corners\. No output-row claim covers fewer\.")
        self.assertIn("D1, D2 and D3 are ratified separately or together by marking their rows.", spec)
        self.assertIn("- **HV4 and HV8 keep their five sentinels.**", spec)
        self.assertNotIn("HV2–HV5, HV7 and HV8 keep their five sentinels", spec)

    def test_d3_s_table_is_the_landed_macro_s_record_at_the_added_corners(self):
        record = json.loads((SCREEN / "results/measurements.json").read_text())["results"]
        spec = " ".join(self.spec.split())
        for corner in ADDED:
            measurements = landed(corner)
            verdict = "pass" if measurements["hold_min"] >= 8.0 else "**FAIL**"
            row = (f"| {label(corner)} | {measurements['hold_min']:.5f}–{measurements['hold_max']:.5f} "
                   f"| {measurements['settled_min']:.5f}–{measurements['settled_max']:.5f} | {verdict} "
                   f"| {measurements['all_max']:.5f} | {'pass' if measurements['all_max'] <= 9.5 else '**FAIL**'} |")
            with self.subTest(corner=corner):
                self.assertIn(row, spec)
                self.assertEqual(record[f"load-{corner}-bypass{LANDED_UNITS}"]["measurements"], measurements)
        self.assertEqual(sum(landed(corner)["hold_min"] < 8.0 for corner in ADDED), 1)
        self.assertIn("The stage-1 shunt draws 1.3 mA at that corner", spec)
        self.assertIn("its repair is not on the GDS", spec)


class Record(unittest.TestCase):
    """The fleet record of the two repair circuits at the missing corner, and the README that quotes it."""

    @classmethod
    def setUpClass(cls):
        cls.bench = bench()
        cls.rows = repaired("knee")

    def test_the_archived_logs_replay_against_the_gds_circuits_decks_and_logs(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.bench.check()
        self.assertIn("Verified 2 routed simulations against the GDS, model, decks and logs.", out.getvalue())

    def test_each_repair_circuit_is_bound_to_the_land_circuit_and_the_gds(self):
        bench, rows = self.bench, self.rows
        self.landed = gzip.decompress(bench.LANDED.read_bytes())
        self.assertEqual(set(rows), {f"load-{MISSING}-diode", f"load-{MISSING}-knee"})
        document = json.loads((KNEE / "results/measurements.json").read_text())
        self.assertEqual(document["landed_device_and_capacitance_netlist_sha256"], sha256(self.landed).hexdigest())
        for name in bench.VARIANTS:
            self.assertEqual(document["device_and_capacitance_netlist_sha256"][name],
                             sha256(bench.circuit_text(name)).hexdigest())
        self.assertEqual(document["gds_sha256"],
                         json.loads((bench.LANDED.with_name("measurements.json")).read_text())["gds_sha256"])

    def test_the_decision_record_quotes_both_repair_circuits(self):
        spec = " ".join(SPEC.read_text().split())
        for uid, row in sorted(self.rows.items()):
            m = row["measurements"]
            with self.subTest(unit=uid):
                self.assertIn(f"{label(MISSING)}", spec)
                self.assertIn(f"{m['hold_min']:.5f}–{m['hold_max']:.5f} V", spec)
        diode = self.rows[f"load-{MISSING}-diode"]["measurements"]
        self.assertLess(diode["hold_min"], 8.0)
        self.assertIn(f"still misses it by {1000 * (8.0 - diode['hold_min']):.1f} mV", spec)
        self.assertGreaterEqual(self.rows[f"load-{MISSING}-knee"]["measurements"]["hold_min"], 8.0)
        self.assertIn("this record claims no repaired figure", spec)
        for uid, row in self.rows.items():
            self.assertEqual(row["reverse_exceedances"], 0, uid)

    def test_the_decision_record_quotes_the_tap_s_maximum(self):
        spec = " ".join(SPEC.read_text().split())

        def tap_max(name, path):
            with self.bench.screen.circuit(self.bench.LANDED_UNITS) if name == "landed" else self.bench.circuit(name):
                pairs = self.bench.routed.physical_pairs()
            raw = gzip.decompress(path.read_bytes()).decode()
            return pairs.extrema(self.bench.compare.read_measurements(raw, pairs.keys))[("xdut.v1", "0")][1]

        for name, path in (("landed", KNEE.parent / "screen-corners/results" / f"{self.bench.LANDED_CASE}.log.gz"),
                           *[(name, KNEE / "results" / f"load-{MISSING}-{name}.log.gz") for name in self.bench.VARIANTS]):
            with self.subTest(circuit=name):
                self.assertIn(f"{tap_max(name, path):.5f} V", spec)
        self.assertLess(max(tap_max(name, KNEE / "results" / f"load-{MISSING}-{name}.log.gz") for name in self.bench.VARIANTS), 6.0)

    def test_the_readme_quotes_each_repair_circuit_s_hold(self):
        readme = (KNEE / "README.md").read_text()
        for uid, row in sorted(self.rows.items()):
            m = row["measurements"]
            with self.subTest(unit=uid):
                self.assertIn(f"{m['hold_min']:.5f}–{m['hold_max']:.5f}", readme)
                self.assertIn(f"{m['settled_min']:.5f}–{m['settled_max']:.5f}", readme)
                self.assertIn(f"{row['reverse_exceedances']} on `{uid.rsplit('-', 1)[1]}`", readme)


class Probes(unittest.TestCase):
    """The local probes: the trace ammeters on the landed circuit and the repair circuits at every corner."""

    @classmethod
    def setUpClass(cls):
        cls.bench = bench()
        cls.document = json.loads((KNEE / "probes/measurements.json").read_text())
        cls.rows = {row["id"]: row for row in cls.document["probes"]}

    def test_the_archived_probes_replay_against_their_circuits_and_decks(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.bench.check_probes()
        self.assertIn(f"Verified {len(self.rows)} local probes against the circuits, decks and logs.", out.getvalue())

    def test_the_landed_shunt_takes_more_than_the_upper_stages_receive_at_the_missing_corner(self):
        bench = self.bench
        trace = self.rows[bench.probe_id(bench.point(MISSING), "landed", True)]["measurements"]
        self.assertLess(trace["settled_min"], 8.0)
        self.assertGreater(trace["shunt1_avg"], 2 * abs(trace["stage2_avg"]))
        self.assertLess(trace["shunt2_avg"], 0.1 * abs(trace["stage2_avg"]))
        # 4.5 x the 1.204 V reference of the probe's initial solution: the level the shunt is meant to hold.
        self.assertLess(trace["settled_v1_max"], 5.42)
        slow = self.rows[bench.probe_id(bench.compare.Point("sf", "ff", "ff", "ff", 125, 3.63), "landed", True)]["measurements"]
        self.assertGreater(slow["settled_min"], trace["settled_min"])
        self.assertLess(slow["shunt1_avg"], trace["shunt1_avg"])
        for row in self.rows.values():
            if "knee" in row["circuit"] or row["circuit"] == "diode":
                self.assertNotIn("shunt1_avg", row["measurements"])

    def test_the_readme_quotes_every_probe(self):
        readme = (KNEE / "README.md").read_text()
        for row in self.rows.values():
            m = row["measurements"]
            with self.subTest(probe=row["id"]):
                self.assertIn(f"{m['hold_min']:.5f}–{m['hold_max']:.5f}", readme)
        trace = self.rows[self.bench.probe_id(self.bench.point(MISSING), "landed", True)]["measurements"]
        self.assertIn(f"{trace['shunt1_avg'] * 1000:.2f} mA", readme)
        self.assertIn(f"the same {abs(trace['stage2_avg']) * 1000:.2f} mA", readme)


if __name__ == "__main__":
    unittest.main()
