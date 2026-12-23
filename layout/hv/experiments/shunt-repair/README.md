# The stage-1 shunt repair: generated, laid out, verified and extracted

**The `repair` circuit PR #320 measured on the 24 µs deck now exists as a macro.** Its patch to `design/generate_netlist.py` is applied in a scratch tree and regenerates a netlist byte for byte equal to the measured [`repair.spice`](../../probes/shunt-repair/repair.spice) (`9673ae94…`); the unchanged layout generator draws it. The macro carries **549 foundry devices on 57 nets**, and foundry LVS matches every one of them. On its own device cards at 3.30 V, typical process and 25 °C, it holds **8.45107–8.67612 V at 250 µA**, against 8.23948–8.43407 V on the landed macro. On the 39 of 42 schematic units the fleet returned, the repair netlist holds all five sentinels inside 8.0–9.0 V at 250 µA with **zero reverse exceedances and a 6 V MOS peak of 5.84188 V**, where the `knee` candidate failed the 6.0 V class at 6.00249 V. **The operator chose this circuit, the `diode` option, on 2026-12-22**, on the condition that it shows the fast-hot corner on its own extraction ([ruling](../../../../design/topology-selection-hv.md#the-operator-chooses-diode-2026-12-22)). It does: at `ff`, 125 °C and 3.63 V it holds **8.14748–8.40656 V at 250 µA over the whole 10–20 µs hold**, where the landed macro holds 7.79803–8.04296 V ([record](fast-hot/measurements.json)). The nine corners at 250 µA hold **8.09258–8.75048 V** on that extraction, with 0 reverse exceedances and stage-1 plates at or below 5.92328 V ([screen](#the-nine-corner-screen-on-this-extraction)). Nothing is landed: the committed generator, netlist, macro and every record bound to them are unchanged, and this directory is what the swap applies. [Repair patch](repair.patch) · [GDS](charge_pump_hv.gds) · [Record](record.json) · [Verification](verification.json) · [Routed circuit](capacitance.spice.gz) · [Nine-corner bench](bench.py)

Issue #271. The record extends the three before it: the diodes ([`../shunt-knee`](../shunt-knee/README.md)), the added drive ([`../../probes/shunt-drive`](../../probes/shunt-drive/README.md)) and the circuit selection ([`../../probes/shunt-repair`](../../probes/shunt-repair/README.md)).

## The macro

| Figure | Landed macro | Repair macro |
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

| Check | Landed macro | Repair macro |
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

The checks ran with the tools and pins of the landed record: the same shuttle image and PDK, the same klt commits for the project DRC (`a0916f72aede`) and LVS (`57e1fcf7be4a`), and klt 0.9.2 for the ERC. The six DRC markers are the disclosed ones inside `PFET_10V0_ASYM_PAIR_W40_L0P6`. The composed die places the macro at `dy` = 748 µm, centred on the core window, with 0 XOR differences over 29 layers, no frame overlap and the pad routing and dummy fill the compose flow derives ([compose record](precheck/compose.json), [die](precheck/charge_pump_hv_quarter.oas)). **The shuttle precheck on that die fails, on the landed die's findings and no others:** the same six markers inside `PFET_10V0_ASYM_PAIR_W40_L0P6` gate it (3 `DF.13_MV`, 3 `MDN.17`), and Magic reports the same 1,008 non-gating warnings. The six stay open under #210; the repair neither adds one nor clears one. [Precheck results](precheck/results.json) · [Markers](precheck/markers.tsv) The supply ERC ties 9 `vdd` wells, 10 bandgap base tubs and 16 `vout` deep wells to their nets, finds one labelled island per supply, and discloses the same 35 wells at `vr`, `v1` and `v2` as undeclared; the VDD pad open raises 9 missing ties. [Verification](verification.json) · [ERC report](erc/report.json) · [Supply spec](erc/supply-spec.json) · [Well ties](erc/well-ties.json)

## The routed circuit

