"""Both HV deck writers read their validated foundry device cards from one shared path (issue #244).

The two capacitance-circuit writers also stop on one shared LVS-versus-extraction
cross-check before they write (issue #283).
"""

import contextlib
import gzip
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import DEFAULT, Mock, call, patch

ROOT = Path(__file__).resolve().parents[2]
HV = ROOT / "layout" / "hv"
sys.path.insert(0, str(ROOT))
from sim.tests.support import load  # noqa: E402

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
INTERCONNECT_DECK = "\n".join(
    [
        "* Foundry device cards with the KLayout interconnect capacitance matrix.",
        ".subckt charge_pump_hv vdd vss en vout pgood",
        *CARDS,
        "Croute0 c1a vss 1.5e-15",
        "Croute1 clka clkb 2.5e-16",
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


klayout = types.ModuleType("klayout")
klayout.db = types.ModuleType("klayout.db")
klayout.db.LayoutVsSchematic = LayoutVsSchematic
NETS = ["vss", "vdd", "en", "pgood", "vout", *(f"n{i:02d}" for i in range(5, 56))]


def schematic_parts():
    return [types.SimpleNamespace(nets=("vss", net)) for net in NETS]


generate = types.ModuleType("generate")
generate.NETLIST = ROOT / "design/charge_pump_hv.spice"
generate.g = types.SimpleNamespace(
    flatten=lambda text, top, allow_ldmos: (None, schematic_parts(), (), ())
)
with patch.dict(sys.modules, {"klayout": klayout, "generate": generate}), patch.object(sys, "path", list(sys.path)):
    compare = load("compare", ROOT / "sim/hv-variant/compare.py", register=True)
    simulate_extracted = load("simulate_extracted", HV / "simulate_extracted.py", register=True)
    capacitance = load("capacitance", HV / "experiments/compact/capacitance.py", register=True)
    interconnect = load("interconnect_capacitance", HV / "probes/interconnect/capacitance.py", register=True)


@contextlib.contextmanager
def replaced(path, text):
    saved = path.read_text()
    path.write_text(text)
    try:
        yield
    finally:
        path.write_text(saved)


def compact_inputs(work, nets=NETS):
    names = nets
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


def write_deck(writer, work, here=None, caps=CAPS, check=DEFAULT):
    totals = {"ground": 1.5e-15, "coupling": 2.5e-16}
    with (
        patch.object(generate, "HERE", here, create=True),
        patch.object(writer, "check_terminals", check),
        patch.object(writer, "read_caps", return_value=(caps, totals)),
        contextlib.redirect_stdout(io.StringIO()),
    ):
        writer.write_circuit(work)


def write_compact(work, caps=CAPS):
    write_deck(capacitance, work, caps=caps)
    return gzip.decompress((work / "capacitance.spice.gz").read_bytes()).decode()


def write_interconnect(work, here, caps=CAPS):
    write_deck(interconnect, work, here, caps)
    return (work / "capacitance.spice").read_text()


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
        (self.here / "charge_pump_hv.gds").write_bytes(b"gds")
        (self.work / "lvs.spice").write_text(FOUNDARY)
        (self.work / "lvs.lvsdb").write_text(json.dumps(XREF))
        (self.work / "lvs.log").write_text(MATCH + "\n")
        compact_inputs(self.work)
        self.circuit_writers = (
            ("compact", capacitance, None),
            ("interconnect", interconnect, self.here),
        )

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

    def test_interconnect_deck_adds_its_routed_capacitance_to_the_shared_cards(self):
        self.assertEqual(write_interconnect(self.work, self.here), INTERCONNECT_DECK)

    def test_interconnect_hashes_the_layout_beside_its_module_not_the_work_copy(self):
        (self.work / "charge_pump_hv.gds").write_bytes(b"another layout")
        self.assertEqual(write_interconnect(self.work, self.here), INTERCONNECT_DECK)

    def test_compact_deck_keeps_its_deterministic_gzip_framing(self):
        write_compact(self.work)
        packed = (self.work / "capacitance.spice.gz").read_bytes()
        self.assertEqual(packed, gzip.compress(COMPACT_DECK.encode(), mtime=0))

    def test_each_deck_keeps_its_own_capacitance_name_and_precision(self):
        caps = {("c1a", "vss"): 1.2345678901234567e-13}
        self.assertIn("Cwire0 c1a vss 1.23456789012e-13", write_compact(self.work, caps).splitlines())
        self.assertIn(
            "Croute0 c1a vss 1.234567890123457e-13",
            write_interconnect(self.work, self.here, caps).splitlines(),
        )

    def test_each_writer_passes_the_extracted_devices_lvs_netmap_and_schematic_to_its_terminal_check(self):
        devices = [{"instance_path": [{"cell": "XCAP_XC0"}, {"cell": "UNIT"}], "nets": {"a": "n05", "b": "n06"}}]
        components = schematic_parts()
        check = Mock(side_effect=ValueError("Device terminal mismatch at xcap_xc0"))
        lvs_path, extract_path = self.work / "project-lvs.json", self.work / "extract.json"
        lvs, extract = (json.loads(path.read_text()) for path in (lvs_path, extract_path))
        netmap = {row["layout"]: row["reference"].lower() for row in lvs["net_correspondence"]}
        with (
            replaced(extract_path, json.dumps({**extract, "devices": devices})),
            patch.object(generate.g, "flatten", return_value=(None, components, (), ())),
        ):
            for name, writer, here in self.circuit_writers:
                with self.subTest(writer=name), self.assertRaisesRegex(ValueError, "Device terminal mismatch at xcap_xc0"):
                    write_deck(writer, self.work, here, check=check)
        self.assertEqual(
            check.call_args_list,
            [call(devices, netmap, components, 448), call(devices, netmap, components, self.record["instances"])],
        )
        self.assertFalse((self.work / "capacitance.spice.gz").exists())
        self.assertFalse((self.work / "capacitance.spice").exists())

    def test_each_writer_flattens_once_per_deck_and_binds_that_list_to_both_checks(self):
        for name, writer, here in self.circuit_writers:
            components = schematic_parts()
            flatten, check = Mock(return_value=(None, components, (), ())), Mock()
            with (
                self.subTest(writer=name),
                patch.object(generate.g, "flatten", flatten),
                patch.object(writer, "schematic_nets", wraps=writer.schematic_nets) as nets,
            ):
                write_deck(writer, self.work, here, check=check)
                write_deck(writer, self.work, here, check=check)
            self.assertEqual(
                flatten.call_args_list,
                [call(generate.NETLIST.read_text(), "charge_pump_hv", allow_ldmos=True)] * 2,
            )
            self.assertIs(nets.call_args.args[0], components)
            self.assertIs(check.call_args.args[2], components)

    def test_the_extraction_cross_check_stops_both_circuit_writers_before_they_write(self):
        lvs_path, extract_path = self.work / "project-lvs.json", self.work / "extract.json"
        lvs, extract = (json.loads(path.read_text()) for path in (lvs_path, extract_path))
        other = "sha256:" + hashlib.sha256(b"another layout").hexdigest()
        rows, nets = lvs["net_correspondence"], extract["nets"]

        def drifted(path, report, **changes):
            return replaced(path, json.dumps({**report, **changes}))

        decks = {"compact": lambda: write_compact(self.work), "interconnect": lambda: write_interconnect(self.work, self.here)}
        nets_message = "Project LVS and extraction disagree on the 56 nets or five ports"
        spice_message = "Require the reported SPICE file and the 11K top metal stack"
        cases = (
            ("project LVS names another GDS", drifted(lvs_path, lvs, provenance={"input": {"content_hash": other}}), "Input GDS and extractor report disagree"),
            ("extraction names another GDS", drifted(extract_path, extract, provenance={"input": {"content_hash": other}}), "Input GDS and extractor report disagree"),
            ("project LVS does not match", drifted(lvs_path, lvs, status="mismatch"), "Require matching project LVS and a complete extraction"),
            ("project LVS reports errors", drifted(lvs_path, lvs, error_count=1), "Require matching project LVS and a complete extraction"),
            ("extraction is incomplete", drifted(extract_path, extract, status="partial"), "Require matching project LVS and a complete extraction"),
            ("fewer than 56 nets", drifted(lvs_path, lvs, net_correspondence=rows[:-1]), nets_message),
            ("two layout nets share a reference", drifted(lvs_path, lvs, net_correspondence=[rows[0], {**rows[1], "reference": rows[0]["reference"]}, *rows[2:]]), nets_message),
            ("extraction numbers the nets differently", drifted(extract_path, extract, nets=[{**n, "net_id": {10: 11, 11: 10}.get(n["net_id"], n["net_id"])} for n in nets]), nets_message),
            ("another set of ports", drifted(extract_path, extract, nets=[{**n, "pin": n["net_id"] < 6} for n in nets]), nets_message),
            ("SPICE is not the reported deck", replaced(self.work / "devices.spice", "* another extraction\n"), spice_message),
            ("another metal stack", drifted(extract_path, extract, provenance={**extract["provenance"], "deck": {"options": {"metal_top": "6K"}}}), spice_message),
        )
        for label, context, message in cases:
            with self.subTest(label), context:
                for name, deck in decks.items():
                    with self.subTest(writer=name), self.assertRaisesRegex(ValueError, message):
                        deck()
                self.assertFalse((self.work / "capacitance.spice.gz").exists())
                self.assertFalse((self.work / "capacitance.spice").exists())


if __name__ == "__main__":
    unittest.main()
