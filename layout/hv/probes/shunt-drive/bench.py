"""Local start-up and load probes of the stage-1 shunt and clock drive (issue #271).

The bench edits the landed routed circuit, keeping its nominal capacitance matrix and ideal
conductors. The drive variants add four inverter copies per clock (16 transistor cards in total).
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

NODES = ("out", "xdut.v1", "xdut.v2", "xdut.c1a", "xdut.c1b", "xdut.clka", "xdut.vr", "xdut.ref",
         "xdut.xsh1_gate", "xdut.xsh1_fb", "xdut.xsh1_cs", "xdut.xsh1_xerr_s", "xdut.xsh1_xerr_m", "en",
         "xdut.xref_gate", "xdut.xdrv_pg", "xdut.xsh2_gate", "xdut.xsh2_cas", "xdut.xosc_r0")
QUOTED = {"stage1_plate_peak_v": (("xdut.c1a", "0"), ("xdut.c1b", "0")), "tap_peak_v": (("xdut.v1", "0"),)}
#: The output clock driver's cards in the landed circuit: both inverters, both polarities, twelve copies each.
DRIVER = {("vr", "xosc_a1", "clka"), ("vss", "xosc_a1", "clka"), ("vr", "xosc_b1", "clkb"), ("vss", "xosc_b1", "clkb")}
TIMELINES = {"load": (4e-6, 2e-6), "start": (0.7e-6, None)}
CIRCUITS = ("landed", "drive", "diode", "diode_drive", "knee")


def add_drive(text):
    """Add four of the twelve extracted cards in each polarity of each clock driver."""
    lines = text.splitlines()
    if lines[-1] != ".ends charge_pump_hv":
        raise ValueError("landed circuit does not end in its top-level .ends")
    groups = {pins: [] for pins in DRIVER}
    for line in lines:
        fields = line.split()
        pins = tuple(fields[1:4])
        if fields and fields[0].startswith("XM") and pins in groups:
            groups[pins].append(fields)
    extra = []
    for pins, cards in sorted(groups.items()):
        if len(cards) != 12:
            raise ValueError(f"expected 12 clock driver cards for {pins}, found {len(cards)}")
        for fields in cards[:4]:
            extra.append(" ".join([f"Xdrive{len(extra)}", *fields[1:]]))
    return "\n".join([*lines[:-1], *extra, lines[-1], ""])


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def circuit_text(name):
    if name not in CIRCUITS:
        raise ValueError(f"unknown circuit {name}")
    base = {"drive": "landed", "diode_drive": "diode"}.get(name, name)
    raw = knee.circuit_text(base)
    return add_drive(raw.decode()).encode() if base != name else raw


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
            "circuit_sha256": {name: sha(circuit_text(name)) for name in CIRCUITS}, "step_ns": 0.5,
            "timelines": {k: {"tstop_s": v[0], "load_on_s": v[1]} for k, v in TIMELINES.items()},
            "load_a": 250e-6, "probes": rows}


def collect(folders, output):
    """Bind the probe `folders` into `output`: its document and the deck, circuit and log of each."""
    rows, files = [], {}
    for folder in map(Path, folders):
        m = re.fullmatch(r"([a-z_]+)-(\w+?)(-start)?", folder.name)
        if not m:
            continue
        name, corner, kind = m.group(1), m.group(2), "start" if m.group(3) else "load"
        if name not in CIRCUITS or corner not in screen.SCREENED:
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
    """Replay the archived probes against the landed circuit, the decks and the logs."""
    directory = RESULTS if directory is None else Path(directory)
    doc = json.loads((directory / "measurements.json").read_text())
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
            print(uid)


def plan(items):
    plan_ = []
    for item in items:
        name, rest = item.split("@")
        corner, _, kind = rest.partition(":")
        if name not in CIRCUITS or corner not in screen.SCREENED or kind not in ("", *TIMELINES):
            raise ValueError(f"unknown probe {item}")
        plan_.append((name, corner, kind or "load"))
    return plan_


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    prober = commands.add_parser("probe", help="run local probes, two at a time")
    prober.add_argument("destination", type=Path)
    prober.add_argument("--item", action="append", required=True, help="CIRCUIT@CORNER[:KIND], e.g. drive@ff_125c")
    binder = commands.add_parser("collect", help="bind probe folders into a record directory")
    binder.add_argument("folders", type=Path, nargs="+")
    binder.add_argument("--output", type=Path, required=True)
    commands.add_parser("check", help="replay probes/ against the landed circuit, the decks and the logs")
    args = parser.parse_args(argv)
    if args.command == "probe":
        run_probes(args.destination, plan(args.item))
    elif args.command == "collect":
        collect(args.folders, args.output)
    else:
        check()


if __name__ == "__main__":
    main()
