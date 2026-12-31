# HV6 tracked-well experiment

In the December 16 pump, the first-stage flying drains fell below the VSS-tied NMOS bodies just after enable. The PMOS flying drains could also rise above their tap-tied wells during pumping. The north-port stage-one repair still reached 1.00287 V against the 0.30 V forward limit. [Original routed probes](../../probes/former-macro/README.md) · [North-port measurements](../shunt-repair/corners/measurements.json)

This candidate precharges the first-stage flying drains before enabling the clock drivers and gives each stage a separate PMOS well rail. MIM capacitors couple the first two wells to their taps. Resistor dividers bias them toward the next tap. A pair of cross-coupled 10 V PMOS banks rectifies the last two flying plates onto the output-stage well. A filtered enable controls the clock-driver supply. Separate precharge paths bring the wells and taps up before hard clock edges and let them discharge at different rates. The bypass, oscillator, reference and output feedback use the stage-one repair as their starting point. The layout has five boundary ports and uses the GF180 MOS, poly, MIM and bandgap PNP devices. [Circuit](charge_pump_hv.spice) · [Change from the stage-one circuit](repair.patch)

## Measurements

The candidate uses schematic `787b857a7161…` and GDS `070b7dcc2dc5…`. The local runs used ngspice 47. The 2.7 µs high-cold diagnostics exercise the corner with the largest December 16 schematic forward bias with earlier load engagement and release. A reported full-load hold covers 10–20 µs. Each shutdown follows the enable edge through 151.002 µs. The charged-shutdown criterion requires at least 8.0 V at disable.

| Model and case | VOUT at disable or hold range (V) | Peak VOUT (V) | Peak forward (V) | Instance and pair | Forward / other exceedances |
|---|---:|---:|---:|---|---:|
| [Schematic, 250 µA nominal](results/schematic-load/measurements.json) | 8.38415–8.62978 | 8.64163 | 0.23182 | `xdut.xp10.xm`, `sb_forward` | 0 / 0 |
| [Schematic, nominal shutdown](results/schematic-shutdown/measurements.json) | 8.50647 | 8.59382 | 0.23179 | `xdut.xp10.xm`, `sb_forward` | 0 / 0 |
| [Schematic, high-cold startup](results/schematic-cold-startup/measurements.json) | 8.17973–8.40096 | 8.40681 | 0.24579 | `xdut.xp10.xm`, `sb_forward` | 0 / 0 |
| [Routed capacitance, 250 µA nominal](results/routed-load/measurements.json) | 8.32896–8.54521 | 8.58991 | 0.21521 | `xdut.xm221`, `db_forward` | 0 / 0 |
| [Routed capacitance, nominal shutdown](results/routed-shutdown/measurements.json) | 8.38533 | 8.42676 | 0.24499 | `xdut.xm261`, `db_forward` | 0 / 0 |
| [Routed capacitance, high-cold startup](results/routed-cold-startup/measurements.json) | 8.13071–8.33156 | 8.34160 | 0.19628 | `xdut.xm221`, `sb_forward` | 0 / 0 |
| [Routed resistance, nominal shutdown](results/resistance-shutdown/measurements.json) | 7.48734 | 7.55293 | 0.21340 | `xdut.xwire331`, `sb_forward` | 0 / 0 |
| [Routed resistance, high-cold startup](results/resistance-cold-startup/measurements.json) | 7.84082–8.06902 | 8.08359 | 0.23471 | `xdut.xwire331`, `sb_forward` | 0 / 48 |

The schematic screen covers 199 MOS calls, 33 MIM calls and 10 PNPs. The routed capacitance screen covers 525 physical MOS instances, 189 MIM plates and 10 PNPs. Each record includes gate, drain, source, body and well extrema by device family, MIM plate stress and both PNP polarities. It uses 649 routed capacitances, 25.2163 pF to ground and 5.6033 pF of coupling. The schematic and routed-capacitance nominal shutdowns meet the 0.1 V discharge criterion, with last crossings 7.35633 µs after disable on the schematic and 7.71205 µs on the routed model.

