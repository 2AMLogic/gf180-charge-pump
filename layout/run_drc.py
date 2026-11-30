"""Run the pinned DRC deck on layout/charge_pump.gds and bind the report to the stream (#55).

    python3 layout/run_drc.py                  run `klt drc`, rewrite layout/reports/drc.json
    python3 layout/run_drc.py --check          exit 0 only when the committed report still binds the
                                               committed stream and the pinned deck (hashes only:
                                               no DRC run)
    python3 layout/run_drc.py --check --rerun  also re-run the deck with the recorded options and
                                               require the committed report byte-for-byte

Run it under the pinned toolchain (layout/README.md); anything else is refused
before a file is read. The input is the top cell and the stream that
layout/record.json (#54) names, and the geometry hash the report must carry is
that record's ``stream.sha256``: the runner reads both from the record and
never re-derives them.

What the deck is, and is not (the report's ``coverage`` block says the same,
quoted from the deck rather than written from memory):

- the deck is klt's curated ``gf180mcu`` deck, identified by the content hash
  layout/toolchain.json pins (``drc_deck_hash``); a klt whose deck resolves
  differently is refused before the run, and a report naming another deck is
  refused after it.
- the deck's coverage is recorded, not assumed: the report lists the rules it
  checked, the rules it skipped and why, the PDK rules it does not model, the
  drawn layers it has no rule for, and the DRM chapters it transcribes. The
  runner cross-checks the checked and skipped sets against ``klt drc
  --list-rules`` so a report cannot claim more or fewer rules than the deck
  registered.
- the run carries a negative control: a known-bad stream the same deck must
  flag before the real one is judged, so a clean report proves the deck
  executed rather than silently checked nothing. The control is drawn by this
  file (layout/reports/negative_control.gds) and its outcome is in the report.
- a stale report is refused: ``--check`` re-hashes the stream and the deck
  through ``klt drc --check``, so a stream that changed after the report was
  written (or a deck that changed under it) fails rather than passing on the
  old verdict.

Exit codes: 0 written or verified, and clean; 2 a committed file is missing;
3 drift (a stale or mismatched report, a non-clean report, or a layout
toolchain drift); 1 the DRC tool itself failed.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "sim"))
import toolchain_pin  # noqa: E402
from harness.strict_json import no_duplicate_keys  # noqa: E402

STREAM = HERE / "charge_pump.gds"
RECORD = HERE / "record.json"
REPORTS = HERE / "reports"
REPORT = REPORTS / "drc.json"
CONTROL = REPORTS / "negative_control.gds"
DECK = toolchain_pin.DRC_DECK
#: What the negative control must trip: a 0.10 um Metal1 line and a 0.10 um
#: COMP stripe, both far under their deck minimums, on the stream's top cell.
CONTROL_CATEGORIES = ("comp.width.1", "metal1.width.1")
KLT = ("klt",)


class DrcError(ValueError):
    """The report does not bind the stream, the deck or the deck's own rule list."""


def record(path: Path = RECORD) -> dict:
    """layout/record.json: where the top cell and the stream hash come from."""
    return json.loads(path.read_text(), object_pairs_hook=no_duplicate_keys)


def load_report(path: Path) -> dict:
    return json.loads(path.read_text(), object_pairs_hook=no_duplicate_keys)


def rel(path: Path) -> str:
    """The path as klt records it: repo-relative inside the repo, absolute outside it."""
    return path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else str(path)


def write_negative_control(path: Path) -> None:
    """Draw the known-bad control stream: two under-width shapes on the stream's top cell."""
    import klayout.db as db  # noqa: PLC0415 - the runner's own engine, imported on purpose

    layout = db.Layout()
    layout.dbu = 0.001
    top = layout.create_cell(record()["cell"])
    top.shapes(layout.layer(34, 0)).insert(db.Box(0, 0, 100, 1000))
    top.shapes(layout.layer(22, 0)).insert(db.Box(2000, 0, 2100, 1000))
    options = db.SaveLayoutOptions()
    options.gds2_write_timestamps = False
    options.gds2_libname = top.name
    layout.write(str(path), options)


