"""Start-up probes and the five-corner stress bench that sized the reference bypass.

Issue #260: at the two 3.63 V sentinels the stage-1 flying plates `c1a` and `c1b`
peak above the 6.0 V class of their `nfet_06v0` switches during start-up,
because the bandgap reference node `ref` is kicked up during that start-up,
through the routed coupling from `v1`, `pgood`, `vout` and `vr` and through the
gates that sample it, and the regulated clock rail follows it at 2.4 x. This
bench kept the routed circuit as it was before the bypass landed, its 448
foundry device cards and its capacitance matrix, and replaced one device: the
26 x 26 um MIM from `ref` to `vss` became UNITS 40 x 40 um units. Both are
frozen here: `as-routed.capacitance.spice.gz` is that earlier circuit and
`as-routed/` its ten fleet cases. The bypass has since landed; the pump the
committed GDS carries is `../routed-corners`. `probe` runs the local start-up
diagnostics; `render` and `collect` run the same ten cases as `../routed-corners`
on the batch fleet; `check` replays both arms.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import gzip
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import tempfile

HERE = Path(__file__).resolve().parent
#: The routed bench, loaded under its own name: this file is also called `bench.py`.
_SPEC = importlib.util.spec_from_file_location(
    "routed_corners_bench", HERE.parent / "routed-corners" / "bench.py")
routed = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = routed
_SPEC.loader.exec_module(routed)

compare = routed.compare

#: The routed circuit as it was before the bypass landed, and the ten fleet cases run on it.
ROUTED_CIRCUIT = HERE / "as-routed.capacitance.spice.gz"
AS_ROUTED = HERE / "as-routed"
CIRCUIT = HERE / "capacitance.spice.gz"
RESULTS = HERE / "results"
PROBES = HERE / "probes.json"
#: The macro the study started from: its stream and the routed circuit the record binds.
AS_ROUTED_GDS_SHA256 = "b5079f7fb4b04bfe64cb4ffe0c42ceaefce45fc6139ec9c49104eea8f0191525"
AS_ROUTED_CIRCUIT_SHA256 = "589280fb171f2b24d85bba59e8a6d8e73bc3194decfc8f499b992314b93329d0"
#: Foundry MOS, MIM and PNP cards of both circuits the study ran: one card each carries the bypass.
AS_ROUTED_INVENTORY = (267, 144, 10)
#: The bandgap's reference bypass in the as-routed circuit.
ROUTED_BYPASS = "XC436 ref vss cap_mim_2f0_m4m5_noshield c_length=26u c_width=26u"
#: 40 x 40 um units that replace it; 8 keeps both failing sentinels 100 mV under 6.0 V (probes.json).
UNITS = 8
#: 3.63 V corners outside the sentinel set, `mos/mim/res/bjt` with the temperature, for the probes only.
EXTRA_CORNERS = {
    "ff_25c": ("ff", "ff", "ff", "ff", 25, 3.63),
    "ff_125c": ("ff", "ff", "ff", "ff", 125, 3.63),
    "fs_m40c": ("fs", "typical", "typical", "typical", -40, 3.63),
    "sf_m40c": ("sf", "ss", "ss", "ss", -40, 3.63),
}
FAILING = ("high_cold", "high_hot")
SWEEP = (0, 3, 4, 6, UNITS, 16)
#: Probe controls: an ideal source on `ref`, or the routed coupling below removed.
CONTROLS = (None, "ideal_ref", "untied")
#: Routed capacitors from `ref` to nets that move during start-up, dropped by the `untied` control.
MOVING_COUPLING = {("Croute174", "pgood", "ref"), ("Croute183", "ref", "v1"),
                   ("Croute185", "ref", "vout"), ("Croute186", "ref", "vr")}
#: Start-up probes: 1.2 us from the operating point; the late window shows the settled peaks.
PROBE_STOP_S, PROBE_LATE_S = 1.2e-6, 1.0e-6
PROBE_NODES = ("ref", "xref_vf", "vr", "clka", "clkb", "c1a", "c1b", "v1", "v2")


def bypass(units):
    tail = f" m={units}" if units != 1 else ""
    return f"XC436 ref vss cap_mim_2f0_m4m5_noshield c_length=40u c_width=40u{tail}"


def circuit_text(units=UNITS, control=None):
    """The routed circuit with its reference bypass replaced by `units` 40 x 40 um units (0: as routed).

    The `untied` control also drops the routed capacitors between `ref` and the
    nets that move during start-up.
    """
    if control not in CONTROLS:
        raise ValueError(f"unknown probe control {control!r}")
    lines = gzip.decompress(ROUTED_CIRCUIT.read_bytes()).decode().splitlines()
    if lines.count(ROUTED_BYPASS) != 1 or not set(MOVING_COUPLING) <= {tuple(l.split()[:3]) for l in lines}:
        raise ValueError("routed circuit lacks the reference bypass or the moving coupling of `ref`")
    if control == "untied":
        lines = [line for line in lines if tuple(line.split()[:3]) not in MOVING_COUPLING]
    if units:
        lines = [bypass(units) if line == ROUTED_BYPASS else line for line in lines]
    return "\n".join(lines) + "\n"


def routed_hash():
    digest = sha256(gzip.decompress(ROUTED_CIRCUIT.read_bytes())).hexdigest()
    if digest != AS_ROUTED_CIRCUIT_SHA256:
        raise ValueError("as-routed capacitance circuit differs from the one the study ran on")
    return digest


def input_hashes():
    """The macro and the as-routed circuit the variant differs from, and the variant circuit itself."""
    return {"gds_sha256": AS_ROUTED_GDS_SHA256, "routed_device_and_capacitance_netlist_sha256": routed_hash(),
            "device_and_capacitance_netlist_sha256": sha256(circuit_text().encode()).hexdigest(),
            "reference_bypass_units": UNITS}


def adopt():
    """Point the routed bench at the variant circuit: same decks, same screen, one device replaced."""
    if CIRCUIT.read_bytes() != gzip.compress(circuit_text().encode(), mtime=0):
        raise ValueError(f"{CIRCUIT.name} is stale; run the `circuit` command")
    routed.NETLIST = CIRCUIT
    routed.INVENTORY = AS_ROUTED_INVENTORY


def adopt_as_routed():
    """Point the routed bench at the frozen as-routed circuit."""
    routed_hash()
    routed.NETLIST = ROUTED_CIRCUIT
    routed.INVENTORY = AS_ROUTED_INVENTORY


def write_circuit():
    CIRCUIT.write_bytes(gzip.compress(circuit_text().encode(), mtime=0))


def render(destination, units=()):
    adopt()
    routed.render(destination, units)


# ------------------------------------------------------------------ start-up probes


def operating_reference(corner):
    """The `ref` voltage of the as-routed circuit's operating point, from its archived load log."""
    log = gzip.decompress((AS_ROUTED / f"load-{corner}.log.gz").read_bytes()).decode()
    return re.search(r"(?m)^xdut\.ref\s+(\S+)", log).group(1)


