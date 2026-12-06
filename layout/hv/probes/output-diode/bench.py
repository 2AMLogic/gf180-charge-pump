"""A deep n-well / p-substrate diode on the pump's output pad: does the pump notice it? (issue #293).

The output pad may take the foundry ``diode_dw2ps`` junction, cathode on the pad and anode on
the substrate, to sink a negative strike. The PDK has no ESD data for it and nothing here is an
ESD claim. This bench asks only what the diode does to the pump that drives the pad. It runs the
routed bench's own load and charged-shutdown decks (``../routed-corners/bench.py``, five corners)
three ways, as ``klt sim`` deck lists on the batch fleet: unchanged, as the control; with the
diode at the foundry PCell's smallest geometry; and with it at the size of a bare pad.
``render`` writes one request per arm, ``collect`` publishes ``results/`` once every unit
verifies, ``check`` replays the archived logs, and ``decide`` prints the rule's verdict.

The rule is judged on what the diode changes against the control, never on absolute compliance.
With the diode the pump is ``not compatible`` if at any corner

(a) the hold at 250 uA newly leaves 8.0-9.0 V, or a miss the control already has grows;
(b) a terminal-stress exceedance appears that the control has not, or the largest forward or
    reverse excursion grows;
(c) the discharge through 0.1 V takes more than 100 us, or the output does not stay under 0.1 V
    for the following 50 us;
(d) the diode's own reverse voltage reaches its modelled breakdown.

Every voltage comparison is made at the record's resolution: a difference of 10 uV or less, the
last digit the layout record states its voltages in, is no difference. A miss the control
already has grows only when it grows by more than both that and the control's own deviation from
the recorded value, which is its reproducibility. Nothing in the rule moves a bound.

The junction's leakage is not read from the transient: there its terminal current is the junction
capacitance charging on every ripple edge. ``leakage`` reads it at the operating point, on this
host's pinned models, with the transient's card biased at the mean of the loaded hold and at the
unloaded level the output settles at after the release.
"""

import argparse
from functools import lru_cache
from hashlib import sha256
import gzip
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
_SPEC = importlib.util.spec_from_file_location("routed_corners_bench", HERE.parent / "routed-corners/bench.py")
routed = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = routed
_SPEC.loader.exec_module(routed)

compare = routed.compare
#: The landed pump's own record: the control decks are its decks, and its rows are what the control reproduces.
RECORDED = routed.HERE / "results"
RESULTS = HERE / "results"
#: The foundry card: DNWELL against the p-substrate, ``bv`` 30.48 V, in the pinned model file.
MODEL, MODEL_FILE = "diode_dw2ps", "sm141064.ngspice"
BREAKDOWN_V = 30.48
#: The junction as the foundry ``diode_dw2ps`` PCell sizes it: width and length in um of deep
#: n-well, so the area is their product and the perimeter twice their sum. ``pcell`` is the
#: PCell's default and smallest geometry (the DN.1 minimum width); ``pad`` is the order of a bare pad.
SIZES = {"pcell": (1.7, 1.9), "pad": (50.0, 50.0)}
ARMS = ("control", *SIZES)
CORNERS = tuple(compare.SENTINELS)
MODES = ("load", "shutdown")
CASES = {f"{arm}-{mode}-{corner}" for arm in ARMS for mode in MODES for corner in CORNERS}
LOAD_KEYS = ("hold_min", "hold_max", "settled_min", "settled_max", "release_peak", "all_max")
#: The fleet settings of the routed bench: one unit per job, each under the 3600 s whole-job ceiling.
FLEET = {"timeout_s": 3600, "job_timeout_s": 3600, "max_concurrent_jobs": 3, "max_units_per_job": 1,
         "interrupted_grace_s": 180}
MODEL_SHA = {**compare.MODEL_SHA, **compare.HV_MODEL_SHA}
BAND = compare.BAND
DISCHARGE_LIMIT_US = 100.0
OFF_MAX_V = 0.1
LOAD_A = 250e-6
#: The last digit of the layout record's voltages: the resolution of every comparison here.
RESOLUTION_V = 1e-5
#: Room for the round-off of two printed voltages, so a change of exactly one resolution is not one beyond it.
EPSILON_V = 1e-12


