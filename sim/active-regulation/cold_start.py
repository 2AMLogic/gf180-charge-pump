"""Measure the transistor pump from the EN half-supply crossing at stable VIN."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import math
from pathlib import Path
import tempfile

from screen import (  # noqa: F401
    MODEL_SHA, ORIGINAL, PNP_REVERSE_MAX_V, Point, REGULATORS, TerminalPairs, grouped_stress, header, integrated, preflight,
    read_measurements, replace_once, run_spice, voltage,
)
from harness.ngspice_screen import SENTINEL_POINTS, s9_points

EN_RAMP_START_S = 1e-6
DISCHARGED_MAX_V = 1e-3
PILOT = tuple(SENTINEL_POINTS[name] for name in ("nominal", "low_line", "release"))


def deck(point, fixture, models):
    circuit = replace_once(integrated(), "ven en 0 pwl(0 0 100n 0 102n {driver_v})",
                           "ven en 0 pwl(0 0 1u 0 1.002u {input_v})")
    circuit = replace_once(circuit, "iload out 0 pwl(0 0 2u 0 12u 10m 22u 10m 22.1u 0)",
                           "iload out 0 pwl(0 0 22u 0 22.001u 10m 23u 10m 23.001u 0)")
    signals = ["v(en)", "v(vin)", "v(out)", "v(ref)", "v(clk)", "v(clkb)"]
    if fixture:
        circuit += ("\nbrelease control 0 v={v(vin)/2-v(en)}"
                    "\nsreset out sense control 0 reset_fixture\nvzero sense 0 0"
                    "\n.model reset_fixture SW(Ron=0.01 Roff=1e15 Vt=0 Vh=0)")
        signals.append("i(vzero)")
    pairs = TerminalPairs.of(REGULATORS.read_text(), circuit, reverse_pnp=True)
    saved = sorted(set(pairs.nodes) | {"en", "vin", "out", "ref", "clk", "clkb"})
    commands = [".control", "set numdgt=10", "set wr_singlescale",
                "save " + " ".join(voltage(n) for n in saved) + (" i(vzero)" if fixture else ""),
                "tran 0.2n 24u 0 0.2n", "wrdata trace.txt " + " ".join(signals),
                *pairs.lines, "quit", ".endc", ".end"]
    return "\n".join([header(point, models), circuit, *commands, ""]), pairs


def crossing(previous, row, index, threshold):
    fraction = (threshold - previous[index]) / (row[index] - previous[index])
    return previous[0] + fraction * (row[0] - previous[0])


# wrdata with numdgt=10 prints 1e-15 s ticks near the 24 µs endpoint.
# Two rounded timestamps can move an interval by one tick.
def check_recorded_step(measured_ns, requested_ns):
    # Include float subtraction error at the 24 µs time scale.
    tolerance_ns = 1e-6 + 2 * math.ulp(24e-6) * 1e9
    if not 0 < measured_ns <= requested_ns + tolerance_ns:
        raise ValueError(f"Recorded timestep {measured_ns:g} ns exceeds or is invalid for "
                         f"the requested {requested_ns:g} ns step")


def summarize(point, fixture, trace, *, step_ns=0.2):
    previous = None
    before_en_out = None
    edge = entry = preceding = None
    phase = [None, None]
    max_step = 0.0
    peak = load_peak = release_peak = -math.inf
    load_floor = math.inf
    with trace.open() as stream:
        for line in stream:
            row = list(map(float, line.split()))
            if len(row) != 7 + int(fixture) or not all(map(math.isfinite, row)):
                raise ValueError("Invalid recorded signal or timestamp")
            t, en, vin, vout = row[:4]
            if abs(vin - point.vin) > 1e-6 or (previous is not None and t < previous[0]):
                raise ValueError("VIN moved or simulation time went backwards")
            if previous is not None:
                max_step = max(max_step, t - previous[0])
            if previous is None:
                if t != 0 or en != 0:
                    raise ValueError("Missing disabled operating point")
                initial = row
            elif edge is None and previous[1] < vin / 2 <= en:
                preceding = previous
                edge = crossing(previous, row, 1, vin / 2)
            # The PWL breakpoint is the final EN-low instant. If it is absent
            # from the trace, the midpoint and operating point cannot replace it.
            if t == EN_RAMP_START_S and en == 0:
                before_en_out = vout
            if edge is not None and t <= 22e-6:
                peak = max(peak, vout)
                if not 4.5 <= vout <= 5.5:
                    entry = None
                elif entry is None:
                    bound = 4.5 if previous[3] < 4.5 else 5.5
                    entry = (max(edge, crossing(previous, row, 3, bound))
                             if not 4.5 <= previous[3] <= 5.5 else edge)
                for j, index in enumerate((5, 6)):
                    if phase[j] is None and (previous[index] < vin / 2) != (row[index] < vin / 2):
                        phase[j] = crossing(previous, row, index, vin / 2)
            if 22.001e-6 <= t <= 23e-6:
                load_floor = min(load_floor, vout)
                load_peak = max(load_peak, vout)
            if 23e-6 <= t:
                release_peak = max(release_peak, vout)
            previous = row
    if previous is None or abs(previous[0] - 24e-6) > 1e-12 or edge is None or not math.isfinite(load_floor):
        raise ValueError("Truncated transient, missing enable edge or missing 10 mA hold")
    check_recorded_step(max_step * 1e9, step_ns)

    def after_us(value):
        return (value - edge) * 1e6 if value is not None else None

    return {"point": point.key(), "discharge_fixture": fixture, "initial_out_v": initial[3],
            "before_en_out_v": before_en_out,
            "discharged_before_en": abs(before_en_out) <= DISCHARGED_MAX_V if before_en_out is not None else None,
            "preedge_out_v": preceding[3], "preedge_ref_v": preceding[4],
            "preedge_clamp_a": preceding[7] if fixture else None, "en_half_s": edge,
            "max_recorded_step_ns": max_step * 1e9,
            "first_clk_transition_us": after_us(phase[0]), "first_clkb_transition_us": after_us(phase[1]),
            "last_band_entry_us": after_us(entry), "zero_load_hold_us": (22e-6 - entry) * 1e6 if entry else None,
            "zero_load_peak_v": peak, "load_10ma_min_v": load_floor, "load_10ma_max_v": load_peak,
            "release_peak_v": release_peak}


def parse(point, fixture, pairs, trace, log, *, step_ns=0.2):
    """Parse one run's trace and log into its record row."""
    return {**summarize(point, fixture, trace, step_ns=step_ns),
            **grouped_stress(pairs, read_measurements(log, pairs.keys))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true", help="Run the discharge fixture over all 135 corners")
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--work", type=Path, help="Keep or reuse complete traces with the same generated deck")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    models, engine = preflight(parser, args.jobs, MODEL_SHA)
    points = list(s9_points()) if args.full else PILOT
    cases = [(p, True) for p in points] + [(p, False) for p in PILOT]
    with tempfile.TemporaryDirectory() as tmp:
        work = args.work or Path(tmp)

        def measure(case):
            point, fixture = case
            dest = work / (point.slug() + ("-discharged" if fixture else "-free"))
            dest.mkdir(parents=True, exist_ok=True)
            source, pairs = deck(point, fixture, models)
            bench, trace = dest / "bench.cir", dest / "trace.txt"
            log = dest / "log.txt"
            if bench.exists() and bench.read_text() != source:
                raise ValueError(f"Different input deck at {dest}")
            if not (bench.is_file() and trace.is_file() and log.is_file()):
                trace.unlink(missing_ok=True)
                log.write_text(run_spice(source, dest, engine))
            return parse(point, fixture, pairs, trace, log.read_text())

        with ThreadPoolExecutor(args.jobs) as pool:
            rows = list(pool.map(measure, cases))
    report = {"ngspice": 46, "model_sha256": MODEL_SHA, "core_sha256": sha256(ORIGINAL.read_bytes()).hexdigest(),
              "regulator_sha256": sha256(REGULATORS.read_bytes()).hexdigest(), "step_ns": 0.2,
              "pnp_reverse_bound_v": PNP_REVERSE_MAX_V, "pgood_implemented": False, "records": rows}
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
