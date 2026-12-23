# High-voltage charge-pump layout

The routed macro uses a 60:10 shunt divider and 18 MIM units in each half of the output reservoir. Each phase uses eight flying plates in stage one and ten in stage two. The intermediate shunt divider is 35:10, and the bandgap reference carries eight 40 × 40 µm bypass units in place of one 26 × 26 µm unit (issue #260). Its **831.31 × 1014.03 µm** outline includes the five interface pads. Functional polygons leave **53.38%** of the device rectangle open. At 3.30 V, typical process and 25 °C, the device-extracted circuit settles at **8.279–8.421 V at 250 µA** and **8.280–8.423 V at 10 µA**. [GDS](charge_pump_hv.gds) · [Geometry and source hashes](record.json) · [Schematic](../../design/charge_pump_hv.spice)

![Routed charge pump with the 18-unit reservoir, rendered from its GDS](charge_pump_hv.png)

## Electrical results

The simulations use the foundry device cards from the published Linux container and run for 24 µs in ngspice 47. The load switches on at 10 µs and releases at 20 µs. Each of the 455 foundry-extracted devices has its own PDK subcircuit call. This preserves each 10 V finger’s drift resistance, terminal capacitance and measured junction geometry. Three clock-wire capacitances and two flying-plate capacitances use the schematic estimates. The routed-capacitance comparison below replaces those five estimates. [Simulated netlist](extracted.spice) · [Electrical measurements](electrical.json) · [Controlled comparison of 10 V device models](https://github.com/2AMLogic/gf180-charge-pump/pull/173#issuecomment-7404340930)

| Load | Whole hold, 10–20 µs | Settled, 18–20 µs | Release peak | Maximum including startup |
| --- | ---: | ---: | ---: | ---: |
| 250 µA | 8.239–8.434 V | 8.279–8.421 V | 8.464 V | 8.635 V |
| 10 µA | 8.279–8.423 V | 8.280–8.423 V | 8.425 V | 8.635 V |

The largest nominal forward body-junction excursion is **0.912 V** at `xdut.xn2.xm` (nfet_06v0, db_forward). The screening limit is **0.30 V**. The proposed pump specification calls for 8.0–9.0 V at 250 µA. The antifuse C1 working contract asks for 9.50–9.70 V at ≤10 µA and a 0.030 mm² integration budget when the VPP pad is removed. This macro occupies **0.842973 mm²** including its five pads. Its 151 MIM plates alone occupy **0.234592 mm²**. The 1052 × 1647 µm core of the smallest standalone shuttle slot accommodates the outline. [Pump specification](../../spec/hv-variant.md) · [Schematic corner sweep](https://github.com/2AMLogic/gf180-charge-pump/pull/173) · [Antifuse contract](https://github.com/2AMLogic/gf180-antifuse/issues/639) · [Shuttle dimensions](../../spec/run3-demo-variant.md)

A second run of the 250 µA extracted circuit measures **26.89 mA** through XN2’s two drain junctions at 102.336 ns, just after enable rises. XP2’s drain reaches **0.350 V above its well** during the settled 18–20 µs window. Both startup and periodic pumping exceed the 0.30 V forward-bias limit. To replay the probe, set `PDK_ROOT` and run `ngspice -b forward-bias.cir` from `layout/hv/probes`. [Probe deck](probes/forward-bias.cir) · [Raw ngspice 47 log](probes/forward-bias.log.gz)

A separate routed experiment adds independently pumped PMOS wells. Its five 250 µA schematic holds span 8.00669–8.65129 V with zero MOS, MIM or bipolar stress exceedances. Foundry rule DF.15b restricts its Schottky cathode geometry to the 3.3 V supply, while nine connected nets reach 5.965–9.781 V in the high-hot schematic run. With routed capacitance the experimental circuit holds 7.93029–8.43016 V at low line. The supply-domain violation blocks it for tapeout. [Experimental layout and measurements](../../sim/hv-variant/experiments/well-bias) · [Foundry COMP rules](https://gf180mcu-pdk.readthedocs.io/en/latest/physical_verification/design_manual/drm_07_06.html)

### Routed interconnect at 250 µA

With capacitance extracted from all 56 GDS nets, the typical 250 µA run settled at **8.282–8.409 V**. The wiring model contains 14.744 pF to substrate and 2.673 pF between nets. This run uses ideal conductors. Both experiments remove the five schematic wiring and plate estimates: the capacitance run uses the 455 foundry device cards of this macro, the distributed run the 448 of the earlier one. [Simulation inputs, output hashes and measurements](probes/interconnect/measurements.json) · [Extracted SPEF](probes/interconnect/wires.spef.gz)

| Wiring model | Whole hold, 10–20 µs | Settled, 18–20 µs | Maximum including startup |
| --- | ---: | ---: | ---: |
| Routed capacitance with ideal conductors | 8.240 to 8.422 V | 8.282 to 8.409 V | 8.666 V |
| Distributed resistance approximation with routed capacitance | −0.536 to 0.313 V | −0.536 to −0.458 V | 0.936 V |

The second simulation loses pumping. It was measured on the macro before the reference bypass landed (issue #260) and is kept with its record; its resistance approximation was not re-extracted. Its resistance model adds all conductor fragments on a net and distributes the sum along an approximate terminal chain. A separate resistance-graph extraction fell back on all 56 nets. Thirty-four graphs exceeded the size limit, 20 lacked contact resistance data and two lacked the required terminal count. The negative output comes from the testbench’s ideal current sink continuing to draw current after the modeled pump collapses. The layout’s loaded voltage with physical wire resistance remains unresolved. [Contact extraction](https://github.com/2AMLogic/klayout-tools/issues/8907) · [Graph terminals](https://github.com/2AMLogic/klayout-tools/issues/8909)

An independent Magic 8.3.710 extraction using the open_pdks GF180D technology file produced a resistive network for 38 of 83 detected nets and reported missing device-terminal connections. Its SPICE output omitted all 72 asymmetric 10 V MOS fingers. It cannot establish the loaded voltage. To repeat the check, set `PUMP_GDS` to the absolute GDS path and run Magic in an empty directory with the script below and the PDK’s `gf180mcuD.magicrc`. [Extraction script](probes/interconnect/magic-rcx.tcl) · [Extractor log](probes/interconnect/magic-rcx.log.gz) · [Magic RC extraction procedure](https://opencircuitdesign.com/magic/howto.html)

To replay either case, set `PDK_ROOT` to the pinned GF180D installation’s parent directory. From the repository root, run the following with `model=capacitance` or `model=distributed`.

```sh
model=capacitance
probe=layout/hv/probes/interconnect
work=$(mktemp -d)
cp "$probe/loaded.cir" "$work/"
gzip -dc "$probe/$model.spice.gz" > "$work/charge_pump_hv.spice"
(cd "$work" && ngspice -b loaded.cir)
```

### External programming supply with the pump disabled

The antifuse integration bench drives VOUT from an external source with EN held low. At 3.30 V and 25 °C the extracted pump sinks **34.82 mA at 10 V** and **203 µA at 6 V**, sampled at 9.5 µs with the consumer’s transient initialization. The proposed shared-pad limit is **50 µA at 10 V**. Starting from a DC operating point gives 34.85 mA at 10 V. With the external pin open, VOUT measures 0.291 V under the consumer’s initialization and 0.0328 V with the operating-point start. Under the transient initialization at 6 V the source current peaks at **17.95 mA at 1.86 µs** before settling (1.27 mA on the macro before the reference bypass); the cause is not traced. Sharing the external VPP pin requires isolation. The consumer’s selected fallback omits the pump. [Consumer bench](https://github.com/2AMLogic/gf180-antifuse/blob/730cd6f8cce67a5f048eeb1dd5f665fc9d2cf27a/sim/demo-pump-integration/benches.py) · [Fallback wiring](https://github.com/2AMLogic/gf180-antifuse/blob/730cd6f8cce67a5f048eeb1dd5f665fc9d2cf27a/sim/demo-pump-integration/README.md) · [Four-run comparison](probes/external-vpp/results.json)

Run `ngspice -b disabled.cir` from `layout/hv/probes/external-vpp` with `PDK_ROOT` set. Remove `uic` from the transient command to reproduce the operating-point control. [Replay deck](probes/external-vpp/disabled.cir)

## Five corners with routed capacitance

These 24 µs transients use all 455 foundry device cards, the nominal GDS capacitance matrix and ideal conductors. Process, supply and temperature vary by corner. The loaded hold covers 10–20 µs, the settled interval covers 18–20 µs and the release peak covers 20–21 µs. Both 1 ns load edges start inside their measurement windows.

| Corner | Whole hold at 250 µA (V) | Settled (V) | Release peak (V) | Forward failures | Reverse failures |
| --- | ---: | ---: | ---: | ---: | ---: |
| nominal | 8.24032–8.42166 | 8.28201–8.40930 | 8.45962 | 88 | 0 |
| low_line | 7.96753–8.40744 | 7.96757–8.11429 | 8.41118 | 104 | 0 |
| release | 8.32969–8.49383 | 8.37079–8.49254 | 8.63816 | 88 | 0 |
| high_cold | 8.01733–8.18721 | 8.04831–8.17826 | 8.21319 | 88 | 0 |
| high_hot | 8.15825–8.38764 | 8.16700–8.28495 | 8.39873 | 88 | 0 |

The row is judged on the whole hold at 250 µA, `hold_min` to `hold_max` over 10–20 µs with the 1 ns load edge inside. Four corners stay in the 8.0–9.0 V band. At low line VOUT reaches 7.96753 V, 32.5 mV below the floor, against 1.84 mV on the macro before the reference bypass and 1.90 mV on the PR #263 study circuit. The drop comes with the regenerated macro’s routing, not with the bypass: [the landed circuit with only the bypass reverted](probes/low-line-attribution/README.md) reads 7.96757 V there, and the reference is the same 1.23387 V in both. The largest output including startup is 8.68731 V.

Across the five 250 µA transients the screen counts 456 forward and 0 reverse-bound exceedances. The largest forward junction excursion is 0.98514 V at high cold on `xdut.xm258`, against 0.30 V: the disclosed forward miss, unchanged. The stage-1 plates now peak at 5.80820 V at high cold and 5.88029 V at high hot against the 6.00 V limit, where the macro before the bypass reached 6.12108 V and 6.02672 V.

With no load, the pump enables at 0.100–0.102 µs and EN falls at 1.000–1.002 µs. All five corners charge to at least 8 V, discharge through 0.1 V by 100 µs after EN reaches zero and hold below 0.1 V during the following 50 µs.

| Corner | Charged VOUT (V) | Last falling 0.1 V crossing after EN reaches zero (µs) | Maximum 100–150 µs after disable (V) | Supply current in that window (mA) |
| --- | ---: | ---: | ---: | ---: |
| nominal | 8.41097 | 21.832 | 0.03418 | 0.6087 |
| low_line | 8.36558 | 31.020 | 0.03903 | 0.4652 |
| release | 8.50665 | 31.099 | 0.03324 | 0.3955 |
| high_cold | 8.22863 | 14.192 | 0.03340 | 0.8601 |
| high_hot | 8.45187 | 26.157 | 0.03703 | 0.7171 |

Replay the ten archived logs with `python3 layout/hv/probes/routed-corners/bench.py check`. [Measurements and logs](probes/routed-corners/results) · [Fleet bench](probes/routed-corners/bench.py)

### The four added corners with routed capacitance

The four 3.63 V corners outside the sentinel set ran the same 24 µs load deck on this macro, one fleet job of one case each, 805–1293 s: `klt-sim-fda2c4519e1e`, `klt-sim-14dc153fe94d`, `klt-sim-6f96e6979e48` and `klt-sim-e3313fe880f0`.

| Corner | Whole hold at 250 µA (V) | Settled (V) | HV2, 8.0–9.0 V | Maximum anywhere (V) | HV3, 9.5 V ceiling |
| --- | ---: | ---: | --- | ---: | --- |
| `ff`, 25 °C | 8.09599–8.28106 | 8.09804–8.23303 | pass | 8.42882 | pass |
| `ff`, 125 °C | 7.79803–8.04296 | 7.79874–7.93979 | **FAIL** | 8.13082 | pass |
| `fs`, −40 °C | 8.08928–8.25443 | 8.10979–8.24572 | pass | 8.47717 | pass |
| `sf`, −40 °C | 8.16662–8.32633 | 8.20104–8.31266 | pass | 8.76164 | pass |

Three corners hold 8.0–9.0 V at 250 µA. **The hot fast corner does not: VOUT reaches 7.79803 V, 202.0 mV below the floor, and its settled window lies wholly under the floor at 7.79874–7.93979 V.** The earlier study, which substituted eight bypass units on the macro before the bypass landed, read 7.81855–8.06907 V there, and the landed 4 µs probe 7.80092–8.05627 V. Every output stays under the 9.5 V ceiling; the largest is 8.76164 V at `sf`, −40 °C. Across the four transients the screen counts 368 forward and 0 reverse-bound exceedances, the largest forward 0.98742 V at `fs`, −40 °C on `xdut.xm258`. The larger stage-1 plate peaks at 5.93513 V at `fs`, −40 °C against the 6.00 V limit.

Replay the four archived logs with `python3 layout/hv/probes/routed-corners/bench.py check-added`. To repeat the runs, execute these commands from the repository root. The collector publishes the verified record under `record/`. [Measurements and logs](probes/routed-corners/added/measurements.json) · [Decision record](../../spec/0004-hv-stress-screen-corners.md)

```sh
work=$(mktemp -d)
bench=layout/hv/probes/routed-corners/bench.py
python3 "$bench" render-added "$work/request"
klt sim "$work/request/request.json" --backend batch --wait-for-capacity 600 -o "$work/run"
python3 "$bench" collect-added "$work/run" --output "$work/record"
python3 "$bench" check-added "$work/record"
```

### A deep n-well diode on the output pad

The proposed `diode_dw2ps` junction on `PUMP_OUT` is **`not compatible` at both sizes** under criterion (b). Drop it from the output pad. At 50 × 50 µm the largest forward excursion rises by 0.817 µV at `nominal`, 3.319 µV at `low_line`, and 4.155 µV at `high_hot`. The 1.7 × 1.9 µm PCell junction raises the largest reverse excursion by 42.321 µV at `low_line` and the largest forward excursion at four corners.

With the pad junction at 250 µA, `hold_min` rises by 0.52–1.24 mV and `hold_max` falls by 0.03–0.81 mV. The `low_line` floor miss shrinks from 32.47 to 31.23 mV. All three runs have 456 forward and zero reverse exceedances. The pad's worst discharge is 31.227 µs against a 100 µs limit, and its highest reverse voltage is 8.68698 V against a 30.48 V breakdown. At the 8.52874 V peak at `high_hot` (125 °C), the pad’s modeled junction leakage is 1.24320 nA, or 0.00049728 % of the load. The minimum PCell peaks at 8.52967 V at the same corner and leaks 3.13922 pA. The control reproduces the original routed record. The study makes no ESD claim. [Probe record](probes/output-diode/README.md)

### Reference bypass

The reverse exceedance was a **start-up excursion of the bandgap reference**. On the macro before the change, `ref` rose 7–10 % through the routed coupling from `v1`, `pgood`, `vout` and `vr` and through the gates that sample it, and the clock rail followed at 2.4 ×, so the stage-1 plates reached 6.12108 V at `high_cold` and 6.02672 V at `high_hot` about 220 ns and 530 ns after EN. The bandgap’s 26 × 26 µm MIM on `ref` is now eight 40 × 40 µm units: the generator carries the change and the macro above is regenerated from it (issue #260; the study that sized it is PR #263). On the re-extracted circuit the table above has **zero reverse exceedances at all five corners**, and the stage-1 plates peak at 5.80820 V at `high_cold` and 5.88029 V at `high_hot`.

Against that earlier macro the hold at 250 µA moves by −5.6 to +1.5 mV at `nominal`, `high_cold` and `high_hot`, by −1.4 and −17.4 mV at `release` and by −30.6 and +10.6 mV at `low_line`, where it now reads 7.96753–8.40744 V against 7.99816–8.39687 V. Two runs place the `low_line` drop with the regenerated, re-extracted macro rather than the bypass: the PR #263 study replaced the device alone on the earlier circuit and moved it by 0.06 mV, and [reverting the device alone on the landed circuit](probes/low-line-attribution/README.md) moves it by 0.04 mV. The earlier circuit and its ten cases are frozen beside the study. [Probe record](probes/reference-decap/README.md)

### Corners outside the sentinel set

The five sentinels miss the worst case of that excursion. Screened on the fleet with the same 24 µs deck, three of the four 3.63 V corners outside the sentinel set exceed the 6.0 V class as routed: **6.26319 V at `sf`, −40 °C**, where the intermediate tap `v1` also reaches 6.05411 V and 99 reverse exceedances fall on 55 instances; 6.19240 V at `fs`, −40 °C; and 6.04932 V at `ff`, 25 °C. With eight units none remains, but the thinnest margin is 50.4 mV at `fs`, −40 °C, and the 100 mV rule the bypass was sized by first holds at 64 units, with 104.0 mV. A proposed decision record adds the four corners to HV6. [Corner record](probes/screen-corners/README.md) · [Decision record](../../spec/0004-hv-stress-screen-corners.md)

### The fast-hot hold miss

The earlier eight-unit bypass study holds 7.81855–8.06907 V at `ff`, 125 °C, 3.63 V during the 10–20 µs load window. On the landed extraction a 4 µs ammeter probe measures **7.80092–8.05627 V** during the 2–4 µs hold, and the 24 µs signoff deck **7.79803–8.04296 V** over the whole 10–20 µs window, 202.0 mV under the floor at its lowest point ([added-corner record](probes/routed-corners/added/measurements.json)). The stage-1 shunt is the cause: its clamp draws 1.26 mA while the tap sits 0.2 V below its regulation level, and the tap falls until stage 1 can supply the clamp and the upper stages together. A diode-connected `nfet_06v0` under each of the 40 clamp fingers holds **7.99416–8.20986 V** there on the same 24 µs deck, 5.8 mV under the floor at the load edge. With the tap divider at 36:10 squares it holds **8.09583–8.32294 V**, and holds the tap 0.12 V higher at every corner where the shunt regulates. Both repairs are netlist edits. The landed fast-hot and `low_line` 24 µs HV2 failures remain disclosed. [Trace and repair record](probes/shunt-knee/README.md) · [Decision record](../../spec/0004-hv-stress-screen-corners.md)

**The 36:10 circuit is measured and staged as a candidate, and it is not adopted as it stands.** Foundry LVS matches all 495 devices, 57 nets and five pins. The supply ERC passes. The candidate and landed composed dies both fail the quarter-slot precheck (exit 1), each with the six disclosed KLayout DRC errors. The candidate's unfilled die has 120 density errors, where the landed die had 122 before its whole-chip fill and pad hookup and now reports 0. On its own device cards it holds **8.15983–8.36486 V** at `ff`, 125 °C, 3.63 V, against 7.88003–8.14679 V on the landed circuit beside it. But its schematic load cases put the stage-1 switches at **6.00249 V** at `high_hot`, over the 6.0 V class, and the 24 µs load deck on its device cards puts them at 6.12360 V at `fs`, −40 °C, because the divider holds the tap 0.12 V higher. The committed netlist and macro are unchanged and every figure above still describes them. [Candidate record](experiments/shunt-knee/README.md) · [EE choice](../../design/topology-selection-hv.md#stage-1-shunt-repair-the-ee-choice-issue-271)

**The operator chose the other direction, `diode`, on 2026-12-22, and it is staged, not landed.** On its own extraction that macro holds **8.14748–8.40656 V** at 250 µA over the whole 10–20 µs hold at `ff`, 125 °C, 3.63 V, with 0 reverse exceedances, and 8.09258–8.75048 V over the nine corners. Its quarter-slot precheck fails on the same six disclosed PFET markers as the landed die. This page still describes the landed macro. [Staged macro](experiments/shunt-repair/README.md) · [Ruling](../../design/topology-selection-hv.md#the-operator-chooses-diode-2026-12-22) · [Proposed divider record](../../spec/0006-hv-output-divider.md)

## Physical verification

| Check | Result |
| --- | --- |
| Foundry LVS | All 455 devices, 56 nets and five pins match. Removing the VOUT pad via makes LVS fail. The two 2.2 MΩ bleeders each extract as a continuous 2200 µm × 1 µm folded-poly resistor. |
| Patched 10 V junctions | All 8 NFET and 64 PFET fingers measure W = 40 µm, L = 0.6 µm, AD = 37.6 µm² and PD = 41.88 µm. Relative to the stock cell, each drain gains 2.8 µm² and 0.14 µm of perimeter. AS = 17.6 µm² and PS = 80.88 µm. |
| Shuttle block DRC | Six hierarchical markers on the published deck, three DF.13_MV and three MDN.17. CO.4 is clear. Applying the two rule-file changes from foundry PR #55 clears all six on KLayout 0.30.13. |
| Shuttle quarter-slot precheck | `CHARGE_PUMP_HV` placed inside `slot_0p5x0p5` (`charge_pump_hv_quarter.oas`, top `charge_pump_hv_quarter`, 0 XOR polygon diffs across 29 layers) with whole-chip dummy fill (`COMP_FILL`, `POLY2_FILL`, `METAL1_FILL`, `METAL2_FILL`) and a four-pin north pad hookup (`VDD`, `VSS`, `EN`, `PGOOD`; `VOUT` deliberately unrouted pending the HV pad decision) passes `CheckTopLevel`, `CheckSize`, CoB `CheckPadMask`, `KLayout.Density` (0, against 62 on the unfilled frame control), `ZeroAreaPolygons` (0), and `Antenna` (0) on precheck 1.8.2 (PDK `90e033b`). Gating `KLayout.DRC` reports the same six PFET markers (`3 × DF.13_MV`, `3 × MDN.17`, 0 frame interactions, none added by fill or routing), and non-gating `Magic.DRC` reports the same 1,008 warnings (0 on the frame control). Full-die foundry LVS matches all 455 devices, 56 nets and five pins of the macro through the four pads. The `VOUT` HV pad path and the December 10 foundry-fix/waiver disposition remain open (#210/#147). [Full-die precheck record](precheck/README.md) · [Machine-readable results](precheck/results.json) · [Pad assignment](precheck/pad_assignment.json) · [Full-die LVS](precheck/lvs_results.json) |
| klayout-tools DRC | Zero violations on the upstream tap-distance correction from PR #8900. |
| klayout-tools LVS | The upstream deep-well correction matches all 455 devices, 56 nets and five pins. Removing the VOUT via makes LVS report one split net. The independent project extraction on PR #8925 now matches the foundry drain and source geometry on all 72 high-voltage fingers. The electrical simulations use the same foundry cards. [Per-finger comparison](probes/junction-comparison.json) · [Project extraction](https://github.com/2AMLogic/klayout-tools/pull/8925#issuecomment-7409424956) |
| klayout-tools ERC | **0 findings** on the pinned klt 0.9.2. `vdd`, `vss` and `vout` each resolve to one labelled island, and the substrate, the nine `vdd` wells, the ten bandgap base tubs and the sixteen `vout` deep wells are checked ties. The 35 wells biased at `vr` (17), `v1` (2) and `v2` (16) are **disclosed as undeclared**, not checked by the report: the stream labels no internal net, so `klt erc` cannot name their bias. Removing the VDD pad via leaves every island count at one and raises nine missing-tie findings on the `vdd` wells. [Report](erc/report.json) · [VDD pad open](erc/vdd-open.json) · [Spec](erc/supply-spec.json) |

The block verification uses the wafer.space container pinned in `shuttle_pin.py`, KLayout 0.30.13 and wafer.space precheck 1.8.2 and PDK revision `90e033b`. In a paired run on this GDS in that image (2026-12-05, [`deck-comparison.json`](deck-comparison.json)), the stock deck reports six markers, all inside `PFET_10V0_ASYM_PAIR_W40_L0P6`, and the two proposed rule corrections clear all six. The normalized foundry device netlist of this GDS has SHA-256 `f7d5b62beaaf4def3972f4660ea7311aa79c7d8a8b99973b77f44e1e70a3b5db`. [Earlier Linux run on the macro before the bypass](https://github.com/2AMLogic/gf180-charge-pump/actions/runs/47312623472) · [Earlier shuttle pin](https://github.com/2AMLogic/gf180-charge-pump/blob/43e1b5bde15c7f14b8e542607698a98cd0325de2/layout/hv/verification.json) · [Physical checks](verification.json) · [Paired DRC run](deck-comparison.json) · [Foundry correction](https://github.com/fossi-foundation/globalfoundries-pdk-libs-gf180mcu_fd_pv/pull/55) · [Accepted drain geometry](https://github.com/2AMLogic/klayout-tools/issues/8839#issuecomment-7403124031) · [Deep-well correction on the earlier 22-unit layout](https://github.com/2AMLogic/klayout-tools/pull/8902#issuecomment-7404740306) · [Tap-distance DRC](https://github.com/2AMLogic/klayout-tools/pull/8900) · [PFET drain extraction](https://github.com/2AMLogic/klayout-tools/issues/8901)

## Supply and well ties

The macro draws 70 well islands. The 38 Nwell (21/0) islands are nine `vdd` wells (bandgap reference and driver), 17 `vr` wells (oscillator, power-good comparator and shunt error amplifiers), two `v1` wells (stage one) and the ten vertical-PNP base tubs at `vss`. The other 32 are DNwell (12/0), the bodies of the 10 V stage pairs, which draw no Nwell: 16 at `v2` and 16 at `vout`. Each class takes its net from the bulk terminal in `foundry-reference.spice`, and `run_erc.py` refuses an island whose net no class names. The checked ties are `vdd_wells`, `bandgap_base`, `vout_wells` and the substrate. `vr_wells`, `v1_wells` and `v2_wells` are named in `ties_disclosure.undeclared_classes`, because the stream carries one label per port and none for an internal net. On a copy that labels one tap contact of each of those three classes, every other well of the class is strapped to the same conductor as its anchor. That run does not name the conductor. Deleting the tap contacts of one well in each class reports exactly those three wells, and moving every label onto another class's anchor reports all 35. [Well ties](erc/well-ties.json) · [Runner](erc/run_erc.py)

## Fixed-orientation placement

Each randomized MaxRects search used 12 seeds and 1,024 trials per seed, translating the 412 source PCells with all dimensions and orientations fixed. Each 10 V PCell contains a mirrored finger pair. GDS readback verified the device inventory. The percentages measure projected functional polygons inside the device rectangle, before interconnect and without density fill. [Packing measurements](packing.json)

| Placement constraint | Best open area |
| --- | ---: |
| PCells may abut | 12.96% |
| 0.6 µm capacitor clearance and 1 µm core clearance per side | 20.75% |
| Devices grouped with their routed guard rings | 30.09% |

Only 1.10% of the best abutting placement lies between PCell rectangles. Empty space inside those PCells sets a **12.00%** lower bound for placement alone. The routed GDS shown above measures **53.38%** open; the search itself ran on the macro before the reference bypass, whose outline was 966.29 × 882.73 µm.

## LibreLane macro views

`export_macro.py` exports two drop-in, pad-free (`0` `37/0` passivation shapes), origin-`(0.000, 0.000)` macro bundles sharing the identical 5-pin port interface (`vdd`, `vss`, `en`, `vout`, `pgood`) and `0/0` `PR_bndry` box, both fitting the `850 × 1034` µm Run 3 bay (`python layout/hv/export_macro.py --check` verifies byte-for-byte reproduction of all ten files):

1. **`charge_pump_hv_macro`** (`831.310 × 1014.030` µm, 455 devices, 56 nets): translates `CHARGE_PUMP_HV` by `(+17.600, 0.000)` µm with zero polygon XOR across all 28 physical layers (`0` KLayout DRC + Antenna markers on `gf180mcu_fd_pv#55`; `6` hierarchical `PFET_10V0_ASYM` deck-bug markers on stock `open_pdks 90e033b`). [Exporter](export_macro.py) · [HV GDS](charge_pump_hv_macro.gds) · [HV LEF](charge_pump_hv_macro.lef) · [HV Verilog](charge_pump_hv_macro.v) · [HV Liberty](charge_pump_hv_macro.lib) · [HV LVS SPICE](charge_pump_hv_macro.spice)
2. **`charge_pump_5v_compact_macro`** (`558.430 × 978.120` µm, 564 devices, 39 nets): rotates the physically routed 5 V pump (`layout/packing/routed/charge_pump.gds`) 90° CCW, shifts its origin to `(0.000, 0.000)` µm, clears internal `34/10` subcircuit labels, and applies on-grid `DV.8`, `SB.13`, and `Vn.2b` pad-via cleanups (`0` KLayout DRC + Antenna markers on stock `open_pdks 90e033b`). [5 V GDS](charge_pump_5v_compact_macro.gds) · [5 V LEF](charge_pump_5v_compact_macro.lef) · [5 V Verilog](charge_pump_5v_compact_macro.v) · [5 V Liberty](charge_pump_5v_compact_macro.lib) · [5 V LVS SPICE](charge_pump_5v_compact_macro.spice)

| Macro | Pin | Direction | Use | `Metal5` port rectangle (µm) | Label center (µm) |
| --- | --- | --- | --- | ---: | ---: |
| `charge_pump_hv_macro` | `vdd` | `INOUT` | `POWER` | `(17.600, 994.030) – (37.600, 1014.030)` | `(27.600, 1004.030)` |
| `charge_pump_hv_macro` | `vss` | `INOUT` | `GROUND` | `(57.600, 994.030) – (77.600, 1014.030)` | `(67.600, 1004.030)` |
| `charge_pump_hv_macro` | `en` | `INPUT` | `SIGNAL` | `(97.600, 994.030) – (117.600, 1014.030)` | `(107.600, 1004.030)` |
| `charge_pump_hv_macro` | `vout` | `INOUT` | `SIGNAL` | `(137.600, 994.030) – (157.600, 1014.030)` | `(147.600, 1004.030)` |
| `charge_pump_hv_macro` | `pgood` | `OUTPUT` | `SIGNAL` | `(177.600, 994.030) – (197.600, 1014.030)` | `(187.600, 1004.030)` |
| `charge_pump_5v_compact_macro` | `vdd` | `INOUT` | `POWER` | `(0.000, 2.000) – (20.000, 22.000)` | `(10.000, 12.000)` |
| `charge_pump_5v_compact_macro` | `vss` | `INOUT` | `GROUND` | `(0.000, 42.000) – (20.000, 62.000)` | `(10.000, 52.000)` |
| `charge_pump_5v_compact_macro` | `en` | `INPUT` | `SIGNAL` | `(0.000, 82.000) – (20.000, 102.000)` | `(10.000, 92.000)` |
| `charge_pump_5v_compact_macro` | `vout` | `INOUT` | `SIGNAL` | `(0.000, 122.000) – (20.000, 142.000)` | `(10.000, 132.000)` |
| `charge_pump_5v_compact_macro` | `pgood` | `OUTPUT` | `SIGNAL` | `(0.000, 162.000) – (20.000, 182.000)` | `(10.000, 172.000)` |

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

The verification command writes its databases before returning a failure for the remaining signoff findings. `python layout/hv/erc/run_erc.py --check` reruns the supply and well-tie ERC, the VDD pad open and the well-tie controls and compares them with the committed evidence. It needs the pinned release from `signoff/requirements.txt` on `PATH`. For the packing search, use `abut`, `spaced` or `guarded` as the mode.

```sh
mode=abut
python layout/packing/search.py --stream layout/hv/charge_pump_hv.gds --record layout/hv/record.json \
    --mode "$mode" --seeds 12 --trials 1024 --jobs 4 --output "/tmp/pump-hv-pack-$mode"
```
