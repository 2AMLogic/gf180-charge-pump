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
from sim.tests.test_hv_screen_corners import OTHER_CIRCUIT_UNIT, fleet_run, report_as, reported

FORMER_MODELS = {"cap_mim_2f0_m4m5_noshield": 151, "nfet_03v3": 48, "nfet_06v0": 48, "nfet_10v0_asym": 8,
                 "pfet_03v3": 91, "pfet_06v0": 8, "pfet_10v0_asym": 64, "pnp_05p00x05p00": 10,
                 "ppolyf_u_1k": 8, "ppolyf_u_1k_6p0": 19}
REPAIR_MODELS = {**FORMER_MODELS, "cap_mim_2f0_m4m5_noshield": 149, "nfet_03v3": 72, "nfet_06v0": 88,
                 "pfet_03v3": 115, "pfet_06v0": 16}
EARLIER = HV / "probes/north-vout"
EARLIER_DIGEST = "9d74d6aeea82f53370cc8d9a6424ed6f8cedec31234d56c6269a5360c1fbd3ae"
WEST = HV / "probes/bypass8-west-vout"
WEST_DIGEST = "f80a1a6afe1ef7aade727f9c6a3eab79654a336ee2fb80c1beb32aeb3c04f3ad"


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
    """The eight-unit shunt repair on the archived north- and west-port streams."""

    @classmethod
    def setUpClass(cls):
        cls.digest = sha256((WEST / "charge_pump_hv.gds").read_bytes()).hexdigest()
        cls.record = json.loads((WEST / "record.json").read_text())
        cls.circuit = gzip.decompress((HV / "capacitance.spice.gz").read_bytes())

    def test_the_earlier_stream_is_frozen_and_differs_in_port_metal_alone(self):
        """The nine-corner, load-line, fast-hot, precheck, packing and paired-deck records were measured on
        probes/north-vout, the stream before issue #374 moved vout to the west edge. The eight-unit west-port
        stream has the same netlist, devices and wells. Only the port metal in the north pad row and west tap moved."""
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
        new.read(str(WEST / "charge_pump_hv.gds"))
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

    def test_packing_replay_uses_the_recorded_north_port_input(self):
        readme = (HV / "README.md").read_text()
        for flag, filename in (("--stream", "charge_pump_hv.gds"), ("--record", "record.json")):
            self.assertIn(f"{flag} {(EARLIER / filename).relative_to(ROOT)}", readme)
        results = json.loads((HV / "packing.json").read_text())["results"]
        self.assertEqual({row["mode"]: row["source_sha256"] for row in results if row["device_count"] == 513},
                         dict.fromkeys(("abut", "spaced", "guarded"), EARLIER_DIGEST))

    def test_the_landed_design_is_the_patch_on_the_former_one_and_the_measured_netlist(self):
        """The historical patch reproduces the eight-unit generator, well boxes, placement and measured netlist."""
        with tempfile.TemporaryDirectory() as temp:
            tree = patch_former_design(temp, MACRO / "repair.patch")
            for patched, archived in (
                ("layout/hv/erc/supply-spec.json", WEST / "erc/supply-spec.json"),
                ("layout/hv/precheck/charge_pump_hv_quarter.compose.json",
                 HV / "precheck/charge_pump_hv_quarter.compose.json"),
            ):
                self.assertEqual((tree / patched).read_bytes(), archived.read_bytes(), patched)
            self.assertEqual(parsed((tree / "design/generate_netlist.py").read_text()),
                             parsed((WEST / "design/generate_netlist.py").read_text()), "design/generate_netlist.py")
            self.assertEqual(hv_netlist_of(tree).read_bytes(), (REPAIR / "repair.spice").read_bytes())
        self.assertEqual((WEST / "design/charge_pump_hv.spice").read_bytes(), (REPAIR / "repair.spice").read_bytes())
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
        self.assertEqual(record["gds_sha256"], WEST_DIGEST)
        self.assertEqual(self.digest, WEST_DIGEST)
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
        verification = json.loads((WEST / "verification.json").read_text())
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
        result = json.loads((WEST / "electrical.json").read_text())
        deck = (WEST / "extracted.spice").read_bytes()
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
        report = json.loads((WEST / "erc/report.json").read_text())
        former = json.loads((FORMER / "erc/report.json").read_text())
        self.assertEqual(report["provenance"]["input"]["content_hash"], "sha256:" + self.digest)
        self.assertEqual(report["provenance"]["spec"]["content_hash"],
                         "sha256:" + sha256((WEST / "erc/supply-spec.json").read_bytes()).hexdigest())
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
                         (FORMER / "erc/supply-spec.json", WEST / "erc/supply-spec.json"))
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
        """One unit may run locally, so the single fast-hot corner may (and, later, the two single-unit sets of
        issue #367); its record says it did, and a local run is never read as the fleet's nor the fleet's as a
        local one."""
        bench = self.bench
        self.assertEqual(bench.LOCAL_SETS - {"nominal-light", "long-hold"}, {"fast-hot"})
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

    def test_a_staged_record_the_replay_refuses_is_not_published(self):
        """The collector verifies the record it stages, not the one it holds: the fast-hot corner, laid out as the
        submitting host's run, publishes the committed record to the byte, and malformed JSON, or another engine, at
        the staged `measurements.json` ends the collection before the rename (issue #405)."""
        bench = self.bench
        uid, home = "load-ff_125c", MACRO / "fast-hot"
        publish = bench.routed.publish

        def malformed(output, logs, document, verify=None):
            publish(output, logs, "{ not json", verify)

        def other_engine(output, logs, document, verify=None):
            publish(output, logs, json.dumps({**json.loads(document), "engine": "ngspice 46"}, indent=2) + "\n", verify)

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            run = fleet_run(root / "here", [uid], bench.circuit_text(), bench.deck,
                            lambda case: gzip.decompress((home / f"{case}.log.gz").read_bytes()))
            with report_as(run, backend="local"), contextlib.redirect_stdout(io.StringIO()):
                bench.collect([run], root / "rebuilt", "fast-hot")
            self.assertEqual((root / "rebuilt/measurements.json").read_bytes(),
                             (home / "measurements.json").read_bytes())
            refusals = ((malformed, json.JSONDecodeError, ""),
                        (other_engine, ValueError, "recorded inputs or case list differ"))
            for n, (altered, error, message) in enumerate(refusals):
                output = root / f"refused-{n}"
                with self.subTest(altered=altered.__name__):
                    with report_as(run, backend="local"), patch.object(bench.routed, "publish", altered), \
                            contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(error, message):
                        bench.collect([run], output, "fast-hot")
                    self.assertFalse(output.exists(), "a refused collection published its directory")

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


