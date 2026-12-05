"""The high-voltage charge-pump variant (design/charge_pump_hv.spice) at the sentinel corners.

The variant (issue #147, design/topology-selection-hv.md) is a three-stage
cascade of cross-coupled doublers: the 5 V core feeding two all-PMOS stages
on ``pfet_10v0_asym``, with a shunt on the intermediate node and a second one
on the output. This screen measures it the way sim/topology-compare screens
the 5 V design, against the bounds that apply to its device classes:

- the load line: VOUT under four loads (0.1, 0.25, 0.5 and 1.0 mA) at the
  five sentinel corners, with the 1 ns edges and the 1 ns release, so every
  output figure is a loaded figure at a stated corner;
- the start-up into a discharged load (the same decks: the reservoir starts
  at 0 V) and the entry time into the band;
- the output clamp: a negative control with the output shunt removed at
  ``release`` and ``high_cold`` (the chain's unregulated headroom);
- forced-VOUT ramps for the PGOOD thresholds and output shunt feedback and sink current;
- the EN-low state at all five corners, including cold-start standby and discharge from a charged output;
- the signed extrema of all six MOS terminal pairs on every instance, every
  MIM plate, both PNP polarities and every PMOS well to substrate.

Bounds: 3.3 V devices 3.63 V; 6 V devices 6.0 V and MIM plates 6.0 V (the
unconfirmed name-plates of sim/README.md); the 10 V asymmetric-drain devices
10.0 V drain-to-source/body and 6.0 V on every gate pair and on the well (the
core gate oxide is 14.0 / 15.7 nm, the 6 V class); forward body junction
0.30 V. The 10 V figures are name-plates too: the PDK carries no numeric
rating for these devices, and this screen reports them as such.

The matrix is rendered with ``render`` and executed as a ``klt sim`` deck
list on the batch fleet, never as a local loop:

    python3 sim/hv-variant/compare.py render /tmp/pump-hv
    klt sim /tmp/pump-hv/request.json --backend batch \\
        --wait-for-capacity 600 --max-units-per-job 4 \\
        -o /tmp/pump-hv/run --report-out /tmp/pump-hv/run/report.json
    python3 sim/hv-variant/compare.py collect /tmp/pump-hv/run

One unit may run locally as a probe (``probe --unit UNIT_ID [--short]``).
"""

from __future__ import annotations

import argparse
import fcntl
import gzip
import hashlib
import json
import math
import os
import re
import runpy
import shutil
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM = HERE.parent
ROOT = SIM.parent
sys.path.insert(0, str(SIM))
sys.path.insert(0, str(ROOT / "design"))
from harness.ngspice_screen import (
    FLEET_MODELS,
    MODEL_SHA,
    PDK_VARIANT,
    SENTINELS,
    Point,
    archive_unit_log,
    corner_header,
    digest,
    fleet_environment,
    load_deck_report,
    pdk_pin,
    read_measurements,
    render_deck_request,
    run_spice,
    verify_pdk,
)
from harness.voltage_grading import (
    at_least, at_most, both_grades, in_band, initial_pgood, pgood_low_until, precise_find_output,
    voltage_extremum, voltage_precision,
)
from harness.strict_json import no_duplicate_keys
from harness.terminal_stress import TERMINALS, TerminalPairs, mos_peaks, nonnegative_mos_peaks

DESIGN_NETLIST = ROOT / "design" / "charge_pump_hv.spice"
RECORD = HERE / "records" / "hv-variant.json"
LOGS = HERE / "records" / "logs"
PDK_REV = pdk_pin().removeprefix("open_pdks ")
HV_MODELS = "smbb000149.ngspice"
#: The 10 V device models live in their own PDK file; this is its pinned hash.
HV_MODEL_SHA = {HV_MODELS: "8a8d44d5f13d4a097e86fab598e97e82bb726af1cc01eb6d500739766dfd9363"}

import generate_netlist  # after sys.path

HV = generate_netlist.HV
TARGET_V = float(HV["target_v"])
#: Proposed HV2 acceptance band at the sizing load, independent of divider tuning.
BAND = (8.0, 9.0)
#: The ceiling anywhere in the transient (the proposed HV3 bound); the 1 ns
#: release peak is scored against it, as the 5 V S8 row is. The access
#: device's own rating is gf180-antifuse#637's to state.
CEILING_V = 9.5
LOADS_A = (0.1e-3, 0.25e-3, 0.5e-3, 1.0e-3)
#: The band is checked at a quarter of the demo's estimated 1 mA ballast current
#: ("well under 1 mA"); the whole load line is reported beside it.
SIZING_LOAD_A = 0.25e-3
STARTUP_MAX_S = 10e-6
OFF_MAX_V = 0.1
FORWARD_METRICS = ("db_forward", "sb_forward")
FAMILIES = ("03v3", "06v0", "10v0_asym")
#: Bound per device family for the reverse terminal pairs, MIM plates, PNP
#: and wells. The 10 V drain bound and every gate bound are name-plates.
S6 = {"03v3": 3.63, "06v0": 6.0, "10v0_asym_drain": 10.0, "10v0_asym_gate": 6.0,
      "forward": 0.30, "mim": 6.0, "pnp_reverse": 3.63}
WELL_BOUND = {"03v3": 3.63, "06v0": 6.0, "10v0_asym": 10.0}
WAVEFORM_PROBE_MARKER = "HV waveform voltage probes"
CLOSED_WINDOW_MARKER = "HV closed voltage windows at round-trip precision"
CURRENT_KEYS = ("idle_input_a", "loaded_input_a", "post_input_a", "standby_input_a", "standby_input_max")
SHUNT2_LINE = "xsh2 ref vr v1 vout vss regshunt2"

#: Host-pulse timeline as sim/topology-compare: EN at 100 ns, 10 us at zero load
#: (start-up into the discharged reservoir), 1 ns edge to the load, 10 us hold,
#: 1 ns release, 4 us of enabled idle afterwards.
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
#: The same circuit shortened for a probe (CI): startup, then 2 us at the load.
SHORT_TIMELINE = {
    "en_edge_s": (100e-9, 102e-9),
    "load_on_s": 2e-6,
    "load_off_s": 4e-6,
    "tstop_s": 4e-6,
    "idle_window_s": (1e-6, 2e-6),
    "settle_window_s": (3e-6, 4e-6),
}
#: EN-low control: EN low at power-up for 10 us, then a recovery with EN high.
EN_LOW_TIMELINE = {
    "en_edge_s": (10e-6, 10.002e-6),
    "load_on_s": 1e9,
    "load_off_s": 1e9,
    "tstop_s": 20e-6,
    "idle_window_s": (0.5e-6, 10e-6),
}
#: Zero external load. The discharge interval starts when the falling EN ramp reaches zero.
DISABLE_TIMELINE = {
    "en_edge_s": (100e-9, 102e-9),
    "disable_edge_s": (1e-6, 1.002e-6),
    "off_window_s": (101.002e-6, 151.002e-6),
    "idle_window_s": (0.8e-6, 1e-6),
    "tstop_s": 151.002e-6,
}
#: PGOOD DC control: VOUT ramps 0 -> 11 V -> 0 at 1.3 mV/us into the comparator.
PGOOD_TIMELINE = {"tstop_s": 18.4e-3, "ramp_s": (0.5e-3, 9.5e-3, 9.6e-3, 18.4e-3), "peak_v": 11.0,
                  "step_s": 0.5e-6}
