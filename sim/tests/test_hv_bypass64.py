"""The 64-unit reference bypass (issue #425): the landed design, its nine-corner screen and its schematic matrix."""
import gzip
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "sim"))
from sim.tests.support import load, sha256_hex  # noqa: E402

HERE = ROOT / "layout/hv/probes/bypass64"
# The routed bench imports the HV comparison as `compare`, a name other benches also use.
with patch.dict(sys.modules), patch.object(sys, "path", list(sys.path)):
    sys.modules.pop("compare", None)
    bench = load("bypass64_bench", HERE / "bench.py", register=True)


class Bypass64(unittest.TestCase):
    def test_screen_and_matrix_replay_from_their_logs(self):
        bench.check()
        bench.check_schematic()

    def test_every_corner_keeps_the_d2_margin_and_the_output_rows(self):
        results = json.loads((bench.RESULTS / "measurements.json").read_text())["results"]
        self.assertEqual(set(results), bench.CASES)
        for uid, row in results.items():
            with self.subTest(uid):
                m = row["measurements"]
                self.assertGreaterEqual(row["plate_margin_v"], bench.MARGIN_V)
                self.assertGreaterEqual(m["hold_min"], 8.0)
                self.assertLessEqual(m["hold_max"], 9.0)
                self.assertLessEqual(m["all_max"], 9.5)
                self.assertEqual(row["reverse_exceedances"], 0)

    def test_ideal_conductor_evidence_does_not_read_as_a_pass(self):
        self.assertEqual(bench.WIRE["wire_resistance"], "ideal")
        self.assertFalse(json.loads((HERE / "wire-resistance.json").read_text())["usable"])
        spec = (ROOT / "spec/hv-variant.md").read_text()
        (row,) = [line for line in spec.splitlines() if line.startswith("| D2 reference bypass |")]
        self.assertIn("NOT PASS", row)

    def test_schematic_record_with_another_revisions_provenance_is_refused(self):
        record = json.loads((HERE / "schematic/hv-variant.json").read_text())
        archived = json.loads((ROOT / "sim/hv-variant/records/hv-variant.json").read_text())
        for key in ("generator_sha256", "hv_design", "compare_sha256", "model_sha256"):
            mixed = json.loads(json.dumps(record))
            mixed["inputs"][key] = "0" * 64 if key == "model_sha256" else archived["inputs"][key]
            if key == "compare_sha256":
                self.assertNotEqual(mixed["inputs"][key], record["inputs"][key])
            with self.subTest(key), tempfile.TemporaryDirectory() as temp:
                (Path(temp) / "hv-variant.json").write_text(json.dumps(mixed))
                with self.assertRaisesRegex(ValueError, key):
                    bench.check_schematic(Path(temp))


class Revisions(unittest.TestCase):
    """A live collection and the eight-unit replay each keep to their own record, run in a scratch checkout."""

    ARCHIVE = "sim/hv-variant/records"
    REPLAY = "layout/hv/probes/bypass8-west-vout/replay.py"

    def test_full_live_collection_preserves_both_predecessor_archives(self):
        with tempfile.TemporaryDirectory() as temp:
            checkout, run = Path(temp) / "checkout", Path(temp) / "run"
            for part in ("design", "sim", "layout/hv/probes/bypass8-west-vout", "layout/hv/probes/bypass64"):
                shutil.copytree(ROOT / part, checkout / part, ignore=shutil.ignore_patterns("__pycache__"))
            schematic = checkout / "layout/hv/probes/bypass64/schematic"
            record = json.loads((schematic / "hv-variant.json").read_text())
            # Use the real 64-unit inputs in the scratch checkout so its fixture logs
            # and rendered decks describe the same circuit.
            for name in ("generate_netlist.py", "charge_pump_hv.spice"):
                shutil.copy(schematic.parent / "design" / name, checkout / "design" / name)
            units = []
            for row in record["records"]:
                uid = row["id"]
                (run / uid).mkdir(parents=True)
                log = gzip.decompress((schematic / "logs" / row["log_file"]).read_bytes())
                (run / uid / "stdout").write_bytes(log)
                (run / uid / "stderr").write_bytes(b"")
                deck = self.python(checkout, "-c", "import runpy, sys; c = runpy.run_path('sim/hv-variant/compare.py'); "
                                   "sys.stdout.write(c['build_deck'](*c['parse_unit'](sys.argv[1]))[0])", uid)
                (run / uid / f"{uid}.cir").write_text(deck)
                shutil.copy(checkout / "design/charge_pump_hv.spice", run / uid)
                units.append({"id": uid, "status": "pass", "engine_version": row["fleet_engine_version"], "deck_sha256": sha256_hex(deck.encode()),
                              "stdout": f"{uid}/stdout", "stderr": f"{uid}/stderr"})
            (run / "report.json").write_text(json.dumps({
                "mode": "decks", "backend": "batch", "units": units,
                "environment": {"engine": "ngspice", "engine_version": "47",
                                "remote": {"provider": "aws-batch-fleet", "job_ids": ["job"]}}}))
            archive = self.files(checkout / self.ARCHIVE)
            bypass64 = self.files(schematic)
            self.python(checkout, "sim/hv-variant/compare.py", "collect", str(run))
            self.assertEqual(self.files(checkout / self.ARCHIVE), archive)
            self.assertEqual(self.files(schematic), bypass64)
            current = checkout / "layout/hv/probes/cold-start-repair/schematic/hv-variant.json"
            self.assertEqual(json.loads(current.read_text())["records"], record["records"])
            self.python(checkout, self.REPLAY, "variant", "collect")
            self.assertEqual(self.files(checkout / self.ARCHIVE), archive)

    def test_published_eight_unit_commands_run(self):
        for document, commands in {
                "spec/0005-hv-standby.md": ("standby check", "standby area"),
                "sim/hv-variant/experiments/set-point-9v5/README.md": ("set-point check", "set-point area"),
                "spec/hv-variant.md": ("variant area",)}.items():
            text = (ROOT / document).read_text()
            for command in commands:
                with self.subTest(document=document, command=command):
                    self.assertIn(command.split()[0], text)
                    self.assertIn("layout/hv/probes/bypass8-west-vout/replay.py", text)
                    self.python(ROOT, self.REPLAY, *command.split())

    def python(self, cwd, *argv):
        result = subprocess.run([sys.executable, *argv], cwd=cwd, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def files(self, folder):
        return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


if __name__ == "__main__":
    unittest.main()
