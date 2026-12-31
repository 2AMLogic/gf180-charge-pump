"""Load an HV comparison against the generator and netlist recorded with a layout revision."""

import gzip
import json
from hashlib import sha256
from pathlib import Path
from runpy import run_path
from types import ModuleType

LIVE = Path(__file__).resolve().parents[1] / "hv-variant/compare.py"


def load_compare(archive, name="archived_hv_compare", *, source=None):
    design = archive / "design"
    source = design / "compare.py" if source is None else source
    compare = ModuleType(name)
    # Resolve harness imports and the original results directory as in the measured checkout.
    compare.__file__ = str(LIVE)
    exec(compile(source.read_bytes(), str(source), "exec"), compare.__dict__)
    compare.__file__ = str(source)
    compare.ROOT = archive
    compare.DESIGN_NETLIST = design / "charge_pump_hv.spice"
    compare.HV = run_path(str(design / "generate_netlist.py"))["HV"]
    compare.TARGET_V = float(compare.HV["target_v"])
    return compare


def replay_schematic(compare, directory):
    """Bind the matrix record to the committed design and replay every row from its deck and archived log."""
    data = json.loads((directory / "hv-variant.json").read_text(), object_pairs_hook=compare.no_duplicate_keys)
    expected = {"design_netlist_sha256": compare.digest(compare.DESIGN_NETLIST),
                "generator_sha256": compare.digest(compare.ROOT / "design" / "generate_netlist.py"),
                "compare_sha256": compare.digest(Path(compare.__file__)),
                "model_sha256": compare.ALL_MODEL_SHA, "hv_design": compare.HV}
    differs = sorted(k for k in expected.keys() | data["inputs"].keys() if data["inputs"].get(k) != expected.get(k))
    if differs:
        raise ValueError(f"the matrix record's inputs differ from the committed design: {', '.join(differs)}")
    pdk = data["environment"]["pdk"]
    if (pdk["variant"], pdk["revision"], pdk["model_sha256"]) != (
            compare.PDK_VARIANT, compare.PDK_REV, compare.ALL_MODEL_SHA):
        raise ValueError("the matrix was not run on the pinned PDK models")
    if [row["id"] for row in data["records"]] != [uid for uid, *_ in compare.unit_ids()]:
        raise ValueError("the record does not carry every unit")
    for row in data["records"]:
        raw = gzip.decompress((directory / "logs" / row.get("log_file", f"{row['id']}.log.gz")).read_bytes())
        deck_text, *_ = compare.build_deck(*compare.parse_unit(row["id"]))
        replayed = compare.record_from_log(row["id"], raw.decode())
        if (row["deck_sha256"] != sha256(deck_text.encode()).hexdigest()
                or row["log_sha256"] != sha256(raw).hexdigest()
                or any(row[key] != value for key, value in json.loads(json.dumps(replayed)).items()
                       if key != "deck_sha256")):
            raise ValueError(f"{row['id']}: the record does not replay from its deck and log")
    if json.loads(json.dumps(compare.summarize(data["records"]))) != data["summary"]:
        raise ValueError("the stored summary does not replay")
    return data
