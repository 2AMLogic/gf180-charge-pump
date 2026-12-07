"""Local start-up and load probes of the stage-1 shunt repair (issue #271).

The bench edits the landed routed circuit, keeping its nominal capacitance matrix and ideal
conductors. Each circuit is a named set of edits:

- `diode`: a diode-connected `nfet_06v0`, the clamp finger's own geometry, under each of the 40
  stage-1 clamp fingers (`../shunt-knee`).
- `drive`: inverter copies added per polarity of each output clock driver (`../shunt-drive`): 4 is
  sixteen per clock, 12 is twenty-four.
- `p6`: the stage-1 PMOS switches at `p6` times their landed width, as more fingers of the landed
  geometry (2 is four fingers per switch, 3 is six).
- `comp`: the stage-1 amplifier's compensation units dropped from gate to tap (2 is both).
- `odiv`: the top of the output shunt's divider at `odiv` squares instead of 30, so the divider is
  `odiv + 30`:10 squares (32 is 62:10, 7.2 x ref).

Each deck saves the nodes of every terminal pair and reports extrema over its entire transient.
"""

import argparse
import gzip
import hashlib
import importlib.util
import json
import math
import os
import re
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent

_SPEC = importlib.util.spec_from_file_location("shunt_knee_bench", HERE.parent / "shunt-knee" / "bench.py")
knee = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = knee
_SPEC.loader.exec_module(knee)

compare, routed, screen = knee.compare, knee.routed, knee.screen
MODEL_SHA = knee.MODEL_SHA
RESULTS = HERE / "probes"
NGSPICE = "ngspice-47"
LANDED = knee.LANDED

NODES = ("out", "xdut.v1", "xdut.v2", "xdut.c1a", "xdut.c1b", "xdut.clka", "xdut.vr", "xdut.ref",
         "xdut.xsh1_gate", "xdut.xsh1_fb", "xdut.xsh1_cs", "xdut.xsh1_xerr_s", "xdut.xsh1_xerr_m", "en",
         "xdut.xref_gate", "xdut.xdrv_pg", "xdut.xsh2_gate", "xdut.xsh2_cas", "xdut.xosc_r0")
QUOTED = {"stage1_plate_peak_v": (("xdut.c1a", "0"), ("xdut.c1b", "0")), "tap_peak_v": (("xdut.v1", "0"),)}
#: The output clock driver's cards in the landed circuit: both inverters, both polarities, twelve copies each.
DRIVER = {("vr", "xosc_a1", "clka"), ("vss", "xosc_a1", "clka"), ("vr", "xosc_b1", "clkb"), ("vss", "xosc_b1", "clkb")}
TIMELINES = {"load": (4e-6, 2e-6), "start": (0.7e-6, None)}

CLAMP = re.compile(r"^(XM\d+ v1 xsh1_gate) vss vss nfet_06v0 (?P<geometry>L=\S+ W=\S+ AS=\S+ AD=\S+ PS=\S+ PD=\S+)$", re.M)
P6 = re.compile(r"^XM\d+ c1[ab] c1[ba] v1 v1 pfet_06v0 (?P<geometry>L=\S+ W=\S+ AS=\S+ AD=\S+ PS=\S+ PD=\S+)$", re.M)
COMP = re.compile(r"^XC\d+ xsh1_gate v1 cap_mim_2f0_m4m5_noshield c_length=40u c_width=40u$", re.M)
OUTPUT_TOP = "XR294 vout xsh2_xhi_m vss ppolyf_u_1k_6p0 r_length=30U r_width=1U"

#: The recorded circuits: name -> edits.
EDITS = {
    "landed": {},
    "diode_drive16": {"diode": True, "drive": 4},
    "diode_drive16_p6x2": {"diode": True, "drive": 4, "p6": 2},
    "diode_drive16_fast": {"diode": True, "drive": 4, "p6": 2, "comp": 2},
    "candidate": {"diode": True, "drive": 12, "p6": 3, "comp": 2},
    "repair": {"diode": True, "drive": 12, "p6": 3, "comp": 2, "odiv": 32},
}
CIRCUITS = tuple(EDITS)
#: The circuits the fleet ran the 24 us deck on, and where their records live.
FLEET_RECORDS = {"candidate": "results-candidate", "repair": "results"}


