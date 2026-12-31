# High-voltage charge-pump layout

The clock-gated #422 macro uses a 62:10 output divider and 18 MIM units in each half of the output reservoir. Each phase uses eight flying plates in stage one and ten in stage two. The intermediate shunt divider is 35:10, and the bandgap reference carries **64** 40 × 40 µm bypass units (issue #425; eight before it, issue #260). It carries the stage-1 repair the operator chose on 2026-12-22 (issue #271): a diode-connected `nfet_06v0` under each of the 40 stage-1 clamp fingers, 24 inverter copies per clock, stage-1 PMOS switches of six 80 µm fingers and no compensation capacitor on the stage-1 amplifier. Its **869.28 × 1250.75 µm** outline includes the five interface ports: `vout` alone on the west edge and the four 3.3 V ports in a row on the north edge ([ports](#ports-and-the-vout-spacing)). Functional polygons leave **52.71%** of the device rectangle open.

Before the `vout` port moved to the west edge, the repaired macro held **8.09258–8.75048 V at 250 µA over nine corners**, with routed capacitance and ideal conductors, inside the 8.0–9.0 V band at every corner. Before the stage-1 repair the December 16 macro fell to 7.79803 V at `ff`, 125 °C, 3.63 V. [GDS](charge_pump_hv.gds) · [Geometry and source hashes](record.json) · [Schematic](../../design/charge_pump_hv.spice) · [Repair record](experiments/shunt-repair/README.md) · [Former macro](probes/former-macro/README.md)

![Routed charge pump with the repaired stage-1 shunt, rendered from its GDS](charge_pump_hv.png)

## The 64-unit reference bypass

The #425 stream before the clock change (`7c2eb8b7…`, 605 devices, 57 nets) installs D2's 64 units. Over nine corners at 250 µA, with its own routed capacitance and **ideal conductors**, the larger stage-1 plate peak keeps **at least 118.5 mV** under 6.0 V (worst at `sf`, −40 °C), the whole 10–20 µs hold stays within **8.09530–8.73955 V** (HV2 passes), the largest output anywhere is **8.96311 V** (HV3 passes) and there is no reverse exceedance. The forward body-junction screen still fails at all nine corners, 1,017 exceedances with a worst of 1.00352 V on `xdut.xm148` against 0.30 V (#424). Physical wire resistance is not included, so **D2 does not read PASS**.

| Corner | Plate peak (V) | Margin (mV) | Hold at 250 µA (V) | Settled (V) | Release peak (V) | Maximum (V) | Forward failures | Reverse failures |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `nominal` | 5.73829 | 261.7 | 8.44806–8.64435 | 8.46716–8.63321 | 8.72123 | 8.83033 | 113 | 0 |
| `low_line` | 5.44211 | 557.9 | 8.09530–8.53538 | 8.09534–8.28863 | 8.53975 | 8.53989 | 113 | 0 |
| `release` | 5.53827 | 461.7 | 8.49639–8.73955 | 8.49639–8.65943 | 8.83328 | 8.83502 | 113 | 0 |
| `high_cold` | 5.71386 | 286.1 | 8.21863–8.42379 | 8.23011–8.39981 | 8.45922 | 8.57759 | 113 | 0 |
| `high_hot` | 5.81219 | 187.8 | 8.33140–8.54909 | 8.33140–8.48378 | 8.57656 | 8.71931 | 113 | 0 |
| `ff_25c` | 5.74799 | 252.0 | 8.24327–8.48496 | 8.24327–8.41617 | 8.48891 | 8.57076 | 113 | 0 |
| `ff_125c` | 5.72200 | 278.0 | 8.14892–8.38669 | 8.14892–8.32352 | 8.40936 | 8.46339 | 113 | 0 |
| `fs_m40c` | 5.76750 | 232.5 | 8.30561–8.52066 | 8.30995–8.48361 | 8.58542 | 8.59792 | 113 | 0 |
| `sf_m40c` | 5.88146 | 118.5 | 8.37989–8.56994 | 8.40977–8.55660 | 8.59263 | 8.96311 | 113 | 0 |

The circuit is the 605 foundry device cards with 381 routed capacitors (17.899775 pF to substrate, 2.986361 pF between nets). [Measurements and logs](probes/bypass64/results/measurements.json) · [Circuit](probes/bypass64/capacitance.spice.gz) · [Bench](probes/bypass64/bench.py)

**Schematic matrix.** The 42 cases of `sim/hv-variant/compare.py` on the 64-unit netlist, without routed capacitance: hold 8.18382–8.78137 V at 250 µA over five sentinels, band entry at most 0.357 µs, no reverse exceedance, all five charged disables discharge (13.6–30.5 µs), and the two open-clamp cases peak at 9.03114 V. [Record and logs](probes/bypass64/schematic/hv-variant.json). The eight-unit records under `sim/hv-variant` are kept unchanged and replay through [`replay.py`](probes/bypass8-west-vout/replay.py).

