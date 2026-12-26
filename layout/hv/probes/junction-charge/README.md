# Forward body-junction current and charge (issue #368)

**Complete as of 2026-12-26.** The [record](results/measurements.json) covers **all 18 cases**,
the nine corners at 250 µA and at 10 µA. Ten ran on the batch fleet and eight as individual
local probes. The highest measured start-up current is **62.1 mA** at `fs_m40c`, at both loads.
All 18 cases exceed the proposed 0.30 V bound. The repair stays under #147.

## What was measured

The [nine-corner screen](../../experiments/shunt-repair/README.md) supplies the 24 µs
load decks and the routed circuit, `capacitance.spice.gz`, with ideal conductors on the
stream before `vout` moved. The grid pairs each corner of spec/0004 D3 with 250 µA and
10 µA. The 250 µA decks extend the screen's `save` line and add junction measurements.
`check` rejects any difference from the corresponding voltage screen. A 10 µA deck also
changes the load source and names the load in its title.

Both junctions of every 6 V and 10 V MOSFET are measured: 176 devices, 352 drain-body and
source-body junctions, in eight classes `(model, junction)`. Per junction the deck reads the
peak forward current before the load edge, during the hold and anywhere, the settled average
and the largest reverse current; per class and for their total, the peak, the average and
the running charge in each microsecond of the transient.

**Sign convention.** ngspice's `ibd` and `ibs` are the junction's conduction current, positive
forward and negative reverse: a 5 V/ns ramp across a reverse-biased `nfet_06v0` test junction
leaves `ibd` at its picoampere leakage while the drain terminal carries 92 µA of capacitive
current, and a drain 0.8 V below the body reads +100 µA (`test_hv_junction_charge.py`). The
junction's capacitive current stays in the terminal currents and in no figure here. A class's
current is the sum of its junctions' forward currents, its charge their running total
`∫i dt` on the simulator's own output points, 0.2 ns apart at the coarsest.

## The cases

`i250u-<corner>` is the screen's 250 µA and `i10u-<corner>` is 10 µA. The enable peak and
charge cover 0–10 µs, including the EN rise at 100–102 ns. The hold covers 10–20 µs under
load. The release charge covers 20–21 µs, including the 1 ns load transition. Each rate
is the average over the last microsecond of its phase (9–10, 19–20 or 23–24 µs).
The bench reads enable charge from the running integral at 10 µs. For the smaller release
charge it multiplies the window average by 1 µs because the integral prints to six digits.
"Settled" means the last two microseconds of each phase agree within 5 % or 1 pA.

