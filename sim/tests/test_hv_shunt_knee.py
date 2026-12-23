"""The fast-hot hold miss of the landed pump (issue #271): the trace, the two repair circuits and their records."""

import contextlib
import gzip
import io
import json
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
HV = ROOT / "layout/hv"
KNEE = HV / "probes/shunt-knee"
SCREEN = HV / "probes/screen-corners"
CANDIDATE = HV / "experiments/shunt-knee"
DESIGN = ROOT / "design"
SPEC = ROOT / "spec/0004-hv-stress-screen-corners.md"
sys.path.insert(0, str(ROOT))
from sim.tests.support import load
from sim.tests.test_hv_screen_corners import fleet_run, report_as, units_of

ADDED = ("ff_25c", "ff_125c", "fs_m40c", "sf_m40c")
#: The corner whose hold misses the HV2 floor on the landed macro.
MISSING = "ff_125c"


def assert_reads_through_filter(case, read, run, other):
    """`read(run)` skips a known unit its run reports failed, and refuses, only after the valid unit before it, a
    unit of another circuit however it ran, and a local run: the routed bench's one acceptance rule (issue #354)."""
    unit = units_of(run)[0]
    with report_as(run, units=[{**unit, "status": "error"}]):
        case.assertEqual(list(read(run)), [])
    for status in ("error", "pass"):
        with case.subTest(status=status), report_as(run, units=[unit, {**other, "status": status}]), \
                case.assertRaisesRegex(ValueError, f"^unknown unit {other['id']}$"):
            reader = read(run)
            next(reader)
            next(reader)
    with case.subTest(backend="local"), report_as(run, backend="local"), \
            case.assertRaisesRegex(ValueError, "^a batch fleet report is required$"):
        list(read(run))


def bench():
    """The bench with the benches it imports, apart from other screens' cached modules."""
    with patch.dict(sys.modules), patch.object(sys, "path", list(sys.path)):
        # A cached topology-compare/compare.py would mask the bench's hv-variant/compare.py.
        for stem in ("compare", "routed_corners_bench", "reference_bypass_bench", "bench", "screen_corners_bench",
                     "shunt_knee"):
            sys.modules.pop(stem, None)
        return load("shunt_knee", KNEE / "bench.py")


def label(corner):
    """The name the records give a corner in prose and in their tables: `ff`, 125 °C."""
    mos, temp = corner.split("_")
    return f"`{mos}`, {temp.removesuffix('c').replace('m', '\u2212')} °C"


def repaired(name):
    """The repair circuits' fleet record, `{unit id: row}`, or `None` before it is collected."""
    if not (KNEE / "results/measurements.json").exists():
        return None
    return json.loads((KNEE / "results/measurements.json").read_text())["results"]


def candidate():
    """The candidate's bench with the benches it imports, apart from other screens' cached modules."""
    with patch.dict(sys.modules), patch.object(sys, "path", list(sys.path)):
        # A cached topology-compare/compare.py would mask the bench's hv-variant/compare.py.
        for stem in ("compare", "routed_corners_bench", "reference_bypass_bench", "bench", "screen_corners_bench",
                     "shunt_knee", "candidate_bench"):
            sys.modules.pop(stem, None)
        return load("candidate_bench", CANDIDATE / "bench.py")


#: The committed files the candidate's patch changes: the netlist generator, the ERC's well boxes, the composer's
#: stream pin, and the quarter-slot compose record's placement.
PATCHED = ("design/generate_netlist.py", "layout/hv/erc/supply-spec.json",
           "layout/hv/precheck/compose_die.py", "layout/hv/precheck/charge_pump_hv_quarter.compose.json")


def patched(temp):
    """The committed files the candidate's patch changes, with the patch applied, under `temp`."""
    for name in PATCHED:
        (Path(temp) / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, Path(temp) / name)
    # Keep git apply rooted at the scratch tree even when TMPDIR is inside the checkout.
    subprocess.run(["git", "init", "--quiet"], cwd=temp, check=True)
    subprocess.run(["git", "apply", str(CANDIDATE / "repair.patch")], cwd=temp, check=True)
    return Path(temp)


def candidate_netlist(temp):
    """The netlist the patched generator writes."""
    tree = patched(temp)
    netlist = tree / "charge_pump_hv.spice"
    subprocess.run([sys.executable, str(tree / PATCHED[0]), "--hv", "--output", str(netlist)], check=True)
    return netlist


def stage_1_shunt(lines):
    """The lines a generator or a netlist gives the stage-1 shunt alone, from its description to its `.ends`."""
    start = next(i for i, line in enumerate(lines) if line.startswith("* Intermediate-node shunt"))
    end = next(i for i in range(start, len(lines)) if lines[i] == ".ends")
    return lines[start:end + 1]


def outside_stage_1_shunt(lines):
    block = stage_1_shunt(lines)
    start = lines.index(block[0])
    return lines[:start] + lines[start + len(block):]


def altered_engine(bench, engine):
    """A context manager under which the shared writer stages `engine` for the document's own, and hands on the
    files and the verifier as the collector gave them."""
    writer = bench.routed.publish_files

    def stage_altered(output, files, document, verify=None):
        writer(output, files, json.dumps({**json.loads(document), "engine": engine}, indent=2) + "\n", verify)

    return patch.object(bench.routed, "publish_files", stage_altered)


