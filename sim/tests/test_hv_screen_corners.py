"""The four 3.63 V corners outside the sentinel set (issue #266): the fleet screen, the bypass sweep and the record."""

import contextlib
import gzip
import io
import json
from hashlib import sha256
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
HV = ROOT / "layout/hv"
SCREEN = HV / "probes/screen-corners"
BYPASS = HV / "probes/reference-decap"
#: The pump as routed before the bypass landed: its circuit and its ten fleet cases, frozen beside the study.
AS_ROUTED = BYPASS / "as-routed"
SPEC = ROOT / "spec/0004-hv-stress-screen-corners.md"
sys.path.insert(0, str(ROOT))
from sim.tests.support import load  # noqa: E402

BOUND_V = 6.0
MARGIN_V = 0.1
#: The two fingers of each stage-1 NMOS switch of the routed pump, whose plates overshoot.
SWITCHES = {"xdut.xm254", "xdut.xm255", "xdut.xm257", "xdut.xm258"}
SENTINELS = ("nominal", "low_line", "release", "high_cold", "high_hot")
ADDED = ("ff_25c", "ff_125c", "fs_m40c", "sf_m40c")
#: A unit of the shunt repair's fleet run: no other HV collector accepts it (issue #354).
OTHER_CIRCUIT_UNIT = "load-ff_125c-repair"
#: The landed pump: the re-extracted circuit and its ten fleet cases.
ROUTED = HV / "probes/routed-corners"
ROUTED_BATCH = {"job_timeout_s": 3600, "capacity_wait_s": 600, "max_units_per_job": 1,
                "max_concurrent_jobs": 3, "interrupted_grace_s": 180}
#: The five inputs both HV corner collectors check before they read a fleet unit's log (issue #292).
CHECKED_INPUTS = ("reported deck hash", "recorded include hash", "executed deck bytes",
                  "included circuit bytes", "ngspice version")


def load_screen():
    """The bench with the two benches and the HV `compare` it imports, apart from other screens' modules."""
    with patch.dict(sys.modules), patch.object(sys, "path", list(sys.path)):
        # A cached topology-compare/compare.py would mask the bench's hv-variant/compare.py.
        for stem in ("compare", "routed_corners_bench", "reference_bypass_bench", "bench"):
            sys.modules.pop(stem, None)
        return load("screen_corners", SCREEN / "bench.py")


def record():
    return json.loads((SCREEN / "results/measurements.json").read_text())


def sweep():
    document = json.loads((SCREEN / "sweep/measurements.json").read_text())
    return {row["id"]: row["measurements"] for row in document["probes"]}


def peak(measurements):
    return max(measurements["c1a"]["max"], measurements["c1b"]["max"])


def label(corner):
    """The name the records give a corner in prose and in their tables: `fs`, −40 °C, or `nominal`."""
    if corner in SENTINELS:
        return f"`{corner}`"
    mos, temp = corner.split("_")
    return f"`{mos}`, {temp.removesuffix('c').replace('m', '\u2212')} °C"


def margin_v(corner, units, rows):
    """The thinnest margin of the larger stage-1 plate to 6.0 V at `corner` with `units`, as the tables print it."""
    return f"{(BOUND_V - peak(rows[f'{corner}-bypass{units}-plain'])) * 1000:.1f}".replace("-", "\u2212")


def extrema(screen, uid):
    """The signed extrema of every saved terminal pair over the whole 24 us transient, from an archived log."""
    pairs = screen.routed.physical_pairs()
    raw = gzip.decompress((SCREEN / "results" / f"{uid}.log.gz").read_bytes()).decode()
    return pairs.extrema(screen.compare.read_measurements(raw, pairs.keys))


def plate_peak(screen, uid):
    """The larger stage-1 plate peak over the whole 24 us transient."""
    pairs = extrema(screen, uid)
    return max(pairs[pair][1] for pair in (("xdut.c1a", "0"), ("xdut.c1b", "0")))


def fleet_run(run, units, circuit, deck_of, log_of):
    """Lay out a batch `run` of `units` on `circuit` as the fleet writes one, from the committed logs.

    A unit's folder carries the deck it ran beside the include, its `unit.json` with the key it ran under, and
    its stdout and stderr: each archived log is split at the engine's completion line. The run's `report.json`
    lists the units.
    """
    run.mkdir(parents=True)
    report = {"mode": "decks", "backend": "batch", "units": []}
    for uid in units:
        folder = run / uid
        folder.mkdir()
        spec, raw = deck_of(uid).encode(), log_of(uid)
        end, digest = raw.index(b"ngspice-47 done\n") + len(b"ngspice-47 done\n"), sha256(spec).hexdigest()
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


def reported(run, units, backend="batch", mode="decks"):
    """Lay out only the deck-list `report.json` of a `run` that reported `units` as `(id, status)`, nothing else."""
    run.mkdir(parents=True, exist_ok=True)
    (run / "report.json").write_text(json.dumps(
        {"mode": mode, "backend": backend, "units": [{"id": uid, "status": status} for uid, status in units]}))
    return run


@contextlib.contextmanager
def report_as(run, **changes):
    """Under this context the deck-list `report.json` of `run` reads as its own document with `changes` applied."""
    path = run / "report.json"
    original = path.read_bytes()
    path.write_text(json.dumps({**json.loads(original), **changes}))
    try:
        yield
    finally:
        path.write_bytes(original)


def units_of(run):
    """The units a laid-out `run`'s `report.json` lists."""
    return json.loads((run / "report.json").read_text())["units"]


