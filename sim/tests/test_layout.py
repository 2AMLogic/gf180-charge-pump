"""Selected charge-pump layout stream: pin set, record binding, the intra-cell routing record, regeneration, the
toolchain pin guard and the T1 item 3 DRC evidence (issues #54, #55, #116).

Pure Python for the pin set, the record, the toolchain guard, the shelf
packer, the committed DRC report and the DRC runner (a stand-in ``klt``
answers the guard and serves canned reports, so nothing here skips). The
regeneration, routing and freshness tests need the pinned ``klayout`` package
and ``klt``: they skip without them and fail under ``REQUIRE_SIM=1`` (CI), like
the simulator-gated tests.
"""

import hashlib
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
import run_drc  # noqa: E402
import toolchain_pin  # noqa: E402
from harness import simgate  # noqa: E402
from harness.strict_json import no_duplicate_keys  # noqa: E402

GENERATOR = LAYOUT / "generate_layout.py"
STREAM = LAYOUT / "charge_pump.gds"
RECORD = LAYOUT / "record.json"
PINS = LAYOUT / "toolchain.json"
HARNESS_TOOLCHAIN = SIM / "harness/toolchain.py"
HARNESS_STRICT_JSON = SIM / "harness/strict_json.py"
REPORT = LAYOUT / "reports/drc.json"
CONTROL = LAYOUT / "reports/negative_control.gds"
BEFORE_FIX = LAYOUT / "reports/drc-54-stream-before-fix.json"
NETLIST = DESIGN / "charge_pump.spice"
REQUIREMENTS = ROOT / "signoff/requirements.txt"
INTERFACE = ["vdd", "vss", "en", "vout", "pgood"]
COMMANDS = ("drc", "pdk", "signoff", "deck", "extract", "lvs", "erc")
COMMIT = "046ba74652fc096bd97071fc3237f7159dd40183"
OTHER_COMMIT = "f" * 40
PDK_STAMP = "open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
OTHER_PDK = "open_pdks " + "0" * 40
DECK_HASH = "sha256:c3f2cce49000857a3a71cb65203aabf0eb27cd0ee6b1c60e29792355c455c4b1"
OTHER_DECK_HASH = "sha256:" + "0" * 64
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


def report(path=REPORT):
    return json.loads(path.read_text(), object_pairs_hook=no_duplicate_keys)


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


def fake_klt(folder, version="0.9.2", commands=COMMANDS, identity=None, pdk=PDK_STAMP, pdk_exit=0,
             deck_hash=DECK_HASH, released=True):
    """A stand-in ``klt`` (a Python script, plus a ``bin/klt`` wrapper) answering the guard's calls."""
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
        print("  " + name.ljust(8) + " summary")
elif args[:2] == ["version", "--format"]:
    print(json.dumps({identity!r}))
elif args[:2] == ["pdk", "find"]:
    print(json.dumps({{"root": "/pdk", "variant": "gf180mcuD", "version": {pdk!r}, "has_pcell_library": True}}))
    sys.exit({pdk_exit})
elif args[:2] == ["deck", "hash"]:
    print(json.dumps({{"schema_version": 1, "deck": args[3], "content_hash": {deck_hash!r}, "released": {released!r}}}))
else:
    sys.exit(2)
