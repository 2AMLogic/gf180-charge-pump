"""The fast-hot hold miss of the landed pump (issue #271): the trace, the two repair circuits and their records."""

import contextlib
import gzip
import io
import json
import re
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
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
        for variant in bench.VARIANTS:
            with self.subTest(variant=variant):
                metered = bench.circuit_text(variant, ammeters=True).decode().splitlines()
                diodes = [line.split() for line in metered if line.startswith("XD")]
                self.assertEqual(len(diodes), 40)
                self.assertTrue(all(card[1:5] == ["xsh1_cs", "xsh1_cs", "vsh1", "vss"] for card in diodes))
                self.assertEqual([line for line in metered if "vsh1" in line and not line.startswith("XD")],
                                 ["VSH1 vsh1 vss 0"])
                self.assertNotIn("VSH1 xsh1_cs vss 0", metered)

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

    def test_d3_table_identifies_the_eight_unit_study_at_the_added_corners(self):
        study = json.loads((SCREEN / "results/measurements.json").read_text())
        provenance = bench().screen.input_hashes()
        self.assertEqual(study["gds_sha256"], provenance["gds_sha256"])
        self.assertEqual(study["device_and_capacitance_netlist_sha256"]["bypass8"],
                         provenance["device_and_capacitance_netlist_sha256"]["bypass8"])
        spec = " ".join(self.spec.split())
        for corner in ADDED:
            measurements = study["results"][f"load-{corner}-bypass8"]["measurements"]
            verdict = "pass" if 8.0 <= measurements["hold_min"] <= measurements["hold_max"] <= 9.0 else "**FAIL**"
            row = (f"| {label(corner)} | {measurements['hold_min']:.5f}–{measurements['hold_max']:.5f} "
                   f"| {measurements['settled_min']:.5f}–{measurements['settled_max']:.5f} | {verdict} "
                   f"| {measurements['all_max']:.5f} | {'pass' if measurements['all_max'] <= 9.5 else '**FAIL**'} |")
            with self.subTest(corner=corner):
                self.assertIn(row, spec)
        self.assertIn("earlier eight-unit bypass study", spec)
        self.assertIn("All four 24 µs HV2 and HV3 baselines remain unmeasured", spec)
        self.assertIn(provenance["gds_sha256"][:8], spec)
        self.assertIn(provenance["device_and_capacitance_netlist_sha256"]["bypass8"][:8], spec)
        self.assertIn("the stage-1 shunt draws 1.3 mA at that corner", spec)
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

    def test_the_readme_identifies_the_extraction_for_each_baseline(self):
        receipts = self.bench.routed.input_hashes()
        sentinels = json.loads((KNEE.parent / "routed-corners/results/measurements.json").read_text())
        for key, digest in receipts.items():
            self.assertEqual(sentinels[key], digest)
            self.assertIn(digest[:8], SPEC.read_text())
        readme = (KNEE / "README.md").read_text()
        study = json.loads((SCREEN / "results/measurements.json").read_text())
        for corner in self.bench.screen.SCREENED:
            if corner in ADDED:
                source = f"{label(corner)} | study, eight units"
                row = study["results"][f"load-{corner}-bypass8"]
            else:
                source = f"`{corner}` | landed"
                row = sentinels["results"][f"load-{corner}"]
            m = row["measurements"]
            self.assertIn(f"| {source} | {m['hold_min']:.5f}–{m['hold_max']:.5f} |", readme)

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
            with self.bench.screen.circuit(8) if name == "study" else self.bench.circuit(name):
                pairs = self.bench.routed.physical_pairs()
            raw = gzip.decompress(path.read_bytes()).decode()
            return pairs.extrema(self.bench.compare.read_measurements(raw, pairs.keys))[("xdut.v1", "0")][1]

        for name, path in (("study", SCREEN / "results" / f"load-{MISSING}-bypass8.log.gz"),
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

    def test_mixed_concurrent_decks_match_serial_and_preserve_routed_inputs(self):
        bench = self.bench
        plan = bench.plan_of(["landed+ammeters@ff_125c", "knee@ff_125c"])
        expected = [bench.probe_deck(*item) for item in plan]
        self.assertNotEqual(*expected)
        inputs = bench.routed.NETLIST, bench.routed.INVENTORY
        original = bench.routed.circuit_pairs
        both_workers = threading.Barrier(2)

        def interleave(netlist, inventory):
            both_workers.wait(timeout=5)
            self.assertEqual((bench.routed.NETLIST, bench.routed.INVENTORY), inputs)
            return original(netlist, inventory)

        with patch.object(bench.routed, "circuit_pairs", interleave), ThreadPoolExecutor(max_workers=2) as pool:
            actual = list(pool.map(lambda item: bench.probe_deck(*item), plan))
        self.assertEqual(actual, expected)
        self.assertEqual((bench.routed.NETLIST, bench.routed.INVENTORY), inputs)

    def test_collector_and_replay_reject_swapped_logs_even_with_matching_record_hashes(self):
        bench = self.bench
        target = bench.probe_id(bench.point(MISSING), "knee", False)

        def archived(uid, suffix):
            return gzip.decompress((KNEE / "probes" / f"{uid}.{suffix}.gz").read_bytes())

        for wrong_item in ("knee@high_cold", "diode@ff_125c", "landed+ammeters@ff_125c"):
            point, variant, ammeters = bench.plan_of([wrong_item])[0]
            wrong = bench.probe_id(point, variant, ammeters)
            raw = archived(wrong, "log")
            with self.subTest(wrong=wrong), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                folder = root / target
                folder.mkdir()
                for dest, suffix in (("deck.cir", "cir"), ("charge_pump_hv.spice", "spice")):
                    (folder / dest).write_bytes(archived(target, suffix))
                (folder / "log.txt").write_bytes(raw)
                with self.assertRaisesRegex(ValueError, "legacy probe log"):
                    bench.collect_probes_folders([folder], root / "collected")
                self.assertFalse((root / "collected").exists())

                for suffix in ("cir", "spice", "log"):
                    blob = raw if suffix == "log" else archived(target, suffix)
                    (root / f"{target}.{suffix}.gz").write_bytes(gzip.compress(blob))
                row = {**self.rows[target], "log_sha256": sha256(raw).hexdigest(),
                       "measurements": self.rows[wrong]["measurements"]}
                with self.assertRaisesRegex(ValueError, "legacy probe log"):
                    bench.check_probes(root, {**self.document, "probes": [row]})

    def test_the_binder_publishes_through_the_routed_bench_s_writer_and_rebuilds_the_committed_archive(self):
        """The shared writer rebuilds the committed probes at a string destination."""
        bench = self.bench
        committed = KNEE / "probes"
        calls = []
        writer = bench.routed.publish_files

        def recorded(output, files, document, verify=None):
            calls.append(sorted(files))
            return writer(output, files, document, verify)

        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            root = Path(tmp)
            folders = []
            for row in self.document["probes"]:
                folder = root / row["id"]
                folder.mkdir()
                for dest, suffix in (("deck.cir", "cir"), ("charge_pump_hv.spice", "spice"), ("log.txt", "log")):
                    (folder / dest).write_bytes(gzip.decompress((committed / f"{row['id']}.{suffix}.gz").read_bytes()))
                folders.append(folder)
            with patch.object(bench.routed, "publish_files", recorded):
                bench.collect_probes_folders(folders, str(root / "rebuilt"))
            self.assertEqual(calls, [sorted(p.name for p in committed.glob("*.gz"))])
            rebuilt = root / "rebuilt"
            self.assertEqual({p.name for p in rebuilt.iterdir()}, {p.name for p in committed.iterdir()})
            # CI uses Linux CPython 3.12. Other runtimes can write a different gzip OS header.
            exact_gzip = (
                sys.platform == "linux" and sys.implementation.name == "cpython" and sys.version_info[:2] == (3, 12)
            )
            for path in committed.iterdir():
                with self.subTest(file=path.name):
                    expected = path.read_bytes()
                    actual = (rebuilt / path.name).read_bytes()
                    if path.suffix == ".gz" and not exact_gzip:
                        expected = gzip.decompress(expected)
                        actual = gzip.decompress(actual)
                    self.assertEqual(actual, expected)

    def test_the_log_publisher_keys_its_logs_and_takes_a_str_destination_like_the_writer(self):
        """`publish` keeps its signature: each log is written as `<uid>.log.gz` beside the document, under a `str`
        destination as under a `Path`."""
        bench = self.bench
        with tempfile.TemporaryDirectory() as tmp:
            bench.routed.publish(tmp + "/logs", {"a": b"first", "b": b"second"}, "{}\n")
            published = {p.name: p.read_bytes() for p in Path(tmp, "logs").iterdir()}
        self.assertEqual(sorted(published), ["a.log.gz", "b.log.gz", "measurements.json"])
        self.assertEqual({name: gzip.decompress(blob) for name, blob in published.items() if name != "measurements.json"},
                         {"a.log.gz": b"first", "b.log.gz": b"second"})

    def test_new_simulator_titles_bind_point_variant_and_instrumentation(self):
        bench = self.bench
        point = bench.point(MISSING)
        # Use an original log's measurement lines with the title a new deck emits.
        uid = bench.probe_id(point, "knee", False)
        raw = gzip.decompress((KNEE / "probes" / f"{uid}.log.gz").read_bytes())
        deck = bench.probe_deck(point, "knee").encode()
        circuit = bench.circuit_text("knee")
        for item in ("knee@ff_125c", "diode@ff_125c", "knee+ammeters@ff_125c", "knee@high_cold"):
            other = bench.probe_deck(*bench.plan_of([item])[0]).splitlines()[0].lower().encode()
            log = re.sub(rb"(?m)^Circuit: .*", b"Circuit: " + other, raw)
            with self.subTest(item=item):
                if item == "knee@ff_125c":
                    self.assertEqual(bench.verified_probe(point, "knee", False, circuit, deck, log),
                                     self.rows[uid]["measurements"])
                else:
                    with self.assertRaisesRegex(ValueError, "identity"):
                        bench.verified_probe(point, "knee", False, circuit, deck, log)

    def test_the_landed_shunt_takes_more_than_the_upper_stages_receive_at_the_missing_corner(self):
        bench = self.bench
        trace = self.rows[bench.probe_id(bench.point(MISSING), "landed", True)]["measurements"]
        hold = f"{trace['hold_min']:.5f}–{trace['hold_max']:.5f} V"
        for path in (KNEE / "README.md", HV / "README.md", SPEC):
            self.assertIn(hold, path.read_text(), path)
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
