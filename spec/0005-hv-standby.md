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
output never exceeds 2.73e−06 V (`high_hot`); the charged-output disable is this record's open item (§4, §8). Retaining VOUT would need the
dividers gated as well, and the host does not ask for it (0002 §3). Every recovery below is a restart into a
discharged reservoir.

## 4. Measurements

Zero load throughout; every node screened over the whole transient against its class bound (§7). One deck per sentinel at two steps: EN low at power-up for `10 µs`, then EN high (cold standby; recovery A), at `0.2 ns` and again at `0.1 ns`.

### Standby current

| Sentinel | Ungated, EN low at power-up (mA) | Gated, mean over `1–10 µs` after power-up | Largest over `0.5–10 µs` after power-up
| --- | ---: | ---: | ---: |
| `nominal` | 0.6086 | 0.488 nA | 0.488 nA |
| `low_line` | 0.4652 | 2.5 nA | 2.5 nA |
| `release` | 0.3955 | 0.296 nA | 0.296 nA |
| `high_cold` | 0.8600 | 1.15 nA | 1.15 nA |
| `high_hot` | 0.7170 | 150 nA | 150 nA |

- **Gated standby:** 150 nA at the worst sentinel (`high_hot`) and never more than 150 nA anywhere in `0.5–10 µs` after power-up, the EN-low hold. That is 2.09e-04 of the ungated figure at `high_hot`, and every sentinel is under `1 µA`.
- **What remains is leakage:** the current rises with temperature (`0.488 nA` at `nominal`, `150 nA` at `high_hot`).
- **Enabled idle is the ungated circuit's:** 18.9 mA at `nominal`, mean over `18–20 µs` from power-up (`8–10 µs` after EN starts at `10 µs`).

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
- **Ceiling:** the largest VOUT anywhere is 8.52 V (`release`) against the `9.5 V` HV3 bound; the halved step reads 8.52 V (`release`).
- **Stay in band:** the first entry is not yet a settled output at `low_line` and `release`: their lowest VOUT in `5–10 µs` after EN is below the band because they enter at 5.83 and 8.60 µs. The stay check only reads windows that start at or after each sentinel's entry: from `5 µs` after EN at `nominal`, `high_cold` and `high_hot`, and the `10 µs` end sample alone at `low_line` and `release`. It is not a statement that VOUT stays in band over the whole of `5–10 µs`.


### Charged-output disable (HV8): not in this record

The charged-output deck (EN high at `0.1 µs`, EN low at `11 µs` with VOUT charged, a `150 µs` hold, then a
re-enable) is rendered by the bench and was submitted to the batch fleet three times on 2026-12-08: refused
for want of fleet capacity for `75` minutes (`batch_no_capacity`), then reclaimed by the spot market `13.5`
minutes into the deck. It is the next increment's, and until it lands this record does not claim HV8's
discharge and hold with the cut in place. One local probe of that deck at `nominal` (not a record, ngspice
47): VOUT `8.34446 V` at the disable edge, under `0.1 V` `19.4 µs` after EN reaches zero and at most
`−0.0005 V` over `100–150 µs`, standby 0.554 nA after the hold, and recovery B into the band `4.35 µs` after the
re-enable.

## 5. Proposed HV8 row

| # | Parameter | Proposed target | Load / corner | Basis |
|---|---|---|---|---|
| HV8 | Off state | VOUT ≤ 0.1 V over 0.5–10 µs from cold start with EN low (measured here); over 100–150 µs after a charged-output disable as in `hv-variant.md` (not re-measured here, §4); standby current **`I_VDD ≤ 2 µA`**, settled | zero load, all five sentinels (`nominal`, `low_line`, `release`, `high_cold`, `high_hot`); standby settled `1–10 µs` after power-up with EN low | this record §4, on the cut of §2 |

The bound is justified by measurement and by the slot. By measurement: the worst simulated standby is 150 nA at `high_hot`, so `2 µA` leaves
`13.4×` of margin over the model, and the models are the only evidence: silicon leakage at `125 °C` is
the risk a gated row must absorb. By the slot: the bound is the shutdown maximum the PR #6 market review cited
for comparable regulated charge pumps and `0002` proposes for the 5 V pump, a reference and not the basis; it
is `0.233 %` of the block's own ungated standby current. The row rests on a circuit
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
polarities and every raised well, over each whole transient, scored against the bounds of `hv-variant.md`
HV6. Each exceedance is in exactly one class:

- **Pre-existing:** 84 instance metrics, `796` exceedances over the 10 decks. These are the
  forward body-junction excursions of the pump's own switches that the committed ungated decks list at the
  same sentinel (all forward, none reverse); the cut did not add them and this record does not pass them.
- **On the cut's devices:** 15 instance metrics, `50` exceedances.
- **On landed devices, not in the ungated decks:** 16 instance metrics, `42` exceedances.

