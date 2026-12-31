# The fast-hot hold miss and its repair

> **Which macro.** “Landed”, “committed” and “this macro” on this page mean the macro before the stage-1 repair (GDS `38102cdc…`), now frozen in [`../former-macro`](../former-macro/README.md). The macro in `layout/hv/` since 2026-12-23 is the `repair` circuit (GDS `9d74d6ae…`).

**The stage-1 shunt loads the tap it is meant to hold.** At `ff`, 125 °C and 3.63 V the 4 µs ammeter probe on the landed extraction measures 7.80092–8.05627 V during the 2–4 µs hold at 250 µA. The minimum is 199 mV below the HV2 floor. The probe shows why: with the tap 0.2 V below its regulation level the shunt's clamp still draws **1.26 mA**, about 3 times what the upper stages receive. A diode-connected `nfet_06v0` under each of the 40 clamp fingers raises the clamp's turn-on threshold by one junction. On the routed bench's 24 µs load deck the hold at that corner becomes **7.99416–8.20986 V**, which still misses the floor by 5.8 mV at the load edge, and **8.09583–8.32294 V** with the tap divider moved to 36:10 squares, which clears it by 96 mV. Both repairs are netlist edits. The unmodified landed extraction's full 24 µs load case at all four added corners is recorded since 2026-12-21 in [`../routed-corners/added`](../routed-corners/added/measurements.json): 7.79803–8.04296 V at this corner, 202.0 mV under the floor. [Fleet record](results/measurements.json) · [Local probes](probes/measurements.json) · [Decision record](../../../../spec/0004-hv-stress-screen-corners.md) · [Bench](bench.py)

Issue #271. The committed macro and the spec rows are not changed here.

## The trace

Five zero-volt sources were inserted in the landed circuit: under each shunt's clamp, between `vdd` and the stage-1 switches, and between each upper stage's input and the tap that feeds it. They change no voltage. The figures are read over the last microsecond of a 4 µs local probe's loaded hold; the load is the record's own 250 µA, from 2 to 4 µs.

| Over the settled microsecond | `ff`, 125 °C, 3.63 V | slow NMOS (`sf`), otherwise the same |
| --- | ---: | ---: |
| Stage-1 shunt current (mA), minimum / average / maximum | 0.50 / **1.26** / 2.25 | 0.12 / **0.46** / 0.93 |
| Current the upper stages receive from the tap (mA), average | −0.44 | −0.44 |
| Output shunt current (µA), average | 12.6 | 0.1 |
| Tap `v1` (V) | 5.073–5.215 | 5.282–5.429 |
| Tap regulation level, 4.5 × `ref` (V), `ref` from the initial solution | 5.419 | 5.426 |
| Tap clamp gate (V), average | 0.495 | 0.669 |
| Output over the hold (V) | 7.80092–8.05627 | 8.04171–8.28744 |

- **The clamp draws while the tap is below its level.** The tap settles at 5.073–5.215 V against a regulation level of 5.419 V, where the shunt is meant to be off. Its gate rests at 0.49 V: the amplifier is one stage whose output settles where its mirror current meets its pull-down, and a feedback 45 mV or more under the reference still leaves it there.
- **At the fast-hot corner that gate voltage turns the clamp on.** The clamp is 40 fingers of a 30 µm `nfet_06v0`, 1.2 mm in all, and its threshold is lowest here: the fast section lowers `vth0` by 0.13 V against typical, and 125 °C lowers it further. With the slow NMOS section at the same temperature the gate rests higher, at 0.67 V, and the clamp draws 0.46 mA.
- **The bleed starves the upper stages.** The clamp takes 1.26 mA, 2.9 times what the upper stages receive. With the slow NMOS section the upper stages receive the same 0.44 mA and the clamp only 0.46 mA, and the tap then settles 0.21 V higher: stage 1 cannot supply the clamp and the upper stages together and hold the tap, so the tap falls and each upper stage hands the deficit on. The output shunt's own bleed, 13 µA, is small against the 250 µA load.
- **The reference bypass does not reach it.** On the earlier extraction the bypass moves the hold by under 2 mV with eight units and 8 mV with 64 ([the corner record](../screen-corners/README.md)); the tap, not `ref`, is where the output is lost.

## The repair

