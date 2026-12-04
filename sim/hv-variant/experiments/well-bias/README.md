# Three independently pumped PMOS wells

This experiment adds a two-phase supply for each stage’s PMOS well. The auxiliary clocks start before the main flying clocks. Twenty Schottky branches charge the wells, two MIM capacitors couple the final well to VOUT, and eight couple the first two wells. Their purpose is to keep each PMOS source and drain within 0.30 V of its body during startup, load steps and shutdown.

The circuit is under evaluation for the 8–9 V, 250 µA standalone target. Its SPICE file preserves the exact input bytes submitted for simulation, including historical generator comments in its header. The main design generator produces the earlier three-stage circuit. The experimental schematic has SHA-256 `7f62b4fa388568a6b5d8c01b0774f4c62f7fff5e7eabee31468e151094bccd47`. [Experiment input](charge_pump_hv.spice)

Each Schottky unit has four 0.62 × 20 µm anodes. The schematic uses their combined 49.6 µm² area and 164.96 µm perimeter. Each unit also includes a cathode-to-substrate junction using the drawn deep n-well’s 183.312 µm² and 61.68 µm. There are 27 physical units across the 20 branches. The wafer.space extractor measures five cathode stripes per unit, totaling 36.0 µm² and 203.6 µm. The GF180 model documentation gives a 10 V minimum breakdown magnitude for this Schottky under its specified current test. Its breakdown temperature dependence is unmodeled. Continuous operating limits for the Schottky and its isolation well remain unconfirmed. [GF180 diode models](https://gf180mcu-pdk.readthedocs.io/en/latest/analog/model_parameters/LV/LV_3.html) · [Physical cross-check and upstream extraction issue](https://github.com/2AMLogic/klayout-tools/issues/8920)

The 4 µs preliminary screen held 8.00668–8.62918 V at 250 µA across five corners. The measured load interval was 2.001–4 µs. The 24 µs runs below include the leading edge of both load ramps and use the shared device-stress bench. Cold/slow uses the slow diode section. The other corners use the typical diode section. Each run additionally records both polarities across every Schottky and the minimum and maximum of every Schottky well.

Set `PDK_ROOT` to the parent of the pinned GF180D installation. Rendering uses the same batch and model checks as the HV bench.

```sh
python3 sim/hv-variant/experiments/well-bias/bench.py render /tmp/gf180-well-bias
python3 sim/hv-variant/experiments/well-bias/bench.py collect /tmp/gf180-well-bias/run
python3 sim/hv-variant/experiments/well-bias/bench.py check
```

## Routed experiment

![GDS rendering of the three-well supply and pump](physical/charge_pump_hv.png)

The five-pad outline is **1034.95 × 1154.28 µm**, which fits the 1052 × 1647 µm standalone shuttle core. Holding every device’s original dimensions and orientation fixed, the top-level row placement reduced the width from 1169.13 µm. The routed device bounds are 57.55% open. An abutting MaxRects search over 3,072 trials reached 15.18% functional open area. Space inside the PCells sets a 14.43% lower bound. The C1 integration allowance is 0.030 mm². [GDS](physical/charge_pump_hv.gds) · [Layout inventory](physical/record.json) · [Packing results](physical/packing.json)

The layout has 433 MOS fingers, 169 MIM units, ten bipolar devices, 36 resistors and 27 guarded Schottky units. Foundry LVS reports 783 matching devices because each Schottky unit extracts as five stripes. All 80 nets and five pins match. Removing the VOUT pad via makes the foundry port check fail. All eight 10 V NFET and 72 PFET fingers have 37.6 µm² drain area and 41.88 µm perimeter. The published precheck 1.8.2 block rules flag six DF.13_MV and six MDN.17 markers. Applying foundry PR #55 clears all twelve on the same GDS. [Block verification](physical/verification.json) · [Foundry LVS reference](physical/foundry-reference.spice) · [Foundry rule change](https://github.com/fossi-foundation/globalfoundries-pdk-libs-gf180mcu_fd_pv/pull/55)

The physical simulation uses the foundry’s measured MOS junctions and Schottky stripes, plus the separately measured deep n-well around each diode. Replacing the reference’s cathode dimensions with anode dimensions still passes topology LVS. The conversion therefore checks the native geometry against the drawn shapes explicitly. The netlist includes the five schematic wiring estimates. [Normalized foundry netlist](physical/native.spice.gz) · [Converter](extract.py)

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
