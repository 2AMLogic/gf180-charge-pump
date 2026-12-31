"""Study of a 9.5 V set point: can the HV pump hold 9.5 V at 10 uA and below inside the device bounds (issue #369)?

This study uses the pre-#422 generator, netlist and baseline record frozen
under ``layout/hv/probes/pre-cold-start``. Each candidate patches a scratch
copy of that generator.

Three netlists over the nine screened corners of spec 0004 section 3 (the five
sentinels and ``ff_25c``, ``ff_125c``, ``fs_m40c``, ``sf_m40c``):

- ``base``: the committed netlist with its output shunt removed, at 10 uA. This
  is the unregulated headroom: the most a set-point change alone can hold.
- ``ratio``: ``ratio.patch``, divider squares only. Output clamp 70:10
  (8.0 x ref), stage-1 tap 36:10 (4.6 x ref) and clock rail 2.5 x ref, at 10 uA.
- ``s4``: ``stage4.patch``, a fourth all-PMOS doubler stage on ``v3 -> vout``
  with its own stacked reservoir and the same 70:10 clamp, at 10 uA and at
  zero load.

Every deck is the committed load deck's timeline (EN at 100 ns, 10 us at zero
load, 1 ns load edge, 10 us hold, 1 ns release, 4 us of idle; 0.2 ns step) with
the full HV6 screen: six terminal pairs per MOSFET, every MIM plate, both PNP
polarities and every raised well, scored against the unchanged class bounds.

Each family runs as one ``klt sim`` deck list on the batch fleet, never as a
local loop; one unit may run locally as a probe:

    python3 sim/hv-variant/experiments/set-point-9v5/bench.py render /tmp/sp95/base --family base
    klt sim /tmp/sp95/base/request.json --backend batch --wait-for-capacity 600 \\
        -o /tmp/sp95/base/run --report-out /tmp/sp95/base/run/report.json
    python3 sim/hv-variant/experiments/set-point-9v5/bench.py collect RUN_DIR [MORE_RUN_DIRS]
    python3 sim/hv-variant/experiments/set-point-9v5/bench.py check   # patches, inputs and logs replay
    python3 sim/hv-variant/experiments/set-point-9v5/bench.py area    # the first-order area table
    python3 sim/hv-variant/experiments/set-point-9v5/bench.py window  # the clamp's first-order ratio window
    python3 sim/hv-variant/experiments/set-point-9v5/bench.py probe [KEEP_DIR] --unit s4-high_cold-i10u [--short]

``probe`` runs one unit locally: the 9 us timeline at a chosen step with ``--short``, or otherwise the
fleet deck itself (the committed 24 us timeline at the 0.2 ns step). ``archive-probe`` keeps a probe's
deck, log and replayed row in ``results/probes`` (``short``) or ``results/probes-full`` (the fleet deck).

``collect`` takes several run directories, one per family; a planned unit no run
passed is replayed from ``results/logs`` once its row still names the current
renderer's deck and its archived log still hashes to the row.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import importlib.util
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM = HERE.parents[2]
ROOT = SIM.parent
sys.path.insert(0, str(SIM))
from harness.ngspice_screen import (
    Point,
    SENTINELS,
    archive_unit_log,
    digest,
    finish_record,
    fleet_environment,
    load_deck_report,
    read_measurements,
    render_deck_request,
    verify_pdk,
)
from harness.strict_json import no_duplicate_keys
from harness.terminal_stress import FORWARD_METRICS, TERMINALS, TerminalPairs

_SPEC = importlib.util.spec_from_file_location("hv_compare", HERE.parents[1] / "compare.py")
compare = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = compare
_SPEC.loader.exec_module(compare)

BASELINE = ROOT / "layout/hv/probes/pre-cold-start"
BASELINE_NETLIST = BASELINE / "charge_pump_hv.spice"
BASELINE_RECORD = BASELINE / "hv-variant.json"
GENERATOR = BASELINE / "generate_netlist.py"
RECORD = HERE / "results" / "record.json"
LOGS = HERE / "results" / "logs"
#: The local single-corner probes by timeline: the manifest ``check`` replays each set from and the
#: folder of its archived decks and logs. ``short`` is the 9 us timeline; ``full`` is the fleet decks' own.
PROBES = {"short": HERE / "results" / "probes.json", "full": HERE / "results" / "probes-full.json"}
PROBE_LOGS = {"short": HERE / "results" / "probes", "full": HERE / "results" / "probes-full"}
PROBE_KEYS = ("step_ns", "deck_sha256", "log_sha256", "engine", "row")
#: The two candidates: the patch to the committed generator and the netlist that patch writes with ``--hv``.
PATCHES = {"ratio": HERE / "ratio.patch", "s4": HERE / "stage4.patch"}
NETLISTS = {"ratio": HERE / "ratio.spice", "s4": HERE / "stage4.spice"}
TOP = "charge_pump_hv"
#: The nine screened corners: the five sentinels, then the four of spec 0004 section 3.
CORNERS = {
    **{name: Point(*values) for name, values in SENTINELS.items()},
    "ff_25c": Point("ff", "ff", "ff", "ff", 25, 3.63),
    "ff_125c": Point("ff", "ff", "ff", "ff", 125, 3.63),
    "fs_m40c": Point("fs", "typical", "typical", "typical", -40, 3.63),
    "sf_m40c": Point("sf", "ss", "ss", "ss", -40, 3.63),
}
LIGHT_LOAD_A = 10e-6
#: What the study plans, in record order: netlist family and load.
PLANS = (("base", LIGHT_LOAD_A), ("ratio", LIGHT_LOAD_A), ("s4", LIGHT_LOAD_A), ("s4", 0.0))
#: The held output must not fall under this at any corner or load (the C1 contract's lower figure).
FLOOR_V = 9.5
#: The proposed HV3 ceiling and the 10 V drain name-plate the largest VOUT anywhere is read against.
CEILING_V, DRAIN_V = compare.CEILING_V, compare.S6_BOUNDS["10v0_asym_drain"]
STEP_NS = 0.2
#: A probe only: startup, 4 us at zero load, 4 us at the load, 1 us after release.
SHORT_TIMELINE = {
    "en_edge_s": (100e-9, 102e-9), "load_on_s": 4e-6, "load_off_s": 8e-6, "tstop_s": 9e-6,
    "idle_window_s": (2e-6, 4e-6), "settle_window_s": (7e-6, 8e-6),
    "release_window_s": (8e-6, 8.5e-6), "post_window_s": (8.5e-6, 9e-6),
}
CURRENT_KEYS = ("idle_input_a", "loaded_input_a", "post_input_a")
TERMINAL_LABELS = tuple(t for t, _, _ in TERMINALS)
#: The per-class peaks a row reports: name, MOS family, terminal labels.
CLASSES = (("mos_03v3", "03v3", TERMINAL_LABELS), ("mos_06v0", "06v0", TERMINAL_LABELS),
           ("mos_10v0_drain", "10v0_asym", ("ds", "db")), ("mos_10v0_gate", "10v0_asym", ("gs", "gd", "gb", "sb")))
#: A fourth stage takes longer than the committed decks: one deck per worker, one round per job.
UNIT_TIMEOUT_S, JOB_TIMEOUT_S, WORKERS_PER_JOB, MAX_JOBS = 3400, 3600, 4, 10
AREA_KEYS = ("mim_units", "mos_width_um", "mos_area_um2", "poly_squares", "poly_count", "pnps",
             "active_devices_um2", "active_block_mm2", "mim_coupon_mm2", "pump_total_mm2")


# ------------------------------------------------------------------ netlists


def patched_generator(family, folder):
    """``folder`` with the family's patch applied to a copy of the committed generator; returns its path."""
    (Path(folder) / "design").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(GENERATOR, Path(folder) / "design" / GENERATOR.name)
    subprocess.run(["git", "init", "--quiet"], cwd=folder, check=True)
    subprocess.run(["git", "apply", str(PATCHES[family])], cwd=folder, check=True)
    return Path(folder) / "design" / GENERATOR.name


