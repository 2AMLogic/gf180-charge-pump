"""LVS of the charge-pump stream against its design netlist: reference, request, report binding, check modes and controls (issue #56).

Pure Python for the flattened reference, the request, the committed report
and its signoff binding, and for the runner's CLI boundary and committed-report
pipeline against a stand-in ``klt`` (nothing here skips). The check, rerun and
control tests against the real toolchain need the pinned ``klayout`` package
and ``klt``: they skip without them and fail under ``REQUIRE_SIM=1`` (CI), like
the simulator-gated tests.
"""

import contextlib
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "sim"
LAYOUT = ROOT / "layout"
LVS = LAYOUT / "lvs"
DESIGN = ROOT / "design"
sys.path.insert(0, str(SIM))
sys.path.insert(0, str(LAYOUT))
sys.path.insert(0, str(LAYOUT / "lvs"))
import generate_layout  # noqa: E402
import run_lvs  # noqa: E402
from harness import simgate  # noqa: E402
from harness.strict_json import no_duplicate_keys  # noqa: E402

RUNNER = LVS / "run_lvs.py"
REQUEST = LVS / "request.json"
REFERENCE = LVS / "reference.spice"
REPORT = LVS / "report.json"
CELLS = LVS / "cells.json"
CELL_REFERENCE = LVS / "cells.spice"
CELL_REPORTS = LVS / "cells"
STREAM = LAYOUT / "charge_pump.gds"
RECORD = LAYOUT / "record.json"
NETLIST = DESIGN / "charge_pump.spice"
REQUIREMENTS = ROOT / "signoff/requirements.txt"
MANIFEST = ROOT / "signoff/block-manifest.json"
GRADE = ROOT / "signoff/block-manifest.signoff.json"
INTERFACE = ["vdd", "vss", "en", "vout", "pgood"]
COMMIT = "046ba74652fc096bd97071fc3237f7159dd40183"
#: the deck's 350 Ω/□ class, which the plain ppolyf_u PCell extracts as (#114), and its 1 kΩ/□ counterpart
PLAIN_RESISTOR_CLASS = "ppolyf_u"
HIGH_RS_RESISTOR_CLASS = "ppolyf_u_1k"
#: the whole-stream layout's top-level pins (#116): the five interface pads and, until #117 connects the tiles to
#: them, one core-side net per interface name that the tiles' own pin labels name alike
INTERFACE_PINS = 12


def digest(data):
    return hashlib.sha256(data).hexdigest()


def load(path):
    return json.loads(path.read_text(), object_pairs_hook=no_duplicate_keys)


def requirement(name):
    matches = re.findall(r"(?m)^%s==(.+)$" % re.escape(name), REQUIREMENTS.read_text())
    assert len(matches) == 1, matches
    return matches[0]


def cards(text):
    return [line for line in text.splitlines() if line.startswith("x")]


def units(card):
    return int(card.rsplit("m=", 1)[1]) if " m=" in card else 1


def card_model(card):
    """The device model of a card: the token before the first ``name=`` parameter."""
    tokens = card.split()
    return next(token for token in tokens if token in generate_layout.MODELS)


def copy_tree(temp):
    """A clean-checkout copy of everything the runner reads, as its own git repository.

    klt resolves the report's ``scope: "repo"`` input paths from the repository
    root found at the report's own directory, so a copy that is not a
    repository would drift every check for the wrong reason.
    """
    for folder in ("layout", "design", "sim/harness"):
        shutil.copytree(ROOT / folder, Path(temp) / folder, ignore=shutil.ignore_patterns("__pycache__"))
    subprocess.run(["git", "init", "-q", str(temp)], check=True)
    return Path(temp)


def run_runner(*argv, root=ROOT):
    return subprocess.run([sys.executable, str(root / "layout/lvs/run_lvs.py"), *argv], cwd=root,
                          capture_output=True, text=True, check=False)