''')
    bindir = Path(folder) / "bin"
    bindir.mkdir(exist_ok=True)
    wrapper = bindir / "klt"
    wrapper.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n')
    wrapper.chmod(0o755)
    return script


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
        self.assertEqual(data["stream"]["sha256"], digest(raw))
        self.assertEqual(data["stream"]["bytes"], len(raw))
        self.assertEqual(data["stream"]["path"], "layout/charge_pump.gds")
        self.assertEqual((data["cell"], data["stream"]["library"]), ("CHARGE_PUMP", "CHARGE_PUMP"))
        self.assertEqual(data["stream"]["write_timestamps"], False)
        self.assertEqual(set(data["inputs"]), {"design_netlist", "netlist_generator", "layout_generator",
                                               "toolchain_pin", "layout_toolchain", "harness_toolchain",
                                               "harness_strict_json"})
        for name, path in (("design_netlist", NETLIST), ("netlist_generator", DESIGN / "generate_netlist.py"),
                           ("layout_generator", GENERATOR), ("toolchain_pin", LAYOUT / "toolchain_pin.py"),
                           ("layout_toolchain", PINS), ("harness_toolchain", HARNESS_TOOLCHAIN),
                           ("harness_strict_json", HARNESS_STRICT_JSON)):
            self.assertEqual(digest(path.read_bytes()), data["inputs"][name]["sha256"], name)
            self.assertEqual(data["inputs"][name]["path"], path.relative_to(ROOT).as_posix())

    def test_record_outline_hierarchy_and_layer_map_describe_the_design(self):
        data = record()
        self.assertEqual(set(data["outline_um"]), {"left", "bottom", "width", "height"})
        self.assertEqual((data["outline_um"]["left"], data["outline_um"]["bottom"]), (-8.0, 0.0))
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
        margins = set()
        for device in resistors:
            name = f"{device.model.upper()}_W{generate_layout.fmt(device.width)}_L{generate_layout.fmt(device.length)}"
            self.assertEqual((rows[name]["params"]["l"], rows[name]["params"]["w"]), (device.width, device.length), name)
            _, _, width, height = rows[name]["outline_um"]
            if device.length > device.width:
                self.assertGreater(width, height, name)
            margins.add((round(width - device.length, 4), round(height - device.width, 4)))
        self.assertEqual(len(margins), 1, margins)  # outline = r_length + fixed end caps along x, r_width + a fixed margin along y

    def test_record_claims_routed_connectivity_and_no_area(self):
        claims = record()["claims"]
        self.assertTrue(claims["area"].startswith("none:"), claims["area"])
        self.assertIn("#55", claims["area"])
        self.assertIn("#56", claims["area"])
        self.assertIn("#115", claims["area"])
        self.assertTrue(claims["connectivity"].startswith("whole-block signal and interface routing (#116, #117):"),
                        claims["connectivity"])
        for needle in ("every net of every subcircuit between the pins of its children", "labelled Metal1 pin on the cell boundary",
                       "CHARGE_PUMP routes every inter-tile net between XCORE, XCA, XCB and XCO",
                       "labelled Metal5 pad (record.json routing.top)",
                       "no dedicated supply rail, well tap, guard ring or fill is drawn (#115)"):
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
        for needle in ("Top-cell inter-tile and interface-pad routing (#117)", "No area or density claim is made",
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
        self.assertEqual({row["pins_on"] for row in cells.values()}, {"top", "right"})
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
        self.assertEqual((xn1["pins_on"], cells["XCORE_XREF_XCTL_XN1_XT"]["pins_on"]), ("top", "right"))
        ota_cells = {net for cell, row in cells.items() if cell.startswith("XCORE_XREF_XCTL") for net in row["nets"]}
        self.assertEqual(ota_cells, {"vdd", "vss", "xcore.xref.small", "xcore.xref.ptat", "xcore.xref.err",
                                     "xcore.xref.xctl.m", "xcore.xref.xctl.s"})
        self.assertEqual({generate_layout.label_of(net) for net in nets}, {pin[2] for row in cells.values() for pin in row["pins"]})
        self.assertEqual(routing["pin_label"], "the pin's flattened net with '.' written as '_', on Metal1/LABEL")


IDENTITY = {"git_commit": COMMIT, "is_release": True, "dirty": False}
HELP = ("usage: klt [-h]\n\n  drc      run DRC\n  pdk      find the PDK\n  signoff  grade evidence\n  deck     identify decks\n"
        "  extract  extract a netlist\n  lvs      compare netlists\n  erc      check supplies and wells\n")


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
        self.assertEqual(set(pins["klt_required_commands"]), set(COMMANDS))
        self.assertEqual(pins["drc_deck_hash"], DECK_HASH)
        self.assertEqual(pins["drc_deck_hash"], report()["provenance"]["deck"]["content_hash"])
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
                         [("klt", "signoff", "absent"), ("klt", "deck", "absent"), ("klt", "extract", "absent"), ("klt", "lvs", "absent"),
                          ("klt", "erc", "absent")])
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
        self.assertEqual([d.pinned for d in drifts if d.tool == "klt" and d.found == "absent"], list(COMMANDS))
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
            "bare deck hash": {**base, "drc_deck_hash": "c3f2cce49000857a3a71cb65203aabf0eb27cd0ee6b1c60e29792355c455c4b1"},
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

    def test_unreadable_pin_file_is_a_pins_error_not_a_traceback(self):
        """#168: every layout/ runner catches PinsError (exit 3) and none catches OSError, so the load must wrap it."""
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "toolchain.json"
            path.write_bytes(PINS.read_bytes())
            path.chmod(0o000)
            with self.assertRaisesRegex(toolchain_pin.PinsError, "cannot be read"):
                toolchain_pin.load_pins(Path(temp))

    def test_generator_cli_exits_3_on_an_unreadable_pin_file(self):
        """#168: an unreadable layout/toolchain.json is the designed exit 3, not an uncaught traceback (exit 1)."""
        with tempfile.TemporaryDirectory() as temp:
            root = copy_tree(temp)
            (root / "layout/toolchain.json").chmod(0o000)
            result = run_generator("--check", generator=root / "layout/generate_layout.py", cwd=root)
            self.assertEqual(result.returncode, 3, result.stderr)
            self.assertEqual(result.stdout, "")
            self.assertIn("cannot be read", result.stderr)
            self.assertNotIn("Traceback", result.stderr)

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

    def test_require_deck_refuses_anything_but_the_pinned_released_deck(self):
        def require(script, pins=None):
            return toolchain_pin.require_deck(pins or toolchain_pin.load_pins(), (sys.executable, str(script)))

        with tempfile.TemporaryDirectory() as temp:
            self.assertEqual(require(fake_klt(temp))["content_hash"], DECK_HASH)
            for label, knobs, needle in (
                ("other deck", dict(deck_hash=OTHER_DECK_HASH), "pinned " + DECK_HASH + ", found " + OTHER_DECK_HASH),
                ("unreleased deck", dict(released=False), "released deck"),
            ):
                with self.subTest(label=label), tempfile.TemporaryDirectory() as other:
                    with self.assertRaisesRegex(toolchain_pin.ToolchainDrift, needle) as caught:
                        require(fake_klt(other, **knobs))
                    self.assertIn("pip install klayout-tools==0.9.2", str(caught.exception))
            with self.assertRaisesRegex(toolchain_pin.ToolchainDrift, "printed no JSON report"):
                require(no_json_klt(temp))
            with self.assertRaisesRegex(toolchain_pin.ToolchainDrift, "exited 2"):
                require(Path(temp) / "no-such-klt")
            with self.assertRaisesRegex(toolchain_pin.ToolchainDrift, "pins no drc_deck_hash"):
                require(fake_klt(temp), {k: v for k, v in toolchain_pin.load_pins().items() if k != "drc_deck_hash"})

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


def fake_drc_klt(folder, deck_hash=DECK_HASH, released=True, rules_count=126, check_exit=0, run_exit=0,
                 served=None, again=None):
    """A stand-in ``klt`` for layout/run_drc.py: the guard's calls, the deck hash, the rule listing,
    one canned DRC run (written to ``-o`` and printed; ``again`` serves later runs) and a ``drc
    --check`` that exits ``check_exit``. Every call is appended to ``calls.log``."""
    script = Path(folder) / "fake_drc_klt.py"
    script.write_text(f'''
