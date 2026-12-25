"""Charge-pump layout generator tests for the pin set, record, placement and stream.

The regeneration and routing tests use the pinned KLayout and klt tools.
"""

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "sim"
LAYOUT = ROOT / "layout"
DESIGN = ROOT / "design"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(SIM))
sys.path.insert(0, str(LAYOUT))
import generate_layout  # noqa: E402
import toolchain_pin  # noqa: E402
from harness import simgate  # noqa: E402
from harness.strict_json import no_duplicate_keys  # noqa: E402
from sim.tests.support import sha256_hex  # noqa: E402

GENERATOR = LAYOUT / "generate_layout.py"
STREAM = LAYOUT / "charge_pump.gds"
RECORD = LAYOUT / "record.json"
PINS = LAYOUT / "toolchain.json"
HARNESS_TOOLCHAIN = SIM / "harness/toolchain.py"
HARNESS_STRICT_JSON = SIM / "harness/strict_json.py"
NETLIST = DESIGN / "charge_pump.spice"
REQUIREMENTS = ROOT / "signoff/requirements.txt"
INTERFACE = ["vdd", "vss", "en", "vout", "pgood"]
COMMIT = "046ba74652fc096bd97071fc3237f7159dd40183"
PDK_STAMP = "open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
PARASITICS = {
    ("oscillator", "cr0 r0 vss {wire_c}"),
    ("oscillator", "cr1 r1 vss {wire_c}"),
    ("oscillator", "cr2 r2 vss {wire_c}"),
    ("charge_pump", "cpa cfa vss 1.8004p"),
    ("charge_pump", "cpb cfb vss 1.8004p"),
}


#: Below this ``r_length`` (um) the PCell's salicide block, ``r_length`` + 0.2 by ``r_width`` + 0.56 at the
#: design's 1 um width, is under the 2 um2 minimum.
SHORT_RESISTOR_UM = 1.09
#: SB.13 of the PDK's sab.rb (um2), stated here rather than imported from the generator under test.
SAB_MIN_AREA_UM2 = 2.0


def undersized_sab(layout):
    """Every merged salicide-block shape of the flattened top cell under SB.13, as ``(area_um2, bbox_um)``."""
    from klayout import db  # noqa: PLC0415

    merged = db.Region(layout.top_cell().begin_shapes_rec(layout.layer(49, 0))).merged()
    found = []
    for polygon in merged.each():
        area = polygon.area() * layout.dbu**2
        if area < SAB_MIN_AREA_UM2 - 1e-9:
            box = polygon.bbox()
            found.append((round(area, 4), tuple(round(v * layout.dbu, 3) for v in (box.left, box.bottom, box.right, box.top))))
    return found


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


def flattened():
    root, devices, interface, undrawn = generate_layout.flatten(NETLIST.read_text())
    units = {}
    for device in devices:
        units[device.model] = units.get(device.model, 0) + device.m
    return root, devices, list(interface), undrawn, units


def resistor_geometry(text: str) -> list[tuple[float, float, float]]:
    """``(L, W, r)`` in um and ohms of every poly resistor card of an extracted netlist."""
    rows = []
    for line in text.splitlines():
        tokens = line.split()
        if not tokens or not tokens[0].startswith("X") or "ppolyf_u_1k" not in tokens:
            continue
        params = dict(token.split("=", 1) for token in tokens if "=" in token)
        rows.append((round(generate_layout.evaluate(params["L"].lower(), {}) * 1e6, 6),
                     round(generate_layout.evaluate(params["W"].lower(), {}) * 1e6, 6), float(params["r"])))
    return rows