class Reference(unittest.TestCase):
    """reference.spice: the design netlist flattened to the devices that are drawn."""

    @classmethod
    def setUpClass(cls):
        cls.text = REFERENCE.read_text()
        cls.cards = cards(cls.text)
        _, cls.omitted = run_lvs.reference_netlist(NETLIST.read_text())

    def test_reference_regenerates_byte_identically(self):
        self.assertEqual(run_lvs.fresh_files()[REFERENCE], REFERENCE.read_bytes())

    def test_reference_is_one_flat_subcircuit_of_literal_geometry_cards(self):
        body = [line for line in self.text.splitlines() if not line.startswith("*")]
        self.assertEqual(body[0], ".subckt charge_pump " + " ".join(INTERFACE))
        self.assertEqual(body[-1], ".ends charge_pump")
        self.assertTrue(all(line.startswith("x") for line in body[1:-1]), body[1])
        self.assertNotIn("{", "\n".join(body))
        self.assertEqual(len(self.cards), 83)
        for card in self.cards:
            self.assertIn(card_model(card), generate_layout.MODELS, card)

    def test_reference_inventory_is_the_records_unit_inventory(self):
        counts = {}
        for card in self.cards:
            counts[card_model(card)] = counts.get(card_model(card), 0) + units(card)
        self.assertEqual(counts, {model: row["units"] for model, row in load(RECORD)["devices"].items()})
        self.assertEqual(sum(counts.values()), 564)

    def test_wrapper_parameters_resolve_to_literal_geometry(self):
        for needle in (
            "xxcore.xn1.xm cfa cfb vdd vss nfet_06v0 w=40u l=0.7u m=10",
            "xxcore.xref.xctl.xp1.xt xcore.xref.xctl.m xcore.xref.small xcore.xref.xctl.s vdd pfet_03v3 w=60u l=2u m=1",
            "xxcore.xosc.xtrueout.xn cfa_clk xcore.xosc.a1 vss vss nfet_03v3 w=10u l=0.28u m=30",
            "xxcore.xref.xstart.xr xcore.xref.gate vss vss ppolyf_u_1k r_width=1u r_length=700u",
            "xxcore.xref.xsmall vss vss xcore.xref.small pnp_05p00x05p00",
            "xxco vout vss cap_mim_2f0_m4m5_noshield c_length=40u c_width=40u m=109",
            "xxcore.xosc.xsense.xn xcore.xosc.buf xcore.xosc.r0 vss vss nfet_03v3 w=10u l=0.28u m=1",
            "xxcore.xosc.xtrue.xn xcore.xosc.a1 xcore.xosc.buf vss vss nfet_03v3 w=10u l=0.28u m=5",
            "xxcore.xref.xctl.xtail.xr vdd xcore.xref.xctl.s vss ppolyf_u_1k r_width=1u r_length=10u",
        ):
            self.assertIn(needle, self.cards)

    def test_wrapper_ports_bind_to_the_call_site_and_local_nodes_stay_local(self):
        by_name = {card.split()[0]: card.split() for card in self.cards}
        self.assertEqual(by_name["xxcore.xn1.xm"][1:5], ["cfa", "cfb", "vdd", "vss"])
        self.assertEqual(by_name["xxcore.xn2.xm"][1:5], ["cfb", "cfa", "vdd", "vss"])
        self.assertEqual(by_name["xxcore.xref.xctl.xp1.xt"][1:5], ["xcore.xref.xctl.m", "xcore.xref.small", "xcore.xref.xctl.s", "vdd"])
        self.assertEqual(by_name["xxcore.xdrv.xerr.xn1.xt"][1:5], ["xcore.xdrv.xerr.m", "xcore.xdrv.fb", "xcore.xdrv.xerr.s", "vss"])
        self.assertEqual(by_name["xxcore.xdrv.xerr.xn2.xt"][1:5], ["xcore.xdrv.pg", "xcore.ref", "xcore.xdrv.xerr.s", "vss"])
        self.assertEqual(by_name["xxcore.xsh.xclamp.xt"][1:5], ["vout", "xcore.xsh.gate", "vss", "vss"])
        self.assertEqual(by_name["xxcore.xosc.xtrueout.xn"][1:5], ["cfa_clk", "xcore.xosc.a1", "vss", "vss"])
        locals_ = [token for card in self.cards for token in card.split()[1:] if token.count(".") >= 2 and "=" not in token]
        self.assertIn("xcore.xref.xctl.m", locals_)
        self.assertIn("xcore.xdrv.xerr.m", locals_)
        self.assertNotIn("m", [token for card in self.cards for token in card.split()[1:] if "=" not in token])
        self.assertNotIn("s", [token for card in self.cards for token in card.split()[1:] if "=" not in token])

    def test_reference_omits_exactly_the_undrawn_parasitics_and_says_so(self):
        self.assertEqual(self.omitted, [row["line"] for row in load(RECORD)["undrawn"]])
        header = [line for line in self.text.splitlines() if line.startswith("*")]
        self.assertIn("* Omitted (5): assumed parasitic capacitors, not drawn devices (layout/record.json undrawn):", header)
        for line in self.omitted:
            self.assertIn(f"*   {line}", header)
            self.assertNotIn(line, [line for line in self.text.splitlines() if not line.startswith("*")])

    def test_every_interface_pin_is_a_port_and_every_port_is_reachable(self):
        ports = self.text.split(".subckt charge_pump ")[1].splitlines()[0].split()
        self.assertEqual(ports, INTERFACE)
        used = {token for card in self.cards for token in card.split()[1:] if not re.search(r"=", token)}
        self.assertTrue(set(ports) <= used)

    def test_refused_and_unclassified_models_are_errors(self):
        text = NETLIST.read_text()
        refused = text.replace("xm d g s b nfet_06v0 w={w}", "xm d g s b nfet_10v0_asym w={w}")
        with self.assertRaisesRegex(generate_layout.DesignError, "refused"):
            run_lvs.reference_netlist(refused)
        unknown = text.replace("xm d g s b nfet_06v0 w={w}", "xm d g s b nfet_99v9 w={w}")
        with self.assertRaisesRegex(generate_layout.DesignError, "unclassified device nfet_99v9"):
            run_lvs.reference_netlist(unknown)
        fractional = text.replace("xn1 cfa cfb vdd vss n6 w=40u fingers=10", "xn1 cfa cfb vdd vss n6 w=40u fingers=2.5")
        with self.assertRaisesRegex(generate_layout.DesignError, "m must be a positive integer"):
            run_lvs.reference_netlist(fractional)
        # A primitive with the wrong terminal count is a DesignError, not a malformed card: the reference is rendered
        # from generate_layout.flatten's Device tree, which counts the terminals (#176).
        three_terminal = text.replace("xm d g s b nfet_06v0 w={w}", "xm d g s nfet_06v0 w={w}")
        with self.assertRaisesRegex(generate_layout.DesignError, "xcore.xosc.xnand1.xm: 3 nets for the 4 terminals of nfet_06v0"):
            run_lvs.reference_netlist(three_terminal)
        with self.assertRaisesRegex(generate_layout.DesignError, "3 nets for the 4 terminals of nfet_06v0"):
            run_lvs.cell_netlist(three_terminal)


class Request(unittest.TestCase):
    def test_committed_request_is_the_canonical_one(self):
        self.assertEqual(run_lvs.fresh_files()[REQUEST], REQUEST.read_bytes())
        self.assertEqual(load(REQUEST), run_lvs.canonical_request())

    def test_request_binds_stream_reference_and_deck(self):
        request = load(REQUEST)
        self.assertEqual((LVS / request["layout"]["file"]).resolve(), STREAM.resolve())
        self.assertEqual(request["layout"]["deck"], "gf180mcu")
        self.assertEqual(request["layout"]["top"], "CHARGE_PUMP")
        self.assertIs(request["layout"]["top_cell_pins"], True)
        self.assertEqual((LVS / request["reference"]["netlist"]).resolve(), REFERENCE.resolve())
        self.assertEqual(request["reference"]["top"], "charge_pump")
        self.assertEqual(request["reference"]["form"], "subckt-call")
        self.assertEqual(request["reference"]["deck"], "gf180mcu")
        self.assertIs(request["options"]["flatten_layout"], True)
        self.assertIs(request["options"]["anchor_top_level_pins"], True)
        self.assertIs(request["options"]["strict_top_level_pin_count"], True)

    def test_device_map_covers_exactly_the_models_the_deck_does_not_name(self):
        mapped = set(load(REQUEST)["reference"]["device_map"])
        self.assertEqual(mapped, set(run_lvs.DEVICE_MAP))
        self.assertEqual(mapped, {"ppolyf_u_1k_6p0", "pnp_05p00x05p00"})
        self.assertEqual(run_lvs.DEVICE_MAP["pnp_05p00x05p00"], {"kind": "bipolar", "class": "bjt"})
        self.assertEqual(run_lvs.DEVICE_MAP["ppolyf_u_1k_6p0"]["class"], "ppolyf_u_1k")
        self.assertEqual(run_lvs.DEVICE_MAP["ppolyf_u_1k_6p0"]["length_param"], "r_length")


