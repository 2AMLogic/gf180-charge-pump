# Compact 10 V-device pump

This layout routes the same three-stage pump as the 448-device reference. Reordering the top-level cells and reserving one horizontal track per net used in each row reduces the outline from **0.852973 to 0.701543 mm²**, including pads. All 412 placed PCells retain their original polygons, orientation and schematic owner. The cells contain 448 devices because each asymmetric transistor PCell holds two fingers. [Reference layout](../../README.md) · [Compact GDS](charge_pump_hv.gds) · [Geometry record](record.json)

The reference layout has since gained the eight-unit reference bypass of issue #260 and the stage-1 shunt repair of issue #271, and measures 831.31 × 1034.25 µm with 549 devices. Every figure below compares against the 448-device macro as it was (`b5079f7f…`); the compact layout was not regenerated or re-measured.

![Routed compact 10 V-device pump](charge_pump_hv.png)

| Measurement | Reference | Compact |
| --- | ---: | ---: |
| Outline including pads | 966.29 × 882.73 µm | 831.31 × 843.90 µm |
| Functional open area inside device bounds | 55.51% | 46.00% |
| Ground capacitance with 11K top metal | 14.423 pF | 14.929 pF |
| Coupling capacitance | 2.535 pF | 1.535 pF |

The placement search evaluates 6,000 seeded row arrangements with the routed subcircuits intact. The separate 12,288-trial MaxRects run on individual fixed devices leaves 1.10% between their bounding rectangles. Counting the space inside the PCells brings the measured functional open area to **12.96% before routing**. The calculated lower bound for functional open area with abutting, nonoverlapping PCell rectangles and no routing is **12.00%**. The 3% functional open-area target remains open. [Row placement](placement.json) · [MaxRects results](../../packing.json)

Foundry and project LVS match 448 devices, 56 nets and five pins. Removing the VOUT via fails both comparisons. All eight 10 V NFET fingers and 64 PFET fingers retain 37.60 µm² drain area and 41.88 µm drain perimeter. Project DRC reports zero violations. The published wafer.space precheck 1.8.2 Linux image and a macOS replay with KLayout 0.30.13 both find three DF.13_MV and three MDN.17 markers. Applying the two rule files from foundry PR #55 clears all six. Linux and macOS also agree on the terminal connections and device parameters for all 448 extracted cards. Full-die precheck, output with physical wire resistance and reliability qualification remain open. [Published Linux run](https://github.com/2AMLogic/gf180-charge-pump/actions/runs/47325224294) · [Verification record](verification.json) · [Foundry rule change](https://github.com/fossi-foundation/globalfoundries-pdk-libs-gf180mcu_fd_pv/pull/55)

The electrical model uses all 448 foundry device cards and 377 distinct capacitors between the mapped GDS nets. The extraction totals are 14.929 pF to substrate and 1.535 pF between nets. The simulation input ties the substrate to `vss`. That drops the 2.666 pF between `vss` and the substrate and turns 0.744 pF of coupling to `vss` into capacitance to ground, so the input carries 13.007 pF to `vss` and 0.791 pF between other nets. The simulations below treat the wires as ideal conductors, so output with physical wire resistance remains unverified. [Capacitance simulation input](capacitance.spice.gz) · [Extracted SPEF](wires.spef.gz)

## Electrical results

**The compact layout exceeds device ratings at every corner, so these are failing results.** They use the same benches, limits and five sentinel corners as the reference layout, with 448 foundry-extracted devices, routed capacitance at the nominal corner and ideal conductors, on ngspice 47 with no compatibility mode. Nine load and shutdown runs come from the batch fleet. The `low_line` load run and the external-supply run were made locally with `ngspice -n -b`. [Backend per case](results/measurements.json)

At **250 µA** the output stays inside the proposed 8.0–9.0 V band at all five corners over the 10–20 µs hold, spanning **8.02063–8.51572 V**. The reference layout spans 7.99816–8.51127 V on the same bench and misses the floor at low line. Two limits apply to the band statement. At `low_line` the output reaches its 8.02063 V minimum at 11.63 µs and returns to the same value at 18.01 µs, within 2 µs of the end of the hold, so these runs do not demonstrate a steady state with margin above the floor. The band covers the hold only: including startup, the nominal run peaks at 8.97839 V.

