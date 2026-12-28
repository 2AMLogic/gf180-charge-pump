"""Nine-corner output and stress screen, and the charged-shutdown cases, of the stage-1 shunt repair macro (issue #271).

The macro is the `repair` circuit of layout/hv/probes/shunt-repair, generated and laid out (README.md).
This bench runs the landed routed bench's own decks on the macro's own extraction: the 24 us load deck
at the five sentinels and the four added 3.63 V corners of spec/0004 D3, and the charged-shutdown deck
at the five sentinels. The circuit carries the macro's 549 foundry device cards and its routed
capacitance matrix with ideal conductors. It covers six terminal pairs per MOSFET, every MIM plate, both
PNP polarities and every raised well.

HV5 reports the load line beside it: the same load deck with 0.1, 0.5 and 1.0 mA in place of the 250 uA
the nine-corner screen holds, at the five sentinels HV5 names. The added corners join it once spec/0004 D3
is ratified. Their twelve cases are a set of their own, `added-loads`, and have run nowhere: it renders on
request and publishes a record only when every case binds.

The fast-hot corner alone, `load-ff_125c`, is also a set of its own, `fast-hot`: a corner the macro before
the repair misses, and the one the operator's ruling asks for. A single unit may run on the submitting host, so this set takes a
`klt sim --backend local` run and records that it did. Its deck and circuit are the nine-corner screen's.

The records here were measured on the stream before issue #374 moved `vout` to the west edge, which stays in
`layout/hv/probes/north-vout`; the landed stream differs from it in the metal of two ports alone.

Three sets answer the light load of issue #367 (part of #366), on the same circuit and decks. `light` holds
10 uA, the OTP limiter's current, and no external load at the nine corners, replacing the 250 uA source alone.
`shunt` is the same deck on a metered circuit: a zero-volt source in each shunt's return, the output shunt
(`shunt2`) and the stage-1 shunt (`shunt1`), with the external load swept over 0-10 uA at `low_line` and
`nominal`. `long-hold` holds 10 uA from 10 us to 40 us at `low_line`, the corner with the lowest hold at 250 uA, and at
`nominal`, and reads each 6 us window: the drift between successive windows of a longer settled run. `nominal-light`
is the two light loads at `nominal` alone; it and the long hold ran as single units on the submitting host, as
`fast-hot` did. At 10 uA and at no external load the lowest hold of the `light` record is at `ff`, 125 C, not at
`low_line`.

`render` writes the fleet request; `collect` binds one or more fleet runs to the GDS, the circuit, the decks
and the logs; `check` replays the record against them. `--set loads` selects the HV5 cases and `loads/`,
`--set added-loads` their twelve at the four added corners and `added-loads/`, and `--set fast-hot` the single
corner and `fast-hot/`; the default is the nine-corner screen and `corners/`. `report` prints a set's record
as the README's rows.
"""

import argparse
import gzip
import importlib.util
import json
import math
import re
import sys
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
HV = HERE.parents[1]

_SPEC = importlib.util.spec_from_file_location("screen_corners_bench", HERE.parents[1] / "probes" / "screen-corners" / "bench.py")
screen = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = screen
_SPEC.loader.exec_module(screen)

routed, compare = screen.routed, screen.compare

#: The stream the macro's routed capacitance was extracted from, that circuit and the netlist the stream was
#: generated from. The stream is the one before issue #374 moved `vout` to the west edge, frozen in probes/north-vout:
#: the archived runs were simulated against it and were not repeated on the landed one.
STREAM = HV / "probes/north-vout/charge_pump_hv.gds"
CIRCUIT = HV / "capacitance.spice.gz"
NETLIST = HV / "probes/shunt-repair/repair.spice"
RESULTS = HERE / "corners"
#: Foundry MOS, MIM and PNP cards the circuit must carry: the former macro's 267, 40 diode fingers, 48 inverter copies
#: and 8 PMOS switch fingers added, 2 MIM units dropped.
INVENTORY = (363, 149, 10)
#: The nine corners spec/0004 D3 screens, and the five sentinels its HV4 and HV8 keep.
SCREENED = screen.SCREENED
SENTINELS = tuple(compare.SENTINELS)
ADDED = tuple(routed.ADDED)
CASES = ({f"load-{corner}" for corner in SCREENED}
         | {f"shutdown-{corner}" for corner in SENTINELS})
