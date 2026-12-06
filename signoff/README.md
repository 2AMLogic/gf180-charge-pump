# T1 signoff

From the repo root, use a Python environment with ngspice on PATH. Install
the pinned tools and enable the PDK revision recorded in the evidence.

    python3 -m pip install ciel==3.3.0 -r signoff/requirements.txt
    export PDK_ROOT="$PWD/.pdk"
    ciel enable --pdk-family gf180mcu f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7
    bash signoff/check.sh

The check regenerates the selected design netlist from its generator and
fails on any byte drift, runs the reference doubler at TT, 25 °C and 3.3 V
on each bench, checks its declared measurements, repeats capacitor
extraction and runs the simulation-gate unit tests, for item 2 binds
`layout/charge_pump.gds` by hash after re-running its regeneration check, and
for item 3 re-runs the pinned DRC deck on that stream and requires the
committed report byte-for-byte, and for item 4 verifies the committed LVS
reports (`klt lvs --check` through the LVS runner, a fresh compare reproducing the whole-stream report and those of the
smallest and the largest subcircuit cell, and the whole-stream negative controls).
CI also runs the entire simulation suite with the PDK and ngspice required.
The attestations cover the design sources (1), the committed layout stream
(2), reproducible testbenches (9) and repository hygiene (10); DRC (3) and LVS
(4) are graded directly from the `klt drc` and `klt lvs` reports. The stream
places every device, routes every cell inside itself (#116), and routes all
inter-tile nets and interface pads at the top cell (#117): its DRC verdict is
`clean` bounded by the deck's coverage ([layout/README.md](../layout/README.md)),
its whole-stream LVS report (`layout/lvs/report.json`) reports `status: match`
and grades item 4 `met` alongside all 66 matching subcircuit cells
([layout/lvs/README.md](../layout/lvs/README.md)). The signoff check also
reproduces the #115 guard-ring and tap-distance report. Item 11 binds the
clean supply and well-tie ERC to the matching item 4 LVS on that stream.
The replay also checks that opening the VDD pad via splits the rail.
[Supply and well-tie evidence](../layout/README.md#supply-continuity-and-well-ties-t1-item-11)

Extraction (#59), full-PVT performance evidence and area claims remain open.

`klt signoff --attest` runs its declared checks with its own virtualenv's
`bin` removed from `PATH`, so the bare `python3` they invoke is whatever the
shell resolves next: the pinned `klayout` must be importable by that
interpreter too (as it is after the `pip install` above), not only by the
one beside `klt`.

The design-source attestation inventories `design/generate_netlist.py` and
the netlist derived from it, `design/charge_pump.spice`. The netlist is never
edited by hand: change the generator, regenerate, and commit both.

    python3 design/generate_netlist.py
    python3 design/generate_netlist.py --check

After a deliberate change to an inventoried input, use the same environment
to regenerate the affected envelope. For example, for the bench inventory:

    klt signoff --attest 9 --inventory signoff/item9.json --output signoff/item9.generic.json

Item 2 takes the stream and its hash instead of an inventory alone; the
hash is the one layout/record.json records for the stream:

    klt signoff --attest 2 --input layout/charge_pump.gds --inventory signoff/item2.json --generator "python3 layout/generate_layout.py" --regenerated-hash "sha256:$(python3 -c "import json; print(json.load(open('layout/record.json'))['stream']['sha256'])")" -o signoff/item2.generic.json

Item 3 is not attested: `klt signoff --attest` covers items 1, 2, 8, 9 and
10, and items 3-7 cite a `klt` verb's own report. `layout/reports/drc.json`
is that report, written and bound by `layout/run_drc.py`, and the manifest
pins the stream hash it was measured on; `klt signoff --manifest` re-hashes
the stream and quotes the report's `coverage` gaps beside the verdict. The
claim is bounded by what that deck checked, which
[layout/README.md](../layout/README.md) discloses.

    python3 layout/run_drc.py                  re-run the deck; rewrite layout/reports/drc.json
    python3 layout/run_drc.py --check --rerun  refuse a stale report, a changed stream or another deck

After a stream change, regenerate the layout, run `python3 layout/run_taps.py`,
re-attest item 2 and rerun DRC and LVS. Then run `python3 layout/erc/run_erc.py`
to regenerate the ERC report and its control. Set the manifest's `content_hash`
for items 2, 3, 4 and both item 11 citations to the new stream hash.

Use the printed manifest entry for that item in block-manifest.json. To update
the report, run the following and inspect its exit code. Exit 3 with the
graded items lists outstanding evidence. Other errors require investigation.

    klt signoff --manifest signoff/block-manifest.json --format json > signoff/block-manifest.signoff.json

Item 4 cites the LVS report and pins it to the stream hash layout/record.json
records (the grader compares the pin with the report's own
`provenance.input.content_hash`). After a design or layout change, rewrite the
reports and the entry:

    python3 layout/lvs/run_lvs.py
    python3 layout/lvs/run_lvs.py --cells

The report's verdict is whatever the compare says; the item is `met` only when
the report is `status: match`. A stale stream, reference or deck makes the
runner's `--check` exit 3, which fails this script before the grader runs. The
runner regenerates the request and both references first, then passes the
whole-stream report and the two committed cell reports through
`klt lvs --check`, which names the hash that moved.

Run signoff/check.sh again after regenerating and review the resulting diff.