def exceeds(later, earlier, later_bound=1.0, earlier_bound=1.0):
    """Whether `later` exceeds `earlier` by more than the record's resolution, each at its own bound."""
    return later * earlier_bound / later_bound - earlier > RESOLUTION_V + EPSILON_V


def _e(value):
    """`value` in e-notation, as the foundry symbol spells a junction's dimensions."""
    mantissa, exponent = f"{value:.2e}".split("e")
    return f"{mantissa.rstrip('0').rstrip('.')}e{int(exponent)}"


def size(arm):
    """The arm's junction as the PCell states it, with the card the decks instantiate."""
    width, length = SIZES[arm]
    area, perimeter = round(width * length, 6), round(2 * (width + length), 6)
    return {"width_um": width, "length_um": length, "area_um2": area, "perimeter_um": perimeter,
            "card": f"dpad psub out {MODEL} area={_e(area * 1e-12)} pj={_e(perimeter * 1e-6)} m=1"}


def section(corner):
    """The model file's diode section at `corner`: the MOS section's own, where the file has one."""
    mos = compare.Point(*compare.SENTINELS[corner]).mos
    return f"diode_{mos}" if mos in ("typical", "ss", "ff") else "diode_typical"


def diode():
    """Everything the decks and the record state about the junction."""
    return {"model": MODEL, "model_file": MODEL_FILE, "breakdown_v": BREAKDOWN_V,
            "orientation": "anode on the substrate through a 0 V source, cathode on out",
            "sizes": {arm: size(arm) for arm in SIZES},
            "section_by_corner": {corner: section(corner) for corner in CORNERS}}


def foundry_breakdown(install):
    """`bv` of the foundry `diode_dw2ps` card as `install` carries it."""
    lines = [line.strip() for line in install.model_lib.read_text().lower().splitlines()]
    if f".model {MODEL} d" not in lines:
        raise ValueError(f"the pinned model file carries no {MODEL} card")
    card = []
    for line in lines[lines.index(f".model {MODEL} d") + 1:]:
        if not line.startswith("+"):
            break
        card.append(line[1:].strip())
    bv = [parameter[3:] for parameter in card if parameter.startswith("bv=")]
    if len(bv) != 1:
        raise ValueError(f"the {MODEL} card does not state one bv")
    return float(bv[0])


def verify_card():
    """Refuse an unpinned host or a card whose breakdown is not the one this bench scores against."""
    install = compare.verify_pdk(MODEL_SHA)
    if foundry_breakdown(install) != BREAKDOWN_V:
        raise SystemExit(f"the pinned {MODEL} card breaks down at {foundry_breakdown(install)} V, "
                         f"not {BREAKDOWN_V} V")
    return install


@lru_cache(maxsize=None)
def pairs():
    return routed.physical_pairs()


def uid_of(arm, corner, mode):
    return f"{arm}-{mode}-{corner}"


def diode_measures(mode):
    """The diode's own measurements in `mode`: the voltage from its cathode to its anode, which the
    0 V source holds at ground, and the current through that anode, positive when the junction
    leaks in reverse. The current's extremes are the junction capacitance charging. In the load
    deck the averages are the leakage at the loaded hold and at the unloaded level it settles at
    after the release, each with the voltage it is read at."""
    stop = "24u" if mode == "load" else "151.002u"
    whole = [f"meas tran diode_{name} {op} {signal} from=0 to={stop}"
             for name, op, signal in (("vr_min", "MIN", "v(out)"), ("vr_max", "MAX", "v(out)"),
                                      ("i_min", "MIN", "i(vpsub)"), ("i_peak", "MAX", "i(vpsub)"),
                                      ("anode_min", "MIN", "v(psub)"), ("anode_max", "MAX", "v(psub)"))]
    settled = [f"meas tran diode_{name} {op} v(out) from={window[0]} to={window[1]}"
               for name, op, window in (("vr_hold_min", "MIN", ("10u", "20u")), ("vr_hold_max", "MAX", ("10u", "20u")),
                                        ("vr_hold", "AVG", ("18u", "20u")), ("vr_idle", "AVG", ("22u", "24u")))]
    return [*settled, *whole,
            *([] if mode == "shutdown" else ["meas tran diode_i_hold AVG i(vpsub) from=18u to=20u",
                                             "meas tran diode_i_idle AVG i(vpsub) from=22u to=24u"])]