Verified 18 junction-charge simulations against the GDS, model, decks and logs.
| Case | Run | Class | Peak at enable (mA) | Worst junction | Charge per enable (pC) | Peak in hold (nA) | Rate, zero load (nA) | Rate, at load (nA) | Release microsecond (fC) | Rate after release (nA) | Settled |
| --- | --- | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `i10u-ff_125c` | local | `pfet_10v0_asym_db` | 17.1 | `xdut.xm139` | 11.1 | 11.5 | 0.791 | 0.808 | 0.788 | 0.791 | yes |
| `i10u-ff_125c` | local | `pfet_10v0_asym_sb` | 0.221 | `xdut.xm147` | 0.227 | 2.09e-16 | 2.09e-16 | 2.09e-16 | 2.09e-16 | 2.09e-16 | yes |
| `i10u-ff_125c` | local | `pfet_06v0_db` | 36.5 | `xdut.xm130` | 10.8 | 29.4 | 4.56 | 4.55 | 4.55 | 4.56 | yes |
| `i10u-ff_125c` | local | `nfet_06v0_db` | 42 | `xdut.xm355` | 27.2 | 0.000105 | 3.91e-06 | 3.92e-06 | 3.92e-06 | 3.91e-06 | yes |
| `i10u-ff_125c` | local | `pfet_06v0_sb` | 2.38e-05 | `xdut.xm117` | 9.4e-06 | 0.00258 | 7.94e-05 | 7.96e-05 | 7.97e-05 | 7.94e-05 | yes |
| `i10u-ff_125c` | local | `all` | 57.3 | all | 49.3 | 39.1 | 5.35 | 5.36 | 5.33 | 5.35 | yes |
| `i10u-ff_25c` | batch | `pfet_10v0_asym_db` | 12.7 | `xdut.xm139` | 2.94 | 0.00347 | 0.000683 | 0.000692 | 0.000684 | 0.000683 | yes |
| `i10u-ff_25c` | batch | `pfet_10v0_asym_sb` | 0.000829 | `xdut.xm147` | 0.00016 | 6.82e-22 | 6.82e-22 | 6.82e-22 | 6.82e-22 | 6.82e-22 | yes |
| `i10u-ff_25c` | batch | `pfet_06v0_db` | 40.6 | `xdut.xm130` | 4.72 | 0.00348 | 0.000913 | 0.000913 | 0.000913 | 0.000913 | yes |
| `i10u-ff_25c` | batch | `nfet_06v0_db` | 45.3 | `xdut.xm355` | 22.3 | 1.28e-05 | 7.49e-07 | 7.49e-07 | 7.49e-07 | 7.49e-07 | yes |
| `i10u-ff_25c` | batch | `pfet_06v0_sb` | 2.32e-09 | `xdut.xm117` | 4.27e-08 | 8.88e-05 | 4.26e-06 | 4.25e-06 | 4.26e-06 | 4.26e-06 | yes |
| `i10u-ff_25c` | batch | `all` | 51.5 | all | 30 | 0.00693 | 0.0016 | 0.00161 | 0.0016 | 0.0016 | yes |
| `i10u-fs_m40c` | batch | `pfet_10v0_asym_db` | 9.48 | `xdut.xm139` | 2.74 | 0.00249 | 0.00129 | 0.00129 | 0.00128 | 0.00129 | yes |
| `i10u-fs_m40c` | batch | `pfet_10v0_asym_sb` | 4.98 | `xdut.xm147` | 1.05 | 8.16e-28 | 8.16e-28 | 8.16e-28 | 8.16e-28 | 8.16e-28 | yes |
| `i10u-fs_m40c` | batch | `pfet_06v0_db` | 28.4 | `xdut.xm130` | 2.83 | 0.00204 | 0.000977 | 0.000977 | 0.000977 | 0.000977 | yes |
| `i10u-fs_m40c` | batch | `nfet_06v0_db` | 54.5 | `xdut.xm355` | 28.8 | 3.22e-05 | 2.82e-06 | 2.82e-06 | 2.82e-06 | 2.82e-06 | yes |
| `i10u-fs_m40c` | batch | `pfet_06v0_sb` | 3.63e-10 | `xdut.xm117` | 5.16e-08 | 9.77e-05 | 5.21e-06 | 5.21e-06 | 5.21e-06 | 5.21e-06 | yes |
| `i10u-fs_m40c` | batch | `all` | 62.1 | all | 35.4 | 0.00413 | 0.00227 | 0.00227 | 0.00227 | 0.00227 | yes |
| `i10u-high_cold` | batch | `pfet_10v0_asym_db` | 12.2 | `xdut.xm155` | 1.73 | 0.00304 | 0.000709 | 0.000709 | 0.000709 | 0.000709 | yes |
| `i10u-high_cold` | batch | `pfet_10v0_asym_sb` | 4.59e-07 | `xdut.xm147` | 2.7e-07 | 8.16e-28 | 8.16e-28 | 8.16e-28 | 8.16e-28 | 8.16e-28 | yes |
| `i10u-high_cold` | batch | `pfet_06v0_db` | 35.2 | `xdut.xm130` | 2.55 | 0.00155 | 0.000751 | 0.000751 | 0.000751 | 0.000751 | yes |
| `i10u-high_cold` | batch | `nfet_06v0_db` | 51.5 | `xdut.xm355` | 23.1 | 1.52e-05 | 1.2e-06 | 1.2e-06 | 1.2e-06 | 1.2e-06 | yes |
| `i10u-high_cold` | batch | `pfet_06v0_sb` | 3.38e-10 | `xdut.xm117` | 6.11e-08 | 0.000113 | 6.19e-06 | 6.19e-06 | 6.19e-06 | 6.19e-06 | yes |
| `i10u-high_cold` | batch | `all` | 54.5 | all | 27.4 | 0.00458 | 0.00147 | 0.00147 | 0.00147 | 0.00147 | yes |
| `i10u-high_hot` | local | `pfet_10v0_asym_db` | 20.3 | `xdut.xm155` | 16.4 | 17 | 0.77 | 0.783 | 0.77 | 0.764 | yes |
| `i10u-high_hot` | local | `pfet_10v0_asym_sb` | 0.0365 | `xdut.xm163` | 0.0407 | 2.09e-16 | 2.09e-16 | 2.09e-16 | 2.09e-16 | 2.09e-16 | yes |
| `i10u-high_hot` | local | `pfet_06v0_db` | 34.6 | `xdut.xm130` | 9.46 | 2.39 | 1.03 | 1.03 | 1.03 | 1.03 | yes |
| `i10u-high_hot` | local | `nfet_06v0_db` | 34.6 | `xdut.xm355` | 62.2 | 0.000364 | 1.94e-05 | 1.92e-05 | 1.93e-05 | 1.93e-05 | yes |
| `i10u-high_hot` | local | `pfet_06v0_sb` | 5.6e-05 | `xdut.xm117` | 4.39e-05 | 0.0249 | 0.00102 | 0.00102 | 0.00102 | 0.00102 | yes |
| `i10u-high_hot` | local | `all` | 53.7 | all | 88.1 | 17.9 | 1.8 | 1.81 | 1.8 | 1.8 | yes |
| `i10u-low_line` | local | `pfet_10v0_asym_db` | 16.1 | `xdut.xm139` | 18.2 | 22.6 | 1.45 | 1.53 | 1.46 | 1.45 | yes |
| `i10u-low_line` | local | `pfet_10v0_asym_sb` | 3.44 | `xdut.xm147` | 5.54 | 2.09e-16 | 2.09e-16 | 2.09e-16 | 2.09e-16 | 2.09e-16 | yes |
| `i10u-low_line` | local | `pfet_06v0_db` | 26.7 | `xdut.xm130` | 9.97 | 2.13 | 0.231 | 0.238 | 0.232 | 0.231 | yes |
| `i10u-low_line` | local | `nfet_06v0_db` | 31.8 | `xdut.xm355` | 36.7 | 0.000924 | 6.44e-05 | 6.5e-05 | 6.44e-05 | 6.44e-05 | yes |
| `i10u-low_line` | local | `pfet_06v0_sb` | 5.9e-05 | `xdut.xm117` | 4.02e-05 | 0.00233 | 7.38e-05 | 7.36e-05 | 7.38e-05 | 7.38e-05 | yes |
| `i10u-low_line` | local | `all` | 48.5 | all | 70.4 | 24.5 | 1.69 | 1.77 | 1.69 | 1.69 | yes |
| `i10u-nominal` | local | `pfet_10v0_asym_db` | 15.1 | `xdut.xm139` | 5.29 | 0.00365 | 0.000875 | 0.000875 | 0.000874 | 0.000874 | yes |
| `i10u-nominal` | local | `pfet_10v0_asym_sb` | 0.0103 | `xdut.xm147` | 0.00215 | 6.82e-22 | 6.82e-22 | 6.82e-22 | 6.82e-22 | 6.82e-22 | yes |
| `i10u-nominal` | local | `pfet_06v0_db` | 35.6 | `xdut.xm130` | 4.82 | 0.00102 | 0.000556 | 0.000556 | 0.000556 | 0.000556 | yes |
| `i10u-nominal` | local | `nfet_06v0_db` | 47.8 | `xdut.xm355` | 30.2 | 2.96e-05 | 2.18e-06 | 2.18e-06 | 2.19e-06 | 2.18e-06 | yes |
| `i10u-nominal` | local | `pfet_06v0_sb` | 6.77e-09 | `xdut.xm117` | 7.96e-08 | 0.000129 | 7.75e-06 | 7.75e-06 | 7.75e-06 | 7.75e-06 | yes |
| `i10u-nominal` | local | `all` | 58 | all | 40.3 | 0.00464 | 0.00144 | 0.00144 | 0.00144 | 0.00144 | yes |
| `i10u-release` | local | `pfet_10v0_asym_db` | 15.2 | `xdut.xm139` | 10 | 0.00503 | 0.000941 | 0.00094 | 0.000942 | 0.000939 | yes |
| `i10u-release` | local | `pfet_10v0_asym_sb` | 0.149 | `xdut.xm147` | 0.0345 | 6.82e-22 | 6.82e-22 | 6.82e-22 | 6.82e-22 | 6.82e-22 | yes |
| `i10u-release` | local | `pfet_06v0_db` | 31 | `xdut.xm130` | 5.45 | 0.000775 | 0.000266 | 0.000266 | 0.000267 | 0.000266 | yes |
| `i10u-release` | local | `nfet_06v0_db` | 42.5 | `xdut.xm355` | 38 | 3.02e-05 | 2.97e-06 | 2.95e-06 | 2.97e-06 | 2.97e-06 | yes |
| `i10u-release` | local | `pfet_06v0_sb` | 1.15e-08 | `xdut.xm117` | 3.48e-08 | 6.2e-05 | 2.74e-06 | 2.78e-06 | 2.75e-06 | 2.76e-06 | yes |
| `i10u-release` | local | `all` | 56.2 | all | 53.5 | 0.00578 | 0.00121 | 0.00121 | 0.00121 | 0.00121 | yes |
| `i10u-sf_m40c` | batch | `pfet_10v0_asym_db` | 17.9 | `xdut.xm155` | 3.4 | 0.00416 | 0.000869 | 0.000869 | 0.000869 | 0.000869 | yes |
| `i10u-sf_m40c` | batch | `pfet_10v0_asym_sb` | 7.72e-09 | `xdut.xm163` | 2.04e-07 | 8.16e-28 | 8.16e-28 | 8.16e-28 | 8.16e-28 | 8.16e-28 | yes |
| `i10u-sf_m40c` | batch | `pfet_06v0_db` | 43.7 | `xdut.xm130` | 3.92 | 0.000864 | 0.00052 | 0.00052 | 0.00052 | 0.00052 | yes |
| `i10u-sf_m40c` | batch | `nfet_06v0_db` | 43.7 | `xdut.xm355` | 39.1 | 3.51e-05 | 2.39e-06 | 2.4e-06 | 2.4e-06 | 2.4e-06 | yes |
| `i10u-sf_m40c` | batch | `pfet_06v0_sb` | 3.84e-10 | `xdut.xm117` | 1.08e-07 | 0.000154 | 1.09e-05 | 1.08e-05 | 1.09e-05 | 1.09e-05 | yes |
| `i10u-sf_m40c` | batch | `all` | 47.5 | all | 46.4 | 0.00499 | 0.0014 | 0.0014 | 0.0014 | 0.0014 | yes |
| `i250u-ff_125c` | local | `pfet_10v0_asym_db` | 17.1 | `xdut.xm139` | 11.1 | 20.5 | 0.791 | 1.4 | 0.793 | 0.791 | yes |
| `i250u-ff_125c` | local | `pfet_10v0_asym_sb` | 0.221 | `xdut.xm147` | 0.227 | 2.09e-16 | 2.09e-16 | 2.09e-16 | 2.09e-16 | 2.09e-16 | yes |
| `i250u-ff_125c` | local | `pfet_06v0_db` | 36.5 | `xdut.xm130` | 10.8 | 29.1 | 4.56 | 4.44 | 4.54 | 4.56 | yes |
| `i250u-ff_125c` | local | `nfet_06v0_db` | 42 | `xdut.xm355` | 27.2 | 0.000106 | 3.91e-06 | 3.88e-06 | 3.91e-06 | 3.91e-06 | yes |
| `i250u-ff_125c` | local | `pfet_06v0_sb` | 2.38e-05 | `xdut.xm117` | 9.4e-06 | 0.00254 | 7.94e-05 | 7.69e-05 | 7.98e-05 | 7.94e-05 | yes |
| `i250u-ff_125c` | local | `all` | 57.3 | all | 49.3 | 44.9 | 5.35 | 5.84 | 5.33 | 5.35 | yes |
| `i250u-ff_25c` | local | `pfet_10v0_asym_db` | 12.7 | `xdut.xm139` | 2.94 | 0.00402 | 0.000683 | 0.000929 | 0.000686 | 0.000683 | yes |
| `i250u-ff_25c` | local | `pfet_10v0_asym_sb` | 0.000829 | `xdut.xm147` | 0.00016 | 6.82e-22 | 6.82e-22 | 6.82e-22 | 6.82e-22 | 6.82e-22 | yes |
| `i250u-ff_25c` | local | `pfet_06v0_db` | 40.6 | `xdut.xm130` | 4.72 | 0.00343 | 0.000913 | 0.000905 | 0.000913 | 0.000913 | yes |
| `i250u-ff_25c` | local | `nfet_06v0_db` | 45.3 | `xdut.xm355` | 22.3 | 1.28e-05 | 7.49e-07 | 7.44e-07 | 7.49e-07 | 7.49e-07 | yes |
| `i250u-ff_25c` | local | `pfet_06v0_sb` | 2.32e-09 | `xdut.xm117` | 4.27e-08 | 8.89e-05 | 4.26e-06 | 4.21e-06 | 4.26e-06 | 4.26e-06 | yes |
| `i250u-ff_25c` | local | `all` | 51.5 | all | 30 | 0.00732 | 0.0016 | 0.00184 | 0.0016 | 0.0016 | yes |
| `i250u-fs_m40c` | local | `pfet_10v0_asym_db` | 9.48 | `xdut.xm139` | 2.74 | 0.00278 | 0.00129 | 0.00144 | 0.00127 | 0.00129 | yes |
| `i250u-fs_m40c` | local | `pfet_10v0_asym_sb` | 4.98 | `xdut.xm147` | 1.05 | 8.16e-28 | 8.16e-28 | 8.16e-28 | 8.16e-28 | 8.16e-28 | yes |
| `i250u-fs_m40c` | local | `pfet_06v0_db` | 28.4 | `xdut.xm130` | 2.83 | 0.00204 | 0.000977 | 0.000977 | 0.000977 | 0.000977 | yes |
| `i250u-fs_m40c` | local | `nfet_06v0_db` | 54.5 | `xdut.xm355` | 28.8 | 3.22e-05 | 2.82e-06 | 2.82e-06 | 2.82e-06 | 2.81e-06 | yes |
| `i250u-fs_m40c` | local | `pfet_06v0_sb` | 3.63e-10 | `xdut.xm117` | 5.16e-08 | 9.81e-05 | 5.21e-06 | 5.19e-06 | 5.21e-06 | 5.21e-06 | yes |
| `i250u-fs_m40c` | local | `all` | 62.1 | all | 35.4 | 0.00445 | 0.00227 | 0.00243 | 0.00226 | 0.00227 | yes |
| `i250u-high_cold` | batch | `pfet_10v0_asym_db` | 12.2 | `xdut.xm155` | 1.73 | 0.00329 | 0.000709 | 0.000784 | 0.000703 | 0.000708 | yes |
| `i250u-high_cold` | batch | `pfet_10v0_asym_sb` | 4.59e-07 | `xdut.xm147` | 2.7e-07 | 8.16e-28 | 8.16e-28 | 8.16e-28 | 8.16e-28 | 8.16e-28 | yes |
| `i250u-high_cold` | batch | `pfet_06v0_db` | 35.2 | `xdut.xm130` | 2.55 | 0.00154 | 0.000751 | 0.000751 | 0.000751 | 0.000751 | yes |
| `i250u-high_cold` | batch | `nfet_06v0_db` | 51.5 | `xdut.xm355` | 23.1 | 1.52e-05 | 1.2e-06 | 1.2e-06 | 1.2e-06 | 1.2e-06 | yes |
| `i250u-high_cold` | batch | `pfet_06v0_sb` | 3.38e-10 | `xdut.xm117` | 6.11e-08 | 0.000113 | 6.19e-06 | 6.17e-06 | 6.19e-06 | 6.19e-06 | yes |
| `i250u-high_cold` | batch | `all` | 54.5 | all | 27.4 | 0.00483 | 0.00147 | 0.00154 | 0.00146 | 0.00147 | yes |
| `i250u-high_hot` | batch | `pfet_10v0_asym_db` | 20.3 | `xdut.xm155` | 16.4 | 33.4 | 0.77 | 1.47 | 0.781 | 0.764 | yes |
| `i250u-high_hot` | batch | `pfet_10v0_asym_sb` | 0.0365 | `xdut.xm163` | 0.0407 | 2.09e-16 | 2.09e-16 | 2.09e-16 | 2.09e-16 | 2.09e-16 | yes |
| `i250u-high_hot` | batch | `pfet_06v0_db` | 34.6 | `xdut.xm130` | 9.46 | 2.4 | 1.03 | 1.03 | 1.03 | 1.03 | yes |
| `i250u-high_hot` | batch | `nfet_06v0_db` | 34.6 | `xdut.xm355` | 62.2 | 0.000366 | 1.94e-05 | 1.9e-05 | 1.94e-05 | 1.93e-05 | yes |
| `i250u-high_hot` | batch | `pfet_06v0_sb` | 5.6e-05 | `xdut.xm117` | 4.39e-05 | 0.0248 | 0.00102 | 0.000993 | 0.00102 | 0.00102 | yes |
| `i250u-high_hot` | batch | `all` | 53.7 | all | 88.1 | 34.3 | 1.8 | 2.5 | 1.81 | 1.8 | yes |
| `i250u-low_line` | batch | `pfet_10v0_asym_db` | 16.1 | `xdut.xm139` | 18.2 | 63.9 | 1.45 | 4.36 | 1.52 | 1.46 | yes |
| `i250u-low_line` | batch | `pfet_10v0_asym_sb` | 3.44 | `xdut.xm147` | 5.54 | 2.09e-16 | 2.09e-16 | 2.09e-16 | 2.09e-16 | 2.09e-16 | yes |
| `i250u-low_line` | batch | `pfet_06v0_db` | 26.7 | `xdut.xm130` | 9.97 | 5.08 | 0.231 | 0.482 | 0.251 | 0.231 | yes |
| `i250u-low_line` | batch | `nfet_06v0_db` | 31.8 | `xdut.xm355` | 36.7 | 0.000923 | 6.44e-05 | 6.4e-05 | 6.45e-05 | 6.43e-05 | yes |
| `i250u-low_line` | batch | `pfet_06v0_sb` | 5.9e-05 | `xdut.xm117` | 4.02e-05 | 0.00231 | 7.38e-05 | 6.92e-05 | 7.34e-05 | 7.38e-05 | yes |
| `i250u-low_line` | batch | `all` | 48.5 | all | 70.4 | 68.6 | 1.69 | 4.84 | 1.77 | 1.69 | yes |
| `i250u-nominal` | batch | `pfet_10v0_asym_db` | 15.1 | `xdut.xm139` | 5.29 | 0.00405 | 0.000875 | 0.00099 | 0.000861 | 0.000874 | yes |
| `i250u-nominal` | batch | `pfet_10v0_asym_sb` | 0.0103 | `xdut.xm147` | 0.00215 | 6.82e-22 | 6.82e-22 | 6.82e-22 | 6.82e-22 | 6.82e-22 | yes |
| `i250u-nominal` | batch | `pfet_06v0_db` | 35.6 | `xdut.xm130` | 4.82 | 0.00102 | 0.000556 | 0.000555 | 0.000555 | 0.000556 | yes |
| `i250u-nominal` | batch | `nfet_06v0_db` | 47.8 | `xdut.xm355` | 30.2 | 2.96e-05 | 2.18e-06 | 2.18e-06 | 2.18e-06 | 2.18e-06 | yes |
| `i250u-nominal` | batch | `pfet_06v0_sb` | 6.77e-09 | `xdut.xm117` | 7.96e-08 | 0.000129 | 7.75e-06 | 7.73e-06 | 7.75e-06 | 7.75e-06 | yes |
| `i250u-nominal` | batch | `all` | 58 | all | 40.3 | 0.00504 | 0.00144 | 0.00156 | 0.00143 | 0.00144 | yes |
| `i250u-release` | batch | `pfet_10v0_asym_db` | 15.2 | `xdut.xm139` | 10 | 0.00574 | 0.000941 | 0.0012 | 0.000924 | 0.000938 | yes |
| `i250u-release` | batch | `pfet_10v0_asym_sb` | 0.149 | `xdut.xm147` | 0.0345 | 6.82e-22 | 6.82e-22 | 6.82e-22 | 6.82e-22 | 6.82e-22 | yes |
| `i250u-release` | batch | `pfet_06v0_db` | 31 | `xdut.xm130` | 5.45 | 0.000863 | 0.000266 | 0.000299 | 0.000265 | 0.000266 | yes |
| `i250u-release` | batch | `nfet_06v0_db` | 42.5 | `xdut.xm355` | 38 | 3.02e-05 | 2.97e-06 | 2.96e-06 | 2.96e-06 | 2.95e-06 | yes |
| `i250u-release` | batch | `pfet_06v0_sb` | 1.15e-08 | `xdut.xm117` | 3.48e-08 | 6.2e-05 | 2.74e-06 | 2.71e-06 | 2.72e-06 | 2.77e-06 | yes |
| `i250u-release` | batch | `all` | 56.2 | all | 53.5 | 0.00652 | 0.00121 | 0.0015 | 0.0012 | 0.00121 | yes |
| `i250u-sf_m40c` | batch | `pfet_10v0_asym_db` | 17.9 | `xdut.xm155` | 3.4 | 0.00441 | 0.000869 | 0.000874 | 0.000867 | 0.000869 | yes |
| `i250u-sf_m40c` | batch | `pfet_10v0_asym_sb` | 7.72e-09 | `xdut.xm163` | 2.04e-07 | 8.16e-28 | 8.16e-28 | 8.16e-28 | 8.16e-28 | 8.16e-28 | yes |
| `i250u-sf_m40c` | batch | `pfet_06v0_db` | 43.7 | `xdut.xm130` | 3.92 | 0.000867 | 0.00052 | 0.00052 | 0.00052 | 0.00052 | yes |
| `i250u-sf_m40c` | batch | `nfet_06v0_db` | 43.7 | `xdut.xm355` | 39.1 | 3.51e-05 | 2.39e-06 | 2.4e-06 | 2.4e-06 | 2.4e-06 | yes |
| `i250u-sf_m40c` | batch | `pfet_06v0_sb` | 3.84e-10 | `xdut.xm117` | 1.08e-07 | 0.000154 | 1.09e-05 | 1.08e-05 | 1.09e-05 | 1.09e-05 | yes |
| `i250u-sf_m40c` | batch | `all` | 47.5 | all | 46.4 | 0.00522 | 0.0014 | 0.00141 | 0.0014 | 0.0014 | yes |