def _add_drive(lines, extra):
    if lines[-1] != ".ends charge_pump_hv":
        raise ValueError("landed circuit does not end in its top-level .ends")
    groups = {pins: [] for pins in DRIVER}
    for line in lines:
        fields = line.split()
        pins = tuple(fields[1:4])
        if fields and fields[0].startswith("XM") and pins in groups:
            groups[pins].append(fields)
    added = []
    for pins, cards in sorted(groups.items()):
        if len(cards) != 12:
            raise ValueError(f"expected 12 clock driver cards for {pins}, found {len(cards)}")
        for fields in cards[:extra]:
            added.append(" ".join([f"Xdrive{len(added)}", *fields[1:]]))
    return added


def circuit_text(name):
    """The landed circuit as bytes with the edits of circuit `name` applied."""
    if name not in EDITS:
        raise ValueError(f"unknown circuit {name}")
    edit = EDITS[name]
    text = gzip.decompress(LANDED.read_bytes()).decode()
    cards = []
    if edit.get("diode"):
        fingers = [m.group("geometry") for m in CLAMP.finditer(text)]
        if len(fingers) != 40:
            raise ValueError("landed circuit does not carry 40 stage-1 clamp fingers")
        text, hits = re.subn(CLAMP, r"\1 xsh1_cs vss nfet_06v0 \2", text)
        if hits != 40:
            raise ValueError("landed circuit does not carry 40 stage-1 clamp fingers")
        cards.extend(f"XD{index} xsh1_cs xsh1_cs vss vss nfet_06v0 {geometry}" for index, geometry in enumerate(fingers))
    if "p6" in edit:
        fingers = [m.group(0).split() for m in P6.finditer(text)]
        if len(fingers) != 4:
            raise ValueError("landed circuit does not carry four stage-1 PMOS switch fingers")
        for multiplier in range(2, edit["p6"] + 1):
            cards.extend(" ".join([f"{fields[0]}p{multiplier}", *fields[1:]]) for fields in fingers)
    if "odiv" in edit:
        if text.count(OUTPUT_TOP) != 1:
            raise ValueError("landed circuit does not carry the 30-square top of the output divider")
        text = text.replace(OUTPUT_TOP, OUTPUT_TOP.replace("r_length=30U", f"r_length={edit['odiv']:g}U"))
    if "comp" in edit:
        units = COMP.findall(text)
        if len(units) != 2 or edit["comp"] not in (1, 2):
            raise ValueError("landed circuit does not carry two stage-1 compensation units")
        text = "\n".join(line for line in text.split("\n") if line not in units[:edit["comp"]])
    if "drive" in edit:
        lines = text.rstrip("\n").split("\n")
        cards.extend(_add_drive(lines, edit["drive"]))
        text = "\n".join(lines) + "\n"
    body, ends = text.rstrip("\n").rsplit("\n", 1)
    if ends != ".ends charge_pump_hv":
        raise ValueError("landed circuit does not end in its top-level .ends")
    return ("\n".join([body, *cards, ends]) + "\n").encode()


def point(corner):
    return screen.point(corner)


def measures(kind):
    tstop, load_on = TIMELINES[kind]
    result = {
        "c1max_all": f"MAX v(xdut.c1a) from=0 to={tstop:g}",
        "c1bmax_all": f"MAX v(xdut.c1b) from=0 to={tstop:g}",
        "v1max_all": f"MAX v(xdut.v1) from=0 to={tstop:g}",
        "outmax_all": f"MAX v(out) from=0 to={tstop:g}",
        "gate_max": f"MAX v(xdut.xsh1_gate) from=0 to={tstop:g}",
    }
    if load_on is not None:
        hold = f"from={load_on:g} to={tstop:g}"
        late = f"from=1u to={tstop:g}"
        settled = f"from=3u to={tstop:g}"
        result.update({
            "hold_min": f"MIN v(out) {hold}", "hold_max": f"MAX v(out) {hold}",
            "c1max_late": f"MAX v(xdut.c1a) {late}", "c1bmax_late": f"MAX v(xdut.c1b) {late}",
            "v1max_late": f"MAX v(xdut.v1) {late}", "v1min_late": f"MIN v(xdut.v1) {late}",
            "clka_min": f"MIN v(xdut.clka) {settled}", "clka_max": f"MAX v(xdut.clka) {settled}",
            "settled_min": f"MIN v(out) {settled}", "settled_max": f"MAX v(out) {settled}",
            "gate_avg": f"AVG v(xdut.xsh1_gate) {settled}",
        })
    return result