class CellReference(unittest.TestCase):
    """cells.spice: one reference circuit per subcircuit cell below the top (#116)."""

    @classmethod
    def setUpClass(cls):
        cls.text = CELL_REFERENCE.read_text()
        _, cls.summaries = run_lvs.cell_netlist(NETLIST.read_text())
        cls.headers = [line for line in cls.text.splitlines() if line.startswith(".subckt")]

    def test_cell_reference_regenerates_byte_identically(self):
        self.assertEqual(run_lvs.fresh_files()[CELL_REFERENCE], CELL_REFERENCE.read_bytes())
        self.assertEqual(load(CELLS)["reference"]["sha256"], digest(CELL_REFERENCE.read_bytes()))

    def test_one_circuit_per_design_subcircuit_cell(self):
        self.assertEqual([header.split()[1] for header in self.headers], list(self.summaries))
        self.assertEqual(len(self.headers), 66)
        self.assertNotIn(generate_layout.TOP_CELL, self.summaries)
        self.assertTrue(all(line.startswith(("*", ".subckt", ".ends")) or line[0] in "xMQR" for line in self.text.splitlines()),
                        self.text[:200])
        self.assertNotIn(".", "".join(token for line in self.text.splitlines() if line[0] in "xMQR" and not line.startswith(".")
                                      for token in line.split()[:1]))

    @simgate.requires_layout()
    def test_every_reference_cell_exists_below_the_stream_top(self):
        self.assertTrue(set(self.summaries) <= stream_cell_names() - {generate_layout.TOP_CELL})

    def test_every_cell_states_its_ports_devices_and_subcircuit(self):
        self.assertEqual(self.summaries["XCORE_XREF_XCTL_XN1"], {
            "subckt": "mn3", "path": "xcore.xref.xctl.xn1", "ports": ["d", "g", "s", "b"],
            "nets": ["xcore.xref.xctl.m", "xcore.xref.xctl.m", "vss", "vss"], "pins": ["xcore_xref_xctl_m", "vss"],
            "devices": 1, "units": 1})
        self.assertEqual(self.summaries["XCORE"]["devices"], 80)
        self.assertEqual(self.summaries["XCORE"]["units"], 343)
        core = [d for d in generate_layout.flatten(NETLIST.read_text())[1] if d.path.startswith("xcore.")]
        self.assertEqual((self.summaries["XCORE"]["devices"], self.summaries["XCORE"]["units"]), (len(core), sum(d.m for d in core)))
        self.assertEqual(self.summaries["XCORE"]["units"] + 56 + 56 + 109, 564)  # the core and the three MIM tiles
        self.assertEqual(run_lvs.extremes(self.summaries), ("XCORE_XDRV_XBOT", "XCORE"))
        self.assertEqual(".subckt XCORE_XREF_XCTL_XN1 xcore_xref_xctl_m vss", self.headers[3])

    def test_bipolar_cards_state_the_emitter_geometry_of_the_pdk_cell(self):
        """The deck's device_map gives the PNP no emitter area, so the subckt-call conversion would compare
        AE=0 against the drawn 25 um^2; the card states it from the cell name instead."""
        qs = [line for line in self.text.splitlines() if line.startswith("Q")]
        self.assertEqual(len(qs), 20)  # the 10 PNPs of the bandgap, in its own circuit and in the core's
        self.assertIn("Qxcore_xref_xsmall vss vss xcore_xref_small bjt AE=25p PE=20u", qs)
        self.assertTrue(all(line.endswith(" bjt AE=25p PE=20u") for line in qs), qs)
        self.assertEqual(run_lvs.bjt_card("xxcore.xref.xsmall vss vss xcore.xref.small pnp_05p00x05p00"),
                         "Qxcore_xref_xsmall vss vss xcore_xref_small bjt AE=25p PE=20u")
        self.assertEqual(run_lvs.bjt_card("xxcore.xref.xsmall a.b c.d e.f pnp_05p00x05p00"), "Qxcore_xref_xsmall a_b c_d e_f bjt AE=25p PE=20u")
        for card in ("xq a b e pnp_05v5", "xm d g s b nfet_03v3 w=1u l=1u", "xr a b vss ppolyf_u_1k r_width=1u r_length=5u"):
            with self.assertRaisesRegex(generate_layout.DesignError, "not a bipolar device card"):
                run_lvs.bjt_card(card)
        for card in (line for line in self.text.splitlines() if line.startswith("x")):
            self.assertNotIn("pnp_", card)

    def test_whole_stream_reference_keeps_its_subckt_call_bipolar_cards(self):
        self.assertTrue(any("pnp_05p00x05p00" in card for card in cards(REFERENCE.read_text())))


def stream_cell_names():
    from klayout import db

    layout = db.Layout()
    layout.read(str(STREAM))
    return {cell.name for cell in layout.each_cell()}


