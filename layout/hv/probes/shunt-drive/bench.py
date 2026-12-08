"""Local start-up and load probes of the stage-1 shunt and clock drive (issue #271).

The bench edits the landed routed circuit, keeping its nominal capacitance matrix and ideal
conductors. The drive variants add four inverter copies per clock (16 transistor cards in total).
Each deck saves the nodes of every terminal pair and reports extrema over its entire transient.
"""

import argparse
import gzip
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

_SPEC = importlib.util.spec_from_file_location("shunt_probe", HERE.parent / "shunt-probe.py")
probe = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = probe
_SPEC.loader.exec_module(probe)

knee = probe.knee
compare, routed, screen = knee.compare, knee.routed, knee.screen
MODEL_SHA = knee.MODEL_SHA
RESULTS = HERE / "probes"
NGSPICE, TIMELINES = probe.NGSPICE, probe.TIMELINES
measures, point, unit = probe.measures, probe.point, probe.unit
read, archived, sha = probe.read, probe.archived, probe.sha

#: The output clock driver's cards in the landed circuit: both inverters, both polarities, twelve copies each.
DRIVER = {("vr", "xosc_a1", "clka"), ("vss", "xosc_a1", "clka"), ("vr", "xosc_b1", "clkb"), ("vss", "xosc_b1", "clkb")}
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


def circuit_text(name):
    if name not in CIRCUITS:
        raise ValueError(f"unknown circuit {name}")
    base = {"drive": "landed", "diode_drive": "diode"}.get(name, name)
    raw = knee.circuit_text(base)
    return add_drive(raw.decode()).encode() if base != name else raw


def deck(corner, name, kind="load"):
    """The probe deck of `kind` at `corner` on circuit `name`."""
    return probe.deck(corner, kind, circuit_text(name), unit(corner, name, kind), measures(kind))


def verified(corner, name, kind, circuit, text, raw):
    """Require the archived circuit, deck and log to be the ones this bench renders, and replay the figures."""
    return probe.verified(corner, kind, circuit_text(name), unit(corner, name, kind), measures(kind), (circuit, text, raw))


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
