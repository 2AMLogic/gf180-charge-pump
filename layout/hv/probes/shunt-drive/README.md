# Added clock drive as the stage-1 shunt repair: the circuit that leaves the shunt alone

**Four more copies on each output clock driver clear both output misses of the landed macro on its own routed circuit, and the cost lands at the `high_cold` load edge, not in the stress screen.** On the landed routed circuit (`38102cdc…`, its 448 foundry device cards and capacitance matrix) with the 32 driver cards added, 4 µs load probes at 250 µA read **8.15437–8.40025 V** at `ff`, 125 °C and 3.63 V against 7.80092–8.05624 V as landed, and **8.33913–8.66781 V** at `low_line` against 7.96805–8.39469 V. At `high_cold` the load-edge minimum falls from 8.04192 to **7.98933 V**, 10.7 mV under the floor. The stage-1 plates stay at or under 5.91 V at every corner probed, against 6.0 V. [Record](probes/measurements.json) · [Bench](bench.py)

Issue #271. The committed netlist, macro and spec rows are not changed here. The shunt, its divider and its amplifier are the landed ones; the probe circuits are netlist edits of the landed extraction.

## Why the two named circuits do not land

The EE choice left two directions: a divider step finer than one whole square under the `knee` diodes, or the diodes with the 35:10 divider and added drive. Both are measured here on start-up probes of the same routed circuit, 0.7 µs at 0.5 ns, which the earlier 4 µs probes did not cover: their plate maxima were read over the settled microsecond alone.

