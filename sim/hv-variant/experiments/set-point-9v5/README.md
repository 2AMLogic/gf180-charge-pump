# Study: a 9.5 V set point at 10 µA (issue #369)

Status: **complete, 2026-12-27, third pass.** The nine-corner fleet screen has
run: 36 decks on the batch fleet (ngspice 47), collected in
`results/record.json` with every log archived under `results/logs` and replayed
by `bench.py check` (8 probes, 36 fleet logs). The verdict is below. The first
two passes (2026-12-24) recorded the first-order figures and the eight
single-corner probes while the fleet refused every launch (`batch_no_capacity`,
limit `shared_vcpu_budget`). The submitting host verified the pinned model
hashes. The fleet selected its image by `models.pdk` and reported no runner
model hashes for comparison.
Nothing here lands in the macro. The committed generator,
`design/charge_pump_hv.spice` (SHA-256
`9673ae94b829d55f087b28a5150f007d75ec7d468575f89c08f1e19685d77c36`) and every
record bound to them are unchanged.

## Question and reading

Can the high-voltage pump hold 9.50 V at 10 µA and below inside every device
limit, and at what area? Part of the load case in issue #366 (item 4).

- **Reaches 9.5 V**: the settled minimum VOUT is at least 9.50 V at every
  corner and load. The largest VOUT anywhere is reported beside it.
