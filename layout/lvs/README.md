# layout/lvs

The LVS of the #54 stream against the #53 design (issue #56): `klt lvs`
compares the netlist extracted from `layout/charge_pump.gds` with
`design/charge_pump.spice`, and the report is cited as T1 item 4.

**Result on the committed stream: `status: mismatch`.** The stream is a device
placement with no routing beyond its body rails (#54, PR #108; #115), so it
does not implement the design's connectivity: 0 of 564 devices and 0 of 1455
extracted nets match, and all five interface pins, asserted by name, are
refused. Item 4 grades `unmet` (`check_failed`). This is the recorded
evidence, not a harness defect: the harness reproduces byte-for-byte and its
negative controls detect every corruption they were built for. A clean compare
needs the routing tracked in #113. The device-class error the first report
disclosed (#114: the `ppolyf_u_1k` resistors drawn with the plain `ppolyf_u`
PCell) is fixed; every poly resistor now extracts in the design's class, and
since #115 every body resolves to a named rail.

| File | What it is |
|---|---|
| `run_lvs.py` | the runner: flattens the design to the LVS reference, writes the request, runs and checks the compare, runs the negative controls |
| `request.json` | the `klt lvs` request (generated): inline extraction of `../charge_pump.gds` with the gf180mcu deck against `reference.spice` |
| `reference.spice` | the reference (generated, never edited): `.subckt charge_pump` expanded to 83 literal-geometry device cards, 564 unit devices |
| `report.json` | the committed `klt lvs --format json` report (1.0 MB: 2624 mismatch entries) |

## The two inputs are independent

- **Layout side**: extracted from the stream's shapes by the pinned klt's
  gf180mcu deck. Nothing on this side is derived from the reference.
- **Reference side**: `design/charge_pump.spice` (the #53 netlist, the item 1
  source) walked by `run_lvs.py` with every subcircuit's parameters evaluated
  and its formal ports bound to the nets at the call site, so a wrapper such as
  `n6` with a call-site `w=40u fingers=10` becomes one card
  `xxcore.xn1.xm cfa cfb vdd vss nfet_06v0 w=40u l=0.7u m=10`. A node internal
  to an instance is qualified by the instance path (`xcore.xref.xctl.m`).
  `klt lvs` refuses the raw design netlist (`W={w} in subcircuit 'n6' depends
  on header parameter W`), which is why the reference is this expansion.
- **Left out of the reference, and named in its header**: the five assumed
  parasitic capacitors `cr0`-`cr2`, `cpa`, `cpb`. They are not drawn devices
  (`layout/record.json` `undrawn`) and are not checked.

The reference is in `subckt-call` form and `klt lvs` converts it with
`reference.deck: gf180mcu`. Two models the deck's curated table does not name
are bound explicitly (`reference.device_map`): `pnp_05p00x05p00` to the class
`bjt` it is extracted as, and `ppolyf_u_1k_6p0` to `ppolyf_u_1k`, the deck's
single class for the 1 kΩ/□ poly family (it has no class per voltage
variant).

## Pins

The top cell is `CHARGE_PUMP`. Its interface is the `.subckt charge_pump` port
list, `vdd vss en vout pgood`; there is no clock pin because the oscillator is
on die. `layout.top_cell_pins` makes only labels drawn in the top cell pins,
so labels inside instanced cells stay internal: the BJT PCell's remaining
`I1_default_E` (Metal1/LABEL 34/10), and since #115 every body rail, which the
generator labels in upper case (`VDD`, `VSS`, `VOUT`, `XCORE.VR`) on purpose.
klt 0.9.2 decides "named only below the top cell" by label *string*: a rail
island labelled `vdd` next to the `vdd` pad would be promoted to a second
`vdd` port. The compare is case-insensitive, so the upper-case rail still
pairs with the reference's `vdd`; the pin count stays 5. The request sets
`options.anchor_top_level_pins` and `strict_top_level_pin_count`: every pin
name declared on both sides is asserted to be the same node on both sides, and
an unequal pin count is an error. The report names all five
(`topology.top_level_pins_anchored`: `EN PGOOD VDD VOUT VSS`) and refuses each
one (`hints.rejected`, error): the layout net is an isolated pad, the
reference net is the supply or signal the design connects it to.

## Reproduce and check

Run under the pinned toolchain (`python3 -m pip install -r
signoff/requirements.txt`, the PDK revision from
[signoff/README.md](../../signoff/README.md)); on a host whose own tools
differ, use a throwaway environment:

    uv run --no-project --python 3.12 --with 'klayout==0.30.14' --with 'klayout-tools==0.9.2' \
        python layout/lvs/run_lvs.py --check --rerun

    python3 layout/lvs/run_lvs.py                rewrite request.json, reference.spice, report.json
    python3 layout/lvs/run_lvs.py --check        exit 0 only when the request and reference are
                                                 byte-identical to fresh ones and `klt lvs --check`
                                                 reports the report's inputs unchanged
    python3 layout/lvs/run_lvs.py --check --rerun  also re-run the compare and require the committed
                                                 report to reproduce exactly
    python3 layout/lvs/run_lvs.py --controls     run the negative controls on scratch copies

`signoff/check.sh` runs all three. Exit codes: 0 written, verified or every
control detected; 1 klt produced no verdict or a control was not detected; 2
a committed file is missing; 3 drift. The compare's verdict does not change
them: a `mismatch` report is current evidence, and `klt signoff` grades it.

Hashes (exit 3 from `klt lvs --check` names the one that moved):

| What | Value |
|---|---|
| stream `layout/charge_pump.gds` | `62d5db84c40bb5a55f307d09104dc2af4152756e473ab2d4661bb315a3a80abc` |
| reference `reference.spice` | `62c4fcaf520f09d33f427c129626d853cebe09664c978adfb817504aa1b2877d` |
| deck | gf180mcu, `sha256:c3f2cce49000857a3a71cb65203aabf0eb27cd0ee6b1c60e29792355c455c4b1`, default options (`metal_top=9K`, `mim_cap=cap_mim_2f0_m4m5_noshield`, `poly_res=1k`), options hash `sha256:6a7dc7660a470994263c5ca8ace6d8ac8c605d77e6876a9c5490949de6e7cb05` |
| engine | `klayout` 0.30.14 (`NetlistComparer`, in-process) |
| klt | 0.9.2, commit `046ba74652fc096bd97071fc3237f7159dd40183` |

The deck hash is pinned in `run_lvs.py` (`DECK_HASH`) and asserted on every
run, including each control: the pinned 0.9.2 predates `--expect-deck-hash`,
and the dev build on the host that produced the first report carries a
different deck hash under the same deck name. The report also records
`provenance.klayout_version_mismatch: true`: klt 0.9.2 was tested against
klayout 0.30.12 and this repo pins 0.30.14 (the release the layout stream is
byte-verified under), which klt warns may change report counts but not the
verdict.

## Negative controls

Each control edits a scratch copy of the stream, never the committed one, and
is detected when the compare's verdict-bearing fields match a prediction that
is relative to the committed report, so the controls stay valid once the
report is clean. `--controls` prints predicted and observed values.

| Control | Edit | Predicted and observed |
|---|---|---|
| `cut_supply_pin` | the `vdd` label is taken off its pad | pins 5 → 4 (`pin.count` error); `VDD` leaves the anchored set (`EN PGOOD VOUT VSS` remain) |
| `rename_supply_pin` | the label is renamed `vdd_cut` | pins stay 5; `VDD` leaves the anchored set the same way |
| `rewire_device` | a Metal1 strap shorts the terminals of the one device built from unit cell `NFET_03V3_W8_L1` | nets 1455 → 1453 (three terminal nets become one); devices and pins unchanged |

The cut pin's net count is reported, not predicted: the pad is an unlabelled
island once its label is gone, and an island that reaches no device terminal
is not a net at all today (1455 → 1454); once routed, the net would remain.

## What the report says, and what it does not check

`status: mismatch`, 2624 mismatches (2617 errors): 1128 `device.unmatched`
(564 per side), 1450 `net.unmatched` on the layout side, 34 `net.merged` on the
reference side, 5 `hints.rejected` (the interface pins) and 2
`net.supply_fragmented` (warnings, below).
Counts: nets 1455 layout / 39 reference / 0 matched; devices 564 / 564 / 0;
pins 5 / 5.

Disclosed, not implied clean:

- **Resistor class (#114, fixed).** The first report on this stream found the
  seven `ppolyf_u_1k` resistors drawn with the plain `ppolyf_u` PCell, so they
  extracted as 350 Ω/□ devices (class `ppolyf_u` 7 layout / 0 reference, and a
  `topology` error naming it). `layout/generate_layout.py` now draws them with
  the high-Rs PCell (`draw_ppolyf_u_high_Rs_res`, `3.3V`), and the report
  shows what the design means: no `ppolyf_u` device, `ppolyf_u_1k` 13 layout /
  13 reference, no `topology` error.
- **Bodies (#115, resolved).** The first report on this stream had
  `body_verification.status: unverified`: the 149 PMOS bodies sat on anonymous
  n-well nets (`device.body_unverified`, warning), and the NMOS bodies and the
  PNP collectors resolved to the one substrate net named `I1_default_C` after
  the BJT PCell's own collector label. The generator now ties every MOS device
  cell's units to a labelled guard ring and relabels the PNP's collector and
  base rings with their nets ([../README.md](../README.md)); the report shows
  `body_verification.status: verified`, no `device.body_unverified`, the 146
  NMOS bodies on the one substrate net `VSS`, the 149 PMOS bodies on their
  rails (`VDD`, `VOUT`, `XCORE.VR`), and the pins still 5.
- **Rails not routed.** `net.supply_fragmented` (2 warnings): supply `VDD`
  spans 10 disconnected layout nets and `VSS` 12 -- the interface pads, the
  per-cell rails, and the ten PNP wells, none of which reach each other yet.
  This is the state of the stream until the supply is routed (#113), reported
  rather than hidden; it is what the supply-continuity check (#61) will close.
- **Resistor and capacitor values.** `device.placeholder_value` and
  `device.geometry_not_compared` (warnings): the converted reference's
  resistance and capacitance are placeholders, and the deck's `A`/`P` and
  `L`/`W` are secondary parameters KLayout does not compare. Resistors and
  capacitors pair on topology and class only.
- **`power_connectivity: unchecked`.** With a `subckt-call` reference the
  supplies take part in the ordinary compare, which is why they are asserted
  by name above; this is not a rail or well-tie continuity check (#61, #113).
- **Parasitics.** Not extracted and not in the reference (above).
- **One parser behind both inputs.** The reference side is written by
  `run_lvs.py` with the layout generator's own parser and model map
  (`generate_layout.parse`, `.evaluate`, `.MODELS`), the code that drew
  `charge_pump.gds` from the same `design/charge_pump.spice`. The extraction
  is independent of the reference (above), but the geometry and the reference
  descend from one reading of the netlist: the compare shows the shapes
  implement what `generate_layout` read the design to mean, and a parse- or
  model-mapping-level misreading of the design is drawn into the layout and
  written into the reference alike, invisible to this compare. `sim/` runs the
  same netlist through ngspice, an independent parser: that is the partial
  mitigation, the simulation harness's coverage and not this LVS's.

## klt 0.9.2 limits the runner works around

- `klt lvs --check --rerun` cannot replay `layout.top_cell_pins` (klayout-tools
  #8203) and reports a pin-count drift (5 → 26) that is not one. The runner's
  `--check --rerun` replays the committed request instead and requires an
  identical report; the compare is deterministic.
- `klt lvs -o report.json.gz` writes gzip that `klt lvs --check` cannot read
  back (the klayout-tools #5717/#7415 family, fixed after 0.9.2), so the
  committed report is plain JSON.
- `top_cell_pins` keeps a below-top-named net internal by label *string*
  (klayout-tools #8236), so the generator labels the body rails in upper case
  (`VDD`, `VSS`, `VOUT`, `XCORE.VR`) rather than in the ports' own spelling:
  a rail island labelled `vdd` next to the `vdd` pad would extract as a second
  `vdd` port (above, Pins). The inline compare is case-insensitive, so the
  upper-case rail still pairs with the reference's `vdd`; note that
  `klt extract` warns a *written* netlist would read `VDD`/`vdd` back merged,
  which is why the request extracts inline (`layout.file`) and not from a
  pre-extracted netlist.

After a design or layout change, regenerate the netlist, the layout and this
report (`python3 layout/lvs/run_lvs.py`), then re-attest items 2 and 4 as
described in [signoff/README.md](../../signoff/README.md).
