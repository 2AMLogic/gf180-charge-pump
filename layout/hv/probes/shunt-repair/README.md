# The stage-1 shunt repair: a circuit with both margins

> **Which macro.** “Landed”, “committed” and “this macro” on this page mean the macro before the stage-1 repair (GDS `38102cdc…`), now frozen in [`../former-macro`](../former-macro/README.md). The macro in `layout/hv/` since 2026-12-23 is the `repair` circuit (GDS `9d74d6ae…`).

**One circuit clears the fast-hot hold and keeps the stage-1 plates inside the 6.0 V class.** The `repair` circuit — the series diodes under the stage-1 clamp, twenty-four inverter copies per clock, no compensation capacitor on the stage-1 amplifier, three times the width of each stage-1 PMOS switch, and the output shunt's divider at 62:10 squares — holds **8.146–8.397 V at `ff`, 125 °C and 3.63 V at 250 µA** in its 4 µs probe, against 7.80092–8.05624 V on the landed macro, and its highest start-up plate over the nine corners is **5.93841 V at `sf`, −40 °C**, 62 mV under the class. On the batch fleet's 24 µs deck it holds 8.08213–8.52439 V at `low_line` and 8.14209–8.40386 V at `ff`, 125 °C, with no reverse exceedance at either corner. Nothing is landed: the committed netlist, macro and every record bound to them are unchanged. [Local probes](probes/measurements.json) · [24 µs deck](results/measurements.json) · [Bench](bench.py) · [Generator patch](repair.patch)

Issue #271. The record extends the two before it: the diodes ([`../shunt-knee`](../shunt-knee/README.md)) and the added drive ([`../shunt-drive`](../shunt-drive/README.md)).

## The two constraints

- **Fast-hot output.** At `ff`, 125 °C and 3.63 V the landed shunt loads the tap it is meant to hold and the clock swings 2.742 V; the 250 µA hold reads 7.80092–8.05624 V in the 4 µs probe.
- **Cold start-up plates.** The stage-1 plates ride one PMOS-switch drop above the tap. At `fs`, −40 °C the landed tap peaks at 5.48367 V and the plates at 5.93526 V, 65 mV under the class. A diode under the clamp adds 0.5 V to the amplifier's travel before the clamp draws, and the tap rises to the pump's open-circuit ceiling before the loop catches it: 5.75046 V and 6.09455 V on the plates. No circuit that fails the second constraint can land, whatever it holds.

## The circuits at the two binding corners

The rows show successive circuit configurations. The step to `candidate` changes both driver count and PMOS width. The plate is the larger of C1A and C1B over a 0.7 µs unloaded start-up at `fs`, −40 °C; the hold is VOUT over 2–4 µs at 250 µA at `ff`, 125 °C.

| Circuit | Edits | Plate at `fs`, −40 °C (V) | Tap (V) | Hold at `ff`, 125 °C (V) |
| --- | --- | ---: | ---: | ---: |
| `landed` | none | 5.93526 | 5.48367 | 7.80092–8.05624 |
| `diode_drive16` | diodes, 16 copies | 6.12158 | 5.77755 | 8.09926–8.32711 |
| `diode_drive16_p6x2` | and twice the PMOS switch width | 6.03457 | 5.83829 | 8.05699–8.28476 |
| `diode_drive16_fast` | and no compensation capacitor | 5.87164 | 5.62862 | 8.05647–8.28479 |
| `candidate` | 24 copies, three times the switch width, no capacitor | 5.82694 | 5.68509 | 8.12199–8.34531 |
| `repair` | and the output divider at 62:10 | 5.82704 | 5.68523 | 8.14569–8.39675 |