A diode-connected `nfet_06v0` takes each clamp finger's own geometry and sits under it, so the clamp's return is one junction above ground. The gate must rise above the amplifier's resting output by a junction before the clamp draws, and the shunt stops loading the tap while the tap is below its regulation level. Two circuits ran on the batch fleet with the routed bench's own 24 µs load deck at the missing corner, on the landed circuit's foundry device cards and capacitance matrix plus the 40 new fingers: six terminal pairs per MOSFET, every MIM plate, both PNP polarities and every raised well over the whole transient, each bound to the GDS, its circuit, its deck and its log.

- **`diode`**: the series diodes, and the tap divider as landed, 35:10 squares (4.5 × `ref`).
- **`knee`**: `diode`, with the tap divider at 36:10 squares (4.6 × `ref`). The level the tap is held at rises 0.12 V, and at the failing corner the shunt sits at the edge of its knee and takes less.

| Circuit | Hold at 250 µA, 10–20 µs (V) | Settled, 18–20 µs (V) | Maximum anywhere (V) | Release peak (V) | Reverse exceedances | Forward exceedances |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Earlier bypass study, eight units | 7.81855–8.06907 | 7.81936–7.95850 | 8.17336 | 8.08241 | 0 | 104 |
| `diode` | 7.99416–8.20986 | 8.00399–8.14416 | 8.44172 | 8.24789 | 0 | 104 |
| `knee` | 8.09583–8.32294 | 8.10704–8.24565 | 8.47177 | 8.33155 | 0 | 104 |
| Landed extraction (measured 2026-12-21) | 7.79803–8.04296 | 7.79874–7.93979 | 8.13082 | 8.06520 | 0 | 104 |

The study used the earlier GDS (`b5079f7f…`) and substituted an eight-unit bypass in its netlist (`e734718a…`). The two repairs derive from the landed GDS (`38102cdc…`) and its re-extracted netlist (`43699eb6…`). All four rows include the 1 ns load edge. The unmodified landed extraction's own row ran later; it misses the floor by 202.0 mV at its lowest point. [Bypass study](../screen-corners/results/measurements.json) · [Landed extraction](../interconnect/measurements.json) · [Landed added-corner record](../routed-corners/added/measurements.json)

- **`diode` misses the floor at the load edge.** Its settled window is above the floor at 8.00399–8.14416 V; the load edge at 10.088 µs still takes the output to 7.99416 V, 5.8 mV under.
- **`knee` clears the floor by 96 mV** at the same edge, and pays at the tap: it lifts the level the shunt regulates the tap to by 0.12 V.
- **Reverse exceedances: 0 on `diode` and 0 on `knee`.** Both repairs have forward body-junction exceedances, reaching 0.77414 V worst on `knee`: the disclosed FAIL against HV6's gated 0.30 V limit. The diodes' own node stays at 0.585 V at most.

### The tap at the missing corner

During start-up the tap reaches 5.65367 V on `diode` and 5.71849 V on `knee`. The earlier eight-unit bypass study peaked at 5.29511 V. The 24 µs peak on the unmodified landed extraction is 5.27439 V ([added-corner record](../routed-corners/added/measurements.json)).

### The repair circuits at the nine corners

Local 4 µs probes of `knee`: start-up, one microsecond at zero load and two at 250 µA, the load's 1 ns edge inside the hold. The HV2 column evaluates the 2–4 µs probe window on `knee`. The 10–20 µs column uses the landed extraction for the five sentinels and the earlier eight-unit study for the four added corners. [Landed sentinel record](../routed-corners/results/measurements.json) · [Added-corner study](../screen-corners/results/measurements.json) The `diode` probe at the missing corner holds 8.00579–8.23648 V.

| Corner | 24 µs circuit | Hold, 10–20 µs (V) | `knee` hold, 2–4 µs (V) | `knee` tap over the settled microsecond (V) | 4.5 × probe `ref` (V) | Tap clamp gate (V) | `knee` probe HV2 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| `nominal` | landed | 8.24032–8.42166 | 8.27605–8.45833 | 5.354–5.506 | 5.437 | 0.423 | pass |
| `release` | landed | 8.32969–8.49383 | 8.36681–8.54308 | 5.190–5.344 | 5.496 | 0.248 | pass |
| `high_hot` | landed | 8.15825–8.38764 | 8.28636–8.45224 | 5.465–5.603 | 5.442 | 1.652 | pass |
| `high_cold` | landed | 8.01733–8.18721 | 8.04631–8.22067 | 5.270–5.422 | 5.335 | 1.612 | pass |
| `low_line` | landed | 7.96753–8.40744 | 7.96940–8.39643 | 5.050–5.218 | 5.552 | 0.274 | **FAIL** |
| `ff`, 25 °C | study, eight units | 8.11008–8.28509 | 8.15538–8.33423 | 5.350–5.502 | 5.384 | 1.434 | pass |
| `ff`, 125 °C | study, eight units | 7.81855–8.06907 | 8.10920–8.32267 | 5.399–5.545 | 5.419 | 1.119 | pass |
| `fs`, −40 °C | study, eight units | 8.09162–8.25883 | 8.13673–8.33093 | 5.340–5.482 | 5.370 | 1.729 | pass |
| `sf`, −40 °C | study, eight units | 8.16635–8.32578 | 8.21056–8.37305 | 5.387–5.526 | 5.390 | 1.988 | pass |

