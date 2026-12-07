"""Nine-corner 250 uA load screen of the stage-1 shunt repair candidate (issue #271).

The candidate is the `knee` circuit of layout/hv/probes/shunt-knee, generated and laid out
(README.md). This bench pairs it with the landed macro on the same footing: the routed bench's
24 us load deck on each circuit's foundry device cards at the five sentinels and the four added
3.63 V corners. It covers six terminal pairs per MOSFET, every MIM plate, both PNP polarities and
every raised well. Conductors are ideal and each circuit carries the schematic's five wiring and
plate estimates: no routed capacitance is in either, so the pair isolates what the repair moves.

`render` writes the fleet request of one circuit; `collect` binds a fleet run to its GDS, its circuit,
the decks and the logs; `check` replays `corners/` and `control/` against them.
"""

import argparse
import gzip
import importlib.util
import json
import re
import sys
import tempfile
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
HV = HERE.parents[1]

_SPEC = importlib.util.spec_from_file_location(
    "shunt_knee_bench", HERE.parents[1] / "probes" / "shunt-knee" / "bench.py")
knee = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = knee
_SPEC.loader.exec_module(knee)

screen, routed, compare = knee.screen, knee.routed, knee.compare

#: Each circuit's device extraction beside the directory holding its GDS and the receipts that verified
#: it, then the foundry MOS, MIM and PNP cards it must carry: the landed macro's 267 MOS, and its 40 diode
#: fingers on the candidate.
CIRCUITS = {
    "candidate": (HERE / "extracted.spice", HERE, (307, 151, 10)),
    "landed": (HV / "extracted.spice", HV, (267, 151, 10)),
}
#: Where each circuit's record lives, and the prefix of its unit ids.
RESULTS = {"candidate": HERE / "corners", "landed": HERE / "control"}
PREFIX = {"candidate": "load", "landed": "control"}
#: The nine corners spec/0004 screens once the four added ones join the five sentinels.
SCREENED = screen.SCREENED
FLEET = dict(screen.FLEET)


def unit_id(corner, name):
    return f"{PREFIX[name]}-{corner}"


def cases(name):
    return {unit_id(corner, name) for corner in SCREENED}


def circuit_text(name):
    return CIRCUITS[name][0].read_bytes()


@contextmanager
def circuit(name):
    """The routed bench on the device-extracted circuit `name`."""
    restore = routed.NETLIST, routed.INVENTORY
    with tempfile.TemporaryDirectory() as tmp:
        variant = Path(tmp) / "extracted.spice.gz"
        variant.write_bytes(gzip.compress(circuit_text(name), mtime=0))
        routed.NETLIST, routed.INVENTORY = variant, CIRCUITS[name][2]
        try:
            yield variant
        finally:
            routed.NETLIST, routed.INVENTORY = restore


def point(corner):
    return screen.point(corner)


#: SHA-256 of each of the 18 logs archived before decks carried their own identity, by unit id. Their decks
#: printed only the corner's title, so these exact logs are accepted under their recorded ids and no others.
LEGACY = json.loads((HERE / "legacy-log-hashes.json").read_text())


def legacy_deck(corner, name="candidate"):
    """The deck the 18 archived logs ran: the routed bench's load deck, titled by corner alone."""
    with circuit(name):
        return routed.deck(corner, "load", point=point(corner))


def deck(corner, name="candidate"):
    """The load deck at `corner` on the device-extracted circuit `name`, its title naming the experiment,
    the unit and the circuit input, so ngspice's printed title identifies the run."""
    head, body = legacy_deck(corner, name).split("\n", 1)
    tag = f"shunt-knee {unit_id(corner, name)} circuit {sha256(circuit_text(name)).hexdigest()[:16]}"
    return f"{head} | {tag}\n{body}"


def input_hashes():
    """Each circuit's GDS and device-extracted circuit, bound to the receipts that verified them."""
    hashes = {}
    for name, (netlist, folder, _) in CIRCUITS.items():
        record, verification, electrical = (json.loads((folder / f"{stem}.json").read_text())
                                            for stem in ("record", "verification", "electrical"))
        gds_sha = sha256((folder / "charge_pump_hv.gds").read_bytes()).hexdigest()
        circuit_sha = sha256(netlist.read_bytes()).hexdigest()
        if (record["gds_sha256"] != gds_sha or verification["gds_sha256"] != gds_sha
                or electrical["gds_sha256"] != gds_sha
                or electrical["extracted_device_netlist_sha256"] != circuit_sha):
            raise ValueError(f"{name}: GDS or device-extracted circuit differs from the receipts that verified it")
        hashes.update({f"{name}_gds_sha256": gds_sha, f"{name}_device_netlist_sha256": circuit_sha})
    return hashes


def environment(name):
    return {"wire_resistance": "ideal", "wire_capacitance": "schematic estimates", "engine": "ngspice 47",
            "pdk_model_hashes_on_submit_host": knee.MODEL_SHA,
            "corners": {corner: list(values) for corner, values in SCREENED.items()}}


def render(destination, name="candidate"):
    """Write `destination/request.json`: the nine corners' load request on the device-extracted circuit `name`."""
    destination = Path(destination)
    (destination / "decks").mkdir(parents=True, exist_ok=True)
    (destination / "decks/charge_pump_hv.spice").write_bytes(circuit_text(name))
    entries = [{"id": unit_id(corner, name), "text": deck(corner, name), "inputs": [], "outputs": [],
                "timeout_s": FLEET["timeout_s"]} for corner in SCREENED]
    compare.render_deck_request(destination, entries, model_sha=knee.MODEL_SHA, **FLEET)


