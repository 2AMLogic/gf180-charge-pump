# hv-variant — A high-voltage charge-pump variant (Run 3 standalone demonstrator)

Status: RATIFIED

Issue: #147. Classification: **adds spec rows** (the variant's own HV1–HV9) and
changes none of the 5 V rows of
[`0001-target-spec.md`](https://github.com/2AMLogic/gf180-charge-pump/blob/97586f443446fa9032fce63cb588ce45c51ef927/spec/0001-target-spec.md)
(PR #6 head `97586f4`) or of `run3-demo-variant.md`; both the EE review and
the market review apply before operator ratification (CLAUDE.md, Ratification).
This record implements the 2026-12-05 operator ruling on #147 (following the
#211 ruling of 2026-12-04: targets may be ratified before the pump meets them,
with full qualification required before design signoff): the three-stage HV
pump is the Run 3 **standalone demonstrator** target, all limits stay in
the rows without relaxation, every measured miss is recorded as a **disclosed
FAIL**, and the antifuse C1 contract is recorded as a **later-run integration
target** rather than a Run 3 row. Design evidence:
[`design/topology-selection-hv.md`](../design/topology-selection-hv.md). Routed
macro and extracted-capacitance five-corner evidence:
[`layout/hv/README.md`](../layout/hv/README.md) ·
[`layout/hv/probes/routed-corners/results/measurements.json`](../layout/hv/probes/routed-corners/results/measurements.json).
The three-stage circuit uses eight flying plates per phase in stage one, ten per phase in stage two and 18 plates in each half of the output reservoir. The intermediate shunt uses a 35:10 divider. The output shunt of the circuit measured in §4 uses 60:10; the committed netlist uses 62:10 ([`0006`](0006-hv-output-divider.md), proposed). The eight-unit reference bypass landed in #273 brings the total to 151 MIM devices on the netlist these rows quote (149 on the eight-unit repaired netlist, §7; 205 on the committed netlist, whose 64-unit bypass landed for #425). Each 10 V finger has its own PDK subcircuit. The simulations use open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`. The first-order area estimate uses the model in `run3-demo-variant.md`; the routed macro outline of §7 is measured from the [frozen GDS](../layout/hv/probes/former-macro/charge_pump_hv.gds).

## Which macro

| Layout revision | GDS SHA-256 | Outline with five ports | Area | Routed evidence |
| --- | --- | --- | ---: | --- |
| [December 16 macro](../layout/hv/probes/former-macro/record.json) | `38102cdc…` | 831.31 × 1014.03 µm | 0.842973 mm² | §4 quotes this macro's [250 µA sentinel holds and stress results](../layout/hv/probes/routed-corners/results/measurements.json) alongside the schematic sweep on netlist `b1df6722412c…`. HV9 reports its outline. |
| [Stage-1 repair, north-edge `vout`](../layout/hv/probes/north-vout/record.json) | `9d74d6ae…` | 831.31 × 1034.25 µm | 0.859782 mm² | The [nine-corner holds and stress results](../layout/hv/experiments/shunt-repair/corners/measurements.json) in 0004 §8 use this extraction. |
| [West-edge `vout`, eight-unit bypass](../layout/hv/probes/bypass8-west-vout/record.json) | `f80a1a6a…` | 838.71 × 1034.25 µm | 0.867436 mm² | The [startup probes](../layout/hv/probes/screen-corners/west-vout/measurements.json) and the [250 µA hold at `low_line`](../layout/hv/probes/screen-corners/west-hold/measurements.json) use this extraction. The nine-corner loaded screen of 0004 §8 predates the port move. |
| [64-unit bypass before clock gating](../layout/hv/probes/bypass64/record.json) | `7c2eb8b7…` | 869.28 × 1222.75 µm | 1.062912 mm² | The [block DRC and LVS checks](../layout/hv/probes/bypass64/verification.json) and the [nine-corner loaded screen](../layout/hv/probes/bypass64/results/measurements.json) use this stream (#425). |
| [Eight-unit clock-gated candidate](../layout/hv/probes/cold-start-repair/high-cold-uic/record.json) | `0fc4aa60…` | 838.71 × 1037.45 µm | 0.870120 mm² | The [extracted high-cold probe](../layout/hv/probes/cold-start-repair/high-cold-uic/measurements.json) used this stream. |
| [Clock gating with 64 bypass units](../layout/hv/record.json) | `e7d52d4d…` | 869.28 × 1250.75 µm | 1.087252 mm² | [Block verification](../layout/hv/verification.json) and the [local high-cold probe](../layout/hv/probes/cold-start-repair/combined-high-cold-uic/measurements.json). Qualification at all five HV8 sentinels is pending. |

In §4, “landed” refers to the December 16 macro. After the stage-1 repair
(#271), the north-edge stream held **8.09258–8.75048 V** at 250 µA over nine corners with ideal conductors (HV2 passes), with a largest output of
9.05304 V (HV3 passes) and no reverse exceedance. The forward body junction still
fails (worst 1.00287 V), that macro's bypass is eight units against D2's 64, and its
stage-1 plates peak 76.7 mV under the 6.0 V class. The 64-unit macro (#425) keeps
at least 118.5 mV there, with ideal conductors.
[`0004` §8](0004-hv-stress-screen-corners.md#8-d3-the-output-rows-at-the-added-corners)
records these figures and the HV5 load points on that macro.

## 1. Run 3 scope

The 2026-12-05 operator ruling selected a second pump beside the 5 V design,
sharing its generator, bandgap, driver-rail LDO, error amplifier, oscillator
and clock drivers, as the Run 3 **standalone demonstrator** target:
**8.0–9.0 V at 0.25 mA** (HV2). The December 16 evidence baseline is GDS
`38102cdc` with schematic netlist `b1df6722412c`. The live
`design/charge_pump_hv.spice` and `layout/hv/charge_pump_hv.gds` carry the
later stage-1 repair and port move ([Which macro](#which-macro)). The
[2026-12-25 ruling](https://github.com/2AMLogic/gf180-charge-pump/issues/271#issuecomment-8069628541)
keeps Run 3 as certified in release A.5 and records that the repaired macro
needs a bay at least 1034.25 µm tall on the next die. This record makes no claim
about which stream was submitted; that belongs to the assembly record.
All device-stress and electrical limits remain in the rows without
waiver or relaxation; measured exceedances on schematic and routed-capacitance
simulations are explicitly recorded as **disclosed FAILs** in §4. The antifuse
C1 integration contract and pad-removal budget are recorded in §2 as a
**later-run integration target**, not a Run 3 row.

The Run 3 rows specify deterministic checks at the stated operating points.
**No HV1–HV9 or D1–D3 row is statistical.** The corner sweeps do not measure
the distribution of reference offset or divider mismatch. Both affect the
output shunt's balance (7 × `ref` on December 16, 7.2 × `ref` after #271).
At `high_cold` on December 16 the 250 µA hold clears the floor by 17.3 mV.
T1 item 6 remains open under [#58](https://github.com/2AMLogic/gf180-charge-pump/issues/58).

**PGOOD readiness is outside Run 3 scope.** The `pgood` port is for observation.
Assess HV2 from VOUT over the specified interval. The independent comparator
can assert below 8.0 V, so a high level alone cannot qualify the supply.
[0003](0003-pgood.md) covers the 5 V design.

## 2. Target source and later-run integration target

The original requirement (gf180-antifuse#637) had not landed when this pump was
sized. The figures in circulation disagreed: issue #147 quotes 10 V from
gf180-antifuse#599's plate-line-driven estimate; #599's body assumes
`V_bd = 8.0 V` and programs at 1.0–1.1 times that, 8.0–8.8 V. This record
**sizes to the 8 V figure with margin and parametrises the target**
(`HV['target_v']`, used to size the output divider at the nominal reference:
8.5 V for the circuit measured in §4, 8.7 V in the committed netlist under
[`0006`](0006-hv-output-divider.md), proposed): a changed figure is a re-run of the matrix, not a redesign, inside
8.0–9.0 V. The 10 V figure at line needs a fourth stage (design record, "What
must be redone if the target moves"). The Run 3 standalone demonstrator keeps
the output ceiling at 9.5 V (HV3); any later antifuse integration must check
its access-device rating against #637.

The load is 0.25 mA, a quarter of the demo's estimated 1 mA ballast current
("well under 1 mA", issue #147); the whole 0.1–1.0 mA load line is recorded.

### Later-run integration target (not a Run 3 row)

Per the 2026-12-05 operator ruling on #147, the antifuse C1 working contract
([gf180-antifuse#639](https://github.com/2AMLogic/gf180-antifuse/issues/639),
gf180-antifuse#637) is recorded here as the **later-run integration target**
and is **not** a Run 3 specification row:

- **Program voltage and load:** **9.50–9.70 V at ≤ 10 µA**, maximum transient
  **10.0 V**. The disputed **1.8 mA** switched load is a provisional
  ballast-only hard-short bound after breakdown. The light-load voltage
  applies before breakdown. At 1.0 mA the December 16 schematic already
  dips to 6.91195 V at `low_line` during the 10–20 µs hold. The 1.8 mA
  case remains unmeasured here. [C1 load ruling](https://github.com/2AMLogic/gf180-antifuse/issues/639#issuecomment-7354817335)
- **Area allocation:** **0.030 mm²** when the dedicated VPP pad is removed.
- **Disabled external-VPP backfeed:** **≤ 50 µA at 10 V** on a shared VPP pin.

At 3.30 V and 25 °C, the earlier open-shunt control on netlist `61f53006ee4c`
settled at **8.52901–8.68101 V at 10 µA**. The December 16 macro occupies
**0.842973 mm²** with five pads (**0.481899 mm²** first-order) and its
extracted circuit sinks **34.82 mA at 10 V** with EN low, sampled at 9.5 µs.
These measurements leave the later-run voltage, area and isolation targets
open. [Control and log](../design/topology-selection-hv.md) ·
[Backfeed measurements](../layout/hv/probes/external-vpp/results.json)

## 3. Topology and the `*_10v0_asym` justification

A three-stage cascade of cross-coupled doublers on one clock: the 5 V core
(6 V devices) feeding two all-PMOS stages on `pfet_10v0_asym` with their wells
on the stage output, a shunt on the intermediate node (a 5 V tap) and a
cascoded, 10 V-class shunt on the output. The upper stages are all-PMOS because
every 10 V device's gate is a 6 V-class oxide (14.0 / 15.7 nm) and an NMOS
switch above about 4.5 V needs a gate above that; the input-side PMOS takes its
gate from the previous stage's flying plate of the same phase. The design record
lists the three alternatives rejected on that bound.

**`nfet_10v0_asym` / `pfet_10v0_asym` are used** in the upper stages and the
output clamp because they are the only 10 V-class devices in the pinned PDK
(`smbb000149.ngspice`). A 6 V device cannot hold `v2` or VOUT.
The unmodified `nfet_10v0_asym` PCell has known native DRC findings. For Run 3,
the operator selected the corrected PCell under #210. The committed layout
uses the klayout-tools drain correction for both polarities. The published
shuttle deck still reports six separate markers in the asymmetric PFET pair.
[Drain correction](https://github.com/2AMLogic/klayout-tools/pull/8858) ·
[Layout, DRC and LVS evidence](../layout/hv/README.md)
No rating is assumed for
these devices: the PDK carries no numeric rating, so the drain bound (10.0 V)
and the gate bound (6.0 V, from the oxide) are **name-plates, unconfirmed**, and
§6 reports them as such.

HV6 compares instantaneous peaks directly with the class limits to expose
each crossing, including startup. A brief excursion counts in full. The screen
uses the unpadded limits to report the measured headroom separately from
the sizing reserve. D2 requires at least 100 mV of reserve on the stage-1
plates because coupling into the reference raises the clock rail during
startup. The 6 V, 10 V and MIM name-plates still need foundry confirmation
before design signoff.

## 4. Run 3 specification rows

Per the 2026-12-05 operator ruling on #147 (following #211: target rows may be
ratified before the circuit meets them, with full qualification required before
design signoff), every limit in HV1–HV9 stays intact with no relaxation and no
waiver. **HV2** is the Run 3 standalone demonstrator row (8.0–9.0 V at
0.25 mA). **HV6** retains both **forward body junction ≤ 0.30 V, zero
exceedances** and the **6.0 V** device limit (zero exceedances); measured
misses are recorded below. The [42-case schematic sweep](../layout/hv/probes/former-macro/hv-variant.json.gz)
uses netlist `b1df6722412c`. The [landed routed-capacitance record](../layout/hv/probes/routed-corners/results/measurements.json)
uses GDS `38102cdc` and the eight-unit reference bypass from #273. Both cover
the five sentinels (`nominal`, `low_line`, `release`, `high_cold`, `high_hot`).

The nine-corner screen adds `ff_25c`, `ff_125c`, `fs_m40c` and
`sf_m40c`, all at 3.63 V. [Decision record 0004](0004-hv-stress-screen-corners.md)
covers HV6 in D1 and the output rows in D3 (#271). The [four-corner study](../layout/hv/probes/screen-corners/results/measurements.json)
used the earlier routing (`b5079f7f`) at 250 µA, with the original capacitor
and with eight- and 64-unit bypass substitutions. The [December 21 measurements](../layout/hv/probes/routed-corners/added/measurements.json)
cover the full 24 µs deck at 250 µA on the landed routing at all four added
corners. The 0.1, 0.5 and 1.0 mA points required by HV5 and HV6 remain open on that GDS.
HV4 and HV8 retain the five sentinels.

| # | Parameter | Target | Load / corner | Basis |
|---|---|---|---|---|
| HV1 | Input range | 2.97–3.63 V (the 5 V S1 range) | — | Shared input and periphery with the 5 V design |
| HV2 | Output voltage band | **8.0–9.0 V** throughout the 10–20 µs loaded hold, including the 1 ns edge (**Run 3 standalone demonstrator**) | **0.25 mA**, nine corners | The five December 16 schematic sentinels pass. The December 16 routed 24 µs runs miss the floor at `low_line` and `ff_125c`. The other seven hold the band with ideal conductors. |
| HV3 | Output ceiling | **VOUT ≤ 9.5 V** anywhere in the transient, including zero load before breakdown | 0 A to 0.25 mA, nine corners; figures read at the 60:10 divider ([`0006`](0006-hv-output-divider.md) proposes 62:10, ideal balance at 7.2 × `ref`) | The December 16 schematic load-step runs peak at **8.69393 V** including startup; the zero-load `hv-release-en_low` control reaches **8.69447 V** on re-enable. At 250 µA the December 16 extraction reaches **8.76164 V** at `sf_m40c`. The repaired 62:10 circuit on the north-port extraction reaches **9.05304 V** at `sf_m40c` during unloaded startup, 0.44696 V below the ceiling and 0.94696 V below the unconfirmed 10 V drain limit. Both routed screens use ideal conductors. |
| HV4 | Enable time | **≤ 10 µs** from the EN half-supply crossing to VOUT entering the band, reservoirs discharged | Zero load, five sentinels | Worst measured schematic sentinel 0.487 µs at `low_line`. |
| HV5 | Load line | Report settled VOUT at 0.1, 0.25, 0.5 and 1.0 mA per corner | Nine corners | Schematic five-sentinel load lines give output impedance 0.141–1.416 kΩ. [Routed load line after #271](../layout/hv/experiments/shunt-repair/README.md#hv5s-load-points-on-this-extraction). |
| HV6 | Device stress | **Zero exceedances** on every instance, transients included. Reverse terminal limits are **3.63 V** for 3.3 V MOS, **6.0 V** for 6 V MOS and 10 V gate/`sb`, **10.0 V** for 10 V drain. MIM plates ≤ 6.0 V, well-to-substrate ≤ 3.63 / 6.0 / 10.0 V by class, PNP reverse ≤ 3.63 V and **forward body junction ≤ 0.30 V, zero exceedances**. | Four loads, nine corners (D1) | Forward junction **FAIL** on schematic and routed capacitance. Zero reverse exceedances on the nine December 16 transients at 250 µA with ideal conductors. Physical wire resistance remains open. The 6 V, 10 V and MIM ratings remain unconfirmed name-plates. |
| HV7 | Ripple | Report settled peak-to-peak voltage | 0.25 mA, nine corners | At 0.25 mA the December 16 schematic spans 143.39–182.26 mV across five sentinels. The December 16 extraction gives 111–141 mV at the four added corners. The repaired schematic spans 174.89–229.41 mV across five sentinels. |
| HV8 | Off state | **VOUT ≤ 0.1 V** over 0.5–10 µs from cold start with EN low, and over 100–150 µs after EN reaches zero with VOUT initially charged to ≥8 V. Report the last falling 0.1 V crossing and standby current. | Zero load, five sentinels | **FAIL** at `nominal` from an unpowered circuit: on the December 16 schematic VOUT peaks at **0.58602 V** with VIN ramped from 0 V ([cold-start probe](../layout/hv/probes/cold-start/measurements.json)). The other four sentinels are unmeasured from that state. Five schematic sentinels pass when the EN-low run starts from a DC operating point with VIN already at its final value (≤0.03654 V, 0.3955–0.8600 mA standby), and at charged shutdown (≤0.03944 V, last crossing 13.788–31.173 µs). Five landed routed shutdowns pass (peak 0.039034 V, last crossing 14.192–31.099 µs). Gated current remains under #144. |
| HV9 | Area | Report standalone shuttle fit and later-run C1 budget | First-order model and routed GDS | **0.481899 mm²** first-order for December 16. The outlines in [Which macro](#which-macro) fit the 1052 × 1647 µm standalone shuttle core. The December 16 outline is **0.842973 mm²**. The eight-unit west-port outline is **0.867436 mm²**. The #425 outline is **869.28 × 1222.75 µm, 1.062912 mm²**. With EN-low clock gating it measures **869.28 × 1250.75 µm, 1.087252 mm²**. See §7 for the later-run 0.030 mm² budget. |

### Disclosed FAILs and Run 3 disposition

| Row | Schematic or earlier study | December 16 macro (`38102cdc…`) | Disposition |
|---|---|---|---|
| HV2 loaded hold | **PASS** at 0.25 mA, 8.01188–8.54317 V across the five corners | **FAIL** at `low_line`, **7.96753–8.40744 V** (32.5 mV below the floor). The other four sentinel holds pass. | Keep the 8.0 V floor and the failure on the 2026-12-16 GDS. The north-port repair passes this corner with ideal conductors. **West-port `low_line` PASS** on GDS `f80a1a6a…` with nominal routed capacitance and ideal conductors. At 250 µA over 10–20 µs, including the 1 ns edge, VOUT held **8.09256–8.53694 V**, **92.56 mV** above the 8.0 V floor at its minimum. [Run log, measurements and replay](../layout/hv/probes/screen-corners/README.md#west-port-loaded-hold-at-low-line) |
| HV2 fast-hot hold | Outside the five-sentinel sweep | **FAIL** at `ff_125c` (3.63 V, 125 °C, 250 µA). The 24 µs run on the unmodified extraction held **7.79803–8.04296 V** over 10–20 µs, 202.0 mV below the floor at its minimum. The earlier 4 µs ammeter probe held **7.80092–8.05627 V** over 2–4 µs, 199 mV below the floor at its minimum. | The December 21 full-window result confirms the shortfall on the December 16 GDS. The north-port repair (#271) passes with ideal conductors. The December 16 failure stands. |
| HV6 forward body junction | **FAIL**, 1,744 exceedances across 20 load transients. Peak **0.99521 V** on `xdut.xn2.xm`, `db_forward`, at `high_cold`, 0.1 mA. | **FAIL**, 456 exceedances across five 0.25 mA transients. Sentinel peak **0.98514 V** on `xdut.xm258`, `db_forward`, at `high_cold`. The four added 0.25 mA cases contribute 368 exceedances and reach **0.98742 V** on the same instance at `fs_m40c`. | Disclose against ≤ 0.30 V and zero exceedances. Full qualification is required before design signoff (#211). |
| HV6 reverse stress | **PASS**, 0 reverse exceedances across 42 cases. The 6 V MOS load-transient peak is 5.87893 V. | **PASS with ideal conductors**, 0 reverse exceedances across nine 0.25 mA transients. The largest stage-1 plate peak is 5.93513 V at `fs_m40c`, 64.9 mV below 6.0 V. Among the sentinels the plates reach 5.80820 V at `high_cold` and 5.88029 V at `high_hot`. | #273 clears the #260 excursions in the capacitance-only screen. Repeat with physical wire resistance before claiming reverse-stress qualification. The [pre-bypass record](../layout/hv/probes/reference-decap/as-routed/measurements.json) retains the 12 reverse exceedances, including 6.12108 V and 6.02672 V at those corners. |
| HV8 cold start, EN low | **FAIL** at `nominal`, 25 °C, 3.3 V, zero load. Over 0.5–10 µs VOUT peaks at **0.58602 V** with VIN ramped from 0 V in 100 ns, and at **0.58074 V** with VIN at 3.3 V under `uic`; at 9.5 µs it reads 0.29887 V and 0.29362 V ([cold-start probe](../layout/hv/probes/cold-start/measurements.json)). The [committed open-output measurement](../layout/hv/probes/external-vpp/results.json) reads **0.292248 V** at 9.5 µs. From the DC operating point at 3.3 V the peak is 0.03260 V. | **FAIL** at `nominal`: **0.291420 V** at 9.5 µs on the open output under `uic`, in the [same measurement](../layout/hv/probes/external-vpp/results.json). It is a single sample; the window peak is unmeasured on this extraction. | Keep the ≤ 0.1 V bound. The other four sentinels are unmeasured from an unpowered circuit. Full qualification is required before design signoff (#211). |
| D2 reference bypass | The [earlier nine-corner study](0004-hv-stress-screen-corners.md#5-the-bypass-count) sets the design target at **64 units**, with a minimum margin of 104.0 mV at `fs`, −40 °C. | **FAIL**. The 8 installed bypass units (40 × 40 µm each, #273) leave 64.9 mV at `fs_m40c` with ideal conductors. D2 requires at least 100 mV. | **NOT PASS**. On ideal conductors the #425 extraction before clock gating keeps at least 118.5 mV at all nine corners ([`sf_m40c` worst](../layout/hv/probes/bypass64/results/measurements.json)). Before design signoff, verify the 100 mV sizing margin across all nine corners with physical wire resistance: [no usable resistance-inclusive netlist exists yet](../layout/hv/probes/bypass64/wire-resistance.json) ([tool gap](https://github.com/2AMLogic/klayout-tools/issues/12364)). |

**HV2 at `ff_125c` (3.63 V, 125 °C, 250 µA) — disclosed FAIL.** On the
earlier routing with eight bypass units, VOUT held **7.81855–8.06907 V** over
10–20 µs and settled at **7.81936–7.95850 V** over 18–20 µs. The entire
settled interval falls below 8.0 V. The other three added corners held the
band on that circuit. On the landed extraction (`43699eb6`), the 4 µs probe
in the table measured 1.26 mA in the stage-1 shunt while the upper stages
received 0.44 mA. The 24 µs repair simulations used edited netlists. The
December 16 disposition belongs to that GDS. See [0004 §8](0004-hv-stress-screen-corners.md#8-d3-the-output-rows-at-the-added-corners) for the physical repair. [Fast-hot probe and repair records](../layout/hv/probes/shunt-knee/README.md)

**PGOOD observations.** The five slow ramps give rising trips of
**7.35583–7.66510 V** on both schematics. At `high_hot` on December 16,
PGOOD rises with VOUT at **7.98417 V**,
15.8 mV below 8.0 V. All four schematic load cases at that sentinel fail
`pgood_low_until_8v` before load application. The repaired schematic
passes this startup check in all 20 load cases, with a minimum assertion
voltage of **8.10118 V** at `high_hot`. The slow ramps still trip below the
floor. [PGOOD measurements](../design/topology-selection-hv.md#current-025-ma-operating-point-and-pgood)

This record was opened `Status: proposed` and carries `Status: RATIFIED` on the ratifying head. Ratification requires distinct EE and
market reviews recorded against the final PR head, followed by operator
ratification per CLAUDE.md. The December 10 precheck checkpoint on #210 is
unchanged.

### Loaded hold on the landed pump

Each range covers the full 10–20 µs hold at 250 µA, including the 1 ns
load edge. The routed model uses the December 16 macro’s extracted capacitance and ideal wires.

| Sentinel | Schematic VOUT (V) | Routed VOUT (V) | Routed HV2 |
|---|---:|---:|---|
| nominal | 8.23497–8.44177 | 8.24032–8.42166 | PASS |
| low_line | 8.01643–8.46632 | 7.96753–8.40744 | FAIL |
| release | 8.32894–8.54317 | 8.32969–8.49383 | PASS |
| high_cold | 8.01188–8.20946 | 8.01733–8.18721 | PASS |
| high_hot | 8.21496–8.44045 | 8.15825–8.38764 | PASS |

## Historical five-corner results before the reference bypass

The following tables preserve the pre-#273 circuit. For the repaired stage-1
shunt, see the [five-corner schematic results](../design/topology-selection-hv.md#five-corner-schematic-results-with-the-repaired-stage-1-shunt).

The 42 ngspice 47 cases use the pinned GF180D models and netlist SHA-256 `61f53006ee4cc5b4f5bc84bd60a304c0e300f11ef950040d4a61d716dd314aca`. The load steps from zero to 250 µA over 10.000–10.001 µs and releases over 20.000–20.001 µs. Both measurement windows start at the beginning of their respective ramps. The settled interval is 18–20 µs.

| Corner | 10–20 µs at 250 µA (V) | Settled (V) | 20–21 µs peak (V) | Clamp balance (V) | 0.5 mA shunt crossing (V) |
| --- | ---: | ---: | ---: | ---: | ---: |
| nominal | 8.23437–8.43954 | 8.27449–8.42917 | 8.47407 | 8.37573 | 8.35030 |
| low_line | 8.01637–8.46799 | 8.01648–8.19872 | 8.48899 | 8.58987 | 8.56367 |
| release | 8.32854–8.54059 | 8.38325–8.53126 | 8.60329 | 8.48156 | 8.46399 |
| high_cold | 8.01166–8.20801 | 8.03986–8.20019 | 8.23026 | 8.14369 | 8.11699 |
| high_hot | 8.21109–8.44052 | 8.22346–8.36686 | 8.47885 | 8.41007 | 8.37475 |

At 250 µA, all five schematic corners hold 8.0–9.0 V throughout 10–20 µs. Across all four loads and five corners, the maximum over the release window is 8.70916 V and the maximum including startup is **8.71500 V**. Removing the output shunt gives 8.88824 V at release and 8.49607 V at high cold.

The 20 load transients record 0 reverse-stress exceedances and 1,808 forward-junction exceedances (**FAIL** against the 0.30 V HV6 limit). The worst forward excursion is **0.99521 V** at `xdut.xn2.xm` (`db_forward` in `hv-high_cold-i0p1`), against the 0.30 V limit. The largest 10 V-device drain and gate stresses are 8.71500 V and 5.55944 V respectively. Their ratings remain unconfirmed. On the earlier routing, five 250 µA cases recorded 488 forward exceedances (peak **0.98541 V** at `xdut.xm257`, `high_cold`) and **12 reverse exceedances** on two 6 V input NFETs (**6.12108 V** at `high_cold`, **6.02672 V** at `high_hot`). The `low_line` hold dipped to **7.99816 V**. Section 4 gives the post-#273 disposition. [Archived schematic measurements and logs](https://github.com/2AMLogic/gf180-charge-pump/tree/cefe80377694c31443724a22b3d90a41759d5231/sim/hv-variant/records) · [Archived routed-capacitance measurements](../layout/hv/probes/reference-decap/as-routed/measurements.json)

The five EN-low controls start from the DC operating point with VIN already at its final value, so they do not include the supply's power-up. They hold the discharged pump disabled for 10 µs, then re-enable it for another 10 µs. The standby current is averaged over 1–10 µs, and peak VOUT is measured over 0.5–10 µs.

| Corner | EN-low VOUT maximum (V) | Mean standby current (mA) | Supply power (mW) | Re-enabled output (V) |
| --- | ---: | ---: | ---: | ---: |
| nominal | 0.03260 | 0.6086 | 2.0084 | 8.2767–8.4312 |
| low_line | 0.03654 | 0.4652 | 1.3815 | 8.3135–8.4890 |
| release | 0.03233 | 0.3955 | 1.1746 | 8.3873–8.5353 |
| high_cold | 0.03203 | 0.8600 | 3.1219 | 8.0412–8.2015 |
| high_hot | 0.03379 | 0.7170 | 2.6027 | 8.2994–8.4418 |

From an unpowered circuit the `nominal` pump misses the 0.1 V bound ([disclosed FAIL](#disclosed-fails-and-run-3-disposition)).

The unloaded pump enables at 0.100–0.102 µs and EN falls at 1.000–1.002 µs. The discharge interval starts when EN reaches zero. All five cases reach 0.1 V within the proposed 100 µs deadline and stay below it over the next 50 µs.

| Corner | VOUT before disable (V) | Last falling 0.1 V crossing after EN reaches zero (µs) | Maximum 100–150 µs after disable (V) | HV8 |
| --- | ---: | ---: | ---: | --- |
| nominal | 8.35590 | 21.674 | 0.03411 | pass |
| low_line | 8.41968 | 31.158 | 0.03944 | pass |
| release | 8.46700 | 31.163 | 0.03325 | pass |
| high_cold | 8.13059 | 13.779 | 0.03336 | pass |
| high_hot | 8.35806 | 26.407 | 0.03740 | pass |

## Earlier explicit-finger circuit with 22-unit reservoir halves

The previous circuit used six and eight flying plates per phase in the first two stages and a 33:10 intermediate shunt. Its 250 µA hold fell below 8 V at low line, high cold and high hot. [Previous 22-unit sweep and logs](https://github.com/2AMLogic/gf180-charge-pump/tree/27c4599f89988d8265ad9b65ff5989f305a220c1/sim/hv-variant/records)

| Corner | Previous 22-unit post-edge hold at 250 µA (V) |
| --- | ---: |
| nominal | 8.09462–8.32374 |
| low_line | 7.93956–8.36562 |
| release | 8.26237–8.50480 |
| high_cold | 7.87655–8.08473 |
| high_hot | 7.97052–8.17710 |

## Historical grouped-model fleet measurements with 10-unit reservoir halves

The 33 ngspice 47 fleet decks cover five process, supply and temperature combinations, four load steps per corner, two open-clamp controls, five forced-output shunt ramps, five PGOOD ramps and one enable-low transient. The source netlist SHA-256 is `ab00cff52c1f795818fa07dee7d26d26c65ccd3beba30e685e4c488014598160`. The loaded hold runs from 10 to 20 µs and the settled interval from 18 to 20 µs. The release peak below covers the first microsecond after the load drops to zero.

| Sentinel | Post-edge hold at 0.25 mA (V) | Settled at 0.25 mA (V) | Release peak from 0.25 mA (V) | Clamp balance (V) | 0.5 mA shunt crossing (V) |
| --- | --- | --- | ---: | ---: | ---: |
| nominal | 8.18207–8.45838 | 8.23705–8.44746 | 8.51476 | 8.37573 | 8.35022 |
| low_line | 8.23070–8.64780 | 8.24476–8.49009 | 8.77394 | 8.58987 | 8.56356 |
| release | 8.28130–8.57711 | 8.34595–8.55763 | 8.62753 | 8.48156 | 8.46385 |
| high_cold | 7.96521–8.22220 | 8.00629–8.21489 | 8.26730 | 8.14368 | 8.11693 |
| high_hot | 8.18660–8.41961 | 8.19585–8.38253 | 8.55546 | 8.41007 | 8.37466 |

Four of five corners stay in the 8.0–9.0 V band over 10.001–20 µs. At high supply, fast process and −40 °C, VOUT dips **34.79 mV below 8.0 V** during the step. Across the four loads and five corners, the largest closed-loop release peak is 8.85429 V and the largest output anywhere is **8.874 V**. The two open-clamp controls peak at 9.17087 V at `release` and 8.50463 V at `high_cold`.

All reverse terminal, well and MIM checks pass against their stated screening limits. Forward junction stress peaks at **1.22653 V** against the 0.30 V screening limit. The isolated PGOOD comparator rises at 7.356–7.665 V, below the 8.0 V program floor. The 10 V drain and 6 V gate and MIM ratings remain unconfirmed. [Historical fleet record and model hashes](https://github.com/2AMLogic/gf180-charge-pump/tree/0d8e3d3/sim/hv-variant/records/hv-variant.json) · [Historical simulator logs](https://github.com/2AMLogic/gf180-charge-pump/tree/0d8e3d3/sim/hv-variant/records/logs)

## 5. Historical measurements with the 70:10 divider

Stimulus per unit: VIN and EN step at 0 and 100 ns with every reservoir
discharged, 10 µs at zero load, a 1 ns edge to the load, 10 µs hold, a 1 ns
release, 4 µs enabled idle; 0.2 ns maximum step. Twenty load-line units, two
clamp negative controls, one EN-low control, five PGOOD ramps.

| Quantity | Nominal (typical/typical/25 °C/3.30 V) | Worst corner | Limit |
|---|---|---|---|
| Settled VOUT at 0.25 mA (18–20 µs) | 8.314–8.524 V | 8.061–8.269 V at `high_cold` | HV2 8.0–9.0 V |
| VOUT at 0.25 mA over 10.001–20 µs | 8.309–8.695 V | 8.057 V at `high_cold`; 8.914 V at `release` | HV2 |
| Zero-load VOUT (2–10 µs) | 8.509–8.718 V | 8.203 V `high_cold` to 8.957 V `release` | HV3 |
| Release peak (0.25 mA → 0 in 1 ns, first µs) | 8.722 V | **9.105 V at `release`** | HV3 |
| Largest VOUT anywhere, any load | 8.826 V | **9.108 V at `release`, 0.1 mA** | HV3 |
| Band entry after EN | 0.218 µs | 0.338 µs at `low_line` | HV4 ≤ 10 µs |
| Settled VOUT at 0.1 / 0.5 / 1.0 mA | 8.536 / 8.221 / 7.801 V | 0.5 mA: 7.948 V `low_line`; 1.0 mA: 6.903 V `low_line` | HV5 reported |
| Ripple at 0.25 mA | 0.211 V | 0.245 V `low_line` | HV7 reported |
| Efficiency at 0.25 mA; input current at zero load | 4.0 %; 15.8 mA | 2.3 % `high_cold`; 24.0 mA `high_cold` | reported |
| PGOOD DC trip (rise / fall) | 7.502 / 7.500 V | 7.356 V `high_cold` to 7.665 V `low_line` | below the 8.0 V floor |
| PGOOD in the 0.25 mA hold | ≥ 2.78 V | ≥ 2.73 V `high_cold` | — |
| EN low: VOUT over the 10 µs hold | ≤ 0.037 V | — | HV8 |
| EN low: input current | 0.609 mA (2.0 mW) | — | HV8 reported |
| Recovery 10 µs after EN, from the discharged state | 8.509–8.718 V at 18–20 µs | — | HV4 |

- **Clamp negative control.** With the output shunt removed the zero-load
  output rises by 70–80 mV at `release` and `high_cold` (8.834–9.043 V and
  8.271–8.478 V) and the peak reaches 9.171 V at `release`, still inside the
  10 V name-plate and with zero reverse exceedances: the chain's own impedance bounded the no-load output in the 70:10 run. The
  60:10 baseline comparison appears above.
- **Load line.** The 8.0 V floor holds over the post-edge hold to 0.25 mA at every
  sentinel, to 0.5 mA at `nominal` and `release`, and to about 0.4 mA at the
  other three; at 1.0 mA the output is 6.90–7.80 V. A 1 mA program current
  needs about twice the upper-stage flying capacitance.
- **Off state.** EN gates the ring oscillator, as on the 5 V pump; the shunt
  dividers discharge every node. The standby current is the same ungated bias
  the 5 V design reports (0.608 mA there), so the gated 2 µA row of
  `0002-en-low-standby.md` (#144) does **not** carry over: that record's bias
  cut is not yet in either netlist, and applying it here is a follow-up with
  its own S4 re-check.

## 6. Historical device stress with the 70:10 divider

Every terminal pair of every one of the 62 MOSFETs, every MIM plate, both PNP
polarities and every PMOS well to substrate is screened over the whole transient
of the twenty load-line units. **Zero reverse exceedances.** Peaks against
their bounds: 3.3 V MOS 3.196 V / 3.63; 6 V MOS 5.655 V / 6.0; 10 V drain
9.108 V / 10.0 (name-plate); 10 V gate 5.414 V / 6.0 (name-plate from the
oxide); 10 V well 9.108 V / 10.0; 6 V well 5.414 V / 6.0; MIM plate 5.414 V /
6.0; PNP 0.828 V forward, 0.492 V reverse. The full table, with the instance
and unit of each maximum, is in the design record.

The forward body-junction bound (0.30 V) **fails at every unit**: the 5 V
core's pump devices as in `topology-selection.md` gap 1, and the upper-stage
input PMOS at 1.16–1.23 V drain-well, about 0.25 V deeper because their plates
swing 2.9 V around a 5–7 V node. This record reports those exceedances and
claims no S6 pass on them. Every 10 V and MIM figure is a name-plate; the
variant's 0.89 V of drain margin is against an unconfirmed rating.

## 7. Area against the antifuse demo core

The first-order model counts 118 pump MIM units and 33 periphery units. At
42.4 µm pitch their footprint is 0.279180 mm². The 70,952 µm² of active
devices require 0.202719 mm² at 35 % utilization. The estimated pump area is
**0.481899 mm²**, or 5.15 times the 308 × 304 µm demo core (0.093632 mm²).
The 10-unit baseline occupied an estimated 0.419122 mm². The two dedicated
pads it would save are 0.0728 mm². The 6 V MIM bound forces the stage-3 and
reservoir banks into two-unit stacks, and the 10 V PMOS are about four times
the specific on-resistance of the 6 V devices; a sourced MIM rating above 7 V
and a smaller program current are the levers. Producer, on the frozen netlist:

    python3 -c "import pathlib, runpy; area = runpy.run_path('sim/hv-variant/compare.py')['area']; print(area(pathlib.Path('layout/hv/probes/former-macro/charge_pump_hv.spice').read_text()))"

`python3 layout/hv/probes/bypass8-west-vout/replay.py variant area` reads the frozen
eight-unit netlist, which carries the #271 repair, and gives 149 units and **0.510685 mm²**. This section
keeps the frozen figures because its rows and outline describe the macro
before that repair ([Which macro](#which-macro)).

The routed macro of §4 ([frozen GDS](../layout/hv/probes/former-macro/charge_pump_hv.gds), #210) measures **831.31 ×
1014.03 µm** (**0.842973 mm²**) including its five interface pads, which fits
inside the 1052 × 1647 µm core of the smallest standalone shuttle slot
(`slot_0p5x0p5`). The antifuse C1 0.030 mm² pad-removal budget is deferred to
a later run (§2).

## 8. Not verified here

The [resistance study](../layout/hv/probes/former-macro/README.md#routed-interconnect-at-250-µa)
used the pre-bypass layout. Its resistance graph fell back on all 56 nets.
Series resistance in the bypass path can reduce its ability to suppress
the startup excursion at `ref`. The 64.9 mV plate margin on December 16
therefore applies only to the ideal-conductor model. Re-extract the physical wire resistance and
repeat the load and stress screens before signoff.

The west-port HV2 hold is measured at `low_line` with ideal conductors.
A complete HV2 PASS requires all nine ratified corners on that revision.
The later 64-unit macro (`7c2eb8b7…`, #425) holds **8.09530–8.73955 V** at 250 µA
over all nine corners with ideal conductors
([record](../layout/hv/probes/bypass64/results/measurements.json)).
The combined #422/#425 extraction reached 5.474 mV over 0.5–10 µs at `high_cold` (−40 °C, 3.63 V), EN low, zero load, ideal conductors and `uic`. The pre-change #425 extraction reached 318.774 mV under the same stimulus. The three remaining forward-junction exceedances reached 0.36769 V against 0.30 V and map to three of the 95 pre-change exceedances. The full cold-start, charged-disable and loaded regression grids on this circuit remain open. [Local ngspice 47 log and measurements](../layout/hv/probes/cold-start-repair/combined-high-cold-uic/measurements.json)

Open electrical work includes the other eight west-port holds,
the remaining HV5 and HV6 loads at the four added corners, the HV6 forward
junction FAIL, the HV8 cold start from an unpowered circuit (FAIL at `nominal`,
unmeasured at the other four sentinels), gated standby (#144), the full 135-corner grid and silicon
measurements. Foundry confirmation of the 6 V, 10 V and MIM ratings,
electromigration and the disposition of the six `pfet_10v0_asym` shuttle-deck
markers (`3 × DF.13_MV`, `3 × MDN.17`) also remain open. The [filled quarter-slot die](../layout/hv/precheck/README.md)
recorded zero density errors. The native DRC findings inside the
unmodified `nfet_10v0_asym` PCell are outside this electrical verification.
Section 3 records the drain correction used for Run 3. Issue #210 tracks
physical verification and the December 10 precheck checkpoint, superseding
the earlier #113/#115/#117 5 V layout reference. The
antifuse C1 contract and access-device rating (#637 / #639) are deferred to a
later run (§2). Ripple, efficiency and idle current are reported, not gated,
for the Run 3 standalone demonstrator.

## Reproduce

**December 16 schematic evidence (§4, netlist `b1df6722412c…`).** Commit
`e43dc4d5b9f9` holds that netlist, its bench and the schematic record that is
archived here as
[`hv-variant.json.gz`](../layout/hv/probes/former-macro/hv-variant.json.gz).
Run the recipe from a checkout of that commit:

    git worktree add --detach /tmp/pump-hv-dec16 e43dc4d5b9f9
    cd /tmp/pump-hv-dec16
    python3 design/generate_netlist.py --hv --check
    python3 sim/hv-variant/compare.py figures   # the archived record's figures
    python3 sim/hv-variant/compare.py render /tmp/pump-hv-dec16-run
    klt sim /tmp/pump-hv-dec16-run/request.json --backend batch --wait-for-capacity 600 \
        --max-units-per-job 4 -o /tmp/pump-hv-dec16-run/run \
        --report-out /tmp/pump-hv-dec16-run/run/report.json
    python3 sim/hv-variant/compare.py collect /tmp/pump-hv-dec16-run/run
    python3 sim/hv-variant/compare.py figures   # the re-run's figures

**Replay of the #271 repair (netlist `9673ae94b829…`).** That circuit carries the
eight-unit reference bypass. Its netlist and generator are frozen under
[`bypass8-west-vout`](../layout/hv/probes/bypass8-west-vout/replay.py), and the
replay script points the same bench at them, so its figures differ from the
December 16 ones:

    python3 layout/hv/probes/bypass8-west-vout/replay.py variant render /tmp/pump-hv
    klt sim /tmp/pump-hv/request.json --backend batch --wait-for-capacity 600 \
        --max-units-per-job 4 -o /tmp/pump-hv/run --report-out /tmp/pump-hv/run/report.json
    python3 layout/hv/probes/bypass8-west-vout/replay.py variant collect /tmp/pump-hv/run
    python3 layout/hv/probes/bypass8-west-vout/replay.py variant figures

**HV8 cold start from an unpowered circuit** (two local `nominal` runs on netlist
`b1df6722412c…`; `check` replays the archived logs):

    python3 layout/hv/probes/cold-start/bench.py run
    python3 layout/hv/probes/cold-start/bench.py check

**Candidate #422 (netlist `cd1c7a64c98d…`).** The [cold-start and routed bench](../layout/hv/probes/cold-start-repair/bench.py) renders its grids against the combined extraction. Replay the local high-cold diagnostic with:

    python3 layout/hv/probes/cold-start-repair/bench.py check-probe

One corner may run locally as a probe (`probe --unit hv-nominal-i0p25
--short`); the grid never does.