- **Doubling the PMOS switch width reduces the cold plate peak.** From `diode_drive16` to `diode_drive16_p6x2`, the plate peak falls by 87 mV even as the tap peak rises by 61 mV. The gap between their peaks falls from 0.344 V to 0.196 V. The fast-hot hold minimum falls by 42 mV.
- **Removing the compensation capacitor lowers both cold start-up peaks.** From `diode_drive16_p6x2` to `diode_drive16_fast`, removing only the 6.44 pF gate-to-tap capacitor lowers the `fs`, −40 °C tap peak from 5.83829 V to 5.62862 V and the stage-1 plate peak from 6.03457 V to 5.87164 V. The fast-hot hold minimum moves from 8.05699 V to 8.05647 V.
- **The 24-copy candidate has a wider clock swing at fast-hot.** From `diode_drive16_fast` to `candidate`, the driver count rises from 16 to 24 and the stage-1 PMOS switches go from four to six fingers. Together these edits raise the 2–4 µs hold minimum from 8.05647 V to 8.12199 V and the 3–4 µs peak-to-peak CLKA swing from 2.82877 V to 2.93634 V.

## The repair at nine corners

Local 4 µs probes: start-up, one microsecond at zero load, two at 250 µA with the 1 ns load edge inside the hold. [Landed nine-corner loads](../shunt-drive/README.md)

| Corner | Landed start-up plate (V) | Repair start-up plate (V) | Landed tap peak (V) | Repair tap peak (V) |
| --- | ---: | ---: | ---: | ---: |
| `nominal` | 5.82068 | 5.78779 | 5.56520 | 5.72707 |
| `low_line` | 5.45165 | 5.42437 | 5.23786 | 5.39355 |
| `release` | 5.54693 | 5.53774 | 5.34869 | 5.48927 |
| `high_cold` | 5.80820 | 5.78156 | 5.43496 | 5.70005 |
| `high_hot` | 5.87975 | 5.86881 | 5.58441 | 5.80298 |
| `ff`, 25 °C | 5.82991 | 5.82055 | 5.43944 | 5.72666 |
| `ff`, 125 °C | 5.71166 | 5.79319 | 5.27478 | 5.70281 |
| `fs`, −40 °C | 5.93526 | 5.82704 | 5.48367 | 5.68523 |
| `sf`, −40 °C | 5.91754 | **5.93841** | 5.63838 | 5.87467 |

| Corner | Repair hold, 2–4 µs (V) | Settled, 3–4 µs (V) | Plate over 1–4 µs (V) | CLKA swing (V) | Landed hold, 2–4 µs (V) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `nominal` | 8.46877–8.69008 | 8.46877–8.64266 | 5.64806 | 0.039–3.010 | 8.27293–8.45455 |
| `low_line` | 8.08338–8.52537 | 8.08338–8.27564 | 5.44353 | 0.023–2.925 | 7.96805–8.39469 |
| `release` | 8.48910–8.80451 | 8.48910–8.65238 | 5.54706 | 0.019–2.931 | 8.36691–8.54314 |
| `high_cold` | 8.22892–8.44428 | 8.22892–8.40306 | 5.51939 | 0.049–2.940 | 8.04192–8.21106 |
| `high_hot` | 8.33553–8.59105 | 8.33553–8.49493 | 5.66205 | 0.071–3.013 | 8.17436–8.40985 |
| `ff`, 25 °C | 8.24008–8.50438 | 8.24008–8.41690 | 5.59941 | 0.059–2.979 | 8.10089–8.29765 |
| `ff`, 125 °C | 8.14569–8.39675 | 8.14569–8.32367 | 5.63449 | 0.070–3.006 | 7.80092–8.05624 |
| `fs`, −40 °C | 8.31267–8.55493 | 8.31267–8.49521 | 5.62476 | 0.023–2.986 | 8.12454–8.29263 |
| `sf`, −40 °C | 8.41869–8.60807 | 8.42371–8.58019 | 5.59250 | 0.051–2.976 | 8.20968–8.36801 |

