"""Nine-corner loaded screen of the 64-unit reference bypass macro (issue #425).

The circuit is the landed stream's own extraction: its 605 foundry device cards and its routed capacitance
matrix with ideal conductors (`capacitance.spice.gz`, written by `../interconnect/capacitance.py`). The deck
is the routed bench's 24 us load deck (250 uA from 10 to 20 us, six terminal pairs per MOSFET, every MIM
plate, both PNP polarities and every PMOS well), plus the maxima of the two stage-1 flying plates `c1a` and
`c1b` over the whole transient, at the five sentinels and the four added 3.63 V corners of spec/0004 D3.

`render` writes the fleet request, `collect` binds one or more fleet runs to the GDS, circuit, decks and logs,
`check` replays the record and `report` prints its table.

`schematic/` is `sim/hv-variant/compare.py`'s 42-case matrix on the 64-unit schematic netlist, without routed
capacitance, beside the eight-unit record under `sim/hv-variant/records`. `check` replays it too.
"""

import argparse
import gzip
import importlib.util
import json
import re
import sys
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
HV = HERE.parents[1]
_SPEC = importlib.util.spec_from_file_location("routed_corners_bench", HERE.parent / "routed-corners" / "bench.py")
routed = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = routed
_SPEC.loader.exec_module(routed)
compare = routed.compare

CIRCUIT = HERE / "capacitance.spice.gz"
RESULTS = HERE / "results"
STREAM = HV / "charge_pump_hv.gds"
#: The stream and the routed-capacitance circuit of its one extraction; a new stream needs both again.
GDS_SHA256 = "7c2eb8b7de4065628335ec99eab5043e9602f3f81e162bdfdbe90c5697444bcc"
CIRCUIT_SHA256 = "371faca04abf32f3f537577fd277c5e0ab982ef4890101f8aa0cc589c1a52d09"
#: Foundry MOS, MIM and PNP cards of the circuit.
INVENTORY = (363, 205, 10)
BYPASS_UNITS = 64
BYPASS_CARD = " ref vss cap_mim_2f0_m4m5_noshield c_length=40u c_width=40u"
#: D2: the larger stage-1 plate peak keeps this margin under the 6.0 V class.
LIMIT_V, MARGIN_V = 6.0, 0.1
PLATES = ("c1a", "c1b")
CORNERS = (*compare.SENTINELS, *routed.ADDED)
CASES = {f"load-{corner}" for corner in CORNERS}
FLEET = {"timeout_s": 3600, "job_timeout_s": 3600, "max_concurrent_jobs": 3, "max_units_per_job": 3,
         "max_workers": 3, "interrupted_grace_s": 180}
WIRE = {"wire_resistance": "ideal", "wire_capacitance_corner": "nominal"}


def circuit_text():
    return gzip.decompress(CIRCUIT.read_bytes())


def inputs():
    """The stream and circuit hashes; refuse any pair other than one extraction's, or another bypass count."""
    gds, text = sha256(STREAM.read_bytes()).hexdigest(), circuit_text()
    if (gds, sha256(text).hexdigest()) != (GDS_SHA256, CIRCUIT_SHA256):
        raise ValueError("stream and circuit are not the pair of one extraction")
    cards = [line for line in text.decode().splitlines() if line.startswith("X")]
    if cards != [line for line in (HV / "extracted.spice").read_text().splitlines() if line.startswith("X")]:
        raise ValueError("circuit differs from the foundry device cards")
    if sum(line.endswith(BYPASS_CARD) for line in cards) != BYPASS_UNITS:
        raise ValueError(f"expected {BYPASS_UNITS} reference bypass units")
    return {"gds_sha256": gds, "device_and_capacitance_netlist_sha256": CIRCUIT_SHA256}


def pairs():
    return routed.circuit_pairs(circuit_text().decode(), INVENTORY)


def deck(corner, screened=None):
    text = routed.deck(corner, "load", pairs=screened or pairs())
    plates = [f"meas tran {node}_max MAX v(xdut.{node}) from=0 to=24u" for node in PLATES]
    head, tail = text.split("\nlet end_time=", 1)
    return "\n".join([head, *plates, "let end_time=" + tail])