Charge through every measured junction over a session, in µC:

| Pulse per cell | Pumping time | Enables | Session | Duty | `i10u-ff_125c` (local) | `i10u-ff_25c` (batch) | `i10u-fs_m40c` (batch) | `i10u-high_cold` (batch) | `i10u-high_hot` (local) | `i10u-low_line` (local) | `i10u-nominal` (local) | `i10u-release` (local) | `i10u-sf_m40c` (batch) | `i250u-ff_125c` (local) | `i250u-ff_25c` (local) | `i250u-fs_m40c` (local) | `i250u-high_cold` (batch) | `i250u-high_hot` (batch) | `i250u-low_line` (batch) | `i250u-nominal` (batch) | `i250u-release` (batch) | `i250u-sf_m40c` (batch) |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 µs | 11.3 ms | once per session | 8 h | 3.9e-07 | 154 | 0.0462 | 0.0654 | 0.0423 | 51.9 | 48.5 | 0.0415 | 0.035 | 0.0404 | 154 | 0.0462 | 0.0654 | 0.0423 | 51.9 | 48.5 | 0.0415 | 0.035 | 0.0404 |
| 1 µs | 11.3 ms | once per session | 168 h | 1.9e-08 | 3.24e+03 | 0.969 | 1.37 | 0.887 | 1.09e+03 | 1.02e+03 | 0.871 | 0.734 | 0.848 | 3.24e+03 | 0.969 | 1.37 | 0.887 | 1.09e+03 | 1.02e+03 | 0.871 | 0.734 | 0.848 |
| 1 µs | 11.3 ms | once per pulse | 8 h | 3.9e-07 | 0.555 | 0.337 | 0.399 | 0.309 | 0.993 | 0.793 | 0.454 | 0.603 | 0.523 | 0.555 | 0.337 | 0.399 | 0.309 | 0.993 | 0.793 | 0.454 | 0.603 | 0.523 |
| 1 µs | 11.3 ms | once per pulse | 168 h | 1.9e-08 | 0.555 | 0.337 | 0.399 | 0.309 | 0.993 | 0.793 | 0.454 | 0.603 | 0.523 | 0.555 | 0.337 | 0.399 | 0.309 | 0.993 | 0.793 | 0.454 | 0.603 | 0.523 |
| 1 ms | 11.3 s | once per session | 8 h | 3.9e-04 | 154 | 0.0462 | 0.0654 | 0.0423 | 51.9 | 48.5 | 0.0415 | 0.035 | 0.0404 | 154 | 0.0462 | 0.0654 | 0.0423 | 51.9 | 48.6 | 0.0415 | 0.035 | 0.0404 |
| 1 ms | 11.3 s | once per session | 168 h | 1.9e-05 | 3.24e+03 | 0.969 | 1.37 | 0.887 | 1.09e+03 | 1.02e+03 | 0.871 | 0.734 | 0.848 | 3.24e+03 | 0.969 | 1.37 | 0.887 | 1.09e+03 | 1.02e+03 | 0.871 | 0.734 | 0.848 |
| 1 ms | 11.3 s | once per pulse | 8 h | 3.9e-04 | 0.615 | 0.337 | 0.399 | 0.309 | 1.01 | 0.813 | 0.454 | 0.603 | 0.523 | 0.621 | 0.337 | 0.399 | 0.309 | 1.02 | 0.847 | 0.454 | 0.603 | 0.523 |
| 1 ms | 11.3 s | once per pulse | 168 h | 1.9e-05 | 0.615 | 0.337 | 0.399 | 0.309 | 1.01 | 0.813 | 0.454 | 0.603 | 0.523 | 0.621 | 0.337 | 0.399 | 0.309 | 1.02 | 0.847 | 0.454 | 0.603 | 0.523 |
| 1 s | 3.13 h | once per session | 8 h | 3.9e-01 | 154 | 0.0463 | 0.0654 | 0.0423 | 52 | 49.4 | 0.0415 | 0.035 | 0.0404 | 160 | 0.0488 | 0.0672 | 0.0431 | 59.8 | 84.1 | 0.0428 | 0.0383 | 0.0405 |
| 1 s | 3.13 h | once per session | 168 h | 1.9e-02 | 3.24e+03 | 0.969 | 1.37 | 0.887 | 1.09e+03 | 1.02e+03 | 0.871 | 0.734 | 0.848 | 3.24e+03 | 0.971 | 1.38 | 0.888 | 1.1e+03 | 1.05e+03 | 0.873 | 0.737 | 0.848 |
| 1 s | 3.13 h | once per pulse | 8 h | 3.9e-01 | 60.9 | 0.356 | 0.425 | 0.325 | 21.4 | 20.7 | 0.47 | 0.617 | 0.538 | 66.4 | 0.358 | 0.426 | 0.326 | 29.2 | 55.3 | 0.471 | 0.62 | 0.538 |
| 1 s | 3.13 h | once per pulse | 168 h | 1.9e-02 | 60.9 | 0.356 | 0.425 | 0.325 | 21.4 | 20.7 | 0.47 | 0.617 | 0.538 | 66.4 | 0.358 | 0.426 | 0.326 | 29.2 | 55.3 | 0.471 | 0.62 | 0.538 |