CLAMP_TIMELINE = {**PGOOD_TIMELINE, "peak_v": CEILING_V}
OPEN_CLAMP_SENTINELS = ("release", "high_cold")


def _load_tag(amps):
    return f"{amps * 1e3:g}".replace(".", "p")


def unit_ids():
    """Every unit of the matrix in record order: id, sentinel, variant, load."""
    for sentinel in SENTINELS:
        for amps in LOADS_A:
            yield f"hv-{sentinel}-i{_load_tag(amps)}", sentinel, "load", amps
    for sentinel in OPEN_CLAMP_SENTINELS:
        yield f"hv-{sentinel}-open_clamp", sentinel, "open_clamp", SIZING_LOAD_A
    for sentinel in SENTINELS:
        yield f"hv-{sentinel}-en_low", sentinel, "en_low", 0.0
        yield f"hv-{sentinel}-disable", sentinel, "disable", 0.0
        yield f"pgood_dc-{sentinel}", sentinel, "dc", 0.0
        yield f"clamp_dc-{sentinel}", sentinel, "clamp_dc", 0.0


def parse_unit(unit_id):
    for uid, sentinel, variant, amps in unit_ids():
        if uid == unit_id:
            return sentinel, variant, amps
    raise ValueError(f"unknown unit {unit_id}")


# --------------------------------------------------------------------- decks


def header(point, variant):
    """The corner header plus the 10 V device sections of the same MOS corner."""
    return [*corner_header(f"* HV variant: {variant} {point.key()}", point),
            f'.lib "{FLEET_MODELS}/{HV_MODELS}" {point.mos}']


def no_clamp_netlist(design_text):
    """Negative control: the pump with its output shunt removed."""
    if design_text.count(SHUNT2_LINE) != 1:
        raise ValueError("HV netlist does not contain exactly one output shunt instance")
    return [line for line in design_text.splitlines() if line != SHUNT2_LINE]


def well_pairs(pairs):
    """The (body, ground) pair of every MOSFET whose body is not ground, as extra screened pairs."""
    extra = {(nets[3], "0") for _, (_, nets) in pairs.devices.items() if nets[3] != "0"}
    return replace(pairs, pairs=tuple(sorted(set(pairs.pairs) | extra)))


def build_ramp_deck(point, variant, *, precise=True):
    """Drive VOUT independently of pump headroom to measure the selected feedback circuit."""
    design = DESIGN_NETLIST.read_text()
    dut = ["xref vdd ref 0 bandgap", "xdrv vdd ref vr 0 regdriver"]
    if variant == "clamp_dc":
        # Bias the upper cascode gate at the intermediate tap's nominal 5.1 V.
        # Only the output shunt draws from vramp. Its divider draws about
        # 0.12 mA near balance, well below the 0.5 mA engagement criterion.
        dut += ["xsh ref vr v1 out 0 regshunt2", "vtap v1 0 5.1"]
        nodes = ["i(vramp)", "v(xsh.fb)"]
        measures = {"clamp_balance_v": "FIND v(out) WHEN v(xsh.fb)=v(ref) RISE=1",
                    "clamp_sink_v": "FIND v(out) WHEN i(vramp)=-0.5m FALL=1"}
        t = CLAMP_TIMELINE
    else:
        dut.append("xpg ref vr out pgood 0 pgood_hv")
        nodes = ["v(pgood)"]
        measures = {"vout_pgood_rise": "FIND v(out) WHEN v(pgood)=1.5 RISE=1",
                    "vout_pgood_fall": "FIND v(out) WHEN v(pgood)=1.5 FALL=1"}
        t = PGOOD_TIMELINE
    pairs = well_pairs(TerminalPairs.of(design, "\n".join(dut), reverse_pnp=True))
    saved = sorted({f"v({n})" for n in pairs.nodes} | set(nodes) | {"v(out)", "v(ref)"})
    up0, up1, down0, down1 = t["ramp_s"]
    stimulus = [f"vinput vdd 0 {point.vin:g}",
                f"vramp out 0 pwl(0 0 {up0:g} 0 {up1:g} {t['peak_v']:g} {down0:g} {t['peak_v']:g} {down1:g} 0)"]
    measures["ref_v"] = "AVG v(ref) from=1u to=4u"
    precise = precise and variant == "dc"
    commands = [".control", "set num_threads=1", *voltage_precision(precise, precise),
                *([f"echo {CLOSED_WINDOW_MARKER}"] if precise else []), "save " + " ".join(saved),
                f"tran {t['step_s']:g} {t['tstop_s']:g} 0 {t['step_s']:g}",
                "let end_time = vecmax(time)", "print end_time",
                *(f"meas tran {name} {args}" for name, args in measures.items()),
                *pairs.lines, "quit", ".endc", ".end", ""]
    required = ["end_time", *measures, *sorted(pairs.keys)]
    deck = "\n".join([*header(point, variant), f'.include "{DESIGN_NETLIST.name}"', *dut, *stimulus, *commands])
    return deck, pairs, required, []


