"""Run the pinned wafer.space precheck 1.8.2 container on the slot_0p5x0p5 die."""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from runpy import run_path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
if __package__:
    from . import compare_markers
else:
    # File-based callers can load this runner without its directory on sys.path.
    sys.path.insert(0, str(HERE))
    try:
        import compare_markers
    finally:
        sys.path.pop(0)

_pin = run_path(str(HERE.parent / "shuttle_pin.py"))
IMAGE = _pin["IMAGE"]
SHUTTLE_PDK = _pin["SHUTTLE_PDK"]

PRECHECK_COMMIT = "2b68a0be44a27d319cd87eb17259a815968503af"
PRECHECK_PY_SHA256 = "ffdc8da31a2ec69eee95d18190a044957d148d7ed217ab553726e0c2825cc4d8"
TOP_CELL = "charge_pump_hv_quarter"
DIE_INPUT = "charge_pump_hv_quarter.oas"
FRAME_INPUT = "frame_only.oas"
COMPOSE_RECORD = "charge_pump_hv_quarter.compose.json"
PLACEMENT_FIELDS = (
    "top_cell",
    "macro_cell",
    "pump_gds_sha256",
    "dbu_um",
    "die_extent_um",
    "core_area_um",
    "placement_transform",
    "placed_macro_extent_um",
    "core_clearances_um",
    "xor_layers_checked",
    "xor_diff_polygons",
    "frame_overlap_layers",
)
SLOT = "0p5x0p5"
TEST_ID = "DEADBEEF"
RUN_TAG = "oas"
RUN_PATH = Path("runs") / RUN_TAG
FINAL_STATE = "17-klayout-writelayout/state_out.json"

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


def report_hashes(run_dir: Path) -> dict[str, str]:
    files = (FINAL_STATE, "warning.log", "error.log", *compare_markers.REPORTS.values())
    return {name: file_sha256(run_dir / name) for name in files}


def run_container(input_name: str, out_dir: Path, *, threads: int, workers: int) -> None:
    # Mount the exact bytes whose digest goes into the run record.
    input_bytes = (HERE / input_name).read_bytes()
    snapshot = out_dir / input_name
    snapshot.write_bytes(input_bytes)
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
        f"{snapshot}:/input/{input_name}:ro",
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
    if result.returncode not in (0, 1):
        raise SystemExit(f"Precheck exited {result.returncode} for {input_name}. See {log}.")

    # Exit 1 can mean either deferred findings or an early failure. Require
    # the final state and every report before recording a replayable run.
    record = {
        "input_name": input_name,
        "input_sha256": hashlib.sha256(input_bytes).hexdigest(),
        "image": IMAGE,
        "exit_code": result.returncode,
        "report_sha256": report_hashes(out_dir / RUN_PATH),
    }
    (out_dir / "provenance.json").write_text(json.dumps(record, indent=2) + "\n")


def verify_run(input_path: Path, out_dir: Path) -> dict:
    run_dir = out_dir / RUN_PATH
    record = json.loads((out_dir / "provenance.json").read_text())
    if not isinstance(record, dict):
        raise SystemExit(f"Invalid provenance record for {input_path.name}")
    if (
        record.get("input_name") != input_path.name
        or record.get("input_sha256") != file_sha256(input_path)
    ):
        raise SystemExit(f"Archived input does not match {input_path.name}")
    if record.get("image") != IMAGE:
        raise SystemExit(f"Archived image for {input_path.name} does not match the pinned image")
    exit_code = record.get("exit_code")
    if type(exit_code) is not int or exit_code not in (0, 1):
        raise SystemExit(f"Invalid archived exit code for {input_path.name}")
    if record.get("report_sha256") != report_hashes(run_dir):
        raise SystemExit(f"Archived reports for {input_path.name} differ from the completed run")
    return record


def read_placement(compose_record: Path, die_name: str, die_sha256: str) -> dict:
    record = json.loads(compose_record.read_text())
    if (
        not isinstance(record, dict)
        or record.get("output") != die_name
        or record.get("output_sha256") != die_sha256
    ):
        raise SystemExit(
            f"{compose_record.name} does not describe {die_name} at {die_sha256}"
        )
    missing = [field for field in PLACEMENT_FIELDS if field not in record]
    if missing:
        raise SystemExit(f"{compose_record.name} lacks placement fields {missing}")
    return {field: record[field] for field in PLACEMENT_FIELDS}


