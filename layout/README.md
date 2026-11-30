# layout

The placed and intra-cell routed layout of the selected charge pump (#54,
#116), generated from the #53 design and bound by hash in the T1 item 2
attestation.

| File | What it is |
|---|---|
| `generate_layout.py` | generator: flattens `design/charge_pump.spice` to its drawn devices, places one pinned GF180D PCell per unit device and routes every cell inside itself; `--check` regenerates in memory and exits 3 on any byte drift |
| `charge_pump.gds` | the GDSII stream (top cell and library `CHARGE_PUMP`, dbu 1 nm, no timestamps); generated, never edited by hand |
| `record.json` | the record derived with the stream: cell, outline, interface and pins, tiles, device inventory, unit PCells, the routing of every cell (`routing`), layer map, input hashes, tool versions, stream sha256 and the explicit claims section |
| `toolchain.json` | the layout toolchain pin (`klt` release and commit, required subcommands, exact `klayout` package, open_pdks revision) |
| `toolchain_pin.py` | the one shared guard every `layout/` runner imports: `require_pinned()` refuses (exit 3) on any drift before anything is drawn |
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
  and a Metal1 lead out of the unit. The MIM plates are Metal4 and Metal5,
  so each plate gets a lead out of the capacitor's outline and a via stack
  down to a Metal1 pad; a via from the top plate straight down would land on
  the bottom plate. The BJT PCell's own pin labels (`I1_default_B/C/E` on
  Metal1/LABEL) are removed: KLayout joins differently-named labels on one
  net (`VSS|I1_default_C`), which would defeat naming the net.
- **A subcircuit cell** shelf-packs its child cells and draws each net of
  its subcircuit between the pins of its children (`Builder.route`): a
  Metal2 stub rises from each child's pin (a Via1 on the pin's Metal1 pad) to
  a Metal3 trunk of that net in the channel above the row, and one Metal2
  spine per net in the cell's left margin joins the trunks across the rows.
  Wires of different nets cross only as Metal2 over Metal3, and no wire of a
  cell enters a child. Each port is a labelled 0.5 um Metal1 pin pad on the
  cell's top edge; a cell taller than wide is built with its pins on its
  right edge and placed turned 90 degrees, so its pins end up on top like
  every other child's.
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

- **Nothing is routed between the tiles.** The four cells of `CHARGE_PUMP`
  (`XCORE`, `XCA`, `XCB`, `XCO`) are placed and nothing connects them to each
  other or to the interface pads (#117). No supply rail, well tap, guard ring
  or fill is drawn either (#115); each device has only its PCell's own tie.
  The record's `claims.connectivity` says so.
- **No area or density claim is made.** The outline in `record.json` is the
  bounding box of this placement, not a block area: that is claimed only
  once DRC (#55) and LVS (#56) evidence exists on a routed stream. The
  routing channels, the pin rows and the unit landings grew the outline from
  703 x 1063 um to 1232 x 897 um; the top cell now chooses its row width for
  the shortest long side.
- **LVS has run**: every subcircuit cell below the top matches its own
  subcircuit (66 of 66, [lvs/README.md](lvs/README.md)), and the
  whole-stream compare is a `mismatch` because the tiles are not connected
  to each other or to the pads: `layout/lvs/report.json` matches 293 of 564
  devices and 30 of 39 reference nets. DRC (#55) and extraction (#59) have
  not run; the supply-continuity check (#61) has not either. Routing is
  tracked in #113.
- Assumed parasitics (`cpa`, `cpb`, `cr0`-`cr2`) are not devices and are not
  drawn; `record.json` lists them under `undrawn`.
- `nfet_10v0_asym` / `pfet_10v0_asym` are refused by the generator; they need
  a decision record (CLAUDE.md).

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
(`python3 design/generate_netlist.py`), then the layout, then its LVS reports
(`python3 layout/lvs/run_lvs.py`, then `python3 layout/lvs/run_lvs.py
--cells`), then re-attest items 2 and 4 as described in
[signoff/README.md](../signoff/README.md), and commit the stream, the record,
the reports and the envelope together.
