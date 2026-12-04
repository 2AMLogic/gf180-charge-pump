"""Both HV deck writers read their validated foundry device cards from one shared path (issue #244)."""

import contextlib
import gzip
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
HV = ROOT / "layout" / "hv"
MATCH = "INFO : Congratulations! Netlists match."
MISMATCH = "ERROR : Netlists don't match"
MOSFET = "M$1 vdd \\$8 \\$9 vdd pfet_03v3 L=0.28U W=40U AS=17.6P AD=17.6P PS=80.88U\n+ PD=80.88U"
FOUNDARY = "\n".join(
    [
        "* Extracted by KLayout with GF180MCU LVS runset on : 04/12/2026 10:07",
        "",
        ".SUBCKT CHARGE_PUMP_HV en pgood vdd vout vss",
        MOSFET,
        "Q$268 vss vss \\$194 pnp_05p00x05p00 AE=25P PE=20U AB=41.9904P PB=25.92U",
        "+ AC=41.9904P PC=25.92U NE=1",
        "R$278 vss \\$46 vss 1250 ppolyf_u_1k L=1.25U W=1U",
        "C$305 vout \\$4 3.2e-12 cap_mim_2f0fF A=1600P P=160U",
        ".ENDS CHARGE_PUMP_HV",
        "",
    ]
)
XREF = {
    "circuits": [["CHARGE_PUMP_HV", "charge_pump_hv"]],
    "nets": [["$8", "clka"], ["$9", "clkb"], ["$194", "xref_small"], ["$46", "xosc_r0"], ["$4", "v1"]],
    "devices": [["$1", "xm1"], ["$268", "xq268"], ["$278", "xr278"], ["$305", "xc305"]],
}
CARDS = [
    "XM1 vdd clka clkb vdd pfet_03v3 L=0.28U W=40U AS=17.6P AD=17.6P PS=80.88U PD=80.88U",
    "XQ268 vss vss xref_small pnp_05p00x05p00",
    "XR278 vss xosc_r0 vss ppolyf_u_1k r_length=1.25U r_width=1U",
    "XC305 vout v1 cap_mim_2f0_m4m5_noshield c_length=40u c_width=40u",
]
OMITTED = [["oscillator", "cr0 r0 vss {wire_c}"], ["charge_pump_hv", "cpa c1a vss 0.2576p"]]
REFERENCE_DECK = "\n".join(
    [
        "* Device extraction with the schematic's five estimated parasitics",
        ".subckt charge_pump_hv vdd vss en vout pgood",
        *CARDS,
        "cr0 xosc_r0 vss 5f",
        "cpa c1a vss 0.2576p",
        ".ends charge_pump_hv",
        "",
    ]
)
CAPS = {("c1a", "vss"): 1.5e-15, ("clka", "clkb"): 2.5e-16}
COMPACT_DECK = "\n".join(
    [
        "* Native foundry devices with actual routed capacitance and ideal conductors.",
        ".subckt charge_pump_hv vdd vss en vout pgood",
        *CARDS,
        "Cwire0 c1a vss 1.5e-15",
        "Cwire1 clka clkb 2.5e-16",
        ".ends charge_pump_hv",
        "",
    ]
)


class End:
    def __init__(self, name):
        self.name = name

    def expanded_name(self):
        return self.name


class Pair:
    def __init__(self, layout, schematic):
        self.layout, self.schematic = End(layout), End(schematic)

    def first(self):
        return self.layout

    def second(self):
        return self.schematic


class LayoutVsSchematic:
    """The lvsdb stand-in is the JSON of its cross-reference pairs."""

    def read(self, path):
        pairs = json.loads(Path(path).read_text())
        self.circuits = [Pair(*pair) for pair in pairs["circuits"]]
        self.nets = [Pair(*pair) for pair in pairs["nets"]]
        self.devices = [Pair(*pair) for pair in pairs["devices"]]

    def xref(self):
        return self

    def each_circuit_pair(self):
        return iter(self.circuits)

    def each_net_pair(self, circuit):
        return iter(self.nets)

    def each_device_pair(self, circuit):
        return iter(self.devices)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


klayout = types.ModuleType("klayout")
klayout.db = types.ModuleType("klayout.db")
klayout.db.LayoutVsSchematic = LayoutVsSchematic
generate = types.ModuleType("generate")
with patch.dict(sys.modules, {"klayout": klayout, "generate": generate}), patch.object(sys, "path", list(sys.path)):
    compare = load("compare", ROOT / "sim/hv-variant/compare.py")
    simulate_extracted = load("simulate_extracted", HV / "simulate_extracted.py")
    capacitance = load("capacitance", HV / "experiments/compact/capacitance.py")