class Report(unittest.TestCase):
    """The committed report binds the committed stream, reference, deck and engine."""

    @classmethod
    def setUpClass(cls):
        cls.report = load(REPORT)
        cls.record = load(RECORD)

    def test_report_binds_the_committed_stream(self):
        sha = "sha256:" + self.record["stream"]["sha256"]
        self.assertEqual(sha, "sha256:" + digest(STREAM.read_bytes()))
        self.assertEqual(self.report["provenance"]["input"]["content_hash"], sha)
        self.assertEqual(self.report["provenance"]["input"]["role"], "layout")
        self.assertEqual(self.report["environment"]["layout_sha256"], self.record["stream"]["sha256"])

    def test_report_binds_the_committed_reference(self):
        self.assertEqual(self.report["environment"]["reference_sha256"], digest(REFERENCE.read_bytes()))

    def test_report_records_the_pinned_deck_and_engine(self):
        deck = self.report["provenance"]["deck"]
        self.assertEqual((deck["name"], deck["content_hash"]), ("gf180mcu", run_lvs.DECK_HASH))
        self.assertEqual(self.report["provenance"]["klt_version"], requirement("klayout-tools"))
        self.assertEqual(self.report["provenance"]["klt_git_commit"], COMMIT)
        self.assertEqual(self.report["environment"]["engine"], "klayout")
        self.assertEqual(self.report["environment"]["engine_version"], requirement("klayout"))
        self.assertEqual(self.report["engine"], "klayout")

    def test_report_echoes_repo_relative_paths(self):
        self.assertEqual(self.report["layout"], {"path": "layout/charge_pump.gds", "scope": "repo"})
        self.assertEqual(self.report["reference"], {"path": "layout/lvs/reference.spice", "scope": "repo"})
        self.assertEqual(self.report["top"], "CHARGE_PUMP")

    def test_report_names_the_interface_pins(self):
        """The five pads are pins, and so are the core-side nets the tiles' own pin labels name alike (#116);
        with 12 against 5 no pin is anchored until the tiles are connected to the pads (#117)."""
        self.assertIs(self.report["options"]["anchor_top_level_pins"], True)
        self.assertEqual(self.report["counts"]["pins"], {"layout": INTERFACE_PINS, "reference": 5, "matched": INTERFACE_PINS})
        self.assertEqual(run_lvs.observed(self.report), {
            "status": "mismatch", "devices": 564, "nets": 50, "pins": INTERFACE_PINS, "anchored": [], "rejected": [],
            "pin_pairs": [["en", "EN"], ["pgood", "PGOOD"], ["vdd", "VDD"]],
            "exact_pin_pairs": [["en", "EN"], ["pgood", "PGOOD"], ["vdd", "VDD"]], "pin_count_error": True})
        self.assertEqual([row["category"] for row in self.report["mismatches"] if row["category"].startswith("topology")], [])
        count = next(row for row in self.report["mismatches"] if row["category"] == "pin.count")
        self.assertEqual((count["severity"], count["details"]), ("error", {"layout_pin_count": INTERFACE_PINS, "reference_pin_count": 5}))
        fragments = sorted((row["details"]["supply"], row["details"]["fragment_count"]) for row in self.report["mismatches"]
                           if row["category"] == "net.supply_fragmented")
        self.assertEqual(fragments, [("VDD", 2), ("VSS", 3)])

    def test_report_verdict_is_the_recorded_mismatch(self):
        self.assertEqual(self.report["status"], "mismatch")
        self.assertEqual(self.report["counts"]["devices"], {"layout": 564, "reference": 564, "matched": 293})
        self.assertEqual(self.report["counts"]["nets"], {"layout": 50, "reference": 39, "matched": 30})
        self.assertEqual(self.report["mismatch_count"], 343)
        self.assertEqual(self.report["error_count"], 337)
        self.assertEqual(self.report["category_counts"], {
            "device.geometry_not_compared": 2, "device.placeholder_value": 2, "device.property": 60,
            "device.unmatched": 261, "net.merged": 2, "net.split": 13, "net.supply_fragmented": 2, "pin.count": 1})
        self.assertTrue(all(row["severity"] != "error" for row in self.report["mismatches"] if row["category"] in
                            ("device.geometry_not_compared", "device.placeholder_value", "net.supply_fragmented")))

    def test_report_shows_the_tiles_routed_inside_but_not_between(self):
        """Every layout device pairs with a reference device; what does not match is what crosses a tile: the
        221 units of the three MIM tiles, the 40 pump units on the flying-capacitor nets, and the nets that
        reach the tiles or the pads."""
        errors = {(row["category"], row["side"]) for row in self.report["mismatches"] if row["severity"] == "error"}
        self.assertEqual(errors, {("device.property", "both"), ("device.unmatched", "reference"), ("net.merged", "reference"),
                                  ("net.split", "layout"), ("pin.count", "both")})
        unmatched = [row["device"]["reference"] for row in self.report["mismatches"] if row["category"] == "device.unmatched"]
        tiles = [name for name in unmatched if re.match(r"XCA_|XCB_|XCO_", name)]
        self.assertEqual((len(tiles), len(unmatched) - len(tiles)), (221, 40))
        self.assertTrue(all(name.startswith(("XCORE_XN", "XCORE_XP")) for name in unmatched if name not in tiles))
        self.assertEqual(sorted(row["net"]["layout"] for row in self.report["mismatches"] if row["category"] == "net.split"),
                         ["cfa", "cfa", "cfa_clk", "cfb", "cfb", "cfb_clk", "en", "pgood", "vdd", "vout", "vout", "vss", "vss"])
        self.assertEqual(sorted(row["net"]["reference"] for row in self.report["mismatches"] if row["category"] == "net.merged"),
                         ["CFA", "CFB"])
        self.assertEqual(self.report["body_verification"]["status"], "verified")
        self.assertEqual(self.report["body_verification"]["device_count"], 0)
        self.assertEqual(self.report["power_connectivity"]["status"], "unchecked")

    def test_report_discloses_the_bipolar_emitter_area_it_cannot_compare(self):
        """The subckt-call reference states no emitter area for the deck's device_map PNP, so the 10 paired BJTs
        fail on AE (and on the secondary geometry the primary failure exposes); the cell-level reference
        states it (test_bipolar_cards_state_the_emitter_geometry_of_the_pdk_cell) and those compares match."""
        rows = [row for row in self.report["mismatches"] if row["category"] == "device.property"]
        self.assertEqual(len(rows), 60)
        self.assertEqual(sorted({row["device"]["class"] for row in rows}), ["bjt"])
        self.assertEqual(sorted({row["property"]["name"] for row in rows}), ["ab", "ac", "ae", "pb", "pc", "pe"])
        self.assertEqual({row["property"]["reference"] for row in rows}, {0.0})
        self.assertEqual(next(row["property"]["layout"] for row in rows if row["property"]["name"] == "ae"), 25.0)

    def test_report_places_every_resistor_in_the_designs_class(self):
        """#114: no drawn resistor may extract as the 350 Ω/□ class the plain PCell produces."""
        coverage = {row["class"]: row for row in self.report["device_parameter_coverage"]}
        self.assertNotIn(PLAIN_RESISTOR_CLASS, coverage)
        self.assertNotIn(PLAIN_RESISTOR_CLASS, self.report["device_classes"])
        self.assertEqual((coverage[HIGH_RS_RESISTOR_CLASS]["layout_devices"], coverage[HIGH_RS_RESISTOR_CLASS]["reference_devices"]), (13, 13))
        self.assertEqual((coverage["cap_mim_2f0_m4m5_noshield"]["layout_devices"], coverage["cap_mim_2f0_m4m5_noshield"]["reference_devices"]), (246, 246))
        self.assertEqual([row for row in self.report["mismatches"] if row["category"] == "topology"], [])
        self.assertNotIn(PLAIN_RESISTOR_CLASS, {row["device"]["class"] for row in self.report["mismatches"] if row["device"]})

    def test_binding_problems_notices_a_report_that_stopped_pinning_its_inputs(self):
        self.assertEqual(run_lvs.binding_problems(self.report, self.record["stream"]["sha256"], digest(REFERENCE.read_bytes())), [])
        self.assertEqual(run_lvs.binding_problems(self.report, "0" * 64, digest(REFERENCE.read_bytes())),
                         ["provenance.input.content_hash does not pin the committed stream"])
        self.assertEqual(run_lvs.binding_problems(self.report, self.record["stream"]["sha256"], "f" * 64),
                         ["environment.reference_sha256 does not pin the committed reference"])
        other = {**self.report, "provenance": {**self.report["provenance"], "deck": {"name": "gf180mcu", "content_hash": "sha256:" + "0" * 64}}}
        self.assertEqual(run_lvs.binding_problems(other, self.record["stream"]["sha256"], digest(REFERENCE.read_bytes())),
                         ["provenance.deck.content_hash is not the pinned deck"])


class Signoff(unittest.TestCase):
    def test_manifest_binds_item_4_to_the_report_and_the_stream(self):
        manifest = load(MANIFEST)
        self.assertEqual(manifest["evidence"]["4"], {"file": "layout/lvs/report.json",
                                                     "content_hash": "sha256:" + load(RECORD)["stream"]["sha256"]})

    def test_grade_reads_the_report_for_item_4_and_records_the_verdict(self):
        grade = load(GRADE)
        self.assertEqual(grade["t1_met_count"], 5)
        item = next(row for row in grade["items"] if row["id"] == 4)
        self.assertEqual((item["status"], item["reason"], item["citation"]), ("unmet", "check_failed", None))
        self.assertTrue(item["graded_by_build"])
        for met in (1, 2, 3, 9, 10):
            self.assertEqual(next(row for row in grade["items"] if row["id"] == met)["status"], "met")
        self.assertEqual(grade["build"]["git_commit"], COMMIT)


