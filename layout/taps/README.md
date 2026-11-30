# layout/taps

The guard-ring and tap-distance checks of the body rails (issue #115): `klt
ring-check` and `klt tap-distance` on `layout/charge_pump.gds`, run against
what `layout/record.json` `body_rails` says the generator drew, with the
report committed as evidence.

**Result on the committed stream: `status: pass`.** All 98 ring checks are
continuous (49 MOS device cells, each ring on its diffusion and on its
Metal1), and all four tap-distance rules pass, the worst diffusion 2.821 um
from a rail-wired tap against a 15 um bound.

| File | What it is |
|---|---|
| `run_taps.py` | the runner: reads the record's `body_rails`, runs every check under the pinned toolchain, writes and checks the report |
| `report.json` | the committed report (generated, never edited): the stream hash, the toolchain, every ring verdict and every tap-distance measurement |

## What is checked, and against what

- **Guard rings.** Every MOS device cell in `body_rails.cells` gets two
  `klt ring-check --cells <cell> --ignore-enclosed` runs, one on Comp (22/0)
  and one on Metal1 (34/0): the shapes of that cell's subtree, merged, must be
  exactly one polygon with one hole. The cell's own units sit inside the ring
  as enclosed polygons and are ignored; a break in the perimeter is not. The
  ring is checked per device cell (each placed once): `--cells` on a unit cell
  placed many times merges all of its occurrences and reports a fragmentation
  that is not one.
- **Tap distance.** Four `klt tap-distance` runs, one per PDK rule, with
  `--tap-net` so that only taps wired to a design rail count (a tap qualifies
  when its Metal1 reaches a label on Metal1/LABEL, the spec `NET_SPEC`):

  | Rule | Diffusion | Taps | Bound | Worst | Islands |
  |---|---|---|---|---|---|
  | `DF.14_LV` | N+ outside Nwell, 3.3 V | P+ outside Nwell on `VSS` | 20 um | 2.181 um | 1 (the substrate) |
  | `DF.14_MV` | N+ outside Nwell, 5/6 V | P+ outside Nwell on `VSS` | 15 um | 1.941 um | 1 |
  | `DF.13_LV` | P+ inside Nwell, 3.3 V | N+ inside Nwell on `VDD`, `VSS`, `VOUT`, `XCORE.VR` | 20 um | 2.821 um | 36 |
  | `DF.13_MV` | P+ inside Nwell, 5/6 V | same | 15 um | 1.941 um | 36 |

  The voltage split is the DRM's own: `dualgate` (55/0) marks 5/6 V diffusion
  and `v5_xtor` (112/1) 5 V, so the 3.3 V subject touches neither. The 36
  wells are the 26 PMOS device cells' solid Nwells and the 10 PNP wells; a
  PNP's emitter is P+ inside Nwell, so its base ring (N+ in the same well,
  wired to the PNP's base net) is its tap, which is why the well-tie rules
  admit `VSS` as well as the PMOS rails.

**The bound and its source.** gf180mcu DRM 7.5 Comp, `DF.13` (an Nwell tap,
NCOMP inside Nwell, within reach of every PCOMP inside Nwell) and `DF.14` (a
substrate tap, PCOMP outside Nwell, within reach of every NCOMP outside
Nwell): 20 um for 3.3 V diffusion and 15 um for 5/6 V diffusion, as
transcribed in `libs.tech/klayout/tech/drc/rule_decks/comp.rb` of the pinned
open_pdks revision. `layout/generate_layout.py` states the same values and
source in `TAP_DISTANCE_UM` / `TAP_DISTANCE_SOURCE`, and the record carries
them under `body_rails.tap_distance`.

`klt tap-distance` measures every point of the subject (an inscribed-polygon
Minkowski sum, with the error bound reported), where the DRM selects whole
active polygons that do not interact with the tap reach: the check here is
the stricter of the two.

## Reproduce and check

Run under the pinned toolchain (`python3 -m pip install -r
signoff/requirements.txt`, the PDK revision from
[signoff/README.md](../../signoff/README.md)); on a host whose own tools
differ, use a throwaway environment:

    uv run --no-project --python 3.12 --with 'klayout==0.30.14' --with 'klayout-tools==0.9.2' \
        python layout/taps/run_taps.py --check

    python3 layout/taps/run_taps.py            rewrite report.json (about 80 s)
    python3 layout/taps/run_taps.py --check    exit 0 only when a fresh run reproduces the
                                              committed report byte for byte

`ring-check` reports no input hash, so the runner binds the report to the
stream's sha256 itself and re-runs every check on `--check` rather than
trusting the committed verdicts; `tap-distance` reports its `input_hash`, and
the runner refuses a run that read anything but the committed stream. Exit
codes: 0 written or verified, and passing; 1 a check failed (the verdict is
in the report) or klt produced no verdict; 2 the report is missing; 3 drift,
including a toolchain drift refused by `layout/toolchain_pin.py` before any
check runs (`ring-check` and `tap-distance` are in the pin's
`klt_required_commands`).

Hashes on the committed stream:

| What | Value |
|---|---|
| stream `layout/charge_pump.gds` | `62d5db84c40bb5a55f307d09104dc2af4152756e473ab2d4661bb315a3a80abc` |
| klt | 0.9.2, commit `046ba74652fc096bd97071fc3237f7159dd40183` |
| klayout | 0.30.14 |

## What the report does not check

- **DRC (#55).** The ring's own rule compliance (implant enclosures, contact
  spacing, well spacing to neighbouring cells) is not checked here; the sizes
  in `generate_layout.py` quote the DRM values they were chosen against.
- **Connectivity to the pads.** The rails are islands: nothing routes them to
  the interface pads or to each other across cells (#113). The LVS report
  says so (`net.supply_fragmented`,
  [lvs/README.md](../lvs/README.md)).
- **The PNP's own rings.** The BJT PCell's collector and base rings are the
  PDK's fixed geometry and are not ring-checked; only their labels are the
  generator's, and they are what the well and substrate tap rules count.

After a layout change, regenerate the stream (`python3
layout/generate_layout.py`), then this report, then the LVS report
(`python3 layout/lvs/run_lvs.py`), and commit them together.
