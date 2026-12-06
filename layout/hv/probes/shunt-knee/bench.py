"""Trace and repair the fast-hot hold miss of the landed pump (issue #271).

At `ff`, 125 C and 3.63 V a 4 us ammeter probe of the landed pump measures
7.80092-8.05627 V during the 250 uA hold, crossing the HV2 floor. This bench traces
the miss to the intermediate shunt and screens two repair circuits on the routed
bench's 24 us load deck. It covers six terminal pairs per MOSFET, every MIM plate,
both PNP polarities and every raised well:

- `diode`: a diode-connected `nfet_06v0`, the clamp finger's own geometry, under each
  of the 40 fingers of the stage-1 shunt. The clamp's gate must now rise one junction
  above the amplifier's resting output before it draws, so the shunt stops loading the
  tap while the tap is below its regulation level.
- `knee`: `diode`, and the tap's divider at 36:10 squares (4.6 x ref instead of 4.5).

`render` writes one fleet request per circuit; `collect` binds the runs to the GDS, the
circuits, the decks and the logs; `check` replays `results/` and the local probes of
`probes.json` against them.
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

_SPEC = importlib.util.spec_from_file_location("screen_corners_bench", HERE.parent / "screen-corners" / "bench.py")
screen = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = screen
_SPEC.loader.exec_module(screen)

compare, routed = screen.compare, screen.routed

#: The landed circuit: the routed macro with its eight-unit reference bypass.
LANDED = HERE.parent / "interconnect/capacitance.spice.gz"
RESULTS = HERE / "results"
PROBES = HERE / "probes"
#: The circuits this bench records, in the order the README tables them: name -> (diode, tap squares).
VARIANTS = {"diode": (True, 35), "knee": (True, 36)}
#: The four 3.63 V corners outside the sentinel set, as `../screen-corners` names them.
CORNERS = screen.CORNERS
#: The corner whose hold misses the HV2 floor on the landed macro, and the 24 us fleet cases: it, on each circuit.
MISSING = "ff_125c"
CASES = {f"load-{MISSING}-{name}" for name in VARIANTS}
#: The fleet settings of the routed bench: one unit per job, each under the 3600 s whole-job ceiling.
FLEET = dict(screen.FLEET)
MODEL_SHA = {**compare.MODEL_SHA, **compare.HV_MODEL_SHA}
CLAMP = re.compile(r"^XM\d+ v1 xsh1_gate vss vss nfet_06v0 (?P<geometry>L=\S+ W=\S+ AS=\S+ AD=\S+ PS=\S+ PD=\S+)$", re.MULTILINE)
TAP = "XR{n} v1 xsh1_fb vss ppolyf_u_1k_6p0 r_length={squares}U r_width=1U"
#: Zero-volt sources the trace probes insert: the two shunts, the stage-1 input and each upper stage's input.
AMMETERS = {
    "shunt1": (r"^(XM\d+ v1 xsh1_gate) vss vss nfet_06v0", r"\1 vsh1 vss nfet_06v0", 40, "VSH1 vsh1 vss 0"),
    "shunt2": (r"^(XM\d+ xsh2_cas xsh2_gate) vss vss nfet_10v0_asym", r"\1 xsh2_cs vss nfet_10v0_asym", 4,
               "VSH2 xsh2_cs vss 0"),
    "stage1": (r"^(XM\d+ c1[ab] c1[ba]) vdd vss nfet_06v0", r"\1 vdd1 vss nfet_06v0", 4, "VDD1 vdd1 vdd 0"),
    "stage2": (r"^(XM\d+ c2[ab] c1[ab]) v1 v2 pfet_10v0_asym", r"\1 v1s v2 pfet_10v0_asym", 16, "VV1S v1s v1 0"),
    "stage3": (r"^(XM\d+ c3[ab] c2[ab]) v2 vout pfet_10v0_asym", r"\1 v2s vout pfet_10v0_asym", 16, "VV2S v2s v2 0"),
}
CURRENTS = {"shunt1": "i(v.xdut.vsh1)", "shunt2": "i(v.xdut.vsh2)", "stage1": "i(v.xdut.vdd1)",
            "stage2": "i(v.xdut.vv1s)", "stage3": "i(v.xdut.vv2s)"}


def _sub(text, pattern, repl, count):
    text, hits = re.subn(pattern, repl, text, flags=re.MULTILINE)
    if hits != count:
        raise ValueError(f"circuit does not carry the expected {count} cards: {hits}")
    return text


def circuit_text(name="landed", ammeters=False):
    """The landed circuit with variant `name` (and its trace ammeters), as bytes.

    `landed` is the routed circuit itself. The diode cards take each clamp finger's own geometry, and the tap
    card keeps its width, so the record is bound to the landed layout's devices rather than to copies of them.
    """
    text = gzip.decompress(LANDED.read_bytes()).decode()
    if name != "landed" and name not in VARIANTS:
        raise ValueError(f"no circuit is recorded under {name}")
    diode, squares = VARIANTS.get(name, (False, 35))
    cards = []
    if diode:
        fingers = [m.group("geometry") for m in CLAMP.finditer(text)]
        if len(fingers) != 40:
            raise ValueError("landed circuit does not carry 40 stage-1 clamp fingers")
        text = _sub(text, AMMETERS["shunt1"][0], r"\1 xsh1_cs vss nfet_06v0", 40)
        diode_source = "vsh1" if ammeters else "vss"
        cards.extend(f"XD{index} xsh1_cs xsh1_cs {diode_source} vss nfet_06v0 {geometry}"
                     for index, geometry in enumerate(fingers))
    if ammeters:
        for key in ("shunt2", "stage1", "stage2", "stage3", "shunt1"):
            pattern, repl, count, source = AMMETERS[key]
            # The series diodes already return through vsh1 on a metered repair.
            if key != "shunt1" or not diode:
                text = _sub(text, pattern, repl, count)
            cards.append(source)
    if name == "knee":
        old = TAP.format(n="(\\d+)", squares="35")
        text, hits = re.subn(old, lambda m: TAP.format(n=m.group(1), squares=squares), text, flags=re.MULTILINE)
        if hits != 1:
            raise ValueError("landed circuit does not carry the 35:10 tap divider")
    body, ends = text.rstrip("\n").rsplit("\n", 1)
    if ends != ".ends charge_pump_hv":
        raise ValueError("landed circuit does not end in its top-level .ends")
    return ("\n".join([body, *cards, ends]) + "\n").encode()


def inventory(name="landed", ammeters=False):
    """Foundry MOS, MIM and PNP cards the circuit must carry."""
    return (267 + (40 if VARIANTS.get(name, (False,))[0] else 0), 151, 10)


@contextmanager
def circuit(name="landed", ammeters=False):
    """The routed bench on circuit `name`; the pairs it screens are read from that circuit."""
    restore = routed.NETLIST, routed.INVENTORY
    with tempfile.TemporaryDirectory() as tmp:
        variant = Path(tmp) / "capacitance.spice.gz"
        variant.write_bytes(gzip.compress(circuit_text(name, ammeters), mtime=0))
        routed.NETLIST, routed.INVENTORY = variant, inventory(name, ammeters)
        try:
            yield variant
        finally:
            routed.NETLIST, routed.INVENTORY = restore


def point(corner):
    return screen.point(corner)


def deck(corner, name="landed"):
    """The routed bench's load deck at `corner` on circuit `name`."""
    with circuit(name):
        return routed.deck(corner, "load", point=point(corner))


