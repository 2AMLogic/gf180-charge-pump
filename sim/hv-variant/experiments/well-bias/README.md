# Three independently pumped PMOS wells

This experiment adds a two-phase supply for each stage’s PMOS well. The auxiliary clocks start before the main flying clocks. Twenty Schottky branches charge the wells, two MIM capacitors couple the final well to VOUT, and eight couple the first two wells. Their purpose is to keep each PMOS source and drain within 0.30 V of its body during startup, load steps and shutdown.

**This circuit is blocked for tapeout by the foundry supply-domain rules.** Each guarded Schottky has five cathode stripes with a combined 36.0 µm² of NCOMP in DNWELL, entirely outside Dualgate and LVPWELL. DF.15b assigns this geometry to the 3.3 V supply. All 27 physical units connect their cathodes to pumped nets. In the high-hot schematic run at 250 µA those nine nets peak between 5.965 and 9.781 V. The foundry design manual identifies DF.15 as an electrical connectivity check. DC and transient characterization of the Schottky at a specified reverse bias does not grant a high cathode-to-substrate operating voltage. [Foundry COMP rules](https://gf180mcu-pdk.readthedocs.io/en/latest/physical_verification/design_manual/drm_07_06.html) · [GDS and native cathode net check](physical/schottky-erc.json) · [Supply-domain ERC request](https://github.com/2AMLogic/klayout-tools/issues/8931)

The circuit targets an 8–9 V, 250 µA standalone pump. Its SPICE file preserves the exact input bytes submitted for simulation, including historical generator comments in its header. The main design generator produces the earlier three-stage circuit. The experimental schematic has SHA-256 `7f62b4fa388568a6b5d8c01b0774f4c62f7fff5e7eabee31468e151094bccd47`. [Experiment input](charge_pump_hv.spice)

Each Schottky unit has four 0.62 × 20 µm anodes. The schematic uses their combined 49.6 µm² area and 164.96 µm perimeter. Each unit also includes a cathode-to-substrate junction using the drawn deep n-well’s 183.312 µm² and 61.68 µm. There are 27 physical units across the 20 branches. The wafer.space extractor measures five cathode stripes per unit, totaling 36.0 µm² and 203.6 µm. The GF180 model documentation gives a 10 V minimum breakdown magnitude for this Schottky under its specified current test. Its breakdown temperature dependence is unmodeled. Continuous operating limits for the Schottky and its isolation well remain unconfirmed. [GF180 diode models](https://gf180mcu-pdk.readthedocs.io/en/latest/analog/model_parameters/LV/LV_3.html) · [Physical cross-check and upstream extraction issue](https://github.com/2AMLogic/klayout-tools/issues/8920)

A 4 µs preliminary screen preceded these runs. Its logs are not archived, so it supports no voltage figure here. The 24 µs runs below include the leading edge of both load ramps and use the shared device-stress bench. Cold/slow uses the slow diode section. The other corners use the typical diode section. Each run additionally records both polarities across every Schottky and the minimum and maximum of every Schottky well.

Set `PDK_ROOT` to the parent of the pinned GF180D installation. Rendering uses the same batch and model checks as the HV bench.

```sh
python3 sim/hv-variant/experiments/well-bias/bench.py render /tmp/gf180-well-bias
python3 sim/hv-variant/experiments/well-bias/bench.py collect /tmp/gf180-well-bias/run
python3 sim/hv-variant/experiments/well-bias/bench.py check
python3 sim/hv-variant/experiments/well-bias/rail_domains.py --check
```

## Routed experiment

![GDS rendering of the three-well supply and pump](physical/charge_pump_hv.png)

The five-pad outline is **1034.95 × 1154.28 µm**, which fits the 1052 × 1647 µm standalone shuttle core. Holding every device’s original dimensions and orientation fixed, the top-level row placement reduced the width from 1169.13 µm. The routed device bounds are 57.55% open. An abutting MaxRects search over 3,072 trials reached 15.18% functional open area. Space inside the PCells sets a 14.43% lower bound. The C1 integration allowance is 0.030 mm². [GDS](physical/charge_pump_hv.gds) · [Layout inventory](physical/record.json) · [Packing results](physical/packing.json)

The layout has 433 MOS fingers, 169 MIM units, ten bipolar devices, 36 resistors and 27 guarded Schottky units. Foundry LVS reports 783 matching devices because each Schottky unit extracts as five stripes. All 80 nets and five pins match. Removing the VOUT pad via makes the foundry port check fail. All eight 10 V NFET and 72 PFET fingers have 37.6 µm² drain area and 41.88 µm perimeter. The published precheck 1.8.2 block rules flag six DF.13_MV and six MDN.17 markers. Applying foundry PR #55 clears all twelve on the same GDS. [Block verification](physical/verification.json) · [Foundry LVS reference](physical/foundry-reference.spice) · [Foundry rule change](https://github.com/fossi-foundation/globalfoundries-pdk-libs-gf180mcu_fd_pv/pull/55)

At 250 µA the native devices with estimated wiring hold **8.02293–8.65554 V** across all five corners. All five pass the MOS, MIM and bipolar checks. With routed capacitance, low line falls to **7.93029 V**, 69.71 mV below the 8 V requirement. At the release corner, four 6 V PMOS drain-well junctions reach **0.32368 V** against the 0.30 V limit. At high-hot, two drain-body and two gate-body measurements on 6 V NFETs reach **6.00180 V** against a 6.00 V limit. At high-cold, 32 forward-junction measurements exceed 0.30 V, reaching **0.38953 V**. Across all five routed-capacitance runs the output spans **7.93029–8.62623 V**. Both wiring models use ideal conductors. [Native-device results](physical/native-results) · [Routed-capacitance results](physical/routed-results)

The physical simulation uses the foundry’s measured MOS junctions and Schottky stripes, plus the separately measured deep n-well around each diode. Replacing the reference’s cathode dimensions with anode dimensions still passes topology LVS. The conversion therefore checks the native geometry against the drawn shapes explicitly. It retains the five cathode stripes per unit that wafer.space emits. The documented anode geometry gives four stripes per unit. The netlist includes the five schematic wiring estimates. [Normalized foundry netlist](physical/native.spice.gz) · [Converter](extract.py)

With EN low, the nominal experimental schematic draws **35.64 mA** from an external 10 V supply at 9.5 µs. The consumer limit is 50 µA. The unloaded disabled output measures 0.156 mV and the VIN supply delivers 0.608 mA. [External supply test](external-vpp)

The layout build uses KLayout 0.30.13 and the merged klayout-tools drain correction at `4ef0439b6a0c54c2e2d18217410f420b0541a08e`. Set `PDK_ROOT` as above and run the experiment from the repository root.

```sh
study=sim/hv-variant/experiments/well-bias
python3 "$study/layout.py" /tmp/gf180-well-layout
cmp /tmp/gf180-well-layout/charge_pump_hv.gds "$study/physical/charge_pump_hv.gds"
cmp /tmp/gf180-well-layout/foundry-reference.spice "$study/physical/foundry-reference.spice"
python3 layout/packing/search.py --stream "$study/physical/charge_pump_hv.gds" \
  --record "$study/physical/record.json" --mode abut --seeds 6 --trials 512 \
  --jobs 2 --output /tmp/gf180-well-maxrects
```

To replay the device extraction, run the wafer.space GF180D LVS deck on the GDS with the supplied foundry reference, 5LM, 11K top metal and MIM B/2. Save the log, LVS database and output netlist as `lvs.log`, `lvs.lvsdb` and `lvs.spice` in one directory, then run `python3 "$study/extract.py" "$study/physical" /path/to/lvs/results /tmp/native.spice.gz`.

## Full-duration measurements

The 10–20 µs hold includes the 1 ns load ramp. At 250 µA the nominal schematic holds 8.27143–8.56011 V, low line holds 8.00669–8.48679 V, release holds 8.35575–8.65129 V, high-hot holds 8.28058–8.58002 V and high-cold holds 8.01871–8.33428 V. Each of the five runs passes the existing MOS, MIM and bipolar stress checks. The largest Schottky reverse voltage across these runs is 6.281 V. The highest diode isolation well reaches 9.781 V relative to the substrate. The archive also contains eleven additional load runs at 100 µA, 500 µA or 1 mA. Five of them fall below the 8.0 V floor during the hold: low line reaches 7.63957 V at 500 µA and 6.52287 V at 1 mA, release reaches 7.17990 V at 1 mA, and the cold/slow corner reaches 7.99121 V at 500 µA and 7.92970 V at 1 mA. After identifying the DF.15b violation, the study stopped before submitting thirteen further cases. A nominal 100 µA job returned no completed simulator log. [Raw logs and measurements](results) · [Foundry diode characterization](https://gf180mcu-pdk.readthedocs.io/en/latest/analog/model_parameters/LV/LV_3.html)

The separate project DRC reports 540 Nplus enclosure markers across the 27 Schottky PCells. On a single isolated PCell the project reports 20 and the published foundry Nplus deck reports zero. [Reproducer and measured controls](https://github.com/2AMLogic/klayout-tools/issues/8930)

The published Linux precheck reproduces the foundry LVS match and all twelve stock DRC markers. Linux and macOS produce the same multiset of 783 device cards when compared by model, terminals and parameters. The foundry VOUT-via cut fails at the port check. The disconnected VOUT port disappears from the raw netlist even though the internal cross-reference reports a match. [Linux run and raw reports](https://github.com/2AMLogic/gf180-charge-pump/actions/runs/47317804799) · [Physical verification](physical/verification.json)

Project LVS with the Schottky correction matches 756 devices, 80 nets and five pins. It extracts four anode stripes per diode unit. Reversing one unit leaves four unmatched devices, an area change from 12.4 to 10.4 µm² fails the device property check, and moving eight PMOS bodies to V1 leaves eight unmatched devices. Removing the VOUT via splits a net. The project checker reports 149 PMOS body connections as unverified. The foundry comparison supplies the independent check. [Project LVS and negative controls](physical/project-lvs.json) · [Upstream tooling](https://github.com/2AMLogic/klayout-tools/pull/8927#issuecomment-7409080081) · [Foundry anode definition](https://gf180mcu-pdk.readthedocs.io/en/latest/physical_verification/design_manual/drm_10_14.html)

The routed capacitance model replaces the five schematic wiring estimates with 867 distinct net-pair capacitors. The extractor measures 23.609 pF to substrate and 1.969 pF of coupling with the 11K top metal option. The conversion checks all 80 net identities and 756 device terminal assignments before joining the matrix to the native device model. Conductors are ideal in this simulation. [Capacitance measurements](physical/capacitance.json) · [SPEF](physical/wires.spef.gz) · [Simulation netlist](physical/routed.spice.gz)

With klayout-tools at `01ff1ee603b86549012ba0b1f1ee24d9b2ee8286`, reproduce the capacitance model and render either physical simulation from the repository root. The fleet model-file hashes are verified on the submitting machine. The fleet reports the ngspice version and selected PDK.

```sh
study=sim/hv-variant/experiments/well-bias
work=$(mktemp -d)
klt lvs "$study/physical/lvs.json" --format json > "$work/lvs.json"
klt extract "$study/physical/charge_pump_hv.gds" --deck gf180mcu --top-cell-pins \
  --parasitics --critical-net-all --distributed-rc --report-parasitics slim \
  --deck-option metal_top=11K -o "$work/devices.spice" --spef "$work/wires.spef" \
  --format json > "$work/extract.json"
python3 "$study/interconnect.py" "$work/lvs.json" "$work/extract.json" \
  "$work/devices.spice" "$work/wires.spef" "$work/joined"
python3 "$study/bench.py" --circuit native render "$work/native"
python3 "$study/bench.py" --circuit routed render "$work/routed"
```

## Schottky-free circuit trials

Three nominal 3.30 V, 25 °C trials used the GF180 device models, the on-chip oscillator and a 250 µA load. The vertical PNP collectors returned to the substrate in both bipolar circuits. Each circuit exceeded the 0.30 V MOS forward-junction limit.

| Circuit | Loaded interval | VOUT during hold | Worst forward junction |
| --- | --- | --- | --- |
| Cross-coupled 10 V PMOS switches charge the auxiliary wells | 0.9–1.5 µs | 7.87853–8.32244 V | 1.282 V on an auxiliary switch |
| Vertical PNP junctions charge the auxiliary wells | 0.9–1.5 µs | 8.13686–8.52781 V | 0.696 V on a stage-three PMOS |
| A 6 V MOS input doubler drives two bipolar output stages | 2–4 µs | 7.92606–8.40088 V | 0.877 V on an input-stage PMOS |

The 5 × 5 µm PNP model includes the collector current. The GF180 electrical specification gives a 10 V minimum breakdown for the n-well to substrate junction. Continuous collector-base operating voltage for this application still requires confirmation. [Model description](https://gf180mcu-pdk.readthedocs.io/en/latest/analog/model_parameters/LV/LV_5.html) · [Junction specification](https://gf180mcu-pdk.readthedocs.io/en/latest/analog/spice/elec_specs/elec_specs_5_5.html)

The three directories under `alternatives` contain the simulated circuit, stimulus and raw ngspice 47 output. Set `PDK_ROOT` to the pinned GF180D parent and run from this experiment’s directory. Select `active-pmos`, `bipolar-wells` or `bipolar-output`.

```sh
case_dir=alternatives/bipolar-wells
work=$(mktemp -d)
cp "$case_dir/charge_pump_hv.spice" "$work/"
gzip -dc "$case_dir/bench.cir.gz" > "$work/bench.cir"
(cd "$work" && ngspice -b bench.cir)
```
