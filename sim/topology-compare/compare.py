"""Dickson versus cross-coupled charge pumps on the pinned GF180D models.

Runs the feasible MOS-diode Dickson candidates (1-stage and 2-stage, two
interleaved phases each) against the selected cross-coupled design
(design/charge_pump.spice) at sentinel corners, with the same periphery
(bandgap, driver-rail LDO, output shunt, PGOOD, oscillator), the same
capacitor budget (221 MIM units), the same switch area and the same load
(10 mA, 1 ns edges, 1 ns release). Every run measures the signed extrema of
all six MOS terminal pairs on every instance, every MIM plate differential,
PMOS and PNP wells against the substrate, both PNP emitter-base polarities,
and both ends of each poly resistor against the proposed S6 bounds.

Controls: the shunt removed (S8 negative control, and each topology's
unregulated headroom), EN held low (S11 standby), a ramped clock rail
(soft start, for the startup forward-junction excursion) and a slow VOUT
ramp into the PGOOD comparator (its DC thresholds).

Each unit is one self-contained ngspice deck. The matrix is rendered with
``render`` and executed as a ``klt sim`` deck list on the batch fleet, never
as a local loop:

    python3 sim/topology-compare/compare.py render /tmp/pump-compare
    klt sim /tmp/pump-compare/request.json --backend batch \\
        --wait-for-capacity 600 --max-units-per-job 4 \\
        -o /tmp/pump-compare/run --report-out /tmp/pump-compare/run/report.json
    python3 sim/topology-compare/compare.py collect /tmp/pump-compare/run

One unit may run locally as a probe (``probe --unit UNIT_ID [--short]``).
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import os
import shutil
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM = HERE.parent
ROOT = SIM.parent
sys.path.insert(0, str(SIM))
from harness.ngspice_screen import (
    MODEL_SHA, PDK_VARIANT, SENTINELS, Point, corner_header, digest, fleet_environment, load_deck_report,
    load_unit_completion, pdk_pin, read_measurements, read_unit_log, render_deck_request, run_spice, verify_pdk,
    verify_reported_pdk,
)
from harness.voltage_grading import (
    above_floor, at_least, at_most, below_ceiling_with_tolerance, closed_window, half_ulp, in_band, initial_pgood, pgood_low_until, precise_find_output,
    voltage_extremum, voltage_precision,
)
from harness.strict_json import no_duplicate_keys
from harness.terminal_stress import FORWARD_METRICS, S6, TERMINALS, TerminalPairs, score_stress

DESIGN_NETLIST = ROOT / "design" / "charge_pump.spice"
RECORD = HERE / "records" / "comparison-regraded.json"
LOGS = HERE / "records" / "logs"
PDK_REV = pdk_pin().removeprefix("open_pdks ")
MIM = "cap_mim_2f0_m4m5_noshield"

#: Proposed bounds scored against (PR #6, spec/0001-target-spec.md @ 06ee017).
BAND = (4.5, 5.5)
PGOOD_LOGIC_V = 1.5  # Bench crossing used to read the comparator output.
# Proposed host allocation, spec/0003-pgood.md, measured at the logic crossing.
PGOOD_TRIP_STATUS = "provisional (spec/0003-pgood.md)"
PGOOD_RISE_V = (4.700, 4.740)
PGOOD_FALL_V = (4.520, 4.560)
PGOOD_MIN_SEPARATION_V = 0.140
RIPPLE_MAX_V = 0.100
RIPPLE_WINDOW_S = 2e-6
DISCHARGED_MAX_V = 1e-3  # Residual magnitude at the end of the EN-low interval.
STARTUP_MAX_S = 10e-6
ZERO_LOAD_HOLD_MIN_S = 10e-6
LOAD_EDGE_S = 1e-9
LOAD_A = 0.010
S6_REFINEMENT_MARGIN_V = 0.050

CANDIDATES = ("dickson1", "dickson2", "cross_coupled")
OPEN_SHUNT_SENTINELS = ("release", "high_cold")

#: Archived pilot: the load starts rising at 10 us and starts falling at 20 us.
#: Its 1 ns leading edge leaves 9.999 us at full load.
FULL_TIMELINE = {
    "en_edge_s": (100e-9, 102e-9),
    "load_on_s": 10e-6,
    "load_off_s": 20e-6,
    "tstop_s": 24e-6,
    "idle_window_s": (2e-6, 10e-6),
    "settle_window_s": (18e-6, 20e-6),
    "release_window_s": (20e-6, 21e-6),
    "post_window_s": (21e-6, 24e-6),
}
# Hash-checked replay of the earlier decks whose release probe omitted the falling edge.
ARCHIVED_TIMELINE = {**FULL_TIMELINE, "release_window_s": (20.001e-6, 21e-6)}
#: The same circuit shortened for a probe (CI): startup, then 2 us at 10 mA.
SHORT_TIMELINE = {
    "en_edge_s": (100e-9, 102e-9),
    "load_on_s": 2e-6,
    "load_off_s": 4e-6,
    "tstop_s": 4e-6,
    "idle_window_s": (1e-6, 2e-6),
    "settle_window_s": (3e-6, 4e-6),
}
ONE_US_TIMELINE = {**SHORT_TIMELINE, "load_off_s": 3.001e-6, "settle_window_s": (2.001e-6, 3.001e-6)}
#: PGOOD DC control: VOUT ramps 0 -> 6 V -> 0 at 3 mV/us on each slope.
PGOOD_TIMELINE = {"tstop_s": 4.6e-3, "ramp_s": (0.5e-3, 2.5e-3, 2.6e-3, 4.6e-3), "peak_v": 6.0,
                  "step_s": 0.5e-6}
CURRENT_KEYS = ("idle_input_a", "loaded_input_a", "post_input_a", "standby_input_a")


def unit_ids():
    """Every unit of the matrix in record order: id, candidate, sentinel, variant."""
    for candidate in CANDIDATES:
        for sentinel in SENTINELS:
            yield f"{candidate}-{sentinel}", candidate, sentinel, "shunt"
        for sentinel in OPEN_SHUNT_SENTINELS:
            yield f"{candidate}-{sentinel}-open_shunt", candidate, sentinel, "open_shunt"
    yield "cross_coupled-nominal-en_low", "cross_coupled", "nominal", "en_low"
    yield "cross_coupled-nominal-soft_start", "cross_coupled", "nominal", "soft_start"
    for sentinel in SENTINELS:
        yield f"pgood_dc-{sentinel}", "pgood_dc", sentinel, "dc"


def parse_unit(unit_id):
    for uid, candidate, sentinel, variant in unit_ids():
        if uid == unit_id:
            return candidate, sentinel, variant
    raise ValueError(f"unknown unit {unit_id}")


# --------------------------------------------------------------------- decks


def dickson_core(stages, width, parasitic):
    """MOS-diode Dickson pump: two interleaved chains share the reservoir.

    Equal capacitor budget (56 + 56 flying units, 109 reservoir) and equal
    switch area (2400 um of 6 V device width) to the cross-coupled core.
    Each diode has gate and drain on the upstream node and its source on the
    downstream node, so it charges the downstream node to the upstream
    voltage less a threshold that the common substrate raises (body effect).
    """
    lines = [f".subckt dickson{stages} vdd vss en vout pgood",
             "xref vdd ref vss bandgap", "xdrv vdd ref vr vss regdriver",
             "xsh ref vr vout vss regshunt", "xpg ref vr vout pgood vss pgood",
             "xosc en vr clka clkb vss oscillator"]
    for phase, clock in (("a", "clka"), ("b", "clkb")):
        source = "vdd"
        for stage in range(1, stages + 1):
            plate = f"c{phase}{stage}"
            driven = clock if stage % 2 else ("clkb" if clock == "clka" else "clka")
            lines.append(f"xd{phase}{stage} {source} {source} {plate} vss n6 w={width} fingers=10")
            lines.append(f"xc{phase}{stage} {plate} {driven} {MIM} c_length=40u c_width=40u m={56 // stages}")
            lines.append(f"cp{phase}{stage} {plate} vss {parasitic}")
            source = plate
        lines.append(f"xd{phase}{stages + 1} {source} {source} vout vss n6 w={width} fingers=10")
    lines.append(f"xco vout vss {MIM} c_length=40u c_width=40u m=109")
    lines.append(".ends")
    return lines


CANDIDATE_CORES = {
    "dickson1": dickson_core(1, "60u", "1.8004p"),
    "dickson2": dickson_core(2, "40u", "0.9002p"),
}
CANDIDATE_NOTES = {
    "dickson1": "1-stage MOS-diode Dickson doubler, two interleaved cells on clka/clkb, "
                "56-unit flying bank per cell, four 60 um x10 diode-connected nfet_06v0",
    "dickson2": "2-stage MOS-diode Dickson, two interleaved chains with alternating clocks, "
                "28-unit flying banks, six 40 um x10 diode-connected nfet_06v0",
    "cross_coupled": "selected design design/charge_pump.spice: cross-coupled doubler, "
                     "56 + 56 flying and 109 reservoir units, 40 um x10 nfet_06v0 and "
                     "80 um x10 pfet_06v0 switches",
    "pgood_dc": "PGOOD comparator alone (bandgap, driver-rail LDO, pgood) under a slow VOUT ramp",
}


def variant_netlist(design_text, suffix, edit):
    """The design's two top-level subcircuits, renamed and with ``edit`` applied.

    The device, bias and regulator subcircuits stay those of the committed file.
    """
    lines = design_text.splitlines()
    out = []
    for name in ("charge_pump_core", "charge_pump"):
        start = next(i for i, line in enumerate(lines) if line.startswith(f".subckt {name} "))
        end = lines.index(".ends", start)
        out += edit(lines[start:end + 1])
    return [line.replace("charge_pump", "charge_pump_" + suffix) for line in out]


SHUNT_LINE = "xsh ref vr vout vss regshunt"
OSC_LINE = "xosc en vr cfa_clk cfb_clk vss oscillator"


def no_shunt_netlist(design_text):
    """S8 negative control: the pump core with its output shunt removed."""
    blocks = variant_netlist(design_text, "noshunt", lambda block: block)
    if blocks.count(SHUNT_LINE) != 1:
        raise ValueError("design netlist does not contain exactly one output shunt instance")
    return [line for line in blocks if line != SHUNT_LINE]


def soft_start_netlist(design_text):
    """The oscillator and drivers fed from a bench-driven ramped rail."""
    blocks = variant_netlist(design_text, "soft", lambda block: block)
    if blocks.count(OSC_LINE) != 1:
        raise ValueError("design netlist does not contain exactly one oscillator instance")
    out = []
    for line in blocks:
        if line == OSC_LINE:
            line = "xosc en vsoft cfa_clk cfb_clk vss oscillator"
        elif line.startswith((".subckt charge_pump_soft_core ", ".subckt charge_pump_soft ")):
            line += " vsoft"
        elif line.startswith("xcore "):
            nets, model = line.rsplit(" ", 1)
            line = f"{nets} vsoft {model}"
        out.append(line)
    return out


def internal_nodes(candidate):
    """Where the deck's saved vectors see ref, vr and both clock phases."""
    core = "xdut.xcore" if candidate == "cross_coupled" else "xdut"
    return {"ref": f"{core}.ref", "vr": f"{core}.vr",
            "clka": "xdut.cfa_clk" if candidate == "cross_coupled" else "xdut.clka",
            "clkb": "xdut.cfb_clk" if candidate == "cross_coupled" else "xdut.clkb"}