def patched_netlist(family, folder):
    """What the patched generator writes with ``--hv``, through the same command line as the design's."""
    target = Path(folder) / "charge_pump_hv.spice"
    subprocess.run([sys.executable, str(patched_generator(family, folder)), "--hv", "--output", str(target)],
                   check=True, capture_output=True, text=True)
    return target.read_bytes()


def netlist(family):
    """The netlist text a family simulates, inlined into each deck."""
    if family == "base":
        return "\n".join(compare.no_clamp_netlist(BASELINE_NETLIST.read_text()))
    return NETLISTS[family].read_text()


def check_patches():
    """Refuse, through ``ValueError``, a patch that does not turn the committed generator into one that writes
    the committed candidate netlist, or a design that no longer matches its generator."""
    for family in PATCHES:
        with tempfile.TemporaryDirectory() as temp:
            if patched_netlist(family, temp) != NETLISTS[family].read_bytes():
                raise ValueError(f"{PATCHES[family].name} does not write {NETLISTS[family].name}")
    for flag in ((), ("--hv",)):
        result = subprocess.run([sys.executable, str(GENERATOR), *flag, "--check"], capture_output=True, text=True,
                                check=False)
        if result.returncode:
            raise ValueError(f"the committed design no longer matches its generator: {result.stderr.strip()}")


# --------------------------------------------------------------------- units


def load_tag(amps):
    return "i10u" if math.isclose(amps, LIGHT_LOAD_A) else "i0"


def plan_key(family, load_a):
    return f"{family}@{load_tag(load_a)}"


def unit_ids():
    """Every unit in record order: id, family, corner, load."""
    for family, load_a in PLANS:
        for corner in CORNERS:
            yield f"{family}-{corner}-{load_tag(load_a)}", family, corner, load_a


