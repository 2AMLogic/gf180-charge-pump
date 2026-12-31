"""HV8 cold start from an unpowered circuit, at the five sentinels (issue #422).

Four circuits run the same ten cases (EN low, zero load, 10 us, 0.2 ns):

* ``baseline``: the 64-unit schematic before the clock change (the released ``design/charge_pump_hv.spice``);
* ``baseline_extracted``: the corresponding 64-unit foundry device cards and routed capacitance;
* ``schematic``: the candidate under this probe's ``design/``;
* ``extracted``: the foundry device cards and routed capacitance of the changed layout
  (``capacitance.spice.gz``). Its conductors are ideal: no wire resistance is modelled.

Each case is one of two initial supply conditions:

* ``ramp``: DC operating point at VIN = 0 V, then VIN rises linearly to its value in 100 ns;
* ``uic``: VIN is at its value from t = 0 and the transient starts from ``uic`` initial conditions.

Every deck screens every MOS terminal pair, MIM plate, bipolar and well over the whole transient.

    python3 bench.py render DIR
    klt sim DIR/request.json --backend batch --wait-for-capacity 600 -o DIR/run --report-out DIR/run/report.json
    python3 bench.py collect DIR/run [MORE_RUNS...]
    python3 bench.py check          # replay the archived logs against measurements.json and the netlist hashes
    python3 bench.py check-probe    # replay the single local extracted high_cold/uic probe

The ``routed`` set re-runs, on the changed layout's extraction, the loaded 250 uA transient at the nine corners
(HV2 and HV3), the five zero-load enable times (HV4) and the five charged-output disables (HV8), plus matched pre-change load and disable controls, using
the decks of ``../routed-corners``; ``render-routed``, ``collect-routed`` and ``check-routed`` are its three commands.
"""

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
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT / "sim/hv-variant"))
sys.path.insert(0, str(ROOT / "sim"))
sys.path.insert(0, str(HERE))
import active_load  # noqa: E402
from harness.archived_hv import LIVE, load_compare, replay_schematic  # noqa: E402

_SPEC = importlib.util.spec_from_file_location("routed_corners_bench", HERE.parent / "routed-corners/bench.py")
routed = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(routed)

# Use the normal matrix renderer in an isolated module. Its collector hashes
# this candidate generator and writes only under the experiment.
compare = load_compare(HERE, source=LIVE)
compare.RECORD = HERE / "schematic/hv-variant.json"
compare.LOGS = compare.RECORD.parent / "logs"

RECORD = HERE / "measurements.json"
LOGS = HERE / "logs"
PROBE = HERE / "combined-high-cold-uic"
PRIOR_PROBE = HERE / "high-cold-uic"
BASELINE = HERE.parent / "bypass64"
CAPACITANCE_SOURCE = HERE / "capacitance.source.json"
NETLISTS = {
    "baseline": ROOT / "design/charge_pump_hv.spice",
    "baseline_extracted": BASELINE / "capacitance.spice.gz",
    "schematic": HERE / "design/charge_pump_hv.spice",
    "extracted": HERE / "capacitance.spice.gz",
}
CASES = ("ramp", "uic")
RAMP_S = 1e-7
TSTOP_S = 1e-5
MEASURED = ("end_time", "idle_min", "idle_max", "vout_9p5us", "all_max")


def netlist_bytes(circuit):
    data = NETLISTS[circuit].read_bytes()
    return gzip.decompress(data) if NETLISTS[circuit].suffix == ".gz" else data


@contextmanager
def circuit_netlist(circuit, model=None):
    """Point the shared deck builder at ``circuit``'s netlist, staged as ``<circuit>.spice``."""
    saved = compare.DESIGN_NETLIST
    with tempfile.TemporaryDirectory() as tmp:
        compare.DESIGN_NETLIST = Path(tmp) / f"{circuit}.spice"
        compare.DESIGN_NETLIST.write_bytes(netlist_bytes(circuit) if model is None else model)
        try:
            yield compare.DESIGN_NETLIST
        finally:
            compare.DESIGN_NETLIST = saved