def header(candidate, point, variant):
    return [*corner_header(f"* topology comparison: {candidate} {variant} {point.key()}", point),
            '.include "charge_pump.spice"']


def build_pgood_deck(point, *, measure_poly=True, measure_wells=True, waveform_voltages=True, closed_windows=True):
    """The PGOOD comparator under a slow VOUT ramp: rising and falling DC thresholds."""
    dut = ["xref vdd ref 0 bandgap", "xdrv vdd ref vr 0 regdriver", "xpg ref vr out pgood 0 pgood"]
    pairs = TerminalPairs.of(DESIGN_NETLIST.read_text(), "\n".join(dut), reverse_pnp=True,
                             measure_poly=measure_poly, measure_wells=measure_wells)
    t = PGOOD_TIMELINE
    up0, up1, down0, down1 = t["ramp_s"]
    stimulus = [f"vinput vdd 0 {point.vin:g}",
                f"vramp out 0 pwl(0 0 {up0:g} 0 {up1:g} {t['peak_v']:g} {down0:g} {t['peak_v']:g} {down1:g} 0)"]
    commands = [".control", "set num_threads=1", *voltage_precision(waveform_voltages, closed_windows),
                "save " + " ".join([f"v({n})" for n in sorted(set(pairs.nodes) | {"out", "pgood"})]),
                f"tran {t['step_s']:g} {t['tstop_s']:g} 0 {t['step_s']:g}",
                "let end_time = vecmax(time)", "print end_time",
                f"meas tran vout_pgood_rise FIND v(out) WHEN v(pgood)={PGOOD_LOGIC_V:g} RISE=1",
                f"meas tran vout_pgood_fall FIND v(out) WHEN v(pgood)={PGOOD_LOGIC_V:g} FALL=1",
                "meas tran ref_v AVG v(ref) from=1u to=4u",
                *pairs.lines, "quit", ".endc", ".end", ""]
    required = ["end_time", "vout_pgood_rise", "vout_pgood_fall", "ref_v", *sorted(pairs.keys)]
    deck = "\n".join([*header("pgood_dc", point, "dc"), *dut, *stimulus, *commands])
    return deck, pairs, required, []


def s5_window(timeline):
    end = timeline["load_off_s"]
    return max(timeline["load_on_s"] + LOAD_EDGE_S, end - RIPPLE_WINDOW_S), end


