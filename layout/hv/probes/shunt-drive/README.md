# Stage-1 shunt and clock-drive probes

> **Which macro.** “Landed”, “committed” and “this macro” on this page mean the macro before the stage-1 repair (GDS `38102cdc…`), now frozen in [`../former-macro`](../former-macro/README.md). The macro in `layout/hv/` since 2026-12-23 is the `repair` circuit (GDS `9d74d6ae…`).

**Sixteen inverter copies per clock clear the 8.0 V output floor at `low_line` and miss it at fast-hot.** With the landed shunt and a 250 µA load, the fast-hot minimum improves by 129.80 mV to **7.93072 V**. The remaining shortfall is 69.28 mV. Pairing the 16-copy driver with the 35:10 diode shunt exceeds the stage-1 plate limit at cold start-up. The circuit choice remains open on #271. [Measurements](probes/measurements.json) · [Bench](bench.py)

These simulations use netlist edits of the landed macro (GDS `38102cdc…`). This archive supersedes the first probe record in this PR. That record's `drive` circuit had 60 inverter copies per clock and its stress measurements omitted required vectors. [Earlier record](https://github.com/2AMLogic/gf180-charge-pump/tree/3934155a529ad0c398896aa66d88c99411d6f8df/layout/hv/probes/shunt-drive)

## Stage-1 plate stress at start-up

The earlier 4 µs probes reported plate peaks over the settled microsecond. These 0.7 µs unloaded probes capture the rise after enable at 100 ns. The plate peak is the larger of C1A and C1B over the full transient.

| Circuit | Plate at `ff`, 125 °C (V) | Plate at `fs`, −40 °C (V) | Tap at `fs`, −40 °C (V) |
| --- | ---: | ---: | ---: |
| Landed, 35:10 | 5.71166 | 5.93526 | 5.48367 |
| `diode`, 35:10 | 5.95531 | 6.09455 | 5.75046 |
| `knee`, 36:10 | 5.99239 | 6.10626 | 5.79048 |
| `diode_drive`, 35:10 and 16 copies | 5.99155 | 6.12158 | 5.77755 |

- **The diode already crosses 6.0 V with the landed divider.** At `fs`, −40 °C the 35:10 diode circuit exceeds the limit by 94.55 mV. The full step to 36:10 adds 11.71 mV. Both measured endpoints exceed the limit. Adding four driver copies to the 35:10 diode circuit leaves only 8.45 mV at fast-hot start-up and exceeds the limit by 121.58 mV at cold start-up. Its 250 µA fast-hot hold is 8.09926–8.32711 V.
- **The cause is the amplifier's output slew.** During the start-up the tap crosses its level at about 360 ns and peaks 90 ns later. The one-stage amplifier's output rises at about 10 mV/ns, set by its tail current into the 6.44 pF gate-to-output compensation capacitor and the 1.2 mm clamp's gate, and the clamp draws only once that output reaches its threshold: about 0.8 V as landed, about 1.3 V through the diode. The extra 0.5 V of travel is the extra overshoot.
- **The compensation capacitor sets the exchange.** Without it the diode circuit peaks at 5.97464 V at `fs`, −40 °C, and at 5.95980 V with the 0.8 kΩ tail at 0.2 kΩ as well, with no slow modulation of the gate in 4 µs at `fs`, −40 °C and `high_hot`. The same circuit holds 8.00774–8.23646 V at the missing corner in its 4 µs probe, 7.7 mV over the floor, where the 24 µs deck read the diodes 11 mV lower at their load edge than their 4 µs probe. A divider step of a quarter square lifts that hold and puts the `fs`, −40 °C plate back at 5.97–5.99 V. Neither margin is one to land on.

Two further exploratory screens investigated the amplifier. Their decks and logs were outside the archive.

- **A current sink at the amplifier's output.** 10.6 µA (one `nfet_03v3`, 1 × 2 µm, gate at `ref`) lowers the clamp's 1.2644 mA to 1.1922 mA and lifts the tap 8 mV. The loop is closed: the tap settles where the clamp takes the pump's excess, 0.2 V under 4.5 × `ref` because the amplifier's output rests 1.3 V under its balance point there. Full correction needs about 0.27 mA of sink, the amplifier's own tail.
- **Longer amplifier channels.** At 2 and 3 µm the four devices raise the gain and slow the loop: the plate peak at `fs`, −40 °C rises to 6.01191 and 6.03440 V, and at `high_hot` to 5.99144 and 6.01616 V.

