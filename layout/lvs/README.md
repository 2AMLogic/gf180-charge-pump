# layout/lvs

Two compares of the #54 stream against the #53 design, both `klt lvs` with
the pinned klt's gf180mcu deck:

- the **whole stream** against `.subckt charge_pump` (issues #56, #117), cited
  as T1 item 4: **`status: match`** (564 of 564 devices, 39 of 39 nets, 5 of 5
  interface pins paired by name, `body_verification: verified`, 0 errors);
- every **subcircuit cell** below the top against its own subcircuit (issue
  #116): **66 of 66 `status: match`**, nets, devices and pins by name.

| File | What it is |
|---|---|
| `run_lvs.py` | the runner: flattens the design to the LVS references, writes the requests, runs and checks both compares, runs the negative controls |
| `request.json` | the whole-stream `klt lvs` request (generated): inline extraction of `../charge_pump.gds` with the gf180mcu deck against `reference.spice` |
| `reference.spice` | the whole-stream reference (generated, never edited): `.subckt charge_pump` expanded to 83 literal-geometry device cards (73 subcircuit calls and 10 plain-element `Q` cards carrying emitter geometry), 564 unit devices |
| `report.json` | the committed whole-stream `klt lvs --format json` report (`status: match`, 0 errors, 5 warning entries) |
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
flattened netlist is the same), and anything between tiles, which the
whole-stream compare checks (#117).

## Pins

The top cell is `CHARGE_PUMP`. Its interface is the `.subckt charge_pump` port
list, `vdd vss en vout pgood`; there is no clock pin because the oscillator is
on die. `layout.top_cell_pins` keeps nets named only by a label inside an
instanced sub-cell internal, so the labels on every cell's pins (`routing` in
`layout/record.json`) name nets without promoting them.

With the four tiles routed together and each interface net wired up to its
labelled Metal5 pad (#117), the layout's top circuit declares **5 pins**
against 5 reference pins (`strict_top_level_pin_count` clean), and all five
names (`EN`, `PGOOD`, `VDD`, `VOUT`, `VSS`) are anchored and paired by name.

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
| stream `layout/charge_pump.gds` | `de29f870a29419d82ec931b5771ce0212230947511ad16467cc01c5f1c370108` |
| reference `reference.spice` | `e542775dc29bbe98cc4f1b7a90ce68f9ecc684382fd77655788281b34db88517` |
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

Each control edits a scratch copy of the stream, never the committed one, and
is detected when the compare's verdict-bearing fields match its prediction
relative to the committed report. `--controls` prints predicted and observed
values; measured on the clean whole-stream baseline (`status: match`, 39 nets,
564 devices, 5 anchored pins):

| Control | Edit | Predicted and observed (clean stream, #122) |
|---|---|---|
| `cut_supply_pin` | the `vdd` label is taken off its Metal5 pad | `status: mismatch`, 5 → 4 pins, `pin_count_error: true`, 39 nets, 564 devices; `VDD` leaves `anchored`, `pin_pairs` and `exact_pin_pairs` (`EN PGOOD VOUT VSS` remain) |
| `rename_supply_pin` | the `vdd` pad label is renamed `vdd_cut` | 5 pins (one more than the cut control), 39 nets, 564 devices, `pin_count_error: false`; `VDD` leaves `anchored` and `exact_pin_pairs` (`EN PGOOD VOUT VSS` remain). Under klt 0.9.2 the comparer still pairs the renamed boundary net by topology (`vdd\|vdd_cut` → `VDD`) and reports `status: match` |
| `rewire_device` | a Metal1 strap shorts the drain, source and bulk tie of the one device built from unit cell `NFET_03V3_W8_L1` | `status: mismatch`, nets 39 → 38 (`xcore.xref.gate` merged into `vss`), 564 devices, 5 pins, `pin_count_error: false`; merging `vss` with `xcore_xref_gate` drops `VSS` from `anchored` (`EN PGOOD VDD VOUT` remain) |

The same edits on the clean `XCORE` cell use its own reference. Cutting
`vdd` reduces its pin count from 9 to 8 and produces a mismatch. Renaming
it keeps all 9 pins and klt still reports a match, with `VDD` missing from
`anchored` and `exact_pin_pairs`. The short reduces the net count from 39 to
38, removes the `VSS` anchor and produces a mismatch.

On the unrouted stream the same three controls read 5 → 4 pins, 5 pins with
`VDD` leaving the anchored set, and 1578 → 1576 nets. On the intra-cell-only
stream (#116) they read 12 → 10 pins, 11 pins with `VDD` leaving `pin_pairs`,
and 50 → 49 nets.

## What the whole-stream report says, and what it does not check

`status: match`, 5 warning/info entries (0 errors): 2 `device.geometry_not_compared`,
2 `device.placeholder_value`, and 1 `topology.top_level_pins_anchored`
confirming all five interface pins (`EN`, `PGOOD`, `VDD`, `VOUT`, `VSS`).
Counts: nets 39 layout / 39 reference / 39 matched; devices 564 / 564 / 564;
pins 5 / 5 / 5.

Disclosed, not implied clean:

- **Bipolar emitter area.** The 10 bandgap PNPs are written in `reference.spice`
  as plain-element `Q` cards carrying the emitter geometry of the PDK cell name
  (`AE=25p PE=20u`, `bjt_card`, #117), matching the cell-level reference so the
  drawn emitter area and perimeter are compared and verified on both levels
  (0 `device.property` errors).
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
  by name above. Guard-ring geometry and tap distances are measured in
  [the taps report](../reports/taps.json). Item 11 pairs this LVS report with
  the [supply and well-tie ERC](../erc/report.json) on the same stream.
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
- **Routing rule compliance.** Both the intra-cell (#116) and top-cell (#117)
  wires are 0.4 um wide on a 0.8 um pitch with 0.26 um via cuts, clean under
  the curated `klt drc` deck (`layout/reports/drc.json`, bounded by the deck's
  89/126 rule coverage; see [layout/README.md](../README.md)).

## klt 0.9.2 limits the runner works around

- `klt lvs --check --rerun` cannot replay `layout.top_cell_pins` (klayout-tools
  #8203) and reports a pin-count drift (5 → 26) that is not one. The runner's
  `--check --rerun` replays the committed request instead and requires an
  identical report; the compare is deterministic.
- `klt lvs -o report.json.gz` writes gzip that `klt lvs --check` cannot read
  back (the klayout-tools #5717/#7415 family, fixed after 0.9.2), so the
  committed reports are plain JSON.
- A `device_map` bipolar cannot state its emitter area (klayout-tools #8242;
  the curated table can, for the bipolar cells it lists): both the whole-stream
  and cell-level references write those cards as plain elements instead.
- With `anchor_top_level_pins: true` and `strict_top_level_pin_count: true`,
  renaming a top-level pin on a clean circuit still returns `status: match`
  with 0 errors under klt 0.9.2: the renamed pin leaves the anchored set and
  is paired by topology (`vdd|vdd_cut` → `VDD`) with a warning only. The
  `rename_supply_pin` control therefore checks `anchored` and `exact_pin_pairs`
  for the missing `VDD` name.
  [Upstream pin-count and anchoring contract](https://github.com/2AMLogic/klayout-tools/issues/2845)
- KLayout joins differently-named labels on one net (`A|B`), so pin labels are
  one name per net at every level. And `layout.top_cell_pins` keeps a
  below-top-named net internal by label *string*: a net named only by a label
  inside an instanced cell is still promoted to a duplicate pin when a
  top-cell label spells the same name on another net (klayout-tools #8236).

After a design or layout change, regenerate the netlist, the layout and these
reports (`python3 layout/lvs/run_lvs.py`, then `python3 layout/lvs/run_lvs.py
--cells`), then re-attest items 2 and 4 as described in
[signoff/README.md](../../signoff/README.md).
