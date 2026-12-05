"""Check that the published EN-to-output measurements cite the simulated circuit."""
from hashlib import sha256
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
ACTIVE = Path(__file__).resolve().parents[1] / "active-regulation"
sys.path.insert(0, str(ROOT))
from sim.tests.test_ngspice_screen import load_script  # noqa: E402

LATER = ACTIVE / "records/reverse-pnp"
TRACE = ["v(en)", "v(vin)", "v(out)", "v(ref)", "v(clk)", "v(clkb)"]
PROVENANCE = {"deck_sha256", "log_sha256", "fleet_engine_version"}


def cold_start():
    return load_script(ACTIVE / "cold_start.py")


def load(path):
    return json.loads(path.read_text())


def write_trace(folder, fixture, release_peak, rows=None, vin=3.3, step_ns=0.2, onset_out_v=0.0):
    """A sampled trace: EN at 1 µs, 5.0 V by 1.2 µs, 10 mA from 22.001 µs, released at 23 µs."""
    if rows is None:
        rows = round(24_000 / step_ns) + 1
    trace = folder / f"trace-{fixture}-{rows}.txt"
    with trace.open("w") as stream:
        for k in range(rows):
            t = round(k * step_ns * 1e-9, 18)
            en = vin * min(max((t - 1e-6) / 0.002e-6, 0.0), 1.0)
            out = 0.0 if t < 1.001e-6 else 4.0 if t < 1.2e-6 else 5.0
            if t == 1e-6:
                out = onset_out_v
            if 22.001e-6 <= t <= 23e-6:
                out = 4.81 if t < 22.1e-6 else 4.8
            if 23.1e-6 <= t < 23.2e-6:
                out = release_peak
            clocks = vin if t >= 1.01e-6 else 0.0
            row = [t, en, vin, out, 1.2, clocks, clocks]
            if fixture:
                row.append(1e-6 if t < 1.001e-6 else 0.0)
            stream.write(f"{t:.10e} " + " ".join(map(str, row[1:])) + "\n")
    return trace


