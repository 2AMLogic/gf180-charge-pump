# Work Plan

Backlog snapshot from current GitHub label state, maintained by the Guide role.

The body below is a snapshot of GitHub label state as of the last merged docs-maintenance PR — it may lag live labels until the next one merges. The `_Generated:` stamp at the top of the generated region dates the snapshot; `git log -1 -- WORK_PLAN.md` finds the merge that wrote it.

<!-- Maintained automatically by the Guide triage agent. Manual edits are fine but may be overwritten. -->

<!-- guide:plan-body:start -->
_Generated: 2026-12-03T04:42:45Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#6**: docs: propose target spec record with area/current sizing *(held: champion ratification hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#1**: Ratify the target spec
- **#115**: Draw well taps, guard rings and supply rails in the charge-pump layout generator

## Important

`loom:important`; taken before unlabelled work.

- **#61**: Check supply continuity and all well ties on the delivered pump geometry
- **#122**: Revalidate the LVS negative controls before a clean verdict rests on them
- **#147**: Add a high-voltage variant that supplies the gf180-antifuse program voltage

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

- **#115**: Draw well taps, guard rings and supply rails in the charge-pump layout generator

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#1**: Ratify the target spec
- **#61**: Check supply continuity and all well ties on the delivered pump geometry
- **#122**: Revalidate the LVS negative controls before a clean verdict rests on them
- **#147**: Add a high-voltage variant that supplies the gf180-antifuse program voltage

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

_None._

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#6**: docs: propose target spec record with area/current sizing — closes #1 *(held: champion ratification hold)*
- **#195**: fix(lvs): detect renamed pins and lost anchors on clean cells — closes #122

## Proposed

Issues carrying `loom:curated`.

- **#1**: Ratify the target spec *(curated)*
- **#56**: Compare the extracted pump connectivity against its design netlist *(curated)* *(held)*
- **#57**: Verify the selected pump against each ratified spec row across PVT *(curated)* *(held)*
- **#61**: Check supply continuity and all well ties on the delivered pump geometry *(curated)*
- **#62**: Correct the MIM voltage comparison in the capacitor-model producer *(curated)* *(held)*
- **#115**: Draw well taps, guard rings and supply rails in the charge-pump layout generator *(curated)*
- **#122**: Revalidate the LVS negative controls before a clean verdict rests on them *(curated)*
- **#144**: Implement an EN-low off state and gate standby current before the Run 3 GDS *(curated)* *(held)*
- **#147**: Add a high-voltage variant that supplies the gf180-antifuse program voltage *(curated)*

## Proposed (Architect / Hermit)

- **#188**: Remove frozen pre-migration parser copies from sim/tests/test_ngspice_screen.py (~190 LOC) *(hermit)*
- **#197**: Split sim/tests/test_layout.py (1,138 lines) into sibling layout, toolchain-pin, and DRC test modules and unify fake_klt *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 1 |
| Very important | 2 |
| Important | 3 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 1 |
| In Progress (`loom:building`) | 4 |
| Held, no other bucket | 7 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 2 |
| Curated | 9 |
| Architect / Hermit proposals | 2 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
