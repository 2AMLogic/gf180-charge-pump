"""The 9.5 V set-point study (issue #369): its two patches, the nine screened corners, the deck plan, the
first-order area table, and every archived probe and fleet log against the committed manifest and record."""

import gzip
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "sim"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(SIM))
from sim.tests.support import PRIOR, load, sha256_hex  # noqa: E402

with patch.dict(sys.modules), patch.object(sys, "path", list(sys.path)):
    for stem in ("hv_compare", "set_point_bench"):
        sys.modules.pop(stem, None)
    bench = load("set_point_bench", SIM / "hv-variant/experiments/set-point-9v5/bench.py", register=True)
compare = bench.compare


STUDY = bench.HERE
DESIGN = ROOT / "design"
COMMITTED = PRIOR / "charge_pump_hv.spice"
RECORD = ROOT / "design/topology-selection-hv.md"
SPEC = ROOT / "spec/0004-hv-stress-screen-corners.md"
SENTINELS = ("nominal", "low_line", "release", "high_cold", "high_hot")
ADDED = ("ff_25c", "ff_125c", "fs_m40c", "sf_m40c")
#: The lines each candidate changes or adds against the committed netlist, and the committed lines it replaces.
MIM = "cap_mim_2f0_m4m5_noshield c_length=40u c_width=40u m="
SET_POINT = "xhi vout fb vss hpoly2 units=70 first_fraction={35/70}"
CANDIDATE_LINES = {
    "ratio": ("xtop vr fb vss hpoly units=15", "xhi vout fb vss hpoly units=36", SET_POINT),
    "s4": ("xp7 c3a c2a v2 v3 p10 w=40u", "xp8 c3b c2b v2 v3 p10 w=40u", "xp9 c3a c3b v3 v3 p10 w=40u",
           "xp10 c3b c3a v3 v3 p10 w=40u",
           f"xv3a v3 v3m {MIM}4", f"xv3b v3m vss {MIM}4", "xrv3a v3 v3m vss hpoly units=2200",
           "xrv3b v3m vss vss hpoly units=2200",
           "xp11 c4a c3a v3 vout p10 w=40u", "xp12 c4b c3b v3 vout p10 w=40u",
           "xp13 c4a c4b vout vout p10 w=40u", "xp14 c4b c4a vout vout p10 w=40u",
           f"xc4aa c4a c4am {MIM}8", f"xc4ab c4am clka {MIM}8", "xrc4aa c4a c4am vss hpoly units=2200",
           "xrc4ab c4am clka vss hpoly units=2200",
           f"xc4ba c4b c4bm {MIM}8", f"xc4bb c4bm clkb {MIM}8", "xrc4ba c4b c4bm vss hpoly units=2200",
           "xrc4bb c4bm clkb vss hpoly units=2200", SET_POINT),
}
FORMER_LINES = {
    "ratio": ("xtop vr fb vss hpoly units=14", "xhi vout fb vss hpoly units=35",
              "xhi vout fb vss hpoly2 units=62 first_fraction={32/62}"),
    "s4": ("xp7 c3a c2a v2 vout p10 w=40u", "xp8 c3b c2b v2 vout p10 w=40u", "xp9 c3a c3b vout vout p10 w=40u",
           "xp10 c3b c3a vout vout p10 w=40u", "xhi vout fb vss hpoly2 units=62 first_fraction={32/62}"),
}


def committed():
    return COMMITTED.read_text().splitlines()


def probe_manifests():
    """Every archived local probe set: its timeline kind and the manifest ``check`` replays it from."""
    return {kind: json.loads(path.read_text()) for kind, path in bench.PROBES.items() if path.exists()}