def probe_deck(corner, units, control=None):
    point = compare.Point(*(compare.SENTINELS.get(corner) or EXTRA_CORNERS[corner]))
    names = [f"xdut.{n}" for n in PROBE_NODES]
    lines = [*compare.header(point, f"probe {corner} bypass={units} control={control}"),
             '.include "charge_pump_hv.spice"', routed.DUT,
             f"vinput vdd 0 {point.vin:g}", f"ven en 0 pwl(0 0 100n 0 102n {point.vin:g})",
             "iload out 0 pwl(0 0 10u 0 10.001u 250u 20u 250u 20.001u 0)"]
    if control == "ideal_ref":
        lines.append(f"vref xdut.ref 0 {operating_reference(corner)}")
    lines += [".control", "set num_threads=1", "set numdgt=10",
              "save " + " ".join(f"v({n})" for n in [*names, "out"]),
              f"tran 0.2n {PROBE_STOP_S:g} 0 0.2n"]
    for name in (*names, "out"):
        key = name.removeprefix("xdut.")
        lines += [f"meas tran {key}_max MAX v({name}) from=0 to={PROBE_STOP_S:g}",
                  f"meas tran {key}_late MAX v({name}) from={PROBE_LATE_S:g} to={PROBE_STOP_S:g}"]
    lines += ["quit", ".endc", ".end", ""]
    return "\n".join(lines), [name.removeprefix("xdut.") for name in names]


def read_probe(log, keys):
    values = {key: (float(value), float(at) if at else None) for key, value, at in re.findall(
        r"(?m)^([a-z0-9_]+)\s*=\s*([-+.Ee0-9]+)(?:\s+at=\s*([-+.Ee0-9]+))?", log)}
    missing = [f"{key}_{op}" for key in (*keys, "out") for op in ("max", "late")
               if values.get(f"{key}_{op}", (None, None))[0] is None]
    if missing:
        raise ValueError(f"probe log lacks {missing}")
    return {key: {"max": values[f"{key}_max"][0], "at": values[f"{key}_max"][1],
                  "late_max": values[f"{key}_late"][0]} for key in (*keys, "out")}


