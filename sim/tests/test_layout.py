"""Selected charge-pump layout stream: pin set, record binding, regeneration and the toolchain pin guard (issue #54).

Pure Python for the pin set, the record and the toolchain guard (a stand-in
``klt`` answers the guard, so nothing here skips). The regeneration tests need
the pinned ``klayout`` package and ``klt``: they skip without them and fail
under ``REQUIRE_SIM=1`` (CI), like the simulator-gated tests.
"""

import functools
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "sim"
LAYOUT = ROOT / "layout"
DESIGN = ROOT / "design"
sys.path.insert(0, str(SIM))
sys.path.insert(0, str(LAYOUT))
import generate_layout  # noqa: E402
import toolchain_pin  # noqa: E402
from harness import simgate  # noqa: E402
from harness.strict_json import no_duplicate_keys  # noqa: E402

GENERATOR = LAYOUT / "generate_layout.py"
STREAM = LAYOUT / "charge_pump.gds"
RECORD = LAYOUT / "record.json"
PINS = LAYOUT / "toolchain.json"
NETLIST = DESIGN / "charge_pump.spice"
REQUIREMENTS = ROOT / "signoff/requirements.txt"
INTERFACE = ["vdd", "vss", "en", "vout", "pgood"]
COMMIT = "046ba74652fc096bd97071fc3237f7159dd40183"
OTHER_COMMIT = "f" * 40
PDK_STAMP = "open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
OTHER_PDK = "open_pdks " + "0" * 40
PARASITICS = {
    ("oscillator", "cr0 r0 vss {wire_c}"),
    ("oscillator", "cr1 r1 vss {wire_c}"),
    ("oscillator", "cr2 r2 vss {wire_c}"),
    ("charge_pump", "cpa cfa vss 1.8004p"),
    ("charge_pump", "cpb cfb vss 1.8004p"),
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def record():
    return json.loads(RECORD.read_text(), object_pairs_hook=no_duplicate_keys)


def netlist_pins():
    match = re.search(r"(?m)^\.subckt charge_pump (.+)$", NETLIST.read_text())
    return match.group(1).split()


def requirement(name):
    matches = re.findall(r"(?m)^%s==(.+)$" % re.escape(name), REQUIREMENTS.read_text())
    assert len(matches) == 1, matches
    return matches[0]


def run_generator(*argv, generator=GENERATOR, cwd=ROOT, env=None):
    return subprocess.run([sys.executable, str(generator), *argv], cwd=cwd, env=env,
                          capture_output=True, text=True, check=False)


def copy_tree(temp):
    """A clean-checkout copy of everything the generator reads."""
    for folder in ("layout", "design", "sim/harness"):
        shutil.copytree(ROOT / folder, Path(temp) / folder, ignore=shutil.ignore_patterns("__pycache__"))
    return Path(temp)


COMMANDS = ("drc", "pdk", "signoff", "extract", "lvs", "ring-check", "tap-distance")


def fake_klt(folder, version="0.9.2", commands=COMMANDS, identity=None, pdk=PDK_STAMP, pdk_exit=0):
    """A stand-in ``klt`` (a Python script, plus a ``bin/klt`` wrapper) answering the guard's four calls."""
    identity = IDENTITY if identity is None else identity
    script = Path(folder) / "fake_klt.py"
    script.write_text(f'''
import json, sys
args = sys.argv[1:]
if args == ["--version"]:
    print("klt {version}")
elif args == ["--help"]:
    print("usage: klt [-h]")
    for name in {commands!r}:
        print("  " + name.ljust(14) + " summary")
elif args[:2] == ["version", "--format"]:
    print(json.dumps({identity!r}))
elif args[:2] == ["pdk", "find"]:
    print(json.dumps({{"root": "/pdk", "variant": "gf180mcuD", "version": {pdk!r}, "has_pcell_library": True}}))
    sys.exit({pdk_exit})
else:
    sys.exit(2)
''')
    bindir = Path(folder) / "bin"
    bindir.mkdir(exist_ok=True)
    wrapper = bindir / "klt"
    wrapper.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n')
    wrapper.chmod(0o755)
    return script


def _can_generate():
    return importlib.util.find_spec("klayout") is not None and shutil.which("klt") is not None


def requires_layout(can_generate):
    """Skip without the layout toolchain; fail when REQUIRE_SIM (CI) is set."""

    def decorate(fn):
        @functools.wraps(fn)
        def wrapper(self, *args, **kwargs):
            if not can_generate():
                if simgate.require_sim_enabled():
                    self.fail("REQUIRE_SIM is set but the layout toolchain is unavailable: needs klayout and klt")
                raise unittest.SkipTest("needs klayout and klt")
            return fn(self, *args, **kwargs)

        return wrapper

    return decorate


def flattened():
    root, devices, interface, undrawn = generate_layout.flatten(NETLIST.read_text())
    units = {}
    for device in devices:
        units[device.model] = units.get(device.model, 0) + device.m
    return root, devices, list(interface), undrawn, units


class PinSet(unittest.TestCase):
    def test_record_pins_are_the_design_interface(self):
        data = record()
        self.assertEqual(netlist_pins(), INTERFACE)
        self.assertEqual(data["interface"]["subckt"], "charge_pump")
        self.assertEqual(data["interface"]["pins"], INTERFACE)
        self.assertEqual([pin["name"] for pin in data["pins"]], INTERFACE)
        self.assertTrue({"vdd", "vss"} <= set(data["interface"]["pins"]))
        for pin in data["pins"]:
            self.assertEqual((pin["layer"], pin["label_layer"]), ([81, 0], [81, 10]))
            self.assertEqual(pin["size_um"], [20.0, 20.0])

    def test_generator_reads_the_pins_from_the_netlist(self):
        root, _, interface, _, _ = flattened()
        self.assertEqual(root.cell_name, "CHARGE_PUMP")
        self.assertEqual(interface, INTERFACE)

    def test_flatten_inventory_matches_the_design(self):
        _, devices, _, undrawn, units = flattened()
        self.assertEqual(units["cap_mim_2f0_m4m5_noshield"], 2 * 56 + 109 + 25)
        self.assertEqual(units["pnp_05p00x05p00"], 10)
        self.assertEqual((units["nfet_06v0"], units["pfet_06v0"]), (64, 24))
        self.assertEqual({(sub, line) for sub, line in undrawn}, PARASITICS)
        self.assertNotIn("nfet_10v0_asym", units)
        by_path = {device.path: device for device in devices}
        switch = by_path["xcore.xn1.xm"]
        self.assertEqual((switch.model, switch.width, switch.length, switch.m), ("nfet_06v0", 40.0, 0.7, 10))
        start = by_path["xcore.xref.xstart.xr"]
        self.assertEqual((start.model, start.width, start.length, start.m), ("ppolyf_u_1k", 1.0, 700.0, 1))

    def test_refused_unclassified_and_malformed_devices_are_errors(self):
        cases = {
            "xn d g s b nfet_10v0_asym w=1u": "refused",
            "xn d g s b nfet_99v9 w=1u l=1u": "unclassified device",
            "xn d g s b nfet_06v0 w=1u l=1u m=2.5": "m must be a positive integer",
            "xr a b vss poly units={wid}": "unknown parameter",
        }
        for line, message in cases.items():
            with self.subTest(line=line):
                text = (".subckt poly a b vss params: units=5 wid=1u\n"
                        "xr a b vss ppolyf_u_1k r_width={wid} r_length={units*wid}\n.ends\n"
                        ".subckt charge_pump vdd vss\n" + line + "\n.ends\n")
                with self.assertRaisesRegex(generate_layout.DesignError, re.escape(message)):
                    generate_layout.flatten(text)
        with self.assertRaisesRegex(generate_layout.DesignError, "no .subckt charge_pump"):
            generate_layout.flatten(".subckt poly a b vss\n.ends\n")
        with self.assertRaisesRegex(generate_layout.DesignError, "statement outside a subcircuit"):
            generate_layout.flatten("r1 a b 1k\n.subckt other a b\n.ends\n")

    def test_spice_values_and_expressions(self):
        evaluate = generate_layout.evaluate
        self.assertAlmostEqual(evaluate("40u", {}), 40e-6)
        self.assertAlmostEqual(evaluate("1.8004p", {}), 1.8004e-12)
        self.assertAlmostEqual(evaluate("{w*0.18u}", {"w": 40e-6}), 40e-6 * 0.18e-6)
        self.assertAlmostEqual(evaluate("{units*wid}", {"units": 31.5, "wid": 1e-6}), 31.5e-6)
        self.assertAlmostEqual(evaluate("{2*(w+0.18u)}", {"w": 4e-6}), 2 * (4e-6 + 0.18e-6))
        for token in ("40x", "{w+}", "{unknown*2}", "__import__('os').system('')", "w"):
            with self.subTest(token=token), self.assertRaises(generate_layout.DesignError):
                evaluate(token, {"w": 1e-6})


class Record(unittest.TestCase):
    def test_record_binds_the_committed_stream_and_its_inputs(self):
        data = record()
        raw = STREAM.read_bytes()
        self.assertEqual(data["stream"]["sha256"], digest(raw))
        self.assertEqual(data["stream"]["bytes"], len(raw))
        self.assertEqual(data["stream"]["path"], "layout/charge_pump.gds")
        self.assertEqual((data["cell"], data["stream"]["library"]), ("CHARGE_PUMP", "CHARGE_PUMP"))
        self.assertEqual(data["stream"]["write_timestamps"], False)
        self.assertEqual(set(data["inputs"]), {"design_netlist", "netlist_generator", "layout_generator",
                                               "toolchain_pin", "layout_toolchain"})
        for name, path in (("design_netlist", NETLIST), ("netlist_generator", DESIGN / "generate_netlist.py"),
                           ("layout_generator", GENERATOR), ("toolchain_pin", LAYOUT / "toolchain_pin.py"),
                           ("layout_toolchain", PINS)):
            self.assertEqual(digest(path.read_bytes()), data["inputs"][name]["sha256"], name)
            self.assertEqual(data["inputs"][name]["path"], path.relative_to(ROOT).as_posix())

    def test_record_outline_hierarchy_and_layer_map_describe_the_design(self):
        data = record()
        self.assertEqual(set(data["outline_um"]), {"left", "bottom", "width", "height"})
        self.assertEqual((data["outline_um"]["left"], data["outline_um"]["bottom"]), (0.0, 0.0))
        self.assertGreater(data["outline_um"]["width"], 0)
        self.assertGreater(data["outline_um"]["height"], 0)
        self.assertEqual({tile["cell"] for tile in data["tiles"]}, {"XCORE", "XCA", "XCB", "XCO"})

        def nodes(node):
            return sum(1 + nodes(sub) for sub in node.subs)

        root, devices, _, _, units = flattened()
        unit_cells = len({(device.model, device.width, device.length) for device in devices})
        self.assertEqual(data["hierarchy"]["cells"], 1 + nodes(root) + len(devices) + unit_cells)
        self.assertEqual(data["hierarchy"]["instances"], nodes(root) + len(devices) + sum(units.values()))
        self.assertEqual(len(data["unit_pcells"]), unit_cells)
        self.assertEqual(sum(row["instances"] for row in data["unit_pcells"]), sum(units.values()))
        self.assertEqual({model: row["units"] for model, row in data["devices"].items()}, units)
        for model, row in data["devices"].items():
            self.assertEqual(row["instances"], sum(1 for device in devices if device.model == model), model)

        drawn = {(row["layer"], row["datatype"]) for row in data["layer_map"]}
        self.assertTrue({(81, 0), (81, 10), (46, 0), (41, 0), (34, 0), (34, 10), (33, 0), (22, 0), (21, 0), (31, 0), (32, 0), (62, 0)}
                        <= drawn, drawn)
        self.assertTrue(all(row["name"] and row["shapes"] > 0 for row in data["layer_map"]), data["layer_map"])

    def test_every_poly_resistor_is_drawn_with_the_high_rs_pcell_at_its_design_voltage(self):
        """#114: the deck keys the 1 kΩ/□ class on the Resistor (62/0) marker only the high-Rs PCell draws."""
        self.assertEqual(generate_layout.MODELS["ppolyf_u_1k"], ("res", "draw_ppolyf_u_high_Rs_res", "3.3V"))
        self.assertEqual(generate_layout.MODELS["ppolyf_u_1k_6p0"], ("res", "draw_ppolyf_u_high_Rs_res", "5/6V"))
        self.assertNotIn("draw_ppolyf_u_res", {entry[1] for entry in generate_layout.MODELS.values()})
        rows = {row["cell"]: row for row in record()["unit_pcells"]}
        self.assertNotIn("draw_ppolyf_u_res", {row["pcell"] for row in rows.values()})
        volt = {"ppolyf_u_1k": "3.3V", "ppolyf_u_1k_6p0": "5/6V"}
        seen = {}
        for device in flattened()[1]:
            if device.model not in volt:
                continue
            name = f"{device.model.upper()}_W{generate_layout.fmt(device.width)}_L{generate_layout.fmt(device.length)}"
            self.assertEqual(rows[name]["pcell"], "draw_ppolyf_u_high_Rs_res", name)
            self.assertEqual(rows[name]["params"], {"l": device.length, "w": device.width, "deepnwell": False,
                                                   "pcmpgr": False, "volt": volt[device.model]}, name)
            seen.setdefault(device.model, set()).add(name)
        self.assertEqual(seen["ppolyf_u_1k"], {"PPOLYF_U_1K_W1_L10", "PPOLYF_U_1K_W1_L700", "PPOLYF_U_1K_W1_L5",
                                               "PPOLYF_U_1K_W1_L48", "PPOLYF_U_1K_W1_L1P25", "PPOLYF_U_1K_W1_L0P8",
                                               "PPOLYF_U_1K_W1_L60"})
        self.assertEqual(len(seen["ppolyf_u_1k_6p0"]), 5)
        self.assertEqual(sum(rows[name]["instances"] for name in seen["ppolyf_u_1k"]), 7)
        self.assertEqual(sum(rows[name]["instances"] for name in seen["ppolyf_u_1k_6p0"]), 6)
        resistor = next(row for row in record()["layer_map"] if (row["layer"], row["datatype"]) == (62, 0))
        self.assertEqual((resistor["name"], resistor["shapes"]), ("Resistor", len(seen["ppolyf_u_1k"]) + len(seen["ppolyf_u_1k_6p0"])))

    def test_record_makes_no_area_density_or_signal_connectivity_claim(self):
        claims = record()["claims"]
        self.assertTrue(claims["area"].startswith("none:"), claims["area"])
        self.assertIn("#55", claims["area"])
        self.assertIn("#56", claims["area"])
        self.assertTrue(claims["connectivity"].startswith("body rails only (#115):"), claims["connectivity"])
        for needle in ("guard ring", "P+", "N+", "Metal1/LABEL (34/10)", "design/charge_pump.spice", "VSS", "VDD", "VOUT",
                       "XCORE.VR", "PNP", "not routed", "#113", "no signal interconnect", "no fill"):
            self.assertIn(needle, claims["connectivity"])
        self.assertEqual(claims["drc"], "not run on this stream (#55)")
        self.assertTrue(claims["lvs"].startswith("mismatch on this stream (#56)"), claims["lvs"])
        self.assertIn("layout/lvs/report.json", claims["lvs"])
        self.assertIn("no connectivity is claimed", claims["lvs"])
        self.assertIn("nfet_10v0_asym", claims["refused_pcells"])

    def test_record_is_host_independent_and_pinned(self):
        for needle in ("/home/", "/tmp/", "/Users/", "resolved_via", "2026-"):
            self.assertNotIn(needle, RECORD.read_text())
        environment = record()["environment"]
        self.assertEqual(environment["klt"], {"version": requirement("klayout-tools"), "git_commit": COMMIT})
        self.assertEqual(environment["klayout"], requirement("klayout"))
        self.assertEqual(environment["pdk"]["version"], PDK_STAMP)
        self.assertRegex(environment["pdk"]["pcell_library_sha256"], r"^[0-9a-f]{64}$")

    def test_readme_and_record_agree_on_what_is_not_claimed(self):
        text = (LAYOUT / "README.md").read_text()
        for needle in ("Nothing is routed", "No area or density claim is made", "#55", "#56", "nfet_10v0_asym",
                       "generate_layout.py --check", "signoff/requirements.txt", "#115", "guard ring", "layout/taps/report.json"):
            self.assertIn(needle, text)


#: body net -> (rail label, unit devices): the design's three PMOS rails and its one NMOS rail (#115)
MOS_RAILS = {"vss": ("VSS", 146), "vdd": ("VDD", 48), "vout": ("VOUT", 20), "xcore.vr": ("XCORE.VR", 81)}


def stream():
    import klayout.db as db  # noqa: PLC0415

    layout = db.Layout()
    layout.read(str(STREAM))
    return layout


def ring_of(region):
    """The one polygon of a merged region that has a hole: a guard ring."""
    merged = region.merged()
    rings = [p for p in merged.each() if p.holes() == 1]
    assert len(rings) == 1, [p.holes() for p in merged.each()]
    return rings[0]


def covers(region, other):
    """Whether ``region`` covers every shape of ``other`` (a region with a hole covers its own band)."""
    return (other - region).is_empty()


def flat(cell, layer):
    """The cell's own shapes on ``layer`` together with those of the unit instances it holds."""
    import klayout.db as db  # noqa: PLC0415

    region = db.Region(cell.shapes(layer))
    for inst in cell.each_inst():
        region.insert(db.Region(inst.cell.shapes(layer)).transformed(inst.trans))
    return region


class BodyRails(unittest.TestCase):
    """#115: every MOS device cell carries a guard ring strapped to its units' bulk ties, labelled with its body net."""

    @classmethod
    def setUpClass(cls):
        cls.devices = flattened()[1]
        cls.by_path = {device.path: device for device in cls.devices}
        cls.mos = [device for device in cls.devices if generate_layout.MODELS[device.model][0] == "mos"]
        cls.cells = {row["cell"]: row for row in record()["body_rails"]["cells"]}

    def test_device_nets_are_the_design_nets_resolved_through_the_hierarchy(self):
        self.assertEqual(self.by_path["xcore.xref.xctl.xp1.xt"].nets,
                         ("xcore.xref.xctl.m", "xcore.xref.small", "xcore.xref.xctl.s", "vdd"))
        self.assertEqual(self.by_path["xcore.xosc.xpand1.xm"].nets[3], "xcore.vr")
        self.assertEqual(self.by_path["xcore.xpg.xinv.xp"].nets[3], "xcore.vr")
        self.assertEqual(self.by_path["xcore.xp1.xm"].nets[3], "vout")
        self.assertEqual(self.by_path["xcore.xsh.xclamp.xt"].nets[3], "vss")
        self.assertEqual(self.by_path["xcore.xref.xsmall"].nets, ("vss", "vss", "xcore.xref.small"))
        units = {}
        for device in self.mos:
            label, count = units.get(device.nets[3], (generate_layout.rail_label(device.nets[3]), 0))
            units[device.nets[3]] = (label, count + device.m)
        self.assertEqual(units, MOS_RAILS)
        self.assertEqual(len(self.mos), 49)
        self.assertTrue(all(device.model.startswith("nfet") == (device.nets[3] == "vss") for device in self.mos))

    def test_rail_labels_are_upper_case_so_klt_keeps_the_rail_islands_internal(self):
        self.assertEqual(generate_layout.rail_label("vdd"), "VDD")
        self.assertEqual(generate_layout.rail_label("xcore.vr"), "XCORE.VR")
        for needle in ("upper case", "top_cell_pins", "case-insensitive"):
            self.assertIn(needle, generate_layout.rail_label.__doc__)

    def test_tap_distance_bound_is_the_pdk_rule_and_names_its_source(self):
        self.assertEqual(generate_layout.TAP_DISTANCE_UM, {"3.3V": 20.0, "5/6V": 15.0})
        for needle in ("DF.13", "DF.14", "20 um", "15 um", "rule_decks/comp.rb"):
            self.assertIn(needle, generate_layout.TAP_DISTANCE_SOURCE)

    def test_record_body_rails_section_states_what_is_drawn(self):
        section = record()["body_rails"]
        self.assertEqual(section["issue"], 115)
        self.assertEqual(section["label_layer"], [34, 10])
        self.assertEqual(section["ring"]["layers"],
                         {"nmos": [[22, 0], [31, 0], [33, 0], [34, 0]], "pmos": [[21, 0], [22, 0], [32, 0], [33, 0], [34, 0]]})
        for key, value in (("gap_um", 1.0), ("width_um", 0.6), ("contact_um", 0.22), ("contact_pitch_um", 0.5),
                           ("implant_enclosure_um", 0.16), ("nwell_enclosure_um", 0.16)):
            self.assertEqual(section["ring"][key], value, key)
        self.assertEqual(section["tap_distance"], {"bound_um": generate_layout.TAP_DISTANCE_UM,
                                                   "source": generate_layout.TAP_DISTANCE_SOURCE})
        self.assertEqual(len(section["cells"]), 49)
        self.assertEqual(set(self.cells), {device.cell_name for device in self.mos})
        for device in self.mos:
            row = self.cells[device.cell_name]
            self.assertEqual((row["model"], row["units"], row["body_net"], row["label"]),
                             (device.model, device.m, device.nets[3], generate_layout.rail_label(device.nets[3])), device.path)
            self.assertEqual(row["ring"], "p-substrate" if device.model.startswith("nfet") else "n-well", device.path)
            self.assertEqual((row["bbox_um"][0] < 0, row["bbox_um"][1] < 0), (True, True), device.path)
        self.assertEqual(section["rails"], {label: {"body_net": net, "cells": sum(1 for d in self.mos if d.nets[3] == net), "units": count}
                                            for net, (label, count) in MOS_RAILS.items()})
        pnps = [device for device in self.devices if generate_layout.MODELS[device.model][0] == "pnp"]
        self.assertEqual(len(section["pnp_ties"]), len(pnps))
        for row, device in zip(section["pnp_ties"], pnps, strict=True):
            self.assertEqual((row["cell"], row["collector_net"], row["base_net"], row["collector_label"], row["base_label"]),
                             (device.cell_name, device.nets[0], device.nets[1], "VSS", "VSS"))
        self.assertEqual(section["pnp_placeholders"], ["I1_default_B", "I1_default_C"])
        for needle in ("layout/taps/report.json", "ring-check", "tap-distance"):
            self.assertIn(needle, section["checks"])

    @requires_layout(_can_generate)
    def test_every_mos_device_cell_has_a_closed_ring_on_diffusion_implant_and_metal(self):
        """Reads the stream: on diffusion, on the body's implant and on Metal1 the cell holds exactly one ring,
        all three of one outline, the ring's contacts on diffusion under metal, Nwell over a PMOS ring and none
        in an NMOS cell, and one label, the body net, on the ring's Metal1."""
        import klayout.db as db  # noqa: PLC0415

        layout = stream()
        layer = {name: layout.layer(*pair) for name, pair in
                 (("nwell", (21, 0)), ("comp", (22, 0)), ("pplus", (31, 0)), ("nplus", (32, 0)), ("contact", (33, 0)),
                  ("metal", (34, 0)), ("label", (34, 10)))}
        for cell_name, row in sorted(self.cells.items()):
            cell = layout.cell(cell_name)
            nmos = row["ring"] == "p-substrate"
            region = {name: flat(cell, index) for name, index in layer.items() if name != "label"}
            diffusion = ring_of(region["comp"])
            metal = ring_of(region["metal"])
            self.assertEqual(metal.bbox(), diffusion.bbox(), cell_name)
            self.assertEqual(ring_of(region["pplus" if nmos else "nplus"]).bbox(), diffusion.bbox().enlarged(160, 160), cell_name)
            box = diffusion.bbox()
            self.assertEqual([round(v * layout.dbu, 3) for v in (box.left, box.bottom, box.width(), box.height())],
                             [round(v, 3) for v in row["bbox_um"]], cell_name)
            units = db.Region()
            for inst in cell.each_inst():
                units.insert(inst.bbox())
            self.assertTrue(covers(db.Region(box), units), cell_name)
            self.assertTrue((units & db.Region(diffusion)).is_empty(), cell_name)
            if nmos:
                self.assertTrue(region["nwell"].is_empty(), cell_name)
            else:
                self.assertTrue(covers(region["nwell"], region["comp"]), cell_name)
                self.assertTrue(covers(region["nwell"], region["nplus"]), cell_name)
            contacts = region["contact"]
            self.assertGreater(contacts.count(), 20, cell_name)
            self.assertTrue(covers(region["comp"], contacts), cell_name)
            self.assertTrue(covers(region["metal"], contacts), cell_name)
            self.assertGreater(contacts.inside(db.Region(diffusion)).count(), 20, cell_name)
            texts = [s.text for s in cell.shapes(layer["label"]).each() if s.is_text()]
            self.assertEqual([t.string for t in texts], [row["label"]], cell_name)
            self.assertTrue(covers(region["metal"], db.Region(db.Box(texts[0].x - 1, texts[0].y - 1, texts[0].x + 1, texts[0].y + 1))), cell_name)

    @requires_layout(_can_generate)
    def test_every_units_bulk_tie_is_strapped_to_the_ring_on_metal(self):
        """Reads the stream: each unit's own bulk tie (its diffusion of the body's doping) has Metal1 that is part
        of the one Metal1 ring polygon, so the ring's label reaches every unit's body."""
        import klayout.db as db  # noqa: PLC0415

        layout = stream()
        metal, comp = layout.layer(34, 0), layout.layer(22, 0)
        pplus, nplus = layout.layer(31, 0), layout.layer(32, 0)
        for cell_name, row in sorted(self.cells.items()):
            cell = layout.cell(cell_name)
            rail = db.Region(ring_of(flat(cell, metal)))
            instances = list(cell.each_inst())
            self.assertEqual(len(instances), row["units"], cell_name)
            for inst in instances:
                unit = inst.cell
                tie = db.Region(unit.shapes(comp)) & db.Region(unit.shapes(pplus if row["ring"] == "p-substrate" else nplus))
                self.assertEqual(tie.count(), 1, cell_name)
                tie_metal = (db.Region(unit.shapes(metal)) & tie).transformed(inst.trans)
                self.assertEqual(tie_metal.count(), 1, cell_name)
                self.assertTrue(covers(rail, tie_metal), (cell_name, inst.trans))

    @requires_layout(_can_generate)
    def test_pnp_tie_rings_carry_the_design_nets_not_the_pdk_placeholders(self):
        """Reads the stream: the BJT PCell's ``I1_default_C``/``I1_default_B`` placeholders are gone from the unit;
        each PNP device cell labels its collector and base rings with its own nets, and keeps ``I1_default_E``."""
        import klayout.db as db  # noqa: PLC0415

        layout = stream()
        label, metal = layout.layer(34, 10), layout.layer(34, 0)
        unit = layout.cell("PNP_05P00X05P00")
        self.assertEqual([s.text.string for s in unit.shapes(label).each() if s.is_text()], ["I1_default_E"])
        for row in record()["body_rails"]["pnp_ties"]:
            cell = layout.cell(row["cell"])
            texts = [s.text for s in cell.shapes(label).each() if s.is_text()]
            self.assertEqual([t.string for t in texts], ["VSS"] * 8, row["cell"])  # four collector rings' labels, four base
            merged = flat(cell, metal).merged()
            for text in texts:
                if text.string == "VSS":
                    self.assertTrue(covers(merged, db.Region(db.Box(text.x - 1, text.y - 1, text.x + 1, text.y + 1))),
                                    (row["cell"], text.x, text.y))


IDENTITY = {"git_commit": COMMIT, "is_release": True, "dirty": False}
HELP = ("usage: klt [-h]\n\n  drc         run DRC\n  pdk         find the PDK\n  signoff     grade evidence\n"
        "  extract     extract a netlist\n  lvs         compare netlists\n  ring-check  assert a closed ring\n"
        "  tap-distance  assert tap reach\n")


class ToolchainPin(unittest.TestCase):
    """layout/toolchain.json pins the toolchain; check() and require_pinned() see every drift."""

    CONFORMING = dict(version_text="klt 0.9.2", help_text=HELP, identity=IDENTITY,
                      klayout_version="0.30.14", pdk_version=PDK_STAMP)

    def drifts(self, **overrides):
        state = {**self.CONFORMING, **overrides}
        return toolchain_pin.check(state["version_text"], state["help_text"], state["identity"],
                                   state["klayout_version"], state["pdk_version"], toolchain_pin.load_pins())

    def test_committed_pin_is_well_formed_and_agrees_with_the_other_pins(self):
        pins = toolchain_pin.load_pins()
        self.assertEqual(set(pins), set(toolchain_pin.PIN_KEYS))
        self.assertEqual(pins["klt_version"], requirement("klayout-tools"))
        self.assertEqual(pins["klayout_package_exact"], requirement("klayout"))
        self.assertEqual(pins["klt_install"], f"git+https://github.com/2AMLogic/klayout-tools@{COMMIT}")
        self.assertEqual(pins["klt_last_verified_commit"], COMMIT)
        self.assertEqual(pins["pdk_version"], json.loads((SIM / "toolchain.json").read_text())["pdk_version"])
        self.assertEqual(pins["klt_required_commands"], list(COMMANDS))
        self.assertEqual(self.drifts(), [])
        self.assertEqual(toolchain_pin.commands_in_help(HELP), list(COMMANDS))

    def test_version_drift(self):
        for version in ("klt 0.9.3.dev6074+g439a0a2c79de", "klt 0.9.1", "klt 0.9.2.post1", ""):
            with self.subTest(version=version):
                (drift,) = self.drifts(version_text=version)
                self.assertEqual((drift.tool, drift.pinned, drift.found), ("klt", "0.9.2", version or "unknown"))
                self.assertIn("floating version", drift.detail)
        self.assertEqual(self.drifts(version_text="  klt 0.9.2\n"), [])

    def test_missing_subcommand_is_drift(self):
        drifts = self.drifts(help_text="usage: klt\n  drc      run DRC\n  pdk      find the PDK\n")
        self.assertEqual([(d.tool, d.pinned, d.found) for d in drifts],
                         [("klt", name, "absent") for name in COMMANDS[2:]])
        self.assertEqual([d.pinned for d in self.drifts(help_text="usage: klt\n")], list(COMMANDS))

    def test_unpinned_build_identity_is_drift(self):
        for identity in (None, {}, {**IDENTITY, "git_commit": OTHER_COMMIT}, {**IDENTITY, "is_release": False},
                        {**IDENTITY, "dirty": True}, "0.9.2"):
            with self.subTest(identity=identity):
                (drift,) = self.drifts(identity=identity)
                self.assertEqual((drift.tool, drift.pinned), ("klt", COMMIT))
                self.assertIn("clean release build", drift.detail)

    def test_klayout_release_drift(self):
        for version in ("0.30.13", "0.30.15", "0.31.0"):
            with self.subTest(version=version):
                (drift,) = self.drifts(klayout_version=version)
                self.assertEqual((drift.tool, drift.pinned, drift.found), ("klayout", "== 0.30.14", version))
        for version in ("", "unknown", "0.29.9"):
            with self.subTest(version=version):
                drifts = self.drifts(klayout_version=version)
                self.assertEqual({d.pinned for d in drifts}, {">= 0.30", "== 0.30.14"})
                self.assertTrue(all(d.found == (version or "unknown") for d in drifts))

    def test_pdk_revision_drift(self):
        (drift,) = self.drifts(pdk_version=OTHER_PDK)
        self.assertEqual((drift.tool, drift.pinned, drift.found), ("pdk", PDK_STAMP, OTHER_PDK))
        (drift,) = self.drifts(pdk_version="")
        self.assertEqual((drift.tool, drift.found), ("pdk", "unknown"))

    def test_every_drift_at_once_lists_each_tool(self):
        drifts = self.drifts(version_text="klt 0.9.3.dev6074", help_text="", identity={}, klayout_version="", pdk_version="")
        self.assertEqual(len(drifts), len(toolchain_pin.load_pins()["klt_required_commands"]) + 5)
        self.assertEqual({d.tool for d in drifts}, {"klt", "klayout", "pdk"})
        text = toolchain_pin.format_drifts(drifts, toolchain_pin.load_pins())
        for needle in ("layout toolchain drift", "found klt 0.9.3.dev6074", "Nothing was generated",
                       "pip install klayout-tools==0.9.2", "pip install klayout==0.30.14",
                       "ciel enable --pdk-family gf180mcu " + PDK_STAMP.split()[1], "klayout-tools@" + COMMIT):
            self.assertIn(needle, text)

    def test_malformed_pins_are_refused(self):
        base = toolchain_pin.load_pins()
        bad = {
            "typo": {**base, "klt_verison": "0.9.2"},
            "branch install": {**base, "klt_install": "git+https://github.com/2AMLogic/klayout-tools@main"},
            "short commit": {**base, "klt_last_verified_commit": "046ba74"},
            "install and commit disagree": {**base, "klt_last_verified_commit": OTHER_COMMIT},
            "floating version": {**base, "klt_version": "0.9.3.dev6074"},
            "empty commands": {**base, "klt_required_commands": []},
            "duplicate commands": {**base, "klt_required_commands": ["drc", "drc"]},
            "bare pdk hash": {**base, "pdk_version": "f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"},
            "non-object": [],
        }
        for label, pins in bad.items():
            with self.subTest(label=label), self.assertRaises(toolchain_pin.PinsError):
                toolchain_pin.validate_pins(pins)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "toolchain.json"
            path.write_text(json.dumps(base)[:-1] + ', "klt_version": "0.9.2"}')
            with self.assertRaisesRegex(toolchain_pin.PinsError, "duplicate JSON object key 'klt_version'"):
                toolchain_pin.load_pins(Path(temp))
            path.write_text("{not json")
            with self.assertRaisesRegex(toolchain_pin.PinsError, "is not valid JSON"):
                toolchain_pin.load_pins(Path(temp))

    def require(self, script, klayout_version="0.30.14", pins_dir=None):
        """require_pinned() against a stand-in klt; a fake klayout module stands in for the import."""
        fake = types.ModuleType("klayout")
        fake.__version__ = klayout_version
        with patch.dict(sys.modules, {"klayout": fake}), patch.object(toolchain_pin, "HERE", pins_dir or LAYOUT):
            return toolchain_pin.require_pinned((sys.executable, str(script)))

    def test_require_pinned_accepts_the_pinned_toolchain(self):
        with tempfile.TemporaryDirectory() as temp:
            pins, report = self.require(fake_klt(temp))
        self.assertEqual(pins["klt_version"], "0.9.2")
        self.assertEqual((report["root"], report["version"]), ("/pdk", PDK_STAMP))

    def test_require_pinned_fails_loudly_on_every_drift(self):
        cases = {
            "dev version": dict(version="0.9.3.dev6074+g439a0a2c79de", needle="floating version", listed=True),
            "missing command": dict(commands=("drc", "pdk"), needle="does not list the required subcommand", listed=True),
            "dirty build": dict(identity={**IDENTITY, "dirty": True}, needle="clean release build", listed=True),
            "other pdk": dict(pdk=OTHER_PDK, pdk_exit=6, needle="resolved a different PDK revision", listed=True),
            "pdk unusable": dict(pdk_exit=1, needle="exited 1"),
            "no json": dict(needle="printed no JSON report"),
        }
        for label, case in cases.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as temp:
                script = no_json_klt(temp) if label == "no json" else fake_klt(temp, **{
                    k: v for k, v in case.items() if k not in ("needle", "listed")})
                with self.assertRaises(toolchain_pin.ToolchainDrift) as caught:
                    self.require(script)
                message = str(caught.exception)
                self.assertIn(case["needle"], message)
                self.assertEqual("Install the pinned tools" in message, case.get("listed", False), message)
        with tempfile.TemporaryDirectory() as temp:
            script = fake_klt(temp)
            with self.assertRaisesRegex(toolchain_pin.ToolchainDrift, "== 0.30.14"):
                self.require(script, klayout_version="0.30.13")
            with self.assertRaisesRegex(toolchain_pin.ToolchainDrift, "found unknown"):
                self.require(script, klayout_version="")
            with self.assertRaisesRegex(toolchain_pin.ToolchainDrift, "exited 2"):
                self.require(Path(temp) / "no-such-klt")
            with self.assertRaisesRegex(toolchain_pin.ToolchainDrift, "pins nothing"):
                self.require(script, pins_dir=Path(temp))

    def test_generator_cli_fails_loudly_on_a_drifted_or_missing_pin(self):
        with tempfile.TemporaryDirectory() as temp:
            root = copy_tree(temp)
            fake_klt(temp, version="0.9.3.dev6074+g439a0a2c79de", pdk=OTHER_PDK, pdk_exit=6)
            env = {**os.environ, "PATH": str(Path(temp) / "bin") + os.pathsep + os.environ["PATH"]}
            copied = root / "layout/generate_layout.py"

            def run_copy():
                return run_generator("--check", generator=copied, cwd=root, env=env)

            drifted = run_copy()
            self.assertEqual(drifted.returncode, 3)
            self.assertEqual(drifted.stdout, "")
            self.assertIn("layout toolchain drift", drifted.stderr)
            self.assertIn("found klt 0.9.3.dev6074+g439a0a2c79de", drifted.stderr)
            self.assertIn("pip install klayout-tools==0.9.2", drifted.stderr)
            self.assertIn("resolved a different PDK revision than the pin", drifted.stderr)
            self.assertEqual(drifted.stderr.count(" - pdk:"), 1, drifted.stderr)
            (root / "layout/toolchain.json").unlink()
            unpinned = run_copy()
            self.assertEqual(unpinned.returncode, 3)
            self.assertIn("pins nothing", unpinned.stderr)


def no_json_klt(folder):
    """A ``klt`` whose ``pdk find`` exits 0 without printing JSON."""
    script = Path(folder) / "no_json_klt.py"
    script.write_text(
        "import json, sys\n"
        "args = sys.argv[1:]\n"
        "if args == ['--version']:\n    print('klt 0.9.2')\n"
        "elif args[:2] == ['version', '--format']:\n    print(json.dumps(%r))\n"
        "elif args[:2] == ['pdk', 'find']:\n    print('not json')\n" % IDENTITY
    )
    return script


class Regeneration(unittest.TestCase):
    @requires_layout(_can_generate)
    def test_check_passes_on_the_committed_stream(self):
        result = run_generator("--check")
        self.assertEqual(result.returncode, 0, result.stderr)

    @requires_layout(_can_generate)
    def test_fresh_generation_matches_the_recorded_hash_and_pins(self):
        pins, pdk_report = toolchain_pin.require_pinned()
        data, fresh = generate_layout.generate(Path(pdk_report["root"]) / pdk_report["variant"], pins, pdk_report)
        self.assertEqual(digest(data), record()["stream"]["sha256"])
        self.assertEqual(data, STREAM.read_bytes())
        self.assertEqual(fresh["interface"]["pins"], netlist_pins())
        self.assertEqual([pin["name"] for pin in fresh["pins"]], INTERFACE)
        self.assertEqual(generate_layout.render_record(fresh), RECORD.read_bytes())

    @requires_layout(_can_generate)
    def test_resistor_unit_cells_carry_the_marker_layers_of_their_voltage_class(self):
        """#114: every poly resistor carries Resistor (62/0); only the 6 V one carries Dualgate (55/0)."""
        import klayout.db as db  # noqa: PLC0415

        layout = db.Layout()
        layout.read(str(STREAM))
        resistor, dualgate = layout.layer(62, 0), layout.layer(55, 0)
        checked = 0
        for row in record()["unit_pcells"]:
            if not row["model"].startswith("ppolyf_u_1k"):
                continue
            cell = layout.cell(row["cell"])
            self.assertEqual(cell.shapes(resistor).size(), 1, row["cell"])
            self.assertEqual(cell.shapes(dualgate).size() > 0, row["params"]["volt"] == "5/6V", row["cell"])
            checked += 1
        self.assertEqual(checked, 12)

    @requires_layout(_can_generate)
    def test_check_fails_on_a_mutated_copy(self):
        for name in ("charge_pump.gds", "record.json"):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as temp:
                root = copy_tree(temp)
                target = root / "layout" / name
                target.write_bytes(target.read_bytes()[:-1] + b" ")
                result = run_generator("--check", generator=root / "layout/generate_layout.py", cwd=root)
                self.assertEqual(result.returncode, 3)
                self.assertIn(f"{name}: differs", result.stderr)

    @requires_layout(_can_generate)
    def test_check_fails_when_the_stream_is_missing(self):
        with tempfile.TemporaryDirectory() as temp:
            root = copy_tree(temp)
            (root / "layout/charge_pump.gds").unlink()
            result = run_generator("--check", generator=root / "layout/generate_layout.py", cwd=root)
            self.assertEqual(result.returncode, 2)
            self.assertIn("charge_pump.gds: missing", result.stderr)


if __name__ == "__main__":
    unittest.main()
