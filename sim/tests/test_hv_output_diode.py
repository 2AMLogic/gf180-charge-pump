"""A deep n-well / p-substrate diode on the pump's output pad (issue #293): the decks, the record and the rule."""

import contextlib
import copy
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
HV = ROOT / "layout/hv"
DIODE = HV / "probes/output-diode"
#: The pump before the stage-1 shunt repair of issue #271: the control decks are its decks and its rows are what the control reproduces.
ROUTED = HV / "probes/routed-corners"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "sim"))
from harness import simgate  # noqa: E402
from sim.tests.support import FORMER, load  # noqa: E402
from sim.tests.test_hv_screen_corners import OTHER_CIRCUIT_UNIT, report_as, units_of  # noqa: E402

CORNERS = ("nominal", "low_line", "release", "high_cold", "high_hot")
MODES = ("load", "shutdown")
ARMS = ("control", "pcell", "pad")
ROUTED_BATCH = {"job_timeout_s": 3600, "capacity_wait_s": 600, "max_units_per_job": 1,
                "max_concurrent_jobs": 3, "interrupted_grace_s": 180}
MINUS = "\u2212"


def load_bench():
    """The bench with the routed bench and the HV `compare` it imports, apart from other screens' modules."""
    with patch.dict(sys.modules), patch.object(sys, "path", list(sys.path)):
        for stem in ("compare", "routed_corners_bench", "bench"):
            sys.modules.pop(stem, None)
        return load("output_diode", DIODE / "bench.py")


def record():
    return json.loads((DIODE / "results/measurements.json").read_text())


def landed():
    return json.loads((ROUTED / "results/measurements.json").read_text())["results"]


def signed(value, digits=2, unit=1e3):
    text = f"{value * unit:+.{digits}f}"
    return text.replace("-", MINUS) if text.startswith("-") else text