class EnableStartTests(unittest.TestCase):
    def test_discharged_and_free_sentinels_share_each_declared_corner(self):
        report = load(LATER / "cold-start.json")
        self.assertFalse(report["pgood_implemented"])
        self.assertEqual(report["ngspice"], load(LATER / "host-pulses.json")["ngspice"])
        core = ACTIVE.parent / "clock-cap-screen/candidate.spice"
        self.assertEqual(report["core_sha256"], sha256(core.read_bytes()).hexdigest())
        self.assertEqual(report["regulator_sha256"], sha256((ACTIVE / "regulators.spice").read_bytes()).hexdigest())
        parent = load(LATER / "pvt.json")
        self.assertEqual(report["model_sha256"], parent["model_sha256"])
        points = {"typical/typical/typical/typical/25C/3.3V", "ss/ff/ss/ss/125C/2.97V", "ss/ss/ss/ss/25C/2.97V"}
        rows = report["records"]
        self.assertEqual(len(rows), 6)
        self.assertEqual({(r["point"], r["discharge_fixture"]) for r in rows},
                         {(p, f) for p in points for f in (True, False)})
        screen = {model: list(group) for model, group in parent["records"][0]["mos_v"].items()}
        for row in rows:
            self.assertAlmostEqual(row["en_half_s"], 1.001e-6, places=13)
            self.assertLessEqual(row["max_recorded_step_ns"], 0.201)
            self.assertGreater(row["zero_load_hold_us"], 10)
            self.assertGreater(row["last_band_entry_us"], max(row["first_clk_transition_us"], row["first_clkb_transition_us"]))
            self.assertAlmostEqual(row["last_band_entry_us"] + row["zero_load_hold_us"], 20.999, places=6)
            self.assertEqual(row["preedge_clamp_a"] is None, not row["discharge_fixture"])
            self.assertGreater(row["release_peak_v"], row["load_10ma_max_v"])
            self.assertEqual({model: list(group) for model, group in row["mos_v"].items()}, screen)
            pairs = [row[key][0] for key in ("max_mim_v", "max_pnp_eb_v", "max_pnp_be_v")]
            pairs += [value for group in row["mos_v"].values() for value, _ in group.values()]
            self.assertTrue(all(math.isfinite(value) for value in pairs))
            self.assertEqual(bool(row["exceedances"]), row["max_pnp_be_v"][0] > 3.63)

    def test_later_record_supersedes_the_committed_cold_start_with_the_same_circuit(self):
        committed, later = load(ACTIVE / "records/cold-start.json"), load(LATER / "cold-start.json")
        self.assertEqual(later["supersedes"], "records/cold-start.json")
        self.assertEqual(later["screen"]["pairs"], 111)
        self.assertEqual({k: v for k, v in later.items()
                          if k not in {"records", "ngspice", "supersedes", "supersedes_because", "screen", "agreement", "environment"}},
                         {k: v for k, v in committed.items() if k not in ("records", "ngspice")})
        self.assertEqual(committed["ngspice"], 46)
        module = load_script(ACTIVE / "batch.py")
        self.assertEqual(later["agreement"], module["agreement"]("cold-start", later["records"]))
        self.assertLessEqual(later["agreement"]["max_delta"]["scalars"], 0.002)
        self.assertLessEqual(later["agreement"]["max_delta"]["terminal_extrema"], 0.01)
        for old, new in zip(committed["records"], later["records"]):
            with self.subTest(point=new["point"], fixture=new["discharge_fixture"]):
                self.assertEqual({f: list(g) for f, g in new["mos_v"].items()},
                                 {f: list(g) for f, g in old["mos_v"].items()})
                self.assertEqual(set(new) - set(old), {"max_pnp_be_v", "exceedances"} | PROVENANCE)

    def test_release_peak_agrees_with_the_host_pulse_release(self):
        cold = load(LATER / "cold-start.json")["records"]
        host = load(LATER / "host-pulses.json")["records"]
        pulses = {row["point"]: row["measurements"] for row in host}
        for row in cold:
            if row["point"] not in pulses:
                continue
            with self.subTest(point=row["point"], fixture=row["discharge_fixture"]):
                self.assertAlmostEqual(
                    row["release_peak_v"], pulses[row["point"]]["pulse1_release_v"], delta=0.01
                )

    def test_summarize_keeps_the_release_peak_out_of_the_other_windows(self):
        bench = cold_start()
        point = bench["Point"]("typical", "typical", "typical", "typical", 25, 3.30)
        with tempfile.TemporaryDirectory() as temp:
            for fixture in (True, False):
                with self.subTest(fixture=fixture):
                    row = bench["summarize"](point, fixture, write_trace(Path(temp), fixture, 5.2))
                    self.assertEqual(
                        (row["zero_load_peak_v"], row["load_10ma_min_v"], row["load_10ma_max_v"]),
                        (5.0, 4.8, 4.81),
                    )
                    self.assertEqual(row["release_peak_v"], 5.2)
            with self.assertRaisesRegex(ValueError, "Truncated transient"):
                bench["summarize"](point, False, write_trace(Path(temp), False, 5.2, rows=115000))
            nan = Path(temp) / "trace-nan.txt"
            nan.write_text("0.000000000000e+00 0.000000000000e+00 3.300000000000e+00 nan 1.2 0.0 0.0\n")
            with self.assertRaisesRegex(ValueError, "Invalid recorded signal"):
                bench["summarize"](point, False, nan)

    def test_discharge_requires_the_sample_at_ramp_onset(self):
        bench = cold_start()
        point = bench["PILOT"][0]
        with tempfile.TemporaryDirectory() as tmp:
            for residual, step, discharged in ((0, 0.2, True), (-0.001, 0.2, True),
                                               (0.002, 0.2, False), (0, 0.192, None)):
                with self.subTest(residual=residual, step=step):
                    trace = write_trace(Path(tmp), True, 5.2, step_ns=step, onset_out_v=residual)
                    row = bench["summarize"](point, True, trace)
                    self.assertEqual((row["initial_out_v"], row["preedge_out_v"]), (0, 0))
                    self.assertEqual(row["before_en_out_v"], residual if discharged is not None else None)
                    self.assertIs(row["discharged_before_en"], discharged)
                    self.assertLess(row["last_band_entry_us"], 10)
                    self.assertGreater(row["zero_load_hold_us"], 10)

    def test_deck_screens_every_terminal_pair_and_keeps_the_trace_columns(self):
        bench = cold_start()
        point = bench["PILOT"][0]
        pairs = bench["TerminalPairs"].of(
            bench["REGULATORS"].read_text(), bench["integrated"](), reverse_pnp=True
        ).pairs
        self.assertEqual(len(pairs), 111)
        for fixture in (True, False):
            with self.subTest(fixture=fixture):
                source, screened = bench["deck"](point, fixture, "/pdk")
                circuit, control = source.split("\n.control\n")
                self.assertEqual(screened, bench["TerminalPairs"].of(circuit, reverse_pnp=True))
                self.assertEqual(screened.pairs, pairs)
                lines = control.splitlines()
                saved = {token[2:-1] for token in lines[2].split()[1:] if token.startswith("v(")}
                self.assertLessEqual(set(screened.nodes), saved)
                self.assertEqual(lines[2].endswith(" i(vzero)"), fixture)
                signals = TRACE + (["i(vzero)"] if fixture else [])
                self.assertEqual(lines[3:5], ["tran 0.2n 24u 0 0.2n", "wrdata trace.txt " + " ".join(signals)])
                self.assertEqual(lines[5:-3], screened.lines)
                self.assertEqual(lines[-3:], ["quit", ".endc", ".end"])


if __name__ == "__main__":
    unittest.main()