def deck(corner, name, kind="load"):
    """The probe deck of `kind` at `corner` on circuit `name`."""
    raw = circuit_text(name)
    pt, (tstop, load_on) = point(corner), TIMELINES[kind]
    pairs = compare.well_pairs(compare.TerminalPairs.of(raw.decode(), routed.DUT, reverse_pnp=True))
    pair_nodes = set(pairs.nodes)
    nodes = [n for n in NODES if n in pair_nodes or n == "en"]
    saved = sorted(pair_nodes.union(nodes))
    load = "0"
    if load_on is not None:
        load = f"pwl(0 0 {load_on:g} 0 {load_on + 1e-9:g} 250u {tstop:g} 250u {tstop + 1e-9:g} 0)"
    title = f"{unit(corner, name, kind)} {kind} tstop={tstop:g} circuit={sha(raw)}"
    on = 100e-9
    lines = [*compare.header(pt, title), '.include "charge_pump_hv.spice"', routed.DUT,
             f"vinput vdd 0 {pt.vin:g}",
             f"ven en 0 pwl(0 0 {on:g} 0 {on + 2e-9:g} {pt.vin:g})", f"iload out 0 {load}",
             ".control", "set num_threads=1", "set numdgt=10",
             "save " + " ".join([*(f"v({n})" for n in saved), "i(vinput)"]),
             f"tran 0.5n {tstop:g} 0 0.5n",
             "wrdata waves.txt " + " ".join([*(f"v({n})" for n in nodes), "i(vinput)"]),
             *pairs.lines, "let end_time = vecmax(time)", "print end_time",
             *(f"meas tran {key} {expr}" for key, expr in measures(kind).items()),
             "quit", ".endc", ".end", ""]
    return "\n".join(lines), pairs


def unit(corner, name, kind="load"):
    return f"{name}-{corner}" + ("" if kind == "load" else "-start")


# The landed load probes live in shunt-drive. The three intermediate circuits
# were probed at the binding corners, and both finalists at all nine corners.
RECORDED_PROBES = (
    {unit(corner, "landed", "start") for corner in screen.SCREENED}
    | {unit(corner, name, kind) for name in ("diode_drive16", "diode_drive16_p6x2", "diode_drive16_fast")
       for corner in ("ff_125c", "fs_m40c") for kind in TIMELINES}
    | {unit(corner, name, kind) for name in ("candidate", "repair") for corner in screen.SCREENED for kind in TIMELINES}
)


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


# ------------------------------------------------------------- the 24 us load deck on the fleet

#: The corners whose 24 us load deck the fleet runs, in record order: the missing corner, the other landed
#: miss, the thinnest sentinel and the cold corner whose stage-1 plates ride the start-up.
FLEET_CORNERS = ("ff_125c", "low_line", "high_cold", "fs_m40c")
FLEET = dict(screen.FLEET)


def inventory(name):
    """Foundry MOS, MIM and PNP cards circuit `name` carries."""
    text = circuit_text(name).decode()
    cards = [line.split() for line in text.splitlines() if line.startswith("X")]
    return (sum(any(f.startswith(("nfet_", "pfet_")) for f in card) for card in cards),
            sum(any(f.startswith("cap_mim") for f in card) for card in cards),
            sum(any(f.startswith("pnp_") for f in card) for card in cards))


@contextmanager
def routed_circuit(name):
    """The routed bench on circuit `name`; the pairs it screens are read from that circuit."""
    restore = routed.NETLIST, routed.INVENTORY
    with tempfile.TemporaryDirectory() as tmp:
        variant = Path(tmp) / "capacitance.spice.gz"
        variant.write_bytes(gzip.compress(circuit_text(name), mtime=0))
        routed.NETLIST, routed.INVENTORY = variant, inventory(name)
        try:
            yield variant
        finally:
            routed.NETLIST, routed.INVENTORY = restore


def fleet_deck(corner, name):
    """The routed bench's 24 us load deck at `corner` on circuit `name`."""
    with routed_circuit(name):
        return routed.deck(corner, "load", point=point(corner))


def fleet_id(corner, name):
    return f"load-{corner}-{name}"


