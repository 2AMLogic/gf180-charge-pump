"""Check the drawn supply-domain predicates and net connections of the Schottky cathodes."""

from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import sys
from klayout import db

HERE = Path(__file__).resolve().parent
PHYSICAL = HERE / "physical"


def evidence():
    stream = PHYSICAL / "charge_pump_hv.gds"
    drawn = db.Layout()
    drawn.read(str(stream))
    unit = drawn.cell("SC_4X_W062_L20_GUARDED")

    def region(layer):
        return db.Region(unit.begin_shapes_rec(drawn.layer(layer, 0))).merged()

    cathodes = region(22) & region(32) & region(241)
    low_voltage = cathodes & region(12) - region(204) - region(55)
    if not (cathodes ^ low_voltage).is_empty() or cathodes.count() != 5:
        raise ValueError("Reclassify the Schottky cathode geometry")
    native = gzip.decompress((PHYSICAL / "native.spice.gz").read_bytes())
    counts = Counter(
        f[2]
        for line in native.decode().splitlines()
        if len(f := line.split()) >= 4 and f[3] == "sc_diode"
    )
    if sum(counts.values()) != 135:
        raise ValueError(
            "The native extraction has a different number of cathode stripes"
        )
    rows = json.loads((HERE / "results/measurements.json").read_text())["cases"]
    sizing = {uid: r for uid, r in rows.items() if uid.endswith("-i0p25")}
    expected = {
        f"hv-{corner}-i0p25"
        for corner in ("nominal", "low_line", "release", "high_hot", "high_cold")
    }
    if sizing.keys() != expected:
        raise ValueError("Require all five complete sizing cases")
    rails = {}
    for net, count in sorted(counts.items()):
        maximum, uid = max(
            (r["diode_measurements_v"][f"dw_{net}_max"], uid)
            for uid, r in sizing.items()
        )
        rails[net] = {
            "physical_stripes": count,
            "on_3v3_vdd": net == "vdd",
            "schematic_max_v": maximum,
            "case": uid,
        }
    return {
        "rule": "DF.15b",
        "reference": "https://gf180mcu-pdk.readthedocs.io/en/latest/physical_verification/design_manual/drm_07_06.html",
        "gds_sha256": hashlib.sha256(stream.read_bytes()).hexdigest(),
        "native_sha256": hashlib.sha256(native).hexdigest(),
        "scope": "NCOMP under Schottky marking inside DNWELL outside Dualgate and LVPWELL",
        "cathode_area_per_unit_um2": round(cathodes.area() * drawn.dbu**2, 6),
        "charged_nets": rails,
        "status": "mismatch"
        if any(not r["on_3v3_vdd"] for r in rails.values())
        else "match",
    }


if __name__ == "__main__":
    result = json.dumps(evidence(), indent=2) + "\n"
    if sys.argv[1:] == ["--check"]:
        if (PHYSICAL / "schottky-erc.json").read_text() != result:
            raise SystemExit("Schottky supply-domain record differs")
    elif sys.argv[1:]:
        raise SystemExit("Usage: rail_domains.py [--check]")
    else:
        print(result, end="")
