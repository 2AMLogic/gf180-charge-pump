# The stage-1 shunt repair candidate: `knee`, generated and laid out

> **Which macro.** “Landed”, “committed” and “this macro” on this page mean the macro before the stage-1 repair (GDS `38102cdc…`), now frozen in [`../../probes/former-macro`](../../probes/former-macro/README.md). The macro in `layout/hv/` since 2026-12-23 is the `repair` circuit (GDS `9d74d6ae…`).

**`knee` was the circuit to start with, and the stress check it was staged for does not pass.** It clears the fast-hot hold: on its own 495 foundry device cards it holds **8.15983–8.36486 V** at 250 µA over the whole 10–20 µs at `ff`, 125 °C and 3.63 V, against 7.88003–8.14679 V on the landed circuit beside it.

Foundry LVS matches 495 devices, 57 nets and five pins, and supply ERC passes. The candidate and landed composed dies both fail the quarter-slot precheck (exit 1) with six disclosed KLayout DRC errors each. The unfilled candidate die has 120 density errors and the landed die has 122.

The candidate holds the tap 0.12 V higher at every corner where the shunt regulates, and the stage-1 flying plates ride on the tap, against the 6.0 V class of their switches. On the schematic netlist `xdut.xn1.xm` gate-to-body and `xdut.xn2.xm` drain-to-body reach **6.00249 V** at `high_hot` in all four load transients, eight reverse exceedances where the committed netlist has none; on the device cards the same plates peak at 5.99395 V there, and with the 24 µs load deck they reach **6.12360 V** at `fs`, −40 °C, 4 reverse exceedances, where the landed circuit leaves 44 mV. A topology that meets the output by exceeding a rating is a failing result, so the circuit is not adopted as it stands and the EE choice stays open. Nothing here is landed: `design/charge_pump_hv.spice`, `layout/hv/charge_pump_hv.gds` and every record bound to them are unchanged. [Repair patch](repair.patch) · [Candidate netlist](charge_pump_hv.spice) · [GDS](charge_pump_hv.gds) · [Record](record.json) · [Verification](verification.json) · [EE choice](../../../../design/topology-selection-hv.md#stage-1-shunt-repair-the-ee-choice-issue-271)

Issue #271.

## The choice, as measured

`knee` is the circuit the shunt-knee probe measured clear of the floor at the missing corner: a diode-connected `nfet_06v0` of the clamp finger's own geometry under each of the 40 stage-1 clamp fingers, and the tap's divider at 36:10 squares, so the shunt holds the tap at 4.6 × `ref` instead of 4.5 ×.

- **The cause it addresses.** At `ff`, 125 °C and 3.63 V the clamp's gate rests at 0.49 V, where that corner's threshold turns 1.2 mm of NMOS on: the clamp draws 1.26 mA while the tap sits 0.2 V under its regulation level, 2.9 times what the upper stages receive. The shunt loads the node it is meant to hold.
- **The diodes alone miss by 5.8 mV.** With the 35:10 divider the same diodes hold 7.99416–8.20986 V at the missing corner on the landed device cards and routed capacitance; the settled window clears the floor and the load edge does not.
- **With the divider moved, the hold clears.** The probe read 8.09583–8.32294 V there on the landed device cards and routed capacitance; this macro's own device cards read 8.15983–8.36486 V beside 7.88003–8.14679 V on the landed circuit.
- **And the tap's margin goes.** The 20 schematic load cases count 8 reverse exceedances against 0 on the committed netlist, all on the stage-1 switches at `high_hot`, where their terminals reach 6.00249 V against the 6.0 V class and 5.87893 V on the committed netlist. The 6 V MOS peak rises by 123.6 mV and the MIM plate and 10 V gate peaks by 180.7 mV. On the device cards, with the 24 µs load deck, the plates reach **6.12360 V** at `fs`, −40 °C, 124 mV over the class and 4 reverse exceedances, where the landed circuit leaves 44 mV. They sit 6 mV under the class at `high_hot` and 23 mV under it at `ff`, 125 °C.
- **The open-clamp control crosses too.** With the output shunt removed at `high_cold` the candidate's stage-1 switches reach 6.05577 V, two more reverse exceedances, and its unregulated output 8.90614 V against 8.46726 V on the committed netlist.
- **At `low_line` the repair moves nothing.** The tap is below its regulation level at that corner on every circuit screened, so the divider change does not reach it. The landed macro's measured 24 µs failure there, 7.96753 V with routed capacitance, is a separate loss and stays disclosed.

The repair therefore has to buy its fast-hot margin somewhere other than the tap's level, or buy less of it: a finer divider step than one whole square, or the diodes with the 35:10 divider and added drive. Neither is measured. This directory is the evidence the next circuit is measured against.

## The macro

| Figure | Landed macro | Candidate |
| --- | ---: | ---: |
| Netlist SHA-256 | `b1df6722412c…` | `d48587ab7d7f…` |
| GDS SHA-256 | `38102cdc8b93…` | `1e62cecd8f3c…` |
| Foundry devices | 455 | 495 |
| `nfet_06v0` fingers | 48 | 88 |
| Nets | 56 | 57 |
| Outline (µm) | 831.31 × 1014.03 | 831.31 × 1016.01 |
| Outline area (mm²) | 0.842973 | 0.844619 |
| Open functional area | 53.38 % | 52.90 % |
| Tap divider (squares) | 35:10 | 36:10 |

The layout generator needed no change: it reads the netlist, draws the diode-connected copy of the clamp as a second 40-finger device and routes each gate to its drain. The 40 fingers add 0.001646 mm² to the outline, 1.98 µm in height, and the sixteen `vout` deep wells move up by the same amount. That shift is the only change the supply ERC's spec takes; the composer's stream pin and the quarter-slot compose record's placement are the other two files the [patch](repair.patch) touches beside the netlist generator.

## Physical checks

| Check | Landed macro | Candidate |
| --- | --- | --- |
| Foundry LVS | 455 devices, 56 nets, 5 pins match | 495 devices, 57 nets, 5 pins match |
| Foundry DRC, published deck | 6 markers: 3 `DF.13_MV`, 3 `MDN.17` | 6 markers: 3 `DF.13_MV`, 3 `MDN.17` |
| klt DRC | 0 violations | 0 violations |
| klt LVS | match | match |
| 10 V junction geometry | match | match |
| Control: VOUT pad via removed | foundry mismatch, klt mismatch | foundry mismatch, klt mismatch |
| Supply ERC | clean, 0 findings | clean, 0 findings |
| Quarter-slot precheck, composed die | Failed (exit 1), 6 KLayout DRC, 0 antenna, 0 zero-area, 1008 Magic DRC, 122 density markers | Failed (exit 1), 6 KLayout DRC, 0 antenna, 0 zero-area, 1008 Magic DRC, 120 density markers |
| Quarter-slot precheck, frame-only control | 62 density markers, 0 KLayout DRC | 62 density markers, 0 KLayout DRC |

The checks ran with the tools and pins of the landed record: the same shuttle image and PDK, the same klt commits for the project DRC and LVS, klt 0.9.2 for the ERC and precheck 1.8.2. The six DRC markers are the disclosed ones inside `PFET_10V0_ASYM_PAIR_W40_L0P6`; the Magic DRC warnings and the density markers of the unfilled frame are the open items of the landed record and are unchanged in kind. The composed die places the candidate at dy = 757 µm instead of 758 µm, with 0 XOR differences over 29 layers and no frame overlap. [Precheck record](precheck/results.json) · [Markers](precheck/markers.tsv) · [ERC report](erc/report.json)

## Nominal output on the foundry device cards

Two 24 µs transients at 3.30 V, typical process and 25 °C on the candidate's 495 device cards with the schematic's five wiring and plate estimates and ideal conductors, as the landed record's device-extracted runs. [Netlist](extracted.spice) · [Measurements](electrical.json)

| Load | Circuit | Whole hold, 10–20 µs | Settled, 18–20 µs | Release peak | Maximum including start-up | Worst forward junction |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| 250 µA | landed | 8.23948–8.43407 V | 8.27855–8.42104 V | 8.46375 V | 8.63521 V | 0.91184 V on `xdut.xn2.xm` |
| 250 µA | candidate | 8.24177–8.43523 V | 8.27986–8.42217 V | 8.46295 V | 8.63456 V | 0.91184 V on `xdut.xn2.xm` |
| 10 µA | landed | 8.27890–8.42349 V | 8.28039–8.42293 V | 8.42461 V | 8.63521 V | 0.91184 V on `xdut.xn2.xm` |
| 10 µA | candidate | 8.27996–8.42440 V | 8.28139–8.42379 V | 8.42530 V | 8.63456 V | 0.91184 V on `xdut.xn2.xm` |

At the sizing load the repair moves the nominal output by +2.29 to +1.16 mV. The forward body-junction excursion is the disclosed one and is unchanged.

## The nine corners, paired with the landed circuit

The routed bench's 24 µs load deck ran on the batch fleet at the five sentinels and the four added 3.63 V corners, twice: on the candidate's 495 device cards and on the landed macro's 455, each with the schematic's five wiring and plate estimates and ideal conductors. No routed capacitance is in either circuit, so the pair shows what the repair moves and not what the routed extraction costs: the landed macro reads lower still with its routed capacitance, 7.96753–8.40744 V at `low_line`. No routed 24 µs figure exists for the landed macro at `ff`, 125 °C: the 7.81855–8.06907 V in the layout README is the earlier eight-unit bypass study (GDS `b5079f7f…`), not the landed extraction. The hold is 10–20 µs at 250 µA with the 1 ns load edge inside. [Candidate record](corners/measurements.json) · [Landed control](control/measurements.json) · [Bench](bench.py)

| Corner | Landed hold (V) | Candidate hold (V) | Candidate settled (V) | Candidate maximum anywhere (V) |
| --- | ---: | ---: | ---: | ---: |
| `nominal` | 8.23958–8.43416 | 8.24178–8.43521 | 8.27986–8.42217 | 8.63430 |
| `low_line` | 8.06411–8.49007 | 8.06547–8.49395 | 8.06548–8.23068 | 8.51831 |
| `release` | 8.33611–8.53705 | 8.33612–8.53708 | 8.38774–8.52373 | 8.69693 |
| `high_cold` | 8.01543–8.20220 | 8.01802–8.20615 | 8.04425–8.19498 | 8.50213 |
| `high_hot` | 8.23403–8.43313 | 8.25899–8.44734 | 8.30435–8.43641 | 8.62049 |
| `ff`, 25 °C | 8.12284–8.31182 | 8.13279–8.32505 | 8.16345–8.31447 | 8.51552 |
| `ff`, 125 °C | 7.88003–8.14679 | 8.15983–8.36486 | 8.16679–8.31979 | 8.43231 |
| `fs`, −40 °C | 8.08538–8.28828 | 8.09305–8.29859 | 8.12771–8.28304 | 8.59670 |
| `sf`, −40 °C | 8.16415–8.33700 | 8.16537–8.33927 | 8.19621–8.32796 | 8.74293 |

| Corner | Landed stage-1 plate peak (V) | Candidate stage-1 plate peak (V) | Landed tap peak (V) | Candidate tap peak (V) | Candidate reverse exceedances |
| --- | ---: | ---: | ---: | ---: | ---: |
| `nominal` | 5.81180 | 5.82070 | 5.51509 | 5.53372 | 0 |
| `low_line` | 5.57631 | 5.57804 | 5.35460 | 5.35632 | 0 |
| `release` | 5.61617 | 5.61623 | 5.38593 | 5.38608 | 0 |
| `high_cold` | 5.81453 | 5.93698 | 5.38006 | 5.61208 | 0 |
| `high_hot` | 5.87239 | 5.99395 | 5.53635 | 5.71310 | 0 |
| `ff`, 25 °C | 5.82832 | 5.97540 | 5.38456 | 5.64972 | 0 |
| `ff`, 125 °C | 5.73208 | 5.97671 | 5.24874 | 5.65579 | 0 |
| `fs`, −40 °C | 5.95579 | 6.12360 | 5.43476 | 5.75599 | 4 |
| `sf`, −40 °C | 5.80149 | 5.95754 | 5.44730 | 5.66588 | 0 |

The stage-1 plates are the gate of one stage-1 switch and the drain of the other, 6.0 V class nodes; the tap is the clamp's drain and the stage-1 reservoir. On this deck the candidate crosses the class at `fs`, −40 °C and sits closest elsewhere at `high_hot`, 6 mV under it where the landed circuit leaves 128 mV. The schematic sweep below is where the `high_hot` crossing shows.

| Circuit | Corners holding 8.0–9.0 V over the whole hold | Reverse exceedances, nine cases | Forward exceedances, nine cases | Worst forward junction |
| --- | ---: | ---: | ---: | --- |
| landed | 8 of 9 | 0 | 824 | 0.99042 V on `xdut.xm258` |
| candidate | 9 of 9 | 4 | 824 | 0.99042 V on `xdut.xm298` |

## The 42-case schematic sweep of the candidate netlist

The sentinel matrix of `sim/hv-variant/compare.py` on the candidate netlist `d48587ab7d7f…`, 42 cases as a `klt sim` deck list on the batch fleet in ngspice 47, collected beside the committed record without replacing it. This is the sweep a landed repair has to pass, and this one does not: its 6 V MOS peak is over the class and it counts reverse exceedances. [Record](schematic/hv-variant.json)

| Summary of the 20 schematic load cases | Landed netlist | Candidate netlist |
| --- | ---: | ---: |
| `hold_min_v` | 8.01188 | 8.01539 |
| `hold_max_v` | 8.54317 | 8.54320 |
| `loaded_min_v` | 8.01650 | 8.01771 |
| `loaded_max_v` | 8.53125 | 8.53132 |
| `zero_load_max_v` | 8.54092 | 8.54068 |
| `release_peak_v` | 8.69110 | 8.69215 |
| `all_max_v` | 8.69393 | 8.69458 |
| `ripple_max_v` | 0.19998 | 0.19995 |
| `six_v_max_v` | 5.87893 | 6.00249 |
| `max_mim_plate_v` | 5.54624 | 5.72690 |
| `ten_v_gate_max_v` | 5.54624 | 5.72690 |
| `ten_v_drain_max_v` | 8.69393 | 8.69458 |
| `thin_oxide_max_v` | 3.19619 | 3.19619 |
| `forward_junction_max_v` | 0.99521 | 0.99520 |
| `reverse_exceedances` | 0 | 8 |
| `forward_exceedances` | 1744 | 1744 |
| `sizing_band_pass_sentinels` | 5 | 5 |

| Sentinel | Landed hold at 250 µA (V) | Candidate hold at 250 µA (V) |
| --- | ---: | ---: |
| `nominal` | 8.23497–8.44177 | 8.23745–8.44399 |
| `low_line` | 8.01643–8.46632 | 8.01769–8.46845 |
| `release` | 8.32894–8.54317 | 8.32923–8.54320 |
| `high_cold` | 8.01188–8.20946 | 8.01539–8.21334 |
| `high_hot` | 8.21496–8.44045 | 8.25551–8.45520 |

Across all 42 cases the candidate has 14 reverse exceedances and the landed netlist has none. They all occur on the two stage-1 plates, `xdut.xn1.xm` gate-to-body and `xdut.xn2.xm` drain-to-body. Each crosses 6.0 V in four `high_hot` load transients (6.00249 V), high-hot EN-low (6.00249 V), high-hot disable (6.00243 V) and the high-cold open-clamp control (6.05577 V). The five sentinels still hold 8.0–9.0 V at 250 µA, and both circuits have 1,744 forward body-junction exceedances in the 20 load cases and 2,832 in all 42 cases. [Per-case record](schematic/hv-variant.json)

## What this record does not show

- **No routed capacitance was extracted for the candidate.** The nine-corner screen carries the schematic's five wiring and plate estimates. On the landed macro (GDS `38102cdc…`) the routed capacitance lowers the 24 µs hold minimum, against its own device cards, by 96.6 mV at `low_line` (8.06411 to 7.96753 V), 75.8 mV at `high_hot`, and 6.4 mV at `release`. It raises the minimum by 0.74 mV at `nominal` and 1.90 mV at `high_cold` (`control/` against `../../probes/routed-corners/`). The 30.6 mV in the layout README is a different comparison, between two routed macros. The schematic sweep is complete, and it is the one that fails.
- **No other repair circuit is measured.** The diodes with a divider step finer than one square, and the diodes with the 35:10 divider and added drive, have no netlist, layout or measurement.
- **The candidate is not landed.** The committed netlist, macro, 42-case record and every probe bound to them still describe the macro with the original shunt, and their figures are the ones the spec quotes.
- **One load and one deck on the device cards.** The 0.1, 0.5 and 1.0 mA points of HV5 and the charged-shutdown case did not run there; the 42-case sweep carries them for the schematic netlist.

## Reuse

Start at the repository root at `e43dc4d`, the last revision whose `design/` and `layout/hv/` carry the macro this experiment patches and compares against. Use the pinned generation, DRC, LVS and ERC tools for each step, the shuttle Docker image, and the batch fleet for the simulations. [Layout tool versions and setup](../../README.md#reproduce)

Create two scratch checkouts at that revision. Apply the patch only in the candidate checkout. The comparison checkout supplies the landed macro and its extraction. The patch also returns `compose_die.py` and the compose record to the composer without the whole-chip fill and pad hookup of #258, because the candidate's precheck record predates them.

```sh
set -e
run=$(mktemp -d)
experiment=layout/hv/experiments/shunt-knee
git worktree add --detach "$run/candidate" e43dc4d
git worktree add --detach "$run/comparison" e43dc4d
cd "$run/candidate"
git apply "$experiment/repair.patch"
python3 design/generate_netlist.py --hv
python3 layout/hv/generate.py
```

For this candidate, `verify.py` writes its receipt and exits 1 on the six disclosed foundry DRC markers. Compare the fresh receipt to the archived candidate receipt before using the extraction. Write the composed die directly to the file the precheck opens and verify its SHA-256 against the archived precheck input.

```sh
verify_status=0
python3 layout/hv/verify.py --work "$run/verify" --lvs-klt /tmp/gf180-hv-lvs/bin/klt || verify_status=$?
test "$verify_status" -eq 1
cmp layout/hv/verification.json "$experiment/verification.json"
python3 layout/hv/erc/run_erc.py
python3 layout/hv/simulate_extracted.py "$run/verify"
die=layout/hv/precheck/charge_pump_hv_quarter.oas
uv run --no-project --script layout/hv/precheck/compose_die.py layout/hv/precheck/frame_only.oas "$die"
digest=$(jq -er '.runs["charge_pump_hv_quarter.oas"].input_sha256' "$experiment/precheck/results.json")
printf '%s  %s\n' "$digest" "$die" | sha256sum -c -
python3 layout/hv/precheck/run_precheck.py --work "$run/precheck" --write
```

Render and collect the 42 schematic cases while the candidate netlist is in place. The collector writes to `sim/hv-variant/records/` in this scratch checkout.

```sh
python3 sim/hv-variant/compare.py render "$run/schematic"
klt sim "$run/schematic/request.json" --backend batch --wait-for-capacity 600 --max-units-per-job 4 \
    -o "$run/schematic/run" --report-out "$run/schematic/run/report.json"
python3 sim/hv-variant/compare.py collect "$run/schematic/run"
```

Stage the regenerated candidate inputs where the nine-corner bench reads them, under the experiment directory of the comparison checkout. Switch to that checkout so `--circuit landed` uses the original 455-device extraction in `layout/hv/`. Each collection replays the new logs before publishing them to its own fresh output directory.

```sh
cp layout/hv/charge_pump_hv.gds layout/hv/extracted.spice layout/hv/record.json \
    layout/hv/verification.json layout/hv/electrical.json "$run/comparison/$experiment/"
cd "$run/comparison"
for circuit in candidate landed; do
    batch="$run/$circuit-batch"
    python3 "$experiment/bench.py" render "$batch" --circuit "$circuit"
    klt sim "$batch/request.json" --backend batch --wait-for-capacity 600 \
        -o "$batch/run" --report-out "$batch/run/report.json"
    python3 "$experiment/bench.py" collect "$batch/run" --circuit "$circuit" --output "$run/$circuit-results"
done
```

To replay the two archived nine-corner records directly, run `python3 layout/hv/experiments/shunt-knee/bench.py check` from the unmodified checkout.
