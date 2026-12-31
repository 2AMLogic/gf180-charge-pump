"""The three HV capacitance-circuit writers share routed-capacitance and terminal gates (#278, #280).

The compact and interconnect writers also share one LVS-versus-extraction cross-check (#283).
"""

from dataclasses import dataclass
import gzip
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
sys.path.insert(0, str(ROOT))
from sim.tests.support import load, sha256_hex  # noqa: E402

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


stubs = {
    name: types.ModuleType(name)
    for name in ("generate", "simulate_extracted", "layout")
}
stubs["simulate_extracted"].foundry_device_cards = lambda work: {}
with patch.dict(sys.modules, stubs), patch.object(sys, "path", list(sys.path)):
    gate = load("routed_capacitance", HV / "routed_capacitance.py", register=True)
    WRITERS = {
        "compact": load(
            "compact_capacitance", HV / "experiments/compact/capacitance.py", register=True
        ),
        "interconnect": load(
            "interconnect_capacitance", HV / "probes/interconnect/capacitance.py", register=True
        ),
        "well-bias": load("well_bias_interconnect", WELL_BIAS / "interconnect.py", register=True),
    }
well_bias = WRITERS["well-bias"]


class OneSharedGate(unittest.TestCase):
    def test_every_writer_binds_the_shared_read_caps(self):
        for name, writer in WRITERS.items():
            with self.subTest(writer=name):
                self.assertIs(writer.read_caps, gate.read_caps)

    def test_every_writer_binds_the_shared_check_terminals(self):
        for name, writer in WRITERS.items():
            with self.subTest(writer=name):
                self.assertIs(writer.check_terminals, gate.check_terminals)

    def test_both_circuit_writers_bind_the_shared_extraction_cross_check(self):
        for name in ("compact", "interconnect"):
            with self.subTest(writer=name):
                self.assertIs(
                    WRITERS[name].read_matched_extraction, gate.read_matched_extraction
                )

    def test_both_circuit_writers_bind_the_shared_schematic_reads(self):
        for name in ("compact", "interconnect"):
            with self.subTest(writer=name):
                self.assertIs(
                    WRITERS[name].schematic_devices, gate.schematic_devices
                )
                self.assertIs(WRITERS[name].schematic_nets, gate.schematic_nets)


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
            with (
                self.subTest(key),
                self.assertRaisesRegex(ValueError, f"disagree on {kind} capacitance"),
            ):
                self.read(**{key: REPORT[key] + 1})

    def test_fails_closed_when_a_report_total_drifts_past_the_tolerance(self):
        for key, kind in (
            ("total_capacitance_ff", "ground"),
            ("total_coupling_capacitance_ff", "coupling"),
        ):
            with (
                self.subTest(key),
                self.assertRaisesRegex(ValueError, f"disagree on {kind} capacitance"),
            ):
                self.read(**{key: REPORT[key] * (1 + 1e-5)})

    def test_accepts_a_report_total_inside_the_tolerance(self):
        for key in ("total_capacitance_ff", "total_coupling_capacitance_ff"):
            with self.subTest(key):
                self.read(**{key: REPORT[key] * (1 + 1e-6)})


