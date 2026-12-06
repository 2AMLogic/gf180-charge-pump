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
python3 layout/run_taps.py --check
# Item 4 cites the committed LVS report. The runner owns its freshness check:
# its --check passes the committed reports through klt lvs --check, which
# re-hashes the stream, reference and deck, and --rerun reproduces them from a
# fresh compare. Its negative controls must still detect a cut or renamed
# supply pin and a rewired device. Whether it is clean is the grader's call below.
python3 layout/lvs/run_lvs.py --check --rerun
python3 layout/lvs/run_lvs.py --controls
python3 layout/erc/run_erc.py --check
klt signoff --manifest signoff/block-manifest.json --check signoff/block-manifest.signoff.json
python3 - <<'PYTHON'
import json
from pathlib import Path

items = json.loads(Path("signoff/block-manifest.signoff.json").read_text())["items"]
row = next(item for item in items if item["id"] == 11)
if row["status"] != "met":
    raise SystemExit(f"item 11 supply and well connectivity: {row['status']} ({row['reason']})")
PYTHON