class ControlPredictions(unittest.TestCase):
    def test_topology_can_pair_a_renamed_pin_without_an_exact_name_match(self):
        for renamed in ("vdd|vdd_cut", "vdd_cut"):
            with self.subTest(renamed=renamed):
                report = load(CELL_REPORTS / "XCORE.report.json")
                report["net_correspondence"] = [
                    {"layout": renamed, "reference": "VDD", "pin": True},
                    {"layout": "internal", "reference": "INTERNAL", "pin": False},
                    {"layout": "vss", "reference": "VSS", "pin": True},
                ]
                seen = run_lvs.observed(report)
                self.assertEqual(seen["pin_pairs"], [[renamed, "VDD"], ["vss", "VSS"]])
                self.assertEqual(seen["exact_pin_pairs"], [["vss", "VSS"]])

    def test_predictions_on_mismatched_and_clean_reports(self):
        for path, cut_pins in ((REPORT, 10), (CELL_REPORTS / "XCORE.report.json", 8)):
            with self.subTest(report=path.name):
                base = run_lvs.observed(load(path))
                predictions = run_lvs.control_predictions(base, {"xcore.xref.gate", "vss"}, cut_pins)
                supply = {
                    "devices": base["devices"],
                    "anchored": [pin for pin in base["anchored"] if pin != "VDD"],
                    "rejected": [],
                    "exact_pin_pairs": [pair for pair in base["exact_pin_pairs"] if pair[1] != "VDD"],
                }
                self.assertEqual(predictions["cut_supply_pin"], {
                    **supply, "status": "mismatch", "pin_count_error": True,
                    "pin_pairs": [pair for pair in base["pin_pairs"] if pair[1] != "VDD"],
                })
                self.assertEqual(predictions["rename_supply_pin"], {
                    **supply, "status": base["status"], "pins": cut_pins + 1,
                    "nets": base["nets"], "pin_count_error": base["pin_count_error"],
                })
                self.assertEqual(predictions["rewire_device"], {
                    "status": "mismatch", "devices": base["devices"], "nets": base["nets"] - 1,
                    "anchored": [pin for pin in base["anchored"] if pin != "VSS"],
                    "pin_count_error": base["pin_count_error"],
                })

    def test_predictions_preserve_unaffected_pins(self):
        base = run_lvs.observed(load(REPORT))
        base.update(anchored=["EN", "XCORE_XREF_GATE"], rejected=["VDD", "VSS"])
        predictions = run_lvs.control_predictions(base, {"xcore.xref.gate", "vss"}, 10)
        for control in ("cut_supply_pin", "rename_supply_pin"):
            self.assertEqual(predictions[control]["rejected"], ["VSS"])
        self.assertEqual(predictions["rewire_device"]["anchored"], ["EN"])


