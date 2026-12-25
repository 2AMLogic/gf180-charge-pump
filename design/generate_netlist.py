"""Generate design/charge_pump.spice, the selected charge-pump design netlist.

The selected topology (design/topology-selection.md) is a cross-coupled
voltage doubler fed by an enabled three-stage ring oscillator through tapered
3.3 V clock drivers on a regulated rail, with a GF180D bandgap, a PMOS
series-pass regulator for the driver rail, a 6 V NMOS output shunt with a
feedback divider, and a PGOOD comparator. Device lines descend from the
simulated candidates in sim/clock-cap-screen/candidate.spice and
sim/active-regulation/regulators.spice; the measured differences are listed
in design/topology-selection.md.

    python3 design/generate_netlist.py           rewrite design/charge_pump.spice
    python3 design/generate_netlist.py --check   exit 0 only when the committed
                                                 file is byte-identical to a
                                                 fresh in-memory generation

MOS pin order is drain, gate, source, body. Resistor pins are n1, n2,
substrate; MIM pins are top, bottom; PNP pins are collector, base, emitter.
Every subcircuit takes its ground as a pin so the top level exposes the
supplies explicitly (no global node inside the design).

Top-level interfaces:

    charge_pump       vdd vss en vout pgood
        on-die configuration: the flying banks and the reservoir are MIM
        instances inside the subcircuit
    charge_pump_core  vdd vss en vout pgood cfa cfa_clk cfb cfb_clk
        external-capacitor configuration: the same core, with the flying
        plates exposed (cfa/cfb boosted plates, cfa_clk/cfb_clk clock plates)
        so a host can fit the capacitors off die; the reservoir is then an
        external capacitor between the vout and vss pins

The high-voltage variant (issue #147, design/topology-selection-hv.md) is
the second design this file emits, beside and independent of the 5 V one:

    python3 design/generate_netlist.py --hv           rewrite design/charge_pump_hv.spice
    python3 design/generate_netlist.py --hv --check   exit 0 only when that file is
                                                      byte-identical to a fresh
                                                      generation

    charge_pump_hv    vdd vss en vout pgood
        a three-stage cascade of cross-coupled doublers on one clock: the 5 V
        core (6 V devices) feeding two all-PMOS stages on pfet_10v0_asym with
        their wells on the stage output, the stage-3 and reservoir MIM units
        stacked two in series, a bandgap-referenced shunt on the intermediate
        node and a second one on the output, so VOUT is a parameter (HV
        'target_v') rather than a redesign

The HV file shares the 5 V device wrappers, bandgap, driver-rail LDO,
error amplifier and oscillator subcircuits verbatim from this module; only
its pump stages, the two shunt dividers and the PGOOD divider differ. The 5 V
netlist() output is unchanged by the HV mode.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
NETLIST = HERE / "charge_pump.spice"
NETLIST_HV = HERE / "charge_pump_hv.spice"

DESIGN = {
    # Pump switches: 6 V devices, 0.7 um channel. NMOS recharge the flying
    # plates from VDD; PMOS deliver them to VOUT (bodies tied to VOUT).
    "switch_n_w": "40u",
    "switch_p_w": "80u",
    "switch_fingers": 10,
    # Capacitors: 40 x 40 um M4/M5 MIM units (cap_mim_2f0, 2 fF/um2).
    # The 221-unit split measured in sim/clock-cap-screen and
    # sim/active-regulation: 56 + 56 flying, 109 reservoir. The plate
    # parasitic is the assumed 1 % nominal bottom-plate loading of a bank.
    "cap_unit_side": "40u",
    "flying_units": 56,
    "reservoir_units": 109,
    "plate_parasitic": "1.8004p",
    # Enabled ring oscillator: NAND-gated, 8 x 8 um MIM timing capacitors and
    # an assumed 5 fF wire load per stage; driver taper 5 -> 30 copies.
    "delay_side": "8u",
    "wire_c": "5f",
    "driver_taper": 5,
    "driver_copies": 30,
    # Output shunt feedback divider (high-voltage poly, squares). 31.5 keeps
    # the 1 ns 10 mA -> 0 release below 5.5 V; the 32-square value peaked at
    # 5.50468 V (sim/active-regulation/records/cold-start.json).
    "shunt_hi_squares": "31.5",
    "shunt_lo_squares": 10,
    # PGOOD divider (high-voltage poly, squares): the comparator trips when
    # VOUT x lo/(hi+lo) = ref. With the bandgap spanning 1.185-1.253 V over
    # the 135 corners, 284:100 keeps the trip point at or above 4.55 V at the
    # lowest reference, so PGOOD is never high while VOUT is below 4.5 V.
    "pgood_hi_squares": 284,
    "pgood_lo_squares": 100,
}

MIM = "cap_mim_2f0_m4m5_noshield"


def _mim(side, multi=1):
    tail = f" m={multi}" if multi != 1 else ""
    return f"{MIM} c_length={side} c_width={side}{tail}"


def _device_wrappers() -> list[str]:
    return [
        "* ---- device wrappers ------------------------------------------------",
        "* 6 V devices, 0.7 um channel, 0.18 um diffusion extensions.",
        ".subckt n6 d g s b params: w=4u fingers=1",
        ("xm d g s b nfet_06v0 w={w} l=0.7u m={fingers} ad={w*0.18u} as={w*0.18u} "
         "pd={2*(w+0.18u)} ps={2*(w+0.18u)}"),
        ".ends",
        ".subckt p6 d g s b params: w=8u fingers=1",
        ("xm d g s b pfet_06v0 w={w} l=0.7u m={fingers} ad={w*0.18u} as={w*0.18u} "
         "pd={2*(w+0.18u)} ps={2*(w+0.18u)}"),
        ".ends",
        ".subckt inv6 a z vp vss",
        "xn z a vss vss n6",
        "xp z a vp vp p6",
        ".ends",
        "* 3.3 V CMOS inverter, 0.28 um channel.",
        ".subckt inv3 a z vp vss params: copies=1",
        "xn z a vss vss nfet_03v3 w=10u l=0.28u m={copies} ad=1.8p as=1.8p pd=20.36u ps=20.36u",
        "xp z a vp vp pfet_03v3 w=20u l=0.28u m={copies} ad=3.6p as=3.6p pd=40.36u ps=40.36u",
        ".ends",
        ".subckt mn3 d g s b params: width=8u len=0.6u copies=1",
        ("xt d g s b nfet_03v3 w={width} l={len} m={copies} ad={width*.18u} as={width*.18u} "
         "pd={2*(width+.18u)} ps={2*(width+.18u)}"),
        ".ends",
        ".subckt mp3 d g s b params: width=16u len=0.6u copies=1",
        ("xt d g s b pfet_03v3 w={width} l={len} m={copies} ad={width*.18u} as={width*.18u} "
         "pd={2*(width+.18u)} ps={2*(width+.18u)}"),
        ".ends",
        ".subckt n6reg d g s b params: width=10u len=0.7u copies=1",
        ("xt d g s b nfet_06v0 w={width} l={len} m={copies} ad={width*.18u} as={width*.18u} "
         "pd={2*(width+.18u)} ps={2*(width+.18u)}"),
        ".ends",
        "* Poly resistors: 1 kOhm per square; r_length is `units` squares of a 1 um wide resistor.",
        ".subckt poly a b vss params: units=5 wid=1u",
        "xr a b vss ppolyf_u_1k r_width={wid} r_length={units*wid}",
        ".ends",
        ".subckt hpoly a b vss params: units=5 wid=1u",
        "xr a b vss ppolyf_u_1k_6p0 r_width={wid} r_length={units*wid}",
        ".ends",
    ]


def _regulators(d: dict, cut: bool = False) -> list[str]:
    lines = [
        "* ---- bias and regulators --------------------------------------------",
        "* Single-stage PMOS-input OTA with self-biased tail and NMOS mirror.",
        ".subckt ota plus minus out vin vss params: tail=6",
        "xtail vin s vss poly units={tail}",
        "xp1 m plus s vin mp3 width=60u len=2u",
        "xp2 out minus s vin mp3 width=60u len=2u",
        "xn1 m m vss vss mn3 width=30u len=2u",
        "xn2 out m vss vss mn3 width=30u len=2u",
        ".ends",
        "* Three matched mirror sources. Branch two uses an 8:1 emitter array.",
        ".subckt bandgap vin ref vss",
        "xctl small ptat err vin vss ota tail=10",
        "xpd gate err vin vin mp3 width=8u len=1u",
        "xnd gate err vss vss mn3 width=8u len=1u",
        "* The DC gate bleed supplies a continuous startup path.",
        "xstart gate vss vss poly units=700",
        "xp1 small gate vin vin mp3 width=8u len=2u",
        "xp2 ptat gate vin vin mp3 width=8u len=2u",
        "xp3 ref gate vin vin mp3 width=8u len=2u",
        "xsmall vss vss small pnp_05p00x05p00",
        *[f"xlarge{i} vss vss big pnp_05p00x05p00" for i in range(8)],
        "xout vss vss vf pnp_05p00x05p00",
        "xr1 ptat big vss poly units=5",
        "xr2 ref vf vss poly units=48",
        f"xcomp err gate {_mim(d['cap_unit_side'], 2)}",
        f"xdec ref vss {_mim('26u')}",
        ".ends",
        "* NMOS-input error amplifier: PMOS mirror load from the `vin` pin.",
        ".subckt otan plus minus out vin vss params: tail=1.5",
        "xtail s vss vss poly units={tail}",
        "xn1 m plus s vss mn3 width=36u len=1u",
        "xn2 out minus s vss mn3 width=36u len=1u",
        "xp1 m m vin vin mp3 width=60u len=1u",
        "xp2 out m vin vin mp3 width=60u len=1u",
        ".ends",
        "* Clock supply high-side PMOS LDO (fb = ref at vr = 2.4 x ref) and its",
        "* local GF180D MIM bypass.",
        ".subckt regdriver vin ref vr vss",
        "xtop vr fb vss hpoly units=14",
        "xbot fb vss vss hpoly units=10",
        "xerr fb ref pg vin vss otan tail=1.25",
        f"xcross pg vr {_mim('20u')}",
        "xpass vr pg vin vin mp3 width=40u len=.28u copies=40",
        f"xdec vr vss {_mim(d['cap_unit_side'], 16)}",
        ".ends",
        "* A low-side 6 V NMOS dissipates the excess output current. The feedback",
        f"* divider sets the DC target ({d['shunt_hi_squares']}:{d['shunt_lo_squares']} squares). The",
        "* error amplifier is powered from the regulated driver rail `vr`, not",
        "* VDD, so its 3.3 V devices never see more than vr (<= 2.97 V); powered",
        "* from VDD they reached 3.64875 V drain-body at 3.63 V input.",
        "* Gate-to-output MIM compensates the loop.",
        ".subckt regshunt ref vr vout vss",
        f"xhi vout fb vss hpoly units={d['shunt_hi_squares']}",
        f"xlo fb vss vss hpoly units={d['shunt_lo_squares']}",
        "xerr fb ref gate vr vss otan tail=.8",
        "xclamp vout gate vss vss n6reg width=30u len=.7u copies=40",
        f"xcomp gate vout {_mim(d['cap_unit_side'], 2)}",
        ".ends",
        "* PGOOD: high when VOUT x lo/(hi+lo) exceeds ref. The comparator is",
        "* powered from vr so its 3.3 V devices stay below 3.63 V as well.",
        ".subckt pgood ref vr vout out vss",
        f"xhi vout fb vss hpoly units={d['pgood_hi_squares']}",
        f"xlo fb vss vss hpoly units={d['pgood_lo_squares']}",
        "xn1 pd fb s vss mn3 width=10u len=1u",
        "xn2 m ref s vss mn3 width=10u len=1u",
        "xp1 m m vr vr mp3 width=20u len=1u",
        "xp2 pd m vr vr mp3 width=20u len=1u",
        "xtail s vss vss poly units=60",
        "xinv pd out vr vss inv3",
        ".ends",
    ]
    return _cut_5v(lines) if cut else lines


#: The EN-low bias cut (#144, ported by #152 from sim/active-regulation/standby.py's
#: ``REGULATOR_EDITS``/``CIRCUIT_EDITS``/``ADDED``): exact-line edits of the regulator
#: block text, applied only to the 5 V netlist (the HV variant shares the ungated blocks).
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


def _cut_5v(lines: list[str]) -> list[str]:
    """Apply CUT_REGULATOR_EDITS to the regulator block lines; each edit must match exactly once."""
    text = "\n".join(lines)
    for old, new in CUT_REGULATOR_EDITS:
        if text.count(old) != 1:
            raise ValueError(f"EN-low cut edit does not match exactly once: {old!r}")
        text = text.replace(old, new)
    return text.split("\n")


def _oscillator(d: dict) -> list[str]:
    return [
        "* ---- oscillator and clock drivers -----------------------------------",
        "* An enabled three-stage ring starts from its disabled DC operating point.",
        "* Tapered 3.3 V inverters isolate the timing node and drive both MIM banks.",
        "* cr0..cr2 are assumed wiring loads, not drawn devices.",
        f".subckt oscillator en vr clk clkb vss params: delay_side={d['delay_side']} wire_c={d['wire_c']}",
        "xnand1 r0 r2 nstack vss n6 w=8u",
        "xnand2 nstack en vss vss n6 w=8u",
        "xpand1 r0 r2 vr vr p6",
        "xpand2 r0 en vr vr p6",
        "xring1 r0 r1 vr vss inv6",
        "xring2 r1 r2 vr vss inv6",
        "cr0 r0 vss {wire_c}",
        "cr1 r1 vss {wire_c}",
        "cr2 r2 vss {wire_c}",
        f"xtime0 r0 vss {_mim('{delay_side}')}",
        f"xtime1 r1 vss {_mim('{delay_side}')}",
        f"xtime2 r2 vss {_mim('{delay_side}')}",
        "xsense r0 buf vr vss inv3",
        f"xtrue buf a1 vr vss inv3 copies={d['driver_taper']}",
        f"xtrueout a1 clk vr vss inv3 copies={d['driver_copies']}",
        "xcomp buf ib vr vss inv3",
        f"xcomp2 ib b1 vr vss inv3 copies={d['driver_taper']}",
        f"xcompout b1 clkb vr vss inv3 copies={d['driver_copies']}",
        ".ends",
    ]


def _top_level(d: dict) -> list[str]:
    fingers = d["switch_fingers"]
    return [
        "* ---- top level -------------------------------------------------------",
        "* Core without the pump capacitors. Pins cfa/cfb are the boosted flying",
        "* plates; cfa_clk/cfb_clk are their clock-driven plates.",
        ".subckt charge_pump_core vdd vss en vout pgood cfa cfa_clk cfb cfb_clk",
        "* EN-low bias cut (#144): the bias leads the ring on both EN edges through an RC on the",
        "* inverted EN; a PMOS header switches the bias rail vbg (bodies kept on VIN) and a",
        "* 1 MOhm bleed defines that rail with EN low. The ring sees the delayed enable en_d.",
        "xinvn en en_n0 vdd vss inv3",
        "xrn en_n0 en_n vss poly units=470",
        "xbyp en_n en_n en_n0 vdd mp3 width=10u len=.6u",
        f"xcn en_n vss {_mim('40u', 2)}",
        "xendel en_n en_d vdd vss inv3 copies=5",
        "xhdr vbg en_n vdd vdd mp3 width=40u len=.28u copies=24",
        "xpdn vbg vss vss poly units=1000",
        "xref vdd vbg ref vss bandgap",
        "xdrv vdd vbg en en_n ref vr vss regdriver",
        "xsh ref vr vout vss regshunt",
        "xpg ref vr vout pgood vss pgood",
        "xosc en_d vr cfa_clk cfb_clk vss oscillator",
        f"xn1 cfa cfb vdd vss n6 w={d['switch_n_w']} fingers={fingers}",
        f"xn2 cfb cfa vdd vss n6 w={d['switch_n_w']} fingers={fingers}",
        f"xp1 cfa cfb vout vout p6 w={d['switch_p_w']} fingers={fingers}",
        f"xp2 cfb cfa vout vout p6 w={d['switch_p_w']} fingers={fingers}",
        ".ends",
        f"* On-die configuration: {d['flying_units']} + {d['flying_units']} flying and",
        f"* {d['reservoir_units']} reservoir {d['cap_unit_side']} MIM units, plus the assumed",
        "* 1 % plate parasitic of each flying bank.",
        ".subckt charge_pump vdd vss en vout pgood",
        "xcore vdd vss en vout pgood cfa cfa_clk cfb cfb_clk charge_pump_core",
        f"xca cfa cfa_clk {_mim(d['cap_unit_side'], d['flying_units'])}",
        f"xcb cfb cfb_clk {_mim(d['cap_unit_side'], d['flying_units'])}",
        f"xco vout vss {_mim(d['cap_unit_side'], d['reservoir_units'])}",
        f"cpa cfa vss {d['plate_parasitic']}",
        f"cpb cfb vss {d['plate_parasitic']}",
        ".ends",
    ]


# ---------------------------------------------------------------- HV variant

#: The high-voltage variant (issue #147). The target is a parameter because the
#: requirement it serves (gf180-antifuse#637) had not landed when this was
#: sized: the nominal clamp target covers the 8 V figure gf180-antifuse#599
#: assumes at its 1.0-1.1 x program ratio. It was 8.5 V; the output shunt's
#: one-stage amplifier holds the output 0.1-0.35 V under its level where the
#: pump has excess, so at high_cold the 250 uA hold cleared the 8.0 V floor by
#: 17 mV (issue #271). 8.7 V (62:10 squares) keeps that corner 0.2 V over it.
#: Every other number here is the stage count, the capacitor budget and the
#: divider squares; a changed target is a re-run, not a redesign.
HV = {
    "target_v": "8.7",
    # Stage 1: the 5 V core's cross-coupled doubler, 6 V devices, smaller banks.
    "switch_n_w": "40u",
    "switch_p_w": "80u",
    "switch_fingers": 2,
    # At fs, -40 C, doubling the PMOS switch width from diode_drive16 to
    # diode_drive16_p6x2 reduced the gap between the stage-1 plate and tap
    # peaks from 0.344 V to 0.196 V in the unloaded start-up probe. The
    # landed six fingers are three times the diode_drive16 width: the
    # `candidate` row of layout/hv/probes/shunt-repair/README.md reads
    # 5.82694 V on the plate and 5.68509 V on the tap, a 0.142 V gap, but
    # that circuit also has 24 driver copies and no compensation capacitor,
    # so the smaller gap is not the switch width's alone.
    "switch_p_fingers": 6,
    "flying_units": 8,
    "stage1_reservoir_units": 6,
    # The intermediate 35:10 divider regulates the stage-1 tap at 4.5 x ref.
    "shunt1_hi_squares": 35,
    "shunt_lo_squares": 10,
    # Stages 2 and 3: all-PMOS cross-coupled doublers on pfet_10v0_asym with
    # their wells on the stage output. The model card is binned to w <= 50 um
    # per instance, so each 40 um finger has its own PDK model call. The 10 V
    # switches are 320 um wide. Eight plates formerly in the output reservoir
    # are shared equally between the two flying banks in each of stages 1 and 2.
    "hv_switch_w": "40u",
    "hv_fingers": 8,
    "hv_flying_units": 10,
    "stage2_reservoir_units": 4,
    "stage3_flying_units": 8,
    # Units per half of the series output bank. The reservoir supplies the
    # load between pump phases and through the initial 0.25 mA load step.
    "output_reservoir_units": 18,
    # Two MIM in series where the plate differential exceeds the 6 V class
    # (the v2 reservoir, the stage-3 flying banks and the output reservoir); a
    # matched pair of high-voltage poly resistors fixes the midpoint at half
    # the differential.
    "stack_bleed_squares": 2200,
    # Nominal bandgap from the PGOOD reference ramp. Size the output divider
    # to the nearest whole high-side square for the requested target.
    "nominal_ref_v": 1.20812,
    # The clamp is two nfet_10v0_asym in cascode: the amplifier drives the
    # low device, the high device's gate is the v1 tap and a 1 MOhm
    # bleed holds the cascode node, so neither gate ever sees more than the
    # 6 V oxide class against its own drain (a single device would hold
    # VOUT - gate on its gate-drain pair).
    "clamp_w": "40u",
    "clamp_fingers": 4,
    "clamp_bleed_squares": 1000,
    # PGOOD: high when VOUT x lo/(hi+lo) exceeds ref, trip 6.2 x ref = 7.5 V
    # at nominal, below the 8 V program figure and above the stage-2 ceiling.
    "pgood_hi_squares": 520,
    "pgood_lo_squares": 100,
    # Oscillator and clock drivers: the same ring as the 5 V design, with the
    # driver taper ending at 24 copies: each clock drives about 71 pF of
    # plates (stage 1 + stage 2 + half the stage-3 stack) against the 5 V
    # design's 180 pF on 30 copies. The former taper ended at 12 copies; at
    # 8 copies the 344 MHz high_cold clock did not swing the plates fully and
    # the 0.25 mA output sat at 7.92 V.
    # At ff, 125 C the 24-copy candidate with the diode shunt, wider switches
    # and no compensation capacitor swings CLKA 2.93634 V peak-to-peak and
    # holds at least 8.12199 V at 250 uA on the 4 us deck (issue #271).
    "delay_side": "8u",
    "wire_c": "5f",
    "driver_taper": 5,
    "driver_copies": 24,
    # Stage-1 plate parasitic, 1% of eight nominal 3.22 pF units.
    "plate_parasitic": "0.2576p",
    # Bandgap reference bypass. The routed `ref` node couples to v1, pgood,
    # vout and vr and to the gates of the four amplifiers that sample it;
    # their start-up raised it 7-10 % and, through vr = 2.4 x ref, the
    # stage-1 plates to 6.12 V at high_cold (issue #260). Eight units hold
    # both 3.63 V sentinels 100 mV under the 6.0 V class.
    "ref_bypass_side": "40u",
    "ref_bypass_units": 8,
}

HV_MIM_STACK_NOTE = (
    "* Stage-3 flying banks and the output reservoir sit above the 6 V MIM class,\n"
    "* so each is two MIM in series with a matched high-voltage poly bleed\n"
    "* fixing the midpoint at half the plate differential."
)


def _block(lines: list[str], name: str) -> list[str]:
    """The ``.subckt <name>`` block of ``lines``, from its header to its ``.ends``."""
    start = next(i for i, line in enumerate(lines) if line.startswith(f".subckt {name} "))
    end = lines.index(".ends", start)
    return lines[start:end + 1]


def _ldmos_bank(name: str, model: str, fingers: int) -> list[str]:
    rows = [f".subckt {name} d g s b params: w=40u"]
    for index in range(1, fingers + 1):
        instance = "xm" if index == 1 else f"xm{index}"
        rows.append(f"{instance} d g s b {model} w={{w}} l=0.6u")
    return [*rows, ".ends"]


def _hv_device_wrappers() -> list[str]:
    return [
        "* Each physical 10 V finger has its own PDK drift resistors and capacitors.",
        "* The smbb000149 m parameter scales the channel alone.",
        *_ldmos_bank("p10", "pfet_10v0_asym", HV["hv_fingers"]),
        *_ldmos_bank("n10", "nfet_10v0_asym", HV["clamp_fingers"]),
        "* Split the high side across two 1 kOhm/square poly resistors.",
        "* The output shunt uses 32 squares above the midpoint and 30 below.",
        ".subckt hpoly2 a b vss params: units=10 wid=1u first_fraction=0.5",
        "xr1 a m vss ppolyf_u_1k_6p0 r_width={wid} r_length={units*first_fraction*wid}",
        "xr2 m b vss ppolyf_u_1k_6p0 r_width={wid} r_length={units*(1-first_fraction)*wid}",
        ".ends",
    ]


def _hv_regulators(d: dict) -> list[str]:
    """The two shunts and the PGOOD comparator of the HV variant.

    Both error amplifiers are powered from the regulated clock rail ``vr``
    (3.3 V devices below 3.63 V, as in the 5 V design). The intermediate-node
    shunt dissipates into a 6 V NMOS; the output shunt into an
    ``nfet_10v0_asym`` whose gate never leaves the ``vr``-referred amplifier
    output, so its gate-to-body stays inside the 6 V oxide class while its
    drain holds the full VOUT. Its compensation capacitor returns to vss, not
    to vout, so no MIM unit sees VOUT.
    """
    lo = d["shunt_lo_squares"]
    hi = round(lo * (float(d["target_v"]) / d["nominal_ref_v"] - 1))
    if hi <= 0:
        raise ValueError("output clamp target requires a positive high-side resistor")
    ratio = (hi + lo) / lo
    return [
        "* ---- HV shunts and PGOOD --------------------------------------------",
        "* Intermediate-node shunt: low-side 6 V NMOS, divider",
        f"* {d['shunt1_hi_squares']}:{d['shunt_lo_squares']} squares regulate v1, the intermediate tap.",
        "* The clamp returns through a diode-connected copy of itself (issue",
        "* #271): at ff, 125 C the one-stage amplifier's output rests at 0.49 V,",
        "* which turned 1.2 mm of NMOS on while the tap sat under its level.",
        "* At fs, -40 C, removing the 6.44 pF gate-to-tap capacitor from",
        "* diode_drive16_p6x2 lowered the start-up tap peak from 5.83829 V to",
        "* 5.62862 V and the stage-1 plate peak from 6.03457 V to 5.87164 V.",
        ".subckt regshunt1 ref vr vout vss",
        f"xhi vout fb vss hpoly units={d['shunt1_hi_squares']}",
        f"xlo fb vss vss hpoly units={d['shunt_lo_squares']}",
        "xerr fb ref gate vr vss otan tail=.8",
        "xclamp vout gate cs vss n6reg width=30u len=.7u copies=40",
        "xdiode cs cs vss vss n6reg width=30u len=.7u copies=40",
        ".ends",
        "* Output shunt: two nfet_10v0_asym in cascode, divider",
        f"* {hi}:{lo} squares ({ratio:g} x ref, {d['target_v']} V target).",
        "* The amplifier runs on vr, so the low gate is a 3 V-class node; the",
        "* high gate is the v1 tap and a bleed holds the cascode node, so no",
        "* gate-drain pair exceeds the 6 V oxide class. The compensation",
        "* capacitor returns to vss so no MIM sees vout.",
        ".subckt regshunt2 ref vr v1 vout vss",
        f"xhi vout fb vss hpoly2 units={hi} first_fraction={{32/62}}",
        f"xlo fb vss vss hpoly units={d['shunt_lo_squares']}",
        "xerr fb ref gate vr vss otan tail=.8",
        f"xclamp_lo cas gate vss vss n10 w={d['clamp_w']}",
        f"xclamp_hi vout v1 cas vss n10 w={d['clamp_w']}",
        f"xrbleed cas vss vss hpoly units={d['clamp_bleed_squares']}",
        f"xcomp gate vss {_mim('20u')}",
        ".ends",
        "* PGOOD: high when VOUT x lo/(hi+lo) exceeds ref (6.2 x ref, 7.5 V",
        "* nominal); powered from vr so its 3.3 V devices stay below 3.63 V.",
        ".subckt pgood_hv ref vr vout out vss",
        f"xhi vout fb vss hpoly2 units={d['pgood_hi_squares']}",
        f"xlo fb vss vss hpoly units={d['pgood_lo_squares']}",
        "xn1 pd fb s vss mn3 width=10u len=1u",
        "xn2 m ref s vss mn3 width=10u len=1u",
        "xp1 m m vr vr mp3 width=20u len=1u",
        "xp2 pd m vr vr mp3 width=20u len=1u",
        "xtail s vss vss poly units=60",
        "xinv pd out vr vss inv3",
        ".ends",
    ]


def _mim_stack(prefix: str, top: str, bottom: str, units: int, side: str, bleed: str) -> list[str]:
    """Two MIM in series between ``top`` and ``bottom`` with a poly bleed divider on the midpoint."""
    return [
        f"x{prefix}a {top} {prefix}m {_mim(side, units)}",
        f"x{prefix}b {prefix}m {bottom} {_mim(side, units)}",
        f"xr{prefix}a {top} {prefix}m vss hpoly units={bleed}",
        f"xr{prefix}b {prefix}m {bottom} vss hpoly units={bleed}",
    ]


def _hv_bandgap(d: dict) -> list[str]:
    """The shared bandgap with the HV variant's larger reference bypass."""
    block = _block(_regulators(DESIGN), "bandgap")
    old = f"xdec ref vss {_mim('26u')}"
    if block.count(old) != 1:
        raise ValueError("shared bandgap does not carry exactly one reference bypass")
    new = f"xdec ref vss {_mim(d['ref_bypass_side'], d['ref_bypass_units'])}"
    return [new if line == old else line for line in block]


