"""EN-low standby, recovery and charged-output disable of the HV pump with the EN-low bias cut (#144).

In the archived pre-#422 design, ``EN`` gates the ring oscillator alone: the
bandgap and the three ``otan`` error amplifiers stay biased from VDD, so the
committed EN-low decks draw ``0.3955-0.8600 mA`` at the five sentinels
(``records/hv-variant.json``, ``en_low``). This bench measures the 5 V cut of
``sim/active-regulation/standby.py`` ported into the HV generator:

- ``gated.patch`` is the change to ``design/generate_netlist.py`` whose ``--hv``
  emission carries the cut, and ``gated.spice`` is the netlist it writes. The
  generator and reference netlist are frozen under ``layout/hv/probes/pre-cold-start``.
  ``check`` applies the patch to a scratch copy of that generator and requires it
  to write ``gated.spice`` byte for byte.
- A 3.3 V PMOS header switches the bandgap, its OTA tail and the three error
  amplifiers to a gated rail; the PMOS bodies stay on VDD and a 1 MOhm bleed
  defines the rail at 0 V. The driver pass gate is pulled to VDD behind a
  series switch, and both EN edges are sequenced through an RC on the inverted
  EN: the bias starts before the ring is released, and the ring enable goes
  away before the bias does.

Two decks per sentinel, zero load, every node screened against its class bound
over the whole transient (the HV6 screen of ``compare.py``: six terminal pairs
per MOSFET, every MIM plate, both PNP polarities and every raised well):

- ``cold``: EN low at power-up for 10 us, then EN high (HV8 cold start; recovery
  A from the discharged state against HV4), at the committed 0.2 ns step and
  again at 0.1 ns (``-fine``) to show which peaks the step moves.
- ``hold``: EN high at 0.1 us, EN low at 11 us with VOUT charged (HV8 discharge
  and hold over 100-150 us), then EN high again (recovery B after a 150 us
  standby), at the 2 ns step of the committed ``disable`` deck, and again at
  1 ns (``-fine``) at the sentinels whose 2 ns deck reads near a bound
  (``near_limit``, ``HOLD_FINE_SENTINELS``).

Every exceedance is sorted into the ones the committed ungated deck already
lists at that sentinel (all forward body-junction), the ones on the devices the
cut adds, and the rest: those are the ones the cut adds, and none is waived.

Each variant runs as one ``klt sim`` deck list on the batch fleet, never as a
local loop; one unit may run locally as a probe:

    python3 sim/hv-variant/standby.py render /tmp/hv-standby [--variant V ...]
    klt sim /tmp/hv-standby/request.json --backend batch \\
        --wait-for-capacity 600 --max-units-per-job 7 -o /tmp/hv-standby/run \\
        --report-out /tmp/hv-standby/run/report.json
    python3 sim/hv-variant/standby.py collect /tmp/hv-standby/run [MORE_RUN_DIRS]
    python3 sim/hv-variant/standby.py check        # patch, inputs and logs replay
    python3 sim/hv-variant/standby.py area         # the cut's first-order area delta
    python3 sim/hv-variant/standby.py probe [KEEP_DIR] --unit cold-nominal [--short]

``collect`` takes several run directories: a later run retries what an earlier one could not place. A planned
unit no run passed is replayed from ``records/standby-logs`` once its row still names the current renderer's
deck, its archived log still hashes to the row and the model and netlist hashes match, so no deck is run twice.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import importlib.util
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM = HERE.parent
ROOT = SIM.parent
sys.path.insert(0, str(SIM))
from harness.ngspice_screen import (
    Point,
    archive_unit_log,
    finish_record,
    fleet_environment,
    load_deck_report,
    read_measurements,
    render_deck_request,
    verify_pdk,
)
from harness.strict_json import no_duplicate_keys
from harness.terminal_stress import FORWARD_METRICS, TerminalPairs

_SPEC = importlib.util.spec_from_file_location("hv_compare", HERE / "compare.py")
compare = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = compare
_SPEC.loader.exec_module(compare)

GATED = HERE / "gated.spice"
PATCH = HERE / "gated.patch"
BASELINE = ROOT / "layout/hv/probes/pre-cold-start"
BASELINE_NETLIST = BASELINE / "charge_pump_hv.spice"
BASELINE_RECORD = BASELINE / "hv-variant.json"
GENERATOR = BASELINE / "generate_netlist.py"
RECORD = HERE / "records" / "standby.json"
LOGS = HERE / "records" / "standby-logs"
#: The committed ungated record: its EN-low and disable decks are the baseline of every figure and
#: the list of the exceedances the cut did not add.
UNGATED = BASELINE_RECORD
TOP = "charge_pump_hv"
DUT = f"xdut vdd 0 en out pgood {TOP}"
BAND, CEILING_V, OFF_MAX_V, STARTUP_MAX_S = compare.BAND, compare.CEILING_V, compare.OFF_MAX_V, compare.STARTUP_MAX_S
S6_BOUNDS, WELL_BOUND = compare.S6_BOUNDS, compare.WELL_BOUND
MODEL_SHA = compare.ALL_MODEL_SHA
STEP_NS, FINE_NS, HOLD_NS, HOLD_FINE_NS = 0.2, 0.1, 2, 1
#: Cold start: the committed ``en_low`` timeline, EN low at power-up for 10 us, then recovery A.
COLD_TIMELINE = dict(compare.EN_LOW_TIMELINE, standby_window_s=(1e-6, 10e-6), edge_s=("en_edge_s",))
#: Charged-output disable: the committed ``disable`` deck's edges, 2 ns EN ramps and 150 us hold, with the
#: disable 10 us after EN instead of 0.9 us: the cut's sequencing takes 3-9 us to start the pump, and a
#: disable 0.9 us after EN finds VOUT still discharged (the first fleet run of this deck measured
#: -0.9 uV there). Then recovery B after the hold.
HOLD_TIMELINE = {
    "en_edge_s": compare.DISABLE_TIMELINE["en_edge_s"],
    "disable_edge_s": (11e-6, 11.002e-6),
    "reenable_edge_s": (161.002e-6, 161.004e-6),
    "off_window_s": (111.002e-6, 161.002e-6),
    "standby_window_s": (141.002e-6, 161.002e-6),
    "tstop_s": 181.002e-6,
}
#: A probe only (CI): one microsecond of standby, seven of recovery, at a 1 ns step.
SHORT_TIMELINE = {"en_edge_s": (1e-6, 1.002e-6), "standby_window_s": (0.5e-6, 1e-6), "tstop_s": 8e-6}
SHORT_STEP_NS = 1
#: Probe offsets after the EN edge starts (us); VOUT must be inside the band from each of these to the end
#: of the deck, so the last probe is the end point alone.
RECOVERY_PROBES_US = (1.0, 5.0, 10.0)
#: Nets whose whole-transient and per-edge extrema are recorded: the gated rail and its control, the
#: driver rail and pass gate behind the series switch, both shunt gates and the reference.
EXCURSION_NETS = (
    ("vbg", "xdut.vbg"), ("en_n", "xdut.en_n"), ("en_d", "xdut.en_d"), ("vr", "xdut.vr"), ("ref", "xdut.ref"),
    ("drv_pass_gate", "xdut.xdrv.pg"), ("drv_amp_out", "xdut.xdrv.apg"),
    ("sh1_gate", "xdut.xsh1.gate"), ("sh2_gate", "xdut.xsh2.gate"),
)
CURRENT_KEYS = ("standby_a", "standby_max_a", "idle_a")
#: The instances the cut adds devices to: the EN inverter, its RC bypass, the delayed ring enable, the
#: header, and the series switch and pull-up inside the driver regulator.
CUT_PREFIXES = ("xdut.xeninv.", "xdut.xbyp.", "xdut.xdel.", "xdut.xhdr.", "xdut.xdrv.xsw.", "xdut.xdrv.xpup.")
#: The proposed gated standby bound of spec 0005 (its HV8 row), which the standby readings are read against.
STANDBY_MAX_A = 2e-6
#: A reading within this fraction of its bound, or over it, is near-limit (``near_limit``).
NEAR_LIMIT = 0.98
#: The sentinels whose ``hold`` deck at ``HOLD_NS`` reads near a bound, so that deck runs again at
#: ``HOLD_FINE_NS``: all five, as the tests derive again from the committed rows.
HOLD_FINE_SENTINELS = ("nominal", "low_line", "release", "high_cold", "high_hot")
UNIT_TIMEOUT_S, JOB_TIMEOUT_S, MAX_CONCURRENT_JOBS = 3000, 3400, 10
#: The variants this record plans. ``collect`` refuses a run that lacks any of their decks: ``cold`` and
#: ``fine`` are the cold deck at the committed and at the halved step, ``hold`` the charged-output disable at
#: the committed ``disable`` deck's step, and ``hold_fine`` that deck at half its step, at the sentinels of
#: ``HOLD_FINE_SENTINELS`` only.
PLANNED = ("cold", "hold", "fine", "hold_fine")
#: The plan's decks in record order: variant, deck family, step in ns, id suffix.
VARIANTS = (("cold", "cold", STEP_NS, ""), ("hold", "hold", HOLD_NS, ""), ("fine", "cold", FINE_NS, "-fine"),
            ("hold_fine", "hold", HOLD_FINE_NS, "-fine"))


def gated_text():
    return GATED.read_text()


def patched_generator(folder):
    """``folder`` with ``gated.patch`` applied to a copy of the committed generator; returns its path."""
    (Path(folder) / "design").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(GENERATOR, Path(folder) / "design" / GENERATOR.name)
    subprocess.run(["git", "init", "--quiet"], cwd=folder, check=True)
    subprocess.run(["git", "apply", str(PATCH)], cwd=folder, check=True)
    return Path(folder) / "design" / GENERATOR.name


def patched_netlist(folder):
    """What the patched generator writes with ``--hv``, through the same command line as the design's."""
    target = Path(folder) / "charge_pump_hv.spice"
    subprocess.run([sys.executable, str(patched_generator(folder)), "--hv", "--output", str(target)],
                   check=True, capture_output=True, text=True)
    return target.read_bytes()