def units(circuits=NETLISTS):
    for circuit in circuits:
        for sentinel in compare.SENTINELS:
            for case in CASES:
                yield f"{circuit}-{sentinel}-{case}", circuit, sentinel, case


def build_deck(circuit, sentinel, case, *, model=None):
    """The sentinel's ``en_low`` deck, cut at 10 us, with the supply's initial condition replaced."""
    timeline = {**compare.EN_LOW_TIMELINE, "tstop_s": TSTOP_S}
    with circuit_netlist(circuit, model):
        deck, pairs, *_ = compare.build_deck(sentinel, "en_low", 0.0, timeline)
    vin = compare.Point(*compare.SENTINELS[sentinel]).vin
    supply = f"vinput vdd 0 {vin:g}\n"
    tran = f"tran 0.2n {TSTOP_S:g} 0 0.2n"
    if deck.count(supply) != 1 or deck.count(tran) != 1 or deck.count("quit\n") != 1:
        raise ValueError("the en_low deck no longer has the lines this bench replaces")
    if case == "ramp":
        deck = deck.replace(supply, f"vinput vdd 0 pwl(0 0 {RAMP_S:g} {vin:g})\n")
    else:
        deck = deck.replace(tran, f"{tran} uic")
    # Only the 0.5-10 us window of this deck is read; drop the recovery measures of the longer timeline.
    lines = [line for line in deck.splitlines() if " recovery_out_" not in line]
    deck = "\n".join(lines) + "\n"
    return deck.replace("quit\n", "meas tran vout_9p5us FIND v(out) AT=9.5u\nquit\n"), pairs


def instance_exceedances(pairs, values):
    """Screen every physical instance using the same HV limits as the schematic matrix."""
    drain = compare.S6_BOUNDS["10v0_asym_drain"]
    gate = compare.S6_BOUNDS["10v0_asym_gate"]
    return compare.score_stress(
        pairs, values, {**compare.S6, "10v0_asym": gate}, families=compare.FAMILIES,
        label_bounds={"10v0_asym": dict.fromkeys(("ds", "db"), drain)},
        well_bounds=compare.WELL_BOUND, all_instances=True,
    )["exceedances"]


def read(circuit, sentinel, case, log, *, model=None):
    deck, pairs = build_deck(circuit, sentinel, case, model=model)
    values = compare.read_measurements(log, {*MEASURED, *pairs.keys})
    if values["end_time"] < TSTOP_S * (1 - 1e-6):
        raise ValueError(f"{circuit}-{sentinel}-{case}: the transient stopped at {values['end_time']:g} s")
    exceedances = instance_exceedances(pairs, values)
    return {
        "deck_sha256": sha256(deck.encode()).hexdigest(),
        "log_sha256": sha256(log.encode()).hexdigest(),
        "measurements": {key: values[key] for key in MEASURED},
        "hv8_voltage_pass": values["idle_max"] <= compare.OFF_MAX_V,
        "hv6_clean": not exceedances,
        "exceedances": exceedances,
    }


def extracted_stream(model, *, archive=None):
    source_path = CAPACITANCE_SOURCE if archive is None else archive / "capacitance.source.json"
    layout = HERE if archive is None else archive
    model_key = "netlist_sha256"
    if archive == BASELINE:
        layout = HERE.parents[1]
        source_path = archive / "results/measurements.json"
        model_key = "device_and_capacitance_netlist_sha256"
    source = json.loads(source_path.read_text(), object_pairs_hook=compare.no_duplicate_keys)
    gds_sha = sha256((layout / "charge_pump_hv.gds").read_bytes()).hexdigest()
    if (gds_sha, sha256(model).hexdigest()) != (source["gds_sha256"], source[model_key]):
        raise ValueError("routed capacitance and current GDS do not match the extraction record")
    return gds_sha


def check_schematic_streams():
    """A cold-start grid compares the schematics used to build these two GDS files."""
    for name, layout in (("baseline", HERE.parents[1]), ("schematic", HERE)):
        record = json.loads((layout / "record.json").read_text())
        if (record["netlist_sha256"] != sha256(netlist_bytes(name)).hexdigest()
                or record["gds_sha256"] != sha256((layout / "charge_pump_hv.gds").read_bytes()).hexdigest()):
            raise ValueError(f"{name}: schematic and layout differ from the build record")


