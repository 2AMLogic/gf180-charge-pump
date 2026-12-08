"""EN-low standby of the HV pump with the bias cut (issue #144): the patch, the decks, the record and the spec figures."""

import gzip
import json
import re
import shutil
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
from sim.tests.support import load, sha256_hex

bench = load("hv_standby", SIM / "hv-variant/standby.py", register=True)
compare = bench.compare
from harness.strict_json import no_duplicate_keys

DESIGN = ROOT / "design"
GENERATOR = DESIGN / "generate_netlist.py"
LANDED = DESIGN / "charge_pump_hv.spice"
GATED = SIM / "hv-variant/gated.spice"
PATCH = SIM / "hv-variant/gated.patch"
RECORD = SIM / "hv-variant/records/standby.json"
LOGS = SIM / "hv-variant/records/standby-logs"
SPEC = ROOT / "spec/0005-hv-standby.md"
#: The proposed gated standby bound of spec/0005, the HV8 row.
STANDBY_MAX_A = 2e-6
SENTINELS = tuple(compare.SENTINELS)
CUT_DEVICES = {"xdut.xeninv.xn", "xdut.xeninv.xp", "xdut.xbyp.xt", "xdut.xdel.xn", "xdut.xdel.xp",
               "xdut.xhdr.xt", "xdut.xdrv.xsw.xt", "xdut.xdrv.xpup.xt"}
PROVENANCE = {"fleet_engine_version", "log_sha256", "log_file"}
#: The lines of the landed netlist the cut replaces, in file order: every biased block's supply, the driver
#: regulator's amplifier and pass gate, and the top-level calls.
REPLACED = [
    "* an intermediate-node shunt and a 10 V-class output shunt).",
    ".subckt ota plus minus out vin vss params: tail=6",
    "xtail vin s vss poly units={tail}",
    ".subckt bandgap vin ref vss",
    "xctl small ptat err vin vss ota tail=10",
    "xpd gate err vin vin mp3 width=8u len=1u",
    "xp1 small gate vin vin mp3 width=8u len=2u",
    "xp2 ptat gate vin vin mp3 width=8u len=2u",
    "xp3 ref gate vin vin mp3 width=8u len=2u",
    ".subckt otan plus minus out vin vss params: tail=1.5",
    "xp1 m m vin vin mp3 width=60u len=1u",
    "xp2 out m vin vin mp3 width=60u len=1u",
    ".subckt regdriver vin ref vr vss",
    "xerr fb ref pg vin vss otan tail=1.25",
    "xerr fb ref gate vr vss otan tail=.8",
    "xerr fb ref gate vr vss otan tail=.8",
    "xref vdd ref vss bandgap",
    "xdrv vdd ref vr vss regdriver",
    "xosc en vr clka clkb vss oscillator",
]
ADDED = [
    "xsw pg en_n apg vin mp3 width=20u len=.6u",
    "xpup pg en vin vin mp3 width=40u len=.6u",
    "xeninv en en_n0 vdd vss inv3",
    "xrn en_n0 en_n vss poly units=470",
    "xbyp en_n en_n en_n0 vdd mp3 width=10u len=.6u",
    "xcn en_n vss cap_mim_2f0_m4m5_noshield c_length=40u c_width=40u m=2",
    "xdel en_n en_d vdd vss inv3 copies=5",
    "xhdr vbg en_n vdd vdd mp3 width=40u len=.28u copies=24",
    "xpdn vbg vss vss poly units=1000",
]


def record():
    return json.loads(RECORD.read_text(), object_pairs_hook=no_duplicate_keys)


def rows(data, variant, step_ns=None):
    return [r for r in data["records"] if r["variant"] == variant and (step_ns is None or r["step_ns"] == step_ns)]


def keys(group):
    return {(e["model"], e["metric"], e["instance"]) for e in group}


def planned_ids():
    ids = [f"cold-{s}" for s in SENTINELS]
    if "hold" in bench.PLANNED:
        ids += [f"hold-{s}" for s in SENTINELS]
    return ids + [f"cold-{s}-fine" for s in SENTINELS]


def figures(data):
    """The headline figures the spec record quotes, each at three significant digits."""
    s = data["summary"]
    quoted = [
        f"{s['cold_standby_a']['worst']['value'] * 1e9:.3g} nA",
        f"{s['cold_standby_a']['nominal'] * 1e9:.3g} nA",
        f"{s['recovery_cold_entry_us']['worst']['value']:.3g} µs",
        f"{s['recovery_peak_v']['cold']['worst']['value']:.3g} V",
        f"{data['area_delta']['delta']['pump_total_mm2']:.6f} mm²", f"{min(s['ungated_standby_a'].values()) * 1e3:.4f} mA",
        f"{max(s['ungated_standby_a'].values()) * 1e3:.4f} mA",
    ]
    if "hold" in bench.PLANNED:
        quoted += [f"{s['hold_standby_a']['worst']['value'] * 1e9:.3g} nA",
                   f"{s['recovery_hold_entry_us']['worst']['value']:.3g} µs", f"{s['discharge_us']['worst']['value']:.3g} µs"]
    return tuple(quoted)


