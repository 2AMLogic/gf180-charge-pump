"""Emit the 5 V design netlist with the EN-low bias cut (#144, #152), as an opt-in option.

``generate_netlist.py`` and the committed ``design/charge_pump.spice`` do not carry the cut.
It lives in this separate module because committed records bind ``generate_netlist.py`` by
hash. The cut is applied as exact-line edits to that generator's output.

    python3 design/generate_netlist_en_low_cut.py --output PATH           write the netlist
    python3 design/generate_netlist_en_low_cut.py --output PATH --check   exit 3 on drift
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate_netlist as generator

#: The EN-low bias cut (#144, off by default; ported by #152 from sim/active-regulation/standby.py's
#: ``REGULATOR_EDITS``/``CIRCUIT_EDITS``/``ADDED``): exact-line edits of the regulator
#: block text, applied only to the 5 V netlist (the committed netlist and the HV variant keep the
#: ungated blocks).
#: The bandgap, its OTA tail and both ``otan`` error amplifiers take their source from a
#: gated rail ``vbg`` behind a 3.3 V PMOS header with bodies left on VIN. The shunt error
#: amplifier is powered from ``vr`` already, so ``vbg`` is not routed to it: it follows
#: the driver rail, which collapses with the pass gate pulled up.
CUT_REGULATOR_EDITS = (
    (".subckt ota plus minus out vin vss params: tail=6", ".subckt ota plus minus out vin vbg vss params: tail=6"),
    ("xtail vin s vss poly units={tail}", "xtail vbg s vss poly units={tail}"),
    (".subckt bandgap vin ref vss", ".subckt bandgap vin vbg ref vss"),
    ("xctl small ptat err vin vss ota tail=10", "xctl small ptat err vin vbg vss ota tail=10"),
    ("xpd gate err vin vin mp3 width=8u len=1u", "xpd gate err vbg vin mp3 width=8u len=1u"),
    ("xp1 small gate vin vin mp3 width=8u len=2u", "xp1 small gate vbg vin mp3 width=8u len=2u"),
    ("xp2 ptat gate vin vin mp3 width=8u len=2u", "xp2 ptat gate vbg vin mp3 width=8u len=2u"),
    ("xp3 ref gate vin vin mp3 width=8u len=2u", "xp3 ref gate vbg vin mp3 width=8u len=2u"),
    (".subckt otan plus minus out vin vss params: tail=1.5", ".subckt otan plus minus out vin vbg vss params: tail=1.5"),
    ("xp1 m m vin vin mp3 width=60u len=1u", "xp1 m m vbg vin mp3 width=60u len=1u"),
    ("xp2 out m vin vin mp3 width=60u len=1u", "xp2 out m vbg vin mp3 width=60u len=1u"),
    (".subckt regdriver vin ref vr vss", ".subckt regdriver vin vbg en en_n ref vr vss"),
    ("xerr fb ref pg vin vss otan tail=1.25", "xerr fb ref apg vin vbg vss otan tail=1.25"),
    ("xpass vr pg vin vin mp3 width=40u len=.28u copies=40",
     ("xsw pg en_n apg vin mp3 width=20u len=.6u\n"
      "xpass vr pg vin vin mp3 width=40u len=.28u copies=40\n"
      "xpup pg en vin vin mp3 width=40u len=.6u")),
    ("xerr fb ref gate vr vss otan tail=.8", "xerr fb ref gate vr vr vss otan tail=.8"),
)


#: The top-level half of the cut: the EN inverter and RC sequencing node, the delayed ring
#: enable, the PMOS header and its bleed, and the rewired bias and oscillator instances.
CUT_TOP_EDITS = (
    ("xref vdd ref vss bandgap",
     ("* EN-low bias cut (#144): the bias leads the ring on both EN edges through an RC on the\n"
      "* inverted EN; a PMOS header switches the bias rail vbg (bodies kept on VIN) and a\n"
      "* 1 MOhm bleed defines that rail with EN low. The ring sees the delayed enable en_d.\n"
      "xinvn en en_n0 vdd vss inv3\n"
      "xrn en_n0 en_n vss poly units=470\n"
      "xbyp en_n en_n en_n0 vdd mp3 width=10u len=.6u\n"
      f"xcn en_n vss {generator._mim('40u', 2)}\n"
      "xendel en_n en_d vdd vss inv3 copies=5\n"
      "xhdr vbg en_n vdd vdd mp3 width=40u len=.28u copies=24\n"
      "xpdn vbg vss vss poly units=1000\n"
      "xref vdd vbg ref vss bandgap")),
    ("xdrv vdd ref vr vss regdriver", "xdrv vdd vbg en en_n ref vr vss regdriver"),
    ("xosc en vr cfa_clk cfb_clk vss oscillator", "xosc en_d vr cfa_clk cfb_clk vss oscillator"),
)


def _apply(text: str, edits: tuple) -> str:
    """Apply exact-text ``edits``; each must match exactly once."""
    for old, new in edits:
        if text.count(old) != 1:
            raise ValueError(f"EN-low cut edit does not match exactly once: {old!r}")
        text = text.replace(old, new)
    return text


def netlist() -> str:
    """The committed 5 V netlist with the EN-low bias cut."""
    return _apply(generator.netlist(), CUT_REGULATOR_EDITS + CUT_TOP_EDITS)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, required=True, help="netlist path (never a committed netlist)")
    parser.add_argument("--check", action="store_true", help="compare PATH with a fresh generation, exit 3 on drift")
    args = parser.parse_args(argv)
    if args.output.resolve() in (generator.NETLIST.resolve(), generator.NETLIST_HV.resolve()):
        parser.error("--output must not be a committed netlist")
    if args.check:
        if not args.output.is_file():
            print(f"{args.output}: missing", file=sys.stderr)
            return 2
        if args.output.read_text() != netlist():
            print(f"{args.output}: differs from a fresh generation", file=sys.stderr)
            return 3
        print(f"{args.output}: matches")
        return 0
    args.output.write_text(netlist())
    print(f"wrote {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
