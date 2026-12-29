"""The landed pump at the four 3.63 V corners outside the sentinel set (issue #271): its 24 µs HV2 and HV3
baselines on its own extraction, the fleet record that carries them, and the documents that quote it."""

import contextlib
import gzip
import io
import json
import runpy
import shutil
import sys
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
HV = ROOT / "layout/hv"
FORMER = HV / "probes/former-macro"
ROUTED = HV / "probes/routed-corners"
BYPASS = HV / "probes/reference-decap"
SCREEN = HV / "probes/screen-corners"
DRIVE = HV / "probes/shunt-drive"
SPEC = ROOT / "spec/0004-hv-stress-screen-corners.md"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "sim"))
from harness import ngspice_screen  # noqa: E402
from sim.tests.support import load  # noqa: E402
from sim.tests.test_hv_screen_corners import CHECKED_INPUTS, ROUTED_BATCH, changed_input, fleet_run  # noqa: E402

ADDED = ("ff_25c", "ff_125c", "fs_m40c", "sf_m40c")
#: The corner whose hold misses the HV2 floor on the landed macro.
MISSING = "ff_125c"
FLOOR_V, CEILING_V = 8.0, 9.5
ARCHIVES = (("results", "check"), ("added", "check-added"))
WIRE_MODEL = {"wire_resistance": "ideal", "wire_capacitance_corner": "nominal"}
MISSTATED = {"wire_resistance": "extracted", "wire_capacitance_corner": "worst"}


def load_bench():
    """The routed bench with the HV `compare` it imports, apart from other screens' cached modules."""
    with patch.dict(sys.modules), patch.object(sys, "path", list(sys.path)):
        # A cached topology-compare/compare.py would mask the bench's hv-variant/compare.py.
        for stem in ("compare", "routed_corners_bench", "bench"):
            sys.modules.pop(stem, None)
        return load("routed_bench_added", ROUTED / "bench.py")


def record():
    return json.loads((ROUTED / "added/measurements.json").read_text())


def label(corner):
    """The name the records give a corner in prose and in their tables: `ff`, 125 °C."""
    mos, temp = corner.split("_")
    return f"`{mos}`, {temp.removesuffix('c').replace('m', '\u2212')} °C"


def hold(row):
    m = row["measurements"]
    return f"{m['hold_min']:.5f}–{m['hold_max']:.5f}"


def verdict(row):
    """HV2 on the whole hold at 250 µA, as `spec/hv-variant.md` states the row."""
    m = row["measurements"]
    return "pass" if FLOOR_V <= m["hold_min"] <= m["hold_max"] <= 9.0 else "**FAIL**"


def landed_run(root):
    """A batch run of the four added corners on the landed circuit as the fleet writes one, from the committed logs."""
    bench = load_bench()
    return fleet_run(root, [f"load-{corner}" for corner in ADDED], gzip.decompress(bench.NETLIST.read_bytes()),
                     lambda uid: bench.deck(uid.removeprefix("load-"), "load"),
                     lambda uid: gzip.decompress((ROUTED / "added" / f"{uid}.log.gz").read_bytes()))