def write_request(destination, name, corners):
    entries = [{"id": f"load-{corner}-{name}", "text": deck(corner, name), "inputs": [], "outputs": [],
                "timeout_s": FLEET["timeout_s"]} for corner in corners]
    (destination / "decks").mkdir(parents=True, exist_ok=True)
    (destination / "decks/charge_pump_hv.spice").write_bytes(circuit_text(name))
    compare.render_deck_request(destination, entries, model_sha=MODEL_SHA, **FLEET)


def render(destination, only=None):
    """Write `destination/<name>/request.json`, the missing corner's load request per recorded circuit."""
    for name in VARIANTS:
        if only and name not in only:
            continue
        write_request(destination / name, name, ("ff_125c",))


def read_run(run, name):
    """Yield `(corner, raw log)` for every passed unit of the batch `run` on circuit `name`."""
    report = compare.load_deck_report(run)
    if report["backend"] != "batch":
        raise ValueError("a batch fleet report is required")
    model = circuit_text(name)
    sha = sha256(model).hexdigest()
    for unit in report["units"]:
        corner = unit["id"].removeprefix("load-").removesuffix(f"-{name}")
        if unit["id"] != f"load-{corner}-{name}" or corner not in CORNERS:
            raise ValueError(f"unknown unit {unit['id']}")
        if unit["status"] != "pass":
            continue
        yield corner, routed.read_unit(run, unit, deck(corner, name).encode(), model, sha)


