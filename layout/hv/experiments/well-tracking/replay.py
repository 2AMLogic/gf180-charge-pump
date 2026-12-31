"""Check the archived physical inputs, ratings-screen logs and the regenerated SPICE decks."""

import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import re
import tempfile
from xml.etree import ElementTree

import screen


HERE = Path(__file__).resolve().parent
LAYOUT = HERE / "layout"


def content(name, directory=LAYOUT):
    path = directory / name
    if path.is_file():
        return path.read_bytes()
    return gzip.decompress((directory / "inputs" / (name + ".gz")).read_bytes())


def record(name, directory=LAYOUT):
    return json.loads(content(name, directory))


def check_hash(name, expected, directory=LAYOUT):
    if hashlib.sha256(content(name, directory)).hexdigest() != expected:
        raise ValueError(f"physical input differs: {name}")


def physical():
    build = record("record.json")
    gds_hash = build["gds_sha256"]
    check_hash("charge_pump_hv.gds", gds_hash)
    check_hash("reference.spice", build["reference_sha256"])
    source = (HERE / "charge_pump_hv.spice").read_bytes()
    if screen.sha(source) != build["netlist_sha256"] or build["ports"] != ["vdd", "vss", "en", "vout", "pgood"]:
        raise ValueError("layout source or macro interface differs")

    native = record("foundry.json")
    project = record("project-lvs.json")
    nets = len(project["net_correspondence"])
    if (native["gds_sha256"] != gds_hash or native["native_ldmos_junctions"]["status"] != "match"
            or native["native_vout_open"]["status"] != "mismatch"
            or native["native_lvs"] != {"status": "match", "devices": {"Match": build["instances"]},
                                        "nets": {"Match": nets}, "pins": {"Match": 5}}
            or project["status"] != "match" or project["error_count"] != 0):
        raise ValueError("physical comparison or VOUT-open control differs")
    check_hash("foundry-reference.spice", native["reference_sha256"])
    for name, expected in native["artifacts"].items():
        check_hash(name, expected)
    items = ElementTree.fromstring(content("drc.lyrdb")).findall("./items/item")
    def markers(entries):
        return sorted((item.findtext("cell"), item.findtext("category"),
                       [v.text for v in item.findall("./values/value")]) for item in entries)
    baseline = ElementTree.fromstring(content("west-port-drc.lyrdb")).findall("./items/item")
    published = json.loads((HERE.parents[1] / "deck-comparison.json").read_bytes())
    if (markers(items) != markers(baseline)
            or {i.findtext("cell") for i in items} != set(published["published_marker_cells"])):
        raise ValueError("DRC marker PCell or polygon differs from the west-port macro")
    counts = Counter(i.findtext("category").strip("'") for i in items)
    if (counts != {"DF.13_MV": 3, "MDN.17": 3}
            or native["native_drc"] != {"markers": len(items), "rule_counts": counts}):
        raise ValueError("native DRC markers differ")
    opened = record("project-vout-open.json")
    if (opened["status"] != "mismatch" or not opened["error_count"]
            or opened["provenance"]["input"]["content_hash"] != "sha256:" + native["artifacts"]["vout-open.gds"]):
        raise ValueError("project VOUT-open control differs")
    drc, erc = record("project-drc.json"), record("erc-report.json")
    if (drc["status"] != "clean" or erc["erc_status"] != "clean" or erc["erc_finding_count"]
            or any(r["provenance"]["input"]["content_hash"] != "sha256:" + gds_hash for r in (drc, erc, project))):
        raise ValueError("project signoff or input layout differs")

    for filename, checks in (
        ("erc-vdd-open.json", {"intact": "clean", "open": "violations"}),
        ("erc-anchors.json", {"intact": "clean", "anchored": "clean", "anchored_wrong_anchor": "violations",
                              "anchored_tap_open": "violations"}),
    ):
        control = record(filename)
        if (control["intact"]["stream_sha256"] != "sha256:" + gds_hash
                or any(control[k]["erc_status"] != status for k, status in checks.items())):
            raise ValueError(f"ERC control differs: {filename}")
        check_hash("erc-spec.json", control["spec_sha256"].removeprefix("sha256:"))
        check_hash("foundry-reference.spice", control["reference_sha256"].removeprefix("sha256:"))

    for model in ("capacitance", "resistance"):
        receipt = record(model + ".json")
        if (receipt["gds_sha256"] != gds_hash or receipt["schematic_sha256"] != build["netlist_sha256"]
                or screen.sha(screen.circuit_bytes(LAYOUT / (model + ".spice.gz"))) != receipt["circuit_sha256"]):
            raise ValueError(f"{model}: extraction differs")
        for name, expected in receipt["inputs"].items():
            check_hash(name, expected)
    network = record("resistance.json")
    check_hash("network/charge_pump_hv_pex.spice", network["pex_spice_sha256"])
    if len(network["nets"]) != nets or network["graph_derived_nets"] + network["legacy_nets"] != nets:
        raise ValueError("wire network net coverage differs")

    attempt = record("expanded-attempt.json")
    provenance = record("graph-lvs.json")["provenance"]
    if (attempt["gds_sha256"] != gds_hash or attempt["tool_commit"] != provenance["klt_git_commit"]
            or attempt["klayout"] != provenance["klayout_version"] or attempt["pex_report_bytes"] != 0):
        raise ValueError("expanded-mesh attempt differs from the archived GDS or extractor")

    views = record("macro/views.json")
    if views["source_gds_sha256"] != gds_hash or views["source_spice_sha256"] != build["netlist_sha256"]:
        raise ValueError("macro exports have a different source")
    for view in views["outputs"].values():
        check_hash("macro/" + view["file"], view["sha256"])
    return source