import json, sys
from pathlib import Path
args = sys.argv[1:]
with open({str(Path(folder) / "calls.log")!r}, "a") as log:
    log.write(json.dumps(args) + "\\n")
if args == ["--version"]:
    print("klt 0.9.2")
elif args == ["--help"]:
    print("usage: klt [-h]")
    for name in {COMMANDS!r}:
        print("  " + name.ljust(8) + " summary")
elif args[:2] == ["version", "--format"]:
    print(json.dumps({IDENTITY!r}))
elif args[:2] == ["pdk", "find"]:
    print(json.dumps({{"root": "/pdk", "variant": "gf180mcuD", "version": {PDK_STAMP!r}, "has_pcell_library": True}}))
elif args[:2] == ["deck", "hash"]:
    print(json.dumps({{"schema_version": 1, "deck": args[3], "content_hash": {deck_hash!r}, "released": {released!r}}}))
elif "--list-rules" in args:
    print(json.dumps({{"rule_count": {rules_count}, "provenance": {{"deck": {{"content_hash": {deck_hash!r}}}}}}}))
elif "--check" in args:
    print("status: " + {("match" if check_exit == 0 else "drifted")!r})
    sys.exit({check_exit})
elif "--negative-control" in args:
    runs = Path({str(Path(folder) / "runs")!r})
    count = int(runs.read_text()) + 1 if runs.exists() else 1
    runs.write_text(str(count))
    served = json.loads({json.dumps(served if served is not None else report())!r})
    if count > 1:
        served = json.loads({json.dumps(again)!r}) if {again is not None!r} else served
    text = json.dumps(served, indent=2) + "\\n"
    Path(args[args.index("-o") + 1]).write_text(text)
    print(text, end="")
    sys.exit({run_exit})