def build_deck(candidate, point, variant=None, timeline=None, *, measure_poly=True, measure_wells=True,
               measure_load_edges=True, measure_wake_hold=True, measure_discharge=True, measure_pgood_edges=True,
               measure_s5=True, waveform_s5=True, waveform_voltages=True, closed_windows=True):
    """One self-contained deck: (deck text, terminal-pair screen, required, optional)."""
    if variant is None:
        variant = "dc" if candidate == "pgood_dc" else "shunt"
    if candidate == "pgood_dc":
        if variant != "dc":
            raise ValueError(f"unsupported variant {variant!r} for pgood_dc")
        return build_pgood_deck(point, measure_poly=measure_poly, measure_wells=measure_wells,
                                waveform_voltages=waveform_voltages, closed_windows=closed_windows)
    timeline = timeline or FULL_TIMELINE
    design = DESIGN_NETLIST.read_text()
    extra = {"open_shunt": no_shunt_netlist, "soft_start": soft_start_netlist}.get(variant)
    extra = extra(design) if extra and candidate == "cross_coupled" else []
    if candidate == "cross_coupled":
        if variant not in ("shunt", "open_shunt", "en_low", "soft_start"):
            raise ValueError(f"unsupported variant {variant!r} for {candidate}")
        top = {"open_shunt": "charge_pump_noshunt", "soft_start": "charge_pump_soft"}.get(variant, "charge_pump")
        core = []
    else:
        if variant not in ("shunt", "open_shunt", "en_low"):
            raise ValueError(f"unsupported variant {variant!r} for {candidate}")
        top = candidate
        core = CANDIDATE_CORES[candidate]
        if variant == "open_shunt":
            if core.count(SHUNT_LINE) != 1:
                raise ValueError(f"{candidate} core does not contain exactly one output shunt instance")
            core = [line for line in core if line != SHUNT_LINE]
    soft = " vsoft" if variant == "soft_start" else ""
    dut = core + [f"xdut vdd 0 en out pgood{soft} {top}"]
    pairs = TerminalPairs.of(design, "\n".join(extra + dut), reverse_pnp=True,
                             measure_poly=measure_poly, measure_wells=measure_wells)
    vdd = f"{point.vin:g}"
    if variant == "en_low":
        stimulus = [f"vinput vdd 0 {vdd}", "ven en 0 0", "iload out 0 0"]
    else:
        on, off = timeline["en_edge_s"]
        start, stop = timeline["load_on_s"], timeline["load_off_s"]
        stimulus = [f"vinput vdd 0 {vdd}",
                    f"ven en 0 pwl(0 0 {on:g} 0 {off:g} {vdd})",
                    (f"iload out 0 pwl(0 0 {start:g} 0 {start + LOAD_EDGE_S:g} 10m "
                     f"{stop:g} 10m {stop + LOAD_EDGE_S:g} 0)")]
        if variant == "soft_start":
            stimulus.append("bsoft vsoft 0 v='min(max(time-100n,0),1u)/1u*v(xdut.xcore.vr)'")
    saved = sorted(set(pairs.nodes) | {"en", "vdd", "out", "pgood"} | set(internal_nodes(candidate).values()))
    required, optional = ["end_time"], []
    commands = [".control", "set num_threads=1", *voltage_precision(waveform_voltages, closed_windows),
                "save " + " ".join([f"v({n})" for n in saved] + ["i(vinput)"]),
                f"tran 0.2n {timeline['tstop_s']:g} 0 0.2n",
                "let end_time = vecmax(time)", "print end_time"]

    def meas(name, rest, opt=False):
        commands.append(f"meas tran {name} {rest}")
        (optional if opt else required).append(name)

    def extreme(name, op, node, start, stop):
        voltage_extremum(commands, required, name, op, node, start, stop, waveform=waveform_voltages,
                         closed=closed_windows)

    tstop = timeline["tstop_s"]
    idle_lo, idle_hi = timeline["idle_window_s"]
    extreme("idle_min", "MIN", "out", f"{idle_lo:g}", f"{idle_hi:g}")
    extreme("idle_max", "MAX", "out", f"{idle_lo:g}", f"{idle_hi:g}")
    extreme("idle_pgood_min", "MIN", "pgood", f"{idle_lo:g}", f"{idle_hi:g}")
    extreme("pgood_high", "MAX", "pgood", "0", f"{tstop:g}")
    meas("ref_v", f"AVG v({internal_nodes(candidate)['ref']}) from={idle_lo:g} to={idle_hi:g}")
    if variant == "en_low":
        meas("standby_input_a", f"AVG i(vinput) from={(idle_lo + idle_hi) / 2:g} to={idle_hi:g}")
    else:
        load_on, load_off = timeline["load_on_s"], timeline["load_off_s"]
        settle_lo, settle_hi = timeline["settle_window_s"]
        meas("t_en_half", f"WHEN v(en)={point.vin / 2:g} RISE=1")
        meas("t_rise_first", "WHEN v(out)=4.5 RISE=1", True)
        meas("t_rise_last", "WHEN v(out)=4.5 RISE=LAST", True)
        meas("t_fall_last", "WHEN v(out)=4.5 FALL=LAST", True)
        meas("t_above_5v5", "WHEN v(out)=5.5 RISE=1", True)
        # S4 needs continuous coverage from the latest permissible entry to load.
        en_half = sum(timeline["en_edge_s"]) / 2
        latest_entry = min(en_half + STARTUP_MAX_S, load_on - ZERO_LOAD_HOLD_MIN_S)
        if measure_discharge:
            if waveform_voltages:
                # EN's PWL breakpoint forces a transient sample at this instant.
                commands.extend([f"let wake_pre_en = v(out)[[{on:.15g}]]", "print wake_pre_en"])
                required.append("wake_pre_en")
            else:
                meas("wake_pre_en", f"FIND v(out) AT={on:.15g}")
        if measure_wake_hold and latest_entry >= en_half:
            if not measure_discharge:  # Original midpoint-only probe for hash-checked replay.
                meas("wake_at_en", f"FIND v(out) AT={en_half:.15g}")
            extreme("wake_min", "MIN", "out", f"{latest_entry:.15g}", f"{load_on:.15g}")
            extreme("wake_max", "MAX", "out", f"{latest_entry:.15g}", f"{load_on:.15g}")
            deadline = en_half + STARTUP_MAX_S
            if measure_discharge and latest_entry < deadline < load_on:
                extreme("wake_deadline_min", "MIN", "out", f"{deadline:.15g}", f"{load_on:.15g}")
                extreme("wake_deadline_max", "MAX", "out", f"{deadline:.15g}", f"{load_on:.15g}")
        meas("t_pgood", f"WHEN v(pgood)={PGOOD_LOGIC_V:g} RISE=1", True)
        meas("vout_at_pgood", f"FIND v(out) WHEN v(pgood)={PGOOD_LOGIC_V:g} RISE=1", True)
        meas("idle_input_a", f"AVG i(vinput) from={(idle_lo + idle_hi) / 2:g} to={idle_hi:g}")
        extreme("all_max", "MAX", "out", "0", f"{tstop:g}")
        extreme("hold_min", "MIN", "out", f"{load_on + LOAD_EDGE_S:g}", f"{load_off:g}")
        extreme("hold_max", "MAX", "out", f"{load_on + LOAD_EDGE_S:g}", f"{load_off:g}")
        if measure_load_edges:
            pulse_end = min(load_off + LOAD_EDGE_S, tstop)
            extreme("pulse_min", "MIN", "out", f"{load_on:g}", f"{pulse_end:g}")
            extreme("pulse_max", "MAX", "out", f"{load_on:g}", f"{pulse_end:g}")
            if measure_pgood_edges:
                extreme("pulse_pgood_min", "MIN", "pgood", f"{load_on:g}", f"{pulse_end:g}")
        extreme("hold_pgood_min", "MIN", "pgood", f"{load_on + LOAD_EDGE_S:g}", f"{load_off:g}")
        extreme("settled_min", "MIN", "out", f"{settle_lo:g}", f"{settle_hi:g}")
        extreme("settled_max", "MAX", "out", f"{settle_lo:g}", f"{settle_hi:g}")
        if closed_windows and waveform_voltages:
            commands += ["let ripple_pp = settled_max - settled_min", "print ripple_pp"]
            required.append("ripple_pp")
        else:
            meas("ripple_pp", f"PP v(out) from={settle_lo:g} to={settle_hi:g}")
        meas("loaded_input_a", f"AVG i(vinput) from={settle_lo:g} to={settle_hi:g}")
        nodes = internal_nodes(candidate)
        for name in ("clka", "clkb"):
            meas("twenty_" + name, f"TRIG v({nodes[name]}) VAL=1.3 RISE=2 TD={settle_lo:g} "
                 f"TARG v({nodes[name]}) VAL=1.3 RISE=22 TD={settle_lo:g}", True)
        if "release_window_s" in timeline:
            lo, hi = timeline["release_window_s"]
            extreme("release_min", "MIN", "out", f"{lo:g}", f"{hi:g}")
            extreme("release_max", "MAX", "out", f"{lo:g}", f"{hi:g}")
            lo, hi = timeline["post_window_s"]
            extreme("post_min", "MIN", "out", f"{lo:g}", f"{hi:g}")
            extreme("post_max", "MAX", "out", f"{lo:g}", f"{hi:g}")
            meas("post_input_a", f"AVG i(vinput) from={(lo + hi) / 2:g} to={hi:g}")
        s5_start, s5_end = s5_window(timeline)
        if measure_s5 and s5_start < s5_end:
            if waveform_s5:
                # meas PP rounds its result on ngspice 45.2. Use the transient samples
                # and print the difference at the deck's numdgt precision.
                if closed_windows and waveform_voltages:
                    commands += closed_window("s5_window_v", "out", f"{s5_start:.15g}", f"{s5_end:.15g}")
                else:
                    commands.append(f"let s5_window_v = v(out)[[{s5_start:.15g},{s5_end:.15g}]]")
                commands += ["let s5_wave_pp = vecmax(s5_window_v) - vecmin(s5_window_v)",
                             "print s5_wave_pp"]
                required.append("s5_wave_pp")
            else:  # Reconstruct the earlier direct probe for hash-checked log replay.
                commands.append("set measureprec=12")
                meas("s5_pp", f"PP v(out) from={s5_start:.15g} to={s5_end:.15g}")
    commands += pairs.lines + ["quit", ".endc", ".end", ""]
    required += sorted(pairs.keys)
    deck = "\n".join([*header(candidate, point, variant), *extra, *dut, *stimulus, *commands])
    return deck, pairs, required, optional


