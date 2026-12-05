"""Bind the nominal HV voltage measurements to the exact device deck and stream."""

import gzip
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

HV = Path(__file__).resolve().parents[2] / "layout" / "hv"
sys.path.insert(0, str(HV.parents[1] / "sim"))
from harness.simgate import requires_pdk

COMPACT = HV / "experiments" / "compact"


def compact_archiver():
    """Load the compact archiver with the HV `compare` its bench imports, leaving `sys` as it was."""

    def load(name, path):
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        return module

    with patch.object(sys, "path", list(sys.path)), patch.dict(sys.modules):
        load("compare", HV.parents[1] / "sim/hv-variant/compare.py")
        return load("compact_simulate", COMPACT / "simulate.py")


class PhysicalDeviceReplay(unittest.TestCase):
    def test_compact_render_and_simulations_match_the_published_layout(self):
        study = HV / "experiments" / "compact"
        record = json.loads((study / "verification.json").read_text())
        self.assertEqual(record["render"]["gds_sha256"], record["gds_sha256"])
        self.assertEqual(
            sha256((study / "charge_pump_hv.png").read_bytes()).hexdigest(),
            record["render"]["png_sha256"],
        )
        subprocess.run([sys.executable, study / "simulate.py", "check"], check=True)

    def test_each_physical_device_has_one_pdk_call(self):
        record = json.loads((HV / "record.json").read_text())
        result = json.loads((HV / "electrical.json").read_text())
        deck = (HV / "extracted.spice").read_bytes()
        self.assertEqual(sha256(deck).hexdigest(), result["extracted_device_netlist_sha256"])
        self.assertEqual(sha256((HV / "charge_pump_hv.gds").read_bytes()).hexdigest(), result["gds_sha256"])
        calls = [line.lower().split() for line in deck.decode().splitlines() if line.startswith("X")]
        self.assertEqual(len({row[0] for row in calls}), result["physical_model_calls"])
        models = Counter()
        for row in calls:
            with self.subTest(device=row[0]):
                self.assertFalse(any(arg.startswith("m=") for arg in row))
                model, = (arg for arg in row if arg in record["instances_by_model"])
                models[model] += 1
                if model.endswith("10v0_asym"):
                    self.assertTrue({"ad=37.6p", "pd=41.88u", "as=17.6p", "ps=80.88u"} <= set(row))
        self.assertEqual(models, record["instances_by_model"])
        self.assertEqual(len(calls), record["instances"])


