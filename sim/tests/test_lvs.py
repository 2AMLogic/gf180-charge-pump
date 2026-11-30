"""LVS of the charge-pump stream against its design netlist: reference, request, report binding, check modes and controls (issue #56).

Pure Python for the flattened reference, the request, the committed report and
its signoff binding (nothing here skips). The check, rerun and control tests
need the pinned ``klayout`` package and ``klt``: they skip without them and
fail under ``REQUIRE_SIM=1`` (CI), like the simulator-gated tests.
"""

import contextlib
import functools
import hashlib
import importlib.util
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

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
import toolchain_pin  # noqa: E402
from harness import simgate  # noqa: E402
from harness.strict_json import no_duplicate_keys  # noqa: E402

RUNNER = LVS / "run_lvs.py"
REQUEST = LVS / "request.json"
REFERENCE = LVS / "reference.spice"
REPORT = LVS / "report.json"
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


def _can_run():
    return importlib.util.find_spec("klayout") is not None and shutil.which("klt") is not None


def requires_layout(can_run):
    """Skip without the layout toolchain; fail when REQUIRE_SIM (CI) is set."""

    def decorate(fn):
        @functools.wraps(fn)
        def wrapper(self, *args, **kwargs):
            if not can_run():
                if simgate.require_sim_enabled():
                    self.fail("REQUIRE_SIM is set but the layout toolchain is unavailable: needs klayout and klt")
                raise unittest.SkipTest("needs klayout and klt")
            return fn(self, *args, **kwargs)

        return wrapper

    return decorate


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
        short = text.replace("xcore vdd vss en vout pgood cfa cfa_clk cfb cfb_clk charge_pump_core",
                             "xcore vdd vss en vout pgood cfa cfa_clk cfb charge_pump_core")
        with self.assertRaisesRegex(generate_layout.DesignError, "8 nets for 9 ports of charge_pump_core"):
            generate_layout.flatten(short)

    def test_device_nets_match_the_reference_cards(self):
        """#115: the generator resolves each device's nets as the reference does, so a body rail's label is the
        reference's own name for that body net."""
        devices = {device.path: device for device in generate_layout.flatten(NETLIST.read_text())[1]}
        self.assertEqual(len(devices), len(self.cards))
        for card in self.cards:
            tokens = card.split()
            nets = [token for token in tokens[1:] if "=" not in token][:-1]
            self.assertEqual(list(devices[tokens[0][1:]].nets), nets, card)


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
        self.assertEqual(self.report["counts"]["pins"], {"layout": 5, "reference": 5, "matched": 5})
        self.assertIs(self.report["options"]["anchor_top_level_pins"], True)
        anchored = [row for row in self.report["mismatches"] if row["category"] == "topology.top_level_pins_anchored"]
        self.assertEqual(len(anchored), 1)
        self.assertEqual(sorted(anchored[0]["details"]["pins"]), sorted(name.upper() for name in INTERFACE))
        self.assertEqual(run_lvs.observed(self.report)["anchored"], ["EN", "PGOOD", "VDD", "VOUT", "VSS"])
        self.assertEqual(self.report["net_correspondence"], [])

    def test_report_verdict_is_the_recorded_mismatch(self):
        self.assertEqual(self.report["status"], "mismatch")
        self.assertEqual(self.report["counts"]["devices"], {"layout": 564, "reference": 564, "matched": 0})
        self.assertEqual(self.report["counts"]["nets"], {"layout": 1455, "reference": 39, "matched": 0})
        self.assertEqual(self.report["mismatch_count"], 2624)
        self.assertEqual(self.report["error_count"], 2617)
        self.assertEqual(self.report["category_counts"], {
            "device.geometry_not_compared": 2, "device.placeholder_value": 2, "device.unmatched": 1128,
            "hints.rejected": 5, "net.merged": 34, "net.supply_fragmented": 2, "net.unmatched": 1450,
            "topology.top_level_pins_anchored": 1})
        self.assertTrue(all(row["severity"] != "error" for row in self.report["mismatches"] if row["category"] in
                            ("net.supply_fragmented", "device.geometry_not_compared", "device.placeholder_value")))

    def test_report_shows_the_unrouted_stream(self):
        errors = {(row["category"], row["side"]) for row in self.report["mismatches"] if row["severity"] == "error"}
        self.assertEqual(errors, {("net.unmatched", "layout"), ("net.merged", "reference"), ("device.unmatched", "layout"),
                                  ("device.unmatched", "reference"), ("hints.rejected", "both")})
        self.assertEqual(sum(1 for row in self.report["mismatches"] if row["category"] == "net.unmatched" and row["side"] == "layout"), 1450)
        rejected = sorted(row["details"]["anchored_top_level_pin"] for row in self.report["mismatches"] if row["category"] == "hints.rejected")
        self.assertEqual(rejected, ["EN", "PGOOD", "VDD", "VOUT", "VSS"])
        self.assertEqual(self.report["power_connectivity"]["status"], "unchecked")

    def test_report_verifies_every_body_and_keeps_the_five_pin_interface(self):
        """#115: no body sits on an anonymous net any more, and the rail islands named after the supply ports
        (VDD, VSS, VOUT) stay internal nodes rather than becoming extra ports."""
        self.assertNotIn("device.body_unverified", self.report["category_counts"])
        self.assertEqual(self.report["body_verification"], {
            "status": "verified", "reason": None, "device_classes": [], "device_count": 0, "findings": [], "finding_count": 0})
        self.assertNotIn("pin.count", self.report["category_counts"])
        self.assertEqual(self.report["counts"]["pins"], {"layout": 5, "reference": 5, "matched": 5})
        self.assertFalse(run_lvs.observed(self.report)["pin_count_error"])

    def test_report_discloses_the_unrouted_rails_as_fragmented_supplies(self):
        """#115: the rails are islands until the supply is routed (#113); klt names that state rather than
        hiding it -- VDD is the pad plus nine PMOS rails, VSS the pad, the substrate and the ten PNP wells."""
        fragmented = {row["details"]["supply"]: row["details"]["fragment_count"]
                      for row in self.report["mismatches"] if row["category"] == "net.supply_fragmented"}
        self.assertEqual(fragmented, {"VDD": 10, "VSS": 12})
        self.assertTrue(all(row["severity"] == "warning" and row["side"] == "layout"
                            for row in self.report["mismatches"] if row["category"] == "net.supply_fragmented"))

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
        self.assertEqual(grade["t1_met_count"], 4)
        item = next(row for row in grade["items"] if row["id"] == 4)
        self.assertEqual((item["status"], item["reason"], item["citation"]), ("unmet", "check_failed", None))
        self.assertTrue(item["graded_by_build"])
        for met in (1, 2, 9, 10):
            self.assertEqual(next(row for row in grade["items"] if row["id"] == met)["status"], "met")
        self.assertEqual(grade["build"]["git_commit"], COMMIT)