def cold_hashes():
    return {name: sha256(netlist_bytes(name)).hexdigest() for name in NETLISTS}


def extracted_names():
    names = json.loads((HERE / "device-names.json").read_text(), object_pairs_hook=compare.no_duplicate_keys)
    for circuit, data in names.items():
        if sha256(netlist_bytes(circuit)).hexdigest() != data["netlist_sha256"]:
            raise ValueError(f"{circuit}: LVS device names belong to another circuit")
    return {key: data["instances"] for key, data in names.items()}


def stress_added(baseline, candidate, names=None):
    def identity(row, circuit):
        instance = row["instance"] if names is None else names[circuit][row["instance"]]
        return instance, row["model"], row["metric"]

    existing = {identity(row, "baseline_extracted") for row in baseline}
    return [row for row in candidate if identity(row, "extracted") not in existing]


def record_of(logs):
    cases = {uid: read(circuit, sentinel, case, logs[uid]) for uid, circuit, sentinel, case in units()}
    names = extracted_names()
    for uid, circuit, sentinel, case in units():
        if circuit == "extracted":
            baseline = cases[f"baseline_extracted-{sentinel}-{case}"]["exceedances"]
            cases[uid]["added_exceedances_vs_extracted_baseline"] = stress_added(
                baseline, cases[uid]["exceedances"], names)
        if circuit == "schematic":
            baseline = cases[f"baseline-{sentinel}-{case}"]["exceedances"]
            cases[uid]["added_exceedances_vs_schematic_baseline"] = stress_added(
                baseline, cases[uid]["exceedances"])
    return {
        "gds_sha256": extracted_stream(netlist_bytes("extracted")),
        "baseline_gds_sha256": extracted_stream(netlist_bytes("baseline_extracted"), archive=BASELINE),
        "netlist_sha256": cold_hashes(),
        "window_s": list(compare.EN_LOW_TIMELINE["idle_window_s"]),
        "bound_v": compare.OFF_MAX_V,
        "extracted_conductors": "ideal",
        "cases": cases,
    }


def render(destination):
    check_schematic_streams()
    extracted_stream(netlist_bytes("extracted"))
    extracted_stream(netlist_bytes("baseline_extracted"), archive=BASELINE)
    destination = Path(destination)
    (destination / "decks").mkdir(parents=True, exist_ok=True)
    decks = []
    for circuit in NETLISTS:
        (destination / "decks" / f"{circuit}.spice").write_bytes(netlist_bytes(circuit))
    for uid, circuit, sentinel, case in units():
        deck, _ = build_deck(circuit, sentinel, case)
        decks.append({"id": uid, "text": deck, "inputs": [], "outputs": [], "timeout_s": 3000})
    compare.render_deck_request(destination, decks, model_sha=compare.ALL_MODEL_SHA, timeout_s=3000,
                                job_timeout_s=3400, max_concurrent_jobs=8, max_workers=4, max_units_per_job=4)


def log_name(uid, digest):
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError(f"{uid}: invalid log hash")
    return f"{uid}.{digest}.log.gz"


def verify_archive(path, logs_dir, renderer, expected_hashes, cases):
    document = json.loads(path.read_text(), object_pairs_hook=compare.no_duplicate_keys)
    if document["netlist_sha256"] != expected_hashes:
        raise ValueError(f"{path.name}: input hashes differ from the current circuit")
    rows = document["cases"]
    if rows.keys() != cases:
        raise ValueError(f"{path.name}: archived case IDs differ")
    logs = {
        uid: gzip.decompress((logs_dir / log_name(uid, row["log_sha256"])).read_bytes()).decode()
        for uid, row in rows.items()
    }
    if renderer(logs) != document:
        raise ValueError(f"{path.name}: archived logs, decks or measurements differ")


