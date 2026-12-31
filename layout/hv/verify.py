"""Run the published shuttle DRC, foundry LVS and project checks on the HV GDS."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile
from xml.etree import ElementTree

if __package__:
    from .shuttle_pin import IMAGE, SHUTTLE_PDK
else:  # Invoked by script path.
    from shuttle_pin import IMAGE, SHUTTLE_PDK

HERE = Path(__file__).resolve().parent
TECH = "/workspace/gf180mcu/gf180mcuD/libs.tech/klayout/tech"


def disconnect_vout(path, *, source=None):
    from klayout import db

    layout = db.Layout()
    layout.read(str(source or HERE / "charge_pump_hv.gds"))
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
        "--workdir",
        "/tmp",
        "--entrypoint",
        "nix",
        IMAGE,
        "develop",
        "--offline",
        "/nix/var/nix/profiles/dev-profile",
        "--command",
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


def compare(scratch, name, stream, *, runner=None, schematic="/design/foundry-reference.spice",
            report_directory="/results"):
    from klayout import db

    log = (runner or native)(
        scratch,
        name,
        "lvs/gf180mcu.lvs",
        [
            f"input={stream}",
            f"schematic={schematic}",
            f"report={report_directory}/{name}.lvsdb",
            f"target_netlist={report_directory}/{name}.spice",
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


def ldmos_junctions(netlist, expected_counts=None):
    """Check each physical finger in the published foundry deck's SPICE output."""
    fingers = Counter()
    if expected_counts is None:
        expected_counts = {"nfet_10v0_asym": 8, "pfet_10v0_asym": 64}
    parameters = {"L": "U", "W": "U", "AD": "P", "PD": "U", "AS": "P", "PS": "U"}
    text = netlist.read_text().replace("\n+ ", " ")
    for line in text.splitlines():
        fields = line.split()
        if not line.startswith("M$") or fields[5] not in expected_counts:
            continue
        sizes = dict(kv.upper().split("=") for kv in fields[6:])
        if any(not sizes[name].endswith(scale) for name, scale in parameters.items()):
            raise ValueError(f"unexpected foundry junction units: {line}")
        geometry = tuple(float(sizes[name][:-1]) for name in parameters)
        fingers[fields[5], geometry] += 1
    # The accepted 0.14 µm widening at the shared drain adds 2.8 µm² and
    # 0.14 µm drain perimeter per 40 µm finger. Both polarities share this shape.
    approved = (0.6, 40.0, 37.6, 41.88, 17.6, 80.88)
    return {
        "status": "match" if fingers == {(m, approved): n for m, n in expected_counts.items()} else "mismatch",
        "parameters": ["L_um", "W_um", "AD_um2", "PD_um", "AS_um2", "PS_um"],
        "groups": [
            {"model": model, "fingers": count, "values": list(geometry)}
            for (model, geometry), count in sorted(fingers.items())
        ],
    }


def klt(scratch, command, args, *, executable="klt", name=None):
    output = scratch / f"klt-{name or command}.json"
    with tempfile.TemporaryDirectory(dir=scratch) as temporary:
        report = Path(temporary) / output.name
        result = subprocess.run(
            [executable, command, *args, "--format", "json", "-o", str(report)],
            cwd=HERE,
            stdout=subprocess.DEVNULL,
        )
        # An LVS mismatch can exit nonzero and still produce a comparison.
        if not report.is_file():
            result.check_returncode()
            raise RuntimeError(f"klt {command} produced no report")
        verdict = json.loads(report.read_text())
        report.replace(output)
    return verdict


def verify(scratch, lvs_klt):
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
    project_lvs = klt(scratch, "lvs", ["lvs.json"], executable=lvs_klt)
    request = json.loads((HERE / "lvs.json").read_text())
    request["layout"]["file"] = str(scratch / "vout-open.gds")
    request["reference"]["netlist"] = str(HERE / "reference.spice")
    broken = scratch / "vout-open.json"
    broken.write_text(json.dumps(request, indent=2) + "\n")
    project_open = klt(scratch, "lvs", [str(broken)], executable=lvs_klt, name="vout-open")

    return {
        "gds_sha256": digest,
        "shuttle_image": IMAGE,
        "shuttle_pdk": SHUTTLE_PDK,
        "native_drc": {
            "markers": len(items),
            "rule_counts": dict(sorted(rules.items())),
        },
        "native_lvs": lvs,
        "native_ldmos_junctions": ldmos_junctions(scratch / "lvs.spice"),
        "native_vout_open": control,
        "klt_drc": {
            "klt_commit": project_drc["provenance"]["klt_git_commit"],
            "violations": project_drc["violation_count"],
            "rule_counts": project_drc["rule_counts"],
        },
        "klt_lvs": {
            "klt_commit": project_lvs["provenance"]["klt_git_commit"],
            "status": project_lvs["status"],
            "counts": project_lvs["counts"],
            "errors": project_lvs["category_error_counts"],
        },
        "klt_vout_open": {
            "status": project_open["status"],
            "errors": project_open["category_error_counts"],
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
    parser.add_argument("--lvs-klt", default="klt",
                        help="klayout-tools executable for both project LVS comparisons")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as scratch:
        report = verify((args.work or Path(scratch)).resolve(), args.lvs_klt)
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
    if report["klt_vout_open"]["status"] != "mismatch":
        raise SystemExit("Project LVS failed to detect the disconnected VOUT pad")
    if report["native_ldmos_junctions"]["status"] != "match":
        raise SystemExit("Foundry extraction differs from the approved 10 V junction geometry")
    if (
        report["native_drc"]["markers"]
        or report["klt_drc"]["violations"]
        or report["klt_lvs"]["status"] != "match"
    ):
        raise SystemExit("HV signoff remains open. See the verification receipt.")


if __name__ == "__main__":
    main()