def build_deck(sentinel, variant, load_a, timeline=None, point=None, *, waveform_voltages=True, closed_windows=True):
    """One self-contained deck: (deck text, terminal-pair screen, required, optional)."""
    point = point or Point(*SENTINELS[sentinel])
    if variant in ("dc", "clamp_dc"):
        return build_ramp_deck(point, variant, precise=waveform_voltages and closed_windows)
    design = DESIGN_NETLIST.read_text()
    top = "charge_pump_hv"
    extra = no_clamp_netlist(design) if variant == "open_clamp" else []
    if variant not in ("load", "open_clamp", "en_low", "disable"):
        raise ValueError(f"unsupported variant {variant!r}")
    timeline = timeline or {"en_low": EN_LOW_TIMELINE, "disable": DISABLE_TIMELINE}.get(variant, FULL_TIMELINE)
    # The negative control is the whole design without its output shunt line,
    # so it replaces the design text rather than adding to it.
    text = "\n".join(extra) if extra else design
    dut = [f"xdut vdd 0 en out pgood {top}"]
    pairs = well_pairs(TerminalPairs.of(text, "\n".join(dut), reverse_pnp=True))
    vdd = f"{point.vin:g}"
    if variant in ("en_low", "disable"):
        fall = ""
        if variant == "disable":
            fall_start, fall_end = timeline["disable_edge_s"]
            fall = f" {fall_start:g} {vdd} {fall_end:g} 0"
        stimulus = [f"vinput vdd 0 {vdd}",
                    f"ven en 0 pwl(0 0 {timeline['en_edge_s'][0]:g} 0 {timeline['en_edge_s'][1]:g} {vdd}{fall})",
                    "iload out 0 0"]
    else:
        on, off = timeline["en_edge_s"]
        start, stop = timeline["load_on_s"], timeline["load_off_s"]
        stimulus = [f"vinput vdd 0 {vdd}",
                    f"ven en 0 pwl(0 0 {on:g} 0 {off:g} {vdd})",
                    (f"iload out 0 pwl(0 0 {start:g} 0 {start + 1e-9:g} {load_a:g} "
                     f"{stop:g} {load_a:g} {stop + 1e-9:g} 0)")]
    nodes = {"ref": "xdut.ref", "vr": "xdut.vr", "v1": "xdut.v1", "v2": "xdut.v2", "clka": "xdut.clka"}
    saved = sorted(set(pairs.nodes) | {"en", "vdd", "out", "pgood"} | set(nodes.values()))
    required, optional = ["end_time"], []
    waveform_voltages = waveform_voltages and variant in ("load", "open_clamp")
    step = "2n" if variant == "disable" else "0.2n"
    marker = CLOSED_WINDOW_MARKER if closed_windows else WAVEFORM_PROBE_MARKER
    commands = [".control", "set num_threads=1", *voltage_precision(waveform_voltages, closed_windows),
                *([f"echo {marker}"] if waveform_voltages else []),
                "save " + " ".join([f"v({n})" for n in saved] + ["i(vinput)"]),
                f"tran {step} {timeline['tstop_s']:g} 0 {step}",
                "let end_time = vecmax(time)", "print end_time"]

    def meas(name, rest, opt=False):
        commands.append(f"meas tran {name} {rest}")
        (optional if opt else required).append(name)

    def extreme(name, op, node, start, stop):
        voltage_extremum(commands, required, name, op, node, start, stop, waveform=waveform_voltages,
                         closed=closed_windows)

    tstop = timeline["tstop_s"]
    idle_lo, idle_hi = timeline["idle_window_s"]
    extreme("all_max", "MAX", "out", "0", f"{tstop:g}")
    extreme("idle_min", "MIN", "out", f"{idle_lo:g}", f"{idle_hi:g}")
    extreme("idle_max", "MAX", "out", f"{idle_lo:g}", f"{idle_hi:g}")
    meas("idle_v1_min", f"MIN v({nodes['v1']}) from={idle_lo:g} to={idle_hi:g}")
    meas("idle_v1_max", f"MAX v({nodes['v1']}) from={idle_lo:g} to={idle_hi:g}")
    meas("idle_v2_max", f"MAX v({nodes['v2']}) from={idle_lo:g} to={idle_hi:g}")
    meas("idle_pgood_min", f"MIN v(pgood) from={idle_lo:g} to={idle_hi:g}")
    extreme("pgood_high", "MAX", "pgood", "0", f"{tstop:g}")
    meas("ref_v", f"AVG v({nodes['ref']}) from={idle_lo:g} to={idle_hi:g}")
    meas("t_en_half", f"WHEN v(en)={point.vin / 2:g} RISE=1")
    if variant == "disable":
        meas("pre_disable_v", f"FIND v(out) AT={fall_start:g}")
        meas("t_discharged", f"WHEN v(out)={OFF_MAX_V:g} FALL=LAST TD={fall_end:g}", True)
        lo, hi = timeline["off_window_s"]
        meas("disabled_max", f"MAX v(out) from={lo:g} to={hi:g}")
    elif variant == "en_low":
        meas("standby_input_a", f"AVG i(vinput) from={idle_lo + 0.5e-6:g} to={idle_hi:g}")
        meas("standby_input_max", f"MIN i(vinput) from={idle_lo:g} to={idle_hi:g}")
        meas("standby_out_max", f"MAX v(out) from={idle_lo:g} to={idle_hi:g}")
        meas("recovery_out_min", f"MIN v(out) from={tstop - 2e-6:g} to={tstop:g}")
        meas("recovery_out_max", f"MAX v(out) from={tstop - 2e-6:g} to={tstop:g}")
    else:
        load_on, load_off = timeline["load_on_s"], timeline["load_off_s"]
        settle_lo, settle_hi = timeline["settle_window_s"]
        meas("t_rise_8v", "WHEN v(out)=8.0 RISE=1", True)
        meas("t_rise_last_8v", "WHEN v(out)=8.0 RISE=LAST", True)
        meas("t_fall_last_8v", "WHEN v(out)=8.0 FALL=LAST", True)
        meas("t_pgood", "WHEN v(pgood)=1.5 RISE=1", True)
        meas("vout_at_pgood", "FIND v(out) WHEN v(pgood)=1.5 RISE=1", True)
        meas("idle_input_a", f"AVG i(vinput) from={idle_lo + 0.5e-6:g} to={idle_hi:g}")
        extreme("hold_min", "MIN", "out", f"{load_on:g}", f"{load_off:g}")
        extreme("hold_max", "MAX", "out", f"{load_on:g}", f"{load_off:g}")
        if waveform_voltages and closed_windows:
            extreme("hold_pgood_min", "MIN", "pgood", f"{load_on:g}", f"{load_off:g}")
            extreme("settled_min", "MIN", "out", f"{settle_lo:g}", f"{settle_hi:g}")
            extreme("settled_max", "MAX", "out", f"{settle_lo:g}", f"{settle_hi:g}")
            commands += ["let ripple_pp = settled_max - settled_min", "print ripple_pp"]
            required.append("ripple_pp")
        else:
            meas("hold_pgood_min", f"MIN v(pgood) from={load_on:g} to={load_off:g}")
            meas("settled_min", f"MIN v(out) from={settle_lo:g} to={settle_hi:g}")
            meas("settled_max", f"MAX v(out) from={settle_lo:g} to={settle_hi:g}")
            meas("ripple_pp", f"PP v(out) from={settle_lo:g} to={settle_hi:g}")
        meas("settled_v1_min", f"MIN v({nodes['v1']}) from={settle_lo:g} to={settle_hi:g}")
        meas("settled_v1_max", f"MAX v({nodes['v1']}) from={settle_lo:g} to={settle_hi:g}")
        meas("settled_v2_min", f"MIN v({nodes['v2']}) from={settle_lo:g} to={settle_hi:g}")
        meas("settled_v2_max", f"MAX v({nodes['v2']}) from={settle_lo:g} to={settle_hi:g}")
        meas("loaded_input_a", f"AVG i(vinput) from={settle_lo:g} to={settle_hi:g}")
        meas("twenty_clka", f"TRIG v({nodes['clka']}) VAL=1.3 RISE=2 TD={settle_lo:g} "
             f"TARG v({nodes['clka']}) VAL=1.3 RISE=22 TD={settle_lo:g}", True)
        if "release_window_s" in timeline:
            lo, hi = timeline["release_window_s"]
            meas("release_min", f"MIN v(out) from={lo:g} to={hi:g}")
            extreme("release_max", "MAX", "out", f"{lo:g}", f"{hi:g}")
            lo, hi = timeline["post_window_s"]
            meas("post_min", f"MIN v(out) from={lo:g} to={hi:g}")
            extreme("post_max", "MAX", "out", f"{lo:g}", f"{hi:g}")
            meas("post_input_a", f"AVG i(vinput) from={(lo + hi) / 2:g} to={hi:g}")
    commands += pairs.lines + ["quit", ".endc", ".end", ""]
    required += sorted(pairs.keys)
    deck = "\n".join([*header(point, variant), *(extra or [f'.include "{DESIGN_NETLIST.name}"']),
                       *dut, *stimulus, *commands])
    return deck, pairs, required, optional