| Circuit, start-up | `ff`, 125 °C plate peak (V) | `fs`, −40 °C plate peak (V) | `fs`, −40 °C tap peak (V) |
| --- | ---: | ---: | ---: |
| landed | 5.71166 | 5.93526 | 5.48367 |
| `diode`, 35:10 (PR #303) | 5.95531 | **6.09455** | 5.75046 |
| `knee`, 36:10 (PR #305) | 5.99239 | **6.10626** | 5.79048 |

- **The diode alone crosses the class at `fs`, −40 °C.** With the landed 35:10 divider the series diodes lift the stage-1 plates to 6.09455 V during start-up, 95 mV over the 6.0 V class, where the landed circuit leaves 65 mV. The 36:10 divider adds 12 mV on top. The stress failure PR #305 measured on `knee` is the diode's, not the divider step's, so a finer step cannot repair it.
- **The cause is the amplifier's output slew.** During the start-up the tap crosses its level at about 360 ns and peaks 90 ns later. The one-stage amplifier's output rises at about 10 mV/ns, set by its tail current into the 6.44 pF gate-to-output compensation capacitor and the 1.2 mm clamp's gate, and the clamp draws only once that output reaches its threshold: about 0.8 V as landed, about 1.3 V through the diode. The extra 0.5 V of travel is the extra overshoot.
- **The compensation capacitor sets the exchange.** Without it the diode circuit peaks at 5.97464 V at `fs`, −40 °C, and at 5.95980 V with the 0.8 kΩ tail at 0.2 kΩ as well, with no slow modulation of the gate in 4 µs at `fs`, −40 °C and `high_hot`. The same circuit holds 8.00774–8.23646 V at the missing corner in its 4 µs probe, 7.7 mV over the floor, where the 24 µs deck read the diodes 11 mV lower at their load edge than their 4 µs probe. A divider step of a quarter square lifts that hold and puts the `fs`, −40 °C plate back at 5.97–5.99 V. Neither margin is one to land on.

Two further circuits were probed and do not repair the loss:

- **A current sink at the amplifier's output.** 10.6 µA (one `nfet_03v3`, 1 × 2 µm, gate at `ref`) lowers the clamp's 1.2644 mA to 1.1922 mA and lifts the tap 8 mV. The loop is closed: the tap settles where the clamp takes the pump's excess, 0.2 V under 4.5 × `ref` because the amplifier's output rests 1.3 V under its balance point there. Full correction needs about 0.27 mA of sink, the amplifier's own tail.
- **Longer amplifier channels.** At 2 and 3 µm the four devices raise the gain and slow the loop: the plate peak at `fs`, −40 °C rises to 6.01191 and 6.03440 V, and at `high_hot` to 5.99144 and 6.01616 V.

## The drive

The HV oscillator ends its taper at 12 copies of a 20/10 µm inverter per clock, each driving about 71 pF of plates. On the routed circuit that swing reaches 2.72–2.84 V of the 3.04 V rail in the settled microsecond; with 16 copies it reaches 2.95–3.13 V. The upper stages' boost follows the swing, and the shunt loop, the tap's level and the amplifier are untouched.

| Corner | Landed hold, 2–4 µs (V) | `drive` hold, 2–4 µs (V) | Landed plate peak (V) | `drive` plate peak (V) |
| --- | ---: | ---: | ---: | ---: |
| `nominal` | 8.27293–8.45455 | 8.22331–8.47985 | 5.82068 | 5.83276 |
| `low_line` | 7.96805–8.39469 | **8.33913–8.66781** | 5.51876 | 5.55189 |
| `release` | 8.36691–8.54314 | 8.32469–8.58739 | 5.58687 | 5.57034 |
| `high_cold` | 8.04192–8.21106 | **7.98933**–8.23726 | 5.80820 | 5.82261 |
| `high_hot` | 8.17436–8.40985 | 8.23562–8.47703 | 5.87975 | 5.90391 |
| `ff`, 25 °C | 8.10089–8.29765 | 8.10706–8.35483 | 5.82991 | 5.87541 |
| `ff`, 125 °C | 7.80092–8.05624 | **8.15437–8.40025** | 5.71166 | 5.82343 |
| `fs`, −40 °C | 8.12454–8.29263 | start-up only | 5.93526 | 5.90296 |
| `sf`, −40 °C | 8.20968–8.36801 | 8.13798–8.37441 | 5.91754 | 5.72142 |

- **The fast-hot hold clears by 154 mV** and `low_line`, the separate miss the shunt repair could not reach, by 371 mV. Both corners are pump-limited: their output shunt's gate rests under 0.5 V as landed. The tap rises only 60 mV at `ff`, 125 °C; the upper stages supply the rest.
- **`high_cold` misses at the load edge by 10.7 mV.** There the output shunt regulates: its gate rests at 0.86 V as landed and 1.06 V with the drive, the settled ripple grows from 136 to 215 mV, and the 1 ns step takes the output from about 8.2 V to 7.98933 V before the shunt lets go. The same mechanism lowers the hold minimum at `nominal` and `release` by about 45 mV while the maximum rises 25–44 mV. This is the output shunt's recovery, not the pump's.
- **The plates do not cross.** The drive costs 12–57 mV of start-up peak at the corners where the tap is held near its level and leaves 97 mV at `fs`, −40 °C and 96 mV at `high_hot`; at `sf`, −40 °C it lowers the peak by 196 mV, to 5.72142 V.

## What this record does not show

- **No 24 µs deck and no fleet run.** Every figure is a 4 µs local probe at 0.5 ns on the routed extraction with ideal conductors, except the `start` probes, which are the first 0.7 µs; the `drive` circuit has no load probe at `fs`, −40 °C. The 24 µs deck reads the load edge lower than these probes. The nine-corner screen, the HV5 loads, the charged-shutdown case and the 42-case sweep have not run on the driven circuit.
- **The drive is not generated or laid out.** It is `driver_copies` 16 in `design/generate_netlist.py`'s HV oscillator and 32 more `nfet_03v3`/`pfet_03v3` cards. The layout generator reads the netlist; its packing, the precheck and the extraction have not been rerun.
- **`high_cold` is a miss as it stands.** The next circuit pairs the drive with a faster output-shunt loop at the load edge, or with a smaller step and a shunt repair, and measures both on the 24 µs deck.
- **The screens behind the two bullets are not archived.** The figures for the compensation-capacitor, tail, sink and channel-length variants and for the diodes with added drive come from the same probe decks on the same routed circuit, run locally during this increment; their decks, circuits and logs are not bound by this record. Only the `landed`, `drive`, `diode` and `knee` rows above replay here. Re-run them before any of those figures is quoted in a spec or a decision record.
- **The 10 V device, MIM and well pairs are screened but not scored here.** The decks print every terminal pair; the record quotes the stage-1 plates and the tap alone.

## Reproduce

Set `PDK_ROOT` to the parent of the pinned GF180D installation, or `GF180_PDK_PATH` to its `gf180mcuD` directory. Each probe is about three minutes; two run at a time.

```sh
python3 layout/hv/probes/shunt-drive/bench.py probe /tmp/shunt-drive \
    --item drive@ff_125c --item drive@fs_m40c:start --item landed@fs_m40c:start \
    --item diode@fs_m40c:start --item knee@fs_m40c:start
python3 layout/hv/probes/shunt-drive/bench.py collect /tmp/shunt-drive/* --output /tmp/shunt-drive-record
python3 layout/hv/probes/shunt-drive/bench.py check
```

`check` replays every archived deck against the bench's rendering, every circuit against the landed extraction, and every log's figures.
