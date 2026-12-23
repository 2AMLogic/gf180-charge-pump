# hv-variant — A high-voltage charge-pump variant for the antifuse program voltage

Status: proposed

Issue: #147. Classification: **adds spec rows** (the variant's own HV1–HV9) and
changes none of the 5 V rows of
[`0001-target-spec.md`](https://github.com/2AMLogic/gf180-charge-pump/blob/97586f443446fa9032fce63cb588ce45c51ef927/spec/0001-target-spec.md)
(PR #6 head `97586f4`) or of `run3-demo-variant.md`; both the EE review and
the market review apply (CLAUDE.md, Ratification). Design evidence:
[`design/topology-selection-hv.md`](../design/topology-selection-hv.md).
The three-stage circuit uses eight flying plates per phase in stage one, ten per phase in stage two and 18 plates in each half of the output reservoir. Moving eight of the existing plates upstream and changing the intermediate shunt from 33:10 to 35:10 keeps all 144 MIM devices. The output divider is 62:10 squares ([`0006`](0006-hv-output-divider.md), proposed). Each 10 V finger has its own PDK subcircuit. The simulations use open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`. The area estimate uses the
first-order model in `run3-demo-variant.md`.

## 1. What this record proposes

A second pump beside the 5 V design, `design/charge_pump_hv.spice`, sharing
its generator, bandgap, driver-rail LDO, error amplifier, oscillator and
clock drivers, targeting **8.0–9.0 V at 0.25 mA** under the original supplier proposal. The antifuse integration target and pad-removal budget are listed below. The
5 V netlist, its record and its rows are byte-unchanged.

## 2. Target source

The requirement (gf180-antifuse#637) had not landed when this was sized. The
figures in circulation disagree: issue #147 quotes 10 V from gf180-antifuse#599's
plate-line-driven estimate; #599's body assumes `V_bd = 8.0 V` and programs at
1.0–1.1 times that, 8.0–8.8 V. This record **sizes to the 8 V figure with
margin and parametrises the target** (`HV['target_v']`, 8.7 V, used to size the output divider at the nominal reference): a changed figure is a re-run of the matrix,
not a redesign, inside 8.0–9.0 V. The 10 V figure at line needs a fourth stage
(design record, "What must be redone if the target moves"). The antifuse access
device's rating is an input this record does not guess: the clamp ceiling is
proposed at 9.5 V and must be re-read against #637.

The antifuse C1 working contract now asks for 9.50–9.70 V at ≤10 µA and a maximum transient of 10.0 V. It allocates 0.030 mm² to the pump when the VPP pad is removed. These are separate integration requirements and require a new design decision. [Antifuse working contract](https://github.com/2AMLogic/gf180-antifuse/issues/639)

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
the unmodified PCell: layout, DRC, LVS and precheck follow under #210 (after the
2026-12-03 operator ruling selecting the 10 V pump for Run 3; the 5 V layout
issues were #113/#115/#117), and the layout record
must carry that decision before any PCell is placed. No rating is assumed for
these devices: the PDK carries no numeric rating, so the drain bound (10.0 V)
and the gate bound (6.0 V, from the oxide) are **name-plates, unconfirmed**, and
§6 reports them as such.

## 4. Proposed rows

HV2–HV8 below use the explicit-finger five-corner sweep. The separate historical sections retain the earlier grouped-model measurements. HV9 uses the current 18-unit reservoir halves. Issue #147 requires zero terminal-stress exceedances. The proposed reporting treatment in HV6 has no waiver or ratification. The divider in HV3's cell is the one the stage-1 repair of issue #271 landed with ([`0006`](0006-hv-output-divider.md)); the figures these rows and the sections below quote are still those of the sweep on `61f53006ee4c`, with the 60:10 divider and the original stage-1 shunt. The current sweep is in the [design record](../design/topology-selection-hv.md#five-corner-schematic-results-with-the-repaired-stage-1-shunt).

| # | Parameter | Proposed target | Load / corner | Basis |
|---|---|---|---|---|
| HV1 | Input range | 2.97–3.63 V (the 5 V S1 range) | — | shared input, shared periphery with the 5 V design |
| HV2 | Output voltage band | **8.0–9.0 V** over the loaded hold, 1 ns edges included | **0.25 mA**; five sentinel corners (`nominal`, `low_line`, `release`, `high_cold`, `high_hot`) | gf180-antifuse#599 `V_bd = 8.0 V` at 1.0–1.1 ×; 18-unit reservoir. High-cold measures 8.01166–8.20801 V over 10–20 µs. All five corners meet HV2 |
| HV3 | Output ceiling | **VOUT ≤ 9.5 V** anywhere in the transient, zero load before breakdown included | 0 A to 0.25 mA, all five sentinels; 62:10 divider, ideal balance at 7.2 × `ref` | Maximum over 20–21 µs across all loads 8.70916 V, maximum anywhere 8.715 V. The access-device rating comes from #637 |
| HV4 | Enable time | **≤ 10 µs** from the EN half-supply crossing to VOUT entering the band, reservoirs discharged | zero load, five sentinels | the 5 V S4 row; worst measured 0.487 µs |
| HV5 | Load line | **reported**: settled VOUT at 0.1, 0.25, 0.5 and 1.0 mA per sentinel; output impedance 0.141–1.416 kΩ | five sentinels | current 42-case sweep and load-line table in the design record |
| HV6 | Device stress | Zero exceedances of the reverse terminal, MIM-plate, well and PNP bounds on **every** instance, transients included; forward body junction **reported** (fails the 5 V 0.30 V bound, as the 5 V design does) | four loads × five sentinels | current five-corner screen below and device bounds in the design record. The forward limit remains open under #147 |
| HV7 | Ripple | **reported**, not gated | 0.25 mA, five sentinels | settled peak-to-peak 143.40–182.24 mV at 0.25 mA (199.98 mV across 0.1–1.0 mA); the program path has no ripple requirement until #637 |
| HV8 | Off state | **VOUT ≤ 0.1 V** over 0.5–10 µs from cold start with EN low, and over 100–150 µs after EN reaches zero with VOUT initially charged to ≥8 V. Report the last falling 0.1 V crossing and standby current | zero load, all five sentinels | cold-start maximum 0.03654 V, standby 0.3955–0.8600 mA across corners. All five charged-output cases pass the discharge and hold limits below. Gated current remains under #144 |
| HV9 | Area | **reported**: the variant does not fit the antifuse demo core | first-order model of `run3-demo-variant.md` | first-order estimate of 0.460377 mm² against the earlier demo allocation of 0.093632 mm² |

## Five-corner schematic results with redistributed flying capacitors

The 42 ngspice 47 cases use the pinned GF180D models and netlist SHA-256 `61f53006ee4cc5b4f5bc84bd60a304c0e300f11ef950040d4a61d716dd314aca`. The load steps from zero to 250 µA over 10.000–10.001 µs and releases over 20.000–20.001 µs. Both measurement windows start at the beginning of their respective ramps. The settled interval is 18–20 µs.

| Corner | 10–20 µs at 250 µA (V) | Settled (V) | 20–21 µs peak (V) | Clamp balance (V) | 0.5 mA shunt crossing (V) |
| --- | ---: | ---: | ---: | ---: | ---: |
| nominal | 8.23437–8.43954 | 8.27449–8.42917 | 8.47407 | 8.37573 | 8.35030 |
| low_line | 8.01637–8.46799 | 8.01648–8.19872 | 8.48899 | 8.58987 | 8.56367 |
| release | 8.32854–8.54059 | 8.38325–8.53126 | 8.60329 | 8.48156 | 8.46399 |
| high_cold | 8.01166–8.20801 | 8.03986–8.20019 | 8.23026 | 8.14369 | 8.11699 |
| high_hot | 8.21109–8.44052 | 8.22346–8.36686 | 8.47885 | 8.41007 | 8.37475 |

At 250 µA, all five schematic corners hold 8.0–9.0 V throughout 10–20 µs. Across all four loads and five corners, the maximum over the release window is 8.70916 V and the maximum including startup is **8.71500 V**. Removing the output shunt gives 8.88824 V at release and 8.49607 V at high cold.

The 20 load transients record 0 reverse-stress exceedances and 1,808 forward-junction exceedances. The worst forward excursion is **0.99521 V** at `xdut.xn2.xm` (`db_forward` in `hv-high_cold-i0p1`), against the 0.30 V limit. The largest 10 V-device drain and gate stresses are 8.71500 V and 5.55944 V respectively. Their ratings remain unconfirmed. [Measurements and input hashes](../sim/hv-variant/records/hv-variant.json) · [Simulator logs](../sim/hv-variant/records/logs) · [Earlier 37-case sweep](https://github.com/2AMLogic/gf180-charge-pump/tree/bd9849b7fe089ffc03b1f96566cd8f3b91b09015/sim/hv-variant/records)

The five cold-start EN-low controls hold the discharged pump disabled for 10 µs, then re-enable it for another 10 µs. The standby current is averaged over 1–10 µs, and peak VOUT is measured over 0.5–10 µs.

| Corner | EN-low VOUT maximum (V) | Mean standby current (mA) | Supply power (mW) | Re-enabled output (V) |
| --- | ---: | ---: | ---: | ---: |
| nominal | 0.03260 | 0.6086 | 2.0084 | 8.2767–8.4312 |
| low_line | 0.03654 | 0.4652 | 1.3815 | 8.3135–8.4890 |
| release | 0.03233 | 0.3955 | 1.1746 | 8.3873–8.5353 |
| high_cold | 0.03203 | 0.8600 | 3.1219 | 8.0412–8.2015 |
| high_hot | 0.03379 | 0.7170 | 2.6027 | 8.2994–8.4418 |

The unloaded pump enables at 0.100–0.102 µs and EN falls at 1.000–1.002 µs. The discharge interval starts when EN reaches zero. All five cases reach 0.1 V within the proposed 100 µs deadline and stay below it over the next 50 µs.

| Corner | VOUT before disable (V) | Last falling 0.1 V crossing after EN reaches zero (µs) | Maximum 100–150 µs after disable (V) | HV8 |
| --- | ---: | ---: | ---: | --- |
| nominal | 8.35590 | 21.674 | 0.03411 | pass |
| low_line | 8.41968 | 31.158 | 0.03944 | pass |
| release | 8.46700 | 31.163 | 0.03325 | pass |
| high_cold | 8.13059 | 13.779 | 0.03336 | pass |
| high_hot | 8.35806 | 26.407 | 0.03740 | pass |

## Earlier explicit-finger circuit with 22-unit reservoir halves

The previous circuit used six and eight flying plates per phase in the first two stages and a 33:10 intermediate shunt. Its 250 µA hold fell below 8 V at low line, high cold and high hot. [Previous 22-unit sweep and logs](https://github.com/2AMLogic/gf180-charge-pump/tree/27c4599f89988d8265ad9b65ff5989f305a220c1/sim/hv-variant/records)

| Corner | Previous 22-unit post-edge hold at 250 µA (V) |
| --- | ---: |
| nominal | 8.09462–8.32374 |
| low_line | 7.93956–8.36562 |
| release | 8.26237–8.50480 |
| high_cold | 7.87655–8.08473 |
| high_hot | 7.97052–8.17710 |

## Historical grouped-model fleet measurements with 10-unit reservoir halves

The 33 ngspice 47 fleet decks cover five process, supply and temperature combinations, four load steps per corner, two open-clamp controls, five forced-output shunt ramps, five PGOOD ramps and one enable-low transient. The source netlist SHA-256 is `ab00cff52c1f795818fa07dee7d26d26c65ccd3beba30e685e4c488014598160`. The loaded hold runs from 10 to 20 µs and the settled interval from 18 to 20 µs. The release peak below covers the first microsecond after the load drops to zero.

| Sentinel | Post-edge hold at 0.25 mA (V) | Settled at 0.25 mA (V) | Release peak from 0.25 mA (V) | Clamp balance (V) | 0.5 mA shunt crossing (V) |
| --- | --- | --- | ---: | ---: | ---: |
| nominal | 8.18207–8.45838 | 8.23705–8.44746 | 8.51476 | 8.37573 | 8.35022 |
| low_line | 8.23070–8.64780 | 8.24476–8.49009 | 8.77394 | 8.58987 | 8.56356 |
| release | 8.28130–8.57711 | 8.34595–8.55763 | 8.62753 | 8.48156 | 8.46385 |
| high_cold | 7.96521–8.22220 | 8.00629–8.21489 | 8.26730 | 8.14368 | 8.11693 |
| high_hot | 8.18660–8.41961 | 8.19585–8.38253 | 8.55546 | 8.41007 | 8.37466 |

Four of five corners stay in the 8.0–9.0 V band over 10.001–20 µs. At high supply, fast process and −40 °C, VOUT dips **34.79 mV below 8.0 V** during the step. Across the four loads and five corners, the largest closed-loop release peak is 8.85429 V and the largest output anywhere is **8.874 V**. The two open-clamp controls peak at 9.17087 V at `release` and 8.50463 V at `high_cold`.

All reverse terminal, well and MIM checks pass against their stated screening limits. Forward junction stress peaks at **1.22653 V** against the 0.30 V screening limit. The isolated PGOOD comparator rises at 7.356–7.665 V, below the 8.0 V program floor. The 10 V drain and 6 V gate and MIM ratings remain unconfirmed. [Historical fleet record and model hashes](https://github.com/2AMLogic/gf180-charge-pump/tree/0d8e3d3/sim/hv-variant/records/hv-variant.json) · [Historical simulator logs](https://github.com/2AMLogic/gf180-charge-pump/tree/0d8e3d3/sim/hv-variant/records/logs)

## 5. Historical measurements with the 70:10 divider

Stimulus per unit: VIN and EN step at 0 and 100 ns with every reservoir
discharged, 10 µs at zero load, a 1 ns edge to the load, 10 µs hold, a 1 ns
release, 4 µs enabled idle; 0.2 ns maximum step. Twenty load-line units, two
clamp negative controls, one EN-low control, five PGOOD ramps.

| Quantity | Nominal (typical/typical/25 °C/3.30 V) | Worst corner | Limit |
|---|---|---|---|
| Settled VOUT at 0.25 mA (18–20 µs) | 8.314–8.524 V | 8.061–8.269 V at `high_cold` | HV2 8.0–9.0 V |
| VOUT at 0.25 mA over 10.001–20 µs | 8.309–8.695 V | 8.057 V at `high_cold`; 8.914 V at `release` | HV2 |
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
  60:10 baseline comparison appears above.
- **Load line.** The 8.0 V floor holds over the post-edge hold to 0.25 mA at every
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

The first-order model counts 118 pump MIM units and 26 periphery units. At
42.4 µm pitch their footprint is 0.257658 mm². The 70,952 µm² of active
devices require 0.202719 mm² at 35 % utilization. The estimated pump area is
**0.460377 mm²**, or 4.92 times the 308 × 304 µm demo core (0.093632 mm²).
The 10-unit baseline occupied an estimated 0.419122 mm². The two dedicated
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
the `nfet_10v0_asym` PCell's native-DRC findings. Layout, DRC, LVS and precheck
follow under #210 (superseding the earlier #113/#115/#117 5 V layout reference).
Ripple, efficiency and idle current are reported, not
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
