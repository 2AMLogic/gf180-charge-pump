# The four 3.63 V corners outside the sentinel set

**The original stress screen's five sentinels miss the worst case.** Screened on the batch fleet with the routed bench's own 24 µs load deck — six terminal pairs per MOSFET, every MIM plate, both PNP polarities and every PMOS well, over the whole transient — the routed pump exceeds the 6.0 V class at three of the four 3.63 V corners outside the sentinel set. The worst, `sf` at −40 °C, peaks at **6.26319 V**, above either failing sentinel, and takes a second node over the class: the intermediate tap `v1` reaches **6.05411 V**, so **99 reverse exceedances fall on 55 instances** there against 8 on 4 at `high_cold`. The reference bypass that [`../reference-decap`](../reference-decap/README.md) sized on the sentinels clears the bound at all four corners, **zero reverse exceedances with eight units**, but leaves **50.4 mV** at `fs`, −40 °C, half of what its sizing rule asked for. Of the counts tested on that routing, the smallest to meet the rule at all nine corners is **64 units**, with a thinnest margin of **104.0 mV**. [Fleet record](results/measurements.json) · [Bypass sweep](sweep/measurements.json) · [Decision record](../../../../spec/0004-hv-stress-screen-corners.md) · [Bench](bench.py)

Issue #266. The original study used the 448-device routing. The [west-port probes](#west-port-startup-probes) use the repaired 549-device routing.

## The four corners

Each is inside the HV1 input range and on the S9 grid, at the top of that range, and none is among HV6's five sentinels. The two sentinels that fail as routed are listed for contrast.

| Corner | MOS | MIM | Resistor | BJT | Temperature | Input | Sentinel |
| --- | --- | --- | --- | --- | ---: | ---: | --- |
| `ff_25c` | ff | ff | ff | ff | 25 °C | 3.63 V | no |
| `ff_125c` | ff | ff | ff | ff | 125 °C | 3.63 V | no |
| `fs_m40c` | fs | typical | typical | typical | −40 °C | 3.63 V | no |
| `sf_m40c` | sf | ss | ss | ss | −40 °C | 3.63 V | no |
| `high_cold` | ff | ff | ff | ff | −40 °C | 3.63 V | yes |
| `high_hot` | sf | ss | typical | typical | 125 °C | 3.63 V | yes |

## The screen at the added corners

Twelve 24 µs cases ran as `klt sim` deck lists on the batch fleet: the four corners on three circuits, the routed one, the routed one with the eight-unit bypass #263 proposes, and the routed one with 64 units. The decks are the routed bench's own, so each of the 267 MOSFETs, 144 MIM plates, 10 PNPs and every raised well is screened as in [the sentinel record](../routed-corners/results/measurements.json), with the same stimulus: EN at 100 ns, the 250 µA load from 10 to 20 µs and the release after it. The peaks are the larger stage-1 plate, the smaller one and the intermediate tap, over 0–24 µs.

| Corner | Circuit | `C1B` peak (V) | `C1A` peak (V) | `v1` peak (V) | Reverse exceedances |
| --- | --- | ---: | ---: | ---: | ---: |
| `ff`, 25 °C | as routed | 6.04932 | 5.94307 | 5.70323 | 4 |
| `ff`, 25 °C | eight units | 5.84880 | 5.73954 | 5.46361 | 0 |
| `ff`, 25 °C | 64 units | 5.78349 | 5.67425 | 5.38761 | 0 |
| `ff`, 125 °C | as routed | 5.80364 | 5.69604 | 5.36764 | 0 |
| `ff`, 125 °C | eight units | 5.72760 | 5.62397 | 5.29511 | 0 |
| `ff`, 125 °C | 64 units | 5.68374 | 5.57941 | 5.24925 | 0 |
| `fs`, −40 °C | as routed | 6.19240 | 6.06237 | 5.76319 | 8 |
| `fs`, −40 °C | eight units | 5.94964 | 5.82775 | 5.50218 | 0 |
| `fs`, −40 °C | 64 units | 5.89602 | 5.77491 | 5.43921 | 0 |
| `sf`, −40 °C | as routed | 6.26319 | 6.16797 | 6.05411 | 99 |
| `sf`, −40 °C | eight units | 5.91561 | 5.81122 | 5.63651 | 0 |
| `sf`, −40 °C | 64 units | 5.83816 | 5.73212 | 5.55231 | 0 |