def fresh_control() -> bytes:
    """The control this file draws, as bytes (no timestamps, so they are stable)."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / CONTROL.name
        write_negative_control(path)
        return path.read_bytes()


def drc_argv(klt: tuple[str, ...], control: Path, output: Path | None = None) -> list[str]:
    """The one DRC invocation this repo's item 3 evidence comes from."""
    rec = record()
    argv = [
        *klt, "drc", "--deck", DECK, "--top", rec["cell"],
        "--negative-control", rel(control),
        "--negative-control-categories", ",".join(CONTROL_CATEGORIES),
        "--format", "json",
    ]
    if output is not None:
        argv += ["-o", rel(output)]
    return [*argv, rec["stream"]["path"]]


def _run(argv: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(argv, cwd=ROOT, text=True, capture_output=True, check=False)


def deck_rules(klt: tuple[str, ...]) -> dict:
    """`klt drc --list-rules`: what the installed deck registers, with its identity."""
    argv = [*klt, "drc", "--deck", DECK, "--list-rules", "--format", "json"]
    proc = _run(argv)
    if proc.returncode != 0:
        raise RuntimeError(f"`{' '.join(argv)}` exited {proc.returncode}\n{proc.stdout}\n{proc.stderr}")
    return json.loads(proc.stdout, object_pairs_hook=no_duplicate_keys)


def verify(report: dict, rec: dict, pins: dict, listing: dict, control: Path = CONTROL) -> None:
    """Refuse a report that is not bound to the record's stream, the pinned tools and the deck's rule list."""
    if report["file"] != {"path": rec["stream"]["path"], "scope": "repo"} or report["deck"] != DECK:
        raise DrcError(f"the report is not on {rec['stream']['path']} with the {DECK} deck: "
                       f"{report['file']} {report['deck']}")
    provenance, negative = report["provenance"], report["negative_control"]
    wanted = {
        "provenance.klt_version": (provenance["klt_version"], pins["klt_version"]),
        "provenance.klt_git_commit": (provenance["klt_git_commit"], pins["klt_last_verified_commit"]),
        "provenance.klayout_version": (provenance["klayout_version"], pins["klayout_package_exact"]),
        "provenance.input.content_hash": (provenance["input"]["content_hash"], "sha256:" + rec["stream"]["sha256"]),
        "provenance.deck": (provenance["deck"],
                            {"name": DECK, "content_hash": pins["drc_deck_hash"], "released": True}),
        "negative_control.file": (negative["file"], rel(control)),
        "negative_control.status": (negative["status"], "passed"),
        "negative_control.expected_categories": (negative["expected_categories"], list(CONTROL_CATEGORIES)),
        "negative_control.rules_found": (set(CONTROL_CATEGORIES) <= set(negative["rules_found"]), True),
    }
    coverage = report["coverage"]
    checked, skipped = coverage["rules_checked"], coverage["rules_skipped"]
    wanted.update({
        "coverage.rules_checked + rules_skipped": (len(checked) + len(skipped), listing["rule_count"]),
        "coverage.nothing_checked": (coverage["nothing_checked"], False),
        "rule_counts within coverage.rules_checked": (set(report["rule_counts"]) <= set(checked), True),
        "violation_count": (report["violation_count"], sum(report["rule_counts"].values())),
        "rule listing deck": (listing["provenance"]["deck"]["content_hash"], pins["drc_deck_hash"]),
    })
    for name, (found, expected) in wanted.items():
        if found != expected:
            raise DrcError(f"{name} is {found!r}, expected {expected!r}")
    if (report["status"] == "clean") != (report["violation_count"] == 0):
        raise DrcError(f"status {report['status']!r} disagrees with violation_count {report['violation_count']}")


def check_report(klt: tuple[str, ...], report_path: Path) -> int:
    """`klt drc --check`: 0 when the report still matches the stream and deck it names, else klt's status."""
    return _run([*klt, "drc", "--check", rel(report_path)]).returncode


def run(klt: tuple[str, ...] = KLT, report_path: Path = REPORT, control: Path = CONTROL) -> dict:
    """Run the DRC with the negative control, write ``report_path`` and verify it; return the report."""
    pins, _ = toolchain_pin.require_pinned(klt)
    rec = record()
    toolchain_pin.require_deck(pins, klt)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    control.parent.mkdir(parents=True, exist_ok=True)
    write_negative_control(control)
    proc = _run(drc_argv(klt, control, report_path))
    if proc.returncode not in (0, 3) or not report_path.is_file():
        raise RuntimeError(f"klt drc exited {proc.returncode} without a report\n{proc.stdout}\n{proc.stderr}")
    report = load_report(report_path)
    if proc.stdout != report_path.read_text():
        raise DrcError("klt drc stdout differs from the report it wrote with -o")
    verify(report, rec, pins, deck_rules(klt), control)
    if check_report(klt, report_path) != 0:
        raise DrcError("the fresh report does not pass `klt drc --check`")
    return report


def check(klt: tuple[str, ...] = KLT, report_path: Path = REPORT, control: Path = CONTROL,
          rerun: bool = False) -> list[str]:
    """Why the committed report no longer holds; empty when it still binds the stream and the deck."""
    drifts: list[str] = []
    if not report_path.is_file():
        return [f"{report_path}: missing (run python3 layout/run_drc.py)"]
    if not control.is_file():
        return [f"{control}: missing (run python3 layout/run_drc.py)"]
    pins, _ = toolchain_pin.require_pinned(klt)
    toolchain_pin.require_deck(pins, klt)
    if control.read_bytes() != fresh_control():
        drifts.append(f"{control}: differs from the control layout/run_drc.py draws")
    report = load_report(report_path)
    verify(report, record(), pins, deck_rules(klt), control)
    if report["status"] != "clean":
        drifts.append(f"{report_path}: status {report['status']!r} with {report['violation_count']} violations, not clean")
    if check_report(klt, report_path) != 0:
        drifts.append(f"{report_path}: no longer consistent with the stream or deck it names (`klt drc --check`)")
    if rerun and not drifts:
        with tempfile.TemporaryDirectory() as tmp:
            fresh = Path(tmp) / "drc.json"
            proc = _run(drc_argv(klt, control, fresh))
            if proc.returncode not in (0, 3) or not fresh.is_file():
                raise RuntimeError(f"klt drc exited {proc.returncode} without a report\n{proc.stdout}\n{proc.stderr}")
            if fresh.read_bytes() != report_path.read_bytes():
                drifts.append(f"{report_path}: differs from a fresh run of the same deck on the same stream")
    return drifts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true",
                        help="verify the committed report instead of running DRC; exit 3 on drift")
    parser.add_argument("--rerun", action="store_true",
                        help="with --check: also re-run the deck and require the committed report byte-for-byte")
    parser.add_argument("--report", type=Path, default=REPORT, help="report path (default: layout/reports/drc.json)")
    parser.add_argument("--control", type=Path, default=CONTROL,
                        help="negative-control stream path (default: layout/reports/negative_control.gds)")
    args = parser.parse_args(argv)
    if args.rerun and not args.check:
        parser.error("--rerun requires --check")
    try:
        if args.check:
            drifts = check(rerun=args.rerun, report_path=args.report, control=args.control)
            for drift in drifts:
                print(drift, file=sys.stderr)
            return 3 if drifts else 0
        report = run(report_path=args.report, control=args.control)
    except (toolchain_pin.PinsError, toolchain_pin.ToolchainDrift, DrcError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 3
    except RuntimeError as exc:
        print(exc, file=sys.stderr)
        return 1
    coverage = report["coverage"]
    print(f"{report['file']['path']}: {report['status']}, {report['violation_count']} violations; "
          f"{len(coverage['rules_checked'])} rules checked, {len(coverage['rules_skipped'])} skipped, "
          f"{len(coverage['unmodeled_rules'])} PDK rules unmodeled; deck {report['provenance']['deck']['content_hash']}")
    return 0 if report["status"] == "clean" else 3


if __name__ == "__main__":
    sys.exit(main())
