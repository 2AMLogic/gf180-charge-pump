"""Attribute the low-line hold of the landed pump to its routing or to the reference bypass (issue #260).

The landed macro reads 7.96753 V at `hold_min` at `low_line`, 30.6 mV below the macro
before the bypass. This probe simulates the landed circuit once more with the eight
bypass units replaced by the single 26 x 26 um unit they superseded, and nothing else:
the deck is the routed bench's own `load-low_line`. `check` binds the archived log to
that circuit and deck and replays its measurements.
"""

import argparse
import gzip
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
LANDED = HERE.parent / "interconnect/capacitance.spice.gz"
CIRCUIT = HERE / "reverted.capacitance.spice.gz"
LOG = HERE / "load-low_line.log.gz"
RECORD = HERE / "measurements.json"
#: The former unit under a name the landed circuit does not use.
UNIT = "XC900 ref vss cap_mim_2f0_m4m5_noshield c_length=26u c_width=26u"
CARD = " ref vss cap_mim_2f0_m4m5_noshield c_length=40u c_width=40u"

_SPEC = importlib.util.spec_from_file_location("routed_corners_bench", HERE.parent / "routed-corners/bench.py")
bench = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = bench
_SPEC.loader.exec_module(bench)


def reverted_circuit():
    """The landed circuit with its eight bypass units replaced by the unit they superseded."""
    lines = gzip.decompress(LANDED.read_bytes()).decode().splitlines()
    hits = [i for i, line in enumerate(lines) if line.split()[1:4] == ["ref", "vss", "cap_mim_2f0_m4m5_noshield"]
            and line.split()[4:] == ["c_length=40u", "c_width=40u"]]
    if len(hits) != 8 or any(line.startswith("XC900 ") for line in lines):
        raise ValueError("landed circuit does not carry the eight reference bypass units")
    lines[hits[0]] = UNIT
    for i in sorted(hits[1:], reverse=True):
        del lines[i]
    return ("\n".join(lines) + "\n").encode()


def check():
    record = json.loads(RECORD.read_text())
    circuit = gzip.decompress(CIRCUIT.read_bytes())
    if circuit != reverted_circuit() or sha256(circuit).hexdigest() != record["circuit_sha256"]:
        raise ValueError("archived circuit is not the landed circuit with the bypass reverted")
    landed = gzip.decompress(LANDED.read_bytes())
    if sha256(landed).hexdigest() != record["landed_circuit_sha256"]:
        raise ValueError("landed circuit differs from the one the probe started from")
    gds = HERE.parents[1] / "charge_pump_hv.gds"
    extraction = json.loads(LANDED.with_name("measurements.json").read_text())
    if (sha256(gds.read_bytes()).hexdigest() != record["gds_sha256"]
            or extraction["gds_sha256"] != record["gds_sha256"]
            or extraction["results"]["capacitance"]["dut_sha256"] != record["landed_circuit_sha256"]):
        raise ValueError("GDS or landed circuit differs from the extraction record")
    bench.NETLIST, bench.INVENTORY = CIRCUIT, (267, 144, 10)
    deck = bench.deck("low_line", "load").encode()
    raw = gzip.decompress(LOG.read_bytes())
    if (sha256(deck).hexdigest() != record["deck_sha256"] or sha256(raw).hexdigest() != record["log_sha256"]
            or record["engine"] != "ngspice 47"):
        raise ValueError("archived deck or log differs")
    replayed = bench.read_case("low_line", "load", raw.decode())
    if replayed["measurements"] != record["measurements"] or replayed["reverse_exceedances"]:
        raise ValueError("archived log does not replay the recorded measurements")
    routed = json.loads((HERE.parent / "routed-corners/results/measurements.json").read_text())
    if (routed["gds_sha256"] != record["gds_sha256"]
            or routed["device_and_capacitance_netlist_sha256"] != record["landed_circuit_sha256"]):
        raise ValueError("routed record is not the landed pump")
    print(f"Verified the low-line attribution: {record['measurements']['hold_min']:.5f} V without the bypass, "
          f"{routed['results']['load-low_line']['measurements']['hold_min']:.5f} V with it.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("check",))
    check()
