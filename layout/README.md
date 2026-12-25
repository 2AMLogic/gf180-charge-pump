# layout

The 10 V-device variant has its own routed stream, layout image, foundry LVS and DRC records. [High-voltage layout](hv/README.md)


The placed and routed layout of the 5 V reference charge pump (#54, #116, #117),
generated from the #53 design and bound by hash in the T1 item 2 attestation.

## Routed MaxRects variant of the 5 V pump

![Signoff reference and routed MaxRects variant at the same scale](packing/routed/comparison.png)

The compact variant reduces open area inside the 564-device rectangle from **17.68% to 7.35%** while preserving device sizes and orientations. Its full footprint, including interface pads, is **0.546212 mm²**. Project DRC and supply ERC pass, and LVS matches the whole block and all 66 subcircuits. [Search and measurements](packing/README.md) · [Compact GDS](packing/routed/charge_pump.gds)

## Signoff reference files

| File | What it is |
|---|---|
| `generate_layout.py` | generator: flattens `design/charge_pump.spice` to its drawn devices, places one pinned GF180D PCell per unit device, surrounds each MOS array with a contacted body ring, keeps every origin on the 0.005 um manufacturing grid, routes every cell inside itself (#116), and routes inter-tile nets and interface pads at the top cell (#117); `--check` regenerates in memory and exits 3 on any byte drift |
| `floorplan.json` | row membership, row spans and quarter turns for the core circuits and top-level tiles |
| `charge_pump.gds` | the GDSII stream (top cell and library `CHARGE_PUMP`, dbu 1 nm, no timestamps); generated, never edited by hand |
| `record.json` | the record derived with the stream: cell, outline, interface and pins, tiles, device inventory, unit PCells, the routing of every cell (`routing`), layer map, input hashes, tool versions, stream sha256 and the explicit claims section |
| `toolchain.json` | the layout toolchain pin (`klt` release and commit, required subcommands, exact `klayout` package, open_pdks revision, DRC deck content hash) |
| `toolchain_pin.py` | the one shared guard every `layout/` runner imports: `require_pinned()` and `require_deck()` refuse (exit 3) on any drift before anything is drawn or graded |
| `run_drc.py` | the T1 item 3 runner: runs the pinned `klt drc` deck with a negative control on the stream `record.json` names, writes the report and refuses a report that does not bind the stream and the deck |
| `reports/drc.json` | the committed `klt drc` report (T1 item 3 evidence): status, findings per rule, the deck's content hash, the stream's sha256, the negative control's outcome and the deck's own `coverage` block |
| `run_taps.py`, `tap_stack.json`, `reports/taps.json` | MOS guard-ring and tap-distance checks, their contact and metal stack, and the results bound to the stream hash |
| `reports/drc-sab.json` | a second `klt drc` report on the same stream, from klt 0.10.10 (deck `sha256:7c0dac60…`), which checks `sab.area.1`; the pinned deck does not (see [Minimum salicide-block area](#minimum-salicide-block-area-384)) |
| `reports/negative_control.gds` | the known-bad stream `run_drc.py` draws and the deck must flag before the real one is judged |
| `reports/drc-54-stream-before-fix.json` | verdict-bearing fields of the DRC run on the #54 stream as published, which this issue's generator fix supersedes |
| `lvs/` | the LVS of this stream against the design (#56) and of every subcircuit cell against its own subcircuit (#116): requests, generated references, the committed `klt lvs` reports and their runner — see [lvs/README.md](lvs/README.md) |

## What the stream is, and is not

`CHARGE_PUMP` places every drawn device of the on-die `charge_pump`
subcircuit of `design/charge_pump.spice` in a hierarchy that mirrors the
netlist (`CHARGE_PUMP` -> `XCORE` -> `XCORE_XREF` -> `XCORE_XREF_XCTL` ...).
Every subcircuit instance is a cell, every device instance is a cell of its
`m` unit PCells, and one unit cell is shared by every device of the same
model and size. A parallel multiplicity `m` becomes `m` unit devices, never
one multi-finger device. The interface pins (`vdd vss en vout pgood`, the
`.subckt charge_pump` port list) are 20 x 20 um MET5 pads along the top edge,
labelled on Metal5/LABEL (81/10), the gf180mcu LVS deck's label layer. The
design's oscillator is on die, so there is no clock pin.

Poly resistors are the one device whose unit cell name and PCell parameters
disagree on axes. The gf180mcu resistor PCell (`klayout_api_cells/res.py`)
declares its first parameter `l` as "Width" and its second `w` as "Length"
for every resistor class, the opposite of the MOS and MIM PCells, so the
generator draws a resistor as `(l, w) = (r_width, r_length)` and
`record.json` `unit_pcells` `params` records that dictionary, the one the
PDK's `draw_res.py` receives. The unit cell is still named after the design,
`<MODEL>_W<r_width>_L<r_length>` (`PPOLYF_U_1K_W1_L700`), and the resistor
lies along x: `r_length` is the current path. `sim/tests/test_layout.py`
asserts the convention on `record.json` and on what `klt extract --deck
gf180mcu` reads back from the stream (all 13 poly resistors at the design's
`L`, `W` and `r`), because LVS does not compare resistor `L`/`W` (#130).

## How each cell is routed (#116)

Every cell below the top is wired inside itself, bottom-up:

- **A device cell** places its `m` units on a grid and wires them in
  parallel, one net per terminal. Each terminal of a unit has a landing
  where the cell's via goes: the PCell's own Metal1 on the source, drain,
  bulk tie, resistor ends and body contact and the BJT's collector, base and
  emitter; a generator-drawn landing where the PCell leaves none. The MOS
  gate is bare poly, so it gets a poly pad over the gate's end, a contact
  and a Metal1 lead out of the unit. The MIM bottom plate has distributed Via4 contacts
  to Metal5. Both terminals use Metal5 within the bank and descend to Metal1
  through separate four-cut stacks at the bank boundary. The BJT PCell's own pin labels (`I1_default_B/C/E` on
  Metal1/LABEL) are removed: KLayout joins differently-named labels on one
  net (`VSS|I1_default_C`), which would defeat naming the net.
- **A subcircuit cell** shelf-packs its child cells and draws each net of
  its subcircuit between the pins of its children (`Builder.route`): a
  Metal2 stub rises from each child's pin (a Via1 on the pin's Metal1 pad) to
  a Metal3 trunk of that net in the channel above the row, and one Metal2
  spine per net in the cell's left margin joins the trunks across the rows.
  Each port has a labelled 0.5 µm Metal1 pad. Most children expose top-edge
  pins after placement. The output bank exposes its two pins on the bottom,
  and the core exposes its four flying-net pins on the edge facing the flying banks.
- **Pin labels** are the design's flattened net the pin connects to, with
  `.` written as `_` (`xcore_xref_xctl_m`), the spelling klt writes LVS net
  names in. Every pad on a net therefore carries one name at every level, so
  a net is never `A|B`. Two ports that the call site binds to one net (the
  OTA's `xn1 m m vss vss mn3`) share a pad in that cell; the device cell
  under them keeps the two terminals apart. `record.json` `routing` lists
  every routed cell with its nets, its pins (`port`, `net`, `label`, `x`,
  `y`) and the edge its pins lie on.

`klt route` was not used: it routes two-pin nets between labels on direct
child instances of a top cell and treats every child as an obstacle, while
the nets here have up to five pins inside a cell and the pins sit inside the
children; the generator draws the wires itself and the gap is filed as
klayout-tools #8241.

- **Top-cell inter-tile and interface-pad routing (#117).** `CHARGE_PUMP`
  reuses `Builder.route` (with `label_pins=False`, so no duplicate Metal1/LABEL
  pin is added at the top) to route the interface and reservoir nets, with direct facing-edge tracks for the four flying nets, covering all nine top-level nets (`cfa`, `cfa_clk`,
  `cfb`, `cfb_clk`, `en`, `pgood`, `vdd`, `vout`, `vss`) between `XCORE`,
  `XCA`, `XCB` and `XCO`. `Builder.route_pads` then connects each of the five
  interface spines (`vdd`, `vss`, `en`, `vout`, `pgood`) through Metal2 → Via2
  → Metal3 → Via3 → Metal4 → Via4 directly onto its labelled 20 x 20 um Metal5
  pad (`Metal5/LABEL`, 81/10), keeping each pad identifiable as one external
  pin. Each MOS guard ring connects to its design rail through this hierarchy.
- **Functional open area is 18.64%.** The GDS bounding box is 849.50 × 683.63 µm.
  The union of its polygons and the open area are measured across all layers. Layer-specific
  foundry density and extracted performance are separate checks.
- **LVS has run and matches**: the whole-stream compare (`layout/lvs/report.json`)
  reports `status: match` (564 of 564 devices, 39 of 39 nets, 5 of 5 interface
  pins paired by name, `body_verification: verified`, 0 errors), and all 66
  subcircuit cells below the top still match (`layout/lvs/cells.json`,
  [lvs/README.md](lvs/README.md)). DRC (#55) has run and is clean within the
  curated deck's coverage (below). The [item 11 checks](#supply-continuity-and-well-ties-t1-item-11)
  cover supply continuity and well ties on this layout. Extraction is tracked in #59.
- Assumed parasitics (`cpa`, `cpb`, `cr0`-`cr2`) are not devices and are not
  drawn; `record.json` lists them under `undrawn`.
- `nfet_10v0_asym` / `pfet_10v0_asym` are refused by the generator; they need
  a decision record (CLAUDE.md).

## Layout efficiency goal

Bring functional open area below 20% from the 46.76% core-floorplan baseline,
using device placement and routing alone. Reduce the routed `CHARGE_PUMP` bounding-box area from the published
1.179555 mm² baseline, preserving the circuit, device dimensions and counts,
five interface pins, and process rules. Compare candidate GDS files at the
same scale and record their dimensions, physical verification results, and
any change to critical routes that needs extracted simulation.

When placement, routing, or verification needs a missing `klayout-tools` feature,
check the upstream tracker for an existing issue. For each new gap, file a minimal
reproducer with the tool version, observed result, and behavior needed to
complete the layout work. [klayout-tools issues](https://github.com/2AMLogic/klayout-tools/issues)

### Previous capacitor-bank floorplan

The published layout at `d477d1e` placed both 56-unit flying banks eight capacitors
across. Their row occupied only 756.90 µm of the 1260.37 µm block width. Above
the output reservoir, a 495.47 × 458.78 µm rectangle contained no drawn shapes
on any layer. The compact layout places 12 capacitors across in each flying bank. The 109-unit
output reservoir uses ten columns and keeps its pins on the top edge. Its
524.70 µm height now fits beside the 532.13 µm core. Both layouts use the same
40 × 40 µm capacitor plates, unit pitches, 20 µm tile gaps, and core geometry.

| Routed GDS | Width (µm) | Height (µm) | Bounding-box area (mm²) |
|---|---:|---:|---:|
| Published at `d477d1e` | 1260.37 | 935.88 | 1.179555 |
| Compact banks | 1214.47 | 840.68 | 1.020981 |

The routed outline shrinks by 13.44%. The five interface pads move down by
95.20 µm with the top edge and retain their x coordinates and pin order.
The longest Metal3 trunk inside either flying bank grows from 367.2 to
550.8 µm. The effect of its resistance and capacitance on pump output and
ripple awaits parasitic extraction and transient simulation (#59).

![Published and compact GDS at the same physical scale](floorplan-comparison.png)

### Functional open area

| Whole routed block | Previous core floorplan | Interlocking banks |
| --- | ---: | ---: |
| Width × height (µm) | 1040.30 × 874.07 | 849.50 × 683.63 |
| Bounding-box area (mm²) | 0.909295 | 0.580744 |
| Area with no drawn polygons on any layer (mm²) | 0.425162 | 0.108243 |
| Open fraction | 46.76% | **18.64%** |

The comparison uses the same GDS measurement on both revisions. Recursively
merge the polygons on every layer, count overlaps once and divide the uncovered
area by the top-cell bounding-box area. The generator records this measurement
in `functional_occupancy`. The layout uses no foundry density fill. Counting
only Nwell, active diffusion, poly, contacts, vias and the five routing metals
gives **19.03%** open. Both measurements have a regression on the generated GDS.

![Actual GDS polygon coverage before and after functional compaction, at the same scale](functional-layout-comparison.png)

The two 56-unit flying banks each occupy an eight-by-seven rectangle clear of the
control core. The 109-unit output bank follows the free sites around the core
and above selected power and clock-driver stages. Blank sites preserve clearance
to the reference centroid, mirrors, error amplifiers, PGOOD pairs, timing
devices and existing upper metal. The 700 µm startup resistor remains straight.
The GDS regression checks these keepouts, individual bottom-plate isolation
and the under-20% target. The native GF180D KLayout runset also returned zero
violations for the `mim,metaltop` decks on this stream. [GF180 MIM option B design rules](https://gf180mcu-pdk.readthedocs.io/en/latest/physical_verification/design_manual/drm_10_4_2.html)

Upstream support for irregular two-terminal MIM banks is tracked in [klayout-tools #8882](https://github.com/2AMLogic/klayout-tools/issues/8882).

The top plate connects to its neighbors through short Metal5 bridges. The
other net follows the spaces between plates and reaches each separate Metal4
bottom plate through distributed Via4 contacts. The shared lower-metal
routing channel runs beneath the banks. Four straight Metal2 tracks connect
the flying-bank terminals to the facing core edge. Each is 101.14 µm between
pin centers, with a 4 µm-wide main run. The corresponding top-level paths
were 612.07 µm for bank A and 351.37 µm for bank B in the previous floorplan.
These lengths cover the interconnect between cells. The five interface pads retain their
20 × 20 µm size and 40 µm pitch. Their new positions are listed in
`record.json`. Coupling, plate access resistance and loaded output ripple
await extracted simulation. [Extraction tracking](https://github.com/2AMLogic/gf180-charge-pump/issues/59)

### Previous control-core floorplan

The capacitor-only pass left each row as tall as its tallest block. The new
core stacks shorter blocks beside the clock regulator and reference. The
700 µm startup resistor runs along the reference's edge. The input pairs
and mirror pairs have matching orientations. The eight large-branch PNP
units surround the small-branch unit in a 3 × 3 array with coincident centroids.

| Routed GDS footprint | Capacitor-only pass (mm²) | Repacked core (mm²) |
|---|---:|---:|
| Reference | 0.076737 | 0.053850 |
| Clock regulator | 0.075987 | 0.059583 |
| Oscillator and clock drivers | 0.041209 | 0.032570 |
| Shunt regulator | 0.027433 | 0.025527 |
| PGOOD | 0.023591 | 0.016120 |
| Entire `XCORE`, including pump switches | 0.386443 | 0.242246 |
| Entire `CHARGE_PUMP`, including its five interface pads | 1.020981 | 0.909295 |

The core footprint shrinks by 37.3%. Its immediate child bounding boxes occupy
83.9% of the core, up from 67.5%. This measure includes the wiring and
isolation inside each child. The reference and PGOOD still have the most
space between their immediate children, with 39.9% and 47.1% occupancy.
Moving the core above the banks brings the whole routed block to
1040.30 × 874.07 µm, 10.9% smaller in area than the capacitor-only pass and
22.9% smaller than the published baseline. All three main capacitor-bank
cells compare identically, including their internal routing.

![Control core and pump switch GDS before and after repacking](core-floorplan-comparison.png)

Each array in `floorplan.json` under `rows` lists the children reached by one
routing channel, from left to right. The rows run from bottom to top. A child
with a `span` of three extends down across two earlier rows. Its left edge
clears both rows and their metal trunks. A child in `rotate` exposes its
pins on its right edge before a 90-degree turn brings them up to the channel.
The GDS regression checks child footprints against each other and against
the parent’s Metal3 trunks. Smaller subcircuits use the existing shelf packer.
The upstream feature request includes a three-rectangle reproducer for
automatic mixed-size placement. [klayout-tools #8880](https://github.com/2AMLogic/klayout-tools/issues/8880)

The five interface pads keep their x coordinates and move up 33.39 µm from
the capacitor-only pass. Measured on the top cell alone, the Metal2 and Metal3
centerline length of `cfa_clk` grows from 279.30 to 612.07 µm, while
`cfb_clk` falls from 852.95 to 351.37 µm. These totals include branches
to the routing spines. Pump output, ripple, and phase balance still need
extracted transient simulation. [Extraction and simulation tracking](https://github.com/2AMLogic/gf180-charge-pump/issues/59)

## MOS guard rings and body rails (#115)

Each of the 49 MOS device cells has a 0.60 µm wide COMP and Metal1 ring
around its full array. NMOS rings use P+ diffusion in the substrate and
connect to `vss`. PMOS rings use N+ diffusion in the same continuous Nwell
as the enclosed units and connect to `vdd`, `vout` or `xcore.vr`, according to
the netlist. A short Metal1 strap joins the left side of the ring to the
first unit's bulk landing. The device cell’s existing B bus connects that
landing to the other units and to the labelled body pin. The MOS devices in
this design use 3.3 V and 6 V PCells with deep Nwell disabled.

A single row of 0.22 µm square contacts follows all four sides, sharing
the corner cuts. The generator floors the number of pitch intervals so
edge-to-edge spacing meets 0.28 µm even after snapping to the 0.005 µm
grid. This uses the pinned PDK's CO.2b array spacing for a single row.
The stream regression measures the cut spacing and traces the metal and
vias from each B pin to its ring without merging by net name or through silicon.

`run_taps.py` runs the pinned klt `ring-check` and `tap-distance` engines.
It checks COMP and Metal1 separately over each ring's footprint, excluding
the pin pads outside it. For DF.13 (well taps) and DF.14 (substrate taps), it
checks active diffusion against contacted taps on the named body rails,
including the PNP's own ties. `tap_stack.json` traces actual contact cuts
through Metal1 and the Via1/Metal2/Via2/Metal3 routing to Metal1 labels.
DF.13 restricts the search to the subject's own Nwell island.

| PDK rule | Voltage | Limit | Largest measured upper bound |
|---|---|---:|---:|
| DF.13_LV | 3.3 V | 20 µm | 2.821 µm |
| DF.13_MV | 5/6 V | 15 µm | 1.941 µm |
| DF.14_LV | 3.3 V | 20 µm | 2.511 µm |
| DF.14_MV | 5/6 V | 15 µm | 1.941 µm |

The limits come from `libs.tech/klayout/tech/drc/rule_decks/comp.rb` in
the pinned gf180mcuD PDK. To regenerate or verify the report, run
`python3 layout/run_taps.py` or `python3 layout/run_taps.py --check`.
[Measured rings and tap distances](reports/taps.json)

## DRC: T1 item 3 (#55)

`reports/drc.json` is the committed `klt drc` report on this stream, and
`run_drc.py` is the only thing that writes it. The deck is klt's curated
`gf180mcu` deck, identified by content hash: `toolchain.json` pins it as
`drc_deck_hash` (the hash `klt deck hash` resolves in the pinned klt 0.9.2
release, 126 registered rules), `require_deck()` refuses a klt whose deck
resolves differently before the run, and the runner refuses a report that
names another deck after it. `klt drc` has no expectation flag of its own,
so the runner makes that comparison itself.

    python3 layout/run_drc.py                  run the deck; rewrite reports/drc.json
    python3 layout/run_drc.py --check          exit 3 unless the committed report still binds
                                              the committed stream and the pinned deck (hashes)
    python3 layout/run_drc.py --check --rerun  also re-run the deck and require the report
                                              byte-for-byte (about a minute; what CI runs)

The top cell and the stream are the ones `record.json` names, and the
geometry hash the report must carry (`provenance.input.content_hash`) is that
record's `stream.sha256`: the runner reads both from the record and never
re-derives them. Every run first checks a negative control,
`reports/negative_control.gds` (a 0.10 um Metal1 line and a 0.10 um COMP
stripe on the same top cell), which the deck must flag for
`comp.width.1` and `metal1.width.1` before the real stream is judged, so a
clean report proves the deck executed. `--check` re-hashes the stream and
the deck through `klt drc --check`: a stream that changed after the report
was written is refused on `provenance.input.content_hash`, never passed on
the old verdict. `--rerun` is the runner's own full mode because `klt drc
--check --rerun` does not replay a recorded negative control (klayout-tools
#8217): it re-runs the deck with the recorded options and requires the
committed report byte-for-byte, which the report's determinism makes exact.
`signoff/check.sh` runs `--check --rerun`, and `signoff/block-manifest.json`
cites the report for item 3.

What the first run found on the #54 stream as published, and what changed:
1,418,845 markers (`reports/drc-54-stream-before-fix.json`, the verdict
fields of a 673 MB report that the curated engine, having no marker cap
(klayout-tools #8215), serialized in full; too large to commit), all
placement. `generate_layout.py`'s shelf packer took `CELL_GAP`/`BLOCK_GAP`
in um and used them as database units, so every subcircuit cell and top-level tile sat
0.005-0.02 um from its neighbours (the `*.space.1`, `mim.space.1` and
`pplus.enclosing.comp.1` markers), and those origins put every vertex inside
them off the manufacturing grid (the `*.ongrid.1` markers). The packer now
converts the gaps and snaps every origin to the grid, the generator refuses
an off-grid vertex or instance origin, and the regenerated stream is clean under the deck: no
finding was waived, and `--waivers` is not used.

### What the deck did not check

The verdict is `clean` **inside** this coverage, quoted from the report's
`coverage` block rather than written from memory; `klt signoff --manifest`
quotes the same three fields beside the item 3 verdict.

- `coverage.rules_checked`: 89 of the deck's 126 rules ran on this stream.
  The other 37 are `coverage.rules_skipped`, every one for
  `no_applicable_geometry`: they govern layers this stream does not draw
  (including MetalTop, ESD, eFuse, poly fuse, MVSD/MVPSD and DNWELL). The
  `guard_ring_mk` separation rules require a marker layer. The #115 body rings
  use contacted, implanted COMP and Metal1.
- `coverage.layers_in_stream_without_rules`: `34/10`, `81/10`, `118/5` are
  the Metal1, Metal5 and MetalTop label layers, which carry the PCells' and
  the pins' LVS labels; the deck has no rule for a label.
- `coverage.rules_skipped` also holds `pad.ongrid.1` and
  `pad.enclosing.metal5.1`: the pins are labelled MET5 squares, not PAD
  layer shapes, so no pad rule applied to them.
- `coverage.unmodeled_rules`: 210 PDK rule ids the deck names but does not
  model, by family: MDN 33, MDP 37, EF 24, PAD 19, DF 17, MT30 9, ESD 8,
  MSLOT 8, PL 8, NW 7, DV 6, GR 5, V1-V4 16, LPW 3, MT 3, CO 2, M1-M5 5.
  35 of them are the `_MV` columns of the DF, PL, NW and LPW rules.
- `coverage.voltage_domain_warnings`: the Dualgate (55/0) 5 V/6 V domain is
  drawn (the `nfet_06v0`/`pfet_06v0` units), but outside the COMP and
  Dualgate width/space rules the deck applies the 3.3 V thresholds to those
  devices too (for example DF.6 COMP extend beyond gate 0.24 um rather than
  0.40, PL.5a/PL.5b field poly to COMP 0.10 um rather than 0.30). The 6 V
  devices are therefore **not** checked against their 6 V rule columns.
- The deck's 126 rules carry no density or antenna rule, and
  `unmodeled_rules` names none either: rules the deck never transcribed are
  absent from that list, not counted in it.
- The PDK's own native deck (`gf180mcu.drc`, 768 rule categories) has not
  run on this stream. It needs a standalone KLayout binary that this repo
  does not pin and CI does not install, so a record from it would not
  reproduce; until that is pinned, item 3 rests on the curated deck alone.
- `provenance.klayout_version_mismatch` is `true`: the pinned `klayout`
  0.30.14 is not the 0.30.12 klt 0.9.2 was tested against, and klt warns
  that marker counts may differ from a 0.30.12 engine.
- `nfet_10v0_asym` / `pfet_10v0_asym` are not in the stream (the generator
  refuses them, CLAUDE.md), so their known in-PCell native-deck findings are
  not part of this verdict either way.

## Minimum salicide-block area (#384)

The PDK's SB.13 (`sab.rb`) sets a 2 um² minimum salicide-block (SAB) area. The
resistor PCell draws less on a short resistor. `PPOLYF_U_1K_W1_L0P8` had
1.00 x 1.56 um. The generator now widens any such block across the resistor to
reach the minimum (1.00 x 2.00 um here). Length and width of the resistor do not
change.

The pinned klt 0.9.2 deck has no `sab.area.1`, so `reports/drc.json` (the item 3
citation) was `clean` with the violation present. `reports/drc-sab.json` is from
klt 0.10.10, which has the rule. After any stream change, regenerate it and
replay it in a throwaway environment:

    uvx --from klayout-tools==0.10.10 klt drc layout/charge_pump.gds --deck gf180mcu \
        --expect-deck-hash sha256:7c0dac6079468624089ff27ed55de0b45b9718653d7798c26fff1833df1f848c \
        --negative-control layout/reports/negative_control.gds \
        --negative-control-categories comp.width.1,metal1.width.1 \
        --format json -o layout/reports/drc-sab.json
    uvx --from klayout-tools==0.10.10 klt drc --check layout/reports/drc-sab.json --rerun

`sim/tests/test_layout.py` checks the area on the stream and that this report
binds it.

**The routed MaxRects variant is replayed from the fixed stream** (#386).
`packing/routed/charge_pump.gds` has no SAB shape under 2 um², and
`packing/routed/drc-sab.json` is `clean` on it with the same klt 0.10.10 deck.
The placement and routes were not searched again;
[`packing/replay-binding.json`](packing/replay-binding.json) records the binding.
The placement trials under `packing/results/` remain records of the earlier
source stream (`abae326f…`). See [packing/README.md](packing/README.md).

## Regenerate and check

Run under the pinned toolchain: `python3 -m pip install -r signoff/requirements.txt`
(`klayout-tools==0.9.2`, `klayout==0.30.14`) and the PDK revision from
[signoff/README.md](../signoff/README.md). On a host whose own tools differ,
use a throwaway environment instead of changing them:

    uv run --no-project --python 3.12 --with 'klayout==0.30.14' --with 'klayout-tools==0.9.2' \
        python layout/generate_layout.py --check

    python3 layout/generate_layout.py            rewrite charge_pump.gds and record.json
    python3 layout/generate_layout.py --check    exit 0 only when both committed files are
                                                 byte-identical to a fresh generation
    python3 layout/toolchain_pin.py              print the pin state; exit 3 on drift

A drifted toolchain (a post-tag `klt 0.9.3.dev...` build, another `klayout`
release, another open_pdks revision, a missing `klt` subcommand) is refused
with the install commands that restore the pin, before a shape is drawn; it
is never skipped. The stream is only verified byte-identical under the exact
pinned `klayout` release, which is why `signoff/requirements.txt` pins it
rather than letting `klayout-tools`' `klayout>=0.30` floor float.

After a design change, regenerate the netlist first
(`python3 design/generate_netlist.py`), then the layout, then
`python3 layout/run_taps.py`, `python3 layout/run_drc.py`, then its LVS reports
(`python3 layout/lvs/run_lvs.py`, then `python3 layout/lvs/run_lvs.py
--cells`), then `python3 layout/erc/run_erc.py`. Re-attest item 2 and update the manifest as described in
[signoff/README.md](../signoff/README.md), and commit the stream, the record,
the reports and the envelope together.

## Supply continuity and well ties (T1 item 11)

Run `python3 layout/erc/run_erc.py --check` from the repository root with the
layout pins installed. It reruns the intact ERC and a physical VDD-pad open,
compares both with the committed evidence, and checks the source body domains
and full-block LVS pairs. Omit `--check` to regenerate the two reports. After
a stream change, update the manifest's item 11 hashes along with item 4 and
regenerate the grade. `bash signoff/check.sh` replays the evidence and
requires item 11 to grade `met`.

On the repacked core stream (`ca61933605a774431e1de65f98a46fedc0f7dabbd5dfac835e0979731804ea30`),
VDD, VSS, VOUT and the regulated internal rail XCORE_VR each have one island.
The ERC is clean. The item 4 LVS on those bytes pairs each rail to the
same-named source net, including XCORE_VR as an internal net. Its subcircuit
reference carries its own supply pins and bulk terminals. The ordinary
compare checks them and reports verified bodies. The separate Verilog-only
`power_connectivity` check is inapplicable. [ERC report](erc/report.json) ·
[Full-block LVS](lvs/report.json) · [Signoff grade](../signoff/block-manifest.signoff.json)

| Drawn body domain | Source terminal and intended net | Measured coverage |
|---|---|---|
| Native p substrate | All NMOS bulks (including XCORE.XN1/XN2), resistor substrate terminals and PNP collectors reach VSS | One substrate region, checked for contacted P+ COMP outside Nwell |
| Reference and driver-regulator PMOS Nwells | Fourth MOS terminal reaches VDD, including the clock regulator pass transistor | 9 Nwell islands |
| Oscillator, PGOOD and shunt-amplifier PMOS Nwells | Fourth MOS terminal reaches XCORE_VR | 15 Nwell islands |
| Pump PMOS Nwells | XCORE.XP1 and XCORE.XP2 have both source and bulk on VOUT | 2 Nwell islands |
| Bandgap vertical PNP Nwells | The ten PNP base terminals reach VSS | 10 Nwell islands selected by LVS_BJT (118/5) |

The runner flattens `design/charge_pump.spice` with the LVS netlist reader and
compares the placed devices' well islands and intended bulk nets with ERC's
per-island results. CFA and CFB are the boosted MIM plates and cross-coupled
pump drain/gate nodes. CFA_CLK and CFB_CLK are their clock plates. All four
are signal nets with a one-island expectation. Switching or floating during
a clock phase concerns circuit operation. ERC checks their drawn conductors.

The pinned gf180mcuD layer map (`libs.tech/klayout/tech/gf180mcu.lyp`) and
the PDK's `tech/lvs/rule_decks/{layers_definitions,mos_derivations,bjt_derivations}.lvs`
define the process geometry. The corresponding tool deck identifies Nwell on
21/0, N+ COMP inside Nwell as a well tap and P+ COMP outside Nwell as a
substrate tap. Each ERC tap also requires a drawn 33/0 contact reaching
Metal1. The generator selects `deepnwell=False` for these MOS devices. The
checker verifies that DNwell (12/0) and LVPwell (204/0) are absent. The
substrate region is asserted as the complement of drawn Nwell within the top
cell. The VDD well selector names the nine MOS array cells that draw their own
Nwell guard rings. The VR selector excludes these VDD cells and the pump
PMOS wells. These selectors follow the devices through rotations and moves. Taps use drawn geometry throughout. [Pinned
gf180mcu extraction deck](https://github.com/2AMLogic/klayout-tools/blob/046ba74652fc096bd97071fc3237f7159dd40183/src/klayout_tools/decks/gf180mcu.py)
· [Supply spec and well selectors](erc/supply-spec.json)

The spec spans Poly2, Contact, Metal1–Metal5 and Via1–Via4. Labels on 34/10
and 81/10 name the islands. The deck excludes resistor bodies and capacitor
vias from conducting paths. On this stream ERC reports zero undeclared
drawn routing layers and zero skipped connectivity checks. The findings-only
run skips antenna ratios. The tie check measures whether each well has a tap
on its intended rail. Each PMOS array now shares one continuous Nwell, giving
36 Nwell islands across the block, including the ten PNP wells. On the same
stream, all 49 MOS rings are continuous in COMP and Metal1, and all four
DF.13 and DF.14 tap-distance checks pass. [Ring and tap measurements](reports/taps.json)

The control removes the single Via4 under the labelled VDD Metal5 pad on a
scratch stream. VDD changes from one island to two, and the only finding is
`erc.unconnected_net` on VDD. The spec, source and other island counts stay
fixed. The receipt identifies the cut in DBU and binds both stream hashes.
[Physical-open control](erc/vdd-open.json)

For comparison, running the same spec and deck on the pre-#117 stream at
`92a39c5` (`ea256bdf3599833ff55c191f84eae201ff90cc1d41809dc51dce72508f7dabe8`)
measured two VDD islands, three VSS, three VOUT, one VR and two on each
flying or clock plate. This reproduces the VDD and VSS fragmentation in the
then-mismatching full-block LVS. ERC groups labelled conductor islands.
Device-aware LVS also compares source terminals, devices and named pins.