def archive(run_dirs, decks, output, logs_dir, renderer, expected_hashes):
    """Verify fleet inputs, then stage a full replay before publishing the record."""
    logs = {}
    for run_dir in map(Path, run_dirs):
        seen = set()
        for unit in routed.read_report(run_dir, decks):
            uid = unit["id"]
            if uid in seen:
                raise ValueError(f"{uid}: duplicate result in {run_dir}")
            seen.add(uid)
            deck, include, model = decks[uid]
            raw = routed.read_unit(run_dir, unit, deck, model, sha256(model).hexdigest(), include=include)
            logs[uid] = raw
    if logs.keys() != decks.keys():
        raise ValueError(f"cases without a passing run: {sorted(decks.keys() - logs.keys())}")

    result = renderer({uid: raw.decode() for uid, raw in logs.items()})
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        staged = Path(tmp)
        pending = staged / output.name
        pending.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
        names = {uid: log_name(uid, sha256(raw).hexdigest()) for uid, raw in logs.items()}
        for uid, raw in logs.items():
            (staged / names[uid]).write_bytes(gzip.compress(raw, mtime=0))
        verify_archive(pending, staged, renderer, expected_hashes, decks.keys())
        # Prior records still reference their original logs if publication is interrupted.
        logs_dir.mkdir(exist_ok=True)
        for name in names.values():
            (staged / name).replace(logs_dir / name)
        pending.replace(output)
    return result


def collect(*run_dirs):
    check_schematic_streams()
    models = {name: netlist_bytes(name) for name in NETLISTS}
    decks = {uid: (build_deck(circuit, sentinel, case)[0].encode(), f"{circuit}.spice", models[circuit])
             for uid, circuit, sentinel, case in units()}
    hashes = {name: sha256(model).hexdigest() for name, model in models.items()}
    result = archive(run_dirs, decks, RECORD, LOGS, record_of, hashes)
    for uid, row in result["cases"].items():
        print(uid, f"{row['measurements']['idle_max']:.6f}", row["hv8_voltage_pass"], len(row["exceedances"]))


ROUTED_RECORD = HERE / "routed.json"
ROUTED_LOGS = HERE / "routed-logs"
ENTRY = "meas tran t_rise_8v WHEN v(out)=8.0 RISE=1\n"
ROUTED_LOAD = "iload out 0 pwl(0 0 10u 0 10.001u 250u 20u 250u 20.001u 0)"


def routed_units():
    for corner in (*compare.SENTINELS, *routed.ADDED):
        yield f"load-{corner}", "load", corner
        yield f"baseline-load-{corner}", "load", corner
    for corner in compare.SENTINELS:
        yield f"entry-{corner}", "entry", corner
        yield f"shutdown-{corner}", "shutdown", corner
        yield f"baseline-shutdown-{corner}", "shutdown", corner


def routed_pairs(circuit="extracted"):
    text = netlist_bytes(circuit).decode()
    layout = HERE.parents[1] if circuit == "baseline_extracted" else HERE
    record = json.loads((layout / "record.json").read_text())
    models = record["instances_by_model"]
    inventory = (sum(n for m, n in models.items() if m.startswith(("nfet", "pfet"))),
                 models["cap_mim_2f0_m4m5_noshield"], models["pnp_05p00x05p00"])
    return routed.circuit_pairs(text, inventory)


def routed_deck(mode, corner, pairs, include="charge_pump_hv.spice", *, gated=True):
    deck = routed.deck(corner, "load" if mode == "entry" else mode, pairs=pairs)
    if mode == "load":
        pullup = active_load.pullup_vector(netlist_bytes("extracted")) if gated else None
        deck = active_load.instrument(deck, pullup=pullup)
    if mode == "entry":
        if deck.count(ROUTED_LOAD) != 1:
            raise ValueError("expected a single 250 uA load stimulus")
        deck = deck.replace(ROUTED_LOAD, "iload out 0 0")
        deck = deck.replace("let end_time", ENTRY + "let end_time")
    if mode == "shutdown":
        nodes = {"v(out)", "v(en)", "i(vinput)"}
        nodes.update(f"v({node})" for node in pairs.nodes if node != "0")
        deck = deck.replace("save v(out) v(en) i(vinput)", "save " + " ".join(sorted(nodes)))
        deck = deck.replace("let end_time", "\n".join(pairs.lines) + "\nlet end_time")
    return deck.replace('.include "charge_pump_hv.spice"', f'.include "{include}"')