**Wire resistance.** `klt pex --resistance-network` reduces 37 nets and writes a scalar for 5, but leaves 15, including `vdd`, `vss` and `vout`, as the lumped star, so its netlist cannot be simulated. [Attempt record](probes/bypass64/wire-resistance.json) · [Tool gap](https://github.com/2AMLogic/klayout-tools/issues/12364)

Replay with `python3 layout/hv/probes/bypass64/bench.py check`. To repeat the runs, `bench.py render DIRECTORY`, then `klt sim DIRECTORY/request.json --backend batch --wait-for-capacity 600 -o RUN` and `bench.py collect RUN --output NEW_RESULTS`.

## Cold start with EN low (#422)

The combined layout keeps the 64 reference bypass units of #425. A NOR on each clock branch holds both pump phases low while EN is low. A 6 V NMOS senses EN and a 60-square resistor pulls its drain up to the rising driver rail. A 20-square resistor ties the sense NOR’s intermediate node to that rail. Foundry LVS and project LVS match 616 devices, 60 nets and five ports on GDS `e7d52d4d…`. The capacitance extraction includes 412 interconnect capacitors and ideal conductors. [Circuit](probes/cold-start-repair/capacitance.spice.gz) · [Extraction receipt](probes/cold-start-repair/capacitance.source.json)

At `high_cold` (fast process, −40 °C, 3.63 V), ngspice 47 measured **5.474 mV** maximum VOUT over 0.5–10 µs from `uic` with EN low and zero load. Three 6 V PMOS source-to-body junctions exceeded the 0.30 V forward limit, reaching **0.36769 V**. The earlier eight-unit clock-gated stream (`0fc4aa60…`) measured **5.855 mV** at the same point with zero screened exceedances. [Combined probe](probes/cold-start-repair/combined-high-cold-uic/measurements.json) · [Eight-unit probe](probes/cold-start-repair/high-cold-uic/measurements.json)

On the pre-change 64-unit extraction, the same stimulus reached **318.774 mV** and produced 95 forward-junction exceedances. Foundry LVS maps the three remaining violations to the same oscillator devices on both layouts. All are source-to-body forward voltages. [Pre-change probe](probes/cold-start-repair/baseline-high-cold-uic/measurements.json)

| LVS reference device | #425 extracted card | #425 peak (V) | Combined card | Combined peak (V) |
|---|---|---:|---|---:|
| `xosc_xpand1_xm_0` | XM119 | 0.36367 | XM122 | 0.36769 |
| `xosc_xring2_xp_xm_0` | XM117 | 0.35693 | XM123 | 0.36048 |
| `xosc_xpand2_xm_0` | XM116 | 0.36367 | XM124 | 0.36769 |

Replay the three local records with `bench.py check-baseline-probe`, `check-probe` and `check-prior-probe`. Use `check-prior-grid` to replay the earlier 30-case grid against its three original models.

The fleet requests cover 40 cold starts (two schematics and two extractions), 24 routed transients (including five pre-change charged-disable controls) and the 42-case schematic matrix. The cold-start and routed collectors identify added violations against their respective baselines. The extracted comparison uses [foundry LVS instance names](probes/cold-start-repair/device-names.json). After collecting the schematic matrix, `bench.py schematic-disable-stress` replays both revisions and reports added charged-disable violations by sentinel.

The five-sentinel schematic and extracted cold-start grids, charged-disable holds, loaded and enable-time regressions, and complete per-instance stress comparisons remain open on the combined design. The December 16 HV8 failure stands. The earlier 30-case grid is archived under its own input hashes. [Fleet bench](probes/cold-start-repair/bench.py) · [Earlier grid](probes/cold-start-repair/pre-keeper/measurements.json)

## Electrical results

The combined `e7d52d4d…` stream has 616 foundry-extracted devices. The nominal deck uses three estimated clock capacitances and two estimated flying-plate capacitances at 3.30 V, typical process and 25 °C. [Simulated netlist](extracted.spice) · [Electrical record](electrical.json)

Measurements at 250 µA and 10 µA are pending for this stream.

## Nominal electrical results before the clock change

The nominal simulations use the foundry device cards from the published Linux container and run for 24 µs in ngspice 47 at 3.30 V, typical process and 25 °C. The load switches on at 10 µs and releases at 20 µs. Each of the 605 foundry-extracted devices has its own PDK subcircuit call. This preserves each 10 V finger’s drift resistance, terminal capacitance and measured junction geometry. Three clock-wire capacitances and two flying-plate capacitances use the schematic estimates. The [64-unit nine-corner screen](#the-64-unit-reference-bypass) uses routed capacitance. This record is of the 605-device 64-unit stream (issue #425). [Simulated netlist](probes/bypass64/extracted.spice) · [Electrical measurements](probes/bypass64/electrical.json) · [Controlled comparison of 10 V device models](https://github.com/2AMLogic/gf180-charge-pump/pull/173#issuecomment-7404340930)

| Load | Whole hold, 10–20 µs | Settled, 18–20 µs | Release peak | Maximum including startup |
| --- | ---: | ---: | ---: | ---: |
| 250 µA | 8.453–8.678 V | 8.491–8.668 V | 8.715 V | 8.884 V |
| 10 µA | 8.493–8.672 V | 8.494–8.671 V | 8.673 V | 8.884 V |

The largest nominal forward body-junction excursion is **0.930 V** at `xdut.xp3.xm` (pfet_10v0_asym, db_forward). The screening limit is **0.30 V**. The pump specification calls for 8.0–9.0 V at 250 µA. The antifuse C1 working contract asks for 9.50–9.70 V at ≤10 µA and a 0.030 mm² integration budget when the VPP pad is removed. The #425 macro occupies **1.062912 mm²** including its five ports. The 1052 × 1647 µm core of the smallest standalone shuttle slot accommodates the outline. [Pump specification](../../spec/hv-variant.md) · [Schematic corner sweep](../../design/topology-selection-hv.md#five-corner-schematic-results-with-the-repaired-stage-1-shunt) · [Antifuse contract](https://github.com/2AMLogic/gf180-antifuse/issues/639) · [Shuttle dimensions](../../spec/run3-demo-variant.md)

A separate routed experiment adds independently pumped PMOS wells. Its five 250 µA schematic holds span 8.00669–8.65129 V with zero MOS, MIM or bipolar stress exceedances. Foundry rule DF.15b restricts its Schottky cathode geometry to the 3.3 V supply, while nine connected nets reach 5.965–9.781 V in the high-hot schematic run. With routed capacitance the experimental circuit holds 7.93029–8.43016 V at low line. The supply-domain violation blocks it for tapeout. [Experimental layout and measurements](../../sim/hv-variant/experiments/well-bias) · [Foundry COMP rules](https://gf180mcu-pdk.readthedocs.io/en/latest/physical_verification/design_manual/drm_07_06.html)

## Nine corners with routed capacitance

This section and the following electrical sections through charged shutdown record the archived eight-unit streams.

These 24 µs transients use all 549 foundry device cards, the nominal GDS capacitance matrix (378 capacitors, 15.681 pF to substrate and 2.807 pF between nets) and ideal conductors. The four corners outside the sentinel set are at 3.63 V ([ratified record](../../spec/0004-hv-stress-screen-corners.md)). The hold covers 10–20 µs with its 1 ns load edge inside the window, the settled interval 18–20 µs, the release peak 20–21 µs. [Routed circuit](capacitance.spice.gz) · [Extracted SPEF](wires.spef.gz)

**Which stream.** This record, the [load line](#load-line-at-the-five-sentinels) and the [charged shutdown](#charged-shutdown) were measured on `9d74d6ae…`, the stream before issue #374 moved the `vout` port to the west edge. That stream is kept in [`probes/north-vout`](probes/north-vout/README.md); the eight-unit west-port revision has its devices, wells and every other wire, and differs in the metal of the `vout` and `pgood` ports. On the west-port extraction (`f80a1a6a…` GDS) the 250 µA hold has been repeated at `low_line` with ideal conductors. [West-port hold and stress measurements](probes/screen-corners/README.md#west-port-loaded-hold-at-low-line)

| Corner | Whole hold at 250 µA (V) | Settled (V) | Release peak (V) | Maximum anywhere (V) | Stage-1 plate peak (V) | Forward failures | Reverse failures |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `nominal` | 8.44114–8.65332 | 8.46462–8.62985 | 8.71924 | 8.91622 | 5.78469 | 113 | 0 |
| `low_line` | 8.09258–8.53706 | 8.09260–8.28494 | 8.53703 | 8.53778 | 5.44450 | 113 | 0 |
| `release` | 8.49209–8.75048 | 8.49298–8.65556 | 8.83056 | 8.85216 | 5.54497 | 113 | 0 |
| `high_cold` | 8.21312–8.40492 | 8.22835–8.39724 | 8.45757 | 8.67815 | 5.77630 | 113 | 0 |
| `high_hot` | 8.32862–8.54591 | 8.32949–8.48117 | 8.57493 | 8.79361 | 5.85791 | 113 | 0 |
| `ff`, 25 °C | 8.24120–8.48171 | 8.24172–8.41396 | 8.48781 | 8.67716 | 5.80341 | 113 | 0 |
| `ff`, 125 °C | 8.14748–8.40656 | 8.14806–8.32207 | 8.40882 | 8.55953 | 5.78166 | 113 | 0 |
| `fs`, −40 °C | 8.29827–8.49460 | 8.30661–8.47952 | 8.58252 | 8.69517 | 5.81619 | 113 | 0 |
| `sf`, −40 °C | 8.37264–8.56317 | 8.40563–8.55197 | 8.58760 | 9.05304 | 5.92328 | 113 | 0 |

The lowest hold is 8.09258 V at `low_line`, 93 mV over the 8.0 V floor; the highest is 8.75048 V at `release`, 250 mV under 9.0 V. The largest output anywhere, start-up included, is 9.05304 V at `sf`, −40 °C, against the 9.5 V ceiling.

No screened pair exceeds its reverse bound at any corner. The stage-1 plates come closest, at 5.92328 V at `sf`, −40 °C against 6.00 V. **The forward body-junction screen still fails at all nine corners**: 1017 exceedances, the worst 1.00287 V on `xdut.xm148` at `sf`, −40 °C against 0.30 V. That miss is disclosed and open under #147.

### Forward junction current and charge

The [junction-current record](probes/junction-charge/README.md) covers **all 18 cases** on the same extraction: the nine corners at 250 µA and at 10 µA.

Across the measured cases, each enable carries **27.4–88.1 pC** through the 6 V and 10 V MOSFET junctions, at least 99.9 % in the first microsecond. The total peaks at **47.5–62.1 mA**, highest at `fs`, −40 °C and 3.63 V at both loads. The settled forward current spans **1.21 pA–5.35 nA** at zero load, **1.41 pA–5.84 nA** at 250 µA and **1.21 pA–5.36 nA** at 10 µA, with the minimum at `ss`, 25 °C, 2.97 V.

For 11,264 pulses over eight hours, continuous enable gives **35 nC–154 µC** with 1 µs or 1 ms pulses (up to **160 µC** with 1 s). Enabling once per pulse gives **0.31–1.02 µC** with 1 µs or 1 ms pulses (**0.33–66.4 µC** with 1 s). Every case fails the 0.30 V forward screen. No foundry limit on forward current or charge is available, so harmlessness is not shown. Replay with `python3 layout/hv/probes/junction-charge/bench.py check`.

### Load line at the five sentinels

HV5 is reported, not gated. The same 24 µs deck ran at 0.1, 0.5 and 1.0 mA on the same extraction, with the 0.25 mA column from the table above.

Whole 10–20 µs hold (V), load edge included; a minimum under 8.0 V is in bold:

| Corner | 0.1 mA | 0.25 mA | 0.5 mA | 1.0 mA |
| --- | ---: | ---: | ---: | ---: |
| `nominal` | 8.47368–8.65865 | 8.44114–8.65332 | 8.36591–8.64822 | 8.16166–8.63829 |
| `low_line` | 8.24738–8.53714 | 8.09258–8.53706 | **7.82118**–8.53693 | **7.21042**–8.53666 |
| `release` | 8.57370–8.76139 | 8.49209–8.75048 | 8.28975–8.73815 | **7.84401**–8.71334 |
| `high_cold` | 8.23647–8.41807 | 8.21312–8.40492 | 8.16285–8.39127 | 8.03035–8.36389 |
| `high_hot` | 8.38599–8.56295 | 8.32862–8.54591 | 8.23119–8.53338 | 8.02197–8.53338 |

Settled output, the midpoint of the 18–20 µs range (V), and the output impedance from 0.1 to 1.0 mA:

| Corner | 0.1 mA | 0.25 mA | 0.5 mA | 1.0 mA | Output impedance (kΩ) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `nominal` | 8.574 | 8.547 | 8.451 | 8.250 | 0.360 |
| `low_line` | 8.343 | 8.189 | 7.919 | 7.312 | 1.146 |
| `release` | 8.678 | 8.574 | 8.373 | 7.931 | 0.830 |
| `high_cold` | 8.333 | 8.313 | 8.249 | 8.119 | 0.239 |
| `high_hot` | 8.462 | 8.405 | 8.310 | 8.111 | 0.390 |

At 0.1 mA every sentinel holds over 8.0 V. `low_line` falls under it at 0.5 mA, and `low_line` and `release` do at 1.0 mA. The sizing load of HV2 is 0.25 mA. The 15 added runs have no reverse exceedance: the stage-1 plates peak at 5.85791 V at `high_hot`, and the largest output anywhere is 8.91622 V at `nominal`. They list 1695 forward body-junction exceedances, the worst 1.00081 V on `xdut.xm353`, the disclosed miss. The four added corners have no HV5 run. D3 of the [ratified record](../../spec/0004-hv-stress-screen-corners.md) puts them in HV5's scope, so those points remain open. Replay with `python3 layout/hv/experiments/shunt-repair/bench.py check --set loads`. [Measurements and logs](experiments/shunt-repair/loads/measurements.json)

### The light load

The OTP array's load is 10 µA and below ([#366](https://github.com/2AMLogic/gf180-charge-pump/issues/366)); issue #367 measures it on this extraction. At `nominal`, 3.30 V, typical process and 25 °C, the same 24 µs deck holds **8.49166–8.65821 V at 10 µA** and 8.49358–8.65842 V at no external load over 10–20 µs, settled 8.49343–8.65751 V and 8.49358–8.65765 V at 18–20 µs, against the 8.49157–8.67116 V recorded on the schematic wiring estimates ([eight-unit measurements](probes/bypass8-west-vout/electrical.json)): the minimum agrees to 0.09 mV and the maximum is 12.95 mV lower. Neither run has a reverse exceedance; both carry the forward body-junction miss. Held from 10 to 40 µs at 10 µA, at `low_line` and `nominal` and not at `ff`, 125 °C, the lowest corner at 10 µA, the output's window average moves by −110 µV between the first two windows at `low_line` and by −10 µV at `nominal`, then by less than the 10 µV print resolution. **Which part of a long pulse is simulated:** 30 µs of hold at two corners. **Which is argued:** the rest of a 1 s pulse and of an hours-long session, from the models' slowest time constants, 128.6 µs at the output reservoir's split midpoint and three below it, all on nodes no device reads; self-heating, ageing and silicon effects are not covered.

The shunt sweep over 0–10 µA ran on the batch fleet at `low_line` and `nominal`. At `nominal`, increasing the external load from 0 to 10 µA lowers the settled VOUT minimum by 150 µV and the maximum by 140 µV over 18–20 µs. The output shunt (`shunt2`) at `vout` draws 9.415 µA less and the stage-1 shunt (`shunt1`) at `v1` draws 0.420 µA less. The VIN supply current stays near 22.016 mA. Neither shunt conducts at `low_line`: 10 nA in the stage-1 shunt and 17 nA in the output shunt at every load, so the output is the pump's own line and falls 9.73 mV at its minimum. None of the ten cases has a reverse exceedance; every one carries the forward body-junction miss.

At the nine corners the same 24 µs deck holds **8.23114–8.76323 V at 10 µA** over 10–20 µs, lowest at `ff`, 125 °C and highest at `release`, and 8.23520–8.76279 V with no external load, at the same corners: inside the 8.0–9.0 V band at every corner at both loads. `low_line`, the lowest corner at 250 µA, is not the lowest at 10 µA: it reads 8.33690 V there, 106 mV above `ff`, 125 °C, since unloading it from 250 to 10 µA lifts its minimum by 244 mV, more than at any other corner. From no external load to 10 µA the output's minimum falls by 9.73 mV at `low_line` and by 0.53–4.06 mV at the other eight corners. No case has a reverse exceedance; all 18 carry the forward body-junction miss, 113 exceedances each, the worst 1.00287 V on `xdut.xm148` at `sf`, −40 °C. The largest output anywhere is 9.05304 V at `sf`, −40 °C at both loads, the start-up peak before the load turns on.

| Corner | Hold at 10 µA, 10–20 µs (V) | Settled at 10 µA, 18–20 µs (V) | Hold at no external load, 10–20 µs (V) | Settled at no external load, 18–20 µs (V) | Reverse failures | Forward failures |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| `nominal` | 8.49166–8.65821 | 8.49343–8.65751 | 8.49358–8.65842 | 8.49358–8.65765 | 0 | 113 |
| `low_line` | 8.33690–8.53719 | 8.33690–8.52722 | 8.34663–8.53719 | 8.34663–8.53700 | 0 | 113 |
| `release` | 8.59924–8.76323 | 8.60120–8.76208 | 8.60142–8.76279 | 8.60142–8.76228 | 0 | 113 |
| `high_cold` | 8.24972–8.41875 | 8.25097–8.41848 | 8.25103–8.41863 | 8.25110–8.41859 | 0 | 113 |
| `high_hot` | 8.41998–8.57316 | 8.41998–8.57041 | 8.42339–8.57429 | 8.42339–8.57400 | 0 | 113 |
| `ff`, 25 °C | 8.31272–8.48706 | 8.31274–8.48438 | 8.31566–8.48729 | 8.31566–8.48727 | 0 | 113 |
| `ff`, 125 °C | 8.23114–8.40841 | 8.23116–8.40517 | 8.23520–8.40848 | 8.23520–8.40823 | 0 | 113 |
| `fs`, −40 °C | 8.34775–8.52111 | 8.34927–8.52036 | 8.34939–8.52064 | 8.34939–8.52047 | 0 | 113 |
| `sf`, −40 °C | 8.40635–8.55426 | 8.40691–8.55315 | 8.40688–8.55395 | 8.40715–8.55299 | 0 | 113 |

Replay with `python3 layout/hv/experiments/shunt-repair/bench.py check --set light`, `--set shunt`, `--set nominal-light` and `--set long-hold`. [Light load](experiments/shunt-repair/README.md#the-light-load-on-this-extraction) · [Nine corners at 10 µA and no external load](experiments/shunt-repair/light/measurements.json) · [Shunt sweep](experiments/shunt-repair/shunt/measurements.json) · [Measurements](experiments/shunt-repair/nominal-light/measurements.json)

### Charged shutdown

With no load, the pump enables at 0.100–0.102 µs and EN falls at 1.000–1.002 µs. All five sentinel corners charge to at least 8 V, discharge through 0.1 V by 100 µs after EN reaches zero and hold below 0.1 V during the following 50 µs.

| Corner | Charged VOUT (V) | Last falling 0.1 V crossing after EN reaches zero (µs) | Maximum 100–150 µs after disable (V) | Supply current in that window (mA) |
| --- | ---: | ---: | ---: | ---: |
| `nominal` | 8.67053 | 21.40 | 0.03503 | 0.6087 |
| `low_line` | 8.48582 | 30.26 | 0.03967 | 0.4652 |
| `release` | 8.76429 | 30.38 | 0.03407 | 0.3955 |
| `high_cold` | 8.42196 | 14.12 | 0.03422 | 0.8601 |
| `high_hot` | 8.63667 | 25.42 | 0.03769 | 0.7171 |

Replay the archived logs with `python3 layout/hv/experiments/shunt-repair/bench.py check`. [Measurements and logs](experiments/shunt-repair/corners/measurements.json) · [Bench](experiments/shunt-repair/bench.py)

## What was measured on the former macro only

These results describe the macro before the repair, frozen in [`probes/former-macro`](probes/former-macro/README.md). They were not repeated on this one.

- **Physical wire resistance.** The loaded output with wire resistance is unverified. The one loaded run with a resistance model is of a still earlier macro; it collapsed, and its resistance graph fell back on every net. [Routed interconnect](probes/former-macro/README.md#routed-interconnect-at-250-µa)
- **External supply on VOUT with the pump disabled.** The former macro sinks 34.82 mA at 10 V against a proposed 50 µA limit, so sharing an external VPP pin requires isolation. [Four-run comparison](probes/external-vpp/results.json)
- **Junction current at start-up.** XN2’s two drain junctions carry 26.89 mA just after enable rises. [Raw log](probes/forward-bias.log.gz)
- **A deep n-well diode on the output pad** is **`not compatible` at both sizes**, 50 × 50 µm and 1.7 × 1.9 µm. [Probe record](probes/output-diode/README.md)
- **The count of reference-bypass units.** Eight units keep the stage-1 plates under 6.0 V at the nine corners on both macros. The 100 mV rule that sized them asks for 64 units, on the extraction before the bypass landed ([corner record](probes/screen-corners/README.md)); on this macro the thinnest margin is 76.7 mV with eight.

The search for the repair is recorded in [`shunt-knee`](probes/shunt-knee/README.md), [`shunt-drive`](probes/shunt-drive/README.md) and [`shunt-repair`](probes/shunt-repair/README.md). The other direction, [`knee`](experiments/shunt-knee/README.md), put the stage-1 switches at 6.00249 V in its schematic sweep and was not chosen.

## Physical verification

| Check | Result |
| --- | --- |
| Foundry LVS | All 616 devices, 60 nets and five pins match. Removing the VOUT pad via makes LVS fail. The two 2.2 MΩ bleeders each extract as a continuous 2200 µm × 1 µm folded-poly resistor. |
| Patched 10 V junctions | All 8 NFET and 64 PFET fingers measure W = 40 µm, L = 0.6 µm, AD = 37.6 µm² and PD = 41.88 µm. Relative to the stock cell, each drain gains 2.8 µm² and 0.14 µm of perimeter. AS = 17.6 µm² and PS = 80.88 µm. |
| Shuttle block DRC | Six hierarchical markers on the published deck (antenna and density decks not run), three DF.13_MV and three MDN.17, all inside the unmodified PFET PCell. The two rule-file changes of foundry PR #55 cleared these six on an earlier stream; that paired run was not repeated on this one. |
| Shuttle quarter-slot precheck | Measured on the eight-unit stream before `vout` moved (`9d74d6ae…`, [`probes/north-vout`](probes/north-vout/README.md)) and not repeated: `CHARGE_PUMP_HV` placed inside `slot_0p5x0p5` (`charge_pump_hv_quarter.oas`, top `charge_pump_hv_quarter`, 0 XOR polygon diffs across 29 layers) with whole-chip dummy fill (`COMP_FILL`, `POLY2_FILL`, `METAL1_FILL`, `METAL2_FILL`) and a four-pin north pad hookup (`VDD`, `VSS`, `EN`, `PGOOD`; `VOUT` deliberately unrouted pending the HV pad decision) passes `CheckTopLevel`, `CheckSize`, CoB `CheckPadMask`, `KLayout.Density` (0, against 62 on the unfilled frame control), `ZeroAreaPolygons` (0), and `Antenna` (0) on precheck 1.8.2 (PDK `90e033b`). Gating `KLayout.DRC` reports the same six PFET markers (`3 × DF.13_MV`, `3 × MDN.17`, 0 frame interactions, none added by fill or routing), and non-gating `Magic.DRC` reports the same 1,008 warnings (0 on the frame control). Full-die foundry LVS matches all 549 devices, 57 nets and five pins of the macro through the four pads. The `VOUT` HV pad path and the December 10 foundry-fix/waiver disposition remain open (#210/#147). [Full-die precheck record](precheck/README.md) · [Machine-readable results](precheck/results.json) · [Pad assignment](precheck/pad_assignment.json) · [Full-die LVS](precheck/lvs_results.json) |
| klayout-tools DRC | Zero violations on the upstream tap-distance correction from PR #8900. |
| klayout-tools LVS | The upstream deep-well correction matches all 616 devices, 60 nets and five pins. Removing the VOUT via makes LVS report one split net. On the [former macro](probes/former-macro/README.md) the independent project extraction of PR #8925 matches the foundry drain and source geometry on all 72 high-voltage fingers; it was not repeated on this one, whose foundry-side junctions are measured in [`verification.json`](verification.json). The electrical simulations use the foundry cards. [Per-finger comparison](probes/junction-comparison.json) · [Project extraction](https://github.com/2AMLogic/klayout-tools/pull/8925#issuecomment-7409424956) |
| klayout-tools ERC | **0 findings** on the pinned klt 0.9.2. `vdd`, `vss` and `vout` each resolve to one labelled island, and the substrate, the nine `vdd` wells, the ten bandgap base tubs and the sixteen `vout` deep wells are checked ties. The 37 wells biased at `vr` (19), `v1` (2) and `v2` (16) are **disclosed as undeclared**, not checked by the report: the stream labels no internal net, so `klt erc` cannot name their bias. Removing the VDD pad via leaves every island count at one and raises nine missing-tie findings on the `vdd` wells. [Report](erc/report.json) · [VDD pad open](erc/vdd-open.json) · [Spec](erc/supply-spec.json) |

The block checks were repeated on the combined clock-gated 64-unit stream (issue #422): the same six markers and no new one, a full LVS match, a clean ERC. The block verification uses the wafer.space container pinned in `shuttle_pin.py`, KLayout 0.30.13 and wafer.space precheck 1.8.2 and PDK revision `90e033b`. In a paired run on the stream before `vout` moved (`9d74d6ae…`) in that image (2026-12-23, [`deck-comparison.json`](deck-comparison.json)), the stock deck reports six markers, all inside `PFET_10V0_ASYM_PAIR_W40_L0P6`, and the two proposed rule corrections clear all six. The [archived eight-unit device netlist](probes/bypass8-west-vout/extracted.spice) has SHA-256 `f3b0be8ad22ee1d27de031f0a055361a5bf20e66365d745e1e4a679e68d3fc3b`. [Earlier Linux run on the macro before the reference bypass](https://github.com/2AMLogic/gf180-charge-pump/actions/runs/47312623472) · [Earlier shuttle pin](https://github.com/2AMLogic/gf180-charge-pump/blob/43e1b5bde15c7f14b8e542607698a98cd0325de2/layout/hv/verification.json) · [Physical checks](verification.json) · [Paired DRC run](deck-comparison.json) · [Foundry correction](https://github.com/fossi-foundation/globalfoundries-pdk-libs-gf180mcu_fd_pv/pull/55) · [Accepted drain geometry](https://github.com/2AMLogic/klayout-tools/issues/8839#issuecomment-7403124031) · [Deep-well correction on the earlier 22-unit layout](https://github.com/2AMLogic/klayout-tools/pull/8902#issuecomment-7404740306) · [Tap-distance DRC](https://github.com/2AMLogic/klayout-tools/pull/8900) · [PFET drain extraction](https://github.com/2AMLogic/klayout-tools/issues/8901)

## Supply and well ties

The macro draws 72 well islands. The 40 Nwell (21/0) islands are nine `vdd` wells (bandgap reference and driver), 19 `vr` wells (oscillator, power-good comparator and shunt error amplifiers), two `v1` wells (stage one) and the ten vertical-PNP base tubs at `vss`. The other 32 are DNwell (12/0), the bodies of the 10 V stage pairs, which draw no Nwell: 16 at `v2` and 16 at `vout`. Each class takes its net from the bulk terminal in `foundry-reference.spice`, and `run_erc.py` refuses an island whose net no class names. The checked ties are `vdd_wells`, `bandgap_base`, `vout_wells` and the substrate. `vr_wells`, `v1_wells` and `v2_wells` are named in `ties_disclosure.undeclared_classes`, because the stream carries one label per port and none for an internal net. On a copy that labels one tap contact of each of those three classes, every other well of the class is strapped to the same conductor as its anchor. That run does not name the conductor. Deleting the tap contacts of one well in each class reports exactly those three wells, and moving every label onto another class's anchor reports all 37. [Well ties](erc/well-ties.json) · [Runner](erc/run_erc.py)

## Fixed-orientation placement

Each randomized MaxRects search uses 12 seeds and 1,024 trials per seed, translating the source PCells with all dimensions and orientations fixed. Each 10 V PCell contains a mirrored finger pair. GDS readback verifies the device inventory. The percentages measure projected functional polygons inside the device rectangle, before interconnect and without density fill. [Packing measurements](packing.json)

### The 549-device macro

This study was run on the 549-device layout before the 64-unit bypass and the clock change.

On 2026-12-24 the search ran on `charge_pump_hv.gds` as it was that day (SHA-256 `9d74d6ae…`, now [`probes/north-vout`](probes/north-vout/README.md)) and moved its 513 PCells, none of which the port move of issue #374 changes; the 36 `*_ASYM_PAIR` cells hold two fingers each. Every figure here is **placement only**: the placements are unrouted, have not been checked by DRC or LVS, and are not the committed macro. The search minimizes area at any aspect ratio; the guarded placement is 1 : 7.1.

| Placement constraint | Device rectangle | Without pads | Five pads on the outline | Best open area | Between PCells |
| --- | --- | ---: | ---: | ---: | ---: |
| PCells may abut | 372.94 × 1036.82 µm | 0.386672 mm² | 0.394130 mm² | 12.61% | 0.97% |
| 0.6 µm capacitor clearance and 1 µm core clearance per side | 535.24 × 806.76 µm | 0.431810 mm² | 0.442515 mm² | 21.74% | 11.33% |
| Devices grouped with their routed guard rings | 267.74 × 1913.58 µm | 0.512342 mm² | 0.517697 mm² | 29.49% | 25.26% |

**Floor.** A placement cannot be smaller than the rectangles it reserves. Each PCell or group reserves its box plus its clearance. The reserved rectangles never overlap, and each overhangs the device rectangle by no more than the largest overhang at its edge. That bounds the device rectangle's area from below, at any aspect ratio and before any inter-block metal, at **0.382902 mm²** abutting, **0.419007 mm²** spaced and **0.473542 mm²** guarded. `search.py` records this bound as an open fraction, 11.75%, 19.35% and 23.34%; the area is the functional-polygon area inside the pieces' boxes divided by one minus the fraction. That polygon area is 0.337923 mm² for single PCells and 0.363003 mm² with the routed groups, whose metal extends past their PCells' rectangle. The 149 MIM plates are 0.231392 mm² of it. The best placements lie 1.0%, 3.1% and 8.2% above their floors.

The search places PCells only. Counted as area, the five 20 × 20 µm interface pads add **0.002 mm²**, which puts the floors at 0.384902, 0.421007 and 0.475542 mm². The floor holds at any aspect ratio, so it takes no more than that. The exported macro views below keep their ports on the outline, in a strip along an edge: 20 µm wide for the pads alone; in the routed macro above the four 3.3 V ports lie in the 27.4 µm channel along the north edge and the `vout` port adds 7.4 µm on the west. Along the shorter side of each best placement a 20 µm strip adds 0.007459, 0.010705 and 0.005355 mm², the with-pads figures in the table.

**What placement does not show.** Only a routed layout demonstrates an area. The eight-unit west-port macro measures **0.867436 mm²** with its ports, 0.859782 mm² before `vout` moved, 0.815357 mm² without, and **53.38%** open. No routed layout of these 549 devices exists between that and the floors. The 5 V pump's routed packing, **7.35%** open, is a method check only. It is the same measurement on another device set: there the search abutted to 1.37% open, its closest DRC-clean placement before routing is 4.93%, and the routed layout is 7.35%. Here the devices hold more space inside their own PCells, so the 11.75% abutting floor is above that routed figure. The floor comes from the devices, not from the search budget. [5 V packing](../packing/README.md)

### The earlier 412-PCell macro

Before the reference bypass and the stage-1 repair, the same search ran on the macro whose outline was 966.29 × 882.73 µm, on 412 source PCells.

| Placement constraint | Best open area |
| --- | ---: |
| PCells may abut | 12.96% |
| 0.6 µm capacitor clearance and 1 µm core clearance per side | 20.75% |
| Devices grouped with their routed guard rings | 30.09% |

Only 1.10% of its best abutting placement lies between PCell rectangles. Empty space inside those PCells sets a **12.00%** lower bound for placement alone. The eight-unit routed GDS measured **53.38%** open (53.385 %; the macro before the stage-1 repair 53.383 %).

## LibreLane macro views

`export_macro.py` exports two drop-in, pad-free (`0` `37/0` passivation shapes), origin-`(0.000, 0.000)` macro bundles sharing the identical 5-pin port interface (`vdd`, `vss`, `en`, `vout`, `pgood`) and `0/0` `PR_bndry` box, for the `850 × 1034` µm Run 3 bay (`python layout/hv/export_macro.py --check` verifies byte-for-byte reproduction of all ten files). **The high-voltage macro no longer fits that bay: at 869.28 × 1250.75 µm it is 19.28 µm too wide and 216.75 µm too tall.** The stage-1 repair first took it 0.25 µm over in height, and the 64-unit bypass takes it further. The 5 V macro fits. The [operator ruling of 2026-12-25](https://github.com/2AMLogic/gf180-charge-pump/issues/271#issuecomment-8069628541) settles this: Run 3 stays as certified in release A.5, and that ruling asked the next die for a bay at least 1034.25 µm tall, and the 64-unit macro needs at least 869.28 × 1250.75 µm. The standalone `slot_0p5x0p5` core (1052 × 1647 µm) still takes it:

1. **`charge_pump_hv_macro`** (`869.280 × 1250.750` µm, 616 devices, 60 nets): translates `CHARGE_PUMP_HV` by `(+25.000, 0.000)` µm with zero polygon XOR across all 28 physical layers (`6` hierarchical `PFET_10V0_ASYM` deck-bug markers on stock `open_pdks 90e033b`). [Exporter](export_macro.py) · [HV GDS](charge_pump_hv_macro.gds) · [HV LEF](charge_pump_hv_macro.lef) · [HV Verilog](charge_pump_hv_macro.v) · [HV Liberty](charge_pump_hv_macro.lib) · [HV LVS SPICE](charge_pump_hv_macro.spice)
2. **`charge_pump_5v_compact_macro`** (`558.430 × 978.120` µm, 564 devices, 39 nets): rotates the physically routed 5 V pump (`layout/packing/routed/charge_pump.gds`) 90° CCW, shifts its origin to `(0.000, 0.000)` µm, clears internal `34/10` subcircuit labels, and applies on-grid `DV.8` and `Vn.2b` pad-via cleanups (`0` KLayout DRC + Antenna markers on stock `open_pdks 90e033b`, repeated on 2026-12-25 on the stream from the re-replayed routed pump, #386). The exporter's `SB.13` widening no longer adds anything: the routed source already meets the 2 um² minimum ([minimum SAB area](../README.md#minimum-salicide-block-area-384)). [5 V GDS](charge_pump_5v_compact_macro.gds) · [5 V LEF](charge_pump_5v_compact_macro.lef) · [5 V Verilog](charge_pump_5v_compact_macro.v) · [5 V Liberty](charge_pump_5v_compact_macro.lib) · [5 V LVS SPICE](charge_pump_5v_compact_macro.spice)

| Macro | Pin | Direction | Use | `Metal5` port rectangle (µm) | Label center (µm) | Edge |
| --- | --- | --- | --- | ---: | ---: | --- |
| `charge_pump_hv_macro` | `vdd` | `INOUT` | `POWER` | `(25.000, 1230.750) – (45.000, 1250.750)` | `(35.000, 1240.750)` | north |
| `charge_pump_hv_macro` | `vss` | `INOUT` | `GROUND` | `(65.000, 1230.750) – (85.000, 1250.750)` | `(75.000, 1240.750)` | north |
| `charge_pump_hv_macro` | `en` | `INPUT` | `SIGNAL` | `(105.000, 1230.750) – (125.000, 1250.750)` | `(115.000, 1240.750)` | north |
| `charge_pump_hv_macro` | `vout` | `INOUT` | `SIGNAL` | `(0.000, 20.000) – (20.000, 40.000)` | `(10.000, 30.000)` | west |
| `charge_pump_hv_macro` | `pgood` | `OUTPUT` | `SIGNAL` | `(145.000, 1230.750) – (165.000, 1250.750)` | `(155.000, 1240.750)` | north |
| `charge_pump_5v_compact_macro` | `vdd` | `INOUT` | `POWER` | `(0.000, 2.000) – (20.000, 22.000)` | `(10.000, 12.000)` | west |
| `charge_pump_5v_compact_macro` | `vss` | `INOUT` | `GROUND` | `(0.000, 42.000) – (20.000, 62.000)` | `(10.000, 52.000)` | west |
| `charge_pump_5v_compact_macro` | `en` | `INPUT` | `SIGNAL` | `(0.000, 82.000) – (20.000, 102.000)` | `(10.000, 92.000)` | west |
| `charge_pump_5v_compact_macro` | `vout` | `INOUT` | `SIGNAL` | `(0.000, 122.000) – (20.000, 142.000)` | `(10.000, 132.000)` | west |
| `charge_pump_5v_compact_macro` | `pgood` | `OUTPUT` | `SIGNAL` | `(0.000, 162.000) – (20.000, 182.000)` | `(10.000, 172.000)` | west |

## Ports and the `vout` spacing

`vout` is the only port above 3.3 V, so it leaves alone on the **west edge**, 20 µm above the south-west corner. `vdd`, `vss`, `en` and `pgood` stay together in one row on the **north edge** at the 40 µm pitch. No 3.3 V wire has to leave the macro beside the high-voltage one or cross it. The port is reached from the foot of the `vout` spine: the spine runs on down the west margin below the lowest row, turns west on Metal3 and lands on its Metal5 pad through Metal4, the stack the north ports use.

**Outline.** With its five ports the macro is **869.28 × 1250.75 µm, 1.087252 mm²**. The **device rectangle** of [`record.json`](record.json), `device_rectangle_um2`, the envelope of the placed PCell boxes without routing margin or ports, is **838.98 × 1215.15 µm, 1.019487 mm²**. That is a measurement of this layout, not a delivered pad-less macro. The builder caps the top row width at 950 µm (`MAX_ROW_WIDTH` in `generate.py`) so the outline stays inside the 1052 µm core.

| Distance | Value | How it is set or measured |
| --- | --- | --- |
| `vout` port to the 3.3 V ports | 1190.75 µm | top of the `vout` port to the bottom of the north pad row, measured by `export_macro.py` |
| `vout` port to the south edge | 20 µm | `VOUT_SOUTH` in `generate.py` |
| `vout` port to the core's west edge, on every layer | 5 µm | `VOUT_CLEAR` in `generate.py`; no metal of another net inside the macro comes nearer |
| `vout` metal to the net of a 3.3 V port, same layer, inside the macro | 0.30 µm on Metal1 and Metal2, 0.40 µm on Metal3 | measured by `export_macro.py`, internal routing included |
| The same on Metal4 and Metal5 | at least 7.6 µm and 1.26 µm to any other net's metal | the same |

**Inside the macro the routing keeps the deck's pitch for `vout` as for every other net.** The least lateral space between `vout` metal and a 3.3 V port's net is 0.30 µm on Metal1 and Metal2 and 0.40 µm on Metal3, no different from the space to any other net: the router does not know a net's voltage, and issue #374 moved the ports, not the routing. Where shapes of different nets lie one over the other on neighbouring metals, only the interlevel dielectric separates them. `vout` metal lies directly across the metal of a 3.3 V port that way over 0.288 µm² between Metal1 and Metal2 and 6.08 µm² between Metal2 and Metal3 and 0.16 µm² between Metal3 and Metal4, with 0.60 µm of dielectric in each case. The dielectric figures are the PDK's 2.5D stack (`libs.tech/klayout/tech/d25/gf180mcu.lyd25`): 0.60 µm between each pair of Metal1 to Metal4, 0.90 µm under Metal5. `export_macro.py` measures all of this on the exported macro (`vout_separation` in its summary, giving the lower and the upper bound of a figure where they differ) and refuses a `vout` port within 20 µm of another port or on the edge of a 3.3 V port.

**What is required.** The deck's metal rules do not depend on the voltage a wire carries: `M.2a` asks 0.28 µm between neighbouring Metal2 to Metal5 wires, and the wide-metal rules `MT.2a` and `MT.2b` 0.38–0.46 µm and 0.60 µm. DRC passes, so the layout meets them, and nothing more follows from them. **This repo holds no foundry figure for the space a 9.70 V wire needs beside a 3.3 V one**, and the deck has none to give. Whether 0.30–0.40 µm is enough inside the macro at 9.70 V against 3.63 V cannot be determined from the available data.

**What a parent chip should keep.** Outside the macro keep **20 µm** between `vout` metal and any 3.3 V port or wire: take the four 3.3 V ports off the north edge, and route no 3.3 V wire along the west edge beside the `vout` port. The figure is a **design choice**, not a foundry rating: the gap between neighbouring interface pads, 33 times `MT.2b`. The macro keeps the same 20 µm between the `vout` port and its own south edge. No voltage-dependent figure exists from which a smaller one could be justified.

## Reproduce

Set `PDK_ROOT` to the parent of the GF180D installation at open_pdks `f6eeac7`. The PCell build uses the merged drain correction. Its GDS and both LVS references reproduce byte for byte. [Upstream drain correction](https://github.com/2AMLogic/klayout-tools/pull/8858) Docker supplies the published shuttle runs. The simulator is ngspice 47.

```sh
uv venv --python 3.12 /tmp/gf180-hv-tools
. /tmp/gf180-hv-tools/bin/activate
uv pip install 'klayout==0.30.13' 'klayout-tools @ git+https://github.com/2AMLogic/klayout-tools@4ef0439b6a0c54c2e2d18217410f420b0541a08e'
python layout/hv/generate.py --check
klt render layout/hv/charge_pump_hv.gds --width 1250 --height 1150 --no-labels --fit geometry -o /tmp/gf180-hv-render
uv pip install 'klayout-tools @ git+https://github.com/2AMLogic/klayout-tools@a0916f72aede7e6116ba9b36562d11237ef339af'
uv venv --python 3.12 /tmp/gf180-hv-lvs
uv pip install --python /tmp/gf180-hv-lvs/bin/python 'klayout==0.30.13' 'klayout-tools @ git+https://github.com/2AMLogic/klayout-tools@57e1fcf7be4a4252944f7ce7554072b501dbd42b'
python layout/hv/verify.py --work /tmp/gf180-hv-verify --lvs-klt /tmp/gf180-hv-lvs/bin/klt --check
python layout/hv/simulate_extracted.py /tmp/gf180-hv-verify
```

The verification command writes its databases before returning a failure for the remaining signoff findings. `python layout/hv/erc/run_erc.py --check` reruns the supply and well-tie ERC, the VDD pad open and the well-tie controls and compares them with the committed evidence. It needs the pinned release from `signoff/requirements.txt` on `PATH`. The packing search needs a C++17 compiler and repeats the 549-device entries of `packing.json` on the archived north-port stream (`9d74d6ae…`). Use `abut`, `spaced` or `guarded` as the mode.

```sh
mode=abut
uv run --no-project --with klayout==0.30.14 python layout/packing/search.py \
    --stream layout/hv/probes/north-vout/charge_pump_hv.gds \
    --record layout/hv/probes/north-vout/record.json \
    --mode "$mode" --seeds 12 --trials 1024 --jobs 2 --output "/tmp/pump-hv-pack-$mode"
```