## Reading

- **Start-up.** Each enable carries **27.4–88.1 pC** through the measured junctions.
  The first microsecond accounts for at least 99.9 % of that charge and contains the
  **47.5–62.1 mA** peak. The drain-body junctions of the two diode-connected stage-1 clamps
  `xdut.xm353` and `xdut.xm355` (`nfet_06v0`) peak at 15.9–27.2 mA each. Their class carries
  22.3–62.2 pC. The stage-1 switches' drain-body junctions (`pfet_06v0`) peak at up to
  7.3 mA each and carry 2.55–10.8 pC together. The stage-2 and stage-3 drain-body junctions
  (`pfet_10v0_asym`) peak at 9.48–20.3 mA together and carry 1.73–18.2 pC.
- **Settled current.** The total with EN high at zero load ranges from **1.21 pA** at
  `release` to **5.35 nA** at `ff_125c`. The loaded rate spans 1.41 pA–5.84 nA at 250 µA
  and 1.21 pA–5.36 nA at 10 µA. At all nine paired corners the two decks agree to every
  printed digit before the load edge. The 10 µA rate is within 0.6 % of the zero-load rate
  at eight corners, by at most 0.56 % at `ff_25c`.
  At `low_line` it is 4.8 % above it (1.77 against 1.69 nA), where 250 µA raises the rate
  2.9-fold, to 4.84 nA.
