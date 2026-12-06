# Work Plan

Backlog snapshot from current GitHub label state, maintained by the Guide role.

The body below is a snapshot of GitHub label state as of the last merged docs-maintenance PR — it may lag live labels until the next one merges. The `_Generated:` stamp at the top of the generated region dates the snapshot; `git log -1 -- WORK_PLAN.md` finds the merge that wrote it.

<!-- Maintained automatically by the Guide triage agent. Manual edits are fine but may be overwritten. -->

<!-- guide:plan-body:start -->
_Generated: 2026-12-06T13:00:29Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#262**: docs(spec): record Run 3 HV demonstrator rows and disclosed FAILs *(held: champion merge-risk hold: spec rows await EE+market reviews and operator ratification at f13e74a)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#1**: Ratify the target spec

## Important

`loom:important`; taken before unlabelled work.

- **#147**: Add a high-voltage variant that supplies the gf180-antifuse program voltage
- **#210**: Run 3: lay out the high-voltage pump on the 10 V devices through DRC, LVS and precheck *(held)*
- **#258**: Run 3 HV die: add whole-chip fill and pad hookup to the quarter-slot die
- **#271**: HV2: at ff, 125 C, 3.63 V the 250 uA hold settles 180 mV under the 8.0 V floor
- **#293**: Check a dw2ps diode on PUMP_OUT does not affect the 10 V pump (before 12-16)

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

- **#258**: Run 3 HV die: add whole-chip fill and pad hookup to the quarter-slot die

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#1**: Ratify the target spec
- **#147**: Add a high-voltage variant that supplies the gf180-antifuse program voltage
- **#271**: HV2: at ff, 125 C, 3.63 V the 250 uA hold settles 180 mV under the 8.0 V floor
- **#293**: Check a dw2ps diode on PUMP_OUT does not affect the 10 V pump (before 12-16)
- **#300**: Replay the staged measurements file before publishing the HV corner screen and bypass sweep

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#299**: feat(hv): verdict and record for a dw2ps diode on the pump output pad
- **#301**: fix(hv): verify staged HV screen and sweep records before publishing

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#262**: docs(spec): record Run 3 HV demonstrator rows and disclosed FAILs *(held: champion merge-risk hold: spec rows await EE+market reviews and operator ratification at f13e74a)*

## Proposed

Issues carrying `loom:curated`.

- **#1**: Ratify the target spec *(curated)*
- **#57**: Verify the selected pump against each ratified spec row across PVT *(curated)* *(held)*
- **#62**: Correct the MIM voltage comparison in the capacitor-model producer *(curated)* *(held)*
- **#144**: Implement an EN-low off state and gate standby current before the Run 3 GDS *(curated)* *(held)*
- **#147**: Add a high-voltage variant that supplies the gf180-antifuse program voltage *(curated)*
- **#210**: Run 3: lay out the high-voltage pump on the 10 V devices through DRC, LVS and precheck *(curated)* *(held)*
- **#258**: Run 3 HV die: add whole-chip fill and pad hookup to the quarter-slot die *(curated)*
- **#271**: HV2: at ff, 125 C, 3.63 V the 250 uA hold settles 180 mV under the 8.0 V floor *(curated)*
- **#293**: Check a dw2ps diode on PUMP_OUT does not affect the 10 V pump (before 12-16) *(curated)*

## Proposed (Architect / Hermit)

_None._

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 1 |
| Very important | 1 |
| Important | 5 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 1 |
| In Progress (`loom:building`) | 5 |
| Held, no other bucket | 6 |
| PRs awaiting review | 2 |
| Approved PRs awaiting merge | 1 |
| Curated | 9 |
| Architect / Hermit proposals | 0 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