def check_patch():
    """Refuse, through ``ValueError``, a patch that does not turn the committed generator into one
    that writes the committed ``gated.spice``, or a design that no longer matches its generator."""
    with tempfile.TemporaryDirectory() as temp:
        fresh = patched_netlist(temp)
    if fresh != GATED.read_bytes():
        raise ValueError("gated.patch on design/generate_netlist.py does not write sim/hv-variant/gated.spice")
    for flag in ((), ("--hv",)):
        result = subprocess.run([sys.executable, str(GENERATOR), *flag, "--check"], capture_output=True, text=True,
                                check=False)
        if result.returncode:
            raise ValueError(f"the committed design no longer matches its generator: {result.stderr.strip()}")


# --------------------------------------------------------------------- units


def unit_ids(planned_only=True):
    """Every unit in record order: id, sentinel, family (``cold`` or ``hold``), step in ns.

    The record's units by default; ``planned_only=False`` adds the variants ``PLANNED`` leaves out, so they can
    be rendered and probed before a record carries them. The halved hold step exists at ``HOLD_FINE_SENTINELS``
    alone.
    """
    for variant, family, step_ns, suffix in VARIANTS:
        if not planned_only or variant in PLANNED:
            for sentinel in HOLD_FINE_SENTINELS if variant == "hold_fine" else compare.SENTINELS:
                yield f"{family}-{sentinel}{suffix}", sentinel, family, step_ns


def variant_key(family, step_ns):
    """The plan's name of a deck family at a step: ``cold``, ``fine``, ``hold`` or ``hold_fine``."""
    return next(v for v, f, step, _ in VARIANTS if (f, step) == (family, step_ns))


def parse_unit(unit_id):
    for uid, sentinel, variant, step_ns in unit_ids(planned_only=False):
        if uid == unit_id:
            return sentinel, variant, step_ns
    raise ValueError(f"unknown unit {unit_id}")


def timeline_of(variant):
    return COLD_TIMELINE if variant == "cold" else HOLD_TIMELINE


