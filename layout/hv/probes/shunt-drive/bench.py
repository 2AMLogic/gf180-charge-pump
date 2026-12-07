"""Added clock drive as the stage-1 shunt repair (issue #271): local probes of the landed routed circuit.

The fast-hot hold miss was traced to the stage-1 shunt: at `ff`, 125 C and 3.63 V the shunt loop holds the
tap about 0.2 V under its level while the clamp draws 1.26 mA. The two repairs named for it both move the
clamp's turn-on, and a start-up probe shows what that costs: the diode-connected `nfet_06v0` under the
clamp, with the landed 35:10 divider, lifts the stage-1 plates to 6.0945 V at `fs`, -40 C during start-up,
where the landed circuit leaves 65 mV. The plates are 6.0 V class nodes.

This bench records the circuit that does not touch the shunt: four more copies on each output clock driver
(`driver_copies` 12 -> 16 in design/generate_netlist.py's HV oscillator). Each probe is a 4 us load deck on
the landed routed circuit with its capacitance matrix (interconnect/capacitance.spice.gz) plus the 32
driver cards, covering six terminal pairs per MOSFET, every MIM plate, both PNP polarities and every
raised well. The `start` probes are the first 0.7 us of the same deck with no load.

`probe` runs the probes locally, two at a time; `collect` binds a run into probes/measurements.json;
`check` replays the archived decks, circuits and logs.
"""

import argparse
import gzip
import hashlib
import importlib.util
import json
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
def title(pt):
    return f"wave {pt.key()}"


NODES = ("out", "xdut.v1", "xdut.v2", "xdut.c1a", "xdut.c1b", "xdut.clka", "xdut.vr", "xdut.ref",
         "xdut.xsh1_gate", "xdut.xsh1_fb", "xdut.xsh1_cs", "xdut.xsh1_xerr_s", "xdut.xsh1_xerr_m", "en",
         "xdut.xref_gate", "xdut.xdrv_pg", "xdut.xsh2_gate", "xdut.xsh2_cas", "xdut.xosc_r0")
QUOTED = {"stage1_plate_peak_v": (("xdut.c1a", "0"), ("xdut.c1b", "0")), "tap_peak_v": (("xdut.v1", "0"),)}
#: The output clock driver's cards in the landed circuit: both inverters, both polarities, twelve copies each.
DRIVER = {("vr", "xosc_a1", "clka"), ("vss", "xosc_a1", "clka"), ("vr", "xosc_b1", "clkb"), ("vss", "xosc_b1", "clkb")}
TIMELINES = {"load": (4e-6, 2e-6), "start": (0.7e-6, 2e-6)}


def drive(copies):
    """Add `copies` more cards to each output clock driver."""
    def edit(text):
        lines = text.rstrip("\n").split("\n")
        if lines[-1] != ".ends charge_pump_hv":
            raise ValueError("landed circuit does not end in its top-level .ends")
        extra, index = [], 900
        for line in lines[:-1]:
            f = line.split()
            if len(f) > 4 and f[0].startswith("XM") and (f[1], f[2], f[3]) in DRIVER:
                for _ in range(copies):
                    extra.append(" ".join([f"XM{index}", *f[1:]]))
                    index += 1
        if len(extra) != copies * 48:
            raise ValueError(f"clock driver cards: {len(extra)}")
        return "\n".join([*lines[:-1], *extra, lines[-1]]) + "\n"
    return edit


#: name -> text edit of the landed routed circuit (None: the landed circuit itself). `diode` and `knee` are
#: the two circuits of ../shunt-knee, re-probed here for their start-up.
CIRCUITS = {"landed": None, "drive": drive(4), "diode": "diode", "knee": "knee"}
MEASURES = ("hold_min", "hold_max", "c1max_all", "c1bmax_all", "v1max_all", "outmax_all", "c1max_late",
            "c1bmax_late", "v1max_late", "v1min_late", "gate_max")


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def circuit_text(name):
    if isinstance(CIRCUITS[name], str):
        return knee.circuit_text(CIRCUITS[name])
    text = knee.circuit_text("landed").decode()
    return (CIRCUITS[name](text) if CIRCUITS[name] else text).encode()


def point(corner):
    return screen.point(corner)


