"""The EN-low start-up bench keeps compare.py's decks, limits and windows and adds only the option's timeline (#152)."""

import gzip
import hashlib
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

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

RECORD = ACTIVE / "records" / "entry-hold.json"
LOGS = ACTIVE / "records" / "entry-hold-logs"
PROVENANCE = {"deck_sha256", "log_sha256", "fleet_engine_version"}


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
                        ours_save = next(l for l in without.splitlines() if l.startswith("save "))
                        base_save = next(l for l in base.splitlines() if l.startswith("save "))
                        added = ours_save[len("save "):ours_save.index(base_save[len("save "):])]
                        self.assertEqual(without.replace(ours_save, base_save, 1), base)
                        nodes = {node for _, node in bench.EXCURSION_NETS} | {bench.EN_D}
                        self.assertEqual(sorted(added.split()), sorted(f"v({n})" for n in nodes))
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

    def test_the_option_s_decks_include_the_option_not_the_committed_file(self):
        for unit in bench.units("cut"):
            self.assertEqual(unit["inputs"], ["decks/charge_pump.spice"])
        with __import__("tempfile").TemporaryDirectory() as folder:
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


class Record(unittest.TestCase):
    """The committed record, once a fleet run has been collected: it replays from its logs and names what it ran.

    Until then the record and its logs are both absent; CI refuses a skipped test, so this asserts that
    state instead of skipping.
    """

    def test_the_record_replays_from_its_logs_and_names_the_circuits_it_ran(self):
        if not RECORD.exists():
            self.assertFalse(LOGS.exists(), "entry-hold logs without a record")
            return
        document = json.loads(RECORD.read_text())
        self.assertEqual(document["circuits"], {
            name: {"netlist_sha256": hashlib.sha256(netlist().encode()).hexdigest()} for name, netlist in bench.CIRCUITS.items()})
        self.assertEqual(document["inputs"]["committed_file_sha256"],
                         hashlib.sha256(compare.DESIGN_NETLIST.read_bytes()).hexdigest())
        self.assertEqual(document["inputs"]["compare_sha256"], hashlib.sha256(Path(compare.__file__).read_bytes()).hexdigest())
        self.assertEqual(document["inputs"]["option_sha256"], hashlib.sha256(Path(option.__file__).read_bytes()).hexdigest())
        self.assertEqual([r["id"] for r in document["records"]],
                         [u["id"] for name in bench.CIRCUITS for u in bench.units(name)])
        decks = {u["id"]: u["text"] for name in bench.CIRCUITS for u in bench.units(name)}
        for stored in document["records"]:
            with self.subTest(unit=stored["id"]), gzip.open(LOGS / f"{stored['id']}.log.gz", "rb") as log:
                raw = log.read()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), stored["log_sha256"])
            fresh = bench.row(stored["id"], raw.decode())
            self.assertEqual({**fresh, **{k: stored[k] for k in PROVENANCE}}, stored)
            self.assertEqual(fresh["deck_sha256"], hashlib.sha256(decks[stored["id"]].encode()).hexdigest())
        self.assertEqual(document["summary"], bench.summarize(document["records"]))


if __name__ == "__main__":
    unittest.main()