# --------------------------------------------------------------- stress screen


def stress(pairs, result, vin):
    """Remove the printed extrema from ``result`` and score them against the S6 bounds."""
    scored = score_stress(pairs, result, S6, families=("03v3", "06v0"), dc_rails={"0": 0.0, "vdd": vin},
                          refinement_margin_v=S6_REFINEMENT_MARGIN_V)
    return {**scored, **{k: list(scored[k]) for k in ("max_mim_v", "max_pnp_eb_v", "max_pnp_be_v")}}


# -------------------------------------------------------------------- results


def preload_floor_crossing(m, load_on):
    """Report a measured pre-load floor crossing. A touch can also trigger RISE."""
    first, last, fall = m["t_rise_first"], m["t_rise_last"], m["t_fall_last"]
    if first is None:
        return None
    if last is not None and last < load_on:
        return last
    if first < load_on and (fall is None or fall >= load_on):
        return first
    return None


def loaded_band(m, timeline, *, rounded=True):
    """Grade S2 from the start of load application through the end of release."""
    start, end = timeline["load_on_s"], timeline["load_off_s"] + LOAD_EDGE_S
    if "pulse_min" in m:
        band = in_band(m["pulse_min"], m["pulse_max"], *BAND, rounded=rounded)
        return band if m["end_time"] >= end or band is False else None

    # A strict flat-top excursion also violates the edge-inclusive window.
    # RISE and FALL can both trigger on a touch, including opposite ends of
    # a plateau at the limit. Such events alone cannot establish a violation.
    flat_top = in_band(m["hold_min"], m["hold_max"], *BAND, rounded=rounded)
    if flat_top is not True:
        return flat_top
    last_rise, last_fall = m["t_rise_last"], m["t_fall_last"]
    first_over = m["t_above_5v5"]
    if m["end_time"] < end:
        return None

    # A last rise before load and a later, strictly above-floor sample prove
    # there was no intervening dip. A missing optional crossing alone proves nothing.
    post = timeline.get("post_window_s")
    above_after = post is not None and post[0] >= end and m.get("post_max", -math.inf) > BAND[0]
    no_later_rise = last_rise is not None and last_rise < start and above_after
    no_later_fall = (last_fall is not None and last_fall < start
                     and timeline["idle_window_s"][1] == start and m["idle_min"] > BAND[0])
    below_before = timeline["idle_window_s"][1] <= start and m["idle_min"] < BAND[1]
    upper_ok = at_most(m["all_max"], BAND[1], rounded=rounded) or (below_before and first_over is not None and first_over > end)
    return True if (no_later_rise or no_later_fall) and upper_ok else None


def s5_ripple_pp(m, timeline):
    """Peak-to-peak VOUT over the final 2 µs of the flat top, or all of a shorter one."""
    start, end = s5_window(timeline)
    if m["end_time"] < end or start >= end:
        return None
    if "s5_wave_pp" in m:
        return m["s5_wave_pp"]
    if "s5_pp" in m:
        return m["s5_pp"] if m["s5_pp"] != RIPPLE_MAX_V else None
    settle_lo, settle_hi = timeline["settle_window_s"]
    if math.isclose(settle_lo, start, rel_tol=0, abs_tol=1e-15) and settle_hi == end:
        return m["ripple_pp"] if m["ripple_pp"] != RIPPLE_MAX_V else None
    if start != timeline["load_on_s"] + LOAD_EDGE_S:
        return None

    # Older short decks printed hold extrema to six significant digits. Each
    # can be off by half its last place, including zeros lost by float parsing.
    hi, lo = (Decimal(str(m[k])) for k in ("hold_max", "hold_min"))
    span = hi - lo
    error = sum(Decimal(1).scaleb(v.adjusted() - 5) for v in (hi, lo) if v) / 2
    if span - error <= Decimal(str(RIPPLE_MAX_V)) < span + error:
        return None
    return float(span)


def ripple_grade(ripple, m, timeline, *, rounded):
    if ripple is None:
        return None
    grade = at_most(ripple, RIPPLE_MAX_V, rounded=rounded)
    if grade is not True or not rounded or s5_window(timeline)[0] == timeline["load_on_s"] + LOAD_EDGE_S:
        return grade
    # Archived PP may omit the interpolated start of a settled window.
    # The complete flat top, bounded by the two load breakpoints, contains it.
    hi, lo = (Decimal(str(m[k])) for k in ("hold_max", "hold_min"))
    upper = hi - lo + half_ulp(hi) + half_ulp(lo)
    return True if upper <= Decimal(str(RIPPLE_MAX_V)) else None