#: HV5's load points beside the 250 uA the screen holds, by the tag of their unit ids.
HV5_LOADS = {"i0p1": "100u", "i0p5": "500u", "i1": "1000u"}
LOAD_CASES = {f"{tag}-{corner}" for tag in HV5_LOADS for corner in SENTINELS}
ADDED_LOAD_CASES = {f"{tag}-{corner}" for tag in HV5_LOADS for corner in ADDED}
#: The light loads of issue #367, by the tag of their unit ids: 10 uA, the OTP limiter's current, and no
#: external load, the array before breakdown.
LIGHT_LOADS = {"i10u": "10u", "i0": "0"}
LIGHT_CASES = {f"{tag}-{corner}" for tag in LIGHT_LOADS for corner in SCREENED}
#: The light loads at `nominal` alone, a set of its own for a host whose fleet has no capacity, as `fast-hot` is.
NOMINAL_LIGHT_CASES = {f"{tag}-nominal" for tag in LIGHT_LOADS}
#: The external load swept over 0-10 uA on the metered circuit, which stands in for the array's leakage building
#: up, at the corner with the lowest hold at 250 uA and at the typical one.
SHUNT_LOADS = {"s0": "0", "s2p5u": "2.5u", "s5u": "5u", "s7p5u": "7.5u", "s10u": "10u"}
SHUNT_CORNERS = ("low_line", "nominal")
SHUNT_CASES = {f"{tag}-{corner}" for tag in SHUNT_LOADS for corner in SHUNT_CORNERS}
#: The longer settled run: 10 uA held from 10 us to `LONG_STOP_S`, read over successive `LONG_WINDOW_S` windows,
#: at the corner with the lowest hold at 250 uA, where no shunt conducts at 10 uA, and at `nominal`, where the
#: output sits at the output shunt's knee. The fleet's whole-job ceiling stays at 3600 s, and the longest 24 us
#: deck took 1386 s there, so 40 us is the longer run that fits it.
LONG_CORNERS = ("low_line", "nominal")
LONG_CASES = {f"long-{corner}" for corner in LONG_CORNERS}
LONG_LOAD = "10u"
LONG_STOP_S = 40e-6
LONG_WINDOW_S = 6e-6
LONG_WINDOWS = tuple((10e-6 + i * LONG_WINDOW_S, 16e-6 + i * LONG_WINDOW_S) for i in range(5))
#: The slow nodes each window reads beside the output: the reference, the regulator's output and the two taps.
LONG_NODES = {"ref": "xdut.ref", "vr": "xdut.vr", "v1": "xdut.v1", "v2": "xdut.v2"}
#: The routed bench's load source: 250 uA from 10 to 20 us with 1 ns edges.
SIZING_SOURCE = "iload out 0 pwl(0 0 10u 0 10.001u 250u 20u 250u 20.001u 0)"
#: Every load a unit id's tag names: HV5's, the light loads and the shunt sweep.
LOADS = {**HV5_LOADS, **LIGHT_LOADS, **SHUNT_LOADS}
#: Zero-volt sources of the metered circuit, by the shunt they meter: a pattern over its return cards, its
#: replacement, how many cards match and the source that closes the return. The output shunt's four fingers
#: return through `xsh2_cs`; the stage-1 shunt's forty clamp fingers return through forty diode fingers, which
#: the meter moves onto `xsh1_ret`.
AMMETERS = {
    "shunt2": (r"^(XM\d+ xsh2_cas xsh2_gate) vss vss nfet_10v0_asym", r"\1 xsh2_cs vss nfet_10v0_asym", 4,
               "VSH2 xsh2_cs vss 0"),
    "shunt1": (r"^(XM\d+ xsh1_cs xsh1_cs) vss vss nfet_06v0", r"\1 xsh1_ret vss nfet_06v0", 40,
               "VSH1 xsh1_ret vss 0"),
}
#: The currents the metered decks save, as ngspice names them under `xdut`: each shunt over the settled 18-20 us
#: (`_avg`) and the whole 10-20 us hold (`_min`, `_max`), and the input current over the settled window, stated
#: as VIN delivers it.
CURRENTS = {"shunt1": "i(v.xdut.vsh1)", "shunt2": "i(v.xdut.vsh2)", "input": "i(vinput)"}
SHUNT_KEYS = ("shunt1_avg", "shunt1_min", "shunt1_max", "shunt2_avg", "shunt2_min", "shunt2_max", "input_a")
#: The sets on the metered circuit.
METERED_SETS = {"shunt", "long-hold"}
#: Each record's cases and directory.
SETS = {"corners": (CASES, RESULTS), "loads": (LOAD_CASES, HERE / "loads"),
        "added-loads": (ADDED_LOAD_CASES, HERE / "added-loads"),
        "fast-hot": ({"load-ff_125c"}, HERE / "fast-hot"),
        "light": (LIGHT_CASES, HERE / "light"), "shunt": (SHUNT_CASES, HERE / "shunt"),
        "long-hold": (LONG_CASES, HERE / "long-hold"),
        "nominal-light": (NOMINAL_LIGHT_CASES, HERE / "nominal-light")}