- **As routed, three corners cross.** The reverse exceedances at `ff`, 25 °C are the gate-body of `XM254` and `XM255` and the drain-body of `XM257` and `XM258`, the two fingers of each stage-1 NMOS switch. At the two cold corners both plates cross, so both pairs exceed on both metrics. `ff` at 125 °C never crosses: its plates peak at 5.80364 V, 196 mV under the bound, and its 104 exceedances are all forward.
- **It is the same start-up excursion.** `ref` peaks 8.25 %, 6.25 %, 8.60 % and 9.98 % above its own level over 1.0–1.2 µs at the four corners as routed, against 10.19 % at `high_cold`, the regulated clock rail peaks at 3.2565–3.2918 V, and the plates peak at 360, 427, 409 and 471 ns, 260–371 ns after EN begins to rise.
- **With the bypass nothing exceeds in reverse at any node.** Not the switches, not `v1`, no well, no MIM plate and no PNP, at either count. The forward body-junction miss stands unchanged: 88–104 exceedances per case, the worst 0.77545–0.98705 V on `XM257` against 0.30 V, the open item under #147.

## The second node

At `sf`, −40 °C the intermediate tap `v1` leaves the 6.0 V class too, as routed and at no other screened corner. It peaks at 6.05411 V at 471 ns and at 5.36961 V over 1.0–1.2 µs. Fifty-one instances sit on it, in four device classes, and every one of them exceeds by the tap's own 54 mV:

| On `v1` | Instances | Device | Metric | Bound |
| --- | --- | --- | --- | ---: |
| The first shunt, `XM212`–`XM251` | 40 | `nfet_06v0` | drain-source and drain-body | 6.0 V |
| The second shunt's cascode, `XM260`–`XM263` | 4 | `nfet_10v0_asym` | gate-body | 6.0 V, name-plate |
| `XM96`, a stage-1 PMOS with its well on the tap | 1 | `pfet_06v0` well | well to substrate | 6.0 V |
| MIM units `XC429`, `XC430`, `XC431`, `XC438`, `XC439`, `XC440` | 6 | `cap_mim_2f0_m4m5_noshield` | plate | 6.0 V |

With the eight stage-1 switch metrics that makes the 99 exceedances of the record. Eight units bring the tap to 5.63651 V and 64 to 5.55231 V. At every other screened corner the tap stays below 5.80 V as routed.

## The bypass count on nine corners

`../reference-decap` sized the bypass by one rule: the fewest 40 × 40 µm units that keep every screened corner at least 100 mV under the 6.0 V class, which carries no tolerance. On the two failing sentinels that gave eight. [The sweep](sweep/measurements.json) repeats the 1.2 µs start-up probe at all nine screened corners for eight counts, 72 probes on the fleet, and on nine corners the rule gives a different answer. The margin is 6.0 V less the larger stage-1 plate's peak.

| Corner | Routed | 3 units | 4 units | 6 units | 8 units | 16 units | 32 units | 64 units |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `nominal` | 49.3 | 106.1 | 122.6 | 147.4 | 161.2 | 190.3 | 206.2 | 214.0 |
| `low_line` | 472.2 | 471.8 | 471.8 | 471.8 | 471.9 | 472.0 | 472.2 | 472.3 |
| `release` | 398.0 | 395.0 | 396.8 | 401.9 | 404.6 | 413.1 | 419.6 | 423.4 |
| `high_cold` | −121.1 | 81.8 | 113.9 | 152.8 | 174.6 | 212.5 | 231.7 | 241.3 |
| `high_hot` | −26.7 | 43.7 | 61.7 | 87.6 | 103.9 | 133.0 | 149.7 | 159.2 |
| `ff`, 25 °C | −49.3 | 68.4 | 95.5 | 130.5 | 151.2 | 186.5 | 206.2 | 216.5 |
| `ff`, 125 °C | 196.4 | 230.2 | 242.4 | 260.6 | 272.4 | 293.7 | 308.0 | 316.3 |
| `fs`, −40 °C | −192.4 | −24.2 | 1.5 | 32.9 | 50.4 | 79.5 | 95.7 | 104.0 |
| `sf`, −40 °C | −263.2 | −23.1 | 14.7 | 59.0 | 84.4 | 126.9 | 150.0 | 161.8 |

