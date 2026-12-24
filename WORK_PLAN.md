# Work Plan

Backlog snapshot from current GitHub label state, maintained by the Guide role.

The body below is a snapshot of GitHub label state as of the last merged docs-maintenance PR — it may lag live labels until the next one merges. The `_Generated:` stamp at the top of the generated region dates the snapshot; `git log -1 -- WORK_PLAN.md` finds the merge that wrote it.

<!-- Maintained automatically by the Guide triage agent. Manual edits are fine but may be overwritten. -->

<!-- guide:plan-body:start -->
_Generated: 2026-12-24T02:20:13Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#262**: docs(spec): record Run 3 HV demonstrator rows and disclosed FAILs *(held: champion merge-risk hold)*
- **#365**: Bump Repo Skills 0.29.20 -> 0.29.29 *(held: champion merge-risk hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

_None._

## Important

`loom:important`; taken before unlabelled work.

- **#147**: Add a high-voltage variant that supplies the gf180-antifuse program voltage
- **#210**: Run 3: lay out the high-voltage pump on the 10 V devices through DRC, LVS and precheck *(held)*
- **#271**: HV2: at ff, 125 C, 3.63 V the 250 uA hold settles 180 mV under the 8.0 V floor *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

- **#367**: HV pump light load: nine corners at 10 µA and zero load, and a long-hold statement
- **#368**: HV pump forward body junction: measure the current and the charge injected over a programming session

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#147**: Add a high-voltage variant that supplies the gf180-antifuse program voltage
- **#152**: Fold the EN-low bias cut into design/generate_netlist.py and regenerate the layout
- **#369**: Study: can the HV pump hold 9.5 V at 10 µA and below within device limits, and at what area?
- **#374**: charge_pump_hv_macro: put vout on an edge of its own, away from the 3.3 V pins

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

_None._

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#262**: docs(spec): record Run 3 HV demonstrator rows and disclosed FAILs *(held: champion merge-risk hold)*
- **#365**: Bump Repo Skills 0.29.20 -> 0.29.29 *(held: champion merge-risk hold)*

## Proposed

Issues carrying `loom:curated`.

- **#147**: Add a high-voltage variant that supplies the gf180-antifuse program voltage *(curated)*
- **#152**: Fold the EN-low bias cut into design/generate_netlist.py and regenerate the layout *(curated)*
- **#210**: Run 3: lay out the high-voltage pump on the 10 V devices through DRC, LVS and precheck *(curated)* *(held)*
- **#271**: HV2: at ff, 125 C, 3.63 V the 250 uA hold settles 180 mV under the 8.0 V floor *(curated)* *(held)*
- **#367**: HV pump light load: nine corners at 10 µA and zero load, and a long-hold statement *(curated)*
- **#368**: HV pump forward body junction: measure the current and the charge injected over a programming session *(curated)*
- **#369**: Study: can the HV pump hold 9.5 V at 10 µA and below within device limits, and at what area? *(curated)*
- **#374**: charge_pump_hv_macro: put vout on an edge of its own, away from the 3.3 V pins *(curated)*

## Proposed (Architect / Hermit)

- **#371**: Simplify sim harness: remove the unused run CLI and Markdown record writer *(hermit)* *(held)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 2 |
| Very important | 0 |
| Important | 3 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 2 |
| In Progress (`loom:building`) | 4 |
| Held, no other bucket | 8 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 2 |
| Curated | 8 |
| Architect / Hermit proposals | 1 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