def build_deck(sentinel, variant, step_ns, timeline=None):
    """One self-contained deck: (deck text, terminal-pair screen, required keys, optional keys)."""
    point = Point(*compare.SENTINELS[sentinel])
    timeline = timeline or timeline_of(variant)
    text = gated_text()
    pairs = compare.well_pairs(TerminalPairs.of(text, DUT, reverse_pnp=True))
    vdd, edge = point.vin, timeline["en_edge_s"]
    if variant == "cold":
        stimulus = [f"vinput vdd 0 {vdd:g}",
                    f"ven en 0 pwl(0 0 {edge[0]:g} 0 {edge[1]:g} {vdd})", "iload out 0 0"]
        edges = (("before", (0.0, edge[0])), ("after", (edge[0], timeline["tstop_s"])))
    else:
        fall, rise = timeline["disable_edge_s"], timeline["reenable_edge_s"]
        stimulus = [f"vinput vdd 0 {vdd:g}",
                    (f"ven en 0 pwl(0 0 {edge[0]:g} 0 {edge[1]:g} {vdd} {fall[0]:g} {vdd} {fall[1]:g} 0 "
                     f"{rise[0]:g} 0 {rise[1]:g} {vdd})"), "iload out 0 0"]
        edges = (("on", (0.0, fall[1])), ("hold", (fall[1], rise[0])), ("reenable", (rise[0], timeline["tstop_s"])))
    extra = {net for _, net in EXCURSION_NETS}
    saved = sorted(set(pairs.nodes) | {"en", "vdd", "out", "pgood"} | extra)
    required, optional, lines = ["end_time"], [], []
    tstop = timeline["tstop_s"]

    def meas(key, rest, opt=False):
        lines.append(f"meas tran {key} {rest}")
        (optional if opt else required).append(key)

    def window(key, op, vector, span, opt=False):
        meas(key, f"{op} {vector} from={span[0]:g} to={span[1]:g}", opt)

    standby = timeline["standby_window_s"]
    window("standby_a", "AVG", "i(vinput)", standby)
    meas("t_en_half", f"WHEN v(en)={vdd / 2:g} RISE={1 if variant == 'cold' else 2}")
    meas("t_band", f"WHEN v(out)={BAND[0]:g} RISE=1 TD={edge[1]:g}" if variant == "cold"
         else f"WHEN v(out)={BAND[0]:g} RISE=1 TD={timeline['reenable_edge_s'][0]:g}", True)
    if variant == "cold":
        window("cold_out_max", "MAX", "v(out)", (0.5e-6, edge[0]))
        window("standby_max_a", "MIN", "i(vinput)", (0.5e-6, edge[0]))
        start, stop = edge[0], tstop
    else:
        fall, rise = timeline["disable_edge_s"], timeline["reenable_edge_s"]
        meas("pre_disable_v", f"FIND v(out) AT={fall[0]:g}")
        meas("t_discharged", f"WHEN v(out)={OFF_MAX_V:g} FALL=LAST TD={fall[1]:g}", True)
        window("hold_max", "MAX", "v(out)", timeline["off_window_s"])
        window("standby_max_a", "MIN", "i(vinput)", (timeline["off_window_s"][0], rise[0]))
        start, stop = rise[0], tstop
    for probe in RECOVERY_PROBES_US:
        for op in ("min", "max"):
            meas(f"rec_{probe:g}us_{op}", f"{op} v(out) from={start + probe * 1e-6:g} to={stop:g}", True)
    window("peak_v", "MAX", "v(out)", (start, stop))
    window("all_out_max", "MAX", "v(out)", (0.0, tstop))
    window("idle_a", "AVG", "i(vinput)", (tstop - 2e-6, tstop))
    for name, net in EXCURSION_NETS:
        for op in ("min", "max"):
            window(f"all_{name}_{op}_v", op, f"v({net})", (0.0, tstop))
            for edge_name, span in edges:
                window(f"{edge_name}_{name}_{op}_v", op, f"v({net})", span)
    commands = [".control", "set num_threads=1", "set numdgt=10",
                "save " + " ".join([f"v({n})" for n in saved] + ["i(vinput)"]),
                f"tran {step_ns:g}n {tstop:g} 0 {step_ns:g}n",
                "let end_time = vecmax(time)", "print end_time", *lines, *pairs.lines, "quit", ".endc", ".end", ""]
    required += sorted(pairs.keys)
    deck = "\n".join([*compare.header(point, f"{variant} standby {point.key()}"), '.include "gated.spice"', DUT,
                      *stimulus, *commands])
    return deck, pairs, required, optional


# --------------------------------------------------------------------- results


def ungated_exceedances():
    """``{variant: {sentinel: {(model, metric, instance)}}}``: the committed ungated decks' exceedances.

    A cold deck (standby, then a recovery) is read against the committed ``en_low`` deck; a hold deck
    (disable, hold, then a recovery) against the ``disable`` and the ``en_low`` decks together.
    """
    prior = json.loads(UNGATED.read_text(), object_pairs_hook=no_duplicate_keys)
    sets = {}
    for row in prior["records"]:
        if row["variant"] in ("en_low", "disable"):
            sets.setdefault((row["sentinel"], row["variant"]), set()).update(
                (e["model"], e["metric"], e["instance"]) for e in row["exceedances"])
    out = {"cold": {}, "hold": {}}
    for (sentinel, variant), listed in sets.items():
        out["cold" if variant == "en_low" else "hold"].setdefault(sentinel, set()).update(listed)
        if variant == "en_low":
            out["hold"].setdefault(sentinel, set()).update(listed)
    return out


def classify(exceedances, sentinel, variant, baseline=None):
    """Sort one row's exceedances into the ungated deck's, the cut devices', and the rest."""
    baseline = ungated_exceedances() if baseline is None else baseline
    listed = baseline.get(variant, {}).get(sentinel, set())
    preexisting = [e for e in exceedances if (e["model"], e["metric"], e["instance"]) in listed]
    rest = [e for e in exceedances if (e["model"], e["metric"], e["instance"]) not in listed]
    cut = [e for e in rest if e["instance"].startswith(CUT_PREFIXES)]
    added = [e for e in rest if not e["instance"].startswith(CUT_PREFIXES)]
    return {"preexisting": preexisting, "cut_device": cut, "added": added}