class GeneratorPatch(unittest.TestCase):
    def test_the_patch_reproduces_the_gated_netlist_and_the_design_is_unpatched(self):
        with tempfile.TemporaryDirectory() as temp:
            self.assertEqual(bench.patched_netlist(temp), GATED.read_bytes())
            target = Path(temp) / "five.spice"
            subprocess.run([sys.executable, str(bench.patched_generator(temp)), "--output", str(target)], check=True)
            self.assertEqual(target.read_bytes(), (DESIGN / "charge_pump.spice").read_bytes())
        self.assertIsNone(bench.check_patch())
        self.assertNotIn("vbg", LANDED.read_text())
        self.assertIn("xhdr vbg en_n vdd vdd mp3 width=40u len=.28u copies=24", GATED.read_text())
        for flag in ((), ("--hv",)):
            result = subprocess.run([sys.executable, str(GENERATOR), *flag, "--check"], capture_output=True, text=True,
                                    check=False)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_a_drifting_patch_or_netlist_is_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            edited = Path(temp) / "gated.spice"
            edited.write_text(GATED.read_text() + "* edited\n")
            with patch.object(bench, "GATED", edited), self.assertRaisesRegex(ValueError, "does not write"):
                bench.check_patch()
        with tempfile.TemporaryDirectory() as temp:
            shutil.copytree(DESIGN, Path(temp) / "design", ignore=shutil.ignore_patterns("__pycache__"))
            (Path(temp) / "design" / "charge_pump_hv.spice").write_text(LANDED.read_text().replace("units=35", "units=36"))
            with patch.object(bench, "GENERATOR", Path(temp) / "design" / "generate_netlist.py"), \
                    self.assertRaisesRegex(ValueError, "no longer matches"):
                bench.check_patch()

    def test_the_gated_netlist_is_the_landed_one_plus_the_5v_cut(self):
        landed, gated = LANDED.read_text().splitlines(), GATED.read_text().splitlines()
        self.assertEqual([line for line in landed if line not in gated], REPLACED)
        fresh = [line for line in gated if line not in landed]
        self.assertEqual(fresh[-7:], ADDED[2:])
        self.assertTrue(set(ADDED[:2]) <= set(fresh))
        for line in (line for line in gated if line not in landed):
            self.assertNotIn("10v0", line)
            self.assertNotIn("0", line.split(), line)

    def test_interface_and_ground_pins(self):
        text = GATED.read_text()
        self.assertIn(".subckt charge_pump_hv vdd vss en vout pgood\n", text)
        self.assertIsNone(re.search(r"(?m)^\.(include|lib|control)\b", text))
        self.assertIsNone(re.search(r"(?m)^(vinput|ven|iload|vbref)\s", text))
        wrappers = {"n6", "p6", "n10", "p10", "mn3", "mp3", "n6reg"}
        for line in text.splitlines():
            tokens = line.split()
            if not tokens or tokens[0].startswith("*"):
                continue
            self.assertNotIn("0", tokens, line)
            if tokens[0] == ".subckt" and tokens[1] not in wrappers:
                self.assertIn("vss", tokens, line)