def input_hashes():
    hashes = routed.input_hashes()
    return {"gds_sha256": hashes["gds_sha256"], "landed_device_and_capacitance_netlist_sha256": hashes["device_and_capacitance_netlist_sha256"],
            "device_and_capacitance_netlist_sha256": {name: sha256(circuit_text(name)).hexdigest() for name in VARIANTS}}


def environment():
    return {"wire_resistance": "ideal", "wire_capacitance_corner": "nominal", "engine": "ngspice 47",
            "pdk_model_hashes_on_submit_host": MODEL_SHA,
            "corners": {name: list(values) for name, values in CORNERS.items()},
            "circuits": {name: list(values) for name, values in VARIANTS.items()}}


def score(uid, raw):
    """The routed bench's reading of one load log, with the hashes of its deck and circuit."""
    corner, name = uid.removeprefix("load-").rsplit("-", 1)
    with circuit(name):
        return {**routed.read_case(corner, "load", raw.decode()),
                "deck_sha256": sha256(deck(corner, name).encode()).hexdigest(),
                "log_sha256": sha256(raw).hexdigest()}


def collect(runs, output):
    """Collect one fleet run per recorded circuit, `{name: run directory}`, into `output`."""
    logs = {}
    for name, run in sorted(runs.items()):
        if name not in VARIANTS:
            raise ValueError(f"no circuit is recorded under {name}")
        for corner, raw in read_run(run, name):
            logs[f"load-{corner}-{name}"] = raw
    if logs.keys() != CASES:
        raise ValueError(f"incomplete cases: {sorted(CASES - logs.keys())}")
    document = {**input_hashes(), **environment(), "screen": "load",
                "results": {uid: score(uid, raw) for uid, raw in sorted(logs.items())}}
    routed.publish(output, logs, json.dumps(document, indent=2) + "\n",
                   verify=lambda staged: check(staged, input_hashes(), document))


def check(directory=None, expected_inputs=None, expected=None):
    """Replay the archived load logs of `directory` against the GDS, the circuits, the decks and the logs."""
    directory = RESULTS if directory is None else directory
    expected_inputs = input_hashes() if expected_inputs is None else expected_inputs
    document = json.loads((directory / "measurements.json").read_text()) if expected is None else expected
    if (any(document.get(k) != v for k, v in {**expected_inputs, **environment()}.items())
            or document["engine"] != "ngspice 47" or set(document["results"]) != CASES):
        raise ValueError("recorded inputs or case list differ")
    for uid, recorded in document["results"].items():
        measured = score(uid, gzip.decompress((directory / f"{uid}.log.gz").read_bytes()))
        if measured != recorded:
            raise ValueError(f"{uid}: archived log, deck or measurements differ")
    print(f"Verified {len(CASES)} routed simulations against the GDS, model, decks and logs.")
    for uid, row in sorted(document["results"].items()):
        m = row["measurements"]
        print(f"{uid}: hold {m['hold_min']:.5f}-{m['hold_max']:.5f} V, settled {m['settled_min']:.5f}-{m['settled_max']:.5f} V, "
              f"maximum {m['all_max']:.5f} V, {row['reverse_exceedances']} reverse exceedances")



# ------------------------------------------------------------------ local probes

#: A 4 us local probe: start-up, one microsecond at zero load, two at the load. About four minutes per corner.
PROBE_TIMELINE = {"en_edge_s": (100e-9, 102e-9), "load_on_s": 2e-6, "load_off_s": 4e-6, "step": "0.5n"}
PROBE_NODES = ("out", "xdut.v1", "xdut.v2", "xdut.c1a", "xdut.c2a", "xdut.c3a", "xdut.clka", "xdut.vr", "xdut.ref",
               "xdut.xsh1_gate", "xdut.xsh2_gate")