def routed_read(mode, corner, log, pairs, deck, *, gated=True):
    row = {"deck_sha256": sha256(deck.encode()).hexdigest(),
           "log_sha256": sha256(log.encode()).hexdigest(),
           **routed.read_case(corner, "load" if mode == "entry" else mode, log, pairs=pairs)}
    if mode == "load":
        row["active_load"] = active_load.metrics(log, routed.corner_point(corner).vin, gated=gated)
        hold = row["measurements"]
        row["hv2_pass"] = compare.BAND[0] <= hold["hold_min"] <= hold["hold_max"] <= compare.BAND[1]
        row["hv3_pass"] = hold["all_max"] <= compare.CEILING_V
    if mode == "entry":
        rise = compare.read_measurements(log, set(), {"t_rise_8v"})["t_rise_8v"]
        if rise is not None:
            elapsed = rise - sum(compare.FULL_TIMELINE["en_edge_s"]) / 2
            row["entry_after_en_us"] = elapsed * 1e6
            row["hv4_pass"] = 0 <= elapsed <= compare.STARTUP_MAX_S
        else:
            row["entry_after_en_us"] = None
            row["hv4_pass"] = False
    if mode == "shutdown":
        measurements = compare.read_measurements(log, set(pairs.keys))
        row["exceedances"] = instance_exceedances(pairs, measurements)
        row["hv6_clean"] = not row["exceedances"]
    return row


def routed_hashes():
    return {name: sha256(netlist_bytes(name)).hexdigest() for name in ("extracted", "baseline_extracted")}


def routed_specs():
    models = {name: netlist_bytes(name) for name in ("extracted", "baseline_extracted")}
    extracted_stream(models["extracted"])
    extracted_stream(models["baseline_extracted"], archive=BASELINE)
    pairs = {name: routed_pairs(name) for name in models}
    for uid, mode, corner in routed_units():
        baseline = uid.startswith("baseline-")
        circuit = "baseline_extracted" if baseline else "extracted"
        include = "baseline_extracted.spice" if baseline else "charge_pump_hv.spice"
        deck = routed_deck(mode, corner, pairs[circuit], include, gated=not baseline)
        yield uid, mode, corner, pairs[circuit], deck, include, models[circuit]


def routed_record(logs):
    cases = {uid: routed_read(mode, corner, logs[uid], pairs, deck, gated=not uid.startswith("baseline-"))
             for uid, mode, corner, pairs, deck, _, _ in routed_specs()}
    names = extracted_names()
    for corner in compare.SENTINELS:
        candidate = cases[f"shutdown-{corner}"]
        baseline = cases[f"baseline-shutdown-{corner}"]
        candidate["added_exceedances_vs_extracted_baseline"] = stress_added(
            baseline["exceedances"], candidate["exceedances"], names)
    return {"gds_sha256": extracted_stream(netlist_bytes("extracted")),
            "baseline_gds_sha256": extracted_stream(netlist_bytes("baseline_extracted"), archive=BASELINE),
            "netlist_sha256": routed_hashes(), "extracted_conductors": "ideal", "cases": cases}


def render_routed(destination):
    destination = Path(destination)
    folder = destination / "decks"
    folder.mkdir(parents=True, exist_ok=True)
    decks = []
    includes = {}
    for uid, _, _, _, deck, include, model in routed_specs():
        includes[include] = model
        decks.append({"id": uid, "text": deck, "inputs": [], "outputs": [], "timeout_s": 3600})
    for include, model in includes.items():
        (folder / include).write_bytes(model)
    compare.render_deck_request(destination, decks, model_sha=compare.ALL_MODEL_SHA, timeout_s=3600,
                                job_timeout_s=3600, max_concurrent_jobs=14, max_units_per_job=1,
                                interrupted_grace_s=180)


def collect_routed(*run_dirs):
    decks = {uid: (deck.encode(), include, model)
             for uid, _, _, _, deck, include, model in routed_specs()}
    archive(run_dirs, decks, ROUTED_RECORD, ROUTED_LOGS, routed_record, routed_hashes())