#: The sets whose runs came from the submitting host; every other set takes batch fleet reports only.
LOCAL_SETS = {"fast-hot", "nominal-light", "long-hold"}
#: One job of eight decks at a time: a set needs one 16 vCPU instance, not one per deck. `max_workers` is explicit
#: because a job without it ran about two decks at a time and hit the job limit. Two rounds of the longest deck
#: seen on the fleet (1386 s) fit that limit.
FLEET = {"timeout_s": 3600, "job_timeout_s": 3600, "max_concurrent_jobs": 1, "max_units_per_job": 15,
         "max_workers": 8, "interrupted_grace_s": 180}
MODEL_SHA = compare.ALL_MODEL_SHA
#: The light set's eighteen decks as three jobs of six and the shunt set's ten as two of five: every deck of
#: either runs in one round, inside the same limit, and the fewest instances run at once.
FLEETS = {"light": {**FLEET, "max_workers": 6, "max_units_per_job": 6, "max_concurrent_jobs": 3},
          "shunt": {**FLEET, "max_workers": 5, "max_units_per_job": 5, "max_concurrent_jobs": 2}}
#: The cards of the resistors, the MIM units and the routed capacitors, for the time constants of the passive nodes.
RESISTOR = re.compile(r"^XR\d+ (\S+) (\S+) \S+ ppolyf_u_1k(?:_6p0)? r_length=(\S+)U", re.MULTILINE)
MIM = re.compile(r"^XC\d+ (\S+) (\S+) cap_mim_\S+ c_length=(\S+)u c_width=(\S+)u", re.MULTILINE)
ROUTE_CAP = re.compile(r"^Croute\d+ (\S+) (\S+) (\S+)$", re.MULTILINE)
PORTS = re.compile(r"(?m)^\.subckt charge_pump_hv (.+)$")
#: The MIM model's capacitance per area and per edge at the typical corner (sm141064_mim.ngspice), and the sheet
#: resistance of both 1k poly resistors (sm141064.ngspice), in SI units.
MIM_AREA_F_PER_M2 = 1.99e-3
MIM_EDGE_F_PER_M = 2.383e-10
POLY_SHEET_OHMS = 1000.0


def circuit_text():
    return gzip.decompress(CIRCUIT.read_bytes())


def metered_text():
    """The macro's routed circuit with a zero-volt source in each shunt's return, as bytes."""
    text = circuit_text().decode()
    for pattern, repl, count, _ in AMMETERS.values():
        text, hits = re.subn(pattern, repl, text, flags=re.MULTILINE)
        if hits != count:
            raise ValueError(f"the routed circuit does not carry the expected {count} shunt cards: {hits}")
    body, ends = text.rstrip("\n").rsplit("\n", 1)
    if ends != ".ends charge_pump_hv":
        raise ValueError("the routed circuit does not end in its top-level .ends")
    return ("\n".join([body, *(source for *_, source in AMMETERS.values()), ends]) + "\n").encode()


def metered(uid):
    """Whether case `uid` runs on the metered circuit: a shunt sweep case, or the long hold."""
    return uid.split("-", 1)[0] in SHUNT_LOADS or uid.split("-", 1)[0] == "long"


def circuit(name="corners"):
    """The circuit set `name` renders: the macro's routed circuit, metered where the set reads a shunt current."""
    return metered_text() if name in METERED_SETS else circuit_text()


def pairs():
    """The routed bench's screened terminal pairs of the macro's routed-capacitance circuit."""
    return routed.circuit_pairs(circuit_text().decode(), INVENTORY)