DIODE_KEYS = {mode: tuple(line.split()[2] for line in diode_measures(mode)) for mode in MODES}


def deck(arm, corner, mode):
    """The routed bench's deck at `corner` and `mode` as the control runs it, or with the diode spliced in.

    The diode deck is the control's with four insertions and nothing else: the model file's diode
    section beside the other sections, the diode and the 0 V source in its anode after the supply,
    its two terminals on the `save` line, and its own measurements after the bench's.
    """
    text = routed.deck(corner, mode)
    if arm == "control":
        return text
    lines = text.split("\n")

    def one(prefix):
        hits = [i for i, line in enumerate(lines) if line.startswith(prefix)]
        if len(hits) != 1:
            raise ValueError(f"{len(hits)} deck lines start with {prefix!r}")
        return hits[0]

    lines.insert(one('.include "charge_pump_hv.spice"'),
                 f'.lib "{compare.FLEET_MODELS}/{MODEL_FILE}" {section(corner)}')
    supply = one("vinput ")
    lines[supply + 1:supply + 1] = ["vpsub psub 0 0", size(arm)["card"]]
    lines[one("save ")] += " v(psub) i(vpsub)"
    end = one("let end_time=vecmax(time)")
    lines[end:end] = diode_measures(mode)
    return "\n".join(lines)


def render(destination, arms=ARMS):
    """Write `destination/<arm>/request.json`, each arm's ten decks as the fleet runs them."""
    verify_card()
    model = gzip.decompress(routed.NETLIST.read_bytes())
    for arm in arms:
        folder = destination / arm
        (folder / "decks").mkdir(parents=True, exist_ok=True)
        (folder / "decks/charge_pump_hv.spice").write_bytes(model)
        entries = [{"id": uid_of(arm, corner, mode), "text": deck(arm, corner, mode), "inputs": [],
                    "outputs": [], "timeout_s": FLEET["timeout_s"]}
                   for mode in MODES for corner in CORNERS]
        compare.render_deck_request(folder, entries, model_sha=MODEL_SHA, **FLEET)


# --------------------------------------------------------------------- readings


def reverse_bound(family, metric):
    """The bound the routed bench scores a reverse `metric` of `family` against."""
    if family == "10v0_asym" and metric in ("ds", "db"):
        return compare.S6_BOUNDS["10v0_asym_drain"]
    return compare.S6_BOUNDS[{"10v0_asym": "10v0_asym_gate"}.get(family, family)]


def class_peaks(scored):
    """Each stress class's largest excursion over the transient: the reverse terminal pairs of the three MOS
    families (the 10 V asymmetric-drain devices as drain and as gate pairs, the bench's two bounds), the
    forward junction of each family, the MIM plates, the PNP base-emitter and each family's well."""
    peaks = {"mim": scored["max_mim_v"][0], "pnp_eb_reverse": scored["max_pnp_be_v"][0],
             "pnp_eb_forward": scored["max_pnp_eb_v"][0]}
    for family, metrics in scored["mos_v"].items():
        for metric, (value, _) in metrics.items():
            forward = metric in compare.FORWARD_METRICS
            label = metric.removesuffix("_forward")
            key = (("forward_" if forward else "") + family
                   + ("_drain" if not forward and family == "10v0_asym" and label in ("ds", "db")
                      else "_gate" if not forward and family == "10v0_asym" else ""))
            peaks[key] = max(peaks.get(key, 0.0), value)
    peaks.update({"well_" + family: value for family, (value, _) in scored["well_v"].items()})
    return peaks


