"""The stage-1 shunt repair of issue #271: the landed macro, its receipts and the records measured on its extraction."""

import ast
import contextlib
import gzip
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from klayout import db

ROOT = Path(__file__).resolve().parents[2]
HV = ROOT / "layout/hv"
REPAIR = HV / "probes/shunt-repair"
MACRO = HV / "experiments/shunt-repair"
DESIGN = ROOT / "design"
sys.path.insert(0, str(ROOT))
from sim.tests.support import FORMER, hv_netlist_of, load, patch_former_design
from sim.tests.test_hv_screen_corners import OTHER_CIRCUIT_UNIT, reported

FORMER_MODELS = {"cap_mim_2f0_m4m5_noshield": 151, "nfet_03v3": 48, "nfet_06v0": 48, "nfet_10v0_asym": 8,
                 "pfet_03v3": 91, "pfet_06v0": 8, "pfet_10v0_asym": 64, "pnp_05p00x05p00": 10,
                 "ppolyf_u_1k": 8, "ppolyf_u_1k_6p0": 19}
REPAIR_MODELS = {**FORMER_MODELS, "cap_mim_2f0_m4m5_noshield": 149, "nfet_03v3": 72, "nfet_06v0": 88,
                 "pfet_03v3": 115, "pfet_06v0": 16}
EARLIER = HV / "probes/north-vout"
EARLIER_DIGEST = "9d74d6aeea82f53370cc8d9a6424ed6f8cedec31234d56c6269a5360c1fbd3ae"


def bench():
    """The macro's bench with the benches it imports, apart from other screens' cached modules."""
    with patch.dict(sys.modules), patch.object(sys, "path", list(sys.path)):
        # A cached topology-compare/compare.py would mask the bench's hv-variant/compare.py.
        for stem in ("compare", "routed_corners_bench", "reference_bypass_bench", "bench",
                     "screen_corners_bench", "shunt_repair_macro"):
            sys.modules.pop(stem, None)
        return load("shunt_repair_macro", MACRO / "bench.py")


def parsed(source):
    """The generator's code and values, without its comments."""
    return ast.dump(ast.parse(source))