def parse_unit(unit_id):
    for uid, family, corner, load_a in unit_ids():
        if uid == unit_id:
            return family, corner, load_a
    raise ValueError(f"unknown unit {unit_id}")


def build_deck(family, corner, load_a, timeline=None, step_ns=STEP_NS):
    """One self-contained deck: (deck text, terminal-pair screen, required keys, optional keys)."""
    point, text = CORNERS[corner], netlist(family)
    timeline = timeline or compare.FULL_TIMELINE
    dut = [f"xdut vdd 0 en out pgood {TOP}"]
    pairs = compare.well_pairs(TerminalPairs.of(text, "\n".join(dut), reverse_pnp=True))
    vdd, (on, off) = point.vin, timeline["en_edge_s"]
    start, stop = timeline["load_on_s"], timeline["load_off_s"]
    load = (f"iload out 0 pwl(0 0 {start:g} 0 {start + 1e-9:g} {load_a:g} {stop:g} {load_a:g} {stop + 1e-9:g} 0)"
            if load_a else "iload out 0 0")
    stimulus = [f"vinput vdd 0 {vdd:g}", f"ven en 0 pwl(0 0 {on:g} 0 {off:g} {vdd})", load]
    nodes = {"ref": "xdut.ref", "vr": "xdut.vr", "v1": "xdut.v1", "v2": "xdut.v2", "clka": "xdut.clka"}
    stages = ["v1", "v2"]
    if "xdut.v3" in pairs.nodes:
        nodes["v3"] = "xdut.v3"
        stages.append("v3")
    saved = sorted(set(pairs.nodes) | {"en", "vdd", "out", "pgood"} | set(nodes.values()))
    step = f"{step_ns:g}n"
    commands = [".control", "set num_threads=1", "set numdgt=10",
                "save " + " ".join([f"v({n})" for n in saved] + ["i(vinput)"]),
                f"tran {step} {timeline['tstop_s']:g} 0 {step}",
                "let end_time = vecmax(time)", "print end_time"]
    required, optional = ["end_time"], []

    def meas(name, rest, opt=False):
        commands.append(f"meas tran {name} {rest}")
        (optional if opt else required).append(name)

    tstop = timeline["tstop_s"]
    idle_lo, idle_hi = timeline["idle_window_s"]
    settle_lo, settle_hi = timeline["settle_window_s"]
    meas("all_max", f"MAX v(out) from=0 to={tstop:g}")
    meas("idle_min", f"MIN v(out) from={idle_lo:g} to={idle_hi:g}")
    meas("idle_max", f"MAX v(out) from={idle_lo:g} to={idle_hi:g}")
    meas("idle_pgood_min", f"MIN v(pgood) from={idle_lo:g} to={idle_hi:g}")
    meas("pgood_high", f"MAX v(pgood) from=0 to={tstop:g}")
    meas("ref_v", f"AVG v({nodes['ref']}) from={idle_lo:g} to={idle_hi:g}")
    meas("vr_max", f"MAX v({nodes['vr']}) from={idle_lo:g} to={idle_hi:g}")
    meas("t_en_half", f"WHEN v(en)={point.vin / 2:g} RISE=1")
    for stage in stages:
        meas(f"idle_{stage}_min", f"MIN v({nodes[stage]}) from={idle_lo:g} to={idle_hi:g}")
        meas(f"idle_{stage}_max", f"MAX v({nodes[stage]}) from={idle_lo:g} to={idle_hi:g}")
    meas("t_rise_8v", "WHEN v(out)=8.0 RISE=1", True)
    meas("t_rise_9v5", "WHEN v(out)=9.5 RISE=1", True)
    meas("t_pgood", "WHEN v(pgood)=1.5 RISE=1", True)
    meas("vout_at_pgood", "FIND v(out) WHEN v(pgood)=1.5 RISE=1", True)
    meas("idle_input_a", f"AVG i(vinput) from={idle_lo + 0.5e-6:g} to={idle_hi:g}")
    meas("hold_min", f"MIN v(out) from={start:g} to={stop:g}")
    meas("hold_max", f"MAX v(out) from={start:g} to={stop:g}")
    meas("hold_pgood_min", f"MIN v(pgood) from={start:g} to={stop:g}")
    meas("settled_min", f"MIN v(out) from={settle_lo:g} to={settle_hi:g}")
    meas("settled_max", f"MAX v(out) from={settle_lo:g} to={settle_hi:g}")
    meas("ripple_pp", f"PP v(out) from={settle_lo:g} to={settle_hi:g}")
    for stage in stages:
        meas(f"settled_{stage}_min", f"MIN v({nodes[stage]}) from={settle_lo:g} to={settle_hi:g}")
        meas(f"settled_{stage}_max", f"MAX v({nodes[stage]}) from={settle_lo:g} to={settle_hi:g}")
    meas("loaded_input_a", f"AVG i(vinput) from={settle_lo:g} to={settle_hi:g}")
    meas("twenty_clka", f"TRIG v({nodes['clka']}) VAL=1.3 RISE=2 TD={settle_lo:g} "
         f"TARG v({nodes['clka']}) VAL=1.3 RISE=22 TD={settle_lo:g}", True)
    lo, hi = timeline["release_window_s"]
    meas("release_min", f"MIN v(out) from={lo:g} to={hi:g}")
    meas("release_max", f"MAX v(out) from={lo:g} to={hi:g}")
    lo, hi = timeline["post_window_s"]
    meas("post_min", f"MIN v(out) from={lo:g} to={hi:g}")
    meas("post_max", f"MAX v(out) from={lo:g} to={hi:g}")
    meas("post_input_a", f"AVG i(vinput) from={(lo + hi) / 2:g} to={hi:g}")
    commands += pairs.lines + ["quit", ".endc", ".end", ""]
    required += sorted(pairs.keys)
    deck = "\n".join([*compare.header(point, f"{family} {load_tag(load_a)}"), *text.splitlines(),
                      *dut, *stimulus, *commands])
    return deck, pairs, required, optional