def worst_reverse(scored):
    """The reverse-biased terminal pair, plate, junction or well closest to its bound."""
    entries = [(value, reverse_bound(family, metric), instance, metric)
               for family, metrics in scored["mos_v"].items()
               for metric, (value, instance) in metrics.items() if metric not in compare.FORWARD_METRICS]
    entries += [(scored[peak][0], bound, scored[peak][1], metric)
                for peak, bound, metric in (("max_mim_v", compare.S6_BOUNDS["mim"], "plate"),
                                            ("max_pnp_be_v", compare.S6_BOUNDS["pnp_reverse"], "eb_reverse"))]
    entries += [(value, compare.WELL_BOUND[family], instance, "well_reverse")
                for family, (value, instance) in scored["well_v"].items()]
    best = max(entries, key=lambda entry: (entry[0] / entry[1], entry[3], entry[2]))
    value, bound, instance, metric = best
    return {"instance": instance, "metric": metric, "value_v": value, "bound_v": bound}


def read(uid, raw):
    """The bench's reading of one log: the routed bench's own, the stress screen it reduces, the
    diode's terminals, and the hashes of the deck and the log."""
    arm, mode, corner = uid.split("-", 2)
    row = routed.read_case(corner, mode, raw.decode())
    if mode == "load":
        scored = compare.stress(pairs(), compare.read_measurements(raw.decode(), pairs().keys))
        forward = [failure for failure in scored["exceedances"] if failure["metric"] in compare.FORWARD_METRICS]
        if (len(forward) != row["forward_exceedances"]
                or len(scored["exceedances"]) - len(forward) != row["reverse_exceedances"]):
            raise ValueError(f"{uid}: the stress screen disagrees with the routed reading")
        row.update(worst_reverse=worst_reverse(scored), peaks=class_peaks(scored),
                   exceedances=sorted([failure["instance"], failure["metric"]] for failure in scored["exceedances"]))
    if arm != "control":
        row["diode"] = compare.read_measurements(raw.decode(), DIODE_KEYS[mode])
        if max(abs(row["diode"][key]) for key in ("diode_anode_min", "diode_anode_max")) > 1e-9:
            raise ValueError(f"{uid}: the diode's anode is not at ground")
    return {**row, "deck_sha256": sha256(deck(arm, corner, mode).encode()).hexdigest(),
            "log_sha256": sha256(raw).hexdigest()}


def recorded():
    """The landed pump's ten recorded rows."""
    return json.loads((RECORDED / "measurements.json").read_text())["results"]


def recorded_decks():
    """The recorded deck of each control case, by this bench's case name."""
    rows = recorded()
    return {uid_of("control", corner, mode): rows[f"{mode}-{corner}"]["deck_sha256"]
            for mode in MODES for corner in CORNERS}


# ---------------------------------------------------------------------- the rule