- **At 250 µA**, `sf_m40c` has the highest forward voltage (1.00287 V on `xdut.xm148`)
  and a settled total current of 1.41 pA. The highest measured settled total, 5.84 nA,
  occurs at `ff_125c` at the same load.
- **All 18 cases fail the voltage screen.** Each has 113 forward exceedances, all on
  measured junctions, and zero reverse exceedances. The nine 250 µA cases reproduce the
  [nine-corner screen](../../experiments/shunt-repair/corners/measurements.json) exactly
  at all nine corners. The nine 10 µA cases repeat the worst forward voltage of their
  250 µA counterparts at every corner, from 0.80033 V at `ff_125c` to 1.00287 V at
  `sf_m40c`.
- **At 250 µA, three corners cover all five class maxima in forward voltage.**
  `fs_m40c` (−40 °C, 3.63 V) gives the highest `nfet_06v0` drain-body voltage (1.00198 V)
  and `pfet_10v0_asym` source-body voltage (0.89451 V). Those classes peak at 54.5 mA and
  4.98 mA during enable. The two PFET drain-body classes peak in voltage at `sf_m40c`,
  and the `pfet_06v0` source-body class at `release`.
- **Release.** The 20–21 µs window carries **0.0012–5.33 fC**. At `low_line` and 250 µA
  this is 1.77370 fC, 5.24 % above the 1.68538 fC in the last unloaded microsecond before the
  hold; at 10 µA it is 1.69453 fC, 0.54 % above it. By 23–24 µs the total current is within
  0.35 % of the pre-load rate in every measured case.