class Decks(unittest.TestCase):
    def setUp(self):
        self.bench = load_bench()
        self.landed = landed()

    def test_the_control_decks_are_the_recorded_decks(self):
        for mode in MODES:
            for corner in CORNERS:
                with self.subTest(mode=mode, corner=corner):
                    self.assertEqual(sha256(self.bench.deck("control", corner, mode).encode()).hexdigest(),
                                     self.landed[f"{mode}-{corner}"]["deck_sha256"])

    def test_a_diode_deck_is_the_control_deck_plus_four_insertions(self):
        """Taking the diode's lines back out of a diode deck gives the control's deck exactly."""
        bench = self.bench
        measures = {tuple(line.split()[2:4]) for mode in MODES for line in bench.diode_measures(mode)}
        for arm in ("pcell", "pad"):
            for mode in MODES:
                for corner in CORNERS:
                    lines = bench.deck(arm, corner, mode).split("\n")
                    supply = next(i for i, line in enumerate(lines) if line.startswith("vinput "))
                    self.assertEqual(lines[supply + 1:supply + 3], ["vpsub psub 0 0", bench.size(arm)["card"]])
                    del lines[supply + 1:supply + 3]
                    kept = []
                    for line in lines:
                        if line.startswith(f'.lib "{bench.compare.FLEET_MODELS}/{bench.MODEL_FILE}" diode_'):
                            continue
                        if line.startswith("meas tran diode_") and tuple(line.split()[2:4]) in measures:
                            continue
                        if line.startswith("save "):
                            self.assertTrue(line.endswith(" v(psub) i(vpsub)"))
                            line = line.removesuffix(" v(psub) i(vpsub)")
                        kept.append(line)
                    with self.subTest(arm=arm, mode=mode, corner=corner):
                        self.assertEqual("\n".join(kept), bench.deck("control", corner, mode))
        self.assertEqual({bench.DIODE_KEYS[mode] for mode in MODES},
                         {tuple(line.split()[2] for line in bench.diode_measures(mode)) for mode in MODES})

    def test_the_card_is_the_pdk_symbol_s_and_the_sections_follow_the_mos_corner(self):
        bench = self.bench
        self.assertEqual((bench.MODEL, bench.MODEL_FILE, bench.BREAKDOWN_V), ("diode_dw2ps", "sm141064.ngspice", 30.48))
        self.assertEqual(bench.size("pcell"), {"width_um": 1.7, "length_um": 1.9, "area_um2": 3.23, "perimeter_um": 7.2,
                                               "card": "dpad psub out diode_dw2ps area=3.23e-12 pj=7.2e-6 m=1"})
        self.assertEqual(bench.size("pad")["card"], "dpad psub out diode_dw2ps area=2.5e-9 pj=2e-4 m=1")
        self.assertEqual({corner: bench.section(corner) for corner in CORNERS},
                         {"nominal": "diode_typical", "low_line": "diode_ss", "release": "diode_ss",
                          "high_cold": "diode_ff", "high_hot": "diode_typical"})
        for mode in MODES:
            for corner in CORNERS:
                deck = bench.deck("pad", corner, mode).split("\n")
                self.assertEqual(deck.count(f'.lib "{bench.compare.FLEET_MODELS}/{bench.MODEL_FILE}" {bench.section(corner)}'), 1)
                self.assertLess(deck.index("vpsub psub 0 0"), deck.index(".control"))

    def test_the_pinned_card_breaks_down_where_the_bench_scores_it(self):
        bench = self.bench
        install = bench.compare.verify_pdk(bench.MODEL_SHA)
        self.assertEqual(bench.foundry_breakdown(install), bench.BREAKDOWN_V)
        self.assertIn(bench.MODEL_FILE, bench.MODEL_SHA)
        with tempfile.TemporaryDirectory() as temp:
            card = Path(temp) / "sm141064.ngspice"
            for text in ("* no card\n", ".model diode_dw2ps d\n+ is=1e-18\n"):
                card.write_text(text)
                with self.subTest(text=text), self.assertRaises(ValueError):
                    bench.foundry_breakdown(type("Install", (), {"model_lib": card})())
        with patch.object(bench, "BREAKDOWN_V", 30.0), self.assertRaises(SystemExit):
            bench.verify_card()

    def test_the_requests_carry_the_routed_bench_s_fleet_settings(self):
        bench = self.bench
        with patch.object(bench.compare, "verify_pdk"), patch.object(bench, "verify_card"), tempfile.TemporaryDirectory() as temp:
            bench.render(Path(temp) / "requests")
            for arm in ARMS:
                folder = Path(temp) / "requests" / arm
                request = json.loads((folder / "request.json").read_text())
                self.assertEqual(request["batch"], ROUTED_BATCH)
                self.assertEqual(request["models"], {"pdk": "gf180mcuD"})
                self.assertEqual([deck["id"] for deck in request["decks"]],
                                 [f"{arm}-{mode}-{corner}" for mode in MODES for corner in CORNERS])
                self.assertEqual({deck["timeout_s"] for deck in request["decks"]}, {3600})
                self.assertEqual((folder / "decks/charge_pump_hv.spice").read_bytes(),
                                 gzip.decompress(bench.routed.NETLIST.read_bytes()))
                for deck in request["decks"]:
                    mode, corner = deck["id"].split("-", 2)[1:]
                    self.assertEqual(sha256((folder / deck["deck"]).read_bytes()).hexdigest(),
                                     sha256(bench.deck(arm, corner, mode).encode()).hexdigest())


