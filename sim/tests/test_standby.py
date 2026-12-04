"""Check that the EN-low standby record cites the simulated circuit, its cut and its logs (#144)."""

import contextlib
import gzip
import io
import json
import math
import sys
import unittest
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ACTIVE = Path(__file__).resolve().parents[1] / "active-regulation"
sys.path.insert(0, str(ROOT))
from sim.tests.test_ngspice_screen import load_script  # noqa: E402

RECORD = ACTIVE / "records" / "standby.json"
LOGS = ACTIVE / "records" / "standby-logs"
COMPARISON = ACTIVE.parent / "topology-compare/records/comparison.json"
PROVENANCE = {"deck_sha256", "log_sha256", "fleet_engine_version"}
GATED_RAILS = {"vbg", "bgref", "bgdrv", "bgsh"}


def bench():
    return load_script(ACTIVE / "standby.py")


def record():
    return json.loads(RECORD.read_text())


def unit_log(point, step_ns, slug):
    with gzip.open(LOGS / f"standby-{slug(point, step_ns)}.log.gz", "rt") as log:
        return log.read()


def archived_recovery(row):
    """Translate the original recovery-window flags for comparison with current grades."""
    updated = row.copy()
    for label in ("recovery_a", "recovery_b"):
        updated[label] = dict(row[label], recovery_window_pass=row[label]["s4"], s4=None)
    return updated


