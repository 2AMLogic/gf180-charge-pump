# layout

The device placement of the selected charge pump (#54), generated from the
#53 design and bound by hash in the T1 item 2 attestation.

| File | What it is |
|---|---|
| `generate_layout.py` | generator: flattens `design/charge_pump.spice` to its drawn devices and places one pinned GF180D PCell per unit device; `--check` regenerates in memory and exits 3 on any byte drift |
| `charge_pump.gds` | the GDSII stream (top cell and library `CHARGE_PUMP`, dbu 1 nm, no timestamps); generated, never edited by hand |
| `record.json` | the record derived with the stream: cell, outline, interface and pins, tiles, device inventory, unit PCells, layer map, input hashes, tool versions, stream sha256 and the explicit claims section |
| `toolchain.json` | the layout toolchain pin (`klt` release and commit, required subcommands, exact `klayout` package, open_pdks revision) |
| `toolchain_pin.py` | the one shared guard every `layout/` runner imports: `require_pinned()` refuses (exit 3) on any drift before anything is drawn |
| `lvs/` | the LVS of this stream against the design (#56): request, generated reference, the committed `klt lvs` report and its runner — see [lvs/README.md](lvs/README.md) |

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

- **Nothing is routed.** There is no interconnect between devices, no guard
  ring, no fill and no well tie beyond each PCell's own. The record's
  `claims.connectivity` says so.
- **No area or density claim is made.** The outline in `record.json` is the
  bounding box of this placement, not a block area: that is claimed only
  once DRC (#55) and LVS (#56) evidence exists on a routed stream.
- **LVS has run and does not match** ([lvs/README.md](lvs/README.md)): nothing
  is routed, so `layout/lvs/report.json` matches 0 of 564 devices and refuses
  all five interface pins. DRC (#55) and extraction (#59) have not run; the
  supply-continuity check (#61) has not either. Routing is tracked in #113.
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
(`python3 design/generate_netlist.py`), then the layout, then its LVS report
(`python3 layout/lvs/run_lvs.py`), then re-attest items 2 and 4 as described in
[signoff/README.md](../signoff/README.md), and commit the stream, the record,
the report and the envelope together.
