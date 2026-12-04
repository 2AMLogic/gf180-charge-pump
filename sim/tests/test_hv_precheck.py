"""Bind the HV quarter-slot precheck record, marker table, and README Layout section."""

from collections import Counter
import csv
from hashlib import sha256
import importlib.util
from io import StringIO
import json
from pathlib import Path
import re
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
HV = ROOT / "layout" / "hv"
PRECHECK = HV / "precheck"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


compare_markers = _load_module("hv_precheck_compare_markers", PRECHECK / "compare_markers.py")
run_precheck = _load_module("hv_precheck_run_precheck", PRECHECK / "run_precheck.py")


def _file_sha256(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


class QuarterSlotPrecheckRecord(unittest.TestCase):
    def setUp(self):
        self.results = json.loads((PRECHECK / "results.json").read_text())
        self.hv_record = json.loads((HV / "record.json").read_text())
        self.hv_verification = json.loads((HV / "verification.json").read_text())
        self.deck_cmp = json.loads((HV / "deck-comparison.json").read_text())

    def test_pinned_hashes_match_committed_streams_and_block_records(self):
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
            _file_sha256(HV / "charge_pump_hv.gds"),
        )
        self.assertEqual(
            self.results["placement"]["pump_gds_sha256"],
            self.hv_record["gds_sha256"],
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

        ox, oy, ow, oh = self.hv_record["outline_xywh_um"]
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


class CompareMarkersUnit(unittest.TestCase):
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

    def test_compare_and_collect_on_synthetic_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            die_run = root / "die"
            frame_run = root / "frame"
            for run, density_items, kdrc_items in (
                (
                    die_run,
                    [("DCF.1a", "top", ["box: (0,0;1,1)"]), ("DCF.1a", "top", ["box: (2,2;3,3)"])],
                    [("DF.13_MV", "PFET", ["box: (0,0;1,1)"])],
                ),
                (
                    frame_run,
                    [("DCF.1a", "top", ["box: (0,0;1,1)"])],
                    [],
                ),
            ):
                for stage, rel in compare_markers.REPORTS.items():
                    items = (
                        density_items
                        if stage == "density"
                        else kdrc_items
                        if stage == "klayout_drc"
                        else []
                    )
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

            buf = StringIO()
            compare_markers.compare(die_run, frame_run, stream=buf)
            parsed = list(csv.DictReader(StringIO(buf.getvalue()), delimiter="\t"))
            self.assertEqual(len(parsed), 3)
            self.assertEqual(
                [(r["stage"], r["rule"], r["with_pump"], r["frame_only"]) for r in parsed],
                [
                    ("density", "DCF.1a", "1", "1"),
                    ("density", "DCF.1a", "1", "0"),
                    ("klayout_drc", "DF.13_MV", "1", "0"),
                ],
            )
            summary = run_precheck.collect_results(die_run, frame_run)
            self.assertEqual(
                summary["attribution"]["density"],
                {"DCF.1a": {"shared": 1, "with_pump_only": 1, "frame_only_only": 0}},
            )
            self.assertEqual(
                summary["attribution"]["klayout_drc"],
                [{"rule": "DF.13_MV", "cell": "PFET", "count": 1}],
            )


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
        self.assertIn("966.29 × 882.73 µm", section)
        self.assertIn("slot_0p5x0p5", section)

    def test_hv_readme_links_full_die_precheck(self):
        hv_readme = (HV / "README.md").read_text()
        self.assertIn("precheck/README.md", hv_readme)
        self.assertIn("precheck/results.json", hv_readme)
        self.assertNotIn("Full-die precheck remains open.", hv_readme)


if __name__ == "__main__":
    unittest.main()