Margins in millivolts. The plate peaks behind them, in volts:

| Corner | Routed | 3 units | 4 units | 6 units | 8 units | 16 units | 32 units | 64 units |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `nominal` | 5.9507 | 5.8939 | 5.8774 | 5.8526 | 5.8388 | 5.8097 | 5.7938 | 5.7860 |
| `low_line` | 5.5278 | 5.5282 | 5.5282 | 5.5282 | 5.5281 | 5.5280 | 5.5278 | 5.5277 |
| `release` | 5.6020 | 5.6050 | 5.6032 | 5.5981 | 5.5954 | 5.5869 | 5.5804 | 5.5766 |
| `high_cold` | 6.1211 | 5.9182 | 5.8861 | 5.8472 | 5.8254 | 5.7875 | 5.7683 | 5.7587 |
| `high_hot` | 6.0267 | 5.9563 | 5.9383 | 5.9124 | 5.8961 | 5.8670 | 5.8503 | 5.8408 |
| `ff`, 25 °C | 6.0493 | 5.9316 | 5.9045 | 5.8695 | 5.8488 | 5.8135 | 5.7938 | 5.7835 |
| `ff`, 125 °C | 5.8036 | 5.7698 | 5.7576 | 5.7394 | 5.7276 | 5.7063 | 5.6920 | 5.6837 |
| `fs`, −40 °C | 6.1924 | 6.0242 | 5.9985 | 5.9671 | 5.9496 | 5.9205 | 5.9043 | 5.8960 |
| `sf`, −40 °C | 6.2632 | 6.0231 | 5.9853 | 5.9410 | 5.9156 | 5.8731 | 5.8500 | 5.8382 |

- **The cold fast corners set the count.** At every count from three units up the thinnest margin on the nine corners is at `fs` or `sf`, −40 °C, never at a sentinel. Routed, the thinnest is `sf` at −263.2 mV.
- **Eight units clear the bound everywhere but keep the rule at seven corners only.** From four units up every corner is under 6.0 V. Eight leave 50.4 mV at `fs`, −40 °C and 84.4 mV at `sf`, −40 °C. Three units still leave both cold fast corners above the bound.
- **64 units are the fewest swept count that keep the rule on all nine.** At 32 units `fs`, −40 °C keeps 95.7 mV; at 64 it keeps 104.0 mV, and every other corner at least 159.2 mV. Counts between 32 and 64 were not swept, so the fewest count lies somewhere in 33–64.
- **No count of this bypass buys much more.** At `fs`, −40 °C the peak falls 16.2 mV from 16 to 32 units and 8.3 mV from 32 to 64: each doubling halves what is left, towards about 5.89 V, a margin of about 110 mV. The remainder is the rail's own response to the start-up, which [`../reference-decap`](../reference-decap/README.md) showed no bypass removes.
- **Area.** The seven units eight add over the routed 26 × 26 µm capacitor occupy 0.0112 mm², 1.3 % of the macro; the 63 that 64 add occupy 0.1008 mm², 11.8 %.

The full screen of the first section confirms the sweep at its two bypass counts: the 24 µs plate peaks equal the 1.2 µs probes within 5 µV in all twelve cases, and at eight and at 64 units no reverse exceedance remains at any of the four corners.

## The output at the added corners

These figures were taken while HV2–HV8 covered the five sentinels only. D3 of [`0004`](../../../../spec/0004-hv-stress-screen-corners.md), ratified, since puts HV2, HV3, HV5 and HV7 over these corners too. The hold is the whole of 10–20 µs at 250 µA with the 1 ns edges inside.