Both LVS engines match 772 devices, 69 nets and five ports. Opening the VOUT via makes both comparisons fail. The native DRC markers match the six original west-port PCell polygons. Project DRC and supply ERC report zero findings. The ERC controls cover 82 well regions including two on `well1`, 16 on `well2` and 24 on `well3`. The 958.22 × 1249.93 µm outline occupies 1.197708 mm² of the 1052 × 1647 µm standalone core. [Layout inventory](layout/record.json) · [Macro exports](layout/macro/views.json)

With EN low and VIN ramped from zero in 100 ns at nominal, VOUT peaks at 0.027037 V on the schematic and 0.027531 V on the routed model during the ratified 0.5–10 µs window. The respective peaks over the entire startup are 0.62295 V and 0.64547 V. The other four HV8 sentinels, HV4 across five sentinels and the other eight HV7 ripple corners remain open. The reference bypass still contains eight units against the 64-unit D2 design target. [Schematic cold start](results/schematic-powerup/measurements.json) · [Routed cold start](results/routed-powerup/measurements.json)

The submitting host lacked the `batch-runner-submit` AWS profile. All 50 schematic units errored during input upload. The 36 loaded cases, nine zero-load cases and five charged shutdowns per model remain outstanding on the fleet. The December 16 HV6 disposition remains **FAIL**. A forward-junction pass requires zero exceedances across the complete grid. Full HV6 qualification also requires zero exceedances in the other stress classes, usable physical wire resistance and confirmed device ratings. [Ratified HV rows](../../../../spec/hv-variant.md) [Exact attempted decks and failed runner report](results/fleet-submit/attempt.json)

On the full 24 µs nominal run, the settled 250 µA load line and ripple use the existing pre-release window. The PGOOD column gives VOUT when PGOOD first crossed 1.5 V.

| Model | Settled VOUT (V) | Ripple (mV peak-to-peak) | PGOOD threshold (V) |
|---|---:|---:|---:|
| Schematic | 8.38431–8.53300 | 148.69 | 8.10148 |
| Routed capacitance | 8.32907–8.45156 | 122.50 | 8.20151 |

## Replay

The patch base is the HV output of `design/generate_netlist.py --hv` at `c5b3290`, SHA-256 `9673ae94b829d55f087b28a5150f007d75ec7d468575f89c08f1e19685d77c36`. The archived base keeps this reconstruction independent of later revisions.

Run from the repository root. Replay regenerates the ngspice decks and terminal-pair inventory, verifies the raw log against the requested circuit and deck, checks the end time and every required measurement, and scores both junction polarities with the existing class bounds. The layout checks bind the physical stream, both extracted circuits and the macro views to the corresponding evidence.

```sh
exp=layout/hv/experiments/well-tracking
python3 "$exp/replay.py"
patch --batch --fuzz=0 -s -o /tmp/hv6-rebuilt.spice \
    layout/hv/probes/shunt-repair/repair.spice "$exp/repair.patch"
cmp /tmp/hv6-rebuilt.spice "$exp/charge_pump_hv.spice"
```

Run `"$GEN_PY" "$exp/replay.py" --rebuild-extractions` with the generator environment to rebuild both simulation circuits from the archived LVS databases, device cards and PEX output and compare their bytes.

## Physical reproduction

