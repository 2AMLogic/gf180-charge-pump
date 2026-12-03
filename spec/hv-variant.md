# hv-variant — A high-voltage charge-pump variant for the antifuse program voltage

Status: proposed

Issue: #147. Classification: **adds spec rows** (the variant's own HV1–HV9) and
changes none of the 5 V rows of
[`0001-target-spec.md`](https://github.com/2AMLogic/gf180-charge-pump/blob/97586f443446fa9032fce63cb588ce45c51ef927/spec/0001-target-spec.md)
(PR #6 head `97586f4`) or of `run3-demo-variant.md`; both the EE review and
the market review apply (CLAUDE.md, Ratification). Design evidence:
[`design/topology-selection-hv.md`](../design/topology-selection-hv.md).
The 60:10 output divider has a nominal forced-output probe. Verification of
HV2–HV8 at the specified loads and corners awaits its fleet matrix. The
previous 70:10 matrix at `dfb683c` remains available with its raw logs and
is identified below. Both use ngspice 47 and open_pdks
`f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`. The area estimate uses the
first-order model in `run3-demo-variant.md`.

## 1. What this record proposes

A second pump beside the 5 V design, `design/charge_pump_hv.spice`, sharing
its generator, bandgap, driver-rail LDO, error amplifier, oscillator and
clock drivers, targeting **8.0–9.0 V at 0.25 mA** so the gf180-antifuse Run 3
demo can generate its program voltage on die and drop the dedicated pads. The
5 V netlist, its record and its rows are byte-unchanged.

## 2. Target source

The requirement (gf180-antifuse#637) had not landed when this was sized. The
figures in circulation disagree: issue #147 quotes 10 V from gf180-antifuse#599's
plate-line-driven estimate; #599's body assumes `V_bd = 8.0 V` and programs at
1.0–1.1 times that, 8.0–8.8 V. This record **sizes to the 8 V figure with
margin and parametrises the target** (`HV['target_v']`, 8.5 V, used to size the output divider at the nominal reference): a changed figure is a re-run of the matrix,
not a redesign, inside 8.0–9.0 V. The 10 V figure at line needs a fourth stage
(design record, "What must be redone if the target moves"). The antifuse access
device's rating is an input this record does not guess: the clamp ceiling is
proposed at 9.5 V and must be re-read against #637.

The load is 0.25 mA, a quarter of the demo's estimated 1 mA ballast current
("well under 1 mA", issue #147); the whole 0.1–1.0 mA load line is recorded.

## 3. Topology and the `*_10v0_asym` justification

A three-stage cascade of cross-coupled doublers on one clock: the 5 V core
(6 V devices) feeding two all-PMOS stages on `pfet_10v0_asym` with their wells
on the stage output, a shunt on the intermediate node (a 5 V tap) and a
cascoded, 10 V-class shunt on the output. The upper stages are all-PMOS because
every 10 V device's gate is a 6 V-class oxide (14.0 / 15.7 nm) and an NMOS
switch above about 4.5 V needs a gate above that; the input-side PMOS takes its
gate from the previous stage's flying plate of the same phase. The design record
lists the three alternatives rejected on that bound.

**`nfet_10v0_asym` / `pfet_10v0_asym` are used** in the upper stages and the
output clamp because they are the only 10 V-class devices in the pinned PDK
(`smbb000149.ngspice`); a 6 V device cannot hold `v2` or VOUT. The CLAUDE.md
ruling on the `nfet_10v0_asym` PCell concerns known native-DRC findings inside
the unmodified PCell: layout follows under #113/#115/#117, and the layout record
must carry that decision before any PCell is placed. No rating is assumed for
these devices: the PDK carries no numeric rating, so the drain bound (10.0 V)
and the gate bound (6.0 V, from the oxide) are **name-plates, unconfirmed**, and
§6 reports them as such.

## 4. Proposed rows

HV2–HV8 are the acceptance criteria for the new divider. The numerical results
in §5 and §6 came from the earlier 70:10 design. The area in HV9 and §7 is
calculated for the 60:10 design.

| # | Parameter | Proposed target | Load / corner | Basis |
|---|---|---|---|---|
| HV1 | Input range | 2.97–3.63 V (the 5 V S1 range) | — | shared input, shared periphery with the 5 V design |
| HV2 | Output voltage band | **8.0–9.0 V** over the loaded hold, 1 ns edges included | **0.25 mA**; five sentinel corners (`nominal`, `low_line`, `release`, `high_cold`, `high_hot`) | gf180-antifuse#599 `V_bd = 8.0 V` at 1.0–1.1 ×; 60:10 whole-hold measurements pending |
| HV3 | Output ceiling | **VOUT ≤ 9.5 V** anywhere in the transient, zero load before breakdown included | 0 A to 0.25 mA, all five sentinels; 60:10 divider, ideal balance at 7 × ref | forced-output nominal probe draws 0.5 mA at 8.350 V; release peak and corner margin pending. The access-device rating comes from #637 |
| HV4 | Enable time | **≤ 10 µs** from the EN half-supply crossing to VOUT entering the band, reservoirs discharged | zero load, five sentinels | the 5 V S4 row; measured 0.147–0.338 µs |
| HV5 | Load line | **reported**: settled VOUT at 0.1, 0.25, 0.5 and 1.0 mA per sentinel; output impedance 0.58–1.86 kΩ | five sentinels | §5 |
| HV6 | Device stress | Zero exceedances of the reverse terminal, MIM-plate, well and PNP bounds on **every** instance, transients included; forward body junction **reported** (fails the 5 V 0.30 V bound, as the 5 V design does) | four loads × five sentinels | §6; the bounds and their sources in the design record |
| HV7 | Ripple | **reported**, not gated | 0.25 mA, five sentinels | the program path has no ripple requirement until #637 |
| HV8 | Off state | EN low: **VOUT discharged** (≤ 0.1 V over the hold) and standby current **reported** per corner; a gated bound is deferred to #144's cut | zero load, `nominal` | §5; measured ≤ 0.037 V and 0.609 mA (ungated bias) |
| HV9 | Area | **reported**: the variant does not fit the antifuse demo core | first-order model of `run3-demo-variant.md` | §7: 0.419122 mm² against 0.093632 mm² |

## 5. Historical measurements with the 70:10 divider

Stimulus per unit: VIN and EN step at 0 and 100 ns with every reservoir
discharged, 10 µs at zero load, a 1 ns edge to the load, 10 µs hold, a 1 ns
release, 4 µs enabled idle; 0.2 ns maximum step. Twenty load-line units, two
clamp negative controls, one EN-low control, five PGOOD ramps.

| Quantity | Nominal (typical/typical/25 °C/3.30 V) | Worst corner | Limit |
|---|---|---|---|
| Settled VOUT at 0.25 mA (18–20 µs) | 8.314–8.524 V | 8.061–8.269 V at `high_cold` | HV2 8.0–9.0 V |
| VOUT over the whole 0.25 mA hold, 1 ns edge included | 8.309–8.695 V | 8.057 V at `high_cold`; 8.914 V at `release` | HV2 |
| Zero-load VOUT (2–10 µs) | 8.509–8.718 V | 8.203 V `high_cold` to 8.957 V `release` | HV3 |
| Release peak (0.25 mA → 0 in 1 ns, first µs) | 8.722 V | **9.105 V at `release`** | HV3 |
| Largest VOUT anywhere, any load | 8.826 V | **9.108 V at `release`, 0.1 mA** | HV3 |
| Band entry after EN | 0.218 µs | 0.338 µs at `low_line` | HV4 ≤ 10 µs |
| Settled VOUT at 0.1 / 0.5 / 1.0 mA | 8.536 / 8.221 / 7.801 V | 0.5 mA: 7.948 V `low_line`; 1.0 mA: 6.903 V `low_line` | HV5 reported |
| Ripple at 0.25 mA | 0.211 V | 0.245 V `low_line` | HV7 reported |
| Efficiency at 0.25 mA; input current at zero load | 4.0 %; 15.8 mA | 2.3 % `high_cold`; 24.0 mA `high_cold` | reported |
| PGOOD DC trip (rise / fall) | 7.502 / 7.500 V | 7.356 V `high_cold` to 7.665 V `low_line` | below the 8.0 V floor |
| PGOOD in the 0.25 mA hold | ≥ 2.78 V | ≥ 2.73 V `high_cold` | — |
| EN low: VOUT over the 10 µs hold | ≤ 0.037 V | — | HV8 |
| EN low: input current | 0.609 mA (2.0 mW) | — | HV8 reported |
| Recovery 10 µs after EN, from the discharged state | 8.509–8.718 V at 18–20 µs | — | HV4 |

- **Clamp negative control.** With the output shunt removed the zero-load
  output rises by 70–80 mV at `release` and `high_cold` (8.834–9.043 V and
  8.271–8.478 V) and the peak reaches 9.171 V at `release`, still inside the
  10 V name-plate and with zero reverse exceedances: the chain's own impedance bounded the no-load output in the 70:10 run. The
  60:10 design requires its own closed-loop and open-clamp comparison.
- **Load line.** The 8.0 V floor holds over the whole hold to 0.25 mA at every
  sentinel, to 0.5 mA at `nominal` and `release`, and to about 0.4 mA at the
  other three; at 1.0 mA the output is 6.90–7.80 V. A 1 mA program current
  needs about twice the upper-stage flying capacitance.
- **Off state.** EN gates the ring oscillator, as on the 5 V pump; the shunt
  dividers discharge every node. The standby current is the same ungated bias
  the 5 V design reports (0.608 mA there), so the gated 2 µA row of
  `0002-en-low-standby.md` (#144) does **not** carry over: that record's bias
  cut is not yet in either netlist, and applying it here is a follow-up with
  its own S4 re-check.

## 6. Historical device stress with the 70:10 divider

Every terminal pair of every one of the 62 MOSFETs, every MIM plate, both PNP
polarities and every PMOS well to substrate is screened over the whole transient
of the twenty load-line units. **Zero reverse exceedances.** Peaks against
their bounds: 3.3 V MOS 3.196 V / 3.63; 6 V MOS 5.655 V / 6.0; 10 V drain
9.108 V / 10.0 (name-plate); 10 V gate 5.414 V / 6.0 (name-plate from the
oxide); 10 V well 9.108 V / 10.0; 6 V well 5.414 V / 6.0; MIM plate 5.414 V /
6.0; PNP 0.828 V forward, 0.492 V reverse. The full table, with the instance
and unit of each maximum, is in the design record.

The forward body-junction bound (0.30 V) **fails at every unit**: the 5 V
core's pump devices as in `topology-selection.md` gap 1, and the upper-stage
input PMOS at 1.16–1.23 V drain-well, about 0.25 V deeper because their plates
swing 2.9 V around a 5–7 V node. This record reports those exceedances and
claims no S6 pass on them. Every 10 V and MIM figure is a name-plate; the
variant's 0.89 V of drain margin is against an unconfirmed rating.

## 7. Area against the antifuse demo core

By the first-order model of `run3-demo-variant.md`: 94 pump MIM units plus 26
periphery units at the 42.4 µm pitch, 0.216411 mm²; 70,949 µm² of active
devices, 0.202711 mm² at 35 % utilization; **0.419122 mm² in all**. The
antifuse demo core is 308 × 304 µm = 0.093632 mm² (gf180-antifuse#599, as of
2026-11-30): **the variant does not fit, at 4.48 cores.** The two dedicated
pads it would save are 0.0728 mm². The 6 V MIM bound forces the stage-3 and
reservoir banks into two-unit stacks, and the 10 V PMOS are about four times
the specific on-resistance of the 6 V devices; a sourced MIM rating above 7 V
and a smaller program current are the levers. Producer:
`python3 sim/hv-variant/compare.py area`.

## 8. Not verified here

Silicon, the 10 V and MIM ratings, the access device's rating (#637), the
forward body-junction excursions (gap 1 of the 5 V design, deeper here), a
gated standby (#144's cut), the 135-corner grid (five sentinels and four loads
only, at the 0.2 ns step alone), extracted parasitics, electromigration, and
the `nfet_10v0_asym` PCell's native-DRC findings. Layout, DRC and LVS follow
under #113/#115/#117. Ripple, efficiency and idle current are reported, not
gated, pending #637.

## Reproduce

    python3 design/generate_netlist.py --hv --check
    python3 sim/hv-variant/compare.py render /tmp/pump-hv
    klt sim /tmp/pump-hv/request.json --backend batch --wait-for-capacity 600 \
        --max-units-per-job 4 -o /tmp/pump-hv/run --report-out /tmp/pump-hv/run/report.json
    python3 sim/hv-variant/compare.py collect /tmp/pump-hv/run
    python3 sim/hv-variant/compare.py figures

One corner may run locally as a probe (`probe --unit hv-nominal-i0p25
--short`); the grid never does.
