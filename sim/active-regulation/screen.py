"""Measure the physical shunt and LDO with the existing charge-pump core, using ngspice 46."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from hashlib import sha256
from itertools import product
import json
import math
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from harness import pdk  # noqa: E402,F401
from harness.ngspice_screen import preflight, read_measurements, run_spice  # noqa: E402
from harness.terminal_stress import TERMINALS, TerminalPairs, voltage  # noqa: E402

ORIGINAL = HERE.parent / "clock-cap-screen" / "candidate.spice"
REGULATORS = HERE / "regulators.spice"
MODEL_SHA = json.loads((ORIGINAL.parent / "records/capacitance.json").read_text())[
    "model_sha256"
]
MOS = ("typical", "ff", "ss", "fs", "sf")
MIM = ("typical", "ff", "ss")
TEMPS = (-40, 25, 125)
VINS = (2.97, 3.30, 3.63)
SHUNT_BIASES_MA = (5, 15, 30)
FREQ_HZ = (1e3, 1e5, 1e6, 1e7, 1e8, 3e8)
#: The proposed S6 bound the reverse PNP emitter-base junction is scored against,
#: the value topology-compare/compare.py scores it with (PR #6,
#: spec/0001-target-spec.md @ 06ee017). Not a spec row of this record.
PNP_REVERSE_MAX_V = 3.63


@dataclass(frozen=True)
class Point:
    mos: str
    mim: str
    res: str
    bjt: str
    temp: int
    vin: float

    def key(self):
        return f"{self.mos}/{self.mim}/{self.res}/{self.bjt}/{self.temp}C/{self.vin}V"


def points(missing_mims=False):
    for mos, temp, vin in product(MOS, TEMPS, VINS):
        passive = mos if mos in ("ss", "ff") else "typical"
        # Exercise all three MIM corners at every S8 high-input hot/cold condition.
        mims = MIM if vin == 3.63 and temp != 25 else (passive,)
        if missing_mims:
            mims = tuple(mim for mim in MIM if mim not in mims)
        for mim in mims:
            yield Point(mos, mim, passive, passive, temp, vin)


def replace_once(text, old, new):
    if text.splitlines().count(old) != 1:
        raise ValueError(f"Expected one parent circuit line: {old}")
    return text.replace(old, new)


def integrated():
    core = replace_once(
        ORIGINAL.read_text(),
        "* S8 control: externally ideal 5.45 V shunt reference and a 1 ohm on-slope.",
        "* Output feedback and shunt current probe.",
    )
    core = replace_once(
        core,
        "vdriver vr 0 {driver_v}",
        "xdrv vin ref drv regdriver\nvdriver drv vr 0\nxref vin ref bandgap",
    )
    return replace_once(
        core,
        "bshunt out 0 i={clamp_on*max(v(out)-5.45,0)}",
        "vshunt out sh 0\nxsh vin ref sh regshunt",
    )


def header(point, models):
    return "\n".join(
        [
            "Feedback-controlled GF180D charge pump",
            f'.include "{models}/design.ngspice"',
            *(
                f'.lib "{models}/sm141064.ngspice" {section}'
                for section in (
                    point.mos,
                    "mimcap_" + point.mim,
                    "res_" + point.res,
                    "bjt_" + point.bjt,
                )
            ),
            f".temp {point.temp}",
            f".param input_v={point.vin} driver_v={point.vin} wire_c=5f delay_side=8u",
            ".options method=gear maxord=2",
            REGULATORS.read_text(),
        ]
    )


def grouped_stress(pairs, result):
    """Remove the printed extrema from parsed measurements and group them by device family.

    ``pairs`` must have been derived with ``reverse_pnp=True``: the PNP
    base-emitter junction is scored against the proposed S6 reverse bound and
    an exceedance names the most reverse-biased instance. That is the one
    family this screen scores, so ``exceedances`` holds ``eb_reverse`` entries
    alone and is not the whole-S6 verdict ``compare.stress`` returns; the MOS
    and MIM groups are retained unscored, as the committed records have them.
    """
    extrema = pairs.extrema(result)

    def values(a, b):
        return (0.0, 0.0) if a == b else extrema[a, b]

    groups = {}
    for name, (model, nets) in pairs.devices.items():
        group = groups.setdefault(model[5:], {})
        for label, a, b in TERMINALS:
            lo, hi = values(nets[a], nets[b])
            metrics = {label: max(abs(lo), abs(hi))}
            if label in ("db", "sb"):
                metrics[label + "_forward"] = hi if model.startswith("p") else -lo
            for k, v in metrics.items():
                if k not in group or v > group[k][0]:
                    group[k] = [v, name]
    max_mim = max(
        (max(abs(x) for x in values(*nets)), name) for name, nets in pairs.caps.items()
    )
    max_be = max(
        (values(nets[2], nets[1])[1], name) for name, nets in pairs.bipolar.items()
    )
    max_reverse = max(
        (values(nets[1], nets[2])[1], name) for name, nets in pairs.bipolar.items()
    )
    exceedances = []
    if max_reverse[0] > PNP_REVERSE_MAX_V:
        exceedances.append({"instance": max_reverse[1], "model": "pnp_05p00x05p00",
                            "metric": "eb_reverse", "value_v": max_reverse[0],
                            "bound_v": PNP_REVERSE_MAX_V})
    return {"mos_v": groups, "max_mim_v": max_mim, "max_pnp_eb_v": max_be,
            "max_pnp_be_v": max_reverse, "exceedances": exceedances}


def deck(point, models, step_ns=0.2, ramp=False, variant=None):
    """One self-contained 24 µs deck: (deck text, terminal pairs, required keys, optional keys).

    ``models`` is the ngspice model directory the header includes, a local
    path for a probe or ``$PDK_ROOT/<variant>/libs.tech/ngspice`` for the fleet.
    """
    circuit = integrated()
    if variant == "open_shunt":
        circuit = replace_once(circuit, "xsh vin ref sh regshunt", "rprobe sh 0 1t")
    elif variant == "prescribed_driver":
        # Reuse the exact low-input driver supply from the parent experiment.
        if point.vin != 2.97:
            raise ValueError("This control compares the 2.97 V dropout corner")
        circuit = replace_once(
            circuit, "xdrv vin ref drv regdriver", "vforced drv 0 2.97"
        )
    elif variant == "one_ns_load":
        circuit = replace_once(
            circuit,
            "iload out 0 pwl(0 0 2u 0 12u 10m 22u 10m 22.1u 0)",
            "iload out 0 pwl(0 0 2u 0 2.001u 10m 22u 10m 22.1u 0)",
        )
    elif variant is not None:
        raise ValueError(f"Unknown control {variant}")
    if ramp:
        circuit = replace_once(
            circuit, "vinput vin 0 {input_v}", "vinput vin 0 pwl(0 0 1u {input_v})"
        )
        circuit = replace_once(
            circuit,
            "ven en 0 pwl(0 0 100n 0 102n {driver_v})",
            "ven en 0 pwl(0 0 1.5u 0 1.502u {driver_v})",
        )
    pairs = TerminalPairs.of(REGULATORS.read_text(), circuit, reverse_pnp=True)
    nodes = sorted(set(pairs.nodes) | {"clk", "out", "vr", "ref", "vin"})
    commands = [
        ".control",
        "set numdgt=10",
        "save "
        + " ".join(voltage(n) for n in nodes)
        + " i(vinput) i(vshunt) i(vdriver) i(vbody1) i(vbody2)",
        f"tran {step_ns}n 24u 0 {step_ns}n",
        "let end_time = vecmax(time)",
        "print end_time",
    ]
    required = {"end_time"} | pairs.keys
    periods = ("before", "ramp", "load", "settled", "release")
    windows = ((1.75, 2), (2, 12), (12, 22), (20, 22), (22, 24))
    for period, (lo, hi) in zip(periods, windows):
        for net in ("out", "vr", "ref"):
            for op in ("min", "max"):
                key = f"{period}_{net}_{op}"
                commands.append(f"meas tran {key} {op} v({net}) from={lo}u to={hi}u")
                required.add(key)
    for net in ("out", "ref", "vr"):
        key = "all_" + net + "_max"
        commands += [f"let {key} = vecmax(v({net}))", f"print {key}"]
        required.add(key)
    for label, expression in (
        ("shunt_a", "i(vshunt)"),
        ("input_a", "-i(vinput)"),
        ("driver_a", "i(vdriver)"),
        ("shunt_w", "v(out)*i(vshunt)"),
    ):
        commands.append(f"let sample = {expression}")
        for key, start, end in (("loaded", 20, 22), ("unloaded", 23.5, 24)):
            name = key + "_" + label
            commands.append(f"meas tran {name} avg sample from={start}u to={end}u")
            required.add(name)
    # A fully completed transient with insufficient clock crossings is a measured failure.
    optional = set()
    for net in ("clk", "clkb"):
        name = "twenty_" + net
        commands.append(
            f"meas tran {name} trig v({net}) val=1.3 rise=2 td=20u targ v({net}) val=1.3 rise=22 td=20u"
        )
        optional.add(name)
    commands += [*pairs.lines, "quit", ".endc", ".end"]
    return "\n".join([header(point, models), circuit, "\n".join(commands)]) + "\n", pairs, required, optional


def parse(point, step_ns, ramp, variant, pairs, required, optional, output):
    """Parse one run's log into its record row; an incomplete transient raises ``ValueError``."""
    try:
        result = read_measurements(output, required, optional)
    except ValueError as exc:
        raise ValueError(f"Incomplete {point.key()} transient: {exc}") from exc
    if not math.isclose(result["end_time"], 24e-6):
        raise ValueError(
            f"Incomplete {point.key()} transient, end_time {result['end_time']}\n"
            f"{output[-700:]}"
        )
    return {
        "point": point.key(),
        "step_ns": step_ns,
        "supply_ramp": ramp,
        **({"variant": variant} if variant is not None else {}),
        "measurements": result,
        **grouped_stress(pairs, result),
    }


