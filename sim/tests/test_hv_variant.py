"""High-voltage variant (issue #147): regeneration, interface, inventory, sentinel simulation and the record."""

import gzip
import json
import re
import runpy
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
from sim.tests.support import FORMER, load, sha256_hex  # noqa: E402

compare = load("hv_compare", SIM / "hv-variant/compare.py", register=True)
from harness import pdk
from harness.simgate import requires_sim
from harness.strict_json import no_duplicate_keys
from harness.terminal_stress import MOS_MODELS, inventory

DESIGN = ROOT / "design"
GENERATOR = DESIGN / "generate_netlist.py"
NETLIST = DESIGN / "charge_pump_hv.spice"
NETLIST_5V = DESIGN / "charge_pump.spice"
RECORD = SIM / "hv-variant/records/hv-variant.json"
SELECTION = DESIGN / "topology-selection-hv.md"
RECORD_SPEC = ROOT / "spec/hv-variant.md"


#: The 42-case record was measured on the 8-unit reference bypass (issue #425 raised it to 64). `Record` and
#: `Collection` read that frozen design; the generator and interface tests read the committed one.
replay = load("bypass8_replay", ROOT / "layout/hv/probes/bypass8-west-vout/replay.py")


def pin_recorded_design(case):
    """Point this module's comparison at the recorded design, record, logs and comparison code for the
    duration of `case` (a class or a test)."""
    names = ("ROOT", "DESIGN_NETLIST", "HV", "TARGET_V", "RECORD", "LOGS", "__file__")
    saved = [getattr(compare, name) for name in names]
    with patch.dict(sys.modules), patch.object(sys, "path", list(sys.path)):
        recorded = replay.load("hv_compare_recorded", replay.LIVE_COMPARE)
    for name in names:
        setattr(compare, name, getattr(recorded, name))
    restore = lambda: [setattr(compare, name, value) for name, value in zip(names, saved)]
    case.addClassCleanup(restore) if isinstance(case, type) else case.addCleanup(restore)


def former_record():
    """The 42-case sweep of the macro before the stage-1 shunt repair, which the Run 3 rows quote."""
    text = gzip.decompress((FORMER / "hv-variant.json.gz").read_bytes()).decode()
    return json.loads(text, object_pairs_hook=no_duplicate_keys)


def record():
    return json.loads(RECORD.read_text(), object_pairs_hook=no_duplicate_keys)


def _can_simulate():
    try:
        pdk.find_pdk(SIM)
    except (pdk.PdkNotFound, pdk.PdkConfigError):
        return False
    return shutil.which("ngspice") is not None


def run_generator(*argv, cwd=ROOT):
    return subprocess.run([sys.executable, str(GENERATOR), *argv], cwd=cwd,
                          capture_output=True, text=True, check=False)


