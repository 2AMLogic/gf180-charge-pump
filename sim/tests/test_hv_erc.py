"""The committed HV supply and well-tie ERC binds the routed stream, its spec and the pinned deck."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

from layout.hv.erc import run_erc
from sim.tests.test_layout import copy_tree

ROOT = Path(__file__).resolve().parents[2]
HV = ROOT / "layout/hv"
ERC = HV / "erc"
STREAM = HV / "charge_pump_hv.gds"
SUPPLIES = ("vdd", "vss", "vout")
PORT_LABELS = {"vdd", "vss", "en", "vout", "pgood"}
UNLABELLED = ("vr_wells", "v1_wells", "v2_wells")
ANCHORED = ("anchored", "anchored_tap_open", "anchored_wrong_anchor")


def load(path):
    return json.loads(Path(path).read_text())


def digest(path):
    return "sha256:" + sha256(Path(path).read_bytes()).hexdigest()


def identity(box):
    return f"{box.left},{box.bottom},{box.right},{box.top}"


def finding_keys(findings):
    return sorted(
        (f["rule"], f["net"], f["layer"], f["bbox"]["left"], f["bbox"]["bottom"], f["bbox"]["right"], f["bbox"]["top"])
        for f in findings
    )


def missing(net, name, wells):
    return [("erc.missing_tie", net, name, *(int(value) for value in well.split(","))) for well in wells]


def stream_wells_and_labels():
    """Every Nwell and DNwell island id in the stream, and the texts on its two label layers."""
    from klayout import db

    layout = db.Layout()
    layout.read(str(STREAM))
    top = layout.cell("CHARGE_PUMP_HV")
    wells = {}
    for number in (21, 12):
        region = db.Region(top.begin_shapes_rec(layout.find_layer(number, 0))).merged()
        wells[f"{number}/0"] = {identity(polygon.bbox()) for polygon in region.each()}
    texts = {}
    for number, datatype in ((81, 10), (34, 10)):
        index = layout.find_layer(number, datatype)
        texts[f"{number}/{datatype}"] = (
            {text.string for text in db.Texts(top.begin_shapes_rec(index)).each()} if index is not None else set()
        )
    return wells, texts


def bulk_nets():
    """The nets the foundry reference names on a bulk terminal: MOS bodies and bipolar bases."""
    nets = set()
    for line in (HV / "foundry-reference.spice").read_text().splitlines():
        fields = line.split()
        if fields and fields[0][0] == "M":
            nets.add(fields[4])
        elif fields and fields[0][0] == "Q":
            nets.add(fields[2])
    return nets


class SupplyErc(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = load(ERC / "supply-spec.json")
        cls.report = load(ERC / "report.json")
        cls.control = load(ERC / "vdd-open.json")
        cls.ties = load(ERC / "well-ties.json")
        cls.classes = cls.ties["intact"]["classes"]
        cls.provenance = cls.report["provenance"]
        cls.declared = [tie["name"] for tie in cls.spec["ties"] if tie["well_layer"]]

    def test_report_binds_the_routed_stream_its_spec_and_the_pinned_deck(self):
        pins = load(ROOT / "layout/toolchain.json")
        stream = digest(STREAM)
        self.assertEqual(self.provenance["input"]["content_hash"], stream)
        self.assertEqual(stream, "sha256:" + load(HV / "record.json")["gds_sha256"])
        self.assertEqual(stream, "sha256:" + load(HV / "verification.json")["gds_sha256"])
        self.assertEqual(self.provenance["spec"]["content_hash"], digest(ERC / "supply-spec.json"))
        self.assertEqual(self.provenance["deck"]["content_hash"], pins["drc_deck_hash"])
        self.assertEqual(
            (self.provenance["klt_version"], self.provenance["klt_git_commit"]),
            (pins["klt_version"], pins["klt_last_verified_commit"]),
        )
        self.assertEqual(self.report["file"], {"path": "layout/hv/charge_pump_hv.gds", "scope": "repo"})
        self.assertEqual(self.report["spec"], "layout/hv/erc/supply-spec.json")

    def test_report_is_clean_and_grades_every_declared_tie(self):
        coverage = self.report["erc_coverage"]
        self.assertEqual((self.report["erc_status"], self.report["erc_findings"]), ("clean", []))
        self.assertEqual(
            {row["name"]: row["matched_islands"] for row in self.report["nets"]}, dict.fromkeys(SUPPLIES, 1)
        )
        for key in ("skipped", "unknown", "layers_in_stream_without_declaration"):
            self.assertEqual(coverage[key], [], key)
        for name in (tie["name"] for tie in self.spec["ties"]):
            self.assertIn(f"erc.missing_tie:{json.dumps([name])}", coverage["checked"])

    def test_every_well_in_the_stream_is_tied_or_disclosed_by_its_own_class(self):
        wells, texts = stream_wells_and_labels()
        disclosed = self.spec["ties_disclosure"]["undeclared_classes"]
        # The five ports are named on Metal5; the Metal1 label layer the anchored spec declares is empty.
        self.assertEqual(texts, {"81/10": PORT_LABELS, "34/10": set()})
        self.assertEqual(sorted(disclosed), sorted(UNLABELLED))
        self.assertEqual(sorted(self.classes), sorted(self.declared + disclosed))
        bodies = defaultdict(list)
        for body in self.report["provenance"]["substrate_bodies"]:
            if body["kind"] == "well":
                self.assertEqual(len(body["ties"]), 1, body)
                bodies[body["ties"][0]].append(body["id"])
        assigned = defaultdict(list)
        for name, entry in self.classes.items():
            # The class takes its net from the foundry reference, and klt grades only a labelled net.
            self.assertIn(entry["net"], bulk_nets(), name)
            self.assertEqual(name in self.declared, entry["net"] in texts["81/10"], name)
            assigned[entry["layer"]].extend(entry["wells"])
            if name in self.declared:
                self.assertEqual(sorted(bodies[name]), entry["wells"], name)
        self.assertEqual({layer: set(ids) for layer, ids in assigned.items()}, wells)
        self.assertEqual(sum(map(len, assigned.values())), sum(map(len, wells.values())))
        self.assertEqual(sorted(bodies), sorted(self.declared))
        self.assertEqual(
            {entry["id"]: entry["reason"] for entry in self.report["erc_coverage"]["inapplicable"]},
            {f"erc.missing_tie:{json.dumps([name])}": "ties_disclosed_unexpressible" for name in disclosed},
        )
        self.assertEqual(
            [
                (body["id"], body["ties"])
                for body in self.report["provenance"]["substrate_bodies"]
                if body["kind"] == "substrate"
            ],
            [("vsubs", ["substrate"])],
        )

    def test_source_classes_refuse_an_island_no_class_names(self):
        spec = {
            "ties": [
                {"name": "a_wells", "well_layer": "21/0", "net": "vdd"},
                {"name": "b_wells", "well_layer": "21/0", "net": "vss"},
            ],
            "ties_disclosure": {"undeclared_classes": ["c_wells"]},
        }
        nwell = {(21, 0): {"1,1,2,2": "vdd", "3,3,4,4": "vss"}}
        self.assertEqual(
            run_erc.source_classes(spec, {**nwell, (12, 0): {"5,5,6,6": "c"}}),
            {
                "a_wells": {"net": "vdd", "layer": "21/0", "wells": ["1,1,2,2"]},
                "b_wells": {"net": "vss", "layer": "21/0", "wells": ["3,3,4,4"]},
                "c_wells": {"net": "c", "layer": "12/0", "wells": ["5,5,6,6"]},
            },
        )
        with self.assertRaisesRegex(ValueError, "biased at vout, which 0 classes name"):
            run_erc.source_classes(spec, {(21, 0): {"1,1,2,2": "vdd", "3,3,4,4": "vout"}})
        claimed = {
            **spec,
            "ties": [*spec["ties"], {"name": "c_wells", "well_layer": "21/0", "net": "vdd"}],
            "ties_disclosure": None,
        }
        with self.assertRaisesRegex(ValueError, "biased at vdd, which 2 classes name"):
            run_erc.source_classes(claimed, nwell)
        with self.assertRaisesRegex(ValueError, "c_wells names no well"):
            run_erc.source_classes(spec, nwell)

    def test_vdd_pad_open_takes_the_well_taps_off_the_labelled_island(self):
        control = self.control
        self.assertEqual(
            (control["top"], control["removed"]["net"], control["removed"]["layer"]), ("CHARGE_PUMP_HV", "vdd", "41/0")
        )
        self.assertEqual(control["spec_sha256"], self.provenance["spec"]["content_hash"])
        self.assertEqual(control["deck_hash"], self.provenance["deck"]["content_hash"])
        self.assertEqual(control["reference_sha256"], digest(HV / "foundry-reference.spice"))
        self.assertEqual(control["intact"]["stream_sha256"], self.provenance["input"]["content_hash"])
        self.assertNotEqual(control["open"]["stream_sha256"], control["intact"]["stream_sha256"])
        self.assertEqual(control["open"]["erc_status"], "violations")
        self.assertEqual(
            finding_keys(control["open"]["findings"]),
            sorted(missing("vdd", "vdd_wells", self.classes["vdd_wells"]["wells"])),
        )
        # One label per supply: the orphaned pad keeps it, so the labelled-island count does not move.
        self.assertEqual(control["open"]["islands"], control["intact"]["islands"])
        self.assertEqual(
            control["open"]["tied_wells"],
            {name: count for name, count in control["intact"]["tied_wells"].items() if name != "vdd_wells"},
        )

    def test_unlabelled_wells_share_one_conductor_per_class_under_anchor_labels(self):
        classes, anchored = self.classes, self.ties["anchored"]
        self.assertEqual((anchored["erc_status"], anchored["findings"]), ("clean", []))
        self.assertEqual(anchored["tied_wells"], {name: len(entry["wells"]) for name, entry in classes.items()})
        self.assertNotEqual(anchored["spec_sha256"], self.provenance["spec"]["content_hash"])
        self.assertNotEqual(anchored["stream_sha256"], self.provenance["input"]["content_hash"])
        for name in UNLABELLED:
            # Each label sits on a tap contact of its own class's first well.
            x, y = anchored["labels"][classes[name]["net"]]
            left, bottom, right, top = (int(value) for value in classes[name]["wells"][0].split(","))
            self.assertTrue(left <= x <= right and bottom <= y <= top, name)
        opened = self.ties["anchored_tap_open"]
        self.assertEqual(
            {(row["class"], tuple(row["well_dbu"])) for row in opened["removed"]},
            {(name, tuple(int(value) for value in classes[name]["wells"][1].split(","))) for name in UNLABELLED},
        )
        self.assertTrue(all(row["contacts"] > 0 for row in opened["removed"]))
        self.assertEqual(opened["erc_status"], "violations")
        self.assertEqual(
            finding_keys(opened["findings"]),
            sorted(
                key
                for name in UNLABELLED
                for key in missing(classes[name]["net"], name, classes[name]["wells"][1:2])
            ),
        )
        self.assertEqual(
            opened["tied_wells"], {name: len(entry["wells"]) - (name in UNLABELLED) for name, entry in classes.items()}
        )
        wrong = self.ties["anchored_wrong_anchor"]
        self.assertEqual(wrong["erc_status"], "violations")
        self.assertEqual(
            finding_keys(wrong["findings"]),
            sorted(key for name in UNLABELLED for key in missing(classes[name]["net"], name, classes[name]["wells"])),
        )
        self.assertEqual(
            wrong["tied_wells"],
            {name: len(entry["wells"]) for name, entry in classes.items() if name not in UNLABELLED},
        )
        # The same three anchor positions now carry each class's label on a foreign class's conductor.
        self.assertNotEqual(wrong["labels"], anchored["labels"])
        self.assertEqual(sorted(wrong["labels"].values()), sorted(anchored["labels"].values()))
        self.assertEqual(len({self.ties[variant]["stream_sha256"] for variant in ANCHORED}), len(ANCHORED))
        self.assertEqual({self.ties[variant]["spec_sha256"] for variant in ANCHORED}, {anchored["spec_sha256"]})

    def test_readme_reports_the_verdict_counts_and_disclosed_classes(self):
        readme = (HV / "README.md").read_text()
        row = next(line for line in readme.splitlines() if line.startswith("| klayout-tools ERC |"))
        counts = {name: len(entry["wells"]) for name, entry in self.classes.items()}
        self.assertIn("**0 findings**", row)
        self.assertIn("[Report](erc/report.json)", row)
        self.assertIn("disclosed as undeclared", row)
        for net, name in (("vr", "vr_wells"), ("v1", "v1_wells"), ("v2", "v2_wells")):
            self.assertIn(f"`{net}` ({counts[name]})", row)
        self.assertEqual((counts["vdd_wells"], counts["bandgap_base"], counts["vout_wells"]), (9, 10, 16))
        for phrase in ("nine `vdd` wells", "ten bandgap base tubs", "sixteen `vout` deep wells"):
            self.assertIn(phrase, row)
        section = readme.split("## Supply and well ties")[1].split("\n## ")[0]
        for name in (*self.declared, *UNLABELLED):
            self.assertIn(f"`{name}`", section)
        self.assertIn("`ties_disclosure.undeclared_classes`", section)
        self.assertIn(f"The macro draws {sum(counts.values())} well islands", section)
        self.assertIn("[Well ties](erc/well-ties.json)", section)

    def test_check_exits_3_without_the_pinned_toolchain(self):
        with tempfile.TemporaryDirectory() as temp:
            root = copy_tree(temp)
            env = {**os.environ, "PATH": str(root / "empty-bin")}
            result = subprocess.run(
                [sys.executable, "layout/hv/erc/run_erc.py", "--check"],
                cwd=root, env=env, capture_output=True, text=True, check=False,
            )
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertIn("klt --version", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