def transient(point, models, ngspice, step_ns=0.2, ramp=False, variant=None):
    """Run one deck locally (a probe, never the grid) and parse its log."""
    text, pairs, required, optional = deck(point, models, step_ns, ramp, variant)
    with tempfile.TemporaryDirectory() as tmp:
        output = run_spice(text, Path(tmp), ngspice)
    return parse(point, step_ns, ramp, variant, pairs, required, optional, output)


def cases(suite):
    """The ``(point, step_ns, supply_ramp, variant)`` transients of one suite, in record order."""
    if suite == "smoke":
        return [(Point("typical", "typical", "typical", "typical", 25, 3.3), 0.2, False, None)]
    if suite == "controls":
        return [
            (Point("ff", "ff", "ff", "ff", -40, 3.63), 0.1, False, None),
            (Point("ss", "ff", "ss", "ss", 125, 2.97), 0.1, False, None),
            (Point("typical", "typical", "typical", "typical", 25, 3.3), 0.1, True, None),
            (Point("ss", "ff", "ff", "ff", 125, 2.97), 0.2, False, None),
            (Point("ff", "ss", "ss", "ss", -40, 3.63), 0.2, False, None),
        ]
    if suite == "isolation":
        cold, hot = Point("ff", "ff", "ff", "ff", -40, 3.63), Point("ss", "ss", "ss", "ss", 125, 2.97)
        return [
            (cold, 0.2, False, "open_shunt"),
            (hot, 0.2, False, "prescribed_driver"),
            (cold, 0.2, False, "one_ns_load"),
            (hot, 0.2, False, "one_ns_load"),
        ]
    if suite not in ("pvt", "mim-cross"):
        raise ValueError(f"Unknown suite {suite}")
    return [(p, 0.2, False, None) for p in points(missing_mims=suite == "mim-cross")]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=("pvt", "mim-cross", "controls", "smoke", "isolation"))
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    models, device = preflight(parser, args.jobs, MODEL_SHA)
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        rows = list(
            pool.map(lambda t: transient(t[0], models, device, t[1], t[2], t[3]), cases(args.suite))
        )
    print(
        json.dumps(
            {
                "ngspice": 46,
                "model_sha256": MODEL_SHA,
                "core_sha256": sha256(ORIGINAL.read_bytes()).hexdigest(),
                "regulator_sha256": sha256(REGULATORS.read_bytes()).hexdigest(),
                "order": "MOS/MIM/resistor/bipolar/temperature/input",
                "records": rows,
            },
            indent=2,
            allow_nan=False,
        )
    )


if __name__ == "__main__":
    main()