class Macro(unittest.TestCase):
    """The stream, its receipts and its routed circuit: the repair circuit PR #320 measured, drawn and checked."""

    @classmethod
    def setUpClass(cls):
        cls.stream = (HV / "charge_pump_hv.gds").read_bytes()
        cls.digest = sha256(cls.stream).hexdigest()
        cls.record = json.loads((HV / "record.json").read_text())
        cls.circuit = gzip.decompress((HV / "capacitance.spice.gz").read_bytes())

    def test_the_earlier_stream_is_frozen_and_differs_in_port_metal_alone(self):
        """The nine-corner, load-line, fast-hot, precheck, packing and paired-deck records were measured on
        probes/north-vout, the stream before issue #374 moved vout to the west edge. It is the landed netlist with
        the same devices and wells: outside the north pad row and the west tap, every layer of the landed stream is
        its copy, so only two ports' metal moved."""
        stream = (EARLIER / "charge_pump_hv.gds").read_bytes()
        earlier = json.loads((EARLIER / "record.json").read_text())
        self.assertEqual(sha256(stream).hexdigest(), EARLIER_DIGEST)
        self.assertNotEqual(EARLIER_DIGEST, self.digest)
        self.assertEqual(earlier["gds_sha256"], EARLIER_DIGEST)
        for key in ("cell", "ports", "netlist_sha256", "instances", "instances_by_model", "unit_pcells",
                    "layout_pdk", "ldmos_source_sha256", "device_rectangle_xywh_um", "device_rectangle_um2",
                    "functional_projection", "conducting_projection", "omitted_parasitics"):
            self.assertEqual(earlier[key], self.record[key], key)
        self.assertEqual(earlier["outline_xywh_um"], [-17.6, 0.0, 831.31, 1034.25])
        self.assertEqual(self.record["outline_xywh_um"], [-25.0, 0.0, 838.71, 1034.25])
        readme = (HV / "README.md").read_text()
        self.assertIn("`9d74d6ae…`", readme.split("## Nine corners with routed capacitance")[1].split("\n## ")[0])
        self.assertIn("(probes/north-vout/README.md)", readme)
        old, new = db.Layout(), db.Layout()
        old.read(str(EARLIER / "charge_pump_hv.gds"))
        new.read(str(HV / "charge_pump_hv.gds"))
        old_top, new_top = old.top_cell(), new.top_cell()
        self.assertEqual({c.name for c in old.each_cell()}, {c.name for c in new.each_cell()})
        windows = db.Region(db.Box(-10**8, 1014250, 10**8, 10**8)) + db.Region(db.Box(-10**8, -10**8, 0, 199340))
        moved = 0
        for li in old.layer_indexes():
            info = old.get_info(li)
            before = db.Region(old_top.begin_shapes_rec(li)).merged()
            after = db.Region(new_top.begin_shapes_rec(new.find_layer(info.layer, info.datatype))).merged()
            diff = before ^ after
            self.assertTrue((diff - windows).is_empty(), f"{info.layer}/{info.datatype} changed outside the ports")
            moved += diff.count()
        self.assertEqual({(new.get_info(i).layer, new.get_info(i).datatype) for i in new.layer_indexes()},
                         {(old.get_info(i).layer, old.get_info(i).datatype) for i in old.layer_indexes()})
        self.assertGreater(moved, 0)

    def test_the_landed_design_is_the_patch_on_the_former_one_and_the_measured_netlist(self):
        """The change that landed is `repair.patch` and nothing else: on the former generator, well boxes and
        placement it gives the committed ones, and the netlist is byte for byte the one the 24 us deck measured.
        The generator is compared as parsed code, so a comment-only correction does not fail it."""
        with tempfile.TemporaryDirectory() as temp:
            tree = patch_former_design(temp, MACRO / "repair.patch")
            for name in ("layout/hv/erc/supply-spec.json",
                         "layout/hv/precheck/charge_pump_hv_quarter.compose.json"):
                self.assertEqual((tree / name).read_bytes(), (ROOT / name).read_bytes(), name)
            self.assertEqual(parsed((tree / "design/generate_netlist.py").read_text()),
                             parsed((DESIGN / "generate_netlist.py").read_text()), "design/generate_netlist.py")
            self.assertEqual(hv_netlist_of(tree).read_bytes(), (REPAIR / "repair.spice").read_bytes())
        self.assertEqual((DESIGN / "charge_pump_hv.spice").read_bytes(), (REPAIR / "repair.spice").read_bytes())
        for flag in ((), ("--hv",)):
            result = subprocess.run([sys.executable, str(DESIGN / "generate_netlist.py"), *flag, "--check"],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_the_former_macro_is_frozen_whole(self):
        """The records measured on the former macro read this copy, so its files have to stay the ones they name."""
        record = json.loads((FORMER / "record.json").read_text())
        gds = sha256((FORMER / "charge_pump_hv.gds").read_bytes()).hexdigest()
        self.assertEqual(gds, "38102cdc8b93f7c280dedf76eb887b78950e867a8409f180c886b578cfa9eee8")
        self.assertEqual(record["netlist_sha256"], sha256((FORMER / "charge_pump_hv.spice").read_bytes()).hexdigest())
        self.assertEqual({json.loads((FORMER / name).read_text())["gds_sha256"]
                          for name in ("record.json", "verification.json", "electrical.json", "deck-comparison.json")}, {gds})
        self.assertEqual(json.loads((FORMER / "electrical.json").read_text())["extracted_device_netlist_sha256"],
                         sha256((FORMER / "extracted.spice").read_bytes()).hexdigest())
        sweep = json.loads(gzip.decompress((FORMER / "hv-variant.json.gz").read_bytes()))
        self.assertEqual(sweep["inputs"]["design_netlist_sha256"], record["netlist_sha256"])
        self.assertEqual(sweep["inputs"]["generator_sha256"], sha256((FORMER / "generate_netlist.py").read_bytes()).hexdigest())
        for row in sweep["records"]:
            log = ROOT / "sim/hv-variant/records/logs" / f"{row['id']}.{row['log_sha256']}.log.gz"
            self.assertEqual(sha256(gzip.decompress(log.read_bytes())).hexdigest(), row["log_sha256"], row["id"])
        with tempfile.TemporaryDirectory() as temp:
            (Path(temp) / "design").mkdir()
            shutil.copyfile(FORMER / "generate_netlist.py", Path(temp) / "design/generate_netlist.py")
            self.assertEqual(hv_netlist_of(temp).read_bytes(), (FORMER / "charge_pump_hv.spice").read_bytes())

    def test_the_macro_is_generated_from_the_repair_netlist(self):
        record, former = self.record, json.loads((FORMER / "record.json").read_text())
        self.assertEqual(record["gds_sha256"], self.digest)
        self.assertEqual(record["netlist_sha256"], sha256((REPAIR / "repair.spice").read_bytes()).hexdigest())
        self.assertEqual((record["instances"], record["instances_by_model"]), (549, REPAIR_MODELS))
        self.assertEqual((former["instances"], former["instances_by_model"]), (455, FORMER_MODELS))
        self.assertEqual(record["ldmos_source_sha256"], former["ldmos_source_sha256"])
        for key in ("cell", "ports", "layout_pdk"):
            self.assertEqual(record[key], former[key], key)
        # the 40 diode fingers, 24 inverter copies and 8 PMOS fingers cost 20.22 um of height and no width;
        # the west port of issue #374 then adds 7.40 um of width and moves the west edge by the same
        earlier = json.loads((EARLIER / "record.json").read_text())
        self.assertEqual(earlier["outline_xywh_um"][:3], former["outline_xywh_um"][:3])
        self.assertAlmostEqual(record["outline_xywh_um"][3] - former["outline_xywh_um"][3], 20.22, places=2)
        self.assertEqual((record["outline_xywh_um"][0], record["outline_xywh_um"][2]), (-25.0, 838.71))
        self.assertAlmostEqual(record["functional_projection"]["open_fraction"], 0.5338, places=3)

    def test_the_foundry_and_project_checks_bind_the_stream(self):
        verification = json.loads((HV / "verification.json").read_text())
        former = json.loads((FORMER / "verification.json").read_text())
        self.assertEqual(verification["gds_sha256"], self.digest)
        self.assertEqual(verification["native_lvs"], {"devices": {"Match": 549}, "nets": {"Match": 57},
                                                     "pins": {"Match": 5}, "status": "match"})
        self.assertEqual(verification["native_vout_open"]["status"], "mismatch")
        self.assertEqual(verification["klt_lvs"]["status"], "match")
        self.assertEqual(verification["klt_lvs"]["counts"],
                         {"nets": {"layout": 57, "reference": 57, "matched": 57},
                          "devices": {"layout": 549, "reference": 549, "matched": 549},
                          "pins": {"layout": 5, "reference": 5, "matched": 5}})
        self.assertEqual((verification["klt_drc"]["violations"], verification["klt_vout_open"]["status"]), (0, "mismatch"))
        self.assertEqual(verification["native_ldmos_junctions"]["status"], "match")
        # the six disclosed 10 V PCell markers and nothing else, under the tools that checked the landed macro
        self.assertEqual(verification["native_drc"], former["native_drc"])
        for key in ("shuttle_image", "shuttle_pdk"):
            self.assertEqual(verification[key], former[key], key)
        for key in ("klt_drc", "klt_lvs"):
            self.assertEqual(verification[key]["klt_commit"], former[key]["klt_commit"], key)

    def test_every_physical_device_has_one_pdk_call_and_the_nominal_runs_bind_it(self):
        result = json.loads((HV / "electrical.json").read_text())
        deck = (HV / "extracted.spice").read_bytes()
        self.assertEqual(sha256(deck).hexdigest(), result["extracted_device_netlist_sha256"])
        self.assertEqual(result["gds_sha256"], self.digest)
        calls = [line.lower().split() for line in deck.decode().splitlines() if line.startswith("X")]
        models = Counter()
        for row in calls:
            model, = (arg for arg in row if arg in self.record["instances_by_model"])
            models[model] += 1
        self.assertEqual(models, self.record["instances_by_model"])
        self.assertEqual(len(calls), self.record["instances"])
        light, sizing = sorted(result["cases"], key=lambda case: case["load_a"])
        self.assertEqual([case["load_a"] for case in (light, sizing)], [1e-5, 2.5e-4])
        for case in (light, sizing):
            self.assertGreaterEqual(case["hold_v"][0], 8.0)
            self.assertLessEqual(case["hold_v"][1], 9.0)

    def test_the_supply_erc_binds_the_stream(self):
        report = json.loads((HV / "erc/report.json").read_text())
        former = json.loads((FORMER / "erc/report.json").read_text())
        self.assertEqual(report["provenance"]["input"]["content_hash"], "sha256:" + self.digest)
        self.assertEqual(report["provenance"]["spec"]["content_hash"],
                         "sha256:" + sha256((HV / "erc/supply-spec.json").read_bytes()).hexdigest())
        self.assertEqual((report["erc_status"], report["erc_findings"]), ("clean", []))
        self.assertEqual(report["erc_coverage"], former["erc_coverage"])
        self.assertEqual(report["nets"], former["nets"])

        def classes(report):
            return sorted((body["kind"], tuple(body["ties"])) for body in report["provenance"]["substrate_bodies"])

        self.assertEqual(classes(report), classes(former))
        self.assertEqual(len(classes(report)), 36)

        def vout_wells(spec):
            return next(tie for tie in spec["ties"] if tie["name"] == "vout_wells")

        former, fresh = (json.loads(path.read_text()) for path in
                         (FORMER / "erc/supply-spec.json", HV / "erc/supply-spec.json"))
        # only the sixteen vout deep wells move, with the placer; every other class and declaration is the landed one
        self.assertEqual([tie for tie in former["ties"] if tie is not vout_wells(former)],
                         [tie for tie in fresh["ties"] if tie is not vout_wells(fresh)])
        for key in ("stackup", "vias", "nets", "ties_disclosure", "_comment"):
            self.assertEqual(former[key], fresh[key], key)
        self.assertEqual(len(vout_wells(fresh)["well_requires_boxes"]), 16)
        self.assertNotEqual(vout_wells(former)["well_requires_boxes"], vout_wells(fresh)["well_requires_boxes"])

    def test_the_composed_die_places_the_macro_and_the_composer_pins_it(self):
        # the quarter-slot die of the compose flow on main (pad routing and dummy fill), on the earlier stream
        compose = json.loads((HV / "precheck/charge_pump_hv_quarter.compose.json").read_text())
        former = json.loads((FORMER / "precheck/charge_pump_hv_quarter.compose.json").read_text())
        self.assertEqual(compose["pump_gds_sha256"], EARLIER_DIGEST)
        self.assertEqual(sha256((HV / "precheck/charge_pump_hv_quarter.oas").read_bytes()).hexdigest(),
                         compose["output_sha256"])
        self.assertEqual(compose["placement_transform"], {"dx_um": 569.0, "dy_um": 748.0, "rotation_deg": 0,
                                                           "mirror": False, "scale": 1.0})
        self.assertEqual(compose["placed_macro_extent_um"], [551.4, 748.0, 1382.71, 1782.25])
        self.assertEqual(compose["core_clearances_um"], {"left": 109.4, "right": 111.29, "bottom": 306.0, "top": 306.75})
        self.assertEqual((compose["xor_diff_polygons"], compose["frame_overlap_layers"]), (0, []))
        for key in ("frame_input_sha256", "frame_instances", "frame_only", "top_cell", "macro_cell", "dbu_um",
                    "die_extent_um", "core_area_um", "xor_layers_checked", "output"):
            self.assertEqual(compose[key], former[key], key)
        # the landed die is 10 um higher and carries the landed stream; both carry the fill and pad routing
        self.assertEqual(former["placement_transform"]["dy_um"], 758.0)
        self.assertEqual(former["pump_gds_sha256"], sha256((FORMER / "charge_pump_hv.gds").read_bytes()).hexdigest())
        for key in ("pad_routing", "dummy_fill"):
            self.assertEqual(list(compose[key]), list(former[key]), key)
        source = (HV / "precheck/compose_die.py").read_text()
        self.assertIn(f'PUMP_GDS_SHA256 = "{EARLIER_DIGEST}"', source)
        self.assertIn("PLACEMENT_DY_UM = 748.0", source)

    def test_the_quarter_slot_precheck_binds_the_filled_die_and_reads_as_the_landed_one(self):
        """The shuttle precheck on the composed, filled die of the earlier stream fails on its six disclosed markers alone."""
        results = json.loads((HV / "precheck/results.json").read_text())
        former = json.loads((FORMER / "precheck/results.json").read_text())
        compose = json.loads((HV / "precheck/charge_pump_hv_quarter.compose.json").read_text())
        for key, value in results["placement"].items():
            self.assertEqual(value, compose[key], key)
        self.assertEqual(results["placement"]["pump_gds_sha256"], EARLIER_DIGEST)
        for key in ("shuttle_image", "shuttle_pdk", "precheck_commit", "precheck_py_sha256", "rule_file_sha256",
                    "tools", "template", "options", "stages_run", "attribution"):
            self.assertEqual(results[key], former[key], key)
        die, former_die = (run["runs"]["charge_pump_hv_quarter.oas"] for run in (results, former))
        self.assertEqual(die["input_sha256"],
                         sha256((HV / "precheck/charge_pump_hv_quarter.oas").read_bytes()).hexdigest())
        self.assertEqual((die["exit_code"], former_die["exit_code"]), (1, 1))
        for key in ("metrics", "rule_counts", "errors"):
            self.assertEqual(die[key], former_die[key], key)
        self.assertEqual(die["rule_counts"]["klayout_drc"], {"DF.13_MV": 3, "MDN.17": 3})
        self.assertEqual(results["runs"]["frame_only.oas"], former["runs"]["frame_only.oas"])

    def test_the_routed_circuit_is_the_earlier_stream_s_extraction_and_carries_the_repair(self):
        calls = [line.split() for line in self.circuit.decode().splitlines() if line.startswith("X")]
        models = Counter(next(arg for arg in row if arg in REPAIR_MODELS) for row in calls)
        self.assertEqual(len(calls), 549)
        self.assertEqual(dict(models), REPAIR_MODELS)
        # each stage-1 clamp finger returns through a diode of its own geometry, and the amplifier has no capacitor
        diode = [row for row in calls if row[1:3] == ["xsh1_cs", "xsh1_cs"]]
        clamp = [row for row in calls if row[1:4] == ["v1", "xsh1_gate", "xsh1_cs"]]
        self.assertEqual((len(diode), len(clamp)), (40, 40))
        self.assertEqual({tuple(row[4:]) for row in diode}, {tuple(row[4:]) for row in clamp})
        self.assertEqual([row for row in calls if row[1:3] == ["xsh1_gate", "v1"]], [])
        # twenty-four inverter copies on each output clock, six fingers on each stage-1 PMOS switch
        for pins in (("vr", "xosc_a1", "clka"), ("vss", "xosc_a1", "clka"),
                     ("vr", "xosc_b1", "clkb"), ("vss", "xosc_b1", "clkb")):
            self.assertEqual(sum(1 for row in calls if tuple(row[1:4]) == pins), 24, pins)
        for anode, cathode in (("c1a", "c1b"), ("c1b", "c1a")):
            self.assertEqual(sum(1 for row in calls if row[1:5] == [anode, cathode, "v1", "v1"]
                                 and row[5] == "pfet_06v0"), 6)
        # the output divider's high side is 32 squares from vout to its midpoint and 30 from there to feedback
        divider = sorted((int(row[5].removeprefix("r_length=").removesuffix("U")), row[1], row[2]) for row in calls
                         if row[4] == "ppolyf_u_1k_6p0" and "xsh2_xhi_m" in row[1:3])
        self.assertEqual(divider, [(30, "xsh2_xhi_m", "xsh2_fb"), (32, "vout", "xsh2_xhi_m")])
        self.assertEqual(sum(1 for line in self.circuit.decode().splitlines() if line.startswith("Croute")), 378)


class MacroRecords(unittest.TestCase):
    """The macro's nine-corner bench: the decks it renders on the earlier stream's extraction."""

    @classmethod
    def setUpClass(cls):
        cls.bench = bench()
        cls.directory = MACRO / "corners"

    def test_the_bench_reads_the_landed_bench_s_decks_on_the_earlier_stream_s_extraction(self):
        bench = self.bench
        self.assertEqual(bench.INVENTORY, (363, 149, 10))
        self.assertEqual((bench.STREAM, bench.CIRCUIT),
                         (EARLIER / "charge_pump_hv.gds", HV / "capacitance.spice.gz"))
        self.assertEqual(bench.input_hashes(), {
            "gds_sha256": sha256((EARLIER / "charge_pump_hv.gds").read_bytes()).hexdigest(),
            "device_and_capacitance_netlist_sha256": sha256(bench.circuit_text()).hexdigest()})
        self.assertEqual(sorted(bench.CASES), sorted(
            [f"load-{corner}" for corner in bench.SCREENED] + [f"shutdown-{corner}" for corner in bench.SENTINELS]))
        self.assertEqual(len(bench.CASES), 14)
        with tempfile.TemporaryDirectory() as temp:
            bench.render(Path(temp) / "fleet")
            request = json.loads((Path(temp) / "fleet/request.json").read_text())
            self.assertEqual((Path(temp) / "fleet/decks/charge_pump_hv.spice").read_bytes(), bench.circuit_text())
        self.assertEqual(sorted(deck["id"] for deck in request["decks"]), sorted(bench.CASES))

    def test_the_fourteen_decks_screen_the_macro_s_own_pairs_and_the_shutdown_cases_are_the_landed_ones(self):
        """The nine load cases are the routed bench's 24 us deck on the macro's own screened pairs; the five
        charged-shutdown cases, which have fixed measurements, are byte-identical to the landed ones; a landed
        render between them is unchanged, and a wrong inventory is still refused."""
        bench = self.bench
        pairs = bench.pairs()
        self.assertEqual((len(pairs.devices), len(pairs.caps), len(pairs.bipolar)), bench.INVENTORY)
        cards = [nets for _, nets in pairs.devices.values()]
        self.assertEqual(sum(nets[:2] == ["xdut.xsh1_cs", "xdut.xsh1_cs"] for nets in cards), 40)
        self.assertEqual(sum(nets[2] == "xdut.xsh1_cs" for nets in cards), 40)
        landed = bench.routed.deck("nominal", "load")
        for uid in sorted(bench.CASES):
            mode, corner = uid.split("-", 1)
            with self.subTest(case=uid):
                deck = bench.deck(uid)
                self.assertEqual(deck, bench.routed.deck(corner, mode, point=bench.point(corner), pairs=pairs))
                routed = bench.routed.deck(corner, mode, point=bench.point(corner))
                self.assertEqual(deck == routed, mode == "shutdown")
                self.assertEqual(bench.routed.deck("nominal", "load"), landed)
        with tempfile.TemporaryDirectory() as temp:
            bench.render(Path(temp) / "fleet")
            request = json.loads((Path(temp) / "fleet/request.json").read_text())
            self.assertEqual(len(request["decks"]), 14)
            for deck in request["decks"]:
                with self.subTest(rendered=deck["id"]):
                    self.assertEqual(sha256((Path(temp) / "fleet" / deck["deck"]).read_bytes()).hexdigest(),
                                     sha256(bench.deck(deck["id"]).encode()).hexdigest())
        with patch.object(bench, "INVENTORY", (267, 151, 10)), self.assertRaisesRegex(ValueError, "inventory"):
            bench.pairs()

    def test_the_hv5_decks_are_the_sizing_deck_with_another_load(self):
        """HV5's 0.1, 0.5 and 1.0 mA points at the five sentinels change the load source and the title, and nothing
        else, so a log cannot be read as another load's."""
        bench = self.bench
        self.assertEqual(sorted(bench.LOAD_CASES),
                         sorted(f"{tag}-{corner}" for tag in ("i0p1", "i0p5", "i1") for corner in bench.SENTINELS))
        self.assertFalse(bench.LOAD_CASES & bench.CASES)
        with tempfile.TemporaryDirectory() as temp:
            for name in ("corners", "loads"):
                bench.render(Path(temp) / name, name)
                request = json.loads((Path(temp) / name / "request.json").read_text())
                # a set is one job on one instance, eight decks at a time
                self.assertLessEqual(len(request["decks"]), request["batch"]["max_units_per_job"])
                self.assertEqual((request["batch"]["max_concurrent_jobs"], request["options"]["max_workers"]), (1, 8))
        self.assertEqual({tag: int(load.removesuffix("u")) for tag, load in bench.HV5_LOADS.items()},
                         {"i0p1": 100, "i0p5": 500, "i1": 1000})
        titles = set()
        for uid in sorted(bench.LOAD_CASES):
            tag, corner = uid.split("-", 1)
            with self.subTest(case=uid):
                load = bench.HV5_LOADS[tag]
                sizing, deck = bench.deck(f"load-{corner}").splitlines(), bench.deck(uid).splitlines()
                self.assertEqual(len(sizing), len(deck))
                changed = [(a, b) for a, b in zip(sizing, deck) if a != b]
                self.assertEqual(changed, [
                    (sizing[0], f"{sizing[0]} | hv5 load {load}A"),
                    (bench.SIZING_SOURCE, f"iload out 0 pwl(0 0 10u 0 10.001u {load} 20u {load} 20.001u 0)")])
                titles.add(deck[0])
        self.assertEqual(len(titles), 15)
        with patch.object(bench, "SIZING_SOURCE", "iload out 0 0"), self.assertRaisesRegex(ValueError, "250 uA source"):
            bench.deck("i1-nominal")

    def test_the_added_corner_hv5_set_is_the_sentinel_load_set_at_the_four_added_corners(self):
        """HV5's 0.1, 0.5 and 1.0 mA points at the four added corners are a set of their own, `added-loads`: twelve
        cases on the decks the nine-corner screen ran, with another load, from the fleet only. It has run nowhere
        and publishes no record until every case binds: it waits on the ratification of spec/0004 D3."""
        bench = self.bench
        sizing = json.loads((self.directory / "measurements.json").read_text())["results"]
        self.assertEqual(bench.ADDED, tuple(bench.routed.ADDED))
        self.assertEqual(tuple(bench.SCREENED), bench.SENTINELS + bench.ADDED)
        self.assertEqual({bench.point(corner).vin for corner in bench.ADDED}, {3.63})
        self.assertEqual(sorted(bench.ADDED_LOAD_CASES),
                         sorted(f"{tag}-{corner}" for tag in bench.HV5_LOADS for corner in bench.ADDED))
        self.assertEqual(len(bench.ADDED_LOAD_CASES), 12)
        self.assertFalse(bench.ADDED_LOAD_CASES & (bench.CASES | bench.LOAD_CASES))
        self.assertEqual(bench.SETS["added-loads"], (bench.ADDED_LOAD_CASES, MACRO / "added-loads"))
        self.assertNotIn("added-loads", bench.LOCAL_SETS)
        self.assertEqual(bench.environment("added-loads"), bench.environment("loads"))
        for uid in sorted(bench.ADDED_LOAD_CASES):
            tag, corner = uid.split("-", 1)
            with self.subTest(case=uid):
                load = bench.HV5_LOADS[tag]
                self.assertEqual(bench.case(uid), ("load", corner, load))
                archived = sizing[f"load-{corner}"]["deck_sha256"]
                self.assertEqual(archived, sha256(bench.deck(f"load-{corner}").encode()).hexdigest())
                screen, deck = bench.deck(f"load-{corner}").splitlines(), bench.deck(uid).splitlines()
                self.assertEqual(len(screen), len(deck))
                self.assertEqual([(a, b) for a, b in zip(screen, deck) if a != b], [
                    (screen[0], f"{screen[0]} | hv5 load {load}A"),
                    (bench.SIZING_SOURCE, f"iload out 0 pwl(0 0 10u 0 10.001u {load} 20u {load} 20.001u 0)")])
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bench.render(root / "fleet", "added-loads")
            request = json.loads((root / "fleet/request.json").read_text())
            self.assertEqual([deck["id"] for deck in request["decks"]], sorted(bench.ADDED_LOAD_CASES))
            self.assertEqual((root / "fleet/decks/charge_pump_hv.spice").read_bytes(), bench.circuit_text())
            for deck in request["decks"]:
                self.assertEqual(sha256((root / "fleet" / deck["deck"]).read_bytes()).hexdigest(),
                                 sha256(bench.deck(deck["id"]).encode()).hexdigest())
            self.assertLessEqual(len(request["decks"]), request["batch"]["max_units_per_job"])
            self.assertEqual((request["batch"]["max_concurrent_jobs"], request["options"]["max_workers"]), (1, 8))
            command = [sys.executable, str(MACRO / "bench.py"), "render", str(root / "cli"), "--set", "added-loads"]
            subprocess.run(command, check=True, capture_output=True)
            self.assertEqual(sorted(path.name for path in (root / "cli/decks").iterdir()),
                             sorted(path.name for path in (root / "fleet/decks").iterdir()))
            self.assertTrue(all((root / "cli/decks" / path.name).read_bytes() == path.read_bytes()
                                for path in (root / "fleet/decks").iterdir()))
            for uid in ("i1-nominal", "load-ff_125c"):
                with self.subTest(refused=uid), self.assertRaisesRegex(ValueError, f"^unknown unit {uid}$"):
                    list(bench.read_run(reported(root / uid, [(uid, "pass")]), bench.ADDED_LOAD_CASES))

    def test_the_added_corner_hv5_set_publishes_only_a_complete_run_and_has_no_record_yet(self):
        """The collector of `added-loads` joins a run and its retry, publishes nothing short of twelve cases and
        refuses two passes of one; with no run on record `check` says so, and the README says the same."""
        bench = self.bench
        uids = sorted(bench.ADDED_LOAD_CASES)
        runs = {"first": uids[:8], "retry": uids[8:], "again": uids[7:]}

        def read_run(run, cases, backend):
            self.assertEqual((cases, backend), (bench.ADDED_LOAD_CASES, "batch"))
            return [(uid, f"{uid} log".encode()) for uid in runs[run]]

        def publish(out, logs, text, verify):
            published.update({out: (logs, text)})

        published = {}
        with (patch.object(bench, "read_run", read_run), patch.object(bench, "score", lambda uid, raw: raw.decode()),
              patch.object(bench.routed, "publish", publish)):
            with self.assertRaisesRegex(ValueError, "^incomplete cases: "):
                bench.collect(["first"], "short", "added-loads")
            with self.assertRaisesRegex(ValueError, f"^{uids[7]}: passed in more than one run$"):
                bench.collect(["first", "again"], "twice", "added-loads")
            self.assertEqual(published, {})
            bench.collect(["first", "retry"], "whole", "added-loads")
        logs, document = published["whole"]
        self.assertEqual(sorted(logs), uids)
        self.assertEqual(json.loads(document)["results"], {uid: f"{uid} log" for uid in uids})
        self.assertFalse((MACRO / "added-loads").exists())
        with self.assertRaisesRegex(ValueError, "^no recorded run in "):
            bench.check(name="added-loads")
        readme = (MACRO / "README.md").read_text()
        self.assertIn("**HV5 at the four added corners.**", readme.split("## What this record does not show")[1])
        self.assertIn("`--set added-loads`", readme.split("## Reuse")[1])

    def test_a_retry_completes_a_run_and_no_case_is_collected_twice(self):
        """The fleet returned nine of the fourteen cases at first, so the collector joins a run and its retries. It
        publishes nothing until every case is in, and refuses two passes of one case instead of choosing one."""
        bench = self.bench
        uids = sorted(bench.CASES)
        runs = {"first": uids[:9], "retry": uids[9:], "again": uids[8:]}

        def read_run(run, cases, backend):
            self.assertEqual((cases, backend), (bench.CASES, "batch"))
            return [(uid, f"{uid} log".encode()) for uid in runs[run]]

        published = {}
        with (patch.object(bench, "read_run", read_run), patch.object(bench, "score", lambda uid, raw: raw.decode()),
              patch.object(bench.routed, "publish", lambda out, logs, text, verify: published.update({out: (logs, text)}))):
            with self.assertRaisesRegex(ValueError, "^incomplete cases: "):
                bench.collect(["first"], "short")
            with self.assertRaisesRegex(ValueError, f"^{uids[8]}: passed in more than one run$"):
                bench.collect(["first", "again"], "twice")
            self.assertEqual(published, {})
            bench.collect(["first", "retry"], "whole")
        logs, text = published["whole"]
        self.assertEqual(sorted(logs), uids)
        self.assertEqual(json.loads(text)["results"], {uid: f"{uid} log" for uid in uids})

    def test_the_collector_reads_its_run_through_the_routed_bench_s_filter(self):
        """A known unit that did not pass is skipped; a unit of another circuit is refused by name however it ran,
        and a local run, or one that is not a deck list, ends the collection, each before any log is read
        (issue #354)."""
        bench = self.bench
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.assertEqual(list(bench.read_run(reported(root / "lost", [("load-nominal", "error")]))), [])
            for n, (run, error, message) in enumerate((
                    (reported(root / "other", [("load-nominal", "error"), (OTHER_CIRCUIT_UNIT, "error")]),
                     ValueError, f"^unknown unit {OTHER_CIRCUIT_UNIT}$"),
                    (reported(root / "local", [("load-nominal", "error")], backend="local"),
                     ValueError, "^a batch fleet report is required$"),
                    (reported(root / "single", [("load-nominal", "error")], mode="single"),
                     SystemExit, "^not a klt sim deck-list report$"))):
                with self.subTest(refused=n), self.assertRaisesRegex(error, message):
                    list(bench.read_run(run))

    def test_only_the_fast_hot_set_takes_a_run_of_the_submitting_host(self):
        """One unit may run locally, so the single fast-hot corner may; its record says it did, and a local run is
        never read as the fleet's nor the fleet's as a local one."""
        bench = self.bench
        self.assertEqual(bench.LOCAL_SETS, {"fast-hot"})
        self.assertEqual(bench.SETS["fast-hot"][0], {"load-ff_125c"})
        self.assertLess(bench.SETS["fast-hot"][0], bench.CASES)
        self.assertEqual(bench.environment("fast-hot"), {"backend": "local", **bench.environment()})
        self.assertNotIn("backend", bench.environment("loads"))
        cases = bench.SETS["fast-hot"][0]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            passed = reported(root / "here", [("load-ff_125c", "pass")], backend="local")
            self.assertEqual([unit["id"] for unit in bench.routed.read_report(passed, cases, "local")], ["load-ff_125c"])
            lost = reported(root / "lost", [("load-ff_125c", "error")], backend="local")
            with self.assertRaisesRegex(ValueError, "^incomplete cases: "):
                bench.collect([lost], root / "out", "fast-hot")
            for run, message in ((reported(root / "fleet", [("load-ff_125c", "pass")]), "^a local report is required$"),
                                 (reported(root / "other", [("load-nominal", "pass")], backend="local"),
                                  "^unknown unit load-nominal$")):
                with self.subTest(refused=message), self.assertRaisesRegex(ValueError, message):
                    bench.collect([run], root / "out", "fast-hot")
            self.assertFalse((root / "out").exists())

    def test_the_nine_corner_screen_replays_and_the_readme_quotes_it(self):
        """HV2, HV3 and the reverse classes at the nine corners, and HV8's discharge at the five sentinels, on the
        earlier stream's extraction; the rows of the bench's README and of the layout's are the archived logs'."""
        bench = self.bench
        with contextlib.redirect_stdout(io.StringIO()):
            bench.check()
        results = json.loads((self.directory / "measurements.json").read_text())["results"]
        readme, layout = (MACRO / "README.md").read_text(), (HV / "README.md").read_text()
        pairs = bench.pairs()
        for corner in bench.SCREENED:
            with self.subTest(load=corner):
                row = results[f"load-{corner}"]
                m = row["measurements"]
                self.assertGreaterEqual(m["hold_min"], 8.0)
                self.assertLessEqual(m["hold_max"], 9.0)
                self.assertLessEqual(m["all_max"], 9.5)
                self.assertEqual((row["reverse_exceedances"], row["reverse_failures"]), (0, []))
                raw = gzip.decompress((self.directory / f"load-{corner}.log.gz").read_bytes()).decode()
                peaks = pairs.extrema(bench.compare.read_measurements(raw, pairs.keys))
                plate = max(peaks[(f"xdut.{node}", "0")][1] for node in ("c1a", "c1b"))
                self.assertLess(plate, 6.0)
                self.assertIn(f"| {m['hold_min']:.5f}–{m['hold_max']:.5f} | {m['settled_min']:.5f}–{m['settled_max']:.5f} "
                              f"| {m['all_max']:.5f} | {plate:.5f} | {peaks[('xdut.v1', '0')][1]:.5f} | 0 | pass |", readme)
                self.assertIn(f"| {m['hold_min']:.5f}–{m['hold_max']:.5f} | {m['settled_min']:.5f}–{m['settled_max']:.5f} "
                              f"| {m['release_peak']:.5f} | {m['all_max']:.5f} | {plate:.5f} "
                              f"| {row['forward_exceedances']} | 0 |", layout)
        for corner in bench.SENTINELS:
            with self.subTest(shutdown=corner):
                row = results[f"shutdown-{corner}"]
                self.assertTrue(row["shutdown_pass"])
                self.assertIn(f"| {row['measurements']['charged_v']:.5f} | {row['discharge_to_0p1_us']:.2f} "
                              f"| {row['measurements']['end_hold_max']:.5f} | pass |", readme)
                self.assertIn(f"| {row['measurements']['charged_v']:.5f} | {row['discharge_to_0p1_us']:.2f} "
                              f"| {row['measurements']['end_hold_max']:.5f} |", layout)

    def test_the_hv5_loads_replay_and_the_readmes_quote_them(self):
        """HV5's 0.1, 0.5 and 1.0 mA points at the five sentinels, on the earlier stream's extraction: no reverse exceedance,
        and the whole holds, settled midpoints and output impedances both READMEs print are the archived logs'."""
        bench = self.bench
        with contextlib.redirect_stdout(io.StringIO()):
            bench.check(name="loads")
        loads = json.loads((MACRO / "loads/measurements.json").read_text())["results"]
        sizing = json.loads((self.directory / "measurements.json").read_text())["results"]
        self.assertEqual({(r["reverse_exceedances"], tuple(r["reverse_failures"])) for r in loads.values()}, {(0, ())})
        self.assertLessEqual(max(r["measurements"]["all_max"] for r in loads.values()), 9.5)
        below = {uid for uid, r in loads.items() if r["measurements"]["hold_min"] < 8.0}
        self.assertEqual(below, {"i0p5-low_line", "i1-low_line", "i1-release"})
        texts = [(MACRO / "README.md").read_text(), (HV / "README.md").read_text()]
        for corner in bench.SENTINELS:
            points = [loads[f"i0p1-{corner}"], sizing[f"load-{corner}"], loads[f"i0p5-{corner}"], loads[f"i1-{corner}"]]
            holds = [(f"{m['hold_min']:.5f}", f"{m['hold_max']:.5f}") for m in (p["measurements"] for p in points)]
            settled = [(m["settled_min"] + m["settled_max"]) / 2 for m in (p["measurements"] for p in points)]
            hold = " | ".join(f"**{low}**–{high}" if float(low) < 8.0 else f"{low}–{high}" for low, high in holds)
            line = " | ".join(f"{v:.3f}" for v in settled)
            for text in texts:
                with self.subTest(corner=corner):
                    self.assertIn(f"| `{corner}` | {hold} |", text)
                    self.assertIn(f"| `{corner}` | {line} | {(settled[0] - settled[3]) / 0.9:.3f} |", text)

    def test_the_fast_hot_corner_holds_the_band_on_the_earlier_stream_s_extraction(self):
        """The condition of the 2026-12-22 ruling: HV2 at `ff`, 125 C, 3.63 V and 250 uA over the whole hold, on the
        earlier stream's extraction, with no reverse exceedance; and the documents quote the archived log."""
        bench = self.bench
        with contextlib.redirect_stdout(io.StringIO()):
            bench.check(name="fast-hot")
        record = json.loads((MACRO / "fast-hot/measurements.json").read_text())
        self.assertEqual(record["gds_sha256"], EARLIER_DIGEST)
        self.assertEqual(record["corners"]["ff_125c"], ["ff", "ff", "ff", "ff", 125, 3.63])
        row = record["results"]["load-ff_125c"]
        hold = row["measurements"]
        self.assertGreaterEqual(hold["hold_min"], 8.0)
        self.assertLessEqual(hold["hold_max"], 9.0)
        self.assertLessEqual(hold["all_max"], 9.5)
        self.assertEqual((row["reverse_exceedances"], row["reverse_failures"]), (0, []))
        pairs = bench.pairs()
        raw = gzip.decompress((MACRO / "fast-hot/load-ff_125c.log.gz").read_bytes()).decode()
        peaks = pairs.extrema(bench.compare.read_measurements(raw, pairs.keys))
        plate = max(peaks[(f"xdut.{node}", "0")][1] for node in ("c1a", "c1b"))
        tap = peaks[("xdut.v1", "0")][1]
        self.assertLess(max(plate, tap), 6.0)
        ruling = " ".join((DESIGN / "topology-selection-hv.md").read_text()
                          .split("### The operator chooses `diode` (2026-12-22)", 1)[1].split())
        for figure in (f"{hold['hold_min']:.5f}–{hold['hold_max']:.5f} V", f"{plate:.5f} V", f"{tap:.5f} V",
                       f"{row['forward_exceedances']} exceedances, the worst {row['worst_forward']['value_v']:.5f} V"):
            self.assertIn(figure, ruling)
        self.assertIn(f"{hold['hold_min']:.5f}–{hold['hold_max']:.5f} V",
                      (ROOT / "spec/0004-hv-stress-screen-corners.md").read_text().replace("\n", " "))


if __name__ == "__main__":
    unittest.main()
