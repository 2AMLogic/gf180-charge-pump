# A deep n-well diode on the output pad: does the pump notice?

**Verdict, 50 × 50 µm junction (2500 µm², 200 µm perimeter, the order of a bare pad): `compatible`.** None of the rule's four criteria trips at any of the five routed corners: the hold at 250 µA moves toward the band, no stress exceedance appears and neither figure the rule reads as the worst excursion grows at the record's resolution, the discharge stays under a third of its limit, and the diode's reverse voltage stays below 29 % of its breakdown.

**Verdict, 1.7 × 1.9 µm junction (3.23 µm², 7.2 µm, the foundry PCell's smallest geometry): `not compatible`, on criterion (b) alone.** At `low_line` the largest reverse excursion reads 5.51934 V on `xdut.xm256` against the control's 5.51930 V, 0.04 mV higher against a 6.0 V bound.

**Read class by class, criterion (b) trips both junctions, and the amounts show why that reading is below what these simulations resolve.** Of the 65 stress-class peaks (13 classes × 5 corners), 10 are higher with either junction. With the 50 × 50 µm junction the largest rise is 2.05 mV on the 10 V devices' forward body junction at `low_line` (0.70598 → 0.70803 V against 0.30 V) and the largest fall is 1.66 mV on the stage-1 plate at `high_cold`; with the 1.7 × 1.9 µm junction, whose capacitance is 0.006 % of the node's and whose leakage is 11 pA, the same 10 peaks are higher by up to 0.33 mV and lower by up to 0.17 mV. A junction that is electrically nothing on this node moves these extrema by tenths of a millivolt in both directions, so a change of that size between two decks is the time-step sampling of the extrema and not the junction. The control, the same deck rerun, reproduces every recorded figure of the ten routed cases exactly. [Record](results/measurements.json)

The pump's own standing is the record's and is not a claim that it meets HV2 (HV2 is `Status: proposed`): without any diode the 250 µA hold already misses the 8.0 V floor at `low_line` by 32.47 mV, carries 456 forward-stress exceedances and none reverse, and discharges in at most 31.099 µs.

**No ESD claim is made.** Nothing here simulates a strike, and the PDK carries no ESD data for the junction.

## The junction

The card is the foundry `diode_dw2ps`, deep n-well against the p-substrate, in the pinned `sm141064.ngspice`: `bv` is 30.48 V. It is instantiated as the PDK's own symbol spells it, `d<name> <substrate> out diode_dw2ps area=<width × length> pj=<2 × (width + length)> m=1`, with the anode on the substrate through a 0 V source and the cathode on `out`. The model file's diode section follows each corner's MOS section (`diode_typical`, `diode_ss`, `diode_ff`; the `sf` section has no diode library, so `high_hot` takes `diode_typical`, as it takes the resistor and bipolar sections). Two sizes were run: the PCell's default and smallest geometry, and 50 × 50 µm. The pad diode's own size is not fixed; the larger junction is the one to judge the pad by, and the smaller one bounds the result from below.

At the operating point the 50 × 50 µm junction adds 379–484 fF at the hold level, against the 58 pF of the reservoir's 18 MIM units on `out`, and leaks at most 1.251 nA at 125 °C, 0.00050 % of the 250 µA load.

## The decks

Each deck is the routed bench's own (`../routed-corners/bench.py`), unchanged as the control or with four insertions: the diode section beside the other model sections, the diode and the 0 V source after the supply, their two terminals on the `save` line, and the diode's own measurements after the bench's. Thirty `klt sim` units ran on the batch fleet in ngspice 47: five load and five charged-shutdown cases for the control and for each junction. Ideal conductors, nominal wire capacitance, all 455 foundry device cards. The control's decks are the recorded ones by hash. [Bench](bench.py) · [Logs and measurements](results)

## Hold at 250 µA, 10–20 µs

| Corner | Control (V) | 50 × 50 µm (V) | 1.7 × 1.9 µm (V) | Margin to the 8.0 V floor, control → 50 × 50 µm (mV) |
| --- | --- | --- | --- | ---: |
| `nominal` | 8.24032–8.42166 | 8.24084–8.42097 | 8.24032–8.42170 | +240.32 → +240.84 |
| `low_line` | 7.96753–8.40744 | 7.96877–8.40663 | 7.96754–8.40756 | −32.47 → −31.23 |
| `release` | 8.32969–8.49383 | 8.33074–8.49380 | 8.32971–8.49412 | +329.69 → +330.74 |
| `high_cold` | 8.01733–8.18721 | 8.01836–8.18654 | 8.01733–8.18720 | +17.33 → +18.36 |
| `high_hot` | 8.15825–8.38764 | 8.15931–8.38724 | 8.15867–8.38744 | +158.25 → +159.31 |

Absolute compliance is the same with and without either junction: four corners are inside the 8.0–9.0 V band and `low_line` is below the floor. The change attributable to the 50 × 50 µm junction raises every hold minimum and lowers every hold maximum, so the ripple shrinks and the `low_line` miss is 1.24 mV smaller.

| Corner | `hold_min` / `hold_max`, 50 × 50 µm (mV) | `hold_min` / `hold_max`, 1.7 × 1.9 µm (mV) | Release peak, 50 × 50 µm (mV) | Largest output including start-up and release, 50 × 50 µm (mV) |
| --- | --- | --- | ---: | ---: |
| `nominal` | +0.52 / −0.69 | +0.00 / +0.04 | −0.76 | −1.32 |
| `low_line` | +1.24 / −0.81 | +0.01 / +0.12 | −1.02 | −1.02 |
| `release` | +1.05 / −0.03 | +0.02 / +0.29 | −0.89 | −0.48 |
| `high_cold` | +1.03 / −0.67 | +0.00 / −0.01 | −0.78 | +0.14 |
| `high_hot` | +1.06 / −0.40 | +0.42 / −0.20 | −0.57 | −1.09 |

The changes are diode minus control. The largest output anywhere is 8.68698 V at `release` with the 50 × 50 µm junction, against 8.68731 V in the control.

## Charged-output shutdown

| Corner | Control (µs) | 50 × 50 µm (µs) | 1.7 × 1.9 µm (µs) | Slowdown, 50 × 50 µm (µs) | Output 100–150 µs after disable, 50 × 50 µm (V) |
| --- | --- | --- | --- | ---: | ---: |
| `nominal` | 21.832 | 21.928 | 21.833 | +0.096 | 0.03418 |
| `low_line` | 31.020 | 31.155 | 31.022 | +0.134 | 0.03899 |
| `release` | 31.099 | 31.227 | 31.099 | +0.128 | 0.03324 |
| `high_cold` | 14.192 | 14.269 | 14.192 | +0.078 | 0.03340 |
| `high_hot` | 26.157 | 26.247 | 26.157 | +0.090 | 0.03698 |

31.10 µs is the worst measured baseline (31.0985 µs in the record, at `release`) and 100 µs is the bench's limit for the last falling 0.1 V crossing after EN reaches zero. Every corner passes with either junction: the 50 × 50 µm junction slows the discharge by at most 0.134 µs and the output stays below 0.1 V for the following 50 µs.

## Terminal stress at 250 µA

Every node is screened over the whole transient, start-up and release included, as in the routed bench. Each cell reads control → 50 × 50 µm → 1.7 × 1.9 µm.

| Corner | Forward / reverse exceedances | Largest forward junction excursion, `xdut.xm258` (V) | Stage-1 plate peak, `xdut.xm256` gate-body (V) |
| --- | --- | --- | --- |
| `nominal` | 88 / 0 → 88 / 0 → 88 / 0 | 0.90830 → 0.90830 → 0.90830 | 5.81977 → 5.81963 → 5.81961 |
| `low_line` | 104 / 0 → 104 / 0 → 104 / 0 | 0.76864 → 0.76864 → 0.76864 | 5.51930 → 5.51868 → 5.51934 |
| `release` | 88 / 0 → 88 / 0 → 88 / 0 | 0.90567 → 0.90567 → 0.90567 | 5.58688 → 5.58676 → 5.58687 |
| `high_cold` | 88 / 0 → 88 / 0 → 88 / 0 | 0.98514 → 0.98397 → 0.98514 | 5.80820 → 5.80655 → 5.80818 |
| `high_hot` | 88 / 0 → 88 / 0 → 88 / 0 | 0.76770 → 0.76771 → 0.76770 | 5.88029 → 5.87885 → 5.88029 |

No exceedance appears with either junction: 456 forward and 0 reverse over the five corners, the same instances as the control, and the disclosed forward miss (0.30 V limit) is unchanged. At the printed ten digits the largest forward excursion is higher with the 50 × 50 µm junction at three corners, by 0.8, 3.3 and 4.2 µV, which the record's 10 µV resolution reads as no change; at `high_cold` it is 1.17 mV lower. The 1.7 × 1.9 µm junction's trip is the 0.04 mV on the stage-1 plate at `low_line`, 0.48 V under its bound.

The rule reads one reverse figure per corner, the terminal, plate, junction or well closest to its bound. At the two 3.63 V corners that is the 3.3 V well tied to the supply, which sits at its bound by construction and cannot move, so there the rule's reverse comparison is blind. The class-by-class reading that covers every node is in the record as `classes_higher`: with the 50 × 50 µm junction the intermediate tap `v1` (a 10 V gate pair, a MIM plate and a 6 V well, one node) rises 0.35 mV at `nominal` and 0.01 mV at `release`, the output's start-up peak rises 0.14 mV at `high_cold`, and the 10 V devices' forward body junction rises 2.05 mV at `low_line` and 0.39 mV at `high_hot`; every other class peak is lower or within 10 µV.

## The junction's own terminals

The 50 × 50 µm junction, cathode to anode. The current is read through the 0 V source in the anode, positive when the junction leaks in reverse.

| Corner | Reverse voltage at hold (V) | Highest (V) | Lowest (V) | Terminal current, min / max (µA) | Leakage at the hold | Leakage at the unloaded level | Share of 250 µA, hold / unloaded |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `nominal` | 8.24084–8.42097 | 8.66558 | 0.03119 | −192.7 / +199.0 | 8.352 pA at 8.34696 V | 8.355 pA at 8.34989 V | 3.34e-06 / 3.34e-06 % |
| `low_line` | 7.96877–8.40663 | 8.41090 | 0.03428 | −156.3 / +198.2 | 1.065 nA at 8.04822 V | 1.065 nA at 8.34654 V | 4.26e-04 / 4.26e-04 % |
| `release` | 8.33074–8.49380 | 8.68698 | 0.03091 | −156.1 / +182.3 | 8.444 pA at 8.43970 V | 8.467 pA at 8.46237 V | 3.38e-06 / 3.39e-06 % |
| `high_cold` | 8.01836–8.18654 | 8.44524 | 0.02813 | −227.5 / +245.7 | 8.115 pA at 8.11512 V | 8.117 pA at 8.11713 V | 3.25e-06 / 3.25e-06 % |
| `high_hot` | 8.15931–8.38724 | 8.52874 | 0.03216 | −140.1 / +181.1 | 1.251 nA at 8.23037 V | 1.252 nA at 8.33541 V | 5.01e-04 / 5.01e-04 % |

- **Reverse voltage.** The highest is 8.68698 V at `release`, 28 % of the modelled 30.48 V breakdown, over the load, release and shutdown transients together. The lowest is 28 mV: the junction never forward-biases.
- **Terminal current.** Its extremes, −0.23 to −0.14 mA and +0.18 to +0.25 mA in the first 150 ns as the output starts, are the junction capacitance charging; they are not conduction.
- **Leakage is diagnostic, not decisive.** No spec row or record sets a `PUMP_OUT` leakage budget. At the two 125 °C corners the junction leaks 1.065 nA at `low_line` and 1.251 nA at `high_hot`, 0.00043 % and 0.00050 % of the 250 µA load, read at the operating point with the transient's card at the voltages above; at 25 °C and at −40 °C it is 8.1–8.5 pA, which is the simulator's gmin of 1 pA/V at that voltage; the card's own current is about 5 fA at 25 °C. The 1.7 × 1.9 µm junction leaks 8.115–11.370 pA at the hold at every corner. Leakage enters the verdict only through the hold, which is measured directly.

## The rule and its resolution

The verdict is judged on the change against the control, never on absolute compliance, and no bound moves. With the diode the pump is `not compatible` if at any corner (a) the hold newly leaves 8.0–9.0 V or a miss the control already has grows; (b) a terminal-stress exceedance appears that the control has not, or the largest forward or reverse excursion grows; (c) the discharge exceeds 100 µs or the output does not stay under 0.1 V; or (d) the junction's reverse voltage reaches 30.48 V. Voltages are compared at the record's 10 µV resolution, and a miss the control already has grows only beyond the control's deviation from the recorded value, which is zero at every corner. The rule and its resolution were fixed in the bench before the fleet results were read.

What the rule cannot resolve: the hold extrema and most stress peaks of this bench move by up to 0.42 mV and 0.33 mV when the deck gains the 1.7 × 1.9 µm junction, and by up to 2.05 mV in both directions with the 50 × 50 µm junction. The largest forward junction excursion alone is stable to within a microvolt under the small junction. A verdict that turns on tenths of a millivolt at one corner, as the 1.7 × 1.9 µm junction's does, is decided at the resolution of the extrema rather than by the junction; the 50 × 50 µm junction's verdict does not turn on it: each of its four criteria is met with the hold moving toward the band, no new exceedance, the discharge 0.134 µs longer against a 68.8 µs margin, and 21.8 V of breakdown margin.

## Reproduce

Replay the thirty archived logs against the GDS, the decks, the model hashes and the rule, then re-read the leakage on the pinned models (both need the pinned PDK; the second needs ngspice):

```sh
python3 layout/hv/probes/output-diode/bench.py check
python3 layout/hv/probes/output-diode/bench.py leakage
```

To run the fleet again, render one request per arm and collect the run directories; the junction's breakdown on the rendering host is checked against the card first:

```sh
work=$(mktemp -d)
python3 layout/hv/probes/output-diode/bench.py render "$work"
for arm in control pcell pad; do
    klt sim "$work/$arm/request.json" --backend batch --wait-for-capacity 600 \
        -o "$work/$arm/run" --report-out "$work/$arm/run/report.json"
done
python3 layout/hv/probes/output-diode/bench.py collect --run "control=$work/control/run" \
    --run "pcell=$work/pcell/run" --run "pad=$work/pad/run"
```

The fleet runner at the time of the record accepted the 0.9.2 client only, so the runs were submitted with `uvx --from "klayout-tools==0.9.*" klt sim … --max-concurrent-jobs 10`; the `pcell` arm's `low_line` load case was lost to an interrupted client and rerun as a second run of that arm.