def decide(document, arm):
    """Apply the rule to `arm` beside the control: the verdict, what tripped it and the figures compared."""
    results, landed, tripped = document["results"], recorded(), []
    change, absolute, terminals, higher = {}, {}, {}, []
    for corner in CORNERS:
        control, diode = results[uid_of("control", corner, "load")], results[uid_of(arm, corner, "load")]
        c, d, r = control["measurements"], diode["measurements"], landed[f"load-{corner}"]["measurements"]
        floor = {"control": c["hold_min"] - BAND[0], "diode": d["hold_min"] - BAND[0]}
        ceiling = {"control": BAND[1] - c["hold_max"], "diode": BAND[1] - d["hold_max"]}
        absolute[corner] = {"control_floor_margin_v": floor["control"], "diode_floor_margin_v": floor["diode"],
                            "control_ceiling_margin_v": ceiling["control"], "diode_ceiling_margin_v": ceiling["diode"],
                            "control_in_band": min(floor["control"], ceiling["control"]) >= 0,
                            "diode_in_band": min(floor["diode"], ceiling["diode"]) >= 0}
        # (a) A new miss, or one the control already has grown beyond the control's reproducibility.
        for edge, margins, key, sign in (("floor", floor, "hold_min", -1), ("ceiling", ceiling, "hold_max", 1)):
            here, there = margins["control"], margins["diode"]
            if here >= 0 and there < 0:
                tripped.append({"criterion": "a", "corner": corner,
                                "finding": f"{key} {d[key]:.5f} V newly leaves the band"})
            grown = sign * (d[key] - c[key])
            if here < 0 and grown - max(RESOLUTION_V, abs(c[key] - r[key])) > EPSILON_V:
                tripped.append({"criterion": "a", "corner": corner,
                                "finding": f"the {edge} miss grows by {grown * 1e3:.5f} mV"})
        # (b) A new exceedance, or a larger worst excursion in either direction, read at one bound.
        new = sorted(set(map(tuple, diode["exceedances"])) - set(map(tuple, control["exceedances"])))
        if new:
            tripped.append({"criterion": "b", "corner": corner, "exceedances": [list(pair) for pair in new],
                            "finding": f"{len(new)} new terminal-stress exceedance(s), the first on {new[0][0]}"})
        for direction in ("forward", "reverse"):
            first, second = control[f"worst_{direction}"], diode[f"worst_{direction}"]
            if exceeds(second["value_v"], first["value_v"], second["bound_v"], first["bound_v"]):
                tripped.append({"criterion": "b", "corner": corner,
                                "finding": f"the largest {direction} excursion grows from {first['value_v']:.5f} V "
                                           f"on {first['instance']} to {second['value_v']:.5f} V on {second['instance']}"})
        off_control, off_diode = results[uid_of("control", corner, "shutdown")], results[uid_of(arm, corner, "shutdown")]
        # Beside the rule: every stress class whose largest excursion is higher with the diode, the two
        # figures above being one reading of "the worst excursion" and this the class-by-class one.
        higher += [{"corner": corner, "class": key, "control_v": control["peaks"][key], "diode_v": diode["peaks"][key]}
                  for key in sorted(control["peaks"]) if exceeds(diode["peaks"][key], control["peaks"][key])]
        change[corner] = {
            **{key + "_v": d[key] - c[key] for key in LOAD_KEYS},
            "worst_forward_v": diode["worst_forward"]["value_v"] - control["worst_forward"]["value_v"],
            "worst_reverse_v": diode["worst_reverse"]["value_v"] - control["worst_reverse"]["value_v"]
            if diode["worst_reverse"]["metric"] == control["worst_reverse"]["metric"]
            and diode["worst_reverse"]["instance"] == control["worst_reverse"]["instance"] else None,
            "forward_exceedances": diode["forward_exceedances"] - control["forward_exceedances"],
            "reverse_exceedances": diode["reverse_exceedances"] - control["reverse_exceedances"],
            "discharge_us": off_diode["discharge_to_0p1_us"] - off_control["discharge_to_0p1_us"],
            "end_hold_max_v": off_diode["measurements"]["end_hold_max"] - off_control["measurements"]["end_hold_max"],
        }
        # (c) Discharge through 0.1 V in 100 us, then under 0.1 V for the following 50 us.
        if off_diode["discharge_to_0p1_us"] > DISCHARGE_LIMIT_US or off_diode["measurements"]["end_hold_max"] > OFF_MAX_V:
            tripped.append({"criterion": "c", "corner": corner,
                            "finding": f"discharge {off_diode['discharge_to_0p1_us']:.3f} us against 100 us, "
                                       f"then {off_diode['measurements']['end_hold_max']:.5f} V against 0.1 V"})
        # (d) The diode's own reverse voltage against its modelled breakdown, every transient included.
        held, off = diode["diode"], off_diode["diode"]
        peak = max(held["diode_vr_max"], off["diode_vr_max"])
        if peak >= BREAKDOWN_V:
            tripped.append({"criterion": "d", "corner": corner,
                            "finding": f"the diode's reverse voltage reaches {peak:.5f} V against {BREAKDOWN_V} V"})
        terminals[corner] = {
            "vr_hold_v": [held["diode_vr_hold_min"], held["diode_vr_hold_max"]],
            "vr_hold_mean_v": held["diode_vr_hold"], "vr_idle_v": held["diode_vr_idle"],
            "vr_max_v": peak, "vr_min_v": min(held["diode_vr_min"], off["diode_vr_min"]),
            "i_terminal_min_a": min(held["diode_i_min"], off["diode_i_min"]),
            "i_terminal_max_a": max(held["diode_i_peak"], off["diode_i_peak"]),
        }
    return {"verdict": "not compatible" if tripped else "compatible", "decided_by": sorted({row["criterion"] for row in tripped}),
            "tripped": tripped, "change": change, "absolute": absolute, "terminals": terminals, "classes_higher": higher}