#: The figure each probe reads, with the window it is read over: the settled hold, the idle microsecond before it.
PROBE_KEYS = {
    **{key: "v(out)" for key in ("hold_min", "hold_max", "settled_min", "settled_max", "idle_min", "idle_max")},
    "settled_v1_min": "v(xdut.v1)", "settled_v1_max": "v(xdut.v1)", "settled_v2_min": "v(xdut.v2)",
    "settled_v2_max": "v(xdut.v2)", "idle_v1_min": "v(xdut.v1)", "idle_v1_max": "v(xdut.v1)",
    "idle_v2_min": "v(xdut.v2)", "idle_v2_max": "v(xdut.v2)", "vr_min": "v(xdut.vr)", "vr_max": "v(xdut.vr)",
    "c1a_min": "v(xdut.c1a)", "c1a_max": "v(xdut.c1a)", "c2a_min": "v(xdut.c2a)", "c2a_max": "v(xdut.c2a)",
    "c3a_min": "v(xdut.c3a)", "c3a_max": "v(xdut.c3a)", "tap_gate_avg": "v(xdut.xsh1_gate)",
    "out_gate_avg": "v(xdut.xsh2_gate)",
}
#: Whole hold for the `hold_` figures (the load is on from 2 to 4 us), the last microsecond of it for the rest,
#: the idle microsecond before the load for the `idle_` figures.
PROBE_WINDOWS = {
    **{key: (1e-6, 2e-6) for key in ("idle_min", "idle_max", "idle_v1_min", "idle_v1_max", "idle_v2_min", "idle_v2_max")},
    "hold_min": (2e-6, 4e-6), "hold_max": (2e-6, 4e-6),
}
PROBE_WINDOWS.update({key: (3e-6, 4e-6) for key in PROBE_KEYS if key not in PROBE_WINDOWS})


def _measure(name, expr, window, kind):
    return f"meas tran {name} {kind} {expr} from={window[0]:g} to={window[1]:g}"


def probe_deck(point, name="landed", ammeters=False):
    """The load deck of a 4 us probe at `point` on circuit `name`, reading `PROBE_KEYS` and every ammeter."""
    pairs = routed.circuit_pairs(circuit_text(name, ammeters).decode(), inventory(name, ammeters))
    on, off = PROBE_TIMELINE["en_edge_s"]
    start, stop, step = PROBE_TIMELINE["load_on_s"], PROBE_TIMELINE["load_off_s"], PROBE_TIMELINE["step"]
    lines = [*compare.header(point, probe_id(point, name, ammeters)), '.include "charge_pump_hv.spice"', routed.DUT,
             f"vinput vdd 0 {point.vin:g}",
             f"ven en 0 pwl(0 0 {on:g} 0 {off:g} {point.vin:g})",
             f"iload out 0 pwl(0 0 {start:g} 0 {start + 1e-9:g} 250u {stop:g} 250u {stop + 1e-9:g} 0)",
             ".control", "set num_threads=1", "set numdgt=10",
             "save " + " ".join([*sorted({f"v({n})" for n in PROBE_NODES} | {f"v({n})" for p in pairs.pairs for n in p if n != "0"}),
                                 "i(vinput)", *([CURRENTS[key] for key in AMMETERS] if ammeters else [])]),
             f"tran {step} {stop:g} 0 {step}"]
    for key, expr in PROBE_KEYS.items():
        lines.append(_measure(key, expr, PROBE_WINDOWS[key], "AVG" if key.endswith("_avg") else
                              ("MIN" if key.endswith("_min") else "MAX")))
    lines.append("meas tran period TRIG v(xdut.clka) VAL=1.3 RISE=2 TD=3u TARG v(xdut.clka) VAL=1.3 RISE=22 TD=3u")
    lines.append(_measure("input_a", "i(vinput)", (3e-6, 4e-6), "AVG"))
    for key in (AMMETERS if ammeters else ()):
        for kind in ("MIN", "AVG", "MAX"):
            lines.append(_measure(f"{key}_{kind.lower()}", CURRENTS[key], (3e-6, 4e-6), kind))
    return "\n".join([*lines, "let end_time = vecmax(time)", "print end_time", "quit", ".endc", ".end", ""])


def probe_keys(ammeters=False):
    return {"end_time", "period", "input_a", *PROBE_KEYS,
            *({f"{key}_{kind}" for key in AMMETERS for kind in ("min", "avg", "max")} if ammeters else set())}


def read_probe(log, ammeters=False):
    """The figures of one probe log; the transient must have run to its end."""
    values = compare.read_measurements(log, probe_keys(ammeters))
    if values["end_time"] != PROBE_TIMELINE["load_off_s"]:
        raise ValueError("incomplete probe transient")
    return {key: value for key, value in values.items() if key != "end_time"}


