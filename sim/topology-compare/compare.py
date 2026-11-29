"""Dickson versus cross-coupled charge pumps on the pinned GF180D models.

Runs the feasible MOS-diode Dickson candidates (1-stage and 2-stage, two
interleaved phases each) against the selected cross-coupled design
(design/charge_pump.spice) at sentinel corners, with the same periphery
(bandgap, driver-rail LDO, output shunt, PGOOD, oscillator), the same
capacitor budget (221 MIM units), the same switch area and the same load
(10 mA, 1 ns edges, 1 ns release). Every run measures the signed extrema of
all six MOS terminal pairs on every instance, every MIM plate differential
and both PNP emitter-base polarities against the proposed S6 bounds.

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
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM = HERE.parent
ROOT = SIM.parent
sys.path.insert(0, str(SIM))
from harness import pdk
from harness.strict_json import no_duplicate_keys

DESIGN_NETLIST = ROOT / "design" / "charge_pump.spice"
RECORD = HERE / "records" / "comparison.json"
LOGS = HERE / "records" / "logs"
MODEL_SHA = json.loads((SIM / "clock-cap-screen/records/capacitance.json").read_text(),
                       object_pairs_hook=no_duplicate_keys)["model_sha256"]
PDK_REV = "f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
PDK_VARIANT = "gf180mcuD"
NGSPICE_LIB = "libs.tech/ngspice"
MIM = "cap_mim_2f0_m4m5_noshield"

#: Proposed bounds scored against (PR #6, spec/0001-target-spec.md @ 06ee017).
BAND = (4.5, 5.5)
RIPPLE_MAX_V = 0.100
STARTUP_MAX_S = 10e-6
S6 = {"03v3": 3.63, "06v0": 6.0, "forward": 0.30, "mim": 6.0, "pnp_reverse": 3.63}
LOAD_A = 0.010

#: Sentinel corners, named by what they bound. ``Point.key`` matches the
#: committed sim/active-regulation records so the baseline is read, not rerun.
SENTINELS = {
    "nominal": ("typical", "typical", "typical", "typical", 25, 3.30),
    "low_line": ("ss", "ff", "ss", "ss", 125, 2.97),
    "release": ("ss", "ss", "ss", "ss", 25, 2.97),
    "high_cold": ("ff", "ff", "ff", "ff", -40, 3.63),
    "high_hot": ("sf", "ss", "typical", "typical", 125, 3.63),
}
CANDIDATES = ("dickson1", "dickson2", "cross_coupled")
OPEN_SHUNT_SENTINELS = ("release", "high_cold")

#: Host-pulse timeline: EN at 100 ns, 10 us at zero load (S4 hold), 1 ns edge
#: to 10 mA, 10 us hold (S3), 1 ns release, 4 us of enabled idle afterwards.
FULL_TIMELINE = {
    "en_edge_s": (100e-9, 102e-9),
    "load_on_s": 10e-6,
    "load_off_s": 20e-6,
    "tstop_s": 24e-6,
    "idle_window_s": (2e-6, 10e-6),
    "settle_window_s": (18e-6, 20e-6),
    "release_window_s": (20.001e-6, 21e-6),
    "post_window_s": (21e-6, 24e-6),
}
#: The same circuit shortened for a probe (CI): startup, then 2 us at 10 mA.
SHORT_TIMELINE = {
    "en_edge_s": (100e-9, 102e-9),
    "load_on_s": 2e-6,
    "load_off_s": 4e-6,
    "tstop_s": 4e-6,
    "idle_window_s": (1e-6, 2e-6),
    "settle_window_s": (3e-6, 4e-6),
}
#: PGOOD DC control: VOUT ramps 0 -> 6 V -> 0 at 1.3 mV/us into the
#: comparator, slow enough that its delay moves the trip points by < 5 mV.
PGOOD_TIMELINE = {"tstop_s": 4.6e-3, "ramp_s": (0.5e-3, 2.5e-3, 2.6e-3, 4.6e-3), "peak_v": 6.0,
                  "step_s": 0.5e-6}
TERMINALS = (("gs", 1, 2), ("gd", 1, 0), ("gb", 1, 3), ("ds", 0, 2), ("db", 0, 3), ("sb", 2, 3))
MOS_MODELS = ("nfet_03v3", "pfet_03v3", "nfet_06v0", "pfet_06v0")
FORWARD_METRICS = ("db_forward", "sb_forward")
CURRENT_KEYS = ("idle_input_a", "loaded_input_a", "post_input_a", "standby_input_a")


@dataclass(frozen=True)
class Point:
    mos: str
    mim: str
    res: str
    bjt: str
    temp: int
    vin: float

    def key(self):
        return f"{self.mos}/{self.mim}/{self.res}/{self.bjt}/{self.temp}C/{self.vin:g}V"

    @classmethod
    def parse(cls, key):
        mos, mim, res, bjt, temp, vin = key.split("/")
        return cls(mos, mim, res, bjt, int(temp[:-1]), float(vin[:-1]))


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
    return [
        f"* topology comparison: {candidate} {variant} {point.key()}",
        f'.include "$PDK_ROOT/{PDK_VARIANT}/{NGSPICE_LIB}/design.ngspice"',
        *[f'.lib "$PDK_ROOT/{PDK_VARIANT}/{NGSPICE_LIB}/sm141064.ngspice" {section}'
          for section in (point.mos, "mimcap_" + point.mim, "res_" + point.res, "bjt_" + point.bjt)],
        f".temp {point.temp}",
        ".options method=gear maxord=2",
        '.include "charge_pump.spice"',
    ]


def build_pgood_deck(point):
    """The PGOOD comparator under a slow VOUT ramp: rising and falling DC thresholds."""
    dut = ["xref vdd ref 0 bandgap", "xdrv vdd ref vr 0 regdriver", "xpg ref vr out pgood 0 pgood"]
    pairs = TerminalPairs.of(DESIGN_NETLIST.read_text(), "\n".join(dut))
    t = PGOOD_TIMELINE
    up0, up1, down0, down1 = t["ramp_s"]
    stimulus = [f"vinput vdd 0 {point.vin:g}",
                f"vramp out 0 pwl(0 0 {up0:g} 0 {up1:g} {t['peak_v']:g} {down0:g} {t['peak_v']:g} {down1:g} 0)"]
    commands = [".control", "set num_threads=1", "set numdgt=10",
                "save " + " ".join([f"v({n})" for n in sorted(set(pairs.nodes) | {"out", "pgood"})]),
                f"tran {t['step_s']:g} {t['tstop_s']:g} 0 {t['step_s']:g}",
                "let end_time = vecmax(time)", "print end_time",
                "meas tran vout_pgood_rise FIND v(out) WHEN v(pgood)=1.5 RISE=1",
                "meas tran vout_pgood_fall FIND v(out) WHEN v(pgood)=1.5 FALL=1",
                "meas tran ref_v AVG v(ref) from=1u to=4u",
                *pairs.lines, "quit", ".endc", ".end", ""]
    required = ["end_time", "vout_pgood_rise", "vout_pgood_fall", "ref_v", *sorted(pairs.keys)]
    deck = "\n".join([*header("pgood_dc", point, "dc"), *dut, *stimulus, *commands])
    return deck, pairs, required, []


def build_deck(candidate, point, variant=None, timeline=None):
    """One self-contained deck: (deck text, terminal-pair screen, required, optional)."""
    if variant is None:
        variant = "dc" if candidate == "pgood_dc" else "shunt"
    if candidate == "pgood_dc":
        if variant != "dc":
            raise ValueError(f"unsupported variant {variant!r} for pgood_dc")
        return build_pgood_deck(point)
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
    pairs = TerminalPairs.of(design, "\n".join(extra + dut))
    vdd = f"{point.vin:g}"
    if variant == "en_low":
        stimulus = [f"vinput vdd 0 {vdd}", "ven en 0 0", "iload out 0 0"]
    else:
        on, off = timeline["en_edge_s"]
        start, stop = timeline["load_on_s"], timeline["load_off_s"]
        stimulus = [f"vinput vdd 0 {vdd}",
                    f"ven en 0 pwl(0 0 {on:g} 0 {off:g} {vdd})",
                    (f"iload out 0 pwl(0 0 {start:g} 0 {start + 1e-9:g} 10m "
                     f"{stop:g} 10m {stop + 1e-9:g} 0)")]
        if variant == "soft_start":
            stimulus.append("bsoft vsoft 0 v='min(max(time-100n,0),1u)/1u*v(xdut.xcore.vr)'")
    saved = sorted(set(pairs.nodes) | {"en", "vdd", "out", "pgood"} | set(internal_nodes(candidate).values()))
    required, optional = ["end_time"], []
    commands = [".control", "set num_threads=1", "set numdgt=10",
                "save " + " ".join([f"v({n})" for n in saved] + ["i(vinput)"]),
                f"tran 0.2n {timeline['tstop_s']:g} 0 0.2n",
                "let end_time = vecmax(time)", "print end_time"]

    def meas(name, rest, opt=False):
        commands.append(f"meas tran {name} {rest}")
        (optional if opt else required).append(name)

    tstop = timeline["tstop_s"]
    idle_lo, idle_hi = timeline["idle_window_s"]
    meas("idle_min", f"MIN v(out) from={idle_lo:g} to={idle_hi:g}")
    meas("idle_max", f"MAX v(out) from={idle_lo:g} to={idle_hi:g}")
    meas("idle_pgood_min", f"MIN v(pgood) from={idle_lo:g} to={idle_hi:g}")
    meas("pgood_high", f"MAX v(pgood) from=0 to={tstop:g}")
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
        meas("t_pgood", "WHEN v(pgood)=1.5 RISE=1", True)
        meas("vout_at_pgood", "FIND v(out) WHEN v(pgood)=1.5 RISE=1", True)
        meas("idle_input_a", f"AVG i(vinput) from={(idle_lo + idle_hi) / 2:g} to={idle_hi:g}")
        meas("all_max", f"MAX v(out) from=0 to={tstop:g}")
        meas("hold_min", f"MIN v(out) from={load_on + 1e-9:g} to={load_off:g}")
        meas("hold_max", f"MAX v(out) from={load_on + 1e-9:g} to={load_off:g}")
        meas("hold_pgood_min", f"MIN v(pgood) from={load_on + 1e-9:g} to={load_off:g}")
        meas("settled_min", f"MIN v(out) from={settle_lo:g} to={settle_hi:g}")
        meas("settled_max", f"MAX v(out) from={settle_lo:g} to={settle_hi:g}")
        meas("ripple_pp", f"PP v(out) from={settle_lo:g} to={settle_hi:g}")
        meas("loaded_input_a", f"AVG i(vinput) from={settle_lo:g} to={settle_hi:g}")
        nodes = internal_nodes(candidate)
        for name in ("clka", "clkb"):
            meas("twenty_" + name, f"TRIG v({nodes[name]}) VAL=1.3 RISE=2 TD={settle_lo:g} "
                 f"TARG v({nodes[name]}) VAL=1.3 RISE=22 TD={settle_lo:g}", True)
        if "release_window_s" in timeline:
            lo, hi = timeline["release_window_s"]
            meas("release_min", f"MIN v(out) from={lo:g} to={hi:g}")
            meas("release_max", f"MAX v(out) from={lo:g} to={hi:g}")
            lo, hi = timeline["post_window_s"]
            meas("post_min", f"MIN v(out) from={lo:g} to={hi:g}")
            meas("post_max", f"MAX v(out) from={lo:g} to={hi:g}")
            meas("post_input_a", f"AVG i(vinput) from={(lo + hi) / 2:g} to={hi:g}")
    commands += pairs.lines + ["quit", ".endc", ".end", ""]
    required += sorted(pairs.keys)
    deck = "\n".join([*header(candidate, point, variant), *extra, *dut, *stimulus, *commands])
    return deck, pairs, required, optional


# --------------------------------------------------------------- stress screen


def inventory(*texts):
    """Resolve every hierarchical primitive terminal that ngspice simulates."""
    blocks, ports = {"": []}, {}
    current = ""
    for text in texts:
        for raw in text.lower().splitlines():
            tokens = raw.split()
            if not tokens or tokens[0].startswith("*"):
                continue
            if tokens[0] == ".control":
                break
            if tokens[0] == ".subckt":
                current = tokens[1]
                if current in blocks:
                    raise ValueError(f"Duplicate subcircuit {current}")
                ports[current] = tokens[2:tokens.index("params:") if "params:" in tokens else None]
                blocks[current] = []
            elif tokens[0] == ".ends":
                current = ""
            elif tokens[0].startswith("x"):
                end = next((i for i, word in enumerate(tokens) if "=" in word), len(tokens))
                blocks[current].append((tokens[0], tokens[end - 1], tokens[1:end - 1]))
    mos, caps, bipolar = {}, {}, {}

    def walk(block, prefix, mapping):
        for name, model, nets in blocks[block]:
            instance = prefix + name
            actual = [mapping.get(n, "0" if n == "0" else prefix + n) for n in nets]
            if model in blocks:
                if len(ports[model]) != len(actual):
                    raise ValueError(f"Port-count mismatch on {instance}")
                walk(model, instance + ".", dict(zip(ports[model], actual)))
            elif model in MOS_MODELS:
                mos[instance] = (model, actual)
            elif model.startswith("cap_mim_"):
                caps[instance] = actual
            elif model.startswith("pnp_"):
                bipolar[instance] = actual
            elif not model.startswith("ppolyf_"):
                raise ValueError(f"Unclassified device {model} on {instance}")

    walk("", "", {})
    return mos, caps, bipolar


def voltage(node):
    return "0" if node == "0" else "v(" + node + ")"


@dataclass(frozen=True)
class TerminalPairs:
    """The terminal pairs of one deck and how a run reports their extrema."""

    devices: dict
    caps: dict
    bipolar: dict
    pairs: tuple

    @classmethod
    def of(cls, *texts):
        devices, caps, bipolar = inventory(*texts)
        pairs = set()
        for _, nets in devices.values():
            pairs.update((nets[a], nets[b]) for _, a, b in TERMINALS)
        pairs.update(tuple(nets) for nets in caps.values())
        pairs.update(pair for nets in bipolar.values() for pair in ((nets[2], nets[1]), (nets[1], nets[2])))
        return cls(devices, caps, bipolar, tuple(sorted((a, b) for a, b in pairs if a != b)))

    @property
    def keys(self):
        return {f"pair{i}_{op}" for i in range(len(self.pairs)) for op in ("min", "max")}

    @property
    def nodes(self):
        return sorted({n for pair in self.pairs for n in pair if n != "0"})

    @property
    def lines(self):
        lines = []
        for i, (a, b) in enumerate(self.pairs):
            lines.append(f"let delta_v = {voltage(a)} - {voltage(b)}")
            for op in ("min", "max"):
                lines += [f"let pair{i}_{op} = vec{op}(delta_v)", f"print pair{i}_{op}"]
        return lines

    def stress(self, result):
        """Remove the printed extrema and group them by device family."""
        extrema = {pair: tuple(result.pop(f"pair{i}_{op}") for op in ("min", "max"))
                   for i, pair in enumerate(self.pairs)}

        def span(a, b):
            return (0.0, 0.0) if a == b else extrema[a, b]

        families, exceedances = {"03v3": {}, "06v0": {}}, []
        for instance, (model, nets) in sorted(self.devices.items()):
            family = model[5:]
            for label, a, b in TERMINALS:
                lo, hi = span(nets[a], nets[b])
                metrics = {label: max(abs(lo), abs(hi))}
                if label in ("db", "sb"):
                    metrics[label + "_forward"] = hi if model.startswith("p") else -lo
                for metric, value in metrics.items():
                    bound = S6["forward"] if metric in FORWARD_METRICS else S6[family]
                    group = families[family]
                    if metric not in group or value > group[metric][0]:
                        group[metric] = [value, instance]
                    if value > bound:
                        exceedances.append({"instance": instance, "model": model, "metric": metric,
                                            "value_v": value, "bound_v": bound})
        mims = {name: max(abs(x) for x in span(*nets)) for name, nets in self.caps.items()}
        pnps = {name: (span(nets[2], nets[1])[1], span(nets[1], nets[2])[1])
                for name, nets in self.bipolar.items()}
        max_mim = max((v, k) for k, v in mims.items())
        max_pnp = max((v[0], k) for k, v in pnps.items())
        max_pnp_rev = max((v[1], k) for k, v in pnps.items())
        for name, value in mims.items():
            if value > S6["mim"]:
                exceedances.append({"instance": name, "model": MIM, "metric": "plate",
                                    "value_v": value, "bound_v": S6["mim"]})
        if max_pnp_rev[0] > S6["pnp_reverse"]:
            exceedances.append({"instance": max_pnp_rev[1], "model": "pnp_05p00x05p00",
                                "metric": "eb_reverse", "value_v": max_pnp_rev[0],
                                "bound_v": S6["pnp_reverse"]})
        return {"mos_v": families, "max_mim_v": list(max_mim), "max_pnp_eb_v": list(max_pnp),
                "max_pnp_be_v": list(max_pnp_rev), "exceedances": exceedances}


# -------------------------------------------------------------------- results


def read_measurements(output, required, optional=()):
    values = {}
    for key, value in re.findall(r"(?m)^([a-z][a-z0-9_]*)[ \t]*=[ \t]*([-+.Ee0-9]+)", output):
        if key in required or key in optional:
            if key in values:
                raise ValueError(f"Duplicate ngspice measurement {key}")
            values[key] = float(value)
    missing = set(required) - values.keys()
    if missing or not all(math.isfinite(v) for v in values.values()):
        raise ValueError(f"Missing or non-finite ngspice measurements: {sorted(missing)}\n{output[-700:]}")
    for key in sorted(set(optional) - values.keys()):
        values[key] = None
    for key in CURRENT_KEYS:  # positive = current delivered by the VIN source
        if key in values:
            values[key] = -values[key]
    return values


def last_entry_before_load(m, load_on):
    """Time VOUT last rose through 4.5 V before the load, None if it did not
    enter the band (or left it and had not returned) by then.

    The deck records the first and the last 4.5 V crossings of the whole
    run. When the last rise precedes the load it is the entry; otherwise the
    output never fell below 4.5 V before the load only if the last fall also
    comes later (or never), in which case the first rise is the entry.
    """
    first, last, fall = m["t_rise_first"], m["t_rise_last"], m["t_fall_last"]
    if first is None:
        return None
    if last is not None and last < load_on:
        return last
    if fall is None or fall >= load_on:
        return first
    return None


def derive(record, timeline):
    """Band entry, hold, efficiency, PGOOD threshold and the pass/fail checks."""
    m, out = record["measurements"], {}
    point = Point.parse(record["point"])
    if "vout_pgood_rise" in m:
        return {"pgood_rise_v": m["vout_pgood_rise"], "pgood_fall_v": m["vout_pgood_fall"],
                "ref_v": m["ref_v"], "divider_ratio": (m["vout_pgood_rise"] + m["vout_pgood_fall"]) / 2 / m["ref_v"]}
    if "standby_input_a" in m:
        return {"idle_power_w": point.vin * m["standby_input_a"]}
    load_on = timeline["load_on_s"]
    entry = last_entry_before_load(m, load_on)
    out["band_entry_us"] = None if entry is None else (entry - m["t_en_half"]) * 1e6
    # The soft-start control feeds the drivers from a bench source, so its
    # VIN current is not the design's input power.
    on_bench_rail = record["variant"] == "soft_start"
    out["idle_power_w"] = None if on_bench_rail else point.vin * m["idle_input_a"]
    power_in = 0 if on_bench_rail else point.vin * m["loaded_input_a"]
    out["eta_pct"] = 100 * LOAD_A * (m["settled_min"] + m["settled_max"]) / 2 / power_in if power_in > 0 else None
    periods = [m[k] for k in ("twenty_clka", "twenty_clkb") if m.get(k)]
    out["fclk_mhz"] = 20 / max(periods) / 1e6 if periods else None
    out["pgood_threshold_v"] = m["vout_at_pgood"]
    checks = {
        "s4_entry_and_hold": bool(entry is not None and entry - m["t_en_half"] <= STARTUP_MAX_S
                                  and (m["t_above_5v5"] is None or m["t_above_5v5"] >= load_on)
                                  and m["idle_min"] >= BAND[0] and m["idle_max"] <= BAND[1]),
        "s2_loaded_band": bool(m["hold_min"] >= BAND[0] and m["hold_max"] <= BAND[1]),
        "s5_ripple": bool(m["ripple_pp"] <= RIPPLE_MAX_V),
        "pgood_low_until_4v5": bool((m["vout_at_pgood"] is None and m["pgood_high"] < 1.5)
                                    or m["vout_at_pgood"] >= BAND[0]),
    }
    if "release_max" in m:
        checks["s8_release"] = bool(m["release_max"] <= BAND[1] and m["post_max"] <= BAND[1])
    out["checks"] = checks
    out["s6_pass"] = not record["exceedances"]
    return out


def make_record(unit_id, point, measurements, pairs, timeline, deck_sha256=None):
    candidate, sentinel, variant = parse_unit(unit_id)
    record = {"id": unit_id, "candidate": candidate, "sentinel": sentinel, "variant": variant,
              "point": point.key(), "deck_sha256": deck_sha256,
              "measurements": measurements, **pairs.stress(measurements)}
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
            "band_entry_max_us": max((r["derived"]["band_entry_us"] for r in shunt
                                      if r["derived"]["band_entry_us"] is not None), default=None),
            "s6_exceedances": sum(len(r["exceedances"]) for r in shunt),
            "thin_oxide_max_v": _max_metric(shunt, "03v3", [t for t, _, _ in TERMINALS]),
            "thick_oxide_max_v": _max_metric(shunt, "06v0", [t for t, _, _ in TERMINALS]),
            "forward_junction_max_v": max(forward),
            "s2_pass_sentinels": sum(r["derived"]["checks"]["s2_loaded_band"] for r in shunt),
            "s8_release_pass_sentinels": sum(r["derived"]["checks"].get("s8_release", False) for r in shunt),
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


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def render(destination, only=None, timeline=None):
    destination = Path(destination)
    decks = destination / "decks"
    decks.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(DESIGN_NETLIST, decks / DESIGN_NETLIST.name)
    manifest = []
    for unit, candidate, sentinel, variant in unit_ids():
        if only and unit not in only:
            continue
        deck, *_ = build_deck(candidate, Point(*SENTINELS[sentinel]), variant, timeline)
        (decks / f"{unit}.cir").write_text(deck)
        manifest.append({"id": unit, "deck": f"decks/{unit}.cir", "inputs": ["decks/charge_pump.spice"],
                         "outputs": [], "timeout_s": 3000})
    request = {
        "backend": "batch", "engine": "ngspice", "models": {"pdk": PDK_VARIANT},
        "decks": manifest,
        "options": {"max_workers": 4, "timeout_s": 3000},
        "batch": {"job_timeout_s": 3400, "capacity_wait_s": 600, "max_units_per_job": 4,
                  "max_concurrent_jobs": 3},
    }
    (destination / "request.json").write_text(json.dumps(request, indent=2) + "\n")
    return request


def record_from_log(unit_id, log, timeline=None):
    candidate, sentinel, variant = parse_unit(unit_id)
    point = Point(*SENTINELS[sentinel])
    timeline = timeline or (PGOOD_TIMELINE if candidate == "pgood_dc" else FULL_TIMELINE)
    deck, pairs, required, optional = build_deck(candidate, point, variant, timeline)
    measurements = read_measurements(log, required, optional)
    if not math.isclose(measurements["end_time"], timeline["tstop_s"], abs_tol=1e-15):
        raise ValueError(f"{unit_id}: incomplete transient, end_time {measurements['end_time']}")
    return make_record(unit_id, point, measurements, pairs, timeline,
                       deck_sha256=hashlib.sha256(deck.encode()).hexdigest())


def run_unit(unit_id, timeline=None):
    """Run one deck locally: a probe, never the matrix. Returns (record, log)."""
    if unit_id not in {u for u, *_ in unit_ids()}:
        raise ValueError(f"unknown unit {unit_id}")
    candidate, sentinel, variant = parse_unit(unit_id)
    point = Point(*SENTINELS[sentinel])
    deck, *_ = build_deck(candidate, point, variant, timeline)
    install = pdk.find_pdk(SIM)
    if (install.variant, install.version) != (PDK_VARIANT, "open_pdks " + PDK_REV):
        raise RuntimeError(f"expected {PDK_VARIANT} at open_pdks {PDK_REV}, found {install.provenance()}")
    models = install.path / NGSPICE_LIB
    if {n: sha256(models / n) for n in MODEL_SHA} != MODEL_SHA:
        raise RuntimeError("GF180D model hashes differ from the pinned models")
    env = dict(os.environ, PDK_ROOT=str(install.path.parent))
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copyfile(DESIGN_NETLIST, Path(tmp) / "charge_pump.spice")
        (Path(tmp) / "bench.cir").write_text(deck)
        result = subprocess.run(["ngspice", "-b", "bench.cir"], cwd=tmp, capture_output=True,
                                text=True, env=env, check=False)
    log = result.stdout + "\n" + result.stderr
    if result.returncode or "timestep too small" in log.lower() or "fatal error" in log.lower():
        raise RuntimeError(log[-1800:])
    return record_from_log(unit_id, log, timeline), log


def collect(run_dir=None):
    prior = json.loads(RECORD.read_text(), object_pairs_hook=no_duplicate_keys) if RECORD.exists() else None
    prior_rows = {row["id"]: row for row in prior["records"]} if prior else {}
    fresh = {}
    LOGS.mkdir(parents=True, exist_ok=True)
    if run_dir is not None:
        report = json.loads((Path(run_dir) / "report.json").read_text(), object_pairs_hook=no_duplicate_keys)
        if report.get("mode") != "decks":
            raise SystemExit("not a klt sim deck-list report")
        base = Path(run_dir)
        for unit in report["units"]:
            if unit["status"] != "pass":
                raise SystemExit(f"{unit['id']}: {unit['status']} {unit.get('diagnostics')}")
            log = (base / unit["stdout"]).read_bytes() + (base / unit["stderr"]).read_bytes()
            # mtime=0 keeps the archive bytes reproducible across collections
            with open(LOGS / f"{unit['id']}.log.gz", "wb") as raw, \
                    gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as handle:
                handle.write(log)
            fresh[unit["id"]] = (log, unit.get("engine_version"))
    expected = [uid for uid, *_ in unit_ids()]
    records = []
    for uid in expected:
        if uid in fresh:
            log, engine_version = fresh[uid]
        else:
            with gzip.open(LOGS / f"{uid}.log.gz", "rb") as handle:
                log = handle.read()
            engine_version = prior_rows[uid]["fleet_engine_version"]
        row = record_from_log(uid, log.decode())
        row["log_sha256"] = hashlib.sha256(log).hexdigest()
        row["fleet_engine_version"] = engine_version
        records.append(row)
    if run_dir is not None:
        environment = report.get("environment", {})
        remote = environment.get("remote") or {}
        shards = remote.get("shards") or remote.get("fleet") or ([remote] if remote.get("job_id") else [])
        new_jobs = [shard.get("job_id") for shard in shards if shard.get("job_id")]
        new_types = {shard.get("instance_type") for shard in shards if shard.get("instance_type")}
        if set(fresh) == set(expected) or prior is None:
            fleet = {
                "provider": remote.get("provider"), "image_profile": remote.get("image_profile"),
                "job_ids": new_jobs,
                "instance_types": sorted(new_types),
                "runner_klt_version": remote.get("runner_klt_version") or environment.get("klt_version"),
                "models_lib_comparison": remote.get("models_lib_comparison"),
            }
            engine_name = f"ngspice-{environment.get('engine_version')}"
        else:
            prior_fleet = prior["environment"]["fleet"]
            job_ids = list(prior_fleet.get("job_ids", []))
            for job_id in new_jobs:
                if job_id not in job_ids:
                    job_ids.append(job_id)
            fleet = {
                **prior_fleet,
                "job_ids": job_ids,
                "instance_types": sorted(set(prior_fleet.get("instance_types", [])) | new_types),
            }
            engine_name = prior["environment"]["engine"]
    else:
        if prior is None:
            raise SystemExit("collect without a run directory requires an existing comparison record")
        fleet = prior["environment"]["fleet"]
        engine_name = prior["environment"]["engine"]
    document = {
        "schema_version": 1,
        "description": "Dickson versus cross-coupled charge pumps at sentinel corners on the pinned GF180D models",
        "spec": {"source": "PR #6 spec/0001-target-spec.md @ 06ee017 (proposed rows)",
                 "band_v": list(BAND), "ripple_max_v": RIPPLE_MAX_V, "startup_max_s": STARTUP_MAX_S,
                 "s6_bounds_v": S6},
        "environment": {
            "engine": engine_name,
            "pdk": {"variant": PDK_VARIANT, "revision": PDK_REV, "model_sha256": MODEL_SHA,
                    "note": "model hashes verified on the submitting host; the fleet image is selected by "
                            "models.pdk and the runner did not report its model hashes"},
            "backend": "klt sim deck list on the batch fleet (--wait-for-capacity 600, 4 decks per job)",
            "fleet": fleet,
        },
        "timeline": {k: (list(v) if isinstance(v, tuple) else v) for k, v in FULL_TIMELINE.items()},
        "pgood_timeline": {k: (list(v) if isinstance(v, tuple) else v) for k, v in PGOOD_TIMELINE.items()},
        "load_ma": LOAD_A * 1e3, "step_ns": 0.2,
        "sentinels": {name: Point(*values).key() for name, values in SENTINELS.items()},
        "candidates": CANDIDATE_NOTES,
        "inputs": {"design_netlist_sha256": sha256(DESIGN_NETLIST),
                   "compare_sha256": sha256(Path(__file__).resolve()), "model_sha256": MODEL_SHA},
        "baseline": baseline_figures(),
        "records": records,
        "summary": summarize(records),
    }
    RECORD.write_text(json.dumps(document, indent=2, allow_nan=False) + "\n")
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
    return lines


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("render", "collect", "figures", "probe"))
    parser.add_argument("path", type=Path, nargs="?",
                        help="render: output directory; collect: the klt sim run directory")
    parser.add_argument("--unit", action="append", help="render/probe only these unit ids")
    parser.add_argument("--short", action="store_true", help="probe: use the short timeline")
    args = parser.parse_args(argv)
    if args.command == "render":
        request = render(args.path, args.unit)
        print(f"{len(request['decks'])} decks in {Path(args.path) / 'decks'}")
    elif args.command == "collect":
        document = collect(args.path)
        print(f"{len(document['records'])} records -> {RECORD}")
    elif args.command == "figures":
        print("\n".join(key_figures(json.loads(RECORD.read_text(), object_pairs_hook=no_duplicate_keys))))
    else:
        if not args.unit:
            parser.error("probe needs --unit UNIT_ID")
        record, _ = run_unit(args.unit[0], SHORT_TIMELINE if args.short else None)
        print(json.dumps(record, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