else:
    sys.exit(2)
''')
    return script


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


class DrcReport(unittest.TestCase):
    """The committed T1 item 3 evidence binds the committed stream and the pinned deck, and states its gaps."""

    def test_report_binds_the_record_stream_and_the_pinned_deck_and_tools(self):
        data, rec, pins = report(), record(), toolchain_pin.load_pins()
        self.assertEqual(data["file"], {"path": rec["stream"]["path"], "scope": "repo"})
        self.assertEqual(data["provenance"]["input"]["content_hash"], "sha256:" + rec["stream"]["sha256"])
        self.assertEqual(data["provenance"]["deck"],
                         {"name": "gf180mcu", "content_hash": pins["drc_deck_hash"], "released": True})
        self.assertEqual(data["provenance"]["klt_version"], pins["klt_version"])
        self.assertEqual(data["provenance"]["klt_git_commit"], pins["klt_last_verified_commit"])
        self.assertEqual(data["provenance"]["klayout_version"], pins["klayout_package_exact"])
        self.assertIs(data["provenance"]["klayout_version_mismatch"], True)
        for needle in ("/home/", "/tmp/", "2026-"):
            self.assertNotIn(needle, REPORT.read_text())

    def test_report_is_clean_without_a_waiver_after_passing_its_negative_control(self):
        data = report()
        self.assertEqual((data["status"], data["violation_count"], data["rule_counts"], data["violations"]),
                         ("clean", 0, {}, []))
        control = data["negative_control"]
        self.assertEqual((control["file"], control["status"]), ("layout/reports/negative_control.gds", "passed"))
        self.assertEqual(control["expected_categories"], list(run_drc.CONTROL_CATEGORIES))
        self.assertTrue(set(run_drc.CONTROL_CATEGORIES) <= set(control["rules_found"]), control)
        self.assertEqual(control["violation_count"], len(control["rules_found"]))
        self.assertNotIn("waivers", data["provenance"])

    def test_report_states_the_decks_coverage_gaps(self):
        coverage = report()["coverage"]
        self.assertEqual(len(coverage["rules_checked"]) + len(coverage["rules_skipped"]), 126)
        self.assertEqual(coverage["inapplicable"],
                         [{"id": rule, "reason": "no_applicable_geometry"} for rule in coverage["rules_skipped"]])
        self.assertEqual(coverage["layers_in_stream_without_rules"], ["34/10", "81/10", "118/5"])
        self.assertEqual(len(coverage["unmodeled_rules"]), 210)
        self.assertEqual(sum(rule.endswith("_MV") for rule in coverage["unmodeled_rules"]), 35)
        self.assertEqual([warning["marker"] for warning in coverage["voltage_domain_warnings"]], ["55/0"])
        self.assertEqual(len(coverage["deck_scope"]), 19)
        self.assertFalse(coverage["nothing_checked"])
        # the intra-cell routing (#116) gives the Metal2-Metal5 and Via rules geometry; MetalTop and PAD stay unjudged
        self.assertTrue({"metaltop.width.1", "metaltop.space.1", "pad.ongrid.1", "pad.enclosing.metal5.1"}
                        <= set(coverage["rules_skipped"]))
        self.assertTrue({"metal2.width.1", "metal3.space.1", "via1.width.1"} <= set(coverage["rules_checked"]))
        self.assertEqual((len(coverage["rules_checked"]), len(coverage["rules_skipped"])), (89, 37))
        # the deck carries no density or antenna rule at all
        self.assertFalse([rule for rule in coverage["rules_checked"] + coverage["rules_skipped"] + coverage["unmodeled_rules"]
                          if "dens" in rule or "ant" in rule])

    def test_before_fix_record_is_the_superseded_verdict_on_the_54_stream(self):
        before, data = report(BEFORE_FIX), report()
        self.assertEqual((before["status"], before["violation_count"]),
                         ("violations", sum(before["rule_counts"].values())))
        self.assertEqual(before["provenance"]["input"]["content_hash"],
                         "sha256:fd759bc880feb087894c4bc50ae132da4f24dc219d311f84d1748f7036ba17ed")
        self.assertNotEqual(before["provenance"]["input"]["content_hash"], data["provenance"]["input"]["content_hash"])
        self.assertEqual((before["deck"], before["provenance"]["deck"]), (data["deck"], data["provenance"]["deck"]))
        ongrid = {rule: count for rule, count in before["rule_counts"].items() if rule.endswith(".ongrid.1")}
        spacing = {rule: count for rule, count in before["rule_counts"].items() if not rule.endswith(".ongrid.1")}
        self.assertEqual((len(ongrid), sum(ongrid.values())), (17, 1418580))
        self.assertEqual((len(spacing), sum(spacing.values())), (12, 265))
        self.assertEqual(set(before["rule_counts"]) & set(data["rule_counts"]), set())
        self.assertNotIn("negative_control", before)


class DrcRunner(unittest.TestCase):
    """layout/run_drc.py issues one pinned invocation and refuses any report that is not bound."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.report_path, self.control = self.root / "drc.json", self.root / "negative_control.gds"
        self.control.write_bytes(b"control")
        # the report the stand-in serves: the committed one, naming this test's control path
        self.served = {**report(), "negative_control": {**report()["negative_control"], "file": str(self.control)}}
        for name, replacement in (("write_negative_control", lambda path: path.write_bytes(b"control")),
                                  ("fresh_control", lambda: b"control")):
            patcher = patch.object(run_drc, name, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)

    @staticmethod
    def text(served):
        return json.dumps(served, indent=2) + "\n"

    def klt(self, served=None, **knobs):
        script = fake_drc_klt(str(self.root), served=served or self.served, **knobs)
        return (sys.executable, str(script))

    def calls(self):
        log = self.root / "calls.log"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def test_run_issues_one_invocation_with_the_negative_control_then_verifies_it(self):
        found = run_drc.run(self.klt(), self.report_path, self.control)
        self.assertEqual(found, self.served)
        self.assertEqual(json.loads(self.report_path.read_text()), self.served)
        self.assertEqual(self.calls()[4], ["deck", "hash", "--deck", "gf180mcu", "--format", "json"])
        self.assertEqual(self.calls()[-3:], [
            ["drc", "--deck", "gf180mcu", "--top", "CHARGE_PUMP", "--negative-control", str(self.control),
             "--negative-control-categories", "comp.width.1,metal1.width.1", "--format", "json",
             "-o", str(self.report_path), "layout/charge_pump.gds"],
            ["drc", "--deck", "gf180mcu", "--list-rules", "--format", "json"],
            ["drc", "--check", str(self.report_path)],
        ])

    def test_another_deck_stops_before_any_drc_runs(self):
        for label, knobs, needle in (("other deck", dict(deck_hash=OTHER_DECK_HASH), "pinned " + DECK_HASH),
                                     ("unreleased deck", dict(released=False), "released deck")):
            with self.subTest(label=label), self.assertRaisesRegex(toolchain_pin.ToolchainDrift, needle):
                run_drc.run(self.klt(**knobs), self.report_path, self.control)
        self.assertFalse([call for call in self.calls() if "--negative-control" in call])

    def test_a_report_not_bound_to_the_stream_deck_control_or_rule_list_is_refused(self):
        cases = {
            "provenance.input.content_hash": lambda r: r["provenance"]["input"].update(content_hash="sha256:" + "0" * 64),
            "provenance.deck": lambda r: r["provenance"]["deck"].update(content_hash=OTHER_DECK_HASH),
            "provenance.klt_version": lambda r: r["provenance"].update(klt_version="0.9.3.dev1"),
            "provenance.klayout_version": lambda r: r["provenance"].update(klayout_version="0.30.13"),
            "negative_control.status": lambda r: r["negative_control"].update(status="failed"),
            "negative_control.expected_categories": lambda r: r["negative_control"].update(expected_categories=[]),
            "negative_control.rules_found": lambda r: r["negative_control"].update(rules_found=["comp.width.1"]),
            "negative_control.file": lambda r: r["negative_control"].update(file="elsewhere.gds"),
            "coverage.rules_checked + rules_skipped": lambda r: r["coverage"]["rules_skipped"].pop(),
            "coverage.nothing_checked": lambda r: r["coverage"].update(nothing_checked=True),
            "rule_counts within coverage.rules_checked": lambda r: r.update(rule_counts={"metaltop.width.1": 1}, violation_count=1),
            "violation_count": lambda r: r.update(violation_count=3),
            "not on layout/charge_pump.gds": lambda r: r.update(file={"path": "other.gds", "scope": "repo"}),
        }
        for needle, change in cases.items():
            with self.subTest(needle=needle):
                served = json.loads(self.text(self.served))
                change(served)
                with self.assertRaisesRegex(run_drc.DrcError, re.escape(needle)):
                    run_drc.run(self.klt(served=served), self.report_path, self.control)
        with self.assertRaisesRegex(run_drc.DrcError, re.escape("coverage.rules_checked + rules_skipped is 126, expected 125")):
            run_drc.run(self.klt(rules_count=125), self.report_path, self.control)

    def test_a_violating_report_is_still_written_and_a_failed_tool_is_an_error(self):
        served = {**self.served, "status": "violations", "violation_count": 1, "rule_counts": {"metal1.width.1": 1},
                  "violations": [{"rule": "metal1.width.1"}]}
        found = run_drc.run(self.klt(served=served, run_exit=3), self.report_path, self.control)
        self.assertEqual((found["status"], json.loads(self.report_path.read_text())["violation_count"]), ("violations", 1))
        with self.assertRaisesRegex(RuntimeError, "klt drc exited 1"):
            run_drc.run(self.klt(run_exit=1), self.report_path, self.control)
        with self.assertRaisesRegex(run_drc.DrcError, "does not pass `klt drc --check`"):
            run_drc.run(self.klt(check_exit=3), self.report_path, self.control)

    def test_check_names_each_drift(self):
        run_drc.run(self.klt(), self.report_path, self.control)
        self.assertEqual(run_drc.check(self.klt(), self.report_path, self.control), [])
        self.assertEqual(run_drc.check(self.klt(), self.report_path, self.control, rerun=True), [])
        self.assertEqual(self.calls()[-1][:4], ["drc", "--deck", "gf180mcu", "--top"])
        self.control.write_bytes(b"tampered")
        self.assertEqual(run_drc.check(self.klt(), self.report_path, self.control),
                         [f"{self.control}: differs from the control layout/run_drc.py draws"])
        self.control.write_bytes(b"control")
        stale = json.loads(self.text(self.served))
        stale["provenance"]["input"]["content_hash"] = "sha256:" + "1" * 64
        self.report_path.write_text(self.text(stale))
        with self.assertRaisesRegex(run_drc.DrcError, "provenance.input.content_hash"):
            run_drc.check(self.klt(), self.report_path, self.control)
        self.report_path.write_text(self.text(self.served))
        self.assertEqual(run_drc.check(self.klt(check_exit=3), self.report_path, self.control),
                         [f"{self.report_path}: no longer consistent with the stream or deck it names (`klt drc --check`)"])
        dirty = json.loads(self.text(self.served))
        dirty["status"], dirty["violation_count"], dirty["rule_counts"] = "violations", 1, {dirty["coverage"]["rules_checked"][0]: 1}
        self.report_path.write_text(self.text(dirty))
        self.assertEqual(run_drc.check(self.klt(), self.report_path, self.control),
                         [f"{self.report_path}: status 'violations' with 1 violations, not clean"])
        self.report_path.write_text(self.text(self.served))
        again = json.loads(self.text(self.served))
        again["coverage"]["rules_skipped"] = []
        self.assertEqual(run_drc.check(self.klt(again=again), self.report_path, self.control, rerun=True),
                         [f"{self.report_path}: differs from a fresh run of the same deck on the same stream"])
        missing = self.root / "missing.json"
        self.assertEqual(run_drc.check(self.klt(), missing, self.control), [f"{missing}: missing (run python3 layout/run_drc.py)"])
        self.assertEqual(run_drc.check(self.klt(), self.report_path, self.root / "missing.gds"),
                         [f"{self.root / 'missing.gds'}: missing (run python3 layout/run_drc.py)"])


class Regeneration(unittest.TestCase):
    @simgate.requires_layout()
    def test_check_passes_on_the_committed_stream(self):
        result = run_generator("--check")
        self.assertEqual(result.returncode, 0, result.stderr)

    @simgate.requires_layout()
    def test_fresh_generation_matches_the_recorded_hash_and_pins(self):
        pins, pdk_report = toolchain_pin.require_pinned()
        data, fresh = generate_layout.generate(Path(pdk_report["root"]) / pdk_report["variant"], pins, pdk_report)
        self.assertEqual(digest(data), record()["stream"]["sha256"])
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

    @simgate.requires_layout()
    def test_committed_drc_report_is_fresh_and_a_changed_stream_is_rejected(self):
        import klayout.db as db  # noqa: PLC0415

        self.assertEqual(run_drc.check(), [])
        with tempfile.TemporaryDirectory() as temp:
            copy = Path(temp)
            (copy / "report.json").write_bytes(REPORT.read_bytes())
            shutil.copy(STREAM, copy / "same.gds")
            layout = db.Layout()
            layout.read(str(STREAM))
            layout.cell("CHARGE_PUMP").shapes(layout.layer(34, 0)).insert(db.Box(0, 0, 1000, 1000))
            layout.write(str(copy / "changed.gds"))
            for name, status, line in (("same.gds", 0, "[OK] provenance.input.content_hash"),
                                       ("changed.gds", 3, "[DRIFTED] provenance.input.content_hash"),
                                       ("missing.gds", 3, "actual:   None")):
                with self.subTest(name=name):
                    result = subprocess.run(["klt", "drc", "--check", str(copy / "report.json"), str(copy / name)],
                                            cwd=ROOT, text=True, capture_output=True, check=False)
                    self.assertEqual(result.returncode, status, result.stdout + result.stderr)
                    self.assertIn(line, result.stdout)
                    self.assertIn("[OK] provenance.deck.content_hash", result.stdout)
        self.assertEqual(run_drc.drc_argv(("klt",), CONTROL), [
            "klt", "drc", "--deck", "gf180mcu", "--top", "CHARGE_PUMP",
            "--negative-control", "layout/reports/negative_control.gds",
            "--negative-control-categories", "comp.width.1,metal1.width.1", "--format", "json",
            "layout/charge_pump.gds",
        ])


if __name__ == "__main__":
    unittest.main()