`klt extract` on this stream gives 549 devices on 57 nets and the routed-capacitance matrix: **378 distinct capacitors, 15.680773 pF to substrate and 2.807467 pF between nets**, against 369, 14.744 pF and 2.673 pF on the landed macro. The circuit is the foundry device cards of this stream with that matrix and ideal conductors (`020c1b9aefe2…`). [Circuit](capacitance.spice.gz) · [Extracted SPEF](wires.spef.gz)

## Nominal output on the foundry device cards

Two 24 µs transients at 3.30 V, typical process and 25 °C on the macro's 549 device cards with the schematic's five wiring and plate estimates and ideal conductors (`f3b0be8a…`). [Netlist](extracted.spice) · [Measurements](electrical.json)

| Load | Circuit | Whole hold, 10–20 µs | Settled, 18–20 µs | Release peak | Maximum including start-up | Worst forward junction |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| 250 µA | landed | 8.23948–8.43407 V | 8.27855–8.42104 V | 8.46375 V | 8.63521 V | 0.91184 V on `xdut.xn2.xm` |
| 250 µA | repair | 8.45107–8.67612 V | 8.49031–8.66784 V | 8.71442 V | 8.90330 V | 0.92959 V on `xdut.xp3.xm` |
| 10 µA | landed | 8.27890–8.42349 V | 8.28039–8.42293 V | 8.42461 V | 8.63521 V | 0.91184 V on `xdut.xn2.xm` |
| 10 µA | repair | 8.49157–8.67116 V | 8.49317–8.67061 V | 8.67224 V | 8.90330 V | 0.92959 V on `xdut.xp3.xm` |

At the sizing load the repair lifts the nominal hold by 0.21–0.24 V, the 62:10 divider's 0.2 V and the wider clock swing together. The forward body-junction excursion is the disclosed one and moves by 18 mV.

## The 42-case schematic sweep of the repair netlist

The sentinel matrix of `sim/hv-variant/compare.py` on the repair netlist `9673ae94b829…`, 42 cases as a `klt sim` deck list on the batch fleet in ngspice 47, submitted as 42 decks in 11 jobs; **39 of the 42 units returned** and three did not (`pgood_dc-nominal`, `clamp_dc-nominal` and `hv-low_line-disable`, refused for capacity in three submissions), so `compare.py collect` has not published the per-case record beside the committed one. All 20 load cases, both open-clamp controls, three EN-low cases and four charged-disable cases returned, and the table below reads them. This is the sweep a landed repair has to pass, and on the cases that returned it does: its 6 V MOS peak is **5.84188 V at `high_hot`**, 37 mV under the class and 37 mV below the committed netlist's 5.87893 V, and it counts **no reverse exceedance** in any of the 39 cases that returned

| Summary of the 20 schematic load cases | Landed netlist | Repair netlist, 39 of 42 units returned |
| --- | ---: | ---: |
| `hold_min_v` | 8.01188 | 8.18389 |
| `hold_max_v` | 8.54317 | 8.78572 |
| `loaded_min_v` | 8.01650 | 8.18389 |
| `loaded_max_v` | 8.53125 | 8.78572 |
| `zero_load_max_v` | 8.54092 | 8.79584 |
| `release_peak_v` | 8.69110 | 8.91268 |
| `all_max_v` | 8.69393 | 8.91487 |
| `ripple_max_v` | 0.19998 | 0.24040 |
| `six_v_max_v` | 5.87893 | 5.84188 |
| `reverse_exceedances` | 0 | 0 |
| `forward_exceedances` | 1744 | 2012 |
| `forward_junction_max_v` | 0.99521 | 1.00951 |
| `sizing_band_pass_sentinels` | 5 | 5 |

| Sentinel | Landed hold at 250 µA (V) | Repair hold at 250 µA (V) |
| --- | ---: | ---: |
| `nominal` | 8.23497–8.44177 | 8.44296–8.68502 |
| `low_line` | 8.01643–8.46632 | 8.18389–8.61761 |
| `release` | 8.32894–8.54317 | 8.54002–8.78572 |
| `high_cold` | 8.01188–8.20946 | 8.21387–8.44784 |
| `high_hot` | 8.21496–8.44045 | 8.40625–8.64371 |