- **HV3** (`VOUT ≤ 9.5 V`, ratified with the Run 3 record, #147) is not edited. A held output of 9.5 V or
  more exceeds it; the excess is reported and is not a device-rating failure.
- **Drain headroom**: the largest VOUT anywhere is read against the 10.0 V drain
  name-plate of `nfet_10v0_asym` / `pfet_10v0_asym`, transients included.
- **Forward body junction** (0.30 V): reported for the baseline and the
  candidate. The committed circuit already exceeds it (1.00951 V over the 20
  load transients; #147, #368), so an unqualified yes is not available while it
  is exceeded.
- **Unconfirmed ratings**: the 10 V drain, the 6 V gate, MOS and MIM bounds are
  name-plates. Staying inside one is not a foundry rating.

## The three netlists

Each candidate is a patch to a scratch copy of `design/generate_netlist.py`;
`check` applies the patch and requires the patched generator to write the
committed candidate netlist byte for byte.

| Family | Patch | Change | Loads |
| --- | --- | --- | --- |
| `base` | none: the committed netlist without `xsh2 ref vr v1 vout vss regshunt2` | the output shunt removed: the unregulated headroom, the most a set-point change alone can hold | 10 µA |
| `ratio` | `ratio.patch` → `ratio.spice` | divider squares only: output clamp 70:10 (8.0 × ref), stage-1 tap 36:10 (4.6 × ref), clock rail 2.5 × ref | 10 µA |
| `s4` | `stage4.patch` → `stage4.spice` | a fourth all-PMOS cross-coupled doubler on `v3 -> vout` (four 8-finger `p10` switches, two 8-unit stacked flying banks, a 4-unit stacked reservoir on `v3`), the committed stage 3 driving `v3`, behind the same 70:10 clamp | 10 µA and zero load |

Every deck is the committed load deck's timeline at its 0.2 ns step: EN at
100 ns, 10 µs at zero load, a 1 ns load edge, a 10 µs hold, a 1 ns release and
4 µs of enabled idle, with the full HV6 screen (six terminal pairs per MOSFET,
every MIM plate, both PNP polarities and every raised well) scored against the
unchanged class bounds. The nine corners are the five sentinels and `ff_25c`,
`ff_125c`, `fs_m40c` and `sf_m40c` of spec 0004 § 3: 36 decks.

## Area, first-order

By the model of `spec/run3-demo-variant.md` (`compare.area`; producer:
`python3 layout/hv/probes/bypass8-west-vout/replay.py set-point area`).

| Netlist | MIM units | `pfet_10v0_asym` width (µm) | Poly squares / resistors | Active devices (µm²) | MIM at pitch (mm²) | Pump total (mm²) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `committed` | 149 | 2560 | 20,186.8 / 27 | 81,026.7 | 0.279180 | **0.510685** |
| `base` | 148 | 2560 | 19,114.0 / 22 | 76,592.3 | 0.279180 | **0.498015** |
| `ratio` | 149 | 2560 | 20,196.8 / 27 | 81,041.7 | 0.279180 | **0.510728** |
| `s4` | 189 | 3840 | 33,394.8 / 33 | 108,186.7 | 0.350938 | **0.660043** |

The divider-only candidate costs ten poly squares (0.000043 mm²). The fourth
stage costs **0.149358 mm², 29.2 % over the present 0.510685 mm² estimate**:
40 MIM units, 1280 µm of 10 V PMOS and six 2.2 MΩ bleeds.

## The output clamp's ratio window, first-order

The divider holds VOUT at `ratio × ref`, so a held output inherits the
bandgap's spread. `bench.py window` reads the committed 42-case record: each
sentinel's offset is the committed 62:10 balance less the balance the
forced-output clamp bench measured there, carried to a new ratio unchanged; the
allowance is the largest VOUT anywhere above that measured balance over the
committed load transients (0.29460 V), so the drain sees
`ratio × ref + allowance` at most.

| Sentinel | ref (V) | 62:10 balance, measured (V) | Offset (V) | Ratio to hold 9.50 V | Ratio to stay under 10.0 V | Held at 8.0 (V) | Held at 8.2 (V) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `nominal` | 1.20812 | 8.61330 | 0.08516 | 7.934 | 8.033 | 9.57980 | 9.82142 |
| `low_line` | 1.23387 | 8.83428 | 0.04958 | 7.740 | 7.866 | 9.82138 | 10.06815 |
| `release` | 1.22143 | 8.72243 | 0.07187 | 7.837 | 7.946 | 9.69957 | 9.94386 |
| `high_cold` | 1.18551 | 8.37304 | 0.16263 | 8.151 | 8.187 | 9.32145 | 9.55855 |
| `high_hot` | 1.20936 | 8.64917 | 0.05822 | 7.904 | 8.025 | 9.61666 | 9.85853 |

Holding 9.50 V at `high_cold` needs a ratio of at least **8.151**; keeping the
largest output under the 10.0 V name-plate at `low_line` allows at most
**7.866**. No single ratio does both. At 8.0 the first-order hold is 9.32145 V
at `high_cold`, under the floor; at 8.2 it is 9.55855 V there and 10.06815 V at
`low_line`, over the name-plate. The four added corners' references are not in
the committed record; the fleet screen measures them at 1.19650 V
(`ff_25c`), 1.20440 V (`ff_125c`), 1.19362 V (`fs_m40c`) and 1.19802 V
(`sf_m40c`), all under `nominal`'s 1.20830 V. The pump's own headroom
is not this limit: a fourth stage supplies it.

## Fleet screen

The nine-corner record: the 36 decks on the batch fleet, engine 47 on every
unit, each following the committed 24 µs timeline at the
0.2 ns step with the full HV6 screen. Submitted as one `klt sim` batch request
per family with `--wait-for-capacity 600`. Every log is archived under
`results/logs` and replays from `results/record.json` (`bench.py check`).
Settled is 18–20 µs at the load, zero-load is the 2–10 µs idle window, the
release window is 20–21 µs and the largest output is over the whole run.
For example, `ratio-release-i10u` peaks at 8.97370 V at 20.5544 µs.

### Unregulated headroom: `base` at 10 µA

| Unit | Settled VOUT (V) | Zero-load VOUT (V) | Largest anywhere (V) | Over 9.50 V floor / under 10.0 V drain (V) | Reverse exceedances | Forward body-junction peak (V) |
| --- | --- | --- | --- | --- | ---: | --- |
| `base-nominal-i10u` | 8.64665–8.84197 | 8.65029–8.84940 | 8.94612 | −0.85335 / +1.05388 | 0 | 0.94144 (`xdut.xp3.xm`, `db_forward`) |
| `base-low_line-i10u` | 8.51919–8.74498 | 8.52849–8.75299 | 8.75299 | −0.98081 / +1.24701 | 0 | 0.81760 (`xdut.xp3.xm`, `db_forward`) |
| `base-release-i10u` | 8.83551–9.02470 | 8.84218–9.03185 | 9.03185 | −0.66449 / +0.96815 | 0 | 0.94793 (`xdut.xp3.xm`, `db_forward`) |
| `base-high_cold-i10u` | 8.38159–8.58154 | 8.38400–8.58683 | 8.68933 | −1.11841 / +1.31067 | 0 | 1.01078 (`xdut.xn2.xm`, `db_forward`) |
| `base-high_hot-i10u` | 8.53988–8.71362 | 8.54351–8.72070 | 8.85890 | −0.96012 / +1.14110 | 0 | 0.81023 (`xdut.xp3.xm`, `db_forward`) |
| `base-ff_25c-i10u` | 8.41320–8.61451 | 8.41603–8.62004 | 8.68825 | −1.08680 / +1.31175 | 0 | 0.93737 (`xdut.xn2.xm`, `db_forward`) |
| `base-ff_125c-i10u` | 8.35920–8.55895 | 8.36266–8.56473 | 8.60260 | −1.14080 / +1.39740 | 0 | 0.81748 (`xdut.xp3.xm`, `db_forward`) |
| `base-fs_m40c-i10u` | 8.50687–8.71648 | 8.51146–8.72540 | 8.73341 | −0.99313 / +1.26659 | 0 | 1.00951 (`xdut.xn2.xm`, `db_forward`) |
| `base-sf_m40c-i10u` | 8.65262–8.82551 | 8.65509–8.83184 | 9.09339 | −0.84738 / +0.90661 | 0 | 1.02208 (`xdut.xp3.xm`, `db_forward`) |

| Unit | v1 (V) | v2 (V) | v3 (V) | ref (V) | Ripple (V) | Clock (MHz) | VIN current (mA) | 10 V drain peak (V) | 6 V MOS peak (V) | MIM plate peak (V) |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `base-nominal-i10u` | 5.22432–5.50996 | 6.80607–7.48930 | — | 1.20821 | 0.19532 | 214.5 | 23.86 | 2.90563 | 5.78483 | 5.69157 |
| `base-low_line-i10u` | 5.16779–5.48631 | 6.70546–7.43076 | — | 1.23393 | 0.22578 | 142.3 | 13.94 | 3.08508 | 5.53878 | 5.48880 |
| `base-release-i10u` | 5.26936–5.55807 | 6.91819–7.57086 | — | 1.22154 | 0.18919 | 148.7 | 15.17 | 3.12351 | 5.61946 | 5.56019 |
| `base-high_cold-i10u` | 5.06333–5.35503 | 6.58232–7.29570 | — | 1.18556 | 0.19995 | 344.2 | 36.85 | 2.68335 | 5.77008 | 5.66233 |
| `base-high_hot-i10u` | 5.26338–5.52707 | 6.83609–7.48192 | — | 1.20945 | 0.17374 | 165.5 | 21.89 | 2.68744 | 5.85058 | 5.75600 |
| `base-ff_25c-i10u` | 5.14576–5.43787 | 6.65234–7.35777 | — | 1.19645 | 0.20131 | 298.1 | 32.80 | 2.69021 | 5.79063 | 5.67365 |
| `base-ff_125c-i10u` | 5.19841–5.48647 | 6.67008–7.35630 | — | 1.20436 | 0.19975 | 249.0 | 28.47 | 2.68680 | 5.75727 | 5.64518 |
| `base-fs_m40c-i10u` | 5.13493–5.39446 | 6.61351–7.31928 | — | 1.19351 | 0.20961 | 243.5 | 28.29 | 3.20776 | 5.82968 | 5.65108 |
| `base-sf_m40c-i10u` | 5.17621–5.44883 | 6.83492–7.50290 | — | 1.19789 | 0.17289 | 229.4 | 28.53 | 2.65025 | 5.91557 | 5.82984 |

- **The committed circuit, unclamped, holds 8.35920–9.02470 V at 10 µA over the
  nine corners and 9.50 V nowhere.** The settled minimum is 8.35920 V at
  `ff_125c` and 8.38159 V at `high_cold`; `release` settles highest, at
  8.83551–9.02470 V. Every corner is 0.66449–1.14080 V under the floor at the
  settled minimum. The largest output anywhere is 9.09339 V at `sf_m40c`, on
  the `xdut.xp10.xm` well, 0.90661 V under the 10.0 V name-plate; the whole-run
  peak exceeds the settled maximum by up to 0.26788 V there (9.09339 −
  8.82551 V). Every corner stays under the 9.5 V ceiling.
- **This is the re-measurement the issue asked for.** At `nominal` the circuit
  settles at 8.64665–8.84197 V, 0.12–0.16 V above the 8.529–8.681 V the
  pre-repair probe recorded on `61f53006ee4c`. At `high_cold` the fleet deck
  reproduces the short probe, 8.38160–8.58157 V, within 0.1 mV.
- **No reverse exceedance at any corner.** The 6 V MOS peak is 5.91557 V at
  `sf_m40c` (84 mV under 6.0 V) and the MIM plate peak 5.82984 V. Every corner
  exceeds the forward body-junction bound: 0.81023–1.02208 V against 0.30 V,
  84–101 exceedances each, on `xdut.xp3.xm` except at `high_cold`, `ff_25c` and
  `fs_m40c` (`xdut.xn2.xm`, 1.00951 V at `fs_m40c`, the committed circuit's own
  peak figure). The deepest, 1.02208 V at `sf_m40c`, is on a corner the
  committed 42-case screen does not carry.

### Divider squares alone: `ratio` at 10 µA

| Unit | Settled VOUT (V) | Zero-load VOUT (V) | Largest anywhere (V) | Over 9.50 V floor / under 10.0 V drain (V) | Reverse exceedances | Forward body-junction peak (V) |
| --- | --- | --- | --- | --- | ---: | --- |
| `ratio-nominal-i10u` | 8.83973–9.03982 | 8.84307–9.04986 | 9.16027 | −0.66027 / +0.83973 | 0 | 0.94024 (`xdut.xp3.xm`, `db_forward`) |
| `ratio-low_line-i10u` | 8.43138–8.65816 | 8.44097–8.66747 | 8.66752 | −1.06862 / +1.33248 | 0 | 0.90216 (`xdut.xp10.xm`, `db_forward`) |
| `ratio-release-i10u` | 8.77603–8.96635 | 8.78338–8.97363 | 8.97370 | −0.72397 / +1.02630 | 0 | 1.08592 (`xdut.xp10.xm`, `db_forward`) |
| `ratio-high_cold-i10u` | 8.56997–8.77654 | 8.57227–8.78402 | 8.90937 | −0.93003 / +1.09063 | 0 | 1.01215 (`xdut.xn2.xm`, `db_forward`) |
| `ratio-high_hot-i10u` | 8.72538–8.90534 | 8.72900–8.91474 | 9.06075 | −0.77462 / +0.93925 | 0 | 0.82366 (`xdut.xp7.xm`, `db_forward`) |
| `ratio-ff_25c-i10u` | 8.59713–8.80457 | 8.59984–8.81215 | 8.90042 | −0.90287 / +1.09958 | 0 | 0.94015 (`xdut.xn2.xm`, `db_forward`) |
| `ratio-ff_125c-i10u` | 8.52953–8.73579 | 8.53301–8.74366 | 8.79975 | −0.97047 / +1.20025 | 0 | 0.81904 (`xdut.xp3.xm`, `db_forward`) |
| `ratio-fs_m40c-i10u` | 8.69845–8.91327 | 8.70270–8.92541 | 8.94018 | −0.80155 / +1.05982 | 0 | 1.01119 (`xdut.xn2.xm`, `db_forward`) |
| `ratio-sf_m40c-i10u` | 8.85601–9.03439 | 8.85837–9.04317 | 9.32146 | −0.64399 / +0.67854 | 2 | 1.01930 (`xdut.xp7.xm`, `db_forward`) |

| Unit | v1 (V) | v2 (V) | v3 (V) | ref (V) | Ripple (V) | Clock (MHz) | VIN current (mA) | 10 V drain peak (V) | 6 V MOS peak (V) | MIM plate peak (V) |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `ratio-nominal-i10u` | 5.33056–5.62940 | 6.95754–7.66150 | — | 1.20827 | 0.20009 | 225.6 | 26.20 | 9.16027 | 5.88377 | 5.80045 |
| `ratio-low_line-i10u` | 5.14334–5.45672 | 6.64695–7.37360 | — | 1.23401 | 0.22677 | 142.3 | 14.25 | 8.66752 | 5.51179 | 5.45970 |
| `ratio-release-i10u` | 5.25489–5.53946 | 6.87766–7.53365 | — | 1.22161 | 0.19032 | 149.1 | 15.49 | 8.97370 | 5.60638 | 5.54168 |
| `ratio-high_cold-i10u` | 5.16962–5.47193 | 6.73345–7.46924 | — | 1.18560 | 0.20656 | 360.1 | 40.61 | 8.90937 | 5.88843 | 5.77096 |
| `ratio-high_hot-i10u` | 5.37569–5.64711 | 6.98447–7.65264 | — | 1.20951 | 0.17996 | 173.4 | 24.21 | 9.06075 | 5.97177 | 5.88200 |
| `ratio-ff_25c-i10u` | 5.25517–5.55644 | 6.80036–7.52701 | — | 1.19649 | 0.20744 | 311.5 | 36.05 | 8.90042 | 5.90751 | 5.78979 |
| `ratio-ff_125c-i10u` | 5.30919–5.60581 | 6.81012–7.51633 | — | 1.20439 | 0.20626 | 259.4 | 31.20 | 8.79975 | 5.88361 | 5.76591 |
| `ratio-fs_m40c-i10u` | 5.24437–5.51383 | 6.76500–7.48971 | — | 1.19359 | 0.21482 | 257.6 | 31.42 | 8.94018 | 5.94799 | 5.77585 |
| `ratio-sf_m40c-i10u` | 5.28704–5.56682 | 6.99605–7.68609 | — | 1.19797 | 0.17838 | 241.3 | 31.79 | 9.32146 | 6.04626 | 5.95619 |

- **Divider squares alone hold 8.43138–9.03982 V at 10 µA and 9.50 V nowhere.**
  The settled minimum is 8.43138 V at `low_line` and 8.52953 V at `ff_125c`;
  `nominal` settles highest, at 8.83973–9.03982 V. Every corner is
  0.64399–1.06862 V under the floor. The largest output is 9.32146 V at
  `sf_m40c`; every corner stays under the 9.5 V ceiling, by 0.17854–0.83248 V.
  The change is not monotone in the output: against `base` it lowers `low_line`
  by 0.088 V at the settled minimum and raises `high_cold` by 0.188 V.
- **Settled output falls below the estimated clamp balance.** At
  8.0 × ref the first-order balances are 9.3–9.9 V, above every settled output,
  consistent with limited pump headroom. This comparison cannot establish
  shunt current during start-up. Set point
  alone does not reach 9.5 V at any of the nine corners.
- **Two reverse exceedances at `sf_m40c`: the 6 V MOS name-plate is exceeded.**
  `xdut.xn1.xm` gate-to-body and `xdut.xn2.xm` drain-to-body reach 6.04626 V
  against 6.0 V. The raised stage-1 tap (4.6 × ref) and clock rail (2.5 × ref)
  lift `v1` to 5.56682 V there and the stage-1 plate with it. The 6 V MOS peak
  sits on `xdut.xn2.xm` at every corner, 5.51179 V at `low_line` to 6.04626 V
  at `sf_m40c`, with 5.97177 V at `high_hot` and 5.94799 V at `fs_m40c` within
  60 mV of the name-plate. The short probe's 5.88815 V at `high_cold` reads
  5.88843 V on the fleet deck; no probe had covered `sf_m40c`, and the short
  probes' note that the committed circuit's stage-1 peak sits at `high_hot` is
  where this candidate comes second-nearest. The MIM plate peak is 5.95619 V at
  `sf_m40c`, 44 mV under.
- Every corner exceeds the forward body-junction bound, 0.81904–1.08592 V with
  100–101 exceedances each, on `xdut.xn2.xm`, `xp3.xm`, `xp7.xm` or `xp10.xm` by
  corner.

### The fourth stage: `s4` at 10 µA

| Unit | Settled VOUT (V) | Zero-load VOUT (V) | Largest anywhere (V) | Over 9.50 V floor / under 10.0 V drain (V) | Reverse exceedances | Forward body-junction peak (V) |
| --- | --- | --- | --- | --- | ---: | --- |
| `s4-nominal-i10u` | 9.46568–9.62185 | 9.46578–9.63008 | 9.90525 | −0.03432 / +0.09475 | 0 | 1.04945 (`xdut.xp11.xm`, `db_forward`) |
| `s4-low_line-i10u` | 9.58208–9.76349 | 9.59699–9.77839 | 9.77841 | +0.08208 / +0.22159 | 0 | 0.79826 (`xdut.xn2.xm`, `db_forward`) |
| `s4-release-i10u` | 9.59081–9.74226 | 9.59098–9.74920 | 9.97801 | +0.09081 / +0.02199 | 0 | 1.05237 (`xdut.xp11.xm`, `db_forward`) |
| `s4-high_cold-i10u` | 9.19064–9.34779 | 9.19067–9.35447 | 9.67779 | −0.30936 / +0.32221 | 0 | 1.17185 (`xdut.xp11.xm`, `db_forward`) |
| `s4-high_hot-i10u` | 9.50103–9.63938 | 9.50118–9.64784 | 9.87818 | +0.00103 / +0.12182 | 0 | 0.85677 (`xdut.xp11.xm`, `db_forward`) |
| `s4-ff_25c-i10u` | 9.33066–9.49122 | 9.33071–9.49694 | 9.70242 | −0.16934 / +0.29758 | 0 | 1.02725 (`xdut.xp11.xm`, `db_forward`) |
| `s4-ff_125c-i10u` | 9.38008–9.54167 | 9.38177–9.54917 | 9.58406 | −0.11992 / +0.41594 | 0 | 0.82531 (`xdut.xp11.xm`, `db_forward`) |
| `s4-fs_m40c-i10u` | 9.28709–9.45663 | 9.28718–9.46637 | 9.67737 | −0.21291 / +0.32263 | 0 | 1.13831 (`xdut.xp11.xm`, `db_forward`) |
| `s4-sf_m40c-i10u` | 9.37534–9.50862 | 9.37551–9.51801 | 9.97844 | −0.12466 / +0.02156 | 0 | 1.19778 (`xdut.xp11.xm`, `db_forward`) |

| Unit | v1 (V) | v2 (V) | v3 (V) | ref (V) | Ripple (V) | Clock (MHz) | VIN current (mA) | 10 V drain peak (V) | 6 V MOS peak (V) | MIM plate peak (V) |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `s4-nominal-i10u` | 5.23017–5.50820 | 6.67615–7.26450 | 8.15109–8.65761 | 1.20830 | 0.15617 | 214.3 | 28.56 | 9.90525 | 5.73704 | 5.63155 |
| `s4-low_line-i10u` | 5.10592–5.40727 | 6.61764–7.25198 | 8.14888–8.70771 | 1.23403 | 0.18141 | 141.2 | 17.22 | 9.77841 | 5.47119 | 5.41051 |
| `s4-release-i10u` | 5.13282–5.40755 | 6.65569–7.22470 | 8.21851–8.71160 | 1.22164 | 0.15144 | 147.8 | 19.52 | 9.97801 | 5.50627 | 5.43346 |
| `s4-high_cold-i10u` | 5.07589–5.35453 | 6.45529–7.06367 | 7.90063–8.41078 | 1.18562 | 0.15715 | 344.1 | 43.00 | 9.67779 | 5.73292 | 5.60415 |
| `s4-high_hot-i10u` | 5.28046–5.52139 | 6.73199–7.28246 | 8.13739–8.61510 | 1.20955 | 0.13835 | 165.5 | 26.13 | 9.87818 | 5.79977 | 5.70183 |
| `s4-ff_25c-i10u` | 5.15803–5.43503 | 6.55481–7.16141 | 7.98606–8.50692 | 1.19650 | 0.16056 | 298.1 | 38.40 | 9.70242 | 5.75619 | 5.62574 |
| `s4-ff_125c-i10u` | 5.21366–5.47946 | 6.60877–7.19946 | 7.99838–8.52295 | 1.20440 | 0.16159 | 249.1 | 33.42 | 9.58406 | 5.72935 | 5.60270 |
| `s4-fs_m40c-i10u` | 5.13887–5.39981 | 6.48823–7.11281 | 8.01220–8.54930 | 1.19362 | 0.16955 | 243.5 | 33.20 | 9.67737 | 5.79301 | 5.59561 |
| `s4-sf_m40c-i10u` | 5.19237–5.44673 | 6.66053–7.22230 | 8.11536–8.57752 | 1.19802 | 0.13328 | 229.3 | 33.88 | 9.97844 | 5.80611 | 5.69652 |

### The fourth stage: `s4` at zero load

| Unit | Settled VOUT (V) | Zero-load VOUT (V) | Largest anywhere (V) | Over 9.50 V floor / under 10.0 V drain (V) | Reverse exceedances | Forward body-junction peak (V) |
| --- | --- | --- | --- | --- | ---: | --- |
| `s4-nominal-i0` | 9.46594–9.62173 | 9.46578–9.63008 | 9.90525 | −0.03406 / +0.09475 | 0 | 1.04945 (`xdut.xp11.xm`, `db_forward`) |
| `s4-low_line-i0` | 9.59700–9.77837 | 9.59699–9.77839 | 9.77847 | +0.09700 / +0.22153 | 0 | 0.79826 (`xdut.xn2.xm`, `db_forward`) |
| `s4-release-i0` | 9.59090–9.74235 | 9.59098–9.74920 | 9.97801 | +0.09090 / +0.02199 | 0 | 1.05237 (`xdut.xp11.xm`, `db_forward`) |
| `s4-high_cold-i0` | 9.19067–9.34783 | 9.19067–9.35447 | 9.67779 | −0.30933 / +0.32221 | 0 | 1.17185 (`xdut.xp11.xm`, `db_forward`) |
| `s4-high_hot-i0` | 9.50116–9.63951 | 9.50118–9.64784 | 9.87818 | +0.00116 / +0.12182 | 0 | 0.85677 (`xdut.xp11.xm`, `db_forward`) |
| `s4-ff_25c-i0` | 9.33071–9.49129 | 9.33071–9.49694 | 9.70242 | −0.16929 / +0.29758 | 0 | 1.02725 (`xdut.xp11.xm`, `db_forward`) |
| `s4-ff_125c-i0` | 9.38177–9.54334 | 9.38177–9.54917 | 9.58406 | −0.11823 / +0.41594 | 0 | 0.82531 (`xdut.xp11.xm`, `db_forward`) |
| `s4-fs_m40c-i0` | 9.28714–9.45669 | 9.28718–9.46637 | 9.67737 | −0.21286 / +0.32263 | 0 | 1.13831 (`xdut.xp11.xm`, `db_forward`) |
| `s4-sf_m40c-i0` | 9.37537–9.50866 | 9.37551–9.51801 | 9.97844 | −0.12463 / +0.02156 | 0 | 1.19778 (`xdut.xp11.xm`, `db_forward`) |

| Unit | v1 (V) | v2 (V) | v3 (V) | ref (V) | Ripple (V) | Clock (MHz) | VIN current (mA) | 10 V drain peak (V) | 6 V MOS peak (V) | MIM plate peak (V) |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `s4-nominal-i0` | 5.23089–5.50819 | 6.67626–7.26430 | 8.15135–8.65761 | 1.20830 | 0.15579 | 214.3 | 28.56 | 9.90525 | 5.73704 | 5.63155 |
| `s4-low_line-i0` | 5.10922–5.41046 | 6.62440–7.25841 | 8.15891–8.71758 | 1.23403 | 0.18137 | 141.2 | 17.20 | 9.77847 | 5.47119 | 5.41051 |
| `s4-release-i0` | 5.13283–5.40756 | 6.65572–7.22474 | 8.21857–8.71165 | 1.22164 | 0.15145 | 147.8 | 19.51 | 9.97801 | 5.50627 | 5.43346 |
| `s4-high_cold-i0` | 5.07589–5.35453 | 6.45530–7.06369 | 7.90065–8.41081 | 1.18562 | 0.15715 | 344.1 | 43.00 | 9.67779 | 5.73292 | 5.60415 |
| `s4-high_hot-i0` | 5.28046–5.52139 | 6.73203–7.28250 | 8.13747–8.61518 | 1.20955 | 0.13835 | 165.5 | 26.13 | 9.87818 | 5.79977 | 5.70183 |
| `s4-ff_25c-i0` | 5.15839–5.43500 | 6.55495–7.16131 | 7.98607–8.50698 | 1.19650 | 0.16058 | 298.1 | 38.40 | 9.70242 | 5.75619 | 5.62574 |
| `s4-ff_125c-i0` | 5.21366–5.47946 | 6.60931–7.20000 | 7.99939–8.52399 | 1.20440 | 0.16157 | 249.1 | 33.41 | 9.58406 | 5.72935 | 5.60270 |
| `s4-fs_m40c-i0` | 5.13887–5.39981 | 6.48824–7.11283 | 8.01223–8.54933 | 1.19362 | 0.16955 | 243.5 | 33.20 | 9.67737 | 5.79301 | 5.59561 |
| `s4-sf_m40c-i0` | 5.19237–5.44673 | 6.66054–7.22231 | 8.11537–8.57754 | 1.19802 | 0.13329 | 229.3 | 33.88 | 9.97844 | 5.80611 | 5.69652 |

- **The settled minimum meets 9.50 V at three corners and misses it at six, at
  10 µA and at zero load alike.** At 10 µA it passes at `low_line` (+0.08208 V
  over the floor at the settled minimum), `release` (+0.09081 V) and `high_hot`
  (+0.00103 V, a millivolt), and misses at `nominal` (−0.03432 V), `ff_125c`
  (−0.11992 V), `sf_m40c` (−0.12466 V), `ff_25c` (−0.16934 V), `fs_m40c`
  (−0.21291 V) and `high_cold` (−0.30936 V); settled 9.19064–9.76349 V. The
  zero-load decks settle at 9.19067–9.77837 V and hold or miss at the same
  corners, within 0.01492 V of the 10 µA decks at the settled minimum and
  0.00006 V at the largest output. Over the full 10–20 µs hold at 10 µA,
  only `low_line` and `release` stay above 9.50 V. At `high_hot` the output
  dips to 9.49913 V at 10.022 µs before settling to a minimum of 9.50103 V.
- **The four full-deck probes reproduce in the fleet.** `nominal`, `low_line`,
  `release` and `ff_125c` match the archived probes to the digit, as the short
  probe's `high_cold` does (9.19066–9.34784 V against 9.19064–9.34779 V).
- **`sf_m40c` now sets the drain margin: 21.56 mV.** Its start-up peak is
  9.97844 V, 0.43 mV tighter than `release`'s 9.97801 V (21.99 mV), both on
  `xdut.xsh2.xclamp_hi.xm` drain-to-body and the `xdut.xp11.xm` well, the
  nearest pair at every corner. The peak sits 0.01492–0.46982 V above the
  settled maximum and does not follow the reference: `low_line`, the sentinel
  with the highest reference, peaks at 9.77841 V at 10 µA. The lowest peak
  is 9.58406 V at `ff_125c`. The highest is at `sf_m40c`, whose reference
  is 10.28 mV below `nominal`'s (1.20830 − 1.19802 V).
- **Release adds nothing.** The release window's maximum is 0.0001–0.008 V
  under the zero-load window's at every corner. Start-up sets the peak at eight
  corners. At `low_line` the loaded deck peaks at 1.78050 µs before the idle
  window, and the zero-load deck peaks at 22.956 µs, after the scheduled
  release edge.
- **Over the HV3 ceiling at all nine corners at both loads.** The largest
  output exceeds 9.5 V by 0.08406–0.47844 V in every deck; the settled maximum
  exceeds it at six corners, by up to 0.27837 V at `low_line`, and stays under
  at `high_cold`, `ff_25c` and `fs_m40c`. HV3 is not edited and this is not a
  device-rating failure.
- **No reverse exceedance in any of the 18 decks.** The 6 V MOS peak is
  5.80611 V at `sf_m40c` and the MIM plate peak 5.70183 V at `high_hot`, both
  under 6.0 V.
- **Every deck exceeds the forward body-junction bound, deeper than any
  probe.** 116–133 exceedances per deck, 0.79826–1.19778 V against 0.30 V, on
  `xdut.xp11.xm` (the new stage-4 input switch) at every corner but `low_line`
  (`xdut.xn2.xm`). The deepest is 1.19778 V at `sf_m40c`, against the probes'
  1.05237 V and the committed circuit's 1.00951 V.
- **The first-order window reads the settled output high by 33–149 mV** at the
  five sentinels (9.82138 V carried against 9.67278 V measured at `low_line`),
  and mis-ranks the peaks as the second pass found. The candidate draws
  17.22–43.00 mA from VIN to deliver 10 µA.

### Verdict (third pass): no

- **Set point alone does not reach 9.5 V.** Unclamped, the committed circuit
  holds 8.35920–9.02470 V at 10 µA over the nine corners; with the divider
  squares alone, 8.43138–9.03982 V. Neither holds 9.50 V at any corner.
- **The smallest change that reaches 9.5 V at any corner, a fourth stage behind
  the 70:10 clamp, does not reach it at every corner.** The settled minimum
  passes at `low_line`, `release` and `high_hot` and misses at six, by up to 0.30936 V at `high_cold`,
  at 10 µA and at zero load. Only `low_line` and `release` pass throughout the
  10–20 µs hold at 10 µA. At `high_hot` VOUT dips to 9.49913 V at 10.022 µs.
- **A higher ratio is not shown to fit.** Closing `high_cold` needs 0.30936 V
  more held output, and the first-order window puts the ratio at 8.151 or
  above. The candidate's start-up peak already leaves 21.56 mV to the 10.0 V
  drain name-plate at `sf_m40c` and 21.99 mV at `release`, less than the
  shortfall at every corner that misses, and at 8.2 × ref the first-order
  held estimate at `low_line` is 10.06815 V after subtracting the offset.
  The transient bound uses 8.2 × 1.23387 V + 0.29460 V = 10.41233 V.
  Both are estimates. No deck here measures a higher ratio.
- **Every one of the 36 decks exceeds the 0.30 V forward body-junction bound**,
  0.79826–1.19778 V on the candidate, so an unqualified yes is not available
  whichever ratio holds. The divider-only candidate also exceeds the 6.0 V MOS
  name-plate at `sf_m40c` (6.04626 V).
- **What depends on an unconfirmed rating.** The 10 V drain, 6 V MOS and MIM
  figures are name-plates, not foundry ratings (gap 2 of the design record).
  That the candidate misses the floor at six corners and exceeds the junction
  bound everywhere does not depend on them; that its start-up peak fits under
  the drain name-plate, and that the divider-only candidate fails at `sf_m40c`,
  does. The junction bound's disposition is issue #147's. The area is
  0.660043 mm² for the fourth stage (+29.2 % over the present 0.510685 mm²
  estimate) and 0.510728 mm² for the divider alone.

## Local probes

Single corners on this host, ngspice 47, as a debug probe
and never as the matrix: the 9 µs short timeline (EN at 100 ns, load at 4 µs,
settled 7–8 µs) at a 0.4 ns step. They are not the nine-corner record, and the
0.4 ns step reads the switching peaks low; the full-deck probes below repeat
`nominal` at the fleet's own settings and add three corners. Each deck and log
is archived under `results/probes` and replays from `results/probes.json`
(`bench.py check`). The fleet screen above reproduces `s4-high_cold-i10u`
within 0.1 mV and `ratio-high_cold-i10u` within 0.3 mV.

| Unit | Settled VOUT (V) | Zero-load VOUT (V) | Largest anywhere (V) | Over 9.50 V floor / under 10.0 V drain (V) | Reverse exceedances | Forward body-junction peak (V) |
| --- | --- | ---: | ---: | --- | ---: | ---: |
| `base-high_cold-i10u` | 8.38160–8.58157 | 8.38442–8.58683 | 8.68911 | −0.11840 / +1.31089 | 0 | 1.01070 (`xdut.xn2.xm`, `db_forward`) |
| `ratio-high_cold-i10u` | 8.56999–8.77658 | 8.57304–8.78402 | 8.90979 | −0.72342 / +1.09021 | 0 | 1.01224 (`xdut.xn2.xm`, `db_forward`) |
| `s4-high_cold-i10u` | 9.19066–9.34784 | 9.19166–9.35447 | 9.67815 | −0.30934 / +0.32185 | 0 | 1.17058 (`xdut.xp11.xm`, `db_forward`) |
| `s4-nominal-i10u` | 9.46585–9.62199 | 9.46790–9.63017 | 9.90498 | −0.03415 / +0.09502 | 0 | 1.04866 (`xdut.xp11.xm`, `db_forward`) |

| Unit | v1 (V) | v2 (V) | v3 (V) | ref (V) | Ripple (V) | Clock (MHz) | VIN current (mA) | 10 V drain peak (V) | 6 V MOS peak (V) | MIM plate peak (V) |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `base-high_cold-i10u` | 5.06334–5.35504 | 6.58232–7.29572 | — | 1.18570 | 0.19997 | 344.2 | 36.85 | 8.68911 | 5.76961 | 5.66261 |
| `ratio-high_cold-i10u` | 5.16963–5.47195 | 6.73346–7.46928 | — | 1.18584 | 0.20659 | 360.1 | 40.61 | 8.90979 | 5.88815 | 5.77102 |
| `s4-high_cold-i10u` | 5.07590–5.35456 | 6.45530–7.06372 | 7.90064–8.41083 | 1.18589 | 0.15719 | 344.1 | 43.00 | 9.67815 | 5.73291 | 5.60416 |
| `s4-nominal-i10u` | 5.23061–5.50834 | 6.67625–7.26465 | 8.15126–8.65771 | 1.20869 | 0.15615 | 214.4 | 28.57 | 9.90498 | 5.73688 | 5.63207 |

- **Set point alone does not reach 9.5 V.** At `high_cold` the committed
  circuit settles at 8.38160–8.58157 V at 10 µA with its shunt removed, between
  its committed zero-load (8.38400–8.58683 V) and 0.25 mA (8.32330–8.52395 V)
  controls, 0.92 V under the floor.
- **Divider squares alone add 0.19 V at `high_cold` and stay under 9.5 V.**
  The 8.0 × ref clamp, the 4.6 × ref tap and the 2.5 × ref clock rail settle at
  8.56999–8.77658 V, 0.72 V under the floor at the settled maximum, below
  the estimated clamp balance near 9.3 V. The stage-1 plate
  and `v1` rise with the tap and the clock: the 6 V MOS peak is 5.88815 V and
  the MIM plate peak 5.77102 V, 112 mV and 229 mV under their name-plates at
  this corner. The committed circuit's stage-1 peak is at `high_hot`
  (5.84188 V), which no probe here covers.
- **The fourth stage supplies the headroom and the clamp spends it.** At
  `high_cold` the candidate holds 9.19066–9.34784 V at 10 µA, where the
  first-order balance at 8.0 × ref is 9.32145 V and `v3` sits at
  7.90064–8.41083 V; at `nominal` it holds 9.46585–9.62199 V. Both are under
  the 9.50 V floor at the settled minimum.
- **The start-up peak leaves 95 mV to the 10.0 V name-plate at `nominal`**
  (9.90498 V on `xdut.xsh2.xclamp_hi.xm` and the `xdut.xp11`–`xp14` wells,
  against a zero-load window of 9.46790–9.63017 V). A corner with a higher
  reference starts higher still.
- **No reverse exceedance in any probe.** Every forward body-junction
  exceedance on the candidate peaks on the new stage-4 input switch
  (`xdut.xp11.xm`, 1.04866–1.17058 V), deeper than the committed circuit's
  1.00951 V.
- The candidate draws 28.57–43.00 mA from VIN to deliver 10 µA: the shunt
  burns the fourth stage's excess.

## Full-deck probes

The fleet deck itself, one corner at a time on this host: the committed 24 µs
timeline at the 0.2 ns step, so each deck is byte for byte the unit the fleet
would run (`deck_sha256` in `results/probes-full.json`). They are still not the
nine-corner record. Every required measurement resolved in each, and each took
15–24 min of one core here (two at a time) against the 3400 s unit timeout.
Each deck and log is archived under `results/probes-full` (`bench.py check`).
The fleet screen above reproduces all four to the digit.

| Unit | Settled VOUT (V) | Zero-load VOUT (V) | Largest anywhere (V) | Over 9.50 V floor / under 10.0 V drain (V) | Reverse exceedances | Forward body-junction peak (V) |
| --- | --- | --- | --- | --- | --- | --- |
| `s4-nominal-i10u` | 9.46568–9.62185 | 9.46578–9.63008 | 9.90525 | −0.03432 / +0.09475 | 0 | 1.04945 (`xdut.xp11.xm`, `db_forward`) |
| `s4-low_line-i10u` | 9.58208–9.76349 | 9.59699–9.77839 | 9.77841 | +0.08208 / +0.22159 | 0 | 0.79826 (`xdut.xn2.xm`, `db_forward`) |
| `s4-release-i10u` | 9.59081–9.74226 | 9.59098–9.74920 | 9.97801 | +0.09081 / +0.02199 | 0 | 1.05237 (`xdut.xp11.xm`, `db_forward`) |
| `s4-ff_125c-i10u` | 9.38008–9.54167 | 9.38177–9.54917 | 9.58406 | −0.11992 / +0.41594 | 0 | 0.82531 (`xdut.xp11.xm`, `db_forward`) |

| Unit | v1 (V) | v2 (V) | v3 (V) | ref (V) | Ripple (V) | Clock (MHz) | VIN current (mA) | 10 V drain peak (V) | 6 V MOS peak (V) | MIM plate peak (V) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `s4-nominal-i10u` | 5.23017–5.50820 | 6.67615–7.26450 | 8.15109–8.65761 | 1.20830 | 0.15617 | 214.3 | 28.56 | 9.90525 | 5.73704 | 5.63155 |
| `s4-low_line-i10u` | 5.10592–5.40727 | 6.61764–7.25198 | 8.14888–8.70771 | 1.23403 | 0.18141 | 141.2 | 17.22 | 9.77841 | 5.47119 | 5.41051 |
| `s4-release-i10u` | 5.13282–5.40755 | 6.65569–7.22470 | 8.21851–8.71160 | 1.22164 | 0.15144 | 147.8 | 19.52 | 9.97801 | 5.50627 | 5.43346 |
| `s4-ff_125c-i10u` | 5.21366–5.47946 | 6.60877–7.19946 | 7.99838–8.52295 | 1.20440 | 0.16159 | 249.1 | 33.42 | 9.58406 | 5.72935 | 5.60270 |

- **The full deck reproduces the short probe at `nominal`.** Settled
  9.46568–9.62185 V against 9.46585–9.62199 V and largest output 9.90525 V
  against 9.90498 V: at this corner the 0.4 ns step did not read the start-up
  peak low, and the 34 mV miss under the floor at the settled minimum stands.
- **The fourth stage holds 9.5 V at two sentinels and misses it at three
  corners.** At `low_line` and `release` it settles at 9.58208–9.76349 V and
  9.59081–9.74226 V at 10 µA, over zero-load windows of 9.59699–9.77839 V and
  9.59098–9.74920 V, with 0 reverse exceedances in each. It misses the floor at
  the settled minimum by 0.03432 V at `nominal`, 0.11992 V at `ff_125c` and
  0.30934 V at `high_cold`. `ff_125c` is the one added corner probed; its
  reference, 1.20440 V, is below `nominal`'s.
- **`release`, not `low_line`, sets the drain margin: 22 mV.** The start-up
  peak is 9.97801 V there, on `xdut.xsh2.xclamp_hi.xm` and the `xdut.xp11`
  well, against 9.90525 V at `nominal`, 9.77841 V at `low_line` and 9.58406 V
  at `ff_125c`. The peak sits 0.11–0.41 V above the settled output and does
  not follow the reference: the sentinel with the highest reference is not the
  one nearest the name-plate, which supersedes the short probes' expectation
  that a higher-reference corner starts higher. At 8.0 × ref the next ratio up
  has less peak room at `release` (22 mV) than the shortfall it would have to
  close at `nominal` (34 mV), let alone at `ff_125c` (120 mV) or `high_cold`
  (309 mV).
- **The first-order window is within 0.15 V of the settled output but mis-ranks
  the peaks.** It carries 9.82138 V held at `low_line`, 9.69957 V at `release`
  and 9.57980 V at `nominal`; the decks measure 9.67278 V, 9.66653 V and
  9.54377 V at the settled mid. Its largest outputs (10.11598 V, 9.99417 V and
  9.87440 V) differ from the measured 9.77841 V, 9.97801 V and 9.90525 V by up
  to 0.34 V, and it puts `low_line` nearest the name-plate where the decks put
  `release`.
- **No reverse exceedance in any full deck.** The 6 V MOS peaks
  (5.47119–5.73704 V) and MIM plate peaks (5.41051–5.63155 V) stay under
  6.0 V. Every deck exceeds the forward body-junction bound (0.79826–1.05237 V
  against 0.30 V, 116–133 exceedances each), on `xdut.xp11.xm` except at
  `low_line` (`xdut.xn2.xm`).
- The candidate draws 17.22–33.42 mA from VIN to deliver 10 µA at these
  corners.

**Verdict on this evidence: no at 8.0 × ref, and a higher ratio is not shown
to fit.** The baseline and the divider-only candidate do not reach 9.50 V. The
fourth-stage candidate holds it at `low_line` and `release` and misses it at
`nominal`, `ff_125c` and `high_cold`, while its start-up peak at `release`
leaves 22 mV to the 10.0 V drain name-plate, less than the shortfall a higher
ratio has to close. Every probed corner of every netlist exceeds the 0.30 V
forward body-junction bound, so an unqualified yes is not available whichever
ratio holds. The candidate's four unprobed corners and its zero-load decks,
the other eight corners of the baseline and of the divider-only candidate, and
any other ratio await the nine-corner screen.

The nine-corner screen (Fleet screen, above) confirms this verdict: it adds
`high_hot` as a third settled pass, by a millivolt, and `sf_m40c` as a
second corner within 22 mV of the name-plate, 0.43 mV tighter than `release`.
Any other ratio is still not measured.

## Fleet screen: how it ran

`render` writes one deck list per family (9, 9 and 18 decks). On 2026-12-24
each `klt sim --backend batch --submit-only --wait-for-capacity 600` ended with
`batch_no_capacity`, limit `shared_vcpu_budget`: "N vCPU in flight … exceeds
BATCH_MAX_VCPU=224". The shards were left submitted and not launched, and were
cancelled when each pass ended. The second pass (09:19–09:52Z) submitted the
`base` list only: its three shards were refused at all six of their attempts,
`klt sim --list-jobs` showed no instance running at any listing and 512–960 vCPU
reserved by launch reservations, the oldest 27 h old, and `ratio` and `s4` were
not submitted. A waiting budget cannot drain a ledger held past its limit. A
shard left submitted and not launched is cancelled by id (`klt sim --cancel
<job id>`), the recovery that works for a job that never launched.

On 2026-12-27 (16:30–18:11Z) the fleet admitted the screen: `klt sim
--list-jobs` showed a 640 vCPU budget with 224–464 vCPU in use and reservations
at most minutes old, so the refusals were ordinary contention. The three lists
went in as blocking batch runs with `--wait-for-capacity 600`, one process per
family. The launch account reports eleven shards of three or four decks.
`base` shard 2 (`ff_125c`, `fs_m40c`, `sf_m40c`) exhausted the
run's three retry passes and was launched by `--resume` on the same run
directory, which reused the six finished units. The collected record retains
nine distinct job IDs across the 36 passing units. The submission code caps each job
at four decks. The backend label of nine decks per job comes from
`fleet_environment` in `sim/harness/ngspice_screen.py`. It divides the first
report's unit count by its listed job count, rounding up, then keeps that
label while merging later job IDs. For a resumed nine-deck list, nine units
and one reported job ID give nine decks per job even if six units were
reused on resume. The archive lacks a deck-to-job mapping and retry history,
so the nine IDs cannot independently verify the reported shard count or
identify the resumed job.

```sh
python3 layout/hv/probes/bypass8-west-vout/replay.py set-point render /tmp/sp95/base --family base
klt sim /tmp/sp95/base/request.json --backend batch --wait-for-capacity 600 \
    -o /tmp/sp95/base/run --report-out /tmp/sp95/base/run/report.json
python3 layout/hv/probes/bypass8-west-vout/replay.py set-point collect \
    /tmp/sp95/base/run /tmp/sp95/ratio/run /tmp/sp95/s4/run
python3 layout/hv/probes/bypass8-west-vout/replay.py set-point check
```

`collect` takes the three run directories in any order and replays a unit no
run passed from `results/logs` once its row still names the current deck.
`results/record.json` carries the nine-corner tables above.

## Reproduce

Set `PDK_ROOT` to the parent of the pinned GF180D installation and run from the
repository root. These results were measured on the eight-unit reference bypass, so every command goes through
[`replay.py`](../../../../layout/hv/probes/bypass8-west-vout/replay.py), which points the bench at that frozen design.

```sh
replay=layout/hv/probes/bypass8-west-vout/replay.py
python3 "$replay" set-point check     # both patches, the committed design, every archived log
python3 "$replay" set-point area      # the area table
python3 "$replay" set-point window    # the clamp's ratio window
python3 "$replay" set-point probe --unit s4-high_cold-i10u --short --step-ns 0.4
python3 "$replay" set-point probe --unit s4-low_line-i10u     # the fleet deck at one corner
python3 "$replay" set-point archive-probe KEEP_DIR --unit s4-low_line-i10u --step-ns 0.2
```
