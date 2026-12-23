# A deep n-well diode on the output pad: does the pump notice?

> **Which macro.** “Landed”, “committed” and “this macro” on this page mean the macro before the stage-1 repair (GDS `38102cdc…`), now frozen in [`../former-macro`](../former-macro/README.md). The macro in `layout/hv/` since 2026-12-23 is the `repair` circuit (GDS `9d74d6ae…`).

**The 50 × 50 µm pad junction is `not compatible`.** Criterion (b) fails at three corners. The largest forward excursion on `xdut.xm258` increases by 0.817 µV at `nominal`, 3.319 µV at `low_line`, and 4.155 µV at `high_hot`. Under the decision rule for this study, drop the proposed diode from `PUMP_OUT`.

**The 1.7 × 1.9 µm PCell junction is `not compatible`.** Its largest reverse excursion rises by 42.321 µV on `xdut.xm256` at `low_line`. Its largest forward excursion also rises at `nominal`, `low_line`, `high_cold`, and `high_hot`. Criterion (b) alone decides both verdicts. [Measurements and verdicts](results/measurements.json)

The control reproduces the original ten routed cases. At 250 µA it already misses the 8.0 V floor at `low_line` by 32.47 mV and carries 456 forward-stress exceedances and zero reverse exceedances. HV2 is `Status: proposed`. The worst baseline discharge time is 31.099 µs.

**No ESD claim is made.** Nothing here simulates a strike, and the PDK carries no ESD data for the junction.

## The junction

The card is the foundry `diode_dw2ps`, deep n-well against the p-substrate, in the pinned `sm141064.ngspice`: `bv` is 30.48 V. It is instantiated as the PDK's own symbol spells it, `d<name> <substrate> out diode_dw2ps area=<width × length> pj=<2 × (width + length)> m=1`, with the anode on the substrate through a 0 V source and the cathode on `out`. The model file's diode section follows each corner's MOS section (`diode_typical`, `diode_ss`, `diode_ff`; the `sf` section has no diode library, so `high_hot` takes `diode_typical`, as it takes the resistor and bipolar sections). Two sizes were run: the PCell's default and smallest geometry, and 50 × 50 µm. The proposal leaves the junction size open. The pad case uses 2500 µm² of area and 200 µm of perimeter. The minimum PCell uses 3.23 µm² and 7.2 µm.

At the operating point the 50 × 50 µm junction adds 379–484 fF at the hold level, against the 58 pF of the reservoir's 18 MIM units on `out`, and leaks up to 1.24320 nA at the transient peak at 125 °C, 0.00049728 % of the 250 µA load.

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
| `nominal` | 88 / 0 → 88 / 0 → 88 / 0 | 0.9082992855 → 0.9083001029 → 0.9082992925 | 5.81977 → 5.81963 → 5.81961 |
| `low_line` | 104 / 0 → 104 / 0 → 104 / 0 | 0.7686372005 → 0.7686405193 → 0.7686376909 | 5.51930 → 5.51868 → 5.51934 |
| `release` | 88 / 0 → 88 / 0 → 88 / 0 | 0.9056693088 → 0.9056665715 → 0.9056692852 | 5.58688 → 5.58676 → 5.58687 |
| `high_cold` | 88 / 0 → 88 / 0 → 88 / 0 | 0.9851404729 → 0.9839707125 → 0.9851405859 | 5.80820 → 5.80655 → 5.80818 |
| `high_hot` | 88 / 0 → 88 / 0 → 88 / 0 | 0.7677035889 → 0.7677077443 → 0.7677036246 | 5.88029 → 5.87885 → 5.88029 |

The 456 forward exceedances and zero reverse exceedances involve the same instances and terminal pairs in all three runs. The table retains the forward excursion's logged precision because rounding to five decimal places hides some increases that decide criterion (b).

The reverse comparison uses the terminal pair, plate, junction or well with the highest ratio of excursion to its limit. At the two 3.63 V supply corners the worst ratio is the 3.3 V well tied to the supply. The stage-1 gate-body voltage in the table shows how another terminal moves at those corners. Across all 65 class peaks (13 classes at five corners), 16 rise with the pad and 17 with the PCell. The largest increases are 2.05 mV and 0.33 mV, respectively. For the pad, the 2.05 mV rise occurs on a 10 V device’s forward body junction at `low_line` (0.70598 to 0.70803 V against a 0.30 V limit). The intermediate tap `v1` rises 0.35 mV at `nominal`, and the stage-1 plate falls 1.66 mV at `high_cold`. The record lists each increase in `classes_higher`.

## The junction's own terminals