The thinnest sentinel margin rises from 11.88 mV at `high_cold` to 183.89 mV at `low_line`. The 1.0 mA points of HV5 read 7.34736 V at `low_line`, 7.96662 V at `release`, 8.09925 V at `high_cold` and 8.11499 V at `high_hot`, against 6.903 V at `low_line` on the landed netlist; HV5 is reported, not gated. The two open-clamp controls hold 8.32329–8.57427 V at `high_cold` and 8.66021–9.02342 V at `release` and peak at 9.03185 V.

## The fast-hot corner on this extraction

`load-ff_125c`, the routed bench's 24 µs load deck at `ff`, 125 °C, 3.63 V, on this macro's 549 device cards and routed capacitance with ideal conductors, in ngspice 47. It ran as one unit on the submitting host, not on the batch fleet. `bench.py check --set fast-hot` replays its archived log against the GDS, the circuit and the deck.

| Macro | Hold at 250 µA, 10–20 µs (V) | Settled, 18–20 µs (V) | Release peak (V) | Maximum anywhere (V) | Stage-1 plate peak (V) | Tap peak (V) | Reverse exceedances | Forward exceedances, worst (V) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Landed ([record](../../probes/routed-corners/added/measurements.json)) | 7.79803–8.04296 | 7.79874–7.93979 | 8.06520 | 8.13082 | 5.71108 | 5.27439 | 0 | 104, 0.77414 on `xdut.xm258` |
| Repair ([record](fast-hot/measurements.json)) | **8.14748–8.40656** | 8.14806–8.32207 | 8.40882 | 8.55953 | 5.78166 | 5.70270 | 0 | 113, 0.80033 on `xdut.xm353` |