def read_run(run, name):
    """Yield the unit id, verified deck bytes and raw log for each passed unit of the batch."""
    report = compare.load_deck_report(run)
    if report["backend"] != "batch":
        raise ValueError("a batch fleet report is required")
    model = circuit_text(name)
    sha = sha256(model).hexdigest()
    for unit in report["units"]:
        corner = unit["id"].removeprefix(f"{PREFIX[name]}-")
        if unit["id"] != unit_id(corner, name) or corner not in SCREENED:
            raise ValueError(f"unknown unit {unit['id']}")
        if unit["status"] != "pass":
            continue
        spec = deck(corner, name).encode()
        raw = routed.read_unit(run, unit, spec, model, sha)
        yield unit["id"], spec, raw


#: Node pairs whose maxima the record quotes beside the hold: the two stage-1 flying plates and the tap, each to
#: ground. The plates are the gate of one stage-1 switch and the drain of the other, the 6.0 V class nodes the
#: repair's higher tap level reaches.
QUOTED = {"stage1_plate_peak_v": (("xdut.c1a", "0"), ("xdut.c1b", "0")), "tap_peak_v": (("xdut.v1", "0"),)}


def verify_identity(uid, raw, expected_deck):
    """Require the title of the expected deck and the measured pair inventory of the circuit."""
    expected = expected_deck.split(b"\n", 1)[0].removeprefix(b"* ").lower()
    titles = re.findall(rb"^Circuit: \* ([^\r\n]+)", raw, re.MULTILINE)
    if titles != [expected]:
        raise ValueError(f"{uid}: expected deck title {expected!r}, found {titles}")
    wanted = {f"pair{index}_max" for index in range(len(routed.physical_pairs().pairs))}
    found = {n.decode() for n in re.findall(rb"^(pair\d+_max)\s*=", raw, re.MULTILINE)}
    if found != wanted:
        raise ValueError(f"{uid}: log measures a different circuit's terminal pairs")


def score(uid, raw, name="candidate", *, expected_deck=None):
    """Score against the verified batch deck, or reconstruct the deck for standalone log replay."""
    corner = uid.removeprefix(f"{PREFIX[name]}-")
    log_sha = sha256(raw).hexdigest()
    if expected_deck is None:
        render_deck = legacy_deck if log_sha == LEGACY.get(uid) else deck
        expected_deck = render_deck(corner, name).encode()
    with circuit(name):
        verify_identity(uid, raw, expected_deck)
        result = {**routed.read_case(corner, "load", raw.decode()),
                  "deck_sha256": sha256(expected_deck).hexdigest(), "log_sha256": log_sha}
        pairs = {frozenset(pair): f"pair{index}_max" for index, pair in enumerate(routed.physical_pairs().pairs)}
        for key, nodes in QUOTED.items():
            keys = {pairs[frozenset(node)] for node in nodes}
            result[key] = max(compare.read_measurements(raw.decode(), keys).values())
        return result


def collect(run, output, name="candidate"):
    """Bind the fleet `run` on circuit `name` into `output`, published only after `check` accepts it as staged."""
    logs, results = {}, {}
    for uid, spec, raw in read_run(run, name):
        results[uid] = score(uid, raw, name, expected_deck=spec)
        logs[uid] = raw
    if logs.keys() != cases(name):
        raise ValueError(f"incomplete cases: {sorted(cases(name) - logs.keys())}")
    document = {**input_hashes(), **environment(name), "screen": "load", "circuit": name,
                "results": dict(sorted(results.items()))}
    routed.publish(output, logs, json.dumps(document, indent=2) + "\n",
                   verify=lambda staged: check(name, staged, document))


def check(name="candidate", directory=None, expected=None):
    """Replay the archived load logs of circuit `name` against its GDS, circuit, the decks and the logs."""
    directory = RESULTS[name] if directory is None else directory
    document = json.loads((directory / "measurements.json").read_text()) if expected is None else expected
    if (any(document.get(k) != v for k, v in {**input_hashes(), **environment(name), "circuit": name}.items())
            or document["engine"] != "ngspice 47" or set(document["results"]) != cases(name)):
        raise ValueError("recorded inputs or case list differ")
    for uid, recorded in document["results"].items():
        measured = score(uid, gzip.decompress((directory / f"{uid}.log.gz").read_bytes()), name)
        if measured != recorded:
            raise ValueError(f"{uid}: archived log, deck or measurements differ")
    print(f"Verified {len(cases(name))} device-extracted {name} simulations against the GDS, circuit, model, "
          "decks and logs.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    maker = commands.add_parser("render", help="write the nine corners' fleet request")
    maker.add_argument("directory", type=Path)
    maker.add_argument("--circuit", choices=tuple(CIRCUITS), default="candidate")
    reader = commands.add_parser("collect", help="bind a fleet run into the circuit's record")
    reader.add_argument("run", type=Path)
    reader.add_argument("--output", type=Path, required=True)
    reader.add_argument("--circuit", choices=tuple(CIRCUITS), default="candidate")
    commands.add_parser("check", help="replay corners/ and control/ against their circuits, decks and logs")
    args = parser.parse_args(argv)
    if args.command == "render":
        render(args.directory, args.circuit)
    elif args.command == "collect":
        collect(args.run, args.output, args.circuit)
    else:
        for name in CIRCUITS:
            check(name)


if __name__ == "__main__":
    main()
