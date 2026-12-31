# 0004 — HV stress-screen and output-row corner set

Status: RATIFIED

Issues: #266 (D1, D2) and #271 (D3). Classification: **changes spec rows and no bound**
(Their corner columns in [`hv-variant.md`](hv-variant.md) grow from five
sentinels to nine corners, and every bound those rows screen stays as it is.
D1 moves HV6's column; D3 moves HV2, HV3, HV5 and HV7.)
Both the EE review and the market review apply (CLAUDE.md, Ratification).
Evidence: [the
screen at the added corners](../layout/hv/probes/screen-corners/README.md),
its [fleet record](../layout/hv/probes/screen-corners/results/measurements.json)
and [bypass sweep](../layout/hv/probes/screen-corners/sweep/measurements.json),
and for D3 [the trace of the fast-hot hold miss](../layout/hv/probes/shunt-knee/README.md).
The bypass study uses the earlier routed macro's 448 foundry device cards and its
capacitance matrix, ideal conductors and ngspice 47 on the batch fleet, at
open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`.

**Which macro.** “The landed macro” and “the landed extraction” refer to the
[December 16 macro](../layout/hv/probes/former-macro/README.md) (GDS `38102cdc…`,
0.842973 mm²). The repaired macro's nine-corner results in §8 were measured on
the [north-edge `vout` stream](../layout/hv/probes/north-vout/README.md) (GDS
`9d74d6ae…`). The [current layout](../layout/hv/record.json) (GDS `f80a1a6a…`,
0.867436 mm²) has `vout` on the west edge. The nine-corner loaded screen predates
that move. The startup probes in §5 use the west-port extraction. [Outline of each revision](hv-variant.md#which-macro)

## 1. Decisions

| # | Decision | Status |
| --- | --- | --- |
| D1 | The four 3.63 V corners outside the sentinel set — `ff` at 25 °C, `ff` at 125 °C, `fs` at −40 °C and `sf` at −40 °C — join the corners HV6 screens. No HV6 claim covers fewer than these nine corners. | RATIFIED |
| D2 | Require **at least 100 mV** between the larger stage-1 plate peak and 6.0 V at each of the nine corners (#263). The design target is **64 40 × 40 µm units**, the smallest count tested that met the rule on the earlier routing. Check the count on the committed routing (§5) and verify the margin on a re-extracted 64-unit layout before signoff. | RATIFIED |
| D3 | The output rows — HV2, HV3, HV5 and HV7 in [`hv-variant.md`](hv-variant.md) — screen the same nine corners. No output-row claim covers fewer. §8 records the nine-corner pass of the repaired macro, the HV2 failures of the macro before it at `low_line` and at `ff`, 125 °C, 3.63 V, and the HV5 load points still unrun at the four added corners. Carry each measured miss into the 2026-12-16 Run 3 record as a disclosed HV2 FAIL. | RATIFIED |

D3 records the 2026-12-06 selection on #271. The bypass study in §§2–5 used
the earlier 448-device routing. The eight-unit bypass landed in #273 on a
regenerated 455-device layout.

## 2. Why the sentinel set is not enough

The original HV6 screen used five sentinels. The worst of them for the stage-1 reverse peak is
`high_cold`, where the plates reach 6.12108 V as routed. Four more corners on
the S9 grid sit at the top of the HV1 input range, 3.63 V, and none of them is
a sentinel. Screened with the routed bench's whole 24 µs load deck, three of
the four exceed the 6.0 V class as routed and two of them peak higher than
`high_cold` does. The excursion is the one #260 traced to a start-up kick of
the bandgap reference, and it is larger at the cold fast corners than at
either failing sentinel.

| Corner | `C1B` peak as routed (V) | With eight units (V) | With 64 units (V) | `v1` peak as routed (V) | Reverse exceedances, routed / eight / 64 |
| --- | ---: | ---: | ---: | ---: | ---: |
| `ff`, 25 °C | 6.04932 | 5.84880 | 5.78349 | 5.70323 | 4 / 0 / 0 |
| `ff`, 125 °C | 5.80364 | 5.72760 | 5.68374 | 5.36764 | 0 / 0 / 0 |
| `fs`, −40 °C | 6.19240 | 5.94964 | 5.89602 | 5.76319 | 8 / 0 / 0 |
| `sf`, −40 °C | 6.26319 | 5.91561 | 5.83816 | 6.05411 | 99 / 0 / 0 |

`C1B` is the larger stage-1 plate. At `sf`, −40 °C the intermediate tap `v1`
leaves the class too, and 51 further instances exceed with it: the 40 fingers
of the first shunt, the four cascode gates of the second, one stage-1 well and
six MIM units. [Devices and nodes](../layout/hv/probes/screen-corners/README.md)

A screen that leaves out the worst corner does not screen the worst case, and
the scope of this design is its output under load at the worst corner inside
device ratings (CLAUDE.md). These corners are operating points inside the HV1
range that the PDK's models cover, the exceedance at them is a transient of the
same start-up the sentinels already fail, and no bound would be relaxed by
screening them. The record therefore adds them to HV6.

## 3. The corners

| Name in the records | MOS | MIM | Resistor | BJT | Temperature | Input |
| --- | --- | --- | --- | --- | ---: | ---: |
| `ff_25c` | ff | ff | ff | ff | 25 °C | 3.63 V |
| `ff_125c` | ff | ff | ff | ff | 125 °C | 3.63 V |
| `fs_m40c` | fs | typical | typical | typical | −40 °C | 3.63 V |
| `sf_m40c` | sf | ss | ss | ss | −40 °C | 3.63 V |

With the five sentinels of `hv-variant.md` these are the nine screened
corners. None of the four is a slow-slow MOS corner.

## 4. The evidence and its limits

Twelve 24 µs cases ran as `klt sim` deck lists on the batch fleet: the four
corners on the routed circuit, on the routed circuit with the eight-unit
bypass #263 proposes, and on the routed circuit with 64 units. Each deck is
the routed bench's own, so each case screens six terminal pairs per MOSFET,
every MIM plate, both PNP polarities and every raised well over the whole
transient, and binds its GDS, circuit, deck and log by hash.
With the bypass, at either count, **no reverse exceedance remains at any of
the four corners**.

- **Stimulus.** EN at 100 ns, 250 µA from 10 to 20 µs, the release after it.
  This is the load case that evidences the sentinels in the routed record. The
  0.1, 0.5 and 1.0 mA loads of the HV6 row and the charged-shutdown case were
  not run at the added corners.
- **Timing.** The reverse peaks fall at 360–471 ns, before any load is
  applied, and the 24 µs plate peaks equal 1.2 µs probes within 5 µV in all
  twelve cases.
- **Forward junction.** The disclosed miss stands as at the sentinels: 88–104
  exceedances per case, the worst 0.98705 V on `XM257` against 0.30 V. It is
  a disclosed HV6 FAIL against the ratified 0.30 V limit and zero
  exceedances. It remains open under #147.
- **Bounds.** Every 6.0 V figure is the class bound of `hv-variant.md`; the
  gate bound of the 10 V asymmetric devices is a name-plate from the oxide, as
  that record says.

## 5. The bypass count

#263 sized the bypass by one rule: the fewest 40 × 40 µm units that keep
every screened corner at least 100 mV under the 6.0 V class, which carries no
tolerance. On the two failing sentinels that gave eight. The sweep repeats
the 1.2 µs start-up probe at all nine corners for eight counts, 72 probes on
the fleet. The margin is 6.0 V less the larger stage-1 plate's peak, in
millivolts.

| Corner | Routed | Eight units | 32 units | 64 units |
| --- | ---: | ---: | ---: | ---: |
| `nominal` | 49.3 | 161.2 | 206.2 | 214.0 |
| `low_line` | 472.2 | 471.9 | 472.2 | 472.3 |
| `release` | 398.0 | 404.6 | 419.6 | 423.4 |
| `high_cold` | −121.1 | 174.6 | 231.7 | 241.3 |
| `high_hot` | −26.7 | 103.9 | 149.7 | 159.2 |
| `ff`, 25 °C | −49.3 | 151.2 | 206.2 | 216.5 |
| `ff`, 125 °C | 196.4 | 272.4 | 308.0 | 316.3 |
| `fs`, −40 °C | −192.4 | 50.4 | 95.7 | 104.0 |
| `sf`, −40 °C | −263.2 | 84.4 | 150.0 | 161.8 |

- **The cold fast corners set the count.** From three units up the thinnest
  margin is at `fs` or `sf`, −40 °C at every count, never at a sentinel.
- **Eight units clear the bound at all nine corners** and keep the rule at
  seven. At the two cold fast corners they leave 50.4 mV and 84.4 mV.
- **64 units keep the rule at all nine** on the 448-device model.
  The smallest margin to 6.0 V is **104.0 mV at `fs`, −40 °C**,
  just 4.0 mV above the required reserve. The other corners leave at least
  159.2 mV. At `fs`, −40 °C, 32 units leave 95.7 mV. Counts from 33 to 63
  were not swept. The sweep establishes the smallest passing count among
  those tested.
- **The rule is met, not bettered.** At `fs`, −40 °C each doubling of the
  count halves what the bypass removes, towards a peak of about 5.89 V: no
  count of this bypass leaves much more than 110 mV at that corner. The rest
  is the clock rail's own response to start-up, which no bypass removes
  (#263).
- **Area.** Eight units add 0.0112 mm² over the routed capacitor, 1.3 % of the
  macro; 64 add 0.1008 mm², 11.8 %.

D2 sets the reference-bypass design target at 64 units. The December 16 schematic
(`xdec` with `m=8`) and the #273 extraction both use eight. Their implementation
leaves 64.9 mV of margin on the December 16 routing at `fs`, −40 °C,
a [disclosed D2 FAIL](hv-variant.md#disclosed-fails-and-run-3-disposition)
against the 100 mV requirement. With eight units the earlier routing left
50.4 mV and the north-port repair left 76.7 mV, all with ideal conductors.
The west-port probes below recheck the
count on the committed routing. Any change to the 64-unit target requires
a decision record. Verify the 100 mV margin on the re-extracted
64-unit layout at all nine corners with physical wire resistance.
[December 16 schematic netlist](../layout/hv/probes/former-macro/charge_pump_hv.spice) ·
[December 16 extraction](../layout/hv/probes/former-macro/extracted.spice)

### West-port startup probes

The [west-port extraction](../layout/hv/probes/screen-corners/README.md#west-port-startup-probes)
on GDS `f80a1a6a…` uses all 549 foundry device cards and 378 routed
capacitors with ideal conductors. The [local ngspice 47 record](../layout/hv/probes/screen-corners/west-vout/measurements.json)
repeats the 1.2 µs startup probes across all nine corners. The eight-unit
column uses the installed bypass. The other columns add 40 × 40 µm MIM
units between `ref` and `vss` on the same wiring. Each entry is the margin
in mV from the higher of the two stage-1 plate peaks to 6.0 V.

| Corner | 8 units | 32 units | 64 units |
| --- | ---: | ---: | ---: |
| `nominal` | 216.1 | 251.8 | 260.3 |
| `low_line` | 559.8 | 559.6 | 558.6 |
| `release` | 455.0 | 462.0 | 461.7 |
| `high_cold` | 223.7 | 270.8 | 281.8 |
| `high_hot` | 143.4 | 183.8 | 191.9 |
| `ff`, 25 °C | 196.6 | 239.5 | 248.3 |
| `ff`, 125 °C | 217.7 | 264.8 | 275.3 |
| `fs`, −40 °C | 185.4 | 215.6 | 225.5 |
| `sf`, −40 °C | 77.2 | 113.2 | 117.8 |

The limiting corner is now `sf`, −40 °C. The eight installed units leave
77.2 mV there, 22.8 mV short of the sizing requirement. **32 units are the
smallest count tested that meets the rule on this routing**, with 113.2 mV
at that corner. The 64-unit substitution leaves 117.8 mV. These probes
stop before the load step. The 64-unit target stands pending a separate
decision. Qualification requires a new layout and extraction with physical
wire resistance at all nine corners.

## 6. Bounds and five-sentinel rows

- **No bound.** HV6's bounds, and every other row of `hv-variant.md`, are as
  they were.
- **HV4 and HV8 keep their five sentinels.** This record moves no timing or
  off-state row. The bypass study reports output rows on its earlier extraction,
  and D3 (§8) is the decision on them: at `ff`, 125 °C, 3.63 V the output
  holds 7.81732–8.06749 V at 250 µA and settles at 7.81981–7.95904 V, 180 mV
  under the HV2 floor, where the deepest miss inside the sentinel set is
  1.84 mV at `low_line`. The bypass moves that hold by less than 2 mV with
  eight units and 8 mV with 64. Even at 64 units the hold minimum is 7.82036 V.
  On the landed macro the same corner holds 7.79803–8.04296 V (§8).
- **The D1/D2 baseline.** The pre-bypass extraction fails the stress screen at
  three added corners and two sentinels. §4 records the bypass substitutions
  on that extraction. §8 identifies the evidence on the landed extraction.
- **Landed sentinel stress.** The eight-unit bypass landed in #273 clears
  the earlier reverse exceedances at all five sentinels with ideal conductors. Reverse stress with physical wire resistance remains open. [Run 3 disposition](hv-variant.md#disclosed-fails-and-run-3-disposition)

## 7. Ratification

D1 sets the HV6 corner column to nine corners. D2 requires 100 mV of headroom and sets the bypass target at
64 units. Section 5 discloses the eight-unit implementation and the
verification due on the 64-unit layout. D3 sets the HV2, HV3, HV5 and HV7
columns to nine corners. Section 8 records the landed 24 µs measurements at all
four added corners. The low-line and fast-hot HV2 failures of the macro before the repair remain disclosed.
The twelve HV5 points at the four added corners remain open. The
[`added-loads` bench](../layout/hv/experiments/shunt-repair/README.md#reuse)
covers 0.1, 0.5 and 1.0 mA at each corner on the north-port repair.

The ratifying PR updates its status line or the individual rows before
distinct EE and market reviewers evaluate that head. Operator ratification
follows both reviews.

## 8. D3: the output rows at the added corners

Issue #271. The four added corners are inside the HV1 input range and on the
S9 grid, the spec row HV2 is sized for is the output under load at the worst
corner, and a screen that leaves out a supported corner does not screen the
worst case. The output rows therefore take the same nine corners as HV6.

**The north-port repair passes HV2 and HV3 at all nine corners at 250 µA with ideal conductors.** On its own
549 foundry device cards and routed capacitance (GDS `9d74d6ae…`, circuit `020c1b9a…`),
with ideal conductors, it holds **8.09258–8.75048 V** over the whole 10–20 µs hold: the
lowest at `low_line`, the highest at `release`. `ff`, 125 °C and 3.63 V holds
8.14748–8.40656 V. The largest output anywhere is 9.05304 V at `sf`, −40 °C, under the 9.5 V
ceiling. No reverse bound is exceeded; the stage-1 plates peak at 5.92328 V at `sf`, −40 °C,
76.7 mV under the 6.0 V class with eight bypass units, less than the 100 mV D2's rule
asks for. The forward body junctions still fail 0.30 V at every corner, the worst
1.00287 V. HV5's 0.1, 0.5 and 1.0 mA points ran on this extraction at the five sentinels only:
at 0.5 mA the hold crosses 8.0 V at `low_line` (7.82118 V), and at 1.0 mA at `low_line`
(7.21042 V) and `release` (7.84401 V). Its points at the four added corners are still unrun.
[HV5 record](../layout/hv/experiments/shunt-repair/loads/measurements.json) ·
[Nine-corner record](../layout/hv/experiments/shunt-repair/corners/measurements.json)

Everything below describes the macros before the repair.

The four rows below come from the **earlier eight-unit bypass study**. It
substituted the bypass on GDS `b5079f7f…` (study netlist `e734718a…`). Each
24 µs run measures the whole 250 µA hold from 10 to 20 µs, including the 1 ns
load edge, the settled window from 18 to 20 µs, and the maximum anywhere.
The landed macro carries the same eight units; **its own four 24 µs HV2 and HV3
baselines on the unmodified landed extraction** (GDS `38102cdc…`, netlist
`43699eb6…`) are the second table.
[Landed added-corner record](../layout/hv/probes/routed-corners/added/measurements.json)

| Corner | Hold at 250 µA (V) | Settled (V) | HV2 | Maximum anywhere (V) | HV3, 9.5 V ceiling |
| --- | ---: | ---: | --- | ---: | --- |
| `ff`, 25 °C | 8.11008–8.28509 | 8.11368–8.24653 | pass | 8.47834 | pass |
| `ff`, 125 °C | 7.81855–8.06907 | 7.81936–7.95850 | **FAIL** | 8.17336 | pass |
| `fs`, −40 °C | 8.09162–8.25883 | 8.12441–8.25883 | pass | 8.52599 | pass |
| `sf`, −40 °C | 8.16635–8.32578 | 8.20063–8.31177 | pass | 8.79450 | pass |

- **The study fails HV2 at `ff`, 125 °C, 3.63 V.** Its hold minimum is
  181 mV below the floor. On the landed extraction the 4 µs ammeter probe
  independently measures 7.80092–8.05627 V during the 2–4 µs hold. At the
  `low_line` sentinel the landed 24 µs run reaches 7.96753 V, 32.5 mV below
  the floor. [Landed sentinel record](../layout/hv/probes/routed-corners/results/measurements.json)

**On the landed extraction** the same four decks ran on the committed macro's
foundry device cards and its capacitance matrix, as `klt sim` deck lists on the
batch fleet in ngspice 47, four jobs of one case at 805–1293 s:

| Corner | Hold at 250 µA (V) | Settled (V) | HV2 | Maximum anywhere (V) | HV3, 9.5 V ceiling |
| --- | ---: | ---: | --- | ---: | --- |
| `ff`, 25 °C | 8.09599–8.28106 | 8.09804–8.23303 | pass | 8.42882 | pass |
| `ff`, 125 °C | 7.79803–8.04296 | 7.79874–7.93979 | **FAIL** | 8.13082 | pass |
| `fs`, −40 °C | 8.08928–8.25443 | 8.10979–8.24572 | pass | 8.47717 | pass |
| `sf`, −40 °C | 8.16662–8.32633 | 8.20104–8.31266 | pass | 8.76164 | pass |

- **The landed macro fails HV2 at `ff`, 125 °C, 3.63 V on the signoff deck.**
  Its hold is 7.79803–8.04296 V over the whole 10–20 µs, 202.0 mV under the
  floor at its lowest point, and its settled window, 7.79874–7.93979 V, lies
  wholly below the floor, 60.2 mV under at its top. The landed 4 µs probe
  stands 2.9 mV above the deck at its minimum and 13.3 mV at its maximum. The
  landed hold sits 20.5–26.1 mV under the study's at that corner and within
  14.1 mV of it at the other three.
- **The other three added corners pass HV2 and HV3 on the landed macro.**
  Their holds clear the floor by 96.0 mV at `ff`, 25 °C, 89.3 mV at `fs`, −40 °C
  and 166.6 mV at `sf`, −40 °C. The largest output anywhere is 8.76164 V at
  `sf`, −40 °C, 738 mV under the ceiling, against 8.68731 V on the landed
  sentinels.
- **No device exceeds a reverse bound at the four added corners on the landed
  macro with ideal conductors.** The larger stage-1 plate peaks at 5.93513 V at `fs`, −40 °C, 64.9 mV
  under the 6.0 V class, and the tap at 5.63838 V at `sf`, −40 °C. The forward
  body-junction miss stands as at the sentinels: 88–104 exceedances per case,
  the worst 0.98742 V on `XM258` against 0.30 V.
- **The study passes HV3 at all four added corners.** Its highest output is
  8.79450 V at `sf`, −40 °C. The landed sentinel record peaks at 8.68731 V.
- **HV5 and HV7 are evidenced at one load only.** The study and the landed
  record ran the 250 µA case. The 0.1, 0.5 and 1.0 mA points of HV5 were not
  run at the added corners, and the settled ripple there, 111–141 mV peak to
  peak, is reported from the same case. The remaining HV5 points still need
  measurement under D3's nine-corner scope.
- **The fast-hot miss is traced, and its repair is not on that GDS.**
  In the landed 4 µs probe the stage-1 shunt draws 1.3 mA at that corner
  while the tap is 0.2 V below its regulation level. The clamp draws 2.9 times
  the current delivered to the upper stages. A diode-connected `nfet_06v0` under each of its 40 clamp fingers,
  screened on the same 24 µs deck, holds 7.99416–8.20986 V there with zero
  reverse exceedances: the settled window clears the floor, and the load edge
  still misses it by 5.8 mV. With the tap divider at 36:10 squares
  the same diodes hold 8.09583–8.32294 V, and every corner where the shunt
  regulates then holds the tap 0.12 V higher. The tap is a 6.0 V class node,
  and at the missing corner it peaks at
  5.65367 V on the diodes alone and 5.71849 V with the 36:10 divider. The
  earlier eight-unit study peaked at 5.29511 V on its own extraction, and the
  landed macro peaks at 5.27439 V on its own.
  [The trace and the two circuits](../layout/hv/probes/shunt-knee/README.md)
  record both. Neither is in a routed macro of `layout/hv/`; the circuit that is
  adds clock drive and wider switches to the 35:10 diodes, and is measured at the
  top of this section on its own extraction.
- **The `knee` circuit stayed outside the committed macro, and it fails the 6.0 V class.**
  It is generated from a patch to the netlist generator and laid out by the unchanged layout
  generator: 495 devices and 57 nets match in the foundry and project LVS, the foundry deck
  reports the six disclosed 10 V PCell markers and no new one, and the supply ERC is clean. On
  its own foundry device cards, beside the landed circuit on the same schematic wiring
  estimates and with no routed capacitance in either, it holds 8.15983–8.36486 V at 250 µA
  over the whole 10–20 µs hold at `ff`, 125 °C and 3.63 V, where the landed circuit holds
  7.88003–8.14679 V. Across the 20 schematic load cases the stage-1 switches peak at
  6.00249 V at `high_hot`, with 8 reverse exceedances. The full 42-case sweep counts 14,
  including two in the `high_cold` open-clamp control at 6.05577 V. The committed netlist
  has none in either scope. On the candidate's device cards the 24 µs load deck puts the
  switches at 6.12360 V at `fs`, −40 °C, because the 36:10 divider holds the tap 0.12 V higher.
  [The candidate, its receipts and its screens](../layout/hv/experiments/shunt-knee/README.md)
  are bound to that stream by hash. The operator chose the other direction, `diode`, on
  2026-12-22 ([ruling](../design/topology-selection-hv.md#the-operator-chooses-diode-2026-12-22);
  its divider is [`0006`](0006-hv-output-divider.md)), and that circuit landed on 2026-12-23.