The last two classes are the ones the cut adds; none is waived.

| Instance | Model | Metric | Decks | Peak |
| --- | --- | --- | --- | ---: |
| `xdut.xdel.xn` | `nfet_03v3` | `db` | 4 of 10 | 3.63017 V |
| `xdut.xeninv.xn` | `nfet_03v3` | `db` | 4 of 10 | 3.63858 V |
| `xdut.xdel.xn` | `nfet_03v3` | `ds` | 4 of 10 | 3.63017 V |
| `xdut.xeninv.xn` | `nfet_03v3` | `ds` | 4 of 10 | 3.63858 V |
| `xdut.xdel.xn` | `nfet_03v3` | `gb` | 4 of 10 | 3.63001 V |
| `xdut.xdel.xn` | `nfet_03v3` | `gd` | 4 of 10 | 3.63001 V |
| `xdut.xdel.xn` | `nfet_03v3` | `gs` | 4 of 10 | 3.63001 V |
| `xdut.xdel.xp` | `pfet_03v3` | `db` | 4 of 10 | 3.63001 V |
| `xdut.xhdr.xt` | `pfet_03v3` | `db` | 2 of 10 | 3.67358 V |
| `xdut.xdel.xp` | `pfet_03v3` | `ds` | 4 of 10 | 3.63001 V |
| `xdut.xdrv.xsw.xt` | `pfet_03v3` | `ds` | 2 of 10 | 3.67364 V |
| `xdut.xhdr.xt` | `pfet_03v3` | `ds` | 2 of 10 | 3.67358 V |
| `xdut.xdel.xp` | `pfet_03v3` | `gd` | 4 of 10 | 3.63001 V |
| `xdut.xdrv.xsw.xt` | `pfet_03v3` | `gs` | 2 of 10 | 3.63000 V |
| `xdut.xdrv.xsw.xt` | `pfet_03v3` | `sb` | 2 of 10 | 3.63028 V |
| `xdut.xdrv.xerr.xp2.xt` | `pfet_03v3` | `db` | 2 of 10 | 3.63028 V |
| `xdut.xdrv.xpass.xt` | `pfet_03v3` | `db` | 2 of 10 | 3.63558 V |
| `xdut.xref.xpd.xt` | `pfet_03v3` | `db` | 4 of 10 | 3.63037 V |
| `xdut.xdrv.xpass.xt` | `pfet_03v3` | `ds` | 2 of 10 | 3.63558 V |
| `xdut.xref.xp1.xt` | `pfet_03v3` | `gb` | 4 of 10 | 3.63037 V |
| `xdut.xref.xp2.xt` | `pfet_03v3` | `gb` | 4 of 10 | 3.63037 V |
| `xdut.xref.xp3.xt` | `pfet_03v3` | `gb` | 4 of 10 | 3.63037 V |
| `xdut.xdrv.xpass.xt` | `pfet_03v3` | `gd` | 4 of 10 | 3.67771 V |
| `xdut.xdrv.xerr.xp1.xt` | `pfet_03v3` | `sb` | 2 of 10 | 3.67358 V |
| `xdut.xdrv.xerr.xp2.xt` | `pfet_03v3` | `sb` | 2 of 10 | 3.67358 V |
| `xdut.xref.xctl.xp1.xt` | `pfet_03v3` | `sb` | 2 of 10 | 3.67358 V |
| `xdut.xref.xctl.xp2.xt` | `pfet_03v3` | `sb` | 2 of 10 | 3.67358 V |
| `xdut.xref.xp1.xt` | `pfet_03v3` | `sb` | 2 of 10 | 3.67358 V |
| `xdut.xref.xp2.xt` | `pfet_03v3` | `sb` | 2 of 10 | 3.67358 V |
| `xdut.xref.xp3.xt` | `pfet_03v3` | `sb` | 2 of 10 | 3.67358 V |
| `xdut.xref.xpd.xt` | `pfet_03v3` | `sb` | 2 of 10 | 3.67358 V |

Every exceedance the cut adds (92 over the 10 decks) is a reverse terminal stress on a 3.3 V device, and every one is a transient overshoot during the bias start-up: a node taken above VDD, or the EN logic sitting on VDD itself plus microvolts. None is above `3.67771 V`, `0.048 V` over the bound:

