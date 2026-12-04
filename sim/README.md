# sim

Testbenches and PVT corner results (ngspice). `harness/` is the generic
sim-harness-core (see `harness/README.md`) plus `harness/pump_evidence.py`,
`harness/ngspice_screen.py`, the ngspice preflight, runner and parser the
two screen experiments share, and `harness/terminal_stress.py`, the one
hierarchical device-terminal inventory and terminal-pair screen behind the
active-regulation and topology-compare stress accounting.

## Bench index

| slug | what it measures | files |
|---|---|---|
| `device-stress/` | per-device Vds/Vgs/Vdb/Vsb/Vgb maxima over the full transient vs the rating, at full load | `testbench/` |
| `load/` | steady Vout and ripple into a resistive load (10 mA at 4.5 V) | `testbench/` |
| `load-step/` | Vout min and max during and after the 10 µs resistive load ramp, settled mean, and per-device terminal stress throughout startup, the ramp and settling | `testbench/` |
| `startup/` | enable-to-4.5 V time at full load | `testbench/` |
| `cap-model/` | flying-cap model extraction (MIM vs MOS cap); `records/` is append-only | `extract.py` |
| `hv-variant/` | the high-voltage variant (#147): load line 0.1-1 mA at the five sentinels, clamp negative control, PGOOD thresholds, EN-low standby, and the per-instance stress screen incl. PMOS wells; `compare.py figures` prints the record's key figures | `compare.py`, `records/` |

All four benches share one corner set: `mos_mimcap` (tt/ff/ss/fs/sf; `tt` maps
to the PDK's `typical` section) x (`mimcap_typical`/`mimcap_ss`/`mimcap_ff`) x
-40/25/125 C x 3.3 V +/-10 % = 135 points.

**The DUT is a parameter.** `benches/dut_reference.spice` is a bench bring-up
doubler, *not the design*, and does not meet the spec. `benches/generate.py`
assembles it with each stimulus into `<slug>/testbench/netlist.spice` and writes
`tb.json` (the harness forbids `.include` in a fragment); `python3
benches/generate.py --check` fails on drift. Swapping in the real topology (#1)
means editing `dut_reference.spice` and `DEVICES`.

Placeholders (flagged in `generate.py`; change a value when #1 ratifies): 6.0 V
device rating (**unconfirmed**; the PDK names these "6.0V" devices and carries no numeric rating, so the name-plate is used unpadded), ripple limit,
start-up time limit.

The 10 V asymmetric-drain devices (`nfet_10v0_asym` / `pfet_10v0_asym`) live in
the PDK's own model file `smbb000149.ngspice`, selected with `.lib ... <mos
section>` beside the `sm141064.ngspice` sections; their card is binned to
4-50 um of width per instance, and `design/generate_netlist.py` instantiates one PDK subcircuit per finger (`_ldmos_bank`) rather than scaling with `m=` because `smbb000149.ngspice` applies `m` only to the core MOSFET `m0` and not to its drift resistors or extrinsic capacitors. The PDK
carries no numeric rating for them either: `hv-variant/compare.py` scores the
10 V drain and 6 V gate figures as name-plates and reports them as unconfirmed.

The [clock and capacitor feasibility experiment](clock-cap-screen/README.md) measures an enabled transistor oscillator, flying-plate and reservoir stress, and a GF180D capacitor packing coupon against proposed S7/S8.

The topology comparison runs the Dickson candidates against the selected `design/charge_pump.spice` at five sentinel corners. The replay checks S4 dwell and reproduces the low-line loss of PGOOD during an in-band pulse. Against the proposed host limits, 0/5 first rising trips and 1/5 first falling trips fall in range, and 0/5 pairs reach 140 mV separation. The logs contain first crossings at one ramp rate. Waveform qualification still needs transition counts and convergence at halved ramp rates. [Proposed PGOOD allocation](../spec/0003-pgood.md) · [Comparison runner](topology-compare/compare.py) · [Regraded comparison](topology-compare/records/comparison-regraded.json) · [Topology selection](../design/topology-selection.md)

## Records

`records/` is the append-only home for suite-level measurement records (for
example `records/ngspice-sensitivity.md`), as distinct from
`cap-model/records/`, which is that bench's own evidence.

## Running

```
python3 -m harness.cli list
python3 benches/single_point.py device-stress      # ONE point, local debug probe
python3 -m unittest tests.test_benches
```

The full 135-point grid is a `klt sim` batch request (`--wait-for-capacity 600`),
not a local loop. The harness `run` fans out locally, so do not use it on a
shared worker for the whole grid.

## PDK finding

`sm141064.ngspice` selects the same `nfet_06v0_t` / `pfet_06v0_t` model *cards*
in every process section (tt/ff/ss/fs/sf), but each section first sets different
skew `.param`s that those cards consume (`nfet_06v0_vth0`, `_vsat`, `_xl`/`_xw`,
`_tox`, `_cgso`/`_cgdo`, `pfet_06v0_dvth0`, `_dxl`/`_dxw`/`_dtox`, ...). The 6 V
devices therefore **do** vary with the process corner. Measured on the bring-up
DUT (`load`, 25 C, 3.3 V, 10 mA-sized resistor): mean Vout 2.589 V (tt),
3.011 V (ff), 2.139 V (ss), a 0.87 V spread from the process corner alone.
The process corner is a first-order axis for this block; do not skip it or
dismiss a corner-driven failure.