# --------------------------------------------------------------- stress screen


def family(model):
    return model[5:]


def stress(pairs, result):
    """Remove the printed extrema from ``result`` and score them against the class bounds.

    Every MOSFET's six terminal pairs are scored against its family's bounds
    (a 10 V device: 10.0 V on drain-source and drain-body, 6.0 V on the gate
    pairs and source-body), every MIM plate against 6.0 V, both PNP
    polarities and every PMOS well against its family's drain bound.
    """
    extrema = pairs.extrema(result)
    well_max = {}
    for instance, (model, nets) in sorted(pairs.devices.items()):
        if nets[3] != "0":
            value = max(abs(x) for x in extrema[nets[3], "0"])
            fam = family(model)
            if fam not in well_max or value > well_max[fam][0]:
                well_max[fam] = [value, instance]
    bounds = {"10v0_asym": {"ds": S6["10v0_asym_drain"], "db": S6["10v0_asym_drain"]}}

    def bound(fam, label):
        return bounds.get(fam, {}).get(label, S6["10v0_asym_gate"] if fam == "10v0_asym" else S6[fam])

    def span(a, b):
        return (0.0, 0.0) if a == b else extrema[a, b]

    families, exceedances = {fam: {} for fam in FAMILIES}, []
    for instance, (model, nets) in sorted(pairs.devices.items()):
        fam = family(model)
        for label, a, b in TERMINALS:
            lo, hi = span(nets[a], nets[b])
            for metric, value in mos_peaks(model, label, lo, hi).items():
                limit = S6["forward"] if metric in FORWARD_METRICS else bound(fam, label)
                group = families[fam]
                if metric not in group or value > group[metric][0]:
                    group[metric] = [value, instance]
                if value > limit:
                    exceedances.append({"instance": instance, "model": model, "metric": metric,
                                        "value_v": value, "bound_v": limit})
    for fam, (value, instance) in sorted(well_max.items()):
        if value > WELL_BOUND[fam]:
            exceedances.append({"instance": instance, "model": fam, "metric": "well_reverse",
                                "value_v": value, "bound_v": WELL_BOUND[fam]})
    mims = {name: max(abs(x) for x in span(*nets)) for name, nets in pairs.caps.items()}
    pnps = {name: (span(nets[2], nets[1])[1], span(nets[1], nets[2])[1]) for name, nets in pairs.bipolar.items()}
    max_mim = max((v, k) for k, v in mims.items())
    max_pnp = max((v[0], k) for k, v in pnps.items())
    max_pnp_rev = max((v[1], k) for k, v in pnps.items())
    for name, value in mims.items():
        if value > S6["mim"]:
            exceedances.append({"instance": name, "model": "cap_mim_2f0_m4m5_noshield", "metric": "plate",
                                "value_v": value, "bound_v": S6["mim"]})
    if max_pnp_rev[0] > S6["pnp_reverse"]:
        exceedances.append({"instance": max_pnp_rev[1], "model": "pnp_05p00x05p00",
                            "metric": "eb_reverse", "value_v": max_pnp_rev[0], "bound_v": S6["pnp_reverse"]})
    return {"mos_v": nonnegative_mos_peaks(families), "well_v": well_max, "max_mim_v": list(max_mim), "max_pnp_eb_v": list(max_pnp),
            "max_pnp_be_v": list(max_pnp_rev), "exceedances": exceedances}


# -------------------------------------------------------------------- results


def derive(record):
    """Band entry, hold, efficiency, PGOOD threshold and the pass/fail checks."""
    m, out = record["measurements"], {}
    rounded = not record.get("closed_windows", False)
    point = Point.parse(record["point"])
    if "clamp_balance_v" in m:
        return {"divider_ratio": m["clamp_balance_v"] / m["ref_v"]}
    if "vout_pgood_rise" in m:
        return {"pgood_rise_v": m["vout_pgood_rise"], "pgood_fall_v": m["vout_pgood_fall"],
                "ref_v": m["ref_v"], "divider_ratio": (m["vout_pgood_rise"] + m["vout_pgood_fall"]) / 2 / m["ref_v"]}
    if "pre_disable_v" in m:
        timeline = record["timeline"]
        off = timeline["disable_edge_s"][1]
        crossing = m["t_discharged"]
        voltage_ok = both_grades(at_least(m["pre_disable_v"], BAND[0]), at_most(m["disabled_max"], OFF_MAX_V))
        return {
            "discharge_us": None if crossing is None else (crossing - off) * 1e6,
            "discharged": (crossing is not None and off <= crossing <= timeline["off_window_s"][0] and voltage_ok),
        }
    if "standby_input_a" in m:
        return {"standby_power_w": point.vin * m["standby_input_a"]}
    load_on = record["timeline"]["load_on_s"]
    first, last, fall = m["t_rise_8v"], m["t_rise_last_8v"], m["t_fall_last_8v"]
    entry = None
    if first is not None:
        if last is not None and last < load_on:
            entry = last
        elif fall is None or fall >= load_on:
            entry = first
    out["band_entry_us"] = None if entry is None else (entry - m["t_en_half"]) * 1e6
    out["idle_power_w"] = point.vin * m["idle_input_a"]
    power_in = point.vin * m["loaded_input_a"]
    out["eta_pct"] = 100 * record["load_a"] * (m["settled_min"] + m["settled_max"]) / 2 / power_in if power_in > 0 else None
    out["fclk_mhz"] = 20 / m["twenty_clka"] / 1e6 if m.get("twenty_clka") else None
    out["pgood_threshold_v"] = m["vout_at_pgood"]
    idle_band = in_band(m["idle_min"], m["idle_max"], *BAND, rounded=rounded)
    if rounded and idle_band is True:
        # The archived idle window starts between breakpoints. A last rise
        # before it and an above-floor idle sample exclude an intervening dip.
        idle_start = record["timeline"]["idle_window_s"][0]
        if not (last is not None and last < idle_start and m["idle_min"] > BAND[0]
                and at_most(m["all_max"], BAND[1]) is True):
            idle_band = None
    out["checks"] = {
        # HV4 uses the 8–9 V band. These probes establish timing and idle
        # extrema. Reservoir discharge before EN requires separate evidence.
        "hv4_entry_and_idle_band": (entry is not None and 0 <= entry - m["t_en_half"] <= STARTUP_MAX_S
                                    and idle_band),
        "loaded_band": in_band(m["hold_min"], m["hold_max"], *BAND, rounded=rounded),
        "clamp_ceiling": at_most(m["all_max"], min(CEILING_V, S6["10v0_asym_drain"]), rounded=rounded),
        "pgood_low_until_8v": pgood_low_until(m, BAND[0], 1.5, rounded=rounded,
                                              rounded_trip=not record.get("precise_trip_voltages", False)),
    }
    if "release_max" in m:
        out["checks"]["release_ceiling"] = at_most(max(m["release_max"], m["post_max"]), CEILING_V, rounded=rounded)
    reverse = [e for e in record["exceedances"] if e["metric"] not in FORWARD_METRICS]
    out["reverse_pass"] = not reverse
    out["forward_exceedances"] = len(record["exceedances"]) - len(reverse)
    return out