def collection_paths(screen, root):
    """The three collection paths as `(name, collector, runs, archive)`, their runs laid out under `root`.

    Every unit carries its bench's circuit and the deck the bench renders, in the runs the benches' `collect`
    commands read: one run per mode for the routed record, and one run per bypass count for the screen and the sweep.
    """
    routed = screen.routed

    def archived(folder, name):
        return gzip.decompress((folder / f"{name}.log.gz").read_bytes())

    def routed_run(mode):
        return fleet_run(root / "routed" / mode, [f"{mode}-{corner}" for corner in SENTINELS],
                         gzip.decompress(routed.NETLIST.read_bytes()),
                         lambda uid: routed.deck(uid.removeprefix(f"{mode}-"), mode),
                         lambda uid: archived(ROUTED / "results", uid))

    def screen_run(units):
        return fleet_run(root / "screen" / f"bypass{units}", [f"load-{corner}" for corner in ADDED],
                         screen.bypass.circuit_text(units).encode(),
                         lambda uid: screen.deck(uid.removeprefix("load-"), units),
                         lambda uid: archived(SCREEN / "results", f"{uid}-bypass{units}"))

    def sweep_run(units):
        return fleet_run(root / "sweep" / f"bypass{units}", [f"probe-{corner}" for corner in screen.SCREENED],
                         screen.bypass.circuit_text(units).encode(),
                         lambda uid: screen.probe(uid.removeprefix("probe-"), units),
                         lambda uid: archived(SCREEN / "sweep", f"{uid.removeprefix('probe-')}-bypass{units}-plain"))

    yield "routed", routed.collect, [(routed_run(mode), (mode,)) for mode in ("load", "shutdown")], ROUTED / "results"
    yield "screen", screen.collect, {units: screen_run(units) for units in screen.RECORD_UNITS}, SCREEN / "results"
    yield "sweep", screen.collect_sweep, {units: sweep_run(units) for units in screen.SWEEP_UNITS}, SCREEN / "sweep"


def run_folders(runs):
    """The run directories of a collector's `runs`; the routed bench pairs each with the modes it is read for."""
    return [run for run, _ in runs] if isinstance(runs, list) else list(runs.values())


def changed_input(run, uid, name):
    """Change the checked input `name` of unit `uid` in batch `run`, and nothing else; return its undo."""
    folder = run / uid
    path, keys, value = {
        "reported deck hash": (run / "report.json", ("units", uid, "deck_sha256"), "0" * 64),
        "recorded include hash": (folder / "unit.json", ("key", "includes", "charge_pump_hv.spice"), "0" * 64),
        "executed deck bytes": (folder / f"{uid}.cir", (), b"* changed\n"),
        "included circuit bytes": (folder / "charge_pump_hv.spice", (), b"* changed\n"),
        "ngspice version": (run / "report.json", ("units", uid, "engine_version"), "46"),
    }[name]
    original = path.read_bytes()
    if keys:
        whole = document = json.loads(original)
        for key in keys[:-1]:
            document = next(row for row in document if row["id"] == key) if isinstance(document, list) else document[key]
        document[keys[-1]] = value
        path.write_text(json.dumps(whole))
    else:
        path.write_bytes(original + value)
    return lambda: path.write_bytes(original)


def altered_engine(screen, engine):
    """A context manager under which the shared publisher serializes `engine` for the document's own, and hands on
    the logs and the verifier as the collector gave them."""
    publish = screen.routed.publish

    def publish_altered(output, logs, document, verify=None):
        publish(output, logs, json.dumps({**json.loads(document), "engine": engine}, indent=2) + "\n", verify)

    return patch.object(screen.routed, "publish", publish_altered)