class FleetRecord(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bench = load_bench()
        cls.record = record()
        cls.landed = landed()

    def test_results_replay(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.bench.check(DIODE / "results")
        self.assertIn("Verified 30 routed simulations against the GDS, model, decks and logs, and the verdicts "
                      "against the rule: pcell not compatible, pad not compatible.", out.getvalue())
        document = self.record
        self.assertEqual(set(document["results"]), {f"{arm}-{mode}-{corner}" for arm in ARMS for mode in MODES for corner in CORNERS})
        self.assertEqual(document["fleet_runs"], {"control": 1, "pad": 1, "pcell": 2})
        self.assertEqual(document["engine"], "ngspice 47")
        self.assertEqual(document["diode"], self.bench.diode())
        self.assertEqual(document["routed_record_deck_sha256"],
                         {f"control-{mode}-{corner}": self.landed[f"{mode}-{corner}"]["deck_sha256"]
                          for mode in MODES for corner in CORNERS})

    def test_the_control_reproduces_every_recorded_figure(self):
        """The same deck rerun on the fleet gives the landed pump's rows: the reproducibility the rule uses is zero."""
        for corner in CORNERS:
            for mode in MODES:
                control, landed = (self.record["results"][f"control-{mode}-{corner}"], self.landed[f"{mode}-{corner}"])
                with self.subTest(mode=mode, corner=corner):
                    self.assertEqual(control["measurements"], landed["measurements"])
                    if mode == "load":
                        self.assertEqual((control["forward_exceedances"], control["reverse_exceedances"], control["worst_forward"]),
                                         (landed["forward_exceedances"], landed["reverse_exceedances"], landed["worst_forward"]))
                    else:
                        self.assertEqual(control["discharge_to_0p1_us"], landed["discharge_to_0p1_us"])
                        self.assertTrue(control["shutdown_pass"])
        self.assertTrue(all(value == 0 for row in self.record["verdict"]["reproducibility"].values()
                            for value in row.values()))

    def test_the_verdicts_and_what_decided_them(self):
        verdict = self.record["verdict"]
        expected = {"pad": [("nominal", "forward"), ("low_line", "forward"), ("high_hot", "forward")],
                    "pcell": [("nominal", "forward"), ("low_line", "forward"), ("low_line", "reverse"),
                              ("high_cold", "forward"), ("high_hot", "forward")]}
        for arm, trips in expected.items():
            with self.subTest(arm=arm):
                self.assertEqual((verdict[arm]["verdict"], verdict[arm]["decided_by"]), ("not compatible", ["b"]))
                findings = verdict[arm]["tripped"]
                self.assertEqual([(row["corner"], row["criterion"]) for row in findings],
                                 [(corner, "b") for corner, _ in trips])
                for row, (corner, direction) in zip(findings, trips):
                    for variant in ("control", arm):
                        worst = self.record["results"][f"{variant}-load-{corner}"][f"worst_{direction}"]
                        self.assertIn(f"{worst['value_v']} V on {worst['instance']}", row["finding"])
                self.assertEqual(len(verdict[arm]["classes_higher"]), {"pcell": 17, "pad": 16}[arm])
                self.assertTrue(all(row["diode_v"] > row["control_v"] for row in verdict[arm]["classes_higher"]))
        largest = max(verdict["pad"]["classes_higher"], key=lambda row: row["diode_v"] - row["control_v"])
        self.assertEqual((largest["corner"], largest["class"]), ("low_line", "forward_10v0_asym"))
        self.assertAlmostEqual((largest["diode_v"] - largest["control_v"]) * 1e3, 2.049, places=3)

    def test_what_the_control_already_misses_is_stated_apart(self):
        baseline = self.record["verdict"]["baseline"]
        self.assertEqual((baseline["floor_miss_corner"], baseline["in_band_corners"]),
                         ("low_line", ["nominal", "release", "high_cold", "high_hot"]))
        self.assertAlmostEqual(baseline["floor_miss_v"] * 1e3, 32.47, places=2)
        self.assertEqual((baseline["forward_exceedances"], baseline["reverse_exceedances"]), (456, 0))
        self.assertAlmostEqual(baseline["worst_discharge_us"], 31.0985, places=4)

    def test_absolute_compliance_and_the_change_against_the_control(self):
        results, verdict = self.record["results"], self.record["verdict"]
        for arm in ("pcell", "pad"):
            for corner in CORNERS:
                absolute, change = verdict[arm]["absolute"][corner], verdict[arm]["change"][corner]
                with self.subTest(arm=arm, corner=corner):
                    self.assertEqual(absolute["diode_in_band"], absolute["control_in_band"])
                    self.assertEqual(absolute["diode_in_band"], corner != "low_line")
                    load, control = (results[f"{a}-load-{corner}"] for a in (arm, "control"))
                    self.assertAlmostEqual(change["hold_min_v"], load["measurements"]["hold_min"] - control["measurements"]["hold_min"])
                    self.assertEqual((change["forward_exceedances"], change["reverse_exceedances"]), (0, 0))
                    off, off_control = (results[f"{a}-shutdown-{corner}"] for a in (arm, "control"))
                    self.assertAlmostEqual(change["discharge_us"], off["discharge_to_0p1_us"] - off_control["discharge_to_0p1_us"])
                    self.assertTrue(off["shutdown_pass"])
        pad = verdict["pad"]
        self.assertAlmostEqual(min(row["hold_min_v"] for row in pad["change"].values()) * 1e3, 0.52, places=2)
        self.assertLessEqual(max(row["hold_max_v"] for row in pad["change"].values()), -3e-5)
        self.assertAlmostEqual(pad["absolute"]["low_line"]["diode_floor_margin_v"] * 1e3, -31.23, places=2)
        self.assertAlmostEqual(max(row["discharge_us"] for row in pad["change"].values()), 0.1345, places=4)
        self.assertAlmostEqual(max(row["worst_forward_v"] for row in pad["change"].values()) * 1e6, 4.155, places=2)
        self.assertLess(min(row["worst_forward_v"] for row in pad["change"].values()), -1.1e-3)

    def test_the_junction_s_own_terminals(self):
        results, verdict = self.record["results"], self.record["verdict"]
        for arm in ("pcell", "pad"):
            for corner in CORNERS:
                held, off = results[f"{arm}-load-{corner}"]["diode"], results[f"{arm}-shutdown-{corner}"]["diode"]
                with self.subTest(arm=arm, corner=corner):
                    self.assertEqual((held["diode_anode_min"], held["diode_anode_max"], off["diode_anode_min"]), (0.0, 0.0, 0.0))
                    self.assertEqual(held["diode_vr_hold_min"], results[f"{arm}-load-{corner}"]["measurements"]["hold_min"])
                    self.assertEqual(held["diode_vr_max"], results[f"{arm}-load-{corner}"]["measurements"]["all_max"])
                    self.assertGreater(min(held["diode_vr_min"], off["diode_vr_min"]), 0.0)
                    self.assertLess(max(held["diode_vr_max"], off["diode_vr_max"]), 9.0)
                    self.assertLess(held["diode_i_min"], 0.0)
                    self.assertGreater(held["diode_i_peak"], 0.0)
        self.assertAlmostEqual(max(row["vr_max_v"] for row in verdict["pad"]["terminals"].values()), 8.68698, places=5)
        self.assertAlmostEqual(max(row["vr_max_v"] for row in verdict["pcell"]["terminals"].values()), 8.68764, places=5)

    @simgate.requires_sim()
    def test_the_leakage_is_read_at_the_operating_point_and_reproduces(self):
        bench, leakage = self.bench, self.record["leakage"]
        with contextlib.redirect_stdout(io.StringIO()) as out:
            bench.check_leakage(self.record)
        self.assertIn("Re-read the leakage of 10 junctions", out.getvalue())
        self.assertEqual(set(leakage), {"pcell", "pad"})
        for arm, corners in leakage.items():
            self.assertEqual(set(corners), set(CORNERS))
            for corner, row in corners.items():
                terminals = self.record["verdict"][arm]["terminals"][corner]
                measured_peak = max(self.record["results"][f"{arm}-{mode}-{corner}"]["diode"]["diode_vr_max"]
                                    for mode in MODES)
                self.assertEqual((row["hold_v"], row["peak_v"]), (terminals["vr_hold_mean_v"], measured_peak))
                self.assertNotEqual(row["peak_v"], terminals["vr_idle_v"])
                self.assertEqual(sha256(bench.leakage_deck(arm, corner, row["hold_v"], row["peak_v"]).encode()).hexdigest(),
                                 row["deck_sha256"])
                self.assertGreater(row["hold_a"], 0.0)
                for level in ("hold", "peak"):
                    self.assertEqual(row[f"{level}_share_of_load_pct"], 100 * row[f"{level}_a"] / 250e-6)
        # At the high_hot peak, default gmin alone would add 8.53 pA to the PCell.
        self.assertAlmostEqual(leakage["pcell"]["high_hot"]["peak_a"] * 1e12, 3.13922, places=5)
        self.assertAlmostEqual(leakage["pcell"]["low_line"]["peak_a"] * 1e12, 2.66834, places=5)
        self.assertAlmostEqual(leakage["pad"]["low_line"]["hold_a"] * 1e9, 1.05672, places=5)
        self.assertAlmostEqual(leakage["pad"]["high_hot"]["hold_a"] * 1e9, 1.24320, places=5)
        self.assertAlmostEqual(leakage["pad"]["low_line"]["peak_a"] * 1e9, 1.05672, places=5)
        self.assertAlmostEqual(leakage["pad"]["high_hot"]["peak_a"] * 1e9, 1.24320, places=5)
        self.assertAlmostEqual(max(row["hold_share_of_load_pct"] for row in leakage["pad"].values()),
                               0.00049728, places=8)
        self.assertLess(max(row["hold_a"] for row in leakage["pcell"].values()), 3.14e-12)
        self.assertTrue(all(0 < row["capacitance_at_hold_f"] < 1e-12 for row in leakage["pcell"].values()))
        self.assertTrue(all(3e-13 < row["capacitance_at_hold_f"] < 5e-13 for row in leakage["pad"].values()))


class TheRule(unittest.TestCase):
    """Each criterion of the rule, on the record with one figure of one row rewritten."""

    @classmethod
    def setUpClass(cls):
        cls.bench = load_bench()
        cls.record = record()

    def setUp(self):
        # Give the pad the control's two stress extrema so each injected fault can decide the verdict alone.
        self.document = copy.deepcopy(self.record)
        for corner in CORNERS:
            for key in ("worst_forward", "worst_reverse"):
                self.document["results"][f"pad-load-{corner}"][key] = self.record["results"][f"control-load-{corner}"][key]

    def decide(self, arm, corner, mode="load", **fields):
        document = copy.deepcopy(self.document)
        row = document["results"][f"{arm}-{mode}-{corner}"]
        for key, value in fields.items():
            if isinstance(value, dict):
                row[key].update(value)
            else:
                row[key] = value
        return self.bench.decide(document, arm)["decided_by"]

    def test_a_new_hold_miss(self):
        self.assertEqual(self.decide("pad", "nominal"), [])
        self.assertEqual(self.decide("pad", "high_cold", measurements={"hold_min": 7.99999}), ["a"])
        self.assertEqual(self.decide("pad", "high_hot", measurements={"hold_max": 9.00001}), ["a"])
        self.assertEqual(self.decide("pad", "high_cold", measurements={"hold_min": 7.99999, "hold_max": 9.00001}), ["a"])

    def test_an_existing_miss_can_only_grow_by_the_measured_reproducibility(self):
        self.assertEqual(self.decide("pad", "low_line", measurements={"hold_min": 7.96753}), [])
        self.assertEqual(self.decide("pad", "low_line", measurements={"hold_min": 7.96752}), ["a"])
        # A nonzero control deviation permits growth up to and including that exact deviation.
        self.document["results"]["control-load-low_line"]["measurements"]["hold_min"] = 7.96733
        for hold_min, expected in ((7.96723, []), (7.96713, []), (7.96712, ["a"])):
            self.assertEqual(self.decide("pad", "low_line", measurements={"hold_min": hold_min}), expected)

    def test_a_new_exceedance_or_a_larger_worst_excursion(self):
        row = self.record["results"]["pad-load-nominal"]
        new = sorted(set(map(tuple, row["exceedances"])) | {("xdut.xm1", "db")})
        self.assertEqual(self.decide("pad", "nominal", exceedances=[list(pair) for pair in new]), ["b"])
        self.assertEqual(self.decide("pad", "nominal", exceedances=row["exceedances"][:-1]), [])
        forward = self.document["results"]["control-load-nominal"]["worst_forward"]
        self.assertEqual(self.decide("pad", "nominal", worst_forward={**forward, "value_v": forward["value_v"] + 5e-6}), ["b"])
        self.assertEqual(self.decide("pad", "nominal", worst_forward={**forward, "value_v": forward["value_v"]}), [])
        # Another device's reverse excursion is read at its own bound: 3.00 V on a 3.63 V well is below 5.82 V on 6.0 V.
        other = lambda value: {"instance": "xdut.xm1", "metric": "well_reverse", "value_v": value, "bound_v": 3.63}
        self.assertEqual(self.decide("pad", "nominal", worst_reverse=other(3.0)), [])
        self.assertEqual(self.decide("pad", "nominal", worst_reverse=other(3.55)), ["b"])

    def test_charged_shutdown_from_the_log(self):
        uid = "pad-shutdown-nominal"
        lines = gzip.decompress((DIODE / "results" / f"{uid}.log.gz").read_bytes()).decode().splitlines()
        for replacements, reason in (
            ({"last_crossing_s": "0.000101002", "end_hold_max": "0.1", "charged_v": "8"}, None),
            ({"last_crossing_s": "0.000101003"}, "100.001"),
            ({"last_crossing_s": "0.000001"}, "-0.002"),
            ({"end_hold_max": "0.10001"}, "end hold 0.10001 V"),
            ({"last_crossing_s": None, "end_hold_max": "0.20"}, "no falling 0.1 V crossing"),
            ({"charged_v": "7.99"}, "initial charge 7.99 V"),
        ):
            with self.subTest(replacements=replacements):
                edited = []
                for line in lines:
                    key = line.partition("=")[0].strip()
                    if key not in replacements:
                        edited.append(line)
                    elif replacements[key] is not None:
                        edited.append(f"{key} = {replacements[key]}")
                self.document["results"][uid] = self.bench.read(uid, "\n".join(edited).encode())
                result = self.bench.decide(self.document, "pad")
                if reason is None:
                    self.assertEqual(result["verdict"], "compatible")
                else:
                    self.assertEqual((result["verdict"], result["decided_by"]), ("not compatible", ["c"]))
                    self.assertIn(reason, result["tripped"][0]["finding"])
                if "last_crossing_s" in replacements and replacements["last_crossing_s"] is None:
                    self.assertIsNone(result["change"]["nominal"]["discharge_us"])

    def test_missing_control_crossing_has_no_discharge_comparison(self):
        self.document["results"]["control-shutdown-nominal"].update(discharge_to_0p1_us=None, shutdown_pass=False)
        verdict = self.bench.verdicts(self.document)
        self.assertIsNone(verdict["baseline"]["worst_discharge_us"])
        self.assertIsNone(verdict["reproducibility"]["nominal"]["discharge_us"])
        self.assertIsNone(verdict["pad"]["change"]["nominal"]["discharge_us"])

    def test_breakdown(self):
        self.assertEqual(self.decide("pad", "release", "shutdown", diode={"diode_vr_max": 30.47999}), [])
        self.assertEqual(self.decide("pad", "release", "shutdown", diode={"diode_vr_max": 30.48}), ["d"])
        self.assertEqual(self.decide("pad", "release", diode={"diode_vr_max": 30.48}), ["d"])


def readme_rows(document):
    """The probe README's tables, read from the record as it states them."""
    results, verdict, leakage = document["results"], document["verdict"], document["leakage"]
    hold = lambda arm, corner: (f"{results[f'{arm}-load-{corner}']['measurements']['hold_min']:.5f}\u2013"
                               f"{results[f'{arm}-load-{corner}']['measurements']['hold_max']:.5f}")
    plain = lambda value, digits=5: f"{value:.{digits}f}".replace("-", MINUS)
    rows = []
    for corner in CORNERS:
        margin = verdict["pad"]["absolute"][corner]
        rows.append(f"| `{corner}` | {hold('control', corner)} | {hold('pad', corner)} | {hold('pcell', corner)} | "
                    f"{signed(margin['control_floor_margin_v'])} \u2192 {signed(margin['diode_floor_margin_v'])} |")
    for corner in CORNERS:
        pad, pcell = verdict["pad"]["change"][corner], verdict["pcell"]["change"][corner]
        rows.append(f"| `{corner}` | {signed(pad['hold_min_v'])} / {signed(pad['hold_max_v'])} | "
                    f"{signed(pcell['hold_min_v'])} / {signed(pcell['hold_max_v'])} | {signed(pad['release_peak_v'])} | {signed(pad['all_max_v'])} |")
    for corner in CORNERS:
        control, pad, pcell = (results[f"{arm}-shutdown-{corner}"] for arm in ("control", "pad", "pcell"))
        rows.append(f"| `{corner}` | {control['discharge_to_0p1_us']:.3f} | {pad['discharge_to_0p1_us']:.3f} | "
                    f"{pcell['discharge_to_0p1_us']:.3f} | +{pad['discharge_to_0p1_us'] - control['discharge_to_0p1_us']:.3f} | "
                    f"{plain(pad['measurements']['end_hold_max'])} |")
    for corner in CORNERS:
        control, pad, pcell = (results[f"{arm}-load-{corner}"] for arm in ("control", "pad", "pcell"))
        rows.append(f"| `{corner}` | {control['forward_exceedances']} / {control['reverse_exceedances']} \u2192 "
                    f"{pad['forward_exceedances']} / {pad['reverse_exceedances']} \u2192 {pcell['forward_exceedances']} / "
                    f"{pcell['reverse_exceedances']} | " + " \u2192 ".join(f"{row['worst_forward']['value_v']:.10f}" for row in (control, pad, pcell))
                    + " | " + " \u2192 ".join(f"{row['peaks']['06v0']:.5f}" for row in (control, pad, pcell)) + " |")
    for corner in CORNERS:
        terminals = verdict["pad"]["terminals"][corner]
        rows.append(f"| `{corner}` | {terminals['vr_hold_v'][0]:.5f}–{terminals['vr_hold_v'][1]:.5f} | {plain(terminals['vr_max_v'])} | "
                    f"{plain(terminals['vr_min_v'])} | {signed(terminals['i_terminal_min_a'] * 1e6, 1, 1)} / "
                    f"{signed(terminals['i_terminal_max_a'] * 1e6, 1, 1)} |")

    def current(amps):
        if abs(amps) >= 1e-9:
            return f"{amps * 1e9:.5f} nA"
        if abs(amps) >= 1e-12:
            return f"{amps * 1e12:.5f} pA"
        return f"{amps:.4g} A"

    for arm in ("pad", "pcell"):
        for corner in CORNERS:
            leak = leakage[arm][corner]
            rows.append(f"| `{arm}` | `{corner}` | {current(leak['hold_a'])} at {leak['hold_v']:.5f} V | "
                        f"{current(leak['peak_a'])} at {leak['peak_v']:.5f} V | "
                        f"{leak['hold_share_of_load_pct']:.3e} / {leak['peak_share_of_load_pct']:.3e} |")
    return rows


class Readme(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.record = record()

    def test_the_probe_readme_tables_are_the_record_s(self):
        text = (DIODE / "README.md").read_text()
        rows = readme_rows(self.record)
        self.assertEqual(len(rows), 35)
        for row in rows:
            with self.subTest(row=row[:40]):
                self.assertTrue(row in text, row)
        for statement in ("**The 50 × 50 µm pad junction is `not compatible`.**",
                          "**The 1.7 × 1.9 µm PCell junction is `not compatible`.**",
                          "31.10 µs is the worst measured baseline", "**No ESD claim is made.**", "HV2 is `Status: proposed`"):
            self.assertTrue(statement in text, statement)
        self.assertIn("`low_line` is below the floor", text)

    def test_the_layout_readme_states_both_verdicts(self):
        text = (FORMER / "README.md").read_text()
        for statement in ("**`not compatible` at both sizes**", "50 × 50 µm", "1.7 × 1.9 µm",
                          "../output-diode/README.md", "0.00049728 % of the load"):
            self.assertIn(statement, text)


class Collection(unittest.TestCase):
    """The collector reads fleet runs as the fleet writes them and publishes the committed record."""

    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.bench = load_bench()
        cls.record = record()

    def fleet_run(self, run, arm, units, lost=()):
        """Lay out a batch `run` of `arm`'s `units` from the committed logs; a `lost` unit is reported unrun."""
        run.mkdir(parents=True)
        report = {"mode": "decks", "backend": "batch", "units": []}
        circuit = gzip.decompress(self.bench.routed.NETLIST.read_bytes())
        for case in units:
            uid = f"{arm}-{case}"
            mode, corner = case.split("-", 1)
            spec = self.bench.deck(arm, corner, mode).encode()
            digest = sha256(spec).hexdigest()
            if case in lost:
                report["units"].append({"id": uid, "status": "error", "deck": f"{uid}.cir", "deck_sha256": digest,
                                        "engine_version": "47", "diagnostics": "batch_shard_unfinished"})
                continue
            raw = gzip.decompress((DIODE / "results" / f"{uid}.log.gz").read_bytes())
            end = raw.index(b"ngspice-47 done\n") + len(b"ngspice-47 done\n")
            folder = run / uid
            folder.mkdir()
            (folder / f"{uid}.cir").write_bytes(spec)
            (folder / "charge_pump_hv.spice").write_bytes(circuit)
            (folder / "stdout").write_bytes(raw[:end])
            (folder / "stderr").write_bytes(raw[end:])
            (folder / "unit.json").write_text(json.dumps({"key": {
                "engine": "ngspice", "engine_version": "47", "deck_sha256": digest,
                "includes": {"charge_pump_hv.spice": sha256(circuit).hexdigest()}, "deck": f"{uid}.cir"}}))
            report["units"].append({"id": uid, "status": "pass", "deck": f"{uid}.cir", "deck_sha256": digest,
                                    "engine_version": "47", "stdout": f"{uid}/stdout", "stderr": f"{uid}/stderr"})
        (run / "report.json").write_text(json.dumps(report))
        return run

    def runs(self, name):
        """The three arms' runs under `root/name`: the control's and the pad's, and the PCell's first run, which
        lost its `low_line` load case, beside the rerun of that one unit."""
        cases = [f"{mode}-{corner}" for mode in MODES for corner in CORNERS]
        under = self.root / name
        return {"control": [self.fleet_run(under / "control", "control", cases)],
                "pad": [self.fleet_run(under / "pad", "pad", cases)],
                "pcell": [self.fleet_run(under / "pcell", "pcell", cases, lost=("load-low_line",)),
                          self.fleet_run(under / "pcell-retry", "pcell", ["load-low_line"])]}

    def test_each_checked_input_refuses_the_collection_before_publication(self):
        """A changed deck, include or engine on the last unit names that unit and publishes nothing."""
        runs = self.runs("inputs")
        run, uid = runs["pad"][0], "pad-shutdown-high_hot"
        changes = ((run / "report.json", ("units", 9, "deck_sha256"), "0" * 64),
                   (run / uid / "unit.json", ("key", "includes", "charge_pump_hv.spice"), "0" * 64),
                   (run / uid / f"{uid}.cir", (), b"* changed\n"),
                   (run / uid / "charge_pump_hv.spice", (), b"* changed\n"),
                   (run / "report.json", ("units", 9, "engine_version"), "46"))
        for n, (path, keys, value) in enumerate(changes):
            original = path.read_bytes()
            if keys:
                whole = document = json.loads(original)
                for key in keys[:-1]:
                    document = (next(row for row in document if row["id"] == key) if isinstance(document, list)
                                else document[key]) if not isinstance(key, int) else document[key]
                document[keys[-1]] = value
                path.write_text(json.dumps(whole))
            else:
                path.write_bytes(original + value)
            output = self.root / "rejected" / str(n)
            try:
                with self.subTest(path=path.name, keys=keys), self.assertRaisesRegex(ValueError, f"^{uid}: deck, device model or engine differs$"):
                    self.bench.collect(runs, output)
                self.assertFalse(output.exists())
            finally:
                path.write_bytes(original)

    def test_an_arm_with_a_missing_case_is_refused(self):
        runs = self.runs("missing")
        runs["pcell"].pop()
        with self.assertRaisesRegex(ValueError, "incomplete cases: \\['pcell-load-low_line'\\]"):
            self.bench.collect(runs, self.root / "incomplete")
        self.assertFalse((self.root / "incomplete").exists())

    @simgate.requires_sim()
    def test_the_record_rebuilds_from_runs_that_lost_a_unit_and_reran_it(self):
        runs = self.runs("rebuild")
        output = self.root / "rebuilt"
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.bench.collect(runs, output)
        self.assertIn("Verified 30 routed simulations", out.getvalue())
        self.assertEqual((output / "measurements.json").read_bytes(), (DIODE / "results/measurements.json").read_bytes())
        self.assertEqual({p.name: gzip.decompress(p.read_bytes()) for p in output.glob("*.log.gz")},
                         {p.name: gzip.decompress(p.read_bytes()) for p in (DIODE / "results").glob("*.log.gz")})

    @simgate.requires_sim()
    def test_a_staged_record_the_replay_refuses_is_not_published(self):
        """The collector verifies the record it stages, not the one it holds: malformed JSON, or another engine, at
        the staged `measurements.json` ends the collection before the rename and publishes nothing (issue #405)."""
        runs = self.runs("staged")
        (self.root / "refused-staged").mkdir()
        publish = self.bench.routed.publish

        def malformed(output, logs, document, verify=None):
            publish(output, logs, "{ not json", verify)

        def other_engine(output, logs, document, verify=None):
            publish(output, logs, json.dumps({**json.loads(document), "engine": "ngspice 46"}, indent=2) + "\n", verify)

        refusals = ((malformed, json.JSONDecodeError, ""),
                    (other_engine, ValueError, "recorded inputs or case list differ"))
        for n, (altered, error, message) in enumerate(refusals):
            output = self.root / "refused-staged" / str(n)
            with self.subTest(altered=altered.__name__):
                with patch.object(self.bench.routed, "publish", altered), contextlib.redirect_stdout(io.StringIO()), \
                        self.assertRaisesRegex(error, message):
                    self.bench.collect(runs, output)
                self.assertFalse(output.exists(), "a refused collection published its directory")

    def test_a_unit_of_another_arm_or_circuit_is_refused_however_it_ran_and_a_local_run_too(self):
        """Each arm's runs accept only that arm's ten case IDs: a unit of another arm, or of another circuit, is
        refused by name even when it failed, and a local run is refused; nothing is published (issue #354)."""
        runs = self.runs("refused")
        control = runs["control"][0]
        units = units_of(control)
        for n, (changes, message) in enumerate((
                ({"units": [*units, {"id": "pad-load-nominal", "status": "error"}]}, "^unknown unit pad-load-nominal$"),
                ({"units": [*units, {"id": OTHER_CIRCUIT_UNIT, "status": "pass"}]},
                 f"^unknown unit {OTHER_CIRCUIT_UNIT}$"),
                ({"backend": "local"}, "^a batch fleet report is required$"))):
            output = self.root / "refused" / f"refused-{n}"
            with self.subTest(refused=n), report_as(control, **changes), self.assertRaisesRegex(ValueError, message):
                self.bench.collect(runs, output)
            self.assertFalse(output.exists(), "a refused collection published its directory")


if __name__ == "__main__":
    unittest.main()