def probe_id(point, name, ammeters):
    return f"probe-{point.slug(*[name, 'ammeters' if ammeters else 'plain'])}"


def run_probes(destination, plan, workers=2):
    """Run `(point, circuit, ammeters)` probes locally, two at a time, into `destination/<id>/`."""
    import os
    from concurrent.futures import ThreadPoolExecutor
    install = compare.verify_pdk(MODEL_SHA)
    env = dict(os.environ, PDK_ROOT=str(install.path.parent))

    def run(item):
        point, name, ammeters = item
        uid = probe_id(point, name, ammeters)
        folder = Path(destination) / uid
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "charge_pump_hv.spice").write_bytes(circuit_text(name, ammeters))
        (folder / "deck.cir").write_text(probe_deck(point, name, ammeters))
        (folder / "log.txt").write_text(compare.run_spice((folder / "deck.cir").read_text(), folder, "ngspice",
                                                          label=uid, env=env))
        return uid

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for uid in pool.map(run, plan):
            print(uid)


def _publish(output, files, document, verify=None):
    """Expose `files` and `document` as `output/measurements.json` by one rename, after `verify` accepts the staging."""
    output = Path(output)
    if output.exists():
        raise ValueError(f"output already exists: {output}")
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        staged = Path(tmp) / output.name
        staged.mkdir()
        for name, blob in files.items():
            (staged / name).write_bytes(gzip.compress(blob, mtime=0))
        (staged / "measurements.json").write_text(document)
        if verify is not None:
            verify(staged)
        staged.rename(output)


def verified_probe(point, name, ammeters, circuit, deck, raw):
    """Check the run identity in ngspice's title before reading any measurements."""
    uid = probe_id(point, name, ammeters)
    expected = probe_deck(point, name, ammeters).encode()
    title, body = expected.split(b"\n", 1)
    # The original twelve decks named only the point in their title. Accept those
    # exact archived logs under their recorded IDs. Every new run prints its full ID.
    if deck != expected:
        original = compare.header(point, "probe")[0].encode()
        if deck != original + b"\n" + body:
            raise ValueError(f"{uid}: probe deck differs")
        archived = json.loads((HERE / "legacy-probe-log-hashes.json").read_text())
        if sha256(raw).hexdigest() != archived.get(uid):
            raise ValueError(f"{uid}: unrecognized legacy probe log")
        title = original
    titles = re.findall(rb"^Circuit: ([^\r\n]+)", raw, re.MULTILINE)
    if titles != [title.lower()] or circuit != circuit_text(name, ammeters):
        raise ValueError(f"{uid}: probe circuit or log identity differs")
    return read_probe(raw.decode(), ammeters)


def collect_probes_folders(folders, output):
    """Bind the probe `folders` into `output`: its document and the compressed deck, circuit and log of each."""
    rows, files = {}, {}
    for folder in map(Path, folders):
        if not (folder / "log.txt").exists():
            continue
        match = re.fullmatch(r"probe-(.+V)_(\w+?)_(ammeters|plain)", folder.name)
        if match is None:
            raise ValueError(f"probe folder {folder.name} is not named after a point, a circuit and its ammeters")
        point, name, ammeters = compare.Point.parse(match.group(1).replace("_", "/")), match.group(2), match.group(3) == "ammeters"
        if name != "landed" and name not in VARIANTS:
            raise ValueError(f"no circuit is recorded under {name}")
        circuit, deck = (folder / "charge_pump_hv.spice").read_bytes(), (folder / "deck.cir").read_bytes()
        raw = (folder / "log.txt").read_bytes()
        if folder.name != probe_id(point, name, ammeters):
            raise ValueError(f"{folder.name}: noncanonical probe ID")
        if folder.name in rows:
            raise ValueError(f"probe {folder.name} is collected twice")
        rows[folder.name] = {"id": folder.name, "circuit": name, "ammeters": ammeters, "point": point.key(),
                             "deck_sha256": sha256(deck).hexdigest(), "log_sha256": sha256(raw).hexdigest(),
                             "circuit_sha256": sha256(circuit).hexdigest(),
                             "measurements": verified_probe(point, name, ammeters, circuit, deck, raw)}
        for suffix, blob in (("cir", deck), ("log", raw), ("spice", circuit)):
            files[f"{folder.name}.{suffix}.gz"] = blob
    if not rows:
        raise ValueError("no probes to collect")
    document = {"engine": "ngspice 47",
                "timeline": {k: (list(v) if isinstance(v, tuple) else v) for k, v in PROBE_TIMELINE.items()},
                "load_a": 250e-6, "circuits": {name: list(values) for name, values in VARIANTS.items()},
                "probes": [rows[key] for key in sorted(rows)]}
    _publish(output, files, json.dumps(document, indent=2) + "\n", verify=lambda staged: check_probes(staged, document))