def derive(record):
    """HV4 band entry and stay, HV8 cold and hold, the ceiling, and the exceedance classes."""
    m, out = record["measurements"], {}
    entry = None if m["t_band"] is None else m["t_band"] - m["t_en_half"]
    out["band_entry_us"] = None if entry is None else entry * 1e6
    out["hv4"] = entry is not None and entry <= STARTUP_MAX_S
    probes = []
    for probe in RECOVERY_PROBES_US:
        lo, hi = m[f"rec_{probe:g}us_min"], m[f"rec_{probe:g}us_max"]
        inside = lo is not None and lo >= BAND[0] and hi <= BAND[1]
        if entry is not None and probe * 1e-6 >= entry:
            probes.append((probe, inside))
    out["in_band_from_probe_us"] = [probe for probe, ok in probes if ok]
    out["hv4_stay"] = bool(probes) and all(ok for _, ok in probes)
    out["peak_v"], out["ceiling"] = m["peak_v"], m["all_out_max"] <= CEILING_V
    out["standby_power_w"] = Point.parse(record["point"]).vin * m["standby_a"]
    if record["variant"] == "cold":
        out["hv8"] = m["cold_out_max"] <= OFF_MAX_V
    else:
        timeline = record["timeline"]
        off, crossing = timeline["disable_edge_s"][1], m["t_discharged"]
        out["discharge_us"] = None if crossing is None else (crossing - off) * 1e6
        out["hv8"] = bool(m["pre_disable_v"] >= BAND[0] and crossing is not None
                          and off <= crossing <= timeline["off_window_s"][0] and m["hold_max"] <= OFF_MAX_V)
    reverse = lambda group: [e for e in group if e["metric"] not in FORWARD_METRICS]
    out["reverse_added"] = [*reverse(record["cut_device_exceedances"]), *reverse(record["added_exceedances"])]
    out["reverse_pass"] = not out["reverse_added"]
    return out


def make_record(unit_id, measurements, pairs, timeline, step_ns, deck_sha256=None):
    sentinel, variant, _ = parse_unit(unit_id)
    record = {"id": unit_id, "sentinel": sentinel, "variant": variant, "step_ns": step_ns,
              "point": Point(*compare.SENTINELS[sentinel]).key(), "deck_sha256": deck_sha256,
              "timeline": {k: (list(v) if isinstance(v, tuple) else v) for k, v in timeline.items()},
              "measurements": measurements, **compare.stress(pairs, measurements)}
    record.update({f"{name}_exceedances": group for name, group in classify(record["exceedances"], sentinel, variant).items()})
    record["exceedance_classes"] = {name: len(record[f"{name}_exceedances"]) for name in ("preexisting", "cut_device", "added")}
    record["derived"] = derive(record)
    return record


def record_from_log(unit_id, log, timeline=None):
    sentinel, variant, step_ns = parse_unit(unit_id)
    timeline = timeline or timeline_of(variant)
    deck, pairs, required, optional = build_deck(sentinel, variant, step_ns, timeline)
    measurements, deck_sha256 = finish_record(
        read_measurements(log, set(required), set(optional)), timeline, CURRENT_KEYS, unit_id, deck=deck)
    return make_record(unit_id, measurements, pairs, timeline, step_ns, deck_sha256=deck_sha256)


def _tally(rows, field):
    """``{model:metric:instance: {units, peak_v}}`` over one exceedance class of ``rows``."""
    out = {}
    for row in rows:
        for e in row[field]:
            key = f"{e['model']}:{e['metric']}:{e['instance']}"
            count, peak = out.get(key, (0, 0.0))
            out[key] = (count + 1, max(peak, e["value_v"]))
    return {k: {"units": v[0], "peak_v": v[1]} for k, v in sorted(out.items())}


def _by(rows):
    return {row["sentinel"]: row for row in rows}


def _extreme(rows, pick, high=True):
    """``{by_sentinel, deck_by_sentinel, nominal, worst}`` of ``pick`` taken across every deck of a sentinel.

    A sentinel has several decks (the cold deck at two steps, the hold deck at its step and, where it is
    near-limit, at half of it); its extremum is the largest (or smallest) reading over all of them, and
    ``deck_by_sentinel`` names the deck that set it. ``worst`` is the extremum over the sentinels, with its deck.
    """
    best = {}
    for row in rows:
        value = pick(row)
        if value is None:
            best.setdefault(row["sentinel"], (None, row["id"]))
            continue
        held = best.get(row["sentinel"])
        if held is None or held[0] is None or (value > held[0] if high else value < held[0]):
            best[row["sentinel"]] = (value, row["id"])
    values = {s: v for s, (v, _) in best.items()}
    decks = {s: d for s, (_, d) in best.items()}
    known = {s: v for s, v in values.items() if v is not None}
    worst = None
    if known:
        top = (max if high else min)(known, key=known.get)
        worst = {"sentinel": top, "deck": decks[top], "value": known[top]}
    return {"by_sentinel": values, "deck_by_sentinel": decks, "nominal": values.get("nominal"), "worst": worst}


