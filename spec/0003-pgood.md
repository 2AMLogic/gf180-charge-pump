# 0003 — PGOOD for the OTP program supply

Status: proposed

This amendment to 0001 §6 replaces the two 4.500 V point targets with a host
contract for starting and continuing a 10 mA program pulse. The bounds below
are design allocations. Ratification requires EE and market review.
[Operator ruling #215](https://github.com/2AMLogic/gf180-charge-pump/issues/215#issuecomment-7400626617) · [0001 §6 at PR #6 review](https://github.com/2AMLogic/gf180-charge-pump/blob/9422c619f1efc113f00641e6caf2ca26a3f8b61d/spec/0001-target-spec.md#6-interface)

## Voltage and error budget

With EN high, PGOOD asserts on the rising trip and deasserts on the falling
trip. Between trips it retains its state. EN low clears readiness. S2 still
requires 4.500–5.500 V at 10 mA. The pump needs additional headroom inside
that band to guarantee readiness at every operating corner.

| Quantity at VOUT | Proposed worst-case limit | Guaranteed headroom |
|---|---|---|
| Rising trip, unloaded slow ramp | 4.700–4.740 V | With zero load, VOUT must reach and hold at least 4.780 V by host qualification and until load application. This leaves ≥40 mV above the highest rising trip. |
| Falling trip, unloaded slow ramp | 4.520–4.560 V | On a normal 10 mA pulse, the instantaneous trough including ripple must be ≥4.600 V. This leaves ≥40 mV above the highest falling trip. |

About the nominal trips of 4.720 V and 4.540 V, allocate ±8 mV to reference
spread, ±5 mV to divider-ratio error including mismatch, ±4 mV to comparator
offset and ±3 mV to the hysteresis network and remaining static errors.
These are maximum contributions referred to VOUT at the actual sense gain,
including gain interactions. Adding their magnitudes gives ±20 mV per trip.
The earlier circuit's 1.185–1.253 V reference span, multiplied by its 3.84
divider gain, already spans about 261 mV before offset. Meeting the new
reference allocation requires reducing the residual error across corners.
[Comparator and reference measurements](../design/topology-selection.md#pgood)

The smallest guaranteed hysteresis is 4.700 − 4.560 = 140 mV. Allow ±10 mV
of additional sense noise referred to VOUT. Even opposing noise peaks plus
the full S5 ripple use only 20 + 100 = 120 mV of that separation. The
startup and loaded headrooms each retain 30 mV after adverse noise. The
loaded trough already includes the full rail ripple.

For comparison, at SS MOS / fast MIM / slow R and BJT, 125 °C, 2.97 V,
the earlier circuit tripped at 4.74902 V rising and 4.74445 V falling.
VOUT settled to 4.61908–4.65055 V at 10 mA while PGOOD went low. The rail
trough clears the proposed worst falling trip by 59 mV. Across the five
pilots, the lowest settled no-load trough was 4.80077 V at FF/fast MIM,
R and BJT, −40 °C, 3.63 V, or 61 mV above the proposed worst rising trip.
The low-line extrema establish lost readiness. Counting transitions under
ripple requires a time trace.
[Ramp and loaded-pulse records](../design/topology-selection.md#pgood) · [High-cold no-load log](../sim/topology-compare/records/logs/cross_coupled-high_cold.log.gz)

## Host timing

Start the wait at the rising EN crossing of VDD/2 with S1 stable, the
reservoir discharged and the program path off. The host may start its load
as soon as PGOOD has been continuously high for 100 ns with EN high. A low
before load application revokes permission and restarts the qualifier.
Qualification is due within 10 µs of EN. The 100 ns high interval rejects
short startup glitches and consumes 1% of S4's wake budget. On timeout,
keep the load off, deassert EN and report a startup fault. Measure each
1, 10 or 100 µs flat top from the end of the 1 ns load rise.

Monitor PGOOD throughout programming. A falling edge latches a failed pulse
and the controller must turn off the program path (load current ≤0.1 mA)
within 50 ns of that edge, including sampling and switch turn-off. A VOUT
excursion that crosses down through 4.500 V and stays below it must produce
low PGOOD by 50 ns after that crossing. Thus at most 100 ns elapse from
sustained undervoltage to load removal, 10%, 1% and 0.1% of the three pulse
widths. An earlier trip starts the controller deadline earlier. Any S2
excursion during programming fails voltage compliance even during this
response interval. Recovery leaves the failed pulse terminated. A new
program operation requires a fresh EN and qualification sequence.

## Waveform acceptance

Use 1.5 V for both PGOOD logic crossings, as in 0001 §6. On a common time
axis save VOUT, PGOOD, EN, VDD, applied sense noise, the host's program gate
and current in the program path. Resolve the 1 ns load edges and every PGOOD
transition.

1. **Trips.** With EN high, settled bias, zero load and no injected noise,
   force VOUT slowly from below both limits to above both and back. Record
   VOUT at each PGOOD crossing. Require exactly one rise and one fall in
   their respective ranges and ≥140 mV between them. Halve the ramp rate
   until finite propagation delay no longer changes the pass/fail result
   and the measured trips agree within 1 mV.
2. **Discharged startup.** Record VOUT at EN rising to verify a 0 V initial
   reservoir. PGOOD must start low. At its first rise, require VOUT in S2
   and the sensed voltage (VOUT plus input-equivalent noise) at or above
   that case's rising trip. Mark the first uninterrupted 100 ns
   high interval, its end and the first load edge. Require qualification by
   EN + 10 µs, VOUT ≥4.780 V from qualification until load, and zero program
   current until qualified. Exercise the earliest permitted load edge. Also
   delay load in the S4 check. Require last band entry within 10 µs of EN
   and observe at least 10 µs in band at zero load after that entry.
3. **Valid pulses.** From qualified startup apply 1 ns edges around each
   full 1, 10 and 100 µs flat top at 10 mA. Grade VOUT continuously through
   the edges under S2 and release under S8. Check the loaded trough and
   measure S5 peak-to-peak over the last min(2 µs, flat-top duration).
   Exercise the 100 mV p-p ripple limit with the trough at 4.600 V and the
   ±10 mV sense noise at adverse phase as well as the pump's natural ripple.
   Require zero PGOOD falls from qualification through the end of the pulse.
4. **Forced undervoltage.** Halfway through each valid flat top, force VOUT
   to 4.499 V for 200 ns with +10 mV of sense noise opposing detection.
   Mark the downward 4.500 V crossing, PGOOD fall, program-gate turn-off
   and current falling to 0.1 mA. Require PGOOD low by crossing + 50 ns and
   load off by PGOOD fall + 50 ns. Restore VOUT to 4.780 V with EN still
   high. Require the fault to stay latched and the current to stay off even
   when PGOOD reasserts, through the originally scheduled end. Grade the
   induced S2 violation as a fault.

Before design signoff, run these checks on the selected circuit over the S9
PVT grid and supplemental passive corners in #57. Repeat on the seeded
mismatch draws in #58, retaining each trace, trip pair, timing intervals,
failures and the joint pass count and confidence interval per corner.
The mismatch campaign reports yield. Target ratification can precede these
measurements under the operator's ruling.
[Qualification decision #211](https://github.com/2AMLogic/gf180-charge-pump/issues/211) · [PVT #57](https://github.com/2AMLogic/gf180-charge-pump/issues/57) · [Mismatch #58](https://github.com/2AMLogic/gf180-charge-pump/issues/58)