## Session charge

The [session model](https://github.com/2AMLogic/gf180-charge-pump/issues/366) uses 11,264
cells, one at a time, with a pulse of 1 µs, 1 ms or 1 s each. That gives **11.3 ms to 3.13 h
of pumping** in eight hours or a week. Duty is pumping time divided by session time.
The table extrapolates the settled loaded rate over the pumping time and adds the measured
start-up charge per enable and release charge per pulse. For a pump enabled throughout,
the model also counts idle current over the session less pumping time and the 10 µs enable
window. It adds the full release window even though this overlaps idle time in that model.
For a pump enabled once per pulse it assumes zero current while disabled.

- With **one enable per session** and 1 µs or 1 ms pulses, idle current accounts for
  nearly all the charge. Totals span **35 nC–154 µC in eight hours** and 0.73 µC–3.24 mC
  in a week. At 250 µA, `fs_m40c` has the largest start-up peak yet contributes only
  65.4 nC in eight hours, compared with 154 µC at `ff_125c`. With 1 s pulses the largest
  eight-hour total rises to **160 µC** at 250 µA and `ff_125c`.
- With **one enable per pulse**, start-up repeats 11,264 times. The total is
  **0.31–0.99 µC** with 1 µs pulses and 0.31–1.02 µC with 1 ms pulses. With 1 s pulses
  the pumping time can carry most of the total, which is **0.33–66.4 µC**. At `low_line`,
  whose 250 µA rate is 2.9 times its zero-load rate, that total is 55.3 µC at 250 µA and
  20.7 µC at 10 µA.

## The limit

The screen scores a voltage: this repository's proposed **0.30 V forward body-junction bound**
(`sim/harness/terminal_stress.py`, the S6 bounds of `design/topology-selection.md`), which
every case exceeds. The PDK carries no forward-junction current or charge limit, and no
substrate-injection or latch-up figure, and the device cards hold no parasitic bipolar to the
substrate or to neighbouring wells: the simulated current does not show where the injected
carriers go, or whether latch-up can result. **No foundry limit is available, so harmlessness
is not shown.** The 0.30 V bound is not relaxed and the miss stays disclosed under #147.

## What this record does not show

- **Self-heating, ageing and silicon effects** are outside the model. The currents are
  those of the foundry cards at each corner's temperature.

## How the record grew

- PR #382 recorded six cases from one fleet job and three local probes. At 10 µA it
  measured only the two hot corners. The fleet initially reported `batch_no_capacity`
  under `shared_vcpu_budget`, with 512–896 vCPUs reserved against a budget of 224.
- PR #383 added `collect --earlier` and the local `i10u-nominal` probe (1.44 pA loaded,
  versus 1.56 pA at 250 µA). The fleet refused all nine outstanding cases under the
  same limit, with 288–512 vCPUs reserved and none running.
