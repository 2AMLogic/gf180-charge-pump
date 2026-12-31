# The macro before the stage-1 shunt repair

**This directory freezes the `CHARGE_PUMP_HV` macro that `layout/hv/` carried until the repair of issue #271 replaced it.** Its netlist is `b1df6722412c…`, its GDS `38102cdc8b93…`: 455 foundry devices on 56 nets, 831.31 × 1014.03 µm, a 60:10 output divider and the eight-unit reference bypass of issue #260. Two HV2 failures at 250 µA are recorded on it with routed capacitance, 7.96753 V at `low_line` and 7.79803 V at `ff`, 125 °C, 3.63 V, against the 8.0 V floor. Those records stand as they were measured. [Landed macro](../../README.md) · [Ruling for the repair](../../../../design/topology-selection-hv.md#the-operator-chooses-diode-2026-12-22)

The probes that edit or replay this macro read it from here, so they keep reproducing after the swap: [`routed-corners`](../routed-corners/bench.py), [`low-line-attribution`](../low-line-attribution/README.md), [`output-diode`](../output-diode/README.md), [`reference-decap`](../reference-decap/README.md), [`shunt-drive`](../shunt-drive/README.md), [`shunt-knee`](../shunt-knee/README.md), [`shunt-repair`](../shunt-repair/README.md) and the [`knee` candidate](../../experiments/shunt-knee/README.md). Where one of those pages says "landed" or "committed" macro, it means this one. The files are byte copies of `layout/hv/` and `design/` at `e43dc4d`; [`generate_netlist.py`](generate_netlist.py) is the generator the probes' patches apply to. The [routed circuit](../interconnect/capacitance.spice.gz) stays where it was, beside its [record](../interconnect/measurements.json).

| File | What it is |
| --- | --- |
| [`generate_netlist.py`](generate_netlist.py), [`charge_pump_hv.spice`](charge_pump_hv.spice) | the generator and the netlist it wrote |
| [`charge_pump_hv.gds`](charge_pump_hv.gds), [`record.json`](record.json) | the stream and its geometry record |
| [`extracted.spice`](extracted.spice), [`foundry-reference.spice`](foundry-reference.spice), [`reference.spice`](reference.spice) | the foundry device cards and the two LVS references |
| [`verification.json`](verification.json), [`electrical.json`](electrical.json), [`deck-comparison.json`](deck-comparison.json) | the DRC and LVS receipts, the nominal measurements and the paired deck run |
| [`erc/`](erc/report.json), [`precheck/`](precheck/results.json) | the supply ERC and the quarter-slot precheck receipts |
| [`hv-variant.json.gz`](hv-variant.json.gz) | the netlist's 42-case schematic sweep, superseded by the landed netlist's [record](../../../../sim/hv-variant/records/hv-variant.json); its logs stay in [`records/logs`](../../../../sim/hv-variant/records/logs) |

Everything below is the text `layout/hv/README.md` carried for this macro, moved here with its links. "This macro" and "the landed macro" mean the frozen one.

## Nominal output on the foundry device cards

| Load | Whole hold, 10–20 µs | Settled, 18–20 µs | Release peak | Maximum including startup |
| --- | ---: | ---: | ---: | ---: |
| 250 µA | 8.239–8.434 V | 8.279–8.421 V | 8.464 V | 8.635 V |
| 10 µA | 8.279–8.423 V | 8.280–8.423 V | 8.425 V | 8.635 V |

The largest nominal forward body-junction excursion is **0.912 V** at `xdut.xn2.xm` (nfet_06v0, db_forward), against the 0.30 V screening limit. [Simulated netlist](extracted.spice) · [Measurements](electrical.json)

A second run of the 250 µA extracted circuit measures **26.89 mA** through XN2’s two drain junctions at 102.336 ns, just after enable rises. XP2’s drain reaches **0.350 V above its well** during the settled 18–20 µs window. Both startup and periodic pumping exceed the 0.30 V forward-bias limit. To replay the probe, set `PDK_ROOT` and run `ngspice -b forward-bias.cir` from `layout/hv/probes`. [Probe deck](../forward-bias.cir) · [Raw ngspice 47 log](../forward-bias.log.gz)