class Standby(unittest.TestCase):
    def test_spec_and_readme_quote_the_record(self):
        """The headline figures of spec/0002 and the README section are the record's, at three significant digits."""
        report = record()
        rows = record()["records"]
        nominal = next(r for r in rows if r["point"] == "typical/typical/typical/typical/25C/3.3V")["measurements"]
        summary = report["summary"]
        split = summary["enabled_idle_split_nominal_a"]
        quoted = (
            f"{nominal['cold_standby_a'] * 1e9:.3g} nA", f"{summary['cold_standby_input_a']['max']['value'] * 1e9:.3g} nA",
            f"{summary['warm_standby_input_a']['max']['value'] * 1e9:.3g} nA",
            f"{nominal['enabled_idle_a'] * 1e3:.5g} mA",
            f"{split['bandgap'] * 1e6:.3g} µA", f"{split['driver_error_amplifier'] * 1e6:.3g} µA",
            f"{split['shunt_error_amplifier'] * 1e6:.3g} µA",
            f"{(split['bandgap'] + split['driver_error_amplifier'] + split['shunt_error_amplifier']) * 1e6:.3g} µA",
            f"{summary['all_out_max_v']['value']:.3f} V",
            summary["cold_standby_input_a"]["max"]["point"], summary["recovery_a_enter_s"]["max"]["point"],
            f"{report['area_delta']['demo_core_with_cut_mm2']:.6f} mm²",
        )
        spec = (ACTIVE.parents[1] / "spec/0002-en-low-standby.md").read_text()
        readme = (ACTIVE / "README.md").read_text()
        for figure in (*quoted, f"{summary['recovery_a_enter_s']['max']['value'] * 1e6:.3g} µs"):
            self.assertIn(figure, spec, figure)
        for figure in (quoted[0], quoted[1], quoted[3], quoted[8],
                       f"{summary['recovery_a_enter_s']['max']['value'] * 1e6:.2f} µs"):
            self.assertIn(figure, readme, figure)
        exceed, unlisted = summary["s6_exceedances"], summary["s6_unlisted_exceedances"]
        cut = [v for k, v in exceed.items() if k.split(":")[2].startswith(("xhdr.", "xdrv.xsw."))]
        worst_33 = max((v for k, v in exceed.items() if k.startswith("pfet_03v3:db:xsh.xerr.")),
                       key=lambda v: v["peak_v"])
        thin_oxide_0001 = json.loads(COMPARISON.read_text())["baseline"]["high_hot"]["thin_oxide_max_v"]
        pump_nm = exceed["nfet_06v0:db_forward:xn1.xm"], exceed["nfet_06v0:db_forward:xn2.xm"]
        pump_nm_corners = sum(1 for r in rows if any(e["instance"] in ("xn1.xm", "xn2.xm") and e["model"] == "nfet_06v0"
                                                    and e["metric"] == "db_forward" for e in r["exceedances"]))
        xhdr, xdrv = exceed["pfet_03v3:db:xhdr.xt"], exceed["pfet_03v3:ds:xdrv.xsw.xt"]
        move = {name: max(abs(m["delta"]) for entry in report["convergence"] for m in entry["metrics"] if m["name"] == name)
                for name in ("max_s6_ratio", "all_out_max_v", "cold_standby_a", "warm_standby_a")}
        s6_figures = (
            f"{max(v['peak_v'] for v in cut):.3f} V", f"{(max(v['peak_v'] for v in cut) - 3.63) * 1e3:.0f} mV",
            f"{worst_33['peak_v']:.2f} V", f"`{worst_33['corners']}` corners", f"{worst_33['peak_v']:.6f} V",
            f"`{len(exceed)}` exceedance classes, `{len(unlisted)}` of them",
            f"`{summary['s6_corners_without_unlisted_exceedance']}`",
            f"{unlisted['pfet_06v0:db_forward:xp1.xm']['peak_v']:.2f} V",
            f"`xp1.xm` in {unlisted['pfet_06v0:db_forward:xp1.xm']['corners']} of {summary['corners']} corners",
            (f"`xp2.xm` `{unlisted['pfet_06v0:db_forward:xp2.xm']['peak_v']:.3f} V` "
             f"in {unlisted['pfet_06v0:db_forward:xp2.xm']['corners']}"),
            f"`xring2.xp.xm` in {unlisted['pfet_06v0:db_forward:xring2.xp.xm']['corners']}",
            f"{unlisted['nfet_03v3:db_forward:xcompout.xn']['peak_v']:.2f} V",
            f"{unlisted['nfet_03v3:db_forward:xcompout.xn']['corners']} corners",
            f"0001's `{thin_oxide_0001:.5f} V`", f"`{(worst_33['peak_v'] - thin_oxide_0001) * 1e3:.0f} mV` worsening",
            f"in `{pump_nm_corners}` of {summary['corners']} corners (peak `{max(v['peak_v'] for v in pump_nm):.3f} V`)",
            f"`xhdr.xt`, {xhdr['corners']} corners", f"`xdrv.xsw.xt` `|Vds|` `{xdrv['peak_v']:.3f} V`, {xdrv['corners']} corners",
            f"largest S6 ratio by at most `{move['max_s6_ratio']:.4f}`",
            f"the VOUT peak by at most `{move['all_out_max_v'] * 1e3:.2f} mV`",
            f"the standby current by at most `{max(move['cold_standby_a'], move['warm_standby_a']) * 1e9:.4f} nA`",
        )
        for figure in s6_figures:
            self.assertIn(figure, spec, figure)
        for figure in (*s6_figures[:3], f"0001's {thin_oxide_0001:.5f} V class maximum"):
            self.assertIn(figure, readme, figure)
        for stale in ("`121` of 135", "3.651 V", "3.76 V", "xp2.xt`, 3.64875 V in 0001"):
            self.assertNotIn(stale, spec + readme, stale)
        self.assertIn("| [0002 — EN-low standby current](0002-en-low-standby.md) | proposed |",
                      (ACTIVE.parents[1] / "spec/README.md").read_text())
        self.assertNotIn("{{", spec)

    def test_cut_derives_from_the_pinned_parents_and_leaves_bodies_on_vin(self):
        b = bench()
        report = record()
        parent = json.loads((ACTIVE / "records/reverse-pnp/smoke.json").read_text())
        self.assertEqual(report["core_sha256"], parent["core_sha256"])
        self.assertEqual(report["regulator_sha256"], parent["regulator_sha256"])
        self.assertEqual(report["model_sha256"], parent["model_sha256"])
        regulators, circuit = b["gated"]("base")
        self.assertEqual(report["en_gate"]["regulator_edits"], [list(e) for e in b["REGULATOR_EDITS"]])
        self.assertEqual(report["en_gate"]["circuit_edits"], [list(e) for e in b["CIRCUIT_EDITS"]])
        self.assertEqual(report["en_gate"]["added"], list(b["ADDED"]))
        self.assertEqual(report["en_gate"]["sha256"], sha256((regulators + "\n" + circuit).encode()).hexdigest())
        self.assertNotIn("vbg", b["REGULATORS"].read_text())
        devices, _, _ = b["inventory"](regulators, circuit)
        switched = {name: (model, nets) for name, (model, nets) in devices.items() if nets[2] in GATED_RAILS}
        self.assertEqual(len(switched), 8)
        for name, (model, nets) in switched.items():
            self.assertEqual(model, "pfet_03v3", name)
            self.assertEqual(nets[3], "vin", f"{name} body must stay on VIN")
        for name in ("xinvn.xn", "xosc.xp", "xhdr.xt", "xdrv.xsw.xt", "xdrv.xpup.xt", "xbyp.xt"):
            self.assertIn(name, devices)

    def test_deck_prints_every_measurement_and_screen_pair_it_requires(self):
        b = bench()
        point = b["Point"]("ss", "ff", "ss", "ss", 125, 2.97)
        text, pairs, required, optional = b["deck"](point, "/models", variant="base")
        lines = text.split("\n.control\n")[1].splitlines()
        printed = {line.split()[1 if line.startswith("print") else 2] for line in lines
                   if line.startswith(("meas", "print")) and not line.startswith("print pair")}
        self.assertTrue(required - {"end_time"} <= printed | pairs.keys)
        self.assertFalse(required & {"recovery_a_enter_s", "recovery_b_enter_s"})
        self.assertEqual({"recovery_a_enter_s", "recovery_b_enter_s"}, optional)
        self.assertIn(f"trig v(en) val={point.vin / 2:.6g} rise=1 td=0.9u", text)
        self.assertIn("targ v(out) val=4.5 rise=1 td=0.9u", text)
        self.assertIn("iload out 0 0", text)
        self.assertIn("meas tran recovery_a_5us_min_v min v(out) from=6u to=11u", text)
        self.assertIn("meas tran recovery_b_5us_min_v min v(out) from=46u to=51u", text)
        plan = b["plan"]("base")
        self.assertEqual(len(plan), 140)
        self.assertEqual([u["step_ns"] for u in plan[:135]], [0.2] * 135)
        self.assertEqual(sorted(u["point"] for u in plan[135:]), sorted(p.key() for p in b["SENTINEL_POINTS"].values()))
        self.assertEqual(len({u["id"] for u in plan}), 140)

    def test_record_covers_the_grid_and_replays_its_logs(self):
        b = bench()
        report = record()
        self.assertEqual(report["ngspice"], json.loads((ACTIVE / "records/reverse-pnp/smoke.json").read_text())["ngspice"])
        self.assertEqual(report["step_ns"], 0.2)
        rows = report["records"]
        self.assertEqual([row["point"] for row in rows], [p.key() for p in b["points"]()])
        self.assertEqual(report["summary"]["corners"], 135)
        self.assertEqual(report["area_delta"], b["area_delta"]("base"))
        self.assertEqual(report["s6_bounds_v"], {**b["S6"], "pnp_reverse": 3.63})
        nominal = next(row for row in rows if row["point"] == b["NOMINAL"].key())
        point = b["NOMINAL"]
        _, pairs, required, optional = b["deck"](point, b["MODELS"], variant="base")
        replay = b["parse"](point, 0.2, pairs, required, optional, unit_log(point, 0.2, b["slug"]),
                            bounds=report["s6_bounds_v"])
        for key in PROVENANCE:
            self.assertIn(key, nominal)
            del nominal[key]
        self.assertEqual(archived_recovery(nominal), replay)
        text, *_ = b["deck"](point, b["MODELS"], variant="base")
        order = ["end_time", *[line.split()[2] for line in text.splitlines() if line.startswith("meas tran")]]
        self.assertEqual(list(nominal["measurements"]), order)
        for row in rows:
            self.assertEqual(list(row["measurements"]), list(nominal["measurements"]))
            self.assertIsNotNone(row["recovery_a"]["enter_s"], row["point"])
            self.assertIsNotNone(row["recovery_b"]["enter_s"], row["point"])
            for key in ("cold_standby_a", "warm_standby_a", "enabled_idle_a", "all_out_max_v"):
                self.assertTrue(math.isfinite(row["measurements"][key]), (row["point"], key))
        summary = report["summary"]
        self.assertEqual(summary["cold_standby_input_a"]["max"]["value"], max(r["measurements"]["cold_standby_a"] for r in rows))
        self.assertEqual(summary["recovery_a_s4_pass"], sum(1 for r in rows if r["recovery_a"]["s4"]))
        self.assertEqual(summary["s6_exceedances"]["nfet_06v0:db_forward:xn1.xm"]["corners"],
                         sum(1 for r in rows if any(e["instance"] == "xn1.xm" and e["model"] == "nfet_06v0"
                                                     and e["metric"] == "db_forward" for e in r["exceedances"])))
        self.assertEqual([r["point"] for r in report["refined_records"]],
                         [p.key() for p in b["SENTINEL_POINTS"].values() if p.key() in {r["point"] for r in report["refined_records"]}])
        self.assertTrue(all(r["step_ns"] == 0.1 for r in report["refined_records"]))
        for entry in report["convergence"]:
            self.assertEqual([m["name"] for m in entry["metrics"]],
                             ["max_s6_ratio", "all_out_max_v", "cold_standby_a", "warm_standby_a",
                              "recovery_a_peak_v", "recovery_b_peak_v"])
            for metric in entry["metrics"]:
                self.assertTrue(math.isfinite(metric["delta"]), (entry["point"], metric["name"]))

    def test_s8_is_open_within_the_solver_tolerance_of_the_ceiling(self):
        b = bench()
        row = json.loads(MEASURED.read_text())["records"][0]
        for peak, grade in ((5.49, True), (5.499, None), (5.5, None), (5.501, None), (5.51, False)):
            with self.subTest(peak=peak):
                m = dict(row["measurements"], all_out_max_v=peak)
                self.assertIs(b["verdict"](dict(row, measurements=m))["s8"], grade)

    def test_verdict_reads_s4_from_the_probes_and_splits_the_s6_exceedances(self):
        b = bench()
        row = {"measurements": {"recovery_a_enter_s": 2e-6, "recovery_b_enter_s": None,
                                "recovery_a_1us_min_v": 0.0, "recovery_a_1us_max_v": 5.0,
                                "recovery_a_5us_min_v": 4.9, "recovery_a_5us_max_v": 5.1,
                                "recovery_a_10us_min_v": 4.9, "recovery_a_10us_max_v": 5.1,
                                "recovery_b_1us_min_v": 0.0, "recovery_b_1us_max_v": 0.0,
                                "recovery_b_5us_min_v": 0.0, "recovery_b_5us_max_v": 0.0,
                                "recovery_b_10us_min_v": 0.0, "recovery_b_10us_max_v": 0.0,
                                "recovery_a_peak_v": 5.2, "recovery_b_peak_v": 0.0, "all_out_max_v": 5.2},
               "exceedances": [{"instance": "xn1.xm", "model": "nfet_06v0", "metric": "db_forward", "value_v": 0.8, "bound_v": 0.3},
                               {"instance": "xsh.xerr.xp2.xt", "model": "pfet_03v3", "metric": "db", "value_v": 3.65, "bound_v": 3.63},
                               {"instance": "xpand1.xm", "model": "pfet_06v0", "metric": "db_forward", "value_v": 0.4, "bound_v": 0.3}]}
        verdict = b["verdict"](row)
        self.assertEqual(verdict["recovery_a"]["in_band_from_probe_us"], [5.0, 10.0])
        self.assertTrue(verdict["recovery_a"]["recovery_window_pass"])
        self.assertIsNone(verdict["recovery_a"]["s4"])
        self.assertFalse(verdict["recovery_b"]["recovery_window_pass"])
        self.assertIsNone(verdict["recovery_b"]["s4"])
        self.assertTrue(verdict["s8"])
        self.assertEqual([e["instance"] for e in verdict["s6_listed_exceedances"]], ["xn1.xm", "xsh.xerr.xp2.xt"])
        self.assertEqual([e["instance"] for e in verdict["s6_unlisted_exceedances"]], ["xpand1.xm"])