- **The floor.** The lowest hold minimum is 8.08338 V at `low_line`, 83 mV over the floor; fast-hot clears by 145.69 mV. The landed macro misses at both corners in the same probes.
- **The plates.** The worst start-up plate moves from `fs`, −40 °C (65 mV of margin) to `sf`, −40 °C (62 mV). Over the loaded probes the plates stay at or under 5.66205 V.
- **The ceiling.** The hold maximum is 8.80451 V at `release`. The output's largest excursion anywhere is 9.0486 V at `sf`, −40 °C during start-up, 451 mV under the 9.5 V HV3 bound; the committed record's is 8.69393 V.

## The 24 µs deck

The routed bench's own load deck, 10 µs at zero load, the 1 ns edge, the 10 µs hold at 250 µA, the release, as `klt sim` deck lists on the batch fleet in ngspice 47: six terminal pairs per MOSFET, every MIM plate, both PNP polarities and every raised well over the whole transient. [Record](results/measurements.json)

| Corner | Comparison hold, 10–20 µs (V) | `candidate` hold, 10–20 µs (V) | `repair` hold, 10–20 µs (V) | Repair settled, 18–20 µs (V) | Repair release peak (V) | Reverse exceedances |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `ff`, 125 °C, 3.63 V | 7.81732–8.06749 (bypass0¹) | 8.11845–8.34088 | 8.14209–8.40386 | 8.14266–8.31700 | 8.40414 | 0 |
| `low_line` | 7.96753–8.40744 | 8.07907–8.52317 | 8.08213–8.52439 | 8.08215–8.27419 | 8.52598 | 0 |
| `high_cold` | 8.01733–8.18721 | **7.99807**–8.20673 | 8.21277–8.40328 | 8.22525–8.39353 | 8.45475 | 0 |
| `fs`, −40 °C | 8.09162–8.25883 (bypass8¹) | 8.08271–8.30979 | 8.29790–8.50959 | 8.30294–8.47511 | 8.58013 | 0 |

¹ The fast-hot and `fs`, −40 °C comparisons come from GDS `b5079f7fb4b0`, with zero and eight added reference-bypass units respectively. The landed GDS `38102cdc8b93` supplies the `low_line` and `high_cold` comparisons and the extraction used for both edited circuits. Its 24 µs baseline at fast-hot and `fs`, −40 °C, measured on 2026-12-21, is 7.79803–8.04296 V and 8.08928–8.25443 V ([added-corner record](../routed-corners/added/measurements.json)). [Earlier bypass study](../screen-corners/results/measurements.json) · [Landed 24 µs record](../routed-corners/results/measurements.json)

- **The missing corner clears on the signoff deck.** The repair holds 8.14209–8.40386 V over the whole 10–20 µs hold at `ff`, 125 °C and 3.63 V, 142 mV over the floor at its lowest point. Changing only the output divider raises the minimum by 24 mV from the `candidate`'s 8.11845 V.
- **`low_line` clears with it.** The minimum rises from 7.96753 V on the landed extraction to 8.08213 V on the repair.
- **The output-divider change restores the `high_cold` margin.** The `candidate` reads 7.99807 V at the load edge there, 1.93 mV under the floor, where the landed macro leaves 17 mV. At `high_cold` the output shunt regulates, and its one-stage amplifier holds the output 0.3 V under its level because the clamp takes the pump's whole excess. The 62:10 divider moves that level from 7.0 × `ref` to 7.2 × `ref`; the corner reads 8.21277 V, 213 mV over the floor, and the regulated corners rise with it.
- **No reverse exceedance at the four corners on either circuit.** Forward body-junction exceedances are 113 per case: the disclosed FAIL against HV6's gated 0.30 V limit.

The four `candidate` runs are `klt-sim-05bc4397053d`, `klt-sim-dece6feed308`, `klt-sim-72c63ec1b59c` and `klt-sim-2aaae53dbd5a`; the four `repair` runs are `klt-sim-916d8f62d53b`, `klt-sim-e8b7a4e9fffd`, `klt-sim-468bfd62b33c` and `klt-sim-f9b70e9e9abd`. [Candidate record](results-candidate/measurements.json)

## The loop without its capacitor

