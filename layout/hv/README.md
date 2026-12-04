# High-voltage charge-pump layout

This version implements the 60:10 output-shunt divider in the Run 3 schematic. Its 8 NFET and 64 PFET drift transistors have a unit width of 40 µm and a channel length of 0.6 µm. The GDS spans **934.43 × 853.62 µm** including the five interface pads. The rectangle bounding the devices has **57.96% open area** using the same functional-polygon measure as the 5 V study. The 2.2 MΩ bleeders keep their native resistor heads and use continuous folded poly. Foundry extraction reads 2200 µm length and 1 µm width on each bleeder. [GDS](charge_pump_hv.gds) · [Geometry and input hashes](record.json) · [Schematic](../../design/charge_pump_hv.spice)

![Charge pump on 10 V transistors, rendered from the GDS](charge_pump_hv.png)

## Electrical and physical results

| Check | Result |
| --- | --- |
| Foundry LVS | All 424 devices, 56 nets and 5 pins matched. Opening the VOUT pad via fails LVS. The native comparison uses the distinct 3.3 V, 6 V and 10 V models, the resistor dimensions and MIM geometry. |
| Shuttle DRC on the block | Six hierarchical markers across two rules, three DF.13_MV and three MDN.17. CO.4 and all other categories are zero. With the two rule-file changes from foundry PR #55, a paired KLayout 0.30.13 run on macOS gives six markers on the published deck and zero on the corrected deck. The submission precheck still requires the integrated die and a disposition of the PFET deck error. |
| Built-in klayout-tools DRC | 96 medium-voltage tap-distance markers on 32 PFET PCells. |
| Built-in klayout-tools LVS | Splits the 32 contacted deep-well islands. With the tap derivation enabled in a diagnostic build, 424 devices, 56 nets and 5 pins match. |
| Nominal device-extracted output | 8.061–8.401 V over the 0.25 mA load hold and 8.068–8.315 V over the settled interval, at 3.30 V and 25 °C. The release peaks at 8.432 V. The transient uses extracted MOS junction areas and perimeters and the five estimated plate and wire loads in the schematic. Routed interconnect RC remains uncharacterized. |
| Nominal device-extracted output at 10 µA | 8.176–8.421 V settled at 3.30 V and 25 °C. The maximum across startup, load and release is 8.592 V. |
| Five-corner schematic check | The earlier schematic sweep grouped each switch’s 10 V fingers under one multiplier. The pinned models scale the channel and drift elements differently. A revised five-corner sweep uses one model call per finger. |
| Forward junction stress | The nominal device-extracted run reaches 0.909 V at XN2’s drain-to-body junction. The proposed limit is 0.30 V. |

The foundry deck extracts a drain area of **37.6 µm²** and a perimeter of **41.88 µm** per patched finger for both high-voltage polarities. The stock values were 34.8 µm² and 41.74 µm. The built-in extractor returns PFET AD 16.0 µm² and PD 80.8 µm on both versions. Source area and perimeter stay at 17.6 µm² and 80.88 µm. [Built-in PFET junction extraction](https://github.com/2AMLogic/klayout-tools/issues/8901) · [Upstream extraction receipt](https://github.com/2AMLogic/klayout-tools/issues/8839#issuecomment-7403124031)

The standards for the present pump and its intended load differ. The proposed pump specification targets 8.0–9.0 V at 0.25 mA. The antifuse C1 working contract asks for 9.50–9.70 V at ≤10 µA and a 0.030 mm² integration budget when the external high-voltage pad is removed. This macro occupies 0.798 mm². Its 120 MIM plates alone use 0.184068 mm², more than six times the 0.030 mm² allowance. The 1052 × 1647 µm core of the smallest standalone shuttle slot can accommodate its outline. [Pump specification](../../spec/hv-variant.md) · [Antifuse contract](https://github.com/2AMLogic/gf180-antifuse/issues/639) · [Shuttle dimensions](../../spec/run3-demo-variant.md)

The committed DRC and LVS evidence uses wafer.space's published container, KLayout 0.30.13 and its PDK revision 2fdf40d. The corrected foundry deck and both built-in tool findings are tracked upstream. [Physical verification](verification.json) · [Stock and corrected deck comparison](deck-comparison.json) · [Nominal electrical results](electrical.json) · [424 model calls used by ngspice](extracted.spice) · [Foundry PFET correction](https://github.com/fossi-foundation/globalfoundries-pdk-libs-gf180mcu_fd_pv/pull/55) · [Built-in well connectivity](https://github.com/2AMLogic/klayout-tools/issues/8896) · [Built-in tap DRC](https://github.com/2AMLogic/klayout-tools/issues/8899)

## Fixed-orientation placement

The routed block has **57.96% functional open area**. Three randomized MaxRects searches translated the 388 source PCells. Each 10 V PCell contains a mirrored pair, giving 424 extracted devices in total. Each search used 12 seeds and 1,024 trials per seed. GDS readback verified every original device dimension and orientation. The measurement projects functional geometry onto the rectangle around the devices.

| Placement model | Best open fraction before routing |
| --- | ---: |
| PCells may abut | 14.60% |
| 0.6 µm capacitor clearance and 1 µm core clearance per side | 22.63% |
| Keep device arrays and their routed guard rings intact | 30.81% |

In the first search only 1.21% of the area was between the PCell rectangles. The remaining open area lay inside their outlines. Even ideal packing of these fixed rectangles leaves at least 13.55% open before interconnect. The 3% target remains open for a routed design. These placements are experiments. The GDS at the top of this page is the fully connected 57.96% baseline. [Seed, area and geometry results](packing.json)

Reproduce any row from the repository root with the environment below. Set `mode` to `abut`, `spaced` or `guarded`.

```sh
mode=abut
python layout/packing/search.py --stream layout/hv/charge_pump_hv.gds --record layout/hv/record.json \
    --mode "$mode" --seeds 12 --trials 1024 --jobs 4 --output "/tmp/pump-hv-pack-$mode"
```

## Reproduce

From the repository root, set `PDK_ROOT` to the parent of the pinned GF180D installation at open_pdks f6eeac7. The generator uses the klayout-tools substitute from PR #8858. Docker supplies the exact published wafer.space runsets. Use ngspice 47 for the nominal simulations.

```sh
uv venv --python 3.12 /tmp/gf180-hv-tools
. /tmp/gf180-hv-tools/bin/activate
uv pip install 'klayout==0.30.13' 'klayout-tools @ git+https://github.com/2AMLogic/klayout-tools@49dd710fda5af3c141660954a6ffdf2ba3d608b7'
python layout/hv/generate.py --check
python layout/hv/verify.py --work /tmp/gf180-hv-verify --check
python layout/hv/simulate_extracted.py /tmp/gf180-hv-verify
```

The physical check returns a failure while the reported DRC or built-in LVS findings are open. It retains the foundry extraction and the comparison database in the work directory for the electrical simulation. To regenerate the image, run `klt render layout/hv/charge_pump_hv.gds --width 1250 --height 1150 --no-labels --fit geometry -o /tmp/gf180-hv-render` and use the generated overview PNG.
