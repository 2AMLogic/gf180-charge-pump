"""Active-load measurements for the #422 experiment, using the routed 250 µA deck."""

import re

from harness.ngspice_screen import read_measurements


# The phase voltages are measured at the flying-capacitor plates. Reference
# edge thresholds to the instantaneous driver rail, which moves under load.
WINDOW = "from=18u to=20u"


def pullup_vector(model):
    """Current entering the VR contact of the extracted EN pull-up resistor."""
    cards = [line.split() for line in model.decode().lower().splitlines() if line.startswith("xr")]
    matches = [card[0] for card in cards if card[1:5] == ["vr", "xosc_en_n", "vss", "ppolyf_u_1k_6p0"]]
    if len(matches) != 1:
        raise ValueError("expected one extracted VR-to-EN pull-up with VR at contact 1")
    return f"@r.xdut.{matches[0]}.rt1[i]"


def instrument(deck, *, pullup=None):
    lines = deck.splitlines()
    save, = (i for i, line in enumerate(lines) if line.startswith("save "))
    lines[save] += " i(vinput)" + (f" {pullup}" if pullup else "")
    measures = [
        f"meas tran input_current AVG i(vinput) {WINDOW}",
        f"meas tran output_mean AVG v(out) {WINDOW}",
    ]
    if pullup:
        measures.extend([f"let pullup_i = {pullup}", f"meas tran pullup_current AVG pullup_i {WINDOW}"])
    for phase in ("a", "b"):
        for pct in (10, 50, 90):
            measures.append(f"let {phase}{pct} = v(xdut.clk{phase}) - {pct / 100:g}*v(xdut.vr)")

    # Start each half-cycle with the opposite phase already high. Measuring
    # the two crossings independently preserves the sign if the edges overlap.
    measures.extend([
        "meas tran a_high WHEN a90=0 RISE=1 TD=18u",
        "meas tran a_fall WHEN a50=0 FALL=1 TD=$&a_high",
        "meas tran b_low WHEN b10=0 RISE=1 TD=$&a_high",
        "meas tran b_rise WHEN b50=0 RISE=1 TD=$&a_high",
        "meas tran b_high WHEN b90=0 RISE=1 TD=$&b_low",
        "meas tran b_fall WHEN b50=0 FALL=1 TD=$&b_high",
        "meas tran a_low WHEN a10=0 RISE=1 TD=$&b_high",
        "meas tran a_rise WHEN a50=0 RISE=1 TD=$&b_high",
        "meas tran a_next_high WHEN a90=0 RISE=1 TD=$&a_low",
    ])
    start = lines.index("let end_time=vecmax(time)")
    lines[start:start] = measures
    return "\n".join(lines) + "\n"


def metrics(log, vin, *, gated):
    """Effective input/output power and signed 50%-of-rail handoff times."""
    edges = {"a_high", "a_fall", "b_low", "b_rise", "b_high", "b_fall", "a_low", "a_rise", "a_next_high"}
    required = {"input_current", "output_mean"}
    if gated:
        required.add("pullup_current")
    samples = read_measurements(log, required, edges)
    current = -samples["input_current"]  # ngspice's source current points into VIN.
    if current <= 0:
        raise ValueError("cannot calculate pump efficiency without delivered input power")
    data = {
        "input_current_a": current,
        "output_mean_v": samples["output_mean"],
        "efficiency_fraction": 250e-6 * samples["output_mean"] / (vin * current),
    }
    if gated:
        data["en_pullup_current_a"] = samples["pullup_current"]
    missing = {key for key in edges if samples[key] is None}
    if missing:
        # A stalled phase is a measured failure. A missing line in an otherwise
        # successful log is incomplete evidence and must still fail replay.
        failed = set(re.findall(r"(?im)^\s*meas tran (\w+) when [^\r\n]* failed!\s*$", log))
        if not missing <= failed:
            raise ValueError(f"missing clock measurements without a simulator diagnostic: {sorted(missing - failed)}")
        return {**data, "unmeasured_clock_edges": sorted(missing)}
    if not all(18e-6 <= samples[key] <= 20e-6 for key in edges):
        raise ValueError("clock edge falls outside the settled load window")
    if not (samples["a_high"] < samples["b_low"] < samples["b_rise"] < samples["b_high"]
            < samples["a_low"] < samples["a_rise"] < samples["a_next_high"]
            and samples["a_high"] < samples["a_fall"] and samples["b_high"] < samples["b_fall"]):
        raise ValueError("expected complete adjacent clock transitions")
    return {
        **data,
        "period_s": samples["a_next_high"] - samples["a_high"],
        "clka_rise_10_90_s": samples["a_next_high"] - samples["a_low"],
        "clkb_rise_10_90_s": samples["b_high"] - samples["b_low"],
        "a_to_b_gap_50_s": samples["b_rise"] - samples["a_fall"],
        "b_to_a_gap_50_s": samples["a_rise"] - samples["b_fall"],
    }
