"""Forward body-junction current and charge of the landed HV pump macro (issue #368): the decks, the record and
the screen it reproduces."""

import contextlib
import gzip
import io
import json
import math
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "sim"
HV = ROOT / "layout/hv"
CHARGE = HV / "probes/junction-charge"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(SIM))
from sim.tests.support import load  # noqa: E402
from sim.tests.test_hv_screen_corners import fleet_run, report_as  # noqa: E402

with patch.dict(sys.modules), patch.object(sys, "path", list(sys.path)):
    for stem in ("compare", "routed_corners_bench", "reference_bypass_bench", "bench", "screen_corners_bench",
                 "shunt_repair_macro_bench", "junction_charge"):
        sys.modules.pop(stem, None)
    bench = load("junction_charge", CHARGE / "bench.py", register=True)
repair, routed, compare = bench.repair, bench.routed, bench.compare

CLASSES = {"nfet_06v0_db": 88, "nfet_06v0_sb": 88, "nfet_10v0_asym_db": 8, "nfet_10v0_asym_sb": 8,
           "pfet_06v0_db": 16, "pfet_06v0_sb": 16, "pfet_10v0_asym_db": 64, "pfet_10v0_asym_sb": 64}
FORWARD_BOUND_V = 0.30
CONDUCTION = """* junction current convention: one nfet_06v0, its drain ramped to +5 V, then to -0.8 V
.include "{models}/design.ngspice"
.lib "{models}/sm141064.ngspice" typical
.temp 25
.options method=gear maxord=2
xm1 nd 0 0 0 nfet_06v0 L=0.6U W=10U AS=10.3P AD=10.3P PS=26U PD=26U NRD=0.1 NRS=0.1
vd nd 0 pwl(0 0 2n 0 3n 5 10n 5 11n 0 15n 0 16n -0.8 25n -0.8 26n 0 30n 0)
.control
set num_threads=1
save @m.xm1.m0[ibd] vd#branch
tran 0.05n 30n 0 0.05n
meas tran ramp_i MAX @m.xm1.m0[ibd] from=2n to=3n
meas tran ramp_terminal MIN vd#branch from=2n to=3n
meas tran reverse_i AVG @m.xm1.m0[ibd] from=5n to=10n
meas tran forward_i AVG @m.xm1.m0[ibd] from=18n to=25n
quit
.endc
.end
"""


def record():
    return json.loads((bench.RESULTS / "measurements.json").read_text())


def screen():
    return json.loads((bench.SCREEN / "measurements.json").read_text())["results"]


def staged(folder, document):
    """The directory `folder` carrying `document` as its staged `measurements.json`, as `collect` writes it."""
    (Path(folder) / "measurements.json").write_text(json.dumps(document, indent=2) + "\n")
    return Path(folder)


