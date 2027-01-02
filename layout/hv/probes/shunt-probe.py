"""The local start-up and load probes the stage-1 shunt benches share: one deck renderer, one log verifier, one
local runner and one archive collector.

`shunt-drive` and `shunt-repair` bring their own circuit as bytes, probe identity and ordered measurement list to
`deck` and `verified`, their own deck and circuit functions to `run_probes`, and their folder pattern, circuit list,
verifier, document and checker to `collect`. The saved stress nodes, the timelines, the transient completion check and
the detection of failed measurements are defined here once (issue #327), as are the worker loop (issue #401) and the
archive format (issue #428). Each deck saves the nodes of every terminal pair and reports extrema over its entire
transient.
"""

import gzip
import hashlib
import importlib.util
import json
import math
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent

_SPEC = importlib.util.spec_from_file_location("shunt_knee_bench", HERE / "shunt-knee" / "bench.py")
knee = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = knee
_SPEC.loader.exec_module(knee)

compare, routed, screen = knee.compare, knee.routed, knee.screen
NGSPICE = "ngspice-47"

NODES = ("out", "xdut.v1", "xdut.v2", "xdut.c1a", "xdut.c1b", "xdut.clka", "xdut.vr", "xdut.ref",
         "xdut.xsh1_gate", "xdut.xsh1_fb", "xdut.xsh1_cs", "xdut.xsh1_xerr_s", "xdut.xsh1_xerr_m", "en",
         "xdut.xref_gate", "xdut.xdrv_pg", "xdut.xsh2_gate", "xdut.xsh2_cas", "xdut.xosc_r0")
QUOTED = {"stage1_plate_peak_v": (("xdut.c1a", "0"), ("xdut.c1b", "0")), "tap_peak_v": (("xdut.v1", "0"),)}
TIMELINES = {"load": (4e-6, 2e-6), "start": (0.7e-6, None)}


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def point(corner):
    return screen.point(corner)


def unit(corner, name, kind="load"):
    return f"{name}-{corner}" + ("" if kind == "load" else "-start")


def windows(kind):
    """The windows a loaded deck measures, as `meas` writes them: the hold, the late and the settled microsecond."""
    tstop, load_on = TIMELINES[kind]
    return {"hold": f"from={load_on:g} to={tstop:g}", "late": f"from=1u to={tstop:g}", "settled": f"from=3u to={tstop:g}"}


def measures(kind):
    """The common measurement list of a `kind` deck, in deck order."""
    tstop, load_on = TIMELINES[kind]
    result = {
        "c1max_all": f"MAX v(xdut.c1a) from=0 to={tstop:g}",
        "c1bmax_all": f"MAX v(xdut.c1b) from=0 to={tstop:g}",
        "v1max_all": f"MAX v(xdut.v1) from=0 to={tstop:g}",
        "outmax_all": f"MAX v(out) from=0 to={tstop:g}",
        "gate_max": f"MAX v(xdut.xsh1_gate) from=0 to={tstop:g}",
    }
    if load_on is not None:
        w = windows(kind)
        hold, late, settled = w["hold"], w["late"], w["settled"]
        result.update({
            "hold_min": f"MIN v(out) {hold}", "hold_max": f"MAX v(out) {hold}",
            "c1max_late": f"MAX v(xdut.c1a) {late}", "c1bmax_late": f"MAX v(xdut.c1b) {late}",
            "v1max_late": f"MAX v(xdut.v1) {late}", "v1min_late": f"MIN v(xdut.v1) {late}",
            "clka_min": f"MIN v(xdut.clka) {settled}", "clka_max": f"MAX v(xdut.clka) {settled}",
            "settled_min": f"MIN v(out) {settled}", "settled_max": f"MAX v(out) {settled}",
        })
    return result