def deck(corner, name, kind="load"):
    """The probe deck of `kind` at `corner` on circuit `name`."""
    raw = circuit_text(name).decode()
    pt, (tstop, load_on) = point(corner), TIMELINES[kind]
    pairs = compare.well_pairs(compare.TerminalPairs.of(raw, routed.DUT, reverse_pnp=True))
    nodes = [n for n in NODES if n == "en" or n.removeprefix("xdut.") in raw]
    on = 100e-9
    lines = [*compare.header(pt, title(pt)), '.include "charge_pump_hv.spice"', routed.DUT,
             f"vinput vdd 0 {pt.vin:g}",
             f"ven en 0 pwl(0 0 {on:g} 0 {on + 2e-9:g} {pt.vin:g})",
             f"iload out 0 pwl(0 0 {load_on:g} 0 {load_on + 1e-9:g} 250u {tstop:g} 250u {tstop + 1e-9:g} 0)",
             ".control", "set num_threads=1", "set numdgt=10",
             "save " + " ".join([*[f"v({n})" for n in nodes if n != "en"], "v(en)", "i(vinput)"]),
             "tran 0.5n {0:g} 0 0.5n".format(tstop),
             "wrdata waves.txt " + " ".join([*[f"v({n})" for n in nodes], "i(vinput)"]),
             *pairs.lines,
             "meas tran hold_min MIN v(out) from=2u to=4u",
             "meas tran hold_max MAX v(out) from=2u to=4u",
             "meas tran c1max_all MAX v(xdut.c1a) from=0 to=4u",
             "meas tran c1bmax_all MAX v(xdut.c1b) from=0 to=4u",
             "meas tran v1max_all MAX v(xdut.v1) from=0 to=4u",
             "meas tran outmax_all MAX v(out) from=0 to=4u",
             "meas tran c1max_late MAX v(xdut.c1a) from=1u to=4u",
             "meas tran c1bmax_late MAX v(xdut.c1b) from=1u to=4u",
             "meas tran v1max_late MAX v(xdut.v1) from=1u to=4u",
             "meas tran v1min_late MIN v(xdut.v1) from=1u to=4u",
             "meas tran gate_max MAX v(xdut.xsh1_gate) from=0 to=4u",
             "quit", ".endc", ".end", ""]
    return "\n".join(lines), pairs


def unit(corner, name, kind="load"):
    return f"{name}-{corner}" + ("" if kind == "load" else "-start")


def parse(corner, name, kind, log):
    """The probe's figures: the named measurements and the stage-1 plate and tap pair maxima."""
    values = {k: float(v) for k, v in re.findall(r"^(\w+)\s*=\s*([-\d.]+e[-+]\d+)", log, re.M) if k in MEASURES}
    pairs = deck(corner, name, kind)[1].pairs
    index = {frozenset(pair): f"pair{i}_max" for i, pair in enumerate(pairs)}
    printed = {k: float(v) for k, v in re.findall(r"^(pair\d+_max)\s*=\s*([-\d.]+e[-+]\d+)", log, re.M)}
    for key, nodes in QUOTED.items():
        values[key] = max(printed[index[frozenset(node)]] for node in nodes)
    if kind == "start":
        for key in ("hold_min", "hold_max", "c1max_late", "c1bmax_late", "v1max_late", "v1min_late"):
            values.pop(key, None)
    return values


def read(folder):
    """(deck bytes, circuit bytes, log bytes) of one probe folder."""
    return ((folder / f).read_bytes() for f in ("deck.cir", "charge_pump_hv.spice", "log.txt"))


def archived(directory, uid):
    """(deck bytes, circuit bytes, log bytes) of the archived probe `uid` under `directory`."""
    return tuple(gzip.decompress((directory / f"{uid}.{suffix}.gz").read_bytes()) for suffix in ("cir", "spice", "log"))


def verified(corner, name, kind, circuit, text, raw):
    """Require the archived circuit, deck and log to be the ones this bench renders, and replay the figures."""
    if circuit != circuit_text(name) or text != deck(corner, name, kind)[0].encode():
        raise ValueError(f"{unit(corner, name, kind)}: circuit or deck differs from the bench")
    # ngspice echoes the deck's title line in lower case.
    expected = compare.header(point(corner), title(point(corner)))[0].encode().removeprefix(b"* ").lower()
    if re.findall(rb"^Circuit: \* ([^\r\n]+)", raw, re.M) != [expected]:
        raise ValueError(f"{unit(corner, name, kind)}: log does not name the deck")
    if b"ngspice-47 done" not in raw or b"timestep too small" in raw.lower():
        raise ValueError(f"{unit(corner, name, kind)}: incomplete transient")
    return parse(corner, name, kind, raw.decode())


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
        m = re.fullmatch(r"(landed|drive|diode|knee)-(\w+?)(-start)?", folder.name)
        if not m or not (folder / "log.txt").exists():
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
    if (doc["engine"] != NGSPICE or doc["pdk_model_hashes_on_submit_host"] != MODEL_SHA
            or doc["circuit_sha256"] != {name: sha(circuit_text(name)) for name in CIRCUITS}
            or doc["landed_device_and_capacitance_netlist_sha256"] != routed.input_hashes()["device_and_capacitance_netlist_sha256"]):
        raise ValueError("recorded inputs differ")
    for row in doc["probes"]:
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
