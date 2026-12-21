# Work Plan

Backlog snapshot from current GitHub label state, maintained by the Guide role.

The body below is a snapshot of GitHub label state as of the last merged docs-maintenance PR — it may lag live labels until the next one merges. The `_Generated:` stamp at the top of the generated region dates the snapshot; `git log -1 -- WORK_PLAN.md` finds the merge that wrote it.

<!-- Maintained automatically by the Guide triage agent. Manual edits are fine but may be overwritten. -->

<!-- guide:plan-body:start -->
_Generated: 2026-12-21T16:46:30Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#262**: docs(spec): record Run 3 HV demonstrator rows and disclosed FAILs *(held: champion merge-risk hold (ratification evidence missing at e397c44))*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

_None._

## Important

`loom:important`; taken before unlabelled work.

- **#147**: Add a high-voltage variant that supplies the gf180-antifuse program voltage
- **#210**: Run 3: lay out the high-voltage pump on the 10 V devices through DRC, LVS and precheck *(held)*
- **#271**: HV2: at ff, 125 C, 3.63 V the 250 uA hold settles 180 mV under the 8.0 V floor
- **#339**: Resolve the pinned PDK install when a host holds more than one

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

- **#338**: Use the staged measurements file for shunt-repair fleet replay

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#147**: Add a high-voltage variant that supplies the gf180-antifuse program voltage
- **#152**: Fold the EN-low bias cut into design/generate_netlist.py and regenerate the layout
- **#271**: HV2: at ff, 125 C, 3.63 V the 250 uA hold settles 180 mV under the 8.0 V floor

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#336**: docs: write the roadmap

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#262**: docs(spec): record Run 3 HV demonstrator rows and disclosed FAILs *(held: champion merge-risk hold (ratification evidence missing at e397c44))*

## Proposed

Issues carrying `loom:curated`.

- **#147**: Add a high-voltage variant that supplies the gf180-antifuse program voltage *(curated)*
- **#152**: Fold the EN-low bias cut into design/generate_netlist.py and regenerate the layout *(curated)*
- **#210**: Run 3: lay out the high-voltage pump on the 10 V devices through DRC, LVS and precheck *(curated)* *(held)*
- **#271**: HV2: at ff, 125 C, 3.63 V the 250 uA hold settles 180 mV under the 8.0 V floor *(curated)*

## Proposed (Architect / Hermit)

- **#339**: Resolve the pinned PDK install when a host holds more than one *(architect)*
- **#340**: State the closure of issue #1 in the README and the spec index *(architect)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 1 |
| Very important | 0 |
| Important | 4 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 1 |
| In Progress (`loom:building`) | 3 |
| Held, no other bucket | 6 |
| PRs awaiting review | 1 |
| Approved PRs awaiting merge | 1 |
| Curated | 4 |
| Architect / Hermit proposals | 2 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