def summarize(records):
    """The figures the spec record quotes, each with its sentinel and the worst one."""
    cold = _by([r for r in records if r["variant"] == "cold" and r["step_ns"] == STEP_NS])
    hold = _by([r for r in records if r["variant"] == "hold" and r["step_ns"] == HOLD_NS])
    fine = _by([r for r in records if r["variant"] == "cold" and r["step_ns"] == FINE_NS])
    held_fine = _by([r for r in records if r["variant"] == "hold" and r["step_ns"] == HOLD_FINE_NS])
    prior = json.loads(UNGATED.read_text(), object_pairs_hook=no_duplicate_keys)["summary"]["en_low_by_corner"]

    def call(rows, pick, high=True):
        """``pick`` over ``rows`` by sentinel, with the nominal and the largest (or smallest) reading."""
        values = {s: pick(r) for s, r in rows.items()}
        if not values:
            return {"by_sentinel": {}, "nominal": None, "worst": None}
        worst = (max if high else min)(
            values, key=lambda s: (values[s] is not None, values[s] if values[s] is not None else (math.inf if high else -math.inf)))
        return {"by_sentinel": values, "nominal": values.get("nominal"), "worst": {"sentinel": worst, "value": values[worst]}}

    m = lambda key: (lambda r: r["measurements"][key])
    d = lambda key: (lambda r: r["derived"][key])
    near = {s: sorted(r["label"] for r in near_limit(row).values()) for s, row in hold.items()}
    summary = {
        "sentinels": list(compare.SENTINELS),
        "ungated_standby_a": {s: prior[s]["standby_input_a"] for s in compare.SENTINELS},
        "cold_standby_a": call(cold, m("standby_a")),
        "cold_standby_max_a": call(cold, m("standby_max_a")),
        "hold_standby_a": call(hold, m("standby_a")),
        "hold_standby_max_a": call(hold, m("standby_max_a")),
        "enabled_idle_a": {"cold": call(cold, m("idle_a")), "hold": call(hold, m("idle_a"))},
        "standby_over_ungated_ratio": call(cold, lambda r: r["measurements"]["standby_a"] / prior[r["sentinel"]]["standby_input_a"]),
        "recovery_cold_entry_us": call(cold, d("band_entry_us")),
        "recovery_hold_entry_us": call(hold, d("band_entry_us")),
        "recovery_fine_entry_us": call(fine, d("band_entry_us")),
        "recovery_hold_fine_entry_us": call(held_fine, d("band_entry_us")),
        "hv4_pass": {"cold": sum(r["derived"]["hv4"] for r in cold.values()),
                     "hold": sum(r["derived"]["hv4"] for r in hold.values()),
                     "fine": sum(r["derived"]["hv4"] for r in fine.values()),
                     "hold_fine": sum(r["derived"]["hv4"] for r in held_fine.values()), "of": len(compare.SENTINELS)},
        "hv4_stay_pass": {"cold": sum(r["derived"]["hv4_stay"] for r in cold.values()),
                          "hold": sum(r["derived"]["hv4_stay"] for r in hold.values()),
                          "hold_fine": sum(r["derived"]["hv4_stay"] for r in held_fine.values())},
        "recovery_peak_v": {"cold": call(cold, m("peak_v")), "hold": call(hold, m("peak_v")), "fine": call(fine, m("peak_v")),
                            "hold_fine": call(held_fine, m("peak_v"))},
        "all_out_max_v": _extreme(records, lambda r: r["measurements"]["all_out_max"]),
        "ceiling_pass": sum(r["derived"]["ceiling"] for r in records),
        "cold_out_max_v": call(cold, m("cold_out_max")),
        "hv8_cold_pass": sum(r["derived"]["hv8"] for r in cold.values()),
        "pre_disable_v": call(hold, m("pre_disable_v"), high=False),
        "discharge_us": call(hold, d("discharge_us")),
        "hold_max_v": call(hold, m("hold_max")),
        "hold_fine_max_v": call(held_fine, m("hold_max")),
        "hv8_hold_pass": sum(r["derived"]["hv8"] for r in hold.values()),
        "hv8_hold_fine_pass": sum(r["derived"]["hv8"] for r in held_fine.values()),
        "hold_near_limit": {s: labels for s, labels in near.items() if labels},
        "hold_step_confirmation": [dict(sentinel=s, **c) for s, row in held_fine.items() if s in hold for c in confirm(hold[s], row)],
        "s6": {field: _tally(records, f"{field}_exceedances") for field in ("preexisting", "cut_device", "added")},
        "reverse_added": [{"sentinel": r["sentinel"], "variant": r["variant"], "step_ns": r["step_ns"], **e}
                          for r in records for e in r["derived"]["reverse_added"]],
        "reverse_pass_units": sum(r["derived"]["reverse_pass"] for r in records),
        "gated_rail_excursions": {
            name: {"net": net, **{f"all_{op}_v": _extreme(records, m(f"all_{name}_{op}_v"), high=op == "max")
                                  for op in ("min", "max")}}
            for name, net in EXCURSION_NETS},
        "convergence": convergence(cold, fine, (STEP_NS, FINE_NS)),
        "hold_convergence": convergence(hold, held_fine, (HOLD_NS, HOLD_FINE_NS), HOLD_METRICS),
    }
    return summary


def bound_of(family, metric):
    """The class bound of one MOSFET family's terminal metric."""
    return (S6_BOUNDS["forward"] if metric in FORWARD_METRICS else
            S6_BOUNDS["10v0_asym_drain"] if (family, metric) in (("10v0_asym", "ds"), ("10v0_asym", "db")) else
            S6_BOUNDS["10v0_asym_gate"] if family == "10v0_asym" else S6_BOUNDS[family])


def max_ratio(row):
    """The largest bound ratio (value over its class bound) of one row and the ``instance/metric`` that sets it."""
    best = (0.0, None)
    for family, group in row["mos_v"].items():
        for metric, (value, instance) in group.items():
            if value / bound_of(family, metric) > best[0]:
                best = (value / bound_of(family, metric), f"{instance}/{metric}")
    return best


def readings(row):
    """``{key: {label, value, bound, ratio}}``: every reading of one hold row that a bound governs.

    The gated figures (band entry, discharge, hold, standby, the peak after the re-enable and the charged
    output before the disable, as a floor), every terminal metric of every MOSFET family, every well, the MIM
    plate and the reverse PNP, and the forward metrics on the exceedances of the cut's own classes.
    """
    m, d, timeline = row["measurements"], row["derived"], row["timeline"]
    out = {}

    def add(key, label, value, bound, floor=False):
        if value is not None and bound:
            out[key] = {"label": label, "value": value, "bound": bound, "ratio": bound / value if floor else value / bound}

    off = (timeline["off_window_s"][0] - timeline["disable_edge_s"][1]) * 1e6
    add(("band_entry_us",), "band_entry_us", d["band_entry_us"], STARTUP_MAX_S * 1e6)
    add(("discharge_us",), "discharge_us", d["discharge_us"], off)
    add(("hold_max_v",), "hold_max_v", m["hold_max"], OFF_MAX_V)
    add(("standby_a",), "standby_a", m["standby_a"], STANDBY_MAX_A)
    add(("standby_max_a",), "standby_max_a", m["standby_max_a"], STANDBY_MAX_A)
    add(("peak_v",), "peak_v", m["peak_v"], BAND[1])
    add(("pre_disable_v",), "pre_disable_v", m["pre_disable_v"], BAND[0], floor=True)
    for family, group in row["mos_v"].items():
        for metric, (value, instance) in group.items():
            if metric not in FORWARD_METRICS:
                add(("mos", family, metric), f"{instance}/{metric}", value, bound_of(family, metric))
    for family, (value, instance) in row["well_v"].items():
        add(("well", family), f"{instance}/well", value, WELL_BOUND[family])
    add(("mim",), f"{row['max_mim_v'][1]}/mim", row["max_mim_v"][0], S6_BOUNDS["mim"])
    add(("pnp",), f"{row['max_pnp_be_v'][1]}/pnp_be", abs(row["max_pnp_be_v"][0]), S6_BOUNDS["pnp_reverse"])
    for e in row["cut_device_exceedances"] + row["added_exceedances"]:
        if e["metric"] in FORWARD_METRICS:
            add(("forward", e["instance"], e["metric"]), f"{e['instance']}/{e['metric']}", e["value_v"], e["bound_v"])
    return out