def wake_hold(m, timeline, dwell_start, *, rounded=True):
    """Grade time to sustained entry into the inclusive band on a discharged start."""
    load = timeline["load_on_s"]
    en = m["t_en_half"]
    residual = m.get("wake_pre_en")
    if (residual is None or m["end_time"] < load
            or not at_most(abs(residual), DISCHARGED_MAX_V, rounded=rounded)):
        return None
    deadline = en + STARTUP_MAX_S
    if load >= deadline and m["all_max"] < BAND[0]:
        return False
    if load < en + ZERO_LOAD_HOLD_MIN_S:
        return None
    start = min(deadline, load - ZERO_LOAD_HOLD_MIN_S)
    if "wake_min" in m:
        band = in_band(m["wake_min"], m["wake_max"], *BAND, rounded=rounded)
        if band is True and not rounded:
            return True
        # An early load can cut short the observation of a timely recovery.
        # Only a strict excursion at or after the deadline proves failure.
        if start == deadline and band is not True:
            return band
        if "wake_deadline_min" in m:
            after = in_band(m["wake_deadline_min"], m["wake_deadline_max"], *BAND, rounded=rounded)
            if after is False:
                return False
        if band is not True:
            return None
        # An archived sample slice can miss the wake deadline between saved
        # samples. Seek independent bounds in the older probes below.

    # Archived extrema/crossings can bound the hold, given measured discharge.
    idle_start, idle_end = timeline["idle_window_s"]
    idle_ok = in_band(m["idle_min"], m["idle_max"], *BAND, rounded=rounded)
    first = m["t_rise_first"]
    if deadline <= idle_start and idle_end <= load and idle_ok is False:
        return False
    if idle_start < start and idle_end >= load and idle_ok and first is not None and first >= en:
        return True
    if (dwell_start is not None and dwell_start <= en + STARTUP_MAX_S
            and load >= dwell_start + ZERO_LOAD_HOLD_MIN_S):
        return True
    return None


def derive(record, timeline):
    """Band entry, hold, efficiency, PGOOD threshold and the pass/fail checks."""
    m, out = record["measurements"], {}
    rounded = not record.get("waveform_voltages", False)
    rounded_trip = not record.get("precise_trip_voltages", False)
    point = Point.parse(record["point"])
    if "vout_pgood_rise" in m:
        rise, fall = m["vout_pgood_rise"], m["vout_pgood_fall"]
        up, down = Decimal(str(rise)), Decimal(str(fall))
        separation = up - down
        error = half_ulp(up) + half_ulp(down) if rounded_trip else 0
        return {"pgood_rise_v": rise, "pgood_fall_v": fall, "ref_v": m["ref_v"],
                "divider_ratio": (rise + fall) / 2 / m["ref_v"],
                "pgood_trip_separation_v": float(separation),
                "pgood_trip_status": PGOOD_TRIP_STATUS,
                "checks": {"pgood_rising_threshold": in_band(rise, rise, *PGOOD_RISE_V, rounded=rounded_trip),
                           "pgood_falling_threshold": in_band(fall, fall, *PGOOD_FALL_V, rounded=rounded_trip),
                           "pgood_min_separation": above_floor(separation, Decimal(str(PGOOD_MIN_SEPARATION_V)), error),
                           # The deck records only the first rise and fall at one ramp rate.
                           "pgood_single_rise_and_fall": None, "pgood_ramp_rate_converged": None}}
    if "standby_input_a" in m:
        return {"idle_power_w": point.vin * m["standby_input_a"]}
    load_on = timeline["load_on_s"]
    entry = preload_floor_crossing(m, load_on)
    out["band_entry_us"] = None if entry is None else (entry - m["t_en_half"]) * 1e6
    # A later above-floor sample after the last rise rules out an intervening
    # dip. The dwell from that rise is a lower bound if it was a touch.
    over = m["t_above_5v5"]
    upper_ok = at_most(m["all_max"], BAND[1], rounded=rounded) or (over is not None and over >= load_on)
    dwell_start = None
    if (entry is not None and entry == m["t_rise_last"] and entry >= m["t_en_half"]
            and m["hold_max"] > BAND[0] and upper_ok):
        dwell_start = entry
    out["preload_in_band_us"] = (load_on - dwell_start) * 1e6 if dwell_start is not None else None
    out["flat_top_us"] = (timeline["load_off_s"] - (load_on + LOAD_EDGE_S)) * 1e6
    ripple = s5_ripple_pp(m, timeline)
    out["s5_ripple_pp_v"] = ripple
    # The soft-start control feeds the drivers from a bench source, so its
    # VIN current is not the design's input power.
    on_bench_rail = record["variant"] == "soft_start"
    out["idle_power_w"] = None if on_bench_rail else point.vin * m["idle_input_a"]
    power_in = 0 if on_bench_rail else point.vin * m["loaded_input_a"]
    out["eta_pct"] = 100 * LOAD_A * (m["settled_min"] + m["settled_max"]) / 2 / power_in if power_in > 0 else None
    periods = [m[k] for k in ("twenty_clka", "twenty_clkb") if m.get(k)]
    out["fclk_mhz"] = 20 / max(periods) / 1e6 if periods else None
    first_assertion = m["vout_at_pgood"]
    out["pgood_threshold_v"] = first_assertion
    flat_top_in_band = in_band(m["hold_min"], m["hold_max"], *BAND, rounded=rounded)
    flat_top_pgood = at_least(m["hold_pgood_min"], PGOOD_LOGIC_V, rounded=rounded) if flat_top_in_band else None
    # The load is applied at a fixed time. A low during an in-band portion
    # disproves readiness. Even a high through both edges lacks the interval
    # from host qualification to the scheduled load edge.
    edge_window_failed = ("pulse_pgood_min" in m and m["pulse_pgood_min"] < PGOOD_LOGIC_V
                          and in_band(m["pulse_min"], m["pulse_max"], *BAND, rounded=rounded))
    checks = {
        "s4_entry_and_hold": wake_hold(m, timeline, dwell_start, rounded=rounded),
        "s2_loaded_band": loaded_band(m, timeline, rounded=rounded),
        "s5_ripple": ripple_grade(ripple, m, timeline, rounded=rounded),
        "pgood_low_until_4v5": pgood_low_until(m, BAND[0], PGOOD_LOGIC_V,
                                            rounded=rounded, rounded_trip=rounded_trip),
        "pgood_high_during_in_band_flat_top": flat_top_pgood,
        "pgood_high_during_in_band_load": False if flat_top_pgood is False or edge_window_failed else None,
    }
    if "release_max" in m:
        measured_peak = max(m["release_max"], m["post_max"])
        # The original probe started 1 ns late. Its whole-run maximum bounds
        # the missing edge, but cannot place an overshoot on that edge.
        window = record.get("release_window_s")
        covers_release = (window is not None and window[0] <= timeline["load_off_s"]
                          and window[1] >= timeline["post_window_s"][0]
                          and timeline["post_window_s"][1] >= timeline["tstop_s"])
        upper = measured_peak if covers_release else m["all_max"]
        out["release_peak_bounds_v"] = [measured_peak, upper]
        # A single run cannot place a peak within the solver tolerance term of
        # the ceiling on either side, so S8 stays open there.
        peak_grade = below_ceiling_with_tolerance(measured_peak, BAND[1], rounded=rounded)
        if peak_grade is False:
            checks["s8_release"] = False
        else:
            checks["s8_release"] = (True if peak_grade is True
                                    and below_ceiling_with_tolerance(upper, BAND[1], rounded=rounded) is True
                                    else None)
    out["checks"] = checks
    pending = record.get("unrefined_peaks")

    def decisive(peak):
        if peak not in (pending or ()):
            return True
        limit = Decimal(str(peak["bound_v"]))
        resolution = Decimal("1e-6") + Decimal("1e-3") * limit
        # The signed PNP zero screen awaits refinement throughout the 50 mV window.
        return limit > 0 and Decimal(str(peak["value_v"])) - limit > resolution

    if any(decisive(peak) for peak in record["exceedances"]):
        out["s6_pass"] = False
    else:
        groups = [record.get("poly_substrate"), record.get("well_substrate")]
        complete = all(group is not None and all(not g["missing"] for g in group.values()) for group in groups)
        out["s6_pass"] = True if complete and pending == [] else None
    return out


