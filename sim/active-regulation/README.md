# Charge pump with transistor-level output and clock-rail regulation

This candidate replaces the prescribed oscillator supply and the 5.45 V behavioral shunt in the [clock and capacitor experiment](../clock-cap-screen/README.md). Its external sources are VIN, the logic enable, and the test load. A GF180D bandgap supplies two error amplifiers. One controls a PMOS series pass bank on the oscillator rail, and the other drives a 6 V NMOS output shunt. The proposed specification and topology are awaiting operator decisions. [Proposed S1–S9](https://github.com/2AMLogic/gf180-charge-pump/blob/2fe66388da3946c1eafd7b098cd5e20182a6992c/spec/0001-target-spec.md)

## Circuit

The bandgap uses ten 5 × 5 µm vertical PNP units in an explicit 1:8:1 ratio, a resistor-weighted PTAT voltage, and a 700-square poly startup bleed. The oscillator supply uses a 1,600 µm total-width thin-oxide PMOS with a local bank of sixteen 40 × 40 µm MIMs. The shunt uses a 1,200 µm total-width thick-oxide NMOS and a high-voltage poly 32:10 divider. The lower nominal output target, approximately 5.0 V, leaves headroom for the shunt's finite response. Both regulators draw current whenever VIN is applied. EN controls the oscillator. The parent switch widths, body ties, pump capacitors, assumed wiring and plate parasitics are retained. [Device circuit](regulators.spice) · [Integrated deck and probes](screen.py)

## Integrated load and release

At 3.30 V, typical process and 25 °C, the integrated candidate sustained a 4.98568 V floor through 10 µs at 10 mA. The maximum during load release was 5.07176 V. Its shunt dissipated 29.08 mW at full load and 79.00 mW at no load. The most forward-biased sampled MOS junction reached 0.895 V, and the thin-oxide family reached 3.30010 V drain-to-source. A separate 1 µs supply ramp with EN rising at 1.5 µs produced a 4.98577 V loaded floor and 5.07207 V release peak. [Nominal run](records/smoke.json) · [Half-step, supply-ramp and cross-passive controls](records/controls.json)

The full screen measures 65 cases over the proposed MOS/temperature/VIN grid, with all three MIM corners at each high-input, hot/cold point. The resistor and bipolar corners track fast and slow MOS in the primary grid. The two crossed controls reverse both passive corners together. These simulations use Gear-2 and retain the greatest excursion of each gate, drain, source and body terminal pair over the complete 24 µs trace, together with the contributing instance. Positive body-forward values orient the junction for the MOS polarity. The 3.3 V and 6 V nameplates provide conservative comparisons; source/drain injection, lifetime, and current density require physical evidence. The circuit has no extracted well or interconnect resistance.

The 65 independent 24 µs transients all completed. During the full 10 µs
hold at 10 mA, VOUT spans **4.69170–5.10574 V** across all cases. The
worst peak-to-peak swing over one hold is **36.57 mV**, at FS MOS, fast MIM,
125 °C and 3.63 V. The largest load-release peak is **5.44194 V**, at slow
MOS/MIM/resistor/bipolar, 25 °C and 2.97 V. Across the 30 high-input
hot/cold cases the largest output anywhere on the 24 µs trace is
**5.23716 V**. The nominal row reproduces the standalone nominal record
exactly. These tests measure the proposed output voltage, load, ripple and
no-load ceiling on the schematic. [All 65 cases](records/pvt.json)

Stress and dissipation still constrain this design. The maximum thick-oxide
terminal differential is 5.74246 V. Its most forward-biased drain/body
junction reaches 0.97831 V. The largest thin-oxide drain/body differential
is 3.64875 V, and 50/65 cases have a thin-oxide terminal pair greater than
3.3 V. No-load shunt dissipation reaches 131.535 mW. The measurement needs
a foundry-supported junction-current and duration limit, body-tie extraction
and a thermal assessment before the device-stress claim can close.

Removing the shunt lets the fast/cold 3.63 V output reach 6.27646 V.
With both feedback paths intact, a 1 ns load edge yields a 4.84411 V loaded
floor and 4.90318 V release peak there. At slow/hot 2.97 V the same edge
gives 4.69170 V and 5.41617 V. Forcing the clock driver to VIN at the
slow/hot point raises the floor to 4.81138 V and the peak to 5.42891 V.
[Isolation and load-edge controls](records/isolation.json)

## Output shunt response

The disturbance is a 10 mA increase from 5 to 15 mA in 1 ns. The peak result is the positive output excursion divided by 10 mA. The AC result is the magnitude of the bare shunt impedance at 15 mA. Eleven runs cover the nominal point and each high-input, hot/cold MOS corner with its tracking passive models.

| Measurement | Nominal | Range |
|---|---:|---:|
| Bare shunt, settled step (Ω) | 0.403 | 0.292–2.625 |
| Bare shunt, peak step (Ω) | 20.396 | 16.288–26.975 |
| With 109 reservoir MIMs, peak step (Ω) | 15.864 | 12.568–21.043 |
| Bare shunt, 1 kHz (Ω) | 0.287 | 0.212–0.746 |
| Bare shunt, 1 MHz (Ω) | 3.190 | 1.711–6.319 |
| Bare shunt, 10 MHz (Ω) | 15.908 | 11.182–22.542 |
| Bare shunt, 100 MHz (Ω) | 18.053 | 14.717–23.622 |

The former 5.45 V threshold experiment bracketed the release limit with a frequency-independent 2–4 Ω shunt. Its on-slope does not describe this transistor circuit at switching frequencies. The actual shunt's setpoint, reservoir and driver response all enter the integrated transient. The bare shunt measurements also include 5 mA and 30 mA AC bias and six frequencies up to 300 MHz. [Parent impedance control](https://github.com/2AMLogic/gf180-charge-pump/pull/65#issuecomment-7197046055) · [Stand-alone shunt bench](impedance.py) · [Measurements](records/impedance.json)

## Host programming pulses

The [transient runner](host_pulses.py) drives the transistor pump with three consecutive 10 mA flat-top loads. Each has 1 ns leading and trailing edges. The simulation includes startup, short recovery intervals and a final enabled-idle window. Cases are typical/25 °C/3.30 V, slow/125 °C/2.97 V and fast MOS with slow MIM/−40 °C/3.63 V. The third case uses fast resistor and bipolar sections. Release is the maximum during the first microsecond following the flat top. Efficiency is the ratio of mean load power to mean input power over each flat top. [Signed source measurements and circuit hashes](records/host-pulses.json) · [Raw ngspice 46 output for all three cases](records/host-pulses)

| Flat top | Loaded voltage across three corners | Highest release | Loaded efficiency |
|---|---:|---:|---:|
| 1 µs | 4.69170–5.11905 V | 5.39415 V | 19.41–59.49% |
| 10 µs | 4.69170–5.12874 V | 5.39402 V | 19.43–58.71% |
| 100 µs | 4.69170–5.13361 V | 5.39416 V | 19.43–58.64% |

Across those conditions, 9/9 pulses stay within the proposed loaded voltage range and below or at the release ceiling. The largest final-idle input and shunt power were 250.27 mW and 131.54 mW. The applied load is an ideal current sink representing the host demand. Routing parasitics, electrothermal effects, the actual eFuse program path and the remaining PVT combinations need their own checks.

Each run also retains the greatest excursion of each of the 108 terminal pairs over its complete 119 µs, the same screen as the PVT deck, so the sharpest load edges in the suite carry a terminal-excursion record. The largest thin-oxide terminal pair is 3.63008 V, the largest thick-oxide pair 5.59605 V at slow MOS, 125 °C and 2.97 V, the most forward-biased junction 0.97831 V and the largest PNP base-emitter 0.82798 V at fast MOS, −40 °C and 3.63 V, and the reservoir MIM follows the output to 5.39416 V. All stay inside the PVT envelope. The record and raw logs were regenerated on 2026-11-29 by the screen-enabled runner with ngspice 46; every earlier measurement reproduces the superseded record at `f24d315` exactly. The [later records](records/reverse-pnp/host-pulses.json) screen 111 pairs, both emitter-base polarities included (see [Reverse emitter-base screening](#reverse-emitter-base-screening)).

## Capacitor floorplan

The GF180D PCell coupon contains 241 squares of 40 µm, one of 26 µm, one of 20 µm and three of 8 µm. All physical MIMs from both schematics are included. The active plate area is 0.386868 mm². Their 19-column placement measures **804.4 × 550.0 µm, or 0.442420 mm²**. The remaining 0.057580 mm² of the 0.50 mm² proposal would have to accommodate the MOS devices, PNPs, resistors, routing, guards and fill. The array is unwired. It has no full-core LVS or current-handling result.

The native MIM-B run checked all 12 rule categories and returned zero violations. Full native GF180D DRC checked 768 categories and reported five individual markers, DCF.1b, M1.4, M2.4, M3.4 and PL.8. The full coverage assertion accounts for the 763 empty-layout declarations and these five geometry-conditional density declarations. KLT 0.9.2 records KLayout 0.30.14 as a version mismatch to its tested 0.30.12; the exact engine and deck hashes are preserved. [Coupon GDS](records/capacitors.gds) · [DRC receipts](records/coupon-drc.json)

## Reverse emitter-base screening

The records above screen only the forward PNP emitter-base pair. The [topology comparison](../topology-compare/compare.py) screens both polarities and scores the reverse one against the proposed S6 `pnp_reverse` bound of 3.63 V, so a reverse-biased emitter-base junction in the bandgap (`xref.small`, `xref.big` and `xref.vf` have grounded bases) went unchecked by every active-regulation record. The three runners now derive their pairs with `reverse_pnp=True`, and `screen.grouped_stress` returns the reverse maximum `max_pnp_be_v` and an `exceedances` list against that bound. That is the one family the active-regulation screen scores; the MOS and MIM groups stay unscored, as before.

The committed records are append-only evidence and could not be reproduced bit-for-bit with the extra pairs, so they stand unchanged. The [batch runner](batch.py) landed later records beside them under [records/reverse-pnp/](records/reverse-pnp/), one per suite: [pvt](records/reverse-pnp/pvt.json), [mim-cross](records/reverse-pnp/mim-cross.json), [controls](records/reverse-pnp/controls.json), [isolation](records/reverse-pnp/isolation.json), [smoke](records/reverse-pnp/smoke.json), [host-pulses](records/reverse-pnp/host-pulses.json) and [cold-start](records/reverse-pnp/cold-start.json). Each keeps its committed record's header, states in `supersedes_because` why it replaces it, and replays from the raw log committed next to it under `logs/`. Every deck differs from its committed counterpart only in the three added pairs and the renumbered `pair{i}` keys: the integrated circuit has 111 pairs instead of 108, and the two isolation controls that drop the driver or the shunt have 95 and 96.

The 154 decks ran as one `klt sim` deck list on the batch fleet, 39 jobs of at most four decks with `--wait-for-capacity 600`, on the fleet's ngspice 47; the committed records were local ngspice 46 runs. At the nominal smoke point and at the corner with the largest disagreement, a local ngspice 47 run of the same deck is bit-identical to the fleet's, so the difference is the engine, not the fleet or the added pairs. Each later record's `agreement` states the result: the output, reference and driver-rail measurements agree with the committed records to within 1.44 mV, and the retained forward-pair extrema to within 8.0 mV; the nominal smoke row agrees to the last printed digit.

Across all 154 runs the largest base-emitter excursion is 0.000 V, which `xref.vf` reaches only at the start of the supply-ramp control, before the bandgap turns on. Everywhere else the junctions stay forward-biased by 0.49 V (fast MOS, MIM, resistor and bipolar, 125 °C, 3.63 V) to 0.79 V (the same corners slow, −40 °C, 2.97 V). At typical process, 25 °C, 3.30 V and the 10 mA load the base-emitter extrema are −0.672 V on `xref.big`, −0.7254 V on `xref.small` and −0.7253 V on `xref.vf`, against the 3.63 V bound. No run has a reverse emitter-base exceedance. This closes the one stress path the active-regulation records left unchecked; it changes no S6 bound or spec row.

## Reproduce

Use the repository's GF180MCU-D open_pdks build `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, ngspice 46, and a Python 3 environment. Set `GF180_PDK_PATH` to the variant directory. Both SPICE programs check the four model-file hashes. The core and regulator hashes identify the integrated circuit. Run the following from the repository root. The default is one simulator worker, and `--jobs N` changes the number of parallel corners.

```sh
python3 sim/active-regulation/screen.py smoke
python3 sim/active-regulation/screen.py pvt
python3 sim/active-regulation/screen.py controls
python3 sim/active-regulation/screen.py isolation
python3 sim/active-regulation/impedance.py
python3 sim/active-regulation/host_pulses.py --jobs 3 --log-dir /tmp/pump-host-pulses
uv run --no-project --with 'klayout==0.30.14' python sim/active-regulation/coupon.py /tmp/active-reg-coupon.gds
uv run --no-project --python 3.12 --with 'klayout-tools==0.9.2' --with 'klayout==0.30.14' python sim/active-regulation/check_coupon.py /tmp/active-reg-coupon.gds
```

Place native KLayout 0.30.14 on PATH for the DRC command. The coupon generator requires a fresh output path and disables GDS timestamps.

The commands above run a suite as a local grid and are for a replay on a dedicated machine. For the shared-worker re-run, the batch runner renders every deck of the seven suites as one `klt sim` deck list and collects the fleet's logs into the superseding records:

```sh
python3 sim/active-regulation/batch.py render /tmp/pump-active
klt sim /tmp/pump-active/request.json --backend batch --wait-for-capacity 600 --max-units-per-job 4 \
    -o /tmp/pump-active/run --report-out /tmp/pump-active/run/report.json
python3 sim/active-regulation/batch.py collect /tmp/pump-active/run
```

`render` verifies the local GF180D models against the pinned hashes and writes the decks with `$PDK_ROOT` includes for the fleet image; `collect` refuses any unit that did not pass and writes `records/reverse-pnp/`.

## Enabling the pump with a discharged output

The three measured cases start with stable VIN, EN low, and zero load. A 0.01 Ω test switch discharges the reservoir and opens when EN reaches half of VIN. A control run at each corner uses the circuit's own disabled operating point. The bandgap already measures 1.208–1.234 V before EN in these runs. This setup characterizes enabling the pump with its input supply present. [Six transistor-level results](records/cold-start.json) The record was regenerated on 2026-11-29 by the runner that adds the release window and the terminal screen; its fifteen earlier fields agree with the superseded record at `f24d315` to within 0.2 mV and 9 ps.

| MOS / MIM, temperature, VIN | Last entry into 4.5–5.5 V after EN | In band at zero load until the step | Output on the subsequent 10 mA flat top | Peak in the first microsecond after the release |
|---|---:|---:|---:|---:|
| Typical / typical, 25 °C, 3.30 V | 0.12164 µs | 20.877 µs | 4.86725–5.01574 V | 5.14378 V |
| SS / fast, 125 °C, 2.97 V | 0.13690 µs | 20.862 µs | 4.62248–5.10376 V | 5.39180 V |
| SS / slow, 25 °C, 2.97 V | 0.18607 µs | 20.813 µs | 4.88639–5.06891 V | 5.50468 V |

Each row uses the discharge fixture. The runner records EN, VIN, VOUT, the reference, both clocks and fixture current, with a maximum 0.2 ns timestep. It interpolates the last out-of-band crossing before load application, measures the remaining continuous hold, and measures the following 1 µs pulse with a 1 ns rising edge, then the maximum VOUT over the first microsecond after the flat top, the same release window as the host pulses. Every run also retains the greatest excursion of each of the 108 terminal pairs over its complete 24 µs, as the PVT deck does, so neither 1 ns-edge bench is exempt from the six-pair screen. The transistor schematic has no PGOOD output to grade. Qualification across the other corners and the PGOOD implementation remain open.

The 1 ns release peaks at **5.50468 V** at SS/slow, 25 °C and 2.97 V, 4.7 mV above the 5.5 V ceiling of proposed S2/S8, where the 100 ns release of the PVT deck reached 5.44194 V. The unforced controls peak within 0.13 mV of their discharged twins (5.14382, 5.39168 and 5.50471 V), so the edge, not the start-up path, sets the peak. This is a measured miss against the proposed ceiling at one corner; the remaining discharged corners are not measured. Across the six runs the largest thin-oxide terminal pair is 3.30010 V, the largest thick-oxide pair 5.66451 V, the most forward-biased junction 0.89585 V and the largest PNP base-emitter 0.73054 V, all inside the PVT envelope, and the reservoir MIM follows the output to 5.50471 V.

Run `python3 sim/active-regulation/cold_start.py --output /tmp/cold-start.json` for these six cases. Add `--full` to measure all 135 discharged corners and the same three unforced controls. The optional `--work DIR` retains the SPICE inputs and individual waveforms for replay. The runner verifies the GF180 models and ngspice 46.

## All 135 MOS, MIM, temperature and supply combinations

The original 65 cases and 70 additional 24 µs transients cover five MOS corners × three MIM density corners × three temperatures × three supply voltages. Resistor and bipolar corners continue to track the MOS corner according to the original bench. The committed netlist, models, transistor probes and 0.2 ns maximum step apply to both sets. Run the additional cases with `python3 sim/active-regulation/screen.py mim-cross --jobs 4`. [Original 65 results](records/pvt.json) · [Additional 70 results](records/mim-cross.json)

At 10 mA the combined loaded range is 4.62248–5.10574 V. The lowest value occurs at SS MOS, fast MIM, 125 °C and 2.97 V. The highest release is 5.44194 V at **25 °C and 2.97 V** with SS MOS/MIM. The no-load qualification therefore needs the lower input and the intermediate temperature as well. The separate adverse resistor and BJT control still gives 4.61299 V.

Across these 135 baseline traces thin-device |GD| reaches 3.61669 V, |DS| reaches 3.63013 V and |DB| reaches 3.64875 V. Against the same 3.3 V thin-device nameplate comparison used above, 90 of 135 traces have at least one terminal pair above 3.3 V. Of those, 45 also exceed 3.63 V. Thick-device |GB| and |DB| reach 5.75772 V against the 6.0 V nameplate. Voltage, gate stress, junction current, EN cold-start and statistical variation remain distinct requirements. These are deterministic schematic transients.

## EN-low standby and recovery (#144)

`standby.py` measures the candidate with a proposed EN-low bias cut applied on top of the
committed parents by exact-line replacement, so `regulators.spice`, `candidate.spice` and every
earlier record keep their hashes. The cut switches the bandgap and both error-amplifier
sources behind a 3.3 V PMOS header whose bodies stay on VIN, pulls the pass gate to VIN
behind a series switch, and sequences both EN edges through an RC on the inverted EN; the
edit list is the record's `en_gate` block and [`spec/0002`](../../spec/0002-en-low-standby.md)
§2 states what each part is for. [135 results and 5 halved-step sentinels](records/standby.json)

One deck is one corner at zero load: EN low at power-up, high at 1 µs, low at 11 µs, high at
41 µs, to 51 µs, 0.2 ns maximum step, every terminal pair screened over the whole transient
against the S6 bounds, the disable and both recoveries included. With EN low the settled
input current is **0.35–324 nA** over the 135 corners (nominal **0.556 nA**; the largest
values are the 125 °C corners), after a disable **7.1–314 nA**, and every corner sits under
1 µA in both states. The cut removes the **726 µA** of bias the parent drew at enabled idle
(bandgap 303 µA, driver error amplifier 182 µA, shunt error amplifier 241 µA at nominal) and
leaves the rest: nominal enabled idle is **43.159 mA** against the committed 43.150 mA, with
a 3.6 mV header drop. Recovery into the 4.5–5.5 V band takes **3.96 µs** at nominal and at
most **9.40 µs** (SS/slow, −40 °C, 2.97 V) against the 10 µs of S4, for both the discharged
restart and the restart from the EN-low reservoir; VOUT peaks at **5.396 V** at most over the
whole transient. The output is discharged, not retained, with EN low: the shunt divider and
the flying banks take it from 5.01 V to 0.61–1.27 V in 30 µs.

**Gated-rail excursions (#155).** [`standby-measured.json`](records/standby-measured.json) re-runs the
unchanged cut with whole-transient minima and maxima: `v(vbg)` undershoots ground by
**67.1 mV** on the enable edges (which is the `xhdr.xt` peak of 3.697 V) and the shunt
amplifier output by **149.7 mV** on the disable edge (the `3.779650 V` above).
[`standby-clamped.json`](records/standby-clamped.json) tries clamps and a `6 V` series switch: S4, S8 and the
2 µA standby hold in all 135 corners (slowest recovery **9.69 µs**), the `xsw` exceedance is gone and `xhdr`
falls to 46 µV over, but S6 is still failed:
the bandgap's `xref.xp1.xt` reaches **4.078 V**. Not adopted;
[`spec/0002`](../../spec/0002-en-low-standby.md) §9 has the table.

The candidate still fails S6. Forward body-junction bias on the pump, NAND and ring 6 V
PMOS reaches 0.950 V (`xp1.xm`, all 135 corners), a class this screen surfaces beyond the
ones 0001's pinned S6 row lists; 3.3 V devices reach 3.78 V at the 3.63 V input
(`xsh.xerr.xp2.xt`), up from 0001's 3.64875 V class maximum. The cut's own devices reach
3.697 V at that input (`xhdr.xt`), 67 mV over the bound. All 135 corners carry at least one
exceedance outside 0001's four signatures. The 2.97 V
enabled idle readings are taken before the driver rail has settled at dropout and are lower
bounds. Reproduce on the batch fleet:

    python3 sim/active-regulation/standby.py render /tmp/pump-standby
    klt sim /tmp/pump-standby/request.json --backend batch --wait-for-capacity 600 \
        --max-units-per-job 4 -o /tmp/pump-standby/run --report-out /tmp/pump-standby/run/report.json
    python3 sim/active-regulation/standby.py collect /tmp/pump-standby/run

A `batch_no_capacity` refusal is retried for the units that did not place: `render DIR
--skip-run RUN`, then `collect` with every run directory. `area` prints the area the cut adds
by the demo-size model; `probe --vin 3.3` runs one corner locally.

### The cut as an opt-in generator (#152)

`design/generate_netlist_en_low_cut.py --output PATH` emits the same cut on the design of
record. It is opt-in: `design/generate_netlist.py`, `design/charge_pump.spice` and the records bound to it do not
carry the cut. `standby_generated.py` runs this stimulus on its netlist, and
`sim/tests/test_en_low_cut.py` compares the option with the `standby.py` overlay.

**The cut fails its qualification and is not adopted.** The earlier single-corner probes
were confirmed by [`entry-hold.json`](records/entry-hold.json), the 20-row fleet record below:
the option fails `s4_entry_and_hold` at all five sentinels on both timelines and adds S6
exceedance classes, so neither adoption condition of the issue holds. The design of record is
unchanged; the limits and windows are `compare.py`'s.

#### Where the delay goes

[`entry_hold.py`](entry_hold.py) builds `compare.py`'s `cross_coupled` decks at the five
sentinels on both timelines. For the cut it also measures the minimum and maximum
before the load and over the whole run on eight nodes already saved by the stress screen.
These are the inverted EN after its RC, the delayed ring enable, the gated rail, the
reference, the driver rail, the pass gate, the driver amplifier's output and the shunt gate. `compare.derive`
scores every row, so the limits and windows are `compare.py`'s, and the summary lists the
exceedance classes the option adds to the committed rows. One deck runs locally as a probe
(`probe --circuit cut --sentinel nominal --timeline short`). The set is one batch-fleet request
per circuit:

    python3 sim/active-regulation/entry_hold.py render DIR --circuit cut
    klt sim DIR/request.json --backend batch --wait-for-capacity 600 --max-units-per-job 4 \
        -o DIR/run --report-out DIR/run/report.json
    python3 sim/active-regulation/entry_hold.py collect DIR/run OTHER/run

A `batch_no_capacity` refusal leaves the unlaunched shards `submitted, not launched` and the
units that did run in `DIR/run`. Keep that directory, copy it aside, and retry the same
request with `--resume` from the same `-o`: finished shards are harvested, only the units
without a passing `unit.json` are submitted again, and the reused ones are reported
`resumed`:

    cp -a DIR/run KEEP/run-1
    klt sim DIR/request.json --backend batch --wait-for-capacity 600 --max-units-per-job 4 \
        --resume -o DIR/run --report-out DIR/run/report.json

Repeat, copying each finished run aside, and pass every copy that holds a unit which ran on
the fleet in that copy to `collect`.

`collect` requires all 20 passing units across the supplied batch reports. Include the
original batch reports and their output directories for any cached units. From each retry
the collector takes only units that ran on the fleet during that retry. It stores their
`fleet_job_id` from the matching shard's `unit_ids` or the unsharded report's job ID, and
`fleet_run` is the one-based index into `runs`. Each run's `unit_jobs` preserves the
fresh passing units and their jobs from that report. Replay checks each row against
that mapping, including when two jobs in one retry both passed. For each selected
unit, the collector checks the reported deck hash, staged deck bytes and staged
`charge_pump.spice` against the expected circuit. It reads both output streams from that
unit's directory and records the contributing fleet job IDs and the hash of each raw log.
After validation it publishes the logs under `records/entry-hold-logs/`
and the first manifest at `records/entry-hold.json`. A differing collection adds
`entry-hold-2.json`, then `entry-hold-3.json`, with a link to the record it supersedes.
Each row names its log. Earlier manifests and logs remain available.

**The record** ([`entry-hold.json`](records/entry-hold.json), collected 2026-12-26) holds
the 20 rows: ngspice 47 on `m6i.4xlarge`, 0.2 ns step, 10 mA load, every row with its deck
hash, its circuit's netlist hash and the hash of its raw log. It lists the job IDs for the
six contributing runs. This schema 2 archive supports electrical replay. Qualification
still needs a superseding record with the row-to-job links from the original reports
and staged outputs or a fresh 20-unit fleet collection.
The fleet refused most shards for `batch_no_capacity` (`shared_vcpu_budget`). Retrying with
`klt sim --resume` from the same output directory reused completed outputs.

| Timeline | Circuit | `s4_entry_and_hold` | `s2_loaded_band` | Band entry after EN | `idle_min` | `hold_min` under 10 mA | `all_max` |
| --- | --- | ---: | ---: | --- | ---: | ---: | ---: |
| short (load at 2 µs, stop 4 µs) | committed | 5 of 5 | 5 of 5 | 0.09–0.19 µs | 4.80–5.06 V | 4.62–4.83 V | 4.87–5.10 V |
| short (load at 2 µs, stop 4 µs) | with cut | **0 of 5** | **0 of 5** | none at `nominal`, `low_line`, `release`; 2.75 µs at `high_cold`, 3.20 µs at `high_hot` | −17.5 to +0.9 µV | −0.80 to −0.64 V | 0 to 5.17 V |
| full (load at 10 µs, stop 24 µs) | committed | 5 of 5 | 5 of 5 | 0.09–0.19 µs | 4.80–5.06 V | 4.62–4.83 V | 4.92–5.36 V |
| full (load at 10 µs, stop 24 µs) | with cut | **0 of 5** | 4 of 5 (`low_line` fails) | 2.42–7.65 µs, below | −11.8 µV to 0.3839 V | 4.46–4.82 V | 5.04–5.45 V |

With the cut, crossing times in µs after EN reaches half VIN. The bias, driver rail, band
entry, PGOOD and voltage columns are from the full timeline. The short `release` row reaches
the 4 µs stop before `en_d` crosses half VIN.

| Sentinel | Short ring release (`en_d`) | Full ring release (`en_d`) | `vbg` at 2.5 V | `ref` at 1 V | `vr` at 1 V | Band entry | PGOOD rise | `vbg` minimum | `hold_min` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `nominal` | 3.08 | 3.08 | 0.93 | 0.91 | 3.14 | 3.97 | 4.03 | −39.3 mV | 4.8160 V |
| `low_line` | 3.17 | 3.17 | 1.09 | 1.05 | 3.73 | 5.00 | 5.14 | −26.9 mV | 4.4613 V |
| `release` | none | 4.04 | 1.64 | 1.57 | 6.03 | 7.65 | 7.79 | −48.8 mV | 4.5873 V |
| `high_cold` | 2.39 | 2.39 | 0.62 | 0.59 | 2.00 | 2.42 | 2.45 | −43.6 mV | 4.7161 V |
| `high_hot` | 2.68 | 2.68 | 0.56 | 0.57 | 1.84 | 2.80 | 2.85 | +45.5 mV | 4.7889 V |

- **S4 fails on every candidate row.** Every measured ring release occurs after the idle
  window opens at 1 µs (short) or 2 µs (full) in simulation time. In the seven rows that
  enter the band, entry follows ring release by 0.03–3.61 µs. The largest cut `idle_min`
  is 0.383899 V at full `high_hot`. The committed circuit enters the band within 0.19 µs
  and has `idle_min` of 4.80–5.06 V.
- **S2 fails on every short candidate row and at full `low_line`.** On the short timeline,
  VOUT is below 4.5 V at the 2 µs load step for all five sentinels, including 0.383807 V at
  `high_hot`, and dips to −0.804528 V under load at `release`. At short `nominal` and
  `low_line`, the ring releases before the 4 µs stop but VOUT never enters the band. Short
  `release` reaches neither crossing. On the full timeline `low_line` has `hold_min` of
  4.46131 V. The four passing full rows have `hold_min` of 4.58734–4.81603 V, with the
  lowest at `release`.
- **S8 holds.** No row rises through 5.5 V, `s8_release` passes on all ten full rows, and
  the cut's largest VOUT is 5.4463 V at `release` against the committed 5.3629 V. The cut's
  entry overshoot (`idle_max`, 5.04–5.25 V) is above the committed 4.83–5.09 V.
- **PGOOD stays low until the band** in every row. In the seven cut rows with a PGOOD
  rise it follows band entry by 0.029–0.143 µs. PGOOD stays low at short `nominal`,
  `low_line` and `release`.
- **S6 fails at every sentinel.** The committed circuit exceeds the 0.30 V forward
  body-junction limit (`db_forward`) on four 6 V pump devices (`xn1.xm`, `xn2.xm`,
  `xp1.xm` and `xp2.xm`) and, except at `high_cold`, `xosc.xring2.xp.xm`. The table counts
  classes shared with the cut at the same sentinel and timeline by device, model and
  terminal metric.

| Sentinel | Committed short | Shared with cut, short | Committed full | Shared with cut, full |
| --- | ---: | ---: | ---: | ---: |
| `nominal` | 5 | 4 | 5 | 3 |
| `low_line` | 5 | 2 | 5 | 3 |
| `release` | 5 | 2 | 5 | 3 |
| `high_cold` | 4 | 4 | 4 | 4 |
| `high_hot` | 5 | 5 | 5 | 4 |

Compared with those matched baseline rows, the cut adds **34 classes** on the short
timeline and **31** on the full one (`summary.s6_added_by_cut`). Of these, 13 short and
15 full classes are on devices added by the cut.

| Group | Terminal pairs | Peak against the 3.63 V bound | Corners |
| --- | --- | ---: | --- |
| The EN inverter and the ring delay on the raw input (`xinvn.xn`, `xendel.xn`, `xendel.xp`, `inv3`) | `ds`, `db`, `gb`, `gd`, `gs` | 3.6300–3.6386 V | `high_cold`, `high_hot` |
| The header and the series switch (`xhdr.xt`, `xsw.xt`) | `ds`, `db`, `sb`, `gs` | 3.6300–3.6736 V | `high_cold`, `high_hot` |
| Gated bias devices (`xref.xp1–3`, `xref.xctl`, `xref.xpd`, `xdrv.xerr`) and the driver pass device with its changed gate drive (`xdrv.xpass`) | `sb`, `gb`, `gd`, `db`, `ds` | 3.6300–3.6777 V | `high_cold`, `high_hot` |
| Forward body junction on the starting shunt clamp and oscillator (`xsh.xclamp.xt`, `xosc.xcompout`, `xosc.xtrueout`, `xosc.xring2.xp`; short timeline only) | `db_forward` | 0.3224–0.8045 V against 0.30 V | all five for `xsh.xclamp.xt` |

The 29 short and 31 full new 3.3 V terminal classes occur at the 3.63 V input corners.
The added `inv3` cells run from raw VIN. The gated bias devices draw from `vbg` with their
bodies still on VIN. The source and body of `xdrv.xpass` are on VIN in both circuits. The
cut changes its gate drive through `xsw` and `xpup`. On the short timeline some shared
forward-junction peaks rise under the load on the
starting output: `xn1.xm` 0.7353 → 0.8583 V at `nominal`, 0.7373 → 0.9365 V at `high_cold`
and 0.7209 → 0.7443 V at `high_hot`, `xn2.xm` 0.9757 → 0.9806 V at `high_cold` and
0.7550 → 0.7606 V at `high_hot`, `xp2.xm` 0.6687 → 0.6856 V at `high_hot`; no inherited
peak rises on the full timeline. The acceptance condition of zero new or worsened
exceedances attributable to the cut therefore fails on both timelines.

**Finding.** The opt-in cut as generated does not qualify for adoption: `s4_entry_and_hold`
passes on 0 of 10 candidate rows against 10 of 10 baseline rows, and the cut adds 34 and 31
S6 classes on the two timelines. The cause is the sequencing: the 470 kΩ RC holds the ring
2.39–4.04 µs after EN where `compare.py`'s windows need the band within 0.9 µs (short) and
1.9 µs (full) of EN, and the 3.3 V devices it places on the raw input exceed their rating at
3.63 V. A disable and re-enable screen of the generated netlist (`standby_generated.py`'s
grid) and the adoption steps behind it are not reached.

[`sequencing_core.py`](sequencing_core.py) isolates the EN inverter, RC, charge diode,
delayed enable, header, bleed and bandgap with its OTA. An 18.1 kΩ resistor on `vbg`
models the driver error amplifier's nominal 182 µA at 3.3 V. The shunt amplifier draws
from `vr` in the full design. The reduced probe keeps its deck and `ngspice.log` and reports
per-device exceedances against the same S6 bounds as the full-design bench over the
whole transient.
At `nominal` (typical models, 25 °C, 3.3 V, 0.2 ns step) the following probes vary
only the sequencing resistor. The last column uses `--rc 0.01` as a near-bypass.

| Reduced-core measurement | 470 kΩ (as generated) | 100 kΩ | 47 kΩ | 0.01 square |
| --- | ---: | ---: | ---: | ---: |
| EN to first `vbg` rise through 0.5 V | 0.737 µs | 0.164 µs | 0.081 µs | 0.003 µs |
| EN to first `ref` rise through 1.15 V | 0.987 µs | 0.231 µs | 0.118 µs | 0.015 µs |
| EN to ring enable `en_d` at half VIN | 3.074 µs | 0.656 µs | 0.310 µs | 0.005 µs |
| Minimum `vbg` | −2.06 mV | −9.64 mV | −19.92 mV | −132.85 mV |

- **The RC holds the ring.** The generated 470 kΩ resistor and two MIM units (6.4 pF)
  give a nominal RC of 3.0 µs. The delayed-enable inverter releases the ring at about
  `1.02 RC` in the nominal probe.
- **The reference overshoots.** With the generated RC, `ref` first crosses 1.15 V at
  0.987 µs after EN, peaks at 2.406 V and averages 1.208 V over the final 0.5 µs of
  the 12 µs run. The crossing precedes ring release by 2.09 µs. Reference settling time
  remains unmeasured.
- **PGOOD rises 0.953 µs after ring release in the full design.** In the nominal
  `entry_hold.py` full-timeline probe with the cut, the ring releases 3.081 µs after
  EN reaches half VIN. The driver rail reaches 1 V at 3.143 µs, band entry follows at
  3.966 µs and PGOOD rises at 4.033 µs. All four events precede the 10 mA load step at
  simulation time 10 µs. The pass gate ranges from 1.969 to 3.344 V between EN and the
  load. The series switch connects that gate to the driver amplifier. Its individual
  contribution to the delay remains unmeasured.
- **Rail undershoot increases as the RC decreases.** In the same resistor order,
  `low_line` (slow MOS, fast MIM, 125 °C, 2.97 V) releases the ring at 3.165, 0.675,
  0.319 and 0.006 µs. Its rail minima are −1.99, −9.02, −17.80 and −119.04 mV.
  At `release` (slow MOS and MIM, 25 °C, 2.97 V) the release times are 4.036, 0.860,
  0.406 and 0.006 µs, and the minima are −1.55, −7.02, −14.74 and −150.69 mV.
  At the reduced probe's cold corner (fast MOS, MIM, resistor and bipolar models,
  −40 °C, 3.63 V), the header `xhdr.xt` reaches 3.63267 V peak |Vds| at 470 squares
  and 3.65683 V at 47 squares. Both exceed the 3.63 V S6 limit. The full-design
  zero-load cold-corner record with the generated RC reached −67.1 mV on `vbg`
  and 3.6971 V across the header. [Spec 0002 §9](../../spec/0002-en-low-standby.md#mechanism-unchanged-cut-standby-measuredjson-zero-load)

`compare.py`'s short timeline needs the band within `0.9 µs` of EN and the full timeline
within `1.9 µs`. The record above shows the generated RC misses both at every sentinel by the
ring release alone, 2.39–4.04 µs after EN. A 47 kΩ RC would release the ring inside both
windows on the reduced core, and leave the pass-gate release to be measured on the full
design; it would also deepen the gated rail's undershoot, the `xhdr.xt` and source-body
mechanism of #155 and spec 0002 §9, and it would not remove the 3.3 V devices the cut places
on the raw input. The limits stay, and no RC is adopted: the option as generated is recorded
as failing, and a re-sequenced cut is a new candidate for its own record. The design of
record is unchanged.