def check_probes(directory=None, expected=None):
    """Replay the archived probe logs of `directory` against the circuits and the decks."""
    # Tie the source of the regenerated (including metered) circuits to the GDS and extraction receipt.
    routed.input_hashes()
    directory = PROBES if directory is None else directory
    document = json.loads((directory / "measurements.json").read_text()) if expected is None else expected
    if (document["engine"] != "ngspice 47" or document["load_a"] != 250e-6
            or document["circuits"] != {name: list(values) for name, values in VARIANTS.items()}
            or document["timeline"] != {k: (list(v) if isinstance(v, tuple) else v) for k, v in PROBE_TIMELINE.items()}):
        raise ValueError("recorded inputs or probe list differ")
    for row in document["probes"]:
        point, name, ammeters = compare.Point.parse(row["point"]), row["circuit"], row["ammeters"]
        if row["id"] != probe_id(point, name, ammeters):
            raise ValueError(f"{row['id']}: probe ID differs from the recorded run")
        circuit = gzip.decompress((directory / f"{row['id']}.spice.gz").read_bytes())
        deck = gzip.decompress((directory / f"{row['id']}.cir.gz").read_bytes())
        raw = gzip.decompress((directory / f"{row['id']}.log.gz").read_bytes())
        if (sha256(circuit).hexdigest() != row["circuit_sha256"]
                or sha256(deck).hexdigest() != row["deck_sha256"] or sha256(raw).hexdigest() != row["log_sha256"]):
            raise ValueError(f"{row['id']}: archived circuit, deck or log differs")
        if verified_probe(point, name, ammeters, circuit, deck, raw) != row["measurements"]:
            raise ValueError(f"{row['id']}: archived log does not replay the recorded figures")
    print(f"Verified {len(document['probes'])} local probes against the circuits, decks and logs.")


def plan_of(items):
    plan = []
    for item in items:
        circuit_name, key = item.split("@")
        ammeters = circuit_name.endswith("+ammeters")
        name = circuit_name.removesuffix("+ammeters")
        if name != "landed" and name not in VARIANTS:
            raise ValueError(f"no circuit is recorded under {name}")
        corner = point(key) if key in screen.SCREENED else compare.Point.parse(key)
        plan.append((corner, name, ammeters))
    return plan


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    maker = commands.add_parser("render", help="write one fleet request per recorded circuit")
    maker.add_argument("directory", type=Path)
    maker.add_argument("--only", action="append", default=[])
    reader = commands.add_parser("collect", help="collect one run per recorded circuit")
    reader.add_argument("runs", type=Path, nargs="*")
    reader.add_argument("--output", type=Path, required=True)
    prober = commands.add_parser("probe", help="run 4 us local probes, two at a time")
    prober.add_argument("destination", type=Path)
    prober.add_argument("--item", action="append", required=True, help="CIRCUIT[@ammeters]@CORNER, e.g. knee@ff_125c")
    binder = commands.add_parser("collect-probes", help="bind a probe directory into probes/")
    binder.add_argument("runs", type=Path, nargs="+")
    binder.add_argument("--output", type=Path, required=True)
    commands.add_parser("check", help="replay results/ and probes/ against the circuits, decks and logs")
    args = parser.parse_args(argv)
    if args.command == "render":
        render(args.directory, args.only)
    elif args.command == "collect":
        runs = {}
        for run in args.runs:
            if run.name not in VARIANTS:
                raise ValueError(f"run directory {run} is not named after a recorded circuit")
            runs[run.name] = run
        collect(runs, args.output)
    elif args.command == "probe":
        run_probes(args.destination, plan_of(args.item))
    elif args.command == "collect-probes":
        folders = [folder for run in args.runs for folder in sorted(Path(run).iterdir())]
        collect_probes_folders(folders, args.output)
    else:
        check()
        if PROBES.exists():
            check_probes()


if __name__ == "__main__":
    main()