class SharedReadMatchedExtraction(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.work = self.root / "work"
        self.work.mkdir()
        (self.work / "devices.spice").write_bytes(SPICE)
        self.gds = self.root / "charge_pump_hv.gds"
        self.gds.write_bytes(b"gds")

    def stream(self, count):
        names = ["vss", "vdd", "en", "pgood", "vout", *(f"n{i:02d}" for i in range(5, count))]
        content = "sha256:" + sha256_hex(b"gds")
        rows = [
            {"layout": name, "layout_id": i, "reference": name.upper()}
            for i, name in enumerate(names)
        ]
        reports = {
            "project-lvs.json": {
                "provenance": {"input": {"content_hash": content}},
                "status": "match",
                "error_count": 0,
                "net_correspondence": rows,
            },
            "extract.json": {
                "provenance": {
                    "input": {"content_hash": content},
                    "deck": {"options": {"metal_top": "11K"}},
                },
                "status": "extracted",
                "netlist_sha256": sha256_hex(SPICE),
                "nets": [
                    {"net_id": i, "name": name, "pin": i < 5}
                    for i, name in enumerate(names)
                ],
                "devices": [],
                "parasitics": REPORT,
            },
        }
        for name, report in reports.items():
            (self.work / name).write_text(json.dumps(report))
        return [types.SimpleNamespace(nets=("vss", name)) for name in names]

    def read(self, schematic):
        return gate.read_matched_extraction(
            self.work, self.gds, lambda devices, netmap: None, gate.schematic_nets(schematic)
        )

    def test_the_net_count_is_the_flattened_schematic_s_not_a_pinned_56(self):
        for count in (56, 57):
            with self.subTest(count):
                spice, extract, netmap = self.read(self.stream(count))
                self.assertEqual((spice, len(netmap)), (SPICE, count))
                for other in (56, 57):
                    if other != count:
                        schematic = [
                            types.SimpleNamespace(nets=("vss", name))
                            for name in ("vss", "vdd", "en", "pgood", "vout", *(f"n{i:02d}" for i in range(5, other)))
                        ]
                        with self.assertRaisesRegex(
                            ValueError, f"disagree on the {other} nets or five ports"
                        ):
                            self.read(schematic)

    def test_the_archived_and_current_netlists_count_their_own_nets(self):
        flatten = load("hv_generate_layout", HV.parent / "generate_layout.py", register=True).flatten
        for label, path, count in (
            ("former", HV / "probes/former-macro/charge_pump_hv.spice", 56),
            ("pre-cold-start", HV / "probes/bypass8-west-vout/design/charge_pump_hv.spice", 57),
            ("current", ROOT / "design/charge_pump_hv.spice", 60),
        ):
            with self.subTest(label):
                devices = flatten(path.read_text(), "charge_pump_hv", allow_ldmos=True)[1]
                self.assertEqual(len(gate.schematic_nets(devices)), count)


class WellBiasJoin(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.physical, self.work = self.root / "physical", self.root / "work"
        self.physical.mkdir()
        self.work.mkdir()
        names = [
            "vdd",
            "vss",
            "en",
            "vout",
            "pgood",
            "clka",
            *(f"n{i:02d}" for i in range(74)),
        ]
        rows = [
            {"layout": name, "reference": name.upper(), "layout_id": i}
            for i, name in enumerate(names)
        ]
        content = "sha256:" + sha256_hex(b"gds")
        (self.physical / "charge_pump_hv.gds").write_bytes(b"gds")
        (self.physical / "native.spice.gz").write_bytes(
            gzip.compress(NATIVE.encode(), mtime=0)
        )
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
                "netlist_sha256": sha256_hex(SPICE),
                "nets": [
                    {"net_id": i, "name": name, "pin": i < 5}
                    for i, name in enumerate(names)
                ],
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
                "gds_sha256": sha256_hex(b"gds"),
                "tool_commit": "01ff1ee",
                "native_devices_sha256": sha256_hex(NATIVE.encode()),
                "routed_circuit_sha256": sha256_hex(ROUTED.encode()),
                "nets_mapped": 80,
                "geometry_checked_against_schematic_devices": 0,
                "caps_written": 3,
                "metal_top": "11K",
                "source_pex_sha256": sha256_hex(SPICE),
                "spef_sha256": sha256_hex(b"* spef\n"),
            },
        )
        routed = (self.work / "joined" / "routed.spice.gz").read_bytes()
        self.assertEqual(gzip.decompress(routed), ROUTED.encode())

    def test_a_drifting_report_stops_join_before_it_writes(self):
        with self.assertRaisesRegex(ValueError, "disagree on ground capacitance"):
            self.join(total_capacitance_ff=1.85 * (1 + 1e-5))
        self.assertFalse((self.work / "joined").exists())


@dataclass(frozen=True)
class Part:
    path: str
    model: str
    width: float
    length: float
    m: int
    nets: tuple[str, ...]

    @property
    def cell_name(self):
        return self.path.replace(".", "_").upper()


def extracted(cell, nets, **extra):
    return {
        "instance_path": [{"cell": cell.upper()}, {"cell": "UNIT"}],
        "nets": nets,
        **extra,
    }