def make_record(unit_id, point, measurements, pairs, timeline, load_a, deck_sha256=None, *,
                waveform_voltages=False, closed_windows=False, precise_trip_voltages=False):
    sentinel, variant, amps = parse_unit(unit_id)
    record = {"id": unit_id, "sentinel": sentinel, "variant": variant, "load_a": amps,
              "point": point.key(), "deck_sha256": deck_sha256,
              "timeline": {k: (list(v) if isinstance(v, tuple) else v) for k, v in timeline.items()},
              "measurements": measurements, **stress(pairs, measurements)}
    if waveform_voltages:
        record["waveform_voltages"] = True
    if closed_windows:
        record["closed_windows"] = True
    if precise_trip_voltages:
        record["precise_trip_voltages"] = True
    record["derived"] = derive(record)
    return record


def _max_metric(records, fam, names):
    values = [row["mos_v"][fam][name][0] for row in records
              for name in names if name in row["mos_v"].get(fam, {})]
    return max(values) if values else None


def summarize(records):
    """Key figures the selection record quotes."""
    summary = {}
    load_rows = [r for r in records if r["variant"] == "load"]
    sizing = [r for r in load_rows if math.isclose(r["load_a"], SIZING_LOAD_A)]
    summary["sizing_load_ma"] = SIZING_LOAD_A * 1e3
    summary["loaded_min_v"] = min(r["measurements"]["settled_min"] for r in sizing)
    summary["loaded_max_v"] = max(r["measurements"]["settled_max"] for r in sizing)
    summary["hold_min_v"] = min(r["measurements"]["hold_min"] for r in sizing)
    summary["hold_max_v"] = max(r["measurements"]["hold_max"] for r in sizing)
    summary["zero_load_min_v"] = min(r["measurements"]["idle_min"] for r in load_rows)
    summary["zero_load_max_v"] = max(r["measurements"]["idle_max"] for r in load_rows)
    summary["release_peak_v"] = max(r["measurements"]["release_max"] for r in load_rows)
    summary["ripple_max_v"] = max(r["measurements"]["ripple_pp"] for r in load_rows)
    summary["band_entry_max_us"] = max((r["derived"]["band_entry_us"] for r in load_rows
                                        if r["derived"]["band_entry_us"] is not None), default=None)
    summary["sizing_band_pass_sentinels"] = sum(r["derived"]["checks"]["loaded_band"] is True for r in sizing)
    summary["all_max_v"] = max(r["measurements"]["all_max"] for r in load_rows)
    summary["reverse_exceedances"] = sum(len([e for e in r["exceedances"] if e["metric"] not in FORWARD_METRICS])
                                         for r in load_rows)
    summary["forward_exceedances"] = sum(len([e for e in r["exceedances"] if e["metric"] in FORWARD_METRICS])
                                         for r in load_rows)
    summary["thin_oxide_max_v"] = _max_metric(load_rows, "03v3", [t for t, _, _ in TERMINALS])
    summary["six_v_max_v"] = _max_metric(load_rows, "06v0", [t for t, _, _ in TERMINALS])
    summary["ten_v_drain_max_v"] = _max_metric(load_rows, "10v0_asym", ["ds", "db"])
    summary["ten_v_gate_max_v"] = _max_metric(load_rows, "10v0_asym", ["gs", "gd", "gb", "sb"])
    summary["forward_junction_max_v"] = max(v for v in (
        _max_metric(load_rows, fam, FORWARD_METRICS) for fam in FAMILIES) if v is not None)
    summary["max_mim_plate_v"] = max(r["max_mim_v"][0] for r in load_rows)
    summary["max_well_v"] = {fam: max((r["well_v"][fam][0] for r in load_rows if fam in r["well_v"]), default=None)
                             for fam in FAMILIES}
    # The load line: settled mean VOUT per sentinel and load, keyed "<sentinel> @ <mA> mA".
    summary["load_line_v"] = {
        f"{r['sentinel']} @ {r['load_a'] * 1e3:g} mA": r["measurements"]["settled_min"]
        + (r["measurements"]["settled_max"] - r["measurements"]["settled_min"]) / 2
        for r in sorted(load_rows, key=lambda r: (r["sentinel"], r["load_a"]))}
    summary["output_impedance_kohm"] = {
        sentinel: round((summary["load_line_v"][f"{sentinel} @ 0.1 mA"] - summary["load_line_v"][f"{sentinel} @ 1 mA"])
                        / 0.9e-3 / 1e3, 3) for sentinel in SENTINELS}
    summary["eta_pct"] = {r["sentinel"]: r["derived"]["eta_pct"] for r in sizing}
    summary["idle_input_ma"] = {r["sentinel"]: r["measurements"]["idle_input_a"] * 1e3 for r in sizing}
    summary["fclk_mhz"] = {r["sentinel"]: r["derived"]["fclk_mhz"] for r in sizing}
    summary["pgood_threshold_v"] = {r["sentinel"]: r["derived"]["pgood_threshold_v"] for r in sizing}
    open_rows = [r for r in records if r["variant"] == "open_clamp"]
    if open_rows:
        summary["open_clamp_vout_max_v"] = {r["id"]: r["measurements"]["all_max"] for r in open_rows}
        summary["open_clamp_reverse_exceedances"] = {r["id"]: len(
            [e for e in r["exceedances"] if e["metric"] not in FORWARD_METRICS]) for r in open_rows}
    standby = [r for r in records if r["variant"] == "en_low"]
    if standby:
        summary["en_low_by_corner"] = {row["sentinel"]: {
            "standby_input_a": row["measurements"]["standby_input_a"],
            "standby_input_max_a": row["measurements"]["standby_input_max"],
            "standby_power_w": row["derived"]["standby_power_w"],
            "out_max_v": row["measurements"]["standby_out_max"],
            "recovery_out_v": [row["measurements"]["recovery_out_min"], row["measurements"]["recovery_out_max"]],
        } for row in standby}
        if "nominal" in summary["en_low_by_corner"]:
            summary["en_low"] = summary["en_low_by_corner"]["nominal"]
    summary["disable_by_corner"] = {
        r["sentinel"]: {"pre_disable_v": r["measurements"]["pre_disable_v"],
                        "discharge_us": r["derived"]["discharge_us"], "off_max_v": r["measurements"]["disabled_max"],
                        "discharged": r["derived"]["discharged"]}
        for r in records if r["variant"] == "disable"
    }
    dc = [r for r in records if r["variant"] == "dc"]
    if dc:
        summary["pgood_dc"] = {
            "rise_v": [min(r["derived"]["pgood_rise_v"] for r in dc), max(r["derived"]["pgood_rise_v"] for r in dc)],
            "fall_v": [min(r["derived"]["pgood_fall_v"] for r in dc), max(r["derived"]["pgood_fall_v"] for r in dc)],
            "ref_v": [min(r["derived"]["ref_v"] for r in dc), max(r["derived"]["ref_v"] for r in dc)],
        }
    return summary


