"""Regression tests for pad-free LibreLane macro export (HV primary + 5V fallbacks)."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from klayout import db

from layout import generate_layout as g
from layout.hv import export_macro as em

ROOT = Path(__file__).resolve().parents[2]
HV_DIR = ROOT / "layout" / "hv"


class HVMacroExportTests(unittest.TestCase):
    def test_committed_hv_and_5v_compact_macro_views_reproduce_byte_for_byte(self):
        expected = {
            "hv": (
                "charge_pump_hv_macro",
                [0.0, 0.0, 831.31, 1034.25],
                [17.6, 0.0],
                549,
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
        self.assertEqual(top.bbox(), db.Box(0, 0, 831310, 1034250))
        self.assertIsNone(macro.find_layer(37, 0))
        self.assertEqual(g.off_grid_vertices(macro), 0)
        self.assertEqual(g.off_grid_placements(macro), 0)

        # PR_bndry (0/0) matches macro outline.
        li_pr = macro.find_layer(0, 0)
        self.assertIsNotNone(li_pr)
        pr_reg = db.Region(top.begin_shapes_rec(li_pr)).merged()
        self.assertEqual(pr_reg.count(), 1)
        self.assertEqual(pr_reg.bbox(), db.Box(0, 0, 831310, 1034250))

        # Every physical layer matches charge_pump_hv.gds shifted by (+17.600, 0.000) um.
        shift = db.Trans(17600, 0)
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

        expected_pins = {
            "vdd": ([27.6, 1024.25], [17.6, 1014.25, 37.6, 1034.25]),
            "vss": ([67.6, 1024.25], [57.6, 1014.25, 77.6, 1034.25]),
            "en": ([107.6, 1024.25], [97.6, 1014.25, 117.6, 1034.25]),
            "vout": ([147.6, 1024.25], [137.6, 1014.25, 157.6, 1034.25]),
            "pgood": ([187.6, 1024.25], [177.6, 1014.25, 197.6, 1034.25]),
        }
        pins = em._extract_boundary_pins(macro, top)
        self.assertEqual([p["name"] for p in pins], list(em.PORTS))
        for pin in pins:
            exp_lbl, exp_rect = expected_pins[pin["name"]]
            self.assertEqual(pin["label_xy_um"], exp_lbl)
            self.assertEqual(pin["rect_um"], exp_rect)
            self.assertEqual(pin["boundary_edges"], ["north"])

    def test_hv_lef_verilog_liberty_and_spice_contract(self):
        lef_text = (HV_DIR / "charge_pump_hv_macro.lef").read_text()
        self.assertIn("MACRO charge_pump_hv_macro", lef_text)
        self.assertIn("  CLASS BLOCK ;", lef_text)
        self.assertIn("  SIZE 831.310 BY 1034.250 ;", lef_text)
        self.assertIn("    ANTENNAGATEAREA 11.200000 ;", lef_text)
        self.assertIn("LAYER Metal5 ;", lef_text)

        # KLayout native LEF parser reads the abstract cleanly without errors.
        lef_ly = db.Layout()
        lef_ly.read(str(HV_DIR / "charge_pump_hv_macro.lef"))
        lef_top = lef_ly.top_cell()
        self.assertEqual(lef_top.name, "charge_pump_hv_macro")
        lef_bb = lef_top.bbox().to_dtype(lef_ly.dbu)
        self.assertAlmostEqual(lef_bb.width(), 831.31, places=3)
        self.assertAlmostEqual(lef_bb.height(), 1034.25, places=3)
        # The Run 3 bay is 850 x 1034 um: the stage-1 shunt repair left this macro 0.25 um too tall for it (issue #271).
        self.assertLessEqual(lef_bb.width(), 850.0)
        self.assertAlmostEqual(lef_bb.height() - 1034.0, 0.25, places=3)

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
