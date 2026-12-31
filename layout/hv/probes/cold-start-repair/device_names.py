"""Write flat-card to schematic instance names from the two matching foundry LVS databases.

    python3 device_names.py BASELINE_LVS_WORK COMBINED_LVS_WORK > device-names.json
"""

import gzip
import json
import sys
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from simulate_extracted import native_netlist, pdk_device_cards


def names(work, model_path):
    model = gzip.decompress(model_path.read_bytes())
    source, matches = native_netlist(work)
    cards = pdk_device_cards(source)
    if list(cards.values()) != [line for line in model.decode().splitlines() if line.startswith("X")]:
        raise ValueError(f"foundry LVS cards differ from {model_path}")
    return {
        "netlist_sha256": sha256(model).hexdigest(),
        "instances": {f"xdut.{card.lower()}": matches["$" + card[2:]] for card in cards},
    }


if __name__ == "__main__":
    baseline, combined = map(Path, sys.argv[1:])
    print(json.dumps({
        "baseline_extracted": names(baseline, HERE.parent / "bypass64/capacitance.spice.gz"),
        "extracted": names(combined, HERE / "capacitance.spice.gz"),
    }, indent=2))
