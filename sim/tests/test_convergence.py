"""Regression checks for timestep grading and append-only convergence evidence."""

import gzip
import hashlib
import json
import shutil
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from sim.tests.test_enable_start import write_trace
from sim.tests.test_ngspice_screen import load_script


ACTIVE = Path(__file__).resolve().parents[1] / "active-regulation"
CONVERGENCE = load_script(ACTIVE / "convergence.py")


class ConvergenceTest(unittest.TestCase):
    def test_bound_crossings_in_both_directions(self):
        for values, above in (
            ([5.490, 5.510, 5.511, 5.511], [False, True, True, True]),
            ([5.511, 5.499, 5.498, 5.498], [True, False, False, False]),
            ([5.500] * 4, [False] * 4),
        ):
            with self.subTest(values=values):
                steps = CONVERGENCE["STEPS_NS"]
                rows = [{"case": "s8_release_free", "step_ns": dt, "row": {"release_peak_v": v, "max_recorded_step_ns": dt}}
                        for dt, v in zip(steps, values)]
                result = CONVERGENCE["verdicts"](rows)["s8_release_free"]
                self.assertEqual([result["peaks"][str(s)]["exceeds_limit"] for s in steps], above)
                self.assertEqual(result["delta_within_half_margin"], len(set(values)) == 1)
                self.assertTrue(result["pairs"][-1]["within_half_margin"])
                self.assertNotIn("exceedance_is_solver_artifact", result)

    def test_regrade_preserves_the_fleet_record_and_its_inputs(self):
        records = ACTIVE / "records"
        source = (records / "convergence.json").read_bytes()
        grade = json.loads((records / "convergence-grade.json").read_bytes())
        rows = json.loads(source)["records"]
        self.assertEqual(grade["source_sha256"], hashlib.sha256(source).hexdigest())
        self.assertEqual(grade["summary"], CONVERGENCE["verdicts"](rows))
        for unit, row in zip(CONVERGENCE["plan"](), rows, strict=True):
            self.assertEqual(unit["id"], row["id"])
            self.assertEqual(hashlib.sha256(unit["text"].encode()).hexdigest(), row["deck_sha256"])
            log = gzip.decompress((records / "convergence-logs" / (unit["id"] + ".log.gz")).read_bytes())
            self.assertEqual(hashlib.sha256(log).hexdigest(), row["log_sha256"])

    def test_voltage_tolerance_control_replays_at_the_same_hotspot(self):
        records = ACTIVE / "records"
        control = json.loads((records / "thin-ds-voltage-tolerance.json").read_bytes())
        unit = next(u for u in CONVERGENCE["plan"]() if u["id"] == control["base_unit"])
        self.assertEqual(hashlib.sha256(unit["text"].encode()).hexdigest(), control["base_deck_sha256"])
        options = ".options method=gear maxord=2"
        self.assertEqual(unit["text"].count(options), 1)
        self.assertEqual(control["options_line"], options + " reltol=1e-6 vntol=1e-8")
        tight = unit["text"].replace(options, control["options_line"])
        self.assertEqual(hashlib.sha256(tight.encode()).hexdigest(), control["deck_sha256"])
        log = gzip.decompress((records / "thin-ds-voltage-tolerance.log.gz").read_bytes())
        self.assertEqual(hashlib.sha256(log).hexdigest(), control["log_sha256"])
        row = unit["parse"](records, log.decode())
        peak, where = CONVERGENCE["peak"](unit["case"], row)
        self.assertEqual(control["measurements"],
                         {"end_time": row["measurements"]["end_time"], "thin_ds_v": peak, "instance": where})
        self.assertIn(f"{peak:.8f} V", (ACTIVE.parents[1] / "spec/0001-target-spec.md").read_text())

    def test_thin_ds_resolution_during_startup(self):
        records = ACTIVE / "records"
        evidence = json.loads((records / "thin-ds-startup.json").read_bytes())
        archive = records / evidence["archive"]
        self.assertEqual(hashlib.sha256(archive.read_bytes()).hexdigest(), evidence["archive_sha256"])
        units = {u["id"]: u for u in CONVERGENCE["plan"]()}
        peaks = []
        with zipfile.ZipFile(archive) as bundle:
            for run in evidence["runs"]:
                base = units[run["base_unit"]]["text"]
                self.assertEqual(hashlib.sha256(base.encode()).hexdigest(), run["base_deck_sha256"])
                prefix = run["directory"] + "/"
                deck = bundle.read(prefix + "bench.cir").decode()
                circuit, control = deck.split(".control\n")
                self.assertEqual(circuit, base.split(".control\n")[0].replace(
                    "maxord=2", f"maxord=2 reltol={run['reltol']} vntol={run['vntol']}"))
                pairs = CONVERGENCE["screen"].TerminalPairs.of(circuit, reverse_pnp=True)
                _, (drain, _, source, _) = pairs.devices[evidence["instance"]]
                self.assertIn(f"let thin_ds_v = vecmax(abs(v({drain})-v({source})))", control.splitlines())
                step = run["step_ns"]
                self.assertIn(f"tran {step}n 0.5u 0 {step}n", control.splitlines())
                values = CONVERGENCE["screen"].read_measurements(
                    bundle.read(prefix + "output.log").decode(), {"end_time", "thin_ds_v"})
                self.assertEqual(values, run["measurements"])
                self.assertEqual(values["end_time"], 0.5e-6)
                peaks.append(values["thin_ds_v"])
        self.assertEqual([(r["step_ns"], r["reltol"], r["vntol"]) for r in evidence["runs"]],
                         [(0.1, "1e-6", "1e-8"), (0.1, "1e-7", "1e-9"), (0.05, "1e-7", "1e-9")])
        floor = max(abs(peaks[2] - peaks[1]), abs(peaks[1] - peaks[0]), 1e-9 + 1e-7 * 3.63, 1e-10)
        self.assertGreater(min(peaks) - 3.63, floor)
        self.assertIn(f"{peaks[2]:.8f} V", (ACTIVE.parents[1] / "spec/0001-target-spec.md").read_text())

    def test_collection_failure_retry_and_changed_evidence(self):
        planned = [u for u in CONVERGENCE["plan"]() if u["case"] == "thin_ds"]
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp) / "run"
            run.mkdir()
            records = Path(tmp) / "records"
            units = []
            for deck in planned:
                name = deck["id"]
                archived = ACTIVE / f"records/convergence-logs/{name}.log.gz"
                (run / name).write_bytes(gzip.decompress(archived.read_bytes()))
                units.append({"id": name, "status": "pass", "engine_version": 47,
                              "stdout": name, "stderr": "stderr", "outputs": [],
                              "deck_sha256": hashlib.sha256(deck["text"].encode()).hexdigest()})
            (run / "stderr").touch()
            report = {"mode": "decks", "units": units}

            def collect():
                (run / "report.json").write_text(json.dumps(report))
                return CONVERGENCE["collect"](run)

            def snapshot():
                return {p.relative_to(records): p.read_bytes() for p in records.rglob("*") if p.is_file()}

            with patch.dict(CONVERGENCE["collect"].__globals__,
                            RECORDS=records, plan=lambda: planned):
                first = collect()
                before = snapshot()
                times = {p: (records / p).stat().st_mtime_ns for p in before}
                self.assertEqual(first, collect())
                self.assertEqual({p: (records / p).stat().st_mtime_ns for p in before}, times)
                # Same unit ID and a valid result from a different solver deck.
                control = json.loads((ACTIVE / "records/thin-ds-voltage-tolerance.json").read_bytes())
                unit = next(u for u in units if u["id"] == control["base_unit"])
                stdout = run / unit["stdout"]
                original = stdout.read_bytes()
                stdout.write_bytes(gzip.decompress((ACTIVE / "records/thin-ds-voltage-tolerance.log.gz").read_bytes()))
                for submitted_hash in (control["deck_sha256"], None):
                    with self.subTest(submitted_hash=submitted_hash):
                        if submitted_hash is None:
                            del unit["deck_sha256"]
                        else:
                            unit["deck_sha256"] = submitted_hash
                        with self.assertRaisesRegex(SystemExit, unit["id"] + ".*deck_sha256"):
                            collect()
                        self.assertEqual(snapshot(), before)
                unit["deck_sha256"] = control["base_deck_sha256"]
                stdout.write_bytes(original)
                with (run / units[0]["stdout"]).open("ab") as handle:
                    handle.write(b"\n")
                units[1]["status"] = "fail"
                with self.assertRaisesRegex(SystemExit, units[1]["id"]):
                    collect()
                self.assertEqual(snapshot(), before)

                units[1]["status"] = "pass"
                second = collect()
                self.assertNotEqual(first, second)
                for path, data in before.items():
                    self.assertEqual((records / path).read_bytes(), data)
                for record in (first, second):
                    for row in json.loads(record.read_text())["records"]:
                        log = record.parent / "logs" / (row["id"] + ".log.gz")
                        self.assertEqual(hashlib.sha256(gzip.decompress(log.read_bytes())).hexdigest(),
                                         row["log_sha256"])

    def test_each_release_fixture_refuses_a_coarse_trace_and_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            for fixture, case in ((True, "s8_release_discharged"), (False, "s8_release_free")):
                unit = next(u for u in CONVERGENCE["plan"]() if u["case"] == case and u["step_ns"] == 0.1)
                folder = Path(tmp)
                write_trace(folder, fixture, 5.51, vin=CONVERGENCE["S8_POINT"].vin).replace(folder / "trace.txt")
                with self.assertRaisesRegex(ValueError, "requested 0.1 ns"):
                    unit["parse"](folder, "")
                row = {"release_peak_v": 5.51, "max_recorded_step_ns": 0.2}
                with self.assertRaisesRegex(ValueError, "requested 0.1 ns"):
                    CONVERGENCE["verdicts"]([{"case": case, "step_ns": 0.1, "row": row}])

    def test_s8_peak_replays_from_verified_waveforms_after_the_run_is_removed(self):
        planned = [u for u in CONVERGENCE["plan"]() if u["case"] == "s8_release_free"]
        with tempfile.TemporaryDirectory() as tmp:
            records = Path(tmp) / "records"
            run = Path(tmp) / "run"
            run.mkdir()
            units = []
            for deck in planned:
                uid = deck["id"]
                folder = run / uid
                folder.mkdir()
                source = write_trace(folder, False, 5.51, vin=CONVERGENCE["S8_POINT"].vin,
                                     step_ns=deck["step_ns"])
                source.rename(folder / "trace.txt")
                trace_hash = hashlib.sha256((folder / "trace.txt").read_bytes()).hexdigest()
                archived = ACTIVE / f"records/convergence-logs/{uid}.log.gz"
                (folder / "stdout").write_bytes(gzip.decompress(archived.read_bytes()))
                (folder / "stderr").touch()
                unit = {"id": uid, "status": "pass", "engine_version": 47,
                        "stdout": f"{uid}/stdout", "stderr": f"{uid}/stderr", "outputs": ["trace.txt"],
                        "deck_sha256": hashlib.sha256(deck["text"].encode()).hexdigest()}
                (folder / "unit.json").write_text(json.dumps({
                    "key": {"deck_sha256": unit["deck_sha256"]}, "result": unit,
                    "output_sha256": {"trace.txt": trace_hash},
                }))
                units.append(unit)
            (run / "report.json").write_text(json.dumps({"mode": "decks", "units": units}))

            with patch.dict(CONVERGENCE["collect"].__globals__, RECORDS=records, plan=lambda: planned):
                record = CONVERGENCE["collect"](run)
                self.assertEqual(record, CONVERGENCE["collect"](run))
                with (folder / "trace.txt").open("ab") as stream:
                    stream.write(b"\n")
                with self.assertRaisesRegex(ValueError, "trace.txt.*output_sha256"):
                    CONVERGENCE["collect"](run)
            self.assertEqual(list(record.parent.parent.iterdir()), [record.parent])
            shutil.rmtree(run)
            for deck, unit in zip(planned, json.loads(record.read_bytes())["records"], strict=True):
                log_path = record.parent / "logs" / (unit["id"] + ".log.gz")
                log = gzip.decompress(log_path.read_bytes())
                self.assertEqual(hashlib.sha256(log).hexdigest(), unit["log_sha256"])
                with zipfile.ZipFile(record.parent / unit["trace_archive"]) as saved:
                    self.assertEqual(hashlib.sha256(saved.read("trace.txt")).hexdigest(), unit["trace_sha256"])
                    replayed = deck["parse"](zipfile.Path(saved), log.decode())
                self.assertEqual(json.loads(json.dumps(replayed)), unit["row"])
                self.assertEqual(replayed["release_peak_v"], 5.51)
