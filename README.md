# gf180-charge-pump

A Charge pump on the [gf180mcu](https://github.com/google/gf180mcu-pdk) open PDK,
designed by AI agents driving
[klayout-tools](https://github.com/2AMLogic/klayout-tools) and the open-source
flow — xschem + ngspice, with layout, DRC, and LVS through klayout-tools.

The pump raises a 3.3 V core supply to program on-die one-time-programmable memory.
The **5 V pump** settles at **4.934–4.963 V at 10 mA** in nominal schematic simulation. Its compact routed layout has **7.35% open area** inside the device bounds.

The **10 V-device pump** holds **7.99816–8.51127 V at 250 µA** across five routed-capacitance simulations. Four corners meet the proposed 8–9 V band. At 2.97 V and 125 °C, the output misses the floor by 1.84 mV. At nominal 3.30 V and 25 °C it settles at **8.284–8.409 V**. These results include 448 foundry-extracted devices, routed capacitance and ideal conductors. The output voltage with physical wire resistance remains unverified. [Five-corner measurements](layout/hv/probes/routed-corners/results) · [Simulation conditions](layout/hv/README.md)

The supplier proposal calls for **8.0–9.0 V at 250 µA**. The antifuse C1 working requirement is **9.50–9.70 V at ≤10 µA**. With the output shunt removed, the nominal schematic settles at **8.529–8.681 V at 10 µA**. [Unclamped simulation](https://github.com/2AMLogic/gf180-charge-pump/blob/bd9849b7fe089ffc03b1f96566cd8f3b91b09015/design/topology-selection-hv.md) · [Antifuse requirement](https://github.com/2AMLogic/gf180-antifuse/issues/639)

![Routed high-voltage pump with its 18-unit reservoir halves](layout/hv/charge_pump_hv.png)

At 250 µA the routed input-stage NFETs reach **0.985 V forward** against a 0.30 V junction limit and **6.121 V gate-to-body** against a 6.0 V limit. All five charged-output simulations discharge below 0.1 V within **31.09 µs** of disable. With 10 V applied externally and the pump disabled, the nominal extracted pump sinks **42.43 mA** against the antifuse fallback budget of **50 µA**. [Terminal stress and shutdown](layout/hv/probes/routed-corners/results) · [External VPP bench](layout/hv/probes/external-vpp)

The **10 V-device layout** measures **966.29 × 882.73 µm** including pads, with **55.51% functional open area** inside the device bounds. Foundry and project LVS match all 448 devices, 56 nets and five pins. Wafer.space precheck 1.8.2 (PDK `90e033b`) reports six PFET markers on the block. The proposed foundry rule correction clears all six in the same Linux image. [Layout verification](layout/hv/README.md) · [Published-image verification](https://github.com/2AMLogic/gf180-charge-pump/actions/runs/47312623472) · [Run 3 submission status](https://github.com/2AMLogic/gf180-charge-pump/issues/210)

## Status

```
Area (measured, post-layout): 0.580744 mm²
Design stage: layout-DRC-LVS-clean
```

<!-- The two fields above are a fixed-location summary a chip-level integrator reads without parsing
     the prose below, so the keys, their spelling, and their order do not change.

     Area (measured, post-layout): the as-built area of a DRC-clean,
     LVS-matched layout, as a number with units (e.g. 1.059 mm²), taken from
     this repo's own committed measurement. Never a target, a plan, or an
     estimate — the ratified bound is the AREA row of the target-specification
     table below. Until a layout exists, the literal "not yet measured".

     Design stage: exactly one token, from this ladder, in order —
     spec | schematic-sim | layout-DRC-LVS-clean | extracted-verified | silicon
     — describing what this repo has produced and recorded evidence for, never
     what it is aiming at. One token; not a range, not a hedge, not prose. -->

The reported area and design stage apply to the **5 V reference pump** and include
its five interface pads. Its schematic settled at **4.934–4.963 V at 10 mA** with
a 3.30 V supply at typical process and 25 °C. [Reference GDS measurement](layout/record.json) · [Simulation results](design/topology-selection.md)

**The routed layout matches the schematic.** Whole-block LVS pairs all 564
devices, 39 nets and five interface pins. The curated gf180mcu DRC deck reports
zero violations on the same GDS. The native PDK deck and extracted-parasitic
verification are still pending. [Layout verification records](layout/README.md)

The [target spec](spec/0001-target-spec.md) takes effect on merge of the reviewed and
operator-approved head. S7 area stays open. S10 and S11 require reporting.
The [topology decision record](design/topology-selection.md) selects the cross-coupled doubler against its proposed rows with simulated
evidence, and [the design netlist](design/charge_pump.spice) is generated
from its Python generator. The decision record lists the remaining device-stress
gaps. The chip has yet to be taped out or measured on silicon.

The 5 V design provides enable, clocking and output-voltage limiting. Tight
regulation and programmable output remain stretch goals.

## Layout

![5 V pump shown at the same scale, with the signoff reference on the left and the compact variant on the right](layout/packing/routed/comparison.png)

For the 5 V pump, MaxRects reduces open area inside the device rectangle from
**17.68% to 7.35%** with all 564 devices at their original sizes and orientations.
The outlines in the image enclose the devices. Including the five pads, the compact
variant occupies **0.546212 mm²** and is **11.00% open**. It passes the project DRC
and whole-block LVS. Extracted analog verification is pending.
[Compact GDS](layout/packing/routed/charge_pump.gds) · [Measurements and verification](layout/packing/README.md)

The rolling release identifies the GDS and commit used for the published `main`
preview. [Release preview and provenance](https://github.com/2AMLogic/gf180-charge-pump/releases/tag/layout-latest)

### High-voltage pump (10 V devices, Run 3)

![Routed high-voltage pump with its 18-unit reservoir halves](layout/hv/charge_pump_hv.png)

The routed `CHARGE_PUMP_HV` macro occupies **966.29 × 882.73 µm** (**0.852973 mm²**
including its five pads, **55.51%** functional open area inside the device bounds)
and matches all 448 devices, 56 nets, and five pins in both foundry and project LVS.
Placed in the standalone wafer.space `slot_0p5x0p5` quarter-slot frame
(`charge_pump_hv_quarter.oas`, `0` XOR differences across 29 layers), it passes
`CheckTopLevel`, `CheckSize`, CoB `CheckPadMask`, `ZeroAreaPolygons` (0), and
`Antenna` (0) on published precheck 1.8.2 (PDK `90e033b`). Gating `KLayout.DRC`
reproduces the same **6 PFET markers** (`3 × DF.13_MV`, `3 × MDN.17`, zero
macro-to-frame findings); unfilled `KLayout.Density` reports 125 markers (vs 62 on
the empty frame control), and non-gating `Magic.DRC` logs 1,004 warnings. Whole-chip
fill, electrical stress disposition, and the December 10 precheck decision remain open.
[HV macro GDS](layout/hv/charge_pump_hv.gds) · [Block verification](layout/hv/README.md) · [Quarter-slot precheck](layout/hv/precheck/README.md)

## CI

The `sim-tests` workflow runs the whole `sim/tests` suite with ngspice and the
gf180mcu PDK installed and `REQUIRE_SIM=1`, so a missing simulator fails the
check instead of skipping. CodeQL green alone says nothing about the suite;
look for a green `sim-tests` check. Locally, without `REQUIRE_SIM`, the
simulator-dependent tests skip. `npm run check:ci` reproduces the CI gate
(`REQUIRE_SIM=1`, failing on any skipped test), so it fails by design on a
host without ngspice and the PDK; use `npm run check:all` locally, which
skips the simulator-dependent tests instead.

The [T1 reproduction instructions](signoff/README.md) cover tool installation,
the pinned PDK and the committed checklist report.

## Built agent-native

Every specification, decision record, testbench, and line of documentation in
this repo is produced by AI agents working from a ratified spec and an
append-only evidence trail — not human-authored work that agents merely
assisted with. Verification is the product: every claim traces to a recorded
result. Where the agents hit friction with the open-source tooling — most often
[klayout-tools](https://github.com/2AMLogic/klayout-tools) — that friction gets
filed as a public issue against the tool itself, so the fix benefits everyone
using gf180mcu, not just this repo.

## Target specification

The target column takes effect on merge of the independently reviewed,
operator-approved [specification](spec/0001-target-spec.md) for issue #1.
The stretch column lists goals outside that decision.

These targets apply to the 5 V reference pump. [Proposed Run 3 high-voltage requirements](https://github.com/2AMLogic/gf180-charge-pump/pull/173)

| Parameter | Target | Stretch |
|---|---|---|
| Input supply | 3.3 V ±10% (2.97–3.63 V) | — |
| Output voltage at 10 mA load, all S9 corners (≤ 5.5 V with EN high at no load and on 1, 10 and 100 ns load releases) | 5.0 V ±10% (4.5–5.5 V) | programmable 4.0–5.5 V |
| PGOOD with EN high | Ready through each valid 10 mA pulse under S5 ripple. Proposed trips are 4.700–4.740 V rising and 4.520–4.560 V falling, with ≥140 mV separation. [Host timing and waveform checks](spec/0003-pgood.md) | — |
| Load current at that output | ≥ 10 mA, continuous for ≥ 10 µs (qualify 1, 10 and 100 µs host pulses) | ≥ 20 mA |
| Enable to output within spec | ≤ 10 µs (discharged reservoir, stable input, zero load) | ≤ 2 µs |
| Output ripple at 10 mA, full 1 µs flat top or final 2 µs of the 10 and 100 µs flat tops | ≤ 100 mV p-p | ≤ 25 mV p-p |
| Device stress (common P-substrate and ordinary N-wells) | instantaneous MOS `\|Vgs\|`, `\|Vgd\|`, `\|Vgb\|`, `\|Vds\|`, and reverse diffusion/body and N-well/P-substrate bias ≤ 3.63 V (`*_03v3`) and ≤ 6.0 V (`*_06v0`); forward diffusion/body and N-well/P-substrate bias ≤ 0.30 V; each poly end to substrate ≤ 3.63 V or 6.0 V in magnitude by model class, MIM differential ≤ 6.0 V; avoid resolved positive `V_base − V_emitter` on the vertical PNP across all corners and transients (positive allowance open, pending operator disposition) | — |
| Core area (footprint including all capacitors) | open (draft 0.25 mm²; number set by the #86 minimum variant; unwired 246-PCell M4/M5 MIM coupon measures 0.442420 mm²; see record §§2, 3, 5) | ≤ 0.10 mm² |
| PVT corners | tt/ff/ss/fs/sf MOS × typical/slow/fast MIM × junction temperature −40/25/125 °C × supply ±10% (135 combinations), plus independent R/BJT crosses at the points in spec §2 | — |
| Conversion efficiency (10 mA, final 2 µs and full 10 µs flat top, all S9 corners) | reported, not gated (short OTP program-pulse supply, not rated as a continuous converter) | — |
| Idle supply current (EN high and EN low, I_load = 0, all S9 corners) | reported, not gated (host controls enabled-idle dwell) | — |

The output and load rows are the program-supply assumptions of the sibling
[gf180-efuse-otp](https://github.com/2AMLogic/gf180-efuse-otp) (its
assumptions A1–A3, which have no PDK source). They are inherited as targets
here, not measured facts. The core-area row (S7) is open: the operator withdrew the 0.50 mm² acceptance and its number comes from the #86 minimum variant. The unwired 246-PCell M4/M5 capacitor coupon occupies 0.442420 mm² (0.386868 mm² active plates at 42.4 µm DRC pitch). Across the 135-case grid the active-regulation baseline sustains 4.62248–5.10574 V during the 10 µs, 10 mA hold (36.21 mV largest sampled span in the final 2 µs, bounded by about 40.2 mV over the full hold). With a 1 ns load step the separate 1 µs host-pulse bench exceeds S5 at all three tested corners (108.80–427.35 mV p-p against 100 mV). The SS MOS, fast MIM/R/BJT control at 125 °C and 2.97 V lowers the measured floor to 4.61299 V. The baseline fails S6 (0.75006–0.97838 V 6 V forward drain-body bias in 135/135 cases and peak thin-oxide reverse drain/body bias of 3.64875 V) and S8 (four of 135 discharged-start cases exceed 5.5 V on 1 ns release, up to 5.520182 V in #84). The selected 5 V design reduces the 1 ns release peak to 5.363 V at five sentinel corners and still fails S6 at all five. At low line its PGOOD falls low during the in-band 10 mA pulse. Pulse, release, PGOOD and stress qualification over the S9 grid and supplemental corners is outstanding. The host supports 1–100 µs pulses. [Measurements and acceptance tests](spec/0001-target-spec.md#candidate-measurements-and-remaining-acceptance-tests)

Issue #1 tracks ratification of the targets. Full selected-circuit qualification is due before design signoff under [#211](https://github.com/2AMLogic/gf180-charge-pump/issues/211). The demo-area and standby proposals are separate records. A separate EE reviewer and a
separate market reviewer, neither the author of the PR or of the design, read centrally pinned
instructions and record their reviews against the PR's current head; the
operator then ratifies, and the `2am/ratification` status turns green. The
review instructions are not stored in this repo, and a new push to the PR
starts the reviews over.

## Repo layout

```
design/        selected design: generator, SPICE netlist, topology record
layout/        GDS + DRC/LVS reports (klayout-tools driven)
measurements/  silicon characterization (empty until tape-out)
sim/           analog testbenches + PVT corner results
spec/          ratified spec + decision records
WORK_LOG.md    chronological record of merged PRs and closed issues
WORK_PLAN.md   backlog snapshot from GitHub label state
```

## License

Apache License 2.0 — see [LICENSE](LICENSE).