class Decks(unittest.TestCase):
    def test_every_unit_is_the_gated_netlist_with_the_full_screen(self):
        ids = [uid for uid, *_ in bench.unit_ids()]
        self.assertEqual((len(ids), len(set(ids))), (len(planned_ids()), len(planned_ids())))
        self.assertEqual(ids, planned_ids())
        self.assertEqual([bench.parse_unit(f"cold-{s}") for s in SENTINELS], [(s, "cold", 0.2) for s in SENTINELS])
        self.assertEqual([bench.parse_unit(f"cold-{s}-fine") for s in SENTINELS], [(s, "cold", 0.1) for s in SENTINELS])
        self.assertEqual("hold" in bench.PLANNED, "hold-nominal" in ids)
        if "hold" in bench.PLANNED:
            self.assertEqual(bench.parse_unit("hold-nominal"), ("nominal", "hold", 2))
        with self.assertRaises(ValueError):
            bench.parse_unit("cold-nominal-9")
        for uid, sentinel, variant, step_ns in bench.unit_ids():
            deck, pairs, required, optional = bench.build_deck(sentinel, variant, step_ns)
            point = compare.Point(*compare.SENTINELS[sentinel])
            self.assertIn('.include "gated.spice"', deck)
            self.assertIn(f'.lib "{compare.FLEET_MODELS}/{compare.HV_MODELS}" {point.mos}', deck)
            self.assertIn("xdut vdd 0 en out pgood charge_pump_hv\n", deck)
            self.assertEqual([l for l in deck.splitlines() if l.startswith("tran ")],
                             [f"tran {step_ns:g}n {bench.timeline_of(variant)['tstop_s']:g} 0 {step_ns:g}n"], uid)
            self.assertTrue({"end_time", "standby_a", "standby_max_a", "t_en_half", "peak_v", "all_out_max", "idle_a",
                             *pairs.keys} <= set(required), uid)
            expected = {"t_band", "rec_1us_min", "rec_1us_max", "rec_5us_min", "rec_5us_max", "rec_10us_min", "rec_10us_max"}
            self.assertEqual(set(optional), expected | ({"t_discharged"} if variant == "hold" else set()), uid)
            self.assertEqual(CUT_DEVICES, set(pairs.devices) & CUT_DEVICES)
            self.assertTrue(all(pairs.devices[name][0].endswith("03v3") for name in CUT_DEVICES))
            self.assertEqual(len(pairs.devices), 133)
            for _, net in bench.EXCURSION_NETS:
                self.assertIn(net, pairs.nodes)
            self.assertEqual(deck.count("save "), 1)

    def test_timelines_match_the_committed_en_low_and_disable_decks(self):
        cold = bench.build_deck("nominal", "cold", 0.2)[0]
        hold = bench.build_deck("nominal", "hold", 2)[0]
        committed_cold = compare.build_deck("nominal", "en_low", 0.0)[0]
        committed_hold = compare.build_deck("nominal", "disable", 0.0)[0]
        self.assertEqual(committed_cold.split("ven en 0 ")[1].splitlines()[0], cold.split("ven en 0 ")[1].splitlines()[0])
        # the same 2 ns EN ramps as the committed decks; the disable 10 us after EN, not 0.9 us
        self.assertEqual(committed_hold.split("ven en 0 pwl(0 0 ")[1].split(" 1e-06")[0],
                         hold.split("ven en 0 pwl(0 0 ")[1].split(" 1.1e-05")[0])
        self.assertIn("1.1e-05 3.3 1.1002e-05 0 0.000161002 0 0.000161004 3.3)", hold)
        self.assertIn("tran 2n 0.000181002", hold)
        for needle in ("from=0.000111002 to=0.000161002", "from=0.000141002 to=0.000161002", "RISE=2",
                       "WHEN v(out)=0.1 FALL=LAST TD=1.1002e-05"):
            self.assertIn(needle, hold)
        self.assertIn("from=5e-07 to=1e-05", cold)
        self.assertEqual(bench.COLD_TIMELINE["en_edge_s"], compare.EN_LOW_TIMELINE["en_edge_s"])
        self.assertEqual(bench.COLD_TIMELINE["tstop_s"], compare.EN_LOW_TIMELINE["tstop_s"])
        timeline = bench.HOLD_TIMELINE
        for edge in ("en_edge_s", "disable_edge_s", "reenable_edge_s"):
            self.assertAlmostEqual((timeline[edge][1] - timeline[edge][0]) * 1e9, 2.0)
        self.assertAlmostEqual((timeline["disable_edge_s"][0] - timeline["en_edge_s"][1]) * 1e6, 10.898)
        self.assertAlmostEqual((timeline["off_window_s"][0] - timeline["disable_edge_s"][1]) * 1e6, 100.0)
        self.assertAlmostEqual((timeline["off_window_s"][1] - timeline["disable_edge_s"][1]) * 1e6, 150.0)
        self.assertAlmostEqual((timeline["reenable_edge_s"][0] - timeline["disable_edge_s"][1]) * 1e6, 150.0)
        self.assertAlmostEqual((timeline["tstop_s"] - timeline["reenable_edge_s"][0]) * 1e6, 20.0)
        self.assertEqual(compare.DISABLE_TIMELINE["disable_edge_s"][0] * 1e6, 1.0)

    def test_exceedances_are_sorted_against_the_committed_ungated_decks(self):
        baseline = bench.ungated_exceedances()
        self.assertEqual((set(baseline["cold"]), set(baseline["hold"])), (set(SENTINELS), set(SENTINELS)))
        for variant in ("cold", "hold"):
            self.assertTrue(all(e[1] in compare.FORWARD_METRICS for s in SENTINELS for e in baseline[variant][s]))
        committed = json.loads(compare.RECORD.read_text(), object_pairs_hook=no_duplicate_keys)["records"]
        for variant, units in (("cold", ("en_low",)), ("hold", ("en_low", "disable"))):
            for row in committed:
                if row["variant"] in units:
                    self.assertLessEqual(keys(row["exceedances"]), baseline[variant][row["sentinel"]])
        ungated = [{"instance": "xdut.xn1.xm", "model": "nfet_06v0", "metric": "db_forward", "value_v": 0.5, "bound_v": 0.3}]
        for variant in ("cold", "hold"):
            self.assertEqual(bench.classify(ungated, "nominal", variant, baseline),
                             {"preexisting": ungated, "cut_device": [], "added": []})
        fresh = ungated + [{"instance": "xdut.xhdr.xt", "model": "pfet_03v3", "metric": "db", "value_v": 3.7, "bound_v": 3.63},
                           {"instance": "xdut.xp3.xm", "model": "pfet_10v0_asym", "metric": "gd", "value_v": 6.1, "bound_v": 6.0}]
        sorted_ = bench.classify(fresh, "nominal", "cold", baseline)
        self.assertEqual([e["instance"] for e in sorted_["cut_device"]], ["xdut.xhdr.xt"])
        self.assertEqual([e["instance"] for e in sorted_["added"]], ["xdut.xp3.xm"])
        self.assertEqual([e["instance"] for e in sorted_["preexisting"]], ["xdut.xn1.xm"])


