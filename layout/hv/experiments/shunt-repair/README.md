# The stage-1 shunt repair: generated, laid out, verified and extracted

**The `repair` circuit PR #320 measured on the 24 µs deck was the eight-unit macro.** Its patch to `design/generate_netlist.py` was applied on 2026-12-23 and regenerates a netlist byte for byte equal to the measured [`repair.spice`](../../probes/shunt-repair/repair.spice) (`9673ae94…`); the unchanged layout generator draws it. The north-port stream used for the routed benches is archived under [`north-vout`](../../probes/north-vout/README.md). The nominal device-card results and block verification are archived with the [eight-unit west-port stream](../../probes/bypass8-west-vout/record.json). The macro carries **549 foundry devices on 57 nets**, and foundry LVS matches every one of them. On its own device cards at 3.30 V, typical process and 25 °C, it holds **8.45107–8.67612 V at 250 µA**, against 8.23948–8.43407 V on the [former macro](../../probes/former-macro/README.md). In its 42-case schematic sweep the netlist holds all five sentinels inside 8.0–9.0 V at 250 µA with **zero reverse exceedances and a 6 V MOS peak of 5.84188 V**, where the `knee` candidate failed the 6.0 V class at 6.00249 V. **The operator chose this circuit, the `diode` option, on 2026-12-22**, on the condition that it shows the fast-hot corner on its own extraction ([ruling](../../../../design/topology-selection-hv.md#the-operator-chooses-diode-2026-12-22)). It does: at `ff`, 125 °C and 3.63 V it holds **8.14748–8.40656 V at 250 µA over the whole 10–20 µs hold**, where the former macro holds 7.79803–8.04296 V ([record](fast-hot/measurements.json)). The nine corners at 250 µA hold **8.09258–8.75048 V** on that extraction, with 0 reverse exceedances and stage-1 plates at or below 5.92328 V ([screen](#the-nine-corner-screen-on-this-extraction)). At 10 µA and at no external load, the OTP array's load, the nine corners hold **8.23114–8.76323 V at 10 µA** and 8.23520–8.76279 V at no external load, the lowest at `ff`, 125 °C and the highest at `release`, with 0 reverse exceedances; `low_line`, the lowest at 250 µA, is not the lowest at 10 µA. At `nominal` the two loads hold 8.49166–8.65821 V and 8.49358–8.65842 V, and held from 10 to 40 µs the output's window average moves by less than 10 µV after its second window at `low_line` and `nominal` ([light load](#the-light-load-on-this-extraction)). [Repair patch](repair.patch) · [North-port GDS](../../probes/north-vout/charge_pump_hv.gds) · [North-port record](../../probes/north-vout/record.json) · [Verification](../../probes/bypass8-west-vout/verification.json) · [Routed circuit](../../capacitance.spice.gz) · [Nine-corner bench](bench.py)

> **Which stream.** The simulation records here were measured on `9d74d6ae…`, the macro of 2026-12-23 with all five ports in the north pad row. Issue #374 moved `vout` to the west edge on 2026-12-24; the devices and every other wire did not change, that stream is kept in [`../../probes/north-vout`](../../probes/north-vout/README.md), and the bench reads it from there. The tables below are as measured.

Issue #271. The record extends the three before it: the diodes ([`../shunt-knee`](../shunt-knee/README.md)), the added drive ([`../../probes/shunt-drive`](../../probes/shunt-drive/README.md)) and the circuit selection ([`../../probes/shunt-repair`](../../probes/shunt-repair/README.md)).

## The macro

| Figure | Former macro | Repair macro (landed) |
| --- | ---: | ---: |
| Netlist SHA-256 | `b1df6722412c…` | `9673ae94b829…` |
| GDS SHA-256 | `38102cdc8b93…` | `9d74d6aeea82…` |
| Foundry devices | 455 | 549 |
| `nfet_06v0` fingers | 48 | 88 |
| `nfet_03v3` / `pfet_03v3` (clock drivers) | 48 / 91 | 72 / 115 |
| `pfet_06v0` fingers (stage-1 switches) | 8 | 16 |
| MIM units | 151 | 149 |
| Nets | 56 | 57 |
| Outline (µm) | 831.31 × 1014.03 | 831.31 × 1034.25 |
| Outline area (mm²) | 0.842973 | 0.859782 |
| Open functional area | 53.38 % | 53.38 % |
| Output divider (squares) | 60:10, 8.5 V target | 62:10, 8.7 V target |

The layout generator needed no change. It reads the netlist and draws the diode-connected copy of the clamp as a second 40-finger `nfet_06v0`, each gate routed to its own drain; the clock drivers as 24 inverter copies per polarity; each stage-1 PMOS switch as six fingers of 80 µm; the output divider's high side as a 32-square and a 30-square resistor above the same midpoint; and no capacitor from the stage-1 amplifier's gate to the tap. The placer re-packs the macro: the outline grows 20.22 µm in height and none in width, and the sixteen `vout` deep wells move with their stage pairs. That move is the only change the supply ERC's spec takes; the composer's stream pin and the quarter-slot placement centred on the core window (`dy` 748 µm) are the other two files the [patch](repair.patch) touches beside the netlist generator.

## Physical checks