class CompactArchive(unittest.TestCase):
    """Rebuild `results/` from the committed logs laid out as the runs that produced them."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.simulate = compact_archiver()
        self.committed = COMPACT / "results"
        measurements = json.loads((self.committed / "measurements.json").read_text())
        recorded = {**measurements["results"], "external": measurements["external"]}
        model = gzip.decompress(self.simulate.bench.NETLIST.read_bytes())
        self.cases = sorted(recorded)
        self.batch_runs, self.local_runs = [], {}
        for uid, backend in measurements["backend_by_case"].items():
            spec = self.simulate.deck(uid).encode()
            self.assertEqual(sha256(spec).hexdigest(), recorded[uid]["deck_sha256"], uid)
            with gzip.open(self.committed / f"{uid}.log.gz", "rb") as log:
                raw = log.read()
            self.assertEqual(sha256(raw).hexdigest(), recorded[uid]["log_sha256"], uid)
            run = self.root / backend / uid
            folder = run / uid if backend == "batch" else run
            folder.mkdir(parents=True)
            (folder / "charge_pump_hv.spice").write_bytes(model)
            (folder / "stdout.bin").write_bytes(raw)
            (folder / "stderr.bin").write_bytes(b"")
            if backend == "batch":
                self.batch_runs.append(run)
                (folder / f"{uid}.cir").write_bytes(spec)
                (folder / "unit.json").write_text(json.dumps({
                    "key": {"engine": "ngspice", "engine_version": "47",
                            "deck_sha256": sha256(spec).hexdigest(),
                            "includes": {"charge_pump_hv.spice": sha256(model).hexdigest()},
                            "deck": f"{uid}.cir"},
                    "result": {"id": uid, "status": "pass", "exit_code": 0, "engine_version": "47",
                               "deck_sha256": sha256(spec).hexdigest()}}))
            else:
                self.local_runs[uid] = run
                (folder / "bench.cir").write_bytes(spec)
                (folder / "version.txt").write_text("ngspice-47\n")
        self.output = self.root / "results"
        self.simulate.RESULTS = self.output

    def archive(self):
        """Run the archiver into a scratch `results/`, listing the decks each phase renders and the directory the replay reads."""
        renders = {"record construction": [], "final replay": []}
        self.staged = []
        phase = ["record construction"]
        deck, check = self.simulate.deck, self.simulate.check

        def rendered(case):
            renders[phase[0]].append(case)
            return deck(case)

        def replayed(directory):
            phase[0] = "final replay"
            self.staged.append((directory, sorted(p.name for p in directory.iterdir()), self.output.exists()))
            return check(directory)

        with patch.multiple(self.simulate, deck=rendered, check=replayed):
            self.simulate.archive(self.batch_runs, self.local_runs)
        return renders

    def assertPublishedArchive(self):
        names = sorted(path.name for path in self.committed.iterdir())
        self.assertEqual(sorted(path.name for path in self.output.iterdir()), names)
        self.assertEqual((self.output / "measurements.json").read_bytes(),
                         (self.committed / "measurements.json").read_bytes())
        for name in names:
            if name.endswith(".log.gz"):
                with gzip.open(self.output / name, "rb") as produced, \
                        gzip.open(self.committed / name, "rb") as log:
                    self.assertEqual(produced.read(), log.read(), name)

    @requires_pdk()
    def test_archive_rebuilds_the_committed_measurements_and_logs(self):
        self.archive()
        self.assertPublishedArchive()

    @requires_pdk()
    def test_record_construction_renders_each_deck_once_and_the_replay_one_more(self):
        renders = self.archive()
        self.assertEqual(renders["record construction"], self.cases)
        self.assertEqual(renders["final replay"], ["external"])

    @requires_pdk()
    def test_an_altered_deck_is_rejected_before_the_output_directory_exists(self):
        fleet = self.batch_runs[0]
        altered = [(self.local_runs["external"] / "bench.cir", "external: local deck differs"),
                   (self.local_runs["load-low_line"] / "bench.cir", "load-low_line: local deck differs"),
                   (fleet / fleet.name / f"{fleet.name}.cir",
                    f"{fleet.name}: fleet unit does not bind this deck")]
        for deck, message in altered:
            original = deck.read_bytes()
            deck.write_bytes(original + b"* altered\n")
            with self.subTest(deck=deck), self.assertRaisesRegex(ValueError, message):
                self.archive()
            self.assertFalse(self.output.exists())
            deck.write_bytes(original)

    @requires_pdk()
    def test_the_replay_reads_the_staged_files_before_the_directory_is_published(self):
        self.archive()
        (directory, names, published), = self.staged
        self.assertFalse(published)
        self.assertEqual(directory.parent.parent, self.root)
        self.assertEqual(names, sorted(path.name for path in self.committed.iterdir()))

    @requires_pdk()
    def test_a_rejected_replay_leaves_no_output_and_the_retry_publishes(self):
        log = self.local_runs["external"] / "stdout.bin"
        original = log.read_bytes()
        log.write_bytes(original.replace(self.simulate.NO_COMPATIBILITY,
                                         b"Compatibility modes selected: hs a"))
        with self.assertRaisesRegex(ValueError, "external: run used an ngspice compatibility mode"):
            self.simulate.archive(self.batch_runs, self.local_runs)
        self.assertEqual(sorted(path.name for path in self.root.iterdir()), ["batch", "local"])
        log.write_bytes(original)
        self.simulate.archive(self.batch_runs, self.local_runs)
        self.assertPublishedArchive()

    @requires_pdk()
    def test_an_existing_output_is_refused_and_left_untouched(self):
        self.simulate.archive(self.batch_runs, self.local_runs)
        (self.output / "keep.txt").write_text("previous archive\n")
        before = {path.name: path.read_bytes() for path in self.output.iterdir()}
        with self.assertRaisesRegex(ValueError, "output already exists"):
            self.simulate.archive(self.batch_runs, self.local_runs)
        self.assertEqual({path.name: path.read_bytes() for path in self.output.iterdir()}, before)