# ----------------------------------------------------------------------- area

#: First-order active area per primitive, after spec/run3-demo-variant.md
#: (sim/active-regulation/demo_variant.py ASSUME): MOS at a finger pitch per
#: channel length, poly at 1.5 um2 per square plus 30 um2 per resistor, 400 um2
#: per PNP, MIM at the 42.4 um coupon pitch, all at 35 % placement utilization.
#: The 10 V asymmetric-drain devices take the 2.0 um row: their 1.48 um drain
#: and 0.48 um source extensions add more than a 0.6 um channel pitch.
MOS_PITCH_UM = {"nfet_03v3": "l", "pfet_03v3": "l", "nfet_06v0": "l", "pfet_06v0": "l",
                "nfet_10v0_asym": 5.6, "pfet_10v0_asym": 5.6}
ANTIFUSE_CORE_UM = (308, 304)
ANTIFUSE_PAD_UM2 = 0.0364e6


#: A SPICE suffixed number inside a parameter expression; the sign is left alone
#: because in these expressions it is an operator (``{w+0.18u}``).
_SPICE_NUMBER = re.compile(r"(?<![\w.])(?:\d+\.?\d*|\.\d+)(meg|[tgkmunpf])(?![a-z_])")


def _spice_float(expr):
    """Rewrite SPICE suffixed numbers (``40u``, ``5f``, ``.8``) as plain floats."""
    scale = {"t": 1e12, "g": 1e9, "meg": 1e6, "k": 1e3, "m": 1e-3, "u": 1e-6, "n": 1e-9, "p": 1e-12, "f": 1e-15}
    return _SPICE_NUMBER.sub(lambda m: repr(float(m.group(0)[:-len(m.group(1))]) * scale[m.group(1)]), expr)


def _number(expr, params):
    """Resolve a netlist parameter expression (``40u``, ``{w}``, ``{units/2*wid}``) to a float."""
    expr = _spice_float(expr.strip("{}"))
    for name in sorted(params, key=len, reverse=True):
        if re.fullmatch(name, expr):
            return params[name]
        expr = re.sub(rf"(?<![a-z_]){name}(?![a-z_])", repr(params[name]), expr)
    return float(eval(expr, {"__builtins__": {}}, {}))  # numbers and arithmetic only


def primitives(text, top):
    """Expand ``top`` over ``text``: the primitive MOS, MIM, PNP and poly instances with their sizes.

    Only ``x`` instances are walked, with each subcircuit's defaults overridden
    by the call's own ``name=value`` tokens. Returns a dict with ``mos`` as
    ``instance -> (model, total width in m)``, ``mims`` as ``instance -> m``,
    ``pnps`` as a count and ``poly`` as the total squares.
    """
    blocks, defaults = {"": []}, {}
    current = ""
    for raw in text.lower().splitlines():
        tokens = raw.split()
        if not tokens or tokens[0].startswith("*"):
            continue
        if tokens[0] == ".control":
            break
        if tokens[0] == ".subckt":
            current = tokens[1]
            defaults[current] = {w.split("=")[0]: _number(w.split("=")[1], {}) for w in tokens if "=" in w}
            blocks[current] = []
        elif tokens[0] == ".ends":
            current = ""
        elif tokens[0].startswith("x"):
            end = next((i for i, word in enumerate(tokens) if "=" in word), len(tokens))
            given = {w.split("=")[0]: w.split("=")[1] for w in tokens[end:]}
            blocks[current].append((tokens[0], tokens[end - 1], given))
    found = {"mos": {}, "mims": {}, "pnps": 0, "poly": 0.0, "poly_count": 0}

    def walk(block, prefix, scope):
        for name, model, given in blocks[block]:
            params = {k: _number(v, scope) for k, v in given.items()}
            if model in blocks:
                walk(model, prefix + name + ".", {**defaults[model], **params})
            elif model in MOS_PITCH_UM:
                found["mos"][prefix + name] = (model, params["w"] * params.get("m", 1), params.get("l", 0.6e-6))
            elif model.startswith("cap_mim_"):
                found["mims"][prefix + name] = params.get("m", 1)
            elif model.startswith("pnp_"):
                found["pnps"] += 1
            elif model.startswith("ppolyf_"):
                found["poly"] += params["r_length"] / params["r_width"]
                found["poly_count"] += 1

    walk(top, "", defaults[top])
    return found


def finger_pitch_um(model, length_m, rows):
    """The first-order finger pitch of a MOSFET: the model's row for its channel length.

    ``rows`` maps a channel length in um to a pitch; a device takes the
    shortest row at or above its length. The 10 V asymmetric-drain devices
    have a fixed pitch (their drain and source extensions dominate).
    """
    fixed = MOS_PITCH_UM[model]
    return fixed if isinstance(fixed, float) else rows[str(min(float(k) for k in rows if float(k) >= length_m * 1e6 - 1e-9))]


