# 0005 — EN-low standby current of the high-voltage pump: a gated HV8 row

Status: proposed

Issue: #144. Classification: changes a spec row (HV8 of
[`hv-variant.md`](hv-variant.md) gains a gated EN-low standby bound), so both
the EE review and the market review apply (CLAUDE.md, Ratification). It amends that one row and edits none of that
record; [`0002-en-low-standby.md`](0002-en-low-standby.md) stays `proposed` and
unedited for the 5 V design. It follows the selection of 2026-12-07 (attended `/fleet:decide` round
`20261207-r30`, question r30-cp-144, auto-selected under `--yolo` and not an operator ruling) that re-scoped the
remainder of #144 to the Run 3 HV pump.

Every electrical figure below is a committed simulation result at a stated load and corner
([`standby.json`](../sim/hv-variant/records/standby.json), produced by
[`standby.py`](../sim/hv-variant/standby.py) on the batch fleet, ngspice 47,
open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`); the area figures are the HV variant's first-order model of
[`hv-variant.md`](hv-variant.md) §7. Nothing here was measured on silicon.

## 1. Why a gated row

Row HV8 of `hv-variant.md` requires `VOUT ≤ 0.1 V` with EN low and asks for the standby current to be
reported. It reports 0.3955 mA–0.8600 mA across the five sentinels and
says "Gated current remains under #144". `EN` gates the ring oscillator alone: the bandgap stays biased from
VDD and the driver rail stays regulated, so the three error amplifiers stay biased with it. The Run 3 pump
therefore has an off state for its output and none for its supply. The reasoning 0002 §1 records for the 5 V
pump holds here: the shared slot's 3.3 V supply carries a block that draws 0.86 mA
whenever it is idle, and comparable regulated charge pumps quote shutdown maxima at or under `2 µA`.

## 2. What the cut does, and where it lives

The cut is the 5 V cut of 0002 §2 ported into the HV generator, measured on
`design/charge_pump_hv.spice` as it stands (netlist `b1df6722412c…`):

1. A 3.3 V PMOS header (`pfet_03v3`, `24 × 40 µm / 0.28 µm`) switches the sources of the bandgap, its OTA
   tail and the driver error amplifier to a gated rail; the PMOS bodies stay on VDD, so no body junction
   is forward-biased when the rail collapses, and a `1 MΩ` bleed defines the rail at `0 V`.
2. The driver pass gate is pulled to VDD with EN low, and a series switch opens it from its error
   amplifier, so the driver rail is off and the dead amplifier cannot conduct the pull-up into the gated
   rail. With the rail off, the two shunt amplifiers, which it powers, are off as well; they keep the
   driver rail on their loads and bodies as landed. Moving them to the gated rail, the literal 5 V port,
   forward-biases every source-body junction of those loads by the rail's drop below VDD
   (`0.50–0.73 V` at `high_hot`, a local probe, not a record), so they are not moved.
3. Both EN edges are sequenced through an RC on the inverted EN (`470 kΩ`, two MIM units): the bias
   starts before the ring is released, and the ring enable and the driver rail go away before the bias
   does.

**The cut is not landed.** `design/generate_netlist.py` and `design/charge_pump_hv.spice` are unchanged on
`main`: the committed netlist is the LVS reference of the Run 3 GDS (`layout/hv/record.json`), and the
generator's hash is bound by the 5 V layout record, the signoff attestation and the 47-case HV record.
[`gated.patch`](../sim/hv-variant/gated.patch) is the change to the generator whose `--hv` emission carries
the cut, and [`gated.spice`](../sim/hv-variant/gated.spice) (`bb94c721…`) is the netlist it
writes; `python3 sim/hv-variant/standby.py check` applies the patch to a scratch copy of the generator and
requires it to write that netlist byte for byte, and `python3 design/generate_netlist.py --hv --check`
still passes on the committed pair. Landing it is a layout item in the sense of #152: it replaces the
47-case schematic record, the figures it moves in the design record and the spec, and every probe bound to
the landed GDS by hash.

## 3. VOUT in the EN-low state: discharged

With EN low the output is **discharged, not retained**, as HV8 asks. The shunt and PGOOD feedback
dividers drain the output reservoir and the stages behind it, and no clamp is held on: the cold-start
output never exceeds 2.73e−06 V (`high_hot`), and after a disable from the charged output VOUT is under `0.1 V` within
`27.8 µs` (`release`) and never above 3.29 mV over `100–150 µs` after EN reaches zero
(`low_line`, §4). Retaining VOUT would need the
dividers gated as well, and the host does not ask for it (0002 §3). Every recovery below is a restart into a
discharged reservoir.

## 4. Measurements

Zero load throughout; every node screened over the whole transient against its class bound (§7). Four decks per
sentinel: the cold deck, EN low at power-up for `10 µs`, then EN high (cold standby; recovery A), at `0.2 ns` and
again at `0.1 ns`; and the charged-output deck, EN high at `0.1 µs`, EN low at `11 µs` with VOUT charged, a `150 µs`
hold, then EN high again (HV8 discharge and hold; recovery B), at the `2 ns` step of the committed `disable` deck and
again at `1 ns`, the halved step, at every sentinel (§7). The committed deck disables `0.9 µs` after EN; with the cut
the pump takes `3.08 µs`–`8.6 µs` to enter the band, so a disable `0.9 µs` after EN finds VOUT still
discharged (the first fleet run of that timeline measured `−0.9 µV` at the disable edge), and the disable here is
`10 µs` after EN.

### Standby current

| Sentinel | Ungated, EN low at power-up (mA) | Gated, mean over `1–10 µs` after power-up | Largest over `0.5–10 µs` after power-up | Gated, mean over the last `20 µs` of the hold | Largest over the `150 µs` hold |
| --- | ---: | ---: | ---: | ---: | ---: |
| `nominal` | 0.6086 | 0.488 nA | 0.488 nA | 0.554 nA | 0.582 nA |
| `low_line` | 0.4652 | 2.5 nA | 2.5 nA | 2.53 nA | 2.57 nA |
| `release` | 0.3955 | 0.296 nA | 0.296 nA | 0.367 nA | 0.398 nA |
| `high_cold` | 0.8600 | 1.15 nA | 1.15 nA | 1.17 nA | 1.18 nA |
| `high_hot` | 0.7170 | 150 nA | 150 nA | 150 nA | 150 nA |

- **Gated standby:** 150 nA at the worst sentinel (`high_hot`) with EN low at power-up, and
  150 nA (`high_hot`) with EN low after a disable, the mean over the last `20 µs` of the hold; the largest current anywhere in
  the `150 µs` hold is 150 nA (`high_hot`), and nowhere in the `10 µs` cold hold more than 150 nA. That is
  `2.09e−04` of the ungated figure at `high_hot`, in both states, and every sentinel is under `1 µA`.
- **The settled current does not depend on how EN got low:** at every sentinel the hold's standby is within `1.24×` of the
  cold start's, and the halved step reads the hold's within `0.01 %`.
- **What remains is leakage:** the current rises with temperature (`0.488 nA` at `nominal`, `150 nA` at `high_hot`).
- **Enabled idle is the ungated circuit's:** 18.9 mA at `nominal`, mean over `18–20 µs` from power-up (`8–10 µs` after EN starts at `10 µs`),
  and 19.0 mA over `179–181 µs` after the re-enable.

### Recovery (HV4)

Band entry is the EN half-supply crossing to VOUT entering `[8.0, 9.0] V`; the limit is `≤ 10 µs`.

| Sentinel | Recovery A, reservoirs discharged (µs) | Recovery A at `0.1 ns` (µs) | Peak VOUT after EN (V) | Lowest VOUT, `5–10 µs` after EN (V) | VOUT at `10 µs` after EN (V) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `nominal` | 4.356 | 4.356 | 8.427 | 8.070 | 8.386 |
| `low_line` | 5.830 | 5.828 | 8.408 | 4.635 | 8.235 |
| `release` | 8.597 | 8.596 | 8.522 | 0.000642 | 8.439 |
| `high_cold` | 3.079 | 3.079 | 8.202 | 8.010 | 8.129 |
| `high_hot` | 4.247 | 4.244 | 8.436 | 8.047 | 8.348 |

EN starts rising at `10 µs` in a `20 µs` deck, so `5–10 µs` after EN is `15–20 µs` from the start of the simulation, and the last column is the single end-of-deck sample at `20 µs`, not a window. Every figure is the `0.2 ns` deck's; the `0.1 ns` deck's lowest values over the same window are 8.070, 4.636, 0.000642, 8.009 and 8.048 V.

- **Entry:** the slowest recovery is 8.6 µs (`release`); all five are inside HV4, and the halved step reads the same within 0.0031 µs. The ungated circuit enters in `0.487 µs`; the difference is the cut's sequencing.
- **Recovery B, after the `150 µs` hold:** the band entry after the re-enable is recovery A within `0.008 µs` at `nominal`, `low_line` and `release`, and faster at `high_cold`
  (`2.694 µs` against A's `3.079 µs`) and `high_hot` (`3.145 µs` against `4.247 µs`); the slowest is 8.59 µs (`release`) either way, and the halved step reads B within 0.005 µs. VOUT is
  inside the band `10 µs` after the re-enable at every sentinel (lowest 8.041 V), so HV4 is met on B as on A.
- **Ceiling:** the largest VOUT anywhere is 8.54 V (`hold-release`) against the `9.5 V` HV3 bound; the halved steps read
  8.52 V (`release`, cold) and 8.54 V (`release`, hold).

### Charged-output disable (HV8) and re-enable (HV4)

EN falls at `11 µs`, `10.9 µs` after it rose, with VOUT in the band. The deck records VOUT at the edge, the last falling crossing of `0.1 V`
after it, the largest VOUT over `100–150 µs` after it, the mean supply current over the last `20 µs` of the hold, and
the recovery after EN rises again at `161 µs`. Every figure is the `2 ns` deck's; §7 reads the same deck at `1 ns`.

| Sentinel | VOUT before the disable (V) | Under `0.1 V` after EN reaches zero (µs) | Largest VOUT over `100–150 µs` (V) | Peak VOUT after the re-enable (V) | Standby, last `20 µs` with EN low | Recovery B (µs) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `nominal` | 8.344 | 19.388 | −0.000496 V | 8.432 | 0.554 nA | 4.351 |
| `low_line` | 8.317 | 27.258 | 0.00329 V | 8.447 | 2.53 nA | 5.832 |
| `release` | 8.424 | 27.768 | −0.000846 V | 8.539 | 0.367 nA | 8.589 |
| `high_cold` | 8.125 | 12.055 | −0.000288 V | 8.202 | 1.17 nA | 2.694 |
| `high_hot` | 8.397 | 23.695 | 0.00143 V | 8.443 | 150 nA | 3.145 |

- **Charged before the disable:** VOUT is inside the band at the edge at every sentinel, 8.125–8.424 V; the lowest is `high_cold`,
  `125 mV` over the band floor: the cold deck reads 8.010 V at its lowest `5–10 µs` after EN there and 8.129 V at `10 µs`, and the regulation is still settling when the disable comes. The halved step reads the edge within `24 mV` of the `2 ns` deck at every sentinel, the sample's place in the output ripple.
- **Discharged:** under `0.1 V` within `12.055`–`27.768 µs` after EN reaches zero, the slowest at `release`; the halved step agrees within 0.002 µs.
- **Held:** the largest VOUT over `100–150 µs` is 3.29 mV (`low_line`), `3.29 %` of the `0.1 V` bound; the halved step agrees within
  `1 µV`. HV8's hold is met at every sentinel: `5 of 5` at `2 ns`, `5 of 5` at `1 ns`.
- **Standby after the disable:** at most 150 nA (`high_hot`) over the last `20 µs` of the hold and 150 nA anywhere in it, against the `2 µA` proposed below; the halved step reads the same within `1 %`.
- **Recovery B:** in band within `2.694`–`8.589 µs` of the re-enable (`≤ 10 µs`), in band `10 µs` after it at every sentinel, and peaking at 8.54 V (`release`), under the `9.5 V` ceiling.

## 5. Proposed HV8 row

| # | Parameter | Proposed target | Load / corner | Basis |
|---|---|---|---|---|
| HV8 | Off state | VOUT ≤ 0.1 V over 0.5–10 µs from cold start with EN low and over 100–150 µs after a charged-output disable (both measured here); standby current **`I_VDD ≤ 2 µA`**, settled | zero load, all five sentinels (`nominal`, `low_line`, `release`, `high_cold`, `high_hot`); standby settled over `1–10 µs` after power-up with EN low and over the last `20 µs` of a `150 µs` hold after a disable | this record §4, on the cut of §2 |

The bound is justified by measurement and by the slot. By measurement: the worst simulated standby is
150 nA at `high_hot` with EN low at power-up and 150 nA at `high_hot` after a disable, so `2 µA` leaves
`13.4×` of margin over the model, and the models are the only evidence: silicon leakage at `125 °C` is
the risk a gated row must absorb. By the slot: the bound is the shutdown maximum the PR #6 market review cited
for comparable regulated charge pumps and `0002` proposes for the 5 V pump, a reference and not the basis; it
is `0.233 %` of the block's own ungated standby current at its worst sentinel. The row rests on a circuit
whose stress screen is §7's: the cut adds the exceedances listed there, and the row is proposed with them
recorded, not passed around them.

## 6. Area

The cut adds `1.15 mm` of 3.3 V PMOS (the header and the pull-up), `60 µm` of 3.3 V NMOS, `1470` squares of
poly and two MIM units, and no 6 V or 10 V device. By the HV variant's first-order model
(`python3 sim/hv-variant/standby.py area`, which runs `compare.py area` on both netlists) the pump goes from
`0.481899 mm²` to `0.499002 mm²`:
**+0.017103 mm²** (3.55 %), all of it in the active
block. HV9 is a reported row and this does not change its reading. The area of the landed macro is not
remeasured: the cut is not laid out.

## 7. Device stress (HV6)

Every terminal pair of all `133` MOSFETs (the landed `125` and the cut's `8`), every MIM plate, both PNP
polarities and every raised well, over each whole transient of the `20` decks: the cold pair's ten and the hold decks'
ten, the disable, the hold and the re-enable included. A cold deck is read against the committed `en_low` deck at
its sentinel and a hold deck against the `disable` and `en_low` decks together. Each exceedance is in exactly one class:

- **Pre-existing:** 100 instance metrics, `1752` exceedances over the 20 decks. These are the
  forward body-junction excursions of the pump's own switches that the committed ungated decks list at the
  same sentinel (all forward, none reverse); the cut did not add them and this record does not pass them.
- **On the cut's devices:** 18 instance metrics, `116` exceedances.
- **On landed devices, not in the ungated decks:** 23 instance metrics, `126` exceedances.

The last two classes are the ones the cut adds; none is waived.

| Class | Instance | Model | Metric | Decks | Peak |
| --- | --- | --- | --- | ---: | ---: |
| cut device | `xdut.xdel.xn` | `nfet_03v3` | `db` | 8 of 20 | 3.63059 V |
| cut device | `xdut.xeninv.xn` | `nfet_03v3` | `db` | 8 of 20 | 3.63858 V |
| cut device | `xdut.xdel.xn` | `nfet_03v3` | `ds` | 8 of 20 | 3.63059 V |
| cut device | `xdut.xeninv.xn` | `nfet_03v3` | `ds` | 8 of 20 | 3.63858 V |
| cut device | `xdut.xdel.xn` | `nfet_03v3` | `gb` | 8 of 20 | 3.63001 V |
| cut device | `xdut.xdel.xn` | `nfet_03v3` | `gd` | 8 of 20 | 3.63001 V |
| cut device | `xdut.xdel.xn` | `nfet_03v3` | `gs` | 8 of 20 | 3.63001 V |
| cut device | `xdut.xdel.xp` | `pfet_03v3` | `db` | 8 of 20 | 3.63001 V |
| cut device | `xdut.xeninv.xp` | `pfet_03v3` | `db` | 4 of 20 | 3.63484 V |
| cut device | `xdut.xhdr.xt` | `pfet_03v3` | `db` | 4 of 20 | 3.67358 V |
| cut device | `xdut.xdel.xp` | `pfet_03v3` | `ds` | 8 of 20 | 3.63001 V |
| cut device | `xdut.xdrv.xsw.xt` | `pfet_03v3` | `ds` | 6 of 20 | 3.68343 V |
| cut device | `xdut.xeninv.xp` | `pfet_03v3` | `ds` | 4 of 20 | 3.63484 V |
| cut device | `xdut.xhdr.xt` | `pfet_03v3` | `ds` | 4 of 20 | 3.67358 V |
| cut device | `xdut.xdel.xp` | `pfet_03v3` | `gd` | 8 of 20 | 3.63001 V |
| cut device | `xdut.xdrv.xsw.xt` | `pfet_03v3` | `gs` | 4 of 20 | 3.63001 V |
| cut device | `xdut.xbyp.xt` | `pfet_03v3` | `sb` | 4 of 20 | 3.63484 V |
| cut device | `xdut.xdrv.xsw.xt` | `pfet_03v3` | `sb` | 6 of 20 | 3.63250 V |
| landed, not in the ungated decks | `xdut.xosc.xcompout.xn` | `nfet_03v3` | `db_forward` | 10 of 20 | 0.54226 V |
| landed, not in the ungated decks | `xdut.xosc.xtrueout.xn` | `nfet_03v3` | `db_forward` | 6 of 20 | 0.36728 V |
| landed, not in the ungated decks | `xdut.xdrv.xerr.xp2.xt` | `pfet_03v3` | `db` | 6 of 20 | 3.63250 V |
| landed, not in the ungated decks | `xdut.xdrv.xpass.xt` | `pfet_03v3` | `db` | 4 of 20 | 3.63559 V |
| landed, not in the ungated decks | `xdut.xref.xctl.xp2.xt` | `pfet_03v3` | `db` | 2 of 20 | 3.73873 V |
| landed, not in the ungated decks | `xdut.xref.xpd.xt` | `pfet_03v3` | `db` | 8 of 20 | 3.64179 V |
| landed, not in the ungated decks | `xdut.xdrv.xpass.xt` | `pfet_03v3` | `ds` | 4 of 20 | 3.63559 V |
| landed, not in the ungated decks | `xdut.xref.xp1.xt` | `pfet_03v3` | `gb` | 8 of 20 | 3.64179 V |
| landed, not in the ungated decks | `xdut.xref.xp2.xt` | `pfet_03v3` | `gb` | 8 of 20 | 3.64179 V |
| landed, not in the ungated decks | `xdut.xref.xp3.xt` | `pfet_03v3` | `gb` | 8 of 20 | 3.64179 V |
| landed, not in the ungated decks | `xdut.xref.xpd.xt` | `pfet_03v3` | `gb` | 2 of 20 | 3.73873 V |
| landed, not in the ungated decks | `xdut.xdrv.xpass.xt` | `pfet_03v3` | `gd` | 8 of 20 | 3.67848 V |
| landed, not in the ungated decks | `xdut.xdrv.xerr.xp1.xt` | `pfet_03v3` | `sb` | 4 of 20 | 3.67358 V |
| landed, not in the ungated decks | `xdut.xdrv.xerr.xp2.xt` | `pfet_03v3` | `sb` | 4 of 20 | 3.67358 V |
| landed, not in the ungated decks | `xdut.xref.xctl.xp1.xt` | `pfet_03v3` | `sb` | 4 of 20 | 3.67358 V |
| landed, not in the ungated decks | `xdut.xref.xctl.xp2.xt` | `pfet_03v3` | `sb` | 4 of 20 | 3.67358 V |
| landed, not in the ungated decks | `xdut.xref.xp1.xt` | `pfet_03v3` | `sb` | 4 of 20 | 3.67358 V |
| landed, not in the ungated decks | `xdut.xref.xp2.xt` | `pfet_03v3` | `sb` | 4 of 20 | 3.67358 V |
| landed, not in the ungated decks | `xdut.xref.xp3.xt` | `pfet_03v3` | `sb` | 4 of 20 | 3.67358 V |
| landed, not in the ungated decks | `xdut.xref.xpd.xt` | `pfet_03v3` | `sb` | 4 of 20 | 3.67358 V |
| landed, not in the ungated decks | `xdut.xosc.xpand1.xm` | `pfet_06v0` | `db_forward` | 6 of 20 | 0.46182 V |
| landed, not in the ungated decks | `xdut.xosc.xpand2.xm` | `pfet_06v0` | `db_forward` | 6 of 20 | 0.46182 V |
| landed, not in the ungated decks | `xdut.xosc.xring2.xp.xm` | `pfet_06v0` | `db_forward` | 8 of 20 | 0.45409 V |

Two kinds, by when they occur:

- **Reverse, `206` exceedances on 3.3 V devices:** 92 in the cold decks and 114 in the hold decks' ten, none above
  3.73873 V, `0.109 V` over the bound. The cold decks' are transient overshoots of the bias start-up: a node taken above VDD, or the EN logic
  sitting on VDD itself plus microvolts. The hold decks read them again at their re-enable, which is that start-up, and at
  their EN logic's disable. 5 instance metrics appear in the hold decks alone, at the `3.63 V` supply corners: `xdut.xeninv.xp` `db` (3.63484 V), `xdut.xeninv.xp` `ds` (3.63484 V), `xdut.xbyp.xt` `sb` (3.63484 V), the EN inverter's output at VDD plus `5 mV`, at both corners,
  which the cold decks, whose EN only rises, do not read; and at `high_cold` alone `xdut.xref.xctl.xp2.xt` `db` (3.73873 V), `xdut.xref.xpd.xt` `gb` (3.73873 V), the bandgap's control output
  `err` dipping below ground while it floats over its collapsed rail: a local probe at `high_cold` (`2 ns`, not a record) reads
  it at `−0.109 V` at `15.38 µs`, `4.4 µs` into the hold with VOUT at `3.13 V`. It is the largest reverse reading of this record,
  and the halved step reads it at `3.73872 V`.

- **Forward, `36` exceedances in the ten hold decks and none in a cold deck:** the ring oscillator's own drivers, `5` instance
  metrics: the NAND loads `xpand1`/`xpand2` and `xring2`'s PMOS with a drain above the driver rail they sit on, and the
  `clkb`/`clka` buffers' NMOS with an output below ground, at most 0.54226 V (`xdut.xosc.xcompout.xn`, `release`) against the `0.3 V`
  forward bound. A local probe at `nominal` and `release` (`2 ns`, not a record) places them in the hold, `3–7 µs` after the
  disable edge, while VOUT drains: at `release` `xpand1`'s drain stands `0.462 V` above the rail at `17.77 µs` with VOUT at
  `4.20 V`, and `clkb` dips `0.542 V` below ground at `15.65 µs` with VOUT at `4.49 V`; the re-enable reads smaller ones
  (`0.36–0.38 V`), which the whole-transient maxima do not carry. They are the forward class HV6 reports, and the committed
  ungated decks, whose driver rail stays regulated through the disable, do not list them.

The gated rail dips below ground at the header's turn-on: the deepest dip is −0.0488 V (`release`, 2.97 V supply),
and the header's drain-body peak of 3.67358 V is at `high_cold` (3.63 V supply and a −0.04358 V rail). The pass gate rises to
  3.68136 V (`high_hot`, `hold-high_hot-fine`), so the pass device's gate-drain reaches the bound plus that rise, as the 5 V cut's do (#155). The EN inverter's output
overshoots VDD by a few millivolts, which the delayed-enable inverter then carries on every pair. No 6 V or
10 V device, no MIM plate and no well gains an exceedance; the `xbyp` well sits at VDD, which is the `3.63 V` class bound
at `high_cold` and `high_hot`, without going over it.

### Near-limit readings at half the step

A hold deck's reading is near a bound when it is within `98 %` of its bound or over it, among the gated figures (band
entry, discharge, hold, standby, the peak after the re-enable and the charged output before the disable), every reverse terminal metric of every
device, every well, the MIM plate and the reverse PNP, and the forward metrics of the cut's own exceedance classes;
the ungated decks' forward class is not a reading of this record. Every sentinel's `2 ns` deck has at least one, so
every hold deck runs again at `1 ns`. Each reading below is the `2 ns` deck's, with the same reading at `1 ns`:

| Sentinel | Reading | Bound | At `2 ns` | At `1 ns` |
| --- | --- | ---: | ---: | ---: |
| `nominal` | `xdut.xosc.xcompout.xn/db_forward` | 0.30000 V | 0.46767 V | 0.46767 V |
| `nominal` | `xdut.xosc.xpand1.xm/db_forward` | 0.30000 V | 0.39345 V | 0.39345 V |
| `nominal` | `xdut.xosc.xpand2.xm/db_forward` | 0.30000 V | 0.39345 V | 0.39345 V |
| `nominal` | `xdut.xosc.xring2.xp.xm/db_forward` | 0.30000 V | 0.38818 V | 0.38819 V |
| `low_line` | `xdut.xosc.xcompout.xn/db_forward` | 0.30000 V | 0.43610 V | 0.43613 V |
| `low_line` | `xdut.xosc.xring2.xp.xm/db_forward` | 0.30000 V | 0.30559 V | 0.30121 V |
| `low_line` | `xdut.xosc.xtrueout.xn/db_forward` | 0.30000 V | 0.30125 V | 0.30131 V |
| `release` | `xdut.xosc.xcompout.xn/db_forward` | 0.30000 V | 0.54220 V | 0.54226 V |
| `release` | `xdut.xosc.xpand1.xm/db_forward` | 0.30000 V | 0.46175 V | 0.46182 V |
| `release` | `xdut.xosc.xpand2.xm/db_forward` | 0.30000 V | 0.46175 V | 0.46182 V |
| `release` | `xdut.xosc.xring2.xp.xm/db_forward` | 0.30000 V | 0.45409 V | 0.45028 V |
| `release` | `xdut.xosc.xtrueout.xn/db_forward` | 0.30000 V | 0.31261 V | 0.31272 V |
| `high_cold` | `pre_disable_v` | 8.00000 V | 8.12468 V | 8.12437 V |
| `high_cold` | `xdut.xdel.xn/gs` | 3.63000 V | 3.63001 V | 3.63000 V |
| `high_cold` | `xdut.xdrv.xpass.xt/gd` | 3.63000 V | 3.67269 V | 3.67270 V |
| `high_cold` | `xdut.xref.xpd.xt/gb` | 3.63000 V | 3.73873 V | 3.73872 V |
| `high_cold` | `xdut.xdrv.xsw.xt/ds` | 3.63000 V | 3.67368 V | 3.67369 V |
| `high_cold` | `xdut.xref.xctl.xp2.xt/db` | 3.63000 V | 3.73873 V | 3.73872 V |
| `high_cold` | `xdut.xdrv.xerr.xp1.xt/sb` | 3.63000 V | 3.67357 V | 3.67357 V |
| `high_cold` | `xdut.xbyp.xt/well` | 3.63000 V | 3.63000 V | 3.63000 V |
| `high_cold` | `xdut.xosc.xcompout.xn/db_forward` | 0.30000 V | 0.46796 V | 0.46796 V |
| `high_cold` | `xdut.xosc.xpand1.xm/db_forward` | 0.30000 V | 0.40684 V | 0.40684 V |
| `high_cold` | `xdut.xosc.xpand2.xm/db_forward` | 0.30000 V | 0.40684 V | 0.40684 V |
| `high_cold` | `xdut.xosc.xring2.xp.xm/db_forward` | 0.30000 V | 0.40290 V | 0.40290 V |
| `high_hot` | `xdut.xdel.xn/gs` | 3.63000 V | 3.63001 V | 3.63001 V |
| `high_hot` | `xdut.xdrv.xpass.xt/gd` | 3.63000 V | 3.67841 V | 3.67848 V |
| `high_hot` | `xdut.xref.xp1.xt/gb` | 3.63000 V | 3.64179 V | 3.64179 V |
| `high_hot` | `xdut.xdrv.xsw.xt/ds` | 3.63000 V | 3.68337 V | 3.68343 V |
| `high_hot` | `xdut.xref.xpd.xt/db` | 3.63000 V | 3.64179 V | 3.64179 V |
| `high_hot` | `xdut.xbyp.xt/sb` | 3.63000 V | 3.63484 V | 3.63482 V |
| `high_hot` | `xdut.xbyp.xt/well` | 3.63000 V | 3.63000 V | 3.63000 V |
| `high_hot` | `xdut.xosc.xcompout.xn/db_forward` | 0.30000 V | 0.45285 V | 0.45233 V |
| `high_hot` | `xdut.xosc.xtrueout.xn/db_forward` | 0.30000 V | 0.36725 V | 0.36728 V |

- 30 of the 33 readings are over their bound at `2 ns`: the ring's forward ones at every sentinel, and at `high_cold` and `high_hot` the reverse
  ones, the EN logic and the bypass, switch and bandgap devices that a `3.63 V` supply puts over the `3.63 V` class bound. The other
  3 are not over: the charged output before the disable at `high_cold`, `8.12468 V`, `125 mV` over the band floor, and
  the `xbyp` well at VDD at `high_cold` and `high_hot`, `3.63000 V`, which is the bound.
- **The halved step moves no reading by more than `1.5 %` of its bound** (`low_line`, `xdut.xosc.xring2.xp.xm/db_forward`, 0.30559 V to 0.30121 V), every reading over its bound at `2 ns` is over it at `1 ns`, and each `1 ns` deck sorts its exceedances
into the same classes with the same counts as its `2 ns` deck. Nothing here is an artefact of the `2 ns` step, and the step hides nothing that `1 ns` clears.

## 8. What this record does not show

- **The stress screen is not clean.** §7 lists every exceedance the cut adds: the reverse overshoots of the bias
  start-up, at the cold start and at the re-enable, the control output's dip and the ring's forward excursions of the
  hold. A gated row that rests on a device over its bound is proposed as such; containing them is open work, as it is
  for the 5 V cut (#155).
- **Where in the hold the peaks fall is a probe's, not the record's.** The screen reads each hold deck over its whole
  transient; the window and time §7 gives for the ring's forward excursions and the control output's dip come from local
  probes, not from the committed decks.
- **Stay in band after the entry.** The sequencing RC leaves the driver rail settling for about `10 µs`
  after EN. VOUT is in band over each window that starts at or after its entry (§4; the end sample alone at `low_line` and `release`), for recovery B as for A. HV4 is met on its entry
  definition; HV2's hold is a loaded hold after start-up and is not re-measured here.
- **An EN glitch is a probe, not a record.** With EN low for `0.5 µs` at `11 µs`, from the operating state,
  and high again at `nominal` and `high_hot` (local probes, `0.2 ns`), VOUT falls to 3.217 V and
  4.067 V and re-enters the band 3.24 µs and 2.14 µs after the re-enable, peaking at
  8.529 V and 8.553 V; during the glitch the clock drivers' NMOS bodies see forward
  junctions of 0.457 V and 0.399 V, the forward class HV6 reports. At `high_hot` the
  series switch also sees 3.66576 V drain-source for the glitch. Nothing of it is a committed record.
- **The nine-corner set.** `0004` widens HV6 to nine corners on the routed extraction; this record screens
  the five sentinels on the schematic netlist, as HV4 and HV8 do.
- **Not laid out, not extracted.** The cut is a generator patch; the routed capacitance, the extracted
  devices and the external-VPP behaviour of the landed macro are not re-run with it.
- **No silicon.** Every figure is a simulation on the pinned models.
