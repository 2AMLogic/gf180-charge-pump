# Work Plan

Backlog snapshot from current GitHub label state, maintained by the Guide role.

The body below is a snapshot of GitHub label state as of the last merged docs-maintenance PR — it may lag live labels until the next one merges. The `_Generated:` stamp at the top of the generated region dates the snapshot; `git log -1 -- WORK_PLAN.md` finds the merge that wrote it.

<!-- Maintained automatically by the Guide triage agent. Manual edits are fine but may be overwritten. -->

<!-- guide:plan-body:start -->
_Generated: 2026-11-30T04:22:50Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#81**: chore: resync installed Loom surfaces *(held: champion merge-risk hold)*
- **#80**: chore(loom): resync installed Loom to v0.20.43 *(held: champion merge-risk hold)*
- **#6**: docs: propose target spec record with area/current sizing *(held: champion ratification hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#1**: Ratify the target spec

## Important

`loom:important`; taken before unlabelled work.

- **#72**: Resync installed Loom scripts: config-resolver argv bug breaks create-pr.sh

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#1**: Ratify the target spec
- **#55**: Run the GF180 DRC deck on the pump stream and record rule coverage
- **#72**: Resync installed Loom scripts: config-resolver argv bug breaks create-pr.sh
- **#114**: Layout generator draws the 1 kΩ/□ poly resistors with the plain ppolyf_u PCell, so they extract as 350 Ω/□ devices
- **#121**: check:ci omits CI's skip-gating (REQUIRE_SIM=1 + fail-on-skip), so a box without ngspice/PDK can report success

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

_None._

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#6**: docs: propose target spec record with area/current sizing — closes #1 *(held: champion ratification hold)*
- **#80**: chore(loom): resync installed Loom to v0.20.43 — closes #72 *(held: champion merge-risk hold)*
- **#81**: chore: resync installed Loom surfaces *(held: champion merge-risk hold)*
- **#127**: fix: make check:ci fail on skipped tests like the CI workflow — closes #121

## Proposed

Issues carrying `loom:curated`.

- **#1**: Ratify the target spec *(curated)*
- **#55**: Run the GF180 DRC deck on the pump stream and record rule coverage *(curated)*
- **#56**: Compare the extracted pump connectivity against its design netlist *(curated)* *(held)*
- **#57**: Verify the selected pump against each ratified spec row across PVT *(curated)* *(held)*
- **#62**: Correct the MIM voltage comparison in the capacitor-model producer *(curated)* *(held)*
- **#72**: Resync installed Loom scripts: config-resolver argv bug breaks create-pr.sh *(curated)*
- **#114**: Layout generator draws the 1 kΩ/□ poly resistors with the plain ppolyf_u PCell, so they extract as 350 Ω/□ devices *(curated)*
- **#121**: check:ci omits CI's skip-gating (REQUIRE_SIM=1 + fail-on-skip), so a box without ngspice/PDK can report success *(curated)*

## Proposed (Architect / Hermit)

_None._

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 3 |
| Very important | 1 |
| Important | 1 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 5 |
| Held, no other bucket | 11 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 4 |
| Curated | 8 |
| Architect / Hermit proposals | 0 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