def check_submission(schematic):
    folder = HERE / "results/fleet-submit"
    attempt = json.loads((folder / "attempt.json").read_bytes())
    request = (folder / "request.json").read_bytes()
    raw = gzip.decompress((folder / "report.json.gz").read_bytes())
    report = json.loads(raw)
    deck_hashes = {uid: screen.sha(screen.bench(uid, schematic)[0].encode()) for uid in screen.CASES}
    if (attempt != {"circuit_sha256": screen.sha(schematic), "request_sha256": screen.sha(request),
                    "report_sha256": screen.sha(raw), "deck_sha256": deck_hashes}
            or {u["id"] for u in json.loads(request)["decks"]} != deck_hashes.keys()
            or {u["id"] for u in report["units"]} != deck_hashes.keys()
            or report["backend"] != "batch" or report["passed"] != 0
            or report["errored"] != len(deck_hashes)
            or len(report["units"]) != len(deck_hashes)
            or any(u["status"] != "error" or not any(
                d["code"] == "batch_error" and "config profile (batch-runner-submit) could not be found" in d["message"]
                for d in u["diagnostics"]) for u in report["units"])):
        raise ValueError("failed fleet submission differs from its schematic, decks or runner report")


def check_layout_decks():
    manifest = json.loads((HERE / "results/layout-decks.json").read_bytes())
    fresh = {}
    for model in ("capacitance", "resistance"):
        circuit = screen.circuit_bytes(LAYOUT / (model + ".spice.gz"))
        fresh[model] = {
            "circuit_sha256": screen.sha(circuit),
            "gds_sha256": screen.sha(content("charge_pump_hv.gds")),
            "deck_sha256": {uid: screen.sha(screen.bench(uid, circuit)[0].encode()) for uid in screen.CASES},
        }
    if fresh != manifest:
        raise ValueError("layout fleet decks differ from their circuits or physical stream")


def check_wire_probe(case, uid):
    """A stopped solver can supply diagnostic evidence but cannot supply measurements."""
    directory = HERE / "results" / ("resistance-" + case)
    gds = LAYOUT / "charge_pump_hv.gds"
    circuit = screen.circuit_bytes(LAYOUT / "resistance.spice.gz")
    if (directory / "measurements.json").exists():
        if (directory / "incomplete.json").exists():
            raise ValueError(f"{uid}: conflicting completed and incomplete records")
        screen.check(directory, circuit, [uid], "local", gds, "resistance")
        return
    incomplete = json.loads((directory / "incomplete.json").read_bytes())
    raw = gzip.decompress((directory / "ngspice.log.gz").read_bytes())
    deck = screen.bench(uid, circuit)[0]
    times = re.findall(rb"Reference value\s*:\s*([0-9.e+-]+)", raw)
    if (incomplete["last_reported_time_s"] != (float(times[-1]) if times else None)
            or incomplete["id"] != uid or incomplete["gds_sha256"] != screen.sha(gds.read_bytes())
            or incomplete["circuit_sha256"] != screen.sha(circuit) or incomplete["deck_sha256"] != screen.sha(deck.encode())
            or incomplete["model_sha256"] != screen.compare.ALL_MODEL_SHA or incomplete["log_sha256"] != screen.sha(raw)
            or ("Circuit: " + deck.splitlines()[0].lower()).encode() not in raw):
        raise ValueError(f"{uid}: incomplete diagnostic differs from its physical circuit, deck or log")
    try:
        screen.score(uid, circuit, raw)
    except ValueError as error:
        print(f"Verified incomplete wire-resistance diagnostic {uid} ({error})")
        return
    raise ValueError(f"{uid}: a completed transient was recorded as incomplete")