| Instance | Model | Metric | Decks | Peak |
| --- | --- | --- | ---: | ---: |
| `xdut.xdel.xn` | `nfet_03v3` | `db` | 4 of 10 | 3.63017 V |
| `xdut.xeninv.xn` | `nfet_03v3` | `db` | 4 of 10 | 3.63858 V |
| `xdut.xdel.xn` | `nfet_03v3` | `ds` | 4 of 10 | 3.63017 V |
| `xdut.xeninv.xn` | `nfet_03v3` | `ds` | 4 of 10 | 3.63858 V |
| `xdut.xdel.xn` | `nfet_03v3` | `gb` | 4 of 10 | 3.63001 V |
| `xdut.xdel.xn` | `nfet_03v3` | `gd` | 4 of 10 | 3.63001 V |
| `xdut.xdel.xn` | `nfet_03v3` | `gs` | 4 of 10 | 3.63001 V |
| `xdut.xdel.xp` | `pfet_03v3` | `db` | 4 of 10 | 3.63001 V |
| `xdut.xdrv.xerr.xp2.xt` | `pfet_03v3` | `db` | 2 of 10 | 3.63028 V |
| `xdut.xdrv.xpass.xt` | `pfet_03v3` | `db` | 2 of 10 | 3.63558 V |
| `xdut.xhdr.xt` | `pfet_03v3` | `db` | 2 of 10 | 3.67358 V |
| `xdut.xref.xpd.xt` | `pfet_03v3` | `db` | 4 of 10 | 3.63037 V |
| `xdut.xdel.xp` | `pfet_03v3` | `ds` | 4 of 10 | 3.63001 V |
| `xdut.xdrv.xpass.xt` | `pfet_03v3` | `ds` | 2 of 10 | 3.63558 V |
| `xdut.xdrv.xsw.xt` | `pfet_03v3` | `ds` | 2 of 10 | 3.67364 V |
| `xdut.xhdr.xt` | `pfet_03v3` | `ds` | 2 of 10 | 3.67358 V |
| `xdut.xref.xp1.xt` | `pfet_03v3` | `gb` | 4 of 10 | 3.63037 V |
| `xdut.xref.xp2.xt` | `pfet_03v3` | `gb` | 4 of 10 | 3.63037 V |
| `xdut.xref.xp3.xt` | `pfet_03v3` | `gb` | 4 of 10 | 3.63037 V |
| `xdut.xdel.xp` | `pfet_03v3` | `gd` | 4 of 10 | 3.63001 V |
| `xdut.xdrv.xpass.xt` | `pfet_03v3` | `gd` | 4 of 10 | 3.67771 V |
| `xdut.xdrv.xsw.xt` | `pfet_03v3` | `gs` | 2 of 10 | 3.63000 V |
| `xdut.xdrv.xerr.xp1.xt` | `pfet_03v3` | `sb` | 2 of 10 | 3.67358 V |
| `xdut.xdrv.xerr.xp2.xt` | `pfet_03v3` | `sb` | 2 of 10 | 3.67358 V |
| `xdut.xdrv.xsw.xt` | `pfet_03v3` | `sb` | 2 of 10 | 3.63028 V |
| `xdut.xref.xctl.xp1.xt` | `pfet_03v3` | `sb` | 2 of 10 | 3.67358 V |
| `xdut.xref.xctl.xp2.xt` | `pfet_03v3` | `sb` | 2 of 10 | 3.67358 V |
| `xdut.xref.xp1.xt` | `pfet_03v3` | `sb` | 2 of 10 | 3.67358 V |
| `xdut.xref.xp2.xt` | `pfet_03v3` | `sb` | 2 of 10 | 3.67358 V |
| `xdut.xref.xp3.xt` | `pfet_03v3` | `sb` | 2 of 10 | 3.67358 V |
| `xdut.xref.xpd.xt` | `pfet_03v3` | `sb` | 2 of 10 | 3.67358 V |

The gated rail dips below ground at the header's turn-on: the deepest dip is −0.0488 V (`release`, 2.97 V supply),
and the header's drain-body peak of 3.67358 V is at `high_cold` (3.63 V supply and a −0.04358 V rail). The pass gate rises to
3.68 V (`high_hot`, 3.68075 V), so the pass device's gate-drain reaches the bound plus that rise, as the 5 V cut's do (#155). The EN inverter's output
overshoots VDD by a few millivolts, which the delayed-enable inverter then carries on every pair. No 6 V or
10 V device, no MIM plate and no well gains an exceedance.

## 8. What this record does not show

- **The charged-output disable is not measured with the cut.** The `hold` deck is deferred (§4): HV8's discharge and
  hold limits are shown here for the cold start only, and the row's hold half rests on the ungated record
  and one local probe until the fleet runs it.
- **The stress screen is not clean.** §7 lists every exceedance the cut adds. A gated row that rests on a
  device over its bound is proposed as such; containing the overshoots is open work, as it is for the 5 V
  cut (#155).
- **Stay in band after the entry.** The sequencing RC leaves the driver rail settling for about `10 µs`
  after EN. VOUT is in band over each window that starts at or after its entry (§4; the end sample alone at `low_line` and `release`). HV4 is met on its entry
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
