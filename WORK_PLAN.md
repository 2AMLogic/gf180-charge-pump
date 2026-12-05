# Work Plan

Backlog snapshot from current GitHub label state, maintained by the Guide role.

The body below is a snapshot of GitHub label state as of the last merged docs-maintenance PR — it may lag live labels until the next one merges. The `_Generated:` stamp at the top of the generated region dates the snapshot; `git log -1 -- WORK_PLAN.md` finds the merge that wrote it.

<!-- Maintained automatically by the Guide triage agent. Manual edits are fine but may be overwritten. -->

<!-- guide:plan-body:start -->
_Generated: 2026-12-04T22:16:12Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#1**: Ratify the target spec
- **#182**: README: show the layout, regenerated as it changes (commit and DRC state stated) *(held)*

## Important

`loom:important`; taken before unlabelled work.

- **#147**: Add a high-voltage variant that supplies the gf180-antifuse program voltage *(held)*
- **#210**: Run 3: lay out the high-voltage pump on the 10 V devices through DRC, LVS and precheck *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#1**: Ratify the target spec
- **#239**: Write the routed HV fleet request once with its final batch settings
- **#245**: Reuse the stripped padframe for the quarter-slot overlap check
- **#251**: Hash the validated deck bytes when archiving compact HV runs
- **#252**: Bare @requires_pdk reports OK without running the test body

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#6**: docs: propose target spec record with area/current sizing *(held)*
- **#253**: refactor: hash the validated deck bytes when archiving compact HV runs

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#242**: fix: write the routed fleet request once with its batch settings — closes #239
- **#246**: refactor(layout): reuse stripped padframe for overlap checks — closes #245

## Proposed

Issues carrying `loom:curated`.

- **#1**: Ratify the target spec *(curated)*
- **#57**: Verify the selected pump against each ratified spec row across PVT *(curated)* *(held)*
- **#62**: Correct the MIM voltage comparison in the capacitor-model producer *(curated)* *(held)*
- **#144**: Implement an EN-low off state and gate standby current before the Run 3 GDS *(curated)* *(held)*
- **#147**: Add a high-voltage variant that supplies the gf180-antifuse program voltage *(curated)* *(held)*
- **#182**: README: show the layout, regenerated as it changes (commit and DRC state stated) *(curated)* *(held)*
- **#210**: Run 3: lay out the high-voltage pump on the 10 V devices through DRC, LVS and precheck *(curated)* *(held)*
- **#252**: Bare @requires_pdk reports OK without running the test body *(curated)*

## Proposed (Architect / Hermit)

_None._

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 2 |
| Important | 2 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 5 |
| Held, no other bucket | 6 |
| PRs awaiting review | 2 |
| Approved PRs awaiting merge | 2 |
| Curated | 8 |
| Architect / Hermit proposals | 0 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