def read_case(corner, raw, screened):
    log = raw.decode()
    spec = deck(corner, screened)
    title = b"Circuit: " + spec.partition("\n")[0].lower().encode()
    if re.findall(rb"^Circuit:[^\r\n]*", raw, re.MULTILINE) != [title]:
        raise ValueError(f"{corner}: wrong log title")
    result = routed.read_case(corner, "load", log, pairs=screened)
    plates = compare.read_measurements(log, {f"{node}_max" for node in PLATES})
    peak = max(plates.values())
    return {**result, "plate_peak_v": {node: plates[f"{node}_max"] for node in PLATES},
            "plate_margin_v": LIMIT_V - peak, "d2_margin_pass": LIMIT_V - peak >= MARGIN_V,
            "load_a": 0.00025, "deck_sha256": sha256(spec.encode()).hexdigest(),
            "log_sha256": sha256(raw).hexdigest()}


def document(logs):
    screened = pairs()
    return {**inputs(), **WIRE, "engine": "ngspice 47", "pdk_model_hashes_on_submit_host": compare.ALL_MODEL_SHA,
            "results": {uid: read_case(uid.removeprefix("load-"), logs[uid], screened) for uid in sorted(logs)}}


def render(destination):
    inputs()
    folder = destination / "decks"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "charge_pump_hv.spice").write_bytes(circuit_text())
    screened = pairs()
    entries = [{"id": f"load-{c}", "text": deck(c, screened), "inputs": [], "outputs": [],
                "timeout_s": FLEET["timeout_s"]} for c in CORNERS]
    compare.render_deck_request(destination, entries, model_sha=compare.ALL_MODEL_SHA, **FLEET)


def collect(runs, output):
    model = circuit_text()
    sha, screened, logs = sha256(model).hexdigest(), pairs(), {}
    for run in runs:
        for unit in routed.read_report(run, CASES):
            spec = deck(unit["id"].removeprefix("load-"), screened).encode()
            logs[unit["id"]] = routed.read_unit(run, unit, spec, model, sha)
    if logs.keys() != CASES:
        raise ValueError(f"incomplete cases: {sorted(CASES - logs.keys())}")
    routed.publish(output, logs, json.dumps(document(logs), indent=2) + "\n", verify=check)


def check(directory=RESULTS):
    logs = {p.name.removesuffix(".log.gz"): gzip.decompress(p.read_bytes()) for p in directory.glob("*.log.gz")}
    if logs.keys() != CASES:
        raise ValueError("recorded case list differs")
    if document(logs) != json.loads((directory / "measurements.json").read_text()):
        raise ValueError("recorded inputs or measurements differ")
    print(f"Verified {len(CASES)} routed simulations against the GDS, circuit, decks and logs.")


def check_schematic(directory=HERE / "schematic"):
    """Bind the matrix record to the committed design and replay every row from its deck and archived log."""
    data = json.loads((directory / "hv-variant.json").read_text())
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
    print(f"Verified {len(data['records'])} schematic simulations against the netlist, decks and logs.")


def report(directory=RESULTS):
    print("| Corner | Plate peak (V) | Margin (mV) | Hold at 250 uA (V) | Settled (V) | Release peak (V) "
          "| Maximum (V) | Forward failures | Reverse failures |")
    print("| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for uid, r in json.loads((directory / "measurements.json").read_text())["results"].items():
        m = r["measurements"]
        print(f"| `{uid.removeprefix('load-')}` | {max(r['plate_peak_v'].values()):.5f} | "
              f"{r['plate_margin_v'] * 1e3:.1f} | {m['hold_min']:.5f}–{m['hold_max']:.5f} | "
              f"{m['settled_min']:.5f}–{m['settled_max']:.5f} | {m['release_peak']:.5f} | {m['all_max']:.5f} | "
              f"{r['forward_exceedances']} | {r['reverse_exceedances']} |")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("render").add_argument("directory", type=Path)
    reader = commands.add_parser("collect")
    reader.add_argument("runs", type=Path, nargs="+")
    reader.add_argument("--output", type=Path, required=True)
    commands.add_parser("check")
    commands.add_parser("report")
    args = parser.parse_args(argv)
    if args.command == "render":
        render(args.directory)
    elif args.command == "collect":
        collect(args.runs, args.output)
    elif args.command == "check":
        check()
        check_schematic()
    else:
        report()


if __name__ == "__main__":
    main()
