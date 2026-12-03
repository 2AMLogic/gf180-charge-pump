# Work Plan

Backlog snapshot from current GitHub label state, maintained by the Guide role.

The body below is a snapshot of GitHub label state as of the last merged docs-maintenance PR — it may lag live labels until the next one merges. The `_Generated:` stamp at the top of the generated region dates the snapshot; `git log -1 -- WORK_PLAN.md` finds the merge that wrote it.

<!-- Maintained automatically by the Guide triage agent. Manual edits are fine but may be overwritten. -->

<!-- guide:plan-body:start -->
_Generated: 2026-12-03T07:12:13Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#6**: docs: propose target spec record with area/current sizing *(held: champion ratification hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#1**: Ratify the target spec
- **#182**: README: show the layout, regenerated as it changes (commit and DRC state stated) *(held)*

## Important

`loom:important`; taken before unlabelled work.

- **#61**: Check supply continuity and all well ties on the delivered pump geometry
- **#147**: Add a high-voltage variant that supplies the gf180-antifuse program voltage
- **#182**: README: show the layout, regenerated as it changes (commit and DRC state stated) *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#1**: Ratify the target spec
- **#61**: Check supply continuity and all well ties on the delivered pump geometry
- **#147**: Add a high-voltage variant that supplies the gf180-antifuse program voltage
- **#203**: Consolidate duplicated screen-script loading and stand-in ngspice helpers across sim/tests/

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#200**: feat(layout): verify routed supply islands and well ties for signoff
- **#206**: refactor: share one isolated script loader across screen tests

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#6**: docs: propose target spec record with area/current sizing — closes #1 *(held: champion ratification hold)*

## Proposed

Issues carrying `loom:curated`.

- **#1**: Ratify the target spec *(curated)*
- **#57**: Verify the selected pump against each ratified spec row across PVT *(curated)* *(held)*
- **#61**: Check supply continuity and all well ties on the delivered pump geometry *(curated)*
- **#62**: Correct the MIM voltage comparison in the capacitor-model producer *(curated)* *(held)*
- **#144**: Implement an EN-low off state and gate standby current before the Run 3 GDS *(curated)* *(held)*
- **#147**: Add a high-voltage variant that supplies the gf180-antifuse program voltage *(curated)*
- **#182**: README: show the layout, regenerated as it changes (commit and DRC state stated) *(curated)* *(held)*

## Proposed (Architect / Hermit)

_None._

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 1 |
| Very important | 2 |
| Important | 3 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 4 |
| Held, no other bucket | 6 |
| PRs awaiting review | 2 |
| Approved PRs awaiting merge | 1 |
| Curated | 7 |
| Architect / Hermit proposals | 0 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
