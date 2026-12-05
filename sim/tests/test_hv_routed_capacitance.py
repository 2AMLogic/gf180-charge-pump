"""The three HV capacitance-circuit writers parse routed capacitance through one shared gate (issue #278)."""

import gzip
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
HV = ROOT / "layout" / "hv"
WELL_BIAS = ROOT / "sim/hv-variant/experiments/well-bias"
NETMAP = {"vdd": "vdd", "vss": "vss", "vout": "vout", "clka": "clka"}
SPICE = "\n".join(
    [
        "* device capacitor: a MIM unit, not routed capacitance",
        "C$305 vout \\$4 3.2e-12 cap_mim_2f0fF A=1600P P=160U",
        "C1 vdd vsubs 1.0e-15",
        "C2 clka__x 0 2.5e-16",
        "C3 vdd vsubs 0.5e-15",
        "C4 vdd vdd__x 1e-16",
        "Ccc1 vdd",
        "+ vout 2e-16",
    ]
).encode()
REPORT = {
    "c_count": 4,
    "total_capacitance_ff": 1.85,
    "cc_count": 1,
    "total_coupling_capacitance_ff": 0.2,
}
CAPS = {("clka", "vss"): 0.25, ("vdd", "vout"): 0.2, ("vdd", "vss"): 1.5}
MOSFET = "xm1 vdd clka vss vdd pfet_06v0 L=0.60U W=20.00U AS=37.6P AD=37.6P PS=41.88U PD=41.88U"
SCHOTTKY = "d0 vss vout sc_diode area=12.4p pj=41.24u"
NATIVE = "\n".join(
    [
        "* Device extraction with the schematic's five estimated parasitics",
        MOSFET,
        "cr0 xosc_r0 vss 5f",
        "cr1 xosc_r1 vss 5f",
        "cr2 xosc_r2 vss 5f",
        "cpa c1a vss 0.2576p",
        "cpb c1b vss 0.2576p",
        SCHOTTKY,
        ".ends charge_pump_hv",
        "",
    ]
)
ROUTED = "\n".join(
    [
        "* Native device cards with measured routed capacitance and ideal conductors.",
        MOSFET,
        SCHOTTKY,
        "Croute0 clka vss 2.5e-16",
        "Croute1 vdd vout 2e-16",
        "Croute2 vdd vss 1.5e-15",
        ".ends charge_pump_hv",
        "",
    ]
)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def sha(data):
    return hashlib.sha256(data).hexdigest()


stubs = {name: types.ModuleType(name) for name in ("generate", "simulate_extracted", "layout")}
stubs["simulate_extracted"].foundry_device_cards = lambda work: {}
with patch.dict(sys.modules, stubs), patch.object(sys, "path", list(sys.path)):
    gate = load("routed_capacitance", HV / "routed_capacitance.py")
    WRITERS = {
        "compact": load("compact_capacitance", HV / "experiments/compact/capacitance.py"),
        "interconnect": load(
            "interconnect_capacitance", HV / "probes/interconnect/capacitance.py"
        ),
        "well-bias": load("well_bias_interconnect", WELL_BIAS / "interconnect.py"),
    }
well_bias = WRITERS["well-bias"]


class OneSharedGate(unittest.TestCase):
    def test_every_writer_binds_the_shared_read_caps(self):
        for name, writer in WRITERS.items():
            with self.subTest(writer=name):
                self.assertIs(writer.read_caps, gate.read_caps)


