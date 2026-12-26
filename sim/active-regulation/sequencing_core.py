"""The EN sequencing core of the opt-in EN-low cut at one corner: where the start-up delay goes (#152).

``entry_hold.py`` measures the option's start-up on the full design; this bench isolates the
first half of it, the part that needs no pump. It keeps the option's netlist alone: its EN
inverter, RC, delayed-enable inverter, header and rail bleed, and the bandgap with its OTA, and
loads the gated rail with a resistor standing in for the two error amplifiers' share of the bias
(430 µA at nominal, ``spec/0002`` §2). EN rises into that, and the deck reports when each node
first reaches a level after the EN edge: the header conducting (the rail at 0.5 V), the bandgap's
reference rising, the ring enable ``en_d``, and the rail's minimum at the edge. A thinner RC is the option's open question (issue #152), so the
resistor's squares are a parameter; 470 is the generated cut.

One deck runs in seconds and is a local probe by design; it is not a record and runs no grid.

    python3 sim/active-regulation/sequencing_core.py probe --rc 470
    python3 sim/active-regulation/sequencing_core.py probe --rc 47 --mos ss --mim ss --temp -40 --vin 2.97
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM = HERE.parent
ROOT = SIM.parent
sys.path.insert(0, str(ROOT / "design"))
sys.path.insert(0, str(SIM))
import generate_netlist_en_low_cut as option  # noqa: E402
from harness.ngspice_screen import MODEL_SHA, Point, corner_header, read_measurements, run_spice, verify_pdk  # noqa: E402

#: The subcircuits the core keeps from the option's netlist, in netlist order.
BLOCKS = ("inv3", "poly", "mp3", "mn3", "ota", "bandgap")
#: The core's instances at the top level of the option's netlist, by prefix: the EN inverter, the
#: RC resistor and capacitor, the rail's charge diode, the delayed enable, the header and the bleed.
DEVICES = ("xinvn", "xrn", "xcn", "xbyp", "xendel", "xhdr", "xpdn")
#: The rail load standing in for the driver and shunt error amplifiers: 740 µA minus the
#: bandgap's 303 µA at 3.3 V, as a resistor to ground.
BIAS_LOAD_OHMS = 3.3 / 430e-6
#: EN rises at this time (µs); the deck runs to twice the generated RC's ring release.
ENABLE_US = 1.0
STOP_US = 12.0
#: Levels after the EN edge: (key, node, volts). ``half`` is half the input.
RISES = (
    ("en_n_half", "en_n", "half"), ("en_d", "en_d", "half"),
    ("vbg_0v5", "vbg", 0.5), ("vbg_1v5", "vbg", 1.5), ("vbg_2v5", "vbg", 2.5),
    ("ref_0v5", "ref", 0.5), ("ref_1v", "ref", 1.0), ("ref_1v15", "ref", 1.15), ("ref_1v19", "ref", 1.19),
)
NODES = ("en", "vdd", "vbg", "ref", "en_n0", "en_n", "en_d", "xref.gate", "xref.err", "xref.small", "xref.ptat")
#: Whole-run and settled windows (µs): the rail's minimum and the reference's maximum anywhere, then both settled.
WINDOWS = (("vbg_min", "min", "vbg", (0.0, STOP_US)), ("ref_max", "max", "ref", (0.0, STOP_US)),
           ("ref_end", "avg", "ref", (STOP_US - 0.5, STOP_US)), ("vbg_end", "avg", "vbg", (STOP_US - 0.5, STOP_US)))


def blocks(netlist):
    """Every ``.subckt`` of ``netlist`` by name."""
    return {m.group(1): m.group(0) for m in re.finditer(r"(?ms)^\.subckt (\w+)[^\n]*\n(.*?)^\.ends", netlist)}


def core(netlist, rc_squares):
    """The core as deck lines: the kept subcircuits, the option's sequencing devices with the RC at
    ``rc_squares``, and the bandgap across the gated rail. The core's ground pin is node 0 here.

    The instances are the option's own lines, so the core is the generated cut and not a copy of it.
    """
    text = option.netlist() if netlist is None else netlist
    top = text[text.index(".subckt charge_pump_core "):].split(".ends")[0].splitlines()
    def line(prefix):
        found = [l for l in top if l.startswith(prefix + " ")]
        if len(found) != 1:
            raise ValueError(f"the core needs exactly one {prefix} instance")
        return found[0]
    rc = line("xrn")
    if rc.count("units=470") != 1:
        raise ValueError("the RC resistor is not the generated 470 squares")
    devices = [rc.replace("units=470", f"units={rc_squares:g}")] + [line(p) for p in DEVICES if p != "xrn"]
    dut = [*devices, "xref vdd vbg ref vss bandgap"]
    return [*[blocks(text)[name] for name in BLOCKS],
            *(" ".join("0" if t == "vss" else t for t in l.split()) for l in dut)]


def point_of(vin=3.30, mos="typical", mim="typical", temp=25):
    """The corner: resistor and bipolar sections follow the MOS section, as the screens' corners do."""
    passive = mos if mos in ("ff", "ss") else "typical"
    return Point(mos, mim, passive, passive, temp, vin)