class Record(unittest.TestCase):
    def test_record_binds_the_committed_inputs(self):
        data = record()
        self.assertEqual(data["inputs"], bench.collect_inputs())
        self.assertEqual(data["inputs"]["gated_netlist_sha256"], sha256_hex(GATED.read_bytes()))
        self.assertEqual(data["inputs"]["patch_sha256"], sha256_hex(PATCH.read_bytes()))
        self.assertEqual(data["inputs"]["landed_netlist_sha256"], sha256_hex(LANDED.read_bytes()))
        self.assertEqual(data["inputs"]["generator_sha256"], sha256_hex(GENERATOR.read_bytes()))
        self.assertEqual(data["inputs"]["model_sha256"], compare.ALL_MODEL_SHA)
        self.assertEqual(data["spec"]["s6_bounds_v"], compare.S6_BOUNDS)
        self.assertEqual(data["sentinels"], {k: compare.Point(*v).key() for k, v in compare.SENTINELS.items()})
        self.assertEqual(data["environment"]["pdk"]["revision"], compare.PDK_REV)
        self.assertEqual([r["id"] for r in data["records"]], [uid for uid, *_ in bench.unit_ids()])
        self.assertGreaterEqual(sum(r["passed"] for r in data["runs"]), len(planned_ids()))
        self.assertEqual({r["fleet_engine_version"] for r in data["records"]}, {47})

    def test_deck_hashes_match_the_renderer_and_the_stress_screen_covers_the_cut(self):
        for row in record()["records"]:
            sentinel, variant, step_ns = bench.parse_unit(row["id"])
            deck, pairs, *_ = bench.build_deck(sentinel, variant, step_ns)
            self.assertEqual(row["deck_sha256"], sha256_hex(deck.encode()), row["id"])
            self.assertEqual(row["point"], compare.Point(*compare.SENTINELS[sentinel]).key())
            self.assertEqual((row["sentinel"], row["variant"], row["step_ns"]), (sentinel, variant, step_ns))
            self.assertTrue(CUT_DEVICES <= set(pairs.devices))
            for family in compare.FAMILIES:
                self.assertEqual(set(row["mos_v"][family]), {"gs", "gd", "gb", "ds", "db", "sb", "db_forward", "sb_forward"})

    def test_committed_logs_replay_every_record(self):
        self.assertEqual(len(bench.check()["records"]), len(planned_ids()))
        for row in record()["records"]:
            with self.subTest(unit=row["id"]):
                with gzip.open(LOGS / row["log_file"], "rb") as log:
                    raw = log.read()
                self.assertEqual(row["log_sha256"], sha256_hex(raw))
                self.assertIn(b"ngspice-47", raw)
                replayed = bench.record_from_log(row["id"], raw.decode())
                self.assertEqual(replayed, {k: v for k, v in row.items() if k not in PROVENANCE})

    def test_a_tampered_log_is_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            logs = Path(temp) / "logs"
            shutil.copytree(LOGS, logs)
            row = record()["records"][0]
            with gzip.open(LOGS / row["log_file"], "rb") as log:
                raw = log.read()
            (logs / row["log_file"]).write_bytes(raw + b"\n")
            with patch.object(bench, "LOGS", logs), self.assertRaisesRegex(ValueError, "archived log differs"):
                bench.check()

    def test_standby_is_gated_at_every_sentinel_and_the_ungated_figure_is_quoted(self):
        data = record()
        s = data["summary"]
        committed = json.loads(compare.RECORD.read_text(), object_pairs_hook=no_duplicate_keys)["summary"]["en_low_by_corner"]
        self.assertEqual(s["ungated_standby_a"], {c: committed[c]["standby_input_a"] for c in SENTINELS})
        self.assertEqual(set(s["cold_standby_a"]["by_sentinel"]), set(SENTINELS))
        for row in rows(data, "cold"):
            self.assertLessEqual(row["measurements"]["standby_a"], STANDBY_MAX_A, row["id"])
            self.assertLessEqual(row["measurements"]["standby_max_a"], STANDBY_MAX_A, row["id"])
            self.assertEqual(row["measurements"]["standby_a"], s["cold_standby_a"]["by_sentinel"][row["sentinel"]])
            self.assertLess(row["measurements"]["standby_a"], committed[row["sentinel"]]["standby_input_a"] / 1000)
        for row in rows(data, "hold"):
            self.assertLessEqual(row["measurements"]["standby_a"], STANDBY_MAX_A, row["id"])
            self.assertLessEqual(row["measurements"]["standby_max_a"], STANDBY_MAX_A, row["id"])
            self.assertEqual(row["measurements"]["standby_a"], s["hold_standby_a"]["by_sentinel"][row["sentinel"]])
        self.assertEqual(min(s["ungated_standby_a"].values()) * 1e3, 0.395482)
        self.assertEqual(max(s["ungated_standby_a"].values()) * 1e3, 0.860023)

    def test_recovery_and_discharge_meet_hv4_and_hv8_at_every_sentinel(self):
        data = record()
        s = data["summary"]
        for row in rows(data, "cold"):
            self.assertTrue(row["derived"]["hv8"], row["id"])
            self.assertLessEqual(row["measurements"]["cold_out_max"], compare.OFF_MAX_V, row["id"])
        held = rows(data, "hold")
        for row in rows(data, "cold") + rows(data, "hold") + rows(data, "cold", 0.1):
            self.assertTrue(row["derived"]["hv4"], row["id"])
            self.assertTrue(row["derived"]["hv4_stay"], row["id"])
            self.assertLessEqual(row["derived"]["band_entry_us"], 10.0, row["id"])
            self.assertTrue(row["derived"]["ceiling"], row["id"])
            self.assertLessEqual(row["measurements"]["peak_v"], compare.BAND[1], row["id"])
        for row in held:
            self.assertTrue(row["derived"]["hv8"], row["id"])
            self.assertLess(row["derived"]["discharge_us"], 100.0, row["id"])
            self.assertLessEqual(row["measurements"]["hold_max"], compare.OFF_MAX_V, row["id"])
            self.assertGreaterEqual(row["measurements"]["pre_disable_v"], compare.BAND[0], row["id"])
        held = rows(data, "hold")
        self.assertEqual(s["hv4_pass"], {"cold": 5, "hold": len(held), "fine": 5, "of": 5})
        self.assertEqual(s["hv4_stay_pass"], {"cold": 5, "hold": len(held)})
        self.assertEqual((s["hv8_cold_pass"], s["hv8_hold_pass"], s["ceiling_pass"]), (5, len(held), len(planned_ids())))
        self.assertEqual(s["recovery_cold_entry_us"]["worst"]["value"], max(r["derived"]["band_entry_us"] for r in rows(data, "cold")))
        self.assertEqual(len(s["convergence"]), 5)
        if held:
            self.assertEqual(s["discharge_us"]["worst"]["value"], max(r["derived"]["discharge_us"] for r in held))
        for entry in s["convergence"]:
            self.assertEqual(entry["steps_ns"], [0.2, 0.1])
            delta = next(x for x in entry["metrics"] if x["name"] == "standby_a")["delta"]
            self.assertLess(abs(delta), 1e-9)

    def test_every_exceedance_is_sorted_and_none_is_waived(self):
        data = record()
        s = data["summary"]
        names = ("preexisting", "cut_device", "added")
        for row in data["records"]:
            groups = {n: keys(row[f"{n}_exceedances"]) for n in names}
            self.assertEqual(set.union(*groups.values()), keys(row["exceedances"]), row["id"])
            self.assertEqual(sum(len(g) for g in groups.values()), len(row["exceedances"]), row["id"])
            self.assertFalse(groups["preexisting"] & groups["cut_device"], row["id"])
            self.assertTrue(all(not i.startswith(bench.CUT_PREFIXES) for _, _, i in groups["added"]), row["id"])
            self.assertEqual(row["exceedance_classes"], {n: len(row[f"{n}_exceedances"]) for n in names})
            reverse = [e for e in row["cut_device_exceedances"] + row["added_exceedances"]
                       if e["metric"] not in compare.FORWARD_METRICS]
            self.assertEqual(row["derived"]["reverse_added"], reverse, row["id"])
            self.assertEqual(row["derived"]["reverse_pass"], not reverse)
        for name in names:
            tally = {}
            for row in data["records"]:
                for e in row[f"{name}_exceedances"]:
                    key = f"{e['model']}:{e['metric']}:{e['instance']}"
                    count, peak = tally.get(key, (0, 0.0))
                    tally[key] = (count + 1, max(peak, e["value_v"]))
            self.assertEqual(s["s6"][name], {k: {"units": v[0], "peak_v": v[1]} for k, v in sorted(tally.items())})
        self.assertEqual(len(s["reverse_added"]), sum(len(r["derived"]["reverse_added"]) for r in data["records"]))
        self.assertEqual(s["reverse_pass_units"], sum(r["derived"]["reverse_pass"] for r in data["records"]))
        # the spec names every exceedance the cut adds: instance, metric, peak and the units it touches, or says there is none
        stress = SPEC.read_text().split("## 7.", 1)[1]
        for name in ("cut_device", "added"):
            for key, figure in s["s6"][name].items():
                _model, metric, instance = key.split(":")
                self.assertIn(f"`{instance}`", stress, key)
                self.assertIn(metric, stress, key)
                self.assertIn(f"{figure['peak_v']:.5f} V", stress, key)
                self.assertIn(f"{figure['units']} of {len(data['records'])}", stress, key)

    def test_the_cut_devices_are_the_only_new_instances_and_the_area_delta_is_the_model_s(self):
        landed = compare.well_pairs(compare.TerminalPairs.of(LANDED.read_text(), bench.DUT, reverse_pnp=True))
        gated = compare.well_pairs(compare.TerminalPairs.of(GATED.read_text(), bench.DUT, reverse_pnp=True))
        self.assertEqual(set(gated.devices) - set(landed.devices), CUT_DEVICES)
        self.assertFalse(set(landed.devices) - set(gated.devices))
        delta = bench.area_delta()
        self.assertEqual(record()["area_delta"], delta)
        self.assertEqual(delta["delta"]["pump_total_mm2"], round(delta["gated"]["pump_total_mm2"] - delta["landed"]["pump_total_mm2"], 6))
        self.assertGreater(delta["delta"]["pump_total_mm2"], 0)
        self.assertEqual(delta["delta"]["mos_width_um"], {"nfet_03v3": 60.0, "pfet_03v3": 1150.0, "nfet_06v0": 0.0, "pfet_06v0": 0.0,
                                                         "nfet_10v0_asym": 0.0, "pfet_10v0_asym": 0.0})
        self.assertEqual(delta["delta"]["mim_units"], 2.0)
        self.assertEqual((delta["delta"]["poly_squares"], delta["delta"]["poly_count"]), (1470.0, 2.0))
        self.assertEqual(delta["landed"]["pump_total_mm2"], compare.area()["pump_total_mm2"])

    def test_the_spec_quotes_the_record(self):
        data = record()
        spec = SPEC.read_text()
        self.assertIn("Status: proposed", spec)
        self.assertIn("Issue: #144", spec)
        self.assertIn("both the EE review and the market review apply", spec.replace("\n", " "))
        for figure in figures(data):
            self.assertIn(figure, spec, figure)
        s = data["summary"]
        self.assertIn(s["cold_standby_a"]["worst"]["sentinel"], spec)
        self.assertIn(s["recovery_cold_entry_us"]["worst"]["sentinel"], spec)
        self.assertIn(f"≤ {STANDBY_MAX_A * 1e6:g} µA", spec)
        self.assertIn("(../sim/hv-variant/records/standby.json)", spec)
        index = (ROOT / "spec/README.md").read_text()
        self.assertIn("| [0005 — HV EN-low standby current](0005-hv-standby.md) | proposed |", index)
        # 0002 stays proposed and unedited for the 5 V design, and hv-variant.md's HV8 row still points here
        self.assertIn("Status: proposed", (ROOT / "spec/0002-en-low-standby.md").read_text())
        self.assertIn("Gated current remains under #144", (ROOT / "spec/hv-variant.md").read_text())
        self.assertEqual("hold" in bench.PLANNED, "| Sentinel | VOUT before the disable (V) |" in spec)


    def test_the_recovery_table_quotes_every_sentinel_s_own_figures(self):
        rows = {(r["sentinel"], r["step_ns"]): r for r in record()["records"] if r["variant"] == "cold"}
        table = [line for line in SPEC.read_text().splitlines()
                 if line.startswith("| `") and line.split("|")[1].strip("` ") in compare.SENTINELS]
        quoted = [line for line in table if len(line.split("|")) == 8]
        self.assertEqual([line.split("|")[1].strip("` ") for line in quoted], list(compare.SENTINELS))
        for line in quoted:
            cells = [c.strip() for c in line.split("|")[1:-1]]
            coarse, fine = rows[(cells[0].strip("`"), bench.STEP_NS)], rows[(cells[0].strip("`"), bench.FINE_NS)]
            expected = [coarse["derived"]["band_entry_us"], fine["derived"]["band_entry_us"], coarse["measurements"]["peak_v"],
                        coarse["measurements"]["rec_5us_min"], coarse["measurements"]["rec_10us_min"]]
            for cell, value in zip(cells[1:], expected):
                places = len(cell.split(".")[1])
                self.assertLessEqual(abs(float(cell) - value), 0.5 * 10 ** -places, (cells[0], cell, value))


