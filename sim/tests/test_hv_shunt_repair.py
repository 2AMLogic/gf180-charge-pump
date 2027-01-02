"""The stage-1 shunt repair with both margins (issue #271): the record replays and carries its figures."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import contextlib
import gzip
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
REPAIR = ROOT / "layout/hv/probes/shunt-repair"
DRIVE = ROOT / "layout/hv/probes/shunt-drive"
sys.path.insert(0, str(ROOT))
from sim.tests.support import hv_netlist_of, load, patch_former_design
from sim.tests.test_hv_screen_corners import altered_engine, fleet_run, report_as, units_of
from sim.tests.test_hv_shunt_drive import bench as drive_bench

PLATE_CLASS_V = 6.0
HV2_FLOOR_V = 8.0
HV2_CEILING_V = 9.0
HV3_CEILING_V = 9.5


def bench():
    """The bench with the benches it imports, apart from other screens' cached modules."""
    with patch.dict(sys.modules), patch.object(sys, "path", list(sys.path)):
        for stem in ("compare", "routed_corners_bench", "reference_bypass_bench", "bench", "screen_corners_bench",
                     "shunt_knee_bench", "shunt_repair", "shunt_probe"):
            sys.modules.pop(stem, None)
        return load("shunt_repair", REPAIR / "bench.py")


def figures(uid, record=REPAIR):
    """One probe's figures from `record` (the landed loads stay in the `shunt-drive` record)."""
    row = next(r for r in json.loads((record / "probes/measurements.json").read_text())["probes"] if r["id"] == uid)
    return row["measurements"]


def deck_rows(record):
    """The 24 us deck's results of one fleet record, `{corner: row}`."""
    return {uid.removeprefix("load-").rsplit("-", 1)[0]: row
            for uid, row in json.loads((REPAIR / record / "measurements.json").read_text())["results"].items()}


class Progress(io.StringIO):
    """A stdout that counts its flushes."""
    flushes = 0

    def flush(self):
        self.flushes += 1
        super().flush()


class RunnerStubs:
    """What the local runner calls, with the PDK and ngspice replaced. `events` lists, in call order, the model
    verification with its pin, the worker pool with its size and every launch with its unit and environment. A launch
    of `failing` exits nonzero; any other echoes its deck's title as ngspice does."""

    parent_env = {"SHUNT_TEST_MARKER": "inherited", "PDK_ROOT": "/unverified/pdk"}

    def __init__(self, pdk_root, failing=None):
        self.pdk_root, self.failing, self.events = Path(pdk_root), failing, []

    def verify(self, model_sha):
        self.events.append(("verify", dict(model_sha)))
        return Mock(path=self.pdk_root / "gf180mcuD")

    def executor(self, max_workers):
        self.events.append(("pool", max_workers))
        return ThreadPoolExecutor(max_workers)

    def launch(self, argv, cwd, **kwargs):
        failed = Path(cwd).name == self.failing
        self.events.append(("run", Path(cwd).name, kwargs["env"]))
        title = (Path(cwd) / "bench.cir").read_text().splitlines()[0].lower()
        return subprocess.CompletedProcess(argv, int(failed), stdout="" if failed else f"Circuit: {title}\n",
                                           stderr="ngspice: aborted" if failed else "")

    @contextlib.contextmanager
    def installed(self, module, out):
        """The bench `module`'s CLI running under these stubs, its progress on `out`. The real `run_spice` runs."""
        probe = module.probe
        with (
            patch.dict(os.environ, self.parent_env, clear=True),
            patch.object(probe.compare, "verify_pdk", self.verify),
            patch.object(probe, "ThreadPoolExecutor", self.executor),
            patch.dict(probe.compare.run_spice.__globals__, {"subprocess": Mock(run=self.launch)}),
            contextlib.redirect_stdout(out),
        ):
            yield


