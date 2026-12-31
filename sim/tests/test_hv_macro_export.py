"""Regression tests for pad-free LibreLane macro export (HV primary + 5V fallbacks)."""

from __future__ import annotations

import ast
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from klayout import db

from layout import generate_layout as g
from layout.hv import export_macro as em

ROOT = Path(__file__).resolve().parents[2]
HV_DIR = ROOT / "layout" / "hv"


def vout_clearances():
    """`VOUT_CLEAR` and `VOUT_SOUTH` of layout/hv/generate.py, read as code: the module needs the PCell build of klt."""
    for node in ast.parse((HV_DIR / "generate.py").read_text()).body:
        target = node.targets[0] if isinstance(node, ast.Assign) else None
        if isinstance(target, ast.Tuple) and [elt.id for elt in target.elts] == ["VOUT_CLEAR", "VOUT_SOUTH"]:
            return ast.literal_eval(node.value)
    raise AssertionError("generate.py no longer sets VOUT_CLEAR and VOUT_SOUTH")


class HVMacroExportTests(unittest.TestCase):
    def test_committed_hv_and_5v_compact_macro_views_reproduce_byte_for_byte(self):
        expected = {
            "hv": (
                "charge_pump_hv_macro",
                [0.0, 0.0, 869.28, 1250.75],
                [25.0, 0.0],
                616,
            ),
            "5v_compact": (
                "charge_pump_5v_compact_macro",
                [0.0, 0.0, 558.43, 978.12],
                [557.55, -0.3],
                564,
            ),
        }
        with tempfile.TemporaryDirectory() as tmp:
            scratch = Path(tmp)
            for variant, (exp_name, exp_bbox, exp_shift, exp_devs) in expected.items():
                summary = em.export_macro(scratch, variant=variant)
                self.assertEqual(summary["macro_name"], exp_name)
                self.assertEqual(summary["bbox_um"], exp_bbox)
                self.assertEqual(summary["origin_shift_um"], exp_shift)
                self.assertEqual(summary["passivation_37_0_shapes"], 0)
                self.assertEqual(summary["device_instances"], exp_devs)
                self.assertEqual([p["name"] for p in summary["pins"]], list(em.PORTS))
                for info in summary["outputs"].values():
                    committed = HV_DIR / info["file"]
                    fresh = scratch / info["file"]
                    self.assertTrue(committed.is_file(), f"missing {committed}")
                    self.assertEqual(
                        committed.read_bytes(),
                        fresh.read_bytes(),
                        f"byte drift in {committed.name}",
                    )

    def test_hv_macro_gds_origin_shift_xor_and_boundary_pins(self):
        orig = db.Layout()
        orig.read(str(HV_DIR / "charge_pump_hv.gds"))
        macro = db.Layout()
        macro.read(str(HV_DIR / "charge_pump_hv_macro.gds"))

        top = macro.top_cell()
        self.assertEqual(top.name, "charge_pump_hv_macro")
        self.assertAlmostEqual(macro.dbu, 0.001, places=9)
        self.assertEqual(top.bbox(), db.Box(0, 0, 869280, 1250750))
        self.assertIsNone(macro.find_layer(37, 0))
        self.assertEqual(g.off_grid_vertices(macro), 0)
        self.assertEqual(g.off_grid_placements(macro), 0)

        # PR_bndry (0/0) matches macro outline.
        li_pr = macro.find_layer(0, 0)
        self.assertIsNotNone(li_pr)
        pr_reg = db.Region(top.begin_shapes_rec(li_pr)).merged()
        self.assertEqual(pr_reg.count(), 1)
        self.assertEqual(pr_reg.bbox(), db.Box(0, 0, 869280, 1250750))

        # Every physical layer matches charge_pump_hv.gds shifted by (+25.000, 0.000) um.
        shift = db.Trans(25000, 0)
        orig_top = orig.top_cell()
        for li in orig.layer_indices():
            info = orig.get_info(li)
            dst_li = macro.find_layer(info.layer, info.datatype)
            self.assertIsNotNone(dst_li, f"missing layer {info.layer}/{info.datatype}")
            src_reg = db.Region(orig_top.begin_shapes_rec(li)).transformed(shift)
            dst_reg = db.Region(top.begin_shapes_rec(dst_li))
            self.assertEqual(
                (src_reg ^ dst_reg).count(),
                0,
                f"XOR mismatch on {info.layer}/{info.datatype}",
            )

        # vout is alone on the west edge; the four 3.3 V ports share the north edge (issue #374).
        expected_pins = {
            "vdd": ([35.0, 1240.75], [25.0, 1230.75, 45.0, 1250.75]),
            "vss": ([75.0, 1240.75], [65.0, 1230.75, 85.0, 1250.75]),
            "en": ([115.0, 1240.75], [105.0, 1230.75, 125.0, 1250.75]),
            "vout": ([10.0, 30.0], [0.0, 20.0, 20.0, 40.0]),
            "pgood": ([155.0, 1240.75], [145.0, 1230.75, 165.0, 1250.75]),
        }
        pins = em._extract_boundary_pins(macro, top)
        self.assertEqual([p["name"] for p in pins], list(em.PORTS))
        for pin in pins:
            exp_lbl, exp_rect = expected_pins[pin["name"]]
            self.assertEqual(pin["label_xy_um"], exp_lbl)
            self.assertEqual(pin["rect_um"], exp_rect)
            self.assertEqual(pin["boundary_edges"], ["west" if pin["name"] == "vout" else "north"])

    def test_hv_lef_verilog_liberty_and_spice_contract(self):
        lef_text = (HV_DIR / "charge_pump_hv_macro.lef").read_text()
        self.assertIn("MACRO charge_pump_hv_macro", lef_text)
        self.assertIn("  CLASS BLOCK ;", lef_text)
        self.assertIn("  SIZE 869.280 BY 1250.750 ;", lef_text)
        self.assertIn("    ANTENNAGATEAREA 16.800000 ;", lef_text)
        self.assertIn("LAYER Metal5 ;", lef_text)

        # KLayout native LEF parser reads the abstract cleanly without errors.
        lef_ly = db.Layout()
        lef_ly.read(str(HV_DIR / "charge_pump_hv_macro.lef"))
        lef_top = lef_ly.top_cell()
        self.assertEqual(lef_top.name, "charge_pump_hv_macro")
        lef_bb = lef_top.bbox().to_dtype(lef_ly.dbu)
        self.assertAlmostEqual(lef_bb.width(), 869.28, places=3)
        self.assertAlmostEqual(lef_bb.height(), 1250.75, places=3)
        # The 64-unit reference bypass (issue #425) takes the macro past the 850 x 1034 um Run 3 bay on both axes;
        # HV9 judges it against the 1052 x 1647 um standalone core.
        self.assertGreater(lef_bb.width(), 850.0)
        self.assertGreater(lef_bb.height(), 1034.0)
        self.assertLessEqual(lef_bb.width(), 1052.0)
        self.assertLessEqual(lef_bb.height(), 1647.0)

        v_text = (HV_DIR / "charge_pump_hv_macro.v").read_text()
        self.assertIn("(* blackbox *)", v_text)
        self.assertIn("module charge_pump_hv_macro (", v_text)
        self.assertIn("`ifdef USE_POWER_PINS", v_text)
        for port_decl in (
            "inout  wire vdd,",
            "inout  wire vss,",
            "input  wire en,",
            "inout  wire vout,",
            "output wire pgood",
        ):
            self.assertIn(port_decl, v_text)

        lib_text = (HV_DIR / "charge_pump_hv_macro.lib").read_text()
        self.assertIn("library (charge_pump_hv_macro)", lib_text)
        self.assertIn("cell (charge_pump_hv_macro)", lib_text)
        self.assertIn("pg_pin (vdd)", lib_text)
        self.assertIn("pg_pin (vss)", lib_text)

        # SPICE device body matches committed foundry-reference.spice card-for-card.
        committed_ref = (HV_DIR / "foundry-reference.spice").read_text().splitlines()
        macro_spice = (HV_DIR / "charge_pump_hv_macro.spice").read_text().splitlines()
        self.assertEqual(
            macro_spice[1],
            ".subckt charge_pump_hv_macro vdd vss en vout pgood",
        )
        self.assertEqual(macro_spice[-1], ".ends charge_pump_hv_macro")
        self.assertEqual(macro_spice[2:-1], committed_ref[2:-1])

    def test_5v_compact_fallback_fits_run3_bay_and_applies_drc_cleanups(self):
        run3_bay_w, run3_bay_h = 850.0, 1034.0
        lef_ly = db.Layout()
        lef_ly.read(str(HV_DIR / "charge_pump_5v_compact_macro.lef"))
        lef_top = lef_ly.top_cell()
        self.assertEqual(lef_top.name, "charge_pump_5v_compact_macro")
        lef_bb = lef_top.bbox().to_dtype(lef_ly.dbu)
        self.assertAlmostEqual(lef_bb.width(), 558.43, places=3)
        self.assertAlmostEqual(lef_bb.height(), 978.12, places=3)
        self.assertLessEqual(lef_bb.width(), run3_bay_w)
        self.assertLessEqual(lef_bb.height(), run3_bay_h)

        v_text = (HV_DIR / "charge_pump_5v_compact_macro.v").read_text()
        self.assertIn("module charge_pump_5v_compact_macro (", v_text)
        lib_text = (HV_DIR / "charge_pump_5v_compact_macro.lib").read_text()
        self.assertIn("cell (charge_pump_5v_compact_macro)", lib_text)
        spice_lines = (
            (HV_DIR / "charge_pump_5v_compact_macro.spice").read_text().splitlines()
        )
        self.assertEqual(
            spice_lines[1],
            ".subckt charge_pump_5v_compact_macro vdd vss en vout pgood",
        )
        self.assertEqual(len(spice_lines) - 3, 564)

        gds_ly = db.Layout()
        gds_ly.read(str(HV_DIR / "charge_pump_5v_compact_macro.gds"))
        top = gds_ly.top_cell()
        self.assertEqual(top.name, "charge_pump_5v_compact_macro")
        self.assertEqual(top.bbox(), db.Box(0, 0, 558430, 978120))
        self.assertIsNone(gds_ly.find_layer(37, 0))
        self.assertEqual(g.off_grid_vertices(gds_ly), 0)
        self.assertEqual(g.off_grid_placements(gds_ly), 0)
        li_m1_lbl = gds_ly.find_layer(34, 10)
        if li_m1_lbl is not None:
            for cell in gds_ly.each_cell():
                self.assertTrue(cell.shapes(li_m1_lbl).is_empty())

        pins = em._extract_boundary_pins(gds_ly, top)
        self.assertEqual([p["name"] for p in pins], list(em.PORTS))
        expected_west_pins = {
            "vdd": [0.0, 2.0, 20.0, 22.0],
            "vss": [0.0, 42.0, 20.0, 62.0],
            "en": [0.0, 82.0, 20.0, 102.0],
            "vout": [0.0, 122.0, 20.0, 142.0],
            "pgood": [0.0, 162.0, 20.0, 182.0],
        }
        m3 = db.Region(top.begin_shapes_rec(gds_ly.find_layer(42, 0))).merged()
        v3 = db.Region(top.begin_shapes_rec(gds_ly.find_layer(40, 0))).merged()
        m4 = db.Region(top.begin_shapes_rec(gds_ly.find_layer(46, 0))).merged()
        fuse = db.Region(top.begin_shapes_rec(gds_ly.find_layer(75, 0))).merged()
        v4 = db.Region(top.begin_shapes_rec(gds_ly.find_layer(41, 0))).merged() - fuse
        m5 = db.Region(top.begin_shapes_rec(gds_ly.find_layer(81, 0))).merged()
        # Magic MIMTM.10: zero Via3 cuts within 50 nm of Fusetop (75/0).
        self.assertEqual((v3 & fuse.sized(50)).count(), 0)
        for pin in pins:
            self.assertEqual(pin["rect_um"], expected_west_pins[pin["name"]])
            self.assertIn("west", pin["boundary_edges"])
            pbox = pin["box_dbu"]
            v3_p = v3 & db.Region(pbox)
            v4_p = v4 & db.Region(pbox)
            self.assertEqual(v3_p.count(), 16)
            self.assertEqual(v4_p.count(), 16)
            self.assertTrue((v3_p.sized(60) - m3).is_empty())
            self.assertTrue((v3_p.sized(60) - m4).is_empty())
            self.assertTrue((v4_p.sized(60) - m4).is_empty())
            self.assertTrue((v4_p.sized(60) - m5).is_empty())

        # Verify DV.8 (Dualgate >= 0.40 um enclosure of Poly2) on all *_06V0_* cells.
        li_poly = gds_ly.find_layer(30, 0)
        li_dg = gds_ly.find_layer(55, 0)
        for cell in gds_ly.each_cell():
            if "_06V0_" in cell.name and not cell.shapes(li_poly).is_empty():
                poly_bb = db.Region(cell.shapes(li_poly)).bbox()
                dg_bb = db.Region(cell.shapes(li_dg)).bbox()
                self.assertLessEqual(dg_bb.left, poly_bb.left - 400)
                self.assertLessEqual(dg_bb.bottom, poly_bb.bottom - 400)
                self.assertGreaterEqual(dg_bb.right, poly_bb.right + 400)
                self.assertGreaterEqual(dg_bb.top, poly_bb.top + 400)

        # Verify SB.13 (SAB area >= 2.0 um^2 = 2,000,000 nm^2) on all resistor cells.
        li_sab = gds_ly.find_layer(49, 0)
        li_res = gds_ly.find_layer(110, 5)
        for cell in gds_ly.each_cell():
            if (
                not cell.shapes(li_sab).is_empty()
                and not cell.shapes(li_res).is_empty()
            ):
                sab_area = db.Region(cell.shapes(li_sab)).merged().area()
                self.assertGreaterEqual(sab_area, 2_000_000)

    def test_vout_leaves_alone_and_the_exporter_measures_its_distance_to_the_3v3_ports(self):
        """The port edges, the port-to-port gap, and the least lateral space from the vout net's metal to the
        3.3 V ports' nets on every metal, internal routing included (issue #374)."""
        macro = db.Layout()
        macro.read(str(HV_DIR / "charge_pump_hv_macro.gds"))
        top = macro.top_cell()
        pins = em._extract_boundary_pins(macro, top)
        edges = {}
        for pin in pins:
            for edge in pin["boundary_edges"]:
                edges.setdefault(edge, []).append(pin["name"])
        self.assertEqual(edges, {"north": list(em.LOW_VOLTAGE), "west": ["vout"]})
        with tempfile.TemporaryDirectory() as tmp:
            summary = em.export_macro(Path(tmp), variant="hv")
        self.assertIsNone(em.VARIANTS["5v_compact"].vout_port_gap_um)
        separation = summary["vout_separation"]
        self.assertEqual((separation["port_gap_um"], separation["nearest_port"]), (1190.75, "vdd"))
        self.assertGreaterEqual(separation["port_gap_um"], em.VARIANTS["hv"].vout_port_gap_um)
        self.assertEqual(separation["same_layer_gap_um"], {
            "Metal1": {"to_ports": 0.3, "to_any_net": 0.3},
            "Metal2": {"to_ports": 0.3, "to_any_net": 0.3},
            "Metal3": {"to_ports": 0.4, "to_any_net": 0.4},
            "Metal4": {"to_ports": 134.57, "to_any_net": 7.6},
            "Metal5": {"to_ports": 8.8, "to_any_net": 1.26},
        })
        # no bound is looser than its partner: to_any_net is a floor and to_ports a ceiling
        for metal, gaps in separation["same_layer_gap_um"].items():
            self.assertLessEqual(gaps["to_any_net"], gaps["to_ports"], metal)
        self.assertEqual(separation["plan_overlap_um2"],
                         {"Metal1|Metal2": 0.288, "Metal2|Metal3": 6.08, "Metal3|Metal4": 0.16, "Metal4|Metal5": 0.0})
        self.assertEqual(separation["dielectric_um"], {"Metal2": 0.6, "Metal3": 0.6, "Metal4": 0.6, "Metal5": 0.9})

        # the layout README states these figures: the port table, the outline and the spacing
        readme = (HV_DIR / "README.md").read_text()
        views = readme.split("## LibreLane macro views")[1].split("## Reproduce")[0]
        ports, spacing = views.split("## Ports and the `vout` spacing")
        for pin in summary["pins"]:
            x0, y0, x1, y1 = pin["rect_um"]
            lx, ly = pin["label_xy_um"]
            self.assertIn(f"| `charge_pump_hv_macro` | `{pin['name']}` | `{pin['direction']}` | `{pin['use']}` | "
                          f"`({x0:.3f}, {y0:.3f}) – ({x1:.3f}, {y1:.3f})` | `({lx:.3f}, {ly:.3f})` | "
                          f"{pin['boundary_edges'][0]} |", ports)
        gap = separation["same_layer_gap_um"]
        clear, south = vout_clearances()
        self.assertEqual((clear, south), (5.0, 20.0))
        self.assertIn(f"| `vout` port to the 3.3 V ports | {separation['port_gap_um']} µm |",
                      spacing)
        self.assertIn(f"| `vout` port to the south edge | {south:g} µm | `VOUT_SOUTH` in `generate.py` |",
                      spacing)
        self.assertIn(f"| `vout` port to the core's west edge, on every layer | {clear:g} µm | "
                      "`VOUT_CLEAR` in `generate.py`", spacing)
        self.assertIn("| `vout` metal to the net of a 3.3 V port, same layer, inside the macro | "
                      f"{gap['Metal1']['to_ports']:.2f} µm on Metal1 and Metal2, "
                      f"{gap['Metal3']['to_ports']:.2f} µm on Metal3 |", spacing)
        self.assertIn("| The same on Metal4 and Metal5 | at least "
                      f"{gap['Metal4']['to_any_net']} µm and {gap['Metal5']['to_any_net']} µm "
                      "to any other net's metal |", spacing)
        self.assertIn("cannot be determined from the available data", spacing)
        self.assertIn(f"Outside the macro keep **{em.VARIANTS['hv'].vout_port_gap_um:g} µm**",
                      spacing)
        self.assertIn("**design choice**, not a foundry rating", spacing)
        size = summary["size_um"]
        self.assertIn(f"**{size['width']:.2f} × {size['height']:.2f} µm, "
                      f"{round(size['width'] * size['height'] / 1e6, 6):.6f} mm²**",
                      spacing)

    def test_exporter_refuses_a_vout_port_on_a_3v3_edge_or_inside_the_kept_gap(self):
        macro = db.Layout()
        macro.read(str(HV_DIR / "charge_pump_hv_macro.gds"))
        top = macro.top_cell()
        pins = em._extract_boundary_pins(macro, top)
        l2n, _circuit, layers = em._flat_netlist(macro, top)

        def moved(name, edges):
            return [{**pin, "boundary_edges": edges} if pin["name"] == name else pin for pin in pins]

        with self.assertRaisesRegex(g.DesignError, "vout shares its north edge"):
            em._extract_vout_separation(l2n, top.name, layers, moved("vout", ["north"]), 20.0, macro.dbu)
        with self.assertRaisesRegex(g.DesignError, "span several edges"):
            em._extract_vout_separation(l2n, top.name, layers, moved("vss", ["north", "east"]), 20.0, macro.dbu)
        with self.assertRaisesRegex(g.DesignError, "flush with 2 edges"):
            em._extract_vout_separation(l2n, top.name, layers, moved("vout", ["west", "south"]), 20.0, macro.dbu)
        tight = em.VariantSpec(**{**em.VARIANTS["hv"].__dict__, "vout_port_gap_um": 1190.76})
        with tempfile.TemporaryDirectory() as tmp, patch.dict(em.VARIANTS, {"hv": tight}):
            with self.assertRaisesRegex(g.DesignError, "under the 1190.76 um kept between them"):
                em.export_macro(Path(tmp), variant="hv")

    def test_rejects_unexpected_source_digest(self):
        bad_spec = em.VariantSpec(
            **{**em.VARIANTS["hv"].__dict__, "expected_source_sha256": "0" * 64}
        )
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(em.VARIANTS, {"hv": bad_spec}),
        ):
            with self.assertRaisesRegex(g.DesignError, "sha256"):
                em.export_macro(Path(tmp), variant="hv")


if __name__ == "__main__":
    unittest.main()
