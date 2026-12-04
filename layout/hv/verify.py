"""Run the published shuttle DRC, foundry LVS and project checks on the HV GDS."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile
from xml.etree import ElementTree

from klayout import db

HERE = Path(__file__).resolve().parent
IMAGE = "ghcr.io/wafer-space/gf180mcu-precheck@sha256:028c5d4d09c95f4cc0f2ab4134997a180afa4154461b4e83691bfffd219fb97e"
TECH = "/workspace/gf180mcu/gf180mcuD/libs.tech/klayout/tech"


def disconnect_vout(path):
    layout = db.Layout()
    layout.read(str(HERE / "charge_pump_hv.gds"))
    cell = layout.top_cell()
    (label,) = (
        s.text
        for s in cell.shapes(layout.find_layer(81, 10)).each()
        if s.is_text() and s.text.string.lower() == "vout"
    )
    (via,) = (
        s
        for s in cell.shapes(layout.find_layer(41, 0)).each()
        if s.bbox().contains(db.Point(label.x, label.y))
    )
    via.delete()
    layout.write(str(path))


def native(scratch, name, runset, options):
    command = [
        "docker",
        "run",
        "--rm",
        "--platform",
        "linux/amd64",
        "-e",
        "QT_QPA_PLATFORM=offscreen",
        "-v",
        f"{HERE}:/design:ro",
        "-v",
        f"{scratch}:/results",
        IMAGE,
        "klayout",
        "-b",
        "-r",
        f"{TECH}/{runset}",
    ]
    for option in options:
        command.extend(["-rd", option])
    log = scratch / f"{name}.log"
    with log.open("w") as f:
        subprocess.run(command, stdout=f, stderr=subprocess.STDOUT, check=True)
    return log.read_text()


def compare(scratch, name, stream):
    log = native(
        scratch,
        name,
        "lvs/gf180mcu.lvs",
        [
            f"input={stream}",
            "schematic=/design/foundry-reference.spice",
            f"report=/results/{name}.lvsdb",
            f"target_netlist=/results/{name}.spice",
            "metal_level=5LM",
            "metal_top=11K",
            "mim_option=B",
            "mim_cap=2",
        ],
    )
    data = db.LayoutVsSchematic()
    data.read(str(scratch / f"{name}.lvsdb"))
    xref = data.xref()
    (circuit,) = list(xref.each_circuit_pair())
    result = {
        kind: dict(sorted(Counter(str(p.status()) for p in pairs).items()))
        for kind, pairs in (
            ("devices", xref.each_device_pair(circuit)),
            ("nets", xref.each_net_pair(circuit)),
            ("pins", xref.each_pin_pair(circuit)),
        )
    }
    if "Congratulations! Netlists match." in log:
        result["status"] = "match"
    elif "ERROR : Netlists don't match" in log:
        result["status"] = "mismatch"
    else:
        raise RuntimeError(
            f"Native LVS ended without a verdict. See {scratch / (name + '.log')}"
        )
    return result


def klt(scratch, command, args):
    output = scratch / f"klt-{command}.json"
    result = subprocess.run(
        ["klt", command, *args, "--format", "json", "-o", str(output)],
        cwd=HERE,
        stdout=subprocess.DEVNULL,
    )
    # klt emits a structured verdict for both clean and failed comparisons.
    if not output.is_file():
        result.check_returncode()
        raise RuntimeError(f"klt {command} produced no report")
    return json.loads(output.read_text())


def verify(scratch):
    scratch.mkdir(parents=True, exist_ok=True)
    stream = "/design/charge_pump_hv.gds"
    native(
        scratch,
        "drc",
        "drc/gf180mcu.drc",
        [
            f"input={stream}",
            "report=/results/drc.lyrdb",
            "variant=gf180mcuD",
            "decks=all,-antenna,-density,-cup",
            "workers=1",
            "threads=2",
        ],
    )
    rdb = ElementTree.parse(scratch / "drc.lyrdb")
    items = rdb.findall("./items/item")
    rules = Counter(i.findtext("category").strip("'") for i in items)
    disconnect_vout(scratch / "vout-open.gds")
    lvs = compare(scratch, "lvs", stream)
    digest = sha256((HERE / "charge_pump_hv.gds").read_bytes()).hexdigest()
    inputs = {
        name: sha256((scratch / name).read_bytes()).hexdigest()
        for name in ("lvs.spice", "lvs.lvsdb")
    }
    (scratch / "inputs.json").write_text(
        json.dumps({"gds_sha256": digest, **inputs}, indent=2) + "\n"
    )
    control = compare(scratch, "vout-open", "/results/vout-open.gds")
    project_drc = klt(scratch, "drc", ["charge_pump_hv.gds", "--deck", "gf180mcu"])
    project_lvs = klt(scratch, "lvs", ["lvs.json"])
    return {
        "gds_sha256": digest,
        "shuttle_image": IMAGE,
        "shuttle_pdk": "2fdf40d5736413bb321c31418462aefc17b919b8",
        "native_drc": {
            "markers": len(items),
            "rule_counts": dict(sorted(rules.items())),
        },
        "native_lvs": lvs,
        "native_vout_open": control,
        "klt_drc": {
            "violations": project_drc["violation_count"],
            "rule_counts": project_drc["rule_counts"],
        },
        "klt_lvs": {
            "status": project_lvs["status"],
            "counts": project_lvs["counts"],
            "errors": project_lvs["category_error_counts"],
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--work",
        type=Path,
        help="retain DRC databases, native netlist comparisons and logs",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="compare the fresh receipt with the committed receipt",
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as scratch:
        report = verify((args.work or Path(scratch)).resolve())
    serialized = json.dumps(report, indent=2) + "\n"
    receipt = HERE / "verification.json"
    if args.check:
        if receipt.read_text() != serialized:
            raise SystemExit("HV verification receipt differs")
    else:
        receipt.write_text(serialized)
    print(serialized)
    if (
        report["native_lvs"]["status"] != "match"
        or report["native_vout_open"]["status"] != "mismatch"
    ):
        raise SystemExit("HV foundry LVS or its disconnected-pad control failed")
    if (
        report["native_drc"]["markers"]
        or report["klt_drc"]["violations"]
        or report["klt_lvs"]["status"] != "match"
    ):
        raise SystemExit("HV signoff remains open. See the verification receipt.")


if __name__ == "__main__":
    main()
