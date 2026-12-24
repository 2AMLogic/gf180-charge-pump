# Forward body-junction current and charge (issue #368)

Status: **partial, 2026-12-24.** Six of the eighteen cases are recorded, each one single-unit
run on the submitting host. The batch fleet refused every launch of the eighteen-case
request (`batch_no_capacity`, limit `shared_vcpu_budget`: 512–896 vCPU reserved by launch
reservations against a 224 vCPU budget with no instance running; three passes of
`--wait-for-capacity 600`). Nothing here changes the circuit, the screening bound or a spec
row; the junction repair stays under #147. [Bench](bench.py) · [Record](results/measurements.json)

## What was measured

The nine-corner screen's own 24 µs load deck ([`experiments/shunt-repair`](../../experiments/shunt-repair/README.md))
on the landed macro's routed circuit, `capacitance.spice.gz` with ideal conductors on the
stream before `vout` moved, at the nine corners of spec/0004 D3, at the 250 µA the screen
holds and at 10 µA. A 250 µA deck is the screen's deck with its `save` line extended and the
junction measurements added before its last line; every voltage figure it prints is the
screen's own, to every digit, and `check` refuses a 250 µA case whose readings differ from
the nine-corner record. A 10 µA deck is the same with the load source replaced and the load
named in its title.

Both junctions of every 6 V and 10 V MOSFET are measured: 176 devices, 352 drain-body and
source-body junctions, in eight classes `(model, junction)`. Per junction the deck reads the
peak forward current before the load edge, during the hold and anywhere, the settled average
and the largest reverse current; per class and for their total, the peak, the average and
the running charge in each microsecond of the transient.

**Sign convention.** ngspice's `ibd` and `ibs` are the junction's conduction current, positive
forward and negative reverse: a 5 V/ns ramp across a reverse-biased `nfet_06v0` test junction
leaves `ibd` at its picoampere leakage while the drain terminal carries 64 µA of capacitive
current, and a drain 0.8 V below the body reads +100 µA (`test_hv_junction_charge.py`). The
junction's capacitive current stays in the terminal currents and in no figure here. A class's
current is the sum of its junctions' forward currents, its charge their running total
`∫i dt` on the simulator's own output points, 0.2 ns apart at the coarsest.

## The six cases

`i250u-<corner>` is the screen's 250 µA; `i10u-<corner>` is 10 µA. "Peak at enable" and
"charge per enable" are the first microsecond after EN rises, until the load edge at 10 µs;
"hold" is the loaded 10–20 µs; the rates are the last microsecond of each phase. "Settled"
says the last two microseconds of each phase agree within 5 %, or within a picoampere.

