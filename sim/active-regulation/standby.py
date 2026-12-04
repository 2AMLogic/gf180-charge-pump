"""EN-low standby current and EN-low -> EN-high recovery of the EN-gated candidate (#144).

``EN`` gates the ring oscillator alone today, and ``regulators.spice`` stays
biased from ``VIN``, so the disabled pump still feeds the bandgap and both
error amplifiers. This bench measures a proposed EN-low bias cut applied to
the committed candidate without editing it: :func:`gated` derives the gated
regulators and circuit from the pinned parents by exact-line replacement, the
variant mechanism ``screen.deck`` already uses, so every committed record, the
layout record and ``design/charge_pump.spice`` keep their hashes. The cut

* switches the sources of the bandgap, its OTA tail and both ``otan`` error
  amplifiers to a gated rail ``vbg`` behind a 3.3 V PMOS header,
* leaves those PMOS bodies on ``VIN``, so no body junction is forward-biased
  when the rail collapses, and bleeds the rail to ground through 1 MOhm,
* pulls the pass-device gate to ``VIN`` and opens a series switch between that
  gate and the driver error amplifier, so the driver rail is off and the dead
  amplifier cannot conduct the pull-up into the gated rail, and
* sequences both EN edges through an RC on the inverted EN: the bias starts
  before the ring is released, and the ring enable and the driver rail go away
  before the bias does. Without the sequencing the shunt is not ready when the
  pump restarts and VOUT peaks above 6 V at nominal.

Three 0 V sources split the header current by block. One deck is one unit at
zero load: EN low at power-up (cold standby), EN high at 1 us (recovery A from
a discharged reservoir), EN low at 11 us (the disable transient from enabled
idle with VOUT precharged), EN high at 41 us (recovery B from the reservoir's
EN-low state), to 51 us. It measures the settled input current in both EN
states, the enabled idle split, the reservoir droop and both recoveries into
the S4 band, and screens every terminal pair over the whole transient, the
disable and both recoveries included, against the S6 bounds.

The 135-corner grid runs on the batch fleet as one ``klt sim`` deck list with
the halved-step refinements of the sentinel corners beside it, never as a
local loop; one corner may run locally as a probe (``probe --vin 3.3``):

    python3 sim/active-regulation/standby.py render /tmp/pump-standby
    klt sim /tmp/pump-standby/request.json --backend batch \\
        --wait-for-capacity 600 --max-units-per-job 4 \\
        -o /tmp/pump-standby/run --report-out /tmp/pump-standby/run/report.json
    python3 sim/active-regulation/standby.py collect /tmp/pump-standby/run

``collect`` writes the append-only record for the selected ``--variant`` (default ``measured``,
``records/standby-measured.json`` and ``records/standby-measured-logs/``; ``--variant base``
writes ``records/standby.json`` and ``records/standby-logs/``; ``--variant clamped`` writes
``records/standby-clamped.json`` and ``records/standby-clamped-logs/``).
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import sys
import tempfile
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM = HERE.parent
sys.path.insert(0, str(HERE))
import screen
from screen import MODEL_SHA, ORIGINAL, REGULATORS, replace_once
from demo_variant import ASSUME

sys.path.insert(0, str(SIM))
from harness.ngspice_screen import (
    FLEET_MODELS,
    SENTINEL_POINTS,
    Point,
    VINS,
    collect_unit_provenance,
    corner_header,
    fleet_environment,
    load_deck_report,
    pdk_pin,
    read_measurements,
    render_deck_request,
    run_spice,
    s9_points,
    single_fleet_engine,
    verify_pdk,
)
from harness.voltage_grading import below_ceiling_with_tolerance
from harness.terminal_stress import (
    FORWARD_METRICS, MOS_MIM_PNP_BOUNDS as S6, TerminalPairs, inventory, score_stress, voltage,
)

RECORDS = HERE / "records"
OUTPUT = RECORDS / "standby.json"
LOGS = RECORDS / "standby-logs"
#: The #155 records supersede ``standby.json`` for the excursion mechanism (which stays, append-only):
#: ``base`` is the committed record's cut; ``measured`` (the default) is that same unchanged cut with
#: whole-transient min/max of the excursion nets added; ``clamped`` is the unadopted containment attempt.
BASE, MEASURED, CLAMPED = "base", "measured", "clamped"
VARIANT_OUTPUT = {BASE: OUTPUT, MEASURED: RECORDS / "standby-measured.json", CLAMPED: RECORDS / "standby-clamped.json"}
VARIANT_LOGS = {BASE: LOGS, MEASURED: RECORDS / "standby-measured-logs", CLAMPED: RECORDS / "standby-clamped-logs"}
MODELS = FLEET_MODELS

#: Stimulus (us): EN rises into a discharged reservoir, falls from enabled idle, rises again.
ENABLE_A, DISABLE, ENABLE_B, END = 1.0, 11.0, 41.0, 51.0
#: Measurement windows (us): settled cold standby, enabled idle, settled warm standby.
COLD = (ENABLE_A / 2, ENABLE_A)
IDLE = (DISABLE - 2, DISABLE)
WARM = (ENABLE_B - 10, ENABLE_B)
#: Recovery probes (us after the EN edge): VOUT must be inside the S4 band from each of these to the end.
#: Proposed S4 bounds scored against (spec/0001-target-spec.md, as topology-compare/compare.py scores them).
BAND = (4.5, 5.5)
STARTUP_MAX_S = 10e-6


def stress(pairs, result, bounds=S6):
    """Remove the printed extrema from ``result`` and score them against the S6 bounds."""
    scored = score_stress(pairs, result, bounds, families=("03v3", "06v0"))
    return {**scored, **{k: list(scored[k]) for k in ("max_mim_v", "max_pnp_eb_v", "max_pnp_be_v")}}


RECOVERY_PROBES_US = (1.0, 5.0, STARTUP_MAX_S * 1e6)
STEP_NS = 0.2
REFINED_NS = 0.1
NOMINAL = SENTINEL_POINTS["nominal"]
UNIT_TIMEOUT_S = 3000
JOB_TIMEOUT_S = 3400
MAX_CONCURRENT_JOBS = 10
#: Exceedances spec 0001's S6 row already lists for the committed candidate: (model, metric, instance prefix).
PREEXISTING = (
    ("nfet_06v0", "db_forward", "xn1.xm"), ("nfet_06v0", "db_forward", "xn2.xm"),
    ("pfet_03v3", "ds", "xsh.xerr."), ("pfet_03v3", "db", "xsh.xerr."),
)

#: Exact-line edits of the EN-low bias cut, applied in order to the regulators text, then the circuit.
REGULATOR_EDITS = (
    (".subckt ota plus minus out vin params: tail=6", ".subckt ota plus minus out vin vbg params: tail=6"),
    ("xtail vin s poly units={tail}", "xtail vbg s poly units={tail}"),
    (".subckt bandgap vin ref", ".subckt bandgap vin vbg ref"),
    ("xctl small ptat err vin ota tail=10", "xctl small ptat err vin vbg ota tail=10"),
    ("xpd gate err vin vin mp3 width=8u len=1u", "xpd gate err vbg vin mp3 width=8u len=1u"),
    ("xp1 small gate vin vin mp3 width=8u len=2u", "xp1 small gate vbg vin mp3 width=8u len=2u"),
    ("xp2 ptat gate vin vin mp3 width=8u len=2u", "xp2 ptat gate vbg vin mp3 width=8u len=2u"),
    ("xp3 ref gate vin vin mp3 width=8u len=2u", "xp3 ref gate vbg vin mp3 width=8u len=2u"),
    (".subckt otan plus minus out vin params: tail=1.5", ".subckt otan plus minus out vin vbg params: tail=1.5"),
    ("xp1 m m vin vin mp3 width=60u len=1u", "xp1 m m vbg vin mp3 width=60u len=1u"),
    ("xp2 out m vin vin mp3 width=60u len=1u", "xp2 out m vbg vin mp3 width=60u len=1u"),
    (".subckt regdriver vin ref vr", ".subckt regdriver vin vbg en en_n ref vr"),
    ("xerr fb ref pg vin otan tail=1.25", "xerr fb ref apg vin vbg otan tail=1.25"),
    ("xpass vr pg vin vin mp3 width=40u len=.28u copies=40",
     ("xsw pg en_n apg vin mp3 width=20u len=.6u\n"
      "xpass vr pg vin vin mp3 width=40u len=.28u copies=40\n"
      "xpup pg en vin vin mp3 width=40u len=.6u")),
    (".subckt regshunt vin ref vout", ".subckt regshunt vin vbg ref vout"),
    ("xerr fb ref gate vin otan tail=.8", "xerr fb ref gate vin vbg otan tail=.8"),
)
#: The #155 containment, as exact-line changes to the edits above (the committed record
#: ``standby.json`` and its logs are the unchanged cut and stay reproducible with ``variant="base"``):
#: a 6 V series switch, so the pass-gate overshoot above VIN is inside its rating, and a clamp on
#: the shunt error-amplifier output released with the early EN edge.
CLAMPED_REGULATOR_SWAPS = (
    ("xsw pg en_n apg vin mp3 width=20u len=.6u", "xsw pg en_n apg vin p6 w=40u fingers=4"),
    (".subckt regshunt vin vbg ref vout", ".subckt regshunt vin vbg en_n ref vout"),
    ("xerr fb ref gate vin vbg otan tail=.8",
     "xerr fb ref gate vin vbg otan tail=.8\nxclg gate en_n 0 0 n6 w=10u fingers=1"),
)
CLAMPED_CIRCUIT_SWAPS = (("xsh vin bgsh ref sh regshunt", "xsh vin bgsh en_n0 ref sh regshunt"),)
#: The devices the cut adds: an EN inverter and RC sequencing node, the delayed ring enable,
#: the header, a 1 MOhm rail bleed, and three 0 V sources splitting the header current.
ADDED = (
    "* EN-low bias cut (#144): the bias leads the ring on both EN edges through an RC on the",
    "* inverted EN; a PMOS header switches the bias rail (bodies kept on VIN), a 1 MOhm bleed",
    "* defines that rail with EN low, and 0 V sources split the header current by block.",
    "xinvn en en_n0 vin inv3",
    "xrn en_n0 en_n poly units=470",
    "xbyp en_n en_n en_n0 vin mp3 width=10u len=.6u",
    "xcn en_n 0 cap_mim_2f0_m4m5_noshield c_length=40u c_width=40u m=2",
    "xosc en_n en_d vin inv3 copies=5",
    "xhdr vbg en_n vin vin mp3 width=40u len=.28u copies=24",
    "xpdn vbg 0 poly units=1000",
    "vbref vbg bgref 0",
    "vbdrv vbg bgdrv 0",
    "vbsh vbg bgsh 0",
)
CIRCUIT_EDITS = (
    ("xdrv vin ref drv regdriver", "xdrv vin bgdrv en en_n ref drv regdriver"),
    ("xref vin ref bandgap", "xref vin bgref ref bandgap"),
    ("xsh vin ref sh regshunt", "xsh vin bgsh ref sh regshunt"),
    ("xnand2 nstack en 0 0 n6 w=8u", "xnand2 nstack en_d 0 0 n6 w=8u"),
    ("xpand2 r0 en vr vr p6", "xpand2 r0 en_d vr vr p6"),
    ("ven en 0 pwl(0 0 100n 0 102n {driver_v})",
     "ven en 0 pwl(0 0 1u 0 1.002u {driver_v} 11u {driver_v} 11.002u 0 41u 0 41.002u {driver_v})"),
    ("iload out 0 pwl(0 0 2u 0 12u 10m 22u 10m 22.1u 0)", "iload out 0 0"),
)
STIMULUS = {
    "enable_a_us": ENABLE_A, "disable_us": DISABLE, "enable_b_us": ENABLE_B, "end_us": END,
    "en_edge_ns": 2, "load_a": 0, "en_high_v": "input_v", "en_low_v": 0,
    "cold_standby_window_us": list(COLD), "enabled_idle_window_us": list(IDLE),
    "warm_standby_window_us": list(WARM), "recovery_probes_us": list(RECOVERY_PROBES_US),
}
CURRENTS = (
    ("isupply", "-i(vinput)"), ("idriver", "i(vdriver)"), ("ishunt", "i(vshunt)"),
    ("ibandgap", "i(vbref)"), ("idriverbias", "i(vbdrv)"), ("ishuntbias", "i(vbsh)"),
)
#: Nets whose whole-transient min and max are recorded (#155): the gated rail, the driver
#: error-amplifier output behind the series switch, the pass gate, and the shunt amplifier output.
EXCURSION_NETS = (("vbg", "vbg"), ("drv_amp_out", "xdrv.apg"), ("drv_pass_gate", "xdrv.pg"), ("shunt_gate", "xsh.gate"))
#: Per-edge windows (us) of the same nets: power-up and recovery A, the disable, recovery B.
EXCURSION_EDGES = (("up_a", (0, DISABLE)), ("disable", (DISABLE, ENABLE_B)), ("up_b", (ENABLE_B, END)))
#: The clamp on the gated rail added by the containment: an NMOS held on by the inverted EN, so the
#: rail cannot be coupled below ground by the header's turn-on edge.
CLAMPED_ADDED = ("* #155 containment: a 6 V NMOS clamp holds the gated rail at ground until the header edge.",
                 "xclp vbg en_n 0 0 n6 w=20u fingers=2")
BIAS_KEYS = (("bgp", "ibandgap"), ("drvbias", "idriverbias"), ("shbias", "ishuntbias"))


def apply(text, edits):
    for old, new in edits:
        text = replace_once(text, old, new)
    return text


def added(variant=MEASURED):
    return ADDED + CLAMPED_ADDED if variant == CLAMPED else ADDED


def regulator_edits(variant=MEASURED):
    return REGULATOR_EDITS + CLAMPED_REGULATOR_SWAPS if variant == CLAMPED else REGULATOR_EDITS


def circuit_edits(variant=MEASURED):
    return CIRCUIT_EDITS + CLAMPED_CIRCUIT_SWAPS if variant == CLAMPED else CIRCUIT_EDITS


def gated(variant=MEASURED):
    """The EN-gated ``(regulators, circuit)`` texts derived from the pinned parents.

    ``variant="base"`` and the default ``variant="measured"`` are the unchanged cut of the committed
    ``standby.json`` record (#144); ``variant="clamped"`` adds the unadopted #155 containment attempt.
    """
    regulators = apply(REGULATORS.read_text(), regulator_edits(variant))
    circuit = apply(screen.integrated(), circuit_edits(variant)) + "\n" + "\n".join(added(variant))
    return regulators, circuit


def header(point, models, regulators):
    params = (f"input_v={point.vin}", f"driver_v={point.vin}", "wire_c=5f", "delay_side=8u")
    return "\n".join(
        [*corner_header("EN-gated GF180D charge pump: standby and recovery", point, models, params=params), regulators]
    )


def points():
    """All 135 S9 corners, the order of ``cold_start.py --full``."""
    return s9_points()


def slug(point, step_ns=STEP_NS):
    return point.slug() if step_ns == STEP_NS else point.slug(f"{step_ns}ns")


def measurements(point, variant=MEASURED):
    """The ``(required, optional)`` measurement keys and the control lines that print them."""
    lines = [f"let {vector} = {expression}" for vector, expression in CURRENTS]
    required, optional = [], []

    def window(key, op, vector, span):
        required.append(key)
        return f"meas tran {key} {op} {vector} from={span[0]:g}u to={span[1]:g}u"
    lines.append(window("cold_standby_a", "avg", "isupply", COLD))
    lines.append(window("cold_standby_max_a", "max", "isupply", COLD))
    lines.append(window("enabled_idle_a", "avg", "isupply", IDLE))
    lines.append(window("enabled_driver_a", "avg", "idriver", IDLE))
    lines.append(window("enabled_shunt_a", "avg", "ishunt", IDLE))
    for name, vector in BIAS_KEYS:
        lines.append(window(f"cold_standby_{name}_a", "avg", vector, COLD))
        lines.append(window(f"enabled_{name}_a", "avg", vector, IDLE))
        lines.append(window(f"warm_standby_{name}_a", "avg", vector, WARM))
    for net in ("vin", "out", "ref", "vr", "vbg"):
        lines.append(window(f"enabled_{net}_v", "avg", f"v({net})", IDLE))
    lines.append(window("disable_peak_a", "max", "isupply", (DISABLE, WARM[0])))
    lines.append(window("standby_out_min_v", "min", "v(out)", (DISABLE, ENABLE_B)))
    lines.append(window("standby_out_max_v", "max", "v(out)", (DISABLE, ENABLE_B)))
    lines.append(window("standby_out_end_v", "avg", "v(out)", (ENABLE_B - 0.5, ENABLE_B)))
    lines.append(window("warm_standby_a", "avg", "isupply", WARM))
    lines.append(window("warm_standby_max_a", "max", "isupply", WARM))
    for net in ("ref", "vr", "vbg"):
        lines.append(window(f"warm_standby_{net}_v", "avg", f"v({net})", WARM))
    lines.append(window("all_out_max_v", "max", "v(out)", (0, END)))
    for name, net in EXCURSION_NETS if variant != BASE else ():
        for op in ("min", "max"):
            lines.append(window(f"all_{name}_{op}_v", op, f"v({net})", (0, END)))
            for edge, span in EXCURSION_EDGES:
                lines.append(window(f"{edge}_{name}_{op}_v", op, f"v({net})", span))
    for label, enable, stop in (("recovery_a", ENABLE_A, DISABLE), ("recovery_b", ENABLE_B, END)):
        start = enable - 0.1
        optional.append(f"{label}_enter_s")
        lines.append(f"meas tran {label}_enter_s trig v(en) val={point.vin / 2:.6g} rise=1 td={start:g}u "
                     f"targ v(out) val={BAND[0]:g} rise=1 td={start:g}u")
        for probe in RECOVERY_PROBES_US:
            for op in ("min", "max"):
                lines.append(window(f"{label}_{probe:g}us_{op}_v", op, "v(out)", (enable + probe, stop)))
        lines.append(window(f"{label}_peak_v", "max", "v(out)", (enable, stop)))
    return required, optional, lines


def deck(point, models, step_ns=STEP_NS, variant=MEASURED):
    """One self-contained deck: (deck text, terminal pairs, required keys, optional keys)."""
    regulators, circuit = gated(variant)
    pairs = TerminalPairs.of(regulators, circuit, reverse_pnp=True)
    required, optional, lines = measurements(point, variant)
    extra = {n for _, n in EXCURSION_NETS} if variant != BASE else set()
    nodes = sorted(set(pairs.nodes) | {"en", "vin", "out", "vr", "ref", "clk", "clkb", "vbg"} | extra)
    commands = [
        ".control",
        "set numdgt=10",
        "save " + " ".join(voltage(n) for n in nodes) + " i(vinput) i(vdriver) i(vshunt) i(vbref) i(vbdrv) i(vbsh)",
        f"tran {step_ns}n {END:g}u 0 {step_ns}n",
        "let end_time = vecmax(time)",
        "print end_time",
        *lines,
        *pairs.lines,
        "quit",
        ".endc",
        ".end",
    ]
    text = "\n".join([header(point, models, regulators), circuit, *commands]) + "\n"
    return text, pairs, {"end_time", *required} | pairs.keys, set(optional)


def parse(point, step_ns, pairs, required, optional, output, *, bounds=S6):
    """Parse one run's log into its record row; an incomplete transient raises ``ValueError``."""
    try:
        result = read_measurements(output, required, optional)
    except ValueError as exc:
        raise ValueError(f"Incomplete {point.key()} standby transient: {exc}") from exc
    if not math.isclose(result["end_time"], END * 1e-6):
        raise ValueError(f"Incomplete {point.key()} transient, end_time {result['end_time']}\n{output[-700:]}")
    row = {"point": point.key(), "step_ns": step_ns, "measurements": result, **stress(pairs, result, bounds)}
    return {**row, **verdict(row)}


def verdict(row):
    """The S4 and S8 reading of one row: the 4.5 V entry after each EN edge and whether VOUT stayed in band.

    The stay check uses the probe windows ``[EN + P, end of recovery]`` for ``P`` in
    :data:`RECOVERY_PROBES_US`: nested windows, so in-band from the first probe at or after the
    entry means in band from there to the end. A corner that enters after the last full probe is
    checked at the window end alone and is labelled so.
    """
    result = row["measurements"]
    out = {}
    for label in ("recovery_a", "recovery_b"):
        entry = result[f"{label}_enter_s"]
        in_band = [
            bool(result[f"{label}_{probe:g}us_min_v"] >= BAND[0] and result[f"{label}_{probe:g}us_max_v"] <= BAND[1])
            for probe in RECOVERY_PROBES_US
        ]
        later = [(probe, ok) for probe, ok in zip(RECOVERY_PROBES_US, in_band)
                 if entry is not None and probe * 1e-6 >= entry]
        out[label] = {
            "enter_s": entry,
            "enter_inside_s4": entry is not None and entry <= STARTUP_MAX_S,
            "in_band_from_probe_us": [probe for probe, ok in zip(RECOVERY_PROBES_US, in_band) if ok],
            "stay_checked_from_us": later[0][0] if later else None,
            "stay_check": "window" if later and later[0][0] < RECOVERY_PROBES_US[-1] else ("end_point" if later else "none"),
            "recovery_window_pass": bool(later) and all(ok for _, ok in later),
            # Each fixed window ends within 10 us of EN. Neither can witness
            # 10 us continuously in band after entry on a discharged start.
            "s4": None,
            "peak_v": result[f"{label}_peak_v"],
        }
    listed = lambda e: any(e["model"] == m and e["metric"] == k and e["instance"].startswith(p)
                          for m, k, p in PREEXISTING)
    fresh = [e for e in row["exceedances"] if not listed(e)]
    # None: the single-run peak lies within the solver tolerance term of 5.5 V.
    out["s8"] = below_ceiling_with_tolerance(result["all_out_max_v"], BAND[1])
    out["s6_exceedances"] = len(row["exceedances"])
    out["s6_listed_exceedances"] = [e for e in row["exceedances"] if listed(e)]
    out["s6_unlisted_exceedances"] = fresh
    return out


def unit(point, step_ns, variant=MEASURED):
    text, pairs, required, optional = deck(point, MODELS, step_ns, variant)
    return {
        "id": f"standby-{slug(point, step_ns)}", "point": point.key(), "step_ns": step_ns, "text": text,
        "parse": lambda folder, log: parse(point, step_ns, pairs, required, optional, log),
        "inputs": [], "outputs": [], "timeout_s": UNIT_TIMEOUT_S if step_ns == STEP_NS else 2 * UNIT_TIMEOUT_S,
    }


def plan(variant=MEASURED):
    """Every unit in record order: the 135-corner grid at the committed step, then the sentinel refinements."""
    return [unit(p, STEP_NS, variant) for p in points()] + [unit(p, REFINED_NS, variant) for p in SENTINEL_POINTS.values()]


def render(destination, skip=None, variant=MEASURED):
    """Write the deck list into ``destination``; ``skip`` names unit ids an earlier run already passed."""
    units = [u for u in plan(variant) if u["id"] not in (skip or set())]
    return render_deck_request(destination, units, timeout_s=UNIT_TIMEOUT_S, job_timeout_s=JOB_TIMEOUT_S,
                               max_concurrent_jobs=MAX_CONCURRENT_JOBS)


def passed(run_dir, variant=MEASURED):
    """The unit ids a deck-list run passed, with their parsed rows and provenance."""
    base = Path(run_dir)
    report = load_deck_report(base)
    planned = {u["id"]: u for u in plan(variant)}
    rows = {}
    logs = VARIANT_LOGS[variant]
    logs.mkdir(parents=True, exist_ok=True)
    for ran in report["units"]:
        u = planned[ran["id"]]
        if ran["status"] != "pass":
            continue
        log, provenance = collect_unit_provenance(base, ran, u["text"], logs)
        rows[ran["id"]] = (u["parse"](base / ran["id"], log.decode()), provenance)
    return rows, report


def collect(run_dirs, output=None, variant=MEASURED):
    """Turn one or more deck-list runs (later runs retry what earlier ones could not place) into the record."""
    run_dirs = [run_dirs] if isinstance(run_dirs, (str, Path)) else list(run_dirs)
    output = output or VARIANT_OUTPUT[variant]
    planned = {u["id"]: u for u in plan(variant)}
    collected, environment, engines, runs = {}, None, set(), []
    for run_dir in run_dirs:
        rows, report = passed(run_dir, variant)
        if environment is None:
            environment = fleet_environment(report, MODEL_SHA, pdk_revision=pdk_pin())
        collected.update(rows)
        runs.append((str(Path(run_dir)), report))
    if sorted(collected) != sorted(planned):
        missing = sorted(set(planned) - set(collected))
        raise SystemExit(f"{len(missing)} units did not pass in any run, e.g. {missing[:4]}")
    rows, refined = [], []
    for uid, (row, provenance) in collected.items():
        row.update(provenance)
        engines.add(provenance["fleet_engine_version"])
        (rows if planned[uid]["step_ns"] == STEP_NS else refined).append(row)
    engine = single_fleet_engine(engines)
    by_point = {row["point"]: row for row in rows}
    if len(by_point) != 135 or len(rows) != 135:
        raise SystemExit(f"expected 135 grid rows, found {len(rows)}")
    ordered = [by_point[p.key()] for p in points()]
    refined = {row["point"]: row for row in refined}
    regulators, circuit = gated(variant)
    document = {
        "variant": variant,
        "supersedes": None if variant == BASE else {
            "record": "records/standby.json",
            "reason": ("the same 135-corner plan and halved-step sentinels, with the whole-transient min and max of "
                       "the gated rail and the amplifier outputs added" + (
                           "; the circuit is the committed cut, unchanged" if variant == MEASURED else
                           "; the circuit adds the #155 containment (clamps, 6 V series switch)")),
        },
        "ngspice": engine,
        "model_sha256": MODEL_SHA,
        "core_sha256": sha256(ORIGINAL.read_bytes()).hexdigest(),
        "regulator_sha256": sha256(REGULATORS.read_bytes()).hexdigest(),
        "en_gate": {
            "sha256": sha256((regulators + "\n" + circuit).encode()).hexdigest(),
            "regulator_edits": [list(e) for e in regulator_edits(variant)],
            "circuit_edits": [list(e) for e in circuit_edits(variant)],
            "added": list(added(variant)),
        },
        "step_ns": STEP_NS,
        "stimulus": STIMULUS,
        "s4_max_s": STARTUP_MAX_S,
        "s4_band_v": list(BAND),
        "s6_bounds_v": S6,
        "s6_exceedances_listed_in_spec_0001": [list(e) for e in PREEXISTING],
        "order": "MOS/MIM/resistor/bipolar/temperature/input",
        "runs": [{"report": name, "passed": sum(1 for u in report["units"] if u["status"] == "pass"),
                  "units": len(report["units"])} for name, report in runs],
        "environment": environment,
        "area_delta": area_delta(variant),
        "summary": summary(ordered, variant),
        "convergence": convergence(ordered, refined),
        "records": ordered,
        "refined_records": [refined[p.key()] for p in SENTINEL_POINTS.values() if p.key() in refined],
    }
    Path(output).write_text(json.dumps(document, indent=2, allow_nan=False) + "\n")
    return document


def worst(rows, key, high=True):
    """The ``(point, value)`` of the row whose measurement ``key`` is largest (or smallest); ``None`` sorts last."""
    def value(row):
        v = row["measurements"][key]
        return (math.inf if high else -math.inf) if v is None else v

    row = (max if high else min)(rows, key=value)
    return {"point": row["point"], "value": row["measurements"][key]}


def summary(rows, variant=MEASURED):
    # As-run records used "s4" for the shorter recovery-window check.
    rows = [{**row, **verdict(row)} for row in rows]
    nominal = next(r for r in rows if r["point"] == NOMINAL.key())
    m = nominal["measurements"]

    def call(key):
        return {"nominal": m[key], "min": worst(rows, key, high=False), "max": worst(rows, key)}

    enabled = [r["measurements"]["enabled_idle_a"] for r in rows]
    cold = [r["measurements"]["cold_standby_a"] for r in rows]
    warm = [r["measurements"]["warm_standby_a"] for r in rows]
    counts, unlisted = {}, {}
    committed = {}
    for suite in ("pvt", "mim-cross"):
        for prior in json.loads((RECORDS / "reverse-pnp" / f"{suite}.json").read_text())["records"]:
            committed[prior["point"]] = prior["measurements"]["unloaded_input_a"]
    deltas = [(abs(r["measurements"]["enabled_idle_a"] - committed[r["point"]]) / committed[r["point"]], r["point"])
              for r in rows if r["point"] in committed]
    for row in rows:
        for item in row["exceedances"]:
            key = f"{item['model']}:{item['metric']}:{item['instance']}"
            count, peak = counts.get(key, (0, 0.0))
            counts[key] = (count + 1, max(peak, item["value_v"]))
            if item in row["s6_unlisted_exceedances"]:
                count, peak = unlisted.get(key, (0, 0.0))
                unlisted[key] = (count + 1, max(peak, item["value_v"]))
    excursions = {}
    if variant != BASE:
        for name, net in EXCURSION_NETS:
            excursions[name] = {"net": net}
            for op in ("min", "max"):
                excursions[name][f"all_{op}_v"] = worst(rows, f"all_{name}_{op}_v", high=op == "max")
                excursions[name][f"{op}_by_edge_v"] = {
                    edge: worst(rows, f"{edge}_{name}_{op}_v", high=op == "max") for edge, _ in EXCURSION_EDGES}
    return {
        **({"gated_rail_excursions": excursions} if variant != BASE else {}),
        "corners": len(rows),
        "enabled_idle_input_a": call("enabled_idle_a"),
        "enabled_idle_vs_committed_unloaded": {
            "corners": len(deltas), "max_rel_delta": {"value": max(deltas)[0], "point": max(deltas)[1]} if deltas else None,
            "by_vin_v": {str(vin): {"corners": sum(1 for d in deltas if d[1].endswith(f"{vin}V")),
                                    "max_rel_delta": max((d[0] for d in deltas if d[1].endswith(f"{vin}V")), default=None)}
                         for vin in VINS},
            "note": "committed unloaded_input_a (records/reverse-pnp/pvt.json, mim-cross.json, 23.5-24 us after "
                    "a 10 mA release) against enabled_idle_a here (9-11 us after EN, never loaded); same parents, "
                    "bias cut added. Where the driver rail has settled by 9 us the two agree (every 3.63 V input "
                    "within 0.4 %, nominal within 0.02 %); at corners near dropout the rail loop is still settling "
                    "in this window and the reading is a lower bound",
        },
        "cold_standby_input_a": call("cold_standby_a"),
        "warm_standby_input_a": call("warm_standby_a"),
        "cold_standby_max_input_a": call("cold_standby_max_a"),
        "warm_standby_max_input_a": call("warm_standby_max_a"),
        "enabled_idle_split_nominal_a": {
            "input": m["enabled_idle_a"], "driver_rail": m["enabled_driver_a"], "shunt": m["enabled_shunt_a"],
            "bandgap": m["enabled_bgp_a"], "driver_error_amplifier": m["enabled_drvbias_a"],
            "shunt_error_amplifier": m["enabled_shbias_a"],
        },
        "bias_cut_drop_nominal_v": m["enabled_vin_v"] - m["enabled_vbg_v"],
        "standby_over_enabled_ratio_max": max(cold) / min(enabled),
        "cold_standby_inside_1ua": sum(1 for v in cold if v <= 1e-6),
        "warm_standby_inside_1ua": sum(1 for v in warm if v <= 1e-6),
        "standby_out_end_v": {"nominal": m["standby_out_end_v"], "min": worst(rows, "standby_out_end_v", False),
                              "max": worst(rows, "standby_out_end_v")},
        "recovery_a_enter_s": {"nominal": m["recovery_a_enter_s"], "max": worst(rows, "recovery_a_enter_s")},
        "recovery_b_enter_s": {"nominal": m["recovery_b_enter_s"], "max": worst(rows, "recovery_b_enter_s")},
        "recovery_a_window_pass": sum(r["recovery_a"]["recovery_window_pass"] for r in rows),
        "recovery_b_window_pass": sum(r["recovery_b"]["recovery_window_pass"] for r in rows),
        "recovery_a_s4_pass": sum(1 for r in rows if r["recovery_a"]["s4"]),
        "recovery_b_s4_pass": sum(1 for r in rows if r["recovery_b"]["s4"]),
        "s8_pass": sum(1 for r in rows if r["s8"] is True),
        "all_out_max_v": worst(rows, "all_out_max_v"),
        "s6_exceedance_free_corners": sum(1 for r in rows if not r["exceedances"]),
        "s6_corners_without_unlisted_exceedance": sum(1 for r in rows if not r["s6_unlisted_exceedances"]),
        "s6_exceedances": {k: {"corners": v[0], "peak_v": v[1]} for k, v in sorted(counts.items())},
        "s6_unlisted_exceedances": {k: {"corners": v[0], "peak_v": v[1]} for k, v in sorted(unlisted.items())},
    }


def max_metric(row):
    """The largest S6 ratio (value over bound) of one row and the ``instance/metric`` that sets it."""
    best = (0.0, None)
    for family, group in row["mos_v"].items():
        for metric, (value, instance) in group.items():
            bound = S6["forward"] if metric in FORWARD_METRICS else S6[family]
            if value / bound > best[0]:
                best = (value / bound, f"{instance}/{metric}")
    return best


def convergence(rows, refined):
    """Sentinel corners at the committed and the halved step on the same engine: the peaks that moved."""
    def measurement(key):
        return lambda r: (r["measurements"][key], None)

    by_point = {row["point"]: row for row in rows}
    out = []
    for point in SENTINEL_POINTS.values():
        if point.key() not in refined:
            continue
        coarse, fine = by_point[point.key()], refined[point.key()]
        entry = {"point": point.key(), "steps_ns": [STEP_NS, REFINED_NS], "metrics": []}
        for name, pick in (
            ("max_s6_ratio", max_metric),
            *[(k, measurement(k)) for k in (
                "all_out_max_v", "cold_standby_a", "warm_standby_a", "recovery_a_peak_v", "recovery_b_peak_v")],
        ):
            a, b = pick(coarse)[0], pick(fine)[0]
            entry["metrics"].append({"name": name, "instance": pick(coarse)[1], "coarse": a, "fine": b,
                                     "delta": b - a})
        out.append(entry)
    return out


def area_delta(variant=MEASURED):
    """First-order area the cut adds, by the minimum demo-size plan's own model (#86, ``demo_variant.ASSUME``).

    The cut sits in the unscaled blocks (bandgap, error amplifiers, oscillator enable), so its
    area is the same at the 10 mA baseline and at the demo. The 0.6 um PMOS lengths are costed
    at the model's 0.7 um finger pitch, the only entry between its 0.28 and 1.0 um rows.
    """
    _, circuit = gated(variant)
    mos, _, _ = inventory(apply(REGULATORS.read_text(), regulator_edits(variant)), circuit)
    added_mos = (
        ("xinvn.xn", "nfet_03v3", 10.0, 0.28), ("xinvn.xp", "pfet_03v3", 20.0, 0.28),
        ("xosc.xn", "nfet_03v3", 50.0, 0.28), ("xosc.xp", "pfet_03v3", 100.0, 0.28),
        ("xbyp.xt", "pfet_03v3", 10.0, 0.7),
        ("xhdr.xt", "pfet_03v3", 960.0, 0.28),
        ("xdrv.xpup.xt", "pfet_03v3", 40.0, 0.7),
        *((("xdrv.xsw.xm", "pfet_06v0", 160.0, 0.7), ("xclp.xm", "nfet_06v0", 40.0, 0.7),
           ("xsh.xclg.xm", "nfet_06v0", 10.0, 0.7)) if variant == CLAMPED else (("xdrv.xsw.xt", "pfet_03v3", 20.0, 0.7),)),
    )
    added_poly = (("xrn", 470), ("xpdn", 1000))
    for name, model, _, _ in added_mos:
        if mos[name][0] != model:
            raise ValueError(f"{name} is not the {model} the area model costs")
    square = ASSUME["resistor_width_um"] ** 2 * ASSUME["resistor_factor"]
    devices = sum(w * ASSUME["mos_pitch_um"][str(length)] for _, _, w, length in added_mos)
    devices += sum(units * square + ASSUME["resistor_overhead_um2"] for _, units in added_poly)
    mim_units = sum(round(float(c.split("m=")[1])) for c in added(variant) if "m=" in c and "cap_mim" in c)
    mim_pitch = mim_units * ASSUME["pitch_um"] ** 2
    block = devices / ASSUME["active_utilization"]
    return {
        "model": "spec/run3-demo-variant.md first-order active allowance (35 % utilization) and 42.4 um MIM pitch",
        "added_mos_um2": devices - sum(u * square + ASSUME["resistor_overhead_um2"] for _, u in added_poly),
        "added_poly_um2": sum(u * square + ASSUME["resistor_overhead_um2"] for _, u in added_poly),
        "added_active_devices_um2": devices,
        "added_active_block_um2": block,
        "added_mim_units": mim_units,
        "added_mim_coupon_um2": mim_pitch,
        "added_total_um2": block + mim_pitch,
        "demo_core_outline_mm2": 0.147415,
        "demo_core_with_cut_mm2": round(0.147415 + (block + mim_pitch) / 1e6, 6),
        "proposed_s7_bound_mm2": 0.20,
    }


def probe(vin, temp=25, step_ns=STEP_NS, keep=None, variant=MEASURED):
    """Run one corner locally (a probe, never the grid) and return its row."""
    point = Point("typical", "typical", "typical", "typical", temp, vin)
    models = str(verify_pdk(MODEL_SHA).model_lib.parent)
    text, pairs, required, optional = deck(point, models, step_ns, variant)
    folder = keep or tempfile.mkdtemp(prefix="standby-probe-")
    log = run_spice(text, Path(folder), shutil.which("ngspice"))
    return parse(point, step_ns, pairs, required, optional, log), folder


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("render", "collect", "probe", "area"))
    parser.add_argument("--variant", choices=(BASE, MEASURED, CLAMPED), default=MEASURED,
                        help="the circuit: base (committed #144 cut), measured (default: unchanged cut with min/max measurements), or clamped (unadopted #155 containment attempt)")
    parser.add_argument("paths", type=Path, nargs="*", help="render: output directory; collect: the klt sim run directories")
    parser.add_argument("--output", type=Path, default=None, help="collect: the record to write (default per --variant; records/standby-measured.json for measured)")
    parser.add_argument("--skip-run", type=Path, action="append", default=[],
                        help="render: an earlier run directory whose passed units are left out (a capacity retry)")
    parser.add_argument("--vin", type=float, default=3.30, help="probe: input voltage")
    parser.add_argument("--temp", type=int, default=25, help="probe: temperature")
    args = parser.parse_args(argv)
    if args.command == "render":
        skip = {uid for run in args.skip_run for uid in passed(run, args.variant)[0]}
        print(f"{len(render(args.paths[0], skip, args.variant)['decks'])} decks in {args.paths[0] / 'decks'}")
    elif args.command == "collect":
        print(json.dumps(collect(args.paths, args.output, args.variant)["summary"], indent=2))
    elif args.command == "area":
        print(json.dumps(area_delta(args.variant), indent=2))
    else:
        row, folder = probe(args.vin, args.temp, keep=args.paths[0] if args.paths else None, variant=args.variant)
        print(json.dumps({"measurements": row["measurements"], "verdict": verdict(row),
                          "exceedances": row["exceedances"]}, indent=2))
        print(f"deck and log kept in {folder}")


if __name__ == "__main__":
    main()