MEASURED = ACTIVE / "records" / "standby-measured.json"
CLAMPED = ACTIVE / "records" / "standby-clamped.json"
EXCURSIONS = ("vbg", "drv_amp_out", "drv_pass_gate", "shunt_gate")


class GatedRailExcursions(unittest.TestCase):
    """The #155 records: the unchanged cut with min/max measured, and the containment attempt."""

    @classmethod
    def setUpClass(cls):
        cls.base = json.loads(RECORD.read_text())
        cls.measured = json.loads(MEASURED.read_text())
        cls.clamped = json.loads(CLAMPED.read_text())

    def test_base_record_is_untouched_evidence_and_the_measured_circuit_is_its_circuit(self):
        b = bench()
        self.assertEqual(self.measured["en_gate"]["sha256"], self.base["en_gate"]["sha256"])
        self.assertEqual(self.measured["summary"]["s6_exceedances"], self.base["summary"]["s6_exceedances"])
        for variant, report in (("measured", self.measured), ("clamped", self.clamped)):
            self.assertEqual(report["variant"], variant)
            self.assertEqual(report["supersedes"]["record"], "records/standby.json")
            self.assertTrue(report["supersedes"]["reason"])
            regulators, circuit = b["gated"](variant)
            self.assertEqual(report["en_gate"]["sha256"], sha256((regulators + "\n" + circuit).encode()).hexdigest())
            self.assertEqual(report["en_gate"]["regulator_edits"], [list(e) for e in b["regulator_edits"](variant)])
            self.assertEqual(report["en_gate"]["circuit_edits"], [list(e) for e in b["circuit_edits"](variant)])
            self.assertEqual(report["en_gate"]["added"], list(b["added"](variant)))
        self.assertNotEqual(self.clamped["en_gate"]["sha256"], self.base["en_gate"]["sha256"])
        regulators, circuit = b["gated"]("clamped")
        devices, _, _ = b["inventory"](regulators, circuit)
        self.assertEqual(devices["xdrv.xsw.xm"][0], "pfet_06v0")
        for name in ("xclp.xm", "xsh.xclg.xm"):
            self.assertEqual(devices[name][0], "nfet_06v0", name)
        self.assertNotIn("nfet_10v0_asym", regulators + circuit)

    def test_each_record_covers_the_grid_and_replays_a_log(self):
        b = bench()
        for variant, report, logs in (("measured", self.measured, ACTIVE / "records/standby-measured-logs"),
                                      ("clamped", self.clamped, ACTIVE / "records/standby-clamped-logs")):
            rows = report["records"]
            self.assertEqual([row["point"] for row in rows], [p.key() for p in b["points"]()])
            self.assertEqual(len(report["refined_records"]), 5)
            self.assertEqual(len(list(logs.glob("*.log.gz"))), 140)
            self.assertEqual(report["area_delta"], b["area_delta"](variant))
            point = b["NOMINAL"]
            _, pairs, required, optional = b["deck"](point, b["MODELS"], variant=variant)
            with gzip.open(logs / f"standby-{b['slug'](point, 0.2)}.log.gz", "rt") as log:
                replay = b["parse"](point, 0.2, pairs, required, optional, log.read(), bounds=report["s6_bounds_v"])
            row = dict(next(r for r in rows if r["point"] == point.key()))
            for key in PROVENANCE:
                del row[key]
            self.assertEqual(archived_recovery(row), replay)
            for edge in ("all", "up_a", "disable", "up_b"):
                for name in EXCURSIONS:
                    for op in ("min", "max"):
                        self.assertTrue(all(math.isfinite(r["measurements"][f"{edge}_{name}_{op}_v"]) for r in rows))
            for name in EXCURSIONS:
                got = report["summary"]["gated_rail_excursions"][name]
                self.assertEqual(got["all_min_v"]["value"], min(r["measurements"][f"all_{name}_min_v"] for r in rows))
                self.assertEqual(got["all_max_v"]["value"], max(r["measurements"][f"all_{name}_max_v"] for r in rows))

    def test_regraded_standby_archives_separate_recovery_from_s4_qualification(self):
        b = bench()
        for variant, report in (("base", self.base), ("measured", self.measured), ("clamped", self.clamped)):
            summary = b["summary"](report["records"], variant)
            for edge in ("recovery_a", "recovery_b"):
                self.assertEqual(summary[edge + "_window_pass"], report["summary"][edge + "_s4_pass"])
                self.assertEqual(summary[edge + "_s4_pass"], 0)

    def test_no_regression_against_s4_s8_and_the_2ua_standby(self):
        for report in (self.measured, self.clamped):
            summary = report["summary"]
            self.assertEqual((summary["recovery_a_s4_pass"], summary["recovery_b_s4_pass"], summary["s8_pass"]),
                             (135, 135, 135))
            self.assertLessEqual(summary["recovery_a_enter_s"]["max"]["value"], 10e-6)
            self.assertLessEqual(summary["recovery_b_enter_s"]["max"]["value"], 10e-6)
            self.assertLessEqual(summary["cold_standby_max_input_a"]["max"]["value"], 2e-6)
            self.assertLessEqual(summary["warm_standby_max_input_a"]["max"]["value"], 2e-6)
            self.assertLessEqual(summary["all_out_max_v"]["value"], 5.5)

    def test_defaults_select_the_unchanged_cut_not_the_unadopted_clamped_attempt(self):
        b = bench()
        self.assertEqual(b["gated"](), b["gated"]("measured"))
        self.assertEqual(b["gated"](), b["gated"]("base"))
        self.assertNotEqual(b["gated"](), b["gated"]("clamped"))
        self.assertEqual(b["area_delta"](), self.base["area_delta"])
        self.assertEqual(b["area_delta"](), self.measured["area_delta"])
        self.assertNotEqual(b["area_delta"](), self.clamped["area_delta"])
        point = b["NOMINAL"]
        self.assertEqual(b["deck"](point, b["MODELS"])[0], b["deck"](point, b["MODELS"], variant="measured")[0])
        for argv, expected in (
            (["area"], self.base["area_delta"]),
            (["area", "--variant", "base"], self.base["area_delta"]),
            (["area", "--variant", "measured"], self.measured["area_delta"]),
            (["area", "--variant", "clamped"], self.clamped["area_delta"]),
        ):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                b["main"](argv)
            self.assertEqual(json.loads(buf.getvalue()), expected, argv)

    def test_s6_is_reported_failed_and_the_spec_quotes_the_records(self):
        ms, cs = self.measured["summary"], self.clamped["summary"]
        mex, cex = ms["gated_rail_excursions"], cs["gated_rail_excursions"]
        # The mechanism: the cut's Vds is VIN less the rail undershoot; the shunt amp's is VIN less its output undershoot.
        self.assertAlmostEqual(3.63 - mex["vbg"]["all_min_v"]["value"],
                               ms["s6_exceedances"]["pfet_03v3:db:xhdr.xt"]["peak_v"], places=3)
        self.assertAlmostEqual(3.63 - mex["shunt_gate"]["all_min_v"]["value"],
                               ms["s6_exceedances"]["pfet_03v3:db:xsh.xerr.xp2.xt"]["peak_v"], places=3)
        self.assertGreaterEqual(mex["vbg"]["min_by_edge_v"]["disable"]["value"], 0)
        # The attempt is not a pass: S6 stays failed, and the record keeps the classes it moved.
        self.assertGreater(cs["s6_exceedances"]["pfet_03v3:db:xhdr.xt"]["peak_v"], 3.63)
        self.assertGreater(cs["s6_exceedances"]["pfet_03v3:db:xref.xp1.xt"]["peak_v"], 4.0)
        self.assertNotIn("pfet_03v3:db:xref.xp1.xt", ms["s6_exceedances"])
        self.assertNotIn("pfet_03v3:ds:xdrv.xsw.xt", cs["s6_exceedances"])
        self.assertEqual(cs["s6_corners_without_unlisted_exceedance"], 0)
        spec = (ACTIVE.parents[1] / "spec/0002-en-low-standby.md").read_text()
        readme = (ACTIVE / "README.md").read_text()
        x = lambda d, k: d["s6_exceedances"][k]
        figures = (
            f"{abs(mex['vbg']['all_min_v']['value']) * 1e3:.1f} mV", f"{abs(mex['shunt_gate']['all_min_v']['value']) * 1e3:.1f} mV",
            f"{3.63 - mex['vbg']['all_min_v']['value']:.4f} V", f"{3.63 - mex['shunt_gate']['all_min_v']['value']:.5f} V",
            f"{mex['drv_pass_gate']['all_max_v']['value']:.3f} V",
            f"{cex['vbg']['all_min_v']['value'] * 1e6:.1f} µV",
            f"{cex['shunt_gate']['all_min_v']['point']}",
            f"{x(cs, 'pfet_03v3:db:xsh.xerr.xp2.xt')['peak_v']:.4f} V", f"{x(cs, 'pfet_03v3:db:xref.xp1.xt')['peak_v']:.4f} V",
            f"{x(cs, 'pfet_03v3:db:xref.xp1.xt')['corners']}", f"{x(cs, 'pfet_03v3:db:xdrv.xerr.xp2.xt')['peak_v']:.4f} V",
            f"{x(cs, 'pfet_03v3:db:xdrv.xerr.xp1.xt')['peak_v']:.4f} V", f"{x(cs, 'pfet_03v3:db:xref.xctl.xp2.xt')['peak_v']:.4f} V",
            f"{x(cs, 'pfet_06v0:db_forward:xp1.xm')['peak_v']:.3f} V",
            f"{cs['recovery_a_enter_s']['max']['value'] * 1e6:.2f}", f"{cs['recovery_b_enter_s']['max']['value'] * 1e6:.2f}",
            f"{cs['cold_standby_input_a']['max']['value'] * 1e9:.1f}", f"{cs['all_out_max_v']['value']:.3f} V",
            f"{cs['all_out_max_v']['point']}",
            f"{self.clamped['area_delta']['demo_core_with_cut_mm2']:.6f} mm²", f"`{len(cs['s6_exceedances'])}` exceedance classes",
        )
        for figure in figures:
            self.assertIn(figure, spec, figure)
        for figure in (f"{abs(mex['vbg']['all_min_v']['value']) * 1e3:.1f} mV", f"{x(cs, 'pfet_03v3:db:xref.xp1.xt')['peak_v']:.3f} V",
                       f"{cs['recovery_a_enter_s']['max']['value'] * 1e6:.2f} µs"):
            self.assertIn(figure, readme, figure)
        self.assertIn("S6 is still failed", spec)
        self.assertNotIn("{{", spec)


if __name__ == "__main__":
    unittest.main()