| Case | Run | Class | Peak at enable (mA) | Worst junction | Charge per enable (pC) | Peak in hold (nA) | Rate, zero load (nA) | Rate, at load (nA) | Release microsecond (fC) | Rate after release (nA) | Settled |
| --- | --- | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `i10u-ff_125c` | local | `pfet_10v0_asym_db` | 17.1 | `xdut.xm139` | 11.1 | 11.5 | 0.791 | 0.808 | 0.788 | 0.791 | yes |
| `i10u-ff_125c` | local | `pfet_10v0_asym_sb` | 0.221 | `xdut.xm147` | 0.227 | 2.09e-16 | 2.09e-16 | 2.09e-16 | 2.09e-16 | 2.09e-16 | yes |
| `i10u-ff_125c` | local | `pfet_06v0_db` | 36.5 | `xdut.xm130` | 10.8 | 29.4 | 4.56 | 4.55 | 4.55 | 4.56 | yes |
| `i10u-ff_125c` | local | `nfet_06v0_db` | 42 | `xdut.xm355` | 27.2 | 0.000105 | 3.91e-06 | 3.92e-06 | 3.92e-06 | 3.91e-06 | yes |
| `i10u-ff_125c` | local | `pfet_06v0_sb` | 2.38e-05 | `xdut.xm117` | 9.4e-06 | 0.00258 | 7.94e-05 | 7.96e-05 | 7.97e-05 | 7.94e-05 | yes |
| `i10u-ff_125c` | local | `all` | 57.3 | all | 49.3 | 39.1 | 5.35 | 5.36 | 5.33 | 5.35 | yes |
| `i10u-high_hot` | local | `pfet_10v0_asym_db` | 20.3 | `xdut.xm155` | 16.4 | 17 | 0.77 | 0.783 | 0.77 | 0.764 | yes |
| `i10u-high_hot` | local | `pfet_10v0_asym_sb` | 0.0365 | `xdut.xm163` | 0.0407 | 2.09e-16 | 2.09e-16 | 2.09e-16 | 2.09e-16 | 2.09e-16 | yes |
| `i10u-high_hot` | local | `pfet_06v0_db` | 34.6 | `xdut.xm130` | 9.46 | 2.39 | 1.03 | 1.03 | 1.03 | 1.03 | yes |
| `i10u-high_hot` | local | `nfet_06v0_db` | 34.6 | `xdut.xm355` | 62.2 | 0.000364 | 1.94e-05 | 1.92e-05 | 1.93e-05 | 1.93e-05 | yes |
| `i10u-high_hot` | local | `pfet_06v0_sb` | 5.6e-05 | `xdut.xm117` | 4.39e-05 | 0.0249 | 0.00102 | 0.00102 | 0.00102 | 0.00102 | yes |
| `i10u-high_hot` | local | `all` | 53.7 | all | 88.1 | 17.9 | 1.8 | 1.81 | 1.8 | 1.8 | yes |
| `i250u-ff_125c` | local | `pfet_10v0_asym_db` | 17.1 | `xdut.xm139` | 11.1 | 20.5 | 0.791 | 1.4 | 0.793 | 0.791 | yes |
| `i250u-ff_125c` | local | `pfet_10v0_asym_sb` | 0.221 | `xdut.xm147` | 0.227 | 2.09e-16 | 2.09e-16 | 2.09e-16 | 2.09e-16 | 2.09e-16 | yes |
| `i250u-ff_125c` | local | `pfet_06v0_db` | 36.5 | `xdut.xm130` | 10.8 | 29.1 | 4.56 | 4.44 | 4.54 | 4.56 | yes |
| `i250u-ff_125c` | local | `nfet_06v0_db` | 42 | `xdut.xm355` | 27.2 | 0.000106 | 3.91e-06 | 3.88e-06 | 3.91e-06 | 3.91e-06 | yes |
| `i250u-ff_125c` | local | `pfet_06v0_sb` | 2.38e-05 | `xdut.xm117` | 9.4e-06 | 0.00254 | 7.94e-05 | 7.69e-05 | 7.98e-05 | 7.94e-05 | yes |
| `i250u-ff_125c` | local | `all` | 57.3 | all | 49.3 | 44.9 | 5.35 | 5.84 | 5.33 | 5.35 | yes |
| `i250u-high_hot` | local | `pfet_10v0_asym_db` | 20.3 | `xdut.xm155` | 16.4 | 33.4 | 0.77 | 1.47 | 0.781 | 0.764 | yes |
| `i250u-high_hot` | local | `pfet_10v0_asym_sb` | 0.0365 | `xdut.xm163` | 0.0407 | 2.09e-16 | 2.09e-16 | 2.09e-16 | 2.09e-16 | 2.09e-16 | yes |
| `i250u-high_hot` | local | `pfet_06v0_db` | 34.6 | `xdut.xm130` | 9.46 | 2.4 | 1.03 | 1.03 | 1.03 | 1.03 | yes |
| `i250u-high_hot` | local | `nfet_06v0_db` | 34.6 | `xdut.xm355` | 62.2 | 0.000366 | 1.94e-05 | 1.9e-05 | 1.94e-05 | 1.93e-05 | yes |
| `i250u-high_hot` | local | `pfet_06v0_sb` | 5.6e-05 | `xdut.xm117` | 4.39e-05 | 0.0248 | 0.00102 | 0.000993 | 0.00102 | 0.00102 | yes |
| `i250u-high_hot` | local | `all` | 53.7 | all | 88.1 | 34.3 | 1.8 | 2.5 | 1.81 | 1.8 | yes |
| `i250u-low_line` | local | `pfet_10v0_asym_db` | 16.1 | `xdut.xm139` | 18.2 | 63.9 | 1.45 | 4.36 | 1.52 | 1.46 | yes |
| `i250u-low_line` | local | `pfet_10v0_asym_sb` | 3.44 | `xdut.xm147` | 5.54 | 2.09e-16 | 2.09e-16 | 2.09e-16 | 2.09e-16 | 2.09e-16 | yes |
| `i250u-low_line` | local | `pfet_06v0_db` | 26.7 | `xdut.xm130` | 9.97 | 5.08 | 0.231 | 0.482 | 0.251 | 0.231 | yes |
| `i250u-low_line` | local | `nfet_06v0_db` | 31.8 | `xdut.xm355` | 36.7 | 0.000923 | 6.44e-05 | 6.4e-05 | 6.45e-05 | 6.43e-05 | yes |
| `i250u-low_line` | local | `pfet_06v0_sb` | 5.9e-05 | `xdut.xm117` | 4.02e-05 | 0.00231 | 7.38e-05 | 6.92e-05 | 7.34e-05 | 7.38e-05 | yes |
| `i250u-low_line` | local | `all` | 48.5 | all | 70.4 | 68.6 | 1.69 | 4.84 | 1.77 | 1.69 | yes |
| `i250u-sf_m40c` | local | `pfet_10v0_asym_db` | 17.9 | `xdut.xm155` | 3.4 | 0.00441 | 0.000869 | 0.000874 | 0.000867 | 0.000869 | yes |
| `i250u-sf_m40c` | local | `pfet_10v0_asym_sb` | 7.72e-09 | `xdut.xm163` | 2.04e-07 | 8.16e-28 | 8.16e-28 | 8.16e-28 | 8.16e-28 | 8.16e-28 | yes |
| `i250u-sf_m40c` | local | `pfet_06v0_db` | 43.7 | `xdut.xm130` | 3.92 | 0.000867 | 0.00052 | 0.00052 | 0.00052 | 0.00052 | yes |
| `i250u-sf_m40c` | local | `nfet_06v0_db` | 43.7 | `xdut.xm355` | 39.1 | 3.51e-05 | 2.39e-06 | 2.4e-06 | 2.4e-06 | 2.4e-06 | yes |
| `i250u-sf_m40c` | local | `pfet_06v0_sb` | 3.84e-10 | `xdut.xm117` | 1.08e-07 | 0.000154 | 1.09e-05 | 1.08e-05 | 1.09e-05 | 1.09e-05 | yes |
| `i250u-sf_m40c` | local | `all` | 47.5 | all | 46.4 | 0.00522 | 0.0014 | 0.00141 | 0.0014 | 0.0014 | yes |