| Corner | 250 µA hold (V) | Settled, 18–20 µs (V) | Forward-junction exceedances | Worst forward junction (V, limit 0.30) | Reverse or terminal exceedances | Discharge to 0.1 V (µs) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `nominal` | 8.24465–8.41814 | 8.28779–8.40633 | 88 | 0.90762 | 0 | 21.83 |
| `low_line` | 8.02063–8.42304 | 8.02063–8.15586 | 104 | 0.77033 | 0 | 31.02 |
| `release` | 8.33773–8.51572 | 8.39480–8.50809 | 88 | 0.90822 | 0 | 31.13 |
| `high_cold` | 8.02288–8.18371 | 8.05396–8.17516 | 88 | 0.98403 | 4 | 14.19 |
| `high_hot` | 8.18650–8.38232 | 8.20023–8.31107 | 88 | 0.77004 | 4 | 26.09 |

The worst forward junction at every corner is the drain-body junction of `xdut.xm254`, an `nfet_06v0`. The eight reverse or terminal exceedances reach 6.05415 V at `high_cold` and 6.00882 V at `high_hot` against the 6.0 V limit. The reference layout shows the same class of exceedance, up to 0.98541 V forward and 6.12108 V. Compacting the layout does not resolve the stress gap tracked in #147.

After a charged output is disabled, all five corners fall to 0.1 V within 31.13 µs and stay below it over the final 50 µs of the run. With EN low and 10 V applied externally at the nominal corner, the pump sinks **42.42 mA** against the antifuse fallback budget of 50 µA. The external-supply log does not print the simulator version; the binary used reports ngspice 47. Device stress during shutdown and external drive remains unmeasured.

[Raw logs and measurements](results) · [Decks and replay](simulate.py) · [Reference results](../../probes/routed-corners/results)

## Reproduction

Use the layout generator toolchain in the reference layout README and set `PDK_ROOT` to the parent of the pinned GF180D installation. The build compares every original named PCell and world orientation against the reference stream. From the repository root, run the following.

```sh
study=layout/hv/experiments/compact
work=$(mktemp -d)
python "$study/build.py" --check-search "$work"
cmp "$work/charge_pump_hv.gds" "$study/charge_pump_hv.gds"
cmp "$work/record.json" "$study/record.json"
klt render "$work/charge_pump_hv.gds" --width 1250 --height 1150 --no-labels --fit geometry -o "$work/render"
cmp "$work/render/overview.png" "$study/charge_pump_hv.png"
```

For electrical replay, run foundry LVS against the generated `foundry-reference.spice` with 5LM, 11K top metal and MIM B/2. Save the database, device netlist and log in the build directory as `lvs.lvsdb`, `lvs.spice` and `lvs.log`. Use klayout-tools commit `90b99d3b3149eb11ad4a51dc076a9629c87ed590` for both project LVS and wire extraction.

```sh
(cd "$work" && klt lvs lvs.json --format json > project-lvs.json)
(cd "$work" && klt extract charge_pump_hv.gds --deck gf180mcu --top-cell-pins \
  --parasitics --critical-net-all --distributed-rc --report-parasitics slim \
  --deck-option metal_top=11K -o devices.spice --spef wires.spef --format json > extract.json)
python "$study/capacitance.py" "$work"
```

Replay the measurements from the archived raw logs, or run one case with ngspice 47. The standalone deck uses the checked-in capacitance model in its working directory. Valid case names include `load-nominal`, `shutdown-low_line` and `external`. `simulate.py archive` rebuilds `results/` from completed fleet units and local runs, and refuses any run that does not bind the deck, the model and ngspice 47. It replays the staged directory before renaming it to `results/`, so a rejected archive leaves nothing to clear; an existing `results/` is refused.

```sh
python "$study/simulate.py" check
gzip -dc "$study/capacitance.spice.gz" > "$work/charge_pump_hv.spice"
python "$study/simulate.py" deck load-nominal > "$work/bench.cir"
(cd "$work" && ngspice -b bench.cir)
```