def metered_pairs():
    """The same pairs of the metered circuit, whose two return nodes join them."""
    return routed.circuit_pairs(metered_text().decode(), INVENTORY)


def point(corner):
    return screen.point(corner)


def case(uid):
    """The routed bench's mode, the corner and the load of case `uid`; the load is None for the sizing load."""
    tag, corner = uid.split("-", 1)
    if tag in LOADS:
        return "load", corner, LOADS[tag]
    return tag, corner, None


def shunt_measures():
    """The `meas` lines of the shunt sweep: each shunt's average over the settled 18-20 us and its extrema over
    the whole 10-20 us hold, and the input current over the settled window."""
    return [f"meas tran {shunt}_{kind} {op} {CURRENTS[shunt]} from={lo} to={hi}"
            for shunt in ("shunt1", "shunt2")
            for kind, op, lo, hi in (("avg", "AVG", "18u", "20u"), ("min", "MIN", "10u", "20u"),
                                     ("max", "MAX", "10u", "20u"))] + [
        f"meas tran input_a AVG {CURRENTS['input']} from=18u to=20u"]


def meter(text, measures):
    """Add the meters' currents to a load deck's `save` line, and its `meas` lines after the transient."""
    lines = text.split("\n")
    save = [i for i, line in enumerate(lines) if line.startswith("save ")]
    tran = [i for i, line in enumerate(lines) if line.startswith("tran ")]
    if len(save) != 1 or len(tran) != 1:
        raise ValueError("the load deck does not carry one save line and one tran line")
    lines[save[0]] += " " + " ".join(CURRENTS.values())
    lines[tran[0] + 1:tran[0] + 1] = measures
    return "\n".join(lines)


#: The figures each long-hold window reads, by the name the record keeps them under.
LONG_READINGS = {"min": "min_v", "max": "max_v", "avg": "avg_v", "input_a": "input_a", "shunt1": "shunt1_a",
                 "shunt2": "shunt2_a", **{key: f"{key}_v" for key in LONG_NODES}}


def long_measures():
    """The `meas` lines of each long-hold window."""
    lines = []
    for i, (lo, hi) in enumerate(LONG_WINDOWS):
        window = f"from={lo * 1e6:g}u to={hi * 1e6:g}u"
        lines += [f"meas tran w{i}_min MIN v(out) {window}", f"meas tran w{i}_max MAX v(out) {window}",
                  f"meas tran w{i}_avg AVG v(out) {window}",
                  f"meas tran w{i}_input_a AVG {CURRENTS['input']} {window}",
                  *(f"meas tran w{i}_{shunt} AVG {CURRENTS[shunt]} {window}" for shunt in ("shunt1", "shunt2")),
                  *(f"meas tran w{i}_{key} AVG v({node}) {window}" for key, node in LONG_NODES.items())]
    return lines


def long_deck(corner):
    """The long-hold deck: the routed load deck's start-up on the metered circuit, 10 uA from 10 us to
    `LONG_STOP_S` and no release, reading each window and every screened pair over the whole transient."""
    screened = metered_pairs()
    target = point(corner)
    return "\n".join([
        *compare.header(target, "long"), '.include "charge_pump_hv.spice"', routed.DUT,
        f"vinput vdd 0 {target.vin:g}", f"ven en 0 pwl(0 0 100n 0 102n {target.vin:g})",
        f"iload out 0 pwl(0 0 10u 0 10.001u {LONG_LOAD})",
        ".control", "set num_threads=1", "set numdgt=10",
        "save " + " ".join(sorted({f"v({n})" for p in screened.pairs for n in p if n != "0"}
                                  | {f"v({n})" for n in LONG_NODES.values()} | set(CURRENTS.values()))),
        f"tran 0.2n {LONG_STOP_S * 1e6:g}u 0 0.2n",
        f"meas tran all_max MAX v(out) from=0 to={LONG_STOP_S * 1e6:g}u",
        *long_measures(), *screened.lines, "let end_time=vecmax(time)", "print end_time", "quit", ".endc", ".end", ""])