Charge through every measured junction over a session, in nC:

| Pulse per cell | Pumping time | Enables | Session | Duty | `i10u-ff_125c` (local) | `i10u-high_hot` (local) | `i250u-ff_125c` (local) | `i250u-high_hot` (local) | `i250u-low_line` (local) | `i250u-sf_m40c` (local) |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 µs | 11.3 ms | once per session | 8 h | 3.9e-07 | 154 | 51.9 | 154 | 51.9 | 48.5 | 0.0404 |
| 1 µs | 11.3 ms | once per session | 168 h | 1.9e-08 | 3.24e+03 | 1.09e+03 | 3.24e+03 | 1.09e+03 | 1.02e+03 | 0.848 |
| 1 µs | 11.3 ms | once per pulse | 8 h | 3.9e-07 | 0.555 | 0.993 | 0.555 | 0.993 | 0.793 | 0.523 |
| 1 µs | 11.3 ms | once per pulse | 168 h | 1.9e-08 | 0.555 | 0.993 | 0.555 | 0.993 | 0.793 | 0.523 |
| 1 ms | 11.3 s | once per session | 8 h | 3.9e-04 | 154 | 51.9 | 154 | 51.9 | 48.6 | 0.0404 |
| 1 ms | 11.3 s | once per session | 168 h | 1.9e-05 | 3.24e+03 | 1.09e+03 | 3.24e+03 | 1.09e+03 | 1.02e+03 | 0.848 |
| 1 ms | 11.3 s | once per pulse | 8 h | 3.9e-04 | 0.615 | 1.01 | 0.621 | 1.02 | 0.847 | 0.523 |
| 1 ms | 11.3 s | once per pulse | 168 h | 1.9e-05 | 0.615 | 1.01 | 0.621 | 1.02 | 0.847 | 0.523 |
| 1 s | 3.13 h | once per session | 8 h | 3.9e-01 | 154 | 52 | 160 | 59.8 | 84.1 | 0.0405 |
| 1 s | 3.13 h | once per session | 168 h | 1.9e-02 | 3.24e+03 | 1.09e+03 | 3.24e+03 | 1.1e+03 | 1.05e+03 | 0.848 |
| 1 s | 3.13 h | once per pulse | 8 h | 3.9e-01 | 60.9 | 21.4 | 66.4 | 29.2 | 55.3 | 0.538 |
| 1 s | 3.13 h | once per pulse | 168 h | 1.9e-02 | 60.9 | 21.4 | 66.4 | 29.2 | 55.3 | 0.538 |

## Reading

- **The forward charge is a start-up event.** Each enable carries **46.4–88.1 pC** through
  the measured junctions, peaking at **47.5–57.3 mA**, all of it within the first microsecond
  after EN rises. The largest part is the drain-body junction of the two diode-connected
  stage-1 clamps `xdut.xm353` and `xdut.xm355` (`nfet_06v0`, body at the substrate): 16–22 mA
  each and 27.2–62.2 pC of the total. The stage-1 switches' drain-body junctions
  (`pfet_06v0`, worst `xdut.xm130`) carry 4.5–7.3 mA each and 3.92–10.8 pC; the stage-2 and
  stage-3 switches (`pfet_10v0_asym`, worst `xdut.xm139` or `xm155`) 16–20 mA per class and
  3.4–18.2 pC.
- **After start-up the current settles to picoamperes and nanoamperes.** With the pump enabled
  and no load the total is **1.4 pA** at `sf`, −40 °C, 1.69–1.8 nA at `low_line` and `high_hot`
  and **5.35 nA** at `ff`, 125 °C. Under 250 µA it is 1.4–5.84 nA, and under 10 µA it is the
  zero-load rate to within 1 %.