| Corner | Hold as routed (V) | Hold, eight units (V) | Hold, 64 units (V) | Settled as routed (V) | Release peak as routed (V) | Maximum anywhere, routed / eight / 64 (V) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `ff`, 25 °C | 8.10564–8.27725 | 8.11008–8.28509 | 8.11542–8.28271 | 8.11371–8.24685 | 8.33041 | 8.81025 / 8.47834 / 8.35480 |
| `ff`, 125 °C | 7.81732–8.06749 | 7.81855–8.06907 | 7.82036–8.07513 | 7.81981–7.95904 | 8.08539 | 8.29218 / 8.17336 / 8.09714 |
| `fs`, −40 °C | 8.08955–8.27246 | 8.09162–8.25883 | 8.10121–8.28079 | 8.12443–8.25890 | 8.36469 | 9.05866 / 8.52599 / 8.38615 |
| `sf`, −40 °C | 8.16416–8.32354 | 8.16635–8.32578 | 8.17532–8.33490 | 8.20058–8.31179 | 8.34882 | 9.36358 / 8.79450 / 8.68536 |

Three corners hold 8.0–9.0 V at 250 µA. **The fourth does not: `ff` at 125 °C holds 7.81732–8.06749 V and settles at 7.81981–7.95904 V, 180 mV under the HV2 floor**, where the disclosed miss at `low_line` is 1.84 mV. The bypass moves every hold edge by at most 13.7 mV and does not touch it. Every maximum anywhere is under the 9.5 V ceiling; the largest, 9.36358 V at `sf`, −40 °C as routed, falls to 8.79450 V with eight units.

## Fleet against probes

The excursion is over within the first microsecond: in all twelve cases the 24 µs plate peaks equal the 1.2 µs probes within 5 µV. The fleet probes repeat the 26 local probes of `../reference-decap` to the printed digit, with the same decks and circuits by hash.

## Fleet jobs

The twelve 24 µs cases ran one per job under the fleet's 3600 s whole-job ceiling, 822–1092 s each: `klt-sim-0e9e95c39ed2`, `klt-sim-bd85c223bcc2`, `klt-sim-d2d4922f3c22` and `klt-sim-bfe6e179ed4f` as routed; `klt-sim-2463d8864f7f`, `klt-sim-faba6cc1e487`, `klt-sim-0690aff5d8df` and `klt-sim-d3651cb3b32c` with eight units; `klt-sim-145b28439bc8`, `klt-sim-b7a56ce989c5` and `klt-sim-3819d8c5dca8` with 64 units. The fourth 64-unit job, `klt-sim-876ba39e6671`, was reclaimed by Spot after 405 s and the same case ran again as `klt-sim-25bedd1d0d86`. The 72 probes ran nine to a job, 25–63 s each: `klt-sim-56a6374bfdf5` (routed), `klt-sim-d26a2a31ccd7` (3), `klt-sim-2d368a901313` (4), `klt-sim-29bce2a80d25` (6), `klt-sim-5e8196d71858` (8), `klt-sim-b007e93f3c3c` (16), `klt-sim-d8115ce6496c` (32) and `klt-sim-ebffeff51c5a` (64) units; where a job resumed units an earlier submission of the same request had finished, the record keeps those logs. All ran on ngspice 47 with the pinned models, submitted with a klt 0.9.x client, the version the fleet runner ran at the time.

## West-port startup probes

The west-port GDS (`f80a1a6a…`) has the same 549 foundry device cards as the
north-port stream. The moved metal changes the capacitance matrix. The
[west-port model](west-vout/capacitance.spice.gz) combines those device cards
from [extracted.spice](../../extracted.spice) with 378 routed capacitors
(15.682634 pF to substrate and 2.798410 pF between nets). Project LVS
matched 549 devices, 57 nets and five pins. The extraction used klayout-tools
`57e1fcf7be4a` and KLayout 0.30.13. The terminal and multiplicity checks in
[routed_capacitance.py](../../routed_capacitance.py) matched the device
connections before the capacitances were mapped onto the foundry cards.