TERMINAL_NETMAP = {
    "n_d1": "xstage_d1",
    "n_clk": "clka",
    "n_vss": "vss",
    "n_vdd": "vdd",
    "n_vout": "vout",
}
PARTS = [
    Part(
        "xstage.xld",
        "nfet_10v0_asym",
        10.0,
        0.6,
        1,
        ("xstage.d1", "clka", "vss", "vss"),
    ),
    Part("xosc.xm0", "pfet_06v0", 20.0, 0.6, 2, ("vdd", "clka", "vout", "vdd")),
    Part("xref.xq0", "pnp_05p00x05p00", 0.0, 0.0, 1, ("vss", "vss", "vout")),
    Part("xcap.xc0", "cap_mim_2f0_m4m5_noshield", 40.0, 40.0, 1, ("vout", "clka")),
    Part("xref.xr0", "ppolyf_u_1k", 1.0, 1.25, 1, ("clka", "vss", "vdd")),
]
DEVICES = [
    extracted("xstage_xld", {"d": "n_d1", "g": "n_clk", "s": "n_vss", "b": "n_vss"}),
    extracted("xosc_xm0", {"d": "n_vdd", "g": "n_clk", "s": "n_vout", "b": "n_vdd"}),
    extracted("xosc_xm0", {"d": "n_vout", "g": "n_clk", "s": "n_vdd", "b": "n_vdd"}),
    extracted("xref_xq0", {"c": "n_vss", "b": "n_vss", "e": "n_vout"}),
    extracted("xcap_xc0", {"a": "n_clk", "b": "n_vout"}),
    extracted("xref_xr0", {"a": "n_clk", "b": "n_vss", "w": "n_vdd"}),
]


class SharedCheckTerminals(unittest.TestCase):
    def replace_nets(self, index, **updates):
        items = list(DEVICES)
        items[index] = {**items[index], "nets": {**items[index]["nets"], **updates}}
        return items

    def test_accepts_matching_terminals_symmetric_swaps_and_parallel_fingers(self):
        gate.check_terminals(DEVICES, TERMINAL_NETMAP, PARTS, len(DEVICES))

    def test_rejects_swapped_drain_and_source_on_10v0_device(self):
        swapped = self.replace_nets(0, d="n_vss", s="n_d1")
        with self.assertRaisesRegex(
            ValueError, "Device terminal mismatch at xstage_xld"
        ):
            gate.check_terminals(swapped, TERMINAL_NETMAP, PARTS, len(DEVICES))

    def test_rejects_wrong_bulk_or_gate(self):
        for label, updates in (("bulk", {"b": "n_vdd"}), ("gate", {"g": "n_vdd"})):
            with (
                self.subTest(label),
                self.assertRaisesRegex(
                    ValueError, "Device terminal mismatch at xstage_xld"
                ),
            ):
                gate.check_terminals(
                    self.replace_nets(0, **updates),
                    TERMINAL_NETMAP,
                    PARTS,
                    len(DEVICES),
                )

    def test_rejects_wrong_pnp_pin_order(self):
        swapped = self.replace_nets(3, c="n_vout", e="n_vss")
        with self.assertRaisesRegex(ValueError, "Device terminal mismatch at xref_xq0"):
            gate.check_terminals(swapped, TERMINAL_NETMAP, PARTS, len(DEVICES))

    def test_rejects_wrong_passive_terminal_or_resistor_well(self):
        for index, cell, updates in (
            (4, "xcap_xc0", {"a": "n_vss"}),
            (5, "xref_xr0", {"w": "n_vss"}),
        ):
            with (
                self.subTest(cell),
                self.assertRaisesRegex(
                    ValueError, f"Device terminal mismatch at {cell}"
                ),
            ):
                gate.check_terminals(
                    self.replace_nets(index, **updates),
                    TERMINAL_NETMAP,
                    PARTS,
                    len(DEVICES),
                )

    def test_rejects_wrong_multiplicity(self):
        with self.assertRaisesRegex(ValueError, "Unexpected physical multiplicity"):
            gate.check_terminals(DEVICES[:-1], TERMINAL_NETMAP, PARTS, len(DEVICES) - 1)

    def test_rejects_unexpected_device_count(self):
        with self.assertRaisesRegex(
            ValueError, f"Unexpected physical device count: {len(DEVICES)}"
        ):
            gate.check_terminals(DEVICES, TERMINAL_NETMAP, PARTS, len(DEVICES) + 1)