def reproducibility(document):
    """The control minus the landed pump's recorded rows: what a rerun of the same deck reproduces."""
    landed, results, out = recorded(), document["results"], {}
    for corner in CORNERS:
        c, r = results[uid_of("control", corner, "load")], landed[f"load-{corner}"]
        out[corner] = {
            **{key + "_v": c["measurements"][key] - r["measurements"][key] for key in LOAD_KEYS},
            "worst_forward_v": c["worst_forward"]["value_v"] - r["worst_forward"]["value_v"],
            "forward_exceedances": c["forward_exceedances"] - r["forward_exceedances"],
            "reverse_exceedances": c["reverse_exceedances"] - r["reverse_exceedances"],
            "discharge_us": results[uid_of("control", corner, "shutdown")]["discharge_to_0p1_us"]
            - landed[f"shutdown-{corner}"]["discharge_to_0p1_us"],
        }
    return out


def baseline(document):
    """What the control already misses, stated apart from the verdict: the floor, the stress, the discharge."""
    results = document["results"]
    floors = {corner: results[uid_of("control", corner, "load")]["measurements"]["hold_min"] - BAND[0]
              for corner in CORNERS}
    low = min(floors, key=floors.get)
    return {"floor_miss_corner": low, "floor_miss_v": -floors[low],
            "in_band_corners": [corner for corner in CORNERS if floors[corner] >= 0 and results[
                uid_of("control", corner, "load")]["measurements"]["hold_max"] <= BAND[1]],
            "forward_exceedances": sum(results[uid_of("control", corner, "load")]["forward_exceedances"]
                                       for corner in CORNERS),
            "reverse_exceedances": sum(results[uid_of("control", corner, "load")]["reverse_exceedances"]
                                       for corner in CORNERS),
            "worst_discharge_us": max(results[uid_of("control", corner, "shutdown")]["discharge_to_0p1_us"]
                                      for corner in CORNERS)}


def verdicts(document):
    """The verdict block the record carries: the control's standing, then each diode's."""
    return {"baseline": baseline(document), "reproducibility": reproducibility(document),
            **{arm: decide(document, arm) for arm in SIZES}}


# --------------------------------------------------------------------- leakage


def leakage_deck(arm, corner, hold_v, idle_v):
    """A DC operating point of the arm's junction alone at `corner`: two copies of the transient's
    card, one biased at the mean of the loaded hold and one at the unloaded level, each with the
    transient's 0 V source in its anode. In the transient the terminal current is the junction
    capacitance charging on every ripple edge, so the leakage is read where nothing moves. The
    operating point also gives the junction's capacitance at the hold."""
    card = " ".join(size(arm)["card"].split()[3:])
    return "\n".join([
        f"* {MODEL} leakage: {arm} at {corner}",
        f'.lib "{compare.FLEET_MODELS}/{MODEL_FILE}" {section(corner)}',
        f".temp {compare.Point(*compare.SENTINELS[corner]).temp}", ".options method=gear maxord=2",
        f"vhold khold 0 {hold_v:.6g}", f"vidle kidle 0 {idle_v:.6g}",
        "vpsub_hold psub_hold 0 0", "vpsub_idle psub_idle 0 0",
        f"dhold psub_hold khold {card}", f"didle psub_idle kidle {card}",
        ".control", "set num_threads=1", "set numdgt=10", "op",
        "let i_hold = i(vpsub_hold)", "print i_hold", "let i_idle = i(vpsub_idle)", "print i_idle",
        "let c_hold = @dhold[cd]", "print c_hold", "quit", ".endc", ".end", "",
    ])


