# gf180-charge-pump

A Charge pump on the [gf180mcu](https://github.com/google/gf180mcu-pdk) open PDK,
designed by AI agents driving
[klayout-tools](https://github.com/2AMLogic/klayout-tools) and the open-source
flow — xschem + ngspice, with layout, DRC, and LVS through klayout-tools.

The pump raises a 3.3 V core supply to program on-die one-time-programmable memory.
The **5 V pump** settles at **4.934–4.963 V at 10 mA** in nominal schematic simulation. Its compact routed layout has **7.35% open area** inside the device bounds.

The **10 V-device pump** holds **8.09258–8.75048 V at 250 µA** across nine routed-capacitance corners, inside the proposed 8–9 V band at every one. Its thinnest margin is 93 mV over the floor, at 2.97 V and 125 °C. At nominal 3.30 V and 25 °C it settles at **8.465–8.630 V**. These results include 549 foundry-extracted devices, routed capacitance and ideal conductors. The output voltage with physical wire resistance remains unverified. [Nine-corner measurements](layout/hv/experiments/shunt-repair/corners/measurements.json) · [Simulation conditions](layout/hv/README.md)

The supplier proposal calls for **8.0–9.0 V at 250 µA**. The antifuse C1 working requirement is **9.50–9.70 V at ≤10 µA**. With the output shunt removed, the nominal schematic settles at **8.529–8.681 V at 10 µA**. [Unclamped simulation](https://github.com/2AMLogic/gf180-charge-pump/blob/bd9849b7fe089ffc03b1f96566cd8f3b91b09015/design/topology-selection-hv.md) · [Antifuse requirement](https://github.com/2AMLogic/gf180-antifuse/issues/639)

![Routed high-voltage pump with its 18-unit reservoir halves](layout/hv/charge_pump_hv.png)

At 250 µA the worst routed body junction reaches **1.003 V forward** against a 0.30 V limit, a disclosed failure at all nine corners. Every reverse terminal stress stays under its limit; the stage-1 plates come closest, at **5.923 V** against 6.0 V. All five charged-output simulations discharge below 0.1 V within **30.38 µs** of disable. With 10 V applied externally and the pump disabled, the macro before the stage-1 repair sinks **34.82 mA** against the antifuse fallback budget of **50 µA**; the current one was not re-measured. [Terminal stress and shutdown](layout/hv/README.md#nine-corners-with-routed-capacitance) · [External VPP bench](layout/hv/probes/external-vpp)

The **10 V-device layout** measures **838.71 × 1037.45 µm** including its five ports, with **53.29% functional open area** inside the device bounds. `vout`, the only port above 3.3 V, leaves alone on the west edge and the four 3.3 V ports share the north edge; the [spacing a parent chip should keep](layout/hv/README.md#ports-and-the-vout-spacing) is stated with its basis. Foundry and project LVS match all 560 devices, 60 nets and five pins. Both clocks park low while EN is low. Cold-start qualification of this revision is pending. [Candidate and bench](layout/hv/README.md#cold-start-with-en-low-422) The routed electrical figures above and the precheck were measured before that change. Wafer.space precheck 1.8.2 (PDK `90e033b`) reports six PFET markers on the block. The proposed foundry rule correction clears all six in the same image. [Layout verification](layout/hv/README.md) · [Published-image verification of the macro before the repair](https://github.com/2AMLogic/gf180-charge-pump/actions/runs/47312623472) · [Run 3 submission status](https://github.com/2AMLogic/gf180-charge-pump/issues/210)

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

No 5 V target-spec record is ratified. Issue #1, which was to take it
through review, [closed on 2026-12-07](https://github.com/2AMLogic/gf180-charge-pump/issues/1#issuecomment-7477089315)
without a ratified record; its PR #6 was not merged, so record `0001` is not
on `main`. The [topology decision record](design/topology-selection.md)
selects the cross-coupled doubler against its proposed rows with simulated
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

The routed `CHARGE_PUMP_HV` macro occupies **838.71 × 1037.45 µm** (**0.870120 mm²**
including its five ports, **53.29%** functional open area inside the device bounds)
and matches all 560 devices, 60 nets, and five pins in both foundry and project LVS.
It is 3.45 µm taller than the 850 × 1034 µm Run 3 bay its macro views were drawn for.
By the [operator ruling of 2026-12-25](https://github.com/2AMLogic/gf180-charge-pump/issues/271#issuecomment-8069628541), Run 3 stays as certified in release A.5,
and on the next die the repaired macro needs a bay at least 1034.25 µm tall (1037.45 µm since issue #422).
Placed in the standalone wafer.space `slot_0p5x0p5` quarter-slot frame
(`charge_pump_hv_quarter.oas`, `0` XOR differences across 29 layers), it passes
`CheckTopLevel`, `CheckSize`, CoB `CheckPadMask`, `ZeroAreaPolygons` (0), and
`Antenna` (0) on published precheck 1.8.2 (PDK `90e033b`). With whole-chip fill and
its `VDD`, `VSS`, `EN` and `PGOOD` pads hooked up (`VOUT` deliberately unrouted
pending the HV pad decision), the composed die reports **0 `KLayout.Density`
markers** (62 on the empty frame control), and foundry LVS matches the macro's
549 devices, 57 nets and five pins through those four pads. Gating `KLayout.DRC`
reproduces the same **6 PFET markers** (`3 × DF.13_MV`, `3 × MDN.17`, zero
macro-to-frame findings), and non-gating `Magic.DRC` logs 1,008 warnings. The
VOUT pad path, electrical stress disposition, and the December 10 precheck
decision remain open.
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

## Target specification (DRAFT — unratified)

The table holds the unratified design targets of the 5 V reference pump. [Proposed Run 3 high-voltage requirements](https://github.com/2AMLogic/gf180-charge-pump/pull/173)

| Parameter | Target | Stretch |
|---|---|---|
| Input supply | 3.3 V ±10% (2.97–3.63 V) | — |
| Output voltage under full load, all PVT corners | 5.0 V ±10% (4.5–5.5 V) | programmable 4.0–5.5 V |
| Load current at that output | ≥ 10 mA, continuous for ≥ 10 µs | ≥ 20 mA |
| Enable to output within spec | ≤ 10 µs | ≤ 2 µs |
| Output ripple at full load | ≤ 100 mV p-p | ≤ 25 mV p-p |
| Device stress | no device exceeds its rated Vds / Vgs / Vdb at any corner, transient included | — |
| Core area | ≤ 0.25 mm² | ≤ 0.10 mm² |
| PVT corners | tt/ff/ss/fs/sf × −40/25/125 °C × supply ±10% | — |

The output and load rows are the program-supply assumptions of the sibling
[gf180-efuse-otp](https://github.com/2AMLogic/gf180-efuse-otp) (its
assumptions A1–A3, which have no PDK source). They are inherited as targets
here, not measured facts. The central tension the review must settle is
**area vs. current**: 10 mA from on-die capacitors means hundreds of pF of
flying capacitance at practical clock rates, so the load row and the area
row cannot both be taken for granted.

No review is running on these targets. Issue #1 [closed on 2026-12-07](https://github.com/2AMLogic/gf180-charge-pump/issues/1#issuecomment-7477089315)
as superseded by the HV variant record (#262, #147). The closing comment
states that no 5 V target-spec record is pursued, and describes its own
selection as auto-selected under `--yolo` in an attended `/fleet:decide`
round, not an operator ruling. PR #6 was not merged, so record `0001` is not
on `main`. Whether the 5 V spec is retired or only parked is an open operator
question ([ROADMAP.md](ROADMAP.md#open-direction-questions)).

The rows now in ratification are the Run 3 high-voltage rows of
[`spec/hv-variant.md`](spec/hv-variant.md) with
[`spec/0004-hv-stress-screen-corners.md`](spec/0004-hv-stress-screen-corners.md),
at [PR #262](https://github.com/2AMLogic/gf180-charge-pump/pull/262). A
separate EE reviewer and a separate market reviewer, neither the author of the
PR or of the design, read centrally pinned instructions and record their
reviews against the PR's current head; the operator then ratifies, and the
`2am/ratification` status turns green. The review instructions are not stored
in this repo, and a new push to the PR starts the reviews over.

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