The 50 × 50 µm junction, cathode to anode. The current is read through the 0 V source in the anode, positive when the junction leaks in reverse.

| Corner | Reverse voltage at hold (V) | Highest (V) | Lowest (V) | Terminal current, min / max (µA) |
| --- | --- | --- | --- | --- |
| `nominal` | 8.24084–8.42097 | 8.66558 | 0.03119 | −192.7 / +199.0 |
| `low_line` | 7.96877–8.40663 | 8.41090 | 0.03428 | −156.3 / +198.2 |
| `release` | 8.33074–8.49380 | 8.68698 | 0.03091 | −156.1 / +182.3 |
| `high_cold` | 8.01836–8.18654 | 8.44524 | 0.02813 | −227.5 / +245.7 |
| `high_hot` | 8.15931–8.38724 | 8.52874 | 0.03216 | −140.1 / +181.1 |

Across load, release and shutdown, the pad junction reaches 8.68698 V at `release`, below its 30.48 V modelled breakdown. The lowest reverse voltage is 28 mV. The large transient currents include charging of the junction capacitance.

### Operating-point leakage

Each operating-point deck biases two copies of the same diode at the same temperature. One uses the mean output voltage from 18–20 µs at 250 µA. The other uses the highest reverse voltage measured across the load and charged-shutdown transients at that corner. The isolated DC deck sets `gmin=0` to exclude the simulator’s numerical shunt from the measured junction current. The share of load is that current divided by 250 µA, expressed as a percentage.

| Junction | Corner | Leakage at loaded hold | Leakage at transient peak | Share of 250 µA, hold / peak (%) |
| --- | --- | --- | --- | ---: |
| `pad` | `nominal` | 5.2e-15 A at 8.34696 V | 5.2e-15 A at 8.66558 V | 2.080e-09 / 2.080e-09 |
| `pad` | `low_line` | 1.05672 nA at 8.04822 V | 1.05672 nA at 8.41090 V | 4.227e-04 / 4.227e-04 |
| `pad` | `release` | 4.42e-15 A at 8.43970 V | 4.42e-15 A at 8.68698 V | 1.768e-09 / 1.768e-09 |
| `pad` | `high_cold` | 8.038e-21 A at 8.11512 V | 8.038e-21 A at 8.44524 V | 3.215e-15 / 3.215e-15 |
| `pad` | `high_hot` | 1.24320 nA at 8.23037 V | 1.24320 nA at 8.52874 V | 4.973e-04 / 4.973e-04 |
| `pcell` | `nominal` | 1.366e-17 A at 8.34696 V | 1.366e-17 A at 8.66669 V | 5.464e-12 / 5.464e-12 |
| `pcell` | `low_line` | 2.66834 pA at 8.04824 V | 2.66834 pA at 8.41191 V | 1.067e-06 / 1.067e-06 |
| `pcell` | `release` | 1.161e-17 A at 8.43969 V | 1.161e-17 A at 8.68764 V | 4.644e-12 / 4.644e-12 |
| `pcell` | `high_cold` | 2.208e-23 A at 8.11511 V | 2.208e-23 A at 8.44507 V | 8.833e-18 / 8.833e-18 |
| `pcell` | `high_hot` | 3.13922 pA at 8.23040 V | 3.13922 pA at 8.52967 V | 1.256e-06 / 1.256e-06 |

At the two 125 °C corners the pad's peak leakage is 1.05672 nA at `low_line` and 1.24320 nA at `high_hot`. The minimum PCell reaches 3.13922 pA at the 8.52967 V `high_hot` peak. The default 1 pS shunt at that bias adds 8.52967 pA to the source current. No spec row assigns `PUMP_OUT` a leakage budget. Leakage affects the decision through the measured hold voltage.

## Decision rule

A failure on any of the four checks at any corner rules out the diode.

- **(a) Hold voltage.** A loaded hold extremum newly crosses the 8.0–9.0 V band, or an existing miss grows by more than the control's absolute deviation from the original recorded extremum. That deviation is zero for every corner here.
- **(b) Terminal stress.** A new terminal-stress exceedance appears, or the worst forward or reverse excursion increases relative to its rating. The comparison uses the values in the archived logs.
- **(c) Charged shutdown.** The routed bench requires at least 8 V before disable, a last falling 0.1 V crossing within 0–100 µs after EN reaches zero, and an output at or below 0.1 V during the following 50 µs. All ten diode cases pass.
- **(d) Breakdown.** The diode's reverse voltage reaches or exceeds 30.48 V in either transient.

Changing the junction also changes the simulated circuit. Time-step sampling may contribute to the small shifts in extrema. These runs contain no convergence measurement that separates its contribution from the circuit response.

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