def check_routed():
    verify_archive(ROUTED_RECORD, ROUTED_LOGS, routed_record, routed_hashes(), {uid for uid, *_ in routed_units()})


def probe_record(raw, *, archive=None):
    """Score the locally run high_cold/uic diagnostic and bind its archived inputs."""
    if re.findall(rb"(?m)^ngspice-(\S+) done\s*$", raw) != [b"47"]:
        raise ValueError("expected a completed ngspice 47 probe")
    model = netlist_bytes("extracted") if archive is None else gzip.decompress((archive / "capacitance.spice.gz").read_bytes())
    point = compare.Point(*compare.SENTINELS["high_cold"])
    return {
        "engine": "ngspice 47",
        "backend": "local",
        "pdk_revision": compare.pdk_pin(),
        "pdk_model_hashes": compare.ALL_MODEL_SHA,
        "corner": point.key(),
        "initial_condition": "uic",
        "load_a": 0,
        "window_s": list(compare.EN_LOW_TIMELINE["idle_window_s"]),
        "gds_sha256": extracted_stream(model, archive=archive),
        "netlist_sha256": sha256(model).hexdigest(),
        "extracted_conductors": "ideal",
        **read("extracted", "high_cold", "uic", raw.decode(), model=model),
    }


def check_probe(folder=PROBE, *, archive=None):
    raw = gzip.decompress((folder / "ngspice.log.gz").read_bytes())
    if probe_record(raw, archive=archive) != json.loads((folder / "measurements.json").read_text()):
        raise ValueError("high_cold/uic probe differs from the recorded inputs or measurements")
    print("Verified the local extracted high_cold/uic probe against its GDS, circuit, deck and log.")


ACTIVE_PROBE = HERE / "active-nominal"


def active_probe_deck(circuit):
    if circuit not in ("extracted", "baseline_extracted"):
        raise ValueError("choose extracted or baseline_extracted")
    pairs = routed_pairs(circuit)
    return routed_deck("load", "nominal", pairs, gated=circuit == "extracted"), pairs


def active_probe_record(circuit, raw):
    deck, pairs = active_probe_deck(circuit)
    model = netlist_bytes(circuit)
    baseline = circuit == "baseline_extracted"
    if (re.findall(rb"^ngspice-(\S+) done\s*$", raw, re.MULTILINE) != [b"47"]
            or re.findall(rb"^Circuit: [^\r\n]+", raw, re.MULTILINE) != [b"Circuit: " + deck.splitlines()[0].lower().encode()]):
        raise ValueError(f"{circuit}: expected a completed nominal load probe with ngspice 47")
    return {
        "engine": "ngspice 47", "backend": "local",
        "pdk_revision": compare.pdk_pin(), "pdk_model_hashes": compare.ALL_MODEL_SHA,
        "gds_sha256": extracted_stream(model, archive=BASELINE if baseline else None),
        "netlist_sha256": sha256(model).hexdigest(), "extracted_conductors": "ideal",
        "corner": routed.corner_point("nominal").key(), "load_a": 250e-6,
        "settled_window_s": [18e-6, 20e-6],
        **routed_read("load", "nominal", raw.decode(), pairs, deck, gated=not baseline),
    }


def check_active_probe(circuit, folder):
    raw = gzip.decompress((folder / "ngspice.log.gz").read_bytes())
    stored = json.loads((folder / "measurements.json").read_text(), object_pairs_hook=compare.no_duplicate_keys)
    if active_probe_record(circuit, raw) != stored:
        raise ValueError(f"{circuit}: nominal loaded probe differs from its inputs or measurements")


def publish_active_probe(circuit, destination, raw, deck, model):
    """Bind the result to the inputs staged for ngspice before publishing it."""
    record = active_probe_record(circuit, raw)
    if (record["deck_sha256"] != sha256(deck).hexdigest()
            or record["netlist_sha256"] != sha256(model).hexdigest()):
        raise ValueError(f"{circuit}: nominal loaded probe used a different deck or circuit")
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    routed.publish_files(destination, {"ngspice.log.gz": raw}, json.dumps(record, indent=2, allow_nan=False) + "\n",
                         lambda staged: check_active_probe(circuit, staged))