class SameBench(unittest.TestCase):
    def setUp(self):
        self.screen = load_screen()

    def test_west_jobs_controls_workers_and_reproduces_the_record(self):
        screen = self.screen
        archive = screen.WEST_RESULTS

        def archived_log(deck, work, tool, *, label, env):
            return gzip.decompress((archive / f"{label}.log.gz").read_bytes()).decode()

        for options, workers in (([], 1), (["--jobs", "2"], 2)):
            with self.subTest(options=options), tempfile.TemporaryDirectory() as tmp:
                output = Path(tmp) / "west"
                with (patch.object(screen.compare, "verify_pdk") as pdk,
                      patch.object(screen.compare, "run_spice", archived_log),
                      patch.object(screen, "ThreadPoolExecutor", wraps=screen.ThreadPoolExecutor) as pool):
                    pdk.return_value.path = Path(tmp) / "gf180mcuD"
                    screen.main(["west", str(output), *options])
                pool.assert_called_once_with(max_workers=workers)
                self.assertEqual((output / "measurements.json").read_bytes(),
                                 (archive / "measurements.json").read_bytes())

    def test_west_rejects_nonpositive_jobs_before_simulating(self):
        for jobs in ("0", "-1"):
            with self.subTest(jobs=jobs), patch.object(self.screen, "run_west") as run:
                with contextlib.redirect_stderr(io.StringIO()) as usage, self.assertRaises(SystemExit) as error:
                    self.screen.main(["west", "unused", "--jobs", jobs])
                self.assertEqual(error.exception.code, 2)
                self.assertIn("--jobs must be positive", usage.getvalue())
                run.assert_not_called()

    def test_west_refuses_a_gds_and_circuit_from_different_extractions(self):
        """The north and west routings share their device cards, so only the pinned pair tells them apart."""
        screen = self.screen
        north = HV / "probes/north-vout"
        circuits = {"north": gzip.decompress((HV / "capacitance.spice.gz").read_bytes()).decode(),
                    "west": gzip.decompress((screen.WEST_RESULTS / "capacitance.spice.gz").read_bytes()).decode()}
        cards = [[line for line in text.splitlines() if line.startswith("X")] for text in circuits.values()]
        self.assertEqual(*cards)
        west = screen.WEST_LAYOUT
        for stream, source, circuit in (("north", north, "west"), ("west", west, "north")):
            with self.subTest(stream=stream, circuit=circuit), tempfile.TemporaryDirectory() as tmp:
                layout = Path(tmp)
                for name in ("charge_pump_hv.gds", "record.json"):
                    shutil.copy(source / name, layout / name)
                shutil.copy(west / "extracted.spice", layout / "extracted.spice")
                archive = layout / "probes/screen-corners/west-vout"
                shutil.copytree(screen.WEST_RESULTS, archive)
                (archive / "capacitance.spice.gz").write_bytes(gzip.compress(circuits[circuit].encode()))
                with (patch.object(screen, "WEST_LAYOUT", layout), patch.object(screen, "WEST_RESULTS", archive),
                      patch.object(screen.compare, "verify_pdk") as pdk,
                      patch.object(screen.compare, "run_spice") as spice):
                    pdk.return_value.path = layout / "gf180mcuD"
                    with self.assertRaisesRegex(ValueError, "not the pair of one extraction"):
                        screen.run_west(layout / "output")
                    with self.assertRaisesRegex(ValueError, "not the pair of one extraction"):
                        screen.check_west(archive)
                    spice.assert_not_called()

    def test_check_requires_every_archive(self):
        for name in ("RESULTS", "SWEEP_RESULTS", "WEST_RESULTS", "WEST_HOLD"):
            with self.subTest(archive=name), tempfile.TemporaryDirectory() as tmp:
                with (patch.object(self.screen, name, Path(tmp) / "absent"),
                      contextlib.redirect_stdout(io.StringIO()), self.assertRaises(FileNotFoundError)):
                    self.screen.main(["check"])

    def test_west_hold_includes_the_load_edge_and_matches_the_disposition(self):
        screen = self.screen
        _, _, deck = screen.west_hold_inputs()
        for line in ("iload out 0 pwl(0 0 10u 0 10.001u 250u 20u 250u 20.001u 0)",
                     "meas tran hold_min MIN v(out) from=10u to=20u",
                     "meas tran hold_max MAX v(out) from=10u to=20u", "tran 0.2n 24u 0 0.2n"):
            self.assertIn(line, deck.splitlines())
        screen.check_west_hold(screen.WEST_HOLD)
        record = json.loads((screen.WEST_HOLD / "measurements.json").read_text())
        self.assertEqual(record["corner"], "ss/ff/ss/ss/125C/2.97V")
        self.assertTrue(record["hv2_corner_pass"])
        self.assertGreater(record["floor_margin_mv"], 0)
        hold = record["results"]["load-low_line"]["measurements"]
        disposition = next(line for line in (ROOT / "spec/hv-variant.md").read_text().splitlines()
                           if line.startswith("| HV2 loaded hold |"))
        self.assertIn(f"{hold['hold_min']:.5f}–{hold['hold_max']:.5f} V", disposition)
        self.assertIn(f"{record['floor_margin_mv']:.2f} mV", disposition)

    def test_west_hold_rejects_the_north_port_log_at_the_same_corner(self):
        _, pairs, deck = self.screen.west_hold_inputs()
        north = HV / "experiments/shunt-repair/corners/load-low_line.log.gz"
        with self.assertRaisesRegex(ValueError, "expected log title"):
            self.screen.west_hold_record(pairs, deck, gzip.decompress(north.read_bytes()))

    def test_each_deck_is_the_routed_load_deck_at_an_added_corner(self):
        """The corner head differs; the 10 V models, the screen and the stimulus are the routed bench's own."""
        screen, compare = self.screen, self.screen.compare
        reference = screen.routed.deck("high_cold", "load")
        tail = lambda text: text[text.index(".options method=gear"):]
        sentinel = compare.Point(*compare.SENTINELS["high_cold"])
        self.assertEqual(screen.routed.deck("high_cold", "load", point=sentinel), reference)
        for units in screen.RECORD_UNITS:
            for corner in screen.CORNERS:
                with self.subTest(corner=corner, units=units):
                    deck, point = screen.deck(corner, units), screen.point(corner)
                    lines = deck.splitlines()
                    self.assertEqual(lines[0], f"* HV variant: load {point.key()}")
                    self.assertEqual([line for line in lines if line.startswith(".lib ")][:4], [
                        f'.lib "{compare.FLEET_MODELS}/sm141064.ngspice" {section}' for section in point.sections()])
                    self.assertIn(f".temp {point.temp}", lines)
                    self.assertIn(f'.lib "{compare.FLEET_MODELS}/{compare.HV_MODELS}" {point.mos}', lines)
                    # Every added corner is a 3.63 V corner, so the stimulus equals `high_cold`'s.
                    self.assertEqual(tail(deck).replace(f'{compare.HV_MODELS}" {point.mos}',
                                                        f'{compare.HV_MODELS}" ff'), tail(reference))
        self.assertEqual({self.screen.point(corner).vin for corner in screen.CORNERS}, {3.63})
        self.assertEqual({self.screen.point(corner).temp for corner in screen.CORNERS}, {-40, 25, 125})

    def test_the_requests_carry_the_routed_bench_s_fleet_settings(self):
        screen = self.screen
        with patch.dict(screen.compare.render_deck_request.__globals__, verify_pdk=lambda *a, **kw: None), tempfile.TemporaryDirectory() as temp:
            screen.render(Path(temp) / "records")
            screen.render_sweep(Path(temp) / "sweep")
            for units in screen.RECORD_UNITS:
                folder = Path(temp) / f"records/bypass{units}"
                request = json.loads((folder / "request.json").read_text())
                self.assertEqual(request["batch"], ROUTED_BATCH)
                self.assertEqual([deck["id"] for deck in request["decks"]],
                                 [f"load-{corner}" for corner in screen.CORNERS])
                self.assertEqual({deck["timeout_s"] for deck in request["decks"]}, {3600})
                self.assertEqual((folder / "decks/charge_pump_hv.spice").read_text(), screen.bypass.circuit_text(units))
                for deck in request["decks"]:
                    name = deck["deck"].removesuffix(".cir").removeprefix("decks/")
                    self.assertEqual(sha256((folder / deck["deck"]).read_bytes()).hexdigest(),
                                     sha256(screen.deck(name.removeprefix("load-"), units).encode()).hexdigest())
            for units in screen.SWEEP_UNITS:
                request = json.loads((Path(temp) / f"sweep/bypass{units}/request.json").read_text())
                self.assertEqual(len(request["decks"]), len(screen.SCREENED))
                bound = request["batch"]["max_units_per_job"] * request["decks"][0]["timeout_s"] + 120
                self.assertLessEqual(bound, request["batch"]["job_timeout_s"])
                self.assertEqual({deck["timeout_s"] for deck in request["decks"]}, {600})

    def test_the_recorded_circuits_derive_from_the_routed_circuit_by_one_card(self):
        screen, bypass = self.screen, self.screen.bypass
        routed_text = gzip.decompress(bypass.ROUTED_CIRCUIT.read_bytes()).decode()
        self.assertEqual(bypass.circuit_text(0), routed_text)
        for units in screen.RECORD_UNITS[1:]:
            self.assertEqual(bypass.circuit_text(units), routed_text.replace(
                bypass.ROUTED_BYPASS, "XC436 ref vss cap_mim_2f0_m4m5_noshield c_length=40u c_width=40u"
                                      + ("" if units == 1 else f" m={units}")))
        self.assertEqual(screen.RECORD_UNITS[1], bypass.UNITS)
        self.assertEqual(gzip.decompress((BYPASS / "capacitance.spice.gz").read_bytes()).decode(),
                         bypass.circuit_text(bypass.UNITS))

    def test_explicit_pairs_screen_each_circuit_and_leave_the_landed_decks_alone(self):
        """Each circuit's pairs carry its own inventory and screen its own deck and log; rendered between landed
        ones they leave the landed deck byte-identical, and a wrong inventory is still refused."""
        screen, routed = self.screen, self.screen.routed
        landed = routed.NETLIST, routed.INVENTORY
        reference = routed.deck("high_cold", "load")
        for units in (0, *screen.RECORD_UNITS[1:]):
            with self.subTest(units=units):
                pairs = screen.pairs(units)
                self.assertEqual((len(pairs.devices), len(pairs.caps), len(pairs.bipolar)),
                                 screen.bypass.AS_ROUTED_INVENTORY)
                self.assertEqual(screen.deck("ff_125c", units),
                                 routed.deck("ff_125c", "load", point=screen.point("ff_125c"), pairs=pairs))
                self.assertEqual(routed.deck("high_cold", "load"), reference)
                uid = f"load-ff_125c-bypass{units}"
                raw = gzip.decompress((SCREEN / "results" / f"{uid}.log.gz").read_bytes())
                scored = {key: value for key, value in screen.score(uid, raw).items() if not key.endswith("_sha256")}
                self.assertEqual(scored, routed.read_case("ff_125c", "load", raw.decode(), pairs=pairs))
        self.assertEqual((routed.NETLIST, routed.INVENTORY), landed)
        self.assertEqual(routed.deck("high_cold", "load"), reference)
        with patch.object(screen.bypass, "AS_ROUTED_INVENTORY", (267, 151, 10)), \
                self.assertRaisesRegex(ValueError, "inventory"):
            screen.pairs(0)