class Check(unittest.TestCase):
    @simgate.requires_layout()
    def test_check_passes_on_the_committed_report(self):
        result = run_runner("--check")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("current; status: mismatch", result.stdout)

    @simgate.requires_layout()
    def test_rerun_reproduces_the_committed_report(self):
        result = run_runner("--check", "--rerun")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("current and reproduced", result.stdout)

    @simgate.requires_layout()
    def test_controls_detect_each_corruption(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = run_lvs.main(["--controls"])
        self.assertEqual(code, 0, out.getvalue())
        rows = {}
        for line in out.getvalue().splitlines():
            match = re.fullmatch(r"(\w+) \(.*\): (detected|NOT DETECTED); predicted (\{.*\}); observed (\{.*\})", line)
            self.assertIsNotNone(match, line)
            rows[match[1]] = (match[2], json.loads(match[3]), json.loads(match[4]))
        self.assertEqual(list(rows), ["cut_supply_pin", "rename_supply_pin", "rewire_device"])
        self.assertTrue(all(status == "detected" for status, _, _ in rows.values()), out.getvalue())
        base = run_lvs.observed(load(REPORT))
        self.assertEqual(base["anchored"], [])
        self.assertTrue(base["pin_count_error"])
        for name in ("cut_supply_pin", "rename_supply_pin"):
            predicted, observed = rows[name][1:]
            self.assertEqual(observed["anchored"], [])
            self.assertEqual(observed["rejected"], [])
            self.assertEqual(observed["pin_pairs"], [["en", "EN"], ["pgood", "PGOOD"]])
            self.assertEqual(observed["exact_pin_pairs"], [["en", "EN"], ["pgood", "PGOOD"]])
            self.assertEqual(observed["status"], "mismatch")
            self.assertTrue(all(observed[key] == value for key, value in predicted.items()))
        # The cut pad is no pin any more, and neither is the core-side net its label named: 12 -> 10 pins;
        # the renamed pad keeps a pin under its new name: one more than the cut pad.
        self.assertEqual((rows["cut_supply_pin"][2]["pins"], rows["rename_supply_pin"][2]["pins"]), (10, 11))
        self.assertTrue(rows["cut_supply_pin"][2]["pin_count_error"])
        self.assertTrue(rows["rename_supply_pin"][2]["pin_count_error"])
        self.assertEqual(rows["cut_supply_pin"][2]["nets"], 49)
        self.assertEqual(rows["rename_supply_pin"][2]["nets"], base["nets"])
        # The strap shorts one unit's drain, source and bulk tie: drain on xcore.xref.gate, source and bulk
        # tie both on vss, so two nets become one.
        self.assertEqual(rows["rewire_device"][2]["nets"], base["nets"] - 1)
        self.assertEqual(rows["rewire_device"][2]["anchored"], [])
        self.assertEqual(rows["rewire_device"][2]["devices"], 564)
        self.assertEqual(digest(STREAM.read_bytes()), load(RECORD)["stream"]["sha256"])
        self.assertEqual(run_lvs.fresh_files()[REFERENCE], REFERENCE.read_bytes())

    @simgate.requires_layout()
    def test_controls_on_clean_xcore(self):
        base = run_lvs.observed(load(CELL_REPORTS / "XCORE.report.json"))
        self.assertEqual(base["status"], "match")
        self.assertIn(["vdd", "VDD"], base["exact_pin_pairs"])
        self.assertIn("VDD", base["anchored"])
        self.assertIn("VSS", base["anchored"])

        rows = {row["control"]: row for row in run_lvs.run_controls(cell="XCORE")}
        self.assertEqual(set(rows), {"cut_supply_pin", "rename_supply_pin", "rewire_device"})
        for row in rows.values():
            self.assertTrue(row["detected"], row)
        cut = rows["cut_supply_pin"]["observed"]
        self.assertEqual((cut["status"], cut["pins"], cut["pin_count_error"]), ("mismatch", 8, True))
        rename = rows["rename_supply_pin"]["observed"]
        self.assertEqual((rename["status"], rename["pins"], rename["pin_count_error"]), ("match", 9, False))
        self.assertIn(["vdd|vdd_cut", "VDD"], rename["pin_pairs"])
        self.assertNotIn("VDD", rename["anchored"])
        self.assertNotIn("VDD", [reference for _, reference in rename["exact_pin_pairs"]])
        rewire = rows["rewire_device"]["observed"]
        self.assertEqual((rewire["status"], rewire["nets"]), ("mismatch", 38))
        self.assertNotIn("VSS", rewire["anchored"])

    @simgate.requires_layout()
    def test_check_fails_on_a_stale_stream(self):
        with tempfile.TemporaryDirectory() as temp:
            root = copy_tree(temp)
            stream = root / "layout/charge_pump.gds"
            stream.write_bytes(stream.read_bytes() + b"\0")
            result = run_runner("--check", root=root)
            self.assertEqual(result.returncode, 3)
            self.assertIn("klt lvs --check reports drifted", result.stderr)
            prefix = load(RECORD)["stream"]["sha256"][:8]
            self.assertIn(f"environment.layout_sha256: expected {prefix}", result.stderr)
            self.assertNotIn("found None", result.stderr)
            self.assertRegex(result.stderr, rf"environment\.layout_sha256: expected {prefix}[0-9a-f]+, found (?!{prefix})[0-9a-f]{{64}}")

    @simgate.requires_layout()
    def test_check_fails_on_a_stale_reference(self):
        with tempfile.TemporaryDirectory() as temp:
            root = copy_tree(temp)
            reference = root / "layout/lvs/reference.spice"
            reference.write_text(reference.read_text().replace("m=109", "m=108"))
            result = run_runner("--check", root=root)
            self.assertEqual(result.returncode, 3)
            self.assertIn("reference.spice: differs from a fresh generation", result.stderr)

    @simgate.requires_layout()
    def test_check_fails_when_a_file_is_missing(self):
        for name, code in (("report.json", 2), ("reference.spice", 2), ("request.json", 2), ("cells.spice", 2), ("cells.json", 2)):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as temp:
                root = copy_tree(temp)
                (root / "layout/lvs" / name).unlink()
                result = run_runner("--check", root=root)
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertIn(f"{name}: missing", result.stderr)

    @simgate.requires_layout()
    def test_rerun_fails_when_the_report_no_longer_matches_a_fresh_compare(self):
        with tempfile.TemporaryDirectory() as temp:
            root = copy_tree(temp)
            report = root / "layout/lvs/report.json"
            edited = load(report)
            edited["status"] = "match"
            report.write_text(json.dumps(edited, indent=2) + "\n")
            result = run_runner("--check", "--rerun", root=root)
            self.assertEqual(result.returncode, 3, result.stderr)
            self.assertIn("a fresh compare differs from the committed report in status", result.stderr)

    @simgate.requires_layout()
    def test_rerun_requires_check(self):
        result = run_runner("--rerun")
        self.assertEqual(result.returncode, 2)
        self.assertIn("--rerun requires --check", result.stderr)
        result = run_runner("--cells", "--check")
        self.assertEqual(result.returncode, 2)
        self.assertIn("--cells cannot be combined", result.stderr)


class Cells(unittest.TestCase):
    """cells.json: every subcircuit cell compared against its own subcircuit (#116)."""

    @classmethod
    def setUpClass(cls):
        cls.cells = load(CELLS)
        cls.rows = {row["cell"]: row for row in cls.cells["cells"]}
        _, cls.summaries = run_lvs.cell_netlist(NETLIST.read_text())

    def test_every_subcircuit_cell_below_the_top_is_compared_and_matches(self):
        self.assertEqual(list(self.rows), list(self.summaries))
        self.assertEqual(len(self.rows), 66)
        self.assertNotIn(generate_layout.TOP_CELL, self.rows)
        self.assertTrue(all(row["status"] == "match" for row in self.rows.values()),
                         [row["cell"] for row in self.rows.values() if row["status"] != "match"])
        for cell, row in self.rows.items():
            self.assertEqual(row["counts"]["devices"], {"layout": self.summaries[cell]["units"], "reference": self.summaries[cell]["units"],
                                                        "matched": self.summaries[cell]["units"]}, cell)
            self.assertEqual(row["counts"]["pins"]["layout"], len(self.summaries[cell]["pins"]), cell)
            self.assertEqual(row["counts"]["pins"], {"layout": len(row["pins"]), "reference": len(row["pins"]), "matched": len(row["pins"])}, cell)
            self.assertEqual((row["anchored"], row["rejected"], row["pin_count_error"], row["error_count"]),
                             (sorted(pin.upper() for pin in row["pins"]), [], False, 0), cell)
            self.assertNotIn("device.property", row["category_counts"], cell)
            self.assertEqual(row["body_verification"], "verified", cell)

    def test_the_smallest_and_the_largest_cells_are_named_with_their_reports(self):
        self.assertEqual((self.cells["smallest"], self.cells["largest"]), ("XCORE_XDRV_XBOT", "XCORE"))
        self.assertEqual(self.cells["reports"], {"XCORE_XDRV_XBOT": "layout/lvs/cells/XCORE_XDRV_XBOT.report.json",
                                                 "XCORE": "layout/lvs/cells/XCORE.report.json"})
        self.assertEqual((self.rows["XCORE_XDRV_XBOT"]["units"], self.rows["XCORE_XDRV_XBOT"]["counts"]["nets"]["layout"]), (1, 2))
        self.assertEqual((self.rows["XCORE"]["units"], self.rows["XCORE"]["counts"]["nets"]["layout"]), (343, 39))
        self.assertEqual(self.rows["XCORE_XREF"]["counts"], {"nets": {"layout": 11, "reference": 11, "matched": 11},
                                                             "devices": {"layout": 26, "reference": 26, "matched": 26},
                                                             "pins": {"layout": 3, "reference": 3, "matched": 3}})
        self.assertEqual(self.rows["XCORE_XOSC"]["counts"]["devices"], {"layout": 155, "reference": 155, "matched": 155})
        for cell, path in self.cells["reports"].items():
            self.assertEqual(load(ROOT / path)["status"], "match", cell)
            self.assertEqual(load(ROOT / path)["top"], cell)

    def test_cells_json_binds_the_stream_the_reference_and_the_deck(self):
        stream_sha = load(RECORD)["stream"]["sha256"]
        self.assertEqual(self.cells["layout"], {"path": "layout/charge_pump.gds", "sha256": stream_sha,
                                                "top": "one subcircuit cell per compare"})
        self.assertEqual(self.cells["reference"], {"path": "layout/lvs/cells.spice", "sha256": digest(CELL_REFERENCE.read_bytes()),
                                                   "form": "subckt-call", "top": "the cell's own .subckt, named like the cell"})
        self.assertEqual(self.cells["deck"], {"name": "gf180mcu", "content_hash": run_lvs.DECK_HASH})
        self.assertIs(self.cells["options"]["anchor_top_level_pins"], True)
        self.assertIs(self.cells["options"]["strict_top_level_pin_count"], True)
        reference_sha = digest(CELL_REFERENCE.read_bytes())
        self.assertEqual(run_lvs.cell_binding_problems(self.cells, self.summaries, stream_sha, reference_sha), [])
        stale = {**self.cells, "layout": {**self.cells["layout"], "sha256": "0" * 64}}
        self.assertEqual(run_lvs.cell_binding_problems(stale, self.summaries, stream_sha, reference_sha),
                         ["layout.sha256 does not pin the committed stream"])
        stale = {**self.cells, "reference": {**self.cells["reference"], "sha256": "f" * 64}, "deck": {"name": "gf180mcu", "content_hash": "x"}}
        self.assertEqual(run_lvs.cell_binding_problems(stale, self.summaries, stream_sha, reference_sha),
                         ["reference.sha256 does not pin the committed cell reference", "deck.content_hash is not the pinned deck"])
        other = {**self.cells, "cells": self.cells["cells"][1:]}
        self.assertEqual(run_lvs.cell_binding_problems(other, self.summaries, stream_sha, reference_sha),
                         ["the compared cells are not the design's subcircuit cells, in reference order"])
        edited = {**self.cells, "cells": [{**row, "units": 0} if index == 0 else row for index, row in enumerate(self.cells["cells"])]}
        self.assertEqual(run_lvs.cell_binding_problems(edited, self.summaries, stream_sha, reference_sha),
                         ["cells[XCORE_XREF_XCTL_XTAIL] does not describe the design's cell"])

    def test_the_summary_rows_are_their_reports(self):
        for cell, path in self.cells["reports"].items():
            self.assertEqual(self.rows[cell], run_lvs.cell_summary(cell, self.summaries[cell], load(ROOT / path)), cell)
        smallest = run_lvs.cell_summary("XCORE_XREF_XCTL_XN1", self.summaries["XCORE_XREF_XCTL_XN1"], {
            "status": "match", "counts": {"devices": {"layout": 1}, "nets": {"layout": 2}, "pins": {"layout": 2}},
            "mismatch_count": 0, "error_count": 0, "category_counts": {},
            "mismatches": [{"category": "topology.top_level_pins_anchored", "details": {"pins": ["VSS", "XCORE_XREF_XCTL_M"]}}],
            "body_verification": {"status": "verified"}, "power_connectivity": {"status": "unchecked"}})
        self.assertEqual((smallest["pins"], smallest["anchored"], smallest["nets"]),
                         (["xcore_xref_xctl_m", "vss"], ["VSS", "XCORE_XREF_XCTL_M"],
                          ["xcore_xref_xctl_m", "xcore_xref_xctl_m", "vss", "vss"]))

    @simgate.requires_layout()
    def test_check_passes_on_the_committed_cells(self):
        result = run_runner("--check")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"{CELLS}: current; 66 subcircuit cells, 66 match", result.stdout)

    @simgate.requires_layout()
    def test_rerun_reproduces_the_smallest_and_the_largest_cell(self):
        result = run_runner("--check", "--rerun")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("current and the smallest and largest cells reproduced; 66 subcircuit cells, 66 match", result.stdout)

    @simgate.requires_layout()
    def test_check_fails_on_a_stale_cell_summary_or_report(self):
        with tempfile.TemporaryDirectory() as temp:
            root = copy_tree(temp)
            cells = root / "layout/lvs/cells.json"
            edited = load(cells)
            edited["cells"][0]["units"] = 0
            cells.write_text(json.dumps(edited, indent=2) + "\n")
            result = run_runner("--check", root=root)
            self.assertEqual(result.returncode, 3, result.stderr)
            self.assertIn("cells.json: cells[XCORE_XREF_XCTL_XTAIL] does not describe the design's cell", result.stderr)
            edited["cells"][0]["units"] = 1
            edited["largest"] = "XCORE_XREF"
            cells.write_text(json.dumps(edited, indent=2) + "\n")
            result = run_runner("--check", root=root)
            self.assertEqual(result.returncode, 3, result.stderr)
            self.assertIn("cells.json: its smallest and largest cells are not the design's", result.stderr)
        with tempfile.TemporaryDirectory() as temp:
            root = copy_tree(temp)
            report = root / "layout/lvs/cells/XCORE.report.json"
            edited = load(report)
            edited["status"] = "mismatch"
            report.write_text(json.dumps(edited, indent=2) + "\n")
            result = run_runner("--check", root=root)
            self.assertEqual(result.returncode, 3, result.stderr)
            self.assertIn("the cells.json summary of this cell is not its report's", result.stderr)
            (root / "layout/lvs/cells.json").unlink()
            result = run_runner("--check", root=root)
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertIn("cells.json: missing", result.stderr)

    @simgate.requires_layout()
    def test_check_fails_when_the_stream_moved_and_the_cells_did_not(self):
        with tempfile.TemporaryDirectory() as temp:
            root = copy_tree(temp)
            stream = root / "layout/charge_pump.gds"
            data = bytearray(stream.read_bytes())
            data[-1] ^= 1
            stream.write_bytes(bytes(data))
            result = run_runner("--check", root=root)
            self.assertEqual(result.returncode, 3, result.stderr)
            self.assertIn("klt lvs --check reports drifted", result.stderr)