class Circuits(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bench = bench()
        cls.landed = gzip.decompress(cls.bench.LANDED.read_bytes())

    def test_the_landed_circuit_is_returned_unchanged(self):
        bench = self.bench
        self.assertEqual(bench.circuit_text("landed"), self.landed)
        self.assertEqual(bench.inventory("landed"), (267, 151, 10))

    def test_the_diode_takes_each_clamp_finger_s_own_geometry_and_moves_its_return(self):
        bench = self.bench
        lines = self.landed.decode().splitlines()
        clamps = [line for line in lines if re.match(r"^XM\d+ v1 xsh1_gate vss vss nfet_06v0 ", line)]
        diode = bench.circuit_text("diode").decode().splitlines()
        self.assertEqual(len(clamps), 40)
        self.assertEqual(diode[-1], ".ends charge_pump_hv")
        self.assertEqual([line for line in diode if line.startswith("XD")],
                         [f"XD{index} xsh1_cs xsh1_cs vss vss nfet_06v0 {line.split('nfet_06v0 ')[1]}"
                          for index, line in enumerate(clamps)])
        self.assertEqual([line.replace(" xsh1_cs vss nfet_06v0 ", " vss vss nfet_06v0 ") for line in diode
                          if line.startswith("XM") and " xsh1_cs vss nfet_06v0 " in line], clamps)
        self.assertEqual(sorted(line for line in diode if line in lines), sorted(line for line in lines if line not in clamps))
        self.assertEqual(bench.inventory("diode"), (307, 151, 10))

    def test_the_knee_moves_one_square_of_the_tap_divider_and_nothing_else(self):
        bench = self.bench
        diode = bench.circuit_text("diode").decode().splitlines()
        knee = bench.circuit_text("knee").decode().splitlines()
        old = [line for line in diode if line.startswith("XR") and " v1 xsh1_fb vss " in line]
        new = [line for line in knee if line.startswith("XR") and " v1 xsh1_fb vss " in line]
        self.assertEqual((len(old), len(new)), (1, 1))
        self.assertIn("r_length=35U", old[0])
        self.assertIn("r_length=36U", new[0])
        self.assertEqual([line for line in knee if line != new[0]], [line for line in diode if line != old[0]])
        self.assertEqual(bench.inventory("knee"), (307, 151, 10))

    def test_an_unknown_circuit_is_refused(self):
        with self.assertRaises(ValueError):
            self.bench.circuit_text("bypass")

    def test_the_trace_ammeters_are_zero_volt_sources_under_each_shunt_and_stage(self):
        bench = self.bench
        landed = bench.circuit_text("landed", ammeters=True).decode().splitlines()
        sources = [line for line in landed if re.match(r"^V[A-Z0-9]+ \S+ \S+ 0$", line)]
        self.assertEqual(sources, ["VSH2 xsh2_cs vss 0", "VDD1 vdd1 vdd 0", "VV1S v1s v1 0", "VV2S v2s v2 0",
                                   "VSH1 vsh1 vss 0"])
        self.assertEqual(landed[-1], ".ends charge_pump_hv")
        for moved, count in ((" vsh1 vss nfet_06v0", 40), (" xsh2_cs vss nfet_10v0_asym", 4), (" vdd1 vss nfet_06v0", 4),
                             (" v1s v2 pfet_10v0_asym", 16), (" v2s vout pfet_10v0_asym", 16)):
            self.assertEqual(sum(line.startswith(("XM", "XD")) and moved in line for line in landed), count, moved)
        for gone in (" vsh1 vss ", " xsh2_cs ", " vdd1 ", " v1s ", " v2s "):
            self.assertNotIn(gone, self.landed.decode())
        for variant in bench.VARIANTS:
            with self.subTest(variant=variant):
                metered = bench.circuit_text(variant, ammeters=True).decode().splitlines()
                diodes = [line.split() for line in metered if line.startswith("XD")]
                self.assertEqual(len(diodes), 40)
                self.assertTrue(all(card[1:5] == ["xsh1_cs", "xsh1_cs", "vsh1", "vss"] for card in diodes))
                self.assertEqual([line for line in metered if "vsh1" in line and not line.startswith("XD")],
                                 ["VSH1 vsh1 vss 0"])
                self.assertNotIn("VSH1 xsh1_cs vss 0", metered)

    def test_the_routed_bench_screens_each_repair_circuit_and_its_new_devices(self):
        bench = self.bench
        before = bench.routed.NETLIST, bench.routed.INVENTORY
        landed = bench.routed.deck(MISSING, "load", point=bench.point(MISSING))
        for name in ("diode", "knee"):
            with self.subTest(circuit=name):
                pairs = bench.pairs(name)
                self.assertEqual((len(pairs.devices), len(pairs.caps), len(pairs.bipolar)), bench.inventory(name))
                self.assertIn("xdut.xd0", pairs.devices)
                self.assertIn("xdut.xd39", pairs.devices)
                deck = bench.deck(MISSING, name)
                self.assertEqual(deck, bench.routed.deck(MISSING, "load", point=bench.point(MISSING), pairs=pairs))
                self.assertEqual(bench.routed.deck(MISSING, "load", point=bench.point(MISSING)), landed)
                self.assertIn('.include "charge_pump_hv.spice"', deck)
                self.assertIn("iload out 0 pwl(0 0 10u 0 10.001u 250u 20u 250u 20.001u 0)", deck)
                self.assertIn("meas tran hold_min MIN v(out) from=10u to=20u", deck)
                self.assertIn("meas tran all_max MAX v(out) from=0 to=24u", deck)
                self.assertTrue(any("xdut.xsh1_cs" in pair for pair in pairs.pairs))
                self.assertIn("v(xdut.xsh1_cs)", deck)
        self.assertEqual((bench.routed.NETLIST, bench.routed.INVENTORY), before)
        def landed_inventory(name, ammeters=False):
            return (267, 151, 10)

        with self.subTest(circuit="knee"), patch.object(bench, "inventory", landed_inventory), \
                self.assertRaisesRegex(ValueError, "inventory"):
            bench.pairs("knee")


class Candidate(unittest.TestCase):
    """The EE choice of issue #271, staged: the `knee` circuit generated, laid out and verified, design unchanged."""

    @classmethod
    def setUpClass(cls):
        cls.text = (CANDIDATE / "charge_pump_hv.spice").read_text()
        cls.shunt = cls.text.split(".subckt regshunt1 ", 1)[1].split(".ends", 1)[0].splitlines()
        cls.stream = (CANDIDATE / "charge_pump_hv.gds").read_bytes()

    def test_the_patch_reproduces_the_candidate_and_is_not_applied_to_the_design(self):
        with tempfile.TemporaryDirectory() as temp:
            self.assertEqual(candidate_netlist(temp).read_bytes(), (CANDIDATE / "charge_pump_hv.spice").read_bytes())
        for name, flag in (("charge_pump.spice", ()), ("charge_pump_hv.spice", ("--hv",))):
            result = subprocess.run([sys.executable, str(DESIGN / "generate_netlist.py"), *flag, "--check"],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
        landed = (DESIGN / "charge_pump_hv.spice").read_text()
        self.assertNotIn("xdiode", landed)
        # the candidate differs from the committed netlist only inside the stage-1 shunt
        self.assertEqual(outside_stage_1_shunt(landed.splitlines()), outside_stage_1_shunt(self.text.splitlines()))

    def test_the_patch_reproduces_the_erc_well_boxes_and_the_precheck_pin_and_placement(self):
        digest = sha256(self.stream).hexdigest()
        with tempfile.TemporaryDirectory() as temp:
            tree = patched(temp)
            self.assertEqual((tree / PATCHED[1]).read_bytes(), (CANDIDATE / "erc/supply-spec.json").read_bytes())
            compose = (tree / PATCHED[2]).read_text()
            self.assertIn(f'PUMP_GDS_SHA256 = "{digest}"', compose)
            self.assertIn("PLACEMENT_DY_UM = 757.0", compose)
            record = json.loads((tree / PATCHED[3]).read_text())
            self.assertEqual(record["pump_gds_sha256"], digest)
            self.assertEqual(record["placement_transform"]["dy_um"], 757.0)
            self.assertEqual(record["placed_macro_extent_um"], [551.4, 757.0, 1382.71, 1773.01])
            self.assertEqual(record["core_clearances_um"], {"left": 109.4, "right": 111.29, "bottom": 315.0, "top": 315.99})
            self.assertEqual(record, json.loads((CANDIDATE / "precheck/compose.json").read_text()))
        landed = (HV / "precheck/compose_die.py").read_text()
        self.assertIn("PLACEMENT_DY_UM = 758.0", landed)
        self.assertIn(f'PUMP_GDS_SHA256 = "{sha256((HV / "charge_pump_hv.gds").read_bytes()).hexdigest()}"', landed)

    def test_the_supply_spec_moves_only_the_sixteen_vout_wells(self):
        former = json.loads((HV / "erc/supply-spec.json").read_text())
        fresh = json.loads((CANDIDATE / "erc/supply-spec.json").read_text())
        for key in ("stackup", "vias", "nets", "ties_disclosure"):
            self.assertEqual(former[key], fresh[key], key)
        def others(spec):
            return [tie for tie in spec["ties"] if tie["name"] != "vout_wells"]

        def boxes(spec):
            return next(tie["well_requires_boxes"] for tie in spec["ties"] if tie["name"] == "vout_wells")

        self.assertEqual(others(former), others(fresh))
        old, new = boxes(former), boxes(fresh)
        self.assertEqual((len(old), len(new)), (16, 16))
        self.assertEqual([[round(a + shift, 4) for a, shift in zip(box, (0, 1.98, 0, 1.98))] for box in old], new)

    def test_each_clamp_finger_returns_through_a_diode_of_its_own_geometry(self):
        clamp = [line for line in self.shunt if line.startswith("xclamp ")]
        diode = [line for line in self.shunt if line.startswith("xdiode ")]
        self.assertEqual(clamp, ["xclamp vout gate cs vss n6reg width=30u len=.7u copies=40"])
        self.assertEqual(diode, ["xdiode cs cs vss vss n6reg width=30u len=.7u copies=40"])
        self.assertEqual([line for line in self.shunt if " cs " in line], clamp + diode)
        self.assertEqual(sorted(line.split()[1:5] for line in clamp), [["vout", "gate", "cs", "vss"]])
        self.assertEqual(clamp[0].split("n6reg ")[1], diode[0].split("n6reg ")[1])

    def test_the_tap_divider_is_36_to_10(self):
        self.assertIn("xhi vout fb vss hpoly units=36", self.shunt)
        self.assertIn("xlo fb vss vss hpoly units=10", self.shunt)
        self.assertIn("* 36:10 squares (4.6 x ref) regulate v1, the intermediate tap.\n.subckt regshunt1 ", self.text)

    def test_the_stage_1_keys_move_no_other_block(self):
        with tempfile.TemporaryDirectory() as temp:
            generator = runpy.run_path(str(patched(temp) / PATCHED[0]))
        design = {**generator["DESIGN"], **generator["HV"]}
        fresh = generator["_hv_regulators"](design)
        former = generator["_hv_regulators"]({**design, "shunt1_hi_squares": 35})
        self.assertEqual(outside_stage_1_shunt(former), outside_stage_1_shunt(fresh))
        self.assertEqual(stage_1_shunt(former)[4], "xhi vout fb vss hpoly units=35")
        self.assertIn("\n".join(stage_1_shunt(fresh)[3:]) + "\n", self.text)

    def test_the_macro_is_generated_from_the_candidate(self):
        record = json.loads((CANDIDATE / "record.json").read_text())
        landed = json.loads((HV / "record.json").read_text())
        self.assertEqual(record["gds_sha256"], sha256(self.stream).hexdigest())
        self.assertEqual(record["netlist_sha256"], sha256(self.text.encode()).hexdigest())
        self.assertEqual((record["instances"], record["instances_by_model"]["nfet_06v0"]), (495, 88))
        self.assertEqual((landed["instances"], landed["instances_by_model"]["nfet_06v0"]), (455, 48))
        self.assertEqual(record["instances_by_model"], {**landed["instances_by_model"], "nfet_06v0": 88})
        for key in ("cell", "ports", "layout_pdk"):
            self.assertEqual(record[key], landed[key], key)
        self.assertEqual(record["outline_xywh_um"][:3], landed["outline_xywh_um"][:3])
        self.assertAlmostEqual(record["outline_xywh_um"][3] - landed["outline_xywh_um"][3], 1.98, places=2)

    def test_the_foundry_and_project_checks_bind_the_stream(self):
        verification = json.loads((CANDIDATE / "verification.json").read_text())
        landed = json.loads((HV / "verification.json").read_text())
        self.assertEqual(verification["gds_sha256"], sha256(self.stream).hexdigest())
        self.assertEqual(verification["native_lvs"], {"devices": {"Match": 495}, "nets": {"Match": 57},
                                                     "pins": {"Match": 5}, "status": "match"})
        self.assertEqual(verification["klt_lvs"]["status"], "match")
        self.assertEqual(verification["klt_lvs"]["counts"],
                         {"nets": {"layout": 57, "reference": 57, "matched": 57},
                          "devices": {"layout": 495, "reference": 495, "matched": 495},
                          "pins": {"layout": 5, "reference": 5, "matched": 5}})
        self.assertEqual(verification["klt_drc"]["violations"], 0)
        self.assertEqual(verification["native_ldmos_junctions"]["status"], "match")
        self.assertEqual((verification["native_vout_open"]["status"], verification["klt_vout_open"]["status"]),
                         ("mismatch", "mismatch"))
        # the six disclosed 10 V PCell markers and nothing else, under the tools that checked the landed macro
        self.assertEqual(verification["native_drc"], landed["native_drc"])
        for key in ("shuttle_image", "shuttle_pdk"):
            self.assertEqual(verification[key], landed[key], key)
        for key in ("klt_drc", "klt_lvs"):
            self.assertEqual(verification[key]["klt_commit"], landed[key]["klt_commit"], key)

    def test_every_physical_device_has_one_pdk_call_and_the_nominal_runs_bind_it(self):
        record = json.loads((CANDIDATE / "record.json").read_text())
        result = json.loads((CANDIDATE / "electrical.json").read_text())
        deck = (CANDIDATE / "extracted.spice").read_bytes()
        self.assertEqual(sha256(deck).hexdigest(), result["extracted_device_netlist_sha256"])
        self.assertEqual(result["gds_sha256"], sha256(self.stream).hexdigest())
        calls = [line.lower().split() for line in deck.decode().splitlines() if line.startswith("X")]
        models = Counter()
        for row in calls:
            model, = (arg for arg in row if arg in record["instances_by_model"])
            models[model] += 1
        self.assertEqual(models, record["instances_by_model"])
        self.assertEqual(len(calls), record["instances"])
        # the layout draws the studied circuit: each clamp finger returns through a diode of its own geometry
        diode = [row for row in calls if row[1:5] == ["xsh1_cs", "xsh1_cs", "vss", "vss"]]
        clamp = [row for row in calls if row[1:4] == ["v1", "xsh1_gate", "xsh1_cs"]]
        self.assertEqual((len(diode), len(clamp)), (40, 40))
        self.assertEqual({tuple(row[4:]) for row in diode}, {tuple(row[4:]) for row in clamp})
        light, sizing = sorted(result["cases"], key=lambda case: case["load_a"])
        self.assertEqual([case["load_a"] for case in (light, sizing)], [1e-5, 2.5e-4])
        for case in (light, sizing):
            self.assertGreaterEqual(case["hold_v"][0], 8.0)
            self.assertLessEqual(case["hold_v"][1], 9.0)

    def test_the_supply_erc_binds_the_stream(self):
        report = json.loads((CANDIDATE / "erc/report.json").read_text())
        landed = json.loads((HV / "erc/report.json").read_text())
        self.assertEqual(report["provenance"]["input"]["content_hash"], "sha256:" + sha256(self.stream).hexdigest())
        self.assertEqual(report["provenance"]["spec"]["content_hash"],
                         "sha256:" + sha256((CANDIDATE / "erc/supply-spec.json").read_bytes()).hexdigest())
        self.assertEqual((report["erc_status"], report["erc_findings"]), ("clean", []))
        self.assertEqual(report["erc_coverage"], landed["erc_coverage"])
        def classes(report):
            return sorted((body["kind"], tuple(body["ties"])) for body in report["provenance"]["substrate_bodies"])

        self.assertEqual(classes(report), classes(landed))
        self.assertEqual(len(classes(report)), 36)


class CandidateRecords(unittest.TestCase):
    """The candidate's precheck, schematic sweep and paired nine-corner screen, and the records that quote them."""

    @classmethod
    def setUpClass(cls):
        cls.bench = candidate()
        cls.stream = (CANDIDATE / "charge_pump_hv.gds").read_bytes()
        cls.text = (CANDIDATE / "charge_pump_hv.spice").read_text()
        cls.sweep = json.loads((CANDIDATE / "schematic/hv-variant.json").read_text())
        landed = json.loads((HV.parents[1] / "sim/hv-variant/records/hv-variant.json").read_text())
        cls.landed_sizing = {row["sentinel"]: row["measurements"] for row in landed["records"]
                             if row["variant"] == "load" and row["load_a"] == 0.25e-3}
        cls.corners = {name: json.loads((CANDIDATE / f"{name}/measurements.json").read_text())["results"]
                       for name in ("corners", "control")}

    def test_the_quarter_slot_precheck_binds_the_stream_and_reads_as_the_landed_macro(self):
        results = json.loads((CANDIDATE / "precheck/results.json").read_text())
        landed = json.loads((HV / "precheck/results.json").read_text())
        self.assertEqual(results["placement"]["pump_gds_sha256"], sha256(self.stream).hexdigest())
        self.assertEqual(results["placement"]["placement_transform"]["dy_um"], 757.0)
        self.assertEqual(results["placement"]["placed_macro_extent_um"], [551.4, 757.0, 1382.71, 1773.01])
        self.assertEqual((results["placement"]["xor_diff_polygons"], results["placement"]["frame_overlap_layers"]), (0, []))
        for key in ("shuttle_image", "shuttle_pdk", "precheck_commit", "rule_file_sha256", "tools", "options",
                    "stages_run"):
            self.assertEqual(results[key], landed[key], key)
        die, landed_die = (run["runs"]["charge_pump_hv_quarter.oas"] for run in (results, landed))
        self.assertEqual((die["exit_code"], landed_die["exit_code"]), (1, 1))
        composed = CANDIDATE / "precheck/charge_pump_hv_quarter.oas"
        self.assertEqual(die["input_sha256"], sha256(composed.read_bytes()).hexdigest())
        for metric in ("klayout__drc_error__count", "klayout__antenna_error__count",
                       "klayout__zero_area_polygons__count", "magic__drc_error__count"):
            self.assertEqual(die["metrics"][metric], landed_die["metrics"][metric], metric)
        self.assertEqual(die["rule_counts"]["klayout_drc"], landed_die["rule_counts"]["klayout_drc"])
        self.assertEqual(results["attribution"]["klayout_drc"], landed["attribution"]["klayout_drc"])
        for run in (results, landed):
            self.assertEqual(run["runs"]["frame_only.oas"]["metrics"]["klayout__drc_error__count"], 0)
            self.assertEqual(run["runs"]["frame_only.oas"]["metrics"]["magic__drc_error__count"], 0)

    def test_the_scorer_refuses_a_log_from_another_corner_or_circuit(self):
        def log(folder, uid):
            return gzip.decompress((CANDIDATE / folder / f"{uid}.log.gz").read_bytes())

        scorer = self.bench.score
        # Another corner's log of the same circuit, and the other circuit's log at the same corner.
        for uid, name, swapped in (("load-fs_m40c", "candidate", log("corners", "load-ff_125c")),
                                   ("control-fs_m40c", "landed", log("corners", "load-fs_m40c")),
                                   ("load-fs_m40c", "candidate", log("control", "control-fs_m40c"))):
            with self.subTest(unit=uid, circuit=name), self.assertRaises(ValueError):
                scorer(uid, swapped, name)
        genuine = log("corners", "load-fs_m40c")
        self.assertEqual(scorer("load-fs_m40c", genuine, "candidate")["log_sha256"], sha256(genuine).hexdigest())

    def test_the_scorer_binds_a_log_to_its_unit_experiment_and_circuit_input(self):
        """Another study's log with the same corner title and pair names is refused through score and replay."""
        bench = self.bench
        probes = {"load-ff_125c": ("candidate", "corners", KNEE / "results/load-ff_125c-diode.log.gz"),
                  "control-fs_m40c": ("landed", "control", SCREEN / "results/load-fs_m40c-bypass0.log.gz")}
        for uid, (name, folder, other) in probes.items():
            substitute = gzip.decompress(other.read_bytes())
            with self.subTest(unit=uid):
                with self.assertRaises(ValueError):
                    bench.score(uid, substitute, name)
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    for path in (CANDIDATE / folder).glob("*"):
                        shutil.copyfile(path, root / path.name)
                    (root / f"{uid}.log.gz").write_bytes(other.read_bytes())
                    with self.assertRaises(ValueError):
                        bench.check(name, root)

    def test_a_new_format_log_scores_under_its_own_title_and_a_legacy_log_only_under_its_own_unit(self):
        bench = self.bench
        legacy = gzip.decompress((CANDIDATE / "corners/load-fs_m40c.log.gz").read_bytes())
        old = bench.legacy_deck("fs_m40c", "candidate").split("\n", 1)[0].removeprefix("* ").lower().encode()
        new = bench.deck("fs_m40c", "candidate").split("\n", 1)[0].removeprefix("* ").lower().encode()
        self.assertNotEqual(old, new)
        self.assertIn(b"load-fs_m40c", new)
        renamed = legacy.replace(b"Circuit: * " + old, b"Circuit: * " + new)
        self.assertNotEqual(renamed, legacy)
        row = bench.score("load-fs_m40c", renamed, "candidate")
        self.assertEqual(row["deck_sha256"], sha256(bench.deck("fs_m40c", "candidate").encode()).hexdigest())
        # the landed circuit's title at the same corner differs, so a renamed log cannot cross circuits
        with self.assertRaises(ValueError):
            bench.score("control-fs_m40c", renamed, "landed")
        # a legacy log under another unit's id is refused
        with self.assertRaises(ValueError):
            bench.score("load-ff_125c", legacy, "candidate")
        self.assertEqual(len(bench.LEGACY), 18)

    def test_the_decks_and_the_identity_check_read_each_circuit_s_own_pairs(self):
        """Both log identities render on the circuit's own pairs, a landed render between them is unchanged, a log
        is refused under another circuit's pairs whatever its title, and a wrong inventory is still refused."""
        bench = self.bench
        landed = bench.routed.deck("high_cold", "load")
        for name, (_, _, inventory) in bench.CIRCUITS.items():
            with self.subTest(circuit=name):
                pairs = bench.pairs(name)
                self.assertEqual((len(pairs.devices), len(pairs.caps), len(pairs.bipolar)), inventory)
                for corner in bench.SCREENED:
                    legacy = bench.legacy_deck(corner, name)
                    self.assertEqual(legacy, bench.routed.deck(corner, "load", point=bench.point(corner), pairs=pairs))
                    self.assertEqual(bench.deck(corner, name).partition("\n")[2], legacy.partition("\n")[2])
                self.assertEqual(bench.routed.deck("high_cold", "load"), landed)
        self.assertNotEqual(len(bench.pairs("candidate").pairs), len(bench.pairs("landed").pairs))
        raw = gzip.decompress((CANDIDATE / "corners/load-fs_m40c.log.gz").read_bytes())
        deck = bench.legacy_deck("fs_m40c", "candidate").encode()
        bench.verify_identity("load-fs_m40c", raw, deck, bench.pairs("candidate"))
        with self.assertRaisesRegex(ValueError, "different circuit's terminal pairs"):
            bench.verify_identity("load-fs_m40c", raw, deck, bench.pairs("landed"))
        wrong = {**bench.CIRCUITS, "candidate": (*bench.CIRCUITS["candidate"][:2], (267, 151, 10))}
        with patch.object(bench, "CIRCUITS", wrong), self.assertRaisesRegex(ValueError, "inventory"):
            bench.pairs("candidate")

    def test_collect_requires_the_title_and_records_the_hash_of_the_reported_deck(self):
        bench = self.bench
        for name, archive in bench.RESULTS.items():
            with self.subTest(circuit=name), tempfile.TemporaryDirectory() as tmp:
                run = fleet_run(
                    Path(tmp) / "run", sorted(bench.cases(name)), bench.circuit_text(name),
                    lambda uid: bench.deck(uid.split("-", 1)[1], name),
                    lambda uid: gzip.decompress((archive / f"{uid}.log.gz").read_bytes()),
                )
                output = Path(tmp) / "collected"
                args = ["collect", str(run), "--circuit", name, "--output", str(output)]
                with self.assertRaisesRegex(ValueError, "title"):
                    bench.main(args)
                self.assertFalse(output.exists())

                # Keep the archived measurements and give each fixture the title its batch deck prints.
                report = json.loads((run / "report.json").read_text())
                for unit in report["units"]:
                    title = (run / unit["id"] / unit["deck"]).read_bytes().splitlines()[0].lower()
                    stdout = run / unit["stdout"]
                    stdout.write_bytes(re.sub(rb"(?m)^Circuit: [^\r\n]+", b"Circuit: " + title, stdout.read_bytes()))
                bench.main(args)
                rows = json.loads((output / "measurements.json").read_text())["results"]
                self.assertEqual({uid: row["deck_sha256"] for uid, row in rows.items()},
                                 {unit["id"]: unit["deck_sha256"] for unit in report["units"]})

    def test_the_collector_reads_its_run_through_the_routed_bench_s_filter(self):
        """On either circuit `read_run` skips a known unit that did not pass, and refuses a unit of the other
        circuit however it ran, and a local run (issue #354)."""
        bench = self.bench
        for name, archive in bench.RESULTS.items():
            other = bench.unit_id("nominal", next(c for c in bench.RESULTS if c != name))
            with self.subTest(circuit=name), tempfile.TemporaryDirectory() as tmp:
                run = fleet_run(Path(tmp) / "run", sorted(bench.cases(name)), bench.circuit_text(name),
                                lambda uid: bench.deck(uid.split("-", 1)[1], name),
                                lambda uid: gzip.decompress((archive / f"{uid}.log.gz").read_bytes()))
                assert_reads_through_filter(self, lambda run: bench.read_run(run, name), run, {"id": other})

    def test_the_schematic_sweep_replays_bound_to_the_candidate_netlist(self):
        compare = self.bench.compare
        with patch.object(compare, "DESIGN_NETLIST", CANDIDATE / "charge_pump_hv.spice"):
            data = self.sweep
            self.assertEqual(data["inputs"]["design_netlist_sha256"], sha256(self.text.encode()).hexdigest())
            self.assertEqual([row["id"] for row in data["records"]], [uid for uid, *_ in compare.unit_ids()])
            for row in data["records"]:
                with self.subTest(unit=row["id"]), gzip.open(CANDIDATE / "schematic/logs" / row["log_file"], "rb") as log:
                    raw = log.read()
                self.assertEqual(row["log_sha256"], sha256(raw).hexdigest())
                replayed = compare.record_from_log(row["id"], raw.decode())
                self.assertEqual(replayed, {k: v for k, v in row.items()
                                            if k not in ("fleet_engine_version", "log_sha256", "log_file")})

    def test_the_schematic_sweep_fails_the_six_volt_class_on_the_stage_1_switches(self):
        summary, rows = self.sweep["summary"], self.sweep["records"]
        exceed = [(row["id"], e) for row in rows for e in row["exceedances"] if "forward" not in e["metric"]]
        loads = [(uid, e) for uid, e in exceed if "-i" in uid]
        self.assertEqual({uid for uid, _ in loads},
                         {f"hv-high_hot-{suffix}" for suffix in ("i0p1", "i0p25", "i0p5", "i1")})
        self.assertEqual(len(loads), summary["reverse_exceedances"])
        self.assertEqual({(e["instance"], e["metric"]) for _, e in loads},
                         {("xdut.xn1.xm", "gb"), ("xdut.xn2.xm", "db")})
        self.assertGreater(summary["six_v_max_v"], 6.0)
        self.assertTrue(all(e["model"] == "nfet_06v0" and e["bound_v"] == 6.0 for _, e in loads))
        # the five sentinels still hold the band at the sizing load, as on the committed netlist
        holds = {row["sentinel"]: row["measurements"] for row in rows
                 if row["variant"] == "load" and row["load_a"] == 0.25e-3}
        self.assertEqual(set(holds), set(self.bench.compare.SENTINELS))
        for sentinel, m in holds.items():
            self.assertGreaterEqual(m["hold_min"], 8.0, sentinel)
            self.assertLessEqual(m["hold_max"], 9.0, sentinel)
            self.assertGreater(m["hold_min"], self.landed_sizing[sentinel]["hold_min"] - 1e-9, sentinel)
        self.assertLessEqual(summary["max_mim_plate_v"], 6.0)
        self.assertLessEqual(summary["ten_v_gate_max_v"], 6.0)

    def test_the_nine_corner_screen_replays_and_pairs_both_circuits(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.bench.main(["check"])
        self.assertIn("Verified 9 device-extracted candidate simulations", out.getvalue())
        self.assertIn("Verified 9 device-extracted landed simulations", out.getvalue())
        corners, control = self.corners["corners"], self.corners["control"]
        self.assertEqual({uid.split("-", 1)[1] for uid in corners}, {uid.split("-", 1)[1] for uid in control})
        paired = {uid: control[uid.replace("load-", "control-", 1)] for uid in corners}
        self.assertEqual(len(corners), 9)
        self.assertTrue(all(row["reverse_exceedances"] == 0 for row in control.values()))
        for uid, row in corners.items():
            with self.subTest(unit=uid):
                m = row["measurements"]
                self.assertGreaterEqual(m["hold_min"], 8.0)
                self.assertLessEqual(m["hold_max"], 9.0)
                self.assertLessEqual(m["all_max"], 9.5)
                self.assertGreater(row["stage1_plate_peak_v"], paired[uid]["stage1_plate_peak_v"])
                self.assertGreater(row["tap_peak_v"], paired[uid]["tap_peak_v"])
        # the nine corners hold the band on the candidate and miss it at one on the landed circuit
        self.assertEqual(sum(m["measurements"]["hold_min"] < 8.0 for m in control.values()), 1)
        missing, base = corners["load-ff_125c"]["measurements"], control["control-ff_125c"]["measurements"]
        self.assertGreater(missing["hold_min"] - base["hold_min"], 0.1)
        for corner in ("low_line", "release"):
            self.assertLess(abs(corners[f"load-{corner}"]["measurements"]["hold_min"]
                                - paired[f"load-{corner}"]["measurements"]["hold_min"]), 0.005, corner)
        # the higher tap level takes the stage-1 plates over the 6.0 V class at `fs`, -40 C
        crossing = [uid for uid, row in corners.items() if row["reverse_failures"]]
        self.assertEqual(crossing, ["load-fs_m40c"])
        failures = corners["load-fs_m40c"]["reverse_failures"]
        self.assertEqual(len(failures), corners["load-fs_m40c"]["reverse_exceedances"])
        self.assertEqual([(e["instance"], e["metric"], e["model"], e["bound_v"]) for e in failures],
                         [("xdut.xm296", "gb", "nfet_06v0", 6.0), ("xdut.xm297", "gb", "nfet_06v0", 6.0),
                          ("xdut.xm298", "db", "nfet_06v0", 6.0), ("xdut.xm299", "db", "nfet_06v0", 6.0)])
        self.assertAlmostEqual(failures[0]["value_v"], corners["load-fs_m40c"]["stage1_plate_peak_v"], places=9)
        self.assertGreater(failures[0]["value_v"], 6.1)
        self.assertLess(6.0 - paired["load-fs_m40c"]["stage1_plate_peak_v"], 0.05)
        for uid in ("load-high_hot", "load-ff_125c", "load-ff_25c", "load-sf_m40c"):
            self.assertLess(6.0 - corners[uid]["stage1_plate_peak_v"], 0.06, uid)
        for uid in ("load-low_line", "load-release"):
            self.assertLess(abs(corners[uid]["stage1_plate_peak_v"] - paired[uid]["stage1_plate_peak_v"]), 0.005, uid)

    def test_the_records_name_the_choice_its_cost_and_what_remains(self):
        selection = (ROOT / "design/topology-selection-hv.md").read_text()
        heading = "## Stage-1 shunt repair: the EE choice (issue #271)"
        self.assertEqual(selection.count(heading), 1)
        section = " ".join(selection.split(heading, 1)[1].split())
        for phrase in ("**measured, not adopted as staged.**", "it fails the stress check it was staged for",
                       "A topology that meets the output by exceeding a rating is a failing result",
                       "What follows for the choice", "What remains before any repair lands"):
            self.assertIn(phrase, section)
        corners = self.corners["corners"]
        missing = f"{corners['load-ff_125c']['measurements']['hold_min']:.5f}–{corners['load-ff_125c']['measurements']['hold_max']:.5f}"
        for text in (section, SPEC.read_text(), (CANDIDATE / "README.md").read_text()):
            self.assertIn(missing, text)
            self.assertIn(f"{self.sweep['summary']['six_v_max_v']:.5f}", text)
        spec = " ".join(SPEC.read_text().split())
        self.assertIn("its repair is not on the GDS", spec)
        self.assertIn("(../layout/hv/experiments/shunt-knee/README.md)", spec)
        self.assertIn("staged outside the committed macro", spec)
        readme = (CANDIDATE / "README.md").read_text()
        for name in ("corners", "control"):
            for uid, row in self.corners[name].items():
                with self.subTest(unit=uid):
                    m = row["measurements"]
                    self.assertIn(f"{m['hold_min']:.5f}–{m['hold_max']:.5f}", readme)
                    self.assertIn(f"{row['stage1_plate_peak_v']:.5f}", readme)
        for phrase in ("the stress check it was staged for does not pass", "Nothing here is landed",
                       "No routed capacitance was extracted for the candidate", "No other repair circuit is measured"):
            self.assertIn(phrase, readme)
        self.assertIn("experiments/shunt-knee/README.md", (HV / "README.md").read_text())

    def test_the_design_record_leaves_the_call_to_the_ee_and_the_design_as_it_stands(self):
        """The operator ruling of 2026-12-21: the `knee`-against-`diode` call is the EE's, so the record states it and chooses nothing."""
        selection = (ROOT / "design/topology-selection-hv.md").read_text()
        heading = "### The call stays open: `knee` against `diode` (2026-12-21)"
        self.assertEqual(selection.count(heading), 1)
        call = " ".join(selection.split(heading, 1)[1].split("\n### ", 1)[0].split())
        for phrase in ("records the call and chooses nothing", "build to the current spec",
                       "rather than choosing it", "PR #328", "issues/271#issuecomment-7915963187",
                       "the intermediate shunt at 35:10 and the output divider at 60:10",
                       "`knee`: raise the tap's level", "`diode`: keep 35:10 and add drive",
                       "35:10 to 36:10", "60:10 to 62:10", "from 8.5 V to 8.7 V",
                       "What does not wait for the call"):
            self.assertIn(phrase, call)
        self.assertIn(f"{self.sweep['summary']['six_v_max_v']:.5f}", call)
        probes = " ".join((HV / "probes/shunt-repair/README.md").read_text().split())
        macro = " ".join((HV / "experiments/shunt-repair/README.md").read_text().split())
        for figure, record in (("8.14209–8.40386", probes), ("5.93841", probes), ("5.84188", macro)):
            self.assertIn(figure, call)
            self.assertIn(figure, record)
        stage1 = " ".join(selection.split("## Stage-1 shunt repair: the EE choice (issue #271)", 1)[1].split())
        for verdict in ("is the one to land", "Landing-ready"):
            self.assertNotIn(verdict, stage1)
        (pinned,) = re.findall(r"netlist \(`([0-9a-f]{12})…`\)", call)
        self.assertTrue(sha256((DESIGN / "charge_pump_hv.spice").read_bytes()).hexdigest().startswith(pinned))

    def test_the_ruling_for_the_diode_circuit_is_recorded_after_the_open_call_and_moves_no_bound(self):
        """The operator ruling of 2026-12-22 answers the open call. It chooses the circuit and sets a condition; the
        committed design keeps the 60:10 divider until the swap, and the spec change is a record of its own."""
        selection = (ROOT / "design/topology-selection-hv.md").read_text()
        heading = "### The operator chooses `diode` (2026-12-22)"
        self.assertEqual(selection.count(heading), 1)
        self.assertLess(selection.index("### The call stays open: `knee` against `diode` (2026-12-21)"),
                        selection.index(heading))
        ruling = " ".join(selection.split(heading, 1)[1].split())
        record = json.loads((HV / "experiments/shunt-repair/record.json").read_text())
        for phrase in ("issues/271#issuecomment-7983358050", "must still show the fast-hot corner on its own extraction",
                       "The swap is still one step, and it has not been made", f"`{record['netlist_sha256'][:12]}…`",
                       f"`{record['gds_sha256'][:12]}…`", "(../spec/0006-hv-output-divider.md)"):
            self.assertIn(phrase, ruling)
        divider = " ".join((ROOT / "spec/0006-hv-output-divider.md").read_text().split())
        for phrase in ("Status: proposed", "issues/271#issuecomment-7983358050", "**no bound**",
                       "both the EE review and the market review apply", "It does not ratify this record",
                       "62:10 divider, ideal balance at 7.2 × `ref`", "`hv-variant.md` is not edited here"):
            self.assertIn(phrase, divider)
        self.assertIn("| [0006 — HV output divider](0006-hv-output-divider.md) | proposed |",
                      (ROOT / "spec/README.md").read_text())
        # what the record amends is still what the spec and the committed netlist say
        self.assertIn("60:10 divider, ideal balance at 7 × ref", (ROOT / "spec/hv-variant.md").read_text())
        self.assertIn("60:10 squares", (DESIGN / "charge_pump_hv.spice").read_text())
        self.assertIn("62:10 squares", (HV / "probes/shunt-repair/repair.spice").read_text())

    def test_the_divider_record_quotes_the_archived_measurements(self):
        """Each hold and maximum of the 0006 table is the archived 24 us figure at 60:10 (`candidate`) and 62:10."""
        divider = (ROOT / "spec/0006-hv-output-divider.md").read_text().replace("**", "")
        probe = HV / "probes/shunt-repair"
        former, moved = (json.loads((probe / name / "measurements.json").read_text())["results"]
                         for name in ("results-candidate", "results"))
        for corner, label in (("ff_125c", "`ff`, 125 °C, 3.63 V"), ("low_line", "`low_line`"),
                              ("high_cold", "`high_cold`"), ("fs_m40c", "`fs`, −40 °C, 3.63 V")):
            old, new = (results[f"load-{corner}-{name}"]["measurements"]
                        for results, name in ((former, "candidate"), (moved, "repair")))
            self.assertIn(f"| {label} | {old['hold_min']:.5f}–{old['hold_max']:.5f} "
                          f"| {new['hold_min']:.5f}–{new['hold_max']:.5f} | {new['all_max']:.5f} |", divider)
        probes = [row["measurements"] for row in json.loads((probe / "probes/measurements.json").read_text())["probes"]
                  if row["circuit"] == "repair"]
        self.assertIn(f"{max(row.get('hold_max', 0) for row in probes):.5f} V at `release`", divider)
        self.assertAlmostEqual(max(row["outmax_all"] for row in probes), 9.0486, places=4)

class DecisionRecord(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = SPEC.read_text()

    def test_the_record_stays_proposed_with_d3_beside_d1_and_d2(self):
        spec = " ".join(self.spec.split())
        self.assertIn("Status: proposed", spec)
        self.assertIn("| [0004 — HV stress-screen and output-row corner set](0004-hv-stress-screen-corners.md) | proposed |",
                      (ROOT / "spec/README.md").read_text())
        self.assertNotIn("{{", spec)
        self.assertIn("**changes spec rows and no bound**", spec)
        self.assertIn("| proposed |", spec)
        self.assertNotIn("| ratified |", spec.lower())
        self.assertRegex(spec, r"\| D3 \| The output rows — HV2, HV3, HV5 and HV7 in \[`hv-variant\.md`\]\(hv-variant\.md\) — "
                               r"screen the same nine corners\. No output-row claim covers fewer\.")
        self.assertIn("D1, D2 and D3 are ratified separately or together by marking their rows.", spec)
        self.assertIn("- **HV4 and HV8 keep their five sentinels.**", spec)
        self.assertNotIn("HV2–HV5, HV7 and HV8 keep their five sentinels", spec)

    def test_d3_table_identifies_the_eight_unit_study_at_the_added_corners(self):
        study = json.loads((SCREEN / "results/measurements.json").read_text())
        provenance = bench().screen.input_hashes()
        self.assertEqual(study["gds_sha256"], provenance["gds_sha256"])
        self.assertEqual(study["device_and_capacitance_netlist_sha256"]["bypass8"],
                         provenance["device_and_capacitance_netlist_sha256"]["bypass8"])
        spec = " ".join(self.spec.split())
        for corner in ADDED:
            measurements = study["results"][f"load-{corner}-bypass8"]["measurements"]
            verdict = "pass" if 8.0 <= measurements["hold_min"] <= measurements["hold_max"] <= 9.0 else "**FAIL**"
            row = (f"| {label(corner)} | {measurements['hold_min']:.5f}–{measurements['hold_max']:.5f} "
                   f"| {measurements['settled_min']:.5f}–{measurements['settled_max']:.5f} | {verdict} "
                   f"| {measurements['all_max']:.5f} | {'pass' if measurements['all_max'] <= 9.5 else '**FAIL**'} |")
            with self.subTest(corner=corner):
                self.assertIn(row, spec)
        self.assertIn("earlier eight-unit bypass study", spec)
        self.assertIn("its own four 24 µs HV2 and HV3 baselines on the unmodified landed extraction", spec)
        self.assertNotIn("remain unmeasured", spec)
        self.assertIn(provenance["gds_sha256"][:8], spec)
        self.assertIn(provenance["device_and_capacitance_netlist_sha256"]["bypass8"][:8], spec)
        self.assertIn("the stage-1 shunt draws 1.3 mA at that corner", spec)
        self.assertIn("its repair is not on the GDS", spec)


class Record(unittest.TestCase):
    """The fleet record of the two repair circuits at the missing corner, and the README that quotes it."""

    @classmethod
    def setUpClass(cls):
        cls.bench = bench()
        cls.rows = repaired("knee")

    def test_the_archived_logs_replay_against_the_gds_circuits_decks_and_logs(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.bench.check()
        self.assertIn("Verified 2 routed simulations against the GDS, model, decks and logs.", out.getvalue())

    def fleet_runs(self, root):
        """The two repair circuits' fleet runs, laid out from the committed logs as the fleet writes one."""
        bench, committed = self.bench, KNEE / "results"
        runs = {}
        for name in bench.VARIANTS:
            runs[name] = fleet_run(root / name, [f"load-{MISSING}-{name}"], bench.circuit_text(name),
                                   lambda uid: bench.deck(uid.removeprefix("load-").removesuffix(f"-{name}"), name),
                                   lambda uid: gzip.decompress((committed / f"{uid}.log.gz").read_bytes()))
        return runs

    def test_the_collector_publishes_through_the_routed_bench_s_writer_and_rebuilds_the_committed_archive(self):
        """The shared writer rebuilds the committed fleet record: its document and both logs once decompressed."""
        committed = KNEE / "results"
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            root = Path(tmp)
            rebuilt = root / "rebuilt"
            self.bench.collect(self.fleet_runs(root), rebuilt)
            self.assertEqual({p.name for p in rebuilt.iterdir()}, {p.name for p in committed.iterdir()})
            self.assertEqual((rebuilt / "measurements.json").read_bytes(), (committed / "measurements.json").read_bytes())
            self.assertEqual({p.name: gzip.decompress(p.read_bytes()) for p in rebuilt.glob("*.log.gz")},
                             {p.name: gzip.decompress(p.read_bytes()) for p in committed.glob("*.log.gz")})

    def test_a_staged_document_the_standalone_check_rejects_is_not_published(self):
        """With only the engine of the staged `measurements.json` changed, the collector refuses before the rename
        and publishes nothing."""
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            root = Path(tmp)
            runs = self.fleet_runs(root)
            with altered_engine(self.bench, "ngspice 46"):
                output = root / "collected"
                with self.assertRaisesRegex(ValueError, "recorded inputs or case list differ"):
                    self.bench.collect(runs, output)
                self.assertFalse(output.exists(), "a rejected collection published its directory")

    def test_the_collector_reads_its_runs_through_the_routed_bench_s_filter(self):
        """`read_run` skips a known unit that did not pass, and refuses a unit of the other repair circuit however
        it ran, and a local run (issue #354)."""
        with tempfile.TemporaryDirectory() as tmp:
            run = self.fleet_runs(Path(tmp))["knee"]
            assert_reads_through_filter(self, lambda run: self.bench.read_run(run, "knee"), run,
                                        {"id": f"load-{MISSING}-diode"})

    def test_each_repair_circuit_is_bound_to_the_land_circuit_and_the_gds(self):
        bench, rows = self.bench, self.rows
        self.landed = gzip.decompress(bench.LANDED.read_bytes())
        self.assertEqual(set(rows), {f"load-{MISSING}-diode", f"load-{MISSING}-knee"})
        document = json.loads((KNEE / "results/measurements.json").read_text())
        self.assertEqual(document["landed_device_and_capacitance_netlist_sha256"], sha256(self.landed).hexdigest())
        for name in bench.VARIANTS:
            self.assertEqual(document["device_and_capacitance_netlist_sha256"][name],
                             sha256(bench.circuit_text(name)).hexdigest())
        self.assertEqual(document["gds_sha256"],
                         json.loads((bench.LANDED.with_name("measurements.json")).read_text())["gds_sha256"])

    def test_the_readme_identifies_the_extraction_for_each_baseline(self):
        receipts = self.bench.routed.input_hashes()
        sentinels = json.loads((KNEE.parent / "routed-corners/results/measurements.json").read_text())
        for key, digest in receipts.items():
            self.assertEqual(sentinels[key], digest)
            self.assertIn(digest[:8], SPEC.read_text())
        readme = (KNEE / "README.md").read_text()
        study = json.loads((SCREEN / "results/measurements.json").read_text())
        for corner in self.bench.screen.SCREENED:
            if corner in ADDED:
                source = f"{label(corner)} | study, eight units"
                row = study["results"][f"load-{corner}-bypass8"]
            else:
                source = f"`{corner}` | landed"
                row = sentinels["results"][f"load-{corner}"]
            m = row["measurements"]
            self.assertIn(f"| {source} | {m['hold_min']:.5f}–{m['hold_max']:.5f} |", readme)

    def test_the_decision_record_quotes_both_repair_circuits(self):
        spec = " ".join(SPEC.read_text().split())
        for uid, row in sorted(self.rows.items()):
            m = row["measurements"]
            with self.subTest(unit=uid):
                self.assertIn(f"{label(MISSING)}", spec)
                self.assertIn(f"{m['hold_min']:.5f}–{m['hold_max']:.5f} V", spec)
        diode = self.rows[f"load-{MISSING}-diode"]["measurements"]
        self.assertLess(diode["hold_min"], 8.0)
        self.assertIn(f"still misses it by {1000 * (8.0 - diode['hold_min']):.1f} mV", spec)
        self.assertGreaterEqual(self.rows[f"load-{MISSING}-knee"]["measurements"]["hold_min"], 8.0)
        self.assertIn("this record claims no repaired figure", spec)
        for uid, row in self.rows.items():
            self.assertEqual(row["reverse_exceedances"], 0, uid)

    def test_the_decision_record_quotes_the_tap_s_maximum(self):
        spec = " ".join(SPEC.read_text().split())

        def tap_max(name, path):
            pairs = self.bench.screen.pairs(8) if name == "study" else self.bench.pairs(name)
            raw = gzip.decompress(path.read_bytes()).decode()
            return pairs.extrema(self.bench.compare.read_measurements(raw, pairs.keys))[("xdut.v1", "0")][1]

        for name, path in (("study", SCREEN / "results" / f"load-{MISSING}-bypass8.log.gz"),
                           *[(name, KNEE / "results" / f"load-{MISSING}-{name}.log.gz") for name in self.bench.VARIANTS]):
            with self.subTest(circuit=name):
                self.assertIn(f"{tap_max(name, path):.5f} V", spec)
        self.assertLess(max(tap_max(name, KNEE / "results" / f"load-{MISSING}-{name}.log.gz") for name in self.bench.VARIANTS), 6.0)

    def test_the_readme_quotes_each_repair_circuit_s_hold(self):
        readme = (KNEE / "README.md").read_text()
        for uid, row in sorted(self.rows.items()):
            m = row["measurements"]
            with self.subTest(unit=uid):
                self.assertIn(f"{m['hold_min']:.5f}–{m['hold_max']:.5f}", readme)
                self.assertIn(f"{m['settled_min']:.5f}–{m['settled_max']:.5f}", readme)
                self.assertIn(f"{row['reverse_exceedances']} on `{uid.rsplit('-', 1)[1]}`", readme)


class Probes(unittest.TestCase):
    """The local probes: the trace ammeters on the landed circuit and the repair circuits at every corner."""

    @classmethod
    def setUpClass(cls):
        cls.bench = bench()
        cls.document = json.loads((KNEE / "probes/measurements.json").read_text())
        cls.rows = {row["id"]: row for row in cls.document["probes"]}

    def test_the_archived_probes_replay_against_their_circuits_and_decks(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.bench.check_probes()
        self.assertIn(f"Verified {len(self.rows)} local probes against the circuits, decks and logs.", out.getvalue())

    def test_mixed_concurrent_decks_match_serial_and_preserve_routed_inputs(self):
        bench = self.bench
        plan = bench.plan_of(["landed+ammeters@ff_125c", "knee@ff_125c"])
        expected = [bench.probe_deck(*item) for item in plan]
        self.assertNotEqual(*expected)
        inputs = bench.routed.NETLIST, bench.routed.INVENTORY
        original = bench.routed.circuit_pairs
        both_workers = threading.Barrier(2)

        def interleave(netlist, inventory):
            both_workers.wait(timeout=5)
            self.assertEqual((bench.routed.NETLIST, bench.routed.INVENTORY), inputs)
            return original(netlist, inventory)

        with patch.object(bench.routed, "circuit_pairs", interleave), ThreadPoolExecutor(max_workers=2) as pool:
            actual = list(pool.map(lambda item: bench.probe_deck(*item), plan))
        self.assertEqual(actual, expected)
        self.assertEqual((bench.routed.NETLIST, bench.routed.INVENTORY), inputs)

    def test_collector_and_replay_reject_swapped_logs_even_with_matching_record_hashes(self):
        bench = self.bench
        target = bench.probe_id(bench.point(MISSING), "knee", False)

        def archived(uid, suffix):
            return gzip.decompress((KNEE / "probes" / f"{uid}.{suffix}.gz").read_bytes())

        for wrong_item in ("knee@high_cold", "diode@ff_125c", "landed+ammeters@ff_125c"):
            point, variant, ammeters = bench.plan_of([wrong_item])[0]
            wrong = bench.probe_id(point, variant, ammeters)
            raw = archived(wrong, "log")
            with self.subTest(wrong=wrong), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                folder = root / target
                folder.mkdir()
                for dest, suffix in (("deck.cir", "cir"), ("charge_pump_hv.spice", "spice")):
                    (folder / dest).write_bytes(archived(target, suffix))
                (folder / "log.txt").write_bytes(raw)
                with self.assertRaisesRegex(ValueError, "legacy probe log"):
                    bench.collect_probes_folders([folder], root / "collected")
                self.assertFalse((root / "collected").exists())

                for suffix in ("cir", "spice", "log"):
                    blob = raw if suffix == "log" else archived(target, suffix)
                    (root / f"{target}.{suffix}.gz").write_bytes(gzip.compress(blob))
                row = {**self.rows[target], "log_sha256": sha256(raw).hexdigest(),
                       "measurements": self.rows[wrong]["measurements"]}
                (root / "measurements.json").write_text(json.dumps({**self.document, "probes": [row]}) + "\n")
                with self.assertRaisesRegex(ValueError, "legacy probe log"):
                    bench.check_probes(root)

    def probe_folders(self, root):
        """The committed probes as the probe command writes them: one folder per probe under `root`."""
        committed = KNEE / "probes"
        folders = []
        for row in self.document["probes"]:
            folder = root / row["id"]
            folder.mkdir()
            for dest, suffix in (("deck.cir", "cir"), ("charge_pump_hv.spice", "spice"), ("log.txt", "log")):
                (folder / dest).write_bytes(gzip.decompress((committed / f"{row['id']}.{suffix}.gz").read_bytes()))
            folders.append(folder)
        return folders

    def test_the_binder_publishes_through_the_routed_bench_s_writer_and_rebuilds_the_committed_archive(self):
        """The shared writer rebuilds the committed probes at a string destination."""
        bench = self.bench
        committed = KNEE / "probes"
        calls = []
        writer = bench.routed.publish_files

        def recorded(output, files, document, verify=None):
            calls.append(sorted(files))
            return writer(output, files, document, verify)

        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            root = Path(tmp)
            folders = self.probe_folders(root)
            with patch.object(bench.routed, "publish_files", recorded):
                bench.collect_probes_folders(folders, str(root / "rebuilt"))
            self.assertEqual(calls, [sorted(p.name for p in committed.glob("*.gz"))])
            rebuilt = root / "rebuilt"
            self.assertEqual({p.name for p in rebuilt.iterdir()}, {p.name for p in committed.iterdir()})
            # CI uses Linux CPython 3.12. Other runtimes can write a different gzip OS header.
            exact_gzip = (
                sys.platform == "linux" and sys.implementation.name == "cpython" and sys.version_info[:2] == (3, 12)
            )
            for path in committed.iterdir():
                with self.subTest(file=path.name):
                    expected = path.read_bytes()
                    actual = (rebuilt / path.name).read_bytes()
                    if path.suffix == ".gz" and not exact_gzip:
                        expected = gzip.decompress(expected)
                        actual = gzip.decompress(actual)
                    self.assertEqual(actual, expected)

    def test_a_staged_document_the_standalone_check_rejects_is_not_published(self):
        """With only the engine of the staged `measurements.json` changed, the binder refuses before the rename and
        publishes nothing."""
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            root = Path(tmp)
            folders = self.probe_folders(root)
            with altered_engine(self.bench, "ngspice 46"):
                output = root / "collected"
                with self.assertRaisesRegex(ValueError, "recorded inputs or probe list differ"):
                    self.bench.collect_probes_folders(folders, output)
                self.assertFalse(output.exists(), "a rejected collection published its directory")

    def test_the_log_publisher_keys_its_logs_and_takes_a_str_destination_like_the_writer(self):
        """`publish` keeps its signature: each log is written as `<uid>.log.gz` beside the document, under a `str`
        destination as under a `Path`."""
        bench = self.bench
        with tempfile.TemporaryDirectory() as tmp:
            bench.routed.publish(tmp + "/logs", {"a": b"first", "b": b"second"}, "{}\n")
            published = {p.name: p.read_bytes() for p in Path(tmp, "logs").iterdir()}
        self.assertEqual(sorted(published), ["a.log.gz", "b.log.gz", "measurements.json"])
        self.assertEqual({name: gzip.decompress(blob) for name, blob in published.items() if name != "measurements.json"},
                         {"a.log.gz": b"first", "b.log.gz": b"second"})

    def test_new_simulator_titles_bind_point_variant_and_instrumentation(self):
        bench = self.bench
        point = bench.point(MISSING)
        # Use an original log's measurement lines with the title a new deck emits.
        uid = bench.probe_id(point, "knee", False)
        raw = gzip.decompress((KNEE / "probes" / f"{uid}.log.gz").read_bytes())
        deck = bench.probe_deck(point, "knee").encode()
        circuit = bench.circuit_text("knee")
        for item in ("knee@ff_125c", "diode@ff_125c", "knee+ammeters@ff_125c", "knee@high_cold"):
            other = bench.probe_deck(*bench.plan_of([item])[0]).splitlines()[0].lower().encode()
            log = re.sub(rb"(?m)^Circuit: .*", b"Circuit: " + other, raw)
            with self.subTest(item=item):
                if item == "knee@ff_125c":
                    self.assertEqual(bench.verified_probe(point, "knee", False, circuit, deck, log),
                                     self.rows[uid]["measurements"])
                else:
                    with self.assertRaisesRegex(ValueError, "identity"):
                        bench.verified_probe(point, "knee", False, circuit, deck, log)

    def test_the_landed_shunt_takes_more_than_the_upper_stages_receive_at_the_missing_corner(self):
        bench = self.bench
        trace = self.rows[bench.probe_id(bench.point(MISSING), "landed", True)]["measurements"]
        hold = f"{trace['hold_min']:.5f}–{trace['hold_max']:.5f} V"
        for path in (KNEE / "README.md", HV / "README.md", SPEC):
            self.assertIn(hold, path.read_text(), path)
        self.assertLess(trace["settled_min"], 8.0)
        self.assertGreater(trace["shunt1_avg"], 2 * abs(trace["stage2_avg"]))
        self.assertLess(trace["shunt2_avg"], 0.1 * abs(trace["stage2_avg"]))
        # 4.5 x the 1.204 V reference of the probe's initial solution: the level the shunt is meant to hold.
        self.assertLess(trace["settled_v1_max"], 5.42)
        slow = self.rows[bench.probe_id(bench.compare.Point("sf", "ff", "ff", "ff", 125, 3.63), "landed", True)]["measurements"]
        self.assertGreater(slow["settled_min"], trace["settled_min"])
        self.assertLess(slow["shunt1_avg"], trace["shunt1_avg"])
        for row in self.rows.values():
            if "knee" in row["circuit"] or row["circuit"] == "diode":
                self.assertNotIn("shunt1_avg", row["measurements"])

    def test_the_readme_quotes_every_probe(self):
        readme = (KNEE / "README.md").read_text()
        for row in self.rows.values():
            m = row["measurements"]
            with self.subTest(probe=row["id"]):
                self.assertIn(f"{m['hold_min']:.5f}–{m['hold_max']:.5f}", readme)
        trace = self.rows[self.bench.probe_id(self.bench.point(MISSING), "landed", True)]["measurements"]
        self.assertIn(f"{trace['shunt1_avg'] * 1000:.2f} mA", readme)
        self.assertIn(f"the same {abs(trace['stage2_avg']) * 1000:.2f} mA", readme)


if __name__ == "__main__":
    unittest.main()