class SetPointStudy(unittest.TestCase):
    def test_the_patches_reproduce_the_candidate_netlists_and_the_design_is_unpatched(self):
        bench.check_patches()
        for family, lines in CANDIDATE_LINES.items():
            text = bench.netlist(family)
            for line in lines:
                self.assertEqual(text.count(line), 1, (family, line))
            for line in FORMER_LINES[family]:
                self.assertNotIn(line, text.splitlines(), (family, line))
        self.assertNotIn(bench.compare.SHUNT2_LINE, bench.netlist("base").splitlines())
        self.assertIn(bench.compare.SHUNT2_LINE, committed())

    def test_a_drifting_patch_or_netlist_is_refused(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(bench, "NETLISTS", dict(bench.NETLISTS)):
            path = Path(temp) / "stage4.spice"
            path.write_bytes(bench.NETLISTS["s4"].read_bytes() + b"* drift\n")
            bench.NETLISTS["s4"] = path
            with self.assertRaises(ValueError):
                bench.check_patches()

    def test_the_two_candidates_change_what_their_patches_say_and_nothing_else(self):
        former = committed()
        for family, netlist in bench.NETLISTS.items():
            changed = [line for line in netlist.read_text().splitlines()
                       if line not in former and not line.startswith("*")]
            self.assertEqual(sorted(changed), sorted(CANDIDATE_LINES[family]), family)

    def test_the_nine_corners_are_the_sentinels_and_the_four_of_spec_0004(self):
        self.assertEqual(tuple(bench.CORNERS), SENTINELS + ADDED)
        table = {match[0]: match[1:] for match in re.findall(
            r"^\| `([a-z0-9_]+)` \| (\w+) \| (\w+) \| (\w+) \| (\w+) \| [^|]+ \| ([0-9.]+) V \|$",
            SPEC.read_text(), re.MULTILINE)}
        self.assertEqual(sorted(table), sorted(ADDED))
        for name in ADDED:
            mos, mim, res, bjt, vin = table[name]
            point = bench.CORNERS[name]
            self.assertEqual((point.mos, point.mim, point.res, point.bjt, point.vin), (mos, mim, res, bjt, float(vin)))
        self.assertEqual(bench.CORNERS["ff_25c"].temp, 25)
        self.assertEqual({bench.CORNERS[name].temp for name in ("ff_125c", "fs_m40c", "sf_m40c")}, {125, -40, -40})
        for name, values in compare.SENTINELS.items():
            self.assertEqual(bench.CORNERS[name].key(), compare.Point(*values).key())

    def test_the_plan_is_nine_corners_at_10_ua_and_the_fourth_stage_also_at_zero_load(self):
        units = list(bench.unit_ids())
        self.assertEqual(len(units), 36)
        self.assertEqual(len({uid for uid, *_ in units}), 36)
        self.assertEqual(bench.PLANS, (("base", 1e-5), ("ratio", 1e-5), ("s4", 1e-5), ("s4", 0.0)))
        for family, load in bench.PLANS:
            corners = [corner for _, f, corner, amps in units if f == family and amps == load]
            self.assertEqual(corners, list(bench.CORNERS))
        self.assertEqual(bench.parse_unit("s4-sf_m40c-i0"), ("s4", "sf_m40c", 0.0))
        with self.assertRaises(ValueError):
            bench.parse_unit("base-nominal-i0")

    def test_every_deck_is_its_own_netlist_with_the_full_screen_and_the_committed_timeline(self):
        units = list(bench.unit_ids())
        for uid, family, corner, load in units:
            deck, pairs, required, optional = bench.build_deck(family, corner, load)
            self.assertEqual(deck.splitlines()[0], f"* HV variant: {family} {bench.load_tag(load)} "
                                                  f"{bench.CORNERS[corner].key()}")
            self.assertNotIn('.include "charge_pump_hv.spice"', deck)
            self.assertIn(f"vinput vdd 0 {bench.CORNERS[corner].vin:g}", deck)
            self.assertIn("xdut vdd 0 en out pgood charge_pump_hv", deck)
            self.assertEqual("iload out 0 0" in deck, load == 0.0)
            self.assertEqual("iload out 0 pwl(0 0 1e-05 0 1.0001e-05 1e-05 2e-05 1e-05 2.0001e-05 0)" in deck,
                             load == 1e-5)
            self.assertIn("tran 0.2n 2.4e-05 0 0.2n", deck)
            for key in ("settled_min", "settled_max", "all_max", "release_max", "hold_min", "hold_pgood_min",
                        "ref_v", "t_rise_9v5", "idle_v1_min", "settled_v2_max", "post_input_a"):
                self.assertIn(f"meas tran {key} ", deck, (uid, key))
            self.assertEqual(pairs.keys & set(required), pairs.keys)
            self.assertEqual(len(pairs.keys), 2 * len(pairs.pairs))
            self.assertEqual("v(xdut.v3)" in deck, family == "s4", uid)
            self.assertIn("from=1.8e-05 to=2e-05", deck)
        base = bench.build_deck("base", "nominal", 1e-5)[0]
        self.assertNotIn(compare.SHUNT2_LINE, base)
        self.assertIn(compare.SHUNT2_LINE, bench.build_deck("s4", "nominal", 1e-5)[0])

    def test_the_area_table_is_the_first_order_model_s(self):
        table = bench.area_table()
        self.assertEqual(tuple(table), ("committed", "base", "ratio", "s4"))
        baseline_area = compare.area(COMMITTED.read_text())
        self.assertEqual(table["committed"], {k: baseline_area[k] for k in bench.AREA_KEYS})
        self.assertEqual(table["committed"]["pump_total_mm2"], 0.510685)
        self.assertEqual(table["committed"]["mim_units"], 149.0)
        self.assertEqual(table["base"]["mim_units"], 148.0)
        self.assertEqual(table["ratio"]["poly_squares"] - table["committed"]["poly_squares"], 10.0)
        self.assertEqual(table["s4"]["mim_units"] - table["committed"]["mim_units"], 40.0)
        self.assertEqual(table["s4"]["mos_width_um"]["pfet_10v0_asym"] - table["committed"]["mos_width_um"]["pfet_10v0_asym"], 1280.0)
        self.assertGreater(table["s4"]["pump_total_mm2"], table["committed"]["pump_total_mm2"])
        for row in table.values():
            self.assertAlmostEqual(row["pump_total_mm2"], row["active_block_mm2"] + row["mim_coupon_mm2"], places=6)

    def test_a_row_is_scored_against_the_unchanged_bounds(self):
        self.assertEqual(bench.CEILING_V, 9.5)
        self.assertEqual(bench.DRAIN_V, 10.0)
        self.assertEqual(bench.FLOOR_V, 9.5)
        self.assertEqual(compare.S6_BOUNDS["10v0_asym_drain"], 10.0)
        self.assertEqual(compare.S6_BOUNDS["forward"], 0.30)

    def test_cli_check(self):
        subprocess.run([sys.executable, str(bench.HERE / "bench.py"), "check"],
                       cwd=ROOT, check=True)

    def test_archived_probes_and_fleet_logs_replay(self):
        data = bench.check()
        manifests = probe_manifests()
        self.assertEqual(sorted(data["probes"]),
                         sorted(f"{uid}@{kind}" for kind, manifest in manifests.items() for uid in manifest))
        for kind, manifest in manifests.items():
            for uid, entry in manifest.items():
                row = entry["row"]
                self.assertEqual((row["id"], row["deck_sha256"]), (uid, entry["deck_sha256"]))
                self.assertEqual(entry["timeline"], kind)
                self.assertIn(row["family"], ("base", "ratio", "s4"))
                self.assertEqual(row["derived"]["holds_9v5"], row["measurements"]["settled_min"] >= 9.5)
                self.assertTrue(gzip.decompress((bench.PROBE_LOGS[kind] / f"{uid}.log.gz").read_bytes()))
                if kind == "full":
                    self.assertEqual(entry["deck_sha256"],
                                     sha256_hex(bench.build_deck(*bench.parse_unit(uid))[0].encode()))
        self.assertEqual(len(data["records"]), 36)
        self.assertEqual([row["id"] for row in data["records"]], [uid for uid, *_ in bench.unit_ids()])

    def test_a_tampered_probe_log_or_deck_is_refused(self):
        for kind, manifest in probe_manifests().items():
            manifest_text = bench.PROBES[kind].read_text()
            uid = next(iter(json.loads(manifest_text)))
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as temp, \
                    patch.object(bench, "PROBES", {kind: Path(temp) / "probes.json"}), \
                    patch.object(bench, "PROBE_LOGS", {kind: Path(temp)}):
                (Path(temp) / "probes.json").write_text(manifest_text)
                for name in (f"{uid}.log.gz", f"{uid}.cir.gz"):
                    bench.archived(Path(temp) / name, "tampered\n")
                with self.assertRaises(ValueError):
                    bench.check_probes()

    def test_collect_archives_a_complete_fleet_run_and_replays_a_partial_one(self):
        def fake_row(unit_id, log, timeline=None, step_ns=bench.STEP_NS):
            family, corner, load = bench.parse_unit(unit_id)
            deck, pairs, required, optional = bench.build_deck(family, corner, load, timeline, step_ns)
            measurements = {key: 0.5 for key in required}
            measurements.update({key: None for key in optional})
            measurements.update(end_time=2.4e-05, settled_min=9.6, settled_max=9.7, all_max=9.8, release_max=9.8,
                                idle_min=9.6, idle_max=9.7, ref_v=1.2, idle_input_a=-0.02, loaded_input_a=-0.02,
                                post_input_a=-0.02, twenty_clka=5e-08)
            for key in ("settled_v1_min", "settled_v1_max", "settled_v2_min", "settled_v2_max", "settled_v3_min",
                        "settled_v3_max"):
                measurements[key] = 5.0
            return bench.make_row(unit_id, measurements, pairs, timeline or bench.compare.FULL_TIMELINE, load,
                                 sha256_hex(deck.encode()))

        def fleet_run(directory, ids):
            directory.mkdir(parents=True)
            report = {"mode": "decks", "backend": "batch", "units": [],
                      "environment": {"engine_version": 47, "remote": {"provider": "aws-batch-fleet",
                                                                        "job_id": "klt-sim-test",
                                                                        "instance_type": "c7i.4xlarge"}}}
            for uid in ids:
                unit = directory / uid
                unit.mkdir()
                deck = bench.build_deck(*bench.parse_unit(uid))[0]
                (unit / f"{uid}.cir").write_text(deck)
                (unit / "stdout.txt").write_text("log\n")
                (unit / "stderr.txt").write_text("")
                report["units"].append({"id": uid, "status": "pass", "stdout": f"{uid}/stdout.txt",
                                        "stderr": f"{uid}/stderr.txt", "engine_version": "47",
                                        "deck_sha256": sha256_hex(deck.encode())})
            (directory / "report.json").write_text(json.dumps(report))
            return directory

        with tempfile.TemporaryDirectory() as temp, patch.object(bench, "RECORD", Path(temp) / "results/record.json"), \
                patch.object(bench, "LOGS", Path(temp) / "results/logs"), \
                patch.object(bench, "record_from_log", fake_row):
            temp = Path(temp)
            first = fleet_run(temp / "run1", [uid for uid, *_ in bench.unit_ids()][:20])
            with self.assertRaises(SystemExit):
                bench.collect([first])
            second = fleet_run(temp / "run2", [uid for uid, *_ in bench.unit_ids()][20:])
            document = bench.collect([first, second])
            self.assertEqual([row["id"] for row in document["records"]], [uid for uid, *_ in bench.unit_ids()])
            self.assertTrue(all((bench.LOGS / f"{uid}.log.gz").exists() for uid, *_ in bench.unit_ids()))
            self.assertEqual(document["environment"]["engine"], "ngspice-47")
            self.assertEqual(set(document["summary"]["plans"]), {"base@i10u", "ratio@i10u", "s4@i10u", "s4@i0"})
            for plan in document["summary"]["plans"].values():
                self.assertEqual(len(plan["corners"]), 9)
                self.assertEqual(plan["holds_9v5_corners"], list(bench.CORNERS))
            # A retry of one deck replays the other 35 from the archive.
            third = fleet_run(temp / "run3", ["s4-nominal-i10u"])
            again = bench.collect([third])
            self.assertEqual([row["id"] for row in again["records"]], [uid for uid, *_ in bench.unit_ids()])
            with patch.object(bench, "record_from_log", fake_row), patch.object(bench, "check_probes", lambda: {}):
                bench.check()
            (bench.LOGS / "base-nominal-i10u.log.gz").write_bytes(b"tampered")
            with self.assertRaises(SystemExit):
                bench.collect([third])

    def test_the_clamp_window_is_first_order_from_the_committed_record(self):
        window = bench.clamp_window()
        self.assertEqual(window["committed_ratio"], 7.2)
        self.assertEqual(window["ratio_needed_sentinel"], "high_cold")
        self.assertEqual(window["ratio_allowed_sentinel"], "low_line")
        self.assertAlmostEqual(window["ratio_needed_min"], 8.150612, places=5)
        self.assertAlmostEqual(window["ratio_allowed_max"], 7.865821, places=5)
        self.assertGreater(window["ratio_needed_min"], window["ratio_allowed_max"])
        self.assertAlmostEqual(window["allowance_v"], 0.2946, places=4)
        self.assertAlmostEqual(bench.held_output(8.0, "high_cold"), 9.321448, places=5)
        self.assertAlmostEqual(bench.held_output(8.2, "low_line"), 10.06815, places=5)
        self.assertLess(bench.held_output(8.0, "high_cold"), 9.5)
        self.assertGreater(bench.held_output(8.2, "low_line"), 10.0)

    def test_the_design_record_quotes_the_study_s_area(self):
        table = bench.area_table()
        window = bench.clamp_window()
        text = RECORD.read_text()
        self.assertIn("issue #369", text)
        for figure in (f"{table['s4']['pump_total_mm2']:.6f}", f"{table['committed']['pump_total_mm2']:.6f}",
                       f"{window['ratio_needed_min']:.3f}", f"{window['ratio_allowed_max']:.3f}"):
            self.assertIn(figure, text)
        readme = (STUDY / "README.md").read_text()
        for family in ("committed", "base", "ratio", "s4"):
            self.assertIn(f"{table[family]['pump_total_mm2']:.6f}", readme)
        for kind, manifest in probe_manifests().items():
            for uid, entry in manifest.items():
                m = entry["row"]["measurements"]
                self.assertIn(f"{m['settled_min']:.5f}", readme, f"{uid}@{kind}")
                self.assertIn(f"{m['all_max']:.5f}", readme, f"{uid}@{kind}")


if __name__ == "__main__":
    unittest.main()