def deck(corner, kind, circuit, uid, measurements):
    """The probe deck of `kind` at `corner`: `circuit` is the bench's circuit as bytes, `uid` the probe's identity
    and `measurements` its ordered list."""
    pt, (tstop, load_on) = point(corner), TIMELINES[kind]
    pairs = compare.well_pairs(compare.TerminalPairs.of(circuit.decode(), routed.DUT, reverse_pnp=True))
    pair_nodes = set(pairs.nodes)
    nodes = [n for n in NODES if n in pair_nodes or n == "en"]
    saved = sorted(pair_nodes.union(nodes))
    load = "0"
    if load_on is not None:
        load = f"pwl(0 0 {load_on:g} 0 {load_on + 1e-9:g} 250u {tstop:g} 250u {tstop + 1e-9:g} 0)"
    title = f"{uid} {kind} tstop={tstop:g} circuit={sha(circuit)}"
    on = 100e-9
    lines = [*compare.header(pt, title), '.include "charge_pump_hv.spice"', routed.DUT,
             f"vinput vdd 0 {pt.vin:g}",
             f"ven en 0 pwl(0 0 {on:g} 0 {on + 2e-9:g} {pt.vin:g})", f"iload out 0 {load}",
             ".control", "set num_threads=1", "set numdgt=10",
             "save " + " ".join([*(f"v({n})" for n in saved), "i(vinput)"]),
             f"tran 0.5n {tstop:g} 0 0.5n",
             "wrdata waves.txt " + " ".join([*(f"v({n})" for n in nodes), "i(vinput)"]),
             *pairs.lines, "let end_time = vecmax(time)", "print end_time",
             *(f"meas tran {key} {expr}" for key, expr in measurements.items()),
             "quit", ".endc", ".end", ""]
    return "\n".join(lines), pairs


def read(folder):
    """(deck bytes, circuit bytes, log bytes) of one probe folder."""
    return ((folder / f).read_bytes() for f in ("deck.cir", "charge_pump_hv.spice", "log.txt"))


def archived(directory, uid):
    """(deck bytes, circuit bytes, log bytes) of the archived probe `uid` under `directory`."""
    return tuple(gzip.decompress((directory / f"{uid}.{suffix}.gz").read_bytes()) for suffix in ("cir", "spice", "log"))


def verified(corner, kind, circuit, uid, measurements, files):
    """Require `files`, the probe's (circuit, deck, log) bytes, to be the ones rendered for it here, and replay
    the figures."""
    rendered, pairs = deck(corner, kind, circuit, uid, measurements)
    kept, text, raw = files
    if kept != circuit or text != rendered.encode():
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

    values = compare.read_measurements(log, pairs.keys | measurements.keys() | {"end_time"})
    if not math.isclose(values["end_time"], TIMELINES[kind][0], rel_tol=0, abs_tol=1e-15):
        raise ValueError(f"{uid}: incomplete transient, end_time {values['end_time']}")
    extrema = pairs.extrema(values)
    for key, nodes in QUOTED.items():
        values[key] = max(extrema[pair][1] for pair in nodes)
    return values


def run_probes(destination, items, deck, circuit_text, workers=2, *, flush=False):
    """Run `(circuit, corner, kind)` probes locally, `workers` at a time, into `destination/<id>/`, printing each ID
    in `items` order, flushed as printed when `flush` is set. `deck` and `circuit_text` are the bench's. The pinned
    models are verified once, before any worker starts, and a failed run raises from here."""
    install = compare.verify_pdk(knee.MODEL_SHA)
    env = dict(os.environ, PDK_ROOT=str(install.path.parent))

    def run(item):
        name, corner, kind = item
        uid = unit(corner, name, kind)
        folder = Path(destination) / uid
        folder.mkdir(parents=True, exist_ok=True)
        text, _ = deck(corner, name, kind)
        (folder / "charge_pump_hv.spice").write_bytes(circuit_text(name))
        (folder / "deck.cir").write_text(text)
        log = compare.run_spice(text, folder, "ngspice", label=uid, env=env)
        (folder / "log.txt").write_text(log)
        return uid

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for uid in pool.map(run, items):
            print(uid, flush=flush)


def collect(folders, output, pattern, circuits, verify, document, check):
    """Bind the probe `folders` into `output`: its document and the deck, circuit and log of each.

    `pattern` captures a folder name's circuit, corner and start-up suffix; a folder it does not match is skipped,
    and one it matches must name one of `circuits` at a screened corner. `verify`, `document` and `check` are the
    bench's. `output` is checked after it is written, in place."""
    rows, files = [], {}
    for folder in map(Path, folders):
        m = re.fullmatch(pattern, folder.name)
        if not m:
            continue
        name, corner, kind = m.group(1), m.group(2), "start" if m.group(3) else "load"
        if name not in circuits or corner not in screen.SCREENED:
            raise ValueError(f"{folder.name}: unknown circuit or corner")
        if folder.name != unit(corner, name, kind):
            raise ValueError(f"{folder.name}: noncanonical probe id")
        text, circuit, raw = read(folder)
        if folder.name in {row["id"] for row in rows}:
            raise ValueError(f"probe {folder.name} is collected twice")
        rows.append({"id": folder.name, "circuit": name, "corner": corner, "kind": kind,
                     "point": point(corner).key(), "deck_sha256": sha(text), "circuit_sha256": sha(circuit),
                     "log_sha256": sha(raw), "measurements": verify(corner, name, kind, circuit, text, raw)})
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