def render(destination, name, corners=FLEET_CORNERS):
    """Write `destination/request.json`: the 24 us load deck of each corner on circuit `name`."""
    if name not in EDITS:
        raise ValueError(f"unknown circuit {name}")
    entries = [{"id": fleet_id(corner, name), "text": fleet_deck(corner, name), "inputs": [], "outputs": [],
                "timeout_s": FLEET["timeout_s"]} for corner in corners]
    (destination / "decks").mkdir(parents=True, exist_ok=True)
    (destination / "decks/charge_pump_hv.spice").write_bytes(circuit_text(name))
    compare.render_deck_request(destination, entries, model_sha=MODEL_SHA, **FLEET)


def read_run(run, name):
    """Yield `(corner, raw log)` for every passed unit of the batch `run` on circuit `name`."""
    report = compare.load_deck_report(run)
    if report["backend"] != "batch":
        raise ValueError("a batch fleet report is required")
    model = circuit_text(name)
    digest = sha(model)
    for unit in report["units"]:
        corner = unit["id"].removeprefix("load-").removesuffix(f"-{name}")
        if unit["id"] != fleet_id(corner, name) or corner not in screen.SCREENED:
            raise ValueError(f"unknown unit {unit['id']}")
        if unit["status"] != "pass":
            continue
        yield corner, routed.read_unit(run, unit, fleet_deck(corner, name).encode(), model, digest)


def score(uid, raw):
    """The routed bench's reading of one 24 us load log, with the hashes of its deck and circuit."""
    corner, name = uid.removeprefix("load-").rsplit("-", 1)
    with routed_circuit(name):
        return {**routed.read_case(corner, "load", raw.decode()),
                "deck_sha256": sha(fleet_deck(corner, name).encode()), "log_sha256": sha(raw)}


def fleet_document(cases):
    landed = routed.input_hashes()
    return {**landed, "device_and_capacitance_netlist_sha256": {name: sha(circuit_text(name)) for name in EDITS},
            "engine": "ngspice 47", "wire_resistance": "ideal", "wire_capacitance_corner": "nominal",
            "pdk_model_hashes_on_submit_host": MODEL_SHA, "corners": list(FLEET_CORNERS), "results": cases}


def collect_fleet(run, name, output=None):
    """Collect the fleet `run` of circuit `name` into its record directory."""
    output = HERE / FLEET_RECORDS[name] if output is None else Path(output)
    if name not in EDITS:
        raise ValueError(f"unknown circuit {name}")
    logs = {fleet_id(corner, name): raw for corner, raw in read_run(run, name)}
    if logs.keys() != {fleet_id(corner, name) for corner in FLEET_CORNERS}:
        raise ValueError(f"incomplete cases: {sorted({fleet_id(c, name) for c in FLEET_CORNERS} - logs.keys())}")
    cases = {uid: score(uid, raw) for uid, raw in sorted(logs.items())}
    routed.publish(output, logs, json.dumps(fleet_document(cases), indent=2) + "\n",
                   verify=lambda staged: check_fleet(name, staged, fleet_document(cases)))
    return cases


def check_fleet(name, directory=None, expected=None):
    """Replay the archived 24 us load logs of circuit `name` against the GDS, the circuits, the decks and the logs."""
    directory = HERE / FLEET_RECORDS[name] if directory is None else Path(directory)
    document = json.loads((directory / "measurements.json").read_text()) if expected is None else expected
    if set(document["results"]) != {fleet_id(corner, name) for corner in FLEET_CORNERS}:
        raise ValueError("recorded case list differs")
    if document != fleet_document(document["results"]):
        raise ValueError("recorded inputs differ")
    for uid, recorded in document["results"].items():
        measured = score(uid, gzip.decompress((directory / f"{uid}.log.gz").read_bytes()))
        if measured != recorded:
            raise ValueError(f"{uid}: archived log, deck or measurements differ")
    print(f"Verified {len(document['results'])} routed 24 us simulations against the GDS, model, decks and logs.")
    for uid, row in sorted(document["results"].items()):
        m = row["measurements"]
        print(f"{uid}: hold {m['hold_min']:.5f}-{m['hold_max']:.5f} V, settled {m['settled_min']:.5f}-{m['settled_max']:.5f} V, "
              f"maximum {m['all_max']:.5f} V, {row['reverse_exceedances']} reverse exceedances")


def read(folder):
    """(deck bytes, circuit bytes, log bytes) of one probe folder."""
    return ((folder / f).read_bytes() for f in ("deck.cir", "charge_pump_hv.spice", "log.txt"))