def make_record(unit_id, point, measurements, pairs, timeline, deck_sha256=None, *,
                waveform_voltages=False, precise_trip_voltages=False):
    candidate, sentinel, variant = parse_unit(unit_id)
    record = {"id": unit_id, "candidate": candidate, "sentinel": sentinel, "variant": variant,
              "point": point.key(), "deck_sha256": deck_sha256,
              "measurements": measurements, **stress(pairs, measurements, point.vin)}
    if waveform_voltages:
        record["waveform_voltages"] = True
    if precise_trip_voltages:
        record["precise_trip_voltages"] = True
    if "release_max" in measurements:
        record["release_window_s"] = list(timeline["release_window_s"])
    record["derived"] = derive(record, timeline)
    return record


def _max_metric(records, family, names):
    values = [row["mos_v"][family][name][0] for row in records
              for name in names if name in row["mos_v"][family]]
    return max(values) if values else None


def summarize(records):
    """Key figures the selection record quotes."""
    summary = {}

    def rows(candidate, variant="shunt"):
        return [r for r in records if r["candidate"] == candidate and r["variant"] == variant]

    for candidate in CANDIDATES:
        shunt = rows(candidate)
        if not shunt:
            continue
        forward = [v for v in (_max_metric(shunt, family, FORWARD_METRICS) for family in ("03v3", "06v0"))
                   if v is not None]
        summary[candidate] = {
            "sentinels": len(shunt),
            "loaded_min_v": min(r["measurements"]["settled_min"] for r in shunt),
            "loaded_max_v": max(r["measurements"]["settled_max"] for r in shunt),
            "hold_min_v": min(r["measurements"]["hold_min"] for r in shunt),
            "ripple_max_v": max(r["measurements"]["ripple_pp"] for r in shunt),
            "release_peak_v": max((r["measurements"]["release_max"] for r in shunt
                                   if "release_max" in r["measurements"]), default=None),
            "release_peak_upper_v": max((r["derived"]["release_peak_bounds_v"][1] for r in shunt
                                         if "release_peak_bounds_v" in r["derived"]), default=None),
            "band_entry_max_us": max((r["derived"]["band_entry_us"] for r in shunt
                                      if r["derived"]["band_entry_us"] is not None), default=None),
            "s6_exceedances": sum(len(r["exceedances"]) for r in shunt),
            "thin_oxide_max_v": _max_metric(shunt, "03v3", [t for t, _, _ in TERMINALS]),
            "thick_oxide_max_v": _max_metric(shunt, "06v0", [t for t, _, _ in TERMINALS]),
            "forward_junction_max_v": max(forward),
            "s2_pass_sentinels": sum(r["derived"]["checks"]["s2_loaded_band"] is True for r in shunt),
            "s2_pass_from_archived_bounds": sum(r["derived"]["checks"]["s2_loaded_band"] is True
                                                and "pulse_min" not in r["measurements"] for r in shunt),
            "s2_unknown_sentinels": sum(r["derived"]["checks"]["s2_loaded_band"] is None for r in shunt),
            "s8_release_pass_sentinels": sum(r["derived"]["checks"].get("s8_release") is True for r in shunt),
        }
    open_rows = [r for r in records if r["variant"] == "open_shunt"]
    if open_rows:
        summary["open_shunt_vout_max_v"] = {r["id"]: r["measurements"]["all_max"] for r in open_rows}
    selected = rows("cross_coupled")
    if selected:
        nominal = next(r for r in selected if r["sentinel"] == "nominal")
        thresholds = [r["derived"]["pgood_threshold_v"] for r in selected if r["derived"]["pgood_threshold_v"]]
        clocks = [r["derived"]["fclk_mhz"] for r in selected if r["derived"]["fclk_mhz"]]
        summary["selected"] = {
            "eta_nominal_pct": nominal["derived"]["eta_pct"],
            "idle_power_nominal_w": nominal["derived"]["idle_power_w"],
            "pgood_threshold_v": [min(thresholds), max(thresholds)] if thresholds else None,
            "fclk_mhz": [min(clocks), max(clocks)] if clocks else None,
        }
        standby = rows("cross_coupled", "en_low")
        if standby:
            summary["selected"]["standby_power_nominal_w"] = standby[0]["derived"]["idle_power_w"]
        soft = rows("cross_coupled", "soft_start")
        if soft:
            summary["soft_start"] = {
                "band_entry_us": soft[0]["derived"]["band_entry_us"],
                "loaded_min_v": soft[0]["measurements"]["settled_min"],
                "s4_entry_and_hold": soft[0]["derived"]["checks"]["s4_entry_and_hold"],
                "forward_junction_max_v": max(v for v in (
                    _max_metric(soft, family, FORWARD_METRICS) for family in ("03v3", "06v0")) if v is not None),
            }
    dc = rows("pgood_dc", "dc")
    if dc:
        summary["pgood_dc"] = {
            "rise_v": [min(r["derived"]["pgood_rise_v"] for r in dc), max(r["derived"]["pgood_rise_v"] for r in dc)],
            "fall_v": [min(r["derived"]["pgood_fall_v"] for r in dc), max(r["derived"]["pgood_fall_v"] for r in dc)],
            "ref_v": [min(r["derived"]["ref_v"] for r in dc), max(r["derived"]["ref_v"] for r in dc)],
        }
    return summary


