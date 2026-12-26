"""The EN-low start-up bench keeps compare.py's decks, limits and windows and adds only the option's timeline (#152)."""

import gzip
import hashlib
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
ACTIVE = Path(__file__).resolve().parents[1] / "active-regulation"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "sim"))
sys.path.insert(0, str(ROOT / "sim" / "topology-compare"))
sys.path.insert(0, str(ROOT / "design"))
sys.path.insert(0, str(ACTIVE))
import compare  # noqa: E402
import entry_hold as bench  # noqa: E402
import generate_netlist as generator  # noqa: E402
import generate_netlist_en_low_cut as option  # noqa: E402
from harness.simgate import requires_pdk  # noqa: E402

RECORD = ACTIVE / "records" / "entry-hold.json"
LOGS = ACTIVE / "records" / "entry-hold-logs"
PROVENANCE = {"deck_sha256", "log_sha256", "fleet_engine_version", "log_file", "fleet_run", "fleet_job_id"}


def assert_record_replays(test, document, logs):
    """A qualification record must identify the reporting job for every measurement."""
    test.assertEqual(document["schema_version"], 3, "qualification requires per-unit fleet provenance")
    runs = document["runs"]
    for run in runs:
        test.assertEqual(len(run["unit_jobs"]), run["passed"])
        for job in run["unit_jobs"].values():
            test.assertIn(job, run["job_ids"])
    for stored in document["records"]:
        uid = stored["id"]
        index = stored["fleet_run"]
        test.assertIs(type(index), int, uid)
        test.assertIn(index, range(1, len(runs) + 1), uid)
        test.assertEqual(stored["fleet_job_id"], runs[index - 1]["unit_jobs"][uid], uid)
    assert_archive_replays(test, document, logs)


def assert_archive_replays(test, document, logs):
    """Reproduce the electrical measurements independently of fleet attribution."""
    test.assertEqual(document["circuits"], {
        name: {"netlist_sha256": hashlib.sha256(netlist().encode()).hexdigest()} for name, netlist in bench.CIRCUITS.items()})
    test.assertEqual(document["inputs"]["committed_file_sha256"],
                     hashlib.sha256(compare.DESIGN_NETLIST.read_bytes()).hexdigest())
    test.assertEqual(document["inputs"]["compare_sha256"], hashlib.sha256(Path(compare.__file__).read_bytes()).hexdigest())
    test.assertEqual(document["inputs"]["option_sha256"], hashlib.sha256(Path(option.__file__).read_bytes()).hexdigest())
    test.assertEqual([r["id"] for r in document["records"]],
                     [bench.unit_id(*case) for name in bench.CIRCUITS for case in bench.cases(name)])
    for stored in document["records"]:
        uid = stored["id"]
        archive = logs / stored.get("log_file", f"{uid}.log.gz")
        raw = gzip.decompress(archive.read_bytes())
        test.assertEqual(hashlib.sha256(raw).hexdigest(), stored["log_sha256"], uid)
        fresh = bench.row(uid, raw.decode())
        test.assertEqual(stored["deck_sha256"], fresh.pop("deck_sha256"), f"{uid}: recorded deck hash differs")
        test.assertEqual(fresh, {k: v for k, v in stored.items() if k not in PROVENANCE}, uid)
    test.assertEqual(document["summary"], bench.summarize(document["records"]))