class ShuntRepair(unittest.TestCase):
    def test_the_records_replay(self):
        module = bench()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            module.main(["check"])
        rows = json.loads((REPAIR / "probes/measurements.json").read_text())["probes"]
        self.assertIn(f"Verified {len(rows)} local probes", out.getvalue())
        self.assertEqual(out.getvalue().count("routed 24 us simulations against"), len(module.FLEET_RECORDS))
        for row in rows:
            m = row["measurements"]
            self.assertAlmostEqual(m["stage1_plate_peak_v"], max(m["c1max_all"], m["c1bmax_all"]),
                                   delta=1e-5, msg=row["id"])
            self.assertAlmostEqual(m["tap_peak_v"], m["v1max_all"], delta=1e-5, msg=row["id"])

    def test_the_landed_circuit_is_returned_unchanged_and_the_diode_drive_circuits_match_the_earlier_records(self):
        module = bench()
        self.assertEqual(module.sha(module.circuit_text("landed")), module.routed.input_hashes()[
            "device_and_capacitance_netlist_sha256"])
        drive = json.loads((REPAIR.parent / "shunt-drive/probes/measurements.json").read_text())["circuit_sha256"]
        for name in ("diode_drive16",):
            self.assertEqual(module.sha(module.circuit_text(name)), drive[name.replace("16", "")], name)
        with self.assertRaisesRegex(ValueError, "unknown circuit"):
            module.circuit_text("knee")

    def test_the_measurement_lists_are_the_common_list_and_the_one_load_figure(self):
        """`gate_avg` is the repair's one measurement beyond the drive's, and the last of its load decks (#327)."""
        drive, module = drive_bench(), bench()
        for kind in module.TIMELINES:
            common, repair = drive.measures(kind), module.measures(kind)
            self.assertEqual({key: expr for key, expr in repair.items() if key != "gate_avg"}, common, kind)
            self.assertEqual(list(repair), [*common, "gate_avg"] if kind == "load" else list(common), kind)

    def test_the_drive_decks_and_record_replay_through_this_benchs_entry_points(self):
        """Both benches bring their own circuit, probe identity and measurement list to one deck renderer and one
        log verifier (#327): given the drive's, this bench's reproduce every drive deck and the drive record."""
        drive, module = drive_bench(), bench()
        with patch.object(module, "circuit_text", drive.circuit_text), patch.object(module, "measures", drive.measures):
            for circuit in drive.CIRCUITS:
                for corner in module.screen.SCREENED:
                    for kind in module.TIMELINES:
                        self.assertEqual(module.deck(corner, circuit, kind)[0], drive.deck(corner, circuit, kind)[0],
                                         (circuit, corner, kind))
            for row in json.loads((DRIVE / "probes/measurements.json").read_text())["probes"]:
                text, circuit, raw = drive.archived(drive.RESULTS, row["id"])
                self.assertEqual(module.verified(row["corner"], row["circuit"], row["kind"], circuit, text, raw),
                                 row["measurements"], row["id"])

    def test_each_bench_runs_its_local_probes_through_the_one_shared_runner(self):
        """Both benches hand their own deck and circuit functions, worker count and flush setting to one local
        runner (#401). Through each probe CLI the models are verified once with the bench's pin before any worker
        starts, every run carries its unit's deck, circuit and `PDK_ROOT`, `bench.cir` lands beside `deck.cir`, and
        the IDs print in plan order: the repair CLI flushes each one, the drive CLI does not."""
        for module, items, options, flushed in (
                (drive_bench(), ["landed@nominal", "drive@fs_m40c:start", "diode_drive@low_line"], [], False),
                (bench(), ["landed@nominal:start", "repair@ff_125c", "candidate@high_cold:start"], ["--workers", "1"],
                 True)):
            with self.subTest(bench=module.__name__), tempfile.TemporaryDirectory() as temp:
                root, out = Path(temp), Progress()
                stubs = RunnerStubs(root)
                with stubs.installed(module, out):
                    module.main(["probe", str(root / "probes"), *options, *[f"--item={item}" for item in items]])
                plan = module.plan(items)
                uids = [module.unit(corner, name, kind) for name, corner, kind in plan]
                self.assertEqual(stubs.events[:2],
                                 [("verify", module.MODEL_SHA), ("pool", int(options[1]) if options else 2)])
                expected_env = dict(stubs.parent_env, PDK_ROOT=str(root))
                self.assertCountEqual(stubs.events[2:], [("run", uid, expected_env) for uid in uids])
                self.assertEqual(out.getvalue(), "".join(f"{uid}\n" for uid in uids))
                self.assertEqual(out.flushes, len(uids) * flushed)
                for uid, (name, corner, kind) in zip(uids, plan, strict=True):
                    folder = root / "probes" / uid
                    deck = (folder / "deck.cir").read_text()
                    self.assertEqual(deck, module.deck(corner, name, kind)[0], uid)
                    self.assertEqual((folder / "charge_pump_hv.spice").read_bytes(), module.circuit_text(name), uid)
                    self.assertEqual((folder / "bench.cir").read_text(), deck, uid)
                    self.assertEqual((folder / "log.txt").read_text(), f"Circuit: {deck.splitlines()[0].lower()}\n\n", uid)
                    self.assertEqual(sorted(p.name for p in folder.iterdir()),
                                     ["bench.cir", "charge_pump_hv.spice", "deck.cir", "log.txt"], uid)

    def test_a_failed_local_probe_raises_from_the_cli_naming_its_unit(self):
        """A nonzero ngspice exit raises out of each probe CLI as the `ValueError` naming its unit, after the IDs ahead
        of it printed in order and none behind it. The failed unit keeps its deck and circuit but writes no log."""
        for module, items in ((drive_bench(), ["landed@nominal", "drive@fs_m40c", "diode_drive@low_line:start"]),
                              (bench(), ["landed@nominal:start", "candidate@high_cold", "repair@low_line"])):
            with self.subTest(bench=module.__name__), tempfile.TemporaryDirectory() as temp:
                root, out = Path(temp), io.StringIO()
                uids = [module.unit(corner, name, kind) for name, corner, kind in module.plan(items)]
                with RunnerStubs(root, failing=uids[1]).installed(module, out), \
                        self.assertRaisesRegex(ValueError, f"^Incomplete {uids[1]}:"):
                    module.main(["probe", str(root / "probes"), *[f"--item={item}" for item in items]])
                self.assertEqual(out.getvalue(), f"{uids[0]}\n")
                self.assertEqual(sorted(p.name for p in (root / "probes" / uids[0]).iterdir()),
                                 ["bench.cir", "charge_pump_hv.spice", "deck.cir", "log.txt"])
                self.assertEqual(sorted(p.name for p in (root / "probes" / uids[1]).iterdir()),
                                 ["bench.cir", "charge_pump_hv.spice", "deck.cir"])

    def unpack(self, record, uid, folder):
        """Write the archived probe `uid` of `record` into `folder` as the local runner leaves it."""
        folder.mkdir(parents=True)
        for suffix, name in (("cir", "deck.cir"), ("spice", "charge_pump_hv.spice"), ("log", "log.txt")):
            (folder / name).write_bytes(gzip.decompress((record / f"{uid}.{suffix}.gz").read_bytes()))
        return folder

    def test_each_bench_collects_its_archive_through_the_one_shared_collector(self):
        """Each collect CLI rebuilds its committed record from the unpacked probes, given in reverse, into an existing
        directory whose other files it leaves alone (#428)."""
        for module in (drive_bench(), bench()):
            with self.subTest(bench=module.__name__), tempfile.TemporaryDirectory() as temp:
                record, output = module.RESULTS, Path(temp) / "record"
                uids = [row["id"] for row in json.loads((record / "measurements.json").read_text())["probes"]]
                folders = [self.unpack(record, uid, Path(temp) / "in" / uid) for uid in reversed(uids)]
                output.mkdir()
                (output / "measurements.json").write_text("stale")
                (output / "notes.txt").write_text("kept")
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    module.main(["collect", *map(str, folders), "--output", str(output)])
                self.assertIn(f"Verified {len(uids)} local probes", out.getvalue())
                self.assertEqual((output / "measurements.json").read_bytes(), (record / "measurements.json").read_bytes())
                self.assertEqual({p.name for p in output.iterdir()}, {p.name for p in record.iterdir()} | {"notes.txt"})
                self.assertEqual((output / "notes.txt").read_text(), "kept")
                for uid in uids:
                    self.assertEqual(module.archived(output, uid), module.archived(record, uid), uid)
                    self.assertEqual((output / f"{uid}.log.gz").read_bytes()[4:8], bytes(4), "gzip carries a timestamp")

    def test_each_collector_keeps_its_own_folder_matching_and_refuses_before_writing(self):
        """An unknown circuit tag with a digit is skipped by the drive collector and refused by the repair one. Each
        refuses an unknown circuit or corner, a repeated probe, another probe's log and an empty set, writing nothing."""
        for module, skips_digits in ((drive_bench(), True), (bench(), False)):
            with self.subTest(bench=module.__name__), tempfile.TemporaryDirectory() as temp:
                root, record = Path(temp), module.RESULTS
                uid, other = [row["id"] for row in json.loads((record / "measurements.json").read_text())["probes"]][:2]
                good = self.unpack(record, uid, root / "in" / uid)
                again = self.unpack(record, uid, root / "again" / uid)
                swapped = self.unpack(record, uid, root / "swapped" / uid)
                (swapped / "log.txt").write_bytes(gzip.decompress((record / f"{other}.log.gz").read_bytes()))
                digit, notes = root / "other9-ff_125c", root / "Notes"
                refused = [([good, root / "other-ff_125c"], "^other-ff_125c: unknown circuit or corner$"),
                           ([good, root / "landed-nowhere"], "^landed-nowhere: unknown circuit or corner$"),
                           ([good, again], f"^probe {uid} is collected twice$"),
                           ([swapped], f"^{uid}: log does not name the deck$"),
                           ([notes], "^no probes to collect$")]
                skipped = [notes]
                if skips_digits:
                    skipped.append(digit)
                else:
                    refused.append(([good, digit], "^other9-ff_125c: unknown circuit or corner$"))
                for folders, message in refused:
                    with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                        module.collect(folders, root / "refused")
                    self.assertFalse((root / "refused").exists(), message)
                with contextlib.redirect_stdout(io.StringIO()):
                    document = module.collect([*skipped, good], root / "record")
                self.assertEqual([row["id"] for row in document["probes"]], [uid])

    def test_the_repair_edits_are_in_its_circuit_and_in_no_earlier_one(self):
        module = bench()
        landed, repair = (module.circuit_text(name).decode() for name in ("landed", "repair"))
        self.assertIn("xsh1_cs", repair)
        self.assertNotIn("xsh1_cs", landed)
        self.assertEqual(len(re.findall(r"^XD\d+ xsh1_cs xsh1_cs vss vss nfet_06v0 ", repair, re.M)), 40)
        self.assertEqual(len(re.findall(r"^XM\d+ v1 xsh1_gate xsh1_cs vss nfet_06v0 ", repair, re.M)), 40)
        self.assertEqual(len(re.findall(r"^XM\d+ v1 xsh1_gate vss vss nfet_06v0 ", repair, re.M)), 0)
        self.assertNotIn("xsh1_gate v1 cap_mim", repair)
        self.assertEqual(landed.count("xsh1_gate v1 cap_mim"), 2)
        self.assertIn("XR294 vout xsh2_xhi_m vss ppolyf_u_1k_6p0 r_length=32U", repair)
        self.assertIn("r_length=30U", [line.split()[-2] for line in landed.splitlines() if line.startswith("XR294 ")])
        for name, copies in (("landed", 12), ("diode_drive16", 16), ("repair", 24)):
            devices = module.deck("ff_125c", name)[1].devices.values()
            actual = Counter((model, *pins) for model, pins in devices if pins[2] in ("xdut.clka", "xdut.clkb")
                             and pins[1] in ("xdut.xosc_a1", "xdut.xosc_b1"))
            expected = {(model, supply, f"xdut.xosc_{phase}1", f"xdut.clk{phase}", supply): copies
                        for phase in "ab" for model, supply in (("pfet_03v3", "xdut.vr"), ("nfet_03v3", "0"))}
            self.assertEqual(actual, expected, name)
        for name, fingers in (("landed", 2), ("diode_drive16_p6x2", 4), ("repair", 6)):
            devices = module.deck("ff_125c", name)[1].devices.values()
            actual = Counter((model, *pins) for model, pins in devices
                             if model == "pfet_06v0" and pins[3] == "xdut.v1" and pins[0].startswith("xdut.c1"))
            self.assertEqual(set(actual.values()), {fingers}, name)
            self.assertEqual(len(actual), 2, name)

    def test_the_diode_with_sixteen_copies_exceeds_the_cold_start_limit_and_the_repair_does_not(self):
        self.assertGreater(figures("diode_drive16-fs_m40c-start")["stage1_plate_peak_v"], PLATE_CLASS_V)
        self.assertLess(figures("candidate-fs_m40c-start")["stage1_plate_peak_v"], PLATE_CLASS_V)
        rows = json.loads((REPAIR / "probes/measurements.json").read_text())["probes"]
        for row in rows:
            if row["circuit"] == "repair":
                self.assertLess(row["measurements"]["stage1_plate_peak_v"], PLATE_CLASS_V, row["id"])

    def test_the_repair_clears_the_floor_at_every_probed_corner_and_the_ceiling_too(self):
        rows = json.loads((REPAIR / "probes/measurements.json").read_text())["probes"]
        holds = {row["corner"]: row["measurements"] for row in rows if row["circuit"] == "repair" and row["kind"] == "load"}
        self.assertEqual(set(holds), set(bench().screen.SCREENED))
        for corner, m in holds.items():
            self.assertGreater(m["hold_min"], HV2_FLOOR_V, corner)
            self.assertLess(m["hold_max"], HV2_CEILING_V, corner)
            self.assertLess(m["outmax_all"], HV3_CEILING_V, corner)
        landed = figures("landed-ff_125c", DRIVE)
        self.assertLess(landed["hold_min"], HV2_FLOOR_V)
        self.assertLess(figures("landed-low_line", DRIVE)["hold_min"], HV2_FLOOR_V)
        self.assertGreater(holds["ff_125c"]["hold_min"] - landed["hold_min"], 0.3)

    def test_candidate_misses_high_cold_on_the_24_us_deck(self):
        candidate, repair = deck_rows("results-candidate"), deck_rows("results")
        self.assertEqual(set(candidate), set(repair))
        self.assertLess(candidate["high_cold"]["measurements"]["hold_min"], HV2_FLOOR_V)
        self.assertGreater(candidate["ff_125c"]["measurements"]["hold_min"], HV2_FLOOR_V)

    def test_the_repair_clears_the_floor_on_the_24_us_deck_without_a_reverse_exceedance(self):
        repair = deck_rows("results")
        for corner, row in repair.items():
            m = row["measurements"]
            self.assertGreater(m["hold_min"], HV2_FLOOR_V, corner)
            self.assertLess(m["hold_max"], HV2_CEILING_V, corner)
            self.assertLess(m["all_max"], HV3_CEILING_V, corner)
            self.assertEqual(row["reverse_exceedances"], 0, corner)
        self.assertGreater(repair["ff_125c"]["measurements"]["hold_min"] - HV2_FLOOR_V, 0.1)
        self.assertGreater(repair["low_line"]["measurements"]["hold_min"] - HV2_FLOOR_V, 0.05)

    def test_the_output_divider_lifts_the_regulated_corner_and_leaves_the_resistance_bound_alone(self):
        module = bench()
        self.assertGreater(figures("repair-high_cold")["hold_min"], figures("candidate-high_cold")["hold_min"] + 0.15)
        pairs = module.deck("high_cold", "repair")[1]
        for row in json.loads((REPAIR / "results/measurements.json").read_text())["results"].values():
            self.assertEqual(row["reverse_failures"], [])

    def test_swapped_circuit_and_timeline_logs_are_refused(self):
        module = bench()
        text, circuit, _ = module.archived(module.RESULTS, "repair-ff_125c")
        for uid in ("candidate-ff_125c", "repair-ff_125c-start"):
            raw = module.archived(module.RESULTS, uid)[2]
            with self.subTest(uid=uid), self.assertRaisesRegex(ValueError, "log does not name the deck"):
                module.verified("ff_125c", "repair", "load", circuit, text, raw)

    def test_a_tampered_log_is_refused(self):
        module = bench()
        archived = module.archived

        def tampered(directory, uid):
            text, circuit, raw = archived(directory, uid)
            if uid == "repair-ff_125c":
                raw += b"\n"
            return text, circuit, raw

        with patch.object(module, "archived", tampered), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(ValueError, "archived deck, circuit or log differs"):
                module.check()

    def test_recorded_inputs_are_verified(self):
        module = bench()
        for field in ("landed_gds_sha256", "landed_device_and_capacitance_netlist_sha256"):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as temp:
                record = json.loads((module.RESULTS / "measurements.json").read_text())
                record[field] = "0" * 64
                (Path(temp) / "measurements.json").write_text(json.dumps(record))
                with self.assertRaisesRegex(ValueError, "recorded inputs differ"):
                    module.check(temp)

    def test_the_fleet_decks_screen_each_circuit_s_own_pairs_and_a_wrong_inventory_is_refused(self):
        """Each fleet circuit's pairs carry its own inventory and screen its own 24 us decks; rendered between
        landed ones they leave the landed deck byte-identical, and a wrong inventory is still refused."""
        module = bench()
        landed = module.routed.deck("high_cold", "load")
        for name in module.FLEET_RECORDS:
            with self.subTest(circuit=name):
                pairs = module.pairs(name)
                self.assertEqual((len(pairs.devices), len(pairs.caps), len(pairs.bipolar)), module.inventory(name))
                self.assertIn("xdut.xd0", pairs.devices)
                self.assertIn("xdut.xd39", pairs.devices)
                for corner in module.FLEET_CORNERS:
                    self.assertEqual(module.fleet_deck(corner, name),
                                     module.routed.deck(corner, "load", point=module.point(corner), pairs=pairs))
                    self.assertEqual(module.routed.deck("high_cold", "load"), landed)
        with patch.object(module, "inventory", lambda name: (267, 151, 10)), \
                self.assertRaisesRegex(ValueError, "inventory"):
            module.pairs("repair")

    def test_a_tampered_fleet_log_is_refused(self):
        module = bench()
        read = module.routed.read_case

        def tampered(corner, mode, log, pairs=None):
            return dict(read(corner, mode, log, pairs), hold_min=0.0)

        with patch.object(module.routed, "read_case", tampered), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(ValueError, "archived log, deck or measurements differ"):
                module.check_fleet("repair")

    def test_default_replay_requires_the_committed_probe_ids(self):
        module = bench()
        record = json.loads((module.RESULTS / "measurements.json").read_text())
        rows = record["probes"]
        with tempfile.TemporaryDirectory() as temp, patch.object(module, "RESULTS", Path(temp)):
            for invalid in ([], rows[:-1], rows[:-1] + rows[:1], rows + rows[:1]):
                with self.subTest(count=len(invalid)):
                    (Path(temp) / "measurements.json").write_text(json.dumps(dict(record, probes=invalid)))
                    with self.assertRaisesRegex(ValueError, "probe"):
                        module.main(["check"])
            row = rows[0]
            for artifact in (REPAIR / "probes").glob(row["id"] + ".*.gz"):
                shutil.copy(artifact, temp)
            (Path(temp) / "measurements.json").write_text(json.dumps(dict(record, probes=[row])))
            with contextlib.redirect_stdout(io.StringIO()):
                module.check(temp)

    def test_default_replay_requires_both_fleet_records(self):
        module = bench()
        for missing in module.FLEET_RECORDS.values():
            with self.subTest(missing=missing), tempfile.TemporaryDirectory() as temp:
                for name in module.FLEET_RECORDS.values():
                    if name != missing:
                        (Path(temp) / name).symlink_to(REPAIR / name, target_is_directory=True)
                with patch.object(module, "HERE", Path(temp)), patch.object(module, "check"), \
                        contextlib.redirect_stdout(io.StringIO()), self.assertRaises(FileNotFoundError) as failure:
                    module.main(["check"])
                self.assertEqual(Path(failure.exception.filename), Path(temp) / missing / "measurements.json")

    def test_collect_fleet_writes_the_requested_directory(self):
        """Each fleet record rebuilds from its archived logs, and a staged `measurements.json` the standalone replay
        rejects, only its engine changed, is refused before the rename and publishes nothing."""
        module = bench()
        for name, folder in module.FLEET_RECORDS.items():
            with self.subTest(circuit=name), tempfile.TemporaryDirectory() as temp:
                archive = REPAIR / folder
                corners = {module.fleet_id(c, name): c for c in module.FLEET_CORNERS}
                run = fleet_run(Path(temp) / "run", corners, module.circuit_text(name),
                                lambda uid: module.fleet_deck(corners[uid], name),
                                lambda uid: gzip.decompress((archive / f"{uid}.log.gz").read_bytes()))
                command = ["collect-fleet", str(run), "--circuit", name, "--output"]
                rejected = Path(temp) / "rejected"
                with altered_engine(module, "ngspice 46"), contextlib.redirect_stdout(io.StringIO()), \
                        self.assertRaisesRegex(ValueError, "^recorded inputs differ$"):
                    module.main([*command, str(rejected)])
                self.assertFalse(rejected.exists(), "a rejected collection published its directory")
                output = Path(temp) / "collected"
                with contextlib.redirect_stdout(io.StringIO()):
                    module.main([*command, str(output)])
                self.assertEqual((output / "measurements.json").read_bytes(), (archive / "measurements.json").read_bytes())

    def test_the_fleet_run_may_report_any_screened_corner_but_the_record_needs_the_four_recorded_ones(self):
        """`read_run` accepts the nine screened corners' unit IDs, so a run that also lost a screened corner outside
        `FLEET_CORNERS` still publishes the committed record; a unit of the other circuit is refused by name even
        when it failed, a local run is refused, and neither publishes anything."""
        module = bench()
        for name, folder in module.FLEET_RECORDS.items():
            other = next(circuit for circuit in module.FLEET_RECORDS if circuit != name)
            with self.subTest(circuit=name), tempfile.TemporaryDirectory() as temp:
                archive = REPAIR / folder
                corners = {module.fleet_id(c, name): c for c in module.FLEET_CORNERS}
                run = fleet_run(Path(temp) / "run", corners, module.circuit_text(name),
                                lambda uid: module.fleet_deck(corners[uid], name),
                                lambda uid: gzip.decompress((archive / f"{uid}.log.gz").read_bytes()))
                units = units_of(run)
                self.assertNotIn("high_hot", module.FLEET_CORNERS)
                self.assertIn("high_hot", module.screen.SCREENED)
                lost = {"id": module.fleet_id("high_hot", name), "status": "error", "diagnostics": "batch_shard_unfinished"}
                with report_as(run, units=[*units, lost]), contextlib.redirect_stdout(io.StringIO()):
                    module.collect_fleet(run, name, Path(temp) / "collected")
                self.assertEqual((Path(temp) / "collected/measurements.json").read_bytes(),
                                 (archive / "measurements.json").read_bytes())
                for n, (changes, message) in enumerate((
                        ({"units": [*units, {"id": module.fleet_id("high_hot", other), "status": "error"}]},
                         f"^unknown unit load-high_hot-{other}$"),
                        ({"backend": "local"}, "^a batch fleet report is required$"))):
                    output = Path(temp) / f"refused-{n}"
                    with self.subTest(refused=n), report_as(run, **changes), self.assertRaisesRegex(ValueError, message):
                        module.collect_fleet(run, name, output)
                    self.assertFalse(output.exists(), "a refused collection published its directory")

    def test_readme_tables_carry_the_measured_figures(self):
        module = bench()
        readme = (REPAIR / "README.md").read_text().replace("**", "")
        for corner in module.screen.SCREENED:
            label = f"`{corner}`"
            if corner in module.screen.CORNERS:
                pt = module.point(corner)
                label = f"`{pt.mos}`, {pt.temp:g} °C".replace("-", "\u2212")
            m = figures(f"repair-{corner}")
            self.assertIn(f" | ".join([label, f"{m['hold_min']:.5f}–{m['hold_max']:.5f}"]), readme, corner)
            start = figures(f"repair-{corner}-start")
            self.assertIn(f" | ".join([label, f"{figures(f'landed-{corner}-start')['stage1_plate_peak_v']:.5f}",
                                       f"{start['stage1_plate_peak_v']:.5f}"]), readme, corner)
        for corner, row in deck_rows("results").items():
            pt = module.point(corner)
            label = f"`{pt.mos}`, {pt.temp:g} °C".replace("-", "\u2212") if corner in module.screen.CORNERS else f"`{corner}`"
            candidate, m = deck_rows("results-candidate")[corner]["measurements"], row["measurements"]
            needle = f"{candidate['hold_min']:.5f}–{candidate['hold_max']:.5f} | {m['hold_min']:.5f}–{m['hold_max']:.5f} |"
            self.assertEqual(sum(line.startswith(f"| {label}") and needle in line for line in readme.splitlines()), 1, corner)
        historical = json.loads((REPAIR.parent / "screen-corners/results/measurements.json").read_text())
        for corner, bypass in (("ff_125c", "bypass0"), ("fs_m40c", "bypass8")):
            m = historical["results"][f"load-{corner}-{bypass}"]["measurements"]
            self.assertIn(f"{m['hold_min']:.5f}–{m['hold_max']:.5f} ({bypass}¹)", readme)
        self.assertIn(historical["gds_sha256"][:12], readme)
        for name in ("diode_drive16_fast", "candidate"):
            m = figures(f"{name}-ff_125c")
            self.assertIn(f"{m['clka_max'] - m['clka_min']:.5f} V", readme)

    def test_the_patch_reproduces_the_archived_netlist_which_is_the_landed_design(self):
        """The patch turns the former generator into one that writes `repair.spice`, the netlist the design now commits."""
        with tempfile.TemporaryDirectory() as temp:
            netlist = hv_netlist_of(patch_former_design(temp, REPAIR / "repair.patch"))
            self.assertEqual(netlist.read_bytes(), (REPAIR / "repair.spice").read_bytes())
            # Compare each side of the routed midpoint, including its orientation.
            from layout import generate_layout

            def segments(text):
                _, devices, _, _ = generate_layout.flatten(text.lower(), "charge_pump_hv", allow_ldmos=True)
                result = []
                for device in devices:
                    pins = tuple(map(generate_layout.label_of, device.nets))
                    if device.model == "ppolyf_u_1k_6p0" and "xsh2_xhi_m" in pins:
                        result.append((pins, device.length, device.width))
                return sorted(result)

            include = gzip.decompress((REPAIR / "probes/repair-ff_125c.spice.gz").read_bytes())
            measured = segments(include.decode())
            self.assertEqual(len(measured), 2)
            self.assertEqual(segments(netlist.read_text()), measured)
        for flag in ((), ("--hv",)):
            result = subprocess.run([sys.executable, str(ROOT / "design/generate_netlist.py"), *flag, "--check"],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
        # The repair is the design as it stood at eight reference bypass units (issue #425 raised it to 64).
        self.assertEqual((ROOT / "layout/hv/probes/bypass8-west-vout/design/charge_pump_hv.spice").read_bytes(),
                         (REPAIR / "repair.spice").read_bytes())


if __name__ == "__main__":
    unittest.main()