class JunctionCharge(unittest.TestCase):
    def test_each_deck_is_the_nine_corner_load_deck_with_the_junction_currents_added(self):
        """The stimulus, the transient line and the screen are the landed bench's own; the deck adds its saves, its
        measurements, and for 10 uA another load source named in the title."""
        for uid in sorted(bench.CASES):
            tag, corner = bench.case(uid)
            base = repair.deck(f"load-{corner}")
            expected = base
            if bench.LOADS[tag]:
                title, body = base.replace(repair.SIZING_SOURCE, repair.SIZING_SOURCE.replace("250u", bench.LOADS[tag])) \
                    .split("\n", 1)
                expected = f"{title} | junction charge load {bench.LOADS[tag]}A\n{body}"
            text = bench.deck(uid)
            save = next(line for line in base.split("\n") if line.startswith("save "))
            stripped = "\n".join(line for line in text.split("\n")
                                 if not line.startswith(("meas tran jc_", "let jc_")))
            stripped = stripped.replace(next(line for line in text.split("\n") if line.startswith("save ")), save)
            with self.subTest(case=uid):
                self.assertEqual(stripped, expected)
                self.assertIn("tran 0.2n 24u 0 0.2n", text)
                self.assertEqual(text.count("let end_time=vecmax(time)"), 1)

    def test_both_junctions_of_every_6v_and_10v_mosfet_are_measured_and_no_3v3_one_is(self):
        groups = bench.classes()
        self.assertEqual({name: len(members) for name, members in groups.items()}, CLASSES)
        self.assertEqual(len(bench.junctions()), 2 * sum(CLASSES.values()) // 2)
        self.assertEqual({model for _, model, _ in bench.junctions()}, set(bench.FAMILIES))
        save = next(line for line in bench.deck("i250u-nominal").split("\n") if line.startswith("save ")).split()
        for members in groups.values():
            for _, expression in members:
                self.assertEqual(save.count(expression), 1, expression)
        self.assertEqual(save[1:55], next(line for line in repair.deck("load-nominal").split("\n")
                                          if line.startswith("save ")).split()[1:])

    def test_the_record_replays(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            bench.main(["check"])
        document = record()
        self.assertIn(f"Verified {len(document['results'])} junction-charge simulations", out.getvalue())
        self.assertEqual(list(document["results"]), list(document["backends"]))
        self.assertLessEqual(set(document["results"]), bench.CASES)
        self.assertGreaterEqual(len(document["results"]), 1)
        self.assertEqual(document["loads_a"], bench.LOADS)
        self.assertEqual(document["device_and_capacitance_netlist_sha256"], repair.input_hashes()[
            "device_and_capacitance_netlist_sha256"])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(bench.check(), document)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            bench.main(["report"])
        self.assertTrue(out.getvalue().endswith("\n".join(bench.report(document)) + "\n"))

    def test_the_recorded_250ua_cases_reproduce_the_nine_corner_screen(self):
        """A deck's added saves and measurements move none of the screen's readings: measurements, counts, failures
        and worst case repeat the nine-corner record, and its forward exceedances are the screen's own."""
        for uid, row in record()["results"].items():
            with self.subTest(case=uid):
                self.assertEqual(len(row["forward"]), row["forward_exceedances"])
                self.assertTrue(all(e["value_v"] > FORWARD_BOUND_V for e in row["forward"]))
                if uid in bench.SCREENED:
                    self.assertEqual(bench.screen_of(row), bench.screen_of(screen()[bench.SCREENED[uid]]))
                    self.assertEqual(row["forward_exceedances"], screen()[bench.SCREENED[uid]]["forward_exceedances"])

    def test_each_failing_class_has_a_current_record_at_its_worst_voltage_corner(self):
        peaks = {}
        for uid, source in bench.SCREENED.items():
            with gzip.open(bench.SCREEN / f"{source}.log.gz", "rt") as log:
                failures = bench.forward_exceedances(log.read())
            for failure in failures:
                name = f"{failure['model']}_{failure['junction']}"
                if name not in peaks or failure["value_v"] > peaks[name][0]:
                    peaks[name] = (failure["value_v"], uid)
        self.assertCountEqual(peaks, bench.FAILING)
        results = record()["results"]
        for name, (voltage, uid) in peaks.items():
            with self.subTest(junction=name, voltage=voltage):
                self.assertIn(uid, results.keys())
                self.assertIn(f"jc_{name}_q10", results[uid]["junctions"])

    def test_the_enable_peak_and_most_of_its_charge_fall_in_the_first_microsecond(self):
        peaks = []
        for uid, row in record()["results"].items():
            j = row["junctions"]
            f = bench.figures(j, "all")
            peaks.append(f["peak_enable_a"] * 1e3)
            with self.subTest(case=uid):
                self.assertEqual(j["jc_all_max0"], f["peak_enable_a"])
                self.assertGreaterEqual(j["jc_all_q1"], 0.999 * f["q_enable_c"])
        for directory in (CHARGE, HV):
            readme = (directory / "README.md").read_text()
            self.assertIn(f"**{min(peaks):.1f}–{max(peaks):.1f} mA**", readme)

    def test_the_load_changes_nothing_before_the_load_edge_and_10ua_barely_after_it(self):
        """At every corner recorded at both loads the ten windows before the load edge read the same figure to
        every digit, the README's "the load does not change the start-up"; under 10 uA the loaded rate stays
        within five per cent of the zero-load rate, as the README says of each 10 uA corner. One per cent held
        for the first three corners; `low_line`, whose 250 uA rate is 2.9 times its zero-load rate, reads 4.8."""
        results = record()["results"]
        corners = sorted({uid.split("-", 1)[1] for uid in results})
        before = re.compile(r"_(max[0-9]|avg[0-9]|q(?:[1-9]|10))$")
        paired = [corner for corner in corners if f"i10u-{corner}" in results and f"i250u-{corner}" in results]
        self.assertTrue(paired)
        for corner in paired:
            light, heavy = (results[f"{tag}-{corner}"]["junctions"] for tag in ("i10u", "i250u"))
            with self.subTest(corner=corner):
                self.assertEqual({k: v for k, v in light.items() if before.search(k)},
                                 {k: v for k, v in heavy.items() if before.search(k)})
        for uid, row in results.items():
            if uid.startswith("i10u-"):
                f = bench.figures(row["junctions"], "all")
                with self.subTest(case=uid):
                    self.assertLess(abs(f["rate_hold_a"] / f["rate_idle_a"] - 1), 0.05)

    def test_every_forward_exceedance_is_on_a_measured_junction_and_the_unmeasured_are_refused(self):
        for uid, row in record()["results"].items():
            with self.subTest(case=uid):
                self.assertEqual(bench.unmonitored(row), [])
                self.assertLessEqual({e["model"] for e in row["forward"]}, set(bench.FAMILIES))
        row = next(iter(record()["results"].values()))
        measured = bench.junctions
        dropped = next(instance for instance, _, _ in measured()
                       if any(e["instance"] == instance for e in row["forward"]))
        with patch.object(bench, "junctions", lambda: [item for item in measured() if item[0] != dropped]):
            self.assertTrue(bench.unmonitored(row))

    def test_the_class_figures_follow_from_their_windows_and_each_phase_has_settled(self):
        for uid, row in record()["results"].items():
            j = row["junctions"]
            for name in (*bench.classes(), "all"):
                members = [instance.removeprefix("xdut.") for instance, _ in bench.classes()[name]] if name != "all" else []
                kind = name.rsplit("_", 1)[1] if name != "all" else None
                for k in range(len(bench.WINDOWS)):
                    self.assertLessEqual(j[f"jc_{name}_avg{k}"], j[f"jc_{name}_max{k}"] * (1 + 1e-9) + 1e-30, (uid, name))
                for k in range(1, len(bench.WINDOWS)):
                    # the running total prints to six digits: an increment it resolves agrees with the average
                    step = j[f"jc_{name}_q{k + 1}"] - j[f"jc_{name}_q{k}"]
                    average = j[f"jc_{name}_avg{k}"] * 1e-6
                    self.assertGreaterEqual(step, -j[f"jc_{name}_q{k}"] * 1e-6, (uid, name))
                    if average > j[f"jc_{name}_q{k}"] * 1e-3:
                        self.assertTrue(math.isclose(step, average, rel_tol=0.05), (uid, name, k, step, average))
                if kind:
                    # printed to ten digits, so the sums are compared to a relative 1e-4
                    # a junction's own peak is its raw current's maximum, negative when it never conducts forward
                    largest = max(max(j[f"jc_{m}_{kind}_max0"], 0.0) for m in members)
                    total = sum(max(j[f"jc_{m}_{kind}_max0"], 0.0) for m in members)
                    self.assertGreaterEqual(j[f"jc_{name}_max0"] * (1 + 1e-4) + 1e-30, largest, (uid, name))
                    self.assertLessEqual(j[f"jc_{name}_max0"] * (1 - 1e-4), total + 1e-30, (uid, name))
                    # each junction's settled average is its net conduction: the class's forward sum less its reverse leakage
                    net = sum(j[f"jc_{m}_{kind}_avg18"] for m in members)
                    self.assertGreaterEqual(net * (1 + 1e-4) + 1e-30, j[f"jc_{name}_avg18"] - j[f"jc_{name}_rmax"], (uid, name))
                    self.assertLessEqual(net * (1 - 1e-4), j[f"jc_{name}_avg18"] + 1e-30, (uid, name))
                f = bench.figures(j, name)
                self.assertTrue(all(f["settled"].values()), (uid, name))

    def test_the_session_charge_repeats_the_enable_charge_per_pulse_and_the_idle_rate_over_the_session(self):
        cells = bench.SESSION["cells"]
        for uid, row in record()["results"].items():
            f = bench.figures(row["junctions"], "all")
            once = bench.session(f, "once per session", 1e-6, 8 * 3600)
            pulse = bench.session(f, "once per pulse", 1e-6, 8 * 3600)
            with self.subTest(case=uid):
                self.assertAlmostEqual(pulse["enables_c"], cells * once["enables_c"])
                self.assertEqual(once["enables_c"], f["q_enable_c"])
                self.assertEqual(pulse["idle_c"], 0.0)
                self.assertAlmostEqual(once["idle_c"], f["rate_idle_a"] * (8 * 3600 - cells * 1e-6 - 1e-5))
                self.assertAlmostEqual(bench.session(f, "once per session", 1.0, 8 * 3600)["duty"], cells / (8 * 3600))
                short, week = bench.SESSION["duration_s"]
                for pulse_s in bench.SESSION["pulse_s"]:
                    self.assertGreater(bench.session(f, "once per session", pulse_s, week)["total_c"],
                                       bench.session(f, "once per session", pulse_s, short)["total_c"])
                    self.assertEqual(bench.session(f, "once per pulse", pulse_s, week)["total_c"],
                                     bench.session(f, "once per pulse", pulse_s, short)["total_c"])

    def test_a_rendered_session_figure_is_the_charge_in_the_unit_its_caption_names(self):
        """Every session cell is its case's `total_c` scaled by the unit the table's caption names, read back from
        the rendered row: a wrong scale cannot hide between the arithmetic and the page."""
        document = record()
        lines = bench.report(document)
        caption = next(line for line in lines if line.startswith("Charge through every measured junction"))
        scale = {"nC": 1e9, "µC": 1e6, "mC": 1e3}[re.search(r"in (\S+):$", caption).group(1)]
        rows = [line for line in lines if f"| {bench.SESSION['schemes'][0]} |" in line
                or f"| {bench.SESSION['schemes'][1]} |" in line]
        self.assertEqual(len(rows), len(bench.SESSION["pulse_s"]) * len(bench.SESSION["schemes"])
                         * len(bench.SESSION["duration_s"]))
        figures = {uid: bench.figures(row["junctions"], "all") for uid, row in document["results"].items()}
        n = 0
        for pulse_s in bench.SESSION["pulse_s"]:
            for scheme in bench.SESSION["schemes"]:
                for duration_s in bench.SESSION["duration_s"]:
                    columns = [cell.strip() for cell in rows[n].split("|")[1:-1]]
                    self.assertEqual((columns[0], columns[2], columns[3]),
                                     (bench.duration(pulse_s), scheme, bench.duration(duration_s)))
                    for uid, cell in zip(figures, columns[5:]):
                        total = bench.session(figures[uid], scheme, pulse_s, duration_s)["total_c"] * scale
                        self.assertAlmostEqual(float(cell), total, delta=abs(total) * 5e-3, msg=(uid, pulse_s, scheme))
                    n += 1
        # a nanoampere over eight hours is microcoulombs, never nanocoulombs
        largest = max(f["rate_idle_a"] for f in figures.values())
        self.assertGreater(largest * 8 * 3600, 1e-6)

    def test_the_readmes_quote_the_session_ranges_for_the_pulse_widths_they_name(self):
        results = record()["results"]
        once, pulse = bench.SESSION["schemes"]

        def span(scheme, *pulses, duration_s=8 * 3600):
            totals = [bench.session(bench.figures(row["junctions"], "all"), scheme, pulse_s, duration_s)["total_c"]
                      for pulse_s in pulses for row in results.values()]
            return min(totals), max(totals)

        low, high = span(once, 1e-6, 1e-3)
        enabled = f"**{low * 1e9:.0f} nC–{high * 1e6:.0f} µC"
        longest = f"**{span(once, 1.0)[1] * 1e6:.0f} µC**"
        short, millis, seconds = (span(pulse, pulse_s) for pulse_s in bench.SESSION["pulse_s"])
        micro = f"**{short[0] * 1e6:.2f}–{short[1] * 1e6:.2f} µC** with 1 µs"
        milli = f"{millis[0] * 1e6:.2f}–{millis[1] * 1e6:.2f} µC with 1 ms"
        second = f"**{seconds[0] * 1e6:.2f}–{seconds[1] * 1e6:.1f} µC**"
        week = span(once, *bench.SESSION["pulse_s"][:2], duration_s=7 * 86400)
        readme = " ".join((CHARGE / "README.md").read_text().split())
        for figure in (enabled, longest, micro, milli, second, f"{week[0] * 1e6:.2f} µC–{week[1] * 1e3:.2f} mC"):
            self.assertIn(figure, readme)
        macro = (CHARGE.parents[1] / "README.md").read_text()
        both = f"**{short[0] * 1e6:.2f}–{millis[1] * 1e6:.2f} µC**"
        for figure in (enabled, longest, both, second):
            self.assertIn(figure, macro)

    def test_the_readme_quotes_the_record(self):
        readme = (CHARGE / "README.md").read_text()
        lines = [line for line in bench.report(record()) if line.startswith("|")]
        self.assertGreaterEqual(len(lines), 40)
        for line in lines:
            self.assertIn(line, readme, line[:60])
        for uid in record()["results"]:
            self.assertIn(f"`{uid}`", readme)

    def test_the_incremental_replay_adds_only_missing_cases(self):
        """The README's `--earlier` recipe names exactly the cases the record lacks, so an increment never re-runs
        an archived case. A complete record has none to name and carries no such recipe."""
        readme = (CHARGE / "README.md").read_text()
        blocks = re.findall(r"```sh\n(.*?)```", readme, re.DOTALL)
        archive = "--earlier layout/hv/probes/junction-charge/results"
        recipes = [block for block in blocks if archive in block]
        missing = bench.CASES - record()["results"].keys()
        self.assertEqual(len(recipes), 1 if missing else 0)
        for block in recipes:
            self.assertNotIn("--local ", block)
            self.assertCountEqual(re.findall(r"--case (\S+)", block), missing)

    def test_a_tampered_log_and_a_tampered_record_are_refused(self):
        read = bench.routed.read_case

        def tampered(corner, mode, log, pairs=None):
            return dict(read(corner, mode, log, pairs), hold_min=0.0)

        with patch.object(bench.routed, "read_case", tampered), contextlib.redirect_stdout(io.StringIO()), \
                self.assertRaisesRegex(ValueError, "archived log, deck or measurements differ"):
            bench.main(["check"])
        document = record()
        document["results"].popitem()
        with tempfile.TemporaryDirectory() as temp, contextlib.redirect_stdout(io.StringIO()), \
                self.assertRaisesRegex(ValueError, "recorded inputs or case list differ"):
            bench.check(staged(temp, document))
        with tempfile.TemporaryDirectory() as temp, contextlib.redirect_stdout(io.StringIO()), \
                self.assertRaisesRegex(ValueError, "recorded inputs differ|inputs or case list"):
            bench.check(staged(temp, dict(document, backends=dict.fromkeys(document["backends"], "local"))))

    def test_a_staged_record_the_replay_refuses_is_not_published(self):
        """The collector verifies the record it stages, not the one it holds: malformed JSON, or another engine, at
        the staged `measurements.json` ends the collection before the rename and publishes nothing (issue #405)."""
        uid = next(case for case, backend in record()["backends"].items() if backend == "batch")
        publish = bench.routed.publish

        def malformed(output, logs, document, verify=None):
            publish(output, logs, "{ not json", verify)

        def other_engine(output, logs, document, verify=None):
            publish(output, logs, json.dumps({**json.loads(document), "engine": "ngspice 46"}, indent=2) + "\n", verify)

        with tempfile.TemporaryDirectory() as temp:
            run = fleet_run(Path(temp) / "run", [uid], bench.repair.circuit_text(), bench.deck,
                            lambda case: gzip.decompress((bench.RESULTS / f"{case}.log.gz").read_bytes()))
            refusals = ((malformed, json.JSONDecodeError, ""),
                        (other_engine, ValueError, "recorded inputs or case list differ"))
            for n, (altered, error, message) in enumerate(refusals):
                output = Path(temp) / f"refused-{n}"
                with self.subTest(altered=altered.__name__):
                    with patch.object(bench.routed, "publish", altered), contextlib.redirect_stdout(io.StringIO()), \
                            self.assertRaisesRegex(error, message):
                        bench.collect([run], output)
                    self.assertFalse(output.exists(), "a refused collection published its directory")

    def test_collect_binds_single_unit_runs_and_refuses_a_case_two_runs_passed(self):
        """The committed record rebuilds from its archived logs laid out as the single-unit runs the submitting
        host wrote, to the byte; a case two runs passed is refused and publishes nothing."""
        document = record()
        local = [uid for uid, backend in document["backends"].items() if backend == "local"]
        for uid in local:
            with self.subTest(case=uid), tempfile.TemporaryDirectory() as temp:
                run = fleet_run(Path(temp) / "run", [uid], bench.repair.circuit_text(), bench.deck,
                                lambda case: gzip.decompress((bench.RESULTS / f"{case}.log.gz").read_bytes()))
                with report_as(run, backend="local"), contextlib.redirect_stdout(io.StringIO()):
                    bench.collect([], Path(temp) / "collected", [(run, uid)])
                self.assertEqual(json.loads((Path(temp) / "collected/measurements.json").read_text())["results"][uid],
                                 document["results"][uid])
                refused = Path(temp) / "refused"
                with report_as(run, backend="local"), self.assertRaisesRegex(ValueError, "more than one run"):
                    bench.collect([], refused, [(run, uid), (run, uid)])
                self.assertFalse(refused.exists())

    def test_collect_adds_to_an_earlier_record_without_changing_it(self):
        """A run's cases join an earlier record: its cases keep their readings, their backends and their archived
        bytes to the byte, a case the run repeats is refused, and an earlier record that does not verify
        publishes nothing."""
        committed = record()
        uid = next(case for case, backend in committed["backends"].items() if backend == "batch")
        reduced = {**committed, **{key: {case: value for case, value in committed[key].items() if case != uid}
                                   for key in ("results", "backends")}}
        with tempfile.TemporaryDirectory() as temp:
            earlier, run = Path(temp) / "earlier", Path(temp) / "run"
            earlier.mkdir()
            for case in reduced["results"]:
                shutil.copyfile(bench.RESULTS / f"{case}.log.gz", earlier / f"{case}.log.gz")
            (earlier / "measurements.json").write_text(json.dumps(reduced, indent=2) + "\n")
            fleet_run(run, [uid], bench.repair.circuit_text(), bench.deck,
                      lambda case: gzip.decompress((bench.RESULTS / f"{case}.log.gz").read_bytes()))
            added = Path(temp) / "added"
            with contextlib.redirect_stdout(io.StringIO()):
                bench.main(["collect", str(run), "--earlier", str(earlier), "--output", str(added)])
            self.assertEqual(json.loads((added / "measurements.json").read_text()), committed)
            for name in (f"{case}.log.gz" for case in reduced["results"]):
                self.assertEqual((added / name).read_bytes(), (earlier / name).read_bytes(), name)
            self.assertEqual((added / f"{uid}.log.gz").read_bytes(), (bench.RESULTS / f"{uid}.log.gz").read_bytes())
            refused = Path(temp) / "refused"
            with report_as(run, backend="local"), contextlib.redirect_stdout(io.StringIO()), \
                    self.assertRaisesRegex(ValueError, "more than one run"):
                bench.collect([], refused, [(run, uid)], bench.RESULTS)
            self.assertFalse(refused.exists())
            first = next(iter(reduced["results"]))
            tampered = json.loads(json.dumps(reduced))
            tampered["results"][first]["forward_exceedances"] += 1
            (earlier / "measurements.json").write_text(json.dumps(tampered, indent=2) + "\n")
            with self.assertRaisesRegex(ValueError, "archived log, deck or measurements differ"):
                bench.collect([run], refused, earlier=earlier)
            self.assertFalse(refused.exists())

    @unittest.skipUnless(shutil.which("ngspice") and os.environ.get("PDK_ROOT"), "ngspice and $PDK_ROOT")
    def test_the_junction_current_is_conduction_alone(self):
        from harness import pdk
        from harness.ngspice_screen import read_measurements, run_spice
        install = pdk.find_pdk(SIM)
        with tempfile.TemporaryDirectory() as temp:
            log = run_spice(CONDUCTION.format(models=install.path / "libs.tech/ngspice"), Path(temp), "ngspice",
                            env=dict(os.environ, PDK_ROOT=str(install.path.parent)))
        m = read_measurements(log, {"ramp_i", "ramp_terminal", "reverse_i", "forward_i"})
        self.assertLess(abs(m["ramp_i"]), 1e-10, "a capacitive current is in ibd")
        self.assertLess(m["ramp_terminal"], -1e-5, "the terminal does not carry the displacement current")
        self.assertLess(m["reverse_i"], 0.0)
        self.assertGreater(m["forward_i"], 5e-5)


if __name__ == "__main__":
    unittest.main()