def baseline_figures():
    """Committed cross-coupled baseline (unmodified regulators) at the sentinels."""
    rows = {}
    for name in ("pvt", "mim-cross"):
        for row in json.loads((SIM / f"active-regulation/records/{name}.json").read_text(),
                              object_pairs_hook=no_duplicate_keys)["records"]:
            rows[row["point"]] = row
    figures = {}
    for sentinel, values in SENTINELS.items():
        key = Point(*values).key()
        if key not in rows:
            continue
        m = rows[key]["measurements"]
        figures[sentinel] = {
            "point": key, "ramp_and_hold_min_v": m["ramp_out_min"], "hold_min_v": m["load_out_min"],
            "hold_max_v": m["load_out_max"], "release_100ns_peak_v": m["release_out_max"],
            "thin_oxide_max_v": max(v[0] for v in rows[key]["mos_v"]["03v3"].values()),
            "forward_db_max_v": rows[key]["mos_v"]["06v0"]["db_forward"][0],
        }
    return figures


# ------------------------------------------------------------------- commands


def render(destination, only=None, timeline=None):
    destination = Path(destination)
    (destination / "decks").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(DESIGN_NETLIST, destination / "decks" / DESIGN_NETLIST.name)
    decks = []
    for unit, candidate, sentinel, variant in unit_ids():
        if only and unit not in only:
            continue
        deck, *_ = build_deck(candidate, Point(*SENTINELS[sentinel]), variant, timeline)
        decks.append({"id": unit, "text": deck, "inputs": [f"decks/{DESIGN_NETLIST.name}"],
                      "outputs": [], "timeout_s": 3000})
    return render_deck_request(destination, decks, model_sha=MODEL_SHA, timeout_s=3000, job_timeout_s=3400,
                               max_concurrent_jobs=3)


def record_from_log(unit_id, log, timeline=None, *, deck_sha256):
    """Bind the measurement windows and terminal-pair indices to the as-run deck."""
    candidate, sentinel, variant = parse_unit(unit_id)
    point = Point(*SENTINELS[sentinel])
    timeline = timeline or (PGOOD_TIMELINE if candidate == "pgood_dc" else FULL_TIMELINE)
    deck, pairs, required, optional = build_deck(candidate, point, variant, timeline)
    waveform_voltages = hashlib.sha256(deck.encode()).hexdigest() == deck_sha256
    if not waveform_voltages:
        # Replay the original measurement layout only when the submitted hash proves it.
        # Walk back through the probes in reverse order of introduction.
        disabled = {}
        for probe in ("closed_windows", "waveform_voltages", "waveform_s5", "measure_s5", "measure_pgood_edges",
                      "measure_discharge", "measure_wake_hold", "measure_load_edges", "measure_wells", "measure_poly"):
            disabled[probe] = False
            if probe == "measure_wells" and timeline == FULL_TIMELINE:
                timeline = ARCHIVED_TIMELINE
            deck, pairs, required, optional = build_deck(candidate, point, variant, timeline, **disabled)
            if hashlib.sha256(deck.encode()).hexdigest() == deck_sha256:
                break
        else:
            raise ValueError(f"{unit_id}: deck_sha256 differs from rendered deck")
    measurements = read_measurements(log, set(required), set(optional))
    if "vout_at_pgood" in measurements:
        measurements["pgood_initial"] = initial_pgood(log)
    for key in CURRENT_KEYS:  # positive = current delivered by the VIN source
        if key in measurements:
            measurements[key] = -measurements[key]
    if not math.isclose(measurements["end_time"], timeline["tstop_s"], abs_tol=1e-15):
        raise ValueError(f"{unit_id}: incomplete transient, end_time {measurements['end_time']}")
    trips = ("vout_pgood_rise", "vout_pgood_fall") if candidate == "pgood_dc" else ("vout_at_pgood",)
    return make_record(unit_id, point, measurements, pairs, timeline, deck_sha256,
                       waveform_voltages=waveform_voltages,
                       precise_trip_voltages=waveform_voltages and all(precise_find_output(log, k) for k in trips))


def run_unit(unit_id, timeline=None):
    """Run one deck locally: a probe, never the matrix. Returns (record, log)."""
    if unit_id not in {u for u, *_ in unit_ids()}:
        raise ValueError(f"unknown unit {unit_id}")
    candidate, sentinel, variant = parse_unit(unit_id)
    point = Point(*SENTINELS[sentinel])
    deck, *_ = build_deck(candidate, point, variant, timeline)
    install = verify_pdk(MODEL_SHA)
    env = dict(os.environ, PDK_ROOT=str(install.path.parent))
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copyfile(DESIGN_NETLIST, Path(tmp) / "charge_pump.spice")
        log = run_spice(deck, Path(tmp), "ngspice", label=f"probe {unit_id}", env=env)
    return record_from_log(unit_id, log, timeline, deck_sha256=hashlib.sha256(deck.encode()).hexdigest()), log


