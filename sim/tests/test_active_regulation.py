"""Validate circuit-bound regulator, shunt-port and native capacitor-coupon records."""

from functools import partial
import gzip
import hashlib
import io
import json
from itertools import product
from pathlib import Path
import runpy
import sys
import tempfile
from unittest.mock import patch
import unittest

HERE = Path(__file__).resolve().parents[1] / "active-regulation"
sys.path.insert(0, str(HERE.parent))
from harness import terminal_stress  # noqa: E402

TOOLS_NGSPICE = "/tools/ngspice"
BANNER_46 = "** ngspice-46 : Circuit level simulation program\n"


def record(name):
    return json.loads((HERE / "records" / (name + ".json")).read_text())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def echo_spice(deck, folder, ngspice, omit=()):
    """Print each measurement a deck's control block requests, as ngspice does."""
    output = []
    for words in (line.split() for line in deck.split("\n.control\n")[1].splitlines()):
        if not words:
            continue
        if words[0] == "tran":
            end_time = float(words[2].rstrip("u")) * 1e-6
        elif words[0] == "meas" and words[2] not in omit:
            output.append(f"{words[2]:<20} =  1.0e+00")
        elif words[0] == "print":
            value = f"{end_time:.10e}" if words[1] == "end_time" else "1.0e+00"
            output.append(f"{words[1]} = {value}")
    return "\n".join(output)


def replay_spice(decks, output):
    """Stand in for run_spice with a saved ngspice log, recording each deck it is handed."""
    def run(deck, folder, ngspice):
        decks.append(deck)
        return output
    return run


LATER = "reverse-pnp/"
PROVENANCE = {"deck_sha256", "log_sha256", "fleet_engine_version"}


def batch():
    with patch.object(sys, "path", [str(HERE), *sys.path]):
        return runpy.run_path(str(HERE / "batch.py"))


def unit_id(suite, position):
    """The deck-list unit id of a suite's ``position``-th record."""
    return next(u["id"] for u in batch()["plan"]() if u["suite"] == suite and u["position"] == position)


def later_log(suite, position):
    path = HERE / "records" / LATER / "logs" / f"{unit_id(suite, position)}.log.gz"
    with gzip.open(path, "rt") as log:
        return log.read()


def echo_pairs(pairs, forward, reverse):
    """The pair extrema of one run: every pair at ``forward``, the reverse PNP pairs at ``reverse``."""
    result = {}
    for i, (a, b) in enumerate(pairs.pairs):
        value = reverse[b] if a == "0" and b in reverse else forward
        result[f"pair{i}_min"], result[f"pair{i}_max"] = -value, value
    return result