## Routed interconnect at 250 µA

With capacitance extracted from all 56 GDS nets, the typical 250 µA run settled at **8.282–8.409 V**. The wiring model contains 14.744 pF to substrate and 2.673 pF between nets. This run uses ideal conductors. Both experiments remove the five schematic wiring and plate estimates: the capacitance run uses the 455 foundry device cards of this macro, the distributed run the 448 of the earlier one. [Simulation inputs, output hashes and measurements](../interconnect/measurements.json) · [Extracted SPEF](../interconnect/wires.spef.gz)

| Wiring model | Whole hold, 10–20 µs | Settled, 18–20 µs | Maximum including startup |
| --- | ---: | ---: | ---: |
| Routed capacitance with ideal conductors | 8.240 to 8.422 V | 8.282 to 8.409 V | 8.666 V |
| Distributed resistance approximation with routed capacitance | −0.536 to 0.313 V | −0.536 to −0.458 V | 0.936 V |

The second simulation loses pumping. It was measured on the macro before the reference bypass landed (issue #260) and is kept with its record; its resistance approximation was not re-extracted. Its resistance model adds all conductor fragments on a net and distributes the sum along an approximate terminal chain. A separate resistance-graph extraction fell back on all 56 nets. Thirty-four graphs exceeded the size limit, 20 lacked contact resistance data and two lacked the required terminal count. The negative output comes from the testbench’s ideal current sink continuing to draw current after the modeled pump collapses. The layout’s loaded voltage with physical wire resistance remains unresolved. [Contact extraction](https://github.com/2AMLogic/klayout-tools/issues/8907) · [Graph terminals](https://github.com/2AMLogic/klayout-tools/issues/8909)

An independent Magic 8.3.710 extraction using the open_pdks GF180D technology file produced a resistive network for 38 of 83 detected nets and reported missing device-terminal connections. Its SPICE output omitted all 72 asymmetric 10 V MOS fingers. It cannot establish the loaded voltage. To repeat the check, set `PUMP_GDS` to the absolute GDS path and run Magic in an empty directory with the script below and the PDK’s `gf180mcuD.magicrc`. [Extraction script](../interconnect/magic-rcx.tcl) · [Extractor log](../interconnect/magic-rcx.log.gz) · [Magic RC extraction procedure](https://opencircuitdesign.com/magic/howto.html)

To replay either case, set `PDK_ROOT` to the pinned GF180D installation’s parent directory. From the repository root, run the following with `model=capacitance` or `model=distributed`.

```sh
model=capacitance
probe=layout/hv/probes/interconnect
work=$(mktemp -d)
cp "$probe/loaded.cir" "$work/"
gzip -dc "$probe/$model.spice.gz" > "$work/charge_pump_hv.spice"
(cd "$work" && ngspice -b loaded.cir)
```

## External programming supply with the pump disabled

The antifuse integration bench drives VOUT from an external source with EN held low. At 3.30 V and 25 °C the extracted pump sinks **34.82 mA at 10 V** and **203 µA at 6 V**, sampled at 9.5 µs with the consumer’s transient initialization. The proposed shared-pad limit is **50 µA at 10 V**. Starting from a DC operating point gives 34.85 mA at 10 V. With the external pin open, VOUT measures 0.291 V under the consumer’s initialization and 0.0328 V with the operating-point start. Under the transient initialization at 6 V the source current peaks at **17.95 mA at 1.86 µs** before settling (1.27 mA on the macro before the reference bypass); the cause is not traced. Sharing the external VPP pin requires isolation. The consumer’s selected fallback omits the pump. [Consumer bench](https://github.com/2AMLogic/gf180-antifuse/blob/730cd6f8cce67a5f048eeb1dd5f665fc9d2cf27a/sim/demo-pump-integration/benches.py) · [Fallback wiring](https://github.com/2AMLogic/gf180-antifuse/blob/730cd6f8cce67a5f048eeb1dd5f665fc9d2cf27a/sim/demo-pump-integration/README.md) · [Four-run comparison](../external-vpp/results.json)

The [replay deck](../external-vpp/disabled.cir) keeps the bytes its record hashes, and its `../../extracted.spice` is now the landed macro's netlist. To replay the figures above, set `PDK_ROOT` and run it beside this directory's netlist. Remove `uic` from the transient command to reproduce the operating-point control.

```sh
work=$(mktemp -d)
cp layout/hv/probes/former-macro/extracted.spice "$work/"
sed 's|\.\./\.\./extracted|extracted|' layout/hv/probes/external-vpp/disabled.cir > "$work/disabled.cir"
(cd "$work" && ngspice -b disabled.cir)
```

## Five corners with routed capacitance

These 24 µs transients use all 455 foundry device cards, the nominal GDS capacitance matrix and ideal conductors. Process, supply and temperature vary by corner. The loaded hold covers 10–20 µs, the settled interval covers 18–20 µs and the release peak covers 20–21 µs. Both 1 ns load edges start inside their measurement windows.

| Corner | Whole hold at 250 µA (V) | Settled (V) | Release peak (V) | Forward failures | Reverse failures |
| --- | ---: | ---: | ---: | ---: | ---: |
| nominal | 8.24032–8.42166 | 8.28201–8.40930 | 8.45962 | 88 | 0 |
| low_line | 7.96753–8.40744 | 7.96757–8.11429 | 8.41118 | 104 | 0 |
| release | 8.32969–8.49383 | 8.37079–8.49254 | 8.63816 | 88 | 0 |
| high_cold | 8.01733–8.18721 | 8.04831–8.17826 | 8.21319 | 88 | 0 |
| high_hot | 8.15825–8.38764 | 8.16700–8.28495 | 8.39873 | 88 | 0 |

The row is judged on the whole hold at 250 µA, `hold_min` to `hold_max` over 10–20 µs with the 1 ns load edge inside. Four corners stay in the 8.0–9.0 V band. At low line VOUT reaches 7.96753 V, 32.5 mV below the floor, against 1.84 mV on the macro before the reference bypass and 1.90 mV on the PR #263 study circuit. The drop comes with the regenerated macro’s routing, not with the bypass: [the landed circuit with only the bypass reverted](../low-line-attribution/README.md) reads 7.96757 V there, and the reference is the same 1.23387 V in both. The largest output including startup is 8.68731 V.

Across the five 250 µA transients the screen counts 456 forward and 0 reverse-bound exceedances. The largest forward junction excursion is 0.98514 V at high cold on `xdut.xm258`, against 0.30 V: the disclosed forward miss, unchanged. The stage-1 plates now peak at 5.80820 V at high cold and 5.88029 V at high hot against the 6.00 V limit, where the macro before the bypass reached 6.12108 V and 6.02672 V.

With no load, the pump enables at 0.100–0.102 µs and EN falls at 1.000–1.002 µs. All five corners charge to at least 8 V, discharge through 0.1 V by 100 µs after EN reaches zero and hold below 0.1 V during the following 50 µs.

| Corner | Charged VOUT (V) | Last falling 0.1 V crossing after EN reaches zero (µs) | Maximum 100–150 µs after disable (V) | Supply current in that window (mA) |
| --- | ---: | ---: | ---: | ---: |
| nominal | 8.41097 | 21.832 | 0.03418 | 0.6087 |
| low_line | 8.36558 | 31.020 | 0.03903 | 0.4652 |
| release | 8.50665 | 31.099 | 0.03324 | 0.3955 |
| high_cold | 8.22863 | 14.192 | 0.03340 | 0.8601 |
| high_hot | 8.45187 | 26.157 | 0.03703 | 0.7171 |

Replay the ten archived logs with `python3 layout/hv/probes/routed-corners/bench.py check`. [Measurements and logs](../routed-corners/results) · [Fleet bench](../routed-corners/bench.py)

### The four added corners with routed capacitance

The four 3.63 V corners outside the sentinel set ran the same 24 µs load deck on this macro, one fleet job of one case each, 805–1293 s: `klt-sim-fda2c4519e1e`, `klt-sim-14dc153fe94d`, `klt-sim-6f96e6979e48` and `klt-sim-e3313fe880f0`.

| Corner | Whole hold at 250 µA (V) | Settled (V) | HV2, 8.0–9.0 V | Maximum anywhere (V) | HV3, 9.5 V ceiling |
| --- | ---: | ---: | --- | ---: | --- |
| `ff`, 25 °C | 8.09599–8.28106 | 8.09804–8.23303 | pass | 8.42882 | pass |
| `ff`, 125 °C | 7.79803–8.04296 | 7.79874–7.93979 | **FAIL** | 8.13082 | pass |
| `fs`, −40 °C | 8.08928–8.25443 | 8.10979–8.24572 | pass | 8.47717 | pass |
| `sf`, −40 °C | 8.16662–8.32633 | 8.20104–8.31266 | pass | 8.76164 | pass |

Three corners hold 8.0–9.0 V at 250 µA. **The hot fast corner does not: VOUT reaches 7.79803 V, 202.0 mV below the floor, and its settled window lies wholly under the floor at 7.79874–7.93979 V.** The earlier study, which substituted eight bypass units on the macro before the bypass landed, read 7.81855–8.06907 V there, and the landed 4 µs probe 7.80092–8.05627 V. Every output stays under the 9.5 V ceiling; the largest is 8.76164 V at `sf`, −40 °C. Across the four transients the screen counts 368 forward and 0 reverse-bound exceedances, the largest forward 0.98742 V at `fs`, −40 °C on `xdut.xm258`. The larger stage-1 plate peaks at 5.93513 V at `fs`, −40 °C against the 6.00 V limit.

Replay the four archived logs with `python3 layout/hv/probes/routed-corners/bench.py check-added`. To repeat the runs, execute these commands from the repository root. The collector publishes the verified record under `record/`. [Measurements and logs](../routed-corners/added/measurements.json) · [Decision record](../../../../spec/0004-hv-stress-screen-corners.md)

```sh
work=$(mktemp -d)
bench=layout/hv/probes/routed-corners/bench.py
python3 "$bench" render-added "$work/request"
klt sim "$work/request/request.json" --backend batch --wait-for-capacity 600 -o "$work/run"
python3 "$bench" collect-added "$work/run" --output "$work/record"
python3 "$bench" check-added "$work/record"
```

## A deep n-well diode on the output pad

The proposed `diode_dw2ps` junction on `PUMP_OUT` is **`not compatible` at both sizes** under criterion (b). Drop it from the output pad. At 50 × 50 µm the largest forward excursion rises by 0.817 µV at `nominal`, 3.319 µV at `low_line`, and 4.155 µV at `high_hot`. The 1.7 × 1.9 µm PCell junction raises the largest reverse excursion by 42.321 µV at `low_line` and the largest forward excursion at four corners.

With the pad junction at 250 µA, `hold_min` rises by 0.52–1.24 mV and `hold_max` falls by 0.03–0.81 mV. The `low_line` floor miss shrinks from 32.47 to 31.23 mV. All three runs have 456 forward and zero reverse exceedances. The pad's worst discharge is 31.227 µs against a 100 µs limit, and its highest reverse voltage is 8.68698 V against a 30.48 V breakdown. At the 8.52874 V peak at `high_hot` (125 °C), the pad’s modeled junction leakage is 1.24320 nA, or 0.00049728 % of the load. The minimum PCell peaks at 8.52967 V at the same corner and leaks 3.13922 pA. The control reproduces the original routed record. The study makes no ESD claim. [Probe record](../output-diode/README.md)

## Reference bypass

The reverse exceedance was a **start-up excursion of the bandgap reference**. On the macro before the change, `ref` rose 7–10 % through the routed coupling from `v1`, `pgood`, `vout` and `vr` and through the gates that sample it, and the clock rail followed at 2.4 ×, so the stage-1 plates reached 6.12108 V at `high_cold` and 6.02672 V at `high_hot` about 220 ns and 530 ns after EN. The bandgap’s 26 × 26 µm MIM on `ref` is now eight 40 × 40 µm units: the generator carries the change and the macro above is regenerated from it (issue #260; the study that sized it is PR #263). On the re-extracted circuit the table above has **zero reverse exceedances at all five corners**, and the stage-1 plates peak at 5.80820 V at `high_cold` and 5.88029 V at `high_hot`.

Against that earlier macro the hold at 250 µA moves by −5.6 to +1.5 mV at `nominal`, `high_cold` and `high_hot`, by −1.4 and −17.4 mV at `release` and by −30.6 and +10.6 mV at `low_line`, where it now reads 7.96753–8.40744 V against 7.99816–8.39687 V. Two runs place the `low_line` drop with the regenerated, re-extracted macro rather than the bypass: the PR #263 study replaced the device alone on the earlier circuit and moved it by 0.06 mV, and [reverting the device alone on the landed circuit](../low-line-attribution/README.md) moves it by 0.04 mV. The earlier circuit and its ten cases are frozen beside the study. [Probe record](../reference-decap/README.md)

## Corners outside the sentinel set

The five sentinels miss the worst case of that excursion. Screened on the fleet with the same 24 µs deck, three of the four 3.63 V corners outside the sentinel set exceed the 6.0 V class as routed: **6.26319 V at `sf`, −40 °C**, where the intermediate tap `v1` also reaches 6.05411 V and 99 reverse exceedances fall on 55 instances; 6.19240 V at `fs`, −40 °C; and 6.04932 V at `ff`, 25 °C. With eight units none remains, but the thinnest margin is 50.4 mV at `fs`, −40 °C, and the 100 mV rule the bypass was sized by first holds at 64 units, with 104.0 mV. D1 adds the four corners to HV6. D2 specifies 64 units, and the landed eight-unit layout is a disclosed D2 FAIL. [Corner record](../screen-corners/README.md) · [Decision record](../../../../spec/0004-hv-stress-screen-corners.md)

## The fast-hot hold miss

The landed macro clears this corner: 8.14748–8.40656 V at 250 µA over the whole 10–20 µs hold ([nine-corner screen](../../README.md#nine-corners-with-routed-capacitance)). What follows is the miss as it was measured on this one.

The earlier eight-unit bypass study holds 7.81855–8.06907 V at `ff`, 125 °C, 3.63 V during the 10–20 µs load window. On the landed extraction a 4 µs ammeter probe measures **7.80092–8.05627 V** during the 2–4 µs hold, and the 24 µs signoff deck **7.79803–8.04296 V** over the whole 10–20 µs window, 202.0 mV under the floor at its lowest point ([added-corner record](../routed-corners/added/measurements.json)). The stage-1 shunt is the cause: its clamp draws 1.26 mA while the tap sits 0.2 V below its regulation level, and the tap falls until stage 1 can supply the clamp and the upper stages together. A diode-connected `nfet_06v0` under each of the 40 clamp fingers holds **7.99416–8.20986 V** there on the same 24 µs deck, 5.8 mV under the floor at the load edge. With the tap divider at 36:10 squares it holds **8.09583–8.32294 V**, and holds the tap 0.12 V higher at every corner where the shunt regulates. Both repairs are netlist edits. The landed fast-hot and `low_line` 24 µs HV2 failures remain disclosed. [Trace and repair record](../shunt-knee/README.md) · [Decision record](../../../../spec/0004-hv-stress-screen-corners.md)

**The 36:10 circuit is measured and staged as a candidate, and it is not adopted as it stands.** Foundry LVS matches all 495 devices, 57 nets and five pins. The supply ERC passes. The candidate and landed composed dies both fail the quarter-slot precheck (exit 1), each with the six disclosed KLayout DRC errors. The candidate's unfilled die has 120 density errors, where the landed die had 122 before its whole-chip fill and pad hookup and now reports 0. On its own device cards it holds **8.15983–8.36486 V** at `ff`, 125 °C, 3.63 V, against 7.88003–8.14679 V on the landed circuit beside it. But its schematic load cases put the stage-1 switches at **6.00249 V** at `high_hot`, over the 6.0 V class, and the 24 µs load deck on its device cards puts them at 6.12360 V at `fs`, −40 °C, because the divider holds the tap 0.12 V higher. The committed netlist and macro are unchanged and every figure above still describes them. [Candidate record](../../experiments/shunt-knee/README.md) · [EE choice](../../../../design/topology-selection-hv.md#stage-1-shunt-repair-the-ee-choice-issue-271)