- On 2026-12-25 the eight-case batch request stopped at the first deck upload with
  `The config profile (batch-runner-submit) could not be found`. No job launched.
  A single local probe, [`i250u-fs_m40c`](results/i250u-fs_m40c.log.gz), raised the
  observed peak from 58.0 to 62.1 mA. Its 35.4 pC per enable and 2.43 pA loaded rate
  leave the session ranges unchanged. The ten logs at `fd24906` are byte-identical,
  with their measurements and backend tags preserved.
- Later on 2026-12-25 the fleet refused the seven-case request (two jobs) and then a six-case
  10 µA retry, after `--wait-for-capacity 600` ran out each time. The errors were
  `batch_no_capacity` under `shared_vcpu_budget` (544–1312 vCPUs reserved and none running,
  against a budget of 224) and, during the retry, also `batch_concurrency_cap` (56–69
  instances reserved and none running). No job launched and all three were cancelled. A single
  local probe, [`i250u-ff_25c`](results/i250u-ff_25c.log.gz), completed the 250 µA set in
  1,793 s. It moved none of the ranges above. The eleven logs at `e20bcf6` are
  byte-identical, with their measurements and backend tags preserved.
- Again on 2026-12-25 the fleet refused the six-case 10 µA request twice, each after
  `--wait-for-capacity 600` ran out over six launch attempts: `batch_no_capacity` under
  `shared_vcpu_budget`, with 80–128 vCPUs running and 128–512 vCPUs in flight against a
  budget of 224. No job launched and both were cancelled. A single local probe,
  [`i10u-low_line`](results/i10u-low_line.log.gz), ran in 927 s: 48.5 mA and 70.4 pC per
  enable, the 250 µA deck's own figures, and 1.77 nA loaded, 4.8 % above its zero-load
  rate where 250 µA gives 4.84 nA. It moved none of the session ranges. The reading's
  `nfet_06v0` drain-body charge range is corrected here: its lower end has been 22.3 pC
  since `i250u-ff_25c` landed, not the 23.1 pC it quoted. The twelve logs at `a62b730` are
  byte-identical, with their measurements and backend tags preserved.
