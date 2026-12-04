"""Check the specification's published device stresses and physical area against the retained records."""

import gzip
import hashlib
import json
import re
from pathlib import Path
import unittest
import zipfile

from sim.tests.test_ngspice_screen import load_script
from sim.harness.ngspice_screen import FLEET_MODELS, MODEL_SHA, pdk_pin, read_measurements
from sim.harness.terminal_stress import TerminalPairs


ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "sim/active-regulation/records"


def rows(name):
    return json.loads((ART / (name + ".json")).read_bytes())["records"]


class CandidateSpecTest(unittest.TestCase):
    def test_flying_capacitor_sizing_uses_the_loaded_phase_swings(self):
        screen = load_script(ART.parent / "screen.py")
        point = screen["Point"]("ss", "ff", "ff", "ff", 125, 2.97)
        deck, *_ = screen["deck"](point, FLEET_MODELS)
        probes = [f"meas tran load_{net}_pp PP v({net}) from=12u to=22u" for net in ("clk", "clkb")]
        with zipfile.ZipFile(ART / "loaded-clock-swing.zip") as archive:
            saved_deck, log = archive.read("bench.cir"), archive.read("ngspice.log")
            provenance = json.loads(archive.read("provenance.json"))
        self.assertEqual(provenance["deck_sha256"], hashlib.sha256(saved_deck).hexdigest())
        self.assertEqual(provenance["log_sha256"], hashlib.sha256(log).hexdigest())
        self.assertEqual((provenance["pdk_revision"], provenance["model_sha256"]), (pdk_pin(), MODEL_SHA))
        self.assertEqual(saved_deck.decode(), deck.replace("\nquit\n", "\n" + "\n".join(probes) + "\nquit\n"))
        m = read_measurements(log.decode(), {"end_time", "load_clk_pp", "load_clkb_pp"})
        self.assertEqual(m["end_time"], 24e-6)
        spec = (ROOT / "spec/0001-target-spec.md").read_text()
        swings = [m["load_clk_pp"], m["load_clkb_pp"]]
        for swing in swings:
            self.assertIn(f"{swing:.5f} V p-p", spec)
        resistance = (point.vin + min(swings) - 4.5) / 0.010
        self.assertIn(f"{resistance:.2f} Ω", spec)
        flying_pf = 1e12 / (100e6 * resistance / 2)
        self.assertIn(f"{flying_pf:.1f} pF flying and 500 pF output", spec)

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
        grid_points = {r["point"] for r in grid}
        controls = [r for r in rows("controls") if r["point"] not in grid_points]
        self.assertEqual({r["point"] for r in controls},
                         {"ss/ff/ff/ff/125C/2.97V", "ff/ss/ss/ss/-40C/3.63V"})
        for row in controls:
            mos, mim, resistor, bjt, temp, vin = row["point"].split("/")
            temp = temp.removesuffix("C").replace("-", "−")
            minimum = row["measurements"]["load_out_min"]
            self.assertIn(f"| {mos} | {mim} | {temp} °C | {vin.removesuffix('V')} V | "
                          f"{resistor}/{bjt} | {minimum:.5f} V |", spec)
        ripple_mv = max(
            (r["measurements"]["load_out_max"] - r["measurements"]["load_out_min"]) * 1e3
            for r in grid
        )
        self.assertIn(f"{ripple_mv:.2f} mV", spec)
        settled = max((r["measurements"]["settled_out_max"] - r["measurements"]["settled_out_min"])
                      * 1e3 for r in grid)
        self.assertIn(f"{settled:.2f} mV", spec)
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
        resolution = 1e-6 + 1e-3 * limit
        coarse_db = [r for r in grid if r["mos_v"]["03v3"]["db"][0] - limit > resolution]
        self.assertEqual({r["point"] for r in coarse_db}, {
            f"sf/{mim}/typical/typical/125C/3.63V" for mim in ("typical", "ss", "ff")
        })
        self.assertFalse(any(r["mos_v"]["03v3"]["ds"][0] - limit > resolution for r in grid))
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

    def test_well_to_substrate_peaks_from_signed_logs(self):
        spec = (ROOT / "spec/0001-target-spec.md").read_text()
        batch = load_script(ART.parent / "batch.py")
        suites = ("pvt", "mim-cross", "cold-start", "isolation")
        records = {s: rows("reverse-pnp/" + s) for s in suites}
        grid = []
        pilots = []
        open_shunt = []
        for unit in batch["plan"]():
            suite = unit["suite"]
            if suite not in records:
                continue
            row = records[suite][unit["position"]]
            if suite == "isolation" and row["variant"] != "open_shunt":
                continue
            deck = unit["text"]
            log = gzip.decompress((ART / "reverse-pnp/logs" / (unit["id"] + ".log.gz")).read_bytes())
            with self.subTest(unit=unit["id"]):
                self.assertEqual(hashlib.sha256(deck.encode()).hexdigest(), row["deck_sha256"])
                self.assertEqual(hashlib.sha256(log).hexdigest(), row["log_sha256"])
                pairs = TerminalPairs.of(deck, reverse_pnp=True)
                wells = {(model, nets[3]) for model, nets in pairs.devices.values()
                         if model.startswith("pfet")}
                self.assertEqual(wells, {("pfet_03v3", "vin"), ("pfet_03v3", "vr"),
                                         ("pfet_06v0", "vr"), ("pfet_06v0", "nw1"),
                                         ("pfet_06v0", "nw2")})
                self.assertEqual({tuple(nets[:2]) for nets in pairs.bipolar.values()}, {("0", "0")})
                for tie in ("vbody1 nw1 out 0", "vbody2 nw2 out 0", "vdriver drv vr 0"):
                    self.assertIn(tie, deck.splitlines())
                spans = pairs.extrema(read_measurements(log.decode(), pairs.keys))
                if suite == "cold-start":
                    pilots.append(spans["out", "0"][1])
                elif suite == "isolation":
                    open_shunt.append(spans["out", "0"][1])
                else:
                    grid.append(spans)

        self.assertEqual(len(grid), 135)
        for node, label, limit in (
            ("vin", "VIN, 3.3 V PMOS | 3.63 V", 3.63),
            ("drv", "VR, 3.3 V and 6 V PMOS | 3.63 V and 6.0 V", 3.63),
            ("out", "NW1 and NW2, 6 V pump PMOS | 6.0 V", 6.0),
        ):
            reverse = max(0.0, max(spans[node, "0"][1] for spans in grid))
            forward = max(0.0, -min(spans[node, "0"][0] for spans in grid))
            self.assertLessEqual(reverse, limit)
            self.assertLessEqual(forward, 0.30)
            self.assertIn(f"| {label} | {reverse:.5f} | {forward:.5f} |", spec)
        self.assertIn("| Ground, PNP bases | 3.63 V | 0.00000 | 0.00000 |", spec)
        self.assertEqual(len(pilots), 6)
        self.assertIn(f"{max(pilots):.5f} V reverse", spec)
        self.assertEqual(len(open_shunt), 1)
        self.assertGreater(open_shunt[0], 6.0)
        self.assertIn(f"{open_shunt[0]:.5f} V", spec)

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

    def test_s8_discharge_fixture_peak_survives_independent_refinements(self):
        convergence = load_script(ART.parent / "convergence.py")
        peaks = {}
        with zipfile.ZipFile(ART / "release-voltage-tolerance.zip") as bundle:
            provenance = json.loads(bundle.read("provenance.json"))
            self.assertEqual((provenance["pdk_revision"], provenance["model_sha256"]), (pdk_pin(), MODEL_SHA))
            for run in provenance["runs"]:
                deck = bundle.read(run["id"] + "/bench.cir")
                log = bundle.read(run["id"] + "/ngspice.log")
                self.assertEqual(hashlib.sha256(deck).hexdigest(), run["deck_sha256"])
                self.assertEqual(hashlib.sha256(log).hexdigest(), run["log_sha256"])
                base, _ = convergence["cold_deck"](convergence["S8_POINT"], True, run["step_ns"])
                circuit = re.sub(r" reltol=\S+ vntol=\S+", "", deck.decode().split(".control")[0])
                self.assertEqual(circuit, base.split(".control")[0])
                if run["status"] != "complete":
                    self.assertNotIn("release_peak_v", run)
                    continue
                m = read_measurements(log.decode(), {"end_time", "release_peak_v"})
                self.assertEqual(m, {"end_time": 24e-6, "release_peak_v": run["release_peak_v"]})
                peaks[run["step_ns"], run["reltol"]] = m["release_peak_v"]
        fine = peaks[0.05, 1e-4]
        changes = [abs(fine - peaks[0.1, 1e-4]), abs(peaks[0.1, 1e-4] - peaks[0.1, 5e-4])]
        resolution = max(*changes, 1e-7 + 1e-4 * 5.5)
        self.assertGreater(min(peaks.values()) - 5.5, resolution)
        spec = (ROOT / "spec/0001-target-spec.md").read_text()
        self.assertIn(f"{fine:.5f} V", spec)

    def test_baseline_release_coverage_and_pulse_input_energy(self):
        spec = (ROOT / "spec/0001-target-spec.md").read_text()
        host = rows("host-pulses")
        release_points = {r["point"] for r in rows("cold-start") + host}
        self.assertEqual(len(release_points), 5)
        self.assertIn("1 ns releases at five distinct baseline corners", spec)
        for row in host:
            measurements = row["measurements"]
            ripple_mv = (measurements["pulse1_vmax"] - measurements["pulse1_vmin"]) * 1000
            self.assertGreater(ripple_mv, 100)
            self.assertIn(f"{ripple_mv:.2f} mV", spec)
            energy_uj = [measurements[f"pulse{us}_pin_w"] * us for us in (1, 10, 100)]
            self.assertIn("/".join(f"{e:.3f}" for e in energy_uj) + " µJ", spec)

    def test_selected_pump_interface_and_stress_evidence(self):
        spec = (ROOT / "spec/0001-target-spec.md").read_text()
        comparison = json.loads((ROOT / "sim/topology-compare/records/comparison-regraded.json").read_bytes())
        selected = {r["id"]: r for r in comparison["records"] if r["candidate"] == "cross_coupled"}
        shunt = [r for r in selected.values() if r["variant"] == "shunt"]
        self.assertEqual(len(shunt), 5)
        dwell = [r["derived"]["preload_in_band_us"] for r in shunt]
        self.assertIn(f"{min(dwell):.6f}–{max(dwell):.6f} µs", spec)
        for r in shunt:
            self.assertIsNone(r["derived"]["checks"]["s4_entry_and_hold"])
            self.assertAlmostEqual(r["derived"]["flat_top_us"], 9.999)
            self.assertIn(f"{r['derived']['flat_top_us']:.3f} µs flat top", spec)
        self.assertTrue(all(r["derived"]["s6_pass"] is False for r in shunt))
        max_bias = max(r["mos_v"]["06v0"]["db_forward"][0] for r in shunt)
        low_line = selected["cross_coupled-low_line"]["measurements"]
        nom_idle = selected["cross_coupled-nominal"]["measurements"]["idle_input_a"]
        nom_standby = selected["cross_coupled-nominal-en_low"]["measurements"]["standby_input_a"]
        for figure in [f"{max_bias:.5f} V", f"{low_line['hold_min']:.5f} V",
                       f"−{abs(low_line['hold_pgood_min']):.5f} V",
                       f"{nom_idle * 1000:.3f} mA", f"{nom_standby * 1000:.3f} mA"]:
            self.assertIn(figure, spec)

    def test_startup_grade_checks_initial_pgood_before_a_valid_rising_trip(self):
        for suite, uid, check in (("topology-compare", "cross_coupled-nominal", "pgood_low_until_4v5"),
                                  ("hv-variant", "hv-nominal-i0p25", "pgood_low_until_8v")):
            compare = load_script(ROOT / "sim" / suite / "compare.py")
            row = next(r for r in json.loads(compare["RECORD"].read_bytes())["records"] if r["id"] == uid)
            archive = compare["LOGS"] / row.get("log_file", f"{uid}.log.gz")
            log = gzip.decompress(archive.read_bytes()).decode()
            self.assertGreater(row["measurements"]["vout_at_pgood"], compare["BAND"][0])
            for reading, expected in (("pgood 0", True), ("pgood 3.3", False),
                                      ("pgood 1.5", None), ("pgood NaN", None), ("other_node 0", None)):
                with self.subTest(suite=suite, reading=reading):
                    changed, count = re.subn(r"(?m)^pgood[ \t]+\S+$", reading, log)
                    self.assertEqual(count, 1)
                    # A similarly named row outside the initial solution is not startup evidence.
                    replay = compare["record_from_log"](uid, changed + "\npgood 0\n", deck_sha256=row["deck_sha256"])
                    self.assertIs(replay["derived"]["checks"][check], expected)

    def test_selected_low_line_one_us_replays_the_reported_s5_failure(self):
        suite = ROOT / "sim/topology-compare"
        record = json.loads((suite / "records/low-line-one-us.json").read_bytes())
        log = gzip.decompress((suite / "records/low-line-one-us.log.gz").read_bytes())
        compare = load_script(suite / "compare.py")
        self.assertEqual(record["log_sha256"], hashlib.sha256(log).hexdigest())
        self.assertEqual(record["design_sha256"], compare["digest"](compare["DESIGN_NETLIST"]))
        self.assertEqual((record["pdk_revision"], record["model_sha256"]), (pdk_pin(), MODEL_SHA))
        self.assertEqual(record["unit"], "cross_coupled-low_line")
        self.assertEqual(record["timeline"]["settle_window_s"], [2.001e-6, 3.001e-6])
        replay = compare["record_from_log"](record["unit"], log.decode(), record["timeline"],
                                            deck_sha256=record["deck_sha256"])
        self.assertEqual(record["point"], replay["point"])
        for name, value in record["measurements"].items():
            self.assertEqual(value, replay["measurements"][name])
        self.assertIs(record["s5_ripple_pass"], False)
        self.assertIs(replay["derived"]["checks"]["s5_ripple"], False)
        ripple_mv = replay["derived"]["s5_ripple_pp_v"] * 1000
        self.assertIn(f"{ripple_mv:.3f} mV p-p", (ROOT / "spec/0001-target-spec.md").read_text())

    def test_selected_nominal_event_energy(self):
        suite = ROOT / "sim/topology-compare"
        record = json.loads((suite / "records/nominal-pulse-energy.json").read_bytes())
        log = gzip.decompress((suite / "records/nominal-pulse-energy.log.gz").read_bytes())
        deck = load_script(suite / "pulse_energy.py")["deck"](archived=True)
        for data, key in [(log, "log_sha256"), (deck.encode(), "deck_sha256"),
                          ((ROOT / "design/charge_pump.spice").read_bytes(), "design_sha256")]:
            self.assertEqual(hashlib.sha256(data).hexdigest(), record[key])
        m = read_measurements(log.decode(), record["measurements"].keys())
        self.assertEqual(m, record["measurements"])
        self.assertEqual(m["end_time"], 24e-6)
        total = m["pre_input_j"] + m["pulse_input_j"] + m["post_input_j"]
        self.assertAlmostEqual(total / m["event_input_j"], 1, places=5)
        spec = (ROOT / "spec/0001-target-spec.md").read_text()
        for key in ("event_input_j", "flat_input_j", "flat_output_j"):
            self.assertIn(f"{m[key] * 1e6:.5f} µJ", spec)
        self.assertIn(f"{100 * m['flat_output_j'] / m['flat_input_j']:.2f}%", spec)

    def test_nominal_settled_and_full_pulse_energy_windows(self):
        suite = ROOT / "sim/topology-compare"
        with zipfile.ZipFile(suite / "records/nominal-pulse-energy-windows.zip") as bundle:
            deck, log = bundle.read("bench.cir"), bundle.read("ngspice.log")
            provenance = json.loads(bundle.read("provenance.json"))
        self.assertEqual(deck.decode(), load_script(suite / "pulse_energy.py")["deck"]())
        for data, key in ((deck, "deck_sha256"), (log, "log_sha256"),
                          ((ROOT / "design/charge_pump.spice").read_bytes(), "design_sha256")):
            self.assertEqual(hashlib.sha256(data).hexdigest(), provenance[key])
        self.assertEqual((provenance["pdk_revision"], provenance["model_sha256"]), (pdk_pin(), MODEL_SHA))
        m = read_measurements(log.decode(), {"end_time", "flat_input_j", "flat_output_j",
                                            "settled_input_j", "settled_output_j"})
        self.assertEqual(m, provenance["measurements"])
        self.assertEqual(m["end_time"], 24e-6)
        spec = (ROOT / "spec/0001-target-spec.md").read_text()
        for window in ("flat", "settled"):
            e_in, e_out = m[window + "_input_j"], m[window + "_output_j"]
            self.assertIn(f"{100 * e_out / e_in:.2f}%", spec)
            for energy in (e_in, e_out):
                self.assertIn(f"{energy * 1e6:.5f} µJ", spec)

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