def deck(point, models, rc_squares):
    """One self-contained deck: ``(text, required, optional)``."""
    vin = point.vin
    stimulus = [f"vinput vdd 0 {vin:g}",
                f"ven en 0 pwl(0 0 {ENABLE_US:g}u 0 {ENABLE_US + 0.002:g}u {vin:g})", f"rl vbg 0 {BIAS_LOAD_OHMS:.6g}"]
    required, optional, lines = [], [], []
    for key, node, level in RISES:
        value = vin / 2 if level == "half" else level
        optional.append(f"t_{key}")
        lines.append(f"meas tran t_{key} WHEN v({node})={value:g} {'FALL' if key == 'en_n_half' else 'RISE'}=1 "
                     f"TD={ENABLE_US:g}u")
    for key, op, node, (lo, hi) in WINDOWS:
        required.append(key)
        lines.append(f"meas tran {key} {op.upper()} v({node}) from={lo:g}u to={hi:g}")
    commands = [".control", "set num_threads=1", "set numdgt=10", "save " + " ".join(f"v({n})" for n in NODES),
                f"tran 0.2n {STOP_US:g}u 0 0.2n", "let end_time = vecmax(time)", "print end_time",
                *lines, "quit", ".endc", ".end"]
    text = "\n".join([*corner_header("EN-low cut: sequencing core", point, models), *core(None, rc_squares), *stimulus, *commands])
    return text + "\n", {"end_time", *required}, optional


def timeline(result):
    """The measured levels as microseconds after the EN edge, with the settled and extremal readings."""
    return {
        "after_en_us": {key: None if result[f"t_{key}"] is None else (result[f"t_{key}"] - ENABLE_US * 1e-6) * 1e6
                        for key, _, _ in RISES},
        "vbg_min_v": result["vbg_min"], "ref_max_v": result["ref_max"],
        "ref_settled_v": result["ref_end"], "vbg_settled_v": result["vbg_end"],
    }


def probe(rc_squares=470, vin=3.30, mos="typical", mim="typical", temp=25, keep=None):
    """Run one corner locally and return ``(timeline, folder)``."""
    point = point_of(vin, mos, mim, temp)
    models = str(verify_pdk(MODEL_SHA).model_lib.parent)
    text, required, optional = deck(point, models, rc_squares)
    folder = Path(keep) if keep else Path(tempfile.mkdtemp(prefix="sequencing-core-"))
    folder.mkdir(parents=True, exist_ok=True)
    log = run_spice(text, folder, shutil.which("ngspice"), label=f"sequencing core {point.key()} rc {rc_squares:g}")
    return timeline(read_measurements(log, required, optional)), folder


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("probe",))
    parser.add_argument("paths", type=Path, nargs="*")
    parser.add_argument("--rc", type=float, default=470, help="the sequencing resistor's squares (470 as generated)")
    parser.add_argument("--vin", type=float, default=3.30)
    parser.add_argument("--mos", default="typical")
    parser.add_argument("--mim", default="typical")
    parser.add_argument("--temp", type=int, default=25)
    args = parser.parse_intermixed_args(argv)
    result, folder = probe(args.rc, args.vin, args.mos, args.mim, args.temp, keep=args.paths[0] if args.paths else None)
    print(json.dumps(result, indent=2))
    print(f"deck and log kept in {folder}")


if __name__ == "__main__":
    main()