class SameBench(unittest.TestCase):
    def setUp(self):
        self.bench = load_bench()

    def test_every_added_deck_is_the_routed_load_deck_at_that_corner(self):
        """The corner head differs; the models, the screen and the 3.63 V stimulus are the routed bench's own."""
        bench, compare = self.bench, self.bench.compare
        reference = bench.deck("high_cold", "load")
        tail = lambda text: text[text.index(".options method=gear"):]
        for corner in ADDED:
            deck, point = bench.deck(corner, "load"), bench.corner_point(corner)
            lines = deck.splitlines()
            with self.subTest(corner=corner):
                self.assertEqual(point, compare.Point(*bench.ADDED[corner]))
                self.assertEqual(deck, bench.deck(corner, "load", point=point))
                self.assertEqual(lines[0], f"* HV variant: load {point.key()}")
                self.assertEqual([line for line in lines if line.startswith(".lib ")][:4], [
                    f'.lib "{compare.FLEET_MODELS}/sm141064.ngspice" {section}' for section in point.sections()])
                self.assertIn(f".temp {point.temp}", lines)
                self.assertIn(f'.lib "{compare.FLEET_MODELS}/{compare.HV_MODELS}" {point.mos}', lines)
                self.assertEqual(tail(deck).replace(f'{compare.HV_MODELS}" {point.mos}',
                                                    f'{compare.HV_MODELS}" ff'), tail(reference))
        self.assertEqual({bench.corner_point(corner).vin for corner in ADDED}, {3.63})
        self.assertEqual({bench.corner_point(corner).temp for corner in ADDED}, {-40, 25, 125})
        # A sentinel still reads from its own table, and the sentinel record's cases are apart from the added ones.
        self.assertEqual(bench.corner_point("high_cold"), compare.Point(*compare.SENTINELS["high_cold"]))
        self.assertFalse(bench.CASES & bench.ADDED_CASES)

    def test_the_added_decks_are_the_ones_that_screened_the_earlier_circuit(self):
        """The same four decks ran on the earlier macro for the bypass study, so only the circuit tells the two
        records apart."""
        study = json.loads((SCREEN / "results/measurements.json").read_text())["results"]
        for corner in ADDED:
            with self.subTest(corner=corner):
                self.assertEqual(sha256(self.bench.deck(corner, "load").encode()).hexdigest(),
                                 study[f"load-{corner}-bypass0"]["deck_sha256"])

    def test_render_added_writes_the_landed_circuit_and_one_request_with_the_routed_fleet_settings(self):
        bench = self.bench
        with patch.object(ngspice_screen, "verify_pdk"), tempfile.TemporaryDirectory() as temp:
            bench.render_added(Path(temp))
            request = json.loads((Path(temp) / "request.json").read_text())
            self.assertEqual(request["batch"], ROUTED_BATCH)
            self.assertEqual([deck["id"] for deck in request["decks"]], [f"load-{corner}" for corner in ADDED])
            self.assertEqual({deck["timeout_s"] for deck in request["decks"]}, {3600})
            self.assertEqual((Path(temp) / "decks/charge_pump_hv.spice").read_bytes(),
                             gzip.decompress(bench.NETLIST.read_bytes()))
            for deck in request["decks"]:
                corner = deck["deck"].removesuffix(".cir").removeprefix("decks/load-")
                self.assertEqual(sha256((Path(temp) / deck["deck"]).read_bytes()).hexdigest(),
                                 sha256(bench.deck(corner, "load").encode()).hexdigest())

    def test_every_bench_reads_the_same_four_corners(self):
        """`../reference-decap` and `../screen-corners` screened these corners before the landed record existed."""
        with patch.dict(sys.modules), patch.object(sys, "path", list(sys.path)):
            for stem in ("compare", "routed_corners_bench", "bench"):
                sys.modules.pop(stem, None)
            bypass = load("reference_bypass_added", BYPASS / "bench.py")
        self.assertIs(bypass.EXTRA_CORNERS, bypass.routed.ADDED)
        self.assertEqual(bypass.EXTRA_CORNERS, self.bench.ADDED)
        study = json.loads((SCREEN / "results/measurements.json").read_text())
        self.assertEqual(study["corners"], {name: list(values) for name, values in self.bench.ADDED.items()})
        self.assertEqual(self.bench.added_environment(), {"corners": study["corners"]})

    def test_the_commands_render_collect_and_check_the_added_record(self):
        """`render-added`, `check-added` and `collect-added` are the three commands of the record's Reproduce."""
        with tempfile.TemporaryDirectory() as temp, contextlib.redirect_stdout(io.StringIO()) as out:
            root = Path(temp)
            run = landed_run(root / "run")
            for argv in (["render-added", str(root / "fleet")],
                         ["collect-added", str(run), "--output", str(root / "collected")],
                         ["check-added", str(root / "collected")],
                         ["check-added"]):
                with self.subTest(command=argv[0]), patch.object(sys, "argv", ["bench.py", *argv]), \
                        patch.dict(sys.modules), patch.object(sys, "path", list(sys.path)), \
                        patch.object(ngspice_screen, "verify_pdk"):
                    for stem in ("compare", "routed_corners_bench", "bench"):
                        sys.modules.pop(stem, None)
                    runpy.run_path(str(ROUTED / "bench.py"), run_name="__main__")
            # The collector verifies the staged directory once; each `check-added` verifies once more.
            self.assertEqual(out.getvalue().count("Verified 4 routed simulations against the GDS, model, decks and "
                                                  "logs."), 3)
            self.assertEqual((root / "collected/measurements.json").read_bytes(),
                             (ROUTED / "added/measurements.json").read_bytes())
            self.assertEqual([deck["id"] for deck in json.loads((root / "fleet/request.json").read_text())["decks"]],
                             [f"load-{corner}" for corner in ADDED])


