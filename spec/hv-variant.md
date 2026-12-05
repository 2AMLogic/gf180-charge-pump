# hv-variant — A high-voltage charge-pump variant (Run 3 standalone demonstrator)

Status: proposed

Issue: #147. Classification: **adds spec rows** (the variant's own HV1–HV9) and
changes none of the 5 V rows of
[`0001-target-spec.md`](https://github.com/2AMLogic/gf180-charge-pump/blob/97586f443446fa9032fce63cb588ce45c51ef927/spec/0001-target-spec.md)
(PR #6 head `97586f4`) or of `run3-demo-variant.md`; both the EE review and
the market review apply before operator ratification (CLAUDE.md, Ratification).
This record implements the 2026-12-05 operator ruling on #147 (following the
#211 ruling of 2026-12-04: targets may be ratified before the pump meets them,
with full qualification required before design signoff): the three-stage HV
pump is submitted to Run 3 as a **standalone demonstrator**, all limits stay in
the rows without relaxation, every measured miss is recorded as a **disclosed
FAIL**, and the antifuse C1 contract is recorded as a **later-run integration
target** rather than a Run 3 row. Design evidence:
[`design/topology-selection-hv.md`](../design/topology-selection-hv.md). Routed
macro and extracted-capacitance five-corner evidence:
[`layout/hv/README.md`](../layout/hv/README.md) ·
[`layout/hv/probes/routed-corners/results/measurements.json`](../layout/hv/probes/routed-corners/results/measurements.json).
The three-stage circuit uses eight flying plates per phase in stage one, ten per phase in stage two and 18 plates in each half of the output reservoir. Moving eight of the existing plates upstream and changing the intermediate shunt from 33:10 to 35:10 keeps all 144 MIM devices and the 60:10 output divider. Each 10 V finger has its own PDK subcircuit. The simulations use open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`. The first-order area estimate uses the model in `run3-demo-variant.md`; the routed macro outline is measured from `layout/hv/charge_pump_hv.gds`.

## 1. What this record proposes

A second pump beside the 5 V design, `design/charge_pump_hv.spice` (routed
macro `layout/hv/charge_pump_hv.gds`), sharing its generator, bandgap,
driver-rail LDO, error amplifier, oscillator and clock drivers, submitted to
Run 3 as a **standalone demonstrator** targeting **8.0–9.0 V at 0.25 mA**
(HV2). All device-stress and electrical limits remain in the rows without
waiver or relaxation; measured exceedances on schematic and routed-capacitance
simulations are explicitly recorded as **disclosed FAILs** in §4. The antifuse
C1 integration contract and pad-removal budget are recorded in §2 as a
**later-run integration target**, not a Run 3 row. The 5 V netlist, its record
and its rows are byte-unchanged.

## 2. Target source and later-run integration target

The original requirement (gf180-antifuse#637) had not landed when this pump was
sized. The figures in circulation disagreed: issue #147 quotes 10 V from
gf180-antifuse#599's plate-line-driven estimate; #599's body assumes
`V_bd = 8.0 V` and programs at 1.0–1.1 times that, 8.0–8.8 V. This record
**sizes to the 8 V figure with margin and parametrises the target**
(`HV['target_v']`, 8.5 V, used to size the output divider at the nominal
reference): a changed figure is a re-run of the matrix, not a redesign, inside
8.0–9.0 V. The 10 V figure at line needs a fourth stage (design record, "What
must be redone if the target moves"). The Run 3 standalone demonstrator keeps
the output ceiling at 9.5 V (HV3); any later antifuse integration must check
its access-device rating against #637.

The load is 0.25 mA, a quarter of the demo's estimated 1 mA ballast current
("well under 1 mA", issue #147); the whole 0.1–1.0 mA load line is recorded.

### Later-run integration target (not a Run 3 row)

Per the 2026-12-05 operator ruling on #147, the antifuse C1 working contract
([gf180-antifuse#639](https://github.com/2AMLogic/gf180-antifuse/issues/639),
gf180-antifuse#637) is recorded here as the **later-run integration target**
and is **not** a Run 3 specification row:

- **Program voltage and load:** **9.50–9.70 V at ≤ 10 µA**, maximum transient
  **10.0 V**.
- **Area allocation:** **0.030 mm²** when the dedicated VPP pad is removed.
- **Disabled external-VPP backfeed:** **≤ 50 µA at 10 V** on a shared VPP pin.

The three-stage Run 3 demonstrator does not meet this integration contract: at
10 µA nominal it settles at **8.52901–8.68101 V** even with its output shunt
removed, occupies **0.460377 mm²** first-order (**0.852973 mm²** routed with
five pads), and sinks **42.43 mA at 10 V** when disabled with VOUT driven
externally (`layout/hv/README.md`). Addressing the antifuse C1 contract belongs
to a later run.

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

Per the 2026-12-05 operator ruling on #147 (following #211: target rows may be
ratified before the circuit meets them, with full qualification required before
design signoff), every limit in HV1–HV9 stays intact with no relaxation and no
waiver. **HV2** is the Run 3 standalone demonstrator row (8.0–9.0 V at
0.25 mA). **HV6** retains both **forward body junction ≤ 0.30 V, zero
exceedances** and the **6.0 V** device limit (zero exceedances); measured
misses are explicitly recorded below as **disclosed FAILs**. Schematic figures
come from the 42-case explicit-finger five-corner sweep (`61f53006ee4c`),
paired with the routed-capacitance five-corner results
(`layout/hv/probes/routed-corners/results/measurements.json`); separate
historical sections retain earlier grouped-model measurements. HV9 uses the
current 18-unit reservoir first-order model and the routed macro GDS.

| # | Parameter | Proposed target | Load / corner | Basis |
|---|---|---|---|---|
| HV1 | Input range | 2.97–3.63 V (the 5 V S1 range) | — | shared input, shared periphery with the 5 V design |
| HV2 | Output voltage band | **8.0–9.0 V** over the loaded hold, 1 ns edges included (**Run 3 standalone demonstrator row**) | **0.25 mA**; five sentinel corners (`nominal`, `low_line`, `release`, `high_cold`, `high_hot`) | gf180-antifuse#599 `V_bd = 8.0 V` at 1.0–1.1 ×; 18-unit reservoir. Schematic (`61f53006ee4c`): 8.01166–8.54059 V over 10–20 µs (high-cold 8.01166–8.20801 V; **PASS** on all five schematic corners). Routed capacitance (`layout/hv`): four corners pass; `low_line` dips to **7.99816 V** (−1.84 mV below 8.0 V; **disclosed FAIL** on routed capacitance). The antifuse C1 contract (9.50–9.70 V at ≤10 µA) is a later-run integration target (§2), not a Run 3 row |
| HV3 | Output ceiling | **VOUT ≤ 9.5 V** anywhere in the transient, zero load before breakdown included | 0 A to 0.25 mA, all five sentinels; 60:10 divider, ideal balance at 7 × ref | Schematic maximum over 20–21 µs across all loads 8.70916 V, maximum anywhere **8.715 V** (`8.71500 V`, **PASS**); routed-capacitance maximum including startup 9.02037 V (**PASS**). Later antifuse access-device rating comes from #637 / #639 |
| HV4 | Enable time | **≤ 10 µs** from the EN half-supply crossing to VOUT entering the band, reservoirs discharged | zero load, five sentinels | the 5 V S4 row; worst measured 0.487 µs (**PASS**) |
| HV5 | Load line | **reported**: settled VOUT at 0.1, 0.25, 0.5 and 1.0 mA per sentinel; output impedance 0.141–1.416 kΩ | five sentinels | current 42-case sweep and load-line table in the design record |
| HV6 | Device stress | **Zero exceedances** on **every** instance, transients included: reverse terminal bounds (**3.63 V** for 3.3 V MOS, **6.0 V** for 6 V MOS and 10 V gate/`sb`, **10.0 V** for 10 V drain), MIM-plate (**6.0 V**), well-to-substrate (**3.63 / 6.0 / 10.0 V**), PNP reverse (**3.63 V**), and **forward body junction ≤ 0.30 V, zero exceedances** | four loads × five sentinels (schematic); five sentinels at 0.25 mA (routed capacitance) | **Disclosed FAIL (forward body junction ≤ 0.30 V):** 1,808 exceedances across 20 schematic load transients peaking at **0.99521 V** (`xdut.xn2.xm`, `db_forward`, `hv-high_cold-i0p1`), and 488 exceedances across five routed-capacitance corners peaking at **0.98541 V** (`xdut.xm257`, `db_forward`, `high_cold`). **Disclosed FAIL (6.0 V reverse device limit on routed capacitance):** 0 reverse exceedances on the 42-case schematic screen (6 V peak 5.89438 V), but **12 reverse exceedances** on routed capacitance across two 6 V input NFETs (`xdut.xm254`/`xm255`/`xm257`/`xm258`): **6.12108 V** at `high_cold` (`gb`/`db`, plus 6.00902 V on paired terminals) and **6.02672 V** at `high_hot` (`gb`/`db`); bounded fix tracked in **#260** (open, non-blocking for Run 3). All 6 V, 10 V and MIM bounds remain unconfirmed name-plates |
| HV7 | Ripple | **reported**, not gated | 0.25 mA, five sentinels | settled peak-to-peak 143.40–182.24 mV at 0.25 mA (199.98 mV across 0.1–1.0 mA); the Run 3 standalone demonstrator has no ripple limit |
| HV8 | Off state | **VOUT ≤ 0.1 V** over 0.5–10 µs from cold start with EN low, and over 100–150 µs after EN reaches zero with VOUT initially charged to ≥8 V. Report the last falling 0.1 V crossing and standby current | zero load, all five sentinels | cold-start maximum 0.03654 V, standby 0.3955–0.8600 mA across corners. All five charged-output cases pass on schematic (≤0.03944 V, last 0.1 V crossing 13.779–31.163 µs) and routed capacitance (≤0.03903 V, last 0.1 V crossing 14.159–31.082 µs) (**PASS**). Gated current remains under #144 |
| HV9 | Area | **reported**: standalone Run 3 demonstrator fits the smallest shuttle slot; does not fit the later-run antifuse C1 budget | first-order model of `run3-demo-variant.md` and routed macro GDS | first-order estimate of **0.460377 mm²** (vs earlier 0.093632 mm² demo core); routed macro occupies **0.852973 mm²** (966.29 × 882.73 µm including five pads), which fits the 1052 × 1647 µm `slot_0p5x0p5` core (#210) and exceeds the later-run antifuse C1 0.030 mm² budget (§2) |

### Disclosed FAILs and Run 3 disposition

| Row | Requirement (unrelaxed) | Schematic (`61f53006ee4c`) | Routed capacitance (`b5079f7f`) | Run 3 disposition (2026-12-05 ruling, #147) |
|---|---|---|---|---|
| HV6 | Forward body junction ≤ 0.30 V, zero exceedances | **FAIL** — 1,808 exceedances across 20 load transients; peak **0.99521 V** (`xdut.xn2.xm`, `nfet_06v0`, `db_forward`, `hv-high_cold-i0p1`) | **FAIL** — 488 exceedances across 5 corners at 0.25 mA; peak **0.98541 V** (`xdut.xm257`, `nfet_06v0`, `db_forward`, `high_cold`) | Limit kept at 0.30 V; disclosed FAIL accepted for the Run 3 standalone demonstrator; full qualification required before design signoff (#211) |
| HV6 | 6 V device reverse limit ≤ 6.0 V, zero exceedances | **PASS** — 0 reverse exceedances across 42 cases (6 V peak 5.89438 V) | **FAIL** — 12 reverse exceedances on two input 6 V NFETs (4 fingers `xdut.xm254`/`xm255`/`xm257`/`xm258`): **6.12108 V** at `high_cold` (`gb`/`db`, plus 6.00902 V) and **6.02672 V** at `high_hot` (`gb`/`db`) | Limit kept at 6.0 V; disclosed FAIL for Run 3; bounded fix tracked in **#260** to land before the 2026-12-16 GDS if feasible (non-blocking) |
| HV2 | Loaded hold 8.0–9.0 V at 0.25 mA across five sentinels | **PASS** — 8.01166–8.54059 V over 10–20 µs across all five corners | **FAIL** at `low_line` — four corners pass; `low_line` dips to **7.99816 V** (−1.84 mV below 8.0 V) | Limit kept at 8.0–9.0 V; routed-capacitance dip disclosed beside schematic pass; physical wire resistance remains unresolved (`layout/hv/README.md`) |

This record is opened `Status: proposed`. Ratification requires distinct EE and
market reviews recorded against the final PR head, followed by operator
ratification per CLAUDE.md. The December 10 precheck checkpoint on #210 is
unchanged.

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

The 20 load transients record 0 reverse-stress exceedances and 1,808 forward-junction exceedances (**FAIL** against the 0.30 V HV6 limit). The worst forward excursion is **0.99521 V** at `xdut.xn2.xm` (`db_forward` in `hv-high_cold-i0p1`), against the 0.30 V limit. The largest 10 V-device drain and gate stresses are 8.71500 V and 5.55944 V respectively. Their ratings remain unconfirmed. With routed capacitance extracted from `layout/hv/charge_pump_hv.gds`, the five 250 µA corners record 488 forward exceedances (peak **0.98541 V** at `xdut.xm257`, `high_cold`) and **12 reverse exceedances** on two 6 V input NFETs (**6.12108 V** at `high_cold`, **6.02672 V** at `high_hot`, **FAIL** against the 6.0 V limit; bounded fix in #260). [Measurements and input hashes](../sim/hv-variant/records/hv-variant.json) · [Simulator logs](../sim/hv-variant/records/logs) · [Routed-capacitance five-corner record](../layout/hv/probes/routed-corners/results/measurements.json) · [Earlier 37-case sweep](https://github.com/2AMLogic/gf180-charge-pump/tree/bd9849b7fe089ffc03b1f96566cd8f3b91b09015/sim/hv-variant/records)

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

The routed macro (`layout/hv/charge_pump_hv.gds`, #210) measures **966.29 ×
882.73 µm** (**0.852973 mm²**) including its five interface pads, which fits
inside the 1052 × 1647 µm core of the smallest standalone shuttle slot
(`slot_0p5x0p5`). The antifuse C1 0.030 mm² pad-removal budget is deferred to
a later run (§2).

## 8. Not verified here

Silicon, foundry confirmation of the 6 V / 10 V / MIM ratings, physical wire
resistance in the routed layout (`layout/hv/README.md` — capacitance-only
five-corner runs are complete, while resistive RC extraction remains
unresolved), closing the disclosed forward body-junction FAIL (HV6, 0.30 V
limit) and routed 6 V input NFET reverse-peak FAIL (#260, 6.0 V limit), a
gated standby (#144's cut), the 135-corner grid (five sentinels and four loads
only, at the 0.2 ns step alone), electromigration, and full-die fill /
foundry-fix or waiver disposition for the `pfet_10v0_asym` shuttle-deck
markers (`3 × DF.13_MV`, `3 × MDN.17`; December 10 precheck checkpoint under
#210, superseding the earlier #113/#115/#117 5 V layout reference). The
antifuse C1 contract and access-device rating (#637 / #639) are deferred to a
later run (§2). Ripple, efficiency and idle current are reported, not gated,
for the Run 3 standalone demonstrator.

## Reproduce

    python3 design/generate_netlist.py --hv --check
    python3 sim/hv-variant/compare.py render /tmp/pump-hv
    klt sim /tmp/pump-hv/request.json --backend batch --wait-for-capacity 600 \
        --max-units-per-job 4 -o /tmp/pump-hv/run --report-out /tmp/pump-hv/run/report.json
    python3 sim/hv-variant/compare.py collect /tmp/pump-hv/run
    python3 sim/hv-variant/compare.py figures

One corner may run locally as a probe (`probe --unit hv-nominal-i0p25
--short`); the grid never does.