def _hv_top_level(d: dict) -> list[str]:
    fingers, units = d["switch_fingers"], d["flying_units"]
    p_fingers = d.get("switch_p_fingers", fingers)
    hw = d["hv_switch_w"]
    hu, su, bleed = d["hv_flying_units"], d["stage3_flying_units"], d["stack_bleed_squares"]
    return [
        "* ---- top level -------------------------------------------------------",
        "* Stage 1: the 5 V core's cross-coupled doubler on the shared clocks, its",
        "* output v1 regulated by the 6 V shunt (the 5 V tap).",
        "* Stage 2: all-PMOS cross-coupled doubler on pfet_10v0_asym, wells on v2.",
        "* The output-side gates cross-couple to the other flying plate as in",
        "* stage 1; the input-side gates are the stage-1 flying plates of the",
        "* same phase, which sit one clock swing below v1 when the plate charges",
        "* and one above it when it boosts, a gate drive with no node above vdd.",
        "* Stage 3: the same on v2 -> vout.",
        HV_MIM_STACK_NOTE,
        ".subckt charge_pump_hv vdd vss en vout pgood",
        "xref vdd ref vss bandgap",
        "xdrv vdd ref vr vss regdriver",
        "xosc en vr clka clkb vss oscillator",
        "xsh1 ref vr v1 vss regshunt1",
        "xsh2 ref vr v1 vout vss regshunt2",
        "xpg ref vr vout pgood vss pgood_hv",
        f"xn1 c1a c1b vdd vss n6 w={d['switch_n_w']} fingers={fingers}",
        f"xn2 c1b c1a vdd vss n6 w={d['switch_n_w']} fingers={fingers}",
        f"xp1 c1a c1b v1 v1 p6 w={d['switch_p_w']} fingers={p_fingers}",
        f"xp2 c1b c1a v1 v1 p6 w={d['switch_p_w']} fingers={p_fingers}",
        f"xc1a c1a clka {_mim(d['cap_unit_side'], units)}",
        f"xc1b c1b clkb {_mim(d['cap_unit_side'], units)}",
        f"xv1 v1 vss {_mim(d['cap_unit_side'], d['stage1_reservoir_units'])}",
        f"cpa c1a vss {d['plate_parasitic']}",
        f"cpb c1b vss {d['plate_parasitic']}",
        f"xp3 c2a c1a v1 v2 p10 w={hw}",
        f"xp4 c2b c1b v1 v2 p10 w={hw}",
        f"xp5 c2a c2b v2 v2 p10 w={hw}",
        f"xp6 c2b c2a v2 v2 p10 w={hw}",
        f"xc2a c2a clka {_mim(d['cap_unit_side'], hu)}",
        f"xc2b c2b clkb {_mim(d['cap_unit_side'], hu)}",
        *_mim_stack("v2", "v2", "vss", d["stage2_reservoir_units"], d["cap_unit_side"], bleed),
        f"xp7 c3a c2a v2 vout p10 w={hw}",
        f"xp8 c3b c2b v2 vout p10 w={hw}",
        f"xp9 c3a c3b vout vout p10 w={hw}",
        f"xp10 c3b c3a vout vout p10 w={hw}",
        *_mim_stack("c3a", "c3a", "clka", su, d["cap_unit_side"], bleed),
        *_mim_stack("c3b", "c3b", "clkb", su, d["cap_unit_side"], bleed),
        *_mim_stack("co", "vout", "vss", d["output_reservoir_units"], d["cap_unit_side"], bleed),
        ".ends",
    ]


