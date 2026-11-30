#!/usr/bin/env bash
# Run from any directory. A partial tier grade exits 3 on render, by design.
set -eu
cd "$(dirname "$0")/.."

required=$(sed -n 's/^klayout-tools==//p' signoff/requirements.txt)
if [ -z "$required" ] || [ "$(klt --version)" != "klt $required" ]; then
    echo "Install the grader with python3 -m pip install -r signoff/requirements.txt" >&2
    exit 1
fi
for item in 1 9 10; do
    klt signoff --attest "$item" --inventory "signoff/item$item.json" \
        --check "signoff/item$item.generic.json"
done
# Item 2 binds the committed layout stream by hash; the declared check
# regenerates it under the pinned layout toolchain (layout/toolchain.json).
stream_hash=$(python3 -c "import json; print(json.load(open('layout/record.json'))['stream']['sha256'])")
klt signoff --attest 2 --input layout/charge_pump.gds --inventory signoff/item2.json \
    --generator "python3 layout/generate_layout.py" --regenerated-hash "sha256:$stream_hash" \
    --check signoff/item2.generic.json
# Item 3 is the native `klt drc` report (there is no `--attest 3`): the
# committed report must still bind the committed stream and the pinned deck,
# and reproduce byte-for-byte from a fresh run of the deck (layout/run_drc.py).
python3 layout/run_drc.py --check --rerun
klt signoff --manifest signoff/block-manifest.json --check signoff/block-manifest.signoff.json