class Check(unittest.TestCase):
    @requires_layout(_can_run)
    def test_check_passes_on_the_committed_report(self):
        result = run_runner("--check")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("current; status: mismatch", result.stdout)

    @requires_layout(_can_run)
    def test_rerun_reproduces_the_committed_report(self):
        result = run_runner("--check", "--rerun")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("current and reproduced", result.stdout)

    @requires_layout(_can_run)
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
        self.assertEqual(base["anchored"], ["EN", "PGOOD", "VDD", "VOUT", "VSS"])
        self.assertFalse(base["pin_count_error"])
        for name in ("cut_supply_pin", "rename_supply_pin"):
            predicted, observed = rows[name][1:]
            self.assertEqual(observed["anchored"], ["EN", "PGOOD", "VOUT", "VSS"])
            self.assertEqual(observed["rejected"], ["EN", "PGOOD", "VOUT", "VSS"])
            self.assertEqual(observed["status"], "mismatch")
            self.assertTrue(all(observed[key] == value for key, value in predicted.items()))
        self.assertEqual(rows["cut_supply_pin"][2]["pins"], 4)
        self.assertTrue(rows["cut_supply_pin"][2]["pin_count_error"])
        self.assertEqual(rows["rename_supply_pin"][2]["pins"], 5)
        self.assertFalse(rows["rename_supply_pin"][2]["pin_count_error"])
        self.assertEqual(rows["rewire_device"][2]["anchored"], base["anchored"])
        self.assertEqual(rows["rewire_device"][2]["nets"], 1453)
        self.assertEqual(rows["rewire_device"][2]["devices"], 564)
        self.assertEqual(STREAM.read_bytes(), (ROOT / "layout/charge_pump.gds").read_bytes())
        self.assertEqual(run_lvs.fresh_files()[REFERENCE], REFERENCE.read_bytes())

    @requires_layout(_can_run)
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

    @requires_layout(_can_run)
    def test_check_fails_on_a_stale_reference(self):
        with tempfile.TemporaryDirectory() as temp:
            root = copy_tree(temp)
            reference = root / "layout/lvs/reference.spice"
            reference.write_text(reference.read_text().replace("m=109", "m=108"))
            result = run_runner("--check", root=root)
            self.assertEqual(result.returncode, 3)
            self.assertIn("reference.spice: differs from a fresh generation", result.stderr)

    @requires_layout(_can_run)
    def test_check_fails_when_a_file_is_missing(self):
        for name, code in (("report.json", 2), ("reference.spice", 2), ("request.json", 2)):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as temp:
                root = copy_tree(temp)
                (root / "layout/lvs" / name).unlink()
                result = run_runner("--check", root=root)
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertIn(f"{name}: missing", result.stderr)

    @requires_layout(_can_run)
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

    @requires_layout(_can_run)
    def test_rerun_requires_check(self):
        result = run_runner("--rerun")
        self.assertEqual(result.returncode, 2)
        self.assertIn("--rerun requires --check", result.stderr)

    @requires_layout(_can_run)
    def test_extraction_puts_every_body_on_its_design_rail(self):
        """#115, read from the extractor rather than the record: every NFET body is the one substrate net, named
        VSS by the rails; every PMOS body is its own cell's rail; the PNP collectors and bases are VSS too; no PMOS
        body is anonymous; and the top cell keeps exactly the five pad pins (the rail islands stay internal)."""
        with tempfile.TemporaryDirectory() as temp:  # klt writes its netlist beside the input unless told otherwise
            argv = [*toolchain_pin.KLT, "extract", str(STREAM), "--deck", "gf180mcu", "--top", "CHARGE_PUMP", "--top-cell-pins",
                    "-o", str(Path(temp) / "extracted.spice"), "--format", "json"]
            proc = subprocess.run(argv, capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        extraction = json.loads(proc.stdout)
        self.assertEqual(extraction["pin_count"], 5)
        self.assertEqual(extraction["unbiased_pmos_body_nets"], [])
        cells = {row["cell"]: row for row in load(RECORD)["body_rails"]["cells"]}
        bodies = Counter()
        for device in extraction["devices"]:
            path = [entry["cell"] for entry in device["instance_path"]]
            if device["class"] in ("nfet", "pfet"):
                rail = cells[path[-2]]["label"]
                written = rail.replace(".", "_")  # klt writes a dotted net name with an underscore
                body = device["nets"]["b"]
                self.assertTrue(body == written or body.startswith(written + "_"), ("/".join(path), body, rail))
                bodies[rail] += 1
            elif device["class"] == "bjt":
                self.assertEqual((device["nets"]["b"], device["nets"]["c"]), ("VSS", "VSS"), "/".join(path))
        self.assertEqual(bodies, Counter({"XCORE.VR": 81, "VSS": 146, "VDD": 48, "VOUT": 20}))
        kept = [w for w in extraction["warnings"] if w.startswith("kept ") and "label-named net(s) internal" in w]
        self.assertEqual(len(kept), 1, extraction["warnings"])
        for label in ("VDD", "VSS", "VOUT", "XCORE.VR"):
            self.assertIn(label, kept[0])


if __name__ == "__main__":
    unittest.main()