class FleetRecord(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.screen = load_screen()
        cls.record = record()

    def test_results_replay(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.screen.check(SCREEN / "results")
        self.assertIn(f"Verified {len(self.screen.CASES)} routed simulations", out.getvalue())
        document, screen = self.record, self.screen
        self.assertEqual(set(document["results"]),
                         {f"load-{corner}-bypass{units}" for corner in ADDED for units in (0, 8, 64)})
        self.assertEqual(document["corners"], {name: list(values) for name, values in screen.CORNERS.items()})
        self.assertEqual(document["screened_corners"], [*SENTINELS, *ADDED])
        as_routed = json.loads((AS_ROUTED / "measurements.json").read_text())
        for key in ("gds_sha256", "wire_resistance", "wire_capacitance_corner", "engine",
                    "pdk_model_hashes_on_submit_host"):
            self.assertEqual(document[key], as_routed[key])
        self.assertEqual(document["routed_device_and_capacitance_netlist_sha256"],
                         sha256(gzip.decompress(screen.bypass.ROUTED_CIRCUIT.read_bytes())).hexdigest())
        self.assertEqual(document["device_and_capacitance_netlist_sha256"], {
            f"bypass{units}": sha256(screen.bypass.circuit_text(units).encode()).hexdigest() for units in (0, 8, 64)})
        self.assertEqual(document["device_and_capacitance_netlist_sha256"]["bypass8"], json.loads(
            (BYPASS / "results/measurements.json").read_text())["device_and_capacitance_netlist_sha256"])

    def row(self, corner, units):
        return self.record["results"][f"load-{corner}-bypass{units}"]

    def test_the_routed_design_exceeds_the_reverse_bounds_at_three_added_corners(self):
        """`C1B` takes the switches over 6.0 V at three corners; the hot fast corner stays 196 mV under it."""
        routed = {corner: self.row(corner, 0) for corner in ADDED}
        self.assertEqual({corner: row["reverse_exceedances"] for corner, row in routed.items()},
                         {"ff_25c": 4, "ff_125c": 0, "fs_m40c": 8, "sf_m40c": 99})
        # `C1B` is the gate-body of `XN1` and the drain-body of `XN2`; `C1A` crosses only at the cold corners.
        both = {(instance, metric) for instance in SWITCHES for metric in ("gb", "db")}
        gates = {("xdut.xm254", "gb"), ("xdut.xm255", "gb"), ("xdut.xm257", "db"), ("xdut.xm258", "db")}
        self.assertEqual({corner: {(f["instance"], f["metric"]) for f in row["reverse_failures"]
                                   if f["instance"] in SWITCHES} for corner, row in routed.items()},
                         {"ff_25c": gates, "ff_125c": set(), "fs_m40c": both, "sf_m40c": both})
        peaks = {}
        for corner, row in routed.items():
            with self.subTest(corner=corner):
                self.assertEqual(len(row["reverse_failures"]), row["reverse_exceedances"])
                self.assertTrue(all(failure["bound_v"] == BOUND_V for failure in row["reverse_failures"]))
                self.assertTrue(all(failure["model"] == "nfet_06v0" for failure in row["reverse_failures"]
                                    if failure["instance"] in SWITCHES))
                peaks[corner] = plate_peak(self.screen, f"load-{corner}-bypass0")
                if corner == "ff_125c":
                    self.assertLess(peaks[corner], BOUND_V - 0.19)
                else:
                    self.assertEqual(max(failure["value_v"] for failure in row["reverse_failures"]), peaks[corner])
                    self.assertGreater(peaks[corner], BOUND_V)
        self.assertEqual(max(peaks, key=peaks.get), "sf_m40c")

    def test_sf_m40c_overstresses_the_intermediate_tap_as_routed(self):
        """The second node: `v1` leaves the 6.0 V class at `sf`/−40 °C and takes 51 devices with it, nowhere else."""
        others = {corner: [failure for failure in self.row(corner, 0)["reverse_failures"]
                           if failure["instance"] not in SWITCHES] for corner in ADDED}
        self.assertEqual([corner for corner, failures in others.items() if failures], ["sf_m40c"])
        # The 40 fingers of the first shunt, the four cascode gates, one stage-1 well and six MIM units sit on `v1`.
        expected = ({(f"xdut.xm{n}", metric) for n in range(212, 252) for metric in ("ds", "db")}
                    | {(f"xdut.xm{n}", "gb") for n in range(260, 264)}
                    | {("xdut.xm96", "well_reverse")}
                    | {(f"xdut.xc{n}", "plate") for n in (429, 430, 431, 438, 439, 440)})
        self.assertEqual(len(expected), 91)
        self.assertEqual({(failure["instance"], failure["metric"]) for failure in others["sf_m40c"]}, expected)
        self.assertTrue(all(failure["bound_v"] == BOUND_V for failure in others["sf_m40c"]))
        tap = extrema(self.screen, "load-sf_m40c-bypass0")[("xdut.v1", "0")][1]
        self.assertGreater(tap, BOUND_V)
        self.assertTrue(all(failure["value_v"] == tap for failure in others["sf_m40c"]))
        for units in (8, 64):
            for corner in ADDED:
                with self.subTest(corner=corner, units=units):
                    self.assertEqual((self.row(corner, units)["reverse_exceedances"],
                                      self.row(corner, units)["reverse_failures"]), (0, []))
        for uid in ("load-ff_25c-bypass0", "load-ff_125c-bypass0", "load-fs_m40c-bypass0",
                    "load-sf_m40c-bypass8", "load-sf_m40c-bypass64"):
            with self.subTest(case=uid):
                self.assertLess(extrema(self.screen, uid)[("xdut.v1", "0")][1], BOUND_V - 0.2)

    def test_the_output_rows_at_the_added_corners(self):
        """The 250 µA hold stays inside 8.0–9.0 V at three corners and under the 9.5 V ceiling everywhere.

        The hot fast corner sags below the floor through its settled window, as routed and with either bypass.
        """
        for units in (0, 8, 64):
            for corner in ADDED:
                row = self.row(corner, units)["measurements"]
                with self.subTest(corner=corner, units=units):
                    self.assertLess(row["all_max"], 9.5)
                    self.assertLess(row["hold_max"], 9.0)
                    if corner == "ff_125c":
                        self.assertLess(row["settled_max"], 7.97)
                        self.assertLess(row["hold_min"], 8.0 - 0.17)
                    else:
                        self.assertGreater(row["hold_min"], 8.0)
        for corner in ADDED:
            base = self.row(corner, 0)["measurements"]
            for units in (8, 64):
                fixed = self.row(corner, units)["measurements"]
                with self.subTest(corner=corner, units=units):
                    self.assertLess(abs(fixed["hold_min"] - base["hold_min"]), 0.014)
                    self.assertLess(abs(fixed["hold_max"] - base["hold_max"]), 0.014)
                    self.assertLess(fixed["all_max"], base["all_max"])

    def readme_row(self, corner, cells):
        return f"| {label(corner)} | " + " | ".join(cells) + " |"

    def test_the_readme_tables_are_the_record_s(self):
        """Every screen and output row the README prints for an added corner is read from the archived logs."""
        text = (SCREEN / "README.md").read_text()
        for corner in ADDED:
            for units, name in ((0, "as routed"), (8, "eight units"), (64, "64 units")):
                ext = extrema(self.screen, f"load-{corner}-bypass{units}")
                row = self.readme_row(corner, [
                    name, *(f"{ext[(node, '0')][1]:.5f}" for node in ("xdut.c1b", "xdut.c1a", "xdut.v1")),
                    str(self.row(corner, units)["reverse_exceedances"])])
                with self.subTest(corner=corner, circuit=name):
                    self.assertTrue(row in text, row)
            base, eight, sixty_four = (self.row(corner, units)["measurements"] for units in (0, 8, 64))
            hold = lambda m: f"{m['hold_min']:.5f}–{m['hold_max']:.5f}"
            row = self.readme_row(corner, [
                hold(base), hold(eight), hold(sixty_four), f"{base['settled_min']:.5f}–{base['settled_max']:.5f}",
                f"{base['release_peak']:.5f}", " / ".join(f"{m['all_max']:.5f}" for m in (base, eight, sixty_four))])
            with self.subTest(corner=corner, table="output"):
                self.assertTrue(row in text, row)

    def test_the_plate_peaks_over_the_whole_transient_match_the_start_up_probes(self):
        rows = sweep()
        for units in (0, 8, 64):
            for corner in ADDED:
                with self.subTest(corner=corner, units=units):
                    self.assertAlmostEqual(plate_peak(self.screen, f"load-{corner}-bypass{units}"),
                                           peak(rows[f"{corner}-bypass{units}-plain"]), delta=5e-4)

    def test_eight_units_clear_the_bound_and_64_keep_the_100_mV_rule(self):
        margins = {units: {corner: BOUND_V - plate_peak(self.screen, f"load-{corner}-bypass{units}")
                           for corner in ADDED} for units in (8, 64)}
        self.assertEqual(min(margins[8], key=margins[8].get), "fs_m40c")
        self.assertGreater(min(margins[8].values()), 0.04)
        self.assertLess(min(margins[8].values()), MARGIN_V)
        self.assertGreaterEqual(min(margins[64].values()), MARGIN_V)
        self.assertEqual(min(margins[64], key=margins[64].get), "fs_m40c")

    def test_the_forward_miss_is_the_disclosed_one(self):
        for uid, row in self.record["results"].items():
            with self.subTest(case=uid):
                self.assertGreater(row["forward_exceedances"], 0)
                self.assertEqual(row["worst_forward"]["bound_v"], 0.30)
                self.assertEqual(row["worst_forward"]["metric"], "db_forward")
                self.assertLess(row["measurements"]["all_max"], 9.5)


class BypassSweep(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.screen = load_screen()
        cls.document = json.loads((SCREEN / "sweep/measurements.json").read_text())
        cls.rows = sweep()

    def document_row(self, uid):
        return next(row for row in self.document["probes"] if row["id"] == uid)

    def test_the_sweep_replays(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.screen.check_sweep(SCREEN / "sweep")
        self.assertIn(f"Verified {len(self.screen.PROBES)} start-up probes", out.getvalue())

    def test_probe_requires_one_ngspice_47_completion_marker(self):
        raw = gzip.decompress((SCREEN / "sweep/nominal-bypass0-plain.log.gz").read_bytes())
        marker = b"ngspice-47 done"
        for replacement in (b"", marker + b"\n" + marker, b"ngspice-46 done"):
            with self.subTest(replacement=replacement), self.assertRaisesRegex(ValueError, "completed ngspice 47"):
                self.screen.score_probe("nominal", 0, raw.replace(marker, replacement))

    def test_every_probe_binds_its_circuit_and_deck(self):
        screen = self.screen
        self.assertEqual(set(self.rows), screen.PROBES)
        self.assertEqual({(row["corner"], row["units"], row["control"]) for row in self.document["probes"]},
                         {(corner, units, None) for corner in screen.SCREENED for units in screen.SWEEP_UNITS})
        for row in self.document["probes"]:
            with self.subTest(probe=row["id"]):
                text, keys = screen.bypass.probe_deck(row["corner"], row["units"])
                self.assertEqual(row["deck_sha256"], sha256(text.encode()).hexdigest())
                self.assertEqual(row["circuit_sha256"],
                                 sha256(screen.bypass.circuit_text(row["units"]).encode()).hexdigest())
                self.assertEqual(set(row["measurements"]), {*keys, "out"})
                for values in row["measurements"].values():
                    self.assertLessEqual(values["late_max"], values["max"])
        self.assertEqual(self.document["engine"], "ngspice 47")
        self.assertEqual(self.document["routed_device_and_capacitance_netlist_sha256"], screen.bypass.routed_hash())
        self.assertEqual(self.document["tstop_s"], screen.bypass.PROBE_STOP_S)

    def test_the_fleet_probes_reproduce_the_local_ones(self):
        """Every probe `../reference-decap` ran locally is repeated here on the fleet to within 10 uV."""
        local = {row["id"]: row for row in json.loads((BYPASS / "probes.json").read_text())["probes"]
                 if row["control"] is None}
        self.assertLessEqual(set(local), set(self.rows))
        for uid, row in local.items():
            with self.subTest(probe=uid):
                self.assertEqual(peak(self.rows[uid]), peak(row["measurements"]))
                self.assertEqual(self.document_row(uid)["deck_sha256"], row["deck_sha256"])
                self.assertEqual(self.document_row(uid)["circuit_sha256"], row["circuit_sha256"])

    def test_the_peak_falls_with_every_unit_and_the_rule_first_holds_at_64(self):
        rows, screen = self.rows, self.screen
        for corner in screen.SCREENED:
            peaks = [peak(rows[f"{corner}-bypass{units}-plain"]) for units in screen.SWEEP_UNITS]
            with self.subTest(corner=corner):
                # No count raises a corner by more than 3 mV, and 64 units lower every corner but `low_line`.
                self.assertLessEqual(max(later - earlier for earlier, later in zip(peaks, peaks[1:])), 0.0031)
                self.assertLessEqual(peaks[-1], peaks[0] + (0.001 if corner == "low_line" else -0.01))
                if screen.point(corner).vin > 3.6:
                    # Every 3.63 V corner is kicked through its reference, and the bypass removes part of it.
                    self.assertEqual(peaks, sorted(peaks, reverse=True))
                    self.assertGreater(peaks[0] - peaks[-1], 0.1)
        passing = [units for units in screen.SWEEP_UNITS if all(
            peak(rows[f"{corner}-bypass{units}-plain"]) <= BOUND_V - MARGIN_V for corner in screen.SCREENED)]
        self.assertEqual(passing, [64])
        self.assertEqual(screen.RECORD_UNITS[-1], passing[-1])
        sized = {corner: peak(rows[f"{corner}-bypass{screen.bypass.UNITS}-plain"]) for corner in screen.SCREENED}
        self.assertLessEqual(max(sized[corner] for corner in SENTINELS), BOUND_V - MARGIN_V)
        self.assertGreater(sized["fs_m40c"], BOUND_V - MARGIN_V)
        under = [units for units in screen.SWEEP_UNITS if all(
            peak(rows[f"{corner}-bypass{units}-plain"]) < BOUND_V for corner in ADDED)]
        self.assertEqual(under, [4, 6, 8, 16, 32, 64])
        for corner in ADDED:
            with self.subTest(corner=corner):
                # As routed, three of the four cross the bound; the hot fast corner stays 196 mV under it.
                routed = peak(rows[f"{corner}-bypass0-plain"])
                if corner == "ff_125c":
                    self.assertLess(routed, BOUND_V - 0.19)
                else:
                    self.assertGreater(routed, BOUND_V)
                self.assertLessEqual(peak(rows[f"{corner}-bypass3-plain"]), BOUND_V + 0.03)

    def test_the_cold_fast_corners_set_the_count(self):
        rows = self.rows
        for units in self.screen.SWEEP_UNITS:
            with self.subTest(units=units):
                self.assertIn(max((peak(value), key.split("-bypass")[0]) for key, value in rows.items()
                                  if key.endswith(f"-bypass{units}-plain"))[1], ("fs_m40c", "sf_m40c"))

    def test_the_readme_tables_are_the_sweep_s(self):
        """The README's margin and plate-peak tables print this sweep's 72 probes and nothing else."""
        text, screen = (SCREEN / "README.md").read_text(), self.screen
        for corner in screen.SCREENED:
            name = label(corner)
            values = [peak(self.rows[f"{corner}-bypass{units}-plain"]) for units in screen.SWEEP_UNITS]
            with self.subTest(corner=corner):
                margins = f"| {name} | " + " | ".join(margin_v(corner, units, self.rows)
                                                     for units in screen.SWEEP_UNITS) + " |"
                self.assertTrue(margins in text, margins)
                self.assertTrue(f"| {name} | " + " | ".join(f"{value:.4f}" for value in values) + " |" in text)


class DecisionRecord(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.screen = load_screen()
        cls.spec = SPEC.read_text()

    def test_the_record_is_ratified_and_indexed(self):
        spec = self.spec
        self.assertIn("Status: RATIFIED", spec)
        self.assertIn("| [0004 — HV stress-screen and output-row corner set](0004-hv-stress-screen-corners.md) | RATIFIED |",
                      (ROOT / "spec/README.md").read_text())
        self.assertIn("probes/screen-corners/README.md", (HV / "README.md").read_text())
        self.assertNotIn("{{", spec)
        self.assertIn("**changes spec rows and no bound**", spec)
        decisions = [
            line.split("|") for line in spec.splitlines()
            if line.startswith(("| D1 |", "| D2 |", "| D3 |"))
        ]
        self.assertEqual([(row[1].strip(), row[-2].strip()) for row in decisions],
                         [("D1", "RATIFIED"), ("D2", "RATIFIED"), ("D3", "RATIFIED")])
        d2 = decisions[1][2]
        self.assertIn("at least 100 mV", d2)
        self.assertIn("smallest count tested", d2)
        self.assertIn("committed routing", d2)
        self.assertIn("Counts from 33 to 63 were not swept", " ".join(spec.split()))
        self.assertIn("physical wire resistance", spec)
        d3 = decisions[2][2]
        self.assertIn("disclosed HV2 FAIL", d3)
        self.assertIn("2026-12-16", d3)
        self.assertIn("[disclosed D2 FAIL](hv-variant.md#disclosed-fails-and-run-3-disposition)", spec)

    def test_west_port_bypass_margins_match_all_probes(self):
        directory = self.screen.WEST_RESULTS
        self.screen.check_west(directory)
        record = json.loads((directory / "measurements.json").read_text())
        self.assertEqual(record["wire_resistance"], "ideal")
        stream = self.screen.WEST_LAYOUT / "charge_pump_hv.gds"
        self.assertEqual(record["gds_sha256"], sha256(stream.read_bytes()).hexdigest())
        probes = {row["id"]: row["measurements"] for row in record["probes"]}
        section = self.spec.split("### West-port startup probes")[1].split("## 6.")[0]
        for corner in self.screen.SCREENED:
            margins = [margin_v(corner, units, probes) for units in self.screen.WEST_UNITS]
            self.assertIn(f"| {label(corner)} | " + " | ".join(margins) + " |", section)
        passing = [units for units in self.screen.WEST_UNITS
                   if all(BOUND_V - peak(probes[f"{corner}-bypass{units}-plain"]) >= MARGIN_V
                          for corner in self.screen.SCREENED)]
        self.assertEqual(passing, [32, 64])
        self.assertIn(f"{min(passing)} units are the", section)
        self.assertIn("1.2 µs", section)
        self.assertIn("ideal conductors", section)
        self.assertIn("physical wire resistance", " ".join(section.split()))

    def test_the_record_s_figures_are_the_records_s(self):
        """The count, its thinnest margin, the screen table and the margin table are read from the fleet records."""
        screen, spec = self.screen, self.spec
        units = screen.RECORD_UNITS[-1]
        margins = {corner: BOUND_V - plate_peak(screen, f"load-{corner}-bypass{units}") for corner in ADDED}
        thinnest = min(margins, key=margins.get)
        statements = (f"**{units} 40 × 40 µm units**", f"**{margins[thinnest] * 1000:.1f} mV at {label(thinnest)}**")
        for statement in statements:
            self.assertTrue(statement in spec, statement)
        record = json.loads((SCREEN / "results/measurements.json").read_text())["results"]
        for corner in ADDED:
            tap = extrema(screen, f"load-{corner}-bypass0")[("xdut.v1", "0")][1]
            peaks = [plate_peak(screen, f"load-{corner}-bypass{n}") for n in (0, 8, units)]
            row = (f"| {label(corner)} | {peaks[0]:.5f} | {peaks[1]:.5f} | {peaks[2]:.5f} | {tap:.5f} "
                   f"| {record[f'load-{corner}-bypass0']['reverse_exceedances']} / 0 / 0 |")
            with self.subTest(corner=corner, table="screen"):
                self.assertTrue(row in spec, row)
        rows = sweep()
        for corner in screen.SCREENED:
            row = f"| {label(corner)} | " + " | ".join(margin_v(corner, n, rows) for n in (0, 8, 32, units)) + " |"
            with self.subTest(corner=corner, table="margins"):
                self.assertTrue(row in spec, row)


class ReportFilter(unittest.TestCase):
    """The one acceptance rule behind every HV fleet collector (issue #354), `routed.read_report`, read from deck
    reports alone: the cases the staged repair's collectors were compared on before the rule moved here."""

    CASES = {"load-nominal", "load-low_line", "shutdown-nominal"}

    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.routed = load_screen().routed

    def test_a_mixed_report_yields_its_passed_units_in_report_order_and_skips_a_known_failed_one(self):
        run = reported(self.root / "mixed", [("shutdown-nominal", "pass"), ("load-low_line", "error"),
                                             ("load-nominal", "pass")])
        self.assertEqual([unit["id"] for unit in self.routed.read_report(run, self.CASES)],
                         ["shutdown-nominal", "load-nominal"])
        self.assertEqual(list(self.routed.read_report(reported(self.root / "all-failed", [("load-nominal", "error")]),
                                                    self.CASES)), [])

    def test_an_unknown_unit_is_refused_after_the_valid_ones_before_it_however_it_ran(self):
        """ID membership comes before status: a unit of another circuit is refused even when it failed, and only
        once the valid units before it have been yielded."""
        for status in ("error", "pass"):
            with self.subTest(status=status):
                run = reported(self.root / f"unknown-{status}",
                               [("load-nominal", "pass"), (OTHER_CIRCUIT_UNIT, status), ("shutdown-nominal", "pass")])
                units = self.routed.read_report(run, self.CASES)
                self.assertEqual(next(units)["id"], "load-nominal")
                with self.assertRaisesRegex(ValueError, f"^unknown unit {OTHER_CIRCUIT_UNIT}$"):
                    next(units)

    def test_a_run_that_is_not_a_batch_deck_list_is_refused(self):
        """A local backend report, and a report that is not a deck list at all, end the collection before any unit."""
        for n, (changes, error, message) in enumerate(
                (({"backend": "local"}, ValueError, "^a batch fleet report is required$"),
                 ({"mode": "single"}, SystemExit, "^not a klt sim deck-list report$"))):
            with self.subTest(**changes):
                run = reported(self.root / f"refused-{n}", [("load-nominal", "pass")], **changes)
                with self.assertRaisesRegex(error, message):
                    list(self.routed.read_report(run, self.CASES))

    def test_every_other_hv_bench_reads_its_run_through_this_filter(self):
        """No bench beside the routed one parses a deck report or lists a report's units itself."""
        for path in sorted(HV.rglob("bench.py")):
            if path.parent == ROUTED:
                continue
            with self.subTest(bench=path.parent.relative_to(HV)):
                source = path.read_text()
                self.assertNotIn('report["units"]', source)
                self.assertNotIn("load_deck_report", source)


class FleetCollection(unittest.TestCase):
    """The three collectors read a fleet run through one verifier (issue #292), from runs laid out as the fleet
    writes them."""

    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.screen = load_screen()
        cls.paths = list(collection_paths(cls.screen, cls.root))

    def assertRebuilds(self, collect, runs, archive, output):
        """`collect` publishes `output` equal to `archive`: its document, and every log once decompressed."""
        with contextlib.redirect_stdout(io.StringIO()):
            collect(runs, output)
        self.assertEqual((output / "measurements.json").read_bytes(), (archive / "measurements.json").read_bytes())
        self.assertEqual({p.name: gzip.decompress(p.read_bytes()) for p in output.glob("*.log.gz")},
                         {p.name: gzip.decompress(p.read_bytes()) for p in archive.glob("*.log.gz")})

    def test_each_record_rebuilds_from_its_archived_logs(self):
        """From the decks, the circuits and the committed logs, each collector publishes the committed record."""
        for name, collect, runs, archive in self.paths:
            with self.subTest(path=name):
                self.assertRebuilds(collect, runs, archive, self.root / name / "rebuilt")

    def test_each_checked_input_changed_alone_is_rejected_before_publication(self):
        """Changed alone on the last unit of every run, each checked input makes the collector name that unit and
        publish nothing."""
        for name, collect, runs, archive in self.paths:
            last = [(run, json.loads((run / "report.json").read_text())["units"][-1]["id"]) for run in run_folders(runs)]
            rejected = self.root / name / "rejected"
            rejected.mkdir()
            for n, (run, uid, changed) in enumerate((run, uid, c) for run, uid in last for c in CHECKED_INPUTS):
                with self.subTest(path=name, run=run.name, changed=changed):
                    restore = changed_input(run, uid, changed)
                    try:
                        output = rejected / str(n)
                        with self.assertRaisesRegex(ValueError, f"^{uid}: deck, device model or engine differs$"):
                            collect(runs, output)
                        self.assertFalse(output.exists(), "a rejected collection published its directory")
                    finally:
                        restore()
            with self.subTest(path=name, restored=True):
                self.assertRebuilds(collect, runs, archive, self.root / name / "restored")

    def test_a_staged_document_the_standalone_check_rejects_is_not_published(self):
        """With only the engine of the staged `measurements.json` changed, each collector refuses before the rename
        and publishes nothing; the same runs collected unaltered reproduce the committed archive."""
        for name, collect, runs, archive in self.paths:
            folder = self.root / name / "staged"
            folder.mkdir()
            with self.subTest(path=name, staged="another engine"), altered_engine(self.screen, "ngspice 46"):
                output = folder / "rejected"
                with self.assertRaisesRegex(ValueError, "recorded inputs or (case|probe) list differ"):
                    collect(runs, output)
                self.assertFalse(output.exists(), "a rejected collection published its directory")
            with self.subTest(path=name, staged="the collector's document"):
                self.assertRebuilds(collect, runs, archive, output)
            with self.subTest(path=name, destination="exists"):
                with self.assertRaisesRegex(ValueError, "^output already exists: "):
                    collect(runs, output)

    def test_routed_collection_rejects_conflicting_input_hashes_from_environment(self):
        _, collect, runs, archive = self.paths[0]
        for key in ("gds_sha256", "device_and_capacitance_netlist_sha256"):
            with self.subTest(key=key):
                output = self.root / "routed" / key
                with self.assertRaisesRegex(ValueError, "recorded inputs or case list differ"):
                    collect(runs, output, environment={key: "0" * 64})
                self.assertFalse(output.exists())
                self.assertRebuilds(collect, runs, archive, output)

    def test_an_unknown_unit_in_a_run_is_refused_by_name_before_publication_however_it_ran(self):
        """A unit of another circuit appended to the last run, failed or passed, makes each collector name it and
        publish nothing; the same runs collected unaltered still reproduce the committed archive."""
        for name, collect, runs, archive in self.paths:
            last = run_folders(runs)[-1]
            units = units_of(last)
            for status in ("error", "pass"):
                with self.subTest(path=name, status=status), report_as(
                        last, units=[*units, {"id": OTHER_CIRCUIT_UNIT, "status": status}]):
                    output = self.root / name / f"unknown-{status}"
                    with self.assertRaisesRegex(ValueError, f"^unknown unit {OTHER_CIRCUIT_UNIT}$"):
                        collect(runs, output)
                    self.assertFalse(output.exists(), "a refused collection published its directory")
            with self.subTest(path=name, restored=True):
                self.assertRebuilds(collect, runs, archive, self.root / name / "unaltered")

    def test_a_local_run_is_refused_before_publication(self):
        """A run whose report names the local backend rather than the batch fleet ends each collection, and
        nothing is published."""
        for name, collect, runs, _ in self.paths:
            with self.subTest(path=name), report_as(run_folders(runs)[-1], backend="local"):
                output = self.root / name / "local"
                with self.assertRaisesRegex(ValueError, "^a batch fleet report is required$"):
                    collect(runs, output)
                self.assertFalse(output.exists(), "a refused collection published its directory")

    def test_the_routed_record_rebuilds_from_a_run_that_lost_a_unit_and_the_rerun_of_it(self):
        """The load run reports its last unit failed, as an interrupted job leaves it, and a later run reports
        that unit alone passed: the collector skips the first, reads the second and publishes the committed
        record; without the rerun the completeness check names the missing case."""
        _, collect, runs, archive = self.paths[0]
        load = runs[0][0]
        unit = units_of(load)[-1]
        rerun = self.root / "routed" / "rerun"
        rerun.mkdir()
        shutil.copytree(load / unit["id"], rerun / unit["id"])
        (rerun / "report.json").write_text(json.dumps({"mode": "decks", "backend": "batch", "units": [unit]}))
        with report_as(load, units=[*units_of(load)[:-1],
                                    {**unit, "status": "error", "diagnostics": "batch_shard_unfinished"}]):
            self.assertRebuilds(collect, [*runs, (rerun, ("load",))], archive, self.root / "routed" / "rerun-collected")
            with self.assertRaisesRegex(ValueError, f"^incomplete cases: \\['{unit['id']}'\\]$"):
                collect(runs, self.root / "routed" / "still-lost")
            self.assertFalse((self.root / "routed" / "still-lost").exists())


if __name__ == "__main__":
    unittest.main()