def deck(uid):
    """The routed bench's own load or charged-shutdown deck of case `uid` on the macro's routed circuit.

    An HV5 case or a light case replaces the load source's current and names its load in the title ngspice
    echoes, so its log cannot be read as another load's. A shunt case is the light deck on the metered circuit,
    which screens that circuit's own pairs: the meters' currents saved and measured beside them. The long-hold
    case is the routed load deck's start-up with the load held on.
    """
    mode, corner, load = case(uid)
    if mode == "long":
        return long_deck(corner)
    tag = uid.split("-", 1)[0]
    text = routed.deck(corner, mode, point=point(corner), pairs=metered_pairs() if tag in SHUNT_LOADS else pairs())
    if load is None:
        return text
    if text.count(SIZING_SOURCE) != 1:
        raise ValueError("the routed load deck does not carry the 250 uA source once")
    title, body = text.replace(SIZING_SOURCE, SIZING_SOURCE.replace("250u", load)).split("\n", 1)
    if tag in SHUNT_LOADS:
        return meter(f"{title} | shunt sweep {load}A\n{body}", shunt_measures())
    return f"{title} | {'hv5' if tag in HV5_LOADS else 'light'} load {load}A\n{body}"


def stress_of(screened, values):
    """The routed bench's load-mode scoring of one log's screened extrema, which `compare.stress` removes from
    `values`: the forward and reverse counts against the existing bounds, and the worst forward excursion."""
    stresses = compare.stress(screened, values)
    forward = [e for e in stresses["exceedances"] if e["metric"] in compare.FORWARD_METRICS]
    reverse = [e for e in stresses["exceedances"] if e["metric"] not in compare.FORWARD_METRICS]
    return {"forward_exceedances": len(forward), "reverse_exceedances": len(reverse),
            "reverse_failures": reverse, "worst_forward": max(forward, key=lambda e: e["value_v"], default=None)}


def read_shunt(log):
    """The meters' readings of one log; the input current is stated as VIN delivers it, the negative of ngspice's."""
    values = compare.read_measurements(log, SHUNT_KEYS)
    return {key: (-values[key] if key == "input_a" else values[key]) for key in SHUNT_KEYS}


def read_long(log):
    """The long-hold reading of one log: each window's figures and the stress screen over the whole transient,
    start-up included. The transient must have run to its end."""
    values = compare.read_measurements(log, {"end_time", "all_max", *long_keys(), *metered_pairs().keys})
    if not math.isclose(values["end_time"], LONG_STOP_S, rel_tol=0, abs_tol=1e-14):
        raise ValueError(f"incomplete transient: end_time {values['end_time']}")
    windows = [{"from_s": lo, "to_s": hi,
                **{kept: values.pop(f"w{i}_{key}") * (-1 if key == "input_a" else 1)
                   for key, kept in LONG_READINGS.items()}}
               for i, (lo, hi) in enumerate(LONG_WINDOWS)]
    return {"measurements": {"all_max": values.pop("all_max"), "windows": windows},
            **stress_of(metered_pairs(), values)}


def long_keys():
    """The measurement keys of the long-hold deck's windows."""
    return {f"w{i}_{key}" for i in range(len(LONG_WINDOWS)) for key in LONG_READINGS}


def slowest_rc():
    """The time constants the circuit's cards determine, largest first: (seconds, node).

    They belong to the midpoints of the split MIM capacitors, the nodes that no MOSFET or PNP terminal and no
    port reads, so that no transistor or source sets their impedance: each sits between two resistors. A node's
    capacitance is the sum of the MIM units and routed capacitors on it at the typical corner; the MOSFET
    junction and gate capacitances are inside the models and not in it. Its resistance is the one the resistor
    network shows it with every other node taken as driven. Each MIM model's leakage resistor is left out; it
    could only shorten a time constant, so these are on the long side.
    """
    text = circuit_text().decode()
    units = [(a, b, MIM_AREA_F_PER_M2 * float(length) * 1e-6 * float(width) * 1e-6
              + MIM_EDGE_F_PER_M * 2 * (float(length) + float(width)) * 1e-6)
             for a, b, length, width in MIM.findall(text)]
    caps = {}
    for a, b, value in units + [(a, b, float(value)) for a, b, value in ROUTE_CAP.findall(text)]:
        caps[a] = caps.get(a, 0.0) + value
        caps[b] = caps.get(b, 0.0) + value
    resistors = [(a, b, POLY_SHEET_OHMS * float(length)) for a, b, length in RESISTOR.findall(text)]
    screened = pairs()
    # The inventory names the subcircuit's nets under `xdut` and its ground `0`; the cards name them locally.
    def local(nets):
        return {"vss" if n == "0" else n.removeprefix("xdut.") for n in nets}

    driven = set().union(*(local(nets) for _, nets in screened.devices.values()))
    driven |= set().union(*(local(nets) for nets in screened.bipolar.values())) | set(PORTS.search(text).group(1).split())
    passive = sorted({n for a, b, _ in units for n in (a, b)} - driven)
    conductance = [[0.0] * len(passive) for _ in passive]
    for a, b, resistance in resistors:
        ends = [passive.index(n) for n in (a, b) if n in passive]
        for i in ends:
            conductance[i][i] += 1 / resistance
        if len(ends) == 2:
            conductance[ends[0]][ends[1]] -= 1 / resistance
            conductance[ends[1]][ends[0]] -= 1 / resistance
    inverse = _inverse(conductance)
    return sorted(((inverse[i][i] * caps.get(passive[i], 0.0), passive[i]) for i in range(len(passive))),
                  reverse=True)