class LightLoad(unittest.TestCase):
    """The light load of issue #367: 10 uA and no external load at the nine corners, the shunt currents over 0-10 uA
    on a metered circuit, and a longer settled run read window by window, on the earlier stream's extraction."""

    @classmethod
    def setUpClass(cls):
        cls.bench = bench()

    def test_the_light_decks_are_the_sizing_deck_with_another_load(self):
        """10 uA and no external load at the nine corners change the load source and the title of the screen's own
        decks, and nothing else, so a log cannot be read as another load's; the set is three jobs of six."""
        bench = self.bench
        self.assertEqual(sorted(bench.LIGHT_CASES),
                         sorted(f"{tag}-{corner}" for tag in ("i0", "i10u") for corner in bench.SCREENED))
        self.assertFalse(bench.LIGHT_CASES & (bench.CASES | bench.LOAD_CASES | bench.ADDED_LOAD_CASES))
        self.assertEqual(bench.SETS["light"], (bench.LIGHT_CASES, MACRO / "light"))
        self.assertNotIn("light", bench.LOCAL_SETS)
        self.assertEqual(bench.SETS["nominal-light"], ({"i10u-nominal", "i0-nominal"}, MACRO / "nominal-light"))
        self.assertEqual(bench.environment("nominal-light"), {"backend": "local", **bench.environment("light")})
        screen = json.loads((MACRO / "corners/measurements.json").read_text())["results"]
        for uid in sorted(bench.LIGHT_CASES):
            tag, corner = uid.split("-", 1)
            load = bench.LIGHT_LOADS[tag]
            with self.subTest(case=uid):
                self.assertEqual(bench.case(uid), ("load", corner, load))
                self.assertEqual(screen[f"load-{corner}"]["deck_sha256"],
                                 sha256(bench.deck(f"load-{corner}").encode()).hexdigest())
                plain, deck = bench.deck(f"load-{corner}").splitlines(), bench.deck(uid).splitlines()
                self.assertEqual(len(plain), len(deck))
                self.assertEqual([(a, b) for a, b in zip(plain, deck) if a != b], [
                    (plain[0], f"{plain[0]} | light load {load}A"),
                    (bench.SIZING_SOURCE, f"iload out 0 pwl(0 0 10u 0 10.001u {load} 20u {load} 20.001u 0)")])
        self.assertEqual({tag: int(load.removesuffix("u")) for tag, load in bench.LIGHT_LOADS.items()},
                         {"i0": 0, "i10u": 10})
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bench.render(root / "fleet", "light")
            request = json.loads((root / "fleet/request.json").read_text())
            self.assertEqual([deck["id"] for deck in request["decks"]], sorted(bench.LIGHT_CASES))
            self.assertEqual((root / "fleet/decks/charge_pump_hv.spice").read_bytes(), bench.circuit_text())
            for deck in request["decks"]:
                self.assertEqual(sha256((root / "fleet" / deck["deck"]).read_bytes()).hexdigest(),
                                 sha256(bench.deck(deck["id"]).encode()).hexdigest())
            self.assertEqual((request["batch"]["max_units_per_job"], request["batch"]["max_concurrent_jobs"],
                              request["options"]["max_workers"]), (6, 3, 6))
            for name, limit, jobs, workers, circuit in (("shunt", 5, 2, 5, bench.metered_text()),
                                                        ("long-hold", 15, 1, 8, bench.metered_text())):
                bench.render(root / name, name)
                request = json.loads((root / name / "request.json").read_text())
                self.assertEqual((root / name / "decks/charge_pump_hv.spice").read_bytes(), circuit, name)
                self.assertEqual((request["batch"]["max_units_per_job"], request["batch"]["max_concurrent_jobs"],
                                  request["options"]["max_workers"]), (limit, jobs, workers), name)

    def test_the_metered_circuit_moves_each_shunt_s_return_onto_a_zero_volt_source(self):
        """The output shunt's four fingers return through `xsh2_cs` and the stage-1 shunt's forty clamp fingers
        through forty diode fingers, which the meter moves onto `xsh1_ret`: 44 cards change, two sources join
        before the subcircuit's end, and the inventory is the routed circuit's."""
        bench = self.bench
        plain, metered = bench.circuit_text().decode().splitlines(), bench.metered_text().decode().splitlines()
        self.assertEqual(metered[-3:], ["VSH2 xsh2_cs vss 0", "VSH1 xsh1_ret vss 0", plain[-1]])
        body, metered = plain[:-1], metered[:-3]
        self.assertEqual(len(metered), len(body))
        changed = [(a, b) for a, b in zip(body, metered) if a != b]
        self.assertEqual(sum("nfet_10v0_asym" in a for a, _ in changed), 4)
        self.assertEqual(sum("nfet_06v0" in a for a, _ in changed), 40)
        for model, node in (("nfet_10v0_asym", "xsh2_cs"), ("nfet_06v0", "xsh1_ret")):
            rows = [(a, b) for a, b in changed if model in a]
            self.assertEqual(len(rows), 4 if node == "xsh2_cs" else 40)
            self.assertTrue(all(a.split()[1:4] == ["xsh2_cas", "xsh2_gate", "vss"] for a, _ in rows) if node == "xsh2_cs"
                            else all(a.split()[1:4] == ["xsh1_cs", "xsh1_cs", "vss"] for a, _ in rows))
            self.assertTrue(all(a.replace(" vss vss ", f" {node} vss ") == b for a, b in rows), node)
        screened = bench.metered_pairs()
        self.assertEqual((len(screened.devices), len(screened.caps), len(screened.bipolar)), bench.INVENTORY)
        added = set(screened.pairs) - set(bench.pairs().pairs)
        self.assertEqual(len(added), 5)
        self.assertTrue(all({"xdut.xsh2_cs", "xdut.xsh1_ret"} & set(pair) for pair in added), added)
        self.assertEqual((bench.metered("s10u-nominal"), bench.metered("long-low_line"), bench.metered("i10u-nominal")),
                         (True, True, False))

    def test_the_shunt_sweep_decks_save_and_measure_the_two_returns(self):
        """The shunt sweep is the light deck of the same load on the metered circuit, which screens that circuit's
        own pairs: the two return nodes and the meters' currents join its save line, its seven measurements follow
        the transient, and its pairs are the metered circuit's 214, numbered as that circuit numbers them and not
        as the unmetered one does, at the corner with the lowest hold and at the typical one."""
        bench = self.bench
        self.assertEqual(sorted(bench.SHUNT_CASES), sorted(
            f"{tag}-{corner}" for tag in ("s0", "s2p5u", "s5u", "s7p5u", "s10u") for corner in ("low_line", "nominal")))
        self.assertEqual((bench.SHUNT_CORNERS, bench.LONG_CORNERS, bench.LONG_LOAD),
                         (("low_line", "nominal"), ("low_line", "nominal"), "10u"))
        self.assertEqual(bench.SETS["shunt"], (bench.SHUNT_CASES, MACRO / "shunt"))
        self.assertNotIn("shunt", bench.LOCAL_SETS)
        metered, plain = bench.metered_pairs(), bench.pairs()
        self.assertEqual((len(plain.pairs), len(metered.pairs)), (209, 214))
        # the two circuits number their pairs apart from `pair183`, the stage-1 shunt fingers' source
        split = next(i for i, (a, b) in enumerate(zip(plain.lines, metered.lines)) if a != b)
        self.assertEqual((plain.lines[split - 1], "xsh1_ret" in metered.lines[split]), ("print pair182_max", True))
        returns = {"v(xdut.xsh1_ret)", "v(xdut.xsh2_cs)"}
        for tag, light in (("s0", "i0"), ("s10u", "i10u")):
            for corner in bench.SHUNT_CORNERS:
                with self.subTest(case=f"{tag}-{corner}"):
                    load = bench.SHUNT_LOADS[tag]
                    self.assertEqual(bench.case(f"{tag}-{corner}"), ("load", corner, load))
                    base, deck = bench.deck(f"{light}-{corner}").splitlines(), bench.deck(f"{tag}-{corner}").splitlines()
                    save = next(line for line in deck if line.startswith("save "))
                    currents = " ".join(bench.CURRENTS.values())
                    self.assertTrue(save.endswith(" " + currents))
                    stripped = [line[:-len(" " + currents)] if line.startswith("save ") else line
                                for line in deck if not line.startswith(("meas tran shunt", "meas tran input_a"))]
                    self.assertEqual(len(deck) - len(stripped), 7)
                    self.assertEqual([line for line in deck if line.startswith(("meas tran shunt", "meas tran input_a"))],
                                     bench.shunt_measures())
                    self.assertEqual((deck[0], base[0]), (base[0].replace("light load", "shunt sweep"), base[0]))
                    base_save = next(line for line in base if line.startswith("save "))
                    self.assertEqual(save.split()[1:-len(bench.CURRENTS)],
                                     sorted(set(base_save.split()[1:]) | returns))
                    # the stimulus, the output's six measurements and the tail are the light deck's own
                    block, base_block = stripped.index(metered.lines[0]), base.index(plain.lines[0])
                    stripped[stripped.index(next(line for line in stripped if line.startswith("save ")))] = base_save
                    self.assertEqual(stripped[1:block], base[1:base_block])
                    self.assertEqual(stripped[block + len(metered.lines):], base[base_block + len(plain.lines):])
                    self.assertEqual(stripped[block:block + len(metered.lines)], metered.lines)
                    self.assertNotEqual(stripped[block:block + len(metered.lines)], plain.lines)
        self.assertEqual(bench.shunt_measures()[:2], [
            "meas tran shunt1_avg AVG i(v.xdut.vsh1) from=18u to=20u", "meas tran shunt1_min MIN i(v.xdut.vsh1) from=10u to=20u"])
        for text in ("v(1)\ntran 1 2", "save v(1)\nsave v(2)\ntran 1 2", "save v(1)\ntran 1 2\ntran 3 4"):
            with self.subTest(deck=text), self.assertRaisesRegex(ValueError, "one save line and one tran line"):
                bench.meter(text, [])

    def test_every_deck_of_the_light_sets_prints_every_measurement_its_reader_requires(self):
        """Each deck of the four light-load sets prints every measurement `score` reads from its log: the shunt
        sweep's first fleet run screened the unmetered circuit's 209 pairs under the metered circuit's numbering,
        so no log of it could bind, and the deck and its reader had never been held to each other."""
        bench = self.bench
        output = {"hold_min", "hold_max", "settled_min", "settled_max", "release_peak", "all_max"}
        required = {"long": {"end_time", "all_max", *bench.long_keys(), *bench.metered_pairs().keys},
                    "shunt": {"end_time", *output, *bench.metered_pairs().keys, *bench.SHUNT_KEYS},
                    "light": {"end_time", *output, *bench.pairs().keys}}
        for name in ("light", "shunt", "long-hold", "nominal-light"):
            for uid in sorted(bench.SETS[name][0]):
                with self.subTest(case=uid):
                    lines = bench.deck(uid).splitlines()
                    printed = ({line.split()[2] for line in lines if line.startswith("meas tran ")}
                               | {line.split()[1] for line in lines if line.startswith("print ")})
                    kind = "long" if uid.startswith("long-") else "shunt" if uid.split("-", 1)[0] in bench.SHUNT_LOADS else "light"
                    self.assertTrue(required[kind] <= printed, sorted(required[kind] - printed))

    def test_the_long_hold_is_the_load_deck_s_start_up_with_the_load_held_on(self):
        """The long hold keeps the routed load deck's start-up and holds 10 uA from 10 us to 40 us without a
        release, on the metered circuit, reading five 6 us windows and every screened pair over the whole run."""
        bench = self.bench
        self.assertEqual(bench.SETS["long-hold"], ({"long-low_line", "long-nominal"}, MACRO / "long-hold"))
        self.assertEqual(bench.case("long-low_line"), ("long", "low_line", None))
        self.assertEqual(bench.LONG_WINDOWS, tuple((10e-6 + 6e-6 * i, 16e-6 + 6e-6 * i) for i in range(5)))
        deck = bench.deck("long-low_line").splitlines()
        base = bench.deck("s10u-low_line").splitlines()
        self.assertEqual(deck[0], bench.deck("load-low_line").splitlines()[0].replace("* HV variant: load", "* HV variant: long"))
        self.assertEqual(deck[1:13], [line for line in base[1:13]])
        self.assertIn("iload out 0 pwl(0 0 10u 0 10.001u 10u)", deck)
        self.assertIn("tran 0.2n 40u 0 0.2n", deck)
        self.assertIn("meas tran all_max MAX v(out) from=0 to=40u", deck)
        self.assertNotIn("release_peak", deck)
        self.assertEqual(sum(line.startswith("meas tran w") for line in deck), 5 * len(bench.LONG_READINGS))
        self.assertEqual(deck[deck.index("tran 0.2n 40u 0 0.2n") + 2:][:4], [
            "meas tran w0_min MIN v(out) from=10u to=16u", "meas tran w0_max MAX v(out) from=10u to=16u",
            "meas tran w0_avg AVG v(out) from=10u to=16u", "meas tran w0_input_a AVG i(vinput) from=10u to=16u"])
        save = next(line for line in deck if line.startswith("save "))
        screened = bench.metered_pairs()
        self.assertEqual(set(save.split()[1:]), {f"v({n})" for p in screened.pairs for n in p if n != "0"}
                         | {f"v({n})" for n in bench.LONG_NODES.values()} | set(bench.CURRENTS.values()))
        self.assertEqual(deck[deck.index("print pair213_max") + 1:],
                         ["let end_time=vecmax(time)", "print end_time", "quit", ".endc", ".end"])
        self.assertEqual([line for line in bench.deck("long-nominal").splitlines() if "pwl(" in line], [
            "ven en 0 pwl(0 0 100n 0 102n 3.3)", "iload out 0 pwl(0 0 10u 0 10.001u 10u)"])
        self.assertEqual((len(bench.pairs().pairs), len(screened.pairs)), (209, 214))

    def test_the_readers_state_the_input_current_as_vin_delivers_it_and_refuse_a_short_run(self):
        """The shunt sweep's currents are read as sunk to ground and its input current as VIN delivers it; the long
        hold's windows carry the same convention, and a transient that stopped short is refused."""
        bench = self.bench
        log = "".join(f"{key} = -1e-3\n" for key in bench.SHUNT_KEYS)
        currents = bench.read_shunt(log)
        self.assertEqual(list(currents), list(bench.SHUNT_KEYS))
        self.assertEqual({key: -1e-3 if key != "input_a" else 1e-3 for key in currents}, currents)
        pairs = bench.metered_pairs()
        windows = "".join(f"w{i}_{key} = -1e-3\n" for i in range(5) for key in bench.LONG_READINGS)
        row = bench.read_long("end_time = 4.0000000000e-05\nall_max = 9\n" + windows
                              + "".join(f"{key} = 0.5\n" for key in pairs.keys))
        self.assertEqual(row["measurements"]["all_max"], 9)
        self.assertEqual([(w["from_s"], w["to_s"]) for w in row["measurements"]["windows"]], list(bench.LONG_WINDOWS))
        self.assertEqual({**{key: 1e-3 if key == "input_a" else -1e-3 for key in row["measurements"]["windows"][2]},
                          "from_s": 2.2e-05, "to_s": 2.8e-05}, row["measurements"]["windows"][2])
        self.assertEqual(set(row), {"measurements", "forward_exceedances", "reverse_exceedances", "reverse_failures",
                                    "worst_forward"})
        self.assertEqual((row["reverse_exceedances"], row["reverse_failures"]), (0, []))
        self.assertEqual((row["worst_forward"]["value_v"], row["worst_forward"]["bound_v"]), (0.5, 0.3))
        for end in ("end_time = 2.4000000000e-05\n", ""):
            with self.subTest(end=end), self.assertRaisesRegex(ValueError, "incomplete transient|Missing or non-finite"):
                bench.read_long(end + "all_max = 9\n" + windows + "".join(f"{key} = 0.5\n" for key in pairs.keys))

    def test_the_slowest_time_constants_the_cards_determine_belong_to_the_split_capacitor_midpoints(self):
        """Four nodes carry MIM units and are read by no device: the midpoints of the split capacitors, each between
        two 2.2 MOhm resistors. The output reservoir's is the slowest at 128.6 us, and its neighbours follow."""
        bench = self.bench
        rows = bench.slowest_rc()
        self.assertEqual([node for _, node in rows], ["com", "c3am", "c3bm", "v2m"])
        unit = 1.99e-3 * 1.6e-9 + 2.383e-10 * 160e-6
        # the routed capacitance adds a few percent to each midpoint's MIM units
        for (tau, _), units in zip(rows, (36, 16, 16, 8)):
            self.assertAlmostEqual(tau / (1.1e6 * units * unit), 1, delta=0.02)
        self.assertAlmostEqual(rows[1][0], rows[2][0], delta=0.5e-6)

    def test_the_new_sets_publish_only_a_complete_run(self):
        """The collectors of the three sets join a run and its retry, publish nothing short of every case, and
        refuse two passes of one; the metered sets' records name their circuit beside the routed one."""
        bench = self.bench
        for name in ("light", "shunt", "long-hold", "nominal-light"):
            uids = sorted(bench.SETS[name][0])
            half = len(uids) // 2
            runs = {"first": uids[:half], "retry": uids[half:], "again": uids[:1]}
            with self.subTest(set=name):
                def read_run(run, cases, backend, cases_of=bench.SETS[name][0], runs=runs,
                             origin="local" if name in bench.LOCAL_SETS else "batch"):
                    self.assertEqual((cases, backend), (cases_of, origin))
                    return [(uid, f"{uid} log".encode()) for uid in runs[run]]

                published = {}

                def publish(out, logs, text, verify, published=published):
                    published.update({out: (logs, text)})

                with (patch.object(bench, "read_run", read_run), patch.object(bench, "score", lambda uid, raw: raw.decode()),
                      patch.object(bench.routed, "publish", publish)):
                    with self.assertRaisesRegex(ValueError, "^incomplete cases: "):
                        bench.collect(["first"], "short", name)
                    if len(uids) > 1:
                        with self.assertRaisesRegex(ValueError, f"^{uids[0]}: passed in more than one run$"):
                            bench.collect(["first", "again"], "twice", name)
                    self.assertEqual(published, {})
                    bench.collect(["first", "retry"], "whole", name)
                logs, document = published.pop("whole")
                self.assertEqual(sorted(logs), uids)
                document = json.loads(document)
                self.assertEqual(document["results"], {uid: f"{uid} log" for uid in uids})
                self.assertEqual((document["gds_sha256"], document["device_and_capacitance_netlist_sha256"]),
                                 (EARLIER_DIGEST, sha256(bench.circuit_text()).hexdigest()))
                self.assertEqual("metered_device_and_capacitance_netlist_sha256" in document, name in ("shunt", "long-hold"))
                self.assertEqual(bench.environment(name).get("loads"),
                                 {"i10u": "10u", "i0": "0"} if name in ("light", "nominal-light")
                                 else bench.SHUNT_LOADS if name == "shunt" else None)
                self.assertEqual(document.get("backend"), "local" if name in bench.LOCAL_SETS else None)
                with tempfile.TemporaryDirectory() as temp, self.assertRaisesRegex(
                        ValueError, "^recorded inputs or case list differ"):
                    (Path(temp) / "measurements.json").write_text(json.dumps({**document, "results": {}}))
                    bench.check(Path(temp), name=name)
        self.assertEqual(bench.input_hashes("shunt")["metered_device_and_capacitance_netlist_sha256"],
                         sha256(bench.metered_text()).hexdigest())
        self.assertNotIn("metered_device_and_capacitance_netlist_sha256", bench.input_hashes())
        self.assertEqual(bench.environment("long-hold")["long_hold"],
                         {"corners": ["low_line", "nominal"], "load": "10u", "stop_s": 40e-6, "window_s": 6e-6})


    def test_the_nominal_pair_and_the_long_hold_replay_and_the_readmes_quote_them(self):
        """The two single-unit sets of the submitting host replay from their archived logs; the nominal pair clears
        the band with no reverse exceedance and is tabulated beside the schematic estimates it is stated against;
        the long hold's windows repeat after the first drift, and both READMEs quote the archived figures."""
        bench = self.bench
        with contextlib.redirect_stdout(io.StringIO()):
            for name in ("nominal-light", "long-hold"):
                bench.check(name=name)
        readme, layout = (MACRO / "README.md").read_text(), (HV / "README.md").read_text()
        electrical = json.loads((WEST / "electrical.json").read_text())
        self.assertEqual(electrical["gds_sha256"], WEST_DIGEST)
        estimates = {case["load_a"]: case for case in electrical["cases"]}
        record = json.loads((MACRO / "nominal-light/measurements.json").read_text())
        self.assertEqual((record["backend"], sorted(record["results"])), ("local", ["i0-nominal", "i10u-nominal"]))
        self.assertEqual(record["loads"], {"i10u": "10u", "i0": "0"})
        figures = {}
        for tag, amps in (("i10u", 1e-5), ("i0", 0.0)):
            row = record["results"][f"{tag}-nominal"]
            m = row["measurements"]
            self.assertGreater(m["hold_min"], 8.0)
            self.assertLess(m["hold_max"], 9.0)
            self.assertLess(m["all_max"], 9.5)
            self.assertEqual((row["reverse_exceedances"], row["reverse_failures"]), (0, []))
            self.assertGreater(row["worst_forward"]["value_v"], 0.3)
            figures[tag] = (f"{m['hold_min']:.5f}–{m['hold_max']:.5f} V", f"{m['settled_min']:.5f}–{m['settled_max']:.5f} V",
                            f"{1e3 * (m['settled_max'] - m['settled_min']):.2f} mV", f"{m['release_peak']:.5f} V",
                            f"{m['all_max']:.5f} V")
            self.assertIn(f"| {int(amps * 1e6)} µA | routed, this record | " + " | ".join(figures[tag]) + " | 0 | ", readme)
        light, sizing = record["results"]["i10u-nominal"]["measurements"], estimates[1e-5]
        self.assertEqual(sizing["hold_v"][0], 8.49157)
        low = 1e3 * (light["hold_min"] - sizing["hold_v"][0])
        high = 1e3 * (light["hold_max"] - sizing["hold_v"][1])
        self.assertIn(f"**{figures['i10u'][0]} at 10 µA**", layout)
        self.assertIn(f"the minimum agrees to {low:.2f} mV and the maximum is {-high:.2f} mV lower", readme)
        self.assertIn(f"the minimum agrees to {low:.2f} mV and the maximum is {-high:.2f} mV lower", layout)
        self.assertLess(abs(low), 0.5)
        self.assertLess(high, -10)
        for text in (readme, layout):
            self.assertIn("--set nominal-light", text)
            self.assertIn("--set long-hold", text)
        hold = json.loads((MACRO / "long-hold/measurements.json").read_text())
        self.assertEqual((hold["backend"], sorted(hold["results"])), ("local", ["long-low_line", "long-nominal"]))
        self.assertEqual(hold["metered_device_and_capacitance_netlist_sha256"], sha256(bench.metered_text()).hexdigest())
        self.assertEqual(hold["long_hold"], {"corners": ["low_line", "nominal"], "load": "10u", "stop_s": 4e-05, "window_s": 6e-06})
        for uid, row in hold["results"].items():
            with self.subTest(case=uid):
                windows = row["measurements"]["windows"]
                self.assertEqual(len(windows), 5)
                self.assertLess(windows[-1]["avg_v"] - windows[1]["avg_v"], 1e-5)
                self.assertGreater(windows[-1]["avg_v"] - windows[1]["avg_v"], -1e-5)
                self.assertEqual((row["reverse_exceedances"], row["reverse_failures"]), (0, []))
                self.assertGreater(windows[0]["input_a"], 0)
                if uid == "long-low_line":
                    self.assertLess(max(w["shunt1_a"] for w in windows), 1e-7)
                    self.assertLess(max(w["shunt2_a"] for w in windows), 1e-7)
                else:
                    self.assertGreater(min(w["shunt2_a"] for w in windows), 1e-4)
                self.assertIn(f"| `{uid.split('-', 1)[1]}` | {row['measurements']['all_max']:.5f} V | 0 | "
                              f"{row['forward_exceedances']}, {row['worst_forward']['value_v']:.5f} V on "
                              f"`{row['worst_forward']['instance']}` |", readme)
                for n, w in enumerate(windows):
                    drift = "" if n == 0 else f"{1e6 * (w['avg_v'] - windows[n - 1]['avg_v']):+.1f}".replace("-", "−")
                    self.assertIn(f"| `{uid.split('-', 1)[1]}` | {w['from_s'] * 1e6:g}–{w['to_s'] * 1e6:g} | "
                                  f"{w['min_v']:.5f}–{w['max_v']:.5f} | {w['avg_v']:.7f} | {drift} | {w['ref_v']:.6f} | "
                                  f"{w['vr_v']:.6f} | {w['v1_v']:.6f} | {w['v2_v']:.6f} | {1e6 * w['shunt1_a']:.3f} | "
                                  f"{1e6 * w['shunt2_a']:.3f} | {1e3 * w['input_a']:.4f} |", readme)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            bench.report(name="long-hold")
            bench.report(name="nominal-light")
        self.assertEqual((out.getvalue().count("| `low_line` | 10–16 |"), out.getvalue().count("| `nominal` | 10–16 |"),
                          out.getvalue().count("10 µA external load")), (1, 1, 1))

    def test_the_shunt_sweep_replays_and_the_readmes_quote_it(self):
        """The shunt sweep of issue #367 replays from its archived fleet logs: no reverse exceedance and the forward
        miss in every case, both shunt currents decrease at `nominal` and neither conducts at `low_line`,
        the meters do not move `nominal`'s output beside the submitting host's unmetered rows, and both READMEs print
        the archived figures and name each shunt."""
        bench = self.bench
        readme, layout = (MACRO / "README.md").read_text(), (HV / "README.md").read_text()
        with contextlib.redirect_stdout(io.StringIO()):
            bench.check(name="shunt")
            bench.report(name="shunt")
        shunt = json.loads((MACRO / "shunt/measurements.json").read_text())
        self.assertEqual((shunt["loads"], sorted(shunt["results"])), (bench.SHUNT_LOADS, sorted(bench.SHUNT_CASES)))
        self.assertEqual(shunt["metered_device_and_capacitance_netlist_sha256"], sha256(bench.metered_text()).hexdigest())
        self.assertNotIn("backend", shunt)
        local = json.loads((MACRO / "nominal-light/measurements.json").read_text())["results"]
        currents = shunt["results"]
        self.assertEqual({(r["reverse_exceedances"], tuple(r["reverse_failures"]), r["forward_exceedances"]) for r in currents.values()},
                         {(0, (), 113)})
        for corner in bench.SHUNT_CORNERS:
            for tag, load in bench.SHUNT_LOADS.items():
                row = currents[f"{tag}-{corner}"]
                m, c = row["measurements"], row["currents"]
                self.assertEqual(sorted(c), sorted(bench.SHUNT_KEYS))
                self.assertGreater(row["worst_forward"]["value_v"], 0.3)
                self.assertIn(f"| `{corner}` | {float(load.rstrip('u')):g} | {m['settled_min']:.5f}–{m['settled_max']:.5f} | "
                              f"{1e6 * c['shunt1_avg']:.3f} | {1e6 * c['shunt2_avg']:.3f} | {1e3 * c['input_a']:.4f} |", readme)
        # the meters do not move the output: the sweep's 0 and 10 uA decks at `nominal` settle where the
        # submitting host's unmetered rows of the same loads do
        for tag, light_tag in (("s0", "i0"), ("s10u", "i10u")):
            self.assertLess(max(abs(currents[f"{tag}-nominal"]["measurements"][key] - local[f"{light_tag}-nominal"]["measurements"][key])
                                for key in ("hold_min", "hold_max", "settled_min", "settled_max")), 5e-4)
        at = {corner: {key: [currents[f"{tag}-{corner}"]["currents"][key] for tag in bench.SHUNT_LOADS]
                       for key in ("shunt1_avg", "shunt2_avg")} for corner in bench.SHUNT_CORNERS}
        self.assertLess(max(max(v) for v in at["low_line"].values()), 1e-6)
        self.assertGreater(min(at["nominal"]["shunt1_avg"]), 1e-3)
        self.assertGreater(min(at["nominal"]["shunt2_avg"]), 1e-4)
        self.assertEqual([sorted(at["nominal"][key], reverse=True) for key in ("shunt1_avg", "shunt2_avg")],
                         [at["nominal"][key] for key in ("shunt1_avg", "shunt2_avg")])
        unloaded = currents["s0-nominal"]
        loaded = currents["s10u-nominal"]
        drops = {key: round(1e6 * (unloaded["measurements"][key] - loaded["measurements"][key]))
                 for key in ("settled_min", "settled_max")}
        section = layout.split("### The light load")[1]
        for text in (readme, section):
            self.assertIn(f"settled VOUT minimum by {drops['settled_min']} µV and the maximum by "
                          f"{drops['settled_max']} µV over 18–20 µs", text)
            for key, branch in (("shunt2_avg", "output shunt (`shunt2`) at `vout`"),
                                ("shunt1_avg", "stage-1 shunt (`shunt1`) at `v1`")):
                decrease = unloaded["currents"][key] - loaded["currents"][key]
                self.assertIn(f"{branch} draws {1e6 * decrease:.3f} µA less", text)
            self.assertIn("VIN supply current stays near 22.016 mA", text)
        self.assertIn("Neither shunt conducts at `low_line`", readme)
        self.assertIn("the output shunt is `shunt2`, the four fingers returning through `xsh2_cs`", readme)
        self.assertIn("the stage-1 shunt is `shunt1`, the forty clamp fingers returning through `xsh1_ret`", readme)
        self.assertIn("Neither shunt conducts at `low_line`", section)
        self.assertIn("--set shunt", section)
        for text, unrun in ((readme, ("`--set light` and `--set shunt` have run nowhere", "### Not run: the nine corners",
                                      "so the nine-corner set and the sweep have not run")),
                            (layout, ("wait on the batch fleet, which refused every launch on 2026-12-24",))):
            for phrase in unrun:
                self.assertNotIn(phrase, text)

    def test_the_light_set_replays_and_the_readmes_quote_it(self):
        """The nine-corner light set of issue #367 replays from its archived fleet logs: 10 uA and no external load
        hold the band at every corner with no reverse exceedance and the forward miss in every case, each start-up
        and reverse-class peak is the 250 uA deck's own, `low_line` is no longer the lowest corner at 10 uA but `ff`,
        125 C is, the fleet's `nominal` rows repeat the submitting host's, and both READMEs print the archived
        figures and name the lowest corner."""
        bench = self.bench
        readme, layout = (MACRO / "README.md").read_text(), (HV / "README.md").read_text()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            bench.check(name="light")
            bench.report(name="light")
        lines = out.getvalue().splitlines()
        # the page tables the set as `report` prints it, each load under its own caption
        tables = [line for line in lines if line.startswith("|")]
        self.assertEqual((len(tables), lines.count("10 µA external load, on from 10 to 20 us:"),
                          lines.count("0 µA external load, on from 10 to 20 us:")), (20, 1, 1))
        for line in tables:
            self.assertIn(line, readme)
        self.assertEqual([bench.spelled(corner) for corner in bench.SCREENED],
                         ["`nominal`", "`low_line`", "`release`", "`high_cold`", "`high_hot`", "`ff`, 25 °C",
                          "`ff`, 125 °C", "`fs`, −40 °C", "`sf`, −40 °C"])
        self.assertEqual(sorted(bench.ADDED_LABELS), sorted(bench.ADDED))
        record = json.loads((MACRO / "light/measurements.json").read_text())
        self.assertEqual((record["loads"], sorted(record["results"])), (bench.LIGHT_LOADS, sorted(bench.LIGHT_CASES)))
        self.assertEqual((record["gds_sha256"], "backend" in record), (EARLIER_DIGEST, False))
        rows = record["results"]
        local = json.loads((MACRO / "nominal-light/measurements.json").read_text())["results"]
        screen = json.loads((MACRO / "corners/measurements.json").read_text())["results"]
        shunt = json.loads((MACRO / "shunt/measurements.json").read_text())["results"]
        pairs = bench.pairs()

        def peaks(raw):
            return pairs.extrema(bench.compare.read_measurements(raw.decode(), pairs.keys))

        for uid, row in rows.items():
            corner = uid.split("-", 1)[1]
            m = row["measurements"]
            with self.subTest(case=uid):
                self.assertGreater(m["hold_min"], 8.0)
                self.assertLess(m["hold_max"], 9.0)
                self.assertLess(m["all_max"], 9.5)
                self.assertEqual((row["reverse_exceedances"], row["reverse_failures"], row["forward_exceedances"]),
                                 (0, [], 113))
                self.assertGreater(row["worst_forward"]["value_v"], 0.3)
                # the load is off until 10 us, so the start-up peak is the 250 uA deck's own, and its plate and tap
                # peaks are too to the printed digit
                sized = peaks(gzip.decompress((MACRO / "corners" / f"load-{corner}.log.gz").read_bytes()))
                light = peaks(gzip.decompress((MACRO / "light" / f"{uid}.log.gz").read_bytes()))
                self.assertEqual(m["all_max"], screen[f"load-{corner}"]["measurements"]["all_max"])
                for node in ("c1a", "c1b", "v1"):
                    self.assertEqual(f"{light[(f'xdut.{node}', '0')][1]:.5f}", f"{sized[(f'xdut.{node}', '0')][1]:.5f}")
                self.assertLess(max(light[(f"xdut.{node}", "0")][1] for node in ("c1a", "c1b")), 6.0)
        loaded = {corner: rows[f"i10u-{corner}"]["measurements"] for corner in bench.SCREENED}
        unloaded = {corner: rows[f"i0-{corner}"]["measurements"] for corner in bench.SCREENED}
        sized = {corner: screen[f"load-{corner}"]["measurements"] for corner in bench.SCREENED}

        def lowest(holds):
            return min(bench.SCREENED, key=lambda corner: holds[corner]["hold_min"])

        def highest(holds):
            return max(bench.SCREENED, key=lambda corner: holds[corner]["hold_max"])

        # the lowest corner at 250 uA is not the lowest at 10 uA nor at no external load
        self.assertEqual((lowest(sized), lowest(loaded), lowest(unloaded), highest(loaded), highest(unloaded)),
                         ("low_line", "ff_125c", "ff_125c", "release", "release"))
        order = sorted(bench.SCREENED, key=lambda corner: loaded[corner]["hold_min"])
        self.assertEqual((order.index("low_line"), order.index("ff_125c")), (3, 0))
        gap = f"{1e3 * (loaded['low_line']['hold_min'] - loaded['ff_125c']['hold_min']):.0f} mV"
        lifts = {corner: 1e3 * (loaded[corner]["hold_min"] - sized[corner]["hold_min"]) for corner in bench.SCREENED}
        self.assertEqual((min(lifts, key=lifts.get), max(lifts, key=lifts.get)), ("sf_m40c", "low_line"))
        # the load's effect from no external load to 10 uA
        drops = {corner: unloaded[corner]["hold_min"] - loaded[corner]["hold_min"] for corner in bench.SCREENED}
        self.assertEqual(max(drops, key=drops.get), "low_line")
        others = sorted(drops[corner] for corner in bench.SCREENED if corner != "low_line")
        moves = max(abs(unloaded[c]["hold_max"] - loaded[c]["hold_max"]) for c in bench.SCREENED)
        ripples = [m["settled_max"] - m["settled_min"] for m in (*loaded.values(), *unloaded.values())]
        ripple_moves = max(abs((loaded[c]["settled_max"] - loaded[c]["settled_min"])
                               - (unloaded[c]["settled_max"] - unloaded[c]["settled_min"])) for c in bench.SCREENED)
        # the fleet's `nominal` rows are the submitting host's, and its `low_line` row the metered circuit's
        for tag in ("i10u", "i0"):
            self.assertEqual(rows[f"{tag}-nominal"]["measurements"], local[f"{tag}-nominal"]["measurements"])
        self.assertLess(max(abs(shunt["s10u-low_line"]["measurements"][k] - loaded["low_line"][k])
                            for k in ("hold_min", "hold_max", "settled_min", "settled_max")), 5e-4)
        band = (f"{loaded[lowest(loaded)]['hold_min']:.5f}–{loaded[highest(loaded)]['hold_max']:.5f} V at 10 µA",
                f"{unloaded[lowest(unloaded)]['hold_min']:.5f}–{unloaded[highest(unloaded)]['hold_max']:.5f} V")
        plate = max(peaks(gzip.decompress((MACRO / "light" / f"i10u-{corner}.log.gz").read_bytes()))[(f"xdut.{n}", "0")][1]
                    for corner in bench.SCREENED for n in ("c1a", "c1b"))
        self.assertEqual(f"{plate:.5f}", "5.92328")
        for text in (readme, layout):
            self.assertIn(f"**{band[0]}**", text)
            self.assertIn(band[1], text)
            self.assertIn(f"{loaded['low_line']['hold_min']:.5f} V", text)
            self.assertIn(f"{gap} above `ff`, 125 °C", text)
            self.assertIn(f"{lifts['low_line']:.0f} mV", text)
            self.assertIn(f"falls by {1e3 * drops['low_line']:.2f} mV at `low_line` and by {1e3 * others[0]:.2f}–"
                          f"{1e3 * others[-1]:.2f} mV", text)
            self.assertIn("--set light", text)
        self.assertIn("**`low_line` is not the lowest corner at 10 µA.**", readme)
        self.assertIn("`low_line`, the lowest corner at 250 µA, is not the lowest at 10 µA", layout)
        self.assertIn("at `low_line` and `nominal` and not at `ff`, 125 °C, the lowest corner at 10 µA", layout)
        self.assertIn("the [archived logs](light/measurements.json)", readme)
        self.assertIn("[Nine corners at 10 µA and no external load](experiments/shunt-repair/light/measurements.json)", layout)
        for corner in bench.SCREENED:
            a, b = loaded[corner], unloaded[corner]
            self.assertIn(f"| {bench.spelled(corner)} | {a['hold_min']:.5f}–{a['hold_max']:.5f} | "
                          f"{a['settled_min']:.5f}–{a['settled_max']:.5f} | {b['hold_min']:.5f}–{b['hold_max']:.5f} | "
                          f"{b['settled_min']:.5f}–{b['settled_max']:.5f} | 0 | 113 |", layout)
        worst = max(rows.values(), key=lambda row: row["worst_forward"]["value_v"])
        self.assertEqual((worst["worst_forward"]["instance"], sum(r["forward_exceedances"] for r in rows.values())),
                         ("xdut.xm148", 2034))
        for text in (readme, layout):
            self.assertIn(f"the worst {worst['worst_forward']['value_v']:.5f} V on `{worst['worst_forward']['instance']}` "
                          f"at `sf`, −40 °C", text)
        self.assertIn(f"113 exceedances in each of the 18 cases, 2034 over the set", readme)
        self.assertIn(f"the maximum moves by at most {1e3 * moves:.2f} mV", readme)
        self.assertIn(f"{1e3 * min(ripples):.2f}–{1e3 * max(ripples):.2f} mV over the set, by at most "
                      f"{1e3 * ripple_moves:.2f} mV", readme)
        self.assertIn(f"plates peak at {plate:.5f} V at `sf`, −40 °C, {1e3 * (6.0 - plate):.0f} mV under the 6.0 V class", readme)
        self.assertIn("**Forward body junctions fail the 0.30 V screen at every corner at both loads,**", readme)
        self.assertIn("**The light load held long, and metered, where it is lowest.**", readme)
        self.assertIn("at 10 µA the lowest hold is at `ff`, 125 °C", readme)

    def test_report_refuses_a_set_it_has_no_table_for_and_its_command_offers_only_the_others(self):
        bench = self.bench
        for name in sorted(set(bench.SETS) - set(bench.REPORTED)):
            with self.subTest(name=name), contextlib.redirect_stdout(io.StringIO()) as out:
                with self.assertRaisesRegex(ValueError, f"^no report table for set '{name}'"):
                    bench.report(name=name)
                self.assertEqual(out.getvalue(), "")
        command = [sys.executable, bench.__file__, "report"]
        for name in ("corners", "loads", "added-loads", "fast-hot"):
            refused = subprocess.run([*command, "--set", name], capture_output=True, text=True)
            self.assertEqual((refused.returncode, refused.stdout), (2, ""))
            self.assertIn("invalid choice", refused.stderr)
        # With no `--set` it reads `light`, and an empty directory holds no record of it; it never reads the
        # `corners` of the other commands.
        with tempfile.TemporaryDirectory() as empty:
            bare = subprocess.run([*command, empty], capture_output=True, text=True)
        self.assertNotEqual(bare.returncode, 0)
        self.assertIn("all 18 cases bind", bare.stderr)


if __name__ == "__main__":
    unittest.main()