def rebuild_extractions(directory=LAYOUT, models=("capacitance", "resistance")):
    from network import adapt
    from physical import extract

    files = {name for model in models for name in record(model + ".json", directory)["inputs"]}
    files.add("foundry.json")
    if "resistance" in models:
        files.add("network/charge_pump_hv_pex.spice")
    schematic = directory.parent / "charge_pump_hv.spice"
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for name in files:
            path = work / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content(name, directory))
        extract(work, schematic)
        if "resistance" in models:
            adapt(work, schematic)
        for model in models:
            circuit = model + ".spice.gz"
            receipt = model + ".json"
            if (screen.circuit_bytes(work / circuit) != screen.circuit_bytes(directory / circuit)
                    or json.loads((work / receipt).read_bytes()) != record(receipt, directory)):
                raise ValueError(f"{model}: rebuilding from the archived physical inputs differs")


def check_bypass64(schematic):
    combined = HERE / "bypass64"
    directory = combined / "layout"
    source = (combined / "charge_pump_hv.spice").read_bytes()
    decap = b"xdec ref vss cap_mim_2f0_m4m5_noshield c_length=40u c_width=40u m=8\n"
    if schematic.count(decap) != 1 or source != schematic.replace(decap, decap.replace(b"m=8", b"m=64")):
        raise ValueError("combined circuit differs beyond the reference bypass substitution")
    build, native, cap = (record(n + ".json", directory) for n in ("record", "foundry", "capacitance"))
    gds = directory / "charge_pump_hv.gds"
    digest = screen.sha(gds.read_bytes())
    if (screen.sha(source) != build["netlist_sha256"] or digest != build["gds_sha256"]
            or native["gds_sha256"] != digest or native["native_lvs"]["status"] != "match"
            or native["native_lvs"]["devices"] != {"Match": build["instances"]}
            or native["native_drc"] != record("foundry.json")["native_drc"]
            or native["native_vout_open"]["status"] != "mismatch"):
        raise ValueError("combined layout or foundry verification differs")
    for name, expected in (native["artifacts"] | cap["inputs"]).items():
        check_hash(name, expected, directory)
    for name, field, expected in (("project-drc", "status", "clean"), ("project-lvs", "status", "match"),
                                  ("erc-report", "erc_status", "clean")):
        report = record(name + ".json", directory)
        if report[field] != expected or report["provenance"]["input"]["content_hash"] != "sha256:" + digest:
            raise ValueError(f"{name}: combined layout differs")
    screen.check(combined / "results/schematic-cold-startup", source, [screen.STARTUP_ID], "local", None)
    screen.check(combined / "results/routed-cold-startup", screen.circuit_bytes(directory / "capacitance.spice.gz"),
                 [screen.STARTUP_ID], "local", gds)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild-extractions", action="store_true", help="reconstruct the archived physical circuits with KLayout")
    args = parser.parse_args()
    schematic = physical()
    check_bypass64(schematic)
    if args.rebuild_extractions:
        rebuild_extractions()
        rebuild_extractions(HERE / "bypass64/layout", ("capacitance",))
    check_submission(schematic)
    check_layout_decks()
    check_wire_probe("cold-startup", screen.STARTUP_ID)
    check_wire_probe("shutdown", "hv-nominal-disable")
    check_wire_probe("load", "hv-nominal-i0p25")
    for kind, circuit, gds in (
        ("schematic", schematic, None),
        ("routed", screen.circuit_bytes(LAYOUT / "capacitance.spice.gz"), LAYOUT / "charge_pump_hv.gds"),
    ):
        for suffix, uid in (("load", "hv-nominal-i0p25"), ("shutdown", "hv-nominal-disable"),
                            ("cold-startup", screen.STARTUP_ID), ("powerup", screen.POWERUP_ID)):
            screen.check(HERE / "results" / (kind + "-" + suffix), circuit, [uid], "local", gds)


if __name__ == "__main__":
    main()