class Regeneration(unittest.TestCase):
    def test_check_passes_on_both_committed_netlists(self):
        self.assertEqual(run_generator("--check").returncode, 0)
        self.assertEqual(run_generator("--hv", "--check").returncode, 0)

    def test_hv_check_fails_on_a_mutated_copy(self):
        with tempfile.TemporaryDirectory() as temp:
            copy = Path(temp) / "design"
            shutil.copytree(DESIGN, copy, ignore=shutil.ignore_patterns("__pycache__"))
            mutated = copy / "charge_pump_hv.spice"
            text = mutated.read_text()
            self.assertEqual(text.count("xlo fb vss vss hpoly units=10\n"), 2)
            mutated.write_text(text.replace("xlo fb vss vss hpoly units=10\n", "xlo fb vss vss hpoly units=11\n"))
            result = subprocess.run([sys.executable, str(copy / "generate_netlist.py"), "--hv", "--check"],
                                    capture_output=True, text=True, check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("charge_pump_hv.spice", result.stderr)
            self.assertIn("differs", result.stderr)

    def test_hv_check_fails_when_the_netlist_is_missing(self):
        with tempfile.TemporaryDirectory() as temp:
            copy = Path(temp) / "design"
            shutil.copytree(DESIGN, copy, ignore=shutil.ignore_patterns("__pycache__"))
            (copy / "charge_pump_hv.spice").unlink()
            result = subprocess.run([sys.executable, str(copy / "generate_netlist.py"), "--hv", "--check"],
                                    capture_output=True, text=True, check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("missing", result.stderr)
            self.assertIn("--hv", result.stderr)

    def test_generator_rewrites_byte_identical_hv_netlist(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "out.spice"
            self.assertEqual(run_generator("--hv", "--output", str(target)).returncode, 0)
            self.assertEqual(target.read_bytes(), NETLIST.read_bytes())
            module = runpy.run_path(str(GENERATOR))
            self.assertEqual(module["hv_netlist"](), NETLIST.read_text())
            # the 5 V generation is untouched by the HV mode
            self.assertEqual(module["netlist"](), NETLIST_5V.read_text())

    def test_target_sets_the_physical_output_divider(self):
        for target, hi in ((8.7, 62), (8.5, 60), (8.0, 56)):
            with self.subTest(target=target), patch.dict(compare.HV, target_v=target):
                text = compare.generate_netlist.hv_netlist()
                shunt = text.split(".subckt regshunt2 ", 1)[1].split(".ends", 1)[0]
                self.assertRegex(shunt, rf"(?m)^xhi vout fb vss hpoly2 units={hi} ")
                self.assertIn("xlo fb vss vss hpoly units=10\n", shunt)

    def test_netlist_has_no_timestamp_or_host_path(self):
        text = NETLIST.read_text()
        for needle in ("/home/", "/tmp/", "/Users/", "2026-", "Generated on"):
            self.assertNotIn(needle, text)


class NetlistInterface(unittest.TestCase):
    def test_top_level_pins_and_device_tiers(self):
        text = NETLIST.read_text()
        self.assertIn(".subckt charge_pump_hv vdd vss en vout pgood\n", text)
        self.assertIn("pfet_10v0_asym", text)
        self.assertIn("nfet_10v0_asym", text)
        self.assertNotIn("10v0", NETLIST_5V.read_text())
        self.assertIsNone(re.search(r"(?m)^\.(include|lib|control)\b", text))
        self.assertIsNone(re.search(r"(?m)^(vinput|ven|iload|bsoft|rkeep)\s", text))

    def test_every_subcircuit_takes_ground_as_a_pin(self):
        wrappers = {"n6", "p6", "n10", "p10", "mn3", "mp3", "n6reg"}
        for line in NETLIST.read_text().splitlines():
            tokens = line.split()
            if not tokens or tokens[0].startswith("*"):
                continue
            self.assertNotIn("0", tokens, line)
            if tokens[0] == ".subckt" and tokens[1] not in wrappers:
                self.assertIn("vss", tokens, line)

    def test_ten_volt_devices_stay_inside_the_model_bin(self):
        # the nfet_10v0_asym / pfet_10v0_asym cards are binned to 4-50 um per instance
        text = NETLIST.read_text()
        for name, model, count in (
            ("p10", "pfet_10v0_asym", compare.HV["hv_fingers"]),
            ("n10", "nfet_10v0_asym", compare.HV["clamp_fingers"]),
        ):
            header = f".subckt {name} d g s b params: w=40u"
            cards = text.split(header + "\n", 1)[1].split(".ends", 1)[0].splitlines()
            self.assertEqual(len({line.split()[0] for line in cards}), count)
            self.assertEqual(len(cards), count)
            for line in cards:
                self.assertEqual(line.split()[1:], ["d", "g", "s", "b", model, "w={w}", "l=0.6u"])
            calls = [line.split() for line in text.splitlines() if line.split()[5:6] == [name]]
            self.assertTrue(calls)
            for call in calls:
                self.assertEqual(call[6:], ["w=40u"])

    def test_sim_readme_documents_per_finger_ten_volt_instantiation(self):
        readme = (SIM / "README.md").read_text()
        self.assertNotIn("parallel width comes from `m=`", readme)
        self.assertIn("one PDK subcircuit per finger", readme)
        self.assertIn("m0", readme.lower())

    def test_primitive_inventory(self):
        mos, caps, bipolar = inventory(NETLIST.read_text(), "xdut vdd 0 en out pgood charge_pump_hv")
        self.assertEqual({model for model, _ in mos.values()}, set(MOS_MODELS))
        self.assertEqual(len(bipolar), 10)
        stages = {name: model for name, (model, _) in mos.items() if name.startswith(("xdut.xp", "xdut.xn"))}
        self.assertEqual(stages["xdut.xp3.xm"], "pfet_10v0_asym")
        self.assertEqual(stages["xdut.xp10.xm"], "pfet_10v0_asym")
        self.assertEqual(stages["xdut.xp1.xm"], "pfet_06v0")
        self.assertEqual(stages["xdut.xn1.xm"], "nfet_06v0")
        self.assertEqual(mos["xdut.xsh2.xclamp_lo.xm"][0], "nfet_10v0_asym")
        self.assertEqual(mos["xdut.xsh2.xclamp_hi.xm"][0], "nfet_10v0_asym")
        self.assertEqual(mos["xdut.xsh1.xclamp.xt"][0], "nfet_06v0")
        self.assertEqual(mos["xdut.xsh2.xclamp_hi.xm"][1], ["out", "xdut.v1", "xdut.xsh2.cas", "0"])
        # every upper-stage PMOS well sits on its stage output, never on ground or vss
        for name in ("xdut.xp3.xm", "xdut.xp4.xm", "xdut.xp5.xm", "xdut.xp6.xm"):
            self.assertEqual(mos[name][1][3], "xdut.v2", name)
        for name in ("xdut.xp7.xm", "xdut.xp8.xm", "xdut.xp9.xm", "xdut.xp10.xm"):
            self.assertEqual(mos[name][1][3], "out", name)  # vout is `out` in the deck
        # the stacked banks: two MIM in series each on the v2 reservoir, stage 3 and the output reservoir
        for prefix, top, bottom in (("v2", "xdut.v2", "0"), ("c3a", "xdut.c3a", "xdut.clka"),
                                    ("c3b", "xdut.c3b", "xdut.clkb"), ("co", "out", "0")):
            self.assertEqual(caps[f"xdut.x{prefix}a"], [top, f"xdut.{prefix}m"])
            self.assertEqual(caps[f"xdut.x{prefix}b"], [f"xdut.{prefix}m", bottom])

    def test_well_pairs_are_screened(self):
        _, pairs, *_ = compare.build_deck("nominal", "load", 0.25e-3)
        wells = {pair for pair in pairs.pairs if pair[1] == "0"}
        self.assertIn(("out", "0"), wells)  # the vout pin is `out` in the deck
        self.assertIn(("xdut.v2", "0"), wells)
        self.assertIn(("xdut.v1", "0"), wells)
        self.assertIn(("xdut.xsh2.gate", "0"), wells)  # the clamp gate stays a 3 V-class node
        self.assertIn(("xdut.xsh2.cas", "0"), wells)  # the cascode node is pinned by its bleed

    def test_open_clamp_deck_has_no_output_shunt(self):
        deck, pairs, *_ = compare.build_deck("high_cold", "open_clamp", 0.25e-3)
        self.assertNotIn(compare.SHUNT2_LINE, deck)
        self.assertNotIn('.include "charge_pump_hv.spice"', deck)  # the edited design is inlined
        self.assertEqual([name for name in pairs.devices if ".xsh2." in name], [])
        self.assertEqual(sorted(name for name in pairs.devices if ".xsh1." in name),
                         ["xdut.xsh1.xclamp.xt", "xdut.xsh1.xdiode.xt", "xdut.xsh1.xerr.xn1.xt", "xdut.xsh1.xerr.xn2.xt",
                          "xdut.xsh1.xerr.xp1.xt", "xdut.xsh1.xerr.xp2.xt"])
        self.assertIn('.include "charge_pump_hv.spice"', compare.build_deck("high_cold", "load", 0.25e-3)[0])
        self.assertIn(compare.SHUNT2_LINE, NETLIST.read_text())

    def test_load_line_and_sizing_load(self):
        ids = [uid for uid, *_ in compare.unit_ids()]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(compare.LOADS_A, (0.1e-3, 0.25e-3, 0.5e-3, 1.0e-3))
        self.assertEqual(compare.parse_unit("hv-low_line-i0p25"), ("low_line", "load", 0.25e-3))
        self.assertEqual(compare.parse_unit("hv-low_line-i1"), ("low_line", "load", 1.0e-3))
        self.assertEqual(compare.SIZING_LOAD_A, 0.25e-3)
        self.assertEqual(compare.parse_unit("hv-release-open_clamp"), ("release", "open_clamp", 0.25e-3))
        with self.assertRaises(ValueError):
            compare.parse_unit("hv-nominal-i2")
        for uid, sentinel, variant, amps in compare.unit_ids():
            deck, pairs, required, _ = compare.build_deck(sentinel, variant, amps)
            point = compare.Point(*compare.SENTINELS[sentinel])
            self.assertIn(f'.lib "{compare.FLEET_MODELS}/{compare.HV_MODELS}" {point.mos}', deck)
            if variant != "open_clamp":
                self.assertIn(f'.include "{NETLIST.name}"', deck)
            self.assertTrue(set(required) >= {"end_time", *pairs.keys}, uid)
            if variant == "load":
                self.assertIn(f"{compare.FULL_TIMELINE['load_on_s']:g} 0 {compare.FULL_TIMELINE['load_on_s'] + 1e-9:g} {amps:g} ", deck)


class SentinelSimulation(unittest.TestCase):
    @requires_sim(_can_simulate)
    def test_variant_simulates_at_nominal(self):
        row, _ = compare.run_unit("hv-nominal-i0p25", compare.SHORT_TIMELINE)
        m = row["measurements"]
        self.assertAlmostEqual(m["end_time"], compare.SHORT_TIMELINE["tstop_s"])
        self.assertTrue(all(compare.math.isfinite(v) for v in m.values() if v is not None))
        self.assertGreaterEqual(m["hold_min"], compare.BAND[0])
        self.assertLessEqual(m["hold_max"], compare.BAND[1])
        self.assertTrue(row["derived"]["checks"]["loaded_band"])
        self.assertGreater(m["ref_v"], 1.0)
        self.assertEqual(row["derived"]["reverse_pass"], True, row["exceedances"])
        for fam in compare.FAMILIES:
            group = row["mos_v"][fam]
            self.assertEqual(set(group), {"gs", "gd", "gb", "ds", "db", "sb", "db_forward", "sb_forward"})
        self.assertLessEqual(row["well_v"]["10v0_asym"][0], compare.WELL_BOUND["10v0_asym"])
        self.assertLessEqual(row["max_mim_v"][0], compare.S6["mim"])

    @requires_sim(_can_simulate)
    def test_forced_nominal_output_engages_the_shunt(self):
        row, _ = compare.run_unit("clamp_dc-nominal")
        self.assertAlmostEqual(row["derived"]["divider_ratio"], 7.2, delta=0.15)
        self.assertAlmostEqual(row["measurements"]["clamp_sink_v"], compare.TARGET_V, delta=0.25)
        self.assertEqual(row["exceedances"], [])

    @requires_sim(_can_simulate)
    def test_pgood_slow_ramp_trips_below_the_program_floor(self):
        row, _ = compare.run_unit("pgood_dc-nominal")
        self.assertGreaterEqual(row["derived"]["pgood_fall_v"], compare.BAND[0] - 0.6)
        self.assertGreaterEqual(row["derived"]["pgood_rise_v"], row["derived"]["pgood_fall_v"])
        self.assertLess(row["derived"]["pgood_rise_v"], compare.BAND[0])
        self.assertEqual(row["exceedances"], [])


class LoadEdge(unittest.TestCase):
    @requires_sim(_can_simulate)
    def test_excursions_confined_to_the_ramps_fail_the_band_and_release_checks(self):
        row = next(r for r in record()["records"] if r["id"] == "hv-nominal-i0p25")
        deck, *_ = compare.build_deck(*compare.parse_unit(row["id"]))
        names = {"hold_min", "hold_max", "hold_pgood_min", "release_min", "release_max"}
        measures = [line for line in deck.splitlines()
                    if line.startswith("meas tran ") and line.split()[2] in names]
        probe = "\n".join([
            "* Excursions inside the 1 ns ramps only",
            "vout out 0 pwl(0 8.2 10u 8.2 10.00025u 7.9 10.00075u 9.1 10.001u 8.2 "
            "20u 8.2 20.00025u 9.6 20.00075u 7.8 20.001u 8.2)",
            "vpg pgood 0 pwl(0 3 10u 3 10.0005u 0 10.001u 3)",
            ".control", "tran 0.05n 21u", *measures, "quit", ".endc", ".end", "",
        ])
        with tempfile.TemporaryDirectory() as temp:
            log = compare.run_spice(probe, Path(temp), "ngspice")
        m = compare.read_measurements(log, names)
        self.assertLess(m["hold_min"], compare.BAND[0])
        self.assertGreater(m["hold_max"], compare.BAND[1])
        self.assertLess(m["hold_pgood_min"], 1.5)
        self.assertGreater(m["release_max"], compare.CEILING_V)
        self.assertLess(m["release_min"], compare.BAND[0])
        row["measurements"].update(m)
        checks = compare.derive(row)["checks"]
        self.assertFalse(checks["loaded_band"])
        self.assertFalse(checks["release_ceiling"])


class Collection(unittest.TestCase):
    """Exercise the public collector with two unchanged DC decks and real archived stdout."""

    def setUp(self):
        pin_recorded_design(self)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.record_path = root / "hv-variant.json"
        self.logs = root / "logs"
        self.logs.mkdir()
        self.run_dir = root / "run"
        self.run_dir.mkdir()
        prior = record()
        rows = [r for r in prior["records"] if r["id"] in ("pgood_dc-nominal", "pgood_dc-low_line")]
        units = [u for u in compare.unit_ids() if u[0] in {r["id"] for r in rows}]
        prior["records"] = rows
        self.record_path.write_text(json.dumps(prior))
        for row in rows:
            src = compare.archive_path(row)
            shutil.copy(src, self.logs / src.name)
        first = rows[0]
        uid = first["id"]
        directory = self.run_dir / uid
        directory.mkdir()
        deck, *_ = compare.build_deck(*compare.parse_unit(uid))
        (directory / f"{uid}.cir").write_text(deck)
        shutil.copy(replay.NETLIST, directory / NETLIST.name)
        with gzip.open(compare.archive_path(first), "rb") as handle:
            self.raw = handle.read()
        self.stdout = directory / "stdout"
        self.stdout.write_bytes(self.raw)
        (directory / "stderr").write_bytes(b"")
        unit = {"id": uid, "status": "pass", "engine_version": 47, "deck_sha256": sha256_hex(deck.encode()),
                "stdout": f"{uid}/stdout", "stderr": f"{uid}/stderr"}
        (self.run_dir / "report.json").write_text(json.dumps(
            {"mode": "decks", "backend": "batch", "units": [unit], "environment": {"engine_version": 47}}))
        for replacement in (patch.object(compare, "RECORD", self.record_path), patch.object(compare, "LOGS", self.logs),
                            patch.object(compare, "unit_ids", return_value=units),
                            patch.object(compare, "summarize", return_value={})):
            replacement.start()
            self.addCleanup(replacement.stop)

    def test_rejected_retry_preserves_the_record_and_each_log(self):
        initial = compare.collect()
        original = self.record_path.read_bytes()
        archives = {p.name: p.read_bytes() for p in self.logs.iterdir()}
        self.stdout.write_bytes(b"truncated stdout")
        with self.assertRaisesRegex(ValueError, "Missing or non-finite"):
            compare.collect(self.run_dir)
        self.assertEqual(self.record_path.read_bytes(), original)
        self.assertEqual({p.name: p.read_bytes() for p in self.logs.iterdir()}, archives)
        self.assertEqual(compare.collect(), initial)
        self.stdout.write_bytes(self.raw + b"\nvalid retry\n")
        refreshed = compare.collect(self.run_dir)
        self.assertEqual(compare.collect(), refreshed)
        self.assertEqual(refreshed["records"][0]["log_sha256"], sha256_hex(self.stdout.read_bytes()))
        self.assertEqual(refreshed["records"][1], initial["records"][1])

    def test_replay_and_partial_collection_reject_changed_pdk_inputs(self):
        for change in (patch.dict(compare.ALL_MODEL_SHA, {compare.HV_MODELS: "0" * 64}),
                       patch.object(compare, "PDK_REV", "other-revision")):
            with change:
                for source in (None, self.run_dir):
                    with self.subTest(source=source), self.assertRaisesRegex(SystemExit, "previous PDK"):
                        compare.collect(source)
        for section in ("inputs", "pdk"):
            with self.subTest(section=section):
                original = self.record_path.read_text()
                prior = json.loads(original)
                provenance = prior["inputs"] if section == "inputs" else prior["environment"]["pdk"]
                del provenance["model_sha256"][compare.HV_MODELS]
                self.record_path.write_text(json.dumps(prior))
                with self.assertRaisesRegex(SystemExit, "previous PDK"):
                    compare.collect()
                self.record_path.write_text(original)


class Record(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pin_recorded_design(cls)

    def test_forced_clamp_measurements_at_every_sentinel(self):
        rows = {r["sentinel"]: r for r in record()["records"] if r["variant"] == "clamp_dc"}
        self.assertEqual(set(rows), set(compare.SENTINELS))
        for sentinel, row in rows.items():
            with self.subTest(sentinel=sentinel):
                m = row["measurements"]
                self.assertAlmostEqual(row["derived"]["divider_ratio"], 7.2, delta=0.15)
                self.assertTrue(compare.BAND[0] < m["clamp_sink_v"] < compare.CEILING_V)
                self.assertLess(abs(m["clamp_balance_v"] - m["clamp_sink_v"]), 0.25)

    def test_record_binds_the_committed_inputs(self):
        data = record()
        self.assertEqual(data["inputs"]["design_netlist_sha256"], sha256_hex(replay.NETLIST.read_bytes()))
        self.assertEqual(data["inputs"]["generator_sha256"], sha256_hex(replay.GENERATOR.read_bytes()))
        self.assertEqual(data["inputs"]["compare_sha256"], sha256_hex(Path(compare.__file__).read_bytes()))
        self.assertEqual(data["inputs"]["model_sha256"], compare.ALL_MODEL_SHA)
        self.assertEqual(data["inputs"]["hv_design"], compare.HV)
        self.assertEqual(data["spec"]["s6_bounds_v"], compare.S6_BOUNDS)
        self.assertEqual(data["spec"]["target_v"], compare.TARGET_V)
        self.assertEqual(data["spec"]["ceiling_v"], compare.CEILING_V)
        self.assertEqual(data["sentinels"], {k: compare.Point(*v).key() for k, v in compare.SENTINELS.items()})

    def test_eight_unit_collection_reproduces_archived_record(self):
        with tempfile.TemporaryDirectory() as temp:
            copy = Path(temp) / compare.RECORD.name
            original = compare.RECORD.read_bytes()
            copy.write_bytes(original)
            with patch.object(compare, "RECORD", copy):
                compare.collect()
            self.assertEqual(copy.read_bytes(), original)

    def test_every_unit_has_a_record_and_the_deck_hash_matches_the_renderer(self):
        data = record()
        self.assertEqual([row["id"] for row in data["records"]], [u for u, *_ in compare.unit_ids()])
        for row in data["records"]:
            sentinel, variant, amps = compare.parse_unit(row["id"])
            self.assertEqual((row["sentinel"], row["variant"], row["load_a"]), (sentinel, variant, amps))
            deck, *_ = compare.build_deck(sentinel, variant, amps)
            self.assertEqual(row["deck_sha256"], sha256_hex(deck.encode()), row["id"])
            self.assertEqual(row["point"], data["sentinels"][sentinel])

    def test_committed_logs_replay_every_record(self):
        for row in record()["records"]:
            with self.subTest(unit=row["id"]):
                with gzip.open(compare.archive_path(row), "rb") as log:
                    raw = log.read()
                self.assertEqual(row["log_sha256"], sha256_hex(raw))
                replayed = compare.record_from_log(row["id"], raw.decode())
                committed = {k: v for k, v in row.items() if k not in ("fleet_engine_version", "log_sha256", "log_file")}
                self.assertEqual(replayed, committed)

    def test_hv2_whole_hold_at_every_sentinel(self):
        for row in record()["records"]:
            if row["variant"] == "load" and row["load_a"] == compare.SIZING_LOAD_A:
                with self.subTest(sentinel=row["sentinel"]):
                    self.assertGreaterEqual(row["measurements"]["hold_min"], compare.BAND[0])
                    self.assertLessEqual(row["measurements"]["hold_max"], compare.BAND[1])

    def test_nominal_charged_disable_probe_replays(self):
        probe = RECORD.parent / "probes" / "b1df672-hv-nominal-disable"
        unit = "hv-nominal-disable"
        # the probe ran on the netlist before the stage-1 shunt repair
        with patch.object(compare, "DESIGN_NETLIST", FORMER / "charge_pump_hv.spice"):
            deck, *_ = compare.build_deck(*compare.parse_unit(unit))
            with gzip.open(probe.with_suffix(".cir.gz"), "rt") as saved:
                self.assertEqual(saved.read(), deck)
            with gzip.open(probe.with_suffix(".log.gz"), "rt") as saved:
                row = compare.record_from_log(unit, saved.read())
        self.assertTrue(row["derived"]["discharged"], row["measurements"])
        self.assertAlmostEqual(row["derived"]["discharge_us"], 21.683, places=3)
        self.assertEqual(sha256_hex((FORMER / "charge_pump_hv.spice").read_bytes()),
                         "b1df6722412c38393d880e21fd0ad50ffe856a08d36e6892c8f9de97107a4312")

    def test_hv8_charged_disable_at_every_sentinel(self):
        rows = {r["sentinel"]: r for r in record()["records"] if r["variant"] == "disable"}
        self.assertEqual(set(rows), set(compare.SENTINELS))
        for corner, row in rows.items():
            with self.subTest(corner=corner):
                off = row["timeline"]["disable_edge_s"][1]
                start, end = row["timeline"]["off_window_s"]
                self.assertAlmostEqual((start - off) * 1e6, 100)
                self.assertAlmostEqual((end - off) * 1e6, 150)
                self.assertTrue(row["derived"]["discharged"], row["measurements"])
                self.assertLessEqual(row["measurements"]["disabled_max"], compare.OFF_MAX_V)

    def test_summary_conclusions(self):
        data = record()
        summary = data["summary"]
        holds = [r["measurements"] for r in data["records"]
                 if r["variant"] == "load" and r["load_a"] == compare.SIZING_LOAD_A]
        within_band = sum(m["hold_min"] >= compare.BAND[0] and m["hold_max"] <= compare.BAND[1] for m in holds)
        self.assertEqual(len(holds), len(compare.SENTINELS))
        self.assertEqual(summary["sizing_band_pass_sentinels"], within_band)
        self.assertGreaterEqual(summary["loaded_min_v"], compare.BAND[0])
        self.assertLessEqual(summary["loaded_max_v"], compare.BAND[1])
        self.assertLessEqual(summary["zero_load_max_v"], compare.BAND[1])
        self.assertLessEqual(summary["release_peak_v"], compare.CEILING_V)
        self.assertLessEqual(summary["all_max_v"], compare.CEILING_V)
        self.assertLessEqual(summary["all_max_v"], compare.S6_BOUNDS["10v0_asym_drain"])
        self.assertEqual(summary["reverse_exceedances"], 0)
        self.assertLessEqual(summary["thin_oxide_max_v"], compare.S6["03v3"])
        self.assertLessEqual(summary["six_v_max_v"], compare.S6["06v0"])
        self.assertLessEqual(summary["ten_v_drain_max_v"], compare.S6_BOUNDS["10v0_asym_drain"])
        self.assertLessEqual(summary["ten_v_gate_max_v"], compare.S6_BOUNDS["10v0_asym_gate"])
        self.assertLessEqual(summary["max_mim_plate_v"], compare.S6["mim"])
        self.assertLessEqual(summary["max_well_v"]["10v0_asym"], compare.WELL_BOUND["10v0_asym"])
        self.assertLessEqual(summary["max_well_v"]["06v0"], compare.WELL_BOUND["06v0"])
        self.assertGreater(summary["forward_exceedances"], 0)  # the 5 V design's open gap, reported
        self.assertEqual(summary["sizing_load_ma"], 0.25)
        self.assertEqual(len(summary["load_line_v"]), len(compare.SENTINELS) * len(compare.LOADS_A))
        # the load line falls with current at every sentinel, and the 8.0 V floor is held to 0.25 mA
        for sentinel in compare.SENTINELS:
            line = [summary["load_line_v"][f"{sentinel} @ {ma:g} mA"] for ma in (0.1, 0.25, 0.5, 1.0)]
            self.assertEqual(line, sorted(line, reverse=True), sentinel)
            self.assertGreaterEqual(line[1], compare.BAND[0], sentinel)
            self.assertAlmostEqual(summary["output_impedance_kohm"][sentinel], (line[0] - line[3]) / 0.9, places=3)
            self.assertLess(summary["output_impedance_kohm"][sentinel], 2.0)
        # HV5 is reported, not gated: the selection record names each hold that crosses 8 V, and every one at 1 mA.
        full_load = [r for r in data["records"] if r["variant"] == "load" and r["load_a"] == 1e-3]
        self.assertEqual({r["sentinel"] for r in full_load}, set(compare.SENTINELS))
        below = {r["id"] for r in data["records"]
                 if r["variant"] == "load" and r["measurements"]["hold_min"] < compare.BAND[0]}
        self.assertEqual(below, {"hv-low_line-i0p5", "hv-low_line-i1", "hv-release-i1"})
        named = SELECTION.read_text().split("Settled load line,", 1)[1].split("### ", 1)[0]
        for row in data["records"]:
            if row in full_load or row["id"] in below:
                self.assertIn(f"{row['measurements']['hold_min']:.5f} V", named, row["id"])
        self.assertLess(summary["pgood_dc"]["fall_v"][0], compare.BAND[0])
        self.assertGreater(summary["pgood_dc"]["fall_v"][0], compare.BAND[0] - 1.0)
        self.assertEqual(summary["open_clamp_reverse_exceedances"],
                         {uid: 0 for uid in summary["open_clamp_vout_max_v"]})
        self.assertGreater(summary["open_clamp_vout_max_v"]["hv-release-open_clamp"], summary["all_max_v"])
        # EN low: the ungated 5 V bias (0.608 mA there), the output discharged, a recovery into band
        standby = summary["en_low_by_corner"]
        self.assertEqual(set(standby), set(compare.SENTINELS))
        self.assertEqual(standby["nominal"], summary["en_low"])
        for corner, values in standby.items():
            measurements = next(row["measurements"] for row in data["records"]
                                if row["id"] == f"hv-{corner}-en_low")
            self.assertEqual(values["standby_input_a"], measurements["standby_input_a"])
            self.assertEqual(values["out_max_v"], measurements["standby_out_max"])
            self.assertLessEqual(values["out_max_v"], compare.OFF_MAX_V, corner)
        self.assertGreater(summary["en_low"]["standby_input_a"], 0.5e-3)
        self.assertLess(summary["en_low"]["standby_input_a"], 2e-3)
        self.assertLess(summary["en_low"]["out_max_v"], 0.1)
        self.assertGreater(summary["en_low"]["recovery_out_v"][1], compare.BAND[0])
        # the area model says the variant does not fit the antifuse demo core
        area = compare.area()
        self.assertGreater(area["pump_total_mm2"], 4 * area["antifuse_core_mm2"])
        self.assertEqual(area["mim_units_by_bank"]["c3aa"], compare.HV["stage3_flying_units"])
        self.assertEqual(area["mos_width_um"]["pfet_10v0_asym"], 8 * 40 * compare.HV["hv_fingers"])  # 8 switches
        self.assertEqual(area["mim_units_by_bank"]["ref.xdec"], compare.HV["ref_bypass_units"])
        self.assertIn(f"{area['pump_total_mm2']:.6f} mm²", SELECTION.read_text())

    def test_pgood_asserts_above_the_floor_during_start_up(self):
        """PGOOD stays low until VOUT is over 8.0 V in every load case, and the selection record says at which level it
        trips. On the netlist before the stage-1 shunt repair it tripped under the floor at `high_hot`."""
        load_rows = [r for r in record()["records"] if r["variant"] == "load"]
        self.assertEqual([r["id"] for r in load_rows if not r["derived"]["checks"]["pgood_low_until_8v"]], [])
        trip, sentinel = min((r["measurements"]["vout_at_pgood"], r["sentinel"]) for r in load_rows)
        self.assertGreater(trip, compare.BAND[0])
        text = SELECTION.read_text()
        self.assertIn("**PGOOD asserts above the 8.0 V floor during start-up at every sentinel.** "
                      f"The lowest trip is {trip:.3f} V, at `{sentinel}`", text)
        self.assertNotIn("**PGOOD asserts below the 8.0 V floor during start-up at `high_hot`.**", text)

    def test_spec_preserves_the_pre_bypass_measurements_as_historical(self):
        spec = RECORD_SPEC.read_text()
        history = spec.split("## Historical five-corner results before the reference bypass", 1)[1]
        history = history.split("\n## ", 1)[0]
        self.assertIn("netlist SHA-256 `61f53006ee4c", history)
        selection = SELECTION.read_text()
        (current_heading,) = re.findall(r"^## (Five-corner schematic results[^\n]+)$", selection, re.MULTILINE)
        fragment = current_heading.lower().replace(" ", "-")
        self.assertIn(f"(../design/{SELECTION.name}#{fragment})", history)
        archived = selection.split(
            "## Edge-inclusive 42-case sweep before the reference bypass (`61f53006ee4c`)", 1)[1]
        figures = dict(line.split(" = ") for line in archived.split("```text\n", 1)[1].split("```", 1)[0].splitlines())
        self.assertIn(f"**{figures['all_max_v']} V**", history)
        self.assertIn(f"{int(figures['forward_exceedances']):,} forward-junction exceedances", history)

        path = "layout/hv/probes/reference-decap/as-routed/measurements.json"
        self.assertIn(path, history)
        baseline = json.loads((ROOT / path).read_text(), object_pairs_hook=no_duplicate_keys)["results"]
        for corner in ("high_cold", "high_hot"):
            peak = max(f["value_v"] for f in baseline[f"load-{corner}"]["reverse_failures"])
            self.assertIn(f"**{peak:.5f} V** at `{corner}`", history)
        self.assertIn(f"**{baseline['load-low_line']['measurements']['hold_min']:.5f} V**", history)

    def test_key_figures_skip_new_per_corner_results(self):
        summary = {"peak_v": 12.5, "peak_v_by_corner": {"tt": 12.5}, "cases": 1}
        self.assertEqual(
            compare.key_figures({"summary": summary}),
            ["peak_v = 12.50000", "cases = 1"],
        )

    def test_key_figures_are_quoted_in_the_selection_record(self):
        text = SELECTION.read_text()
        for line in compare.key_figures(record()):
            self.assertIn(line, text)
        self.assertIn("Status: RATIFIED", RECORD_SPEC.read_text())
        self.assertIn("unconfirmed", SELECTION.read_text())

    @staticmethod
    def _tables_under(text, heading):
        section = text.split(heading + "\n", 1)[1]
        next_heading = re.search(r"(?m)^#{2,3} ", section)
        if next_heading:
            section = section[:next_heading.start()]
        tables, current = [], []
        for line in section.splitlines():
            stripped = line.strip()
            if stripped.startswith("|") and stripped.endswith("|"):
                current.append([cell.strip() for cell in stripped.strip("|").split("|")])
            elif current:
                tables.append(current)
                current = []
        if current:
            tables.append(current)
        return [[row for i, row in enumerate(tbl) if i != 1] for tbl in tables]

    def test_device_inventory_and_exceedances_by_deck(self):
        (table,) = self._tables_under(SELECTION.read_text(), "### Devices screened by deck")
        self.assertEqual(table[0], ["Deck", "Cases", "MOSFETs", "MIMs", "PNPs",
                                    "Forward junction exceedances", "Reverse exceedances"])
        records = record()["records"]
        expected = []
        for variant in ("load", "open_clamp", "en_low", "disable", "dc", "clamp_dc"):
            rows = [r for r in records if r["variant"] == variant]
            inventories = set()
            for row in rows:
                _, pairs, *_ = compare.build_deck(row["sentinel"], variant, row["load_a"])
                inventories.add((len(pairs.devices), len(pairs.caps), len(pairs.bipolar)))
            self.assertEqual(len(inventories), 1, variant)
            mos, caps, pnps = inventories.pop()
            exceedances = [e for r in rows for e in r["exceedances"]]
            forward = sum(e["metric"] in compare.FORWARD_METRICS for e in exceedances)
            expected.append([f"`{variant}`", str(len(rows)), str(mos), str(caps), str(pnps),
                             f"{forward:,}", str(len(exceedances) - forward)])
        self.assertEqual(table[1:], expected)

    def test_upper_stage_pmos_peak_matches_load_logs(self):
        switches = tuple(f"xdut.xp{i}." for i in range(3, 11))
        peaks = []
        for row in record()["records"]:
            if row["variant"] != "load":
                continue
            _, pairs, *_ = compare.build_deck(row["sentinel"], "load", row["load_a"])
            with gzip.open(compare.archive_path(row), "rt") as log:
                extrema = pairs.extrema(compare.read_measurements(log.read(), pairs.keys))
            for instance, (model, nets) in pairs.devices.items():
                if not instance.startswith(switches):
                    continue
                self.assertEqual(model, "pfet_10v0_asym", instance)
                for metric, a, b in compare.TERMINALS:
                    if metric in ("gs", "gd", "gb", "sb") and nets[a] != nets[b]:
                        peak = max(map(abs, extrema[nets[a], nets[b]]))
                        peaks.append((peak, metric, instance, row["id"]))
        peak, metric, instance, unit = max(peaks, key=lambda p: p[0])
        self.assertIn(f"{peak:.5f} V (`{metric}` on `{instance}` in `{unit}`)", SELECTION.read_text())

    def test_current_device_stress_tables_match_the_record(self):
        load_rows = [r for r in record()["records"] if r["variant"] == "load"]
        tables = self._tables_under(SELECTION.read_text(), "### Current device-terminal excursions")
        self.assertEqual(len(tables), 3)

        # Table 1: all 24 family x metric peaks across the 20 load transients.
        reverse = tuple(name for name, _, _ in compare.TERMINALS)
        metrics = reverse + compare.FORWARD_METRICS
        self.assertEqual(tables[0][0], ["Family", *(f"`{m}` (V)" for m in metrics)])
        fam_table = {row[0].strip("`"): row[1:] for row in tables[0][1:]}
        self.assertEqual(set(fam_table), set(compare.FAMILIES))
        for fam in compare.FAMILIES:
            expected = [f"{max(r['mos_v'][fam][m][0] for r in load_rows):.5f}" for m in metrics]
            self.assertEqual(fam_table[fam], expected, fam)

        # Table 2: keep the first unit in record order when several share a peak.
        def first_peak(fn):
            peaks = ((*fn(row), row["id"]) for row in load_rows)
            return max(peaks, key=lambda p: p[0])

        def mos_peak(families, metrics):
            return first_peak(lambda r: max(r["mos_v"][f][m] for f in families for m in metrics))

        self.assertEqual(tables[1][0], ["Class", "Metric", "Peak (V)", "Bound (V)", "Instance", "Unit"])
        class_rows = {row[0]: row[1:] for row in tables[1][1:]}
        drain = ("ds", "db")
        gate_sb = ("gs", "gd", "gb", "sb")
        expected_classes = {
            "3.3 V MOS": ("all reverse pairs", "3.63", mos_peak(["03v3"], reverse)),
            "6 V MOS": ("all reverse pairs", "6.00", mos_peak(["06v0"], reverse)),
            "10 V drain": (", ".join(f"`{m}`" for m in drain), "10.00", mos_peak(["10v0_asym"], drain)),
            "10 V gate / sb": (", ".join(f"`{m}`" for m in gate_sb), "6.00", mos_peak(["10v0_asym"], gate_sb)),
            "3.3 V well": ("to substrate", "3.63", first_peak(lambda r: r["well_v"]["03v3"])),
            "6 V well": ("to substrate", "6.00", first_peak(lambda r: r["well_v"]["06v0"])),
            "10 V well": ("to substrate", "10.00", first_peak(lambda r: r["well_v"]["10v0_asym"])),
            "MIM plate": ("plate differential", "6.00", first_peak(lambda r: r["max_mim_v"])),
            "PNP forward": ("emitter-base forward", "—", first_peak(lambda r: r["max_pnp_eb_v"])),
            "PNP reverse": ("base-emitter reverse", "3.63", first_peak(lambda r: r["max_pnp_be_v"])),
            "body junction": ("forward `db_forward` / `sb_forward`", "0.30",
                              mos_peak(compare.FAMILIES, compare.FORWARD_METRICS)),
        }
        self.assertEqual(set(class_rows), set(expected_classes))
        for label, (metric, bound, (peak, instance, unit)) in expected_classes.items():
            got_metric, got_peak, got_bound, got_inst, got_uid = class_rows[label]
            self.assertEqual(got_metric, metric, label)
            self.assertEqual(got_peak.strip("*"), f"{peak:.5f}", label)
            self.assertEqual(got_bound, bound, label)
            self.assertEqual(got_inst.strip("`"), instance, label)
            self.assertEqual(got_uid.strip("`"), unit, label)

        # Table 3: per-switch forward body-junction exceedances across the 20 load transients.
        self.assertEqual(tables[2][0], ["Switch", "Model", "Metric", "Load units", "Finger checks",
                                        "Span across exceeded units (V)"])
        by_switch = {}
        check_totals = {}
        for r in load_rows:
            per_unit = {}
            for e in r["exceedances"]:
                parts = e["instance"].split(".")
                sw = ".".join(parts[:-1]) if parts[-1].startswith("xm") else e["instance"]
                key = (sw, e["model"], e["metric"])
                check_totals[key] = check_totals.get(key, 0) + 1
                per_unit[key] = max(per_unit.get(key, 0.0), e["value_v"])
            for key, v in per_unit.items():
                by_switch.setdefault(key, []).append(v)
        self.assertEqual(sum(check_totals.values()), 2012)
        parsed_sw = {
            (r[0].strip("`"), r[1].strip("`"), r[2].strip("`")): (r[3], int(r[4]), r[5])
            for r in tables[2][1:]
        }
        self.assertEqual(set(parsed_sw), set(by_switch))
        for key, vals in by_switch.items():
            units_str, checks, span = parsed_sw[key]
            self.assertEqual(units_str, f"{len(vals)}/20", key)
            self.assertEqual(checks, check_totals[key], key)
            self.assertEqual(span, f"{min(vals):.5f}–{max(vals):.5f}", key)

    def test_current_operating_and_control_tables_match_the_record(self):
        data = record()
        records = data["records"]
        load_rows = {r["id"]: r for r in records if r["variant"] == "load"}
        dc_rows = {r["sentinel"]: r for r in records if r["variant"] == "dc"}
        text = SELECTION.read_text()

        # Open-clamp negative control table for the committed netlist.
        oc_tables = self._tables_under(text, "### Current open-clamp negative control")
        self.assertEqual(len(oc_tables), 1)
        self.assertEqual(oc_tables[0][0], [
            "Unit", "zero load, clamp (V)", "zero load, clamp removed (V)", "settled 0.25 mA, removed (V)",
            "peak, removed (V)", "reverse exceedances, removed",
        ])
        oc_parsed = {r[0].strip("`"): r[1:] for r in oc_tables[0][1:]}
        open_rows = {r["id"]: r for r in records if r["variant"] == "open_clamp"}
        self.assertEqual(set(oc_parsed), set(open_rows))
        for uid, row in open_rows.items():
            closed = load_rows[f"hv-{row['sentinel']}-i0p25"]["measurements"]
            m = row["measurements"]
            self.assertEqual(
                oc_parsed[uid],
                [
                    f"{closed['idle_min']:.5f}–{closed['idle_max']:.5f}",
                    f"{m['idle_min']:.5f}–{m['idle_max']:.5f}",
                    f"{m['settled_min']:.5f}–{m['settled_max']:.5f}",
                    f"{m['all_max']:.5f}",
                    "0",
                ],
                uid,
            )

        # Operating-point and PGOOD table at 0.25 mA across all five sentinels.
        op_tables = self._tables_under(text, "### Current 0.25 mA operating point and PGOOD")
        self.assertEqual(len(op_tables), 1)
        self.assertEqual(op_tables[0][0], [
            "Sentinel", "ref (V)", "zero load (V)", "entry (µs)", "ripple (mV)", "clock (MHz)", "η (%)",
            "I_VIN idle (mA)", "PGOOD rise / fall (V)", "PGOOD startup (V)", "PGOOD hold min (V)",
        ])
        op_parsed = {r[0].strip("`"): r[1:] for r in op_tables[0][1:]}
        self.assertEqual(set(op_parsed), set(compare.SENTINELS))
        for sentinel in compare.SENTINELS:
            ld = load_rows[f"hv-{sentinel}-i0p25"]
            m, dv = ld["measurements"], ld["derived"]
            dc = dc_rows[sentinel]["derived"]
            self.assertEqual(
                op_parsed[sentinel],
                [
                    f"{m['ref_v']:.5f}",
                    f"{m['idle_min']:.5f}–{m['idle_max']:.5f}",
                    f"{dv['band_entry_us']:.3f}",
                    f"{m['ripple_pp'] * 1e3:.2f}",
                    f"{dv['fclk_mhz']:.1f}",
                    f"{dv['eta_pct']:.2f}",
                    f"{m['idle_input_a'] * 1e3:.2f}",
                    f"{dc['pgood_rise_v']:.3f} / {dc['pgood_fall_v']:.3f}",
                    f"{m['vout_at_pgood']:.3f}",
                    f"{m['hold_pgood_min']:.3f}",
                ],
                sentinel,
            )

        self.assertIn("#210", RECORD_SPEC.read_text())

    def test_spec_attributes_each_outline_and_measurement_record_to_its_gds(self):
        spec = RECORD_SPEC.read_text()
        (table,) = self._tables_under(spec, "## Which macro")
        layouts = ROOT / "layout/hv"
        streams = (
            (FORMER, layouts / "probes/routed-corners/results/measurements.json"),
            (layouts / "probes/north-vout", layouts / "experiments/shunt-repair/corners/measurements.json"),
            (layouts / "probes/bypass8-west-vout", layouts / "probes/screen-corners/west-vout/measurements.json"),
            (layouts / "probes/bypass64", layouts / "probes/bypass64/results/measurements.json"),
            (layouts / "probes/cold-start-repair/high-cold-uic",
             layouts / "probes/cold-start-repair/high-cold-uic/measurements.json"),
            (layouts, layouts / "probes/cold-start-repair/combined-high-cold-uic/measurements.json"),
        )
        self.assertEqual(len(table) - 1, len(streams))
        for row, (directory, evidence) in zip(table[1:], streams):
            with self.subTest(stream=directory.name):
                path = directory / "record.json"
                geometry = json.loads(path.read_text())
                width, height = geometry["outline_xywh_um"][2:]
                self.assertIn(f"(../{path.relative_to(ROOT).as_posix()})", row[0])
                self.assertEqual(row[1], f"`{geometry['gds_sha256'][:8]}…`")
                self.assertEqual(row[2], f"{width:.2f} × {height:.2f} µm")
                self.assertEqual(row[3], f"{width * height / 1e6:.6f} mm²")
                self.assertIn(f"(../{evidence.relative_to(ROOT).as_posix()})", row[4])
                self.assertEqual(json.loads(evidence.read_text())["gds_sha256"], geometry["gds_sha256"])

        (rows,) = self._tables_under(spec, "## 4. Run 3 specification rows")
        hv9 = next(row for row in rows if row[0] == "HV9")
        self.assertIn(table[1][3], hv9[4])

    def test_landed_hold_table_matches_both_five_corner_records(self):
        (table,) = self._tables_under(RECORD_SPEC.read_text(), "### Loaded hold on the landed pump")
        schematic = {r["sentinel"]: r["measurements"] for r in former_record()["records"]
                     if r["variant"] == "load" and r["load_a"] == 0.00025}
        path = ROOT / "layout/hv/probes/routed-corners/results/measurements.json"
        routed = json.loads(path.read_text(), object_pairs_hook=no_duplicate_keys)["results"]
        expected = []
        for corner in compare.SENTINELS:
            load = schematic[corner]
            extracted = routed[f"load-{corner}"]["measurements"]
            in_band = extracted["hold_min"] >= compare.BAND[0] and extracted["hold_max"] <= compare.BAND[1]
            expected.append([
                corner,
                f"{load['hold_min']:.5f}–{load['hold_max']:.5f}",
                f"{extracted['hold_min']:.5f}–{extracted['hold_max']:.5f}",
                "PASS" if in_band else "FAIL",
            ])
        self.assertEqual(table[1:], expected)

    def test_spec_records_run3_ruling_and_disclosures(self):
        text = RECORD_SPEC.read_text()
        self.assertIn("Status: RATIFIED", text)
        self.assertNotIn("Status: proposed\n", text)
        heading = "## 4. Run 3 specification rows"
        section = text.split(heading + "\n", 1)[1].split("\n## ", 1)[0]
        (table,) = self._tables_under(text, heading)
        rows = {row[0]: row for row in table[1:]}
        for name in ("HV2", "HV3", "HV5", "HV6", "HV7"):
            self.assertIn("nine corners", rows[name][3].lower(), name)
        for name in ("HV4", "HV8"):
            self.assertIn("five sentinels", rows[name][3].lower(), name)
        self.assertIn("8.0–9.0 V", rows["HV2"][2])
        self.assertIn("demonstrator", rows["HV2"][2])
        self.assertIn("0.25 mA", rows["HV2"][3])
        self.assertIn("forward body junction ≤ 0.30 V, zero exceedances", rows["HV6"][2])
        self.assertIn("6.0 V", rows["HV6"][2])
        self.assertNotIn("reported", " ".join(rows["HV6"]).lower())

        (disclosures,) = self._tables_under(text, "### Disclosed FAILs and Run 3 disposition")
        by_row = {row[0]: row for row in disclosures[1:]}
        hold = by_row["HV2 loaded hold"]
        forward = by_row["HV6 forward body junction"]
        reverse = by_row["HV6 reverse stress"]
        bypass = by_row["D2 reference bypass"]
        self.assertIn("**64 units**", bypass[1])
        extracted = (FORMER / "extracted.spice").read_text()
        bypass_pattern = r"^XC\d+ ref vss cap_mim_2f0_m4m5_noshield c_length=40u c_width=40u$"
        landed_units = len(re.findall(bypass_pattern, extracted, re.MULTILINE))
        self.assertIn("**FAIL**", bypass[2])
        self.assertIn(f"{landed_units} installed bypass units", bypass[2])
        self.assertIn("at least 100 mV", bypass[2])
        self.assertIn("verify the 100 mV sizing margin across all nine corners", bypass[3])
        data = former_record()
        summary = data["summary"]
        self.assertIn(data["inputs"]["design_netlist_sha256"][:12], section)
        self.assertIn(f"{summary['hold_min_v']:.5f}–{summary['hold_max_v']:.5f} V", hold[1])
        self.assertIn(f"{summary['forward_exceedances']:,} exceedances", forward[1])
        self.assertIn(f"{summary['forward_junction_max_v']:.5f} V", forward[1])
        self.assertIn(f"{summary['all_max_v']:.5f} V", rows["HV3"][4])
        release_idle = next(r for r in data["records"] if r["id"] == "hv-release-en_low")
        self.assertIn(f"{release_idle['measurements']['all_max']:.5f} V", rows["HV3"][4])
        self.assertIn(f"{compare.area((FORMER / 'charge_pump_hv.spice').read_text())['pump_total_mm2']:.6f} mm²", rows["HV9"][4])

        probes = ROOT / "layout/hv/probes"
        routed = json.loads((probes / "routed-corners/results/measurements.json").read_text(),
                            object_pairs_hook=no_duplicate_keys)
        self.assertIn(routed["gds_sha256"][:8], section)
        loads = [value for key, value in routed["results"].items() if key.startswith("load-")]
        low_line = routed["results"]["load-low_line"]["measurements"]
        self.assertIn("**FAIL** at `low_line`", hold[2])
        self.assertIn(f"{low_line['hold_min']:.5f}–{low_line['hold_max']:.5f} V", hold[2])
        self.assertIn(f"{sum(r['forward_exceedances'] for r in loads)} exceedances", forward[2])
        peak = max((r["worst_forward"] for r in loads), key=lambda e: e["value_v"])
        self.assertIn(f"{peak['value_v']:.5f} V", forward[2])
        self.assertIn(peak["instance"], forward[2])
        self.assertIn("**FAIL**", forward[2])
        self.assertEqual(sum(r["reverse_exceedances"] for r in loads), 0)
        self.assertIn("**PASS with ideal conductors**, 0 reverse exceedances", reverse[2])
        self.assertIn("physical wire resistance", reverse[3])
        self.assertNotIn("resolves #260", reverse[3])

        probe_record = json.loads((probes / "shunt-knee/probes/measurements.json").read_text(),
                                  object_pairs_hook=no_duplicate_keys)
        (landed_probe,) = (r["measurements"] for r in probe_record["probes"]
                           if r["id"] == "probe-ff_ff_ff_ff_125C_3.63V_landed_ammeters")
        fast_hot_row = by_row["HV2 fast-hot hold"][2]
        self.assertIn("**FAIL** at `ff_125c`", fast_hot_row)
        self.assertIn(f"{landed_probe['hold_min']:.5f}–{landed_probe['hold_max']:.5f} V", fast_hot_row)
        timeline = probe_record["timeline"]
        self.assertIn(f"{timeline['load_on_s'] * 1e6:g}–{timeline['load_off_s'] * 1e6:g} µs", fast_hot_row)

        added = json.loads((probes / "routed-corners/added/measurements.json").read_text(),
                           object_pairs_hook=no_duplicate_keys)
        self.assertEqual(added["gds_sha256"], routed["gds_sha256"])
        self.assertEqual({routed["wire_resistance"], added["wire_resistance"]}, {"ideal"})
        landed_hold = added["results"]["load-ff_125c"]["measurements"]
        self.assertIn(f"{landed_hold['hold_min']:.5f}–{landed_hold['hold_max']:.5f} V", fast_hot_row)
        self.assertIn("10–20 µs", fast_hot_row)
        added_loads = added["results"].values()
        self.assertIn(f"{sum(r['forward_exceedances'] for r in added_loads)} exceedances", forward[2])
        added_peak = max(r["worst_forward"]["value_v"] for r in added_loads)
        self.assertIn(f"{added_peak:.5f} V", forward[2])
        self.assertEqual(sum(r["reverse_exceedances"] for r in added_loads), 0)

        screen = json.loads((probes / "screen-corners/results/measurements.json").read_text(),
                            object_pairs_hook=no_duplicate_keys)
        for corner in screen["corners"]:
            self.assertIn(f"`{corner}`", section)
        fast_hot = screen["results"]["load-ff_125c-bypass8"]["measurements"]
        for window in ("hold", "settled"):
            self.assertIn(f"{fast_hot[window + '_min']:.5f}–{fast_hot[window + '_max']:.5f} V", section)
        self.assertIn("#271", section)
        self.assertIn("2026-12-16", section)
        early = next(r for r in data["records"] if r["id"] == "hv-high_hot-i0p25")
        self.assertFalse(early["derived"]["checks"]["pgood_low_until_8v"])
        self.assertIn(f"{early['measurements']['vout_at_pgood']:.5f} V", section)
        self.assertIn("pgood_low_until_8v", section)
        scope = text.split("## 1. Run 3 scope")[1].split("## 2.")[0]
        self.assertIn("No HV1–HV9 or D1–D3 row is statistical", scope)
        self.assertIn("T1 item 6 remains open", scope)
        self.assertIn("PGOOD readiness is outside Run 3 scope", scope)
        self.assertIn(f"{(compare.BAND[0] - low_line['hold_min']) * 1000:.1f} mV below", hold[2])
        cold = routed["results"]["load-high_cold"]["measurements"]
        self.assertIn(f"{(cold['hold_min'] - compare.BAND[0]) * 1000:.1f} mV", scope)
        repaired = record()["summary"]
        self.assertEqual(summary["pgood_dc"], repaired["pgood_dc"])
        lo, hi = repaired["pgood_dc"]["rise_v"]
        self.assertLess(hi, compare.BAND[0])
        self.assertIn(f"{lo:.5f}–{hi:.5f} V", section)
        self.assertIn(f"{min(repaired['pgood_threshold_v'].values()):.5f} V", section)

        north = json.loads((ROOT / "layout/hv/experiments/shunt-repair/corners/measurements.json").read_text())
        self.assertEqual(north["wire_resistance"], "ideal")
        peaks = {key: row["measurements"]["all_max"] for key, row in north["results"].items()
                 if key.startswith("load-")}
        worst = max(peaks, key=peaks.get)
        self.assertIn(f"{peaks[worst]:.5f} V** at `{worst.removeprefix('load-')}`", rows["HV3"][4])
        self.assertIn(f"{compare.CEILING_V - peaks[worst]:.5f} V below the ceiling", rows["HV3"][4])
        for sweep in (data, record()):
            ripple = [r["measurements"]["ripple_pp"] * 1e3 for r in sweep["records"]
                      if r["variant"] == "load" and r["load_a"] == 0.00025]
            self.assertIn(f"{min(ripple):.2f}–{max(ripple):.2f} mV", rows["HV7"][4])
        standby = [r["standby_input_a"] * 1e3 for r in summary["en_low_by_corner"].values()]
        self.assertIn(f"{min(standby):.4f}–{max(standby):.4f} mA", rows["HV8"][4])

        # Antifuse C1 contract stays a later-run integration target, not a Run 3 row.
        target = text.split("## 2. Target source")[1].split("## 3.")[0]
        self.assertIn("9.50–9.70 V at ≤ 10 µA", target)
        self.assertIn("disputed **1.8 mA** switched load", target)
        self.assertIn("provisional", target)
        self.assertIn("1.8 mA case remains unmeasured", " ".join(target.split()))
        self.assertIn("0.030 mm²", text)
        self.assertIn("later-run integration target", text.lower())
        self.assertIn("#211", text)

    def test_hv8_cold_start_from_an_unpowered_circuit_is_disclosed_as_a_fail(self):
        probes = ROOT / "layout/hv/probes"
        subprocess.run([sys.executable, str(probes / "cold-start/bench.py"), "check"], check=True, capture_output=True)
        cold = json.loads((probes / "cold-start/measurements.json").read_text(), object_pairs_hook=no_duplicate_keys)
        vpp = json.loads((probes / "external-vpp/results.json").read_text(), object_pairs_hook=no_duplicate_keys)
        text = RECORD_SPEC.read_text()
        self.assertEqual(cold["design_netlist_sha256"], former_record()["inputs"]["design_netlist_sha256"])
        (table,) = self._tables_under(text, "### Disclosed FAILs and Run 3 disposition")
        (row,) = (r for r in table[1:] if r[0] == "HV8 cold start, EN low")
        for case in ("ramp", "uic"):
            measured = cold["cases"][case]["measurements"]
            self.assertGreater(measured["idle_max"], compare.OFF_MAX_V, case)
            self.assertIn(f"{measured['idle_max']:.5f} V", row[1])
            self.assertIn(f"{measured['vout_9p5us']:.5f} V", row[1])
        for column, name in ((1, "schematic-uic"), (2, "backfeed-extracted")):
            sample = vpp["cases"][name]["measurements"]["vout_en_low_idle"]
            self.assertGreater(sample, compare.OFF_MAX_V, name)
            self.assertIn("**FAIL**", row[column])
            self.assertIn(f"{sample:.6f} V", row[column])
        (rows,) = self._tables_under(text, "## 4. Run 3 specification rows")
        (hv8,) = (r for r in rows[1:] if r[0] == "HV8")
        self.assertIn("**FAIL** at `nominal`", hv8[4])
        self.assertIn(f"{cold['cases']['ramp']['measurements']['idle_max']:.5f} V", hv8[4])

    def test_reproduction_recipes_name_the_netlist_each_one_simulates(self):
        recipes = RECORD_SPEC.read_text().split("## Reproduce\n")[1]
        frozen, live = recipes.split("**Replay of the #271 repair")
        with gzip.open(FORMER / "hv-variant.json.gz", "rt") as archive:
            bound = json.load(archive)["inputs"]["design_netlist_sha256"]
        self.assertEqual(bound, sha256_hex((FORMER / "charge_pump_hv.spice").read_bytes()))
        self.assertIn(f"`{bound[:12]}…`", frozen)
        self.assertIn("git worktree add --detach /tmp/pump-hv-dec16 e43dc4d5b9f9", frozen)
        # The #271 replay simulates the eight-unit repaired netlist, frozen since #425.
        self.assertIn(f"`{sha256_hex(replay.NETLIST.read_bytes())[:12]}…`", live)


if __name__ == "__main__":
    unittest.main()