# --------------------------------------------------------------- stress screen


def class_peaks(row):
    """The largest excursion of each device class in one row: ``[value, instance, terminal]``."""
    peaks = {}
    for name, family, labels in CLASSES:
        found = [(row["mos_v"][family][label][0], row["mos_v"][family][label][1], label)
                 for label in labels if label in row["mos_v"].get(family, {})]
        peaks[name] = list(max(found)) if found else None
    peaks["mim_plate"] = list(row["max_mim_v"])
    for family in compare.WELL_BOUND:
        peaks[f"well_{family}"] = list(row["well_v"][family]) if family in row["well_v"] else None
    forward = [(row["mos_v"][family][label][0], row["mos_v"][family][label][1], label)
               for family in compare.FAMILIES for label in FORWARD_METRICS
               if label in row["mos_v"].get(family, {})]
    peaks["body_junction_forward"] = list(max(forward)) if forward else None
    return peaks


def reverse_exceedances(row):
    return [e for e in row["exceedances"] if e["metric"] not in FORWARD_METRICS]


def forward_exceedances(row):
    return [e for e in row["exceedances"] if e["metric"] in FORWARD_METRICS]


def derive(row):
    """What the study reads from one row: the held output against the floor, the largest output against the
    ceiling and the drain name-plate, the per-class peaks and the two exceedance counts."""
    m, peaks = row["measurements"], class_peaks(row)
    drain_well = peaks["well_10v0_asym"][0] if peaks["well_10v0_asym"] else 0.0
    return {
        "settled_mid_v": (m["settled_min"] + m["settled_max"]) / 2,
        "holds_9v5": bool(m["settled_min"] >= FLOOR_V),
        "over_hv3_ceiling_v": m["all_max"] - CEILING_V,
        "drain_nameplate_margin_v": DRAIN_V - max(peaks["mos_10v0_drain"][0], drain_well),
        "reverse_exceedances": len(reverse_exceedances(row)),
        "forward_exceedances": len(forward_exceedances(row)),
        "class_peaks_v": peaks,
        "stage_mid_v": {stage: (m[f"settled_{stage}_min"] + m[f"settled_{stage}_max"]) / 2
                        for stage in ("v1", "v2", "v3") if f"settled_{stage}_min" in m},
        "fclk_mhz": 20 / m["twenty_clka"] / 1e6 if m.get("twenty_clka") else None,
        "idle_input_ma": m["idle_input_a"] * 1e3, "loaded_input_ma": m["loaded_input_a"] * 1e3,
    }


def make_row(unit_id, measurements, pairs, timeline, load_a, deck_sha256=None):
    family, corner = parse_unit(unit_id)[:2]
    row = {"id": unit_id, "family": family, "corner": corner, "load_a": load_a, "point": CORNERS[corner].key(),
           "deck_sha256": deck_sha256,
           "timeline": {k: (list(v) if isinstance(v, tuple) else v) for k, v in timeline.items()},
           "measurements": measurements, **compare.stress(pairs, measurements)}
    row["derived"] = derive(row)
    return row


def record_from_log(unit_id, log, timeline=None, step_ns=STEP_NS):
    family, corner, load_a = parse_unit(unit_id)
    deck, pairs, required, optional = build_deck(family, corner, load_a, timeline, step_ns)
    measurements, deck_sha256 = finish_record(
        read_measurements(log, set(required), set(optional)), timeline or compare.FULL_TIMELINE, CURRENT_KEYS,
        unit_id, deck=deck)
    return make_row(unit_id, measurements, pairs, timeline or compare.FULL_TIMELINE, load_a, deck_sha256)


