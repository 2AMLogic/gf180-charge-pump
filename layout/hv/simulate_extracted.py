"""Replay a nominal loaded transient with the foundry-extracted device geometry."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import sys
from klayout import db

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "sim/hv-variant"))
import compare


def native_netlist(work, stem="lvs"):
    data = db.LayoutVsSchematic()
    data.read(str(work / f"{stem}.lvsdb"))
    xref = data.xref()
    (circuit,) = list(xref.each_circuit_pair())
    if "Congratulations! Netlists match." not in (work / f"{stem}.log").read_text():
        raise ValueError("a matching foundry LVS run is required")
    names = {
        p.first().name.lower(): p.second().name.lower()
        for p in xref.each_net_pair(circuit)
    }
    source = (work / f"{stem}.spice").read_text().replace("\n+ ", " ")
    source = re.sub(r"\\(\$\d+)", lambda m: names[m.group(1)], source)
    matched_devices = {p.first().expanded_name(): p.second().expanded_name().lower()
                       for p in xref.each_device_pair(circuit)}
    return source, matched_devices


def pdk_device_cards(source):
    # Preserve the foundry card identity. A GF180D LDMOS subcircuit contains
    # drift resistors and capacitors that do not follow the MOS core's m.
    devices = {}
    for line in source.splitlines():
        if not re.match(r"^[MQRC]\$", line):
            continue
        fields = line.split()
        kind = fields[0][0]
        if kind == "M":
            call = " ".join(fields[1:])
        elif kind == "Q":
            call = " ".join(fields[1:5])
        elif kind == "R":
            args = dict(field.split("=") for field in fields[6:])
            call = f"{' '.join(fields[1:4])} {fields[5]} r_length={args['L']} r_width={args['W']}"
        else:
            args = dict(field.split("=") for field in fields[5:])
            if (
                fields[4].lower() != "cap_mim_2f0ff"
                or not args["A"].endswith("P")
                or not args["P"].endswith("U")
            ):
                raise ValueError(f"unexpected native capacitor: {line}")
            area, perimeter = float(args["A"][:-1]), float(args["P"][:-1])
            if not math.isclose(4 * math.sqrt(area), perimeter):
                raise ValueError(f"non-square MIM unit: {line}")
            side = math.sqrt(area)
            call = f"{fields[1]} {fields[2]} cap_mim_2f0_m4m5_noshield c_length={side:g}u c_width={side:g}u"
        name = "X" + fields[0].replace("$", "")
        if name in devices:
            raise ValueError(f"duplicate extracted device: {name}")
        devices[name] = f"{name} {call}"
    return devices


def wire_estimates(omitted_parasitics):
    rows = []
    for owner, card in omitted_parasitics:
        name, pos, neg, value = card.split()
        if owner == "oscillator" and value == "{wire_c}" and neg == "vss":
            rows.append(f"{name} xosc_{pos} vss {compare.HV['wire_c']}")
        elif owner == "charge_pump_hv":
            rows.append(card)
        else:
            raise ValueError(f"unresolved schematic parasitic in {owner}: {card}")
    return rows


def foundry_device_cards(work):
    source, _ = native_netlist(work)
    devices = pdk_device_cards(source)
    record = json.loads((HERE / "record.json").read_text())
    if sha256(compare.DESIGN_NETLIST.read_bytes()).hexdigest() != record["netlist_sha256"]:
        raise ValueError("schematic differs from the extracted layout's source netlist")
    expected = record["instances"]
    if len(devices) != expected:
        raise ValueError(f"extracted {len(devices)} devices, expected {expected}")
    return devices


def simulation_netlist(work):
    devices = foundry_device_cards(work)
    record = json.loads((HERE / "record.json").read_text())
    rows = [
        "* Device extraction with the schematic's five estimated parasitics",
        ".subckt charge_pump_hv vdd vss en vout pgood",
        *devices.values(),
    ]
    rows.extend(wire_estimates(record["omitted_parasitics"]))
    rows.extend([".ends charge_pump_hv", ""])
    return "\n".join(rows)


def simulate_case(work, amps, netlist, install):
    work.mkdir(exist_ok=True)
    (work / compare.DESIGN_NETLIST.name).write_text(netlist)
    deck, pairs, required, optional = compare.build_deck("nominal", "load", amps)
    # Native LVS exports a flat subcircuit. Resolve the equivalent names of every stress probe.
    deck = re.sub(
        r"v\(xdut\.([\w.]+)\)",
        lambda m: "v(xdut." + m.group(1).replace(".", "_") + ")",
        deck,
    )
    log = compare.run_spice(
        deck,
        work,
        "ngspice",
        env=dict(os.environ, PDK_ROOT=str(install.path.parent)),
    )
    (work / "ngspice.log").write_text(log)
    measurements = compare.read_measurements(log, set(required), set(optional))
    if not math.isclose(measurements["end_time"], compare.FULL_TIMELINE["tstop_s"]):
        raise ValueError("incomplete transient")
    row = compare.stress(pairs, measurements)
    forward = [
        e for e in row["exceedances"] if e["metric"] in compare.FORWARD_METRICS
    ]
    version = re.search(r"ngspice-(\d+)", log).group(1)
    return version, {
        "load_a": amps,
        "end_time_s": measurements["end_time"],
        "hold_v": [measurements["hold_min"], measurements["hold_max"]],
        "settled_v": [measurements["settled_min"], measurements["settled_max"]],
        "idle_v": [measurements["idle_min"], measurements["idle_max"]],
        "release_peak_v": measurements["release_max"],
        "startup_peak_included_v": measurements["all_max"],
        "worst_forward_junction": max(
            forward, key=lambda e: e["value_v"], default=None
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path, help="retained verify.py --work directory")
    args = parser.parse_args()
    receipt = json.loads((args.work / "inputs.json").read_text())
    for name in ("lvs.spice", "lvs.lvsdb"):
        if sha256((args.work / name).read_bytes()).hexdigest() != receipt[name]:
            raise ValueError(f"foundry extraction changed: {name}")
    stream_hash = sha256((HERE / "charge_pump_hv.gds").read_bytes()).hexdigest()
    if receipt["gds_sha256"] != stream_hash:
        raise SystemExit("GDS differs from verified stream")
    netlist = simulation_netlist(args.work)
    install = compare.verify_pdk({**compare.MODEL_SHA, **compare.HV_MODEL_SHA})
    with ThreadPoolExecutor(max_workers=2) as workers:
        pending = [
            workers.submit(simulate_case, args.work / label, amps, netlist, install)
            for label, amps in (("sizing", 0.00025), ("light", 0.00001))
        ]
        runs = [future.result() for future in pending]
    versions = {version for version, _ in runs}
    if len(versions) != 1:
        raise ValueError("ngspice version changed between runs")
    result = {
        "gds_sha256": stream_hash,
        "native_lvs_spice_sha256": receipt["lvs.spice"],
        "physical_model_calls": sum(line.startswith("X") for line in netlist.splitlines()),
        "extracted_device_netlist_sha256": sha256(netlist.encode()).hexdigest(),
        "ngspice": versions.pop(),
        "process": "typical",
        "temperature_c": 25,
        "supply_v": 3.30,
        "wire_rc_extracted": False,
        "cases": [case for _, case in runs],
    }
    (HERE / "extracted.spice").write_text(netlist)
    (HERE / "electrical.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