HEADER_HV = """\
* gf180 charge pump: high-voltage variant (three-stage cross-coupled doubler
* cascade with the 5 V design's oscillator, regulated clock rail, bandgap,
* an intermediate-node shunt and a 10 V-class output shunt).
* GENERATED by design/generate_netlist.py --hv -- DO NOT EDIT.
* Regenerate with: python3 design/generate_netlist.py --hv
* Check with:       python3 design/generate_netlist.py --hv --check
* Selection record: design/topology-selection-hv.md (issue #147)
* Models: gf180mcuD (open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7), see
* sim/pdk.json: sm141064 for the 3.3 V and 6 V devices and smbb000149 for the
* 10 V asymmetric-drain devices. The simulator supplies the corner sections
* and the stimulus.
"""


def hv_netlist() -> str:
    """``design/charge_pump_hv.spice``: the shared subcircuits of the 5 V design plus the HV stages."""
    shared = _device_wrappers() + _regulators(DESIGN)
    blocks = ["n6", "p6", "inv6", "inv3", "mn3", "mp3", "n6reg", "poly", "hpoly",
              "ota", "bandgap", "otan", "regdriver"]
    merged = {**DESIGN, **HV}
    lines = [HEADER_HV]
    lines += [line for name in blocks
              for line in (_hv_bandgap(merged) if name == "bandgap" else _block(shared, name))]
    lines += _hv_device_wrappers()
    lines += _hv_regulators({**DESIGN, **HV})
    lines += _block(_oscillator(HV), "oscillator")
    lines += _hv_top_level({**DESIGN, **HV})
    return "\n".join(lines) + "\n"