def score_probe(corner, units, control, circuit, deck, keys, raw):
    """Score the completed probe and bind its measurements to the inputs and log that produced them."""
    uid = probe_id(corner, units, control)
    log = raw.decode()
    if re.findall(r"(?m)^ngspice-(\d+) done\s*$", log) != ["47"]:
        raise ValueError(f"probe {uid} is not a completed ngspice 47 run")
    return {
        "id": uid,
        "corner": corner,
        "units": units,
        "control": control,
        "circuit_sha256": sha256(circuit.encode()).hexdigest(),
        "deck_sha256": sha256(deck.encode()).hexdigest(),
        "log_sha256": sha256(raw).hexdigest(),
        "measurements": read_probe(log, keys),
    }


def probe_plans():
    """The bypass sweep and both controls at the two failing sentinels, then routed versus UNITS elsewhere."""
    others = [c for c in compare.SENTINELS if c not in FAILING] + list(EXTRA_CORNERS)
    return ([(corner, units, None) for corner in FAILING for units in SWEEP]
            + [(corner, UNITS, "ideal_ref") for corner in FAILING]
            + [(corner, 0, "untied") for corner in FAILING]
            + [(corner, units, None) for corner in others for units in (0, UNITS)])


def run_probes(destination, workers=2):
    """Run every probe with the pinned models on local ngspice 47 and write their extrema."""
    install = compare.verify_pdk({**compare.MODEL_SHA, **compare.HV_MODEL_SHA})
    env = dict(os.environ, PDK_ROOT=str(install.path.parent))

    def run(plan):
        corner, units, control = plan
        circuit = circuit_text(units, control)
        deck, keys = probe_deck(corner, units, control)
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "charge_pump_hv.spice").write_text(circuit)
            log = compare.run_spice(deck, Path(tmp), "ngspice", label=f"probe {plan}", env=env)
        return score_probe(corner, units, control, circuit, deck, keys, log.encode())

    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(run, probe_plans()))
    document = {"engine": "ngspice 47", "pdk_model_hashes": {**compare.MODEL_SHA, **compare.HV_MODEL_SHA},
                "routed_device_and_capacitance_netlist_sha256": routed_hash(),
                "tstop_s": PROBE_STOP_S, "late_window_s": [PROBE_LATE_S, PROBE_STOP_S],
                "probes": rows}
    Path(destination).write_text(json.dumps(document, indent=2) + "\n")
    return document


def probe_id(corner, units, control=None):
    return f"{corner}-bypass{units}-{control or 'plain'}"


# ------------------------------------------------------------------- fleet results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("circuit", help="write capacitance.spice.gz from the routed circuit")
    probes = commands.add_parser("probe", help="run the local start-up probes")
    probes.add_argument("destination", type=Path, nargs="?", default=PROBES)
    probes.add_argument("--workers", type=int, default=2)
    maker = commands.add_parser("render", help="write the ten-case fleet request")
    maker.add_argument("directory", type=Path)
    maker.add_argument("--unit", action="append", default=[])
    reader = commands.add_parser("collect")
    reader.add_argument("runs", type=Path, nargs="*")
    reader.add_argument("--load-run", type=Path, action="append", default=[])
    reader.add_argument("--shutdown-run", type=Path, action="append", default=[])
    reader.add_argument("--output", type=Path, required=True)
    replay = commands.add_parser("check", help="replay results/ and as-routed/ against their circuits, decks and logs")
    replay.add_argument("directory", type=Path, nargs="?", default=RESULTS)
    args = parser.parse_args(argv)
    if args.command == "circuit":
        write_circuit()
    elif args.command == "probe":
        print(f"{len(run_probes(args.destination, args.workers)['probes'])} start-up probes -> {args.destination}")
    elif args.command == "render":
        render(args.directory, args.unit)
    elif args.command == "check":
        hashes = input_hashes()
        adopt()
        if args.directory == RESULTS:
            adopt_as_routed()
            routed.check(AS_ROUTED, {"gds_sha256": AS_ROUTED_GDS_SHA256,
                                     "device_and_capacitance_netlist_sha256": routed_hash()})
            adopt()
        routed.check(args.directory, hashes)
    else:
        adopt()
        routed.input_hashes = input_hashes
        routed.collect([(p, ("load", "shutdown")) for p in args.runs]
                       + [(p, ("load",)) for p in args.load_run]
                       + [(p, ("shutdown",)) for p in args.shutdown_run], args.output)


if __name__ == "__main__":
    main()