def area(text=None):
    """The variant's first-order capacitor and switch budget in mm2, against the antifuse demo core."""
    demo_variant = runpy.run_path(str(SIM / "active-regulation" / "demo_variant.py"))
    assume = demo_variant["ASSUME"]
    text = text or DESIGN_NETLIST.read_text()
    found = primitives(text, "charge_pump_hv")
    square = assume["resistor_width_um"] ** 2 * assume["resistor_factor"]
    mos_um2 = sum(w * 1e6 * finger_pitch_um(model, length, assume["mos_pitch_um"])
                  for model, w, length in found["mos"].values())
    poly_um2 = found["poly"] * square + found["poly_count"] * assume["resistor_overhead_um2"]
    devices = mos_um2 + poly_um2 + found["pnps"] * assume["pnp_um2"]
    block = devices / assume["active_utilization"]
    units = sum(found["mims"].values())
    coupon_um = demo_variant["coupon_outline"]({"m": {40: units}})
    coupon = coupon_um[0] * coupon_um[1]
    core = block + coupon
    antifuse = ANTIFUSE_CORE_UM[0] * ANTIFUSE_CORE_UM[1]
    return {
        "model": "spec/run3-demo-variant.md first-order active allowance (35 % utilization) and 42.4 um MIM pitch; "
                 "the 10 V asymmetric-drain devices at the 2.0 um finger-pitch row",
        "mim_units": units, "mim_units_by_bank": {k.lstrip("x"): v for k, v in found["mims"].items()},
        "mim_coupon_um": coupon_um, "mim_coupon_mm2": round(coupon / 1e6, 6),
        "mos_width_um": {model: round(sum(w * 1e6 for m, w, _ in found["mos"].values() if m == model), 1)
                         for model in MOS_PITCH_UM if any(m == model for m, _, _ in found["mos"].values())},
        "mos_area_um2": round(mos_um2, 1), "poly_squares": round(found["poly"], 1), "poly_count": found["poly_count"],
        "pnps": found["pnps"],
        "active_devices_um2": round(devices, 1), "active_block_mm2": round(block / 1e6, 6),
        "pump_total_mm2": round(core / 1e6, 6),
        "antifuse_core_um": list(ANTIFUSE_CORE_UM), "antifuse_core_mm2": antifuse / 1e6,
        "pump_share_of_antifuse_core": round(core / antifuse, 4),
        "two_pads_saved_mm2": round(2 * ANTIFUSE_PAD_UM2 / 1e6, 6),
    }


# ------------------------------------------------------------------- commands


def render(destination, only=None, timeline=None):
    destination = Path(destination)
    (destination / "decks").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(DESIGN_NETLIST, destination / "decks" / DESIGN_NETLIST.name)
    decks = []
    for unit, sentinel, variant, amps in unit_ids():
        if only and unit not in only:
            continue
        deck, *_ = build_deck(sentinel, variant, amps, timeline)
        # klt stages the local .include closure beside the deck on each worker.
        decks.append({"id": unit, "text": deck, "inputs": [],
                      "outputs": [], "timeout_s": 3000})
    return render_deck_request(destination, decks, model_sha={**MODEL_SHA, **HV_MODEL_SHA},
                               timeout_s=3000, job_timeout_s=3400, max_concurrent_jobs=3)


def record_from_log(unit_id, log, timeline=None, *, deck_sha256=None):
    sentinel, variant, amps = parse_unit(unit_id)
    point = Point(*SENTINELS[sentinel])
    timeline = timeline or {"dc": PGOOD_TIMELINE, "clamp_dc": CLAMP_TIMELINE,
                            "en_low": EN_LOW_TIMELINE, "disable": DISABLE_TIMELINE}.get(variant, FULL_TIMELINE)
    # Standalone probe logs can predate deck hashes. Retain both marked deck generations.
    closed = CLOSED_WINDOW_MARKER in log.splitlines()
    waveform = closed or WAVEFORM_PROBE_MARKER in log.splitlines()
    deck, pairs, required, optional = build_deck(sentinel, variant, amps, timeline, waveform_voltages=waveform,
                                                 closed_windows=closed)
    actual_hash = hashlib.sha256(deck.encode()).hexdigest()
    if deck_sha256 is not None and actual_hash != deck_sha256:
        raise ValueError(f"{unit_id}: the as-run deck differs from the renderer")
    measurements = read_measurements(log, set(required), set(optional))
    if "vout_at_pgood" in measurements:
        measurements["pgood_initial"] = initial_pgood(log)
    for key in CURRENT_KEYS:  # positive = current delivered by the VIN source
        if key in measurements:
            measurements[key] = -measurements[key]
    if not math.isclose(measurements["end_time"], timeline["tstop_s"], abs_tol=1e-15):
        raise ValueError(f"{unit_id}: incomplete transient, end_time {measurements['end_time']}")
    return make_record(unit_id, point, measurements, pairs, timeline, amps,
                       actual_hash, waveform_voltages=waveform, closed_windows=closed,
                       precise_trip_voltages=closed and precise_find_output(log, "vout_at_pgood"))


def run_unit(unit_id, timeline=None):
    """Run one deck locally: a probe, never the matrix. Returns (record, log)."""
    if unit_id not in {u for u, *_ in unit_ids()}:
        raise ValueError(f"unknown unit {unit_id}")
    sentinel, variant, amps = parse_unit(unit_id)
    deck, *_ = build_deck(sentinel, variant, amps, timeline)
    install = verify_pdk({**MODEL_SHA, **HV_MODEL_SHA})
    env = dict(os.environ, PDK_ROOT=str(install.path.parent))
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copyfile(DESIGN_NETLIST, Path(tmp) / DESIGN_NETLIST.name)
        log = run_spice(deck, Path(tmp), "ngspice", label=f"probe {unit_id}", env=env)
    return record_from_log(unit_id, log, timeline, deck_sha256=hashlib.sha256(deck.encode()).hexdigest()), log


def archive_path(row):
    """Resolve immutable logs by digest and retain the original archive layout for older records."""
    uid = row["id"]
    filename = row.get("log_file", f"{uid}.log.gz")
    if filename not in (f"{uid}.log.gz", f"{uid}.{row['log_sha256']}.log.gz"):
        raise ValueError(f"{uid}: unexpected log filename")
    return LOGS / filename


def collect(run_dir=None, *additional_runs):
    RECORD.parent.mkdir(parents=True, exist_ok=True)
    # Partial retries must read the last published record after any concurrent collector.
    directory = os.open(RECORD.parent, os.O_RDONLY)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX)
        with tempfile.TemporaryDirectory(dir=RECORD.parent) as stage:
            return _collect(Path(stage), (run_dir, *additional_runs))
    finally:
        os.close(directory)