class WriterVerifyTerminals(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.netlist = self.root / "charge_pump_hv.spice"
        self.netlist.write_text("* stub\n")

    def fake_hv(self, instances):
        (self.root / "record.json").write_text(json.dumps({"instances": instances}))
        return types.SimpleNamespace(HERE=self.root)

    def test_compact_enforces_its_448_device_count_and_mismatch_message(self):
        compact = WRITERS["compact"]
        part = Part(
            "xcap.xc0", "cap_mim_2f0_m4m5_noshield", 40.0, 40.0, 448, ("vout", "clka")
        )
        unit = extracted("xcap_xc0", {"a": "n_vout", "b": "n_clk"})
        compact.verify_terminals([unit] * 448, TERMINAL_NETMAP, [part])
        bad = extracted("xcap_xc0", {"a": "n_vss", "b": "n_clk"})
        with self.assertRaisesRegex(
            ValueError, "Device terminal mismatch at xcap_xc0"
        ):
            compact.verify_terminals(
                [bad, *([unit] * 447)], TERMINAL_NETMAP, [part]
            )
        one = Part(
            "xcap.xc0", "cap_mim_2f0_m4m5_noshield", 40.0, 40.0, 1, ("vout", "clka")
        )
        with self.assertRaisesRegex(ValueError, "Unexpected physical device count: 1"):
            compact.verify_terminals([unit], TERMINAL_NETMAP, [one])

    def test_interconnect_reads_expected_count_from_hv_record(self):
        interconnect = WRITERS["interconnect"]
        with patch.object(interconnect, "hv", self.fake_hv(len(DEVICES))):
            interconnect.verify_terminals(DEVICES, TERMINAL_NETMAP, PARTS)
        with (
            patch.object(interconnect, "hv", self.fake_hv(len(DEVICES) + 1)),
            self.assertRaisesRegex(
                ValueError, f"Unexpected physical device count: {len(DEVICES)}"
            ),
        ):
            interconnect.verify_terminals(DEVICES, TERMINAL_NETMAP, PARTS)

    def test_well_bias_enforces_schottky_rule_fourfold_multiplicity_and_756_count(self):
        parts = [
            Part("xd0", "sc_diode", 0.0, 0.0, 1, ("vss", "vout", "vss")),
            Part(
                "xcap.xc0",
                "cap_mim_2f0_m4m5_noshield",
                40.0,
                40.0,
                752,
                ("vout", "clka"),
            ),
        ]
        seen = []
        g = types.SimpleNamespace(
            MODELS={},
            TERMINALS={},
            label_of=lambda n: n.replace(".", "_"),
            flatten=lambda source, top, allow_ldmos: (
                seen.append(source),
                parts,
                (),
                (),
            ),
        )
        fake_layout = types.SimpleNamespace(
            g=g,
            SOURCE=self.netlist,
            physical_circuit=lambda text: text + "* physical\n",
        )
        diode_params = {"area_um2": 12.4, "perimeter_um": 41.24}
        diode = extracted("xd0", {"a": "n_vss", "c": "n_vout"}, params=diode_params)
        cap = extracted("xcap_xc0", {"a": "n_vout", "b": "n_clk"})
        with patch.object(well_bias, "layout", fake_layout):
            well_bias.verify_terminals([diode] * 4 + [cap] * 752, TERMINAL_NETMAP)
            self.assertEqual(g.MODELS["sc_diode"], ("schottky", "draw_sc_diode"))
            self.assertEqual(g.TERMINALS["schottky"], ("A", "K", "SUB"))
            self.assertEqual(seen, ["* stub\n* physical\n"])

            swapped = extracted(
                "xd0", {"a": "n_vout", "c": "n_vss"}, params=diode_params
            )
            with self.assertRaisesRegex(
                ValueError, "Terminal or Schottky geometry mismatch at xd0"
            ):
                well_bias.verify_terminals(
                    [swapped, *([diode] * 3), *([cap] * 752)], TERMINAL_NETMAP
                )

            wrong_geom = extracted(
                "xd0",
                {"a": "n_vss", "c": "n_vout"},
                params={**diode_params, "area_um2": 10.0},
            )
            with self.assertRaisesRegex(
                ValueError, "Terminal or Schottky geometry mismatch at xd0"
            ):
                well_bias.verify_terminals(
                    [wrong_geom, *([diode] * 3), *([cap] * 752)], TERMINAL_NETMAP
                )

            with self.assertRaisesRegex(ValueError, "Unexpected physical multiplicity"):
                well_bias.verify_terminals([diode, *([cap] * 752)], TERMINAL_NETMAP)

        small = [
            Part("xd0", "sc_diode", 0.0, 0.0, 1, ("vss", "vout", "vss")),
            Part(
                "xcap.xc0", "cap_mim_2f0_m4m5_noshield", 40.0, 40.0, 1, ("vout", "clka")
            ),
        ]
        small_layout = types.SimpleNamespace(
            g=types.SimpleNamespace(
                MODELS={},
                TERMINALS={},
                flatten=lambda source, top, allow_ldmos: (None, small, (), ()),
            ),
            SOURCE=self.netlist,
            physical_circuit=lambda text: text,
        )
        with (
            patch.object(well_bias, "layout", small_layout),
            self.assertRaisesRegex(ValueError, "Unexpected physical device count: 5"),
        ):
            well_bias.verify_terminals([diode] * 4 + [cap], TERMINAL_NETMAP)


if __name__ == "__main__":
    unittest.main()