- **The tap's level is the cost of `knee`.** The divider change lifts the level the shunt holds the tap at from 4.5 to 4.6 × `ref`. At `high_hot`, where the shunt regulates, the tap reaches 5.603 V in the probe against 5.442 V as the landed level; at `nominal` it reaches 5.506 V against 5.437 V. At `release` and `low_line` the settled tap stays below both levels. At `high_cold` it peaks at 5.422 V, between the 4.5 × and 4.6 × reference levels (5.335 V and 5.453 V). The tap is a 6.0 V class node. In the earlier eight-unit study it reached 5.63651 V at start-up at `sf`, −40 °C.
- **At `low_line` the repair does not help.** The tap is below its regulation level there on every circuit, and both windows cross the floor. The landed 24 µs run reaches 7.96753 V and the 4 µs `knee` probe reaches 7.96940 V.

## What this record does not show

- **The repair circuits have 24 µs records only at the missing corner.** The other eight corners are the 4 µs probes above. The 0.1, 0.5 and 1.0 mA loads and the charged-shutdown case ran on neither circuit.
- **Neither circuit is laid out.** The 40 fingers, their return and the changed divider are netlist edits of the landed circuit. Landing either takes the generator, the layout, DRC, LVS, precheck and a re-extraction, and the nine-corner screens rerun on the re-extracted circuit.
- **The slow NMOS row is a contrast, not a corner.** It uses the `sf` MOS section with the fast MIM, resistor and bipolar sections, to separate the clamp's threshold from the rest of the fast-hot corner.

## Reproduce

Set `PDK_ROOT` to the parent of the pinned GF180D installation. Rendering verifies the pinned models; collect refuses a run whose decks, include or engine are not the ones this bench renders. `collect` and `collect-probes` publish their directories only after `check` and `check_probes` accept them as staged, by the same replay of the staged `measurements.json` and logs that `check` later runs on the committed directories.

```sh
python3 layout/hv/probes/shunt-knee/bench.py render /tmp/shunt-knee
# Submit each directory with a klt 0.9.x client, the fleet runner's line:
klt sim /tmp/shunt-knee/knee/request.json --backend batch --wait-for-capacity 600 -o /tmp/shunt-knee/run/knee
klt sim /tmp/shunt-knee/diode/request.json --backend batch --wait-for-capacity 600 -o /tmp/shunt-knee/run/diode
python3 layout/hv/probes/shunt-knee/bench.py collect /tmp/shunt-knee/run/knee /tmp/shunt-knee/run/diode \
    --output /tmp/shunt-knee-results
python3 layout/hv/probes/shunt-knee/bench.py probe /tmp/shunt-knee-probes \
    --item "landed+ammeters@ff_125c" --item "knee@ff_125c" --item "diode@ff_125c" \
    --item "landed+ammeters@sf/ff/ff/ff/125C/3.63V" --item "knee@high_cold" --item "knee@low_line" \
    --item "knee@nominal" --item "knee@high_hot" --item "knee@release" \
    --item "knee@ff_25c" --item "knee@fs_m40c" --item "knee@sf_m40c"
python3 layout/hv/probes/shunt-knee/bench.py collect-probes /tmp/shunt-knee-probes --output /tmp/shunt-knee-probes-record
python3 layout/hv/probes/shunt-knee/bench.py check
```

The two 24 µs cases ran one per job on ngspice 47 with ideal conductors: `klt-sim-9a683c526154` (`knee`) and `klt-sim-4790df3ee777` (`diode`), submitted with a klt 0.9.2 client. The twelve probes ran locally. Their original simulator titles identify the operating point, and their published log hashes bind each one to its circuit and ammeter mode. New probe decks include all three in the title echoed by ngspice. `check` replays `results/` and `probes/`.