def measure_leakage(document):
    """The junction's reverse leakage at the operating point, at the voltages the transient held it
    at, on this host's pinned models and ngspice."""
    install = compare.verify_pdk(MODEL_SHA)
    env = dict(os.environ, PDK_ROOT=str(install.path.parent))
    out = {arm: {} for arm in SIZES}
    with tempfile.TemporaryDirectory() as tmp:
        for arm in SIZES:
            for corner in CORNERS:
                terminals = document["verdict"][arm]["terminals"][corner]
                deck = leakage_deck(arm, corner, terminals["vr_hold_mean_v"], terminals["vr_idle_v"])
                log = compare.run_spice(deck, Path(tmp), "ngspice", label=f"{arm} {corner} leakage", env=env)
                current = compare.read_measurements(log, {"i_hold", "i_idle", "c_hold"})
                out[arm][corner] = {
                    "deck_sha256": sha256(deck.encode()).hexdigest(), "capacitance_at_hold_f": current["c_hold"],
                    **{f"{level}_v": terminals[f"vr_{name}_v"] for level, name in (("hold", "hold_mean"), ("idle", "idle"))},
                    **{f"{level}_a": current[f"i_{level}"] for level in ("hold", "idle")},
                    **{f"{level}_share_of_load_pct": 100 * current[f"i_{level}"] / LOAD_A for level in ("hold", "idle")},
                }
    return out


# ----------------------------------------------------------------------- records


def environment():
    return {"wire_resistance": "ideal", "wire_capacitance_corner": "nominal", "engine": "ngspice 47",
            "pdk_model_hashes_on_submit_host": MODEL_SHA}


def collect(runs, output):
    """Collect each arm's fleet `runs`, `{arm: [run directories]}`, into `output` once every unit verifies.

    A unit a run does not report as passed is read from a later run of its arm, so a rerun of the
    units a first run lost is collected beside it.
    """
    model = gzip.decompress(routed.NETLIST.read_bytes())
    sha, cases, logs = sha256(model).hexdigest(), {}, {}
    for arm, directories in runs.items():
        if arm not in ARMS:
            raise ValueError(f"unknown arm {arm}")
        for run in directories:
            report = compare.load_deck_report(run)
            if report["backend"] != "batch":
                raise ValueError("a batch fleet report is required")
            for unit in report["units"]:
                uid = unit["id"]
                if not uid.startswith(f"{arm}-") or uid not in CASES:
                    raise ValueError(f"unknown unit {uid}")
                if unit["status"] == "pass":
                    mode, corner = uid.split("-", 2)[1:]
                    raw = routed.read_unit(run, unit, deck(arm, corner, mode).encode(), model, sha)
                    cases[uid] = read(uid, raw)
                    logs[uid] = raw
    if cases.keys() != CASES:
        raise ValueError(f"incomplete cases: {sorted(CASES - cases.keys())}")
    document = {**routed.input_hashes(), **environment(), "diode": diode(),
                "fleet_runs": {arm: len(directories) for arm, directories in runs.items()},
                "routed_record_deck_sha256": recorded_decks(), "results": dict(sorted(cases.items()))}
    document["verdict"] = verdicts(document)
    document["leakage"] = measure_leakage(document)
    routed.publish(output, logs, json.dumps(document, indent=2) + "\n",
                   verify=lambda staged: check(staged, document))