def _collect(stage, run_dirs):
    prior = json.loads(RECORD.read_text(), object_pairs_hook=no_duplicate_keys) if RECORD.exists() else None
    prior_rows = {row["id"]: row for row in prior["records"]} if prior else {}
    fresh = {}
    LOGS.mkdir(parents=True, exist_ok=True)
    expected = [uid for uid, *_ in unit_ids()]
    reports = []
    by_id = {}
    model_sha = {**MODEL_SHA, **HV_MODEL_SHA}
    for directory in run_dirs:
        if directory is None:
            continue
        base = Path(directory)
        report = load_deck_report(base)
        if report.get("backend") != "batch":
            raise SystemExit(f"{base}: expected a fleet run")
        reports.append(report)
        for unit in report["units"]:
            uid = unit["id"]
            if uid not in expected:
                raise SystemExit(f"{base}: unexpected unit {uid}")
            if uid not in by_id or by_id[uid][1]["status"] != "pass":
                by_id[uid] = base, unit
    missing = set(expected) - set(by_id)
    if missing:
        if (prior is None or prior["inputs"]["design_netlist_sha256"] != digest(DESIGN_NETLIST)
                or not missing.issubset(prior_rows)):
            raise SystemExit("collect requires a complete fleet run for the current netlist and unit list")
        pdk = prior["environment"]["pdk"]
        if (prior["inputs"].get("model_sha256") != model_sha or pdk.get("model_sha256") != model_sha
                or pdk.get("revision") != PDK_REV or pdk.get("variant") != PDK_VARIANT):
            raise SystemExit("previous PDK revision, variant or model hashes differ; a complete fleet run is required")
        for uid in missing:
            prior_row = prior_rows[uid]
            deck, *_ = build_deck(*parse_unit(uid), waveform_voltages=prior_row.get("waveform_voltages", False),
                                  closed_windows=prior_row.get("closed_windows", False))
            if prior_row["deck_sha256"] != hashlib.sha256(deck.encode()).hexdigest():
                raise SystemExit(f"{uid}: the previous deck differs from the current renderer")
    for uid, (base, unit) in by_id.items():
        if unit["status"] != "pass":
            raise SystemExit(f"{uid}: fleet status {unit['status']}; rerun this unit")
        deck = base / uid / f"{uid}.cir"
        text, *_ = build_deck(*parse_unit(uid))
        if deck.read_text() != text or unit["deck_sha256"] != hashlib.sha256(text.encode()).hexdigest():
            raise SystemExit(f"{uid}: the staged deck differs from the current renderer")
        if f'.include "{DESIGN_NETLIST.name}"' in text and digest(deck.with_name(DESIGN_NETLIST.name)) != digest(DESIGN_NETLIST):
            raise SystemExit(f"{uid}: the fleet simulated a different pump netlist")
    for uid, (base, unit) in by_id.items():
        fresh[uid] = (archive_unit_log(base, unit, stage), unit["engine_version"])
    records = []
    for uid in expected:
        if uid in fresh:
            log, engine_version = fresh[uid]
        else:
            with gzip.open(archive_path(prior_rows[uid]), "rb") as handle:
                log = handle.read()
            if hashlib.sha256(log).hexdigest() != prior_rows[uid]["log_sha256"]:
                raise SystemExit(f"{uid}: the archived log differs from the previous fleet record")
            engine_version = prior_rows[uid]["fleet_engine_version"]
        deck_hash = by_id[uid][1]["deck_sha256"] if uid in fresh else prior_rows[uid]["deck_sha256"]
        row = record_from_log(uid, log.decode(), deck_sha256=deck_hash)
        row["log_sha256"] = hashlib.sha256(log).hexdigest()
        row["fleet_engine_version"] = engine_version
        if uid in fresh:
            row["log_file"] = f"{uid}.{row['log_sha256']}.log.gz"
        elif "log_file" in prior_rows[uid]:
            row["log_file"] = prior_rows[uid]["log_file"]
        records.append(row)
    partial = prior is not None and set(fresh) != set(expected)
    environment = prior["environment"] if partial else None
    for report in reports:
        environment = fleet_environment(report, model_sha, pdk_revision=PDK_REV,
                                        prior=environment)
    document = {
        "schema_version": 1,
        "description": "High-voltage charge-pump variant (issue #147) at the sentinel corners on the pinned GF180D models",
        "spec": {"source": "design/topology-selection-hv.md and spec/hv-variant.md (proposed rows)",
                 "target_v": TARGET_V, "band_v": list(BAND), "ceiling_v": CEILING_V, "startup_max_s": STARTUP_MAX_S,
                 "off_max_v": OFF_MAX_V, "s6_bounds_v": S6, "well_bounds_v": WELL_BOUND},
        "environment": environment,
        "timeline": {k: (list(v) if isinstance(v, tuple) else v) for k, v in FULL_TIMELINE.items()},
        "en_low_timeline": {k: (list(v) if isinstance(v, tuple) else v) for k, v in EN_LOW_TIMELINE.items()},
        "disable_timeline": {k: (list(v) if isinstance(v, tuple) else v) for k, v in DISABLE_TIMELINE.items()},
        "clamp_timeline": CLAMP_TIMELINE,
        "pgood_timeline": {k: (list(v) if isinstance(v, tuple) else v) for k, v in PGOOD_TIMELINE.items()},
        "loads_a": list(LOADS_A), "sizing_load_a": SIZING_LOAD_A, "step_ns": 0.2, "disable_step_ns": 2,
        "sentinels": {name: Point(*values).key() for name, values in SENTINELS.items()},
        "inputs": {"design_netlist_sha256": digest(DESIGN_NETLIST),
                   "generator_sha256": digest(ROOT / "design" / "generate_netlist.py"),
                   "compare_sha256": digest(Path(__file__).resolve()),
                   "terminal_stress_sha256": digest(SIM / "harness/terminal_stress.py"),
                   "voltage_grading_sha256": digest(SIM / "harness/voltage_grading.py"),
                   "model_sha256": model_sha, "hv_design": HV},
        "records": records,
        "summary": summarize(records),
    }
    pending = stage / RECORD.name
    pending.write_text(json.dumps(document, indent=2, allow_nan=False) + "\n")
    # Publishing the JSON last makes it the commit point. Even an interruption
    # during these renames leaves every log named by the previous JSON intact.
    for row in records:
        if row["id"] in fresh:
            (stage / f"{row['id']}.log.gz").replace(archive_path(row))
    pending.replace(RECORD)
    return document


def key_figures(document):
    """Lines the selection record quotes verbatim; the test asserts each is present."""
    lines = []
    for key, value in document["summary"].items():
        if isinstance(value, dict):
            continue
        lines.append(f"{key} = {value:.5f}" if isinstance(value, float) else f"{key} = {value}")
    return lines


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("render", "collect", "figures", "probe", "area"))
    parser.add_argument("path", type=Path, nargs="?",
                        help="render: output directory; collect: the klt sim run directory")
    parser.add_argument("--unit", action="append", help="render/probe only these unit ids")
    parser.add_argument("--short", action="store_true", help="probe: use the short timeline")
    parser.add_argument("--retry-run", type=Path, action="append", default=[],
                        help="additional fleet run containing passed units, repeatable")
    args = parser.parse_args(argv)
    if args.command == "render":
        request = render(args.path, args.unit)
        print(f"{len(request['decks'])} decks in {Path(args.path) / 'decks'}")
    elif args.command == "collect":
        document = collect(args.path, *args.retry_run)
        print(f"{len(document['records'])} records -> {RECORD}")
    elif args.command == "figures":
        print("\n".join(key_figures(json.loads(RECORD.read_text(), object_pairs_hook=no_duplicate_keys))))
    elif args.command == "area":
        print(json.dumps(area(), indent=2))
    else:
        if not args.unit:
            parser.error("probe needs --unit UNIT_ID")
        record, _ = run_unit(args.unit[0], SHORT_TIMELINE if args.short else None)
        print(json.dumps(record, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