def near_limit(row):
    """``{key: reading}``: the readings of one hold row within ``NEAR_LIMIT`` of their bound or over it.

    The ungated decks' forward class is not among them: it is those decks' own report (the pre-existing
    exceedances), which the cold pair already read at half its step.
    """
    return {key: r for key, r in readings(row).items() if r["ratio"] >= NEAR_LIMIT}


def confirm(coarse, refined):
    """Each near-limit reading of a ``HOLD_NS`` row with the same reading at ``HOLD_FINE_NS``.

    ``halved_value`` and ``halved_ratio`` are the halved step's reading, and ``halved_over_bound`` says
    whether that reading is an exceedance; a forward reading of a cut device that the halved step no longer
    lists as an exceedance is not over the bound, and its halved value is that step's family maximum when the
    same device still sets it, else ``None``.
    """
    other = readings(refined)
    out = []
    for key, r in near_limit(coarse).items():
        halved = other.get(key)
        if halved is None and key[0] == "forward":
            halved = next((x for k, x in other.items() if k[0] == "mos" and x["label"] == r["label"]), None)
        out.append({**r, "halved_value": None if halved is None else halved["value"],
                    "halved_ratio": None if halved is None else halved["ratio"],
                    "halved_over_bound": halved is not None and halved["ratio"] > 1.0})
    return out


#: What the hold pair adds to the step comparison: the hold, the charged output before the disable and the discharge.
HOLD_METRICS = (("hold_max", lambda r: r["measurements"]["hold_max"]), ("pre_disable_v", lambda r: r["measurements"]["pre_disable_v"]),
                ("discharge_us", lambda r: r["derived"]["discharge_us"]))


def convergence(coarse_rows, fine_rows, steps_ns, extra=()):
    """Sentinel corners at the committed and the halved step: the peaks that moved."""
    m = lambda key: (lambda r: r["measurements"][key])
    d = lambda key: (lambda r: r["derived"][key])
    out = []
    for sentinel, refined in fine_rows.items():
        coarse = coarse_rows.get(sentinel)
        if coarse is None:
            continue
        entry = {"sentinel": sentinel, "steps_ns": list(steps_ns), "metrics": []}
        for name, pick in (("max_s6_ratio", max_ratio), *[(k, m(k)) for k in (
                "all_out_max", "standby_a", "peak_v", "all_vbg_min_v", "all_en_n_max_v")], ("band_entry_us", d("band_entry_us")), *extra):
            a, b = pick(coarse), pick(refined)
            a, ia = a if isinstance(a, tuple) else (a, None)
            b, ib = b if isinstance(b, tuple) else (b, None)
            entry["metrics"].append({"name": name, "coarse_instance": ia, "fine_instance": ib, "coarse": a, "fine": b,
                                     "delta": None if a is None or b is None else b - a})
        out.append(entry)
    return out


def area_delta():
    """The cut's first-order area by the HV variant's own model (``compare.area``), against the landed netlist."""
    landed, gated = compare.area(BASELINE_NETLIST.read_text()), compare.area(gated_text())
    keys = ("mos_width_um", "mim_units", "poly_squares", "poly_count", "active_devices_um2", "active_block_mm2", "pump_total_mm2")

    def delta(a, b, digits):
        if isinstance(b, dict):
            return {model: round(b[model] - a.get(model, 0.0), digits) for model in b}
        return None if a is None or b is None else round(b - a, digits)

    return {
        "model": gated["model"],
        "command": "python3 sim/hv-variant/standby.py area (sim/hv-variant/compare.py area on both netlists)",
        "landed": {k: landed[k] for k in keys}, "gated": {k: gated[k] for k in keys},
        "delta": {k: delta(landed[k], gated[k], 6 if k.endswith("mm2") else 1) for k in keys},
    }


# -------------------------------------------------------------------- commands


def render(destination, skip=(), variants=PLANNED):
    """Write the deck list into ``destination``; ``skip`` names unit ids an earlier run already passed and
    ``variants`` keeps any of ``cold``, ``hold``, ``fine`` and ``hold_fine`` alone; the default is the record's
    own variants."""
    destination = Path(destination)
    (destination / "decks").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(GATED, destination / "decks" / GATED.name)
    decks = []
    for unit, sentinel, variant, step_ns in unit_ids(planned_only=False):
        if unit in skip or variant_key(variant, step_ns) not in variants:
            continue
        deck, *_ = build_deck(sentinel, variant, step_ns)
        decks.append({"id": unit, "text": deck, "inputs": [], "outputs": [], "timeout_s": UNIT_TIMEOUT_S})
    return render_deck_request(destination, decks, model_sha=MODEL_SHA, timeout_s=UNIT_TIMEOUT_S,
                               job_timeout_s=JOB_TIMEOUT_S, max_concurrent_jobs=MAX_CONCURRENT_JOBS, max_units_per_job=4)


def passed(run_dir, allow_stale=False, only=None):
    """The units a deck-list run passed, each with its staged deck and include verified against the renderer.

    A unit whose staged deck is not what the renderer writes now is stale: it raises, unless
    ``allow_stale`` names a run that a later one supersedes, in which case it is left out. ``only`` limits the
    units to those ids; any other unit is left out before its staged files are opened.
    """
    base = Path(run_dir)
    report = load_deck_report(base)
    if report.get("backend") != "batch":
        raise SystemExit(f"{base}: expected a fleet run")
    if (base / "decks" / GATED.name).is_file() and digest_of(base / "decks" / GATED.name) != digest_of(GATED):
        raise SystemExit(f"{base}: the fleet rendered a different gated netlist")
    passed_units = {}
    for unit in report["units"]:
        try:
            sentinel, variant, step_ns = parse_unit(unit["id"])
        except ValueError:
            continue  # a deck this record does not plan (an earlier run of another variant)
        if unit["status"] != "pass" or (only is not None and unit["id"] not in only):
            continue
        staged = base / unit["id"] / f"{unit['id']}.cir"
        text, *_ = build_deck(sentinel, variant, step_ns)
        if staged.read_text() != text or unit["deck_sha256"] != hashlib.sha256(text.encode()).hexdigest():
            if allow_stale:
                continue
            raise SystemExit(f"{unit['id']}: the staged deck differs from the current renderer")
        if digest_of(staged.with_name(GATED.name)) != digest_of(GATED):
            raise SystemExit(f"{unit['id']}: the fleet simulated a different gated netlist")
        passed_units[unit["id"]] = unit
    return passed_units, report


