# Minimum demo-size shuttle variant of the charge pump

Status: proposed

Issue: #86. Classification: proposes changes to spec rows (S2 load, S3, S7),
so both the EE review and the market review apply (CLAUDE.md, Ratification).
This record restates nothing in `spec/0001-target-spec.md`; it supplies the
figures that record's S7 takes, per the operator rulings of 2026-11-29
(`r21-ws5`: the minimum demo size is the plan for the wafer.space attempt and
scaling up comes later; `r21-ws6`: the 0.50 mm² S7 acceptance on PR #6 is
withdrawn and S7 takes its number from this variant).

Every electrical figure below that is not a committed record is a
**first-order scaling or analytic estimate**. Nothing in this record ran a
simulator. [Producer](../sim/active-regulation/demo_variant.py) ·
[Committed report](../sim/active-regulation/records/demo-variant.json)

## Shuttle floor

The smallest standalone die wafer.space accepts is `slot_0p5x0p5`: a
1936 × 2531 µm die (4.900016 mm²) with a 1052 × 1647 µm core
(1.732644 mm²) and 56 fixed pad positions. The outline is derived, not quoted:
`check_size.py` sets `USER_PROJECT_WIDTH = 3880`, `USER_PROJECT_HEIGHT = 5070`,
`SEAL_RING_SIZE = 26` and `SAW_STREET_MINIMUM = 60`, so a 2 × 2 split gives
`(3932 − 60)/2 × (5122 − 60)/2` µm, which equals the `DIE_AREA` of the slot
file. The same four constants give `1x1` = 3932 × 5122 µm, `0p5x1` = 1936 × 5122 µm
and `1x0p5` = 3932 × 2531 µm.

| Constraint | Value | Read from |
|---|---|---|
| Slots accepted | `1x1`, `0p5x1`, `1x0p5`, `0p5x0p5` | `precheck.py:41-43` (`WS_SLOT` Literal) and `scripts/klayout/check_size.py:112-126` |
| User die and seal ring | 3880 × 5070 µm, 26 µm seal, 60 µm saw street | `check_size.py:8-16` |
| Database unit | 0.001 µm | `check_size.py:41` |
| Required layer | `GUARD_RING_MK (167,5)` | `check_size.py:79-84` |
| Forbidden layers (5LM stack) | `Via5 (82,0)`, `MetalTop (53,0)`, `ESD (24,0)`, `FuseWindow_D` / `POLYFUSE (96,0)` | `check_size.py:46-77` |
| `slot_0p5x0p5` die and core | `DIE_AREA [0, 0, 1936, 2531]`, `CORE_AREA [442, 442, 1494, 2089]` | `librelane/slots/slot_0p5x0p5.yaml:3-4` |
| Fixed frame | 56 pads: `clk`, `rst_n`, 38 `bidir`, 4 `inputs`, 4 `analog`, 3 `dvdd` + 3 `dvss`, 1 `vdd` + 1 `vss` | `slot_0p5x0p5.yaml:9-85` |
| Pad count and power pads fixed; signal pads retypable | "do not change the number of pads … do not change any of the power or ground pads … you can change the type of the signal pads" | template `README.md`, "Implementing Your Own Design" |
| Pad libraries | `gf180mcu_fd_io` (IO and core domains together) or `gf180mcu_ocd_io` (separate, `DVDD >= VDD`) | template `README.md`, "PAD - I/O Pad Libraries" |

Sources, pinned: `wafer-space/gf180mcu-precheck` @
`493be696a6573dc3ff0431f2c5eca061cdbe3733` (`precheck.py` sha256
`ffdc8da31a2ec69eee95d18190a044957d148d7ed217ab553726e0c2825cc4d8`,
`scripts/klayout/check_size.py` sha256
`c2c7e0ed1d946371aa34580b7a106036fef8b34ae2a0b2b3035abb5167002bdb`) and
`wafer-space/gf180mcu-project-template` @ `01a69b1d2581e11bb1fa3cdd433ccd70d85929be`
(`README.md` sha256 `f96eeee64b42501b10a4b236048f261e14ad93e66e0a88c330c8137b48dd8284`,
`librelane/slots/slot_0p5x0p5.yaml` sha256
`683e070cbd1137c4f3673aaa0eee92de97e749c71a5c51f42e56d0185c1a5a69`). The
constants are embedded in the producer, so CI never fetches them.