class SharedReadCaps(unittest.TestCase):
    def read(self, **changes):
        return gate.read_caps(SPICE, {**REPORT, **changes}, NETMAP)

    def test_sums_net_pairs_and_merges_the_substrate_aliases(self):
        caps, totals = self.read()
        self.assertEqual(sorted(caps), sorted(CAPS))
        for pair, femtofarads in CAPS.items():
            self.assertAlmostEqual(caps[pair] * 1e15, femtofarads)
        self.assertAlmostEqual(totals["ground"] * 1e15, 1.85)
        self.assertAlmostEqual(totals["coupling"] * 1e15, 0.2)

    def test_fails_closed_when_the_report_counts_another_capacitor(self):
        for key, kind in (("c_count", "ground"), ("cc_count", "coupling")):
            with self.subTest(key), self.assertRaisesRegex(
                ValueError, f"disagree on {kind} capacitance"
            ):
                self.read(**{key: REPORT[key] + 1})

    def test_fails_closed_when_a_report_total_drifts_past_the_tolerance(self):
        for key, kind in (
            ("total_capacitance_ff", "ground"),
            ("total_coupling_capacitance_ff", "coupling"),
        ):
            with self.subTest(key), self.assertRaisesRegex(
                ValueError, f"disagree on {kind} capacitance"
            ):
                self.read(**{key: REPORT[key] * (1 + 1e-5)})

    def test_accepts_a_report_total_inside_the_tolerance(self):
        for key in ("total_capacitance_ff", "total_coupling_capacitance_ff"):
            with self.subTest(key):
                self.read(**{key: REPORT[key] * (1 + 1e-6)})


class WellBiasJoin(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.physical, self.work = self.root / "physical", self.root / "work"
        self.physical.mkdir()
        self.work.mkdir()
        names = ["vdd", "vss", "en", "vout", "pgood", "clka", *(f"n{i:02d}" for i in range(74))]
        rows = [{"layout": name, "reference": name.upper(), "layout_id": i} for i, name in enumerate(names)]
        content = "sha256:" + sha(b"gds")
        (self.physical / "charge_pump_hv.gds").write_bytes(b"gds")
        (self.physical / "native.spice.gz").write_bytes(gzip.compress(NATIVE.encode(), mtime=0))
        (self.work / "devices.spice").write_bytes(SPICE)
        (self.work / "wires.spef").write_bytes(b"* spef\n")
        reports = {
            "lvs.json": {
                "provenance": {"input": {"content_hash": content}},
                "status": "match",
                "error_count": 0,
                "net_correspondence": rows,
            },
            "extract.json": {
                "provenance": {
                    "input": {"content_hash": content},
                    "deck": {"options": {"metal_top": "11K"}},
                    "klt_git_commit": "01ff1ee",
                },
                "status": "extracted",
                "netlist_sha256": sha(SPICE),
                "nets": [{"net_id": i, "name": name, "pin": i < 5} for i, name in enumerate(names)],
                "devices": [],
                "parasitics": REPORT,
            },
        }
        for name, report in reports.items():
            (self.work / name).write_text(json.dumps(report))

    def join(self, **changes):
        path = self.work / "extract.json"
        report = json.loads(path.read_text())
        path.write_text(json.dumps({**report, "parasitics": {**REPORT, **changes}}))
        with (
            patch.object(well_bias, "PHYSICAL", self.physical),
            patch.object(well_bias, "verify_terminals"),
        ):
            well_bias.join(
                self.work / "lvs.json",
                path,
                spice_path=self.work / "devices.spice",
                spef_path=self.work / "wires.spef",
                destination=self.work / "joined",
            )
        return json.loads((self.work / "joined" / "capacitance.json").read_text())

    def test_joins_the_checked_capacitance_to_the_native_devices(self):
        summary = self.join()
        for key, femtofarads in (("ground_ff", 1.85), ("coupling_ff", 0.2)):
            self.assertAlmostEqual(summary.pop(key), femtofarads)
        self.assertEqual(
            summary,
            {
                "gds_sha256": sha(b"gds"),
                "tool_commit": "01ff1ee",
                "native_devices_sha256": sha(NATIVE.encode()),
                "routed_circuit_sha256": sha(ROUTED.encode()),
                "nets_mapped": 80,
                "geometry_checked_against_schematic_devices": 0,
                "caps_written": 3,
                "metal_top": "11K",
                "source_pex_sha256": sha(SPICE),
                "spef_sha256": sha(b"* spef\n"),
            },
        )
        routed = (self.work / "joined" / "routed.spice.gz").read_bytes()
        self.assertEqual(gzip.decompress(routed), ROUTED.encode())

    def test_a_drifting_report_stops_join_before_it_writes(self):
        with self.assertRaisesRegex(ValueError, "disagree on ground capacitance"):
            self.join(total_capacitance_ff=1.85 * (1 + 1e-5))
        self.assertFalse((self.work / "joined").exists())


if __name__ == "__main__":
    unittest.main()
