# Roadmap

This repository is an open-source canary block: a charge pump on the gf180mcu
open PDK, designed and verified by AI agents, that raises a 3.3 V core supply
to a programming supply for on-die one-time-programmable cells. It carries two
designs: a 5 V reference pump (draft target 5.0 V ±10% at ≥ 10 mA) and a
three-stage high-voltage pump on the 10 V devices, ruled the Run 3 standalone
demonstrator against 8.0–9.0 V at 0.25 mA. The work drives toward a
ratified spec whose every row is verified under load, at the worst corner,
inside device ratings, on extracted parasitics, and from there to the T1
checklist and silicon measurement. Its second job is to file every
klayout-tools friction it meets as a generic issue against the tool.

Status as of 2026-12-21, `main` @ `12d0316`. This file orders the work. It is
not evidence: the results of record live in [`README.md`](README.md),
[`spec/`](spec/README.md), [`design/`](design/topology-selection-hv.md),
[`layout/`](layout/README.md), [`layout/hv/`](layout/hv/README.md),
[`sim/`](sim/README.md) and [`signoff/`](signoff/README.md). `WORK_PLAN.md` is
a generated snapshot of the tracker, not direction.

## Where it stands

- **5 V reference pump.** Design stage `layout-DRC-LVS-clean` at 0.580744 mm²
  including five pads; whole-block LVS pairs 564 devices, 39 nets and five
  pins, and the curated DRC deck reports zero violations. The native PDK deck
  and extracted-parasitic verification are pending
  ([README §Status](README.md#status), [layout records](layout/README.md)).
- **High-voltage pump.** The routed `CHARGE_PUMP_HV` macro is on `main`:
  831.31 × 1014.03 µm including five pads, foundry and project LVS matching
  455 devices, 56 nets and five pins. Precheck 1.8.2 reports six PFET markers
  (`DF.13_MV`, `MDN.17`) that the proposed foundry rule correction clears
  ([layout/hv](layout/hv/README.md), [precheck](layout/hv/precheck/README.md)).
- **HV electrical results, with routed capacitance and ideal conductors.**
  Four of five corners hold 8.0–9.0 V at 250 µA; low line reaches 7.96753 V.
  The forward body junction reaches 0.98514 V against 0.30 V. The loaded
  voltage with physical wire resistance is unverified
  ([layout/hv §Five corners](layout/hv/README.md#five-corners-with-routed-capacitance)).
- **Spec.** Every record in [`spec/`](spec/README.md) is `Status: proposed`;
  nothing is ratified. The operator ruled on 2026-12-05 that the Run 3 limits
  stay in the rows and the measured misses are recorded as disclosed FAILs
  (#147). The ratification PR for those rows is open (#262).
- **Signoff.** The committed grader report counts 7 of 11 T1 items met (1–4
  and 9–11) with no tier awarded; items 5–8 are unmet
  ([report](signoff/block-manifest.signoff.json), tracker #3).
- **Silicon.** None. [`measurements/`](measurements/README.md) is empty until
  tape-out.

## Now

- **#271 — repair the stage-1 shunt so HV2 holds at `ff`, 125 °C, 3.63 V.**
  Nothing is landed. Three records stand behind the repair, and they say
  different things:
  - **The single-change trials miss.** The series diodes alone break the
    6.0 V plate class at cold start (6.09455 V at `fs`, −40 °C), and added
    clock drive alone leaves the `ff`, 125 °C, 3.63 V hold at
    7.93072–8.19094 V at 250 µA, under the 8.0 V floor
    ([shunt-drive probes](layout/hv/probes/shunt-drive/README.md)).
  - **The combined `repair` circuit clears the corner on the edited landed
    extraction.** As netlist edits on the landed macro's routed capacitance,
    with ideal conductors, it holds 8.14209–8.40386 V at 250 µA over the
    whole 10–20 µs hold at `ff`, 125 °C, 3.63 V on the 24 µs deck, with zero
    reverse exceedances in that run
    ([shunt-repair probes](layout/hv/probes/shunt-repair/README.md#the-24-µs-deck)).
  - **The staged repair macro clears the corner on its own extraction.** It
    holds 8.14748–8.40656 V at 250 µA over the whole 10–20 µs hold at `ff`,
    125 °C, 3.63 V, with zero reverse exceedances. Its quarter-slot precheck
    fails on the landed die's six disclosed PFET markers and no others. Its
    nine corners hold 8.09258–8.75048 V at 250 µA with zero reverse
    exceedances, and its charged shutdown passes at the five sentinels. Its
    42-case schematic sweep has no bound record, and its HV5 loads have not
    returned
    ([staged macro](layout/hv/experiments/shunt-repair/README.md#what-this-record-does-not-show)).

  The operator chose this circuit, the `diode` option, on 2026-12-22, on the
  condition that it shows the fast-hot corner on its own extraction, which it does
  ([ruling](design/topology-selection-hv.md#the-operator-chooses-diode-2026-12-22)).
  Its 62:10 output divider is proposed in
  [`spec/0006`](spec/0006-hv-output-divider.md). The missing cases are the work to
  pick up; landing the circuit then means generator, layout, DRC, LVS,
  precheck, re-extraction and the nine-corner output and stress screens.
- **#147 / PR #262 — ratify the Run 3 HV rows.** `spec/hv-variant.md` (HV1–HV9)
  and `spec/0004-hv-stress-screen-corners.md` (D1–D3), with disclosed FAILs on
  HV2, HV6 and D2. Approved by Judge; it waits on the reviews and ratification
  listed under Blocked.
- **#152 / PR #329 — fold the EN-low bias cut into the 5 V generator.** The PR
  regenerates the 5 V design netlist. The records bound to that netlist go
  stale with it: the topology-comparison record, the layout record and the
  item 1 attestation pin its hash, and the 5 V stream generated from it is
  what items 2–4 and 11 bind. Hash-bound records that do not derive from that
  netlist, such as the item 9 bench and item 10 hygiene inventories, are
  outside the change. The PR cannot go green without a scope ruling (see
  Blocked).

## Next

T1 items 5–8, in the order the tracker (#3) gives them. The order cannot be
worked yet: it waits on the design of record for the tier request (open
direction question 2). The met items 1–4 and 11 bind the 5 V pump's netlist
and stream ([item 2 inventory](signoff/item2.json)), while #57 and #58 were
re-scoped to the HV schematic. #59 extracts the exact stream item 2 publishes
and #60 reports from #57 and #59, so worked as listed today the items would
pair a 5 V layout with HV measurements in one tier report.

Whichever pump is selected, the layout, the extraction and the final
characterization refer to one design revision, the one #57 verifies.

- **If the HV pump is selected**, that revision includes the layout changes
  still owed. The stage-1 repair (#271) changes the macro, and so does D2: the
  spec sizes the reference bypass at 64 units and the landed macro has eight,
  and design signoff needs the 100 mV margin verified at all nine corners on a
  re-extracted 64-unit layout (PR #262). The HV stream at that revision is
  then the one item 2 binds and #59 extracts.
- **If the 5 V pump is selected**, the met items already describe it, #57 and
  #58 as re-scoped do not, and its rows are unratified and amend a record
  that is not on `main` (open direction question 3).

1. **#57 — item 5.** Verify the pump of record against each ratified row at
   that row's own ratified conditions, not one corner count for every row. In
   the HV rows as PR #262 proposes them, D1 gives HV6 nine corners and D3 gives
   HV2, HV3, HV5 and HV7 nine; HV4 and HV8 keep their five sentinel corners;
   HV1 and HV9 have no corner set (input range, reported area). A five-corner
   result satisfies a five-corner row. Record HV2 and HV6 as `fail` with the
   measured worst case, never omitted.
2. **#58 — item 6.** Statistical coverage. The grader accepts no analog
   `not_applicable` form, so this needs Monte Carlo evidence or stays a gap.
3. **#59 — item 7.** Rerun performance and stress on parasitics extracted
   from the stream item 2 binds, at the revision #57 verified. This is where
   the unverified wire-resistance result has to be settled: the one loaded
   run with a resistance model was measured on the macro before the reference
   bypass landed and was not re-extracted for the current macro, and the
   resistance-graph extraction recorded with it fell back on all 56 nets
   ([layout/hv §Routed interconnect](layout/hv/README.md#routed-interconnect-at-250-µa)).
4. **#60 — item 8.** The regenerable per-row characterization report, from
   the #57 and #59 records of that same revision.
5. **#3.** Request the operator's Bronze decision once the above are on `main`
   for the one design of record.

## Later

- **The antifuse C1 integration contract**: 9.50–9.70 V at ≤ 10 µA inside
  0.030 mm² when the VPP pad is removed. It is recorded as a later-run
  integration target, not a Run 3 row, and needs a new design decision (#147,
  [`spec/hv-variant.md` §2](spec/hv-variant.md)). The landed macro is
  0.842973 mm².
- **Sharing an external VPP pin.** The disabled pump sinks 34.82 mA at 10 V
  against a 50 µA budget, so sharing needs isolation
  ([external-vpp probe](layout/hv/probes/external-vpp)).
- **HV gated standby** (record [`0005`](spec/0005-hv-standby.md)): the EN-low
  cut exists as a generator patch beside the netlist and is not landed.
- **5 V stretch rows**: tight regulation and programmable output remain
  stretch goals ([README](README.md#status)).
- **Silicon characterization** into `measurements/` after tape-out.

## Blocked and waiting

- **PR #262** waits on distinct EE and market reviews of its current head, then
  operator ratification and a green `2am/ratification` status. A new push
  restarts the reviews ([CLAUDE.md](CLAUDE.md)).
- **#57, #58, #59, #60** wait on #262: there are no ratified rows to verify
  against until it merges. They also wait on the design of record for the
  tier request (open direction question 2): #57 and #58 target the HV
  schematic while the stream item 2 binds is the 5 V one, and #59 and #60
  need one design revision across all of them. #59 also waits on #57, and #60
  on #57 and #59. If the HV pump is selected, #59 and #60 further wait on the
  layout changes of #271 and D2, which move that revision.
- **#210** waits on no decision about which pump Run 3 carries or about the
  stress limits. Both are made. It waits on execution and ratification:
  - **The record of the December 10 precheck checkpoint.** The operator ruled
    on 2026-12-05 that Run 3 keeps the HV pump
    ([ruling](https://github.com/2AMLogic/gf180-charge-pump/issues/210#issuecomment-7431882809)).
    If the foundry rule correction had merged and the shuttle precheck had
    adopted it by December 10, the submission is verified against that
    published deck. If not, a waiver limited to `DF.13_MV` and `MDN.17` is
    requested. A fallback to the 5 V pump is not one of the paths, and only an
    official precheck pass or a granted waiver counts as precheck success.
    Which path was taken, and its result, is not recorded (open direction
    question 1).
  - **Placement on the shared Run 3 die.** The operator direction of
    2026-12-06 made this block third priority on that die, placed only if
    space and pads remain. This repository's deliverable is a DRC- and
    LVS-clean macro at a pinned commit with its pad needs; the die's frame,
    pad table, routing and precheck belong to the shared-die assembly
    ([direction](https://github.com/2AMLogic/gf180-charge-pump/issues/210#issuecomment-7451752654)).
    Whether the die was submitted with the HV macro on it is not recorded
    either.
  - **The ratified Run 3 rows** (PR #262, above).

  The stress disposition is not on that list. It was given on 2026-12-05
  (#147): the limits stay and the measured misses are disclosed FAILs. It did
  not waive the verification. Full qualification is still required before
  design signoff (#147), and the work toward it is under Now and Next: the
  #271 repair with its nine-corner output and stress screens, the D2 margin on
  a re-extracted 64-unit layout, and the loaded result with physical wire
  resistance. The `VOUT` pad path also waits on the HV pad decision
  ([README §High-voltage pump](README.md#high-voltage-pump-10-v-devices-run-3)).
- **PR #329** waits on an operator scope ruling: whether to split the generator
  change from the regeneration of records, layout and signoff.
- **#3** stays blocked by convention until the tier award is requested.
- **#45** is an auto-maintained digest, not a work item.

## Not planned

- **Relaxing a spec row to make a result pass.** Misses are recorded as
  disclosed FAILs against unchanged limits ([CLAUDE.md](CLAUDE.md), #147).
- **Quoting an output without its load and corner**, or reaching one by
  exceeding a device rating: that is a failing result ([CLAUDE.md](CLAUDE.md)).
- **Fake MVSD geometry** to clear the precheck markers; the operator prohibits
  it (#210).
- **Placing the unmodified `nfet_10v0_asym` PCell** without a decision record
  ([CLAUDE.md](CLAUDE.md)).
- **The independently pumped PMOS-well experiment for tapeout.** Foundry rule
  DF.15b blocks it ([layout/hv](layout/hv/README.md)).
- **Describing downstream applications.** The only framing is a programming
  supply for on-die OTP cells ([CLAUDE.md](CLAUDE.md)).

## Open direction questions

1. How was the December 10 precheck checkpoint on #210 carried out, and was the Run 3 die submitted on the December 16 date with the HV macro on it? The 2026-12-05 ruling kept the HV pump and fixed the two paths: verify against the published deck if it had adopted the foundry fix, otherwise request a waiver limited to `DF.13_MV` and `MDN.17`. The question is which deck the submission passed, or whether the waiver was requested and granted. The 2026-12-06 direction made placement on the shared die conditional on space and pads, so it is also whether the macro was placed. Nothing on `main` or on #210 records either outcome.
2. Which pump is the design of record for the T1 tier request on #3? Issues #57 and #58 were re-scoped to the HV rows, but the signoff manifest, the README Status fields and the four met layout items all describe the 5 V pump. The T1 order under Next waits on this answer.
3. Is the 5 V 10 mA target spec retired or only parked? Issue #1 was closed as superseded by an auto-selected option that its own text says is not an operator ruling, while records `0002`, `0003` and `run3-demo-variant.md` still amend a record `0001` that is not on `main`, and #152 is still being built.
4. Is the antifuse C1 contract (9.50–9.70 V at ≤ 10 µA in 0.030 mm²) the next design this repository should start, and for which run, or does it stay a recorded target until Run 3 results exist?
5. For T1 item 6 (#58), should statistical rows be added to the HV spec by a ratified decision record with Monte Carlo evidence, or is item 6 to be declared a gap?