class Collection(unittest.TestCase):
    """The public collector against a temporary copy of the record and its archive, one fleet unit re-run."""

    UNIT = "cold-nominal"

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.record_path, self.logs = root / "records" / "standby.json", root / "records" / "standby-logs"
        shutil.copytree(LOGS, self.logs)
        self.record_path.write_bytes(RECORD.read_bytes())
        self.run_dir = root / "run"
        directory = self.run_dir / self.UNIT
        directory.mkdir(parents=True)
        deck, *_ = bench.build_deck(*bench.parse_unit(self.UNIT))
        (directory / f"{self.UNIT}.cir").write_text(deck)
        shutil.copy(GATED, directory / GATED.name)
        (self.run_dir / "decks").mkdir()
        shutil.copy(GATED, self.run_dir / "decks" / GATED.name)
        with gzip.open(LOGS / f"{self.UNIT}.log.gz", "rb") as handle:
            self.raw = handle.read()
        self.stdout = directory / "stdout"
        self.stdout.write_bytes(self.raw)
        (directory / "stderr").write_bytes(b"")
        unit = {"id": self.UNIT, "status": "pass", "engine_version": 47, "deck_sha256": sha256_hex(deck.encode()),
                "stdout": f"{self.UNIT}/stdout", "stderr": f"{self.UNIT}/stderr"}
        (self.run_dir / "report.json").write_text(json.dumps(
            {"mode": "decks", "backend": "batch", "units": [unit], "environment": {"engine_version": 47}}))
        for replacement in (patch.object(bench, "RECORD", self.record_path), patch.object(bench, "LOGS", self.logs)):
            replacement.start()
            self.addCleanup(replacement.stop)

    def snapshot(self):
        return self.record_path.read_bytes(), {p.name: p.read_bytes() for p in self.logs.iterdir()}

    def test_a_rejected_collection_leaves_the_record_and_every_archived_log(self):
        before = self.snapshot()
        self.stdout.write_bytes(b"truncated stdout")
        with self.assertRaisesRegex(SystemExit, "Missing or non-finite"):
            bench.collect(self.run_dir)
        self.assertEqual(self.snapshot(), before)
        self.assertCountEqual([p.name for p in self.record_path.parent.iterdir()], ["standby-logs", "standby.json"])
        self.assertIsNotNone(bench.check())

    def test_a_retry_of_one_deck_replays_the_rest_from_the_archive(self):
        before = self.snapshot()
        document = bench.collect(self.run_dir)
        self.assertEqual(len(document["records"]), len(planned_ids()))
        self.assertEqual(self.snapshot()[1], before[1])
        self.assertEqual(document["records"], json.loads(before[0])["records"])
        self.assertEqual(len(document["runs"]), len(json.loads(before[0])["runs"]) + 1)

    def test_a_deferred_hold_unit_in_the_run_is_left_out_before_it_is_validated(self):
        report = json.loads((self.run_dir / "report.json").read_text())
        stale = self.run_dir / "hold-nominal"
        stale.mkdir()
        (stale / "hold-nominal.cir").write_text("* an older timeline\n")
        report["units"].append({"id": "hold-nominal", "status": "pass", "engine_version": 47, "deck_sha256": "0" * 64,
                                "stdout": "hold-nominal/stdout", "stderr": "hold-nominal/stderr"})
        (self.run_dir / "report.json").write_text(json.dumps(report))
        document = bench.collect(self.run_dir)
        self.assertEqual([row["id"] for row in document["records"]], planned_ids())

    def test_a_partial_retry_refuses_rows_made_on_another_process_kit(self):
        row = json.loads(self.record_path.read_text())
        row["environment"]["pdk"]["variant"] = "gf180mcuC"
        self.record_path.write_text(json.dumps(row))
        before = self.snapshot()
        with self.assertRaisesRegex(SystemExit, "different PDK"):
            bench.collect(self.run_dir)
        self.assertEqual(self.snapshot(), before)

    def test_the_output_maximum_covers_every_row_including_hold(self):
        rows = json.loads(RECORD.read_text())["records"]
        hold = json.loads(json.dumps(rows[0]))
        hold.update(id="hold-nominal", variant="hold", sentinel="nominal")
        hold["measurements"]["all_out_max"] = 9.6
        hold["derived"].update(discharge_us=1.0, hv8=True)
        hold["measurements"].setdefault("hold_max", 0.0)
        summary = bench.summarize([*rows, hold])
        self.assertEqual(summary["all_out_max_v"]["worst"]["value"], 9.6)
        self.assertEqual(summary["all_out_max_v"]["worst"]["deck"], "hold-nominal")

    def test_a_stored_summary_that_does_not_replay_is_refused(self):
        data = json.loads(self.record_path.read_text())
        data["summary"]["all_out_max_v"]["worst"]["value"] = 0
        self.record_path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "summary does not replay"):
            bench.check()

    def test_an_unplaced_deck_or_a_changed_log_is_refused(self):
        row = json.loads(self.record_path.read_text())
        row["records"][1]["deck_sha256"] = "0" * 64
        self.record_path.write_text(json.dumps(row))
        with self.assertRaisesRegex(SystemExit, "recorded deck differs"):
            bench.collect(self.run_dir)
        self.record_path.write_bytes(RECORD.read_bytes())
        (self.logs / "cold-low_line.log.gz").write_bytes(gzip.compress(b"other"))
        with self.assertRaisesRegex(SystemExit, "archived log differs"):
            bench.collect(self.run_dir)


