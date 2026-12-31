"""Bind the HV quarter-slot precheck record, marker table, README Layout section and shared shuttle pin."""

from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
HV = ROOT / "layout" / "hv"
PRECHECK = HV / "precheck"
#: The macro revision the die records are checked against, frozen when issue #425 grew the reference bypass.
RECORDED = HV / "probes/bypass8-west-vout"
sys.path.insert(0, str(ROOT))
from layout.hv import shuttle_pin, verify  # noqa: E402
from sim.tests.support import load  # noqa: E402

compare_markers = load("hv_precheck_compare_markers", PRECHECK / "compare_markers.py")
run_precheck = load("hv_precheck_run_precheck", PRECHECK / "run_precheck.py")
verify_lvs = load("hv_precheck_verify_lvs", PRECHECK / "verify_lvs.py")


def _file_sha256(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


DEVICE_RATINGS_V = {"nfet_03v3": 3.63, "pfet_03v3": 3.63, "nfet_06v0": 6.0, "pfet_06v0": 6.0}


def _reference_elements():
    """Return (line, tokens) of every element inside the CHARGE_PUMP_HV subcircuit."""
    elements = []
    inside = False
    for number, line in enumerate(
        verify_lvs.FOUNDRY_REF.read_text().splitlines(), start=1
    ):
        if line.startswith(".subckt CHARGE_PUMP_HV "):
            inside = True
        elif inside and line.startswith(".ends"):
            break
        elif inside and line[0] in "MRCQ":
            elements.append((number, line.split()))
    return elements


def _reference_devices(net):
    """Return the MOS devices of CHARGE_PUMP_HV with a terminal on `net`."""
    return [
        {
            "instance": tokens[0],
            "line": number,
            "model": tokens[5],
            "terminals": dict(zip("dgsb", tokens[1:5])),
        }
        for number, tokens in _reference_elements()
        if tokens[0][0] == "M" and net in tokens[1:5]
    ]


class QuarterSlotPrecheckRecord(unittest.TestCase):
    def setUp(self):
        self.results = json.loads((PRECHECK / "results.json").read_text())
        self.hv_record = json.loads((RECORDED / "record.json").read_text())
        self.hv_verification = json.loads((RECORDED / "verification.json").read_text())
        self.deck_cmp = json.loads((HV / "deck-comparison.json").read_text())
        self.earlier_record = json.loads((HV / "probes/north-vout/record.json").read_text())

    def test_pinned_hashes_match_committed_streams_and_block_records(self):
        """The precheck ran on the stream before issue #374 moved vout to the west edge, probes/north-vout; the
        shuttle image and the published deck rules are the block records' own."""
        self.assertEqual(
            self.results["shuttle_image"], self.hv_verification["shuttle_image"]
        )
        self.assertEqual(
            self.results["shuttle_pdk"], self.hv_verification["shuttle_pdk"]
        )
        self.assertEqual(
            self.results["rule_file_sha256"]["comp.rb"],
            self.deck_cmp["rule_file_sha256"]["comp.rb"]["published"],
        )
        self.assertEqual(
            self.results["rule_file_sha256"]["ldnmos.rb"],
            self.deck_cmp["rule_file_sha256"]["ldnmos.rb"]["published"],
        )
        self.assertEqual(
            self.results["placement"]["pump_gds_sha256"],
            _file_sha256(HV / "probes/north-vout/charge_pump_hv.gds"),
        )
        self.assertEqual(
            self.results["placement"]["pump_gds_sha256"],
            json.loads((HV / "probes/north-vout/record.json").read_text())["gds_sha256"],
        )
        self.assertNotEqual(self.results["placement"]["pump_gds_sha256"], self.hv_record["gds_sha256"])
        compose_record = json.loads((PRECHECK / run_precheck.COMPOSE_RECORD).read_text())
        die = PRECHECK / "charge_pump_hv_quarter.oas"
        self.assertEqual(compose_record["output"], die.name)
        self.assertEqual(compose_record["output_sha256"], _file_sha256(die))
        self.assertEqual(compose_record["output_bytes"], die.stat().st_size)
        self.assertEqual(
            compose_record["pump_gds_sha256"],
            self.results["placement"]["pump_gds_sha256"],
        )
        for stream_name in ("charge_pump_hv_quarter.oas", "frame_only.oas"):
            stream = PRECHECK / stream_name
            run = self.results["runs"][stream_name]
            self.assertEqual(run["input_sha256"], _file_sha256(stream))
            self.assertEqual(run["input_bytes"], stream.stat().st_size)

    def test_placement_fits_slot_0p5x0p5_core_with_verified_clearances(self):
        p = self.results["placement"]
        self.assertEqual(p["top_cell"], "charge_pump_hv_quarter")
        self.assertEqual(p["macro_cell"], self.hv_record["cell"])
        self.assertEqual(p["die_extent_um"], [0.0, 0.0, 1936.0, 2531.0])
        self.assertEqual(p["core_area_um"], [442.0, 442.0, 1494.0, 2089.0])

        ox, oy, ow, oh = self.earlier_record["outline_xywh_um"]
        dx = p["placement_transform"]["dx_um"]
        dy = p["placement_transform"]["dy_um"]
        expected_extent = [
            round(ox + dx, 4),
            round(oy + dy, 4),
            round(ox + ow + dx, 4),
            round(oy + oh + dy, 4),
        ]
        self.assertEqual(p["placed_macro_extent_um"], expected_extent)

        cx0, cy0, cx1, cy1 = p["core_area_um"]
        x0, y0, x1, y1 = p["placed_macro_extent_um"]
        self.assertGreater(x0, cx0)
        self.assertGreater(y0, cy0)
        self.assertLess(x1, cx1)
        self.assertLess(y1, cy1)
        self.assertEqual(
            p["core_clearances_um"],
            {
                "left": round(x0 - cx0, 4),
                "right": round(cx1 - x1, 4),
                "bottom": round(y0 - cy0, 4),
                "top": round(cy1 - y1, 4),
            },
        )
        self.assertEqual(p["xor_layers_checked"], 29)
        self.assertEqual(p["xor_diff_polygons"], 0)
        self.assertEqual(p["frame_overlap_layers"], [])

    def test_committed_report_reproduces_its_placement_from_the_composer_record(self):
        die = PRECHECK / "charge_pump_hv_quarter.oas"
        placement = run_precheck.read_placement(
            PRECHECK / run_precheck.COMPOSE_RECORD, die.name, _file_sha256(die)
        )
        self.assertEqual(
            json.dumps({**self.results, "placement": placement}, indent=2) + "\n",
            (PRECHECK / "results.json").read_text(),
        )
        self.assertEqual(placement, self.results["placement"])

    def test_composer_reads_the_archived_macro_and_replays_the_committed_die(self):
        """The composer opens the archived north-port macro, probes/north-vout, and not the live macro, and from the
        committed frame its command line reproduces the committed die and record byte for byte."""
        compose_die = load("hv_precheck_compose_die", PRECHECK / "compose_die.py")
        archived = HV / "probes/north-vout/charge_pump_hv.gds"
        self.assertEqual(compose_die.PUMP_GDS, archived)
        self.assertEqual(compose_die.PUMP_GDS_SHA256, _file_sha256(archived))
        self.assertEqual(compose_die.PUMP_GDS_SHA256, self.results["placement"]["pump_gds_sha256"])
        with tempfile.TemporaryDirectory() as temp:
            die = Path(temp) / run_precheck.DIE_INPUT
            argv = [str(PRECHECK / "compose_die.py"), str(PRECHECK / run_precheck.FRAME_INPUT), str(die)]
            with patch.object(sys, "argv", argv), redirect_stdout(StringIO()) as output:
                compose_die.main()
            self.assertEqual(output.getvalue().encode(), (PRECHECK / run_precheck.COMPOSE_RECORD).read_bytes())
            self.assertEqual(die.read_bytes(), (PRECHECK / run_precheck.DIE_INPUT).read_bytes())

    def test_full_die_klayout_drc_matches_block_counts_with_zero_frame_interactions(self):
        die_run = self.results["runs"]["charge_pump_hv_quarter.oas"]
        frame_run = self.results["runs"]["frame_only.oas"]

        self.assertEqual(die_run["metrics"]["klayout__zero_area_polygons__count"], 0)
        self.assertEqual(die_run["metrics"]["klayout__antenna_error__count"], 0)
        self.assertEqual(frame_run["metrics"]["klayout__zero_area_polygons__count"], 0)
        self.assertEqual(frame_run["metrics"]["klayout__antenna_error__count"], 0)
        self.assertEqual(frame_run["metrics"]["klayout__drc_error__count"], 0)
        self.assertEqual(frame_run["metrics"]["magic__drc_error__count"], 0)

        self.assertEqual(
            die_run["rule_counts"]["klayout_drc"],
            self.hv_verification["native_drc"]["rule_counts"],
        )
        self.assertEqual(
            die_run["metrics"]["klayout__drc_error__count"],
            self.hv_verification["native_drc"]["markers"],
        )
        self.assertEqual(
            self.results["attribution"]["klayout_drc"],
            [
                {"rule": "DF.13_MV", "cell": "PFET_10V0_ASYM_PAIR_W40_L0P6", "count": 3},
                {"rule": "MDN.17", "cell": "PFET_10V0_ASYM_PAIR_W40_L0P6", "count": 3},
            ],
        )

    def test_markers_tsv_reconciles_with_results_json(self):
        with (PRECHECK / "markers.tsv").open() as f:
            rows = list(csv.DictReader(f, delimiter="\t"))

        self.assertGreater(len(rows), 0)
        die_totals = Counter()
        frame_totals = Counter()
        die_rules = {stage: Counter() for stage in compare_markers.REPORTS}
        frame_rules = {stage: Counter() for stage in compare_markers.REPORTS}
        density_attr = {}

        for row in rows:
            stage = row["stage"]
            rule = row["rule"]
            wp = int(row["with_pump"])
            fo = int(row["frame_only"])
            die_totals[stage] += wp
            frame_totals[stage] += fo
            if wp:
                die_rules[stage][rule] += wp
            if fo:
                frame_rules[stage][rule] += fo
            if stage == "density":
                bucket = density_attr.setdefault(
                    rule, {"shared": 0, "with_pump_only": 0, "frame_only_only": 0}
                )
                shared = min(wp, fo)
                bucket["shared"] += shared
                bucket["with_pump_only"] += wp - shared
                bucket["frame_only_only"] += fo - shared

        metric_map = {
            "density": "klayout__density_error__count",
            "zero_area": "klayout__zero_area_polygons__count",
            "antenna": "klayout__antenna_error__count",
            "magic_drc": "magic__drc_error__count",
            "klayout_drc": "klayout__drc_error__count",
        }
        die_run = self.results["runs"]["charge_pump_hv_quarter.oas"]
        frame_run = self.results["runs"]["frame_only.oas"]
        for stage, metric in metric_map.items():
            self.assertEqual(die_totals[stage], die_run["metrics"][metric], stage)
            self.assertEqual(frame_totals[stage], frame_run["metrics"][metric], stage)
            self.assertEqual(dict(die_rules[stage]), die_run["rule_counts"][stage], stage)
            self.assertEqual(dict(frame_rules[stage]), frame_run["rule_counts"][stage], stage)
        self.assertEqual(density_attr, self.results["attribution"]["density"])

    def test_filled_die_clears_klayout_density(self):
        die_run = self.results["runs"]["charge_pump_hv_quarter.oas"]
        self.assertEqual(die_run["metrics"]["klayout__density_error__count"], 0)
        self.assertEqual(die_run["rule_counts"]["density"], {})
        for rule, counts in self.results["attribution"]["density"].items():
            self.assertEqual(counts["shared"], 0, rule)
            self.assertEqual(counts["with_pump_only"], 0, rule)

    def test_pad_assignment_binds_four_pins_and_leaves_vout_unrouted(self):
        record = json.loads((PRECHECK / "pad_assignment.json").read_text())
        self.assertEqual(
            record["die_oas_sha256"],
            _file_sha256(PRECHECK / "charge_pump_hv_quarter.oas"),
        )
        self.assertEqual(
            record["foundry_reference_sha256"],
            _file_sha256(verify_lvs.FOUNDRY_REF),
        )
        routed = {entry["macro_pin"]: entry for entry in record["routed_pins"]}
        self.assertEqual(set(routed.keys()), {"vdd", "vss", "en", "pgood"})
        self.assertEqual(len({e["slot_pad"] for e in routed.values()}), 4)
        for pin in ("en", "pgood"):
            check = routed[pin]["voltage_domain_check"]
            self.assertTrue(check["stays_within_3p3v_domain_at_pad"], pin)
            devices = check["connected_macro_devices"]
            self.assertGreater(len(devices), 0, pin)
            self.assertEqual(
                [
                    {key: dev[key] for key in ("instance", "line", "model", "terminals")}
                    for dev in devices
                ],
                _reference_devices(pin),
            )
            for dev in devices:
                self.assertEqual(dev["rating_v"], DEVICE_RATINGS_V[dev["model"]])
                self.assertTrue(dev["within_rating"], f"{pin}:{dev['instance']}")
        unrouted = {entry["macro_pin"]: entry for entry in record["unrouted_pins"]}
        self.assertEqual(set(unrouted.keys()), {"vout"})
        self.assertEqual(unrouted["vout"]["status"], "deliberately_unrouted")

    def test_reference_keeps_signal_pins_and_vr_rail_clear_of_hv_nodes(self):
        for number, tokens in _reference_elements():
            nets = set(tokens[1 : 5 if tokens[0][0] == "M" else 4])
            self.assertFalse(
                nets & {"en", "pgood", "vr"} and nets & {"v1", "v2", "vout"},
                f"line {number}: {tokens}",
            )

    def test_macro_pin_boxes_and_routes_derive_from_the_placed_cell(self):
        from klayout import db  # noqa: PLC0415

        die_assembly = load("hv_precheck_die_assembly", PRECHECK / "die_assembly.py")
        layout = db.Layout()
        layout.read(str(PRECHECK / "charge_pump_hv_quarter.oas"))
        top = layout.cell("charge_pump_hv_quarter")
        record = json.loads((PRECHECK / "pad_assignment.json").read_text())
        compose = json.loads((PRECHECK / run_precheck.COMPOSE_RECORD).read_text())

        def um(box):
            return [round(v * layout.dbu, 4) for v in (box.left, box.bottom, box.right, box.top)]

        extent = die_assembly._pump_instance(top).bbox()
        macro_top = extent.top
        self.assertEqual(record["placed_macro_extent_um"], um(extent))
        self.assertEqual(
            record["placed_macro_extent_um"],
            self.results["placement"]["placed_macro_extent_um"],
        )

        pins = die_assembly.macro_pin_boxes(layout, top)
        entries = record["routed_pins"] + record["unrouted_pins"]
        self.assertEqual(set(pins), {entry["macro_pin"] for entry in entries})
        for entry in entries:
            self.assertEqual(um(pins[entry["macro_pin"]]), entry["macro_pin_box_um"])

        plans = {plan["net"]: plan for plan in die_assembly.plan_routes(layout, top)}
        composed = {pin["macro_pin"]: pin for pin in compose["pad_routing"]["routed_pins"]}
        for entry in record["routed_pins"]:
            pin = entry["macro_pin"]
            plan = plans[pin]
            self.assertGreater(plan["m4_jog"].bottom, macro_top, pin)
            self.assertEqual(
                entry["m4_jog_clearance_above_macro_um"],
                round((plan["m4_jog"].bottom - macro_top) * layout.dbu, 4),
                pin,
            )
            for name in ("m4_jog", "m5_south", "m5_north", "m2_bar", "landing_stack"):
                self.assertEqual(um(plan[name]), entry[f"{name}_um"], f"{pin}:{name}")
                self.assertEqual(entry[f"{name}_um"], composed[pin][f"{name}_um"], f"{pin}:{name}")
            self.assertEqual(entry["macro_pin_box_um"], composed[pin]["macro_pin_box_um"])
            self.assertEqual(entry["pad_opening_box_um"], composed[pin]["pad_opening_box_um"])

        route_cell = layout.cell(die_assembly.ROUTE_CELL)
        for layer, info in die_assembly.ROUTE_LAYERS.items():
            drawn = sorted(
                (s.bbox().left, s.bbox().bottom, s.bbox().right, s.bbox().top)
                for s in route_cell.shapes(layout.find_layer(info)).each()
            )
            planned = sorted(
                (box.left, box.bottom, box.right, box.top)
                for plan in plans.values()
                for box in die_assembly.route_shapes(plan, layout.dbu)[layer]
            )
            self.assertEqual(drawn, planned, layer)
        checks = die_assembly.check_routes(list(plans.values()), pins, extent, layout.dbu)
        self.assertEqual(checks["cross_net_violations"], 0)

    def test_full_die_lvs_matches_through_four_pads_with_negative_control(self):
        lvs = json.loads((PRECHECK / "lvs_results.json").read_text())
        self.assertEqual(lvs["shuttle_image"], self.results["shuttle_image"])
        self.assertEqual(
            lvs["die_oas_sha256"],
            _file_sha256(PRECHECK / "charge_pump_hv_quarter.oas"),
        )
        self.assertEqual(
            lvs["foundry_reference_sha256"],
            _file_sha256(verify_lvs.FOUNDRY_REF),
        )
        die = lvs["composed_die"]
        self.assertEqual(die["pump_lvs"]["status"], "match")
        self.assertEqual(die["pump_lvs"]["devices"], {"Match": 549})
        self.assertEqual(len(_reference_elements()), 549)
        self.assertEqual(die["pump_lvs"]["nets"], {"Match": 57})
        self.assertEqual(die["pump_lvs"]["pins"], {"Match": 5})
        self.assertEqual(die["top_level"]["status"], "nomatch")
        self.assertEqual(die["top_level"]["circuit_pair_statuses"], {"Match": 1, "NoMatch": 1})
        self.assertEqual(
            die["macro_pin_to_top_net"],
            {"en": "EN", "pgood": "PGOOD", "vdd": "VDD", "vss": "VSS"},
        )
        self.assertFalse(die["vout_promoted_to_top"])
        self.assertTrue(die["pad_connections_match"])
        neg = lvs["negative_control_en_open"]
        self.assertFalse(neg["pad_connections_match"])
        self.assertFalse(neg["en_connected_to_pad"])

    def test_lvs_runner_wraps_the_archived_schematic_for_the_die(self):
        self.assertEqual(verify_lvs.FOUNDRY_REF, RECORDED / "foundry-reference.spice")
        with tempfile.TemporaryDirectory() as temp:
            wrapper = Path(temp) / "die_reference.spice"
            verify_lvs._write_die_schematic(wrapper)
            reference, top = wrapper.read_text().split("\n.subckt charge_pump_hv_quarter ", maxsplit=1)
        self.assertEqual(reference.rstrip(), verify_lvs.FOUNDRY_REF.read_text().rstrip())
        self.assertEqual(top.splitlines(), [
            "VDD VSS EN PGOOD",
            "XCHARGE_PUMP_HV VDD VSS EN vout_unrouted PGOOD CHARGE_PUMP_HV",
            ".ends",
        ])

    def test_composed_stream_dummy_fill_obeys_agreed_keepouts(self):
        """Bind the #258 Option A fill keepouts directly to the composed OASIS."""
        from klayout import db  # noqa: PLC0415

        die_assembly = load("hv_precheck_die_assembly", PRECHECK / "die_assembly.py")
        layout = db.Layout()
        layout.read(str(PRECHECK / "charge_pump_hv_quarter.oas"))
        top = layout.cell("charge_pump_hv_quarter")
        compose = json.loads((PRECHECK / run_precheck.COMPOSE_RECORD).read_text())

        def layer_region(layer_info):
            idx = layout.find_layer(layer_info)
            if idx is None:
                return db.Region()
            return db.Region(top.begin_shapes_rec(idx))

        def cell_layer_region(cell_name, layer_info):
            idx = layout.find_layer(layer_info)
            region = db.Region()
            if idx is None:
                return region
            for inst in top.each_inst():
                if inst.cell.name == cell_name:
                    region.insert(
                        db.Region(inst.cell.begin_shapes_rec(idx)).transformed(
                            inst.trans
                        )
                    )
            return region

        def um(val):
            return int(round(val / layout.dbu))

        pump_inst = die_assembly._pump_instance(top)
        macro_bbox = db.Region(pump_inst.bbox())
        pad = layer_region(die_assembly.LY_PAD)
        guard_ring_mk = layer_region(die_assembly.LY_GUARD_RING_MK)
        mim_plates = cell_layer_region(die_assembly.PUMP_CELL, db.LayerInfo(75, 0))
        self.assertFalse(mim_plates.is_empty(), "CHARGE_PUMP_HV must carry FuseTop MIM plates")

        fill_specs = [
            ("COMP_FILL", die_assembly.LY_COMP_DUMMY),
            ("POLY2_FILL", die_assembly.LY_POLY2_DUMMY),
            ("METAL1_FILL", die_assembly.LY_M1_DUMMY),
            ("METAL2_FILL", die_assembly.LY_M2_DUMMY),
        ]
        fill_regions = {}
        for cell_name, layer_info in fill_specs:
            tiles = cell_layer_region(cell_name, layer_info)
            self.assertEqual(
                tiles.count(),
                compose["dummy_fill"]["cells"][cell_name]["tile_count"],
                cell_name,
            )
            self.assertTrue((tiles & pad).is_empty(), f"{cell_name} overlaps PAD openings")
            self.assertTrue(
                (tiles & guard_ring_mk).is_empty(), f"{cell_name} overlaps GUARD_RING_MK"
            )
            fill_regions[cell_name] = tiles

        # COMP_FILL (22/4): FEOL-device keepout (operator Option A on #258).
        # Must stay strictly clear of every FEOL device layer and its documented
        # spacing halo; bare substrate under BEOL MIM plates (75/0) is permitted
        # so the die meets GF180 DCF.1a density.
        comp_tiles = fill_regions["COMP_FILL"]
        feol_keepouts = [
            ("COMP", die_assembly.LY_COMP, 4.0),
            ("Poly2", die_assembly.LY_POLY2, 2.0),
            ("NWELL", die_assembly.LY_NWELL, 1.8),
            ("DNWELL", die_assembly.LY_DNWELL, 4.5),
            ("LVPWELL", die_assembly.LY_LVPWELL, 1.8),
            ("DUALGATE", die_assembly.LY_DUALGATE, 1.8),
            ("RES_MK", die_assembly.LY_RES_MK, 4.0),
            ("NDMY", die_assembly.LY_NDMY, 4.0),
            ("IND_MK", die_assembly.LY_IND_MK, 3.5),
            ("DRC_BJT", die_assembly.LY_DRC_BJT, 4.0),
            ("LVS_BJT", die_assembly.LY_LVS_BJT, 4.0),
            ("LDMOS_XTOR", die_assembly.LY_LDMOS_XTOR, 4.5),
        ]
        for name, layer_info, halo_um in feol_keepouts:
            reg = layer_region(layer_info)
            if not reg.is_empty():
                self.assertTrue(
                    (comp_tiles & reg).is_empty(),
                    f"COMP_FILL overlaps FEOL layer {name}",
                )
                self.assertTrue(
                    (comp_tiles & reg.sized(um(halo_um))).is_empty(),
                    f"COMP_FILL violates {halo_um} um keepout around {name}",
                )
        self.assertGreater(
            comp_tiles.overlapping(mim_plates).count(),
            0,
            "COMP_FILL should cover bare substrate under BEOL MIM plates for DCF.1a",
        )

        # POLY2_FILL, METAL1_FILL, METAL2_FILL: strictly outside the full
        # CHARGE_PUMP_HV macro bounding box (and therefore clear of MIM plates).
        for cell_name in ("POLY2_FILL", "METAL1_FILL", "METAL2_FILL"):
            tiles = fill_regions[cell_name]
            self.assertTrue(
                (tiles & macro_bbox).is_empty(),
                f"{cell_name} overlaps CHARGE_PUMP_HV macro bounding box",
            )
            self.assertTrue(
                (tiles & mim_plates).is_empty(),
                f"{cell_name} overlaps CHARGE_PUMP_HV MIM plates",
            )


class SharedShuttlePin(unittest.TestCase):
    def test_runner_import_preserves_bench_import_path(self):
        probe = """\
import sys
from importlib import import_module

sys.path.insert(1, sys.argv[1])
before = sys.path.copy()
import_module(sys.argv[2])
from generate import BENCHES
assert sys.path == before, sys.path
"""
        for runner in ("layout.hv.verify", "layout.hv.precheck.run_precheck"):
            with self.subTest(runner=runner):
                subprocess.run(
                    [sys.executable, "-E", "-c", probe, str(ROOT), runner],
                    cwd=ROOT / "sim" / "benches",
                    check=True,
                )

    def test_both_runners_and_receipts_bind_the_published_pin_from_one_module(self):
        pin = (shuttle_pin.IMAGE, shuttle_pin.SHUTTLE_PDK)
        for runner in (verify, run_precheck):
            self.assertEqual((runner.IMAGE, runner.SHUTTLE_PDK), pin, runner.__name__)
        for receipt in (RECORDED / "verification.json", PRECHECK / "results.json"):
            record = json.loads(receipt.read_text())
            self.assertEqual((record["shuttle_image"], record["shuttle_pdk"]), pin, receipt.name)

    def test_no_other_hv_script_spells_the_published_pin(self):
        for path in sorted(HV.rglob("*.py")):
            if path != HV / "shuttle_pin.py":
                text = path.read_text()
                self.assertNotIn(shuttle_pin.IMAGE, text, str(path.relative_to(HV)))
                self.assertNotIn(shuttle_pin.SHUTTLE_PDK, text, str(path.relative_to(HV)))


class PrecheckReplay(unittest.TestCase):
    def setUp(self):
        scratch = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.inputs = scratch / "inputs"
        self.inputs.mkdir()
        self.work = scratch / "work"
        self.frame_exit = 0
        self.fail_before_reports = None
        shared = ("DCF.1a", "top", ["box: (0,0;1,1)"])
        self.stream_items = {
            "charge_pump_hv_quarter.oas": (
                [shared, ("DCF.1a", "top", ["box: (2,2;3,3)"])],
                [("DF.13_MV", "PFET", ["box: (0,0;1,1)"])],
            ),
            "frame_only.oas": ([shared], []),
        }
        self.enterContext(patch.object(run_precheck, "HERE", self.inputs))
        self.docker = self.enterContext(patch.object(subprocess, "run", side_effect=self.fake_docker))
        for name in ("charge_pump_hv_quarter.oas", "frame_only.oas"):
            (self.inputs / name).write_bytes(name.encode())
        self.compose_record = json.loads((PRECHECK / run_precheck.COMPOSE_RECORD).read_text())
        self.compose_record["output_sha256"] = _file_sha256(self.inputs / run_precheck.DIE_INPUT)
        self.write_compose_record()

    def invoke(self, *args):
        argv = ["run_precheck.py", "--work", str(self.work), *args]
        with patch.object(sys, "argv", argv), redirect_stdout(StringIO()) as output:
            run_precheck.main()
        return output.getvalue()

    def write_compose_record(self, **overrides) -> None:
        record = {**self.compose_record, **overrides}
        (self.inputs / run_precheck.COMPOSE_RECORD).write_text(json.dumps(record))

    def shift_die(self) -> None:
        (self.inputs / run_precheck.DIE_INPUT).write_bytes(b"charge_pump_hv_quarter.oas shifted")

    def archive_runs(self) -> None:
        for out_dir in (self.work / "charge_pump_hv_quarter", self.work / "frame_only"):
            out_dir.mkdir(parents=True)
            run_precheck.run_container(out_dir.name + ".oas", out_dir, threads=2, workers=1)

    def fake_docker(self, command, **kwargs):
        self.assertEqual(command[:2], ["docker", "run"])
        self.assertIn(run_precheck.IMAGE, command)
        container_input = command[command.index("--input") + 1]
        input_name = Path(container_input).name
        mounts = [command[i + 1].split(":") for i, arg in enumerate(command) if arg == "-v"]
        host_input, out_dir = (Path(mount[0]) for mount in mounts)
        self.assertEqual(mounts[0][1:], [container_input, "ro"])
        self.assertEqual(host_input.read_bytes(), (self.inputs / input_name).read_bytes())
        self.assertEqual(mounts[1][1:], ["/out"])
        if input_name == self.fail_before_reports:
            return subprocess.CompletedProcess(command, 1)
        is_die = input_name == "charge_pump_hv_quarter.oas"
        self.write_reports(out_dir / "runs/oas", *self.stream_items[input_name])
        return subprocess.CompletedProcess(command, 1 if is_die else self.frame_exit)

    def _write_lyrdb(self, path: Path, items: list[tuple[str, str, list[str]]]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        chunks = ['<?xml version="1.0" encoding="utf-8"?><report-database><items>']
        for cat, cell, values in items:
            vals = "".join(f"<value>{v}</value>" for v in values)
            chunks.append(
                f"<item><category>'{cat}'</category><cell>{cell}</cell>"
                f"<values>{vals}</values></item>"
            )
        chunks.append("</items></report-database>")
        path.write_text("".join(chunks))

    def write_reports(self, run, density_items, kdrc_items):
        for stage, rel in compare_markers.REPORTS.items():
            items = {"density": density_items, "klayout_drc": kdrc_items}.get(stage, [])
            self._write_lyrdb(run / rel, items)
        state_path = run / "17-klayout-writelayout/state_out.json"
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(
            json.dumps(
                {
                    "metrics": {
                        "klayout__density_error__count": len(density_items),
                        "klayout__zero_area_polygons__count": 0,
                        "klayout__antenna_error__count": 0,
                        "magic__drc_error__count": 0,
                        "klayout__drc_error__count": len(kdrc_items),
                    }
                }
            )
        )
        (run / "warning.log").write_text("")
        (run / "error.log").write_text("deferred\n")

    def use_mixed_streams(self):
        shared = ("DEN.A", "top", ["box: (0,0;1,1)"])
        pfet = ("DRC.1", "PFET", ["box: (0,0;1,1)"])
        self.stream_items = {
            "charge_pump_hv_quarter.oas": (
                [
                    shared,
                    shared,
                    ("DEN.B", "top", ["box: (2,2;3,3)"]),
                    ("DEN.C", "pump", ["box: (4,4;5,5)"]),
                ],
                [
                    pfet,
                    pfet,
                    ("DRC.1", "PFET", ["box: (2,2;3,3)"]),
                    ("DRC.2", "PAD", ["box: (4,4;5,5)"]),
                ],
            ),
            "frame_only.oas": (
                [shared, shared, shared, ("DEN.D", "frame", ["box: (6,6;7,7)"])],
                [("DRC.3", "PAD", ["box: (6,6;7,7)"])],
            ),
        }

    def test_live_and_archive_report_the_same_markers_and_observed_exits(self):
        self.invoke("--write")
        self.assertIn("match committed records", self.invoke("--from-runs", "--check"))
        self.assertEqual(self.docker.call_count, 2)
        summary = json.loads((self.inputs / "results.json").read_text())
        self.assertEqual(
            summary["placement"],
            json.loads((PRECHECK / "results.json").read_text())["placement"],
        )
        self.assertEqual(summary["runs"]["charge_pump_hv_quarter.oas"]["exit_code"], 1)
        self.assertEqual(summary["runs"]["frame_only.oas"]["exit_code"], 0)
        self.assertEqual(
            summary["attribution"]["density"],
            {"DCF.1a": {"shared": 1, "with_pump_only": 1, "frame_only_only": 0}},
        )
        self.assertEqual(
            summary["attribution"]["klayout_drc"],
            [{"rule": "DF.13_MV", "cell": "PFET", "count": 1}],
        )
        with (self.inputs / "markers.tsv").open() as f:
            rows = list(csv.DictReader(f, delimiter="\t"))
        self.assertEqual(
            [(r["stage"], r["rule"], r["with_pump"], r["frame_only"]) for r in rows],
            [
                ("density", "DCF.1a", "1", "1"),
                ("density", "DCF.1a", "1", "0"),
                ("klayout_drc", "DF.13_MV", "1", "0"),
            ],
        )

    def test_placement_is_projected_from_the_composer_record(self):
        shifted = {
            "dx_um": 570.0,
            "dy_um": 748.0,
            "rotation_deg": 0,
            "mirror": False,
            "scale": 1.0,
        }
        self.write_compose_record(placement_transform=shifted, frame_instances=1)
        self.invoke("--write")
        placement = json.loads((self.inputs / "results.json").read_text())["placement"]
        self.assertEqual(placement["placement_transform"], shifted)
        self.assertEqual(
            list(placement),
            list(json.loads((PRECHECK / "results.json").read_text())["placement"]),
        )

    def test_shifted_die_with_stale_composer_record_fails_before_writing(self):
        self.shift_die()
        with self.assertRaisesRegex(SystemExit, "does not describe"):
            self.invoke("--write")
        self.assertEqual(self.docker.call_count, 2)
        self.assertFalse((self.inputs / "results.json").exists())
        self.assertFalse((self.inputs / "markers.tsv").exists())

    def test_archive_replay_binds_placement_to_the_die_that_ran(self):
        self.shift_die()
        self.archive_runs()
        for args in (("--from-runs", "--write"), ("--from-runs", "--check")):
            with self.subTest(args=args), self.assertRaisesRegex(SystemExit, "does not describe"):
                self.invoke(*args)
        self.assertFalse((self.inputs / "results.json").exists())

    def test_incomplete_composer_record_is_rejected(self):
        del self.compose_record["placed_macro_extent_um"]
        self.write_compose_record()
        with self.subTest(record="lacks a placement field"), self.assertRaisesRegex(
            SystemExit, "lacks placement fields"
        ):
            self.invoke("--write")
        (self.inputs / run_precheck.COMPOSE_RECORD).unlink()
        with self.subTest(record="missing"), self.assertRaisesRegex(
            SystemExit, run_precheck.COMPOSE_RECORD
        ):
            self.invoke("--from-runs", "--write")
        self.assertFalse((self.inputs / "results.json").exists())

    def test_each_report_is_parsed_once_in_live_and_archive_modes(self):
        parse = self.enterContext(
            patch.object(compare_markers.ET, "parse", wraps=compare_markers.ET.parse)
        )
        reports = sorted(
            self.work / stream / "runs/oas" / report
            for stream in ("charge_pump_hv_quarter", "frame_only")
            for report in compare_markers.REPORTS.values()
        )
        for args in (("--write",), ("--from-runs", "--check")):
            with self.subTest(args=args):
                parse.reset_mock()
                self.invoke(*args)
                self.assertEqual(
                    sorted(Path(call.args[0]) for call in parse.call_args_list), reports
                )

    def test_standalone_cli_writes_the_markers_tsv_with_order_and_quoting(self):
        self.use_mixed_streams()
        self.invoke("--write")
        argv = [
            "compare_markers.py",
            str(self.work / "charge_pump_hv_quarter/runs/oas"),
            str(self.work / "frame_only/runs/oas"),
        ]
        with patch.object(sys, "argv", argv), redirect_stdout(StringIO()) as output:
            compare_markers.main()
        self.assertEqual(output.getvalue(), (self.inputs / "markers.tsv").read_text())
        self.assertEqual(
            output.getvalue().splitlines(),
            [
                "stage\trule\tcell\twith_pump\tframe_only\tvalues_um",
                'density\tDEN.A\ttop\t2\t3\t"[""box: (0,0;1,1)""]"',
                'density\tDEN.B\ttop\t1\t0\t"[""box: (2,2;3,3)""]"',
                'density\tDEN.C\tpump\t1\t0\t"[""box: (4,4;5,5)""]"',
                'density\tDEN.D\tframe\t0\t1\t"[""box: (6,6;7,7)""]"',
                'klayout_drc\tDRC.1\tPFET\t2\t0\t"[""box: (0,0;1,1)""]"',
                'klayout_drc\tDRC.1\tPFET\t1\t0\t"[""box: (2,2;3,3)""]"',
                'klayout_drc\tDRC.2\tPAD\t1\t0\t"[""box: (4,4;5,5)""]"',
                'klayout_drc\tDRC.3\tPAD\t0\t1\t"[""box: (6,6;7,7)""]"',
            ],
        )

    def test_rule_counts_and_attribution_fold_the_multiplicities_of_each_row(self):
        self.use_mixed_streams()
        self.invoke("--write")
        summary = json.loads((self.inputs / "results.json").read_text())
        die_run = summary["runs"]["charge_pump_hv_quarter.oas"]
        frame_run = summary["runs"]["frame_only.oas"]
        self.assertEqual(
            die_run["rule_counts"],
            {
                "density": {"DEN.A": 2, "DEN.B": 1, "DEN.C": 1},
                "zero_area": {},
                "antenna": {},
                "magic_drc": {},
                "klayout_drc": {"DRC.1": 3, "DRC.2": 1},
            },
        )
        self.assertEqual(
            frame_run["rule_counts"],
            {
                "density": {"DEN.A": 3, "DEN.D": 1},
                "zero_area": {},
                "antenna": {},
                "magic_drc": {},
                "klayout_drc": {"DRC.3": 1},
            },
        )
        self.assertEqual(
            summary["attribution"],
            {
                "density": {
                    "DEN.A": {"shared": 2, "with_pump_only": 0, "frame_only_only": 1},
                    "DEN.B": {"shared": 0, "with_pump_only": 1, "frame_only_only": 0},
                    "DEN.C": {"shared": 0, "with_pump_only": 1, "frame_only_only": 0},
                    "DEN.D": {"shared": 0, "with_pump_only": 0, "frame_only_only": 1},
                },
                "klayout_drc": [
                    {"rule": "DRC.1", "cell": "PFET", "count": 3},
                    {"rule": "DRC.2", "cell": "PAD", "count": 1},
                ],
            },
        )

    def test_failed_retry_cannot_reuse_old_reports(self):
        self.frame_exit = 1
        self.invoke("--write")
        self.docker.side_effect = None
        self.docker.return_value = subprocess.CompletedProcess(["docker"], 1)
        with self.assertRaisesRegex(SystemExit, "fresh|already exists"):
            self.invoke("--check")
        self.assertEqual(self.docker.call_count, 2)

    def test_early_exit_without_reports_cannot_be_replayed(self):
        for failed_stream in ("charge_pump_hv_quarter", "frame_only"):
            with self.subTest(failed_stream=failed_stream):
                self.work = self.inputs.parent / failed_stream
                self.fail_before_reports = failed_stream + ".oas"
                with self.assertRaisesRegex(SystemExit, "state_out.json"):
                    self.invoke("--write")
                with self.assertRaisesRegex(SystemExit, "provenance.json"):
                    self.invoke("--from-runs")
                self.assertFalse((self.inputs / "results.json").exists())

    def test_archive_requires_provenance_even_when_all_reports_exist(self):
        self.invoke("--write")
        (self.work / "frame_only/provenance.json").unlink()
        with self.assertRaisesRegex(SystemExit, "provenance.json"):
            self.invoke("--from-runs", "--check")

    def test_archive_rejects_either_swapped_input(self):
        self.invoke("--write")
        for name in ("charge_pump_hv_quarter.oas", "frame_only.oas"):
            with self.subTest(name=name):
                path = self.inputs / name
                other = next(p for p in self.inputs.glob("*.oas") if p != path)
                path.write_bytes(other.read_bytes())
                with self.assertRaisesRegex(SystemExit, name):
                    self.invoke("--from-runs")
                path.write_bytes(name.encode())

    def test_archive_rejects_wrong_image_and_changed_reports(self):
        self.invoke("--write")
        with patch.object(run_precheck, "IMAGE", "different-pinned-image"):
            with self.assertRaisesRegex(SystemExit, "image"):
                self.invoke("--from-runs")
        (self.work / "frame_only/runs/oas/error.log").write_text("changed")
        with self.assertRaisesRegex(SystemExit, "report"):
            self.invoke("--from-runs")

    def test_write_and_check_are_mutually_exclusive(self):
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
            self.invoke("--write", "--check")
        self.assertEqual(error.exception.code, 2)
        self.docker.assert_not_called()


class ReadmeLayoutSection(unittest.TestCase):
    def test_readme_layout_section_shows_hv_pump_and_links_precheck(self):
        readme = (ROOT / "README.md").read_text()
        match = re.search(r"^## Layout\n(.*?)(?=^## |\Z)", readme, re.M | re.S)
        self.assertIsNotNone(match, "README.md must have a ## Layout section")
        section = match.group(1)
        self.assertIn("layout/hv/charge_pump_hv.png", section)
        self.assertIn("layout/hv/charge_pump_hv.gds", section)
        self.assertIn("layout/hv/README.md", section)
        self.assertIn("layout/hv/precheck/README.md", section)
        width, height = json.loads((HV / "record.json").read_text())["outline_xywh_um"][2:]
        self.assertIn(f"{width:.2f} × {height:.2f} µm", section)
        self.assertIn(f"{width - 850:.2f} µm in width and {height - 1034:.2f} µm in height", section)
        earlier = json.loads((PRECHECK / "results.json").read_text())["placement"]["pump_gds_sha256"]
        self.assertIn(f"`{earlier[:8]}…`", section)
        self.assertIn("slot_0p5x0p5", section)

    def test_hv_readme_links_full_die_precheck(self):
        hv_readme = (HV / "README.md").read_text()
        self.assertIn("precheck/README.md", hv_readme)
        self.assertIn("precheck/results.json", hv_readme)
        self.assertNotIn("Full-die precheck remains open.", hv_readme)


if __name__ == "__main__":
    unittest.main()
