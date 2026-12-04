"""Run the pinned wafer.space precheck 1.8.2 container on the slot_0p5x0p5 die."""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import compare_markers

IMAGE = "ghcr.io/wafer-space/gf180mcu-precheck@sha256:748cb125b06fe82c66c783c51a1ef63cdddde1e0851ded1939b607f2a5266e14"
PRECHECK_COMMIT = "2b68a0be44a27d319cd87eb17259a815968503af"
PRECHECK_PY_SHA256 = "ffdc8da31a2ec69eee95d18190a044957d148d7ed217ab553726e0c2825cc4d8"
SHUTTLE_PDK = "90e033ba34bd5ee3091c8ea0d61c04c5f038fd74"
TOP_CELL = "charge_pump_hv_quarter"
SLOT = "0p5x0p5"
TEST_ID = "DEADBEEF"
RUN_TAG = "oas"

STAGES = [
    "KLayout.ReadLayout",
    "KLayout.CheckTopLevel",
    "KLayout.CheckSize",
    "KLayout.CheckPadMask",
    "KLayout.GenerateID",
    "KLayout.Render",
    "KLayout.Density",
    "Checker.KLayoutDensity",
    "KLayout.ZeroAreaPolygons",
    "Checker.KLayoutZeroAreaPolygons",
    "KLayout.Antenna",
    "Checker.KLayoutAntenna",
    "Magic.DRC",
    "Checker.MagicDRC",
    "KLayout.DRC",
    "Checker.KLayoutDRC",
    "KLayout.WriteLayout",
]


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_container(input_name: str, out_dir: Path, *, threads: int, workers: int) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    command = [
        "docker",
        "run",
        "--rm",
        "--network=none",
        "--platform",
        "linux/amd64",
        "-e",
        "QT_QPA_PLATFORM=offscreen",
        "-v",
        f"{HERE}:/input:ro",
        "-v",
        f"{out_dir}:/out",
        IMAGE,
        "python3",
        "precheck.py",
        "--input",
        f"/input/{input_name}",
        "--output",
        "/out/final.oas",
        "--dir",
        "/out",
        "--top",
        TOP_CELL,
        "--slot",
        SLOT,
        "--cob",
        "--id",
        TEST_ID,
        "--threads",
        str(threads),
        "--workers",
        str(workers),
        "--run-tag",
        RUN_TAG,
    ]
    log = out_dir / "console.log"
    with log.open("w") as f:
        result = subprocess.run(command, stdout=f, stderr=subprocess.STDOUT)
    return result.returncode


def summarize_run(input_path: Path, run_dir: Path, exit_code: int) -> dict:
    state = json.loads((run_dir / "17-klayout-writelayout/state_out.json").read_text())
    warnings = [
        line for line in (run_dir / "warning.log").read_text().splitlines() if line.strip()
    ]
    errors = [
        line for line in (run_dir / "error.log").read_text().splitlines() if line.strip()
    ]
    rule_counts = {}
    for stage, rel in compare_markers.REPORTS.items():
        counts = Counter()
        for (rule, _cell, _vals), n in compare_markers.read_markers(run_dir / rel).items():
            counts[rule] += n
        rule_counts[stage] = dict(sorted(counts.items()))
    return {
        "input_sha256": file_sha256(input_path),
        "input_bytes": input_path.stat().st_size,
        "exit_code": exit_code,
        "metrics": state["metrics"],
        "rule_counts": rule_counts,
        "warnings": warnings,
        "errors": errors,
    }


def build_attribution(die_run: Path, frame_run: Path) -> dict:
    density_die = compare_markers.read_markers(die_run / compare_markers.REPORTS["density"])
    density_frame = compare_markers.read_markers(frame_run / compare_markers.REPORTS["density"])
    density_by_rule = {}
    for rule in sorted({k[0] for k in density_die} | {k[0] for k in density_frame}):
        shared = sum(v for k, v in (density_die & density_frame).items() if k[0] == rule)
        pump_only = sum(v for k, v in (density_die - density_frame).items() if k[0] == rule)
        frame_only = sum(v for k, v in (density_frame - density_die).items() if k[0] == rule)
        density_by_rule[rule] = {
            "shared": shared,
            "with_pump_only": pump_only,
            "frame_only_only": frame_only,
        }

    kdrc_die = compare_markers.read_markers(die_run / compare_markers.REPORTS["klayout_drc"])
    kdrc_by_cell = Counter()
    for (rule, cell, _vals), n in kdrc_die.items():
        kdrc_by_cell[(rule, cell)] += n

    return {
        "density": density_by_rule,
        "klayout_drc": [
            {"rule": rule, "cell": cell, "count": count}
            for (rule, cell), count in sorted(kdrc_by_cell.items())
        ],
    }