The capacitor was the stage-1 shunt's only compensation, so the record looks for ringing. At every corner where the shunt regulates, the loaded hold's range equals the settled microsecond's range at fast-hot and exceeds it only by the load-edge response: at `high_hot` the repair holds 8.33553–8.59105 V over 2–4 µs and 8.33553–8.49493 V over 3–4 µs; at `nominal` both read 8.46877 V at their minimum. The amplifier's gate settles within 250 ns of the load edge and stays within 46 mV of its mean afterwards, in the saved waveforms of the `high_hot` probes. The 24 µs decks agree: the settled windows are narrower than the holds. A slow oscillation would widen the hold against the settled window at every corner where the shunt regulates, and none does.

## What this record does not show

- **The repair is not generated or laid out.** The generator patch reproduces the measured high-side divider, with 32 squares from VOUT to the routed midpoint and 30 from there to feedback. [repair.patch](repair.patch) is the change to `design/generate_netlist.py` that emits it ([the netlist it generates](repair.spice), `9673ae94…`); the layout generator needs no change beyond what the `knee` experiment showed. Landing it replaces the 42-case schematic record, the figures it moves in the design record and the spec, and every probe bound to the landed GDS by hash.
- **Five corners have no 24 µs deck.** `nominal`, `release`, `high_hot`, `ff` at 25 °C and `sf` at −40 °C have 4 µs probes only. The landed macro's own 24 µs runs at the four added corners are in [`../routed-corners/added`](../routed-corners/added/measurements.json) (2026-12-21); this record's repair and candidate decks at `ff`, 25 °C and `sf`, −40 °C are still unrun.
- **The output divider is a design decision.** 62:10 squares moves the nominal clamp target from 8.5 V (`target_v`) to 8.7 V, inside the 8.0–9.0 V band. The 0.1, 0.5 and 1.0 mA loads, the charged-shutdown case and the open-clamp control did not run on it.
- **Unbound screens.** A 0.4 kΩ amplifier tail, a doubled tap reservoir, twice the amplifier channel length and width, and twice the PMOS 10 V switch width were screened on the same two corners before this record; their decks and logs are not archived. The tail moved the cold plate by −23 mV and the reservoir the fast-hot hold by +5 mV; the amplifier devices worsened both; the wider 10 V switches cost 290 mV of fast-hot hold.
- **Ideal conductors.** Every run keeps the landed capacitance matrix with ideal conductors; the output with physical wire resistance remains unverified, as before.

## Reproduce

Set `PDK_ROOT` to the parent of the pinned GF180D installation, or `GF180_PDK_PATH` to its `gf180mcuD` directory. The CLI runs two probes at a time.

```sh
work=$(mktemp -d)
python3 layout/hv/probes/shunt-repair/bench.py probe "$work/probes" \
    --item repair@ff_125c --item repair@ff_125c:start --item landed@fs_m40c:start \
    --item diode_drive16@fs_m40c:start --item candidate@high_cold
python3 layout/hv/probes/shunt-repair/bench.py collect "$work/probes"/* \
    --output "$work/local-record"
python3 layout/hv/probes/shunt-repair/bench.py render "$work/fleet" --circuit repair
# Submit with a klt 0.10 client, the fleet runner's line:
klt sim "$work/fleet/request.json" --backend batch --wait-for-capacity 600 \
    --max-concurrent-jobs 4 -o "$work/fleet/run"
python3 layout/hv/probes/shunt-repair/bench.py collect-fleet "$work/fleet/run" \
    --circuit repair --output "$work/repair-record"
python3 layout/hv/probes/shunt-repair/bench.py check
```

`collect` verifies the selected local probes and `collect-fleet` verifies the new four-case record before publishing it. The final `check` requires all 57 committed probes and both four-case fleet archives in `results-candidate/` and `results/`. It verifies the GDS and extraction hashes, regenerates each deck and circuit, matches the log's title to its circuit hash and timeline, and requires the final simulated time and every requested measurement; a fleet log is also bound to its deck, its include and its engine.