- **The load does not change the start-up.** The 10 µA and 250 µA decks agree to every printed
  digit until the load edge, as the same circuit state must.
- **The worst-voltage corner is not the worst-current corner.** `sf`, −40 °C holds the
  screen's worst forward voltage, 1.00287 V on `xdut.xm148`, and the smallest currents: at
  −40 °C the junction conducts 4000 times less for the same bias than at 125 °C. The hot
  corners `ff`, 125 °C and `high_hot` carry the charge.
- **Every case fails the voltage screen as the nine-corner record does:** 113 forward
  exceedances at each load, the worst 0.84916 V on `xdut.xm156` at `high_hot`, 0.80033 V on
  `xdut.xm353` at `ff`, 125 °C, 0.85261 V at `low_line` and 1.00287 V at `sf`, −40 °C. No
  exceedance is on a junction this bench does not measure.
- **Release.** The 1 ns load release at 20 µs adds at most **5.3 fC** and the rate afterwards
  returns to the zero-load rate.

## Session charge

The session of [#366](https://github.com/2AMLogic/gf180-charge-pump/issues/366): 11,264
cells, one at a time, a pulse of 1 µs, 1 ms or 1 s each, so **11.3 ms to 3.13 h of pumping**,
in a session of eight hours or a week. Each enable repeats the start-up charge, each pulse the
release charge; the pumping time runs at the loaded rate and the rest of the session, for a
pump enabled throughout, at the zero-load rate. Duty is pumping time over session time. The
table gives the total in nC for each recorded case.

- **A pump enabled throughout injects most while idle.** The zero-load rate runs for the
  whole session: **51.9 nC in eight hours** at `high_hot` and **154 nC** at `ff`, 125 °C,
  against under 0.1 nC from the single enable and the pulses; a week reads 1.09 µC and
  3.24 µC. The cold corner reads 0.04 nC in eight hours.
- **A pump enabled once per pulse injects the start-up charge 11,264 times:**
  **0.52–0.99 nC**, of which the pulses themselves carry under 1 %.

## The limit

The screen scores a voltage: this repository's proposed **0.30 V forward body-junction bound**
(`sim/harness/terminal_stress.py`, the S6 bounds of `design/topology-selection.md`), which
every case exceeds. The PDK carries no forward-junction current or charge limit, and no
substrate-injection or latch-up figure, and the device cards hold no parasitic bipolar to the
substrate or to neighbouring wells: the simulated current does not show where the injected
carriers go, or whether latch-up can result. **No foundry limit is available, so harmlessness
is not shown.** The 0.30 V bound is not relaxed and the miss stays disclosed under #147.

## What this record does not show

- **Twelve cases are not run:** 10 µA at `nominal`, `low_line`, `release`, `high_cold`,
  `ff_25c`, `fs_m40c` and `sf_m40c`, and 250 µA at `nominal`, `release`, `high_cold`, `ff_25c`
  and `fs_m40c`. The six recorded corners bound nothing that is not measured: the two hottest
  and the coldest are here, and the five unrun 250 µA corners lie between their forward
  voltages. Run the request when the fleet has capacity (below).
- **Self-heating, ageing and silicon effects** are not simulated; the currents are the
  foundry cards' at the corner's temperature.

## Replay

Set `PDK_ROOT` to the parent of the pinned GF180D installation and run from the repository
root. `check` regenerates every deck and the circuit, binds each log to its deck and its
include, re-reads every measurement and compares the 250 µA cases with the nine-corner
record; `report` prints the tables above.

```sh
python3 layout/hv/probes/junction-charge/bench.py check
python3 layout/hv/probes/junction-charge/bench.py report
```

The eighteen cases on the fleet, which `collect` joins to the single-unit runs already
recorded, and refuses a case two runs both passed:

```sh
python3 layout/hv/probes/junction-charge/bench.py render "$work/fleet"
klt sim "$work/fleet/request.json" --backend batch --wait-for-capacity 600 \
    --capacity-retries 3 -o "$work/fleet/run" --report-out "$work/fleet/run/report.json"
python3 layout/hv/probes/junction-charge/bench.py collect "$work/fleet/run" \
    --local i250u-high_hot="$work/probe/i250u-high_hot/run" --output "$work/results"
```

One case on the submitting host, as a probe and never as the matrix:

```sh
python3 layout/hv/probes/junction-charge/bench.py render "$work/probe/i250u-high_hot" --case i250u-high_hot
klt sim "$work/probe/i250u-high_hot/request/request.json" --backend local \
    -o "$work/probe/i250u-high_hot/run" --report-out "$work/probe/i250u-high_hot/run/report.json"
```