def check(directory=RESULTS, expected=None):
    """Replay the archived logs of `directory` against the GDS, the decks and the logs, then the rule."""
    document = json.loads((directory / "measurements.json").read_text()) if expected is None else expected
    if (any(document.get(k) != v for k, v in {**routed.input_hashes(), **environment()}.items())
            or set(document["results"]) != CASES or document.get("diode") != diode()
            or document.get("routed_record_deck_sha256") != recorded_decks()):
        raise ValueError("recorded inputs or case list differ")
    for uid, row in document["results"].items():
        if read(uid, gzip.decompress((directory / f"{uid}.log.gz").read_bytes())) != row:
            raise ValueError(f"{uid}: archived log, deck or measurements differ")
    if document.get("verdict") != verdicts(document):
        raise ValueError("the recorded verdict differs from the rule's")
    if document.get("leakage") != leakage_expectation(document):
        raise ValueError("the recorded leakage does not match its decks, voltages and shares")
    print(f"Verified {len(CASES)} routed simulations against the GDS, model, decks and logs, and the verdicts "
          "against the rule: " + ", ".join(f"{arm} {document['verdict'][arm]['verdict']}" for arm in SIZES) + ".")


def leakage_expectation(document):
    """What the record's leakage block must state apart from the currents themselves: each deck's hash,
    the voltage it is read at and its share of the load."""
    out = {arm: {} for arm in SIZES}
    for arm in SIZES:
        for corner in CORNERS:
            row = document["leakage"][arm][corner]
            terminals = document["verdict"][arm]["terminals"][corner]
            out[arm][corner] = {
                "deck_sha256": sha256(leakage_deck(arm, corner, terminals["vr_hold_mean_v"], terminals["vr_idle_v"]).encode()).hexdigest(),
                "capacitance_at_hold_f": row["capacitance_at_hold_f"],
                **{f"{level}_v": terminals[name] for level, name in (("hold", "vr_hold_mean_v"), ("idle", "vr_idle_v"))},
                **{f"{level}_share_of_load_pct": 100 * row[f"{level}_a"] / LOAD_A for level in ("hold", "idle")},
                **{f"{level}_a": row[f"{level}_a"] for level in ("hold", "idle")},
            }
    return out


def check_leakage(document):
    """Re-read the leakage on this host's models and refuse a current the record does not carry."""
    again = measure_leakage(document)
    if again != document["leakage"]:
        raise ValueError("the leakage re-read on this host differs from the record's")
    print(f"Re-read the leakage of {len(again) * len(CORNERS)} junctions at the operating point: it is the record's.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    maker = commands.add_parser("render")
    maker.add_argument("directory", type=Path)
    maker.add_argument("--arm", action="append", choices=ARMS, default=[])
    reader = commands.add_parser("collect")
    reader.add_argument("--run", action="append", required=True, metavar="ARM=DIR")
    reader.add_argument("--output", type=Path, default=RESULTS)
    replay = commands.add_parser("check")
    replay.add_argument("directory", type=Path, nargs="?", default=RESULTS)
    judge = commands.add_parser("decide")
    judge.add_argument("directory", type=Path, nargs="?", default=RESULTS)
    meter = commands.add_parser("leakage")
    meter.add_argument("directory", type=Path, nargs="?", default=RESULTS)
    args = parser.parse_args()
    if args.command == "render":
        render(args.directory, args.arm or ARMS)
    elif args.command == "collect":
        runs = {}
        for argument in args.run:
            arm, _, directory = argument.partition("=")
            runs.setdefault(arm, []).append(Path(directory))
        if set(runs) != set(ARMS):
            parser.error(f"collect needs one or more --run ARM=DIR per arm: {', '.join(ARMS)}")
        verify_card()
        collect(runs, args.output)
    elif args.command == "check":
        check(args.directory)
    elif args.command == "leakage":
        check_leakage(json.loads(args.directory.joinpath("measurements.json").read_text()))
    else:
        print(json.dumps(json.loads(args.directory.joinpath("measurements.json").read_text())["verdict"], indent=2))
