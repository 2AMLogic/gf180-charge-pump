# Study: a 9.5 V set point at 10 µA (issue #369)

Status: **partial, 2026-12-24.** The first-order figures and four single-corner
probes below are recorded. The nine-corner fleet screen (`results/record.json`)
is planned and rendered but **has not run**: the batch fleet refused every
launch that day (`batch_no_capacity`; 288–576 vCPU reserved against a 224 vCPU
budget, the oldest reservation 22 h old). Nothing here lands in the macro. The
committed generator, `design/charge_pump_hv.spice` (SHA-256
`9673ae94b829d55f087b28a5150f007d75ec7d468575f89c08f1e19685d77c36`) and every
record bound to them are unchanged.

## Question and reading

Can the high-voltage pump hold 9.50 V at 10 µA and below inside every device
limit, and at what area? Part of the load case in issue #366 (item 4).

- **Reaches 9.5 V**: the settled minimum VOUT is at least 9.50 V at every
  corner and load. The largest VOUT anywhere is reported beside it.
- **HV3** (`VOUT ≤ 9.5 V`, proposed) is not edited. A held output of 9.5 V or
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
`python3 sim/hv-variant/experiments/set-point-9v5/bench.py area`).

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
the committed record; the fleet screen measures them. The pump's own headroom
is not this limit: a fourth stage supplies it.

## Local probes

Single corners on this host, ngspice 47 on the pinned models, as a debug probe
and never as the matrix: the 9 µs short timeline (EN at 100 ns, load at 4 µs,
settled 7–8 µs) at a 0.4 ns step. They are not the nine-corner record, and the
0.4 ns step reads the switching peaks low. Each deck and log is archived under
`results/probes` and replays from `results/probes.json` (`bench.py check`).

| Unit | Settled VOUT (V) | Zero-load VOUT (V) | Largest anywhere (V) | Over 9.50 V floor / under 10.0 V drain (V) | Reverse exceedances | Forward body-junction peak (V) |
| --- | --- | ---: | ---: | --- | ---: | ---: |
| `base-high_cold-i10u` | 8.38160–8.58157 | 8.38442–8.58683 | 8.68911 | −0.11840 / +1.31089 | 0 | 1.01070 (`xdut.xn2.xm`, `db_forward`) |
| `ratio-high_cold-i10u` | 8.56999–8.77658 | 8.57304–8.78402 | 8.90979 | −0.72342 / +1.09021 | 0 | 1.01224 (`xdut.xn2.xm`, `db_forward`) |
| `s4-high_cold-i10u` | 9.19066–9.34784 | 9.19166–9.35447 | 9.67815 | −0.30934 / +0.32185 | 0 | 1.17058 (`xdut.xp11.xm`, `db_forward`) |
| `s4-nominal-i10u` | 9.46585–9.62199 | 9.46790–9.63017 | 9.90498 | −0.03415 / +0.09502 | 0 | 1.04866 (`xdut.xp11.xm`, `db_forward`) |

| Unit | v1 (V) | v2 (V) | v3 (V) | ref (V) | Ripple (V) | Clock (MHz) | VIN current (mA) | 10 V drain peak (V) | 6 V MOS peak (V) | MIM plate peak (V) |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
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
  8.56999–8.77658 V, 0.72 V under the floor at the settled maximum, with the
  clamp never engaging (its balance there is near 9.3 V). The stage-1 plate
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

## Fleet screen: not run

`render` writes one deck list per family (9, 9 and 18 decks). On 2026-12-24
each `klt sim --backend batch --submit-only --wait-for-capacity 600` ended with
`batch_no_capacity`: "N vCPU in flight … exceeds BATCH_MAX_VCPU=224". The
shards were left submitted and not launched, and were cancelled when this
record was written. Run the screen when the fleet has capacity:

```sh
python3 sim/hv-variant/experiments/set-point-9v5/bench.py render /tmp/sp95/base --family base
klt sim /tmp/sp95/base/request.json --backend batch --wait-for-capacity 600 \
    -o /tmp/sp95/base/run --report-out /tmp/sp95/base/run/report.json
python3 sim/hv-variant/experiments/set-point-9v5/bench.py collect /tmp/sp95/base/run
python3 sim/hv-variant/experiments/set-point-9v5/bench.py check
```

`collect` takes the three run directories in any order and replays a unit no
run passed from `results/logs` once its row still names the current deck.
`results/record.json` then carries the nine-corner tables the issue's first two
acceptance criteria ask for.

## Reproduce

Set `PDK_ROOT` to the parent of the pinned GF180D installation and run from the
repository root.

```sh
study=sim/hv-variant/experiments/set-point-9v5
python3 "$study/bench.py" check     # both patches, the committed design, every archived log
python3 "$study/bench.py" area      # the area table
python3 "$study/bench.py" window    # the clamp's ratio window
python3 "$study/bench.py" probe --unit s4-high_cold-i10u --short --step-ns 0.4
```