def _inverse(matrix):
    """The inverse of a square matrix by Gauss-Jordan elimination."""
    n = len(matrix)
    work = [row + [float(i == j) for j in range(n)] for i, row in enumerate(matrix)]
    for i in range(n):
        pivot = next(k for k in range(i, n) if work[k][i] != 0)
        work[i], work[pivot] = work[pivot], work[i]
        work[i] = [value / work[i][i] for value in work[i]]
        for k in range(n):
            if k != i:
                work[k] = [value - work[k][i] * pivot_value for value, pivot_value in zip(work[k], work[i])]
    return [row[n:] for row in work]


def input_hashes(name="corners"):
    """The stream and routed circuit the archived runs were simulated against, bound to the record of that stream;
    a metered set also names the circuit its runs read."""
    record = json.loads(STREAM.with_name("record.json").read_text())
    gds_sha = sha256(STREAM.read_bytes()).hexdigest()
    if record["gds_sha256"] != gds_sha or record["netlist_sha256"] != sha256(NETLIST.read_bytes()).hexdigest():
        raise ValueError("stream or source netlist differs from the record")
    hashes = {"gds_sha256": gds_sha, "device_and_capacitance_netlist_sha256": sha256(circuit_text()).hexdigest()}
    if name in METERED_SETS:
        hashes["metered_device_and_capacitance_netlist_sha256"] = sha256(metered_text()).hexdigest()
    return hashes


def environment(name="corners"):
    """The engine, conductor and model settings of set `name`; a set run on the submitting host says so, and the
    sets of issue #367 name their loads."""
    extra = {}
    if name in ("light", "shunt", "nominal-light"):
        extra["loads"] = SHUNT_LOADS if name == "shunt" else LIGHT_LOADS
    if name == "long-hold":
        extra["long_hold"] = {"corners": list(LONG_CORNERS), "load": LONG_LOAD, "stop_s": LONG_STOP_S,
                              "window_s": LONG_WINDOW_S}
    host = {"backend": "local"} if name in LOCAL_SETS else {}
    return {**host, **extra, "wire_resistance": "ideal", "wire_capacitance_corner": "nominal", "engine": "ngspice 47",
            "pdk_model_hashes_on_submit_host": MODEL_SHA,
            "corners": {corner: list(values) for corner, values in SCREENED.items()}}


def render(destination, name="corners"):
    """Write `destination/request.json`: the cases of set `name` on the macro's routed circuit."""
    destination = Path(destination)
    (destination / "decks").mkdir(parents=True, exist_ok=True)
    (destination / "decks/charge_pump_hv.spice").write_bytes(circuit(name))
    entries = [{"id": uid, "text": deck(uid), "inputs": [], "outputs": [], "timeout_s": FLEET["timeout_s"]}
               for uid in sorted(SETS[name][0])]
    compare.render_deck_request(destination, entries, model_sha=MODEL_SHA, **FLEETS.get(name, FLEET))


def score(uid, raw):
    """The routed bench's reading of one log, with the hashes of its deck and circuit; a shunt sweep case adds the
    meters' readings, and the long hold reads its windows."""
    mode, corner, _ = case(uid)
    if mode == "long":
        result = read_long(raw.decode())
    else:
        result = routed.read_case(corner, mode, raw.decode(), pairs=metered_pairs() if metered(uid) else pairs())
        if uid.split("-", 1)[0] in SHUNT_LOADS:
            result["currents"] = read_shunt(raw.decode())
    return {**result, "deck_sha256": sha256(deck(uid).encode()).hexdigest(), "log_sha256": sha256(raw).hexdigest()}


