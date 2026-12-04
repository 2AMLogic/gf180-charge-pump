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

Deliberately **not** being built yet:

- **Outputs above ~6 V.** Every node must stay within its device rating, and
  the 6.0 V `nfet_06v0`/`pfet_06v0` devices are the ceiling for now. Going
  higher needs the 10 V drain-extended `nfet_10v0_asym`, and the PDK's own
  KLayout PCell for that device currently fails the native DRC deck
  (`CO.4`, `DF.6_MV`, `PL.4_MV`) at default settings. A high-voltage stretch
  variant waits on a DRC-clean 10 V device.
- **A full regulator.** The first deliverable is the pump with enable,
  clocking and output-voltage limiting. Tight regulation and a programmable
  output are stretch rows.

## Layout

![Charge pump layout, work in progress](https://github.com/2AMLogic/gf180-charge-pump/releases/download/layout-latest/overview.png)

The layout is a **work in progress**. The preview updates when the
[committed GDS](layout/charge_pump.gds) changes on `main`. The
[release notes](https://github.com/2AMLogic/gf180-charge-pump/releases/tag/layout-latest)
identify the pictured commit, the GDS SHA-256, and whether the preview job ran
DRC. See the [layout verification records](layout/README.md) for this chip’s
DRC and LVS results.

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
| Output voltage at 10 mA load, all S9 corners (≤ 5.5 V with EN high at no load and 1 ns load release) | 5.0 V ±10% (4.5–5.5 V) | programmable 4.0–5.5 V |
| PGOOD with EN high | Ready through each valid 10 mA pulse under S5 ripple. Separate trip ranges, ripple rejection and host timing are being allocated in [#215](https://github.com/2AMLogic/gf180-charge-pump/issues/215) (spec §6). | — |
| Load current at that output | ≥ 10 mA, continuous for ≥ 10 µs (qualify 1, 10 and 100 µs host pulses) | ≥ 20 mA |
| Enable to output within spec | ≤ 10 µs (discharged reservoir, stable input, zero load) | ≤ 2 µs |
| Output ripple at 10 mA, final 2 µs before release of the nominal pulse | ≤ 100 mV p-p | ≤ 25 mV p-p |
| Device stress (common P-substrate and ordinary N-wells) | instantaneous MOS `\|Vgs\|`, `\|Vgd\|`, `\|Vgb\|`, `\|Vds\|`, and reverse diffusion/body and N-well/P-substrate bias ≤ 3.63 V (`*_03v3`) and ≤ 6.0 V (`*_06v0`); forward diffusion/body and N-well/P-substrate bias ≤ 0.30 V; each poly end to substrate ≤ 3.63 V or 6.0 V in magnitude by model class, MIM differential ≤ 6.0 V; PNP reverse `Veb` ≤ 3.63 V across all corners and transients | — |
| Core area (footprint including all capacitors) | open (draft 0.25 mm²; number set by the #86 minimum variant; unwired 246-PCell M4/M5 MIM coupon measures 0.442420 mm²; see record §§2, 3, 5) | ≤ 0.10 mm² |
| PVT corners | tt/ff/ss/fs/sf MOS × typical/slow/fast MIM × junction temperature −40/25/125 °C × supply ±10% (135 combinations), plus independent R/BJT crosses at the points in spec §2 | — |
| Conversion efficiency (10 mA settled pulse, all S9 corners) | reported, not gated (short OTP program-pulse supply, not rated as a continuous converter) | — |
| Idle supply current (EN high and EN low, I_load = 0, all S9 corners) | reported, not gated (host controls enabled-idle dwell) | — |

The output and load rows are the program-supply assumptions of the sibling
[gf180-efuse-otp](https://github.com/2AMLogic/gf180-efuse-otp) (its
assumptions A1–A3, which have no PDK source). They are inherited as targets
here, not measured facts. The core-area row (S7) is open: the operator withdrew the 0.50 mm² acceptance and its number comes from the #86 minimum variant. The unwired 246-PCell M4/M5 capacitor coupon occupies 0.442420 mm² (0.386868 mm² active plates at 42.4 µm DRC pitch). Across the 135-case grid the active-regulation baseline sustains 4.62248–5.10574 V during the 10 µs, 10 mA hold (36.21 mV worst settled ripple, 40.19 mV over the full hold). The SS MOS, fast MIM/R/BJT control at 125 °C and 2.97 V lowers the measured floor to 4.61299 V. The baseline fails S6 (0.75006–0.97838 V 6 V forward drain-body bias in 135/135 cases and peak thin-oxide reverse drain/body bias of 3.64875 V) and S8 (four of 135 discharged-start cases exceed 5.5 V on 1 ns release, up to 5.520182 V in #84). The selected 5 V design reduces the 1 ns release peak to 5.363 V at five sentinel corners and still fails S6 at all five. At low line its PGOOD falls low during the in-band 10 mA pulse. Pulse, release, PGOOD and stress qualification over the S9 grid and supplemental corners is outstanding. The host supports 1–100 µs pulses. [Measurements and acceptance tests](spec/0001-target-spec.md#candidate-measurements-and-remaining-acceptance-tests)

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