def collect(run_dir=None):
    base = Path(run_dir) if run_dir is not None else None
    report = load_deck_report(base) if base is not None else {}
    fresh = {unit["id"]: unit for unit in report.get("units", [])}
    expected = [uid for uid, *_ in unit_ids()]
    if len(fresh) != len(report.get("units", [])) or fresh.keys() - set(expected):
        raise ValueError("unexpected or duplicate comparison unit in the fleet report")
    if fresh:
        verify_reported_pdk(report, MODEL_SHA, revision=PDK_REV, variant=PDK_VARIANT)
    netlist_hash = digest(DESIGN_NETLIST)
    prior_environment, prior_rows = None, {}
    if set(fresh) != set(expected):
        # Regrade from the as-run record even if the regraded file is absent.
        prior = json.loads((LOGS.parent / "comparison.json").read_text(), object_pairs_hook=no_duplicate_keys)
        if prior["inputs"]["design_netlist_sha256"] != netlist_hash:
            raise ValueError("archived comparison used a different design netlist")
        prior_environment = prior["environment"]
        pdk = prior_environment["pdk"]
        if (prior["inputs"].get("model_sha256") != MODEL_SHA or pdk.get("model_sha256") != MODEL_SHA
                or pdk.get("revision") != PDK_REV or pdk.get("variant") != PDK_VARIANT):
            raise ValueError("archived PDK revision, variant or model hashes differ; a complete fleet run is required")
        prior_rows = {row["id"]: row for row in prior["records"]}
    records = []
    for uid in expected:
        if uid in fresh:
            unit = fresh[uid]
            log = read_unit_log(base, unit)
            key = load_unit_completion(base, unit)["key"]
            for field in ("inputs", "includes"):
                if key.get(field, {}).get("charge_pump.spice") != netlist_hash:
                    raise ValueError(f"{uid}: submitted {field} digest for charge_pump.spice differs from the design")
            engine = unit["engine_version"]
        else:
            unit = prior_rows[uid]
            with gzip.open(LOGS / f"{uid}.log.gz", "rb") as handle:
                log = handle.read()
            engine = unit["fleet_engine_version"]
        row = record_from_log(uid, log.decode(), deck_sha256=unit["deck_sha256"])
        row["log_sha256"] = hashlib.sha256(log).hexdigest()
        if row["deck_sha256"] != unit.get("deck_sha256"):
            raise ValueError(f"{uid}: deck_sha256 differs from rendered deck")
        if uid not in fresh and row["log_sha256"] != unit["log_sha256"]:
            raise ValueError(f"{uid}: archived log_sha256 differs from the original record")
        row["fleet_engine_version"] = engine
        records.append(row)
    environment = prior_environment
    if fresh:
        environment = fleet_environment(report, MODEL_SHA, pdk_revision=PDK_REV, variant=PDK_VARIANT,
                                        prior=prior_environment)
    release_windows = {tuple(r["release_window_s"]) for r in records if "release_window_s" in r}
    timeline = dict(FULL_TIMELINE)
    # Mixed-generation collections retain the authoritative window on each row.
    timeline["release_window_s"] = release_windows.pop() if len(release_windows) == 1 else None
    document = {
        "schema_version": 1,
        "description": "Dickson versus cross-coupled charge pumps at sentinel corners on the pinned GF180D models",
        "grading": "New decks include interpolated endpoints and all interior samples in each graded voltage window and print at round-trip precision. Archived readings whose rounding interval crosses a limit are inconclusive. "
                   "S4 requires a measured discharged reservoir before EN, sustained entry by the wake deadline and a full unloaded dwell. "
                   "Archived floor crossings can include touches. preload_in_band_us is a proven minimum "
                   "from a recorded crossing, and a null S4 grade means insufficient evidence. "
                   "The archived PGOOD minima cover the in-band flat top only. New decks also measure through both load edges. "
                   "A low during in-band load fails readiness. Otherwise readiness from qualification through pulse end "
                   "is unknown on this fixed-time bench. The first rising and falling trips "
                   "and their separation are compared provisionally with spec/0003-pgood.md. "
                   "Transition counts and convergence at halved ramp rates are unmeasured. "
                   "A null flat-top indication means the band or readiness was not established. "
                   "S5 uses the last 2 us of the flat top or the entire flat top if shorter. "
                   "New decks compute s5_wave_pp from the transient samples and retain ripple_pp for the settled window. "
                   "On replay, s5_ripple_pp_v is null if coverage is missing, a rounded PP equals the limit, "
                   "or rounded hold extrema straddle it. An archived settled-window span below the limit needs a bounding flat-top span for a pass. "
                   "S2 includes both load edges. Archived grades use the flat top, whole-run maximum and "
                   "crossings. A null grade means the pulse cannot be bounded. S6 reports every measured exceedance. "
                   "Dynamic peaks within 50 mV on either side of a limit await refinement, including decisive failures. An excess above a positive limit beyond the default solver voltage tolerance fails. The PNP zero screen awaits refinement within 50 mV of zero. A pass "
                   "requires complete terminal coverage and no dynamic peak awaiting timestep refinement. "
                   "The provisional PNP screen flags positive Vbase - Vemitter against zero. "
                   "Per-row release_window_s records the "
                   "actual probe window. An omitted release edge is bounded by the whole-run maximum. "
                   "A null S8 grade means the available extrema cannot locate the overshoot.",
        "spec": {"source": "PR #6 spec/0001-target-spec.md, sections 2 and 6",
                 "pgood_logic_v": PGOOD_LOGIC_V, "pgood_trip_status": PGOOD_TRIP_STATUS,
                 "pgood_rising_range_v": list(PGOOD_RISE_V), "pgood_falling_range_v": list(PGOOD_FALL_V),
                 "pgood_min_separation_v": PGOOD_MIN_SEPARATION_V,
                 "band_v": list(BAND), "ripple_max_v": RIPPLE_MAX_V, "startup_max_s": STARTUP_MAX_S,
                 "discharged_max_v": DISCHARGED_MAX_V, "zero_load_hold_min_s": ZERO_LOAD_HOLD_MIN_S, "s6_bounds_v": S6,
                 "s6_refinement_margin_v": S6_REFINEMENT_MARGIN_V},
        "environment": environment,
        "timeline": {k: (list(v) if isinstance(v, tuple) else v) for k, v in timeline.items()},
        "pgood_timeline": {k: (list(v) if isinstance(v, tuple) else v) for k, v in PGOOD_TIMELINE.items()},
        "load_ma": LOAD_A * 1e3, "step_ns": 0.2,
        "sentinels": {name: Point(*values).key() for name, values in SENTINELS.items()},
        "candidates": CANDIDATE_NOTES,
        "inputs": {"design_netlist_sha256": netlist_hash,
                   "compare_sha256": digest(Path(__file__).resolve()),
                   "voltage_grading_sha256": digest(SIM / "harness/voltage_grading.py"),
                   "terminal_stress_sha256": digest(SIM / "harness/terminal_stress.py"),
                   "model_sha256": environment["pdk"]["model_sha256"]},
        "baseline": baseline_figures(),
        "records": records,
        "summary": summarize(records),
    }
    # Fresh fleet runs already retain their raw logs. Publish their result
    # beside the run, so a retry cannot replace the historical evidence.
    output = RECORD if base is None else base / "comparison.json"
    with tempfile.TemporaryDirectory(dir=output.parent) as staging:
        staged = Path(staging) / output.name
        staged.write_text(json.dumps(document, indent=2, allow_nan=False) + "\n")
        staged.replace(output)
    return document


def key_figures(document):
    """Lines the selection record quotes verbatim; the test asserts each is present."""
    lines = []
    for candidate, figures in document["summary"].items():
        if candidate in ("open_shunt_vout_max_v", "selected", "soft_start", "pgood_dc"):
            continue
        for key in ("loaded_min_v", "loaded_max_v", "hold_min_v", "release_peak_v", "ripple_max_v",
                    "band_entry_max_us", "s6_exceedances", "thin_oxide_max_v", "thick_oxide_max_v",
                    "forward_junction_max_v", "s2_pass_sentinels", "s8_release_pass_sentinels"):
            value = figures[key]
            lines.append(f"{candidate}.{key} = {value:.5f}" if isinstance(value, float)
                         else f"{candidate}.{key} = {value}")
        for key in ("s2_pass_from_archived_bounds", "s2_unknown_sentinels"):
            if key in figures:
                lines.append(f"{candidate}.{key} = {figures[key]}")
        upper = figures.get("release_peak_upper_v")
        if upper is not None:
            lines.append(f"{candidate}.release_peak_upper_v = {upper:.5f}")
    return lines


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("render", "collect", "figures", "probe"))
    parser.add_argument("path", type=Path, nargs="?",
                        help="render: output directory; collect: the klt sim run directory")
    parser.add_argument("--unit", action="append", help="render/probe only these unit ids")
    widths = parser.add_mutually_exclusive_group()
    widths.add_argument("--short", action="store_true", help="probe: use the 1.999 us diagnostic flat top")
    widths.add_argument("--one-us", action="store_true", help="probe: apply a full 1 us flat top at 10 mA")
    args = parser.parse_args(argv)
    if args.command == "render":
        request = render(args.path, args.unit)
        print(f"{len(request['decks'])} decks in {Path(args.path) / 'decks'}")
    elif args.command == "collect":
        document = collect(args.path)
        output = RECORD if args.path is None else args.path / "comparison.json"
        print(f"{len(document['records'])} records -> {output}")
    elif args.command == "figures":
        source = args.path or RECORD
        print("\n".join(key_figures(json.loads(source.read_text(), object_pairs_hook=no_duplicate_keys))))
    else:
        if not args.unit:
            parser.error("probe needs --unit UNIT_ID")
        timeline = ONE_US_TIMELINE if args.one_us else SHORT_TIMELINE if args.short else None
        record, _ = run_unit(args.unit[0], timeline)
        print(json.dumps(record, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