def read_run(run, cases=CASES, backend="batch"):
    """Yield the unit id and raw log for each passed unit of the `backend` run `run`, bound to its deck and circuit."""
    for unit in routed.read_report(run, cases, backend):
        model = metered_text() if metered(unit["id"]) else circuit_text()
        yield unit["id"], routed.read_unit(run, unit, deck(unit["id"]).encode(), model, sha256(model).hexdigest())


def collect(runs, output, name="corners"):
    """Collect the `runs` of set `name` into `output`, after every deck binding and measurement verifies.

    A later run retries what an earlier one could not place. A case two runs both passed is refused rather than
    chosen between.
    """
    cases, _ = SETS[name]
    logs = {}
    for run in runs:
        for uid, raw in read_run(run, cases, "local" if name in LOCAL_SETS else "batch"):
            if uid in logs:
                raise ValueError(f"{uid}: passed in more than one run")
            logs[uid] = raw
    if logs.keys() != cases:
        raise ValueError(f"incomplete cases: {sorted(cases - logs.keys())}")
    document = {**input_hashes(name), **environment(name),
                "results": {uid: score(uid, raw) for uid, raw in sorted(logs.items())}}
    routed.publish(output, logs, json.dumps(document, indent=2) + "\n",
                   verify=lambda staged: check(staged, name=name))


def check(directory=None, name="corners"):
    """Replay the archived logs of set `name` in `directory` against the GDS, the circuit, the decks and the logs."""
    cases, home = SETS[name]
    directory = home if directory is None else directory
    if not (directory / "measurements.json").is_file():
        raise ValueError(f"no recorded run in {directory}: `collect` publishes one only when all {len(cases)} cases bind")
    document = json.loads((directory / "measurements.json").read_text())
    if (any(document.get(k) != v for k, v in {**input_hashes(name), **environment(name)}.items())
            or document["engine"] != "ngspice 47" or set(document["results"]) != cases):
        raise ValueError("recorded inputs or case list differ")
    for uid, recorded in document["results"].items():
        raw = gzip.decompress((directory / f"{uid}.log.gz").read_bytes())
        # ngspice echoes the deck's title in lower case; it names the corner and, for a load case, the load.
        header = b"Circuit: " + deck(uid).partition("\n")[0].lower().encode()
        if re.findall(rb"^Circuit:[^\r\n]*", raw, re.MULTILINE) != [header]:
            raise ValueError(f"{uid}: expected log title {header.decode()!r}")
        if score(uid, raw) != recorded:
            raise ValueError(f"{uid}: archived log, deck or measurements differ")
    print(f"Verified {len(cases)} routed simulations against the GDS, model, decks and logs.")


# The sets `report` has a table for.
REPORTED = ("light", "nominal-light", "shunt", "long-hold")
#: How the READMEs spell the four added corners in the light tables, by the ids the record keys them under.
ADDED_LABELS = {"ff_25c": ("ff", "25 °C"), "ff_125c": ("ff", "125 °C"), "fs_m40c": ("fs", "−40 °C"),
                "sf_m40c": ("sf", "−40 °C")}


def spelled(corner):
    """The corner as the READMEs' tables name it: a sentinel by its id, an added one by process and temperature."""
    if corner in ADDED_LABELS:
        process, temperature = ADDED_LABELS[corner]
        return f"`{process}`, {temperature}"
    return f"`{corner}`"