@contextlib.contextmanager
def replaced(path, text):
    saved = path.read_text()
    path.write_text(text)
    try:
        yield
    finally:
        path.write_text(saved)


def compact_inputs(work):
    names = ["vss", "vdd", "en", "pgood", "vout", *(f"n{i:02d}" for i in range(5, 56))]
    rows = [{"layout": name, "layout_id": i, "reference": name.upper()} for i, name in enumerate(names)]
    content = "sha256:" + hashlib.sha256(b"gds").hexdigest()
    reports = {
        "project-lvs.json": {
            "provenance": {"input": {"content_hash": content}},
            "status": "match",
            "error_count": 0,
            "net_correspondence": rows,
        },
        "extract.json": {
            "provenance": {"input": {"content_hash": content}, "deck": {"options": {"metal_top": "11K"}}},
            "status": "extracted",
            "netlist_sha256": hashlib.sha256(b"* routed\n").hexdigest(),
            "nets": [{"net_id": i, "name": name, "pin": i < 5} for i, name in enumerate(names)],
            "devices": [],
            "parasitics": {},
        },
    }
    (work / "charge_pump_hv.gds").write_bytes(b"gds")
    (work / "devices.spice").write_bytes(b"* routed\n")
    for name, report in reports.items():
        (work / name).write_text(json.dumps(report))


def write_compact(work):
    totals = {"ground": 1.5e-15, "coupling": 2.5e-16}
    with (
        patch.object(capacitance, "verify_terminals"),
        patch.object(capacitance, "read_caps", return_value=(CAPS, totals)),
        contextlib.redirect_stdout(io.StringIO()),
    ):
        capacitance.write_circuit(work)
    return gzip.decompress((work / "capacitance.spice.gz").read_bytes()).decode()


WRITERS = (simulate_extracted.simulation_netlist, write_compact)


class SharedFoundryDeviceCards(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.here, self.work = self.root / "layout", self.root / "work"
        self.here.mkdir()
        self.work.mkdir()
        self.record = {
            "netlist_sha256": hashlib.sha256(compare.DESIGN_NETLIST.read_bytes()).hexdigest(),
            "instances": 4,
            "omitted_parasitics": OMITTED,
        }
        (self.here / "record.json").write_text(json.dumps(self.record))
        self.enterContext(patch.object(simulate_extracted, "HERE", self.here))
        (self.work / "lvs.spice").write_text(FOUNDARY)
        (self.work / "lvs.lvsdb").write_text(json.dumps(XREF))
        (self.work / "lvs.log").write_text(MATCH + "\n")
        compact_inputs(self.work)

    def test_cards_keep_the_extraction_order(self):
        cards = simulate_extracted.foundry_device_cards(self.work)
        self.assertEqual(list(cards), ["XM1", "XQ268", "XR278", "XC305"])
        self.assertEqual(list(cards.values()), CARDS)

    def test_reference_deck_adds_its_wire_estimates_to_the_shared_cards(self):
        self.assertEqual(simulate_extracted.simulation_netlist(self.work), REFERENCE_DECK)

    def test_compact_deck_adds_its_routed_capacitance_to_the_shared_cards(self):
        self.assertEqual(write_compact(self.work), COMPACT_DECK)

    def test_compact_deck_never_builds_the_reference_deck(self):
        for name in ("simulation_netlist", "wire_estimates"):
            with self.subTest(name), patch.object(
                simulate_extracted, name, side_effect=AssertionError("reference deck built")
            ):
                self.assertEqual(write_compact(self.work), COMPACT_DECK)

    def test_shared_guards_stop_both_writers_before_they_write(self):
        drifted = self.root / "drifted.spice"
        drifted.write_text(".subckt other\n.ends\n")
        cases = (
            ("foundry LVS mismatch", replaced(self.work / "lvs.log", MISMATCH + "\n"), "a matching foundry LVS run is required"),
            ("schematic drift", patch.object(compare, "DESIGN_NETLIST", drifted), "schematic differs from the extracted layout's source netlist"),
            ("device identity", replaced(self.work / "lvs.spice", FOUNDARY + MOSFET + "\n"), "duplicate extracted device: XM1"),
            ("device count", replaced(self.here / "record.json", json.dumps({**self.record, "instances": 5})), "extracted 4 devices, expected 5"),
        )
        for label, context, message in cases:
            with self.subTest(label), context:
                for writer in WRITERS:
                    with self.subTest(writer=writer.__name__), self.assertRaisesRegex(ValueError, message):
                        writer(self.work)
                self.assertFalse((self.work / "capacitance.spice.gz").exists())


if __name__ == "__main__":
    unittest.main()
