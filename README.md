# gf180-charge-pump

A Charge pump on the [gf180mcu](https://github.com/google/gf180mcu-pdk) open PDK,
designed by AI agents driving
[klayout-tools](https://github.com/2AMLogic/klayout-tools) and the open-source
flow — xschem + ngspice, with layout, DRC, and LVS through klayout-tools.

It turns the chip's 3.3 V core supply into a higher on-die voltage (target 5 V
at 10 mA) so one-time-programmable memories such as eFuses and gate-oxide
antifuses can be programmed without an external high-voltage pin, which a
3.3 V-only shuttle pad ring does not offer.

## Status

```
Area (measured, post-layout): not yet measured
Design stage: schematic-sim
```

<!-- The two fields above are correct as they stand for a repo where nothing is
     built yet, so there is nothing to fill in here — only to keep current. They
     are a fixed-location summary a chip-level integrator reads without parsing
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

**Topology selected, schematic simulated.** The [target spec](spec/0001-target-spec.md) is partially ratified (rows S1–S6
and S8–S11, effective on merge of the ratifying PR; S7 area is open, S10–S11 are
reported rather than gated); the [topology decision record](design/topology-selection.md)
selects the cross-coupled doubler against those rows with simulated
evidence, and [the design netlist](design/charge_pump.spice) is generated
from its Python generator. Nothing has been drawn, taped out or measured on
silicon.

Deliberately **not** being built yet:

- **Outputs above ~6 V.** Every node must stay within its device rating, and
  the 6.0 V `nfet_06v0`/`pfet_06v0` devices are the ceiling for now. Going
  higher needs the 10 V drain-extended `nfet_10v0_asym`, and the PDK's own
  KLayout PCell for that device currently fails the native DRC deck
  (`CO.4`, `DF.6_MV`, `PL.4_MV`) at default settings. A high-voltage stretch
  variant waits on a DRC-clean 10 V device.
- **Layout.** A device placement of the selected design exists:
  `layout/charge_pump.gds` is generated and hash-bound by
  `layout/generate_layout.py` from `design/charge_pump.spice`, with the five
  interface pins as MET5 pads. It is not routed, so the LVS against the design
  netlist (`layout/lvs/report.json`, #56) matches none of its 564 devices and
  T1 item 4 is unmet until it is routed (#113); DRC has not run on it, and the
  target spec's area row (S7) is still open, so it carries no area, density or
  connectivity claim and is regenerated whenever the design changes. The
  topology (cross-coupled doubler, two phases, on-chip oscillator) is chosen
  in `design/topology-selection.md` with simulated evidence; its open gaps
  against the device-stress row are listed there.
- **A full regulator.** The first deliverable is the pump with enable,
  clocking and output-voltage limiting. Tight regulation and a programmable
  output are stretch rows.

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

| Parameter | Target | Stretch |
|---|---|---|
| Input supply | 3.3 V ±10% (2.97–3.63 V) | — |
| Output voltage at 10 mA load, all 135 S9 corners (≤ 5.5 V with EN high at no load and 1 ns load release) | 5.0 V ±10% (4.5–5.5 V) | programmable 4.0–5.5 V |
| Load current at that output | ≥ 10 mA, continuous for ≥ 10 µs | ≥ 20 mA |
| Enable to output within spec | ≤ 10 µs (discharged reservoir, stable input, zero load) | ≤ 2 µs |
| Output ripple at full load | ≤ 100 mV p-p | ≤ 25 mV p-p |
| Device stress | instantaneous MOS `\|Vgs\|`, `\|Vgd\|`, `\|Vgb\|`, `\|Vds\|`, and reverse `Vdb`/`Vsb` ≤ 3.63 V (`*_03v3`) and ≤ 6.0 V (`*_06v0`); forward `Vdb`/`Vsb` ≤ 0.30 V; MIM differential ≤ 6.0 V; PNP reverse `Veb` ≤ 3.63 V across all corners and transients | — |
| Core area (footprint including all capacitors) | open (draft 0.25 mm²; number set by the #86 minimum variant; unwired 246-PCell M4/M5 MIM coupon measures 0.442420 mm²; see record §§2, 3, 5) | ≤ 0.10 mm² |
| PVT corners | tt/ff/ss/fs/sf MOS × typical/slow/fast MIM × −40/25/125 °C × supply ±10% (135 combinations) | — |
| Conversion efficiency (10 mA settled pulse, all 135 S9 corners) | reported, not gated (short OTP program-pulse supply, not rated as a continuous converter) | — |
| Idle supply current (EN high and EN low, I_load = 0, all 135 S9 corners) | reported, not gated (short OTP program-pulse supply, not rated as a continuous converter) | — |

The output and load rows are the program-supply assumptions of the sibling
[gf180-efuse-otp](https://github.com/2AMLogic/gf180-efuse-otp) (its
assumptions A1–A3, which have no PDK source). They are inherited as targets
here, not measured facts. The core-area row (S7) is open: the operator withdrew the 0.50 mm² acceptance and its number comes from the #86 minimum variant. The unwired 246-PCell M4/M5 capacitor coupon occupies 0.442420 mm² (0.386868 mm² active plates at 42.4 µm DRC pitch). Across all 135 corners the transistor schematic candidate sustains 4.62248–5.10574 V during the 10 µs, 10 mA hold (40.19 mV worst ripple), while failing S6 (0.75006–0.97838 V 6 V forward drain-body bias in 135/135 cases and 3.63013/3.64875 V 3.3 V DS/DB in 45/135 cases) and S8 (5.50468 V discharged / 5.50471 V unforced peak on a 1 ns load release). Mismatch, EN-low standby shutoff, PGOOD and a compliant routed core remain open. The host supports 1–100 µs pulses. [Measurements and acceptance tests](spec/0001-target-spec.md#candidate-measurements-and-remaining-acceptance-tests)

Issue #1 took this target spec through review (partial ratification: S7 stays open pending #86, EN-low standby follow-up in #144). A separate EE reviewer and a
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