Pinned PDK facts (open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`,
variant `gf180mcuD`): every `gf180mcu_fd_io` signal, power and analog pad LEF
measures 75 × 350 µm (0.026250 mm²), `cor` is 355 × 355 µm, and
`fill10`/`fill5`/`fill1`/`fillnc` are 10/5/1/0.1 × 350 µm
(`libs.ref/gf180mcu_fd_io/lef/*.lef`). `guard_ring.rb` sets `GR.6` minimum PCOMP
width 16 µm, `GR.4` minimum metal width 12 µm and `GR.2` minimum `GUARD_RING_MK`
space to prime-die shapes 10 µm, which is the shuttle's 16 + 10 = 26 µm seal
ring. The committed capacitor coupon layers (`(41,0)`, `(46,0)`, `(75,0)`,
`(81,0)`, `(117,5)`, `(117,10)`) contain no `Via5` or `MetalTop`, so the
capacitors already meet the 5LM stack rule.

### Not readable from any public source

- Any standalone slot smaller than `0p5x0p5`: the precheck accepts exactly the
  four slots above.
- A shared multi-project sub-slot allocation rule: neither the template README
  nor the precheck defines how a die is split between projects.
- A custom bondpad pitch: every slot fixes pad positions, and the README says
  not to change the pad count or any power or ground pad.
- The `gf180mcu_ocd_io` pad-cell schematic: it is not in the pinned open_pdks
  install and no public repository with its cells was found, so its 5 V pad ESD
  structure is unverified. The ESD analysis below is done on the foundry
  `gf180mcu_fd_io__asig_5p0` CDL, which is in the PDK.
- A block-level guard-ring rule: `guard_ring.rb` is the seal-ring deck, so the
  block ring here reuses `GR.6` plus `GR.2` as its floor.

## The variant

The demo is the active-regulation candidate scaled by **k = 0.1**: a 1 mA load
instead of 10 mA, at the same clock. Scaling every power-path size by k — flying
and reservoir capacitance, pump-switch fingers, driver copies, pass-device and
shunt copies — leaves every node voltage unchanged to first order, because
`R_SSL = 1/(f_sw C_fly)`, the switch resistance and the delivered current all
scale together. The bandgap, oscillator, error amplifiers and their timing and
compensation MIMs do not scale. The load is a first-order choice, not a ratified
number: it is one decade down, and the 1 ns-edge host-pulse benches scale with it.

| Quantity | 10 mA baseline (committed) | Demo (k = 0.1) | Kind |
|---|---|---|---|
| Flying units (two banks) | 112 | 12 | rule: `ceil(112 k)` |
| Reservoir units | 109 | 11 | rule: `ceil(109 k)` |
| Clock-rail bypass units | 16 | 2 | rule: `ceil(16 k)` |
| Timing, bandgap, bypass-cross, shunt compensation | 3 + 3 + 1 + 2 = 9 | 9 | unchanged |
| Total MIM units | 246 | 34 MIM units | netlist parse |
| Drawn plates | 0.386868 mm² | 0.047668 mm² | PDK PCell sizes |
| Capacitor coupon | 804.4 × 550.0 µm = 0.442420 mm² | 253.2 × 253.2 µm = 0.064110 mm² | measured GDS / PCell-pitch estimate |
| Active devices (MOS, resistors, PNPs) | 35,529.8 µm² | 9,856.0 µm² | first-order |
| Active block at 35 % utilization | 0.101514 mm² | 0.028160 mm² | first-order |
| Core outline with 26 µm block ring | 856.4 × 930.6 µm = 0.796976 mm² | **305.2 × 483.0 µm = 0.147415 mm²** | first-order |

The committed coupon is measured: the producer reads the GDS bounding box
itself. The demo coupon is the same method — units on the 42.4 µm pitch of the
committed array, 41.2 µm PCell outline, near-square 6 × 6 packing — applied to
34 units, so it is a PCell-pitch estimate rather than a measurement. The active
allowance is first-order throughout: finger pitch 3.0 µm (0.28 µm), 4.3 µm
(0.7 µm), 4.6 µm (1.0 µm) and 5.6 µm (2.0 µm) per device, 1.5× serpentine factor
plus 30 µm² per resistor, 400 µm² per vertical PNP, and a 35 % placement
utilization. The same model gives the baseline coupon plus active allowance as
0.543934 mm² before any ring or placement overhead, above the withdrawn
0.50 mm². That exceedance comes from this record's own overhead model (the
PCell-pitch coupon, 0.0888 mm² above plate area, plus the active allowance). The
EE review on PR #6 found S7 `insufficient-evidence` for the stated 15 mA
extension only: its 10 mA arithmetic left 0.14328 mm² of headroom inside
0.50 mm² and did not find the 10 mA baseline over it.

The demo core occupies 8.5 % of the `slot_0p5x0p5` core. The slot is not the
constraint: the fixed frame alone (56 pads at 75 × 350 µm, 1.470000 mm², plus
four corners, 0.504100 mm²) is thirteen times the pump. A standalone slot would
be mostly empty, so the minimum demo is better placed as a sub-slot inside a
shared die — whose rule is not public (above).

### Pad budget

| Pad | Class | Placement in the fixed frame | Purpose |
|---|---|---|---|
| `VIN` | supply | `vdd` (fixed power pad) | 3.3 V input, S1 |
| `VSS` | supply | `vss` (fixed power pad) | ground |
| `EN` | input | `inputs` / `bidir` position | 3.3 V logic enable |
| `LOAD_EN` | input | `inputs` / `bidir` position | on-die switched 1 mA load, for the pulsed-load test |
| `VOUT_SENSE` | analog | `analog` position | VOUT through an on-die divider, pad voltage ≤ VDD |

That is 5 active pads, 3 of them dedicated to this block (VIN and VSS are
shared). Under `gf180mcu_fd_io`, DVDD = VDD = VIN and DVSS = VSS, so the frame's
`dvdd`/`dvss` pads need no separate supply. A PGOOD comparator is not in the
minimum: status is the divided VOUT.

## On-die versus off-die capacitors

Four placements, each at the demo scale and, for reference, at 10 mA. The
off-die reservoir option keeps half of the scaled reservoir (6 of 11 units) on
die as the high-frequency decoupler. Areas are mm²; pads are counted at
75 × 350 µm each. Marginal pad area is zero in the fixed 56-pad frame (positions
are retyped, not added) and 0.026250 mm² per dedicated pad in a shared sub-slot.

| Option | Core outline (demo) | Core area | MIM units | Pads (dedicated) | Pad area | Core area at 10 mA (reference) |
|---|---|---|---|---|---|---|
| 1. All on-die | 305.2 × 483.0 µm | 0.147415 mm² | 34 | 5 (3) | 0.131250 mm² | 0.796976 mm² (measured coupon) |
| 2. Off-die reservoir | 305.2 × 440.6 µm | 0.134474 mm² | 29 | 7 (5) | 0.183750 mm² | 0.627009 mm² |
| 3. Off-die flying | 262.8 × 440.6 µm | 0.115792 mm² | 22 | 9 (7) | 0.236250 mm² | 0.497043 mm² |
| 4. Both off-die | 262.8 × 398.2 µm | 0.104649 mm² | 17 | 11 (9) | 0.288750 mm² | 0.329062 mm² |

Option 2 adds `VOUT` plus a low-inductance return next to it (a frame `dvss`
position). Option 3 adds two pads per flying bank, the boosted plate and the
clock plate, because both terminals of an external flying capacitor leave the
die; a single-phase pump would need two instead of four.

### The 5 V ESD constraint on every off-die node

`gf180mcu_fd_io__asig_5p0` carries `D3 ASIG5V DVDD diode_pd2nw_06v0` (anode on
the pad, cathode on DVDD) and `D2 DVSS ASIG5V diode_nd2ps_06v0`
(`libs.ref/gf180mcu_fd_io/cdl/gf180mcu_fd_io.cdl`). The foundry library ties
DVDD to VDD, so with DVDD at 3.3 V:

| Node | Recorded range to ground | Effect of D3 / D2 |
|---|---|---|
| `VOUT` (option 2) | 0 to 5.50468 V (1 ns release, `cold-start.json`) | D3 forward-biased into the 3.3 V rail |
| `CA_TOP`, `CB_TOP` (option 3) | −0.958 to 5.893 V, −0.991 to 5.945 V (`terminal-stress.json`, 135-case grid) | D3 clamps the boosted plate near 3.9 V, so the doubler cannot boost; D2 clamps the −0.96 V undershoot |
| `CA_CLK`, `CB_CLK` (option 3) | −0.020 to 2.952 V, −0.093 to 3.082 V | inside the 3.3 V domain; both diodes stay reverse-biased |

Resolution: option 1 brings no node above VDD off the die, which is why VOUT is
observed through a divider and the load is switched on-die. Options 2 to 4 need
the `gf180mcu_ocd_io` ring with DVDD ≥ 5.5 V supplied from the board, a test
condition rather than a pad. The flying-cap top plates still peak at 5.945 V,
above a 5.5 V ring domain, so **no pad resolution exists for the boosted plates
on either library**.

### Effect on the rows (first-order)

Anchors read from the committed records: 122.83 MHz minimum loaded clock,
4.62248 V loaded floor (ss/ff/ss/ss/125 °C/2.97 V), 40.19 mV hold swing,
27.021 mA no-load shunt current, 0.12164–0.18607 µs EN entry and 5.50468 V 1 ns
release peak. The ripple model is `I/(2 f_sw C_eff)` plus the delivery-edge
spike `I_peak |Z_C ∥ 2π f_edge ESL|`, with `C_eff = C_on + 1/(ω² ESL)` for an
off-die reservoir; their sum is scaled by the ratio that reproduces the
recorded 40.19 mV at the baseline. Assumed: 3 nH and 0.1 Ω per bond path,
0.3 ns delivery edge, 2× peak current, 1 nF external reservoir. The external
flying capacitor is **not** given a discrete value: options 3 and 4 evaluate
`R_SSL` and the capacitive ripple with the on-die-equivalent capacitance of the
removed flying bank (`assumptions.ext_cfly_pf` = 34.4 pF at the demo scale,
12 scaled units), so the "unchanged" S2/S5 entries for option 3 are that
assumption, not a modelled result. A real discrete flying capacitor would be
larger, cut `R_SSL` and the capacitive ripple, and so this biases the comparison
**against** the off-die option. The recommendation does not depend on it: the
5.945 V boosted-plate blocker and 0.105000 mm² of pads against 0.031623 mm² of
core hold for any external capacitance.

| Row | 1. All on-die | 2. Off-die reservoir | 3. Off-die flying | 4. Both off-die |
|---|---|---|---|---|
| S2 loaded floor (VIN 2.97 V, 1 mA) | 4.63939 V (139.39 mV above 4.5 V) | 4.63939 V | 4.63456 V (134.56 mV): flying path adds 4.831 Ω | 4.63456 V |
| S2 at 10 mA, reference | 4.62248 V | 4.62248 V | 4.57417 V: the same 4.831 Ω costs 48 mV of the 122 mV margin | 4.57417 V |
| S4 EN to 4.5 V | 0.1221–0.18653 µs | 1.70581–1.77024 µs for 1017.194 pF; 6.139 nF is the most that still meets 10 µs | unchanged | as option 2 |
| S5 ripple | 39.82 mV (37.09 + 2.73) | 5.52 mV (2.03 + 3.49): the capacitive term falls, the edge spike rises | unchanged | as option 2 |
| S8 1 ns release peak | 5.50024 V, still 0.24 mV over | 5.03114 V (first-order; the loop is compensated for the on-die reservoir) | 5.50024 V | 5.03114 V |

Reading, at the demo scale: an external reservoir costs S4 margin (1.7 µs
instead of 0.19 µs, still inside 10 µs), improves S5 and S8 on paper, and
costs a pad cell larger than the five on-die units it removes (0.026250 mm²
against 0.008989 mm² of at-pitch plate area, 0.012941 mm² of core) plus the
DVDD ≥ 5.5 V ring. External flying capacitors save 0.031623 mm² of core
(0.021573 mm² of that is at-pitch plate area) and cost 0.105000 mm² of pads, lower the floor, and
cannot be brought off the foundry 3.3 V ring at all. The S8 release peak on
option 1 is the recorded miss carried over, 4.68 mV at 10 mA and 0.24 mV at 1 mA
after unit rounding; it needs the shunt re-centering already open on PR #6.

### Recommendation

**All on-die (option 1) for the wafer.space attempt.** The operator's note that
an external capacitor may be preferred is evaluated here and does not hold at
this scale: the on-die capacitors are 44 % of the demo core, one pad cell
(0.026250 mm²) exceeds any bank it would replace, and every off-die 5 V node
needs a ring domain the foundry library cannot provide. The trade flips at
10 mA, where the 109-unit reservoir is 0.196 mm² at pitch against one pad, so
the scale-up record should evaluate an off-die reservoir first.

## Proposed S7 restatement and companion rows

The minimum demo variant is **the new target for the wafer.space attempt**,
replacing the 10 mA / 0.50 mm² full-size target; scaling up comes later. PR #6's
0.50 mm² S7 acceptance is withdrawn (`r21-ws6`). For the formal spec record
(`spec/0001-target-spec.md`, #1) this record proposes:

| Row | Proposed | Basis |
|---|---|---|
| S7 core area | **≤ 0.20 mm²**, footprint including all on-die capacitors and the block guard ring, excluding the pad ring and seal ring | first-order 0.147415 mm² outline × 1.25 margin, rounded up to 0.05 mm²; to be replaced by the measured routed core per the README area rule |
| S3 load current | ≥ 1 mA, continuous for ≥ 10 µs | k = 0.1 of the inherited row; 10 mA moves to the scale-up record |
| S2 output window | 4.5–5.5 V at 1 mA | window unchanged; first-order floor 4.63939 V |
| S4 enable time | ≤ 10 µs unchanged | first-order 0.1221–0.18653 µs |
| S5 ripple | ≤ 100 mV p-p unchanged | first-order 39.82 mV |
| S8 no-load output | ≤ 5.5 V unchanged | the recorded 5.50468 V release peak is inherited and still open |

No ratified spec row is relaxed: no row is ratified on `main`, and S7 changes
only through this proposed record and the ratification flow in #1.

## Scope delta

The minimum demonstrates a 3.3 V to about 5.0 V closed-loop regulated step-up
with bandgap-referenced shunt regulation, unloaded limiting at ≤ 5.5 V, EN
startup from a discharged reservoir, and pulsed-load response from an on-die
switched load at 1 mA host-style pulses. Operation within the 3.3 V / 6.0 V
device ratings (S6) is a goal, not a result: the candidate fails S6 as recorded
on PR #6 (forward drain-body bias on the pump NMOS, thin-oxide drain stress at
3.63 V input), and RC scaling preserves every terminal voltage, so the demo
inherits both findings.

Cut or deferred relative to the 10 mA target: the on-die 10 mA MIM bank and its
0.442420 mm² coupon, the optional `CLK_EXT` and `TRIM[1:0]` pins, the stretch
programmable output and the ≥ 20 mA stretch, full on-die scaling, a routed core
with DRC and LVS, and a PGOOD comparator.

## Reproduce

```sh
uv run --no-project --with 'klayout==0.30.14' python sim/active-regulation/demo_variant.py            # rewrites the committed report
uv run --no-project --with 'klayout==0.30.14' python sim/active-regulation/demo_variant.py --check  # exits 1 on drift
uv run --no-project --with 'klayout==0.30.14' python -m unittest sim.tests.test_demo_variant -v
```

The producer parses the two committed netlists, reads the committed coupon GDS
through the `klayout` 0.30.14 Python package (the pin `coupon.py` already uses),
reads the six committed records, embeds the pinned shuttle and PDK constants,
and writes the report deterministically; it needs no simulator, PDK or network.