The hold clears the 8.0 V floor by 147.48 mV at its minimum and stays 593 mV under 9.0 V. The tap's peak rises 0.43 V and the stage-1 plates' 71 mV; both stay inside the 6.0 V class, the plates by 218 mV. The forward body-junction excursion stays over its 0.30 V screening limit, as on the landed macro. The [fleet's run of the same deck](corners/measurements.json) in the screen below holds 8.14748–8.40656 V.

## The nine-corner screen on this extraction

The routed bench's 24 µs load deck at the nine corners and its charged-shutdown deck at the five sentinels, on this macro's 549 device cards and routed capacitance with ideal conductors, in ngspice 47 on the batch fleet. The fourteen cases come from two jobs, of six and eight; the first hit the 3,600 s job limit with its other cases unfinished, and `collect` joined it to the second. `bench.py check` replays their [archived logs](corners/measurements.json) against the GDS, the circuit and the decks. Every load row is at 250 µA.

| Corner | Hold, 10–20 µs (V) | Settled, 18–20 µs (V) | Maximum anywhere (V) | Stage-1 plate peak (V) | Tap peak (V) | Reverse exceedances | HV2 | Landed macro's hold (V) |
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
- **Forward body junctions still fail the 0.30 V screen at every corner,** as on the landed macro: 1017 exceedances over the nine load cases against its 824, the worst 1.00287 V on `xdut.xm148` at `sf`, −40 °C.
- **`low_line`.** The landed macro holds 7.96753–8.40744 V there, under the floor; this one 8.09258–8.53706 V.

| Corner | Charged VOUT (V) | Last falling 0.1 V crossing after EN reaches zero (µs) | Maximum 100–150 µs after disable (V) | HV8 discharge |
| --- | ---: | ---: | ---: | --- |
| `nominal` | 8.67053 | 21.40 | 0.03503 | pass |
| `low_line` | 8.48582 | 30.26 | 0.03967 | pass |
| `release` | 8.76429 | 30.38 | 0.03407 | pass |
| `high_cold` | 8.42196 | 14.12 | 0.03422 | pass |
| `high_hot` | 8.63667 | 25.42 | 0.03769 | pass |

This record supersedes the rows an earlier version of this page transcribed from nine returned logs. They repeat here to every printed digit, except the discharge at `release`: 30.38 µs, where the earlier row read 30.36 µs.

## What this record does not show

- **The 42-case sweep has no bound record.** The run above lacks `pgood_dc-nominal`, `clamp_dc-nominal` and `hv-low_line-disable`; its summary covers the 20 load cases in full and the other rows the cases that returned. A second submission on 2026-12-23 returned those three, each with 0 reverse exceedances: PGOOD trips at 7.50194 V rising and 7.50007 V falling, as on the landed netlist, and the clamp balances at 8.61330 V, where the landed one balances at 8.37573 V. That submission returned 14 of the 42 before this page was written. `compare.py collect` publishes `sim/hv-variant/records/hv-variant.json` in a scratch tree with the patch applied, once one run and its retries hold all 42.
- **The repair is not landed.** The committed generator, netlist, macro, the 42-case record and every probe bound to the landed GDS still describe the macro with the original shunt. Landing replaces them: apply [repair.patch](repair.patch), regenerate, extract, move this directory's records into `layout/hv/` and `sim/hv-variant/records/`, and re-point the probes that read the landed macro's routed circuit (`../shunt-knee`, `../shunt-drive`, `../probes/shunt-repair`, `../../probes/low-line-attribution`, `../../probes/output-diode`) at a frozen copy of it.
- **HV5 on this extraction.** The 0.1, 0.5 and 1.0 mA points at the five sentinels have no returned run. `bench.py render --set loads` writes them. The four added corners wait on D3, which is still proposed. The schematic sweep above has HV5's sentinel points without routed capacitance.
- **Ideal conductors.** Every run keeps the routed capacitance matrix with ideal conductors; the output with physical wire resistance remains unverified, as before.
- **The output divider is a design decision.** 62:10 squares moves the nominal clamp target from 8.5 V to 8.7 V, inside the proposed 8.0–9.0 V band. It is proposed to the spec in [`0006`](../../../../spec/0006-hv-output-divider.md), which waits on the EE and market reviews.

## Reuse

Set `PDK_ROOT` to the parent of the pinned GF180D installation and use the pinned generation, DRC, LVS and ERC tools of the [layout README](../../README.md#reproduce). Apply the patch in a scratch checkout at the revision containing this directory; the recipe is the [`knee` experiment's](../shunt-knee/README.md#reuse) with this directory's patch. The capacitors of the routed circuit come from the landed extraction line with `klt extract … --critical-net-pattern '\\$*' --deck-option metal_top=11K`; `routed_capacitance.read_matched_extraction` takes the net count, 57 on this stream and 56 on the landed one, from the flattened schematic.

```sh
python3 layout/hv/experiments/shunt-repair/bench.py render "$work/fleet"
klt sim "$work/fleet/request.json" --backend batch --wait-for-capacity 600 \
    --capacity-retries 3 -o "$work/fleet/run" --report-out "$work/fleet/run/report.json"
python3 layout/hv/experiments/shunt-repair/bench.py collect "$work/fleet/run" \
    --output "$work/corners"
python3 layout/hv/experiments/shunt-repair/bench.py check
```

`collect` verifies the fourteen cases before publishing them. It takes a run and its retries together (`collect run1 run2`), publishes only a complete set, and refuses a case that two runs both passed. `check` replays `corners/` against the GDS, the circuit, the decks and the logs: it regenerates each deck and the circuit, binds each log to its deck and its include, and requires every recorded measurement.

Two more sets take the same three commands. `--set loads` is HV5's 0.1, 0.5 and 1.0 mA points at the five sentinels, on the same deck with the load named in its title; it publishes `loads/`. `--set fast-hot` is `load-ff_125c` alone from a `klt sim --backend local` run, for a host whose fleet has no capacity; it publishes `fast-hot/` and its record says `"backend": "local"`.
