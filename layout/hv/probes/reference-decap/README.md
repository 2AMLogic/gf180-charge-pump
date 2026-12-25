# Reference bypass on the routed pump

> **Which macro.** “Landed”, “committed” and “this macro” on this page mean the macro before the stage-1 repair (GDS `38102cdc…`), now frozen in [`../former-macro`](../former-macro/README.md). The macro in `layout/hv/` since 2026-12-23 is the `repair` circuit (GDS `9d74d6ae…`).

**The stage-1 reverse peak is a start-up excursion of the bandgap reference, and one device change removes it in simulation.** At the two 3.63 V sentinels the stage-1 flying plates exceed the 6.0 V class of their `nfet_06v0` switches because `ref` rises 7–10 % during the first microsecond after EN, through the routed coupling from `v1`, `pgood`, `vout` and `vr` and through the gates that sample it, and the regulated clock rail follows at 2.4 ×. Replacing the 26 × 26 µm MIM on `ref` with eight 40 × 40 µm units holds the stage-1 plates at **5.82536 V at `high_cold` and 5.89615 V at `high_hot`** over the whole 24 µs transient and leaves **zero reverse exceedances at all five corners** in the same ten routed fleet cases. The 8.0–9.0 V row at 0.25 mA moves by at most **6.4 mV**. The change has since landed (issue #260): the committed macro is the one [the patch](reference-bypass.patch) regenerates to, and the committed HV records are rerun on it. This directory keeps the study that sized it, with the circuit it ran on before the change frozen beside it. [Start-up probes](probes.json) · [Fleet record](results/measurements.json) · [Macro receipt](macro.json) · [Bench](bench.py)

## Devices and node

The four instances are the two fingers of each stage-1 NMOS switch of the routed pump: `XM254` and `XM255` (`XN1`: drain `C1A`, gate `C1B`) and `XM257` and `XM258` (`XN2`: drain `C1B`, gate `C1A`). The node that overshoots is the pair of stage-1 flying plates. `C1B` reaches **6.12108 V** at `high_cold`, as the gate-body of `XN1` and the drain-body of `XN2`; `C1A` reaches 6.00902 V on the other two instances. At `high_hot` `C1B` reaches **6.02672 V** and `C1A` stays at 5.93876 V. [As-routed record](as-routed/measurements.json)

## What sets the peak

Start-up does, through the reference. Neither the settled clock swing nor the input level alone crosses the bound.

| Case | `ref` peak (V) | Regulated rail peak (V) | Plate peak (V) | Plates at 1.0–1.2 µs (V) | Output peak (V) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `high_cold`, as routed | 1.31268 | 3.2760 | 6.1211 | 5.6885 | 9.0204 |
| `high_cold`, coupling to `v1`, `pgood`, `vout` and `vr` removed | 1.21008 | 3.1011 | 5.8197 | 5.6882 | 8.4750 |
| `high_cold`, ideal source on `ref` | 1.18551 | 3.0438 | 5.7487 | 5.6881 | 8.3450 |
| `high_cold`, eight-unit bypass | 1.21027 | 3.0571 | 5.8254 | 5.7395 | 8.4909 |
| `high_hot`, as routed | 1.28534 | 3.2166 | 6.0267 | 5.7610 | 8.7643 |
| `high_hot`, coupling to `v1`, `pgood`, `vout` and `vr` removed | 1.22428 | 3.1193 | 5.8600 | 5.7617 | 8.5092 |
| `high_hot`, ideal source on `ref` | 1.20936 | 3.0818 | 5.8303 | 5.7615 | 8.4659 |
| `high_hot`, eight-unit bypass | 1.22803 | 3.0919 | 5.8961 | 5.8206 | 8.5700 |

The plate peak is the larger of `C1A` and `C1B`. Each probe is 1.2 µs from the operating point on local ngspice 47 with the pinned models, a 0.2 ns maximum step and the bench's EN edge at 100 ns.

- **Timing.** The plate peaks fall at 323 ns (`high_cold`) and 629 ns (`high_hot`), about 220 ns and 530 ns after EN begins to rise at 100 ns. Over 1.0–1.2 µs the same plates peak at 5.69 V and 5.76 V.
- **The reference moves, the bandgap does not.** `ref` leaves its operating point of 1.18551 V (`high_cold`) and 1.20936 V (`high_hot`) while the bandgap's emitter node `xref_vf` moves by 5.6 mV and 3.5 mV. The driver rail follows at 2.4 × and peaks at 3.2760 V and 3.2166 V against settled peaks of 2.96 V and 3.03 V. A flying plate sits one clock swing above VDD, so the excursion crosses the bound only where VDD is 3.63 V: the same excursion at `nominal` peaks at 5.9507 V.
- **The routing carries most of it.** Removing four extracted capacitors, `ref` to `v1` (68.5 fF), `pgood` (30.6 fF), `vr` (15.0 fF) and `vout` (11.4 fF), cuts the excursion by four fifths. The rest enters through the gates of the four NMOS devices that sample `ref`: the LDO's error amplifier `XM164`, PGOOD's `XM167` and both shunt amplifiers `XM169` and `XM170`, whose drains and tails swing during start-up. `ref` carries 1.35 pF of bypass and about 50 kΩ of impedance, so it recovers with a time constant of hundreds of nanoseconds. Consistent with this, the schematic screen without routed capacitance peaks at 5.89438 V and the routed one at 6.12108 V.
- **Controls.** An ideal source on `ref` leaves 5.7487 V and 5.8303 V: the remainder is the rail's own response to the load step and the plate's start-up operating point, which no bypass removes.
- **Fleet against probes.** The plate peaks of the 24 µs fleet cases match these 1.2 µs probes within 0.3 mV at all five corners, before and after the change, so the excursion is over within the first microseconds.

## The change

The HV variant's bandgap takes `xdec ref vss cap_mim_2f0_m4m5_noshield c_length=40u c_width=40u m=8` in place of its 26 × 26 µm unit. [The patch](reference-bypass.patch) carries it as an HV-only generator parameter; the 5 V design's netlist stays byte-identical. This bench applies the same device to the routed circuit as it was before the change, [`as-routed.capacitance.spice.gz`](as-routed.capacitance.spice.gz): [the variant](capacitance.spice.gz) differs from it by that one card and by nothing else, so the ten decks and the screen are the routed bench's own. The ten cases of that earlier circuit, which the study called its routed arm, are in [`as-routed/`](as-routed).

| 40 × 40 µm units | Bypass (pF) | `high_cold` plate peak (V) | `high_cold` `ref` peak (V) | `high_hot` plate peak (V) | `high_hot` `ref` peak (V) |
| ---: | ---: | ---: | ---: | ---: | ---: |
| none, the 26 × 26 µm unit | 1.35 | 6.1211 | 1.31268 | 6.0267 | 1.28534 |
| 3 | 9.6 | 5.9182 | 1.23954 | 5.9563 | 1.24690 |
| 4 | 12.8 | 5.8861 | 1.22927 | 5.9383 | 1.24067 |
| 6 | 19.2 | 5.8472 | 1.21715 | 5.9124 | 1.23278 |
| **8** | 25.6 | **5.8254** | 1.21027 | **5.8961** | 1.22803 |
| 16 | 51.2 | 5.7875 | 1.19873 | 5.8670 | 1.21965 |

Three units already bring both sentinels under 6.0 V but leave 44 mV at `high_hot`. Eight are the fewest that keep both at least 100 mV under the bound, which has no tolerance. The seven added units occupy 0.0112 mm², 1.3 % of the macro.

## Five routed corners with the bypass

Ten 24 µs cases, five load and five charged shutdown, ran on the batch fleet with the decks of the routed record: the same 448 foundry device cards, the same extracted capacitance matrix, ideal conductors and ngspice 47, with the bypass as the only change. Each load case screens six terminal pairs per MOSFET, every MIM plate, both PNP polarities and every PMOS well on every instance over the whole transient. **No reverse exceedance remains at any of the five corners.** The hold at 250 µA moves by at most 6.37 mV (`high_hot`), the settled window by 0.06 mV and the release peak by 5.68 mV. The start-up output peak falls at every corner whose reference was kicked, from 9.02037 to 8.49086 V at `high_cold`.

| Corner | Hold at 250 µA as routed (V) | Hold with the bypass (V) | Reverse exceedances, as routed then with the bypass | Plate peak as routed (V) | Plate peak with the bypass (V) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `nominal` | 8.23924–8.42015 | 8.24092–8.42207 | 0 then 0 | 5.95070 | 5.83878 |
| `low_line` | 7.99816–8.39687 | 7.99810–8.39302 | 0 then 0 | 5.52784 | 5.52833 |
| `release` | 8.33111–8.51127 | 8.33366–8.51473 | 0 then 0 | 5.60199 | 5.59536 |
| `high_cold` | 8.01812–8.18642 | 8.01924–8.18765 | 8 then 0 | 6.12108 | 5.82536 |
| `high_hot` | 8.16388–8.39248 | 8.17025–8.39548 | 4 then 0 | 6.02672 | 5.89615 |

The plate peak is the larger of `C1A` and `C1B` over 0–24 µs, read from the archived logs. Sixteen marginal forward-junction exceedances also disappear at `high_hot` and `release`, the drain-body excursions of the stage-2 B-phase fingers of `XP4` (`XM108`–`XM115`) and `XP6` (`XM148`–`XM155`), and none appears: the worst forward junction is unchanged at 0.98542 V on `XM257` against the 0.30 V bound, the disclosed forward miss.

| Corner | 250 µA hold (V) | Settled, 18–20 µs (V) | Release peak (V) | Maximum anywhere (V) | Forward-junction exceedances | Worst forward junction (V, limit 0.30) | Reverse exceedances | Discharge to 0.1 V (µs) | End hold (V) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `nominal` | 8.24092–8.42207 | 8.28377–8.40873 | 8.45770 | 8.70949 | 88 | 0.90792 | 0 | 21.84 | 0.03418 |
| `low_line` | 7.99810–8.39302 | 7.99815–8.14285 | 8.43668 | 8.43762 | 104 | 0.76898 | 0 | 31.03 | 0.03903 |
| `release` | 8.33366–8.51473 | 8.38768–8.50789 | 8.59874 | 8.71515 | 88 | 0.90610 | 0 | 31.12 | 0.03324 |
| `high_cold` | 8.01924–8.18765 | 8.04990–8.17792 | 8.21125 | 8.49086 | 88 | 0.98542 | 0 | 14.20 | 0.03340 |
| `high_hot` | 8.17025–8.39548 | 8.17855–8.29509 | 8.40829 | 8.57000 | 88 | 0.76952 | 0 | 26.16 | 0.03703 |

All five charged outputs discharge through 0.1 V within 0.07 µs of the as-routed record and hold below it. [Measurements and logs](results)

The 8.0–9.0 V row (HV2) is judged on the whole hold at 0.25 mA, `hold_min` to `hold_max` over 10–20 µs with the 1 ns edges inside. `all_max` is the output's maximum anywhere in the transient, the HV3 quantity. At `low_line` the output reaches 7.99810 V over the hold, 1.90 mV under the floor where the as-routed record reaches 7.99816 V: that disclosed miss stands, and this change does not address it.

## Corners outside the sentinel set

The spec screens five corners. Four more 3.63 V corners, probed locally for 1.2 µs with the bench's stimulus, cross or approach the bound as routed and come under it with the bypass. The thinnest, `fs` at −40 °C, keeps 50 mV; the start-up excursion at the cold fast corners is larger than either sentinel shows.

| Corner | Routed plate peak (V) | Plate peak with the bypass (V) | Margin to 6.0 V | Routed output peak (V) | Output peak with the bypass (V) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `high_cold`: ff, −40 °C, 3.63 V | 6.1211 | 5.8254 | 175 mV | 9.0204 | 8.4909 |
| `high_hot`: sf, 125 °C, 3.63 V | 6.0267 | 5.8961 | 104 mV | 8.7643 | 8.5700 |
| `nominal`: typical, 25 °C, 3.30 V | 5.9507 | 5.8388 | 161 mV | 8.9793 | 8.7095 |
| `low_line`: ss, 125 °C, 2.97 V | 5.5278 | 5.5281 | 472 mV | 8.4365 | 8.4370 |
| `release`: ss, 25 °C, 2.97 V | 5.6020 | 5.5954 | 405 mV | 8.7396 | 8.7151 |
| ff, 25 °C, 3.63 V | 6.0493 | 5.8488 | 151 mV | 8.8102 | 8.4783 |
| ff, 125 °C, 3.63 V | 5.8036 | 5.7276 | 272 mV | 8.2922 | 8.1734 |
| fs, −40 °C, 3.63 V | 6.1924 | 5.9496 | 50 mV | 9.0587 | 8.5260 |
| sf, −40 °C, 3.63 V | 6.2632 | 5.9156 | 84 mV | 9.3636 | 8.7945 |

At `sf`, −40 °C the intermediate tap `v1` also reaches 6.0541 V as routed, above the 6.0 V class of its shunt, and 5.6365 V with the bypass. The extra corners are probes, not records: they are not part of the spec and were not run on the fleet.

## The macro the change regenerates

The study applied the patch to a scratch copy, regenerated the netlist and the macro there, and ran `layout/hv/verify.py` in that copy; [the receipt](macro.json) is that run. Now that the change has landed, `macro.py --check` binds the committed design to the patch: reversing it in a scratch copy gives the netlist the study started from, and the committed stream record and verification receipt equal the receipt's.

| Quantity | Macro before the change | Regenerated with the bypass |
| --- | ---: | ---: |
| Instances, of which MIM | 448, 144 | 455, 151 |
| Nets and pins | 56, 5 | 56, 5 |
| Outline including pads | 966.29 × 882.73 µm | 831.31 × 1014.03 µm |
| Functional open area inside the device rectangle | 55.51% | 53.38% |
| Foundry DRC on the published deck | 6 markers: 3 × DF.13_MV, 3 × MDN.17 | the same 6 markers, all in `PFET_10V0_ASYM_PAIR_W40_L0P6` |
| Foundry LVS | 448 devices match | 455 devices match |
| Project DRC (`klt drc`) | 0 violations | 0 violations |
| Project LVS (`klt lvs`) | match | match |
| Disconnected-VOUT control, foundry and project | mismatch, mismatch | mismatch, mismatch |

The verification receipt equals the committed one in every entry that does not count devices: shuttle image and PDK, foundry DRC, the 10 V junction geometry, project DRC and the project VOUT-open control. The regenerated outline still fits the 1052 × 1647 µm core of `slot_0p5x0p5`.

## Landing

The patch landed with issue #260, and every committed HV record that binds the design netlist was rerun:

1. `design/generate_netlist.py --hv` and the 42-case HV matrix record on the committed netlist.
2. `layout/hv/generate.py`, then `layout/hv/verify.py` for DRC and LVS as above.
3. `layout/hv/simulate_extracted.py` and the interconnect extraction, then the routed bench on the re-extracted capacitance: [`../routed-corners`](../routed-corners).
4. The quarter-slot die record under [`../../precheck`](../../precheck), composed and prechecked again for the taller outline.

On the re-extracted macro the stage-1 plates peak at 5.80820 V at `high_cold` and 5.88029 V at `high_hot`, with zero reverse exceedances at all five corners as in the study. Two things differ from the study's variant on the earlier circuit. The hold at 250 µA at `low_line` reads 7.96753–8.40744 V, 30.6 mV lower at `hold_min` than either arm here, with the regenerated macro's routing rather than the bypass: swapping the device alone moved it by 0.06 mV here and by [0.04 mV on the landed circuit](../low-line-attribution/README.md). And on the schematic matrix PGOOD asserts during start-up at 7.98417 V at `high_hot`, 15.8 mV under the 8.0 V floor, where it asserted at 8.05319 V before: the bypass removes the kick of `ref` that used to lift the trip. Both are recorded where they were measured, in [the layout record](../former-macro/README.md#five-corners-with-routed-capacitance) and in [the selection record](../../../../design/topology-selection-hv.md).

## Reproduce

Set `GF180_PDK_PATH` to the pinned `gf180mcuD` installation. `python3 layout/hv/probes/reference-decap/bench.py circuit` writes the variant circuit and `probe` runs the thirty local start-up probes, about a quarter of an hour on two workers. `render DIRECTORY` writes the ten-case fleet request. `check` replays the committed logs of both arms against their circuits, the decks and the GDS:

```sh
python3 layout/hv/probes/reference-decap/bench.py check
python3 layout/hv/probes/reference-decap/macro.py --check
```

`macro.py --check` reads the repository and regenerates nothing; it needs no layout toolchain and does not run the shuttle container.