Use the layout generator, project DRC, project LVS and ERC environments pinned in the [HV layout procedure](../../README.md#reproduce). The generation PDK is open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`. The native rule files come from the [pinned shuttle image](../../shuttle_pin.py), open_pdks `90e033ba34bd5ee3091c8ea0d61c04c5f038fd74`. The recorded native comparisons ran the stock decks with host KLayout 0.30.13. The DRC scope is the macro block, with density, antenna and cup excluded. The VOUT-open comparison removes its pad via. The ERC controls open VDD and exercise correct, incorrect and disconnected taps on the internal rails. [Foundry checks](layout/foundry.json) · [ERC anchor checks](layout/erc-anchors.json)

Use an empty working directory. Set `GEN_PY` to the generator's Python, `LVS_KLT` to klayout-tools `57e1fcf7be4a4252944f7ce7554072b501dbd42b`, `DRC_KLT` to `a0916f72aede7e6116ba9b36562d11237ef339af`, and `ERC_PY` to the signoff environment with its own `klt` first on PATH. Set `GRAPH_KLT` to `ba23f15a19febcd9426ef201257166fda15b62d2` with KLayout 0.30.14. `SHUTTLE_TECH` is the absolute shuttle `gf180mcuD/libs.tech/klayout/tech` directory.

```sh
exp="$(realpath layout/hv/experiments/well-tracking)"
src="$exp/charge_pump_hv.spice"
mkdir -p sim/hv-variant/_build
work="$(mktemp -d "$PWD/sim/hv-variant/_build/hv6-repro.XXXXXXXX")"
"$GEN_PY" "$exp/physical.py" layout "$src" "$work" --pdk "$PDK_ROOT/gf180mcuD"
"$GEN_PY" "$exp/physical.py" foundry "$src" "$work" --tech "$SHUTTLE_TECH"
(
    cd "$work" || exit
    "$DRC_KLT" drc charge_pump_hv.gds --deck gf180mcu --format json -o project-drc.json
    "$LVS_KLT" lvs lvs.json --format json -o project-lvs.json
    jq '.layout.file = "vout-open.gds"' lvs.json > vout-open-lvs.json
    "$LVS_KLT" lvs vout-open-lvs.json --format json -o project-vout-open.json || test "$?" -eq 3
    "$LVS_KLT" extract charge_pump_hv.gds --deck gf180mcu --top-cell-pins \
        --parasitics --critical-net-all --critical-net-pattern '\$*' --distributed-rc \
        --substrate-tie-ohms 1e-3 --deck-option metal_top=11K -o devices.spice --format json > extract.json
    "$GRAPH_KLT" lvs lvs.json --format json -o graph-lvs.json
    "$GRAPH_KLT" extract charge_pump_hv.gds --deck gf180mcu --top-cell-pins \
        --deck-option metal_top=11K -o graph-devices.spice --format json > graph-devices.json
    "$GRAPH_KLT" pex charge_pump_hv.gds --extract-only --deck gf180mcu --top-cell-pins \
        --critical-net-all --critical-net-pattern '\$*' --resistance-graph --resistance-network \
        --substrate-tie-ohms 1e-3 --deck-option metal_top=11K --outdir network --format json > pex.json || test "$?" -eq 4
)
"$GEN_PY" "$exp/physical.py" capacitance "$src" "$work"
"$GEN_PY" "$exp/network.py" "$src" "$work"
"$ERC_PY" "$exp/supply.py" "$work"
"$GEN_PY" "$exp/physical.py" export "$src" "$work"
```

The PEX extract-only command returns 4 for an unchecked comparison. The adapter independently requires matching project and foundry LVS, compares every device's terminals to the flattened schematic, retains the native PDK device geometries and verifies that every segmented device terminal reaches its own net through the written resistors. The capacitance model groups routing capacitance by the LVS net names and uses ideal conductors. The resistance model preserves the individual terminal nodes. [Capacitance extraction](layout/capacitance.json) · [Per-net resistance coverage](layout/resistance.json)

## Wire-resistance coverage

The standard extraction emitted 3,050 positive wire resistors for 2,652 physical device terminals. Of 69 nets, 27 use a reduced multi-terminal geometry network and four use a two-terminal geometry result. The other 38 exceeded the extraction mesh limit and use the tool's series-resistance star. These fallbacks include all six flying plates, both clocks, VDD, VSS, VR, VOUT, both intermediate taps and all three tracking wells. The solver reported 2,831, 3,305 and 4,967 graph terminals on `well1`, `well2` and `well3`, respectively, against its default maximum of 64 per net. The archived receipt names each net, mesh limit and reason. [Per-net coverage and resistance ranges](layout/resistance.json)

All 2,497 device terminals on fallback nets connect through positive resistance to their respective hubs. No two device terminals share an ideal node on any net. On 27 geometry-reduced nets, one device terminal is the hub. Each fallback star uses a whole-net series estimate to approximate the drop between terminals. The local drops on the flying plates, supplies and tracking wells remain unqualified.

A second extraction raised the per-net limits to 256 graph terminals, 30,000 nodes and 120,000 edges, with 8,192 mesh cells per polygon. It was stopped after 84 minutes, before it emitted a network or coverage report. [Expanded-mesh command and elapsed time](layout/expanded-attempt.json)

The 2.7 µs high-cold run on the standard network had zero forward exceedances. The worst forward bias was 0.23471 V at the source/body of the final-stage PMOS `xdut.xwire331`. VDD-fed wells on 48 physical 3.3 V PMOS instances exceeded 3.63 V. Forty were regulator pass-device fingers, two were in its error amplifier and six were in the reference. The highest reached 3.630948 V at pass-device finger `xdut.xwire73`. The shortened 250 µA hold reached 7.84082–8.06902 V, and PGOOD crossed 1.5 V at VOUT = 7.85452 V. The five-port resistance model therefore fails the stress screen on this diagnostic. [Log, instances and signed extrema](results/resistance-cold-startup/measurements.json)

The full nominal wire-resistance shutdown had zero stress exceedances, with a forward peak of 0.21340 V. VOUT reached only 7.48734 V at disable, below the required 8.0 V initial charge. The last 0.1 V crossing was 7.62612 µs after disable. The 100–150 µs tail peaked at 0.41012 µV, with 586.18 µA drawn from the supply. This case fails the charged-shutdown criterion. [Shutdown log and measurements](results/resistance-shutdown/measurements.json)

The separate 24 µs nominal 250 µA wire-resistance run reached 18.2831 µs before its local time budget expired. Its log ends during the hold. The runner recorded no completed load, release or stress result for this case. [Incomplete run and input hashes](results/resistance-load/incomplete.json)

## Compatibility with the 64-unit reference bypass

The D2 circuit change in [PR #431 at f062a32](https://github.com/2AMLogic/gf180-charge-pump/blob/f062a322ac6882f5f4cef218ec55a7a4a53d3f0f/design/charge_pump_hv.spice) replaces the eight reference MIM units with 64. Applying that single substitution to the tracked-well candidate gives schematic `fdad31688063…` and GDS `cc16f5284692…`. Its 959.98 × 1463.23 µm outline fits the standalone core. Foundry and project LVS match 828 devices. Native DRC reports six disclosed PCell markers, project DRC is clean and supply ERC covers 82 wells. [Combined circuit](bypass64/charge_pump_hv.spice) · [Foundry checks](bypass64/layout/foundry.json) · [Routed capacitance](bypass64/layout/capacitance.json)

In the shortened high-cold startup the combined schematic peaked at 0.24541 V forward and the combined routed-capacitance model at 0.19370 V. Both had zero stress exceedances. The respective shortened 250 µA hold ranges were 8.16959–8.37783 V and 8.11230–8.28535 V. The 24 µs grid and physical wire-resistance qualification remain open on the combined circuit. [Schematic log and measurements](bypass64/results/schematic-cold-startup/measurements.json) · [Routed log and measurements](bypass64/results/routed-cold-startup/measurements.json)

## Fleet screen

All 50 schematic units were submitted and errored. The two layout requests were rendered locally. Their 100 deck hashes can be regenerated before submission. [Layout deck hashes](results/layout-decks.json)

Each circuit has 50 units. The 36 loaded transients use the 24 µs waveform, the 10–20 µs hold and the 1 ns load edges. Nine more use the same waveform at zero load. The five charged shutdowns record all terminal and well extrema from startup through 151.002 µs. Each case reports the measured peak forward bias with its instance, model and terminal pair, including passing peaks.

```sh
exp=layout/hv/experiments/well-tracking
src="$exp/charge_pump_hv.spice"
out=sim/hv-variant/_build/hv6-fleet/schematic
python3 "$exp/screen.py" render "$src" "$out"
klt sim "$out/request.json" --backend batch --wait-for-capacity 600 \
    -o "$out/run" --report-out "$out/run/report.json"
python3 "$exp/screen.py" collect "$src" "$out/results" "$out/run"
python3 "$exp/screen.py" check "$src" "$out/results"
```

For each layout model use a separate output directory, set `src` to `layout/capacitance.spice.gz` or `layout/resistance.spice.gz` under the experiment, and supply `--gds "$exp/layout/charge_pump_hv.gds"` when collecting and checking. For the segmented circuit, pass `--wire-model resistance --gds "$exp/layout/charge_pump_hv.gds"` at render, collect and check. Rendering assigns each resistance transient its own fleet job because the per-terminal vectors use several GB during a full transient. The model-file hashes are verified on the submitting host. Collection verifies the returned ngspice version, deck and circuit for each unit and requires a complete set of successful fleet units. A local development probe uses a named individual unit. [Screen implementation](screen.py)
