# layout/lvs

Two compares of the #54 stream against the #53 design, both `klt lvs` with
the pinned klt's gf180mcu deck:

- the **whole stream** against `.subckt charge_pump` (issue #56), cited as T1
  item 4: **`status: mismatch`**, because the four tiles of `CHARGE_PUMP` are
  not connected to each other or to the interface pads yet (#117);
- every **subcircuit cell** below the top against its own subcircuit (issue
  #116): **66 of 66 `status: match`**, nets, devices and pins by name.

| File | What it is |
|---|---|
| `run_lvs.py` | the runner: flattens the design to the LVS references, writes the requests, runs and checks both compares, runs the negative controls |
| `request.json` | the whole-stream `klt lvs` request (generated): inline extraction of `../charge_pump.gds` with the gf180mcu deck against `reference.spice` |
| `reference.spice` | the whole-stream reference (generated, never edited): `.subckt charge_pump` expanded to 83 literal-geometry device cards, 564 unit devices |
| `report.json` | the committed whole-stream `klt lvs --format json` report (343 mismatch entries) |
| `cells.spice` | the cell-level reference (generated, never edited): one `.subckt` per subcircuit instance below the top, named like the layout cell |
| `cells.json` | the committed cell-level summary: for each of the 66 cells its subcircuit, its ports and nets, and the verdict-bearing fields of its report |
| `cells/XCORE_XDRV_XBOT.report.json`, `cells/XCORE.report.json` | the full cell-level reports of the smallest and the largest subcircuit cell |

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

## The cell-level compare (#116)

Each subcircuit cell is the layout top of its own compare, against a
reference circuit of its own (`cell_netlist`):

- **The circuit is named like the cell** (`XCORE_XREF_XCTL`) and is the
  cell's subcircuit (`ota`) with its devices expanded to drawn devices, as
  the whole-stream reference expands them.
- **Its ports are the flattened nets the subcircuit's ports bind to**, spelled
  the way the generator labels the cell's pins (`.` as `_`), each named once:
  a layout circuit has one pin per labelled net, so two ports of a device
  wrapper that the call site binds to one net (`xn1 m m vss vss mn3`) are one
  pin on both sides. The layout and the reference then name every net alike,
  and the compare asserts each pin by name as the whole-stream compare does.
- **BJT cards are plain-element `Q` cards stating the emitter geometry of the
  PDK cell name** (`pnp_05p00x05p00` is 5.00 x 5.00 um: `AE=25p PE=20u`). The
  deck's curated table has no emitter area for this PNP, so the `subckt-call`
  conversion gives a `device_map` bipolar `AE=0` while the layout extracts
  the drawn emitter area, and `AE` is one of the class's compared parameters:
  under the converted card every BJT reports a property mismatch once its
  nets match. With the geometry stated, the emitter area is compared and
  agrees.

The cells are compared in the order the reference lists them, which is the
netlist's own; `record.json` `routing` lists the same cells with their pins.
Result (`cells.json`): 66 subcircuit cells, **66 match**, every one with all
nets, all devices and all pins matched, `body_verification: verified` and no
error. The smallest is a device wrapper with one resistor
(`XCORE_XDRV_XBOT`, `hpoly`: 1 device, 2 nets, 2 pins); the largest is the
core without its MIM banks (`XCORE`, `charge_pump_core`: 343 devices, 39
nets, 9 pins), which contains every other subcircuit below it. Between them
the cells cover each construct: the OTA (`XCORE_XREF_XCTL`, 5 devices, 7
nets), the bandgap with its 10 BJTs, 4 resistors and 3 MIM units
(`XCORE_XREF`, 26 devices, 11 nets), the oscillator with 155 devices in 13
nets (`XCORE_XOSC`), the inverters `inv3`/`inv6`, and the device wrappers
with 10, 40 and 60 parallel units.

What the cell-level compare does not check: that two ports a call site binds
to one net are kept apart inside the wrapper (they share a pad there; the
flattened netlist is the same), and anything between cells, which is #117's.

## Pins

The top cell is `CHARGE_PUMP`. Its interface is the `.subckt charge_pump` port
list, `vdd vss en vout pgood`; there is no clock pin because the oscillator is
on die. `layout.top_cell_pins` keeps nets named only by a label inside an
instanced sub-cell internal, so the labels on every cell's pins (`routing` in
`layout/record.json`) name nets without promoting them.

On the routed stream the layout's top circuit declares **12 pins**, not 5:
the five pads, and one core-side net per interface name whose label the core's
own pin pads carry (`vdd` on `XCORE`'s `vdd` pin and on the pad). KLayout
promotes every net whose name a top-cell label spells, and does not demote a
second net of the same name (two islands under one label may be a genuine
split rail). Until #117 connects the tiles to the pads, `strict_top_level_pin_count`
reports 12 against 5 and no pin is anchored: the compare pairs `EN`, `PGOOD`
and `VDD` with the pads' islands and reports each interface net as split
across the pad and the tile side (`net.split`) and the supplies as fragmented
(`net.supply_fragmented`: VDD 2 nets, VSS 3). Once the tiles are connected the
pads' nets are the tiles' nets, the count is 5 and the five names are anchored
again, as they were on the unrouted stream.

## Reproduce and check

Run under the pinned toolchain (`python3 -m pip install -r
signoff/requirements.txt`, the PDK revision from
[signoff/README.md](../../signoff/README.md)); on a host whose own tools
differ, use a throwaway environment:

    uv run --no-project --python 3.12 --with 'klayout==0.30.14' --with 'klayout-tools==0.9.2' \
        python layout/lvs/run_lvs.py --check --rerun

    python3 layout/lvs/run_lvs.py                rewrite request.json, reference.spice, cells.spice and report.json
    python3 layout/lvs/run_lvs.py --check        exit 0 only when the request and both references are
                                                 byte-identical to fresh ones, `klt lvs --check` holds on
                                                 the whole-stream report and on the two cell reports, and
                                                 cells.json is bound to the committed stream, reference and deck
    python3 layout/lvs/run_lvs.py --check --rerun also re-run the whole-stream compare and the compares of the
                                                 smallest and the largest cell, and require the committed
                                                 reports to reproduce
    python3 layout/lvs/run_lvs.py --cells        compare all 66 subcircuit cells and rewrite cells.spice,
                                                 cells.json and the two full cell reports (about 45 s)
    python3 layout/lvs/run_lvs.py --controls     run the negative controls on scratch copies

`signoff/check.sh` runs the check, the rerun and the controls. Exit codes: 0
written, verified or every control detected; 1 klt produced no verdict or a
control was not detected; 2 a committed file is missing; 3 drift. The
compare's own verdict does not change them: a `mismatch` report is current
evidence, and `klt signoff` grades it.

Hashes (exit 3 from `klt lvs --check` names the one that moved):

| What | Value |
|---|---|
| stream `layout/charge_pump.gds` | `aa4d5c08775719d1b8398836747f01f71865f993e3b5462b334289a33047ec3e` |
| reference `reference.spice` | `62c4fcaf520f09d33f427c129626d853cebe09664c978adfb817504aa1b2877d` |
| cell reference `cells.spice` | `188ddd44a215498ba59852699ed6f1de35a3a6d71615e0fe1a2917bbce7a2bc9` |
| deck | gf180mcu, `sha256:c3f2cce49000857a3a71cb65203aabf0eb27cd0ee6b1c60e29792355c455c4b1`, default options (`metal_top=9K`, `mim_cap=cap_mim_2f0_m4m5_noshield`, `poly_res=1k`), options hash `sha256:6a7dc7660a470994263c5ca8ace6d8ac8c605d77e6876a9c5490949de6e7cb05` |
| engine | `klayout` 0.30.14 (`NetlistComparer`, in-process) |
| klt | 0.9.2, commit `046ba74652fc096bd97071fc3237f7159dd40183` |

The deck hash is pinned in `run_lvs.py` (`DECK_HASH`) and asserted on every
run, including each control and each cell: the pinned 0.9.2 predates
`--expect-deck-hash`, and the dev build on the host that produced the first
report carries a different deck hash under the same deck name. The report also
records `provenance.klayout_version_mismatch: true`: klt 0.9.2 was tested
against klayout 0.30.12 and this repo pins 0.30.14 (the release the layout
stream is byte-verified under), which klt warns may change report counts but
not the verdict.

## Negative controls

Each control edits a fresh scratch copy of the committed GDS. The runner calls
a control `detected` when every predicted field agrees with the compare.
`--controls` prints the predictions and observations for the whole stream.
The same edits were verified on the clean `XCORE` cell against its own reference.

| Control | Mismatched `CHARGE_PUMP` | Clean `XCORE` |
|---|---|---|
| Remove the `vdd` label (`cut_supply_pin`) | 12 → 10 pins. Only `EN` and `PGOOD` remain paired. The pin-count error persists. | 9 → 8 pins. `VDD` leaves the anchored and paired pins. The pin-count error produces a mismatch. |
| Rename the label to `vdd_cut` (`rename_supply_pin`) | 11 pins, one more than the cut. `VDD` loses its exact-name pair. The report still shows a mismatch. | 9 pins and a match. `VDD` loses its anchor and exact-name pair. |
| Short the drain, source and bulk tie of `NFET_03V3_W8_L1` (`rewire_device`) | 50 → 49 nets and a mismatch. The anchored set stays empty. | 39 → 38 nets and a mismatch. `VSS` leaves the anchored pins. |

On `XCORE`, klt 0.9.2 pairs the renamed layout net `vdd|vdd_cut` with the
reference `VDD` by topology. The runner records this in `pin_pairs`.
`exact_pin_pairs` retains only boundary pairs whose layout name equals the
reference name after conversion to upper case. The rewire prediction uses
the distinct design nets under the strap (`xcore.xref.gate` and `vss`).

The earlier unrouted stream measured 5 → 4 pins on the cut, 5 pins with
`VDD` leaving the anchored set on the rename, and 1578 → 1576 nets on the
short. A clean whole-stream verdict still needs its own control run.
`signoff/check.sh` runs `--controls` on the delivered stream when #117
connects the tiles and pads.

## What the whole-stream report says, and what it does not check

`status: mismatch`, 343 mismatches (337 errors): 261 `device.unmatched` on
the reference side, 13 `net.split` on the layout side, 2 `net.merged` on the
reference side, 60 `device.property` and 1 `pin.count`.
Counts: nets 50 layout / 39 reference / 30 matched; devices 564 / 564 / 293;
pins 12 / 5 / 12.

Every layout device pairs with a reference device. What does not match is
what crosses a tile: the 221 units of the three MIM tiles (`XCA`, `XCB`,
`XCO`), the 40 pump units whose terminals are the flying-capacitor nets, the
nets that reach the tiles or the pads (`cfa`, `cfa_clk`, `cfb`, `cfb_clk`,
`en`, `pgood`, `vdd`, `vout`, `vss`), and `CFA`/`CFB`, each of which the
reference splits between a flying plate and a clock-driven plate that the
layout does not tell apart yet. The 293 matched devices are the core's: the
whole core matches as a cell (`XCORE` in `cells.json`).

Disclosed, not implied clean:

- **Bipolar emitter area.** 60 `device.property` errors on the 10 BJTs
  (`ae`, `pe` and the secondary `ab`, `pb`, `ac`, `pc`, reference 0 against
  the drawn emitter): the whole-stream reference's `subckt-call` BJT cards
  cannot state the emitter area (above). The cell-level reference states it
  and those compares match, so the drawn emitter is verified there; #117
  should give the whole-stream reference the same plain-element BJT cards
  before it reaches `status: match`.
- **Bodies.** `body_verification.status: verified`: with every PMOS body tied
  to its cell's pin, no body sits on an anonymous well net (the unrouted
  stream reported 149). The NMOS bodies and the PNP collectors resolve to the
  substrate, which the substrate ties join to `vss`.
- **Resistor and capacitor values.** `device.placeholder_value` and
  `device.geometry_not_compared` (warnings): the converted reference's
  resistance and capacitance are placeholders, and the deck's `A`/`P` and
  `L`/`W` are secondary parameters KLayout does not compare. Resistors and
  capacitors pair on topology and class only. The drawn resistor geometry is
  therefore asserted outside this compare: `sim/tests/test_layout.py`
  extracts the stream with `klt extract --deck gf180mcu` and requires every
  poly resistor's `L`, `W` and `r` to be the design's (#130: the first stream
  drew each resistor with `r_length` in the width field, which this report
  could not see).
- **`power_connectivity: unchecked`.** With a `subckt-call` reference the
  supplies take part in the ordinary compare, which is why they are asserted
  by name above; this is not a rail or well-tie continuity check (#61, #113).
- **Parasitics.** Not extracted and not in the reference (above).
- **One parser behind both inputs.** The reference side is written by
  `run_lvs.py` with the layout generator's own parser and model map
  (`generate_layout.parse`, `.evaluate`, `.MODELS`), the code that drew
  `charge_pump.gds` from the same `design/charge_pump.spice`, and now also
  the code that names every pin. The extraction is independent of the
  reference (above), but the geometry, the pin names and the reference
  descend from one reading of the netlist: the compare shows the shapes
  implement what `generate_layout` read the design to mean, and a parse- or
  model-mapping-level misreading of the design is drawn into the layout,
  written onto the pins and written into the reference alike, invisible to
  this compare. `sim/` runs the same netlist through ngspice, an independent
  parser: that is the partial mitigation, the simulation harness's coverage
  and not this LVS's.
- **Routing rule compliance.** The intra-cell wires are 0.4 um wide on a
  0.8 um pitch with 0.26 um via cuts, above the deck's 0.28 um Metal2..Metal5
  width and space and the deck's 0.26 um via; nothing has been checked with
  `klt drc` (#55), and the gate landings and the MIM via stacks are
  generator-drawn geometry to review under DRC first.

## klt 0.9.2 limits the runner works around

- `anchor_top_level_pins` anchors names shared by both sides.
  `strict_top_level_pin_count` checks how many pins each side declares.
  A renamed pin on clean `XCORE` satisfies the count and pairs by topology,
  so klt returns `status: match`. The rename control checks the missing
  name in `anchored` and `exact_pin_pairs`.
  [Upstream pin-count and anchoring contract](https://github.com/2AMLogic/klayout-tools/issues/2845)
- `klt lvs --check --rerun` cannot replay `layout.top_cell_pins` (klayout-tools
  #8203) and reports a pin-count drift (5 → 26) that is not one. The runner's
  `--check --rerun` replays the committed request instead and requires an
  identical report; the compare is deterministic.
- `klt lvs -o report.json.gz` writes gzip that `klt lvs --check` cannot read
  back (the klayout-tools #5717/#7415 family, fixed after 0.9.2), so the
  committed reports are plain JSON.
- A `device_map` bipolar cannot state its emitter area (klayout-tools #8242;
  the curated table can, for the bipolar cells it lists): the cell-level
  reference writes those cards as plain elements instead.
- KLayout joins differently-named labels on one net (`A|B`), so pin labels are
  one name per net at every level. And `layout.top_cell_pins` keeps a
  below-top-named net internal by label *string*: a net named only by a label
  inside an instanced cell is still promoted to a duplicate pin when a
  top-cell label spells the same name on another net (klayout-tools #8236),
  which is why the whole-stream pin count is 12 until the tiles are connected
  (above).

After a design or layout change, regenerate the netlist, the layout and these
reports (`python3 layout/lvs/run_lvs.py`, then `python3 layout/lvs/run_lvs.py
--cells`), then re-attest items 2 and 4 as described in
[signoff/README.md](../../signoff/README.md).