def summarize_run(input_path: Path, out_dir: Path, record: dict, rule_counts: dict) -> dict:
    run_dir = out_dir / RUN_PATH
    state = json.loads((run_dir / FINAL_STATE).read_text())
    warnings = [
        line for line in (run_dir / "warning.log").read_text().splitlines() if line.strip()
    ]
    errors = [
        line for line in (run_dir / "error.log").read_text().splitlines() if line.strip()
    ]
    return {
        "input_sha256": record["input_sha256"],
        "input_bytes": input_path.stat().st_size,
        "exit_code": record["exit_code"],
        "metrics": state["metrics"],
        "rule_counts": rule_counts,
        "warnings": warnings,
        "errors": errors,
    }


def rule_counts_by_stage(rows: list[list]) -> tuple[dict, dict]:
    die_counts = {stage: Counter() for stage in compare_markers.REPORTS}
    frame_counts = {stage: Counter() for stage in compare_markers.REPORTS}
    for stage, rule, _cell, with_pump, frame_only, _values in rows:
        if with_pump:
            die_counts[stage][rule] += with_pump
        if frame_only:
            frame_counts[stage][rule] += frame_only
    return (
        {stage: dict(sorted(counts.items())) for stage, counts in die_counts.items()},
        {stage: dict(sorted(counts.items())) for stage, counts in frame_counts.items()},
    )


def build_attribution(rows: list[list]) -> dict:
    density_by_rule = {}
    kdrc_by_cell = Counter()
    for stage, rule, cell, with_pump, frame_only, _values in rows:
        if stage == "density":
            shared = min(with_pump, frame_only)
            bucket = density_by_rule.setdefault(
                rule, {"shared": 0, "with_pump_only": 0, "frame_only_only": 0}
            )
            bucket["shared"] += shared
            bucket["with_pump_only"] += with_pump - shared
            bucket["frame_only_only"] += frame_only - shared
        elif stage == "klayout_drc" and with_pump:
            kdrc_by_cell[(rule, cell)] += with_pump

    return {
        "density": dict(sorted(density_by_rule.items())),
        "klayout_drc": [
            {"rule": rule, "cell": cell, "count": count}
            for (rule, cell), count in sorted(kdrc_by_cell.items())
        ],
    }


def collect_results(die_work: Path, frame_work: Path) -> tuple[dict, list[list]]:
    die_input = HERE / DIE_INPUT
    frame_input = HERE / FRAME_INPUT
    die_record = verify_run(die_input, die_work)
    frame_record = verify_run(frame_input, frame_work)
    placement = read_placement(
        HERE / COMPOSE_RECORD, die_input.name, die_record["input_sha256"]
    )
    rows = list(compare_markers.iter_marker_rows(die_work / RUN_PATH, frame_work / RUN_PATH))
    die_rules, frame_rules = rule_counts_by_stage(rows)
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
        "placement": placement,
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
            "charge_pump_hv_quarter.oas": summarize_run(
                die_input, die_work, die_record, die_rules
            ),
            "frame_only.oas": summarize_run(
                frame_input, frame_work, frame_record, frame_rules
            ),
        },
        "attribution": build_attribution(rows),
    }, rows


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
    output = parser.add_mutually_exclusive_group()
    output.add_argument(
        "--write",
        action="store_true",
        help="Write results.json and markers.tsv into layout/hv/precheck/",
    )
    output.add_argument(
        "--check",
        action="store_true",
        help="Compare summarized results.json and markers.tsv against committed files",
    )
    args = parser.parse_args()

    work = args.work.resolve()
    die_work = work / "charge_pump_hv_quarter"
    frame_work = work / "frame_only"
    try:
        if not args.from_runs:
            # Reserve both destinations before launching either container.
            for out_dir in (die_work, frame_work):
                out_dir.mkdir(parents=True, exist_ok=False)
            for out_dir in (die_work, frame_work):
                run_container(
                    out_dir.name + ".oas", out_dir, threads=args.threads, workers=args.workers
                )
        results, rows = collect_results(die_work, frame_work)
    except FileExistsError as exc:
        raise SystemExit(f"{exc.filename} already exists. Choose a fresh --work directory.") from exc
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc
    results_text = json.dumps(results, indent=2) + "\n"

    from io import StringIO

    buf = StringIO()
    compare_markers.write_marker_rows(rows, stream=buf)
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
