"""Bind the nominal HV voltage measurements to the exact device deck and stream."""

from collections import Counter
from hashlib import sha256
import json
import subprocess
import sys
from pathlib import Path
import unittest

HV = Path(__file__).resolve().parents[2] / "layout" / "hv"


class PhysicalDeviceReplay(unittest.TestCase):
    def test_compact_render_and_simulations_match_the_published_layout(self):
        study = HV / "experiments" / "compact"
        record = json.loads((study / "verification.json").read_text())
        self.assertEqual(record["render"]["gds_sha256"], record["gds_sha256"])
        self.assertEqual(
            sha256((study / "charge_pump_hv.png").read_bytes()).hexdigest(),
            record["render"]["png_sha256"],
        )
        subprocess.run([sys.executable, study / "simulate.py", "check"], check=True)

    def test_each_physical_device_has_one_pdk_call(self):
        record = json.loads((HV / "record.json").read_text())
        result = json.loads((HV / "electrical.json").read_text())
        deck = (HV / "extracted.spice").read_bytes()
        self.assertEqual(sha256(deck).hexdigest(), result["extracted_device_netlist_sha256"])
        self.assertEqual(sha256((HV / "charge_pump_hv.gds").read_bytes()).hexdigest(), result["gds_sha256"])
        calls = [line.lower().split() for line in deck.decode().splitlines() if line.startswith("X")]
        self.assertEqual(len({row[0] for row in calls}), result["physical_model_calls"])
        models = Counter()
        for row in calls:
            with self.subTest(device=row[0]):
                self.assertFalse(any(arg.startswith("m=") for arg in row))
                model, = (arg for arg in row if arg in record["instances_by_model"])
                models[model] += 1
                if model.endswith("10v0_asym"):
                    self.assertTrue({"ad=37.6p", "pd=41.88u", "as=17.6p", "ps=80.88u"} <= set(row))
        self.assertEqual(models, record["instances_by_model"])
        self.assertEqual(len(calls), record["instances"])