def archived(path, text):
    """Write ``text`` to ``path`` as a gzip archive whose bytes do not depend on the time of writing."""
    with open(path, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as handle:
        handle.write(text.encode())


def read_archive(path):
    """Decompress ``path``; a missing or damaged archive ends the command naming it."""
    try:
        return gzip.decompress(Path(path).read_bytes())
    except (OSError, EOFError) as exc:
        raise SystemExit(f"{path}: unreadable archive ({exc})") from exc


# --------------------------------------------------------------------- results


def clamp_window():
    """First-order, from the committed 42-case record: the output-clamp ratio the committed reference-tracked
    shunt needs to hold ``FLOOR_V`` at every sentinel, and the largest ratio that keeps the largest output
    under ``DRAIN_V`` at every sentinel.

    The divider sets the balance at ``ratio x ref``, so the output inherits the bandgap's spread. Each
    sentinel's offset is the committed 62:10 balance minus the balance the forced-output clamp bench measured
    there, carried to the new ratio unchanged; the allowance is the largest VOUT anywhere above that measured
    balance over the committed load transients, so the drain sees ``ratio x ref + allowance`` at most.
    """
    data = json.loads(BASELINE_RECORD.read_text(), object_pairs_hook=no_duplicate_keys)
    dc = {row["sentinel"]: row["measurements"] for row in data["records"] if row["variant"] == "clamp_dc"}
    loads = [row for row in data["records"] if row["variant"] == "load"]
    lo = compare.HV["shunt_lo_squares"]
    committed_ratio = (round(lo * (compare.TARGET_V / compare.HV["nominal_ref_v"] - 1)) + lo) / lo
    allowance = max(row["measurements"]["all_max"] - dc[row["sentinel"]]["clamp_balance_v"] for row in loads)
    sentinels = {}
    for sentinel, m in dc.items():
        offset = committed_ratio * m["ref_v"] - m["clamp_balance_v"]
        sentinels[sentinel] = {"ref_v": m["ref_v"], "committed_balance_v": m["clamp_balance_v"], "offset_v": offset,
                               "ratio_to_hold_floor": (FLOOR_V + offset) / m["ref_v"],
                               "ratio_under_drain": (DRAIN_V - allowance) / m["ref_v"]}
    worst = lambda pick: max(sentinels, key=lambda s: pick(sentinels[s]))
    return {"committed_ratio": committed_ratio, "allowance_v": allowance, "sentinels": sentinels,
            "ratio_needed_min": sentinels[worst(lambda r: r["ratio_to_hold_floor"])]["ratio_to_hold_floor"],
            "ratio_needed_sentinel": worst(lambda r: r["ratio_to_hold_floor"]),
            "ratio_allowed_max": sentinels[worst(lambda r: -r["ratio_under_drain"])]["ratio_under_drain"],
            "ratio_allowed_sentinel": worst(lambda r: -r["ratio_under_drain"])}


def held_output(ratio, sentinel):
    """The first-order held output of a reference-tracked clamp at ``ratio`` at one sentinel of ``clamp_window``."""
    row = clamp_window()["sentinels"][sentinel]
    return ratio * row["ref_v"] - row["offset_v"]


def area_table():
    """The first-order area of the committed netlist and of each family's, by ``compare.area``."""
    table = {}
    for name, text in (("committed", BASELINE_NETLIST.read_text()), ("base", netlist("base")),
                       ("ratio", netlist("ratio")), ("s4", netlist("s4"))):
        found = compare.area(text)
        table[name] = {key: found[key] for key in AREA_KEYS}
    return table


def summarize(rows):
    """Per family and load: the held and largest output at every corner, the exceedance counts and the
    per-class peaks; then the first-order area table."""
    summary = {"floor_v": FLOOR_V, "ceiling_hv3_v": CEILING_V, "drain_bound_v": DRAIN_V, "plans": {}}
    for family, load_a in PLANS:
        selected = [r for r in rows if r["family"] == family and math.isclose(r["load_a"], load_a)]
        peaks = {}
        for name in (*[c[0] for c in CLASSES], "mim_plate", "well_03v3", "well_06v0", "well_10v0_asym",
                      "body_junction_forward"):
            found = [(r["derived"]["class_peaks_v"][name], r["id"]) for r in selected
                     if r["derived"]["class_peaks_v"][name]]
            peaks[name] = [*max(found, key=lambda item: item[0][0])[0], max(found, key=lambda i: i[0][0])[1]] if found else None
        summary["plans"][plan_key(family, load_a)] = {
            "corners": {r["corner"]: {"settled_v": [r["measurements"]["settled_min"], r["measurements"]["settled_max"]],
                                      "idle_v": [r["measurements"]["idle_min"], r["measurements"]["idle_max"]],
                                      "all_max_v": r["measurements"]["all_max"],
                                      "release_max_v": r["measurements"]["release_max"],
                                      "ref_v": r["measurements"]["ref_v"],
                                      "reverse_exceedances": r["derived"]["reverse_exceedances"],
                                      "forward_exceedances": r["derived"]["forward_exceedances"]}
                         for r in selected},
            "settled_min_v": min(r["measurements"]["settled_min"] for r in selected),
            "settled_max_v": max(r["measurements"]["settled_max"] for r in selected),
            "all_max_v": max(r["measurements"]["all_max"] for r in selected),
            "holds_9v5_corners": [r["corner"] for r in selected if r["derived"]["holds_9v5"]],
            "reverse_exceedances": sum(r["derived"]["reverse_exceedances"] for r in selected),
            "forward_exceedances": sum(r["derived"]["forward_exceedances"] for r in selected),
            "drain_nameplate_margin_min_v": min(r["derived"]["drain_nameplate_margin_v"] for r in selected),
            "class_peaks_v": peaks,
        }
    summary["area"] = area_table()
    return summary


def collect_inputs():
    return {"committed_netlist_sha256": digest(BASELINE_NETLIST), "generator_sha256": digest(GENERATOR),
            "patch_sha256": {name: digest(path) for name, path in PATCHES.items()},
            "candidate_netlist_sha256": {name: digest(path) for name, path in NETLISTS.items()},
            "bench_sha256": digest(Path(__file__).resolve()), "compare_sha256": digest(Path(compare.__file__).resolve()),
            "model_sha256": compare.ALL_MODEL_SHA, "hv_record_sha256": digest(BASELINE_RECORD)}


def passed_units(run_dirs):
    """The passed unit of each id across ``run_dirs``, the later run winning, with its run directory."""
    by_id = {}
    for directory in run_dirs:
        base = Path(directory)
        report = load_deck_report(base)
        if report.get("backend") != "batch":
            raise SystemExit(f"{base}: expected a fleet run")
        for unit in report["units"]:
            if unit["id"] not in {uid for uid, *_ in unit_ids()}:
                raise SystemExit(f"{base}: unexpected unit {unit['id']}")
            if unit["id"] not in by_id or unit["status"] == "pass":
                by_id[unit["id"]] = base, unit
    return by_id


def collect(run_dirs):
    """Archive every planned unit's fleet log under ``results/logs`` and write ``results/record.json``."""
    LOGS.mkdir(parents=True, exist_ok=True)
    prior = json.loads(RECORD.read_text(), object_pairs_hook=no_duplicate_keys) if RECORD.exists() else None
    prior_rows = {row["id"]: row for row in prior["records"]} if prior else {}
    by_id = passed_units(run_dirs)
    fresh, missing = {}, []
    for uid, (base, unit) in by_id.items():
        if unit["status"] != "pass":
            raise SystemExit(f"{uid}: fleet status {unit['status']}; rerun this unit")
        text, *_ = build_deck(*parse_unit(uid))
        if (base / uid / f"{uid}.cir").read_text() != text or unit["deck_sha256"] != hashlib.sha256(text.encode()).hexdigest():
            raise SystemExit(f"{uid}: the staged deck differs from the current renderer")
        fresh[uid] = (base, unit)
    for uid, *_ in unit_ids():
        if uid in fresh:
            continue
        row = prior_rows.get(uid)
        if row is None or row["deck_sha256"] != hashlib.sha256(build_deck(*parse_unit(uid))[0].encode()).hexdigest():
            missing.append(uid)
        elif hashlib.sha256(read_archive(LOGS / row["log_file"])).hexdigest() != row["log_sha256"]:
            raise SystemExit(f"{uid}: the archived log differs from the previous record")
    if missing:
        raise SystemExit(f"no passed fleet run for {missing}")
    rows, engines = [], set()
    for uid, *_ in unit_ids():
        if uid in fresh:
            base, unit = fresh[uid]
            log = archive_unit_log(base, unit, LOGS)
            row = record_from_log(uid, log.decode())
            row.update(log_sha256=hashlib.sha256(log).hexdigest(), fleet_engine_version=int(unit["engine_version"]),
                       log_file=f"{uid}.log.gz")
        else:
            row = dict(prior_rows[uid])
            if hashlib.sha256(read_archive(LOGS / row["log_file"])).hexdigest() != row["log_sha256"]:
                raise SystemExit(f"{uid}: the archived log differs from the record")
        engines.add(row["fleet_engine_version"])
        rows.append(row)
    if len(engines) != 1:
        raise SystemExit(f"the fleet ran more than one engine: {sorted(engines)}")
    environment = None
    for directory in run_dirs:
        environment = fleet_environment(load_deck_report(Path(directory)), compare.ALL_MODEL_SHA,
                                        pdk_revision=compare.PDK_REV, prior=environment)
    document = {
        "schema_version": 1,
        "description": "HV pump set-point study (issue #369): the unregulated headroom and two 9.5 V candidates "
                       "over the nine screened corners on the pinned GF180D models",
        "spec": {"source": "design/topology-selection-hv.md device classes; spec/0004 section 3 corners",
                 "floor_v": FLOOR_V, "ceiling_hv3_v": CEILING_V, "drain_bound_v": DRAIN_V,
                 "s6_bounds_v": compare.S6_BOUNDS, "well_bounds_v": compare.WELL_BOUND},
        "environment": environment,
        "timeline": {k: (list(v) if isinstance(v, tuple) else v) for k, v in compare.FULL_TIMELINE.items()},
        "step_ns": STEP_NS, "loads_a": sorted({load for _, load in PLANS}),
        "corners": {name: point.key() for name, point in CORNERS.items()},
        "inputs": collect_inputs(),
        "records": rows,
        "summary": summarize(rows),
    }
    RECORD.parent.mkdir(parents=True, exist_ok=True)
    pending = RECORD.with_suffix(".pending")
    pending.write_text(json.dumps(document, indent=2, allow_nan=False) + "\n")
    pending.replace(RECORD)
    return document


def replayed_row(row, log, timeline, step_ns):
    """The row ``log`` replays to, without the three keys only a fleet run or an archive adds."""
    fresh = json.loads(json.dumps(record_from_log(row["id"], log, timeline, step_ns), allow_nan=False))
    return {k: v for k, v in fresh.items() if k not in ("fleet_engine_version", "log_sha256", "log_file")}


def check_probes():
    """Every archived local probe of each set against its manifest: the deck still renders byte for byte
    and the row replays."""
    checked = {}
    for kind, path in PROBES.items():
        if not path.exists():
            continue
        manifest = json.loads(path.read_text(), object_pairs_hook=no_duplicate_keys)
        for uid, entry in manifest.items():
            family, corner, load_a = parse_unit(uid)
            timeline = SHORT_TIMELINE if entry["timeline"] == "short" else compare.FULL_TIMELINE
            deck, *_ = build_deck(family, corner, load_a, timeline, entry["step_ns"])
            if read_archive(PROBE_LOGS[kind] / f"{uid}.cir.gz") != deck.encode():
                raise ValueError(f"{uid}: the archived {kind} probe deck differs from the current renderer")
            log = read_archive(PROBE_LOGS[kind] / f"{uid}.log.gz").decode()
            if hashlib.sha256(log.encode()).hexdigest() != entry["log_sha256"]:
                raise ValueError(f"{uid}: the archived {kind} probe log differs from the manifest")
            if replayed_row(entry["row"], log, timeline, entry["step_ns"]) != entry["row"]:
                raise ValueError(f"{uid}: the {kind} probe row does not replay from its log")
            checked[f"{uid}@{kind}"] = entry
    return checked


def archive_probe(unit_id, folder, short=False, step_ns=STEP_NS):
    """Keep one local probe's deck and log under its set's ``results/probes`` folder and its replayed row in
    that set's manifest."""
    family, corner, load_a = parse_unit(unit_id)
    kind = "short" if short else "full"
    timeline = SHORT_TIMELINE if short else compare.FULL_TIMELINE
    deck, *_ = build_deck(family, corner, load_a, timeline, step_ns)
    folder = Path(folder)
    if (folder / "bench.cir").read_text() != deck:
        raise SystemExit(f"{unit_id}: {folder / 'bench.cir'} is not the deck the current renderer writes")
    log = (folder / "ngspice.log").read_text()
    row = json.loads(json.dumps(record_from_log(unit_id, log, timeline, step_ns), allow_nan=False))
    PROBE_LOGS[kind].mkdir(parents=True, exist_ok=True)
    archived(PROBE_LOGS[kind] / f"{unit_id}.cir.gz", deck)
    archived(PROBE_LOGS[kind] / f"{unit_id}.log.gz", log)
    manifest = (json.loads(PROBES[kind].read_text(), object_pairs_hook=no_duplicate_keys)
                if PROBES[kind].exists() else {})
    engine = subprocess.run(["ngspice", "--version"], capture_output=True, text=True, check=True).stdout
    manifest[unit_id] = {"timeline": kind, "step_ns": step_ns,
                         "deck_sha256": hashlib.sha256(deck.encode()).hexdigest(),
                         "log_sha256": hashlib.sha256(log.encode()).hexdigest(),
                         "engine": re.search(r"ngspice-\d+", engine).group(0) + " (local probe)",
                         "row": row}
    PROBES[kind].write_text(json.dumps(manifest, indent=2, allow_nan=False) + "\n")
    return manifest[unit_id]


def check():
    """The patches, the committed inputs, every archived probe and, once a fleet record exists, every archived
    fleet log against it."""
    check_patches()
    probes = check_probes()
    if not RECORD.exists():
        return {"probes": probes, "records": []}
    data = json.loads(RECORD.read_text(), object_pairs_hook=no_duplicate_keys)
    if data["inputs"] != collect_inputs():
        raise ValueError("recorded inputs differ from the committed ones")
    if [row["id"] for row in data["records"]] != [uid for uid, *_ in unit_ids()]:
        raise ValueError("the record does not carry every unit in record order")
    for row in data["records"]:
        raw = read_archive(LOGS / row["log_file"])
        if hashlib.sha256(raw).hexdigest() != row["log_sha256"]:
            raise ValueError(f"{row['id']}: the archived log differs from the record")
        committed = {k: v for k, v in row.items() if k not in ("fleet_engine_version", "log_sha256", "log_file")}
        if replayed_row(row, raw.decode(), compare.FULL_TIMELINE, STEP_NS) != committed:
            raise ValueError(f"{row['id']}: the record does not replay from its log")
    if json.loads(json.dumps(summarize(data["records"]), allow_nan=False)) != data["summary"]:
        raise ValueError("the stored summary does not replay from the archived rows")
    return {"probes": probes, "records": data["records"]}


# -------------------------------------------------------------------- commands


def render(destination, families=None):
    decks = []
    for uid, family, corner, load_a in unit_ids():
        if families and family not in families:
            continue
        deck, *_ = build_deck(family, corner, load_a)
        decks.append({"id": uid, "text": deck, "inputs": [], "outputs": [], "timeout_s": UNIT_TIMEOUT_S})
    return render_deck_request(destination, decks, model_sha=compare.ALL_MODEL_SHA, timeout_s=UNIT_TIMEOUT_S,
                               job_timeout_s=JOB_TIMEOUT_S, max_concurrent_jobs=MAX_JOBS,
                               max_workers=WORKERS_PER_JOB, max_units_per_job=WORKERS_PER_JOB)


def probe(unit_id, keep=None, short=False, step_ns=STEP_NS):
    """Run one unit locally (a probe, never the matrix) and return ``(row, log, folder)``."""
    family, corner, load_a = parse_unit(unit_id)
    timeline = SHORT_TIMELINE if short else None
    deck, pairs, required, optional = build_deck(family, corner, load_a, timeline, step_ns)
    install = verify_pdk(compare.ALL_MODEL_SHA)
    folder = Path(keep or tempfile.mkdtemp(prefix="sp95-probe-"))
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "bench.cir").write_text(deck)
    log = compare.run_spice(deck, folder, "ngspice", label=f"probe {unit_id}",
                            env=dict(os.environ, PDK_ROOT=str(install.path.parent)))
    (folder / "ngspice.log").write_text(log)
    measurements, deck_sha256 = finish_record(read_measurements(log, set(required), set(optional)),
                                              timeline or compare.FULL_TIMELINE, CURRENT_KEYS, unit_id, deck=deck)
    return make_row(unit_id, measurements, pairs, timeline or compare.FULL_TIMELINE, load_a, deck_sha256), log, folder


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("render", "collect", "check", "area", "window", "probe", "archive-probe"))
    parser.add_argument("paths", type=Path, nargs="*",
                        help="render: output directory; collect: the klt sim run directories; probe and archive-probe: "
                             "the probe's kept folder")
    parser.add_argument("--family", action="append", default=[], choices=("base", "ratio", "s4"),
                        help="render: only these netlist families (default: all)")
    parser.add_argument("--unit", default="s4-high_cold-i10u", help="probe and archive-probe: the unit id")
    parser.add_argument("--short", action="store_true", help="probe and archive-probe: the 9 us timeline")
    parser.add_argument("--step-ns", type=float, default=STEP_NS, help="probe and archive-probe: the tran step in ns")
    args = parser.parse_args(argv)
    if args.command == "render":
        request = render(args.paths[0], args.family)
        print(f"{len(request['decks'])} decks in {Path(args.paths[0]) / 'decks'}")
    elif args.command == "collect":
        document = collect(args.paths)
        print(f"{len(document['records'])} records -> {RECORD}")
    elif args.command == "check":
        data = check()
        print(f"Verified the patches, {len(data['probes'])} archived probes and {len(data['records'])} archived "
              f"fleet logs against the record")
    elif args.command == "area":
        print(json.dumps(area_table(), indent=2))
    elif args.command == "window":
        window = clamp_window()
        window["held_output_v"] = {f"{ratio:g}": {s: round(held_output(ratio, s), 6) for s in window["sentinels"]}
                                   for ratio in (7.9, 8.0, 8.1, 8.2)}
        print(json.dumps(window, indent=2))
    elif args.command == "archive-probe":
        entry = archive_probe(args.unit, args.paths[0], args.short, args.step_ns)
        print(f"{args.unit}: archived {entry['engine']} probe, settled "
              f"{entry['row']['measurements']['settled_min']:g}-{entry['row']['measurements']['settled_max']:g} V")
    else:
        row, _, folder = probe(args.unit, args.paths[0] if args.paths else None, args.short, args.step_ns)
        print(json.dumps({"measurements": {k: v for k, v in row["measurements"].items() if not k.startswith("pair")},
                          "derived": row["derived"]}, indent=2))
        print(f"deck and log kept in {folder}")


if __name__ == "__main__":
    main()