HEADER = """\
* gf180 charge pump: selected design netlist (cross-coupled voltage doubler
* with an on-chip oscillator, a regulated clock rail and an output shunt).
* GENERATED by design/generate_netlist.py -- DO NOT EDIT.
* Regenerate with: python3 design/generate_netlist.py
* Check with:       python3 design/generate_netlist.py --check
* Selection record: design/topology-selection.md
* Models: gf180mcuD (open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7), see
* sim/pdk.json. The simulator supplies the corner sections and the stimulus.
"""


def netlist() -> str:
    d = DESIGN
    lines = [HEADER]
    lines += _device_wrappers()
    lines += _regulators(d, cut=True)
    lines += _oscillator(d)
    lines += _top_level(d)
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true",
                        help="compare the committed netlist with a fresh generation and exit 3 on drift")
    parser.add_argument("--hv", action="store_true",
                        help="generate or check the high-voltage variant (design/charge_pump_hv.spice)")
    parser.add_argument("--output", type=Path, default=None,
                        help="netlist path (default: the design's committed netlist beside this script)")
    args = parser.parse_args(argv)
    target, fresh = (NETLIST_HV, hv_netlist()) if args.hv else (NETLIST, netlist())
    if args.output is not None:
        target = args.output
    if args.check:
        if not target.is_file():
            print(f"{target}: missing (run python3 design/generate_netlist.py{' --hv' if args.hv else ''})",
                  file=sys.stderr)
            return 2
        committed = target.read_text()
        if committed != fresh:
            print(f"{target}: differs from design/generate_netlist.py; regenerate it", file=sys.stderr)
            return 3
        print(f"{target}: matches design/generate_netlist.py")
        return 0
    target.write_text(fresh)
    print(f"wrote {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
