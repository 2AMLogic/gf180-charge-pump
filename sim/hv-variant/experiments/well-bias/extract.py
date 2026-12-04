"""Translate the matching foundry netlist into GF180D model calls with physical Schottky geometry."""

import argparse
from collections import defaultdict
import gzip
import hashlib
import json
import math
from pathlib import Path
import sys

from klayout import db

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[3] / "layout/hv"))
import simulate_extracted as native


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def extracted(physical, work, stem="lvs"):
    circuit = HERE / "charge_pump_hv.spice"
    layout_file = physical / "charge_pump_hv.gds"
    record = json.loads((physical / "record.json").read_text())
    if record["source_sha256"] != digest(circuit) or record["gds_sha256"] != digest(
        layout_file
    ):
        raise ValueError("The circuit or layout does not match its generation record")
    source, matches = native.native_netlist(work, stem)
    regular = native.pdk_device_cards(source)
    stripe_cards = []
    schottkys = {
        f[0]: tuple(f[1:3])
        for line in circuit.read_text().splitlines()
        if len(f := line.split()) > 3 and f[3] == "sc_diode"
    }
    drawn = db.Layout()
    drawn.read(str(layout_file))
    cell = drawn.cell("SC_4X_W062_L20_GUARDED")

    def layer(number):
        return db.Region(cell.begin_shapes_rec(drawn.layer(number, 0))).merged()

    (well,) = list(layer(12).each())
    active, nplus, mask = layer(22), layer(32), layer(241)
    anodes = ((active & mask) - nplus).merged()
    cathodes = (active & mask & nplus).merged()
    if len(list(anodes.each())) != 4 or len(list(cathodes.each())) != 5:
        raise ValueError("Schottky fingers differ from the PCell")
    scale = drawn.dbu
    area = cathodes.area() * scale**2 / 5
    perimeter = cathodes.perimeter() * scale / 5
    stripes = defaultdict(list)
    for line in source.splitlines():
        if not line.startswith("D$"):
            continue
        device, a, k, model, ap, pp = line.split()
        if model != "sc_diode" or not ap.endswith("P") or not pp.endswith("U"):
            raise ValueError(line)
        if not math.isclose(float(ap[2:-1]), area) or not math.isclose(
            float(pp[2:-1]), perimeter
        ):
            raise ValueError(
                f"Foundry stripe differs from metal-contacted n+ area and perimeter: {line}"
            )
        name = matches[device[1:]].removeprefix("x")
        unit, finger = name.rsplit("_", 1)
        branch, _ = unit.rsplit("_", 1)
        if schottkys[branch] != (a, k):
            raise ValueError(f"{branch}: reversed or disconnected Schottky")
        stripes[unit].append((finger, k))
        stripe_cards.append(
            f"d{device[2:]} {a} {k} sc_diode area={area:g}p pj={perimeter:g}u"
        )
    if (
        len(regular) + len(stripe_cards) != len(matches)
        or len(stripes) != record["inventory"]["sc_diode"]
    ):
        raise ValueError("Native and physical device counts differ")
    isolation = []
    for unit, fingers in sorted(stripes.items()):
        if {i for i, _ in fingers} != set("01234") or len({k for _, k in fingers}) != 1:
            raise ValueError(f"{unit}: incomplete five-stripe foundry extraction")
        isolation.append(
            f"dsub_{unit} vss {fingers[0][1]} diode_dw2ps "
            f"area={well.area() * scale**2:g}p pj={well.perimeter() * scale:g}u"
        )
    rows = [
        "* Device extraction with the schematic's five estimated parasitics",
        ".subckt charge_pump_hv vdd vss en vout pgood",
    ]
    rows.extend(regular.values())
    rows.extend(native.wire_estimates(record["omitted_wire_estimates"]))
    rows.extend(stripe_cards)
    rows.extend(isolation)
    return "\n".join(rows + [".ends charge_pump_hv", ""])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("physical", type=Path)
    parser.add_argument("native_work", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--stem", default="lvs")
    args = parser.parse_args()
    args.output.write_bytes(
        gzip.compress(
            extracted(args.physical, args.native_work, args.stem).encode(), mtime=0
        )
    )