| Check | Former macro | Repair macro (landed) |
| --- | --- | --- |
| Foundry LVS | 455 devices, 56 nets, 5 pins match | 549 devices, 57 nets, 5 pins match |
| Foundry DRC, published deck | 6 markers: 3 `DF.13_MV`, 3 `MDN.17` | 6 markers: 3 `DF.13_MV`, 3 `MDN.17` |
| klt DRC | 0 violations | 0 violations |
| klt LVS | match | match |
| 10 V junction geometry | match | match |
| Control: VOUT pad via removed | foundry mismatch, klt mismatch | foundry mismatch, klt mismatch |
| Supply ERC | clean, 0 findings | clean, 0 findings |
| Quarter-slot die, composed (PR #323 flow) | `dy` 758 µm, 0 XOR over 29 layers | `dy` 748 µm, 0 XOR over 29 layers, pad routing and dummy fill generated |
| Quarter-slot precheck on the filled die | **fails**, exit 1: 6 KLayout DRC markers, 0 density, 0 antenna, 0 zero-area | **fails**, exit 1: 6 KLayout DRC markers, 0 density, 0 antenna, 0 zero-area |

The checks ran before the swap, with the tools and pins of the former macro’s record: the same shuttle image and PDK, the same klt commits for the project DRC (`a0916f72aede`) and LVS (`57e1fcf7be4a`), and klt 0.9.2 for the ERC. The six DRC markers are the disclosed ones inside `PFET_10V0_ASYM_PAIR_W40_L0P6`. The composed die places the macro at `dy` = 748 µm, centred on the core window, with 0 XOR differences over 29 layers, no frame overlap and the pad routing and dummy fill the compose flow derives ([compose record](../../precheck/charge_pump_hv_quarter.compose.json), [die](../../precheck/charge_pump_hv_quarter.oas)). **The shuttle precheck on that die fails, on the former die's findings and no others:** the same six markers inside `PFET_10V0_ASYM_PAIR_W40_L0P6` gate it (3 `DF.13_MV`, 3 `MDN.17`), and Magic reports the same 1,008 non-gating warnings. The six stay open under #210; the repair neither adds one nor clears one. [Precheck results](../../precheck/results.json) · [Markers](../../precheck/markers.tsv) The supply ERC ties 9 `vdd` wells, 10 bandgap base tubs and 16 `vout` deep wells to their nets, finds one labelled island per supply, and discloses the same 35 wells at `vr`, `v1` and `v2` as undeclared; the VDD pad open raises 9 missing ties. [Verification](../../probes/bypass8-west-vout/verification.json) · [ERC report](../../probes/bypass8-west-vout/erc/report.json) · [Supply spec](../../probes/bypass8-west-vout/erc/supply-spec.json) · [Well ties](../../probes/bypass8-west-vout/erc/well-ties.json)

## The routed circuit

`klt extract` on this stream gives 549 devices on 57 nets and the routed-capacitance matrix: **378 distinct capacitors, 15.680773 pF to substrate and 2.807467 pF between nets**, against 369, 14.744 pF and 2.673 pF on the former macro. The circuit is the foundry device cards of this stream with that matrix and ideal conductors (`020c1b9aefe2…`). [Circuit](../../capacitance.spice.gz) · [Extracted SPEF](../../wires.spef.gz)

## Nominal output on the foundry device cards

Two 24 µs transients at 3.30 V, typical process and 25 °C on the macro's 549 device cards with the schematic's five wiring and plate estimates and ideal conductors (`f3b0be8a…`). [Netlist](../../probes/bypass8-west-vout/extracted.spice) · [Measurements](../../probes/bypass8-west-vout/electrical.json)

| Load | Circuit | Whole hold, 10–20 µs | Settled, 18–20 µs | Release peak | Maximum including start-up | Worst forward junction |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| 250 µA | former | 8.23948–8.43407 V | 8.27855–8.42104 V | 8.46375 V | 8.63521 V | 0.91184 V on `xdut.xn2.xm` |
| 250 µA | repair | 8.45107–8.67612 V | 8.49031–8.66784 V | 8.71442 V | 8.90330 V | 0.92959 V on `xdut.xp3.xm` |
| 10 µA | former | 8.27890–8.42349 V | 8.28039–8.42293 V | 8.42461 V | 8.63521 V | 0.91184 V on `xdut.xn2.xm` |
| 10 µA | repair | 8.49157–8.67116 V | 8.49317–8.67061 V | 8.67224 V | 8.90330 V | 0.92959 V on `xdut.xp3.xm` |

At the sizing load the repair lifts the nominal hold by 0.21–0.24 V, the 62:10 divider's 0.2 V and the wider clock swing together. The forward body-junction excursion is the disclosed one and moves by 18 mV.

## The 42-case schematic sweep of the repair netlist

The sentinel matrix of `sim/hv-variant/compare.py` on the repair netlist `9673ae94b829…`, a `klt sim` deck list on the batch fleet in ngspice 47. **All 42 cases returned** from one submission of six jobs on 2026-12-23, and [`hv-variant.json`](../../../../sim/hv-variant/records/hv-variant.json) records them with their logs. The sweep passes: its 6 V MOS peak is **5.84188 V at `high_hot`**, 158 mV under the class and 37 mV below the former netlist's 5.87893 V, and it counts **no reverse exceedance** in any of the 42 cases. The former netlist's column is its own [frozen record](../../probes/former-macro/hv-variant.json.gz). An earlier submission returned 39 of the 42 cases and was not recorded. The figures this page quoted from it repeat here to every printed digit, except the repair's two `loaded_` rows, where the page had copied the hold's extremes in place of the settled window's.

| Summary of the 20 schematic load cases | Former netlist | Repair netlist |
| --- | ---: | ---: |
| `hold_min_v` | 8.01188 | 8.18389 |
| `hold_max_v` | 8.54317 | 8.78572 |
| `loaded_min_v`, settled | 8.01650 | 8.18405 |
| `loaded_max_v`, settled | 8.53125 | 8.77742 |
| `zero_load_max_v` | 8.54092 | 8.79584 |
| `release_peak_v` | 8.69110 | 8.91268 |
| `all_max_v` | 8.69393 | 8.91487 |
| `ripple_max_v` | 0.19998 | 0.24040 |
| `six_v_max_v` | 5.87893 | 5.84188 |
| `reverse_exceedances` | 0 | 0 |
| `forward_exceedances` | 1744 | 2012 |
| `forward_junction_max_v` | 0.99521 | 1.00951 |
| `sizing_band_pass_sentinels` | 5 | 5 |

| Sentinel | Former hold at 250 µA (V) | Repair hold at 250 µA (V) |
| --- | ---: | ---: |
| `nominal` | 8.23497–8.44177 | 8.44296–8.68502 |
| `low_line` | 8.01643–8.46632 | 8.18389–8.61761 |
| `release` | 8.32894–8.54317 | 8.54002–8.78572 |
| `high_cold` | 8.01188–8.20946 | 8.21387–8.44784 |
| `high_hot` | 8.21496–8.44045 | 8.40625–8.64371 |

The thinnest sentinel margin rises from 11.88 mV at `high_cold` to 183.89 mV at `low_line`. At 1.0 mA the whole hold's minimum is 7.34736 V at `low_line`, 7.96662 V at `release`, 8.09925 V at `high_cold`, 8.11499 V at `high_hot` and 8.22179 V at `nominal`, where the former netlist reads 6.91195 V at `low_line` and is under 8.0 V at all five; HV5 is reported, not gated. The two open-clamp controls hold 8.32329–8.57427 V at `high_cold` and 8.66021–9.02342 V at `release` and peak at 9.03185 V.

## The fast-hot corner on this extraction

`load-ff_125c`, the routed bench's 24 µs load deck at `ff`, 125 °C, 3.63 V, on this macro's 549 device cards and routed capacitance with ideal conductors, in ngspice 47. It ran as one unit on the submitting host, not on the batch fleet. `bench.py check --set fast-hot` replays its archived log against the GDS, the circuit and the deck.

| Macro | Hold at 250 µA, 10–20 µs (V) | Settled, 18–20 µs (V) | Release peak (V) | Maximum anywhere (V) | Stage-1 plate peak (V) | Tap peak (V) | Reverse exceedances | Forward exceedances, worst (V) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Former ([record](../../probes/routed-corners/added/measurements.json)) | 7.79803–8.04296 | 7.79874–7.93979 | 8.06520 | 8.13082 | 5.71108 | 5.27439 | 0 | 104, 0.77414 on `xdut.xm258` |
| Repair ([record](fast-hot/measurements.json)) | **8.14748–8.40656** | 8.14806–8.32207 | 8.40882 | 8.55953 | 5.78166 | 5.70270 | 0 | 113, 0.80033 on `xdut.xm353` |

The hold clears the 8.0 V floor by 147.48 mV at its minimum and stays 593 mV under 9.0 V. The tap's peak rises 0.43 V and the stage-1 plates' 71 mV; both stay inside the 6.0 V class, the plates by 218 mV. The forward body-junction excursion stays over its 0.30 V screening limit, as on the former macro. The [fleet's run of the same deck](corners/measurements.json) in the screen below holds 8.14748–8.40656 V.

## The nine-corner screen on this extraction

The routed bench's 24 µs load deck at the nine corners and its charged-shutdown deck at the five sentinels, on this macro's 549 device cards and routed capacitance with ideal conductors, in ngspice 47 on the batch fleet. The fourteen cases come from two jobs, of six and eight; the first hit the 3,600 s job limit with its other cases unfinished, and `collect` joined it to the second. `bench.py check` replays their [archived logs](corners/measurements.json) against the GDS, the circuit and the decks. Every load row is at 250 µA.

| Corner | Hold, 10–20 µs (V) | Settled, 18–20 µs (V) | Maximum anywhere (V) | Stage-1 plate peak (V) | Tap peak (V) | Reverse exceedances | HV2 | Former macro's hold (V) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: |
| `nominal` | 8.44114–8.65332 | 8.46462–8.62985 | 8.91622 | 5.78469 | 5.72542 | 0 | pass | 8.24032–8.42166 |
| `low_line` | 8.09258–8.53706 | 8.09260–8.28494 | 8.53778 | 5.44450 | 5.41693 | 0 | pass | 7.96753–8.40744 |
| `release` | 8.49209–8.75048 | 8.49298–8.65556 | 8.85216 | 5.54497 | 5.50284 | 0 | pass | 8.32969–8.49383 |
| `high_cold` | 8.21312–8.40492 | 8.22835–8.39724 | 8.67815 | 5.77630 | 5.70354 | 0 | pass | 8.01733–8.18721 |
| `high_hot` | 8.32862–8.54591 | 8.32949–8.48117 | 8.79361 | 5.85791 | 5.80237 | 0 | pass | 8.15825–8.38764 |
| `ff`, 25 °C | 8.24120–8.48171 | 8.24172–8.41396 | 8.67716 | 5.80341 | 5.72666 | 0 | pass | 8.09599–8.28106 |
| `ff`, 125 °C | 8.14748–8.40656 | 8.14806–8.32207 | 8.55953 | 5.78166 | 5.70270 | 0 | pass | 7.79803–8.04296 |
| `fs`, −40 °C | 8.29827–8.49460 | 8.30661–8.47952 | 8.69517 | 5.81619 | 5.68238 | 0 | pass | 8.08928–8.25443 |
| `sf`, −40 °C | 8.37264–8.56317 | 8.40563–8.55197 | 9.05304 | 5.92328 | 5.87112 | 0 | pass | 8.16662–8.32633 |

- **HV2 and HV3 at the sizing load.** The lowest hold is 8.09258 V at `low_line`, 93 mV over the floor; the highest is 8.75048 V at `release`, 250 mV under 9.0 V. The largest output anywhere, start-up and release included, is 9.05304 V at `sf`, −40 °C, 447 mV under the 9.5 V ceiling.
- **Reverse classes.** No screened pair exceeds its bound at any corner. The stage-1 plates peak at 5.92328 V at `sf`, −40 °C, 77 mV under the 6.0 V class, and the tap at 5.87112 V at `sf`, −40 °C.
- **Forward body junctions still fail the 0.30 V screen at every corner,** as on the former macro: 1017 exceedances over the nine load cases against its 824, the worst 1.00287 V on `xdut.xm148` at `sf`, −40 °C.
- **`low_line`.** The former macro holds 7.96753–8.40744 V there, under the floor; this one 8.09258–8.53706 V.

| Corner | Charged VOUT (V) | Last falling 0.1 V crossing after EN reaches zero (µs) | Maximum 100–150 µs after disable (V) | HV8 discharge |
| --- | ---: | ---: | ---: | --- |
| `nominal` | 8.67053 | 21.40 | 0.03503 | pass |
| `low_line` | 8.48582 | 30.26 | 0.03967 | pass |
| `release` | 8.76429 | 30.38 | 0.03407 | pass |
| `high_cold` | 8.42196 | 14.12 | 0.03422 | pass |
| `high_hot` | 8.63667 | 25.42 | 0.03769 | pass |

This record supersedes the rows an earlier version of this page transcribed from nine returned logs. They repeat here to every printed digit, except the discharge at `release`: 30.38 µs, where the earlier row read 30.36 µs.

## HV5's load points on this extraction

The same 24 µs deck at 0.1, 0.5 and 1.0 mA at the five sentinels, on this macro's 549 device cards and routed capacitance with ideal conductors, in ngspice 47: 15 cases from two fleet jobs on 2026-12-23. The 0.25 mA column is the nine-corner screen's. `bench.py check --set loads` replays the [archived logs](loads/measurements.json).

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

HV5 is reported, not gated. The hold crosses 8.0 V at `low_line` from 0.5 mA and at `release` at 1.0 mA. None of the 15 cases has a reverse exceedance; the forward body-junction miss is in all of them, 113 exceedances each, the worst 1.00081 V on `xdut.xm353` at `high_cold`.

## The light load on this extraction

Issue #367, the first two items of the load case of [#366](https://github.com/2AMLogic/gf180-charge-pump/issues/366): the output at 10 µA, the OTP limiter's current, and at no external load, and whether it holds. Three sets of this bench answer them on the macro's 549 device cards and routed capacitance with ideal conductors, each on the routed bench's own 24 µs deck with the 250 µA source replaced, so a log cannot be read as another load's. `light` holds 10 µA and no external load at the nine corners. `shunt` sweeps the external load over 0–10 µA at `low_line` and `nominal` on a circuit with a zero-volt source in each shunt's return: the output shunt's four fingers return through `xsh2_cs` (`shunt2`) and the stage-1 shunt's forty clamp fingers through forty diode fingers, which return through `xsh1_ret` (`shunt1`). `long-hold` holds 10 µA from 10 to 40 µs at `low_line` and `nominal` and reads each 6 µs window.

**Both `light` and `shunt` ran on the batch fleet.** The fleet had refused every launch of both sets on 2026-12-24 and on two earlier steps of 2026-12-25 (`batch_no_capacity` and `batch_concurrency_cap`: launch reservations holding 352–3456 vCPU against a 224 vCPU budget, the oldest 30 h old). From 22:36Z on 2026-12-25 it admitted the sweep's two jobs and two of the nine-corner set's three, and it refused the third's on two steps of 2026-12-26; that one launched on 2026-12-28, after the shared budget was raised, and the first two were read back from their jobs. `light/` holds all 18 cases and `bench.py check --set light` replays them, as [the recipe](#running-the-nine-corners-and-the-shunt-sweep) says. What was recorded from the submitting host stays, what a single unit may do there, as `fast-hot` was: the two light loads at `nominal` ([record](nominal-light/measurements.json)) and the long hold ([record](long-hold/measurements.json)), each with its replay. The fleet's `nominal` rows repeat the host's pair to every printed digit.

### 10 µA and no external load at the nine corners

`light`: the routed bench's 24 µs deck at the nine corners of [`0004`](../../../../spec/0004-hv-stress-screen-corners.md), with the 250 µA source replaced by 10 µA, the OTP limiter's current, and then by no external load, on this macro's 549 device cards and routed capacitance with ideal conductors, in ngspice 47 on the batch fleet: 18 cases from three jobs of six. `bench.py check --set light` replays the [archived logs](light/measurements.json) against the GDS, the circuit and the decks, and `bench.py report --set light` prints both tables below.

At 10 µA external load, on from 10 to 20 µs:

| Corner | Hold, 10–20 µs (V) | Settled, 18–20 µs (V) | Ripple (mV) | Maximum anywhere (V) | Reverse exceedances | Forward, worst (V) |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| `nominal` | 8.49166–8.65821 | 8.49343–8.65751 | 164.08 | 8.91622 | 0 | 0.92744 on `xdut.xm353` |
| `low_line` | 8.33690–8.53719 | 8.33690–8.52722 | 190.32 | 8.53778 | 0 | 0.85261 on `xdut.xm156` |
| `release` | 8.59924–8.76323 | 8.60120–8.76208 | 160.88 | 8.85216 | 0 | 0.97888 on `xdut.xm156` |
| `high_cold` | 8.24972–8.41875 | 8.25097–8.41848 | 167.51 | 8.67815 | 0 | 1.00081 on `xdut.xm353` |
| `high_hot` | 8.41998–8.57316 | 8.41998–8.57041 | 150.43 | 8.79361 | 0 | 0.84916 on `xdut.xm156` |
| `ff`, 25 °C | 8.31272–8.48706 | 8.31274–8.48438 | 171.64 | 8.67716 | 0 | 0.92598 on `xdut.xm353` |
| `ff`, 125 °C | 8.23114–8.40841 | 8.23116–8.40517 | 174.01 | 8.55953 | 0 | 0.80033 on `xdut.xm353` |
| `fs`, −40 °C | 8.34775–8.52111 | 8.34927–8.52036 | 171.09 | 8.69517 | 0 | 1.00198 on `xdut.xm353` |
| `sf`, −40 °C | 8.40635–8.55426 | 8.40691–8.55315 | 146.24 | 9.05304 | 0 | 1.00287 on `xdut.xm148` |

With no external load, on from 10 to 20 µs:

| Corner | Hold, 10–20 µs (V) | Settled, 18–20 µs (V) | Ripple (mV) | Maximum anywhere (V) | Reverse exceedances | Forward, worst (V) |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| `nominal` | 8.49358–8.65842 | 8.49358–8.65765 | 164.07 | 8.91622 | 0 | 0.92744 on `xdut.xm353` |
| `low_line` | 8.34663–8.53719 | 8.34663–8.53700 | 190.37 | 8.53778 | 0 | 0.85261 on `xdut.xm156` |
| `release` | 8.60142–8.76279 | 8.60142–8.76228 | 160.86 | 8.85216 | 0 | 0.97888 on `xdut.xm156` |
| `high_cold` | 8.25103–8.41863 | 8.25110–8.41859 | 167.49 | 8.67815 | 0 | 1.00081 on `xdut.xm353` |
| `high_hot` | 8.42339–8.57429 | 8.42339–8.57400 | 150.61 | 8.79361 | 0 | 0.84916 on `xdut.xm156` |
| `ff`, 25 °C | 8.31566–8.48729 | 8.31566–8.48727 | 171.61 | 8.67716 | 0 | 0.92598 on `xdut.xm353` |
| `ff`, 125 °C | 8.23520–8.40848 | 8.23520–8.40823 | 173.03 | 8.55953 | 0 | 0.80033 on `xdut.xm353` |
| `fs`, −40 °C | 8.34939–8.52064 | 8.34939–8.52047 | 171.08 | 8.69517 | 0 | 1.00198 on `xdut.xm353` |
| `sf`, −40 °C | 8.40688–8.55395 | 8.40715–8.55299 | 145.84 | 9.05304 | 0 | 1.00287 on `xdut.xm148` |

- **HV2 and HV3 at the light loads.** At 10 µA the lowest hold is 8.23114 V at `ff`, 125 °C, 231 mV over the floor, and the highest is 8.76323 V at `release`, 237 mV under 9.0 V; with no external load they are 8.23520 V and 8.76279 V, at the same corners. Every corner holds higher than at 250 µA, its whole-hold minimum by 34–244 mV.
- **`low_line` is not the lowest corner at 10 µA.** It reads 8.33690 V there, 106 mV above `ff`, 125 °C and fourth lowest of the nine, where at 250 µA it is the lowest at 8.09258 V: unloading it from 250 to 10 µA lifts its whole-hold minimum by 244 mV, the most of any corner, and `ff`, 125 °C by 84 mV. With no external load it is likewise fourth lowest, 8.34663 V against 8.23520 V.
- **The load's effect.** From no external load to 10 µA the whole-hold minimum falls by 9.73 mV at `low_line` and by 0.53–4.06 mV at the other eight corners; the maximum moves by at most 1.13 mV, and the settled ripple, 145.84–190.37 mV over the set, by at most 0.98 mV. The output before 10 µs is one run whatever the load, so each corner's maximum anywhere is one figure in both tables: the 250 µA deck's own start-up peak.
- **Reverse classes.** Every case screens all 209 terminal pairs of the routed circuit over the whole transient, start-up included, and no screened pair exceeds its bound in any of the 18. The stage-1 plates peak at 5.92328 V at `sf`, −40 °C, 77 mV under the 6.0 V class, and the tap at 5.87112 V there, the 250 µA screen's own peaks. The largest output anywhere, start-up and release included, is 9.05304 V at `sf`, −40 °C at both loads, 447 mV under the 9.5 V ceiling.
- **Forward body junctions fail the 0.30 V screen at every corner at both loads,** as at 250 µA: 113 exceedances in each of the 18 cases, 2034 over the set, the worst 1.00287 V on `xdut.xm148` at `sf`, −40 °C, the 250 µA screen's own worst excursion.

### 10 µA and no external load at `nominal`

The routed bench's 24 µs deck at 3.30 V, typical process and 25 °C, on this macro's 549 device cards and routed capacitance with ideal conductors, in ngspice 47, on the submitting host. `bench.py check --set nominal-light` replays the archived logs against the GDS, the circuit and the decks.

| Load | Circuit | Whole hold, 10–20 µs | Settled, 18–20 µs | Ripple | Release peak | Maximum including start-up | Reverse exceedances | Worst forward junction |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 250 µA | routed | 8.44114–8.65332 V | 8.46462–8.62985 V | 165.23 mV | 8.71924 V | 8.91622 V | 0 | 0.92744 V on `xdut.xm353` |
| 10 µA | routed, this record | 8.49166–8.65821 V | 8.49343–8.65751 V | 164.08 mV | 8.65946 V | 8.91622 V | 0 | 0.92744 V on `xdut.xm353` |
| 0 µA | routed, this record | 8.49358–8.65842 V | 8.49358–8.65765 V | 164.07 mV | 8.65769 V | 8.91622 V | 0 | 0.92744 V on `xdut.xm353` |
| 10 µA | schematic wiring estimates ([electrical.json](../../probes/bypass8-west-vout/electrical.json)) | 8.49157–8.67116 V | 8.49317–8.67061 V | 177.44 mV | 8.67224 V | 8.90330 V | 0 | 0.92959 V on `xdut.xp3.xm` |

At 10 µA the routed deck holds 8.49166–8.65821 V against the recorded 8.49157–8.67116 V on the schematic wiring estimates: the minimum agrees to 0.09 mV and the maximum is 12.95 mV lower, and the settled ripple is 164.08 mV against 177.44 mV. The start-up peak reads 8.91622 V, 12.92 mV above the estimates' 8.90330 V and the figure the 250 µA deck reads as well. The two records come from different circuits, five wiring and plate capacitances estimated from the schematic against the routed matrix of 378 capacitors, so equality was not expected; at either this corner clears the 8.0 V floor by 0.49 V and stays 0.34 V under 9.0 V. With no external load the output rises by 1.92 mV at the hold's minimum and 0.21 mV at its maximum, and the ripple does not change: at this corner the output shunt is in control, and the long hold below meters it sinking 161 µA, so the 10 µA load is 6 % of what it draws. Every run screens every pair over the whole transient, start-up included: no reverse exceedance in either, and the forward body-junction miss in both, 113 exceedances, the worst 0.92744 V on `xdut.xm353`, the excursion the 250 µA deck reads at start-up.

### The shunt sweep

`shunt`: the routed bench's 24 µs load deck on the metered circuit, with the external load at 0, 2.5, 5, 7.5 and 10 µA at `low_line` and `nominal`, on this macro's 549 device cards and routed capacitance with ideal conductors, in ngspice 47 on the batch fleet: ten cases from two jobs of five on 2026-12-25. `bench.py check --set shunt` replays the [archived logs](shunt/measurements.json) against the GDS, the metered circuit and the decks. Each current is the settled 18–20 µs average: the stage-1 shunt is `shunt1`, the forty clamp fingers returning through `xsh1_ret`, and the output shunt is `shunt2`, the four fingers returning through `xsh2_cs`.

| Corner | Load (µA) | Settled, 18–20 µs (V) | Stage-1 shunt, settled (µA) | Output shunt, settled (µA) | VIN current, settled (mA) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `low_line` | 0 | 8.34663–8.53704 | 0.010 | 0.017 | 12.6757 |
| `low_line` | 2.5 | 8.34443–8.53470 | 0.010 | 0.017 | 12.6783 |
| `low_line` | 5 | 8.34177–8.53205 | 0.010 | 0.017 | 12.6834 |
| `low_line` | 7.5 | 8.33936–8.52966 | 0.010 | 0.017 | 12.6878 |
| `low_line` | 10 | 8.33690–8.52723 | 0.010 | 0.017 | 12.6925 |
| `nominal` | 0 | 8.49358–8.65765 | 1183.220 | 170.735 | 22.0159 |
| `nominal` | 2.5 | 8.49354–8.65762 | 1183.120 | 168.380 | 22.0159 |
| `nominal` | 5 | 8.49351–8.65758 | 1183.010 | 166.025 | 22.0160 |
| `nominal` | 7.5 | 8.49347–8.65754 | 1182.910 | 163.672 | 22.0160 |
| `nominal` | 10 | 8.49343–8.65751 | 1182.800 | 161.320 | 22.0161 |

- **Nominal load regulation.** At `nominal`, increasing the external load from 0 to 10 µA lowers the settled VOUT minimum by 150 µV and the maximum by 140 µV over 18–20 µs. The output shunt (`shunt2`) at `vout` draws 9.415 µA less and the stage-1 shunt (`shunt1`) at `v1` draws 0.420 µA less. The VIN supply current stays near 22.016 mA. Over the whole 10–20 µs hold the stage-1 shunt ranges 936–1509 µA and the output shunt 121–222 µA, alike at every load.
- **Neither shunt conducts at `low_line`**, at any of the five loads: 10 nA in the stage-1 shunt and 17 nA in the output shunt, and within −5.3 and 1.8 µA and within −2.0 and 0.5 µA over the whole hold. The output is the pump's own open-circuit line, 2.97 V in, and the load comes out of it: from no external load to 10 µA the output falls 9.73 mV at its minimum, 8.34663 to 8.33690 V, and 9.81 mV at its maximum, and VIN supplies 16.8 µA more. The 250 µA hold reads the same line lower still, 8.09258–8.53706 V, as [the long hold](#the-long-hold) says.
- **Device stress.** Every case screens all 214 terminal pairs of the metered circuit over the whole transient, start-up included. No case has a reverse exceedance. The forward body-junction miss is in every case: 113 exceedances each, 1130 over the ten, the worst 0.92744 V on `xdut.xm353` at `nominal` and 0.85261 V on `xdut.xm156` at `low_line`, the excursions the unmetered decks read at these corners. The largest output anywhere is 8.91622 V at `nominal` and 8.53778 V at `low_line`, the unmetered decks' own start-up peaks.

**The sweep's first fleet run is not recorded.** Its decks screened the unmetered circuit's 209 pairs under the metered circuit's numbering, a defect of the bench's first increment that no run had exercised, so its five passed logs could not bind to the circuit they ran on. The decks now carry the metered circuit's own 214 pairs, and `sim/tests/test_hv_shunt_repair_macro.py` holds every deck of these sets to the measurements its reader requires.

### The long hold

`long-hold`: the same start-up on the metered circuit, with 10 µA from 10 µs to 40 µs and no release, at 0.2 ns, in ngspice 47 on the submitting host: 1129 s at `low_line` and 1681 s at `nominal`. `low_line` was taken as the corner with the lowest hold at 250 µA; at 10 µA the lowest hold is at `ff`, 125 °C, [the nine corners above show](#10-µa-and-no-external-load-at-the-nine-corners), and the hold did not run there. Each window's figures are the archived log's own (`bench.py report --set long-hold`); the averages are printed to six significant digits, 10 µV at these levels, which bounds every drift quoted as 0.

| Corner | Window (µs) | VOUT min–max (V) | VOUT average (V) | Drift from the prior window (µV) | ref (V) | vr (V) | v1 (V) | v2 (V) | Stage-1 shunt (µA) | Output shunt (µA) | VIN current (mA) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `low_line` | 10–16 | 8.33690–8.53705 | 8.4507700 |  | 1.233870 | 2.911570 | 5.291620 | 6.948980 | 0.010 | 0.017 | 12.6887 |
| `low_line` | 16–22 | 8.33690–8.52723 | 8.4506600 | −110.0 | 1.233870 | 2.911570 | 5.291570 | 6.948890 | 0.011 | 0.017 | 12.6887 |
| `low_line` | 22–28 | 8.33690–8.52723 | 8.4506600 | +0.0 | 1.233870 | 2.911570 | 5.291570 | 6.948890 | 0.011 | 0.017 | 12.6887 |
| `low_line` | 28–34 | 8.33690–8.52723 | 8.4506600 | +0.0 | 1.233870 | 2.911570 | 5.291570 | 6.948890 | 0.011 | 0.017 | 12.6888 |
| `low_line` | 34–40 | 8.33690–8.52723 | 8.4506600 | +0.0 | 1.233870 | 2.911560 | 5.291570 | 6.948890 | 0.011 | 0.017 | 12.6889 |
| `nominal` | 10–16 | 8.49168–8.65821 | 8.5841800 |  | 1.208120 | 2.889830 | 5.386590 | 7.054850 | 1182.810 | 161.351 | 22.0147 |
| `nominal` | 16–22 | 8.49343–8.65751 | 8.5841700 | −10.0 | 1.208120 | 2.889830 | 5.386580 | 7.054850 | 1182.870 | 161.331 | 22.0143 |
| `nominal` | 22–28 | 8.49343–8.65751 | 8.5841700 | +0.0 | 1.208120 | 2.889840 | 5.386590 | 7.054850 | 1182.880 | 161.331 | 22.0141 |
| `nominal` | 28–34 | 8.49343–8.65751 | 8.5841700 | +0.0 | 1.208120 | 2.889820 | 5.386590 | 7.054860 | 1182.860 | 161.327 | 22.0146 |
| `nominal` | 34–40 | 8.49343–8.65751 | 8.5841700 | +0.0 | 1.208120 | 2.889810 | 5.386570 | 7.054840 | 1182.830 | 161.323 | 22.0152 |

| Corner | Maximum VOUT anywhere, 0–40 µs (V) | Reverse exceedances | Forward exceedances, worst |
| --- | ---: | ---: | ---: |
| `low_line` | 8.53778 V | 0 | 113, 0.85261 V on `xdut.xm156` |
| `nominal` | 8.91622 V | 0 | 113, 0.92744 V on `xdut.xm353` |

**What is simulated.** 30 µs of hold at 10 µA at each corner, from 10 to 40 µs, read in five 6 µs windows, after the same start-up as the screen's deck. The output's window average moves by −110 µV from the first window to the second at `low_line` and by −10 µV at `nominal`, then stays within the print resolution at both, and each later window's minimum, maximum and ripple repeat the last one's to five decimals: 190.33 mV at `low_line` and 164.08 mV at `nominal`, the 24 µs decks' own settled ripple. The largest output anywhere, start-up included, is the 24 µs deck's in each corner. Both runs screen every pair over the whole 40 µs: no reverse exceedance in either, and the forward body-junction miss in both, 113 exceedances each with the 24 µs decks' own worst excursions.

**What holds the output differs between the two corners.** At `low_line` neither shunt conducts: the stage-1 shunt draws 10–11 nA and the output shunt 17 nA. The output is the pump's own open-circuit line, 8.45 V at 2.97 V in, 0.43 V under the 8.88 V that the 62:10 divider and this corner's 1.23387 V reference name, and the regulator has nothing to hold; the same holds for the 250 µA hold there, 8.09–8.54 V, the 250 µA screen's lowest. At `nominal` both conduct, the stage-1 shunt 1.183 mA and the output shunt 161 µA: the 10 µA load is 6 % of what the output shunt sinks, and the output sits at 8.58 V, 0.11 V under the 8.70 V its divider and 1.20812 V reference name. VIN supplies 12.7 mA at `low_line` and 22.0 mA at `nominal` to deliver 10 µA: 38 mW and 73 mW drawn for 85 µW delivered.

**What is argued.** The rest of a 1 s pulse and of an hours-long session. The models carry one slow mechanism, a resistor-capacitor product, and the cards determine four: 128.6 µs at `com`, the output reservoir's midpoint, 57.4 µs and 57.2 µs at `c3am` and `c3bm`, the stage-3 flying capacitors' midpoints, and 28.8 µs at `v2m`, each between two 2.2 MΩ resistors with 8–36 MIM units on it. No MOSFET or PNP terminal reads any of the four: they equalise the DC across the halves of the split capacitors and reach the output only through the MIM units' voltage coefficient, about 2 × 10⁻⁴ of the capacitance at 4.25 V. The next product belongs to a node devices read: the bandgap's gate node `xref_gate`, 700 kΩ to ground under two MIM units, 4.5 µs if the resistor alone set it, and a transistor's channel sets the rest of its impedance. The windows show such nodes settled: the reference, `vr`, `v1` and `v2` read the same to four digits in every window at both corners. Over 1 s the slowest of the four products has elapsed 7800 times, over 8 h 2 × 10⁸ times. With nothing in the models to move the output once they have decayed, the models put the output of a 1 s pulse and of a session where the last window's is, to within what self-heating, ageing and silicon do, which [the next section](#what-this-record-does-not-show) lists as not covered.

### Running the nine corners and the shunt sweep

`--set light` is eighteen decks, three fleet jobs of six at six workers each; `--set shunt` is ten, two jobs of five at five workers each. Both are rendered and verified deck for deck against the screen's own (`sim/tests/test_hv_shunt_repair_macro.py`), and each publishes its record only when every case binds. Neither is in `LOCAL_SETS`: they take batch fleet reports only. The commands:

```sh
for set in light shunt; do
    python3 layout/hv/experiments/shunt-repair/bench.py render "$work/$set" --set $set
    klt sim "$work/$set/request.json" --backend batch --wait-for-capacity 600 \
        --capacity-retries 3 -o "$work/$set/run" --report-out "$work/$set/run/report.json"
    python3 layout/hv/experiments/shunt-repair/bench.py collect "$work/$set/run" \
        --output layout/hv/experiments/shunt-repair/$set --set $set
done
```

The fleet admitted no shard on its first attempt on 2026-12-25, and the client's `--capacity-retries` pass did not run: a shard whose `--wait-for-capacity` budget ran out was left submitted and was not polled again while a sibling kept the client alive. The sweep's two jobs launched inside one submission's 1800 s budget. The nine-corner set needed more: each refused shard was resumed with `klt sim <request> --resume --wait-for-capacity 600` from the same `-o` directory, the job id each resume superseded was cancelled with `klt sim --cancel`, and the twelve decks its first submission could not launch were rendered as a second request of two jobs. That left one job of six, which the fleet refused on two steps of 2026-12-26; the six were rendered as a request of their own and launched on 2026-12-28. The twelve passed cases were read back from their two jobs rather than run again: `--attach` takes a request of exactly the job's own decks, so each job's six were rendered as `render` renders the set, with `bench.deck` and `compare.render_deck_request` under `FLEETS["light"]`, and read with `klt sim <that request> --backend batch --attach <job id> -o <dir> --report-out <dir>/report.json`. `collect` accepts several run directories and joins shards that passed on different submissions; this record joins the three, the two read back and the one new run. The [#367 handoff](https://github.com/2AMLogic/gf180-charge-pump/issues/367#issuecomment-8080652709) lists the twelve cases and their two jobs.

## What this record does not show

- **HV5 at the four added corners.** The section above has the five sentinels. D3 of [`0004`](../../../../spec/0004-hv-stress-screen-corners.md), ratified, puts the added corners in HV5's scope, and their points remain open. The bench carries their twelve cases as a set of their own, `--set added-loads`: the nine-corner screen's own decks at the four corners with 0.1, 0.5 and 1.0 mA in place of 250 µA. It has run nowhere, and it publishes `added-loads/` only when every case binds.
- **The light load held long, and metered, where it is lowest.** The nine corners' light-load runs are 24 µs decks. The long hold was run at `low_line` and `nominal` alone, and `ff`, 125 °C, the lowest hold at 10 µA (8.23114 V), holds its 10 µA for 30 µs in no simulation, so its drift is not read. The shunt currents are read over 0–10 µA at `low_line` and `nominal` alone, so which part holds the output at the other seven corners is not metered.
- **What the long hold does not cover.** The 30 µs of hold it simulates is 0.003 % of a 1 s pulse and 10⁻⁷ % of an 8 h session; the rest is argued in [its section](#the-long-hold) from the circuit's time constants. **Self-heating**: the pump draws 12.7 mA from VIN at `low_line` and 22.0 mA at `nominal` to deliver 10 µA, about 38 mW and 73 mW, and the models carry no temperature rise. **Ageing**: the foundry models carry no lifetime, so hot-carrier injection, gate-oxide wear on the 6 V-class plates and the 10 V drains at these outputs, and the charge the forward body junctions inject over a session (the disclosed miss, measured under #368) are not bounded here. **Silicon effects**: leakage the models do not carry, mismatch beyond the corner set, and the package and supply behaviour of a real die are not in a transient of the cards.
- **Ideal conductors.** Every run keeps the routed capacitance matrix with ideal conductors; the output with physical wire resistance remains unverified, as before.
- **The output divider is a design decision.** 62:10 squares moves the nominal clamp target from 8.5 V to 8.7 V, inside the 8.0–9.0 V band. It is proposed to the spec in [`0006`](../../../../spec/0006-hv-output-divider.md), which waits on the EE and market reviews.

## Reuse

Set `PDK_ROOT` to the parent of the pinned GF180D installation and use the pinned generation, DRC, LVS and ERC tools of the [layout README](../../README.md#reproduce). The patch is applied on `main`, so `layout/hv/generate.py --check` reproduces the stream. To rebuild it from the former circuit, apply [`repair.patch`](repair.patch) in a scratch checkout at `e43dc4d`; the recipe is the [`knee` experiment's](../shunt-knee/README.md#reuse). The capacitors of the routed circuit come from the former macro's extraction line with `klt extract … --critical-net-pattern '\\$*' --deck-option metal_top=11K`; `routed_capacitance.read_matched_extraction` takes the net count, 57 on this stream and 56 on the former one, from the flattened schematic.

```sh
python3 layout/hv/experiments/shunt-repair/bench.py render "$work/fleet"
klt sim "$work/fleet/request.json" --backend batch --wait-for-capacity 600 \
    --capacity-retries 3 -o "$work/fleet/run" --report-out "$work/fleet/run/report.json"
python3 layout/hv/experiments/shunt-repair/bench.py collect "$work/fleet/run" \
    --output "$work/corners"
python3 layout/hv/experiments/shunt-repair/bench.py check
```

`collect` verifies the fourteen cases before publishing them. It takes a run and its retries together (`collect run1 run2`), publishes only a complete set, and refuses a case that two runs both passed. `check` replays `corners/` against the GDS, the circuit, the decks and the logs: it regenerates each deck and the circuit, binds each log to its deck and its include, and requires every recorded measurement.

Three more sets take the same three commands. `--set loads` is HV5's 0.1, 0.5 and 1.0 mA points at the five sentinels, on the same deck with the load named in its title; it publishes `loads/`. Ratified D3 of `0004` requires the same three loads at four more corners. `--set added-loads` groups these twelve unrun cases into one job, and `collect` publishes the complete set to `added-loads/`. `--set fast-hot` is `load-ff_125c` alone from a `klt sim --backend local` run, for a host whose fleet has no capacity; it publishes `fast-hot/` and its record says `"backend": "local"`.

The sets of issue #367 take the same three commands with `--set light`, `--set shunt` or `--set long-hold`, and two of them take a local run as `fast-hot` does: `--set nominal-light` is `i10u-nominal` and `i0-nominal` and `--set long-hold` is `long-low_line` and `long-nominal`, each one unit through `klt sim <request> --backend local` with `PDK_ROOT` set, collected from one run directory per unit (`collect run1 run2 …`). `report` replays a record and prints its rows as this page tables them. The metered circuit is the routed circuit with its 44 shunt cards returning through two zero-volt sources; `read_unit` binds each unit to the circuit it ran on.