def fake_lvs_klt(folder, check_status="match", checks=(), check_exit=0, run_exit=0, deck_hash=run_lvs.DECK_HASH, mutate=None):
    """A stand-in ``klt`` for the runner's compares: ``lvs --check`` prints a check report (``status`` and
    ``checks`` as given) and exits ``check_exit``; ``lvs <request>`` writes to ``-o`` the committed report of
    the request's ``layout.top`` (the whole-stream report for the top cell, else the cell's own) with
    ``mutate[top]`` applied over it and its recorded deck hash set to ``deck_hash``, and exits ``run_exit``.
    Every call is appended to ``calls.log`` as ``{"args": argv after klt, "top": the request's layout.top}``."""
    script = Path(folder) / "fake_lvs_klt.py"
    script.write_text(f'''
import json, sys
from pathlib import Path
args = sys.argv[1:]
top = None if args[1] == "--check" else json.loads(Path(args[1]).read_text())["layout"]["top"]
with open({str(Path(folder) / "calls.log")!r}, "a") as log:
    log.write(json.dumps({{"args": args, "top": top}}) + "\\n")
if top is None:
    print(json.dumps({{"status": {check_status!r}, "checks": {list(checks)!r}}}))
    sys.exit({check_exit})
committed = {str(LVS)!r} + ("/report.json" if top == {generate_layout.TOP_CELL!r} else "/cells/" + top + ".report.json")
report = json.loads(Path(committed).read_text())
report.update(json.loads({json.dumps(mutate or {})!r}).get(top, {{}}))
report["provenance"]["deck"]["content_hash"] = {deck_hash!r}
text = json.dumps(report, indent=2) + "\\n"
Path(args[args.index("-o") + 1]).write_text(text)
print(text, end="")
sys.exit({run_exit})
''')
    return script