def archived(directory, uid):
    """(deck bytes, circuit bytes, log bytes) of the archived probe `uid` under `directory`."""
    return tuple(gzip.decompress((directory / f"{uid}.{suffix}.gz").read_bytes()) for suffix in ("cir", "spice", "log"))


def verified(corner, name, kind, circuit, text, raw):
    """Require the archived circuit, deck and log to be the ones this bench renders, and replay the figures."""
    rendered, pairs = deck(corner, name, kind)
    uid = unit(corner, name, kind)
    if circuit != circuit_text(name) or text != rendered.encode():
        raise ValueError(f"{uid}: circuit or deck differs from the bench")
    # ngspice echoes the title in lower case.
    log = raw.decode()
    if re.findall(r"^Circuit: ([^\r\n]+)", log, re.M) != [rendered.splitlines()[0].lower()]:
        raise ValueError(f"{uid}: log does not name the deck")
    if f"{NGSPICE} done" not in log or "timestep too small" in log.lower():
        raise ValueError(f"{uid}: incomplete transient")
    failure = re.search(r"^(?:error:|fatal error|warning from checkvalid:|.*measure.*failed).*", log, re.I | re.M)
    if failure:
        raise ValueError(f"{uid}: failed evaluation: {failure[0]}")

    values = compare.read_measurements(log, pairs.keys | measures(kind).keys() | {"end_time"})
    if not math.isclose(values["end_time"], TIMELINES[kind][0], rel_tol=0, abs_tol=1e-15):
        raise ValueError(f"{uid}: incomplete transient, end_time {values['end_time']}")
    extrema = pairs.extrema(values)
    for key, nodes in QUOTED.items():
        values[key] = max(extrema[pair][1] for pair in nodes)
    return values


def document(rows):
    """The record: the landed inputs, each circuit's hash and the probes' figures."""
    landed = routed.input_hashes()
    return {"engine": NGSPICE, "wire_resistance": "ideal", "wire_capacitance_corner": "nominal",
            "pdk_model_hashes_on_submit_host": MODEL_SHA, "landed_gds_sha256": landed["gds_sha256"],
            "landed_device_and_capacitance_netlist_sha256": landed["device_and_capacitance_netlist_sha256"],
            "circuit_sha256": {name: sha(circuit_text(name)) for name in EDITS}, "step_ns": 0.5,
            "timelines": {k: {"tstop_s": v[0], "load_on_s": v[1]} for k, v in TIMELINES.items()},
            "load_a": 250e-6, "probes": rows}


def collect(folders, output):
    """Bind the probe `folders` into `output`: its document and the deck, circuit and log of each."""
    rows, files = [], {}
    for folder in map(Path, folders):
        m = re.fullmatch(r"([a-z_0-9]+)-(\w+?)(-start)?", folder.name)
        if not m:
            continue
        name, corner, kind = m.group(1), m.group(2), "start" if m.group(3) else "load"
        if name not in EDITS or corner not in screen.SCREENED:
            raise ValueError(f"{folder.name}: unknown circuit or corner")
        if folder.name != unit(corner, name, kind):
            raise ValueError(f"{folder.name}: noncanonical probe id")
        text, circuit, raw = read(folder)
        if folder.name in {row["id"] for row in rows}:
            raise ValueError(f"probe {folder.name} is collected twice")
        rows.append({"id": folder.name, "circuit": name, "corner": corner, "kind": kind,
                     "point": point(corner).key(), "deck_sha256": sha(text), "circuit_sha256": sha(circuit),
                     "log_sha256": sha(raw), "measurements": verified(corner, name, kind, circuit, text, raw)})
        for suffix, blob in (("cir", text), ("spice", circuit), ("log", raw)):
            files[f"{folder.name}.{suffix}.gz"] = gzip.compress(blob, mtime=0)
    if not rows:
        raise ValueError("no probes to collect")
    rows.sort(key=lambda r: (r["kind"], r["circuit"], r["corner"]))
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    for filename, blob in files.items():
        (output / filename).write_bytes(blob)
    (output / "measurements.json").write_text(json.dumps(document(rows), indent=2) + "\n")
    check(output)
    return document(rows)