class HoldDecks(unittest.TestCase):
    def test_the_deferred_hold_decks_render_and_probe_without_entering_the_record(self):
        self.assertEqual(bench.parse_unit("hold-nominal"), ("nominal", "hold", 2))
        self.assertEqual(len([u for u in bench.unit_ids(planned_only=False) if u[2] == "hold"]), 5)
        self.assertEqual(len(list(bench.unit_ids(planned_only=False))), 15)
        with tempfile.TemporaryDirectory() as temp:
            self.assertEqual(len(bench.render(Path(temp) / "default")["decks"]), len(planned_ids()))
            held = bench.render(Path(temp) / "hold", variants=("hold",))["decks"]
        self.assertEqual([d["id"] for d in held], [f"hold-{s}" for s in SENTINELS])


class Extrema(unittest.TestCase):
    def test_every_summary_extremum_is_over_all_decks_of_a_sentinel_and_names_its_deck(self):
        data = record()
        s = data["summary"]
        by_id = {r["id"]: r for r in data["records"]}
        for name, _net in bench.EXCURSION_NETS:
            for op, high in (("min", False), ("max", True)):
                got = s["gated_rail_excursions"][name][f"all_{op}_v"]
                for sentinel in SENTINELS:
                    values = [r["measurements"][f"all_{name}_{op}_v"] for r in data["records"] if r["sentinel"] == sentinel]
                    best = (max if high else min)(values)
                    self.assertEqual(got["by_sentinel"][sentinel], best, (name, op, sentinel))
                    self.assertEqual(by_id[got["deck_by_sentinel"][sentinel]]["measurements"][f"all_{name}_{op}_v"], best)
        pg = s["gated_rail_excursions"]["drv_pass_gate"]["all_max_v"]["worst"]
        self.assertEqual((pg["sentinel"], pg["deck"], pg["value"]), ("high_hot", "cold-high_hot", 3.68075))
        out = s["all_out_max_v"]
        self.assertEqual(out["worst"]["value"], max(r["measurements"]["all_out_max"] for r in data["records"]))
        self.assertEqual(out["worst"]["deck"], "cold-release-fine")


class Probe(unittest.TestCase):
    def test_the_short_probe_deck_is_the_cold_deck_on_a_shorter_timeline(self):
        """A local probe (``probe --short``) is the cold deck with a shorter timeline at a coarser step; it is
        not run here, where the committed logs replay in seconds and a deck costs minutes of simulator time."""
        full, pairs, required, optional = bench.build_deck("high_hot", "cold", bench.STEP_NS)
        short, short_pairs, short_required, short_optional = bench.build_deck("high_hot", "cold", bench.SHORT_STEP_NS, bench.SHORT_TIMELINE)
        self.assertEqual((len(pairs.pairs), len(required), optional), (len(short_pairs.pairs), len(short_required), short_optional))
        self.assertIn("tran 1n 8e-06 0 1n", short)
        self.assertIn("ven en 0 pwl(0 0 1e-06 0 1.002e-06 3.63)", short)
        self.assertIn("from=5e-07 to=1e-06", short)
        self.assertNotIn("from=5e-07 to=1e-06", full)
        with self.assertRaises(ValueError):
            bench.parse_unit("cold-high_hot-short")


if __name__ == "__main__":
    unittest.main()