def report(directory=None, name="light"):
    """Replay the record of set `name` in `directory`, then print it as the README's rows."""
    if name not in REPORTED:
        raise ValueError(f"no report table for set {name!r}; `report` formats {', '.join(REPORTED)}")
    cases, home = SETS[name]
    directory = home if directory is None else directory
    check(directory, name=name)
    document = json.loads((directory / "measurements.json").read_text())
    rows = document["results"]
    if name in ("light", "nominal-light"):
        for tag, load in LIGHT_LOADS.items():
            if f"{tag}-nominal" not in rows:
                continue
            print(f"\n{load.rstrip('u')} µA external load, on from 10 to 20 us:")
            print("| Corner | Hold, 10–20 µs (V) | Settled, 18–20 µs (V) | Ripple (mV) | Maximum anywhere (V) | Reverse exceedances | Forward, worst (V) |")
            for corner in SCREENED:
                if f"{tag}-{corner}" not in rows:
                    continue
                row = rows[f"{tag}-{corner}"]
                m, worst = row["measurements"], row["worst_forward"]
                print(f"| {spelled(corner)} | {m['hold_min']:.5f}–{m['hold_max']:.5f} | {m['settled_min']:.5f}–{m['settled_max']:.5f} | "
                      f"{1e3 * (m['settled_max'] - m['settled_min']):.2f} | {m['all_max']:.5f} | "
                      f"{row['reverse_exceedances']} | {worst['value_v']:.5f} on `{worst['instance']}` |")
    elif name == "shunt":
        print("\n| Corner | Load (µA) | Settled, 18–20 µs (V) | Stage-1 shunt, settled (µA) | Output shunt, settled (µA) | VIN current, settled (mA) |")
        for corner in SHUNT_CORNERS:
            for tag, load in SHUNT_LOADS.items():
                row = rows[f"{tag}-{corner}"]
                m, c = row["measurements"], row["currents"]
                print(f"| `{corner}` | {float(load.rstrip('u')):g} | {m['settled_min']:.5f}–{m['settled_max']:.5f} | "
                      f"{1e6 * c['shunt1_avg']:.3f} | {1e6 * c['shunt2_avg']:.3f} | {1e3 * c['input_a']:.4f} |")
    elif name == "long-hold":
        print("\n| Corner | Window (µs) | VOUT min–max (V) | VOUT average (V) | Drift from the prior window (µV) | ref (V) | vr (V) "
              "| v1 (V) | v2 (V) | Stage-1 shunt (µA) | Output shunt (µA) | VIN current (mA) |")
        for uid in sorted(cases):
            if uid not in rows:
                continue
            row = rows[uid]
            corner = uid.split("-", 1)[1]
            for n, w in enumerate(row["measurements"]["windows"]):
                drift = "" if n == 0 else f"{1e6 * (w['avg_v'] - row['measurements']['windows'][n - 1]['avg_v']):+.1f}"
                print(f"| `{corner}` | {w['from_s'] * 1e6:g}–{w['to_s'] * 1e6:g} | {w['min_v']:.5f}–{w['max_v']:.5f} | "
                      f"{w['avg_v']:.7f} | {drift} | {w['ref_v']:.6f} | {w['vr_v']:.6f} | {w['v1_v']:.6f} | {w['v2_v']:.6f} | "
                      f"{1e6 * w['shunt1_a']:.3f} | {1e6 * w['shunt2_a']:.3f} | {1e3 * w['input_a']:.4f} |")
        print("\n| Corner | Maximum VOUT anywhere, 0–40 µs (V) | Reverse exceedances | Forward exceedances, worst |")
        print("| --- | ---: | ---: | ---: |")
        for uid in sorted(cases):
            if uid not in rows:
                continue
            row = rows[uid]
            print(f"| `{uid.split('-', 1)[1]}` | {row['measurements']['all_max']:.5f} V | {row['reverse_exceedances']} | "
                  f"{row['forward_exceedances']}, {row['worst_forward']['value_v']:.5f} V on "
                  f"`{row['worst_forward']['instance']}` |")
        print("\nTime constants the cards determine (s, node):")
        for tau, node in slowest_rc():
            print(f"  {tau:.3e} {node}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    maker = commands.add_parser("render")
    maker.add_argument("directory", type=Path)
    collector = commands.add_parser("collect")
    collector.add_argument("runs", type=Path, nargs="+")
    collector.add_argument("--output", type=Path, required=True)
    replay = commands.add_parser("check")
    replay.add_argument("directory", type=Path, nargs="?")
    printer = commands.add_parser("report", help="replay a record and print it as the README's rows")
    printer.add_argument("directory", type=Path, nargs="?")
    for command in (maker, collector, replay):
        command.add_argument("--set", dest="name", choices=sorted(SETS), default="corners")
    printer.add_argument("--set", dest="name", choices=REPORTED, default="light")
    args = parser.parse_args()
    if args.command == "render":
        render(args.directory, args.name)
    elif args.command == "check":
        check(args.directory, name=args.name)
    elif args.command == "report":
        report(args.directory, args.name)
    else:
        collect(args.runs, args.output, args.name)