class Record(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bench = load_bench()
        cls.document = record()

    def row(self, corner):
        return self.document["results"][f"load-{corner}"]

    def test_the_record_replays(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.bench.check_added()
        self.assertIn("Verified 4 routed simulations against the GDS, model, decks and logs.", out.getvalue())
        self.assertEqual(set(self.document["results"]), self.bench.ADDED_CASES)

    def test_the_record_is_bound_to_the_landed_extraction(self):
        """The same GDS and circuit as the five sentinels' record, read back from the extraction record."""
        bench, document = self.bench, self.document
        sentinels = json.loads((ROUTED / "results/measurements.json").read_text())
        self.assertEqual(document["gds_sha256"], sha256((FORMER / "charge_pump_hv.gds").read_bytes()).hexdigest())
        self.assertEqual(document["device_and_capacitance_netlist_sha256"],
                         sha256(gzip.decompress(bench.NETLIST.read_bytes())).hexdigest())
        self.assertEqual({key: document[key] for key in ("gds_sha256", "device_and_capacitance_netlist_sha256")},
                         bench.input_hashes())
        for key in ("gds_sha256", "device_and_capacitance_netlist_sha256", "wire_resistance",
                    "wire_capacitance_corner", "engine", "pdk_model_hashes_on_submit_host"):
            self.assertEqual(document[key], sentinels[key], key)
        self.assertEqual(document["corners"], {name: list(values) for name, values in bench.ADDED.items()})
        self.assertEqual(document["pdk_model_hashes_on_submit_host"], bench.compare.ALL_MODEL_SHA)
        self.assertEqual(document["engine"], "ngspice 47")

    def test_fast_hot_fails_hv2_and_the_other_three_added_corners_pass(self):
        """HV2 is the whole 10–20 µs hold at 250 µA inside 8.0–9.0 V; the hot fast corner misses it on the landed
        macro, as it did on the earlier one."""
        rows = {corner: self.row(corner) for corner in ADDED}
        self.assertEqual({corner: verdict(row) for corner, row in rows.items()},
                         {"ff_25c": "pass", "ff_125c": "**FAIL**", "fs_m40c": "pass", "sf_m40c": "pass"})
        missing = rows[MISSING]["measurements"]
        self.assertLess(missing["hold_min"], FLOOR_V - 0.1)
        self.assertLess(missing["settled_max"], FLOOR_V)
        self.assertLess(missing["settled_min"], missing["hold_min"] + 0.01)
        self.assertEqual(min(rows, key=lambda corner: rows[corner]["measurements"]["hold_min"]), MISSING)
        for corner, row in rows.items():
            if corner != MISSING:
                self.assertGreater(row["measurements"]["hold_min"], FLOOR_V, corner)
                self.assertLess(row["measurements"]["settled_min"], row["measurements"]["hold_min"] + 0.05, corner)

    def test_hv3_passes_at_all_four_added_corners(self):
        for corner in ADDED:
            with self.subTest(corner=corner):
                m = self.row(corner)["measurements"]
                self.assertLessEqual(m["all_max"], CEILING_V)
                self.assertLess(m["hold_max"], 9.0)
                self.assertLessEqual(m["release_peak"], m["all_max"])

    def test_no_device_exceeds_a_reverse_bound_at_the_added_corners(self):
        """The landed macro carries the reference bypass that cleared these corners on the earlier circuit."""
        for corner in ADDED:
            with self.subTest(corner=corner):
                row = self.row(corner)
                self.assertEqual((row["reverse_exceedances"], row["reverse_failures"]), (0, []))

    def test_the_forward_miss_is_the_disclosed_one(self):
        for corner in ADDED:
            with self.subTest(corner=corner):
                row = self.row(corner)
                self.assertGreater(row["forward_exceedances"], 0)
                self.assertEqual(row["worst_forward"]["bound_v"], 0.30)
                self.assertEqual(row["worst_forward"]["metric"], "db_forward")
        worst = max(ADDED, key=lambda corner: self.row(corner)["worst_forward"]["value_v"])
        self.assertEqual(worst, "fs_m40c")
        forwards = [self.row(corner)["forward_exceedances"] for corner in ADDED]
        self.assertEqual((min(forwards), max(forwards), sum(forwards)), (88, 104, 368))
        spec = " ".join(SPEC.read_text().split())
        readme = " ".join((FORMER / "README.md").read_text().split())
        self.assertIn(f"88–104 exceedances per case, the worst {self.row(worst)['worst_forward']['value_v']:.5f} V "
                     f"on `XM258` against 0.30 V", spec)
        self.assertIn(f"counts {sum(forwards)} forward and 0 reverse-bound exceedances, the largest forward "
                      f"{self.row(worst)['worst_forward']['value_v']:.5f} V at {label(worst)} on "
                      f"`{self.row(worst)['worst_forward']['instance']}`", readme)

    def test_the_landed_extraction_reads_within_30_mV_of_the_earlier_one_at_every_added_corner(self):
        """Against the bypass study on the earlier macro, the landed hold moves by at most 26.1 mV at the four
        corners."""
        study = json.loads((SCREEN / "results/measurements.json").read_text())["results"]
        for corner in ADDED:
            landed, earlier = self.row(corner)["measurements"], study[f"load-{corner}-bypass8"]["measurements"]
            with self.subTest(corner=corner):
                for key in ("hold_min", "hold_max", "settled_min", "settled_max"):
                    self.assertLess(abs(landed[key] - earlier[key]), 0.03, key)
                self.assertLess(abs(landed["all_max"] - earlier["all_max"]), 0.3)

    def test_the_fast_hot_hold_agrees_with_the_landed_four_microsecond_probe(self):
        """The 4 µs ammeter probe of the landed circuit read 7.80092–8.05624 V at this corner; the signoff deck
        confirms the miss over the whole 10–20 µs hold."""
        probe = next(row for row in json.loads((DRIVE / "probes/measurements.json").read_text())["probes"]
                     if row["id"] == "landed-ff_125c")["measurements"]
        m = self.row(MISSING)["measurements"]
        self.assertLess(abs(m["hold_min"] - probe["hold_min"]), 0.05)
        self.assertLess(abs(m["hold_max"] - probe["hold_max"]), 0.05)


class FleetCollection(unittest.TestCase):
    """`collect-added` reads the fleet run through the one verifier every routed collector uses (issue #292)."""

    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.bench = load_bench()
        cls.fleet = landed_run(cls.root / "run")

    def assertRebuilds(self, output):
        with contextlib.redirect_stdout(io.StringIO()):
            self.bench.collect_added([self.fleet], output)
        self.assertEqual((output / "measurements.json").read_bytes(),
                         (ROUTED / "added/measurements.json").read_bytes())
        self.assertEqual({p.name: gzip.decompress(p.read_bytes()) for p in output.glob("*.log.gz")},
                         {p.name: gzip.decompress(p.read_bytes()) for p in (ROUTED / "added").glob("*.log.gz")})

    def test_the_record_rebuilds_from_its_archived_logs(self):
        self.assertRebuilds(self.root / "rebuilt")

    def test_collect_rejects_25c_stdout_for_the_125c_unit(self):
        run = landed_run(self.root / "swapped-run")
        shutil.copyfile(run / "load-ff_25c/stdout", run / "load-ff_125c/stdout")
        output = self.root / "swapped-record"
        # A good retry would hide the swap from a check of the final archive.
        with self.assertRaisesRegex(ValueError, "load-ff_125c: .*title"):
            self.bench.collect_added([run, self.fleet], output)
        self.assertFalse(output.exists())

    def test_replay_rejects_a_swapped_log_even_when_its_row_matches(self):
        archive = self.root / "swapped-archive"
        shutil.copytree(ROUTED / "added", archive)
        ambient, hot = "load-ff_25c", "load-ff_125c"
        shutil.copyfile(archive / f"{ambient}.log.gz", archive / f"{hot}.log.gz")
        document = record()
        rows = document["results"]
        rows[hot] = {**rows[ambient], "deck_sha256": rows[hot]["deck_sha256"]}
        (archive / "measurements.json").write_text(json.dumps(document))
        with self.assertRaisesRegex(ValueError, "load-ff_125c: .*title"):
            self.bench.check_added(archive)

    def test_each_checked_input_changed_alone_is_rejected_before_publication(self):
        """Changed alone on the last unit, each checked input makes the collector name that unit and publish
        nothing."""
        uid = f"load-{ADDED[-1]}"
        for n, changed in enumerate(CHECKED_INPUTS):
            with self.subTest(changed=changed):
                restore = changed_input(self.fleet, uid, changed)
                try:
                    output = self.root / f"rejected-{n}"
                    with self.assertRaisesRegex(ValueError, f"^{uid}: deck, device model or engine differs$"):
                        self.bench.collect_added([self.fleet], output)
                    self.assertFalse(output.exists(), "a rejected collection published its directory")
                finally:
                    restore()
        self.assertRebuilds(self.root / "restored")

    def test_a_staged_document_the_check_rejects_is_not_published(self):
        """With only the engine of the staged document changed, the collector refuses before the rename."""
        publish = self.bench.publish

        def publish_altered(output, logs, document, verify=None):
            publish(output, logs, json.dumps({**json.loads(document), "engine": "ngspice 46"}, indent=2) + "\n", verify)

        output = self.root / "staged"
        with patch.object(self.bench, "publish", publish_altered), self.assertRaisesRegex(
                ValueError, "recorded inputs or case list differ"):
            self.bench.collect_added([self.fleet], output)
        self.assertFalse(output.exists(), "a rejected collection published its directory")

    def test_an_incomplete_run_publishes_nothing(self):
        """A run without its last unit names the missing case and publishes nothing."""
        report = json.loads((self.fleet / "report.json").read_text())
        original = (self.fleet / "report.json").read_bytes()
        (self.fleet / "report.json").write_text(json.dumps({**report, "units": report["units"][:-1]}))
        try:
            output = self.root / "incomplete"
            with self.assertRaisesRegex(ValueError, f"incomplete cases: \\['load-{ADDED[-1]}'\\]"):
                self.bench.collect_added([self.fleet], output)
            self.assertFalse(output.exists(), "an incomplete collection published its directory")
        finally:
            (self.fleet / "report.json").write_bytes(original)


class Replay(unittest.TestCase):
    """The standalone `check` and `check-added` replay either archived record from a temporary copy, and refuse a
    copy whose wire-model metadata is not the one the collector records (issue #347)."""

    def copy(self, archive, document=None):
        """A temporary copy of the routed `archive`, its `measurements.json` replaced by `document` when given."""
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        target = Path(temp.name) / archive
        shutil.copytree(ROUTED / archive, target)
        if document is not None:
            (target / "measurements.json").write_text(json.dumps(document, indent=2) + "\n")
        return target

    def replay(self, command, archive):
        """Run the standalone `command` on `archive` and return what it printed."""
        with patch.object(sys, "argv", ["bench.py", command, str(archive)]), patch.dict(sys.modules), \
                patch.object(sys, "path", list(sys.path)), contextlib.redirect_stdout(io.StringIO()) as out:
            for stem in ("compare", "routed_corners_bench", "bench"):
                sys.modules.pop(stem, None)
            runpy.run_path(str(ROUTED / "bench.py"), run_name="__main__")
        return out.getvalue()

    def committed(self, archive):
        """The committed record of `archive`, read only."""
        return json.loads((ROUTED / archive / "measurements.json").read_text())

    def test_each_committed_archive_verifies_from_a_copy(self):
        """Both committed records declare the collector's wire model and replay as they are."""
        for archive, command in ARCHIVES:
            with self.subTest(archive=archive):
                document = self.committed(archive)
                self.assertEqual({key: document[key] for key in WIRE_MODEL}, WIRE_MODEL)
                self.assertIn(f"Verified {len(document['results'])} routed simulations against the GDS, model, "
                              "decks and logs.", self.replay(command, self.copy(archive)))

    def test_each_misstated_wire_model_field_alone_is_rejected(self):
        """`extracted` resistance and `worst` capacitance, each alone in either archive, stop the replay, and the
        same copy verifies again once the field is restored."""
        for archive, command in ARCHIVES:
            original = self.committed(archive)
            for field, value in MISSTATED.items():
                with self.subTest(archive=archive, **{field: value}):
                    copy = self.copy(archive, {**original, field: value})
                    with self.assertRaisesRegex(ValueError, f"recorded wire model differs: {field}$"):
                        self.replay(command, copy)
                    shutil.copyfile(ROUTED / archive / "measurements.json", copy / "measurements.json")
                    self.assertIn("Verified", self.replay(command, copy))

    def test_an_archive_without_a_wire_model_field_is_rejected(self):
        """A record that drops either declaration does not say which circuit was simulated."""
        for archive, command in ARCHIVES:
            original = self.committed(archive)
            for field in WIRE_MODEL:
                with self.subTest(archive=archive, missing=field):
                    document = {key: value for key, value in original.items() if key != field}
                    with self.assertRaisesRegex(ValueError, f"recorded wire model differs: {field}$"):
                        self.replay(command, self.copy(archive, document))


class Documents(unittest.TestCase):
    """The decision record, the layout README and the design record quote the landed baselines."""

    @classmethod
    def setUpClass(cls):
        cls.document = record()

    def table_row(self, corner):
        m = self.document["results"][f"load-{corner}"]["measurements"]
        return (f"| {label(corner)} | {m['hold_min']:.5f}–{m['hold_max']:.5f} | {m['settled_min']:.5f}–"
                f"{m['settled_max']:.5f} | {verdict(self.document['results'][f'load-{corner}'])} | {m['all_max']:.5f} | pass |")

    def test_the_decision_record_s_d3_table_is_the_landed_record_s(self):
        spec = " ".join(SPEC.read_text().split())
        for corner in ADDED:
            with self.subTest(corner=corner):
                self.assertIn(self.table_row(corner), spec)
        self.assertIn(sha256((FORMER / "charge_pump_hv.gds").read_bytes()).hexdigest()[:8], spec)
        landed = gzip.decompress((HV / "probes/interconnect/capacitance.spice.gz").read_bytes())
        self.assertIn(sha256(landed).hexdigest()[:8], spec)
        self.assertIn("probes/routed-corners/added/measurements.json", spec)
        self.assertNotIn("remain unmeasured", spec)
        self.assertNotIn("still due on the landed extraction", spec)

    def test_the_layout_readme_quotes_the_landed_baselines(self):
        readme = " ".join((FORMER / "README.md").read_text().split())
        for corner in ADDED:
            with self.subTest(corner=corner):
                self.assertIn(self.table_row(corner), readme)
        self.assertNotIn("still need a 24 µs run on the unmodified landed extraction", readme)

    def test_the_design_record_s_fast_hot_figure_is_the_landed_one(self):
        selection = (ROOT / "design/topology-selection-hv.md").read_text()
        call = selection.split("### The call stays open: `knee` against `diode` (2026-12-21)", 1)[1]
        self.assertIn(f"{hold(self.document['results'][f'load-{MISSING}'])} V", call)
        self.assertNotIn("are unmeasured on its own extraction", call)

    def node_max(self, corner, node):
        """The maximum of `xdut.<node>` over the whole 24 µs transient, from the archived log."""
        bench = load_bench()
        pairs = bench.physical_pairs()
        raw = gzip.decompress((ROUTED / "added" / f"load-{corner}.log.gz").read_bytes()).decode()
        return pairs.extrema(bench.compare.read_measurements(raw, pairs.keys))[(f"xdut.{node}", "0")][1]

    def test_the_plate_and_tap_peaks_the_documents_quote_are_the_archived_logs_s(self):
        """The larger stage-1 plate stays inside the 6.0 V class at the four added corners on the landed macro."""
        plates = {corner: max(self.node_max(corner, "c1a"), self.node_max(corner, "c1b")) for corner in ADDED}
        taps = {corner: self.node_max(corner, "v1") for corner in ADDED}
        highest = max(plates, key=plates.get)
        self.assertEqual(highest, "fs_m40c")
        self.assertLess(plates[highest], 6.0)
        self.assertGreater(plates[highest], 6.0 - 0.07)
        self.assertEqual(max(taps, key=taps.get), "sf_m40c")
        spec = " ".join(SPEC.read_text().split())
        readme = " ".join((FORMER / "README.md").read_text().split())
        for phrase in (f"{plates[highest]:.5f} V at {label(highest)}", f"{taps['sf_m40c']:.5f} V at {label('sf_m40c')}",
                       f"the landed macro peaks at {taps[MISSING]:.5f} V on its own"):
            self.assertIn(phrase, spec)
        self.assertIn(f"larger stage-1 plate peaks at {plates[highest]:.5f} V", readme)
        run3 = (ROOT / "spec/hv-variant.md").read_text()
        reverse = next(line for line in run3.splitlines() if line.startswith("| HV6 reverse stress |"))
        bypass = next(line for line in run3.splitlines() if line.startswith("| D2 reference bypass |"))
        margin = (6.0 - plates[highest]) * 1000
        self.assertIn(f"{plates[highest]:.5f} V at `{highest}`", reverse)
        self.assertIn(f"{margin:.1f} mV below 6.0 V", reverse)
        self.assertIn(f"{margin:.1f} mV at `{highest}`", bypass)
        knee = (HV / "probes/shunt-knee/README.md").read_text()
        self.assertIn(f"on the unmodified landed extraction is {taps[MISSING]:.5f} V", knee)

    def test_the_fast_hot_margins_quoted_follow_from_the_record_and_the_probe(self):
        """202.0 mV under the floor at the hold's lowest point, 60.2 mV at the settled window's top, and the
        4 µs probe 2.9 mV above the deck at its minimum and 13.3 mV at its maximum."""
        m = self.document["results"][f"load-{MISSING}"]["measurements"]
        probe = next(row for row in json.loads((DRIVE / "probes/measurements.json").read_text())["probes"]
                     if row["id"] == "landed-ff_125c")["measurements"]
        study = json.loads((SCREEN / "results/measurements.json").read_text())["results"][
            f"load-{MISSING}-bypass8"]["measurements"]
        self.assertEqual(round(1000 * (FLOOR_V - m["hold_min"]), 1), 202.0)
        self.assertEqual(round(1000 * (FLOOR_V - m["settled_max"]), 1), 60.2)
        self.assertEqual((round(1000 * (probe["hold_min"] - m["hold_min"]), 1),
                          round(1000 * (probe["hold_max"] - m["hold_max"]), 1)), (2.9, 13.3))
        low, high = sorted(1000 * (study[key] - m[key]) for key in ("hold_min", "hold_max"))
        self.assertEqual((round(low, 1), round(high, 1)), (20.5, 26.1))
        others = {corner: 1000 * (self.document["results"][f"load-{corner}"]["measurements"]["hold_min"] - FLOOR_V)
                  for corner in ADDED if corner != MISSING}
        self.assertEqual({corner: round(value, 1) for corner, value in others.items()},
                         {"ff_25c": 96.0, "fs_m40c": 89.3, "sf_m40c": 166.6})
        spec = " ".join(SPEC.read_text().split())
        for phrase in ("202.0 mV under the floor at its lowest point", "60.2 mV under at its top",
                       "2.9 mV above the deck at its minimum and 13.3 mV at its maximum",
                       "20.5–26.1 mV under the study's at that corner and within 14.1 mV of it at the other three",
                       "96.0 mV at `ff`, 25 °C, 89.3 mV at `fs`, −40 °C and 166.6 mV at `sf`, −40 °C"):
            self.assertIn(phrase, spec)
        self.assertIn(f"{self.document['results']['load-sf_m40c']['measurements']['all_max']:.5f} V", spec)
        self.assertEqual(round(1000 * (CEILING_V - self.document["results"]["load-sf_m40c"]["measurements"]["all_max"])),
                         738)

    def test_the_repair_records_point_at_the_landed_baselines(self):
        """The two repair records no longer call the landed baseline unmeasured; they quote it."""
        missing = self.document["results"][f"load-{MISSING}"]
        knee = (HV / "probes/shunt-knee/README.md").read_text()
        self.assertIn(f"| Landed extraction (measured 2026-12-21) | {hold(missing)} | "
                      f"{missing['measurements']['settled_min']:.5f}–{missing['measurements']['settled_max']:.5f} "
                      f"| {missing['measurements']['all_max']:.5f} | {missing['measurements']['release_peak']:.5f} "
                      f"| {missing['reverse_exceedances']} | {missing['forward_exceedances']} |", knee)
        for stale in ("remains unmeasured", "is still unknown", "still needs the full 24 µs load case"):
            self.assertNotIn(stale, knee)
        repair = (HV / "probes/shunt-repair/README.md").read_text()
        self.assertIn(f"{hold(missing)} V and {hold(self.document['results']['load-fs_m40c'])} V", repair)
        self.assertNotIn("has no 24 µs run at any of the four added corners", repair)


if __name__ == "__main__":
    unittest.main()
