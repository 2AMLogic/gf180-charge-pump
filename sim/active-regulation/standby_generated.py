"""EN-low standby and recovery of the generated design netlist (#152).

``standby.py`` (#144) measured the EN-low bias cut as a netlist-edit overlay on the
committed candidate. The cut is now also available, opt-in, from
``design/generate_netlist_en_low_cut.py``, so this bench runs the same stimulus against the netlist
that option generates, built in memory (not the committed ``design/charge_pump.spice``): the
``charge_pump`` subcircuit with VIN on ``vdd``, no load, and EN driven through the
same power-up / disable / re-enable sequence as ``standby.py`` (``ENABLE_A``,
``DISABLE``, ``ENABLE_B``, ``END``). It writes the same row shape (measurements,
S6 terminal-pair screen, S4/S8 verdict), so ``standby.verdict`` reads it unchanged.

The generated design has no 0 V probe sources, so the per-block bias split of
``standby.py`` is not measured here; the supply current is the whole input current.
One corner runs locally as a probe; the grid goes to the batch fleet.

    python3 sim/active-regulation/standby_generated.py probe --vin 3.3
    python3 sim/active-regulation/standby_generated.py render /tmp/pump-standby-gen
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM = HERE.parent
ROOT = SIM.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(SIM))
sys.path.insert(0, str(ROOT / "design"))
from generate_netlist_en_low_cut import netlist as generate
from standby import (
    BAND, COLD, DISABLE, ENABLE_A, ENABLE_B, END, IDLE, MODELS, RECOVERY_PROBES_US, STEP_NS, STIMULUS,
    JOB_TIMEOUT_S, MAX_CONCURRENT_JOBS, UNIT_TIMEOUT_S, WARM, slug, stress, verdict,
)
from harness.ngspice_screen import (
    MODEL_SHA, Point, SENTINEL_POINTS, corner_header, read_measurements, render_deck_request, run_spice, s9_points,
    verify_pdk,
)
from harness.terminal_stress import TerminalPairs, voltage

#: Nets of the DUT recorded beside the terminal pairs: the gated rail and the core's reference and driver rail.
CORE = "xdut.xcore"
INTERNAL = {"vbg": f"{CORE}.vbg", "ref": f"{CORE}.ref", "vr": f"{CORE}.vr"}


def stimulus(vin):
    return [
        f"vinput vdd 0 {vin:g}",
        (f"ven en 0 pwl(0 0 {ENABLE_A:g}u 0 {ENABLE_A + 0.002:g}u {vin:g} {DISABLE:g}u {vin:g} "
         f"{DISABLE + 0.002:g}u 0 {ENABLE_B:g}u 0 {ENABLE_B + 0.002:g}u {vin:g})"),
        "iload out 0 0",
    ]


def measurements(point):
    """``(required, optional, lines)``: the keys ``standby.verdict`` and the standby summary read."""
    required, optional, lines = [], [], ["let isupply = -i(vinput)"]

    def window(key, op, vector, span):
        required.append(key)
        lines.append(f"meas tran {key} {op} {vector} from={span[0]:g}u to={span[1]:g}u")
    window("cold_standby_a", "avg", "isupply", COLD)
    window("cold_standby_max_a", "max", "isupply", COLD)
    window("enabled_idle_a", "avg", "isupply", IDLE)
    window("warm_standby_a", "avg", "isupply", WARM)
    window("warm_standby_max_a", "max", "isupply", WARM)
    window("disable_peak_a", "max", "isupply", (DISABLE, WARM[0]))
    for net, vector in (("vbg", f"v({INTERNAL['vbg']})"), ("vr", f"v({INTERNAL['vr']})"), ("ref", f"v({INTERNAL['ref']})")):
        window(f"enabled_{net}_v", "avg", vector, IDLE)
        window(f"warm_standby_{net}_v", "avg", vector, WARM)
    window("standby_out_min_v", "min", "v(out)", (DISABLE, ENABLE_B))
    window("standby_out_max_v", "max", "v(out)", (DISABLE, ENABLE_B))
    window("standby_out_end_v", "avg", "v(out)", (ENABLE_B - 0.5, ENABLE_B))
    window("all_out_max_v", "max", "v(out)", (0, END))
    for label, enable, stop in (("recovery_a", ENABLE_A, DISABLE), ("recovery_b", ENABLE_B, END)):
        start = enable - 0.1
        optional.append(f"{label}_enter_s")
        lines.append(f"meas tran {label}_enter_s trig v(en) val={point.vin / 2:.6g} rise=1 td={start:g}u "
                     f"targ v(out) val={BAND[0]:g} rise=1 td={start:g}u")
        for probe in RECOVERY_PROBES_US:
            for op in ("min", "max"):
                window(f"{label}_{probe:g}us_{op}_v", op, "v(out)", (enable + probe, stop))
        window(f"{label}_peak_v", "max", "v(out)", (enable, stop))
    return required, optional, lines


def deck(point, models, step_ns=STEP_NS):
    """One self-contained deck: (deck text, terminal pairs, required keys, optional keys)."""
    netlist = generate()
    dut = "xdut vdd 0 en out pgood charge_pump"
    pairs = TerminalPairs.of(netlist, dut, reverse_pnp=True)
    required, optional, lines = measurements(point)
    nodes = sorted(set(pairs.nodes) | {"en", "vdd", "out", "pgood", *INTERNAL.values()})
    commands = [
        ".control", "set numdgt=10",
        "save " + " ".join(voltage(n) for n in nodes) + " i(vinput)",
        f"tran {step_ns}n {END:g}u 0 {step_ns}n",
        "let end_time = vecmax(time)", "print end_time",
        *lines, *pairs.lines, "quit", ".endc", ".end",
    ]
    params = (f"input_v={point.vin}", "wire_c=5f", "delay_side=8u")
    text = "\n".join([*corner_header("Generated GF180D charge pump: EN-low standby and recovery", point, models,
                                     params=params), netlist, dut, *stimulus(point.vin), *commands]) + "\n"
    return text, pairs, {"end_time", *required} | pairs.keys, set(optional)


def parse(point, step_ns, pairs, required, optional, output):
    try:
        result = read_measurements(output, required, optional)
    except ValueError as exc:
        raise ValueError(f"Incomplete {point.key()} generated standby transient: {exc}") from exc
    if not math.isclose(result["end_time"], END * 1e-6):
        raise ValueError(f"Incomplete {point.key()} transient, end_time {result['end_time']}\n{output[-700:]}")
    row = {"point": point.key(), "step_ns": step_ns, "measurements": result, **stress(pairs, result)}
    return {**row, **verdict(row)}


def probe(vin, temp=25, step_ns=STEP_NS, keep=None):
    """Run one corner locally (a probe, never the grid) and return its row."""
    point = Point("typical", "typical", "typical", "typical", temp, vin)
    models = str(verify_pdk(MODEL_SHA).model_lib.parent)
    text, pairs, required, optional = deck(point, models, step_ns)
    folder = keep or tempfile.mkdtemp(prefix="standby-gen-probe-")
    Path(folder).mkdir(parents=True, exist_ok=True)
    log = run_spice(text, Path(folder), shutil.which("ngspice"))
    return parse(point, step_ns, pairs, required, optional, log), folder


def unit(point, step_ns=STEP_NS):
    text, pairs, required, optional = deck(point, MODELS, step_ns)
    return {
        "id": f"standby-gen-{slug(point, step_ns)}", "point": point.key(), "step_ns": step_ns, "text": text,
        "parse": lambda folder, log: parse(point, step_ns, pairs, required, optional, log),
        "inputs": [], "outputs": [], "timeout_s": UNIT_TIMEOUT_S,
    }


def plan(full=False):
    """The sentinel corners (default) or the 135-corner S9 grid, one deck each."""
    points = s9_points() if full else list(SENTINEL_POINTS.values())
    return [unit(p) for p in points]


def render(destination, full=False):
    """Write the deck list for ``klt sim --backend batch`` into ``destination``."""
    return render_deck_request(destination, plan(full), timeout_s=UNIT_TIMEOUT_S, job_timeout_s=JOB_TIMEOUT_S,
                               max_concurrent_jobs=MAX_CONCURRENT_JOBS)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("probe", "render"))
    parser.add_argument("paths", type=Path, nargs="*")
    parser.add_argument("--vin", type=float, default=3.30)
    parser.add_argument("--temp", type=int, default=25)
    parser.add_argument("--full", action="store_true", help="render: the 135-corner grid instead of the sentinels")
    args = parser.parse_args(argv)
    if args.command == "render":
        print(f"{len(render(args.paths[0], args.full)['decks'])} decks in {args.paths[0] / 'decks'}")
        return
    row, folder = probe(args.vin, args.temp, keep=args.paths[0] if args.paths else None)
    print(json.dumps({"measurements": row["measurements"], "verdict": verdict(row),
                      "exceedances": row["exceedances"]}, indent=2))
    print(f"deck and log kept in {folder}")


if __name__ == "__main__":
    main()