def digest_of(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def collect(run_dirs=()):
    """Turn deck-list runs (later runs retry what earlier ones could not place) into the record.

    A planned unit no run passed is replayed from the committed record when its row still names the
    current renderer's deck and its archived log still hashes to the row: a retry of a few decks, or a
    record rebuilt after a change to the derivation, needs no new fleet run. A deck the record does not
    plan is left out of a run's units, never recorded. Every replacement log is staged and parsed first;
    the archive and the JSON are published only once the whole record is built, so a rejected collection
    leaves both as they were.
    """
    run_dirs = [run_dirs] if isinstance(run_dirs, (str, Path)) else list(run_dirs)
    planned = {uid: (sentinel, variant, step) for uid, sentinel, variant, step in unit_ids()}
    collected, reports = {}, []
    for index, run_dir in enumerate(run_dirs):
        units, report = passed(run_dir, allow_stale=index < len(run_dirs) - 1, only=set(planned))
        reports.append(report)
        for uid, unit in units.items():
            if uid in planned:
                collected[uid] = (Path(run_dir), unit)
    prior = json.loads(RECORD.read_text(), object_pairs_hook=no_duplicate_keys) if RECORD.is_file() else None
    prior_rows = {row["id"]: row for row in prior["records"]} if prior else {}
    missing = sorted(set(planned) - set(collected))
    replayed = [uid for uid in missing if uid in prior_rows]
    if len(replayed) != len(missing):
        unplaced = [uid for uid in missing if uid not in prior_rows]
        raise SystemExit(f"{len(unplaced)} units did not pass in any run and are not in the record, e.g. {unplaced[:4]}")
    if replayed:
        pdk = (prior["environment"] or {}).get("pdk") or {}
        if (pdk.get("variant") != compare.PDK_VARIANT or pdk.get("revision") != compare.PDK_REV
                or pdk.get("model_sha256") != compare.ALL_MODEL_SHA):
            raise SystemExit("the archived rows were made on a different PDK variant, revision or model hashes; a complete fleet run is required")
    for uid in replayed:
        deck, *_ = build_deck(*parse_unit(uid))
        if prior_rows[uid]["deck_sha256"] != hashlib.sha256(deck.encode()).hexdigest():
            raise SystemExit(f"{uid}: the recorded deck differs from the current renderer; run it again")
        for key, value in (("model_sha256", MODEL_SHA), ("gated_netlist_sha256", digest_of(GATED))):
            if prior["inputs"].get(key) != value:
                raise SystemExit(f"{uid}: the record was made on a different {key}; a complete fleet run is required")
    records, fresh = [], {}
    stage = Path(tempfile.mkdtemp(prefix=".standby-stage-", dir=LOGS.parent if LOGS.parent.is_dir() else None))
    try:
        for uid in planned:
            if uid in collected:
                base, unit = collected[uid]
                log = archive_unit_log(base, unit, stage)
                try:
                    engine_version = int(unit.get("engine_version"))
                except (TypeError, ValueError):
                    raise SystemExit(f"{uid}: unrecognised engine version {unit.get('engine_version')!r}")
                fresh[uid] = True
            else:
                old = prior_rows[uid]
                try:
                    log = gzip.decompress((LOGS / old["log_file"]).read_bytes())
                except (OSError, EOFError) as exc:
                    raise SystemExit(f"{uid}: the archived log cannot be read ({exc})")
                if hashlib.sha256(log).hexdigest() != old["log_sha256"]:
                    raise SystemExit(f"{uid}: the archived log differs from the record")
                engine_version = old["fleet_engine_version"]
            try:
                row = record_from_log(uid, log.decode())
            except ValueError as exc:
                raise SystemExit(f"{uid}: the log is refused ({exc})")
            row["log_sha256"] = hashlib.sha256(log).hexdigest()
            row["log_file"] = f"{uid}.log.gz"
            row["fleet_engine_version"] = engine_version
            records.append(row)
        document = build_document(records, reports, prior if replayed else None)
        LOGS.mkdir(parents=True, exist_ok=True)
        RECORD.parent.mkdir(parents=True, exist_ok=True)
        pending = RECORD.with_suffix(".json.pending")
        pending.write_text(json.dumps(document, indent=2, allow_nan=False) + "\n")
        # The JSON is the commit point: the replacement logs go first, and every one of them was parsed above.
        for uid in fresh:
            (stage / f"{uid}.log.gz").replace(LOGS / f"{uid}.log.gz")
        pending.replace(RECORD)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    return document


def build_document(records, reports, prior):
    """The record document for ``records``; ``prior`` carries the environment and runs of a partial replay."""
    environment = prior["environment"] if prior else None
    for report in reports:
        environment = fleet_environment(report, MODEL_SHA, pdk_revision=compare.PDK_REV, prior=environment)
    runs = list(prior["runs"]) if prior else []
    runs += [{"units": len(r["units"]), "passed": sum(1 for u in r["units"] if u["status"] == "pass")} for r in reports]
    document = {
        "schema_version": 1,
        "description": "High-voltage charge-pump variant with the EN-low bias cut (issue #144) at the five sentinel corners "
                       "on the pinned GF180D models: standby, recovery, charged-output disable and terminal stress from the "
                       "cold, hold and halved-step decks",
        "spec": {"source": "spec/hv-variant.md (proposed rows HV3, HV4, HV6, HV8) and spec/0005-hv-standby.md",
                 "band_v": list(BAND), "ceiling_v": CEILING_V, "startup_max_s": STARTUP_MAX_S, "off_max_v": OFF_MAX_V,
                 "standby_max_a": STANDBY_MAX_A, "near_limit": NEAR_LIMIT, "s6_bounds_v": S6_BOUNDS, "well_bounds_v": WELL_BOUND},
        "environment": environment,
        "cold_timeline": {k: (list(v) if isinstance(v, tuple) else v) for k, v in COLD_TIMELINE.items()},
        "hold_timeline": {k: (list(v) if isinstance(v, tuple) else v) for k, v in HOLD_TIMELINE.items()},
        "step_ns": {"cold": STEP_NS, "cold_fine": FINE_NS, "hold": HOLD_NS, "hold_fine": HOLD_FINE_NS},
        "recovery_probes_us": list(RECOVERY_PROBES_US),
        "sentinels": {name: Point(*values).key() for name, values in compare.SENTINELS.items()},
        "cut": {"patch": "sim/hv-variant/gated.patch", "netlist": "sim/hv-variant/gated.spice", "cut_device_prefixes": list(CUT_PREFIXES),
                "baseline": "sim/hv-variant/records/hv-variant.json en_low and disable decks at the same sentinel"},
        "planned_variants": list(PLANNED),
        "deferred_variants": [v for v, *_ in VARIANTS if v not in PLANNED],
        "hold_fine_sentinels": list(HOLD_FINE_SENTINELS),
        "inputs": {"gated_netlist_sha256": digest_of(GATED), "patch_sha256": digest_of(PATCH),
                   "landed_netlist_sha256": digest_of(BASELINE_NETLIST), "generator_sha256": digest_of(GENERATOR),
                   "bench_sha256": digest_of(Path(__file__).resolve()), "compare_sha256": digest_of(Path(compare.__file__).resolve()),
                   "model_sha256": MODEL_SHA, "ungated_record_sha256": digest_of(UNGATED)},
        "runs": runs,
        "area_delta": area_delta(),
        "summary": summarize(records),
        "records": records,
    }
    return document


def probe(unit_id, keep=None, short=False, timeline=None):
    """Run one unit locally (a probe, never the matrix) and return ``(row, folder)``."""
    sentinel, variant, step_ns = parse_unit(unit_id)
    timeline = timeline or (SHORT_TIMELINE if short else timeline_of(variant))
    step = SHORT_STEP_NS if short else step_ns
    deck, pairs, required, optional = build_deck(sentinel, variant, step, timeline)
    install = verify_pdk(MODEL_SHA)
    folder = Path(keep or tempfile.mkdtemp(prefix="hv-standby-probe-"))
    folder.mkdir(parents=True, exist_ok=True)
    (folder / GATED.name).write_text(gated_text())
    (folder / "bench.cir").write_text(deck)
    log = compare.run_spice(deck, folder, "ngspice", label=f"probe {unit_id}",
                            env=dict(os.environ, PDK_ROOT=str(install.path.parent)))
    measurements, _ = finish_record(read_measurements(log, set(required), set(optional)), timeline, CURRENT_KEYS, unit_id, deck=deck)
    row = make_record(unit_id, measurements, pairs, timeline, step)
    return row, folder


def check():
    """The patch, the committed inputs and every archived log against the committed record."""
    check_patch()
    data = json.loads(RECORD.read_text(), object_pairs_hook=no_duplicate_keys)
    inputs = collect_inputs()
    if data["inputs"] != inputs:
        raise ValueError("recorded inputs differ from the committed ones")
    if [row["id"] for row in data["records"]] != [uid for uid, *_ in unit_ids()]:
        raise ValueError("the record does not carry every unit in record order")
    for row in data["records"]:
        try:
            raw = gzip.decompress((LOGS / row["log_file"]).read_bytes())
        except (OSError, EOFError) as exc:
            raise ValueError(f"{row['id']}: the archived log differs from the record ({exc})") from exc
        if hashlib.sha256(raw).hexdigest() != row["log_sha256"]:
            raise ValueError(f"{row['id']}: the archived log differs from the record")
        replayed = record_from_log(row["id"], raw.decode())
        committed = {k: v for k, v in row.items() if k not in ("fleet_engine_version", "log_sha256", "log_file")}
        if replayed != committed:
            raise ValueError(f"{row['id']}: the record does not replay from its log")
    if json.loads(json.dumps(summarize(data["records"]), allow_nan=False)) != data["summary"]:
        raise ValueError("the stored summary does not replay from the archived rows")
    return data


def collect_inputs():
    return {"gated_netlist_sha256": digest_of(GATED), "patch_sha256": digest_of(PATCH),
            "landed_netlist_sha256": digest_of(BASELINE_NETLIST), "generator_sha256": digest_of(GENERATOR),
            "bench_sha256": digest_of(Path(__file__).resolve()), "compare_sha256": digest_of(Path(compare.__file__).resolve()),
            "model_sha256": MODEL_SHA, "ungated_record_sha256": digest_of(UNGATED)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("render", "collect", "probe", "area", "check"))
    parser.add_argument("paths", type=Path, nargs="*", help="render: output directory; collect: the klt sim run directories; probe: a folder to keep")
    parser.add_argument("--unit", default="cold-nominal", help="probe: the unit id")
    parser.add_argument("--short", action="store_true", help="probe: the 6 us coarse timeline (CI)")
    parser.add_argument("--skip-run", type=Path, action="append", default=[],
                        help="render: an earlier run directory whose passed units are left out (a capacity retry)")
    parser.add_argument("--variant", action="append", default=[], choices=[v for v, *_ in VARIANTS],
                        help="render: only these decks (default: the record's planned variants)")
    args = parser.parse_args(argv)
    if args.command == "render":
        skip = {uid for run in args.skip_run for uid in passed(run, allow_stale=True)[0]}
        variants = tuple(args.variant) or PLANNED
        print(f"{len(render(args.paths[0], skip, variants)['decks'])} decks in {args.paths[0] / 'decks'}")
    elif args.command == "collect":
        print(json.dumps(collect(args.paths)["summary"], indent=2))
    elif args.command == "area":
        print(json.dumps(area_delta(), indent=2))
    elif args.command == "check":
        data = check()
        print(f"Verified the patch, the inputs and {len(data['records'])} archived logs against the record")
    else:
        if args.short and parse_unit(args.unit)[1] == "hold":
            parser.error("--short has no hold timeline; probe a hold unit without it")
        row, folder = probe(args.unit, keep=args.paths[0] if args.paths else None, short=args.short)
        print(json.dumps({"measurements": row["measurements"], "derived": row["derived"],
                          "exceedance_classes": row["exceedance_classes"], "reverse_added": row["derived"]["reverse_added"],
                          "cut_device_exceedances": row["cut_device_exceedances"], "added_exceedances": row["added_exceedances"]},
                         indent=2))
        print(f"deck and log kept in {folder}")


if __name__ == "__main__":
    main()