class RunnerPlumbing(unittest.TestCase):
    """The CLI boundary and the committed-report pipeline both checks share, against a stand-in ``klt``
    (pure Python: nothing here skips). One handler in ``main`` turns each failure into an exit code:
    a refused design and a compare without a verdict into 1, a drifted deck and a malformed report into 3."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        # The toolchain guard has its own tests (sim/tests/test_layout.py); the stand-in speaks `lvs` only.
        guard = patch.object(run_lvs.toolchain_pin, "require_pinned", return_value=({}, {}))
        guard.start()
        self.addCleanup(guard.stop)

    def klt(self, **knobs):
        return (sys.executable, str(fake_lvs_klt(self.temp, **knobs)))

    def calls(self):
        """Every stand-in invocation so far, in order."""
        log = self.temp / "calls.log"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def run_main(self, *argv, klt=None):
        """``main(argv, klt)`` with stdout and stderr captured."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = run_lvs.main(list(argv), klt=klt or self.klt())
        return code, out.getvalue(), err.getvalue()

    def test_a_refused_design_exits_1_in_every_mode(self):
        """``--cells`` and ``--controls`` flatten the design outside the handler ``main`` used to keep around
        ``fresh_files`` only, and surfaced the DesignError as a traceback."""
        refused = self.temp / "charge_pump.spice"
        refused.write_text(NETLIST.read_text().replace("xm d g s b nfet_06v0 w={w}", "xm d g s b nfet_10v0_asym w={w}"))
        with patch.object(run_lvs, "NETLIST", refused):
            for argv in ([], ["--check"], ["--cells"], ["--controls"]):
                with self.subTest(argv=argv):
                    code, out, err = self.run_main(*argv)
                    self.assertEqual(code, 1, err)
                    self.assertIn("nfet_10v0_asym on xcore.xosc.xnand1.xm is refused: it needs a decision record (CLAUDE.md)", err)
                    self.assertEqual(out, "")
        self.assertEqual(self.calls(), [])

    def test_a_malformed_report_exits_3_instead_of_a_traceback(self):
        """``load_report`` refuses a duplicate key and truncated JSON with a ValueError no handler used to catch."""
        for name, attr, text, needle in (
                ("report.json", "REPORT", '{"status": "match", "status": "mismatch"}', "duplicate JSON object key 'status'"),
                ("report.json", "REPORT", '{"status": "match"', "Expecting"),
                ("cells.json", "CELLS", '{"cells": [], "cells": []}', "duplicate JSON object key 'cells'")):
            with self.subTest(attr=attr, text=text):
                malformed = self.temp / name
                malformed.write_text(text)
                with patch.object(run_lvs, attr, malformed):
                    code, _, err = self.run_main("--check")
                self.assertEqual(code, 3, err)
                self.assertIn(needle, err)

    def test_a_compare_on_another_deck_exits_3(self):
        code, _, err = self.run_main("--check", "--rerun", klt=self.klt(deck_hash="sha256:" + "0" * 64))
        self.assertEqual(code, 3, err)
        self.assertIn(f"the compare recorded deck {run_lvs.DECK} sha256:" + "0" * 64 + f", not the pinned {run_lvs.DECK_HASH}", err)

    def test_a_compare_without_a_verdict_exits_1(self):
        for argv, knobs, needle in ((("--check",), dict(check_exit=1), "lvs --check"),
                                    (("--check", "--rerun"), dict(run_exit=1), "exited 1 without a report")):
            with self.subTest(argv=argv):
                code, _, err = self.run_main(*argv, klt=self.klt(**knobs))
                self.assertEqual(code, 1, err)
                self.assertIn(f"`{sys.executable}", err)
                self.assertIn(needle, err)
                self.assertIn("exited 1", err)

    def test_check_runs_both_report_kinds_through_the_stand_in(self):
        """``klt`` reaches every compare of the whole-stream and the cell checks: three cheap checks, and with
        ``--rerun`` the three compares, each of its request's own top."""
        fresh = run_lvs.fresh_files()
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(run_lvs.check(fresh, rerun=False, klt=self.klt()), 0, err.getvalue())
        self.assertEqual(err.getvalue(), "")
        self.assertIn(f"{REPORT}: current; status: mismatch", out.getvalue())
        self.assertIn(f"{CELLS}: current; 66 subcircuit cells, 66 match", out.getvalue())
        calls = self.calls()
        self.assertEqual([call["args"][:2] for call in calls], [["lvs", "--check"]] * 3)
        self.assertEqual([Path(call["args"][2]).name for call in calls], ["report.json", "XCORE_XDRV_XBOT.report.json", "XCORE.report.json"])
        self.assertEqual([call["top"] for call in calls], [None] * 3)
        (self.temp / "calls.log").unlink()
        code, out, err = self.run_main("--check", "--rerun")
        self.assertEqual(code, 0, err)
        self.assertEqual(err, "")
        self.assertIn(f"{REPORT}: current and reproduced; status: mismatch", out)
        self.assertIn(f"{CELLS}: current and the smallest and largest cells reproduced; 66 subcircuit cells, 66 match", out)
        calls = self.calls()
        self.assertEqual([call["args"][1] == "--check" for call in calls], [True, False] * 3)
        self.assertEqual([Path(call["args"][2]).name for call in calls if call["args"][1] == "--check"],
                         ["report.json", "XCORE_XDRV_XBOT.report.json", "XCORE.report.json"])
        self.assertEqual([call["top"] for call in calls], [None, generate_layout.TOP_CELL, None, "XCORE_XDRV_XBOT", None, "XCORE"])

    def test_check_names_each_shortfall_of_a_committed_report(self):
        """The four steps every committed report goes through, each with its exit code and its reason on stderr."""
        missing = self.temp / "missing.json"
        drifted = [dict(field="environment.layout_sha256", expected="a" * 8, actual="b" * 8, match=False)]
        cases = {
            "missing": (dict(REPORT=missing), {}, 2, f"{missing}: missing (run python3 layout/lvs/run_lvs.py)"),
            "cells.json missing": (dict(CELLS=missing), {}, 2, f"{missing}: missing (run python3 layout/lvs/run_lvs.py --cells)"),
            "klt lvs --check no longer holds": ({}, dict(check_status="drifted", checks=drifted), 3,
                                    f"{REPORT}: klt lvs --check reports drifted:\n  environment.layout_sha256: expected {'a' * 8}, found {'b' * 8}"),
            "not bound to the stream": (dict(STREAM=NETLIST), {}, 3,
                                    f"{REPORT}: provenance.input.content_hash does not pin the committed stream"),
            "whole-stream compare not reproduced": ({}, dict(mutate={generate_layout.TOP_CELL: {"status": "match"}}), 3,
                                    f"{REPORT}: a fresh compare differs from the committed report in status"),
            "cell compare not reproduced": ({}, dict(mutate={"XCORE_XDRV_XBOT": {"status": "mismatch"}}), 3,
                                    "XCORE_XDRV_XBOT.report.json: a fresh compare differs from the committed report in status"),
        }
        for name, (redirect, knobs, code, needle) in cases.items():
            with self.subTest(name=name):
                out, err = io.StringIO(), io.StringIO()
                with contextlib.ExitStack() as stack:
                    stack.enter_context(contextlib.redirect_stdout(out))
                    stack.enter_context(contextlib.redirect_stderr(err))
                    for attr, value in redirect.items():
                        stack.enter_context(patch.object(run_lvs, attr, value))
                    found = run_lvs.check(run_lvs.fresh_files(), rerun=True, klt=self.klt(**knobs))
                self.assertEqual(found, code, err.getvalue())
                self.assertIn(needle, err.getvalue())


if __name__ == "__main__":
    unittest.main()
