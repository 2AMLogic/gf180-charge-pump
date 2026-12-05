# 0001 — Target specification for the on-die program-supply charge pump

Status: RATIFIED for rows S1–S6 and S8–S11 only (partial ratification). Row S7 is open and is not ratified; see §7.

Effective only after both independent reviews, operator approval of the reviewed commit, and merge under §7. S5 feasibility on the selected 5 V circuit remains open. Its 1 µs, 10 mA pulse fails at nominal and hot low line (§5).

Issue: #1. Classification: changes spec rows and bounds, so both the EE review
and the market review apply (CLAUDE.md, Ratification).

Rows S1–S11 define targets for the 5 V on-die OTP programming supply. Under the operator’s **targets** ruling in #211, this review covers S1–S6 and S8–S11. S7 stays open. The calculations in §3 guide sizing. The measurements in §5 describe the 5 V candidates. Full qualification of the selected circuit is required before design signoff, including for the 10 V-device pump chosen for Run 3 in #210. [Qualification ruling](https://github.com/2AMLogic/gf180-charge-pump/issues/211#issuecomment-7400625249) · [Run 3 selection and separate HV row set](https://github.com/2AMLogic/gf180-charge-pump/issues/210)

## 1. Inputs inherited, and what is not known

The host eFuse spec assumes 5.0 V ±10% (A1), at least 10 mA through the program path (A2), and a nominal 10 µs pulse with a controller range of 1–100 µs (A3). The host identifies these values as assumptions and provides no PDK programming guarantee. S3 keeps the nominal minimum. The qualification points are 1, 10 and 100 µs. A host compatibility claim covers only qualified pulse widths. Extending the claim across the controller’s range requires the duration coverage in §5. [Host program supply, current and pulse rows](https://github.com/2AMLogic/gf180-efuse-otp/blob/d6399af39bad891b24b7b45cd93d1f8aeb6a0aa6/spec/efuse-otp.md)

The 10 mA in A2 is a minimum through the fuse. With a driven program rail and a 200 Ω intact fuse, the host simulation drew 12.3859 mA through the fuse at 4.5 V, SS/125 °C, and 20.6448 mA at 5.5 V, FF/−40 °C. These extrema describe that host simulation. The pump’s S2/S3 rating uses a fixed 10 mA rail load. To claim host compatibility, demonstrate a host current limit that keeps the **total VOUT load** within the qualified pump rating while delivering A2, or agree a rail-current envelope with the host and qualify the pump over it (§5). [Host current measurements at the pinned revision](https://github.com/2AMLogic/gf180-efuse-otp/blob/d6399af39bad891b24b7b45cd93d1f8aeb6a0aa6/sim/corner-verification/records/20261123T205019Z-f6eeac7/sets/prog_rf200/report.json)

## 2. Proposed specification table

Every output-voltage row states its load current and corner.

| # | Parameter | Proposed target | Load / corner | Basis |
|---|---|---|---|---|
| S1 | Input supply | 2.97-3.63 V (3.3 V ±10%) | all | README draft |
| S2 | Output voltage | 4.5-5.5 V | I_load = 10 mA, the S9 grid and supplemental passive corners | inherited A1 and §4. Grade PGOOD separately under the host contract in §6. |
| S3 | Load current | ≥ 10 mA, continuous for ≥ 10 µs | at S2 voltage, worst corner. Qualify 1, 10 and 100 µs pulses. For host compatibility apply the §1 load condition and the S2/S5/S6/S8 and PGOOD checks in §5 | inherited A2/A3 |
| S4 | Enable to output in spec | ≤ 10 µs | discharged reservoir, stable S1 input, 2 ns linear EN rise at the macro pin, load initially zero, worst corner | Time entry into [4.5, 5.5] V from the EN midpoint. Verify at least 10 µs continuously in band at zero load after entry (§3.1). **Grade open:** none of the five selected pilots establishes reservoir discharge at EN onset or observes ten full unloaded microseconds after entry, so no wake-up pass is assigned until the discharged-start bench (§5 F5) verifies both. The project budgets one nominal A3 program-pulse duration (10 µs) for wake-up, so waiting for the rail costs at most one such pulse. The separate 10 µs observation verifies sustained entry. Record 0003 proposes when the host may apply load after PGOOD qualifies. |
| S5 | Output ripple | ≤ 100 mV p-p | Worst S9 corner at 10 mA. Measure max(VOUT) − min(VOUT) over the last min(2 µs, flat-top duration) before release. Relative to the end of the rising edge, the windows for 1, 10 and 100 µs pulses are 0–1, 8–10 and 98–100 µs, respectively. Grade the edges under S2/S8. | Proposed allocation of 0.10 V of the 1.00 V S2 span to peak-to-peak variation within the measurement window, leaving 0.90 V for movement of the extrema with load and PVT. On the 1 µs pulse this includes load-step recovery and switching ripple. §3 sizes the reservoir for discharge between charge deliveries. **Feasibility open on the selected 5 V circuit:** its 1 µs, 10 mA flat top spans 147.78 mV at nominal and 452.30 mV at SS/fast MIM/125 °C/2.97 V (§5), so S5 is not shown achievable here and the 100 mV limit is unchanged. The net reservoir charge swing at that corner is 4.52 times what 100 mV allows. To close it, demonstrate a reservoir or regulator change that holds ≤ 100 mV over the full 1 µs window at that corner and at nominal. |
| S6 | Device stress | Instantaneous magnitudes of MOS gate (V_gs, V_gd, V_gb), drain-source (V_ds) and reverse body-junction (V_db,rev, V_sb,rev) must not exceed 3.63 V on `*_03v3` devices and 6.0 V on `*_06v0` devices; a device held at exactly its rated rail passes, and no tolerance is added above it. This screen covers the common P-substrate and ordinary N-wells (§4). The same reverse limits apply to N-well/P-substrate junctions of the corresponding voltage class. Forward diffusion/body and N-well/P-substrate bias must not exceed 0.30 V on either class. MIM plate differential (V_top − V_bot, magnitude) must not exceed 6.0 V on `cap_mim_2f0`. For the vertical PNP, avoid resolved reverse emitter–base bias (V_base − V_emitter > 0). A positive allowance is open pending device evidence and operator approval. Each poly resistor end relative to its substrate is limited in magnitude to 3.63 V for `ppolyf_u_1k` and 6.0 V for `ppolyf_u_1k_6p0` | every S9 corner and all transient regimes (startup, switching, idle, load step, 1 ns release, disable); halved-step convergence required within 50 mV of any limit ([measurements](../sim/active-regulation/records/convergence.json), [assessment](../sim/active-regulation/records/convergence-grade.json)) | §4 |
| S7 | Core area (footprint including all capacitors) | **OPEN, not ratified** (README draft 0.25 mm² stands as a draft only) | n/a | The number comes from the minimum demo-size variant defined in #86. Moving pump or reservoir capacitance off-die is an allowed route to minimum area and is evaluated in #86. Evidence against the open row: the measured unwired 246-PCell M4/M5 MIM coupon occupies 0.442420 mm² (0.386868 mm² active plates at 42.4 µm DRC pitch, §5), so this coupon alone exceeds the 0.25 mm² draft (§3.1) |
| S8 | No-load behaviour | output ≤ 5.5 V with EN high and no load | every S9 corner; start-up, enabled idle, and 10 mA → 0 load release (linear releases of 1, 10 and 100 ns at each load phase under §5) | Load removal leaves the pump charging the reservoir until regulation responds. The connected host program rail sees the peak, and an unloaded doubler can reach 2·VDD = 7.26 V (§4). A1 specifies DC corners and gives no transient amplitude or duration allowance. The project budgets zero overshoot above 5.5 V, including during startup and release. For a simulated peak within the solver voltage tolerance term of 5.5 V, refine the timestep and voltage tolerances independently (§5). Keep the grade open until the margin exceeds the observed peak changes, printed resolution and refined tolerance term. S6 separately covers device stress. |
| S9 | Verification corners | TT/FF/SS/FS/SF MOS × typical/slow/fast MIM density × junction temperature −40/25/125 °C × 2.97/3.30/3.63 V (135 combinations), plus the passive crosses below. Report the separate §5 seeded mismatch campaign for S2/S8/PGOOD without a yield gate | Apply to S2–S6, S8, S10, S11 and the §6 PGOOD indication. Check every input voltage and temperature for no-load and release overshoot. The host ambient, dissipation and duty must satisfy the §5 junction-temperature limit. | §3.1 sizing uses minimum MIM density. |
| S10 | Conversion efficiency | **reported** (not gated); this block supplies a short OTP program pulse and is not rated as a continuous converter | I_load = 10 mA for a 10 µs flat top at every S9 corner. Report nominal TT/typical/25 °C/3.30 V and the worst corner for each window | Time both windows from the end of the rising load edge. Report settled efficiency over 8–10 µs and full-flat-top efficiency over 0–10 µs, using output and input energy over the same interval (§5). |
| S11 | Idle supply current | **reported** (not gated). The macro supplies short OTP pulses and has no continuous-converter rating. The host controls enabled-idle duration independently of pulse width. | I_load = 0, settled with EN high (enabled idle) and separately with EN low (disabled standby), every S9 corner (report nominal and worst-case corners) | Settled means converged: take the mean supply current over consecutive windows, each at least 1 µs long. With EN high (oscillator running) each window is an integer number of pump-clock periods; with EN low the selected oscillator is stopped (§5, §6), so there is no pump-clock period and each window is a fixed duration of at least 1 µs, stated in the record. Report the value once four consecutive window means satisfy both tests: each differs from the preceding window mean by under 1 %, and the spread (maximum minus minimum) across all four is under 1 % of their average. Record the window, the window durations and the time at which convergence was reached. Rank corners only on converged values. Flag a corner (for example near dropout) that has not converged as unconverged, with its observed drift direction: a reading still rising is a lower bound (EN-high, while the driver-rail loop ramps up), and a reading still decaying is an upper bound (EN-low, after a disable edge). The host has yet to allocate dwell, repetition rate and thermal margin. Per #211, report both EN-state currents here and qualify energy per host cycle at design signoff (§5 F7). |

The S2 and S8 bounds and the proposed PGOOD checks apply to the deterministic S9 matrix. No mismatch draws are archived for the selected circuit. The 112.99 mV S2 margin in the baseline passive control gives no statistical margin for the untrimmed divider, reference or comparator. Report the joint mismatch results separately at design signoff (§5 F6).

Use the pinned GF180D MIM section at each density point. In the 135-case grid, SS and FF MOS use their matching resistor and BJT sections. TT, FS and SF MOS use typical resistors and BJTs.

For the supplemental S9 runs, hold MOS, MIM, junction temperature and VIN fixed. At each point below run all four resistor/BJT combinations (ss/ss, ss/ff, ff/ss and ff/ff).

| MOS | MIM | Junction temperature | VIN | Archived off-grid R/BJT | Baseline minimum VOUT at 10 mA |
|---|---|---:|---:|---|---:|
| ss | ff | 125 °C | 2.97 V | ff/ff | 4.61299 V |
| ff | ss | −40 °C | 3.63 V | ss/ss | 4.91918 V |

Include both points on every design revision. Apply the same four pairs at the grid points giving the lowest loaded VOUT (S2), latest discharged-start entry (S4) and highest open-load peak (S8) for that revision. Include ties and points that fail to enter or hold the band. Reuse an identical grid case with the same stimulus. For each graded or reported quantity, give the grid extremum and supplemental extremum with their full corners, and use the worse of the two. Identify missing runs. At 10 mA the baseline grid minimum is **4.62248 V** (SS MOS, fast MIM, slow R/BJT, 125 °C, 2.97 V). The hot, low-line control in the table sets the combined measured minimum. The mixed R/BJT pairs and selected-circuit qualification are outstanding. [Baseline passive controls](../sim/active-regulation/records/controls.json)

Stretch rows (programmable 4.0-5.5 V, ≥ 20 mA, ≤ 2 µs enable, ≤ 25 mV ripple,
≤ 0.10 mm²) are **not proposed for ratification here**. Under the §3.1 sizing assumptions, doubling the load doubles the illustrative reservoir size, and reducing the ripple allowance from 100 to 25 mV quadruples it. They stay in the README as named, unsized stretch items.

### Which row governs when load and area conflict

**The load row (S3) and ripple row (S5) govern; the area row moves.** The measured capacitor coupon exceeds the draft 0.25 mm² footprint. A smaller implementation needs its own charge-balance, clock-rate and layout evidence. S7 is left open. The operator
withdrew the 0.50 mm² acceptance (2026-11-29): the number comes from the minimum demo-size variant that #86 defines, and moving the pump or reservoir capacitance off-die is an allowed route to minimum area, evaluated in #86. At 100 MHz, the §3.1 example needs 0.372 mm² of bare flying and reservoir plates if the full 100 mV goes to inter-delivery droop. Reserving 50 mV for load-step recovery on the 1 µs pulse raises the plate area to **0.651 mm²**, before PCell enclosures, spacing or regulator capacitors. In physical GF180D layout the 246-unit M4/M5 MIM PCell array for the 135-case regulated candidate (`0.386868 mm²` active plates, including `0.033076 mm²` of regulator bypass and compensation MIMs, pitched at `42.4 µm` on `40 µm` units) already measures **0.442420 mm²** unwired, which is a measurement against an open row, not margin inside a ratified bound. For reference only, against the withdrawn 0.50 mm² figure it would have left 0.057580 mm² (`11.5%`) for switches, regulators, wells, guard rings, trunks and fill. A full routed implementation must meet S3 and S5 together with whatever S7 number #86 sets. A shortfall returns to the operator for disposition. [Candidate evidence](#candidate-measurements-and-remaining-acceptance-tests)

### What the pump commits to if A1-A3 move

- **A2 (current) rises:** 10 mA is the commitment under S2/S3/S5/S7.
  If the 2.73830 V phase swing measured at 10 mA in §3.1 holds at 15 mA,
  the low-line headroom is 1.20830 V. That gives 80.55 Ω total and 40.28 Ω
  for the slow-switching limit under the equal split. At 100 MHz the
  minimum-corner capacitances are 248.3 pF flying and 750 pF reservoir.
  At 1.791 fF/µm² their plates alone occupy **0.5574 mm²** with all 100 mV allocated to inter-delivery droop. The illustrative 50 mV droop allocation for a 1 µs pulse would require 1.50 nF of reservoir and 0.976 mm² of bare plates at the same frequency. Fitting those
  plates within the withdrawn 0.50 mm² figure would require a clock above
  111.5 MHz, before allowing for switches and routing. S7 remains open. A higher current therefore requires a new decision checking
  achievable clock over PVT, full footprint, ripple and terminal stress.
- **A3 (duration) shortens or lengthens:** the continuous pump is unchanged,
  but qualification must cover the claimed pulse widths under §5, including both edges and the subsequent open load. A duration short enough to make a
  pulsed reservoir viable is the separate candidate in §3.2, not a change to
  S3.
- **A1 (voltage) changes:** S2 covers the stated output band of 4.5–5.5 V.
  A requirement for a regulated lower setpoint needs a new decision; the
  programmable range in §6 is a stretch goal. Outputs above 5.5 V remain
  outside this decision (§4).
- Any change to A1-A3 in gf180-efuse-otp is tracked by that repo's decision
  records; this repo does not edit them.

### Low-current, higher-voltage mode (oxide-breakdown programming)

**Out of scope for this record.** Antifuse programming at µA-to-mA, compliance
limited, would need an output above the 6 V device ceiling (§4), which needs
`nfet_10v0_asym`, which is excluded. It becomes a separate row only after a
DRC-clean 10 V device exists and a decision record admits it.

## 3. First-order capacitance and area sizing

### 3.0 Capacitor density and its source

Source: the PDK ngspice models, `gf180mcuD/libs.tech/ngspice/sm141064.ngspice`
(device list) and `sm141064_mim.ngspice` (parameters), pinned to
`fossi-foundation/open-pdks` commit `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`
(`ciel enable --pdk-family gf180mcu`; upstream model repository
`efabless/globalfoundries-pdk-libs-gf180mcu_fd_pr`).

- The shared model library includes several `cap_mim_2f0` layer variants. The GF180D physical candidate uses option B, M4/M5, with five routing metals. Its density model uses `c_cox = 1.99e-3 F/m²`
  × `mim_corner_2p0ff`, i.e. **1.99 fF/µm²** typical. The corner multiplier is
  0.90 (ff) to 1.10 (ss), so the minimum density is **1.791 fF/µm²**.
  Divide the capacitance required at the minimum corner by this density to
  obtain plate area. Equivalently, divide nominal installed capacitance by
  the typical density of 1.99 fF/µm².
  The fringe term (`c_capsw` = 2.38e-10 F/m, about 0.24 fF/µm of perimeter)
  is ignored; this makes the area slightly conservative for large plates.
- The device list header marks `cap_mim_2f0fF` "usable for Volt <= 6 V across
  capacitor". A flying capacitor charged across the supply sees up to 3.63 V
  in that phase. The VOUT-to-ground reservoir sees the full output, up to
  5.5 V at the S2/S8 limit, leaving 0.5 V to the stated 6 V limit. Verify
  the differential voltage across each capacitor during startup, switching
  and load release for the chosen circuit. The topology record also needs
  the bottom-plate parasitic to substrate. The [November 25 extraction
  record](../sim/cap-model/records/20261125-020745.md) measured densities at
  AC small signal. Its comparison of 7.3 V **to ground** with a rating
  **between plates** is inapplicable, including its rejection of the
  1.5 fF/µm² model on that basis. GF180MCU-D selects the 2 fF/µm² MIM option
  in its installed `.config/nodeinfo.json`. The 0.5 V reservoir margin is
  conditional on the VOUT limit holding at every instant (see §5 on the
  candidate's 5.50471 V 1 ns release excursion). [Corrected model
  extraction and plate ratings](../sim/cap-model/records/20261126-064748.md)
- MOS capacitors (`cap_nmos_06v0`): C is bias-dependent,
  `c = A·(0.001107 + 0.00107·tanh(6.25·V − 4.1875))` F/m² per the model —
  **0.04 fF/µm² at V = 0 V** (0.0375 fF/µm²), **1.11 fF/µm² at the V = 0.67 V
  midpoint**, and **2.18 fF/µm² in strong inversion** (about 10% above
  `cap_mim_2f0` typical). Because capacitance drops nearly 60× between strong
  inversion and 0 V — a rail-to-rail swing spends much of its excursion near
  the 0.04 fF/µm² end, and startup begins at 0 V — while strong inversion gains
  only ~10% over MIM, it is not used for sizing; it stays available for
  DC-biased decoupling.
- The accumulation-mode NMOS-in-N-well capacitor (`cap_nmos_06v0_b`) retains
  **1.8343 fF/µm² at 0 V** and **2.1556 fF/µm² at 3.3 V**. The inversion-mode
  device gives 0.0375 and 2.1770 fF/µm² at those same biases. These are
  typical 1 kHz small-signal results at 27 °C on 10 × 10 µm plates.
  Even granting the accumulation device its 2.156 fF/µm² high-bias plateau
  throughout the swing, §3.1's 665.5 pF at 100 MHz requires 0.309 mm² of
  active capacitor area (0.343 mm² with the 0.90 MOS-cap corner multiplier).
  Both exceed the 0.25 mm² draft before well spacing and contacts. A physical
  comparison also needs charge integrated over the actual voltage swing and
  extracted N-well-to-substrate capacitance on the moving plate. The
  two-terminal model omits that parasitic. S7 stays open with MIM as the
  sizing reference. [Reproduce both capacitor extractions](../sim/cap-model/extract.py)

MIM capacitors sit in upper metal and could in principle be stacked over
circuitry. S7 counts the footprint of everything, with no credit for stacking
over this block's own switches until the layout record shows it DRC/LVS-clean.

### 3.1 Continuous two-phase doubler (the baseline sizing)

At the low-line input of 2.97 V, the ideal boosted voltage of each flying plate is VIN plus its bottom-plate clock swing. The regulator supplies the clock drivers. In the baseline hot passive-cross control (SS MOS, fast MIM, resistors and BJTs, 125 °C, 10 mA), VR peaks at 2.91923 V under load. Even a lossless driver swinging from ground to that peak gives at most (2.97 + 2.91923 − 4.5) V / 10 mA = **138.92 Ω** of output-referred loss budget. [Baseline control measurements](../sim/active-regulation/records/controls.json)

An ngspice 47 repeat of that control on the pinned GF180D models measured the two bottom plates directly. Over the 12–22 µs flat top, `clk` swung 2.73830 V p-p and `clkb` swung 2.90498 V p-p. Using the smaller phase swing gives **120.83 Ω** for this sizing example, from (2.97 + 2.73830 − 4.5) V / 10 mA. Each swing spans the full measurement window. For signoff, measure the delivered swing on each individual transfer across the required corners with extracted loading. [Reproducible deck and ngspice output](../sim/active-regulation/records/loaded-clock-swing.zip)

Allocate half of the 120.83 Ω to the slow-switching limit (SSL) and half to the fast-switching limit (FSL), including switches, routing and vias. The FSL term weights the conducting path resistances by charge transfer and duty. For this first-order linear allocation, total flying capacitance at minimum corner is C_fly = 1 / (f_sw × 60.415 Ω). Check the loaded output directly on the switched circuit. The ripple calculation assumes two interleaved deliveries per period. With the same load and all charge delivered in brief pulses, one delivery per period doubles the estimated reservoir size.

For the sizing example, assume the reservoir alone supplies 10 mA for half a clock period between brief deliveries. Then ΔV ≈ I / (2 · f_sw · C_out), giving C_out = 0.05 / f_sw at the minimum-density corner for 100 mV ripple. In the selected shunt-regulated circuit, the charge lost between a VOUT maximum and minimum is the integral of load current plus shunt current minus delivered pump current over that interval. At 100 MHz the example assumes a 50 pC deficit over 5 ns. Two deliveries per cycle establish their spacing. The actual deficit depends on how long the switches conduct and how the shunt responds. Divide each required capacitance by
0.9 to obtain the nominal installed capacitances below.

| f_sw | C_fly (nominal) | C_out (nominal) | Plate area at 1.99 fF/µm² typical |
|---|---|---|---|
| 25 MHz | 736 pF | 2.22 nF | 1.49 mm² |
| 50 MHz | 368 pF | 1.11 nF | 0.74 mm² |
| 100 MHz | 184 pF | 0.56 nF | 0.37 mm² |

At 100 MHz this example gives 165.5 pF flying and 500 pF output at minimum density.
Their sum divided by 1.791 fF/µm² gives 0.372 mm². The same plates provide
183.9 pF and 555.6 pF nominal at 1.99 fF/µm².

The 120.83 Ω allocation estimates the DC drop from the boosted plate to the S2 floor at this corner. S5 also limits load regulation during the first microsecond. For a 10 mA step, 100 mV corresponds to a maximum within-window excursion of 10 Ω × 10 mA, including switching ripple. The baseline grid spans 0.48326 V across the 10 µs holds (5.10574 − 4.62248 V). Those settled results cannot establish the 1 µs recovery. The adverse passive control reaches 4.61299 V under load. At that operating voltage, a further downward swing of 100 mV would leave just 12.99 mV to the S2 floor. For the 1 µs design example, budget the same 100 mV over the whole flat top. One illustrative sizing split reserves 50 mV for switching ripple and 50 mV for the change in regulated output after the rising edge. For the assumed 50 pC deficit this split requires 1.0 nF of reservoir at minimum density and at most 5 Ω of effective transient output impedance for the remaining excursion. With 165.5 pF flying, the corresponding bare plate area is (165.5 + 1000) pF / (1.791 fF/µm²) = **0.651 mm²** at 100 MHz. A 10 mA net deficit consumes that reservoir’s 50 mV allowance in 5 ns. Shunt-current reduction and pump delivery must cover the subsequent demand. The table allocates the whole 100 mV to the assumed inter-delivery deficit. Sizing a different implementation requires its worst net charge deficit and achievable loaded clock rate across corners. Grade the combined excursion directly over every S5 window. At hot low line the predecessor measures 427.35 mV and the selected circuit measures 452.301 mV on the 1 µs pulse (§5). Both exceed the full 100 mV allocation.

Reading:
- The original body's "hundreds of pF" holds for C_fly alone (184–736 pF), but
  the **output capacitance for 100 mV ripple is larger than the flying
  capacitance** and dominates the area.
- Even at 100 MHz the bare pump-only dielectric (`C_fly + C_out` divided by
  `c_cox`) is about 0.37 mm² (`0.372 mm²`), already above the 0.25 mm² draft row
  **before** PCell enclosures, DRC spacing, regulator capacitors, switches,
  oscillator, drivers, clamp and routing. The `0.128 mm²` difference between
  withdrawn `0.50 mm²` figure and `0.372 mm²` would have been only
  bare-dielectric margin, not layout headroom: `40 × 40 µm` `cap_mim_2f0` PCells require a `42.4 µm` DRC pitch
  (`1.124×` cell-area factor; `0.401500 mm²` bbox on the 224-unit pump-only
  coupon for `0.353792 mm²` active plates), and adding the regulated
  candidate's 22 regulator bypass/compensation MIMs (`0.033076 mm²` active
  plates, `0.386868 mm²` total) brings the measured unwired capacitor coupon to
  **`0.442420 mm²`**, which would have left **`0.057580 mm²`** unstacked inside the withdrawn
  0.50 mm² figure (nothing at 50 MHz). S7 is open: closing a routed core
  requires fitting non-capacitor circuitry beside this coupon, upper-metal
  M4/M5-over-active stacking (once DRC/LVS-clean), resizing at `f_sw,min`, or
  moving pump or reservoir capacitance off-die, which #86 evaluates and which
  sets the S7 number.
- Charging 0.6 nF from 0 V to 4.5 V requires 2.7 nC. At a constant
  **net** charging current of 10 mA this component would take 0.27 µs.
  S4 measures the entire interval from EN rising, which also includes
  establishing the bandgap and oscillator bias, the first valid clock phases,
  charge transfer before regulation, and loop settling. Their timing depends
  on process, temperature, supply and initial state.
  For each S9 point, establish stable VIN with EN low, the reservoir discharged
  and zero load. Measure VOUT relative to VSS immediately before EN begins rising. Use |VOUT − VSS| ≤ 1 mV as the bench discharge criterion (at most 1/4500 of the S2 floor). A precharged start or missing discharge probe leaves S4 ungraded. Drive EN linearly from VSS to VIN in 2 ns at the macro pin. Record EN, reference, both phase clocks, VOUT and PGOOD from before the rising edge. For a host with a wider slew range, characterize startup and S6 stress over that range before claiming compatibility. Measure from the EN half-supply crossing to the last
  entry into the 4.5–5.5 V window before the scheduled load. Observe at least
  10 µs after that entry at zero load. Both voltage limits are inclusive.
  An excursion outside the band at or after the 10 µs deadline and before load application fails S4 on a discharged start. If load interrupts a timely recovery before the required dwell can be observed, record the result as unknown. Grade from
  the waveform or extrema covering the required hold. If archived probes
  cannot distinguish a touch from an excursion, record the grade as unknown. Check the first PGOOD assertion under §6. Apply the load step and grade S2, S6 and PGOOD over the in-band pulse, then grade the 1 ns release against S8. The three retained baseline discharge-fixture pilots in §5 used stable VIN. Cold VIN+EN power-on and selected-netlist startup with PGOOD remain open.
- The ripple row is the second lever: 200 mV ripple would halve C_out (to
  250 pF required at the minimum corner, 278 pF nominal) and bring bare
  pump-only dielectric area at 100 MHz to
  **0.232 mm²** (about **0.261 mm²** at the `42.4 µm` PCell pitch before
  regulator MIMs). Against the 0.25 mm² draft row that leaves only **0.018 mm²** above bare dielectric. PCell pitch alone puts the array about **0.011 mm²** over the draft area before regulator MIMs, switches, oscillator, drivers, clamp and routing.

### 3.2 Pulsed bootstrap / charge-reservoir candidate

Source of the figures: the candidate topology and its 100 nC / ~65 nF /
`cap_mim_2f0` / ~6.7 V figures are from the 2026-11-25 comment on issue #1
(community suggestion, wafer.space Discord). The arithmetic below is re-derived.

An inverter drives the bottom plate and a diode charges the top plate from VDD.
For a reservoir supplying the entire 10 mA pulse, `Q = I × t` and
`C ≥ Q / ΔV`. The community experiment assumes 1.5 V of droop. A direct
reservoir starting at the S8 ceiling of 5.5 V can lose only 1.0 V before it
reaches the S2 floor of 4.5 V. Both columns give ideal lower bounds at
1.791 fF/µm² minimum MIM density, before ripple, switch losses or routing.

| Pulse at 10 mA | Charge | Experiment, 1.5 V droop (C / plate area) | S8 to S2, 1.0 V droop (C / plate area) |
|---|---:|---:|---:|
| 100 ns (exploratory) | 1 nC | 0.667 nF / 0.372 mm² | 1 nF / 0.558 mm² |
| 1 µs (host minimum) | 10 nC | 6.67 nF / 3.72 mm² | 10 nF / 5.58 mm² |
| 10 µs (host nominal) | 100 nC | 66.7 nF / 37.2 mm² | 100 nF / 55.8 mm² |
| 100 µs (host maximum) | 1000 nC | 667 nF / 372 mm² | 1000 nF / 558 mm² |

At 10 µs, the in-band plates alone occupy about 223 times the README’s
0.25 mm² draft footprint. S7 is open. Even the exploratory 100 ns pulse
would need 0.558 mm² of on-die plates in band. Stepped reservoir sizes
could measure the fuse’s blow energy. A change to the host current or pulse
assumptions would require a host decision record before sizing to that result.

## 4. Device ceiling and stress arguments

For each 3.3 V (`*_03v3`) or 6 V (`*_06v0`) MOS instance, record the
simultaneous instantaneous terminal voltages throughout startup, switching,
enabled idle, applied load, 1 ns load release and disable across the S9 grid and supplemental corners. The public GF180MCU design manual (§§14.1.2–14.1.4) gives DC gate-oxide
ceilings and operating supply ranges. The diode models also specify avalanche
parameters. S6 uses the following instantaneous voltage limits. Hot-carrier
lifetime and allowable substrate injection current remain unverified.

- **Gate-oxide dielectric (`|Vgs|`, `|Vgd|`, `|Vgb|`):** `≤ 3.63 V` for
  `*_03v3` (thin oxide) and `≤ 6.0 V` for `*_06v0` (6 V thick-oxide option),
  matching the foundry DC gate-to-any-terminal limits with no
  periodic-overvoltage credit.
- **Channel drain-to-source (`|Vds|`) and reverse source/drain-to-body
  junction (`V_db,rev`, `V_sb,rev`):** `≤ 3.63 V` for `*_03v3` and `≤ 6.0 V`
  for `*_06v0` (where `V_rev = V_diff − V_body` for NMOS and
  `V_body − V_diff` for PMOS when positive). The project screens the thin devices at 3.3 V + 10% and the thick devices at their 6.0 V nominal supply. GF180 §14.1.2 allows 10% supply overshoot. S6 takes zero overshoot credit on the thick-device drain and reverse-junction screens. The foundry’s 6.0 V DC limit in §14.1.4.2 applies across the gate oxide. The diffusion/body diodes `diode_nd2ps_03v3` and
  `diode_pd2nw_03v3` specify avalanche `bv` of 11 V and 10.5 V respectively.
  S6 limits reverse bias across each diffusion/body junction independently of channel stress. For example, drain and source can rise together relative to the body with zero Vds. The avalanche parameters identify junction breakdown in the model. The more conservative 3.63 V project screen comes from the operating class.
  The open PDK provides no HCI lifetime model. S6 grades instantaneous
  drain stress against the stated `|Vds|` bound. [GF180 operating conditions](https://github.com/google/gf180mcu-pdk/blob/de3240d7529a6970437ac3344820aaae7839f215/docs/physical_verification/design_manual/drm_14_1.rst)

  At S1 high line, a thin device directly across VIN and VSS has zero voltage headroom. S6 allows equality for a proven static rail tie and allocates zero overshoot beyond it. For each dynamic terminal pair, budget headroom for the measured switching excursion, numerical uncertainty and extracted supply/well movement within 3.63 V. Both baseline `otan` error amplifiers run from raw VIN. Their PMOS source/body ties follow VIN, while the drains are internal nodes and the shunt’s `xcomp` couples VOUT to its gate-drive node. A rail-tie argument cannot qualify those drains. If their dynamic margins cannot be demonstrated, signoff requires a lower regulated amplifier rail or devices rated for the excursions. The buck’s R2 uses 6 V devices to provide switching headroom. [Baseline regulator connections](../sim/active-regulation/regulators.spice) · [Buck device selection](https://github.com/2AMLogic/gf180-buck/blob/c55450c15907dd5c8c8a30b5cfedb1b7d72f76bf/spec/decision-records/0001-ratify-target-spec.md)
- **Forward source/drain-to-body junction (`V_db,fwd`, `V_sb,fwd`):**
  **`≤ 0.30 V`** instantaneous across both `*_03v3` and `*_06v0` (where
  `V_fwd = V_body − V_diff` for NMOS and `V_diff − V_body` for PMOS when
  positive). The 0.30 V limit is the project’s well-isolation screen. The
  0.571 V emitter–base voltage in `cold-start.json` describes one operating
  point of the vertical PNP at 125 °C. Establishing injection from a pump
  diffusion requires its own junction current at the applied bias. For the grounded-body pump NMOS a negative drain drives the N+/P-substrate diode into conduction. Its measured forward voltage gives no injected-charge allowance.
  The allowable injected current depends on junction area, temperature, pulse
  duration and guard collection. A voltage screen alone cannot establish that current. Any topology that forward-biases a MOS body junction above `0.30 V`
  fails S6 unless a new decision record establishes a foundry-backed injection
  limit and guard-collection proof. Two GF180 power designs explicitly budget
  forward conduction. The buck budgets 0.7 V across its freewheel body diode
  during dead time. The gate driver sizes a dedicated flyback diode and its
  metal path per ampere. The pump has no equivalent budget for current injected
  by its switching nodes, so its parasitic junctions retain the 0.30 V screen.
  [Buck dead-time loss budget](https://github.com/2AMLogic/gf180-buck/blob/c55450c15907dd5c8c8a30b5cfedb1b7d72f76bf/spec/decision-records/0001-ratify-target-spec.md) · [Gate-driver flyback decision](https://github.com/2AMLogic/gf180-gate-driver/blob/8f87cc902508e0fab12a0ef9b4a0e6238063a616/spec/decision-records/0011-low-side-power-switch-flyback-handling.md)
- **Well arrangement covered by S6.** S6 applies to NMOS bodies in the common P-substrate and ordinary N-wells for PMOS and vertical PNP devices. An isolated P-well inside a deep N-well introduces two additional junctions. The pinned `sm141064.ngspice` models them as `diode_pw2dw` and `diode_dw2ps`. An isolated-well implementation needs a revised S6 with signed forward and reverse operating limits and measurements for both junctions before it can qualify.
- **N-well/P-substrate junction:** for every ordinary N-well, measure the local
  well and substrate potentials at the same timestep. Grade peak reverse bias
  `max(0, V_well − V_sub)` against 3.63 V for a 3.3 V well and 6.0 V for a
  6 V well. Grade peak forward bias `max(0, V_sub − V_well)` against 0.30 V
  for both. A shared well must satisfy the limits of every device using it.
  The pinned `sm141064.ngspice` lists `diode_nw2ps_03v3` and `diode_nw2ps_06v0`.
  As for the diffusion/body diodes, the project uses their operating classes.
  The models' avalanche parameters (`bv=11` and `bv=14` V) describe breakdown.
  A vertical PNP's N-well base and P-substrate collector form this junction too.
- **MIM capacitors (`cap_mim_2f0`).** Require `|V_top − V_bot| ≤ 6.0 V` across every MIM capacitor at every instant.
- **Vertical PNP (`pnp_05p00x05p00`).** Screen the peak signed `V_base − V_emitter` over each transient against 0 V. A resolved positive value fails. Equal base and emitter potentials give zero reverse bias. For a dynamic peak within 50 mV of zero, halve the maximum timestep and tighten voltage tolerances until the sign is resolved against the observed changes, solver tolerance and printed precision. Withhold the grade while the sign is uncertain. A common net or ideal rail connection can establish the differential directly.
  The 3.63 V entry in the design manual rates thin MOS gate oxide. The vertical-BJT table lists forward VBE and collector–emitter breakdown for a different emitter geometry. A positive reverse emitter–base operating allowance for this device, temperature range and pulse regime remains open. [GF180 gate-oxide limits](https://github.com/google/gf180mcu-pdk/blob/de3240d7529a6970437ac3344820aaae7839f215/docs/physical_verification/design_manual/drm_14_1.rst#L48-L53) · [GF180 vertical-BJT electrical specifications](https://github.com/google/gf180mcu-pdk/blob/de3240d7529a6970437ac3344820aaae7839f215/docs/analog/spice/elec_specs/tables_clear/5_General_Specification8.csv)
- **Poly resistors.** The pinned GF180D model lists `ppolyf_u_1k` in the
  3.3 V area and `ppolyf_u_1k_6p0` in the 6 V area. Each model connects
  terminal 1 and terminal 2 to substrate terminal 3 through field-oxide
  capacitance. S6 adopts 3.63 V and 6.0 V as project screens for both |V1 − V3| and |V2 − V3| throughout the transient.
  The model table identifies voltage classes. It supplies no field-oxide
  lifetime rating for this switching waveform. [GF180 resistor model table](https://github.com/google/gf180mcu-pdk/blob/de3240d7529a6970437ac3344820aaae7839f215/docs/analog/model_parameters/LV/tables_clear/25_Resistor_Models.csv)
- **Timestep convergence:** any peak within `50 mV` of its S6 limit must be
  re-simulated at halved maximum timestep (`Δt` and `Δt/2`); S6 fails if the
  refined peak exceeds the limit or if `|V(Δt/2) − V(Δt)|` exceeds half the
  absolute distance between the refined peak and its limit. For an over-limit peak,
  this distance is the exceedance and the voltage check still fails. [GF180 chip operating conditions, §§14.1.2–14.1.4](https://gf180mcu-pdk.readthedocs.io/en/latest/physical_verification/design_manual/drm_14_1.html)

For a thin-device peak within 1 mV of 3.63 V, retain the unrounded
  peak and repeat at half the maximum timestep and with tighter voltage
  tolerances (start at `reltol=1e-6 vntol=1e-8`, then reduce both by 10).
  At a common timestep compare successive tolerance settings. At fixed
  tolerances compare successive timesteps. Use the largest observed change,
  the printed-voltage resolution, and `vntol + reltol × 3.63 V` at the
  tightest setting as an empirical resolution floor (take their maximum).
  A numerical crossing is resolved only when both refinements give the same
  side of the limit and the distance exceeds that floor. Record smaller
  margins as unresolved and withhold a pass. Every measured excursion above
  3.63 V remains a reported exceedance. For a terminal wired directly across
  ideal rails, the circuit connection establishes the exact differential.
  A rounded display of 3.63000 V alone cannot establish equality.

- S2/S8 limit VOUT relative to VSS. For the VOUT-to-ground reservoir they
  imply at most 5.5 V between plates while those bounds hold. A transistor
  connected to VOUT also has independently moving gate, source, drain and
  body potentials. Evaluate those differences directly.
- `nfet_10v0_asym` stays excluded: the PDK's own KLayout PCell fails the native
  deck (`CO.4`, `DF.6_MV`, `PL.4_MV`) at default settings. Using it needs its
  own decision record. Outputs above about 6 V are out of scope.
- A topology that meets the output by exceeding a rating is a failing result.

### First-order stress arguments for the candidate topologies

The high-line examples use VDD = 3.63 V. The first-order diode estimates assume a constant 0.7 V drop and full VIN clock swing.

- **Cross-coupled (latched) doubler.** A flying plate initially at 3.63 V
  with its bottom plate at ground can approach 7.26 V to ground as the bottom
  plate rises to 3.63 V. The flying capacitor can retain ~3.63 V between
  plates in the same interval. A disconnected internal node may reach this
  peak while the VOUT limiter is still holding 5.5 V. Use the chosen switch
  and well connections to check every terminal differential, including the
  phase overlap and the first cycles after the load disappears. Verify the
  limiter's response at VOUT separately. On a falling clock edge a flying
  diffusion below VSS forward-biases its NMOS drain/P-substrate diode by
  VSS − Vfly. On the delivery edge the boosted diffusion can lead the
  output-tied PMOS N-well by Vfly − VOUT. The selected pump exceeds 0.30 V
  in both polarities. To demonstrate joint S2/S3/S6 compliance, the same
  switch timing and body connections must deliver 10 mA in band for the
  full pulse and keep both signed diode excursions within 0.30 V from
  startup through release and disable at every S9 corner.
- **Dickson (diode-connected chain).** Each of the two interleaved chains has one diode-connected NMOS per flying stage plus an output rectifier. With one stage at 2.97 V, the unloaded estimate is 2 × 2.97 − 2 × 0.7 = **4.54 V**, only 40 mV above the loaded S2 floor before load loss. With two stages at 3.63 V, it is 3 × 3.63 − 3 × 0.7 = **8.79 V**. In the simulated chains the oscillator drives the plates from the regulated VR rail. Each stage gains at most its actual clock swing, and the grounded NMOS bodies raise the threshold as their sources rise. Use the loaded sentinel voltages and terminal stresses from the [generated chains](../sim/topology-compare/compare.py) for comparison.
  An internal stage feeding a 5.5 V output through a forward-biased diode
  can be near 6.2 V to ground. Determine the actual Vds, gate and junction
  voltages from the selected circuit and check limiting or isolation for
  each internal stage.
- **Pulsed bootstrap.** The top plate can approach 2·3.63 − 0.7 ≈ 6.6 V to
  ground. At a bottom-plate potential of 3.63 V this corresponds to about
  3.0 V across that ideal flying cap. Apply S8 to VOUT and check the
  half-bridge, diode and other devices against S6 during charge, boost and
  load release.
- **Clocking: internal oscillator vs external clock.** A 3.3 V-only shuttle pad
  ring gives no spare pin guarantee, and a pump that needs an external clock
  moves a speed-critical signal across a pad. Proposal: internal oscillator is
  the default; an external clock input is optional and test-only. The oscillator
  frequency across PVT sets C_fly and C_out through §3.1, so the minimum
  frequency over corners (not typical) is the sizing frequency.

This record names these candidates and does **not** choose; selection is the
follow-on record with simulated evidence.

## 5. Open items that this record cannot verify

- The native KLayout array report in gf180-efuse-otp lists 27 foundry
  `EF.*` checks and zero violations on the drawn array. The report covers
  that layout only. Whether the foundry permits pump metal or a MIM
  reservoir over the fuse body remains open. The area budget takes no
  credit for that placement. [Native array DRC report](https://github.com/2AMLogic/gf180-efuse-otp/blob/fa9bcc4b104b6fa2eebc3d481856b1b0615c7090/layout/drc-array.native.report.json) · [eFuse issue #60](https://github.com/2AMLogic/gf180-efuse-otp/issues/60)
- The candidate schematic tests the 100 MHz assumption. Extracted clock and interconnect loading, full-grid cold start and the FSL allocation still require verification on the routed circuit. The hot passive-cross control reaches 4.61299 V at 10 mA, leaving 112.99 mV above the 4.5 V floor. Dividing that margin by the load current gives 11.299 Ω referred to the output. The loaded driver rail spans 2.76706–2.91923 V and the shunt draws 0.143118 mA on average. To allocate switch, route or via resistance, use the current in each conducting phase or sweep the extracted paths and measure VOUT. [Passive-cross control](../sim/active-regulation/records/controls.json)
- A compliant topology and well/bias arrangement that passes every §4 bound across the S9 grid, supplemental corners and 1 ns load-release transients remains open. The selected pilots fail S6. The predecessor baseline fails S5 on the 1 µs load pulse and S8 on release (§5).
- MIM density is taken from the simulation model, not a measured wafer value;
  the model's own corner spread is ±10%.

### Candidate measurements and remaining acceptance tests

In the measurements below, “selected schematic” refers to the 5 V circuit from the five-sentinel topology comparison. The standby campaign and the 135-case active-regulation baseline each use a different circuit. [5 V topology decision](../design/topology-selection.md)

- **Selected schematic.** The fixed-divider, regulated-amplifier design with PGOOD uses 56 + 56 flying and 109 reservoir MIM units. In the five shunt-enabled pilots, load starts rising at 10.000 µs, reaches 10 mA at 10.001 µs and starts falling at 20.000 µs. The 9.999 µs flat top falls short of S3. The archived probes establish 9.712555–9.806390 µs of continuous in-band dwell from the last recorded 4.5 V rising event. In every pilot the load starts less than 10 µs after the EN midpoint, too early to demonstrate the S4 hold. The bench starts from the operating point and lacks a reservoir-voltage measurement immediately before EN. The regraded S4 result is unknown in all five pilots. Across those five, the flat-top minimum is 4.61908 V at low line, the largest sampled 18–20 µs ripple is 33.72 mV at high line/cold, and the largest whole-run maximum and the largest measured post-edge peak coincide at 5.36289 V at SS/slow MIM/slow R/slow BJT, 25 °C and 2.97 V. All five fail S6 on forward drain/body bias in both pump NMOS and both pump PMOS devices. The largest excursion is 0.97568 V on `xn2` at FF/fast MIM/fast R/fast BJT, −40 °C and 3.63 V, against the 0.30 V limit. The low-line PGOOD failure is detailed in §6. At nominal the selected schematic draws 44.172 mA with EN high at zero load and 0.608 mA with EN low. The five-sentinel efficiency figures estimate output power as 10 mA × (VOUT maximum + VOUT minimum)/2 over 18–20 µs and divide by mean input power over that window. S10 uses time-averaged output power. The separate nominal energy probe below integrates both powers over the full 10 µs flat top. [Selected schematic, stimuli and raw-log replay](../design/topology-selection.md)

  The 18–20 µs ripple figures in the five archived pilots cover saved samples. The voltage at the interpolated 18 µs endpoint is unavailable, and the full flat-top spans exceed 100 mV, leaving those five S5 grades unknown. The selected circuit **fails S5 at nominal on the 1 µs host pulse**. With the pinned models and ngspice 47, VOUT spans 4.815521391–4.963298985 V over the complete 10 mA flat top (2.001–3.001 µs), giving **147.777595 mV p-p** against 100 mV. Reproduce with `python3 sim/topology-compare/compare.py probe --one-us --unit cross_coupled-nominal`. The separate `--short` diagnostic measures 147.778 mV p-p over 1.999 µs and 29.489 mV p-p in its final 1 µs. At SS MOS, fast MIM, slow resistors and BJTs, 125 °C and 2.97 V, the same 1 µs, 10 mA pulse spans 4.619203–5.071505 V over the full flat top, or **452.301 mV p-p**. For the same linear reservoir capacitance, this voltage span corresponds to 4.52 times the charge swing allowed by 100 mV (1.48 times at nominal). This also fails S5. Reproduce with the same command using `--unit cross_coupled-low_line`. F4 requires the net reservoir charge swing at this corner before signoff. [Run inputs and measurements](../sim/topology-compare/records/low-line-one-us.json) · [ngspice log](../sim/topology-compare/records/low-line-one-us.log.gz)

  All five archived pulses can be graded against S2 through both 1 ns edges. Each whole-run maximum is below 5.5 V. Each last rising crossing of 4.5 V precedes the load and the rail measures above 4.5 V again after release. A dip below the floor on either edge would require a later rising crossing. New decks also measure VOUT extrema over the complete pulse. The four GF180D model hashes identify the submitting host’s files. The fleet supplied no digests for the models loaded in these five pilots. Capture those digests on the executing runner when repeating the measurements.

  The archived release probe began at 20.001 µs. For each selected pilot the whole-run maximum equals its post-edge peak at the reported precision, bounding the falling edge as well. New comparison decks measure from the start of the 1 ns release through the end of the run. The regrade also includes signed PMOS well/substrate and vertical-PNP base/collector extrema. An unresolved well prevents an S6 pass. The screen retains each measured exceedance. Every dynamic peak within 50 mV on either side of its limit requires a halved-timestep rerun (§4). At a positive limit, an excess beyond the default solver resolution (1 µV + 0.001 × the limit) also fails the run. Smaller crossings and the signed PNP zero-bias excursions within 50 mV of zero await refinement. The nominal and low-line one-stage Dickson forward drain/body peaks (0.316417 V and 0.329021 V) and the nominal cross-coupled soft-start peak (0.314999 V) each fail the 0.30 V limit and require a rerun. The soft-start run also fails on its pump PMOS junctions.

  Replaying the five selected full-pump logs covers both ends of all 13 poly resistors. The largest 3.3 V-class magnitude is 3.63000 V at the bandgap OTA tail on VDD. The 6 V-class peak is 5.36289 V at the VOUT ends of the shunt and PGOOD dividers. The replay uses the measured end-to-VDD difference plus the constant bench VDD for two internal bias nodes. New decks measure each end against its local substrate directly. The archived standalone PGOOD ramp lacks that measurement for the VOUT end of its upper resistor. [Per-class extrema and missing terminals](../sim/topology-compare/records/comparison-regraded.json)

- **EN-low bias-cut variant.** Record 0002 measures time to first entry across 135 corners with the reference switched off during standby. Each recovery window ends 10 µs after the edge begins, before a further 10 µs of dwell can be observed. Its historical S4 flags describe its recovery probes. They provide no S4 passes under this record. Worst time to first entry is 9.4 µs at SS/slow MIM/slow R/slow BJT, −40 °C and 2.97 V. The baseline’s three S4 pilots start with the reference already biased. S4 applies from EN with a discharged reservoir and stable VIN in either architecture. The bias-cut variant has its own S6 failures and proposed 2 µA standby limit. Integration into the selected netlist and the gated standby decision remain open. [Standby record](0002-en-low-standby.md) · [Standby requirement](https://github.com/2AMLogic/gf180-charge-pump/issues/144) · [Integration](https://github.com/2AMLogic/gf180-charge-pump/issues/152)

All 135 cases of the baseline S9 grid ship in this revision as 65 primary traces in [`pvt.json`](../sim/active-regulation/records/pvt.json) and 70 remaining MIM-density cross traces in [`mim-cross.json`](../sim/active-regulation/records/mim-cross.json), simulated in ngspice 46 across five MOS process sections, three MIM density sections, three temperatures and `2.97/3.30/3.63 V` (`0.2 ns` maximum step). Slow and fast MOS track their resistor and BJT corners in the 135-case grid, and TT/FS/SF use typical passives; separate passive-cross, supply-ramp and timestep controls are in [`controls.json`](../sim/active-regulation/records/controls.json) and [`isolation.json`](../sim/active-regulation/records/isolation.json). Six EN-rising pilots (three with the discharge fixture and three unforced, each with `1 ns` load edges and a `0.999 µs` flat top at `10 mA` from 22.001 to 23.000 µs, short of the host’s 1 µs minimum) are in [`cold-start.json`](../sim/active-regulation/records/cold-start.json) ([`cold_start.py`](../sim/active-regulation/cold_start.py)), and three corners × three `1/10/100 µs` pulses (`1 ns` edges) are in [`host-pulses.json`](../sim/active-regulation/records/host-pulses.json) ([`host_pulses.py`](../sim/active-regulation/host_pulses.py)). The intact baseline decks use 108 distinct terminal pairs from `candidate.spice` and `regulators.spice`. Isolation controls that remove devices have fewer pairs.

| Review quantity | Result and scope |
|---|---|
| S2/S3/S5 | **`4.62248–5.10574 V`** across the full 10 mA hold over all 135 cases (`4.69170–5.10574 V` on the initial 65 in `pvt.json`). The largest **sampled** span in the S5 window (20–22 µs) is **36.21 mV** at FS MOS/fast MIM/typical R/BJT, 125 °C, 3.63 V. The deck does not force a sample at 20 µs. The enclosing 12–22 µs hold bounds the closed S5 window below 100 mV in every case. Its largest reported span is **`40.19 mV`** (`ss/ff/ss/ss/125C/2.97V`, `36.57 mV` on the initial 65). Section 3.1 estimates droop from the host load alone between two charge deliveries per period. In the regulated circuit, the reservoir charge swing is the integral of net capacitor current between the VOUT extrema, including pump delivery and current drawn by the load and shunt. An intact-loop passive-cross control (`ss` MOS, `ff` MIM/resistor/BJT, `125 °C`, `2.97 V`) lowers the loaded minimum to **`4.61299 V`** (112.99 mV above the floor, equivalent to 11.299 Ω at the 10 mA output). |
| S5 · 1 µs host pulse | **Baseline fails S5 at all three tested corners.** From the end of the 1 ns rising edge through the full 1 µs flat top (2.001–3.001 µs), VOUT spans **148.54 mV** p-p at nominal, **427.35 mV** at SS/slow MIM/R/BJT, 125 °C, 2.97 V, and **108.80 mV** at FF/slow MIM/fast R/BJT, −40 °C, 3.63 V. At hot low line VOUT falls from 5.11905 V at the end of the rising edge to 4.69170 V during the flat top. Each span exceeds the 100 mV limit even though VOUT stays in the S2 band. [Raw host-pulse logs](../sim/active-regulation/records/host-pulses) |
| S4 | In the three discharge-fixture pilot corners of [`cold-start.json`](../sim/active-regulation/records/cold-start.json) (with stable VIN so the bandgap starts settled at `1.208–1.234 V`), `VOUT` enters `[4.5, 5.5] V` within **`0.12164–0.18607 µs`** of the EN midpoint and stays in band for `20.813–20.877 µs` at zero load before the `10 mA` step. This baseline has no PGOOD. S4 is **unknown at all three baseline pilot corners**. The retained VOUT samples at time zero and just before the 1.001 µs EN midpoint do not establish the 1 mV discharge bound at the 1.000 µs ramp onset. Issue #84 separately reports 135 cases. Its per-corner decks and logs are external to this record, so full-grid S4 qualification remains open. [External startup and release report](https://github.com/2AMLogic/gf180-charge-pump/issues/84#issuecomment-7248343447) |
| Clock sizing | Across all 135 cases the slower of the two phases at 10 mA load spans **`122.83–343.83 MHz`**, computed from 20 elapsed periods at full load. |
| S6 | **Baseline FAILS S6** on the following MOS limits: (1) on `6 V` NMOS switches `xn1.xm`/`xn2.xm`, forward drain-to-body bias reaches **`0.75006–0.97838 V`** (`> 0.30 V`) in **all 135 of 135** cases when flying nodes dip below ground; (2) on `3.3 V` error-amplifier devices in `regshunt`, `\|Vds\|` reaches **`3.63013 V`** and reverse drain/body bias peaks at **`3.64875 V`**. The grid reports both above 3.63 V in **45 of 135** cases. See the numerical resolution of these readings below. Thick-oxide `\|Vgb\|`/`V_db,rev` reach **`5.75772 V`** (`≤ 6.0 V`), and thin-oxide `\|Vgd\|` reaches **`3.61669 V`** (fast MIM refines to `3.61671 V` at `0.025 ns`, see the per-corner results below). |
| S8 | **Candidate FAILS S8 on the 1 ns load release.** On the 135-case PVT deck's `100 ns` load release, `VOUT` (and reservoir MIM `xco`) peaks at **`5.44194 V`** (`ss/ss/ss/ss/25C/2.97V`). On the **`1 ns` `10 mA → 0` release** in [`cold-start.json`](../sim/active-regulation/records/cold-start.json), `VOUT` peaks at **`5.50468 V`** (discharged start) and **`5.50471 V`** (unforced start) at `ss/ss/ss/ss/25C/2.97V` (~39 ns after load reaches zero; persistent under `0.1 ns` / `0.05 ns` / `0.025 ns` refinement at `5.50480 V` / `5.50461 V` / `5.50469 V` discharged and `5.50478 V` / `5.50467 V` / `5.50469 V` unforced, per [`convergence.json`](../sim/active-regulation/records/convergence.json)), exceeding `5.5 V` by `4.7 mV` (`0.495 V` below the `6.0 V` MIM rating). These are pilot excursions. The cold-start and host-pulse records in this tree together exercise 1 ns releases at five distinct baseline corners. The isolation control named `one_ns_load` applies load in 1 ns and releases it in 100 ns. Issue #84 separately reports four failures in 135 cases and a 5.520182 V peak. The external report supplies context only. The discharged-start tolerance control below confirms the S8 failure at this corner. Full-grid 1 ns qualification remains open. S8 extends the host’s A1 DC corner to the transient as a project requirement. S6 separately screens device stress. [135-corner report, refined peaks and archive digest](https://github.com/2AMLogic/gf180-charge-pump/issues/84#issuecomment-7248343447) |
| S7 | The 246-PCell M4/M5 MIM coupon (`241` of `40 µm`, `1` of `26 µm`, `1` of `20 µm`, `3` of `8 µm`; `0.386868 mm²` active plates at `42.4 µm` DRC pitch in 19 columns) measures **`804.4 × 550.0 µm = 0.442420 mm²`** unwired. Native MIM-B DRC passes all 12 rule categories with zero violations, while full native DRC finds five expected density markers (`DCF.1b`, `M1.4`, `M2.4`, `M3.4`, `PL.8`) on the bare array. S7 is open, so this is a measurement and not margin inside a bound. Against the withdrawn 0.50 mm² figure only **`0.057580 mm²`** (`11.5%`) would have remained unstacked for switches, regulators, wells, guard rings, power delivery, fill and routing. [Coupon GDS](../sim/active-regulation/records/capacitors.gds) · [DRC receipts](../sim/active-regulation/records/coupon-drc.json) · [Layout economy](../sim/active-regulation/records/coupon-economy.json) |
| S10 / S11 (reported efficiency and idle current) | Across all 135 baseline cases at `10 mA`, the 20–22 µs settled VOUT extrema and mean input power give efficiency estimates at **`19.36–19.47%`** worst (`ff/ss/ff/ff/-40C/3.63V`, `68.979 mA` `I_VDD`), **`34.96–35.16%`** nominal (`TT/typical/25 °C/3.30 V`, `43.224 mA` `I_VDD`), and **`59.44–59.75%`** highest (`ss/ss/ss/ss/25C/2.97V`, `28.291 mA` `I_VDD`). In the separate host-pulse bench, the full-flat-top efficiencies over 5.001–15.001 µs are 19.43% at FF/slow MIM/fast R/BJT, −40 °C, 3.63 V, 35.08% at nominal TT, 25 °C, 3.30 V, and 58.71% at SS/slow MIM/R/BJT, **125 °C**, 2.97 V. Comparing a full pulse with the 59.44–59.75% settled bracket requires a matching **25 °C** run. Loaded average `I_VDD` spans **`27.052–68.979 mA`**. At **enabled idle (`EN` high, `I_load = 0`)**, settled `I_VDD` spans **`20.521–68.940 mA`** (`60.95–250.25 mW`, nominal **`43.150 mA`** / `142.40 mW`), including up to `131.535 mW` in the shunt. With **EN low at zero load**, the baseline stops the ring while the regulators remain biased. Its 135-case grid supplies no settled EN-low current. See the selected schematic and bias-cut measurements above. [Integrated pulse record](../sim/active-regulation/records/host-pulses.json) |

For each S10 interval, divide the integral of `VOUT × Iload` by the integral of `−VIN × I(VIN source)` over those same endpoints. Identify the window with each reported value. For S11, report settled input supply current in both `EN` high (`I_load = 0`) and `EN` low (`I_load = 0`) states alongside startup peak current, average on-load current, enabled idle power and reverse leakage with VOUT precharged. The operator designated S10 and S11 as reporting requirements. Enabled-idle dwell, repetition rate and permitted average power require a host allocation.

For the baseline S8 pilot at SS/slow MIM/R/BJT, 25 °C and 2.97 V, the 4.7 mV excursion is smaller than the default ngspice voltage tolerance term at 5.5 V (5.501 mV). The discharged-start control repeats the 1 ns, 10 mA → 0 release and measures the peak from 23 to 24 µs. At a 0.1 ns maximum step, tightening `reltol/vntol` from `5e-4/5e-7` to `1e-4/1e-7` moves the peak from 5.50502 to 5.50476 V. Halving the step at the latter settings gives **5.50415 V**. Its 4.15 mV excess exceeds both the largest observed change (0.61 mV) and the refined voltage tolerance term (0.5501 mV). The three complete runs support the S8 failure for this fixture. Five stricter attempts ended before completing the measurement window and contribute no peak. [Solver settings, decks and ngspice 47 logs](../sim/active-regulation/records/release-voltage-tolerance.zip)

At 10 mA, mean input power times the 1/10/100 µs flat-top duration gives baseline input energies of 0.143/1.427/14.264 µJ at nominal, 0.080/0.803/8.034 µJ at SS/slow MIM/slow R/slow BJT, 125 °C, 2.97 V and 0.251/2.504/25.040 µJ at FF/slow MIM/fast R/fast BJT, −40 °C, 3.63 V. A host event also costs the input energy during wake-up, both edges, release and shutdown, plus settled idle power times enabled dwell. Each extra microsecond at enabled idle costs 0.142 µJ nominal and up to 0.250 µJ on the baseline grid. [Pulse power measurements and integration windows](../sim/active-regulation/host_pulses.py) · [Pulse records](../sim/active-regulation/records/host-pulses.json)

On the **selected schematic** at TT/typical MIM/R/BJT, 25 °C and 3.30 V, the 10 mA flat top from 10.001 to 20.001 µs takes **1.45995 µJ** from VDD and delivers **0.49522 µJ** to the load (33.92%). A repeat integrating both windows reproduces 33.92% over the full flat top. In its final 2 µs (18.001–20.001 µs), the pump takes 0.29194 µJ and delivers 0.09905 µJ, giving **33.93%**. From the start of EN assertion through 24 µs the source supplies **3.49340 µJ**. Of this, 1.45069 µJ covers wake-up and enabled dwell before load, 1.46023 µJ covers the pulse including its two 1 ns edges, and 0.58248 µJ covers the following 3.998 µs at zero load with EN high. EN stays high at the end of this bench. Host-cycle energy remains open. At the host-specified repetition interval, integrate input power from enable through shutdown, add disabled-standby power over the remainder of the interval, and report delivered pulse energy divided by that total. Report the allocated enabled-idle dwell with each result. At nominal 3.30 V, each extra microsecond at enabled idle costs about 0.146 µJ on the selected circuit. Record 0002’s proposed 2 µA standby ceiling still requires verification on that circuit. To replay this pilot with the pinned PDK, render `python3 sim/topology-compare/pulse_energy.py --archived` into a deck beside `design/charge_pump.spice` and run ngspice 47 in that directory with `PDK_ROOT` set. [Energy probe](../sim/topology-compare/pulse_energy.py) · [Measurements and input hashes](../sim/topology-compare/records/nominal-pulse-energy.json) · [Raw log](../sim/topology-compare/records/nominal-pulse-energy.log.gz) · [Two-window integration deck and log](../sim/topology-compare/records/nominal-pulse-energy-windows.zip)

S9 specifies **junction temperature** (`.temp`). S6’s forward-bias screen assumes the junction stays at or below 125 °C. The baseline draws up to 177.61 mW at enabled idle at 125 °C (FF/fast MIM/fast R/fast BJT, 3.63 V) and 250.25 mW at the cold power extreme. The simulations prescribe device temperature. For sustained operation the maximum permitted ambient satisfies T_A,max ≤ 125 °C − θ_JA · P_avg, using package/board thermal resistance and total dissipated die power, including the host. For bursts, bound the peak rise from the dissipation waveform and transient thermal impedance. Include startup, enabled dwell, the pulse, shutdown, standby and repetition in that waveform. A 125 °C ambient leaves zero steady dissipation allowance at this junction limit. The package, host power share and duty are unallocated, so a numerical ambient or dwell rating and thermal signoff remain open.

For **Area-Eff**, audit the final routed core with pinned `klt economy`. Use the S7 area that #86 sets once it exists (S7 is open) and require bbox tightness 1.0. Report each dead margin, the largest empty regions and utilization. Identify the guard, matching, isolation and routing function of any proposed reserved space. The analog core needs a layout-derived utilization floor. On the capacitor-only GDS, utilization is 92.79% with zero edge margins, bbox tightness 1.0 and a largest connected empty region of 31,893.76 µm². Each MIM and its shielding and routing consume upper-metal area. Any increase in reservoir area to limit S8 transients also consumes S7 headroom. [MIM placement](../sim/active-regulation/records/capacitors.gds) · [Native MIM-B and full-deck coupon DRC](../sim/active-regulation/records/coupon-drc.json) · [KLT layout economy](../sim/active-regulation/records/coupon-economy.json)

The pump’s accuracy budget includes its on-die reference, since host A1 applies at VOUT. The sibling LDO explicitly excludes reference error from its ±2% regulator-only 3σ allocation. For the pump, budget the mean mismatch shift toward each limit plus three standard deviations of the corresponding per-draw extremum or trip error against the deterministic margin at that corner. For example, the 4.61299 V baseline trough leaves 112.99 mV for all additional downward errors at 10 mA. Even with zero mean shift and no other errors, that allows at most 37.66 mV of standard deviation. A release peak already above 5.5 V has no positive upper-side budget. Apply the same calculation to each PGOOD trip against its proposed directional range and to the trip separation using both trips from the same draw. A deterministic crossing outside its range must be corrected before assigning positive margin. This budgeting check guides design. The seeded joint pass count below measures performance without assuming independent or Gaussian reference and comparator errors. [LDO decision 0004, accuracy scope](https://github.com/2AMLogic/gf180-ldo/blob/9bf0eb14f09682946f68e2085e40e8a70dee0ede/spec/decision-records/DR-0004-spec-ratification.md)

For **statistical verification (T1 item 6)**, the reference, limiter, feedback ratio and PGOOD comparator introduce mismatch into S2, S8 and the §6 PGOOD indication. At nominal and separately at each deterministic worst corner for S2, S8 and PGOOD, propose 300 independent local-mismatch draws from the pinned GF180D models per corner. Record the model switches, seed list and failed runs. Report the joint pass count and a 95% exact binomial interval per corner. With 300/300 passes, the one-sided 95% lower bound is 0.9901. This states the resolution of the sample. This campaign is reporting-only until the host approves a joint yield target and confidence level. Archive the seeds, per-seed verdicts, model and netlist hashes, sample count, interval and negative-control outcome together. The deterministic S9 gates apply independently. Replay a seed with mismatch off, and deliberately force PGOOD low on an otherwise in-band pulse to verify that the grader rejects it. Compare each seed’s trips and waveforms with record 0003 under §6 and record the allocation revision and ratification status used for the joint count. Record hysteresis and false assertions below 4.5 V during startup, load and release. The selected comparator still needs an offset distribution. A deterministic PVT matrix supplies no mismatch yield.

The [integrated circuit and bench](../sim/active-regulation/screen.py), [regulator netlist](../sim/active-regulation/regulators.spice), [discharged EN-startup bench](../sim/active-regulation/cold_start.py) and [load-pulse bench](../sim/active-regulation/host_pulses.py) ship with this specification; their replay instructions are in the [candidate simulation record](../sim/active-regulation/README.md).

#### Terminal stress and failure controls

These are peak magnitudes in volts from simultaneous waveforms over all 135 complete 24 µs baseline grid traces ([`pvt.json`](../sim/active-regulation/records/pvt.json) + [`mim-cross.json`](../sim/active-regulation/records/mim-cross.json)). The `DB` and `SB` columns report peak unsigned magnitudes (dominated here by reverse bias), while `Forward DB` and `Forward SB` report peak forward PN-junction bias (`V_b − V_d` / `V_b − V_s` for NMOS, `V_d − V_b` / `V_s − V_b` for PMOS) graded against S6's `0.30 V` bound. [GF180 device operating limits, §14.1.4](https://gf180mcu-pdk.readthedocs.io/en/latest/physical_verification/design_manual/drm_14_1.html#device-voltage-limits)

| MOS class (135 cases) | GS | GD | GB | DS | DB | SB | Forward DB | Forward SB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 3.3 V | 3.21169 | 3.61669 | 3.21169 | 3.63013 | 3.64875 | 1.48056 | 0.16552 | 0.00010 |
| 6 V | 4.60831 | 4.69373 | 5.75772 | 5.44194 | 5.75772 | 3.63000 | 0.97838 | 0.02274 |

Ninety of the 135 baseline cases (`50 of 65` in `pvt.json`) exceed `3.3 V` on at least one `3.3 V` MOS terminal pair. Against S6's `3.63 V` thin-oxide bounds:
- **Thin gate pairs (`|Vgs|`, `|Vgd|`, `|Vgb| ≤ 3.63 V`):** all 135 cases stay below `3.63 V`. At SF MOS, typical R/BJT, 125 °C and 3.63 V, all three MIM corners place the grid peak of `|Vgd|` within 14 mV of the limit. The fast-MIM maximum is 3.61669 V on the grid. In the archived 0.2, 0.1, 0.05 and 0.025 ns refinements, fast MIM reaches **3.61671 V** (final change 3.12 µV). The slow-MIM reverse-DB runs also recorded thin GD at every step and reach **3.61668 V** (final change 0.16 µV). Both series satisfy the §4 half-margin check at each halving. Typical MIM records 3.61668 V on the 0.2 ns grid and still needs refinement. [Per-step terminal measurements](../sim/active-regulation/records/convergence.json)
- **Thin drain and reverse drain-body (`|Vds|`, `V_db,rev ≤ 3.63 V`):** in **45 of 135** baseline cases (`35 of 65` in `pvt.json`, i.e. every `3.63 V` input case) both `DS` (`3.63013 V` max on `xsh.xerr.xp2.xt`) and reverse `DB` (`3.64875 V` max on `xsh.xerr.xn1.xt`) exceed `3.63 V` (`3.64883 V` at `0.025 ns`), at the simulator’s default voltage tolerances. The DS excess spans only 0.066–0.134 mV. The largest reverse DB excess is 18.75 mV, but some DB excesses are also below 0.14 mV. All 45 are reported crossings at the grid settings. The 135-case grid maximum DS reading is `3.630134 V` (`+0.134 mV`) at `ss/ff/ss/ss/25C/3.63V` in `mim-cross.json`, and the `pvt.json` maximum is `3.630128 V` (`+0.128 mV`) at `ss/ff/ss/ss/125C/3.63V`. The startup refinement below runs the latter, the `pvt.json` DS hotspot (SS/fast MIM/slow R/slow BJT, 125 °C, 3.63 V); the 25 °C grid maximum is among the 44 remaining DS readings that still await tighter-tolerance refinement. At the 125 °C corner, the same 24 µs deck at 0.1 ns gives **3.63013973 V** with `reltol=1e-6 vntol=1e-8` (original 3.63012960 V). This peak still exceeds the 3.63 V limit. Three startup probes on that same device isolate the first 0.5 µs. At 0.1 ns, tightening the tolerances another decade changes the peak from 3.6301397266 to 3.6301397623 V. Halving the maximum step at those tighter settings gives **3.63013976 V**. The empirical resolution floor from §4 is 0.364 µV, below the 139.76 µV excess. This resolves a crossing during startup at this corner. Across the grid, the default voltage resolution term is about 3.63 mV (`vntol + reltol × 3.63 V`). All three SF/125 °C/3.63 V reverse-DB peaks, one at each MIM density, exceed it. Their excursions above 3.63 V are 18.35–18.75 mV. Grade those reverse-DB readings as failures. At the worst point the 0.025 ns result exceeds the limit by 18.83 mV and changes by only 0.0403 mV on the last halving. Complete the required timestep checks for the other two. The other 42 high-line reverse-DB readings and all 45 grid DS readings are below the default resolution in their excess above the limit. Of those DS crossings, the separate startup refinement resolves the one described above. The remaining 44 DS and 42 DB readings require tighter tolerances for individual disposition. To reproduce the startup control, unpack the archive and run `ngspice -b bench.cir` in each run directory with the pinned `PDK_ROOT`. [Startup measurements and model hashes](../sim/active-regulation/records/thin-ds-startup.json) · [Three decks and raw logs](../sim/active-regulation/records/thin-ds-startup.zip) [Operator decision on qualification timing](https://github.com/2AMLogic/gf180-charge-pump/issues/211) To replay, render the convergence decks, append those tolerances to the existing `.options` line in `s6-thin_ds-0.1ns.cir`, and run ngspice 47 with the pinned PDK. The independent forward-body failures below establish the baseline S6 failure. Thin forward `DB` stays at `0.16552 V` (`≤ 0.30 V`). [Voltage-tolerance control](../sim/active-regulation/records/thin-ds-voltage-tolerance.json) · [Raw log](../sim/active-regulation/records/thin-ds-voltage-tolerance.log.gz)
- **Convergence replay.** Run `python3 sim/active-regulation/convergence.py grade sim/active-regulation/records/convergence.json` from the repository root for per-step limit comparisons and each adjacent step’s change relative to half the distance to the limit. All three refinements exceed the bound for thin DS, reverse DB and both S8 pilots. All four thin GD measurements lie below it. The new assessment supersedes the historical record’s solver-artifact flag and binds the measurements by SHA-256. The historical archive contains the ngspice logs for all 20 units. Those logs reproduce all 12 S6 peaks. The eight S8 peaks can be regraded from the stored values, but their original release waveforms are absent from the archive. New collections store each S8 waveform in the ZIP named by `trace_archive`. Collection and regrading check each S8 row’s maximum recorded interval against its requested step with allowance for the printed timestamp precision. Its `trace.txt` member hashes to `trace_sha256` and contains the VOUT samples from the 23 µs release through 24 µs. [Per-step assessment](../sim/active-regulation/records/convergence-grade.json)
- **Thick-oxide forward drain-body (`V_db,fwd ≤ 0.30 V`):** in **135 of 135** baseline cases `6 V` NMOS pump switches `xn1.xm`/`xn2.xm` exceed `0.30 V` forward `DB` (`0.75006–0.97838 V`), clamping below-ground flying-node swings on the N+/P-substrate diode and **failing S6**. Thick-oxide gate, `|Vds|` and reverse `DB`/`SB` stay within `6.0 V` (`5.75772 V` max on the 135-case grid; on the `1 ns` release in `cold-start.json`, `6 V` `GD` reaches `4.70333 V` and `DS` reaches `5.50471 V`).

The intact controls + 135-case grid give up to `3.29956 V` thin `GS`/`GB`, `0.00057 V` thin forward `SB`, and `0.83129 V` peak forward emitter-base (`max_pnp_eb_v` = `max(V_e − V_b)` on `pnp_05p00x05p00`; reverse bias is measured separately). The superseding 111-pair screen also measures `max(V_b − V_e)`. Those 154 archived runs used the earlier 3.63 V screen. The largest signed peak was +5.52 × 10⁻³⁰ V during the supply ramp, which rounds to 0.000 V. Its sign needs refinement under the proposed §4 screen. [Reverse PNP evidence](../sim/active-regulation/README.md#reverse-emitter-base-screening)

**N-well/P-substrate results.** In the baseline schematic the substrate is node 0. Three zero-volt probes make `nw1 = nw2 = out` and `vr = drv` at every sample. The retained signed `out−0`, `drv−0` and `vin−0` extrema therefore give the well differentials directly. The vertical PNP bases and collectors are both grounded. Applying the §4 signs to the ngspice 47 logs gives the following peak biases across the 135 S9 cases. [Circuit and well connections](../sim/clock-cap-screen/candidate.spice) · [Integrated regulator bench](../sim/active-regulation/screen.py) · [Signed extrema logs](../sim/active-regulation/records/reverse-pnp/logs)

| Well connection | Applicable reverse limit | Peak reverse (V) | Peak forward (V) |
|---|---:|---:|---:|
| VIN, 3.3 V PMOS | 3.63 V | 3.63000 | 0.00000 |
| VR, 3.3 V and 6 V PMOS | 3.63 V and 6.0 V | 3.19750 | 0.00000 |
| NW1 and NW2, 6 V pump PMOS | 6.0 V | 5.44195 | 0.00016 |
| Ground, PNP bases | 3.63 V | 0.00000 | 0.00000 |

At high line the ideal VIN source fixes its well at exactly 3.63 V at every timestep. On the six 1 ns release pilots the pump wells reach 5.50471 V reverse. Opening the shunt at FF/−40 °C/3.63 V raises them to 6.27641 V, failing the 6.0 V limit in that negative control. The intact grid passes this junction screen and still fails the MOS limits above. Extracted verification must use the local well and substrate nodes across every S6 regime, including disable and release, since well resistance and substrate bounce can invalidate the schematic equalities. [Replay of signed well extrema](../sim/tests/test_candidate_spec_evidence.py)

At FF/−40 °C/3.63 V, opening the output shunt drives the reservoir to 6.27646 V and the 6 V MOS gate/body and drain/body magnitudes to 6.38250 V. This negative control violates both S8 and the 6 V project screen. Report it alongside the operating circuit's worst cases. The older ideal-shunt topology also reached 5.945 V NMOS body-referenced and approximately 0.991 V forward junction on its shunted grid, then 6.370 V body-referenced with its shunt open under trapezoidal integration. That baseline uses different feedback and transistor waveforms. [Earlier 149-trace terminal record](../sim/clock-cap-screen/README.md#mos-terminal-stress-and-output-limiter)

For **electromigration and body current**, extract the actual current paths and measure each switching metal segment, via array, body tie and supply entry under load, release and worst-case inrush. Check directed or bidirectional current, temperature, duty and parallel via sharing against the applicable GF180 reliability limits at 125 °C. As an initial routing bound, carrying the 68.979 mA measured average through one unidirectional trunk at 125 °C requires at least 45.99 µm of 11 kÅ MetalTop at 1.5 mA/µm, or 102.96 µm on M1–M4 at 0.67 mA/µm. A transition limited to 0.18 mA per cut requires at least 384 equally sharing vias. These figures use the foundry limit directly. The actual branch currents, current sharing and additional margin must be checked on the routed design. [GF180 electromigration rules](https://gf180mcu-pdk.readthedocs.io/en/latest/physical_verification/design_manual/drm_14_2.html)

### Selected-circuit qualification before design signoff

The operator assigned the EE findings F1–F7 to design signoff under #211. The row numbers and limits in the table below govern the 5 V implementation. Run 3 uses the 10 V-device pump. Its governing row set is the HV specification named in #210, including the limits for its 10 V devices. That row set still requires separate ratification. The five-sentinel and predecessor-grid results above establish the gaps for the 5 V design. [EE findings](https://github.com/2AMLogic/gf180-charge-pump/pull/6#issuecomment-7392587810) · [Operator ruling](https://github.com/2AMLogic/gf180-charge-pump/issues/211#issuecomment-7400625249)

| EE finding | Evidence required before design signoff |
|---|---|
| F1 · S6 device stress | Correct switching or body bias. Measure signed diffusion/body and well stress for both pump polarities from startup through load release and disable. A flying diffusion falling below VSS forward-biases the grounded-body NMOS diode (selected peak 0.97568 V against the 0.30 V limit), and the output-tied PMOS wells also see forward bias, so verify both junction types after the correction. Verify the 0.30 V forward limit and refine near-limit peaks under S6. |
| F2 · PGOOD | Correct the low-line loss of readiness by reducing trip error or increasing loaded headroom. Demonstrate both ramp trips, first assertion, sustained readiness through a valid pulse with S5 ripple, and the response to forced undervoltage against record 0003’s proposed voltage and timing limits (§6). |
| F3 · S2/S8/S9 voltage | Run the selected netlist across all 135 S9 corners and the §2 supplemental passive crosses. Capture the digests of the loaded models on each executing runner. The five archived selected-circuit pilots have 9.999 µs flat tops and carry no model digests, so they are provisional evidence only: signoff reruns the selected circuit over S9 with full 1, 10 and 100 µs holds and phase-swept releases and records those digests. Grade the loaded band, startup, enabled idle and the peak from the start of each S8 release through the following enabled-idle interval. Use the worst phase and release duration from the F4 sweep for each corner. |
| F4 · S3/S5 host pulses | Apply 10 mA for full 1, 10 and 100 µs flat tops timed between the end of the rising edge and the start of release. Use a 1 ns rising edge and repeat each pulse at all three S8 release durations. Grade voltage and stress through both edges and the flat top, plus ≤100 mV p-p in each S5 window. Repeat the three failing 1 µs baseline cases on the selected circuit as part of S9, including load-step recovery from the end of the rising edge. Over the first microsecond, integrate the reservoir current between the voltage extrema and compare the net charge swing with the charge the reservoir stores across 100 mV at that corner. |
| F5 · S4 wake-up | At each corner, verify reservoir discharge at EN assertion with VIN stable and load zero. Measure the last in-band entry against the 10 µs deadline. On the S4 bench, schedule the load at least 20 µs after the EN midpoint to observe a full 10 µs at zero load even at the entry deadline. Separately exercise the earliest load allowed by record 0003’s proposed 100 ns continuous-high qualifier. |
| F6 · S9/PGOOD mismatch | Run 300 seeded draws at nominal and at each nominated worst corner. Report signed trip errors relative to 0003’s nominal 4.720 V rising and 4.540 V falling. Use its per-direction ranges, minimum separation and waveform checks for the PGOOD component of each joint S2/S8/PGOOD count. Identify the allocation revision, failed runs and per-corner 95% binomial intervals. Grades against the proposed allocation are provisional. S9 requires the report and sets no yield threshold. |
| F7 · S10/S11 power | Across S9, report full-pulse input and output energy, efficiency, and settled zero-load input current with EN high and low. Identify each worst corner. At the host’s allocated dwell and repetition rate, account for enable through shutdown and the standby interval, check reverse current and verify the junction-temperature budget. |

For F3 and F4 at design signoff, measure the local pump period between consecutive rising edges of the same pump clock at each S9 grid and supplemental corner. At every corner, cross each 1, 10 and 100 µs pulse with linear 10 mA → 0 releases of 1, 10 and 100 ns. The 1 ns host edge and the archived 100 ns grid edge bracket a decade-spaced intermediate check. For each of the nine combinations, shift the entire load waveform across one enabled-idle period after readiness qualifies, preserving the 1 ns application edge, full flat top and chosen release duration. Record application and release phase against the clock at each edge, since loading can change the period. Halve the spacing across the period and refine around the worst loaded trough, release peak, S5 ripple and S6 stress. Report each worst value with its application and release phases, corner, pulse width and release duration. The three specified slew tests establish grades at those durations. Qualifying a host with other release waveforms requires covering its slew envelope. Demonstrate that both edges have phase coverage and that further refinement resolves the margin to each limit. For any gap that could change a grade, establish a conservative bound or keep the grade open.

The three pulse widths qualify only those widths. A claim covering intermediate host settings requires a pulse-duration sweep or a conservative transient bound across the claimed range, including load recovery and release at each clock phase. Pulses ending at the same phase can release from different shunt and reservoir states. Apply the same S2, S5, S6, S8 and PGOOD checks.

For host signoff, retain the fixed 10 mA sweep as the pump rating test. Exercise the current-limited host or cover the agreed total rail-current envelope across the same corners, pulse widths, phases and applicable edge rates. Record VOUT current and fuse current separately. Verify A2 through the complete flat top, S2 through both edges, S5 in its specified window, S6 throughout the transient, and S8 from release through enabled idle. Under record 0003, qualify PGOOD before application and require it to stay high through each valid pulse. Include the host’s abort response in the forced-undervoltage test. Host compatibility remains open until the limit or envelope and these checks are demonstrated.

Issues #57 and #58 track deterministic and mismatch qualification after target ratification. Extracted verification remains due under #59. The standby requirement in #144 precedes Run 3 GDS. The host still needs to allocate duty and thermal margin. [PVT](https://github.com/2AMLogic/gf180-charge-pump/issues/57) · [Mismatch](https://github.com/2AMLogic/gf180-charge-pump/issues/58) · [Extraction](https://github.com/2AMLogic/gf180-charge-pump/issues/59) · [Standby](https://github.com/2AMLogic/gf180-charge-pump/issues/144)

## 6. Interface

| Pin | Direction | Description |
|---|---|---|
| VDD | in | 3.3 V supply, S1 |
| VSS | in | ground |
| EN | in | 3.3 V enable. Low requests the pump and output off. It stops the selected oscillator. The bias stays powered and output isolation requires verification. |
| PGOOD | out | With EN high, indicate readiness for the host program pulse. Record 0003 proposes rising and falling VOUT trip ranges, ripple rejection and host timing. Verify readiness across S9 and mismatch. |
| VOUT | out | program supply to the host OTP block |

The selected subcircuit exposes exactly these five pins. It uses the internal clock and fixed shunt divider. S8 applies at that fixed setting. `CLK_EXT` is a test-clock option for a future implementation and `TRIM[1:0]` belongs to the programmable stretch proposal.

Record 0003 implements the allocation requested in #215. Its status is **proposed** and requires separate ratification. With EN high, the proposed VOUT trips are 4.700–4.740 V rising and 4.520–4.560 V falling, with at least 140 mV between them. The host qualifies PGOOD after 100 ns continuously high, due within 10 µs of EN. The proposed headroom requires at least 4.780 V from qualification to load and a loaded trough of at least 4.600 V. [Host voltage and timing allocation](0003-pgood.md)

For design signoff, count crossings at 1.5 V on PGOOD. Require exactly one rise and one fall on the unloaded ramp. Halve the ramp rate until the pass/fail result is stable and both trip voltages agree within 1 mV. Verify discharged startup, uninterrupted readiness on valid 1, 10 and 100 µs pulses under S5 ripple and sense noise, and the forced-undervoltage response across PVT and mismatch. A sustained downward crossing of 4.500 V must drive PGOOD low within 50 ns. The host then has 50 ns from the PGOOD fall to cut program current to ≤0.1 mA and must keep the failed pulse terminated. [Waveform acceptance](0003-pgood.md#waveform-acceptance)

Across five archived ramps, 0/5 first rising trips and 1/5 first falling trips meet the proposed ranges. No pair reaches 140 mV separation. The logs give first crossings at one rate, leaving transition counts and rate convergence unmeasured. At SS/fast MIM/slow R/slow BJT, 125 °C and 2.97 V, the 4.74902 V rise and 4.74445 V fall both exceed their proposed upper limits. In the separate 10 mA pulse the first assertion occurs in band, but PGOOD subsequently falls to −0.00245 V while VOUT stays at or above 4.61908 V. This is a measured loss of readiness. The other four pilots hold PGOOD high over the flat top. Their archived logs leave readiness from qualification through pulse end unknown.

The 284:100 divider applies 100/384 of VOUT to the comparator (1.171875 V at 4.500 V). Its 1.23387 V low-line reference predicts a 4.73806 V trip before offset, against 4.74902 V rising and 4.74445 V falling. The five ramp references span 1.18551–1.23387 V. Even with ideal ratio and zero offset, this produces a 186 mV trip spread. Recentring the divider moves both extremes together. The measured up/down separation includes ramp dynamics. At this same corner the falling trip exceeds the loaded trough by 125 mV, consistent with the observed loss of readiness. Chatter requires a time trace counting transitions under ripple. [5 V PGOOD measurements](../design/topology-selection.md#pgood)

VOUT feeds the host OTP block’s gated program path. The host must establish
its current limit or agree its load envelope under §1. Section 5 specifies
the rail and PGOOD checks for that load. When EN is low, VOUT must not
back-drive VDD.

## 7. Ratification

On operator-approved merge, S1–S6 and S8 take effect as electrical targets, S9 as the required corner matrix with a reporting-only mismatch campaign, and S10–S11 as mandatory reporting rows. S7 stays open until a later decision record sets its area from the #86 minimum variant. Stretch goals remain outside this decision.

The operator must explicitly accept the revised S6 proposal to avoid resolved reverse emitter–base bias before ratification. Any later positive allowance requires device-specific evidence and operator approval. The independent EE and market reviewers judge the targets on the same commit. Under #211, selected-circuit qualification is due before design signoff. The [§5 qualification gates](#selected-circuit-qualification-before-design-signoff) carry the EE findings and the market concerns about release, readiness, standby and host-cycle energy. Record 0003 carries the proposed numerical PGOOD allocation under separate ratification. [Operator routing for PR #6](https://github.com/2AMLogic/gf180-charge-pump/pull/6#issuecomment-7400627891)

Neither reviewer may have authored the PR or the design. The operator then
approves that commit and `2am/ratification` must pass before merge. A new
commit requires both reviews and operator approval again.