The [27 local probes](west-vout/measurements.json) use ngspice 47 and the
same 1.2 µs startup deck as the earlier sizing study. The eight-unit cases
use the installed capacitors. The 32- and 64-unit cases add 24 and 56
identical reference capacitors without changing the routing. [Decision record 0004 §5](../../../../spec/0004-hv-stress-screen-corners.md#5-the-bypass-count)
reports the margins. All cases use ideal conductors. The probes end before
the 10 µs load step.

## West-port loaded hold at low line

The 24 µs load deck uses the same west-port extraction with its eight installed
bypass units, nominal routed capacitance and ideal conductors. At `low_line`
(2.97 V, 125 °C, MOS/MIM/resistor/BJT = ss/ff/ss/ss), the load ramps from
0 to 250 µA over 10–10.001 µs and stays at 250 µA until 20 µs. The HV2
minimum and maximum cover 10–20 µs, including the edge. The device-stress
screen covers the entire 24 µs. [Extracted circuit](west-vout/capacitance.spice.gz) · [Measurements and input hashes](west-hold/measurements.json) · [ngspice log](west-hold/load-low_line.log.gz)

During the hold, VOUT reached its maximum of **8.53694 V** on the load edge at 10.0002 µs
and its minimum of **8.09256 V** at 10.9841 µs. This corner clears the
8.0 V floor by **92.56 mV**. The stress screen found zero reverse exceedances
and 113 forward exceedances. The largest was **0.85260 V** drain-to-body
on `xdut.xm156` against the 0.30 V limit. [HV2 disposition](../../../../spec/hv-variant.md#disclosed-fails-and-run-3-disposition)

Replay the archived extrema with the first command below. To repeat the
simulation, set `PDK_ROOT` to the parent of the pinned GF180D installation
and run the second command with ngspice 47 and a new output directory.

```sh
python3 layout/hv/probes/screen-corners/bench.py check
python3 layout/hv/probes/screen-corners/bench.py west-hold /tmp/west-hold
```

## Reproduce

`render DIRECTORY` writes the three four-case fleet requests and `sweep DIRECTORY` the eight nine-probe requests, into `DIRECTORY/bypass<N>/request.json` each; give them separate directories, since both name a folder `bypass0`, `bypass8` and `bypass64`. Submit each with `klt sim REQUEST --backend batch --wait-for-capacity 600 -o RUN`, then collect the runs. `check` replays all four committed archives against their GDS files, circuits, decks and logs.

```sh
python3 layout/hv/probes/screen-corners/bench.py render /tmp/screen-records
python3 layout/hv/probes/screen-corners/bench.py sweep /tmp/screen-sweep
for units in 0 8 64; do
    klt sim "/tmp/screen-records/bypass$units/request.json" --backend batch \
        --wait-for-capacity 600 -o "/tmp/screen-runs/records/bypass$units"
done
python3 layout/hv/probes/screen-corners/bench.py collect \
    /tmp/screen-runs/records/bypass0 /tmp/screen-runs/records/bypass8 /tmp/screen-runs/records/bypass64 \
    --output /tmp/screen-corners-results
python3 layout/hv/probes/screen-corners/bench.py check
```

For the west-port probes, set `PDK_ROOT` to the parent of the pinned GF180D
installation. Run `python3 layout/hv/probes/screen-corners/bench.py west /tmp/west-probes`
to write a fresh archive from the committed model. The destination must be new.
`west` and `check` accept the GDS and circuit only as the pair `bench.py` pins from one extraction,
so after a reroute, extract the new stream and update the model and both hashes together.
The 27 probes run one at a time by default. Add `--jobs 2` to run up to two ngspice processes at once.
Use the pinned extraction tools in a scratch copy of `layout/hv/`.

```sh
klt lvs lvs.json --format json > project-lvs.json
klt extract charge_pump_hv.gds --deck gf180mcu --top-cell-pins --parasitics \
    --critical-net-all --critical-net-pattern '\$*' --distributed-rc \
    --substrate-tie-ohms 1e-3 --deck-option metal_top=11K -o devices.spice --format json > extract.json
```

`render` and `sweep` verify the pinned `gf180mcuD` models that `layout/hv/README.md` describes. `collect` refuses a run whose decks, include or engine are not the ones this bench renders, and publishes its directory only after `check` accepts it as staged, by the same replay of the staged `measurements.json` and logs that `check` later runs on the committed directory. `collect-sweep` does the same for the eight sweep runs, through `check_sweep`.