def probe_loaded(circuit, destination):
    """Run one local diagnostic and write its verified record to a new directory."""
    deck, _ = active_probe_deck(circuit)
    with circuit_netlist(circuit) as model:
        log = compare.probe_unit(deck, model, "charge_pump_hv.spice", compare.ALL_MODEL_SHA,
                                 label=f"{circuit} nominal active load")
        publish_active_probe(circuit, destination, log.encode(), deck.encode(), model.read_bytes())


def check_loaded():
    for circuit in ("baseline_extracted", "extracted"):
        check_active_probe(circuit, ACTIVE_PROBE / circuit)
    print("Verified both nominal loaded probes against their GDS, circuits, decks and logs.")


def check_prior_grid():
    folder = HERE / "pre-keeper"
    models = {
        "baseline": (folder / "baseline.spice").read_bytes(),
        "schematic": (folder / "schematic.spice").read_bytes(),
        "extracted": gzip.decompress((folder / "capacitance.spice.gz").read_bytes()),
    }
    cases = {}
    for uid, circuit, sentinel, case in units(models):
        log = gzip.decompress((folder / "logs" / f"{uid}.log.gz").read_bytes()).decode()
        row = read(circuit, sentinel, case, log, model=models[circuit])
        row["pass"] = row.pop("hv8_voltage_pass")
        del row["hv6_clean"]
        cases[uid] = row
    replay = {
        "netlist_sha256": {name: sha256(model).hexdigest() for name, model in models.items()},
        "window_s": list(compare.EN_LOW_TIMELINE["idle_window_s"]),
        "bound_v": compare.OFF_MAX_V,
        "extracted_conductors": "ideal",
        "cases": cases,
    }
    if replay != json.loads((folder / "measurements.json").read_text(), object_pairs_hook=compare.no_duplicate_keys):
        raise ValueError("pre-keeper grid differs from its recorded inputs or measurements")
    print(f"Replayed all {len(cases)} pre-keeper decks and logs.")


def schematic_disable_stress():
    def disabled(renderer, directory):
        document = replay_schematic(renderer, directory)
        failures = {}
        for row in document["records"]:
            if row["variant"] == "disable":
                _, pairs, *_ = renderer.build_deck(*renderer.parse_unit(row["id"]))
                log_path = directory / "logs" / row.get("log_file", f"{row['id']}.log.gz")
                log = gzip.decompress(log_path.read_bytes()).decode()
                values = compare.read_measurements(log, pairs.keys)
                failures[row["sentinel"]] = instance_exceedances(pairs, values)
        return failures

    before = disabled(routed.compare, BASELINE / "schematic")
    after = disabled(compare, compare.RECORD.parent)
    if before.keys() != compare.SENTINELS.keys() or after.keys() != before.keys():
        raise ValueError("incomplete schematic charged-disable screen")
    print(json.dumps({corner: stress_added(before[corner], after[corner]) for corner in before}, indent=2))


def check():
    check_schematic_streams()
    verify_archive(RECORD, LOGS, record_of, cold_hashes(), {uid for uid, *_ in units()})


if __name__ == "__main__":
    command, *arguments = sys.argv[1:]
    commands = {
        "render": render,
        "collect": collect,
        "check": check,
        "render-routed": render_routed,
        "collect-routed": collect_routed,
        "check-routed": check_routed,
        "check-probe": check_probe,
        "probe-loaded": probe_loaded,
        "check-loaded": check_loaded,
        "check-prior-probe": lambda: check_probe(PRIOR_PROBE, archive=PRIOR_PROBE),
        "check-baseline-probe": lambda: check_probe(HERE / "baseline-high-cold-uic", archive=BASELINE),
        "check-prior-grid": check_prior_grid,
        "render-schematic": compare.render,
        "collect-schematic": compare.collect,
        "check-schematic": lambda: replay_schematic(compare, compare.RECORD.parent),
        "schematic-disable-stress": schematic_disable_stress,
    }
    try:
        commands[command](*arguments)
    except (OSError, ValueError) as error:
        raise SystemExit(str(error)) from error