def collect_results(
    die_run: Path,
    frame_run: Path,
    *,
    die_exit: int = 1,
    frame_exit: int = 1,
) -> dict:
    die_input = HERE / "charge_pump_hv_quarter.oas"
    frame_input = HERE / "frame_only.oas"
    return {
        "shuttle_image": IMAGE,
        "precheck_commit": PRECHECK_COMMIT,
        "precheck_py_sha256": PRECHECK_PY_SHA256,
        "shuttle_pdk": SHUTTLE_PDK,
        "pdk_variant": "gf180mcuD",
        "rule_file_sha256": {
            "comp.rb": "2f0235387e796a96158b681201d852c1c2bd093cec2f14fd15ef803cda4bd061",
            "ldnmos.rb": "f026a12c91807f846a0ad0da2966c2f7a4da8c1188fd58f5136aaf884ad19ca4",
            "gf180mcuD.tech": "5ef3b58f4a7eb02d3b2747c55ee3ebb11d9b8155852c4d96eb60acda53c72aca",
        },
        "tools": {
            "python": "3.13.13",
            "klayout": "0.30.13",
            "magic": "8.3.706",
            "librelane": "3.1.0.dev8",
        },
        "template": {
            "repo": "wafer-space/gf180mcu-project-template",
            "commit": "01a69b1d2581e11bb1fa3cdd433ccd70d85929be",
            "slot": SLOT,
            "io_library": "gf180mcu_fd_io",
            "artifact_id": 15121984120,
            "artifact_name": "0p5x0p5_5v_gds",
            "template_gds_sha256": "02e8be71bef73b4cd4beb5eeccb375a32bda9332e04c23e1f8fd0fb66c218c4a",
            "source_frame_oas_sha256": "cb5752e9528a2d300628ce06dcf242bca2f2bb30ff55359fefd31c59276ece60",
        },
        "placement": {
            "top_cell": TOP_CELL,
            "macro_cell": "CHARGE_PUMP_HV",
            "pump_gds_sha256": "b5079f7fb4b04bfe64cb4ffe0c42ceaefce45fc6139ec9c49104eea8f0191525",
            "dbu_um": 0.001,
            "die_extent_um": [0.0, 0.0, 1936.0, 2531.0],
            "core_area_um": [442.0, 442.0, 1494.0, 2089.0],
            "placement_transform": {
                "dx_um": 502.0,
                "dy_um": 824.0,
                "rotation_deg": 0,
                "mirror": False,
                "scale": 1.0,
            },
            "placed_macro_extent_um": [484.4, 824.0, 1450.69, 1706.73],
            "core_clearances_um": {
                "left": 42.4,
                "right": 43.31,
                "bottom": 382.0,
                "top": 382.27,
            },
            "xor_layers_checked": 29,
            "xor_diff_polygons": 0,
            "frame_overlap_layers": [],
        },
        "options": {
            "slot": SLOT,
            "cob": True,
            "id": TEST_ID,
            "error_on_magic_drc": False,
            "error_on_klayout_drc": True,
            "error_on_klayout_density": True,
            "error_on_klayout_antenna": True,
            "error_on_klayout_zero_area_polygons": True,
        },
        "stages_run": STAGES,
        "runs": {
            "charge_pump_hv_quarter.oas": summarize_run(die_input, die_run, die_exit),
            "frame_only.oas": summarize_run(frame_input, frame_run, frame_exit),
        },
        "attribution": build_attribution(die_run, frame_run),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True, help="Scratch directory for precheck runs")
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument(
        "--from-runs",
        action="store_true",
        help="Summarize already-completed runs under --work instead of invoking Docker",
    )
    parser.add_argument(
        "--write",
        action="store_true",
        help="Write results.json and markers.tsv into layout/hv/precheck/",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Compare summarized results.json and markers.tsv against committed files",
    )
    args = parser.parse_args()

    die_work = args.work / "charge_pump_hv_quarter"
    frame_work = args.work / "frame_only"
    if not args.from_runs:
        die_exit = run_container(
            "charge_pump_hv_quarter.oas", die_work, threads=args.threads, workers=args.workers
        )
        frame_exit = run_container(
            "frame_only.oas", frame_work, threads=args.threads, workers=args.workers
        )
    else:
        die_exit = 1
        frame_exit = 1

    die_run = die_work / "runs" / RUN_TAG
    frame_run = frame_work / "runs" / RUN_TAG
    results = collect_results(die_run, frame_run, die_exit=die_exit, frame_exit=frame_exit)
    results_text = json.dumps(results, indent=2) + "\n"

    from io import StringIO

    buf = StringIO()
    compare_markers.compare(die_run, frame_run, stream=buf)
    markers_text = buf.getvalue()

    if args.write:
        (HERE / "results.json").write_text(results_text)
        (HERE / "markers.tsv").write_text(markers_text)

    if args.check:
        if (HERE / "results.json").read_text() != results_text:
            raise SystemExit("results.json does not match committed record")
        if (HERE / "markers.tsv").read_text() != markers_text:
            raise SystemExit("markers.tsv does not match committed record")
        print("results.json and markers.tsv match committed records")
    elif not args.write:
        print(results_text)


if __name__ == "__main__":
    main()
