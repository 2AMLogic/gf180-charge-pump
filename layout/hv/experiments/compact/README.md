# Compact 10 V-device pump

This layout routes the same three-stage pump as the 448-device reference. Reordering the top-level cells and reserving one horizontal track per net used in each row reduces the outline from **0.852973 to 0.701543 mm²**, including pads. All 412 placed PCells retain their original polygons, orientation and schematic owner. The cells contain 448 devices because each asymmetric transistor PCell holds two fingers. [Reference layout](../../README.md) · [Compact GDS](charge_pump_hv.gds) · [Geometry record](record.json)

![Routed compact 10 V-device pump](charge_pump_hv.png)

| Measurement | Reference | Compact |
| --- | ---: | ---: |
| Outline including pads | 966.29 × 882.73 µm | 831.31 × 843.90 µm |
| Functional open area inside device bounds | 55.51% | 46.00% |
| Ground capacitance with 11K top metal | 14.423 pF | 14.929 pF |
| Coupling capacitance | 2.535 pF | 1.535 pF |

The placement search evaluates 6,000 seeded row arrangements with the routed subcircuits intact. The reference design’s separate MaxRects experiment packs the individual devices and reaches 12.96% before routing. The 3% functional open-area target remains open. [Row placement](placement.json) · [MaxRects results](../../packing.json)

Foundry and project LVS match 448 devices, 56 nets and five pins. Removing the VOUT via fails both comparisons. All eight 10 V NFET fingers and 64 PFET fingers retain 37.60 µm² drain area and 41.88 µm drain perimeter. Project DRC reports zero violations. The published wafer.space precheck 1.8.2 Linux image and a macOS replay with KLayout 0.30.13 both find three DF.13_MV and three MDN.17 markers. Applying the two rule files from foundry PR #55 clears all six. Linux and macOS also agree on the terminal connections and device parameters for all 448 extracted cards. Full-die precheck and reliability qualification remain open. [Published Linux run](https://github.com/2AMLogic/gf180-charge-pump/actions/runs/47325224294) · [Verification record](verification.json) · [Foundry rule change](https://github.com/fossi-foundation/globalfoundries-pdk-libs-gf180mcu_fd_pv/pull/55)

The electrical model uses all 448 foundry device cards and 377 distinct capacitors between the mapped GDS nets. It includes 14.929 pF to substrate and 1.535 pF between nets. The simulation treats the wires as ideal conductors. [Capacitance simulation input](capacitance.spice.gz) · [Extracted SPEF](wires.spef.gz)

## Reproduction

Use the layout generator toolchain in the reference layout README and set `PDK_ROOT` to the parent of the pinned GF180D installation. The build compares every original named PCell and world orientation against the reference stream. From the repository root, run the following.

```sh
study=layout/hv/experiments/compact
work=$(mktemp -d)
python "$study/build.py" --check-search "$work"
cmp "$work/charge_pump_hv.gds" "$study/charge_pump_hv.gds"
cmp "$work/record.json" "$study/record.json"
```

For electrical replay, run foundry LVS against the generated `foundry-reference.spice` with 5LM, 11K top metal and MIM B/2. Save the database, device netlist and log in the build directory as `lvs.lvsdb`, `lvs.spice` and `lvs.log`. Use klayout-tools commit `90b99d3b3149eb11ad4a51dc076a9629c87ed590` for both project LVS and wire extraction.

```sh
(cd "$work" && klt lvs lvs.json --format json > project-lvs.json)
(cd "$work" && klt extract charge_pump_hv.gds --deck gf180mcu --top-cell-pins \
  --parasitics --critical-net-all --distributed-rc --report-parasitics slim \
  --deck-option metal_top=11K -o devices.spice --spef wires.spef --format json > extract.json)
python "$study/capacitance.py" "$work"
```
