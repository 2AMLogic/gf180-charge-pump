"""Exercise the GF180D foundry reference without loading the layout PCells."""

import unittest
from pathlib import Path
from unittest.mock import patch

from layout import generate_layout as g
from layout.foundry_lvs import foundry_reference

ROOT = Path(__file__).resolve().parents[2]


class FoundryReferenceTests(unittest.TestCase):
    def test_hv_schematic_reproduces_the_landed_reference(self):
        source = "design/charge_pump_hv.spice"
        root, devices, ports, _ = g.flatten(
            (ROOT / source).read_text(), "charge_pump_hv", allow_ldmos=True
        )
        rendered = foundry_reference(devices, ports, root.cell_name, source)
        reference = ROOT / "layout/hv/foundry-reference.spice"
        self.assertEqual(rendered.encode(), reference.read_bytes())

    def test_schottky_stripes_require_the_experiment_writer(self):
        diode = g.Device("xd1", "sc_diode", 0, 0, 1, ("a", "k", "vss"))
        with (
            patch.dict(g.MODELS, {"sc_diode": ("schottky", "draw_sc_diode")}),
            self.assertRaisesRegex(
                g.DesignError, "no foundry reference card for sc_diode"
            ),
        ):
            foundry_reference([diode], diode.nets, "test", "test.spice")