def check(directory=None):
    """Replay the complete committed record by default, or an explicitly collected probe set."""
    committed = directory is None
    directory = RESULTS if directory is None else Path(directory)
    doc = json.loads((directory / "measurements.json").read_text())
    ids = {row["id"] for row in doc["probes"]}
    if not ids or len(ids) != len(doc["probes"]):
        raise ValueError("empty or duplicate probe IDs")
    if committed and ids != RECORDED_PROBES:
        raise ValueError(f"recorded probe IDs differ: missing {sorted(RECORDED_PROBES - ids)}, extra {sorted(ids - RECORDED_PROBES)}")
    if doc != document(doc["probes"]):
        raise ValueError("recorded inputs differ")
    for row in doc["probes"]:
        if row["id"] != unit(row["corner"], row["circuit"], row["kind"]) or row["point"] != point(row["corner"]).key():
            raise ValueError(f"{row['id']}: recorded probe identity differs")
        text, circuit, raw = archived(directory, row["id"])
        if (sha(text) != row["deck_sha256"] or sha(circuit) != row["circuit_sha256"] or sha(raw) != row["log_sha256"]):
            raise ValueError(f"{row['id']}: archived deck, circuit or log differs")
        if verified(row["corner"], row["circuit"], row["kind"], circuit, text, raw) != row["measurements"]:
            raise ValueError(f"{row['id']}: archived log does not replay the recorded figures")
    print(f"Verified {len(doc['probes'])} local probes against the landed circuit, the decks and the logs.")


def run_probes(destination, items, workers=2):
    """Run `(circuit, corner, kind)` probes locally, two at a time, into `destination/<id>/`."""
    from concurrent.futures import ThreadPoolExecutor
    install = compare.verify_pdk(MODEL_SHA)
    env = dict(os.environ, PDK_ROOT=str(install.path.parent))

    def run(item):
        name, corner, kind = item
        folder = Path(destination) / unit(corner, name, kind)
        folder.mkdir(parents=True, exist_ok=True)
        text, _ = deck(corner, name, kind)
        (folder / "charge_pump_hv.spice").write_bytes(circuit_text(name))
        (folder / "deck.cir").write_text(text)
        log = compare.run_spice(text, folder, "ngspice", label=unit(corner, name, kind), env=env)
        (folder / "log.txt").write_text(log)
        return folder.name

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for uid in pool.map(run, items):
            print(uid, flush=True)


def plan(items):
    plan_ = []
    for item in items:
        name, rest = item.split("@")
        corner, _, kind = rest.partition(":")
        if name not in EDITS or corner not in screen.SCREENED or kind not in ("", *TIMELINES):
            raise ValueError(f"unknown probe {item}")
        plan_.append((name, corner, kind or "load"))
    return plan_


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    prober = commands.add_parser("probe", help="run local probes, two at a time")
    prober.add_argument("destination", type=Path)
    prober.add_argument("--item", action="append", required=True, help="CIRCUIT@CORNER[:KIND], e.g. diode_drive@ff_125c")
    prober.add_argument("--workers", type=int, default=2)
    binder = commands.add_parser("collect", help="bind probe folders into a record directory")
    binder.add_argument("folders", type=Path, nargs="+")
    binder.add_argument("--output", type=Path, required=True)
    renderer = commands.add_parser("render", help="write the 24 us load deck request of a circuit for the fleet")
    renderer.add_argument("destination", type=Path)
    renderer.add_argument("--circuit", default="repair")
    renderer.add_argument("--corner", action="append", help="FLEET_CORNERS by default")
    collector = commands.add_parser("collect-fleet", help="bind one fleet run into a new record directory")
    collector.add_argument("run", type=Path)
    collector.add_argument("--circuit", choices=FLEET_RECORDS, default="repair")
    collector.add_argument("--output", type=Path, help="new directory for the record (default: the circuit's archive)")
    commands.add_parser("check", help="replay the committed local probes and both fleet records")
    args = parser.parse_args(argv)
    if args.command == "probe":
        run_probes(args.destination, plan(args.item), args.workers)
    elif args.command == "collect":
        collect(args.folders, args.output)
    elif args.command == "render":
        render(args.destination, args.circuit, tuple(args.corner or FLEET_CORNERS))
    elif args.command == "collect-fleet":
        collect_fleet(args.run, args.circuit, args.output)
    else:
        check()
        for name in FLEET_RECORDS:
            check_fleet(name)


if __name__ == "__main__":
    main()