## Output with the landed shunt

The HV oscillator drives each clock with twelve 20/10 µm inverter copies. The probe adds four PMOS and four NMOS cards per clock, sixteen new cards across CLKA and CLKB. At `ff`, 125 °C and 3.63 V, CLKA’s peak-to-peak swing increases from 2.742 V to 2.835 V over 3–4 µs under the 250 µA load.

The hold columns cover the entire 2–4 µs load interval. Each plate column gives the larger of the C1A and C1B maxima over 0–4 µs, including start-up. All four columns come from the load decks.

| Corner | Landed hold, 2–4 µs (V) | `drive` hold, 2–4 µs (V) | Landed plate peak (V) | `drive` plate peak (V) |
| --- | ---: | ---: | ---: | ---: |
| `nominal` | 8.27293–8.45455 | 8.26341–8.46542 | 5.82068 | 5.84369 |
| `low_line` | 7.96805–8.39469 | 8.09322–8.51196 | 5.51876 | 5.55542 |
| `release` | 8.36691–8.54314 | 8.36137–8.56965 | 5.58687 | 5.60567 |
| `high_cold` | 8.04192–8.21106 | 8.03208–8.22242 | 5.80820 | 5.82076 |
| `high_hot` | 8.17436–8.40985 | 8.26478–8.45085 | 5.87975 | 5.90252 |
| `ff`, 25 °C | 8.10089–8.29765 | 8.13870–8.33202 | 5.82991 | 5.84892 |
| `ff`, 125 °C | 7.80092–8.05624 | 7.93072–8.19094 | 5.71166 | 5.74463 |
| `fs`, −40 °C | 8.12454–8.29263 | 8.12165–8.32718 | 5.93526 | 5.95172 |
| `sf`, −40 °C | 8.20968–8.36801 | 8.19501–8.37354 | 5.91754 | 5.78326 |

- At `low_line` the 16-copy driver improves the minimum by **125.17 mV** and clears the 8.0 V floor by **93.22 mV**. Fast-hot is the only driven corner whose 2–4 µs hold dips below the floor.
- At `high_cold` the minimum falls by **9.84 mV** to 8.03208 V at 2.011 µs, leaving 32.08 mV above the floor. The peak-to-peak output ripple during 3–4 µs grows from 135.76 mV to 157.49 mV.
- The highest driven stage-1 plate voltage is **5.95172 V** at `fs`, −40 °C, leaving **48.28 mV** below 6.0 V. At `high_hot` the plate reaches 5.90252 V and leaves 97.48 mV.

## Scope of the record

The probes use ngspice 47, the pinned GF180D models, a 0.5 ns maximum step and the nominal routed capacitance matrix with ideal conductors. The drive variants use the landed wiring capacitance. The archived logs contain both extrema for every MOS, MIM, PNP and raised-well terminal pair in the deck. The table reports the stage-1 plate peaks. A full device-stress verdict and the 24 µs hold on a newly routed macro remain work for #271, together with the 42-case sweep, HV5 loads and charged shutdown.

The capacitor, tail, sink and channel-length figures above come from earlier exploratory screens. Their decks and logs are unavailable for replay here. The archive covers `landed`, `drive`, `diode`, `knee` and `diode_drive`.

## Reproduce

Set `PDK_ROOT` to the parent of the pinned GF180D installation, or `GF180_PDK_PATH` to its `gf180mcuD` directory. The CLI runs two probes at a time. For example, to reproduce a loaded case and compare the cold start-up circuits, run the following from the repository root.

```sh
python3 layout/hv/probes/shunt-drive/bench.py probe /tmp/shunt-drive \
    --item drive@ff_125c --item drive@fs_m40c:start --item landed@fs_m40c:start \
    --item diode@fs_m40c:start --item knee@fs_m40c:start --item diode_drive@fs_m40c:start
python3 layout/hv/probes/shunt-drive/bench.py collect /tmp/shunt-drive/* --output /tmp/shunt-drive-record
python3 layout/hv/probes/shunt-drive/bench.py check
```

`check` replays the committed archive. It verifies the GDS and extraction hashes, regenerates each deck and circuit, matches the log’s title to its circuit hash and timeline, and requires the final simulated time and every requested measurement.
