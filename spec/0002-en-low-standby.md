# 0002 — EN-low standby current: a gated S11 row for the program-supply charge pump

Status: proposed

Issue: #144. Classification: changes a spec row (S11 gains a gated EN-low bound), so both
the EE review and the market review apply (CLAUDE.md, Ratification). This record amends row
S11 of [`0001-target-spec.md`](https://github.com/2AMLogic/gf180-charge-pump/blob/97586f443446fa9032fce63cb588ce45c51ef927/spec/0001-target-spec.md)
(PR #6 head `97586f4`, as of 2026-11-30); it restates nothing else in that record
and edits none of it. It follows the operator ruling of 2026-11-30 (round `20261130-r22`,
q1): 0001 is ratified as proposed with this follow-up required before the Run 3 GDS.

Every electrical figure below is a committed simulation result at a stated load and corner
([`standby.json`](../sim/active-regulation/records/standby.json), produced by
[`standby.py`](../sim/active-regulation/standby.py) on the batch fleet, ngspice 47,
open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`); the area figures are the first-order model of
[`run3-demo-variant.md`](run3-demo-variant.md). Nothing here was measured on silicon.

## 1. Why a gated row

Row S11 of 0001 is reported, not gated, and records `20.521–68.940 mA` of enabled idle
current at zero load. Its stated reason for not gating efficiency and idle current, a short,
intermittent program pulse, holds only if the block has an off state. The market review of
PR #6 graded the record uncompetitive on exactly that point: public regulated charge pumps
quote shutdown maxima at or under `2 µA`, and the candidate had none. The operator kept S10
and the enabled half of S11 reported; this record adds the gated EN-low half.

## 2. What the cut does

`EN` gated the ring oscillator alone; `regulators.spice` stayed biased from `VIN`. The enabled
idle current is dominated by the oscillator-fed clock drivers and the pump's own recharge:
at nominal the `43.2 mA` input splits into `26.5 mA` through the driver rail,
`15.8 mA` through the output shunt, and `726 µA` of bias (bandgap
`303 µA`, driver error amplifier `182 µA`, shunt error amplifier
`241 µA`). The bias cut removes that `726 µA`; the drivers and the
recharge current were already removed by the oscillator gate.

The cut is applied to the committed candidate by exact-line replacement, so the pinned
parents, every earlier record and the layout record keep their hashes (the full edit list is
in the record's `en_gate` block):

1. A 3.3 V PMOS header (`pfet_03v3`, `24 × 40 µm / 0.28 µm`) switches the sources of the
   bandgap, its OTA tail and both `otan` error amplifiers to a gated rail; the PMOS bodies
   stay on `VIN`, so no body junction is forward-biased when the rail collapses, and a
   `1 MΩ` bleed defines the rail at `0 V`. The header drops `3.6 mV` at nominal.
2. The pass-device gate is pulled to `VIN`, and a series switch opens it from the driver
   error amplifier, so the driver rail is off and the dead amplifier cannot conduct the
   pull-up into the gated rail. Without that switch the pull-up conducted `2.2 mA` to ground
   through the amplifier at nominal (a probe, not a record).
3. Both EN edges are sequenced through an RC on the inverted EN (`470 kΩ`, two MIM units):
   the bias starts before the ring is released, and the ring enable and the driver rail go
   away before the bias does. Without the sequencing the shunt is not ready when the pump
   restarts and VOUT peaks at `6.33 V` at nominal (a probe, not a record).

The netlist change is a proposal measured in simulation. Folding it into
`design/generate_netlist.py` and regenerating the layout is a separate item: the layout record
pins the current design netlist, and the Run 3 GDS is out of this issue's scope.

## 3. VOUT in the EN-low state: discharged

With EN low the output is **discharged, not retained**. The shunt feedback divider
(`32 + 10` squares) drains the `109`-unit reservoir, and the pump's cross-coupled PMOS
devices share the flying banks' charge into it: VOUT falls from `5.01 V` at the
disable edge to `0.613 V–1.27 V` by the end of a `30 µs` EN-low hold (all 135 corners).
Retaining VOUT would need the divider gated as well, and the host does not ask for it: the
program path is a controller-sequenced, one-shot current pulse behind a controller, so the
host raises EN, waits for the S4 window and programs. Every recovery below is therefore a
restart into a discharged or partly discharged reservoir.

## 4. Measurements

Stimulus per deck: EN low at power-up, EN high at `1 µs` (recovery A, reservoir discharged),
EN low at `11 µs` (disable from enabled idle, VOUT precharged), EN high at `41 µs` (recovery B
from the reservoir's EN-low state), to `51 µs`; `I_load = 0` throughout; `0.2 ns` maximum
step. All 135 S9 corners, plus the five sentinel corners re-run at `0.1 ns`.

| Quantity | Nominal (TT/typical/25 °C/3.30 V) | Worst corner | Limit |
|---|---|---|---|
| Disabled standby `I_VDD`, EN low at power-up, settled `0.5–1 µs`, `I_load = 0` | `0.556 nA` | `324 nA` at `ff/typical/ff/ff/125C/3.63V` | proposed `≤ 2 µA` (§5) |
| Disabled standby `I_VDD`, `20–30 µs` after the disable edge, `I_load = 0` | `9.55 nA` | `314 nA` at `ff/ss/ff/ff/125C/3.63V` | reported |
| Largest `I_VDD` anywhere in the `30 µs` EN-low hold | — | `318 nA` | reported |
| Enabled idle `I_VDD`, `9–11 µs` after EN, `I_load = 0` | `43.159 mA` | `4.821 mA–68.97 mA` across the corners | reported (0001 S11) |
| Recovery A: EN edge to VOUT entering `[4.5, 5.5] V`, reservoir discharged | `3.96 µs` | `9.4 µs` at `ss/ss/ss/ss/-40C/2.97V` | S4 `≤ 10 µs` |
| Recovery B: EN edge to VOUT entering `[4.5, 5.5] V`, from the EN-low reservoir | `3.92 µs` | `9.31 µs` at `ss/ss/ss/ss/-40C/2.97V` | S4 `≤ 10 µs` |
| VOUT peak over the whole `51 µs` | `5.21 V` | `5.396 V` at `ss/ff/ss/ss/25C/3.63V` | S8 `≤ 5.5 V` |

- **Standby current**: `135` of 135 corners sit under `1 µA` with EN low at
  power-up and `135` of 135 twenty to thirty microseconds after a disable.
  The current rises with temperature (leakage): `0.354 nA–1.89 nA` at `25 °C`,
  `2.94 nA–324 nA` at `125 °C`. The ratio of the largest standby current to the smallest
  enabled idle current is `6.72e-05`.
- **Enabled idle**: where the driver rail has settled by `9 µs` the cut reproduces the
  committed post-release idle current: every `3.63 V` input within `0.4 %` and the
  nominal corner within `0.02 %`. At corners near dropout the rail loop is still settling in
  this window (`9–11 µs` after EN against the committed `23.5–24 µs`), so those readings are
  lower bounds, by up to `86 %` at `2.97 V` and `40 %` at `3.30 V`. That is a
  window difference, not a circuit one; the settled corners are the like-for-like comparison.
- **Recovery**: S4 passes in `135` of 135 corners for recovery A and `135`
  of 135 for recovery B; the slowest is `9.4 µs` at `ss/ss/ss/ss/-40C/2.97V, 0.60 µs`
  inside the bound, so the sequencing RC leaves little margin at that corner. The
  stay-in-band check samples nested windows ending at the end of each recovery;
  `68` recoveries enter between the last full probe (`5 µs`) and `10 µs` and are
  checked at the window end alone (labelled `end_point` in the record).
- **S8**: `135` of 135 corners keep VOUT at or under `5.5 V` over the whole
  transient, disable and both recoveries included.

## 5. Proposed S11 row

| # | Parameter | Proposed target | Load / corner | Basis |
|---|---|---|---|---|
| S11 | Idle supply current | Enabled idle (`EN` high): **reported** (not gated); this block supplies a short OTP program pulse and is not rated as a continuous converter. Disabled standby (`EN` low): **`I_VDD ≤ 2 µA`**, settled | `I_load = 0`; enabled idle settled with EN high, disabled standby settled with EN low at power-up and after a disable, all 135 S9 cases (report nominal and worst-case corners) | operator direction (enabled idle); this record §4 (standby) |

The bound is justified three ways. By measurement: the worst simulated corner is
`324 nA`, so `2 µA` leaves `6.2×` of margin over the model, and the models are the only
evidence (`1 µA`, the "under 1 µA" shutdown figure issue #144 quoted from the PR #6 market review,
is met `3.1×` over in simulation; silicon leakage at `125 °C` is the risk a gated row must
absorb). By the shared slot: a `2 µA` standby is `0.041 %` of the block's own smallest
enabled idle current, is the shutdown maximum that review cited for comparable regulated
charge pumps, and is a reference, not the basis. The enabled half is `1.49e+04` larger. By the host: the program path needs no retained output, so nothing in the host
requires standby current. S10 and the enabled half of S11 stay reported.

The row rests on a circuit that fails S6, including exceedances the cut itself adds
(`3.697 V` on `xhdr.xt`, `67 mV` over the bound) and deepens (§7). Proposing the row does
not relax S6.

## 6. Area against the minimum demo-size plan (#86)

By the first-order model of [`run3-demo-variant.md`](run3-demo-variant.md) (35 % active
utilization, `42.4 µm` MIM pitch), the cut adds `3721 µm²` of MOS, `2265 µm²` of
poly resistor and `2` MIM units: `0.020698 mm²` in all, all of it in the
unscaled blocks, so the same at the 10 mA baseline and at the demo. The demo core outline
goes from `0.147415 mm²` to `0.168113 mm²`, `14.0 %`; the proposed `≤ 0.20 mm²` S7
bound keeps `0.031887 mm²` of headroom (it had `0.052585 mm²`).
Producer: `python3 sim/active-regulation/standby.py area`.

## 7. S6 in the new transients

Every terminal pair is screened over the whole transient, the disable and both recoveries
included, against the S6 bounds; the record lists every exceedance per corner and splits
them into the ones 0001's S6 row already lists for the candidate and the rest.

- 0001 records that the candidate **fails S6** on forward body-junction bias of the pump's
  `6 V` NMOS (`0.75006–0.97838 V` in all 135 corners) and on the shunt error amplifier's
  `3.3 V` devices at `3.63 V` input. Both classes persist here: `xn1.xm`/`xn2.xm` forward bias
  in `114` of 135 corners (peak `0.723 V`), the shunt amplifier above
  `3.63 V` in `45` corners (peak `3.78 V` on `xsh.xerr.xp2.xt`). Compared class maximum to
  class maximum, the `3.3 V` reverse drain-body peak rises from 0001's `3.64875 V` to
  `3.779650 V` here, a `131 mV` worsening caused by this circuit. The record does not
  measure the mechanism (the deck records only window averages of `v(vbg)`, no minimum or
  maximum), so this record does not state one; it is tracked as follow-up work (§8).
- The new transients also surface classes outside 0001's four pinned signatures. The
  record counts `59` exceedance classes, `55` of them outside those four, and **every one
  of the 135 corners carries at least one of the 55** (`s6_corners_without_unlisted_exceedance`
  is `0`). They include the pump, NAND and ring `6 V` PMOS forward drain-body bias up to
  `0.95 V` (`xp1.xm` in 135 of 135 corners, `xp2.xm` `0.874 V` in 135, `xring2.xp.xm` in 122), which
  0001's row, as pinned here, does not list (it lists the `6 V` NMOS `xn1`/`xn2`), and the
  clock-driver `3.3 V` NMOS forward bias up to `0.63 V` (`xcompout.xn`, 118 corners).
- The cut itself overstresses devices. At the `3.63 V` input its own devices reach
  `3.697 V` (`xhdr.xt`, 39 corners; `xdrv.xsw.xt` `|Vds|` `3.693 V`, 45 corners), `67 mV`
  over the `3.63 V` bound. A topology that meets its target by exceeding a rating is a
  failing result: the S11 standby row rests on a circuit that fails S6, and this record
  neither claims nor depends on an S6 pass.
- Halved step: the five sentinel corners re-run at `0.1 ns` on the same engine move the
  largest S6 ratio by at most `0.0039`, the VOUT peak by at most `0.23 mV` and
  the standby current by at most `0.0361 nA` (record `convergence` block).

## 8. Not verified here

Silicon leakage at `125 °C` is a model; the `2 µA` bound is proposed against the pinned
models and should be re-read on the first diced slot. Ring and undershoot containment on the gated rail, the `v(vbg)` minimum/maximum
measurement that would settle the excursion mechanism, and the S6 exceedances above are
unresolved and tracked as a separate follow-up issue (#155). The cut is not yet in
`design/generate_netlist.py` or the layout (§2). Enabled idle is read before the driver-rail
loop settles at corners near dropout (§4). The slowest recovery is `9.4 µs` against the
`10 µs` S4 bound (§4); a thinner sequencing RC was not re-run. Recoveries entering between
`5 µs` and `10 µs` are checked for staying in band at the window end alone (§4). An EN-low
power-up with a slow `VIN` ramp and an EN glitch shorter than the RC were not simulated.

## Reproduce

    python3 sim/active-regulation/standby.py render /tmp/pump-standby
    klt sim /tmp/pump-standby/request.json --backend batch --wait-for-capacity 600 \
        --max-units-per-job 4 -o /tmp/pump-standby/run --report-out /tmp/pump-standby/run/report.json
    python3 sim/active-regulation/standby.py collect /tmp/pump-standby/run

A `batch_no_capacity` refusal is retried for the units that did not place:
`render DIR --skip-run RUN` then `collect RUN DIR`. One corner may run locally as a probe
(`probe --vin 3.3`); the grid never does.

## 9. Gated-rail excursions: mechanism and a containment attempt (#155)

This section supersedes §7's "the record does not measure the mechanism" and §8's open item. It
does not edit them: [`standby.json`](../sim/active-regulation/records/standby.json) and its logs stay as
evidence, and the two records below are later records that say why. Both re-run the same 135-corner
plan and five `0.1 ns` sentinels on the batch fleet with whole-transient `meas tran` minimum and maximum of
`v(vbg)`, the driver error-amplifier output (`xdrv.apg`), the pass gate (`xdrv.pg`) and the shunt
error-amplifier output (`xsh.gate`), over `0` to `51 µs` and per EN edge (power-up and recovery A,
disable, recovery B). [`standby-measured.json`](../sim/active-regulation/records/standby-measured.json) is the cut of
§2 **unchanged**: its `s6_exceedances` block equals `standby.json`'s, so the added measurements do not
perturb it. [`standby-clamped.json`](../sim/active-regulation/records/standby-clamped.json) is the containment attempt below.

### Mechanism (unchanged cut, `standby-measured.json`, zero load)

- **The gated rail undershoots ground on the two enable edges.** `v(vbg)` reaches **-67.1 mV below ground**
  (`ss/ff/ss/ss/-40C/3.63V`), on the power-up and recovery-B edges only; on the disable edge it stays at or
  above `0.1 mV`. The `xhdr` header's `|Vds|` is `VIN - v(vbg)`, so `3.63 V + 67.1 mV = 3.6971 V`:
  the recorded `xhdr.xt` peak of `3.6971 V` is this undershoot. The data fix the edge and the node, not the path; the header gate falling through its
  `960 µm` gate capacitance into the near-floating rail is the consistent reading, not isolated by a separate measurement.
- **The shunt amplifier's output undershoots at the disable edge.** `v(xsh.gate)` reaches **-149.7 mV**
  (`-149.65 mV` at `ss/ss/ss/ss/125C/3.63V`) in the disable window, as the rail collapses
  under it (the gate-to-output compensation capacitor following a falling VOUT is the consistent reading; not isolated). The amplifier's `xp2` drain-body bias is `VIN` minus that,
  `3.63 V + 149.65 mV = 3.77965 V`: this is the `3.779650 V` of §7, and
  the whole `131 mV` the cut adds to 0001's `3.64875 V`.
- **The pass gate overshoots VIN on power-up.** `v(xdrv.pg)` reaches `3.683 V` (`typical/ff/typical/typical/125C/3.63V`) on the two enable edges only (`3.63 V` on the disable edge); charge injection from the pull-up
  device `xpup` turning off with its gate rising is the consistent reading, not isolated. At `ss/ff/ss/ss/-40C/3.63V`, where `v(xdrv.pg)` peaks at `3.6736 V` and the amplifier output `v(xdrv.apg)` reaches
  `-20.5 mV` below ground, the series switch `xsw` sees the `3.6925 V` `|Vds|` peak of §7.

### Containment attempt (`standby-clamped.json`)

Three changes to the cut (`CLAMPED_*` in `standby.py`), none touching the pinned parents: a `6 V` NMOS clamp `xclp` from the gated rail to
ground, held on by the inverted EN, so the rail cannot be coupled below ground by the header edge; the series
switch `xsw` becomes a `6 V` PMOS (`40 µm`, four fingers) so the pass-gate overshoot is inside its rating; and a `6 V` NMOS clamp `xclg`
on the shunt amplifier output, released with the early EN edge (`en_n0`). Two variants were rejected on the way, from unrecorded single-corner
zero-load runs on the fleet: releasing `xclg` with the late `en_n` leaves the shunt not ready when the
pump restarts (S8 failed); a `20 µm` two-finger `6 V` switch fails S4 recovery A at `ss/ss/ss/ss/-40C/2.97V` (the output
enters the band at `50 µs`).

What it contains, against the unchanged cut:

| Device / net | Unchanged cut | With the clamps | Bound |
|---|---|---|---|
| `v(vbg)` minimum | -67.1 mV | -45.7 µV | 0 V |
| `xhdr.xt` `\|Vds\|`/`\|Vdb\|` peak | `3.6971 V` in 39 corners | `3.630046 V` in 45 corners | 3.63 V |
| `xdrv.xsw` `\|Vds\|` peak | `3.6925 V` in 45 corners | no exceedance (`6 V` device) | 3.63 V (6 V) |
| `xsh.xerr.xp2.xt` drain-body peak | `3.7797 V` | `3.6864 V` | 3.63 V (0001: 3.64875 V) |

**S6 is still failed, and the clamps move excursions rather than remove them.** The residual on `xhdr` is
`46 µV` over the bound, in `45` corners (the rail still dips `46 µV`
below ground while the clamp releases), and the bound is exact, so a reduced exceedance is not a pass. The shunt amplifier output still undershoots on recovery B (`up_b`, while `disable` stays at or above `-1.4 mV`):
`-60.1 mV` worst-case at `ss/ss/ss/ss/125C/2.97V` (no S6 exceedance at `2.97 V`), and `-56.4 mV` at
`ss/ss/ss/ss/125C/3.63V`, setting the `xsh.xerr.xp2.xt` drain-body peak of `3.6864 V` (`37.6 mV` above 0001's class maximum
of `3.64875 V`). Holding the rail at ground pushes the undershoot into the blocks hanging on it:

- driver error amplifier output `-80.5 mV` (was `-20.5 mV`): `xdrv.xerr.xp2.xt` drain-body
  `3.7105 V` (was `3.6505 V`) and `xdrv.xerr.xp1.xt`
  `3.7034 V` in `26` corners (was `3.6319 V` in `6`);
- the bandgap: `xref.xp1.xt` drain-body **`4.0775 V`** in `27` corners, which the unchanged cut does not exceed, and
  `xref.xctl.xp2.xt` `3.8161 V` (was `3.7606 V`).

The `6 V` PMOS drain-body forward bias is reported either way: `xp1.xm` `0.951 V` in `135` of 135 corners
(unchanged cut `0.950 V`), bound `0.30 V`; the clamps do not touch it. The record counts `57` exceedance classes (`59` unchanged).

The clamps are therefore **not adopted** as the proposed cut, and no S6 pass is claimed for either circuit. They are kept as evidence of what the lever does.

### What the clamped circuit does not regress

| Check | Unchanged cut | With the clamps | Bound |
|---|---|---|---|
| Disabled standby `I_VDD`, worst of 135 (cold / warm) | `324.2` / `313.7 nA` | `327.3` / `318.3 nA` | 2 µA (proposed S11) |
| Slowest recovery A / B into the 4.5 V band | `9.40` / `9.31 µs` | `9.69` / `9.57 µs` | 10 µs (S4), `135` / `135` of 135 stay in band |
| VOUT peak over the transient, zero load (worst corner `ss/ff/ss/ss/25C/3.63V`) | `5.396 V` | `5.397 V` | 5.5 V (S8), `135` of 135 pass |

The slowest recovery is `309 ns` inside S4, the thinnest margin of any row here. Halved step, same engine, five sentinels: the largest S6 ratio moves by at most
`0.0048`, the VOUT peak by at most `0.17 mV`.
Area: `0.023033 mm²` added, the demo core `0.170448 mm²` against the proposed `0.20 mm²` S7 bound.

Not verified: the clamp release timing against the `RC` at corners the five sentinels do not cover; any
Monte Carlo spread; a clamp on the bandgap's own nodes. Nothing here relaxes an S6 bound.

Producers: `python3 sim/active-regulation/standby.py render DIR --variant measured|clamped`, the `klt sim` command of *Reproduce*, then
`collect RUN --variant measured|clamped`.
