# 0004 — HV6 stress-screen corner set

Status: proposed

Issues: #266 and #271. This proposal **changes the corner sets of HV2–HV8**
in [the HV specification](hv-variant.md). All numerical bounds stay in force.
The EE and market reviews both apply. Evidence: [the
screen at the added corners](../layout/hv/probes/screen-corners/README.md),
its [fleet record](../layout/hv/probes/screen-corners/results/measurements.json)
and [bypass sweep](../layout/hv/probes/screen-corners/sweep/measurements.json).
The simulations use the routed macro's 448 foundry device cards and its
capacitance matrix, ideal conductors and ngspice 47 on the batch fleet, at
open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`.

## 1. What this record proposes

| # | Decision | Status |
| --- | --- | --- |
| D1 | The four 3.63 V corners outside the sentinel set — `ff` at 25 °C, `ff` at 125 °C, `fs` at −40 °C and `sf` at −40 °C — join the corners HV6 screens. No HV6 claim covers fewer than these nine corners. | proposed |
| D2 | The reference bypass carries the count that #263's sizing rule gives on all nine corners: **64 40 × 40 µm units**, the fewest swept count that keeps every screened corner at least 100 mV under the 6.0 V class. Its thinnest margin is **104.0 mV at `fs`, −40 °C**. | proposed |
| D3 | Screen the output rows (HV2–HV5, HV7 and HV8) at all nine corners in §3, with each row's specified load and stimulus. If the `ff_125c` hold still misses 8.0 V at 250 µA by the 2026-12-16 GDS, carry it as a disclosed HV2 FAIL in the Run 3 record. | proposed |

D3 records the 2026-12-06 selection on #271 and awaits ratification. The
measurements below retain the original study conditions. Its 448-device
routing predates #273, which landed an eight-unit bypass in a regenerated
455-device layout.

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
  a disclosed HV6 FAIL against the proposed 0.30 V limit and zero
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
- **64 units keep the rule at all nine**, with 104.0 mV to spare at `fs`,
  −40 °C and at least 159.2 mV everywhere else. 32 units leave 95.7 mV there.
  Counts from 33 to 63 were not swept.
- **The rule is met, not bettered.** At `fs`, −40 °C each doubling of the
  count halves what the bypass removes, towards a peak of about 5.89 V: no
  count of this bypass leaves much more than 110 mV at that corner. The rest
  is the clock rail's own response to start-up, which no bypass removes
  (#263).
- **Area.** Eight units add 0.0112 mm² over the routed capacitor, 1.3 % of the
  macro; 64 add 0.1008 mm², 11.8 %.

D2 proposes the count from the nine-corner sizing study. The landed macro
uses eight units. The 64-unit result is from the earlier routing and still
requires verification on a re-extracted layout if D2 is adopted.

## 6. Output-row evidence for D3

At `ff_125c` (3.63 V, 125 °C) and 250 µA, the earlier as-routed circuit held
7.81732–8.06749 V over 10–20 µs. With eight bypass units on the same routing
it held **7.81855–8.06907 V** and settled at **7.81936–7.95850 V** over
18–20 µs. With 64 units the hold minimum was 7.82036 V. All three miss the
8.0 V floor. The other three added corners held the band at that load.
The four-corner load decks supply no charged-shutdown cases or full load
lines. Each remaining stimulus and the four corners on the landed layout need
their own measurements.

The [landed five-sentinel record](../layout/hv/probes/routed-corners/results/measurements.json)
shows zero reverse exceedances after #273. Its `low_line` hold minimum is
7.96753 V at 250 µA. The Run 3 record discloses that miss alongside the
fast-hot finding tracked by #271. [Proposed rows and disposition](hv-variant.md#disclosed-fails-and-run-3-disposition)

## 7. Ratification

D1, D2 and D3 remain proposed and may be ratified separately. D1 sets the HV6
corner column, D2 selects the reference bypass count and D3 sets the corner
column for the output rows. Ratification requires independent EE and market
reviews and the operator decision under CLAUDE.md.
