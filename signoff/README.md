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
extraction and runs the simulation-gate unit tests, and, for item 2, binds
`layout/charge_pump.gds` by hash after re-running its regeneration check.
CI also runs the entire simulation suite with the PDK and ngspice required.
The attestations cover the design sources (1), the committed layout stream
(2), reproducible testbenches (9) and repository hygiene (10). The stream is
a device placement only: DRC, LVS and full-PVT performance evidence remain
open, and no area claim is made from it.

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

Use the printed manifest entry for that item in block-manifest.json. To update
the report, run the following and inspect its exit code. Exit 3 with the
graded items lists outstanding evidence. Other errors require investigation.

    klt signoff --manifest signoff/block-manifest.json --format json > signoff/block-manifest.signoff.json

Run signoff/check.sh again after regenerating and review the resulting diff.