class ActiveRegulation(unittest.TestCase):
    def test_grouped_stress_scores_the_reverse_emitter_base_junction(self):
        producer = runpy.run_path(str(HERE / "screen.py"))
        pairs = producer["TerminalPairs"].of(
            producer["REGULATORS"].read_text(), producer["integrated"](), reverse_pnp=True
        )
        self.assertEqual(len(pairs.pairs), 111)
        self.assertEqual(pairs.pairs[:3], (("0", "xref.big"), ("0", "xref.small"), ("0", "xref.vf")))
        self.assertEqual(pairs.nodes, producer["TerminalPairs"].of(
            producer["REGULATORS"].read_text(), producer["integrated"](), reverse_pnp=False
        ).nodes)
        over = {"end_time": 24e-6, **echo_pairs(pairs, 0.7, {"xref.big": 3.7, "xref.small": 1.2})}
        stress = producer["grouped_stress"](pairs, over)
        self.assertEqual(list(over), ["end_time"])
        self.assertEqual(stress["max_pnp_be_v"][0], 3.7)
        self.assertEqual(stress["max_pnp_eb_v"][0], 0.7)
        self.assertEqual(stress["exceedances"], [{
            "instance": stress["max_pnp_be_v"][1], "model": "pnp_05p00x05p00",
            "metric": "eb_reverse", "value_v": 3.7, "bound_v": 3.63,
        }])
        under = producer["grouped_stress"](pairs, {"end_time": 24e-6, **echo_pairs(pairs, 0.7, {})})
        self.assertEqual(under["max_pnp_be_v"][0], 0.7)
        self.assertEqual(under["exceedances"], [])
        for key in ("mos_v", "max_mim_v"):
            self.assertEqual(under[key], stress[key])

    def test_transient_records_failed_clock_periods_as_unset(self):
        producer = runpy.run_path(str(HERE / "screen.py"))
        transient = producer["transient"]
        point = producer["Point"]("typical", "typical", "typical", "typical", 25, 3.3)
        periods = ("twenty_clk", "twenty_clkb")
        expected_keys = list(record(LATER + "smoke")["records"][0]["measurements"])
        with patch.dict(
            transient.__globals__, {"run_spice": partial(echo_spice, omit=periods)}
        ):
            row = transient(point, Path("/pdk"), "/ngspice")
        self.assertEqual(row["point"], point.key())
        self.assertEqual(list(row["measurements"]), expected_keys)
        self.assertEqual(row["measurements"]["end_time"], 24e-6)
        self.assertEqual(row["measurements"]["before_out_min"], 1.0)
        self.assertEqual([row["measurements"][k] for k in periods], [None, None])
        self.assertEqual(row["exceedances"], [])
        with patch.dict(transient.__globals__, {"run_spice": echo_spice}):
            row = transient(point, Path("/pdk"), "/ngspice")
        self.assertEqual(list(row["measurements"]), expected_keys)
        self.assertEqual([row["measurements"][k] for k in periods], [1.0, 1.0])
        with patch.dict(transient.__globals__, {"run_spice": lambda *args: ""}):
            with self.assertRaises(ValueError) as failure:
                transient(point, Path("/pdk"), "/ngspice")
        self.assertIn(f"Incomplete {point.key()} transient", str(failure.exception))

    def test_transient_deck_saves_and_prints_every_terminal_pair(self):
        producer = runpy.run_path(str(HERE / "screen.py"))
        pairs = producer["TerminalPairs"].of(
            producer["REGULATORS"].read_text(), producer["integrated"](), reverse_pnp=True
        )

        decks = []

        def capture(deck, folder, ngspice):
            decks.append(deck)
            return ""

        point = producer["Point"]("typical", "typical", "typical", "typical", 25, 3.3)
        with patch.dict(producer["transient"].__globals__, {"run_spice": capture}):
            with self.assertRaises(ValueError):
                producer["transient"](point, Path("/pdk"), "/ngspice")
        lines = decks[0].split("\n.control\n")[1].splitlines()
        saved = {token[2:-1] for token in lines[1].split()[1:] if token.startswith("v(")}
        self.assertEqual(saved, set(pairs.nodes) | {"clk", "out", "vr", "ref", "vin"})
        self.assertEqual(lines[-3 - len(pairs.lines):-3], pairs.lines)
        self.assertEqual(lines[-3:], ["quit", ".endc", ".end"])
        with patch.dict(producer["transient"].__globals__, {"run_spice": echo_spice}):
            row = producer["transient"](point, Path("/pdk"), "/ngspice")
        committed = record(LATER + "smoke")["records"][0]
        self.assertEqual(list(row["measurements"]), list(committed["measurements"]))
        self.assertEqual(set(row), set(committed) - PROVENANCE)

    def test_shunt_port_probes_parse_through_the_shared_reader(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            bench = runpy.run_path(str(HERE / "impedance.py"))
        point = bench["screen"].Point(
            "typical", "typical", "typical", "typical", 25, 3.3
        )
        with patch.object(bench["screen"], "run_spice", echo_spice):
            result = bench["measure"](point, Path("/pdk"), "/ngspice")
        self.assertEqual(set(result["bias"]), {"5", "15", "30"})
        self.assertEqual(result["bias"]["15"]["vout_v"], 1.0)
        self.assertEqual(
            list(result["step"]["with_reservoir"]),
            list(record("impedance")["records"][0]["step"]["with_reservoir"]),
        )
        self.assertEqual(result["step"]["with_reservoir"]["end_time"], 1e-6)

    def test_host_pulse_record_matches_signed_measurements(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            bench = runpy.run_path(str(HERE / "host_pulses.py"))
        data = record(LATER + "host-pulses")
        self.assertEqual(data["model_sha256"], bench["MODEL_SHA"])
        self.assertEqual(data["core_sha256"], digest(bench["ORIGINAL"]))
        self.assertEqual(data["regulator_sha256"], digest(bench["REGULATORS"]))
        self.assertEqual(data["pulse_us"], [duration for _, duration in bench["PULSES"]])
        self.assertEqual(data["load_ma"], 10)
        self.assertEqual(data["edge_ns"], 1)
        self.assertEqual(data["step_ns"], 0.2)
        self.assertEqual(
            [row["point"] for row in data["records"]],
            [point.key() for point in bench["POINTS"]],
        )
        for position, row in enumerate(data["records"]):
            with self.subTest(point=row["point"]):
                output = later_log("host-pulses", position)
                saved = row["measurements"]
                required = {
                    "end_time", "before_first_pulse_v",
                    "last_idle_pin_w", "last_idle_shunt_w",
                }
                for duration in data["pulse_us"]:
                    prefix = f"pulse{duration}_"
                    fields = ("vmin", "vmax", "pin_w", "pout_w", "release_v")
                    required.update(prefix + field for field in fields)
                    self.assertGreater(saved[prefix + "pin_w"], 0)
                    self.assertAlmostEqual(
                        saved[prefix + "efficiency_pct"],
                        100 * saved[prefix + "pout_w"] / saved[prefix + "pin_w"],
                    )
                self.assertEqual(
                    bench["read_measurements"](output, required),
                    {key: saved[key] for key in required},
                )
                self.assertEqual(saved["end_time"], 119e-6)

    def test_host_pulse_decks_and_rows_carry_the_terminal_screen(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            bench = runpy.run_path(str(HERE / "host_pulses.py"))
        data = record(LATER + "host-pulses")
        pairs = bench["TerminalPairs"].of(
            bench["REGULATORS"].read_text(), bench["integrated"](), reverse_pnp=True
        )
        self.assertEqual(len(pairs.pairs), 111)
        screen = {model: list(group)
                  for model, group in record(LATER + "smoke")["records"][0]["mos_v"].items()}
        for position, (point, row) in enumerate(zip(bench["POINTS"], data["records"], strict=True)):
            with self.subTest(point=row["point"]):
                output = later_log("host-pulses", position)
                decks = []
                with patch.dict(
                    bench["measure"].__globals__,
                    {"run_spice": replay_spice(decks, output)},
                ):
                    measured = bench["measure"](point, Path("/pdk"), "/ngspice", None)
                self.assertEqual(json.loads(json.dumps(measured, allow_nan=False)),
                                 {k: v for k, v in row.items() if k not in PROVENANCE})
                circuit, control = decks[0].split("\n.control\n")
                self.assertEqual(bench["TerminalPairs"].of(circuit, reverse_pnp=True), pairs)
                lines = control.splitlines()
                saved = {token[2:-1] for token in lines[1].split()[1:] if token.startswith("v(")}
                self.assertEqual(saved, set(pairs.nodes) | {"out", "vin"})
                self.assertEqual(lines[2], "tran 0.2n 119u 0 0.2n")
                self.assertEqual(lines[-5 - len(pairs.lines):-5], pairs.lines)
                self.assertEqual(lines[-5:], ["let end_time = vecmax(time)", "print end_time", "quit", ".endc", ".end"])
                self.assertEqual(set(row), {"point", "measurements", "mos_v", "max_mim_v", "max_pnp_eb_v",
                                            "max_pnp_be_v", "exceedances"} | PROVENANCE)
                self.assertNotIn("pair0_min", row["measurements"])
                self.assertEqual(
                    {model: list(group) for model, group in row["mos_v"].items()}, screen
                )

    def test_complement_covers_every_named_mos_mim_temperature_and_rail(self):
        screen = runpy.run_path(str(HERE / "screen.py"))
        baseline, added = record(LATER + "pvt"), record(LATER + "mim-cross")
        for key in ("ngspice", "model_sha256", "core_sha256", "regulator_sha256", "order"):
            self.assertEqual(baseline[key], added[key])
        seen = set()
        for report, subset in ((baseline, False), (added, True)):
            expected_points = list(screen["points"](missing_mims=subset))
            self.assertEqual(
                [row["point"] for row in report["records"]],
                [p.key() for p in expected_points],
            )
            for p, row in zip(expected_points, report["records"]):
                point = (p.mos, p.mim, p.temp, p.vin)
                self.assertNotIn(point, seen)
                seen.add(point)
                self.assertEqual(row["measurements"]["end_time"], 24e-6)
                self.assertEqual(row["step_ns"], 0.2)
                self.assertFalse(row["supply_ramp"])
        self.assertEqual(seen, set(product(
            screen["MOS"], screen["MIM"], screen["TEMPS"], screen["VINS"],
        )))

    def test_integrated_circuit_uses_local_feedback(self):
        producer = runpy.run_path(str(HERE / "screen.py"))
        netlist = producer["integrated"]()
        self.assertNotIn("bshunt out", netlist)
        self.assertNotIn("vdriver vr 0", netlist)
        self.assertIn("xref vin ref bandgap", netlist)
        self.assertIn("xdrv vin ref drv regdriver", netlist)
        mos, caps, bipolars = terminal_stress.inventory(
            producer["REGULATORS"].read_text(), netlist
        )
        self.assertEqual(len(bipolars), 10)
        self.assertIn("xsh.xclamp.xt", mos)
        self.assertIn("xdrv.xpass.xt", mos)
        self.assertIn("xco", caps)
        measurements = record(LATER + "smoke")
        self.assertEqual(measurements["core_sha256"], digest(producer["ORIGINAL"]))
        self.assertEqual(
            measurements["regulator_sha256"], digest(producer["REGULATORS"])
        )
        self.assertEqual(measurements["model_sha256"], producer["MODEL_SHA"])
        (row,) = measurements["records"]
        for group in row["mos_v"].values():
            self.assertEqual(
                set(group),
                {"gs", "gd", "gb", "ds", "db", "sb", "db_forward", "sb_forward"},
            )
            self.assertTrue(all(instance in mos for _, instance in group.values()))
        self.assertEqual(row["measurements"]["end_time"], 24e-6)

    def test_transient_records_match_circuit_and_cover_points(self):
        producer = runpy.run_path(str(HERE / "screen.py"))
        pinned = {
            "controls": (
                ("point", "step_ns", "supply_ramp"),
                {
                    ("ff/ff/ff/ff/-40C/3.63V", 0.1, False),
                    ("ss/ff/ss/ss/125C/2.97V", 0.1, False),
                    ("typical/typical/typical/typical/25C/3.3V", 0.1, True),
                    ("ss/ff/ff/ff/125C/2.97V", 0.2, False),
                    ("ff/ss/ss/ss/-40C/3.63V", 0.2, False),
                },
            ),
            "isolation": (
                ("point", "variant"),
                {
                    ("ff/ff/ff/ff/-40C/3.63V", "open_shunt"),
                    ("ss/ss/ss/ss/125C/2.97V", "prescribed_driver"),
                    ("ff/ff/ff/ff/-40C/3.63V", "one_ns_load"),
                    ("ss/ss/ss/ss/125C/2.97V", "one_ns_load"),
                },
            ),
        }
        for suite in ("pvt", "controls", "isolation"):
            with self.subTest(suite=suite):
                data = record(LATER + suite)
                self.assertEqual(data["core_sha256"], digest(producer["ORIGINAL"]))
                self.assertEqual(
                    data["regulator_sha256"], digest(producer["REGULATORS"])
                )
                self.assertEqual(data["model_sha256"], producer["MODEL_SHA"])
                for row in data["records"]:
                    with self.subTest(suite=suite, point=row["point"]):
                        self.assertEqual(row["measurements"]["end_time"], 24e-6)
                if suite == "pvt":
                    self.assertEqual(
                        [row["point"] for row in data["records"]],
                        [point.key() for point in producer["points"]()],
                    )
                else:
                    fields, expected = pinned[suite]
                    self.assertEqual(len(data["records"]), len(expected))
                    self.assertEqual(
                        {
                            tuple(row[field] for field in fields)
                            for row in data["records"]
                        },
                        expected,
                    )

    def test_superseding_records_reproduce_the_committed_screens_and_add_the_reverse_polarity(self):
        added = [["0", "xref.big"], ["0", "xref.small"], ["0", "xref.vf"]]
        fresh = {"ngspice", "supersedes", "supersedes_because", "screen", "agreement", "environment"}
        module = batch()
        for suite in ("pvt", "mim-cross", "controls", "isolation", "smoke", "host-pulses"):
            with self.subTest(suite=suite):
                committed, later = record(suite), record(LATER + suite)
                self.assertEqual(later["supersedes"], f"records/{suite}.json")
                self.assertIn("reverse", later["supersedes_because"])
                self.assertEqual({k: v for k, v in later.items() if k not in fresh | {"records", "ngspice"}},
                                 {k: v for k, v in committed.items() if k not in ("records", "ngspice")})
                self.assertEqual(later["screen"], {
                    "reverse_pnp": True, "pairs": 111, "committed_pairs": 108,
                    "added_pairs": added, "pnp_reverse_bound_v": 3.63,
                })
                self.assertEqual(later["environment"]["engine"], f"ngspice-{later['ngspice']}")
                self.assertNotEqual(later["ngspice"], committed["ngspice"])
                self.assertEqual(len(later["environment"]["fleet"]["job_ids"]), 39)
                self.assertEqual([r["point"] for r in later["records"]],
                                 [r["point"] for r in committed["records"]])
                for old, new in zip(committed["records"], later["records"]):
                    self.assertEqual(set(new) - set(old), {"max_pnp_be_v", "exceedances"} | PROVENANCE)
                    self.assertEqual({f: list(g) for f, g in new["mos_v"].items()},
                                     {f: list(g) for f, g in old["mos_v"].items()})
                    self.assertEqual(new["fleet_engine_version"], later["ngspice"])
                    self.assertEqual(bool(new["exceedances"]), new["max_pnp_be_v"][0] > 3.63)
                agreement = later["agreement"]
                self.assertEqual(agreement, module["agreement"](suite, later["records"]))
                self.assertEqual(agreement["committed_ngspice"], 46)
                self.assertLessEqual(agreement["max_delta"]["terminal_extrema"], 0.01)
                self.assertLessEqual(agreement["max_delta"]["scalars"], 0.002)

    def test_committed_records_and_logs_still_stand_as_the_forward_only_screen(self):
        for suite in ("pvt", "mim-cross", "controls", "isolation", "smoke", "host-pulses", "cold-start"):
            with self.subTest(suite=suite):
                committed = record(suite)
                self.assertEqual(committed["ngspice"], 46)
                self.assertNotIn("supersedes", committed)
                self.assertTrue(all("max_pnp_be_v" not in row for row in committed["records"]))
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            bench = runpy.run_path(str(HERE / "host_pulses.py"))
        for row in record("host-pulses")["records"]:
            with self.subTest(committed_log=row["point"]):
                name = row["point"].replace("/", "_") + ".log.gz"
                with gzip.open(HERE / "records/host-pulses" / name, "rt") as log:
                    output = log.read()
                saved = row["measurements"]
                required = {"end_time"} | {k for k in saved if not k.endswith("efficiency_pct")}
                self.assertEqual(bench["read_measurements"](output, required),
                                 {key: saved[key] for key in required})
                pair_keys = {f"pair{i}_{op}" for i in range(108) for op in ("min", "max")}
                self.assertEqual(set(bench["read_measurements"](output, pair_keys)), pair_keys)

    def test_deck_list_plan_renders_every_suite_once_with_fleet_resolved_models(self):
        module = batch()
        units = module["plan"]()
        ids = [u["id"] for u in units]
        self.assertEqual(len(units), 154)
        self.assertEqual(len(set(ids)), 154)
        self.assertTrue(all("/" not in i and ".." not in i for i in ids))
        counts = {suite: sum(u["suite"] == suite for u in units) for suite in module["SUITES"]}
        self.assertEqual(counts, {"pvt": 65, "mim-cross": 70, "controls": 5, "isolation": 4, "smoke": 1,
                                  "host-pulses": 3, "cold-start": 6})
        self.assertEqual([u["position"] for u in units if u["suite"] == "cold-start"], list(range(6)))
        self.assertEqual([u["suite"] for u in units if u["outputs"]], ["cold-start"] * 6)
        self.assertEqual({tuple(u["outputs"]) for u in units if u["suite"] == "cold-start"}, {("trace.txt",)})
        self.assertEqual({u["timeout_s"] for u in units},
                         {module["UNIT_TIMEOUT_S"], module["LONG_TIMEOUT_S"]})
        self.assertEqual({u["suite"] for u in units if u["timeout_s"] == module["LONG_TIMEOUT_S"]},
                         {"host-pulses"})
        with tempfile.TemporaryDirectory() as temp:
            request = module["render"](temp)
            decks = Path(temp) / "decks"
            self.assertEqual([d["id"] for d in request["decks"]], ids)
            pairs_of = module["TerminalPairs"].of
            reverse = [("0", "xref.big"), ("0", "xref.small"), ("0", "xref.vf")]
            for entry, u in zip(request["decks"], units):
                text = (decks / f"{u['id']}.cir").read_text()
                self.assertEqual(text, u["text"])
                self.assertIn('.include "$PDK_ROOT/gf180mcuD/libs.tech/ngspice/design.ngspice"', text)
                self.assertNotIn(str(Path.home()), text)
                circuit, control = text.split("\n.control\n")
                forward, both = pairs_of(circuit, reverse_pnp=False), pairs_of(circuit, reverse_pnp=True)
                self.assertEqual(both.pairs, (*reverse, *forward.pairs), u["id"])
                self.assertEqual([line for line in control.splitlines() if line.startswith("print pair")],
                                 [f"print pair{i}_{op}" for i in range(len(both.pairs))
                                  for op in ("min", "max")])
                self.assertEqual(entry["outputs"], u["outputs"])
                self.assertEqual(entry["timeout_s"], u["timeout_s"])
            self.assertEqual((request["backend"], request["engine"], request["models"]),
                             ("batch", "ngspice", {"pdk": "gf180mcuD"}))
            self.assertEqual(request["batch"]["capacity_wait_s"], 600)
            self.assertGreater(request["batch"]["job_timeout_s"], module["LONG_TIMEOUT_S"])

    def test_committed_later_logs_replay_every_superseding_record(self):
        module = batch()
        planned = [u for u in module["plan"]() if u["suite"] != "cold-start"]
        self.assertEqual(len(planned), 148)
        for u in planned:
            row = record(LATER + u["suite"])["records"][u["position"]]
            with gzip.open(HERE / "records" / LATER / "logs" / f"{u['id']}.log.gz", "rb") as log:
                raw = log.read()
            with self.subTest(unit=u["id"]):
                self.assertEqual(hashlib.sha256(raw).hexdigest(), row["log_sha256"])
                self.assertEqual(hashlib.sha256(u["text"].encode()).hexdigest(), row["deck_sha256"])
                self.assertEqual(json.loads(json.dumps(u["parse"](None, raw.decode()), allow_nan=False)),
                                 {k: v for k, v in row.items() if k not in PROVENANCE})

    def test_port_probes_distinguish_fast_step_from_settled_gain(self):
        evidence = record("impedance")
        self.assertEqual(
            evidence["regulator_sha256"], digest(HERE / "regulators.spice")
        )
        self.assertEqual(len({r["point"] for r in evidence["records"]}), 11)
        for row in evidence["records"]:
            self.assertEqual(set(row["bias"]), {"5", "15", "30"})
            for bias in row["bias"].values():
                self.assertEqual(
                    {int(k) for k in bias["ac_ohm"]}, set(evidence["frequencies_hz"])
                )
            bare, bypassed = (row["step"][k] for k in ("bare_shunt", "with_reservoir"))
            self.assertGreater(
                bare["positive_step_peak_ohm"], bypassed["positive_step_peak_ohm"]
            )
            self.assertGreater(bypassed["positive_step_peak_ohm"], 4)
            self.assertLess(bare["dc_step_ohm"], 4)

    def test_native_coverage_and_coupon_identity(self):
        reports = record("coupon-drc")
        data = digest(HERE / "records/capacitors.gds")
        for group, count in (("mim_b", 12), ("all", 768)):
            r = reports[group]
            self.assertEqual(r["provenance"]["input"]["content_hash"], "sha256:" + data)
            self.assertEqual(r["checked_categories"], count)
            self.assertTrue(r["coverage_assertion_satisfied"])
            self.assertEqual(r["provenance"]["deck"]["options"]["variant"], "D")
        self.assertEqual(reports["mim_b"]["violation_count"], 0)
        self.assertEqual(
            reports["all"]["rule_counts"],
            dict.fromkeys(("DCF.1b", "M1.4", "M2.4", "M3.4", "PL.8"), 1),
        )

    def test_runners_reject_bad_arguments_before_looking_up_the_pdk(self):
        pdk = runpy.run_path(str(HERE / "screen.py"))["pdk"]
        for runner, arguments in (
            ("screen.py", ["smoke", "--jobs", "0"]),
            ("host_pulses.py", ["--jobs", "0"]),
            ("impedance.py", ["--jobs", "0"]),
        ):
            with self.subTest(runner=runner):
                with patch.object(sys, "path", [str(HERE), *sys.path]):
                    main = runpy.run_path(str(HERE / runner))["main"]
                usage = io.StringIO()
                with (
                    patch("shutil.which", return_value=TOOLS_NGSPICE),
                    patch("subprocess.check_output", return_value=BANNER_46),
                    patch.object(
                        pdk, "find_pdk", side_effect=AssertionError("PDK looked up")
                    ),
                    patch.object(sys, "argv", [runner, *arguments]),
                    patch.object(sys, "stderr", usage),
                    self.assertRaises(SystemExit),
                ):
                    main()
                self.assertIn("--jobs must be positive", usage.getvalue())
