# High-voltage charge-pump layout

The routed macro uses a 60:10 shunt divider and 18 MIM units in each half of the output reservoir. Each phase uses eight flying plates in stage one and ten in stage two. The intermediate shunt divider is 35:10. Its **966.29 × 882.73 µm** outline includes the five interface pads. Functional polygons leave **55.51%** of the device rectangle open. At 3.30 V, typical process and 25 °C, the device-extracted circuit settles at **8.278–8.421 V at 250 µA** and **8.280–8.423 V at 10 µA**. [GDS](charge_pump_hv.gds) · [Geometry and source hashes](record.json) · [Schematic](../../design/charge_pump_hv.spice)

![Routed charge pump with the 18-unit reservoir, rendered from its GDS](charge_pump_hv.png)

## Electrical results

The simulations use the foundry device cards from the published Linux container and run for 24 µs in ngspice 47. The load switches on at 10 µs and releases at 20 µs. Each of the 448 foundry-extracted devices has its own PDK subcircuit call. This preserves each 10 V finger’s drift resistance, terminal capacitance and measured junction geometry. Three clock-wire capacitances and two flying-plate capacitances use the schematic estimates. The routed-capacitance comparison below replaces those five estimates. [Simulated netlist](extracted.spice) · [Electrical measurements](electrical.json) · [Controlled comparison of 10 V device models](https://github.com/2AMLogic/gf180-charge-pump/pull/173#issuecomment-7404340930)

| Load | Whole hold, 10–20 µs | Settled, 18–20 µs | Release peak | Maximum including startup |
| --- | ---: | ---: | ---: | ---: |
| 250 µA | 8.239–8.432 V | 8.278–8.421 V | 8.464 V | 8.690 V |
| 10 µA | 8.279–8.424 V | 8.280–8.423 V | 8.425 V | 8.690 V |

The largest nominal forward body-junction excursion is **0.912 V** at `xdut.xn2.xm` (nfet_06v0, db_forward). The screening limit is **0.30 V**. The proposed pump specification calls for 8.0–9.0 V at 250 µA. The antifuse C1 working contract asks for 9.50–9.70 V at ≤10 µA and a 0.030 mm² integration budget when the VPP pad is removed. This macro occupies **0.852973 mm²** including its five pads. Its 144 MIM plates alone occupy **0.222468 mm²**. The 1052 × 1647 µm core of the smallest standalone shuttle slot accommodates the outline. [Pump specification](../../spec/hv-variant.md) · [Schematic corner sweep](https://github.com/2AMLogic/gf180-charge-pump/pull/173) · [Antifuse contract](https://github.com/2AMLogic/gf180-antifuse/issues/639) · [Shuttle dimensions](../../spec/run3-demo-variant.md)

A second run of the 250 µA extracted circuit measures **26.89 mA** through XN2’s two drain junctions at 102.336 ns, just after enable rises. XP2’s drain reaches **0.352 V above its well** during the settled 18–20 µs window. Both startup and periodic pumping exceed the 0.30 V forward-bias limit. To replay the probe, set `PDK_ROOT` and run `ngspice -b forward-bias.cir` from `layout/hv/probes`. [Probe deck](probes/forward-bias.cir) · [Raw ngspice 47 log](probes/forward-bias.log.gz)

A separate routed experiment adds independently pumped PMOS wells. Its five 250 µA schematic holds span 8.00669–8.65129 V with zero MOS, MIM or bipolar stress exceedances. Foundry rule DF.15b restricts its Schottky cathode geometry to the 3.3 V supply, while nine connected nets reach 5.965–9.781 V in the high-hot schematic run. With routed capacitance the experimental circuit holds 7.93029–8.43016 V at low line. The supply-domain violation blocks it for tapeout. [Experimental layout and measurements](../../sim/hv-variant/experiments/well-bias) · [Foundry COMP rules](https://gf180mcu-pdk.readthedocs.io/en/latest/physical_verification/design_manual/drm_07_06.html)

### Routed interconnect at 250 µA

With capacitance extracted from all 56 GDS nets, the typical 250 µA run settled at **8.284–8.409 V**. The wiring model contains 14.423 pF to substrate and 2.535 pF between nets. This run uses ideal conductors. Both experiments keep the same 448 foundry device cards and remove the five schematic wiring and plate estimates. [Simulation inputs, output hashes and measurements](probes/interconnect/measurements.json) · [Extracted SPEF](probes/interconnect/wires.spef.gz)

| Wiring model | Whole hold, 10–20 µs | Settled, 18–20 µs | Maximum including startup |
| --- | ---: | ---: | ---: |
| Routed capacitance with ideal conductors | 8.239 to 8.420 V | 8.284 to 8.409 V | 8.979 V |
| Distributed resistance approximation with routed capacitance | −0.536 to 0.313 V | −0.536 to −0.458 V | 0.936 V |

The second simulation loses pumping. Its resistance model adds all conductor fragments on a net and distributes the sum along an approximate terminal chain. A separate resistance-graph extraction fell back on all 56 nets. Thirty-four graphs exceeded the size limit, 20 lacked contact resistance data and two lacked the required terminal count. The negative output comes from the testbench’s ideal current sink continuing to draw current after the modeled pump collapses. The layout’s loaded voltage with physical wire resistance remains unresolved. [Contact extraction](https://github.com/2AMLogic/klayout-tools/issues/8907) · [Graph terminals](https://github.com/2AMLogic/klayout-tools/issues/8909)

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

The antifuse integration bench drives VOUT from an external source with EN held low. At 3.30 V and 25 °C the extracted pump sinks **42.43 mA at 10 V** and **203 µA at 6 V**, sampled at 9.5 µs with the consumer’s transient initialization. The proposed shared-pad limit is **50 µA at 10 V**. Starting from a DC operating point gives 34.85 mA at 10 V. With the external pin open, VOUT measures 0.212 V under the consumer’s initialization and 0.0328 V with the operating-point start. Sharing the external VPP pin requires isolation. The consumer’s selected fallback omits the pump. [Consumer bench](https://github.com/2AMLogic/gf180-antifuse/blob/730cd6f8cce67a5f048eeb1dd5f665fc9d2cf27a/sim/demo-pump-integration/benches.py) · [Fallback wiring](https://github.com/2AMLogic/gf180-antifuse/blob/730cd6f8cce67a5f048eeb1dd5f665fc9d2cf27a/sim/demo-pump-integration/README.md) · [Four-run comparison](probes/external-vpp/results.json)

Run `ngspice -b disabled.cir` from `layout/hv/probes/external-vpp` with `PDK_ROOT` set. Remove `uic` from the transient command to reproduce the operating-point control. [Replay deck](probes/external-vpp/disabled.cir)

## Five corners with routed capacitance

These 24 µs transients use all 448 foundry device cards, the nominal GDS capacitance matrix and ideal conductors. Process, supply and temperature vary by corner. The loaded hold covers 10–20 µs, the settled interval covers 18–20 µs and the release peak covers 20–21 µs. Both 1 ns load edges start inside their measurement windows.

| Corner | Whole hold at 250 µA (V) | Settled (V) | Release peak (V) | Forward failures | Reverse failures |
| --- | ---: | ---: | ---: | ---: | ---: |
| nominal | 8.23924–8.42015 | 8.28375–8.40879 | 8.45963 | 88 | 0 |
| low_line | 7.99816–8.39687 | 7.99816–8.14287 | 8.43665 | 104 | 0 |
| release | 8.33111–8.51127 | 8.38771–8.50793 | 8.60167 | 104 | 0 |
| high_cold | 8.01812–8.18642 | 8.04987–8.17797 | 8.21298 | 88 | 8 |
| high_hot | 8.16388–8.39248 | 8.17851–8.29513 | 8.41397 | 104 | 4 |

Four corners stay in the 8.0–9.0 V sizing band. At low line VOUT reaches 7.99816 V, 1.84 mV below the floor. The largest output including startup is 9.02037 V.

Across the five 250 µA transients the screen counts 488 forward and 12 reverse-bound exceedances. The largest forward junction excursion is 0.98541 V at high cold on `xdut.xm257`, against 0.30 V. At high cold, gate-to-body voltage reaches 6.12108 V against a 6.00 V limit on `xdut.xm254` (nfet_06v0, gb). At high hot, gate-to-body voltage reaches 6.02672 V on `xdut.xm254` (nfet_06v0, gb).

With no load, the pump enables at 0.100–0.102 µs and EN falls at 1.000–1.002 µs. All five corners charge to at least 8 V, discharge through 0.1 V by 100 µs after EN reaches zero and hold below 0.1 V during the following 50 µs.

| Corner | Charged VOUT (V) | Last falling 0.1 V crossing after EN reaches zero (µs) | Maximum 100–150 µs after disable (V) | Supply current in that window (mA) |
| --- | ---: | ---: | ---: | ---: |
| nominal | 8.35230 | 21.792 | 0.03418 | 0.6087 |
| low_line | 8.29248 | 31.021 | 0.03903 | 0.4652 |
| release | 8.52134 | 31.082 | 0.03324 | 0.3955 |
| high_cold | 8.16948 | 14.159 | 0.03340 | 0.8601 |
| high_hot | 8.28396 | 26.089 | 0.03703 | 0.7171 |

Replay the ten archived logs with `python3 layout/hv/probes/routed-corners/bench.py check`. [Measurements and logs](probes/routed-corners/results) · [Fleet bench](probes/routed-corners/bench.py)

### Reference bypass under study

The reverse exceedance is a **start-up excursion of the bandgap reference**. `ref` rises 7–10 % through the routed coupling from `v1`, `pgood`, `vout` and `vr` and through the gates that sample it, and the clock rail follows at 2.4 ×, so the stage-1 plates reach 6.12108 V at `high_cold` and 6.02672 V at `high_hot` about 220 ns and 530 ns after EN while their settled peaks are 5.69 V and 5.76 V. Replacing the 26 × 26 µm MIM on `ref` with eight 40 × 40 µm units leaves **zero reverse exceedances at all five corners** in the same ten routed cases and moves the hold at 250 µA by at most 6.4 mV. The macro is unchanged until that change is applied and its records are rerun; the patch regenerates to a macro that passes the same DRC and LVS. [Probe record](probes/reference-decap/README.md)

### Corners outside the sentinel set

The five sentinels miss the worst case of that excursion. Screened on the fleet with the same 24 µs deck, three of the four 3.63 V corners outside the sentinel set exceed the 6.0 V class as routed: **6.26319 V at `sf`, −40 °C**, where the intermediate tap `v1` also reaches 6.05411 V and 99 reverse exceedances fall on 55 instances; 6.19240 V at `fs`, −40 °C; and 6.04932 V at `ff`, 25 °C. With eight units none remains, but the thinnest margin is 50.4 mV at `fs`, −40 °C, and the 100 mV rule the bypass was sized by first holds at 64 units, with 104.0 mV. A proposed decision record adds the four corners to HV6. [Corner record](probes/screen-corners/README.md) · [Decision record](../../spec/0004-hv-stress-screen-corners.md)

## Physical verification

| Check | Result |
| --- | --- |
| Foundry LVS | All 448 devices, 56 nets and five pins match. Removing the VOUT pad via makes LVS fail. The two 2.2 MΩ bleeders each extract as a continuous 2200 µm × 1 µm folded-poly resistor. |
| Patched 10 V junctions | All 8 NFET and 64 PFET fingers measure W = 40 µm, L = 0.6 µm, AD = 37.6 µm² and PD = 41.88 µm. Relative to the stock cell, each drain gains 2.8 µm² and 0.14 µm of perimeter. AS = 17.6 µm² and PS = 80.88 µm. |
| Shuttle block DRC | Six hierarchical markers on the published deck, three DF.13_MV and three MDN.17. CO.4 is clear. Applying the two rule-file changes from foundry PR #55 clears all six on KLayout 0.30.13. |
| Shuttle quarter-slot precheck | `CHARGE_PUMP_HV` placed inside `slot_0p5x0p5` (`charge_pump_hv_quarter.oas`, top `charge_pump_hv_quarter`, 0 XOR polygon diffs across 29 layers) passes `CheckTopLevel`, `CheckSize`, CoB `CheckPadMask`, `ZeroAreaPolygons` (0), and `Antenna` (0) on precheck 1.8.2 (PDK `90e033b`). Gating `KLayout.DRC` reports the same six PFET markers (`3 × DF.13_MV`, `3 × MDN.17`, 0 frame interactions). Unfilled `KLayout.Density` reports 125 markers (vs 62 on the empty frame control), and non-gating `Magic.DRC` reports 1,004 warnings (0 on the frame control). Whole-chip fill and the December 10 foundry-fix/waiver disposition remain open. [Full-die precheck record](precheck/README.md) · [Machine-readable results](precheck/results.json) |
| klayout-tools DRC | Zero violations on the upstream tap-distance correction from PR #8900. |
| klayout-tools LVS | The upstream deep-well correction matches all 448 devices, 56 nets and five pins. Removing the VOUT via makes LVS report one split net. The independent project extraction on PR #8925 now matches the foundry drain and source geometry on all 72 high-voltage fingers. The electrical simulations use the same foundry cards. [Per-finger comparison](probes/junction-comparison.json) · [Project extraction](https://github.com/2AMLogic/klayout-tools/pull/8925#issuecomment-7409424956) |

The block verification uses the wafer.space container pinned in `verify.py`, KLayout 0.30.13 and wafer.space precheck 1.8.2 and PDK revision `90e033b`. In a paired run on this GDS in the published Linux container, the stock deck reports six markers. Applying the two proposed rule corrections clears all six. The Linux run reproduced the same normalized foundry simulation netlist (SHA-256 `7ac4ca36b1ba88c975db129c7bcc1e89ee62be342a111e0219d771b7a84eba3e`). [Linux run with raw DRC and LVS reports](https://github.com/2AMLogic/gf180-charge-pump/actions/runs/47312623472) · [Earlier shuttle pin](https://github.com/2AMLogic/gf180-charge-pump/blob/43e1b5bde15c7f14b8e542607698a98cd0325de2/layout/hv/verification.json) · [Physical checks](verification.json) · [Paired DRC run](deck-comparison.json) · [Foundry correction](https://github.com/fossi-foundation/globalfoundries-pdk-libs-gf180mcu_fd_pv/pull/55) · [Accepted drain geometry](https://github.com/2AMLogic/klayout-tools/issues/8839#issuecomment-7403124031) · [Deep-well correction on the earlier 22-unit layout](https://github.com/2AMLogic/klayout-tools/pull/8902#issuecomment-7404740306) · [Tap-distance DRC](https://github.com/2AMLogic/klayout-tools/pull/8900) · [PFET drain extraction](https://github.com/2AMLogic/klayout-tools/issues/8901)

## Fixed-orientation placement

Each randomized MaxRects search used 12 seeds and 1,024 trials per seed, translating the 412 source PCells with all dimensions and orientations fixed. Each 10 V PCell contains a mirrored finger pair. GDS readback verified the device inventory. The percentages measure projected functional polygons inside the device rectangle, before interconnect and without density fill. [Packing measurements](packing.json)

| Placement constraint | Best open area |
| --- | ---: |
| PCells may abut | 12.96% |
| 0.6 µm capacitor clearance and 1 µm core clearance per side | 20.75% |
| Devices grouped with their routed guard rings | 30.09% |

Only 1.10% of the best abutting placement lies between PCell rectangles. Empty space inside those PCells sets a **12.00%** lower bound for placement alone. The routed GDS shown above measures **55.51%** open.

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

The verification command writes its databases before returning a failure for the remaining signoff findings. For the packing search, use `abut`, `spaced` or `guarded` as the mode.

```sh
mode=abut
python layout/packing/search.py --stream layout/hv/charge_pump_hv.gds --record layout/hv/record.json \
    --mode "$mode" --seeds 12 --trials 1024 --jobs 4 --output "/tmp/pump-hv-pack-$mode"
```
