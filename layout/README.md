# layout

The device placement of the selected charge pump (#54), generated from the
#53 design and bound by hash in the T1 item 2 attestation.

| File | What it is |
|---|---|
| `generate_layout.py` | generator: flattens `design/charge_pump.spice` to its drawn devices and places one pinned GF180D PCell per unit device; `--check` regenerates in memory and exits 3 on any byte drift |
| `charge_pump.gds` | the GDSII stream (top cell and library `CHARGE_PUMP`, dbu 1 nm, no timestamps); generated, never edited by hand |
| `record.json` | the record derived with the stream: cell, outline, interface and pins, tiles, device inventory, unit PCells, layer map, input hashes, tool versions, stream sha256, the body rails (`body_rails`: every ring, its label and the tap-distance bound with its source) and the explicit claims section |
| `toolchain.json` | the layout toolchain pin (`klt` release and commit, required subcommands, exact `klayout` package, open_pdks revision) |
| `toolchain_pin.py` | the one shared guard every `layout/` runner imports: `require_pinned()` refuses (exit 3) on any drift before anything is drawn |
| `lvs/` | the LVS of this stream against the design (#56): request, generated reference, the committed `klt lvs` report and its runner — see [lvs/README.md](lvs/README.md) |
| `taps/` | the guard-ring and tap-distance checks of the body rails (#115): the committed `klt ring-check` / `klt tap-distance` report and its runner — see [taps/README.md](taps/README.md) |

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

- **Nothing is routed beyond the body rails (#115).** Every MOS device cell
  carries a guard ring of its body's doping -- P+ in the p-substrate for an
  NMOS cell, N+ inside one solid Nwell for a PMOS cell -- with one contact row
  and Metal1 over it, a Metal1 strap from every unit's own bulk tie to the
  ring, and the body net's name on Metal1/LABEL (34/10): the body net from
  `design/charge_pump.spice`, resolved through the hierarchy as the LVS
  reference names it and written in upper case (`VSS`, `VDD`, `VOUT`,
  `XCORE.VR`). The PNP's collector (substrate) and base (Nwell) rings carry
  their nets too. There is no other interconnect between devices, no fill,
  and the rails are not routed to the interface pads or to each other across
  cells (#113). The record's `body_rails` lists every ring and
  `claims.connectivity` says exactly this.
- **The rings are checked** ([taps/README.md](taps/README.md)):
  `layout/taps/report.json` records `klt ring-check` finding all 98 rings
  (diffusion and Metal1) continuous, and `klt tap-distance` passing the PDK's
  DF.13/DF.14 bound (20 um at 3.3 V, 15 um at 5/6 V) on every source/drain
  diffusion from a rail-wired tap, the worst 2.821 um away.
- **No area or density claim is made.** The outline in `record.json` is the
  bounding box of this placement, not a block area: that is claimed only
  once DRC (#55) and LVS (#56) evidence exists on a routed stream.
- **LVS has run and does not match** ([lvs/README.md](lvs/README.md)): nothing
  is routed, so `layout/lvs/report.json` matches 0 of 564 devices and refuses
  all five interface pins. Every body now resolves to a named rail
  (`body_verification: verified`), and the compare reports the rails as
  fragmented supplies until they are routed (`net.supply_fragmented`). DRC
  (#55) and extraction (#59) have not run; the supply-continuity check (#61)
  has not either. Routing is tracked in #113.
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
    python3 layout/taps/run_taps.py --check      exit 0 only when the guard-ring and tap-distance
                                                 report reproduces and passes (#115)

A drifted toolchain (a post-tag `klt 0.9.3.dev...` build, another `klayout`
release, another open_pdks revision, a missing `klt` subcommand) is refused
with the install commands that restore the pin, before a shape is drawn; it
is never skipped. The stream is only verified byte-identical under the exact
pinned `klayout` release, which is why `signoff/requirements.txt` pins it
rather than letting `klayout-tools`' `klayout>=0.30` floor float.

After a design change, regenerate the netlist first
(`python3 design/generate_netlist.py`), then the layout, then its tap report
(`python3 layout/taps/run_taps.py`) and its LVS report
(`python3 layout/lvs/run_lvs.py`), then re-attest items 2 and 4 as described in
[signoff/README.md](../signoff/README.md), and commit the stream, the record,
both reports and the envelope together.