- On 2026-12-26 the five-case batch request stopped at the first deck upload with
  `The config profile (batch-runner-submit) could not be found`. No fleet job launched.
  The single local [10 µA `release` probe](results/i10u-release.log.gz) ran in 870 s.
  At `ss`, 25 °C, 2.97 V it measured 56.2 mA and 53.5 pC at enable, matching the
  250 µA deck. The settled loaded current was 1.21203 pA, the lowest measured at 10 µA.
  Continuous enable over eight hours gives 35.0 nC for 1 ms pulses. The 13 earlier
  compressed logs, measurements and backend entries match `316f019`.
- Later on 2026-12-26 the fleet admitted the four-case 10 µA request on its fourth launch
  attempt. The first three were refused `batch_no_capacity` under `shared_vcpu_budget`, with
  48–112 vCPUs running and 160–224 vCPUs in flight against a budget of 224, all inside one
  `--wait-for-capacity 600` budget. Job `klt-sim-1afea5ec24cf` ran `high_cold`, `ff_25c`,
  `fs_m40c` and `sf_m40c` on one `c6i.4xlarge`, each deck in 1,206–1,692 s. Each matches
  its 250 µA counterpart to every printed digit before the load edge and repeats its worst
  forward voltage. Their settled loaded rates are 1.47, 1.61, 2.27 and 1.40 pA, each within
  0.6 % of its zero-load rate where the 250 µA decks give 1.54, 1.84, 2.43 and 1.41 pA.
  None of the ranges above or in the session charge moves. The 14 earlier compressed
  logs, measurements and backend entries match `7291c17`.

## Replay

Set `PDK_ROOT` to the parent of the pinned GF180D installation and run from the repository
root. `check` regenerates every deck and the circuit, binds each log to its deck and its
include, re-reads every measurement and compares the 250 µA cases with the nine-corner
record. `report` prints the tables above.

```sh
python3 layout/hv/probes/junction-charge/bench.py check
python3 layout/hv/probes/junction-charge/bench.py report
```

For a fresh run, set `work` to a new scratch directory on a host configured for batch
submission. This example runs all 18 cases independently of the archive.

```sh
python3 layout/hv/probes/junction-charge/bench.py render "$work/fleet"
klt sim "$work/fleet/request.json" --backend batch --wait-for-capacity 600 \
    -o "$work/fleet/run" --report-out "$work/fleet/run/report.json"
python3 layout/hv/probes/junction-charge/bench.py collect "$work/fleet/run" --output "$work/results"
python3 layout/hv/probes/junction-charge/bench.py check "$work/results"
```

The archive lacks no case. Should one be added, render only that case with `--case` and
collect it with `--earlier layout/hv/probes/junction-charge/results`: `collect` then
verifies the archive, carries over its logs and backend tags unchanged and adds the
successful units of the new run. It refuses duplicate cases, so leave out all previous run
directories, including the local probes. Check the new directory before copying it over
the record.

To repeat the single `fs_m40c` probe in isolation, use a fresh scratch directory.
The matrix runs on the fleet.

```sh
python3 layout/hv/probes/junction-charge/bench.py render "$work/probe" --case i250u-fs_m40c
klt sim "$work/probe/request.json" --backend local \
    -o "$work/probe/run" --report-out "$work/probe/run/report.json"
python3 layout/hv/probes/junction-charge/bench.py collect \
    --local i250u-fs_m40c="$work/probe/run" --output "$work/results"
```