class Decks(unittest.TestCase):
    def test_the_committed_decks_are_compare_py_s_byte_for_byte(self):
        for timeline in bench.TIMELINES:
            for sentinel in bench.SENTINEL_POINTS:
                with self.subTest(sentinel=sentinel, timeline=timeline):
                    ours, *_ = bench.deck("committed", sentinel, timeline)
                    theirs, *_ = compare.build_deck("cross_coupled", bench.SENTINEL_POINTS[sentinel], "shunt",
                                                    bench.TIMELINES[timeline])
                    self.assertEqual(ours, theirs)
        self.assertEqual(bench.compare.DESIGN_NETLIST, compare.DESIGN_NETLIST)

    def test_the_option_s_deck_adds_its_timeline_and_changes_nothing_else(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "charge_pump.spice"
            path.write_text(option.netlist())
            for timeline_name, timeline in bench.TIMELINES.items():
                for sentinel, point in bench.SENTINEL_POINTS.items():
                    with self.subTest(sentinel=sentinel, timeline=timeline_name):
                        saved, compare.DESIGN_NETLIST = compare.DESIGN_NETLIST, path
                        try:
                            base, _, theirs_required, theirs_optional = compare.build_deck(
                                "cross_coupled", point, "shunt", timeline)
                        finally:
                            compare.DESIGN_NETLIST = saved
                        text, _, required, optional = bench.deck("cut", sentinel, timeline_name)
                        lines, extra_required, extra_optional = bench.extra_lines(point, timeline)
                        tail = "\n".join(lines) + "\nquit\n.endc\n.end\n"
                        self.assertTrue(text.endswith(tail))
                        without = text[:len(text) - len(tail)] + "quit\n.endc\n.end\n"
                        self.assertEqual(without, base)
                        saved = next(l.split() for l in text.splitlines() if l.startswith("save "))
                        self.assertTrue(all(f"v({node})" in saved for _, node in bench.EXCURSION_NETS))
                        for node in ("en_n", "en_d", "vbg", "ref", "vr", "pg", "apg", "shunt_gate"):
                            for window in ("preload", "all"):
                                for op in ("min", "max"):
                                    self.assertIn(f"{window}_{node}_{op}_v", extra_required)
                        self.assertEqual(sorted(required - set(theirs_required)), sorted(extra_required))
                        self.assertEqual([k for k in optional if k not in theirs_optional], extra_optional)
                        self.assertEqual(extra_optional, [f"t_{key}" for key, _, _ in bench.RISE_KEYS])

    def test_every_key_a_row_reads_is_one_its_deck_prints(self):
        """The parse (``row``) and the deck agree, so a fleet log is readable without running it."""
        for name in bench.CIRCUITS:
            for sentinel in bench.SENTINEL_POINTS:
                for timeline in bench.TIMELINES:
                    text, pairs, required, optional = bench.deck(name, sentinel, timeline)
                    printed = set(re.findall(r"(?m)^meas tran (\w+)", text))
                    printed |= set(re.findall(r"(?m)^print (pair\d+_(?:min|max))$", text))
                    printed.add("end_time")
                    with self.subTest(circuit=name, sentinel=sentinel, timeline=timeline):
                        self.assertEqual(required | set(optional), printed)
                        self.assertEqual(required & set(optional), set())
                        self.assertTrue(pairs.keys <= printed)

    @requires_pdk()
    def test_the_option_s_decks_include_the_option_not_the_committed_file(self):
        for unit in bench.units("cut"):
            self.assertEqual(unit["inputs"], ["decks/charge_pump.spice"])
        with tempfile.TemporaryDirectory() as folder:
            request = bench.render(Path(folder) / "req", "cut")
            self.assertEqual(len(request["decks"]), 10)
            self.assertEqual((Path(folder) / "req" / "decks" / "charge_pump.spice").read_text(), option.netlist())
            self.assertEqual(request["batch"]["capacity_wait_s"], 600)
            request = bench.render(Path(folder) / "plain", "committed")
            self.assertEqual((Path(folder) / "plain" / "decks" / "charge_pump.spice").read_text(), generator.netlist())
        self.assertEqual({u["id"] for u in bench.units("committed")},
                         {bench.unit_id("committed", s, t) for s in bench.SENTINEL_POINTS for t in bench.TIMELINES})

    def test_unit_ids_name_the_circuit_the_sentinel_and_the_timeline(self):
        for name in bench.CIRCUITS:
            for sentinel in bench.SENTINEL_POINTS:
                for timeline in bench.TIMELINES:
                    self.assertEqual(bench.circuit(bench.unit_id(name, sentinel, timeline)), (name, sentinel, timeline))
        for bad in ("entry-cut-nominal", "standby-gen-x", "entry-ported-nominal-full", "entry-cut-nominal-medium"):
            with self.subTest(unit=bad), self.assertRaises(ValueError):
                bench.circuit(bad)


class Rows(unittest.TestCase):
    def test_a_committed_row_has_no_sequencing(self):
        self.assertIsNone(bench.sequencing({"measurements": {"t_en_half": 1e-7}}))

    def test_the_sequencing_is_read_after_the_en_edge(self):
        m = {"t_en_half": 1.01e-7, "t_en_d": 1.51e-6, "t_pgood": 4.23e-6, "t_vr_1v": None}
        for name, _ in bench.EXCURSION_NETS:
            m[f"preload_{name}_min_v"], m[f"preload_{name}_max_v"] = -0.01, 3.3
            m[f"all_{name}_min_v"], m[f"all_{name}_max_v"] = -0.07, 3.63
        record = {"measurements": m, "derived": {"band_entry_us": 3.96}}
        out = bench.sequencing(record)
        self.assertAlmostEqual(out["rise_after_en_us"]["en_d"], 1.409, places=3)
        self.assertIsNone(out["rise_after_en_us"]["vr_1v"])
        self.assertAlmostEqual(out["pgood_after_en_us"], 4.129, places=3)
        self.assertEqual(out["band_entry_us"], 3.96)
        self.assertEqual(out["preload"]["vbg"], [-0.01, 3.3])
        self.assertEqual(out["whole_run"]["shunt_gate"], [-0.07, 3.63])

    def test_the_summary_counts_what_the_cut_adds(self):
        checks = {"s4_entry_and_hold": True, "s2_loaded_band": True, "pgood_low_until_4v5": True}
        own = [{"model": "pfet_06v0", "metric": "db_forward", "instance": "xp1.xm", "value_v": 0.87, "bound_v": 0.3}]
        fresh = [{"model": "pfet_03v3", "metric": "db", "instance": "xhdr.xt", "value_v": 3.697, "bound_v": 3.63}]

        def rows_of(timeline):
            out = []
            for circuit in ("committed", "cut"):
                for sentinel in ("nominal", "release"):
                    late = circuit == "cut" and sentinel == "nominal"
                    out.append({"circuit": circuit, "sentinel": sentinel, "timeline": timeline, "sequencing": None,
                                "exceedances": own + (fresh if late else []),
                                "measurements": {"idle_min": 0.0 if late else 4.9, "all_max": 5.07},
                                "derived": {"band_entry_us": None if late else 0.12,
                                            "checks": {**checks, "s4_entry_and_hold": not late}}})
            return out

        summary = bench.summarize(rows_of("full") + rows_of("short"))
        committed, cut = summary["by_circuit"]["committed-full"], summary["by_circuit"]["cut-full"]
        self.assertEqual((committed["s4_entry_and_hold_pass"], committed["band_entry_us"], committed["idle_min_v"]),
                         (2, [0.12, 0.12], 4.9))
        self.assertEqual(committed["s6_exceedance_classes"], ["pfet_06v0:db_forward:xp1.xm"])
        self.assertEqual((cut["sentinels"], cut["s4_entry_and_hold_pass"], cut["band_entry_none"],
                          cut["band_entry_us"], cut["idle_min_v"], cut["s6_exceedances"]),
                         (2, 1, ["nominal"], [0.12, 0.12], 0.0, 3))
        added = {"pfet_03v3:db:xhdr.xt": {"sentinels": ["nominal"], "peak_v": 3.697}}
        self.assertEqual(summary["s6_added_by_cut"], {"full": added, "short": added})
        full = rows_of("full")
        full[2]["exceedances"] = own
        self.assertEqual(bench.summarize(full + rows_of("short"))["s6_added_by_cut"]["full"], {})
        self.assertEqual(len(summary["by_circuit"]), 4)
        self.assertIsNone(summary["sequencing_nominal"])


class Collection(unittest.TestCase):
    """Exercise the collector using the staged layout of two klt batch reports."""

    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.output = root / "records" / "entry-hold.json"
        self.logs = self.output.with_name("entry-hold-logs")
        self.enterContext(patch.multiple(bench, OUTPUT=self.output, LOGS=self.logs))
        self.runs = []
        for name, netlist in bench.CIRCUITS.items():
            run = root / name
            self.runs.append(run)
            units = []
            for spec in bench.units(name):
                uid = spec["id"]
                directory = run / uid
                directory.mkdir(parents=True)
                (directory / f"{uid}.cir").write_text(spec["text"])
                (directory / "charge_pump.spice").write_text(netlist())
                _, _, required, _ = bench.deck(*bench.circuit(uid))
                timeline = bench.TIMELINES[bench.circuit(uid)[2]]
                values = dict.fromkeys(sorted(required), 0.0)
                values["end_time"] = timeline["tstop_s"]
                (directory / "stdout.bin").write_text("".join(f"{k} = {v}\n" for k, v in values.items()))
                (directory / "stderr.bin").write_text("")
                units.append({"id": uid, "status": "pass", "engine_version": 47,
                              "deck_sha256": hashlib.sha256(spec["text"].encode()).hexdigest(),
                              "stdout": f"{uid}/stdout.bin", "stderr": f"{uid}/stderr.bin"})
            report = {"mode": "decks", "backend": "batch", "units": units,
                      "environment": {"engine_version": 47, "remote": {"job_id": f"job-{name}"}}}
            (run / "report.json").write_text(json.dumps(report))

    def test_a_complete_collection_requires_matching_reported_and_staged_inputs(self):
        run = self.runs[-1]
        report_path = run / "report.json"
        original = report_path.read_bytes()
        for defect in ("backend", "no fleet job", "reported hash", "staged deck", "stale render", "included netlist"):
            report = json.loads(original)
            last = report["units"][-1]
            uid = last["id"]
            deck = run / uid / f"{uid}.cir"
            netlist = run / uid / "charge_pump.spice"
            rendered = deck.read_bytes()
            expected_netlist = netlist.read_bytes()
            if defect == "backend":
                report["backend"] = "local"
            elif defect == "no fleet job":
                del report["environment"]["remote"]
            elif defect == "reported hash":
                last["deck_sha256"] = "0" * 64
            elif defect == "included netlist":
                netlist.write_bytes(expected_netlist.replace(b"units=470\n", b"units=47\n"))
            else:
                deck.write_bytes(rendered.replace(b"\n", b"\r\n"))
                if defect == "stale render":
                    last["deck_sha256"] = hashlib.sha256(deck.read_bytes()).hexdigest()
            report_path.write_text(json.dumps(report))
            message = {"backend": "expected a batch fleet report",
                       "no fleet job": "passed without an unambiguous fleet job ID"}
            with self.subTest(defect=defect), self.assertRaisesRegex(SystemExit, message.get(defect, uid)):
                bench.collect(self.runs)
            self.assertEqual(list(self.output.parent.iterdir()), [])
            deck.write_bytes(rendered)
            netlist.write_bytes(expected_netlist)

    def test_both_streams_must_come_from_the_selected_unit(self):
        run = self.runs[-1]
        report_path = run / "report.json"
        original = report_path.read_text()
        for stream in ("stdout", "stderr"):
            report = json.loads(original)
            first, sibling, *_ = report["units"]
            path = run / first[stream]
            first[stream] = sibling[stream]
            report_path.write_text(json.dumps(report))
            with self.subTest(stream=stream), self.assertRaisesRegex(SystemExit, f"expected {stream}"):
                bench.collect(self.runs)
            report_path.write_text(original)
            backup = path.rename(path.with_suffix(".saved"))
            path.symlink_to(run / sibling[stream])
            with self.subTest(symlink=stream), self.assertRaisesRegex(SystemExit, f"expected {stream}"):
                bench.collect(self.runs)
            backup.replace(path)
        self.assertEqual(list(self.output.parent.iterdir()), [])

    def test_cached_rows_require_the_original_report_even_in_a_mixed_retry(self):
        run = self.runs[-1]
        report_path = run / "report.json"
        original = report_path.read_text()
        report = json.loads(original)
        cached, fresh, other_fresh, *others = report["units"]
        report["units"] = [fresh, other_fresh, *others]
        report_path.write_text(json.dumps(report))

        retry = run.with_name("retry")
        for unit in (cached, fresh, other_fresh):
            shutil.copytree(run / unit["id"], retry / unit["id"])
        (retry / cached["stderr"]).write_text("cached local probe\n")
        (retry / fresh["stderr"]).write_text("fresh fleet retry\n")
        cached = {**cached, "resumed": True}
        retry_report = {"mode": "decks", "backend": "batch", "units": [cached],
                        "environment": {"engine_version": 47,
                                        "resume": {"resumed_units": 1, "resumed_ids": [cached["id"]]}}}
        retry_path = retry / "report.json"
        retry_path.write_text(json.dumps(retry_report))
        with self.assertRaisesRegex(SystemExit, "1 units did not pass"):
            bench.collect([*self.runs, retry])

        retry_report["units"].extend([{**unit, "resumed": False} for unit in (fresh, other_fresh)])
        retry_report["environment"]["remote"] = {"shards": [
            {"job_id": "job-retry-other", "unit_ids": [other_fresh["id"]]},
            {"job_id": "job-retry", "unit_ids": [fresh["id"]]},
        ]}
        retry_path.write_text(json.dumps(retry_report))
        with self.assertRaisesRegex(SystemExit, "1 units did not pass"):
            bench.collect([*self.runs, retry])
        self.assertEqual(list(self.output.parent.iterdir()), [])

        report_path.write_text(original)
        document = bench.collect([*self.runs, retry])
        self.assertEqual(document["runs"][-1],
                         {"job_ids": ["job-retry-other", "job-retry"], "passed": 2, "units": 3,
                          "unit_jobs": {fresh["id"]: "job-retry", other_fresh["id"]: "job-retry-other"}})
        assert_record_replays(self, document, self.logs)
        self.assertEqual(document["environment"]["fleet"]["job_ids"],
                         ["job-committed", "job-cut", "job-retry-other", "job-retry"])
        rows = {r["id"]: r for r in document["records"]}
        for unit, run_index, job in ((cached, 2, "job-cut"), (fresh, 3, "job-retry"),
                                     (other_fresh, 3, "job-retry-other")):
            stored = rows[unit["id"]]
            self.assertEqual((stored["fleet_run"], stored["fleet_job_id"]), (run_index, job))
        cached_log = gzip.decompress((self.logs / rows[cached["id"]]["log_file"]).read_bytes())
        self.assertEqual(cached_log, (run / cached["stdout"]).read_bytes())
        fresh_log = gzip.decompress((self.logs / rows[fresh["id"]]["log_file"]).read_bytes())
        self.assertTrue(fresh_log.endswith(b"fresh fleet retry\n"))

        rows[fresh["id"]]["fleet_job_id"] = "job-retry-other"
        with self.assertRaisesRegex(AssertionError, fresh["id"]):
            assert_record_replays(self, document, self.logs)

    def test_split_report_needs_one_job_for_each_fresh_passing_unit(self):
        run = self.runs[0]
        report_path = run / "report.json"
        report = json.loads(report_path.read_text())
        first, *others = [unit["id"] for unit in report["units"]]
        for count in (0, 2):
            report["environment"]["remote"] = {"shards": [
                {"job_id": "job-others", "unit_ids": others},
                *[{"job_id": f"job-{i}", "unit_ids": [first]} for i in range(count)],
            ]}
            report_path.write_text(json.dumps(report))
            with self.subTest(matches=count), self.assertRaisesRegex(SystemExit, f"{first} passed without"):
                bench.collect(self.runs)
            self.assertEqual(list(self.output.parent.iterdir()), [])

    def test_replay_rejects_an_altered_recorded_deck_digest(self):
        bench.collect(self.runs)
        document = json.loads(self.output.read_text())
        assert_record_replays(self, document, self.logs)
        document["records"][0]["deck_sha256"] = "0" * 64
        self.output.write_text(json.dumps(document))
        with self.assertRaisesRegex(AssertionError, "recorded deck hash differs"):
            assert_record_replays(self, json.loads(self.output.read_text()), self.logs)

    def test_incomplete_retry_preserves_evidence_and_complete_rerun_supersedes_it(self):
        first = bench.collect(self.runs)
        self.assertEqual(first["environment"]["fleet"]["job_ids"], ["job-committed", "job-cut"])
        self.assertEqual([run["job_ids"] for run in first["runs"]], [["job-committed"], ["job-cut"]])
        self.assertEqual(len(first["records"]), 20)
        manifest = self.output.read_bytes()
        archives = {p: p.read_bytes() for p in self.logs.iterdir()}
        run = self.runs[0]
        report_path = run / "report.json"
        original = report_path.read_bytes()
        report = json.loads(original)
        unit = report["units"][0]
        (run / unit["stderr"]).write_text("fresh retry\n")
        report["units"] = [unit]
        report_path.write_text(json.dumps(report))
        with self.assertRaisesRegex(SystemExit, "19 units did not pass"):
            bench.collect(run)
        self.assertEqual(self.output.read_bytes(), manifest)
        self.assertEqual({p: p.read_bytes() for p in self.logs.iterdir()}, archives)
        self.assertFalse(bench.record_path(2).exists())

        report_path.write_bytes(original)
        second = bench.collect(self.runs)
        self.assertEqual(second["supersedes"]["record"], self.output.name)
        self.assertIn("records", second["supersedes"]["reason"])
        self.assertEqual(json.loads(bench.record_path(2).read_text()), second)
        self.assertEqual(self.output.read_bytes(), manifest)
        self.assertTrue(all(path.read_bytes() == data for path, data in archives.items()))
        self.assertEqual(len(list(self.logs.iterdir())), 21)
        for document in (first, second):
            for row in document["records"]:
                raw = gzip.decompress((self.logs / row["log_file"]).read_bytes())
                self.assertEqual(hashlib.sha256(raw).hexdigest(), row["log_sha256"])
        self.runs[0] = self.runs[0].rename(run.with_name("relocated-report"))
        self.assertEqual(bench.collect(self.runs), second)
        self.assertFalse(bench.record_path(3).exists())

    def test_recollection_checks_the_contents_of_a_shared_archive(self):
        document = bench.collect(self.runs)
        archive = self.logs / document["records"][-1]["log_file"]
        archive.write_bytes(gzip.compress(b"wrong log"))
        with self.assertRaisesRegex(ValueError, "archived log hash mismatch"):
            bench.collect(self.runs)
        self.assertFalse(bench.record_path(2).exists())

    def test_a_legacy_manifest_and_its_unversioned_log_are_preserved(self):
        self.logs.mkdir(parents=True)
        uid = bench.unit_id("cut", "nominal", "short")
        log = self.logs / f"{uid}.log.gz"
        old = b"previous fleet stdout"
        log.write_bytes(gzip.compress(old))
        manifest = json.dumps({"schema_version": 1, "records": [
            {"id": uid, "log_sha256": hashlib.sha256(old).hexdigest()}]})
        self.output.write_text(manifest)
        new = bench.collect(self.runs)
        self.assertEqual(new["supersedes"]["record"], self.output.name)
        self.assertEqual(json.loads(bench.record_path(2).read_text()), new)
        self.assertEqual(self.output.read_text(), manifest)
        self.assertEqual(gzip.decompress(log.read_bytes()), old)


class Record(unittest.TestCase):
    """Replay the first archive and require job attribution for any superseding record."""

    def test_the_record_replays_from_its_logs_and_names_the_circuits_it_ran(self):
        self.assertTrue(RECORD.is_file(), "missing committed entry-hold manifest")
        self.assertTrue(LOGS.is_dir(), "missing committed entry-hold logs")
        original = json.loads(RECORD.read_text())
        self.assertEqual(original["schema_version"], 2)
        assert_archive_replays(self, original, LOGS)
        with self.assertRaisesRegex(AssertionError, "qualification requires per-unit fleet provenance"):
            assert_record_replays(self, original, LOGS)
        revision = 1
        while bench.record_path(revision + 1).exists():
            revision += 1
        if revision > 1:
            document = json.loads(bench.record_path(revision).read_text())
            assert_record_replays(self, document, LOGS)


if __name__ == "__main__":
    unittest.main()