def design_resistors() -> list[tuple[float, float, float]]:
    """``(r_length, r_width, r)`` the design means for every poly resistor, at 1000 ohms per square."""
    return sorted((device.length, device.width, 1000 * device.length / device.width)
                  for device in flattened()[1] if device.model.startswith("ppolyf_u_1k"))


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
        self.assertEqual(data["stream"]["sha256"], sha256_hex(raw))
        self.assertEqual(data["stream"]["bytes"], len(raw))
        self.assertEqual(data["stream"]["path"], "layout/charge_pump.gds")
        self.assertEqual((data["cell"], data["stream"]["library"]), ("CHARGE_PUMP", "CHARGE_PUMP"))
        self.assertEqual(data["stream"]["write_timestamps"], False)
        self.assertEqual(set(data["inputs"]), {"design_netlist", "netlist_generator", "layout_generator",
                                               "floorplan", "toolchain_pin", "layout_toolchain", "harness_toolchain",
                                               "harness_strict_json"})
        for name, path in (("design_netlist", NETLIST), ("netlist_generator", DESIGN / "generate_netlist.py"),
                           ("layout_generator", GENERATOR), ("toolchain_pin", LAYOUT / "toolchain_pin.py"),
                           ("floorplan", LAYOUT / "floorplan.json"), ("layout_toolchain", PINS), ("harness_toolchain", HARNESS_TOOLCHAIN),
                           ("harness_strict_json", HARNESS_STRICT_JSON)):
            self.assertEqual(sha256_hex(path.read_bytes()), data["inputs"][name]["sha256"], name)
            self.assertEqual(data["inputs"][name]["path"], path.relative_to(ROOT).as_posix())

    def test_record_outline_hierarchy_and_layer_map_describe_the_design(self):
        data = record()
        self.assertEqual(set(data["outline_um"]), {"left", "bottom", "width", "height"})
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
        self.assertTrue({(81, 0), (81, 10), (46, 0), (41, 0), (34, 0), (22, 0), (62, 0)} <= drawn, drawn)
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
            self.assertEqual(rows[name]["params"], {"l": device.width, "w": device.length, "deepnwell": False,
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

    def test_every_poly_resistor_is_drawn_with_its_design_length_along_the_current_path(self):
        """#130: the PDK resistor PCell's ``l`` is the width and its ``w`` the length, so ``r_length`` is the current path."""
        rows = {row["cell"]: row for row in record()["unit_pcells"]}
        resistors = [device for device in flattened()[1] if device.model.startswith("ppolyf_u_1k")]
        self.assertEqual(len(resistors), 13)
        margins, long_margins, short_margins = set(), set(), {}
        for device in resistors:
            name = f"{device.model.upper()}_W{generate_layout.fmt(device.width)}_L{generate_layout.fmt(device.length)}"
            self.assertEqual((rows[name]["params"]["l"], rows[name]["params"]["w"]), (device.width, device.length), name)
            _, _, width, height = rows[name]["outline_um"]
            if device.length > device.width:
                self.assertGreater(width, height, name)
            margins.add((round(width - device.length, 4), round(height - device.width, 4)))
            if device.length >= SHORT_RESISTOR_UM:
                long_margins.add(round(height - device.width, 4))
            else:
                short_margins[name] = round(height - device.width, 4)
        # outline = r_length + fixed end caps along x, r_width + a fixed margin along y. Only a resistor too short
        # for the minimum salicide-block area (#384) is taller, by the block widened to 2.00 um.
        self.assertEqual({x for x, _ in margins}, {next(iter(margins))[0]}, margins)
        self.assertEqual(len(long_margins), 1, long_margins)
        self.assertEqual(short_margins, {"PPOLYF_U_1K_W1_L0P8": round(next(iter(long_margins)) + 0.2, 4)})

    def test_no_merged_salicide_block_shape_is_under_the_minimum_area(self):
        from klayout import db  # noqa: PLC0415

        layout = db.Layout()
        layout.read(str(STREAM))
        self.assertEqual(undersized_sab(layout), [])
        # Negative control: put the PCell's own 1.56 um2 block back on the short resistor and require the check
        # to name that one shape.
        cell = layout.cell("PPOLYF_U_1K_W1_L0P8")
        shapes = cell.shapes(layout.layer(49, 0))
        pcell = min((s.box for s in shapes.each()), key=lambda box: box.area())
        shapes.clear()
        shapes.insert(pcell)
        ((area, (left, bottom, right, top)),) = undersized_sab(layout)
        self.assertEqual((area, round(right - left, 3), round(top - bottom, 3)), (1.56, 1.0, 1.56))

    def test_committed_sab_area_drc_report_is_clean_on_the_committed_stream(self):
        """The pinned deck (item 3, drc.json) has no ``sab.area.1``; this report is from a release that does (#384)."""
        report = json.loads((LAYOUT / "reports/drc-sab.json").read_text(), object_pairs_hook=no_duplicate_keys)
        provenance = report["provenance"]
        self.assertEqual((report["status"], report["violation_count"]), ("clean", 0))
        self.assertIn("sab.area.1", report["coverage"]["rules_checked"])
        self.assertEqual(provenance["input"]["content_hash"], "sha256:" + sha256_hex(STREAM.read_bytes()))
        self.assertEqual(provenance["klt_version"], "0.10.10")
        self.assertEqual(provenance["deck"]["content_hash"],
                         "sha256:7c0dac6079468624089ff27ed55de0b45b9718653d7798c26fff1833df1f848c")
        self.assertTrue(provenance["deck"]["released"])
        self.assertEqual(report["negative_control"]["status"], "passed")

    def test_routed_variant_has_no_undersized_sab_and_binds_the_current_source_stream(self):
        """#386: the routed MaxRects variant is replayed from the current source stream."""
        from klayout import db  # noqa: PLC0415

        routed = LAYOUT / "packing" / "routed"
        stream = routed / "charge_pump.gds"
        layout = db.Layout()
        layout.read(str(stream))
        self.assertEqual(undersized_sab(layout), [])
        record_ = json.loads((routed / "record.json").read_text(), object_pairs_hook=no_duplicate_keys)
        self.assertEqual(record_["source_sha256"], sha256_hex(STREAM.read_bytes()))
        self.assertEqual(record_["stream_sha256"], sha256_hex(stream.read_bytes()))
        binding = json.loads((LAYOUT / "packing" / "replay-binding.json").read_text())
        self.assertEqual(binding["source_sha256"], record_["source_sha256"])
        report = json.loads((routed / "drc-sab.json").read_text(), object_pairs_hook=no_duplicate_keys)
        self.assertEqual((report["status"], report["violation_count"]), ("clean", 0))
        self.assertIn("sab.area.1", report["coverage"]["rules_checked"])
        self.assertEqual(report["provenance"]["input"]["content_hash"], "sha256:" + record_["stream_sha256"])

    def test_record_claims_routed_connectivity_and_projected_area(self):
        claims = record()["claims"]
        self.assertTrue(claims["area"].startswith("functional_occupancy"), claims["area"])
        self.assertIn("#55", claims["area"])
        self.assertIn("#56", claims["area"])
        self.assertTrue(claims["connectivity"].startswith("whole-block signal and interface routing (#116, #117):"),
                        claims["connectivity"])
        for needle in ("every net of every subcircuit between the pins of its children", "labelled Metal1 pin on the cell boundary",
                       "CHARGE_PUMP routes every inter-tile net between XCORE, XCA, XCB and XCO",
                       "labelled Metal5 pad (record.json routing.top)",
                       "contacted COMP and Metal1 guard ring (#115)"):
            self.assertIn(needle, claims["connectivity"])
        self.assertIn("layout/reports/drc.json", claims["drc"])
        self.assertIn("#55", claims["drc"])
        self.assertTrue(claims["lvs"].startswith("see layout/lvs/report.json (#56, #117):"), claims["lvs"])
        self.assertIn("layout/lvs/reference.spice", claims["lvs"])
        self.assertIn("compared cell by cell (layout/lvs/cells.json)", claims["lvs"])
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
        for needle in ("Top-cell inter-tile and interface-pad routing (#117)", "Functional open area",
                       "#55", "#56", "#116", "#117",
                       "nfet_10v0_asym", "generate_layout.py --check", "signoff/requirements.txt", "What the deck did not check",
                       "run_drc.py --check --rerun", "drc_deck_hash", "coverage.unmodeled_rules",
                       "klayout_version_mismatch", "768 rule categories", "no_applicable_geometry"):
            self.assertIn(needle, text)

    def test_record_names_every_routed_cell_its_nets_and_its_pins(self):
        """routing.cells is the generator's own account of #116 (cells below the top), and routing.top is #117."""
        data = record()
        routing = data["routing"]
        self.assertIn("intra-cell (#116)", routing["scope"])
        self.assertIn("top-cell inter-tile and interface-pad routing (#117)", routing["scope"])
        self.assertEqual(routing["stack"], {
            "stub": [36, 0], "trunk": [42, 0], "spine": [36, 0], "via1": [35, 0], "via2": [38, 0],
            "via3": [40, 0], "riser": [46, 0], "via4": [41, 0],
            "pin": [34, 0], "pin_label": [34, 10], "pad": [81, 0], "pad_label": [81, 10],
        })
        self.assertEqual(routing["top"]["cell"], generate_layout.TOP_CELL)
        self.assertEqual(routing["top"]["nets"], ["cfa", "cfa_clk", "cfb", "cfb_clk", "en", "pgood", "vdd", "vout", "vss"])
        self.assertEqual([pad[0] for pad in routing["top"]["pads"]], INTERFACE)
        self.assertEqual((routing["wire_um"], routing["pitch_um"], routing["via_um"], routing["pin_um"]), (0.4, 0.8, 0.26, 0.5))
        cells = {row["cell"]: row for row in routing["cells"]}
        root, devices, _, _, _ = flattened()

        def nodes(node):
            return [node] + [n for sub in node.subs for n in nodes(sub)]

        below = {node.cell_name for node in nodes(root) if node.path} | {d.cell_name for d in devices}
        self.assertEqual(set(cells), below)
        self.assertNotIn(generate_layout.TOP_CELL, cells)
        self.assertEqual(len(cells), 66 + 83)
        self.assertEqual({row["pins_on"] for row in cells.values()}, {"top", "right", "bottom", "left/right"})
        nets = {net for row in cells.values() for net in row["nets"]}
        for row in cells.values():
            self.assertEqual(sorted(set(row["nets"])), row["nets"], row["cell"])
            self.assertTrue({pin[1] for pin in row["pins"]} <= set(row["nets"]), row["cell"])
            self.assertTrue(all(pin[2] == generate_layout.label_of(pin[1]) for pin in row["pins"]), row["cell"])
        self.assertEqual(len({generate_layout.label_of(net) for net in nets}), len(nets))  # one label per net
        for device in devices:
            row = cells[device.cell_name]
            self.assertEqual([pin[0] for pin in row["pins"]], list(generate_layout.TERMINALS[generate_layout.MODELS[device.model][0]]))
            self.assertEqual([pin[1] for pin in row["pins"]], list(device.nets))
            self.assertEqual(row["nets"], sorted(set(device.nets)))
        ota = cells["XCORE_XREF_XCTL"]
        self.assertEqual([tuple(pin[:3]) for pin in ota["pins"]], [("plus", "xcore.xref.small", "xcore_xref_small"),
                                                             ("minus", "xcore.xref.ptat", "xcore_xref_ptat"),
                                                             ("out", "xcore.xref.err", "xcore_xref_err"), ("vin", "vdd", "vdd"),
                                                             ("vss", "vss", "vss")])
        self.assertEqual(ota["nets"], sorted(["vdd", "vss", "xcore.xref.small", "xcore.xref.ptat", "xcore.xref.err",
                                              "xcore.xref.xctl.m", "xcore.xref.xctl.s"]))
        self.assertEqual(cells["XCORE_XREF_XCTL_XN1"]["nets"], ["vss", "xcore.xref.xctl.m"])
        xn1 = cells["XCORE_XREF_XCTL_XN1"]
        self.assertEqual([(pin[0], pin[3], pin[4]) for pin in xn1["pins"]], [("d", xn1["pins"][0][3], xn1["pins"][0][4]),
                                                                             ("g", xn1["pins"][0][3], xn1["pins"][0][4]),
                                                                             ("s", xn1["pins"][2][3], xn1["pins"][2][4]),
                                                                             ("b", xn1["pins"][2][3], xn1["pins"][2][4])])
        self.assertEqual(len({(pin[3], pin[4]) for pin in cells["XCORE_XREF_XCTL_XN1_XT"]["pins"]}), 4)  # one pad per terminal
        self.assertEqual(cells["XCORE_XREF_XCTL_XN1_XT"]["pins_on"], "right")
        ota_cells = {net for cell, row in cells.items() if cell.startswith("XCORE_XREF_XCTL") for net in row["nets"]}
        self.assertEqual(ota_cells, {"vdd", "vss", "xcore.xref.small", "xcore.xref.ptat", "xcore.xref.err",
                                     "xcore.xref.xctl.m", "xcore.xref.xctl.s"})
        self.assertEqual({generate_layout.label_of(net) for net in nets}, {pin[2] for row in cells.values() for pin in row["pins"]})
        self.assertEqual(routing["pin_label"], "the pin's flattened net with '.' written as '_', on Metal1/LABEL")


class _Box:
    def __init__(self, left, bottom, right, top):
        self.left, self.bottom, self.right, self.top = left, bottom, right, top

    def width(self):
        return self.right - self.left

    def height(self):
        return self.top - self.bottom


class _Child:
    def __init__(self, box):
        self.box = box

    def bbox(self):
        return self.box

    def cell_index(self):
        return self


class _Trans:
    R90 = 90

    def __init__(self, *args):
        self.args = args


class _Db:
    Trans = _Trans

    @staticmethod
    def CellInstArray(child, trans):
        return child, trans


class _Cell:
    def __init__(self):
        self.placed = []

    def insert(self, instance):
        self.placed.append(instance)


def placed_boxes(cell):
    """Each placed child's outline, recovered from its transform."""
    out = []
    for child, trans in cell.placed:
        box, (w, h) = child.box, (child.box.height(), child.box.width())
        if len(trans.args) == 3:  # R90: the origin is (x, y) and the child lies flat
            out.append(_Box(trans.args[1] - box.top, trans.args[2] + box.left, 0, 0))
            out[-1].right, out[-1].top = out[-1].left + w, out[-1].bottom + h
        else:
            out.append(_Box(trans.args[0] + box.left, trans.args[1] + box.bottom, 0, 0))
            out[-1].right, out[-1].top = out[-1].left + box.width(), out[-1].bottom + box.height()
    return out


def packed(rows):
    """``pack``'s rows as the (child, transform) pairs ``placed_boxes`` reads."""
    cell = _Cell()
    for row in rows:
        for item in row.items:
            cell.insert((item.cell, item.trans))
    return cell


class Shelf(unittest.TestCase):
    """The shelf packer spaces children by the gap in um and lands every origin on the grid (#55)."""

    def test_children_are_spaced_by_the_gap_in_um_and_every_origin_is_on_the_grid(self):
        children = [_Child(_Box(0, 0, 10000, 10000)) for _ in range(3)] + [_Child(_Box(-1780, -400, 2820, 24600))]
        children.append(_Child(_Box(-1781, -400, 2041, 14400)))  # 3822 wide: its right edge is off the grid
        named = {str(i): child for i, child in enumerate(children)}
        for gap in (generate_layout.CELL_GAP, generate_layout.BLOCK_GAP, (1.5, 2.5)):
            with self.subTest(gap=gap):
                x_gap, y_gap = generate_layout.gap_dbu(gap)
                self.assertGreater(x_gap, 1000 * min(gap) - generate_layout.GRID)  # um, not database units
                boxes = placed_boxes(packed(generate_layout.pack(_Db, named, {}, (x_gap, y_gap))))
                self.assertEqual(len(boxes), len(children))
                for box in boxes:
                    self.assertEqual((box.left % generate_layout.GRID, box.bottom % generate_layout.GRID), (0, 0),
                                     (box.left, box.bottom))
                rows = sorted({box.bottom for box in boxes})
                for lower, upper in zip(rows, rows[1:]):
                    self.assertLessEqual(abs(upper - max(b.top for b in boxes if b.bottom == lower) - y_gap), generate_layout.GRID)
                for row in rows:
                    in_row = sorted((box for box in boxes if box.bottom == row), key=lambda box: box.left)
                    for left, right in zip(in_row, in_row[1:]):
                        self.assertLessEqual(abs(right.left - left.right - x_gap), generate_layout.GRID)
        # The rotation case: a child in `rotated` lies flat with its lower-left at the origin.
        tall = _Child(_Box(-1890, -300, 1810, 700300))
        (box,) = placed_boxes(packed(generate_layout.pack(_Db, {"tall": tall}, {}, generate_layout.gap_dbu(generate_layout.CELL_GAP),
                                                          {"tall"})))
        self.assertEqual((box.left, box.bottom, box.right - box.left, box.top - box.bottom), (0, 0, 700600, 3700))


class Regeneration(unittest.TestCase):
    @simgate.requires_layout()
    def test_core_floorplan_preserves_row_channels_and_reference_centroid(self):
        from klayout import db

        layout = db.Layout()
        layout.read(str(STREAM))
        m3 = layout.layer(*generate_layout.METAL3)
        for name, plan in json.loads((LAYOUT / "floorplan.json").read_text()).items():
            if name == generate_layout.TOP_CELL:
                continue  # The interlocking banks have a layer-specific keepout test below.
            cell = layout.cell(name)
            trunks = db.Region(cell.shapes(m3))
            occupied = db.Region()
            for inst in cell.each_inst():
                child = inst.cell.name if name == generate_layout.TOP_CELL else inst.cell.name.removeprefix(name + "_")
                self.assertEqual(inst.trans.rot, 1 if child in plan["rotate"] else 0, (name, child))
                footprint = db.Region(inst.bbox())
                self.assertTrue((footprint & occupied).is_empty(), (name, inst.cell.name))
                self.assertTrue((footprint & trunks).is_empty(), (name, inst.cell.name))
                occupied += footprint

        ref = layout.cell("XCORE_XREF")
        array = [inst for inst in ref.each_inst() if inst.cell.name.startswith("XCORE_XREF_XLARGE")]
        small = next(inst for inst in ref.each_inst() if inst.cell.name == "XCORE_XREF_XSMALL")
        self.assertEqual(len(array), 8)
        self.assertTrue(all(inst.trans.rot == small.trans.rot for inst in array))
        centers = [inst.bbox().center() for inst in array]
        center = small.bbox().center()
        self.assertEqual((sum(p.x for p in centers), sum(p.y for p in centers)), (8 * center.x, 8 * center.y))

    @simgate.requires_layout()
    def test_functional_open_fraction_from_stream(self):
        from klayout import db

        layout = db.Layout()
        layout.read(str(STREAM))
        top = layout.top_cell()
        bounds = generate_layout.box_um(top.bbox())
        self.assertEqual(record()["outline_um"], dict(zip(("left", "bottom", "width", "height"), bounds, strict=True)))
        blank = db.Region(top.bbox())
        for index in layout.layer_indexes():
            blank -= db.Region(top.begin_shapes_rec(index))
        outline = db.Region(top.bbox()).area()
        self.assertLess(5 * blank.area(), outline)
        conducting_layers = (21, 22, 30, 33, 34, 35, 36, 38, 40, 41, 42, 46, 81)
        uncovered = db.Region(top.bbox())
        for number in conducting_layers:  # Nwell, COMP, poly, contacts, vias and metal
            uncovered -= db.Region(top.begin_shapes_rec(layout.layer(number, 0)))
        self.assertLess(5 * uncovered.area(), outline)
        measured = record()["functional_occupancy"]
        self.assertAlmostEqual(measured["open_um2"], blank.area() * layout.dbu**2, places=6)
        self.assertAlmostEqual(measured["open_fraction"], blank.area() / outline, places=9)

    @simgate.requires_layout()
    def test_bank_placement_preserves_analog_keepouts_and_isolated_plates(self):
        from klayout import db

        layout = db.Layout()
        layout.read(str(STREAM))
        top = layout.top_cell()
        tiles = {i.cell.name: i for i in top.each_inst()}
        core = tiles["XCORE"]
        sensitive = db.Region()
        # Only these output stages and power switches may have reservoir plates above their circuitry.
        power = {"XCORE_XP1", "XCORE_XP2", "XCORE_XN1", "XCORE_XN2", "XCORE_XDRV_XPASS", "XCORE_XSH_XCLAMP"}
        def collect(cell, trans):
            if cell.name in power or cell.name.startswith(("XCORE_XOSC_XTRUE", "XCORE_XOSC_XCOMP")):
                return
            if cell.name in {"XCORE_XREF_XCTL", "XCORE_XDRV_XERR", "XCORE_XSH_XERR"}:
                sensitive.insert(trans * cell.bbox())
                return
            children = list(cell.each_inst())
            if cell.name in {"XCORE_XREF", "XCORE_XPG"}:
                groups = [("XP1", "XP2", "XP3"), ("XN1", "XN2"), ("XSMALL", *(f"XLARGE{i}" for i in range(8)))]
                for group in groups:
                    envelope = db.Box()
                    for child in children:
                        if child.cell.name.removeprefix(cell.name + "_") in group:
                            envelope += child.bbox()
                    if not envelope.empty():
                        sensitive.insert(trans * envelope)
            for child in children:
                if child.cell.name.startswith("X"):
                    collect(child.cell, trans * child.trans)
                else:
                    sensitive.insert(trans * cell.bbox())
        collect(core.cell, core.trans)
        m4, m5 = (layout.layer(*spec) for spec in (generate_layout.METAL4, generate_layout.METAL5))
        upper_core = (db.Region(core.cell.begin_shapes_rec(m4)) + db.Region(core.cell.begin_shapes_rec(m5))).transformed(core.trans)
        details = {row["cell"]: row["pins"] for row in record()["routing"]["cells"]}
        def endpoints(tile):
            return {net: tile.trans * db.Point(round(x * 1000), round(y * 1000))
                    for _, net, _, x, y in details[tile.cell.name]}

        core_ports = endpoints(core)
        tracks = db.Region(top.shapes(layout.layer(*generate_layout.METAL2))).merged()
        lengths = []
        for bank_name in ("XCA", "XCB"):
            for net, bank_pin in endpoints(tiles[bank_name]).items():
                core_pin = core_ports[net]
                self.assertEqual(core_pin.x, bank_pin.x, net)
                distance = core_pin.y - bank_pin.y
                self.assertTrue(0 < distance < 125000, net)
                corridor = db.Box(bank_pin.x - 200, bank_pin.y, core_pin.x + 200, core_pin.y)
                self.assertTrue((db.Region(corridor) - tracks).is_empty(), net)
                lengths.append(distance)
        self.assertEqual(len(set(lengths)), 1)
        for name, count in (("XCA", 56), ("XCB", 56), ("XCO", 109)):
            bank = tiles[name]
            plates = db.Region(bank.cell.begin_shapes_rec(layout.layer(75, 0))).merged().transformed(bank.trans)
            self.assertEqual(plates.count(), count)
            for plate in plates.each():
                self.assertTrue(plate.is_box())
                self.assertEqual((plate.bbox().width(), plate.bbox().height()), (40000, 40000))
            self.assertTrue((plates.sized(1200) & sensitive).is_empty(), name)
            if name != "XCO":
                self.assertTrue((plates & db.Region(core.bbox())).is_empty(), name)
            bank_m4 = db.Region(bank.cell.begin_shapes_rec(m4)).merged()
            self.assertEqual(bank_m4.interacting(plates.transformed(bank.trans.inverted())).count(), count)
            bank_metals = (bank_m4 + db.Region(bank.cell.begin_shapes_rec(m5))).transformed(bank.trans)
            self.assertTrue((bank_metals.sized(1200) & upper_core).is_empty(), name)

    @simgate.requires_layout()
    def test_mos_rings_have_spaced_contacts_and_reach_the_design_body_pin(self):
        from klayout import db

        layout = db.Layout()
        layout.read(str(STREAM))
        pins = {row["cell"]: row["pins"] for row in record()["routing"]["cells"]}
        for device in flattened()[1]:
            if generate_layout.MODELS[device.model][0] != "mos":
                continue
            cell = layout.cell(device.cell_name)
            # Only the new ring's COMP and cuts live directly in the device cell.
            ring = db.Region(cell.shapes(layout.layer(22, 0))).merged()
            self.assertEqual([poly.holes() for poly in ring.each()], [1], cell.name)
            inside = ring.holes()
            for inst in cell.each_inst():
                self.assertTrue((db.Region(inst.bbox()) - inside).is_empty(), cell.name)
            cuts = [s.box for s in cell.shapes(layout.layer(33, 0)).each()]
            self.assertGreater(len(cuts), 4, cell.name)
            self.assertTrue(all(box.width() == box.height() == 220 for box in cuts), cell.name)
            implant = layout.layer(31 if device.model.startswith("nfet") else 32, 0)
            self.assertTrue((ring - db.Region(cell.shapes(implant))).is_empty(), cell.name)
            nw = db.Region(cell.begin_shapes_rec(layout.layer(21, 0)))
            self.assertTrue(((ring & nw) if device.model.startswith("nfet") else
                             (db.Region(ring.bbox()) - nw)).is_empty(), cell.name)
            contacts = db.Region()
            for box in cuts:
                contacts.insert(box)
            self.assertTrue((contacts - ring).is_empty(), cell.name)
            self.assertTrue(contacts.space_check(280).is_empty(), cell.name)
            bounds = contacts.bbox()
            for side in ("top", "bottom", "left", "right"):
                self.assertGreater(sum(getattr(cut, side) == getattr(bounds, side) for cut in cuts), 2, cell.name)

            # Extract just the metal/via path. The common substrate and well
            # cannot mask a severed strap, and equal net labels cannot join islands.
            circuit = db.LayoutToNetlist(cell.name, layout.dbu)
            layers = []
            for layer in (34, 35, 36, 38, 42):
                shapes = db.Region(cell.begin_shapes_rec(layout.layer(layer, 0))).merged()
                circuit.register(shapes, str(layer))
                circuit.connect(shapes)
                if layers:
                    circuit.connect(layers[-1], shapes)
                layers.append(shapes)
            circuit.extract_netlist()
            body, = [pin for pin in pins[cell.name] if pin[0] == "B"]
            self.assertEqual(body[1], device.nets[3], cell.name)
            body_net = circuit.probe_net(layers[0], db.Point(*(generate_layout.to_dbu(v) for v in body[3:])))
            self.assertIsNotNone(body_net, cell.name)
            metal = circuit.polygons_of_net(body_net, circuit.layer_index(layers[0]))
            self.assertTrue((ring - metal).is_empty(), cell.name)

    @simgate.requires_layout()
    def test_check_passes_on_the_committed_stream(self):
        result = run_generator("--check")
        self.assertEqual(result.returncode, 0, result.stderr)

    @simgate.requires_layout()
    def test_fresh_generation_matches_the_recorded_hash_and_pins(self):
        pins, pdk_report = toolchain_pin.require_pinned()
        data, fresh = generate_layout.generate(Path(pdk_report["root"]) / pdk_report["variant"], pins, pdk_report)
        self.assertEqual(sha256_hex(data), record()["stream"]["sha256"])
        self.assertEqual(data, STREAM.read_bytes())
        self.assertEqual(fresh["interface"]["pins"], netlist_pins())
        self.assertEqual([pin["name"] for pin in fresh["pins"]], INTERFACE)
        self.assertEqual(generate_layout.render_record(fresh), RECORD.read_bytes())

    @simgate.requires_layout()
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

    @simgate.requires_layout()
    def test_extract_reports_every_poly_resistor_at_its_design_length_width_and_resistance(self):
        """#130: LVS does not compare resistor L/W, so the extracted geometry is asserted against the design here."""
        with tempfile.TemporaryDirectory() as temp:
            netlist = Path(temp) / "extracted.spice"
            argv = [*toolchain_pin.KLT, "extract", "--deck", "gf180mcu", "--top", generate_layout.TOP_CELL,
                    "--no-progress", "-o", str(netlist), str(STREAM)]
            result = subprocess.run(argv, cwd=ROOT, capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            extracted = sorted(resistor_geometry(netlist.read_text()))
        design = design_resistors()
        self.assertEqual(len(design), 13)
        self.assertEqual([geometry[:2] for geometry in extracted], [geometry[:2] for geometry in design])
        for (_, _, found), (_, _, meant) in zip(extracted, design):
            self.assertAlmostEqual(found, meant, delta=abs(meant) * 1e-9)
        by_path = {device.path: device for device in flattened()[1]}
        for path, meant in (("xcore.xref.xstart.xr", (700.0, 1.0, 700000.0)), ("xcore.xsh.xerr.xtail.xr", (0.8, 1.0, 800.0)),
                            ("xcore.xsh.xhi.xr", (31.5, 1.0, 31500.0)), ("xcore.xpg.xhi.xr", (284.0, 1.0, 284000.0))):
            device = by_path[path]
            self.assertEqual((device.length, device.width, 1000 * device.length / device.width), meant, path)
            self.assertIn(meant, extracted, path)

    @simgate.requires_layout()
    def test_every_recorded_pin_is_a_labelled_metal1_pad_on_its_cell_edge(self):
        from klayout import db

        layout = db.Layout()
        layout.read(str(STREAM))
        metal1, label = layout.layer(34, 0), layout.layer(34, 10)
        for row in record()["routing"]["cells"]:
            cell = layout.cell(row["cell"])
            box = cell.bbox()
            texts = {(s.text.x, s.text.y): s.text.string for s in cell.shapes(label).each() if s.is_text()}
            # Ports a call site binds to one net share a pad: the OTA's xn1 has d and g on one net.
            self.assertEqual(len(texts), len({(pin[3], pin[4]) for pin in row["pins"]}), row["cell"])
            for name, net, text, x, y in row["pins"]:
                point = db.Point(round(x * 1000), round(y * 1000))
                self.assertEqual(text, generate_layout.label_of(net))
                self.assertTrue(any(shape.box.contains(point) for shape in cell.shapes(metal1).each() if shape.is_box()),
                                (row["cell"], name))
                self.assertEqual(texts.get((point.x, point.y)), generate_layout.label_of(net), (row["cell"], name))
                half = generate_layout.to_dbu(generate_layout.PIN) // 2
                if row["pins_on"] == "top":
                    self.assertEqual(point.y + half, box.top, (row["cell"], name))
                elif row["pins_on"] == "bottom":
                    self.assertEqual(point.y - half, box.bottom, (row["cell"], name))
                elif row["pins_on"] == "left/right" and net in generate_layout.FLY_NETS:
                    self.assertEqual(point.x - half, box.left, (row["cell"], name))
                else:
                    self.assertEqual(point.x + half, box.right, (row["cell"], name))
        top = layout.cell(generate_layout.TOP_CELL)
        self.assertEqual(sorted(s.text.string for s in top.shapes(label).each() if s.is_text()), [])
        for layer in ((35, 0), (36, 0), (38, 0), (42, 0)):
            self.assertTrue(any(cell.shapes(layout.layer(*layer)).size() for cell in layout.each_cell()), layer)
        pcell_labels = sum(cell.shapes(label).size() for cell in layout.each_cell() if cell.name.startswith("PNP"))
        self.assertEqual(pcell_labels, 0)

    @simgate.requires_layout()
    def test_top_cell_routes_inter_tile_nets_and_interface_pads_to_metal5(self):
        """#117: CHARGE_PUMP connects the four tiles and brings each interface net up to its labelled Metal5 pad."""
        from klayout import db

        layout = db.Layout()
        layout.read(str(STREAM))
        top = layout.cell(generate_layout.TOP_CELL)
        # Top cell carries routing shapes across the Metal2..Metal4 stack and vias up to the Metal5 pads.
        for spec in (generate_layout.VIA1, generate_layout.METAL2, generate_layout.VIA2, generate_layout.METAL3,
                     generate_layout.VIA3, generate_layout.METAL4, generate_layout.VIA4, generate_layout.METAL5):
            self.assertGreater(top.shapes(layout.layer(*spec)).size(), 0, spec)
        # Only the five Metal5/LABEL interface labels live on the top cell; no Metal1/LABEL duplicates.
        m5_labels = sorted(s.text.string for s in top.shapes(layout.layer(*generate_layout.LABEL_LAYER)).each() if s.is_text())
        self.assertEqual(m5_labels, sorted(INTERFACE))
        self.assertEqual(top.shapes(layout.layer(*generate_layout.PIN_LABEL_LAYER)).size(), 0)
        # Each Metal5 pad has a Via4 and Metal4 landing inside its box connecting it down to the top-level routing.
        via4_boxes = [s.box for s in top.shapes(layout.layer(*generate_layout.VIA4)).each() if s.is_box()]
        m4_boxes = [s.box for s in top.shapes(layout.layer(*generate_layout.METAL4)).each() if s.is_box()]
        for pin in record()["pins"]:
            x, y, w, h = (generate_layout.to_dbu(v) for v in pin["bbox_um"])
            pad_box = db.Box(x, y, x + w, y + h)
            hits = [v for v in via4_boxes if v.inside(pad_box)]
            self.assertEqual(len(hits), 1, pin["name"])
            self.assertTrue(any(hits[0].inside(m) for m in m4_boxes), pin["name"])

    @simgate.requires_layout()
    def test_check_fails_on_a_mutated_copy(self):
        for name in ("charge_pump.gds", "record.json"):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as temp:
                root = copy_tree(temp)
                target = root / "layout" / name
                target.write_bytes(target.read_bytes()[:-1] + b" ")
                result = run_generator("--check", generator=root / "layout/generate_layout.py", cwd=root)
                self.assertEqual(result.returncode, 3)
                self.assertIn(f"{name}: differs", result.stderr)

    @simgate.requires_layout()
    def test_check_fails_when_the_stream_is_missing(self):
        with tempfile.TemporaryDirectory() as temp:
            root = copy_tree(temp)
            (root / "layout/charge_pump.gds").unlink()
            result = run_generator("--check", generator=root / "layout/generate_layout.py", cwd=root)
            self.assertEqual(result.returncode, 2)
            self.assertIn("charge_pump.gds: missing", result.stderr)

    @simgate.requires_layout()
    def test_committed_stream_is_on_the_manufacturing_grid(self):
        import klayout.db as db  # noqa: PLC0415

        layout = db.Layout()
        layout.read(str(STREAM))
        self.assertEqual(generate_layout.off_grid_vertices(layout), 0)
        for tile in record()["tiles"]:
            x, y, w, h = (generate_layout.to_dbu(value) for value in tile["bbox_um"])
            self.assertEqual((x % generate_layout.GRID, y % generate_layout.GRID, w % generate_layout.GRID, h % generate_layout.GRID),
                             (0, 0, 0, 0), tile)
        layout.cell("CHARGE_PUMP").shapes(layout.layer(34, 0)).insert(db.Box(0, 0, 1001, 1001))
        self.assertEqual(generate_layout.off_grid_vertices(layout), 1)
        self.assertEqual(generate_layout.off_grid_placements(layout), 0)
        # An off-grid instance origin leaves every shape of the parent on-grid:
        # only the placement check can see it.
        child = layout.create_cell("OFF_GRID_CHILD")
        child.shapes(layout.layer(34, 0)).insert(db.Box(0, 0, 100, 100))
        layout.cell("CHARGE_PUMP").insert(db.CellInstArray(child.cell_index(), db.Trans(3, 7)))
        self.assertEqual(generate_layout.off_grid_placements(layout), 1)
        self.assertEqual([generate_layout.on_grid(value) for value in (731356, 8821, -2, 422.82 * 1000)], [731355, 8820, 0, 422820])


if __name__ == "__main__":
    unittest.main()
