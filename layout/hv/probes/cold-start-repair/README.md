# EN-low clock-gating experiment

Issue #422 asks whether the HV pump can keep VOUT at or below 0.1 V when VIN rises with EN low. The 64-bypass-unit candidate holds both flying-capacitor clocks low by replacing the first inverter of each phase with a NOR. A 6 V NMOS and a 60-square poly pull-up to the driver rail (`vr`) invert EN. A 20-square resistor holds the sense NOR's intermediate node at that rail during disable. [Candidate schematic](design/charge_pump_hv.spice) · [Qualification criteria](https://github.com/2AMLogic/gf180-charge-pump/issues/422)

| Physical input | Released #425 macro | Clock-gated candidate |
| --- | --- | --- |
| GDS SHA-256 prefix | `7c2eb8b7` | `e7d52d4d` |
| Physical devices / nets / ports | 605 / 57 / 5 | 616 / 60 / 5 |
| Outline including ports | 869.28 × 1222.75 µm | 869.28 × 1250.75 µm |
| Routed capacitors, ideal conductors | 381 | 412 |

The candidate adds 28 µm of height. Its foundry and project LVS comparisons matched, both detected the disconnected-VOUT control, project DRC reported zero violations, and the pinned shuttle deck reported three `DF.13_MV` and three `MDN.17` markers. The ERC archive retains the paths used during acquisition on the candidate stream. The release macro, its loaded measurements and its HV9 outline are documented in the production layout directory. [Candidate build](record.json) · [Physical verification](verification.json) · [ERC](erc/report.json) · [Capacitance extraction](capacitance.source.json) · [Release macro](../../README.md#the-64-unit-reference-bypass)

## Unpowered start

At `high_cold` (fast MOS, MIM, resistor and BJT models, −40 °C, 3.63 V), EN low, zero load and `uic`, ngspice 47 measured a **5.474 mV** peak VOUT over 0.5–10 µs on the candidate. The release extraction reached **318.774 mV** under the same stimulus. Forward-junction exceedances fell from 95 to three. Foundry LVS identifies the three remaining source-to-body violations as the same oscillator devices on both streams. Each still exceeds the 0.30 V limit. [Candidate log and measurements](combined-high-cold-uic/measurements.json) · [Release log and measurements](baseline-high-cold-uic/measurements.json) · [LVS device names](device-names.json)

| Oscillator device | Release card | Peak (V) | Candidate card | Peak (V) |
| --- | --- | ---: | --- | ---: |
| `xosc_xpand1_xm_0` | XM119 | 0.36367 | XM122 | 0.36769 |
| `xosc_xring2_xp_xm_0` | XM117 | 0.35693 | XM123 | 0.36048 |
| `xosc_xpand2_xm_0` | XM116 | 0.36367 | XM124 | 0.36769 |

On the earlier eight-bypass-unit clock-gated stream (`0fc4aa60`), the same point reached 5.855 mV with zero screened exceedances. The 30-case archive predates the intermediate-node keeper and has its own three input hashes. [Eight-unit probe](high-cold-uic/measurements.json) · [Pre-keeper grid](pre-keeper/measurements.json)

## Active operation at nominal load

The two local ngspice 47 runs use the same 24 µs load stimulus at typical process, 25 °C and 3.30 V, with each stream’s own extracted devices and routed capacitance and with ideal conductors. The 250 µA load ramps on over 10–10.001 µs. Input current and efficiency use the settled 18–20 µs interval. Efficiency is the mean output voltage times 250 µA, divided by the mean power delivered at VIN. The release hold extrema reproduce its archived nominal fleet case. [Release diagnostic](active-nominal/baseline_extracted/measurements.json) · [Candidate diagnostic](active-nominal/extracted/measurements.json) · [Release fleet screen](../bypass64/results/measurements.json)

| At nominal, 250 µA | Released #425 macro | Clock-gated candidate |
| --- | ---: | ---: |
| 10–20 µs VOUT range (V) | 8.44806–8.64435 | 8.43720–8.65871 |
| Mean input current (mA) | 22.089 | 21.112 |
| Power efficiency (%) | 2.94 | 3.07 |
| Clock period (ns) | 6.6 | 7.2 |
| `clka` rise, 10–90% (ns) | 0.5 | 0.5 |
| `clkb` rise, 10–90% (ns) | 0.3 | 0.4 |
| `clka` falling to `clkb` rising, 50% (ns) | 0.2 | 0.1 |
| `clkb` falling to `clka` rising, 50% (ns) | -0.2 | -0.2 |
| Forward / reverse exceedances | 113 / 0 | 111 / 0 |
| Worst forward voltage (V), limit 0.30 V | 0.92690 | 0.93604 |

With EN high, the candidate’s pull-up drew **46.35 µA** through its driver-rail contact. Total input current fell by **0.977 mA** at this corner. The measured clock period increased from 6.6 to 7.2 ns. Both runs exceeded the 0.30 V forward-junction limit.

Clock timing uses one adjacent pair of handoffs after 18 µs, with thresholds referenced to the instantaneous driver rail. A positive gap means both clocks were below the 50% threshold between edges. A negative gap means both were above it. These edge differences use crossings printed to 0.1 ns and a transient maximum step of 0.2 ns. [Measurement definitions](active_load.py)

## Qualification still open in #422

Adoption needs the candidate's five-sentinel ramp and `uic` results on both schematic and extraction, five charged-disable holds at 100–150 µs after EN falls, nine loaded HV2/HV3 results, five zero-load HV4 entry times and per-instance HV6 differences. The December 16 HV8 failure remains the result of record. Any future change to a ratified row follows the repository's EE, market and operator review process. [HV8 history and conditions](../../../../spec/hv-variant.md) · [Ratification procedure](../../../../CLAUDE.md)

## Reproduce

Run these commands from the repository root. The first two check the schematic and regenerate the GDS, both LVS references, the LVS request and the geometry record. Use the pinned PCell environment for the layout check. [Layout toolchain](../../README.md#reproduce)

```sh
study=layout/hv/probes/cold-start-repair
python3 "$study/design/generate_netlist.py" --hv --check
python3 layout/hv/generate.py --netlist "$study/design/charge_pump_hv.spice" --out "$study" --check
python3 "$study/bench.py" check-probe
python3 "$study/bench.py" check-loaded
python3 "$study/bench.py" check-baseline-probe
python3 "$study/bench.py" check-prior-probe
python3 "$study/bench.py" check-prior-grid
python3 layout/hv/probes/bypass64/bench.py check
```

To repeat one nominal diagnostic, run `python3 "$study/bench.py" probe-loaded extracted NEW_DIRECTORY` with the pinned ngspice and PDK. Use `baseline_extracted` for the release control.

For qualification, render each request into a separate scratch directory and submit it from a configured batch host. The cold and routed collectors verify each staged deck, include and log before publishing the corresponding complete record. The schematic matrix writes beneath this experiment.

| Set | Render | Collect and replay after the run |
| --- | --- | --- |
| 40 cold starts, two circuits and their two extractions | `render DIR` | `collect RUN`, `check` |
| 33 routed transients, including nine matched load pairs and five matched disable pairs | `render-routed DIR` | `collect-routed RUN`, `check-routed` |
| 42 candidate schematic cases | `render-schematic DIR` | `collect-schematic RUN`, `check-schematic`, `schematic-disable-stress` |

Each command above is an argument to `python3 "$study/bench.py"`. For example, the cold-start request runs as follows.

```sh
scratch=$(mktemp -d)
python3 "$study/bench.py" render "$scratch/cold"
klt sim "$scratch/cold/request.json" --backend batch --wait-for-capacity 600 \
    -o "$scratch/cold/run" --report-out "$scratch/cold/run/report.json"
python3 "$study/bench.py" collect "$scratch/cold/run"
python3 "$study/bench.py" check
```
